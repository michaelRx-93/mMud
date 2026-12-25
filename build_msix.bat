@echo off
rem Build the Microsoft Store MSIX package for mMud (Windows only).
rem Requires Python 3 on PATH and the Windows SDK (makeappx.exe, shipped
rem with the 'Windows App Certification Kit' feature).
cd /d "%~dp0"

py -m venv .venv || python -m venv .venv
.venv\Scripts\python -m pip install --quiet -r requirements.txt -r requirements-build.txt
.venv\Scripts\python tools\make_icons.py
.venv\Scripts\pyinstaller --noconfirm --clean --onedir --windowed --name mMud --icon mMud.ico app.py
.venv\Scripts\python tools\make_msix.py
echo built dist\mMud.msix