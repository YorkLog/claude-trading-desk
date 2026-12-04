"""盘中 job 与共用宇宙 / 时段工具(DEC-230 · 2026-09-17 收窄)

在册 job:
- `sync_holdings_current_price` · 盘中每 15 分钟刷持仓现价(iFinD `ths_rq` 单源 · `holdings.sync_intraday_prices_and_high`)

⚠️ DEC-230(2026-09-17)删除:
- `fetch_auction_1min` / `fetch_auction_snapshot_0925` —— 写 `intraday_analysis` category=auction 行**零数据读方**,
  且 9:15-9:24 取分钟线结构上取不到竞价(分钟序列从 09:30 起);竞价事实的唯一落库面是 09:26 `auction_trigger`
  → `auction_archiver`(`auction_snapshot_daily`)。
- `fetch_eod_lhb` 迁出(DEC-230 起问财单写 · 2026-11-06 起 `src/fetch/tushare_lhb.py` tushare 单写)。
- `get_fallback()`(FallbackRouter 单例)—— 单一主源后没有「链」,调用方直接 `ifind_adapter.get_ifind()`。

共用工具(现查 2026-11-12 · 低项 N6 · `grep -rn` src / scripts / tests):
- `_prev_closes()` —— `intraday_readings_job` 快照现算涨跌幅(唯一生产调用方)
- `_load_holdings()`(PG holdings ∪ candidate_pool · yaml 兜底)—— 现只有用例引用;`large_orders_job` 2026-11-06 起改用
  `print_universe`(盯盘面),不再读它
- `_is_trading_time()` / `_is_auction_time()` —— 现无代码调用方,只有用例与 `time_utils` / `event_sentinel` 注释把它当 job 守卫范式引用
"""

from __future__ import annotations

import datetime as _dt
from pathlib import Path

import yaml

from src.core.exceptions import ConfigSchemaError
from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
HOLDINGS_YAML = ROOT / "config" / "holdings.yaml"


def _list_pg_active_holdings() -> list[str]:
    """读 PG holdings 表 真核 active(closed_at IS NULL)真核 code list

    走 src.db.holdings.list_active() 真核(内部 try/except · PG 失败返 [])
    """
    from src.db.holdings import list_active

    return [str(r["code"]) for r in list_active() if r.get("code")]


def _list_pg_candidate_pool() -> list[str]:
    """读 PG candidate_pool 表 真核 active(removed_at IS NULL)真核 code list

    走 src.db.candidate_pool.list_in_pool() 真核(内部 try/except · PG 失败返 [])
    """
    from src.db.candidate_pool import list_in_pool

    return [str(r["code"]) for r in list_in_pool() if r.get("code")]


def _load_holdings() -> list[str]:
    """从 PG holdings + candidate_pool 读 active 股(优先)· yaml 作 fallback

    ⚠️ DEC-068 P0 silent gap #5 治本(2026-05-15)· 原仅读 yaml(占位空)· 真核 PG holdings
    4 active + candidate_pool 2 active 真核未真核被 fetch_holdings_5min 真核读到 · 导致
    snapshot 真核永空 · fetch_anomaly_5min 真核无源。

    优先级:
    1. PG holdings.list_active() · 4 持仓股
    2. PG candidate_pool.list_in_pool() · 候选股
    3. dedup · 合并 + 排序(deterministic)
    4. PG 真核都为 [] 时走 yaml fallback(开发/测试用)

    抛 ConfigSchemaError:yaml 解析失败 / 格式错误(stocks 必须是 list)
    """
    pg_codes: set[str] = set()
    pg_codes.update(_list_pg_active_holdings())
    pg_codes.update(_list_pg_candidate_pool())
    if pg_codes:
        result = sorted(pg_codes)
        logger.info(f"_load_holdings · PG 来源 {len(result)} 股")
        return result

    # yaml fallback(PG 都空 · 开发占位 / 测试用)
    if not HOLDINGS_YAML.exists():
        logger.warning(f"holdings.yaml missing · {HOLDINGS_YAML}")
        return []
    try:
        data = yaml.safe_load(HOLDINGS_YAML.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise ConfigSchemaError(
            component="fetch/intraday_jobs",
            operation="load_holdings",
            root_cause=f"yaml parse error: {e}",
        ) from e
    stocks = data.get("stocks", [])
    if stocks is None:
        return []
    if not isinstance(stocks, list):
        raise ConfigSchemaError(
            component="fetch/intraday_jobs",
            operation="load_holdings",
            root_cause=f"stocks must be a list · got {type(stocks).__name__}",
        )
    return [str(s) for s in stocks]


# ----- 时段 guard -----

MORNING_START = _dt.time(9, 30)
MORNING_END = _dt.time(11, 30)
AFTERNOON_START = _dt.time(13, 0)
AFTERNOON_END = _dt.time(15, 0)
AUCTION_START = _dt.time(9, 15)
AUCTION_END = _dt.time(9, 25)
# DEC-122 批5-2 · job 守卫宽限端点:9:25 整点 fire 被前轮 ~70s 运行延后启动仍可抓定格快照
# (竞价 9:25 撮合后价格定格 · 9:25-9:27 抓到的 = 定格快照 · 治"最终快照永远缺失")
AUCTION_GUARD_END = _dt.time(9, 27)


def _is_trading_time(now: _dt.time | None = None) -> bool:
    """连续竞价时段 · 上午 9:30-11:30 · 下午 13:00-15:00(含端点)"""
    t = (
        now or now_cn().time()
    )  # DEC-065 砍 Hook · UTC+8 工具沿用 src/core/time_utils.py(原 DEC-047 D-5)· 盘中时段判断
    return (MORNING_START <= t <= MORNING_END) or (AFTERNOON_START <= t <= AFTERNOON_END)


def _is_auction_time(now: _dt.time | None = None) -> bool:
    """集合竞价 9:15-9:25 + 宽限到 9:27(DEC-122 批5-2 治 INFRA-6)

    ⚠️ 旧版 `t <= AUCTION_END(9:25:00.000000)` 微秒级比较:9:25 整点 cron fire 被上一轮
    ~70s 运行挤后 · 真正启动时已 9:25:xx → 恒 skip → **9:25 最终竞价定格快照永远缺失**
    (skill-85 竞价微观结构素材缺口)。竞价 9:25 撮合定格后价格不再变 · 9:25-9:27 宽限窗内
    抓到的就是定格快照 · 语义有效。9:27 后到 9:30 开盘前不抓(无新信息)。
    """
    t = (
        now or now_cn().time()
    )  # DEC-065 砍 Hook · UTC+8 工具沿用 src/core/time_utils.py(原 DEC-047 D-5)· 盘中时段判断
    return AUCTION_START <= t <= AUCTION_GUARD_END


# ----- 3 个盘中 job -----


@scheduled_job(
    trigger="cron",
    operation="sync_holdings_current_price",
    trading_day_only=True,
    minute="0,15,30,45",
    hour="9-15",
    day_of_week="mon-fri",
)
def job_sync_holdings_current_price() -> dict[str, object]:
    """DEC-157(2026-07-01 · P0-2 治本)· 盘中每 15min 刷持仓 current_price(iFinD ths_rq 批量首选).

    根因:`holdings.sync_intraday_prices_and_high` 此前**从未注册为定时任务**(老 Hook 调用方 DEC-065
    全砍)→ 5/6 持仓 current_price 长期 NULL → 占比派生退 fallback 意图比例(某股显示 N 实际
    ~20%)→ 连日误导减仓。治本:注册本 job + 取价源 iFinD token 直连(绕开不稳的本机 VPN 代理)。
    北京时区(APScheduler tz=Asia/Shanghai · 免疫 OS 海外时区 · 非 Cowork daemon)· 仅交易日。
    """
    from src.db.holdings import sync_intraday_prices_and_high

    synced = sync_intraday_prices_and_high()
    logger.info(f"sync_holdings_current_price · synced={synced} 股 current_price/high(DEC-157)")
    return {"synced": synced}


def _prev_closes(codes: list[str]) -> dict[str, float]:
    """批量取各 code 最近一个交易日(< 今日)的收盘价 · 供快照现算 pct_change(E 治本).

    取不到(新股/停牌久/DB 异常)不抛 —— 缺哪只哪只留 None,不让取数失败拖垮快照落库。
    """
    if not codes:
        return {}
    sql = """
        SELECT DISTINCT ON (code) code, close
        FROM daily_quotes
        WHERE code = ANY(%(codes)s) AND trade_date < %(today)s AND close > 0
        ORDER BY code, trade_date DESC
    """
    try:
        from src.db.pool import db_session

        with db_session() as conn, conn.execute(sql, {"codes": codes, "today": today_cn()}) as cur:
            return {str(r["code"]): float(r["close"]) for r in cur.fetchall()}
    except Exception as e:  # noqa: BLE001 — 快照是 5min 高频路径,昨收查询失败降级为无涨跌幅
        logger.warning(f"_prev_closes · daily_quotes 昨收批查失败 · {type(e).__name__}: {e!s:.120}")
        return {}


__all__ = [
    "job_sync_holdings_current_price",
]
