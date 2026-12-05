# BOSS 直聘 Web 端勘察记录

勘察日期：2026-12-05
勘察对象：`https://www.zhipin.com/web/geek/jobs`（CDP 登录态，只读当前页，未翻页、未提交筛选）
用途：评估与 51job 的数据统一方案，尚未实现采集器。

## 一、可直接获取的信息

### 列表卡片 `.job-card-wrap`（当前页 15 张）

| 字段 | 选择器 | 示例 | 备注 |
|---|---|---|---|
| 职位名称 | `a.job-name` | 高级/资深服务端开发工程师-梦幻事业部 | 同时提供 `href` 相对路径 |
| 职位详情链接 | `a.job-name[href]` | `/job_detail/7fab....html` | 需拼接 `https://www.zhipin.com` |
| 薪资 | `.job-salary` | `\ue032\ue036-\ue034\ue031K·\ue032\ue037薪` | **字体加密**，见风险项 |
| 标签列表 | `.tag-list li` | 3-5年 / 本科 / Python / C/C++ | 经验、学历、技能标签混在一起，需按位置/内容分类 |
| 公司名称 | `.boss-name` | 网易 | |
| 公司链接 | `a.boss-info[href]` | `/gongsi/38bd....html?from=top-card` | 含追踪参数，需清洗 |
| 工作地点 | `.company-location` | 广州·天河区·高唐 | |

### 详情面板 `.job-detail-box`（点击卡片后右侧展开，非独立页面）

| 字段 | 选择器 | 示例 | 备注 |
|---|---|---|---|
| 职位描述全文 | `.job-detail-box` 内文本 | 岗位职责/要求… | 需剔除页头、HR、地址等区块后提取正文；具体正文容器待进一步确认 |
| HR 姓名 | `.job-boss-info` 首行 | 万淑芬 | |
| **HR 活跃度** | `.job-boss-info` 第二行 | **刚刚活跃** | BOSS 特有的时间语义，见下 |
| HR 职位 | `.job-boss-info` 第三行 | 网易 · 高级招聘HR | |
| 工作地址 | `.job-address` | 广州天河区网易总部 | 比 51job 的行政区更细 |

## 二、时间语义（关键差异）

- 列表响应 `wapi/zpgeek/pc/recommend/job/list.json` 与详情接口 `wapi/zpgeek/job/detail.json` **均无发布时间/更新时间字段**。
- 详情页 HTML 存在页面更新时间：可见文本 `页面更新时间：2026-12-04`；同时有 JSON-LD `upDate = 2026-12-04T18:35:52` 与 meta `bytedance:lrDate_time`/`bytedance:updated_time`，三者一致。
- HR 活跃度 `刚刚活跃` 仍可采集，但语义是“HR 最近上线时间”，不是岗位发布时间。
- 结论：BOSS Web 无法提供与 51job `sensorsdata.jobTime` 对等的严格发布时间；`publish_time` 留空，页面更新时间写入 `job_update_time`，HR 活跃度写入 `hr_active_status`。
- 这正好对应用户已放弃"最新岗位"后的新目标：利用 BOSS 的 HR 活跃度筛选可沟通岗位。

## 三、筛选控件

位于 `.filter-condition-inner`，均为点击式下拉，非 URL 参数直拼：

| 筛选项 | 控件 | 可选项（已确认） |
|---|---|---|
| 城市 | `.city-label` | 当前：广州；点击弹窗切换 |
| 求职类型 | `.condition-filter-select` | 不限 / 全职 / 兼职 |
| 薪资待遇 | `.condition-filter-select` | 不限 / 3K以下 / 3-5K / 5-10K / 10-20K / 20-50K / 50K以上 |
| 工作经验 | `.condition-filter-select` | 不限 / 在校生 / 应届生 / 经验不限 / 1年以内 / 1-3年 / 3-5年 / 5-10年 / 10年以上 |
| 学历要求 | `.condition-filter-select` | 不限 / 初中及以下 / 中专/中技 / 高中 / 大专 / 本科 / 硕士 / 博士 |
| 公司行业 | `.condition-industry-select` | 17+ 类，如 互联网 / 电子商务 / 计算机软件 / 人工智能 / 半导体/芯片 等 |

选项元素带 `ka` 属性，如 `sel-job-rec-exp-104`（1-3年）、`sel-job-rec-degree-203`（本科）、`sel-industry-2`（计算机软件）。
这意味着筛选实现方式是 **locator 点击 + URL 状态确认**，不能像 51job 那样 `build_url()` 直接拼参数。是否与 URL 参数同步尚未验证。

## 四、分页

控件文本：`上一页 | 30 | 31 | 32 | 33 | 下一页 | 到第 | 页 | 确定`。
每页 15 条（51job 每页 20 条）。分页逻辑与 51job 不同，需单独实现。

## 五、风险项

1. **薪资字体加密**：DOM 文本为 PUA 码点（如 `\ue032\ue036`），真实数字通过自定义字体渲染。已确认可解码，两类公开方案：
   - **静态映射表**：`0xE031→0 … 0xE03A→9`。实测当前页面 `\ue032\ue036` 按此表解得 `15`，与薪资区间吻合。缺点是映射会随字体版本变化，且**静默错解**（如 20-40K 被解成 59-80K），只能作为快速起步 + 校验。
   - **动态字形轮廓匹配**（BossHunter 方案，推荐长期）：通过 CDP 收集 `document.fonts` 中覆盖 PUA 区间（U+E000–U+F8FF）的 font face，下载其 woff/ttf，用 `fontTools` 的 `DecomposingRecordingPen` 展开每个字形为绘图指令，做平移/缩放归一化后生成签名；将 PUA 字形签名与 ASCII 数字 `0-9` 的签名比对，动态得出映射。字体一变映射随之更新，不依赖写死表。
   - 参考：GitCode《逆向BOSS直聘薪资混淆字体》、影刀社区《Boss直聘薪资字体反爬机制逆向分析与还原》、GitHub `sawyerbutton/agent-hunt/docs/domestic-scraping-strategy.md`、`eatmoreduck/boss-zhipin-scraper`。
2. **无发布时间**：只能用 HR 活跃度作为弱时间信号。
3. **不能直接投递**：Web 端只有「立即沟通」，无投递动作。数据模型中不应有"已投递"状态。
4. **筛选为点击式**：拟人化操作需模拟真实点击下拉，延迟需比 51job 更长且分布更不规则。
5. **详情为侧栏展开**：不在独立 URL，采集时需在卡片间切换，注意节奏。

## 六、与 51job 的统一建议（待确认）

统一到 `JobPosting` 时，建议：

| 统一字段 | 51job 来源 | BOSS 来源 |
|---|---|---|
| platform | 固定 `51job` | 固定 `boss` |
| job_id | sensorsdata.jobId | 详情链接中的 hash（如 `7fab712c...`） |
| title | sensorsdata.jobTitle | `a.job-name` |
| salary | sensorsdata.jobSalary | 加密文本，建议存原始 PUA + 可选解码值 |
| area | sensorsdata.jobArea | `.company-location` |
| experience | sensorsdata.jobYear | `.tag-list li` 中匹配经验模式 |
| degree | sensorsdata.jobDegree | `.tag-list li` 中匹配学历模式 |
| company_name | `p.info a.name` | `.boss-name` |
| publish_time | sensorsdata.jobTime | **无**，填 HR 活跃度到新字段 `hr_active_status` |
| description | `p.text[title]` | 详情面板正文 |
| job_url | 卡片链接 | 详情链接拼接域名 |
| company_url | 卡片链接 | `.boss-info[href]` 拼接域名 |

新增 BOSS 专属字段建议：`hr_active_status`（HR 活跃度）、`job_tags`（技能标签列表）、`hr_name`（HR 姓名）。
`publish_time` 在 BOSS 记录中留空，不用 HR 活跃度冒充发布时间，避免污染时间分析。
