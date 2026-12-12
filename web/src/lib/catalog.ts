import catalog from "../../../catalog/formats.json";

export type Kind = "video" | "audio" | "image" | "pdf" | "doc" | "other";
export type Quality = "small" | "balanced" | "best";
export interface Target {
  id: string; category: string; label: string; ext: string; accepts: string[]; engine: string;
  platforms: string[]; about: string; shape?: string;
  ffmpeg?: Record<Quality, string[]>; gif?: Record<Quality, { fps: number; width: number }>;
  quality?: Record<Quality, number>;
}

export const CATALOG = catalog as any;
export const TARGETS: Target[] = CATALOG.targets;
export const WEB_TARGETS = TARGETS.filter((t) => t.platforms.includes("web"));
export const CATEGORIES: { id: string; label: string; color: string; blurb: string }[] = CATALOG.categories;
export const MAX_FILE_MB: number = CATALOG.web?.maxFileMB ?? 500;

export const target = (id: string) => TARGETS.find((t) => t.id === id);

/**
 * Web overrides of the catalog's ffmpeg args (single-thread wasm, see spike in the report):
 * libvpx-vp9 and stereo libopus trap in @ffmpeg/core 0.12.10, so WebM is VP8 + native opus; x264 presets are capped at
 * "veryfast" because medium/slow are 2-4x slower in wasm for little gain.
 */
export function webArgs(t: Target, q: Quality): string[] {
  if (t.id === "webm") {
    const crf = { small: "30", balanced: "12", best: "6" }[q], ab = { small: "96k", balanced: "128k", best: "192k" }[q];
    return ["-c:v", "libvpx", "-crf", crf, "-b:v", "4M", "-deadline", "realtime", "-cpu-used", "8", "-c:a", "opus", "-strict", "-2", "-b:a", ab];
  }
  let a = [...(t.ffmpeg?.[q] ?? [])];
  // libopus traps on stereo input in this wasm build; ffmpeg's native opus encoder works
  if (a.includes("libopus")) a = a.map((x) => (x === "libopus" ? "opus" : x)).concat("-strict", "-2");
  const i = a.indexOf("-preset");
  if (i >= 0 && ["medium", "slow", "slower", "veryslow"].includes(a[i + 1])) a[i + 1] = "veryfast";
  return a;
}

const EXT_KIND: Record<string, Kind> = { jpeg: "image", jfif: "image", heif: "image", tif: "image", ico: "image", aif: "audio", mpg: "video", mpeg: "video", ts: "video", mts: "video", m2ts: "video", mxf: "video", oga: "audio" };

export const extOf = (name: string) => (name.match(/\.([^.\/]+)$/)?.[1] ?? "").toLowerCase();

export function classify(file: { name: string; type?: string }): Kind {
  const ext = extOf(file.name);
  if (CATALOG.inputs[ext]) return CATALOG.inputs[ext].kind;
  if (EXT_KIND[ext]) return EXT_KIND[ext];
  if (CATALOG.docExts.includes("." + ext)) return "doc";
  const m = file.type ?? "";
  if (m === "application/pdf") return "pdf";
  for (const k of ["video", "audio", "image"] as const) if (m.startsWith(k + "/")) return k;
  return "other";
}

/** Targets in a category that accept at least one of the given kinds. */
export function targetsFor(category: string): Target[] {
  return WEB_TARGETS.filter((t) => t.category === category);
}
