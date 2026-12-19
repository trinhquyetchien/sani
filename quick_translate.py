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
    ("ja", "Japanese"),
    ("en", "English"),
    ("zh-CN", "Simplified Chinese"),
    ("ko", "Korean"),
    ("vi", "Vietnamese"),
)
LANGUAGE_MARKS = {"ja": "日", "en": "EN", "zh-CN": "中", "ko": "한", "vi": "VI"}
PROMPT_LANGUAGE_NAMES = {
    "ja": "Japanese (日本語)",
    "en": "English",
    "zh-CN": "Simplified Chinese (简体中文)",
    "ko": "Korean (한국어)",
    "vi": "Vietnamese (Tiếng Việt)",
}
TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"
GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "gemma3:latest"
DEFAULT_OLLAMA_KEEP_ALIVE = "5m"
DEFAULT_PROVIDER = "ollama"
CONFIG_PATH = Path.home() / ".config" / "sani" / "config.json"
ASSETS = Path(__file__).resolve().parent / "assets"


class RateLimitError(RuntimeError):
    """Raised when Google Translate throttles the request with HTTP 429."""


def load_config() -> dict:
    """Read user settings from ~/.config/sani/config.json, defaulting to empty."""
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(data: dict) -> None:
    """Persist user settings with owner-only permissions for the API key."""
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(CONFIG_PATH, 0o600)
    except OSError:
        pass


def get_gemini_config() -> tuple[str, str]:
    """Return (api_key, model) from config file, falling back to GEMINI_API_KEY env."""
    config = load_config()
    api_key = (config.get("gemini_api_key") or os.environ.get("GEMINI_API_KEY") or "").strip()
    model = (config.get("gemini_model") or DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    if model in ("gemini-2.5-flash", "gemini-2.5-flash-lite") or model.startswith("gemma"):
        model = DEFAULT_GEMINI_MODEL
    return api_key, model


def get_provider() -> str:
    provider = (load_config().get("provider") or DEFAULT_PROVIDER).strip().lower()
    return provider if provider in ("ollama", "google") else DEFAULT_PROVIDER


def get_ollama_config() -> tuple[str, str]:
    config = load_config()
    url = (config.get("ollama_url") or DEFAULT_OLLAMA_URL).strip().rstrip("/") or DEFAULT_OLLAMA_URL
    model = (config.get("ollama_model") or DEFAULT_OLLAMA_MODEL).strip() or DEFAULT_OLLAMA_MODEL
    return url, model


def list_ollama_models(base_url: str = DEFAULT_OLLAMA_URL) -> list[str]:
    """Return model names available from the configured Ollama server."""
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/tags",
        headers={"Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Ollama model scan failed ({error.code})") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise RuntimeError("Could not connect to Ollama to scan models") from error
    except (ValueError, TypeError) as error:
        raise RuntimeError("Invalid Ollama model list response") from error

    try:
        entries = payload["models"]
        if not isinstance(entries, list):
            raise TypeError("Expected a model list")
        models = sorted(
            {
                entry["name"]
                for entry in entries
                if isinstance(entry, dict)
                and isinstance(entry.get("name"), str)
                and entry["name"].strip()
                and not entry.get("remote_model")
                and isinstance(entry.get("size"), int)
                and entry["size"] > 0
            }
        )
    except (KeyError, TypeError) as error:
        raise RuntimeError("Invalid Ollama model list response") from error
    return models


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
            raise RateLimitError("Translation service rate limited this request") from error
        raise RuntimeError(f"Translation service error ({error.code})") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise RuntimeError("Could not connect to the translation service") from error
    except (ValueError, TypeError) as error:
        raise RuntimeError("Invalid translation service response") from error

    try:
        result = "".join(part[0] or "" for part in payload[0] if part)
    except (IndexError, KeyError, TypeError) as error:
        raise RuntimeError("Invalid translation service response") from error
    if not result.strip():
        raise RuntimeError("No translation returned")
    return result


def translate_with_gemini(text: str, api_key: str, model: str = DEFAULT_GEMINI_MODEL) -> dict[str, str]:
    """Translate text into all configured languages using a single Gemini request."""
    targets = ", ".join(f'"{code}" ({name})' for code, name in LANGUAGES)
    prompt = (
        f"Translate the following text into these languages: {targets}. "
        "Return ONLY a valid JSON object mapping each language code to its natural translation, "
        "with no extra commentary or markdown.\n\n"
        f"Text:\n{text}"
    )
    body = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
        }
    ).encode("utf-8")
    url = GEMINI_API_URL.format(model=urllib.parse.quote(model, safe="-_."))
    request = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 429:
            raise RuntimeError("Gemini API rate limited this request") from error
        if error.code in (400, 401, 403):
            raise RuntimeError(f"Gemini API key error ({error.code})") from error
        raise RuntimeError(f"Gemini API error ({error.code})") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise RuntimeError("Could not connect to Gemini API") from error
    except (ValueError, TypeError) as error:
        raise RuntimeError("Invalid Gemini response") from error

    try:
        raw = payload["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("Expected JSON object")
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise RuntimeError("Invalid Gemini response") from error

    translations = {}
    for code, _name in LANGUAGES:
        value = parsed.get(code)
        if isinstance(value, str) and value.strip():
            translations[code] = value.strip()
    if not translations:
        raise RuntimeError("Gemini returned no translations")
    return translations


def translate_with_ollama(
    text: str,
    base_url: str = DEFAULT_OLLAMA_URL,
    model: str = DEFAULT_OLLAMA_MODEL,
    keep_alive: str = DEFAULT_OLLAMA_KEEP_ALIVE,
) -> dict[str, str]:
    """Translate text into each configured language via a local Ollama server."""
    url = f"{base_url.rstrip('/')}/api/chat"
    translations = {}
    errors = []
    for code, name in LANGUAGES:
        target = PROMPT_LANGUAGE_NAMES[code]
        prompt = (
            "You are a professional translator. Detect the source language automatically; do not "
            "assume the input is English. Translate the entire input into "
            f"{target}. Do not explain or summarize. Return only a JSON object with one string "
            "property named \"translation\".\n\n"
            f"Text:\n{text}"
        )
        body = json.dumps(
            {
                "model": model,
                "stream": False,
                "format": "json",
                "keep_alive": keep_alive,
                "options": {"temperature": 0.1},
                "messages": [{"role": "user", "content": prompt}],
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                payload = json.load(response)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                raise RuntimeError(f"Ollama model not found: {model}") from error
            raise RuntimeError(f"Ollama error ({error.code})") from error
        except (urllib.error.URLError, TimeoutError) as error:
            raise RuntimeError(
                "Could not connect to Ollama (check that the service is running)"
            ) from error
        except (ValueError, TypeError) as error:
            raise RuntimeError("Invalid Ollama response") from error

        try:
            raw = payload["message"]["content"]
            parsed = json.loads(raw)
            value = parsed["translation"]
            if not isinstance(value, str) or not value.strip():
                raise ValueError("Empty translation")
        except (KeyError, TypeError, ValueError) as error:
            errors.append(f"{name}: invalid or empty translation")
            continue
        translations[code] = value.strip()

    if errors:
        raise RuntimeError("Ollama translation failed for " + "; ".join(errors))
    return translations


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
        if effective_width <= 0 and widget.get_width() > 0:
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
        self.settings_window = None
        self.gemini_fallback_requests = set()
        self.google_failed_codes = {}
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
        self.window.add_css_class("qt-main-window")
        self.window.set_default_size(800, 82)
        self.window.set_resizable(True)
        self.window.set_decorated(False)
        self.window.connect("close-request", self._hide_on_close)

        css = Gtk.CssProvider()
        css.load_from_data(b"""
            .qt-main-window { background: transparent; }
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
            .qt-settings {
                padding: 16px;
                background: rgba(54, 40, 32, 0.96);
                border: 1px solid #8c725f;
                border-radius: 18px;
                color: #f5efe9;
            }
            .qt-settings-title { color: #f5efe9; font-size: 20px; font-weight: 700; }
            .qt-settings-desc { color: #cbbcab; font-size: 12px; line-height: 1.4; }
            .qt-settings-section {
                padding: 11px 12px;
                background: rgba(74, 56, 45, 0.62);
                border: 1px solid #6f5747;
                border-radius: 12px;
            }
            .qt-settings-section-title {
                color: #cbbcab;
                font-size: 11px;
                font-weight: 700;
                letter-spacing: 0.8px;
            }
            .qt-settings-label { color: #e8ddd2; font-size: 12px; font-weight: 600; }
            .qt-settings-input {
                background: #3d2e25;
                color: #f5efe9;
                border: 1px solid #8c725f;
                border-radius: 9px;
                padding: 8px 11px;
            }
            .qt-settings-input:focus {
                border-color: #c49a7b;
                box-shadow: 0 0 0 2px rgba(196, 154, 123, 0.18);
            }
            .qt-btn {
                background: #4a382d;
                color: #e8ddd2;
                border: 1px solid #8c725f;
                border-radius: 9px;
                padding: 8px 16px;
                font-weight: 600;
            }
            .qt-btn:hover { background: #5a4436; }
            .qt-btn-primary {
                background: #8c6a52;
                color: #fff9f2;
                border: 1px solid #b59277;
                font-weight: 700;
            }
            .qt-btn-primary:hover { background: #a17b60; }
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
        input_scroll.set_max_content_height(300)
        input_scroll.set_propagate_natural_height(True)
        input_overlay.set_child(input_scroll)
        self.entry = Gtk.TextView()
        self.entry.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.entry.set_hexpand(True)
        self.entry.set_valign(Gtk.Align.CENTER)
        self.entry.add_css_class("qt-entry")
        self.entry.get_buffer().connect("changed", self._on_text_changed)
        entry_keys = Gtk.EventControllerKey()
        entry_keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        entry_keys.connect("key-pressed", self._on_entry_key_pressed)
        self.entry.add_controller(entry_keys)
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
            copy.set_tooltip_text(f"Copy {name} translation")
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
                self.japanese_ruby.set_hexpand(True)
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
        hint = Gtk.Label(
            label="ENTER translate   ·   SHIFT+ENTER new line   ·   CTRL+, settings   ·   ESC hide   ·   CTRL+Q quit",
            xalign=0,
        )
        hint.add_css_class("qt-hint")
        hint.set_hexpand(True)
        footer_box.append(hint)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key_pressed)
        self.window.add_controller(keys)

    def _hide_on_close(self, _window):
        self.window.hide()
        return True

    def _on_entry_key_pressed(self, _controller, keyval, _keycode, state):
        if keyval == Gdk.KEY_comma and state & Gdk.ModifierType.CONTROL_MASK:
            self._open_settings()
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if state & Gdk.ModifierType.SHIFT_MASK:
                return False
            self._submit_translation()
            return True
        return False

    def _on_key_pressed(self, _controller, keyval, _keycode, state):
        if keyval == Gdk.KEY_comma and state & Gdk.ModifierType.CONTROL_MASK:
            self._open_settings()
            return True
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

    def _open_settings(self):
        """Open provider and model settings."""
        if self.settings_window is not None:
            self.settings_window.present()
            return
        win = Gtk.Window(transient_for=self.window, modal=True, title="Sani Settings")
        win.set_default_size(540, -1)
        win.set_resizable(False)
        self.settings_window = win

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        box.add_css_class("qt-settings")
        win.set_child(box)
        content = box

        title = Gtk.Label(label="Sani Settings", xalign=0)
        title.add_css_class("qt-settings-title")
        content.append(title)

        desc = Gtk.Label(
            label="Choose local Ollama or Google Translate. Gemini is only used as a fallback "
                  "when Google Translate is rate-limited.",
            xalign=0,
            wrap=True,
        )
        desc.add_css_class("qt-settings-desc")
        content.append(desc)

        def append_setting_field(section, label_text, field):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            label = Gtk.Label(label=label_text, xalign=0)
            label.add_css_class("qt-settings-label")
            label.set_size_request(105, -1)
            field.set_hexpand(True)
            row.append(label)
            row.append(field)
            section.append(row)

        provider = get_provider()
        ollama_url, ollama_model = get_ollama_config()
        api_key, gemini_model = get_gemini_config()

        provider_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        provider_section.add_css_class("qt-settings-section")
        content.append(provider_section)
        provider_heading = Gtk.Label(label="TRANSLATION PROVIDER", xalign=0)
        provider_heading.add_css_class("qt-settings-section-title")
        provider_section.append(provider_heading)
        provider_combo = Gtk.DropDown.new_from_strings(["Ollama (local)", "Google Translate"])
        provider_combo.add_css_class("qt-settings-input")
        provider_combo.set_selected(0 if provider == "ollama" else 1)
        append_setting_field(provider_section, "Provider", provider_combo)

        ollama_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        ollama_section.add_css_class("qt-settings-section")
        content.append(ollama_section)
        ollama_heading = Gtk.Label(label="LOCAL OLLAMA", xalign=0)
        ollama_heading.add_css_class("qt-settings-section-title")
        ollama_section.append(ollama_heading)
        ollama_desc = Gtk.Label(
            label="Local translation. Ollama must be running; choose an installed model below.",
            xalign=0,
            wrap=True,
        )
        ollama_desc.add_css_class("qt-settings-desc")
        ollama_section.append(ollama_desc)
        ollama_url_entry = Gtk.Entry()
        ollama_url_entry.add_css_class("qt-settings-input")
        ollama_url_entry.set_text(ollama_url)
        ollama_url_entry.set_placeholder_text(DEFAULT_OLLAMA_URL)
        append_setting_field(ollama_section, "Ollama URL", ollama_url_entry)

        model_picker_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        append_setting_field(ollama_section, "Ollama model", model_picker_row)
        model_store = Gtk.StringList.new(["Choose an available model"])
        model_picker = Gtk.DropDown()
        model_picker.set_model(model_store)
        model_picker.add_css_class("qt-settings-input")
        model_picker.set_hexpand(True)
        model_picker_row.append(model_picker)
        scan_button = Gtk.Button(label="Scan models")
        scan_button.add_css_class("qt-btn")
        model_picker_row.append(scan_button)
        scan_status = Gtk.Label(label="Scanning for Ollama models…", xalign=0)
        scan_status.add_css_class("qt-settings-desc")
        ollama_section.append(scan_status)

        def on_scan_models(*_):
            scan_button.set_sensitive(False)
            scan_status.set_text("Scanning for Ollama models…")
            url = ollama_url_entry.get_text().strip().rstrip("/") or DEFAULT_OLLAMA_URL

            def scan():
                try:
                    models = list_ollama_models(url)
                    error = None
                except RuntimeError as err:
                    models = []
                    error = str(err)
                GLib.idle_add(update_model_list, models, error)

            threading.Thread(target=scan, daemon=True).start()

        def update_model_list(models, error):
            if self.settings_window is not win:
                return GLib.SOURCE_REMOVE
            current_model = ollama_model
            model_store.splice(0, model_store.get_n_items(), ["Choose an available model", *models])
            scan_button.set_sensitive(True)
            if error:
                scan_status.set_text(f"Scan failed: {error}")
            elif not models:
                suggested_model = current_model or DEFAULT_OLLAMA_MODEL
                scan_status.set_text(
                    f"No local models found. Run: ollama pull {suggested_model}"
                )
            elif current_model not in models:
                scan_status.set_text(
                    f"Current model is not installed. Run: ollama pull {current_model}"
                )
            else:
                scan_status.set_text(f"Found {len(models)} available model(s).")
            if current_model in models:
                model_picker.set_selected(models.index(current_model) + 1)
            else:
                model_picker.set_selected(0)
            return GLib.SOURCE_REMOVE

        scan_button.connect("clicked", on_scan_models)

        gemini_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        gemini_section.add_css_class("qt-settings-section")
        content.append(gemini_section)
        gemini_heading = Gtk.Label(label="GEMINI FALLBACK", xalign=0)
        gemini_heading.add_css_class("qt-settings-section-title")
        gemini_section.append(gemini_heading)
        gemini_desc = Gtk.Label(
            label="Used only with Google Translate when it returns a rate limit error (429).",
            xalign=0,
            wrap=True,
        )
        gemini_desc.add_css_class("qt-settings-desc")
        gemini_section.append(gemini_desc)
        key_entry = Gtk.PasswordEntry()
        key_entry.set_show_peek_icon(True)
        key_entry.add_css_class("qt-settings-input")
        key_entry.set_text(api_key)
        append_setting_field(gemini_section, "Gemini API key", key_entry)

        model_entry = Gtk.Entry()
        model_entry.add_css_class("qt-settings-input")
        model_entry.set_text(gemini_model)
        model_entry.set_placeholder_text(DEFAULT_GEMINI_MODEL)
        append_setting_field(gemini_section, "Gemini model", model_entry)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions.set_halign(Gtk.Align.END)
        actions.set_margin_top(4)
        box.append(actions)

        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.add_css_class("qt-btn")
        cancel_btn.connect("clicked", lambda *_: win.close())
        actions.append(cancel_btn)

        save_btn = Gtk.Button(label="Save")
        save_btn.add_css_class("qt-btn")
        save_btn.add_css_class("qt-btn-primary")

        def on_save(*_):
            config = load_config()
            previous_provider = get_provider()
            selected_provider = "ollama" if provider_combo.get_selected() == 0 else "google"
            config["provider"] = selected_provider
            config["ollama_url"] = ollama_url_entry.get_text().strip().rstrip("/") or DEFAULT_OLLAMA_URL
            selected_model = model_picker.get_selected()
            config["ollama_model"] = (
                model_store.get_string(selected_model)
                if selected_model > 0
                else ollama_model
            ) or DEFAULT_OLLAMA_MODEL
            config["gemini_api_key"] = key_entry.get_text().strip()
            config["gemini_model"] = model_entry.get_text().strip() or DEFAULT_GEMINI_MODEL
            save_config(config)
            if selected_provider != previous_provider:
                self.request_id += 1
            win.close()

        save_btn.connect("clicked", on_save)
        actions.append(save_btn)

        def on_close(*_):
            self.settings_window = None
            return False

        win.connect("close-request", on_close)

        keys = Gtk.EventControllerKey()
        keys.connect(
            "key-pressed",
            lambda _c, kv, _kc, _st: (win.close() or True) if kv == Gdk.KEY_Escape else False,
        )
        win.add_controller(keys)
        win.present()
        key_entry.grab_focus()
        on_scan_models()

    def _copy_result(self, _button, code):
        self.window.get_clipboard().set(self.translations[code])
        _button.set_child(Gtk.Image.new_from_file(str(ASSETS / "check.svg")))
        _button.add_css_class("qt-copied")
        GLib.timeout_add(1100, self._restore_copy_icon, _button)

    def _restore_copy_icon(self, button):
        button.set_child(Gtk.Image.new_from_file(str(ASSETS / "copy.svg")))
        button.remove_css_class("qt-copied")
        return GLib.SOURCE_REMOVE

    def _current_text(self):
        buffer = self.entry.get_buffer()
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False).strip()

    def _fit_input_height(self):
        """Expand the collapsed window vertically so wrapped/multiline input stays visible."""
        if self.window is not None and not self.results_card.get_visible():
            _min_h, nat_h, _, _ = self.window.get_child().measure(Gtk.Orientation.VERTICAL, 800)
            self.window.set_default_size(800, max(82, nat_h))
        return GLib.SOURCE_REMOVE

    def _on_text_changed(self, buffer):
        """Keep the results hidden while typing and invalidate older requests."""
        self.request_id += 1
        self.placeholder.set_visible(buffer.get_char_count() == 0)
        if self.results_card.get_visible():
            self.results_card.set_visible(False)
            self.footer.set_visible(False)
            GLib.timeout_add(60, self._position_window)
        GLib.idle_add(self._fit_input_height)
        self.translations.clear()
        self.japanese_ruby.set_visible(False)
        self.chinese_pinyin.set_visible(False)
        for label, button in self.rows.values():
            label.set_visible(True)
            label.set_text("—")
            button.set_sensitive(False)

    def _submit_translation(self):
        """Reveal the results card and start translation when Enter is pressed."""
        text = self._current_text()
        if not text:
            return
        self.request_id += 1
        self.results_card.set_visible(True)
        self.footer.set_visible(True)
        self.window.set_default_size(800, 640)
        GLib.timeout_add(60, self._position_window)
        self.translations.clear()
        self.japanese_ruby.set_visible(False)
        self.chinese_pinyin.set_visible(False)
        for label, button in self.rows.values():
            label.set_visible(True)
            button.set_sensitive(False)
        self._start_translation(text, self.request_id)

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
        """Start translation with local Ollama or Google Translate (+ Gemini fallback)."""
        if get_provider() == "ollama":
            ollama_url, ollama_model = get_ollama_config()
            for code, _name in LANGUAGES:
                label, _button = self.rows[code]
                label.set_text(f"Translating with Ollama ({ollama_model})…")
            threading.Thread(
                target=self._translate_ollama_batch,
                args=(text, request_id, ollama_url, ollama_model),
                daemon=True,
            ).start()
            return GLib.SOURCE_REMOVE

        self.google_failed_codes[request_id] = set()
        for code, _name in LANGUAGES:
            label, _button = self.rows[code]
            label.set_text("Translating with Google Translate…")
            threading.Thread(
                target=self._translate_one, args=(text, code, request_id), daemon=True
            ).start()
        return GLib.SOURCE_REMOVE

    def _translate_ollama_batch(self, text, request_id, ollama_url, ollama_model):
        try:
            results = translate_with_ollama(text, ollama_url, ollama_model)
            error_msg = None
        except RuntimeError as error:
            results = {}
            error_msg = str(error)
        annotated = {}
        for code, value in results.items():
            annotated[code] = (value, *self._reading_annotations(code, value))
        GLib.idle_add(self._apply_ollama_results, request_id, annotated, error_msg)

    def _apply_ollama_results(self, request_id, annotated, error_msg):
        if request_id != self.request_id or self.window is None:
            return GLib.SOURCE_REMOVE
        for code, _name in LANGUAGES:
            if code in annotated:
                value, readings, romanization = annotated[code]
                self._render_row(code, value, True, readings, romanization)
            else:
                self._render_row(code, error_msg or "Ollama returned no translations", False, None, None)
        return GLib.SOURCE_REMOVE

    def _reading_annotations(self, code, result):
        """Build offline furigana/pinyin annotations without risking the translation."""
        readings = None
        romanization = None
        if code == "ja":
            try:
                readings = furigana_segments(result)
            except Exception:
                readings = [(result, None)]
        elif code == "zh-CN":
            try:
                romanization = pinyin_line(result)
            except Exception:
                romanization = None
        return readings, romanization

    def _translate_one(self, text, code, request_id):
        """Run Google Translate off the UI thread; signal fallback on HTTP 429."""
        rate_limited = False
        try:
            result, success = translate(text, code), True
        except RateLimitError as error:
            result, success, rate_limited = str(error), False, True
        except RuntimeError as error:
            result, success = str(error), False
        readings, romanization = self._reading_annotations(code, result) if success else (None, None)
        GLib.idle_add(
            self._show_result, code, request_id, result, success, readings, romanization, text, rate_limited
        )

    def _start_gemini_fallback(self, text, request_id, api_key, model):
        """Send one Gemini request to fill every row where Google was rate-limited."""
        self.gemini_fallback_requests.add(request_id)
        threading.Thread(
            target=self._translate_gemini_batch,
            args=(text, request_id, api_key, model),
            daemon=True,
        ).start()

    def _translate_gemini_batch(self, text, request_id, api_key, model):
        try:
            results = translate_with_gemini(text, api_key, model)
            error_msg = None
        except RuntimeError as error:
            results = {}
            error_msg = str(error)
        annotated = {}
        for code, value in results.items():
            annotated[code] = (value, *self._reading_annotations(code, value))
        GLib.idle_add(self._apply_gemini_results, request_id, annotated, error_msg)

    def _apply_gemini_results(self, request_id, annotated, error_msg):
        if request_id != self.request_id or self.window is None:
            return GLib.SOURCE_REMOVE
        failed = self.google_failed_codes.get(request_id, set())
        for code in list(failed):
            if code in self.translations:
                continue
            if code in annotated:
                value, readings, romanization = annotated[code]
                self._render_row(code, value, True, readings, romanization)
            else:
                self._render_row(code, error_msg or "Gemini returned no translations", False, None, None)
        return GLib.SOURCE_REMOVE

    def _render_row(self, code, result, success, readings, romanization):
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

    def _show_result(self, code, request_id, result, success, readings, romanization, text="", rate_limited=False):
        """Ignore responses that arrive after the user has edited the query."""
        if request_id == self.request_id and self.window is not None:
            if not success and rate_limited:
                if get_provider() != "google":
                    self._render_row(
                        code, "Provider changed; press Enter to translate again", False, None, None
                    )
                    return GLib.SOURCE_REMOVE
                self.google_failed_codes.setdefault(request_id, set()).add(code)
                api_key, model = get_gemini_config()
                if api_key:
                    self._render_row(
                        code, "Google Translate rate-limited; translating with Gemini…",
                        False, None, None
                    )
                    if request_id not in self.gemini_fallback_requests:
                        self._start_gemini_fallback(text, request_id, api_key, model)
                    return GLib.SOURCE_REMOVE
                result = f"{result} (Press Ctrl+, to add a Gemini API key)"
            self._render_row(code, result, success, readings, romanization)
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
