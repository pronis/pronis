"""Local, in-process chooser; GTK and Adwaita are supplied by the owner desktop."""

import os
import threading
from pathlib import Path

from . import policy


def local_choice(value, kind):
    path = Path(value)
    policy.require(value.isprintable() and path.is_absolute() and path.resolve(strict=True) == path,
                   "Use an absolute local path without links.")
    policy.require(path.is_file() if kind == "file" else path.is_dir(),
                   "Select one database file." if kind == "file" else "Select one folder.")
    return path


def children(folder, kind):
    items = []
    with os.scandir(folder) as listing:
        for entry in listing:
            if entry.name.startswith(".") or not entry.name.isprintable() or entry.is_symlink():
                continue
            directory = entry.is_dir(follow_symlinks=False)
            if directory or (kind == "file" and entry.is_file(follow_symlinks=False)):
                items.append((not directory, entry.name))
            if len(items) > 500:
                break
    return sorted(items)


def valid_name(name):
    return bool(name.strip()) and name.isprintable() and not name.startswith(".") and "/" not in name


def create_folder(parent, name, displayed):
    policy.require(valid_name(name))
    local_choice(str(parent), "folder")
    fd = os.open(parent, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        policy.require(os.path.samestat(os.fstat(fd), displayed), "The selected folder changed.")
        os.mkdir(name, mode=0o700, dir_fd=fd)
    finally:
        os.close(fd)
    return parent / name


class Picker:
    """Private directory browser. The stock chooser reports URIs to recent files even when disabled."""

    def __init__(self, desktop, name, item, complete):
        Gtk, Adw = desktop.Gtk, desktop.Adw
        self.desktop, self.item = desktop, item
        self.create_folders = name in ("primary", "second", "key-disk")
        self.selection = None
        self.closing = False
        self.dialog = Adw.Dialog(title=item.title, content_width=510, content_height=535, can_close=False)
        self.dialog.connect("close-attempt", lambda *_: self.cancel())
        self.dialog.set_name("choose-" + name)
        self.dialog.connect("closed", lambda *_: complete(self.selection))
        layout = Adw.ToolbarView()
        self.dialog.set_child(layout)
        bar = Adw.HeaderBar(show_start_title_buttons=False, show_end_title_buttons=False)
        layout.add_top_bar(bar)
        cancel = Gtk.Button(label="Cancel", name="cancel")
        cancel.connect("clicked", lambda *_: self.cancel())
        bar.pack_start(cancel)
        self.select = Gtk.Button(label="Select", name="select")
        self.select.add_css_class("suggested-action")
        self.select.connect("clicked", lambda *_: self.open(select=True))
        bar.pack_end(self.select)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_top=8, margin_start=14,
                       margin_end=14, margin_bottom=14)
        layout.set_content(body)
        places = Gtk.Box(spacing=8, homogeneous=True)
        body.append(places)
        drives = Path("/run/media")
        if not drives.is_dir():
            drives = Path("/media")
        for key, title, folder in (("home", "Home", Path.home()), ("drives", "Drives", drives),
                                   ("root", "Computer", Path("/"))):
            button = Gtk.Button(label=title, name=key)
            button.add_css_class("flat")
            button.connect("clicked", lambda _, path=folder: self.open(path))
            places.append(button)
        controls = Gtk.Box(spacing=6)
        body.append(controls)
        up = Gtk.Button(icon_name="go-up-symbolic", tooltip_text="Parent folder", name="up")
        up.connect("clicked", lambda *_: self.open(self.folder.parent))
        controls.append(up)
        self.entry = Gtk.Entry(name="location", hexpand=True, width_chars=5, placeholder_text="Local path")
        self.entry.connect("activate", lambda *_: self.open())
        controls.append(self.entry)
        go = Gtk.Button(icon_name="go-next-symbolic", tooltip_text="Open folder", name="go")
        go.connect("clicked", lambda *_: self.open())
        controls.append(go)
        if self.create_folders:
            new = Gtk.Button(icon_name="folder-new-symbolic", tooltip_text="New folder", name="new-folder")
            new.connect("clicked", lambda *_: self.new_folder())
            controls.append(new)
        self.hint = desktop.label("", "caption")
        body.append(self.hint)
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        body.append(self.scroll)
        self.folder, self.displayed = Path.home(), None
        initial = Path(item.path) if item.path else self.folder
        self.open(initial.parent if item.path and item.kind == "file" else initial)

    def present(self):
        self.dialog.present(self.desktop.window)

    def cancel(self):
        # Invalidate queued reads before the close animation, including on Escape.
        self.closing = True
        self.selection = None
        self.dialog.force_close()

    def new_folder(self):
        if not self.displayed or self.entry.get_text() != str(self.folder) or not self.select.get_sensitive():
            self.hint.set_text("Open the parent folder before creating a new one.")
            return
        panel = self.desktop.Adw.AlertDialog(heading="New folder", body="Create a private folder here:")
        Gtk = self.desktop.Gtk
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.append(self.desktop.label(str(self.folder), "caption"))
        entry = Gtk.Entry(name="folder-name", placeholder_text="Folder name")
        box.append(entry)
        panel.set_extra_child(box)
        panel.add_response("cancel", "Cancel")
        panel.add_response("create", "Create")
        panel.set_response_enabled("create", False)
        panel.set_close_response("cancel")

        def changed(field):
            name = field.get_text()
            panel.set_response_enabled("create", valid_name(name))

        def respond(_, answer):
            if answer == "create" and self.desktop.picker is self:
                self.open(self.folder / entry.get_text(), create=True)

        entry.connect("changed", changed)
        panel.connect("response", respond)
        panel.present(self.dialog)

    def open(self, path=None, select=False, create=False):
        value = str(path) if path else self.entry.get_text()
        if self.closing or not self.select.get_sensitive():
            return
        self.select.set_sensitive(False)
        self.hint.set_text("Checking location…")
        self.entry.set_text(value)
        self.entry.set_position(-1)

        def read():
            try:
                if create:
                    policy.require(self.create_folders and Path(value).parent == self.folder)
                    target = create_folder(self.folder, Path(value).name, self.displayed)
                else:
                    target = local_choice(value, self.item.kind if select else "folder")
                displayed = target.stat()
                items = [] if select else children(target, self.item.kind)
            except (OSError, RuntimeError, ValueError):
                self.desktop.GLib.idle_add(self.finish, value, None, select, [])
            else:
                self.desktop.GLib.idle_add(self.finish, value, target, select, items, displayed)

        threading.Thread(target=read, daemon=True).start()

    def finish(self, value, target, select, items, displayed=None):
        if self.closing or self.desktop.picker is not self:
            return False
        self.select.set_sensitive(True)
        if self.entry.get_text() != value:
            self.hint.set_text("Press Enter to open a folder, or Select to use the typed path.")
        elif not target:
            self.hint.set_text("Check the location and access. Use an existing local " + self.item.kind + " without links.")
        elif select:
            self.closing = True
            self.selection = str(target)
            self.dialog.force_close()
        else:
            self.folder, self.displayed = target, displayed
            self.populate(items)
        return False

    def populate(self, items):
        Gtk = self.desktop.Gtk
        hint = "Choose a file." if self.item.kind == "file" else "Open a folder, then select it."
        self.hint.set_text(hint + (" First 500 shown. Type a full path for others." if len(items) > 500 else ""))
        box = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        box.add_css_class("boxed-list")
        box.set_placeholder(self.desktop.label("No matching items", "dim-label", center=True))
        for file, name in items[:500]:
            row = Gtk.ListBoxRow()
            line = Gtk.Box(spacing=12, margin_start=14, margin_end=14, margin_top=12, margin_bottom=12)
            line.append(Gtk.Image(icon_name="text-x-generic-symbolic" if file else "folder-symbolic"))
            line.append(self.desktop.label(name))
            row.set_child(line)
            box.append(row)

        def activate(_, row):
            file, name = items[row.get_index()]
            self.open(self.folder / name, select=file)

        box.connect("row-activated", activate)
        self.scroll.set_child(box)
        self.scroll.get_vadjustment().set_value(0)
