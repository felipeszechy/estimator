"""Load and Haul module: schema for the entities its rules use."""

from __future__ import annotations

from pathlib import Path

from ..engine import Compiler, Model, Schema

RULES_DIR = Path(__file__).resolve().parents[4] / "rules"


def schema() -> Schema:
    s = Schema()
    s.entity("OperatingParameters", singleton=True) \
        .input("interest_rate", "%", "Interest Rate") \
        .input("diesel_price", "AUD/L", "Diesel Price") \
        .input("diesel_supplied_by_contractor", "", "Diesel Supplied by Contractor")
    s.entity("MaterialType") \
        .text("weathering", "Weathering") \
        .input("in_situ_density_dry", "dmt/bcm", "In-situ Dry Density") \
        .input("moisture_content", "%", "Moisture Content") \
        .input("swell_factor", "%", "Swell Factor") \
        .input("fill_factor", "%", "Fill Factor")
    s.entity("EquipmentModel") \
        .text("group", "Equipment Group") \
        .input("capital_cost", "AUD", "Capital Cost") \
        .input("residual_value", "AUD", "Residual Value") \
        .input("depreciation_months", "month", "Depreciation Period") \
        .input("hours_per_month", "h/month", "Operating Hours per Month") \
        .input("maintenance_rate", "AUD/h", "Maintenance Rate") \
        .input("tyre_rate", "AUD/h", "Tyre Rate") \
        .input("fuel_burn", "L/h", "Fuel Burn") \
        .input("bucket_capacity", "lcm", "Bucket Capacity") \
        .input("cycle_time", "s", "Loader Cycle Time") \
        .input("efficiency", "%", "Operating Efficiency") \
        .input("payload", "wmt", "Rated Payload") \
        .input("heaped_capacity", "lcm", "Heaped Capacity") \
        .input("max_bank_volume", "bcm", "Maximum Bank Volume") \
        .input("spot_time", "min", "Spot Time") \
        .input("dump_time", "min", "Dump Time")
    s.entity("Fleet") \
        .ref("loader", "EquipmentModel", "Loader Model") \
        .ref("truck", "EquipmentModel", "Truck Model") \
        .input("min_trucks", "", "Minimum Trucks") \
        .input("max_trucks", "", "Maximum Trucks") \
        .input("round_trucks", "", "Round Trucks Up")
    s.entity("Block") \
        .ref("material", "MaterialType", "Material Type") \
        .ref("fleet", "Fleet", "Load and Haul Fleet") \
        .input("volume", "bcm", "Volume") \
        .input("loaded_travel_time", "min", "Loaded Travel Time") \
        .input("unloaded_travel_time", "min", "Unloaded Travel Time") \
        .input("loader_efficiency_override", "%", "Loader Efficiency Override") \
        .input("truck_efficiency_override", "%", "Truck Efficiency Override")
    return s


def build_model() -> Model:
    s = schema()
    c = Compiler(s)
    path = RULES_DIR / "load_and_haul.rules"
    c.add_text(path.read_text(encoding="utf-8"), source=path.name)
    c.compile()
    return Model(s, c)
