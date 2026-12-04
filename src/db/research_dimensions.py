"""研究类任务的只读读口(DEC-252 · 2026-09-27)· 轮动雷达 · 第 6 批新维度 · 通达信板块横截面

## 为什么有这个模块

2026-09-27 周日产业链正研(ICR)按规程只靠 MCP 取数,而三类读数**在库里、却没有 MCP 读口**:

| 读数 | 表 | 此前唯一读方 | ICR 实况 |
|---|---|---|---|
| 轮动雷达四态 / streak / 翻转 / z 分位 / 20 日净额 / 规模档 | `sector_state_daily` | 证据包「方向信号页」(按 active 方向组织) | spec §1 0a 主读源,而 0a 去锚定纪律禁读方向页 ⇒ **结构上读不到**(`#764` · 表里有数,缺的是读口) |
| L2 毛额 / 通达信强弱攻击波 / 交易所异动 / tushare 筹码 / 技术因子 / 东财资金流 / 定增 / 游资四年史 | 第 6 批 W3 / W5 / W7 各表 | 证据包 / 红旗 advisory / 日报 / 做T 卡 | 16 路子代理**零触及**(`#766`)—— 包是 09-24 建的,新表 09-26 才上 |
| 通达信板块横截面(涨停家数 / 连涨 / 大单净买 / 多周期涨幅) | `tdx_board_daily` + `tdx_board_index` | 证据包市场主线页页尾旁证 | 研判场主攻方向 / R6 表此前没有这把尺的读口 |

⇒ 三个读口,全部**不带方向锚**(0a 可用)、全部**只读**、全部带 `source_vendor` 与数据日。
口径与阈值不在这里复制:雷达语义 → `src/fetch/sector_state.py` 文件头(DEC-204);各表列定义 → migration COMMENT;
列人话名 / 单位 → `config/data_dictionary.yaml`。

L6:DB 错传播(reader 不裸返 [] · MCP tool 包 ToolError)。
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

from src.db.pool import db_session

__all__ = [
    "STOCK_DIMENSIONS",
    "query_sector_radar",
    "query_stock_dimensions",
    "query_tdx_board",
]


def _ser(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def _row(r: Any) -> dict[str, Any]:
    return {k: _ser(v) for k, v in dict(r).items()}


# ── 1 · 轮动雷达(无方向锚)──────────────────────────────────────────

_RADAR_ORDER = {
    "z_pctile": "(metrics->>'z_pctile_today')::float8 DESC NULLS LAST",
    "win20_net": "(metrics->>'win20_net_yi')::float8 DESC NULLS LAST",
    "win20_net_asc": "(metrics->>'win20_net_yi')::float8 ASC NULLS LAST",
    "streak": "streak_days DESC",
}
_RADAR_STATES = ("ignite", "inflow", "narrowing", "quiet", "outflow")


def query_sector_radar(
    *,
    trade_date: Any = None,
    sector_type: str | None = None,
    states: list[str] | None = None,
    flipped_only: bool = False,
    names: list[str] | None = None,
    order_by: str = "z_pctile",
    limit: int = 60,
) -> list[dict[str, Any]]:
    """≤ trade_date 最近一份 **eod** 雷达行(不带任何方向锚 · 0a 无锚扫的主读源).

    每行:trade_date / sector_type / sector_name / state / streak_days / flipped / prev_state /
    z / z_pctile_today / win20_net_yi / flow_scale_tier / limit_up_count / ladder_days / breadth /
    flow_vendor(`dc_sum` = 当日板块行是东财成分求和 · DEC-252)· 数据日 `trade_date` 与请求日不同 = 沿用上一 eod。
    """
    if sector_type not in (None, "industry", "concept"):
        raise ValueError(f"sector_type 必须 industry / concept / None · got {sector_type!r}")
    if order_by not in _RADAR_ORDER:
        raise ValueError(f"order_by 必须 {sorted(_RADAR_ORDER)} · got {order_by!r}")
    bad = [s for s in (states or []) if s not in _RADAR_STATES]
    if bad:
        raise ValueError(f"states 只能取 {_RADAR_STATES} · got {bad}")
    limit = max(1, min(int(limit), 800))
    where = [
        "data_time_point = 'eod'",
        "trade_date = (SELECT max(trade_date) FROM sector_state_daily "
        "WHERE data_time_point = 'eod' AND trade_date <= COALESCE(%(d)s::date, CURRENT_DATE))",
    ]
    params: dict[str, Any] = {"d": trade_date, "limit": limit}
    if sector_type:
        where.append("sector_type = %(t)s")
        params["t"] = sector_type
    if states:
        where.append("state = ANY(%(st)s)")
        params["st"] = list(states)
    if flipped_only:
        where.append("flipped")
    if names:
        where.append("sector_name = ANY(%(nm)s)")
        params["nm"] = list(names)
    sql = (
        "SELECT trade_date, sector_type, sector_name, state, streak_days, flipped, prev_state, metrics "
        f"FROM sector_state_daily WHERE {' AND '.join(where)} "  # noqa: S608 · 子句全是常量
        f"ORDER BY {_RADAR_ORDER[order_by]} LIMIT %(limit)s"
    )
    with db_session() as conn:
        rows = conn.execute(sql, params).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        m = d.pop("metrics") or {}
        if isinstance(m, str):
            m = json.loads(m)
        rec = {k: _ser(v) for k, v in d.items()}
        for k in (
            "z",
            "z_pctile_today",
            "win20_net_yi",
            "flow_scale_tier",
            "limit_up_count",
            "ladder_days",
            "breadth",
            "flow_vendor",
        ):
            rec[k] = m.get(k)
        rec["flow_vendor"] = rec["flow_vendor"] or "ifind"
        out.append(rec)
    return out


# ── 2 · 个股第 6 批新维度(W3 / W5 / W7 · W2 东财资金流)─────────────────

#: dim → (表, 列, 说明)· 列按「研究会用得上」挑,不全量吐(技术因子 40 列只取风险读数三件 + 趋势几件)
STOCK_DIMENSIONS: dict[str, tuple[str, str, str]] = {
    "l2_flow": (
        "moneyflow_l2_daily",
        "trade_date, code, buy_elg_amount, sell_elg_amount, buy_lg_amount, sell_lg_amount, "
        "buy_md_amount, sell_md_amount, buy_sm_amount, sell_sm_amount, net_mf_amount, source_vendor",
        "沪深 L2 四档买卖**毛额**(元 · tushare moneyflow · 模型量)· 对倒比 = min(特大买, 特大卖) ÷ max · 特大卖>买连续天数由读方现算",
    ),
    "tdx": (
        "tdx_stock_daily",
        "trade_date, code, close, pct_change, vol_ratio, turnover_pct, inner_vol_lots, outer_vol_lots, "
        "strength, activity, attack, avg_turnover, source_vendor",
        "通达信 bak_daily:外 / 内盘(手)· 强弱度 · 活跃度 · 攻击波",
    ),
    "exchange_alert": (
        "exchange_alert_daily",
        "trade_date, code, kind, name, reason, period, period_end, alert_type, source_vendor",
        "交易所异动 / 严重异动 / 重点监控(stk_shock / stk_high_shock / stk_alert)",
    ),
    "chip_ts": (
        "chip_cost_tushare_daily",
        "trade_date, code, cost_5pct, cost_15pct, cost_50pct, cost_85pct, cost_95pct, weight_avg, "
        "winner_rate, his_low, his_high, source_vendor",
        "筹码分位(tushare cyq_perf · 模型量 · 2026-11-06 起全系统唯一筹码表 · 与 query_chip_distribution 同表)",
    ),
    "tech": (
        "tech_factor_daily",
        "trade_date, code, close, pct_chg, rsi_6, rsi_24, mtm, brar_ar, brar_br, bias1, cci, "
        "dmi_adx, macd, kdj_j, mfi, updays, downdays, topdays, lowdays, source_vendor",
        "stk_factor_pro 不复权技术因子(RSI24 / MTM / BRAR-AR = W7 追高读数三件 · 只印不减分 · DEC-289 P6)",
    ),
    "flow_dc": (
        "capital_flow_dc_daily",
        "trade_date, code, main_net_inflow, main_net_inflow_pct, super_large_net_inflow, "
        "large_net_inflow, medium_net_inflow, small_net_inflow, change_pct, source_vendor",
        "东财口径个股主力资金流(元 · W2 独立量 · iFinD 断供日的当日读数)",
    ),
    "seasoned": (
        "seasoned_offering",
        "ann_date AS trade_date, code, fo_type, cur_stage, fo_price_low, fo_price_high, fo_price_act, "
        "fo_raise_total, fo_investor, new_share_list_dt, source_vendor",
        "定增(stk_seasoned · 发行价锚 · 按公告日)",
    ),
    "hot_money_ts": (
        "hot_money_detail_ts",
        "trade_date, code, hm_name, buy_amount, sell_amount, net_amount, hm_orgs, source_vendor",
        "tushare hm_detail 游资明细(2023-01 起四年史 · 与 iFinD 派系表独立 · 金额是派系表口径〔没有榜别列 · "
        "可能是三日累计额〕:只作量级 / 方向参考,净额以龙虎榜明细 `query_lhb_inst_detail` 为准 · 台账 #1250)",
    ),
}
_DATE_COL = {"seasoned": "ann_date"}


def query_stock_dimensions(
    stock_codes: list[str],
    *,
    dims: list[str] | None = None,
    days_back: int = 10,
) -> dict[str, Any]:
    """逐票逐维最近 `days_back` 个有行交易日(锚各表最新数据日)· `{code: {dim: [rows DESC]}}` + `_meta`.

    定增按公告日回看 365 天(不按交易日)· 空 list = 该票该维窗内无行(非故障)。
    """
    codes = [c for c in dict.fromkeys(stock_codes or []) if c]
    if not codes:
        raise ValueError("stock_codes 至少 1 只")
    if len(codes) > 30:
        raise ValueError("stock_codes 至多 30 只(返回体上限)")
    bad = [c for c in codes if len(c) != 6 or not c.isdigit()]
    if bad:
        raise ValueError(f"stock_codes 必须 6 位数字 · got {bad}")
    want = list(dims or STOCK_DIMENSIONS)
    unknown = [d for d in want if d not in STOCK_DIMENSIONS]
    if unknown:
        raise ValueError(f"dims 只能取 {sorted(STOCK_DIMENSIONS)} · got {unknown}")
    n = max(1, min(int(days_back), 60))
    out: dict[str, Any] = {c: {} for c in codes}
    meta: dict[str, Any] = {"days_back_trading": n, "dims": {}}
    with db_session() as conn:
        for dim in want:
            table, cols, note = STOCK_DIMENSIONS[dim]
            dcol = _DATE_COL.get(dim, "trade_date")
            if dim == "seasoned":
                cutoff_sql = "CURRENT_DATE - 365"
                latest = None
            else:
                r = conn.execute(
                    f"SELECT min(d) AS c, max(d) AS m FROM (SELECT DISTINCT {dcol} AS d FROM {table} "  # noqa: S608
                    f"ORDER BY {dcol} DESC LIMIT %(n)s) x",
                    {"n": n},
                ).fetchone()
                rd = dict(r) if r is not None else {}
                if rd.get("c") is None:
                    meta["dims"][dim] = {"table": table, "note": note, "latest": None}
                    for c in codes:
                        out[c][dim] = []
                    continue
                cutoff_sql = "%(cutoff)s"
                latest = rd.get("m")
            rows = conn.execute(
                f"SELECT {cols} FROM {table} WHERE code = ANY(%(codes)s) "  # noqa: S608 · 常量表 / 列
                f"AND {dcol} >= {cutoff_sql} ORDER BY code, {dcol} DESC",
                {"codes": codes, "cutoff": rd.get("c") if dim != "seasoned" else None},
            ).fetchall()
            for c in codes:
                out[c][dim] = []
            for rr in rows:
                rec = _row(rr)
                out[rec["code"]][dim].append(rec)
            meta["dims"][dim] = {"table": table, "note": note, "latest": _ser(latest)}
    out["_meta"] = meta
    return out


# ── 3 · 通达信板块横截面 ────────────────────────────────────────────

#: 排序白名单 · 返回行里的每个 ret_* 列都可排(2026-10-04 `#811` F03:全链演练子代理传 `ret_10d` 被拒 ——
#: 该列在返回行里、却不在白名单里,模型自然会以为能排)· MCP 读口的 `Literal` 由测试钉住与本表键集一致
_TDX_ORDER = {
    "pct_change": "b.pct_change DESC NULLS LAST",
    "limit_up_num": "b.limit_up_num DESC NULLS LAST, b.pct_change DESC NULLS LAST",
    "bm_net": "b.bm_net DESC NULLS LAST",
    "ret_3d": "b.ret_3d DESC NULLS LAST",
    "ret_5d": "b.ret_5d DESC NULLS LAST",
    "ret_10d": "b.ret_10d DESC NULLS LAST",
    "ret_20d": "b.ret_20d DESC NULLS LAST",
    "ret_60d": "b.ret_60d DESC NULLS LAST",
    "lu_days": "b.lu_days DESC NULLS LAST",
}


def query_tdx_board(
    *,
    trade_date: Any = None,
    names: list[str] | None = None,
    order_by: str = "limit_up_num",
    limit: int = 40,
) -> list[dict[str, Any]]:
    """≤ trade_date 最近一个有行交易日的通达信板块横截面(第二套板块刻度 · 只作旁证,不进簇判据)."""
    if order_by not in _TDX_ORDER:
        raise ValueError(f"order_by 必须 {sorted(_TDX_ORDER)} · got {order_by!r}")
    limit = max(1, min(int(limit), 300))
    where = [
        "b.trade_date = (SELECT max(trade_date) FROM tdx_board_daily "
        "WHERE trade_date <= COALESCE(%(d)s::date, CURRENT_DATE))"
    ]
    params: dict[str, Any] = {"d": trade_date, "limit": limit}
    if names:
        where.append("i.name = ANY(%(nm)s)")
        params["nm"] = list(names)
    sql = (
        "SELECT b.trade_date, b.board_code, i.name, i.idx_type, i.idx_count, b.close, b.pct_change, "
        "b.up_num, b.down_num, b.limit_up_num, b.limit_down_num, b.lu_days, b.ret_3d, b.ret_5d, "
        "b.ret_10d, b.ret_20d, b.ret_60d, b.vol_ratio, b.turnover_rate, b.bm_buy_net, b.bm_net, "
        "b.bm_ratio, b.pe, b.pb, b.float_mv, b.source_vendor "
        "FROM tdx_board_daily b LEFT JOIN LATERAL ("
        " SELECT name, idx_type, idx_count FROM tdx_board_index x WHERE x.board_code = b.board_code "
        " ORDER BY x.trade_date DESC LIMIT 1) i ON true "
        f"WHERE {' AND '.join(where)} ORDER BY {_TDX_ORDER[order_by]} LIMIT %(limit)s"  # noqa: S608
    )
    with db_session() as conn:
        return [_row(r) for r in conn.execute(sql, params).fetchall()]
