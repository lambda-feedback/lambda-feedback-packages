"""Polar (phasor) notation: ``r∠θ`` is ``r*exp(I*θ)``, the angle in radians or, ending in ``°``, degrees."""

import pytest
from sympy import Eq, I, Symbol, exp, pi, simplify, sympify

from lambdafeedback.expression_parsing import (
    ExpressionParams,
    ExpressionParsingError,
    LatexParseError,
    SympyParsingConfig,
    convert_angle_notation,
    is_complex_number_on_polar_form,
    parse_expression,
    parse_latex,
)

x = Symbol("x")


def parsing_params(**overrides):
    return SympyParsingConfig.from_params(ExpressionParams.from_dict(overrides))


def assert_equal(response, expected, **overrides):
    parsed = parse_expression(response, parsing_params(**overrides))
    assert simplify(parsed - expected) == 0, f"{response!r} parsed as {parsed}"


@pytest.mark.parametrize("complex_numbers", [False, True])
def test_angle_is_in_radians(complex_numbers):
    assert_equal("5.1∠0.82", sympify("51/10") * exp(I * sympify("41/50")), complex_numbers=complex_numbers)


@pytest.mark.parametrize("response", ["2∠30°", "2∠30 °", "2 ∠ 30°"])
def test_angle_ending_in_degree_sign_is_in_degrees(response):
    assert_equal(response, 2 * exp(I * pi / 6))


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ("2∠pi/4", 2 * exp(I * pi / 4)),
        ("3+2∠x", 3 + 2 * exp(I * x)),
        ("3+2∠x/2", 3 + 2 * exp(I * x / 2)),
        ("-2∠1", -2 * exp(I)),
        ("2∠-0.5", 2 * exp(-I / 2)),
        ("(1∠0)+(2∠pi)", 1 + 2 * exp(I * pi)),
        ("[2∠1]", 2 * exp(I)),
    ],
)
def test_operand_extents(response, expected):
    assert_equal(response, expected, elementary_functions=True)


def test_exponent_sign_does_not_end_the_magnitude():
    # Without elementary_functions: with them, the e of 1e-3 is Euler's number (as it is without ∠).
    assert_equal("1e-3∠0.5", sympify("1/1000") * exp(I / 2))


def test_name_I_stays_a_symbol_in_an_equation():
    parsed = parse_expression("I=5.1∠0.82", parsing_params())
    assert parsed == Eq(Symbol("I"), parsed.rhs, evaluate=False)
    assert simplify(parsed.rhs - sympify("51/10") * exp(I * sympify("41/50"))) == 0


@pytest.mark.parametrize("convention", [None, "equal_precedence", "implicit_higher_precedence"])
@pytest.mark.parametrize("strict_syntax", [False, True])
@pytest.mark.parametrize("simplify_", [False, True])
def test_parameters(convention, strict_syntax, simplify_):
    expected = 2 * exp(I * pi / 6)
    assert_equal("2∠30°", expected, convention=convention, strict_syntax=strict_syntax, simplify=simplify_)


def test_convention_groups_within_each_operand():
    a, b, c, d = (Symbol(name) for name in "abcd")
    assert_equal("a/b∠c d", a / b * exp(I * c * d), convention="implicit_higher_precedence")


def test_greek_angle_with_elementary_functions():
    assert_equal("2∠θ", 2 * exp(I * Symbol("theta")), elementary_functions=True)


@pytest.mark.parametrize(
    ("response", "message"),
    [
        ("∠1", "∠ needs a magnitude before it"),
        ("2+∠1", "∠ needs a magnitude before it"),
        ("2∠", "∠ needs an angle after it"),
        ("2∠°", "∠ needs an angle after it"),
        ("2∠1∠3", "A term can only contain one ∠"),
        ("(1∠0)∠2", "A term can only contain one ∠"),
    ],
)
def test_malformed_polar_form_is_reported(response, message):
    with pytest.raises(ExpressionParsingError, match=message):
        parse_expression(response, parsing_params())


def test_degree_sign_elsewhere_is_still_unrecognised():
    with pytest.raises(ExpressionParsingError, match="Unrecognised character '°'"):
        parse_expression("30°", parsing_params())


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        ("x+1", "x+1"),
        ("5.1∠0.82", "polar__radians((5.1), (0.82))"),
        ("2∠30°", "polar__degrees((2), (30))"),
        ("3 + 2∠x", "3 + polar__radians((2), (x))"),
    ],
)
def test_convert_angle_notation(expr, expected):
    assert convert_angle_notation(expr) == expected


@pytest.mark.parametrize("string", ["5.1∠0.82", "2∠30°", "2 ∠ -30 °", "-1.5∠+0.5", "1e-3∠2", ".5∠.5", "2*10^3∠1"])
def test_polar_forms_match(string):
    assert is_complex_number_on_polar_form(string)


@pytest.mark.parametrize(
    "string", ["", "∠", "2∠", "∠1", "2∠x", "x∠1", "2∠1∠3", "2∠°", "2∠30°°", "2∠(1)", "2*exp(I*1)", "1+2*I", "2∠1+1"]
)
def test_non_polar_forms_do_not_match(string):
    assert not is_complex_number_on_polar_form(string)


class TestLatex:
    @pytest.mark.parametrize(
        ("latex", "text"),
        [
            (r"5.1\angle 0.82", "(51/10)∠(41/50)"),
            (r"5\angle 30^\circ", "(5)∠(30)°"),
            (r"5\angle 30^{\circ}", "(5)∠(30)°"),
            (r"5 \angle 30\degree", "(5)∠(30)°"),
            (r"5\angle30°", "(5)∠(30)°"),
            (r"\frac{1}{2}\angle\frac{\pi}{4}", "(1/2)∠(pi/4)"),
            (r"I = 5.1\angle 0.82", "I = (51/10)∠(41/50)"),
        ],
    )
    def test_polar_form_is_written_with_angle_sign(self, latex, text):
        assert parse_latex(latex, {}) == text

    def test_parses_to_the_polar_value(self):
        assert_equal(parse_latex(r"5\angle 30^\circ", {}), 5 * exp(I * pi / 6), elementary_functions=True)

    def test_symbols_are_mapped_to_their_codes(self):
        params = ExpressionParams.from_dict({"symbols": {"phi_0": {"latex": r"\phi_0", "aliases": []}}})
        assert parse_latex(r"2\angle\phi_0", params.symbols) == "(2)∠(phi_0)"

    def test_angles_is_not_angle(self):
        assert "∠" not in parse_latex(r"2\angles 1", {})

    @pytest.mark.parametrize(
        ("latex", "message"),
        [
            (r"\angle 1", "needs a magnitude before it and an angle after it"),
            (r"2\angle", "needs a magnitude before it and an angle after it"),
            (r"2\angle^\circ", "needs a magnitude before it and an angle after it"),
            (r"1\angle 2\angle 3", "one \\\\angle outside any brackets"),
            (r"\frac{1\angle 2}{3}", "one \\\\angle outside any brackets"),
        ],
    )
    def test_malformed_polar_form_is_reported(self, latex, message):
        with pytest.raises(LatexParseError, match=message):
            parse_latex(latex, {})
