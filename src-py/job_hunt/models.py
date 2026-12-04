from datetime import datetime

from pydantic import BaseModel, Field, model_validator


class FilterConfig(BaseModel):
    cities: list[str] = Field(
        default_factory=lambda: ["广州"],
        description="要采集的城市列表，中文名，如 广州/深圳/北京；脚本翻译为拼音 slug",
    )
    publish_time: str = Field(
        default="近一周",
        description="发布时间范围，可选：24小时内/近三天/近一周/近一月",
    )
    education: str = Field(
        default="本科",
        description="学历要求，可选：初中及以下/高中/中技/中专/大专/本科/硕士/博士/无学历要求",
    )
    industry: str = Field(
        default="",
        description="公司所属行业筛选，中文行业名，如 计算机软件/互联网/电子商务/金融投资证券；空字符串表示不限。完整取值见 references/url-params.md",
    )
    experience: list[str] = Field(
        default_factory=list,
        description="工作经验列表，可选：在校生/应届生/1-3年/3-5年/5-10年/10年以上/无需经验；空列表表示不限",
    )
    page_start: int = Field(
        default=1,
        ge=1,
        le=100,
        description="起始页码（含），用于手动指定采集范围，如从第 3 页开始",
    )
    page_end: int = Field(
        default=4,
        ge=1,
        le=100,
        description="结束页码（含），页面实际页数不足时自动停止",
    )
    min_delay_seconds: float = Field(
        default=2.0,
        ge=0.0,
        le=60.0,
        description="每次页面操作前的最小随机等待秒数，用于降低触发风控的概率",
    )
    max_delay_seconds: float = Field(
        default=5.0,
        ge=0.0,
        le=60.0,
        description="每次页面操作前的最大随机等待秒数，必须大于等于 min_delay_seconds",
    )

    @model_validator(mode="after")
    def validate_config_ranges(self) -> "FilterConfig":
        if self.max_delay_seconds < self.min_delay_seconds:
            raise ValueError("max_delay_seconds 不能小于 min_delay_seconds")
        if self.page_end < self.page_start:
            raise ValueError("page_end 不能小于 page_start")
        return self


class JobPosting(BaseModel):
    job_id: str = Field(
        description="51job 职位唯一标识，来自 sensorsdata.jobId，作为 upsert 主键"
    )
    title: str = Field(description="职位名称，来自 sensorsdata.jobTitle")
    salary: str = Field(
        description="薪资原始字符串，如 2.5-3.5万 或 7千-1.2万，不做数值化"
    )
    area: str = Field(
        description="工作地点行政区，如 广州·南沙区，来自 sensorsdata.jobArea，非详情页完整地址"
    )
    experience: str = Field(description="经验要求原始字符串，如 5-10年 或 5年及以上")
    degree: str = Field(description="学历要求原始字符串，如 本科")
    company_id: str = Field(description="公司唯一标识，来自 sensorsdata.companyId")
    company_name: str = Field(description="公司名称，来自 p.info a.name 可见文本")
    company_nature: str = Field(
        description="公司性质，如 民营/外资（欧美）/国企，来自 p.order 拆分"
    )
    company_size: str = Field(description="公司规模，如 1000-5000人，来自 p.order 拆分")
    publish_time: str = Field(
        description="发布时间精确到秒，如 2026-12-04 17:20:00，来自 sensorsdata.jobTime，HR 刷新可能变更"
    )
    job_rank: str = Field(
        description="职位在搜索结果中的排名序号，来自 sensorsdata.jobRank"
    )
    job_url: str = Field(description="职位详情页完整 URL")
    company_url: str = Field(description="公司主页完整 URL")
    description: str = Field(
        description="职位描述全文，来自 p.text[title]，约500-600字，市场分析核心数据源"
    )
    first_seen_at: datetime = Field(
        description="首次采集到该职位的时间，upsert 时不更新"
    )
    last_seen_at: datetime = Field(
        description="最近一次采集到该职位的时间，每次 upsert 更新"
    )
    collected_from: str = Field(description="采集来源 URL（含页码），便于溯源")


class CollectBatch(BaseModel):
    batch_id: str = Field(description="采集批次标识，格式如 20261205-0100-gz")
    started_at: datetime = Field(description="批次开始时间")
    filter_config: FilterConfig = Field(description="本批次使用的筛选配置")
    collected_count: int = Field(default=0, description="本批次采集到的职位总条数")
    new_count: int = Field(default=0, description="本批次新增职位数（首次出现）")
    updated_count: int = Field(default=0, description="本批次更新的已有职位数")
