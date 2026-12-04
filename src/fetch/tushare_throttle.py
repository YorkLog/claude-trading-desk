"""tushare 限频小件(DEC-321 · 2026-10-31)· 滑动窗限速器 + 「频率超限」识别 + 整分钟退避重试

## 它治的病

`tushare_supplement._per_code_loop` 逐码循环**零节流**:`top10_floatholders` / `top10_holders` / `stk_managers` 三个接口的真实限频是
**500 次/分钟**(错误原文「频率超限(500次/分钟)」),观察面 ~1,900 码一口气打出去,10-29 起每晚 215 ~ 346 次超限被当「单码失败」吞掉
(`logs/fetch-20261029.log` / `20261030.log`)⇒ 这些票的前十大股东 / 管理层名册那晚缺行,且没有重试。
补深脚本(`scripts/*_tushare_*.py`)同样需要把「每分钟 ≤ N 次」写进代码而不是靠人估时间。

## 口径

- `SlidingWindowLimiter(rpm)`:任意 60 秒窗内调用数 ≤ rpm(滑动窗 · 不是整分钟桶);`wait()` 阻塞到允许为止。
- `is_rate_limit_error(e)`:原文含「频率超限」/「每分钟」/「请求频率」/「rate limit」⇒ 限频;**「每天 N 次」的日限(`rt_min` 10 次/天)不重试**
  (整分钟退避救不了日限 ⇒ 调用方当场放弃本接口)。
- `call_with_retry(fn, limiter, retries)`:限频错 ⇒ 睡 `backoff_s`(默认 65 s · 跨过整分钟窗)再试,最多 `retries` 次;其它错照抛。
- `install_global_limit(rpm)`:给 `tushare.pro.client.DataApi.query` 套限速(补深脚本用 · 覆盖 `pro.xxx(...)` 的每一次调用)。
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")

#: 接口真实限频(次/分钟)· 原文实测:`top10_floatholders` / `top10_holders` / `stk_managers` 「500次/分钟」· 留 10% 余量
INTERFACE_RPM: dict[str, int] = {
    "top10_floatholders": 450,
    "top10_holders": 450,
    "stk_managers": 450,
}
#: 缺省:未登记的接口按这个节流(`stock_basic` 等 50 次/分钟的接口调用方自己传)
DEFAULT_RPM = 55


class SlidingWindowLimiter:
    """滑动窗限速:任意 `window_s` 秒内最多 `rpm` 次."""

    def __init__(
        self,
        rpm: int,
        *,
        window_s: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if rpm <= 0:
            raise ValueError("rpm 必须 > 0")
        self.rpm = rpm
        self.window_s = window_s
        self._clock = clock
        self._sleep = sleep
        self._stamps: deque[float] = deque()
        self.waited_s = 0.0

    def wait(self) -> float:
        """阻塞到本次调用被允许 · 返本次等了多久(秒)."""
        now = self._clock()
        while self._stamps and now - self._stamps[0] >= self.window_s:
            self._stamps.popleft()
        slept = 0.0
        if len(self._stamps) >= self.rpm:
            slept = max(0.0, self.window_s - (now - self._stamps[0]))
            if slept > 0:
                self._sleep(slept)
            now = self._clock() if slept == 0 else now + slept
            while self._stamps and now - self._stamps[0] >= self.window_s:
                self._stamps.popleft()
        self._stamps.append(now)
        self.waited_s += slept
        return slept


_RATE_KEYS = ("频率超限", "每分钟", "请求频率", "rate limit", "too many requests")
_DAILY_KEYS = ("次/天", "每天", "每日")


def is_rate_limit_error(e: BaseException) -> bool:
    """限频(分钟级 · 可整分钟退避后重试)· 日限(「N 次/天」)不算 —— 退避救不了."""
    s = f"{type(e).__name__}: {e}".lower()
    if not any(k.lower() in s for k in _RATE_KEYS):
        return False
    return not any(k in s for k in _DAILY_KEYS)


def is_daily_limit_error(e: BaseException) -> bool:
    s = f"{e}"
    return "频率超限" in s and any(k in s for k in _DAILY_KEYS)


def call_with_retry(
    fn: Callable[[], Any],
    limiter: SlidingWindowLimiter | None = None,
    *,
    retries: int = 3,
    backoff_s: float = 65.0,
    sleep: Callable[[float], None] = time.sleep,
) -> Any:
    """限速 + 限频错整分钟退避重试 · 非限频错 / 日限 / 重试用尽 ⇒ 原样抛."""
    for attempt in range(retries + 1):
        if limiter is not None:
            limiter.wait()
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            if not is_rate_limit_error(e) or attempt >= retries:
                raise
            logger.warning(
                f"tushare 限频 · 第 {attempt + 1}/{retries} 次退避 {backoff_s:.0f}s 后重试 · {str(e)[:100]}"
            )
            sleep(backoff_s)
    raise RuntimeError("unreachable")  # pragma: no cover


def install_global_limit(rpm: int = DEFAULT_RPM, *, retries: int = 3) -> SlidingWindowLimiter:
    """给 tushare SDK 的 `DataApi.query` 套限速 + 限频退避(进程级 · 补深 / 回写脚本用)· 幂等(重复调用换新限速器)."""
    from tushare.pro import client

    limiter = SlidingWindowLimiter(rpm)
    orig = getattr(client.DataApi, "_orig_query_unthrottled", None) or client.DataApi.query

    def _query(self: Any, api_name: Any, fields: Any = "", **kwargs: Any) -> Any:
        return call_with_retry(
            lambda: orig(self, api_name, fields=fields, **kwargs), limiter, retries=retries
        )

    client.DataApi._orig_query_unthrottled = orig  # type: ignore[attr-defined]
    client.DataApi.query = _query  # type: ignore[method-assign]
    return limiter


__all__ = [
    "DEFAULT_RPM",
    "INTERFACE_RPM",
    "SlidingWindowLimiter",
    "call_with_retry",
    "install_global_limit",
    "is_daily_limit_error",
    "is_rate_limit_error",
]
