"""
Retrieval without the embedding model.

A stand-in that counts words replaces the model (see conftest.py). That is
enough to check the parts written in this repo: chunking, the cosine score, the
ranking, and save and load.
"""

import numpy as np
import pytest

from agent.src.retrieval import store
from agent.src.settings import REPO_ROOT

DEMO_COURSES = REPO_ROOT / "data" / "demo_courses.json"
LESSON_01 = "Lesson 01 - Extraction and Strength"
LESSON_02 = "Lesson 02 - Why Grind Size Changes Everything"


@pytest.fixture
def index(word_embedder, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)   # the demo lessons must be found from any folder

    built = store.VaultIndex()
    built.build(str(DEMO_COURSES))
    return built


def test_frontmatter_is_removed_and_the_body_kept():
    assert store.strip_frontmatter("---\ntags: [a]\n---\n\n# Title\n\nBody.") == "# Title\n\nBody."
    assert store.strip_frontmatter("# No frontmatter") == "# No frontmatter"


def test_a_chunk_never_cuts_a_paragraph():
    paragraphs = [" ".join(["word"] * 120) for _ in range(3)]

    chunks = store.chunk_content("\n\n".join(paragraphs), target_words=200)

    # two of them together would cross 200 words, so each one stays whole and alone
    assert chunks == paragraphs


def test_a_paragraph_longer_than_the_target_stays_whole():
    long_paragraph = " ".join(["word"] * 300)
    assert store.chunk_content(long_paragraph, target_words=200) == [long_paragraph]


def test_short_paragraphs_are_packed_into_one_chunk():
    body = "\n\n".join(["one two three"] * 4)
    assert store.chunk_content(body, target_words=200) == [body]


def test_the_demo_course_is_read_through_its_relative_paths(index):
    assert set(index.lesson_content) == {LESSON_01, LESSON_02}
    assert index.embeddings.shape[0] == len(index.chunks) > 0
    # the frontmatter block never reaches the lesson text
    assert index.get_lesson_content(LESSON_01).startswith("# Extraction and Strength")
    assert index.get_lesson_content("No such lesson") == ""


def test_search_puts_the_matching_lesson_first(index):
    hits = index.search("why does a finer grind expose more surface area", k=3)

    assert hits[0]["lesson_name"] == LESSON_02
    scores = [hit["score"] for hit in hits]
    assert scores == sorted(scores, reverse=True)


def test_a_chunk_searched_by_its_own_text_scores_one(index):
    chunk = index.chunks[2]

    best = index.search(chunk["text"], k=1)[0]

    # cosine similarity of a vector with itself. A raw dot product would be far above 1
    assert (best["lesson_name"], best["chunk_index"]) == (chunk["lesson_name"], chunk["chunk_index"])
    assert best["score"] == pytest.approx(1.0)


def test_a_saved_index_loads_back_the_same(index, tmp_path):
    index.save(str(tmp_path))

    loaded = store.VaultIndex()
    assert loaded.load(str(tmp_path)) is True
    assert loaded.chunks == index.chunks
    assert loaded.lesson_content == index.lesson_content
    assert np.array_equal(loaded.embeddings, index.embeddings)

    # nothing saved yet is an answer, not an error
    assert store.VaultIndex().load(str(tmp_path / "empty")) is False


def test_the_index_is_built_once_and_loaded_after_that(word_embedder, tmp_path):
    index_dir = str(tmp_path / "vault_index")

    first = store.load_or_build(index_dir, str(DEMO_COURSES))
    second = store.load_or_build(index_dir, str(DEMO_COURSES))

    assert len(word_embedder) == 1   # the second call embedded nothing: it read the saved index
    assert second.chunks == first.chunks
