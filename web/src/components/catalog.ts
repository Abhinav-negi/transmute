// Site-side view of the shared catalog. Everything is derived at build time; never hardcode slugs.
import catalog from "../../../catalog/formats.json";

type Any = Record<string, any>;
export const cat = catalog as Any;
export const categories: Any[] = cat.categories;
export const targets: Any[] = cat.targets;
export const inputs: Record<string, Any> = cat.inputs;

export const isWeb = (t?: Any) => !!t?.platforms?.includes("web");
export const targetById = (id: string) => targets.find((t) => t.id === id);
export const categoryById = (id: string) => categories.find((c) => c.id === id)!;
export const label = (id: string) => inputs[id]?.label ?? id.toUpperCase();

export interface Pair { from: string; to: string; slug: string; href: string; target: Any; category: Any; fromLabel: string; toLabel: string }

export const pairs: Pair[] = (cat.pages as Any[])
  .map((p) => ({ p, target: targetById(p.target ?? p.to) }))
  .filter(({ p, target }) => isWeb(target) && !p.webSkip)
  .map(({ p, target }) => {
    const slug = `${p.from}-to-${p.to}`;
    return { from: p.from, to: p.to, slug, href: `/convert/${slug}`, target: target!, category: categoryById(target!.category), fromLabel: label(p.from), toLabel: label(p.to) };
  });

// Where each category lives on the site.
export const categoryHref: Record<string, string> = {
  resolve: "/davinci-resolve-linux",
  video: "/video-converter",
  audio: "/audio-converter",
  image: "/image-converter",
  pdf: "/pdf-tools",
  docs: "/desktop",
};

export const hubs = [
  { slug: "video-converter", category: "video", also: ["resolve"], name: "Video converter", title: "Free video converter: MP4, WebM, MOV, GIF | Transmute", h1: "Convert video, right in your browser", lede: "Change the format, shrink a clip or turn it into a GIF. Your video never leaves your device." },
  { slug: "audio-converter", category: "audio", also: [], name: "Audio converter", title: "Free audio converter: MP3, WAV, FLAC, M4A | Transmute", h1: "Convert audio, or pull it out of a video", lede: "MP3, WAV, FLAC, M4A, OGG and Opus. Drop a video to keep just its soundtrack." },
  { slug: "image-converter", category: "image", also: [], name: "Image converter", title: "Free image converter: HEIC, JPG, PNG, WebP | Transmute", h1: "Convert images without uploading them", lede: "HEIC to JPG, PNG to WebP, favicons and more. Photos are rotated the right way up." },
  { slug: "pdf-tools", category: "pdf", also: ["docs"], name: "PDF tools", title: "Free PDF tools: images to PDF, PDF to JPG, merge | Transmute", h1: "Make, split and merge PDFs", lede: "Turn photos into one PDF, split a PDF into images, or join several PDFs. All on your device." },
];

export const hubFor = (categoryId: string) => hubs.find((h) => h.category === categoryId || h.also.includes(categoryId));

// Size note for FAQs: catalog value when the converter agent sets one.
export const maxFileMB = (t?: Any): number | undefined => t?.web?.maxFileMB ?? cat.web?.maxFileMB;

// Meta descriptions must land in 140-160 chars: add optional sentences greedily, fail the build otherwise.
export function describe(...parts: string[]) {
  let out = "";
  for (const p of parts) {
    const next = out ? `${out} ${p}` : p;
    if (next.length <= 160) out = next;
  }
  if (out.length < 140) throw new Error(`Description too short (${out.length}): ${out}`);
  return out;
}

export const github = "https://github.com/Abhinav-negi/transmute";

export const webAppLd = (name: string, url: string, description: string) => ({
  "@context": "https://schema.org",
  "@type": "WebApplication",
  name,
  url,
  description,
  applicationCategory: "MultimediaApplication",
  operatingSystem: "Any (runs in the browser)",
  browserRequirements: "Requires a modern browser with WebAssembly",
  isAccessibleForFree: true,
  offers: { "@type": "Offer", price: "0", priceCurrency: "USD" },
});
