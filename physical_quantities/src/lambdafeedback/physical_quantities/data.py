"""Units and prefixes, and their conversion to SI base units.

Remarks: the degree Celsius (``celsius``, symbol ``degC``) and the degree
Fahrenheit (``fahrenheit``, ``degF``, imperial) have an offset when a
temperature is written in one alone (``20 °C`` is 293.15 K), and none in a
compound unit (``J/(kg °C)``), where they are a temperature difference: 1 K
and 5/9 K. Angle measures, the bel and
the neper are all treated as dimensionless, with the radian and the
steradian equal to 1 (so ``degree`` is ``pi/180``). The gram (not the
kilogram) is the base unit of mass, so that SI prefixes apply uniformly.

Every unit set's symbols are recognised, and any SI prefix can be attached to
any unit (``kft`` is a kilofoot). Where a prefixed form is also the symbol of
another unit, the unit wins: with the ``common`` set, ``min`` is a minute, not
a milli-inch. Some symbols differ from the SI ones to avoid collisions:
``r`` is the radian (``rad`` is the absorbed-dose unit). The ohm's symbol is
``O``, and ``Ω`` (an alternative) is accepted as a symbol too, in both modes.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import cache
from types import MappingProxyType
from typing import NamedTuple


class Prefix(NamedTuple):
    name: str
    symbol: str
    factor: str
    """Multiplier as a SymPy expression string, e.g. ``"(10**3)"``."""
    alternatives: tuple[str, ...] = ()


class BaseUnit(NamedTuple):
    name: str
    symbol: str
    dimension: str
    alternatives: tuple[str, ...] = ()
    """Other spellings (e.g. ``meter``)."""
    plurals: tuple[str, ...] = ()
    """Plural forms, only accepted at the end of a unit (natural strictness)."""


class Unit(NamedTuple):
    name: str
    symbol: str
    si_expansion: str
    """The unit in SI units, as a SymPy expression string, e.g. ``"(metre*kilogram*second**(-2))"``."""
    alternatives: tuple[str, ...] = ()
    plurals: tuple[str, ...] = ()


# Table 5 of https://physics.nist.gov/cuu/Units/prefixes.html and https://www.bipm.org/en/cgpm-2022/resolution-3
SI_PREFIXES: tuple[Prefix, ...] = (
    Prefix("quetta", "Q", "(10**30)"),
    Prefix("ronna", "R", "(10**27)"),
    Prefix("yotta", "Y", "(10**24)"),
    Prefix("zetta", "Z", "(10**21)"),
    Prefix("exa", "E", "(10**18)"),
    Prefix("peta", "P", "(10**15)"),
    Prefix("tera", "T", "(10**12)"),
    Prefix("giga", "G", "(10**9)"),
    Prefix("mega", "M", "(10**6)"),
    Prefix("kilo", "k", "(10**3)"),
    Prefix("hecto", "h", "(10**2)"),
    Prefix("deca", "da", "(10**1)", ("deka",)),
    Prefix("deci", "d", "(10**(-1))"),
    Prefix("centi", "c", "(10**(-2))"),
    Prefix("milli", "m", "(10**(-3))"),
    Prefix("micro", "mu", "(10**(-6))", ("μ", "µ", "𝛍", "𝜇", "𝝁", "𝝻", "𝞵")),
    Prefix("nano", "n", "(10**(-9))"),
    Prefix("pico", "p", "(10**(-12))"),
    Prefix("femto", "f", "(10**(-15))"),
    Prefix("atto", "a", "(10**(-18))"),
    Prefix("zepto", "z", "(10**(-21))"),
    Prefix("yocto", "y", "(10**(-24))"),
    Prefix("ronto", "r", "(10**(-27))"),
    Prefix("quecto", "q", "(10**(-30))"),
)

# Table 1 of https://physics.nist.gov/cuu/Units/units.html (with gram instead of kilogram)
SI_BASE_UNITS: tuple[BaseUnit, ...] = (
    BaseUnit("metre", "m", "length", ("meter",), ("metres", "meters")),
    BaseUnit("gram", "g", "mass", (), ("grams",)),
    BaseUnit("second", "s", "time", (), ("seconds",)),
    BaseUnit("ampere", "A", "electric_current", ("Ampere",), ("amperes", "Amperes")),
    BaseUnit("kelvin", "K", "temperature", ("Kelvin",), ("kelvins", "Kelvins")),
    BaseUnit("mole", "mol", "amount_of_substance", (), ("moles",)),
    BaseUnit("candela", "cd", "luminous_intensity", ("Candela",), ("candelas", "Candelas")),
)

CELSIUS_SYMBOL = "degC"
FAHRENHEIT_SYMBOL = "degF"

# Table 3 of https://physics.nist.gov/cuu/Units/units.html. Radian and steradian are in
# VERY_COMMON_UNITS (fewer collisions when substituting). The degree Celsius has no
# ASCII symbol of its own (C is the coulomb): text.write_temperature_scales_as_units writes °C as degC.
SI_DERIVED_UNITS: tuple[Unit, ...] = (
    Unit("hertz", "Hz", "(second**(-1))", ("Hertz",)),
    Unit("newton", "N", "(metre*kilogram*second**(-2))", ("Newton",), ("newtons", "Newtons")),
    Unit("pascal", "Pa", "(metre**(-1)*kilogram*second**(-2))", ("Pascal",), ("pascals", "Pascals")),
    Unit("joule", "J", "(metre**2*kilogram*second**(-2))", ("Joule",), ("joules", "Joules")),
    Unit("watt", "W", "(metre**2*kilogram*second**(-3))", ("Watt",), ("watts", "Watts")),
    Unit("coulomb", "C", "(second*ampere)", ("Coulomb",), ("coulombs", "Coulombs")),
    Unit("volt", "V", "(metre**2*kilogram*second**(-3)*ampere**(-1))", ("Volt",), ("volts", "Volts")),
    Unit("farad", "F", "(metre**(-2)*(kilogram)**(-1)*second**4*ampere**2)", ("Farad",), ("farads", "Farads")),
    Unit(
        "ohm",
        "O",
        "(metre**2*kilogram*second**(-3)*ampere**(-2))",
        ("Ohm", "Ω", "𝛀", "𝛺", "𝜴", "𝝮", "𝞨"),
        ("ohms", "Ohms"),
    ),
    Unit("siemens", "S", "(metre**(-2)*kilogram**(-1)*second**3*ampere**2)", ("Siemens",)),
    Unit("weber", "Wb", "(metre**2*kilogram*second**(-2)*ampere**(-1))", ("Weber",), ("webers", "Webers")),
    Unit("tesla", "T", "(kilogram*second**(-2)*ampere**(-1))", ("Tesla",), ("teslas", "Teslas")),
    Unit("henry", "H", "(metre**2*kilogram*second**(-2)*ampere**(-2))", ("Henry",), ("henrys", "Henrys")),
    Unit("lumen", "lm", "(candela)", (), ("lumens",)),
    Unit("lux", "lx", "(metre**(-2)*candela)"),
    Unit("becquerel", "Bq", "(second**(-1))", ("Becquerel",), ("becquerels", "Becquerels")),
    Unit("gray", "Gy", "(metre**2*second**(-2))", ("Gray",), ("grays", "Grays")),
    Unit("sievert", "Sv", "(metre**2*second**(-2))", ("Sievert",), ("sieverts", "Sieverts")),
    Unit("katal", "kat", "(second**(-1)*mole)", ("Katal",), ("katals", "Katals")),
    Unit("celsius", CELSIUS_SYMBOL, "(kelvin)", ("Celsius",)),
)
KELVIN_AT_ZERO: Mapping[str, str] = MappingProxyType({"celsius": "27315/100", "fahrenheit": "45967/180"})
"""Temperature scales with an offset: the kelvin at each one's zero.

Added (after the unit's factor) to a temperature written in the scale alone:
``32 °F`` is 32·5/9 + 45967/180 = 273.15 K.
"""

# Tables 6 and 7 of https://physics.nist.gov/cuu/Units/outside.html: the subset whose
# symbols are accepted.
VERY_COMMON_UNITS: tuple[Unit, ...] = (
    Unit("radian", "r", "(1)", (), ("radians",)),  # 'r', not 'rad', to avoid a collision with the rad
    Unit("steradian", "sr", "(1)", (), ("steradians",)),
    Unit("minute", "min", "(60*second)", (), ("minutes",)),
    Unit("hour", "h", "(3600*second)", (), ("hours",)),
    Unit("degree", "deg", "(pi/180)", ("°",), ("degrees",)),
    Unit("litre", "L", "(10**(-3)*metre**3)", ("liter",), ("litres", "liters")),
    Unit("metricton", "t", "(10**3*kilogram)", ("tonne",), ("tonnes",)),
    Unit("neper", "Np", "(1)", ("Neper",), ("nepers", "Nepers")),
    Unit("bel", "B", "((1/2)*2.30258509299405)", ("Bel",), ("bels", "Bels")),  # log(10) = 2.30258509299405
    Unit("electronvolt", "eV", "(1.602176634*10**(-19)*joule)", (), ("electronvolts",)),
    Unit("atomic_mass_unit", "u", "(1.66053906892*10**(-27)*kilogram)", (), ("atomic_mass_units",)),
    Unit("angstrom", "Å", "(10**(-10)*metre)", ("Angstrom", "Ångström"), ("angstroms", "Angstroms")),
)

# Tables 6 and 7 of https://physics.nist.gov/cuu/Units/outside.html, and older units.
# Their symbols are recognised too, so including this set adds ambiguities ('d' is a
# day, 'a' an are).
COMMON_UNITS: tuple[Unit, ...] = (
    Unit("day", "d", "(86400*second)", (), ("days",)),
    Unit("angleminute", "'", "(pi/10800)"),
    Unit("anglesecond", '"', "(pi/648000)"),
    Unit("astronomical_unit", "au", "(149597870700*metre)", (), ("astronomical_units",)),
    Unit("nautical_mile", "nmi", "(1852*metre)", (), ("nautical_miles", "nauticalmiles")),  # symbol from Wikipedia
    Unit("knot", "kn", "((1852/3600)*metre/second)", (), ("knots",)),  # symbol from Wikipedia
    # A bare "da" is read as d (deci) + a (are), a deci-are of 10 m^2, not as the deca prefix on its own.
    Unit("are", "a", "(10**2*metre**2)", (), ("ares",)),
    Unit("hectare", "ha", "(10**4*metre**2)", (), ("hectares",)),
    Unit("bar", "bar", "(10**5*pascal)", (), ("bars",)),
    Unit("atmosphere", "atm", "(101325*pascal)", (), ("atmospheres",)),  # standard atmosphere, exact
    Unit(
        "millimetre_of_mercury",
        "mmHg",
        "(133.322387415*pascal)",  # conventional, exact by definition
        ("millimeter_of_mercury",),
        ("millimetres_of_mercury", "millimeters_of_mercury"),
    ),
    Unit("torr", "Torr", "((101325/760)*pascal)", (), ("torrs",)),
    Unit("barn", "b", "(10**(-28)*metre**2)", (), ("barns",)),
    Unit("curie", "Ci", "(3.7*10**10*becquerel)", ("Curie",), ("curies",)),
    Unit(
        "roentgen", "R", "(2.58*10**(-4)*second*ampere/(kilogram))", ("Roentgen", "Röntgen"), ("roentgens", "Roentgens")
    ),
    Unit("rad", "rad", "(10**(-2)*gray)", (), ("rads",)),
    Unit("rem", "rem", "(10**(-2)*sievert)", (), ("rems",)),
)

# UK imperial units, from https://en.wikipedia.org/wiki/Imperial_units, in SI units
IMPERIAL_UNITS: tuple[Unit, ...] = (
    Unit("inch", "in", "(0.0254*metre)", (), ("inches",)),
    Unit("foot", "ft", "(0.3048*metre)", (), ("feet",)),
    Unit("yard", "yd", "(0.9144*metre)", (), ("yards",)),
    Unit("mile", "mi", "(1609.344*metre)", (), ("miles",)),
    Unit("fluid_ounce", "fl_oz", "(0.00002841310625*metre**3)", (), ("fluid_ounces",)),
    Unit("gill", "gi", "(0.0001420653125*metre**3)", (), ("gills",)),
    Unit("pint", "pt", "(0.00056826125*metre**3)", (), ("pints",)),
    Unit("quart", "qt", "(0.0011365225*metre**3)", (), ("quarts",)),
    Unit("gallon", "gal", "(0.00454609*metre**3)", (), ("gallons",)),
    Unit("ounce", "oz", "(28.349523125*gram)", (), ("ounces",)),
    Unit("pound", "lb", "(0.45359237*kilogram)", (), ("pounds",)),
    Unit("stone", "st", "(6.35029318*kilogram)", (), ("stones",)),
    # US customary volumes, from https://en.wikipedia.org/wiki/United_States_customary_units: smaller than
    # the imperial ones of the same name, so they have their own (a bare "gallon" is the imperial gallon).
    # The US gallon is 231 cubic inches; the others are fractions of it. "US gallon" (with a space) is
    # joined to "US_gallon" by preprocess_quantity.
    Unit("US_gallon", "usgal", "(0.003785411784*metre**3)", (), ("US_gallons",)),
    Unit("US_quart", "usqt", "(0.000946352946*metre**3)", (), ("US_quarts",)),
    Unit("US_pint", "uspt", "(0.000473176473*metre**3)", (), ("US_pints",)),
    Unit("US_cup", "uscup", "(0.0002365882365*metre**3)", (), ("US_cups",)),
    Unit("US_fluid_ounce", "usfl_oz", "(0.0000295735295625*metre**3)", (), ("US_fluid_ounces",)),
    Unit("fahrenheit", FAHRENHEIT_SYMBOL, "((5/9)*kelvin)", ("Fahrenheit",)),
)

# Centimetre-gram-second units, from https://en.wikipedia.org/wiki/Centimetre%E2%80%93gram%E2%80%93second_system_of_units,
# in their own set because the symbols P and G would otherwise read a task's P (power) or G as units.
# The gauss and the maxwell are Gaussian electromagnetic units: their dimensions differ from the tesla's
# and the weber's, so these are the conventional correspondences (1 G to 10^-4 T), not equalities.
CGS_UNITS: tuple[Unit, ...] = (
    Unit("erg", "erg", "(10**(-7)*joule)", (), ("ergs",)),
    Unit("dyne", "dyn", "(10**(-5)*newton)", (), ("dynes",)),
    Unit("poise", "P", "(10**(-1)*pascal*second)", (), ("poises",)),
    Unit("stokes", "St", "(10**(-4)*metre**2/second)"),  # the plural is the same word
    Unit("gauss", "G", "(10**(-4)*tesla)"),  # the plural is the same word
    Unit("maxwell", "Mx", "(10**(-8)*weber)", (), ("maxwells",)),
)

US_UNIT_PREFIX = "US_"
"""How the names of the US customary units start (``US_gallon``)."""

AnyUnit = BaseUnit | Unit

UNIT_SETS: Mapping[str, tuple[AnyUnit, ...]] = MappingProxyType(
    {
        "SI": (*SI_BASE_UNITS, *SI_DERIVED_UNITS),
        "common": (*SI_BASE_UNITS, *SI_DERIVED_UNITS, *COMMON_UNITS, *VERY_COMMON_UNITS),
        "imperial": IMPERIAL_UNITS,
        "CGS": CGS_UNITS,
    }
)
"""Named unit sets (read-only); a quantity's ``unit_sets`` choose which units are recognised."""

DEFAULT_UNIT_SETS = frozenset({"SI", "common", "imperial"})
"""The unit sets recognised unless a quantity chooses others: all but ``CGS``, which is opt-in."""

ALL_UNITS: tuple[AnyUnit, ...] = (
    *SI_BASE_UNITS,
    *SI_DERIVED_UNITS,
    *COMMON_UNITS,
    *VERY_COMMON_UNITS,
    *IMPERIAL_UNITS,
    *CGS_UNITS,
)


def units_in(unit_sets: frozenset[str] | set[str]) -> tuple[AnyUnit, ...]:
    """The units of the given sets, each once, in table order."""
    return tuple(dict.fromkeys(unit for name, units in UNIT_SETS.items() if name in unit_sets for unit in units))


@cache
def unsplittable_names(unit_sets: frozenset[str], all_forms: bool) -> tuple[str, ...]:
    """Names that must not be split into letters: prefixes, units, and dimension names.

    For the units in ``unit_sets``. ``all_forms`` adds unit symbols,
    alternative spellings and plurals (used for the value's preview) to the
    unit names (used for parsing). Cached: every quantity parse asks for them.
    """
    names = {prefix.name for prefix in SI_PREFIXES} | {unit.name for unit in SI_BASE_UNITS}
    names |= {unit.dimension for unit in SI_BASE_UNITS}
    for unit in units_in(unit_sets):
        names |= {unit.name, unit.symbol, *unit.alternatives, *unit.plurals} if all_forms else {unit.name}
    return tuple(sorted(names))


def _conversion_to_base_si() -> dict[str, str]:
    unprefixed = {unit.name: unit.si_expansion for unit in ALL_UNITS if isinstance(unit, Unit)}
    unprefixed.update({unit.name: unit.name for unit in SI_BASE_UNITS})
    prefixed = {
        prefix.name + name: f"({prefix.factor}*{expansion})"
        for prefix in SI_PREFIXES
        for name, expansion in unprefixed.items()
    }
    return {**unprefixed, **prefixed}


CONVERSION_TO_BASE_SI: Mapping[str, str] = MappingProxyType(_conversion_to_base_si())
"""Every unit name (with and without SI prefix) mapped to an expression in SI base units (read-only)."""
