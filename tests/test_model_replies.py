"""
Reading what the model sends back.

No network: an object that returns a fixed reply stands in for the Anthropic
client. These tests pin only the happy path. What the code should record when
it cannot read the model's reply is an open question in WORKLOG.md, so they
take no side on it.
"""

from types import SimpleNamespace

import pytest

from agent.src.ai.answer_assessor import AnswerAssessor
from agent.src.ai.question_generator import QuestionGenerator


def client_replying(text: str):
    """An object shaped like the Anthropic client, with one canned reply."""
    reply = SimpleNamespace(content=[
        SimpleNamespace(type="thinking"),            # no .text on this one
        SimpleNamespace(type="text", text=text),
    ])
    return SimpleNamespace(messages=SimpleNamespace(create=lambda **request: reply))


@pytest.fixture(autouse=True)
def api_key(monkeypatch):
    # the constructors insist on a key. It is never sent anywhere in these tests
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")


def test_a_question_is_read_past_a_thinking_block_and_a_code_fence():
    generator = QuestionGenerator()
    generator.client = client_replying(
        '```json\n{"question": "Why are strength and extraction independent?", '
        '"hint": "Think of two tea bags.", "key_concepts": ["TDS"]}\n```'
    )

    question = generator.generate("Lesson 01 - Extraction and Strength", "lesson text")

    assert question["question"] == "Why are strength and extraction independent?"
    assert question["hint"] == "Think of two tea bags."


def test_a_score_is_read_from_plain_json():
    assessor = AnswerAssessor()
    assessor.client = client_replying(
        '{"score": 3, "explanation": "Mostly right.", "correct_answer": "The full answer."}'
    )

    assessment = assessor.assess("A question", "An answer", "lesson text")

    assert assessment["score"] == 3
