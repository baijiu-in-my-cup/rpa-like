#!/usr/bin/env bash
# AI: biome 配置在 src-ts/biome.json，必须切到该目录执行才能被发现。
# AI: pre-commit 从仓库根调用，这里把传入的文件路径改为相对 src-ts/。
set -euo pipefail

cd "$(dirname "$0")/../src-ts"

if [ "$#" -eq 0 ]; then
  npx biome check --write .
else
  files=()
  for path in "$@"; do
    files+=("${path#src-ts/}")
  done
  npx biome check --write "${files[@]}"
fi
