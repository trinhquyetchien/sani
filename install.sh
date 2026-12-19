#!/usr/bin/env sh
set -eu

# Resolve the checkout so this installer works from any current directory.
project_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

# GTK and xdotool are system packages; install.py creates the Python venv.
if ! command -v python3 >/dev/null 2>&1 || \
   ! python3 -m venv --help >/dev/null 2>&1 || \
   ! python3 -c "import gi; gi.require_version('Gtk', '4.0'); from gi.repository import Gtk, Gio" >/dev/null 2>&1 || \
   ! command -v xdotool >/dev/null 2>&1; then
    printf '%s\n' 'Thiếu gói hệ thống. Trên Ubuntu/Debian, chạy:' >&2
    printf '%s\n' '  sudo apt install python3 python3-venv python3-gi gir1.2-gtk-4.0 xdotool' >&2
    exit 1
fi

exec python3 "$project_dir/install.py" "$@"
