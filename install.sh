#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME/.config/owl-gtasks" "$HOME/.config/omalauncher/widgets"
chmod 700 "$HOME/.config/owl-gtasks"

cp "$DIR/gtasks.py" "$HOME/.config/owl-gtasks/gtasks.py"
chmod 700 "$HOME/.config/owl-gtasks/gtasks.py"

cp "$DIR/market-cipriandrei10-google-calendar.owl" "$HOME/.config/omalauncher/widgets/market-cipriandrei10-google-calendar.owl"

echo "Установлено:"
echo "  - ~/.config/owl-gtasks/gtasks.py"
echo "  - ~/.config/omalauncher/widgets/market-cipriandrei10-google-calendar.owl"

if command -v owl-check >/dev/null 2>&1; then
  owl-check "$HOME/.config/omalauncher/widgets/market-cipriandrei10-google-calendar.owl"
fi
