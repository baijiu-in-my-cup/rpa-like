import asyncio
import json
import random
from collections.abc import AsyncIterator
from datetime import datetime
from urllib.parse import urlsplit, urlunsplit

from loguru import logger
from rebrowser_playwright.async_api import Locator, Page

from job_hunt.platforms.job51.filters import build_url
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


async def _text(locator: Locator) -> str:
    return (await locator.inner_text()).strip() if await locator.count() else ""


async def _attr(locator: Locator, name: str) -> str:
    return await locator.get_attribute(name) or ""


def clean_url(url: str) -> str:
    if not url:
        return ""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


async def extract_jobs(
    page: Page, source_url: str, platform: str = "51job"
) -> tuple[list[JobPosting], bool]:
    collected_at = datetime.now().astimezone()
    cards = await page.locator(CARD_SELECTOR).all()
    jobs = []

    for card in cards:
        raw = await card.get_attribute("sensorsdata") or "{}"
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
        fields = parse_order_fields(await _text(card.locator("p.order")))

        jobs.append(
            JobPosting(
                platform=platform,
                job_id=job_id,
                title=sd.get("jobTitle") or await _text(title_el),
                salary=sd.get("jobSalary", ""),
                area=sd.get("jobArea", ""),
                experience=sd.get("jobYear") or fields.get("工作经验", ""),
                degree=sd.get("jobDegree") or fields.get("学历要求", ""),
                company_id=sd.get("companyId", ""),
                company_name=await _text(company_el),
                company_nature=fields.get("公司性质", ""),
                company_size=fields.get("公司规模", ""),
                publish_time=sd.get("jobTime", ""),
                job_rank=sd.get("jobRank", "0"),
                job_url=clean_url(await _attr(title_el, "href")),
                company_url=clean_url(await _attr(company_el, "href")),
                description=await _attr(card.locator("p.text"), "title"),
                first_seen_at=collected_at,
                last_seen_at=collected_at,
                collected_from=source_url,
            )
        )

    has_more = await page.locator("a:text-is('下一页')").count() > 0
    return jobs, has_more


async def is_empty_result(page: Page) -> bool:
    return await page.locator("text=没有找到符合").count() > 0


async def is_captcha(page: Page) -> bool:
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
        if await page.locator(selector).count() > 0:
            return True
    return False


# AI: 翻页后给页面渲染的缓冲时间；空结果是站点瞬时故障，不等于列表到底：
# AI: 刷新最多 3 次，仍空则跳过该页继续；连续多页空才兜底停止。真正的终止信号是「无下一页」。
SETTLE_SECONDS = 2.0
MAX_EMPTY_RELOADS = 3
MAX_CONSECUTIVE_EMPTY = 5


async def random_pause(config: FilterConfig) -> float:
    delay = random.uniform(config.min_delay_seconds, config.max_delay_seconds)
    await asyncio.sleep(delay)
    return delay


async def load_page(
    page: Page, url: str, config: FilterConfig, reload: bool = False
) -> bool:
    # AI: 刷新也是一次真实请求，同样要放慢，避免连续刷新触发风控
    await random_pause(config)
    if reload:
        await page.reload(wait_until="domcontentloaded")
    else:
        await page.goto(url, wait_until="domcontentloaded")

    # AI: 翻页后等一会再判断，避免异步渲染未完成就误判为空
    await asyncio.sleep(SETTLE_SECONDS)

    if await is_captcha(page):
        raise RuntimeError(f"检测到验证码/安全验证页面，立即停止：{url}")
    if await is_empty_result(page):
        return False

    try:
        await page.locator(CARD_SELECTOR).first.wait_for(
            state="attached", timeout=15000
        )
    except Exception:
        if await is_captcha(page):
            raise RuntimeError(f"检测到验证码/安全验证页面，立即停止：{url}")
        if await is_empty_result(page):
            return False
        raise
    return True


async def iter_collect(
    page: Page, config: FilterConfig, store: JobStore
) -> AsyncIterator[CollectEvent]:
    started_at = datetime.now().astimezone()
    batch = CollectBatch(
        batch_id=started_at.strftime(f"%Y%m%d-%H%M-{config.platform}"),
        platform=config.platform,
        started_at=started_at,
        filter_config=config,
    )

    # AI: 51job 站点单次请求只能带一个 csXX，但用户可配置多个公司规模。
    # AI: 因此对每个规模值各跑一轮完整页码，累加到同一个 batch；空列表时跑一轮不限规模。
    sizes: list[str] = config.company_size or [""]
    for size in sizes:
        run_config = (
            config if not size else config.model_copy(update={"company_size": [size]})
        )
        logger.info(f"[company_size] 开始采集：{size or '不限'}")
        for city in run_config.cities:
            consecutive_empty = 0
            for page_num in range(run_config.page_start, run_config.page_end + 1):
                url = build_url(run_config, city, page_num)

                # AI: 空结果是站点瞬时故障（已多次验证刷新后会恢复），不能据此判定列表到底。
                # AI: 每次空都刷新重试，最多 MAX_EMPTY_RELOADS 次；仍空则跳过该页继续往后。
                loaded = await load_page(page, url, run_config)
                for attempt in range(1, MAX_EMPTY_RELOADS + 1):
                    if loaded:
                        break
                    logger.info(
                        f"[reload {attempt}/{MAX_EMPTY_RELOADS}] 空结果，刷新当前页：{url}"
                    )
                    loaded = await load_page(page, url, run_config, reload=True)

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
                jobs, has_more = await extract_jobs(page, url, run_config.platform)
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
                        message=f"platform={run_config.platform} page={page_num} "
                        f"job_id={job.job_id} result={result}",
                        platform=run_config.platform,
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


async def collect(page: Page, config: FilterConfig, store: JobStore) -> CollectBatch:
    batch: CollectBatch | None = None
    async for event in iter_collect(page, config, store):
        if event.batch is not None:
            batch = event.batch
    if batch is None:
        raise RuntimeError("采集未产生 batch_done 事件")
    return batch
