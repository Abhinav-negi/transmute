// Run manually: `node scripts/make-images.mjs`. Writes og.png, icons, favicon and Notionists art into public/; commit the outputs.
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { fileURLToPath } from "node:url";
import { join } from "node:path";
import { inflateSync } from "node:zlib";
import { Resvg } from "@resvg/resvg-js";
import { createAvatar } from "@dicebear/core";
import { notionists } from "@dicebear/collection";

const root = fileURLToPath(new URL("..", import.meta.url));
const pub = join(root, "public");
const catalog = JSON.parse(readFileSync(join(root, "../catalog/formats.json"), "utf8"));
mkdirSync(join(pub, "art"), { recursive: true });

// resvg can't read WOFF/WOFF2, so unpack the fontsource WOFF (zlib per table) into a plain TTF.
function woffToTtf(woff) {
  const n = woff.readUInt16BE(12);
  const tables = [];
  for (let i = 0; i < n; i++) {
    const e = 44 + i * 20;
    const [off, comp, orig] = [woff.readUInt32BE(e + 4), woff.readUInt32BE(e + 8), woff.readUInt32BE(e + 12)];
    const raw = woff.subarray(off, off + comp);
    tables.push({ tag: woff.subarray(e, e + 4), sum: woff.readUInt32BE(e + 16), data: comp < orig ? inflateSync(raw) : raw });
  }
  const pad = (x) => (x + 3) & ~3;
  let size = 12 + n * 16;
  for (const t of tables) size += pad(t.data.length);
  const out = Buffer.alloc(size);
  const es = Math.floor(Math.log2(n)), sr = 2 ** es * 16;
  woff.copy(out, 0, 4, 8); // flavor
  out.writeUInt16BE(n, 4); out.writeUInt16BE(sr, 6); out.writeUInt16BE(es, 8); out.writeUInt16BE(n * 16 - sr, 10);
  let at = 12 + n * 16;
  tables.forEach((t, i) => {
    const r = 12 + i * 16;
    t.tag.copy(out, r); out.writeUInt32BE(t.sum, r + 4); out.writeUInt32BE(at, r + 8); out.writeUInt32BE(t.data.length, r + 12);
    t.data.copy(out, at); at += pad(t.data.length);
  });
  return out;
}
const fontFiles = [400, 700].map((w) => {
  const p = join(tmpdir(), `josefin-${w}.ttf`);
  writeFileSync(p, woffToTtf(readFileSync(join(root, `node_modules/@fontsource/josefin-sans/files/josefin-sans-latin-${w}-normal.woff`))));
  return p;
});
const png = (svg, width) =>
  new Resvg(svg, { fitTo: { mode: "width", value: width }, font: { fontFiles, loadSystemFonts: false, defaultFontFamily: "Josefin Sans" } }).render().asPng();

// Notionists by Zoish, CC0 1.0. Same pastel backgrounds as Digital Campus.
const pastel = ["eef0ff", "fde7d9", "e6f7f1", "f3e8ff"];
const cast = ["Riya", "Kabir", "Meera", "Felix", "Zoe", "Arjun"];
const avatar = (seed, i) => createAvatar(notionists, { seed, backgroundColor: [pastel[i % pastel.length]], radius: 50 }).toString();
cast.forEach((s, i) => writeFileSync(join(pub, `art/cast-${i + 1}.svg`), avatar(s, i)));
writeFileSync(join(pub, "art/lost.svg"), avatar("Lost", 1));
writeFileSync(join(pub, "art/desk.svg"), avatar("Desk", 2));

// Brand mark: indigo rounded square, orange dot at its top-right.
const mark = (x, y, s) =>
  `<rect x="${x}" y="${y}" width="${s}" height="${s}" rx="${s / 3}" fill="#4F46E5"/><circle cx="${x + s + s / 8 - s / 6}" cy="${y - s / 8 + s / 6}" r="${s / 6}" fill="#F97316"/>`;
writeFileSync(join(pub, "favicon.svg"), `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">${mark(2, 6, 24)}</svg>\n`);
// Full-bleed background with the mark in the middle 60%, so the icon also works as maskable.
const icon = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect width="100" height="100" fill="#F7F7FF"/>${mark(26, 30, 44)}</svg>`;
writeFileSync(join(pub, "icon-192.png"), png(icon, 192));
writeFileSync(join(pub, "icon-512.png"), png(icon, 512));
writeFileSync(join(pub, "apple-touch-icon.png"), png(icon, 180));

// Open Graph card, 1200x630.
const b64 = (s) => `data:image/svg+xml;base64,${Buffer.from(s).toString("base64")}`;
const cats = catalog.categories;
let dx = 96; // labels advance by an estimated width (~13px per char at 24px)
const dots = cats
  .map((c) => { const g = `<circle cx="${dx}" cy="540" r="10" fill="${c.color}"/><text x="${dx + 20}" y="548" font-size="24" fill="#3F3F46">${c.label}</text>`; dx += 20 + c.label.length * 13 + 44; return g; })
  .join("");
const og = `<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1200" height="630" viewBox="0 0 1200 630">
<rect width="1200" height="630" fill="#F7F7FF"/>
<circle cx="1080" cy="90" r="220" fill="#EEF0FF"/>
${mark(88, 84, 44)}
<text x="152" y="118" font-size="40" font-weight="700" fill="#18181B">Transmute</text>
<text font-size="76" font-weight="700" fill="#18181B" letter-spacing="-1"><tspan x="88" y="270">Turn any file into</tspan><tspan x="88" y="356">the file <tspan fill="#4F46E5">you need.</tspan></tspan></text>
<text x="88" y="430" font-size="30" fill="#71717A">Free, private, in your browser. Nothing is uploaded.</text>
${dots}
<image x="930" y="200" width="150" height="150" xlink:href="${b64(avatar(cast[3], 3))}"/>
<image x="1010" y="330" width="130" height="130" xlink:href="${b64(avatar(cast[2], 2))}"/>
<image x="880" y="340" width="110" height="110" xlink:href="${b64(avatar(cast[1], 1))}"/>
</svg>`;
writeFileSync(join(pub, "og.png"), png(og, 1200));
console.log("wrote og.png, icons, favicon.svg, art/*.svg");
