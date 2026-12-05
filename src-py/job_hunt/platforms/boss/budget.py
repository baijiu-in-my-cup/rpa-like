from loguru import logger

MAX_REQUESTS = 500
WARN_RATIO = 0.8


class RequestBudget:
    def __init__(self, limit: int = MAX_REQUESTS) -> None:
        self.limit = limit
        self.used = 0

    def consume(self, label: str) -> None:
        self.used += 1
        if self.used > self.limit:
            raise RuntimeError(
                f"已达到单次采集请求上限 {self.limit}（{label}），立即停止全部采集"
            )
        if self.used >= self.limit * WARN_RATIO:
            logger.warning(f"请求数接近上限：{self.used}/{self.limit}（{label}）")
