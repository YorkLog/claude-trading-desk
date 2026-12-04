"""调用间隔限频器(A-6 阶段 2 · 解决 L-A6-01 AKShare 限流)

每个 adapter 实例维护自己的 RateLimiter · 构造时传 min_interval:
- AKShare · 建议 1.0 秒(东方财富后端反爬敏感)
- Tushare · 1.2 秒(免费 120 积分 = 50 次/分钟 · 留 10% 冗余)
- BaoStock · 0.3 秒(官方无限频 · 保守)

反偷懒:
- min_interval < 0 → ValueError
- min_interval == 0 → acquire 不阻塞(显式"无限频"表达)
- 线程安全 · threading.Lock 保护并发 acquire

API:
    limiter = RateLimiter(min_interval=1.0)
    wait_s = limiter.acquire()  # 阻塞到可以调用 · 返回实际等待秒数(0 表示无等)
"""

from __future__ import annotations

import threading
import time


class RateLimiter:
    """简单间隔限频 · 保证相邻 acquire 间隔 >= min_interval 秒"""

    def __init__(self, min_interval: float = 0.0) -> None:
        if min_interval < 0:
            raise ValueError(f"min_interval must be >= 0 · got {min_interval}")
        self.min_interval = min_interval
        self._last_call: float = 0.0
        self._lock = threading.Lock()

    def acquire(self) -> float:
        """阻塞到可以调用 · 返回实际等待秒数"""
        with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_call
            wait = self.min_interval - elapsed
            if wait > 0:
                time.sleep(wait)
                self._last_call = time.monotonic()
                return wait
            self._last_call = now
            return 0.0

    def reset(self) -> None:
        """仅测试使用 · 重置 last_call 时间戳"""
        with self._lock:
            self._last_call = 0.0


__all__ = ["RateLimiter"]
