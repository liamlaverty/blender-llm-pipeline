"""Where one loop's files live, so loops never share a workspace file or a run tree.

    experiments/<id>/workspace/<variant>/<slot>/<brief_id>.py    the loop's own asset file
    runs/<id>/<variant>/<slot>/                                   passed to run_loop as runs_root
    runs/<id>/<variant>/<slot>/<brief-name>/<UTC>-<nnn>/          its run directories

``slot`` is ``rep-<n>``, or ``rep-<n>-retry-<k>`` when an interrupted loop is restarted. The repo's
own ``workspace/`` is never read or written.
"""

import dataclasses
import os
import shutil

from harness import runs

from research import REPO_ROOT

EXPERIMENTS_ROOT = os.path.join(REPO_ROOT, "experiments")
RUNS_ROOT = os.path.join(REPO_ROOT, "runs")


@dataclasses.dataclass(frozen=True)
class Loop:
    experiment_id: str
    variant: str
    rep: int
    brief_id: str
    retry: int = 0
    experiments_root: str = EXPERIMENTS_ROOT
    runs_root_base: str = RUNS_ROOT

    @property
    def slot(self):
        return "rep-{}".format(self.rep) + ("-retry-{}".format(self.retry) if self.retry else "")

    @property
    def cell(self):
        """``<variant>/rep-<n>/<brief_id>``: the matrix cell, the same across retries."""
        return "{}/rep-{}/{}".format(self.variant, self.rep, self.brief_id)

    @property
    def key(self):
        """``<variant>/<slot>/<brief_id>``: this attempt at the cell, as the ledger records it."""
        return "{}/{}/{}".format(self.variant, self.slot, self.brief_id)

    @property
    def experiment_dir(self):
        return os.path.join(self.experiments_root, self.experiment_id)

    @property
    def asset_path(self):
        return os.path.join(self.experiment_dir, "workspace", self.variant, self.slot, self.brief_id + ".py")

    @property
    def runs_root(self):
        return os.path.join(self.runs_root_base, self.experiment_id, self.variant, self.slot)

    @property
    def run_tree(self):
        return os.path.join(self.runs_root, runs.asset_name(self.asset_path))


def prepare(loop, seed_path):
    """Copy the seed to the loop's asset file. Refuses if this slot was ever used."""
    for path in (loop.asset_path, loop.run_tree):
        if os.path.exists(path):
            raise FileExistsError("{} already exists; a restarted loop needs a new retry slot".format(path))
    os.makedirs(os.path.dirname(loop.asset_path), exist_ok=True)
    shutil.copyfile(seed_path, loop.asset_path)
    return loop.asset_path
