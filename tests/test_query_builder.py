"""Tests for src/pipeline/query_builder — multi-query generation."""
from src.pipeline.query_builder import build_queries


def test_empty_candidates():
    """Empty candidates list returns fallback."""
    assert build_queries([]) == ["unknown item"]


def test_name_only():
    """Candidate with name only produces just the name as a query."""
    cands = [{"name": "vintage lamp", "brand": None, "model": None, "confidence": 0.5}]
    result = build_queries(cands)
    assert "vintage lamp" in result


def test_name_and_brand():
    """Candidate with name+brand produces name+brand and name queries."""
    cands = [{"name": "Air Max 90", "brand": "Nike", "model": None, "confidence": 0.8}]
    result = build_queries(cands)
    assert "Air Max 90 Nike" in result
    assert "Air Max 90" in result


def test_full_candidate():
    """Candidate with all fields produces 4 query variants."""
    cands = [{"name": "Air Max 90", "brand": "Nike", "model": "AM90", "confidence": 0.9}]
    result = build_queries(cands)
    assert "Nike AM90 Air Max 90" in result
    assert "Air Max 90 Nike" in result
    assert "Air Max 90 AM90" in result
    assert "Air Max 90" in result


def test_dedup_case_insensitive():
    """Duplicate queries (case-insensitive) are removed."""
    cands = [
        {"name": "Widget", "brand": None, "model": None, "confidence": 0.9},
        {"name": "widget", "brand": None, "model": None, "confidence": 0.5},
    ]
    result = build_queries(cands)
    lower_results = [q.lower() for q in result]
    assert lower_results.count("widget") == 1


def test_max_queries():
    """Result is capped at max_queries."""
    cands = [
        {"name": f"Item {i}", "brand": f"Brand{i}", "model": f"Model{i}", "confidence": 0.9 - i * 0.1}
        for i in range(5)
    ]
    result = build_queries(cands, max_queries=3)
    assert len(result) <= 3


def test_whitespace_collapsed():
    """Extra whitespace in candidate fields is collapsed."""
    cands = [{"name": "  vintage   lamp  ", "brand": "  Ikea  ", "model": None, "confidence": 0.5}]
    result = build_queries(cands)
    for q in result:
        assert "  " not in q
        assert not q.startswith(" ")
        assert not q.endswith(" ")


def test_sorted_by_confidence():
    """Higher confidence candidates generate queries first."""
    cands = [
        {"name": "Low Item", "brand": None, "model": None, "confidence": 0.1},
        {"name": "High Item", "brand": None, "model": None, "confidence": 0.9},
    ]
    result = build_queries(cands)
    assert result[0] == "High Item"
