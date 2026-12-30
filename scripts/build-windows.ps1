#requires -Version 7.0
<#
.SYNOPSIS
构建星流书阁 Windows 绿色便携包（未签名）到暂存目录。

.DESCRIPTION
- 用 Windows 自带 .NET Framework 4.x 的 csc.exe 从 desktop/ShugeShell.cs 编译 星流书阁.exe
- 从白名单复制源码、web、文档与脚本
- 准备 runtime/python：默认从 python.org 下载固定版本的 embeddable zip；
  也可用 -RuntimeDirectory 指定本机已有 Python 运行时（离线构建/本地验证）
- 可由 SignPath 的 GitHub Actions 工作流在 GitHub 托管 Windows 运行器上调用

.PARAMETER Version
版本字符串；省略时自动读取 server.py 的 VERSION。

.PARAMETER PythonVersion
Python embeddable 版本，默认 3.12.10。

.PARAMETER OutputDirectory
暂存输出目录，默认 build/stage；脚本会在其中创建 星流书阁/ 文件夹。

.PARAMETER RuntimeDirectory
可选：本机已有 Python embeddable 目录（包含 python.exe），指定后不联网下载。

.PARAMETER PythonCacheDirectory
Python embeddable zip 的缓存目录，默认 build/cache。
#>
[CmdletBinding()]
param(
    [string]$Version = "",
    [string]$PythonVersion = "3.12.10",
    [string]$OutputDirectory = "build/stage",
    [string]$RuntimeDirectory = "",
    [string]$PythonCacheDirectory = "build/cache"
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$RepoRoot = Split-Path -Parent $PSScriptRoot

function Resolve-RepoPath([string]$Path) {
    if ([System.IO.Path]::IsPathRooted($Path)) { return $Path }
    return (Join-Path $RepoRoot $Path)
}

if (-not $Version) {
    $line = Select-String -LiteralPath (Join-Path $RepoRoot "server.py") -Pattern '^VERSION\s*=\s*"([^"]+)"' | Select-Object -First 1
    if (-not $line) { throw "无法从 server.py 读取 VERSION" }
    $Version = $line.Matches[0].Groups[1].Value
}

$OutputDirectory = Resolve-RepoPath $OutputDirectory
$AppDir = Join-Path $OutputDirectory "星流书阁"
if (Test-Path -LiteralPath $AppDir) { Remove-Item -LiteralPath $AppDir -Recurse -Force }
New-Item -ItemType Directory -Path $AppDir -Force | Out-Null

Write-Host "[1/4] 编译桌面壳 星流书阁.exe ..."
$cscCandidates = @(
    (Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"),
    (Join-Path $env:WINDIR "Microsoft.NET\Framework\v4.0.30319\csc.exe")
)
$csc = $cscCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $csc) { throw "未找到 .NET Framework 4.x 的 csc.exe；请在 Windows 10/11 上构建" }
$exePath = Join-Path $AppDir "星流书阁.exe"
$iconPath = Join-Path $RepoRoot "desktop\shuge.ico"
$manifestPath = Join-Path $RepoRoot "desktop\app.manifest"
$shellSource = Join-Path $RepoRoot "desktop\ShugeShell.cs"
$cscArgs = @(
    "/nologo",
    "/target:winexe",
    "/optimize+",
    "/codepage:65001",
    "/win32icon:$iconPath",
    "/win32manifest:$manifestPath",
    "/r:System.dll",
    "/r:System.Drawing.dll",
    "/r:System.Windows.Forms.dll",
    "/out:$exePath",
    $shellSource
)
& $csc @cscArgs
if ($LASTEXITCODE -ne 0) { throw "csc.exe 编译失败（退出码 $LASTEXITCODE）" }
$vi = (Get-Item -LiteralPath $exePath).VersionInfo
Write-Host ("      已生成 星流书阁.exe (" + (Get-Item -LiteralPath $exePath).Length + " 字节, FileVersion=" + $vi.FileVersion + ", ProductVersion=" + $vi.ProductVersion + ")")

Write-Host "[2/4] 复制程序文件 ..."
$rootFiles = @(
    "server.py",
    "shuge_auth.py",
    "shuge_ext.py",
    "shuge_formats.py",
    "shuge_fts.py",
    "shuge_ops.py",
    "shuge_qr.py",
    "shuge_errors.py",
    "shuge_offline.py",
    "shuge_safety.py",
    "启动星流书阁.bat",
    "升级星流书阁.bat",
    "upgrade_portable.py",
    "停止星流书阁.bat",
    "安装文件关联.bat",
    "卸载文件关联.bat",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "README.md",
    "README_EN.md",
    "CHANGELOG.md",
    "使用说明.md",
    "使用说明书.md",
    "功能全介绍.md",
    "用户须知.md",
    "隐私说明.md",
    "首次使用说明.txt",
    "SIGNING_POLICY.md",
    "THIRD_PARTY_NOTICES.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "规则包示例.json",
    "config.example.json",
    "Dockerfile",
    "docker-compose.yml"
)
foreach ($rel in $rootFiles) {
    $src = Join-Path $RepoRoot $rel
    if (-not (Test-Path -LiteralPath $src)) { throw "缺少文件：$rel" }
    Copy-Item -LiteralPath $src -Destination (Join-Path $AppDir $rel)
}
foreach ($dir in @("web", "desktop", "deploy", "docs")) {
    $src = Join-Path $RepoRoot $dir
    if (-not (Test-Path -LiteralPath $src)) { throw "缺少目录：$dir" }
    Copy-Item -LiteralPath $src -Destination (Join-Path $AppDir $dir) -Recurse
}
if (Test-Path -LiteralPath (Join-Path $AppDir "__pycache__")) {
    Remove-Item -LiteralPath (Join-Path $AppDir "__pycache__") -Recurse -Force
}

Write-Host "[3/4] 准备 Python 运行时 ..."
$runtimeTarget = Join-Path $AppDir "runtime\python"
New-Item -ItemType Directory -Path $runtimeTarget -Force | Out-Null
if ($RuntimeDirectory) {
    $runtimeSource = Resolve-RepoPath $RuntimeDirectory
    if (-not (Test-Path -LiteralPath (Join-Path $runtimeSource "python.exe"))) {
        throw "RuntimeDirectory 中未找到 python.exe：$runtimeSource"
    }
    Copy-Item -Path (Join-Path $runtimeSource "*") -Destination $runtimeTarget -Recurse -Force
    Write-Host "      使用本机运行时：$runtimeSource"
} else {
    $cacheDir = Resolve-RepoPath $PythonCacheDirectory
    New-Item -ItemType Directory -Path $cacheDir -Force | Out-Null
    $zipPath = Join-Path $cacheDir "python-$PythonVersion-embed-amd64.zip"
    if (-not (Test-Path -LiteralPath $zipPath)) {
        $url = "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-amd64.zip"
        Write-Host "      下载 $url"
        Invoke-WebRequest -Uri $url -OutFile $zipPath
    }
    $zipLen = (Get-Item -LiteralPath $zipPath).Length
    if ($zipLen -lt 1000000) { throw "Python embeddable 压缩包异常（$zipLen 字节）" }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    Remove-Item -LiteralPath $runtimeTarget -Recurse -Force
    [System.IO.Compression.ZipFile]::ExtractToDirectory($zipPath, $runtimeTarget)
    Write-Host "      已解压 $zipPath ($zipLen 字节)"
}
$pyExe = Join-Path $runtimeTarget "python.exe"
if (-not (Test-Path -LiteralPath $pyExe)) { throw "runtime/python 准备失败：未找到 python.exe" }
$pyVer = & $pyExe --version 2>&1
if ($LASTEXITCODE -ne 0) { throw "runtime/python 无法启动：$pyVer" }
Write-Host "      $pyVer"

Write-Host "[4/4] 完成"
Write-Host "      暂存目录：$AppDir"
Write-Host "      版本：$Version"