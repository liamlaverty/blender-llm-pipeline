"""Smoke tests: every workspace asset renders four cardinal views and saves a blend."""

from pathlib import Path

from conftest import ASSETS, VIEWS, expected_outputs


def test_asset_exits_cleanly(rendered_asset):
    asset, _, result = rendered_asset
    assert result.returncode == 0, "{} failed:\n{}".format(asset, result.stdout[-4000:])
    assert "Traceback" not in result.stdout


def test_renders_all_cardinal_views(rendered_asset):
    asset, output_dir, _ = rendered_asset
    for view in VIEWS:
        path = Path(output_dir) / "looking-{}".format(view) / "dimetric.png"
        assert path.exists(), "missing {}".format(path)
        assert path.stat().st_size > 0


def test_writes_expected_outputs(rendered_asset):
    asset, output_dir, _ = rendered_asset
    for path in expected_outputs(asset, output_dir):
        assert path.exists(), "missing {}".format(path)
        assert path.stat().st_size > 0


def test_saves_blend_file(rendered_asset):
    asset, output_dir, _ = rendered_asset
    blend = Path(output_dir) / ASSETS[asset]["blend"]
    assert blend.exists()
    assert blend.stat().st_size > 0
    # The harness disables Blender's own backup, which would append a digit to the extension.
    assert not list(Path(output_dir).glob("*.blend1"))
