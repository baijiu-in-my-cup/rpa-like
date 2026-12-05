from job_hunt.schemas import FilterConfig

SEARCH_URL = "https://www.zhipin.com/web/geek/jobs"
LIST_ENDPOINT = "/wapi/zpgeek/search/joblist.json"
LEGACY_LIST_ENDPOINT = "/wapi/zpgeek/pc/recommend/job/list.json"
PAGE_SIZE = 15

CITY_CODES = {
    "北京": "101010100",
    "上海": "101020100",
    "广州": "101280100",
    "深圳": "101280600",
    "武汉": "101200100",
    "西安": "101110100",
    "杭州": "101210100",
    "南京": "101190100",
    "成都": "101270100",
    "重庆": "101040100",
    "东莞": "101281600",
    "佛山": "101280800",
    "珠海": "101280700",
    "中山": "101281700",
    "惠州": "101280300",
}

EXPERIENCE_CODES = {
    "不限": "0",
    "在校生": "108",
    "应届生": "102",
    "经验不限": "101",
    "1年以内": "103",
    "1-3年": "104",
    "3-5年": "105",
    "5-10年": "106",
    "10年以上": "107",
}

EDUCATION_CODES = {
    "初中及以下": "209",
    "中专/中技": "208",
    "中技": "208",
    "中专": "208",
    "高中": "206",
    "大专": "202",
    "本科": "203",
    "硕士": "204",
    "博士": "205",
}

SALARY_CODES = {
    "3K以下": "402",
    "3-5K": "403",
    "5-10K": "404",
    "10-20K": "405",
    "20-50K": "406",
    "50K以上": "407",
}

INDUSTRY_CODES = {
    "互联网": "0",
    "电子商务": "1",
    "计算机软件": "2",
    "生活服务(O2O)": "3",
    "企业服务": "4",
    "医疗健康": "5",
    "游戏": "6",
    "社交网络与媒体": "7",
}

COMPANY_SIZE_CODES = {
    "0-20人": "301",
    "20-99人": "302",
    "100-499人": "303",
    "500-999人": "304",
    "1000-9999人": "305",
    "10000人以上": "306",
}

RESTRICTED_CODES = {31, 37}
RESTRICTED_KEYWORDS = (
    "环境存在异常",
    "访问频繁",
    "操作太频繁",
    "安全校验",
    "滑块",
    "验证",
)
UNAUTHENTICATED_KEYWORDS = (
    "请先登录",
    "未登录",
    "登录已过期",
    "登录失效",
)


def classify_probe(http_status: int, payload: object) -> str:
    if http_status == 401:
        return "unauthenticated"
    if http_status in (403, 429):
        return "restricted"
    if not isinstance(payload, dict):
        raise TypeError("BOSS 响应不是对象")
    code = payload.get("code")
    message = str(payload.get("message") or "")
    if any(keyword in message for keyword in UNAUTHENTICATED_KEYWORDS):
        return "unauthenticated"
    if code in RESTRICTED_CODES:
        return "restricted"
    if any(keyword in message for keyword in RESTRICTED_KEYWORDS):
        return "restricted"
    if code != 0:
        raise ValueError(f"BOSS 返回错误码 {code}：{message}")
    return "ok"


def resolve_mapping(value: str, mapping: dict[str, str], field_name: str) -> str:
    code = mapping.get(value)
    if code is None:
        valid = "/".join(mapping.keys())
        raise ValueError(f"BOSS {field_name} 的值 {value!r} 无法识别，合法值：{valid}")
    return code


def normalize_experience(values: list[str]) -> str:
    if not values:
        return ""
    return resolve_mapping(values[0], EXPERIENCE_CODES, "工作经验")


def build_search_url(config: FilterConfig, city: str) -> str:
    params = {
        "query": "",
        "city": resolve_mapping(city, CITY_CODES, "城市"),
    }
    experience = normalize_experience(config.experience)
    if experience:
        params["experience"] = experience
    if config.education:
        params["degree"] = resolve_mapping(
            config.education, EDUCATION_CODES, "学历要求"
        )
    if config.industry:
        params["industry"] = resolve_mapping(
            config.industry, INDUSTRY_CODES, "行业分类"
        )
    if config.company_size:
        # AI: BOSS 规模是多选，页面自己拼成逗号分隔的 scale 参数，如 scale=302,303
        sizes = [
            resolve_mapping(size, COMPANY_SIZE_CODES, "公司规模")
            for size in config.company_size
        ]
        params["scale"] = ",".join(sizes)
    query = "&".join(f"{key}={value}" for key, value in params.items())
    return f"{SEARCH_URL}?{query}"


def classify_response(payload: object) -> str:
    if not isinstance(payload, dict):
        raise TypeError("BOSS 响应不是对象")
    code = payload.get("code")
    message = str(payload.get("message") or "")
    if code in RESTRICTED_CODES:
        return "restricted"
    if any(keyword in message for keyword in RESTRICTED_KEYWORDS):
        return "restricted"
    if code != 0:
        raise ValueError(f"BOSS 返回错误码 {code}：{message}")
    return "ok"


def validate_config(config: FilterConfig) -> None:
    if config.platform != "boss":
        raise ValueError(f"BOSS 采集器要求 platform=boss，收到：{config.platform}")
    if config.publish_time not in ("", "近一周"):
        raise ValueError(f"BOSS 不支持发布时间筛选：{config.publish_time}")
    for city in config.cities:
        resolve_mapping(city, CITY_CODES, "城市")
    if config.education:
        resolve_mapping(config.education, EDUCATION_CODES, "学历要求")
    if config.industry:
        resolve_mapping(config.industry, INDUSTRY_CODES, "行业分类")
    for size in config.company_size:
        resolve_mapping(size, COMPANY_SIZE_CODES, "公司规模")
    for exp in config.experience:
        resolve_mapping(exp, EXPERIENCE_CODES, "工作经验")
