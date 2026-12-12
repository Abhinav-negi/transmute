// The conversion pipeline shared by the UI and window.transmute. Heavy backends load on first use.
import { classify, target as getTarget, MAX_FILE_MB, type Quality, type Target, type Kind } from "./catalog";
import type { Item } from "./inputs";
import type { Output } from "./output";
import type { LoadProgress } from "./ffmpeg";

export type Status = "queued" | "running" | "done" | "error" | "desktop" | "toobig" | "skipped" | "cancelled";
export interface Job { id: number; items: Item[]; status: Status; progress: number; message?: string; outputs: Output[] }
export interface Opts { quality?: Quality; size?: string }
export interface Hooks {
  onJob?: (job: Job) => void;          // status/progress changed
  onEngineLoad?: LoadProgress;          // first-time ffmpeg download
}

const dirOf = (p: string) => (p.includes("/") ? p.slice(0, p.lastIndexOf("/") + 1) : "");
const stemOf = (p: string) => p.slice(p.lastIndexOf("/") + 1).replace(/\.[^.]+$/, "");

let cancelled = false;
let seq = 0;

/** Can this item go into this target at all, and if not, why? */
export function precheck(item: Item, t: Target): { status: Status; message?: string } | null {
  const kind: Kind = classify(item.file);
  if (kind === "doc") return { status: "desktop", message: "Documents need the desktop app" };
  if (!t.accepts.includes(kind)) return { status: "skipped", message: `Can't turn ${kind === "other" ? "this file" : (kind === "image" || kind === "audio" ? "an " : "a ") + kind} into ${t.label}` };
  // ProRes output is ~13x an H.264 input and lives in memory, so MOV gets a tighter cap
  const cap = t.id === "mov" ? MAX_FILE_MB / 8 : MAX_FILE_MB;
  if (item.file.size > cap * 1e6) return { status: "toobig", message: "Too big for the browser, use the desktop app" };
  return null;
}

/** Group items into jobs according to the target's shape. */
export function planJobs(items: Item[], t: Target): Job[] {
  const jobs: Job[] = [];
  const mk = (its: Item[], s: Partial<Job> = {}): Job => ({ id: ++seq, items: its, status: "queued", progress: 0, outputs: [], ...s });
  const ok: Item[] = [];
  for (const it of items) {
    const bad = precheck(it, t);
    if (bad) jobs.push(mk([it], bad)); else ok.push(it);
  }
  if (t.shape === "many-to-one") {
    const groups = new Map<string, Item[]>();
    for (const it of ok) groups.set(dirOf(it.path), [...(groups.get(dirOf(it.path)) ?? []), it]);
    for (const g of groups.values()) jobs.push(mk(g));
  } else for (const it of ok) jobs.push(mk([it]));
  return jobs;
}

function outName(job: Job, t: Target, ext = t.ext): string {
  const first = job.items[0].path;
  if (t.shape === "many-to-one") {
    const dir = dirOf(first);
    return dir ? dir.slice(0, -1) + ext : stemOf(first) + ext; // "Trip/Day1/" -> "Trip/Day1.pdf"
  }
  return dirOf(first) + stemOf(first) + ext;
}

async function runJob(job: Job, t: Target, o: Required<Opts>, hooks: Hooks): Promise<Output[]> {
  const set = (p: number) => { job.progress = Math.min(1, Math.max(job.progress, p)); hooks.onJob?.(job); };
  const one = (blob: Blob, path: string): Output => ({ name: path.slice(path.lastIndexOf("/") + 1), path, blob });
  const file = job.items[0].file;

  if (t.engine === "image") {
    const { convertImage } = await import("./image");
    return [one(await convertImage(file, t, o.quality, o.size), outName(job, t))];
  }
  if (t.engine === "pdf") {
    const pdf = await import("./pdf");
    const files = job.items.map((i) => i.file);
    if (t.id === "images-to-pdf") return [one(await pdf.imagesToPdf(files), outName(job, t))];
    if (t.id === "merge-pdf") return [one(await pdf.mergePdf(files), outName(job, t))];
    const type = t.ext === ".png" ? "image/png" : "image/jpeg";
    const pages = await pdf.pdfToImages(file, type, (d, n) => set(d / n));
    const dir = dirOf(job.items[0].path) + stemOf(job.items[0].path) + "/";
    return pages.map((b, i) => one(b, `${dir}page-${String(i + 1).padStart(3, "0")}${t.ext}`));
  }
  const media = await import("./media");
  const plan = t.engine === "resolve" ? await media.planResolve(file, hooks.onEngineLoad) : media.planMedia(t, o.quality, o.size);
  const blob = await media.runMedia(file, plan, set, hooks.onEngineLoad);
  return [one(blob, outName(job, t, plan.ext))];
}

/** Run jobs in order. Mutates and reports each job; returns every output. */
export async function runJobs(jobs: Job[], targetId: string, opts: Opts = {}, hooks: Hooks = {}): Promise<Output[]> {
  const t = getTarget(targetId);
  if (!t) throw new Error("Unknown target " + targetId);
  const o = { quality: opts.quality ?? "balanced", size: opts.size ?? "original" } as Required<Opts>;
  cancelled = false;
  const outs: Output[] = [];
  const taken = new Set<string>();
  for (const job of jobs) {
    if (job.status !== "queued") continue;
    if (cancelled) { job.status = "cancelled"; hooks.onJob?.(job); continue; }
    job.status = "running"; job.progress = 0; hooks.onJob?.(job);
    try {
      job.outputs = await runJob(job, t, o, hooks);
      for (const out of job.outputs) { // never let two outputs share a path
        let p = out.path, n = 2;
        while (taken.has(p)) p = out.path.replace(/(\.[^./]+)?$/, ` (${n++})$1`);
        taken.add(p); out.path = p; out.name = p.slice(p.lastIndexOf("/") + 1);
      }
      outs.push(...job.outputs);
      job.status = "done"; job.progress = 1;
    } catch (e: any) {
      if (cancelled) job.status = "cancelled";
      else if (e?.name === "NeedsDesktop") { job.status = "desktop"; job.message = e.message; }
      else { job.status = "error"; job.message = String(e?.message ?? e).slice(0, 200); }
    }
    hooks.onJob?.(job);
  }
  return outs;
}

/** Stop the current batch: kills ffmpeg mid-file; image/pdf work stops after the current file. */
export async function cancelAll() {
  cancelled = true;
  const { cancelFFmpeg } = await import("./ffmpeg");
  cancelFFmpeg();
}

/** Headless pipeline for tests: window.transmute.convertFiles. */
export async function convertFiles(files: (File | Item)[], targetId: string, opts: Opts = {}): Promise<Output[]> {
  const t = getTarget(targetId);
  if (!t) throw new Error("Unknown target " + targetId);
  // a plain File uses its webkitRelativePath (folder pick) or name; pass { file, path } to test folders
  const items = files.map((f) => (f instanceof File ? { file: f, path: (f as any).webkitRelativePath || f.name } : f));
  const jobs = planJobs(items, t);
  const outs = await runJobs(jobs, targetId, opts);
  const bad = jobs.filter((j) => j.status !== "done");
  if (bad.length) console.warn("transmute:", bad.map((j) => `${j.items[0].path}: ${j.status} ${j.message ?? ""}`));
  if (!outs.length && bad.length) throw new Error(bad.map((j) => `${j.items[0].path}: ${j.status} ${j.message ?? ""}`).join("; "));
  return outs.map(({ name, path, blob }) => ({ name, path, blob }));
}
