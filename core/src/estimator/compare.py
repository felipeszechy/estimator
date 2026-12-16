"""Compare two versions (or a version and the working copy): inputs, overrides and results."""

from __future__ import annotations

from .results import total_labels


def _rows_by_key(rows: list[dict], entity: str) -> dict[str, dict]:
    return {str(r.get("key", entity)): r for r in rows}


def compare_inputs(a: dict, b: dict) -> list[dict]:
    """Every input difference: rows added, removed and fields changed."""
    out = []
    da, db = a.get("data", {}), b.get("data", {})
    for ent in sorted(set(da) | set(db)):
        ra, rb = _rows_by_key(da.get(ent, []), ent), _rows_by_key(db.get(ent, []), ent)
        for k in ra.keys() - rb.keys():
            out.append({"entity": ent, "key": k, "change": "Removed"})
        for k in rb.keys() - ra.keys():
            out.append({"entity": ent, "key": k, "change": "Added"})
        for k in ra.keys() & rb.keys():
            if ra[k] == rb[k]:
                continue
            for f in sorted((set(ra[k]) | set(rb[k])) - {"key"}):
                if ra[k].get(f) != rb[k].get(f):
                    out.append({"entity": ent, "key": k, "field": f, "change": "Changed",
                                "before": ra[k].get(f), "after": rb[k].get(f)})
    sa, sb = {i["code"]: i for i in a.get("sor", [])}, {i["code"]: i for i in b.get("sor", [])}
    for c in sorted(sa.keys() ^ sb.keys()):
        out.append({"entity": "ScheduleOfRates", "key": c, "change": "Removed" if c in sa else "Added"})
    for c in sorted(sa.keys() & sb.keys()):
        if sa[c] != sb[c]:
            out.append({"entity": "ScheduleOfRates", "key": c, "change": "Changed"})
    oa = {(o["entity"], o["field"], o["key"]): o for o in a.get("overrides", [])}
    ob = {(o["entity"], o["field"], o["key"]): o for o in b.get("overrides", [])}
    for k in sorted(oa.keys() | ob.keys()):
        if k not in ob:
            out.append({"entity": k[0], "field": k[1], "key": k[2], "change": "Override removed",
                        "before": oa[k]["value"]})
        elif k not in oa:
            out.append({"entity": k[0], "field": k[1], "key": k[2], "change": "Override added",
                        "after": ob[k]["value"], "reason": ob[k]["reason"]})
        elif oa[k]["value"] != ob[k]["value"]:
            out.append({"entity": k[0], "field": k[1], "key": k[2], "change": "Override changed",
                        "before": oa[k]["value"], "after": ob[k]["value"], "reason": ob[k]["reason"]})
    return out


def _delta(x, y) -> dict:
    d = None if x is None or y is None else y - x
    pct = None if d is None or not x else d / abs(x) * 100
    return {"before": x, "after": y, "difference": d, "difference_percent": pct}


def compare_results(a: dict, b: dict) -> dict:
    labels = total_labels()
    totals = []
    for f in a.get("totals", {}).keys() | b.get("totals", {}).keys():
        label, unit = labels.get(f, (f, ""))
        totals.append({"field": f, "label": label, "unit": unit,
                       **_delta(a["totals"].get(f), b["totals"].get(f))})
    order = list(labels)
    totals.sort(key=lambda r: order.index(r["field"]) if r["field"] in order else 99)
    rates = []
    for c in sorted(a.get("rates", {}).keys() | b.get("rates", {}).keys()):
        x, y = a["rates"].get(c, {}), b["rates"].get(c, {})
        rates.append({"code": c, "description": (y or x).get("description", ""), "unit": (y or x).get("unit", ""),
                      "sell_rate": _delta(x.get("sell_rate"), y.get("sell_rate")),
                      "quantity": _delta(x.get("quantity"), y.get("quantity")),
                      "amount": _delta(x.get("amount"), y.get("amount"))})
    periods = {}
    for f in a.get("periods", {}).keys() | b.get("periods", {}).keys():
        pa, pb = a["periods"].get(f, {}), b["periods"].get(f, {})
        periods[f] = [{"period": k, **_delta(pa.get(k), pb.get(k))} for k in list(dict.fromkeys([*pa, *pb]))]
    return {"totals": totals, "rates": rates, "periods": periods}


def compare(doc_a: dict, res_a: dict, doc_b: dict, res_b: dict) -> dict:
    inputs = compare_inputs(doc_a, doc_b)
    return {"inputs": inputs, "input_changes": len(inputs), **compare_results(res_a, res_b)}


def compare_rows_as_text(text_a: dict[tuple[str, str], str], text_b: dict[tuple[str, str], str],
                         rest_a: dict, rest_b: dict, res_a: dict, res_b: dict) -> dict:
    """compare() for two sides given as each row's stored text (entity, key -> canonical JSON): rows whose text
    is the same are equal without being read, so a model of a hundred thousand rows compares in a blink.
    rest_a and rest_b carry the Schedule of Rates and the overrides, as in a document."""
    import json
    out = []
    for e, k in sorted(text_a.keys() - text_b.keys()):
        out.append({"entity": e, "key": k, "change": "Removed"})
    for e, k in sorted(text_b.keys() - text_a.keys()):
        out.append({"entity": e, "key": k, "change": "Added"})
    get = text_b.get
    differ = [key for key, sa in text_a.items() if (sb := get(key)) is not None and sb != sa]
    for ent, k in sorted(differ):
        ra, rb = json.loads(text_a[(ent, k)]), json.loads(text_b[(ent, k)])
        for f in sorted((set(ra) | set(rb)) - {"key"}):
            if ra.get(f) != rb.get(f):
                out.append({"entity": ent, "key": k, "field": f, "change": "Changed",
                            "before": ra.get(f), "after": rb.get(f)})
    out += compare_inputs({"sor": rest_a.get("sor", []), "overrides": rest_a.get("overrides", [])},
                          {"sor": rest_b.get("sor", []), "overrides": rest_b.get("overrides", [])})
    return {"inputs": out, "input_changes": len(out), **compare_results(res_a, res_b)}
