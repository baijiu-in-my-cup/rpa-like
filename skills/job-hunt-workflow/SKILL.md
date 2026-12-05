---
name: job-hunt-workflow
description: 用于求职招聘场景的 51job 岗位采集与市场分析。当用户要求采集职位、分析岗位市场、了解技能要求、生成投递清单、或提到 51job/前程无忧时使用。执行脚本位于 src-py/job_hunt/，本 Skill 提供调用入口与参数说明。
agent_created: true
---

# Job Hunt Workflow

## Overview

采集 51job 职位列表并做市场分析。核心代码是项目 `src-py/job_hunt/` 下的 Python 模块（uv virtual project，通过 PYTHONPATH 直接导入），本 Skill 只提供调用入口和领域知识。

## Prerequisites

- 本机 CDP Chrome 运行在 `http://127.0.0.1:9222`，且已打开 51job 页面通过 WAF 验证
- Python 环境：`src-py/.venv`（用 `uv run` 调用）
- 工作目录：`src-py/`（PYTHONPATH 已由 workspace 配置指向此目录）
- 可选环境变量 `WORKSPACE_DIR`：项目根目录，用于定位 `config/` 与 `output/job-data/`；未设置时回退到代码文件位置推导

## Quick Start

```bash
cd src-py
uv run python -m job_hunt.cli preview   --no-config --city 广州 --publish-time 近三天 --education 本科 --industry 计算机软件 --experience 1-3年 --page-start 1 --page-end 20 --min-delay 5 --max-delay 12
uv run python -m job_hunt.cli collect   --no-config --city 广州 --publish-time 近三天 --education 本科 --industry 计算机软件 --experience 1-3年 --page-start 1 --page-end 20 --min-delay 5 --max-delay 12
uv run python -m job_hunt.cli export
uv run python -m job_hunt.cli export-excel
```

不传任何筛选参数时，读写默认落在 `output/job-data/`（`jobs.db` / `jobs.jsonl` / `jobs.xlsx`）。

## 配置优先级

`collect` 与 `preview` 共享同一套筛选参数，优先级为 **内置默认值 < JSON < 命令行参数**：

- **命令行参数（推荐）**：每次运行直接指定筛选条件，不改动用户的 JSON。`preview` 会打印最终生效的完整配置，便于确认。
- **JSON**：项目根 `config/job_search_51job.json`，是用户自己维护的"友好启动"配置；命令行传了同名字段就覆盖它。
- **`--no-config`**：完全不读 JSON，只用内置默认值 + 本次命令行参数。Agent 代跑时应带上它，确保不受用户私有配置影响。

可用参数（字段名与 JSON 一一对应）：

| CLI 参数 | 对应字段 | 说明 |
|---|---|---|
| `--city` | `cities` | 可重复或逗号分隔，如 `--city 广州,深圳` |
| `--publish-time` | `publish_time` | 24小时内/近三天/近一周/近一月 |
| `--education` | `education` | 大专/本科/硕士/博士/无学历要求 等 |
| `--industry` | `industry` | 中文行业名，见 `references/url-params.md`；空串表示不限 |
| `--experience` | `experience` | 可重复或逗号分隔，如 `--experience 1-3年,3-5年` |
| `--page-start` / `--page-end` | 页码范围 | 含两端，页面实际页数不足时自动停止 |
| `--min-delay` / `--max-delay` | 随机等待秒数 | 默认 2–5 秒，用于降低触发风控的概率 |
| `--config` | — | 指定 JSON 路径；默认 `config/job_search_51job.json` |

行业名须与 `references/url-params.md` 完全一致。非法值会直接抛异常并列出合法选项，不会静默忽略。

慢是刻意的：不要为了提速把 delay 调低或改成 0。页码完全由你掌控，脚本不做自动增量判断——例如上次看到第 3 页，这次 `--page-start 4` 即从第 4 页采起。

## Workflow

1. 用 CLI 参数指定筛选条件（或让用户自己维护 JSON 做友好启动）
2. 先运行 `preview` 确认打印出的配置与 URL 符合预期
3. 运行 `collect` 采集，关注输出中的 `new/updated` 计数
4. 运行 `export` / `export-excel` 导出，再做市场分析

## 数据说明

采集源是 51job 旧版列表页（`jobs.51job.com`）。字段提取全部用 Playwright locator 逐张卡片读取，不注入 JS：`sensorsdata` 属性提供结构化主干，`p.info`/`p.order`/`p.text` 补充可见文本。字段定义与来源见 `references/schema.md`。

数据库使用 `src-py/database` 的同步 SQLite/SQLAlchemy 引擎，按 `(platform, job_id)` 做 upsert：首次出现记 `first_seen_at`，重复出现更新 `last_seen_at` 和可能变化的 `publish_time`（HR 刷新所致）。BOSS 无发布时间时 `publish_time` 留空，改用 `job_update_time` 保存页面更新时间。采集器通过 `iter_collect()` 在岗位入库后 yield `candidate` 事件，批次结束 yield `batch_done` 事件；`interactions` 表记录后续对岗位的聊天/投递动作。

## 已知限制

- 关键词搜索走新版 SPA（`we.51job.com/pc/search`），URL 不带参数，暂不支持
- 详情页完整工作地址未采集，v1 只取列表页行政区级 `area`
- 页码范围由 `page_start`/`page_end` 控制，页面实际页数不足时自动停止
- 若页面返回“没有找到符合你/您条件的职位”（站点两种文案都出现过）：先刷新当前页 1 次；刷新后仍无数据则判定列表结束、正常退出。这可能是列表到底，也可能是站点瞬时 bug
- 检测到验证码/安全验证页面会立即停止整个采集，不做任何重试；遇到时应停止操作，不要换 IP 或反复尝试

## Resources

### scripts/
薄 wrapper，调用 `src-py/job_hunt/` 的 CLI。

### references/
- `url-params.md` — 中文筛选值到 URL 参数的完整映射表
- `schema.md` — 数据字段定义、来源与存储结构
