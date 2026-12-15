"""A ``%`` that ends a term is percent (#32); between two terms it is still modulo."""

import pytest
from sympy import Mod, Rational, Symbol, sin, sqrt

from lambdafeedback.expression_parsing import (
    ExpressionParams,
    ExpressionParsingError,
    SympyParsingConfig,
    parse_expression,
    parse_latex,
    preprocess_expression,
)

x, y = Symbol("x"), Symbol("y")


def parse(expr, **params):
    expression_params = ExpressionParams.from_dict({"strict_syntax": False, "simplify": True, **params})
    return parse_expression(
        preprocess_expression(expr, expression_params), SympyParsingConfig.from_params(expression_params)
    )


strictness = pytest.mark.parametrize("strict_syntax", [False, True])


class TestPercent:
    @strictness
    @pytest.mark.parametrize(
        "expr, expected",
        [
            ("74%", Rational(37, 50)),
            ("74 %", Rational(37, 50)),
            ("0.5%", Rational(1, 200)),
            ("x%", x / 100),
            ("(1+x)%", (1 + x) / 100),
            ("50%+1", Rational(3, 2)),
            ("50% - 1", Rational(-1, 2)),
            ("50%-1", Rational(-1, 2)),
            ("74%*x", Rational(37, 50) * x),
            ("x/50%", 2 * x),
            ("2**50%", sqrt(2)),
            ("(50%)%", Rational(1, 200)),
            ("x = 20%", None),
        ],
    )
    def test_ending_a_term(self, expr, expected, strict_syntax):
        parsed = parse(expr, strict_syntax=strict_syntax)
        if expected is None:
            assert parsed.rhs == Rational(1, 5)
        else:
            assert parsed == expected

    @strictness
    @pytest.mark.parametrize(
        "expr, expected", [("5e-3%", Rational(1, 20000)), ("74%%", Rational(37, 5000)), ("1_000%", 10)]
    )
    def test_of_any_number_python_reads(self, expr, expected, strict_syntax):
        assert parse(expr, strict_syntax=strict_syntax) == expected

    def test_before_an_equals_sign(self):
        # The tokenizer reads %= as one operator.
        assert parse("20%=x").lhs == Rational(1, 5)

    @pytest.mark.parametrize("expr, expected", [("x/50%", 2 * x), ("x/y%", 100 * x / y), ("x/2y%", 50 * x / y)])
    def test_with_implicit_higher_precedence(self, expr, expected):
        assert parse(expr, convention="implicit_higher_precedence") == expected

    def test_of_a_power_binds_to_the_exponent(self):
        assert parse("2^50%") == sqrt(2)

    def test_of_a_function_call(self):
        assert parse("sin(x)%", elementary_functions=True) == sin(x) / 100

    @pytest.mark.parametrize("expr", ["%", "%5", "+%"])
    def test_without_a_term_before_it_raises(self, expr):
        with pytest.raises(ExpressionParsingError):
            parse(expr)


class TestModulo:
    @strictness
    @pytest.mark.parametrize(
        "expr, expected",
        [("7%3", 1), ("7 % 3", 1), ("x%y", Mod(x, y)), ("50%x", Mod(50, x)), ("10%(1+2)", 1)],
    )
    def test_between_two_terms_is_unchanged(self, expr, expected, strict_syntax):
        assert parse(expr, strict_syntax=strict_syntax) == expected


class TestLatex:
    def test_percent_sign_is_already_percent(self):
        assert parse(parse_latex(r"74\%", {})) == Rational(37, 50)
