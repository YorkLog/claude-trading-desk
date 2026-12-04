"""钱的结构读数(设计稿 2026-11-01 B3 · B4 · B5 · 0-LLM · 只印不拦)

市场段的一行「钱的结构」+ 两条条件读数(恐慌格 · 高隐波)。读方 = 证据包市场段(庭 · 研判场 · 持仓法庭)与作战台开场。
**不进任何闸、不动档位。** 判断归庭:可以写进 `gear_reasons`,也可以不理。

每类钱是谁(`docs/audits/DESIGN-2026-11-01-money-structure-and-gates.md` §2):
大盘宽基跌了才买(托底与配置)· 成长宽基当天跌就申购(抄底盘)· 行业 ETF 涨起来才进(追涨)· 融资是慢变量且 T+1 才到。
恐慌格判的是全市场,所以量全市场自己的读数(铁律 51):中证 1000 当日跌幅 + IM 隐波跳升。
"""

from __future__ import annotations

import datetime as _dt
from typing import Any

from src.core.etf_index_map import index_code_of, national_team_codes
from src.core.logging import get_logger
from src.fetch.game_state import _etf_shares_series, _flow_from_series

logger = get_logger("fetch")

#: 恐慌格:中证 1000 当日跌幅 ≤ 此(%)∧ IM 隐波日变化 z ≥ `PANIC_IV_CHG_Z_MIN`
#: 来源:2024-01 ~ 2026-10 同形 24 天,次日宽基反抽而涨停股 3 天偏弱;只跌不跳隐波的 48 天没有这个形状(research4 / 5)
PANIC_INDEX_DROP_PCT = -2.0
PANIC_IV_CHG_Z_MIN = 1.5
#: 高隐波提示:IM 隐波水平 z ≥ 此 ⇒ 明日振幅约为 ATR20 的 1.16 倍,1 倍止损破位率约 42%(常态 28%)
HIGH_IV_Z_MIN = 2.0
#: 被算成成长宽基的指数(当天跌就申购的那批钱)
GROWTH_INDEX = frozenset({"399006.SZ", "399673.SZ", "000688.SH", "000698.SH", "931643.CSI"})
_GROWTH_WINDOW = 3
_FLOW_WINDOW = 5


def _yi(x: float | None) -> str:
    return f"{x / 1e8:+.0f}亿" if x is not None else "—"


#: 深市估算:回归窗 · 样本下限 · 相关下限(低于就只报沪市事实 · 现查 @2026-11-01 近 250 日相关 0.90 斜率 0.93)
MARGIN_EST_WINDOW = 250
MARGIN_EST_MIN_N = 60
MARGIN_EST_MIN_CORR = 0.7


def etf_flow_buckets(conn: Any, td: _dt.date) -> dict[str, Any]:
    """ETF 近几日净申赎分层(元)· 与市场格同一条序列(`_etf_shares_series`).

    量的是份额变化 × 净值,不混涨跌;份额看不出是谁买的。
    """
    rows = conn.execute(
        "SELECT fund_code, fund_name, fund_type FROM etf_fund_daily WHERE snapshot_date = "
        "(SELECT max(snapshot_date) FROM etf_fund_daily WHERE snapshot_date <= %s)",
        (td,),
    ).fetchall()
    meta = {str(r["fund_code"]): (r["fund_name"], r["fund_type"]) for r in rows}
    series = _etf_shares_series(conn, sorted(meta), td - _dt.timedelta(days=20), td)
    nt_codes = set(national_team_codes())
    out = {"nt": 0.0, "other_broad": 0.0, "growth": 0.0, "sector": 0.0, "cross": 0.0}
    as_of: _dt.date | None = None
    for fc, s in series.items():
        ei = index_code_of(fc, meta[fc][0], meta[fc][1])
        f5 = _flow_from_series(s, _FLOW_WINDOW)
        if f5 is None:
            continue
        as_of = max(as_of or s[-1][0], s[-1][0])
        if fc in nt_codes:
            out["nt"] += f5
        elif ei.category == "broad":
            if ei.index_code in GROWTH_INDEX:
                out["growth"] += _flow_from_series(s, _GROWTH_WINDOW) or 0.0
            else:
                out["other_broad"] += f5
        elif ei.category == "sector":
            out["sector"] += f5
        elif ei.category == "cross_border":
            out["cross"] += f5
    return {**out, "as_of": as_of, "has_data": bool(series)}


def margin_delta_pct(conn: Any, td: _dt.date, n: int = 5) -> tuple[float | None, _dt.date | None]:
    """两市融资余额 n 日变化 %(沪深都到的日子才算)."""
    rows = conn.execute(
        "SELECT trade_date, sum(rzye)::float8 AS rz FROM margin_summary_daily WHERE trade_date <= %s "
        "GROUP BY 1 HAVING bool_or(exchange_id='SSE') AND bool_or(exchange_id='SZSE') "
        "ORDER BY 1 DESC LIMIT %s",
        (td, n + 1),
    ).fetchall()
    if len(rows) <= n or not rows[n]["rz"]:
        return None, rows[0]["trade_date"] if rows else None
    return round((rows[0]["rz"] / rows[n]["rz"] - 1) * 100, 2), rows[0]["trade_date"]


def margin_half_estimate(dsh_yi: float, slope: float | None, corr: float | None, n: int) -> str:
    """沪市已到、深市未发那一段的读数句(纯函数)· 样本不够或相关太低就不估,只报沪市事实."""
    head = f"沪市融资当日 {dsh_yi:+.0f} 亿"
    if slope is None or corr is None or n < MARGIN_EST_MIN_N or corr < MARGIN_EST_MIN_CORR:
        return f"{head}(深市未发)"
    return f"{head}(深市未发 · 近 {n} 日两市日变化相关 {corr:.2f} ⇒ 估深市约 {dsh_yi * slope:+.0f} 亿 · 估算不是事实)"


def margin_half_line(conn: Any, td: _dt.date) -> tuple[str, _dt.date] | None:
    """沪市比深市先发(沪市 T+1 07:40 · 周五的周日就有,深市要到下个交易日):先到的不丢.

    两所都到时返 None(「融资 5 日」已是全市场读数)。斜率与相关现算,不写死。
    """
    last = conn.execute(
        "SELECT trade_date, bool_or(exchange_id = 'SZSE') AS sz FROM margin_summary_daily "
        "WHERE trade_date <= %s GROUP BY 1 ORDER BY 1 DESC LIMIT 1",
        (td,),
    ).fetchone()
    if not last or last["sz"]:
        return None
    rows = conn.execute(
        "SELECT rzye::float8 AS rz FROM margin_summary_daily WHERE exchange_id = 'SSE' AND trade_date <= %s "
        "ORDER BY trade_date DESC LIMIT 2",
        (last["trade_date"],),
    ).fetchall()
    if len(rows) < 2:
        return None
    reg = conn.execute(
        """
        WITH s AS (
          SELECT trade_date, sum(rzye) FILTER (WHERE exchange_id = 'SSE')::float8 AS sh,
                 sum(rzye) FILTER (WHERE exchange_id = 'SZSE')::float8 AS sz
          FROM margin_summary_daily WHERE trade_date < %s GROUP BY 1
        ), d AS (
          SELECT trade_date, sh - lag(sh) OVER (ORDER BY trade_date) AS dsh,
                 sz - lag(sz) OVER (ORDER BY trade_date) AS dsz FROM s
        ), f AS (
          SELECT dsh, dsz FROM d WHERE dsh IS NOT NULL AND dsz IS NOT NULL
          ORDER BY trade_date DESC LIMIT %s
        )
        SELECT regr_slope(dsz, dsh) AS slope, corr(dsh, dsz) AS c, count(*) AS n FROM f
        """,
        (last["trade_date"], MARGIN_EST_WINDOW),
    ).fetchone()
    dsh_yi = (rows[0]["rz"] - rows[1]["rz"]) / 1e8
    return (
        margin_half_estimate(
            dsh_yi, reg and reg["slope"], reg and reg["c"], int(reg["n"]) if reg else 0
        ),
        last["trade_date"],
    )


def index_cells(conn: Any, td: _dt.date) -> dict[str, float | None]:
    """中证 1000 当日涨跌 · 距 60 日高 · 300 减 1000 五日差."""
    k = conn.execute(
        "SELECT trade_date, close::float8 AS c FROM benchmark_quotes WHERE code = '000852' AND trade_date <= %s "
        "ORDER BY trade_date DESC LIMIT 60",
        (td,),
    ).fetchall()
    h = conn.execute(
        "SELECT close::float8 AS c FROM benchmark_quotes WHERE code = '000300' AND trade_date <= %s "
        "ORDER BY trade_date DESC LIMIT 6",
        (td,),
    ).fetchall()
    out: dict[str, float | None] = {"ret_1000": None, "dd60": None, "gap_300_1000": None}
    # 当日行没到不拿前一天的跌幅顶(否则昨天的跌配今天的隐波会误判恐慌格)
    if len(k) >= 2 and k[1]["c"] and k[0]["trade_date"] == td:
        out["ret_1000"] = round((k[0]["c"] / k[1]["c"] - 1) * 100, 2)
    if len(k) >= 40:
        out["dd60"] = round((k[0]["c"] / max(x["c"] for x in k) - 1) * 100, 1)
    if len(h) >= 6 and len(k) >= 6 and h[5]["c"] and k[5]["c"]:
        out["gap_300_1000"] = round(((h[0]["c"] / h[5]["c"]) - (k[0]["c"] / k[5]["c"])) * 100, 1)
    return out


def iv_cells(conn: Any, td: _dt.date) -> dict[str, Any]:
    """IM 近月平值隐波 · 只认当日行(读不到当日 ⇒ 恐慌格不成立,不拿旧值顶)."""
    r = conn.execute(
        "SELECT trade_date, iv_atm, iv_z, iv_chg_z FROM index_option_iv_daily WHERE variety = 'IM' AND trade_date <= %s "
        "ORDER BY trade_date DESC LIMIT 1",
        (td,),
    ).fetchone()
    return dict(r) if r else {"trade_date": None, "iv_atm": None, "iv_z": None, "iv_chg_z": None}


def gear_flips(conn: Any, td: _dt.date, n: int = 10) -> int | None:
    """近 n 个交易日机器档翻了几次(档来回翻 = 读数贴着线)· 🔴 全盘复盘 12-03 续做:这是拿信号做统计 ⇒ 读最新重算版(B 类读口)."""
    from src.db.env_gear_store import recomputed_recent

    rows = recomputed_recent(conn, td, n)
    if len(rows) < 2:
        return None
    g = [r["machine_gear"] for r in rows]
    return sum(1 for a, b in zip(g, g[1:], strict=False) if a != b)


#: 恐慌格两个门槛的滚动键(派工单 E2-4 · `rolling_thresholds.REGISTRY` · 缺省 = 上面两个常量)
PANIC_KEYS: dict[str, str] = {
    "index_drop_pct": "panic_grid.index_drop_pct",
    "iv_chg_z_min": "panic_grid.iv_chg_z_min",
}


# rule:meta.rolling_thresholds
def panic_thresholds(conn: Any, as_of: Any) -> dict[str, Any]:
    """恐慌格两个门槛此刻的值(读 calc_date < 那天的那一行 · 读不到 ⇒ 两个常量)⇒ {index_drop_pct, iv_chg_z_min, basis{…}, source}."""
    from src.analytics.rolling_thresholds import basis_zh, current_with_basis

    defaults = {"index_drop_pct": PANIC_INDEX_DROP_PCT, "iv_chg_z_min": PANIC_IV_CHG_Z_MIN}
    out: dict[str, Any] = {}
    bases: dict[str, str] = {}
    for k, key in PANIC_KEYS.items():
        out[k], bases[k] = current_with_basis(key, defaults[k], conn=conn, as_of=as_of)
    out["basis"] = bases
    out["source"] = basis_zh(bases)
    return out


# rule:etf.beta_rebound
def is_panic(
    ret_1000: float | None,
    iv_chg_z: float | None,
    iv_date: Any,
    td: _dt.date,
    thresholds: Any = None,
) -> bool:
    """恐慌格(纯函数)· 隐波读不到当日 ⇒ 不成立 · `thresholds`(`panic_thresholds` 的返回)只换门槛 · 不给 ⇒ 两个常量(与原来逐位相同)."""
    drop = PANIC_INDEX_DROP_PCT
    zmin = PANIC_IV_CHG_Z_MIN
    if thresholds:
        if thresholds.get("index_drop_pct") is not None:
            drop = float(thresholds["index_drop_pct"])
        if thresholds.get("iv_chg_z_min") is not None:
            zmin = float(thresholds["iv_chg_z_min"])
    return (
        ret_1000 is not None
        and iv_chg_z is not None
        and iv_date == td
        and ret_1000 <= drop
        and iv_chg_z >= zmin
    )


def panic_gate_text(thresholds: Any = None) -> str:
    """门槛一句(印实际用的值与出处):「门槛:跌幅 ≤ X% ∧ 隐波日变 z ≥ Y ∧ 隐波是当天的 · 出处」."""
    th = thresholds or {}
    drop = float(th.get("index_drop_pct", PANIC_INDEX_DROP_PCT))
    zmin = float(th.get("iv_chg_z_min", PANIC_IV_CHG_Z_MIN))
    src = th.get("source") or "写死值"
    return f"(门槛:跌幅 ≤ {drop:g}% ∧ 隐波日变 z ≥ {zmin:g} ∧ 隐波是当天的 · {src})"


# rule:etf.beta_rebound
def panic_reading(conn: Any, td: _dt.date) -> tuple[bool, str]:
    """恐慌格成立吗 + 一句读数(写口核恐慌腿用 · `conn` 给 dict_row 的连接或游标)."""
    ix = index_cells(conn, td)
    iv = iv_cells(conn, td)
    th = panic_thresholds(conn, td)
    ok = is_panic(ix["ret_1000"], iv.get("iv_chg_z"), iv.get("trade_date"), td, th)
    return ok, (
        f"中证 1000 {ix['ret_1000']}% · IM 隐波日变 z {iv.get('iv_chg_z')}(读数日 {iv.get('trade_date')})"
        + panic_gate_text(th)
    )


def is_high_iv(iv_z: float | None, iv_date: Any, td: _dt.date) -> bool:
    return iv_z is not None and iv_date == td and iv_z >= HIGH_IV_Z_MIN


def structure_lines(conn: Any, td: _dt.date) -> list[str]:
    """证据包市场段:一行「钱的结构」+ 条件读数 · 每项标数据日 · 只印不拦."""
    fl = etf_flow_buckets(conn, td)
    mg, mg_d = margin_delta_pct(conn, td)
    ix = index_cells(conn, td)
    iv = iv_cells(conn, td)
    flips = gear_flips(conn, td)

    def _d(x: Any) -> str:
        return f"@{str(x)[5:10]}" if x else "@—"

    etf_tag = _d(fl["as_of"])
    half = margin_half_line(conn, td)
    parts = [
        f"融资 5 日 {mg:+.2f}%{_d(mg_d)}" if mg is not None else f"融资 5 日 —{_d(mg_d)}",
        *([f"{half[0]}{_d(half[1])}"] if half else []),
        f"国家队七只 5 日 {_yi(fl['nt'])}{etf_tag}",
        f"其余宽基 {_yi(fl['other_broad'])}",
        f"成长宽基 3 日 {_yi(fl['growth'])}",
        f"行业 {_yi(fl['sector'])}",
        f"跨境 {_yi(fl['cross'])}",
        f"300 减 1000 五日 {ix['gap_300_1000']:+.1f}pp"
        if ix["gap_300_1000"] is not None
        else "300 减 1000 五日 —",
        f"中证 1000 距 60 日高 {ix['dd60']:+.1f}%" if ix["dd60"] is not None else "距 60 日高 —",
        f"IM 隐波 {float(iv['iv_atm']):.1f}%(z {iv['iv_z']} · 日变 z {iv['iv_chg_z']}){_d(iv['trade_date'])}"
        if iv.get("iv_atm") is not None
        else "IM 隐波 —",
        f"近 10 日翻档 {flips} 次" if flips is not None else "翻档 —",
    ]
    out = [
        "钱的结构(只印 · 不是闸 · 不动档位 · 庭可写进 gear_reasons):" + " · ".join(parts),
    ]
    pth = panic_thresholds(conn, td)
    if is_panic(ix["ret_1000"], iv.get("iv_chg_z"), iv.get("trade_date"), td, pth):
        out.append(
            f"🧨 恐慌格成立(中证 1000 {ix['ret_1000']:+.2f}% ∧ IM 隐波日变 z {iv['iv_chg_z']}){panic_gate_text(pth)}:"
            "同形 24 天里,次日被套票开盘后反抽中位 +2.7%、1000 ETF 次开买隔日收约 +1.3%、3 天约 +1.0%;"
            "涨停股次开买 3 天 −1.4%,单票跌超 5% 占 30% ⇒ 持仓卖点写在反抽,不砸竞价;新买短线票快进快出,宽基可走 `beta_rebound` 恐慌腿(答不出写 unknown)"
        )
    if is_high_iv(iv.get("iv_z"), iv.get("trade_date"), td):
        out.append(
            f"🌊 高隐波提示(IM 隐波 z {iv['iv_z']}):明日振幅约为 ATR20 的 1.2 倍,1 倍 ATR 止损被打掉的概率约 42%(常态 28%)· 放宽止损并不改善平均收益,只印给定仓时看"
        )
    return out


__all__ = [
    "HIGH_IV_Z_MIN",
    "PANIC_INDEX_DROP_PCT",
    "PANIC_IV_CHG_Z_MIN",
    "PANIC_KEYS",
    "panic_gate_text",
    "panic_thresholds",
    "etf_flow_buckets",
    "gear_flips",
    "index_cells",
    "is_high_iv",
    "is_panic",
    "iv_cells",
    "margin_delta_pct",
    "panic_reading",
    "structure_lines",
]
