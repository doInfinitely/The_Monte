"""Writing-style reward signal for MCTS over essay variants.

Uses StyleDistance (Patel et al., 2025) — a content-independent style
embedding model trained via contrastive learning on synthetic parallel
examples across 40 style features. Built on RoBERTa-base.

    Paper:  https://arxiv.org/abs/2410.12757
    Model:  https://huggingface.co/StyleDistance/styledistance

The reward is the cosine similarity between the style embedding of the
candidate text and the centroid style embedding of the author's corpus.
Because StyleDistance is explicitly content-independent, this score
reflects stylistic similarity without being confounded by topic overlap.

Usage:
    profile = build_style_profile(corpus_texts)
    score = compute_style_reward(candidate_text, profile)
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List

import numpy as np
from sentence_transformers import SentenceTransformer
from sentence_transformers.util import cos_sim


# ── Model loading (lazy singleton) ──────────────────────────────────────

_model: SentenceTransformer | None = None


def _get_model() -> SentenceTransformer:
    global _model
    if _model is None:
        _model = SentenceTransformer("StyleDistance/styledistance")
    return _model


# ── Chunking ────────────────────────────────────────────────────────────

def _chunk_text(text: str, max_tokens: int = 512) -> List[str]:
    """Split text into chunks that fit the model's context window.

    StyleDistance is RoBERTa-based (512 token limit). We chunk by
    paragraphs first, then by sentences if a paragraph is too long.
    Rough heuristic: 1 token ≈ 4 chars.
    """
    max_chars = max_tokens * 4
    paragraphs = [p.strip() for p in text.split('\n\n') if p.strip()]

    chunks = []
    for para in paragraphs:
        if len(para) <= max_chars:
            chunks.append(para)
        else:
            # Split long paragraphs by sentence
            sents = re.split(r'(?<=[.!?])\s+', para)
            current = ""
            for sent in sents:
                if len(current) + len(sent) + 1 > max_chars:
                    if current:
                        chunks.append(current.strip())
                    current = sent
                else:
                    current = current + " " + sent if current else sent
            if current:
                chunks.append(current.strip())

    return [c for c in chunks if len(c) > 20]


# ── Style profile ──────────────────────────────────────────────────────

@dataclass
class StyleProfile:
    """Pre-computed style centroid from an author's corpus."""
    centroid: np.ndarray
    n_texts: int
    n_chunks: int


def build_style_profile(corpus_texts: List[str]) -> StyleProfile:
    """Build a style profile from the author's writing samples.

    Embeds each text (chunked to fit context window), then averages
    all chunk embeddings into a single centroid.
    """
    model = _get_model()

    all_chunks = []
    for text in corpus_texts:
        if len(text.strip()) < 50:
            continue
        chunks = _chunk_text(text)
        all_chunks.extend(chunks)

    if not all_chunks:
        raise ValueError("No usable text in corpus")

    embeddings = model.encode(all_chunks, show_progress_bar=True)
    centroid = np.mean(embeddings, axis=0)

    return StyleProfile(
        centroid=centroid,
        n_texts=len(corpus_texts),
        n_chunks=len(all_chunks),
    )


# ── Reward computation ─────────────────────────────────────────────────

def compute_style_reward(candidate: str, profile: StyleProfile) -> float:
    """Cosine similarity between candidate's style and the author centroid.

    Returns a value in [0, 1] suitable for MCTS reward.
    """
    model = _get_model()
    chunks = _chunk_text(candidate)
    if not chunks:
        return 0.0

    embeddings = model.encode(chunks, show_progress_bar=False)
    candidate_centroid = np.mean(embeddings, axis=0)

    sim = cos_sim(
        candidate_centroid.reshape(1, -1),
        profile.centroid.reshape(1, -1),
    ).item()

    # Remap from [-1, 1] cosine to [0, 1]
    return max(0.0, min(1.0, (sim + 1) / 2))


async def compute_style_reward_async(
    candidate: str, profile: StyleProfile
) -> float:
    """Async wrapper — StyleDistance runs locally so this is just sync."""
    return compute_style_reward(candidate, profile)
