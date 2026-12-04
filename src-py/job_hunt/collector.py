import json
import random
import time
from datetime import datetime
from urllib.parse import urlsplit, urlunsplit

from rebrowser_playwright.sync_api import Locator, Page

from job_hunt.filters import build_url
from job_hunt.models import CollectBatch, FilterConfig, JobPosting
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


def extract_jobs(page: Page, source_url: str) -> tuple[list[JobPosting], bool]:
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
        try:
            if page.locator(selector).count() > 0:
                return True
        except Exception:
            continue
    return False


MAX_EMPTY_RETRIES = 3


def load_page(page: Page, url: str, config: FilterConfig) -> bool:
    """打开页面并等待职位卡片。

    返回 True 表示正常拿到卡片；False 表示空结果页（可能风控软拦截或站点 bug）。
    验证码页直接抛异常，交由上层停止整个采集。
    """
    random_pause(config)
    page.goto(url, wait_until="domcontentloaded")

    if is_captcha(page):
        raise RuntimeError(f"检测到验证码/安全验证页面，立即停止：{url}")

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


def collect(page: Page, config: FilterConfig, store: JobStore, context=None) -> CollectBatch:
    started_at = datetime.now().astimezone()
    batch = CollectBatch(
        batch_id=started_at.strftime("%Y%m%d-%H%M-collect"),
        started_at=started_at,
        filter_config=config,
    )

    for city in config.cities:
        for page_num in range(config.page_start, config.page_end + 1):
            url = build_url(config, city, page_num)

            # 空结果（软风控或站点 bug）最多换 3 次新页面重试；验证码直接抛错停止
            loaded = False
            for attempt in range(1, MAX_EMPTY_RETRIES + 1):
                if attempt > 1:
                    if context is None:
                        raise RuntimeError(f"需要浏览器 context 才能换页重试：{url}")
                    page = context.new_page()
                    print(f"  [retry {attempt}/{MAX_EMPTY_RETRIES}] 新页面重试：{url}")
                if load_page(page, url, config):
                    loaded = True
                    break

            if not loaded:
                # 3 次新页面都空：判定为列表已到底（或确实无匹配），正常结束而非报错。
                print(f"  [end] 连续 {MAX_EMPTY_RETRIES} 次空结果，判定列表结束：{url}", flush=True)
                store.save_batch(batch)
                return batch

            jobs, has_more = extract_jobs(page, url)
            print(f"  page={page_num} url={url} jobs={len(jobs)}", flush=True)
            if not jobs:
                break

            for job in jobs:
                result = store.upsert(job)
                batch.collected_count += 1
                if result == "new":
                    batch.new_count += 1
                else:
                    batch.updated_count += 1

            if not has_more:
                break

    store.save_batch(batch)
    return batch
