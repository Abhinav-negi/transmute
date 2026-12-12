// UI wiring for <Converter>. Light at load; backends (ffmpeg, pdf, heic, zip) load on Convert.
import { CATEGORIES, WEB_TARGETS, CATALOG, classify, extOf, target as getTarget, type Quality, type Target } from "../lib/catalog";
import { fromDataTransfer, fromFileList, type Item } from "../lib/inputs";
import { planJobs, runJobs, cancelAll, convertFiles, type Job } from "../lib/engine";
import { download, zipOutputs, saveToFolder, canSaveToFolder, ZIP_LIMIT, type Output } from "../lib/output";
import { icon, CAT_ICON, type IconName } from "./converter-icons";

(window as any).transmute = { convertFiles, cancel: cancelAll };

const KIND_CAT: Record<string, string> = { video: "video", audio: "audio", image: "image", pdf: "pdf", doc: "docs" };
// state -> [label, colour class, drawn mark]; running's mark is its fringe progress bar
const STATUS: Record<string, [string, string, IconName | ""]> = {
  ready: ["Ready", "", "circle"], queued: ["Waiting", "", "circle"], running: ["Converting", "run", ""], done: ["Done", "ok", "check"],
  error: ["Failed", "bad", "alert"], desktop: ["Desktop app needed", "warn", "slash"], toobig: ["Too big for the browser", "warn", "slash"],
  skipped: ["Not for this format", "off", "minus"], cancelled: ["Stopped", "off", "minus"],
};
const fmtSize = (b: number) => (b > 1e9 ? (b / 1e9).toFixed(1) + " GB" : b > 1e6 ? (b / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(b / 1e3)) + " KB");
const fmtTime = (s: number) => (s < 60 ? `~${Math.max(1, Math.round(s))} s` : `~${Math.round(s / 60)} min`);
const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);

interface Row { item: Item; on: boolean; job?: Job; url?: string; fresh?: boolean; shone?: boolean }

export function mount(root: HTMLElement) {
  const $ = <T extends HTMLElement>(s: string) => root.querySelector<T>(`[data-${s}]`)!;
  const els = {
    drop: $("drop"), files: $<HTMLInputElement>("files"), dir: $<HTMLInputElement>("dir"), work: $("work"),
    cats: $("cats"), fmts: $("fmts"), opts: $("opts"), about: $("about"), count: $("count"), types: $("types"), list: $("list"),
    status: $("status"), progress: $("progress"), convert: $<HTMLButtonElement>("convert"), stop: $("stop"), zip: $("zip"),
    save: $("save"), toast: $("toast"),
  };
  let rows: Row[] = [];
  let tgt: Target | undefined = getTarget(root.dataset.target ?? "");
  let cat = tgt?.category ?? root.dataset.category ?? "";
  let autoCat = !cat; // no preset: pick the category from the first files dropped
  let quality: Quality = "balanced", size = "original";
  let busy = false, outputs: Output[] = [], loadingEngine = "";
  let toastTimer = 0;

  const toast = (msg: string) => {
    els.toast.textContent = msg;
    els.toast.classList.add("on");
    clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => els.toast.classList.remove("on"), 2600);
  };

  // ---------- inputs ----------
  const add = (items: Item[]) => {
    if (busy || !items.length) return;
    const seen = new Set(rows.map((r) => r.item.path + r.item.file.size));
    for (const it of items) if (!seen.has(it.path + it.file.size)) rows.push({ item: it, on: true });
    if (autoCat) { autoCat = false; autoCategory(); }
    els.work.hidden = false;
    toast(`Added ${items.length} file${items.length > 1 ? "s" : ""}`);
    render();
  };
  els.files.onchange = () => { add(fromFileList(els.files.files!)); els.files.value = ""; };
  els.dir.onchange = () => { add(fromFileList(els.dir.files!)); els.dir.value = ""; };
  $("browse").onclick = () => els.files.click();
  $("add").onclick = () => els.files.click();
  $("folder").onclick = (e) => { e.stopPropagation(); els.dir.click(); };
  const zone = els.drop;
  zone.ondragenter = zone.ondragover = (e) => { e.preventDefault(); zone.classList.add("tm-over"); };
  zone.ondragleave = (e) => { if (!zone.contains(e.relatedTarget as Node)) zone.classList.remove("tm-over"); };
  zone.ondrop = async (e) => { e.preventDefault(); zone.classList.remove("tm-over"); if (e.dataTransfer) add(await fromDataTransfer(e.dataTransfer)); };
  $("clear").onclick = () => { if (busy) return; revoke(); rows = []; outputs = []; els.work.hidden = true; render(); };

  function autoCategory() {
    const n: Record<string, number> = {};
    for (const r of rows) { const c = KIND_CAT[classify(r.item.file)]; if (c) n[c] = (n[c] ?? 0) + 1; }
    const best = Object.entries(n).sort((a, b) => b[1] - a[1])[0]?.[0];
    if (best) { cat = best; tgt = undefined; }
  }

  // ---------- picker ----------
  const cats = CATEGORIES.filter((c) => c.id === "docs" || WEB_TARGETS.some((t) => t.category === c.id));
  function renderPicker() {
    if (!cat) cat = cats[0].id;
    const list = WEB_TARGETS.filter((t) => t.category === cat);
    if (!tgt || tgt.category !== cat || !list.includes(tgt)) tgt = list[0];
    els.cats.innerHTML = cats.map((c) => `<button type="button" role="tab" class="tm-pill" aria-selected="${c.id === cat}" data-c="${c.id}">${icon(CAT_ICON[c.id] ?? "doc")}${esc(c.label)}</button>`).join("");
    const on = els.cats.querySelector<HTMLElement>('[aria-selected="true"]');
    if (on) els.cats.scrollLeft = on.offsetLeft - els.cats.offsetLeft - 16; // keep the active pill visible on phones
    els.fmts.innerHTML = list.map((t) => `<button type="button" class="tm-chip tm-fmt" aria-pressed="${t === tgt}" data-t="${t.id}">${esc(t.label)}</button>`).join("");
    const hasQ = !!tgt && (!!tgt.ffmpeg || !!tgt.gif || !!tgt.quality) && !["wav", "flac"].includes(tgt.id);
    const hasS = !!tgt && ((tgt.category === "video" && tgt.id !== "gif") || ["jpg", "png", "webp"].includes(tgt.id));
    const group = (label: string, key: string, opts: { id: string; label: string }[], cur: string) =>
      `<div class="tm-opt" role="group" aria-label="${label}"><span class="tm-opt-l">${label}</span>${opts.map((o) => `<button type="button" class="tm-chip tm-sm" aria-pressed="${o.id === cur}" data-${key}="${o.id}">${esc(o.label)}</button>`).join("")}</div>`;
    els.opts.innerHTML = (hasQ ? group("Quality", "q", CATALOG.options.quality, quality) : "") + (hasS ? group("Size", "s", CATALOG.options.size, size) : "");
    els.about.innerHTML = cat === "docs"
      ? `Documents convert with LibreOffice, which only runs in the <a href="/desktop">desktop app</a>.`
      : esc(tgt?.id === "webm" ? "VP8 video with Opus audio. Open format, plays in every browser. (The desktop app makes VP9.)" : tgt?.about ?? "") + (cat === "resolve" ? ` In the browser: ProRes/DNxHD clips get their audio fixed; anything that needs re-encoding needs the <a href="/desktop">desktop app</a>.` : "");
  }
  root.addEventListener("click", (e) => {
    const b = (e.target as HTMLElement).closest<HTMLElement>("button");
    if (!b || busy) return;
    const d = b.dataset;
    if (d.c) { cat = d.c; tgt = undefined; autoCat = false; } else if (d.t) tgt = getTarget(d.t); else if (d.q) quality = d.q as Quality; else if (d.s) size = d.s; else return;
    outputs = [];
    render();
  });

  // ---------- files ----------
  const accepts = (r: Row) => !!tgt && tgt.accepts.includes(classify(r.item.file));
  let rowHtml: string[] = [];
  function renderFiles() {
    const byExt = new Map<string, Row[]>();
    for (const r of rows) { const x = extOf(r.item.path) || "file"; byExt.set(x, [...(byExt.get(x) ?? []), r]); }
    els.types.innerHTML = [...byExt].map(([x, rs]) => `<button type="button" class="tm-chip tm-sm" aria-pressed="${rs.every((r) => r.on)}" data-x="${esc(x)}">.${esc(x)} <b>${rs.length}</b></button>`).join("");
    const html = rows.map((r, i) => {
      const st = r.job?.status ?? (accepts(r) || !tgt ? "ready" : "skipped");
      const [label, cls, mark] = STATUS[st];
      const pct = st === "running" ? Math.round((r.job!.progress || 0) * 100) : -1;
      const msg = r.job?.message && r.job.status !== "done" ? r.job.message : "";
      const outs = r.job?.items[0] === r.item ? r.job.outputs : [];
      const link = outs.length === 1 ? `<a class="tm-dl" href="${r.url}" download="${esc(outs[0].name)}" aria-label="Download ${esc(outs[0].name)}">${icon("download", 16)}<span>${esc(outs[0].name)}</span></a>`
        : outs.length > 1 ? `<button type="button" class="tm-dl" data-j="${i}">${icon("download", 16)}<span>${outs.length} files (zip)</span></button>` : "";
      const desk = st === "desktop" || st === "toobig" ? ` <a href="/desktop">Get the desktop app</a>` : "";
      return `<li class="tm-row" data-st="${st}">
        <label class="tm-check"><input type="checkbox" data-i="${i}" ${r.on ? "checked" : ""} aria-label="Include ${esc(r.item.path)}"></label>
        <div class="tm-row-main"><span class="tm-name" title="${esc(r.item.path)}">${esc(r.item.path)}</span>
          <span class="tm-meta">${fmtSize(r.item.file.size)}${msg ? " · " + esc(msg) : ""}${desk}</span>
          ${pct >= 0 ? `<div class="tm-progress tm-thin"><i style="width:${pct}%"></i></div>` : ""}</div>
        <span class="tm-badge ${cls}">${mark ? icon(mark, 16) : ""}${label}${pct >= 0 ? ` <span class="tm-num">${pct}%</span>` : ""}</span>${link}</li>`;
    });
    // patch only changed rows: keeps focus, and lets a done row's shimmer play once
    const lis = els.list.children;
    if (lis.length !== html.length) els.list.innerHTML = html.join("");
    else html.forEach((h, i) => { if (h !== rowHtml[i]) lis[i].outerHTML = h; });
    rowHtml = html;
    rows.forEach((r, i) => { if (r.fresh) { r.fresh = false; lis[i].classList.add("tm-fresh"); } });
    els.count.textContent = rows.length ? `· ${rows.length}` : "";
  }
  els.types.onclick = (e) => {
    const x = (e.target as HTMLElement).closest<HTMLElement>("[data-x]")?.dataset.x;
    if (!x || busy) return;
    const rs = rows.filter((r) => (extOf(r.item.path) || "file") === x);
    const on = !rs.every((r) => r.on);
    rs.forEach((r) => (r.on = on));
    render();
  };
  els.list.onchange = (e) => {
    const i = (e.target as HTMLElement).dataset.i;
    if (i != null) { rows[+i].on = (e.target as HTMLInputElement).checked; render(); }
  };
  els.list.onclick = async (e) => {
    const j = (e.target as HTMLElement).closest<HTMLElement>("[data-j]")?.dataset.j;
    if (j == null) return;
    const job = rows[+j].job!;
    const stem = job.items[0].path.replace(/^.*\//, "").replace(/\.[^.]+$/, "");
    download(await zipOutputs(job.outputs), stem + ".zip");
  };

  // ---------- bar ----------
  const selected = () => rows.filter((r) => r.on && accepts(r));
  let t0 = 0, cur = 0, total = 0, current: Job | undefined, allBytes = 0, doneBytes = 0;
  const jobBytes = (j: Job) => j.items.reduce((s, i) => s + i.file.size, 0) || 1;
  function renderBar() {
    const sel = selected();
    const bytes = sel.reduce((s, r) => s + r.item.file.size, 0);
    els.convert.hidden = busy;
    els.convert.disabled = !sel.length || cat === "docs";
    els.stop.hidden = !busy;
    const outBytes = outputs.reduce((s, o) => s + o.blob.size, 0);
    els.zip.hidden = busy || outputs.length < 2 || outBytes > ZIP_LIMIT;
    els.save.hidden = busy || !outputs.length || !canSaveToFolder();
    els.progress.hidden = !busy;
    if (loadingEngine) els.status.textContent = loadingEngine;
    else if (busy) {
      // weighted by input bytes, so one big file among small ones doesn't wreck the ETA
      const frac = allBytes ? (doneBytes + (current ? current.progress * jobBytes(current) : 0)) / allBytes : 0;
      const el = (performance.now() - t0) / 1000;
      const eta = frac > 0.02 && el > 3 ? ` · ${fmtTime((el / frac) * (1 - frac))} left` : "";
      els.status.textContent = `File ${cur} of ${total} · ${Math.round(frac * 100)}%${eta}`;
      (els.progress.firstElementChild as HTMLElement).style.width = frac * 100 + "%";
    } else if (outputs.length) {
      els.status.textContent = `${outputs.length} file${outputs.length > 1 ? "s" : ""} ready · ${fmtSize(outBytes)}` + (outBytes > ZIP_LIMIT ? " · download them one by one" : "");
    } else els.status.textContent = sel.length ? `${sel.length} file${sel.length > 1 ? "s" : ""} · ${fmtSize(bytes)}` : cat === "docs" ? "Documents need the desktop app" : "Select files that fit this format";
  }

  // picker and type chips are rebuilt with innerHTML; put keyboard focus back on the same control
  const keepFocus = (fn: () => void) => {
    const a = document.activeElement as HTMLElement | null;
    const key = a && root.contains(a) ? Object.entries(a.dataset)[0] : undefined;
    fn();
    if (key && !a!.isConnected) root.querySelector<HTMLElement>(`[data-${key[0]}="${CSS.escape(key[1] ?? "")}"]`)?.focus({ preventScroll: true });
  };
  const render = () => keepFocus(() => { renderPicker(); renderFiles(); renderBar(); });
  const revoke = () => rows.forEach((r) => { if (r.url) URL.revokeObjectURL(r.url); r.url = undefined; });

  let frame = 0;
  const soon = () => { if (!frame) frame = requestAnimationFrame(() => { frame = 0; keepFocus(() => { renderFiles(); renderBar(); }); }); };

  els.convert.onclick = async () => {
    if (!tgt || busy) return;
    const sel = rows.filter((r) => r.on);
    if (!sel.length) return;
    revoke();
    rows.forEach((r) => { r.job = undefined; r.shone = false; });
    outputs = [];
    const jobs = planJobs(sel.map((r) => r.item), tgt);
    for (const j of jobs) for (const it of j.items) rows.find((r) => r.item === it)!.job = j;
    const todo = jobs.filter((j) => j.status === "queued");
    busy = true; t0 = performance.now(); cur = 0; total = todo.length;
    allBytes = todo.reduce((s, j) => s + jobBytes(j), 0); doneBytes = 0;
    root.classList.add("tm-busy");
    render();
    try {
      outputs = await runJobs(jobs, tgt.id, { quality, size }, {
        onJob: (j) => {
          if (j.status === "running" && current !== j) { if (current) doneBytes += jobBytes(current); current = j; cur++; }
          const r = rows.find((x) => x.item === j.items[0]);
          if (j.status === "done" && r && !r.url && j.outputs.length === 1) r.url = URL.createObjectURL(j.outputs[0].blob);
          if (j.status === "done" && r && !r.shone) r.fresh = r.shone = true; // shimmer once per run
          soon();
        },
        onEngineLoad: (r, t) => {
          loadingEngine = r >= t ? "" : `Loading the converter engine (32 MB, one time)… ${Math.round((r / t) * 100)}%`;
          soon();
        },
      });
    } finally {
      busy = false; loadingEngine = ""; current = undefined;
      root.classList.remove("tm-busy");
    }
    const failed = jobs.filter((j) => j.status === "error").length;
    if (jobs.some((j) => j.status === "cancelled")) toast(`Stopped${outputs.length ? ` · ${outputs.length} done` : ""}`);
    else toast(outputs.length ? `Converted ${outputs.length} file${outputs.length > 1 ? "s" : ""}${failed ? ` · ${failed} failed` : ""}` : "Nothing was converted");
    render();
  };
  els.stop.onclick = () => cancelAll();
  els.zip.onclick = async () => {
    els.status.textContent = "Packing the zip…";
    download(await zipOutputs(outputs), "transmute.zip");
    renderBar();
  };
  els.save.onclick = async () => {
    try { toast(`Saved ${await saveToFolder(outputs)} files`); }
    catch (e: any) { if (e?.name !== "AbortError") toast("Couldn't save: " + e.message); }
  };

  render();
}
