@echo off
setlocal
cd /d "%~dp0"
uv run --locked --no-dev python -m hub %*
if errorlevel 1 pause
