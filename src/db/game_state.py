"""博弈状态表访问层(DEC-261 · 批 3 · 0280)—— `stock_game_state_daily` / `market_game_state_daily` / `hot_keywords_daily`

写方只有 `src/fetch/game_state.py`(19:54 市场级 · 19:57 票级)与 `src/fetch/hot_keywords.py`(19:52);
读方:证据包 F0 行 / 首屏(`evidence_pack_render`)· MCP `query_game_state` / `query_market_game_state`(`query_intraday`)·
`regime_context`(国家队格)· 分层胜率写侧(两维)。
纯 SQL · 空表返 [] / None · DB 错传播(MCP wrap ToolError)。
"""

from __future__ import annotations

import datetime as _dt
import decimal as _decimal
import json
from typing import Any, cast

from src.db.pool import db_session

STOCK_COLS: tuple[str, ...] = (
    "trade_date",
    "code",
    "universe_src",
    "eff_float_shares",
    "eff_float_basis",
    "locked_shares",
    "locked_detail",
    "eff_turnover_pct",
    "strong_cost_mid",
    "strong_cost_lo",
    "strong_cost_hi",
    "strong_cost_sources",
    "px_vs_strong_cost_pct",
    # ── 筹码均价带(0322 · 用户 2026-10-30 拍板从强手带拆出)──
    "chip_cost_mid",
    "chip_cost_lo",
    "chip_cost_hi",
    "px_vs_chip_cost_pct",
    "buyer_20d",
    "seller_20d",
    "identity_net_yuan",
    "passive_flow_yuan",
    "passive_flow_20d_yuan",
    "passive_flow_basis",
    "retail_absorb_score",
    "retail_absorb_parts",
    # ── 第二批列(0281 · DEC-261 批 3 后半 · 2026-10-02)──
    "quant_participation",
    "quant_parts",
    "overhead_chip_pct_5",
    "overhead_chip_pct_10",
    "below_chip_pct_5",
    "pullback_support",
    "pullback_support_kind",
    "pullback_support_parts",
    "margin_liq_price",
    "supply_calendar_30d_pct",
    "supply_calendar_parts",
    "distribute_sig",
    "accumulate_sig",
    "sig_basis",
    # ── 批 4 五列(0282 · DEC-262 C5 ① / C7 / C8)──
    "eff_turnover_pctile_60d",
    "retail_absorb_pctile_60d",
    "margin_buy_share",
    "margin_buy_share_pctile_60d",
    "retail_absorb_delta",
    # ── 批 6 E2(0283 · DEC-263)· 卖方覆盖阶段 / 停更率 / 机构关注度 / 大宗机构接盘 ──
    "sellside_cov_90d",
    "sellside_cov_30d_delta",
    "sellside_first_org",
    "sellside_first_tier",
    "sellside_stage",
    "sellside_stale_ratio",
    "sellside_parts",
    "survey_orgs_90d",
    "survey_orgs_30d_delta",
    "survey_type_mix",
    "inst_attention_stage",
    "block_inst_takeover_20d_yuan",
    "as_of",
    "scale",
    "computed_at",
)
_JSON_COLS = frozenset(
    {
        "locked_detail",
        "strong_cost_sources",
        "identity_net_yuan",
        "retail_absorb_parts",
        "quant_parts",
        "pullback_support_parts",
        "supply_calendar_parts",
        "sig_basis",
        "sellside_parts",
        "survey_type_mix",
        "as_of",
        "scale",
        "label_basis",
    }
)

MARKET_COLS: tuple[str, ...] = (
    "trade_date",
    "eff_turnover_pct",
    "eff_turnover_pctile_60d",
    "margin_delta5_pct",
    "lhb_hot_minus_inst_ratio",
    "block_inst_take_ratio",
    "passive_broad_yuan",
    "passive_sector_yuan",
    "top1_cluster_concentration",
    "nt_flow_yuan",
    "nt_return",
    "im_basis_annualized_pct",
    "ic_basis_annualized_pct",
    "regime_label",
    "label_basis",
    "as_of",
    "computed_at",
)


def _ser(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in row.items():
        if isinstance(v, (_dt.datetime, _dt.date)):
            out[k] = v.isoformat()
        elif isinstance(v, _decimal.Decimal):
            out[k] = float(v)
        else:
            out[k] = v
    return out


def _jsonb(v: Any) -> str | None:
    return json.dumps(v, ensure_ascii=False, default=str) if v is not None else None


# ────────────────────────────── 写 ──────────────────────────────


def upsert_stock_states(rows: list[dict[str, Any]]) -> int:
    """bulk upsert 票级行 · ON CONFLICT (trade_date, code) 全列覆盖(同日重跑幂等)."""
    if not rows:
        return 0
    cols = [c for c in STOCK_COLS if c != "computed_at"]
    sql = (
        f"INSERT INTO stock_game_state_daily ({', '.join(cols)}, computed_at) VALUES ("
        + ", ".join(f"%({c})s" for c in cols)
        + ", now()) ON CONFLICT (trade_date, code) DO UPDATE SET "
        + ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c not in ("trade_date", "code"))
        + ", computed_at = now()"
    )
    n = 0
    with db_session() as conn:
        for r in rows:
            params = {c: (_jsonb(r.get(c)) if c in _JSON_COLS else r.get(c)) for c in cols}
            conn.execute(sql, params)
            n += 1
        conn.commit()
    return n


def upsert_market_state(row: dict[str, Any]) -> int:
    cols = [c for c in MARKET_COLS if c != "computed_at"]
    sql = (
        f"INSERT INTO market_game_state_daily ({', '.join(cols)}, computed_at) VALUES ("
        + ", ".join(f"%({c})s" for c in cols)
        + ", now()) ON CONFLICT (trade_date) DO UPDATE SET "
        + ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c != "trade_date")
        + ", computed_at = now()"
    )
    params = {c: (_jsonb(row.get(c)) if c in _JSON_COLS else row.get(c)) for c in cols}
    with db_session() as conn:
        conn.execute(sql, params)
        conn.commit()
    return 1


def upsert_hot_keywords(rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    sql = (
        "INSERT INTO hot_keywords_daily (trade_date, code, concept_code, concept_name, hot, snapshot_ts, source_vendor) "
        "VALUES (%(trade_date)s, %(code)s, %(concept_code)s, %(concept_name)s, %(hot)s, %(snapshot_ts)s, %(source_vendor)s) "
        "ON CONFLICT (trade_date, code, concept_code) DO UPDATE SET concept_name = EXCLUDED.concept_name, hot = EXCLUDED.hot, "
        "snapshot_ts = EXCLUDED.snapshot_ts, source_vendor = EXCLUDED.source_vendor"
    )
    n = 0
    with db_session() as conn:
        for r in rows:
            conn.execute(
                sql,
                {
                    **{
                        "source_vendor": "akshare_em",
                        "snapshot_ts": None,
                        "concept_name": None,
                        "hot": None,
                    },
                    **r,
                },
            )
            n += 1
        conn.commit()
    return n


# ────────────────────────────── 读 ──────────────────────────────


def query_stock_states(
    *,
    trade_date: _dt.date | None = None,
    codes: list[str] | None = None,
    limit: int = 400,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """票级行 · trade_date=None → 最新一天 · codes 过滤可选 · 分页."""
    where = ["trade_date = COALESCE(%(d)s, (SELECT MAX(trade_date) FROM stock_game_state_daily))"]
    params: dict[str, Any] = {
        "d": trade_date,
        "lim": max(1, min(int(limit), 2000)),
        "off": max(0, int(offset)),
    }
    if codes:
        where.append("code = ANY(%(codes)s)")
        params["codes"] = [str(c)[:6] for c in codes]
    sql = (
        f"SELECT {', '.join(STOCK_COLS)} FROM stock_game_state_daily WHERE {' AND '.join(where)} "
        "ORDER BY code LIMIT %(lim)s OFFSET %(off)s"
    )
    with db_session() as conn, conn.execute(sql, params) as cur:
        return [_ser(cast(dict, r)) for r in cur.fetchall()]


def stock_state_map(trade_date: _dt.date, codes: list[str]) -> dict[str, dict[str, Any]]:
    """{code: 行}(给渲染器 / 分层写侧批量用)· 没有行的码不在 dict 里."""
    if not codes:
        return {}
    sql = f"SELECT {', '.join(STOCK_COLS)} FROM stock_game_state_daily WHERE trade_date = %s AND code = ANY(%s)"
    with db_session() as conn, conn.execute(sql, (trade_date, [str(c)[:6] for c in codes])) as cur:
        return {str(r["code"]): _ser(cast(dict, r)) for r in cur.fetchall()}


def lookback_floor(as_of: _dt.date, max_back_days: int) -> _dt.date:
    """回看下沿(长假不漏)· 实现已搬到 `src.calendar.trade_calendar.lookback_floor`(全仓单一写法 · 2026-10-09)."""
    from src.calendar.trade_calendar import lookback_floor as _lf

    return _lf(as_of, max_back_days)


def stock_state_map_leq(
    as_of: _dt.date, codes: list[str], *, max_back_days: int = 5
) -> dict[str, dict[str, Any]]:
    """{code: ≤ as_of 最近一行}(回看下沿见 `lookback_floor` · 跨长假按交易日放宽 · 读方缺位印「—」不猜 · DEC-262 批 4 读方共用)."""
    if not codes:
        return {}
    sql = (
        f"SELECT DISTINCT ON (code) {', '.join(STOCK_COLS)} FROM stock_game_state_daily "
        "WHERE code = ANY(%s) AND trade_date <= %s AND trade_date >= %s ORDER BY code, trade_date DESC"
    )
    lo = lookback_floor(as_of, max_back_days)
    with db_session() as conn, conn.execute(sql, ([str(c)[:6] for c in codes], as_of, lo)) as cur:
        return {str(r["code"]): _ser(cast(dict, r)) for r in cur.fetchall()}


def stock_state_history_map(
    pairs: list[tuple[_dt.date, str]],
) -> dict[tuple[str, str], dict[str, Any]]:
    """{(iso_date, code): 行} · 给分层胜率写侧按(决策日, 码)取「买前状态」· 取 ≤ 决策日的最近一行."""
    if not pairs:
        return {}
    codes = sorted({c for _d, c in pairs})
    lo = min(d for d, _c in pairs) - _dt.timedelta(days=10)
    hi = max(d for d, _c in pairs)
    sql = (
        "SELECT trade_date, code, eff_turnover_pct, buyer_20d, seller_20d, retail_absorb_score, px_vs_strong_cost_pct, "
        "distribute_sig, accumulate_sig, overhead_chip_pct_5 "
        "FROM stock_game_state_daily WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s ORDER BY code, trade_date"
    )
    by_code: dict[str, list[dict[str, Any]]] = {}
    with db_session() as conn, conn.execute(sql, (codes, lo, hi)) as cur:
        for r in cur.fetchall():
            by_code.setdefault(str(r["code"]), []).append(_ser(cast(dict, r)))
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for d, c in pairs:
        rows = by_code.get(c) or []
        best = None
        for r in rows:
            if r["trade_date"] <= d.isoformat():
                best = r
        if best is not None:
            out[(d.isoformat(), c)] = best
    return out


def query_market_states(*, days: int = 30) -> list[dict[str, Any]]:
    sql = f"SELECT {', '.join(MARKET_COLS)} FROM market_game_state_daily ORDER BY trade_date DESC LIMIT %s"
    with db_session() as conn, conn.execute(sql, (max(1, min(int(days), 400)),)) as cur:
        return [_ser(cast(dict, r)) for r in cur.fetchall()]


def latest_market_state(as_of: _dt.date | None = None) -> dict[str, Any] | None:
    """≤ as_of 的最近一行(as_of=None 取最新)."""
    sql = f"SELECT {', '.join(MARKET_COLS)} FROM market_game_state_daily WHERE trade_date <= COALESCE(%s, trade_date) ORDER BY trade_date DESC LIMIT 1"
    with db_session() as conn, conn.execute(sql, (as_of,)) as cur:
        r = cur.fetchone()
        return _ser(cast(dict, r)) if r else None




def hot_keyword_heat(trade_date: _dt.date, codes: list[str]) -> dict[str, float]:
    """{code: Σ热度}(当日)· 无行的码不在 dict 里."""
    if not codes:
        return {}
    sql = "SELECT code, SUM(hot) AS heat FROM hot_keywords_daily WHERE trade_date = %s AND code = ANY(%s) GROUP BY code"
    with db_session() as conn, conn.execute(sql, (trade_date, codes)) as cur:
        return {str(r["code"]): float(r["heat"] or 0) for r in cur.fetchall()}


__all__ = [
    "MARKET_COLS",
    "STOCK_COLS",
    "hot_keyword_heat",
    "latest_market_state",
    "query_market_states",
    "query_stock_states",
    "stock_state_history_map",
    "stock_state_map",
    "upsert_hot_keywords",
    "upsert_market_state",
    "upsert_stock_states",
]
