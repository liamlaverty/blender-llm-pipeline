"""Capture the current renders as the visual-regression baseline.

    python tests/capture_references.py [asset ...]

Run this only when a visual change is intentional; it overwrites the recorded baseline.
"""

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from conftest import ASSETS, REFERENCE_DIR, expected_outputs, render_asset


def capture(asset):
    destination = REFERENCE_DIR / asset

    with tempfile.TemporaryDirectory() as staging:
        result = render_asset(asset, staging)
        if result.returncode != 0:
            raise SystemExit("{} failed:\n{}".format(asset, result.stdout[-4000:]))

        if destination.exists():
            shutil.rmtree(destination)
        for source in expected_outputs(asset, staging):
            target = destination / source.relative_to(staging)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            print("captured {}".format(target.relative_to(REFERENCE_DIR.parent)))


def main():
    assets = sys.argv[1:] or sorted(ASSETS)
    unknown = [asset for asset in assets if asset not in ASSETS]
    if unknown:
        raise SystemExit("unknown assets: {}".format(", ".join(unknown)))

    for asset in assets:
        capture(asset)


if __name__ == "__main__":
    main()
