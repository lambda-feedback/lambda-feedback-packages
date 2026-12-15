"""Parsing preprocessed expressions into SymPy objects."""

from __future__ import annotations

import logging
import warnings
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from fractions import Fraction
from functools import cached_property
from io import StringIO
from keyword import iskeyword
from token import NAME, NUMBER, OP
from tokenize import TokenError, generate_tokens
from typing import Any

import sympy
from sympy import (
    Basic,
    Chi,
    E,
    Equality,
    Function,
    I,
    Lambda,
    Mul,
    Rational,
    Set,
    Sum,
    Symbol,
    Tuple,
    beta,
    exp,
    gamma,
    pi,
    summation,
    zeta,
)
from sympy.parsing.sympy_parser import (
    _token_splittable,
    auto_number,
    auto_symbol,
    convert_equals_signs,
    convert_xor,
    factorial_notation,
    function_exponentiation,
    implicit_multiplication,
    lambda_notation,
    rationalize,
    repeated_decimals,
    split_symbols_custom,
)
from sympy.utilities.exceptions import SymPyDeprecationWarning

from ._safe_parse import MATH_NAMESPACE, TOO_DEEP_MESSAGE, check_evaluation_cost, check_input_length, safe_parse_expr
from .conventions import apply_convention
from .errors import ExpressionParsingError, SymbolAssumptionError
from .params import ExpressionParams
from .preprocessing import convert_angle_notation, convert_bracket_notation, create_expression_set, split_equation
from .substitution import (
    Substitution,
    elementary_function_substitutions,
    greek_symbol_substitutions,
    sorted_substitutions,
    substitute_outside_numbers,
)
from .symbol_tables import EMBEDDABLE_FUNCTION_NAMES, POLAR_DEGREES, POLAR_RADIANS

logger = logging.getLogger(__name__)

_APPLIED = ("(", "**", "^")


def _following(values: Sequence[str], index: int) -> str:
    """The token text after ``values[index]`` (``""`` at the end)."""
    return values[index + 1] if index + 1 < len(values) else ""


def _reads_as_letters(name: str, following: str, defined: Mapping[str, Any]) -> bool:
    """True for a short function spelling (``re``, ``max``) not applied to anything and not a defined name."""
    return name not in defined and name.casefold() in EMBEDDABLE_FUNCTION_NAMES and following not in _APPLIED


def _keywords_as_names(tokens: list[Any], local_dict: dict[str, Any], global_dict: Any) -> list[Any]:
    """Read Python keywords, and short function names not applied to anything, as ordinary names.

    Python's grammar would reject a keyword (``in``, ``is``, ``as``, ``del``,
    ...), so each becomes the ``Symbol('in')`` (``Function('in')`` before a
    bracket) that ``auto_symbol`` makes of any other unknown name: without
    strict syntax it is then split like any other word. A keyword that is a
    defined name (a task symbol with code ``in``) is rebound to an identifier
    so it keeps its own object.

    A name in :data:`EMBEDDABLE_FUNCTION_NAMES` (``re``, ``sign``, ``max``,
    ...) is only that function when followed by ``(``, ``**`` or ``^``;
    otherwise it is letters too, like the ``re`` in ``area``.
    """
    result: list[Any] = []
    values = [value for _, value in tokens]
    for index, (kind, value) in enumerate(tokens):
        following = _following(values, index)
        if kind != NAME or not (iskeyword(value) or _reads_as_letters(value, following, local_dict)):
            result.append((kind, value))
        elif value in local_dict:
            alias = f"{value}__keyword"
            local_dict[alias] = local_dict[value]
            result.append((NAME, alias))
        else:
            constructor = "Function" if following == "(" else "Symbol"
            result += [(NAME, constructor), (OP, "("), (NAME, repr(value)), (OP, ")")]
    return result


def _split_imaginary_literals(tokens: list[Any], local_dict: dict[str, Any], global_dict: Any) -> list[Any]:
    """Read a number followed by ``j`` or ``J`` as the number and then the name ``j`` or ``J``.

    Python's tokenizer reads ``2j`` (also ``2.5J``, ``1e3j``) as one imaginary
    literal, which ``auto_number`` would make ``2*I``, so ``3i+2j+6k`` was
    ``3*i + 2*I + 6*k``. Split, it reads like ``2i``: ``2*j`` by implicit
    multiplication, and a syntax error with strict syntax. Only used without
    ``complex_numbers``, where ``2j`` keeps its meaning ``2*I``. A number that
    is part of a name (``x2j``) is a NAME token and is not affected.
    """
    result: list[Any] = []
    for kind, value in tokens:
        if kind == NUMBER and value[-1] in "jJ":
            result += [(NUMBER, value[:-1]), (NAME, value[-1])]
        else:
            result.append((kind, value))
    return result


def _starts_term(token: tuple[int, str] | None) -> bool:
    """Whether ``token`` starts a term: a number, a name or ``(``."""
    if token is None:
        return False
    kind, value = token
    return kind in (NUMBER, NAME) or (kind == OP and value == "(")


def _term_start(tokens: list[Any]) -> int | None:
    """Where the term ending ``tokens`` starts: a number, a name, or a bracketed group (with a function's name)."""
    if not tokens:
        return None
    kind, value = tokens[-1]
    if kind in (NUMBER, NAME):
        return len(tokens) - 1
    if (kind, value) != (OP, ")"):
        return None
    depth = 0
    for index in range(len(tokens) - 1, -1, -1):
        kind, value = tokens[index]
        if kind == OP:
            depth += {")": 1, "(": -1}.get(value, 0)
        if depth == 0:
            return index - 1 if index > 0 and tokens[index - 1][0] == NAME else index
    return None


def _percent_of(term: list[Any]) -> list[Any]:
    """Tokens for ``term`` percent: ``Rational(37, 50)`` for the number ``74``, else ``((term)/100)``.

    A number is made exact here: SymPy builds ``Rational(1, 2)`` even
    unevaluated, so the evaluation-cost check doesn't see ``2**(50/100)``,
    which it overestimates.
    """
    if len(term) == 1 and term[0][0] == NUMBER:
        try:
            fraction = Fraction(term[0][1].replace("_", "")) / 100
        except ValueError:  # not a plain decimal: 0x1f, or 2j with complex_numbers
            pass
        else:
            numerator, denominator = str(fraction.numerator), str(fraction.denominator)
            return [(NAME, "Rational"), (OP, "("), (NUMBER, numerator), (OP, ","), (NUMBER, denominator), (OP, ")")]
    return [(OP, "("), (OP, "("), *term, (OP, ")"), (OP, "/"), (NUMBER, "100"), (OP, ")")]


def _percent_as_fraction(tokens: list[Any], local_dict: dict[str, Any], global_dict: Any) -> list[Any]:
    """Read a ``%`` that ends a term as percent: ``74%`` is ``Rational(37, 50)``, ``(1+x)%`` is ``((1+x)/100)``.

    Python reads ``%`` as modulo, so a trailing one was a syntax error. A ``%``
    followed by a term (``7%3``, ``x%y``, ``10%(1+2)``) is still modulo. The
    percent binds to the term right before it (see :func:`_term_start`), so
    ``2**50%`` is ``2**Rational(1, 2)``. With no term before it, the ``%`` is
    left for parsing to report. The tokenizer reads ``%=`` as one operator:
    ``20%=x`` is ``20%`` then ``=``.
    """
    result: list[Any] = []
    for index, (kind, value) in enumerate(tokens):
        following = tokens[index + 1] if index + 1 < len(tokens) else None
        is_percent = kind == OP and (value == "%=" or (value == "%" and not _starts_term(following)))
        start = _term_start(result) if is_percent else None
        if start is None:
            result.append((kind, value))
            continue
        result[start:] = _percent_of(result[start:])
        if value == "%=":
            result.append((OP, "="))
    return result


def sympy_symbols(symbols: Iterable[str]) -> dict[str, Symbol]:
    """``{name: Symbol(name)}`` for use as ``parse_expr``'s ``local_dict``."""
    return {name: Symbol(name) for name in symbols}


UNEVALUATED_SUM = Function("sum")
"""A sum written without an index or limits (``sum(x^n)``): an undefined function of its summand.

Two such sums are equal when their summands are; nothing is pulled out of
one (``2*sum(x)`` is not ``sum(2*x)``), since which symbol is the index is unknown.
"""


def _summation(*args: Any) -> Any:
    """An unevaluated ``Sum``, or :data:`UNEVALUATED_SUM` when called with just a summand.

    A sum with finite limits stays unevaluated, even with ``simplify``
    (which leaves sums alone): ``sum(k!, (k, 1, 10**6))`` would not finish.
    A sum with an infinite limit is worked out straight away, since
    comparing one needs its value (``oo`` for a divergent series), which
    SymPy can't approximate numerically.
    """
    if len(args) == 1:
        return UNEVALUATED_SUM(*args)
    if _has_infinite_limit(args[1:]):
        return summation(*args)
    return Sum(*args)


def _has_infinite_limit(limits: Sequence[Any]) -> bool:
    """True if any ``(index, lower, upper)`` in ``limits`` has an infinite bound."""
    return any(bound.is_infinite for limit in limits for bound in Tuple(*limit)[1:])


def _polar_radians(magnitude: Any, angle: Any) -> Basic:
    """``r∠θ``: ``r*exp(I*θ)``, left unevaluated like the rest of a parsed expression.

    SymPy's own ``I``, whatever ``complex_numbers`` makes of the name ``I``.
    """
    return Mul(magnitude, exp(Mul(I, angle, evaluate=False), evaluate=False), evaluate=False)


def _polar_degrees(magnitude: Any, angle: Any) -> Basic:
    """``r∠θ°``: ``r*exp(I*θ*pi/180)``."""
    return _polar_radians(magnitude, Mul(angle, pi, Rational(1, 180), evaluate=False))


def _base_symbol_dict(params: ExpressionParams) -> dict[str, Any]:
    """Names SymPy would otherwise read as special objects, unless enabled by the parameters."""
    special: dict[str, Any] = {"beta": beta, "gamma": gamma, "zeta": zeta, "Lambda": Lambda, "Chi": Chi}
    if not params.special_functions:
        special = {name: Symbol(name) for name in special}
    return {
        **special,
        "summation": _summation,
        POLAR_RADIANS: _polar_radians,
        POLAR_DEGREES: _polar_degrees,
        "I": I if params.complex_numbers else Symbol("I"),
        "N": Symbol("N"),
        "O": Symbol("O"),
        "Q": Symbol("Q"),
        "S": Symbol("S"),
        "E": E if params.elementary_functions else Symbol("E"),
    }


# SympyParsingConfig fields that SympyParsingConfig.replace sets itself, not on its params.
_OWN_FIELDS = ("extra_unsplittable_symbols", "extra_symbol_assumptions")


@dataclass(frozen=True)
class SympyParsingConfig:
    """Everything :func:`parse_expression` needs: the task's parameters and what is derived from them.

    Build it with :meth:`from_params`; use :meth:`replace` for variants.
    """

    params: ExpressionParams
    extra_unsplittable_symbols: tuple[str, ...] = ()
    """Names never split, beyond the parameters' own (e.g. unit names), listed first."""
    extra_symbol_assumptions: tuple[tuple[str, str], ...] = ()
    """``(symbol, assumption)`` pairs applied before the parameters' own."""
    unsplittable_symbols: tuple[str, ...] = field(init=False, compare=False)
    """Names never split by implicit multiplication (``ab`` is not ``a*b`` if ``ab`` is listed)."""
    symbol_dict: Mapping[str, Any] = field(init=False, compare=False)
    """``local_dict`` for ``parse_expr``: names mapped to SymPy objects."""
    constants: frozenset[str] = field(init=False, compare=False)
    """Symbols declared constant via ``symbol_assumptions`` (their Symbols also carry ``constant=True``)."""

    def __post_init__(self) -> None:
        params = self.params
        unsplittable = [*self.extra_unsplittable_symbols, *params.reserved_keywords]
        unsplittable += [code for code in params.symbols if len(code) > 1]
        symbol_dict = {**_base_symbol_dict(params), **sympy_symbols(unsplittable)}
        constants: set[str] = set()
        for symbol, assumption in (*self.extra_symbol_assumptions, *params.symbol_assumptions):
            # Assumptions become Symbol keyword arguments; SymPy stores any identifier.
            if not assumption.isidentifier():
                raise SymbolAssumptionError(
                    f"Assumption {assumption} for symbol {symbol} is not a valid assumption name.",
                    symbol=symbol,
                    assumption=assumption,
                )
            if assumption.lower() == "constant":
                constants.add(symbol)  # also a Symbol assumption, below
            try:
                if assumption.lower() == "function":
                    symbol_dict[symbol] = Function(symbol)
                else:
                    symbol_dict[symbol] = Symbol(symbol, **{assumption: True})
            except Exception as e:
                raise SymbolAssumptionError(
                    f"Assumption {assumption} for symbol {symbol} caused a problem.",
                    symbol=symbol,
                    assumption=assumption,
                ) from e
        object.__setattr__(self, "unsplittable_symbols", tuple(unsplittable))
        object.__setattr__(self, "symbol_dict", symbol_dict)
        object.__setattr__(self, "constants", frozenset(constants))

    @classmethod
    def from_params(
        cls,
        params: ExpressionParams,
        unsplittable_symbols: Iterable[str] = (),
        symbol_assumptions: Iterable[tuple[str, str]] = (),
    ) -> SympyParsingConfig:
        """The configuration for ``params``; extra unsplittable symbols and assumptions come first."""
        return cls(params, tuple(unsplittable_symbols), tuple(symbol_assumptions))

    def replace(self, **changes: Any) -> SympyParsingConfig:
        """A copy with some parameters changed (``config.replace(strict_syntax=True)``).

        ``extra_unsplittable_symbols`` and ``extra_symbol_assumptions`` change the
        configuration's own fields; any other name changes its ``params``.
        """
        own = {name: changes.pop(name) for name in _OWN_FIELDS if name in changes}
        params = self.params.replace(**changes) if changes else self.params
        return replace(self, params=params, **own)

    @cached_property
    def substitution_params(self) -> ExpressionParams:
        """The (narrow) substitutions :func:`parse_expression` applies itself.

        Symbol aliases are *not* substituted here: callers run
        :func:`preprocess_expression` with the task's parameters first.
        """
        return ExpressionParams(
            reserved_keywords=self.params.reserved_keywords,
            unsplittable_symbols=self.unsplittable_symbols,
            elementary_functions=self.params.elementary_functions,
        )

    def transformations(self) -> tuple[Any, ...]:
        """``parse_expr`` transformations for this configuration.

        Not cached: ``split_symbols_custom`` returns a closure, which would stop the config pickling.
        """
        # _keywords_as_names goes after auto_symbol (which leaves keywords alone, and
        # would wrap our Symbol('in') again), before the symbol splitting.
        # _percent_as_fraction goes before auto_number, which would wrap the numbers it reads.
        leading: tuple[Any, ...] = (
            _percent_as_fraction,
            lambda_notation,
            auto_symbol,
            _keywords_as_names,
            repeated_decimals,
            auto_number,
        )
        # _split_imaginary_literals goes before auto_symbol, which declares the new name j or J.
        if not self.params.complex_numbers:
            leading = (_split_imaginary_literals, *leading)
        transformations: tuple[Any, ...]
        if self.params.strict_syntax:
            transformations = (*leading, function_exponentiation)
        else:
            unsplittable = set(self.unsplittable_symbols)

            def can_split(name: str) -> bool:
                return name not in unsplittable and _token_splittable(name)

            transformations = (
                *leading,
                factorial_notation,
                convert_xor,
                function_exponentiation,
                split_symbols_custom(can_split),
                implicit_multiplication,
                convert_equals_signs,
            )
        return (*transformations, rationalize) if self.params.rationalise else transformations


def _parse_expr(expr: str, **kwargs: Any) -> Any:
    """:func:`safe_parse_expr` that rejects arithmetic on non-expressions.

    With ``{}`` read as set literals (strict syntax), inputs like
    ``{x+1}*{x-1}`` build ``Mul(FiniteSet, FiniteSet)``, and an unrecognised
    function name before its arguments (``xmax(a, b)`` without
    ``elementary_functions``) multiplies by the ``Tuple`` ``(a, b)``. SymPy
    only deprecates such arithmetic (and will reject it in future). Other
    warnings pass through.
    """
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        parsed = safe_parse_expr(expr, **kwargs)
    for warning in caught:
        if issubclass(warning.category, SymPyDeprecationWarning) and "non-Expr" in str(warning.message):
            raise ExpressionParsingError(_non_expr_message(str(warning.message), expr), expression=expr)
        warnings.warn_explicit(warning.message, warning.category, warning.filename, warning.lineno)
    return parsed


def _warning_type_name(warning: str) -> str | None:
    """The ``name`` in the first ``has type 'name'`` of a warning, if any."""
    marker = "has type '"
    index = warning.find(marker)
    while index != -1:
        start = index + len(marker)
        name, quote, _ = warning[start:].partition("'")
        if quote and name and all(char.isalnum() or char == "_" for char in name):
            return name
        index = warning.find(marker, index + 1)
    return None


def _non_expr_message(warning: str, expr: str) -> str:
    """Explain SymPy's "non-Expr arguments" warning in terms of what the learner wrote."""
    kind = getattr(sympy, type_name, None) if (type_name := _warning_type_name(warning)) else None
    if isinstance(kind, type) and issubclass(kind, Set):
        return f"Arithmetic on a set ({{...}}) is not supported in {expr!r}; use ( ) for grouping."
    if kind is Tuple:
        return (
            f"A bracketed list such as (a, b) can't be used in arithmetic in {expr!r}. "
            "If it is meant as a function's arguments, check the function's name."
        )
    return f"{expr!r} combines something that isn't a number or expression (e.g. a comparison) in arithmetic."


def _unapplied_function(expr: str, symbol_dict: Mapping[str, Any]) -> str | None:
    """The first function name in ``expr`` not followed by its bracketed arguments (``sin x``), if any."""
    try:
        tokens = [token for token in generate_tokens(StringIO(expr).readline) if token.type in (NAME, OP)]
    except (TokenError, SyntaxError):
        return None
    values = [token.string for token in tokens]
    for index, token in enumerate(tokens):
        following = _following(values, index)
        if token.type != NAME or following in _APPLIED:
            continue
        if _reads_as_letters(token.string, following, symbol_dict):
            continue  # read as letters (see _keywords_as_names)
        obj = symbol_dict[token.string] if token.string in symbol_dict else MATH_NAMESPACE.get(token.string)
        if callable(obj) and not isinstance(obj, Basic):
            return token.string
    return None


_LITERAL_PREFIX_LETTERS = frozenset("xXbBoO")
_ASCII_DIGITS = frozenset("0123456789")


def _starts_number(expr: str, index: int) -> bool:
    """Whether a number written at ``index`` would start there, not continue a name or another number."""
    if index == 0:
        return True
    previous = expr[index - 1]
    return not (previous.isalnum() or previous in "_.")


def _extra_zeros_end(expr: str, index: int) -> int:
    """The end of the extra leading zeros of a number starting at ``index``; ``index`` itself if it has none.

    The zeros (and ``_`` separators) before another digit are extra (``007``,
    ``0_7``), and all but the last of a run of zeros (``000``, ``00.5``).
    """
    if expr[index] != "0" or not _starts_number(expr, index):
        return index
    run_end = next((end for end in range(index, len(expr)) if expr[end] not in "0_"), len(expr))
    if expr[run_end : run_end + 1] in _ASCII_DIGITS:
        return run_end
    if expr[run_end - 1] == "0":
        return run_end - 1
    return index


def _without_leading_zeros(expr: str) -> str:
    """Drop a number's extra leading zeros: ``007`` is ``7`` and ``00.5`` is ``0.5``.

    Python rejects an integer written with leading zeros (``007``, ``0_7``) as a
    syntax error; a learner means the number. A float can already have them, and
    dropping zeros never changes a value. Zeros inside a name or after a decimal
    point (``x007``, ``1.007``) are left alone.
    """
    kept: list[str] = []
    skip_to = 0
    for index, char in enumerate(expr):
        if index < skip_to:
            continue
        skip_to = _extra_zeros_end(expr, index)
        if skip_to == index:
            kept.append(char)
    return "".join(kept)


def _starts_literal_prefix(expr: str, index: int) -> bool:
    """Whether a number starts at ``index`` with ``0`` and then ``x``, ``b`` or ``o`` (any case)."""
    if expr[index] != "0" or expr[index + 1 : index + 2] not in _LITERAL_PREFIX_LETTERS:
        return False
    return _starts_number(expr, index)


def _separate_literal_prefixes(expr: str) -> str:
    """Put a space between a number's leading ``0`` and an ``x``, ``b`` or ``o`` straight after it.

    Python reads ``0xa``, ``0b11`` and ``0o7`` as hexadecimal, binary and octal
    literals (10, 3 and 7), and ``0x-y`` as a malformed one. A learner means
    ``0`` times a name, so ``0x-y-2z=1`` is ``0*x-y-2z=1``, and with strict
    syntax ``0xa`` is a syntax error, like ``2xa``. A ``0`` inside a name or a
    number (``x0x``, ``a_0x``, ``10x``, ``1.0x``) is left alone.
    """
    return "".join(f"{char} " if _starts_literal_prefix(expr, index) else char for index, char in enumerate(expr))


def _parse_one(expr: str, config: SympyParsingConfig, transformations: tuple[Any, ...]) -> Basic:
    expr = _separate_literal_prefixes(_without_leading_zeros(expr))
    if not config.params.strict_syntax:
        expr = convert_bracket_notation(expr)
    try:
        expr = convert_angle_notation(expr)
        expr = _substitute_names(apply_convention(expr, config.params.convention), config)
        logger.debug("parse: convention %s and names applied: %r", config.params.convention, expr)
        parsed = _evaluate(expr, config, transformations)
        logger.debug("parse %r -> %s", expr, parsed)
        return parsed
    except RecursionError as e:
        raise ExpressionParsingError(TOO_DEEP_MESSAGE, expression=expr) from e
    except Exception as e:
        function = _unapplied_function(expr, config.symbol_dict)
        if function is not None:
            raise ExpressionParsingError(
                f"{function} is a function, so its argument needs brackets: {function}(...)", expression=expr
            ) from e
        if isinstance(e, ExpressionParsingError):
            raise
        # Tokenizer, convention-parser and evaluation failures all mean "not a valid expression".
        raise ExpressionParsingError(f"Failed to parse expression {expr!r}: {e}", expression=expr) from e


def _substitute_names(expr: str, config: SympyParsingConfig) -> str:
    """Pad unsplittable symbols and function names, and spell out Greek letters.

    Numbers in scientific notation are left as written (see :func:`substitute_outside_numbers`).
    """
    # The polar names are padded too, so no Greek letter or function name is found inside them.
    names = (*config.unsplittable_symbols, POLAR_RADIANS, POLAR_DEGREES)
    substitutions: list[Substitution] = [(name, f" {name} ") for name in names]
    substitutions += greek_symbol_substitutions(expr)
    if config.params.elementary_functions:
        substitutions += elementary_function_substitutions(expr)
    return " ".join(substitute_outside_numbers(expr, sorted_substitutions(substitutions)).split())


def _evaluate(expr: str, config: SympyParsingConfig, transformations: tuple[Any, ...]) -> Basic:
    symbol_dict = dict(config.symbol_dict)
    sides = split_equation(expr, ExpressionParsingError)
    parsed: Any
    if len(sides) == 2:
        # Each side as if it were a whole expression: unevaluated unless simplifying
        # (evaluating 9**9**9 = x would never finish).
        lhs, rhs = (_parse_side(side, config, transformations, symbol_dict) for side in sides)
        parsed = Equality(lhs, rhs, evaluate=False)
    else:
        parsed = _parse_side(expr, config, transformations, symbol_dict)
    if not isinstance(parsed, Basic):
        raise ExpressionParsingError(f"Failed to parse Sympy expression `{expr}`", expression=expr)
    return parsed


def _parse_side(
    expr: str, config: SympyParsingConfig, transformations: tuple[Any, ...], symbol_dict: dict[str, Any]
) -> Any:
    """An expression (or one side of an equation): simplified, or else left unevaluated."""
    unevaluated = _parse_expr(expr, transformations=transformations, local_dict=symbol_dict, evaluate=False)
    if not config.params.simplify:
        return unevaluated
    if isinstance(unevaluated, Basic):
        check_evaluation_cost(unevaluated, expr)
    parsed = _parse_expr(expr, transformations=transformations, local_dict=symbol_dict)
    return parsed.simplify() if isinstance(parsed, Basic) else parsed


def parse_expressions(expr: str, config: SympyParsingConfig) -> tuple[Basic, ...]:
    """Parse a (preprocessed) response into the SymPy expressions it stands for.

    Usually one, but ``{a, b}`` and ``±`` stand for several. They come in the
    order written, each once. ``a = b`` gives an unevaluated ``Equality``.
    Raises :class:`ExpressionParsingError` for text longer than :data:`MAX_INPUT_LENGTH`.
    """
    check_input_length(expr)
    transformations = config.transformations()
    parsed = (
        _parse_one(text, config, transformations) for text in create_expression_set(expr, config.substitution_params)
    )
    return tuple(dict.fromkeys(parsed))


def parse_expression(expr: str, config: SympyParsingConfig) -> Basic:
    """Parse a (preprocessed) response that stands for one expression (see :func:`parse_expressions`).

    Raises :class:`ExpressionParsingError` if it stands for several (``{a, b}`` or ``±``).
    """
    expressions = parse_expressions(expr, config)
    if len(expressions) > 1:
        raise ExpressionParsingError(
            f"{expr!r} stands for {len(expressions)} expressions, not one; use parse_expressions.", expression=expr
        )
    return expressions[0]
