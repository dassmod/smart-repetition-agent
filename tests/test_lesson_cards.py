"""
Lesson cards: what counts as a prompt, and what makes a card the same card.

These pin the two decisions written down in lesson_cards.py. Only numbered
lines under "## Retrieval prompts" become cards. And a card's id comes from its
text, so moving a prompt keeps its history and rewording it starts a new one.
"""

import json
from pathlib import Path

import pytest

from agent.src.course_parser.lesson_cards import (
    PROMPT_HEADING, extract_cards, extract_prompt_texts, make_card_id,
)

LESSON = """\
# Proof of stake

1. A numbered line above the section. Not a prompt.

## Retrieval prompts

1. What does a validator put at risk?
2. Why is finality not instant?

### A sub-heading inside the section does not end it

3. What does slashing punish?

## Sources used

1. A numbered source. Not a prompt either.
"""


def test_only_numbered_lines_inside_the_section_become_prompts():
    assert extract_prompt_texts(LESSON) == [
        "What does a validator put at risk?",
        "Why is finality not instant?",
        "What does slashing punish?",
    ]


def test_a_lesson_without_the_section_gives_no_prompts():
    assert extract_prompt_texts("# Title\n\n1. A list item.\n") == []


def test_a_card_id_is_a_slug_of_the_file_plus_a_hash_of_the_prompt():
    path = Path("Lesson 03 - Proof of Stake, Explained.md")
    card_id = make_card_id(path, "What does a validator put at risk?")

    assert card_id.startswith("lesson-03-proof-of-stake-explained-")
    assert len(card_id.rsplit("-", 1)[1]) == 8
    # reworded: a new card
    assert make_card_id(path, "What does a validator stake?") != card_id


def test_reordering_the_prompts_keeps_every_card_id(tmp_path):
    lesson = tmp_path / "Lesson 03 - Proof of Stake.md"
    lesson.write_text(LESSON, encoding="utf-8")
    before = {card["prompt"]: card["id"] for card in extract_cards(lesson)}

    # the first prompt moves to the bottom of the list
    reordered = LESSON.replace("1. What does a validator put at risk?\n", "").replace(
        "3. What does slashing punish?\n",
        "3. What does slashing punish?\n4. What does a validator put at risk?\n",
    )
    lesson.write_text(reordered, encoding="utf-8")
    after = {card["prompt"]: card["id"] for card in extract_cards(lesson)}

    assert list(after) != list(before)   # the order did change
    assert after == before               # and no card lost its id


def test_extract_cards_turns_a_file_into_json_ready_dicts(tmp_path):
    lesson = tmp_path / "Lesson 03 - Proof of Stake.md"
    lesson.write_text(LESSON, encoding="utf-8")

    cards = extract_cards(lesson)

    assert [card["prompt"] for card in cards] == extract_prompt_texts(LESSON)
    assert len({card["id"] for card in cards}) == 3
    assert all(card["source_path"] == str(lesson) for card in cards)
    assert all(card["heading"] == PROMPT_HEADING for card in cards)
    json.dumps(cards)   # these dicts are headed for review_state.json


def test_a_missing_lesson_raises_and_does_not_return_an_empty_list(tmp_path):
    with pytest.raises(FileNotFoundError):
        extract_cards(tmp_path / "gone.md")
