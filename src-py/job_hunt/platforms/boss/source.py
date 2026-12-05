import asyncio
import random
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import datetime
from typing import TypedDict
from urllib.parse import urlparse

from loguru import logger
from rebrowser_playwright.async_api import Error, Page, Response

from job_hunt.platforms.boss.budget import RequestBudget
from job_hunt.platforms.boss.filters import (
    LEGACY_LIST_ENDPOINT,
    LIST_ENDPOINT,
    PAGE_SIZE,
    build_search_url,
    classify_probe,
)
from job_hunt.schemas import CollectBatch, CollectEvent, FilterConfig, JobPosting
from job_hunt.storage import JobStore

MIN_NAVIGATION_PAUSE = 25.0
MAX_NAVIGATION_PAUSE = 45.0
MIN_SCROLL_PAUSE = 12.0
MAX_SCROLL_PAUSE = 22.0
MAX_EMPTY_PAGES = 3
CAPTURE_TIMEOUT_MS = 60000
MAX_CONSECUTIVE_DUPLICATES = 3
MIN_SCROLL_STEPS = 3
MAX_SCROLL_STEPS = 6
MIN_CARD_PAUSE = 2.0
MAX_CARD_PAUSE = 5.0
DETAIL_WAIT_MS = 1500


class CardDetail(TypedDict):
    description: str
    job_tags: list[str]
    detail_address: str
    hr_active_status: str


VISIBILITY_SCRIPT = (
    "Object.defineProperty(document, 'hidden', {get: () => false});"
    "Object.defineProperty(document, 'visibilityState', {get: () => 'visible'});"
    "Object.defineProperty(document, 'webkitHidden', {get: () => false});"
    "Object.defineProperty(document, 'webkitVisibilityState', {get: () => 'visible'});"
)


async def random_pause(low: float, high: float) -> float:
    delay = random.uniform(low, high)
    await asyncio.sleep(delay)
    return delay


def is_list_response(response: Response) -> bool:
    path = urlparse(response.url).path
    return LIST_ENDPOINT in path or LEGACY_LIST_ENDPOINT in path


def parse_job(
    item: dict[str, object], source_url: str, collected_at: datetime
) -> JobPosting:
    job_id = str(item.get("encryptJobId") or "")
    if not job_id:
        raise ValueError("BOSS 岗位缺少 encryptJobId")

    area_parts = [
        str(item.get(key) or "").strip()
        for key in ("cityName", "areaDistrict", "businessDistrict")
    ]
    area = "·".join(part for part in area_parts if part)

    brand_id = str(item.get("encryptBrandId") or "")
    company_url = f"https://www.zhipin.com/gongsi/{brand_id}.html" if brand_id else ""
    job_url = f"https://www.zhipin.com/job_detail/{job_id}.html"

    raw_context = {
        "securityId": str(item.get("securityId") or ""),
        "lid": str(item.get("lid") or ""),
        "itemId": str(item.get("itemId") or ""),
        "bossOnline": bool(item.get("bossOnline")),
    }
    labels = item.get("jobLabels")
    if not isinstance(labels, list):
        labels = []

    return JobPosting(
        platform="boss",
        job_id=job_id,
        title=str(item.get("jobName") or ""),
        salary=str(item.get("salaryDesc") or ""),
        area=area,
        experience=str(item.get("jobExperience") or ""),
        degree=str(item.get("jobDegree") or ""),
        company_id=brand_id,
        company_name=str(item.get("brandName") or ""),
        company_nature=str(item.get("brandStageName") or ""),
        company_size=str(item.get("brandScaleName") or ""),
        publish_time="",
        job_rank=str(item.get("itemId") or ""),
        job_url=job_url,
        company_url=company_url,
        description="",
        first_seen_at=collected_at,
        last_seen_at=collected_at,
        collected_from=source_url,
        hr_name=str(item.get("bossName") or ""),
        job_tags=[str(tag) for tag in labels],
        raw_context=raw_context,
    )


def parse_list_payload(payload: object) -> tuple[list[dict[str, object]], bool]:
    if not isinstance(payload, dict):
        raise TypeError("BOSS 列表响应结构异常")
    zp_data = payload.get("zpData")
    if not isinstance(zp_data, dict):
        raise TypeError("BOSS 列表响应缺少 zpData")
    raw_jobs = zp_data.get("jobList")
    if not isinstance(raw_jobs, list):
        raise TypeError("BOSS 列表响应缺少 jobList")
    return raw_jobs, bool(zp_data.get("hasMore"))


# AI: 后台标签页真实状态是 hidden，BOSS 无限滚动据此静默停止加载。
# AI: 覆盖可见性属性 + CDP 焦点仿真，让采集页无需抢占前台也能翻页，两个平台可真正并发。
async def install_visibility(page: Page) -> None:
    await page.add_init_script(VISIBILITY_SCRIPT)
    session = await page.context.new_cdp_session(page)
    await session.send("Emulation.setFocusEmulationEnabled", {"enabled": True})


async def human_scroll(page: Page) -> None:
    steps = random.randint(MIN_SCROLL_STEPS, MAX_SCROLL_STEPS)
    for _ in range(steps):
        delta = (
            -random.randint(50, 150)
            if random.random() < 0.15
            else random.randint(150, 500)
        )
        await page.evaluate(f"window.scrollBy(0, {delta})")
        pause = (
            random.uniform(2.0, 4.0)
            if random.random() < 0.3
            else random.uniform(0.5, 1.5)
        )
        await asyncio.sleep(pause)
    await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")


async def mouse_jitter(page: Page) -> None:
    if random.random() < 0.4:
        await page.mouse.move(random.randint(100, 800), random.randint(100, 600))


READ_CARD_DETAIL_JS = """
() => {
    const box = document.querySelector('.job-detail-box');
    if (!box) return null;
    const body = box.querySelector('.job-detail-body');
    if (!body) return null;
    const desc = body.querySelector('p.desc');
    const tags = [...body.querySelectorAll('ul.job-label-list li')]
        .map(e => e.innerText.trim()).filter(Boolean);
    const addr = body.querySelector('.job-address');
    const boss = body.querySelector('.job-boss-info');
    const bossLines = boss ? boss.innerText.split('\\n').map(s => s.trim()).filter(Boolean) : [];
    const link = body.querySelector('a[href*="job_detail"]');
    const href = link ? link.getAttribute('href') || '' : '';
    const match = href.match(/job_detail\\/([a-zA-Z0-9_-]+)\\.html/);
    return {
        detail_job_id: match ? match[1] : '',
        description: desc ? desc.innerText.trim() : '',
        job_tags: tags,
        detail_address: addr ? addr.innerText.replace('工作地址', '').replace('点击查看地图', '').trim() : '',
        hr_active_status: bossLines.length >= 2 ? bossLines[1] : '',
    };
}
"""


async def read_card_detail(page: Page, expected_job_id: str) -> CardDetail | None:
    await page.wait_for_timeout(DETAIL_WAIT_MS)
    raw = await page.evaluate(READ_CARD_DETAIL_JS)
    if not isinstance(raw, dict):
        return None
    detail_job_id = str(raw.get("detail_job_id") or "")
    if detail_job_id and detail_job_id != expected_job_id:
        return None
    tags = raw.get("job_tags")
    if not isinstance(tags, list):
        tags = []
    return CardDetail(
        description=str(raw.get("description") or ""),
        job_tags=[str(tag) for tag in tags],
        detail_address=str(raw.get("detail_address") or ""),
        hr_active_status=str(raw.get("hr_active_status") or ""),
    )


async def fill_details_from_cards(page: Page, jobs: list[JobPosting]) -> int:
    # AI: 滚动翻页后 DOM 会累积前面所有页的卡片，不能用 nth(index) 定位。
    # AI: 按 job_id 锚点定位卡片，保证每页的新岗位点对卡片、JD 不错配。
    filled = 0
    for job in jobs:
        card = page.locator(f'.job-card-wrap:has(a.job-name[href*="{job.job_id}"])')
        try:
            await card.locator("a.job-name").click(timeout=DETAIL_WAIT_MS)
        except Error:
            continue
        detail = await read_card_detail(page, job.job_id)
        if detail is None:
            continue
        if detail["description"]:
            job.description = detail["description"]
            filled += 1
        if detail["job_tags"]:
            job.job_tags = detail["job_tags"]
        if detail["detail_address"]:
            job.detail_address = detail["detail_address"]
        if detail["hr_active_status"]:
            job.hr_active_status = detail["hr_active_status"]
        await random_pause(MIN_CARD_PAUSE, MAX_CARD_PAUSE)
    return filled


async def snapshot_response(response: Response, queue: asyncio.Queue[object]) -> None:
    try:
        payload = await response.json()
    except Error:
        # AI: 校验挑战跳转会丢弃响应 body，物理上读不到，跳过。
        return
    status = classify_probe(response.status, payload)
    if status == "restricted":
        await queue.put(RuntimeError("BOSS 返回风控限制，立即停止全部采集"))
        return
    if status == "unauthenticated":
        await queue.put(
            RuntimeError("BOSS 登录态已失效，请重新运行 export-states 导出登录态")
        )
        return
    await queue.put(payload)


async def capture_list_response(
    page: Page, trigger: Callable[[], Awaitable[None]], budget: RequestBudget
) -> tuple[list[dict[str, object]], bool]:
    queue: asyncio.Queue[object] = asyncio.Queue()
    tasks: list[asyncio.Task[None]] = []

    def on_response(response: Response) -> None:
        if is_list_response(response):
            budget.consume(f"boss {urlparse(response.url).path}")
            tasks.append(asyncio.create_task(snapshot_response(response, queue)))

    page.on("response", on_response)
    try:
        await trigger()
        try:
            payload = await asyncio.wait_for(
                queue.get(), timeout=CAPTURE_TIMEOUT_MS / 1000
            )
        except TimeoutError as exc:
            raise TimeoutError("BOSS 列表响应超时（未收到有效数据）") from exc
        if isinstance(payload, BaseException):
            raise payload
        return parse_list_payload(payload)
    finally:
        page.remove_listener("response", on_response)
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


async def capture_page_response(
    page: Page, url: str, budget: RequestBudget
) -> tuple[list[dict[str, object]], bool]:
    async def navigate() -> None:
        await page.goto(url, wait_until="domcontentloaded")

    return await capture_list_response(page, navigate, budget)


async def capture_scrolled_response(
    page: Page, budget: RequestBudget
) -> tuple[list[dict[str, object]], bool]:
    async def scroll() -> None:
        await human_scroll(page)
        await mouse_jitter(page)

    return await capture_list_response(page, scroll, budget)


async def iter_collect_boss(
    page: Page, config: FilterConfig, store: JobStore
) -> AsyncIterator[CollectEvent]:
    started_at = datetime.now().astimezone()
    batch = CollectBatch(
        batch_id=started_at.strftime(f"%Y%m%d-%H%M-{config.platform}"),
        platform=config.platform,
        started_at=started_at,
        filter_config=config,
    )
    budget = RequestBudget()
    await install_visibility(page)

    # AI: 新 context 冷启动直连深层页会触发 BOSS 安全校验，URL 带 _security_check。
    # AI: 先访问主页建立校验会话，后续导航搜索页/详情页 URL 干净，不影响列表捕获。
    await page.goto("https://www.zhipin.com/", wait_until="domcontentloaded")
    await page.wait_for_timeout(3000)
    logger.info(f"[boss] 主页预热完成：{urlparse(page.url).netloc}")

    for city in config.cities:
        url = build_search_url(config, city)
        await random_pause(MIN_NAVIGATION_PAUSE, MAX_NAVIGATION_PAUSE)
        raw_jobs, has_more = await capture_page_response(page, url, budget)
        empty_pages = 0
        consecutive_duplicates = 0
        page_num = 1

        while page_num <= config.page_end:
            collected_at = datetime.now().astimezone()
            if not raw_jobs:
                empty_pages += 1
                if empty_pages >= MAX_EMPTY_PAGES:
                    break
            else:
                empty_pages = 0
                known = 0
                jobs = [parse_job(item, url, collected_at) for item in raw_jobs]
                filled = await fill_details_from_cards(page, jobs)
                logger.info(
                    f"[boss] page={page_num} 侧栏 JD 填充 {filled}/{len(jobs)} 条"
                )
                for job in jobs:
                    result = store.upsert(job)
                    if result == "updated":
                        known += 1
                    batch.collected_count += 1
                    if result == "new":
                        batch.new_count += 1
                    else:
                        batch.updated_count += 1
                    yield CollectEvent(
                        event_type="candidate",
                        message=f"platform=boss page={page_num} "
                        f"job_id={job.job_id} result={result}",
                        platform="boss",
                        job=job,
                    )

                if known == len(raw_jobs):
                    consecutive_duplicates += 1
                else:
                    consecutive_duplicates = 0

            if not has_more or len(raw_jobs) < PAGE_SIZE:
                break
            if consecutive_duplicates >= MAX_CONSECUTIVE_DUPLICATES:
                break
            if page_num >= config.page_end:
                break

            await random_pause(MIN_SCROLL_PAUSE, MAX_SCROLL_PAUSE)
            raw_jobs, has_more = await capture_scrolled_response(page, budget)
            page_num += 1
            await random_pause(MIN_NAVIGATION_PAUSE, MAX_NAVIGATION_PAUSE)

    store.save_batch(batch)
    yield CollectEvent(
        event_type="batch_done",
        message=f"platform=boss batch={batch.batch_id} "
        f"collected={batch.collected_count} new={batch.new_count} "
        f"updated={batch.updated_count}",
        platform="boss",
        batch=batch,
    )
