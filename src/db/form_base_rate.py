"""标准基率工具 · 取数(DEC-309 · 2026-10-27 · 只读 · 0-LLM)—— 「这种形态的票,次日 / T+5 历史上怎么走」

统计口径单一真相 = `src/analytics/base_rate.py`(独立信号日 · 持有期重叠校正 t · 小样本线)。本模块只取数 · 分组 · 调统计。
读方:MCP `query_form_base_rate`(庭 / 研判场 / 作战台 / 投研对话 —— 🔴 基率只认本工具,临时 SQL 算的不作依据 · DEC-309 ②)·
盘中买入指令卡「次日分布」行(DEC-309 ③ · `desk_act`)。

## 口径

- 信号日 D 的条件(全部可选 · 不给 = 不限):板幅 `board`(10cm / 20cm · 按代码前缀 · 北交所不收)· D−1 连板数
  `prev_boards`(`limit_list_daily` U 行 `limit_times` · 0 = D−1 未涨停)· D 涨幅带 `pct_lo / pct_hi`(前复权收盘对前收)·
  D 是否封板 `sealed`(D 在 `limit_list_daily` 为 U)· D 收盘在当日振幅里的位置 `close_pos_lo / close_pos_hi`(0~1)·
  D 一致看多形态 `form`(`stock_consensus_daily.form`)· D−1 跌停 `prev_limit_down` · D 开盘缺口 `gap_lo / gap_hi`(前复权开盘对
  D−1 收盘 %)· D−2 连板下限 `prev2_boards_min` · D 下探收回 `dip_reclaim`(最低破 D−1 最低 ∧ 收盘 ≥ D−1 收盘)· 事件反应日 `event`
  (`EVENTS` 闭集 · 定义与数据起点见该常量注释 · 2026-10-28 #1020)。
- **入场 = D 收盘**(盘中买单用这一口径近似:买在 D 盘中、D 收盘才算「当天」结束;T+1 当天卖不了 ⇒ 第一个能卖的是 D+1 开盘)。
- 读数:D+1 开盘 / 最高 / 最低 / 收盘相对 D 收盘(持有 1 日 · 无重叠)· T+3 / T+5 收盘(持有 3 / 5 日 · 重叠校正)。
- 前复权(`adj_factor` 乘价)· 剔停牌(D、D+1 都要真成交;T+3 / T+5 要求序号恰好相隔,中间断档的样本不算)。
- D+1 一字跌停(开 = 高 = 低 且低于 D 收盘)在「次日开盘」里照算 —— 那是真实的卖不掉,不剔。
- 🔴 **收盘位置只对 D 有振幅的日子有定义**(全盘复盘 M013 / M138 · 2026-12-04):D 最高 = 最低(一字板 · 开高低收同价)当天没有振幅,
  给了 `close_pos_lo / close_pos_hi` 条件时**不计入**(原写法把它记成 1 = 收在最高 ⇒「主板跌 5% ~ 10% 收在振幅上半」2,721 行里约六成
  是一字跌停,次日收盘均值 −2.76% / T+5 −6.12%;剔掉后 −0.74% / −0.45% 量级)。不给收盘位置条件时一字日照常进样本。

## 本模块无法区分的情况

① 盘中买单的真实入场价 ≠ D 收盘(D 收盘前还有一段);用 D 收盘近似会把 D 尾盘涨跌算进「次日」之外 —— 卡面写明「以 D 收盘近似」。
② 条件只到日线粒度(没有分时承接 / 大单 / 十档),同形态里资金意图不同的票被混在一起 —— 这正是「基率只作背景、买卖按资金意图」的原因。
③ 财报事件只有公告日期没有时刻 ⇒ 一律当盘后披露,盘前披露的那几份反应日晚一天;「对预告区间」只认报告公告前最近一份带上下限的预告,
  没发预告的票不进这三类(样本 ≠ 全部财报)。
④ `dip_reclaim` / `prev2_boards_min` 是票级形态,不知道这只票是不是它那条线的龙头 —— 「龙头断板次日」由调用方用 `prev2_boards_min`
  的板数近似(线级归属看 `query_line_attribution`)。
⑤ 历史 ST 认不出 ⇒ 样本不剔 ST(M013 那半做不了 · 缺数据):`limit_list_daily.stock_name` 是现名回填、`stk_limit_daily` 2026-06-10 起才有,
  2026-07-06 起主板 ST 也是 10% 涨跌幅 ⇒ 按涨跌幅宽度也分不出;要剔得先有逐日 ST 名单(数据缺位 · 交 Code 会话补源)。
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from datetime import date
from typing import Any

from psycopg.rows import dict_row

from src.analytics.base_rate import fmt_stat, summarize_agg
from src.analytics.consensus import CONSENSUS_FORMS
from src.core.logging import get_logger

logger = get_logger("db")

#: 样本起点(`daily_quotes` 2024-01-02 起)
SAMPLE_FLOOR = date(2024, 1, 2)
#: 次日最高的「触到」阈值(小数)· 只印占比不判
HIT_THRESHOLDS: tuple[float, ...] = (0.03, 0.05, 0.07)
#: 一字形态容差(开高低同价)
_FLAT_EPS = 1e-9
#: D 收盘在当日振幅里的位置(0 = 收在最低 · 1 = 收在最高)· 🔴 M013 / M138:最高 = 最低(一字板)没有振幅 ⇒ NULL ⇒ 收盘位置条件
#:   不计这一天(原 `ELSE 1` 把一字跌停记成「收在最高」,逆向账三处引用的错基率就是这么来的)
_CLOSE_POS_SQL = "(CASE WHEN w.h > w.l THEN (w.c - w.l) / (w.h - w.l) END)"

#: 六格读数:(返回键, SQL 列, 持有交易日数, 触到阈值)
_READINGS: tuple[tuple[str, str, int, tuple[float, ...]], ...] = (
    ("next_open", "r_open", 1, ()),
    ("next_high", "r_high", 1, HIT_THRESHOLDS),
    ("next_low", "r_low", 1, ()),
    ("next_close", "r_close", 1, ()),
    ("t3", "r_t3", 3, ()),
    ("t5", "r_t5", 5, ()),
)
#: 最近秩下标 round(x)(五成双 · 与 Python `round` 同 —— `summarize` 的 p25 / p75 就是这样取的)
_HALF_EVEN_IDX = (
    "(CASE WHEN {x} - floor({x}) = 0.5 THEN floor({x}) + mod(floor({x}), 2) ELSE round({x}) END)"
)

_BOARD_PREFIX_SQL = {
    "20cm": "(q.code LIKE '30%%' OR q.code LIKE '68%%')",
    "10cm": "(q.code LIKE '60%%' OR q.code LIKE '00%%')",
}

#: 事件日条件(`event` · 闭集 · 2026-10-28 #1020)—— D = 事件之后的**第一个交易日**(反应日)。
#: 🔴 反应日口径:定期报告 / 业绩只有公告日期(`financial_statements.announcement_date` · 一份报告取最早一次)⇒ 一律按「盘后
#:    披露」算,反应日 = 公告日之后第一个交易日(盘前披露的少数那天其实就是反应日 —— 这类会晚一天,如实写在「无法区分」);
#:    监管工作函有发布时刻(`company_announcement.published_at`)⇒ 09:25 前发布的当天即反应日,之后发布的次一交易日。
#: 数据起点(现查 @2026-10-28):财报公告日 2023 起全(2024-01 起样本可用)· 业绩预告 2026-06 起 · 工作函标题 2026-08-24 起
#: ⇒ 后两类样本短,`small_sample` 会如实亮(只报方向),等数据攒起来自己变大 —— 不是攒够才上(DEC-226 / DEC-227)。
EVENTS: dict[str, str] = {
    "earnings_reaction": "财报反应日(定期报告公告后首个交易日)",
    "earnings_in_range": "财报反应日 · 归母净利落在预告区间内",
    "earnings_above_range": "财报反应日 · 归母净利高于预告上限",
    "earnings_below_range": "财报反应日 · 归母净利低于预告下限",
    "regulatory_letter": "收到交易所监管工作函后首个交易日",
    # 业绩预告公告后首个交易日 · 按预告类型分两组(`earnings_forecast.forecast_type` · 2026-06 起)
    "forecast_up": "业绩预告(预增 / 略增 / 扭亏 / 续盈 / 减亏)公告后首个交易日",
    "forecast_down": "业绩预告(预减 / 略减 / 首亏 / 续亏 / 增亏)公告后首个交易日",
    # 公告标题分类(`announcement_event_history` · 全市场 2024-01 起 · 2026-11-01 #1022)
    "holder_buy_plan": "控股股东 / 实控人增持计划披露后首个交易日",
    "holder_buy_progress": "控股股东 / 实控人增持进展披露后首个交易日",
    "holder_buy_done": "控股股东 / 实控人增持完成披露后首个交易日",
    "holder_buy_stop": "控股股东 / 实控人增持终止披露后首个交易日",
    "placement_stop": "终止定增披露后首个交易日",
}
#: 标题分类事件(写方 `src/fetch/announcement_events.py` · 分类词表 `classify_title`)
_TITLE_EVENTS = frozenset(
    {
        "holder_buy_plan",
        "holder_buy_progress",
        "holder_buy_done",
        "holder_buy_stop",
        "placement_stop",
    }
)
#: 业绩预告类型分组(`EVENTS` forecast_up / forecast_down · 「不确定」与空类型不进任何一组)
_FORECAST_TYPES: dict[str, tuple[str, ...]] = {
    "forecast_up": ("预增", "略增", "扭亏", "续盈", "减亏"),
    "forecast_down": ("预减", "略减", "首亏", "续亏", "增亏"),
}

#: 财报首次公告(一份报告一行 · 取最早公告日 · 归母净利 万元)
_SQL_EV_REPORTS = """
  SELECT DISTINCT ON (code, report_period) code, report_period, announcement_date AS ad, net_profit AS np,
         (make_date(left(report_period, 4)::int, right(report_period, 1)::int * 3, 1)
            + interval '1 month' - interval '1 day')::date AS end_date
  FROM financial_statements
  WHERE announcement_date IS NOT NULL AND report_period ~ '^[0-9]{4}Q[1-4]$'
  ORDER BY code, report_period, announcement_date"""
#: 日历映射:任一自然日 → 它之后的第一个交易日
_SQL_EV_CAL = """
  SELECT gs::date AS day, (SELECT min(c.trade_date) FROM cal c WHERE c.trade_date > gs::date) AS next_td
  FROM generate_series((SELECT min(trade_date) FROM cal), (SELECT max(trade_date) FROM cal), interval '1 day') gs"""


def _event_cte(event: str) -> str:
    """`event` ⇒ `ev(code, trade_date)` CTE 正文(反应日 · 去重)."""
    if event == "regulatory_letter":
        # 回复函 / 中介机构核查意见是对工作函的回应,不是「收到」—— 只认交易所发出的那份
        return """
  SELECT DISTINCT a.code, m.next_td AS trade_date
  FROM company_announcement a
  JOIN cm m ON m.day = (COALESCE(a.published_at AT TIME ZONE 'Asia/Shanghai', a.ann_date + time '18:00')
                        - interval '9 hours 25 minutes')::date
  WHERE a.title ~ '监管工作函' AND a.title !~ '回复|核查意见|专项说明' AND m.next_td IS NOT NULL"""
    if event in _TITLE_EVENTS:
        # 巨潮披露日 T 已含 T−1 盘后发布 ⇒ 反应日 = 不早于披露日的第一个交易日(`cm.day` = 前一自然日)
        return f"""
  SELECT DISTINCT e.code, m.next_td AS trade_date
  FROM announcement_event_history e JOIN cm m ON m.day = e.ann_date - 1
  WHERE e.event = '{event}' AND m.next_td IS NOT NULL"""
    if event in _FORECAST_TYPES:
        types = ", ".join(f"'{t}'" for t in _FORECAST_TYPES[event])
        return f"""
  SELECT DISTINCT ef.code, m.next_td AS trade_date
  FROM earnings_forecast ef JOIN cm m ON m.day = ef.ann_date
  WHERE ef.forecast_type IN ({types}) AND m.next_td IS NOT NULL"""
    if event == "earnings_reaction":
        return f"""
  SELECT DISTINCT r.code, m.next_td AS trade_date
  FROM ({_SQL_EV_REPORTS}) r JOIN cm m ON m.day = r.ad WHERE m.next_td IS NOT NULL"""
    cmp_sql = {
        "earnings_in_range": "r.np BETWEEN least(f.lo, f.hi) AND greatest(f.lo, f.hi)",
        "earnings_above_range": "r.np > greatest(f.lo, f.hi)",
        "earnings_below_range": "r.np < least(f.lo, f.hi)",
    }[event]
    # 预告 = 该报告期、报告公告日(含)之前最近一份带上下限的业绩预告(同口径归母净利 · 万元)
    return f"""
  SELECT DISTINCT r.code, m.next_td AS trade_date
  FROM ({_SQL_EV_REPORTS}) r
  JOIN LATERAL (
    SELECT ef.net_profit_min_wan AS lo, ef.net_profit_max_wan AS hi FROM earnings_forecast ef
    WHERE ef.code = r.code AND ef.end_date = r.end_date AND ef.ann_date <= r.ad
      AND ef.net_profit_min_wan IS NOT NULL AND ef.net_profit_max_wan IS NOT NULL
    ORDER BY ef.ann_date DESC LIMIT 1
  ) f ON true
  JOIN cm m ON m.day = r.ad
  WHERE r.np IS NOT NULL AND m.next_td IS NOT NULL AND {cmp_sql}"""


@dataclass(frozen=True)
class FormCond:
    """信号日条件(全部可选)."""

    board: str | None = None
    prev_boards: int | None = None
    pct_lo: float | None = None
    pct_hi: float | None = None
    sealed: bool | None = None
    close_pos_lo: float | None = None
    close_pos_hi: float | None = None
    form: str | None = None
    # ── 2026-10-28 #1020(10-27 夜研判场 6 席因缺这几类条件把基率写成 unknown)──
    prev_limit_down: bool | None = None
    gap_lo: float | None = None
    gap_hi: float | None = None
    prev2_boards_min: int | None = None
    dip_reclaim: bool | None = None
    event: str | None = None

    def errors(self) -> list[str]:
        errs: list[str] = []
        if self.board is not None and self.board not in _BOARD_PREFIX_SQL:
            errs.append(f"board ∈ {sorted(_BOARD_PREFIX_SQL)} · 收到 {self.board!r}")
        if self.prev_boards is not None and not (0 <= int(self.prev_boards) <= 15):
            errs.append("prev_boards ∈ [0, 15](0 = D−1 未涨停)")
        if self.prev2_boards_min is not None and not (1 <= int(self.prev2_boards_min) <= 15):
            errs.append("prev2_boards_min ∈ [1, 15](D−2 连板数下限)")
        if self.event is not None and self.event not in EVENTS:
            errs.append(f"event ∈ {list(EVENTS)} · 收到 {self.event!r}")
        for a, b, name in (
            (self.pct_lo, self.pct_hi, "pct"),
            (self.close_pos_lo, self.close_pos_hi, "close_pos"),
            (self.gap_lo, self.gap_hi, "gap"),
        ):
            if a is not None and b is not None and float(a) > float(b):
                errs.append(f"{name}_lo {a} > {name}_hi {b}")
        for v in (self.close_pos_lo, self.close_pos_hi):
            if v is not None and not 0 <= float(v) <= 1:
                errs.append("close_pos_lo / close_pos_hi ∈ [0, 1]")
        # 2026-10-27 夜:形态名不在闭集时原样进 SQL ⇒ 扫两年日线约 107 s 后报「无样本」(读起来像「这种形态没出现过」)。
        # 买法名(`consensus_absorb` / `lock_reseal` …)与形态名(absorb / lock …)长得像,庭顺手传错是现实风险
        if self.form is not None and self.form not in CONSENSUS_FORMS:
            errs.append(
                f"form ∈ {list(CONSENSUS_FORMS)}(D 一致看多形态 · 不是买法名)· 收到 {self.form!r}"
            )
        if all(getattr(self, f.name) is None for f in fields(self)):
            errs.append("至少给一个条件(全市场无条件基率没有意义)")
        return errs

    def label(self) -> str:
        bits: list[str] = []
        if self.board:
            bits.append(self.board)
        if self.prev_boards is not None:
            bits.append("D−1 未涨停" if self.prev_boards == 0 else f"D−1 {self.prev_boards} 板")
        if self.pct_lo is not None or self.pct_hi is not None:
            bits.append(
                f"D 涨幅 {'-∞' if self.pct_lo is None else format(self.pct_lo, '+.1f')}~"
                f"{'+∞' if self.pct_hi is None else format(self.pct_hi, '+.1f')}%"
            )
        if self.sealed is not None:
            bits.append("D 封板" if self.sealed else "D 未封板")
        if self.close_pos_lo is not None or self.close_pos_hi is not None:
            bits.append(
                f"收在振幅 {self.close_pos_lo or 0:.0%}~{self.close_pos_hi if self.close_pos_hi is not None else 1:.0%}"
                "(一字日不计)"
            )
        if self.form:
            bits.append(f"形态 {self.form}")
        if self.prev2_boards_min is not None:
            bits.append(f"D−2 ≥{self.prev2_boards_min} 板")
        if self.prev_limit_down is not None:
            bits.append("D−1 跌停" if self.prev_limit_down else "D−1 未跌停")
        if self.gap_lo is not None or self.gap_hi is not None:
            bits.append(
                f"D 开盘缺口 {'-∞' if self.gap_lo is None else format(self.gap_lo, '+.1f')}~"
                f"{'+∞' if self.gap_hi is None else format(self.gap_hi, '+.1f')}%"
            )
        if self.dip_reclaim is not None:
            bits.append("D 破 D−1 最低后收回 D−1 收盘" if self.dip_reclaim else "D 非下探收回")
        if self.event:
            bits.append(EVENTS[self.event])
        return " · ".join(bits)


def _sql(cond: FormCond) -> tuple[str, dict[str, Any]]:
    """一条 SQL 按信号日聚合六格前瞻收益 + 全样本三个分位(参数化 · 条件按需拼 WHERE · 只回几百行)."""
    p: dict[str, Any] = {"since": SAMPLE_FLOOR}
    board = (
        f"AND {_BOARD_PREFIX_SQL[cond.board]}"
        if cond.board
        else (f"AND ({_BOARD_PREFIX_SQL['10cm']} OR {_BOARD_PREFIX_SQL['20cm']})")
    )
    where: list[str] = ["w.prn = w.rn - 1", "w.rn1 = w.rn + 1"]
    if cond.pct_lo is not None:
        where.append("(w.c / w.pc - 1) * 100 >= %(pct_lo)s")
        p["pct_lo"] = float(cond.pct_lo)
    if cond.pct_hi is not None:
        where.append("(w.c / w.pc - 1) * 100 <= %(pct_hi)s")
        p["pct_hi"] = float(cond.pct_hi)
    if cond.close_pos_lo is not None:
        where.append(f"{_CLOSE_POS_SQL} >= %(cp_lo)s")
        p["cp_lo"] = float(cond.close_pos_lo)
    if cond.close_pos_hi is not None:
        where.append(f"{_CLOSE_POS_SQL} <= %(cp_hi)s")
        p["cp_hi"] = float(cond.close_pos_hi)
    if cond.sealed is not None:
        where.append("w.u" if cond.sealed else "NOT w.u")
    if cond.prev_boards is not None:
        if int(cond.prev_boards) == 0:
            where.append("NOT w.pu")
        else:
            where.append("w.put = %(pb)s")
            p["pb"] = int(cond.prev_boards)
    if cond.form:
        where.append("w.form = %(form)s")
        p["form"] = str(cond.form)
    if cond.prev_limit_down is not None:
        where.append("w.pdn" if cond.prev_limit_down else "NOT w.pdn")
    if cond.gap_lo is not None:
        where.append("(w.o / w.pc - 1) * 100 >= %(gap_lo)s")
        p["gap_lo"] = float(cond.gap_lo)
    if cond.gap_hi is not None:
        where.append("(w.o / w.pc - 1) * 100 <= %(gap_hi)s")
        p["gap_hi"] = float(cond.gap_hi)
    if cond.prev2_boards_min is not None:
        where.append("w.prn2 = w.rn - 2 AND w.put2 >= %(p2b)s")
        p["p2b"] = int(cond.prev2_boards_min)
    if cond.dip_reclaim is not None:
        dip = "(w.l < w.pl AND w.c >= w.pc)"
        where.append(dip if cond.dip_reclaim else f"NOT {dip}")
    if cond.event:
        where.append("w.evt")
    # 🔴 2026-10-28 #1020:原写法在窗口之后再 JOIN 日历(取 D−1 日期)与两次 limit_list_daily,规划器把窗口过滤后的
    #    行数估成几十行 ⇒ 对每一行嵌套扫一遍日历 + 两次索引查找(10cm 首板未封 207 万行 × 663 日 ≈ 14 亿次比较 · SQL 本身 128 s ·
    #    MCP 120 s 超时)。涨停与形态在窗口之前按 (code, trade_date) 一次哈希连上,D−1 的涨停读 lag —— 「D−1 = 该票上一行」
    #    由 `prn = rn − 1` 保证,与原「日历上一日」同义。
    #    再把聚合下推到 SQL(按信号日的行数 / 和 / 正收益数 / 触阈值数 + 全样本三个分位),只回几百行。
    for j, th in enumerate(HIT_THRESHOLDS):
        p[f"th{j}"] = float(th)
    day_cols: list[str] = []
    q_cols: list[str] = []
    for _key, col, _h, ths in _READINGS:
        day_cols.append(
            f"count({col}) AS n_{col}, sum({col}) AS s_{col}, count(*) FILTER (WHERE {col} > 0) AS p_{col}"
        )
        day_cols.extend(
            f"count(*) FILTER (WHERE {col} >= %(th{j})s) AS h{j}_{col}" for j in range(len(ths))
        )
        k25, k75 = (
            _HALF_EVEN_IDX.format(x=f"({fr} * (nn.n_{col} - 1))") for fr in ("0.25", "0.75")
        )
        q_cols.append(
            f"(SELECT ARRAY[percentile_disc((({k25} + 0.5) / nn.n_{col})::float8) WITHIN GROUP (ORDER BY s.{col}),"
            f" percentile_cont(0.5) WITHIN GROUP (ORDER BY s.{col}),"
            f" percentile_disc((({k75} + 0.5) / nn.n_{col})::float8) WITHIN GROUP (ORDER BY s.{col})]"
            f" FROM sig s CROSS JOIN nn WHERE s.{col} IS NOT NULL GROUP BY nn.n_{col}) AS q_{col}"
        )
    ev_ctes = (
        f"cm AS ({_SQL_EV_CAL}\n),\nev AS ({_event_cte(cond.event)}\n),\n" if cond.event else ""
    )
    sql = f"""
WITH cal AS (
  SELECT trade_date, row_number() OVER (ORDER BY trade_date) AS rn
  FROM (SELECT DISTINCT trade_date FROM daily_quotes WHERE trade_date >= %(since)s) t
),
{ev_ctes}q AS (
  SELECT q.code, c.trade_date, c.rn,
         q.open * COALESCE(q.adj_factor, 1) AS o, q.high * COALESCE(q.adj_factor, 1) AS h,
         q.low * COALESCE(q.adj_factor, 1) AS l, q.close * COALESCE(q.adj_factor, 1) AS c,
         COALESCE(lu.limit_status = 'U', false) AS u, CASE WHEN lu.limit_status = 'U' THEN lu.limit_times END AS ut,
         COALESCE(lu.limit_status = 'D', false) AS dn{", sc.form AS form" if cond.form else ""}{", ev.code IS NOT NULL AS evt" if cond.event else ""}
  FROM daily_quotes q JOIN cal c ON c.trade_date = q.trade_date
  LEFT JOIN limit_list_daily lu ON lu.code = q.code AND lu.trade_date = q.trade_date
  {"LEFT JOIN stock_consensus_daily sc ON sc.code = q.code AND sc.trade_date = q.trade_date" if cond.form else ""}
  {"LEFT JOIN ev ON ev.code = q.code AND ev.trade_date = q.trade_date" if cond.event else ""}
  WHERE q.volume > 0 AND q.amount > 0 AND q.open > 0 AND q.close > 0 {board}
),
w AS (
  SELECT trade_date, rn, o, h, l, c, u{", form" if cond.form else ""}{", evt" if cond.event else ""},
         lag(c) OVER p AS pc, lag(l) OVER p AS pl, lag(rn) OVER p AS prn, lag(u) OVER p AS pu, lag(ut) OVER p AS put,
         lag(dn) OVER p AS pdn, lag(rn, 2) OVER p AS prn2, lag(ut, 2) OVER p AS put2,
         lead(rn) OVER p AS rn1, lead(o) OVER p AS o1, lead(h) OVER p AS h1, lead(l) OVER p AS l1,
         lead(c) OVER p AS c1, lead(rn, 3) OVER p AS rn3, lead(c, 3) OVER p AS c3,
         lead(rn, 5) OVER p AS rn5, lead(c, 5) OVER p AS c5
  FROM q WINDOW p AS (PARTITION BY code ORDER BY rn)
),
sig AS MATERIALIZED (
  SELECT w.trade_date, w.rn,
         (w.o1 / w.c - 1)::float8 AS r_open, (w.h1 / w.c - 1)::float8 AS r_high,
         (w.l1 / w.c - 1)::float8 AS r_low, (w.c1 / w.c - 1)::float8 AS r_close,
         (CASE WHEN w.rn3 = w.rn + 3 THEN w.c3 / w.c - 1 END)::float8 AS r_t3,
         (CASE WHEN w.rn5 = w.rn + 5 THEN w.c5 / w.c - 1 END)::float8 AS r_t5
  FROM w WHERE {" AND ".join(where)}
),
day AS (
  SELECT rn, min(trade_date) AS trade_date, {", ".join(day_cols)}
  FROM sig GROUP BY rn
),
nn AS (SELECT {", ".join(f"count({c}) AS n_{c}" for _k, c, _h, _t in _READINGS)} FROM sig),
qs AS (SELECT {", ".join(q_cols)})
SELECT day.*, qs.* FROM day CROSS JOIN qs ORDER BY day.rn
"""  # noqa: S608 · 拼的只有本模块常量与固定片段,值全走参数
    return sql, p


# rule:reading.base_rate_standard_tool(基率只认本工具 · DEC-309 ②)
def form_base_rate(conn: Any, cond: FormCond) -> dict[str, Any]:
    """条件 ⇒ {cond, label, caliber, next_open / next_high / next_low / next_close / t3 / t5 统计行, lines[印法]}.

    条件不合法 ⇒ ValueError;读库失败抛给调用方(MCP 读口转 ToolError · 卡面调用方自己兜)。
    """
    errs = cond.errors()
    if errs:
        raise ValueError("form_base_rate 条件不合法:" + ";".join(errs))
    sql, params = _sql(cond)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        days = [dict(r) for r in cur.fetchall()]

    out: dict[str, Any] = {
        "cond": asdict(cond),
        "label": cond.label(),
        "caliber": (
            "入场 = D 收盘(盘中买单以 D 收盘近似)· 前复权 · 剔停牌 · 独立单位 = 信号日 · "
            "T+3 / T+5 按持有期重叠校正 t(DEC-309 · `src/analytics/base_rate.py`)"
        ),
    }
    for key, col, horizon, ths in _READINGS:
        out[key] = summarize_agg(
            (
                (
                    d["trade_date"],
                    int(d["rn"]),
                    int(d[f"n_{col}"] or 0),
                    float(d[f"s_{col}"] or 0.0),
                    int(d[f"p_{col}"] or 0),
                    tuple(int(d[f"h{j}_{col}"] or 0) for j in range(len(ths))),
                )
                for d in days
            ),
            days[0][f"q_{col}"] if days else None,
            horizon,
            thresholds=ths,
        )
    out["lines"] = render_lines(out)
    return out


def render_lines(res: dict[str, Any]) -> list[str]:
    """卡面 / 终稿引用的标准印法(每格一行 · 小样本自带标)."""
    hi = res.get("next_high") or {}
    hit = " · ".join(f"触 {k} {v:.0f}%" for k, v in (hi.get("hit_pct") or {}).items())
    from src.core.veto_class import BASE_RATE_BACKGROUND_TAG

    # rule:reading.base_rate_background_only(群体基率行首标背景 · DEC-316)
    return [
        f"{BASE_RATE_BACKGROUND_TAG}同形态基率〔{res.get('label')}〕· {res.get('caliber')}",
        fmt_stat("次日开盘", res.get("next_open"), show_t=False),
        fmt_stat("次日最高", res.get("next_high"), show_t=False) + (f" · {hit}" if hit else ""),
        fmt_stat("次日收盘", res.get("next_close")),
        fmt_stat("T+5 收盘", res.get("t5")),
    ]


def compact_line(res: dict[str, Any] | None) -> str | None:
    """指令卡一行(DEC-309 ③):次日开盘中位 · 最高中位 · 触 +7% · 次日收盘均值与 t · T+5 均值与校正 t · 独立日数 · 小样本标."""
    if not res:
        return None
    from src.core.veto_class import BASE_RATE_BACKGROUND_TAG

    o, hi, c, t5 = (res.get(k) or {} for k in ("next_open", "next_high", "next_close", "t5"))
    if not o:
        return f"{BASE_RATE_BACKGROUND_TAG}同形态基率〔{res.get('label')}〕无样本"
    hit7 = (hi.get("hit_pct") or {}).get("+7%")
    small = any(bool(s.get("small_sample")) for s in (o, c, t5) if s)
    # rule:reading.base_rate_background_only(群体基率行首标背景 · DEC-316)
    s = (
        f"{BASE_RATE_BACKGROUND_TAG}同形态基率〔{res.get('label')} · 以今日收盘近似入场〕次日开盘中位 {float(o['median_pct']):+.2f}% · "
        f"最高中位 {float(hi.get('median_pct') or 0):+.2f}%"
        + (f"(触 +7% {hit7:.0f}%)" if hit7 is not None else "")
        + f" · 次日收盘均值 {float(c.get('mean_pct') or 0):+.2f}%(t {'—' if c.get('t') is None else format(float(c['t']), '+.1f')})"
    )
    if t5:
        s += f" · T+5 均值 {float(t5['mean_pct']):+.2f}%(校正 t {'—' if t5.get('t') is None else format(float(t5['t']), '+.1f')})"
    s += f" · 独立 {int(o['n_days'])} 日 / {int(o['n'])} 行"
    if small:
        from src.core.sample_size import SMALL_SAMPLE_LABEL

        s += f" · ⚠ {SMALL_SAMPLE_LABEL}"
    return s


__all__ = [
    "HIT_THRESHOLDS",
    "SAMPLE_FLOOR",
    "FormCond",
    "compact_line",
    "form_base_rate",
    "render_lines",
]
