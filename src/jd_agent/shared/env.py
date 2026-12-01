"""Load repo ``.env`` and the ``shared.env`` symlink."""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[3]
SHARED_ENV_PATH = REPO_ROOT / "shared.env"
LOCAL_ENV_PATH = REPO_ROOT / ".env"


def load_repo_env(*, override: bool = False) -> None:
    """Load local ``.env`` then ``shared.env`` (symlink to mylinkedge.shared).

    Local values win on conflicts when ``override`` is false (dotenv default):
    ``.env`` is applied first, then ``shared.env`` only fills missing keys.
    """
    load_dotenv(LOCAL_ENV_PATH, override=override)
    load_dotenv(SHARED_ENV_PATH, override=override)
