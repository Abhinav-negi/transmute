// PDF backend: pdf-lib for images->pdf and merge, pdfjs-dist for pdf->images.
import { PDFDocument } from "pdf-lib";
import { decode, toCanvas, canvasBlob } from "./image";
import { extOf } from "./catalog";

/** EXIF orientation of a JPEG (1 = upright or none). */
export function jpegOrientation(b: Uint8Array): number {
  const v = new DataView(b.buffer, b.byteOffset, b.byteLength);
  if (v.getUint16(0) !== 0xffd8) return 1;
  for (let o = 2; o + 4 < b.length;) {
    const m = v.getUint16(o), len = v.getUint16(o + 2);
    if (m === 0xffe1 && v.getUint32(o + 4) === 0x45786966) { // "Exif"
      const t = o + 10, le = v.getUint16(t) === 0x4949;
      const ifd = t + v.getUint32(t + 4, le);
      for (let i = 0, n = v.getUint16(ifd, le); i < n; i++) {
        const e = ifd + 2 + i * 12;
        if (v.getUint16(e, le) === 0x0112) return v.getUint16(e + 8, le);
      }
      return 1;
    }
    if ((m & 0xff00) !== 0xff00 || m === 0xffda) return 1;
    o += 2 + len;
  }
  return 1;
}

export async function imagesToPdf(files: File[]): Promise<Blob> {
  const doc = await PDFDocument.create();
  for (const f of files) {
    const bytes = new Uint8Array(await f.arrayBuffer());
    const ext = extOf(f.name);
    let img;
    if ((ext === "jpg" || ext === "jpeg" || f.type === "image/jpeg") && jpegOrientation(bytes) === 1) img = await doc.embedJpg(bytes);
    else if (ext === "png" || f.type === "image/png") img = await doc.embedPng(bytes);
    else { // anything else (or a rotated JPEG): decode upright, re-encode as JPEG on white
      const bmp = await decode(f);
      const jpg = await canvasBlob(toCanvas(bmp, 0, true), "image/jpeg", 0.92);
      bmp.close();
      img = await doc.embedJpg(new Uint8Array(await jpg.arrayBuffer()));
    }
    const w = img.width * 0.75, h = img.height * 0.75; // px -> pt at 96 dpi
    doc.addPage([w, h]).drawImage(img, { x: 0, y: 0, width: w, height: h });
  }
  return new Blob([(await doc.save()) as BlobPart], { type: "application/pdf" });
}

export async function mergePdf(files: File[]): Promise<Blob> {
  const doc = await PDFDocument.create();
  for (const f of files) {
    const src = await PDFDocument.load(await f.arrayBuffer());
    for (const p of await doc.copyPages(src, src.getPageIndices())) doc.addPage(p);
  }
  return new Blob([(await doc.save()) as BlobPart], { type: "application/pdf" });
}

let pdfjs: typeof import("pdfjs-dist") | null = null;
async function getPdfjs() {
  if (!pdfjs) {
    const [lib, worker] = await Promise.all([import("pdfjs-dist"), import("pdfjs-dist/build/pdf.worker.min.mjs?url")]);
    lib.GlobalWorkerOptions.workerSrc = worker.default;
    pdfjs = lib;
  }
  return pdfjs;
}

/** Render every page at ~2x. Calls onPage after each so callers can report progress. */
export async function pdfToImages(file: File, type: "image/png" | "image/jpeg",
  onPage?: (done: number, total: number) => void): Promise<Blob[]> {
  const lib = await getPdfjs();
  const task = lib.getDocument({ data: new Uint8Array(await file.arrayBuffer()) });
  const pdf = await task.promise;
  const out: Blob[] = [];
  try {
    for (let i = 1; i <= pdf.numPages; i++) {
      const page = await pdf.getPage(i);
      const viewport = page.getViewport({ scale: 2 });
      const canvas = document.createElement("canvas");
      canvas.width = Math.ceil(viewport.width);
      canvas.height = Math.ceil(viewport.height);
      if (type === "image/jpeg") { const g = canvas.getContext("2d")!; g.fillStyle = "#fff"; g.fillRect(0, 0, canvas.width, canvas.height); }
      await page.render({ canvas, viewport } as any).promise;
      out.push(await canvasBlob(canvas, type, type === "image/jpeg" ? 0.9 : undefined));
      page.cleanup();
      onPage?.(i, pdf.numPages);
    }
  } finally {
    await task.destroy();
  }
  return out;
}
