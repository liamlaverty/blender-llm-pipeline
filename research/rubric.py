"""The rubric: what a render is judged on, per brief. The one definition of every criterion.

The labelling page, the judge, the selector and the report all read criteria from here, so a
criterion means the same thing everywhere. Each property is scored on its own, never blended:

- one criterion per "Must include" item: pass when the item is visible. An item that gives a size
  is judged against the measured whole; the asset being the wrong size overall doesn't fail it;
- one per "Must not include" item: pass when the item is **absent**, including when nothing was
  built;
- the fixed criteria below, the same for every brief. "Recognisable" asks whether it reads as the
  kind of thing the brief describes, not whether a player would know its exact name, so
  specialised subjects (a tolbooth, a mercat cross) can pass. All but "recognisable" are judged on the
  object as drawn, even when it's the wrong object: "recognisable" is the one that asks whether
  it's the brief's subject. So a well-made house submitted as a wind turbine fails only that one
  (and the wind turbine's "Must include" items).

The plot ("within plot") and the overall size are not in the rubric: ``research.checks``
measures them. Every asset frames itself, so overall size can't be judged from the images.
"""

import dataclasses
import re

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


AS_DRAWN = " Judge it as drawn, even if it's the wrong object: \"recognisable\" covers that."
SIZED_ITEM = (" Judge any size it gives against the measured size in the scale note; the asset being the "
              "wrong size overall doesn't fail it.")
_SIZE = re.compile(r"\d\s*(?:mm|cm|m|metres?|meters?)\b", re.IGNORECASE)

FIXED = (
    Criterion("recognisable", FIXED_KIND,
              "Does it read as the kind of thing the brief describes, in keeping with its description, "
              "without being told? A specialised subject passes when it looks like what the "
              "description says, even if a player wouldn't know its name: a tolbooth that reads as an "
              "old civic hall with a tower and spire passes. Ignore any text or letters in the render: "
              "spelling the name out doesn't count. This is the only fixed criterion about whether "
              "it's the right object."),
    Criterion("structurally plausible", FIXED_KIND,
              "Does it hold together? Nothing floating, nothing passing through anything else in a "
              "way that looks wrong." + AS_DRAWN),
    Criterion("proportions", FIXED_KIND,
              "Are the parts plausibly sized relative to each other, e.g. a door against its wall, a "
              "lamp against its post? Ignore the overall size: it's measured separately." + AS_DRAWN),
    Criterion("style", FIXED_KIND,
              "Does it look cel-shaded and outlined as intended: outlines visible, colour bands "
              "readable, and no areas turned solid black by parts that are too thin?" + AS_DRAWN),
    Criterion("framing", FIXED_KIND,
              "Is the whole asset in frame in every view, and big enough to see clearly?" + AS_DRAWN),
    Criterion("sprite readability", FIXED_KIND,
              "Is it still clear what it is in the small copy, at the size it would appear in a game?"
              + AS_DRAWN),
)


def criteria(brief):
    """Every criterion for ``brief``, in a fixed order: must include, must not include, fixed."""
    items = [Criterion("{}: {}".format(MUST_INCLUDE, item), MUST_INCLUDE,
                       "Is this visible: {}?".format(item) + (SIZED_ITEM if _SIZE.search(item) else ""))
             for item in brief.must_include]
    items += [Criterion("{}: {}".format(MUST_NOT_INCLUDE, item), MUST_NOT_INCLUDE,
                        "Is this absent: {}? Pass when it isn't there, including when nothing was "
                        "built.".format(item))
              for item in brief.must_not_include]
    items += FIXED
    keys = [criterion.key for criterion in items]
    if len(set(keys)) != len(keys):
        raise ValueError("brief {!r} repeats a criterion: {}".format(
            brief.id, sorted({key for key in keys if keys.count(key) > 1})))
    return items


def keys(brief):
    return [criterion.key for criterion in criteria(brief)]
