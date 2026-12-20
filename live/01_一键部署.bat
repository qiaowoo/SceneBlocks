@echo off
chcp 65001 >nul
title SceneBlocks 一键部署
cd /d "%~dp0"
if exist config.bat call config.bat

echo ============================================================
echo   SceneBlocks 片场  Windows 一键部署
echo ============================================================
echo.

rem ---------- 1) 检查 Python ----------
set "PY="
where py >nul 2>nul
if not errorlevel 1 (
  py -3.12 --version >nul 2>nul
  if not errorlevel 1 set "PY=py -3.12"
)
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo [X] 没找到 Python。请先安装 Python 3.9-3.12 64 位： https://www.python.org/downloads/windows/
  echo     安装时勾选 "Add python.exe to PATH"，然后重新双击本文件。
  pause
  exit /b 1
)
echo [1/3] Python:
%PY% --version
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv
if errorlevel 1 (
  echo [X] 创建虚拟环境失败，请检查 Python 安装。
  pause
  exit /b 1
)
call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo [X] 安装依赖失败，请检查网络后重试。
  pause
  exit /b 1
)
echo [2/3] Python 依赖安装完成

rem ---------- 2) 找 Blender ----------
if defined BLENDER_EXE if exist "%BLENDER_EXE%" goto :blender_found
for /d %%D in ("C:\Program Files\Blender Foundation\Blender*") do (
  if not defined BLENDER_EXE if exist "%%~fD\blender.exe" set "BLENDER_EXE=%%~fD\blender.exe"
)
for /d %%D in ("C:\Program Files (x86)\Blender Foundation\Blender*") do (
  if not defined BLENDER_EXE if exist "%%~fD\blender.exe" set "BLENDER_EXE=%%~fD\blender.exe"
)
:blender_found
if not defined BLENDER_EXE (
  echo [X] 没找到 Blender。请安装 Blender（建议 5.x）: https://www.blender.org/download/
  echo     如果装在别处，请编辑 config.bat 里的 BLENDER_EXE。
  pause
  exit /b 1
)
echo [3/3] Blender: %BLENDER_EXE%

if not exist runtime mkdir runtime

echo.
echo ============================================================
echo  部署完成！现在双击 02_一键启动.bat
echo ============================================================
pause
