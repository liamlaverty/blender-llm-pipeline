"""Shared fixtures for the Blender scene-script tests."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
REFERENCES_ROOT = Path(__file__).resolve().parent / "references"

# Low enough to keep the suite quick, high enough that Freestyle and the toon bands still show.
SMOKE_SAMPLES = 8
PROJECTION = "dimetric"
VIEWS = ("north", "east", "south", "west")

DEFAULT_BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"

ASSETS = {
    "toon-cube": {"script": "toon_cube.py", "blend": "toon-cube.blend", "sheet": None},
    "toon-house": {
        "script": "toon_house.py",
        "blend": "toon-house.blend",
        "sheet": "all-directions.png",
    },
}


def blender_executable():
    return os.environ.get("BLENDER") or shutil.which("blender") or DEFAULT_BLENDER


def reference_set():
    # Pixels differ between the macOS build and the Linux build in Docker, so each keeps a baseline.
    default = "docker-linux-amd64" if Path(blender_executable()).name == "blender-docker" else "host"
    return os.environ.get("BLENDER_REFERENCE_SET", default)


REFERENCE_DIR = REFERENCES_ROOT / reference_set()


def render_asset(asset, output_dir, samples=SMOKE_SAMPLES, extra_args=()):
    """Run one scene script headlessly and return the completed process."""
    command = [
        blender_executable(),
        "--background",
        "--factory-startup",
        # 3.6.5 crashes during Metal backend detection on macOS, so force OpenGL.
        "--gpu-backend",
        "opengl",
        "--python",
        str(SCRIPTS_DIR / ASSETS[asset]["script"]),
        "--",
        "--projection",
        PROJECTION,
        "--samples",
        str(samples),
        "--output-dir",
        str(output_dir),
        *extra_args,
    ]
    return subprocess.run(command, capture_output=True, text=True, timeout=1800)


def expected_outputs(asset, output_dir):
    output_dir = Path(output_dir)
    paths = [output_dir / "looking-{}".format(view) / "{}.png".format(PROJECTION) for view in VIEWS]
    if ASSETS[asset]["sheet"]:
        paths.append(output_dir / ASSETS[asset]["sheet"])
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
