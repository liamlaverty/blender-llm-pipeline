// The calibration labelling page: pure helpers (tested with Node) and init() for the page itself.
//
// The page reads manifest.json and the images in set/, and nothing else. It must never fetch
// judge output: labels are made by a person, without seeing what the judge said.
//
// Progress lives in localStorage under STORAGE_KEY:
//   {labeller, position, labels: {labeller: {renderId: {time, criteria: {key: {verdict, clear_cut, note}}}}}}
// "Export" downloads every complete label, for every labeller, as labels.jsonl.

export const VERDICTS = ["pass", "fail", "unsure"];
export const STORAGE_KEY = "calibration-labels.v1";
export const VIEW_ORDER = ["looking-north", "looking-east", "looking-south", "looking-west"];
const SMALL_VIEW = "looking-south";

// FNV-1a, so the order is stable across visits but doesn't group renders by category.
function hash(text) {
  let value = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) {
    value ^= text.charCodeAt(i);
    value = Math.imul(value, 0x01000193) >>> 0;
  }
  return value;
}

export function order(renders) {
  return [...renders].sort((a, b) => hash(a.id) - hash(b.id) || (a.id < b.id ? -1 : 1));
}

export function emptyStore() {
  return { labeller: "owner", position: null, labels: {} };
}

export function labelFor(store, labeller, renderId) {
  const byRender = (store.labels[labeller] = store.labels[labeller] || {});
  return (byRender[renderId] = byRender[renderId] || { time: null, criteria: {} });
}

export function criterionState(label, key) {
  return (label.criteria[key] = label.criteria[key] || { verdict: null, clear_cut: true, note: "" });
}

export function remaining(render, label) {
  return render.criteria.filter((c) => !VERDICTS.includes(label?.criteria?.[c.key]?.verdict)).length;
}

export function isComplete(render, label) {
  return Boolean(label) && remaining(render, label) === 0;
}

export function toRecord(render, labeller, label) {
  return {
    render_id: render.id,
    labeller,
    time: label.time,
    criteria: render.criteria.map((c) => {
      const state = label.criteria[c.key];
      return { criterion: c.key, verdict: state.verdict, clear_cut: state.clear_cut, note: state.note || "" };
    }),
    example: false,
  };
}

export function exportJsonl(renders, store) {
  const lines = [];
  for (const labeller of Object.keys(store.labels).sort()) {
    for (const render of renders) {
      const label = store.labels[labeller][render.id];
      if (isComplete(render, label)) lines.push(JSON.stringify(toRecord(render, labeller, label)));
    }
  }
  return lines.length ? lines.join("\n") + "\n" : "";
}

// Merges labels.jsonl into the store; a line replaces any label for the same render and labeller.
export function importJsonl(text, store, renders) {
  const known = new Map(renders.map((r) => [r.id, r]));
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
    if (record.example || !known.has(record.render_id) || !record.labeller || !Array.isArray(record.criteria)) {
      skipped++;
      continue;
    }
    const criteria = {};
    for (const item of record.criteria) {
      criteria[item.criterion] = { verdict: item.verdict, clear_cut: item.clear_cut !== false, note: item.note || "" };
    }
    store.labels[record.labeller] = store.labels[record.labeller] || {};
    store.labels[record.labeller][record.render_id] = { time: record.time, criteria };
    imported++;
  }
  return { imported, skipped };
}

// ── The page ────────────────────────────────────────────────────────────────

const KIND_LABELS = { must_include: "Must include", must_not_include: "Must not include", fixed: "Every brief" };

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

function loadStore(win) {
  try {
    const saved = JSON.parse(win.localStorage.getItem(STORAGE_KEY));
    if (saved && saved.labels) return { store: saved, persistent: true };
  } catch {
    // Unavailable (private window, blocked storage) or unreadable: start fresh.
  }
  try {
    win.localStorage.setItem(STORAGE_KEY + ".probe", "1");
    win.localStorage.removeItem(STORAGE_KEY + ".probe");
    return { store: emptyStore(), persistent: true };
  } catch {
    return { store: emptyStore(), persistent: false };
  }
}

export async function init(doc = document, win = window) {
  const $ = (id) => doc.getElementById(id);
  let renders;
  try {
    const response = await win.fetch("manifest.json", { cache: "no-store" });
    if (!response.ok) throw new Error("HTTP " + response.status);
    renders = order((await response.json()).renders);
  } catch (error) {
    $("empty").hidden = false;
    $("empty-detail").textContent =
      "Couldn't load manifest.json (" + error.message + "). Run build_set, then serve the repo root.";
    return;
  }
  const { store, persistent } = loadStore(win);
  $("storage-warning").hidden = persistent;
  let index = Math.max(0, renders.findIndex((r) => r.id === store.position));

  const save = () => {
    store.position = renders[index].id;
    try {
      win.localStorage.setItem(STORAGE_KEY, JSON.stringify(store));
    } catch {
      $("storage-warning").hidden = false;
    }
  };
  const currentLabel = () => store.labels[store.labeller]?.[renders[index].id];

  function updateProgress() {
    const done = renders.filter((r) => isComplete(r, store.labels[store.labeller]?.[r.id])).length;
    $("progress").textContent = done + " / " + renders.length + " labelled";
    const options = $("render-select").options;
    renders.forEach((r, i) => {
      const label = store.labels[store.labeller]?.[r.id];
      const mark = isComplete(r, label) ? "✓" : label ? "…" : "·";
      options[i].textContent = mark + " Render " + (i + 1) + ": " + r.brief_title;
    });
    const left = remaining(renders[index], currentLabel());
    $("info").textContent = left ? left + " of " + renders[index].criteria.length + " criteria left" : "Complete";
    $("info").classList.toggle("complete", left === 0);
  }

  function renderViews(render) {
    const grid = $("views");
    grid.replaceChildren();
    for (const direction of VIEW_ORDER) {
      const src = "set/" + render.id + "/" + direction + ".png";
      const figure = element(doc, "figure", { class: "view", onclick: () => figure.classList.toggle("zoomed"), title: "Click to enlarge" },
        element(doc, "img", { src, alt: direction.replace("-", " "), loading: "eager" }),
        element(doc, "figcaption", { text: direction.replace("looking-", "Looking ") }));
      grid.append(figure);
    }
    $("small-view").src = "set/" + render.id + "/" + SMALL_VIEW + ".png";
  }

  function renderSide(render) {
    $("brief-title").textContent = render.brief_title;
    $("brief-text").textContent = render.brief_text.replace(/^# .*\n+/, "").trim();
    $("scale").textContent =
      "The brief: " + (render.brief_size || "no size given") + "\n\n" +
      (render.scale || "No measured size: the run built nothing.");
    const list = $("criteria");
    list.replaceChildren();
    let lastKind = null;
    for (const criterion of render.criteria) {
      if (criterion.kind !== lastKind) {
        list.append(element(doc, "h4", { class: "criteria-group", text: KIND_LABELS[criterion.kind] || criterion.kind }));
        lastKind = criterion.kind;
      }
      list.append(criterionRow(render, criterion));
    }
  }

  function criterionRow(render, criterion) {
    const existing = currentLabel()?.criteria?.[criterion.key];
    const state = existing || { verdict: null, clear_cut: true, note: "" };
    const touch = () => {
      const label = labelFor(store, store.labeller, render.id);
      Object.assign(criterionState(label, criterion.key), state);
      label.time = new Date().toISOString();
      save();
      row.classList.toggle("answered", VERDICTS.includes(state.verdict));
      updateProgress();
    };
    const buttons = VERDICTS.map((verdict) =>
      element(doc, "button", {
        type: "button",
        class: "button verdict verdict-" + verdict + (state.verdict === verdict ? " active" : ""),
        "aria-pressed": String(state.verdict === verdict),
        text: verdict,
        onclick: () => {
          state.verdict = verdict;
          for (const other of buttons) {
            const on = other.textContent === verdict;
            other.classList.toggle("active", on);
            other.setAttribute("aria-pressed", String(on));
          }
          touch();
        },
      }));
    const clearCut = element(doc, "input", { type: "checkbox", checked: state.clear_cut,
      onchange: (event) => { state.clear_cut = event.target.checked; touch(); } });
    const note = element(doc, "input", { type: "text", class: "note", placeholder: "Note (optional)", value: state.note,
      oninput: (event) => { state.note = event.target.value; touch(); } });
    const row = element(doc, "div", { class: "criterion" + (VERDICTS.includes(state.verdict) ? " answered" : "") },
      element(doc, "p", { class: "question", text: criterion.question }),
      element(doc, "div", { class: "cluster verdicts", role: "group", "aria-label": criterion.key }, ...buttons,
        element(doc, "label", { class: "toolbar-toggle", title: "Untick for a borderline case" }, clearCut, "clear-cut")),
      note);
    return row;
  }

  function show(newIndex) {
    index = (newIndex + renders.length) % renders.length;
    const render = renders[index];
    $("render-select").value = String(index);
    $("position").textContent = "Render " + (index + 1) + " of " + renders.length;
    renderViews(render);
    renderSide(render);
    updateProgress();
    save();
  }

  function nextUnlabelled() {
    for (let step = 1; step <= renders.length; step++) {
      const candidate = (index + step) % renders.length;
      if (!isComplete(renders[candidate], store.labels[store.labeller]?.[renders[candidate].id])) return show(candidate);
    }
    $("info").textContent = "Every render is labelled";
  }

  function download() {
    const text = exportJsonl(renders, store);
    if (!text) {
      win.alert("Nothing to export yet: a render is exported once every criterion has a verdict.");
      return;
    }
    const url = URL.createObjectURL(new Blob([text], { type: "application/x-ndjson" }));
    const link = element(doc, "a", { href: url, download: "labels.jsonl" });
    doc.body.append(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  const select = $("render-select");
  renders.forEach((r, i) => select.append(element(doc, "option", { value: String(i) })));
  select.addEventListener("change", () => show(Number(select.value)));
  $("prev").addEventListener("click", () => show(index - 1));
  $("next").addEventListener("click", () => show(index + 1));
  $("next-unlabelled").addEventListener("click", nextUnlabelled);
  $("export").addEventListener("click", download);
  $("import").addEventListener("click", () => $("import-file").click());
  $("import-file").addEventListener("change", async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    const { imported, skipped } = importJsonl(await file.text(), store, renders);
    event.target.value = "";
    save();
    show(index);
    win.alert("Imported " + imported + " label(s)" + (skipped ? "; skipped " + skipped : "") + ".");
  });
  const labeller = $("labeller");
  labeller.value = store.labeller;
  labeller.addEventListener("change", () => {
    store.labeller = labeller.value.trim() || "owner";
    labeller.value = store.labeller;
    show(index);
  });
  doc.addEventListener("keydown", (event) => {
    if (event.target.closest?.("input, select, textarea")) return;
    if (event.key === "ArrowLeft") show(index - 1);
    if (event.key === "ArrowRight") show(index + 1);
  });
  $("app").hidden = false;
  show(index);
}
