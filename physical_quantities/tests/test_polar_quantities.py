"""Quantities whose value is in polar (phasor) form: ``5.1∠0.82 A``, ``5∠30° A``."""

import pytest
from sympy import I, Rational, exp, pi, simplify

from lambdafeedback.physical_quantities import QuantityParams, QuantityParseError, parse_quantity

PHASOR = Rational(51, 10) * exp(I * Rational(41, 50))
PHASOR_DEGREES = 5 * exp(I * pi / 6)


def assert_quantity(expr, value, unit, factor=1, **params):
    quantity = parse_quantity(expr, QuantityParams(**params))
    assert quantity.value.content_string() == value
    assert (quantity.unit.content_string() if quantity.unit is not None else None) == unit
    (standard_value,) = quantity.standard_values
    expected = PHASOR_DEGREES if value.strip("()").endswith("°") else PHASOR
    assert simplify(standard_value - expected * factor) == 0


@pytest.mark.parametrize("strictness", ["strict", "natural"])
@pytest.mark.parametrize(
    ("expr", "value", "unit", "factor"),
    [
        ("5.1∠0.82 A", "5.1∠0.82", "ampere", 1),
        ("5.1∠0.82 kV", "5.1∠0.82", "kilovolt", 1000000),
        ("5.1∠0.82", "5.1∠0.82", None, 1),
        ("5∠30° A", "5∠30°", "ampere", 1),
        ("(5∠30°) A", "(5∠30°)", "ampere", 1),
        ("5∠30° mA", "5∠30°", "milliampere", Rational(1, 1000)),
        ("5∠30°", "5∠30°", None, 1),
    ],
)
def test_polar_value(expr, value, unit, factor, strictness):
    assert_quantity(expr, value, unit, factor, strictness=strictness)


def test_negative_angle_in_degrees():
    quantity = parse_quantity("5∠-30° A", QuantityParams())
    assert simplify(quantity.standard_values[0] - 5 * exp(-I * pi / 6)) == 0


@pytest.mark.parametrize(
    ("latex", "expected"),
    [(r"5.1\angle 0.82~\mathrm{A}", PHASOR), (r"5\angle 30^\circ~\mathrm{A}", PHASOR_DEGREES)],
)
def test_latex_polar_value(latex, expected):
    quantity = parse_quantity(latex, QuantityParams(is_latex=True))
    assert quantity.unit.content_string() == "ampere"
    assert simplify(quantity.standard_values[0] - expected) == 0


@pytest.mark.parametrize("strictness", ["strict", "natural"])
@pytest.mark.parametrize(
    ("expr", "unit"),
    [
        ("5∠30 deg A", "degree"),
        ("5∠30 deg", "degree"),
        ("5∠30° deg", "degree"),
        ("5∠1 radian", "radian"),
        ("5∠1 rad A", "rad"),
        ("5∠1 mrad A", "millirad"),
    ],
)
def test_angle_unit_after_polar_value_is_rejected(expr, unit, strictness):
    # The angle would be read in radians and the whole value scaled by the angle unit.
    with pytest.raises(QuantityParseError, match=f"in degrees with ° straight after it .*the unit {unit}\\.$"):
        parse_quantity(expr, QuantityParams(strictness=strictness))


def test_angle_unit_after_latex_polar_value_is_rejected():
    with pytest.raises(QuantityParseError, match="the unit degree"):
        parse_quantity(r"5\angle 30~\mathrm{deg}", QuantityParams(is_latex=True))


@pytest.mark.parametrize(
    ("expr", "unit"), [("5 deg", "degree"), ("5∠1 A deg", "ampere degree"), ("5 A rad", "ampere rad")]
)
def test_angle_units_elsewhere_are_kept(expr, unit):
    assert parse_quantity(expr, QuantityParams()).unit.content_string() == unit
