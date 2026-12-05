import argparse
import os
import pathlib

from loguru import logger
from rebrowser_playwright.sync_api import sync_playwright

from job_hunt.collector import iter_collect
from job_hunt.filters import build_url, load_config, validate_config
from job_hunt.schemas import FilterConfig
from job_hunt.storage import JobStore


def resolve_project_root() -> pathlib.Path:
    """优先用 WORKSPACE_DIR 定位项目根，未设置时回退到代码文件位置推导。"""
    workspace = os.environ.get("WORKSPACE_DIR")
    if workspace:
        return pathlib.Path(workspace).expanduser().resolve()
    return pathlib.Path(__file__).resolve().parents[2]


PROJECT_ROOT = resolve_project_root()
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "job_search_51job.json"
DATA_DIR = PROJECT_ROOT / "output" / "job-data"
DEFAULT_DB = DATA_DIR / "jobs.db"
DEFAULT_JSONL = DATA_DIR / "jobs.jsonl"
DEFAULT_XLSX = DATA_DIR / "jobs.xlsx"
CDP_URL = "http://127.0.0.1:9222"

# AI: CLI 参数名 -> FilterConfig 字段名，用于把命令行覆盖应用到配置
OVERRIDE_FIELDS = {
    "platform": "platform",
    "city": "cities",
    "publish_time": "publish_time",
    "education": "education",
    "industry": "industry",
    "experience": "experience",
    "page_start": "page_start",
    "page_end": "page_end",
    "min_delay": "min_delay_seconds",
    "max_delay": "max_delay_seconds",
}
LIST_FIELDS = {"cities", "experience"}


def add_filter_args(parser: argparse.ArgumentParser) -> None:
    """注册一套筛选参数，collect / preview 共用。"""
    parser.add_argument(
        "--config",
        default=str(DEFAULT_CONFIG),
        help="友好启动用的 JSON 配置路径；命令行传入的筛选参数会覆盖其中的同名字段",
    )
    parser.add_argument(
        "--no-config",
        action="store_true",
        help="完全不读取 JSON，仅用内置默认值 + 本次命令行参数运行",
    )
    parser.add_argument("--platform", help="采集平台，当前仅支持 51job；缺省取配置值")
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
        "--experience",
        action="append",
        help="工作经验，可重复或用逗号分隔，如 --experience 1-3年,3-5年",
    )
    parser.add_argument("--page-start", type=int, help="起始页码（含）")
    parser.add_argument("--page-end", type=int, help="结束页码（含）")
    parser.add_argument("--min-delay", type=float, help="翻页前最小随机等待秒数")
    parser.add_argument("--max-delay", type=float, help="翻页前最大随机等待秒数")


def resolve_config(args: argparse.Namespace) -> FilterConfig:
    """配置优先级：内置默认值 < JSON（友好启动）< 本次 CLI 参数。"""
    if args.no_config:
        base = FilterConfig()
    else:
        base = load_config(args.config)

    overrides: dict = {}
    for arg_name, field_name in OVERRIDE_FIELDS.items():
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

    if not overrides:
        config = base
    else:
        config = FilterConfig(**{**base.model_dump(), **overrides})
    validate_config(config)
    return config


def run_collect(args: argparse.Namespace) -> None:
    config = resolve_config(args)
    store = JobStore(args.db)

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP_URL)
        context = browser.contexts[0]
        page = context.pages[0] if context.pages else context.new_page()
        batch = None
        for event in iter_collect(page, config, store):
            if event.event_type == "candidate":
                logger.debug(event.message)
            elif event.batch is not None:
                batch = event.batch
        browser.close()

    if batch is None:
        raise RuntimeError("采集未产生 batch_done 事件")
    logger.info(
        f"batch={batch.batch_id} collected={batch.collected_count} "
        f"new={batch.new_count} updated={batch.updated_count}"
    )
    logger.info(f"total_in_db={store.count()}")
    store.close()


def run_preview(args: argparse.Namespace) -> None:
    config = resolve_config(args)
    logger.info(config.model_dump_json())
    for city in config.cities:
        for page_num in range(config.page_start, config.page_end + 1):
            logger.info(build_url(config, city, page_num))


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
    parser = argparse.ArgumentParser(description="51job 职位采集与市场分析")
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

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
