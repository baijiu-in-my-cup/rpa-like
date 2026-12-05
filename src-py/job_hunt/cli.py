import argparse
import asyncio
import json
import os
import pathlib

from loguru import logger
from rebrowser_playwright.async_api import async_playwright

from job_hunt.config import (
    DEFAULT_STATE_DIR,
    SUPPORTED_PLATFORMS,
    load_config,
    load_default_platform,
    load_storage_state,
)
from job_hunt.platforms import iter_platform_collect
from job_hunt.platforms.boss.filters import (
    build_search_url,
)
from job_hunt.platforms.boss.filters import (
    validate_config as validate_boss_config,
)
from job_hunt.platforms.job51.filters import (
    build_url,
)
from job_hunt.platforms.job51.filters import (
    validate_config as validate_job51_config,
)
from job_hunt.schemas import CollectBatch, FilterConfig
from job_hunt.storage import JobStore

DEFAULT_PLATFORM = "51job"
ALL_PLATFORMS = "all"
CDP_URL = "http://127.0.0.1:9222"
PLATFORM_COOKIES = {"51job": "51job.com", "boss": "zhipin.com"}


def validate_for_platform(config: FilterConfig) -> None:
    if config.platform == "51job":
        validate_job51_config(config)
    elif config.platform == "boss":
        validate_boss_config(config)
    else:
        raise ValueError(f"不支持的采集平台：{config.platform}")


def preview_url(config: FilterConfig, city: str, page: int) -> str:
    if config.platform == "51job":
        return build_url(config, city, page)
    if config.platform == "boss":
        return build_search_url(config, city)
    raise ValueError(f"不支持的采集平台：{config.platform}")


def resolve_project_root() -> pathlib.Path:
    workspace = os.environ.get("WORKSPACE_DIR")
    if workspace:
        return pathlib.Path(workspace).expanduser().resolve()
    return pathlib.Path(__file__).resolve().parents[2]


PROJECT_ROOT = resolve_project_root()
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "job_search.toml"
DATA_DIR = PROJECT_ROOT / "output" / "job-data"
DEFAULT_DB = DATA_DIR / "jobs.db"
DEFAULT_JSONL = DATA_DIR / "jobs.jsonl"
DEFAULT_XLSX = DATA_DIR / "jobs.xlsx"

# AI: CLI 参数名 -> FilterConfig 字段名，用于把命令行覆盖应用到配置
OVERRIDE_FIELDS = {
    "platform": "platform",
    "city": "cities",
    "publish_time": "publish_time",
    "education": "education",
    "industry": "industry",
    "company_size": "company_size",
    "experience": "experience",
    "page_start": "page_start",
    "page_end": "page_end",
    "min_delay": "min_delay_seconds",
    "max_delay": "max_delay_seconds",
}
LIST_FIELDS = {"cities", "experience", "company_size"}


def add_filter_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--config",
        default=str(DEFAULT_CONFIG),
        help="友好启动用的 TOML 配置路径；命令行传入的筛选参数会覆盖对应平台的段",
    )
    parser.add_argument(
        "--no-config",
        action="store_true",
        help="完全不读取 TOML，仅用内置默认值 + 本次命令行参数运行",
    )
    parser.add_argument(
        "--platform",
        help="采集平台：51job / boss / all（并发双平台）；缺省取 TOML 的 default_platform",
    )
    parser.add_argument(
        "--city",
        action="append",
        help="城市，可重复或用逗号分隔，如 --city 广州,深圳；缺省取配置值",
    )
    parser.add_argument(
        "--publish-time", help="发布时间：24小时内/近三天/近一周/近一月"
    )
    parser.add_argument("--education", help="学历：大专/本科/硕士/博士/无学历要求 等")
    parser.add_argument(
        "--industry", help="行业中文名，如 计算机软件；传空字符串表示不限"
    )
    parser.add_argument(
        "--company-size",
        action="append",
        help="公司规模，可重复或逗号分隔；51job 会逐值循环（单次单选），BOSS 一次传多个；两平台值域不同，all 模式勿传",
    )
    parser.add_argument(
        "--experience",
        action="append",
        help="工作经验，可重复或用逗号分隔，如 --experience 1-3年,3-5年",
    )
    parser.add_argument("--page-start", type=int, help="起始页码（含）")
    parser.add_argument("--page-end", type=int, help="结束页码（含）")
    parser.add_argument("--min-delay", type=float, help="翻页前最小随机等待秒数")
    parser.add_argument("--max-delay", type=float, help="翻页前最大随机等待秒数")


def resolve_platforms(args: argparse.Namespace) -> list[str]:
    if args.platform == ALL_PLATFORMS:
        return list(SUPPORTED_PLATFORMS)
    if args.platform:
        return [args.platform]
    if args.no_config:
        return [DEFAULT_PLATFORM]
    return [load_default_platform(args.config)]


def build_overrides(args: argparse.Namespace) -> dict:
    overrides: dict = {}
    for arg_name, field_name in OVERRIDE_FIELDS.items():
        if arg_name == "platform":
            continue
        raw = getattr(args, arg_name, None)
        if raw is None:
            continue
        if field_name in LIST_FIELDS:
            values: list[str] = []
            for item in raw:
                values.extend(part.strip() for part in item.split(",") if part.strip())
            overrides[field_name] = values
        else:
            overrides[field_name] = raw
    return overrides


def resolve_configs(args: argparse.Namespace) -> list[FilterConfig]:
    overrides = build_overrides(args)
    configs: list[FilterConfig] = []
    for platform in resolve_platforms(args):
        base = (
            FilterConfig(platform=platform)
            if args.no_config
            else load_config(args.config, platform)
        )
        # AI: 命令行覆盖对所有平台一视同仁；传入只对单一平台合法的值时由校验报错，
        # AI: 让用户明确知道 all 模式下不能混用平台专属筛选条件。
        config = (
            base
            if not overrides
            else FilterConfig(**{**base.model_dump(), **overrides})
        )
        validate_for_platform(config)
        configs.append(config)
    return configs


def resolve_state_path(args: argparse.Namespace, platform: str) -> pathlib.Path | None:
    if args.no_config:
        return None
    configured = load_storage_state(args.config, platform)
    if not configured:
        return None
    path = pathlib.Path(configured)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path


async def collect_one_platform(
    config: FilterConfig, state_path: pathlib.Path | None, store: JobStore
) -> CollectBatch:
    # AI: 每个平台独立 context + 自己的 storage_state，登录态互不污染；
    # AI: 并发下各 context 的页面是独立标签，bring_to_front 只激活自己的标签。
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp(CDP_URL)
        try:
            if state_path and state_path.exists():
                logger.info(f"{config.platform} 加载登录态：{state_path}")
                context = await browser.new_context(
                    storage_state=str(state_path), no_viewport=True
                )
            else:
                if state_path:
                    logger.warning(
                        f"{config.platform} 登录态文件不存在，将无登录态采集：{state_path}"
                    )
                context = await browser.new_context(no_viewport=True)
            try:
                page = await context.new_page()
                batch: CollectBatch | None = None
                async for event in iter_platform_collect(page, config, store):
                    if event.event_type == "candidate":
                        logger.debug(event.message)
                    elif event.batch is not None:
                        batch = event.batch
                if batch is None:
                    raise RuntimeError(f"{config.platform} 采集未产生 batch_done 事件")
                return batch
            finally:
                await context.close()
        finally:
            await browser.close()


# AI: 两个并发协程共用同一个同步 JobStore；其 upsert 内无 await，
# AI: 在单线程事件循环里实际串行执行，不会产生 SQLite 写竞争。
async def run_collect_async(args: argparse.Namespace) -> None:
    configs = resolve_configs(args)
    store = JobStore(args.db)
    try:
        tasks = [
            collect_one_platform(
                config, resolve_state_path(args, config.platform), store
            )
            for config in configs
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        batches: list[CollectBatch] = []
        for config, result in zip(configs, results):
            if isinstance(result, BaseException):
                raise result
            batches.append(result)
        for batch in batches:
            logger.info(
                f"batch={batch.batch_id} platform={batch.platform} "
                f"collected={batch.collected_count} "
                f"new={batch.new_count} updated={batch.updated_count}"
            )
        logger.info(f"total_in_db={store.count()}")
    finally:
        store.close()


def run_collect(args: argparse.Namespace) -> None:
    asyncio.run(run_collect_async(args))


def run_preview(args: argparse.Namespace) -> None:
    for config in resolve_configs(args):
        logger.info(config.model_dump_json())
        # AI: 只有 51job 的单选站点需要逐个规模展开；BOSS 原生多选，一次拼全部 scale
        sizes = (config.company_size or [""]) if config.platform == "51job" else [""]
        for city in config.cities:
            for page_num in range(config.page_start, config.page_end + 1):
                for size in sizes:
                    preview_config = (
                        config
                        if not size
                        else config.model_copy(update={"company_size": [size]})
                    )
                    logger.info(preview_url(preview_config, city, page_num))


async def run_export_states_async(args: argparse.Namespace) -> None:
    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp(CDP_URL)
        try:
            if not browser.contexts:
                raise RuntimeError("CDP 浏览器没有可用 context")
            state = await browser.contexts[0].storage_state()
        finally:
            await browser.close()

    target_dir = PROJECT_ROOT / DEFAULT_STATE_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    for platform, cookie_domain in PLATFORM_COOKIES.items():
        filtered = {
            "cookies": [
                c
                for c in state.get("cookies", [])
                if cookie_domain in str(c.get("domain", ""))
            ],
            "origins": [
                o
                for o in state.get("origins", [])
                if cookie_domain in str(o.get("origin", ""))
            ],
        }
        target = target_dir / f"{platform}.json"
        target.write_text(
            json.dumps(filtered, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        logger.info(
            f"导出 {platform} 登录态 {len(filtered['cookies'])} 条 cookie：{target}"
        )


def run_export_states(args: argparse.Namespace) -> None:
    asyncio.run(run_export_states_async(args))


def run_export(args: argparse.Namespace) -> None:
    store = JobStore(args.db)
    store.export_jsonl(args.output)
    logger.info(f"exported={store.count()} to={args.output}")
    store.close()


def run_export_excel(args: argparse.Namespace) -> None:
    store = JobStore(args.db)
    store.export_excel(args.output)
    logger.info(f"exported={store.count()} to={args.output}")
    store.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="51job / BOSS 职位采集与市场分析")
    sub = parser.add_subparsers(dest="command", required=True)

    collect_parser = sub.add_parser("collect", help="执行采集")
    add_filter_args(collect_parser)
    collect_parser.add_argument("--db", default=str(DEFAULT_DB))
    collect_parser.set_defaults(func=run_collect)

    preview_parser = sub.add_parser("preview", help="预览生成的 URL（不联网）")
    add_filter_args(preview_parser)
    preview_parser.set_defaults(func=run_preview)

    export_parser = sub.add_parser("export", help="导出 JSONL")
    export_parser.add_argument("--db", default=str(DEFAULT_DB))
    export_parser.add_argument("--output", default=str(DEFAULT_JSONL))
    export_parser.set_defaults(func=run_export)

    excel_parser = sub.add_parser("export-excel", help="导出 Excel")
    excel_parser.add_argument("--db", default=str(DEFAULT_DB))
    excel_parser.add_argument("--output", default=str(DEFAULT_XLSX))
    excel_parser.set_defaults(func=run_export_excel)

    states_parser = sub.add_parser(
        "export-states", help="从 CDP 默认 context 导出并按平台拆分登录态"
    )
    states_parser.set_defaults(func=run_export_states)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
