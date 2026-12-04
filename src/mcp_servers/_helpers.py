"""4 个 MCP Server 共享 helpers(A-7 · DEC-013)

提取自 china_market.py · 避免 hk/us/macro 重复实现。

包括:
- _AKSHARE_LIMITER · 模块级 RateLimiter(L-A6-01 防东方财富反爬)
- ak_call(func_name, **kwargs) · AKShare 接口统一调用 + 限频 + 错误转 AKShareError
                                   + stderr redirect 防 stdio MCP server 死锁(BUG 9)
- ak_call_with_chain(chain, **shared_kwargs) · 多 backend fallback 链(DEC-067 audit 漏洞 #3)
- parse_iso_date / to_iso · 日期 / Timestamp 安全转换
- safe_float / df_to_records · DataFrame 安全转 list[dict]
"""

from __future__ import annotations

import concurrent.futures
import contextlib
import io
import os
from collections.abc import Callable, Iterator
from datetime import date, datetime
from typing import Any, cast

from src.core.circuit_breaker import (
    CircuitBreakerConfig,
    CircuitBreakerOpenError,
    ProtectedCall,
)
from src.core.exceptions import AKShareError, ChinaInvestError
from src.core.logging import get_logger
from src.fetch.rate_limiter import RateLimiter

_chain_logger = get_logger("mcp")


@contextlib.contextmanager
def no_proxy_env() -> Iterator[None]:
    """临时摘 proxy env(国内源直连 · 摆脱代理节点共享 IP 限流/路由不确定)。

    ⚠️ DEC-129 体检治本(2026-06-13):MCP server 进程继承 Claude app 启动时的
    HTTP(S)_PROXY env(搬家换网后指向本机 v2ray)· 国内源(新浪/东财/财联社)直连最稳 ·
    经代理时部分域名被 v2ray 路由送海外节点 → 被国内源风控拒。
    stdio MCP 顺序处理请求 · 进程级临时改 env 无并发窗口。
    重大变更需用户当场拍板(铁律 11)。
    """
    saved = {
        k: os.environ.pop(k, None)
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")
    }
    os.environ["NO_PROXY"] = "*"
    try:
        yield
    finally:
        os.environ.pop("NO_PROXY", None)
        for k, v in saved.items():
            if v is not None:
                os.environ[k] = v


class DataSourceTimeoutError(AKShareError):
    """上游数据源墙钟超时(有界 timeout 触发)· AKShareError 子类

    ⚠️ 2026-06-01 治本(evening 1h 卡死根因)· DEC-101 同源
    继承 AKShareError(→ DataSourceError)· 让既有 `except DataSourceError`
    best-effort 逻辑照常软降级 · 同时给调用方一个可识别类型用于负缓存判定
    (区分"超时拖死"和"上游正常报错")。
    """


def call_with_timeout[T](
    fn: Callable[[], T],
    *,
    timeout_s: float,
    component: str,
    operation: str,
) -> T:
    """有界墙钟调用任意 0 参 callable · 超时抛 DataSourceTimeoutError

    ⚠️ 2026-06-01 治本(病史:旧链 evening 任务 1h 卡死根因 · 该任务已退役)·
    shareholder get_actual_controller AKShare 端点变慢 · 单调 ~60s(骑 MCP client
    timeout)· 漏斗 sub-agent 连撞 20 次 × ~60s ≈ 33 分钟拖死整个任务。本函数给每次
    上游调用套 ~12-15s 墙钟上限 · handler 快速返回 · 不再骑 MCP 的 60s timeout。

    实现说明(DEC-101 钦定):
    - FastMCP 在 **worker thread** 跑 sync handler · `signal`-based timeout 不可用
      (signal 只在主线程生效)· 必须 ThreadPoolExecutor + future.result(timeout=)。
    - 每次调用起一个独立单 worker executor · 超时后 shutdown(wait=False) ·
      **不阻塞等待僵尸线程**(线程杀不掉 · 让它后台跑完自然回收)。负缓存保证同一 code
      不会反复起僵尸线程(治本 20× retry storm)。
    - timeout_s 必须 > 0(测试可传小值如 0.2 保证 deterministic + fast)。
    """
    if timeout_s <= 0:
        raise AKShareError(
            component=component,
            operation=operation,
            root_cause=f"timeout_s={timeout_s} 必须 > 0",
        )
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    future = executor.submit(fn)
    try:
        return future.result(timeout=timeout_s)
    except concurrent.futures.TimeoutError as e:
        # 不 cancel(已在跑的线程杀不掉)· 不 wait(否则又卡 timeout_s 后还得等线程跑完)
        future.cancel()
        raise DataSourceTimeoutError(
            component=component,
            operation=operation,
            root_cause=(
                f"上游 {timeout_s}s 墙钟超时 · 端点持续慢 · 已快速返回不再骑 MCP 60s timeout"
            ),
        ) from e
    finally:
        executor.shutdown(wait=False)


# ⚠️ DEC-155 Fix-1 钦定(2026-06-27)· ak_call 默认墙钟上限(治 C 病灶:慢/挂端点单调拖死整轮)
# 取值取舍(quality-first · 不误杀有效拉取 > 快速 fail-fast):
# - 正常 ak 调用 <4s · 25s = ~6x 头部余量 · 慢网络日(10-15s)也不误杀 · 极少有效调用 >25s
# - 必须 < Cowork client 60s timeout(留 rate-limit + 处理余量)· 25s 安全
# - 个别已知慢端点(大跨年 hist 拉取)可 ak_call(..., timeout_s=40) 单点上调 · 不一刀切
# - 后续可据 _postflight/遥测把常态触发超时的端点单独调参(DEC-155 Fix-1 注:可调)
# 对照 shareholder.py _BOUNDED_TIMEOUT_S=13(其特定慢端点)· 通用 ak_call 取更保守 25s。
_AK_CALL_TIMEOUT_S = 25.0


# 单例 · 4 个 MCP 中所有非 fallback AKShare 接口共享(L-A6-01)
# 批 5 P3(2026-05-30):1.0→1.5s · 对齐 FallbackConfig.akshare_min_interval · MCP 跟 fetch
# 走同一东财后端 · 2026-05-07 fetch 因 9:00 集中尖峰反爬已升 1.5s · MCP 侧同理需 1.5s 防双标准
# 漏网反爬 · test_mcp_helpers_limiter.py 守护两者不漂移。
_AKSHARE_LIMITER = RateLimiter(1.5)

# ⚠️ D-03(2026-06-16 全系统审计)· akshare 后端熔断器(治"CircuitBreaker 定义齐全但未接入任何
# 数据 fetch 链")· 进程级单例(每 MCP server 进程 / scheduler 进程各一)。
# 阈值取舍(对齐"载体不静默 · 买点与卖点同为机会"(哲学 7) · 不长时间 fail-fast 误伤时效机会):
# - failure_threshold=8:**连续** 8 次失败才 open · rate limiter 1.5s 间隔 → 8 连失 ≈ 12s 全失败
#   = 真 outage 非瞬时抖动;且任一成功即清零(单端点偶发失败被其他成功调用复位 → 不误 trip)·
#   只在 akshare 后端**广泛**不可用(em+ths 全失败无成功)时 open = fail-fast 正确条件。
# - recovery_timeout=30:短窗 · half_open 快速试探 · 恢复后最多 30s fail-fast(对齐漏机会优先)。
# open 路 fail-fast 省掉 1.5s×N 限频空等 + 减轻死端点压力(2026-06-13 搬家换网类 outage)·
# ak_call_with_chain 的 `except Exception` 天然把开路当"该 backend 不可用 → 试下一源 / 上层三源 fallback"。
_AKSHARE_BREAKER = ProtectedCall(
    CircuitBreakerConfig(
        name="akshare_http",
        failure_threshold=8,
        recovery_timeout=30,
        expected_exception=Exception,
    )
)


def parse_iso_date(s: str, *, field: str, component: str = "mcp") -> date:
    """ISO 'YYYY-MM-DD' → date · 反偷懒 · 失败抛 AKShareError"""
    try:
        return date.fromisoformat(s)
    except ValueError as e:
        raise AKShareError(
            component=component,
            operation="parse_date",
            root_cause=f"{field}='{s}' 不是合法 ISO 日期 'YYYY-MM-DD': {e}",
        ) from e


def to_iso(v: Any) -> str:
    """日期 / Timestamp / datetime → ISO 'YYYY-MM-DD' 字符串(只保留日期部分)"""
    if isinstance(v, str):
        return v[:10] if len(v) >= 10 else v
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if hasattr(v, "date"):
        return cast(date, v.date()).isoformat()
    return str(v)[:10]


def ak_call(func_name: str, **kwargs: Any) -> Any:
    """AKShare 接口统一调用入口 · 加限频 + 墙钟超时 + 错误包装 + stderr redirect

    ⚠️ BUG 9 修复(2026-05-03)· stdio MCP server 死锁
    根因:ak.* 内部用 tqdm 进度条写 stderr · MCP server 跑在 stdio 子进程 ·
    stderr pipe buffer 满(Windows 64KB)· tqdm 写 stderr 阻塞 · 整个 ak 调用死锁 ·
    Cowork tab 调 60s timeout · 实际我们调 < 4s。
    修复:contextlib.redirect_stderr 把 ak 调用期间的 stderr 写入 BytesIO ·
    不阻塞 stdio buffer · 调用完丢弃。logger 不受影响(在 ak 调用之外用)。
    详见 BUG 9 + scripts/test_mcp_stdio_client.py 真测验证

    ⚠️ DEC-155 Fix-1 治本(2026-06-27)· 墙钟超时(治 C 病灶:慢/挂端点单调拖死整轮)
    根因:akshare 不暴露 timeout 参数 · ak_call 此前无 socket/wall-clock 超时 ·
    东财/新浪盘中尖峰反爬 or DEC-129 代理路由海外被风控时单调变慢甚至永不返回 ·
    熔断器需 8 次"完成的失败"才 open 而永不返回的连接永不算完成失败 → 熔断永不触发 ·
    Cowork agent 无限等待 = 中途卡死(病史:旧链任务 06-26 跑 2h37m 元凶 · 已退役)。
    修复:把 _AKSHARE_BREAKER.call 用既有 call_with_timeout 套 _AK_CALL_TIMEOUT_S(可 _ak_timeout_s= 覆盖)·
    超时抛 DataSourceTimeoutError(AKShareError 子类 → 既有 except DataSourceError/AKShareError
    软降级零改动自动接住 · 返回 partial + 标注 · 不静默吞)· 限频 acquire() 在超时外不计入。
    重大变更需用户当场拍板(铁律11)· 详 docs/decisions/DEC-155-cowork-stuck-rootcause-fix-batch-2026-06-27.md
    """
    # ⚠️ DEC-155 Fix-1 · 私有 override key(从 kwargs pop · 不传给 akshare · 慢但有效端点可单点上调)
    # 用私有 _ak_timeout_s(非显式 keyword-only 形参)· 避免与 akshare 任意 **kwargs 的 mypy 类型冲突。
    timeout_s: float | None = kwargs.pop("_ak_timeout_s", None)
    _AKSHARE_LIMITER.acquire()
    try:
        import akshare as ak

        func = getattr(ak, func_name, None)
        if func is None:
            raise AKShareError(
                component="fetch/akshare",
                operation=func_name,
                root_cause=f"akshare {func_name} 接口不存在(可能版本变更)",
            )

        # ⚠️ DEC-155 Fix-1 · 墙钟上限套在 akshare 原始调用外、熔断器内(顺序关键):
        # ① call_with_timeout 只跑 akshare 原始 func(worker thread)· 超时后僵尸线程不碰任何
        #    共享可变态(CircuitBreaker 无锁非线程安全 · 不能让僵尸线程访问)。
        # ② 熔断器 .call 在主线程跑 · 超时抛的 DataSourceTimeoutError 被熔断器计为一次失败 →
        #    连续 8 次超时即触发熔断 fail-fast(一并治"永不返回的连接永不算完成失败 → 熔断永不
        #    触发"盲区 · 慢端点持续挂时快速 fail-fast 不再 8×25s 空等)。成功即复位失败计数。
        def _bounded_ak() -> Any:
            return call_with_timeout(
                lambda: func(**kwargs),
                timeout_s=_AK_CALL_TIMEOUT_S if timeout_s is None else timeout_s,
                component="fetch/akshare",
                operation=func_name,
            )

        # ⚠️ BUG 9 防 stdio MCP server 死锁 · 必须 redirect stderr(全局 · 覆盖 worker 线程 tqdm)
        with contextlib.redirect_stderr(io.StringIO()):
            return _AKSHARE_BREAKER.call(_bounded_ak)
    except CircuitBreakerOpenError as e:
        # D-03 · 熔断开路(akshare 后端广泛不可用)· fail-fast 包 AKShareError 给上层 fallback
        # 当"该源不可用 → 试下一 backend / 三源 fallback"(ak_call_with_chain except Exception 接住)
        raise AKShareError(
            component="fetch/akshare",
            operation=func_name,
            root_cause=f"akshare 熔断器开路 fail-fast(连续失败达阈值)· {e.root_cause}",
        ) from e
    except AKShareError:
        raise
    except Exception as e:
        raise AKShareError(
            component="fetch/akshare",
            operation=func_name,
            root_cause=f"{type(e).__name__}: {e}",
        ) from e


def df_to_records(df: Any) -> list[dict[str, Any]]:
    """DataFrame → list[dict] · None / 空 → []"""
    if df is None or len(df) == 0:
        return []
    return df.to_dict("records")


def safe_float(rec: dict, key: str, default: float | None = None) -> float | None:
    """安全 float 转换 · 缺字段 / NaN / None → default"""
    v = rec.get(key)
    if v is None:
        return default
    try:
        f = float(v)
        if f != f:  # NaN
            return default
        return f
    except (TypeError, ValueError):
        return default


def ak_call_with_chain(
    chain: list[tuple[str, dict[str, Any]]],
    *,
    component: str = "fetch/akshare",
) -> Any:
    """多 backend fallback 链调用(DEC-067 audit 漏洞 #3 真治本)

    chain = [(func_name_1, kwargs_1), (func_name_2, kwargs_2), ...]
    按顺序尝试每个 backend · 第一个成功的返回 · 全失败抛 AKShareError(含 chain 真核 trace)

    场景:
    - theme_sentiment:em(stock_board_concept_name_em)→ ths(stock_board_concept_name_ths)
    - sector_rotation:em(stock_board_industry_name_em)→ ths(stock_board_industry_name_ths)
    - actual_controller:gdhs(stock_zh_a_gdhs)→ holders(stock_main_stock_holder)→ stub

    设计取舍:
    - 不重试同一 backend(rate_limit 友好 · 上游限频时换 backend 比 retry 快)
    - 第一个失败 logger.warning(component=mcp/ak_chain · 含 fallback_to)
    - 全失败抛 AKShareError(component=fetch/akshare · operation=chain_<func1> · 含 chain trace)
    - 单个 backend 真核走 ak_call 真核标准链(限频 + stderr redirect + AKShareError 包装)
    """
    if not chain:
        raise AKShareError(
            component=component,
            operation="ak_call_with_chain",
            root_cause="chain 真核空 · 至少 1 个 backend",
        )

    last_error: Exception | None = None
    errors_trace: list[str] = []

    for idx, (func_name, kwargs) in enumerate(chain):
        try:
            result = ak_call(func_name, **kwargs)
            if idx > 0:
                _chain_logger.warning(
                    "ak_chain fallback succeeded · primary failed · "
                    f"using {func_name}(idx={idx}) · prior errors: {errors_trace}"
                )
            return result
        except Exception as e:
            # 批 5 P3(2026-05-30):嵌套用 e.root_cause(去内层 [component] op → 前缀)·
            # 不重复堆叠 component 前缀吃 LLM 错误预算(errors_trace 会再被外层 wrapper 包一次)
            inner = e.root_cause if isinstance(e, ChinaInvestError) else str(e)
            error_msg = f"{func_name}: {type(e).__name__}: {inner}"
            errors_trace.append(error_msg)
            last_error = e
            if idx + 1 < len(chain):
                _chain_logger.info(
                    f"ak_chain {func_name} failed · trying next backend "
                    f"(idx={idx + 1}/{len(chain)})"
                )

    raise AKShareError(
        component=component,
        operation=f"chain_{chain[0][0]}",
        root_cause=(
            f"all {len(chain)} backends in chain exhausted · "
            f"chain={[c[0] for c in chain]} · errors_trace={errors_trace}"
        ),
    ) from last_error


__all__ = [
    "DataSourceTimeoutError",
    "ak_call",
    "ak_call_with_chain",
    "call_with_timeout",
    "df_to_records",
    "parse_iso_date",
    "safe_float",
    "to_iso",
]
