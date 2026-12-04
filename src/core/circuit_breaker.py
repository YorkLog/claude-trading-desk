"""熔断器(B0-5 · 基于 circuitbreaker 2.1.3)

⚠️ v7.1 R2+R21 钦定(2026-04-29)· 重大变更需用户当场拍板 · 不允许凭感觉删除
历史背景:Phase B 第 0 批基础设施层 · 防外部依赖故障级联放大
详见 docs/archive/master_plan_v2.md 附录 C R2(可观测性) + R21(健壮性)

工作机制
--------
- closed:正常调用 · 累计失败 → 达阈值切 open
- open:直接拒绝(抛 CircuitBreakerOpenError)· recovery_timeout 后切 half_open
- half_open:试探一次 · 成功回 closed · 失败回 open

设计要点
--------
- 同步 / 异步双路径(call / acall)
- 三字段异常(component / operation / root_cause)· 跟 exceptions.py 同源
- frozen dataclass 配置(不可变)
- name 必填 · 用于多熔断器隔离(每个外部依赖独立一个)
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, TypeVar

from circuitbreaker import CircuitBreaker as _BaseCircuitBreaker
from circuitbreaker import CircuitBreakerError as _BaseCircuitBreakerError

from src.core.exceptions import ChinaInvestError

T = TypeVar("T")


class CircuitBreakerOpenError(ChinaInvestError):
    """熔断器开启状态拒绝调用 · 三字段异常

    component: 通常是熔断器 name(如 "akshare" / "feishu")
    operation: 被拒绝的业务操作(如 "fetch_daily_quotes")
    root_cause: 包含失败计数 / 状态转换时间戳
    """


@dataclass(frozen=True)
class CircuitBreakerConfig:
    """熔断器配置(不可变)

    Attributes
    ----------
    name: 熔断器唯一标识(必填 · 用于隔离 + 异常归因)
    failure_threshold: 连续失败阈值 · 达阈值切 open(默认 5)
    recovery_timeout: open → half_open 等待秒数(默认 60)
    expected_exception: 计入失败的异常类型(默认 Exception · 全部计入)
    """

    name: str
    failure_threshold: int = 5
    recovery_timeout: int = 60
    expected_exception: type[BaseException] = field(default=Exception)


class ProtectedCall:
    """熔断保护包装器

    使用方式
    --------
    >>> config = CircuitBreakerConfig(name="akshare", failure_threshold=3)
    >>> breaker = ProtectedCall(config)
    >>> result = breaker.call(fetch_data, "000001")  # 同步
    >>> result = await breaker.acall(async_fetch, "000001")  # 异步
    >>> assert breaker.state in {"closed", "open", "half_open"}
    """

    def __init__(self, config: CircuitBreakerConfig) -> None:
        self._config = config
        self._breaker = _BaseCircuitBreaker(
            failure_threshold=config.failure_threshold,
            recovery_timeout=config.recovery_timeout,
            expected_exception=config.expected_exception,
            name=config.name,
        )

    @property
    def name(self) -> str:
        """熔断器名称"""
        return self._config.name

    @property
    def state(self) -> str:
        """当前状态:closed / open / half_open"""
        return str(self._breaker.state)

    @property
    def failure_count(self) -> int:
        """累计失败次数"""
        return int(self._breaker.failure_count)

    def _raise_open_error(self, fn: Callable[..., Any]) -> CircuitBreakerOpenError:
        return CircuitBreakerOpenError(
            component=self._config.name,
            operation=getattr(fn, "__name__", "unknown"),
            root_cause=(
                f"breaker open · failures={self._breaker.failure_count} "
                f"threshold={self._config.failure_threshold} "
                f"recovery_timeout={self._config.recovery_timeout}s · "
                f"open_remaining={self._breaker.open_remaining:.1f}s"
            ),
        )

    def call(self, fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
        """同步调用 · 熔断开启时抛 CircuitBreakerOpenError

        circuitbreaker 库本身的 call() 不拦 open 状态(只拦 decorator)
        所以在 wrapper 层显式检查 open 状态(过 recovery_timeout 自动 half_open)
        """
        if self._breaker.opened:
            raise self._raise_open_error(fn)
        try:
            return self._breaker.call(fn, *args, **kwargs)  # type: ignore[no-any-return]
        except _BaseCircuitBreakerError as e:
            raise CircuitBreakerOpenError(
                component=self._config.name,
                operation=getattr(fn, "__name__", "unknown"),
                root_cause=(
                    f"breaker open · failures={self._breaker.failure_count} "
                    f"threshold={self._config.failure_threshold} · {e}"
                ),
            ) from e

    async def acall(self, fn: Callable[..., Awaitable[T]], *args: Any, **kwargs: Any) -> T:
        """异步调用 · 熔断开启时抛 CircuitBreakerOpenError"""
        if self._breaker.opened:
            raise self._raise_open_error(fn)
        try:
            return await self._breaker.call_async(fn, *args, **kwargs)  # type: ignore[no-any-return]
        except _BaseCircuitBreakerError as e:
            raise CircuitBreakerOpenError(
                component=self._config.name,
                operation=getattr(fn, "__name__", "unknown"),
                root_cause=(
                    f"breaker open · failures={self._breaker.failure_count} "
                    f"threshold={self._config.failure_threshold} · {e}"
                ),
            ) from e

    def reset(self) -> None:
        """重置熔断器到 closed 状态(测试用)

        ⚠️ 生产环境慎用 · 应让其按 recovery_timeout 自动恢复
        """
        self._breaker = _BaseCircuitBreaker(
            failure_threshold=self._config.failure_threshold,
            recovery_timeout=self._config.recovery_timeout,
            expected_exception=self._config.expected_exception,
            name=self._config.name,
        )


__all__ = [
    "CircuitBreakerConfig",
    "CircuitBreakerOpenError",
    "ProtectedCall",
]
