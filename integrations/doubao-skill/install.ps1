# 安装 shuge-local 技能到本机 Doubao skills 目录（仅复制本技能子目录，不覆盖/删除其他技能）。
# 用法: ./install.ps1 [-DryRun]
param(
  [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$SrcDir = Join-Path $PSScriptRoot "shuge-local"
$Parent = Join-Path $env:USERPROFILE "Doubao\skills"
$Target = Join-Path $Parent "shuge-local"

if (-not (Test-Path $SrcDir)) {
  Write-Host "[安装] 找不到技能源目录: $SrcDir" -ForegroundColor Red
  exit 1
}

if (Test-Path $Parent) {
  Write-Host "[安装] 检测到已有 skills 目录: $Parent（只复制 shuge-local，不动其他技能）"
} else {
  Write-Host "[安装] skills 目录不存在，将创建: $Parent"
}

if ($DryRun) {
  Write-Host "[DryRun] 将复制 $SrcDir -> $Target"
  exit 0
}

New-Item -ItemType Directory -Force -Path $Parent | Out-Null
# 仅复制本技能子目录；已存在 shuge-local 时覆盖本技能自身文件，不触碰兄弟技能
Copy-Item -Path (Join-Path $SrcDir "*") -Destination $Target -Recurse -Force
Write-Host "[安装] 完成: $Target"
