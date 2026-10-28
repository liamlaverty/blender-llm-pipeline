"""Shared fixtures for the Blender render tests."""

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
WORKSPACE_DIR = REPO_ROOT / "workspace"
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures"

# The harness's host-side modules never import bpy, so the tests can drive them directly.
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from harness import runner, runs  # noqa: E402

blender_executable = runner.blender_executable
REFERENCES_ROOT = Path(__file__).resolve().parent / "references"

# Low enough to keep the suite quick, high enough that Freestyle and the toon bands still show.
SMOKE_SAMPLES = 8
PROJECTION = "dimetric"
VIEWS = ("north", "east", "south", "west")

# Keys match the directories under tests/references/<set>/.
ASSETS = {
    "toon-cube": "toon_cube.py",
    "toon-house": "toon_house.py",
}


def reference_set():
    # Pixels differ between the macOS build and the Linux build in Docker, so each keeps a baseline.
    default = "docker-linux-amd64" if Path(blender_executable()).name == "blender-docker" else "host"
    return os.environ.get("BLENDER_REFERENCE_SET", default)


REFERENCE_DIR = REFERENCES_ROOT / reference_set()


def run_harness(asset_path, output_dir, samples=SMOKE_SAMPLES):
    """Render any asset file into ``output_dir`` as a run directory; return the completed process.

    The process's stdout holds Blender's stdout and stderr combined.
    """
    return runner.launch(
        asset_path, output_dir, samples=samples, projection=PROJECTION, timeout=1800
    )


def render_asset(asset, output_dir, samples=SMOKE_SAMPLES):
    """Render one registered workspace asset."""
    return run_harness(WORKSPACE_DIR / ASSETS[asset], output_dir, samples)


def expected_outputs(asset, output_dir):
    output_dir = Path(output_dir)
    paths = [output_dir / "looking-{}".format(view) / "{}.png".format(PROJECTION) for view in VIEWS]
    paths.append(output_dir / runs.SHEET_FILENAME)
    return paths


@pytest.fixture(scope="session")
def blender_path():
    path = blender_executable()
    if not Path(path).exists():
        pytest.skip("Blender not found at {}; set BLENDER to override".format(path))
    return path


@pytest.fixture(scope="session", params=sorted(ASSETS))
def rendered_asset(request, blender_path, tmp_path_factory):
    """Render one asset once per session and hand back its name and output directory."""
    asset = request.param
    output_dir = tmp_path_factory.mktemp(asset)
    result = render_asset(asset, output_dir)
    return asset, output_dir, result
