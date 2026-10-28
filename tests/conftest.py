"""Shared fixtures for the Blender render tests."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
WORKSPACE_DIR = REPO_ROOT / "workspace"
HARNESS_SCRIPT = SCRIPTS_DIR / "harness" / "run_asset.py"
REFERENCES_ROOT = Path(__file__).resolve().parent / "references"

# Low enough to keep the suite quick, high enough that Freestyle and the toon bands still show.
SMOKE_SAMPLES = 8
PROJECTION = "dimetric"
VIEWS = ("north", "east", "south", "west")

DEFAULT_BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"

SHEET = "all-directions.png"

# Keys match the directories under tests/references/<set>/.
ASSETS = {
    "toon-cube": {"source": "toon_cube.py", "blend": "toon_cube.blend"},
    "toon-house": {"source": "toon_house.py", "blend": "toon_house.blend"},
}


def blender_executable():
    return os.environ.get("BLENDER") or shutil.which("blender") or DEFAULT_BLENDER


def reference_set():
    # Pixels differ between the macOS build and the Linux build in Docker, so each keeps a baseline.
    default = "docker-linux-amd64" if Path(blender_executable()).name == "blender-docker" else "host"
    return os.environ.get("BLENDER_REFERENCE_SET", default)


REFERENCE_DIR = REFERENCES_ROOT / reference_set()


def run_harness(asset_path, output_dir, samples=SMOKE_SAMPLES, extra_args=()):
    """Render any asset file through the harness headlessly and return the completed process."""
    command = [
        blender_executable(),
        "--background",
        "--factory-startup",
        # 3.6.5 crashes during Metal backend detection on macOS, so force OpenGL.
        "--gpu-backend",
        "opengl",
        "--python",
        str(HARNESS_SCRIPT),
        "--",
        "--asset",
        str(asset_path),
        "--out",
        str(output_dir),
        "--projection",
        PROJECTION,
        "--samples",
        str(samples),
        *extra_args,
    ]
    return subprocess.run(command, capture_output=True, text=True, timeout=1800)


def render_asset(asset, output_dir, samples=SMOKE_SAMPLES, extra_args=()):
    """Render one registered workspace asset."""
    return run_harness(WORKSPACE_DIR / ASSETS[asset]["source"], output_dir, samples, extra_args)


def expected_outputs(asset, output_dir):
    output_dir = Path(output_dir)
    paths = [output_dir / "looking-{}".format(view) / "{}.png".format(PROJECTION) for view in VIEWS]
    paths.append(output_dir / SHEET)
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
