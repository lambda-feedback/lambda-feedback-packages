"""String-level preprocessing of responses before they are parsed."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ._scanning import CLOSING_BRACKETS, GROUPING, OPENING_BRACKETS, Match, find_matching_parenthesis, replace_matches
from .errors import AbsoluteValueNotationError, BracketNotationError, ExpressionParsingError
from .substitution import substitute_input_symbols
from .symbol_tables import ANGLE_SIGN, DEGREE_SIGN, MINUS_PLUS, PLUS_MINUS, POLAR_DEGREES, POLAR_RADIANS

if TYPE_CHECKING:
    from .params import ExpressionParams

logger = logging.getLogger(__name__)

_BRACKET_PAIRS = dict(zip(CLOSING_BRACKETS, OPENING_BRACKETS, strict=True))


def split_equation(expr: str, error: type[ExpressionParsingError]) -> list[str]:
    """``[expr]``, or ``[lhs, rhs]`` for an equation; raises ``error`` for more than one ``=``."""
    sides = expr.split("=")
    if len(sides) > 2:
        raise error(f"An expression can contain at most one '=': {expr}", expression=expr)
    return sides


def has_matching_brackets(expr: str) -> bool:
    """True if every ``(``, ``[``, ``{`` is closed by the same kind, correctly nested.

    Mismatched kinds (e.g. the ``[x+y)`` of interval notation) and unbalanced
    brackets are rejected.
    """
    stack = []
    for char in expr:
        if char in OPENING_BRACKETS:
            stack.append(char)
        elif char in CLOSING_BRACKETS and (not stack or stack.pop() != _BRACKET_PAIRS[char]):
            return False
    return not stack


def is_multiple_answers_wrapper(expr: str) -> bool:
    """True if ``expr`` as a whole is one top-level ``{...}``: a set of acceptable answers.

    Braces that merely sit at both ends (e.g. ``{x+1}*{x-2}``) don't count.
    """
    stripped = expr.strip()
    if not (stripped.startswith("{") and stripped.endswith("}")):
        return False
    return find_matching_parenthesis(stripped, 0, delimiters=("{", "}")) == len(stripped) - 1


def create_expression_set(expr: str, params: ExpressionParams) -> list[str]:
    """Expand a response into the expressions it stands for.

    A top-level ``{a, b}`` gives one expression per element, and ``±``/``∓``
    (``plus_minus``/``minus_plus``) give both signs. Symbol aliases are
    substituted. The result is de-duplicated, in first-seen order.
    """
    if is_multiple_answers_wrapper(expr):
        parts = [part.strip() for part in _split_top_level(expr.strip()[1:-1])]
    else:
        parts = [expr]
    expanded: dict[str, None] = {}
    for original in parts:
        # substitute_input_symbols also writes params.plus_minus/minus_plus as PLUS_MINUS/MINUS_PLUS.
        expr = substitute_input_symbols(original, params)
        expanded.update(dict.fromkeys(expand_plus_minus(expr)))
    return list(expanded)


def expand_plus_minus(expr: str) -> list[str]:
    """Both signs of an expression containing ``plus_minus``/``minus_plus`` (otherwise just ``expr``)."""
    if PLUS_MINUS not in expr and MINUS_PLUS not in expr:
        return [expr]
    signed = (
        expr.replace(PLUS_MINUS, plus_minus).replace(MINUS_PLUS, minus_plus).strip()
        for plus_minus, minus_plus in (("+", "-"), ("-", "+"))
    )
    return [s.lstrip("+").strip() for s in signed]


def _split_top_level(text: str) -> list[str]:
    """Split ``text`` at the commas that aren't inside brackets."""
    parts = []
    depth = start = 0
    for index, char in enumerate(text):
        if char in OPENING_BRACKETS:
            depth += 1
        elif char in CLOSING_BRACKETS:
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(text[start:index])
            start = index + 1
    parts.append(text[start:])
    return parts


def convert_bracket_notation(expr: str) -> str:
    """Accept ``[]`` and ``{}`` as grouping brackets by rewriting them as ``()``.

    SymPy reserves ``[]`` and ``{}`` for lists and sets. A ``{}`` spanning the
    whole expression is kept, as it denotes a set of acceptable answers (see
    :func:`create_expression_set`). Brackets must be closed with the same
    kind: for mismatched brackets (e.g. ``[x+y)``) a :class:`BracketNotationError`
    is raised, carrying the same rewrite as a best-effort guess (often still
    parseable, since a wrong-*kind* mismatch is fixed by the rewrite itself).
    """
    matched = has_matching_brackets(expr)
    guess = expr.replace("[", "(").replace("]", ")")
    if not (matched and is_multiple_answers_wrapper(guess)):
        guess = guess.replace("{", "(").replace("}", ")")
    if not matched:
        raise BracketNotationError(guess, original=expr)
    return guess


def _classify_pipes(expr: str) -> tuple[list[int], list[int], list[int]]:
    """Positions of the ``|`` that open, close, or could do either (``a|b``, ``)|(``), each ascending."""

    def grouping(char: str) -> bool:
        return char.isalnum() or char in GROUPING

    starts = [0] if expr.startswith("|") else []
    ends: list[int] = []
    ambiguous: list[int] = []
    for i in range(1, len(expr) - 1):
        if expr[i] != "|":
            continue
        if grouping(expr[i - 1]) and not grouping(expr[i + 1]):
            ends.append(i)
        elif grouping(expr[i + 1]) and not grouping(expr[i - 1]):
            starts.append(i)
        else:
            ambiguous.append(i)
    if expr.endswith("|"):
        ends.append(len(expr) - 1)
    return starts, ends, ambiguous


def _resolve_ambiguous(chars: list[str], starts: list[int], ends: list[int], ambiguous: list[int]) -> None:
    """Make each ambiguous ``|`` in ``chars`` open or close, from the nearest ``|`` before it.

    After a closing one it opens; after an opening one it closes; after another
    ambiguous one, a run of them alternates, starting with opening.
    """
    latest_start = latest_end = previous_ambiguous = -1
    next_start = next_end = 0  # indices into starts/ends, advanced as the scan moves right
    ambiguous_seen = 0
    for i in ambiguous:
        while next_start < len(starts) and starts[next_start] < i:
            latest_start = starts[next_start]
            next_start += 1
        while next_end < len(ends) and ends[next_end] < i:
            latest_end = ends[next_end]
            next_end += 1
        latest = max(latest_start, latest_end, previous_ambiguous)
        # chars[i - 1] may already be a replacement ("Abs(" or ")"), which is not alphanumeric
        opening = "*Abs(" if chars[i - 1].isalnum() else "Abs("
        if latest == latest_end:
            chars[i] = opening
        elif latest == previous_ambiguous:
            chars[i] = opening if ambiguous_seen % 2 == 0 else ")"
            ambiguous_seen += 1
        else:
            chars[i] = ")"
        previous_ambiguous = i


def convert_absolute_notation(expr: str, *, name: str | None = None) -> str:
    """Rewrite ``|x|`` as ``Abs(x)``.

    Nested ``|`` cannot be handled: each ``|`` is paired with the closest one
    to its right, and an :class:`AbsoluteValueNotationError` (naming ``name``,
    e.g. ``"response"``, if given) is raised, carrying the best guess, when
    that pairing was ambiguous or a ``|`` is left unpaired.
    """
    n_pipes = expr.count("|")
    if n_pipes == 0:
        return expr
    if n_pipes == 2:
        # Always one pair, whatever surrounds it: the general rules would make a|b|c "a*Abs(b*Abs(c".
        first = expr.index("|")
        second = expr.index("|", first + 1)
        return f"{expr[:first]}Abs({expr[first + 1 : second]}){expr[second + 1 :]}"
    starts, ends, ambiguous = _classify_pipes(expr)
    chars = list(expr)
    for i in starts:
        chars[i] = "Abs("
    for i in ends:  # after starts: a lone "|" is both, and becomes ")"
        chars[i] = ")"
    _resolve_ambiguous(chars, starts, ends, ambiguous)
    expr = "".join(chars)
    if ambiguous or n_pipes % 2:
        raise AbsoluteValueNotationError(expr, name=name)
    return expr


_TERM_SEPARATORS = "=,"
_SIGNS = "+-"


def _is_exponent_sign(expr: str, index: int) -> bool:
    """True for the sign of a number's exponent (the ``-`` of ``1e-3``)."""
    if index < 2 or expr[index - 1] not in "eE":
        return False
    return expr[index - 2].isdecimal() or expr[index - 2] == "."


def _ends_term(expr: str, index: int) -> bool:
    """True if ``expr[index]`` separates terms: ``=``, ``,``, or a ``+``/``-`` that isn't an exponent's."""
    char = expr[index]
    if char in _TERM_SEPARATORS:
        return True
    return char in _SIGNS and not _is_exponent_sign(expr, index)


def _angle_error(expr: str, problem: str) -> ExpressionParsingError:
    return ExpressionParsingError(f"{problem} in {expr!r}; write polar form as r∠θ, e.g. 5∠0.8.", expression=expr)


def _magnitude_start(expr: str, angle: int) -> int:
    """Where the magnitude before the ``∠`` at ``angle`` starts: after the term separator or bracket before it."""
    depth = 0
    for index in range(angle - 1, -1, -1):
        char = expr[index]
        if char in CLOSING_BRACKETS:
            depth += 1
        elif char in OPENING_BRACKETS:
            if depth == 0:
                return index + 1
            depth -= 1
        elif depth == 0 and _ends_term(expr, index):
            return index + 1
    return 0


def _angle_end(expr: str, start: int) -> int:
    """Where the angle after a ``∠`` (starting at ``start``) ends: at the next term separator or closing bracket."""
    first = len(expr) - len(expr[start:].lstrip(" "))
    if expr.startswith(tuple(_SIGNS), first):
        first += 1  # the angle's own sign (2∠-0.5)
    depth = 0
    for index in range(first, len(expr)):
        char = expr[index]
        if char in OPENING_BRACKETS:
            depth += 1
        elif char in CLOSING_BRACKETS:
            if depth == 0:
                return index
            depth -= 1
        elif depth == 0 and char == ANGLE_SIGN:
            raise _angle_error(expr, "A term can only contain one ∠")
        elif depth == 0 and _ends_term(expr, index):
            return index
    return len(expr)


def _polar_call(magnitude: str, angle: str) -> str:
    """``polar__radians((r), (θ))``, or ``polar__degrees((r), (θ))`` for an angle ending in ``°``.

    Each argument is bracketed so an implicit-multiplication convention groups within it, not across the comma.
    """
    if angle.endswith(DEGREE_SIGN):
        return f"{POLAR_DEGREES}(({magnitude}), ({angle.removesuffix(DEGREE_SIGN).rstrip()}))"
    return f"{POLAR_RADIANS}(({magnitude}), ({angle}))"


def _polar_form(expr: str, index: int) -> Match | None:
    """Finder for :func:`replace_matches`: the first ``r∠θ`` at or after ``index``, as a polar call."""
    angle = expr.find(ANGLE_SIGN, index)
    if angle < 0:
        return None
    start = _magnitude_start(expr, angle)
    if start < index:
        raise _angle_error(expr, "A term can only contain one ∠")
    end = _angle_end(expr, angle + 1)
    magnitude = expr[start:angle].strip()
    angle_text = expr[angle + 1 : end].strip()
    if not magnitude:
        raise _angle_error(expr, "∠ needs a magnitude before it")
    if not angle_text.removesuffix(DEGREE_SIGN).strip():
        raise _angle_error(expr, "∠ needs an angle after it")
    first = start + len(expr[start:angle]) - len(expr[start:angle].lstrip())
    return first, end, _polar_call(magnitude, angle_text)


def convert_angle_notation(expr: str) -> str:
    """Rewrite polar (phasor) notation ``r∠θ`` as ``polar__radians((r), (θ))``, which parses as ``r*exp(I*θ)``.

    The angle is in radians, or in degrees if it ends in ``°`` (``5∠30°``
    becomes ``polar__degrees((5), (30))``). The magnitude runs back to the
    nearest ``+``, ``-``, ``=`` or ``,`` (or the start of its bracketed
    group), and the angle, after an optional sign, forward to the next one
    (or the end of the group): ``3+2∠pi/4`` is ``3 + 2∠(pi/4)``, and ``-2∠1``
    is ``-(2∠1)``. An exponent's sign (``1e-3``) doesn't end either. Raises
    :class:`ExpressionParsingError` for a missing magnitude or angle, or
    more than one ``∠`` in a term (``2∠1∠3``).
    """
    if ANGLE_SIGN not in expr:
        return expr
    return replace_matches(expr, _polar_form)


def preprocess_expression(expr: str, params: ExpressionParams, *, name: str | None = None) -> str:
    """Substitute symbol aliases and rewrite bracket and absolute-value notation.

    ``name`` (e.g. ``"response"``), if given, identifies what's being
    preprocessed in raised exceptions. Both bracket and absolute-value notation are always
    attempted, in sequence, and the resulting best-effort rewrite is always
    computed even when raising; a :class:`BracketNotationError` takes
    precedence over an :class:`AbsoluteValueNotationError` when both apply.
    """
    original = expr.strip()
    expr = substitute_input_symbols(original, params)
    logger.debug("preprocess %r: aliases substituted: %r", original, expr)
    bracket_error: BracketNotationError | None = None
    if not params.strict_syntax:
        try:
            expr = convert_bracket_notation(expr)
        except BracketNotationError as exc:
            expr = exc.expression
            bracket_error = exc
            logger.debug("preprocess %r: mismatched brackets, best guess %r", original, expr)
    try:
        expr = convert_absolute_notation(expr, name=name)
    except AbsoluteValueNotationError as exc:
        expr = exc.expression
        logger.debug("preprocess %r: ambiguous |...|, best guess %r", original, expr)
        if bracket_error is None:
            raise
    if bracket_error is not None:
        raise BracketNotationError(expr, original=original)
    logger.debug("preprocess %r -> %r", original, expr)
    return expr
