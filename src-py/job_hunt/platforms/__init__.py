from collections.abc import AsyncIterator

from rebrowser_playwright.async_api import Page

from job_hunt.platforms.boss.filters import validate_config as validate_boss_config
from job_hunt.platforms.boss.source import iter_collect_boss
from job_hunt.platforms.job51.source import iter_collect
from job_hunt.schemas import CollectEvent, FilterConfig
from job_hunt.storage import JobStore


async def iter_platform_collect(
    page: Page, config: FilterConfig, store: JobStore
) -> AsyncIterator[CollectEvent]:
    if config.platform == "51job":
        async for event in iter_collect(page, config, store):
            yield event
        return
    if config.platform == "boss":
        validate_boss_config(config)
        async for event in iter_collect_boss(page, config, store):
            yield event
        return
    raise ValueError(f"不支持的采集平台：{config.platform}")
