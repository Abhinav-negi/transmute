// Image backend: decode (browser, heic-to, or ffmpeg fallback) -> canvas -> encode.
import type { Quality, Target } from "./catalog";
import { extOf } from "./catalog";
import { runBytes } from "./ffmpeg";

const HEIC = ["heic", "heif"];

/** Decode any image to an upright ImageBitmap. */
export async function decode(file: Blob & { name?: string }): Promise<ImageBitmap> {
  const ext = extOf(file.name ?? "");
  if (HEIC.includes(ext) || /image\/hei[cf]/.test(file.type)) {
    const { heicTo } = await import("heic-to");
    return heicTo({ blob: file, type: "bitmap", options: { imageOrientation: "from-image" } });
  }
  try {
    return await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    // e.g. TIFF in Chromium/Firefox: let ffmpeg decode it to PNG first
    const name = "in." + (/^[a-z0-9]{1,5}$/.test(ext) ? ext : "img");
    const png = await runBytes(name, new Uint8Array(await file.arrayBuffer()),
      ["-hide_banner", "-y", "-i", name, "-frames:v", "1", "out.png"], "out.png");
    return createImageBitmap(new Blob([png as BlobPart], { type: "image/png" }));
  }
}

/** Draw onto a canvas, long side capped at `maxSide` (0 = original), optionally on white. */
export function toCanvas(bmp: ImageBitmap, maxSide = 0, white = false): HTMLCanvasElement {
  const s = maxSide && Math.max(bmp.width, bmp.height) > maxSide ? maxSide / Math.max(bmp.width, bmp.height) : 1;
  const c = document.createElement("canvas");
  c.width = Math.max(1, Math.round(bmp.width * s));
  c.height = Math.max(1, Math.round(bmp.height * s));
  const g = c.getContext("2d")!;
  if (white) { g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); }
  g.imageSmoothingQuality = "high";
  g.drawImage(bmp, 0, 0, c.width, c.height);
  return c;
}

export const canvasBlob = (c: HTMLCanvasElement, type: string, q?: number) =>
  new Promise<Blob>((res, rej) => c.toBlob((b) => (b ? res(b) : rej(new Error("Could not encode " + type))), type, q));

export async function convertImage(file: File, t: Target, q: Quality, size: string): Promise<Blob> {
  const bmp = await decode(file);
  try {
    const cap = t.id === "ico" ? 256 : Number(size) || 0; // size option = long-side cap in px
    const white = t.id === "jpg" || t.id === "bmp";
    const c = toCanvas(bmp, cap, white);
    const quality = t.quality ? t.quality[q] / 100 : undefined;
    if (t.id === "jpg") return canvasBlob(c, "image/jpeg", quality);
    if (t.id === "webp") return canvasBlob(c, "image/webp", quality);
    const png = await canvasBlob(c, "image/png");
    if (t.id === "png") return png;
    // tiff / bmp / ico: encode the PNG with ffmpeg.wasm
    const out = "out" + t.ext;
    const extra = t.id === "bmp" ? ["-pix_fmt", "bgr24"] : [];
    const bytes = await runBytes("in.png", new Uint8Array(await png.arrayBuffer()), ["-hide_banner", "-y", "-i", "in.png", ...extra, out], out);
    const mime = { tiff: "image/tiff", bmp: "image/bmp", ico: "image/x-icon" }[t.id] ?? "application/octet-stream";
    return new Blob([bytes as BlobPart], { type: mime });
  } finally {
    bmp.close();
  }
}
