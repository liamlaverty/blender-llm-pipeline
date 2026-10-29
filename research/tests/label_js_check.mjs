// Run by test_calibration.py: exercises label.js's pure helpers and prints JSON for Python to check.
import { order, emptyStore, labelFor, criterionState, isComplete, exportJsonl, importJsonl } from "../calibration/label.js";

const manifest = JSON.parse(process.argv[2]);
const renders = order(manifest.renders);
const store = emptyStore();

// Label every render fully as "owner", and only the first criterion of the first render as "owner-retest".
for (const render of renders) {
  const label = labelFor(store, "owner", render.id);
  label.time = "2026-10-30T09:00:00.000Z";
  render.criteria.forEach((criterion, i) => {
    Object.assign(criterionState(label, criterion.key), { verdict: ["pass", "fail", "unsure"][i % 3], clear_cut: i % 2 === 0, note: i ? "" : "a note" });
  });
}
const partial = labelFor(store, "owner-retest", renders[0].id);
partial.time = "2026-10-30T10:00:00.000Z";
Object.assign(criterionState(partial, renders[0].criteria[0].key), { verdict: "pass" });

const exported = exportJsonl(renders, store);
const roundTrip = emptyStore();
const counts = importJsonl(exported + "not json\n" + JSON.stringify({ render_id: "nope", labeller: "x", criteria: [] }) + "\n", roundTrip, renders);

console.log(JSON.stringify({
  order: renders.map((r) => r.id),
  order_again: order([...manifest.renders].reverse()).map((r) => r.id),
  partial_complete: isComplete(renders[0], partial),
  exported,
  reexported: exportJsonl(renders, roundTrip),
  counts,
}));
