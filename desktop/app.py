#!/usr/bin/python3
"""Transmute: drop files in, pick what they should become."""
import ctypes
import functools
import glob
import json
import os
import shutil
import signal
import sys
import threading
import time
import traceback
from collections import Counter

# Import engine.py from next to this file, even when launched from a .desktop file.
HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango

import engine

SETTINGS = os.path.join(GLib.get_user_config_dir(), "transmute", "settings.json")
BADGE = {"ready": "Ready", "converting": "Converting", "done": "Done", "skipped": "Skipped",
         "failed": "Failed", "unsupported": "Can't convert"}
# each state's drawn mark and its colour (docs/design-direction.md, "States"); converting shows the fringe bar instead
MARK = {"ready": "#526173", "done": "#0B7458", "skipped": "#526173", "failed": "#BE2F64", "unsupported": "#9A5B00"}
fmt_size = GLib.format_size


def register_fonts():
    """Instrument Sans from ./fonts, for this process only. Silently falls back to the system font.
    TTF, not WOFF2: fontconfig accepts WOFF2 but Pango/HarfBuzz then drops it from the font map."""
    try:
        fc = ctypes.CDLL("libfontconfig.so.1")
        fc.FcConfigAppFontAddFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        for path in sorted(glob.glob(os.path.join(HERE, "fonts", "*.ttf"))):
            fc.FcConfigAppFontAddFile(None, path.encode())
    except (OSError, AttributeError):
        pass


def load_css(text=None, path=None):
    p = Gtk.CssProvider()
    if path:
        p.load_from_path(path)
    elif hasattr(p, "load_from_string"):  # GTK 4.12+
        p.load_from_string(text)
    else:
        p.load_from_data(text, -1)
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), p, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def load_settings(targets):
    s = {"output_dir": os.path.expanduser("~/Videos/Transmute"), "target": "resolve-light",
         "quality": "balanced", "size": "original"}
    try:
        with open(SETTINGS) as f:
            data = json.load(f)
        s.update({k: data[k] for k in s if isinstance(data.get(k), str) and data[k]})
    except (OSError, ValueError, AttributeError):
        pass  # missing or corrupt: keep defaults
    ids = [t["id"] for t in targets]
    if s["target"] not in ids:
        s["target"] = "resolve-light" if "resolve-light" in ids else (ids[0] if ids else "")
    for k in ("quality", "size"):
        if s[k] not in [o["id"] for o in engine.CATALOG["options"][k]]:
            s[k] = {"quality": "balanced", "size": "original"}[k]
    return s


def save_settings(s):
    try:
        os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
        with open(SETTINGS, "w") as f:
            json.dump(s, f, indent=2)
    except OSError as e:
        print(f"transmute: could not save settings: {e}", file=sys.stderr)


def existing_ancestor(path):
    while not os.path.isdir(path) and os.path.dirname(path) != path:
        path = os.path.dirname(path)
    return path


def fmt_time(s):
    s = int(s)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def button(label, callback, *css, tooltip=None):
    b = Gtk.Button(label=label, css_classes=["btn", *css], tooltip_text=tooltip)
    b.connect("clicked", callback)
    return b


def chip(label, group=None, css=("chip", "opt"), child=None, tooltip=None):
    b = Gtk.ToggleButton(css_classes=list(css), tooltip_text=tooltip)
    if child:
        b.set_child(child)
    else:
        b.set_label(label)
    if group:
        b.set_group(group)
    return b


def flow():
    return Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=8, row_spacing=8,
                       max_children_per_line=30, homogeneous=False, css_classes=["chips"])


def clear_box(box):
    """remove_all() is GTK 4.12+; this works on 4.10."""
    while child := box.get_first_child():
        box.remove(child)


@functools.lru_cache(maxsize=None)  # rows share textures, so a folder of thousands decodes each mark once
def texture(name, color, size):
    """A drawn stroke icon from art/icons, tinted by swapping currentColor (GTK's symbolic recolouring fills strokes)."""
    with open(os.path.join(HERE, "art", "icons", f"{name}.svg"), "rb") as f:
        svg = f.read().replace(b"currentColor", color.encode())
    loader = GdkPixbuf.PixbufLoader()
    loader.set_size(size * 2, size * 2)  # 2x, so it stays crisp on HiDPI
    loader.write(svg)
    loader.close()
    return Gdk.Texture.new_for_pixbuf(loader.get_pixbuf())


def icon(name, color="#1E2A38", size=20):
    return Gtk.Image(paintable=texture(name, color, size), pixel_size=size, accessible_role=Gtk.AccessibleRole.PRESENTATION)


def short(t):
    """What a target makes, in a word: MP3, PDF, PNG…"""
    return t["ext"][1:].upper() if t["engine"] == "pdf" else t["label"]


class Badge(Gtk.Box):
    def __init__(self):
        super().__init__(spacing=8, valign=Gtk.Align.CENTER, css_classes=["badge"])
        self.mark = icon("ready", MARK["ready"], 16)
        self.append(self.mark)
        self.label = Gtk.Label()
        self.append(self.label)
        self.set_state("ready")

    def set_state(self, state, text=None, tooltip=None):
        self.state = state
        self.set_css_classes(["badge", state])
        self.mark.set_visible(state in MARK)
        if state in MARK:
            self.mark.set_from_paintable(texture(state, MARK[state], 16))
        self.label.set_label(text or BADGE[state])
        self.set_tooltip_text(tooltip)


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Transmute", default_width=980, default_height=780)
        self.add_css_class("transmute")
        self.targets = engine.available_targets()
        self.by_id = {t["id"]: t for t in self.targets}
        self.settings = load_settings(self.targets)
        self.items = []
        self.rows = {}  # item.src -> (row, check, progress bar, badge)
        self.type_checks = {}  # ext -> chip
        self.pending = []  # paths added while a scan is running
        self.scanning = self.running = self.syncing = self.closing = False
        self.cancel = threading.Event()
        self.worker = None

        # header: brand + add / clear
        header = Adw.HeaderBar(show_title=False)
        brand = Gtk.Box(spacing=8, margin_start=8)
        brand.append(Gtk.Image(file=os.path.join(HERE, "art", "mark.svg"), pixel_size=32, accessible_role=Gtk.AccessibleRole.PRESENTATION))
        brand.append(Gtk.Label(label="Transmute", css_classes=["brand"]))
        header.pack_start(brand)
        self.add_files_btn = button("Add Files", self.pick_files, tooltip="Add files to convert")
        self.add_folder_btn = button("Add Folder", self.pick_folder, tooltip="Add a whole folder, subfolders included")
        self.clear_btn = button("Clear", self.clear, tooltip="Remove every file from the list")
        for b in (self.clear_btn, self.add_folder_btn, self.add_files_btn):
            header.pack_end(b)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.stack.add_named(self.build_empty(), "empty")
        self.stack.add_named(self.build_scan(), "scan")
        self.stack.add_named(self.build_list(), "list")
        self.toasts = Adw.ToastOverlay(child=self.stack)
        view = Adw.ToolbarView(content=self.toasts)
        view.add_top_bar(header)
        self.set_content(view)

        drop = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drop.connect("drop", lambda _t, value, _x, _y: self.add_paths([f.get_path() for f in value.get_files()]))
        self.add_controller(drop)
        self.connect("close-request", self.on_close)
        self.show_output()
        self.select_target(self.settings["target"])
        self.rebuild()

    # ---- building -------------------------------------------------------------------------------------------

    def build_empty(self):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, css_classes=["drop"])
        card.append(icon("upload", size=64))
        card.append(Gtk.Label(label="Drop anything here", css_classes=["h1"], margin_top=8))
        card.append(Gtk.Label(label="Video, audio, images, PDFs and documents. Pick what it should become.",
                              css_classes=["muted"], wrap=True, justify=Gtk.Justification.CENTER))
        buttons = Gtk.Box(spacing=16, halign=Gtk.Align.CENTER, margin_top=16)
        buttons.append(button("Add Files", self.pick_files, "primary", "big", tooltip="Add files to convert"))
        buttons.append(button("Add Folder", self.pick_folder, "big", tooltip="Add a whole folder, subfolders included"))
        card.append(buttons)
        page = Gtk.Box(css_classes=["emptypage"])  # carries the static cloud wash
        page.append(Adw.Clamp(maximum_size=720, child=card, valign=Gtk.Align.CENTER, hexpand=True, margin_start=32,
                              margin_end=32, margin_top=32, margin_bottom=32))
        return page

    def build_scan(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        # Gtk.Spinner, not Adw.Spinner: keeps libadwaita 1.5 (Ubuntu 24.04 LTS) working
        page.append(Gtk.Spinner(spinning=True, width_request=48, height_request=48))
        self.scan_label = Gtk.Label(label="Scanning…", css_classes=["muted"])
        page.append(self.scan_label)
        return page

    def build_turn_into(self):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, css_classes=["card"])
        card.append(Gtk.Label(label="Turn into", xalign=0, css_classes=["h3"]))

        cats = [c for c in engine.CATALOG["categories"] if any(t["category"] == c["id"] for t in self.targets)]
        seg = Gtk.Box(spacing=4, css_classes=["segmented"], halign=Gtk.Align.START)
        self.cat_buttons, first = {}, None
        for c in cats:
            inner = Gtk.Box(spacing=8)
            inner.append(icon(c["id"]))
            inner.append(Gtk.Label(label=c["label"]))
            b = chip(None, first, ("seg",), inner, c["blurb"])
            b.update_property([Gtk.AccessibleProperty.LABEL], [c["label"]])
            b.connect("toggled", self.on_category, c["id"])
            seg.append(b)
            self.cat_buttons[c["id"]] = b
            first = first or b
        scroller = Gtk.ScrolledWindow(child=seg, vscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True)
        card.append(scroller)

        self.format_box = flow()
        card.append(self.format_box)

        self.option_rows, self.option_chips = {}, {}
        for key, title in (("quality", "Quality"), ("size", "Size")):
            row = Gtk.Box(spacing=8)
            row.append(Gtk.Label(label=title, css_classes=["field"], width_chars=8, xalign=0))
            group = None
            for o in engine.CATALOG["options"][key]:
                b = chip(o["label"], group, tooltip=f"{title}: {o['label']}")
                b.set_active(self.settings[key] == o["id"])
                b.connect("toggled", self.on_option, key, o["id"])
                row.append(b)
                self.option_chips[key, o["id"]] = b
                group = group or b
            card.append(row)
            self.option_rows[key] = row

        self.about = Gtk.Label(xalign=0, wrap=True, css_classes=["muted", "small"])
        card.append(self.about)
        return card

    def build_list(self):
        files = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, css_classes=["card"])
        head = Gtk.Box(spacing=8)
        head.append(Gtk.Label(label="Files", xalign=0, css_classes=["h3"]))
        self.count_label = Gtk.Label(xalign=0, hexpand=True, css_classes=["muted", "small", "num"])
        head.append(self.count_label)
        files.append(head)
        self.types_box = flow()
        files.append(self.types_box)
        self.files_box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["rows"])
        files.append(self.files_box)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24,
                          margin_top=24, margin_bottom=24, margin_start=24, margin_end=24)
        content.append(self.build_turn_into())
        content.append(files)

        self.folder_btn = button("", self.pick_output)
        self.space_label = Gtk.Label(hexpand=True, xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["muted", "num"])
        self.stop_btn = button("Stop", self.stop, "danger", "big", tooltip="Stop after cancelling the current file")
        self.convert_btn = button("Convert", self.convert, "primary", "big", tooltip="Convert the ticked files")
        self.overall = Gtk.ProgressBar(show_text=True, visible=False, css_classes=["pill"])
        controls = Gtk.Box(spacing=16)
        for w in (self.folder_btn, self.space_label, self.stop_btn, self.convert_btn):
            controls.append(w)
        bottom = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, css_classes=["savebar"])
        bottom.append(Adw.Clamp(maximum_size=1000, child=controls))
        bottom.append(Adw.Clamp(maximum_size=1000, child=self.overall))
        page = Adw.ToolbarView(content=Gtk.ScrolledWindow(vexpand=True, child=Adw.Clamp(maximum_size=1000, child=content)))
        page.add_bottom_bar(bottom)
        return page

    # ---- helpers ----------------------------------------------------------------------------------------------

    def idle(self, fn, *args):
        """Run fn on the main loop from a worker thread; dropped once the window is closing."""
        def call():
            if not self.closing:
                fn(*args)
        GLib.idle_add(call)  # call() returns None, so it runs exactly once

    def alert(self, heading, body):
        dialog = Adw.AlertDialog(heading=heading, body=body)
        dialog.add_response("ok", "OK")
        dialog.present(self)

    def toast(self, text):
        self.toasts.add_toast(Adw.Toast(title=GLib.markup_escape_text(text)))

    @property
    def target(self):
        return self.by_id.get(self.settings["target"])

    def opts(self):
        return {"quality": self.settings["quality"], "size": self.settings["size"]}

    def plan(self):
        return engine.plan(self.items, self.settings["output_dir"], self.settings["target"], self.opts())

    def sync_controls(self):
        idle = not (self.running or self.scanning)
        for w in (self.add_files_btn, self.add_folder_btn, self.clear_btn):
            w.set_sensitive(idle)
        for w in (self.folder_btn, *self.cat_buttons.values(), *self.option_chips.values(),
                  *self.type_checks.values(), *(r[1] for r in self.rows.values())):
            w.set_sensitive(not self.running)
        child = self.format_box.get_first_child()
        while child:
            child.set_sensitive(not self.running)
            child = child.get_next_sibling()
        self.stop_btn.set_visible(self.running)
        self.update_convert()

    def update_convert(self):
        try:
            ok = bool(self.target and self.plan())
        except ValueError:
            ok = True  # let Convert explain why it can't
        self.convert_btn.set_sensitive(ok and not (self.running or self.scanning))

    def update_space(self):
        free = shutil.disk_usage(existing_ancestor(self.settings["output_dir"])).free
        try:
            need = fmt_size(sum(engine.estimate_bytes(j) for j in self.plan())) if self.target else "0 bytes"
        except ValueError:
            need = "?"
        self.space_label.set_label(f"≈ {need} needed · {fmt_size(free)} free")
        n = len(self.items)
        self.count_label.set_label(f"{sum(i.selected and self.accepts(i) for i in self.items)} of {n} ticked")
        self.sync_controls()

    def accepts(self, item):
        return bool(self.target) and engine.accepts(item, self.target)

    def show_output(self):
        path = self.settings["output_dir"]
        self.folder_btn.set_child(Adw.ButtonContent(icon_name="folder-symbolic", label=os.path.basename(path.rstrip("/")) or path))
        self.folder_btn.set_tooltip_text(f"Output folder: {path}")

    # ---- target picking ---------------------------------------------------------------------------------------

    def select_target(self, tid):
        t = self.by_id.get(tid)
        if not t:
            return
        self.settings["target"] = tid
        b = self.cat_buttons[t["category"]]
        if b.get_active():
            self.fill_formats(t["category"])
        else:
            b.set_active(True)  # on_category fills the chips

    def on_category(self, b, cid):
        if not b.get_active():
            return
        t = self.target
        if not t or t["category"] != cid:
            self.settings["target"] = next(x["id"] for x in self.targets if x["category"] == cid)
        self.fill_formats(cid)

    def fill_formats(self, cid):
        clear_box(self.format_box)
        group = None
        for t in (x for x in self.targets if x["category"] == cid):
            b = chip(t["label"], group, ("chip", "fmt"), tooltip=t["about"])
            b.set_active(t["id"] == self.settings["target"])
            b.connect("toggled", self.on_format, t["id"])
            self.format_box.append(b)
            group = group or b
        self.target_changed()

    def on_format(self, b, tid):
        if b.get_active() and tid != self.settings["target"]:
            self.settings["target"] = tid
            self.target_changed()

    def on_option(self, b, key, oid):
        if b.get_active() and self.settings[key] != oid:
            self.settings[key] = oid
            save_settings(self.settings)
            self.update_space()

    def target_changed(self):
        t = self.target
        save_settings(self.settings)
        applies = engine.options_for(t) if t else []
        for key, row in self.option_rows.items():
            row.set_visible(key in applies)
        self.about.set_label(t["about"] if t else "Nothing this computer can convert to. Install ffmpeg.")
        self.refresh_rows()

    def refresh_rows(self):
        """Grey out and untick (without forgetting the tick) every file the target can't take."""
        self.syncing = True
        for item in self.items:
            row, check, bar, badge = self.rows[item.src]
            ok = self.accepts(item)
            row.set_sensitive(ok)
            row.set_subtitle(self.hint(item))
            check.set_active(item.selected and ok)
            bar.set_visible(False)
            badge.set_state("ready" if ok else "unsupported")  # results of the last target no longer apply
        self.syncing = False
        self.update_space()

    # ---- adding files -----------------------------------------------------------------------------------------

    def pick_files(self, _b):
        def done(dialog, res):
            try:
                files = dialog.open_multiple_finish(res)
            except GLib.Error:
                return  # dismissed
            self.add_paths([f.get_path() for f in files])
        Gtk.FileDialog(title="Add Files").open_multiple(self, None, done)

    def pick_folder(self, _b):
        def done(dialog, res):
            try:
                folder = dialog.select_folder_finish(res)
            except GLib.Error:
                return
            self.add_paths([folder.get_path()])
        Gtk.FileDialog(title="Add Folder").select_folder(self, None, done)

    def add_paths(self, paths):
        paths = [p for p in paths if p]  # non-local files have no path
        if self.running:
            # the worker is using the current rows; adding would rebuild them under it
            self.toast("Busy converting — add more when it finishes")
            return False
        self.pending += paths
        if self.pending and not self.scanning:
            self.start_scan()
        return True

    def start_scan(self):
        paths, self.pending = self.pending, []
        self.scanning = True
        self.scan_label.set_label("Scanning…")
        self.stack.set_visible_child_name("scan")
        self.sync_controls()
        out = self.settings["output_dir"]

        def work():
            try:
                items = engine.scan(paths, out, lambda done, total: self.idle(self.scan_label.set_label, f"Scanning… {done} of {total}"))
                self.idle(self.scan_done, items, None)
            except Exception as e:  # keep the UI from hanging on the scan page
                traceback.print_exc()
                self.idle(self.scan_done, [], str(e))
        # shortcut: scan has no cancel; closing mid-scan exits only after engine's probe pool drains its queue
        threading.Thread(target=work, daemon=True).start()

    def scan_done(self, items, error):
        self.scanning = False
        known = {i.src for i in self.items}
        added = 0
        for item in items:
            if item.src not in known:
                known.add(item.src)
                self.items.append(item)
                added += 1
        if error:
            self.alert("Scan failed", error)
        elif not added:
            self.toast("No new files found")
        if self.pending:
            self.start_scan()
        else:
            self.rebuild()

    def clear(self, _b):
        self.items = []
        self.overall.set_visible(False)
        self.rebuild()

    def rebuild(self):
        clear_box(self.types_box)
        clear_box(self.files_box)
        self.rows.clear()
        self.type_checks.clear()
        by_ext = {}
        for item in self.items:
            by_ext.setdefault(item.ext, []).append(item)
        for ext, items in by_ext.items():
            b = chip(f"{(ext[1:] or 'no extension').upper()} · {len(items)}",
                     tooltip=f"Include or skip every {ext or 'extensionless'} file")
            b.set_active(any(i.selected for i in items))
            b.connect("toggled", self.on_type_toggled, ext)
            self.types_box.append(b)
            self.type_checks[ext] = b
        for item in self.items:
            check = Gtk.CheckButton(active=item.selected, valign=Gtk.Align.CENTER)
            check.update_property([Gtk.AccessibleProperty.LABEL], [f"Include {item.rel}"])
            check.connect("toggled", self.on_item_toggled, item)
            bar = Gtk.ProgressBar(visible=False, valign=Gtk.Align.CENTER, width_request=120, css_classes=["thin"])
            badge = Badge()
            row = Adw.ActionRow(title=item.rel, use_markup=False, activatable_widget=check)
            row.add_prefix(check)
            row.add_suffix(bar)
            row.add_suffix(badge)
            self.files_box.append(row)
            self.rows[item.src] = (row, check, bar, badge)
        self.stack.set_visible_child_name("list" if self.items else "empty")
        self.refresh_rows()

    def hint(self, item):
        t = self.target
        if not t:
            return ""
        if not engine.accepts(item, t):
            return f"Can't become {short(t)}"
        if t["engine"] == "resolve":
            parts = [engine.ACTION_LABELS.get(item.action, item.action)]
        elif t.get("shape") == "many-to-one":
            parts = [f"Joins into one {short(t)} per folder"]
        elif t.get("shape") == "one-to-many":
            parts = [f"Each page becomes a {short(t)}"]
        else:
            parts = [f"Becomes {short(t)}"]
        try:
            parts.append(fmt_size(os.path.getsize(item.src)))
        except OSError:
            pass
        if item.duration and item.kind in ("video", "audio"):
            parts.append(fmt_time(item.duration))
        return " · ".join(parts)

    def on_type_toggled(self, b, ext):
        if self.syncing:
            return
        self.syncing = True  # row handlers below must not echo back into this chip
        for item in self.items:
            if item.ext == ext:
                item.selected = b.get_active()
                self.rows[item.src][1].set_active(item.selected and self.accepts(item))
        self.syncing = False
        self.update_space()

    def on_item_toggled(self, check, item):
        if self.syncing:
            return
        item.selected = check.get_active()
        self.syncing = True
        self.type_checks[item.ext].set_active(any(i.selected for i in self.items if i.ext == item.ext))
        self.syncing = False
        self.update_space()

    def pick_output(self, _b):
        def done(dialog, res):
            try:
                path = dialog.select_folder_finish(res).get_path()
            except GLib.Error:
                return
            if path:
                self.settings["output_dir"] = path
                save_settings(self.settings)
                self.show_output()
                self.update_space()
        start = Gio.File.new_for_path(existing_ancestor(self.settings["output_dir"]))
        Gtk.FileDialog(title="Choose Output Folder", initial_folder=start).select_folder(self, None, done)

    # ---- converting -------------------------------------------------------------------------------------------

    def convert(self, _b):
        out = self.settings["output_dir"]
        try:
            jobs = self.plan()
        except ValueError as e:
            self.alert("Can't convert", str(e))
            return
        if not jobs:
            return
        # outputs that already exist will be skipped, so they need no space
        need = sum(engine.estimate_bytes(j) for j in jobs if not os.path.exists(j.dest))
        free = shutil.disk_usage(existing_ancestor(out)).free
        if need > free:
            self.alert("Not enough disk space",
                       f"This needs about {fmt_size(need)}, but only {fmt_size(free)} is free for {out}.")
            return
        for job in jobs:
            for item in job.sources:
                _row, _check, bar, badge = self.rows[item.src]
                bar.set_visible(False)
                badge.set_state("ready")
        self.running = True
        self.cancel.clear()
        self.overall.set_fraction(0)
        self.overall.set_text(f"File 1 of {len(jobs)}")
        self.overall.set_visible(True)
        self.sync_controls()
        self.worker = threading.Thread(target=self.work, args=(jobs, out))
        self.worker.start()

    def work(self, jobs, out):
        counts = Counter()
        for n, job in enumerate(jobs):
            if self.cancel.is_set():
                break
            last = 0.0

            def progress(frac, eta, n=n, job=job):
                nonlocal last
                if time.monotonic() - last >= 0.1:  # at most ~10 UI updates a second
                    last = time.monotonic()
                    self.idle(self.job_progress, n, len(jobs), job, frac, eta)
            self.idle(self.job_progress, n, len(jobs), job, 0.0, None)
            try:
                status, msg = engine.run(job, progress, self.cancel)
            except Exception as e:  # an engine bug on one file must not kill the batch
                traceback.print_exc()
                status, msg = "failed", str(e)
            counts[status] += 1
            self.idle(self.job_done, job, status, msg)
        self.idle(self.finished, counts, out)

    def job_progress(self, n, total, job, frac, eta):
        frac = min(max(frac, 0.0), 1.0)
        for item in job.sources:
            _row, _check, bar, badge = self.rows[item.src]
            bar.set_visible(True)
            bar.set_fraction(frac)
            badge.set_state("converting")
        text = f"File {n + 1} of {total} · {int(frac * 100)}%"
        if eta is not None:
            text += f" · ~{round(eta / 60)} min left on this file" if eta >= 60 else f" · ~{int(eta)} s left on this file"
        self.overall.set_fraction((n + frac) / total)
        self.overall.set_text(text)

    def job_done(self, job, status, msg):
        msg = (msg or "").strip()
        for item in job.sources:
            _row, _check, bar, badge = self.rows[item.src]
            bar.set_visible(False)
            if status == "failed":
                badge.set_state("failed", tooltip=msg or "unknown error")
            elif status == "skipped":
                badge.set_state("skipped", tooltip=f"{os.path.basename(job.dest)} already exists")
            elif status == "done":
                badge.set_state("done", tooltip=job.dest)
            else:
                badge.set_state("ready", tooltip="Stopped before it finished")

    def finished(self, counts, out):
        self.running = False
        stopped = self.cancel.is_set()
        text = f"{counts['done']} converted · {counts['skipped']} skipped · {counts['failed']} failed"
        if stopped:
            text += " · stopped"
        else:
            self.overall.set_fraction(1)
        self.overall.set_text(text)
        toast = Adw.Toast(title=text, button_label="Open Folder")
        toast.connect("button-clicked", lambda _t: self.open_folder(out))
        self.toasts.add_toast(toast)
        self.sync_controls()

    def open_folder(self, path):
        try:
            Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(path).get_uri(), None)
        except GLib.Error as e:
            self.alert("Couldn't open folder", e.message)

    def stop(self, _b):
        self.cancel.set()  # the running job kills its tool and removes its own temp; no further jobs start
        self.overall.set_text("Stopping…")

    def on_close(self, _w):
        # never leave ffmpeg / soffice orphaned: cancel and wait for the worker before the window goes
        self.closing = True
        self.cancel.set()
        if self.worker:
            self.worker.join()
        return False


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id="local.transmute", flags=Gio.ApplicationFlags.HANDLES_OPEN)

    def do_startup(self):
        Adw.Application.do_startup(self)
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)  # the design is light-only
        load_css(path=os.path.join(HERE, "style.css"))
        if (Gtk.get_major_version(), Gtk.get_minor_version()) >= (4, 16):  # libadwaita 1.6+ styles with --vars
            load_css(":root { --accent-bg-color: #5B47E0; --accent-color: #5B47E0; --accent-fg-color: #FFFFFF; }")

    def window(self):
        win = self.get_active_window()
        if not win:
            win = Window(self)
            win.present()
            errors = []
            for tool in ("ffmpeg", "ffprobe"):
                try:
                    engine.find_tool(tool)
                except FileNotFoundError as e:
                    errors.append(str(e))
            if errors:
                win.alert("Missing tools", "\n\n".join(errors) + "\n\nVideo and audio targets are hidden until then.")
        win.present()
        return win

    def do_activate(self):
        self.window()

    def do_open(self, files, n_files, hint):
        self.window().add_paths([f.get_path() for f in files])

    def on_signal(self):
        # Ctrl+C / kill go through close-request too, so a running tool is stopped first
        win = self.get_active_window()
        if win:
            win.close()
        else:
            self.quit()
        return GLib.SOURCE_CONTINUE


def main():
    GLib.set_prgname("transmute")  # WM_CLASS, so the dock matches transmute.desktop
    register_fonts()  # before anything creates the Pango font map
    app = App()
    for sig in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, app.on_signal)
    return app.run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
