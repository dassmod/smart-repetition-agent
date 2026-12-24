"""
Stand-ins that more than one test file uses.
"""

import zlib

import numpy as np
import pytest

from agent.src.retrieval import store


def word_count_vectors(texts):
    """One row per text, one column per word bucket. Shared words give close vectors."""
    vectors = np.zeros((len(texts), 256))
    for row, text in enumerate(texts):
        for word in text.lower().split():
            vectors[row, zlib.crc32(word.strip('.,?!:;*()"').encode()) % 256] += 1
    return vectors


@pytest.fixture
def word_embedder(monkeypatch):
    """
    Swap the embedding model for word counting.

    The real model downloads its weights on first use, and a test run should
    not need the network. Counting words is enough to exercise the code in this
    repo that builds, saves and searches an index. It says nothing about how
    well the real model finds a passage by meaning.
    """
    calls = []

    def embed_texts(texts):
        calls.append(len(texts))
        return word_count_vectors(texts)

    monkeypatch.setattr(store, "embed_texts", embed_texts)
    monkeypatch.setattr(store, "embed_query", lambda text: word_count_vectors([text])[0])
    return calls   # one entry per batch that was embedded
