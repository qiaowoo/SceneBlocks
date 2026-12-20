@echo off
cd /d "%~dp0..\blender"
"%~dp0..\.venv\Scripts\python.exe" serve_blender_frame.py --file "%SCENEBLOCKS_RUNTIME_DIR%\blender_live.jpg" --port 8765 --fps 24 --quality 90
