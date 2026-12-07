"""板块吸筹日表 `sector_accumulation_daily`(DEC-287 §6.1 M-3 · 2026-10-14 用户拍板 · W1-F F.3 · 0-LLM · 20:06)

## 它补的是哪条断腿(ANSWER-2026-10-14 §8「数据在、没人读的」)

票级吸筹签名 `stock_game_state_daily.accumulate_sig`(DEC-261)、板块资金流底表、融资、户数、ETF 净申赎、公募超配、大宗、热词、人气 ——
这些表天天在产,四夜研判场 0 次按**板块**读过。主线页答「今天钱已经聚在哪」(涨停池聚簇 · 事后);本页答「**钱正在往哪个板块进、
而价还没动**」(事前)—— 给研判场市场主线席 / 新簇立项位一个「安静但有钱进」的候选面,给执行官一行「今天钱在往哪进」。

## 每个同花顺板块一行(881 / 884 行业 · 885 / 886 概念 · 与雷达同一套码)· 读数窗 = 当日 · 5 · 10 · 20 日(用户原话(略))

| 列 | 源 | 口径 |
|---|---|---|
| 雷达四态 + 连续天数 | `sector_state_daily`(≤ d 最近 eod 行 · `radar_rows`)| 落后天数 > 0 ⇒ basis 标「沿用」|
| 成员 `accumulate_sig` 占比 | `stock_game_state_daily`(≤ d 最近日)× `ths_concept_member` | 只对**有行的成员**算(宇宙 ≈ 900 只 / 日,不是全市场)⇒ 并印覆盖 `n_game_covered / n_members` |
| 主力净流入 d0 / 5 / 10 / 20 | `concept_flow_history` / `industry_flow_history`(period=day)| **自己按 `snapshot_date` 累加**(不信 vendor 的 3d/5d/10d 字段)· `flow_days` = 20 窗内有几天 |
| 板块涨幅 d0 / 5 / 10 / 20 | 同上 `avg_change_pct` | 逐日复利(资金流表口径 · 与 `fK` 同一张表同一组快照日)。🔴 **这一列就是同花顺板块指数当日涨幅**:DEC-230(09-17)起 `ifind_capflow.write_boards` 写的是 `ths_concept_daily.pct_change`(17:10 `fetch_ifind_boards` 写 · 不是成员等权平均)—— 2026-10-18 现查与成员等权平均并排:10-15 708 个板块相关 0.93 · 平均绝对差 0.085pp ⇒ 「价平」读数照用,只是别再当成员等权念。⚠️ 17:10 板块行没到(10-16 行情池烧穿 · 板块行当晚后到)⇒ 19:30 写方这一列整列为空,要等板块行到齐后对那天重跑 `write_boards`(10-18 09:43 对 10-16 补过一次) |
| 融资余额变化 d0 / 5 / 10 / 20 | `margin_detail_daily`(T−1 · `margin_asof`)× 成员 | 成员 `rzye` 之和的变化(亿)|
| 户数季变 | `shareholders_history`(`reading_calibers.holders_trend_sql` 口径)| 成员最近两档户数变化的中位(%)· `holders_n` = 有读数的成员数 |
| ETF 净申赎 5 / 10 / 20(占期初规模 % · 扣掉涨跌 · 列名 `etf_scale_*` 沿用)| `etf_fund_daily`(股票型 · **按名匹**:归一化 fund_name 含板块名)| `etf_n` = 匹到几只 · 0 ⇒ 列空(名匹不到 ≠ 没有 ETF)|
| 公募超配 | `fund_sector_allocation_quarterly`(scope=full 最新季)经对照表 `sw_l1_code`(F.2)| 一级没对上 ⇒ 空 |
| 大宗 | `block_trade_history` × 成员 · (d−20td, d] | 笔数 · 折溢价均值(小数 · −0.09 = 折 9%)|
| 热词 / 人气 | `hot_keywords_daily`(名匹 · 东财 BK 概念名)· `hot_rank_daily`(成员进前 100 家数)| 只印 |

## 🔴 吸筹态判据(判据五件 · 铁律 50 · `ACC_*`)

① **定义**:`accumulate` = ① 钱进:20 日主力净流入在**同类板块当日横截面**的分位 ≥ `ACC_FLOW_PCTL_MIN` ∧ ② 价不动:20 日涨幅横截面分位
≤ `ACC_CHG_PCTL_MAX` ∧ ③ 安静:雷达态 ∉ {ignite, outflow}(雷达行缺 ⇒ 不拦 · basis 标)。三条同真才算;`unknown` = 资金窗覆盖
`flow_days` < `ACC_MIN_FLOW_DAYS` 或最新快照日 < d(半天资金流判吸筹 = 假吸筹 · 与雷达 partial 守卫同理);其余 `none`。
② **口径**:横截面分位 = 当日同类(行业 / 概念)有读数的板块里比它小的占比(0~1 · 市场项同时打在所有板块上 ⇒ 横截面分位天然约掉
市场 beta · `sector_state` DEC-204 ② 同一教训);20 日 = 最近 20 个快照日(非 20 个交易日 · 缺快照的日子不补)。
③ **初值来源**:拍板初值(非回测):0.70 / 0.50 取(略)的字面;回放
(`scripts/replay/m3_sector_accumulation_replay.py` · 只读)只作周会校准读数:🔴 DEC-312(2026-10-28 · 铁律 51)起问的是
「吸筹态 vs 安静 ∧ 价不动 ∧ **没钱进**」配对对照、20 ~ 60 日尺度 —— 原版拿全体板块日当基率(混进了已经在涨的板块 · 分母错)、
只看 5 ~ 20 日(尺度错),不再决定排不排序。
④ **修正触发**:周会念 吸筹态板块 之后 10 日进雷达 ignite / 进主线表 的命中率 vs 全体基率(`distribution_sql`)连续四周 CI 跨 0 ⇒ 复审两条分位线;
吸筹态占比恒 < 2% 或 > 30% ⇒ 线过严 / 过松。
⑤ **变更日志**:`constant_registry`(`register_constant_change.py`)。

## 排序 = 「安静但有钱进」

`score` = 20 日净流入分位 − 20 日涨幅分位(同类内);`RANK_BY_SCORE` 为真(DEC-312 起)⇒ 吸筹态优先、再按 score 降序;为假 ⇒ 按类型 + 名称。
**排序只决定呈现顺序,本表任何一行都不是买入资格**(DEC-227 同规 · 三道动作闸不动);这是研究层的方向线索,不是下注口径(DEC-283 K4)。

## 谁写 · 谁读

写:`run_sector_accumulation(as_of)`(20:06 `sector_accumulation_daily` · 雷达 20:04 之后 · 证据包 20:08 之前 · 按 trade_date 整日重写 · 幂等)·
手跑 `uv run python -m src.fetch.sector_accumulation --date YYYY-MM-DD`。
读:① 证据包「板块吸筹页」(`evidence_pack_render._render_sector_accumulation` · 研判场市场主线席 + 新簇立项位 · spec 读法句归总控)
② 作战台就绪包 09:15 一段(`readiness_packs_job` · 执行官看「今天钱在往哪个板块进」· 数据日 = 昨日 EOD)③ 周日 ICR Phase 0(spec 句归总控)
④ 研判场结论首屏卡机械骨架前 5 行(`desk_face_cards.mainline_headline_payload` · 只印数字)。
表未建 ⇒ job 只 warning;页 / 段 / 卡印「未建」不毁包。任一读数源读失败 ⇒ 该列整列空、`accumulate_basis` 记缺源(不毁整表)。
"""

from __future__ import annotations

import json
import statistics
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any

from src.core.logging import get_logger
from src.core.reading_calibers import holders_trend, holders_trend_sql
from src.core.time_utils import today_cn
from src.db.concept_codes import normalize
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

TASK_ID = "sector_accumulation_daily"
WINDOWS: tuple[int, ...] = (5, 10, 20)
#: 🔴 判据五件见模块头「吸筹态判据」· 拍板初值(非回测)· 改参走 register_constant_change.py
ACC_FLOW_PCTL_MIN = 0.70
ACC_CHG_PCTL_MAX = 0.50
ACC_MIN_FLOW_DAYS = 15
#: 🔴 DEC-312(2026-10-28 · 铁律 51 · 设计稿 §7)False → True:按定义本身排(score = 20 日净流入分位 − 20 日涨幅分位),截断按 score。
#:    原 False 的依据(2026-10-14 回放 · 吸筹态 → 10 日进主线表 6.0% vs 基率 9.8%)问错了问题:基率混进了**已经在涨**的板块(分母错)、
#:    只看 10 日(尺度错);唯一对题的结局「后来进雷达点火」为正(+4.0pp)却被放下。每天吸筹态 31 ~ 42 个(10-15 ~ 10-27),
#:    页 20 / 就绪包 10 / 首屏卡 5 按名称截断 ⇒ 截掉的是哪几个取决于拼音。研究层方向线索,不是下注口径(DEC-283 K4)。改参走 register_constant_change.py。
RANK_BY_SCORE = True
#: 页上印前几行 / 就绪包印前几行 / 首屏卡印前几行
PAGE_TOP_N = 20
READINESS_TOP_N = 10
CARD_TOP_N = 5
#: 雷达态里「不安静」的两态(判据 ③)
_RADAR_BLOCK = frozenset({"ignite", "outflow"})
_SEG_KIND: dict[str, str] = {
    "881": "industry",
    "884": "industry",
    "885": "concept",
    "886": "concept",
}

_SQL_BOARDS = """
SELECT ts_code, name FROM ths_concept_index
WHERE ts_code LIKE '%%.TI' AND left(ts_code, 3) IN ('881', '884', '885', '886')
  AND EXISTS (SELECT 1 FROM ths_concept_member m WHERE m.concept_code = ths_concept_index.ts_code)
"""
_SQL_N_MEMBERS = "SELECT concept_code, count(*) AS n FROM ths_concept_member WHERE concept_code LIKE '%%.TI' GROUP BY 1"
_SQL_TD = (
    "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date <= %(d)s "
    "ORDER BY trade_date DESC LIMIT %(n)s"
)
_SQL_GAME = """
SELECT m.concept_code, count(*) AS covered,
       count(*) FILTER (WHERE g.accumulate_sig = 'true') AS t,
       count(*) FILTER (WHERE g.accumulate_sig = 'false') AS f,
       count(*) FILTER (WHERE g.accumulate_sig = 'unknown') AS u
FROM stock_game_state_daily g JOIN ths_concept_member m ON m.code = g.code
WHERE g.trade_date = (SELECT max(trade_date) FROM stock_game_state_daily WHERE trade_date <= %(d)s)
  AND m.concept_code LIKE '%%.TI'
GROUP BY m.concept_code
"""
#: 沪深两所都到的最近一天(周末只有沪市到时,整表 max 会把深市成员全算成没了:10-30 板块融资 5 日均值 −328 亿 vs 平时约 −18 亿 · 2026-11-01)
_SQL_MARGIN_ASOF = (
    "SELECT trade_date AS d FROM margin_summary_daily WHERE trade_date <= %(d)s "
    "GROUP BY trade_date HAVING bool_or(exchange_id = 'SSE') AND bool_or(exchange_id = 'SZSE') "
    "ORDER BY trade_date DESC LIMIT 1"
)
_SQL_MARGIN = """
SELECT m.concept_code, md.trade_date, sum(md.rzye) AS rz
FROM margin_detail_daily md JOIN ths_concept_member m ON m.code = md.code
WHERE md.trade_date = ANY(%(days)s) AND m.concept_code LIKE '%%.TI'
GROUP BY 1, 2
"""
_SQL_FUND_OW = """
SELECT l1_code, overweight_x, end_date FROM fund_sector_allocation_quarterly
WHERE scope = 'full' AND end_date = (SELECT max(end_date) FROM fund_sector_allocation_quarterly WHERE scope = 'full')
"""
_SQL_BLOCK = """
SELECT m.concept_code, count(*) AS n, avg(b.premium_rate) AS p
FROM block_trade_history b JOIN ths_concept_member m ON m.code = b.code
WHERE b.trade_date > %(d20)s AND b.trade_date <= %(d)s AND m.concept_code LIKE '%%.TI'
GROUP BY 1
"""
_SQL_HOT_KW = """
SELECT concept_name, sum(hot) AS hot FROM hot_keywords_daily
WHERE trade_date = (SELECT max(trade_date) FROM hot_keywords_daily WHERE trade_date <= %(d)s)
GROUP BY 1
"""
_SQL_HOT_RANK = """
SELECT m.concept_code, count(*) AS n
FROM hot_rank_daily h JOIN ths_concept_member m ON m.code = left(h.ts_code, 6)
WHERE h.trade_date = (SELECT max(trade_date) FROM hot_rank_daily WHERE trade_date <= %(d)s)
  AND h.hot_rank <= 100 AND m.concept_code LIKE '%%.TI'
GROUP BY 1
"""
_SQL_ETF_FUNDS = """
SELECT fund_code, fund_name FROM etf_fund_daily
WHERE snapshot_date = (SELECT max(snapshot_date) FROM etf_fund_daily WHERE snapshot_date <= %(d)s)
  AND fund_type = '股票型ETF' AND fund_scale_yuan IS NOT NULL
"""
_SQL_ETF_SCALE = """
SELECT fund_code, snapshot_date, fund_scale_yuan, unit_nav FROM etf_fund_daily
WHERE fund_code = ANY(%(codes)s) AND snapshot_date = ANY(%(days)s)
"""
_SQL_DELETE = "DELETE FROM sector_accumulation_daily WHERE trade_date = %(d)s"
_COLS = [
    "trade_date",
    "sector_code",
    "sector_name",
    "sector_type",
    "display_name",
    "radar_state",
    "radar_streak",
    "n_members",
    "n_game_covered",
    "acc_true",
    "acc_false",
    "acc_unknown",
    "acc_true_pct",
    "flow_d0_yi",
    "flow_5d_yi",
    "flow_10d_yi",
    "flow_20d_yi",
    "flow_days",
    "chg_d0_pct",
    "chg_5d_pct",
    "chg_10d_pct",
    "chg_20d_pct",
    "flow_20d_pctl",
    "chg_20d_pctl",
    "margin_d0_chg_yi",
    "margin_5d_chg_yi",
    "margin_10d_chg_yi",
    "margin_20d_chg_yi",
    "margin_asof",
    "holders_chg_pct_med",
    "holders_n",
    "etf_n",
    "etf_scale_5d_pct",
    "etf_scale_10d_pct",
    "etf_scale_20d_pct",
    "fund_overweight_x",
    "fund_quarter",
    "block_n_20d",
    "block_premium_avg_20d",
    "hot_keyword_hot",
    "hot_rank_top100_n",
    "accumulate_state",
    "accumulate_basis",
    "score",
    "rank",
]
_SQL_INSERT = (
    f"INSERT INTO sector_accumulation_daily ({', '.join(_COLS)}) VALUES ("
    + ", ".join(f"%({c})s" for c in _COLS)
    + ")"
)


def _f(v: Any) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _rows(conn: Any, sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    real = getattr(conn, "connection", conn)
    return [
        dict(r) if not isinstance(r, dict) else r
        for r in real.execute(sql, params or {}).fetchall()
    ]


def pctile(sorted_vals: list[float], v: float) -> float:
    """v 在升序 sorted_vals 里的分位(比它小的占比 · 0~1)· 空 ⇒ 0.5(不伪造极端)· 纯函数."""
    if not sorted_vals:
        return 0.5
    lo = 0
    for x in sorted_vals:
        if x < v:
            lo += 1
        else:
            break
    return round(lo / len(sorted_vals), 3)


def classify(
    *,
    flow_pctl: float | None,
    chg_pctl: float | None,
    radar_state: str | None,
    flow_days: int | None,
    snap_is_today: bool,
    flow_20d: float | None = None,
) -> tuple[str, list[str]]:
    """吸筹态(纯函数 · 模块头判据)· 返 (state, basis 句列表 · 每条带数字).

    🔴 2026-10-14 合并核订正:「钱进」除了同类分位 ≥ 线,**20 日净流入本身须 > 0**(`flow_20d` · 给了才核)——
    普遍流出的日子里分位高只是「少流出」(10-13 首建 NMN 20 日 −3.8 亿也判成吸筹态),与 M-3 原话(略)不符。
    """
    basis: list[str] = []
    if flow_pctl is None or chg_pctl is None or flow_days is None:
        return "unknown", ["资金窗无读数(flow / chg 缺)"]
    if flow_days < ACC_MIN_FLOW_DAYS:
        return "unknown", [f"20 窗只有 {flow_days} 个快照日 < {ACC_MIN_FLOW_DAYS}"]
    if not snap_is_today:
        return "unknown", ["最新快照日早于数据日(资金流当日未落 · 半天判吸筹 = 假吸筹)"]
    money_in = flow_pctl >= ACC_FLOW_PCTL_MIN
    price_flat = chg_pctl <= ACC_CHG_PCTL_MAX
    basis.append(
        f"20 日净流入分位 {flow_pctl:.2f}{'≥' if money_in else '<'}{ACC_FLOW_PCTL_MIN:.2f}"
    )
    if flow_20d is not None and float(flow_20d) <= 0:
        money_in = False
        basis.append(f"20 日净流入 {float(flow_20d):+.2f} 亿 ≤ 0(分位高只是少流出 · 不算钱进)")
    basis.append(f"20 日涨幅分位 {chg_pctl:.2f}{'≤' if price_flat else '>'}{ACC_CHG_PCTL_MAX:.2f}")
    quiet = radar_state not in _RADAR_BLOCK
    basis.append(
        f"雷达 {radar_state or '无行(不拦)'}" + ("" if quiet else " ∈ {ignite, outflow} ⇒ 不安静")
    )
    return ("accumulate" if (money_in and price_flat and quiet) else "none"), basis


def flow_frame(conn: Any, d: date, *, window: int = 20) -> dict[tuple[str, str], dict[str, Any]]:
    """{(type, 板块名): {snap, n, f0, f5, f10, f20, c0, c5, c10, c20}} · 自己按 snapshot_date 累加 · 涨幅逐日复利.

    只取 `snapshot_date ∈ (d − 90 自然日, d]` 再按新到旧编号(`rn`),`fK` = 最近 K 个快照日之和 · `cK` = 最近 K 日 avg_change_pct 复利。
    """
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for stype, table, name_col in (
        ("industry", "industry_flow_history", "sector_name"),
        ("concept", "concept_flow_history", "concept_name"),
    ):
        sql = f"""
        WITH daily AS (
            SELECT {name_col} AS sector, snapshot_date, main_net_inflow_yi AS v,
                   COALESCE(avg_change_pct, 0) AS c,
                   row_number() OVER (PARTITION BY {name_col} ORDER BY snapshot_date DESC) AS rn
            FROM {table}
            WHERE period = 'day' AND snapshot_date <= %(d)s AND snapshot_date > %(d0)s
        )
        SELECT sector, max(snapshot_date) AS snap, count(*) AS n,
               sum(v) FILTER (WHERE rn = 1) AS f0, sum(v) FILTER (WHERE rn <= 5) AS f5,
               sum(v) FILTER (WHERE rn <= 10) AS f10, sum(v) FILTER (WHERE rn <= 20) AS f20,
               (exp(sum(ln(GREATEST(1 + c / 100.0, 0.01))) FILTER (WHERE rn = 1)) - 1) * 100 AS c0,
               (exp(sum(ln(GREATEST(1 + c / 100.0, 0.01))) FILTER (WHERE rn <= 5)) - 1) * 100 AS c5,
               (exp(sum(ln(GREATEST(1 + c / 100.0, 0.01))) FILTER (WHERE rn <= 10)) - 1) * 100 AS c10,
               (exp(sum(ln(GREATEST(1 + c / 100.0, 0.01))) FILTER (WHERE rn <= 20)) - 1) * 100 AS c20
        FROM daily WHERE rn <= %(w)s GROUP BY sector
        """  # noqa: S608 · 表名列名为本模块常量
        for r in _rows(conn, sql, {"d": d, "d0": d - timedelta(days=90), "w": window}):
            out[(stype, str(r["sector"]))] = {
                "snap": r["snap"],
                "n": int(r["n"] or 0),
                **{k: _f(r.get(k)) for k in ("f0", "f5", "f10", "f20", "c0", "c5", "c10", "c20")},
            }
    return out


def reference_frames(
    boards: Sequence[tuple[str, str]], flow: Mapping[tuple[str, str], Mapping[str, Any]], d: date
) -> list[tuple[str, Mapping[str, Any]]]:
    """横截面分位的参照集(纯函数 · B6 / #1388):当天存在的板块代码各一次 ⇒ 用它当天的名字取资金流 · 快照日 = 当天 ·
    20 窗覆盖够 · f20 / c20 都有。改过名的板块只算一次(旧名不在 `boards` 里 ⇒ 不进)。"""
    out: list[tuple[str, Mapping[str, Any]]] = []
    seen: set[str] = set()
    for code, name in boards:
        if code in seen:
            continue
        seen.add(code)
        stype = _SEG_KIND.get(code[:3], "concept")
        fr = flow.get((stype, name)) or {}
        if (
            fr.get("snap") == d
            and fr.get("n", 0) >= ACC_MIN_FLOW_DAYS
            and fr.get("f20") is not None
            and fr.get("c20") is not None
        ):
            out.append((stype, fr))
    return out


def _trading_days(conn: Any, d: date, n: int) -> list[date]:
    return [r["trade_date"] for r in _rows(conn, _SQL_TD, {"d": d, "n": n})]


def _radar(conn: Any, d: date) -> dict[tuple[str, str], dict[str, Any]]:
    from src.fetch.sector_state import radar_rows

    rows = radar_rows(conn, d)
    return {(str(v.get("sector_type")), k): v for k, v in rows.items()}


def _game(conn: Any, d: date) -> dict[str, dict[str, int]]:
    return {
        str(r["concept_code"]): {k: int(r[k] or 0) for k in ("covered", "t", "f", "u")}
        for r in _rows(conn, _SQL_GAME, {"d": d})
    }


def _margin(conn: Any, d: date) -> tuple[date | None, dict[str, dict[int, float]]]:
    """返 (数据日, {板块码: {0: Δ当日(亿), 5: Δ5(亿), 10: …, 20: …}})· 数据日 = margin 表 ≤ d 最近日(T−1)."""
    asof_row = _rows(conn, _SQL_MARGIN_ASOF, {"d": d})
    asof = asof_row[0]["d"] if asof_row else None
    if asof is None:
        return None, {}
    tds = _trading_days(conn, asof, 21)
    want = {0: tds[1] if len(tds) > 1 else None}
    for k in WINDOWS:
        want[k] = tds[k] if len(tds) > k else None
    days = [asof, *[x for x in want.values() if x]]
    by: dict[str, dict[date, float]] = defaultdict(dict)
    for r in _rows(conn, _SQL_MARGIN, {"days": days}):
        by[str(r["concept_code"])][r["trade_date"]] = float(r["rz"] or 0)
    out: dict[str, dict[int, float]] = {}
    for code, m in by.items():
        cur = m.get(asof)
        if cur is None:
            continue
        out[code] = {}
        for k, dd in want.items():
            if dd is not None and dd in m:
                out[code][k] = round((cur - m[dd]) / 1e8, 3)
    return asof, out


def _holders(
    conn: Any, d: date, members: dict[str, set[str]]
) -> dict[str, tuple[float | None, int]]:
    """{板块码: (成员户数变化中位 %, 有读数的成员数)} · 口径 reading_calibers.holders_trend."""
    chg: dict[str, float] = {}
    for r in _rows(conn, holders_trend_sql(date_param="d", codes_param=None), {"d": d}):
        t = holders_trend(r)
        if t.get("chg_pct") is not None:
            chg[str(r["code"])] = float(t["chg_pct"])
    out: dict[str, tuple[float | None, int]] = {}
    for code, mem in members.items():
        vals = [chg[c] for c in mem if c in chg]
        out[code] = (round(statistics.median(vals), 2) if vals else None, len(vals))
    return out


def etf_name_matches(
    boards: list[tuple[str, str]], funds: list[tuple[str, str]]
) -> dict[str, list[str]]:
    """{板块码: [ETF 码]}(纯函数 · 名匹:归一化板块名 ≥2 字且被归一化 fund_name 包含)."""
    out: dict[str, list[str]] = {}
    norm_funds = [(fc, normalize(fn)) for fc, fn in funds]
    for code, name in boards:
        key = normalize(name)
        if len(key) < 2:
            continue
        hit = [fc for fc, fn in norm_funds if key in fn]
        if hit:
            out[code] = hit
    return out


def etf_flow_pct(
    points: dict[str, dict[date, tuple[float, float]]], funds: list[str], asof: date, base: date
) -> float | None:
    """一组 ETF 从 base 到 asof 的净申赎占期初规模 %(纯函数 · points = {基金: {日: (规模元, 单位净值)}}).

    份额 = 规模 ÷ 净值,按期初净值计价 ⇒ 只涨不申赎时为 0。旧读法直接比规模:ETF 涨 10% 就读成流入 10%。
    只算两端都有行的基金(新上市那只不算流入);净值与份额反向跳变 = 份额折算或合并,不是申赎,整只跳过
    (2026-07 起股票型 ETF 5 日窗口命中 173 行 · 现查 @2026-11-01)。
    """
    flow = base_scale = 0.0
    for fc in funds:
        now, then = points.get(fc, {}).get(asof), points.get(fc, {}).get(base)
        if not now or not then or min(*now, *then) <= 0:
            continue
        sh_now, sh_then = now[0] / now[1], then[0] / then[1]
        nav_ratio, sh_ratio = now[1] / then[1], sh_now / sh_then
        if (nav_ratio < 0.7 and sh_ratio > 1.3) or (nav_ratio > 1.4 and sh_ratio < 0.75):
            continue
        flow += (sh_now - sh_then) * then[1]
        base_scale += then[0]
    return round(flow / base_scale * 100, 2) if base_scale > 0 else None


def _etf(conn: Any, d: date, boards: list[tuple[str, str]]) -> dict[str, dict[str | int, Any]]:
    funds = [
        (str(r["fund_code"]), str(r["fund_name"] or ""))
        for r in _rows(conn, _SQL_ETF_FUNDS, {"d": d})
        # 上证综合 / 创业板综合这类是宽基:10-30 它们 33 只全匹给了「综合」板块,读数 +39.6% 是假的
        if "综合" not in str(r["fund_name"] or "")
    ]
    matches = etf_name_matches(boards, funds)
    if not matches:
        return {}
    codes = sorted({fc for v in matches.values() for fc in v})
    points: dict[str, dict[date, tuple[float, float]]] = defaultdict(dict)
    asof_row = _rows(
        conn,
        "SELECT max(snapshot_date) AS d FROM etf_fund_daily WHERE snapshot_date <= %(d)s",
        {"d": d},
    )
    asof = asof_row[0]["d"] if asof_row else None
    if asof is None:
        return {}
    # 窗口从份额数据日数起:问财当晚没出时 asof 比 d 早一天,不把 5 日窗读成 4 日
    tds = _trading_days(conn, asof, 21)
    want = {k: tds[k] for k in WINDOWS if len(tds) > k}
    for r in _rows(conn, _SQL_ETF_SCALE, {"codes": codes, "days": [asof, *want.values()]}):
        if r.get("fund_scale_yuan") is not None and r.get("unit_nav") is not None:
            points[str(r["fund_code"])][r["snapshot_date"]] = (
                float(r["fund_scale_yuan"]),
                float(r["unit_nav"]),
            )
    out: dict[str, dict[str | int, Any]] = {}
    for code, fcs in matches.items():
        row: dict[str | int, Any] = {"n": len(fcs)}
        for k, dd in want.items():
            row[k] = etf_flow_pct(points, fcs, asof, dd)
        out[code] = row
    return out


def _fund_overweight(conn: Any) -> tuple[str | None, dict[str, float]]:
    rows = _rows(conn, _SQL_FUND_OW)
    if not rows:
        return None, {}
    return str(rows[0]["end_date"]), {
        str(r["l1_code"]): float(r["overweight_x"])
        for r in rows
        if r.get("overweight_x") is not None
    }


def _block(conn: Any, d: date) -> dict[str, tuple[int, float | None]]:
    tds = _trading_days(conn, d, 21)
    d20 = tds[20] if len(tds) > 20 else (tds[-1] if tds else d)
    return {
        str(r["concept_code"]): (int(r["n"] or 0), _f(r.get("p")))
        for r in _rows(conn, _SQL_BLOCK, {"d": d, "d20": d20})
    }


def _hot(
    conn: Any, d: date, boards: list[tuple[str, str]]
) -> tuple[dict[str, float], dict[str, int]]:
    kw = {
        normalize(str(r["concept_name"])): float(r["hot"] or 0)
        for r in _rows(conn, _SQL_HOT_KW, {"d": d})
    }
    hot_kw = {code: kw[normalize(name)] for code, name in boards if normalize(name) in kw}
    rank = {str(r["concept_code"]): int(r["n"] or 0) for r in _rows(conn, _SQL_HOT_RANK, {"d": d})}
    return hot_kw, rank


def _safe(name: str, fn: Any, default: Any, misses: list[str]) -> Any:
    """一个读数源读失败 ⇒ 该列整列空 + 记缺源(不毁整表)· 调用方在写路径里已包事务."""
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"{TASK_ID} · 读数源 {name} 读失败(该列整列空)· {type(e).__name__}: {e!s:.150}"
        )
        misses.append(name)
        return default


def compute_sector_accumulation(conn: Any, d: date) -> dict[str, Any]:
    """一天的板块吸筹面(不落库 · 返 rows + misses)· 供 run_* 落库 / 回放 / 测试真跑.

    🔴 每个读数源各自包 try(`_safe`):psycopg 事务里一条 SQL 抛错 ⇒ 后续全部 aborted,所以每个源**各起一个保存点**。
    """
    real = getattr(conn, "connection", conn)
    misses: list[str] = []

    def _sp(name: str, fn: Any, default: Any) -> Any:
        tx = getattr(real, "transaction", None)
        if callable(tx):
            try:
                with tx():
                    return fn()
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    f"{TASK_ID} · 读数源 {name} 读失败(该列整列空)· {type(e).__name__}: {e!s:.150}"
                )
                misses.append(name)
                return default
        return _safe(name, fn, default, misses)

    boards_rows = _rows(conn, _SQL_BOARDS)
    boards = [(str(r["ts_code"]), str(r["name"] or "")) for r in boards_rows]
    n_members = {str(r["concept_code"]): int(r["n"]) for r in _rows(conn, _SQL_N_MEMBERS)}
    flow = _sp("flow", lambda: flow_frame(conn, d), {})
    radar = _sp("radar", lambda: _radar(conn, d), {})
    game = _sp("game", lambda: _game(conn, d), {})
    margin_asof, margin = _sp("margin", lambda: _margin(conn, d), (None, {}))
    members: dict[str, set[str]] = defaultdict(set)
    for r in _rows(
        conn, "SELECT concept_code, code FROM ths_concept_member WHERE concept_code LIKE '%%.TI'"
    ):
        members[str(r["concept_code"])].add(str(r["code"]))
    holders = _sp("holders", lambda: _holders(conn, d, members), {})
    etf = _sp("etf", lambda: _etf(conn, d, boards), {})
    fund_q, fund_ow = _sp("fund", lambda: _fund_overweight(conn), (None, {}))
    block = _sp("block", lambda: _block(conn, d), {})
    hot_kw, hot_rank = _sp("hot", lambda: _hot(conn, d, boards), ({}, {}))
    taxonomy: dict[str, dict[str, Any]] = {}
    try:
        from src.db.sector_taxonomy import display_name_map

        with real.transaction():
            taxonomy = display_name_map(conn, [c for c, _ in boards])
    except Exception as e:  # noqa: BLE001 · 对照表缺 ⇒ 按同花顺名印、公募超配空
        logger.warning(
            f"{TASK_ID} · 对照表读失败(人话名按同花顺名 · 公募超配空)· {type(e).__name__}: {e!s:.120}"
        )
        misses.append("taxonomy")

    # 横截面分位(同类 · 只在 20 窗覆盖够的板块里比)
    by_type: dict[str, dict[str, list[float]]] = {
        "industry": {"f": [], "c": []},
        "concept": {"f": [], "c": []},
    }
    # 🔴 全盘复盘 12-03 · B6 / #1388:参照集按**当天存在的板块代码**取(每个代码一次 · 用它当天的名字找资金流 · 当天有快照的才算)——
    #   原来按资金流表里出现过的全部名字取,改名前的旧名(「XX(A股)」· 09-16 前)与新名并存进参照集,把同类分位压偏
    for stype, fr in reference_frames(boards, flow, d):
        by_type[stype]["f"].append(fr["f20"])
        by_type[stype]["c"].append(fr["c20"])
    for v in by_type.values():
        v["f"].sort()
        v["c"].sort()

    rows: list[dict[str, Any]] = []
    for code, name in boards:
        stype = _SEG_KIND.get(code[:3], "concept")
        fr = flow.get((stype, name)) or {}
        rd = radar.get((stype, name)) or {}
        g = game.get(code) or {}
        mg = margin.get(code) or {}
        hc, hn = holders.get(code, (None, 0))
        et = etf.get(code) or {}
        tx = taxonomy.get(code) or {}
        bn, bp = block.get(code, (0, None))
        f20, c20 = fr.get("f20"), fr.get("c20")
        has_x = fr.get("n", 0) >= ACC_MIN_FLOW_DAYS and f20 is not None and c20 is not None
        fp = pctile(by_type[stype]["f"], float(f20)) if (has_x and f20 is not None) else None
        cp = pctile(by_type[stype]["c"], float(c20)) if (has_x and c20 is not None) else None
        snap = fr.get("snap")
        state, basis = classify(
            flow_pctl=fp,
            chg_pctl=cp,
            radar_state=rd.get("state"),
            flow_days=fr.get("n") if fr else None,
            snap_is_today=(snap == d),
            flow_20d=float(f20) if f20 is not None else None,
        )
        if rd and int(rd.get("asof_gap_days") or 0) > 0:
            basis.append(f"雷达沿用 {rd.get('trade_date')}(落后 {rd.get('asof_gap_days')} 日)")
        if g.get("covered"):
            basis.append(
                f"吸筹签名 true {g.get('t', 0)}/{g.get('covered')}(成员 {n_members.get(code, 0)})"
            )
        if misses:
            basis.append("缺源:" + "/".join(misses))
        covered = int(g.get("covered") or 0)
        rows.append(
            {
                "trade_date": d,
                "sector_code": code,
                "sector_name": name,
                "sector_type": stype,
                "display_name": tx.get("display_name") or name,
                "radar_state": rd.get("state"),
                "radar_streak": int(rd["streak_days"])
                if rd.get("streak_days") is not None
                else None,
                "n_members": n_members.get(code, 0),
                "n_game_covered": covered or None,
                "acc_true": g.get("t") if covered else None,
                "acc_false": g.get("f") if covered else None,
                "acc_unknown": g.get("u") if covered else None,
                "acc_true_pct": round(g["t"] / covered, 3) if covered else None,
                "flow_d0_yi": fr.get("f0"),
                "flow_5d_yi": fr.get("f5"),
                "flow_10d_yi": fr.get("f10"),
                "flow_20d_yi": f20,
                "flow_days": fr.get("n") if fr else None,
                "chg_d0_pct": round(fr["c0"], 3) if fr.get("c0") is not None else None,
                "chg_5d_pct": round(fr["c5"], 3) if fr.get("c5") is not None else None,
                "chg_10d_pct": round(fr["c10"], 3) if fr.get("c10") is not None else None,
                "chg_20d_pct": round(c20, 3) if c20 is not None else None,
                "flow_20d_pctl": fp,
                "chg_20d_pctl": cp,
                "margin_d0_chg_yi": mg.get(0),
                "margin_5d_chg_yi": mg.get(5),
                "margin_10d_chg_yi": mg.get(10),
                "margin_20d_chg_yi": mg.get(20),
                "margin_asof": margin_asof,
                "holders_chg_pct_med": hc,
                "holders_n": hn or None,
                "etf_n": et.get("n"),
                "etf_scale_5d_pct": et.get(5),
                "etf_scale_10d_pct": et.get(10),
                "etf_scale_20d_pct": et.get(20),
                "fund_overweight_x": fund_ow.get(str(tx.get("sw_l1_code") or ""))
                if tx.get("sw_l1_code")
                else None,
                "fund_quarter": fund_q if tx.get("sw_l1_code") else None,
                "block_n_20d": bn or None,
                "block_premium_avg_20d": round(bp, 4) if bp is not None else None,
                "hot_keyword_hot": hot_kw.get(code),
                "hot_rank_top100_n": hot_rank.get(code) or None,
                "accumulate_state": state,
                "accumulate_basis": json.dumps(basis, ensure_ascii=False),
                "score": round(fp - cp, 3) if (fp is not None and cp is not None) else None,
                "rank": None,
            }
        )
    assign_ranks(rows)
    return {"as_of": str(d), "rows": rows, "misses": misses, "n_boards": len(boards)}


def assign_ranks(rows: list[dict[str, Any]]) -> None:
    """就地写 `rank`(纯函数):RANK_BY_SCORE ⇒ 吸筹态优先、再 score 降序;否则**吸筹态先列**、组内按类型 + 名称(只印不排).

    🔴 2026-10-14 合并核订正:「只印不排」= 吸筹态的板块照印、只是**不按分数排强弱** —— 原写法对全部 736 个板块按名称排,
    页 / 就绪包 / 首屏卡取「前 N」就成了按拼音排的头几个板块(「2026三季报预增」「3D打印」「5G」…),和吸筹无关。
    """

    def _by_score(r: dict[str, Any]) -> tuple[Any, ...]:
        st = r["accumulate_state"]
        return (
            0 if st == "accumulate" else (1 if st == "none" else 2),
            -(r["score"] if r.get("score") is not None else -9.0),
            r["sector_type"],
            r["sector_name"],
        )

    def _by_name(r: dict[str, Any]) -> tuple[Any, ...]:
        st = r["accumulate_state"]
        return (
            0 if st == "accumulate" else (1 if st == "none" else 2),
            r["sector_type"],
            r["sector_name"],
        )

    for i, r in enumerate(sorted(rows, key=_by_score if RANK_BY_SCORE else _by_name), start=1):
        r["rank"] = i


def persist(conn: Any, d: date, rows: list[dict[str, Any]]) -> int:
    """按 trade_date 整日重写(DELETE + INSERT 同一事务 · 幂等)· 返写入行数."""
    real = getattr(conn, "connection", conn)
    cur = real.cursor()
    cur.execute(_SQL_DELETE, {"d": d})
    for r in rows:
        cur.execute(_SQL_INSERT, r)
    return len(rows)


def run_sector_accumulation(as_of: date | None = None) -> dict[str, Any]:
    """一次落库(幂等)· 表未建 ⇒ 只 warning 返 table_missing · 返如实计数."""
    d = as_of or today_cn()
    with db_session() as conn:
        with conn.transaction():
            has = conn.execute(
                "SELECT to_regclass('public.sector_accumulation_daily') AS t"
            ).fetchone()
        if not (has and (has.get("t") if isinstance(has, dict) else has[0])):
            logger.warning(f"{TASK_ID} · 表未建(0305 未跑)· 本班跳过")
            return {"status": "table_missing", "as_of": str(d)}
        res = compute_sector_accumulation(conn, d)
        n = persist(conn, d, res["rows"])
        conn.commit()
    from collections import Counter

    dist = Counter(r["accumulate_state"] for r in res["rows"])
    stats = {
        "status": "ok",
        "as_of": str(d),
        "rows": n,
        "boards": res["n_boards"],
        "misses": res["misses"],
        "rank_by_score": RANK_BY_SCORE,
        **{f"state_{k}": v for k, v in dist.items()},
        "top": [
            (r["display_name"], r["sector_type"], r["accumulate_state"], r["score"])
            for r in sorted(res["rows"], key=lambda x: int(x["rank"] or 10**6))[:5]
        ],
    }
    logger.info(f"{TASK_ID}: {stats}")
    return stats


# ════════════════════════════════════════════════════════════════
# 读侧(证据包页 / 就绪包段 / 首屏卡 共用 · 表未建 / 无行 / 读失败 一律如实一行 · 不抛)
# ════════════════════════════════════════════════════════════════

_SQL_DATA_DAY = (
    "SELECT max(trade_date) AS d FROM sector_accumulation_daily WHERE trade_date {op} %(d)s"
)
_SQL_PAGE_ROWS = """
SELECT * FROM sector_accumulation_daily WHERE trade_date = %(d)s ORDER BY rank LIMIT %(n)s
"""
_SQL_PAGE_STATS = """
SELECT count(*) AS n, count(*) FILTER (WHERE accumulate_state = 'accumulate') AS acc,
       count(*) FILTER (WHERE accumulate_state = 'unknown') AS unk,
       count(*) FILTER (WHERE radar_state IS NOT NULL) AS radar_n,
       count(*) FILTER (WHERE n_game_covered IS NOT NULL) AS game_n,
       count(*) FILTER (WHERE etf_n IS NOT NULL) AS etf_n,
       count(*) FILTER (WHERE fund_overweight_x IS NOT NULL) AS fund_n
FROM sector_accumulation_daily WHERE trade_date = %(d)s
"""


def _n(v: Any, nd: int = 1, suffix: str = "") -> str:
    x = _f(v)
    return "—" if x is None else f"{x:+.{nd}f}{suffix}"


#: 四窗列名(当日 · 5 · 10 · 20)· 页 / 段 / 卡共用 · 列名以迁移 0305 为准
_WIN_KEYS: dict[str, tuple[str, str, str, str]] = {
    "flow": ("flow_d0_yi", "flow_5d_yi", "flow_10d_yi", "flow_20d_yi"),
    "chg": ("chg_d0_pct", "chg_5d_pct", "chg_10d_pct", "chg_20d_pct"),
    "margin": ("margin_d0_chg_yi", "margin_5d_chg_yi", "margin_10d_chg_yi", "margin_20d_chg_yi"),
}


def _win4(r: dict[str, Any], prefix: str, nd: int = 1, suffix: str = "") -> str:
    return "/".join(_n(r.get(k), nd, suffix) for k in _WIN_KEYS[prefix])


def row_cells(r: dict[str, Any]) -> dict[str, str]:
    """一行 → 页上各格文案(纯函数 · 页 / 段 / 卡共用同一套格式)."""
    basis = r.get("accumulate_basis") or []
    if isinstance(basis, str):
        try:
            basis = json.loads(basis)
        except ValueError:
            basis = [basis]
    sig = (
        f"{r.get('acc_true')}/{r.get('n_game_covered')}(成员 {r.get('n_members')})"
        if r.get("n_game_covered")
        else f"无行(成员 {r.get('n_members')})"
    )
    etf = (
        f"{r.get('etf_n')} 只 · "
        + "/".join(
            _n(r.get(k), 1, "%")
            for k in ("etf_scale_5d_pct", "etf_scale_10d_pct", "etf_scale_20d_pct")
        )
        if r.get("etf_n")
        else "名匹 0"
    )
    fund = (
        f"{float(r['fund_overweight_x']):.2f}x({r.get('fund_quarter')})"
        if r.get("fund_overweight_x") is not None
        else "—(申万一级未对上)"
    )
    block = (
        f"{r.get('block_n_20d')} 笔 · {float(r['block_premium_avg_20d']) * 100:+.1f}%"
        if r.get("block_n_20d") and r.get("block_premium_avg_20d") is not None
        else ("—" if not r.get("block_n_20d") else f"{r.get('block_n_20d')} 笔")
    )
    hot = (
        f"热词 {float(r['hot_keyword_hot']):.0f}"
        if r.get("hot_keyword_hot") is not None
        else "热词 —"
    ) + (f" · 人气前100 {r.get('hot_rank_top100_n')}" if r.get("hot_rank_top100_n") else "")
    margin = _win4(r, "margin", 2, "") + (
        f"(@{str(r.get('margin_asof'))[5:10]})" if r.get("margin_asof") else ""
    )
    holders = (
        f"{_n(r.get('holders_chg_pct_med'), 1, '%')}(n{r.get('holders_n')})"
        if r.get("holders_n")
        else "—"
    )
    return {
        "name": f"{r.get('display_name') or r.get('sector_name')}"
        + (
            f"〔{r.get('sector_name')}〕"
            if r.get("display_name") and r.get("display_name") != r.get("sector_name")
            else ""
        )
        + f"({'行业' if r.get('sector_type') == 'industry' else '概念'})",
        "state": f"**{r.get('accumulate_state')}** · {_n(r.get('score'), 2) if r.get('score') is not None else '—'}",
        "radar": f"{r.get('radar_state') or '无行'}"
        + (f" ×{r.get('radar_streak')}" if r.get("radar_streak") else ""),
        "sig": sig,
        "flow": _win4(r, "flow", 1),
        "chg": _win4(r, "chg", 1, "%"),
        "margin": margin,
        "holders": holders,
        "etf": etf,
        "fund": fund,
        "block": block,
        "hot": hot,
        "basis": " · ".join(str(x) for x in basis),
    }


def _read_page(
    conn: Any, d: date, *, before: bool, top_n: int
) -> tuple[date | None, list[dict[str, Any]], dict[str, Any]]:
    """≤d(或 <d)最近数据日的前 top_n 行 + 统计 · 调用方包保存点 · 表未建抛给调用方."""
    rows = _rows(conn, _SQL_DATA_DAY.format(op="<" if before else "<="), {"d": d})
    dd = rows[0]["d"] if rows else None
    if dd is None:
        return None, [], {}
    page = _rows(conn, _SQL_PAGE_ROWS, {"d": dd, "n": top_n})
    stats = _rows(conn, _SQL_PAGE_STATS, {"d": dd})
    return dd, page, (stats[0] if stats else {})


def _table_exists(conn: Any) -> bool:
    r = _rows(conn, "SELECT to_regclass('public.sector_accumulation_daily') AS t")
    return bool(r and r[0].get("t"))


def render_accumulation_page(trade_date: date) -> list[str]:
    """证据包「板块吸筹页」(读方 ① · 研判场市场主线席 + 新簇立项位)· 自开连接 · 表未建 / 无行 / 读失败 一行说明不毁包."""
    head = "## 板块吸筹页(DEC-287 M-3 · 机械产 · 「钱正在往哪个板块进、而价还没动」· 只摆读数不给结论 · 不是买入资格)"
    legend = [
        "- 读法:① 研判场市场主线席 + 新簇立项位 —— 吸筹态 = 「安静但有钱进」的**事前**候选面,与主线页(钱已聚在哪 · 事后)并读;"
        "② 执行官看就绪包同段「今天钱在往哪个板块进」;③ 周日 ICR Phase 0;④ 研判场结论首屏卡前 5 行。研究层方向线索,不是下注口径(DEC-283 K4)。",
        f"- 判据(判据五件 · `sector_accumulation` 模块头):吸筹态 = 20 日净流入同类横截面分位 ≥{ACC_FLOW_PCTL_MIN:.2f} ∧ 20 日涨幅分位 ≤{ACC_CHG_PCTL_MAX:.2f} "
        f"∧ 20 日净流入 > 0 ∧ 雷达 ∉ {{ignite, outflow}};unknown = 资金窗覆盖 < {ACC_MIN_FLOW_DAYS} 个快照日或当日快照未落;"
        f"排序 = {'吸筹态优先 · score = 净流入分位 − 涨幅分位 降序(研究层线索 · 不是下注口径)' if RANK_BY_SCORE else '按类型 + 名称'};"
        "窗 = 当日 · 5 · 10 · 20 日(自己按快照日累加 · 不信 vendor 的 3d/5d/10d);吸筹签名占比只对有行成员算(覆盖印出 · 宇宙 ≈ 900 只/日)",
    ]
    try:
        with db_session() as conn:
            with conn.transaction():
                if not _table_exists(conn):
                    return [
                        head,
                        "- 🔴 表 `sector_accumulation_daily` 未建(生产迁移 0305 未跑)—— **不等于今天没有板块在吸筹**;临时按主线页 + 雷达读",
                        "",
                    ]
            with conn.transaction():
                dd, page, st = _read_page(conn, trade_date, before=False, top_n=PAGE_TOP_N)
    except Exception as e:  # noqa: BLE001 · 本页失败不阻断证据包主体
        logger.warning(f"板块吸筹页 · 读取失败 · {type(e).__name__}: {e!s:.120}")
        return [head, f"- 板块吸筹页:读取失败({type(e).__name__})· 不等于没有板块在吸筹", ""]
    if dd is None:
        return [head, f"- (@{trade_date} 无行 —— 20:06 那班没跑 · **不等于没有板块在吸筹**)", ""]
    lines = [head, *legend]
    lines.append(
        f"- @{dd} · 板块 {st.get('n')} · 吸筹态 **{st.get('acc')}** · unknown {st.get('unk')} · 覆盖:雷达 {st.get('radar_n')} · 签名 {st.get('game_n')} · "
        f"ETF 名匹 {st.get('etf_n')} · 公募(一级对上){st.get('fund_n')}"
        + (f" · 页上前 {PAGE_TOP_N}" if (st.get("n") or 0) > PAGE_TOP_N else "")
    )
    lines += [
        "",
        "| # | 板块(类型) | 态 · 分 | 雷达 | 吸筹签名 t/覆盖(成员) | 净流入亿 d0/5/10/20 | 涨幅% d0/5/10/20 | 融资Δ亿 d0/5/10/20 | 户数Δ%(n) | ETF 净申赎% 5/10/20(扣涨跌) | 公募超配 | 大宗 20 日 | 热度 | 依据 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in page:
        c = row_cells(r)
        lines.append(
            f"| {r.get('rank')} | {c['name']} | {c['state']} | {c['radar']} | {c['sig']} | {c['flow']} | {c['chg']} | {c['margin']} | "
            f"{c['holders']} | {c['etf']} | {c['fund']} | {c['block']} | {c['hot']} | {c['basis']} |"
        )
    lines.append("")
    lines.append(
        "- 🔑 判读纪律:吸筹态是**方向线索**,立不立方向 / 建不建触发器归研判场;它不进候选面第一项(那是涨停池聚簇)、不改三道动作闸;"
        "全量走 PG `sector_accumulation_daily`(当日 736 行 · `adhoc_readonly_sql`)。"
    )
    lines.append("")
    return lines


def render_accumulation_lines(conn: Any, d: date, *, top_n: int = READINESS_TOP_N) -> list[str]:
    """就绪包一段(读方 ② · 执行官「今天钱在往哪个板块进」· 数据日 = 昨日 EOD)· 用调用方连接 · 保存点内读 · 表空 / 失败如实一行."""
    real = getattr(conn, "connection", conn)
    try:
        with real.transaction():
            if not _table_exists(conn):
                return ["⚪ 板块吸筹 no_data(表 sector_accumulation_daily 未建 · 0305 未跑)"]
            dd, page, st = _read_page(conn, d, before=True, top_n=top_n)
    except Exception as e:  # noqa: BLE001
        return [f"⚪ 板块吸筹 no_data({type(e).__name__})"]
    if dd is None:
        return ["⚪ 板块吸筹 no_data(sector_accumulation_daily 无昨日行 —— 20:06 那班没跑或首日)"]
    out = [
        f"- 数据日 {dd} · 吸筹态 {st.get('acc')} / {st.get('n')} · 前 {top_n}(态 · 分 · 雷达 · 净流入亿 d0/5/10/20 · 涨幅% d0/5/10/20 · 签名)"
    ]
    for r in page:
        c = row_cells(r)
        out.append(
            f"- {c['name']} {c['state']} · {c['radar']} · 流 {c['flow']} · 涨 {c['chg']} · 签名 {c['sig']}"
        )
    return out


def accumulation_card_lines(court_day: str, *, top_n: int = CARD_TOP_N) -> list[str]:
    """首屏卡机械骨架(读方 ④ · 只印数字)· 自开连接 · 任何失败 ⇒ 一行如实."""
    try:
        d = date.fromisoformat(str(court_day)[:10])
    except ValueError:
        return ["💰 板块吸筹:庭日解析失败"]
    try:
        with db_session() as conn:
            with conn.transaction():
                if not _table_exists(conn):
                    return ["💰 板块吸筹:表未建(0305)"]
            with conn.transaction():
                dd, page, st = _read_page(conn, d, before=False, top_n=top_n)
    except Exception as e:  # noqa: BLE001
        return [f"💰 板块吸筹:读取失败({type(e).__name__})"]
    if dd is None:
        return ["💰 板块吸筹:无行(20:06 那班没跑)"]
    out = [
        f"💰 板块吸筹前 {top_n}(机械 · @{dd} · 吸筹态 {st.get('acc')}/{st.get('n')} · 流亿20d / 涨%20d):"
    ]
    for r in page:
        out.append(
            f"· {r.get('display_name') or r.get('sector_name')} {r.get('accumulate_state')} "
            f"{_n(r.get('flow_20d_yi'), 1)} / {_n(r.get('chg_20d_pct'), 1, '%')} · 雷达 {r.get('radar_state') or '无'}"
        )
    return out


@scheduled_job(
    trigger="cron",
    operation="sector_accumulation_daily",
    trading_day_only=True,
    hour=20,
    minute=6,
    day_of_week="mon-fri",
)
def job_sector_accumulation() -> dict[str, Any]:
    """交易日 20:06 · 板块吸筹日表(雷达 20:04 之后 · 红旗 20:05 · 证据包 20:08 之前 · 实测雷达 8.7s)· 0-LLM · 幂等."""
    return run_sector_accumulation()


__all__ = [
    "ACC_CHG_PCTL_MAX",
    "ACC_FLOW_PCTL_MIN",
    "ACC_MIN_FLOW_DAYS",
    "CARD_TOP_N",
    "PAGE_TOP_N",
    "RANK_BY_SCORE",
    "READINESS_TOP_N",
    "TASK_ID",
    "accumulation_card_lines",
    "assign_ranks",
    "classify",
    "render_accumulation_lines",
    "render_accumulation_page",
    "row_cells",
    "compute_sector_accumulation",
    "etf_flow_pct",
    "etf_name_matches",
    "flow_frame",
    "job_sector_accumulation",
    "pctile",
    "persist",
    "run_sector_accumulation",
]


if __name__ == "__main__":  # pragma: no cover · 手跑入口(部署后首次建数 · 工单 §2.5 ③)
    import argparse
    import sys

    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    _ap = argparse.ArgumentParser(
        description="sector_accumulation_daily · 按日落库(整日重写 · 幂等)"
    )
    _ap.add_argument("--date", default=None, help="数据日 YYYY-MM-DD(缺省今天)")
    _a = _ap.parse_args()
    print(run_sector_accumulation(date.fromisoformat(_a.date) if _a.date else None))
