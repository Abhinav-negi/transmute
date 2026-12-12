// Run manually: `node scripts/make-images.mjs [path/to/@fontsource/instrument-sans]`. Writes og.png, icons and favicon into public/; commit the outputs.
// resvg needs static TTFs: get the woffs with `npm pack @fontsource/instrument-sans` (not a dependency) and pass the unpacked package dir.
import { readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { fileURLToPath } from "node:url";
import { join } from "node:path";
import { inflateSync } from "node:zlib";
import { Resvg } from "@resvg/resvg-js";

const root = fileURLToPath(new URL("..", import.meta.url));
const pub = join(root, "public");
// Usage: npm pack @fontsource/instrument-sans && tar xf fontsource-instrument-sans-*.tgz && node scripts/make-images.mjs package
const fontPkg = process.argv[2]; if (!fontPkg) { console.error("usage: node scripts/make-images.mjs <unpacked @fontsource/instrument-sans dir>"); process.exit(1); }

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
const fontFiles = [400, 500, 600].map((w) => {
  const p = join(tmpdir(), `instrument-sans-${w}.ttf`);
  writeFileSync(p, woffToTtf(readFileSync(join(fontPkg, `files/instrument-sans-latin-${w}-normal.woff`))));
  return p;
});
const png = (svg, width) =>
  new Resvg(svg, { fitTo: { mode: "width", value: width }, font: { fontFiles, loadSystemFonts: false, defaultFontFamily: "Instrument Sans" } }).render().asPng();

// The static woffs name each weight as its own family ("Instrument Sans Medium"), so pick weights by family name.
const medium = 'font-family="Instrument Sans Medium"', semibold = 'font-family="Instrument Sans SemiBold"';

// Palette (tokens.css). resvg has no CSS vars or conic gradients, so hex literals and a linear fringe.
const ink = "#1E2A38", ink2 = "#526173", sky = "#F3F7FB", haze = "#E7EEF5";
const fringe = (id) => `<linearGradient id="${id}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#6FD9BC"/><stop offset=".5" stop-color="#F29BBB"/><stop offset="1" stop-color="#7B6CF0"/></linearGradient>`;

// Brand mark on a 24 grid: ink cloud tile, white droplet, 2px fringe arc on its lower-right edge.
const glyph = (id) =>
  `<path d="M12 5.25c-2.6 3-4.75 5.9-4.75 8.5a4.75 4.75 0 0 0 9.5 0c0-2.6-2.15-5.5-4.75-8.5z" fill="#fff"/>` +
  `<path d="M17.9 14.2a5.9 5.9 0 0 1-5.4 5.4" fill="none" stroke="url(#${id})" stroke-width="2" stroke-linecap="round"/>`;
const mark = (id) => `<defs>${fringe(id)}</defs><rect width="24" height="24" rx="8" fill="${ink}"/>${glyph(id)}`;
writeFileSync(join(pub, "favicon.svg"), `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">${mark("f")}</svg>\n`);

// App icons: full-bleed ink, glyph in the middle 60% so it also works as maskable.
const icon = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><defs>${fringe("f")}</defs><rect width="100" height="100" fill="${ink}"/><g transform="translate(22 20) scale(2.4)">${glyph("f")}</g></svg>`;
writeFileSync(join(pub, "icon-192.png"), png(icon, 192));
writeFileSync(join(pub, "icon-512.png"), png(icon, 512));
writeFileSync(join(pub, "apple-touch-icon.png"), png(icon, 180));

// Open Graph card, 1200x630: the cloud world, the headline, the wordmark.
const blob = (lobes, fill, dy = 0) =>
  `<g fill="${fill}" transform="translate(0 ${dy})">${lobes.map(([x, y, r]) => `<circle cx="${x}" cy="${y}" r="${r}"/>`).join("")}<rect x="${lobes[0][0] - 40}" y="${lobes[0][1]}" width="${lobes.at(-1)[0] - lobes[0][0] + 80}" height="${lobes[0][2]}" rx="${lobes[0][2] / 2}"/></g>`;
const cloud = (lobes, tint) => `${blob(lobes, "#DCE5EF", 28)}${tint ?? ""}${blob(lobes, "#fff")}`;
const a = [[760, 120, 110], [890, 70, 140], [1050, 100, 120], [1180, 150, 90]];
const b = [[-20, 560, 110], [120, 520, 130], [270, 560, 100]];
const c = [[820, 520, 90], [950, 480, 120], [1090, 520, 100], [1220, 560, 80]];
const og = `<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">
<defs>${fringe("g")}<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${haze}"/><stop offset=".7" stop-color="${sky}"/></linearGradient>
<filter id="blur" x="-20%" y="-40%" width="140%" height="180%"><feGaussianBlur stdDeviation="18"/></filter></defs>
<rect width="1200" height="630" fill="url(#bg)"/>
<g filter="url(#blur)">${cloud(a)}${cloud(b)}${cloud(c, `<ellipse cx="1170" cy="500" rx="80" ry="110" fill="url(#g)" opacity=".24"/>`)}</g>
<g transform="translate(88 80) scale(2)">${mark("g")}</g>
<text x="152" y="117" ${semibold} font-size="36" letter-spacing="-.36" fill="${ink}">Transmute</text>
<text ${medium} font-size="80" letter-spacing="-2.4" fill="${ink}"><tspan x="84" y="300">Change any file into</tspan><tspan x="84" y="392">the one you need.</tspan></text>
<text x="88" y="468" font-size="30" fill="${ink2}">Free and private. It runs in your browser, so nothing is uploaded.</text>
</svg>`;
writeFileSync(join(pub, "og.png"), png(og, 1200));
console.log("wrote og.png, icons, favicon.svg");
