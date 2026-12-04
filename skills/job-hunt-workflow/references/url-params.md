# 51job URL 参数映射

列表页 URL 结构：`/{city_slug}/[yx{NN}_]rt{N}[_hy{NN}]_ed{NN}[_we{NN}]/p{N}/`

所有映射均从 51job 页面官方筛选链接提取，非推测。

## 城市 slug

北京 beijing / 上海 shanghai / 广州 guangzhou / 深圳 shenzhen / 武汉 wuhan / 西安 xian / 杭州 hangzhou / 南京 nanjing / 成都 chengdu / 重庆 chongqing / 东莞 dongguan / 佛山 foshan / 珠海 zhuhai / 中山 zhongshan / 惠州 huizhou / 汕头 shantou / 江门 jiangmen / 湛江 zhanjiang / 肇庆 zhaoqing / 清远 qingyuan / 潮州 chaozhou / 河源 heyuan / 揭阳 jieyang / 茂名 maoming / 汕尾 shanwei / 梅州 meizhou / 广东省 guangdongsheng

## 发布时间（rt）

24小时内 rt0 / 近三天 rt1 / 近一周 rt2 / 近一月 rt3

## 学历（ed）

初中及以下 ed01 / 高中 ed02 / 中技 ed02 / 中专 ed02 / 大专 ed03 / 本科 ed04 / 硕士 ed05 / 博士 ed06 / 无学历要求 ed07

## 工作经验（we）

在校生 we01 / 应届生 we01 / 1-3年 we02 / 3-5年 we03 / 5-10年 we04 / 10年以上 we05 / 无需经验 we06

## 行业分类（hy）

从页面官方链接提取的 61 个行业，参数为 `hy` + 两位数字：

计算机软件 hy01 / 电子技术半导体集成电路 hy02 / 金融投资证券 hy03 / 贸易进出口 hy04 / 快速消费品 hy05 / 服装纺织皮革 hy06 / 专业服务 hy07 / 制药生物工程 hy08 / 建筑装饰工程 hy09 / 餐饮业 hy11 / 广告 hy12 / 文字媒体出版 hy13 / 机械设备重工 hy14 / 印刷包装造纸 hy15 / 采掘业冶炼 hy16 / 娱乐休闲体育 hy17 / 法律 hy18 / 石油化工矿产地质 hy19 / 环保 hy20 / 交通运输物流 hy21 / 批发零售 hy22 / 教育培训院校 hy23 / 学术科研 hy24 / 房地产 hy26 / 生活服务 hy27 / 政府公共事业 hy28 / 农林牧渔 hy29 / 通信电信网络设备 hy31 / 互联网电子商务 hy32 / 汽车 hy33 / 中介服务 hy34 / 仪器仪表工业自动化 hy35 / 电气电力水利 hy36 / 计算机硬件 hy37 / 计算机服务 hy38 / 通信电信运营 hy39 / 网络游戏 hy40 / 会计审计 hy41 / 银行 hy42 / 保险 hy43 / 家具家电玩具礼品 hy44 / 办公用品及设备 hy45 / 医疗卫生 hy46 / 医疗设备器械 hy47 / 公关市场推广会展 hy48 / 影视媒体艺术文化传播 hy49 / 家居室内设计装潢 hy50 / 物业管理商业中心 hy51 / 检测认证 hy52 / 酒店旅游 hy53 / 美容保健 hy54 / 航天航空 hy55 / 原材料和加工 hy56 / 非营利组织 hy57 / 多元化业务集团公司 hy58 / 外包服务 hy59 / 奢侈品收藏品工艺品珠宝 hy60 / 新能源 hy61 / 信托担保拍卖典当 hy62 / 租赁服务 hy63 / 汽车零配件 hy65

**精确中文名**：配置里的行业名必须与 `INDUSTRY_CODES` 的键完全一致（如 `互联网/电子商务`、`电子技术/半导体/集成电路`）。上面简写仅为阅读方便，代码里的完整键见 `src-py/job_hunt/filters.py`。

行业参数位于 `rt` 与 `ed` 之间，例：`/guangzhou/rt2_hy01_ed04/p1/`。

## 月薪（yx）

2千以下 yx01 / 2-3千 yx02 / 3-4.5千 yx03 / 4.5-6千 yx04 / 6-8千 yx05 / 0.8-1万 yx06 / 1-1.5万 yx07 / 1.5-2万 yx08 / 2-3万 yx09 / 3-4万 yx10 / 4-5万 yx11 / 5万以上 yx12

薪资筛选已在映射表中，但 `FilterConfig` 未暴露该字段，v1 暂不启用。

## 注意

- 列表页每页 20 条
- `p{N}` 从 p1 开始
- 城市不限时省略城市段，形如 `/rt2_ed04/p1/`
- 51job 有两个页面体系：本表适用于旧版 `jobs.51job.com`；新版 `we.51job.com/pc/search` 是 Vue SPA，URL 不带参数，不适用
