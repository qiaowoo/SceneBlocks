@echo off
cd /d "%~dp0..\blender"
"%BLENDER_EXE%" --factory-startup --disable-autoexec "桌面追踪演示_模型库三件.blend" --python "start_dual_preview_live.py"
