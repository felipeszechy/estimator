from estimator.catalogue import load_entities, load_fields


def test_every_field_belongs_to_an_entity():
    entities = {e["entity_id"] for e in load_entities()}
    assert all(f.entity_id in entities for f in load_fields())


def test_field_ids_are_unique_per_entity():
    seen = set()
    for f in load_fields():
        key = (f.entity_id, f.field_id)
        assert key not in seen, key
        seen.add(key)


def test_field_counts_match_entity_table():
    counts: dict[str, int] = {}
    for f in load_fields():
        counts[f.entity_id] = counts.get(f.entity_id, 0) + 1
    for e in load_entities():
        assert counts[e["entity_id"]] == int(e["field_count"])
