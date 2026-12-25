"""Pack the PyInstaller onedir build into an MSIX for the Microsoft Store.

Windows-only: it needs ``makeappx.exe`` (Windows SDK / App Certification
Kit).  It stages the onedir output, the AppxManifest and the logo assets
into a clean folder, stamps the package version from :mod:`meta`, then
runs ``makeappx pack``.  The package is **not** signed here - the
Microsoft Store re-signs MSIX packages submitted through Partner Center,
so no certificate management is needed for Store distribution.

Run from the project root after a ``--onedir`` PyInstaller build::

    pyinstaller --noconfirm --clean --onedir --windowed --name mMud app.py
    python tools/make_msix.py
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ONEDIR = os.path.join(ROOT, "dist", "mMud")
STAGE = os.path.join(ROOT, "build", "msix")
OUTPUT = os.path.join(ROOT, "dist", "mMud.msix")
MANIFEST = os.path.join(ROOT, "msix", "AppxManifest.xml")
ASSETS = os.path.join(ROOT, "msix", "Assets")


def _version4() -> str:
    """meta.VERSION as a four-part MSIX version (Major.Minor.Build.Rev)."""
    sys.path.insert(0, ROOT)
    import meta

    parts = str(meta.VERSION).split(".")
    while len(parts) < 4:
        parts.append("0")
    return ".".join(parts[:4])


def _find_makeappx():
    """Locate makeappx.exe under any installed Windows SDK."""
    bases = [
        os.path.expandvars(r"%PROGRAMFILES(X86)%\Windows Kits\10\bin"),
        os.path.expandvars(r"%PROGRAMFILES%\Windows Kits\10\bin"),
    ]
    for base in bases:
        if not os.path.isdir(base):
            continue
        hits = glob.glob(
            os.path.join(base, "**", "x64", "makeappx.exe"), recursive=True
        )
        if hits:
            return sorted(hits)[-1]
    return None


def main() -> None:
    if not sys.platform.startswith("win"):
        sys.exit(
            "MSIX packaging requires Windows (makeappx.exe). Build the MSIX on "
            "Windows or let the 'Build MSIX' GitHub Actions workflow do it."
        )
    if not os.path.isdir(ONEDIR):
        sys.exit(
            f"onedir build missing at {ONEDIR}; run a --onedir PyInstaller build first"
        )
    if not os.path.isfile(MANIFEST):
        sys.exit(f"manifest missing at {MANIFEST}")
    if not os.path.isdir(ASSETS):
        sys.exit(f"logo assets missing at {ASSETS}; run tools/make_icons.py first")
    makeappx = _find_makeappx()
    if makeappx is None:
        sys.exit(
            "makeappx.exe not found; install the Windows SDK and tick "
            "'Windows App Certification Kit' in the installer."
        )

    manifest_text = open(MANIFEST, encoding="utf-8").read()
    if "REPLACE_ME" in manifest_text:
        print(
            "warning: AppxManifest.xml still has placeholder identity values; "
            "fill in Identity/Name and Identity/Publisher from the Partner "
            "Center 'Product identity' page before submitting."
        )

    # Stage a clean package root: onedir contents + manifest + logo assets.
    if os.path.isdir(STAGE):
        shutil.rmtree(STAGE)
    shutil.copytree(ONEDIR, STAGE)
    stamped = re.sub(
        r'Version="[^"]*"', f'Version="{_version4()}"', manifest_text, count=1
    )
    with open(
        os.path.join(STAGE, "AppxManifest.xml"), "w", encoding="utf-8"
    ) as handle:
        handle.write(stamped)
    shutil.copytree(ASSETS, os.path.join(STAGE, "Assets"))

    subprocess.run(
        [makeappx, "pack", "/v", "/o", "/h", "SHA256", "/d", STAGE, "/p", OUTPUT],
        check=True,
    )
    print(f"wrote {OUTPUT} (version {_version4()})")


if __name__ == "__main__":
    main()