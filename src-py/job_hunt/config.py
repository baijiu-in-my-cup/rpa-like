import pathlib
import tomllib

from pydantic import ValidationError

from job_hunt.schemas import FilterConfig

SUPPORTED_PLATFORMS = ("51job", "boss")
DEFAULT_STATE_DIR = "output/job-data/states"


def _read_toml(path: str) -> dict[str, object]:
    config_path = pathlib.Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"配置文件不存在：{config_path}")
    with config_path.open("rb") as file:
        return tomllib.load(file)


def load_default_platform(path: str) -> str:
    data = _read_toml(path)
    default = data.get("default_platform", "51job")
    if not isinstance(default, str) or default not in SUPPORTED_PLATFORMS:
        raise ValueError(f"配置文件 default_platform 非法：{default!r}")
    return default


def load_storage_state(path: str, platform: str) -> str:
    data = _read_toml(path)
    section = data.get(platform)
    if not isinstance(section, dict):
        return ""
    value = section.get("storage_state", "")
    return value if isinstance(value, str) else ""


def load_config(path: str, platform: str) -> FilterConfig:
    data = _read_toml(path)
    if platform not in data:
        raise ValueError(f"配置文件缺少 [{platform}] 段：{path}")
    section = data[platform]
    if not isinstance(section, dict):
        raise TypeError(f"配置 [{platform}] 段必须是表：{path}")
    try:
        return FilterConfig(platform=platform, **section)
    except ValidationError as e:
        raise ValueError(f"配置 [{platform}] 字段校验失败：{e}") from e
