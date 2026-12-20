@echo off
cd /d "%~dp0..\.."
"%~dp0..\.venv\Scripts\python.exe" -m http.server 8810 --bind 127.0.0.1
