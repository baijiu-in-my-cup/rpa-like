#!/usr/bin/env bash
# ruff 的 project_root / src 由当前工作目录决定，--config 只加载规则不改 root。
# pre-commit 从仓库根执行，这里切到 src-py/，让 ruff 与编辑器使用相同的项目视角：
# 自动发现 pyproject.toml（含 requires-python）、自动识别 src-py 下所有包为第一方，
# 无需写死 known-first-party。
set -euo pipefail
cd "$(dirname "$0")/../src-py"
exec .venv/Scripts/ruff.exe "$@"
