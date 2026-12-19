#!/usr/bin/env python3
"""Sani: a single-instance translation launcher for GNOME."""

import json
import threading
import urllib.error
import urllib.parse
import urllib.request

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk


LANGUAGES = (
    ("ja", "Tiếng Nhật"),
    ("en", "Tiếng Anh"),
    ("zh-CN", "Tiếng Trung"),
    ("vi", "Tiếng Việt"),
)
LANGUAGE_MARKS = {"ja": "日", "en": "EN", "zh-CN": "中", "vi": "VI"}
TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"
DEBOUNCE_MS = 650


def translate(text: str, language: str) -> str:
    """Request one translation and turn service/network failures into readable errors.

    The keyless Google endpoint is convenient for a personal launcher, but it is
    unofficial and may throttle requests. Keep the timeout short so a failed
    request cannot leave a result row waiting indefinitely.
    """
    query = urllib.parse.urlencode(
        {"client": "gtx", "sl": "auto", "tl": language, "dt": "t", "q": text}
    )
    request = urllib.request.Request(
        f"{TRANSLATE_URL}?{query}",
        headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9"},
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 429:
            raise RuntimeError("Dịch vụ đang giới hạn lượt dịch") from error
        raise RuntimeError(f"Lỗi dịch vụ ({error.code})") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise RuntimeError("Không kết nối được dịch vụ dịch") from error
    except (ValueError, TypeError) as error:
        raise RuntimeError("Phản hồi dịch không hợp lệ") from error

    try:
        result = "".join(part[0] or "" for part in payload[0] if part)
    except (IndexError, KeyError, TypeError) as error:
        raise RuntimeError("Phản hồi dịch không hợp lệ") from error
    if not result.strip():
        raise RuntimeError("Không có bản dịch")
    return result


class TranslateApp(Gtk.Application):
    """Keep one GTK process alive and toggle its window on repeated launches."""

    def __init__(self):
        super().__init__(
            application_id="com.trinhquyetchien.QuickTranslate",
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self.window = None
        self.entry = None
        self.rows = {}
        self.timer_id = 0
        self.request_id = 0

    def do_startup(self):
        Gtk.Application.do_startup(self)
        # GNOME starts this command for every shortcut press. Holding the app
        # lets later invocations reach this instance even while it is hidden.
        self.hold()

    def do_command_line(self, command_line):
        """Route a new process invocation to the existing GTK application."""
        self.activate()
        return 0

    def do_activate(self):
        if self.window is None:
            self._build_window()
            self.window.present()
        elif self.window.get_visible():
            self.window.hide()
        else:
            self.window.present()
        if self.window.get_visible():
            self.entry.grab_focus()
            self.entry.select_region(0, -1)

    def _build_window(self):
        """Create the launcher surface and four independently updated rows."""
        self.window = Gtk.ApplicationWindow(application=self)
        self.window.set_title("Sani")
        self.window.set_default_size(760, 550)
        self.window.set_resizable(True)
        self.window.set_decorated(False)
        self.window.connect("close-request", self._hide_on_close)

        css = Gtk.CssProvider()
        css.load_from_data(b"""
            window { background: transparent; }
            .qt-root {
                padding: 18px;
                background: #302b3b;
                border: 1px solid #7e708c;
                border-radius: 18px;
                color: #eeeaf2;
            }
            .qt-search {
                min-height: 62px;
                padding: 0 18px;
                background: #5c5069;
                border: 2px solid #8e7e9e;
                border-radius: 16px;
            }
            .qt-search-icon { color: #e7d98e; margin-right: 12px; }
            .qt-entry, .qt-entry:focus {
                background: transparent;
                border: none;
                box-shadow: none;
                outline: none;
                color: #fff5c3;
                font-size: 19px;
                min-height: 54px;
                padding: 0;
            }
            .qt-keycap {
                color: #d7caaa;
                background: #473e53;
                border: 1px solid #887991;
                border-radius: 7px;
                padding: 5px 8px;
                font-size: 11px;
            }
            .qt-results {
                margin-top: 14px;
                background: #51465e;
                border: 1px solid #81718f;
                border-radius: 16px;
            }
            .qt-section-header { padding: 14px 18px 8px; }
            .qt-section-title { color: #f1df91; font-weight: 700; font-size: 12px; }
            .qt-section-status { color: #c3b5ca; font-size: 11px; }
            .qt-row {
                padding: 12px 18px;
                margin: 2px 8px;
                border-radius: 11px;
                background: #5d526b;
            }
            .qt-row:last-child { margin-bottom: 10px; }
            .qt-mark {
                color: #f4e39c;
                background: #463e54;
                border: 1px solid #8d7996;
                border-radius: 8px;
                min-width: 32px;
                min-height: 32px;
                font-weight: 700;
                font-size: 12px;
            }
            .qt-language { color: #f0df95; font-weight: 700; font-size: 13px; }
            .qt-result { color: #f5f1f4; font-size: 16px; }
            .qt-copy {
                color: #e6dba8;
                background: transparent;
                border: 1px solid transparent;
                border-radius: 8px;
                min-width: 34px;
                min-height: 32px;
            }
            .qt-copy:hover { background: #75677e; border-color: #a28eab; }
            .qt-copy:disabled { opacity: 0.35; }
            .qt-footer { padding: 8px 4px 0; }
            .qt-hint { color: #b8aebc; font-size: 11px; }
            .qt-brand { color: #e2d28d; font-size: 11px; }
        """)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.add_css_class("qt-root")
        handle = Gtk.WindowHandle()
        handle.set_child(root)
        self.window.set_child(handle)

        search = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        search.add_css_class("qt-search")
        root.append(search)
        icon = Gtk.Image.new_from_icon_name("system-search-symbolic")
        icon.add_css_class("qt-search-icon")
        search.append(icon)

        self.entry = Gtk.Entry()
        self.entry.set_placeholder_text("Nhập gì đó để dịch…")
        self.entry.set_hexpand(True)
        self.entry.add_css_class("qt-entry")
        self.entry.connect("changed", self._on_text_changed)
        search.append(self.entry)
        keycap = Gtk.Label(label="CTRL  ALT  SPACE")
        keycap.add_css_class("qt-keycap")
        search.append(keycap)

        results_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        results_card.add_css_class("qt-results")
        results_card.set_vexpand(True)
        root.append(results_card)
        section_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        section_header.add_css_class("qt-section-header")
        results_card.append(section_header)
        section_title = Gtk.Label(label="BẢN DỊCH", xalign=0)
        section_title.add_css_class("qt-section-title")
        section_title.set_hexpand(True)
        section_header.append(section_title)
        status = Gtk.Label(label="TỰ ĐỘNG PHÁT HIỆN NGÔN NGỮ")
        status.add_css_class("qt-section-status")
        section_header.append(status)

        scroller = Gtk.ScrolledWindow()
        scroller.set_vexpand(True)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        results_card.append(scroller)
        list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        scroller.set_child(list_box)

        for code, name in LANGUAGES:
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            row.add_css_class("qt-row")
            header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            mark = Gtk.Label(label=LANGUAGE_MARKS[code])
            mark.add_css_class("qt-mark")
            header.append(mark)
            language = Gtk.Label(label=name, xalign=0)
            language.add_css_class("qt-language")
            language.set_hexpand(True)
            header.append(language)
            copy = Gtk.Button.new_from_icon_name("edit-copy-symbolic")
            copy.add_css_class("qt-copy")
            copy.set_tooltip_text(f"Sao chép bản dịch {name}")
            copy.set_sensitive(False)
            copy.connect("clicked", self._copy_result, code)
            header.append(copy)
            row.append(header)
            result = Gtk.Label(label="—", xalign=0, wrap=True, selectable=True)
            result.add_css_class("qt-result")
            row.append(result)
            list_box.append(row)
            self.rows[code] = (result, copy)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.add_css_class("qt-footer")
        root.append(footer)
        hint = Gtk.Label(label="ESC ẩn cửa sổ   ·   CTRL+Q thoát", xalign=0)
        hint.add_css_class("qt-hint")
        hint.set_hexpand(True)
        footer.append(hint)
        brand = Gtk.Label(label="SANI  ·  4 NGÔN NGỮ")
        brand.add_css_class("qt-brand")
        footer.append(brand)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key_pressed)
        self.window.add_controller(keys)

    def _hide_on_close(self, _window):
        self.window.hide()
        return True

    def _on_key_pressed(self, _controller, keyval, _keycode, state):
        if keyval == Gdk.KEY_Escape:
            self.window.hide()
            return True
        if keyval in (Gdk.KEY_q, Gdk.KEY_Q) and state & Gdk.ModifierType.CONTROL_MASK:
            self.window.destroy()
            self.window = None
            self.release()
            self.quit()
            return True
        return False

    def _copy_result(self, _button, code):
        label, _ = self.rows[code]
        self.window.get_clipboard().set(label.get_text())

    def _on_text_changed(self, entry):
        """Debounce typing and invalidate responses for older input."""
        self.request_id += 1
        if self.timer_id:
            GLib.source_remove(self.timer_id)
            self.timer_id = 0
        text = entry.get_text().strip()
        for label, button in self.rows.values():
            label.set_text("Đang chờ…" if text else "—")
            button.set_sensitive(False)
        if text:
            self.timer_id = GLib.timeout_add(DEBOUNCE_MS, self._start_translation, text, self.request_id)

    def _start_translation(self, text, request_id):
        """Start independent requests without blocking the GTK event loop."""
        self.timer_id = 0
        for code, _name in LANGUAGES:
            label, _button = self.rows[code]
            label.set_text("Đang dịch…")
            threading.Thread(
                target=self._translate_one, args=(text, code, request_id), daemon=True
            ).start()
        return GLib.SOURCE_REMOVE

    def _translate_one(self, text, code, request_id):
        """Run network work off the UI thread, then queue its result on GTK."""
        try:
            result, success = translate(text, code), True
        except RuntimeError as error:
            result, success = str(error), False
        GLib.idle_add(self._show_result, code, request_id, result, success)

    def _show_result(self, code, request_id, result, success):
        """Ignore responses that arrive after the user has edited the query."""
        if request_id == self.request_id and self.window is not None:
            label, button = self.rows[code]
            label.set_text(result)
            button.set_sensitive(success)
        return GLib.SOURCE_REMOVE


if __name__ == "__main__":
    raise SystemExit(TranslateApp().run())
