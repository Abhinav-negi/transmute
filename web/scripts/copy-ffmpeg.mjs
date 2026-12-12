// Copies ffmpeg.wasm core + the @ffmpeg/ffmpeg worker into public/ffmpeg/ so they are served same-origin (no CDN).
import { copyFileSync, mkdirSync, existsSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const out = join(root, "public", "ffmpeg");
mkdirSync(out, { recursive: true });
const files = [
  ["@ffmpeg/core/dist/esm/ffmpeg-core.js", "ffmpeg-core.js"],
  ["@ffmpeg/core/dist/esm/ffmpeg-core.wasm", "ffmpeg-core.wasm"],
  // the worker is loaded via classWorkerURL so Vite's dep optimizer can't break its relative URL
  ["@ffmpeg/ffmpeg/dist/esm/worker.js", "worker.js"],
  ["@ffmpeg/ffmpeg/dist/esm/const.js", "const.js"],
  ["@ffmpeg/ffmpeg/dist/esm/errors.js", "errors.js"],
];
for (const [src, name] of files) {
  const from = join(root, "node_modules", src), to = join(out, name);
  if (existsSync(to) && statSync(to).size === statSync(from).size) continue;
  copyFileSync(from, to);
}
console.log("copy-ffmpeg: public/ffmpeg ready");
