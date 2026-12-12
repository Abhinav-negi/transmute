"""Conversion engine for Transmute: scan, classify, plan and convert files into the formats in catalog/formats.json."""
import atexit
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf

with open(os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "catalog", "formats.json")) as _f:
    CATALOG = json.load(_f)
TARGETS = {t["id"]: t for t in CATALOG["targets"] if "desktop" in t["platforms"]}
DOC_EXT = set(CATALOG["docExts"])
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".avif", ".heic", ".heif", ".bmp", ".tif", ".tiff", ".gif"}
PIX_FORMAT = {"jpg": "jpeg"}  # image target id -> GdkPixbuf saver name, when they differ
DEFAULT_OPTS = {"quality": "balanced", "size": "original"}

PRESETS = {"light": "Light 1080p (DNxHR LB)", "full": "Full quality 10-bit (DNxHR HQX)"}
ACTION_LABELS = {"copy": "Copy as-is", "fix_audio": "Fix audio → PCM", "reencode": "Re-encode → DNxHR", "to_wav": "Convert → WAV"}

COPY_V = {"prores", "dnxhd", "cfhd"}
WAV_EXT = {".wav", ".aif", ".aiff"}
# copied untouched: Resolve reads BRAW/R3D natively; HEIC stills would otherwise probe as HEVC video
RAW_EXT = {".braw", ".r3d", ".heic", ".heif"}
WAV_COPY = {"pcm_s16le", "pcm_s24le", "pcm_s32le", "pcm_f32le"}  # PCM a .wav can hold without conversion
STD_RATES = ["24000/1001", "24", "25", "30000/1001", "30", "48", "50", "60000/1001", "60", "120000/1001", "120"]
VF = {
    # short side capped at 1080 for landscape and portrait alike; width kept even for 4:2:2
    "light": "scale='if(gt(iw,ih),-2,trunc(min(1080,iw)/2)*2)':'if(gt(iw,ih),min(1080,ih),-2)',format=yuv422p",
    "full": "scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv422p10le",
}
PROFILE = {"light": "dnxhr_lb", "full": "dnxhr_hqx"}
BPP = {"light": 0.75, "full": 3.6}


@dataclass
class Item:
    src: str
    rel: str  # mirrored source path, original name: Shoot/phone/clip.mp4
    ext: str
    kind: str  # video / audio / image / pdf / doc / other
    action: str  # what the resolve targets do with it: copy / fix_audio / reencode / to_wav
    duration: float
    info: dict
    selected: bool = True


@dataclass
class Job:
    sources: list
    dest: str  # a file, or a folder for one-to-many targets
    target: dict
    opts: dict = field(default_factory=lambda: dict(DEFAULT_OPTS))


def find_tool(name: str) -> str:
    path = shutil.which(name) or os.path.expanduser(f"~/.local/bin/{name}")
    if not os.access(path, os.X_OK):
        raise FileNotFoundError(f"{name} not found — install it or put it in ~/.local/bin")
    return path


def _has(name):
    try:
        return bool(find_tool(name))
    except FileNotFoundError:
        return False


_ENCODERS = None


def encoders() -> set:
    """Names from `ffmpeg -encoders`, cached; empty without ffmpeg."""
    global _ENCODERS
    if _ENCODERS is None:
        try:
            out = subprocess.run([find_tool("ffmpeg"), "-hide_banner", "-encoders"], capture_output=True, text=True,
                                 timeout=30, stdin=subprocess.DEVNULL).stdout
            _ENCODERS = set(re.findall(r"^ [VAS][.A-Z]{5} (\S+)", out, re.M))
        except (FileNotFoundError, subprocess.TimeoutExpired):
            _ENCODERS = set()
    return _ENCODERS


def _writable():
    return {f.get_name() for f in GdkPixbuf.Pixbuf.get_formats() if f.is_writable()}


def _needs(t):
    if t["engine"] == "resolve":
        return {"dnxhd", "pcm_s24le"}
    if "gif" in t:
        return {"gif"}
    return {args[i + 1] for args in t["ffmpeg"].values() for i, a in enumerate(args) if re.fullmatch(r"-c:[va](:\d+)?", a)}


def _available(t):
    e = t["engine"]
    if e in ("resolve", "ffmpeg"):
        return _needs(t) <= encoders() and _has("ffprobe")
    if e == "image":
        return PIX_FORMAT.get(t["id"], t["id"]) in _writable()
    if e == "pdf":
        return {"images-to-pdf": "jpeg" in _writable(), "merge-pdf": _has("pdfunite")}.get(t["id"], _has("pdftoppm"))
    if e == "soffice":
        return _has("soffice")
    return False


def available_targets() -> list[dict]:
    """Desktop targets this machine can actually produce, in catalog order."""
    return [t for t in TARGETS.values() if _available(t)]


def options_for(t) -> list[str]:
    """Which of quality / size apply to a target."""
    opts = []
    if t["engine"] == "ffmpeg" or "quality" in t:
        opts.append("quality")
    if (t["engine"] == "ffmpeg" and "-vn" not in str(t.get("ffmpeg")) and "gif" not in t) or t["engine"] == "image":
        opts.append("size")
    return opts


def accepts(item: Item, target) -> bool:
    t = TARGETS[target] if isinstance(target, str) else target
    if t["engine"] == "resolve":
        return True  # resolve targets copy anything they don't convert
    if item.kind not in t["accepts"] or ("only" in t and item.ext not in t["only"]):
        return False
    # audio-only targets need an audio stream to pull out of a video
    return not ("-vn" in str(t.get("ffmpeg")) and not _audio(item.info))


def _probe(path):
    try:
        r = subprocess.run([find_tool("ffprobe"), "-v", "error", "-show_streams", "-show_format", "-of", "json", path],
                           capture_output=True, text=True, errors="replace", timeout=30, stdin=subprocess.DEVNULL)
        return json.loads(r.stdout) if r.returncode == 0 else {}
    except (subprocess.TimeoutExpired, ValueError, FileNotFoundError):
        return {}


def _video(info):
    return next((s for s in info.get("streams", []) if s.get("codec_type") == "video"
                 and s.get("disposition", {}).get("attached_pic") != 1), None)


def _audio(info):
    return [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]


def _is_pcm(s):
    # plain interleaved PCM only: pcm_bluray/pcm_dvd/planar variants can't be stream-copied into mov
    return bool(re.fullmatch(r"pcm_[suf](8|16|24|32|64)(le|be)?", s.get("codec_name", "")))


def _classify(ext, info):
    """-> (kind, resolve action). Extension first: ffprobe reads .txt as tty video and HEIC/AVIF as mov."""
    if ext in DOC_EXT:
        return "doc", "copy"
    if ext == ".pdf":
        return "pdf", "copy"
    v = _video(info)
    fmt = info.get("format", {}).get("format_name", "")
    animated_gif = ext == ".gif" and v and int(v.get("nb_frames") or 1) > 1
    # image2/*_pipe are stills
    if (ext in IMAGE_EXT and not animated_gif) or (info.get("streams") and (fmt == "image2" or fmt.endswith("_pipe"))):
        return "image", "copy"
    # tty is ffmpeg's ANSI-art demuxer, which claims .nfo as "video"
    if ext in RAW_EXT or not info.get("streams") or fmt == "tty":
        return "other", "copy"
    auds = _audio(info)
    pcm = all(_is_pcm(s) for s in auds)
    if v:
        if v.get("codec_name") in COPY_V:
            return "video", "copy" if pcm and ext in (".mov", ".mxf") else "fix_audio"
        return "video", "reencode"
    if auds:
        return "audio", "copy" if pcm and ext in WAV_EXT else "to_wav"
    return "other", "copy"


def scan(paths: list[str], out_dir: str | None, on_progress=None) -> list[Item]:
    out_real = os.path.realpath(out_dir) if out_dir else None
    found = []  # (abs src, rel with original name)
    for p in paths:
        p = os.path.abspath(p)
        if os.path.isdir(p):
            top = os.path.basename(os.path.normpath(p))
            for root, dirs, files in os.walk(p):
                dirs[:] = [d for d in dirs if not d.startswith(".")
                           and os.path.realpath(os.path.join(root, d)) != out_real]
                for f in files:
                    full = os.path.join(root, f)
                    if not f.startswith(".") and os.path.isfile(full):
                        found.append((full, os.path.join(top, os.path.relpath(full, p))))
        elif os.path.isfile(p):
            found.append((p, os.path.basename(p)))

    seen, uniq = set(), []
    for src, rel in found:
        if (real := os.path.realpath(src)) not in seen:
            seen.add(real)
            uniq.append((src, rel))

    items = []
    with ThreadPoolExecutor(8) as ex:
        for i, ((src, rel), info) in enumerate(zip(uniq, ex.map(_probe, [src for src, _ in uniq]))):
            ext = os.path.splitext(src)[1].lower()
            kind, action = _classify(ext, info)
            try:
                dur = float(info.get("format", {}).get("duration", 0))
            except ValueError:
                dur = 0.0
            items.append(Item(src, rel, ext, kind, action, dur, info))
            if on_progress:
                on_progress(i + 1, len(uniq))
    items.sort(key=lambda it: (it.rel, it.src))
    return items


def _out_rel(item, t):
    stem = os.path.splitext(item.rel)[0]
    if t["engine"] == "resolve":
        return item.rel if item.action == "copy" else stem + (".wav" if item.action == "to_wav" else ".mov")
    return stem if t.get("shape") == "one-to-many" else stem + t["ext"]


def plan(items: list[Item], out_dir: str, target_id: str, opts: dict | None = None) -> list[Job]:
    """Jobs for the selected items the target accepts. Raises ValueError if any output would land on a source."""
    t, opts = TARGETS[target_id], {**DEFAULT_OPTS, **(opts or {})}
    srcs = {os.path.realpath(it.src).casefold() for it in items}
    jobs = []
    if t.get("shape") == "many-to-one":
        groups = {}  # one output per mirrored source folder, sources in list order
        for it in items:
            if it.selected and accepts(it, t):
                groups.setdefault(os.path.dirname(it.rel), []).append(it)
        for folder, its in groups.items():
            name = os.path.basename(folder) if folder else os.path.splitext(os.path.basename(its[0].src))[0]
            jobs.append(Job(its, os.path.join(out_dir, folder, name + t["ext"]), t, opts))
    else:
        used = set()
        # name every item, ticked or not, so a file's output name never depends on what else is ticked
        for it in items:
            if not accepts(it, t):
                continue
            dest = os.path.join(out_dir, _out_rel(it, t))
            # casefold: outputs often land on exFAT/NTFS drives where a.mov and A.mov are the same file
            if dest.casefold() in used:
                root, oext = os.path.splitext(dest) if t.get("shape") != "one-to-many" else (dest, "")
                root += "_" + (it.ext[1:] or "noext")
                dest, n = root + oext, 2
                while dest.casefold() in used:
                    dest, n = f"{root}_{n}{oext}", n + 1
            used.add(dest.casefold())
            if it.selected:
                jobs.append(Job([it], dest, t, opts))
    for job in jobs:
        if os.path.realpath(job.dest).casefold() in srcs:  # exFAT camera cards: CLIP.MOV is clip.mov
            raise ValueError("Output folder would overwrite originals — pick another folder")
    return jobs


def _num(x):
    try:
        return float(Fraction(x))
    except (ValueError, ZeroDivisionError, TypeError):
        return 0.0


def _fps(r, avg):
    rv, av = _num(r), _num(avg)
    # mixed-rate phone clips report r as a common multiple (24+30 fps -> 120); trust r only near avg
    if rv > 0 and (av <= 0 or rv <= av * 1.5):
        best = min(STD_RATES, key=lambda s: abs(rv / _num(s) - 1))
        if abs(rv / _num(best) - 1) <= 0.005:
            return best
    if av > 0:
        return min(STD_RATES, key=lambda s: abs(_num(s) - av))
    return "30"


def _timecode(info):
    for tags in [s.get("tags", {}) for s in info.get("streams", [])] + [info.get("format", {}).get("tags", {})]:
        if tags.get("timecode"):
            return tags["timecode"]
    return None


FF_HEAD = ["-nostdin", "-hide_banner", "-v", "error", "-nostats", "-progress", "pipe:1", "-y", "-i"]


def _cmd(item, preset, tmp):
    info, auds = item.info, _audio(item.info)
    cmd = [find_tool("ffmpeg"), *FF_HEAD, item.src]
    if item.action == "to_wav":
        codec = "copy" if auds[0].get("codec_name") in WAV_COPY else "pcm_s24le"
        return cmd + ["-map", "0:a:0", "-c:a", codec, "-rf64", "auto", "-map_metadata", "0", "-dn", "-sn",
                      "-f", "wav", tmp]
    cmd += ["-map", "0:V:0", "-map", "0:a?"]
    for n, s in enumerate(auds):
        cmd += [f"-c:a:{n}", "copy" if _is_pcm(s) else "pcm_s24le"]
    if item.action == "fix_audio":
        cmd += ["-c:v", "copy"]
    else:
        v = _video(info)
        rate = _fps(v.get("r_frame_rate"), v.get("avg_frame_rate"))
        # phone footage is VFR; without forced CFR the audio drifts out of sync in Resolve.
        # the fps filter retimes exactly; -fps_mode cfr alone left extra frames at the tail
        cmd += ["-c:v", "dnxhd", "-vf", f"{VF[preset]},fps={rate}", "-profile:v", PROFILE[preset],
                "-fps_mode", "cfr", "-r", rate]
    if tc := _timecode(info):
        cmd += ["-timecode", tc]
    return cmd + ["-map_metadata", "0", "-dn", "-sn", "-f", "mov", tmp]


def _scale(size):
    if size == "original":
        return "scale=trunc(iw/2)*2:trunc(ih/2)*2"  # x264 4:2:0 needs even dimensions
    n = int(size)  # short side capped at n, portrait or landscape
    return f"scale='if(gt(iw,ih),-2,trunc(min({n},iw)/2)*2)':'if(gt(iw,ih),trunc(min({n},ih)/2)*2,-2)'"


def _target_cmd(item, t, opts, out):
    cmd, q = [find_tool("ffmpeg"), *FF_HEAD, item.src], opts["quality"]
    if "gif" in t:
        g = t["gif"][q]
        pal = f"fps={g['fps']},scale='min({g['width']},iw)':-2:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse"
        return cmd + ["-map", "0:V:0", "-an", "-vf", pal, out]
    args = t["ffmpeg"][q]
    if "-vn" in args:
        return cmd + ["-map", "0:a:0", *args, out]
    return cmd + ["-map", "0:V:0?", "-map", "0:a?", "-vf", _scale(opts["size"]), *args, out]


def _resolve_estimate(item, preset):
    if item.action in ("copy", "fix_audio"):
        try:
            return int(os.path.getsize(item.src) * 1.1)
        except OSError:  # source vanished after the scan; run() will report it
            return 0
    auds, dur = _audio(item.info), item.duration
    pcm = [int(s.get("sample_rate") or 48000) * int(s.get("channels") or 2) * 3 * dur for s in auds]
    if item.action == "to_wav":
        return int(pcm[0] * 1.1) if pcm else 0
    v = _video(item.info)
    w, h = int(v.get("width") or 1920), int(v.get("height") or 1080)
    if preset == "light" and min(w, h) > 1080:
        w, h = w * 1080 / min(w, h), h * 1080 / min(w, h)
    fps = _num(_fps(v.get("r_frame_rate"), v.get("avg_frame_rate")))
    return int((w * h * fps * dur * BPP[preset] / 8 + sum(pcm)) * 1.1)


def estimate_bytes(job: Job) -> int:
    t = job.target
    if t["engine"] == "resolve":
        return _resolve_estimate(job.sources[0], t["id"].removeprefix("resolve-"))
    # shortcut: non-Resolve outputs are guessed from the source size (WAV and ProRes from duration);
    # good enough for a free-space warning, refine if users hit "disk full" mid-batch
    total = 0
    for it in job.sources:
        if t["id"] == "wav":
            total += sum(int(s.get("sample_rate") or 48000) * int(s.get("channels") or 2) * 3 for s in _audio(it.info)[:1]) * it.duration
        elif t["id"] == "mov" and (v := _video(it.info)):
            total += int(v.get("width") or 1920) * int(v.get("height") or 1080) * 30 * it.duration * 2 / 8
        else:
            try:
                total += os.path.getsize(it.src)
            except OSError:
                pass
    return int(total * 1.1)


def _copy(item, tmp, on_progress, cancel):
    size, done, t0 = os.path.getsize(item.src), 0, time.monotonic()
    with open(item.src, "rb") as f, open(tmp, "wb") as g:
        while chunk := f.read(8 << 20):
            if cancel.is_set():
                return "cancelled", ""
            g.write(chunk)
            done += len(chunk)
            on_progress(done / size, (time.monotonic() - t0) * (size - done) / done)
    try:
        shutil.copystat(item.src, tmp)
    except OSError:
        pass  # FAT/exFAT drives refuse chmod; mtime is already set by then
    return "done", ""


def _tail(text, fallback):
    lines = text.strip().splitlines()
    # tools print the root cause first and a cascade of noise after it
    tail = lines if len(lines) <= 5 else lines[:3] + ["…"] + lines[-2:]
    return "\n".join(tail) or fallback


def _ffmpeg(cmd, dur, on_progress, cancel, cwd=None):
    frac, t, eta = 0.0, 0.0, None
    with tempfile.TemporaryFile() as err:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, stdin=subprocess.DEVNULL, text=True,
                             errors="replace", cwd=cwd)
        try:
            for line in p.stdout:
                if cancel.is_set():
                    break
                k, _, val = line.strip().partition("=")
                val = val.strip()
                if k in ("out_time_us", "out_time_ms") and val.isdigit():  # both are microseconds
                    t = int(val) / 1e6
                    frac = min(max(t / dur, 0.0), 1.0) if dur else 0.0
                elif k == "speed":
                    sp = _num(val.rstrip("x"))  # "N/A" -> 0
                    eta = max(dur - t, 0.0) / sp if sp > 0 and dur else None
                elif k == "progress":
                    on_progress(frac, eta)
            else:
                p.wait()  # normal EOF: let ffmpeg finish writing the trailer
        finally:
            if p.poll() is None:
                p.kill()  # cancelled or crashed mid-read; the .part is discarded anyway
            p.wait()
            p.stdout.close()
        if cancel.is_set():
            return "cancelled", ""
        if p.returncode != 0:
            err.seek(0)
            return "failed", _tail(err.read().decode(errors="replace"), f"ffmpeg exited with code {p.returncode}")
    return "done", ""


def _tool(cmd, cwd, cancel, tick=None):
    """Run a non-ffmpeg tool, polling for cancel. Own session: soffice is a wrapper that forks soffice.bin."""
    with tempfile.TemporaryFile() as err:
        p = subprocess.Popen(cmd, cwd=cwd, stdout=err, stderr=err, stdin=subprocess.DEVNULL, start_new_session=True)
        try:
            while p.poll() is None and not cancel.wait(0.1):
                if tick:
                    tick()
        finally:
            if p.poll() is None or cancel.is_set():
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            p.wait()
        if cancel.is_set():
            return "cancelled", ""
        if p.returncode != 0:
            err.seek(0)
            name = os.path.basename(cmd[0])
            return "failed", _tail(err.read().decode(errors="replace"), f"{name} exited with code {p.returncode}")
    return "done", ""


def _load(src, cap=None, flatten=False):
    """Upright pixbuf, long side capped at cap, optionally flattened onto white."""
    pb = GdkPixbuf.Pixbuf.new_from_file(src).apply_embedded_orientation()
    w, h = pb.get_width(), pb.get_height()
    s = min(1.0, cap / max(w, h)) if cap else 1.0
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    if flatten and pb.get_has_alpha():
        bg = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, nw, nh)
        bg.fill(0xFFFFFFFF)
        pb.composite(bg, 0, 0, nw, nh, 0, 0, nw / w, nh / h, GdkPixbuf.InterpType.HYPER, 255)
        return bg
    return pb.scale_simple(nw, nh, GdkPixbuf.InterpType.HYPER) if s < 1 else pb


def _image(job, tmp, out, on_progress, cancel):
    t, opts = job.target, job.opts
    fmt = PIX_FORMAT.get(t["id"], t["id"])
    caps = [int(opts["size"])] if opts.get("size", "original") != "original" else []
    if fmt == "ico":
        caps.append(256)  # the ICO saver refuses anything larger
    pb = _load(job.sources[0].src, min(caps) if caps else None, flatten=fmt in ("jpeg", "bmp"))
    if cancel.is_set():
        return "cancelled", ""
    keys, vals = (["quality"], [str(t["quality"][opts["quality"]])]) if "quality" in t else ([], [])
    pb.savev(out, fmt, keys, vals)
    on_progress(1.0, None)
    return "done", ""


def _write_pdf(path, pages):
    """Minimal PDF: one page per (jpeg bytes, width, height), sized in points to the image's pixels."""
    # shortcut: pages over 14400 px on a side exceed Acrobat's page-size limit; scale down if that ever matters
    objs = {1: b"<< /Type /Catalog /Pages 2 0 R >>"}
    kids = []
    for i, (jpg, w, h) in enumerate(pages):
        p, c, im = 3 + 3 * i, 4 + 3 * i, 5 + 3 * i
        kids.append(b"%d 0 R" % p)
        draw = b"q %d 0 0 %d 0 0 cm /Im0 Do Q" % (w, h)
        objs[p] = (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources << /XObject << /Im0 %d 0 R >> >>"
                   b" /Contents %d 0 R >>" % (w, h, im, c))
        objs[c] = b"<< /Length %d >>\nstream\n%s\nendstream" % (len(draw), draw)
        objs[im] = (b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB /BitsPerComponent 8"
                    b" /Filter /DCTDecode /Length %d >>\nstream\n" % (w, h, len(jpg)) + jpg + b"\nendstream")
    objs[2] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(kids), len(pages))
    offsets = []
    with open(path, "wb") as f:
        f.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        for k in sorted(objs):
            offsets.append(f.tell())
            f.write(b"%d 0 obj\n%s\nendobj\n" % (k, objs[k]))
        xref = f.tell()
        f.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
        f.write(b"".join(b"%010d 00000 n \n" % o for o in offsets))
        f.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref))


def _pdf_pages(src):
    r = subprocess.run([find_tool("pdfinfo"), src], capture_output=True, text=True, errors="replace",
                       stdin=subprocess.DEVNULL, timeout=30)
    m = re.search(r"^Pages:\s+(\d+)", r.stdout, re.M)
    return int(m.group(1)) if m else 0


def _pdf(job, tmp, out, on_progress, cancel):
    t, srcs = job.target, [it.src for it in job.sources]
    if t["id"] == "images-to-pdf":
        pages = []
        for i, src in enumerate(srcs):
            if cancel.is_set():
                return "cancelled", ""
            pb = _load(src, flatten=True)  # always RGB, so /DeviceRGB is true
            pages.append((pb.save_to_bufferv("jpeg", ["quality"], ["90"])[1], pb.get_width(), pb.get_height()))
            on_progress((i + 1) / len(srcs), None)
        _write_pdf(out, pages)
        return "done", ""
    if t["id"] == "merge-pdf":
        if len(srcs) == 1:  # pdfunite wants two inputs
            shutil.copyfile(srcs[0], out)
            return "done", ""
        return _tool([find_tool("pdfunite"), *srcs, out], tmp, cancel)
    # one-to-many: pdftoppm names pages page-1 / page-01 / page-001 depending on count; normalise to page-001
    os.mkdir(out)
    total = max(_pdf_pages(srcs[0]), 1)
    status, msg = _tool([find_tool("pdftoppm"), "-r", "150", "-png" if t["ext"] == ".png" else "-jpeg",
                         srcs[0], os.path.join(out, "page")], tmp, cancel,
                        lambda: on_progress(min(len(os.listdir(out)) / total, 1.0), None))
    if status == "done":
        pages = sorted(os.listdir(out), key=lambda f: int(re.search(r"(\d+)\.\w+$", f).group(1)))
        if not pages:
            return "failed", "pdftoppm produced no pages"
        for n, f in enumerate(pages, 1):
            os.rename(os.path.join(out, f), os.path.join(out, f"page-{n:03d}{t['ext']}"))
    return status, msg


_LO_PROFILE = None


def _soffice(job, tmp, out, on_progress, cancel):
    global _LO_PROFILE
    if _LO_PROFILE is None:  # one throwaway profile per process: works while LibreOffice is open, and fast after the first
        _LO_PROFILE = tempfile.mkdtemp(prefix="transmute-lo-")
        atexit.register(shutil.rmtree, _LO_PROFILE, True)
    outdir = os.path.join(tmp, "out")
    status, msg = _tool([find_tool("soffice"), "--headless", f"-env:UserInstallation={Path(_LO_PROFILE).as_uri()}",
                         "--convert-to", job.target["soffice"], "--outdir", outdir, job.sources[0].src], tmp, cancel)
    if status != "done":
        return status, msg
    made = os.listdir(outdir) if os.path.isdir(outdir) else []
    if len(made) != 1:  # soffice exits 0 even when it converted nothing
        return "failed", "LibreOffice could not convert this file"
    os.replace(os.path.join(outdir, made[0]), out)
    return "done", ""


HANDLERS = {"image": _image, "pdf": _pdf, "soffice": _soffice,
            "ffmpeg": lambda job, tmp, out, on_progress, cancel: _ffmpeg(
                _target_cmd(job.sources[0], job.target, job.opts, out), job.sources[0].duration, on_progress, cancel, tmp)}


def run(job: Job, on_progress, cancel: threading.Event) -> tuple[str, str]:
    """Convert one job into a hidden .part temp next to dest, then move it into place. -> (status, message)."""
    dest, t = job.dest, job.target
    if os.path.exists(dest):
        return "skipped", "already exists"
    tmp = os.path.join(os.path.dirname(dest), "." + os.path.basename(dest) + ".part")
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if t["engine"] == "resolve":
            item, preset = job.sources[0], t["id"].removeprefix("resolve-")
            out = tmp
            if item.action == "copy":
                status, msg = _copy(item, tmp, on_progress, cancel)
            else:
                status, msg = _ffmpeg(_cmd(item, preset, tmp), item.duration, on_progress, cancel)
        else:
            shutil.rmtree(tmp, ignore_errors=True)  # leftover from a crash
            os.mkdir(tmp)
            out = os.path.join(tmp, os.path.basename(dest))  # real extension, so tools pick the right format
            status, msg = HANDLERS[t["engine"]](job, tmp, out, on_progress, cancel)
        if status == "done":
            if any(os.path.realpath(dest) == os.path.realpath(it.src) for it in job.sources):
                raise ValueError("refusing to overwrite the original")
            os.replace(out, dest)
        return status, msg
    except Exception as e:
        return "failed", str(e)
    finally:
        if os.path.isdir(tmp):
            shutil.rmtree(tmp, ignore_errors=True)
        else:
            try:
                os.remove(tmp)
            except OSError:
                pass
