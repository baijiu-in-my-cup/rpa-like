from pydantic import ValidationError

from job_hunt.schemas import FilterConfig

CITY_SLUGS = {
    "北京": "beijing",
    "上海": "shanghai",
    "广州": "guangzhou",
    "深圳": "shenzhen",
    "武汉": "wuhan",
    "西安": "xian",
    "杭州": "hangzhou",
    "南京": "nanjing",
    "成都": "chengdu",
    "重庆": "chongqing",
    "东莞": "dongguan",
    "佛山": "foshan",
    "珠海": "zhuhai",
    "中山": "zhongshan",
    "惠州": "huizhou",
    "汕头": "shantou",
    "江门": "jiangmen",
    "湛江": "zhanjiang",
    "肇庆": "zhaoqing",
    "清远": "qingyuan",
    "潮州": "chaozhou",
    "河源": "heyuan",
    "揭阳": "jieyang",
    "茂名": "maoming",
    "汕尾": "shanwei",
    "梅州": "meizhou",
    "广东省": "guangdongsheng",
}

PUBLISH_TIME_CODES = {
    "24小时内": "rt0",
    "近三天": "rt1",
    "近一周": "rt2",
    "近一月": "rt3",
}

EDUCATION_CODES = {
    "初中及以下": "ed01",
    "高中": "ed02",
    "中技": "ed02",
    "中专": "ed02",
    "大专": "ed03",
    "本科": "ed04",
    "硕士": "ed05",
    "博士": "ed06",
    "无学历要求": "ed07",
}

EXPERIENCE_CODES = {
    "在校生": "we01",
    "应届生": "we01",
    "1-3年": "we02",
    "3-5年": "we03",
    "5-10年": "we04",
    "10年以上": "we05",
    "无需经验": "we06",
}

INDUSTRY_CODES = {
    "计算机软件": "hy01",
    "电子技术/半导体/集成电路": "hy02",
    "金融/投资/证券": "hy03",
    "贸易/进出口": "hy04",
    "快速消费品(食品、饮料、化妆品)": "hy05",
    "服装/纺织/皮革": "hy06",
    "专业服务(咨询、人力资源、财会)": "hy07",
    "制药/生物工程": "hy08",
    "建筑/建材/工程": "hy09",
    "餐饮业": "hy11",
    "广告": "hy12",
    "文字媒体/出版": "hy13",
    "机械/设备/重工": "hy14",
    "印刷/包装/造纸": "hy15",
    "采掘业/冶炼": "hy16",
    "娱乐/休闲/体育": "hy17",
    "法律": "hy18",
    "石油/化工/矿产/地质": "hy19",
    "环保": "hy20",
    "交通/运输/物流": "hy21",
    "批发/零售": "hy22",
    "教育/培训/院校": "hy23",
    "学术/科研": "hy24",
    "房地产": "hy26",
    "生活服务": "hy27",
    "政府/公共事业": "hy28",
    "农/林/牧/渔": "hy29",
    "通信/电信/网络设备": "hy31",
    "互联网/电子商务": "hy32",
    "汽车": "hy33",
    "中介服务": "hy34",
    "仪器仪表/工业自动化": "hy35",
    "电气/电力/水利": "hy36",
    "计算机硬件": "hy37",
    "计算机服务(系统、数据服务、维修)": "hy38",
    "通信/电信运营、增值服务": "hy39",
    "网络游戏": "hy40",
    "会计/审计": "hy41",
    "银行": "hy42",
    "保险": "hy43",
    "家具/家电/玩具/礼品": "hy44",
    "办公用品及设备": "hy45",
    "医疗/护理/卫生": "hy46",
    "医疗设备/器械": "hy47",
    "公关/市场推广/会展": "hy48",
    "影视/媒体/艺术/文化传播": "hy49",
    "家居/室内设计/装潢": "hy50",
    "物业管理/商业中心": "hy51",
    "检测，认证": "hy52",
    "酒店/旅游": "hy53",
    "美容/保健": "hy54",
    "航天/航空": "hy55",
    "原材料和加工": "hy56",
    "非营利组织": "hy57",
    "多元化业务集团公司": "hy58",
    "外包服务": "hy59",
    "奢侈品/收藏品/工艺品/珠宝": "hy60",
    "新能源": "hy61",
    "信托/担保/拍卖/典当": "hy62",
    "租赁服务": "hy63",
    "汽车零配件": "hy65",
}

BASE_URL = "https://jobs.51job.com"


def resolve_mapping(value: str, mapping: dict[str, str], field_name: str) -> str:
    code = mapping.get(value)
    if code is None:
        valid = "/".join(mapping.keys())
        raise ValueError(f"{field_name} 的值 {value!r} 无法识别，合法值：{valid}")
    return code


def build_url(config: FilterConfig, city: str, page: int) -> str:
    city_slug = resolve_mapping(city, CITY_SLUGS, "城市")
    rt_code = resolve_mapping(config.publish_time, PUBLISH_TIME_CODES, "发布时间")
    ed_code = resolve_mapping(config.education, EDUCATION_CODES, "学历要求")

    parts = [rt_code]
    if config.industry:
        parts.append(resolve_mapping(config.industry, INDUSTRY_CODES, "行业分类"))
    parts.append(ed_code)
    for exp in config.experience:
        parts.append(resolve_mapping(exp, EXPERIENCE_CODES, "工作经验"))

    segment = "_".join(parts)
    return f"{BASE_URL}/{city_slug}/{segment}/p{page}/"


def validate_config(config: FilterConfig) -> None:
    if config.platform != "51job":
        raise ValueError(f"当前采集器仅支持 platform=51job，收到：{config.platform}")
    resolve_mapping(config.publish_time, PUBLISH_TIME_CODES, "发布时间")
    resolve_mapping(config.education, EDUCATION_CODES, "学历要求")
    if config.industry:
        resolve_mapping(config.industry, INDUSTRY_CODES, "行业分类")
    for city in config.cities:
        resolve_mapping(city, CITY_SLUGS, "城市")
    for exp in config.experience:
        resolve_mapping(exp, EXPERIENCE_CODES, "工作经验")


def load_config(path: str) -> FilterConfig:
    import json
    import pathlib

    config_path = pathlib.Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"配置文件不存在：{config_path}")

    raw = json.loads(config_path.read_text(encoding="utf-8"))
    try:
        config = FilterConfig(**raw)
    except ValidationError as e:
        raise ValueError(f"配置文件字段校验失败：{e}") from e

    validate_config(config)
    return config
