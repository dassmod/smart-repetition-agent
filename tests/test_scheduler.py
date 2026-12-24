"""
The scheduler: which cards exist, when they are due, and what gets recorded.

Runs on the bundled demo course, so the ids below are the real ones a clean
clone works with.
"""

import json

import pytest
from fsrs import Rating

from agent.src.ai.prompt_builder import (
    QUESTION_TYPES, build_question_prompt_for_level, get_consolidation_level,
)
from agent.src.scheduler import cli
from agent.src.scheduler.dialogue_rating import rate_dialogue
from agent.src.scheduler.review import (
    ReviewItem, SchedulerManager, load_review_state, make_lesson_id, save_review_state,
)
from agent.src.settings import REPO_ROOT

FIRST_CARD = "lesson-01-extraction-and-strength-1"


@pytest.fixture
def demo_courses():
    return json.loads((REPO_ROOT / "data" / "demo_courses.json").read_text(encoding="utf-8"))


@pytest.fixture
def manager(demo_courses):
    ready = SchedulerManager()   # the default: two cards per lesson
    ready.create_items_from_courses(demo_courses)
    return ready


def test_a_lesson_name_becomes_a_slug():
    assert make_lesson_id("Lesson 01 - Decentralized Training") == "lesson-01-decentralized-training"


def test_every_lesson_gets_its_cards_once(manager, demo_courses):
    assert sorted(manager.items) == [
        "lesson-01-extraction-and-strength-1",
        "lesson-01-extraction-and-strength-2",
        "lesson-02-why-grind-size-changes-everything-1",
        "lesson-02-why-grind-size-changes-everything-2",
    ]
    # every start-up runs this again: it must add nothing and reset nothing
    assert manager.create_items_from_courses(demo_courses) == 0


def test_a_new_card_is_due_now_and_a_reviewed_card_waits(manager):
    assert len(manager.get_due_items()) == 4
    assert manager.items[FIRST_CARD].is_new()

    manager.review_item(FIRST_CARD, Rating.Good)

    assert not manager.items[FIRST_CARD].is_new()
    assert FIRST_CARD not in [item.lesson_id for item in manager.get_due_items()]


def everything_about(manager):
    return {
        card_id: (item.lesson_id, item.lesson_name, item.chapter, item.course, item.card.to_dict())
        for card_id, item in manager.items.items()
    }


def test_review_state_survives_a_save_and_a_load(manager, demo_courses, tmp_path):
    manager.review_item(FIRST_CARD, Rating.Good)
    state_file = tmp_path / "review_state.json"
    save_review_state(manager, state_file)

    restored = SchedulerManager()
    assert load_review_state(restored, state_file) == 4

    # every field of every card, the reviewed one included
    assert everything_about(restored) == everything_about(manager)
    # a restored card is not handed out again as if it were new
    assert restored.create_items_from_courses(demo_courses) == 0


def test_no_state_file_means_an_empty_start(tmp_path):
    assert load_review_state(SchedulerManager(), tmp_path / "none.json") == 0


def test_question_level_follows_stability():
    # the table in the README: under 5 days, 5 to 19, 20 to 59, 60 and up
    item = ReviewItem("id", "Lesson", "Chapter", "Course")
    assert get_consolidation_level(item) == 1   # never reviewed, stability is None

    for stability, level in [(4.9, 1), (5, 2), (19.9, 2), (20, 3), (59.9, 3), (60, 4)]:
        item.card.stability = stability
        assert get_consolidation_level(item) == level


@pytest.mark.parametrize("level", [1, 2, 3, 4])
def test_the_question_prompt_asks_in_a_style_of_its_own_level(level):
    prompt = build_question_prompt_for_level(level)

    assert f"Consolidation Level: {level}/4" in prompt
    # the style is drawn at random, but only from this level's list
    assert any(style in prompt for style in QUESTION_TYPES[level])
    other_styles = [s for other, styles in QUESTION_TYPES.items() if other != level for s in styles]
    assert not any(style in prompt for style in other_styles)


@pytest.mark.parametrize("score, rating", [
    (1, Rating.Again), (2, Rating.Hard), (3, Rating.Good), (4, Rating.Easy),
])
def test_a_score_maps_to_its_fsrs_rating(score, rating):
    assert rate_dialogue([{"level": 1, "score": score}])["rating"] == rating


def test_a_dialogue_is_rated_on_its_first_attempt():
    # fuzzy at level 3, then a strong answer on the easier retry
    transcript = [{"level": 3, "score": 2}, {"level": 2, "score": 4}]

    # the record keeps what the learner knew at the level FSRS believed in
    assert rate_dialogue(transcript) == {
        "rating": Rating.Hard, "score": 2, "level": 3, "attempts": 2,
    }


def test_the_legacy_cli_reads_lessons_from_the_folder_named_in_the_environment(monkeypatch):
    monkeypatch.delenv("VAULT_COURSES_PATH", raising=False)   # the other variable must play no part
    monkeypatch.setenv("VAULT_LESSONS_PATH", str(REPO_ROOT / "demo" / "Coffee Science"))

    assert "# Extraction and Strength" in cli.load_lesson_content("Lesson 01 - Extraction and Strength")

    # no folder named: it stops, and does not come back with an empty lesson
    monkeypatch.delenv("VAULT_LESSONS_PATH")
    with pytest.raises(ValueError, match="VAULT_LESSONS_PATH"):
        cli.load_lesson_content("Lesson 01 - Extraction and Strength")
