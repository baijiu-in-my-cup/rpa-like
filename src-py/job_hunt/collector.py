import json
import random
import time
from collections.abc import Iterator
from datetime import datetime
from urllib.parse import urlsplit, urlunsplit

from loguru import logger
from rebrowser_playwright.sync_api import Locator, Page

from job_hunt.filters import build_url
from job_hunt.schemas import CollectBatch, CollectEvent, FilterConfig, JobPosting
from job_hunt.storage import JobStore

CARD_SELECTOR = "div.e[sensorsdata]"


def parse_order_fields(order_text: str) -> dict[str, str]:
    result = {}
    for part in order_text.split("|"):
        kv = part.split("：")
        if len(kv) == 2:
            result[kv[0].strip()] = kv[1].strip()
    return result


def _text(locator: Locator) -> str:
    """安全读取可见文本：元素不存在时返回空串，不等待超时。"""
    return locator.inner_text().strip() if locator.count() else ""


def _attr(locator: Locator, name: str) -> str:
    """安全读取属性：元素不存在时返回空串。"""
    return locator.get_attribute(name) or ""


def clean_url(url: str) -> str:
    """去掉 51job 的会话追踪参数（s/t/req），保留稳定 URL。"""
    if not url:
        return ""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def extract_jobs(
    page: Page, source_url: str, platform: str = "51job"
) -> tuple[list[JobPosting], bool]:
    """用 Playwright locator 逐张卡片提取，不注入 JS。"""
    collected_at = datetime.now().astimezone()
    cards = page.locator(CARD_SELECTOR).all()
    jobs = []

    for card in cards:
        raw = card.get_attribute("sensorsdata") or "{}"
        try:
            sd = json.loads(raw)
        except json.JSONDecodeError:
            continue

        job_id = sd.get("jobId", "")
        if not job_id:
            continue

        info = card.locator("p.info")
        title_el = info.locator("span.title a")
        company_el = info.locator("a.name")
        fields = parse_order_fields(_text(card.locator("p.order")))

        jobs.append(
            JobPosting(
                platform=platform,
                job_id=job_id,
                title=sd.get("jobTitle") or _text(title_el),
                salary=sd.get("jobSalary", ""),
                area=sd.get("jobArea", ""),
                experience=sd.get("jobYear") or fields.get("工作经验", ""),
                degree=sd.get("jobDegree") or fields.get("学历要求", ""),
                company_id=sd.get("companyId", ""),
                company_name=_text(company_el),
                company_nature=fields.get("公司性质", ""),
                company_size=fields.get("公司规模", ""),
                publish_time=sd.get("jobTime", ""),
                job_rank=sd.get("jobRank", "0"),
                job_url=clean_url(_attr(title_el, "href")),
                company_url=clean_url(_attr(company_el, "href")),
                description=_attr(card.locator("p.text"), "title"),
                first_seen_at=collected_at,
                last_seen_at=collected_at,
                collected_from=source_url,
            )
        )

    has_more = page.locator("a:text-is('下一页')").count() > 0
    return jobs, has_more


def is_empty_result(page: Page) -> bool:
    """识别 51job 的软性风控/空结果页：正常返回但职位列表为空。

    站点文案两种写法都出现过：「没有找到符合您条件的职位」与「没有找到符合你条件的职位」，
    用共同前缀匹配，避免一字之差漏检。
    """
    return page.locator("text=没有找到符合").count() > 0


def is_captcha(page: Page) -> bool:
    """识别验证码/滑块页面：命中即需立即停止，不做重试。"""
    selectors = [
        "#captcha",
        ".captcha",
        "[class*=captcha i]",
        "[id*=captcha i]",
        "text=请输入验证码",
        "text=滑块验证",
        "text=安全验证",
        "text=请完成验证",
        "iframe[src*=captcha i]",
    ]
    for selector in selectors:
        if page.locator(selector).count() > 0:
            return True
    return False


# AI: 翻页后给页面渲染的缓冲时间；空结果是站点瞬时故障，不等于列表到底：
# AI: 刷新最多 3 次，仍空则跳过该页继续；连续多页空才兜底停止。真正的终止信号是「无下一页」。
SETTLE_SECONDS = 2.0
MAX_EMPTY_RELOADS = 3
MAX_CONSECUTIVE_EMPTY = 5


def load_page(page: Page, url: str, config: FilterConfig, reload: bool = False) -> bool:
    """打开（或刷新）页面并等待职位卡片。

    返回 True 表示正常拿到卡片；False 表示空结果页（可能风控软拦截或站点 bug）。
    验证码页直接抛异常，交由上层停止整个采集。
    """
    # AI: 刷新也是一次真实请求，同样要放慢，避免连续刷新触发风控
    random_pause(config)
    if reload:
        page.reload(wait_until="domcontentloaded")
    else:
        page.goto(url, wait_until="domcontentloaded")

    # AI: 翻页后等一会再判断，避免异步渲染未完成就误判为空
    time.sleep(SETTLE_SECONDS)

    if is_captcha(page):
        raise RuntimeError(f"检测到验证码/安全验证页面，立即停止：{url}")
    if is_empty_result(page):
        return False

    try:
        page.locator(CARD_SELECTOR).first.wait_for(state="attached", timeout=15000)
    except Exception:
        if is_captcha(page):
            raise RuntimeError(f"检测到验证码/安全验证页面，立即停止：{url}")
        if is_empty_result(page):
            return False
        raise
    return True


def random_pause(config: FilterConfig) -> float:
    """页面操作前的随机等待，返回实际等待秒数。"""
    delay = random.uniform(config.min_delay_seconds, config.max_delay_seconds)
    time.sleep(delay)
    return delay


def iter_collect(
    page: Page, config: FilterConfig, store: JobStore
) -> Iterator[CollectEvent]:
    started_at = datetime.now().astimezone()
    batch = CollectBatch(
        batch_id=started_at.strftime(f"%Y%m%d-%H%M-{config.platform}"),
        platform=config.platform,
        started_at=started_at,
        filter_config=config,
    )

    for city in config.cities:
        consecutive_empty = 0
        for page_num in range(config.page_start, config.page_end + 1):
            url = build_url(config, city, page_num)

            # AI: 空结果是站点瞬时故障（已多次验证刷新后会恢复），不能据此判定列表到底。
            # AI: 每次空都刷新重试，最多 MAX_EMPTY_RELOADS 次；仍空则跳过该页继续往后。
            loaded = load_page(page, url, config)
            for attempt in range(1, MAX_EMPTY_RELOADS + 1):
                if loaded:
                    break
                logger.info(
                    f"[reload {attempt}/{MAX_EMPTY_RELOADS}] 空结果，刷新当前页：{url}"
                )
                loaded = load_page(page, url, config, reload=True)

            if not loaded:
                consecutive_empty += 1
                logger.info(
                    f"[skip] 刷新 {MAX_EMPTY_RELOADS} 次仍空，跳过该页"
                    f"（连续 {consecutive_empty}/{MAX_CONSECUTIVE_EMPTY}）：{url}"
                )
                if consecutive_empty >= MAX_CONSECUTIVE_EMPTY:
                    logger.info("[end] 连续多页无数据，判定列表结束")
                    break
                continue

            consecutive_empty = 0
            jobs, has_more = extract_jobs(page, url, config.platform)
            logger.info(f"page={page_num} url={url} jobs={len(jobs)}")
            if not jobs:
                break

            for job in jobs:
                result = store.upsert(job)
                batch.collected_count += 1
                if result == "new":
                    batch.new_count += 1
                else:
                    batch.updated_count += 1
                yield CollectEvent(
                    event_type="candidate",
                    message=f"platform={config.platform} page={page_num} "
                    f"job_id={job.job_id} result={result}",
                    platform=config.platform,
                    job=job,
                )

            # AI: 真正的终止信号：分页控件没有「下一页」了
            if not has_more:
                logger.info("[end] 分页控件无「下一页」，判定列表结束")
                break

    store.save_batch(batch)
    yield CollectEvent(
        event_type="batch_done",
        message=f"platform={config.platform} batch={batch.batch_id} "
        f"collected={batch.collected_count} new={batch.new_count} "
        f"updated={batch.updated_count}",
        platform=config.platform,
        batch=batch,
    )


def collect(page: Page, config: FilterConfig, store: JobStore) -> CollectBatch:
    batch: CollectBatch | None = None
    for event in iter_collect(page, config, store):
        if event.batch is not None:
            batch = event.batch
    if batch is None:
        raise RuntimeError("采集未产生 batch_done 事件")
    return batch
