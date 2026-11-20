// The builder review page: pure helpers (tested with Node) and init() for the page itself.
//
// The page reads export/staging/candidates.json (research/export/candidates.py), or with ?set=<name>
// export/staging/<name>/candidates.json (candidates --set <name>), and the renders it names under
// runs/ and export/staging/, all from the local server started at the repo root.
//
// Approval: a person picks at most one accepted run per brief to ship, or rejects the brief. The
// decisions are kept in this browser (localStorage, under storageKey(set), one per set) and leave
// it only through "Export approvals.jsonl", which research.export.pack reads. Nothing else writes
// an approval.
//
// Also kept in localStorage, as conveniences: the approver's name, which brief is open, which run
// is in view for each builder, whether research views, game tiles or the 3D model are shown, which
// view the thumbnails show, and the 3D model's rotation.
//
// The 3D view (viewer.js, three.js) is imported only when it's chosen. Each focused run with an
// asset.glb gets a viewer; every render() disposes of the previous ones, so at most two WebGL
// contexts exist at once.

export const STORAGE_KEY = "builder-review.v1";
export const DATA_PATH = "/export/staging/candidates.json";
const SET_NAME = /^[a-z0-9][a-z0-9_-]*$/;  // as research.export.candidates.SET_NAME

// The ?set= name from a query string: null for the default staging area; throws on a bad name.
export function setFromSearch(search) {
  const name = new URLSearchParams(search).get("set");
  if (!name) return null;
  if (!SET_NAME.test(name) || name === "renders") throw new Error("not a set name: " + JSON.stringify(name));
  return name;
}

export function dataPath(set) {
  return set ? "/export/staging/" + set + "/candidates.json" : DATA_PATH;
}

// The default set keeps the original key, so decisions made before sets existed stay put.
export function storageKey(set) {
  return set ? STORAGE_KEY + ":" + set : STORAGE_KEY;
}

export function approvalsFileName(set) {
  return set ? "approvals-" + set + ".jsonl" : "approvals.jsonl";
}
export const VIEW_ORDER = ["north", "east", "south", "west"];
export const SHOW = ["views", "game", "model"];
export const STYLES = ["all", ...VIEW_ORDER];  // what each run's thumbnail shows: the four-view sheet, or one view
export const SPEC_PATH = "/research/export/game-spec.json";
const VERDICT_MARK = { pass: "P", fail: "F", unsure: "?" };

export const DECISIONS = ["approve", "reject"];

export function emptyState() {
  return { brief: null, focus: {}, view: "views", style: "all", rotation: 0, approver: "owner", decisions: {} };
}

// A run's thumbnail in the given style: { path, alt }, or null when it didn't render. "all" is the
// four-view sheet, or the south view for review data built before sheets were listed.
export function thumbPicture(run, style) {
  if (style === "all" && run.overview) return { path: run.overview, alt: "all four views" };
  const direction = VIEW_ORDER.includes(style) ? style : "south";
  return run.views[direction] ? { path: run.views[direction], alt: "looking " + direction } : null;
}

// Approve ``run`` (from builder k) as the brief's asset, or reject the brief when run is null.
export function decide(state, data, brief, k, run, note, time) {
  const builder = k == null ? null : data.builders[k];
  state.decisions[brief.id] = run
    ? { decision: "approve", run_dir: run.run_dir, builder: builder.builder, experiment: builder.experiment,
        loop: run.loop, iteration: run.iteration, asset_sha256: run.asset_sha256, note: note || "", time }
    : { decision: "reject", run_dir: null, builder: null, experiment: null, loop: null, iteration: null,
        asset_sha256: null, note: note || "", time };
  return state.decisions[brief.id];
}

export function exportApprovals(state, data) {
  const lines = [];
  for (const brief of data.briefs) {
    const record = state.decisions[brief.id];
    if (record && DECISIONS.includes(record.decision)) {
      lines.push(JSON.stringify({ brief_id: brief.id, ...record, approver: state.approver }));
    }
  }
  return lines.length ? lines.join("\n") + "\n" : "";
}

// Loads approvals.jsonl into the state. A line for an unknown brief, or approving a run this data
// doesn't have, is skipped.
export function importApprovals(text, state, data) {
  const runs = new Map(data.briefs.flatMap((brief) => brief.builders.flatMap((b) => allRuns(b).map((r) => [r.run_dir, brief.id]))));
  const known = new Set(data.briefs.map((b) => b.id));
  let imported = 0;
  let skipped = 0;
  for (const line of text.split("\n")) {
    if (!line.trim()) continue;
    let record;
    try {
      record = JSON.parse(line);
    } catch {
      skipped++;
      continue;
    }
    const ok = known.has(record.brief_id) && DECISIONS.includes(record.decision) &&
      (record.decision === "reject" || runs.get(record.run_dir) === record.brief_id);
    if (!ok) {
      skipped++;
      continue;
    }
    const { brief_id, approver, ...rest } = record;
    state.decisions[brief_id] = rest;
    if (approver) state.approver = approver;
    imported++;
  }
  return { imported, skipped };
}

export function canApprove(run) {
  if (run?.status !== "accepted") return { ok: false, why: "only an accepted run can ship" };
  if (run.export && run.export.status !== "ok") return { ok: false, why: "its game-scale export was " + run.export.status };
  return { ok: true, why: "" };
}

export function statusGroup(status) {
  if (status === "accepted") return "accepted";
  if (status === "outside_plot" || status === "too_tall" || status === "framing") return status;
  return "error";
}

export const STATUS_TEXT = { accepted: "accepted", outside_plot: "outside plot", too_tall: "too tall", framing: "framing", error: "error" };

export function allRuns(builder) {
  return Object.keys(builder.reps).sort().flatMap((rep) => builder.reps[rep].map((run) => ({ ...run, rep })));
}

export function passCount(judgement) {
  const verdicts = judgement?.verdicts || [];
  return { passed: verdicts.filter((v) => v.verdict === "pass").length, total: verdicts.length };
}

// The run shown first: the selected run (repetition 1, then 2), else the last accepted, else the last.
export function defaultFocus(builder) {
  const runs = allRuns(builder);
  return (runs.find((r) => r.selected) || [...runs].reverse().find((r) => r.status === "accepted") || runs[runs.length - 1] || null)?.run_dir ?? null;
}

export function builderStats(builder) {
  const runs = allRuns(builder);
  const count = (group) => runs.filter((r) => statusGroup(r.status) === group).length;
  return { runs: runs.length, accepted: count("accepted"), outside: count("outside_plot"), tall: count("too_tall"), framing: count("framing"),
           errors: count("error"), selected: runs.filter((r) => r.selected).length };
}

export function judgesIn(data) {
  const names = new Set();
  for (const brief of data.briefs) for (const builder of brief.builders) for (const run of allRuns(builder))
    for (const name of Object.keys(run.judgements || {})) names.add(name);
  return [...names].sort();
}

// One row per criterion, a cell per (focused run, judge); the pass totals, and each judge's answer to
// "would you accept this as finished?" ({verdict, reason, source}, or null), in the same order.
export function comparison(criteria, focusedRuns, judges) {
  const columns = focusedRuns.flatMap((run, b) => judges.map((judge) => ({ builder: b, judge, run })));
  const rows = criteria.map((criterion) => ({
    criterion,
    cells: columns.map(({ run, judge }) => {
      const verdict = run?.judgements?.[judge]?.verdicts.find((v) => v.criterion === criterion.key);
      return verdict ? { verdict: verdict.verdict, evidence: verdict.evidence, measured: verdict.measured } : { verdict: null };
    }),
  }));
  const totals = columns.map(({ run, judge }) => (run?.judgements?.[judge] ? passCount(run.judgements[judge]) : null));
  const accepts = columns.map(({ run, judge }) => run?.judgements?.[judge]?.accept ?? null);
  return { columns, rows, totals, accepts };
}

// ── The page ────────────────────────────────────────────────────────────────

function element(doc, tag, attributes = {}, ...children) {
  const node = doc.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (name === "class") node.className = value;
    else if (name === "text") node.textContent = value;
    else if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (value !== false && value != null) node.setAttribute(name, value === true ? "" : value);
  }
  for (const child of children) if (child != null) node.append(child);
  return node;
}

function loadState(win, key) {
  try {
    return { ...emptyState(), ...(JSON.parse(win.localStorage.getItem(key)) || {}) };
  } catch {
    return emptyState();
  }
}

// Returns false when this browser can't keep the state (a private window, blocked storage).
function saveState(win, key, state) {
  try {
    win.localStorage.setItem(key, JSON.stringify(state));
    return true;
  } catch {
    return false;
  }
}

function src(path) {
  return "/" + path;
}

export async function init(win = window) {
  const doc = win.document;
  const $ = (id) => doc.getElementById(id);
  let data, set, path;
  try {
    set = setFromSearch(win.location.search);
    path = dataPath(set);
    const response = await win.fetch(path, { cache: "no-store" });
    if (!response.ok) throw new Error("HTTP " + response.status);
    data = await response.json();
  } catch (error) {
    $("empty").hidden = false;
    $("empty-detail").textContent = "Couldn't read " + (path || "the set") + ": " + error.message;
    return;
  }
  const judges = judgesIn(data);
  const key = storageKey(set);
  const state = loadState(win, key);
  // ?set=<name>&brief=<id>&view=game opens a given set, brief and view, e.g. from a link.
  const params = new URLSearchParams(win.location.search);
  if (params.get("brief")) state.brief = params.get("brief");
  if (SHOW.includes(params.get("view"))) state.view = params.get("view");
  if (STYLES.includes(params.get("style"))) state.style = params.get("style");
  if (!STYLES.includes(state.style)) state.style = "all";
  let index = Math.max(0, data.briefs.findIndex((b) => b.id === state.brief));
  const persist = () => { $("storage-warning").hidden = saveState(win, key, state); };

  $("approver").value = state.approver;
  $("approver").addEventListener("input", (event) => {
    state.approver = event.target.value.trim() || "owner";
    persist();
  });
  $("view-select").value = state.view;
  $("view-select").addEventListener("change", (event) => {
    state.view = event.target.value;
    persist();
    render();
  });
  $("style-select").value = state.style;
  $("style-select").addEventListener("change", (event) => {
    state.style = event.target.value;
    persist();
    render();
  });

  function decisionMark(brief) {
    const record = state.decisions[brief.id];
    return record?.decision === "approve" ? "✓ " : record?.decision === "reject" ? "✗ " : "· ";
  }

  function fillBriefSelect() {
    $("brief-select").replaceChildren(...data.briefs.map((brief, i) => {
      const counts = brief.builders.map((b, k) => data.builders[k].builder + " " + builderStats(b).accepted).join(" · ");
      return element(doc, "option", { value: i, text: decisionMark(brief) + brief.title + "  (accepted: " + counts + ")" });
    }));
    const decided = data.briefs.filter((b) => state.decisions[b.id]).length;
    $("summary").textContent = (set ? set + " · " : "") + decided + "/" + data.briefs.length + " decided · " +
      data.builders.map((b) => b.builder).join(" vs ") + " · judges " + judges.join(", ");
  }

  function focusFor(brief, k) {
    const runs = allRuns(brief.builders[k]);
    const chosen = state.focus?.[brief.id]?.[k];
    return runs.find((r) => r.run_dir === chosen) || runs.find((r) => r.run_dir === defaultFocus(brief.builders[k])) || null;
  }

  function setFocus(brief, k, runDir) {
    state.focus[brief.id] = state.focus[brief.id] || [];
    state.focus[brief.id][k] = runDir;
    persist();
    render();
  }

  function record(brief, k, run) {
    decide(state, data, brief, k, run, $("decision-note").value, new Date().toISOString());
    persist();
    render();
  }

  function scoresText(run) {
    return judges.map((judge) => {
      const j = run.judgements?.[judge];
      if (!j) return judge[0] + " —";
      const { passed, total } = passCount(j);
      return judge[0] + " " + passed + "/" + total;
    }).join(" · ");
  }

  function isApproved(brief, run) {
    const decision = state.decisions[brief.id];
    return decision?.decision === "approve" && decision.run_dir === run.run_dir;
  }

  function thumb(brief, k, run, focused) {
    const group = statusGroup(run.status);
    const shown = thumbPicture(run, state.style);
    const picture = shown
      ? element(doc, "img", { src: src(shown.path), alt: "Iteration " + run.iteration + ", " + shown.alt, loading: "lazy" })
      : element(doc, "div", { class: "no-render", text: run.status.replace("_", " ") });
    return element(doc, "button", {
      type: "button", class: "thumb" + (focused ? " focused" : ""), title: run.reason || STATUS_TEXT[group],
      onclick: () => setFocus(brief, k, run.run_dir),
    }, picture, element(doc, "div", { class: "meta" },
      element(doc, "span", { class: "badge", text: "it " + run.iteration }),
      element(doc, "span", { class: "badge " + group, text: STATUS_TEXT[group] }),
      run.selected ? element(doc, "span", { class: "badge selected", text: "selected" }) : null,
      isApproved(brief, run) ? element(doc, "span", { class: "badge approved", text: "approved" }) : null,
      element(doc, "span", { class: "scores", text: scoresText(run) })));
  }

  // 3D viewers: those mounted for the current render(), and the ones still to mount once the DOM is in place.
  let viewers = [];
  let pendingModels = [];
  let generation = 0;
  let specPromise = null;
  let viewerModule = null;

  function disposeViewers() {
    generation++;
    for (const viewer of viewers) viewer.dispose();
    viewers = [];
  }

  function setRotation(rotation) {
    state.rotation = rotation;
    persist();
    for (const viewer of viewers) viewer.setRotation(rotation);
    for (const button of doc.querySelectorAll(".model-rotations button[data-rotation]"))
      button.classList.toggle("active", Number(button.dataset.rotation) === rotation);
  }

  async function mountModels(brief) {
    const mine = generation;
    const pending = pendingModels;
    pendingModels = [];
    if (!pending.length) return;
    try {
      viewerModule = viewerModule || await import("./viewer.js");
      specPromise = specPromise || win.fetch(SPEC_PATH).then((response) => response.json());
      const spec = await specPromise;
      for (const { run, stage } of pending) {
        if (mine !== generation) return;
        try {
          const viewer = await viewerModule.mount(stage, {
            modelUrl: src(run.model), spec, footprintTiles: brief.footprint_tiles, rotation: state.rotation });
          if (mine !== generation) viewer.dispose();
          else viewers.push(viewer);
        } catch (error) {
          stage.replaceChildren(element(doc, "p", { class: "empty", text: "Couldn't show the model: " + error.message }));
        }
      }
    } catch (error) {
      for (const { stage } of pending)
        stage.replaceChildren(element(doc, "p", { class: "empty", text: "Couldn't load the 3D viewer: " + error.message }));
    }
  }

  function modelView(run) {
    if (!run.model) {
      return element(doc, "p", { class: "empty", text: "No model: this run was rendered before GLBs. " +
        "Run research.export.backfill_glb on it, then rebuild the review data." });
    }
    const stage = element(doc, "div", { class: "model-stage" });
    pendingModels.push({ run, stage });
    const buttons = VIEW_ORDER.map((direction, rotation) => element(doc, "button", {
      type: "button", class: "button" + (rotation === state.rotation ? " active" : ""), "data-rotation": rotation,
      title: "Game rotation " + rotation + ", looking " + direction, text: "R" + rotation + " " + direction[0].toUpperCase(),
      onclick: () => setRotation(rotation) }));
    buttons.push(element(doc, "button", { type: "button", class: "button", text: "Reset", title: "Back to the rotation's view",
                                         onclick: () => setRotation(state.rotation) }));
    return element(doc, "div", {}, stage,
      element(doc, "div", { class: "model-rotations" }, ...buttons),
      element(doc, "p", { class: "game-links", text: "asset.glb, toon-shaded. R0–R3 are the game's rotations (diagonal, at " +
        "30°, unlike the research views). Drag to turn, scroll to zoom. The arrow marks south: fronts should face it." }));
  }

  function views(run) {
    if (state.view === "model") return modelView(run);
    if (state.view === "game") {
      if (run.export?.preview) {
        // The four sprites at the near zoom, at their real size: what the game draws.
        const grid = element(doc, "div", { class: "game-grid" });
        VIEW_ORDER.forEach((direction, rotation) => grid.append(element(doc, "figure", {},
          element(doc, "img", { src: src(run.export.dir + "/r" + rotation + "_z128.png"), alt: "Rotation " + rotation + ", looking " + direction, loading: "lazy" }),
          element(doc, "figcaption", { text: "Rotation " + rotation + " · looking " + direction }))));
        const links = element(doc, "p", { class: "game-links" }, "Game sprites at the near zoom (128 px tiles), actual size. On the tile grid: ",
          ...[32, 64, 128].flatMap((px, i) => [i ? " · " : null, element(doc, "a", {
            href: src(run.export.preview.replace(/preview\.png$/, "preview_z" + px + ".png")), target: "_blank", rel: "noopener", text: px + " px" })]),
          " · ", element(doc, "a", { href: src(run.export.preview), target: "_blank", rel: "noopener", text: "all zooms" }));
        return element(doc, "div", {}, grid, links);
      }
      const why = run.export ? "Its export was " + run.export.status + ": " + run.export.problems.join("; ")
                             : "Not staged: run research.export.stage (it stages accepted runs).";
      return element(doc, "p", { class: "empty", text: why });
    }
    const grid = element(doc, "div", { class: "views" });
    for (const direction of VIEW_ORDER) {
      const figure = element(doc, "figure", {},
        element(doc, "img", { src: src(run.views[direction]), alt: "Looking " + direction, loading: "lazy" }),
        element(doc, "figcaption", { text: "Looking " + direction }));
      figure.addEventListener("click", () => figure.classList.toggle("zoomed"));
      grid.append(figure);
    }
    return grid;
  }

  function focusPanel(brief, k, run) {
    if (!run) return element(doc, "div", { class: "focus" }, element(doc, "p", { class: "empty", text: "No runs." }));
    const group = statusGroup(run.status);
    const approvable = canApprove(run);
    const approved = isApproved(brief, run);
    const head = element(doc, "div", { class: "focus-head" },
      element(doc, "strong", { text: run.rep + ", iteration " + run.iteration }),
      element(doc, "span", { class: "badge " + group, text: STATUS_TEXT[group] }),
      run.selected ? element(doc, "span", { class: "badge selected", text: "selected" }) : null,
      element(doc, "span", { class: "scores", text: scoresText(run) }),
      element(doc, "button", {
        type: "button", class: "button approve" + (approved ? " active" : ""), disabled: !approvable.ok || approved,
        title: approvable.ok ? "Ship this run as the " + brief.title : approvable.why,
        text: approved ? "Approved" : "Approve this run",
        onclick: () => record(brief, k, run),
      }),
      run.size ? element(doc, "span", { class: "reason", text: "size " + run.size.map((v) => Math.round(v * 10) / 10).join(" × ") + " m" }) : null,
      run.reason ? element(doc, "span", { class: "reason", text: run.reason }) : null,
      element(doc, "span", { class: "reason", text: run.run_dir }));
    if (!run.views.south) return element(doc, "div", { class: "focus" }, head, element(doc, "p", { class: "empty", text: "This run didn't render." }));
    return element(doc, "div", { class: "focus" }, head, views(run));
  }

  function criteriaTable(brief, focused) {
    const { columns, rows, totals, accepts } = comparison(brief.criteria, focused, judges);
    const builderRow = element(doc, "tr", {}, element(doc, "th", { rowspan: 2, text: "Criterion" }));
    focused.forEach((run, k) => builderRow.append(element(doc, "th", {
      colspan: judges.length, text: data.builders[k].builder + (run ? " · " + run.rep + " it " + run.iteration : "") })));
    const judgeRow = element(doc, "tr", {}, ...columns.map((c) => element(doc, "th", { text: c.judge[0], title: c.judge + " judge" })));
    const body = element(doc, "tbody");
    for (const row of rows) {
      const tr = element(doc, "tr", {}, element(doc, "td", { text: row.criterion.key.replace(/^(must_include|must_not_include): /, (m) => m.startsWith("must_not") ? "✗ " : "+ "), title: row.criterion.question }));
      row.cells.forEach((cell, i) => {
        const td = element(doc, "td", {
          class: "verdict " + (cell.verdict || "none") + (cell.measured ? " measured" : ""),
          text: cell.verdict ? VERDICT_MARK[cell.verdict] : "—",
          title: cell.evidence || "not judged",
        });
        if (cell.evidence) td.addEventListener("click", () => {
          $("evidence").hidden = false;
          $("evidence").textContent = data.builders[columns[i].builder].builder + " build, " + columns[i].judge + " judge" +
            (cell.measured ? " (measured)" : "") + " — " + row.criterion.key + ":\n" + cell.evidence;
        });
        tr.append(td);
      });
      body.append(tr);
    }
    const foot = element(doc, "tfoot", {}, element(doc, "tr", {}, element(doc, "td", { text: "Passed" }),
      ...totals.map((t) => element(doc, "td", { text: t ? t.passed + "/" + t.total : "—" }))));
    // The judge's whole-asset call (prompt v6 on). Not a criterion: it isn't in the pass totals.
    if (accepts.some((a) => a)) {
      const acceptRow = element(doc, "tr", {}, element(doc, "td", { text: "Accept as finished?",
        title: "The judge's answer to: would you accept this as a finished asset for the game, as it is?" }));
      accepts.forEach((accept, i) => {
        const measured = accept?.source === "measured";
        const td = element(doc, "td", {
          class: "verdict " + (accept ? (accept.verdict === "yes" ? "pass" : "fail") : "none") + (measured ? " measured" : ""),
          text: accept ? accept.verdict : "—",
          title: accept?.reason || "not asked",
        });
        if (accept?.reason) td.addEventListener("click", () => {
          $("evidence").hidden = false;
          $("evidence").textContent = data.builders[columns[i].builder].builder + " build, " + columns[i].judge + " judge" +
            (measured ? " (measured)" : "") + " — accept as finished? " + accept.verdict + ":\n" + accept.reason;
        });
        acceptRow.append(td);
      });
      foot.append(acceptRow);
    }
    return element(doc, "table", { class: "criteria" }, element(doc, "thead", {}, builderRow, judgeRow), body, foot);
  }

  function decisionPanel(brief) {
    const record = state.decisions[brief.id];
    let text = "Undecided: approve a run on the left, or reject the brief if none is good enough.";
    if (record?.decision === "approve") text = "Approved: " + record.builder + " build, " + record.loop.split("/")[1] + " iteration " + record.iteration + ".";
    if (record?.decision === "reject") text = "Rejected: no run of this brief ships.";
    $("decision-status").textContent = text;
    $("decision-status").className = "decision-status " + (record?.decision || "none");
    $("decision-note").value = record?.note || "";
    $("clear-decision").disabled = !record;
  }

  function render() {
    const brief = data.briefs[index];
    state.brief = brief.id;
    persist();
    fillBriefSelect();
    $("brief-select").value = String(index);
    $("brief-title").textContent = brief.title;
    $("brief-tier").textContent = brief.tier;
    $("brief-plot").textContent = brief.plot ? brief.plot.join(" × ") + " m" + (brief.footprint_tiles ? " (" + brief.footprint_tiles + " × " + brief.footprint_tiles + " tiles)" : "") : "none";
    $("brief-text").textContent = brief.markdown;
    $("evidence").hidden = true;
    decisionPanel(brief);

    disposeViewers();
    pendingModels = [];
    const focused = brief.builders.map((_, k) => focusFor(brief, k));
    const columns = brief.builders.map((builder, k) => {
      const stats = builderStats(builder);
      const column = element(doc, "section", { class: "builder" },
        element(doc, "div", { class: "builder-head" },
          element(doc, "h2", { text: data.builders[k].builder + " build" }),
          element(doc, "span", { class: "stats", text: stats.accepted + "/" + stats.runs + " accepted · " + stats.outside +
            " outside plot · " + (stats.tall ? stats.tall + " too tall · " : "") + stats.errors + " errors · " + stats.selected + " selected" })));
      // The iterations on the left, one row of thumbnails per repetition; the run in view beside them.
      const runs = element(doc, "div", { class: "runs" });
      for (const rep of Object.keys(builder.reps).sort()) {
        runs.append(element(doc, "p", { class: "rep-label", text: rep }));
        runs.append(element(doc, "div", { class: "thumbs" },
          ...builder.reps[rep].map((run) => thumb(brief, k, { ...run, rep }, focused[k]?.run_dir === run.run_dir))));
      }
      column.append(element(doc, "div", { class: "builder-body" }, runs, focusPanel(brief, k, focused[k])));
      return column;
    });
    $("builders").replaceChildren(...columns);
    $("criteria").replaceChildren(criteriaTable(brief, focused));
    mountModels(brief);
  }

  $("decision-note").addEventListener("change", (event) => {
    const record = state.decisions[data.briefs[index].id];
    if (record) {
      record.note = event.target.value;
      persist();
    }
  });
  $("reject-brief").addEventListener("click", () => record(data.briefs[index], null, null));
  $("clear-decision").addEventListener("click", () => {
    delete state.decisions[data.briefs[index].id];
    persist();
    render();
  });
  $("export").addEventListener("click", () => {
    const text = exportApprovals(state, data);
    if (!text) {
      win.alert("No decisions to export yet.");
      return;
    }
    const url = URL.createObjectURL(new Blob([text], { type: "application/jsonl" }));
    const link = element(doc, "a", { href: url, download: approvalsFileName(set) });
    doc.body.append(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  });
  $("import").addEventListener("click", () => $("import-file").click());
  $("import-file").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    const { imported, skipped } = importApprovals(await file.text(), state, data);
    event.target.value = "";
    $("approver").value = state.approver;
    persist();
    render();
    win.alert("Imported " + imported + " decision(s)" + (skipped ? ", skipped " + skipped : "") + ".");
  });

  const go = (step) => {
    index = (index + step + data.briefs.length) % data.briefs.length;
    render();
  };
  $("prev").addEventListener("click", () => go(-1));
  $("next").addEventListener("click", () => go(1));
  $("brief-select").addEventListener("change", (event) => {
    index = Number(event.target.value);
    render();
  });
  doc.addEventListener("keydown", (event) => {
    if (event.target.closest?.("input, select, textarea")) return;
    if (event.key === "ArrowLeft") go(-1);
    if (event.key === "ArrowRight") go(1);
  });
  $("app").hidden = false;
  render();
}
