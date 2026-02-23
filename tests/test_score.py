"""Tests for src/normalize/score.py — relevance + match scoring."""

from __future__ import annotations

import pytest

from src.normalize.score import (
    _tokenize,
    compute_text_relevance,
    compute_final_score,
    score_comp,
    score_comps_batch,
)
from src.core.models import CompsRecord


def _make_comp(**overrides) -> CompsRecord:
    defaults = dict(
        source="ebay",
        listing_id="test-1",
        url="https://ebay.com/itm/1",
        scraped_at="2025-01-01T00:00:00Z",
        title="Sony WH-1000XM4 Wireless Headphones Black",
        status="sold",
    )
    defaults.update(overrides)
    return CompsRecord(**defaults)


# ── tokenizer ────────────────────────────────────────────────────────────


class TestTokenize:
    def test_basic_split(self):
        assert _tokenize("Sony WH-1000XM4") == ["sony", "wh", "1000xm4"]

    def test_removes_stopwords(self):
        tokens = _tokenize("the Sony headphones for a great price")
        assert "the" not in tokens
        assert "for" not in tokens
        assert "a" not in tokens
        assert "sony" in tokens

    def test_empty_string(self):
        assert _tokenize("") == []

    def test_punctuation_stripped(self):
        tokens = _tokenize("Hello, World! (test)")
        assert tokens == ["hello", "world", "test"]

    def test_slash_separated(self):
        assert "red" in _tokenize("red/blue/green")
        assert "blue" in _tokenize("red/blue/green")


# ── text relevance ───────────────────────────────────────────────────────


class TestComputeTextRelevance:
    def test_exact_match_query_tokens(self):
        score = compute_text_relevance(
            "sony wh-1000xm4", "Sony WH-1000XM4 Wireless Headphones"
        )
        assert score == 1.0

    def test_partial_match(self):
        score = compute_text_relevance(
            "sony headphones wireless",
            "Sony WH-1000XM4 Wireless Headphones Black",
        )
        assert 0.5 < score <= 1.0

    def test_no_match(self):
        score = compute_text_relevance(
            "nintendo switch", "Sony WH-1000XM4 Wireless Headphones"
        )
        assert score == 0.0

    def test_empty_query(self):
        assert compute_text_relevance("", "Sony Headphones") == 0.0

    def test_empty_title(self):
        assert compute_text_relevance("sony headphones", "") == 0.0

    def test_both_empty(self):
        assert compute_text_relevance("", "") == 0.0

    def test_case_insensitive(self):
        a = compute_text_relevance("SONY WH", "sony wh-1000xm4")
        b = compute_text_relevance("sony wh", "SONY WH-1000XM4")
        assert a == b

    def test_score_range(self):
        score = compute_text_relevance("test query words", "test words here")
        assert 0.0 <= score <= 1.0

    def test_query_subset_of_title_scores_one(self):
        score = compute_text_relevance("headphones", "Sony Wireless Headphones")
        assert score == 1.0

    def test_stopwords_ignored_in_scoring(self):
        s1 = compute_text_relevance("sony headphones", "sony headphones")
        s2 = compute_text_relevance("the sony headphones", "a sony headphones")
        assert s1 == s2


# ── final score ──────────────────────────────────────────────────────────


class TestComputeFinalScore:
    def test_all_perfect(self):
        score = compute_final_score(
            text_relevance=1.0,
            image_similarity=1.0,
            proof_confidence=1.0,
            is_sold=True,
        )
        assert score == 1.0

    def test_all_zero(self):
        score = compute_final_score(
            text_relevance=0.0,
            image_similarity=0.0,
            proof_confidence=0.0,
            is_sold=False,
        )
        assert score == 0.0

    def test_text_only(self):
        score = compute_final_score(text_relevance=1.0)
        assert score == pytest.approx(0.75, abs=0.01)

    def test_image_none_redistributes_weight(self):
        with_image = compute_final_score(
            text_relevance=0.8, image_similarity=0.8
        )
        without_image = compute_final_score(
            text_relevance=0.8, image_similarity=None
        )
        assert without_image > with_image * 0.5

    def test_sold_bonus(self):
        not_sold = compute_final_score(text_relevance=0.5, is_sold=False)
        sold = compute_final_score(text_relevance=0.5, is_sold=True)
        assert sold > not_sold

    def test_proof_increases_score(self):
        no_proof = compute_final_score(text_relevance=0.5, proof_confidence=0.0)
        with_proof = compute_final_score(text_relevance=0.5, proof_confidence=1.0)
        assert with_proof > no_proof

    def test_clamped_to_unit_interval(self):
        score = compute_final_score(
            text_relevance=1.5, image_similarity=1.5,
            proof_confidence=1.5, is_sold=True,
        )
        assert score <= 1.0

    def test_negative_clamped_to_zero(self):
        score = compute_final_score(text_relevance=-1.0)
        assert score >= 0.0

    def test_weights_sum_to_one(self):
        from src.normalize.score import _W_TEXT, _W_IMAGE, _W_PROOF, _W_SOLD
        assert _W_TEXT + _W_IMAGE + _W_PROOF + _W_SOLD == pytest.approx(1.0)


# ── score_comp (single record) ──────────────────────────────────────────


class TestScoreComp:
    def test_fills_text_relevance(self):
        comp = _make_comp(title="Sony WH-1000XM4 Headphones")
        scored = score_comp(comp, "sony wh-1000xm4")
        assert scored.text_relevance_score > 0.0

    def test_fills_final_match_score(self):
        comp = _make_comp(status="sold", proof_confidence=0.8)
        scored = score_comp(comp, "sony headphones")
        assert scored.final_match_score > 0.0

    def test_sold_vs_active(self):
        sold = score_comp(
            _make_comp(status="sold", title="sony headphones"), "sony headphones"
        )
        active = score_comp(
            _make_comp(status="active", title="sony headphones"), "sony headphones"
        )
        assert sold.final_match_score > active.final_match_score

    def test_image_similarity_used_when_present(self):
        comp_no_img = _make_comp(image_similarity_score=None)
        comp_img = _make_comp(image_similarity_score=0.9)
        scored_no = score_comp(comp_no_img, "sony headphones")
        scored_img = score_comp(comp_img, "sony headphones")
        assert scored_no.final_match_score != scored_img.final_match_score

    def test_mutates_in_place(self):
        comp = _make_comp()
        result = score_comp(comp, "sony")
        assert result is comp


# ── score_comps_batch ────────────────────────────────────────────────────


class TestScoreCompsBatch:
    def test_returns_sorted_descending(self):
        comps = [
            _make_comp(listing_id="low", title="Bose QC45"),
            _make_comp(listing_id="high", title="Sony WH-1000XM4"),
        ]
        scored = score_comps_batch(comps, "sony wh-1000xm4")
        assert scored[0].listing_id == "high"
        assert scored[-1].listing_id == "low"

    def test_all_scored(self):
        comps = [_make_comp(listing_id=str(i)) for i in range(5)]
        scored = score_comps_batch(comps, "sony")
        assert all(c.final_match_score >= 0.0 for c in scored)
        assert all(c.text_relevance_score >= 0.0 for c in scored)

    def test_empty_list(self):
        assert score_comps_batch([], "anything") == []

    def test_single_comp(self):
        comps = [_make_comp()]
        scored = score_comps_batch(comps, "sony")
        assert len(scored) == 1
        assert scored[0].final_match_score > 0.0

    def test_deterministic(self):
        comps1 = [_make_comp(listing_id="a"), _make_comp(listing_id="b", title="Bose")]
        comps2 = [_make_comp(listing_id="a"), _make_comp(listing_id="b", title="Bose")]
        s1 = score_comps_batch(comps1, "sony")
        s2 = score_comps_batch(comps2, "sony")
        for a, b in zip(s1, s2):
            assert a.final_match_score == b.final_match_score
            assert a.text_relevance_score == b.text_relevance_score

    def test_high_relevance_beats_low(self):
        comps = [
            _make_comp(listing_id="irrelevant", title="Banana phone case"),
            _make_comp(listing_id="relevant", title="Sony WH-1000XM4 Headphones"),
        ]
        scored = score_comps_batch(comps, "sony wh-1000xm4 headphones")
        assert scored[0].listing_id == "relevant"
