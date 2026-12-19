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

from furigana import furigana_segments
from pinyin import pinyin_line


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
        self.send_button = None
        self.rows = {}
        self.translations = {}
        self.japanese_ruby = None
        self.chinese_pinyin = None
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
                background: rgba(69, 36, 41, 0.82);
                backdrop-filter: blur(24px);
                border: 1px solid #b77d7f;
                border-radius: 18px;
                color: #fff0ea;
            }
            .qt-search {
                min-height: 62px;
                padding: 0 18px;
                background: rgba(138, 79, 82, 0.62);
                backdrop-filter: blur(16px);
                border: 2px solid #d39491;
                border-radius: 16px;
            }
            .qt-search-icon { color: #ffd1c3; margin-right: 12px; }
            .qt-entry, .qt-entry:focus {
                background: transparent;
                border: none;
                box-shadow: none;
                outline: none;
                color: #fff5f0;
                font-size: 19px;
                min-height: 54px;
                padding: 0;
            }
            .qt-send {
                color: #fff4ee;
                background: #be716f;
                border: 1px solid #edaaa1;
                border-radius: 10px;
                min-width: 40px;
                min-height: 38px;
            }
            .qt-send:hover { background: #d48780; }
            .qt-send:disabled { opacity: 0.45; }
            .qt-send image { color: #fff4ee; }
            .qt-results {
                margin-top: 14px;
                background: rgba(102, 55, 61, 0.68);
                backdrop-filter: blur(20px);
                border: 1px solid #ad777b;
                border-radius: 16px;
            }
            .qt-section-header { padding: 14px 18px 8px; }
            .qt-section-title { color: #ffd4c9; font-weight: 700; font-size: 12px; }
            .qt-section-status { color: #e1bbb8; font-size: 11px; }
            .qt-row {
                padding: 12px 18px;
                margin: 2px 8px;
                border-radius: 11px;
                background: rgba(146, 84, 89, 0.55);
                backdrop-filter: blur(12px);
            }
            .qt-row:last-child { margin-bottom: 10px; }
            .qt-mark {
                color: #ffe4d9;
                background: #825055;
                border: 1px solid #c88b8b;
                border-radius: 8px;
                min-width: 32px;
                min-height: 32px;
                font-weight: 700;
                font-size: 12px;
            }
            .qt-language { color: #ffd9cd; font-weight: 700; font-size: 13px; }
            .qt-result { color: #fff4f1; font-size: 16px; }
            .qt-ruby-reading { color: #ffd2c8; font-size: 11px; }
            .qt-ruby-base { color: #fff4f1; font-size: 16px; }
            .qt-pinyin { color: #ffd2c8; font-size: 13px; }
            .qt-copy {
                color: #ffe0d4;
                background: transparent;
                border: 1px solid transparent;
                border-radius: 8px;
                min-width: 34px;
                min-height: 32px;
            }
            .qt-copy:hover { background: #a2696c; border-color: #d29594; }
            .qt-copy:disabled { opacity: 0.35; }
            .qt-footer { padding: 8px 4px 0; }
            .qt-hint { color: #e3bdb9; font-size: 11px; }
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
        self.entry.connect("activate", self._send_now)
        search.append(self.entry)
        self.send_button = Gtk.Button.new_from_icon_name("mail-send-symbolic")
        self.send_button.add_css_class("qt-send")
        self.send_button.set_tooltip_text("Dịch ngay")
        self.send_button.set_sensitive(False)
        self.send_button.connect("clicked", self._send_now)
        search.append(self.send_button)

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
            if code == "ja":
                # FlowBox wraps token-sized ruby pairs as the window changes
                # width. The ordinary label remains available for errors.
                self.japanese_ruby = Gtk.FlowBox()
                self.japanese_ruby.set_selection_mode(Gtk.SelectionMode.NONE)
                self.japanese_ruby.set_max_children_per_line(100)
                self.japanese_ruby.set_column_spacing(1)
                self.japanese_ruby.set_row_spacing(4)
                self.japanese_ruby.set_visible(False)
                row.append(self.japanese_ruby)
            elif code == "zh-CN":
                self.chinese_pinyin = Gtk.Label(xalign=0, wrap=True, selectable=True)
                self.chinese_pinyin.add_css_class("qt-pinyin")
                self.chinese_pinyin.set_visible(False)
                row.append(self.chinese_pinyin)
            list_box.append(row)
            self.rows[code] = (result, copy)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.add_css_class("qt-footer")
        root.append(footer)
        hint = Gtk.Label(label="ESC ẩn cửa sổ   ·   CTRL+Q thoát", xalign=0)
        hint.add_css_class("qt-hint")
        hint.set_hexpand(True)
        footer.append(hint)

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
        self.window.get_clipboard().set(self.translations[code])

    def _on_text_changed(self, entry):
        """Debounce typing and invalidate responses for older input."""
        self.request_id += 1
        if self.timer_id:
            GLib.source_remove(self.timer_id)
            self.timer_id = 0
        text = entry.get_text().strip()
        self.send_button.set_sensitive(bool(text))
        self.translations.clear()
        self.japanese_ruby.set_visible(False)
        self.chinese_pinyin.set_visible(False)
        for label, button in self.rows.values():
            label.set_visible(True)
            label.set_text("Đang chờ…" if text else "—")
            button.set_sensitive(False)
        if text:
            self.timer_id = GLib.timeout_add(DEBOUNCE_MS, self._start_translation, text, self.request_id)

    def _send_now(self, _widget):
        """Translate immediately when the send button or Enter is pressed."""
        text = self.entry.get_text().strip()
        if not text:
            return
        if self.timer_id:
            GLib.source_remove(self.timer_id)
            self.timer_id = 0
        self.request_id += 1
        self._start_translation(text, self.request_id)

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
        readings = None
        romanization = None
        if code == "ja" and success:
            try:
                readings = furigana_segments(result)
            except Exception:
                # A dictionary failure must not discard a valid translation.
                readings = [(result, None)]
        elif code == "zh-CN" and success:
            try:
                romanization = pinyin_line(result)
            except Exception:
                romanization = None
        GLib.idle_add(self._show_result, code, request_id, result, success, readings, romanization)

    def _show_result(self, code, request_id, result, success, readings, romanization):
        """Ignore responses that arrive after the user has edited the query."""
        if request_id == self.request_id and self.window is not None:
            label, button = self.rows[code]
            if success:
                self.translations[code] = result
            if code == "ja" and success:
                self._show_japanese_readings(readings)
                label.set_visible(False)
            else:
                label.set_visible(True)
                label.set_text(result)
            if code == "zh-CN":
                self.chinese_pinyin.set_text(romanization or "")
                self.chinese_pinyin.set_visible(bool(success and romanization))
            button.set_sensitive(success)
        return GLib.SOURCE_REMOVE

    def _show_japanese_readings(self, readings):
        """Render each reading above its kanji-bearing token."""
        while child := self.japanese_ruby.get_child_at_index(0):
            self.japanese_ruby.remove(child)
        for surface, reading in readings:
            pair = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            top = Gtk.Label(label=reading or " ")
            top.add_css_class("qt-ruby-reading")
            pair.append(top)
            base = Gtk.Label(label=surface)
            base.add_css_class("qt-ruby-base")
            pair.append(base)
            self.japanese_ruby.insert(pair, -1)
        self.japanese_ruby.set_visible(True)


if __name__ == "__main__":
    raise SystemExit(TranslateApp().run())
