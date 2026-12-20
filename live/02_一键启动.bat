@echo off
chcp 65001 >nul
title SceneBlocks 一键启动
cd /d "%~dp0"
if exist config.bat call config.bat

if not exist ".venv\Scripts\python.exe" (
  echo [X] 还没部署，请先双击 01_一键部署.bat
  pause
  exit /b 1
)
if not defined BLENDER_EXE for /d %%D in ("C:\Program Files\Blender Foundation\Blender*") do (
  if not defined BLENDER_EXE if exist "%%~fD\blender.exe" set "BLENDER_EXE=%%~fD\blender.exe"
)
if not defined BLENDER_EXE (
  echo [X] 没找到 Blender，请编辑 config.bat 里的 BLENDER_EXE
  pause
  exit /b 1
)

if not defined SIDE_CAM_URL (
  echo [X] Set SIDE_CAM_URL in config.bat to the actual side-camera MJPEG URL.
  pause
  exit /b 1
)
powershell -NoProfile -Command "if (Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object LocalPort -in 8751,8765,8767,8800,8810) { exit 1 }; exit 0"
if errorlevel 1 (
  echo [X] A SceneBlocks port is already in use. Close the old services before starting another set.
  pause
  exit /b 1
)

set "SCENEBLOCKS_RUNTIME_DIR=%~dp0runtime"
if not exist "%SCENEBLOCKS_RUNTIME_DIR%" mkdir "%SCENEBLOCKS_RUNTIME_DIR%"
set "SCAN_FILE=%SCENEBLOCKS_RUNTIME_DIR%\sceneblocks_scan.json"

echo [1] 启动后端 8800 ...
start "SB-后端 8800" cmd /k "%~dp0scripts\run_backend.bat"
timeout /t 2 /nobreak >nul
echo [2] 启动界面 8810 / 预览流 8765 / USB 摄像头 8767 ...
start "SB-界面 8810" cmd /k "%~dp0scripts\run_ui.bat"
start "SB-预览流 8765" cmd /k "%~dp0scripts\run_preview.bat"
start "SB-USB摄像头 8767" cmd /k "%~dp0scripts\run_camera.bat"
timeout /t 2 /nobreak >nul
echo [3] 启动识别桥 / 扫描识别 ...
start "SB-识别桥" cmd /k "%~dp0scripts\run_bridge.bat"
start "SB-扫描识别" cmd /k "%~dp0scripts\run_scan.bat"
timeout /t 2 /nobreak >nul
echo [4] 启动 Blender ...
start "SB-Blender" cmd /k "%~dp0scripts\run_blender.bat"

echo [5] 等 Blender 起来 ... 打开浏览器
timeout /t 12 /nobreak >nul
start "" http://127.0.0.1:8810/

echo.
echo 已启动！浏览器地址： http://127.0.0.1:8810/
echo 如果浏览器没自动打开，手动输入上面的地址。
echo 停止：在各 SB 服务窗口按 Ctrl+C，然后关闭该次启动的 Blender 窗口。
pause
