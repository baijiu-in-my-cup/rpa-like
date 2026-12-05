# BOSS 直聘平台知识

采集代码：`src-py/job_hunt/platforms/boss/`。本文只讲 BOSS 专属的采集机制、筛选映射、风控与限制；共享的 CLI / schema / 并发说明见 `SKILL.md`，统一字段定义见 `schema.md`。

## 会话预热

新 context 冷启动直连深层页会触发 BOSS 安全校验，URL 带上 `_security_check=1_<时间戳>`。采集器在开始前先导航一次主页 `https://www.zhipin.com/` 建立校验会话，之后导航搜索页与详情页 URL 干净。这是**校验通过的会话建立过程，不是被封**；真正被封是 `code 31/37` 持续返回且无数据响应。预热不产生列表响应，不计入请求预算。

## 采集机制

- 导航真实搜索页 `https://www.zhipin.com/web/geek/jobs`，用 Playwright `page.on("response")` **按 URL 被动旁听**页面自身发出的列表响应 `wapi/zpgeek/pc/recommend/job/list.json`，翻页靠滚动触发无限加载。**全程零注入请求**——主动请求/同步 XHR 会被识别为异常环境（`code 37`）。
- 搜索页无分页控件，URL 的 `page=N` 直跳无效。每页 15 条。
- 列表响应 `salaryDesc` 是明文（如 `15-30K·16薪`），直接采用，跳过 DOM 薪资字体加密。
- 主键用 `encryptJobId`（稳定）；`securityId` / `lid` 只存入 `raw_context` 供当前会话动作使用，不视为稳定主键。
- **侧栏 JD 抓取**：列表响应解析出岗位后，对每页 DOM 卡片逐张 `a.job-name` 点击，展开右侧 `.job-detail-box`，从 `.job-detail-body p.desc` 读 JD 全文、`ul.job-label-list li` 读技能标签、`.job-address` 读工作地址全文、`.job-boss-info` 第二行读 HR 活跃状态。每张之间 2–5 秒随机延迟。侧栏详情链接里的 `job_detail/<id>` 与卡片 `job_id` 做锚点校验，不符则跳过，**杜绝 JD 错配**。这是页面自身交互（真实用户点卡片就是这个行为），不注入请求、不计入请求预算。
- 地区由 `cityName·areaDistrict·businessDistrict` 拼接；`jobLabels` 原样写入 `job_tags`（经验/学历/技能混排）；`bossName` → `hr_name`，`bossOnline` 布尔值存入 `raw_context`。
- 发布/更新时间：列表接口与详情接口**均无岗位时间字段**。详情页 HTML 有页面更新时间（JSON-LD `upDate`、meta `bytedance:updated_time` / `bytedance:lrDate_time`，三者一致）；`publish_time` 恒为空，页面更新时间写入 `job_update_time`，HR 活跃度写入 `hr_active_status`。**不要用 HR 活跃度或页更新时间冒充发布时间**，避免污染时间分析。
- 终止条件：`hasMore=false` 或单页不足 15 条；连续 3 页空停止；连续 3 页全重复停止。
- 延迟：导航 25–45 秒、翻页等待 12–22 秒（采集器内硬编码，不读 CLI `--min-delay` / `--max-delay`——`--no-config` 时 schema 默认只有 2–5 秒，会触发风控）。慢是刻意的，不要调低。

### 风控与请求预算

- **后台可见性仿真**：`add_init_script` 覆盖 `document.hidden/visibilityState/webkitHidden/webkitVisibilityState` 为可见 + CDP `Emulation.setFocusEmulationEnabled` 开启焦点仿真。替代了早期的 `bring_to_front()`——后者在 CDP 下后台标签激活不可靠，仿真方案实测后台翻页正常。视口靠 `no_viewport=True` + Chrome `--start-maximized` 保证。
- **拟人操作**：滚动 3–6 步、15% 概率回退 50–150px、每步停顿 0.5–4 秒、40% 概率鼠标抖动。已全部 async 化。
- **请求预算**：BOSS 专属上限 500 次（`boss/budget.py`），80% 告警、超限抛异常；每次列表响应命中 URL 即计数。51job 不感知预算。
- **登录态失效 vs 风控分流**（`filters.py::classify_probe`）：HTTP 401 或 message 含「请先登录/未登录/登录已过期/登录失效」→ 未登录，提示重新 `export-states`；403/429、`code 31/37`、安全校验关键字 → 风控，立即停止。避免把"已登录但被风控"误判为登录失败。
- **响应捕获**：只按 URL 锁定列表接口，不按 payload 内容预筛。所有命中响应读 body 入队，交 `classify_response` 判定：`code 31/37` 一律抛异常（宁可误杀一次采集也不漏过风控），`code 0` 正常解析。唯一跳过是 body 物理上读不到（`Error`，校验跳转丢弃）。早先"只认 code=0"的实现会把风控响应吞掉导致超时，已废弃。
- 遇到风控立即停止整个采集，不重试、不换 IP；应提示人工处理。

## 筛选参数映射

筛选项通过搜索页 URL 参数直传，无需模拟点击下拉（点击筛选会同步更新 URL，由此确认参数可直拼）。

| 筛选项 | URL 参数 | 示例 |
|---|---|---|
| 城市 | `city` | 广州=101280100 |
| 工作经验 | `experience` | 1-3年=104、3-5年=105 |
| 学历 | `degree` | 本科=203、硕士=204 |
| 行业 | `industry` | 计算机软件=2 |
| 薪资 | `salary` | 10-20K=405 |
| 公司规模 | `scale` | 支持多选逗号拼接，如 `scale=302,303` |

### 公司规模（scale）

站点原生多选，一次拼成 `scale=302,303`，不循环（与 51job 的单选循环不同）。

| 中文 | 码 |
|---|---|
| 不限 | 0 |
| 0-20人 | 301 |
| 20-99人 | 302 |
| 100-499人 | 303 |
| 500-999人 | 304 |
| 1000-9999人 | 305 |
| 10000人以上 | 306 |

合法值完整列表：0-20人 / 20-99人 / 100-499人 / 500-999人 / 1000-9999人 / 10000人以上。注意与 51job 的值域不同（见 `job51.md`），`--platform all` 下不要通过命令行传这个字段。

### 行业分类

17+ 类，如 互联网 / 电子商务 / 计算机软件 / 人工智能 / 半导体/芯片 等。选项元素带 `ka` 属性（如 `sel-industry-2`=计算机软件）。完整值域见 `src-py/job_hunt/platforms/boss/filters.py` 的 `INDUSTRY_CODES`。

## 已知限制

- **JD 来自列表侧栏而非接口**：列表接口无 JD 字段，全文靠逐张点卡片展开 `.job-detail-body p.desc` 获取；历史数据（补齐前采集的）`description` 仍为空，需重采才会补上
- **无发布时间**：`publish_time` 恒为空，只有 HR 活跃度作为弱时间信号
- **不能直接投递**：Web 端只有「立即沟通」，无投递动作；数据模型中不应有"已投递"状态
- **薪资字体加密**：若改从 DOM 取薪资会拿到 PUA 码点（如 `\ue032\ue036`），需解码；当前走接口明文规避。长期方案是动态字形轮廓匹配，写死静态映射会随字体版本失效且静默错解
- 城市码、薪资/经验/学历枚举会漂移，需定期同步；未知城市名应报错退出，不能静默得到 0 条结果
- 单测全绿不代表真机可用：焦点仿真 bug 曾 96 个单测全绿但真机翻页失败，改动后必须真机验证

## 前辈踩坑记录（eatmoreduck/boss-zhipin-scraper）

参考：`https://github.com/eatmoreduck/boss-zhipin-scraper`（作者为风控架构师，MIT）

- 注入同步 XHR 会被识别为 `code 37`「您的环境存在异常」，必须被动捕获
- `code 37` 双重含义：一是风控限制，二是**正常的安全校验挑战**——新 context 缺 `__zp_stoken__` 时首次请求返回 37 → 页面自动跳 `security.html` → 前端 JS 算出 token 写 Cookie → 跳回原页面带 `_security_check=1_<时间戳>` → 重发得到 `code 0` + jobList。所以 URL 出现 `_security_check=1_...` 是**校验通过**标志，不是被封；真正被封是 `code 31/37` 持续返回且无数据响应
- `code 37` 响应体在跳转后被 CDP 丢弃，读它会报 `Network.getResponseBody: No resource with given identifier found`
- 详情页 JD 只取「职位描述」区，整页 body 会混入招聘者信息、公司介绍和推荐职位
- 前辈已实现但本项目未补：详情页 JD 抓取、`skill_tags` / `welfare` 字段、全国 300+ 城市码运行时同步
