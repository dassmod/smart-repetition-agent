"""
Break the code on purpose and see which test notices.

    python tests/mutations.py

A passing test proves little unless it can fail. Each entry in BREAKS is one
small wrong change to the code. The script applies them one at a time to a
scratch copy of the repository, runs the test suite on that copy, and prints
the first test that failed. A break that leaves every test green is a hole in
the suite, and the script exits with an error.

KNOWN_GAPS holds breaks in the parts no test covers: the Telegram bot's own
handlers, the real embedding model, the real model calls, and live submission
to the chain. Those pass, as expected. The script lists them so that you can
run the limits of the suite and see them, and not only read about them.

The script touches nothing in the working tree. It takes a few minutes.
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

# Left out of the scratch copy: environments, caches, and files that are yours
# (.env holds keys, and the suite needs none of these).
SKIP_ANYWHERE = {".venv", "venv", "__pycache__", ".pytest_cache", "node_modules"}
SKIP_PATHS = {
    ".env", "data/courses.json", "data/review_state.json", "data/vault_index",
    "contracts/lib", "contracts/out", "contracts/cache", "contracts/broadcast",
}

LOOP = "agent/graph/adaptive_dialogue.py"
RATING = "agent/src/scheduler/dialogue_rating.py"
PROMPTS = "agent/src/ai/prompt_builder.py"
GENERATOR = "agent/src/ai/question_generator.py"
ASSESSOR = "agent/src/ai/answer_assessor.py"
REVIEW = "agent/src/scheduler/review.py"
CLI = "agent/src/scheduler/cli.py"
CARDS = "agent/src/course_parser/lesson_cards.py"
PARSER = "agent/src/course_parser/parser.py"
STORE = "agent/src/retrieval/store.py"
EMBEDDER = "agent/src/retrieval/embedder.py"
SETTINGS = "agent/src/settings.py"
BUILDER = "demo/build_demo_data.py"
CHAIN = "blockchain/chain.py"
BOT = "bot/telegram_bot.py"

# Each entry: what the break does, the file, the text to find (exactly once),
# and what to put in its place.
BREAKS = [
    # --- the dialogue loop ---
    ("never go down a level after a fuzzy answer", LOOP,
     '    if state["level"] > 1:\n        return "downgrade"',
     '    if False:\n        return "downgrade"'),
    ("count a score of 2 as solid", LOOP,
     "SOLID_SCORE_THRESHOLD = 3 ", "SOLID_SCORE_THRESHOLD = 2 "),
    ("record an asked-for explanation as Hard, not Again", LOOP,
     '        "score": 1,\n        "explanation": "learner asked for an explanation',
     '        "score": 2,\n        "explanation": "learner asked for an explanation'),
    ("accept any score the grader returns", LOOP,
     "    if type(score) is not int or not 1 <= score <= 4:",
     "    if False:"),
    ("accept a score of the wrong type when it compares as 1 to 4", LOOP,
     "    if type(score) is not int or not 1 <= score <= 4:",
     "    if not 1 <= score <= 4:"),
    ("read a follow-up question as 'ready to continue'", LOOP,
     "    if any(w in normalized for w in STILL_ASKING_WORDS):\n        return False",
     "    if False:\n        return False"),
    ("take the first content block as the text, in explain", LOOP,
     '    explanation_text = next(block.text for block in response.content if block.type == "text")',
     "    explanation_text = response.content[0].text"),
    ("ignore the model when it says the learner wants to be taught", LOOP,
     '    return {"wants_explanation": "yes" in text.strip().lower()}',
     '    return {"wants_explanation": False}'),
    ("drop the teaching history on every turn", LOOP,
     '    history = state.get("explain_history") or [{"role": "user", "content": state["answer"]}]',
     '    history = [{"role": "user", "content": state["answer"]}]'),
    ("record the wrong level in the transcript", LOOP,
     '        "level": state["level"],\n        "question": state["question"]["question"],\n'
     '        "answer": state["answer"],\n        "score": assessment.get("score"),',
     '        "level": 4,\n        "question": state["question"]["question"],\n'
     '        "answer": state["answer"],\n        "score": assessment.get("score"),'),
    ("terminal demo: end after loading the lesson, never ask", LOOP,
     'builder.add_edge("load_content", "ask")', 'builder.add_edge("load_content", END)'),

    # --- what gets recorded ---
    ("rate a dialogue on its last attempt, not its first", RATING,
     "first_attempt = transcript[0]", "first_attempt = transcript[-1]"),
    ("map a score of 3 to Easy", RATING,
     "    3: Rating.Good,", "    3: Rating.Easy,"),
    ("move the level 2 threshold from 5 days to 7", PROMPTS,
     "if stability is None or stability < 5:", "if stability is None or stability < 7:"),
    ("ask level 1 questions at every level", PROMPTS,
     "    question_types = QUESTION_TYPES[level]", "    question_types = QUESTION_TYPES[1]"),
    ("take the first content block as the text, in the question generator", GENERATOR,
     '                return next(block.text for block in response.content if block.type == "text")',
     "                return response.content[0].text"),
    ("take the first content block as the text, in the grader", ASSESSOR,
     '                return next(block.text for block in response.content if block.type == "text")',
     "                return response.content[0].text"),

    # --- the scheduler ---
    ("hand out a second card for a lesson that already has one", REVIEW,
     "                        if card_id in self.items:\n                            continue\n", ""),
    ("treat every card as due", REVIEW,
     "        return self.card.due <= now", "        return True"),
    ("make one card per lesson instead of two", REVIEW,
     "cards_per_lesson: int = 2", "cards_per_lesson: int = 1"),
    ("save the chapter where the course name belongs", REVIEW,
     '            "course": item.course,', '            "course": item.chapter,'),
    ("legacy CLI: read lessons from the courses variable", CLI,
     'LESSONS_PATH_VAR = "VAULT_LESSONS_PATH"', 'LESSONS_PATH_VAR = "VAULT_COURSES_PATH"'),
    ("legacy CLI: turn a missing lessons folder into an empty lesson", CLI,
     "    lessons_dir = require_dir(LESSONS_PATH_VAR)\n",
     '    try:\n        lessons_dir = require_dir(LESSONS_PATH_VAR)\n'
     '    except (ValueError, FileNotFoundError):\n        return ""\n'),

    # --- lesson cards ---
    ("take a card id from the file alone, not from the prompt", CARDS,
     'hashlib.sha256(prompt_text.encode("utf-8"))', 'hashlib.sha256(str(source_path).encode("utf-8"))'),
    ("make a card id depend on the prompt's position", CARDS,
     '    for prompt in prompts:\n        cards.append({\n            "id": make_card_id(path, prompt),',
     '    for position, prompt in enumerate(prompts):\n        cards.append({\n'
     '            "id": make_card_id(path, f"{position} {prompt}"),'),
    ("keep collecting prompts past the next H2", CARDS,
     '        if line.startswith("## "):\n            break',
     '        if line.startswith("## "):\n            pass'),

    # --- retrieval ---
    ("rank search results worst first", STORE,
     "top_indices = np.argsort(-similarities)[:k]", "top_indices = np.argsort(similarities)[:k]"),
    ("score by raw dot product, without dividing by the norms", STORE,
     "        similarities = (self.embeddings @ query_vec) / norms",
     "        similarities = self.embeddings @ query_vec"),
    ("leave the frontmatter in the lesson text", STORE,
     "            return parts[2].strip()\n    return raw_text",
     "            return raw_text\n    return raw_text"),
    ("never close a chunk", STORE,
     "        if current and current_words + paragraph_words > target_words:", "        if False:"),
    ("cut a paragraph that is longer than the target", STORE,
     "        paragraph_words = len(paragraph.split())",
     '        paragraph = " ".join(paragraph.split()[:target_words])\n'
     "        paragraph_words = len(paragraph.split())"),
    ("build the index and never save it", STORE,
     "        index.build(courses_json_path)\n        index.save(index_dir)",
     "        index.build(courses_json_path)"),
    ("open lessons without anchoring relative paths", STORE,
     "raw = resolve_lesson_path(lesson['file_path']).read_text(encoding='utf-8')",
     "raw = Path(lesson['file_path']).read_text(encoding='utf-8')"),
    ("break an import on the bot's path", STORE,
     "from agent.src.settings import resolve_lesson_path",
     "from agent.src.setting import resolve_lesson_path"),

    # --- settings and the vault parser ---
    ("stop anchoring relative lesson paths to the repo", SETTINGS,
     "    return REPO_ROOT / path", "    return path"),
    ("accept a vault folder that does not exist", SETTINGS,
     "    if not path.is_dir():", "    if False:"),
    ("accept a file where a folder is needed", SETTINGS,
     "    if not path.is_dir():", "    if not path.exists():"),
    ("leave ~ in a vault path unexpanded", SETTINGS,
     "Path(value).expanduser().resolve()", "Path(value).resolve()"),
    ("keep a relative vault path relative", SETTINGS,
     "Path(value).expanduser().resolve()", "Path(value).expanduser()"),
    ("stop reading .env", SETTINGS,
     'load_dotenv(REPO_ROOT / ".env")', "None"),
    ("let .env override a value set in the shell", SETTINGS,
     'load_dotenv(REPO_ROOT / ".env")', 'load_dotenv(REPO_ROOT / ".env", override=True)'),
    ("parser: break its import of settings", PARSER,
     "from agent.src.settings import require_dir", "from agent.src.setting import require_dir"),
    ("parser: find no courses in the folder", PARSER,
     "    for item in courses_path.iterdir():", "    for item in []:"),

    # --- the demo data ---
    ("write absolute lesson paths into the demo data", BUILDER,
     '"file_path": lesson_path.relative_to(ROOT).as_posix(),', '"file_path": str(lesson_path),'),
    ("write an absolute course path into the demo data", BUILDER,
     '"path": course_dir.relative_to(ROOT).as_posix(),', '"path": str(course_dir),'),
    ("edit a demo lesson and not rebuild the data file",
     "demo/Coffee Science/Lesson 01 - Extraction and Strength.md",
     "# Extraction and Strength\n", "# Extraction and Strength\n\nOne more sentence.\n"),
    ("edit the demo data file by hand", "data/demo_courses.json",
     '"word_count": 389,', '"word_count": 390,'),
    ("put a home-folder path back into a tracked file", CLI,
     'LESSONS_PATH_VAR = "VAULT_LESSONS_PATH"',
     # written in two pieces so that this file does not hold such a path itself
     'LESSONS_PATH_VAR = "VAULT_LESSONS_PATH"  # was /' + 'Users/someone/vault/Lessons'),

    # --- the signer ---
    ("drop chainId from the signed domain", CHAIN,
     '                    {"name": "chainId", "type": "uint256"},\n', ""),
    ("swap score and level in the signed struct", CHAIN,
     '                    {"name": "score", "type": "uint8"},\n                    {"name": "level", "type": "uint8"},',
     '                    {"name": "level", "type": "uint8"},\n                    {"name": "score", "type": "uint8"},'),
    ("sign for Sepolia whatever chain the bridge is on", CHAIN,
     '                "chainId": self.w3.eth.chain_id,', '                "chainId": 11155111,'),
    ("sign for one fixed contract address", CHAIN,
     '                "verifyingContract": self.contract.address,',
     '                "verifyingContract": "0x048cC739CF53eCE45d325E142D20e476CD2e4A03",'),
    ("give every learner the same on-chain address", CHAIN,
     'f"proof-of-knowledge:learner:{user_id}"', '"proof-of-knowledge:learner"'),
    ("derive learner addresses from a different prefix", CHAIN,
     'f"proof-of-knowledge:learner:{user_id}"', 'f"pok:learner:{user_id}"'),
    ("stop a session's proofs at the first failed one", CHAIN,
     "                print(f\"  Failed to submit proof for {result['lesson_id']}: {e}\")",
     "                print(f\"  Failed to submit proof for {result['lesson_id']}: {e}\")\n                break"),
    ("return a hash for a proof that failed", CHAIN,
     "                print(f\"  Failed to submit proof for {result['lesson_id']}: {e}\")",
     "                tx_hashes.append(\"\")"),
    ("use one session id for every proof in a session", CHAIN,
     "            proof_session_id = f\"{session_root}:{index}:{result['lesson_id']}\"",
     '            proof_session_id = f"{session_root}"'),
]

# Breaks in code that no test reaches. Expected to pass.
KNOWN_GAPS = [
    ("bot: rate every finished dialogue Easy", BOT,
     '    session.submit_rating(rated["rating"])', "    session.submit_rating(Rating.Easy)",
     "the Telegram bot's handlers have no tests"),
    ("load a different embedding model", EMBEDDER,
     'MODEL_NAME = "minishlab/potion-base-8M"', 'MODEL_NAME = "minishlab/potion-base-2M"',
     "the real embedding model is never loaded in a test"),
    ("ask a different Claude model for questions", GENERATOR,
     'model: str = "claude-sonnet-5"', 'model: str = "claude-haiku-4-5"',
     "no test makes a real model call"),
    ("treat a reverted transaction as a recorded proof", CHAIN,
     '        if receipt["status"] != 1:', "        if False:",
     "no test submits to a chain"),
]


def skip_in_copy(folder: str, names: list[str]) -> set[str]:
    relative = Path(folder).relative_to(REPO_ROOT)
    return {
        name for name in names
        if name in SKIP_ANYWHERE or (relative / name).as_posix() in SKIP_PATHS
    }


def run_tests(repo: Path) -> tuple[bool, str]:
    """Run the suite in `repo`. Returns (all passed, the first failing test)."""
    tests = sorted(
        (path for path in (repo / "tests").glob("test_*.py")),
        # the file that starts fresh interpreters goes last, so most breaks show up in a second or two
        key=lambda path: (path.name == "test_clean_clone.py", path.name),
    )
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *map(str, tests)],
        cwd=repo, capture_output=True, text=True,
    )
    for line in run.stdout.splitlines():
        if line.startswith(("FAILED", "ERROR")) and "::" in line:
            return False, line.split("::", 1)[1].split(" ")[0]
    if run.returncode != 0:
        return False, "the suite could not start"   # for example an import error at collection
    return True, ""


def apply(repo: Path, file: str, old: str, new: str):
    """Make one change. Returns the file's original text, or None if `old` is not there exactly once."""
    path = repo / file
    original = path.read_text(encoding="utf-8")
    if original.count(old) != 1:
        return None
    path.write_text(original.replace(old, new), encoding="utf-8")
    return original


def main() -> int:
    with tempfile.TemporaryDirectory() as scratch:
        repo = Path(scratch) / "repo"
        shutil.copytree(REPO_ROOT, repo, ignore=skip_in_copy)

        passed, first_failure = run_tests(repo)
        if not passed:
            print(f"The suite fails before any change is made ({first_failure}). Fix that first.")
            return 1

        holes, stale = [], []

        print(f"{len(BREAKS)} breaks in code the tests cover\n")
        for what, file, old, new in BREAKS:
            original = apply(repo, file, old, new)
            if original is None:
                stale.append(what)
                print(f"  not applied  {what}\n               the text to change is no longer in {file}")
                continue
            passed, noticed_by = run_tests(repo)
            (repo / file).write_text(original, encoding="utf-8")
            if passed:
                holes.append(what)
                print(f"  MISSED       {what}")
            else:
                print(f"  caught       {what}\n               {noticed_by}")

        print(f"\n{len(KNOWN_GAPS)} breaks in code no test covers\n")
        for what, file, old, new, why in KNOWN_GAPS:
            original = apply(repo, file, old, new)
            if original is None:
                stale.append(what)
                print(f"  not applied  {what}\n               the text to change is no longer in {file}")
                continue
            passed, noticed_by = run_tests(repo)
            (repo / file).write_text(original, encoding="utf-8")
            if passed:
                print(f"  passes       {what}\n               {why}")
            else:
                print(f"  now caught   {what}\n               {noticed_by}")

    caught = len(BREAKS) - len(holes) - len([what for what in stale if what in {b[0] for b in BREAKS}])
    print(f"\n{caught} of {len(BREAKS)} breaks caught.")
    if holes:
        print("Not caught: " + "; ".join(holes))
    if stale:
        print("Not applied, the code has moved on: " + "; ".join(stale))
    return 1 if holes or stale else 0


if __name__ == "__main__":
    sys.exit(main())
