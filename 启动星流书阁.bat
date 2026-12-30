@echo off
rem Xingliu Shuge local library launcher (portable, no install needed)
rem Optional args: --port 8765 --library "D:\novels" --host 0.0.0.0
cd /d "%~dp0"
title Xingliu Shuge Library
if exist "runtime\python\python.exe" goto :use_runtime
where py >nul 2>nul
if not errorlevel 1 goto :use_py
python server.py %*
goto :end
:use_py
py server.py %*
goto :end
:use_runtime
"runtime\python\python.exe" server.py %*
:end
if errorlevel 1 pause