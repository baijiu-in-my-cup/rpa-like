from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

CollectEventType = Literal["candidate", "batch_done"]


class FilterConfig(BaseModel):
    platform: str = Field(
        default="51job",
        description="采集平台标识，当前仅支持 51job；后续接入 BOSS 时用于区分数据源",
    )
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
        description="公司所属行业筛选，中文行业名，如 计算机软件/互联网/电子商务/金融投资证券；空字符串表示不限。完整取值见 skills/job-hunt-workflow/references/job51.md 与 boss.md",
    )
    company_size: list[str] = Field(
        default_factory=list,
        description="公司规模筛选，空列表表示不限。51job 站点单次只能单选，配置多个值时采集器逐个循环各跑一遍；BOSS 站点原生多选，一次传全部。合法值按平台不同：51job 为 少于50人/50-150人/150-500人/500-1000人/1000-5000人/5000-10000人/10000人以上；BOSS 为 0-20人/20-99人/100-499人/500-999人/1000-9999人/10000人以上",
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
    def validate_config_ranges(self) -> FilterConfig:
        if self.max_delay_seconds < self.min_delay_seconds:
            raise ValueError("max_delay_seconds 不能小于 min_delay_seconds")
        if self.page_end < self.page_start:
            raise ValueError("page_end 不能小于 page_start")
        return self


class JobPosting(BaseModel):
    platform: str = Field(
        default="51job",
        description="职位来源平台，51job 或 boss；与 job_id 共同构成唯一键",
    )
    job_id: str = Field(
        description="平台内职位唯一标识；51job 来自 sensorsdata.jobId，BOSS 来自 encryptJobId"
    )
    title: str = Field(description="职位名称")
    salary: str = Field(
        default="",
        description="薪资原始字符串，51job 如 2.5-3.5万，BOSS 如 15-30K·16薪，不做数值化",
    )
    area: str = Field(
        default="",
        description="工作地点，51job 为城市·行政区，BOSS 为城市·行政区·商圈",
    )
    detail_address: str = Field(
        default="",
        description="工作地址全文，BOSS 侧栏详情 .job-address 提供；51job 无此字段",
    )
    experience: str = Field(default="", description="经验要求原始字符串，如 1-3年")
    degree: str = Field(default="", description="学历要求原始字符串，如 本科")
    company_id: str = Field(default="", description="公司唯一标识")
    company_name: str = Field(default="", description="公司名称")
    company_nature: str = Field(
        default="", description="公司性质，如 民营/外资（欧美）/国企"
    )
    company_size: str = Field(default="", description="公司规模，如 1000-5000人")
    publish_time: str = Field(
        default="",
        description="职位发布时间，51job 来自 sensorsdata.jobTime；BOSS 无此字段，留空",
    )
    job_rank: str = Field(default="", description="职位在搜索结果中的排名序号")
    job_url: str = Field(default="", description="职位详情页完整 URL")
    company_url: str = Field(default="", description="公司主页完整 URL")
    description: str = Field(
        default="",
        description="职位描述全文；BOSS 从列表侧栏 .job-detail-body p.desc 提取",
    )
    first_seen_at: datetime = Field(
        description="首次采集到该职位的时间，upsert 时不更新"
    )
    last_seen_at: datetime = Field(
        description="最近一次采集到该职位的时间，每次 upsert 更新"
    )
    collected_from: str = Field(default="", description="采集来源 URL（含页码）")
    job_update_time: str = Field(
        default="",
        description="页面/岗位更新时间，BOSS 来自 JSON-LD upDate 或 meta updated_time",
    )
    job_update_time_source: str = Field(
        default="", description="更新时间来源标识，如 jsonld.upDate / meta.updated_time"
    )
    hr_active_status: str = Field(
        default="", description="HR 活跃状态，如 刚刚活跃；仅 BOSS 提供"
    )
    hr_name: str = Field(default="", description="HR 姓名；仅 BOSS 提供")
    job_tags: list[str] = Field(
        default_factory=list,
        description="职位标签原始列表，BOSS 包含经验/学历/技能混排标签",
    )
    raw_context: dict[str, object] = Field(
        default_factory=dict,
        description="平台原始上下文，如 BOSS securityId/lid，仅用于当前会话动作",
    )
    action_state: str = Field(
        default="none",
        description="对岗位执行动作的状态：none/planned/attempted/succeeded/failed/blocked",
    )


class CollectBatch(BaseModel):
    batch_id: str = Field(description="采集批次标识，格式如 20261205-0100-51job")
    platform: str = Field(default="51job", description="本批次采集的平台标识")
    started_at: datetime = Field(description="批次开始时间")
    filter_config: FilterConfig = Field(description="本批次使用的筛选配置")
    collected_count: int = Field(default=0, description="本批次采集到的职位总条数")
    new_count: int = Field(default=0, description="本批次新增职位数（首次出现）")
    updated_count: int = Field(default=0, description="本批次更新的已有职位数")


class CollectEvent(BaseModel):
    event_type: CollectEventType = Field(
        description="事件类型：candidate 为候选岗位，batch_done 为批次结束"
    )
    message: str = Field(default="", description="事件的可读描述")
    platform: str = Field(default="51job", description="事件所属平台")
    job: JobPosting | None = Field(
        default=None, description="候选岗位，candidate 事件必填"
    )
    batch: CollectBatch | None = Field(
        default=None, description="采集批次，batch_done 事件必填"
    )


class JobInteraction(BaseModel):
    platform: str = Field(description="动作所属平台，51job 或 boss")
    job_id: str = Field(description="动作目标岗位的平台内唯一标识")
    action_type: Literal["chat", "apply"] = Field(
        description="动作类型：chat 为发起聊天，apply 为投递简历"
    )
    status: Literal[
        "planned", "attempted", "succeeded", "failed", "blocked", "skipped"
    ] = Field(description="动作状态")
    attempted_at: datetime | None = Field(
        default=None, description="开始执行动作的时间"
    )
    finished_at: datetime | None = Field(default=None, description="动作结束时间")
    decision_reason: str = Field(default="", description="AI 决策理由摘要")
    message: str = Field(default="", description="发送给 HR 或投递时附带的文本")
    external_ref: str = Field(default="", description="平台侧动作回执标识")
    error: str = Field(default="", description="动作失败原因")
