"""GTK 3 presentation of the same approved desktop flow, in a fresh process."""

import os
import sys
import threading
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pronis_recovery import picker, window


class Desktop(window.Flow):
    """GTK main-thread adapter. Waiting for disk or system actions never blocks redraw."""

    def __init__(self, Gtk, GLib, Pango):
        self.Gtk, self.GLib, self.Pango = Gtk, GLib, Pango
        self.busy = False
        self.page_id = 0
        self.window = Gtk.Window(title=window.assistant.TITLE)
        self.window.set_default_size(620, 640)
        self.window.connect("delete-event", lambda *_: self.busy)
        self.window.connect("destroy", lambda *_: Gtk.main_quit())
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.content.set_border_width(24)
        self.scroll.add(self.content)
        self.window.add(self.scroll)

    def label(self, text):
        label = self.Gtk.Label(label=text, xalign=0)
        label.set_line_wrap(True)
        label.set_line_wrap_mode(self.Pango.WrapMode.WORD_CHAR)
        label.set_max_width_chars(68)
        self.content.pack_start(label, False, False, 0)
        return label

    def text(self, value):
        self.label(value)

    def document(self, value):
        self.label(value).set_selectable(True)

    def page(self, title, body, *, step=0, icon=None, back=None):
        self.page_id += 1
        self.missing = set()
        self.primary = None
        for item in self.content.get_children():
            item.destroy()
        if step:
            self.label(f"Step {step} of 6")
        heading = self.label(title)
        heading.set_markup("<b><big>" + self.GLib.markup_escape_text(title) + "</big></b>")
        self.label(body)
        if back:
            self.button("back", "Back", back)
        if not self.busy:
            self.button("close", "Close setup", self.window.destroy)
        self.scroll.get_vadjustment().set_value(0)

    def render(self, action):
        try:
            action()
        except Exception as error:
            self.failed(error)
        self.window.show_all()

    def button(self, name, label, action, primary=False):
        control = self.Gtk.Button(label=label)
        control.set_name(name)
        control.get_child().set_line_wrap(True)
        control.set_size_request(-1, 38)
        if primary:
            self.primary = control
            control.set_sensitive(not self.missing)
            control.get_style_context().add_class("suggested-action")
        if name == "close":
            control.connect("clicked", lambda *_: action())
            self.content.pack_end(control, False, False, 0)
        else:
            page = self.page_id

            def clicked(button):
                if page == self.page_id and not self.busy and button.get_sensitive():
                    self.render(action)

            control.connect("clicked", clicked)
            self.content.pack_start(control, False, False, 0)

    def row(self, group, item, name=None, callback=None):
        self.label(f"{group} · {item.title}\n{item.detail}")
        if not callback or not name:
            if item.path:
                self.label(item.path).set_selectable(True)
            return
        current = self.label(item.path or "No location chosen")
        if item.path:
            current.set_selectable(True)
        else:
            self.missing.add(name)
        page, Gtk = self.page_id, self.Gtk

        def browse():
            mode = Gtk.FileChooserAction.OPEN if item.kind == "file" else Gtk.FileChooserAction.SELECT_FOLDER
            dialog = Gtk.FileChooserDialog(title=item.title, transient_for=self.window, modal=True, action=mode)
            dialog.set_name("choose-" + name)
            dialog.set_local_only(True)
            dialog.set_select_multiple(False)
            dialog.set_create_folders(name in ("primary", "second", "key-disk"))
            dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Use this location", Gtk.ResponseType.ACCEPT)
            try:
                if dialog.run() == Gtk.ResponseType.ACCEPT and page == self.page_id:
                    path = str(picker.local_choice(dialog.get_filename(), item.kind))
                    callback(path)
                    current.set_text(path)
                    current.set_selectable(True)
                    self.missing.discard(name)
                    if self.primary is not None:
                        self.primary.set_sensitive(not self.missing)
            finally:
                dialog.destroy()

        self.button("browse-" + name, "Choose " + item.title + "…", browse)

    def task(self, label, work, done):
        self.busy = True
        self.page(label, "Working privately. Keep this window open and leave storage connected until this step finishes.")
        spinner = self.Gtk.Spinner()
        self.content.pack_start(spinner, False, False, 0)
        spinner.start()
        self.window.show_all()

        def finish(callback, result):
            self.busy = False
            self.render(lambda: callback(result))
            return False

        def background():
            try:
                result = work()
            except Exception as error:
                self.GLib.idle_add(finish, self.failed, error)
            else:
                self.GLib.idle_add(finish, done, result)

        threading.Thread(target=background).start()


def run():
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk, Pango
    if not Gtk.init_check()[0]:
        raise SystemExit(1)
    window.private_settings(Gtk)
    guide = Desktop(Gtk, GLib, Pango)
    guide.render(guide.start)
    Gtk.main()


if __name__ == "__main__":
    os.umask(0o077)
    run()
