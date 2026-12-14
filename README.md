# Transmute: a free, private file converter (web + Linux desktop)

**Convert video, audio, images and PDFs right in your browser. Nothing is uploaded.** There is also a Linux desktop app for huge files, whole folders, office documents and **DaVinci Resolve on Linux** (it fixes the "no audio" / "media offline" problem).

**▶ Use it now: [transmute-pi.vercel.app](https://transmute-pi.vercel.app)**

![Transmute web app](docs/web.jpg)

## What it converts

| Category | Formats |
|---|---|
| Video | MP4 (H.264), WebM, MOV (ProRes), MKV, GIF, with resizing and quality presets |
| Audio | MP3, WAV, FLAC, M4A (AAC), OGG, Opus, or the audio extracted from any video |
| Images | JPG, PNG, WebP, TIFF, BMP, ICO, AVIF (desktop). HEIC from iPhones works. EXIF rotation and transparency are handled. |
| PDF | Images → PDF, PDF → JPG/PNG, merge PDFs |
| Documents (desktop) | DOCX, ODT, RTF, TXT, XLSX, ODS, CSV, PPTX, ODP → PDF and between each other, via LibreOffice |
| DaVinci Resolve-ready | ProRes/DNxHR + PCM audio. Fixes silent AAC clips and H.264/HEVC "media offline" on Linux, and keeps timecode |

Popular one-click pages: [MP4 to MP3](https://transmute-pi.vercel.app/convert/mp4-to-mp3) · [HEIC to JPG](https://transmute-pi.vercel.app/convert/heic-to-jpg) · [MOV to MP4](https://transmute-pi.vercel.app/convert/mov-to-mp4) · [JPG to PDF](https://transmute-pi.vercel.app/convert/jpg-to-pdf) · [PNG to WebP](https://transmute-pi.vercel.app/convert/png-to-webp) · [WAV to MP3](https://transmute-pi.vercel.app/convert/wav-to-mp3) · [MP4 to GIF](https://transmute-pi.vercel.app/convert/mp4-to-gif)

## Why it's different
- **Private:** the web app runs [ffmpeg.wasm](https://github.com/ffmpegwasm/ffmpeg.wasm), pdf.js and pdf-lib inside your browser. Your files never leave your device: no uploads, no accounts, no cookies or personal tracking (anonymous visit counts only).
- **Folders in, folders out:** drop a whole folder, untick file types or single files, and get the same folder structure back, as a ZIP on the web or written straight to disk on the desktop.
- **Installable and offline:** the website is a PWA.
- **Built for editors:** the Resolve-ready mode copies ProRes video untouched and only converts the audio. It locks variable-frame-rate phone footage to a constant rate so the audio stays in sync.

## DaVinci Resolve on Linux: no audio or media offline?
The free DaVinci Resolve on Linux can't decode **AAC audio** or **H.264/H.265 video**. Phone clips import silent or "media offline", and so do some camera files, such as Blackmagic Camera app ProRes files with AAC audio. Transmute's *Resolve-ready* mode converts them to ProRes/DNxHR with PCM audio. [Read the full guide](https://transmute-pi.vercel.app/davinci-resolve-linux).

## Desktop app (Linux)
![Transmute desktop app](docs/desktop.png)

There's no file-size limit, it writes mirrored output folders, and it uses your system's ffmpeg, GdkPixbuf, poppler and LibreOffice.

**Requirements:** Python 3.10+, GTK 4.10+, libadwaita 1.5+ (Debian 13, Ubuntu 24.04+, Fedora 40+) and ffmpeg. LibreOffice and poppler-utils are optional (for documents and PDFs).

```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 ffmpeg poppler-utils   # Debian/Ubuntu
git clone https://github.com/Abhinav-negi/transmute && cd transmute/desktop && ./install.sh
```

Then open **Transmute** from your app menu, or run `python3 desktop/app.py <files or folders>`. Run the tests with `python3 desktop/test_engine.py`.

## Web app (development)
```bash
cd web && npm install && npm run dev      # http://localhost:4321
npm run build                             # static site in web/dist
```
It is an Astro static site with no UI framework. Conversion logic lives in `web/src/lib/`. Both apps read the same format list from [`catalog/formats.json`](catalog/formats.json).

## License
Transmute's own code is released under the [MIT License](LICENSE). The web app bundles third-party components under their own licences, including ffmpeg.wasm core (GPL-2.0-or-later) and heic-to (LGPL-3.0). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Not affiliated with Blackmagic Design. DaVinci Resolve is a trademark of Blackmagic Design.

Made by Abhinav Negi.
