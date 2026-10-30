"""The selector: picks one run from a finished loop, as a signal separate from the judge's.

Selection and evaluation must not share a signal, or the judge's score of the selected run is
inflated by the winner's curse (plan §6). So the selector uses its own model setting and its own
prompt (``select-system`` / ``select-turn``), and never sees judge output; the judge never sees
selections.

- Candidates: the loop's attempts (``research.attempts``) that are accepted (``checks.accepted``):
  rendered, framed, and inside the brief's plot.
- None: the loop has no selection. One: it's selected without a call.
- More than one: each candidate is scored on the rubric by the selector model. The most criteria
  passed wins, and a tie goes to the later run.
"""

from research import attempts as attempts_module
from research.checks import accepted
from research.judge import VisionModel
from research.rewriter import load_prompt


def candidates(history, seed_source, brief, failed_iterations=()):
    """The iterations the selector chooses between: accepted attempts (rendered, framed, inside the plot)."""
    return [item for item in attempts_module.attempts(history, seed_source, failed_iterations)
            if accepted(item.result, brief)]


def passed(scored):
    return sum(verdict["verdict"] == "pass" for verdict in scored["verdicts"])


class Selector:
    def __init__(self, settings, ledger, experiment_dir, client=None):
        self.vision = VisionModel(settings, "selector", ledger, experiment_dir, client=client)
        self.model = self.vision.model
        self.prompt_version = self.vision.prompt_version
        self.system = load_prompt("select-system", self.prompt_version).substitute()
        self.turn = load_prompt("select-turn", self.prompt_version)

    def score(self, run_dir, brief, result, loop_key):
        """The selector's rubric verdicts for one run, in the judge's format."""
        return self.vision.score(self.system, self.turn, run_dir, brief, result, loop_key)

    def select(self, loop_key, choices, brief, relative=str):
        """``{loop, selected_run, candidates, scores, reasons, model, prompt_version}``.

        ``choices`` are the candidate iterations, in order; ``relative`` turns a run directory into
        the path recorded.
        """
        selection = {"loop": loop_key, "selected_run": None, "candidates": [relative(c.run_dir) for c in choices],
                     "scores": {}, "reasons": {}, "model": self.model, "prompt_version": self.prompt_version}
        if len(choices) == 1:
            selection["selected_run"] = relative(choices[0].run_dir)
            selection["reasons"] = {selection["selected_run"]: "the only candidate"}
        elif choices:
            best = None
            for choice in choices:
                scored = self.score(choice.run_dir, brief, choice.result, loop_key)
                run = relative(choice.run_dir)
                selection["scores"][run] = passed(scored)
                selection["reasons"][run] = ["{}: {}".format(v["criterion"], v["evidence"])
                                             for v in scored["verdicts"] if v["verdict"] != "pass"]
                if best is None or passed(scored) >= best[0]:  # ties go to the later run
                    best = (passed(scored), run)
            selection["selected_run"] = best[1]
        return selection
