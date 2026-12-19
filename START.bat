@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
if exist ".venv\Scripts\python.exe" goto deps
where py >nul 2>&1
if errorlevel 1 (
  python -m venv .venv
) else (
  py -3 -m venv .venv
)
if errorlevel 1 goto fail
:deps
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m pip install -r requirements-embed.txt
".venv\Scripts\python.exe" get_embedder.py
echo Hackcell acilir. Dayandirmaq ucun Ctrl+C
".venv\Scripts\python.exe" demo.py
if errorlevel 1 goto fail
exit /b 0
:fail
echo README.md faylında Python və quraşdırma təlimatını yoxlayın.
pause
exit /b 1
