@echo off
cd /d "%~dp0..\blender"
"%~dp0..\.venv\Scripts\python.exe" -u dual_camera_bridge.py --top http://127.0.0.1:8767/preview.mjpg --side "%SIDE_CAM_URL%" --ship-cube 1 --ship-b-cube 6 --ship-c-cube 5 --builtin -1
