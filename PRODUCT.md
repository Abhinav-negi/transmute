# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

(A companion Linux desktop app in `desktop/` (GTK4/libadwaita) shares the same visual world.)

## Users
Everyone who needs a file in another format: students, office workers, parents with iPhone photos, people sending a video that's too big. Also creators: video editors and sound designers who hit codec problems (e.g. DaVinci Resolve on Linux). The site assumes no jargon knowledge.

## Product Purpose
One place for file conversion, replacing scattered, ad-heavy, upload-based converter sites. Drop files or whole folders, pick what they should become, and get them back with the same names and folder structure. Success means the conversion happens in a few clicks, without the visitor worrying about where their files go.

## Positioning
Conversion runs entirely on the visitor's own device (ffmpeg.wasm, pdf.js, pdf-lib in the browser; native tools on the desktop). Nothing is uploaded: no accounts, no watermark, no ads, no tracking. It's free and open source (MIT).

## Operating Context
- **Web:** a single converter widget on every page, plus ~60 pre-rendered "Convert X to Y" pages found through search, category hubs, a DaVinci Resolve on Linux guide, and desktop and privacy pages. The site is an installable PWA.
- **Desktop:** drag-and-drop folders, mirrored output folders, office documents via LibreOffice, Resolve-ready mode.

## Capabilities and Constraints
- **Formats:** video (MP4, WebM, MOV, MKV, GIF), audio (MP3, WAV, FLAC, M4A, OGG, Opus), images (JPG, PNG, WebP, TIFF, BMP, ICO, AVIF on desktop, HEIC input), PDF (images→PDF, PDF→images, merge), documents (desktop only).
- **Web limits:** 500 MB per file. The engine is a 32 MB one-time download.
- **Hosting:** static Astro site on Vercel. The page must stay fast, and the converter engine loads only on use.
- **Formats list:** comes from `catalog/formats.json`, shared by both apps.

## Brand Commitments
- Name: **Transmute**. No other visual commitment: the earlier Digital Campus look was explicitly released by the user (2026-12-12).
- **Voice:** short, second person, sentence case, friendly, honest.
- **Must not feel:** corporate/SaaS-template, busy, dark/techy/neon, or childish.

## Evidence on Hand
There are no testimonials, user counts or press, and none may be fabricated. What is real: open-source code on GitHub, the MIT licence, and the on-device technology.

## Product Principles
1. Privacy is the product: the visitor should *feel* the file staying put.
2. The converter is the hero; everything else supports it.
3. Plain words over format jargon; explain codecs only when asked.
4. Calm and quick. Nothing should distract from the task.

## Accessibility & Inclusion
WCAG AA contrast, keyboard-operable drop zone, 44px+ tap targets, `prefers-reduced-motion` respected, phone-first layout.
