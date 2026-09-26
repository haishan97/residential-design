from residential_design.knowledge import (
    knowledge_value,
    load_knowledge_entries,
    search_knowledge,
)


def test_knowledge_values_and_verification_boundaries():
    assert knowledge_value("CN.WATER.DRAIN.DN50.SLOPE", "minimum_slope") == 0.035
    entries = load_knowledge_entries()
    statuses = {entry["verification_status"] for entry in entries}
    assert "needs_official_verification" in statuses
    assert "unverified_advisory" in statuses
    assert all(entry.get("source_ref") for entry in entries)


def test_knowledge_search_matches_title_and_tags():
    drain = search_knowledge("DN110 排水坡度")
    circuits = search_knowledge("厨房 独立回路")

    assert drain[0]["id"] == "CN.WATER.DRAIN.DN110.SLOPE"
    assert circuits[0]["id"] == "CN.ELECTRIC.CIRCUIT.KITCHEN"
