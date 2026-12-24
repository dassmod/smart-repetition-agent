"""
Settings: the few places where this code looks for things on your machine.

No path to anyone's vault lives in the code. A path comes from the environment,
or from a .env file at the repository root, so the same code runs on any machine
and a private path cannot end up in a commit.

Importing this module loads .env once. That is also how ANTHROPIC_API_KEY
reaches the terminal demo without an export in the shell.
"""

import os
from pathlib import Path

from dotenv import load_dotenv


# agent/src/settings.py: parents[0] is src, parents[1] is agent, parents[2] is the repo.
REPO_ROOT = Path(__file__).resolve().parents[2]

# Copies KEY=value lines from .env into os.environ. A variable that is already
# set in the shell wins over the file, which is python-dotenv's default.
load_dotenv(REPO_ROOT / ".env")


def require_dir(var_name: str) -> Path:
    """
    Return the folder an environment variable points at, or fail with its name.

    No fallback on purpose: a missing vault should stop the program here, loudly,
    and not turn into an empty lesson three calls later.

    Args:
        var_name: Name of the environment variable, e.g. "VAULT_LESSONS_PATH".

    Returns:
        The folder as an absolute Path.

    Raises:
        ValueError: The variable is not set.
        FileNotFoundError: It is set, and the folder is not there.
    """
    value = os.environ.get(var_name, "").strip()
    if not value:
        raise ValueError(
            f"{var_name} is not set. Add it to .env (see .env.example) or export it."
        )

    # resolve() makes a relative value absolute now, against the folder the
    # command runs in. Lesson paths get stored in courses.json and read again
    # later from somewhere else, so they must not depend on where that was.
    path = Path(value).expanduser().resolve()
    if not path.is_dir():
        raise FileNotFoundError(f"{var_name} points at {path}, which is not a folder.")

    return path


def resolve_lesson_path(file_path: str) -> Path:
    """
    Turn a lesson's stored file_path into a path the code can open.

    courses.json holds absolute paths for your own vault, and paths relative to
    the repository root for the bundled demo course. This function anchors the
    relative ones, so the demo data is the same file on every machine.
    """
    path = Path(file_path)
    if path.is_absolute():
        return path
    return REPO_ROOT / path
