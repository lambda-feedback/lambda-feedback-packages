"""Degrees Celsius and Fahrenheit (#30): an absolute temperature on their own, a difference in a compound unit."""

import pytest
from sympy import Rational, simplify

from lambdafeedback.physical_quantities import (
    DisallowedUnitError,
    QuantityParams,
    QuantityParseError,
    parse_quantity,
    preprocess_quantity,
)
from lambdafeedback.physical_quantities.text import write_temperature_scales_as_units

ZERO_CELSIUS = Rational(27315, 100)


def parse(expr, **params):
    return parse_quantity(expr, QuantityParams(**params))


def unit_of(expr, **params):
    return parse(expr, **params).unit.content_string()


def standard_value(expr, **params):
    (value,) = parse(expr, **params).standard_values
    return simplify(value)


@pytest.mark.parametrize("strictness", ["strict", "natural"])
@pytest.mark.parametrize(
    "expr",
    [
        "20 °C",
        "20°C",
        "20 ° C",
        "20 ℃",
        "20℃",
        "20 degC",
        "20degC",
        "20 deg C",
        "20 degree C",
        "20 degrees C",
        "20 degrees Celsius",
        "20 degree celsius",
        "20 °Celsius",
        "20 celsius",
    ],
)
def test_spellings_of_degrees_celsius(expr, strictness):
    quantity = parse(expr, strictness=strictness)
    assert quantity.value.content_string() == "20"
    assert quantity.unit.content_string() == "celsius"
    assert quantity.reverted_units == ()


def test_celsius_word_with_a_capital_in_natural_mode():
    assert unit_of("20 Celsius") == "celsius"


@pytest.mark.parametrize(
    "latex",
    [r"20^\circ\mathrm{C}", r"20^{\circ}C", r"20~^\circ\mathrm{C}", r"20\,^{\circ}\text{C}", r"20\degree C"],
)
def test_latex_degrees_celsius(latex):
    # 20^\circ C was read as 20 times a symbol C, without a unit.
    quantity = parse(latex, is_latex=True)
    assert quantity.unit.content_string() == "celsius"
    assert simplify(quantity.standard_values[0] - (20 + ZERO_CELSIUS)) == 0


class TestAbsoluteTemperature:
    """A temperature written in °C alone is converted to kelvin with the offset."""

    @pytest.mark.parametrize(
        ("expr", "kelvin"),
        [
            ("20 °C", Rational(29315, 100)),
            ("0 °C", ZERO_CELSIUS),
            ("-40 °C", Rational(23315, 100)),
            ("-273.15 °C", 0),
            ("(10+10) °C", Rational(29315, 100)),
        ],
    )
    def test_converted_to_kelvin(self, expr, kelvin):
        assert simplify(standard_value(expr) - kelvin) == 0

    def test_decimal_value(self):
        assert abs(standard_value("20.5 °C") - 293.65) < 1e-9

    def test_unit_is_kelvin_with_factor_one(self):
        quantity = parse("20 °C")
        assert str(quantity.standard_unit) == "kelvin"
        assert quantity.unit_factor == 1
        assert str(quantity.base_dimension) == "temperature"

    def test_equals_the_same_temperature_in_kelvin(self):
        assert standard_value("20 °C") == standard_value("293.15 K")

    def test_set_of_values(self):
        assert set(parse("{0, 100} °C").standard_values) == {ZERO_CELSIUS, 100 + ZERO_CELSIUS}

    def test_unit_without_value(self):
        quantity = parse("°C")
        assert quantity.value is None
        assert quantity.unit.content_string() == "celsius"
        assert str(quantity.expanded_unit) == "kelvin"


class TestTemperatureDifference:
    """In a compound unit or with an exponent, °C is a difference: the same size as the kelvin."""

    @pytest.mark.parametrize(
        ("celsius", "kelvin"),
        [
            ("4200 J/(kg °C)", "4200 J/(kg K)"),
            ("4200 J/(kg degC)", "4200 J/(kg K)"),
            ("4200 J kg^-1 °C^-1", "4200 J kg^-1 K^-1"),
            ("2 °C/min", "2 K/min"),
            ("3 °C^2", "3 K^2"),
            ("5 W/(m °C)", "5 W/(m K)"),
            ("12 mm/°C", "12 mm/K"),
        ],
    )
    def test_same_as_kelvin(self, celsius, kelvin):
        assert standard_value(celsius) == standard_value(kelvin)
        assert simplify(parse(celsius).expanded_unit - parse(kelvin).expanded_unit) == 0

    def test_prefixed_celsius_is_a_difference(self):
        assert standard_value("5 millicelsius") == Rational(5, 1000)


class TestCoulombIsUnchanged:
    @pytest.mark.parametrize("expr", ["2 C", "2 kC", "2 C/s", "2 A s"])
    def test_coulomb(self, expr):
        assert "celsius" not in unit_of(expr)

    def test_a_longer_word_is_not_celsius(self):
        assert "celsius" not in parse("20 °Cd").unit.content_string()


class TestPlainDegreesAreUnchanged:
    @pytest.mark.parametrize("expr", ["2 °", "10 deg", "10 degrees", "10 deg A"])
    def test_degree(self, expr):
        assert "celsius" not in unit_of(expr)
        assert unit_of(expr).startswith("degree")


class TestFahrenheit:
    """Degrees Fahrenheit, in the imperial set, follow usage like degrees Celsius."""

    @pytest.mark.parametrize("strictness", ["strict", "natural"])
    @pytest.mark.parametrize(
        "expr",
        ["5 °F", "5°F", "5 ° F", "5 ℉", "5 degF", "5 deg F", "5 degrees F", "5 degrees Fahrenheit", "5 fahrenheit"],
    )
    def test_spellings(self, expr, strictness):
        quantity = parse(expr, strictness=strictness)
        assert quantity.value.content_string() == "5"
        assert quantity.unit.content_string() == "fahrenheit"

    def test_word_with_a_capital_in_natural_mode(self):
        assert unit_of("5 Fahrenheit") == "fahrenheit"

    @pytest.mark.parametrize("latex", [r"5^\circ\mathrm{F}", r"5^{\circ}F", r"5\degree F"])
    def test_latex(self, latex):
        assert parse(latex, is_latex=True).unit.content_string() == "fahrenheit"

    @pytest.mark.parametrize(
        ("expr", "kelvin"),
        [
            ("32 °F", ZERO_CELSIUS),
            ("212 °F", 100 + ZERO_CELSIUS),
            ("-40 °F", Rational(23315, 100)),
            ("-459.67 °F", 0),
            ("68 °F", Rational(29315, 100)),
        ],
    )
    def test_absolute_temperature(self, expr, kelvin):
        assert simplify(standard_value(expr) - kelvin) == 0

    def test_same_as_celsius(self):
        assert standard_value("98.6 °F") == standard_value("37 °C")

    def test_unit_factor_is_five_ninths(self):
        quantity = parse("68 °F")
        assert quantity.unit_factor == Rational(5, 9)
        assert str(quantity.base_dimension) == "temperature"

    @pytest.mark.parametrize(
        ("fahrenheit", "kelvin"),
        [("5 J/(kg °F)", "9 J/(kg K)"), ("9 °F/min", "5 K/min"), ("81 °F^2", "25 K^2"), ("9 kilofahrenheit", "5 kK")],
    )
    def test_temperature_difference(self, fahrenheit, kelvin):
        assert simplify(standard_value(fahrenheit) - standard_value(kelvin)) == 0

    @pytest.mark.parametrize("expr", ["2 F", "2 nF", "2 F/m"])
    def test_farad_is_unchanged(self, expr):
        assert "fahrenheit" not in unit_of(expr)

    @pytest.mark.parametrize("expr", ["5 °F", "5 ℉", "5 fahrenheit", "5 degF"])
    def test_needs_the_imperial_set(self, expr):
        with pytest.raises(DisallowedUnitError, match="imperial"):
            parse(expr, unit_sets=frozenset({"SI", "common"}))


class TestPolarValues:
    """A ° straight after a polar value's angle is the angle's degree mark, not part of °C."""

    @pytest.mark.parametrize("expr", ["5∠30° C", "5∠-30° C"])
    def test_polar_value_in_coulombs(self, expr):
        quantity = parse(expr)
        assert quantity.value.content_string().endswith("°")
        assert quantity.unit.content_string() == "coulomb"

    def test_polar_value_in_farads(self):
        assert parse("5∠30° F").unit.content_string() == "farad"

    @pytest.mark.parametrize("expr", ["5∠30°C", "5∠30°F"])
    def test_unit_glued_to_a_polar_degree_mark_is_not_a_temperature(self, expr):
        # Like 5∠30°A, a unit glued to the degree mark doesn't parse yet; it isn't read as °C or °F.
        with pytest.raises(QuantityParseError, match="Could not read the response's value"):
            parse(expr)

    def test_polar_value_in_amperes_still_works(self):
        assert parse("5∠30° A").unit.content_string() == "ampere"

    def test_latex_polar_value_in_coulombs(self):
        quantity = parse(r"5\angle 30^\circ~\mathrm{C}", is_latex=True)
        assert quantity.unit.content_string() == "coulomb"

    def test_deg_c_after_a_polar_value_is_an_angle_unit(self):
        with pytest.raises(QuantityParseError, match="the unit degree"):
            parse("5∠30 deg C")


@pytest.mark.parametrize("expr", ["20 °C", "20 ℃", "20 celsius", "20 degC"])
def test_celsius_outside_the_selected_unit_sets(expr):
    # With only the imperial set, "20 °C" was read as the letters 20·C·d·e·g.
    with pytest.raises(DisallowedUnitError, match="celsius"):
        parse(expr, unit_sets=frozenset({"imperial"}))


def test_preprocess_quantity_keeps_celsius():
    params = QuantityParams()
    assert unit_of(preprocess_quantity("20 °C", params)) == "celsius"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("20 °C", "20 degC"),
        ("20°C", "20 degC"),
        ("20℃", "20 degC"),
        ("20 degrees Celsius", "20 degC"),
        ("J/(kg °C)", "J/(kg degC)"),
        ("20°C/s", "20 degC/s"),
        ("20 °Cd", "20 °Cd"),
        ("20 °", "20 °"),
        ("20 C", "20 C"),
        ("xdeg C", "xdeg C"),
        ("5∠30°C", "5∠30°C"),
        ("5∠30 deg C", "5∠30 deg C"),
        ("68°F", "68 degF"),
        ("68 degrees Fahrenheit", "68 degF"),
        ("68 ℉", "68 degF"),
        ("20 °Fd", "20 °Fd"),
        ("20 F", "20 F"),
        ("5∠30°F", "5∠30°F"),
    ],
)
def test_write_temperature_scales_as_units(text, expected):
    assert write_temperature_scales_as_units(text) == expected
