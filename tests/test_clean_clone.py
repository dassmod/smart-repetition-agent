"""
What a fresh clone depends on: the demo data, settings that come from the
environment, and no home-folder path in any tracked file.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from agent.src.settings import REPO_ROOT, require_dir, resolve_lesson_path
from demo.build_demo_data import DEMO_DIR, build_demo_course

DEMO_COURSES = REPO_ROOT / "data" / "demo_courses.json"
VAR = "VAULT_LESSONS_PATH"


# --- the demo data ---

def test_the_committed_demo_data_is_what_the_builder_produces():
    committed = json.loads(DEMO_COURSES.read_text(encoding="utf-8"))

    # fails when a demo lesson changes and the data file is not rebuilt
    assert committed == [build_demo_course(DEMO_DIR / "Coffee Science")]


def test_demo_lessons_are_stored_by_relative_path_and_can_be_opened(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)   # the paths are anchored to the repo, not to where you stand
    courses = json.loads(DEMO_COURSES.read_text(encoding="utf-8"))
    lessons = [lesson for chapter in courses[0]["chapters"] for lesson in chapter["lessons"]]

    assert len(lessons) == 2
    for lesson in lessons:
        assert not Path(lesson["file_path"]).is_absolute()
        assert resolve_lesson_path(lesson["file_path"]).is_file()


def test_an_absolute_lesson_path_is_left_as_it_is(tmp_path):
    own_vault_lesson = tmp_path / "Lesson 01.md"
    assert resolve_lesson_path(str(own_vault_lesson)) == own_vault_lesson


# --- vault folders come from the environment ---

def test_a_vault_folder_has_to_be_named_in_the_environment(monkeypatch, tmp_path):
    monkeypatch.delenv(VAR, raising=False)
    with pytest.raises(ValueError, match=VAR):
        require_dir(VAR)

    monkeypatch.setenv(VAR, str(tmp_path / "missing"))
    with pytest.raises(FileNotFoundError, match=VAR):
        require_dir(VAR)

    a_file = tmp_path / "notes.md"
    a_file.write_text("not a folder", encoding="utf-8")
    monkeypatch.setenv(VAR, str(a_file))
    with pytest.raises(FileNotFoundError, match=VAR):
        require_dir(VAR)

    monkeypatch.setenv(VAR, str(tmp_path))
    assert require_dir(VAR) == tmp_path


def test_a_vault_folder_comes_back_absolute(monkeypatch, tmp_path):
    (tmp_path / "vault").mkdir()

    # relative to where the command runs. Stored lesson paths must not keep that dependence
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(VAR, "vault")
    assert require_dir(VAR) == tmp_path / "vault"

    # a ~ written in .env reaches the code as it is, the shell never expanded it
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv(VAR, "~/vault")
    assert require_dir(VAR) == tmp_path / "vault"


def test_a_key_written_in_dotenv_reaches_the_code_and_the_shell_wins(tmp_path):
    # settings.py reads the .env of the repository it sits in. A copy of it in a
    # scratch tree therefore reads the scratch .env and leaves the real one alone.
    scratch_settings = tmp_path / "agent" / "src" / "settings.py"
    scratch_settings.parent.mkdir(parents=True)
    shutil.copy(REPO_ROOT / "agent" / "src" / "settings.py", scratch_settings)
    (tmp_path / ".env").write_text("ANTHROPIC_API_KEY=from-the-file\n", encoding="utf-8")

    def key_the_code_sees(environment):
        run = subprocess.run(
            [sys.executable, "-c",
             "import os, agent.src.settings; print(os.environ.get('ANTHROPIC_API_KEY'))"],
            cwd=tmp_path, env=environment, capture_output=True, text=True, check=True,
        )
        return run.stdout.strip()

    without_the_key = {name: value for name, value in os.environ.items() if name != "ANTHROPIC_API_KEY"}

    assert key_the_code_sees(without_the_key) == "from-the-file"
    assert key_the_code_sees({**without_the_key, "ANTHROPIC_API_KEY": "from-the-shell"}) == "from-the-shell"


@pytest.mark.parametrize("module", [
    "agent.graph.adaptive_dialogue",
    "agent.graph.ask_question",
    "agent.graph.vault_search",
    "agent.src.scheduler.cli",
    "bot.telegram_bot",
])
def test_an_entry_point_imports_cleanly_and_loads_settings(module):
    # a fresh interpreter per module, the way the README's commands start. Fails on a
    # broken import, and when the module would start without .env being read
    check = (
        "import importlib, sys; "
        f"importlib.import_module({module!r}); "
        "sys.exit(0 if 'agent.src.settings' in sys.modules else 3)"
    )
    run = subprocess.run([sys.executable, "-c", check], cwd=REPO_ROOT, capture_output=True, text=True)

    assert run.returncode == 0, run.stderr[-600:]


# --- the vault parser, run as the script it is ---

def run_parser(repo: Path, courses_path: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "agent/src/course_parser/parser.py"],
        cwd=repo, env={**os.environ, "VAULT_COURSES_PATH": courses_path},
        capture_output=True, text=True,
    )


def test_the_parser_stops_by_name_when_no_courses_folder_is_set():
    # an empty value in the shell beats whatever .env says, so this run never
    # reaches a real vault and never writes data/courses.json
    run = run_parser(REPO_ROOT, "")

    assert run.returncode == 1
    assert "VAULT_COURSES_PATH is not set" in run.stderr


def test_the_parser_reads_a_courses_folder_into_courses_json(tmp_path):
    # the parser always writes into the repository it sits in, so it runs here
    # from a scratch copy, with the demo folder standing in for a vault
    for part in ("agent/src/course_parser", "demo/Coffee Science"):
        shutil.copytree(REPO_ROOT / part, tmp_path / part)
    shutil.copy(REPO_ROOT / "agent" / "src" / "settings.py", tmp_path / "agent" / "src" / "settings.py")

    run = run_parser(tmp_path, str(tmp_path / "demo"))
    assert run.returncode == 0, run.stderr[-600:]

    courses = json.loads((tmp_path / "data" / "courses.json").read_text(encoding="utf-8"))
    lessons = courses[0]["chapters"][0]["lessons"]
    demo_lessons = json.loads(DEMO_COURSES.read_text(encoding="utf-8"))[0]["chapters"][0]["lessons"]

    assert courses[0]["title"] == "Coffee Brewing Science"
    # the same lessons and word counts the demo data lists
    assert [(l["name"], l["word_count"]) for l in lessons] == [(l["name"], l["word_count"]) for l in demo_lessons]
    # a vault of your own is stored by absolute path, and the files are there
    assert all(Path(l["file_path"]).is_absolute() and Path(l["file_path"]).is_file() for l in lessons)


# --- nothing from anyone's home folder in the repo ---

def test_no_tracked_file_holds_a_home_folder_path():
    if shutil.which("git") is None or not (REPO_ROOT / ".git").exists():
        pytest.skip("needs a git checkout to know which files are tracked")

    listing = subprocess.run(
        ["git", "ls-files", "-z"], cwd=REPO_ROOT, capture_output=True, check=True
    )
    home_folder = re.compile(r"/(Users|home)/[A-Za-z0-9._-]+/")

    offenders = []
    for name in filter(None, listing.stdout.decode("utf-8").split("\0")):
        path = REPO_ROOT / name
        if not path.is_file():
            continue   # a submodule shows up as a folder
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        if home_folder.search(text):
            offenders.append(name)

    assert offenders == []
