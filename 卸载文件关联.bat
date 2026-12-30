@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "书阁.exe" (
  echo 未找到 书阁.exe。
  pause
  exit /b 1
)
start "" "书阁.exe" --unregister-associations
echo 已请求取消书阁文件关联（只移除仍指向书阁的当前用户关联项）。
timeout /t 2 >nul