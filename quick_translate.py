#!/usr/bin/env python3
"""Sani: a single-instance translation launcher for GNOME."""

import json
import os
import subprocess
import threading
from pathlib import Path
import urllib.error
import urllib.parse
import urllib.request

# XWayland lets GNOME position this small launcher without a large invisible window.
os.environ.setdefault("GDK_BACKEND", "x11,wayland")

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, Gio, GLib, Graphene, Gsk, Gtk
try:
    gi.require_version("GdkX11", "4.0")
    from gi.repository import GdkX11
except (ImportError, ValueError):
    GdkX11 = None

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
ASSETS = Path(__file__).resolve().parent / "assets"


def launcher_position(screen_geometry: str, window_geometry: str) -> tuple[int, int]:
    """Use X server pixel sizes to place the window at screen center and 1/4 height."""
    screen_width, screen_height = map(int, screen_geometry.split())
    dimensions = dict(
        line.split("=", 1) for line in window_geometry.splitlines() if "=" in line
    )
    window_width = int(dimensions["WIDTH"])
    return (screen_width - window_width) // 2, screen_height // 4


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


class WrapLayout(Gtk.LayoutManager):
    """Flow inline ruby tokens left-to-right without FlowBox grid columns."""

    def __init__(self, spacing_x=0, spacing_y=4):
        super().__init__()
        self.spacing_x = spacing_x
        self.spacing_y = spacing_y

    def _children(self, widget):
        child = widget.get_first_child()
        while child is not None:
            if child.should_layout():
                yield child
            child = child.get_next_sibling()

    def _layout_rows(self, widget, max_width):
        rows = []
        row = []
        row_width = 0
        row_height = 0
        for child in self._children(widget):
            min_w, nat_w, _, _ = child.measure(Gtk.Orientation.HORIZONTAL, -1)
            min_h, nat_h, _, _ = child.measure(Gtk.Orientation.VERTICAL, nat_w)
            w = max(min_w, nat_w)
            h = max(min_h, nat_h)
            if row and max_width > 0 and row_width + self.spacing_x + w > max_width:
                rows.append((row, row_height))
                row = []
                row_width = 0
                row_height = 0
            if row:
                row_width += self.spacing_x
            row.append((child, row_width, w, h))
            row_width += w
            row_height = max(row_height, h)
        if row:
            rows.append((row, row_height))
        return rows

    def do_get_request_mode(self, _widget):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, widget, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            min_w = 0
            nat_w = 0
            for child in self._children(widget):
                c_min, c_nat, _, _ = child.measure(Gtk.Orientation.HORIZONTAL, -1)
                min_w = max(min_w, c_min)
                if nat_w:
                    nat_w += self.spacing_x
                nat_w += c_nat
            return min_w, nat_w, -1, -1

        effective_width = for_size
        if widget.get_width() > 0 and (effective_width <= 0 or effective_width < widget.get_width()):
            effective_width = widget.get_width()
        rows = self._layout_rows(widget, effective_width)
        total_h = sum(h for _, h in rows)
        if len(rows) > 1:
            total_h += self.spacing_y * (len(rows) - 1)
        min_h = max((h for _, h in rows), default=0)
        return min_h, total_h, -1, -1

    def do_allocate(self, widget, width, _height, _baseline):
        rows = self._layout_rows(widget, width)
        y = 0
        point = Graphene.Point()
        for row, row_height in rows:
            for child, x, w, h in row:
                # Align bases to the bottom of the row so kana and kanji share one baseline.
                point.init(x, y + row_height - h)
                child.allocate(w, h, -1, Gsk.Transform().translate(point))
            y += row_height + self.spacing_y


class RubyWrapBox(Gtk.Widget):
    """Lightweight container using WrapLayout for tightly packed ruby text."""

    def __init__(self, spacing_x=0, spacing_y=4):
        super().__init__(layout_manager=WrapLayout(spacing_x, spacing_y))

    def clear(self):
        while child := self.get_first_child():
            child.unparent()

    def append(self, child):
        child.set_parent(self)

    def do_dispose(self):
        self.clear()
        Gtk.Widget.do_dispose(self)


class TranslateApp(Gtk.Application):
    """Keep one GTK process alive and toggle its window on repeated launches."""

    def __init__(self):
        super().__init__(
            application_id="com.trinhquyetchien.QuickTranslate",
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self.window = None
        self.entry = None
        self.placeholder = None
        self.results_card = None
        self.footer = None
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
        # The login launcher starts the process without opening its window.
        # Later shortcut invocations still toggle the same running instance.
        if not any(arg in (b"--background", "--background") for arg in command_line.get_arguments()):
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
            GLib.timeout_add(60, self._position_window)
            self.entry.grab_focus()
            buffer = self.entry.get_buffer()
            buffer.select_range(buffer.get_start_iter(), buffer.get_end_iter())

    def _build_window(self):
        """Create the launcher surface and four independently updated rows."""
        self.window = Gtk.ApplicationWindow(application=self)
        self.window.set_title("Sani")
        self.window.set_default_size(800, 82)
        self.window.set_resizable(True)
        self.window.set_decorated(False)
        self.window.connect("close-request", self._hide_on_close)

        css = Gtk.CssProvider()
        css.load_from_data(b"""
            window { background: transparent; }
            .qt-root {
                padding: 0 8px 8px;
                background: transparent;
                color: #f5efe9;
            }
            .qt-search {
                min-height: 44px;
                padding: 4px 16px;
                background: rgba(54, 40, 32, 0.78);
                backdrop-filter: blur(16px);
                border: 1px solid #8c725f;
                border-radius: 16px;
            }
            .qt-search-icon { color: #e8ddd2; margin-right: 12px; }
            .qt-input-scroll, .qt-input-scroll > viewport,
            .qt-entry, .qt-entry:focus {
                background: transparent;
                border: none;
                box-shadow: none;
                outline: none;
            }
            .qt-entry {
                color: #f5efe9;
                font-size: 16px;
                padding: 0;
            }
            .qt-placeholder { color: #b8a896; font-size: 16px; }
            .qt-results {
                margin-top: 14px;
                background: rgba(54, 40, 32, 0.78);
                backdrop-filter: blur(20px);
                border: 1px solid #8c725f;
                border-radius: 16px;
            }
            .qt-section-header { padding: 14px 18px 8px; }
            .qt-section-title { color: #e8ddd2; font-weight: 700; font-size: 12px; }
            .qt-row {
                padding: 12px 18px;
                margin: 2px 8px;
                border-radius: 11px;
                background: rgba(74, 56, 45, 0.62);
                backdrop-filter: blur(12px);
            }
            .qt-row:last-child { margin-bottom: 10px; }
            .qt-mark {
                color: #f5efe9;
                background: #4a382d;
                border: 1px solid #8c725f;
                border-radius: 8px;
                min-width: 32px;
                min-height: 32px;
                font-weight: 700;
                font-size: 12px;
            }
            .qt-language { color: #e8ddd2; font-weight: 700; font-size: 13px; }
            .qt-result { color: #f5efe9; font-size: 14px; }
            .qt-ruby { padding: 0; margin: 0; }
            .qt-ruby-reading { color: #cbbcab; font-size: 9px; padding: 0; margin: 0; }
            .qt-ruby-base { color: #f5efe9; font-size: 14px; padding: 0; margin: 0; }
            .qt-pinyin { color: #cbbcab; font-size: 12px; }
            .qt-copy {
                color: #e8ddd2;
                background: transparent;
                border: none;
                box-shadow: none;
                outline: none;
                padding: 0;
                min-width: 32px;
                min-height: 32px;
            }
            .qt-copy:hover { background: transparent; opacity: 0.78; }
            .qt-copy:focus, .qt-copy:active { background: transparent; box-shadow: none; }
            .qt-copy.qt-copied { opacity: 0.55; }
            .qt-copy:disabled { opacity: 0.35; }
            .qt-footer { padding: 8px 4px 0; }
            .qt-hint { color: #cbbcab; font-size: 11px; }
        """)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.add_css_class("qt-root")
        self.window.set_child(root)

        search = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        search.add_css_class("qt-search")
        root.append(search)
        # Only wrap non-text chrome in WindowHandle so dragging on translation
        # labels selects text instead of moving the launcher window.
        search_handle = Gtk.WindowHandle()
        icon = Gtk.Image.new_from_file(str(ASSETS / "translate.svg"))
        icon.set_pixel_size(19)
        icon.add_css_class("qt-search-icon")
        icon.set_valign(Gtk.Align.CENTER)
        search_handle.set_child(icon)
        search.append(search_handle)

        input_overlay = Gtk.Overlay()
        input_overlay.set_hexpand(True)
        input_overlay.set_valign(Gtk.Align.CENTER)
        search.append(input_overlay)
        input_scroll = Gtk.ScrolledWindow()
        input_scroll.add_css_class("qt-input-scroll")
        input_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        input_scroll.set_max_content_height(140)
        input_scroll.set_propagate_natural_height(True)
        input_overlay.set_child(input_scroll)
        self.entry = Gtk.TextView()
        self.entry.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.entry.set_hexpand(True)
        self.entry.set_valign(Gtk.Align.CENTER)
        self.entry.add_css_class("qt-entry")
        self.entry.get_buffer().connect("changed", self._on_text_changed)
        input_scroll.set_child(self.entry)
        self.placeholder = Gtk.Label(label="Type to translate...", xalign=0)
        self.placeholder.add_css_class("qt-placeholder")
        self.placeholder.set_halign(Gtk.Align.FILL)
        self.placeholder.set_valign(Gtk.Align.CENTER)
        self.placeholder.set_can_target(False)
        input_overlay.add_overlay(self.placeholder)

        results_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        results_card.add_css_class("qt-results")
        results_card.set_vexpand(True)
        root.append(results_card)
        section_handle = Gtk.WindowHandle()
        section_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        section_header.add_css_class("qt-section-header")
        section_handle.set_child(section_header)
        results_card.append(section_handle)
        section_title = Gtk.Label(label="TRANSLATIONS", xalign=0)
        section_title.add_css_class("qt-section-title")
        section_title.set_hexpand(True)
        section_header.append(section_title)
        self.results_card = results_card
        results_card.set_visible(False)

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
            row_handle = Gtk.WindowHandle()
            row_handle.set_hexpand(True)
            row_title = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            mark = Gtk.Label(label=LANGUAGE_MARKS[code])
            mark.add_css_class("qt-mark")
            row_title.append(mark)
            language = Gtk.Label(label=name, xalign=0)
            language.add_css_class("qt-language")
            language.set_hexpand(True)
            row_title.append(language)
            row_handle.set_child(row_title)
            header.append(row_handle)
            copy = Gtk.Button()
            copy.set_child(Gtk.Image.new_from_file(str(ASSETS / "copy.svg")))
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
                # WrapLayout packs token-sized ruby pairs tightly without
                # Gtk.FlowBox's uniform grid column widths.
                self.japanese_ruby = RubyWrapBox(spacing_x=0, spacing_y=4)
                self.japanese_ruby.add_css_class("qt-ruby")
                self.japanese_ruby.set_halign(Gtk.Align.FILL)
                self.japanese_ruby.set_valign(Gtk.Align.START)
                self.japanese_ruby.set_visible(False)
                row.append(self.japanese_ruby)
            elif code == "zh-CN":
                self.chinese_pinyin = Gtk.Label(xalign=0, wrap=True, selectable=True)
                self.chinese_pinyin.add_css_class("qt-pinyin")
                self.chinese_pinyin.set_visible(False)
                row.append(self.chinese_pinyin)
            list_box.append(row)
            self.rows[code] = (result, copy)

        footer = Gtk.WindowHandle()
        footer_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer_box.add_css_class("qt-footer")
        footer.set_child(footer_box)
        footer.set_visible(False)
        self.footer = footer
        root.append(footer)
        hint = Gtk.Label(label="ESC ẩn cửa sổ   ·   CTRL+Q thoát", xalign=0)
        hint.add_css_class("qt-hint")
        hint.set_hexpand(True)
        footer_box.append(hint)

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
        _button.set_child(Gtk.Image.new_from_file(str(ASSETS / "check.svg")))
        _button.add_css_class("qt-copied")
        GLib.timeout_add(1100, self._restore_copy_icon, _button)

    def _restore_copy_icon(self, button):
        button.set_child(Gtk.Image.new_from_file(str(ASSETS / "copy.svg")))
        button.remove_css_class("qt-copied")
        return GLib.SOURCE_REMOVE

    def _on_text_changed(self, buffer):
        """Debounce typing and invalidate responses for older input."""
        self.request_id += 1
        if self.timer_id:
            GLib.source_remove(self.timer_id)
            self.timer_id = 0
        text = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False).strip()
        self.placeholder.set_visible(buffer.get_char_count() == 0)
        self.results_card.set_visible(bool(text))
        self.footer.set_visible(bool(text))
        self.window.set_default_size(800, 550 if text else 82)
        GLib.timeout_add(60, self._position_window)
        self.translations.clear()
        self.japanese_ruby.set_visible(False)
        self.chinese_pinyin.set_visible(False)
        for label, button in self.rows.values():
            label.set_visible(True)
            label.set_text("Đang chờ…" if text else "—")
            button.set_sensitive(False)
        if text:
            self.timer_id = GLib.timeout_add(DEBOUNCE_MS, self._start_translation, text, self.request_id)

    def _position_window(self):
        """Center on the X screen and place the input a quarter down its height."""
        surface = self.window.get_surface() if self.window else None
        if GdkX11 and surface and isinstance(surface, GdkX11.X11Surface):
            xid = str(surface.get_xid())
            try:
                # GTK logical pixels can differ from XWayland pixels on a
                # scaled display, so read both sizes from the same X server.
                screen = subprocess.run(
                    ["xdotool", "getdisplaygeometry"],
                    capture_output=True, text=True, check=True, timeout=1,
                )
                window = subprocess.run(
                    ["xdotool", "getwindowgeometry", "--shell", xid],
                    capture_output=True, text=True, check=True, timeout=1,
                )
                x, y = launcher_position(screen.stdout, window.stdout)
                subprocess.run(
                    ["xdotool", "windowmove", xid, str(x), str(y)],
                    check=True, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, timeout=1,
                )
            except (OSError, ValueError, KeyError, subprocess.SubprocessError):
                pass
        return GLib.SOURCE_REMOVE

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
        self.japanese_ruby.clear()
        for surface, reading in readings:
            pair = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            pair.set_valign(Gtk.Align.END)
            if reading:
                top = Gtk.Label(label=reading)
                top.add_css_class("qt-ruby-reading")
                pair.append(top)
            base = Gtk.Label(label=surface, selectable=True)
            base.add_css_class("qt-ruby-base")
            pair.append(base)
            self.japanese_ruby.append(pair)
        self.japanese_ruby.set_visible(True)
        self.japanese_ruby.queue_resize()


if __name__ == "__main__":
    raise SystemExit(TranslateApp().run())
