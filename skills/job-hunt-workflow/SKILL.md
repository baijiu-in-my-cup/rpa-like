---
name: job-hunt-workflow
description: 用于求职招聘场景的 51job / BOSS 直聘岗位采集与市场分析。当用户要求采集职位、分析岗位市场、了解技能要求、生成投递清单、或提到 51job/前程无忧/BOSS 直聘/zhipin 时使用。执行脚本位于 src-py/job_hunt/，本 Skill 提供调用入口与参数说明。
agent_created: true
---

# Job Hunt Workflow

## Overview

采集 51job 与 BOSS 直聘的职位列表并做市场分析。核心代码是项目 `src-py/job_hunt/` 下的 Python 模块（uv virtual project，通过 PYTHONPATH 直接导入）；平台适配器位于 `job_hunt/platforms/`，两平台对称组织。本 Skill 只提供共享调用入口，平台专属知识见 `references/job51.md` 与 `references/boss.md`。

## Prerequisites

- 本机 CDP Chrome 运行在 `http://127.0.0.1:9222`，窗口以 `--start-maximized` 启动
- 采集 51job 前需已打开其页面通过 WAF 验证；采集 BOSS 前需已登录 BOSS Web（并发前先 `export-states`，见下）
- Python 环境：`src-py/.venv`（用 `uv run` 调用）
- 工作目录：`src-py/`（PYTHONPATH 已由 workspace 配置指向此目录）
- 可选环境变量 `WORKSPACE_DIR`：项目根目录，用于定位 `config/` 与 `output/job-data/`；未设置时回退到代码文件位置推导

## Quick Start

```bash
cd src-py

# 首次并发前：从 CDP 默认 context 拆分登录态（单平台跑可跳过）
uv run python -m job_hunt.cli export-states

# 单平台采集（以 51job 为例）
uv run python -m job_hunt.cli preview --no-config --platform 51job --city 广州 --publish-time 近三天 --education 本科 --industry 计算机软件 --experience 1-3年 --page-start 1 --page-end 20
uv run python -m job_hunt.cli collect --no-config --platform 51job --city 广州 --publish-time 近三天 --education 本科 --industry 计算机软件 --experience 1-3年 --page-start 1 --page-end 20

# 双平台并发：两独立 context 各带登录态，asyncio.gather 同时采集
uv run python -m job_hunt.cli preview --platform all --city 广州 --education 本科 --experience 1-3年 --page-start 1 --page-end 2
uv run python -m job_hunt.cli collect --platform all --city 广州 --education 本科 --experience 1-3年 --page-start 1 --page-end 2

# 导出
uv run python -m job_hunt.cli export
uv run python -m job_hunt.cli export-excel
```

平台专属参数（如 51job 的 `--publish-time` / `--industry`、两平台值域不同的 `--company-size`）见对应 reference。不传任何筛选参数时，读写默认落在 `output/job-data/`（`jobs.db` / `jobs.jsonl` / `jobs.xlsx`）。

## 配置优先级

`collect` 与 `preview` 共享同一套筛选参数，优先级为 **内置默认值 < TOML 对应平台段 < 命令行参数**：

- **命令行参数（推荐）**：每次运行直接指定筛选条件，不改动用户的 TOML。`preview` 会打印最终生效的完整配置，便于确认。
- **TOML**：项目根 `config/job_search.toml`，按平台分段（`[51job]` / `[boss]`），是用户自己维护的"友好启动"配置。顶层 `default_platform` 决定未指定 `--platform` 时读哪一段；命令行传了同名字段就覆盖该段。
- **`--no-config`**：完全不读 TOML，只用内置默认值 + 本次命令行参数。Agent 代跑时应带上它，确保不受用户私有配置影响。

可用参数（字段名与 TOML 段内字段一一对应）：

| CLI 参数 | 对应字段 | 说明 |
|---|---|---|
| `--city` | `cities` | 可重复或逗号分隔，如 `--city 广州,深圳` |
| `--publish-time` | `publish_time` | 24小时内/近三天/近一周/近一月；仅 51job，BOSS 留空 |
| `--education` | `education` | 大专/本科/硕士/博士/无学历要求 等 |
| `--industry` | `industry` | 中文行业名，值域按平台不同，见 `references/job51.md` / `references/boss.md`；空串表示不限 |
| `--company-size` | `company_size` | 值域按平台不同；51job 逐值循环，BOSS 一次多选 |
| `--experience` | `experience` | 可重复或逗号分隔，如 `--experience 1-3年,3-5年` |
| `--page-start` / `--page-end` | 页码范围 | 含两端，页面实际页数不足时自动停止 |
| `--min-delay` / `--max-delay` | 随机等待秒数 | 仅 51job 读取；BOSS 在采集器内硬编码 25–45 秒 |
| `--config` | — | 指定 TOML 路径；默认 `config/job_search.toml` |
| `--platform` | `platform` | `51job`（默认）/ `boss` / `all`（并发双平台）；缺省取 TOML 的 `default_platform` |

筛选中文名须与对应平台 `filters.py` 的映射键完全一致；非法值会直接抛异常并列出合法选项，不会静默忽略。页码完全由你掌控，脚本不做自动增量判断——例如上次看到第 3 页，这次 `--page-start 4` 即从第 4 页采起。

## 双平台并发执行（--platform all）

`all` 是**真并发**：整条采集链是 async（`async_playwright` + `asyncio.gather`），每个平台用 `browser.new_context()` 建独立 context、各自加载自己的登录态，同时采集，各产生一个 batch，写进同一个库按 `(platform, job_id)` 区分。并发协程共用同一个同步 `JobStore`，其 `upsert()` 内无 `await`，在单线程事件循环里实际串行写入，不会有 SQLite 写竞争。任一平台抛异常时 `gather` 会等两边都结束后统一抛出，不会半途留下半个批次。

**登录态准备**（并发前做一次）：`export-states` 从 CDP 默认 context 导出 storage_state，按域名拆成 `output/job-data/states/51job.json` 与 `boss.json`（51job 匹配 `51job.com`，BOSS 匹配 `zhipin.com`）。TOML 两段的 `storage_state` 字段指向这两个文件；文件不存在则无登录态采集（会告警）。context 用 `no_viewport=True` 让页面视口跟随窗口（默认固定 1280×720），配合 Chrome 的 `--start-maximized` 给 BOSS 滚动加载留足视口；采集代码不主动调 CDP 最大化窗口。

- 命令行筛选条件会同时应用到两个平台，所以 `all` 只能传两边都合法的字段：`--city` / `--education` / `--experience` / `--page-start` / `--page-end`。平台专属字段（`--publish-time`、`--industry`、`--company-size`，两边值域不同）不要通过命令行传，传了会在校验阶段直接报错；要给两平台配不同筛选条件，就维护好 TOML 两段后直接 `collect --platform all`。
- 采集用的临时 context 在结束时关闭，窗口会消失；**不会动你 CDP 里原有的标签页**。谁开谁关，不保留。
- 任一平台检测到验证码/风控会立即停止整个采集，不重试、不换 IP。

## Workflow

1. 首次并发前运行 `export-states` 拆分登录态（单平台跑可跳过）
2. 读对应平台的 `references/job51.md` 或 `references/boss.md`，确认筛选值域与采集机制
3. 用 CLI 参数指定筛选条件（或让用户自己维护 TOML 做友好启动）
4. 先运行 `preview` 确认打印出的配置与 URL 符合预期
5. 运行 `collect` 采集，关注输出中的 `new/updated` 计数
6. 运行 `export` / `export-excel` 导出，再做市场分析

## 数据说明

两平台共用同一个 SQLite 库，按 `(platform, job_id)` 做 upsert：首次出现记 `first_seen_at`，重复出现更新 `last_seen_at` 和可能变化的字段。使用 `src-py/database` 的同步 SQLite/SQLAlchemy 引擎；`interactions` 表记录后续对岗位的聊天/投递动作。采集器通过 `iter_collect()` 在岗位入库后 yield `candidate` 事件，批次结束 yield `batch_done` 事件。统一字段定义、来源、存储与导出细节见 `references/schema.md`。

## Resources

### scripts/
薄 wrapper，调用 `src-py/job_hunt/` 的 CLI。

### references/
- `job51.md` — 51job 采集机制、筛选值到 URL 参数的完整映射、已知限制
- `boss.md` — BOSS 采集机制、风控与请求预算、筛选码映射、已知限制与前辈踩坑记录
- `schema.md` — 两平台共享的数据字段定义、来源与存储结构
