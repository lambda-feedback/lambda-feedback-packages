"""Implicit-multiplication conventions: how ``a/bc`` groups."""

from __future__ import annotations

from functools import cache

from lambdafeedback.slr_parsing import (
    Lexeme,
    SLRError,
    SLRParser,
    TokenPattern,
    build_expression_parser,
    compose,
    group,
    infix,
)

from .errors import ExpressionParsingError
from .numbers import scientific_notation_spans
from .params import Convention, validate_convention


@cache
def convention_parser(convention: Convention) -> SLRParser:
    """A parser that makes a convention's grouping explicit (built once per convention).

    With ``"equal_precedence"`` implicit multiplication binds like ``*`` and
    ``/`` (``a/bc`` is ``a/b*c``); with ``"implicit_higher_precedence"`` it
    binds tighter (``a/bc`` is ``a/(bc)``).
    """
    validate_convention(convention)
    custom_tokens = [
        TokenPattern(Lexeme(("*", "+", "-", " "), space_before=True, space_after=True), "SPLIT"),
        TokenPattern(Lexeme(("/",), space_before=True, space_after=True), "SOLIDUS"),
    ]
    custom_productions = [("E", "*E", group(2, empty=True)), ("E", "EE", group(2, empty=True))]
    if convention == "equal_precedence":
        custom_productions.append(("E", "E/E", infix))
    else:
        custom_productions.append(("E", "E/E", compose(infix, group(1, empty=True, delimiters=["(", ")"]))))
    return build_expression_parser(
        delimiters=[(("(", ")"), group(1))],
        undefined=("O", "OTHER"),
        expression_node=("E", "EXPRESSION_NODE"),
        custom_tokens=custom_tokens,
        custom_productions=custom_productions,
    )


# Private-use characters standing in for an exponent's sign, which the grammar would split at.
_HIDE_SIGNS = str.maketrans({"-": "\ue000", "+": "\ue001"})
_SHOW_SIGNS = str.maketrans({"\ue000": "-", "\ue001": "+"})


def _hide_exponent_signs(expression: str) -> str:
    """``expression`` with the sign of each scientific-notation exponent (``2e-3``) hidden from the grammar."""
    pieces: list[str] = []
    done = 0
    for start, end in scientific_notation_spans(expression):
        pieces += [expression[done:start], expression[start:end].translate(_HIDE_SIGNS)]
        done = end
    pieces.append(expression[done:])
    return "".join(pieces)


def apply_convention(expression: str, convention: Convention | None) -> str:
    """Rewrite ``expression`` with the convention's grouping made explicit (``None``: unchanged).

    A number in scientific notation is one term: ``a/2e-3b`` is ``a/(2e-3b)``.
    Raises :class:`ExpressionParsingError` if ``expression`` can't be parsed (e.g. ``a/``).
    """
    if convention is None:
        return expression
    parser = convention_parser(convention)
    try:
        tokens = parser.scan(_hide_exponent_signs(expression))
        return str(parser.parse(tokens)[0].content_string()).translate(_SHOW_SIGNS)
    except SLRError as e:
        raise ExpressionParsingError(f"Failed to parse expression {expression!r}: {e}", expression=expression) from e
