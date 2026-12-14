"""Scale check: a large synthetic project must calculate quickly and stay consistent."""

import time

from estimator.domain.project import build_model, load_project
from tests.fixtures import sample_data


def test_twenty_thousand_blocks_and_eighty_thousand_quantities():
    d = sample_data()
    d["Period"] = [{"key": f"P{n}", "number": n, "days": 30, "months": 0.986, "label": f"P{n}"} for n in range(1, 121)]
    d["Block"] = [{"key": f"B{i}", "material": "FRW" if i % 2 else "OXW", "fleet": "F1", "blast_pattern": "BP",
                   "blast_share": 100, "loaded_travel_time": 5 + i % 9, "unloaded_travel_time": 3 + i % 7}
                  for i in range(20_000)]
    d["BlockQuantity"] = [{"key": f"q{i}-{j}", "block": f"B{i}", "period": f"P{1 + (i + j) % 120}", "volume": 2_500}
                          for i in range(20_000) for j in range(4)]
    m = build_model()
    start = time.perf_counter()
    load_project(m, d)
    full = time.perf_counter() - start
    assert full < 5.0, f"load and full calculation took {full:.2f} s"
    m.set_input("BlockQuantity", "q5-1", "volume", 12_345, author="test")
    start = time.perf_counter()
    m.calculate()
    assert time.perf_counter() - start < 2.0
    assert m.verify_against_full_recalculation() == []
