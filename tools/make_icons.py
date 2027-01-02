"""Render mMud's painted "M" icon into build assets.

Writes ``icon_<size>.png`` for 16..1024 (iconset input on macOS), a
PNG-compressed ``mMud.ico`` (Vista+, works for the Windows bundle) and
the logo set the Microsoft Store MSIX package needs (``msix/Assets``).
Run from the project root with a venv that has PySide6 installed.
"""

from __future__ import annotations

import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

import app as app_module

#: Sizes needed by iconutil (macOS iconset) and the .ico directory.
PNG_SIZES = [16, 32, 64, 128, 256, 512, 1024]
ICO_SIZES = [16, 24, 32, 48, 64, 128, 256]

#: Logo sizes the MSIX package/manifest references (written to msix/Assets).
MSIX_ASSETS = {
    "StoreLogo.png": 50,
    "Square44x44Logo.png": 44,
    "Square150x150Logo.png": 150,
}


def write_ico(path: str, images: list[tuple[int, bytes]]) -> None:
    """Write a PNG-compressed ICO (header + entries + PNG blobs)."""
    count = len(images)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 14 * count
    directories = b""
    payload = b""
    for size, png in images:
        width = 0 if size >= 256 else size
        height = 0 if size >= 256 else size
        directories += struct.pack(
            "<BBBBHHII", width, height, 0, 0, 1, 32, len(png), offset
        )
        payload += png
        offset += len(png)
    with open(path, "wb") as handle:
        handle.write(header + directories + payload)


def main() -> None:
    qapp = QApplication([])
    blobs: dict[int, bytes] = {}
    for size in sorted(set(PNG_SIZES) | set(ICO_SIZES)):
        icon = app_module.build_app_icon(size)
        pixmap = icon.pixmap(size, size)
        png_path = f"icon_{size}.png"
        pixmap.save(png_path)
        with open(png_path, "rb") as handle:
            blobs[size] = handle.read()
    write_ico("mMud.ico", [(size, blobs[size]) for size in ICO_SIZES])
    assets = os.path.join(ROOT, "msix", "Assets")
    os.makedirs(assets, exist_ok=True)
    for name, size in MSIX_ASSETS.items():
        app_module.build_app_icon(size).pixmap(size, size).save(os.path.join(assets, name))
    print("wrote icon_*.png, mMud.ico and msix/Assets/ store logos")


if __name__ == "__main__":
    main()