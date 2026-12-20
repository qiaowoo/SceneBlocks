@echo off
cd /d "%~dp0..\blender"
"%~dp0..\.venv\Scripts\python.exe" serve_camera_mjpeg.py --index %CAMERA_INDEX% --port 8767
