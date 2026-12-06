#!/usr/bin/env bash
# Run one of these scripts with KiCad's Python (the one that can import pcbnew): run.sh preflight.py <board> ...
# Set KICAD_PYTHON / KICAD_CLI to override what is found.
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
for candidate in "${KICAD_PYTHON:-}" python3 "$HOME"/.local/opt/kicad*/bin/python3* /usr/bin/python3 \
    /Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3; do
    if [ -z "$candidate" ] || ! command -v "$candidate" >/dev/null 2>&1; then continue; fi
    "$candidate" -c 'import pcbnew' >/dev/null 2>&1 || continue
    if [ -z "${KICAD_CLI:-}" ]; then
        beside="$(dirname "$(command -v "$candidate")")/kicad-cli"
        if [ -x "$beside" ]; then KICAD_CLI="$beside"
        else KICAD_CLI="$(command -v kicad-cli || echo /Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli)"; fi
    fi
    export KICAD_CLI
    script="$1"; shift
    # shellcheck disable=SC2093 # the first Python with pcbnew runs the script; the loop only gets here once.
    exec "$candidate" "$here/$script" "$@"
done
echo "No Python with KiCad's pcbnew module found; set KICAD_PYTHON" >&2
exit 2
