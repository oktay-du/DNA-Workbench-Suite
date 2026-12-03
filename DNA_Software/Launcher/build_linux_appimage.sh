#!/usr/bin/env bash
# Build a Linux AppImage that opens the same workspace window as dna_cli.py desktop.
# The first launch copies a writable tree beside the AppImage, matching the Windows
# EXE layout. WebKitGTK and Python 3.12 come from the host.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
OUT="${1:-$ROOT/dist}"
APPDIR="$(mktemp -d)"
cleanup() { rm -rf "$APPDIR"; }
trap cleanup EXIT

(
  cd "$HERE"
  python3 - "$APPDIR" << 'PY'
import shutil, sys
from pathlib import Path
import public_package

app = Path(sys.argv[1])
for source, target in public_package.entries():
    destination = app / target
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
PY
)

mkdir -p "$APPDIR/usr/share/applications"
cat > "$APPDIR/AppRun" << 'EOF'
#!/bin/sh
set -eu
HERE="$(dirname "$(readlink -f "$0")")"
if [ -n "${APPIMAGE:-}" ]; then
  DEST="$(dirname "$(readlink -f "$APPIMAGE")")/DNA-Workbench"
else
  DEST="$HERE"
fi
if [ "$DEST" != "$HERE" ]; then
  python3 "$HERE/DNA_Software/Launcher/release_tools.py" --install-appimage "$HERE" "$DEST"
fi
exec python3 "$DEST/DNA_Software/Launcher/dna_cli.py" desktop
EOF
chmod 755 "$APPDIR/AppRun"

cat > "$APPDIR/dna-workbench.desktop" << 'EOF'
[Desktop Entry]
Name=DNA Workbench
Exec=AppRun
Icon=dna-workbench
Type=Application
Categories=Science;Education;
Comment=Local genomics workspace
EOF
cp "$APPDIR/dna-workbench.desktop" "$APPDIR/usr/share/applications/dna-workbench.desktop"

python3 - "$APPDIR/dna-workbench.png" << 'PY'
import sys
from PIL import Image, ImageDraw
image = Image.new("RGBA", (256, 256), (17, 127, 120, 255))
draw = ImageDraw.Draw(image)
draw.rounded_rectangle((48, 48, 208, 208), radius=28, fill=(255, 255, 255, 255))
draw.ellipse((96, 96, 160, 160), fill=(17, 127, 120, 255))
image.save(sys.argv[1])
PY

TOOL="${APPIMAGETOOL:-}"
TOOL_HASH="${APPIMAGETOOL_SHA256:-}"
if [ -z "$TOOL" ]; then
  TOOL="$(mktemp)"
  trap 'rm -f "$TOOL"; cleanup' EXIT
  case "$(uname -m)" in
    x86_64) TOOL_ARCH=x86_64; TOOL_HASH=ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0 ;;
    aarch64|arm64) TOOL_ARCH=aarch64; TOOL_HASH=f0837e7448a0c1e4e650a93bb3e85802546e60654ef287576f46c71c126a9158 ;;
    *) echo "Unsupported AppImage build architecture" >&2; exit 1 ;;
  esac
  curl --proto '=https' --tlsv1.2 -fsSL \
    -o "$TOOL" \
    "https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-$TOOL_ARCH.AppImage"
fi
if [ -z "$TOOL_HASH" ]; then
  echo "Set APPIMAGETOOL_SHA256 for an explicitly selected build tool" >&2
  exit 1
fi
printf '%s  %s\n' "$TOOL_HASH" "$TOOL" | sha256sum --check --strict
chmod a+rx "$TOOL"

chmod -R a+rX "$APPDIR"
chmod a+rx "$APPDIR/AppRun"
mkdir -p "$OUT"
ARCH="$(uname -m)" "$TOOL" --appimage-extract-and-run "$APPDIR" "$OUT/DNA-Workbench-$(uname -m).AppImage"
echo "$OUT/DNA-Workbench-$(uname -m).AppImage"
