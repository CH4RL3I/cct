#!/bin/sh
# Install cct into ~/.local/bin (or $CCT_BIN). Needs Python 3.11+ and tmux.
set -eu
BIN="${CCT_BIN:-$HOME/.local/bin}"
SRC="https://raw.githubusercontent.com/CH4RL3I/cct/main/cct"

PY=$(command -v python3 || true)
[ -n "$PY" ] || { echo "cct needs python3 (3.11+)"; exit 1; }
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "cct needs Python 3.11+ (found $("$PY" -V))"; exit 1; }
command -v tmux >/dev/null || echo "note: tmux not found — install it before using cct (brew install tmux / apt install tmux)"
command -v fzf >/dev/null || echo "note: fzf is optional; without it cct shows a numbered menu"

mkdir -p "$BIN"
# Use the local copy only when this script itself is run from a checkout
# (`./install.sh`); under `curl … | sh`, $0 is just "sh" and we download.
HERE=""
case "$0" in */install.sh|install.sh) [ -f "$0" ] && HERE=$(cd "$(dirname "$0")" && pwd) ;; esac
if [ -n "$HERE" ] && [ -f "$HERE/cct" ]; then
  cp "$HERE/cct" "$BIN/cct"
else
  curl -fsSL "$SRC" -o "$BIN/cct.tmp" && mv "$BIN/cct.tmp" "$BIN/cct"
fi
chmod +x "$BIN/cct"
echo "installed $BIN/cct"
case ":$PATH:" in *":$BIN:"*) ;; *) echo "add $BIN to your PATH";; esac
echo "next: cct init"
