@echo off
rem Build the Windows 11 single-file executable for mMud.
rem Requires Python 3 on PATH; run from the project root.
cd /d "%~dp0"

py -m venv .venv || python -m venv .venv
.venv\Scripts\python -m pip install --quiet -r requirements.txt -r requirements-build.txt
.venv\Scripts\python tools\make_icons.py
set MDU_ONEFILE=1
.venv\Scripts\pyinstaller --noconfirm --clean mMud.spec
echo built dist\mMud.exe