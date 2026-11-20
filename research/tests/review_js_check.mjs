// Run by test_export_candidates.py: exercises review.js's pure helpers on a candidates file and
// prints JSON for Python to check.
import { allRuns, approvalsFileName, builderStats, canApprove, comparison, dataPath, decide, defaultFocus, emptyState,
         exportApprovals, importApprovals, judgesIn, passCount, setFromSearch, SHOW, statusGroup, storageKey,
         STYLES, thumbPicture } from "../export/review.js";
import { blenderToGltf, cameraDirection, gradientTexels, gridCells, gridLines, orthoHalfExtents, southMarker } from "../export/viewer-math.js";
import { readFileSync } from "node:fs";

const spec = JSON.parse(readFileSync(new URL("../export/game-spec.json", import.meta.url)));

const data = JSON.parse(process.argv[2]);
const brief = data.briefs[0];
const focused = brief.builders.map((builder) => allRuns(builder).find((run) => run.run_dir === defaultFocus(builder)));
const table = comparison(brief.criteria, focused, judgesIn(data));
// Approve the first builder's focused run, reject nothing; export, then import into a fresh state.
const state = emptyState();
state.approver = "owner";
decide(state, data, brief, 0, focused[0], "chunky and clear", "2026-11-01T10:00:00.000Z");
const exported = exportApprovals(state, data);
const reloaded = emptyState();
const counts = importApprovals(exported + "not json\n" + JSON.stringify({ brief_id: "nope", decision: "reject" }) + "\n", reloaded, data);
const rejected = emptyState();
decide(rejected, data, brief, null, null, "none good enough", "2026-11-01T11:00:00.000Z");
const throws = (search) => { try { setFromSearch(search); return false; } catch { return true; } };
const setRow = (search) => { const set = setFromSearch(search); return [set, dataPath(set), storageKey(set), approvalsFileName(set)]; };
const sheet = { overview: "o.png", views: { north: "n.png", east: "e.png", south: "s.png", west: "w.png" } };
const southOnly = { views: { south: "s.png" } };
const unrendered = { views: {} };
const outside = allRuns(brief.builders[0]).find((run) => run.status === "outside_plot");

console.log(JSON.stringify({
  exported, counts, reloaded_export: exportApprovals(reloaded, data), rejected: exportApprovals(rejected, data),
  can_approve: [canApprove(focused[0]).ok, canApprove(outside).ok, canApprove({ ...focused[0], export: { status: "rejected" } }).ok],
  judges: judgesIn(data),
  groups: ["accepted", "outside_plot", "too_tall", "framing", "build_error", "contract_error"].map(statusGroup),
  stats: brief.builders.map(builderStats),
  focus: brief.builders.map(defaultFocus),
  columns: table.columns.map((c) => [c.builder, c.judge]),
  first_row: table.rows[0].cells.map((cell) => cell.verdict),
  totals: table.totals,
  accepts: table.accepts,
  sets: { default: setRow("?brief=x"), named: setRow("?set=old-town&view=game"),
          bad: ["?set=renders", "?set=../x", "?set=Old"].map(throws) },
  show: SHOW,
  styles: STYLES,
  thumbs: [["all", sheet], ["east", sheet], ["all", southOnly], ["north", southOnly], ["all", unrendered]]
    .map(([style, run]) => thumbPicture(run, style)),
  viewer: {
    camera: [0, 1, 2, 3].map((r) => cameraDirection(spec, r)),
    axes: blenderToGltf([1, 2, 3]),
    grid: gridLines(gridCells(2), 8),
    cells: [gridCells(2), gridCells(null)],
    south: southMarker(2, 8),
    texels: gradientTexels(),
    ortho: orthoHalfExtents(10, 4 / 3, 1),
  },
  pass_count: passCount({ verdicts: [{ verdict: "pass" }, { verdict: "fail" }] }),
}));
