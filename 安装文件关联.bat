@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "书阁.exe" (
  echo 未找到 书阁.exe，请确认书阁目录完整。
  pause
  exit /b 1
)
start "" "书阁.exe" --register-associations
echo 已请求书阁注册当前用户文件关联（.epub / .txt / .pdf / .mobi / .azw3 等，仅写入 HKCU，不需要管理员）。
timeout /t 2 >nul