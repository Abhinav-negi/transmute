// One lazily-loaded ffmpeg.wasm instance. Inputs are mounted read-only via WORKERFS (not copied
// into the wasm heap); only the output lives in MEMFS, and it is deleted after each job.
import { FFmpeg, FFFSType } from "@ffmpeg/ffmpeg";

const base = () => new URL("/ffmpeg/", location.href).href;
const WASM_BYTES = 32232419; // size of ffmpeg-core.wasm 0.12.10, for progress when the length is unknown
let ff: FFmpeg | null = null;
let loading: Promise<FFmpeg> | null = null;
let wasmBlobURL: string | null = null; // kept so a re-create after cancel does not re-download 32 MB
let logSink: ((line: string) => void) | null = null;
let progSink: ((p: number) => void) | null = null;
let seq = 0;
let epoch = 0; // bumped by cancel, so a job waiting on load knows it was stopped

export type LoadProgress = (received: number, total: number) => void;

/** Fetch with progress. Tolerates a compressed Content-Length (which @ffmpeg/util's helper does not). */
async function fetchBlobURL(url: string, type: string, onLoad?: LoadProgress): Promise<string> {
  const res = await fetch(url);
  if (!res.ok || !res.body) throw new Error(`Could not load the converter engine (${res.status})`);
  const reader = res.body.getReader();
  const chunks: Uint8Array[] = [];
  let got = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    chunks.push(value);
    got += value.length;
    onLoad?.(Math.min(got, WASM_BYTES - 1), WASM_BYTES);
  }
  onLoad?.(WASM_BYTES, WASM_BYTES);
  return URL.createObjectURL(new Blob(chunks as BlobPart[], { type }));
}

export async function getFFmpeg(onLoad?: LoadProgress): Promise<FFmpeg> {
  if (ff) return ff;
  if (!loading) loading = (async () => {
    wasmBlobURL ??= await fetchBlobURL(base() + "ffmpeg-core.wasm", "application/wasm", onLoad);
    const inst = new FFmpeg();
    inst.on("log", ({ message }) => logSink?.(message));
    inst.on("progress", ({ progress }) => progSink?.(progress));
    await inst.load({ classWorkerURL: base() + "worker.js", coreURL: base() + "ffmpeg-core.js", wasmURL: wasmBlobURL });
    ff = inst;
    return inst;
  })().finally(() => { loading = null; });
  return loading;
}

/** Kill the running job. The next call to getFFmpeg() makes a fresh instance. */
export function cancelFFmpeg() {
  epoch++;
  if (ff) { ff.terminate(); ff = null; }
}

async function ready(onLoad?: LoadProgress): Promise<FFmpeg> {
  const e = epoch;
  const f = await getFFmpeg(onLoad);
  if (e !== epoch) throw new Error("Stopped");
  return f;
}

/** exec, but a wasm trap (e.g. "memory access out of bounds") poisons the instance: drop it. */
async function exec(f: FFmpeg, args: string[]): Promise<number> {
  try { return await f.exec(args); }
  catch (e) { if (ff === f) { f.terminate(); ff = null; } throw e; }
}

export interface RunResult { code: number; log: string[]; data?: Uint8Array }

/**
 * Run ffmpeg with `file` mounted as the input. `args(inPath)` builds the full arg list, which
 * must write to `outName` (or nowhere, for probing). Returns the output bytes if any.
 */
export async function run(file: File, args: (inPath: string) => string[], outName: string | null,
  onProgress?: (p: number) => void, onLoad?: LoadProgress): Promise<RunResult> {
  const f = await ready(onLoad);
  const dir = `/in${++seq}`;
  const log: string[] = [];
  logSink = (l) => { log.push(l); if (log.length > 4000) log.splice(0, 1000); };
  progSink = (p) => { if (p >= 0 && p <= 1) onProgress?.(p); };
  // fixed name: real file names with odd characters never reach ffmpeg's arg parser
  const ext = (file.name.match(/\.([A-Za-z0-9]{1,5})$/)?.[1] ?? "bin").toLowerCase();
  const named = new File([file], "in." + ext, { type: file.type });
  await f.createDir(dir);
  await f.mount(FFFSType.WORKERFS, { files: [named] }, dir);
  try {
    const code = await exec(f, args(`${dir}/${named.name}`));
    let data: Uint8Array | undefined;
    if (outName) {
      try { data = (await f.readFile(outName)) as Uint8Array; } catch { /* no output written */ }
      try { await f.deleteFile(outName); } catch { /* already gone */ }
    }
    return { code, log, data };
  } finally {
    logSink = progSink = null;
    if (ff === f) try { await f.unmount(dir); await f.deleteDir(dir); } catch { /* ignore */ }
  }
}

/** Write raw bytes, run, read output. For small intermediates (e.g. PNG -> TIFF/ICO). */
export async function runBytes(name: string, bytes: Uint8Array, args: string[], outName: string): Promise<Uint8Array> {
  const f = await ready();
  await f.writeFile(name, bytes);
  try {
    const code = await exec(f, args);
    if (code !== 0) throw new Error("ffmpeg exited with " + code);
    return (await f.readFile(outName)) as Uint8Array;
  } finally {
    if (ff === f) for (const p of [name, outName]) try { await f.deleteFile(p); } catch { /* ignore */ }
  }
}
