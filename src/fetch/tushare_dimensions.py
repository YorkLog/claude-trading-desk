"""W3 · 八项 tushare 新维度(数据层拍板 5 · DEC-246 · 2026-09-26)—— 校准读口 / 纯函数读数 / 18:20 日报段.

## 它是什么

九张新表(0271)由 yaml `config/tushare_field_mapping.yaml` 通用映射器写(`tushare_supplement` 17:00 / 19:40 两班);
本模块**不写表**,只做三件事:

1. **每表每日行数 = 期望**(`TABLE_SPECS` · 验收尺先写成能为假的数 · 交接件 batch6 段二):18:20 日报「W3 校准」段逐表印
   「最新数据日 · 行数 / 期望 · 状态」;**0 行不是坏,但 0 行必须印出来**(W4 同款:没到与 0 分开)。
2. **纯函数读数**(读方共用 · 无 IO):L2 对倒比 / 特大单派发连续日数 · 同花顺涨停榜 vs iFinD 涨停池核对 · tushare 游资 vs iFinD 派系表交集 ·
   通达信板块横截面行 · ETF 篮子被动买入(Δ份额 × 篮子权重)。
3. **首版 advisory 只印**(铁律 42/44 三件套):派发 / 对倒读数印进证据包资金段与红旗 advisory 候选计数,**不进三道动作闸**;
   簇级记分 20 个庭日后再议 hard(PLAN §2.A W3 接缝)。

## 单位与口径(与 iFinD 表不互换 · DEC-230 原则 1)

- `moneyflow_l2_daily` 金额已换成 **元**(tushare 万元 ×1e4),量 **手**;它是沪深 L2 主动买卖口径,与 iFinD `p02026` 资金流不是同一个量,
  阈值不可互换 —— 本模块只在它**自己的序列内**算比值与连续日数。
- `tdx_stock_daily` 通达信原单位入库;内外盘比 = 外盘 ÷ 内盘(手 / 手 · 无量纲)。
- `limit_list_ths_daily.limit_amount` 元(09-24 与 iFinD `fd_amount` 51/51 一致);连板数比 `tag`「N天M板」的 M 与 iFinD `up_stat`;
  开板次数两家口径不同(09-24 23/51 一致)⇒ 只印差异不判错。
- `hot_money_detail_ts` 元;与 iFinD `hot_money_detail` 按 (日, 码, 游资名) 交集核 `net_amount`(09-24 交集 15 · ±1% 一致 14)。
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import re
from collections.abc import Iterable
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("fetch")

# ── 首版 advisory 读数的两个常量(登记 constant_registry · 首版判据 · 20 庭日后议)──────────────
#: 特大单「卖 > 买」连续几个交易日起算派发读数(只印 · 红旗 advisory 候选计数 · 不闸)
L2_DISTRIBUTE_MIN_DAYS = 3
#: 对倒比(min(特大买, 特大卖) ÷ max)高于此线印「对倒读数」(只印)
L2_WASH_RATIO_HI = 0.8
#: 交易所异动 / 严重异动近几个交易日内出现 ⇒ 红旗 advisory `exchange_alert` 命中(重点监控按在榜窗判)
EXCHANGE_ALERT_LOOKBACK_TD = 5
#: W7(拍板 9 · DEC-248)· 技术因子过热读数(只印 · 不减分 · DEC-289 P6):RSI24 / MTM / BRAR-AR 三个因子当日**截面**分位 ≥ 本线算一次「高分位」
TECH_CHASE_PCTILE = 0.9
#: 三个因子里至少几个高分位 ⇒ 红旗 advisory `tech_chase` 命中(只印)· 预裁 `risk_penalty` = 命中个数(0~3 · 只印在依据行 · 不进排序 · DEC-289 P6)
TECH_CHASE_MIN_HITS = 2

#: 截面齐全线:因子日行数 ≥ 当日日线行数 × 本值才拿来算分位(审计 F10′ · 2026-11-05):
#:   10-12 ~ 11-03 齐全日 0.997~0.999;11-04 tushare 源端未发布完只到 4,782 / 5,578 = 0.857 ⇒ 分位按一个不随机的
#:   86% 子集算、缺行票被红旗当 pass。最新一天不齐 ⇒ 退回最近一个齐全日(读数旧一天,分位是对的)。
TECH_CROSS_SECTION_MIN = 0.95


def tech_date_cte(upper: str) -> str:
    """`dd(d)` = 不晚于 `upper` 的最近一个**截面齐全**的因子日(20 个自然日内找 · 都不齐 ⇒ 空 ⇒ 读方零行)."""
    return f"""dd AS (
    SELECT t.trade_date AS d FROM
      (SELECT trade_date, count(*) AS n FROM tech_factor_daily
        WHERE trade_date <= {upper} AND trade_date > ({upper})::date - 20 GROUP BY trade_date) t
      JOIN (SELECT trade_date, count(*) AS n FROM daily_quotes
        WHERE trade_date <= {upper} AND trade_date > ({upper})::date - 20 GROUP BY trade_date) q
      USING (trade_date)
    WHERE t.n >= q.n * {TECH_CROSS_SECTION_MIN}
    ORDER BY t.trade_date DESC LIMIT 1)"""


#: W7 · 三因子当日截面分位(PERCENT_RANK 在**当日全市场**内 · 与 RESULT-2026-09-24 因子 IC 的截面口径同向:值越高未来越弱)
#:    参数 %(codes)s / %(d)s;返每票一行(最近一个截面齐全的因子日 ≤ d)。证据包 / 红旗 / 预裁三处共用同一把尺。
SQL_TECH_PR = f"""
WITH {tech_date_cte("%(d)s")},
t AS (
    SELECT code, trade_date, rsi_24, mtm, brar_ar,
           PERCENT_RANK() OVER (ORDER BY rsi_24) AS rsi24_pr,
           PERCENT_RANK() OVER (ORDER BY mtm) AS mtm_pr,
           PERCENT_RANK() OVER (ORDER BY brar_ar) AS brar_pr
    FROM tech_factor_daily, dd
    WHERE trade_date = dd.d AND rsi_24 IS NOT NULL AND mtm IS NOT NULL AND brar_ar IS NOT NULL
)
SELECT code, trade_date AS tech_date, rsi_24, mtm, brar_ar, rsi24_pr, mtm_pr, brar_pr
FROM t WHERE code = ANY(%(codes)s)
"""


def tech_chase_hits(row: dict[str, Any] | None) -> int | None:
    """三因子截面分位 ≥ `TECH_CHASE_PCTILE` 的个数(0~3)· 行缺 / 三个分位任一缺 ⇒ None(不猜)."""
    if not row:
        return None
    prs = [_f(row.get(k)) for k in ("rsi24_pr", "mtm_pr", "brar_pr")]
    if any(p is None for p in prs):
        return None
    return sum(1 for p in prs if p is not None and p >= TECH_CHASE_PCTILE)


#: 期望行数规则种类:
#:   ratio_quotes(≥ 系数 × 同日 daily_quotes 行数)· range(闭区间)· ratio_limit_u(≥ 系数 × 同日 iFinD 涨停池 U 行)· sparse(0 合法)
TABLE_SPECS: tuple[dict[str, Any], ...] = (
    {
        "table": "moneyflow_l2_daily",
        "cn": "L2 四档毛额",
        "date_col": "trade_date",
        "rule": ("ratio_quotes", 0.97),
        "note": "09-24 真调 5,569 / daily_quotes 5,569",
    },
    {
        "table": "exchange_alert_daily",
        "cn": "交易所异动 / 重点监控",
        "date_col": "trade_date",
        "rule": ("sparse", None),
        "note": "公告类 · 0 合法(09-24 异动 22 · 严重 0 · 在榜 275)",
    },
    {
        "table": "capital_flow_dc_daily",
        "cn": "东财个股资金流(moneyflow_dc)",
        "date_col": "trade_date",
        "rule": ("ratio_quotes", 0.97),
        "note": "常态 6,026~6,030(含北交所 · 超过 daily_quotes);10-27 4,153 / 10-30 5,303 是 17:00 半成品(DEC-321 两槽 + 回看 3 天)",
    },
    {
        "table": "tdx_stock_daily",
        "cn": "通达信个股(内外盘 / 攻击波)",
        "date_col": "trade_date",
        "rule": ("ratio_quotes", 0.97),
        "note": "09-24 真调 5,577",
    },
    {
        "table": "tdx_board_daily",
        "cn": "通达信板块日线",
        "date_col": "trade_date",
        "rule": ("range", (500, 800)),
        "note": "09-24 真调 616 板块",
    },
    {
        "table": "tdx_board_index",
        "cn": "通达信板块名录",
        "date_col": "trade_date",
        "rule": ("range", (500, 800)),
        "note": "09-24 真调 613 · 一码一行按日覆盖",
    },
    {
        "table": "limit_list_ths_daily",
        "cn": "同花顺涨停榜(只核对)",
        "date_col": "trade_date",
        "rule": ("ratio_limit_u", 0.5),
        "note": "09-24 真调 51 vs iFinD U 池 52",
    },
    {
        "table": "hot_money_detail_ts",
        "cn": "tushare 游资明细",
        "date_col": "trade_date",
        "rule": ("range", (30, 1500)),
        "note": "09-24 真调 244 行 / 183 (码, 游资) 键",
    },
    {
        "table": "etf_basket_daily",
        "cn": "旗舰 ETF 篮子",
        "date_col": "trade_date",
        "rule": ("range", (1500, 3500)),
        "note": "09-24 真调 5 只 ETF 2,151 行",
    },
    {
        "table": "seasoned_offering",
        "cn": "定增 / 增发(回看 5 天)",
        "date_col": "ann_date",
        "rule": ("sparse", None),
        "note": "稀疏 · 09-24 当日 9 行 / 5 日 28",
    },
    # ── W5(拍板 7 · DEC-247)· 筹码解封两表 ──
    {
        "table": "chip_cost_tushare_daily",
        "cn": "tushare 筹码分位成本(W5)",
        "date_col": "trade_date",
        "rule": ("ratio_quotes", 0.97),
        "note": "09-24 真调 cyq_perf 5,557 · 19:40 evening 槽",
    },
    {
        "table": "chip_dist_tushare_daily",
        "cn": "tushare 每价位明细 · 观察面(W5)",
        "date_col": "trade_date",
        "rule": ("range", (5000, 400000)),
        "note": "观察面 ≈300 只 × ≈184 价位 · 只存观察面",
    },
    # ── W7(拍板 9 · DEC-248)· 技术因子 ──
    {
        "table": "tech_factor_daily",
        "cn": "tushare 技术因子 40 列(W7 · 风险读数)",
        "date_col": "trade_date",
        "rule": ("ratio_quotes", 0.97),
        "note": "09-24 真调 stk_factor_pro fields 5,556 行 2.9 s",
    },
)


# ══ W5 · 观察面码表(持仓 ∪ 候选 ∪ 在途腿 ∪ 覆盖宇宙 · yaml `code_list_ref` 引用本函数)═══════

_SQL_OBSERVATION_CODES = """
SELECT code FROM holdings WHERE closed_at IS NULL
UNION SELECT code FROM candidate_pool WHERE removed_at IS NULL
UNION SELECT code FROM trade_plans WHERE status IN ('armed', 'pending_arm', 'fired', 'unchecked')
UNION SELECT code FROM coverage_universe WHERE removed_at IS NULL
"""


def to_ts_code(code: str) -> str:
    """6 位 → tushare ts_code(与 `tushare_supplement._stock_pool_ts_codes` 同一套后缀规则 · 920 北交所先判)."""
    c = str(code).strip()
    if c.startswith("920"):
        return f"{c}.BJ"
    if c.startswith(("6", "9", "5")):  # 5 开头 = 沪市 ETF
        return f"{c}.SH"
    if c.startswith(("0", "2", "3", "15")):  # 15 开头 = 深市 ETF
        return f"{c}.SZ"
    return f"{c}.BJ"


def observation_ts_codes() -> list[str]:
    """W5 明细表的观察面(拍板 7 · (略))· 动态集合 · 6 位码去重后转 ts_code.

    🔴 2026-10-03 复审(C5 ① 缺位不判覆盖 87/339 的根因):观察面再并上**博弈表宇宙近 14 个交易日的并集**
    (`tushare_supplement._game_universe_codes` · 候选面 / 方向 key_stocks / 主线页成员)—— D2 两条日尺度读数(DEC-272 ⑨ 起只印不否决)读
    `chip_dist_tushare_daily`,只给持仓 ∪ 候选池拉等于让 2/3 的候选面票结构上「不判」;用户 10-03「配额不是缩小分析面
    的理由」。宇宙那半读失败只少一边(日志留痕)。
    """
    from src.db.pool import db_session

    with db_session() as conn:
        rows = _rows(conn, _SQL_OBSERVATION_CODES)
        codes = {str(r["code"]) for r in rows if r.get("code") and len(str(r["code"])) == 6}
        try:
            from src.fetch.tushare_supplement import _game_universe_codes

            codes |= {c for c in _game_universe_codes(conn) if len(str(c)) == 6}
        except Exception as e:  # noqa: BLE001 · 扩面那半失败不丢观察面本体
            logger.warning(
                f"tushare_dimensions · 观察面并博弈表宇宙失败(退回观察面本体)· {type(e).__name__}: {e!s:.120}"
            )
    return [to_ts_code(c) for c in sorted(codes)]


# ══ 纯函数读数 ═══════════════════════════════════════════════════════════════════════════


def _f(v: Any) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def l2_wash_ratio(buy_elg: Any, sell_elg: Any) -> float | None:
    """对倒比 = min(特大买, 特大卖) ÷ max(…)(0~1 · 越接近 1 两边越对称 = 对倒形状)· 任一缺 / 两边皆 0 ⇒ None."""
    b, s = _f(buy_elg), _f(sell_elg)
    if b is None or s is None:
        return None
    hi = max(b, s)
    if hi <= 0:
        return None
    return round(min(b, s) / hi, 4)


def l2_distribute_streak(rows_desc: Iterable[dict[str, Any]]) -> int:
    """从最新日往回数「特大卖 > 特大买」连续了几个交易日(`rows_desc` 按 trade_date DESC · 缺列即停)."""
    n = 0
    for r in rows_desc:
        b, s = _f(r.get("buy_elg_amount")), _f(r.get("sell_elg_amount"))
        if b is None or s is None or not s > b:
            break
        n += 1
    return n


def l2_reading(rows_desc: list[dict[str, Any]]) -> dict[str, Any] | None:
    """一票的 L2 读数(最新日对倒比 · 特大净额 · 派发连续日数 · 是否达首版 advisory 线)· 无行 ⇒ None."""
    if not rows_desc:
        return None
    top = rows_desc[0]
    b, s = _f(top.get("buy_elg_amount")), _f(top.get("sell_elg_amount"))
    streak = l2_distribute_streak(rows_desc)
    wash = l2_wash_ratio(b, s)
    return {
        "as_of": top.get("trade_date"),
        "elg_buy": b,
        "elg_sell": s,
        "elg_net": (b - s) if (b is not None and s is not None) else None,
        "wash_ratio": wash,
        "distribute_streak": streak,
        "distribute_hit": streak >= L2_DISTRIBUTE_MIN_DAYS,
        "wash_hit": wash is not None and wash >= L2_WASH_RATIO_HI,
        "n_days": len(rows_desc),
    }


_TAG_RE = re.compile(r"(\d+)天(\d+)板")


def parse_ths_boards(tag: Any) -> int | None:
    """同花顺 `tag` → 板数:「首板」= 1 · 「N天M板」= M · 其余 None."""
    if tag is None:
        return None
    t = str(tag).strip()
    if t == "首板":
        return 1
    m = _TAG_RE.search(t)
    return int(m.group(2)) if m else None


def parse_ifind_up_stat(up_stat: Any) -> int | None:
    """iFinD `up_stat`(`ifind_limit_pool.up_stat` 产 **`板/天`** 形 · 首板 '1/1' · 3天2板 '2/3')→ 板数 = 斜杠前那个."""
    if up_stat is None:
        return None
    s = str(up_stat).strip()
    m = _TAG_RE.search(s)
    if m:
        return int(m.group(2))
    if "/" in s:
        parts = s.split("/")
        try:
            return int(parts[0])
        except (ValueError, IndexError):
            return None
    return None


def reconcile_limit_pool(
    ths_rows: list[dict[str, Any]], ifind_rows: list[dict[str, Any]], *, tol: float = 0.005
) -> dict[str, Any]:
    """同花顺涨停榜 vs iFinD 涨停池(同日 U 行)核对(纯函数)· 只印差异不替换.

    返:两边行数 · 交集 · 只在一边的码 · 封单额一致数(容差 0.5%)· 板数一致数 · 开板次数一致数(口径不同 · 只印)。
    """
    th = {str(r.get("code")): r for r in ths_rows if r.get("code")}
    fi = {str(r.get("code")): r for r in ifind_rows if r.get("code")}
    both = sorted(set(th) & set(fi))
    fd_eq = boards_eq = open_eq = 0
    fd_cmp = boards_cmp = open_cmp = 0
    mismatch: list[dict[str, Any]] = []
    for c in both:
        t, i = th[c], fi[c]
        fd_t, fd_i = _f(t.get("limit_amount")), _f(i.get("fd_amount"))
        if fd_t is not None and fd_i is not None:
            fd_cmp += 1
            if abs(fd_t - fd_i) <= tol * max(abs(fd_t), abs(fd_i), 1.0):
                fd_eq += 1
            elif len(mismatch) < 5:
                mismatch.append({"code": c, "fd_ths": fd_t, "fd_ifind": fd_i})
        bt, bi = parse_ths_boards(t.get("tag")), parse_ifind_up_stat(i.get("up_stat"))
        if bt is not None and bi is not None:
            boards_cmp += 1
            boards_eq += int(bt == bi)
        ot, oi = t.get("open_num"), i.get("open_times")
        if ot is not None and oi is not None:
            open_cmp += 1
            with contextlib.suppress(TypeError, ValueError):
                open_eq += int(int(float(ot)) == int(oi))
    return {
        "n_ths": len(th),
        "n_ifind": len(fi),
        "n_both": len(both),
        "only_ths": sorted(set(th) - set(fi))[:10],
        "only_ifind": sorted(set(fi) - set(th))[:10],
        "fd_eq": fd_eq,
        "fd_cmp": fd_cmp,
        "boards_eq": boards_eq,
        "boards_cmp": boards_cmp,
        "open_eq": open_eq,
        "open_cmp": open_cmp,
        "fd_mismatch_sample": mismatch,
    }


def reconcile_chips(pairs: list[dict[str, Any]]) -> dict[str, Any]:
    """W5 / W8 · 同日两家获利盘配对行 → {n, corr_wr, med_diff, med_abs}(纯函数 · 与 18:20 日报筹码核对行同口径).

    输入每行 `wr_ts`(tushare 获利盘 %)/ `wr_ifind`(iFinD 获利盘 %);None 行剔除;n < 2 时 corr 为 None。
    med_diff = 中位(tushare − iFinD)(带号 · 系统性偏差)· med_abs = 中位 |差|(散度)。只印不判:两套模型不互换。
    """
    xs: list[float] = []
    ys: list[float] = []
    for p in pairs:
        a, b = _f(p.get("wr_ts")), _f(p.get("wr_ifind"))
        if a is None or b is None:
            continue
        xs.append(a)
        ys.append(b)
    n = len(xs)
    if n == 0:
        return {"n": 0, "corr_wr": None, "med_diff": None, "med_abs": None}
    diffs = sorted(a - b for a, b in zip(xs, ys, strict=True))
    absd = sorted(abs(v) for v in diffs)

    def _med(v: list[float]) -> float:
        m = len(v) // 2
        return v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2.0

    corr: float | None = None
    if n >= 2:
        mx, my = sum(xs) / n, sum(ys) / n
        sxx = sum((a - mx) ** 2 for a in xs)
        syy = sum((b - my) ** 2 for b in ys)
        sxy = sum((a - mx) * (b - my) for a, b in zip(xs, ys, strict=True))
        corr = sxy / (sxx * syy) ** 0.5 if sxx > 0 and syy > 0 else None
    return {"n": n, "corr_wr": corr, "med_diff": _med(diffs), "med_abs": _med(absd)}


def reconcile_hot_money(
    ts_rows: list[dict[str, Any]], ifind_rows: list[dict[str, Any]], *, rel_tol: float = 0.01
) -> dict[str, Any]:
    """tushare 游资明细 vs iFinD 派系表(同日)按 (码, 游资名) 聚合净额核对(纯函数)."""

    def _agg(rows: Iterable[dict[str, Any]]) -> dict[tuple[str, str], float]:
        out: dict[tuple[str, str], float] = {}
        for r in rows:
            k = (str(r.get("code")), str(r.get("hm_name")))
            out[k] = out.get(k, 0.0) + (_f(r.get("net_amount")) or 0.0)
        return out

    a, b = _agg(ts_rows), _agg(ifind_rows)
    both = set(a) & set(b)
    near = sum(1 for k in both if abs(a[k] - b[k]) <= max(1.0, abs(b[k]) * rel_tol))
    return {
        "n_ts_rows": len(ts_rows),
        "n_ts_keys": len(a),
        "n_ifind_rows": len(ifind_rows),
        "n_ifind_keys": len(b),
        "n_both": len(both),
        "net_eq": near,
        "ts_only_hm": sorted({k[1] for k in set(a) - set(b)})[:8],
    }


def tdx_board_cross_section(
    rows: list[dict[str, Any]],
    *,
    top_n: int = 8,
    exclude_types: tuple[str, ...] = ("地区板块", "风格板块"),
) -> list[dict[str, Any]]:
    """通达信板块横截面 top-N(纯函数):按涨停家数 ↓ · 主力净额 ↓ 排;默认剔地区 / 风格板块(它们不是题材簇)."""
    keep = [r for r in rows if str(r.get("idx_type") or "") not in exclude_types]

    def _key(r: dict[str, Any]) -> tuple[float, float]:
        return (-(_f(r.get("limit_up_num")) or 0.0), -(_f(r.get("bm_net")) or 0.0))

    return sorted(keep, key=_key)[:top_n]


def render_tdx_board_lines(
    rows: list[dict[str, Any]], data_day: Any, *, top_n: int = 8
) -> list[str]:
    """市场主线页尾的「通达信板块横截面」旁证行(只摆读数 · 不进簇判据)."""
    top = tdx_board_cross_section(rows, top_n=top_n)
    if not top:
        return [
            "",
            f"**通达信板块横截面**(W3-4 · tushare tdx_daily · 旁证不进簇判据):@{data_day} 无行(17:00 / 19:40 槽未到 · 不等于没有板块)",
        ]
    cells = []
    for r in top:
        name = str(r.get("name") or r.get("board_code") or "")
        bm = _f(r.get("bm_net"))
        bm_text = f" 主力{bm / 1e4:+.1f}(供应商单位)" if bm is not None else " 主力 —"
        cells.append(
            f"{name} 涨停{int(_f(r.get('limit_up_num')) or 0)}家"
            f"/连{int(_f(r.get('lu_days')) or 0)}日"
            f" 涨{int(_f(r.get('up_num')) or 0)}跌{int(_f(r.get('down_num')) or 0)}"
            f" {(_f(r.get('pct_change')) or 0.0):+.1f}%"
            f" 5d{(_f(r.get('ret_5d')) or 0.0):+.1f}%" + bm_text
        )
    return [
        "",
        f"**通达信板块横截面**(W3-4 · tushare `tdx_daily` @{data_day} · 剔地区 / 风格板块 · 按涨停家数 ↓ 主力净额 ↓ · "
        "**旁证不进簇判据**:簇名 / 簇 id 仍以上表为准,这里答「通达信口径哪个板块涨停最多、连涨几天、主力净额符号」):",
        "- " + " ‖ ".join(cells),
    ]


def basket_passive_flow(
    etf_series: dict[str, list[dict[str, Any]]],
    basket_rows: list[dict[str, Any]],
    con_close: dict[str, float],
    *,
    window: int = 5,
) -> dict[str, dict[str, Any]]:
    """ETF 篮子被动买入(纯函数 · W3-7):每只成分股 = Σ_ETF(Δ份额_window × ETF 收盘)× 该股篮子权重.

    - `etf_series[etf_code]` 按 trade_date DESC · 行含 `fd_share`(份 · 万份亦可,只要与自身一致)与 `close`(元);
      Δ份额取第 0 行与第 `window` 行(与 `chip_persona.etf_share_flow_pct` 同窗);缺行 ⇒ 该 ETF 不计。
    - 篮子权重 = qty × 成分收盘 ÷ Σ(qty × 成分收盘)(**不需要最小申赎单位**:元口径按权重摊,量纲自洽)。
    - 返 {con_code: {"passive_yuan": 元, "etfs": [...]}};份额单位若为万份,`share_unit` 由调用方乘上。
    """
    flow_by_etf: dict[str, float] = {}
    for etf, rows in etf_series.items():
        seq = [r for r in rows if _f(r.get("fd_share")) is not None]
        if len(seq) <= window:
            continue
        latest, base = _f(seq[0].get("fd_share")), _f(seq[window].get("fd_share"))
        px = _f(seq[0].get("close"))
        if latest is None or base is None or px is None:
            continue
        flow_by_etf[etf] = (latest - base) * px
    by_etf: dict[str, list[dict[str, Any]]] = {}
    for r in basket_rows:
        by_etf.setdefault(str(r.get("etf_code")), []).append(r)
    out: dict[str, dict[str, Any]] = {}
    for etf, flow in flow_by_etf.items():
        rows = by_etf.get(etf) or []
        weights: list[tuple[str, float]] = []
        for r in rows:
            c = str(r.get("con_code"))
            q, px = _f(r.get("qty")), con_close.get(c)
            if q is None or q <= 0 or px is None or px <= 0:
                continue
            weights.append((c, q * px))
        tot = sum(w for _, w in weights)
        if tot <= 0:
            continue
        for c, w in weights:
            d = out.setdefault(c, {"passive_yuan": 0.0, "etfs": []})
            d["passive_yuan"] += flow * (w / tot)
            d["etfs"].append(etf)
    for d in out.values():
        d["passive_yuan"] = round(d["passive_yuan"], 2)
    return out


# ══ 校准读口(IO · 18:20 日报)══════════════════════════════════════════════════════════════

_SQL_LATEST = "SELECT max({dc}) AS d FROM {t}"
_SQL_COUNT_DAY = "SELECT count(*) AS n FROM {t} WHERE {dc} = %(d)s"


def _one(conn: Any, sql: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params or {})
        r = cur.fetchone()
        return dict(r) if r else {}


def _rows(conn: Any, sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params or {})
        return [dict(x) for x in cur.fetchall()]


def _table_exists(conn: Any, table: str) -> bool:
    r = _one(conn, "SELECT to_regclass(%(t)s) AS t", {"t": f"public.{table}"})
    return bool(r.get("t"))


def expected_status(rule: tuple[str, Any], n: int, ctx: dict[str, Any]) -> tuple[bool, str]:
    """(达标?, 期望描述)· 纯函数 · `ctx` 带同日 daily_quotes 行数 / iFinD U 池行数."""
    kind, arg = rule
    if kind == "ratio_quotes":
        q = int(ctx.get("quotes_n") or 0)
        need = int(q * float(arg)) if q else None
        return (
            need is None or n >= need,
            f"≥{need}(daily_quotes {q}×{arg})" if need else "daily_quotes 同日无行 · 不判",
        )
    if kind == "range":
        lo, hi = arg
        return (lo <= n <= hi, f"{lo}~{hi}")
    if kind == "ratio_limit_u":
        u = int(ctx.get("limit_u_n") or 0)
        need = int(u * float(arg)) if u else None
        return (
            need is None or n >= need,
            f"≥{need}(iFinD U 池 {u}×{arg})" if need else "iFinD U 池同日无行 · 不判",
        )
    return (True, "稀疏 · 0 合法")


def read_calibration(conn: Any, today: _dt.date | None = None) -> dict[str, Any]:
    """逐表最新数据日 / 当日行数 / 期望 + 四组核对读数(纯读 · 表未建按「未建」印)."""
    today = today or _dt.date.today()
    out: dict[str, Any] = {"today": today, "tables": [], "reconcile": {}}
    for spec in TABLE_SPECS:
        t, dc = spec["table"], spec["date_col"]
        if not _table_exists(conn, t):
            out["tables"].append({**spec, "exists": False})
            continue
        d = _one(conn, _SQL_LATEST.format(dc=dc, t=t)).get("d")
        n = 0
        ctx: dict[str, Any] = {}
        if d is not None:
            n = int(_one(conn, _SQL_COUNT_DAY.format(t=t, dc=dc), {"d": d}).get("n") or 0)
            if spec["rule"][0] == "ratio_quotes":
                ctx["quotes_n"] = _one(
                    conn,
                    "SELECT count(*) AS n FROM daily_quotes WHERE trade_date = %(d)s",
                    {"d": d},
                ).get("n")
            if spec["rule"][0] == "ratio_limit_u":
                ctx["limit_u_n"] = _one(
                    conn,
                    "SELECT count(*) AS n FROM limit_list_daily WHERE trade_date = %(d)s AND limit_status = 'U' AND source_vendor = 'ifind'",
                    {"d": d},
                ).get("n")
        ok, expect = expected_status(spec["rule"], n, ctx) if d is not None else (False, "无行")
        out["tables"].append(
            {**spec, "exists": True, "latest": d, "n": n, "ok": ok, "expect": expect}
        )
    # ① 涨停榜 vs iFinD 池(最近同时有行的日)
    try:
        if _table_exists(conn, "limit_list_ths_daily"):
            d = _one(
                conn,
                "SELECT max(t.trade_date) AS d FROM limit_list_ths_daily t "
                "WHERE EXISTS (SELECT 1 FROM limit_list_daily i WHERE i.trade_date = t.trade_date AND i.limit_status = 'U')",
            ).get("d")
            if d is not None:
                ths = _rows(
                    conn,
                    "SELECT code, tag, open_num, limit_amount FROM limit_list_ths_daily WHERE trade_date = %(d)s AND limit_type = '涨停池'",
                    {"d": d},
                )
                fi = _rows(
                    conn,
                    "SELECT code, up_stat, open_times, fd_amount FROM limit_list_daily WHERE trade_date = %(d)s AND limit_status = 'U'",
                    {"d": d},
                )
                out["reconcile"]["limit_pool"] = {"d": d, **reconcile_limit_pool(ths, fi)}
    except Exception as e:  # noqa: BLE001 · 一组核对失败不拖垮整段
        out["reconcile"]["limit_pool"] = {"error": f"{type(e).__name__}: {e!s:.80}"}
    # ② 游资 tushare vs iFinD 派系表
    try:
        if _table_exists(conn, "hot_money_detail_ts"):
            d = _one(
                conn,
                "SELECT max(t.trade_date) AS d FROM hot_money_detail_ts t "
                "WHERE EXISTS (SELECT 1 FROM hot_money_detail i WHERE i.trade_date = t.trade_date)",
            ).get("d")
            if d is not None:
                ts = _rows(
                    conn,
                    "SELECT code, hm_name, net_amount FROM hot_money_detail_ts WHERE trade_date = %(d)s",
                    {"d": d},
                )
                fi = _rows(
                    conn,
                    "SELECT code, hm_name, net_amount FROM hot_money_detail WHERE trade_date = %(d)s",
                    {"d": d},
                )
                out["reconcile"]["hot_money"] = {"d": d, **reconcile_hot_money(ts, fi)}
    except Exception as e:  # noqa: BLE001
        out["reconcile"]["hot_money"] = {"error": f"{type(e).__name__}: {e!s:.80}"}
    # ③ L2 首版 advisory 候选计数(最新日 · 全市场)
    try:
        if _table_exists(conn, "moneyflow_l2_daily"):
            d = _one(conn, "SELECT max(trade_date) AS d FROM moneyflow_l2_daily").get("d")
            if d is not None:
                r = _one(
                    conn,
                    f"""
                    WITH w AS (
                        SELECT code, trade_date, buy_elg_amount, sell_elg_amount,
                               ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
                        FROM moneyflow_l2_daily WHERE trade_date <= %(d)s
                    ),
                    s AS (
                        SELECT code,
                               bool_and(sell_elg_amount > buy_elg_amount) FILTER (WHERE rn <= {L2_DISTRIBUTE_MIN_DAYS}) AS dist,
                               count(*) FILTER (WHERE rn <= {L2_DISTRIBUTE_MIN_DAYS}) AS n3,
                               max(CASE WHEN rn = 1 AND GREATEST(buy_elg_amount, sell_elg_amount) > 0
                                        THEN LEAST(buy_elg_amount, sell_elg_amount) / GREATEST(buy_elg_amount, sell_elg_amount) END) AS wash
                        FROM w GROUP BY code
                    )
                    SELECT count(*) FILTER (WHERE dist AND n3 = {L2_DISTRIBUTE_MIN_DAYS}) AS distribute_n,
                           count(*) FILTER (WHERE wash >= {L2_WASH_RATIO_HI}) AS wash_n,
                           count(*) FILTER (WHERE n3 = {L2_DISTRIBUTE_MIN_DAYS}) AS eval_n,
                           count(*) AS codes_n
                    FROM s
                    """,
                    {"d": d},
                )
                out["reconcile"]["l2"] = {"d": d, **r}
    except Exception as e:  # noqa: BLE001
        out["reconcile"]["l2"] = {"error": f"{type(e).__name__}: {e!s:.80}"}
    # ⑤ W5 · 筹码(tushare 分位表最新日 · 每价位明细码数 / 行数 + 回滚期的 iFinD 同日对账)
    #    W8:统计在 `reconcile_chips`(纯函数 · 对账测试 test_vendor_parity_chip_cost_tushare_daily 钉)· SQL 只取配对行
    #    🔴 2026-11-06 筹码换源(用户 11-06 拍板):iFinD 问财筹码两班停用(回滚期至 2026-12-06)⇒ 之后没有同日配对,
    #       本段照印明细码数(`pending_work #1102` 那类「明细只到 1/3 码」就从这一行看出来),对账半句印「iFinD 已停 · 无配对」;
    #       回滚期满随 `ifind_chips` / `chip_distribution_daily` 一起进删除提议(铁律 53)。
    try:
        if _table_exists(conn, "chip_cost_tushare_daily"):
            pairs: list[dict[str, Any]] = []
            if _table_exists(conn, "chip_distribution_daily"):
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(
                        """
                        WITH d AS (SELECT max(trade_date) AS d FROM chip_cost_tushare_daily)
                        SELECT a.code, a.winner_rate AS wr_ts, b.winner_rate AS wr_ifind, d.d
                        FROM chip_cost_tushare_daily a
                        JOIN chip_distribution_daily b ON b.code = a.code AND b.trade_date = a.trade_date AND b.source_vendor = 'ifind'
                        CROSS JOIN d
                        WHERE a.trade_date = d.d AND a.winner_rate IS NOT NULL AND b.winner_rate IS NOT NULL
                        """
                    )
                    pairs = [dict(x) for x in cur.fetchall()]
            latest = _one(conn, "SELECT max(trade_date) AS d FROM chip_cost_tushare_daily")
            r = reconcile_chips(pairs) if pairs else {"n": 0, "ifind_stopped": True}
            r["d"] = pairs[0]["d"] if pairs else (latest or {}).get("d")
            if r["d"] is not None:
                dist = _one(
                    conn,
                    "SELECT count(*) AS dist_rows, count(DISTINCT code) AS dist_codes "
                    "FROM chip_dist_tushare_daily WHERE trade_date = %(d)s",
                    {"d": r["d"]},
                )
                r.update(dist or {})
                out["reconcile"]["chips"] = r
    except Exception as e:  # noqa: BLE001
        out["reconcile"]["chips"] = {"error": f"{type(e).__name__}: {e!s:.80}"}
    # ⑥ W7 · 技术因子过热计数(三因子截面分位 ≥ 线的个数 ≥ MIN_HITS · 只印 · 不减分)
    try:
        if _table_exists(conn, "tech_factor_daily"):
            r = _one(
                conn,
                f"""
                WITH {tech_date_cte("CURRENT_DATE")},
                t AS (
                    SELECT code,
                           PERCENT_RANK() OVER (ORDER BY rsi_24) AS a,
                           PERCENT_RANK() OVER (ORDER BY mtm) AS b,
                           PERCENT_RANK() OVER (ORDER BY brar_ar) AS c
                    FROM tech_factor_daily, dd
                    WHERE trade_date = dd.d AND rsi_24 IS NOT NULL AND mtm IS NOT NULL AND brar_ar IS NOT NULL
                ),
                h AS (SELECT code, (a >= {TECH_CHASE_PCTILE})::int + (b >= {TECH_CHASE_PCTILE})::int + (c >= {TECH_CHASE_PCTILE})::int AS hits FROM t),
                pool AS (SELECT code FROM holdings WHERE closed_at IS NULL UNION SELECT code FROM candidate_pool WHERE removed_at IS NULL)
                SELECT (SELECT d FROM dd) AS d, count(*) AS n,
                       count(*) FILTER (WHERE hits >= {TECH_CHASE_MIN_HITS}) AS chase_n,
                       count(*) FILTER (WHERE hits = 3) AS chase3_n,
                       count(*) FILTER (WHERE hits >= {TECH_CHASE_MIN_HITS} AND code IN (SELECT code FROM pool)) AS pool_hit_n
                FROM h
                """,
            )
            if r:
                out["reconcile"]["tech"] = r
    except Exception as e:  # noqa: BLE001
        out["reconcile"]["tech"] = {"error": f"{type(e).__name__}: {e!s:.80}"}
    # ④ 交易所异动:近 N 交易日异动 / 在榜 · 持仓 ∪ 候选命中
    try:
        if _table_exists(conn, "exchange_alert_daily"):
            r = _one(
                conn,
                """
                WITH win AS (
                    SELECT min(trade_date) AS d0 FROM (
                        SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date <= %(today)s
                        ORDER BY trade_date DESC LIMIT %(n)s) t
                ),
                pool AS (
                    SELECT code FROM holdings WHERE closed_at IS NULL
                    UNION SELECT code FROM candidate_pool WHERE removed_at IS NULL
                ),
                hits AS (
                    SELECT e.code, e.kind FROM exchange_alert_daily e, win
                    WHERE (e.kind IN ('shock', 'high_shock') AND e.trade_date >= win.d0)
                       OR (e.kind = 'alert' AND e.trade_date <= %(today)s AND COALESCE(e.period_end, %(today)s) >= %(today)s)
                )
                SELECT count(*) FILTER (WHERE kind = 'shock') AS shock_n,
                       count(*) FILTER (WHERE kind = 'high_shock') AS high_shock_n,
                       count(*) FILTER (WHERE kind = 'alert') AS alert_n,
                       count(DISTINCT code) FILTER (WHERE code IN (SELECT code FROM pool)) AS pool_hit_n
                FROM hits
                """,
                {"today": today, "n": EXCHANGE_ALERT_LOOKBACK_TD},
            )
            out["reconcile"]["alerts"] = r
    except Exception as e:  # noqa: BLE001
        out["reconcile"]["alerts"] = {"error": f"{type(e).__name__}: {e!s:.80}"}
    return out


def render_lines(data: dict[str, Any] | None) -> tuple[list[str], str]:
    """18:20 日报「W3 校准」段(纯函数)· 返 (行, 严重度 ok / warn / bad)· 0 行印出来 · 未建 / 无行与不达标分开印."""
    if not data:
        return (["──────────\n【W3 校准】⚪ 读口没读成 · 不是「全达标」"], "warn")
    today = data.get("today")
    sev = "ok"
    lines: list[str] = []
    for t in data.get("tables") or []:
        cn = t["cn"]
        if not t.get("exists"):
            lines.append(f"　· 🔴 {cn}:表 `{t['table']}` 未建(0271 未跑)")
            sev = "bad"
            continue
        d, n = t.get("latest"), int(t.get("n") or 0)
        if d is None:
            lines.append(f"　· 🔴 {cn}:表空(从未灌过 · 期望 {t['expect']})")
            sev = "bad"
            continue
        stale = ""
        if today and isinstance(d, _dt.date) and (today - d).days > 4:
            stale = " ⚠️ 超 4 天未更新"
            sev = "warn" if sev == "ok" else sev
        flag = "✅" if t.get("ok") else "⚠️"
        if not t.get("ok"):
            sev = "warn" if sev == "ok" else sev
        lines.append(f"　· {flag} {cn}:数据日 {d} · {n} 行 / 期望 {t['expect']}{stale}")
    rc = data.get("reconcile") or {}
    lp = rc.get("limit_pool")
    if lp:
        if "error" in lp:
            lines.append(f"　· ⚠️ 涨停榜核对:没读成({lp['error']})")
        else:
            lines.append(
                f"　· 涨停榜 vs iFinD 池 @{lp['d']}:同花顺 {lp['n_ths']} / iFinD U {lp['n_ifind']} / 交集 {lp['n_both']}"
                f" · 封单额一致 {lp['fd_eq']}/{lp['fd_cmp']} · 板数一致 {lp['boards_eq']}/{lp['boards_cmp']}"
                f" · 开板次数一致 {lp['open_eq']}/{lp['open_cmp']}(两家口径不同 · 只印)"
                + (f" · 只在同花顺 {lp['only_ths']}" if lp.get("only_ths") else "")
                + (f" · 只在 iFinD {len(lp['only_ifind'])} 只" if lp.get("only_ifind") else "")
            )
            if lp["fd_cmp"] and lp["fd_eq"] < lp["fd_cmp"]:
                sev = "warn" if sev == "ok" else sev
    hm = rc.get("hot_money")
    if hm:
        if "error" in hm:
            lines.append(f"　· ⚠️ 游资核对:没读成({hm['error']})")
        else:
            lines.append(
                f"　· 游资 tushare vs iFinD @{hm['d']}:tushare {hm['n_ts_rows']} 行 / {hm['n_ts_keys']} 键 · iFinD {hm['n_ifind_rows']} 行"
                f" · 交集 {hm['n_both']} · 净额一致(±1%) {hm['net_eq']}/{hm['n_both']}"
                + (f" · tushare 独有派系 {hm['ts_only_hm']}" if hm.get("ts_only_hm") else "")
            )
    l2 = rc.get("l2")
    if l2:
        if "error" in l2:
            lines.append(f"　· ⚠️ L2 读数:没读成({l2['error']})")
        else:
            lines.append(
                f"　· L2 advisory 候选 @{l2['d']}(只印不闸):特大卖>买连续 ≥{L2_DISTRIBUTE_MIN_DAYS} 日 {l2['distribute_n']} 只"
                f"(可判 {l2['eval_n']}/{l2['codes_n']} · 历史不足 {L2_DISTRIBUTE_MIN_DAYS} 日的不判)· 对倒比 ≥{L2_WASH_RATIO_HI} {l2['wash_n']} 只"
            )
    ch = rc.get("chips")
    if ch:
        if "error" in ch:
            lines.append(f"　· ⚠️ 筹码核对:没读成({ch['error']})")
        elif ch.get("ifind_stopped"):
            lines.append(
                f"　· 筹码 @{ch.get('d')}(tushare 单写 · 2026-11-06 换源 · iFinD 问财筹码已停 ⇒ 无同日对账):"
                f"每价位明细 {ch.get('dist_codes')} 码 / {ch.get('dist_rows')} 行(观察面)"
            )
        else:
            _corr = ch.get("corr_wr")
            lines.append(
                f"　· 筹码 tushare vs iFinD @{ch.get('d')}(两套模型 · 只印不互换):同日双有 {ch.get('n')} 码 · 获利盘相关 "
                f"{'—' if _corr is None else f'{float(_corr):.3f}'} · 中位差 {'—' if ch.get('med_diff') is None else f'{float(ch["med_diff"]):+.1f}pp'}"
                f" · |差| 中位 {'—' if ch.get('med_abs') is None else f'{float(ch["med_abs"]):.1f}pp'}"
                f" · 每价位明细 {ch.get('dist_codes')} 码 / {ch.get('dist_rows')} 行(观察面)"
            )
    te = rc.get("tech")
    if te:
        if "error" in te:
            lines.append(f"　· ⚠️ 技术因子:没读成({te['error']})")
        else:
            lines.append(
                f"　· 技术因子追高读数 @{te.get('d')}(RSI24 / MTM / BRAR-AR 截面分位 ≥{TECH_CHASE_PCTILE:.0%} 的个数 · 只印不闸):"
                f"可判 {te.get('n')} · ≥{TECH_CHASE_MIN_HITS}/3 命中 {te.get('chase_n')} 只(3/3 {te.get('chase3_n')})"
                f" · 持仓 ∪ 候选命中 {te.get('pool_hit_n')}(红旗 advisory `tech_chase` · 预裁 `risk_penalty` 同一把尺)"
            )
    al = rc.get("alerts")
    if al:
        if "error" in al:
            lines.append(f"　· ⚠️ 交易所异动:没读成({al['error']})")
        else:
            lines.append(
                f"　· 交易所异动(近 {EXCHANGE_ALERT_LOOKBACK_TD} 交易日 · 在榜按窗判):异动 {al['shock_n']} · 严重异动 {al['high_shock_n']}"
                f" · 重点监控在榜 {al['alert_n']} · 持仓 ∪ 候选命中 {al['pool_hit_n']} 只(红旗 advisory `exchange_alert` · 上桌必答不闸)"
            )
    head = {"ok": "✅", "warn": "⚠️", "bad": "🔴"}[sev]
    return (
        [
            f"──────────\n【W3 校准】{head} 八项 tushare 新维度 · 每表每日行数 = 期望(能为假 · DEC-246 · 首版 advisory 只印 · 不进动作闸)",
            *lines,
        ],
        sev,
    )


__all__ = [
    "SQL_TECH_PR",
    "TECH_CHASE_MIN_HITS",
    "TECH_CHASE_PCTILE",
    "tech_chase_hits",
    "observation_ts_codes",
    "to_ts_code",
    "EXCHANGE_ALERT_LOOKBACK_TD",
    "L2_DISTRIBUTE_MIN_DAYS",
    "L2_WASH_RATIO_HI",
    "TABLE_SPECS",
    "basket_passive_flow",
    "expected_status",
    "l2_distribute_streak",
    "l2_reading",
    "l2_wash_ratio",
    "parse_ifind_up_stat",
    "parse_ths_boards",
    "read_calibration",
    "reconcile_hot_money",
    "reconcile_limit_pool",
    "render_lines",
    "render_tdx_board_lines",
    "tdx_board_cross_section",
]
