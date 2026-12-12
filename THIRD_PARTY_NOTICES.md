# Third-party notices

Transmute's own source code is MIT licensed. The web app, at build time and at runtime, ships or loads these components. Each keeps its own licence.

| Component | Version | Licence | Source |
|---|---|---|---|
| @ffmpeg/core (ffmpeg.wasm core, FFmpeg 5.1 with x264, libvpx, LAME, Vorbis and others) | 0.12.10 | GPL-2.0-or-later | https://github.com/ffmpegwasm/ffmpeg.wasm |
| @ffmpeg/ffmpeg, @ffmpeg/util | 0.12.15 / 0.12.2 | MIT | https://github.com/ffmpegwasm/ffmpeg.wasm |
| heic-to (libheif) | 1.6.7 | LGPL-3.0 | https://github.com/hoppergee/heic-to |
| pdfjs-dist (pdf.js) | 6.5.438 | Apache-2.0 | https://github.com/mozilla/pdf.js |
| pdf-lib | 1.17.1 | MIT | https://github.com/Hopding/pdf-lib |
| fflate | 0.8.4 | MIT | https://github.com/101arrowz/fflate |
| Astro, @astrojs/sitemap | 7.5 / 3.7 | MIT | https://github.com/withastro/astro |
| Josefin Sans (via @fontsource/josefin-sans; also bundled as TTF in `desktop/fonts/`) | 5.3.1 | SIL OFL 1.1 | https://github.com/googlefonts/josefinsans |
| Notionists illustrations by Zoish (via DiceBear) | 9.4 | CC0 1.0 | https://www.dicebear.com/styles/notionists |
| @resvg/resvg-js (build-time image rendering only) | 2.6.2 | MPL-2.0 | https://github.com/yisibl/resvg-js |

The ffmpeg.wasm core is served unmodified from `/ffmpeg/` and copied from the npm package at build time; its complete source is available at the link above.

The desktop app calls the user's own installed ffmpeg, GdkPixbuf, poppler-utils and LibreOffice as separate programs, and bundles none of them.
