"""Repository paths."""

import os

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ASSETS_DIR = os.path.join(REPO_ROOT, "assets")
RUNS_DIR = os.path.join(REPO_ROOT, "runs")
