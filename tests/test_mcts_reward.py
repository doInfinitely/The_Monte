"""Tests for src.mcts.reward — StyleDistance reward functions."""
from __future__ import annotations

from unittest.mock import patch, MagicMock

import numpy as np
import pytest

from src.mcts.reward import (
    StyleProfile,
    build_style_profile,
    compute_style_reward,
    compute_style_reward_async,
    _chunk_text,
)


# ── Mock helpers ──────────────────────────────────────────────────────────

def _fake_encode(texts, show_progress_bar=False):
    """Return deterministic fake embeddings (dim=8) seeded by text hash."""
    embeddings = []
    for t in texts:
        rng = np.random.RandomState(hash(t) % 2**31)
        vec = rng.randn(8).astype(np.float32)
        vec /= np.linalg.norm(vec)
        embeddings.append(vec)
    return np.array(embeddings)


@pytest.fixture(autouse=True)
def _mock_model():
    """Mock SentenceTransformer to avoid downloading the real model."""
    mock = MagicMock()
    mock.encode = _fake_encode
    with patch("src.mcts.reward._get_model", return_value=mock):
        yield


# ── _chunk_text ──────────────────────────────────────────────────────────

def test_chunk_text_short():
    """Short text stays as a single chunk."""
    chunks = _chunk_text("This is a short paragraph with enough characters to pass the 20-char filter.")
    assert len(chunks) == 1


def test_chunk_text_multiple_paragraphs():
    """Multiple paragraphs are split."""
    text = "First paragraph is long enough.\n\nSecond paragraph is also long enough."
    chunks = _chunk_text(text)
    assert len(chunks) == 2


def test_chunk_text_long_paragraph_splits():
    """A paragraph exceeding max_tokens*4 chars gets split by sentence."""
    long_para = ". ".join(["This is sentence number {}".format(i) for i in range(200)])
    chunks = _chunk_text(long_para, max_tokens=64)
    assert len(chunks) > 1


def test_chunk_text_filters_short():
    """Chunks under 20 characters are dropped."""
    text = "Hi.\n\nThis is a long enough paragraph that passes the filter."
    chunks = _chunk_text(text)
    assert all(len(c) > 20 for c in chunks)


def test_chunk_text_empty():
    """Empty text returns no chunks."""
    assert _chunk_text("") == []
    assert _chunk_text("   ") == []


# ── build_style_profile ─────────────────────────────────────────────────

def test_build_style_profile_basic():
    """Profile builds successfully from multiple texts."""
    texts = [
        "This is a sample writing passage that demonstrates the author's style. " * 3,
        "Another example of writing that shows how the author tends to structure things. " * 3,
    ]
    profile = build_style_profile(texts)
    assert isinstance(profile, StyleProfile)
    assert profile.n_texts == 2
    assert profile.n_chunks > 0
    assert profile.centroid.shape == (8,)


def test_build_style_profile_skips_short():
    """Texts under 50 chars are skipped."""
    texts = ["Too short.", "This is a long enough text to be included in the style profile analysis. " * 3]
    profile = build_style_profile(texts)
    assert profile.n_texts == 2  # n_texts counts input list length
    assert profile.n_chunks >= 1


def test_build_style_profile_empty_raises():
    """Empty corpus raises ValueError."""
    with pytest.raises(ValueError, match="No usable text"):
        build_style_profile([])


def test_build_style_profile_all_short_raises():
    """Corpus of only short texts raises ValueError."""
    with pytest.raises(ValueError, match="No usable text"):
        build_style_profile(["short", "tiny"])


# ── compute_style_reward ─────────────────────────────────────────────────

def test_compute_style_reward_range():
    """Reward is always in [0, 1]."""
    texts = ["This is an example writing sample for building the style profile centroid. " * 3]
    profile = build_style_profile(texts)

    for candidate in [
        "A candidate essay with different style but similar structure. " * 3,
        "Completely different approach to writing about things. " * 3,
        texts[0],  # same as corpus
    ]:
        score = compute_style_reward(candidate, profile)
        assert 0.0 <= score <= 1.0, f"Score {score} out of range"


def test_compute_style_reward_empty_candidate():
    """Empty candidate text returns 0.0."""
    texts = ["This is a long enough sample text for building a meaningful style profile. " * 3]
    profile = build_style_profile(texts)
    assert compute_style_reward("", profile) == 0.0


def test_compute_style_reward_short_candidate():
    """Very short candidate (under chunk threshold) returns 0.0."""
    texts = ["This is a long enough sample text for building a meaningful style profile. " * 3]
    profile = build_style_profile(texts)
    assert compute_style_reward("Hi.", profile) == 0.0


def test_compute_style_reward_self_similarity():
    """Text scored against its own profile should score well (above 0.5 in remapped space)."""
    text = "This is a distinctive writing sample that has a clear and recognizable style. " * 5
    profile = build_style_profile([text])
    score = compute_style_reward(text, profile)
    assert score > 0.5


# ── compute_style_reward_async ───────────────────────────────────────────

@pytest.mark.asyncio
async def test_compute_style_reward_async_matches_sync():
    """Async wrapper returns same result as sync."""
    texts = ["A sample text for testing the async vs sync consistency of the reward. " * 3]
    profile = build_style_profile(texts)
    candidate = "Different style candidate for comparison. " * 3

    sync_score = compute_style_reward(candidate, profile)
    async_score = await compute_style_reward_async(candidate, profile)
    assert sync_score == async_score
