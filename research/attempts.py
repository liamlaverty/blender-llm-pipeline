"""Which runs count as attempts. Everything that counts attempts or selects a run uses this module.

Two kinds of run are not attempts:

- **the seed**: a run whose ``asset.py`` is byte-identical to the seed file. The loop normally
  never renders it, but it does if the rewriter returns ``NO_CHANGE`` on iteration 1;
- **a ``NO_CHANGE`` re-render**: a run whose source is byte-identical to the previous iteration's
  and whose iteration the ledger records as a rewriter failure. The model produced nothing new.
"""

import os

from harness import runs


def is_attempt(source, seed_source, previous_source=None, rewriter_failed=False):
    if source == seed_source:
        return False
    return not (rewriter_failed and previous_source is not None and source == previous_source)


def run_source(run_dir):
    with open(os.path.join(run_dir, runs.SOURCE_FILENAME), "rb") as handle:
        return handle.read()


def attempts(history, seed_source, failed_iterations=()):
    """The iterations in ``history`` that are attempts, in order.

    ``seed_source`` is bytes; ``failed_iterations`` holds the indices the ledger records as rewriter
    failures (see ``ledger.failed_iterations``).
    """
    kept, previous = [], None
    for iteration in history:
        source = run_source(iteration.run_dir)
        if is_attempt(source, seed_source, previous, iteration.index in failed_iterations):
            kept.append(iteration)
        previous = source
    return kept
