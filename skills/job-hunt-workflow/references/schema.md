# 采集数据结构

## 数据源

51job 职位卡片 DOM 为 `div.e[sensorsdata]`（该属性是职位卡片独有标识，筛选面板的隐藏 `div.e` 无此属性）。BOSS 列表优先读取页面自身的 `wapi/zpgeek/pc/recommend/job/list.json` 响应；响应中的 `salaryDesc` 为明文，可绕开 DOM 薪资字体加密。

字段来自三处：
- 51job `sensorsdata` JSON 属性：结构化主干，`jobTime` 精确到秒
- 51job DOM 可见文本：公司名、公司性质/规模、JD 全文
- BOSS 列表响应与详情页 HTML：岗位主体、公司/HR、标签、页面更新时间

## 统一字段定义

| 字段 | 51job 来源 | BOSS 来源 | 说明 |
|---|---|---|---|
| platform | 固定 `51job` | 固定 `boss` | 与 `job_id` 共同构成唯一键 |
| job_id | sensorsdata.jobId | encryptJobId | 平台内职位唯一标识 |
| title | sensorsdata.jobTitle | jobName | 职位名 |
| salary | sensorsdata.jobSalary | salaryDesc | 原始字符串，不做数值化 |
| area | sensorsdata.jobArea | cityName/areaDistrict/businessDistrict | 工作地点 |
| detail_address | 无 | 侧栏 `.job-address` | 工作地址全文，比 area 更细 |
| experience | sensorsdata.jobYear | jobExperience/jobLabels | 经验要求 |
| degree | sensorsdata.jobDegree | jobDegree/jobLabels | 学历 |
| company_id | sensorsdata.companyId | encryptBrandId | 公司标识 |
| company_name | p.info a.name | brandName | 公司名称 |
| company_nature | p.order 拆分 | 无 | 公司性质 |
| company_size | p.order 拆分 | brandScaleName | 公司规模 |
| publish_time | sensorsdata.jobTime | 空 | 严格发布时间；BOSS 不可用 |
| job_update_time | 无 | JSON-LD upDate / meta updated_time | 页面/岗位更新时间 |
| job_update_time_source | 无 | jsonld.upDate / meta.updated_time | 更新时间来源 |
| hr_active_status | 无 | 侧栏 `.job-boss-info` 第二行 | HR 活跃状态，比列表 bossOnline 更细 |
| hr_name | 无 | bossName | HR 姓名 |
| job_tags | 无 | 侧栏 `ul.job-label-list li` | 技能标签（覆盖列表的混排标签） |
| raw_context | 无 | securityId/lid 等 | 平台动作上下文，不视为稳定主键 |
| action_state | interactions 派生 | interactions 派生 | none/planned/attempted/succeeded/failed/blocked |
| job_rank | sensorsdata.jobRank | 无 | 搜索结果排名 |
| job_url | p.info span.title a | 详情页 URL | 职位链接 |
| company_url | p.info a.name | 公司详情页 URL | 公司链接 |
| description | p.text[title] | 侧栏 `.job-detail-body p.desc` | JD 全文，逐卡片展开读取 |
| first_seen_at | 采集时生成 | 采集时生成 | 首次发现时间，upsert 不更新 |
| last_seen_at | 采集时生成 | 采集时生成 | 最近出现时间，每次 upsert 更新 |
| collected_from | 采集 URL | 采集 URL | 来源 URL 含页码 |

Python 领域 schema 定义见 `src-py/job_hunt/schemas.py`，所有字段带 `Field(description=...)`；SQLAlchemy 持久化模型见 `src-py/database/models.py`。

## 存储

SQLite `output/job-data/jobs.db` 使用 `src-py/database` 的同步 SQLite 引擎：

- `jobs` 表以 `(platform, job_id)` 为 PRIMARY KEY
- `batches` 表记录每轮采集统计，并带 `platform`
- `interactions` 表记录对岗位发起的聊天/投递动作
- 索引：`platform`、`publish_time`、`job_update_time`、`first_seen_at`、`company_id`、`area`

旧库首次打开时自动迁移：`jobs_legacy` 数据回灌为新结构并统一标为 `platform='51job'`，迁移前生成 `.bak-<timestamp>.db` 备份。

upsert 语义：
- 新 `(platform, job_id)` → INSERT，`first_seen_at = last_seen_at = 采集时间`
- 已存在 → UPDATE 业务字段 + `last_seen_at`，`first_seen_at` 保留原值
- `action_state` 由 `interactions` 维护，采集 upsert 不覆盖

导出：
- `export` 子命令生成 JSONL，按 `publish_time/job_update_time/first_seen_at` 的 coalesce 倒序，每行一条完整记录
- `export-excel` 子命令生成 XLSX，含平台和更新时间列，职位/公司链接为超链接，JD 全文自动换行，冻结首行并启用筛选

## 已知边界

- 51job `publish_time` 是 HR 刷新时间，不完全等于首次发布时间；BOSS `publish_time` 始终留空
- BOSS 列表接口无时间字段，详情接口也无岗位时间字段；页面可见“页面更新时间”来自详情页 HTML 元数据
- 详情页完整工作地址未采集，与列表页 `area` 不是同一字段
- 多轮采集间消失的岗位不从库中删除，只不再更新 `last_seen_at`
