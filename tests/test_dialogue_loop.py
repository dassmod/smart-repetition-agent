"""
The dialogue loop, with the model's answers written in advance.

Nothing here calls Claude. One stand-in object plays the question generator,
the grader and the chat client, and says what the test tells it to. So these
tests check the part this repo decides: where the graph goes after a given
score, that it pauses for the learner and resumes, and what a finished dialogue
hands back. Whether the model grades well is not something they can say.

Most tests go through start_dialogue and submit_answer, the two functions the
Telegram bot calls. The last two run the terminal demo's own graph, the one
behind `python agent/graph/adaptive_dialogue.py`, on the demo course.
"""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fsrs import Rating
from langgraph.types import Command

from agent.graph import adaptive_dialogue as loop
from agent.graph.telegram_dialogue import start_dialogue, submit_answer
from agent.src.scheduler.dialogue_rating import rate_dialogue
from agent.src.settings import REPO_ROOT

# lesson_id, lesson_name, content
LESSON = ("lesson-01-extraction-and-strength-1", "Lesson 01 - Extraction and Strength", "lesson text")
QUESTION = "A question about the lesson"
EXPLANATION = "An explanation of the concept."


class ScriptedModel:
    """Stands in for every model call the loop makes."""

    def __init__(self):
        self.scores = []                # what the grader will say, one per graded answer
        self.asks_to_be_taught = "NO"   # the one-word verdict on "does the learner want it explained?"
        self.lesson_texts = []          # the lesson content each question was generated from
        self.teaching_turns = []        # the chat history sent with each request for an explanation
        self.messages = self            # so that client.messages.create(...) lands here

    # the question generator
    def generate(self, lesson_name, content, system_prompt=None):
        self.lesson_texts.append(content)
        return {"question": QUESTION, "hint": "a hint", "key_concepts": []}

    # the grader
    def assess(self, question, answer, lesson_content, system_prompt=None):
        return {"score": self.scores.pop(0), "explanation": "scripted", "correct_answer": "scripted"}

    # the chat client: classify_answer and explain call it directly
    def create(self, model, max_tokens, system, messages):
        if system.startswith("Reply with exactly one word"):
            text = self.asks_to_be_taught
        else:
            self.teaching_turns.append(list(messages))
            text = EXPLANATION
        # a thinking block first, then the text, which is what the real model can return
        return SimpleNamespace(content=[
            SimpleNamespace(type="thinking"),
            SimpleNamespace(type="text", text=text),
        ])


@pytest.fixture
def model(monkeypatch):
    scripted = ScriptedModel()
    monkeypatch.setattr(loop, "QuestionGenerator", lambda: scripted)
    monkeypatch.setattr(loop, "AnswerAssessor", lambda: scripted)
    monkeypatch.setattr(loop.anthropic, "Anthropic", lambda api_key=None: scripted)
    return scripted


@pytest.fixture
def thread():
    # the graph keeps paused dialogues by thread id, so every test gets its own
    return uuid4().hex


def attempts(result):
    return [(entry["level"], entry["score"]) for entry in result["transcript"]]


def test_a_solid_answer_ends_the_dialogue(model, thread):
    model.scores = [3]

    first = start_dialogue(thread, *LESSON, 2)
    assert first == {"kind": "question", "level": 2, "question": QUESTION, "hint": "a hint"}

    done = submit_answer(thread, "a good answer")

    assert (done["kind"], done["outcome"]) == ("done", "solid")
    assert attempts(done) == [(2, 3)]


@pytest.mark.parametrize("bad_score", [5, 0, "3", 2.5])
def test_a_grader_score_that_is_not_an_integer_from_1_to_4_stops_the_run(model, thread, bad_score):
    # 5 and 0 are out of range. "3" and 2.5 are the wrong type. None of them has an FSRS rating
    model.scores = [bad_score]
    start_dialogue(thread, *LESSON, 2)

    with pytest.raises(ValueError, match="A score is an integer from 1 to 4") as error:
        submit_answer(thread, "an answer")

    assert repr(bad_score) in str(error.value)   # the message names the score it refused


def test_a_fuzzy_answer_gets_an_easier_question_on_the_same_lesson(model, thread):
    model.scores = [2, 3]
    start_dialogue(thread, *LESSON, 2)

    retry = submit_answer(thread, "a shaky answer")
    assert (retry["kind"], retry["level"]) == ("question", 1)

    done = submit_answer(thread, "a better answer")
    assert done["outcome"] == "solid"
    assert attempts(done) == [(2, 2), (1, 3)]
    # what gets scheduled and proven is the first attempt: Hard at level 2
    assert rate_dialogue(done["transcript"]) == {
        "rating": Rating.Hard, "score": 2, "level": 2, "attempts": 2,
    }


def test_a_fuzzy_answer_at_the_lowest_level_ends_as_bottomed_out(model, thread):
    model.scores = [2]
    start_dialogue(thread, *LESSON, 1)

    done = submit_answer(thread, "a shaky answer")

    assert done["outcome"] == "bottomed_out"
    assert len(model.lesson_texts) == 1   # one question was generated, and none below level 1


def test_i_dont_know_opens_teaching_until_the_learner_is_ready(model, thread):
    start_dialogue(thread, *LESSON, 3)

    taught = submit_answer(thread, "I don't know")
    assert taught == {"kind": "explanation", "text": EXPLANATION}

    # a follow-up question keeps the teaching going, even though it starts with "ok"
    assert submit_answer(thread, "ok, but why is that?")["kind"] == "explanation"
    # and the second explanation was asked for with the whole exchange so far
    assert [turn["role"] for turn in model.teaching_turns[1]] == ["user", "assistant", "user"]
    assert model.teaching_turns[1][-1]["content"] == "ok, but why is that?"

    done = submit_answer(thread, "ok got it, thanks")
    assert (done["kind"], done["outcome"]) == ("done", "bottomed_out")
    # never graded: recorded as Again, at the level the question was asked
    assert rate_dialogue(done["transcript"]) == {
        "rating": Rating.Again, "score": 1, "level": 3, "attempts": 1,
    }


def test_a_request_to_be_taught_in_other_words_is_left_to_the_model(model, thread):
    # no phrase on the fixed list matches this, typo included, so the model is asked
    model.asks_to_be_taught = "YES"
    start_dialogue(thread, *LESSON, 2)

    taught = submit_answer(thread, "hmm, could you walk me thruogh it")

    # taught, not graded: the grader has no score to give and would have raised
    assert taught == {"kind": "explanation", "text": EXPLANATION}


def test_two_paused_dialogues_do_not_touch_each_other(model, thread):
    first_learner, second_learner = f"{thread}-a", f"{thread}-b"
    start_dialogue(first_learner, *LESSON, 2)
    start_dialogue(second_learner, *LESSON, 1)

    # the second learner answers while the first is still thinking
    model.scores = [3]
    assert submit_answer(second_learner, "a good answer")["outcome"] == "solid"

    # the first one comes back later and is still at level 2, so a fuzzy answer goes down to 1
    model.scores = [2]
    retry = submit_answer(first_learner, "a shaky answer")
    assert (retry["kind"], retry["level"]) == ("question", 1)


@pytest.mark.parametrize("reply, ready", [
    ("ok got it, thanks", True),
    ("makes sense, let's continue", True),
    ("ok, but why is that?", False),
    ("can you explain it again", False),
    ("hmm", False),
])
def test_ready_to_continue_reads_the_learners_reply(reply, ready):
    assert loop.ready_to_continue(reply) is ready


# --- the terminal demo's own graph, from picking a lesson to the outcome ---

EMPTY_STATE = {
    "lesson_id": "", "lesson_name": "", "content": "", "level": 0,
    "question": {}, "answer": "", "assessment": {}, "transcript": [], "outcome": "",
    "explain_history": [], "wants_explanation": False,
}


@pytest.fixture
def fresh_clone(monkeypatch, tmp_path, word_embedder):
    """Point the terminal demo at the demo course, with no review history and no saved index."""
    monkeypatch.setattr(loop, "COURSES_JSON", str(REPO_ROOT / "data" / "demo_courses.json"))
    monkeypatch.setattr(loop, "REVIEW_STATE_JSON", str(tmp_path / "review_state.json"))
    monkeypatch.setattr(loop, "INDEX_DIR", str(tmp_path / "vault_index"))


def test_the_terminal_demo_asks_its_first_question_from_the_demo_lesson(model, thread, fresh_clone):
    config = {"configurable": {"thread_id": thread}}

    paused = loop.graph.invoke(dict(EMPTY_STATE), config=config)

    question = paused["__interrupt__"][0].value
    # a card with no history starts at level 1, the lowest
    assert (question["kind"], question["level"]) == ("question", 1)
    # and the question was generated from the lesson's real text, found through the index
    assert model.lesson_texts[0].startswith("# Extraction and Strength")

    model.scores = [3]
    done = loop.graph.invoke(Command(resume="a good answer"), config=config)
    assert (done["lesson_name"], done["outcome"]) == ("Lesson 01 - Extraction and Strength", "solid")


def test_in_a_fresh_clone_a_shaky_answer_has_no_easier_level_to_go_to(model, thread, fresh_clone):
    config = {"configurable": {"thread_id": thread}}
    loop.graph.invoke(dict(EMPTY_STATE), config=config)

    model.scores = [2]
    done = loop.graph.invoke(Command(resume="a shaky answer"), config=config)

    # this is why the README does not promise the easier retry in the demo
    assert done["outcome"] == "bottomed_out"
    assert attempts(done) == [(1, 2)]
