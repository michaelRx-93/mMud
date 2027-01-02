# -*- mode: python ; coding: utf-8 -*-
"""mMud build spec — hand-written (do not regenerate with `pyinstaller app.py`).

Only QtCore/QtGui/QtWidgets are used. The spec excludes every other Qt module
and drops the Qt plugins that link those modules (they are what pulls QtQml,
QtQuick, QtPdf, QtSvg, QtNetwork, QtOpenGL, QtVirtualKeyboard* into the bundle).
"""

import sys

_ICON = 'mMud.icns' if sys.platform == 'darwin' else 'mMud.ico'

# Qt modules mMud never imports (verified by grep of the source tree).
_EXCLUDES = [
    'PySide6.QtDBus', 'PySide6.QtNetwork', 'PySide6.QtOpenGL', 'PySide6.QtPdf',
    'PySide6.QtQml', 'PySide6.QtQmlMeta', 'PySide6.QtQmlModels', 'PySide6.QtQmlWorkerScript',
    'PySide6.QtQmlFeatures', 'PySide6.QtQuick', 'PySide6.QtQuickWidgets', 'PySide6.QtSvg',
    'PySide6.QtVirtualKeyboard', 'PySide6.QtVirtualKeyboardQml', 'PySide6.QtMultimedia',
    'PySide6.QtMultimediaWidgets', 'PySide6.QtCharts', 'PySide6.QtDataVisualization',
    'PySide6.QtQuick3D', 'PySide6.QtBluetooth', 'PySide6.QtPositioning', 'PySide6.QtSensors',
    'PySide6.QtWebEngine', 'PySide6.QtWebChannel', 'PySide6.QtConcurrent', 'PySide6.QtPrintSupport',
    'PySide6.QtRemoteObjects', 'PySide6.QtSpatialAudio', 'PySide6.QtQuickControls2',
    'PySide6.QtQuickControls1', 'PySide6.Qt3DCore', 'PySide6.Qt3DRender', 'PySide6.Qt3DInput',
    'PySide6.Qt3DExtras', 'PySide6.QtHelp', 'PySide6.QtTest', 'PySide6.QtUiTools', 'PySide6.QtXml',
    'PySide6.QtXmlPatterns', 'PySide6.QtSvgWidgets',
]

# Qt plugins whose presence is what drags unused frameworks into the bundle.
# Dropped here (before the dependency walk) so the frameworks they link never
# get collected either.
_DROP_PLUGIN_PATTERNS = [
    'libqsvgicon',      # links QtSvg
    'libqsvg',          # links QtSvg
    'libqpdf',          # links QtPdf
    'libqtvirtualkeyboardplugin',  # links QtNetwork/QtOpenGL/QtQml/QtQuick/QtVirtualKeyboard*
    'libqtuiotouchplugin',         # links QtNetwork
]

# Qt frameworks that are only reachable through the dropped plugins.
_DROP_FRAMEWORK_PATTERNS = [
    'QtPdf', 'QtSvg', 'QtVirtualKeyboard', 'QtVirtualKeyboardQml',
    'QtOpenGL', 'QtQml', 'QtQuick', 'QtQmlModels', 'QtQmlMeta',
    'QtQmlWorkerScript', 'QtNetwork',
]

a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=_EXCLUDES,
    noarchive=False,
    optimize=0,
)

def _keep_entry(entry):
    name = entry[0]
    if any(pat in name for pat in _DROP_PLUGIN_PATTERNS):
        return False
    if any(pat in name for pat in _DROP_FRAMEWORK_PATTERNS):
        return False
    return True

a.binaries = [entry for entry in a.binaries if _keep_entry(entry)]
a.datas = [entry for entry in a.datas if _keep_entry(entry)]

pyz = PYZ(a.pure)

import os
_ONEFILE = os.environ.get('MDU_ONEFILE') == '1'

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=not _ONEFILE,
    name='mMud',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[_ICON],
)

if _ONEFILE:
    # One-file build (Windows standalone exe): the EXE bundles everything.
    pass
elif sys.platform == 'darwin':
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=True,
        upx_exclude=[],
        name='mMud',
    )
    app = BUNDLE(
        coll,
        name='mMud.app',
        icon=_ICON,
        bundle_identifier=None,
    )
else:
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=True,
        upx_exclude=[],
        name='mMud',
    )
