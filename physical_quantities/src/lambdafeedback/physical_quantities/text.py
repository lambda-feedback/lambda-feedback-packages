"""Cleaning up a quantity response's text before it is parsed (whitespace, product signs, LaTeX), and checks on it."""

from __future__ import annotations

from functools import cache
from string import ascii_letters
from typing import NamedTuple

from lambdafeedback.expression_parsing import UNICODE_OPERATORS

from .data import ALL_UNITS, CELSIUS_SYMBOL, FAHRENHEIT_SYMBOL, SI_PREFIXES, AnyUnit, units_in

# Product signs as in expression parsing (·, ⋅, ∙, ×), and zero-width characters dropped.
PRODUCT_SIGNS = str.maketrans(
    {
        **{sign: "*" for sign, ascii_sign in UNICODE_OPERATORS.items() if ascii_sign == "*"},
        **dict.fromkeys("\u200b\u200c\u200d\ufeff"),
    }
)
_LETTERS = frozenset(ascii_letters)
_UPRIGHT_COMMANDS = ("mathrm", "text", "textrm", "operatorname")


def _is_word_character(char: str) -> bool:
    return char.isalnum() or char == "_"


def called_names(expr: str) -> list[str]:
    """The names followed by ``(`` (function calls) in ``expr``; a name starts with an ASCII letter or ``_``."""
    names = []
    bracket = expr.find("(")
    while bracket != -1:
        end = bracket
        while end > 0 and expr[end - 1].isspace():
            end -= 1
        start = end
        while start > 0 and _is_word_character(expr[start - 1]):
            start -= 1
        while start < end and not (expr[start] in ascii_letters or expr[start] == "_"):
            start += 1
        if start < end:
            names.append(expr[start:end])
        bracket = expr.find("(", bracket + 1)
    return names


def collapse_whitespace(text: str) -> str:
    """Each run of whitespace in ``text`` as one space (including at either end)."""
    collapsed = " ".join(text.split())
    if text[:1].isspace():
        collapsed = " " + collapsed
    if text[-1:].isspace() and collapsed != " ":
        collapsed += " "
    return collapsed


_DEGREE_MARKS = ("°", "^{\\circ}", "^\\circ", "\\degree", "degrees", "degree", "deg")
"""Ways to write "degree" before a temperature scale's letter (where one starts another, the longer first)."""
_SCALE_WORDS = (("Celsius", "C"), ("celsius", "C"), ("Fahrenheit", "F"), ("fahrenheit", "F"), ("C", "C"), ("F", "F"))
"""A temperature scale written after a degree mark, and its letter."""
_SCALE_SIGNS = {"℃": "C", "℉": "F"}
_SCALE_SYMBOLS = {"C": CELSIUS_SYMBOL, "F": FAHRENHEIT_SYMBOL}
"""Each scale's unit symbol."""
_POLAR_MARKS = ("∠", "\\angle")
_UNAMBIGUOUS_SYMBOLS = frozenset(_SCALE_SYMBOLS.values())
"""Unit symbols that can't be a value's letters, so are checked against the selected unit sets."""
_NO_SPACE_BEFORE_UNIT = " (*/"


class _ScaleMark(NamedTuple):
    """A temperature scale written in the text (``°C``, ``degrees F``): where it starts and ends, and its letter."""

    start: int
    end: int
    scale: str


def _scale_after(text: str, index: int) -> tuple[int, str] | None:
    """A scale word starting at ``index``, after any spaces: where it ends, and its letter."""
    while index < len(text) and text[index] == " ":
        index += 1
    for word, scale in _SCALE_WORDS:
        end = index + len(word)
        if text.startswith(word, index) and text[end : end + 1] not in _LETTERS:
            return end, scale
    return None


def _follows_polar_angle(text: str, index: int) -> bool:
    """Whether a polar value's angle (``∠30``, ``\\angle -30``) ends at ``index``: its degree mark comes next."""
    end = index
    while end > 0 and text[end - 1] == " ":
        end -= 1
    digits_end = end
    while end > 0 and (text[end - 1].isdigit() or text[end - 1] == "."):
        end -= 1
    if end == digits_end:
        return False
    if text[end - 1 : end] in ("-", "+"):
        end -= 1
    while end > 0 and text[end - 1] == " ":
        end -= 1
    return any(text.endswith(mark, 0, end) for mark in _POLAR_MARKS)


def _degree_scale_at(text: str, index: int) -> _ScaleMark | None:
    """A degree mark at ``index`` followed by a scale (``°C``, ``deg F``), unless it is a polar angle's mark."""
    for mark in _DEGREE_MARKS:
        if not text.startswith(mark, index):
            continue
        if mark[0] in _LETTERS and text[index - 1 : index] in _LETTERS:
            return None  # "xdeg C"
        scale = _scale_after(text, index + len(mark))
        if scale is not None:
            if _follows_polar_angle(text, index):
                return None  # 5∠30°C: a polar value in coulombs
            return _ScaleMark(index, *scale)
    return None


def _scale_mark_at(text: str, index: int) -> _ScaleMark | None:
    """A temperature scale written at ``index``: ``℃``, or a degree mark and a scale."""
    if text[index] in _SCALE_SIGNS:
        return _ScaleMark(index, index + 1, _SCALE_SIGNS[text[index]])
    return _degree_scale_at(text, index)


def _scale_marks(text: str) -> list[_ScaleMark]:
    """The temperature scales written in ``text``, in order and not overlapping."""
    marks = []
    index = 0
    while index < len(text):
        mark = _scale_mark_at(text, index)
        if mark is None:
            index += 1
        else:
            marks.append(mark)
            index = mark.end
    return marks


def write_temperature_scales_as_units(text: str) -> str:
    """Degrees Celsius and Fahrenheit (``°C``, ``℉``, ``deg C``, LaTeX ``^\\circ F``) as unit symbols.

    ``°C`` is written as ``degC`` and ``°F`` as ``degF``; otherwise they are
    read as degree times coulomb or farad. The symbol is spaced from a number
    before it (``20°C`` is ``20 degC``), so it is read as the unit. ``°C``
    straight after a polar value's angle (``5∠30°C``) is the angle's degree
    mark and a coulomb, and is kept.
    """
    parts = []
    index = 0
    for mark in _scale_marks(text):
        parts.append(text[index : mark.start])
        if mark.start > 0 and text[mark.start - 1] not in _NO_SPACE_BEFORE_UNIT:
            parts.append(" ")
        parts.append(_SCALE_SYMBOLS[mark.scale])
        index = mark.end
    parts.append(text[index:])
    return "".join(parts)


@cache
def _unselected_unit_forms(unit_sets: frozenset[str]) -> dict[str, AnyUnit]:
    """Spellings (names, alternatives, plurals, with or without a prefix name) of units outside ``unit_sets``.

    Symbols are left out: a letter such as ``h`` or ``L`` in a value is more
    likely a variable than an hour or a litre. ``degC`` and ``degF`` (what ``°C`` and
    ``°F`` are written as) are kept. A spelling of a selected unit is never included.
    """
    prefixes = ("", *(prefix.name for prefix in SI_PREFIXES))

    def spellings(unit: AnyUnit) -> set[str]:
        forms = (unit.name, *unit.alternatives, *unit.plurals, *_UNAMBIGUOUS_SYMBOLS.intersection((unit.symbol,)))
        return {prefix + form for form in forms for prefix in prefixes}

    selected = units_in(unit_sets)
    allowed = set().union(*map(spellings, selected))
    forms: dict[str, AnyUnit] = {}
    for unit in ALL_UNITS:
        if unit not in selected:
            for form in spellings(unit) - allowed:
                forms.setdefault(form, unit)
    return forms


def disallowed_unit(text: str, unit_sets: frozenset[str]) -> tuple[str, AnyUnit] | None:
    """The first whole word of ``text`` (and its unit) that spells a unit outside ``unit_sets``, if any.

    A word is a run of letters and ``_``; one after ``\\`` is a LaTeX command.
    Characters that aren't letters (``°``) are checked one at a time.
    """
    forms = _unselected_unit_forms(unit_sets)
    index = 0
    while index < len(text):
        start = index
        if text[index].isalpha() or text[index] == "_":
            while index < len(text) and (text[index].isalpha() or text[index] == "_"):
                index += 1
            if start > 0 and text[start - 1] == "\\":
                continue
        else:
            index += 1
        unit = forms.get(text[start:index])
        if unit is not None:
            return text[start:index], unit
    return None


def normalise_latex(expr: str) -> str:
    """LaTeX spacing (``~``, ``\\,``) as spaces and upright text (``\\mathrm{m}``) as plain text.

    MathLive writes ``2~\\mathrm{m}``; the quantity grammar needs ``2 m``.
    """
    spaced = []
    index = 0
    while index < len(expr):
        if expr[index] == "~":
            spaced.append(" ")
            index += 1
        elif expr.startswith("\\", index) and expr[index + 1 : index + 2] in (",", ";", ":", " "):
            spaced.append(" ")
            index += 2
        elif quad := next((q for q in ("\\qquad", "\\quad") if expr.startswith(q, index)), None):
            after = index + len(quad)
            if after < len(expr) and _is_word_character(expr[after]):
                spaced.append(expr[index])
                index += 1
            else:
                spaced.append(" ")
                index = after
        else:
            spaced.append(expr[index])
            index += 1
    return _unwrap_upright("".join(spaced))


def _unwrap_upright(expr: str) -> str:
    """``\\mathrm{m}``, ``\\text{m}``, ... as ``m`` (when the braces hold no other braces).

    Unlike ``expression_parsing.sanitise_latex`` this also unwraps ``\\textrm``
    and ``\\operatorname``, leaves nested braces alone and never raises: a unit
    preview should degrade, not fail.
    """
    unwrapped = []
    index = 0
    while (backslash := expr.find("\\", index)) != -1:
        unwrapped.append(expr[index:backslash])
        index = backslash + 1
        for command in _UPRIGHT_COMMANDS:
            start = backslash + 1 + len(command) + 1
            if not expr.startswith(command + "{", backslash + 1):
                continue
            end = expr.find("}", start)
            if end != -1 and "{" not in expr[start:end]:
                unwrapped.append(expr[start:end])
                index = end + 1
                break
        else:
            unwrapped.append("\\")
    unwrapped.append(expr[index:])
    return "".join(unwrapped)


def normalise_input(expr: str, *, latex: bool) -> str:
    """``expr`` with product signs as ``*``, zero-width characters dropped and whitespace collapsed.

    With ``latex``, LaTeX spacing and upright text are read as plain spaces and text too (see :func:`normalise_latex`).
    """
    text = collapse_whitespace(expr.translate(PRODUCT_SIGNS))
    return normalise_latex(text) if latex else text
