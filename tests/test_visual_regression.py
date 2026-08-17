"""Visual regression: renders must still match the recorded reference images.

References are captured with tests/capture_references.py and are only comparable when produced by
the same Blender build on the same machine, so a missing or mismatched set skips rather than fails.
"""

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from conftest import PROJECTION, REFERENCE_DIR, VIEWS

# Cycles is deterministic for a fixed seed, so any real difference is a regression.
MAX_MEAN_DIFFERENCE = 1.0


def load_rgba(path):
    return np.asarray(Image.open(path).convert("RGBA"), dtype=np.float32)


def mean_difference(actual_path, reference_path):
    actual = load_rgba(actual_path)
    reference = load_rgba(reference_path)
    if actual.shape != reference.shape:
        return float("inf")
    return float(np.abs(actual - reference).mean())


def test_matches_reference_renders(rendered_asset):
    asset, output_dir, _ = rendered_asset
    reference_dir = REFERENCE_DIR / asset
    if not reference_dir.exists():
        pytest.skip("no references for {}; run tests/capture_references.py".format(asset))

    references = sorted(reference_dir.rglob("*.png"))
    assert references, "reference directory {} is empty".format(reference_dir)

    for reference in references:
        actual = Path(output_dir) / reference.relative_to(reference_dir)
        assert actual.exists(), "missing {}".format(actual)

        difference = mean_difference(actual, reference)
        assert difference <= MAX_MEAN_DIFFERENCE, "{} drifted from reference (mean diff {:.3f})".format(
            actual.relative_to(output_dir), difference
        )


def test_reference_covers_every_view(rendered_asset):
    asset, _, _ = rendered_asset
    reference_dir = REFERENCE_DIR / asset
    if not reference_dir.exists():
        pytest.skip("no references for {}".format(asset))

    for view in VIEWS:
        expected = reference_dir / "looking-{}".format(view) / "{}.png".format(PROJECTION)
        assert expected.exists(), "missing reference {}".format(expected)
