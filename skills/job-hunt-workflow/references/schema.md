# 采集数据结构

## 数据源

职位卡片 DOM 为 `div.e[sensorsdata]`（该属性是职位卡片独有标识，筛选面板的隐藏 `div.e` 无此属性）。

字段来自两处：
- `sensorsdata` JSON 属性：结构化主干，`jobTime` 精确到秒
- DOM 可见文本：公司名、公司性质/规模、JD 全文

## 字段定义

| 字段 | 来源 | 说明 |
|---|---|---|
| job_id | sensorsdata.jobId | 主键，upsert 依据 |
| title | sensorsdata.jobTitle | 职位名 |
| salary | sensorsdata.jobSalary | 原始字符串，不数值化 |
| area | sensorsdata.jobArea | 城市·行政区，非详情页完整地址 |
| experience | sensorsdata.jobYear | 如 5-10年 / 5年及以上 |
| degree | sensorsdata.jobDegree | 如 本科 |
| company_id | sensorsdata.companyId | 公司标识 |
| company_name | p.info a.name | 公司可见名称 |
| company_nature | p.order 拆分 | 如 民营 / 外资（欧美） |
| company_size | p.order 拆分 | 如 1000-5000人 |
| publish_time | sensorsdata.jobTime | 精确到秒，HR 刷新会变更 |
| job_rank | sensorsdata.jobRank | 搜索结果排名 |
| job_url | p.info span.title a | 详情链接 |
| company_url | p.info a.name | 公司主页 |
| description | p.text[title] | JD 全文，约 500-600 字，市场分析核心 |
| first_seen_at | 采集时生成 | 首次发现时间，upsert 不更新 |
| last_seen_at | 采集时生成 | 最近出现时间，每次 upsert 更新 |
| collected_from | 采集时生成 | 来源 URL 含页码 |

Python 模型定义见 `src-py/job_hunt/models.py`，所有字段带 `Field(description=...)`。

## 存储

SQLite `output/job-data/jobs.db`：`jobs` 表以 `job_id` 为 PRIMARY KEY，`batches` 表记录每轮采集统计。索引：`publish_time`、`company_id`、`area`。

upsert 语义：
- 新 job_id → INSERT，first_seen_at = last_seen_at = 采集时间
- 已存在 → UPDATE 所有业务字段 + last_seen_at，first_seen_at 保留原值

导出：
- `export` 子命令生成 JSONL（按 publish_time 倒序），每行一条完整记录
- `export-excel` 子命令生成 XLSX（依赖 openpyxl），15 列中文表头，职位/公司链接为可点击超链接，JD 全文自动换行，冻结首行并启用筛选

## 已知边界

- `publish_time` 是 HR 刷新时间，不完全等于首次发布时间。官方帮助文档确认同一职位刷新后日期会变当天
- 详情页工作地址（百度地图完整地址）未采集，与列表页 `area` 不是同一字段
- 多轮采集间消失的岗位不从库中删除，只不再更新 last_seen_at
