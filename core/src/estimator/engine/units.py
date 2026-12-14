"""Mining units for Estimator.

Bank volume, loose volume, wet mass, dry mass and each currency are separate
dimensions, so the engine refuses to add bcm to lcm, or tonnes to bcm, unless a
rule converts them explicitly (for example with a density or a swell factor).
"""

from __future__ import annotations

from functools import lru_cache

import pint

_DEFINITIONS = """
bank_cubic_metre = [bank_volume] = bcm
loose_cubic_metre = [loose_volume] = lcm
wet_tonne = [wet_mass] = wmt
dry_tonne = [dry_mass] = dmt
australian_dollar = [currency_aud] = AUD
us_dollar = [currency_usd] = USD
period_count = [period] = period
shift_count = [shift] = shift
trip_count = [trip] = trip
pass_count = [pass] = passes
each = [] = ea
unit_count = [] = unit
person = [] = people
percent_ratio = 0.01 = pct
"""


@lru_cache(maxsize=1)
def registry() -> pint.UnitRegistry:
    ureg = pint.UnitRegistry(autoconvert_offset_to_baseunit=True)
    for line in _DEFINITIONS.strip().splitlines():
        ureg.define(line.strip())
    return ureg


class UnitError(ValueError):
    """Raised when units in a rule are not compatible."""


def parse_unit(text: str) -> pint.Unit:
    """Parse a unit string such as 'bcm/h', 'AUD/bcm', 'L/h', '%', '' (dimensionless)."""
    text = (text or "").strip()
    if text in ("", "-", "ratio", "number"):
        return registry().dimensionless
    text = text.replace("%", "pct").replace("³", "**3")
    try:
        return registry().parse_units(text)
    except Exception as exc:  # pint raises several types
        raise UnitError(f"Unknown unit '{text}'") from exc


def factor(src: pint.Unit, dst: pint.Unit) -> float:
    """Multiplier that converts a value in src into dst. Raises UnitError if incompatible."""
    ureg = registry()
    try:
        return float(ureg.Quantity(1.0, src).to(dst).magnitude)
    except pint.DimensionalityError as exc:
        raise UnitError(f"Cannot convert '{format_unit(src)}' to '{format_unit(dst)}'") from exc


def compatible(a: pint.Unit, b: pint.Unit) -> bool:
    ureg = registry()
    return ureg.Quantity(1.0, a).dimensionality == ureg.Quantity(1.0, b).dimensionality


def format_unit(u: pint.Unit) -> str:
    s = f"{u:~}"
    return s.replace("pct", "%").replace(" ", "") or "-"
