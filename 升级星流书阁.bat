@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title 星流书阁 · 安全升级
echo.
echo 星流书阁绿色版安全升级：只复制程序文件，保留 data 和 config.json。
echo.
if exist "runtime\python\python.exe" goto :use_runtime
where py >nul 2>nul
if not errorlevel 1 goto :use_py
python upgrade_portable.py --new "%~dp0." --takeover
goto :done
:use_py
py -3 upgrade_portable.py --new "%~dp0." --takeover
goto :done
:use_runtime
"runtime\python\python.exe" upgrade_portable.py --new "%~dp0." --takeover
:done
echo.
pause
