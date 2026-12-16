"""Text substitution: replacing aliases with canonical names before parsing."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ._scanning import Match, find_matching_parenthesis, replace_matches
from .errors import ExpressionParsingError
from .numbers import plain_number_end, scientific_notation_spans
from .symbol_tables import (
    ALWAYS_FUNCTIONS,
    ELEMENTARY_FUNCTIONS,
    EMBEDDABLE_FUNCTION_NAMES,
    GREEK_SYMBOLS,
    MINUS_PLUS,
    PLUS_MINUS,
    ROOT_SIGNS,
    SUPERSCRIPTS,
    UNICODE_OPERATORS,
    VULGAR_FRACTIONS,
)

if TYPE_CHECKING:
    from .params import ExpressionParams


@dataclass(frozen=True)
class FunctionName:
    """An original that only matches when applied: followed (after any spaces) by ``(``, ``^`` or ``**``.

    So ``re(z)``, ``xre(z)`` and ``re^2(z)`` match but ``area`` doesn't. A
    whole-word test would not be reliable: each substitution pass pads the
    names it replaces (``interval`` becomes ``int Erval``), so a later pass
    would see word boundaries the learner never wrote.
    """

    text: str

    def matches(self, string: str, index: int) -> bool:
        if not string.startswith(self.text, index):
            return False
        end = index + len(self.text)
        while end < len(string) and string[end] == " ":  # not string[end:].lstrip(): that copies the rest
            end += 1
        return string.startswith(("(", "^", "**"), end)


Substitution = tuple[str | FunctionName, str]
"""``(original, replacement)``; a :class:`FunctionName` original only matches where it is applied."""


def _original_text(original: str | FunctionName) -> str:
    return original.text if isinstance(original, FunctionName) else original


def substitutions_sort_key(pair: Substitution) -> tuple[int, int]:
    """Longer originals first; among equal ones, longer replacements first."""
    return -len(_original_text(pair[0])), -len(pair[1])


def sorted_substitutions(substitutions: Sequence[Substitution]) -> list[Substitution]:
    """De-duplicated and sorted by :func:`substitutions_sort_key`.

    Ties are broken by content, so the order never depends on the hash seed.
    """

    def key(pair: Substitution) -> tuple[int, int, str, bool, str]:
        return (*substitutions_sort_key(pair), _original_text(pair[0]), isinstance(pair[0], FunctionName), pair[1])

    return sorted(set(substitutions), key=key)


def substitute(string: str, substitutions: Sequence[Substitution]) -> str:
    """Replace each occurrence of a substitution's original with its replacement.

    The input is scanned left to right; at each position the first matching
    substitution is applied and its replacement is not scanned again. So
    order only matters when originals overlap at the same position, where
    sorting with :func:`sorted_substitutions` (longest first) is usually
    what you want. Examples::

        substitute("abc bc c", [("abc", "p"), ("bc", "q"), ("c", "r")])  -> "p q r"
        substitute("p bc c", [("p", "abc"), ("bc", "q"), ("c", "r")])    -> "abc q r"
        substitute("sin(x) sinx", [(FunctionName("sin"), "S")])          -> "S(x) sinx"
    """
    # Only substitutions whose original starts with the character at hand can match there:
    # trying all of them at every position made long inputs slow (length x substitutions).
    # Each list keeps the substitutions' order, so the first match is the same.
    by_first: dict[str, list[tuple[int, Substitution]]] = {}
    always: list[tuple[int, Substitution]] = []  # empty originals
    for k, substitution in enumerate(substitutions):
        text = _original_text(substitution[0])
        if text:
            by_first.setdefault(text[0], []).append((k, substitution))
        else:
            always.append((k, substitution))
    if always:
        for first, candidates in by_first.items():
            by_first[first] = sorted([*candidates, *always], key=lambda candidate: candidate[0])

    pieces: list[str] = []
    done = index = 0
    while index < len(string):
        for _, (original, replacement) in by_first.get(string[index], always):
            if isinstance(original, FunctionName):
                match = original.matches(string, index)
                length = len(original.text)
            else:
                match = string.startswith(original, index)
                length = len(original)
            if match:
                pieces += [string[done:index], replacement]
                index = done = index + length
                break
        else:
            index += 1
    pieces.append(string[done:])
    return "".join(pieces)


def substitute_outside_numbers(string: str, substitutions: Sequence[Substitution]) -> str:
    """:func:`substitute`, leaving numbers in scientific notation as written.

    Python reads ``2e3`` as 2000, so its ``e`` is not a name: not Euler's
    number (``elementary_functions``), and not a task's symbol ``e``.

    Raises :class:`ExpressionParsingError` if one has a fractional exponent
    (``2e3.5``), which Python would read as ``2e3`` times ``.5``.
    """
    pieces: list[str] = []
    done = 0
    for start, end in scientific_notation_spans(string):
        if string.startswith(".", end) and string[end + 1 : end + 2].isdecimal():
            raise ExpressionParsingError(
                f"The exponent in {string[start:end]}{string[end : end + 2]}... must be a whole number, in {string!r}.",
                expression=string,
            )
        pieces += [substitute(string[done:start], substitutions), string[start:end]]
        done = end
    pieces.append(substitute(string[done:], substitutions))
    return "".join(pieces)


def greek_symbol_substitutions(expr: str) -> list[Substitution]:
    """Substitutions padding Greek names, and mapping Greek letters to names, found in ``expr``."""
    return _named_substitutions(GREEK_SYMBOLS, expr, " {} ")


def elementary_function_substitutions(expr: str) -> list[Substitution]:
    """Substitutions padding function names, and mapping aliases to names, found in ``expr``.

    Names that are common inside ordinary words (``re`` in ``area``, ``int``
    in ``interval``; see :data:`EMBEDDABLE_FUNCTION_NAMES`) only count where
    they read as a function (see :class:`FunctionName`).
    """
    return _named_substitutions(ELEMENTARY_FUNCTIONS, expr, " {} ")


def _function_original(text: str) -> str | FunctionName:
    return FunctionName(text) if text.casefold() in EMBEDDABLE_FUNCTION_NAMES else text


def _always_function_original(text: str, symbol_aliases: set[str]) -> str | FunctionName:
    """An :data:`ALWAYS_FUNCTIONS` spelling; one the task also uses as an alias only matches where applied."""
    if text in symbol_aliases:
        return FunctionName(text)
    return _function_original(text)


def _named_substitutions(table: Sequence[tuple[str, Sequence[str]]], expr: str, padding: str) -> list[Substitution]:
    """``(spelling, padded name)`` for each name and alias in ``table`` found in ``expr``."""
    replacement = padding.format
    return [
        (_function_original(spelling), replacement(name))
        for name, aliases in table
        for spelling in (name, *aliases)
        if spelling in expr
    ]


_UNICODE_OPERATOR_TABLE = str.maketrans(dict(UNICODE_OPERATORS))


def normalise_unicode_operators(expr: str) -> str:
    """Write Unicode notation in ASCII: ``−`` → ``-``, ``×``/``·`` → ``*``, ``÷`` → ``/``, ``x²`` → ``x**(2)``.

    Also ``∞`` → ``oo``, vulgar fractions (``½`` → ``Rational(1,2)``, and
    ``1½`` → ``(1+Rational(1,2))``, a mixed number) and roots (``√x`` →
    ``sqrt(x)``, ``∛x`` → ``cbrt(x)``, ``∜x`` → ``(x)**Rational(1,4)``). Only notation
    with one unambiguous meaning (see :data:`UNICODE_OPERATORS`,
    :data:`SUPERSCRIPTS`, :data:`VULGAR_FRACTIONS` and :data:`ROOT_SIGNS`);
    other characters are left for parsing to report.
    """
    expr = replace_matches(expr.translate(_UNICODE_OPERATOR_TABLE), _superscript_run)
    return _rewrite_roots(replace_matches(expr, _vulgar_fraction))


def _after_name_or_number(expr: str, index: int) -> bool:
    """Whether ``expr[index]`` follows a name, number or ``)``, so text put there needs a space before it."""
    return index > 0 and (expr[index - 1].isalnum() or expr[index - 1] in "_)")


def _number_start(expr: str, index: int) -> int:
    """Where the whole number ending at ``index`` starts (``index`` if none ends there, or it ends a name: ``x2``)."""
    start = next((k + 1 for k in range(index - 1, -1, -1) if not expr[k].isdecimal()), 0)
    if start > 0 and (expr[start - 1].isalpha() or expr[start - 1] in "_."):
        return index
    return start


def _vulgar_fraction(expr: str, index: int) -> Match | None:
    """Finder for :func:`replace_matches`: the first vulgar fraction at or after ``index``, as ``Rational(n,d)``.

    After a whole number it makes a mixed number: ``1½`` is ``(1+Rational(1,2))``.
    Elsewhere a space keeps it a separate term (``x½`` is ``x Rational(1,2)``).
    """
    position = next((k for k in range(index, len(expr)) if expr[k] in VULGAR_FRACTIONS), None)
    if position is None:
        return None
    fraction = VULGAR_FRACTIONS[expr[position]].sympy_text
    start = max(_number_start(expr, position), index)
    if start < position:
        return start, position + 1, f"({expr[start:position]}+{fraction})"
    if _after_name_or_number(expr, position):
        fraction = " " + fraction
    return position, position + 1, fraction


def _rewrite_roots(expr: str) -> str:
    """Each root sign and its radicand as a function call: ``√x`` → ``sqrt(x)`` (see :func:`_radicand_end`).

    Rewritten right to left, so a radicand may itself be a root (``√√x``).
    A root sign without a radicand is left for parsing to report.
    """
    for index in reversed([k for k, char in enumerate(expr) if char in ROOT_SIGNS]):
        start = len(expr) - len(expr[index + 1 :].lstrip(" "))
        end = _radicand_end(expr, start)
        if end is None:
            continue
        opening, closing = ROOT_SIGNS[expr[index]]
        space = " " if _after_name_or_number(expr, index) else ""
        expr = f"{expr[:index]}{space}{opening}{expr[start:end]}{closing}{expr[end:]}"
    return expr


def _radicand_end(expr: str, start: int) -> int | None:
    """Where the radicand starting at ``start`` ends, if there is one.

    One bracketed group, number or name (with a function call's arguments:
    ``√sin(x)``), and any power of it, which binds tighter: ``√x²`` is ``√(x²)``.
    """
    end = _operand_end(expr, start)
    if end is None:
        return None
    mark = next((mark for mark in ("**", "^") if expr.startswith(mark, end)), None)
    if mark is None:
        return end
    exponent_start = end + len(mark) + (1 if expr.startswith("-", end + len(mark)) else 0)
    exponent_end = _operand_end(expr, exponent_start)
    return end if exponent_end is None else exponent_end


def _operand_end(expr: str, start: int) -> int | None:
    """Where the bracketed group, number or name (and its call's arguments) at ``start`` ends, if there is one."""
    if expr.startswith("(", start):
        close = find_matching_parenthesis(expr, start)
        return None if close < 0 else close + 1
    number_end = plain_number_end(expr, start)
    if number_end is not None:
        return number_end
    if start >= len(expr) or not (expr[start].isalpha() or expr[start] == "_"):
        return None
    name_end = next((k for k in range(start + 1, len(expr)) if not (expr[k].isalnum() or expr[k] == "_")), len(expr))
    if expr.startswith("(", name_end) and (close := find_matching_parenthesis(expr, name_end)) >= 0:
        return close + 1
    return name_end


def _superscript_run(expr: str, index: int) -> Match | None:
    """Finder for :func:`replace_matches`: the first run of superscripts at or after ``index``, as a power."""
    start = next((k for k in range(index, len(expr)) if expr[k] in SUPERSCRIPTS), None)
    if start is None:
        return None
    end = start
    while end < len(expr) and expr[end] in SUPERSCRIPTS:
        end += 1
    # The power replaces any spaces before the run, and a redundant ^ or ** before those (x^²).
    before = expr[index:start].rstrip(" ")
    before = before.removesuffix("^") if before.endswith("^") else before.removesuffix("**")
    return index + len(before), end, "**(" + "".join(SUPERSCRIPTS[char] for char in expr[start:end]) + ")"


def substitute_input_symbols(expr: str, params: ExpressionParams) -> str:
    """Replace symbol aliases (and related spellings) with symbol codes.

    Covers the task's ``symbols`` and legacy ``input_symbols``, ``±``/``∓``
    text, and (with ``elementary_functions``) function and Greek aliases;
    ``lambda`` becomes ``lamda``, a Python keyword's usual stand-in (other
    keywords are handled when parsing). Longer originals take precedence.
    Unicode operators are written in ASCII first (see
    :func:`normalise_unicode_operators`).
    """
    expr = normalise_unicode_operators(expr)

    substitutions: list[Substitution] = [(name, name) for name in params.reserved_keywords]
    substitutions += [(name, name) for name in params.unsplittable_symbols]
    if params.plus_minus is not None:
        substitutions.append((params.plus_minus, PLUS_MINUS))
    if params.minus_plus is not None:
        substitutions.append((params.minus_plus, MINUS_PLUS))

    symbol_aliases = {alias for spec in params.symbols.values() for alias in spec.aliases}
    if params.elementary_functions:
        for table, original in ((ELEMENTARY_FUNCTIONS, _function_original), (GREEK_SYMBOLS, str)):
            for name, aliases in table:
                spellings = [spelling for spelling in (name, *aliases) if spelling in expr]
                if name in ALWAYS_FUNCTIONS:
                    # Applied, still the function; on its own, the task's symbol.
                    substitutions += [
                        (_always_function_original(spelling, symbol_aliases), " " + name) for spelling in spellings
                    ]
                    continue
                if name in symbol_aliases:
                    continue  # the task uses this name for one of its own symbols
                spellings = [spelling for spelling in spellings if spelling not in symbol_aliases]
                substitutions += [(original(spelling), " " + name) for spelling in spellings]

    for code, spec in params.symbols.items():
        substitutions.append((code, code))
        substitutions += [(alias, code) for alias in spec.aliases]

    # Legacy [code, [alternatives]] symbol definitions
    for code, alternatives in params.input_symbols:
        substitutions.append((code, code))
        substitutions += [(alternative, code) for alternative in alternatives]

    # 'lambda' is a Python keyword: never substitute it back in. Only the whole
    # name: longer names such as 'lambda_1' are valid identifiers and must
    # match their codes in params.symbols.
    substitutions = [
        (original, "lamda" if replacement == "lambda" else replacement) for original, replacement in substitutions
    ]

    return " ".join(substitute_outside_numbers(expr, sorted_substitutions(substitutions)).split())
