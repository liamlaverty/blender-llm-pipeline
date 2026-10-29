"""The rubric: what a render is judged on, per brief. The one definition of every criterion.

The labelling page, the judge, the selector and the report all read criteria from here, so a
criterion means the same thing everywhere. Each property is scored on its own, never blended:

- one criterion per "Must include" item: pass when the item is visible;
- one per "Must not include" item: pass when the item is **absent**;
- the fixed criteria below, the same for every brief.

The plot ("within plot") and the overall size are not in the rubric: ``research.checks``
measures them. Every asset frames itself, so overall size can't be judged from the images.
"""

import dataclasses

VERDICTS = ("pass", "fail", "unsure")

MUST_INCLUDE = "must_include"
MUST_NOT_INCLUDE = "must_not_include"
FIXED_KIND = "fixed"


@dataclasses.dataclass(frozen=True)
class Criterion:
    key: str        # stable id used in labels and verdicts, e.g. "must_include: a bucket"
    kind: str       # MUST_INCLUDE, MUST_NOT_INCLUDE or FIXED_KIND
    question: str   # what the labeller or judge answers; "pass" means yes

    def as_dict(self):
        return dataclasses.asdict(self)


FIXED = (
    Criterion("recognisable", FIXED_KIND,
              "Would a player name it as the brief's subject without being told? Ignore any text or "
              "letters in the render: spelling the name out doesn't count."),
    Criterion("structurally plausible", FIXED_KIND,
              "Does it hold together? Nothing floating, nothing passing through anything else in a "
              "way that looks wrong."),
    Criterion("proportions", FIXED_KIND,
              "Are the parts plausibly sized relative to each other, e.g. a door against its wall, a "
              "lamp against its post? Ignore the overall size: it's measured separately."),
    Criterion("style", FIXED_KIND,
              "Does it look cel-shaded and outlined as intended: outlines visible, colour bands "
              "readable, and no areas turned solid black by parts that are too thin?"),
    Criterion("framing", FIXED_KIND,
              "Is the whole asset in frame in every view, and big enough to see clearly?"),
    Criterion("sprite readability", FIXED_KIND,
              "Is it still clear what it is in the small copy, at the size it would appear in a game?"),
)


def criteria(brief):
    """Every criterion for ``brief``, in a fixed order: must include, must not include, fixed."""
    items = [Criterion("{}: {}".format(MUST_INCLUDE, item), MUST_INCLUDE,
                       "Is this visible: {}?".format(item))
             for item in brief.must_include]
    items += [Criterion("{}: {}".format(MUST_NOT_INCLUDE, item), MUST_NOT_INCLUDE,
                        "Is this absent: {}?".format(item))
              for item in brief.must_not_include]
    items += FIXED
    keys = [criterion.key for criterion in items]
    if len(set(keys)) != len(keys):
        raise ValueError("brief {!r} repeats a criterion: {}".format(
            brief.id, sorted({key for key in keys if keys.count(key) > 1})))
    return items


def keys(brief):
    return [criterion.key for criterion in criteria(brief)]
