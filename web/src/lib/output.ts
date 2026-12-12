// Getting results out: zip (store-only), save-to-folder (Chromium), single downloads.
export interface Output { name: string; path: string; blob: Blob }

export const ZIP_LIMIT = 1.5e9; // above this, offer per-file downloads instead of one zip

/** Store-only zip, streamed so blobs are read one at a time. */
export async function zipOutputs(outs: Output[]): Promise<Blob> {
  const { Zip, ZipPassThrough } = await import("fflate");
  const parts: BlobPart[] = [];
  let fail: Error | null = null;
  const zip = new Zip((err, chunk) => { if (err) fail = err; else parts.push(chunk as BlobPart); });
  for (const o of outs) {
    const entry = new ZipPassThrough(o.path);
    zip.add(entry);
    const reader = o.blob.stream().getReader();
    for (;;) {
      const { done, value } = await reader.read();
      if (done) { entry.push(new Uint8Array(0), true); break; }
      entry.push(value);
    }
  }
  zip.end();
  if (fail) throw fail;
  return new Blob(parts, { type: "application/zip" });
}

export const canSaveToFolder = () => typeof (window as any).showDirectoryPicker === "function";

/** Write outputs into a user-picked folder, recreating subfolders. */
export async function saveToFolder(outs: Output[]): Promise<number> {
  const root = await (window as any).showDirectoryPicker({ mode: "readwrite" });
  let n = 0;
  for (const o of outs) {
    const parts = o.path.split("/").filter(Boolean);
    let name = parts.pop()!;
    let dir = root;
    for (const p of parts) dir = await dir.getDirectoryHandle(p, { create: true });
    // never overwrite (the user may pick the folder their originals live in)
    for (let i = 2; await dir.getFileHandle(name).then(() => true, () => false); i++)
      name = name.replace(/( \(\d+\))?(\.[^.]+)?$/, ` (${i})$2`);
    const fh = await dir.getFileHandle(name, { create: true });
    const w = await fh.createWritable();
    await w.write(o.blob);
    await w.close();
    n++;
  }
  return n;
}

export function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
