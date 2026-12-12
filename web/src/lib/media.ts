// ffmpeg-backed jobs: video/audio targets and the web subset of "Resolve-ready".
import type { Quality, Target } from "./catalog";
import { webArgs } from "./catalog";
import { run, type LoadProgress } from "./ffmpeg";

/** Thrown when a file needs the desktop app (shown as a status, not an error). */
export class NeedsDesktop extends Error { name = "NeedsDesktop"; }

const even = (e: string) => `trunc(${e}/2)*2`;
/** Cap the short side at `s` px (0 = keep), always with even dimensions for yuv420p encoders. */
function scaleFilter(s: number): string {
  if (!s) return `scale=${even("iw")}:${even("ih")}`;
  return `scale='if(lt(iw,ih),${even(`min(iw,${s})`)},-2)':'if(lt(iw,ih),-2,${even(`min(ih,${s})`)})'`;
}

export interface MediaPlan { args: (inPath: string, out: string) => string[]; ext: string }

export function planMedia(t: Target, q: Quality, size: string): MediaPlan {
  const pre = (p: string) => ["-hide_banner", "-y", "-i", p];
  if (t.id === "gif") {
    const g = t.gif![q];
    const vf = `fps=${g.fps},scale='min(${g.width},iw)':-2:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse`;
    return { ext: t.ext, args: (p, o) => [...pre(p), "-vf", vf, "-loop", "0", o] };
  }
  const a = webArgs(t, q);
  const video = t.category === "video";
  const vf = video ? ["-vf", scaleFilter(Number(size) || 0)] : [];
  // first video + all audio for video targets; prores/mov keeps audio as PCM per catalog args
  const map = video ? ["-map", "0:V:0?", "-map", "0:a?"] : ["-map", "0:a:0"];
  return { ext: t.ext, args: (p, o) => [...pre(p), ...map, ...vf, ...a, o] };
}

interface Probe { video?: string; audio: string[] }
export function parseProbe(log: string[]): Probe {
  const p: Probe = { audio: [] };
  for (const l of log) {
    const m = l.match(/Stream #\d+:\d+.*?: (Video|Audio): ([\w-]+)/);
    if (!m) continue;
    if (m[1] === "Video" && !p.video && !/attached pic/.test(l)) p.video = m[2];
    if (m[1] === "Audio") p.audio.push(m[2]);
  }
  return p;
}

const INTRA = ["prores", "dnxhd", "cfhd"]; // dnxhr reports as dnxhd
const isPcm = (c: string) => c.startsWith("pcm_");

export async function probe(file: File, onLoad?: LoadProgress): Promise<Probe> {
  const r = await run(file, (p) => ["-hide_banner", "-i", p], null, undefined, onLoad);
  return parseProbe(r.log);
}

/** Decide the web Resolve job for a file, or throw NeedsDesktop. */
export async function planResolve(file: File, onLoad?: LoadProgress): Promise<MediaPlan> {
  const p = await probe(file, onLoad);
  if (p.video) {
    if (!INTRA.includes(p.video)) throw new NeedsDesktop(`${p.video.toUpperCase()} video must be re-encoded to DNxHR`);
    return {
      ext: ".mov",
      args: (i, o) => ["-hide_banner", "-y", "-i", i, "-map", "0:V:0", "-map", "0:a?", "-map_metadata", "0",
        "-c:v", "copy", ...(p.audio.length && p.audio.every(isPcm) ? ["-c:a", "copy"] : ["-c:a", "pcm_s24le"]), o],
    };
  }
  if (p.audio.length) return { ext: ".wav", args: (i, o) => ["-hide_banner", "-y", "-i", i, "-map", "0:a:0", "-c:a", "pcm_s24le", "-rf64", "auto", o] };
  throw new NeedsDesktop("No video or audio stream the browser can handle");
}

const MIME: Record<string, string> = { ".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime", ".mkv": "video/x-matroska",
  ".gif": "image/gif", ".mp3": "audio/mpeg", ".wav": "audio/wav", ".flac": "audio/flac", ".m4a": "audio/mp4", ".ogg": "audio/ogg", ".opus": "audio/ogg" };

export async function runMedia(file: File, plan: MediaPlan, onProgress?: (p: number) => void, onLoad?: LoadProgress): Promise<Blob> {
  const out = "/out" + plan.ext;
  const r = await run(file, (p) => plan.args(p, out), out, onProgress, onLoad);
  if (r.code !== 0 || !r.data?.length) {
    const why = r.log.filter((l) => /error|invalid|not found|unsupported|could not|matches no streams/i.test(l)).slice(-2).join(" · ");
    throw new Error(why || `ffmpeg failed (code ${r.code})`);
  }
  return new Blob([r.data as BlobPart], { type: MIME[plan.ext] ?? "application/octet-stream" });
}
