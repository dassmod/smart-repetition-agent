"""
CLI interface for the Smart Repetition Agent.

Usage:
    python -m agent.src.scheduler.cli status
    python -m agent.src.scheduler.cli review
    python -m agent.src.scheduler.cli stats
"""

import sys

from agent.src.settings import require_dir
from agent.src.scheduler.review import (
    SchedulerManager, ReviewSession, Rating,
    save_review_state, load_review_state
)
from agent.src.course_parser.models import load_courses_from_json
from agent.src.ai.question_generator import QuestionGenerator
from agent.src.ai.answer_assessor import AnswerAssessor
from agent.src.ai.prompt_builder import (
    build_question_prompt, build_assessment_prompt, get_consolidation_level
)


# --- Paths ---
COURSES_PATH = "data/courses.json"
REVIEW_STATE_PATH = "data/review_state.json"
# The flat folder of lesson files in your vault. The folder itself comes from
# this environment variable (see .env.example), so no path lives in the code.
LESSONS_PATH_VAR = "VAULT_LESSONS_PATH"


def setup() -> SchedulerManager:
    """Load courses, restore saved state, return ready manager."""
    courses = load_courses_from_json(COURSES_PATH)
    manager = SchedulerManager()
    load_review_state(manager, REVIEW_STATE_PATH)
    manager.create_items_from_courses(courses)
    return manager


def load_lesson_content(lesson_name: str) -> str:
    """Find and read lesson content from the Obsidian vault."""
    # Still no quiet fallback: an unset variable or a missing folder raises here.
    lessons_dir = require_dir(LESSONS_PATH_VAR)
    for file in lessons_dir.iterdir():
        if file.suffix == ".md" and lesson_name.lower() in file.stem.lower():
            return file.read_text(encoding="utf-8")
    return ""


def cmd_status() -> None:
    """Show how many items are total, due, and new."""
    manager = setup()
    print(f"Total items: {len(manager.items)}")
    print(f"Due today:   {len(manager.get_due_items())}")
    print(f"New:         {len(manager.get_new_items())}")


def cmd_review() -> None:
    """Run an interactive review session with AI-generated questions."""
    manager = setup()
    session = ReviewSession(manager)

    if session.is_complete:
        print("Nothing due! Come back later.")
        return

    generator = QuestionGenerator()
    assessor = AnswerAssessor()

    score_to_rating = {
        1: Rating.Again,
        2: Rating.Hard,
        3: Rating.Good,
        4: Rating.Easy,
    }

    try:
        while not session.is_complete:
            item = session.current_item()

            # --- Card info ---
            print(f"\n--- Card {session.stats.total_reviewed + 1} of {len(session.queue)} ---")
            print(f"  Lesson:    {item.lesson_name}")
            print(f"  Chapter:   {item.chapter}")
            print(f"  Course:    {item.course}")
            print(f"  Remaining: {session.remaining}")

            # --- Load lesson content ---
            content = load_lesson_content(item.lesson_name)
            if content == "":
                print("  ⚠ Empty lesson content - skipping.")
                session.submit_rating(Rating.Again)
                continue

            # --- Generate question (with dynamic prompt) ---
            question_prompt = build_question_prompt(item)
            level = get_consolidation_level(item)
            question_data = generator.generate(item.lesson_name, content, system_prompt=question_prompt)
            print(f"  Level:    {level}/4")
            print(f"\n  Question: {question_data['question']}")
            print(f"  Hint:     {question_data['hint']}")

            # --- Check if question generation failed ---
            if question_data['question'] == "Failed to generate question":
                print("  ⚠ Skipping due to API failure.")
                session.submit_rating(Rating.Again)
                continue

            # --- Get answer ---
            answer = input("\n  Your answer (or 'skip'): ")
            if answer.lower() == "skip":
                session.submit_rating(Rating.Again)
                continue

            # --- Assess answer (with dynamic prompt) ---
            assessment_prompt = build_assessment_prompt(level)
            assessment = assessor.assess(
                question_data["question"], answer, content, system_prompt=assessment_prompt
            )

            # --- Validate score ---
            score = assessment.get('score', 2)
            if not isinstance(score, int) or score < 1 or score > 4:
                print(f"  ⚠ Invalid score ({score}), defaulting to 2.")
                score = 2

            print(f"\n  Score:          {score}/4")
            print(f"  Explanation:    {assessment.get('explanation', 'No explanation available')}")
            print(f"  Correct answer: {assessment.get('correct_answer', 'Not available')}")

            # --- Update FSRS ---
            rating = score_to_rating[score]
            session.submit_rating(rating)

    except KeyboardInterrupt:
        print("\n\n  Session interrupted.")

    finally:
        # --- Always save and summarize ---
        save_review_state(manager, REVIEW_STATE_PATH)

        if session.stats.total_reviewed > 0:
            summary = session.summary()
            print(f"\n--- Session Summary ---")
            print(f"  Reviewed: {summary['total_reviewed']}")
            print(f"  Duration: {summary['duration_seconds']}s")
            print(f"  Ratings:  {summary['ratings']}")
        else:
            print("\n  No cards reviewed.")

def cmd_stats() -> None:
    """Show overall review statistics."""
    manager = setup()
    reviewed = [item for item in manager.items.values() if not item.is_new()]
    new = [item for item in manager.items.values() if item.is_new()]
    print(f"Reviewed: {len(reviewed)}")
    print(f"New:      {len(new)}")


def main() -> None:
    """Parse command and run the right function."""
    if len(sys.argv) < 2:
        print("Usage: python -m agent.src.scheduler.cli [status|review|stats]")
        return

    command = sys.argv[1]

    if command == "status":
        cmd_status()
    elif command == "review":
        cmd_review()
    elif command == "stats":
        cmd_stats()
    else:
        print(f"Unknown command: {command}")
        print("Available: status, review, stats")


if __name__ == "__main__":
    main()