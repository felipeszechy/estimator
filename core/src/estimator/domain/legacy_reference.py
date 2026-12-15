"""Emulation of the reference spreadsheet's load and haul calculation (golden tests only)."""

from __future__ import annotations

from ..engine import Compiler, Model, Schema
from .project import RULES_DIR


def schema() -> Schema:
    s = Schema()
    s.entity("Legacy", singleton=True) \
        .input("bucket", "lcm").input("swing", "s").input("payload", "wmt") \
        .input("max_bcm", "bcm").input("max_lcm", "lcm").input("inflection", "") \
        .input("min_trucks", "").input("max_trucks", "").input("spot", "min").input("dump", "min") \
        .input("fix_c3", "").input("fix_c9", "").input("fix_c10", "")
    s.entity("LegacyBlock") \
        .input("loader_volume", "bcm").input("swell", "lcm/bcm").input("fill", "") \
        .input("sg_wet", "wmt/bcm").input("ltt", "min").input("utt", "min") \
        .input("loader_efficiency", "min/h").input("truck_efficiency", "min/h").input("loader_waste", "") \
        .optional("spot", "min").optional("dump", "min")
    return s


def build_model() -> Model:
    s = schema()
    c = Compiler(s)
    path = RULES_DIR / "legacy" / "reference_load_and_haul.rules"
    c.add_text(path.read_text(encoding="utf-8"), source=path.name)
    c.compile()
    return Model(s, c)


def load_reference(m: Model, data: dict, fixes: tuple[str, ...] = ()) -> list[dict]:
    p = data["params"]
    m.load("Legacy", [{**{k: p[k] for k in ("bucket", "swing", "payload", "max_bcm", "max_lcm", "inflection",
                                             "min_trucks", "max_trucks", "spot", "dump")},
                       **{f: (1 if f in fixes else 0) for f in ("fix_c3", "fix_c9", "fix_c10")}}])
    blocks = [b for b in data["blocks"] if (b.get("LoaderBcm") or 0) > 0]
    m.load("LegacyBlock", [{
        "key": f"row{b['row']}", "loader_volume": b["LoaderBcm"], "swell": b["swell"], "fill": b["fill"],
        "sg_wet": b["sg_wet"], "ltt": b["ltt"], "utt": b["utt"], "loader_efficiency": b["loader_eff"],
        "truck_efficiency": b["truck_eff"], "loader_waste": b.get("loader_waste") or 0,
        "spot": b.get("spot") or 0, "dump": b.get("dump") or 0,
    } for b in blocks])
    return blocks
