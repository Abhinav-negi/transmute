"""End-to-end check of engine.py against real ffmpeg / GdkPixbuf / poppler / LibreOffice output. Run: python3 test_engine.py"""
import os
import shutil
import struct
import subprocess
import tempfile
import threading
import time

import engine
from engine import GdkPixbuf
from engine import TARGETS, Job, accepts, estimate_bytes, plan, run, scan

FF = engine.find_tool("ffmpeg")


def ff(*args):
    subprocess.run([FF, "-hide_banner", "-v", "error", "-y", *args], check=True, stdin=subprocess.DEVNULL)


def lavfi(spec):
    return ["-f", "lavfi", "-i", spec]


def streams(path, kind=None):
    return [s for s in engine._probe(path)["streams"] if kind in (None, s["codec_type"])]


def parts(root):
    return [f for _, ds, fs in os.walk(root) for f in fs + ds if f.endswith(".part")]


def rjob(item, dest, preset):
    return Job([item], dest, TARGETS["resolve-" + preset], {})


def make_fixtures(shoot):
    for d in ("phone", "audio", "cam", "dup"):
        os.makedirs(os.path.join(shoot, d))
    j = lambda p: os.path.join(shoot, p)
    h264_aac = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac"]
    # VFR: a 24 fps segment then a 30 fps segment, timestamps passed through untouched
    ff(*lavfi("testsrc2=s=320x240:r=24:d=1.5"), *lavfi("testsrc2=s=320x240:r=30:d=1.5"), *lavfi("sine=d=3"),
       "-filter_complex", "[0:v]settb=1/90000[a];[1:v]settb=1/90000[b];[a][b]concat=n=2:v=1:a=0[v]",
       "-map", "[v]", "-map", "2:a", *h264_aac, "-fps_mode", "passthrough", j("phone/vfr.mp4"))
    ff(*lavfi("testsrc2=s=1170x2532:r=30:d=1"), *lavfi("sine=d=1"), "-c:v", "libx265", "-preset", "ultrafast",
       "-x265-params", "log-level=error", "-tag:v", "hvc1", "-pix_fmt", "yuv420p", "-c:a", "aac", j("phone/vertical.mov"))
    ff(*lavfi("color=c=blue:s=64x64"), "-frames:v", "1", j("still.png"))
    ff(*lavfi("sine=d=2"), "-i", j("still.png"), "-map", "0", "-map", "1", "-c:a", "libmp3lame",
       "-c:v", "mjpeg", "-disposition:v", "attached_pic", j("audio/song.mp3"))
    ff(*lavfi("sine=d=2:sample_rate=48000"), "-ac", "2", "-c:a", "pcm_s24le", j("audio/field.wav"))
    ff(*lavfi("testsrc2=s=320x240:r=24:d=2"), *lavfi("sine=d=2"), "-c:v", "prores_ks", "-c:a", "aac",
       "-timecode", "14:13:01:00", j("cam/A001.mov"))
    for name in ("dup/a.mp4", "dup/a.mkv"):  # DNxHR refuses anything under 256x120
        ff(*lavfi("testsrc2=s=320x240:r=25:d=1"), *lavfi("sine=d=1"), *h264_aac, j(name))
    with open(j("notes.txt"), "w") as f:
        f.write("Shot list, day 2\n" + "".join(f"{i}. Scene {i}, take {i % 3 + 1}: check lav levels\n" for i in range(30)))
    shutil.copy(j("cam/A001.mov"), j("cam/B001.braw"))  # probes as a real video; must still be copied untouched
    with open(j("cam/._A001.mov"), "wb") as f:
        f.write(b"\x00\x05\x16\x07" + os.urandom(4000))


def exif_rotate(path):
    """Insert a minimal APP1 Exif segment with Orientation=6 (rotate 90 CW) right after the JPEG SOI."""
    tiff = (b"MM\x00\x2a\x00\x00\x00\x08" + b"\x00\x01"  # big-endian header, one IFD entry
            + b"\x01\x12\x00\x03\x00\x00\x00\x01\x00\x06\x00\x00" + b"\x00\x00\x00\x00")
    seg = b"Exif\x00\x00" + tiff
    with open(path, "rb") as f:
        data = f.read()
    assert data[:2] == b"\xff\xd8"
    with open(path, "wb") as f:
        f.write(data[:2] + b"\xff\xe1" + struct.pack(">H", len(seg) + 2) + seg + data[2:])


def pdf_pages(path):
    out = subprocess.run(["pdfinfo", path], capture_output=True, text=True, check=True).stdout
    return int(next(l.split()[1] for l in out.splitlines() if l.startswith("Pages:")))


def convert(items, out, target, opts=None, only=None):
    """Plan and run target over items (optionally just the named files); every job must finish."""
    for it in items:
        it.selected = only is None or os.path.basename(it.src) in only
    jobs = plan(items, out, target, opts)
    for job in jobs:
        status, msg = run(job, lambda f, e: None, threading.Event())
        assert status == "done", (target, job.dest, status, msg)
    for it in items:
        it.selected = True
    return jobs


def conversions(tmp):
    src, out = os.path.join(tmp, "Mix"), os.path.join(tmp, "mixout")
    os.makedirs(os.path.join(src, "scans"))
    j = lambda p: os.path.join(src, p)
    ff(*lavfi("testsrc2=s=320x240:r=25:d=1"), *lavfi("sine=d=1"), "-c:v", "libx264", "-preset", "ultrafast",
       "-pix_fmt", "yuv420p", "-c:a", "aac", j("clip.mp4"))
    ff(*lavfi("testsrc2=s=320x240:r=25:d=1"), *lavfi("sine=d=1"), "-c:v", "mjpeg", "-c:a", "pcm_s16le", j("take.mov"))
    ff(*lavfi("color=c=red:s=64x48"), "-frames:v", "1", j("scans/p1.png"))
    ff(*lavfi("color=c=green:s=40x80"), "-frames:v", "1", j("scans/p2.png"))
    ff(*lavfi("color=c=black@0.0:s=32x32,format=rgba"), "-frames:v", "1", j("clear.png"))
    ff(*lavfi("color=c=blue:s=64x32"), "-frames:v", "1", j("rot.jpg"))
    exif_rotate(j("rot.jpg"))
    with open(j("notes.txt"), "w") as f:
        f.write("Cue sheet\nReel 1: room tone\n")
    with open(j("bad.pdf"), "wb") as f:
        f.write(b"%PDF-1.4 this is not really a pdf")
    clear = GdkPixbuf.Pixbuf.new_from_file(j("clear.png"))
    assert clear.get_has_alpha() and clear.get_pixels()[3] == 0  # fixture really is transparent

    items = scan([src], out)
    kinds = {os.path.basename(it.src): it.kind for it in items}
    assert kinds == {"clip.mp4": "video", "take.mov": "video", "p1.png": "image", "p2.png": "image",
                     "clear.png": "image", "rot.jpg": "image", "notes.txt": "doc", "bad.pdf": "pdf"}, kinds
    by = {os.path.basename(it.src): it for it in items}

    # unsupported sources are not planned
    mp3_jobs = plan(items, out, "mp3")
    assert sorted(os.path.basename(jb.sources[0].src) for jb in mp3_jobs) == ["clip.mp4", "take.mov"]
    assert not accepts(by["clear.png"], "mp3") and not accepts(by["notes.txt"], "mp4")
    assert not accepts(by["notes.txt"], "doc-txt")  # catalog "only": no .txt -> .txt
    assert accepts(by["notes.txt"], "resolve-light")  # resolve still copies anything

    # available_targets hides a target whose encoder is missing
    real = engine.encoders()
    assert "webm" in {t["id"] for t in engine.available_targets()}
    engine._ENCODERS = real - {"libvpx-vp9"}
    assert "webm" not in {t["id"] for t in engine.available_targets()} and "mp4" in {t["id"] for t in engine.available_targets()}
    engine._ENCODERS = real

    # audio and video through ffmpeg
    [mp3] = convert(items, out, "mp3", only={"clip.mp4"})
    assert mp3.dest == os.path.join(out, "Mix", "clip.mp3")
    assert [(s["codec_type"], s["codec_name"]) for s in streams(mp3.dest)] == [("audio", "mp3")]
    if "libvpx-vp9" in real:
        [webm] = convert(items, out, "webm", {"quality": "small", "size": "480"}, only={"take.mov"})
        vs = streams(webm.dest, "video")[0]
        assert vs["codec_name"] == "vp9" and [a["codec_name"] for a in streams(webm.dest, "audio")] == ["opus"]
        assert (vs["width"], vs["height"]) == (320, 240), vs  # 480p caps, never upscales
    else:
        print("note: libvpx-vp9 missing, mov->webm skipped")
    [mp4] = convert(items, out, "mp4", {"size": "720"}, only={"take.mov"})
    assert streams(mp4.dest, "video")[0]["codec_name"] == "h264"
    [gif] = convert(items, out, "gif", {"quality": "small"}, only={"clip.mp4"})
    gs = streams(gif.dest, "video")[0]
    assert gs["codec_name"] == "gif" and gs["width"] == 320 and not streams(gif.dest, "audio"), gs

    # images through GdkPixbuf
    for target, fmt in (("webp", "webp"), ("avif", "avif")):
        [jb] = convert(items, out, target, only={"p1.png"})
        info = GdkPixbuf.Pixbuf.get_file_info(jb.dest)
        assert jb.dest.endswith("." + target) and info[0].get_name() in (fmt, "heif/avif") and info[1:] == (64, 48), info
    [rot] = convert(items, out, "png", only={"rot.jpg"})
    r = GdkPixbuf.Pixbuf.new_from_file(rot.dest)
    assert (r.get_width(), r.get_height()) == (32, 64), (r.get_width(), r.get_height())  # EXIF rotation applied
    [jpg] = convert(items, out, "jpg", only={"clear.png"})
    px = GdkPixbuf.Pixbuf.new_from_file(jpg.dest).get_pixels()[:3]
    assert min(px) >= 250, px  # transparent -> white, not black
    [small] = convert(items, out, "ico", {"size": "480"}, only={"p2.png"})
    assert GdkPixbuf.Pixbuf.get_file_info(small.dest)[1:] == (40, 80)

    # many -> one: one PDF per mirrored source folder, named after the folder
    pdf_jobs = convert(items, out, "images-to-pdf")
    got = {os.path.relpath(jb.dest, out): len(jb.sources) for jb in pdf_jobs}
    assert got == {"Mix/Mix.pdf": 2, "Mix/scans/scans.pdf": 2}, got
    scans_pdf = os.path.join(out, "Mix/scans/scans.pdf")
    assert pdf_pages(scans_pdf) == 2 and pdf_pages(os.path.join(out, "Mix/Mix.pdf")) == 2
    loose = scan([j("rot.jpg"), j("clear.png")], None)  # loose files: named after the first one
    [lj] = convert(loose, os.path.join(tmp, "loose"), "images-to-pdf")
    assert lj.dest == os.path.join(tmp, "loose", "clear.pdf") and pdf_pages(lj.dest) == 2

    # one -> many: a folder of pages
    pdfs = scan([scans_pdf, os.path.join(out, "Mix/Mix.pdf")], None)
    [pages] = convert(pdfs, os.path.join(tmp, "pages"), "pdf-to-png", only={"scans.pdf"})
    assert pages.dest == os.path.join(tmp, "pages", "scans")
    assert sorted(os.listdir(pages.dest)) == ["page-001.png", "page-002.png"], os.listdir(pages.dest)
    p1 = GdkPixbuf.Pixbuf.new_from_file(os.path.join(pages.dest, "page-001.png"))
    assert p1.get_width() in (133, 134) and p1.get_height() == 100, (p1.get_width(), p1.get_height())  # 64x48 pt at 150 dpi
    [merged] = convert(pdfs, os.path.join(tmp, "merged"), "merge-pdf")
    assert merged.dest == os.path.join(tmp, "merged", "Mix.pdf") and pdf_pages(merged.dest) == 4, merged.dest

    # cancel and failure leave no .part behind, in many->one and one->many jobs
    bad = os.path.join(tmp, "bad")
    for target, srcs, pre_cancel in (("images-to-pdf", [j("scans/p1.png"), j("scans/p2.png")], True),
                                     ("merge-pdf", [scans_pdf, j("bad.pdf")], False),
                                     ("pdf-to-png", [scans_pdf], True),
                                     ("pdf-to-png", [j("bad.pdf")], False)):
        its = scan(srcs, None)
        [jb] = plan(its, bad, target)
        stop = threading.Event()
        def prog(f, e):
            if pre_cancel:
                stop.set()
        if pre_cancel and target == "pdf-to-png":
            stop.set()  # the tool is killed straight away
        status, msg = run(jb, prog, stop)
        assert status == ("cancelled" if pre_cancel else "failed"), (target, status, msg)
        assert not os.path.exists(jb.dest) and not parts(tmp), (target, parts(tmp))

    # documents through LibreOffice
    if engine._has("soffice"):
        [odt] = convert(items, out, "doc-odt", only={"notes.txt"})
        docs = scan([odt.dest], None)
        assert docs[0].kind == "doc"
        [dpdf] = convert(docs, os.path.join(tmp, "docs"), "doc-pdf")
        assert dpdf.dest == os.path.join(tmp, "docs", "notes.pdf") and pdf_pages(dpdf.dest) == 1
    else:
        print("note: soffice missing, document conversions skipped")

    # a second run skips everything
    assert {run(jb, lambda f, e: None, threading.Event())[0] for jb in pdf_jobs + [rot, jpg, mp3, gif]} == {"skipped"}
    assert not parts(tmp)


def main():
    t_start = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        shoot, out = os.path.join(tmp, "Shoot"), os.path.join(tmp, "out")
        make_fixtures(shoot)

        v = streams(os.path.join(shoot, "phone/vfr.mp4"), "video")[0]
        assert v["r_frame_rate"] != v["avg_frame_rate"], v  # fixture really is VFR

        # 1. classification
        progress = []
        items = scan([shoot], None, on_progress=lambda d, n: progress.append((d, n)))
        by = {os.path.relpath(it.src, shoot): it for it in items}
        assert progress[-1] == (len(items), len(items)), progress
        want = {
            "phone/vfr.mp4": ("video", "reencode", "Shoot/phone/vfr.mov"),
            "phone/vertical.mov": ("video", "reencode", "Shoot/phone/vertical.mov"),
            "audio/song.mp3": ("audio", "to_wav", "Shoot/audio/song.wav"),
            "audio/field.wav": ("audio", "copy", "Shoot/audio/field.wav"),
            "cam/A001.mov": ("video", "fix_audio", "Shoot/cam/A001.mov"),
            "dup/a.mp4": ("video", "reencode", "Shoot/dup/a.mov"),
            "dup/a.mkv": ("video", "reencode", "Shoot/dup/a.mov"),
            "notes.txt": ("doc", "copy", "Shoot/notes.txt"),
            "still.png": ("image", "copy", "Shoot/still.png"),
            "cam/B001.braw": ("other", "copy", "Shoot/cam/B001.braw"),
        }
        assert set(by) == set(want), sorted(by)  # ._A001.mov skipped
        for name, (kind, action, rel) in want.items():
            it = by[name]
            assert (it.kind, it.action, it.rel) == (kind, action, "Shoot/" + name), (name, it.kind, it.action, it.rel)
            assert engine._out_rel(it, TARGETS["resolve-light"]) == rel, (name, rel)
            assert it.ext == os.path.splitext(name)[1]
            assert it.duration > 0 or it.kind not in ("video", "audio"), name
        assert [it.rel for it in items] == sorted(it.rel for it in items)

        # 2. plan: collision suffix, unique dests, refusal to overwrite originals
        jobs = plan(items, out, "resolve-light")
        dests = [os.path.relpath(j.dest, out) for j in jobs]
        assert len(set(dests)) == len(dests) == len(items), dests
        assert "Shoot/dup/a.mov" in dests and ({"Shoot/dup/a_mkv.mov", "Shoot/dup/a_mp4.mov"} & set(dests)), dests
        try:
            plan(items, tmp, "resolve-light")
            raise AssertionError("plan into the parent of Shoot should refuse")
        except ValueError:
            pass
        by["notes.txt"].selected = False
        assert len(plan(items, out, "resolve-light")) == len(items) - 1
        by["notes.txt"].selected = True
        # unticking one of a colliding pair must not hand its name to the other
        by["dup/a.mkv"].selected = False
        assert dict((j.sources[0].src, j.dest) for j in plan(items, out, "resolve-light"))[by["dup/a.mp4"].src] == dict(
            (j.sources[0].src, j.dest) for j in jobs)[by["dup/a.mp4"].src]
        by["dup/a.mkv"].selected = True

        # 3. an output folder inside the dropped folder is not scanned
        inner = os.path.join(shoot, "_out")
        os.makedirs(os.path.join(inner, "Shoot"))
        shutil.copy(os.path.join(shoot, "cam/A001.mov"), os.path.join(inner, "Shoot/A001.mov"))
        again = scan([shoot, os.path.join(shoot, "still.png")], inner)  # also dedupes the loose still
        assert len(again) == len(items) and not any(it.src.startswith(inner) for it in again), [it.src for it in again]
        shutil.rmtree(inner)

        # 4. run every job (light) and check the outputs
        cancel = threading.Event()
        fracs = {}
        for job in jobs:
            status, msg = run(job, lambda f, e, d=job.dest: fracs.setdefault(d, []).append((f, e)), cancel)
            assert status == "done", (job.dest, status, msg)
        assert not parts(out)
        o = lambda rel: os.path.join(out, "Shoot", rel)
        vfr_fr = fracs[o("phone/vfr.mov")]
        assert max(f for f, _ in vfr_fr) > 0.9 and all(0 <= f <= 1 for f, _ in vfr_fr), vfr_fr

        reencoded = [j.dest for j in jobs if j.sources[0].action == "reencode"]
        assert len(reencoded) == 4, reencoded
        for dest in reencoded:
            assert "mov" in engine._probe(dest)["format"]["format_name"], dest
            vs, aus = streams(dest, "video"), streams(dest, "audio")
            assert vs[0]["codec_name"] == "dnxhd" and vs[0]["profile"] == "DNXHR LB", (dest, vs[0])
            assert [a["codec_name"] for a in aus] == ["pcm_s24le"], (dest, aus)

        vv, va = streams(o("phone/vfr.mov"), "video")[0], streams(o("phone/vfr.mov"), "audio")[0]
        assert vv["r_frame_rate"] == vv["avg_frame_rate"], vv  # CFR now
        frame = 1 / engine._num(vv["r_frame_rate"])
        assert abs(float(vv["duration"]) - float(va["duration"])) <= frame + 1e-6, (vv["duration"], va["duration"])

        vert = streams(o("phone/vertical.mov"), "video")[0]
        assert min(vert["width"], vert["height"]) <= 1080 and vert["width"] % 2 == 0, vert
        assert vert["height"] > vert["width"], vert  # still portrait

        src_v = streams(os.path.join(shoot, "cam/A001.mov"), "video")[0]
        a001 = streams(o("cam/A001.mov"))
        av = [s for s in a001 if s["codec_type"] == "video"][0]
        assert av["codec_name"] == "prores" and av["nb_frames"] == src_v["nb_frames"], (av, src_v)
        assert [s["codec_name"] for s in a001 if s["codec_type"] == "audio"] == ["pcm_s24le"]
        assert any(s.get("tags", {}).get("timecode") == "14:13:01:00" for s in a001), a001

        song = streams(o("audio/song.wav"))
        assert [(s["codec_type"], s["codec_name"]) for s in song] == [("audio", "pcm_s24le")], song

        for rel in ("audio/field.wav", "notes.txt", "still.png", "cam/B001.braw"):
            with open(os.path.join(shoot, rel), "rb") as a, open(o(rel), "rb") as b:
                assert a.read() == b.read(), rel

        for job in jobs:  # estimates land in the right ballpark
            ratio = os.path.getsize(job.dest) / estimate_bytes(job)
            assert 0.5 < ratio < 1.5, (job.dest, ratio)

        # full preset: 10-bit HQX at source resolution
        full_dest = os.path.join(tmp, "full", "vertical.mov")
        assert run(rjob(by["phone/vertical.mov"], full_dest, "full"), lambda f, e: None, cancel) == ("done", "")
        fv = streams(full_dest, "video")[0]
        assert (fv["profile"], fv["pix_fmt"], fv["width"], fv["height"]) == ("DNXHR HQX", "yuv422p10le", 1170, 2532), fv
        ratio = os.path.getsize(full_dest) / estimate_bytes(rjob(by["phone/vertical.mov"], full_dest, "full"))
        assert 0.5 < ratio < 1.5, ratio

        # reencode path: timecode survives, PCM audio is stream-copied
        tc_src = os.path.join(tmp, "C001.mov")
        ff(*lavfi("testsrc2=s=320x240:r=25:d=1"), *lavfi("sine=d=1"), "-c:v", "libx264", "-preset", "ultrafast",
           "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", "-timecode", "01:02:03:04", tc_src)
        [tc_item] = scan([tc_src], None)
        tc_dest = os.path.join(tmp, "tc", "C001.mov")
        assert tc_item.action == "reencode" and run(rjob(tc_item, tc_dest, "light"), lambda f, e: None, cancel) == ("done", "")
        tc_out = streams(tc_dest)
        assert any(s.get("tags", {}).get("timecode") == "01:02:03:04" for s in tc_out), tc_out
        assert [s["codec_name"] for s in tc_out if s["codec_type"] == "audio"] == ["pcm_s16le"], tc_out

        # 5. second run skips everything
        assert {run(j, lambda f, e: None, cancel)[0] for j in jobs} == {"skipped"}

        # a failing encode reports ffmpeg's root cause and leaves no .part (DNxHR refuses < 256x120)
        tiny = os.path.join(tmp, "tiny.mp4")
        ff(*lavfi("testsrc2=s=160x96:r=25:d=0.5"), "-c:v", "libx264", "-preset", "ultrafast", tiny)
        status, msg = run(rjob(scan([tiny], None)[0], os.path.join(tmp, "fail", "tiny.mov"), "light"), lambda f, e: None, cancel)
        assert status == "failed" and "too small" in msg, (status, msg)
        assert os.listdir(os.path.join(tmp, "fail")) == []

        # 6. cancel mid-encode
        long_src = os.path.join(tmp, "long.mp4")
        ff(*lavfi("testsrc2=s=1920x1080:r=30:d=10"), *lavfi("sine=d=10"), "-c:v", "libx264", "-preset", "ultrafast",
           "-pix_fmt", "yuv420p", "-c:a", "aac", long_src)
        [long_item] = scan([long_src], None)
        long_dest = os.path.join(tmp, "cancel", "long.mov")
        result, calls = [], []
        def on_prog(f, e):
            calls.append(f)
            cancel.set()
        th = threading.Thread(target=lambda: result.append(run(rjob(long_item, long_dest, "full"), on_prog, cancel)))
        th.start()
        th.join(60)
        assert result == [("cancelled", "")] and len(calls) == 1, (result, calls)
        assert not os.path.exists(long_dest) and not parts(os.path.join(tmp, "cancel"))

        # 8. the other engines: ffmpeg targets, GdkPixbuf, PDF, LibreOffice
        conversions(tmp)

    # 7. frame-rate snapping
    fps = engine._fps
    assert fps("30/1", "2997/100") == "30"
    assert fps("90000/1", "29.98") == "30000/1001"
    assert fps("24000/1001", "24000/1001") == "24000/1001"
    assert fps("60/1", "0/0") == "60"
    assert fps("0/0", "0/0") == "30"
    assert fps("1000/1", "50.2") == "50"
    assert fps("120/1", "27/1") == "25"  # mixed 24+30 fps clip: don't blow it up to 120 fps

    print(f"ALL OK ({time.monotonic() - t_start:.1f} s)")


if __name__ == "__main__":
    main()
