#!/usr/bin/env bash
# 安装 shuge-local 技能到本机 Doubao skills 目录（仅复制本技能子目录，不覆盖/删除其他技能）。
# 用法: ./install.sh [--dry-run]
set -euo pipefail

SRC_DIR="$(cd "$(dirname "$0")/shuge-local" && pwd)"
TARGET_DIR="${HOME}/Doubao/skills/shuge-local"
DRY_RUN=0
for arg in "$@"; do
  case "$arg" in
    --dry-run|-DryRun|-dry-run) DRY_RUN=1 ;;
  esac
done

if [ ! -d "$SRC_DIR" ]; then
  echo "[安装] 找不到技能源目录: $SRC_DIR" >&2
  exit 1
fi

PARENT="$(dirname "$TARGET_DIR")"
if [ -d "$PARENT" ]; then
  echo "[安装] 检测到已有 skills 目录: $PARENT（只复制 shuge-local，不动其他技能）"
else
  echo "[安装] skills 目录不存在，将创建: $PARENT"
fi

if [ "$DRY_RUN" -eq 1 ]; then
  echo "[DryRun] 将复制 $SRC_DIR -> $TARGET_DIR"
  exit 0
fi

mkdir -p "$PARENT"
# 仅复制本技能子目录；已存在 shuge-local 时覆盖本技能自身文件，不触碰兄弟技能
cp -R "$SRC_DIR/." "$TARGET_DIR/"
echo "[安装] 完成: $TARGET_DIR"
