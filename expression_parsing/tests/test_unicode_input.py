"""Notation learners type or paste that used to fail to parse (#20): roots, vulgar fractions, ∞, superscript letters."""

import pytest
from sympy import Abs, Rational, Symbol, cbrt, exp, oo, root, sin, sqrt

from lambdafeedback.expression_parsing import (
    ExpressionParams,
    ExpressionParsingError,
    SympyParsingConfig,
    parse_expression,
    parse_latex,
    preprocess_expression,
)

x, y, n = Symbol("x"), Symbol("y"), Symbol("n")


def parse(expr, **params):
    expression_params = ExpressionParams.from_dict({"strict_syntax": False, "simplify": True, **params})
    return parse_expression(
        preprocess_expression(expr, expression_params), SympyParsingConfig.from_params(expression_params)
    )


both_function_settings = pytest.mark.parametrize("elementary_functions", [False, True])


class TestRoots:
    @both_function_settings
    @pytest.mark.parametrize(
        "expr, expected",
        [
            ("√x", sqrt(x)),
            ("√(x+1)", sqrt(x + 1)),
            ("√ x", sqrt(x)),
            ("2√3", 2 * sqrt(3)),
            ("x√2", sqrt(2) * x),
            ("√2x", sqrt(2) * x),
            ("√2.25", Rational(3, 2)),
            ("√x+1", sqrt(x) + 1),
            ("√xy", sqrt(x * y)),
            ("√x²", sqrt(x**2)),
            ("√x^2", sqrt(x**2)),
            ("√√x", sqrt(sqrt(x))),
            ("√½", sqrt(Rational(1, 2))),
            ("∛x", cbrt(x)),
            ("∛8", 2),
            ("∜x", root(x, 4)),
        ],
    )
    def test_is_the_root_of_one_number_or_name(self, expr, expected, elementary_functions):
        assert parse(expr, elementary_functions=elementary_functions) == expected

    def test_of_a_function_call(self):
        assert parse("√sin(x)", elementary_functions=True) == sqrt(sin(x))

    @pytest.mark.parametrize("expr", ["2√3", "x√2"])
    def test_implicit_product_is_rejected_with_strict_syntax(self, expr):
        with pytest.raises(ExpressionParsingError):
            parse(expr, strict_syntax=True)

    @pytest.mark.parametrize("expr, expected", [("2*√3", 2 * sqrt(3)), ("√(x+1)", sqrt(x + 1))])
    def test_with_strict_syntax(self, expr, expected):
        assert parse(expr, strict_syntax=True) == expected

    @pytest.mark.parametrize("expr", ["√", "√+x", "√(x"])
    def test_without_a_radicand_raises(self, expr):
        with pytest.raises(ExpressionParsingError):
            parse(expr)


class TestVulgarFractions:
    @both_function_settings
    @pytest.mark.parametrize("strict_syntax", [False, True])
    @pytest.mark.parametrize(
        "expr, expected",
        [
            ("½", Rational(1, 2)),
            ("¾", Rational(3, 4)),
            ("⅓+⅔", 1),
            ("1½", Rational(3, 2)),
            ("-2¾", Rational(-11, 4)),
            ("12⅛", Rational(97, 8)),
            ("x*½", x / 2),
            ("x/½", 2 * x),
            ("1⁄2", Rational(1, 2)),
        ],
    )
    def test_is_the_fraction(self, expr, expected, strict_syntax, elementary_functions):
        assert parse(expr, strict_syntax=strict_syntax, elementary_functions=elementary_functions) == expected

    def test_power(self):
        assert parse("2**½") == sqrt(2)

    def test_after_a_name_multiplies(self):
        assert parse("x½") == x / 2

    def test_after_a_name_is_rejected_with_strict_syntax(self):
        with pytest.raises(ExpressionParsingError):
            parse("x½", strict_syntax=True)


class TestInfinity:
    @both_function_settings
    @pytest.mark.parametrize("expr, expected", [("∞", oo), ("-∞", -oo), ("2∞", oo)])
    def test_is_infinity(self, expr, expected, elementary_functions):
        assert parse(expr, elementary_functions=elementary_functions) == expected


class TestSuperscriptLetters:
    @pytest.mark.parametrize(
        "expr, expected",
        [
            ("e⁻ˣ", exp(-x)),
            ("eˣ⁺¹", exp(x + 1)),
            ("2ˣ", 2**x),
            ("xⁿ⁻¹", x ** (n - 1)),
            ("x⁽ⁿ⁺¹⁾", x ** (n + 1)),
            ("yᴺ", y ** Symbol("N")),
        ],
    )
    def test_are_an_exponent(self, expr, expected):
        # 2ˣ was 2 times a symbol named ˣ: a wrong grade with no error.
        assert parse(expr, elementary_functions=True) == expected


class TestIntegralSign:
    @pytest.mark.parametrize("expr", ["∫x", "∫ x dx", "∬f"])
    def test_says_integrals_are_not_supported(self, expr):
        with pytest.raises(ExpressionParsingError, match="Integrals"):
            parse(expr)


class TestBareAbs:
    def test_is_letters(self):
        assert parse("abs") == Symbol("a") * Symbol("b") * Symbol("s")

    def test_is_a_symbol_with_strict_syntax(self):
        assert parse("abs", strict_syntax=True) == Symbol("abs")

    @both_function_settings
    def test_applied_is_still_the_function(self, elementary_functions):
        assert parse("abs(x)", elementary_functions=elementary_functions) == Abs(x)


class TestOperatorname:
    @pytest.mark.parametrize(
        "latex, plain",
        [
            (r"\operatorname{f}(x)", "f(x)"),
            (r"\operatorname{sin}(x)", r"\sin(x)"),
            (r"\operatorname {cos} (x)", r"\cos(x)"),
            (r"\operatorname{arctan}(x)", r"\arctan(x)"),
            (r"2\operatorname{g}(x)+1", "2g(x)+1"),
        ],
    )
    def test_reads_like_the_name_written_plainly(self, latex, plain):
        assert parse_latex(latex, {}) == parse_latex(plain, {})

    def test_unclosed_brace_raises(self):
        with pytest.raises(ExpressionParsingError):
            parse_latex(r"\operatorname{f(x)", {})
