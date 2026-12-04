"""盘中分钟盯盘 —— 持仓 ∪ 盯盘面 ∪ 在途指令的票每分钟一拍 + 持仓即时事件 + 在途买单到价(0-LLM · 2026-10-14用户拍板)

## 为什么有它

做T 研究(`docs/audits/RESULT-2026-10-14-desk-t-indicators.md` · DEC-288 ④)的两条最强实证腿都卡在**时效**上:

- **持仓炸板 2 分钟内对手价卖**:+44.6bp(t 6.42 · n 1,276;按交易日聚类 +48.3bp · t 5.46 · 258 天);
  **等 30 分钟只剩 +5.1bp**(t 0.49)—— 边全在头几分钟。
- **高开 >5% 且 30 分钟内跌破开盘价就卖**:+92.7bp(t 5.09 · n 763)。

本 job **每分钟落一份快照**(持仓 ∪ 盯盘面 ∪ 在途指令的票:现价 · 涨幅 · 高低开 · 分时均价 · 涨跌停价与封板态 · 距涨停 · 买一卖一),
作战台用 `query_intraday(task_id='minute_watch', category='summary', limit=N)` 读最近 N 分钟的路径。

## 事件(持仓四类 + 执行官自己的在途买单 · 写进战术事件同一条唤醒通道)

| 事件 | 状态 | 判据(纯函数 · 读数缺即不出) |
|---|---|---|
| `holding_blowup` 持仓炸板 | `blown` / `resealed` | 触过板 ∧ 现价 ≤ 涨停价 ×(1 − `BLOWUP_BREAK_PCT`);回到涨停价 = `resealed` |
| `holding_gap_fade` 高开走弱 | `faded` | 开盘相对昨收 ≥ `GAP_FADE_OPEN_PCT` ∧ 现在 ≤ `GAP_FADE_UNTIL` ∧ 现价 < 开盘价;一天一次 |
| `holding_level` 到剧本价位 | `down@<价>` / `up@<价>` / 再破 / 线下满 N 分钟 | 持仓剧本止损与 `sell_plan` 里像价位的数被穿越 |
| `holding_seal_weakening` 封单骤减(W2b 新)| `weak@HH:MM` | 持仓封板中(这一拍与上一拍都封着)∧ 封单额(买一价 × 买一量)较上一拍少 `SEAL_WEAKEN_FRAC` 以上;封单数据那一拍缺 ⇒ 不出 |
| `directive_px` 在途买单到价 | `met@<指令号>` | 执行官自己已发的买单:先见过现价在限价上方、再落回限价 ⇒ 一单一天一次 |

🔴 W2b(DEC-338 · 2026-11-23):取数面从「持仓 ∪ 清单 ∪ 梯队 ∪ 盯盘面 ∪ 在途买单」改成「持仓 ∪ 盯盘面(`line_member_tick`
最新一拍)∪ 在途指令的票」;以夜里名单为对象的五类叫醒已退役(DEC-338:晚确认 `list_ready` · 冒头确认 `emergent_ready` · 梯队转正与走强路径
🪦 已退役 `bench_ready` · 已退役的本线确认门 `line_open` / `line_wait_tail`)连同摘要行里随之失效的状态键一起已退役。登记表与旧档案还点名的几个函数名
当时留的占位(调用即抛)也已在 DEC-338 最后一轮清扫删(见文件末)。

🔴 全盘复盘 12-03 B-1:取数面另并进**形态圈**(`form_circle.circle_now` · 谁有分钟级买点读数:持仓 ∪ 点名与用户提示 ∪ 两张榜前 K 个对象的
龙头前排中军 ∪ 三本账候选池 ∪ 逆向候选)—— 形态圈 ⊂ 分钟报价圈;摘要行 `analysis_layer.circle` 记形态圈与并进来的只数。

**事件 = 机械条件已满足的提示,不是指令**;本 job 永不下单(红线 8)。

## 纪律

- 写方唯一 = 本模块;只读行情、只写 `intraday_analysis`。一拍取数失败只记错因,不拖垮下一拍。
- 涨跌停价用交易所给的 `upperLimit`(新股 / ST / 20cm / 30cm 都对),不按涨幅猜。
- 事件去重读本 job 当日已落的事件行(同票同类按最近状态走状态机),进程重启不重复推。
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, time
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import _CN_TZ as CN_TZ
from src.core.time_utils import as_cn, injected_clock, now_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

TASK_ID = "minute_watch"

#: 炸板判据:触板后现价跌破涨停价的幅度(0.005 = 0.5%)· 与读数表 `blowup_cnt` · 战术事件 `blowup` · 研究件 D 腿同口径
BLOWUP_BREAK_PCT = 0.005
#: 高开走弱:开盘相对昨收的最低高开幅度(%)· 研究件 §1.4 E1 腿口径
GAP_FADE_OPEN_PCT = 5.0
#: 高开走弱只在开盘后这段窗口内算(研究口径「30 分钟内跌破开盘价」)
GAP_FADE_UNTIL = time(10, 0)
#: 交易时段内跑(按分钟比 · 右端含 · 与 `intraday_readings_job.in_window` 同病同修)
RUN_WINDOWS: tuple[tuple[time, time], ...] = (
    (time(9, 31), time(11, 30)),
    (time(13, 0), time(14, 57)),
)
#: 一拍取的行情指标(只要判据与快照用得到的 · 实时池按行 × 指标计费)
MINUTE_INDICATORS = (
    "latest,open,high,low,preClose,changeRatio,avgPrice,amount,upperLimit,downLimit,"
    "tradeStatus,tradeDate,tradeTime,bid1,bidSize1,ask1,askSize1"
)


EVENT_CN = {
    "holding_blowup": "持仓炸板",
    "holding_gap_fade": "持仓高开走弱",
    "holding_level": "持仓到剧本价位",
    "holding_seal_weakening": "持仓封单骤减",
    "directive_px": "在途买单到价",
    "holding_structure_broken": "持仓破结构位(当天买入 · 腿次一交易日生效)",
    "holding_underperform": "持仓该强不强(连续弱于同角色中位)",
    "holding_positive": "持仓确认(篮子走强 · 票领先篮子 · 有浮盈 · 封板 · 次日超预期)",
    "holding_expect_miss": "持仓次日预期表「不及」成立",
    "holding_basket_weak": "持仓转弱(篮子派发确认 · 票落后篮子 · 篮子待分流 · 事件账催化推翻 / 破事件日低)",
}
#: 🔴 全盘复盘 12-03 B-9:持仓转弱(写方 = 本模块封板那一支 + `holding_readings` · 理由闭集 `holding_readings.WEAK_REASONS`)·
#:   事件名在 `line_pulse` 必答名单里;篮子进待分流那一条只是提醒 ⇒ `_wake` 按理由写成必读(12-04 验收 D2)
BASKET_WEAK_EVENT = "holding_basket_weak"
#: 派工单 C 组 C5 / C6 的三类**必答**持仓事件(答法 = 必答 · `line_pulse.MUST_ANSWER_EVENTS` 同名)
UNDERPERFORM_EVENT = "holding_underperform"
POSITIVE_EVENT = "holding_positive"
EXPECT_MISS_EVENT = "holding_expect_miss"
#: 🔴 派工单 C 组 C1(#1355 · 规则 `desk.stop_one_effective`):当天买入的仓,腿次一交易日才生效 ⇒ 当天价破结构止损位
#:   只发这一条**必读**读数(同一仓当天至多一次 · 带价 · 时刻 · 结构位)· 不出到价卡、不交裁、不代卖、腿不消耗
STRUCTURE_BROKEN_EVENT = "holding_structure_broken"
#: 当天还没生效的结构止损腿(成交钩子挂 · `effective_from` > 今天)
_SQL_PENDING_STRUCT_LEGS = """
SELECT code, trigger_id, value, effective_from, mechanical_checks->>'stop_basis' AS basis, armed_at
FROM trigger_ledger
WHERE code = ANY(%(c)s) AND status = 'armed' AND leg = 'conditional_exit'
  AND effective_from IS NOT NULL AND effective_from > %(d)s
ORDER BY code, value DESC
"""


#: 🔴 全盘复盘 12-03 B-8 ③(#1404):成交之后这只票每一拍的快照(分钟盯盘自己落的 `summary` 行 · `data_layer.at` 北京时刻)
_SQL_SNAPS_DAY = f"""
SELECT data_layer->>'at' AS at, data_layer->'per_code'->%(c)s AS s FROM intraday_analysis
WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'summary'
ORDER BY id
"""


def snaps_since(rows: Sequence[Mapping[str, Any]], since: datetime) -> list[dict[str, Any]]:
    """当天快照行里 `at` ≥ `since` 的那几拍(纯函数 · `at` 带时区按北京换算 · 不带时区 = 北京时刻 · 读不出的行跳过)."""
    s_cn = as_cn(since) if since.tzinfo is not None else since.replace(tzinfo=CN_TZ)
    out: list[dict[str, Any]] = []
    for r in rows:
        raw, snap = r.get("at"), r.get("s")
        if not raw or not isinstance(snap, Mapping):
            continue
        try:
            at = datetime.fromisoformat(str(raw))
        except ValueError:
            continue
        at_cn = as_cn(at) if at.tzinfo is not None else at.replace(tzinfo=CN_TZ)
        if at_cn >= s_cn:
            out.append(dict(snap))
    return out


def low_since_fill(
    snap: Mapping[str, Any], since_snaps: Sequence[Mapping[str, Any]]
) -> float | None:
    """当天买入的仓「成交之后」的最低价(纯函数 · B-8 ③ · #1404).

    = min(成交之后每一拍的现价 · 此刻现价 · 此刻日内最低若低于成交后第一拍的日内最低〔= 新低是成交之后创的〕)。
    修前拿**全日**最低比(11-30 四只都拿买入前的低点判「破结构位」· 执行官判误报)。成交后还没有一拍快照 ⇒ 只用此刻现价。"""
    px, lo = _f(snap.get("price")), _f(snap.get("low"))
    cands = [
        p
        for p in (_f(x.get("price")) for x in since_snaps if isinstance(x, Mapping))
        if p is not None
    ]
    if px is not None:
        cands.append(px)
    first_low = next(
        (
            v
            for v in (_f(x.get("low")) for x in since_snaps if isinstance(x, Mapping))
            if v is not None
        ),
        None,
    )
    if lo is not None and first_low is not None and lo < first_low - _PX_EPS:
        cands.append(lo)
    return min(cands) if cands else None


# rule:desk.stop_one_effective
def judge_structure_broken(
    snap: Mapping[str, Any], level: float | None, *, low_after_fill: float | None = None
) -> tuple[str, str] | None:
    """当天价破结构位(纯函数)→ (state, summary) 或 None · 现价或**成交之后**最低 ≤ 结构位 ⇒ 破(读数缺 ⇒ 不出).

    🔴 B-8 ③(#1404):不再拿全日最低比(买入前的低点不算 · 调用方用 `low_since_fill` 算好传 `low_after_fill`)."""
    if level is None or level <= 0:
        return None
    px, lo = _f(snap.get("price")), low_after_fill
    hit = [v for v in (px, lo) if v is not None and v <= level + _PX_EPS]
    if not hit:
        return None
    return (
        f"broken@{level:g}",
        f"价破结构止损位 {level:g}(现价 {px if px is not None else '—'} · 成交后最低 {lo if lo is not None else '—'})"
        " · 今天买入的仓 ⇒ 腿次一交易日开盘才生效 · 今天不出到价、不代卖 · 写明天的预期表怎么改",
    )


SEAL_WEAKEN_EVENT = "holding_seal_weakening"
#: 🔴 W2b(DEC-338 · W0-SPEC §5 行为表四「持仓」行 · 判据五件登 `seed_constant_registry`):持仓封板中,封单额(买一价 × 买一量)
#:   较上一拍少这么多以上 ⇒ 叫醒(封单在撤 · 炸板之前的那一下)。③ 初值 = 行为表四「封单额较前一拍少一半以上」原文(主会话定)
SEAL_WEAKEN_FRAC = 0.5


def seal_amount_yuan(snap: Mapping[str, Any]) -> float | None:
    """这一拍的封单额(元 · 纯函数):封着(`sealed`)才有 = 买一价 × 买一量(手)× 100;买一缺 ⇒ None(封单数据缺)."""
    if not snap.get("sealed"):
        return None
    bid = snap.get("bid1") or [None, None]
    px, hand = (
        (_f(bid[0]), _f(bid[1]))
        if isinstance(bid, list | tuple) and len(bid) == 2
        else (None, None)
    )
    if px is None or hand is None or px <= 0 or hand < 0:
        return None
    return px * hand * 100.0


def judge_seal_weakening(
    snap: Mapping[str, Any], prev: Mapping[str, Any] | None, now_t: time
) -> tuple[str, str] | None:
    """持仓封单骤减(纯函数 · W2b):这一拍与上一拍都封着 ∧ 封单额较上一拍少 `SEAL_WEAKEN_FRAC` 以上 ⇒ (`weak@HH:MM`, summary).

    任一拍封单数据缺(买一读不到 · 上一拍没有这只票)⇒ None(不出 · 不当撤单)。每一次骤减都是新的一条(态带时刻)。"""
    if snap.get("trade_status") and snap.get("trade_status") != "交易":
        return None
    now_amt = seal_amount_yuan(snap)
    prev_amt = seal_amount_yuan(prev or {})
    if now_amt is None or prev_amt is None or prev_amt <= 0:
        return None
    if now_amt >= prev_amt * (1 - SEAL_WEAKEN_FRAC):
        return None
    return (
        f"weak@{now_t:%H:%M}",
        f"封单骤减:封单额 {prev_amt / 1e8:.2f} 亿 → {now_amt / 1e8:.2f} 亿(少 {1 - now_amt / prev_amt:.0%} · 仍封着)",
    )


def seal_weak_gap_ok(prev_state: str | None, now_t: time) -> bool:
    """封单骤减再叫要离上一次 ≥ `REARM_MIN_GAP_MIN` 分钟(纯函数 · W2b 回修 4):封单在 ±50% 上下来回的薄封板
    不一分钟一条;上一次的态 `weak@HH:MM` 读不出 ⇒ 照叫."""
    m = re.fullmatch(r"weak@(\d{2}):(\d{2})", str(prev_state or ""))
    if not m:
        return True
    last = int(m.group(1)) * 60 + int(m.group(2))
    return now_t.hour * 60 + now_t.minute - last >= REARM_MIN_GAP_MIN


DIRECTIVE_PX_EVENT = "directive_px"
_SQL_LIVE_BUY_DIRECTIVES = """
SELECT v.decision_id::text AS did, v.code, v.action,
       (v.quick_check->'facts'->>'ref_price')::numeric AS px, (v.quick_check->'facts'->>'shares')::numeric AS sh
  FROM v_desk_directive_ledger v JOIN decisions d ON d.decision_id = v.decision_id
 WHERE v.trade_date = %(d)s AND v.action = ANY(%(buy)s) AND d.voided_at IS NULL
   AND COALESCE(v.user_response, '') <> 'vetoed' AND v.first_fill_at IS NULL
   AND COALESCE(d.actually_executed, false) = false
   AND COALESCE(d.t_isolated, false) = false
"""
# 🔴 #1158 同病(2026-11-09):指令成交 = 指令那条 decision 自己置 actually_executed(视图 `first_fill_at` 只认另起的
#    execution 行 ⇒ 已成交的买单仍当「在途」再推到价)⇒ 加一句 `d.actually_executed = false`。视图本身归迁移(P2)。
_DIRECTIVE_BUY_ACTIONS = ["buy", "add", "add_50", "add_100", "conditional_buy"]


def judge_directive_px(snap: dict[str, Any], px: float | None) -> bool:
    """在途买入指令到价(纯函数):现价 ≤ 限价(一个价位的容差)· 现价或限价缺 ⇒ 不判."""
    price = snap.get("price")
    return px is not None and price is not None and float(price) <= float(px) + _PX_EPS


def directive_px_step(
    prev: str | None, snap: dict[str, Any], px: float | None
) -> tuple[bool, str | None]:
    """在途买单到价状态机(纯函数 · DEC-320 E 评审 #5):返 (这拍推不推, 新状态或 None = 不变).

    下单那一刻现价就在限价以下(可立即成交的单 · 涨停排队单)不算「到价」—— 卡本身就是提醒;
    只有先见过现价在限价上方(`armed`)、之后落回限价才推一次(`met`),一单一天一次。"""
    if prev == "met" or px is None or snap.get("price") is None:
        return False, None
    if not judge_directive_px(snap, px):
        return False, (None if prev == "armed" else "armed")
    return (True, "met") if prev == "armed" else (False, None)


# 🪦 梯队转正截止下限 `CONV_DEADLINE_FLOOR`(14:30 · DEC-303 B3)随梯队转正叫醒退场(W2b)0 处读 ⇒ DEC-342 死件确认删(12-03)
#: 🔴 DEC-317(评审 #3):盘中涨停池快照(`intraday_limit_watch` · 5 分钟一拍)超过这么多分钟没刷新 ⇒ 当缺位(家数 / 开板次数 / 封单比
#:   判不了 ⇒ 按未成立 · 不拿旧快照当现在)· 5 分钟一拍 + 2 分钟余量
LIMIT_SNAP_FRESH_MIN = 7
#: 价位容差(元 · 一个最小变动价位的一半 · 到价 / 越价的浮点比较)· 与战术事件 `PX_TICK_EPS` 同值不另立
#:   (12-03 B-14:关键位破 / 守住 / 收回那一种另按 `tactic_events.below_level` 相对比例认 · 这里只管到价)
_PX_EPS = 0.005
#: 剧本价位线只认昨收 ±30% 内的数(A 股单日最大 ±30% · 范围外的是股数 / 远端兑现价,当天碰不到)
LEVEL_BAND_PCT = 0.30
#: 条款里「像价位的数」:前后不贴数字 / 小数点 / 千分位逗号 / 冒号(时点)/ 连字符与斜杠(日期)/ #(腿号)/
#: [(条款序号)/ 字母(MA5 · Q3),后面不跟 % / 股 / 万 / 亿 / 日 / 天 / 个 / 次 / 只 / 条 / ](全角冒号与百分号写 \u 转义)
_PRICE_RE = re.compile(
    r"(?<![\d.,:\uFF1A\-/#\[A-Za-z])(\d+(?:\.\d+)?)(?![\d.,:\uFF1A\-/%\uFF05\]股万亿日天个次只条])"
)

_SQL_HOLDINGS = (
    "SELECT code, name FROM holdings WHERE account_id = 'main' AND closed_at IS NULL "
    "AND COALESCE(quantity_shares, 0) > 0"
)
_SQL_EMITTED = f"""
SELECT DISTINCT ON (code, et) code, et, st FROM (
  SELECT id, stock_codes->>0 AS code, analysis_layer->>'event_type' AS et, analysis_layer->>'state' AS st
  FROM intraday_analysis WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'anomaly'
) t ORDER BY code, et, id DESC
"""
#: 今天每只票最近一次「封板确认」叫醒的那一拍(`holding_positive` · state='sealed' · 最新一行的 `at`)· 再叫按 `rearm_step`
_SQL_SEAL_LAST = f"""
SELECT DISTINCT ON (code) code, at FROM (
  SELECT id, stock_codes->>0 AS code, data_layer->>'at' AS at FROM intraday_analysis
  WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'anomaly'
    AND analysis_layer->>'event_type' = '{POSITIVE_EVENT}' AND analysis_layer->>'state' = 'sealed'
) t ORDER BY code, id DESC
"""


def _hm_of(ts: Any) -> str | None:
    """ISO 时刻串 / datetime → 北京 'HH:MM'(带时区按北京换算 · 不带 = 北京时刻)· 读不出 ⇒ None."""
    try:
        t = ts if isinstance(ts, datetime) else datetime.fromisoformat(str(ts))
    except (TypeError, ValueError):
        return None
    return (as_cn(t) if t.tzinfo is not None else t).strftime("%H:%M")


# rule:holding.positive_events
def seal_rearm_fires(
    last_at: str | None, snaps_after: Sequence[Mapping[str, Any]], now: datetime
) -> bool:
    """这一拍封住了,「封板确认」叫不叫(纯函数 · 判法 = `rearm_step` · 规则 `desk.rearm_dedupe` / `holding.positive_events`).

    `last_at` = 今天上一次封板确认叫醒那一拍(落表行的 `at` · 没叫过 ⇒ None);`snaps_after` = 那之后的快照(本票 `per_code`)。
    今天没叫过 ⇒ 叫;叫过 ⇒ 之后要见过一拍**读数齐地没封住**(`sealed is False` · None = 读数缺 · 不算离开 · 同 `rearm_fires`)、
    且距上次叫 ≥ `REARM_MIN_GAP_MIN` 分钟才再叫;上次时刻读不出 ⇒ 只看离开过没有(同 `rearm_step` 的 `'?'`)。
    """
    hm = _hm_of(now) or now.strftime("%H:%M")
    if not last_at:
        return rearm_step(None, True, hm)[0]
    off = any(isinstance(x, Mapping) and x.get("sealed") is False for x in snaps_after)
    return rearm_step({"last_fire": _hm_of(last_at) or "?", "off": off}, True, hm)[0]


_SQL_EMITTED_LEVELS = f"""
SELECT DISTINCT stock_codes->>0 AS code, analysis_layer->>'state' AS st
FROM intraday_analysis WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'anomaly'
  AND analysis_layer->>'event_type' = 'holding_level'
"""
_SQL_INSERT = f"""
INSERT INTO intraday_analysis (date, task_id, category, scope, themes, stock_codes, data_layer,
    analysis_layer, meta_layer, confidence, data_freshness, source_type, written_at)
VALUES (%(d)s, '{TASK_ID}', %(category)s, %(scope)s, NULL, %(codes)s, %(data)s, %(analysis)s, %(meta)s,
    NULL, 'L1', 'local_fetch', COALESCE(%(w)s::timestamptz, clock_timestamp()))
RETURNING id
"""
_FALSIFY = (
    "事件是机械条件的提示不是判断:炸板 = 今日最高触及交易所涨停价且现价跌破涨停价 0.5%;"
    "高开走弱 = 开盘相对昨收 ≥5% 且 10:00 前现价跌破开盘价;到剧本价位 = 昨收在线一侧而日内高 / 低触到线;"
    "任一读数缺即不出;执行官对到读法再决定 · 本 job 永不下单(红线 8)"
)


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def in_run_window(t: time) -> bool:
    """按**分钟**判窗(右端含)· 带秒的触发时刻截到分钟再比(10-14 `7f2f79da` 同病)."""
    m = t.replace(second=0, microsecond=0)
    return any(a <= m <= b for a, b in RUN_WINDOWS)


def sealed_by_book(
    price: float | None,
    up: float | None,
    bid1_px: float | None,
    ask1_px: float | None,
    ask1_hand: float | None,
) -> bool:
    """这一拍算不算封住(纯函数 · 2026-10-30):现价在涨停价 ∧ 盘口确认 —— 买一在涨停价 ∧ 卖一没有挂单.

    为什么不能只看现价(原口径):10-30 10:49 002172 现价 5.91 = 涨停价,而卖一 5.91 挂 13,861 手、买一只在 5.90
    ⇒ 是有人在涨停价上往下砸,没封住;原口径记成「开板后回封」叫醒执行官走 DEC-317 走强路径(预授权栏杆外排队买 · 已随 DEC-338 退役)。
    盘口两侧都读不到(应急口缺五档)⇒ 退回只看现价(读数缺不判没封 · 与原口径一致)。
    """
    if not up or price is None or price < up - 0.005:
        return False
    if bid1_px is None and ask1_px is None:
        return True
    bid_at_limit = bid1_px is not None and bid1_px >= up - 0.005
    ask_live = bool(ask1_px and ask1_px > 0 and ask1_hand and ask1_hand > 0)
    return bid_at_limit and not ask_live


def snapshot_row(q: Mapping[str, Any]) -> dict[str, Any]:
    """一只票这一分钟的读数(纯函数)· 缺的键留 None,不猜."""
    price, up, pre, opn = (
        _f(q.get("price")),
        _f(q.get("limit_up")),
        _f(q.get("pre_close")),
        _f(q.get("open")),
    )
    hi = _f(q.get("high"))
    touched = bool(up and hi is not None and hi >= up - 0.005)
    sealed = sealed_by_book(
        price, up, _f(q.get("bid1_price")), _f(q.get("ask1_price")), _f(q.get("ask1_hand"))
    )
    return {
        "price": price,
        "pct": _f(q.get("change_pct")),
        "open": opn,
        "open_gap_pct": round((opn / pre - 1) * 100, 2) if opn and pre else None,
        "high": hi,
        "low": _f(q.get("low")),
        "vwap": _f(q.get("avg_price")),
        "limit_up": up,
        "limit_down": _f(q.get("limit_down")),
        "touched_limit": touched if up else None,
        "sealed": sealed if up else None,
        "to_limit_pct": round((up / price - 1) * 100, 2) if up and price else None,
        "amount_wan": _f(q.get("amount_wan")),
        "bid1": [_f(q.get("bid1_price")), _f(q.get("bid1_hand"))],
        "ask1": [_f(q.get("ask1_price")), _f(q.get("ask1_hand"))],
        "pre_close": pre,
        "trade_status": q.get("trade_status") or None,
        "quote_time": q.get("trade_time") or None,
    }


def judge_blowup(snap: Mapping[str, Any], last_state: str | None) -> tuple[str, str] | None:
    """持仓炸板状态机(纯函数)→ (state, summary) 或 None.

    - 触过板 ∧ 现价 ≤ 涨停价 ×(1 − 0.5%)∧ 上一条不是 `blown` ⇒ `blown`(回封后再炸 = 新一次)
    - 上一条是 `blown` ∧ 现价回到涨停价 ⇒ `resealed`
    停牌 / 缺涨停价 / 缺现价 ⇒ None。
    """
    if snap.get("trade_status") and snap.get("trade_status") != "交易":
        return None
    price, up, hi = snap.get("price"), snap.get("limit_up"), snap.get("high")
    if price is None or up is None or hi is None:
        return None
    if snap.get("sealed"):
        if last_state == "blown":
            return "resealed", f"回封 {price}(涨停价 {up})· 刚才那次炸板收回"
        return None
    broken = bool(snap.get("touched_limit")) and price <= up * (1 - BLOWUP_BREAK_PCT)
    if broken and last_state != "blown":
        drop = round((price / up - 1) * 100, 2)
        return (
            "blown",
            f"炸板 · 现价 {price} 距涨停价 {up} {drop}%(实证:2 分钟内对手价卖 Nbp · 等 30 分钟只剩 Nbp)",
        )
    return None


def judge_gap_fade(
    snap: Mapping[str, Any], now_t: time, last_state: str | None
) -> tuple[str, str] | None:
    """持仓高开走弱(纯函数)· 一天一次 → (`faded`, summary) 或 None."""
    if last_state == "faded" or now_t.replace(second=0, microsecond=0) > GAP_FADE_UNTIL:
        return None
    gap, price, opn = snap.get("open_gap_pct"), snap.get("price"), snap.get("open")
    if gap is None or price is None or opn is None or gap < GAP_FADE_OPEN_PCT:
        return None
    if price < opn:
        return (
            "faded",
            f"高开 {gap}% 后 {now_t:%H:%M} 跌破开盘价 {opn}(现价 {price} · 实证:就卖 Nbp · 14:55 接回口径)",
        )
    return None


def script_levels(script: Mapping[str, Any] | None, ref: float | None) -> dict[float, list[str]]:
    """持仓剧本里的价位线(纯函数)→ {价位: [出处 · 条款原文]}.

    止损价取 `stop` 字段;`sell_plan` 各条按 `_PRICE_RE` 取像价位的数,只留昨收 ±`LEVEL_BAND_PCT` 内的。
    不解析条款语义 ——「触及 8.53 后 15 分钟内未跌回 8.45 下」里 8.53 与 8.45 都是线,对到哪条由执行官读原文。
    """
    if not script or not ref or ref <= 0:
        return {}
    lo, hi = ref * (1 - LEVEL_BAND_PCT), ref * (1 + LEVEL_BAND_PCT)
    out: dict[float, list[str]] = {}

    def _add(v: float | None, label: str) -> None:
        if v is not None and lo <= v <= hi:
            lst = out.setdefault(round(v, 3), [])
            if label not in lst:
                lst.append(label)

    _add(_f(script.get("stop")), "剧本止损")
    for i, clause in enumerate(script.get("sell_plan") or []):
        text = str(clause)
        for m in _PRICE_RE.finditer(text):
            _add(_f(m.group(1)), f"sell_plan[{i}] {text[:90]}")
    return out


LEVEL_RECLAIM_MIN = 3
LEVEL_MAX_EPISODES = 5
_MINUTES_RE = re.compile(r"(\d{1,2})\s*分钟")
_HOLD_MINUTES_RE = re.compile(
    r"(\d{1,2})\s*分钟\s*(?:内)?\s*(?:仍)?\s*(?:不收回|未收回|收不回|没收回|不回|不站回|未站回)"
)
#: 「N 分钟」后面跟这些词的是统计窗 / K 线粒度,不是时长(兜底路径排除)
_NOT_DURATION_AFTER = ("量比", "K", "k", "线", "级", "涨速", "均价")


def clause_minutes(srcs: Sequence[str]) -> int | None:
    """价位线所在条款里「跌破后多久不收回」的 N 分钟(2~60)· 没写 ⇒ None(纯函数).

    先认「N 分钟(内)不收回 / 未收回 …」;没有这种写法才退到条款里其它「N 分钟」(排除「N 分钟量比 / N 分钟 K」这类统计窗)· 都取最小。
    """
    texts = [str(t) for t in srcs]
    hold = [int(m.group(1)) for t in texts for m in _HOLD_MINUTES_RE.finditer(t)]
    hold = [n for n in hold if 2 <= n <= 60]
    if hold:
        return min(hold)
    ns = [
        int(m.group(1))
        for t in texts
        for m in _MINUTES_RE.finditer(t)
        if not t[m.end() :].lstrip().startswith(_NOT_DURATION_AFTER)
    ]
    ns = [n for n in ns if 2 <= n <= 60]
    return min(ns) if ns else None


def _episodes(done: set[str], side: str, tag: str) -> int:
    base = f"{side}@{tag}"
    return sum(1 for x in done if x == base or x.startswith(base + "#"))


def judge_level_repeat(
    snap: Mapping[str, Any],
    level: float,
    done: set[str],
    history: Sequence[Mapping[str, Any]],
    hold_min: int | None = None,
) -> list[tuple[str, str]]:
    """首次穿越之后的「再破」与「线下满 N 分钟」(纯函数 · 2026-10-20)→ [(state, summary)].

    `history` = 本 job 前几拍这只票的快照(新 → 旧 · 不含这一拍)。再破:这一拍在线另一侧,而之前连续
    `LEVEL_RECLAIM_MIN` 拍在原一侧(收回站稳过)⇒ `down@价#k` / `up@价#k`;满 N 分钟:这一拍连同之前 N−1 拍都在线下
    且本次跌破还没推过 ⇒ `held<N>@价#k`。读数缺即断(不猜)。
    """
    if snap.get("trade_status") and snap.get("trade_status") != "交易":
        return []
    price = snap.get("price")
    if price is None:
        return []
    tag = f"{level:g}"
    eps = _PX_EPS
    prices = [_f(h.get("price")) for h in history]
    out: list[tuple[str, str]] = []
    for side, now_side, was_side in (
        ("down", price <= level + eps, lambda x: x is not None and x > level + eps),
        ("up", price >= level - eps, lambda x: x is not None and x < level - eps),
    ):
        k = _episodes(done, side, tag)
        if k == 0 or not now_side or k >= LEVEL_MAX_EPISODES:
            continue
        recent = prices[:LEVEL_RECLAIM_MIN]
        if len(recent) == LEVEL_RECLAIM_MIN and all(was_side(x) for x in recent):
            what = "再次跌破" if side == "down" else "再次升破"
            out.append(
                (
                    f"{side}@{tag}#{k + 1}",
                    f"{what}剧本价位 {tag}(现价 {price} · 之前连续 {LEVEL_RECLAIM_MIN} 分钟在线{'上' if side == 'down' else '下'} · 今天第 {k + 1} 次)",
                )
            )
    k_down = _episodes(done, "down", tag) + sum(1 for st, _ in out if st.startswith("down@"))
    if hold_min and k_down > 0 and price <= level + eps:
        need = prices[: hold_min - 1]
        held = len(need) == hold_min - 1 and all(x is not None and x <= level + eps for x in need)
        state = f"held{hold_min}@{tag}#{k_down}"
        if held and state not in done:
            out.append(
                (
                    state,
                    f"跌破剧本价位 {tag} 后已连续 {hold_min} 分钟在线下(现价 {price})—— 条款写了 {hold_min} 分钟,到点核条款",
                )
            )
    return out


def judge_level(snap: Mapping[str, Any], level: float, done: set[str]) -> list[tuple[str, str]]:
    """一条剧本价位线今天被穿越了没有(纯函数)→ [(state, summary)];每条线每个方向一天一次.

    昨收在线上 ∧ 日内最低 ≤ 线 ⇒ `down@<价>`(含跳空低开直接到线下);昨收在线下 ∧ 日内最高 ≥ 线 ⇒ `up@<价>`。
    停牌 / 缺昨收 / 缺日内高低 ⇒ 不出(不猜)。
    """
    if snap.get("trade_status") and snap.get("trade_status") != "交易":
        return []
    pre = snap.get("pre_close")
    low, high, price = snap.get("low"), snap.get("high"), snap.get("price")
    if pre is None or low is None or high is None:
        return []
    out: list[tuple[str, str]] = []
    tag = f"{level:g}"
    if pre > level and low <= level and f"down@{tag}" not in done:
        out.append(
            (f"down@{tag}", f"跌破剧本价位 {tag}(日内最低 {low} · 现价 {price} · 昨收 {pre})")
        )
    if pre < level and high >= level and f"up@{tag}" not in done:
        out.append(
            (f"up@{tag}", f"升破剧本价位 {tag}(日内最高 {high} · 现价 {price} · 昨收 {pre})")
        )
    return out


# ══ 留给后面的包删(本模块自己已不用 · 2026-11-24 现查 `git grep -w`:`line_up_counts` · `night_line_info` 已无生产调用方
#    〔写口那一头随 DEC-338 删 · `night_line_info` 同日摘出规则 `line.one_stock_one_source` 的 enforced_at〕;
#    snap_ts · SNAP_PAIR_MIN_GAP_SEC · LIMIT_SNAP_FRESH_MIN 以现查为准)══


def _rows(conn: Any, sql: str, params: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params or {}))
        return [dict(r) for r in cur.fetchall()]


def _default_quotes(codes: list[str]) -> dict[str, dict[str, Any]]:
    from src.fetch.ifind_realtime import quotes

    return quotes(codes, MINUTE_INDICATORS)


def _jsonb(obj: Any) -> Jsonb:
    return Jsonb(json.loads(json.dumps(obj, ensure_ascii=False, default=str)))


def _meta(reasoning: str, n: int) -> dict[str, Any]:
    return {
        "reasoning": reasoning,
        "falsification": _FALSIFY,
        "citations": {"ifind_rq": n},
        "training_data_pct": 0.0,
    }


def universe(
    holdings: Sequence[Mapping[str, Any]], surface: Mapping[str, Mapping[str, Any]] | None = None
) -> dict[str, dict[str, Any]]:
    """持仓 ∪ 盯盘面 → {code: {holding, name, line_key?, surface?}}(纯函数 · W2b · 夜里的清单 / 梯队不再进面).

    盯盘面 = `line_member_tick` 最新一拍(W2a · 最强若干条线的成员 ∪ 持仓 ∪ 执行官点名)· 盯盘面的票只进快照,不进持仓事件。"""
    out: dict[str, dict[str, Any]] = {}
    for c, info in (surface or {}).items():
        out[str(c)] = {
            "holding": False,
            "name": None,
            "line_key": info.get("line_key"),
            "surface": info.get("surface_reason") or "line",
            "role": info.get("role"),
        }
    for h in holdings:
        c = str(h.get("code") or "")
        if c:
            r = out.setdefault(c, {"holding": False, "name": None})
            r["holding"] = True
            r["name"] = r.get("name") or h.get("name")
    return out


#: 盯盘面(`line_member_tick` 截至此刻最新一拍 · W2a 写)
_SQL_SURFACE = """
SELECT code, line_key, role, surface_reason FROM line_member_tick
 WHERE trade_date = %(d)s
   AND tick_ts = (SELECT max(tick_ts) FROM line_member_tick WHERE trade_date = %(d)s AND tick_ts <= %(t)s)
"""


# rule:desk.stop_one_effective
# rule:holding.positive_events
# rule:face.form_circle
# rule:desk.registered_conditions
# rule:holding.basket_weak
def run_minute_watch(
    conn: Any,
    now: datetime,
    *,
    quotes_fn: Callable[[list[str]], dict[str, dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """一拍:收持仓 ∪ 盯盘面 ∪ 在途指令的票 → 取一次行情 → 快照行 + 持仓事件行 + 在途买单到价(调用方提交事务)."""
    from src.db.desk_floors import battle_plan_row

    d: date = now.date()
    plan = battle_plan_row(conn, d)  # 只读持仓剧本(holdings_scripts)· 价位线的出处
    holdings = _rows(conn, _SQL_HOLDINGS)
    surface: dict[str, dict[str, Any]] = {}
    try:
        with conn.transaction():  # 保存点:读失败不毒化本拍其余读数
            surface = {str(r["code"]): r for r in _rows(conn, _SQL_SURFACE, {"d": d, "t": now})}
    except Exception as e:  # noqa: BLE001 · 只少盯盘面这一类
        logger.warning(f"minute_watch · 盯盘面读取失败 · {type(e).__name__}: {e!s:.100}")
    uni = universe(holdings, surface)
    # DEC-320 E:在途买入指令的票也进本拍快照(执行官自己已发的单 · 不在盯盘面里也要盯)
    live_dirs: list[dict[str, Any]] = []
    try:
        with conn.transaction():
            live_dirs = _rows(
                conn, _SQL_LIVE_BUY_DIRECTIVES, {"d": d, "buy": _DIRECTIVE_BUY_ACTIONS}
            )
        for r in live_dirs:
            uni.setdefault(str(r["code"]), {"holding": False, "name": None, "surface": "directive"})
    except Exception as e:  # noqa: BLE001 · 只少「在途买单到价」这一类
        logger.warning(f"minute_watch · 在途买入指令读取失败 · {type(e).__name__}: {e!s:.100}")
    # 🔴 12-03 B-12(#1403):登记条件里引分钟报价可判的键的票也进报价圈(这一拍就判 · 不等成员表 5 分钟一拍)
    try:
        from src.fetch.desk_conditions_watch import minute_targets

        with conn.transaction():
            for c in sorted(minute_targets(conn, now=now)):
                uni.setdefault(c, {"holding": False, "name": None, "surface": "condition"})
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 这几只交给条件作业按成员表判(记一笔)
        logger.warning(f"minute_watch · 登记条件读取失败 · {type(e).__name__}: {e!s:.100}")
    # 🔴 全盘复盘 12-03 B-1:形态圈(谁有分钟级买点读数 · `form_circle.circle_now`)⊂ 分钟报价圈 —— 不在报价圈的并进去
    #    (盯盘面第一拍 09:33 才落库 ⇒ 开盘头几分钟形态圈用上一交易日收盘的两张榜 · 承接的「上冲段」从 09:31 起看得到)
    quote_n_before = len(uni)
    circle: dict[str, dict[str, Any]] = {}
    circle_meta: dict[str, Any] = {}
    circle_added: list[str] = []
    try:
        from src.fetch.form_circle import circle_now, merge_into_universe

        with conn.transaction():
            circle, circle_meta = circle_now(conn, now)
        circle_added = merge_into_universe(uni, circle)
    except Exception as e:  # noqa: BLE001 · 形态圈读不到 ⇒ 报价圈照旧(只少形态圈并进来的那几只 · 记一笔)
        circle_meta = {"error": f"{type(e).__name__}: {e!s:.100}"}
        logger.warning(f"minute_watch · 形态圈读取失败 · {type(e).__name__}: {e!s:.100}")
    if not uni:
        return {"codes": 0, "events": 0, "skipped": "持仓 · 盯盘面 · 在途指令都为空"}
    codes = sorted(uni)
    need = [c for c in codes if not uni[c].get("name")]
    if need:  # 代码配名走 PG 真核(铁律 12)
        for r in _rows(conn, "SELECT code, name FROM stocks WHERE code = ANY(%(c)s)", {"c": need}):
            uni[str(r["code"])]["name"] = r.get("name")
    try:
        quotes = dict((quotes_fn or _default_quotes)(codes))
    except Exception as e:  # noqa: BLE001 · 一拍失败只记,下一分钟重取
        logger.warning(f"minute_watch · 行情没取到 {type(e).__name__}: {e!s:.120}")
        return {"codes": len(codes), "events": 0, "error": f"{type(e).__name__}: {e!s:.120}"}
    snaps = {c: snapshot_row(quotes[c]) for c in codes if c in quotes}
    emitted = {(r["code"], r["et"]): r["st"] for r in _rows(conn, _SQL_EMITTED, {"d": d})}
    levels_done: dict[str, set[str]] = {}
    for r in _rows(conn, _SQL_EMITTED_LEVELS, {"d": d}):
        levels_done.setdefault(str(r["code"]), set()).add(str(r["st"]))
    scripts = {
        str(h.get("code")): h
        for h in (plan or {}).get("holdings_scripts") or []
        if isinstance(h, dict) and h.get("code")
    }
    now_t = now.time()
    ids: list[int] = []
    # 派工单 C 组 C6.3:本模块只发正面事件里「封板」那一种(state='sealed')· 🔴 全盘复盘 12-03 收口(12-04 · 设计稿 5.5 ·
    #   规则 `holding.positive_events` / `desk.rearm_dedupe`):封板确认照同一条再叫规矩(`seal_rearm_fires` → `rearm_step`)——
    #   开过板(读数齐的一拍没封住)再回封、且距上次叫 ≥ `REARM_MIN_GAP_MIN` 分钟 ⇒ 再叫;原「封板一天只叫一次」与规则不符
    seal_last = {str(r["code"]): r.get("at") for r in _rows(conn, _SQL_SEAL_LAST, {"d": d})}
    # 派工单 C 组 C1:当天买入的仓的结构止损腿(还没生效)· 价破它只出一条必读读数
    pending_struct: dict[str, dict[str, Any]] = {}
    _hold_codes = [c for c in codes if uni[c].get("holding")]
    if _hold_codes:
        try:
            with conn.transaction():
                for r in _rows(conn, _SQL_PENDING_STRUCT_LEGS, {"c": _hold_codes, "d": d}):
                    pending_struct.setdefault(str(r["code"]), r)
        except Exception as e:  # noqa: BLE001 · 只少「当天破结构位」这一类
            logger.warning(
                f"minute_watch · 未生效结构止损腿读取失败 · {type(e).__name__}: {e!s:.100}"
            )
    for c in codes:
        if not uni[c].get("holding") or c not in snaps:
            continue
        s = snaps[c]
        hits: list[tuple[str, tuple[str, str], dict[str, Any]]] = []
        _ps = pending_struct.get(c)
        if _ps is not None and (c, STRUCTURE_BROKEN_EVENT) not in emitted:
            _lvl = _f(_ps.get("value"))
            # B-8 ③(#1404):成交时刻 = 成交钩子挂结构止损腿那一刻(`armed_at`)· 只比成交之后的最低
            _since_snaps: list[dict[str, Any]] = []
            _fill_at = _ps.get("armed_at")
            if isinstance(_fill_at, datetime):
                _since_snaps = snaps_since(_rows(conn, _SQL_SNAPS_DAY, {"c": c, "d": d}), _fill_at)
            _sb = judge_structure_broken(s, _lvl, low_after_fill=low_since_fill(s, _since_snaps))
            if _sb:
                hits.append(
                    (
                        STRUCTURE_BROKEN_EVENT,
                        _sb,
                        {
                            "structure_stop": _lvl,
                            "price": s.get("price"),
                            "low": s.get("low"),
                            "low_after_fill": low_since_fill(s, _since_snaps),
                            "at": now.strftime("%H:%M"),
                            "trigger_id": int(_ps["trigger_id"]),
                            "effective_from": str(_ps.get("effective_from")),
                            "stop_basis": _ps.get("basis"),
                        },
                    )
                )
        for et, one in (
            ("holding_blowup", judge_blowup(s, emitted.get((c, "holding_blowup")))),
            ("holding_gap_fade", judge_gap_fade(s, now_t, emitted.get((c, "holding_gap_fade")))),
        ):
            if one:
                hits.append((et, one, {}))
        done = levels_done.setdefault(c, set())
        lvls = script_levels(scripts.get(c), s.get("pre_close"))
        need_n = max([LEVEL_RECLAIM_MIN] + [(clause_minutes(v) or 0) - 1 for v in lvls.values()])
        hist = [
            dict(x["s"])
            for x in _rows(conn, _SQL_PREV_SNAPS, {"c": c, "d": d, "n": need_n})
            if x.get("s")
        ]
        for lv, srcs in lvls.items():
            for st, summ in [
                *judge_level(s, lv, done),
                *judge_level_repeat(s, lv, done, hist, clause_minutes(srcs)),
            ]:
                hits.append(
                    (
                        "holding_level",
                        (st, f"{summ} · 条款:{' | '.join(srcs)}"),
                        {"level": lv, "clauses": srcs},
                    )
                )
                done.add(st)
        # 🔴 W2b:封单骤减(上一拍 = 本 job 上一行摘要里这只票 · 缺 ⇒ 不出)
        weak = judge_seal_weakening(s, hist[0] if hist else None, now_t)
        if (
            weak
            and emitted.get((c, SEAL_WEAKEN_EVENT)) != weak[0]
            and seal_weak_gap_ok(emitted.get((c, SEAL_WEAKEN_EVENT)), now_t)
        ):
            prev_amt = seal_amount_yuan(hist[0]) if hist else None
            hits.append(
                (
                    SEAL_WEAKEN_EVENT,
                    weak,
                    {"seal_amount_yuan": seal_amount_yuan(s), "prev_seal_amount_yuan": prev_amt},
                )
            )
        # 🔴 派工单 C 组 C6.3(规则 `holding.positive_events`):持仓封板 ⇒ 必答「升不升档」(封板是确认的一种 · 再叫照 `rearm_step` · 见上 `seal_last`)
        #    🔴 全盘复盘 12-03 B-7:篮子昨收派发确认 ⇒ 封板也不发确认,改发转弱那一支(`holding_basket_weak` · 理由 distribution)
        _dist: bool | None = None
        _dinfo: dict[str, Any] = {}
        _seal_fire = False
        _seal_prev = seal_last.get(c)
        if s.get("sealed") is True:
            _after: Sequence[Mapping[str, Any]] = []
            if _seal_prev:
                _prev_dt: datetime | None = None
                try:
                    _prev_dt = datetime.fromisoformat(str(_seal_prev))
                except ValueError:
                    _prev_dt = None
                _day = _rows(conn, _SQL_SNAPS_DAY, {"c": c, "d": d})
                _after = (
                    snaps_since(_day, _prev_dt)
                    if _prev_dt is not None
                    else [dict(x["s"]) for x in _day if isinstance(x.get("s"), Mapping)]
                )
            _seal_fire = seal_rearm_fires(_seal_prev, _after, now)
        if _seal_fire:
            try:
                from src.analytics.holding_readings import basket_distribution_now

                with conn.transaction():
                    _dist, _dinfo = basket_distribution_now(conn, c, d)
            except Exception as e:  # noqa: BLE001 · 篮子读坏 ⇒ 按判不了(封板照发)
                logger.warning(
                    f"minute_watch · {c} 篮子状态读失败 · {type(e).__name__}: {e!s:.100}"
                )
        if _dist is True:
            from src.analytics.holding_readings import emit_basket_weak

            _wid = emit_basket_weak(
                conn,
                d=d,
                now=now,
                code=c,
                name=uni[c].get("name"),
                reason="distribution",
                ref=str(_dinfo.get("trade_date") or d),
                detail=(
                    f"篮子 #{_dinfo.get('basket_id')}({_dinfo.get('object_key') or '—'})昨收 {_dinfo.get('trade_date')} 派发确认"
                    f" · 此刻封板(现价 {s.get('price')} = 涨停 {s.get('limit_up')})也不算确认"
                ),
                extra={"basket": _dinfo, "sealed_at": now.strftime("%H:%M")},
                line_key=uni[c].get("line_key"),
            )
            if _wid is not None:
                ids.append(int(_wid))
        elif _seal_fire:
            _again = (
                f"开板后再封(上次叫 {_hm_of(_seal_prev) or '?'} · 之后开过板 · ≥{REARM_MIN_GAP_MIN} 分钟)· "
                if _seal_prev
                else ""
            )
            hits.append(
                (
                    POSITIVE_EVENT,
                    (
                        "sealed",
                        f"{_again}持仓封板(现价 {s.get('price')} = 涨停 {s.get('limit_up')})⇒ 必答升不升档"
                        "(加到确认档 / 满档 · 不加写读数 · 加仓照常过快核 · 只加盈利仓)",
                    ),
                    {
                        "kind": "sealed",
                        "price": s.get("price"),
                        "limit_up": s.get("limit_up"),
                        "rearm_of": _hm_of(_seal_prev) if _seal_prev else None,
                    },
                )
            )
        for et, hit, extra in hits:
            state, summary = hit
            row = _rows(
                conn,
                _SQL_INSERT,
                {
                    "d": d,
                    "w": injected_clock(
                        now
                    ),  # 评审 events S8:回放 / 验收 = 那一拍 · 生产 = 库钟写完那一刻
                    "category": "anomaly",
                    "scope": "individual",
                    "codes": Jsonb([c]),
                    "data": _jsonb(
                        {"source": "mcp_real", "at": now.isoformat(timespec="seconds"), **s}
                    ),
                    "analysis": _jsonb(
                        {
                            "event_type": et,
                            "label": EVENT_CN[et],
                            "state": state,
                            "name": uni[c].get("name"),
                            "summary": summary,
                            "prev_state": emitted.get((c, et)),
                            "role": {"holding": True},
                            "line_key": uni[c].get("line_key"),
                            "codes": [c],
                            "wake": _wake(et, c, uni[c]),
                            "semantics": "机械条件已满足的提示 · 不是指令 · 做不做T / 卖多少执行官按 spec §1.1 读法定(DEC-288)",
                            **extra,
                        }
                    ),
                    "meta": _jsonb(
                        _meta(f"{EVENT_CN[et]} · {state} · 0-LLM 判据纯函数", len(snaps))
                    ),
                },
            )
            ids.append(int(row[0]["id"]))
            emitted[(c, et)] = state
    # DEC-320 E:在途买入指令先离开限价、再落回限价 ⇒ 一单一天一次(状态按指令号记在摘要行 `directive_px` · 评审 #5 / #11)
    dpx_state: dict[str, str] = {}
    try:
        for r in _rows(conn, _SQL_LAST_DPX, {"d": d}):
            dpx_state = {str(k): str(v) for k, v in (r.get("x") or {}).items()}
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 从本拍重新记(要多等一次「离开限价」· 不猜)
        logger.warning(f"minute_watch · 在途买单到价状态读失败 · {type(e).__name__}: {e!s:.100}")
    for r in live_dirs:
        c, did8 = str(r["code"]), str(r["did"])[:8]
        st_key = f"met@{did8}"
        if c not in snaps:
            continue
        px = float(r["px"]) if r.get("px") is not None else None
        s = snaps[c]
        fire, nxt = directive_px_step(dpx_state.get(did8), s, px)
        if nxt is not None:
            dpx_state[did8] = nxt
        if not fire:
            continue
        row = _rows(
            conn,
            _SQL_INSERT,
            {
                "d": d,
                "w": injected_clock(
                    now
                ),  # 评审 events S8:回放 / 验收 = 那一拍 · 生产 = 库钟写完那一刻
                "category": "anomaly",
                "scope": "individual",
                "codes": Jsonb([c]),
                "data": _jsonb(
                    {"source": "mcp_real", "at": now.isoformat(timespec="seconds"), **s}
                ),
                "analysis": _jsonb(
                    {
                        "event_type": DIRECTIVE_PX_EVENT,
                        "label": EVENT_CN[DIRECTIVE_PX_EVENT],
                        "state": st_key,
                        "name": uni[c].get("name"),
                        "summary": (
                            f"在途买入指令 {did8} 限价 ≤{px} · 现价 {s.get('price')}(日低 {s.get('low')})· 未见成交回报"
                            " —— 按读数改挂 / 撤回(不是新指令 · DEC-320 E)"
                        ),
                        "decision_id": str(r["did"]),
                        "limit_px": px,
                        "shares": None if r.get("sh") is None else int(r["sh"]),
                        "role": {"holding": uni[c].get("holding")},
                        "codes": [c],
                        "wake": _wake(DIRECTIVE_PX_EVENT, c, uni[c]),
                        "semantics": "机械条件已满足的提示 · 不是指令",
                    }
                ),
                "meta": _jsonb(
                    _meta(f"{EVENT_CN[DIRECTIVE_PX_EVENT]} · {st_key} · 0-LLM", len(snaps))
                ),
            },
        )
        ids.append(int(row[0]["id"]))
        emitted[(c, DIRECTIVE_PX_EVENT)] = st_key
    srow = _rows(
        conn,
        _SQL_INSERT,
        {
            "d": d,
            "w": injected_clock(now),  # 评审 events S8:回放 / 验收 = 那一拍 · 生产 = 库钟写完那一刻
            "category": "summary",
            "scope": "global",
            "codes": Jsonb(codes),
            "data": _jsonb(
                {
                    "source": "mcp_real",
                    "at": now.isoformat(timespec="seconds"),
                    "per_code": {c: {**snaps.get(c, {}), **uni[c]} for c in codes},
                    "missing": [c for c in codes if c not in snaps],
                }
            ),
            "analysis": _jsonb(
                {
                    "n_codes": len(codes),
                    "pushed": len(ids),
                    "pushed_ids": ids,
                    # DEC-320 E:在途买单到价状态(armed = 见过现价在限价上方 · met = 已推)
                    "directive_px": dpx_state,
                    # 12-03 B-1:形态圈(谁有分钟级买点读数)· 并进报价圈的只数 · 报价圈并前 / 并后(战术事件按 `codes` 认圈)
                    "circle": {
                        "n": len(circle),
                        "codes": sorted(circle),
                        "added_n": len(circle_added),
                        "quote_n_before": quote_n_before,
                        "quote_n": len(codes),
                        **{
                            k: circle_meta.get(k)
                            for k in ("by_reason", "objects", "boards_basis", "error")
                            if k in circle_meta
                        },
                        "notes": list(circle_meta.get("notes") or [])[:10],
                    },
                }
            ),
            "meta": _jsonb(
                _meta(f"分钟盯盘一拍 · {len(codes)} 只 · 新事件 {len(ids)} 条", len(snaps))
            ),
        },
    )
    # 🔴 全盘复盘 12-03 B-12:写完快照之后、同一进程 —— 形态圈每只票用当天分钟快照算买点(⑥ 承接 · ⑩ 趋势回踩日内一半 ·
    #    ① ② ③ ⑯ 回踩判定 · 逆向候选止跌)并落事件(不等 5 分钟作业 · 事件时刻 = 写完那一刻 `written_at`)· 保存点:失败只少这一段
    forms_out: dict[str, Any] = {}
    if srow and circle:
        try:
            from src.fetch.minute_forms import run_minute_forms

            with conn.transaction():
                forms_out = run_minute_forms(
                    conn,
                    now,
                    uni=uni,
                    snaps=snaps,
                    quotes=quotes,
                    summary_id=int(srow[0]["id"]),
                    circle=circle,
                    plan=plan,
                    holdings=holdings,
                )
        except Exception as e:  # noqa: BLE001 · 形态买点这一段挂了 ⇒ 快照与持仓事件照落(记一笔)
            forms_out = {"error": f"{type(e).__name__}: {e!s:.160}"}
            logger.warning(f"minute_watch · 形态买点失败 · {forms_out['error']}")
    # 🔴 12-03 B-12(#1403):登记条件里引分钟报价可判的键(涨幅 · 分时均价 · 距涨停 · 距昨收)的,在这一拍判(不等成员表 5 分钟一拍)
    cond_out: dict[str, Any] = {}
    try:
        from src.fetch.desk_conditions_watch import minute_tick

        with conn.transaction():
            cond_out = minute_tick(conn, now=now, snaps=snaps)
    except Exception as e:  # noqa: BLE001 · 条件这一段挂了 ⇒ 交给每分钟 :40 秒的条件作业(记一笔)
        cond_out = {"error": f"{type(e).__name__}: {e!s:.120}"}
        logger.warning(f"minute_watch · 登记条件分钟判失败 · {cond_out['error']}")
    if ids or forms_out.get("events"):
        logger.info(
            f"minute_watch · @{now:%H:%M} codes={len(codes)} events={len(ids)} "
            f"form_events={forms_out.get('events', 0)} forms_ms={forms_out.get('ms')}"
        )
    return {
        "codes": len(codes),
        "quoted": len(snaps),
        "events": len(ids),
        "circle": len(circle),
        "circle_added": len(circle_added),
        "forms": {k: v for k, v in forms_out.items() if k != "event_ids"},
        "conditions": cond_out,
    }


def emit_holding_event(
    conn: Any,
    *,
    d: date,
    now: datetime,
    code: str,
    name: str | None,
    event: str,
    state: str,
    summary: str,
    extra: Mapping[str, Any] | None = None,
    line_key: str | None = None,
) -> int | None:
    """落一条持仓事件行(与本模块的持仓事件同形 · `task_id='minute_watch'` · `category='anomaly'` · 带 `wake` 块)· 返行号.

    派工单 C 组 C5 / C6 的新事件(该强不强 · 正面事件 · 次日预期表不及)由别的作业算出、经这里落 ⇒ 事件流按同一游标读到。
    同一票同一事件同一 `state` 当天已落过 ⇒ 不重落(返 None)。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            f"SELECT 1 FROM intraday_analysis WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'anomaly' "
            "AND stock_codes ? %(c)s AND analysis_layer->>'event_type' = %(e)s AND analysis_layer->>'state' = %(s)s LIMIT 1",
            {"d": d, "c": code, "e": event, "s": state},
        )
        if cur.fetchone() is not None:
            return None
    info = {"holding": True, "name": name, "line_key": line_key}
    row = _rows(
        conn,
        _SQL_INSERT,
        {
            "d": d,
            "w": injected_clock(now),  # 评审 events S8:回放 / 验收 = 那一拍 · 生产 = 库钟写完那一刻
            "category": "anomaly",
            "scope": "individual",
            "codes": Jsonb([code]),
            "data": _jsonb(
                {"source": "pg", "at": now.isoformat(timespec="seconds"), **(extra or {})}
            ),
            "analysis": _jsonb(
                {
                    "event_type": event,
                    "label": EVENT_CN.get(event, event),
                    "state": state,
                    "name": name,
                    "summary": summary,
                    "role": {"holding": True},
                    "line_key": line_key,
                    "codes": [code],
                    "wake": _wake(event, code, info, state=state),
                    "semantics": "机械条件已满足的提示 · 不是指令 · 减 / 留 / 升不升档执行官按读数定",
                    **dict(extra or {}),
                }
            ),
            "meta": _jsonb(_meta(f"{EVENT_CN.get(event, event)} · {state} · 0-LLM 判据纯函数", 1)),
        },
    )
    return int(row[0]["id"]) if row else None


def _wake(
    event: str, code: str, info: Mapping[str, Any], *, state: str | None = None
) -> dict[str, Any]:
    """事件行 `analysis_layer.wake`(答法按叫醒面名单 `line_pulse.answer_of` · 持仓的事带范围标 `holding` · 叫醒面同一形状).

    持仓转弱 `holding_basket_weak` 按这一条的理由答(`state` = `<理由>@<参照>`):「走或留」那几条必答;
    「篮子进待分流」只是提醒(`holding_readings.WEAK_ASK`)⇒ 必读 · 不记未解释(12-04 验收 D2)。"""
    from src.fetch.line_pulse import ANSWER_MUST, ANSWER_READ, SCOPE_HOLDING, answer_of

    scope = [SCOPE_HOLDING] if info.get("holding") else []
    ans = answer_of(event, scope)
    if event == BASKET_WEAK_EVENT and ans == ANSWER_MUST:
        from src.analytics.holding_readings import WALK_OR_STAY_REASONS, WEAK_REASONS

        reason = str(state or "").split("@", 1)[0]
        if reason in WEAK_REASONS and reason not in WALK_OR_STAY_REASONS:
            ans = ANSWER_READ
    return {
        "event": event,
        "object": {
            "kind": "holding" if info.get("holding") else "directive",
            "key": code,
            "name": info.get("name"),
            "line_key": info.get("line_key"),
        },
        "must_answer": ans == ANSWER_MUST,
        "answer": ans,
        "scope": scope,
        "rearm": "状态变一次叫一次",
    }


_SQL_LAST_DPX = f"""
SELECT analysis_layer->'directive_px' AS x FROM intraday_analysis
WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'summary' AND analysis_layer ? 'directive_px'
ORDER BY id DESC LIMIT 1
"""


#: 🔴 2026-11-09(P3 接缝):涨停池快照 09:30 ~ 09:45 改成每分钟一拍(`intraday_limit_watch_open`)⇒「两拍」= 两张快照
#:   **间隔 ≥ 5 分钟**(与宿主 5 分钟拍同一把尺 · 容 30 秒抖动)· 不让 1 分钟快拍把「两拍」变成 1 分钟确认
SNAP_PAIR_MIN_GAP_SEC = 270


def snap_ts(s: Any) -> datetime | None:
    """快照时刻串 → datetime(纯函数 · 读不出 ⇒ None)."""
    if isinstance(s, datetime):
        return s
    try:
        return datetime.fromisoformat(str(s).strip().replace("Z", "+00:00"))
    except ValueError:
        return None


_SQL_PREV_SNAPS = f"""
SELECT data_layer->'per_code'->%(c)s AS s FROM intraday_analysis
WHERE date = %(d)s AND task_id = '{TASK_ID}' AND category = 'summary'
ORDER BY id DESC LIMIT %(n)s
"""


#: 主线页 / 归属表读不到时 `night_line_info` 的原因句(读方据此判读数缺 · 写口 / 叫醒同一句)
NIGHT_PAGE_GAP_WHY = "读数缺位:昨夜主线页读不到(归属判不了)· 等读数恢复"
NIGHT_HOMES_GAP_WHY = "读数缺位:昨夜主线页归属表读不到 · 等读数恢复"


def night_line_info(
    conn: Any, d: date, codes: Sequence[str], written: Mapping[str, Sequence[int]] | None = None
) -> tuple[dict[str, dict[str, Any]] | None, str]:
    """一只票「本线」的昨夜成员(唯一取成员函数 · 2026-11-16 B 路评审必改 1)· 返 ({码: {members, name, key, cid}}, '') 或 (None, 原因).

    票集 = 昨夜主线页**全部簇**的命中票 ∪ 这几只 ⇒ 按归属表(`load_line_homes` · DEC-306 一票一源)认到本线的都是成员 ——
    票列在别的簇、归属认到本线照算(原 `desk_act._with_written_line_members` 只拿庭写那一簇自己的命中票去查归属 ⇒ 少数家数)。
    `written` = {码: 庭写的簇号}(非授权的庭写线)⇒ 这几只按庭写的那一簇认本线;其余按本票昨夜归属线。没有线的票不在返回里;
    主线页 / 归属表读不到 ⇒ (None, 原因)= 读数缺(调用方不许数成 0 家)。
    读方:2026-11-24 现查已无生产调用方(原读方写口放弃条款、本线确认、晚确认、梯队转正都已随 DEC-338 退役);
    规则 `line.one_stock_one_source` 的执行点已在 `ff14ab49a` 摘掉(登记表与 DEC §1.6 同批订正),函数本体零调用方、留给后面的包删。"""
    from src.db.line_key import _hits, load_line_context, load_line_homes

    clusters, _drivers, inputs = load_line_context(conn, [], d)
    if not inputs.get("mainline"):
        return None, NIGHT_PAGE_GAP_WHY
    univ = {str(c) for c in codes}
    for cl in clusters:
        univ |= _hits(cl)
    homes = load_line_homes(conn, clusters, sorted(univ))
    if homes is None:
        return None, NIGHT_HOMES_GAP_WHY
    out: dict[str, dict[str, Any]] = {}
    for c in (str(x) for x in codes):
        cid: Any = None
        if (
            written and c in written
        ):  # 庭写的那一簇(簇号不在昨夜主线页 ⇒ 不给 · 不换成本票机器归属线)
            want = {int(x) for x in written[c] or []}
            row = next(
                (
                    r
                    for r in clusters
                    if r.get("cluster_id") is not None and int(r["cluster_id"]) in want
                ),
                {},
            )
            ck = str(row.get("cluster_key") or "")
            cid = row.get("cluster_id")
        else:  # 本票昨夜归属线(归属可以是当天强概念 · 不在页上也认)
            h = homes.get(c)
            ck = str(getattr(h, "cluster_key", "") or "")
            row = next((r for r in clusters if str(r.get("cluster_key") or "") == ck), {})
            cid = getattr(h, "cluster_id", None) or row.get("cluster_id")
        if not ck:
            continue
        out[c] = {
            "members": {x for x, hh in homes.items() if getattr(hh, "cluster_key", None) == ck}
            | {c},
            "name": str(row.get("cluster_name") or ck),
            "key": ck,
            "cid": int(cid) if cid is not None else None,
        }
    return out, ""


# 🪦 `_night_members`(把 `night_line_info` 摊成三张表 · 只给已退役的梯队转正用)零调用方 ⇒ 2026-11-24 旧名字清理已删(DEC-338)


#: 🔴 2026-11-09 叫醒去重(作战台设计 C2 · 两稿 §C2):同一形态离开后再回来、距上次叫醒 ≥ 这么多分钟 ⇒ 可再叫醒
#:   (原「一天一次」:11-09 下午事件少,大半是上午叫过就不再叫 · `tactic_events.dedupe` / 本模块梯队转正同改)
REARM_MIN_GAP_MIN = 15


def _hm_minutes(hm: str | None) -> int | None:
    m = re.match(r"^(\d{1,2}):(\d{2})", str(hm or ""))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


# rule:desk.rearm_dedupe
# rule:bench.conversion_strong_path
def rearm_step(
    prev: Mapping[str, Any] | None, on_now: bool, hm: str, *, gap_min: int = REARM_MIN_GAP_MIN
) -> tuple[bool, dict[str, Any]]:
    """叫醒去重状态机(纯函数 · C2)· 返 (这拍叫不叫, 新状态).

    状态 `{last_fire: 'HH:MM' | None, off: bool}`:从没叫过 ∧ 成立 ⇒ 叫;叫过之后先要有一拍**不成立**(`off`)、
    再成立且距上次叫 ≥ `gap_min` 分钟 ⇒ 再叫(失效后重新成立);上次时刻读不出(`'?'` · 进程重启丢了状态)⇒ 只要见过不成立就可再叫。
    """
    p = dict(prev or {})
    last = p.get("last_fire")
    off = bool(p.get("off"))
    if not on_now:
        return False, {"last_fire": last, "off": True if last else off}
    if not last:
        return True, {"last_fire": hm, "off": False}
    if not off:
        return False, {"last_fire": last, "off": False}
    a, b = _hm_minutes(last), _hm_minutes(hm)
    if a is not None and b is not None and b - a < gap_min:
        return False, {"last_fire": last, "off": True}
    return True, {"last_fire": hm, "off": False}


# 🪦 DEC-338 最后一轮清扫:十个调用即抛的占位(梯队转正 `judge_conversion` / `judge_strong` / `_bench_conversions` ·
#    已删的清单晚确认 `late_confirm_targets` / `late_confirm_step` / `_list_late_confirms` · 已删的本线确认门 `line_open_step` /
#    `line_open_rearm` / `_line_open_wakes` · 冒头 `_emergent_ready`)与无调用方的 `line_wait_candidates` 连登记表执行点一起删。


@scheduled_job(
    trigger="cron",
    operation="minute_watch",  # 字面量(`job_registration_drift` 静态扫描只认字面量)· = TASK_ID
    trading_day_only=True,
    day_of_week="mon-fri",
    hour="9-14",
    minute="*",
    max_instances=1,
    coalesce=True,
)
def job_minute_watch(now: datetime | None = None) -> dict[str, Any]:
    """交易日 09:31~11:30 / 13:00~14:57 每分钟 · 持仓 ∪ 盯盘面 ∪ 在途指令快照 + 持仓事件 + 在途买单到价(2026-10-14用户拍板 · DEC-338 W2b)."""
    from src.db.pool import db_session

    n = now or now_cn()
    if not in_run_window(n.time()):
        return {"skipped": "outside_window"}
    try:
        with db_session() as conn:
            # 🪦 包 B2(派工单 B2-1.3):夜里恐慌腿的到点叫醒 `panic_leg_due` 与这里每拍的兜底一起退场 ——
            #    恐慌日的宽基改白天 14:40 恐慌格成立叫醒(`panic_grid`)+ 次日 09:25:40 补仓叫醒(`panic_topup`)
            out = run_minute_watch(conn, n)
            conn.commit()
            # 🔴 派工单 C 组 C6(规则 `holding.underperform_peers` / `holding.positive_events`):线表出新拍 ⇒ 每只持仓一组持有期读数
            #    + 该强不强 / 线扩散正面事件 · C5(`holding.next_day_three_branches`):10:00 那一次结算次日预期表 · 各自保存点 · 失败只少这一段
            try:
                from src.analytics.holding_readings import run_holding_readings

                with conn.transaction():
                    out["holding_readings"] = run_holding_readings(conn, n)
                conn.commit()
            except Exception as e:  # noqa: BLE001
                logger.warning(f"minute_watch · 持有期读数失败 · {type(e).__name__}: {e!s:.160}")
            try:
                from src.db.expect_settlement import settle_if_due

                with conn.transaction():
                    out["expect_settle"] = settle_if_due(conn, n, check_point="10:00")
                conn.commit()
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    f"minute_watch · 次日预期表 10:00 结算失败 · {type(e).__name__}: {e!s:.160}"
                )
            # 🔴 全盘复盘 12-03 B-9:篮子昨收派发确认 / 待分流 · 票连续弱于篮子 · 事件账两条走 ⇒ 09:35 第一拍叫(各自保存点)
            try:
                from src.analytics.holding_readings import run_basket_daily_wakes

                with conn.transaction():
                    out["basket_daily_wakes"] = run_basket_daily_wakes(conn, n)
                conn.commit()
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    f"minute_watch · 篮子日读数叫醒失败 · {type(e).__name__}: {e!s:.160}"
                )
            return out
    except Exception as e:  # noqa: BLE001 · 结果带错因 ⇒ registry 软失败告警
        logger.error(f"minute_watch · {type(e).__name__}: {e!s:.200}")
        return {"error": f"{type(e).__name__}: {e!s:.200}"}


__all__ = [
    "BASKET_WEAK_EVENT",
    "BLOWUP_BREAK_PCT",
    "DIRECTIVE_PX_EVENT",
    "EVENT_CN",
    "GAP_FADE_OPEN_PCT",
    "GAP_FADE_UNTIL",
    "LIMIT_SNAP_FRESH_MIN",
    "REARM_MIN_GAP_MIN",
    "SEAL_WEAKEN_FRAC",
    "SNAP_PAIR_MIN_GAP_SEC",
    "TASK_ID",
    "directive_px_step",
    "in_run_window",
    "job_minute_watch",
    "judge_blowup",
    "judge_directive_px",
    "judge_gap_fade",
    "judge_level",
    "judge_level_repeat",
    "judge_seal_weakening",
    "seal_weak_gap_ok",
    "night_line_info",
    "rearm_step",
    "seal_rearm_fires",
    "run_minute_watch",
    "script_levels",
    "seal_amount_yuan",
    "snap_ts",
    "snapshot_row",
    "universe",
]
