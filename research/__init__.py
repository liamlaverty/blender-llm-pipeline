"""Part 2 research code: briefs, the model rewriter, the judge and the experiment runner.

Runs in the host Python and drives the harness as a library. Nothing under ``scripts/`` ever
imports this package, so the harness stays model-free.
"""

import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESEARCH_DIR = os.path.join(REPO_ROOT, "research")
SEEDS_DIR = os.path.join(RESEARCH_DIR, "seeds")
SEED_PATH = os.path.join(SEEDS_DIR, "stub.py")

# Same as scripts/harness/loop.py, so `from harness import …` and `from common import …` work.
_SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)
