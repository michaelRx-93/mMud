#!/usr/bin/env bash
# Build the macOS .app bundle for mMud.  Run from anywhere; the script
# cd's to the project root.  Requires a venv (.venv) with the runtime
# deps; build deps are installed on demand.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
    python3 -m venv .venv
fi
.venv/bin/pip install --quiet -r requirements.txt -r requirements-build.txt

.venv/bin/python tools/make_icons.py

rm -rf icon.iconset && mkdir icon.iconset
cp icon_16.png   icon.iconset/icon_16x16.png
cp icon_32.png   icon.iconset/icon_16x16@2x.png
cp icon_32.png   icon.iconset/icon_32x32.png
cp icon_64.png   icon.iconset/icon_32x32@2x.png
cp icon_128.png  icon.iconset/icon_128x128.png
cp icon_256.png  icon.iconset/icon_128x128@2x.png
cp icon_256.png  icon.iconset/icon_256x256.png
cp icon_512.png  icon.iconset/icon_256x256@2x.png
cp icon_512.png  icon.iconset/icon_512x512.png
cp icon_1024.png icon.iconset/icon_512x512@2x.png
iconutil -c icns icon.iconset -o mMud.icns

.venv/bin/pyinstaller --noconfirm --clean --windowed --name mMud \
    --icon mMud.icns app.py

# Ad-hoc signature so Gatekeeper does not complain on the build machine.
codesign --force --deep --sign - dist/mMud.app
ditto -c -k --keepParent dist/mMud.app dist/mMud-macOS.zip
echo "built dist/mMud.app and dist/mMud-macOS.zip"