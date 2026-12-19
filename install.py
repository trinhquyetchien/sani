#!/usr/bin/env python3
"""Install Sani for this GNOME user without changing Look's shortcut."""

from pathlib import Path

import gi

from gi.repository import Gio


APP_ID = "com.trinhquyetchien.QuickTranslate"
KEY_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/quick-translate/"
SHORTCUT = "<Ctrl><Alt>space"


def main():
    """Install a user-local launcher and append one GNOME shortcut safely."""
    source = Path(__file__).resolve().parent / "quick_translate.py"
    bin_dir = Path.home() / ".local" / "bin"
    apps_dir = Path.home() / ".local" / "share" / "applications"
    bin_dir.mkdir(parents=True, exist_ok=True)
    apps_dir.mkdir(parents=True, exist_ok=True)
    launcher = bin_dir / "quick-translate"
    desktop = apps_dir / f"{APP_ID}.desktop"

    # The existing installation uses this path. Refuse to replace another
    # user's command if the name has since been taken by something else.
    if launcher.exists() or launcher.is_symlink():
        if not launcher.is_symlink() or launcher.resolve() != source:
            raise SystemExit(f"Không ghi đè tệp đang có: {launcher}")
    else:
        launcher.symlink_to(source)
    source.chmod(source.stat().st_mode | 0o111)

    desktop_content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Sani\n"
        "Comment=Dịch sang tiếng Nhật, Anh, Trung, Việt\n"
        f"Exec={launcher}\n"
        "Icon=accessories-dictionary\n"
        "Terminal=false\n"
        "Categories=Utility;\n"
    )
    if desktop.exists():
        previous = desktop.read_text(encoding="utf-8")
        if previous != desktop_content:
            # Migrate only the launcher created by the earlier version.
            old_content = desktop_content.replace("Name=Sani\n", "Name=Dịch nhanh\n")
            if previous != old_content:
                raise SystemExit(f"Không ghi đè mục ứng dụng đã sửa: {desktop}")
    desktop.write_text(desktop_content, encoding="utf-8")

    # Preserve all other GNOME bindings, including Look's Alt+Space binding.
    media = Gio.Settings.new("org.gnome.settings-daemon.plugins.media-keys")
    paths = media.get_strv("custom-keybindings")
    schema = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
    for path in paths:
        setting = Gio.Settings.new_with_path(schema, path)
        if path != KEY_PATH and setting.get_string("binding").lower() == SHORTCUT.lower():
            raise SystemExit(f"Phím {SHORTCUT} đang được dùng tại {path}")

    # Re-running the installer is safe: reuse only the binding we own.
    setting = Gio.Settings.new_with_path(schema, KEY_PATH)
    existing_command = setting.get_string("command")
    if existing_command and existing_command != str(launcher):
        raise SystemExit(f"Không ghi đè phím tắt đang có tại {KEY_PATH}")
    setting.set_string("name", "Sani")
    setting.set_string("command", str(launcher))
    setting.set_string("binding", SHORTCUT)
    if KEY_PATH not in paths:
        media.set_strv("custom-keybindings", [*paths, KEY_PATH])

    print(f"Đã cài Sani. Nhấn Ctrl+Alt+Space hoặc chạy {launcher}")


if __name__ == "__main__":
    main()
