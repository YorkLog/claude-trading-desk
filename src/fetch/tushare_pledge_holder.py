"""控股股东 / 大股东**持股口径**质押比 · tushare `pledge_detail` → PG `pledge_holder_latest`(2026-09-23 · `#747` ② 第二腿).

## 为什么要有这张表(两个量不可混)

- `pledge_stat_weekly.pledge_ratio` = **总股本口径**(全公司质押股数 ÷ 总股本)—— 机械红旗 `_flag_pledge` 第一腿读它,
  603636 南威软件 22.11% 低于 advisory 30% 线 ⇒ pass。
- 平仓风险看的是**持股口径**(某股东质押股数 ÷ 该股东持股数):同一只票实控人吴志雄 2026-08-18 公告
  质押 12,831 万股 / 持股 19,362 万股 = **66.27%**。挑战 agent 09-22 引的「控股股东质押 79.50%」就是这个口径的旧值。
  此前系统里**没有任何一处**算这个数(股东 MCP `controller_pledge_pct` 恒 None · 红旗结构上看不见)。

## 口径(写死 · 读方照此解)

tushare `pledge_detail(ts_code)` 是**逐笔公告流**(每笔质押 / 解押一行),每行带公告时点的 `holding_amount`(持股总数 · 万股)
与 `pledged_amount`(**累计**质押总数 · 万股)。⇒ 每票每位股东取 **`ann_date` 最新一行**,`pledge_pct_of_holder = pledged_amount ÷ holding_amount × 100`。
`is_release` 不参与(解押公告行的 `pledged_amount` 已是解押后的累计值 · 09-23 实证 603636 08-18 两行 is_release=1 · N)。
同日多行取 `pledged_amount` 最小者(同日先质押后解押的最终态 · 实测同日多行值相同)。

## 宇宙与时刻

研究面 = 持仓 ∪ 候选池 ∪ 活方向 `key_stocks` ∪ 最近一日 F0(`shortlist_daily`);每交易日 17:35(两融 / 期权之前 · 红旗 20:05 之前)。
用户2026-09-23 拍板(略)(DEC-230 §9 补记);不为它花 iFinD 基础池。
读方:`redflag_daily._flag_pledge` 第二腿(实控人整词命中 ∧ ≥ `REDFLAG_PLEDGE_CTRL_ADV_PCT` ⇒ advisory)· 股东 MCP
`get_share_pledge_status.controller_pledge_pct`(最大持股方 · 实时直调不读表)。
"""

from __future__ import annotations

import time
from datetime import date as date_type
from datetime import datetime
from typing import Any

from src.core.logging import get_logger
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

PLEDGE_HOLDER_TABLE = "pledge_holder_latest"
#: 逐票直调间隔(tushare 逐票接口 · 研究面 ≤ ~300 票 ⇒ 一轮 < 2 分钟 · 不撞频控)
CALL_INTERVAL_S = 0.25

_SQL_UPSERT = f"""
INSERT INTO {PLEDGE_HOLDER_TABLE}
    (code, holder_name, ann_date, holding_amount, pledged_amount, pledge_pct_of_holder,
     holder_total_ratio, source_vendor, updated_at)
VALUES (%(code)s, %(holder_name)s, %(ann_date)s, %(holding_amount)s, %(pledged_amount)s,
        %(pledge_pct_of_holder)s, %(holder_total_ratio)s, 'tushare', NOW())
ON CONFLICT (code, holder_name) DO UPDATE SET
    ann_date = EXCLUDED.ann_date,
    holding_amount = EXCLUDED.holding_amount,
    pledged_amount = EXCLUDED.pledged_amount,
    pledge_pct_of_holder = EXCLUDED.pledge_pct_of_holder,
    holder_total_ratio = EXCLUDED.holder_total_ratio,
    source_vendor = EXCLUDED.source_vendor,
    updated_at = NOW()
"""

_SQL_POOL = """
SELECT DISTINCT code FROM holdings WHERE closed_at IS NULL
UNION SELECT DISTINCT code FROM candidate_pool WHERE removed_at IS NULL
UNION SELECT DISTINCT ks->>'code' AS code
       FROM active_directions ad, jsonb_array_elements(COALESCE(ad.key_stocks, '[]'::jsonb)) ks
      WHERE ad.status = 'active' AND ks->>'code' IS NOT NULL
UNION SELECT DISTINCT code FROM shortlist_daily
      WHERE trade_date = (SELECT max(trade_date) FROM shortlist_daily)
-- 🔴 2026-10-18(审计 D-10):17:35 时 shortlist_daily 最近一日 = 昨天(20:08 才写今天)⇒ 当日新上桌的主线龙头 / 点火簇成员
--    (DEC-233 / DEC-257 候选面 · 16:20 已写)在 20:05 红旗第二腿里没数据 ⇒ 补当日主线页成员
UNION SELECT leader_code AS code FROM market_mainline_daily
      WHERE trade_date = (SELECT max(trade_date) FROM market_mainline_daily) AND leader_code IS NOT NULL
UNION SELECT h->>'code' AS code FROM market_mainline_daily m, jsonb_array_elements(COALESCE(m.hit_codes, '[]'::jsonb)) h
      WHERE m.trade_date = (SELECT max(trade_date) FROM market_mainline_daily) AND h->>'code' IS NOT NULL
"""


def to_ts_code(code: str) -> str:
    """6 位码 → tushare ts_code(与 `tushare_supplement._stock_pool_ts_codes` 同一套后缀规则 · 920 号段先判)."""
    c = str(code).strip()
    if c.startswith("920"):
        return f"{c}.BJ"
    if c.startswith(("6", "9", "5")):  # 5 开头 = 沪市 ETF
        return f"{c}.SH"
    if c.startswith(("0", "2", "3", "15")):  # 15 开头 = 深市 ETF
        return f"{c}.SZ"
    return f"{c}.BJ"


def _num(v: Any) -> float | None:
    try:
        if v is None:
            return None
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f  # NaN → None


def _ann(v: Any) -> date_type | None:
    s = str(v or "").strip()
    if len(s) != 8 or not s.isdigit():
        return None
    try:
        return datetime.strptime(s, "%Y%m%d").date()
    except ValueError:
        return None


def latest_per_holder(records: list[dict[str, Any]], code: str) -> list[dict[str, Any]]:
    """逐笔公告流 → 每位股东最新公告行的持股口径质押比(纯函数).

    同一 `ann_date` 多行取 `pledged_amount` 最小者(同日先押后解的终态);`holding_amount` ≤ 0 或缺 ⇒ 比例 None(不编造)。
    """
    best: dict[str, dict[str, Any]] = {}
    for r in records:
        hn = str(r.get("holder_name") or "").strip()
        ann = _ann(r.get("ann_date"))
        if not hn or ann is None:
            continue
        pledged = _num(r.get("pledged_amount"))
        cur = best.get(hn)
        if (
            cur is None
            or ann > cur["ann_date"]
            or (
                ann == cur["ann_date"]
                and pledged is not None
                and (cur["pledged_amount"] is None or pledged < cur["pledged_amount"])
            )
        ):
            holding = _num(r.get("holding_amount"))
            pct = (
                round(pledged / holding * 100.0, 2)
                if (pledged is not None and holding is not None and holding > 0)
                else None
            )
            best[hn] = {
                "code": str(code),
                "holder_name": hn,
                "ann_date": ann,
                "holding_amount": holding,
                "pledged_amount": pledged,
                "pledge_pct_of_holder": pct,
                "holder_total_ratio": _num(r.get("h_total_ratio")),
            }
    return sorted(best.values(), key=lambda x: -(x["holding_amount"] or 0.0))


def holder_latest_rows(pro: Any, ts_code: str) -> list[dict[str, Any]]:
    """直调 tushare `pledge_detail(ts_code)` → `latest_per_holder`(网络 / 频控异常照抛给调用方)."""
    df = pro.pledge_detail(ts_code=ts_code)
    if df is None or not len(df):
        return []
    return latest_per_holder(df.to_dict("records"), ts_code.split(".")[0])


def research_pool_codes() -> list[str]:
    """研究面宇宙 = 持仓 ∪ 候选池 ∪ 活方向 key_stocks ∪ 最近一日 F0(6 位码 · 去重排序)."""
    with db_session() as conn:
        rows = conn.execute(_SQL_POOL).fetchall()
    return sorted({str(r["code"]) for r in rows if r["code"] and len(str(r["code"])) == 6})


def run_pledge_holder(codes: list[str] | None = None) -> dict[str, Any]:
    """研究面逐票直调 → upsert `pledge_holder_latest` · 返如实计数(失败票点名 · 不中断整轮)."""
    from src.fetch.tushare_supplement import _ensure_pro

    pool = codes if codes is not None else research_pool_codes()
    pro = _ensure_pro()
    written = 0
    holders = 0
    failed: list[str] = []
    empty = 0
    with db_session() as conn:
        for i, code in enumerate(pool):
            try:
                rows = holder_latest_rows(pro, to_ts_code(code))
            except Exception as e:  # noqa: BLE001 · 单票失败留痕继续
                failed.append(f"{code}:{type(e).__name__}:{e!s:.60}")
                time.sleep(CALL_INTERVAL_S)
                continue
            if not rows:
                empty += 1
            for r in rows:
                conn.execute(_SQL_UPSERT, r)
                holders += 1
            written += 1
            if i + 1 < len(pool):
                time.sleep(CALL_INTERVAL_S)
        conn.commit()
    res = {
        "pool_n": len(pool),
        "codes_written": written,
        "holder_rows": holders,
        "codes_empty": empty,
        "failed_n": len(failed),
        "failed": failed[:20],
    }
    logger.info(f"tushare_pledge_holder · {res}")
    return res


@scheduled_job(
    trigger="cron",
    operation="tushare_pledge_holder",
    trading_day_only=True,
    hour=17,
    minute=35,
    day_of_week="mon-fri",
)
def job_tushare_pledge_holder() -> dict[str, Any]:
    """每交易日 17:35 · 研究面控股股东 / 大股东持股口径质押比(红旗 20:05 第二腿的数据面)."""
    return run_pledge_holder()
