@echo off
REM VoiceCapture 悬浮球一键启动
REM 双击此文件即可启动悬浮球

cd /d "%~dp0"

REM 优先使用项目内 venv，不存在则用系统 python
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\pythonw.exe" ball.py
) else (
    pythonw ball.py
)
