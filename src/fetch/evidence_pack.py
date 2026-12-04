"""DEC-171 批1 ④ · 证据包七段 EOD 构建 job(20:08 build + 20:20 retry watchdog · 0 LLM 纯机械)

设计权威 = docs/redesign-2026-08/modules/design_D_datalayer.md §0/§1(七段字段表含「消费方」列 ·
渲染预算 ~800 字 · 缺失渲染「—(源缺)」)。范式复用 src/fetch/early_footprint.py 三层结构:
纯 SQL 常量(批量 WHERE code=ANY() + 窗口函数 · 禁逐票查)→ 纯函数 build_seg_*(可单测)→ run/job。

## 七段(design_D §1.1-1.7)

seg1 价格结构 / seg2 资金五源(60d 同源分位)/ seg3 筹码性格 / seg4 情绪适配 /
seg5 估值锚(引档案)/ seg6 事件日历(未来14天)/ seg7 历史对照(治 XXXXXX 式失忆)。

## 实况修正(2026-08-01 施工前真库核对 · 设计文档旧假设已被实查推翻)

- 公告 ⭐ **2026-08-29 B2**:§1.6 recent_ann 读 `company_announcement`(iFinD `report_query`
  官方公告 · 近3日 title≤3)· 原读 `cls_telegraph` 快讯是**代替品**,语义不同(新闻≠披露)·
  渲染标「源:财联社快讯(官方公告增量批2接)」。
- §1.4 phase_fit 轨道×相位×persona 联合桶在 decision_winrate_strata 尚不存在(现为单维分桶)
  → 批1 渲染「桶维未建·批2增维后启用」;§1.7 setup_winrate 已于 2026-10-07 撤出(DEC-272 · 判断类任务不读本系统历史胜率)
  (candidate_source 维 + holding_horizon 维)标「单维参考·联合桶批2」。
- sw_industry_valuation 表不存在 → 行业 PE 走 sw_industry_member(l1)JOIN sw_industry_daily。
- share_float_unlock 无市值列 → float_ratio(总股本口径)+ circ_pct(流通口径 · G-1 起
  LATERAL 现算,>15% 流通挂 ⚠️ 旗标);dividend_events.ex_date 为 text YYYYMMDD。
- 单位真核:daily_quotes.amount=元 · block premium_rate=小数(×100 为 %)· 资金流/两融/龙虎榜=元 ·
  chip winner_rate 已是 %。

## 缺失语义二分(design_D §0 原则3)

结构性零(真无事件 · 不降级):30日无 LHB/大宗=0 · 榜外=冷门 · 无预约=空列表 · 非两融=非标的。
null(源缺 · 段降级 + coverage 旗):资金流/筹码/persona/日频基础面缺行 → 渲染「—(源缺)」防 LLM 脑补。

## 失败模式(design_D §7)

- T 日上游缺(daily_quotes 当日行数 <3000)→ 用 T-1 数据出包 · 包头标「⚠ 数据日 T-1」· manifest note 记原因。
- 整体异常 → manifest FAILED + raise(registry 记 job_fail · L6 不裸吞)。
- 20:20 retry:manifest 非 READY → 重跑一次;仍非 READY 返 {"evidence_pack_failed": True}(registry 软失败告警)。
- degraded_n/total>30% → 返回 dict 带 {"quality_gate_warn": True}(不推卡 · registry 告警链兜)。

⚠️ DEC-171 钦定(2026-08-01)· 重大变更需用户当场拍板
   施工权威 = docs/redesign-2026-08/PROPOSAL.md + modules/design_D_datalayer.md
"""

from __future__ import annotations

import json
import re
from datetime import date as date_type
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import psycopg
from psycopg.rows import dict_row  # DEC-238 ⑤ 日历性质现查
from psycopg.types.json import Jsonb

from src.core.capital_flow import (  # PLAN 1.13 · 主力口径单一真相 · DEC-254 断供日补位
    DC_FILL_COUNT_SQL,
    DC_READ_VENDORS,
    FLOW_READ_VENDORS_SQL,
    MAIN_NET_INFLOW_SQL,
    dc_fill_note,
)
from src.core.logging import get_logger
from src.core.reading_calibers import (
    CHIP_RANGE_PCT_SQL,
    CHIP_READ_LOOKBACK_DAYS,
    LABEL_PACK_UNIVERSE,
    LABEL_VOL_RATIO_EXCHANGE,
    format_holders_trend,
    holders_trend,
    holders_trend_sql,
)
from src.core.time_utils import now_cn, today_cn
from src.core.veto_class import BASE_RATE_BACKGROUND_TAG
from src.db.consensus_forward import FRESH_MIN_ORGS
from src.db.consensus_forward import SQL_FORWARD_EPS as _SQL_FORWARD_EPS
from src.db.lhb_pg import HM_NON_HOT_SQL, HM_SEAT_SQL, hm_round_trip, is_three_day_reason, seat_sql
from src.db.pool import db_session
from src.db.reflections import REFLECTION_ORDER_SQL as _REFLECTION_ORDER_SQL
from src.db.reflections import serviceable_status_sql as _serviceable_status_sql
from src.fetch.etf_quote_fetch import NT_FLAGSHIP_CODES as _NT_FLAGSHIP_CODES
from src.fetch.tushare_dimensions import (  # W3 / W7 · DEC-246 / 248 · 纯函数读数与常量(不引 IO)
    EXCHANGE_ALERT_LOOKBACK_TD,
    SQL_TECH_PR,
    TECH_CHASE_MIN_HITS,
    l2_reading,
    tech_chase_hits,
)
from src.mcp_shared.date_keys import ROW_DATE_KEYS
from src.scheduler.registry import scheduled_job

_REFLECTION_STATUS_SQL = _serviceable_status_sql(True)

logger = get_logger("fetch")

# ── 宇宙复用:chip_persona 包(并行施工)· 契约 select_persona_universe(conn) -> list[dict]
#    每项 {code, name} · 已按优先级截断 ≤120。对方未完成时用同签名占位(极简 · 不实现优先级逻辑)。
_USING_UNIVERSE_PLACEHOLDER = False

try:
    from src.fetch.chip_persona import select_persona_universe
except ImportError:  # pragma: no cover - 对方包落地后此分支自动失效
    _USING_UNIVERSE_PLACEHOLDER = True

    _PLACEHOLDER_UNIVERSE_SQL = """
    WITH u AS (
        SELECT code, 0 AS prio, NULL::timestamptz AS ts FROM holdings WHERE closed_at IS NULL
        UNION ALL
        SELECT code, 1, added_at FROM candidate_pool WHERE removed_at IS NULL
    ),
    d AS (SELECT DISTINCT ON (code) code, prio, ts FROM u ORDER BY code, prio)
    SELECT d.code, s.name
    FROM d LEFT JOIN stocks s ON s.code = d.code
    ORDER BY d.prio, d.ts DESC NULLS LAST
    LIMIT 120
    """

    def select_persona_universe(  # type: ignore[no-redef]
        conn: psycopg.Connection[Any],
    ) -> list[dict[str, Any]]:
        """占位宇宙(持仓∪候选池 简选 ≤120)· chip_persona.select_persona_universe 落地后自动让位。"""
        logger.warning(
            "evidence_pack · chip_persona.select_persona_universe 未就绪 · "
            "使用批1占位宇宙(持仓∪候选池 · 无 persona 优先级)"
        )
        rows = conn.execute(_PLACEHOLDER_UNIVERSE_SQL).fetchall()
        return [{"code": str(r["code"]), "name": r.get("name")} for r in rows]


# ── 常量(钦定默认 · 实现层可调 · 测试守护不漂移)──
PACK_VER = 1  # evidence_pack_daily.pack_ver · additive-only 契约(R1 §4-1)
T_DAY_MIN_QUOTE_ROWS = 3000  # T 日上游缺检测:daily_quotes 当日行数 <3000 = tushare EOD 迟到
QUALITY_GATE_DEGRADED_PCT = 0.30  # 降级率 >30% → quality_gate_warn
PERSONA_STALE_MAX_DAYS = 5  # persona 回看 T-1..T-5(慢变量陈旧可容忍 · 标 stale)
PLEDGE_WARN_PCT = 30.0  # 质押 >30% 警旗(design_D §1.6)
LOW_CONF_MIN_DAYS = 40  # 分位窗不足 40d → 样本弱标注(design_D §7)

# 渲染预算(字 · design_D §1 · 合计 ~800):段配额 · 单测断言各段 ∈ 配额 ±50%
SEG_QUOTA: dict[str, int] = {
    "seg1_price": 120,
    "seg2_capital": 160,  # DEC-218 D10(2026-09-04):主力1d 每行必印 `@MM-DD`(+6 字)· 150 → 160
    "seg3_chip": 130,
    "seg4_sentiment": 80,
    "seg5_valuation": 100,
    "seg6_calendar": 80,
    "seg7_history": 140,
}
SEG_KEYS: tuple[str, ...] = tuple(SEG_QUOTA)

MISSING_MARK = "—(源缺)"  # null 语义统一渲染(防 LLM 脑补)
PHASE_FIT_BATCH2_LINE = "相位适配:桶维未建·批2增维后启用"  # §1.4 联合桶批2
# ⚠️ **本串上卡面,进 seg6 的 80 字配额** —— 换源那天我把「为什么换」写进了标签,
#    seg6 当场从 ~100 涨到 144 字被配额守卫拉红。**「为什么」归代码注释,卡面只放「是谁」。**
ANN_SOURCE_TAG = "源:iFinD 官方公告"
NO_ANCHOR_LINE = "锚:无外部目标价(DEC-218 D10 · 档案估值锚已退役 · 目标看卖方段/方向地图)"


# ════════════════════ 小工具(JSON 安全 + 渲染格式)════════════════════


def _f(v: Any) -> float | None:
    """任意值 → float | None(NaN/Decimal/None 防御 · 镜像 early_footprint._f)"""
    if v is None:
        return None
    try:
        f = float(v)
        return None if f != f else f  # NaN guard
    except (TypeError, ValueError):
        return None


def _disposal_block(d: dict[str, Any] | None) -> dict[str, Any]:
    """派发侧另两个信号(内部人减持 / 股东减持 90d)· 阶段4 事实层.

    🔴 **`None` 与 `0` 在这里语义不同,不许合并**:
      `cnt=0` = 窗内**确实没有该类披露**(true_zero · 这两类是全市场法定披露,
      不上榜 ≠ 数据缺失);`amt=None` = 有事件但金额算不出(理论上不该发生)。
    🔴 **`amt` 一律不参与跨票加总/取平均** —— 覆盖面只有已披露的票
      (窗内真值:内部人 834 只 / 股东 998 只 vs 全市场 ~5,400),
      当 0 加总会让「已异动票」系统性得分更高,与北极星「早期埋伏」方向相反。
    ⚠️ `px_fallback` 如实报:`holder_trade.avg_price` 只有 40% 有值,其余用收盘价代
      —— 不标出来,这个金额会被当成成交均价算出来的真值。
    """
    d = d or {}
    ins_amt, hld_amt = _f(d.get("ins_amt")), _f(d.get("hld_amt"))
    # 🔴 分母来自本查询自带的 LATERAL,**不从 `basic` 拿** —— `_SQL_BASIC` 里没有这一列。
    #    首版从 basic 取,真跑时 cnt/amt 全对而占比那一列**恒为 None**:
    #    卡面看起来有数,只有那一列悄悄空着 —— 「测出数不测接线」抓到的就是这种。
    mv = (_f(d.get("circ_mv_yi")) or 0) * 1e8

    def _pct(v: float | None) -> float | None:
        return round(100.0 * v / mv, 4) if (v is not None and mv > 0) else None

    return {
        "insider_sell": {
            "cnt": _i(d.get("ins_cnt")),
            "amt_yuan": ins_amt,
            "pct_circ": _pct(ins_amt),
            "last": d.get("ins_last"),
        },
        "holder_sell": {
            "cnt": _i(d.get("hld_cnt")),
            "amt_yuan": hld_amt,
            "pct_circ": _pct(hld_amt),
            "last": d.get("hld_last"),
            "px_fallback_n": _i(d.get("hld_px_fallback")),
        },
        "read_direction": (
            "**只报事实不做闸** · cnt=0 = 窗内确实无该类披露(法定披露,不是数据缺失)· "
            "🔴 amt 覆盖面仅已披露票(内部人 834 / 股东 998 vs 全市场 ~5,400)⇒ "
            "**不许当 0 跨票加总**(会系统性偏向已异动票 · 风险台#1)· "
            "单位已订正:insider 股数源为**万股**(ISSUE-0817M)· "
            # ⭐ 2026-08-18 首次验证方向(RESULT-2026-08-18-insider-disposal-forward.md ·
            #    7,010 事件 / 2,841 码 / 2024-04~2026-07 · beta五分位×市值三分位分层)
            # rule:reading.base_rate_background_only(群体基率标背景 · DEC-316)
            f"{BASE_RATE_BACKGROUND_TAG}【已验证】**减持** ⇒ t20 踩雷率 P(超额<-10%) **+7.0pp**(基率 18.5% · "
            "分层前后只掉 2% ⇒ 已排除 beta/市值代理 · p=1e-10)· "
            "🔴 **【已验证证伪】增持不是机会侧信号** —— 增持组均值超额并**不高于**减持组"
            "(Δ=-0.08pp · p=0.87);它只降低尾部风险(踩雷率 12.8% < 基率),**不抬均值**· "
            "**规模无关只看有无**(减持四档踩雷率 19~21% 彼此分不开,增持那档断崖到 12.8%)· "
            "⚠️ 减持这条是**辅助证据不单独构成 kill 理由**"
        ),
    }


def _accumulation_block(d: dict[str, Any] | None) -> dict[str, Any]:
    """承接侧对称(内部人增持 / 股东增持 / 回购实施 90d)· H-1(AUDIT-2026-08-21 §3).

    与 `_disposal_block` 完全对称的事实层;缺失语义同(cnt=0 = true_zero ·
    amt 不跨票加总)。🔴 语义纪律:增持**已被验证不是机会侧信号**(见 read_direction),
    上桌身份 = 尾部风险证据,不是买入加分 —— 这行注释是防升格的闸。
    """
    d = d or {}
    ins_amt, hld_amt, rep_amt = _f(d.get("ins_amt")), _f(d.get("hld_amt")), _f(d.get("rep_amt"))
    mv = (_f(d.get("circ_mv_yi")) or 0) * 1e8

    def _pct(v: float | None) -> float | None:
        return round(100.0 * v / mv, 4) if (v is not None and mv > 0) else None

    return {
        "insider_buy": {
            "cnt": _i(d.get("ins_cnt")),
            "amt_yuan": ins_amt,
            "pct_circ": _pct(ins_amt),
            "last": d.get("ins_last"),
        },
        "holder_buy": {
            "cnt": _i(d.get("hld_cnt")),
            "amt_yuan": hld_amt,
            "pct_circ": _pct(hld_amt),
            "last": d.get("hld_last"),
        },
        "repurchase": {
            "cnt": _i(d.get("rep_cnt")),
            "amt_yuan": rep_amt,
            "pct_circ": _pct(rep_amt),
            "last": d.get("rep_last"),
        },
        "read_direction": (
            "**只报事实不做闸** · 与 disposal_90d 对称的承接侧(H-1)· "
            "cnt=0 = 窗内确实无该类披露 · amt 不许跨票加总(覆盖面同风险台#1)· "
            "回购只计 proc∈实施/完成(预案会停止 · 真枚举无「实施中」)· "
            # rule:reading.base_rate_background_only(群体基率标背景 · DEC-316)
            f"{BASE_RATE_BACKGROUND_TAG}🔴 【已验证 RESULT-2026-08-18】**增持不是机会侧信号**(增持组均值超额不高于"
            "减持组 Δ=-0.08pp · p=0.87)—— 它只**降低尾部风险**(踩雷率 12.8% < 基率 18.5%)"
            "⇒ 用法 = kill 对照时的反向证据(有增持∧无减持 = 尾部更安全),"
            "**禁当买入加分**(翻案门:要当加分须拿反证推翻 RESULT-2026-08-18 · 增持组 − 减持组 Δ −0.08pp · p=0.87)"
        ),
    }


def _lev_pct_circ(margin: dict[str, Any]) -> float | None:
    """融资净买入占流通市值 %(阶段1.2 · 跨票可比的那个口径).

    🔴 **绝对量(元)与占比两个都要**:元回答「多大一笔」,占比回答「相对这只票多大」——
    只留元,大票小票没法比;只留占比,又丢掉了量级(而量级正是被分位化抹掉的东西)。
    ⚠️ `circ_mv_yi` 单位是**亿元**,净买是**元** ⇒ 分母要 ×1e8(单位错这里会差 8 个数量级,
    而它落进证据包不会报错 —— 这正是阶段0 契约九列 `unit` 那一列要抓的形状)。
    """
    net = _f(margin.get("net_margin"))
    circ_yi = _f(margin.get("circ_mv_yi"))
    if net is None or not circ_yi or circ_yi <= 0:
        return None
    return round(100.0 * net / (circ_yi * 1e8), 4)


def _i(v: Any) -> int:
    try:
        return int(v) if v is not None else 0
    except (TypeError, ValueError):
        return 0


def _i_or_none(v: Any) -> int | None:
    """缺 ⇒ None(`_i` 缺 ⇒ 0 是「榜外 = 结构性零」那套语义;东财人气「无行 = 未采」不能落成 0)."""
    try:
        return int(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _iso(v: Any) -> str | None:
    """date/datetime → ISO 字符串(JSON 安全)"""
    if v is None:
        return None
    if hasattr(v, "isoformat"):
        return str(v.isoformat())
    return str(v)


def _num(v: Any, nd: int = 1) -> str:
    """数字渲染 · None → —"""
    f = _f(v)
    return "—" if f is None else f"{f:.{nd}f}"


def _signed(v: Any, nd: int = 1) -> str:
    """带符号数字渲染 · None → —"""
    f = _f(v)
    return "—" if f is None else f"{f:+.{nd}f}"


def _pct(v: Any, nd: int = 1) -> str:
    """带符号百分数渲染(输入已是 % 数值)· None → —"""
    f = _f(v)
    return "—" if f is None else f"{f:+.{nd}f}%"


def _yi(v_yuan: Any) -> str:
    """元 → 亿(带符号 · 2 位)· None → —"""
    f = _f(v_yuan)
    return "—" if f is None else f"{f / 1e8:+.2f}亿"


def _pc100(p: Any) -> str:
    """percent_rank 0-1 → 0-100 整数串 · None → —"""
    f = _f(p)
    return "—" if f is None else f"{round(f * 100):d}"


def _cut(s: Any, n: int) -> str:
    """标题/教训截断(len 按字符 · 中文=1)"""
    t = str(s or "").strip()
    return t if len(t) <= n else t[:n] + "…"


def _mmdd(v: Any) -> str:
    """date/iso → MM-DD 短渲染"""
    s = _iso(v) or ""
    return s[5:10] if len(s) >= 10 else (s or "—")


def _json_default(o: Any) -> Any:
    if isinstance(o, Decimal):
        return float(o)
    if isinstance(o, (datetime, date_type)):
        return o.isoformat()
    raise TypeError(f"evidence_pack JSON 不可序列化类型: {type(o).__name__}")


def _jsonb(obj: Any) -> Jsonb:
    """JSONB 包装(ensure_ascii=False · Decimal/date 兜底)"""
    return Jsonb(obj, dumps=lambda x: json.dumps(x, ensure_ascii=False, default=_json_default))


# ════════════════════ 纯 SQL 批量预取(每表一次 WHERE code=ANY + 窗口函数 · 禁逐票查)════════════════════

_SQL_PRICE = """
WITH q AS (
    SELECT code, trade_date, high, low, close, close_raw, amount,
           LEAD(close) OVER (PARTITION BY code ORDER BY trade_date DESC) AS prev_close,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM (
        SELECT code, trade_date, high, low, close, close_raw, amount FROM daily_quotes_qfq
        UNION ALL  -- 恐慌腿的宽基 ETF · DEC-323
        SELECT code, trade_date, high, low, close, close AS close_raw, amount_yuan AS amount
        FROM etf_daily_quotes
    ) u
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
      AND trade_date >= %(d)s::date - INTERVAL '420 days'
),
tr AS (
    SELECT code, rn, trade_date, close, close_raw, prev_close, high, low, amount,
           GREATEST(high - low,
                    ABS(high - COALESCE(prev_close, low)),
                    ABS(low - COALESCE(prev_close, high))) AS true_range
    FROM q
)
SELECT code,
       MAX(trade_date) FILTER (WHERE rn = 1) AS quote_date,
       MAX(close)      FILTER (WHERE rn = 1) AS close_qfq,
       MAX(close_raw)  FILTER (WHERE rn = 1) AS close,
       MAX(prev_close) FILTER (WHERE rn = 1) AS prev_close,
       MAX(amount)     FILTER (WHERE rn = 1) AS amount,
       MAX(close)      FILTER (WHERE rn = 6)  AS close_r6,
       MAX(close)      FILTER (WHERE rn = 21) AS close_r21,
       MAX(close)      FILTER (WHERE rn = 61) AS close_r61,
       MIN(low)  FILTER (WHERE rn <= 60)  AS low_60,
       MAX(high) FILTER (WHERE rn <= 60)  AS high_60,
       MIN(low)  FILTER (WHERE rn <= 250) AS low_250,
       MAX(high) FILTER (WHERE rn <= 250) AS high_250,
       AVG(close)      FILTER (WHERE rn <= 20) AS ma20,
       -- ISSUE-0825C(2026-10-12):与全系统 ATR20 同式(analytics.volatility.atr_pct:近 20 根 TR 除以前收再乘 100 取均值 · 复权)
       AVG(true_range / NULLIF(prev_close, 0) * 100) FILTER (WHERE rn <= 20 AND prev_close IS NOT NULL) AS atr20_pct,
       COUNT(*) AS n_days,
       COUNT(close) AS n_days_qfq
FROM tr
GROUP BY code
"""

# Q2 日频基础面:当日行 + 换手 60d 分位 + 估值 365 日(≈250 交易日)分位
_SQL_BASIC = """
WITH b AS (
    SELECT code, trade_date, turnover_rate, turnover_rate_f, volume_ratio, pe_ttm, pb,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM daily_basic_daily
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
      AND trade_date >= %(d)s::date - INTERVAL '560 days'
),
tof AS (
    SELECT code, rn,
           PERCENT_RANK() OVER (PARTITION BY code ORDER BY turnover_rate_f) AS pr,
           COUNT(*) OVER (PARTITION BY code) AS n
    FROM b WHERE rn <= 60 AND turnover_rate_f IS NOT NULL
),
pe AS (
    SELECT code, rn,
           PERCENT_RANK() OVER (PARTITION BY code ORDER BY pe_ttm) AS pr,
           COUNT(*) OVER (PARTITION BY code) AS n
    FROM b WHERE rn <= 250 AND pe_ttm > 0
),
pbq AS (
    SELECT code, rn,
           PERCENT_RANK() OVER (PARTITION BY code ORDER BY pb) AS pr,
           COUNT(*) OVER (PARTITION BY code) AS n
    FROM b WHERE rn <= 250 AND pb > 0
)
SELECT b.code, b.trade_date AS basic_date, b.turnover_rate, b.turnover_rate_f, b.volume_ratio,
       b.pe_ttm, b.pb,
       t.pr AS tof_pctile, t.n AS tof_n,
       p.pr AS pe_pctile, p.n AS pe_n,
       g.pr AS pb_pctile, g.n AS pb_n
FROM b
LEFT JOIN tof t ON t.code = b.code AND t.rn = 1
LEFT JOIN pe  p ON p.code = b.code AND p.rn = 1
LEFT JOIN pbq g ON g.code = b.code AND g.rn = 1
WHERE b.rn = 1
"""

_SQL_FLOW = f"""
WITH f AS (
    SELECT code, trade_date, source_vendor, main_net_inflow, super_large_net_inflow_pct,
           super_large_net_inflow, large_net_inflow,
           -- 主力口径 = 超大 + 大(DEC-173)· 两档任一缺 ⇒ NULL,**不回落源值**(见上方裁定)
           -- 表达式走 `src.core.capital_flow.MAIN_NET_INFLOW_SQL` 单一真相,不就地重写
           {MAIN_NET_INFLOW_SQL} AS main_unified,
           (super_large_net_inflow IS NULL OR large_net_inflow IS NULL) AS main_missing,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM ifind_individual_capital_flow_daily
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
      AND trade_date >= %(d)s::date - INTERVAL '120 days'
      AND {FLOW_READ_VENDORS_SQL}
),
pr AS (
    SELECT code, rn,
           -- 分位与主值必须同口径:分位仍按源值算 = 拿 A 的尺子量 B(约四分之一的行会错档)
           -- ⚠️ SQL 注释里禁写裸百分号:psycopg 在注释中照样解析占位符,会抛
           --    incomplete placeholder(施工时连踩两次 —— 第二次是写「禁写百分号」这句
           --    警告时自己又用了一个,险些让 20:08 证据包 build 当晚全挂)
           PERCENT_RANK() OVER (PARTITION BY code ORDER BY main_unified) AS pr,
           COUNT(*) OVER (PARTITION BY code) AS n
    FROM f WHERE rn <= 60 AND main_unified IS NOT NULL
),
-- 🔴 5d 与 1d 同规则:**凑不齐 5 天就不出数**(NULL),两种凑不齐都算:
--    ① 窗内某天两档缺 —— `SUM()` 对 NULL 是**静默跳过**的,缺一天它会交出一个 4 天的和;
--    ② 这只票总共不足 5 行(新股 / 刚进跟踪面 / 长期停牌)—— `WHERE rn <= 5` 只是取上限。
--    两种情形下列名都还叫 `main_net_5d`,而那正是「不许把少一天表达成就是这么多」要治的形状
--    (与 1d 撤销回落同源 · 2026-09-02用户授权总控裁定:彻底,不留同形缺口)。
s5 AS (
    SELECT code,
           CASE WHEN count(*) = 5 AND bool_and(main_unified IS NOT NULL)
                THEN SUM(main_unified) END AS main_net_5d,
           {DC_FILL_COUNT_SQL} AS dc_days_5d
    FROM f WHERE rn <= 5 GROUP BY code
),
-- DEC-254:60 行分位窗里 iFinD 断供日的东财补位天数(5d 在 s5 里 · 卡面各报各的)
d60 AS (
    SELECT code, {DC_FILL_COUNT_SQL} AS dc_days_60d FROM f WHERE rn <= 60 GROUP BY code
)
SELECT f.code, f.trade_date AS flow_date, f.main_unified AS main_net_1d,
       f.main_net_inflow AS main_net_1d_src, f.main_missing,
       f.super_large_net_inflow_pct AS super_ratio,
       s5.main_net_5d, pr.pr AS main_pctile, pr.n AS flow_n,
       f.source_vendor AS row_vendor, s5.dc_days_5d, d60.dc_days_60d
FROM f
LEFT JOIN pr ON pr.code = f.code AND pr.rn = 1
LEFT JOIN s5 ON s5.code = f.code
LEFT JOIN d60 ON d60.code = f.code
WHERE f.rn = 1
"""

_SQL_MARGIN = """
WITH m AS (
    SELECT code, trade_date, rzye, rzmre, rzche,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM margin_detail_daily
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
      AND trade_date >= %(d)s::date - INTERVAL '150 days'
),
c AS (
    SELECT code, rn, trade_date, rzye, rzmre, rzche,
           LEAD(rzye, 5) OVER (PARTITION BY code ORDER BY trade_date DESC) AS rzye_5ago
    FROM m
),
chg AS (
    -- ⭐ PLAN 3.4(lane-L5 F-04 · 2026-09-02):带出 `margin_date`。
    --    09-01 实测 200 只包里 **169 只两融是 T-1**(`margin_detail_daily` max 08-31),
    --    而卡面**一个日期都不印** ⇒ 读的人把 T-1 的杠杆读数当成今天的。
    --    两融本就 T-1 披露(交易所次日出),所以这不是故障;要治的是「看不见」。
    SELECT code, rn, trade_date AS margin_date, rzye, rzmre, rzche,
           CASE WHEN rzye_5ago IS NOT NULL AND rzye_5ago <> 0
                THEN (rzye - rzye_5ago) / rzye_5ago * 100 END AS chg5_pct
    FROM c
),
pr AS (
    SELECT code, rn,
           PERCENT_RANK() OVER (PARTITION BY code ORDER BY chg5_pct) AS pr,
           COUNT(*) OVER (PARTITION BY code) AS n
    FROM chg WHERE rn <= 60 AND chg5_pct IS NOT NULL
)
SELECT chg.code, chg.margin_date, chg.rzye, chg.rzmre, chg.rzche,
       chg.rzmre - chg.rzche AS net_margin,
       chg.chg5_pct, pr.pr AS chg5_pctile, pr.n AS margin_n,
       db.circ_mv_yi, mq.amount AS margin_day_amount
FROM chg
LEFT JOIN pr ON pr.code = chg.code AND pr.rn = 1
LEFT JOIN LATERAL (
    SELECT circ_mv_yi FROM daily_basic_daily b
     WHERE b.code = chg.code AND b.trade_date <= %(d)s
     ORDER BY b.trade_date DESC LIMIT 1
) db ON TRUE
-- 🔴 2026-10-31 · 融买占比的分母 = **融资那一天**的成交额(`margin_date` 当日 · 通常 T-1),不是数据日(T)的成交额:
--    `rzmre`(融资买入额)是 T-1 披露的前一日读数,而 Python 层原来拿它 ÷ 数据日成交额 ⇒ 分子分母错一天
--    (西部实例:印 2.3 实为 5.25 个百分点 · 点火日必低估,因为点火日成交额恰是放量日)
LEFT JOIN LATERAL (
    SELECT amount FROM daily_quotes q
     WHERE q.code = chg.code AND q.trade_date = chg.margin_date
     LIMIT 1
) mq ON TRUE
WHERE chg.rn = 1
"""

# Q5 大宗 30d:笔数/累计额/额加权折溢价 + 买方营业部清单(Python 配 seat_tags 分类)
_SQL_BLOCK = """
SELECT code,
       COUNT(*) AS cnt,
       SUM(deal_amount) AS amt,
       SUM(premium_rate * deal_amount) / NULLIF(SUM(deal_amount), 0) AS wavg_premium,
       ARRAY_AGG(DISTINCT buyer_dept) FILTER (WHERE buyer_dept IS NOT NULL) AS buyer_depts,
       -- 2026-10-14 `#924` ③(用户拍(略)):买卖双方都是机构专用的过户 —— 「接盘」照旧,旁边并排印这一份
       COUNT(*) FILTER (WHERE buyer_dept = '机构专用' AND seller_dept = '机构专用') AS inst_inst_cnt,
       SUM(deal_amount) FILTER (WHERE buyer_dept = '机构专用' AND seller_dept = '机构专用') AS inst_inst_amt
FROM block_trade_history
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
  AND trade_date >= %(d)s::date - INTERVAL '30 days'
GROUP BY code
"""

# ⭐ Q5b 派发侧另两个信号(阶段4 事实层 · 2026-08-17)· **内部人减持 + 股东减持 90d**
#
# 病:链A 的「派发探测」有四个信号,而证据包此前只接了两个(融资 + 大宗)——
# `insider_trades_history` 与 `holder_trade` 在本文件里是 **0 引用**。
# 于是「谁在卖这只票」这一维,持仓法庭看到的永远是残缺的一半。
#
# 🔴 **单位陷阱两个,都已核**(ISSUE-0817M):
#   ① `insider_trades_history.change_shares` 是**万股**(×10000 才是股);
#      `holder_trade.change_vol` 是**股**(中位 563,900 vs insider 中位 56 = 正好 1 万倍)。
#   ② `insider_trades_history.change_amount` / `avg_price` **全表 100% NULL**
#      ⇒ 金额只能用 `股数 × 当日收盘价` 现算,**不是**取不到均价,是源就没有。
#      `holder_trade.avg_price` 也只有 40% 有值 ⇒ 缺时回落收盘价,并**标出来**。
#
# 🔴 **缺失语义(风险台第 1 条)**:这两张表**只覆盖发生过披露的票**
#   (窗内真值:内部人 834 只 / 股东 998 只,而全市场 ~5,400)。
#   ⇒ 无行 = **没有该类披露事件**,`true_zero`(事件数确实为 0),
#     但**金额一侧不许当 0 参与任何跨票加总/取平均** —— 那会让「已异动票」系统性得分更高,
#     与北极星「早期埋伏」方向相反。故本段只报**事实与覆盖**,**不产合成分**。
#
# 🔴 **2026-10-31 · 数据彻查 T8 · 持有人名「机构专用」不是股东**:tushare `stk_holdertrade` / 东财 ggcg 把**大宗交易的机构席位**
#    (成交回报里的「机构专用」席位)也记成一条 `DE`(`holder_type='P'` · 全库 `holder_trade` 116 行 / 64 码 ·
#    `insider_trades_history` 93 行 / 58 码,近 90 日全是减持),被这里数成「股东 / 内部人减持 N 笔」⇒ 一次机构席位的大宗成交
#    被读成一个股东在减持。大宗成交由 `_SQL_BLOCK`(`block_trade_history` · 买卖双方席位)单独上桌,**不在这里重复计**。
#    读方全部过滤持有人名「机构专用」与以「营业部」结尾的席位(`governance_pg.BLOCK_SEAT_NOT_HOLDER_SQL` 同一条)(**写方不动**:原始行照留,别的读方 / 回放要用);同型读方
#    (`redflag_daily` B 减持 · `early_footprint` ④ · `governance_pg` 两个 MCP 读口)同批改,由
#    `tests/integration/test_block_seat_not_shareholder.py` 钉。
# ⚠️ 窗口取 90d 不是 30d:这两类是**公告驱动**的低频事件(窗内 1,361 / 1,622 条),
#   30 天窗会让绝大多数票读数为空,而空读数在卡面上跟「没人卖」长得一样。
# 🔴 复核轮同批修(2026-08-21):两腿收盘价改 LATERAL ≤公告日最近收盘 —— 原 INNER JOIN
#    同日行情把非交易日公告整行丢弃(cnt 也丢 · 实测 ~2 成),与 _SQL_ACCUMULATION 同病同治。
_SQL_DISPOSAL = """
WITH ins AS (
    SELECT i.code,
           COUNT(*)                                  AS ins_cnt,
           SUM(i.change_shares * 10000.0 * q.close)  AS ins_amt,
           MAX(i.announce_date)                      AS ins_last
    FROM insider_trades_history i
    LEFT JOIN LATERAL (
        SELECT close FROM daily_quotes q
         WHERE q.code = i.code AND q.trade_date <= i.announce_date
         ORDER BY q.trade_date DESC LIMIT 1
    ) q ON TRUE
    WHERE i.code = ANY(%(codes)s) AND i.change_type = '减持'
      AND COALESCE(i.holder_name, '') !~ '^机构专用$|营业部$'
      AND i.announce_date <= %(d)s
      AND i.announce_date >= %(d)s::date - INTERVAL '90 days'
    GROUP BY i.code
),
hld AS (
    SELECT h.code,
           COUNT(*)                                                   AS hld_cnt,
           SUM(h.change_vol * COALESCE(h.avg_price, q.close))          AS hld_amt,
           COUNT(*) FILTER (WHERE h.avg_price IS NULL)                 AS hld_px_fallback,
           MAX(h.ann_date)                                             AS hld_last
    FROM holder_trade h
    LEFT JOIN LATERAL (
        SELECT close FROM daily_quotes q
         WHERE q.code = h.code AND q.trade_date <= h.ann_date
         ORDER BY q.trade_date DESC LIMIT 1
    ) q ON TRUE
    WHERE h.code = ANY(%(codes)s) AND h.in_de = 'DE'
      AND COALESCE(h.holder_name, '') !~ '^机构专用$|营业部$'
      AND h.ann_date <= %(d)s AND h.ann_date >= %(d)s::date - INTERVAL '90 days'
    GROUP BY h.code
)
SELECT COALESCE(ins.code, hld.code) AS code,
       ins.ins_cnt, ins.ins_amt, ins.ins_last,
       hld.hld_cnt, hld.hld_amt, hld.hld_px_fallback, hld.hld_last,
       db.circ_mv_yi
FROM ins FULL OUTER JOIN hld ON hld.code = ins.code
-- 🔴 分母**自取**,不从 `basic` 拿 —— `_SQL_BASIC` 里根本没有 `circ_mv_yi`
--    (2026-08-17 真跑发现:首版从 basic 取,导致「占流通比例」那一列**恒为 None**,
--     而 cnt/amt 都正常 ⇒ 卡面看起来有数,只有那一列悄悄空着)。
--    ⚠️ 上一行刻意不写百分号:本 SQL 带参执行,psycopg 在**注释里也解析占位符**
--       (铁律 38③ · 写这条注释时当场又踩了一次,守卫抓住了)。
--    自取而不是给 basic 加列:basic 是被广泛消费的查询,加列要逐个核消费方(铁律 36.4);
--    这里加一个 LATERAL 是自包含的,零外溢。
LEFT JOIN LATERAL (
    SELECT circ_mv_yi FROM daily_basic_daily b
     WHERE b.code = COALESCE(ins.code, hld.code) AND b.trade_date <= %(d)s
     ORDER BY b.trade_date DESC LIMIT 1
) db ON TRUE
"""

# ⭐ Q5c 承接侧对称(H-1 · AUDIT-2026-08-21 §3 · 2026-08-21)· **增持 + 回购 90d**
#
# 病:`_SQL_DISPOSAL` 只渲染派发侧(减持/DE),增持与回购原始事实只折进
# early_footprint composite 一个数 ⇒ 「谁在接这只票」这一维,法庭看到的是残缺的一半。
#
# 🔴 语义纪律(与 _disposal_block 的已验证结论同源,措辞不许升格):
#   RESULT-2026-08-18 已验证:**增持不是机会侧信号**(增持组均值超额不高于减持组
#   Δ=-0.08pp · p=0.87)—— 它只降低尾部风险(踩雷率 12.8% < 基率 18.5%)。
#   ⇒ 本段是**事实层对称**,上桌语义 = 「尾部风险证据」,禁写成「买入加分」。
# 单位陷阱与缺失语义同 _SQL_DISPOSAL(insider 万股 ×10000 · 金额=股数×收盘现算 ·
# 无行 = true_zero 不许当 0 跨票加总)。amount 源列可空,缺时 vol×close 现算。
# 🔴 复核轮两修(2026-08-21 · agent A CRITICAL+MAJOR):
#   ① 回购 proc = **('实施', '完成')** —— 生产库真枚举无「实施中」(90d 窗实测:
#     实施 1,076 / 完成 607 / 「实施中」**零命中**)。首版照 0061 migration 注释与
#     query_repurchase MCP description 写「实施中」= 两处过时文本;early_footprint:412
#     一直是对的('实施','完成')。⚠️ 引用 proc 枚举先真查 DISTINCT,别信注释。
#   ② 三腿收盘价全走 **LATERAL ≤公告日最近收盘**(非 INNER JOIN 同日)——增减持公告
#     常落非交易日(实测 90d:增持 22% / 股东 18% 无同日行情行),INNER JOIN 会把
#     cnt 整行丢掉 ⇒ 「cnt=0 = true_zero」语义破产;周末公告取周五收盘,金额语义正确。
_SQL_ACCUMULATION = """
WITH ins AS (
    SELECT i.code,
           COUNT(*)                                  AS ins_cnt,
           SUM(i.change_shares * 10000.0 * q.close)  AS ins_amt,
           MAX(i.announce_date)                      AS ins_last
    FROM insider_trades_history i
    LEFT JOIN LATERAL (
        SELECT close FROM daily_quotes q
         WHERE q.code = i.code AND q.trade_date <= i.announce_date
         ORDER BY q.trade_date DESC LIMIT 1
    ) q ON TRUE
    WHERE i.code = ANY(%(codes)s) AND i.change_type = '增持'
      AND COALESCE(i.holder_name, '') !~ '^机构专用$|营业部$'
      AND i.announce_date <= %(d)s
      AND i.announce_date >= %(d)s::date - INTERVAL '90 days'
    GROUP BY i.code
),
hld AS (
    SELECT h.code,
           COUNT(*)                                                   AS hld_cnt,
           SUM(h.change_vol * COALESCE(h.avg_price, q.close))          AS hld_amt,
           MAX(h.ann_date)                                             AS hld_last
    FROM holder_trade h
    LEFT JOIN LATERAL (
        SELECT close FROM daily_quotes q
         WHERE q.code = h.code AND q.trade_date <= h.ann_date
         ORDER BY q.trade_date DESC LIMIT 1
    ) q ON TRUE
    WHERE h.code = ANY(%(codes)s) AND h.in_de = 'IN'
      AND COALESCE(h.holder_name, '') !~ '^机构专用$|营业部$'
      AND h.ann_date <= %(d)s AND h.ann_date >= %(d)s::date - INTERVAL '90 days'
    GROUP BY h.code
),
rep AS (
    SELECT r.code,
           COUNT(*)                                                   AS rep_cnt,
           SUM(COALESCE(r.amount, r.vol * q.close))                    AS rep_amt,
           MAX(r.ann_date)                                             AS rep_last
    FROM repurchase_announcements r
    LEFT JOIN LATERAL (
        SELECT close FROM daily_quotes q
         WHERE q.code = r.code AND q.trade_date <= r.ann_date
         ORDER BY q.trade_date DESC LIMIT 1
    ) q ON TRUE
    WHERE r.code = ANY(%(codes)s) AND r.proc IN ('实施', '完成')
      AND r.ann_date <= %(d)s AND r.ann_date >= %(d)s::date - INTERVAL '90 days'
    GROUP BY r.code
)
SELECT COALESCE(ins.code, hld.code, rep.code) AS code,
       ins.ins_cnt, ins.ins_amt, ins.ins_last,
       hld.hld_cnt, hld.hld_amt, hld.hld_last,
       rep.rep_cnt, rep.rep_amt, rep.rep_last,
       db.circ_mv_yi
FROM ins
FULL OUTER JOIN hld ON hld.code = ins.code
FULL OUTER JOIN rep ON rep.code = COALESCE(ins.code, hld.code)
LEFT JOIN LATERAL (
    SELECT circ_mv_yi FROM daily_basic_daily b
     WHERE b.code = COALESCE(ins.code, hld.code, rep.code) AND b.trade_date <= %(d)s
     ORDER BY b.trade_date DESC LIMIT 1
) db ON TRUE
"""

# Q6a LHB 30d:上榜次数(去重按日)· 最近上榜日 —— 净买合计不在 SQL 里求(`_apply_counted_lhb` · 台账 #1250 ①)
# 🔴 2026-11-23:原式 = 最近上榜日 `lhb_list` 各行相加 ⇒ 单日榜与三日累计榜同在时一起加(000595 @11-16 印 98,569,065.04,
#    单日榜实为 1,973,264.22 · 三日榜 96,595,800.82 盖了 11-12 ~ 11-16)⇒ 改按 `lhb_pg.counted_lhb_rows` 只认算数的榜
_SQL_LHB_AGG = """
SELECT code, COUNT(DISTINCT trade_date) AS cnt, MAX(trade_date) AS last_date
FROM lhb_list
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
  AND trade_date >= %(d)s::date - INTERVAL '30 days'
GROUP BY code
"""
#: 最近上榜日净买合计的原始行(`_apply_counted_lhb` 用 · 起点由读方往前多取覆盖期 · 不进取数注册表)
_SQL_LHB_LIST_ROWS = """
SELECT code, trade_date, net_amount, reason FROM lhb_list
WHERE code = ANY(%(codes)s) AND trade_date BETWEEN %(lo)s AND %(d)s
"""

# Q6b 最近上榜日买方席位 · Python 配 seat_tags 分类
# 🔴 2026-09-19 现查订正:DEC-230 起 `lhb_inst.side` 由 iFinD 问财单写,取值 **`buy` / `sell`**
#    (2026-11-06 起写方 `src/fetch/tushare_lhb.py` 照样映射成 buy / sell),而本查询曾沿用 tushare 旧写法的 `'0'` ⇒ 席位面**永远 0 行**、
#    证据包输入覆盖表 `lhb_seats` 连日 0/200(09-17 庭终稿把它读成「数据缺」)。
#    同病同治:`src/db/lhb_pg.query_lhb_inst_detail`(MCP `query_lhb_inst_detail`)兼容映射 '0'→'buy' / '1'→'sell'。
#    2026-11-06:原同批带出的问财 `dept_type` 撤掉 —— seat_mix 从没读它(游资归属走 Q6c 派系表),龙虎榜换 tushare 后新行恒空。
#    🔴 2026-11-23(台账 #1250 ①):带 trade_date / reason ⇒ 取完由 `_apply_counted_lhb` 只留算数的榜(同日两榜同在时席位不再数两遍)
_SQL_LHB_SEATS = """
SELECT i.code, i.trade_date, i.reason, i.exalter, i.net_buy
FROM lhb_inst i
JOIN (SELECT code, MAX(trade_date) AS last_date
      FROM lhb_inst
      WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
        AND trade_date >= %(d)s::date - INTERVAL '30 days'
      GROUP BY code) m
  ON m.code = i.code AND m.last_date = i.trade_date
WHERE i.side = 'buy'
"""

_HM_NOT_HOT_SQL = HM_NON_HOT_SQL
_HM_SEAT_SQL = HM_SEAT_SQL
# 🔴 2026-11-23(台账 #1250 第三轮 · 主会话定案):派系表**只认人**,金额取龙虎榜明细算数行(`_apply_faction_amounts`)——
#    派系表一席一日一行、没有榜别列(000595 @11-16 江苏路派系表 +1,899 万 = 三日累计那份 · 单日榜实为 −4,062 万)。
#    本 SQL 只返认出的席位(+ 日期 / 归一席位名 / 画像);派系表有、明细没有那一席 ⇒ 不拿派系表金额兜底 · 记缺位印在读数里。
_SQL_HOT_MONEY = f"""
WITH hm AS (
    SELECT code, trade_date, hm_name, 0 AS pri, {_HM_SEAT_SQL} AS seat
    FROM hot_money_detail
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
      AND trade_date >= %(d)s::date - INTERVAL '30 days'
    UNION ALL
    SELECT code, trade_date, hm_name, 1 AS pri, {_HM_SEAT_SQL} AS seat
    FROM hot_money_detail_ts
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
      AND trade_date >= %(d)s::date - INTERVAL '30 days'
), hot AS (
    SELECT * FROM hm WHERE hm_name NOT IN ({_HM_NOT_HOT_SQL})
), last AS (
    SELECT code, MAX(trade_date) AS last_date FROM hot GROUP BY code
), pick AS (
    SELECT DISTINCT ON (h.code, h.seat) h.code, h.trade_date, h.seat, h.hm_name
    FROM hot h JOIN last m ON m.code = h.code AND m.last_date = h.trade_date
    ORDER BY h.code, h.seat, h.pri
)
SELECT p.code, p.trade_date, p.seat, p.hm_name,
       ts.t3_premium, ts.one_day_ratio, ts.matured_n
FROM pick p
LEFT JOIN LATERAL (
    SELECT t.t3_premium, t.one_day_ratio, t.matured_n
    FROM trader_stats_weekly t
    WHERE t.hm_name = p.hm_name
    ORDER BY t.week_start DESC LIMIT 1
) ts ON TRUE
"""

_SQL_HM_ROUND_TRIP = f"""
WITH last AS (
    SELECT code, MAX(trade_date) AS d FROM lhb_inst
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s::date - INTERVAL '30 days'
    GROUP BY code
), s AS (
    SELECT i.code, i.trade_date, i.exalter, i.buy, i.sell, i.reason, {seat_sql("i.exalter")} AS seat
    FROM lhb_inst i JOIN last ON last.code = i.code AND last.d = i.trade_date
), hm AS (
    SELECT code, trade_date, hm_name, {HM_SEAT_SQL} AS seat, 0 AS pri FROM hot_money_detail
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s::date - INTERVAL '30 days'
    UNION ALL
    SELECT code, trade_date, hm_name, {HM_SEAT_SQL} AS seat, 1 AS pri FROM hot_money_detail_ts
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s::date - INTERVAL '30 days'
)
SELECT s.code, s.trade_date, s.exalter, s.buy, s.sell, s.reason,
       (SELECT h.hm_name FROM hm h
         WHERE h.code = s.code AND h.trade_date = s.trade_date AND h.seat = s.seat
         ORDER BY h.pri LIMIT 1) AS hm_name
FROM s
"""

# Q7 筹码分布:最新行 winner_rate/加权成本 + 宽度 250d 分位
# 🔴 2026-11-06 筹码换源(用户11-06 拍板 · 审计 AUDIT-2026-11-06 §四 A1 / A2):tushare `chip_cost_tushare_daily` 单写;
#    宽 = (95−5)÷50 分位 · 250 日分位只在 tushare 自己的序列里算(那张表 2019 起 · 与 iFinD 旧宽同日相关仅 0.52 ⇒ 不混序列)
_SQL_CHIP = f"""
WITH c AS (
    SELECT code, trade_date, cost_5pct, cost_50pct, cost_95pct, weight_avg, winner_rate,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM chip_cost_tushare_daily
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
      AND trade_date >= %(d)s::date - INTERVAL '420 days'
),
w AS (
    SELECT code, rn, trade_date, winner_rate, weight_avg,
           -- (95 分位 − 5 分位)÷ 50 分位(比值)· 式子单一真相 `reading_calibers.CHIP_RANGE_PCT_SQL`(A4)
           {CHIP_RANGE_PCT_SQL} AS width
    FROM c
),
pr AS (
    SELECT code, rn,
           PERCENT_RANK() OVER (PARTITION BY code ORDER BY width) AS pr,
           COUNT(*) OVER (PARTITION BY code) AS n
    FROM w WHERE rn <= 250 AND width IS NOT NULL
)
SELECT w.code, w.trade_date AS chip_date, w.winner_rate, w.weight_avg, w.width,
       pr.pr AS width_pctile, pr.n AS width_n
FROM w LEFT JOIN pr ON pr.code = w.code AND pr.rn = 1
WHERE w.rn = 1
"""

_SQL_HOLDERS = holders_trend_sql()

# Q9 同花顺人气(market=ths/data_type=热股 · ts_code 带后缀 split_part 去):当前名次 + 20d 最好
_SQL_HOT = """
WITH h AS (
    SELECT split_part(ts_code, '.', 1) AS code, trade_date, hot_rank,
           ROW_NUMBER() OVER (PARTITION BY split_part(ts_code, '.', 1)
                              ORDER BY trade_date DESC) AS rn
    FROM hot_rank_daily
    WHERE market = 'ths' AND data_type = '热股'
      AND split_part(ts_code, '.', 1) = ANY(%(codes)s)
      AND trade_date <= %(d)s AND trade_date >= %(d)s::date - INTERVAL '45 days'
),
best AS (
    SELECT code, MIN(hot_rank) AS best_rank, COUNT(*) AS n FROM h WHERE rn <= 20 GROUP BY code
)
SELECT h.code, h.trade_date AS rank_date, h.hot_rank, b.best_rank, b.n AS rank_n
FROM h LEFT JOIN best b ON b.code = h.code
WHERE h.rn = 1
"""

# Q9b 东财人气(DEC-287 F-3 · W2-5 · 2026-10-14):`hot_rank_em_daily` 每票最新一行 + 近 20 个采样日最好名次
#   ⚠️ 与上面 Q9 是**两套榜**(东财 5574 只 / 同花顺 5000 只 · 构造不同),并排印、不互换不相减;
#   行只存在于「榜单前 100 ∪ 证据包宇宙」—— 无行 = 未采,**不是**榜外冷门(所以这里不做「榜外 = 结构性零」那套语义)。
#   `best` 窗口数的是**有行的采样日**(job 17:16 日落一行),上线初期不满 20 行 ⇒ 读方印采样日数,不冒充 20 日。
_SQL_HOT_EM = """
WITH h AS (
    SELECT code, trade_date, hot_rank, rank_universe, endpoint,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM hot_rank_em_daily
    WHERE code = ANY(%(codes)s)
      AND trade_date <= %(d)s AND trade_date >= %(d)s::date - INTERVAL '45 days'
),
best AS (
    SELECT code, MIN(hot_rank) AS best_rank, COUNT(*) AS n,
           COUNT(*) FILTER (WHERE endpoint = 'history_by_symbol') AS hist_n
    FROM h WHERE rn <= 20 GROUP BY code
)
SELECT h.code, h.trade_date AS rank_date, h.hot_rank, h.rank_universe, b.best_rank, b.n AS rank_n,
       b.hist_n AS rank_hist_n
FROM h LEFT JOIN best b ON b.code = h.code
WHERE h.rn = 1
"""

_SQL_CONCEPT = """
WITH cons AS (
    SELECT m.code, i.name AS concept_name
    FROM ths_concept_member m
    -- 🔴 2026-08-30 · `theme_class='industry'`(用户拍板(略)):
    --   `type='N'` 里混着 **24.4 pct 的成分关系不是产业题材** —— 标的池(融资融券 3,973 只
    --   = 全市场 71.6 pct / 深股通 / 沪深300样本股)· 财务状态(中报预增 / 高股息)·
    --   地域政策宽概念(国企改革 1,494 / 专精特新 1,325)。不滤 ⇒ **几乎任意两只流动性好的
    --   票都「共享题材」= 假共振**(现查宁德时代题材里就有「融资融券」「深股通」)。
    --   分类由 `concept_taxonomy` job 每日重算(判据是函数不是黑名单),vendor 原值 `type` 不动。
    --   ⚠️ 严格等于 `'industry'` 不写 COALESCE 兜底 —— 兜底会在归类 job 挂掉时
    --   **静默退回有 bug 的旧行为**;严格写法会让 theme_keys 掉到 0,那是看得见的。
    JOIN ths_concept_index i ON i.ts_code = m.concept_code
        AND i.type = 'N' AND i.theme_class = 'industry'
    WHERE m.code = ANY(%(codes)s) AND i.name IS NOT NULL
),
chot AS (
    SELECT i2.name AS concept_name, d.pct_change AS hot_num
    FROM ths_concept_daily d
    JOIN ths_concept_index i2 ON i2.ts_code = d.ts_code
    WHERE d.trade_date = (SELECT MAX(trade_date) FROM ths_concept_daily
                          WHERE trade_date <= %(d)s)
),
cf AS (
    SELECT concept_name, snapshot_date, main_net_inflow_yi,
           ROW_NUMBER() OVER (PARTITION BY concept_name ORDER BY snapshot_date DESC) AS rn
    FROM concept_flow_history
    WHERE period = 'day'
      AND concept_name IN (SELECT DISTINCT concept_name FROM cons)
      AND snapshot_date <= %(d)s AND snapshot_date >= %(d)s::date - INTERVAL '20 days'
),
cflat AS (
    SELECT l.concept_name, l.main_net_inflow_yi AS latest_yi, p.main_net_inflow_yi AS yi_5ago
    FROM cf l LEFT JOIN cf p ON p.concept_name = l.concept_name AND p.rn = 6
    WHERE l.rn = 1
),
ranked AS (
    SELECT c.code, c.concept_name, h.hot_num, f.latest_yi, f.yi_5ago,
           ROW_NUMBER() OVER (PARTITION BY c.code
                              ORDER BY f.latest_yi DESC NULLS LAST) AS rn_flow,
           ROW_NUMBER() OVER (PARTITION BY c.code
                              ORDER BY h.hot_num DESC NULLS LAST) AS rn_hot
    FROM cons c
    LEFT JOIN cflat f ON f.concept_name = c.concept_name
    LEFT JOIN chot h ON h.concept_name = c.concept_name
)
SELECT code,
       MAX(concept_name) FILTER (WHERE rn_flow = 1) AS flow_concept,
       MAX(latest_yi)    FILTER (WHERE rn_flow = 1) AS flow_latest_yi,
       MAX(yi_5ago)      FILTER (WHERE rn_flow = 1) AS flow_yi_5ago,
       MAX(concept_name) FILTER (WHERE rn_hot = 1) AS hot_concept,
       MAX(hot_num)      FILTER (WHERE rn_hot = 1) AS hot_concept_num
FROM ranked GROUP BY code
"""

_SQL_SW = """
WITH mem AS (
    SELECT DISTINCT ON (code) code, l1_code, l1_name
    FROM sw_industry_member
    WHERE code = ANY(%(codes)s) AND out_date IS NULL
    ORDER BY code, in_date DESC
),
ind AS (
    SELECT DISTINCT ON (ts_code) ts_code, pe
    FROM sw_industry_daily
    WHERE trade_date <= %(d)s AND trade_date >= %(d)s::date - INTERVAL '20 days'
    ORDER BY ts_code, trade_date DESC
)
SELECT m.code, m.l1_name, i.pe AS industry_pe
FROM mem m LEFT JOIN ind i ON i.ts_code = m.l1_code
"""

_PERIODIC_REPORT_PUBLISHED_COND_SQL = """
        ca.code = dd.code
        AND COALESCE(ca.published_at, ca.ann_date::timestamp AT TIME ZONE 'Asia/Shanghai')
            >= (dd.end_date + 1)::timestamp AT TIME ZONE 'Asia/Shanghai'
        AND COALESCE(ca.published_at, ca.ann_date::timestamp AT TIME ZONE 'Asia/Shanghai')
            < (%(d_next)s::date + TIME '09:00') AT TIME ZONE 'Asia/Shanghai'
        AND position(to_char(dd.end_date, 'YYYY') in ca.title) > 0
        AND ca.title ~ (CASE EXTRACT(month FROM dd.end_date)::int
                            WHEN 3 THEN '一季度报告'
                            WHEN 6 THEN '半年度报告'
                            WHEN 9 THEN '三季度报告'
                            ELSE '(^|[^半])年度报告' END)
        AND ca.title !~ '摘要|延期|推迟|暂缓'
"""
#: 「还没发」= 上面那组条件**查不到**公告(`dd` = `disclosure_date` 行)
_PERIODIC_REPORT_NOT_YET_PUBLISHED_SQL = f"""
  AND NOT EXISTS (
      SELECT 1 FROM company_announcement ca
      WHERE {_PERIODIC_REPORT_PUBLISHED_COND_SQL}
  )
"""

# Q13 事件日历(未来14天 · 财报三源近7日披露+未来窗口:无交易所预约表 · 实况修正)
_SQL_CAL_EARNINGS = f"""
SELECT code, ann_date, 'forecast' AS kind
FROM earnings_forecast
WHERE code = ANY(%(codes)s)
  AND ann_date >= %(d)s::date - INTERVAL '7 days' AND ann_date <= %(d)s::date + INTERVAL '14 days'
UNION ALL
SELECT code, ann_date, 'express'
FROM earnings_express
WHERE code = ANY(%(codes)s)
  AND ann_date >= %(d)s::date - INTERVAL '7 days' AND ann_date <= %(d)s::date + INTERVAL '14 days'
UNION ALL
SELECT code, announcement_date, 'report'
FROM financial_statements
WHERE code = ANY(%(codes)s)
  AND announcement_date >= %(d)s::date - INTERVAL '7 days'
  AND announcement_date <= %(d)s::date + INTERVAL '14 days'
UNION ALL
-- 🔴 DEC-178:上面三源**全是已公告事件**(回答「过去 7 天谁出了」),
-- 而本段名叫「事件日历(未来14天)」。`disclosure_date` 是唯一的**未来**事件源:
-- actual_date IS NULL = 尚未披露 · pre_date = 预约披露日。
-- 用途:下注前知道「这票 T+N 出财报」⇒ 仓位/止损由裁决庭裁量(只进信息面,不做机械闸)。
SELECT dd.code, dd.pre_date AS ann_date, 'due'
FROM disclosure_date dd
WHERE dd.code = ANY(%(codes)s)
  AND dd.actual_date IS NULL AND dd.pre_date IS NOT NULL
  AND dd.pre_date >= %(d)s::date AND dd.pre_date <= %(d)s::date + INTERVAL '14 days'
{_PERIODIC_REPORT_NOT_YET_PUBLISHED_SQL}
UNION ALL
-- 🔴 2026-10-31:预约表还写着「未披露」但公告已发(见上方 `_PERIODIC_REPORT_PUBLISHED_COND_SQL`)⇒ 记一条已披露的正报,
--    日期取那条公告自己的 `ann_date`(盘后公告记次一自然日 · 与 `financial_statements.announcement_date` 同口径);
--    此后 `financial_statements` 入库会再出一行同日正报 ⇒ 读方按 (kind, 日期) 去重。
SELECT dd.code, pub.ann_d, 'report'
FROM disclosure_date dd
JOIN LATERAL (
    SELECT min(ca.ann_date) AS ann_d FROM company_announcement ca
    WHERE {_PERIODIC_REPORT_PUBLISHED_COND_SQL}
) pub ON pub.ann_d IS NOT NULL
WHERE dd.code = ANY(%(codes)s)
  AND dd.actual_date IS NULL AND dd.pre_date IS NOT NULL
  AND dd.pre_date >= %(d)s::date AND dd.pre_date <= %(d)s::date + INTERVAL '14 days'
"""

# G-1(2026-08-21 · AUDIT-2026-08-21 §2)· 加流通占比现算:float_ratio 是**占总股本 %**
# (0060 真测),而抛压判据是流通口径 ⇒ circ_pct = float_share × close / (circ_mv_yi×1e8)。
# 与 kill_materialize._UNLOCK_SQL 同款口径(那边挂腿 · 这边旗标,阈值同 15)。
_SQL_CAL_UNLOCK = """
WITH u AS (
    -- 2026-10-31 · NULLIF NaN:库里存量 NaN 的 float_ratio 会把整组 SUM 变成 NaN(写方已改 NULL · 存量待回写)
    SELECT code, float_date, SUM(NULLIF(float_ratio, 'NaN')) AS float_ratio,
           SUM(NULLIF(float_share, 'NaN')) AS float_share
    FROM share_float_unlock
    WHERE code = ANY(%(codes)s) AND float_date > %(d)s
      AND float_date <= %(d)s::date + INTERVAL '14 days'
    GROUP BY code, float_date
)
SELECT u.code, u.float_date, u.float_ratio,
       CASE WHEN db.circ_mv_yi IS NOT NULL AND db.circ_mv_yi > 0 AND q.close IS NOT NULL
            THEN u.float_share * q.close / (db.circ_mv_yi * 1e8) * 100.0 END AS circ_pct
FROM u
LEFT JOIN LATERAL (
    SELECT close FROM daily_quotes q WHERE q.code = u.code AND q.trade_date <= %(d)s
    ORDER BY trade_date DESC LIMIT 1
) q ON TRUE
LEFT JOIN LATERAL (
    SELECT circ_mv_yi FROM daily_basic_daily b WHERE b.code = u.code AND b.trade_date <= %(d)s
    ORDER BY trade_date DESC LIMIT 1
) db ON TRUE
ORDER BY u.code, u.float_date
"""

# G-1 大解禁旗标线 = 挂腿阈值同一真相(复核轮收单:两处各写 15.0 靠注释互指必漂)
from src.fetch.kill_materialize import _UNLOCK_CIRC_PCT_MIN as UNLOCK_WARN_CIRC_PCT  # noqa: E402

# ex_date 为 text YYYYMMDD(实况真核)· 正则守护后 to_date
_SQL_CAL_DIVIDEND = r"""
SELECT DISTINCT code, to_date(ex_date, 'YYYYMMDD') AS ex_d
FROM dividend_events
WHERE code = ANY(%(codes)s) AND ex_date ~ '^\d{8}$'
  AND to_date(ex_date, 'YYYYMMDD') > %(d)s
  AND to_date(ex_date, 'YYYYMMDD') <= %(d)s::date + INTERVAL '14 days'
ORDER BY code, ex_d
"""

_SQL_PLEDGE = """
SELECT DISTINCT ON (code) code, pledge_ratio AS pledge_pct
FROM pledge_stat_weekly
WHERE code = ANY(%(codes)s)
ORDER BY code, end_date DESC
"""

# 近3日快讯 · **每票各取最新 3 条**(SQL 侧分票,不再全局 LIMIT)
#
# 🔴 2026-08-15(阶段 0 E · 下游全量复核 DESIGN-C 纪律 7)· 原写法是
# `ORDER BY publish_ts DESC LIMIT 500` + Python 层每票截 ≤3。两个截断口径不一致,
# 后果是**跨票挤兑**:全局按时间排序 ⇒ 一只当天特别吵的票能把另一只票三天前的
# 全部新闻挤出 500 名之外,那只票的 `anns` 就空了 —— 而卡面看不出是「没有新闻」
# 还是「被别的票挤掉了」。
#
# **实测触顶,不是假设**:近 20 日按当日证据包 codes 复算,2026-08-14 = **551 行** ·
# 08-13 = 535 行,都 > 500。⇒ 那两天至少有票的新闻被静默挤掉。
#
# 治法与 `event_sentinel` 分源配额同形:**把截断从「全局排序」改成「分实体配额」**。
# 直接在 SQL 里 `ROW_NUMBER() PARTITION BY code` 取前 3,与 Python 的 ≤3 口径合一 ——
# 一个口径只写一次,就不会再出现两处截断互相打架。
_ANNS_PER_CODE = 3
_SQL_ANNS = """
WITH ranked AS (
    SELECT code, title, published_at AS publish_ts,
           ROW_NUMBER() OVER (
               PARTITION BY code ORDER BY COALESCE(published_at, ann_date::timestamptz) DESC
           ) AS rn
    FROM company_announcement
    WHERE code = ANY(%(codes)s::text[])
      AND (
        (published_at IS NOT NULL
         AND published_at >= (%(d)s::date - INTERVAL '3 days') AT TIME ZONE 'Asia/Shanghai'
         AND published_at <  (%(d_next)s::date + TIME '09:00') AT TIME ZONE 'Asia/Shanghai')
        OR
        (published_at IS NULL
         AND ann_date >= %(d)s::date - INTERVAL '3 days'
         AND ann_date <= %(d_next)s::date)
      )
)
SELECT code, title, publish_ts FROM ranked WHERE rn <= %(per_code)s ORDER BY code, rn
"""

# 调研 30d:双源 UNION 去重(同日同码算一次)
_SQL_SURVEY = """
SELECT code, COUNT(*) AS n FROM (
    SELECT code, survey_date AS sd FROM institution_survey
    WHERE code = ANY(%(codes)s)
      AND survey_date > %(d)s::date - INTERVAL '30 days' AND survey_date <= %(d)s
    UNION
    SELECT code, surv_date FROM stk_surv_records
    WHERE code = ANY(%(codes)s)
      AND surv_date > %(d)s::date - INTERVAL '30 days' AND surv_date <= %(d)s
) u GROUP BY code
"""

_SQL_DECISIONS = """
SELECT code, decision_date, action_type, holding_horizon, t5_alpha, t20_alpha
FROM (
    SELECT stock_code AS code, decision_date, action_type::text AS action_type,
           holding_horizon, t5_alpha_x AS t5_alpha, t20_alpha_x AS t20_alpha,
           ROW_NUMBER() OVER (PARTITION BY stock_code ORDER BY decision_date DESC) AS rn
    FROM decision_observations
    WHERE stock_code = ANY(%(codes)s) AND voided_at IS NULL
) t WHERE rn <= 5
ORDER BY code, decision_date DESC
"""

# 🔴 Q16 孤儿观察面(ISSUE-0817A · 2026-08-16)· `revisit_watch` / `missed_opportunity_watch`
#
# 两个本地 0-LLM job 每天照常写(近 14 天各 10 行),而它们的**读方写在
# `evening_recommendation` §d/§e —— 那个宿主 v4 已 `enabled=false`** ⇒ 规则永不执行。
# 「代码层的能活,spec 层挂宿主的会丢」(铁律 31 v4 自己写下的规律)又应验一次,
# 与 DEC-169 #8 下注单仪表盘静默消失 17 天同型。
#
# 🔑 **为什么落证据包而不是把那两段规则搬进 `daily_council` spec**:
# 能放进机械层的优先放机械层(铁律 36.1:机器算比 LLM 记可靠 · 规则预算线已随 DEC-279 ⑨ 取消)。
# 证据包正是裁决庭的**唯一读物** ⇒ 摆在这里它一定被看见。
# ⚠️ 只**摆事实不给指令**:两个 job 自己产的 `instruction` 字段原样带出,
# 由裁决庭按它既有的处置纪律走 —— 机械层不发明新裁决口径。
_SQL_ORPHAN_WATCH = """
SELECT DISTINCT ON (task_id) task_id, date, stock_codes, analysis_layer
FROM intraday_analysis
WHERE task_id IN ('revisit_watch', 'missed_opportunity_watch')
  AND date >= %(d)s::date - 7
ORDER BY task_id, date DESC, created_at DESC
"""

# Q1b 日内节律(`intraday_bars_daily` → 证据包)· **2026-08-11 DEC-177 · 真正的消费方在这里**
#
# 🔴 为什么落证据包而不是给 LLM 一个 MCP 工具:
#   `low_time_median` / `low_before_high_pct` 是**该票的慢变量节律**(几十个交易日才变一点)。
#   慢变量应当由**机械层预计算好摆上桌**,而不是让 LLM 每天多调一次工具去搬 ——
#   那既烧 token,还必然有人忘记调(CLAUDE.md 哲学3「LLM 只做判断不做数据搬运」)。
#   MCP `query_intraday_path` 保留给 **ad-hoc 深究**(人问的时候用),不是日常通道。
#
# 怎么用(消费方 = 20:30 段1 做T 授权 / 07:00 做T 战术层):
#   · `low_before_high_pct` 高 ⇒ 该票「先卖高后买低」的倒T 当日多半闭不了环
#     (DEC-176 已裁倒T 降级 —— 本字段是那条裁决**在个票层面的可核对证据**)
#   · `low_time_median` ⇒ 正T 买入线通常几点被打到 ⇒ 战术层知道该等到几点,不必全天盯
#   ⚠️ **不是闸**(DEC-176 §6.5「重测出结论前不许做成闸」)· 只做信息面。
#
# 窗口 60 交易日:节律要够新(半年前的节律对今天没用),又要够多样本(60 个足够看中位数)。
_SQL_INTRADAY_RHYTHM = """
WITH d AS (
    SELECT code, trade_date,
           (array_agg(bar_time ORDER BY high DESC, bar_time))[1] AS high_t,
           (array_agg(bar_time ORDER BY low  ASC,  bar_time))[1] AS low_t,
           count(*) AS bars_n,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM intraday_bars_daily
    WHERE code = ANY(%(codes)s) AND granularity = '1min' AND trade_date <= %(d)s
    GROUP BY code, trade_date
)
SELECT code,
       count(*) AS days_n,
       count(*) FILTER (WHERE low_t < high_t) AS lbh_n,
       (percentile_disc(0.5) WITHIN GROUP (ORDER BY low_t))::text AS low_time_median
FROM d
WHERE rn <= 60 AND bars_n >= 200
GROUP BY code
"""

# Q1c 一致预期上修事件(`consensus_report_rc` → 证据包 seg2)· **DEC-178 接线 · 2026-08-12**
#
# 🔴 为什么落 seg2「资金」段而不是单开一段,也不是只留 MCP 工具:
#   接线时(DEC-178)的设计意图是「资金流的正交第二维」(资金流入 ∧ 上修 = 吸筹坐实);
#   🔴 2026-10-03 起读法改为**叙事温度计**(DEC-263 E2 · DEC-263 E2 本库检验:首家 EPS 上修 >2% 后 t20 中位 −1.27% vs 基准 −0.53% · n=1,367 ⇒ 卖方追认已发生的价格);
#   吸筹 / 派发的分辨归博弈表建仓 / 派发签名。仍与资金流同一行,是为了让「深下修 + 资金流出」并排可见。
#   而 MCP `query_consensus_revision` 是 **ad-hoc 通道**(人问才调),不是日常通道 ——
#   DEC-177 收尾轮已经在这上面栽过一次(铁律 36.2:建了工具 ≠ 有任务会调它)。
#
# ⚠️ `ts_code` 存的是 **6 位裸码**(`consensus_rc.py:163` 写入时 `.split(".")[0]` 剥了后缀),
#    与证据包 code 同构;若上游哪天改回带后缀,这里会**静默零命中**。
# 🔴 阶段 1 项3(2026-08-16 · ISSUE-0815A)· **必须带 `np`**:
#    `compute_revisions` 的主口径已从 `eps` 换成 `np`(净利润 · 股本中性),
#    这里不 select `np`,seg2 就会**静默退回 eps 口径** —— 送转票继续被读成「共识下修」,
#    而 MCP 那一侧已经修好 ⇒ 同一个概念两条路给出相反结论,比全错更难发现。
#    (「只修一半」正是本项目反复栽的形态:三源各叠两个 bug、只修一个仍恒 0。)
# 🔴 阶段 1 项4 同批补 `min_price/max_price/rating`:seg5 的卖方目标价交叉验证读它们。
#    (`tp` **不在这里** —— 它是利润总额不是目标价,见 consensus_revision 模块头。)
_SQL_CONSENSUS_RC = """
SELECT ts_code AS code, report_date, org_name, quarter, eps, np,
       min_price, max_price, rating
FROM consensus_report_rc
WHERE ts_code = ANY(%(codes)s)
  AND report_date >= (%(d)s::date - 180)
ORDER BY ts_code, org_name, quarter, report_date
"""

_SQL_FWD = _SQL_FORWARD_EPS

# ⭐ DEC-144 票级接全(2026-09-18用户拍板)· 该票在 active 方向里的**系统自测 EPS**(typed · DRIFT-01 票级守卫)。
#   票级 `key_stocks[].system_eps_forward` 优先;方向级 `valuation_anchor.system_eps_forward` 带 `code` 的(锚票镜像)次之;
#   同一只票挂多条方向时取 as_of 最新的一份。
#   🔴 只供卡面双栏(seg5)与影子对账 —— **永不进 RR / 目标价 / 任何自动数值项**(DEC-144 §5 · EPS_DUAL_COLUMN_SPEC §5)。
_SQL_SYS_EPS = """
SELECT DISTINCT ON (code) code, direction_key, sef, level FROM (
    SELECT ks->>'code' AS code, ad.direction_key, ks->'system_eps_forward' AS sef, 'stock' AS level
    FROM active_directions ad, jsonb_array_elements(COALESCE(ad.key_stocks, '[]'::jsonb)) ks
    WHERE ad.status = 'active' AND ks->>'code' = ANY(%(codes)s)
      AND jsonb_typeof(ks->'system_eps_forward') = 'object'
    UNION ALL
    SELECT ad.valuation_anchor->'system_eps_forward'->>'code' AS code, ad.direction_key,
           ad.valuation_anchor->'system_eps_forward' AS sef, 'direction' AS level
    FROM active_directions ad
    WHERE ad.status = 'active'
      AND jsonb_typeof(ad.valuation_anchor->'system_eps_forward') = 'object'
      AND ad.valuation_anchor->'system_eps_forward'->>'code' = ANY(%(codes)s)
) u
ORDER BY code, (level = 'stock') DESC, sef->>'as_of' DESC NULLS LAST
"""

_SQL_REPEAT_BET = """
WITH d AS (
    SELECT stock_code AS code, decision_date, t20_alpha_x AS t20_alpha
    FROM decision_observations
    WHERE stock_code = ANY(%(codes)s)
      AND action_type IN ('buy', 'conditional_buy')
      AND decision_class IS DISTINCT FROM 'execution'
      AND voided_at IS NULL
      AND decision_date <= %(d)s::date + 1
), m AS (
    SELECT code, t20_alpha, decision_date,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY decision_date)      AS rn_asc,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY decision_date DESC) AS rn_desc
    FROM d WHERE t20_alpha IS NOT NULL
)
SELECT d.code,
       count(*)                                                   AS n_bets,
       min(d.decision_date)::date                                 AS first_bet,
       max(d.decision_date)::date                                 AS last_bet,
       (SELECT count(*) FROM m WHERE m.code = d.code)             AS n_matured,
       (SELECT round(t20_alpha::numeric, 2) FROM m
         WHERE m.code = d.code AND m.rn_asc = 1)                   AS first_alpha,
       (SELECT round(t20_alpha::numeric, 2) FROM m
         WHERE m.code = d.code AND m.rn_desc = 1)                  AS last_alpha,
       (SELECT round(avg(t20_alpha)::numeric, 2) FROM m
         WHERE m.code = d.code)                                    AS avg_alpha
FROM d GROUP BY d.code
"""

# Q1d 前十大流通股东最新一期(私募/机构主体的**真持仓额与环比变动**)· DEC-178 ·用户拍板
#
# 为什么要它:`chip_persona_daily` 的五主体是**打分**不是资金额,而用户要的是
# 「主力/私募/游资/散户/量化」的**资金主体化**。前十大流通股东给的是真股数 + 真变动。
#
# ⚠️ **`holder_type` 里没有「私募」这个类别**(真核取值:自然人/一般企业/开放式投资基金/
#    其他金融产品/投资公司/风险投资公司/社保/保险/银行/证券/基金专户/资产管理公司/信托…)
#    ⇒ 按 `holder_type='私募'` 过滤会**零命中且静默**。私募只能靠 `holder_name` 形态识别。
# ⚠️ 口径是**下界不是全貌**:只看得到进了前十大流通股东的那部分;季度频率;
#    「香港中央结算」是陆股通通道不是机构,必须排除。
_SQL_TOP10_FLOAT = """
WITH latest AS (
    SELECT code, max(end_date) AS ed
    FROM top10_floatholders_periodic
    WHERE code = ANY(%(codes)s)
    GROUP BY code
)
SELECT f.code, f.end_date, f.holder_name, f.holder_type,
       f.hold_float_ratio, f.hold_change
FROM top10_floatholders_periodic f
JOIN latest l ON l.code = f.code AND l.ed = f.end_date
"""

# Q1e AH 溢价(2026-08-12用户拍板接进证据包)
# ⚠️ 覆盖面 = 全部 AH 两地上市对(DEC-230 起 iFinD 问财 · 09-16 共 204 对)⇒ 非两地上市票这一行恒空是正常的。
# ⚠️ 列名是 `code_a` / `code_h`(不是 `code`)· 口径 = iFinD「a股溢价率」(窗口自 2026-05-18 起,切换时整段按 iFinD 重取)。
_SQL_AH_PREMIUM = """
WITH r AS (
    SELECT code_a AS code, snapshot_date, premium_pct,
           percent_rank() OVER (PARTITION BY code_a ORDER BY premium_pct) AS pctile,
           ROW_NUMBER() OVER (PARTITION BY code_a ORDER BY snapshot_date DESC) AS rn
    FROM ah_premium_daily
    WHERE code_a = ANY(%(codes)s) AND snapshot_date <= %(d)s
)
SELECT code, snapshot_date, premium_pct, pctile
FROM r WHERE rn = 1
"""

_SQL_REFLECTIONS = f"""
SELECT code, failure_pattern, lesson_text, confidence_1_10
FROM (
    SELECT applicable_setup->>'code' AS code, failure_pattern, lesson_text, confidence_1_10,
           ROW_NUMBER() OVER (PARTITION BY applicable_setup->>'code'
                              ORDER BY {_REFLECTION_ORDER_SQL}) AS rn
    FROM reflections
    WHERE applicable_setup->>'code' = ANY(%(codes)s)
      AND {_REFLECTION_STATUS_SQL}
) t WHERE rn <= 3
"""

# Q17 候选池 meta(滞留天数/来源/entry_stage)
_SQL_POOL = """
SELECT code, source, entry_stage, added_at
FROM candidate_pool WHERE code = ANY(%(codes)s) AND removed_at IS NULL
"""

# 🔴 DEC-213 §1.4 / PLAN 4.10(2026-09-03)· **出场质量最新一行**(读方① · 持仓段那一行)。
# 只取 `cycle_state='open'` 的最新快照 —— 非持仓票天然无行(恒空是正常的,与 `ah` 同款)。
# ⚠️ 口径**一个字都不在这里算**:回吐/capture/兑现价全部由 `exit_quality` job 落库,
#    本处只取行。证据包自己再算一遍 = 同一个概念两处定义(本项目病史第一复发点)。
# `pending_work #242`(2026-09-17 改机器面)· 财报季战备:下一期预约披露日(不限 14 天窗)+ 预告风险线读数。
# 🔴 最新一期按 `report_period` 取,**不按 `announcement_date`** —— tushare 时代的 financial_statements
#    把 2025Q1 行的公告日覆盖成了 2026Q1 的公告日(约 6 千行 · #679 换 iFinD 写方时治本),按公告日排会取错期。
_SQL_EARNINGS_NEXT = f"""
SELECT c.code, d.pre_date, d.end_date, f.report_period, f.net_profit, f.net_profit_yoy_pct
FROM unnest(%(codes)s::text[]) AS c(code)
LEFT JOIN LATERAL (
    SELECT dd.pre_date, dd.end_date FROM disclosure_date dd
    WHERE dd.code = c.code AND dd.actual_date IS NULL AND dd.pre_date >= %(d)s::date
{_PERIODIC_REPORT_NOT_YET_PUBLISHED_SQL}
    ORDER BY dd.pre_date LIMIT 1
) d ON true
LEFT JOIN LATERAL (
    SELECT report_period, net_profit, net_profit_yoy_pct FROM financial_statements
    WHERE code = c.code AND report_period ~ '^[0-9]{{4}}Q[1-4]$'
    ORDER BY report_period DESC LIMIT 1
) f ON true
"""

#: 预告风险线(AUDIT-2026-08-21 R5-8 口径 · 只印不闸):上一期净利为负,或净利同比绝对值 ≥50%
PREVIEW_RISK_YOY_ABS = 50.0


def preview_risk_flag(net_profit: Any, yoy_pct: Any) -> str | None:
    """上一期读数 → 预告风险线旗标(纯函数)· 读数缺 ⇒ None(不是「无风险」,是判不出)."""
    np_ = _f(net_profit)
    yoy = _f(yoy_pct)
    if np_ is not None and np_ < 0:
        return "上期亏损"
    if yoy is not None and abs(yoy) >= PREVIEW_RISK_YOY_ABS:
        return f"上期净利同比{yoy:+.0f}%"
    return None


_SQL_EXIT_QUALITY = """
SELECT DISTINCT ON (code) code, as_of, giveback_pct, mfe_close, mfe_high, capture_ratio,
       realize_target, target_touched, days_mfe_to_exit, measurable, unmeasurable_reason
FROM exit_quality_daily
WHERE code = ANY(%(codes)s) AND cycle_state = 'open'
ORDER BY code, as_of DESC
"""

# Q18 早期脚印 · 🔴 DEC-263 E2 ②(2026-10-03):`early_footprint_scores` 池内停写 ⇒ 本段改读博弈表**建仓签名**
#   (机构席位净买 ∧ 户数降 ∧ 横盘缩量 ∧ 筹码收敛 ∧ 调研升 ∧ 大宗机构接盘 · 三值 + 逐条依据)。
#   H-2 的「分高看不到高在哪一源」原则不变:sig_basis 逐条上桌。键名 footprint_* 保留(段 JSON 读方不改名)。
_SQL_FOOTPRINT = """
SELECT DISTINCT ON (code) code, trade_date AS score_date, accumulate_sig,
       sig_basis -> 'accumulate' AS accumulate_basis, block_inst_takeover_20d_yuan
FROM stock_game_state_daily WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
ORDER BY code, trade_date DESC
"""

# Q19 涨跌停(数据日当日 · 非榜=平 结构性零)
_SQL_LIMIT = """
SELECT code, limit_status, limit_times, open_times
FROM limit_list_daily WHERE code = ANY(%(codes)s) AND trade_date = %(d)s
"""

# Q20 竞价快照(仅落库 JSONB · 不进渲染版 · R1#10 扳机零依赖证据包)
_SQL_AUCTION = """
SELECT code, auction_price, auction_volume, auction_amount, cancel_rate, gap_pct, amt_ratio
FROM auction_snapshot_daily WHERE code = ANY(%(codes)s) AND trade_date = %(d)s
"""

# Q21 五主体标签(当日 · 缺退 T-1..T-5 标 stale · design_D §7)
_SQL_PERSONA = """
SELECT DISTINCT ON (code) code, trade_date, retail, hotmoney, inst, quant, nt,
       label, signals, coverage_n
FROM chip_persona_daily
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
  AND trade_date >= %(lo5)s
ORDER BY code, trade_date DESC
"""

# DEC-261 批 3 后半(2026-10-02)· 票级博弈状态最近一行(19:57 写 · 20:08 建包读 · 全是读数不进闸 DEC-227)
_SQL_GAME_STATE = """
SELECT DISTINCT ON (code) code, trade_date, eff_turnover_pct, eff_float_basis, px_vs_strong_cost_pct,
       px_vs_chip_cost_pct,
       buyer_20d, seller_20d, retail_absorb_score, quant_participation, quant_parts,
       overhead_chip_pct_5, overhead_chip_pct_10, below_chip_pct_5, pullback_support, pullback_support_kind,
       margin_liq_price, supply_calendar_30d_pct, distribute_sig, accumulate_sig,
       -- 2026-11-12 · ⑦b 上方套牢真实成交核对(只取这一键 · 签名逐条不在这里印)· `game_state_lines.overhead_understate_note`
       jsonb_build_object('overhead_check', sig_basis -> 'overhead_check') AS sig_basis,
       -- 2026-11-23 · 台账 #1250 第三轮:派系表有、龙虎榜明细无的席位缺位说明(只取这一键 · `game_deep_line` 身份读数后印)
       jsonb_build_object('identity_faction_gap', as_of -> 'identity_faction_gap') AS as_of
FROM stock_game_state_daily
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
  AND trade_date >= %(lo5)s
ORDER BY code, trade_date DESC
"""

# Q22 保险丝 verified 槽(全局)
_SQL_FUSE = """
SELECT stampede_state, rescue_state FROM market_fuse_daily
WHERE trade_date = %(d)s AND slot = 'verified_2005'
"""

# Q23 大盘 regime 最新行(全局一句)
_SQL_REGIME = """
SELECT date, composite_stance, offensive_defensive, macro_label
FROM regime_context WHERE date <= %(d)s ORDER BY date DESC LIMIT 1
"""

# Q24 名字真核(闸门12 对偶:包头 name 一律 stocks 表 · 不从别处抄)
_SQL_NAMES = "SELECT code, name FROM stocks WHERE code = ANY(%(codes)s)"

# Q25 情绪相位(verified 槽优先 → intraday → 前日 stale · DEC-168 三态)
# 🔴 **DEC-212 §1.5 / DEC-210 E-5 明令保留**(2026-09-02):相位到了这里之后**只被印出来给人看**,不参与任何计算 —— 这正是 E-5 保留的「显示与记录」那一类。
#    seg4 只把它摆成事实(含 stale / @MM-DD 时点标),庭读到它可以写进理由,
#    但**不得据它调仓位 / 兑现窗 / 腿型**(DEC-212 §1.5 / DEC-210 E-5 · 原 SOFT_GATES §4.05 已随 DEC-218 D11 归档)。
# 0162(DEC-199)· 槽过滤:rt1000/rt1330 粗估行 phase=NULL,五相三态判定不许读到
_SQL_SENTIMENT = """
SELECT date, slot, phase FROM sentiment_phase_daily
WHERE date <= %(d)s AND slot IN ('intraday','verified')
ORDER BY date DESC, CASE slot WHEN 'verified' THEN 0 ELSE 1 END
LIMIT 4
"""

# Q26 席位标签维表(全局 · Python ILIKE 语义子串匹配)
_SQL_SEAT_TAGS = "SELECT pattern, tag, weight FROM seat_tags WHERE active"

# T 日上游缺检测:近 14 天内最近一个「行数达标」的交易日(design_D §7 行1)
_SQL_DATA_DATE = """
SELECT trade_date, COUNT(*) AS n FROM daily_quotes
WHERE trade_date <= %(t)s AND trade_date >= %(t)s::date - INTERVAL '14 days'
GROUP BY trade_date
HAVING COUNT(*) >= %(min_rows)s
ORDER BY trade_date DESC LIMIT 1
"""

_SQL_T_DAY_COUNT = "SELECT COUNT(*) AS n FROM daily_quotes WHERE trade_date = %(t)s"


# ════════════════════ 纯函数层:七段 builder(可单测 · 输入=预取行 dict · 输出 JSON 安全)════════════════════


def _ratio_pct(a: Any, b: Any) -> float | None:
    """a/b-1 → %(除零/缺失 → None)"""
    fa, fb = _f(a), _f(b)
    if fa is None or fb is None or fb == 0:
        return None
    return (fa / fb - 1.0) * 100.0


def _pos_pct(close: Any, lo: Any, hi: Any) -> float | None:
    """(close-min)/(max-min)×100 · 区间退化 → None"""
    c, lo_f, hi_f = _f(close), _f(lo), _f(hi)
    if c is None or lo_f is None or hi_f is None or hi_f <= lo_f:
        return None
    return (c - lo_f) / (hi_f - lo_f) * 100.0


def classify_seat(dept: Any, seat_tags: list[dict[str, Any]]) -> str:
    """营业部/席位名 → 标签(硬规则 + seat_tags **归一后** 子串匹配 · 匹配不到=other)

    ⚠️ 批3 B3-6 钦定(2026-08-09)· 重大变更需用户当场拍板
    **修的是「实现了但没挂上」**(与批2 A-2 同族):`normalize_seat_name` 早在 2026-08-01
    就为同一个问题写好了(注释原文「裸 ILIKE 全漏 · 必须归一化后 contains」),而这里做的
    是**裸子串匹配** ⇒ 打击面真核 @2026-08-09:6 条 pattern 对近 30 天 **2,083 个真实席位名
    命中 0 个**,`_seat_mix` 对每只票恒返 `{游0 机0 量0 其N}`。
    交接件说「席位构成事实已端上桌」——**那个前提本身不成立**(C-1「游资席位恒为 0」坐实,
    且三类全 0 不止游资)。
    归一后 6 条命中 4 条;剩 2 条是**数据侧**问题,不在代码能修的范围:
      · `华鑫证券总部` —— 真库无此席位(无害)
      · `国泰君安证券总部` —— **券商已并购改名「国泰海通」**,真名 `国泰海通证券股份有限公司总部`
        (866 行 · 第 3 大席位)⇒ 需人工更 `seat_tags` 一行(OPEN-ITEMS 已裁定该表靠周会人工维护)
    """
    from src.fetch.chip_persona import normalize_seat_name

    name = str(dept or "")
    if not name:
        return "other"
    # 硬规则(字面即身份 · 不依赖白名单)
    if "机构专用" in name:
        return "institution"
    if "股通专用" in name:  # 深股通/沪股通专用 = 陆股通,非游资非量化
        return "northbound"
    norm = normalize_seat_name(name)
    for t in seat_tags:
        pat = normalize_seat_name(t.get("pattern"))
        if pat and pat in norm:
            return str(t.get("tag") or "other")
    return "other"


# 批3 B3-6:席位段从「四个 int」升为「构成 + 方向」。
# 原 `_seat_mix` 只返 {hot_money,institution,quant,other} 四个计数 —— **无净买卖方向、无金额**,
# 于是「席位:游a机b量c其d」这行只能说明**谁在场**,说不了**在干什么**:
# 同样是 3 个游资席位,净买 +2 亿与净卖 −2 亿是完全相反的两件事,而卡面长得一模一样。
# 这就是 C-3「诲多 vs 真拉升」缺的那半 —— 构成是事实,意图要方向。
# `lhb_inst.net_buy` 本来就在表里(34,781 行),只是没人读。
_SEAT_TAGS: tuple[str, ...] = ("hot_money", "institution", "quant", "northbound", "other")


def _seat_mix(
    depts: list[Any], seat_tags: list[dict[str, Any]], nets: list[Any] | None = None
) -> dict[str, dict[str, Any]]:
    """返 {tag: {n, net}} · net 为该类席位净买合计(元 · 缺 nets 则恒 None 不伪造 0)"""
    mix: dict[str, dict[str, Any]] = {t: {"n": 0, "net": None} for t in _SEAT_TAGS}
    for i, d in enumerate(depts):
        tag = classify_seat(d, seat_tags)
        slot = mix[tag if tag in mix else "other"]
        slot["n"] += 1
        v = _f(nets[i]) if nets is not None and i < len(nets) else None
        if v is not None:
            slot["net"] = (slot["net"] or 0.0) + v
    return mix


def _seat_cell(slot: dict[str, Any]) -> str:
    """渲染一格:`3(+2.1亿)` · 无方向数据时只印个数不伪造 0"""
    n = int(slot.get("n") or 0)
    net = slot.get("net")
    if not n or net is None:
        return str(n)
    return f"{n}({'+' if net >= 0 else '−'}{abs(float(net)) / 1e8:.2f}亿)"


def seat_intent(mix: dict[str, dict[str, Any]]) -> str:
    """席位性质 × 净买方向 → 意图一词(C-3 缺的那半 · 纯函数)

    判据(只用在场且有方向的那几类,方向缺失时诚实返「方向缺」而不是猜):
    - 游资净买 > 0 且 机构净卖 < 0 → `游资接机构`(常见诱多形态:机构派发、游资承接)
    - 游资净买 > 0 且 机构净买 > 0 → `游资机构同向买`(承接力最强)
    - 游资净卖 < 0 → `游资派发`(不管别人怎样,主动方在跑)
    - 只有量化在场且净买 > 0 → `量化主导`(不构成产业逻辑背书)
    """
    hm = (mix.get("hot_money") or {}).get("net")
    inst = (mix.get("institution") or {}).get("net")
    quant = (mix.get("quant") or {}).get("net")
    if hm is None and inst is None and quant is None:
        return "方向缺"
    if hm is not None and hm < 0:
        return "游资派发"
    if hm is not None and hm > 0:
        if inst is not None and inst < 0:
            return "游资接机构"
        if inst is not None and inst > 0:
            return "游资机构同向买"
        return "游资净买"
    if quant is not None and quant > 0 and not hm and not inst:
        return "量化主导"
    return "方向混杂"


#: 日内节律的最小可用样本(少于此不出结论 · 免拿 5 天的节律当"该票的性格")
RHYTHM_MIN_DAYS = 20


def _rhythm_block(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """`_SQL_INTRADAY_RHYTHM` 行 → 证据包字段。样本不足或无行返 None(不伪造)。

    🔴 **`low_before_high_pct` 刻意不进本字段(2026-08-11 实测否决)**:
    244 只个股 × 各 60 交易日 —— 均值 **50.1%** · 标准差 **5.6pp**,
    而纯随机(p=0.5 · n=60)应有的标准差是 **6.5pp**
    ⇒ **实测离散度比二项噪声还小 = 个票之间零区分度**,它对所有票都是 50%。
    把它印在每张卡上 = **摆一个长得像信号的噪声**,会诱导裁决者据此区分个票。

    它唯一的价值是一条**全局结论**:「倒T 当日闭环概率 ≈ 50%,与个股无关」——
    那条支持 DEC-176 的倒T 降级,已写进 DEC-177,**不需要每天每票重印一遍**。
    (顺带证伪 DEC-176 §6 首日那个「9 只里 8 只 = 89%」的观察:那是纯噪声,该 DEC
     自标「示例非证据」是对的。)
    ⇒ 研究面仍可用:MCP `query_intraday_path` 保留该量,给 ad-hoc 与回测。

    留下的 `low_time_median` 才有结构:244 只分布 09:30档 102 / 10:00档 105 /
    10:30档 29 / 11:00档 8 —— 不是均匀分布,且对正T 战术层直接可用(该几点等)。
    """
    if not row:
        return None
    n = _i(row.get("days_n"))
    if n < RHYTHM_MIN_DAYS:
        return {"days_n": n, "insufficient": True}
    return {
        "days_n": n,
        # 正T 买入线通常几点被打到 ⇒ 战术层不必全天盯
        "low_time_median": row.get("low_time_median"),
        "insufficient": False,
    }


def build_seg_price(ctx: dict[str, Any], gctx: dict[str, Any]) -> dict[str, Any]:
    """§1.1 价格结构段(~120 字)· 无价=无包(上层 skip)· basic 缺 → 段降级"""
    price = ctx.get("price") or {}
    basic = ctx.get("basic")
    limit_row = ctx.get("limit")
    pool = ctx.get("pool") or {}
    # close = 原价(卡面印的、用户真下单的价)· close_q = 前复权价(一切跨日比较的坐标系)
    # DEC-212 §1.6:当日有因子时两者相等;因子未落库时 close_q 如实 None ⇒ 跨日量全 None
    close = _f(price.get("close"))
    close_q = _f(price.get("close_qfq"))
    n_days = _i(price.get("n_days"))
    n_days_qfq = _i(price.get("n_days_qfq"))
    low_conf = 0 < n_days < LOW_CONF_MIN_DAYS

    pct_chg = _ratio_pct(close_q, price.get("prev_close"))
    ret5 = _ratio_pct(close_q, price.get("close_r6"))
    ret20 = _ratio_pct(close_q, price.get("close_r21"))
    ret60 = _ratio_pct(close_q, price.get("close_r61"))
    pos60 = _pos_pct(close_q, price.get("low_60"), price.get("high_60"))
    pos250 = _pos_pct(close_q, price.get("low_250"), price.get("high_250"))
    bias_ma20 = _ratio_pct(close_q, price.get("ma20"))
    # `ISSUE-0825C`:原为 ATR14(TR 均值 ÷ 最新收盘)· 卡面印「ATR x%」不带窗口,与仓位 / 止损用的 ATR20 差 0.2~0.9pp
    # ⇒ 改为同式 ATR20(每根 TR 占前收 % 再平均 · 复权坐标系)· 印面标「ATR20」
    atr_pct = (
        _f(price.get("atr20_pct")) if close_q is not None else None
    )  # 复权面不可用 ⇒ 跨日量一律如实 None

    # 涨跌停:非榜=平(结构性零)
    if limit_row:
        status = str(limit_row.get("limit_status") or "")
        times = _i(limit_row.get("limit_times"))
        limit_txt = {"U": f"U{times}连板", "Z": "炸板", "D": "跌停"}.get(status, status or "平")
    else:
        limit_txt = "平"

    segment: dict[str, Any] = {
        "close": close,
        "pct_chg": pct_chg,
        "ret_5d": ret5,
        "ret_20d": ret20,
        "ret_60d": ret60,
        "pos_60d": pos60,
        "pos_250d": pos250,
        "bias_ma20": bias_ma20,
        "atr20_pct": atr_pct,
        "turnover": _f((basic or {}).get("turnover_rate")),
        "turnover_f": _f((basic or {}).get("turnover_rate_f")),
        "turnover_f_pctile_60": _f((basic or {}).get("tof_pctile")),
        "volume_ratio": _f((basic or {}).get("volume_ratio")),
        "limit_status": limit_txt,
        "stage": pool.get("entry_stage"),
        "auction": ctx.get("auction"),  # 仅落库 · 不进渲染(R1#10 扳机零依赖证据包)
        "quote_date": _iso(price.get("quote_date")),
        # PLAN 3.4 · 段数据日(≠ 包 data_date 时卡面印 `@MM-DD` · 见 `_stamp_as_of`)
        "as_of": _iso(price.get("quote_date")),
        "low_conf": low_conf,
        # DEC-212 §1.6 · 复权面可用性(上面每一个跨日量都建在它上面 · 缺 = 那些量如实 None)
        "close_qfq": close_q,
        "qfq_days": n_days_qfq,
        "price_basis": "qfq" if close_q is not None else "unavailable",
        # DEC-177 · 日内节律(近 60 交易日 · 慢变量)· **不是闸**,做T 授权/战术层的信息面
        "intraday_rhythm": _rhythm_block(ctx.get("rhythm")),
        "missing_semantics": {"limit_status": "zero", "turnover": "null"},
    }
    # 段降级:日频基础面缺行(null 源缺)· 或**复权面不可用**(跨日量整片 None ⇒ 位阶/
    # MA20/ATR 全空,而 ATR 是仓位的分母 —— 这种残缺必须上桌可见,不许静默当正常包)
    degraded = basic is None or close_q is None
    parts = [
        f"收{_num(close, 2)}({_pct(pct_chg)})",
        f"5d{_pct(ret5)}/20d{_pct(ret20)}/60d{_pct(ret60)}",
        f"位60d{_num(pos60, 0)}/250d{_num(pos250, 0)}" + ("(样本弱)" if low_conf else ""),
        f"偏MA20{_pct(bias_ma20)}",
        f"ATR20 {_num(atr_pct)}%",
        (
            f"换手{_num(segment['turnover'])}%/自由{_num(segment['turnover_f'])}%"
            f"(60d分位{_pc100(segment['turnover_f_pctile_60'])})"
            # 🔴 2026-10-31:这是交易所口径的量比(当日量 ÷ 前 5 个有成交日均量),日线表那列原名「量比5」量的是额 ⇒ 两边改名分清
            f" {LABEL_VOL_RATIO_EXCHANGE}{_num(segment['volume_ratio'], 2)}"
            if basic
            else f"换手{MISSING_MARK}"
        ),
        f"板:{limit_txt}",
    ]
    if pool.get("entry_stage"):
        parts.append(f"阶段:{pool['entry_stage']}")
    # ── W3(DEC-246 · 2026-09-26)· 三个 tushare 独有维度只印读数(不进闸)─────────────
    tdx = ctx.get("tdx")
    segment["tdx"] = None
    if tdx:
        _in, _out = _f(tdx.get("inner_vol_lots")), _f(tdx.get("outer_vol_lots"))
        _ratio = (_out / _in) if (_in and _out is not None and _in > 0) else None
        segment["tdx"] = {
            "as_of": _iso(tdx.get("tdx_date")),
            "outer_inner_ratio": round(_ratio, 3) if _ratio is not None else None,
            "attack": _f(tdx.get("attack")),
            "attack_pctile_self": _f(tdx.get("attack_pr")),
            "strength": _f(tdx.get("strength")),
            "strength_pctile_self": _f(tdx.get("strength_pr")),
            "activity": _f(tdx.get("activity")),
            "avg_turnover": _f(tdx.get("avg_turnover")),
            "n_days": _i(tdx.get("n_days")),
            "caliber": "通达信 bak_daily · 原单位 · 分位在本票自身历史内(W3-3 · 只印)",
        }
        _nd = segment["tdx"]["n_days"]
        _pr_txt = (
            f"自身分位{_pc100(segment['tdx']['attack_pctile_self'])}·n{_nd}"
            if _nd >= TDX_PCTILE_MIN_DAYS
            else f"分位待积累·n{_nd}"
        )
        parts.append(
            f"通达信:外/内盘{_num(_ratio, 2)} 攻击波{_num(segment['tdx']['attack'])}%({_pr_txt})"
            f" 强弱度{_signed(segment['tdx']['strength'])}"
        )
    ea = ctx.get("exch_alert")
    segment["exch_alert"] = None
    if ea and (_i(ea.get("shock_n")) or _i(ea.get("high_shock_n")) or ea.get("on_alert")):
        segment["exch_alert"] = {
            "shock_n": _i(ea.get("shock_n")),
            "high_shock_n": _i(ea.get("high_shock_n")),
            "on_alert": bool(ea.get("on_alert")),
            "last_date": _iso(ea.get("last_date")),
            "reason": (str(ea.get("reason") or "")[:40] or None),
            "alert_type": ea.get("alert_type"),
        }
        parts.append(
            "⚠交易所:"
            + (f"异动{_i(ea.get('shock_n'))}次" if _i(ea.get("shock_n")) else "")
            + (f" 严重异动{_i(ea.get('high_shock_n'))}次" if _i(ea.get("high_shock_n")) else "")
            + (f" 重点监控在榜({ea.get('alert_type') or ''})" if ea.get("on_alert") else "")
            + f"@{_mmdd(ea.get('last_date'))}(W3-2 advisory·只印)"
        )
    # W7(拍板 9 · DEC-248)· 技术因子截面分位一行(风险读数 · 只印 · 与红旗 advisory / 预裁追高读数同一把尺 · 不进排序 · DEC-289 P6)
    tf = ctx.get("tech")
    segment["tech"] = None
    if tf:
        _hits = tech_chase_hits(tf)
        segment["tech"] = {
            "as_of": _iso(tf.get("tech_date")),
            "rsi_24": _f(tf.get("rsi_24")),
            "mtm": _f(tf.get("mtm")),
            "brar_ar": _f(tf.get("brar_ar")),
            "rsi24_pr": _f(tf.get("rsi24_pr")),
            "mtm_pr": _f(tf.get("mtm_pr")),
            "brar_pr": _f(tf.get("brar_pr")),
            "chase_hits": _hits,
            "chase_flag": (_hits is not None and _hits >= TECH_CHASE_MIN_HITS),
            "caliber": "tushare stk_factor_pro 不复权 · 当日全市场截面分位 · 高 = 追高读数(IC 全负 · 不是入场信号 · DEC-289 P6 只印不排序)",
        }
        parts.append(
            f"技术因子:RSI24 {_num(segment['tech']['rsi_24'])}(截面{_pc100(segment['tech']['rsi24_pr'])})"
            f" MTM {_num(segment['tech']['mtm'], 2)}({_pc100(segment['tech']['mtm_pr'])})"
            f" AR {_num(segment['tech']['brar_ar'])}({_pc100(segment['tech']['brar_pr'])})"
            + (
                f" 追高读数{_hits}/3" + ("⚠advisory" if segment["tech"]["chase_flag"] else "")
                if _hits is not None
                else " 追高读数—"
            )
        )
    so = ctx.get("seasoned")
    segment["seasoned"] = None
    if so and _f(so.get("anchor_price")):
        _anchor = _f(so.get("anchor_price"))
        segment["seasoned"] = {
            "anchor_price": _anchor,
            "anchor_kind": so.get("anchor_kind"),
            "price_vs_anchor_pct": _ratio_pct(close, _anchor),
            "cur_stage": so.get("cur_stage"),
            "fo_type": so.get("fo_type"),
            "ann_date": _iso(so.get("ann_date")),
            "pricing_base_dt": _iso(so.get("pricing_base_dt")),
        }
        parts.append(
            f"定增锚{_num(_anchor, 2)}({'实际发行价' if so.get('anchor_kind') == 'act' else '预计下限'}·{so.get('cur_stage') or ''}"
            f"@{_mmdd(so.get('ann_date'))}) 现价/锚{_pct(segment['seasoned']['price_vs_anchor_pct'])}"
        )
    if close_q is None:
        # 不印这一句,上面那串「—」会被读成「这票没波动/没位置」,而真相是量尺没到位
        parts.append("⚠复权因子缺·跨日量未算")
    # DEC-177 日内节律:只在**样本够**时渲染一小段(配额 120 字,不能为它挤掉价格本身)
    rh = segment["intraday_rhythm"]
    if rh and not rh.get("insufficient"):
        lt = str(rh.get("low_time_median") or "")[:5]  # 'HH:MM'
        parts.append(f"日内低点中位{lt}")
    return {"segment": segment, "degraded": degraded, "lines": ["■价格 " + " · ".join(parts)]}


def build_seg_capital(ctx: dict[str, Any], gctx: dict[str, Any]) -> dict[str, Any]:
    """§1.2 资金五源段(~150 字 · 全带 60d 同源分位)· 资金流缺=null 降级 · LHB/大宗/两融零=结构性零"""
    flow = ctx.get("flow")
    margin = ctx.get("margin")
    block = ctx.get("block")
    lhb = ctx.get("lhb")
    lhb_seats: list[dict[str, Any]] = ctx.get("lhb_seats") or []
    concept = ctx.get("concept") or {}
    seat_tags: list[dict[str, Any]] = gctx.get("seat_tags") or []
    amount = _f((ctx.get("price") or {}).get("amount"))

    # 融资买入/成交额 %(单位真核均为元)
    # 🔴 2026-10-31 · 分母 = **融资同日**成交额(`margin_day_amount` = `margin_date` 那天的 `daily_quotes.amount`),不是数据日的:
    #    两融 T-1 披露,`rzmre` 是前一日的买入额;拿它 ÷ 今日成交额 = 分子分母错一天。融资日 = 数据日时两者本就相同(回退 `amount`);
    #    融资日 ≠ 数据日而同日成交额取不到 ⇒ 不算(宁缺勿错日 · 不用数据日成交额顶替)。
    buy_ratio = None
    if margin:
        rzmre = _f(margin.get("rzmre"))
        m_amount = _f(margin.get("margin_day_amount"))
        # 融资日未知(旧行 / 旧调用没带 `margin_date`)⇒ 按旧口径回退数据日成交额(生产 SQL 恒带 `margin_date`,走不到这一支)
        _md = margin.get("margin_date")
        if (
            m_amount is None
            and amount
            and (_md is None or _iso(_md) == _iso((ctx.get("price") or {}).get("quote_date")))
        ):
            m_amount = amount
        if rzmre is not None and m_amount:
            buy_ratio = rzmre / m_amount * 100.0

    block_mix = _seat_mix(list((block or {}).get("buyer_depts") or []), seat_tags)
    # 批3 B3-6:LHB 侧带上 net_buy —— 构成是事实,意图要方向(`lhb_inst.net_buy` 本就在表里)
    lhb_mix = _seat_mix(
        [r.get("exalter") for r in lhb_seats], seat_tags, [r.get("net_buy") for r in lhb_seats]
    )
    # 游资归属走 hot_money_detail(不靠营业部名字猜 · seat_tags 零条 hot_money pattern)
    hm_rows: list[dict[str, Any]] = ctx.get("hot_money") or []
    hm_exit_sellers: list[dict[str, Any]] = []
    if hm_rows:
        # 台账 #1250 第三轮:金额是龙虎榜明细算数行的(`_apply_faction_amounts`)· 一席都取不到 ⇒ None(不是 0)
        nets = [v for v in (_f(r.get("net_amount")) for r in hm_rows) if v is not None]
        hm_net = sum(nets) if nets else None
        lhb_mix["hot_money"] = {
            "n": len(hm_rows),
            "net": hm_net,
            "gap": sum(1 for r in hm_rows if r.get("amount_note") == HM_AMOUNT_GAP),
        }
        # G-2 出口确认(2026-08-21):带 trader_stats_weekly 画像的**净卖**游资
        # = 兑现证据候选(锁仓型高溢价好手在卖,比匿名席位卖更有信息)。
        # 样本门 matured_n≥10 免伪精度;🔴 画像禁反向读成入场跟随(已退役框架)。
        lhb_mix["hot_money"]["profiles"] = [
            {
                "hm_name": r.get("hm_name"),
                "net_amount": _f(r.get("net_amount")),
                "t3_premium": _f(r.get("t3_premium")),
                "one_day_ratio": _f(r.get("one_day_ratio")),
                "matured_n": _i(r.get("matured_n")),
            }
            for r in hm_rows
        ]
        hm_exit_sellers = sorted(
            (
                r
                for r in hm_rows
                if (_f(r.get("net_amount")) or 0) < 0 and _i(r.get("matured_n")) >= 10
            ),
            key=lambda r: _f(r.get("net_amount")) or 0,
        )[:2]

    segment: dict[str, Any] = {
        # PLAN 3.4 · 段数据日 = 资金行的 `flow_date`(段头条就是「主力1d」)。
        # 🔑 两融/大宗/龙虎榜各有各的日期,挂在各自子块上 —— 段级 `as_of` 只代表头条那个数,
        #    否则一个 as_of 要替四个不同新鲜度的数说话,那又是一个会骗人的单值。
        "as_of": _iso((flow or {}).get("flow_date")),
        # 🔴 本段两个指标各有自己的 as_of(资金流日 / 两融 T-1)⇒ **行级戳的归属不可读**
        #    (实测 283 字符一行、两个同款 @09-02 相距 274 字符)⇒ 本段自己贴,行级不再印。
        "as_of_inlined": True,
        "main_net_1d": _f((flow or {}).get("main_net_1d")),
        "main_net_5d": _f((flow or {}).get("main_net_5d")),
        "main_pctile_60": _f((flow or {}).get("main_pctile")),
        # DEC-254:当日行来源(`ifind` / `dc_fill` = iFinD 断供日东财补位行)+ 5d / 60d 窗里补位几天
        "row_vendor": (flow or {}).get("row_vendor"),
        "dc_fill_days_5d": _i((flow or {}).get("dc_days_5d")),
        "dc_fill_days_60d": _i((flow or {}).get("dc_days_60d")),
        "super_ratio": _f((flow or {}).get("super_ratio")),
        # 口径溯源两键 —— 主值走「超大+大」,同时留源值(**只作对账用,不当主力**)与缺档标记。
        # 🔴 键名 `main_missing` 而不是旧的 `main_src_fallback`:语义已变(「回落自源值」→
        #    「两档缺 ⇒ 主值为 NULL」),名字留着会让下游按旧语义读成「这个数是源值」。
        "main_net_1d_src": _f((flow or {}).get("main_net_1d_src")),
        "main_missing": bool((flow or {}).get("main_missing")),
        "margin": (
            {
                # 两融 T-1 披露(交易所次日出)⇒ 这里几乎恒 = data_date − 1 个交易日,
                # 是**正常时点**不是故障;印出来是为了别被当成今天的杠杆读数(L5 F-04)
                "as_of": _iso(margin.get("margin_date")),
                "bal": _f(margin.get("rzye")),
                "chg5_pct": _f(margin.get("chg5_pct")),
                "chg5_pctile_60": _f(margin.get("chg5_pctile")),
                "buy_ratio_pct": buy_ratio,
                "lev_chase_net_yuan": _f(margin.get("net_margin")),
                "lev_chase_pct_circ": _lev_pct_circ(margin),
                # 🔴 2026-08-18 全窗复验后订正(旧文本的 46.3%/38.8% 是 67 天坏 regime 窗读数,
                #    把效应放大 4-5 倍;LLM 照旧文本会高估这条证据的强度 · RESULT-2026-08-18 §4)
                "read_direction": (
                    "杠杆追涨(**非**资金流入)· 追涨盘 ρ(当日)=+0.20 / ρ(t5前瞻)≈0 ⇒ "
                    # rule:reading.base_rate_background_only(群体基率标背景 · DEC-316)
                    f"不可当看多信号;可用侧为 kill/风险侧,且是**弱证据**:{BASE_RATE_BACKGROUND_TAG}全窗 425 交易日复验 "
                    "P(t20超额<-10%) 净买 vs 净卖 Δ=**+1.66pp**(基率 16.3%)· "
                    "已排除 beta/市值/行业/波动率代理(分层后只掉 3% · 8/8 季度同向)· "
                    "但增量 R² 仅 0.1% ⇒ **只作辅助证据,不单独构成 kill 理由**"
                ),
            }
            if margin
            else None  # 非两融标的 = 结构性零(标「非标的」· 不降级)
        ),
        # ⭐ 阶段4 事实层 · 派发侧另两个信号(链A 此前只接了融资 + 大宗两个)
        # 🔴 **只报事实与覆盖,不产合成分** —— 把这两个当 0 参与跨票加总会让「已异动票」
        #    系统性得分更高,与北极星「早期埋伏」方向相反(风险台第 1 条)。
        "disposal_90d": _disposal_block(ctx.get("disposal")),
        # ⭐ H-1 承接侧对称(2026-08-21):增持/回购上桌 = 事实层完整,**不是机会加分**
        #   (增持已验证只降尾部风险不抬均值 · read_direction 里有全文)
        "accumulation_90d": _accumulation_block(ctx.get("accumulation")),
        "block_30d": {
            "cnt": _i((block or {}).get("cnt")),
            "amt": _f((block or {}).get("amt")),
            "wavg_premium_pct": (
                (_f((block or {}).get("wavg_premium")) or 0.0) * 100.0 if block else None
            ),
            "buyer_mix": block_mix if block else None,
            "inst_inst_cnt": _i((block or {}).get("inst_inst_cnt")) if block else None,
            "inst_inst_amt": _f((block or {}).get("inst_inst_amt")) if block else None,
        },
        "lhb_30d": {
            "cnt": _i((lhb or {}).get("cnt")),
            "last_date": _iso((lhb or {}).get("last_date")),
            "last_net": _f((lhb or {}).get("last_net")),
            # 台账 #1250 ①:最近上榜日算数的是三日累计榜 / 三日榜已由单日榜算过 ⇒ 一句说明(单日榜 = None)
            "last_net_note": (lhb or {}).get("last_net_note"),
            "seat_mix": lhb_mix if lhb_seats else None,
        },
        "concept_flow_top": (
            {
                "name": concept.get("flow_concept"),
                "latest_yi": _f(concept.get("flow_latest_yi")),
                "yi_5ago": _f(concept.get("flow_yi_5ago")),
            }
            if concept.get("flow_concept")
            else None
        ),
        "missing_semantics": {
            "main_net_1d": "null",
            "margin": "zero",
            "block_30d": "zero",
            "lhb_30d": "zero",
        },
    }
    # 🔴 DEC-239 G8(2026-09-25 · `pending_work #759`):覆盖标签三态 present / stale / missing。
    #    原判据 `degraded = flow is None` 只认「没有行」;资金流行在但停在基础池烧穿日(09-22)时照标 present,
    #    与卡文本「当日未出 · 最新 09-22」不同口径(09-23 实测 439 present / 18 degraded)。
    #    stale = 行在 ∧ `flow_date` < 包数据日 ⇒ 计入 degraded_n(它就是降级:读的是旧数);标签让庭一眼分清「缺」与「旧」。
    _flow_date = _iso((flow or {}).get("flow_date"))
    _data_date = _iso(gctx.get("data_date"))
    _stale = (
        bool(flow) and bool(_flow_date) and bool(_data_date) and str(_flow_date) < str(_data_date)
    )
    degraded = flow is None or _stale
    coverage_state = "missing" if flow is None else ("stale" if _stale else "present")
    # 🔴 W2(2026-09-25 · 数据层拍板 2):东财口径**独立量**当日行 —— iFinD 当日缺 / 旧时资金段仍有一条当日读数并标口径。
    #    只在 = 包数据日 时算数;不算分位、不进阈值(那是 iFinD 序列的尺子);iFinD 当日在时**不印**(两口径并排只会让人比错)。
    flow_dc = ctx.get("flow_dc")
    _dc_same_day = bool(flow_dc) and _iso((flow_dc or {}).get("flow_date")) == _data_date
    segment["dc"] = (
        {
            "as_of": _iso(flow_dc.get("flow_date")),
            "main_net_1d": _f(flow_dc.get("main_net_inflow")),
            "main_pct": _f(flow_dc.get("main_net_inflow_pct")),
            "super_large": _f(flow_dc.get("super_large_net_inflow")),
            "large": _f(flow_dc.get("large_net_inflow")),
            "caliber": "东财 moneyflow_dc · 独立量 · 阈值不可互换(09-24 对账:与 iFinD 主力相关 0.973 · 符号一致 91% · 量级差约 9%)",
        }
        if flow_dc
        else None
    )
    if _dc_same_day and coverage_state != "present":
        coverage_state = (
            "dc_only"  # iFinD 缺 / 旧而东财当日行在 ⇒ 资金段有当日读数(标口径),不算降级
        )
        degraded = False
    # DEC-254:当日行就是 iFinD 断供日的东财补位行(同一批票 · 已进序列)⇒ 标 `dc_fill`,不算降级;
    #    W2 那条「东财独立量当日行」此时不再单印(`dc_only` 才印)—— 同一个数不在一段里出现两遍
    if coverage_state == "present" and segment.get("row_vendor") in DC_READ_VENDORS:
        coverage_state = "dc_fill"

    if flow:
        # 🔴 DEC-218 D10:`as_of` **每行必印**(不只在滞后时)—— 「资金列每行带 as_of」是首夜判据 N4;
        #    数字后面紧跟它自己的日期,不贴行尾(见下方 0903E 注)。
        _asof_tag = f"@{_mmdd(_iso(segment.get('as_of')))}" if segment.get("as_of") else ""
        p1 = (
            f"主力1d{_yi(segment['main_net_1d'])}{_asof_tag}"
            f"(60d分位{_pc100(segment['main_pctile_60'])})"
            f" 5d{_yi(segment['main_net_5d'])}"
        )
        # 🔴 **2026-09-03 深夜:戳贴到「它描述的那个数」后面,不贴行尾**
        #    (研判场首夜实测报出 `ISSUE-0903E` · 逐层核实后确认它报得对)
        #
        # 机制本身没坏 —— `_stamp_as_of` 会在**整行末尾**印 `@MM-DD`,而资金段那一行
        # 实测 **283 字符**:`主力1d` 在第 7 位、它的戳在第 281 位,
        # 中间还有一个**长得一模一样**的 `@09-02` 属于两融(`p3` 自带),
        # 而**两融本来就是 T-1** ⇒ 行尾那个戳被读成「融资那半的日期」,
        # 主力1d 于是被当成今天的值。
        # 🔑 一行里若各指标 as_of 不同,**行级戳的归属是不可读的** ——
        #    实测代价:`600183` 印 +3.96 亿(09-02)而当日真值 −1.86 亿,**符号翻转**;
        #    `300308` 印 +15.0 亿(09-01)而当日 −14.1 亿 —— 没有当日行的票,`rn=1` 会静默交出上一日/上两日。
        # 🔴 **滞后就不出 1d 的数**(2026-09-03 深夜 ·用户当场点破)
        #
        # 首版我只想「把滞后标出来」——用户一句反问推翻了它:
        # 「不同口径拿到一起做对比会不会引起结论错误」。**标出来只让它可见,没消除它。**
        # 🔑 真问题是**横截面**:同一列里 195 只是今天、59 只是昨天/前天(今晚 F0 实测),
        #    庭比「谁主力流入最多」就是在**比不同天**。而 1d 是「当日」语义,滞后就是错的。
        #
        # ⇒ 与本函数上面那条裁定同源:「两档任一缺 ⇒ 主力值不出,**不回落源值**」——
        #   宁可不出数,也不拿**另一个口径**的数顶替;同理,也不拿**另一天**的数顶替。
        #
        # ⚠️ **5d 与 60d 分位照旧出** —— 它们本来就是**窗口**语义(最近 5 / 60 个可得日),
        #    滞后一天不改变它们回答的问题;只有 1d 不行。
        # ⇒ **同口径同日才出数,否则诚实缺位**(DEC-230 D2 起序列只有 iFinD 一家;DEC-254 起 iFinD 断供日由东财补位行
        #    顶上 —— 那是**同一天**、同一批票、口径印在脸上,不是这里禁止的「拿另一天的数顶替」)。
        # ⚠️ 代价可承受:主力资金自 DEC-212 §1.3 / E-3 起**只否决不确认**,
        #    且 EOD 主力净流入与**次日**涨跌 ρ=**0.009**(几乎无预测力)⇒
        #    对少数票少一个弱信号,远好过给它们一个**符号可能翻转**的数
        #    (实测 600183 印 +3.96 亿而当日真值 −1.86 亿)。
        _as_of, _dd = _iso(segment.get("as_of")), _iso(gctx.get("data_date"))
        if _as_of and _dd and _as_of != _dd:
            segment["main_net_1d"] = None  # JSON 与卡面必须一致(镜像对)
            p1 = (
                f"主力1d—(当日未出 · 该源最新@{_mmdd(_as_of)})"
                f" 5d{_yi(segment['main_net_5d'])}(窗口口径 · 含该滞后日)"
            )
        # 口径 = 超大+大(DEC-173)· 与源值异号时当场标出(异号比例见 `src.core.capital_flow`),
        # 不标 = 读者拿它跟深页对不上时不知道该信哪个
        _src = segment.get("main_net_1d_src")
        _uni = segment.get("main_net_1d")
        if segment.get("main_missing"):
            p1 += " ⚠️两档缺 · 主力值不出(**不回落源值**:源值与两档符号相反 25.5%)"
        elif _src is not None and _uni is not None and _src * _uni < 0:
            p1 += f" ⚠️与源值异号(源{_yi(_src)}·口径=超大+大)"
        # DEC-254:窗里有 iFinD 断供日的东财补位行 ⇒ 口径写在脸上(1d / 5d / 60d 分位各报各的)
        _dc_parts = []
        if segment.get("row_vendor") in DC_READ_VENDORS:
            _dc_parts.append("1d=东财替代")
        if dc_fill_note(segment.get("dc_fill_days_5d")):
            _dc_parts.append("5d" + dc_fill_note(segment.get("dc_fill_days_5d")))
        if dc_fill_note(segment.get("dc_fill_days_60d")):
            _dc_parts.append("60d分位" + dc_fill_note(segment.get("dc_fill_days_60d")))
        if _dc_parts:
            p1 += f"【{' · '.join(_dc_parts)} · iFinD 断供日东财口径 · DEC-254】"
        p2 = f"超大占比{_pct(segment['super_ratio'])}"
    else:
        p1 = f"主力1d{MISSING_MARK}"
        p2 = f"超大占比{MISSING_MARK}"
    if coverage_state == "dc_only":
        _dc = segment["dc"] or {}
        p1 += (
            f" · 东财口径@{_mmdd(_dc.get('as_of'))} 主力1d{_yi(_dc.get('main_net_1d'))}"
            f"(占比{_pct(_dc.get('main_pct'))})【独立量 · 阈值不可互换 · W2】"
        )
    if margin:
        m = segment["margin"]
        p3 = (
            f"融资5d{_pct(m['chg5_pct'])}(变动60d分位{_pc100(m['chg5_pctile_60'])})"
            f" 融买占比{_num(m['buy_ratio_pct'])}%"
        )
        # PLAN 3.4:两融 T-1 披露 ⇒ 段级 `as_of`(资金流日)替它说话会说错。
        # 09-01 实测 169/200 是 T-1 而卡面一个日期都没有 ⇒ 杠杆读数被当成今天的。
        if m["as_of"] and _iso(gctx.get("data_date")) != m["as_of"]:
            p3 += f"(融资两项@{_mmdd(m['as_of'])})"
    else:
        p3 = "融资:非标的"
    if block:
        b = segment["block_30d"]
        p4 = (
            f"大宗30d{b['cnt']}笔/{_yi(b['amt'])} 溢价{_pct(b['wavg_premium_pct'])}"
            f" 接盘:机{block_mix['institution']['n']}量{block_mix['quant']['n']}"
            f"游{block_mix['hot_money']['n']}"
        )
        if b.get("inst_inst_cnt"):
            p4 += f"(其中机↔机 {b['inst_inst_cnt']}笔/{_yi(b.get('inst_inst_amt'))})"
    else:
        p4 = "大宗30d无"
    if lhb:
        lh = segment["lhb_30d"]
        p5 = f"榜30d{lh['cnt']}次 最近{_yi(lh['last_net'])}" + (
            f"({lh['last_net_note']})" if lh.get("last_net_note") else ""
        )
        if lhb_seats:
            p5 += (
                f" 席位:游{_seat_cell(lhb_mix['hot_money'])}机{_seat_cell(lhb_mix['institution'])}"
                f"量{_seat_cell(lhb_mix['quant'])}通{lhb_mix['northbound']['n']}"
                f"其{lhb_mix['other']['n']} 意图:{seat_intent(lhb_mix)}"
            )
        # G-2 出口确认行:高成色游资(matured_n≥10)净卖点名 —— 兑现证据,禁读成跟随信号
        if hm_exit_sellers:
            cells = []
            for r in hm_exit_sellers:
                keep = _f(r.get("one_day_ratio"))
                keep_txt = f"留仓{round((1 - keep) * 100)}%" if keep is not None else ""
                cells.append(
                    f"{_cut(str(r.get('hm_name')), 6)}(t3{_signed(r.get('t3_premium'))}%{keep_txt})"
                )
            p5 += f" ⚠游资出口:{'/'.join(cells)}在卖"
        if hm_rows:
            fac = []
            for r in sorted(hm_rows, key=lambda x: -abs(_f(x.get("net_amount")) or 0.0))[:3]:
                n_m = _i(r.get("matured_n"))
                odr = _f(r.get("one_day_ratio"))
                prof = (
                    f"一日游{round(odr * 100)}%·t3{_signed(r.get('t3_premium'))}%·n{n_m}"
                    if n_m >= 10 and odr is not None
                    else f"样本{n_m}<10"
                )
                fac.append(
                    f"{_cut(str(r.get('hm_name')), 6)}{_yi(_f(r.get('net_amount')))}({prof})"
                )
            p5 += f" 派系:{'/'.join(fac)}"
            n_gap = sum(1 for r in hm_rows if r.get("amount_note") == HM_AMOUNT_GAP)
            if n_gap:
                p5 += f"(派系表有、龙虎榜明细无 {n_gap} 席 · 不拿派系表金额兜底 · 那几席金额印 —)"
        # DEC-273 L2 · 游资双向排雷读数(同一游资营业部当日又大买又大卖 · 只印不减仓不定段 · 必带榜别)
        rt = hm_round_trip(ctx.get("hm_round_trip") or [])
        segment["lhb_30d"]["round_trip"] = rt or None
        if rt:
            seen_rt: set[str] = set()
            cells_rt: list[str] = []
            for x in rt:  # 同派系多席位只印最大的一席
                if x["hm_name"] in seen_rt or len(cells_rt) >= 2:
                    continue
                seen_rt.add(x["hm_name"])
                cells_rt.append(
                    f"{_cut(x['hm_name'], 6)}买{x['buy'] / 1e8:.2f}亿/卖{x['sell'] / 1e8:.2f}亿"
                    f"〔{'三日累计榜' if x['three_day'] else '单日榜'}〕"
                )
            p5 += f" ⚠游资双向:{'/'.join(cells_rt)}(排雷读数 · 命中 5 日超额平均多亏 1.7pt · 三日累计榜更强)"
    else:
        p5 = "榜30d无"
    cf = segment["concept_flow_top"]
    if cf:
        trend = None
        if cf["latest_yi"] is not None and cf["yi_5ago"] is not None:
            trend = cf["latest_yi"] - cf["yi_5ago"]
        p6 = f"概念:{_cut(cf['name'], 8)}{_signed(cf['latest_yi'])}亿" + (
            f"(5d{_signed(trend)})" if trend is not None else ""
        )
    else:
        p6 = "概念:—"
    p7 = _consensus_fragment(ctx, segment)
    p8 = _holder_flow_fragment(segment)
    # ── W3-1(DEC-246 · 2026-09-26)· 沪深 L2 四档毛额:买卖分开 ⇒ 对倒比 / 特大单派发连续日(本票自身序列 · 只印不闸)
    #    卡面配额(seg2 150 × 1.5)紧 ⇒ 只在有行时追加一个短片段;缺行不印(`segment.l2 = None` 落库 · 日报段另有全市场计数)
    l2 = l2_reading(list(ctx.get("flow_l2") or []))
    segment["l2"] = l2
    parts_cap = [p1, p2, p3, p4, p5, p6, p7, p8]
    if l2:
        _l2_stamp = (
            ""
            if _iso(l2.get("as_of")) == _iso(gctx.get("data_date"))
            else f"@{_mmdd(l2.get('as_of'))}"
        )
        parts_cap.append(
            f"L2特大{_l2_stamp} 买{_yi(l2['elg_buy'])}/卖{_yi(l2['elg_sell'])}"
            f" 对倒{_num(l2['wash_ratio'], 2)} 卖>买连{l2['distribute_streak']}日"
            + ("【派发读数·advisory】" if l2["distribute_hit"] else "")
            + ("【对倒读数】" if l2["wash_hit"] else "")
        )
    line = "■资金 " + " · ".join(parts_cap)
    return {
        "segment": segment,
        "degraded": degraded,
        "coverage_state": coverage_state,  # DEC-239 G8 · present / stale / missing(build_pack 写进 coverage)
        "lines": [line],
    }


def _holder_flow_fragment(segment: dict[str, Any]) -> str:
    """增减持/回购 90d 卡面行(H-1 · 2026-08-21)· 双侧同行才做得出「谁在卖 vs 谁在接」.

    阶段4 只把 disposal_90d 落进 segment JSON,而 LLM 读的是渲染行(lines)——
    JSON 有、卡面无 = 没上桌(铁律 36.2 的这一层此前漏了)。本行两侧对称补齐。
    措辞纪律:减持标 ⚠(已验证踩雷率 +7.0pp · 辅助证据非 kill 理由);
    增持/回购**不标正向符号**(已验证只降尾部风险不抬均值 · 禁当买入加分)。
    """
    dis = segment.get("disposal_90d") or {}
    acc = segment.get("accumulation_90d") or {}
    ins_s, hld_s = dis.get("insider_sell") or {}, dis.get("holder_sell") or {}
    ins_b, hld_b = acc.get("insider_buy") or {}, acc.get("holder_buy") or {}
    rep = acc.get("repurchase") or {}
    sell_n = _i(ins_s.get("cnt")) + _i(hld_s.get("cnt"))
    buy_n = _i(ins_b.get("cnt")) + _i(hld_b.get("cnt"))
    rep_n = _i(rep.get("cnt"))
    if not (sell_n or buy_n or rep_n):
        return "增减持90d:双侧无"
    parts: list[str] = []
    if sell_n:
        pcts = [p for p in (_f(ins_s.get("pct_circ")), _f(hld_s.get("pct_circ"))) if p is not None]
        pct_s = f"{round(sum(pcts), 2)}%流通" if pcts else ""
        parts.append(f"⚠减持{sell_n}笔{pct_s}")
    if buy_n:
        pcts = [p for p in (_f(ins_b.get("pct_circ")), _f(hld_b.get("pct_circ"))) if p is not None]
        pct_b = f"{round(sum(pcts), 2)}%流通" if pcts else ""
        parts.append(f"增持{buy_n}笔{pct_b}")
    if rep_n:
        rp = _f(rep.get("pct_circ"))
        parts.append(f"回购{rep_n}笔" + (f"{round(rp, 2)}%流通" if rp is not None else ""))
    return "增减持90d:" + "/".join(parts)


#: 上修事件只看最近这么多天(与 seg2「近期资金」同尺度 · 更久的属研究面不属当日判别)
CONSENSUS_EVENT_WINDOW_D = 90


def _consensus_fragment(ctx: dict[str, Any], segment: dict[str, Any]) -> str:
    """一致预期上修 / 深下修 —— **叙事温度计**(DEC-178 接线 · 2026-10-03 按 DEC-263 E2 改读法)。

    读法(写在这里是因为卡面只有一行):上修 = 卖方在追认已发生的价格,**不是早期信号、不当 T≤10 反证**
    (DEC-263 E2 本库检验:首家 EPS 上修 >2% 后 t20 中位 −1.27% vs 基准 −0.53% · n=1,367);吸筹 / 派发的分辨看博弈表建仓 / 派发签名,不看预期上修(原「资金流入 ∧ 上修 = 吸筹坐实」
    双集合假说 R-3 当时就 INCONCLUSIVE,E2 再证伪了它的前提)。深下修(≤−10%)仍是 kill 对照材料(R-2)。

    🔴 只进信息面与 LLM 判断输入,**不进任何机械闸**。
    """
    from src.db.consensus_revision import compute_revisions, normalize_org_name

    rows: list[dict[str, Any]] = ctx.get("consensus_rc") or []
    if not rows:
        # 空 ≠ 故障:该票近 180 天无券商预测行,或回补 drip 尚未走到(表自 0 行起 drip)
        segment["consensus_rev"] = None
        return "预期:—"

    events = compute_revisions(rows)
    cutoff = max(r["report_date"] for r in rows)
    recent = [
        e
        for e in events
        if (cutoff - date_type.fromisoformat(e["report_date"])).days <= CONSENSUS_EVENT_WINDOW_D
    ]
    ups = [e for e in recent if e["direction"] == "up"]
    downs = [e for e in recent if e["direction"] == "down"]
    # 阶段1项3:`flat` = 纯送转摊薄残差(|变化|<0.5%)· 单列出来,否则 up+down ≠ 事件数会让人以为丢了行
    flats = [e for e in recent if e["direction"] == "flat"]
    first_up = min(ups, key=lambda e: e["report_date"]) if ups else None
    deep_downs = [e for e in downs if abs(e.get("change_pct") or 0) >= 10.0]
    # worst 展示仍取 chg 最小(正基数票的最深下修;负基数「亏损扩大 +N%」数字上卡会误读,
    # 它计入 deep_down_n 与 down_warn 但不当 worst 明细展示)
    worst_down = min(downs, key=lambda e: e.get("change_pct") or 0) if downs else None
    down_warn = bool(deep_downs)
    segment["consensus_rev"] = {
        "window_d": CONSENSUS_EVENT_WINDOW_D,
        "up_n": len(ups),
        "down_n": len(downs),
        "flat_n": len(flats),
        "basis": "np",  # 股本中性 · 送转不再被读成下修(ISSUE-0815A)
        "orgs_n": len({normalize_org_name(r["org_name"]) for r in rows}),  # ISSUE-0904C 归一计数
        "first_up": (
            {
                "date": first_up["report_date"],
                "org": first_up["org_name"],
                "change_pct": first_up["change_pct"],
            }
            if first_up
            else None
        ),
        "down_warn": down_warn,
        "deep_down_n": len(deep_downs),
        "worst_down": (
            {
                "date": worst_down["report_date"],
                "org": worst_down["org_name"],
                "change_pct": worst_down["change_pct"],
            }
            if worst_down
            else None
        ),
        "note": (
            "叙事温度计:上修 = 卖方追认已发生的价格,不当早期信号 / 不当 T≤10 反证"
            "(DEC-263 E2 本库检验:首家 EPS 上修 >2% 后 t20 中位 −1.27% vs 基准 −0.53% · n=1,367);吸筹 / 派发看博弈行建仓 / 派发签名 · 不进闸;"
            "深下修(≤−10%)= kill 对照材料(R-2 实测:该档踩雷率 48.9% vs 对照 34.7% · "
            "−5~−10% 档反而更安全 23.5% · 单 regime 探索档 · G-3)"
        ),
    }
    if not recent:
        return f"预期:{len(rows)}行/{segment['consensus_rev']['orgs_n']}家 无修正"
    warn_prefix = "⚠️共识下修 " if down_warn else ""
    frag = f"{warn_prefix}预期:上修{len(ups)}/下修{len(downs)}"
    if flats:
        frag += f"/摊薄{len(flats)}"  # 送转残差,不是修正 —— 不显会让读者以为事件数对不上
    if down_warn and worst_down:
        frag += f" 最深{_cut(str(worst_down['org_name']), 6)}{_signed(worst_down['change_pct'])}%"
    elif first_up:
        frag += f" 首家{_cut(str(first_up['org_name']), 6)}{_signed(first_up['change_pct'])}%"
    return frag


#: 宽基 ETF 份额差取哪几只(50/300/500/1000 旗舰)· **单一真相在 `etf_quote_fetch`**
#: 🔴 **2026-08-30 改引用式**:此前这里、`t_plan_job._nt_context` 的内联 SQL、
#:   `etf_quote_fetch.ETF_TS_CODES` **各写一份且互相不一致** —— 本处与 t_plan 都要 512100,
#:   而抓取端那份没有它 ⇒ **中证1000 那一档从上线起就是空的**,两处长期返「无数据」。
#:   能引用就不要复制(铁律 40.3 #1)。
_NT_ETF_CODES = _NT_FLAGSHIP_CODES

_SQL_NT_FD_SHARE = """
SELECT trade_date, code, fd_share FROM etf_quote_daily
WHERE fd_share IS NOT NULL AND code = ANY(%(nt_codes)s)
ORDER BY trade_date DESC, code LIMIT 8
"""


def _nt_share_delta(conn: Any) -> dict[str, Any] | None:
    """宽基 ETF 份额日间差 → {date, total_delta} · 拿不到返 None(不编)."""
    rows = [dict(r) for r in conn.execute(_SQL_NT_FD_SHARE, {"nt_codes": list(_NT_ETF_CODES)})]
    if not rows:
        return None
    latest = rows[0]["trade_date"]
    prev = next((r["trade_date"] for r in rows if r["trade_date"] != latest), None)
    if prev is None:
        return None
    cur_m = {r["code"]: float(r["fd_share"]) for r in rows if r["trade_date"] == latest}
    prev_m = {r["code"]: float(r["fd_share"]) for r in rows if r["trade_date"] == prev}
    common = [c for c in cur_m if c in prev_m]
    if not common:
        return None
    return {"date": latest, "total_delta": sum(cur_m[c] - prev_m[c] for c in common)}


def _nt_share_mark(gctx: dict[str, Any]) -> str:
    """`pending_work#274` · 给方向盲的 `宽`(ETF 活跃度分位)钉上方向.

    ## 为什么必须有它

    退役 spec(`_retired/intraday_t_plan-spec/SKILL.md:82-88`)写得很清楚:
    **活跃度分位必须配份额差才能下「在买/在卖」结论,单看分位不预设方向**。
    机械侧(`t_plan_job`)已承接了 `fd_share`,但**方法论那半句在 live spec 层零命中**
    ⇒ 卡面上留下一个孤零零的 `宽82`,而它同样可能是在**赎回**。

    🔴 背景实证(反直觉 · 铁律 N 禁删清单第 2+4 类,不许当过期文本删掉):
    ETF 总规模 2025 年末 **6.02 万亿** → 2026-02-25 **5.43 万亿(−6000 亿)= 净减持年**
    ⇒ 在这样的年份里,**高活跃度更可能是在卖**。

    ## 为什么落在卡面而不是写进 spec

    「spec 要求 LLM 另调一次」这条路已经失败过(退役时它就是这么写的,然后随宿主消失)。
    机械后置 = 读的人不可能看不到,也不需要谁记得(铁律 43.2:换载体,不加纪律)。
    份额 tushare **T+1 发布** ⇒ 带日期;取不到印 `Δ?` 而**不留空** ——
    留空会被读成「没有方向问题」。
    """
    d = gctx.get("nt_share_delta")
    if not d:
        return "Δ?"
    return f"Δ{d['total_delta']:+.0f}万份@{str(d['date'])[5:]}"


def build_seg_chip(ctx: dict[str, Any], gctx: dict[str, Any]) -> dict[str, Any]:
    """§1.3 筹码性格段(~130 字)· persona/chip 缺 = null 降级 · persona 退 T-1 标 stale"""
    persona = ctx.get("persona")
    chip = ctx.get("chip")
    holders = ctx.get("holders")
    close = _f((ctx.get("price") or {}).get("close"))
    data_date = gctx.get("data_date")

    cost_vs_price = _ratio_pct(close, (chip or {}).get("weight_avg"))
    ht = holders_trend(holders) if holders else {}
    holders_chg = ht.get("chg_pct")
    persona_stale = bool(
        persona and data_date and persona.get("trade_date") and persona["trade_date"] != data_date
    )
    segment: dict[str, Any] = {
        "persona_scores": (
            {
                k: _i(persona.get(k)) if persona.get(k) is not None else None
                for k in ("retail", "hotmoney", "inst", "quant", "nt")
            }
            if persona
            else None
        ),
        "persona_label": (persona or {}).get("label"),
        "persona_coverage_n": _i((persona or {}).get("coverage_n")) if persona else None,
        "persona_stale": persona_stale,
        "persona_date": _iso((persona or {}).get("trade_date")),
        "winner_rate": _f((chip or {}).get("winner_rate")),
        "cost_vs_price": cost_vs_price,
        "chip_width": _f((chip or {}).get("width")),
        "chip_width_pctile_250": _f((chip or {}).get("width_pctile")),
        "holder_trend_pct": holders_chg,
        "holder_snapshot": _iso(ht.get("cur_date")),
        "holder_base_snapshot": _iso(ht.get("base_date")),
        "holder_span_days": ht.get("span_days"),
        # PLAN 3.4 · 段数据日 = 筹码行的 `chip_date`(09-01 实测 200 只里 1 只 lag 7 天,
        # 而 persona 侧早有 `(stale)` 旗、筹码侧一直没有 ⇒ 同一段两半新鲜度不对等)
        "as_of": _iso((chip or {}).get("chip_date")),
        "missing_semantics": {"persona_scores": "null", "winner_rate": "null"},
    }
    degraded = persona is None or chip is None

    if persona:
        s = segment["persona_scores"]
        from src.fetch.chip_persona import LABEL_MAX_CHARS as _PERSONA_LABEL_MAX

        label = str(persona.get("label") or "无主导")
        p1 = (
            # ⚠️ 2026-08-09:标签加了「在场/方向」两层 · 宽度上限走 chip_persona 的常量
            # (硬写数字 = 语法与显示各自演进 · 上一版硬写 10 正好把方向切掉)
            f"标签:{_cut(label, _PERSONA_LABEL_MAX)}"
            + ("(stale)" if persona_stale else "")
            + f"[散{s['retail'] if s['retail'] is not None else '—'}"
            + f" 游{s['hotmoney'] if s['hotmoney'] is not None else '—'}"
            + f" 机{s['inst'] if s['inst'] is not None else '—'}"
            + f" 量{s['quant'] if s['quant'] is not None else '—'}"
            + f" 宽基{s['nt'] if s['nt'] is not None else '—'}{_nt_share_mark(gctx)}]"
            + f"(覆盖{segment['persona_coverage_n']})"
        )
    else:
        p1 = "标签未算(chip_persona 缺)"
    if chip:
        p2 = (
            f"获利盘{_num(segment['winner_rate'])}% 价vs成本{_pct(cost_vs_price)}"
            # 印百分数:F0 / D0 / 点火榜都印「宽38%」,这里印「宽0.38」读起来像另一个量(A4)
            f" 宽{_pc100(segment['chip_width'])}{'%' if segment['chip_width'] is not None else ''}"
            f"(250d分位{_pc100(segment['chip_width_pctile_250'])})"
        )
    else:
        p2 = f"获利盘{MISSING_MARK}"
    p3 = (
        format_holders_trend(
            holders_chg, ht.get("base_date"), ht.get("cur_date"), ht.get("span_days")
        )
        or f"户数{MISSING_MARK}"
    )
    p4 = _holder_persona_fragment(ctx, segment)
    lines_chip = ["■筹码 " + " · ".join([p1, p2, p3, p4])]
    # ── W5(拍板 7 · DEC-247)· 筹码分位价位另起一句(兑现腿参考锚 · 只印)
    # 🔴 2026-11-06 筹码换源后与上句是**同一套** tushare 筹码 ⇒ 本句只印分位价位与现价 / 95 分位,
    #    不再重复获利盘 / 宽(原「tushare 模型 vs iFinD 获利盘」两句各印一个获利盘,同票可差十个百分点而都叫获利盘)
    cts = ctx.get("chip_ts")
    segment["chip_ts"] = None
    if cts and _f(cts.get("cost_50pct")):
        segment["chip_ts"] = {
            "as_of": _iso(cts.get("chip_ts_date")),
            "cost_5pct": _f(cts.get("cost_5pct")),
            "cost_50pct": _f(cts.get("cost_50pct")),
            "cost_95pct": _f(cts.get("cost_95pct")),
            "price_vs_95_pct": _ratio_pct(close, _f(cts.get("cost_95pct"))),
            "caliber": "tushare cyq_perf 分位成本 · 与上句同一套筹码(2026-11-06 换源后只此一套)",
        }
        _c = segment["chip_ts"]
        _stamp = "" if _c["as_of"] == _iso(data_date) else f"@{_mmdd(_c['as_of'])}"
        lines_chip.append(
            f"■筹码分位{_stamp} 5/50/95 {_num(_c['cost_5pct'], 2)}/{_num(_c['cost_50pct'], 2)}/{_num(_c['cost_95pct'], 2)}"
            f" · 现价/95分位{_pct(_c['price_vs_95_pct'])}(兑现腿参考锚)"
        )
    return {
        "segment": segment,
        "degraded": degraded,
        "lines": lines_chip,
    }


#: 私募产品名形态 —— `holder_type` 里**没有**「私募」这个类别(真核 23 种取值全无),
#: 只能靠名字认。形如「XX私募基金管理-XX N号私募证券投资基金」/「XX投资管理-XX基金」。
_PRIVATE_FUND_RE = re.compile(r"(私募|投资管理|资产管理|资本管理).*?([0-9]+号|基金|集合|计划)")

#: 机构主体的 holder_type · 真核取值表见 _SQL_TOP10_FLOAT 注释
#
#: 🔴 **2026-08-12 扩表(用户拍板)**:原表漏了三类**性质明确的金融机构主体**,
#:    最新一期真核 **32 行 / 涉及 84 票中的一部分**被整体丢弃 ⇒ 机构家数系统性偏低,
#:    而卡面 caveat 只说了「仅前十大可见」,读者会把「机构 0 家」当成「没有机构」。
#:    补入:`金融机构—证券公司`(券商自营 20 行)/ `金融机构—保险公司`(4 行)/
#:    `资产管理公司`(8 行)。
#:
#: ⚠️ **`其他金融产品`(56 行)刻意不纳入**:它是**混合类** —— 里面既有银行理财/信托,
#:    也有私募产品(那部分已被 `_PRIVATE_FUND_RE` 按名字捞进私募桶),
#:    整类算作机构会把私募重复计一遍并混入性质不明的主体。
#: ⚠️ **`金融机构—银行`(29 行)刻意不纳入**:银行进前十大流通股东多为**债转股 / 战投 / 托管**,
#:    不是主动持仓,算进「机构在加仓」会误导。
#:    两类的取舍写在这里,是因为**别处没有权威源**(铁律 36.1 第 3 类:唯一口径不许删)。
_INST_HOLDER_TYPES = frozenset(
    {
        "开放式投资基金",
        "社保基金、社保机构",
        "保险投资组合",
        "保险资管产品",
        "基本养老保险基金",
        "企业年金",
        "基金专户理财",
        "券商集合资产管理计划",
        "基金管理公司",
        "信托公司集合信托计划",
        "信托公司单一证券信托",
        # ↓ 2026-08-12 补入(用户拍板)
        "金融机构—证券公司",
        "金融机构—保险公司",
        "资产管理公司",
    }
)

#: 陆股通通道,不是机构主体 —— 混进来会把北向算成机构增减持
_CHANNEL_HOLDERS = ("香港中央结算",)


def _holder_persona_fragment(ctx: dict[str, Any], segment: dict[str, Any]) -> str:
    """私募 / 机构的**季度真持仓与环比变动**(DEC-178 ·用户拍板)。

    与同段五主体打分的关系:打分回答「今天谁在场」,这里回答「上季度谁真加了多少」——
    **打分是日频代理,这里是季频真值**,两者并列才知道代理准不准。

    🔴 口径是**下界不是全貌**:只看得到进前十大流通股东的部分,私募整体仓位看不到。
    """
    rows: list[dict[str, Any]] = ctx.get("top10_float") or []
    if not rows:
        segment["holder_persona"] = None
        return "季报:—"

    def _agg(sel: list[dict[str, Any]]) -> dict[str, Any]:
        ratio = sum(v for v in (_f(r.get("hold_float_ratio")) for r in sel) if v is not None)
        chg = sum(v for v in (_f(r.get("hold_change")) for r in sel) if v is not None)
        return {"n": len(sel), "float_ratio_pct": round(ratio, 2), "shares_change": chg}

    usable = [
        r for r in rows if not any(ch in str(r.get("holder_name") or "") for ch in _CHANNEL_HOLDERS)
    ]
    pf = [r for r in usable if _PRIVATE_FUND_RE.search(str(r.get("holder_name") or ""))]
    inst = [
        r for r in usable if str(r.get("holder_type") or "") in _INST_HOLDER_TYPES and r not in pf
    ]
    end_date = str(rows[0].get("end_date") or "")
    segment["holder_persona"] = {
        "end_date": end_date,
        "private_fund": _agg(pf),
        "institution": _agg(inst),
        # 🔴 caveat 必须把**白名单口径**说出来 —— 否则「机构 0 家」会被读成「没有机构」,
        #    而真相可能是「有,但类型不在白名单里(银行/其他金融产品)」。2026-08-12 补。
        "caveat": (
            "下界口径:仅前十大流通股东可见 · 季频 · 已排除陆股通通道 · "
            "机构=白名单口径(公募/社保/保险/年金/券商[资管+自营]/信托/资管公司),"
            "银行与「其他金融产品」未计入 ⇒ 「机构 0 家」≠「没有机构」"
        ),
    }
    if not pf and not inst:
        return f"季报{end_date[4:6] if len(end_date) >= 6 else ''}:无私募/机构在前十"
    parts = []
    if pf:
        parts.append(
            f"私{len(pf)}家{_num(segment['holder_persona']['private_fund']['float_ratio_pct'])}%"
        )
    if inst:
        parts.append(
            f"机{len(inst)}家{_num(segment['holder_persona']['institution']['float_ratio_pct'])}%"
        )
    return f"季报{end_date[4:6] if len(end_date) >= 6 else ''}:" + " ".join(parts)


def _em_hot_fragment(segment: dict[str, Any], data_date: Any) -> str:
    """东财人气并排片段(纯函数 · DEC-287 F-3):`/东财#37(近5日最好#12)`;无行 ⇒ 空串(覆盖表里 `hot_em` 一行会如实显缺)。

    读法:**拥挤读数 · 只进仓位与止损 · 不定段**;东财 / 同花顺是两套榜,名次不互换不相减。
    采样日不足 20 行时印「近N日」而不是「20d」—— 不冒充窗口;行日期 ≠ 数据日 ⇒ 带 `@MM-DD`;
    窗里有历史补数行 ⇒ 印「其中 k 日历史日值口径」(与 17:16 时点值不是同一刻)。
    """
    rk = segment.get("em_hot_rank")
    if rk is None:
        return ""
    best, n = segment.get("em_hot_rank_best"), segment.get("em_hot_sampled_n")
    hist_n = segment.get("em_hot_hist_n") or 0
    frag = f"/东财#{rk}"
    if best is not None and (n or 0) >= 2:
        # 2026-10-15 对账:东财历史日值(`history_by_symbol` 补数行)≠ 17:16 时点值(抽 60 只 0 相等 · |差|中位 48 · 相对 18.9%)
        #   ⇒ 窗里有补数行时口径写在脸上(DEC-254 同写法),「最好」可能来自另一个时刻;约 20 个交易日后窗里全是时点值
        frag += f"(近{n}日最好#{best}" + (f"·其中{hist_n}日历史日值口径" if hist_n else "") + ")"
    em_date = segment.get("em_hot_date")
    if em_date and data_date and str(em_date) != str(data_date):
        frag += f"@{str(em_date)[5:10]}"
    return frag


def build_seg_sentiment(ctx: dict[str, Any], gctx: dict[str, Any]) -> dict[str, Any]:
    """§1.4 情绪适配段(~80 字)· phase 全局 · 榜外=冷门(结构性零)· phase_fit 批1 桶维未建"""
    phase = gctx.get("phase")  # {phase, slot, date, stale} | None
    hot = ctx.get("hot")
    concept = ctx.get("concept") or {}
    data_date = gctx.get("data_date")

    hot_on_list = bool(hot and data_date and hot.get("rank_date") == data_date)
    hot_em = ctx.get("hot_em")
    segment: dict[str, Any] = {
        "phase": (phase or {}).get("phase"),
        "phase_slot": (phase or {}).get("slot"),
        "phase_stale": bool((phase or {}).get("stale")),
        "hot_rank": _i((hot or {}).get("hot_rank")) if hot_on_list else None,
        "hot_rank_best_20d": _i((hot or {}).get("best_rank")) if hot else None,
        "hot_on_list": hot_on_list,
        # DEC-287 F-3 · 东财人气(另一套榜 · 并排印 · 拥挤读数只进仓位与止损 · 不定段)· 无行 = 未采(null),不是榜外
        "em_hot_rank": _i_or_none((hot_em or {}).get("hot_rank")),
        "em_hot_rank_best": _i_or_none((hot_em or {}).get("best_rank")),
        "em_hot_sampled_n": _i_or_none((hot_em or {}).get("rank_n")),
        "em_hot_hist_n": _i_or_none((hot_em or {}).get("rank_hist_n")),
        "em_hot_universe": _i_or_none((hot_em or {}).get("rank_universe")),
        "em_hot_date": _iso((hot_em or {}).get("rank_date")) if hot_em else None,
        "theme_link": (
            # ⚠️ `_i()` → `_f()`(2026-08-29):旧值是开盘啦整数热度分,取整无损;
            #    新值是**概念指数当日涨幅 %**,取整会把 2.35% 变成 2 —— 小数才是信息。
            {"name": concept.get("hot_concept"), "hot_num": _f(concept.get("hot_concept_num"))}
            if concept.get("hot_concept")
            else None
        ),
        "phase_fit": None,  # 批1:轨道×相位×persona 联合桶未建(实况修正)· 批2 增维后启用
        # PLAN 3.4 · 段数据日 = 相位日。**本段已有 `(stale MM-DD)` 先例**(它正是 3.4 照抄的
        # 那个先例),`_stamp_as_of` 见 as_of ≠ data_date 会再补一个 `@MM-DD` —— 两者不冲突:
        # `(stale)` 说的是「相位判定退了档」,`@MM-DD` 说的是「这一段的数据是哪天的」。
        "as_of": _iso((phase or {}).get("date")),
        "missing_semantics": {"phase": "null", "hot_rank": "zero", "em_hot_rank": "null"},
    }
    degraded = phase is None

    if phase:
        p1 = f"相位{phase.get('phase')}({phase.get('slot')})" + (
            f"(stale {_mmdd(phase.get('date'))})" if phase.get("stale") else ""
        )
    else:
        p1 = f"相位{MISSING_MARK}"
    if hot_on_list:
        p2 = f"人气#{segment['hot_rank']}(20d最好#{segment['hot_rank_best_20d']})"
    else:
        p2 = "人气:榜外(冷门)"
    p2 += _em_hot_fragment(segment, data_date)
    tl = segment["theme_link"]
    # ⚠️ 2026-08-29 · 标签由「热」改「强」—— 数值源换了,语义就必须跟着换:
    #   旧 = 开盘啦不透明热度分(整数排名分)· 新 = 同花顺该概念指数**当日涨幅 %**。
    #   继续叫「热」= 卡面上一个名不副实的字段,读的人会按旧语义解读一个新量纲。
    p3 = f"题材:{_cut(tl['name'], 8)}(强{_num(tl['hot_num'], 1)}%)" if tl else "题材:—"
    line = "■情绪 " + " · ".join([p1, p2, p3, PHASE_FIT_BATCH2_LINE])
    return {"segment": segment, "degraded": degraded, "lines": [line]}


# 🔴 **`_FWD_KEYS` / `_dossier_forward_valuation` 已于 2026-08-29 删除(#275)**
#
# 它们从 `coverage_dossier.dims[*].fields` 里捡 `fwd_pe_*` / `peg_*`,而 v6 之后唯一还在产的
# 档案类型是 `deep_memo`,其机械校验器明写「**deep_memo 不走 14 维体系,dims 可空**」
# ⇒ 那条取数路径**结构上永远取不到值**,且「取不到就整键省略」⇒ **不报错**。
# 实测 2026-08-28:当日 200 份证据包里带 `fwd_pe_2026e` 的 = **0 份**。
#
# 替代品是 `_forward_valuation()`(见下)—— 从 `consensus_report_rc` **机械算**:
# 现价 ÷ 一致预期 EPS 中位数。哲学第 3 条:算 PE 是核对不是判断,不该让 LLM 去记得算。
# ⚠️ 删而不是标退役(DEC-183 疫苗):留一个永远返空的函数 = 下一个人会以为它活着。
#
# 🔴 **`_BIAS_KEYS` / `_dossier_bias_hits` / `_iter_dim_fields` 已于 2026-08-29 删除(#275)**
#
# 与前瞻估值同一个病:它们从 `coverage_dossier.dims['D14']` 捡行为金融诊断,而 v6 之后
# 唯一还在产的 `deep_memo` **不产 dims** ⇒ 结构上永久空,且「取不到就整键省略」⇒ 不报错。
# 替代品 = `_repeat_bet_diagnosis()`(见下)· 从 `decisions` **机械算**同向下注次数与
# t20 alpha 走向 —— 承诺升级的核心信号(「已经同向下注 N 次」)本来就不需要 LLM 判断。
# ⚠️ 删而不是标退役(DEC-183 疫苗)。


def _system_eps_block(
    sys_eps: dict[str, Any] | None, close: float, fwd: dict[str, Any]
) -> dict[str, Any]:
    """票级 / 方向级(带 code)系统自测 EPS → seg5 双栏块(纯算术 · DEC-144 票级接全 · 2026-09-18).

    `sys_eps` = `_SQL_SYS_EPS` 一行 `{code, direction_key, sef, level}`(或直接一份 sef)。
    返 `{fy, as_of, level, direction_key, eps_bear/base/bull, method, pe_base, consensus_eps, consensus_n, gap_pct, lone}`;
    `lone` = 券商同财年覆盖缺或 < `FRESH_MIN_ORGS` ⇒ 卡面标「孤证」(EPS_DUAL_COLUMN_SPEC §4 ⑤:视觉降权不加分)。
    🔴 本块**永不进 RR / 目标价 / 仓位**(DEC-144 §5)—— 它只是把系统自己的数与券商的数并排给人看。
    """
    if not sys_eps:
        return {}
    sef = sys_eps.get("sef") if "sef" in sys_eps else sys_eps
    if not isinstance(sef, dict):
        return {}
    _e = sef.get("eps")
    eps: dict[str, Any] = _e if isinstance(_e, dict) else {}
    base = _f(eps.get("base"))
    try:
        fy: int | None = int(str(sef.get("fy")).strip())
    except (TypeError, ValueError):
        fy = None
    out: dict[str, Any] = {
        "fy": fy,
        "as_of": (str(sef.get("as_of") or "")[:10] or None),
        "level": sys_eps.get("level") or "stock",
        "direction_key": sys_eps.get("direction_key"),
        "eps_bear": _f(eps.get("bear")),
        "eps_base": base,
        "eps_bull": _f(eps.get("bull")),
        "method": sef.get("method"),
        "pe_base": None,
    }
    if base is None or base <= 0:
        return out
    out["pe_base"] = round(close / base, 2)
    cons: float | None = None
    n: Any = None
    if fy is not None:
        if fwd.get("fy1_year") == fy:
            cons, n = _f(fwd.get("eps_fy1")), fwd.get("n_org_fy1")
        elif fwd.get("fy2_year") == fy:
            cons, n = _f(fwd.get("eps_fy2")), fwd.get("n_org_fy2")
    out["consensus_eps"] = cons
    out["consensus_n"] = n
    out["gap_pct"] = round((base / cons - 1.0) * 100.0, 1) if cons and cons > 0 else None
    # 2026-10-31 · 券商同财年中位 ≤ 0(转亏)⇒ gap 不算(分母 ≤ 0 无意义),但要说「券商预测转亏」,不能落成「无券商同财年」
    if cons is not None and cons <= 0:
        out["consensus_turned_loss"] = True
    out["lone"] = not (isinstance(n, (int, float)) and n >= FRESH_MIN_ORGS)
    return out


def _forward_valuation(
    fwd: dict[str, Any] | None,
    close: float | None,
    pe_ttm: float | None,
    industry_pe: float | None,
    sys_eps: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """一致预期 EPS + 现价 → 前瞻 PE / 隐含增速 / PEG / 较行业中枢溢价(纯算术 · #275).

    ## 为什么每一项都要**同时交出它的口径**

    前瞻估值最容易被读错的地方不是数值,是**「这个数背后站着几家券商」** ——
    1 家给的 2027e EPS 和 25 家给的中位数长得一模一样,而可信度差一个量级。
    ⇒ `n_org_fy1/fy2` 随行交出,卡面也印。**不交出覆盖数 = 让读者按最好的情况解读。**

    ## PEG 的口径写死在这里(它有三种常见算法,混用必错)

    本处 `peg_fy1` = **前瞻 PE ÷ 隐含增速** —— 增速用「fy2 相对 fy1 的 EPS 增幅」,
    **不是**历史增速、也不是三年复合。理由:与分子(前瞻 PE)同期,分子分母才可比。
    ⚠️ 增速 ≤0 时 **PEG 不算**(负增长下 PEG 无意义,负值会被读成「很便宜」)。

    ⚠️ **亏损预测(eps ≤ 0)不再在 SQL 里剔除(2026-10-31 · `consensus_forward` 口径第 4 条)**:
    选用集中位 ≤ 0 ⇒ `consensus_forward` 给 `turned_loss_fyN` = True、`eps_fyN` 如实为负 ⇒ 本函数**不算** `fwd_pe` / PEG / 隐含增速 /
    较行业溢价,改交出 `turned_loss_fyN=True` + `eps_fyN`(带覆盖三件),卡面印「转亏」而不是一个 PE。
    (XXXXXX 实证:披露后三家全转亏,旧口径先剔亏损再分新鲜,回退旧正 EPS,卡面印「26E PEN · PEGN · 披露后仅 0 家更新」。)
    其余(中位 > 0)的路径输出一个字不变;`fresh_neg_n_fyN` 只在 > 0 时随行交出(混旧回退时让读者看见「披露后有人改成亏损」)。
    """
    if close is None or close <= 0:
        return {}
    out: dict[str, Any] = {}
    fwd = fwd or {}  # 无券商覆盖时本函数仍要产系统自测块(DEC-144 票级回退)
    e1, e2 = _f(fwd.get("eps_fy1")), _f(fwd.get("eps_fy2"))
    y1, y2 = fwd.get("fy1_year"), fwd.get("fy2_year")
    for sfx, e_, y_, pe_key in (
        ("fy1", e1, y1, "fwd_pe_fy1"),
        ("fy2", e2, y2, "fwd_pe_fy2"),
    ):
        if e_ is None:
            continue
        if e_ > 0:
            out[pe_key] = round(close / e_, 2)
        else:
            # 转亏:中位 ≤ 0 · 不算 PE(负 PE 会被读成「很便宜」)· 但亏损本身是最该看见的读数
            out[f"turned_loss_{sfx}"] = True
            out[f"eps_{sfx}"] = round(e_, 3)
        out[f"{sfx}_year"] = y_
        out[f"n_org_{sfx}"] = fwd.get(f"n_org_{sfx}")
        out[f"fresh_n_{sfx}"] = fwd.get(f"fresh_n_{sfx}")
        out[f"oldest_rd_{sfx}"] = _iso(fwd.get(f"oldest_rd_{sfx}"))
        out[f"stale_mix_{sfx}"] = fwd.get(f"stale_mix_{sfx}")
        _fneg = fwd.get(f"fresh_neg_n_{sfx}")
        if isinstance(_fneg, (int, float)) and _fneg > 0:
            out[f"fresh_neg_n_{sfx}"] = int(_fneg)
    if out and fwd.get("latest_disclosure") is not None:
        out["latest_disclosure"] = _iso(fwd.get("latest_disclosure"))
    if e1 and e2 and e1 > 0 and e2 > 0:
        growth = (e2 / e1 - 1.0) * 100.0
        out["implied_growth_pct"] = round(growth, 1)
        # PEG 只在增速为正时才有意义 —— 负增速下 PEG 是个会误导人的负数
        if growth > 0 and out.get("fwd_pe_fy1"):
            out["peg_fy1"] = round(out["fwd_pe_fy1"] / growth, 2)
    # 较行业中枢溢价:用 **前瞻 PE** 对行业 PE(而不是 pe_ttm 对行业 PE ——
    # 后者 seg5 已有 `rel_premium_pct`,再算一遍是重复;前瞻那一维此前完全缺位)
    if industry_pe and industry_pe > 0 and out.get("fwd_pe_fy1"):
        out["premium_vs_industry_pct"] = round((out["fwd_pe_fy1"] / industry_pe - 1.0) * 100.0, 1)
    # pe_ttm → 前瞻 PE 的落差 = 市场预期的盈利改善幅度(负值 = 预期恶化)
    if pe_ttm and pe_ttm > 0 and out.get("fwd_pe_fy1"):
        out["pe_ttm_to_fy1_pct"] = round((out["fwd_pe_fy1"] / pe_ttm - 1.0) * 100.0, 1)
    # ⭐ DEC-144 票级接全(2026-09-18)· 系统自测 EPS 块(票级优先 · 只上卡面 · 永不进 RR)
    _sys = _system_eps_block(sys_eps, close, fwd)
    if _sys:
        out["system_eps"] = _sys
    return out


def _repeat_bet_diagnosis(rb: dict[str, Any] | None) -> dict[str, Any]:
    """同一只票的**重复同向下注**诊断(承诺升级 / 处置效应的机械面 · #275).

    ## 最值钱的那一格不需要任何成熟样本

    ISSUE-0815N 引的 D14 原文是「处置效应+承诺升级强命中(**9 次同向决策 t20 alpha
    单调恶化**)」。拆开看:「已经同向下注 9 次」是**纯计数**,`decisions` 里就有;
    「alpha 单调恶化」才需要成熟样本。而**前者才是承诺升级的核心** ——
    一个人在同一只票上反复加注这件事本身,不管结果如何都该摆在他眼前。

    此前这一格完全没有通道:系统对自己做过完整诊断,而每晚唯一的裁决庭看不到它。

    ## 🔴 「趋势」有样本门,「次数」没有

    2 个成熟样本的「单调恶化」不是趋势,是两个点。⇒ `alpha_trend` 只在
    `n_matured >= 3` 时才给,且**永远随行交出 n_matured** —— 让读者自己判断这句话有多重。
    次数(`n_bets`)无条件给,它不需要门。
    """
    if not rb:
        return {}
    n = int(rb.get("n_bets") or 0)
    if n < 2:
        return {}  # 只下过一次不叫「重复下注」
    out: dict[str, Any] = {
        "n_bets": n,
        "first_bet": rb.get("first_bet"),
        "last_bet": rb.get("last_bet"),
        "n_matured": int(rb.get("n_matured") or 0),
    }
    if out["n_matured"] >= 3:
        first, last = _f(rb.get("first_alpha")), _f(rb.get("last_alpha"))
        out["avg_alpha"] = _f(rb.get("avg_alpha"))
        if first is not None and last is not None:
            out["alpha_first"] = first
            out["alpha_last"] = last
            out["alpha_trend"] = "恶化" if last < first else "改善"
    return out


def build_seg_valuation(ctx: dict[str, Any], gctx: dict[str, Any]) -> dict[str, Any]:
    """§1.5 估值段(~100 字)· PE/PB/行业相对 + 卖方目标价 · 亏损股只报 PB(档案锚已随 DEC-218 6-C 退役).

    🔴 2026-09-03 · PLAN 5.10:原文写「无档案**硬标「不得进下注单」**」—— 那是闸门 18
    旧语义,已随 v6 废止(现行下注资格判据 = 机械红旗门 `src.db.redflag_gate`)。
    """
    basic = ctx.get("basic")
    sw = ctx.get("sw")
    close = _f((ctx.get("price") or {}).get("close"))

    pe_ttm = _f((basic or {}).get("pe_ttm"))
    pb = _f((basic or {}).get("pb"))
    industry_pe = _f((sw or {}).get("industry_pe"))
    # iFinD 口径(DEC-230 D1):亏损股 PE 为负、负净资产 PB 为负 ⇒ 相对溢价只在两边都 >0 时有意义
    rel_premium = None
    if pe_ttm is not None and pe_ttm > 0 and industry_pe and industry_pe > 0:
        rel_premium = (pe_ttm / industry_pe - 1.0) * 100.0

    segment: dict[str, Any] = {
        "pe_ttm": pe_ttm,
        "pb": pb,
        "pe_pctile_365": _f((basic or {}).get("pe_pctile")),
        "pb_pctile_365": _f((basic or {}).get("pb_pctile")),
        "sw_industry": (sw or {}).get("l1_name"),
        "sw_industry_pe": industry_pe,
        "rel_premium_pct": rel_premium,
        "as_of": _iso((basic or {}).get("basic_date")),
        "missing_semantics": {
            "pe_ttm": "null = 无数据 · ≤0 = TTM 亏损(iFinD 负值)",
            "pb": "null = 无数据 · ≤0 = 净资产为负",
            "sell_side_target": "null",
        },
    }

    # ⭐ ISSUE-0815N 方法论回装(2026-08-16)· **不新建通道,在已有的档案→seg5 通道上加字段**
    #   ⚠️ 全程宽容:档案维结构逐份不同(full 14 维 D1-D14 / light 6 维 L1-L6),
    #   取不到就整键省略 —— **省略与 None 语义不同**:省略=这份档案没算,None=算了但没值。
    # ⭐ 2026-08-29(#275)· 前瞻估值改**机械算**(原 `_dossier_forward_valuation` 从
    #   `dossier.dims` 捡,而 v6 之后唯一在产的 `deep_memo` 不产 dims ⇒ 结构上永久空,
    #   实测 08-28 当日 200 份包里带 fwd_pe 的 = 0 份,且不报错)。
    _fwd = _forward_valuation(
        ctx.get("fwd"), close, pe_ttm, industry_pe, sys_eps=ctx.get("sys_eps")
    )
    if _fwd:
        segment["forward_valuation"] = _fwd
    # ⭐ 2026-08-29(#275 另一半)· 行为诊断改**机械算**(原 `_dossier_bias_hits`
    #   从 `dims['D14']` 捡,v6 之后同样结构上永久空)。
    _bias = _repeat_bet_diagnosis(ctx.get("repeat_bet"))
    if _bias:
        segment["bias_diagnosis"] = _bias

    # ⭐ 阶段 1 项4(2026-08-16 · ISSUE-0815B)· **三档锚 high 端的外部交叉验证腿**
    # 🔴 ISSUE 原结论「卖方目标价目前拿不到」**是错的**:它一直在 `consensus_report_rc.min_price`
    #    / `max_price` 里(近 180 天覆盖 1,643/2,683 = 61.2%),此前系统读的是 `tp` ——
    #    而 `tp` 是**利润总额**(tp/np 中位 1.1833 = 1/(1−税率)),不是任何价格。
    # ⇒ 接这里而不是只留 MCP:锚在 seg5,交叉验证必须和它**并排出现**才做得出判读
    #    (同 seg2 一致预期与资金流并排的理由;MCP 是 ad-hoc 通道,铁律 36.2)。
    try:
        from src.db.consensus_revision import sell_side_targets

        segment["sell_side_target"] = sell_side_targets(ctx.get("consensus_rc") or [], close=close)
    except Exception as e:  # noqa: BLE001 · 本列失败不阻断整段(20:08 build 路径纪律)
        logger.warning(f"evidence_pack · seg5 目标价汇总失败 · {type(e).__name__}: {e!s:.120}")
        segment["sell_side_target"] = None
    degraded = basic is None

    if basic:
        if pe_ttm is None:
            pe_txt = f"PEttm{MISSING_MARK}"
        elif pe_ttm <= 0:
            pe_txt = "PEttm—(TTM亏损)"
        else:
            pe_txt = f"PEttm{_num(pe_ttm)}(365d分位{_pc100(segment['pe_pctile_365'])})"
        pb_txt = (
            "PB—(净资产为负)"
            if pb is not None and pb <= 0
            else f"PB{_num(pb, 2)}({_pc100(segment['pb_pctile_365'])})"
        )
        p1 = pe_txt + " " + pb_txt
    else:
        p1 = f"PE{MISSING_MARK}"
    p2 = (
        f"行业:{_cut(sw['l1_name'], 6)}PE{_num(industry_pe)} 相对{_pct(rel_premium, 0)}"
        if sw and industry_pe is not None
        else f"行业PE{MISSING_MARK}"
    )
    p3 = NO_ANCHOR_LINE  # DEC-218 6-C:档案估值锚退役 · 目标价只看卖方段(下)与方向地图
    # AH 溢价(DEC-178 ·用户拍板接进证据包)· 跨市场相对估值 ⇒ 落估值段
    # ⚠️ 全库仅 29 只 AH 两地上市票 ⇒ **绝大多数票这里恒空是正常的**,不是缺口
    ah = ctx.get("ah")
    parts = [p1, p2, p3]
    # 阶段1项4 · 卖方目标价一行(三档锚 high 端的外部交叉验证)· 无覆盖不占字符
    _sst = segment.get("sell_side_target") or {}
    if _sst.get("orgs_n"):
        _hi, _up = _sst.get("target_high_median"), _sst.get("upside_pct_median")
        parts.append(
            f"卖方目标{_num(_hi)}({_sst['orgs_n']}家中位)"
            + (f" 距现价{_pct(_up, 0)}" if _up is not None else "")
            # ISSUE-0904C(2026-09-05):同一机构两种写法已按归一名合并 —— 印出来,别让人以为家数少了
            + (f" ⚠️机构双名合并{len(_sst['dup_orgs'])}家" if _sst.get("dup_orgs") else "")
        )
    # ⭐ ISSUE-0815N 方法论回装(2026-08-16)· 前瞻估值 + 行为金融诊断上卡面
    #   🔴 **放机械层**:数据早在档案里,这里只是让它被看见 —— 让 LLM「记得算 PEG」
    #      是让判断层做核对层的活(哲学第 3 条)。取不到就整段不占字符。
    _fw = segment.get("forward_valuation") or {}
    if _fw:
        # ⭐ 2026-08-29(#275)· 标签由**数据里的年份**拼,不硬编码「26E/27E」——
        #   带年份的字面量是时间炸弹:换年不改就会把 2027 的数标成 26E。
        # 🔴 **券商数必须印在卡面**:1 家给的和 25 家给的中位数长得一模一样,
        #   而可信度差一个量级。不印覆盖数 = 让读者按最好的情况解读。
        _bits: list[str] = []
        for key, yk, nk, sfx in (
            ("fwd_pe_fy1", "fy1_year", "n_org_fy1", "fy1"),
            ("fwd_pe_fy2", "fy2_year", "n_org_fy2", "fy2"),
        ):
            _loss = bool(_fw.get(f"turned_loss_{sfx}"))
            if _fw.get(key) is None and not _loss:
                continue
            yr = _fw.get(yk)
            tag = f"{str(yr)[-2:]}E" if yr else "FY"
            n = _fw.get(nk)
            # ⭐ ISSUE-0903M · 家数后并印「最旧一篇 · 是否混旧」—— 只有家数时 39 家旧口径看着比 7 家新口径更可信,
            #    而方向是反的。`stale_mix` None = 披露日库里查不到 ⇒ 印「披露日未知」,不写成「没混旧」。
            _cov = f"{n}家" if n else ""
            _old = _fw.get(f"oldest_rd_{sfx}")
            if _old:
                _cov += f"·最旧{str(_old)[2:]}"
            _sm = _fw.get(f"stale_mix_{sfx}")
            if _sm is True:
                _fn = _fw.get(f"fresh_n_{sfx}")
                _cov += f"⚠️混旧(披露后仅{_fn if _fn is not None else 0}家更新)"
            elif _sm is None and n:
                _cov += "·披露日未知"
            # 2026-10-31 · 混旧回退时披露后那几家若是亏损预测,旧正 EPS 的 PE 不能独自站台:补一句「披露后 N 家预测亏损」
            _fneg = _fw.get(f"fresh_neg_n_{sfx}")
            if not _loss and _fneg:
                _cov += f"⚠️披露后{_fneg}家预测亏损"
            if _loss:
                # 转亏 = 选用集中位 ≤ 0:不印 PE(负 PE 会被读成「很便宜」),印中位 EPS 与家数
                _bits.append(
                    f"{tag}转亏(中位EPS{_num(_fw.get(f'eps_{sfx}'), 2)}"
                    + (f"·{_cov}" if _cov else "")
                    + ")"
                )
            else:
                _bits.append(f"{tag}PE{_num(_fw[key], 1)}" + (f"({_cov})" if _cov else ""))
        for key, lbl in (
            ("implied_growth_pct", "隐含增速"),
            ("peg_fy1", "PEG"),
            ("premium_vs_industry_pct", "较行业"),
        ):
            if _fw.get(key) is not None:
                suffix = "%" if key != "peg_fy1" else ""
                _bits.append(f"{lbl}{_num(_fw[key], 1)}{suffix}")
        if _bits:
            parts.append("前瞻:" + "/".join(_bits))
    # ⭐ DEC-144 票级接全(2026-09-18用户拍板)· 系统自测 vs 券商双栏一行(EPS_DUAL_COLUMN_SPEC §3):
    #   有票级 / 方向级带 code 的 system_eps_forward ⇒ 印 base 隐含 PE + 与券商同财年中位的 gap%;券商覆盖 <3 家标「孤证」
    #   (§4 ⑤ 视觉降权不加分);券商覆盖 <3 家又**没有**系统自测 ⇒ 印「无系统自测」不猜(机械回退 · 数据周日 ICR 才有)。
    #   🔴 永不进 RR —— 这一行是给人看的双栏,不是给几何用的分子分母。
    _se = _fw.get("system_eps") or {}
    _n1 = _fw.get("n_org_fy1")
    _cov_lone = not (isinstance(_n1, (int, float)) and _n1 >= FRESH_MIN_ORGS)
    if _se and _se.get("pe_base") is not None:
        _tag = f"{str(_se.get('fy'))[-2:]}E" if _se.get("fy") else "FY"
        _lvl = "票级" if _se.get("level") == "stock" else "方向级"
        _asof = str(_se.get("as_of") or "")[5:]
        # 段预算 ~100 字(DEC-189)⇒ 压成一格:base 值不印(seg 数据里有),gap 与家数必印(可信度就在这两个数上)
        if _se.get("gap_pct") is not None:
            _vs = f"vs券商{_se.get('consensus_n')}家gap{_pct(_se['gap_pct'], 1)}"
        elif _se.get("consensus_turned_loss"):
            _vs = f"券商{_se.get('consensus_n')}家中位预测转亏"
        else:
            _vs = "无券商同财年"
        parts.append(
            f"系统自测{_tag}PE{_num(_se['pe_base'], 1)}({_lvl}@{_asof}·{_vs}"
            + ("·孤证" if _se.get("lone") else "")
            + "·不进RR)"
        )
    elif _cov_lone and close is not None:
        parts.append("券商<3家·无系统自测")
    _bd = segment.get("bias_diagnosis") or {}
    if _bd.get("n_bets"):
        # 🔴 承诺升级信号:**你已经在这只票上同向下注 N 次了**。
        #    这一格此前只躺在档案 D14 里(而 v6 之后连档案都不产了),
        #    每晚唯一的裁决庭**看不到**自己的重复下注史。
        # ⚠️ 趋势只在 ≥3 个成熟样本时才说,且**永远带上 n** —— 2 个点不是趋势。
        _rb = f"重复下注{_bd['n_bets']}次"
        if _bd.get("alpha_trend"):
            _rb += (
                f"·t20α{_num(_bd.get('alpha_first'), 1)}→{_num(_bd.get('alpha_last'), 1)}"
                f"({_bd['alpha_trend']}·n={_bd['n_matured']})"
            )
        elif _bd.get("n_matured"):
            _rb += f"·仅{_bd['n_matured']}次已成熟"
        parts.append(_rb)
    if ah:
        prem = _f(ah.get("premium_pct"))
        segment["ah_premium"] = {
            "premium_pct": prem,
            "pctile": _f(ah.get("pctile")),
            "as_of": _iso(ah.get("snapshot_date")),
            "note": "A/H 同股价差 · >0 = A 股贵于 H",
        }
        # 2026-10-27 夜:17:00 写方撞上问财当日行未出(-4001)⇒ 取到上一交易日的溢价却当日印(读到旧的不报错 ·
        # 与 10-26 期指基差 / 南向同型)⇒ 读数日早于数据日照印日期
        _ah_asof, _dd = _iso(ah.get("snapshot_date")), _iso(gctx.get("data_date"))
        _lag = f"(@{_mmdd(_ah_asof)} · 当日值未落)" if _ah_asof and _dd and _ah_asof < _dd else ""
        parts.append(f"AH溢价{_num(prem)}%(窗内分位{_pc100(_f(ah.get('pctile')))}){_lag}")
    else:
        segment["ah_premium"] = None
    return {
        "segment": segment,
        "degraded": degraded,
        "lines": ["■估值 " + " · ".join(parts)],
    }


def build_seg_calendar(ctx: dict[str, Any], gctx: dict[str, Any]) -> dict[str, Any]:
    """§1.6 事件日历段(~80 字 · 未来14天)· 空=结构性零不降级 · 公告=财联社快讯(批1 实况)"""
    earnings: list[dict[str, Any]] = ctx.get("cal_earnings") or []
    # DEC-178:**未来事件(kind='due')排最前** —— 「后天出财报」对下注的意义远大于
    # 「上周出了」,而 JSON 截 3 条 / 卡面截 2 条;不排序就会被历史公告挤掉。
    # ⚠️ 必须排在 segment 构造**之前**:JSON 给机器读、卡面给人读,两者顺序必须一致。
    earnings = sorted(
        earnings, key=lambda e: (str(e.get("kind")) != "due", str(e.get("ann_date") or ""))
    )
    # 2026-10-31 · 同 (kind, 日期) 去重:预约表滞后时由公告补出的正报,与随后入库的 `financial_statements` 正报同日同类
    _seen_ev: set[tuple[str, str]] = set()
    _dedup: list[dict[str, Any]] = []
    for e in earnings:
        _k = (str(e.get("kind")), str(e.get("ann_date")))
        if _k in _seen_ev:
            continue
        _seen_ev.add(_k)
        _dedup.append(e)
    earnings = _dedup
    unlocks: list[dict[str, Any]] = ctx.get("cal_unlock") or []
    dividends: list[dict[str, Any]] = ctx.get("cal_dividend") or []
    pledge = ctx.get("pledge")
    anns: list[str] = ctx.get("anns") or []
    survey_n = _i((ctx.get("survey") or {}).get("n"))

    pledge_pct = _f((pledge or {}).get("pledge_pct"))
    nxt = ctx.get("earnings_next") or {}
    risk = preview_risk_flag(nxt.get("net_profit"), nxt.get("net_profit_yoy_pct"))
    segment: dict[str, Any] = {
        "earnings_due": [
            {"date": _iso(e.get("ann_date")), "kind": e.get("kind")} for e in earnings[:3]
        ],
        # `#242` · 下一期预约披露日(不限 14 天)· None = 预约日未出(报告期切换前正常)
        "earnings_next": (
            {"date": _iso(nxt.get("pre_date")), "end_date": _iso(nxt.get("end_date"))}
            if nxt.get("pre_date")
            else None
        ),
        # `#242` · 预告风险线(R5-8 口径 · 上一期读数 · 只印不闸)· flag None 且 basis None = 判不出
        "preview_risk": {"flag": risk, "basis_period": nxt.get("report_period")},
        "unlock_next": [
            {
                "date": _iso(u.get("float_date")),
                "float_ratio": _f(u.get("float_ratio")),
                # G-1:流通占比(现算 · None=circ 数据缺)+ 大解禁旗标(>15% 流通;
                # circ 缺时 fallback 总股本口径 —— 保守方向:总股本 15% ⇒ 流通必 ≥15%)
                "circ_pct": _f(u.get("circ_pct")),
                "warn": bool(
                    ((_f(u.get("circ_pct")) or 0) > UNLOCK_WARN_CIRC_PCT)
                    or (
                        _f(u.get("circ_pct")) is None
                        and (_f(u.get("float_ratio")) or 0) > UNLOCK_WARN_CIRC_PCT
                    )
                ),
            }
            for u in unlocks[:2]
        ],
        "dividend_ex": [_iso(d.get("ex_d")) for d in dividends[:2]],
        "pledge_pct": pledge_pct,
        "pledge_warn": bool(pledge_pct is not None and pledge_pct > PLEDGE_WARN_PCT),
        "recent_ann": anns[:3],
        "ann_source": ANN_SOURCE_TAG if anns else None,
        "survey_30d": survey_n,
        # PLAN 3.4 · 本段是**未来 14 天的事件表**,没有「数据日」这个概念(每条事件自带日期,
        # 已印在行里)⇒ 如实 None。🔑 `as_of=None` 的语义是「本段无单一数据日」,
        # **不是「就是今天」** —— 硬塞一个 data_date 进去才是骗人。
        "as_of": None,
        "missing_semantics": {
            "earnings_due": "zero",
            "earnings_next": "null",
            "unlock_next": "zero",
            "dividend_ex": "zero",
            "recent_ann": "zero",
            "survey_30d": "zero",
        },
    }
    kind_cn = {"forecast": "预告", "express": "快报", "report": "正报", "due": "⚠待披露"}
    if earnings:
        p1 = "财报:" + "/".join(
            f"{_mmdd(e.get('ann_date'))}{kind_cn.get(str(e.get('kind')), '')}" for e in earnings[:2]
        )
    else:
        # `#242` · 14 天窗里没事件时补下一期预约日,让「离财报还有多远」在无事件期也看得见
        p1 = "财报:无" + (
            f"(下期{_mmdd(nxt.get('pre_date'))})" if nxt.get("pre_date") else "(下期预约未出)"
        )
    if risk:
        p1 += f"⚠预告线[{risk}]"

    def _unlock_cell(u: dict[str, Any]) -> str:
        # G-1:有流通占比显流通口径(抛压真尺),缺则显总股本口径(原样);
        # 大解禁(>15% 流通,或 circ 缺时总股本 fallback)加 ⚠️ 旗标 —— 与 segment.warn 同判据
        circ = _f(u.get("circ_pct"))
        ratio = _f(u.get("float_ratio"))
        warn = (circ or 0) > UNLOCK_WARN_CIRC_PCT or (
            circ is None and (ratio or 0) > UNLOCK_WARN_CIRC_PCT
        )
        body = (
            f"{_mmdd(u.get('float_date'))} 占流通{_num(circ)}%"
            if circ is not None
            else f"{_mmdd(u.get('float_date'))} {_num(ratio)}%"
        )
        return ("⚠️大解禁 " if warn else "") + body

    p2 = "解禁:" + "/".join(_unlock_cell(u) for u in unlocks[:2]) if unlocks else "解禁:无"
    p3 = "除权:" + "/".join(_mmdd(d.get("ex_d")) for d in dividends[:2]) if dividends else "除权:无"
    if pledge_pct is None:
        # 🔴 ISSUE-46 换源后语义变了:`pledge_stat_weekly` 里**只有有质押的票**,
        #    查不到 = 当期无质押 = **安全**,不是「数据缺失」。原文案「无记录」会被读成后者,
        #    而那正是把一个确定的好消息说成不确定 —— 与 early_footprint.score_pledge 的
        #    「无质押记录 = 无质押 = 安全(present=True · 信息确定)」保持同一口径。
        p4 = "质押:无"
    else:
        p4 = f"质押{_num(pledge_pct, 0)}%" + ("⚠" if segment["pledge_warn"] else "")
    if anns:
        titles = "/".join(_cut(t, 6) for t in anns[:2])
        p5 = f"公告3d{len(anns[:3])}条[{titles}]{ANN_SOURCE_TAG}"
    else:
        p5 = "公告3d:0条"
    p6 = f"调研30d{survey_n}次" + ("(T+1到)" if not survey_n else "")
    line = "■日历14d " + " · ".join([p1, p2, p3, p4, p5, p6])
    return {"segment": segment, "degraded": False, "lines": [line]}


def build_seg_history(ctx: dict[str, Any], gctx: dict[str, Any]) -> dict[str, Any]:
    """§1.7 历史对照段(~140 字)· 无决策=「首次接触」(重要信息非缺失)· 单维桶标注批2"""
    decisions: list[dict[str, Any]] = ctx.get("decisions") or []
    reflections: list[dict[str, Any]] = ctx.get("reflections") or []
    pool = ctx.get("pool")
    footprint = ctx.get("footprint")
    data_date = gctx.get("data_date")

    pool_days = None
    if pool and pool.get("added_at") is not None and data_date:
        added = pool["added_at"]
        added_d = added.date() if isinstance(added, datetime) else added
        try:
            pool_days = (data_date - added_d).days
        except TypeError:
            pool_days = None

    # 🔴 2026-10-07 DEC-272(用户拍板):本系统策略的历史胜率(源 / 轨 / 源×轨桶)不再进判断类任务的材料 ——
    #    样本跨策略更替与缺陷期,且同日量尺体检查出基准 / 起算点 / 取格三处错;只留本票决策记录、定性教训、池与建仓签名。
    #    胜率读数归周会(`query_winrate_strata`)评估系统用。
    src = str((pool or {}).get("source") or "")
    segment: dict[str, Any] = {
        "my_decisions": [
            {
                "date": _iso(d.get("decision_date")),
                "action": d.get("action_type"),
                "horizon": d.get("holding_horizon"),
                "t5_alpha": _f(d.get("t5_alpha")),
                "t20_alpha": _f(d.get("t20_alpha")),
            }
            for d in decisions[:5]
        ],
        "first_contact": not decisions,
        "reflections_top3": [
            {
                "pattern": r.get("failure_pattern"),
                "lesson": _cut(r.get("lesson_text"), 40),
                "confidence": _i(r.get("confidence_1_10")),
            }
            for r in reflections[:3]
        ],
        "pool_meta": (
            {"source": src or None, "days": pool_days, "entry_stage": pool.get("entry_stage")}
            if pool
            else None
        ),
        # DEC-263:建仓签名三值 → 1 / 0 / None(旧 composite 0~1 已停写 · 读方按 1=true 0=false None=unknown 读)
        "footprint_score": _sig_to_score((footprint or {}).get("accumulate_sig")),
        "accumulate_sig": (footprint or {}).get("accumulate_sig"),
        # H-2:sub_scores 明细上桌(signals jsonb 一直在库,此前只折 composite 一个数)
        "footprint_signals": _footprint_signals(footprint),
        # PLAN 3.4 · 历史段跨越整段历史(决策档案 / 反思 / 脚印分),同样没有单一数据日 ⇒ None
        "as_of": None,
        "missing_semantics": {"my_decisions": "zero", "reflections_top3": "zero"},
    }

    if decisions:
        # 渲染最近 2 条 + 总数(预算 140 字 · JSON 仍存 ≤5 条全量 · 失忆治理不减)
        items = []
        for d in decisions[:2]:
            alpha = ""
            if _f(d.get("t5_alpha")) is not None:
                alpha = f" t5α{_signed(d.get('t5_alpha'))}"
            elif _f(d.get("t20_alpha")) is not None:
                alpha = f" t20α{_signed(d.get('t20_alpha'))}"
            items.append(
                f"{_mmdd(d.get('decision_date'))}{d.get('action_type')}/"
                f"{d.get('holding_horizon') or '—'}{alpha}"
            )
        p1 = "决策:" + ";".join(items)
        if len(decisions) > 2:
            p1 += f"(共{len(decisions)}条)"
    else:
        p1 = "决策:首次接触(无历史档案)"

    if reflections:
        marks = "①②③"
        p3 = "教训:" + " ".join(
            f"{marks[i]}{_cut(r.get('failure_pattern'), 16)}:{_cut(r.get('lesson_text'), 8)}"
            for i, r in enumerate(reflections[:2])
        )
    else:
        p3 = "教训:无同源"
    p4 = f"池{src}{pool_days}d" if pool else "池:非池内"
    _sig = segment.get("accumulate_sig")
    if _sig in ("true", "false", "unknown"):
        p5 = f"建仓签名{ {'true': '✔', 'false': '✘', 'unknown': '?'}[str(_sig)] }"
        # 逐条依据(真 ✔ / 假 ✘ · 缺位不列 = 渲染预算;全量在 segment JSON)
        sig = segment.get("footprint_signals") or {}
        hot = [f"{_FOOTPRINT_CN.get(k, k)}{'✔' if v else '✘'}" for k, v in sig.items()]
        if hot:
            p5 += f"[{'·'.join(hot)}]"
    else:
        p5 = "建仓签名:—(无博弈行)"
    parts = [p1, p3, p4, p5]
    # 点火前安静期吸筹脚印(只印读数 · 2026-10-27 夜用户拍板 · 读法见预裁页图例)· 无点火读数不印
    _pis = ctx.get("pre_ign_fp")
    segment["pre_ignition_footprint"] = _pis
    if _pis:
        parts.append(f"点火前脚印{_pis}")
    line = "■历史 " + " · ".join(parts)
    return {"segment": segment, "degraded": False, "lines": [line]}


#: DEC-263 · 建仓签名六条中文(键名 = game_state.accumulate_conditions 的键)
_FOOTPRINT_CN = {
    "buyer_is_inst": "机构买",
    "holders_down": "户数降",
    "flat_or_shrink_pullback": "横盘缩量",
    "chip_peak_converge_down": "筹码收敛",
    "survey_up": "调研升",
    "block_inst_takeover": "大宗接盘",
}


def _sig_to_score(sig: Any) -> float | None:
    """三值签名 → 1.0 / 0.0 / None(段 JSON `footprint_score` 的新语义 · DEC-263)."""
    return {"true": 1.0, "false": 0.0}.get(str(sig)) if sig is not None else None


def _footprint_signals(footprint: dict[str, Any] | None) -> dict[str, float]:
    """sig_basis.accumulate → {条件: 1.0 / 0.0}(只保留可判的条 · 缺位 None 不列)· DEC-263 替代旧 6 源 sub_score."""
    raw = (footprint or {}).get("accumulate_basis")
    if isinstance(raw, str):
        try:
            import json as _json

            raw = _json.loads(raw)
        except (TypeError, ValueError):
            return {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, float] = {}
    for k in _FOOTPRINT_CN:
        v = raw.get(k)
        if v is True:
            out[k] = 1.0
        elif v is False:
            out[k] = 0.0
    return out


_SEG_BUILDERS: dict[str, Any] = {
    "seg1_price": build_seg_price,
    "seg2_capital": build_seg_capital,
    "seg3_chip": build_seg_chip,
    "seg4_sentiment": build_seg_sentiment,
    "seg5_valuation": build_seg_valuation,
    "seg6_calendar": build_seg_calendar,
    "seg7_history": build_seg_history,
}


def _stamp_as_of(lines: list[str], as_of: Any, data_date: Any) -> list[str]:
    """段数据日 ≠ 包数据日 ⇒ 在该段首行末尾印 `@MM-DD`(PLAN 3.4 · lane-L5 F-04)

    ## 为什么(病)

    证据包七段**只有一个 `data_date`**(按 `daily_quotes` 当日行数判),而各段 SQL 都用
    `trade_date <= d` 取「最新一行」⇒ 一段的数据可以是任意旧的,卡面却一律呈现为今天。
    09-01 实测 200 只包:资金行**陈旧 3 只**(lag 7 / 32 / 34 天,卡面印「主力1d」当今天,
    **不可见**)· 两融 169/200 是 T-1(卡面无日期)· 筹码陈旧 1 只(lag 7)。
    🔑 与「整段缺」不同,**陈旧是不会报错的那一种**(铁律 43.1:读不到会报错,读到旧的不会)。

    ## 口径

    - 只在 `as_of` **存在且 ≠ `data_date`** 时印 —— 等于今天就不印,不给卡面加噪。
    - 照 persona `(stale)` 先例:标记贴在**该段首行末尾**,不另起一行(七段共 ~800 字配额)。
    - `as_of` 为 None = 该段没有单一数据日(如日历/历史段)或源整缺 ⇒ 不印
      (**不印 ≠ 是今天**;整段缺已由 `degraded` 与 `—(源缺)` 表达)。
    """
    if not lines or as_of is None:
        return lines
    a, d = _iso(as_of), _iso(data_date)
    if not a or a == d:
        return lines
    return [f"{lines[0]} @{_mmdd(a)}", *lines[1:]]


def build_header(
    code: str, name: str | None, ctx: dict[str, Any], gctx: dict[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    """全局头:name 真核(stocks 表)+ regime 一句 + fuse verified 槽 + phase + T-1 降级标"""
    regime = gctx.get("regime")
    fuse = gctx.get("fuse")
    phase = gctx.get("phase")
    trade_date = gctx.get("trade_date")
    data_date = gctx.get("data_date")
    data_lag = bool(trade_date and data_date and data_date != trade_date)

    fuse_str = f"{fuse['stampede_state']}/{fuse['rescue_state']}" if fuse else None
    header = {
        "code": code,
        "name": name,
        "trade_date": _iso(trade_date),
        "data_date": _iso(data_date),
        "data_lag_t1": data_lag,
        "regime": (
            {
                "stance": regime.get("composite_stance"),
                "od": regime.get("offensive_defensive"),
                "macro": regime.get("macro_label"),
            }
            if regime
            else None
        ),
        "fuse_state": fuse_str,
        "phase": (phase or {}).get("phase"),
    }
    regime_txt = (
        f"regime:{regime.get('composite_stance')}/{regime.get('offensive_defensive')}"
        f" {_cut(regime.get('macro_label'), 10)}"
        if regime
        else f"regime{MISSING_MARK}"
    )
    lines = [
        f"【{code} {name or '—'}】{_iso(trade_date)}"
        f" · 相位:{(phase or {}).get('phase') or '—'}"
        f" · 保险丝:{fuse_str or MISSING_MARK}"
        f" · {regime_txt}"
    ]
    if data_lag:
        lines.append(f"⚠ 数据日 T-1({_iso(data_date)})· T日上游缺,以 T-1 数据出包")
    return header, lines


def build_pack(code: str, ctx: dict[str, Any], gctx: dict[str, Any]) -> dict[str, Any] | None:
    """单票七段组装 → upsert 行 dict · 无价=无包(返 None · design_D §1.1)"""
    if not ctx.get("price") or _f(ctx["price"].get("close")) is None:
        return None
    name = (ctx.get("stock") or {}).get("name")  # 闸门12 对偶:只认 stocks 表
    header, lines = build_header(code, name, ctx, gctx)
    pack: dict[str, Any] = {"header": header}
    coverage: dict[str, str] = {}
    degraded = False
    data_date = gctx.get("data_date")
    for key in SEG_KEYS:
        built = _SEG_BUILDERS[key](ctx, gctx)
        pack[key] = built["segment"]
        # DEC-239 G8:builder 自报三态(present / stale / missing)优先;没报的沿用两态(degraded / present)
        coverage[key] = built.get("coverage_state") or (
            "degraded" if built["degraded"] else "present"
        )
        degraded = degraded or built["degraded"]
        # PLAN 3.4:段数据日 ≠ 包数据日 ⇒ 首行末尾印 `@MM-DD`。**渲染规则只写在这一处** ——
        # 七个 builder 各写一遍 = 七份会各自漂的镜像(铁律 40.3 #1 同源)。
        # 🔴 `as_of_inlined` = 该 builder 已把戳贴在**指标**后面 ⇒ 段级戳不再重复印。
        #    2026-09-03 实测:资金段一行 283 字符、两个同款 `@09-02` 相距 274 字符,
        #    其中一个属两融(T-1 合理)⇒ **两个戳并存比一个都没有更难读**。
        _inl = bool(built["segment"].get("as_of_inlined"))
        lines.extend(
            built["lines"]
            if _inl
            else _stamp_as_of(built["lines"], built["segment"].get("as_of"), data_date)
        )
    # 🔴 DEC-213 §1.4 / PLAN 4.10(2026-09-03)· **持仓票每仓一行出场质量**。
    #   文案生成走 `exit_quality.render_exit_quality_line` 单一口 —— 三个读方
    #   (证据包 / 周会表⑥ / SELF_CHECKS)不许各拼一份(铁律 40.2 镜像对)。
    #   非持仓票 `ctx['exit_quality']` 为空 ⇒ 一个字都不加(不制造噪声)。
    eq_row = ctx.get("exit_quality")
    if eq_row:
        from src.fetch.exit_quality import render_exit_quality_line

        pack["exit_quality"] = {
            "as_of": _iso(eq_row.get("as_of")),
            "giveback_pct": _f(eq_row.get("giveback_pct")),
            "mfe_close": _f(eq_row.get("mfe_close")),
            "mfe_high": _f(eq_row.get("mfe_high")),
            "capture_ratio": _f(eq_row.get("capture_ratio")),
            "realize_target": _f(eq_row.get("realize_target")),
            "target_touched": eq_row.get("target_touched"),
            "days_mfe_to_exit": eq_row.get("days_mfe_to_exit"),
            "measurable": eq_row.get("measurable"),
            "unmeasurable_reason": eq_row.get("unmeasurable_reason"),
        }
        lines.append(
            render_exit_quality_line(eq_row, live_price=_f((ctx.get("price") or {}).get("close")))
        )
    # 🔴 DEC-261 批 3 后半(2026-10-02):博弈状态一行(七段之外 · 与出场质量行同位 · 不动七段结构)。
    #    无行也印一句「无」—— 让「这票今晚没有博弈行」是一个读数,不是空白;文案只住 `game_state_lines`。
    gs_row = ctx.get("game_state")
    from src.fetch.game_state_lines import game_deep_line

    pack["game_state"] = (
        {k: (_iso(v) if k == "trade_date" else v) for k, v in gs_row.items() if k != "code"}
        if gs_row
        else None
    )
    lines.append(game_deep_line(gs_row, data_date=data_date))
    persona_row = ctx.get("persona")
    persona_snapshot = (
        {
            "trade_date": _iso(persona_row.get("trade_date")),
            "retail": persona_row.get("retail"),
            "hotmoney": persona_row.get("hotmoney"),
            "inst": persona_row.get("inst"),
            "quant": persona_row.get("quant"),
            "nt": persona_row.get("nt"),
            "label": persona_row.get("label"),
            "coverage_n": persona_row.get("coverage_n"),
        }
        if persona_row
        else None
    )
    return {
        "code": code,
        "pack": pack,
        "rendered_md": "\n".join(lines),
        "persona": persona_snapshot,
        "coverage": coverage,
        "fuse_state": header["fuse_state"],
        "degraded": degraded,
    }


# ════════════════════ 取数层(批量预取 · DB 错传播 L6 不裸吞)════════════════════


def _detect_data_date(conn: Any, trade_date: date_type) -> tuple[date_type, str | None]:
    """T 日上游缺检测(design_D §7 行1):daily_quotes T 日行数 <3000 → 回退最近达标日出包。

    返回 (data_date, degrade_note)。近 14 天无任何达标日 → RuntimeError(整体失败 → FAILED)。
    """
    row = conn.execute(_SQL_T_DAY_COUNT, {"t": trade_date}).fetchone()
    t_rows = _i((row or {}).get("n"))
    if t_rows >= T_DAY_MIN_QUOTE_ROWS:
        return trade_date, None
    full = conn.execute(
        _SQL_DATA_DATE, {"t": trade_date, "min_rows": T_DAY_MIN_QUOTE_ROWS}
    ).fetchone()
    if not full:
        raise RuntimeError(
            f"evidence_pack · 近 14 天 daily_quotes 无行数≥{T_DAY_MIN_QUOTE_ROWS} 的交易日 · 无法出包"
        )
    data_date = full["trade_date"]
    note = (
        f"⚠ 数据日 T-1({_iso(data_date)})· T日 daily_quotes {t_rows}<{T_DAY_MIN_QUOTE_ROWS}"
        f"(tushare EOD 迟到 · design_D §7 行1)"
    )
    logger.warning(f"evidence_pack · {note}")
    return data_date, note


# 单行/票查询(key → SQL)· 结果按 code 塞进 ctx[code][key]
#: 🔴 W2(2026-09-25 · 数据层拍板 2)· 东财口径资金流**独立量**当日行(`capital_flow_dc_daily` · 0262 · tushare moneyflow_dc)。
#:    只取 **= 包数据日** 那一行:它的用途只有一个 —— iFinD 当日行缺 / 旧(基础池断供日)时让资金段有一条当日读数并标口径。
#:    不取窗口、不算分位:分位是 iFinD 序列的尺子,拿它量东财的数 = 混口径(DEC-230 原则 1 · 阈值不可互换)。
_SQL_FLOW_DC = """
SELECT code, trade_date AS flow_date, main_net_inflow, main_net_inflow_pct,
       super_large_net_inflow, large_net_inflow, change_pct
FROM capital_flow_dc_daily
WHERE code = ANY(%(codes)s) AND trade_date = %(d)s
"""

#: 🔴 W3(DEC-246 · 2026-09-26 · 拍板 5)· 四个 tushare 独有维度的证据包输入(表 0271 · 写方 yaml 17:00 / 19:40)。
#:    全部**只印读数**(首版 advisory 三件套 · 不进三道动作闸);口径与 iFinD 表不互换(阈值只在各自序列内算)。
#: W3-1 · L2 四档毛额近 20 日(本票自身序列 · 对倒比 / 特大单派发连续日数在 `tushare_dimensions.l2_reading` 算)· 多行输入
_SQL_FLOW_L2 = """
SELECT code, trade_date, buy_elg_amount, sell_elg_amount, net_mf_amount
FROM moneyflow_l2_daily
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s::date - INTERVAL '30 days'
ORDER BY code, trade_date DESC
"""

#: W3-3 · 通达信个股 D0 读数(最新行 + 攻击波 / 强弱度在本票 400 日自身历史内的分位 · 通达信原单位)
#: 分位至少要这么多天自身历史才印(回补 2026-01 起 · 首夜 n=1 时印「分位待积累」而不是 0)
TDX_PCTILE_MIN_DAYS = 20
_SQL_TDX = """
WITH t AS (
    SELECT code, trade_date, strength, activity, attack, inner_vol_lots, outer_vol_lots, avg_turnover,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn,
           PERCENT_RANK() OVER (PARTITION BY code ORDER BY attack) AS attack_pr,
           PERCENT_RANK() OVER (PARTITION BY code ORDER BY strength) AS strength_pr,
           COUNT(*) OVER (PARTITION BY code) AS n_days
    FROM tdx_stock_daily
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s::date - INTERVAL '400 days'
)
SELECT code, trade_date AS tdx_date, strength, activity, attack, inner_vol_lots, outer_vol_lots, avg_turnover,
       attack_pr, strength_pr, n_days
FROM t WHERE rn = 1
"""

#: W3-2 · 交易所异动 / 严重异动(近 N 交易日)· 重点监控(as_of 在榜窗内)· 与红旗 advisory `exchange_alert` 同一把尺
_SQL_EXCH_ALERT = f"""
WITH win AS (
    SELECT min(trade_date) AS d0 FROM (
        SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date <= %(d)s
        ORDER BY trade_date DESC LIMIT {EXCHANGE_ALERT_LOOKBACK_TD}) x
)
SELECT e.code,
       count(*) FILTER (WHERE e.kind = 'shock' AND e.trade_date >= win.d0) AS shock_n,
       count(*) FILTER (WHERE e.kind = 'high_shock' AND e.trade_date >= win.d0) AS high_shock_n,
       bool_or(e.kind = 'alert' AND e.trade_date <= %(d)s AND COALESCE(e.period_end, %(d)s) >= %(d)s) AS on_alert,
       max(e.trade_date) AS last_date,
       max(e.reason) FILTER (WHERE e.kind IN ('shock', 'high_shock') AND e.trade_date >= win.d0) AS reason,
       max(e.alert_type) FILTER (WHERE e.kind = 'alert') AS alert_type
FROM exchange_alert_daily e, win
WHERE e.code = ANY(%(codes)s) AND e.trade_date <= %(d)s AND e.trade_date >= %(d)s::date - INTERVAL '120 days'
GROUP BY e.code
"""

#: W3-8 · 定增价锚:每票最新一个未终止项目(实际发行价 > 预计下限 · 540 天内公告)
_SQL_SEASONED = """
SELECT DISTINCT ON (code) code, ann_date, first_ann_date, cur_stage, fo_type,
       COALESCE(fo_price_act, fo_price_low) AS anchor_price,
       CASE WHEN fo_price_act IS NOT NULL THEN 'act' WHEN fo_price_low IS NOT NULL THEN 'plan_low' END AS anchor_kind,
       pricing_base_dt, fo_price_ratio, fo_investor
FROM seasoned_offering
WHERE code = ANY(%(codes)s) AND ann_date <= %(d)s AND ann_date >= %(d)s::date - INTERVAL '540 days'
  AND (cur_stage IS NULL OR cur_stage <> '终止')
ORDER BY code, ann_date DESC
"""

#: W5(拍板 7 · DEC-247 · 2026-09-26)· tushare 筹码分位成本最新行(卡面另起一句:5/50/95 分位价位 + 现价 / 95 分位)
#:    🔴 2026-11-06 筹码换源后与 Q7 `_SQL_CHIP` 读同一张表 ⇒ 只取分位价位,获利盘 / 宽只在 Q7 那句印一次
_SQL_CHIP_TS = f"""
SELECT DISTINCT ON (code) code, trade_date AS chip_ts_date, cost_5pct, cost_50pct, cost_95pct
FROM chip_cost_tushare_daily
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s::date - {CHIP_READ_LOOKBACK_DAYS}
ORDER BY code, trade_date DESC
"""

#: 可选输入 → 依赖的表(表未建 ⇒ 该输入类整体跳过,不让 `fetch_pack_inputs` 整包炸掉;测试库 / 迁移未跑时如实缺位)
_OPTIONAL_INPUT_TABLES: dict[str, str] = {
    "chip_ts": "chip_cost_tushare_daily",  # W5
    "tech": "tech_factor_daily",  # W7
    "flow_dc": "capital_flow_dc_daily",
    "flow_l2": "moneyflow_l2_daily",  # W3-1
    "tdx": "tdx_stock_daily",  # W3-3
    "exch_alert": "exchange_alert_daily",  # W3-2
    "seasoned": "seasoned_offering",  # W3-8
    "game_state": "stock_game_state_daily",  # DEC-261 批 3 后半 · 博弈状态行(≤ 数据日 5 天内最近一行)
    "hot_em": "hot_rank_em_daily",  # DEC-287 F-3 · W2-5 · 东财人气(迁移 0307 未批 ⇒ 表不在 ⇒ 跳过该输入类 · 不毁包)
}


def _table_exists(conn: Any, table: str) -> bool:
    """`to_regclass` 探表(与 `evidence_pack_render` / `opportunity_audit_job` 同款)· 探不到按「未建」."""
    try:
        row = conn.execute("SELECT to_regclass(%s) AS t", (f"public.{table}",)).fetchone()
        return bool(row and (row["t"] if isinstance(row, dict) else row[0]))
    except Exception as e:  # noqa: BLE001 · 探针自己挂 ⇒ 当未建(少一个可选输入,不炸整包)
        logger.warning(
            f"evidence_pack · 探表 {table} 失败 ⇒ 当未建,依赖它的可选输入整类跳过 · "
            f"{type(e).__name__}: {e!s:.100}"
        )
        return False


_PER_CODE_SINGLE: dict[str, str] = {
    "price": _SQL_PRICE,
    "basic": _SQL_BASIC,
    "flow": _SQL_FLOW,
    "flow_dc": _SQL_FLOW_DC,  # W2 · 东财口径当日行(独立量 · 只在 iFinD 当日缺 / 旧时上卡面)
    "tdx": _SQL_TDX,  # W3-3 · 通达信 D0 读数(内外盘比 / 攻击波分位 · 只印)
    "exch_alert": _SQL_EXCH_ALERT,  # W3-2 · 交易所异动 / 重点监控(只印 · 红旗 advisory 同尺)
    "seasoned": _SQL_SEASONED,  # W3-8 · 定增价锚(只印)
    "chip_ts": _SQL_CHIP_TS,  # W5 · 筹码分位价位最新行(只印 · 另起一句 · 与 chip 同表)
    "tech": SQL_TECH_PR,  # W7 · 三因子当日截面分位(只印 · 红旗 / 预裁同一把尺)
    "margin": _SQL_MARGIN,
    "block": _SQL_BLOCK,
    "disposal": _SQL_DISPOSAL,  # ⭐ 阶段4 事实层:内部人减持 + 股东减持 90d(链A 缺的另两个信号)
    "accumulation": _SQL_ACCUMULATION,  # ⭐ H-1 承接侧对称:增持 + 回购 90d(2026-08-21)
    "lhb": _SQL_LHB_AGG,
    "chip": _SQL_CHIP,
    "holders": _SQL_HOLDERS,
    "hot": _SQL_HOT,
    "hot_em": _SQL_HOT_EM,  # DEC-287 F-3 · 东财人气(与同花顺 hot 并排印 · 拥挤读数 · 不定段)
    "concept": _SQL_CONCEPT,
    "fwd": _SQL_FWD,  # ⭐ #275 · 前瞻估值改机械算(原从 dossier.dims 捡 · v6 后结构上永久空)
    "sys_eps": _SQL_SYS_EPS,  # ⭐ DEC-144 票级接全(2026-09-18)· 系统自测 EPS(只上卡面双栏 · 永不进 RR)
    "repeat_bet": _SQL_REPEAT_BET,  # ⭐ #275 另一半 · 重复下注诊断改机械算(原 dims.D14)
    "sw": _SQL_SW,
    "pledge": _SQL_PLEDGE,
    "survey": _SQL_SURVEY,
    "pool": _SQL_POOL,
    "footprint": _SQL_FOOTPRINT,
    "limit": _SQL_LIMIT,
    "auction": _SQL_AUCTION,
    "persona": _SQL_PERSONA,
    "stock": _SQL_NAMES,
    # DEC-177 · 日内节律(慢变量 · 机械层预算好摆桌,不让 LLM 去调工具搬)
    "rhythm": _SQL_INTRADAY_RHYTHM,
    # DEC-178 · AH 溢价(仅 AH 两地上市票有值 · 恒空是正常的)
    "ah": _SQL_AH_PREMIUM,
    # DEC-213 §1.4 / PLAN 4.10 · 出场质量(仅持仓票有值 · 恒空是正常的)
    "exit_quality": _SQL_EXIT_QUALITY,
    # `#242` · 下一期预约披露日 + 预告风险线(报告期切换前预约日未出是正常的)
    "earnings_next": _SQL_EARNINGS_NEXT,
    # DEC-261 批 3 后半 · 博弈状态行(F1 读方「深页」· 文案单一出处 `game_state_lines.game_deep_line`)
    "game_state": _SQL_GAME_STATE,
}

# 多行/票查询(key → SQL)· 结果按 code append 到 ctx[code][key] list
_PER_CODE_MULTI: dict[str, str] = {
    "flow_l2": _SQL_FLOW_L2,  # W3-1 · L2 四档毛额近 30 天(DESC · 对倒比 / 派发连续日)
    "lhb_seats": _SQL_LHB_SEATS,
    "hot_money": _SQL_HOT_MONEY,
    "hm_round_trip": _SQL_HM_ROUND_TRIP,  # DEC-273 L2 · 游资双向(只印)
    "cal_earnings": _SQL_CAL_EARNINGS,
    "cal_unlock": _SQL_CAL_UNLOCK,
    "cal_dividend": _SQL_CAL_DIVIDEND,
    "decisions": _SQL_DECISIONS,
    "reflections": _SQL_REFLECTIONS,
    # DEC-178 · 一致预期上修事件(资金流的正交第二维 → seg2)
    "consensus_rc": _SQL_CONSENSUS_RC,
    # DEC-178 · 前十大流通股东最新一期(私募/机构真持仓 → seg3)
    "top10_float": _SQL_TOP10_FLOAT,
}


def _pick_phase(rows: list[dict[str, Any]], data_date: date_type) -> dict[str, Any] | None:
    """情绪相位三态(DEC-168):当日 verified → 当日 intraday → 最新旧行标 stale → None"""
    if not rows:
        return None
    for slot in ("verified", "intraday"):
        for r in rows:
            if r.get("date") == data_date and r.get("slot") == slot:
                return {
                    "phase": r.get("phase"),
                    "slot": slot,
                    "date": r.get("date"),
                    "stale": False,
                }
    r0 = rows[0]
    return {"phase": r0.get("phase"), "slot": r0.get("slot"), "date": r0.get("date"), "stale": True}


def pack_input_params(codes: list[str], data_date: date_type) -> dict[str, Any]:
    """`fetch_pack_inputs` 里每票 SQL 共用的参数字典(单一出处 · 守卫测试对着它核占位符)。

    🔴 2026-09-18 20:08 证据包硬崩 `query parameter missing: min_fresh`:ISSUE-0903M 当天下午给
    `consensus_forward.SQL_FORWARD_EPS` 加了 `%(min_fresh)s`(新鲜度筛),而本函数的参数字典没跟
    ⇒ 整包不产、夜链就绪面卡死。SQL 住在别的模块、参数住在这里 —— 两边任何一边加占位符,
    `tests/unit/fetch/test_evidence_pack.py::test_pack_input_sql_placeholders_covered` 都会先红。
    `min_fresh` 生产一律 `FRESH_MIN_ORGS`(`consensus_forward.forward_eps` 的默认值同源)。
    """
    # `lo5` = 「缺退 T-1..T-5」的回看下沿(🔴 2026-10-09 长假普查 A8:原 `d − 5 自然日` 在国庆后首日退不到 09-30 ⇒
    #   五主体标签 / 博弈行在 20:08 包里缺位而不是标陈旧 · `lookback_floor` 平常周与原口径相同)
    from src.calendar.trade_calendar import lookback_floor

    return {
        "codes": list(codes),
        "d": data_date,
        # 2026-10-31 · 公告 / 披露窗上界:数据日的**下一交易日**(盘后公告 `ann_date` 记次一自然日,窗不能止于数据日)
        "d_next": next_trading_day_for_window(data_date),
        "min_fresh": int(FRESH_MIN_ORGS),
        "lo5": lookback_floor(data_date, 5),
    }


def next_trading_day_for_window(d: date_type) -> date_type:
    """数据日 `d` 的下一个交易日(取窗用)· 日历读不出 ⇒ 退周历近似(跳过周六日 · 不认节假日)· 纯读.

    周五数据日 ⇒ 下周一(窗盖住周六 / 周日 / 周一盘前);国庆 / 春节前最后一日 ⇒ 节后首个交易日。
    日历不可用时的近似只会比真窗**窄**在节假日(窗止于节中某个工作日),不会比修前(止于数据日)更窄。
    """
    from src.core.time_utils import trading_day_or_none

    cur = d
    for _ in range(40):
        cur += timedelta(days=1)
        verdict = trading_day_or_none(cur)
        if verdict is None:
            break
        if verdict:
            return cur
    cur = d + timedelta(days=1)
    while cur.weekday() >= 5:
        cur += timedelta(days=1)
    return cur


#: 最近上榜日那一天算数的是哪张榜(印在净买合计后面 · 读方知道这个数是什么)
LHB_LAST_WINDOW_NOTE = "三日累计榜 · 覆盖期唯一记录"
LHB_LAST_UNCOUNTED_NOTE = "三日累计榜 · 覆盖期已由单日榜算过 · 不计"


def _apply_counted_lhb(conn: Any, ctx: dict[str, dict[str, Any]], data_date: date_type) -> None:
    """Q6a 最近上榜日净买合计 · Q6b 最近上榜日席位 ⇒ 只认算数的榜(就地改 ctx · 台账 #1250 ①).

    哪几张榜算数只经 `lhb_pg.load_counted_lhb` / `counted_lhb_rows`(与博弈表 · 一致看多同一判法);读失败 ⇒ 这两格整格不印
    (净买合计 None · 席位列空 · warning)—— 不退回「各榜相加」的旧数。
    """
    from src.db.lhb_pg import counted_lhb_rows, load_counted_lhb

    codes = sorted(c for c, x in ctx.items() if x.get("lhb") or x.get("lhb_seats"))
    if not codes:
        return
    try:
        keys, days = load_counted_lhb(conn, codes, data_date - timedelta(days=30), data_date)
        lo = days[0] if days else data_date - timedelta(days=30)
        rows = [
            dict(r)
            for r in conn.execute(
                _SQL_LHB_LIST_ROWS, {"codes": codes, "lo": lo, "d": data_date}
            ).fetchall()
        ]
    except Exception as e:  # noqa: BLE001 · 只少这两格 · 不拖垮建包
        logger.warning(
            f"evidence_pack · 龙虎榜算数判定读取失败 ⇒ 最近上榜日净买 / 席位两格不印 · {type(e).__name__}: {e!s:.120}"
        )
        for c in codes:
            if ctx[c].get("lhb"):
                ctx[c]["lhb"]["last_net"] = None
            ctx[c].pop("lhb_seats", None)
        return
    by_code: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_code.setdefault(str(r["code"]), []).append(r)
    for c in codes:
        lh = ctx[c].get("lhb")
        if lh:
            last = lh.get("last_date")
            kept = [
                r
                for r in counted_lhb_rows(by_code.get(c, []), days, as_of=data_date, keys=keys)[0]
                if r["trade_date"] == last
            ]
            nets = [v for v in (_f(r.get("net_amount")) for r in kept) if v is not None]
            lh["last_net"] = sum(nets) if nets else None
            if not kept and any(r["trade_date"] == last for r in by_code.get(c, [])):
                lh["last_net_note"] = LHB_LAST_UNCOUNTED_NOTE
            elif kept and all(is_three_day_reason(r.get("reason")) for r in kept):
                lh["last_net_note"] = LHB_LAST_WINDOW_NOTE
        if ctx[c].get("lhb_seats"):
            ctx[c]["lhb_seats"] = counted_lhb_rows(
                ctx[c]["lhb_seats"], days, as_of=data_date, keys=keys
            )[0]


#: Q6c 游资派系行的金额状态(`amount_note`):派系表有、龙虎榜明细没有那一席 · 这一席只在不算数的榜上
HM_AMOUNT_GAP = "gap"
HM_AMOUNT_UNCOUNTED = "uncounted"
_SQL_HM_INST = """
SELECT code, trade_date, exalter, side, buy, sell, net_buy, reason FROM lhb_inst
WHERE code = ANY(%(codes)s) AND trade_date BETWEEN %(lo)s AND %(d)s
"""


def _apply_faction_amounts(conn: Any, ctx: dict[str, dict[str, Any]], data_date: date_type) -> None:
    """Q6c 游资派系行 ⇒ 金额取龙虎榜明细算数行(就地改 ctx · 台账 #1250 第三轮 · 派系表只认人).

    判法单一出处 `lhb_pg.faction_seat_amounts`;每行补 `net_amount`(算数行的净额 · 取不到 = None)与 `amount_note`
    (`gap` = 派系表有、明细没有 · `uncounted` = 只在不算数的榜上)。读失败 ⇒ 全部金额 None + `gap`(不退回派系表金额)。
    """
    from src.db.lhb_pg import faction_seat_amounts, lhb_trade_days

    codes = sorted(c for c, x in ctx.items() if x.get("hot_money"))
    if not codes:
        return
    try:
        first = min(r["trade_date"] for c in codes for r in ctx[c]["hot_money"])
        days = lhb_trade_days(conn, first, data_date)
        inst = [
            dict(r)
            for r in conn.execute(
                _SQL_HM_INST, {"codes": codes, "lo": days[0] if days else first, "d": data_date}
            ).fetchall()
        ]
    except Exception as e:  # noqa: BLE001 · 只少金额这一格 · 不拖垮建包
        logger.warning(
            f"evidence_pack · 游资派系金额(龙虎榜明细)读取失败 ⇒ 派系金额不印 · {type(e).__name__}: {e!s:.120}"
        )
        for c in codes:
            for r in ctx[c]["hot_money"]:
                r["net_amount"], r["amount_note"] = None, HM_AMOUNT_GAP
        return
    by: dict[str, list[dict[str, Any]]] = {}
    for r in inst:
        by.setdefault(str(r["code"]), []).append(r)
    for c in codes:
        rows = ctx[c]["hot_money"]
        amt, gaps = faction_seat_amounts(rows, by.get(c, []), days, as_of=data_date)
        for r in rows:
            k = (c, r["trade_date"], str(r.get("seat") or ""))
            a = amt.get(k)
            r["net_amount"] = a["net"] if a else None
            r["amount_note"] = (
                HM_AMOUNT_GAP if k in gaps else (HM_AMOUNT_UNCOUNTED if a is None else None)
            )


def fetch_pack_inputs(
    conn: Any, codes: list[str], data_date: date_type
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """七段全部输入批量预取(每表一次 WHERE code=ANY + 窗口函数 · 禁逐票查)。

    返回 (ctx_by_code, gctx)。60d 分位(资金/换手/两融)/365d 分位(估值)/250d(筹码宽度)
    已在 SQL 窗口内算好;gctx 装全局行(regime/fuse/phase/seat_tags · 胜率桶 2026-10-07 DEC-272 撤出判断材料)。
    """
    ctx: dict[str, dict[str, Any]] = {c: {} for c in codes}
    params: dict[str, Any] = pack_input_params(codes, data_date)

    # W2:可选输入的表未建 ⇒ 跳过该输入类(psycopg 事务内一错全错 · 先探表再查 · 与主线页同款)
    skip_keys = {k for k, t in _OPTIONAL_INPUT_TABLES.items() if not _table_exists(conn, t)}
    for key, sql in _PER_CODE_SINGLE.items():
        if key in skip_keys:
            continue
        for r in conn.execute(sql, params).fetchall():
            row = dict(r)
            code = str(row.get("code") or "")
            if code in ctx:
                ctx[code][key] = row
    for key, sql in _PER_CODE_MULTI.items():
        if key in skip_keys:  # W3:多行输入类也可能依赖可选表(`flow_l2`)
            continue
        for r in conn.execute(sql, params).fetchall():
            row = dict(r)
            code = str(row.get("code") or "")
            if code in ctx:
                ctx[code].setdefault(key, []).append(row)

    # 🔴 台账 #1250 ①:龙虎榜「最近上榜日净买合计」与最近上榜日席位只认算数的榜(`lhb_pg.counted_lhb_rows` · 同一天的买卖额只算一次)
    _apply_counted_lhb(conn, ctx, data_date)
    # 🔴 台账 #1250 第三轮:游资派系(Q6c)派系表只认人 · 金额取龙虎榜明细算数行
    _apply_faction_amounts(conn, ctx, data_date)

    # 公告 · 截断已收进 SQL(每票 rn <= _ANNS_PER_CODE)⇒ 这里不再二次截,
    # 避免「SQL 一个口径 / Python 另一个口径」那种会各自漂的双截断(阶段 0 E)。
    for r in conn.execute(_SQL_ANNS, {**params, "per_code": _ANNS_PER_CODE}).fetchall():
        code = str(r.get("code") or "")
        if code in ctx:
            ctx[code].setdefault("anns", []).append(str(r.get("title") or ""))

    # 点火前安静期吸筹脚印(只印读数 · 2026-10-27 夜用户拍板)· 读失败只少这一格(保存点隔离 · 不拖垮建包)
    try:
        from src.db.pre_ignition_footprint import load_for_codes

        with conn.transaction():
            for code, s in load_for_codes(conn, list(ctx), data_date).items():
                if code in ctx:
                    ctx[code]["pre_ign_fp"] = s.compact()
    except Exception as e:  # noqa: BLE001 · 读数缺 ⇒ 不印,不猜
        logger.warning(f"evidence_pack · 点火前吸筹脚印读数失败 · {type(e).__name__}: {e!s:.120}")

    # 全局行
    fuse_row = conn.execute(_SQL_FUSE, {"d": data_date}).fetchone()
    regime_row = conn.execute(_SQL_REGIME, {"d": data_date}).fetchone()
    phase_rows = [dict(r) for r in conn.execute(_SQL_SENTIMENT, {"d": data_date}).fetchall()]
    seat_rows = [dict(r) for r in conn.execute(_SQL_SEAT_TAGS).fetchall()]
    # ISSUE-0817A · 孤儿观察面(读方随退役宿主死掉 ⇒ 机械层直接摆到裁决庭桌上)
    orphan_watch: dict[str, dict[str, Any]] = {}
    for r in conn.execute(_SQL_ORPHAN_WATCH, {"d": data_date}).fetchall():
        row = dict(r)
        orphan_watch[str(row.get("task_id"))] = {
            "date": str(row.get("date")),
            "codes": row.get("stock_codes") or [],
            "detail": row.get("analysis_layer") or {},
        }
    gctx: dict[str, Any] = {
        "data_date": data_date,
        "fuse": dict(fuse_row) if fuse_row else None,
        "regime": dict(regime_row) if regime_row else None,
        "phase": _pick_phase(phase_rows, data_date),
        "seat_tags": seat_rows,
        # ISSUE-0817A · 读方随退役宿主死掉的两个观察面 —— 摆事实不给指令
        "orphan_watch": orphan_watch,
        # pending_work#274 · 宽基 ETF 份额差(给方向盲的活跃度分位钉方向 · 见 _nt_share_mark)
        "nt_share_delta": _nt_share_delta(conn),
    }
    return ctx, gctx


# ════════════════════ 写库层(同模块 · ON CONFLICT 幂等)════════════════════

_SQL_UPSERT_MANIFEST = """
INSERT INTO evidence_pack_manifest
    (trade_date, status, total, degraded_n, built_at, note, input_coverage)
VALUES (%(trade_date)s, %(status)s, %(total)s, %(degraded_n)s, %(built_at)s, %(note)s,
        %(input_coverage)s)
ON CONFLICT (trade_date) DO UPDATE SET
    status = EXCLUDED.status,
    total = EXCLUDED.total,
    degraded_n = EXCLUDED.degraded_n,
    built_at = EXCLUDED.built_at,
    note = EXCLUDED.note,
    -- DEC-218 D10(0223):RUNNING / FAILED 不带覆盖表时保留上一次 READY 的(读方按 built_at 判新鲜)
    input_coverage = COALESCE(EXCLUDED.input_coverage, evidence_pack_manifest.input_coverage)
"""

# ══ DEC-218 D10 · 输入覆盖表(2026-09-04 · 步 9b)══════════════════════════════════════
#
# 【它治什么】ISSUE-0902B:manifest 只有 `degraded_n` 一个数,超 30% 时包头写一句「超质量闸」,
# **没有任何读方因此改变行为** —— 一个写下来没人消费的闸不是闸。D10 的裁定不是「把闸做真」
# (不停开),而是把「**缺的是哪类数据、影响哪几只**」摆到桌上:研判场与庭终稿首屏必须引用它,
# 庭终稿必须写一句「本晚哪类数据缺、影响哪几只」;degraded 超 30% 时段头醒目标注并进 18:20 日报。
#
# 【口径】按输入类 = `_PER_CODE_SINGLE` ∪ `_PER_CODE_MULTI` 的键(与取数注册表同源 · 加一个源自动纳入);
#   两个分母:包宇宙(整个证据包取数的票面 · 不是 D6 候选面)与 key_stocks(active 方向点名的票 ∩ 宇宙);
#   `latest_date` = 该输入类各票行里能认出的日期字段的最大值(只为「多新」,不为「谁缺」);
#   `missing_ks` = key_stocks 里缺该输入的票(≤8 只印,其余计数)—— 研究点名的票缺数据才是庭要知道的。
#: 行里认得出的日期键(按顺序取第一个非空)
#: 🔴 2026-11-23(W1b):与读口窗口回报那份并成一份 `src/mcp_shared/date_keys.ROW_DATE_KEYS`(顺序与为什么见那里 ·
#:   原 17 键相对顺序不变;新补的键排在后面 ⇒ 原来认不出日期的输入类 latest_date 从空变成认得出)
_COVERAGE_DATE_KEYS: tuple[str, ...] = ROW_DATE_KEYS
_COVERAGE_MISSING_KS_SHOW = 8


def _row_date(row: Any) -> Any:
    if isinstance(row, dict):
        for k in _COVERAGE_DATE_KEYS:
            v = row.get(k)
            if v is not None:
                return v
    return None


#: 日历类输入(DEC-238 ⑤ · 2026-09-24):它们的 0% 可能是「窗内无事件」而不是「源缺」,覆盖表要分开印
CALENDAR_INPUTS: tuple[str, ...] = ("cal_earnings", "cal_unlock", "cal_dividend")


def _next_quarter_end(today: date_type) -> date_type:
    for m, d in ((3, 31), (6, 30), (9, 30), (12, 31)):
        end = date_type(today.year, m, d)
        if end >= today:
            return end
    return date_type(today.year + 1, 3, 31)


def calendar_nature_state(conn: Any, today: date_type) -> dict[str, dict[str, Any]]:
    """日历类输入的**性质**事实(IO · 只读):财报预约表下一期发没发(`disclosure_date` 有无该 end_date 行)."""
    nq = _next_quarter_end(today)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT count(*) AS n FROM disclosure_date WHERE end_date = %s", (nq,))
        n = int((cur.fetchone() or {}).get("n") or 0)
    return {"cal_earnings": {"next_period": nq.isoformat(), "next_period_published": n > 0}}


def calendar_nature(
    key: str, present_n: int, state: dict[str, dict[str, Any]] | None
) -> str | None:
    """日历类输入 0% 的性质(纯函数 · DEC-238 ⑤):有事件 / 窗内无事件 / 季节性未发布;非日历类返 None."""
    if key not in CALENDAR_INPUTS:
        return None
    if present_n > 0:
        return "有事件"
    st = (state or {}).get(key) or {}
    if key == "cal_earnings" and st.get("next_period_published") is False:
        np_ = str(st.get("next_period") or "下一期")
        return f"季节性 · {np_} 期预约表未发布(交易所报告期过后约 1 周发)· 不算 degraded"
    return "窗内无事件(≠ 源缺 · 不算 degraded)"


def build_input_coverage(
    ctx_by_code: dict[str, dict[str, Any]],
    codes: list[str],
    key_stock_codes: set[str],
    *,
    total: int | None = None,
    degraded_n: int | None = None,
    calendar_state: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """输入覆盖表(纯函数 · 单测钉判据)· 返可直接落 JSONB 的 dict.

    `calendar_state`(DEC-238 ⑤):日历类输入的性质事实(`calendar_nature_state` 现查),没有也能建表(性质列印「—」)。
    """
    keys = list(_PER_CODE_SINGLE) + list(_PER_CODE_MULTI)
    ks = [c for c in codes if c in key_stock_codes]
    inputs: dict[str, dict[str, Any]] = {}
    for key in keys:
        present = [c for c in codes if ctx_by_code.get(c, {}).get(key)]
        present_ks = [c for c in ks if ctx_by_code.get(c, {}).get(key)]
        latest = None
        for c in present:
            v = ctx_by_code[c][key]
            d = _row_date(v[0]) if isinstance(v, list) and v else _row_date(v)
            if d is not None and (latest is None or str(d) > str(latest)):
                latest = d
        missing_ks = [c for c in ks if c not in set(present_ks)]
        inputs[key] = {
            "present_n": len(present),
            "total_n": len(codes),
            "ks_present_n": len(present_ks),
            "ks_total_n": len(ks),
            "latest_date": (
                latest.isoformat()
                if latest is not None and hasattr(latest, "isoformat")
                else (str(latest) if latest is not None else None)
            ),
            "missing_ks": missing_ks[:_COVERAGE_MISSING_KS_SHOW],
            "missing_ks_n": len(missing_ks),
            "nature": calendar_nature(key, len(present), calendar_state),
        }
    tot = total if total is not None else len(codes)
    deg = degraded_n if degraded_n is not None else 0
    return {
        "inputs": inputs,
        "total": tot,
        "degraded_n": deg,
        "degraded_pct": (deg / tot) if tot else None,
        "over_gate": bool(tot and (deg / tot) > QUALITY_GATE_DEGRADED_PCT),
        "key_stocks_n": len(ks),
        "codes_n": len(codes),
    }


def render_input_coverage(cov: dict[str, Any] | None) -> list[str]:
    """包头「输入覆盖表」(markdown · 复用给 09:55 / 13:55 盘中就绪包 · 空也印一行)."""
    if not cov:
        return ["## 输入覆盖表", "- —(manifest 无覆盖表:build 早于 0223 / 未跑 · 如实缺位)"]
    head = (
        # 「包宇宙」= 整个证据包取数的票面(A4 `#576` ④):它不是 D6 候选面(研判场建议 ∪ 点火榜 ∪ 簇上桌),
        # 原标签「候选面」与 F0 表头的候选面同字不同量
        f"## 输入覆盖表(DEC-218 D10 · {LABEL_PACK_UNIVERSE} {cov.get('codes_n')} 只 · key_stocks {cov.get('key_stocks_n')} 只 · "
        f"degraded {cov.get('degraded_n')}/{cov.get('total')}"
    )
    pct = cov.get("degraded_pct")
    if pct is not None:
        head += f" = {pct:.0%}"
    head += ")"
    lines = [head]
    if cov.get("over_gate"):
        lines.append(
            f"- 🔴🔴 **degraded 超 {QUALITY_GATE_DEGRADED_PCT:.0%} 线** —— **不停开**,但研判场与庭终稿首屏必须引用本表,"
            "庭终稿必须写一句「本晚哪类数据缺、影响哪几只」;本条同时进 18:20 运维日报。"
        )
    lines.append(
        f"| 输入类 | {LABEL_PACK_UNIVERSE}覆盖 | key_stocks 覆盖 | 最新日期 | 缺的 key_stocks | 性质 |"
    )
    lines.append("|---|---|---|---|---|---|")
    for key, v in (cov.get("inputs") or {}).items():
        tn, pn = int(v.get("total_n") or 0), int(v.get("present_n") or 0)
        kt, kp = int(v.get("ks_total_n") or 0), int(v.get("ks_present_n") or 0)
        miss = list(v.get("missing_ks") or [])
        mn = int(v.get("missing_ks_n") or 0)
        miss_txt = ",".join(miss) + (f" …共{mn}" if mn > len(miss) else "") if miss else "—"
        _c1 = f"{pn}/{tn}" + (f"({pn / tn:.0%})" if tn else "")
        _c2 = f"{kp}/{kt}" + (f"({kp / kt:.0%})" if kt else "")
        lines.append(
            f"| {key} | {_c1} | {_c2} | {v.get('latest_date') or '—'} | {miss_txt} | {v.get('nature') or '—'} |"
        )
    lines.append(
        f"- 读法:{LABEL_PACK_UNIVERSE}覆盖低 = 该输入类本晚整体缺;key_stocks 覆盖低 = **研究点名的票缺数据**(庭要逐只知道);"
        "最新日期落后于包日 = 滞后。**这是读数不是闸**:缺什么就在终稿里写什么,不因此不裁。"
        "🗓️ **日历类(cal_*)0% 先看「性质」列**(DEC-238 ⑤):「窗内无事件」「季节性 · 预约表未发布」都不是缺数据、"
        "不算 degraded、不写「物理不可用」;只有「源缺」才是缺。"
    )
    return lines


_SQL_UPSERT_PACK = """
INSERT INTO evidence_pack_daily
    (trade_date, code, pack, pack_ver, rendered_md, persona, coverage, fuse_state, created_at)
VALUES (%(trade_date)s, %(code)s, %(pack)s, %(pack_ver)s, %(rendered_md)s,
        %(persona)s, %(coverage)s, %(fuse_state)s, NOW())
ON CONFLICT (trade_date, code) DO UPDATE SET
    pack = EXCLUDED.pack,
    pack_ver = EXCLUDED.pack_ver,
    rendered_md = EXCLUDED.rendered_md,
    persona = EXCLUDED.persona,
    coverage = EXCLUDED.coverage,
    fuse_state = EXCLUDED.fuse_state,
    created_at = NOW()
"""

_SQL_MANIFEST_STATUS = "SELECT status FROM evidence_pack_manifest WHERE trade_date = %(d)s"


def upsert_manifest(
    conn: Any,
    trade_date: date_type,
    status: str,
    *,
    total: int | None = None,
    degraded_n: int | None = None,
    built_at: datetime | None = None,
    note: str | None = None,
    input_coverage: dict[str, Any] | None = None,
) -> None:
    """manifest 状态机 upsert(RUNNING → READY / FAILED · R1 P1-6 静默半坏治理)

    `input_coverage`(DEC-218 D10 · 0223):READY 时带覆盖表;不带 = 保留库里上一次的(SQL 侧 COALESCE)。
    """
    if status not in ("RUNNING", "READY", "FAILED"):
        raise ValueError(f"manifest status 非法: {status!r}")
    conn.execute(
        _SQL_UPSERT_MANIFEST,
        {
            "trade_date": trade_date,
            "status": status,
            "total": total,
            "degraded_n": degraded_n,
            "built_at": built_at,
            "note": note,
            "input_coverage": _jsonb(input_coverage) if input_coverage is not None else None,
        },
    )


def read_manifest_status(conn: Any, trade_date: date_type) -> str | None:
    """当日 manifest 状态(无行 → None)· retry watchdog 判据"""
    row = conn.execute(_SQL_MANIFEST_STATUS, {"d": trade_date}).fetchone()
    return str(row["status"]) if row else None


def upsert_packs(conn: Any, trade_date: date_type, packs: list[dict[str, Any]]) -> int:
    """逐票 upsert evidence_pack_daily(同日重跑幂等)· 返写入行数"""
    written = 0
    for p in packs:
        conn.execute(
            _SQL_UPSERT_PACK,
            {
                "trade_date": trade_date,
                "code": p["code"],
                "pack": _jsonb(p["pack"]),
                "pack_ver": PACK_VER,
                "rendered_md": p["rendered_md"],
                "persona": _jsonb(p["persona"]) if p.get("persona") is not None else None,
                "coverage": _jsonb(p["coverage"]),
                "fuse_state": p.get("fuse_state"),
            },
        )
        written += 1
    return written


# ════════════════════ 主流程 + retry ════════════════════


def _augment_universe(
    conn: Any,
    universe: list[dict[str, Any]],
    extra_codes: list[str],
    *,
    why: str = "第二遍宇宙并入当日 shortlist",
) -> list[dict[str, Any]]:
    """把 `extra_codes` 里宇宙没有的票补进来(PLAN 1.17 · L1 F-06)。

    🔴 **刻意不受 `UNIVERSE_HARD_CAP` 约束**:这些票是**今晚真的会上庭桌**的行
    (当日 `shortlist_daily`),而 cap 的作用是给「可能有用」的池排队。
    让 cap 把已经上桌的票挡在包外,等于让庭看一行没有任何数字的票 ——
    08-31 实测 F0 277 行里 156 行 `📄缺`,主体正是点火席 157 行,而第二遍重建
    在 200 硬顶下只多产了 **1 包**(DEC-208 ②「重建补新票」在结构上补不进来)。
    同一条路也并「同庭日已落包行」(`_prior_pack_codes` · 理由见 `run_evidence_pack`)。
    """
    have = {str(u.get("code") or "") for u in universe}
    missing = [c for c in dict.fromkeys(extra_codes) if c and c not in have]
    if not missing:
        return universe
    with conn.execute(
        "SELECT code, name, list_date FROM stocks WHERE code = ANY(%(codes)s)",
        {"codes": missing},
    ) as cur:
        meta = {str(r["code"]): r for r in cur.fetchall()}
    logger.info(f"evidence_pack · {why} 新增 {len(missing)} 只(不受硬顶)")
    return [
        *universe,
        *(
            {
                "code": c,
                "name": (meta.get(c) or {}).get("name"),
                "list_date": (meta.get(c) or {}).get("list_date"),
            }
            for c in missing
        ),
    ]


_SQL_PRIOR_PACK_CODES = "SELECT code FROM evidence_pack_daily WHERE trade_date = %(d)s"


def _prior_pack_codes(conn: Any, t: date_type) -> list[str]:
    """本庭日表里已落包的票(按 code 排序)· 供 `run_evidence_pack` 并进宇宙,保证一次完整建包不留前一班的旧行."""
    with conn.execute(_SQL_PRIOR_PACK_CODES, {"d": t}) as cur:
        return sorted({str(r["code"]) for r in cur.fetchall() if r["code"]})


def _after_ready_chain(
    t: date_type, *, first_edition: bool = False
) -> tuple[str | None, str | None]:
    """READY 之后的三步:渲染(落 shortlist)→ 新簇线索(读 shortlist)→ 二次重渲(簇页进包)· 返 (渲染错因, 簇线索错因).

    🔴 为什么把 `ignition_cluster_leads` 链进建包而不是只靠 20:12 那班(`#709` ② · 2026-09-21):
    ① 20:12 的班只跑一次:09-18 20:08 建包崩了、20:19 手动重建,20:12 那班读到「无 shortlist 行,跳过」⇒
       当晚簇页零行,而 20:15 重渲已过 ⇒ 庭与 ICR 都看不到「方向外机械点火簇」;
    ② 周日 20:08 建包(`evidence_pack_build_offday` · 原名 `_sunday`)没有对应的 20:15 重渲班(那班 mon-fri)⇒ 周日的簇页
       **结构上永远零行**(09-20 实测);
    ③ `run_evidence_pack_retry` / 手动重建同型。
    ⇒ 谁建包谁负责把簇页带上:渲染 → 簇线索 → 再渲一次。20:12 那班保留作兜底(幂等 upsert · 已有则重算同值)。
    每一步失败只记错因不打翻 READY(与原渲染失败的降级语义一致)。
    """
    render_note: str | None = None
    leads_note: str | None = None
    try:
        from src.fetch.evidence_pack_render import render_pack_file

        render_pack_file(t, first_edition=first_edition)
    except Exception as re:  # noqa: BLE001 · 渲染失败降级不阻断 READY
        render_note = f"{type(re).__name__}: {re}"[:200]
        logger.error(f"evidence_pack · 渲染文件失败(包本体 READY 不受影响): {render_note}")
        return render_note, "skipped_render_failed"
    try:
        from src.fetch.ignition_cluster_leads import run_ignition_cluster_leads

        leads = run_ignition_cluster_leads(t)
        if leads.get("skipped"):
            leads_note = f"skipped_{leads['skipped']}"
        else:
            render_pack_file(
                t, first_edition=first_edition
            )  # 簇页写进包(20:12 / 20:15 两班的语义收进建包)
    except Exception as le:  # noqa: BLE001 · 簇线索失败不打翻 READY,如实带出
        leads_note = f"{type(le).__name__}: {le}"[:200]
        logger.error(f"evidence_pack · 新簇线索链失败(包本体 READY 不受影响): {leads_note}")
    return render_note, leads_note


def run_evidence_pack(
    trade_date: date_type | None = None, *, extra_codes: list[str] | None = None
) -> dict[str, Any]:
    """证据包主流程:manifest RUNNING → 宇宙 → 批量预取 → 七段组装 → 逐票 upsert → READY。

    任何异常 → manifest FAILED + raise(registry 记 job_fail);
    degraded_n/total>30% → 结果带 quality_gate_warn(不推卡 · registry 告警链兜)。

    `extra_codes`:并入宇宙的额外票(第二遍重建传当日 `shortlist_daily` 全量 ·
    见 `_augment_universe`)。默认 None = 只走 `select_persona_universe`(20:08 那一遍不变)。
    """
    t = trade_date or today_cn()
    with db_session() as conn:
        upsert_manifest(conn, t, "RUNNING")
    # 🔴 同庭日已落包的票并进本班宇宙(2026-09-28 · 周日深研重跑后补包碰出 · 与 DEC-254 §9 预裁下桌行同一族):
    #    表按 (trade_date, code) upsert、不删行 ⇒ 前一班宇宙里有、本班宇宙里没有的票,会带着**前一班的方向页 / 段位**
    #    留在本庭日表里;渲染器按 code 取包(`evidence_pack_render._SQL_PACKS` 读当日全部行)⇒ 这只票若在 F0 上,
    #    庭 / 研判场**静默读到旧包**(读不到会报错,读到旧的不会 · 铁律 43.1)。实测 09-28 00:09 重建:
    #    深研 23:04 改写方向图后宇宙换掉 39 只,旧行 39 行留在表里,其中 3 只在当晚 F0 上(600354 · 002212 · 300776)。
    #    治法 = 一次完整建包把本庭日表里每一行都重写一遍(只增不删:行情照新、方向页照新;正常 20:08 第一遍表里无行 ⇒ 空操作)。
    prior_codes: list[str] = []
    try:
        with db_session() as conn:
            prior_codes = _prior_pack_codes(conn, t)
    except Exception as e:  # noqa: BLE001 · 读不到旧行只少一层合并(本班宇宙照建),但必须看得见
        logger.warning(
            f"evidence_pack · 同庭日已落包行读取失败(旧行可能留旧方向页)· {type(e).__name__}: {e!s:.120}"
        )
    try:
        with db_session() as conn:
            universe = select_persona_universe(conn)
            if extra_codes:
                universe = _augment_universe(conn, universe, extra_codes)
            if prior_codes:
                universe = _augment_universe(conn, universe, prior_codes, why="同庭日已落包行并入")
            if not universe:
                with db_session() as conn2:
                    upsert_manifest(
                        conn2,
                        t,
                        "READY",
                        total=0,
                        degraded_n=0,
                        built_at=now_cn(),
                        note="宇宙为空(持仓/池/法庭名单全空)",
                    )
                logger.warning("evidence_pack · 宇宙为空 · manifest READY total=0")
                return {
                    # PLAN 1.17:两条返回分支都带 `status` —— 消费方 `night_chain_jobs`
                    # 读的就是这个键,它此前**两条分支都没有** ⇒ 回执里 rebuild_status 恒 null
                    # (「只有 empty_universe 才不带 status」的前提根本不成立)。
                    "status": "READY",
                    "trade_date": t.isoformat(),
                    "total": 0,
                    "written": 0,
                    "empty_universe": True,
                }
            codes = [str(u.get("code") or "") for u in universe if u.get("code")]
            data_date, degrade_note = _detect_data_date(conn, t)
            ctx_by_code, gctx = fetch_pack_inputs(conn, codes, data_date)
            # DEC-218 D10 · 输入覆盖表的第二个分母 = active 方向点名的票
            key_stock_codes: set[str] = set()
            try:
                key_stock_codes = {
                    str(r["code"])
                    for r in conn.execute(
                        "SELECT DISTINCT ks->>'code' AS code FROM active_directions, "
                        "jsonb_array_elements(COALESCE(key_stocks,'[]'::jsonb)) ks "
                        "WHERE status='active' AND COALESCE(ks->>'code','') <> ''"
                    ).fetchall()
                }
            except Exception as e:  # noqa: BLE001 · 分母取不到只少一列(覆盖表照出)
                logger.warning(f"evidence_pack · key_stocks 分母读取失败 · {type(e).__name__}: {e}")
        gctx["trade_date"] = t

        packs: list[dict[str, Any]] = []
        skipped: list[str] = []
        for code in codes:
            built = build_pack(code, ctx_by_code.get(code, {}), gctx)
            if built is None:
                skipped.append(code)  # 无价=无包(design_D §1.1)
            else:
                packs.append(built)
        total = len(packs)
        degraded_n = sum(1 for p in packs if p["degraded"])

        note_parts: list[str] = []
        if degrade_note:
            note_parts.append(degrade_note)
        if _USING_UNIVERSE_PLACEHOLDER:
            note_parts.append("宇宙=批1占位(chip_persona 未就绪)")
        if skipped:
            note_parts.append(f"无行情 skip {len(skipped)} 只")
        quality_warn = total > 0 and (degraded_n / total) > QUALITY_GATE_DEGRADED_PCT
        if quality_warn:
            note_parts.append(
                f"降级 {degraded_n}/{total} 超 {QUALITY_GATE_DEGRADED_PCT:.0%} 质量闸"
            )

        # DEC-238 ⑤ · 日历类性质事实(读失败只 warning · 覆盖表性质列印「—」)
        _cal_state: dict[str, dict[str, Any]] | None = None
        try:
            with db_session() as _c:
                _cal_state = calendar_nature_state(_c, t)
        except Exception as _e:  # noqa: BLE001
            logger.warning(
                f"evidence_pack · 日历性质读取失败(性质列留空)· {type(_e).__name__}: {_e!s:.120}"
            )
        input_coverage = build_input_coverage(
            ctx_by_code,
            codes,
            key_stock_codes,
            total=total,
            degraded_n=degraded_n,
            calendar_state=_cal_state,
        )
        with db_session() as conn:
            written = upsert_packs(conn, t, packs)
            upsert_manifest(
                conn,
                t,
                "READY",
                total=total,
                degraded_n=degraded_n,
                built_at=now_cn(),
                note=" · ".join(note_parts) or None,
                input_coverage=input_coverage,
            )
        # DEC-171 收官批(2026-08-02):READY 后渲染单文件(council 唯一读包通道 ·
        # 渲染失败不打翻包本体 → 段0 按 ABSENT 降级,告警走 registry 日志)
        # 没并入额外票 = 20:08 首版(原宇宙外的 F0 / 预裁票缺包是设计内 · 审计 F12 ①)
        render_note, leads_note = _after_ready_chain(t, first_edition=not extra_codes)

        result: dict[str, Any] = {
            "status": "READY",  # PLAN 1.17 · 与 manifest 同态(消费方读它判重建成没成)
            "cluster_leads": leads_note,  # `#709` ② · None = 簇页已随建包落包
            "trade_date": t.isoformat(),
            "data_date": data_date.isoformat(),
            "universe": len(codes),
            "prior_rows": len(prior_codes),  # 同庭日已落包行(并入宇宙重写 · 首班恒 0)
            "total": total,
            "written": written,
            "degraded_n": degraded_n,
            "skipped_no_quote": len(skipped),
            "t1_fallback": bool(degrade_note),
        }
        if render_note:
            result["render_failed"] = render_note
        if quality_warn:
            result["quality_gate_warn"] = True
            result["degraded_pct"] = round(degraded_n / total, 4)
        logger.info(
            f"evidence_pack · date={t} data_date={data_date} universe={len(codes)} "
            f"written={written} degraded={degraded_n} skipped={len(skipped)}"
        )
        return result
    except Exception as e:
        try:
            with db_session() as conn:
                upsert_manifest(conn, t, "FAILED", note=f"{type(e).__name__}: {e}"[:500])
        except Exception as e2:  # noqa: BLE001 · FAILED 落库失败只记日志 · 原异常必须继续传播
            logger.error(f"evidence_pack · manifest FAILED 落库失败: {type(e2).__name__}: {e2}")
        raise


def run_evidence_pack_retry(trade_date: date_type | None = None) -> dict[str, Any]:
    """20:20 watchdog:manifest 非 READY → 重跑一次;仍非 READY → evidence_pack_failed(软失败告警)"""
    t = trade_date or today_cn()
    with db_session() as conn:
        status = read_manifest_status(conn, t)
    if status == "READY":
        # DEC-171 收官批:包 READY 但渲染文件缺(20:08 渲染失败场景)→ 此处补渲染
        try:
            from src.fetch.evidence_pack_render import OUT_DIR, render_pack_file

            if not (OUT_DIR / f"evidence_pack-{t.strftime('%Y%m%d')}.md").exists():
                render_pack_file(t)
        except Exception as re:  # noqa: BLE001 · 渲染兜底失败只记日志
            logger.error(f"evidence_pack_retry · 渲染兜底失败: {type(re).__name__}: {re}")
        return {"skipped": "already_ready", "trade_date": t.isoformat()}
    logger.warning(f"evidence_pack_retry · manifest={status!r} 非 READY · 重跑 run_evidence_pack")
    try:
        result = run_evidence_pack(t)
    except Exception as e:  # noqa: BLE001 · retry 不再 raise · 转软失败标记走 registry 告警链
        return {
            "evidence_pack_failed": True,
            "trade_date": t.isoformat(),
            "detail": f"{type(e).__name__}: {e}"[:200],
        }
    with db_session() as conn:
        status2 = read_manifest_status(conn, t)
    if status2 != "READY":
        return {
            "evidence_pack_failed": True,
            "trade_date": t.isoformat(),
            "detail": f"重跑后 manifest={status2!r} 仍非 READY",
        }
    result["retried"] = True
    return result


# ════════════════════ scheduled jobs ════════════════════


@scheduled_job(
    trigger="cron",
    operation="evidence_pack_build",
    trading_day_only=True,
    hour=20,
    minute=8,
    day_of_week="mon-fri",
)
def job_evidence_pack_build() -> dict[str, object]:
    """EOD 20:08 证据包七段构建(chip_persona 20:03 + sentiment verified 20:00 之后 · <3min)

    DEC-171 批1 ④ · 0 LLM 纯机械(红线 7/8 安全)· 失败 raise → manifest FAILED + job_fail。
    """
    return run_evidence_pack(today_cn())


@scheduled_job(
    trigger="cron",
    operation="evidence_pack_build_offday",
    trading_day_only=False,  # 非交易日 —— 这正是本 job 存在的理由(交易日由上面那班建)
    hour=20,
    minute=8,
    # 🔴 DEC-239 D11(2026-09-25):`sun` → `*`,触发条件 = **当日非交易日 ∧ 次日交易日**(函数内判 · 周日 ∪ 长假最后一天)
    day_of_week="*",
)
def job_evidence_pack_build_offday() -> dict[str, object]:
    """非交易日 ∧ 次日开市的夜 20:08 证据包(原名 `evidence_pack_build_sunday` · DEC-239 D11 泛化).

    ## DEC-239 D11(2026-09-25)· 从「周日」泛化为「当日非交易日 ∧ 次日交易日」

    旧 job 只认 `day_of_week="sun"`:长假最后一夜(例 2026-10-07 周三 · 10-08 开市)没有包,那一夜的庭
    只能读长假前最后一个交易日的旧包 —— 而假期里的消息段恰恰是那一夜最该带上的。判据与夜链开链闸同源
    (`time_utils.is_council_night`:次一日历日是交易日)⇒ 周日夜照旧,长假最后一夜也建;
    周六 / 假期中间日 / 交易日(那天由 `evidence_pack_build` 建)一行 skip。
    日历不可用时退回「周日」这一条旧判据(不会失败,只是少建长假那一夜)。

    ## 为什么不需要「周末增量轻包」这个新东西

    原判断是「`evidence_pack_build` 是 `trading_day_only=True` ⇒ 周末不产包 ⇒ 周日那庭
    读的还是周五的包」,于是要另建一套轻包。**真跑了一次,发现不用**:
    `run_evidence_pack` 内部已有 `_detect_data_date`,在非交易日会把 `data_date` 落到
    上一个交易日。2026-08-16(周日)实测 —— `trade_date=08-16 / data_date=08-14 /
    122 包 / 仅 8 个降级`,而且 **61/122 包带上了周末新闻**。

    ⇒ 行情段用周五收盘(**那本来就是最新的**,不是「旧数据」),消息段覆盖整个周末。
    缺的从来不是能力,是**没有人在周日调它** —— 又一次「已经建好但没接线」。

    ## 周末新闻不是零(这是开庭的理由)

    实测 2026-08-15/16:**周六 1,525 条 · 周日 1,015 条 · 其中 127 条带股票代码**,
    而次日就是执行窗。

    ⚠️ 刻意**新开一个 job 而不是放宽原 job 的 `trading_day_only`**:原 job 服务交易日链
    (20:20 有 retry watchdog、下游按交易日对账),放宽它会把周末拖进那套对账里。
    ⚠️ 周六不产:周六夜无庭(次日周日不开市),没有消费方的产出是新的孤儿。
    """
    from src.core.time_utils import is_council_night, trading_day_or_none

    d = today_cn()
    trading_today = trading_day_or_none(d)
    if trading_today is None:  # 日历不可用 ⇒ 退「周一~周五 = 交易日」旧判据,不静默
        logger.warning(f"evidence_pack_build_offday · 交易日历不可用 ⇒ 退周历近似 · {d}")
        trading_today = d.weekday() < 5
    if trading_today:
        return {"status": "skip", "why": f"{d} 是交易日 · 包由 evidence_pack_build 那班建"}
    if not is_council_night(d):
        return {
            "status": "skip",
            "why": f"{d} 非开庭夜(次一日历日非交易日 · DEC-239 D11)· 无消费方不建包",
        }
    return run_evidence_pack(d)


@scheduled_job(
    trigger="cron",
    operation="evidence_pack_retry",
    trading_day_only=True,
    hour=20,
    minute=20,
    day_of_week="mon-fri",
)
def job_evidence_pack_retry() -> dict[str, object]:
    """20:20 retry watchdog:build 未 READY 重跑一次 · 仍失败返 evidence_pack_failed 触发告警"""
    return run_evidence_pack_retry(today_cn())


__all__ = [
    "PACK_VER",
    "QUALITY_GATE_DEGRADED_PCT",
    "SEG_KEYS",
    "SEG_QUOTA",
    "T_DAY_MIN_QUOTE_ROWS",
    "build_header",
    "build_pack",
    "build_seg_calendar",
    "build_seg_capital",
    "build_seg_chip",
    "build_seg_history",
    "build_seg_price",
    "build_seg_sentiment",
    "build_seg_valuation",
    "classify_seat",
    "fetch_pack_inputs",
    "job_evidence_pack_build",
    "job_evidence_pack_build_offday",
    "job_evidence_pack_retry",
    "read_manifest_status",
    "run_evidence_pack",
    "run_evidence_pack_retry",
    "select_persona_universe",
    "upsert_manifest",
    "CALENDAR_INPUTS",
    "build_input_coverage",
    "calendar_nature",
    "calendar_nature_state",
    "render_input_coverage",
    "upsert_packs",
]
