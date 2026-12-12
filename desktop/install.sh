#!/bin/sh
# Adds a "Transmute" launcher to your app menu, pointing at this folder. Run again if you move the folder.
set -e
dir=$(cd "$(dirname "$0")" && pwd)
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$apps"
sed -e "s|@APP@|$dir/app.py|" -e "s|@ICON@|$dir/art/transmute.svg|" "$dir/transmute.desktop" > "$apps/transmute.desktop"
chmod +x "$dir/app.py"
update-desktop-database "$apps" 2>/dev/null || true
echo "Installed. Open \"Transmute\" from your app menu."
