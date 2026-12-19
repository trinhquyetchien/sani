#!/usr/bin/env python3
"""Install Sani for this GNOME user without changing Look's shortcut."""

from pathlib import Path
import shlex
import subprocess
import sys

import gi

from gi.repository import Gio


APP_ID = "com.trinhquyetchien.QuickTranslate"
KEY_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/quick-translate/"
SHORTCUT = "<Ctrl><Alt>space"


def main():
    """Install the launcher, login startup entry, and GNOME shortcut."""
    project = Path(__file__).resolve().parent
    source = project / "quick_translate.py"
    venv = project / ".venv"
    python = venv / "bin" / "python"
    if not python.exists():
        # Reuse the system PyGObject/GTK packages while isolating Janome.
        subprocess.run([sys.executable, "-m", "venv", "--system-site-packages", str(venv)], check=True)
    if subprocess.run([str(python), "-c", "import janome, pypinyin"], capture_output=True).returncode:
        subprocess.run(
            [str(python), "-m", "pip", "install", "-r", str(project / "requirements.txt")],
            check=True,
        )

    bin_dir = Path.home() / ".local" / "bin"
    apps_dir = Path.home() / ".local" / "share" / "applications"
    bin_dir.mkdir(parents=True, exist_ok=True)
    apps_dir.mkdir(parents=True, exist_ok=True)
    launcher = bin_dir / "quick-translate"
    desktop = apps_dir / f"{APP_ID}.desktop"
    launcher_content = f"#!/bin/sh\nexec {shlex.quote(str(python))} {shlex.quote(str(source))} \"$@\"\n"

    # Migrate the earlier script symlink, but refuse to replace unrelated files.
    if launcher.is_symlink():
        if launcher.resolve() != source:
            raise SystemExit(f"Không ghi đè tệp đang có: {launcher}")
        launcher.unlink()
    elif launcher.exists() and launcher.read_text(encoding="utf-8") != launcher_content:
        raise SystemExit(f"Không ghi đè tệp đang có: {launcher}")
    launcher.write_text(launcher_content, encoding="utf-8")
    launcher.chmod(0o755)

    desktop_content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Sani\n"
        "Comment=Dịch sang tiếng Nhật, Anh, Trung, Hàn, Việt\n"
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

    # Start the single-instance process hidden at the next desktop login.
    autostart_dir = Path.home() / ".config" / "autostart"
    autostart_dir.mkdir(parents=True, exist_ok=True)
    autostart = autostart_dir / f"{APP_ID}.desktop"
    autostart_content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Sani\n"
        "Comment=Khởi động Sani khi đăng nhập\n"
        f"Exec={launcher} --background\n"
        "Icon=accessories-dictionary\n"
        "Terminal=false\n"
        "OnlyShowIn=GNOME;\n"
        "X-GNOME-Autostart-enabled=true\n"
    )
    if autostart.exists() and autostart.read_text(encoding="utf-8") != autostart_content:
        raise SystemExit(f"Không ghi đè mục tự khởi động đã sửa: {autostart}")
    autostart.write_text(autostart_content, encoding="utf-8")

    print(f"Đã cài Sani và bật tự khởi động khi đăng nhập. Nhấn Ctrl+Alt+Space hoặc chạy {launcher}")


if __name__ == "__main__":
    main()
