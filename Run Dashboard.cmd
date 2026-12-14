@echo off
rem Double-click to open the Veitur dashboard in your browser. Close this window to stop it.
cd /d "%~dp0"
uv run veitur dashboard
pause
