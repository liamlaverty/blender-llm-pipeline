"""Shared fixtures for the research tests. None of them make network calls."""

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import research  # noqa: E402,F401  (puts scripts/ on sys.path)
from harness import runner  # noqa: E402


@pytest.fixture(scope="session")
def blender_path():
    path = runner.blender_executable()
    if not Path(path).exists():
        pytest.skip("Blender not found at {}; set BLENDER to override".format(path))
    return path
