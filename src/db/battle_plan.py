"""作战计划落库与校验(DEC-283 D5 · R4 → DEC-338 改形)· 写口 MCP `record_battle_plan` · 读口 MCP `query_battle_plan`.

## 一份作战计划现在是什么(DEC-338 · 夜里不再出买单)

夜庭收尾产出的一行 `battle_plan_daily`,只装四样:

- **环境档**:机器锚(`env_gear_daily` · 收盘口径)+ AI 定档(只许在机器档上下调一档 · 调档写 ≥2 条读数理由)
- **每只持仓的明日剧本** `holdings_scripts`:持有理由是否仍成立 · 竞价两档 · 止损 · 卖出纪律 `sell_plan` ·
  「档位 X% vs 实仓 Y%:降不降、降哪只」· 资金假设 · 研究链格;夜里止损只升不降(DEC-330 A1 / A2)·
  短窗点火单到期默认卖出档(DEC-330 B6)· 持有不挂日历(DEC-314 A-5)—— 白天执行官没裁时,机器照这里写好的卖出腿代卖
- **账户回撤格** `portfolio_line`(段 A 第 0 格)
- **恐慌腿** `panic_legs`(恐慌格那晚 · 只收三只宽基 ETF · DEC-323):夜里唯一的买入决定;**不武装到价买入腿** ——
  09:25:40 机器发 `panic_leg_due` 叫醒执行官,执行官挂这条恐慌腿的决策下指令

票的论点与论点死线走 `record_card_judgement(kind='stock')`,线的强 / 坏条件走 `record_card_judgement(kind='line')`,
买入由执行官白天按盘面下(`record_decision` · `reason_class='desk_entry'`)。原先住在这一行的买单那一半
(`items` · `lines` · `emergent` · `pick_skips` · `demoted` · `premise_answers` · `research_seat`)DEC-338 起已退役、停写:
写口传了即拒收并指路(`RETIRED_PAYLOAD_KEYS`),列留着读历史行(迁移只加不删 · 铁律 35)。

⚠️ DEC-283 钦定(2026-10-11)· DEC-338 改形(2026-11-23)· 重大变更需用户当场拍板
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime, time
from typing import Any

from psycopg.rows import dict_row

from src.analytics import env_gear as eg
from src.core.logging import get_logger
from src.core.quick_check import SINGLE_CAP
from src.core.time_utils import _CN_TZ, now_cn  # noqa: PLC2701 · 北京时区常量(庭日窗口起点)

logger = get_logger("db")


SAME_LINE_MAX = 2


WHY_NOT_SCALE_RESEARCH_ONLY = "research_only"


#: 六种买法(D4-1 · 蓝图 §11.2 ①~④ · DEC-289 P7-1 ⑤⑥ 一致看多两形态)
TACTICS: dict[str, str] = {
    "leader_dip": "① 龙头分歧低吸",
    "lps_pullback": "② 首板后缩量回踩(LPS)",
    "spring": "③ 弱转强(Spring · 等收回确认)",
    "tail_confirm": "④ 尾盘确认",
    # 不是第七种买法:只许恐慌格成立那晚、只许三只宽基 ETF(`validate_playbook` + `beta_rebound_panic_errs` 核 · rule:etf.beta_rebound)
    "beta_rebound": "恐慌腿(宽基 ETF · 恐慌格成立)",
    # DEC-289 P7-1(2026-10-16 · 设计稿 §16-1):一致看多两形态是两种买法
    "consensus_lock": "⑤ 一致看多·锁仓(首次分歧换手回封 · 一字 / 全天封死不排队,等开板后回封)",
    "consensus_absorb": "⑥ 一致看多·承接(盘中分歧且承接确认才买 · 不追)",
}


RETIRED_TIME_STOP_KEYS: tuple[str, ...] = ("time_stop_td", "time_stop")


#: 卖出档里的时间止损写法:「N 日 / N 个交易日 / N 天(内)」之后 4 字内出现否定(不 / 没 / 未)——
#:   「2 日不按剧本走」「2 个交易日不站 X 就走」「3 天不涨」「2 日内未兑现」都算(按天数走 · DEC-314 A-5);
#:   「5 日均线不破不走」「跌破 5 日线」「10 日线未收回」这类读均线的条款不命中(`日` 后紧跟「线 / 均线」排除 · 单测钉)。
#:   终审(2026-10-29)真库回放:旧式只认「紧跟否定 + 按剧本 / 涨 …」⇒ 含「N 日」的 30 条卖出档漏 9 条。
#:   字符类里的全角标点写成 \uff0c / \uff1b(11-02 抓到它曾被归一成两个半角 ⇒ 跨全角分句也命中);天数后紧跟的一个逗号照算(「3 天，不涨走」仍拦)。
#:   `#1082`:「≥41.38(10-30 日高)未封」是价位注释不是天数 ⇒ 月日写法(前面是 `-` / `/` / `月`)与「日高 / 日低 / 日开 / 日收」排除。
#:   12-04 验收 D4:天数写成中文数字(「三日不涨走」「两个交易日没站上就走」)原先照收 ⇒ 天数认阿拉伯数字与中文数字两种写法。
#:   中文数字前是「最后 / 次 / 前 / 上 / 下 / 第 / 同 / 每」的不算天数(只排「最后」不排单个「后」:「买入后三日不涨走」照拦)(「次一交易日」「前一交易日」「最后一个交易日」「同一日」是日子不是天数 ·
#:   评审 12-04 生产回放:不排除会多拒 10 月剧本里两条事件截止日「10-30 前最后一个交易日 · 不再后延」)。
TIME_STOP_CLAUSE_RE = re.compile(
    r"(?<![\d\-/月.])(?:\d+|(?<!最后)(?<![次前上下第同每])[一二两三四五六七八九十]+)\s*(?:个)?(?:交易)?[日天](?!均?线|[高低开收])(?:内)?[,\uff0c]?[^,\uff0c;\uff1b。]{0,4}?(?:不|没|未)"
)


TIME_STOP_RETIRED_MSG = (
    "时间止损已撤(DEC-314 A-5 · 持有不挂日历:持有只看一致看多是否失效与 A 类底线 · DEC-289 P5)"
)


NEW_CONFIRM_MIN_CHARS = 15


#: `sell_plan[0]` 是不是「降到单只上限内 / 清」(纯文本判 · 按现价走,不是等反抽):降到 / 减到 / 卖到 … 上限 / N% · 或清仓
REDUCE_TO_CAP_RE = re.compile(
    r"(?:降到|降至|减到|减至|卖到|卖至|压到|压至)[^。;；]{0,20}?(?:上限|\d{1,2}(?:\.\d+)?\s*%)|清仓|全清|卖完|全部卖出"
)


REBOUND_CLAUSE_RE = re.compile(r"反抽|反弹|冲高|修复|触及|站上|≥")


#: 段 A 第 0 格「账户回撤格」原文最少字数(`len()` 口径 · DEC-287 L-8 · W1-E E.4 · 迁移 0304):短于它 = 没写读数
PORTFOLIO_LINE_MIN_CHARS = 10


_BUY_ACTIONS = ("buy", "conditional_buy")


_HOLDING_REQUIRED = (
    "code",
    "thesis_holds",
    "basis",
    # 🔴 派工单 C 组 C5(DEC-341 · 规则 `holding.next_day_three_branches`):`auction` 不再是必填键 —— 次日预期表三支 `expect`
    #    必填(旧键 `auction{miss, meet}` 照收并折算 · `expect_settlement.normalize_script_expect` 核两样都没有就拒)
    "stop",
    # DEC-288 ①(2026-10-14):`can_t` 退役 —— 做T 由执行官盘中按实时读数定,夜里不写(旧行带着也不报错)
    "gear_vs_actual",
    # 用户 2026-10-12 拍板:持仓剧本也写卖出纪律(执行官的持仓卖出指令引 sell_plan[i] · 段 C 分得清庭条款与临场判断)
    "sell_plan",
)


#: 首笔与买单 target 的容差(卡面一位小数抄写误差)
_PCT_TOL = 0.005


class BattlePlanError(ValueError):
    """校验不过(回执逐条列出 · 不静默改写)."""


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x else x


def _auction_miss_pct_errs(who: str, auc: Any) -> list[str]:
    """剧本 `auction.miss_below_pct`(可选 · 用户 2026-10-12 拍板):竞价涨幅低于此数(%)= 不及预期 ——
    战术事件 ⑥ 优先读它(文字档 `miss` 照写不变 · 解析文字只作兜底)。只核「写了就必须是数字」,不强制写。"""
    if (
        not isinstance(auc, dict)
        or "miss_below_pct" not in auc
        or auc.get("miss_below_pct") is None
    ):
        return []
    v = auc.get("miss_below_pct")
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return [
            f"{who} · auction.miss_below_pct 必须是数字(竞价涨幅 % · 如 -2 表示低于 −2% 算不及预期)· 收到 {v!r}"
        ]
    if not -20 <= float(v) <= 20:
        return [f"{who} · auction.miss_below_pct={v} 超出竞价涨幅合理范围 [-20, 20]"]
    return []


# rule:holding.no_calendar
def time_stop_errs(
    label: str, script: dict[str, Any], *, allow_expiry_clause: bool = False
) -> list[str]:
    """剧本里的时间止损(纯函数 · DEC-314 A-5):时间止损键在 ⇒ 拒;卖出档里的「N 日不按剧本走就走」⇒ 拒.

    🔴 DEC-330 B6:`allow_expiry_clause=True`(短窗点火单兑现窗到期那晚 · `short_ignition_due_facts` 认出的仓)⇒ 卖出档里的
    到期类时间条款放行(时间止损键照拒 —— 它是机器腿的旧形状,这里只许写成执行官按文本核的卖出档)。
    """
    errs: list[str] = []
    for k in RETIRED_TIME_STOP_KEYS:
        if script.get(k) not in (None, "", [], {}):
            errs.append(f"{label} · `{k}` 不再收 —— {TIME_STOP_RETIRED_MSG};删掉这一键重交")
    if allow_expiry_clause:
        return errs
    sp = script.get("sell_plan")
    for i, clause in enumerate(sp if isinstance(sp, list) else []):
        e = time_stop_clause_err(f"{label} · sell_plan[{i}]", clause)
        if e:
            errs.append(e)
    return errs


# rule:holding.no_calendar
def time_stop_clause_err(where: str, clause: Any) -> str | None:
    """一条卖出条款是不是按天数走的时间条款(纯函数 · DEC-314 A-5)⇒ 报错句 / None.

    夜里剧本 `sell_plan[i]`(`time_stop_errs`)与白天盘中买入的次日剧本 `sell_rule`(`desk_act.validate_next_day_plan`)
    同一把尺、同一句报错 —— 判法只在 `TIME_STOP_CLAUSE_RE` 一处(登记表 `holding.no_calendar`)。"""
    if isinstance(clause, str) and TIME_STOP_CLAUSE_RE.search(clause):
        return (
            f"{where}「{clause[:40]}」是按天数走的时间条款 —— {TIME_STOP_RETIRED_MSG};"
            "卖出档写价位 / 量价 / 线状态条件"
        )
    return None


AWAIT_MR_TOKEN = "AWAIT_MR"


def await_mr_errs(payload: Any, path: str = "") -> list[str]:
    """递归找 payload 里仍含 `AWAIT_MR_TOKEN` 的字符串(纯函数 · 返拒因 · 带字段路径)."""
    out: list[str] = []
    if isinstance(payload, str):
        if AWAIT_MR_TOKEN in payload:
            out.append(
                f"{path or '(根)'} 仍是备料占位 {AWAIT_MR_TOKEN}:这一格依赖研判场今晚结论,"
                "按研判场收工后重渲的证据包(持仓 × 研究链页 / 研判场终稿)写实再交"
            )
    elif isinstance(payload, dict):
        for k, v in payload.items():
            out += await_mr_errs(v, f"{path}.{k}" if path else str(k))
    elif isinstance(payload, list):
        for i, v in enumerate(payload):
            out += await_mr_errs(v, f"{path}[{i}]")
    return out


# ── 写口停收的入参(DEC-338 · 夜里不再出买单)────────────────────────────────────────────────
#: 传了(值不是 None)⇒ 整份拒收并指路(不静默丢 · 本模块校验不过一律逐条列出)
RETIRED_PAYLOAD_KEYS: dict[str, str] = {
    "items": (
        "`items` 已退役(DEC-338 起退场:夜里不再出买单)—— 票的一句论点与论点死线写 "
        "`record_card_judgement(kind='stock')`,买入由执行官白天按盘面下(恐慌日的宽基也是 · 庭只给已买的恐慌仓写离场剧本)"
    ),
    "lines": (
        "`lines` 已退役(DEC-338 起退场)—— 线明天怎样算强 / 怎样算坏、线内角色、一条最强反方、是不是明日主攻,"
        "写 `record_card_judgement(kind='line')`"
    ),
    "emergent": (
        "`emergent` 已退役(DEC-338 起退场)—— 新线由机器盘中认(线起 / 线成形事件叫醒执行官),夜里不写预案"
    ),
    "emergent_skips": "`emergent_skips` 已退役(DEC-338 起退场 · 随 `emergent` 一起)—— 删掉这个键重交",
    "pick_skips": (
        "`pick_skips` 已退役(DEC-338 起退场)—— 线级最强票只写一句论点与论点死线 `record_card_judgement(kind='stock')`"
    ),
    "not_carried": (
        "`not_carried` 已退役(DEC-338 起退场:夜里不再有买单 ⇒ 没有要答续不续的在途单)—— 删掉这个键重交"
    ),
    "premise_answers": (
        "`premise_answers` 已退役(DEC-338 起退场 · 线前提复盘的写方已删)—— 线的判断写 `record_card_judgement(kind='line')`"
    ),
    "research_seat": (
        "`research_seat` 已退役(DEC-338 起退场 · 只印字没有读方)—— 研究方向的判断写方向图(`record_active_direction`)"
    ),
    # 🔴 派工单 C 组 C5.2(DEC-341 · W0-SPEC §4.0「恐慌格」· 规则 `etf.beta_rebound`):夜里不再写恐慌腿
    "panic_legs": (
        "`panic_legs` 已退役(DEC-338 单列 · DEC-341 起庭不写买入腿)—— 恐慌日的宽基由执行官当天尾盘按恐慌格读数买(先买一半 · 次日竞价至 10:00 "
        "视高开补另一半 · 五行 `book='contra'` · `entry_class='panic_index_etf'`);庭当晚只给**已买的**恐慌仓在 "
        "`holdings_scripts` 里写离场剧本(复核点 · 灾难止损照抄 · 买入后第 3 个交易日 14:30 复核点)"
    ),
}


def retired_payload_errs(payload: Any) -> list[str]:
    """写口停收的入参(纯函数 · DEC-338):值为真 ⇒ 一条报错带指路.

    W5n 回修 R6:判据与 `record_trade_plan` / `review_trade_plan` 的停收入参统一成「真值」——
    空列表 / 空字典 / None / False / 空串不算传了(照旧习惯带个 `items=[]` 的不拒)。
    """
    if not isinstance(payload, dict):
        return []
    return [why for k, why in RETIRED_PAYLOAD_KEYS.items() if payload.get(k)]


# rule:etf.beta_rebound
def beta_rebound_panic_errs(conn: Any, legs: Any, court_day: date) -> list[str]:
    """写了恐慌腿 ⇒ 数据日恐慌格必须成立(机器核 · 隐波读不到当日 ⇒ 不成立 · 宁可不开)."""
    codes = [
        str(leg.get("code"))
        for leg in (legs if isinstance(legs, list) else [])
        if isinstance(leg, dict) and leg.get("code")
    ]
    if not codes:
        return []
    from src.fetch.money_structure import panic_reading

    with conn.cursor(row_factory=dict_row) as cur:
        # 周末开庭时庭日是周六 / 周日:恐慌格看不晚于庭日的最近一个交易日
        row = cur.execute(
            "SELECT max(trade_date) AS d FROM benchmark_quotes WHERE code = '000852' AND trade_date <= %s",
            (court_day,),
        ).fetchone()
        d = row["d"] if row and row["d"] else court_day
        ok, why = panic_reading(cur, d)
    return [] if ok else [f"{codes} · 恐慌腿要恐慌格成立,而 {d}:{why}"]


# rule:plan.dead_line_above_limit_down
def dead_line_floor_errs(
    conn: Any, *, holdings_scripts: Any, plan_date: date, **_retired: Any
) -> tuple[list[str], list[str], list[str]]:
    """死线不落跌停价(R5 · 2026-11-16 · #1222 ①)· 持仓半 · 返 (拒收错误 恒空, 未核提示, 多日线提示) · 判法与改法 → `limit_down_guard`.

    持仓剧本 `holdings_scripts[]` 的 `stop` + `sell_plan[]` 跌破价服务日碰不到 ⇒ **只提示**(回执 `limit_down_hints` ·
    多日线 / 分层线 · 主会话 2026-11-16 定);最近收盘读不到的码照收、回执印一句未核。
    🪦 买入半(清单剧本 / 梯队条件剧本的竞价死线与 `abandon[]` 跌破价拒收)DEC-338 起随两列停收删;
    旧入参 `items` / `lines` 照收不读(`**_retired`)。
    """
    from src.db.limit_down_guard import (
        dead_line_hints,
        holding_script_lines,
        load_serving_floors,
        unchecked_note,
    )

    scripts: list[tuple[str, str, list[Any]]] = []
    for h in holdings_scripts if isinstance(holdings_scripts, list) else []:
        if isinstance(h, dict):
            c = str(h.get("code") or "")
            scripts.append((f"持仓剧本 {c}", c, holding_script_lines(h, own_code=c)))
    scripts = [s for s in scripts if s[1] and s[2]]
    if not scripts:
        return [], [], []
    why: dict[str, str] = {}
    floors = load_serving_floors(conn, [s[1] for s in scripts], serving_day=plan_date, why=why)
    hints: list[str] = []
    for who, c, ln_ in scripts:
        hints += dead_line_hints(who, ln_, floors.get(c))
    note = unchecked_note(
        "作战计划", [s[1] for s in scripts if floors.get(s[1]) is None], plan_date, why=why
    )
    return [], [note] if note else [], hints


def money_hypothesis_errs(holdings_scripts: Any) -> list[str]:
    """DEC-289 P4-D / W9(纯函数):每只持仓剧本必带一行资金假设(白天执行官验证卖压与承接要它)."""
    from src.core.money_hypothesis import money_hypothesis_errors

    errs: list[str] = []
    for h in holdings_scripts if isinstance(holdings_scripts, list) else []:
        h = h if isinstance(h, dict) else {}
        errs += money_hypothesis_errors(f"持仓 {h.get('code') or '?'}", h.get("money_hypothesis"))
    return errs


RESEARCH_VIEW_STANCES = ("agree", "conflict", "no_view")


RESEARCH_VIEW_FOLLOWS = ("research", "script")


RESEARCH_VIEW_NOTE_MIN = 15


def validate_holdings_research_view(scripts: Any, covered: dict[str, list[str]]) -> list[str]:
    """`covered` = {持仓码: [它所在的研究链 direction_key …]}(active ∪ parked 方向的 key_stocks 口径)· 只核这些持仓.

    每只在研究链上的持仓剧本必带 `research_view = {direction_key, stance ∈ agree / conflict / no_view, note}`;
    `conflict` 再带 `follows ∈ research / script`(冲突时本仓剧本听谁的 —— 段 C 与周会分得清两条路各自的结果);
    `note` ≥ `RESEARCH_VIEW_NOTE_MIN` 字(一致写研究链哪条结论支持本剧本;冲突写哪条读数打架;无判断写研究层为什么今夜没给)。
    """
    if not isinstance(scripts, list) or not covered:
        return []
    errs: list[str] = []
    for s in scripts:
        if not isinstance(s, dict):
            continue
        c = str(s.get("code") or "")
        if c not in covered:
            continue
        keys = covered[c]
        rv = s.get("research_view")
        hint = (
            f"持仓 {c} 在研究链 {keys} 上 ⇒ 明日剧本必带 research_view = "
            "{direction_key, stance: agree / conflict / no_view, note[, follows: research / script]}"
            "(读证据包「持仓 × 研究链」页的研判场持仓提示与分链文件 · 2026-10-18 研究 → 持仓接缝 · 不是闸)"
        )
        if not isinstance(rv, dict):
            errs.append(hint)
            continue
        stance = str(rv.get("stance") or "")
        if stance not in RESEARCH_VIEW_STANCES:
            errs.append(
                f"持仓 {c} · research_view.stance 须为 {list(RESEARCH_VIEW_STANCES)}(给的是 {stance or '空'})"
            )
        if str(rv.get("direction_key") or "") not in keys:
            errs.append(f"持仓 {c} · research_view.direction_key 须为它所在的研究链之一 {keys}")
        note = str(rv.get("note") or "").strip()
        if len(note) < RESEARCH_VIEW_NOTE_MIN:
            errs.append(
                f"持仓 {c} · research_view.note 太短({len(note)} 字 < {RESEARCH_VIEW_NOTE_MIN})—— 一致写研究链哪条结论支持本剧本;"
                "冲突写哪条读数打架;无判断写研究层今夜为什么没给"
            )
        if stance == "conflict" and str(rv.get("follows") or "") not in RESEARCH_VIEW_FOLLOWS:
            errs.append(
                f"持仓 {c} · research_view.stance=conflict 必带 follows ∈ {list(RESEARCH_VIEW_FOLLOWS)}(冲突时本仓剧本听谁的)"
            )
    return errs


def holdings_research_coverage(conn: Any, codes: list[str]) -> dict[str, list[str]]:
    """持仓码 → 它所在的研究链(active ∪ parked 方向的 key_stocks 口径)· 不在任何方向的码不出现."""
    from src.db.research_view import _as_list, _directions_for

    out: dict[str, list[str]] = {}
    for r in _directions_for(conn, codes) if codes else []:
        ks = {str(k.get("code")) for k in _as_list(r.get("key_stocks")) if isinstance(k, dict)}
        for c in codes:
            if c in ks:
                out.setdefault(c, []).append(str(r["direction_key"]))
    return out


#: 剧本条款里写死的卖出股数(「卖 N 股」「减 N 股」· 数后紧跟「股」)
_SHARES_IN_CLAUSE_RE = re.compile(r"(\d[\d,]*)\s*股")


def script_lot_hints(scripts: Any) -> list[str]:
    """剧本卖出档写死的股数非整手 ⇒ 提示一句(纯函数 · 台账 #1307 · 只提示不拦 · 取整判据 `position_format.lot_round_shares`).

    读 `sell_plan[i]` 与 `auction.*` / `expect.*.do` 的文字;一句里几个股数逐个核。
    """
    from src.core.position_format import lot_round_shares

    out: list[str] = []
    for s in scripts if isinstance(scripts, list) else []:
        if not isinstance(s, dict):
            continue
        c = str(s.get("code") or "")
        texts: list[tuple[str, str]] = []
        for i, x in enumerate(
            s.get("sell_plan") or [] if isinstance(s.get("sell_plan"), list) else []
        ):
            texts.append((f"sell_plan[{i}]", str(x)))
        auc = s.get("auction")
        if isinstance(auc, dict):
            texts += [(f"auction.{k}", str(v)) for k, v in auc.items() if isinstance(v, str)]
        exp = s.get("expect")
        if isinstance(exp, dict):
            texts += [
                (f"expect.{k}.do", str((v or {}).get("do") or ""))
                for k, v in exp.items()
                if isinstance(v, dict)
            ]
        for where, t in texts:
            for m in _SHARES_IN_CLAUSE_RE.finditer(t):
                n = m.group(1).replace(",", "")
                q, why = lot_round_shares(c, n)
                if why:
                    out.append(
                        f"持仓 {c} · {where} 写的 {m.group(1)} 股:{why}(照收 · 执行官下单按整手)"
                    )
    return out


def validate_holdings_scripts(
    scripts: Any, active_codes: set[str], expiry_due: set[str] | None = None
) -> list[str]:
    """持仓明日剧本格式 · `expiry_due` = 今晚兑现窗到期的短窗点火单(DEC-330 B6 · 这几只的到期类卖出档放行)."""
    due = expiry_due or set()
    if not isinstance(scripts, list):
        return ["holdings_scripts 必须是数组"]
    errs: list[str] = []
    got = set()
    for s in scripts:
        if not isinstance(s, dict):
            errs.append("holdings_scripts 每项必须是对象")
            continue
        c = str(s.get("code") or "")
        got.add(c)
        miss = [k for k in _HOLDING_REQUIRED if s.get(k) in (None, "", [], {})]
        if miss:
            errs.append(f"持仓 {c} · 明日剧本缺字段 {miss}")
        auc = s.get("auction")
        if isinstance(auc, dict) and any(
            not str(auc.get(k) or "").strip() for k in ("miss", "meet")
        ):
            errs.append(f"持仓 {c} · auction 至少带 miss / meet 两档")
        errs += _auction_miss_pct_errs(f"持仓 {c}", auc)
        sp = s.get("sell_plan")
        if sp not in (None, "", [], {}) and (
            not isinstance(sp, list) or not all(isinstance(x, str) and x.strip() for x in sp)
        ):
            errs.append(
                f"持仓 {c} · sell_plan 要写成条款数组,每条一句带价位或条件"
                "(冲高不板减半 / 放量跌破 X 走 / 收破 Y 走 / 线派发确认走)"
            )
        errs += time_stop_errs(f"持仓 {c}", s, allow_expiry_clause=c in due)
        gva = str(s.get("gear_vs_actual") or "")
        if gva and ("%" not in gva):
            errs.append(
                f"持仓 {c} · gear_vs_actual 要写成「档位 X% vs 实仓 Y%:降不降、降哪只」(R6)"
            )
    missing = sorted(active_codes - got)
    if missing:
        errs.append(f"持仓 {missing} 没有明日剧本(每只持仓必写一段 · 段 A)")
    return errs


def _reduces_to_cap(clause: Any) -> bool:
    """`sell_plan[0]` 是「按现价降到上限内 / 清」(纯函数):有降到上限 / 清仓的说法 ∧ 不是等反抽 / 冲高的条件档."""
    t = str(clause or "")
    return bool(REDUCE_TO_CAP_RE.search(t)) and not REBOUND_CLAUSE_RE.search(t)


# rule:holding.night_stop_ratchet
# rule:sizing.single_cap
def holding_stop_ratchet_errs(scripts: Any, facts: dict[str, dict[str, Any]]) -> list[str]:
    """DEC-330 A1 / A2(纯函数):昨夜剧本 `stop` 被收盘击穿的仓,今晚只许三选一.

    `facts` = {持仓码: {prev_stop, close, exposure_pct, data_day}}(`holding_stop_facts` 读);判不出(昨夜无剧本 /
    收盘缺 / 昨夜没写 stop)的码不在里面 ⇒ 不拦。只核 `thesis_holds=true` 的仓(`false` = 庭判清,本条已满足):
    - 超单只上限(> `SINGLE_CAP`)⇒ `sell_plan[0]` 必须是按现价降到上限内 / 清(A2 · 反抽档只管上限内的余仓);
    - 上限内 ∧ 今晚 `stop` 比昨夜低(或没写)⇒ 必带 `new_confirm`(一条带数字的新确认读数 · DEC-289 P5 同口径)。
    这是庭的建议格式,不是机器卖出(R6:底线不逼卖 · 卖不卖由执行官按剧本裁 · DEC-332)。
    """
    if not isinstance(scripts, list) or not facts:
        return []
    errs: list[str] = []
    for s in scripts:
        if not isinstance(s, dict):
            continue
        c = str(s.get("code") or "")
        f = facts.get(c)
        if not f or s.get("thesis_holds") is not True:
            continue
        prev, close = _f(f.get("prev_stop")), _f(f.get("close"))
        if prev is None or close is None or not close < prev:
            continue
        broke = (
            f"持仓 {c} · 昨夜剧本止损 {prev:g} 被 {f.get('data_day') or '今天'} 收盘 {close:g} 击穿"
        )
        exp = _f(f.get("exposure_pct"))
        sp = s.get("sell_plan") if isinstance(s.get("sell_plan"), list) else []
        if exp is not None and exp > SINGLE_CAP + _PCT_TOL:
            if not (sp and _reduces_to_cap(sp[0])):
                errs.append(
                    f"{broke},本仓占 {exp:.1%} > 单只上限 {SINGLE_CAP:.0%} 而 thesis_holds=true ⇒ sell_plan[0] 要写"
                    f"「开盘按对手价卖 N 股 · 降到 {SINGLE_CAP:.0%} 以内(不晚于下一个交易日)」—— 反抽 / 冲高档只管上限内的余仓"
                    f"(收到「{str(sp[0])[:40] if sp else '空'}」· DEC-330 A2);或 thesis_holds=false 判清"
                )
            continue
        new = _f(s.get("stop"))
        if new is not None and new >= prev:
            continue
        nc = str(s.get("new_confirm") or "").strip()
        if len(nc) < NEW_CONFIRM_MIN_CHARS or not re.search(r"\d", nc):
            errs.append(
                f"{broke},今晚 stop {new if new is not None else '缺'} 更低而 thesis_holds=true ⇒ 夜里止损只升不降,三选一:"
                "清(thesis_holds=false)· 超上限的仓 sell_plan[0] 按现价降到上限内 · 续持写 new_confirm"
                f"(≥{NEW_CONFIRM_MIN_CHARS} 字带数字的一条新确认读数:回踩再起 / 持续加速 / 一致看多仍在 · 引 stock_consensus_daily · "
                "例「11-06 回踩 5 日线 41.2 缩量 0.55 收回 · 一致看多 absorb 零失效信号」· DEC-330 A1 · 同 DEC-289 P5 续持口径)"
            )
    return errs


def holding_stop_facts(conn: Any, court_day: date, codes: list[str]) -> dict[str, dict[str, Any]]:
    """A1 / A2 的事实(读库):昨夜那份作战计划(服务数据日)的持仓 `stop` · 数据日收盘 · 派生真占比.

    数据日 = `daily_quotes` 里 ≤ 庭日的最近交易日;昨夜那份 = `battle_plan_daily.plan_date` = 数据日(周日夜庭对的是周五那份)。
    任一缺 ⇒ 该码不出现(不拦)。占比读 `holdings.exposure_map`(派生真占比 · 读失败 ⇒ 无占比,按上限内核)。
    """
    if not codes:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT max(trade_date) AS d FROM daily_quotes WHERE trade_date <= %s AND code = ANY(%s)",
            (court_day, codes),
        )
        row = cur.fetchone()
        dd = row["d"] if row else None
        if dd is None:
            return {}
        # 合入评审第二轮 LOW:数据日落后于最近交易日(当日日线还没灌)⇒ 拿旧收盘比旧剧本会误拦 ⇒ 不核
        try:
            from src.calendar.trade_calendar import is_trading_day, prev_trading_day

            want = court_day if is_trading_day(court_day) else prev_trading_day(court_day)
            if dd != want:
                logger.warning(
                    f"battle_plan · A1 / A2 数据日 {dd} ≠ 最近交易日 {want}(日线未齐)⇒ 本次不核"
                )
                return {}
        except Exception as e:  # noqa: BLE001 · 日历读不到 ⇒ 照旧按库里最近一天核
            logger.warning(
                f"battle_plan · 交易日历读失败(A1 / A2 照旧)· {type(e).__name__}: {e!s:.80}"
            )
        cur.execute("SELECT holdings_scripts FROM battle_plan_daily WHERE plan_date = %s", (dd,))
        prow = cur.fetchone()
        cur.execute(
            "SELECT code, close FROM daily_quotes WHERE trade_date = %s AND code = ANY(%s)",
            (dd, codes),
        )
        closes = {str(r["code"]): _f(r["close"]) for r in cur.fetchall()}
    scripts = (prow or {}).get("holdings_scripts") or []
    if isinstance(scripts, str):
        scripts = json.loads(scripts)
    prev = {
        str(s.get("code")): _f(s.get("stop"))
        for s in scripts
        if isinstance(s, dict) and _f(s.get("stop")) is not None
    }
    try:
        from src.db.holdings import exposure_map

        expo = exposure_map()
    except Exception as e:  # noqa: BLE001 · 占比读不到 ⇒ 按上限内核(只少 A2 一条)
        logger.warning(
            f"battle_plan · 持仓占比读取失败(A2 本次不核)· {type(e).__name__}: {e!s:.100}"
        )
        expo = {}
    out: dict[str, dict[str, Any]] = {}
    for c in codes:
        if c in prev and closes.get(c) is not None:
            out[c] = {
                "prev_stop": prev[c],
                "close": closes[c],
                "exposure_pct": (expo.get(c) or {}).get("exposure_pct"),
                "data_day": dd.isoformat(),
            }
    return out


SHORT_IGNITION_WINDOW_MAX = 5


#: 到期默认卖出档(执行官按剧本文本核 · 不是机器硬止损)的认法:竞价 + 不及预期 / 低于 / < 之类(写成别的说法就写 `new_confirm` 续持)
EXPIRY_EXIT_CLAUSE_RE = re.compile(r"竞价[^。;\uff1b]{0,24}?(?:不及预期|不及|低于|<|＜|不达)")


EXPIRY_EXIT_SAMPLE = "「次日竞价不及预期(< 昨收 −2%)⇒ 开盘后按本线走(线续弱卖 · 线回升等首次反抽卖)· 否则冲高不板减半」"


#: 当天一致看多是这两种形态 ⇒ 到期也不默认走(锁仓 / 承接的强票按一致看多是否失效判 · DEC-289 P5)
STRONG_FORMS_HOLD = frozenset({"lock", "absorb"})


# rule:holding.no_calendar
def expiry_exit_errs(scripts: Any, due: dict[str, dict[str, Any]]) -> list[str]:
    """DEC-330 B6(纯函数):今晚兑现窗到期的短窗点火单(`due` · 已过滤 收盘 < 目标 ∧ 当天不是锁仓 / 承接)⇒
    `sell_plan` 要有到期默认卖出档(竞价不及预期走 · 否则冲高减),或续持写 `new_confirm`(带数字的新确认读数)."""
    if not isinstance(scripts, list) or not due:
        return []
    errs: list[str] = []
    for s in scripts:
        if not isinstance(s, dict):
            continue
        c = str(s.get("code") or "")
        f = due.get(c)
        if not f or s.get("thesis_holds") is False:
            continue
        _sp = s.get("sell_plan")
        sp: list[Any] = _sp if isinstance(_sp, list) else []
        if any(isinstance(x, str) and EXPIRY_EXIT_CLAUSE_RE.search(x) for x in sp):
            continue
        nc = str(s.get("new_confirm") or "").strip()
        if len(nc) >= NEW_CONFIRM_MIN_CHARS and re.search(r"\d", nc):
            continue
        errs.append(
            f"持仓 {c} · 短窗点火单(theme_ignition · 兑现窗 {f.get('window_td')} 日 ≤ {SHORT_IGNITION_WINDOW_MAX})今晚到期 · "
            f"{f.get('data_day')} 收 {f.get('close')} 未到目标 {f.get('target')} · 当天形态 {f.get('form') or '无'}(不是锁仓 / 承接)⇒ "
            f"sell_plan 默认写 {EXPIRY_EXIT_SAMPLE}(执行官按剧本文本核 · DEC-330 B6);要续持就写 new_confirm"
            f"(≥{NEW_CONFIRM_MIN_CHARS} 字带数字的一条新确认读数 · 同 DEC-289 P5)"
        )
    return errs


def short_ignition_due_facts(
    conn: Any, court_day: date, codes: list[str]
) -> dict[str, dict[str, Any]]:
    """B6 的事实(读库):持仓里兑现窗已到期(`realize_deadline` ≤ 数据日)的短窗点火单,且数据日收盘 < `realize_target`、
    当天一致看多形态不是锁仓 / 承接(形态读不到 ⇒ 按「不是」算 · 只换来一条默认卖出档,不是卖出)。读法与
    `close_trigger._SQL_REALIZE_DEADLINE_DUE` 同口径(最新一条买入类决策 · 做T 腿不算)。任一缺(目标 / 收盘)⇒ 该码不出现。"""
    if not codes:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT max(trade_date) AS d FROM daily_quotes WHERE trade_date <= %s AND code = ANY(%s)",
            (court_day, codes),
        )
        row = cur.fetchone()
        dd = row["d"] if row else None
        if dd is None:
            return {}
        cur.execute(
            "SELECT d.stock_code AS code, d.realize_window_td, d.realize_deadline, "
            "(d.target_prices ->> 'realize_target') AS target, q.close, c.form "
            "FROM (SELECT DISTINCT ON (stock_code) stock_code, realize_window_td, realize_basis, realize_deadline, target_prices "
            "      FROM decisions WHERE domain = 'stocks' AND stock_code = ANY(%s) AND voided_at IS NULL "
            "        AND action_type IN ('buy', 'conditional_buy') AND realize_deadline IS NOT NULL AND (t_isolated IS NOT TRUE) "
            "      ORDER BY stock_code, decision_date DESC, created_at DESC) d "
            "LEFT JOIN daily_quotes q ON q.code = d.stock_code AND q.trade_date = %s "
            "LEFT JOIN stock_consensus_daily c ON c.code = d.stock_code AND c.trade_date = %s "
            "WHERE d.realize_basis = 'theme_ignition' AND d.realize_window_td <= %s AND d.realize_deadline <= %s",
            (codes, dd, dd, SHORT_IGNITION_WINDOW_MAX, dd),
        )
        rows = [dict(r) for r in cur.fetchall()]
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        tgt, close = _f(r.get("target")), _f(r.get("close"))
        if (
            tgt is None
            or close is None
            or close >= tgt
            or str(r.get("form") or "") in STRONG_FORMS_HOLD
        ):
            continue
        out[str(r["code"])] = {
            "window_td": r.get("realize_window_td"),
            "deadline": str(r.get("realize_deadline")),
            "target": tgt,
            "close": close,
            "form": r.get("form"),
            "data_day": dd.isoformat(),
        }
    return out


def court_window_start(court_day: date) -> datetime:
    """庭日窗口起点 = 庭日 18:00 北京(`court_day()` 翻转口径)."""
    return datetime.combine(court_day, time(18, 0), tzinfo=_CN_TZ)


def _decision_rows(conn: Any, ids: list[str]) -> dict[str, dict[str, Any]]:
    if not ids:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT decision_id::text AS decision_id, stock_code, action_type::text AS action_type, decision_class, "
            "target_position_pct, candidate_source, cycle_phase, realize_basis, realize_window_td, created_at, task_id "
            "FROM decisions WHERE decision_id::text = ANY(%s)",
            (ids,),
        )
        return {str(r["decision_id"]): dict(r) for r in cur.fetchall()}


def upsert_plan(
    conn: Any,
    *,
    plan_date: date,
    court_day: date,
    env_as_of: date | None,
    machine_gear: str | None,
    gear: str,
    gear_reasons: list[str],
    holdings_scripts: list[dict[str, Any]],
    panic_legs: list[dict[str, Any]],
    recorded_by: str,
    portfolio_line: str | None = None,
) -> int:
    """整行 upsert(同夜重交 = 覆盖 · version + 1 · 盘中改档日志 `gear_log` 只追加).

    DEC-338 起已退役、停写的列(`items` · `lines` · `emergent` · `pick_skips` · `demoted` · `premise_answers` · `research_seat`)
    一律落空值(`items` 列 NOT NULL ⇒ `[]`):同夜旧形状的行被新形状重交时一并清空,不留新旧混在一行里。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            INSERT INTO battle_plan_daily (plan_date, court_day, env_as_of, machine_gear, gear, gear_reasons,
                gear_effective, gear_log, items, holdings_scripts, research_seat, demoted, recorded_by, portfolio_line, lines,
                premise_answers, emergent, pick_skips, panic_legs)
            VALUES (%(pd)s, %(cd)s, %(ea)s, %(mg)s, %(g)s, %(gr)s, %(g)s, %(gl)s, '[]'::jsonb, %(hs)s, NULL, '[]'::jsonb,
                %(rb)s, %(pl)s, '[]'::jsonb, '[]'::jsonb, '[]'::jsonb, '[]'::jsonb, %(pg)s)
            ON CONFLICT (plan_date) DO UPDATE SET court_day = EXCLUDED.court_day, env_as_of = EXCLUDED.env_as_of,
                machine_gear = EXCLUDED.machine_gear, gear = EXCLUDED.gear, gear_reasons = EXCLUDED.gear_reasons,
                gear_effective = EXCLUDED.gear, gear_log = battle_plan_daily.gear_log || EXCLUDED.gear_log,
                items = '[]'::jsonb, holdings_scripts = EXCLUDED.holdings_scripts,
                research_seat = NULL, demoted = '[]'::jsonb, recorded_by = EXCLUDED.recorded_by,
                portfolio_line = EXCLUDED.portfolio_line, lines = '[]'::jsonb,
                premise_answers = '[]'::jsonb, emergent = '[]'::jsonb, pick_skips = '[]'::jsonb,
                panic_legs = EXCLUDED.panic_legs,
                version = battle_plan_daily.version + 1, updated_at = now()
            RETURNING version
            """,
            {
                "pd": plan_date,
                "cd": court_day,
                "ea": env_as_of,
                "mg": machine_gear,
                "g": gear,
                "gr": json.dumps(gear_reasons, ensure_ascii=False),
                "gl": json.dumps(
                    [
                        {
                            "at": datetime.now(_CN_TZ).isoformat(timespec="seconds"),
                            "kind": "night",
                            "to": gear,
                            "machine": machine_gear,
                            "reasons": gear_reasons,
                            "by": recorded_by,
                        }
                    ],
                    ensure_ascii=False,
                ),
                "hs": json.dumps(holdings_scripts, ensure_ascii=False, default=str),
                "pg": json.dumps(panic_legs, ensure_ascii=False, default=str),
                "rb": recorded_by,
                "pl": portfolio_line,
            },
        )
        row = cur.fetchone() or {}
    return int(row.get("version") or 1)


# rule:holding.no_calendar
# rule:holding.night_stop_ratchet
# rule:bench.conversion_money_hypothesis · 空执行点:这条线外转正的那一半 DEC-338 起随 `lines` 停收退场,
#   登记行与 DEC-317 §1.6 还钉着本函数 ⇒ 标记留给文本主包随登记行一起删(同理 court.self_select_attention ·
#   line.same_line_max · court.buy_is_tomorrow · desk.stop_anchor_strong_cost · plan.emergent_slot 在本函数上的登记行)
# rule:court.self_select_attention · 空执行点(同上 · 原挂在已删的空壳上 · DEC-338 最后一轮清扫挪到这里)
# rule:line.same_line_max · 空执行点(同上)
# rule:court.buy_is_tomorrow · 空执行点(同上)
# rule:plan.emergent_slot · 空执行点(同上)
# rule:desk.stop_anchor_strong_cost · 空执行点(同上 · 原挂在已删的 strong_cost_anchor_errs 上)
# rule:plan.base_map
# rule:holding.next_day_three_branches
# rule:etf.beta_rebound
def record_battle_plan_impl(
    conn: Any, payload: dict[str, Any], *, court_day: date
) -> dict[str, Any]:
    """`record_battle_plan` 写口本体(单事务 · 校验全过才写 · 失败整单拒收并逐条列出).

    收:`plan_date` · `gear` / `gear_reasons` · `holdings_scripts` · `portfolio_line` · `panic_legs` · `task_id`。
    拒:`RETIRED_PAYLOAD_KEYS` 里的入参(DEC-338 · 传了即拒收并指路)。
    落定后只写这一行(不再动预案单与台账腿 · 不再把剧本镜像进 `trade_plans.playbook`)。
    """
    from src.db.env_gear_store import latest_daily, next_trading_day_db

    plan_date = date.fromisoformat(str(payload["plan_date"]))
    expect = next_trading_day_db(conn, court_day)
    if plan_date != expect:
        raise BattlePlanError(
            f"plan_date {plan_date} ≠ 庭日 {court_day} 的下一交易日 {expect}(作战计划服务的是明天那一个交易日)"
        )
    errs = retired_payload_errs(payload)
    errs += await_mr_errs(payload)  # 2026-10-19 · 提前备料占位没被主会话替换 ⇒ 拒收
    # 🪦 恐慌腿 `panic_legs`(DEC-338 单列)派工单 C 组 C5.2 起停收:`RETIRED_PAYLOAD_KEYS` 传了真值整单拒并指路 ·
    #    列照写空数组(读方兼容 · `battle_plan_snapshot().panic_legs` 恒空)
    panic_legs: list[dict[str, Any]] = []
    env = latest_daily(conn, for_trade_date=plan_date)
    machine = env.get("machine_gear") if env else None
    gear = str(payload.get("gear") or "")
    reasons = [str(x) for x in (payload.get("gear_reasons") or []) if str(x).strip()]
    if (why := eg.night_gear_violation(machine, gear, reasons)) is not None:
        errs.append(why)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT code FROM holdings WHERE account_id = 'main' AND closed_at IS NULL "
            "AND COALESCE(direction, 'long') = 'long' AND COALESCE(quantity_shares, 0) > 0"
        )
        active = {str(r["code"]) for r in cur.fetchall()}
    scripts = payload.get("holdings_scripts") or []
    # 🔴 DEC-330 B6:今晚兑现窗到期的短窗点火单(收盘未到目标 ∧ 不是锁仓 / 承接)⇒ 到期默认卖出档放行 + 必写(或 new_confirm)
    try:
        with conn.transaction():
            _expiry_due = short_ignition_due_facts(conn, court_day, sorted(active))
    except Exception as e:  # noqa: BLE001 · 读失败 ⇒ 本次不核(时间条款照旧拒 · 不放松)
        _expiry_due = {}
        logger.warning(
            f"battle_plan · 短窗点火单到期事实读失败(本次不核)· {type(e).__name__}: {e!s:.120}"
        )
    errs += validate_holdings_scripts(scripts, active, set(_expiry_due))
    errs += expiry_exit_errs(scripts, _expiry_due)  # rule:holding.no_calendar
    # 🔴 派工单 C 组 C5.1:次日预期表三支(`expect` 必填 · 旧键 `auction` 折算 · 编得成的存编译结果 · 原地补进剧本)·
    #    可选 `stop_basis` / `disaster_stop` 核形状 · 剧本卖出股数非整手 ⇒ 只提示(#1307)
    from src.db.expect_settlement import normalize_script_expect

    expect_hints: list[str] = []
    for _s in scripts if isinstance(scripts, list) else []:
        if isinstance(_s, dict):
            _e, _h = normalize_script_expect(_s)
            errs += _e
            expect_hints += _h
    lot_hints = script_lot_hints(scripts)
    # 🔴 DEC-330 A1 / A2:昨夜剧本止损被收盘击穿的仓 ⇒ 今晚三选一(读失败 ⇒ 本次不核 · 保存点防毒化主事务)
    try:
        with conn.transaction():
            _stop_facts = holding_stop_facts(conn, court_day, sorted(active))
    except Exception as e:  # noqa: BLE001
        _stop_facts = {}
        logger.warning(
            f"battle_plan · 止损只升不降事实读失败(本次不核)· {type(e).__name__}: {e!s:.120}"
        )
    errs += holding_stop_ratchet_errs(scripts, _stop_facts)  # rule:holding.night_stop_ratchet
    # 🔴 2026-10-18 · 持仓研究链格(研究 → 持仓接缝):方向库读不到 ⇒ 本次不核(只 warning · `_directions_for` 自带保存点)
    try:
        _covered = holdings_research_coverage(conn, sorted(active))
    except Exception as e:  # noqa: BLE001
        _covered = {}
        logger.warning(
            f"battle_plan · 持仓研究链覆盖读失败(本次不核)· {type(e).__name__}: {e!s:.120}"
        )
    errs += validate_holdings_research_view(scripts, _covered)
    # 🔴 R5(2026-11-16 · #1222 ①):持仓剧本的 stop / 跌破价服务日碰不到 ⇒ 只提示(多日线)· 读不到收盘 ⇒ 回执未核一句
    _dl_errs, dead_line_notes, limit_down_hints = dead_line_floor_errs(
        conn, holdings_scripts=scripts, plan_date=plan_date
    )
    errs += _dl_errs
    # 🔴 DEC-289 W9:每只持仓剧本一行资金假设(开盘 15 分钟验证读数)
    errs += money_hypothesis_errs(scripts)
    # W1-E E.4(DEC-287 L-8 · 迁移 0304):段 A 第 0 格账户回撤格原文 · 可空 · 给了就 ≥ PORTFOLIO_LINE_MIN_CHARS 字
    portfolio_line: str | None = None
    _pl_raw = payload.get("portfolio_line")
    if _pl_raw is not None and str(_pl_raw).strip():
        portfolio_line = str(_pl_raw).strip()
        if len(portfolio_line) < PORTFOLIO_LINE_MIN_CHARS:
            errs.append(
                f"portfolio_line 太短({len(portfolio_line)} 字 < {PORTFOLIO_LINE_MIN_CHARS})—— 段 A 第 0 格要写成读数:"
                "「从高点跌 x% · 总仓 y% · 建议降不降 / 减哪只 / 为什么」(DEC-287 L-8);不写就不传(作战面退回终稿 PORTFOLIO_LINE 行)"
            )
    if errs:
        raise BattlePlanError("作战计划拒收(逐条改完整份重交):\n- " + "\n- ".join(errs))
    version = upsert_plan(
        conn,
        plan_date=plan_date,
        court_day=court_day,
        env_as_of=env.get("as_of_date") if env else None,
        machine_gear=machine,
        gear=gear,
        gear_reasons=reasons,
        holdings_scripts=scripts,
        panic_legs=panic_legs,
        recorded_by=str(payload.get("task_id") or "daily_council"),
        portfolio_line=portfolio_line,
    )
    return {
        "plan_date": plan_date.isoformat(),
        "version": version,
        "machine_gear": machine,
        "machine_gear_label": eg.gear_label(machine),
        "gear": gear,
        "gear_label": eg.gear_label(gear),
        "gear_cap_pct": eg.GEAR_CAP_PCT.get(gear),
        "portfolio_line": portfolio_line,  # W1-E E.4 · 落列原文(None = 没传 ⇒ 作战面退回终稿)
        "holdings_scripts": [str(s.get("code")) for s in scripts if isinstance(s, dict)],
        "panic_legs": [
            {"code": leg.get("code"), "name": leg.get("name"), "target_pct": leg.get("target_pct")}
            for leg in panic_legs
        ],
        # R5(2026-11-16):持仓剧本 stop / sell_plan 跌破价服务日碰不到的提示(多日线 · 照收不拒 · 与 kill 条款同一个键)
        "limit_down_hints": limit_down_hints,
        # 派工单 C 组 C5.1:只给旧键 auction 的剧本折算提示(beat 缺)· #1307:卖出股数非整手的提示(照收不拒)
        "expect_hints": expect_hints,
        "lot_hints": lot_hints,
        "advisory_notes": dead_line_notes
        + (
            []
            if env
            else [
                "⚠️ 环境档机器锚缺(env_gear_daily 无服务该日的行)· 档位按 AI 定档落,理由已核 ≥2 条"
            ]
        ),
    }


# rule:playbook.table
def record_playbook_impl(conn: Any, payload: dict[str, Any], *, court_day: date) -> dict[str, Any]:
    """研判场写打法表(`record_battle_plan(source_task='mainline_review', playbook=…)` · 派工单 D 组 D1).

    只收 `playbook` 一块:`plan_date` 必须 = 庭日的下一交易日(与庭同一个服务日);带了庭的块(gear · holdings_scripts ·
    gear_reasons · portfolio_line · panic_legs)⇒ 拒(计划行归庭)。落 `playbook_versions` 新一版(`playbook.write_night`)· 提交 ⇒
    `{plan_date, playbook: {version, written_by, written_at, rows_same_as_prev, cited, warnings}}`。
    """
    from src.db.env_gear_store import next_trading_day_db
    from src.db.playbook import PlaybookError, write_night

    plan_date = date.fromisoformat(str(payload["plan_date"]))
    expect = next_trading_day_db(conn, court_day)
    if plan_date != expect:
        raise BattlePlanError(
            f"plan_date {plan_date} ≠ 庭日 {court_day} 的下一交易日 {expect}(打法表服务的是明天那一个交易日)"
        )
    errs: list[str] = []
    for k in PLAYBOOK_WRITER_FORBIDDEN:
        v = payload.get(k)
        if v not in (None, [], {}, ""):
            errs.append(
                f"研判场这一路只写打法表:{k} 是庭的块(计划行归夜庭 daily_council · 两个写方各写各的块)⇒ 不带 {k}"
            )
    if payload.get("playbook") is None:
        errs.append(
            "研判场写作战计划只写 playbook 一块(打法表第一版 · 每行引一条读数)· 没带 playbook"
        )
    if errs:
        raise BattlePlanError("打法表拒收:\n- " + "\n- ".join(errs))
    try:
        out = write_night(
            conn,
            plan_date=plan_date,
            playbook=payload["playbook"],
            task_id=str(payload.get("task_id") or "mainline_review"),
        )
    except PlaybookError as e:
        raise BattlePlanError("打法表拒收(逐条改完整份重交):\n- " + "\n- ".join(e.problems)) from e
    conn.commit()
    return {"plan_date": plan_date.isoformat(), "playbook": out}


#: 研判场那一路不许带的块(庭的块 · `record_playbook_impl` 拒)
PLAYBOOK_WRITER_FORBIDDEN: tuple[str, ...] = (
    "gear",
    "holdings_scripts",
    "gear_reasons",
    "portfolio_line",
    "panic_legs",
)


def read_plan(conn: Any, plan_date: date) -> dict[str, Any] | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM battle_plan_daily WHERE plan_date = %s", (plan_date,))
        row = cur.fetchone()
    return dict(row) if row else None


def append_gear_log(
    conn: Any, plan_date: date, entry: dict[str, Any], *, new_effective: str | None
) -> None:
    conn.execute(
        "UPDATE battle_plan_daily SET gear_log = gear_log || %s::jsonb, "
        "gear_effective = COALESCE(%s, gear_effective), updated_at = now() WHERE plan_date = %s",
        (json.dumps([entry], ensure_ascii=False, default=str), new_effective, plan_date),
    )


# rule:env.ice_repair_fast_lane
def upgrades_today(plan: dict[str, Any] | None) -> int:
    """当天已用掉的盘中上调次数 · 🔴 DEC-330 B2:冰点修复快通道那一档(`via = ICE_FAST_LANE_VIA`)不数."""
    return sum(
        1
        for e in (plan or {}).get("gear_log") or []
        if e.get("kind") == "intraday_up" and e.get("via") != eg.ICE_FAST_LANE_VIA
    )


# rule:env.loss_gate
# rule:desk.rotation_exempt
# rule:desk.plan_gate_vetoed_unreleased · 空执行点:清单项旁的否决规则与时刻随清单退场不再带(同上 · DEC-335 / 336)
def battle_plan_snapshot(
    conn: Any, plan_date: date, *, quick_check_codes: list[str] | None = None
) -> dict[str, Any]:
    """`query_battle_plan` 读口本体:当日作战计划(环境档 · 持仓剧本 · 账户回撤格 · 恐慌腿)+ 底线现状 + 竞价全景 + 待裁定到价 + 指令账.

    `quick_check_codes` 给了 ⇒ 对每只按一笔普通买入意图(1 手 · 执行官声音 · 带止损)试算一遍快核(只读 · 让执行官先知道哪条底线会拦);
    撞上持仓数 / 档位 / 停手线 ⇒ 再按今天可配对的换仓卖单试一遍,结果放 `rotation_trial`(DEC-303 M1)。
    DEC-338 起不再返回清单 / 梯队 / 冒头 / 跳过 / 续列 / 线竞价确认表(夜里不再出买单)。
    """
    from src.core.quick_check import OrderIntent, quick_check
    from src.db.desk_floors import equity_baselines, load_context, pnl_vs, week_stop_active
    from src.db.env_gear_store import (
        intraday_state,
        latest_daily,
        loss_gate_text,
        open_lock_release,
        quick_gate_releases,
        quick_gate_status_text,
    )

    plan = read_plan(conn, plan_date)
    env = latest_daily(conn, for_trade_date=plan_date)
    st = intraday_state(conn, plan_date) or {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT arrival_id, code, plan_id::text AS plan_id, side, leg_kind, path, fired_at, fired_price, deadline_at, status, verdict, "
            "watch_until, verdict_at, facts->'first_verdict' AS first_verdict, "
            # 🔴 R3②(2026-11-16):到期之后执行官的回答(补判不买 · 尾盘必答 · 晚裁)+ 推卡时刻 / 晚裁指令号(读方 `arrival_router.late_answer`)
            "pushed_at, decision_id::text AS decision_id, verdict_reason, facts->'late_answers' AS late_answers "
            "FROM desk_arrival_pending WHERE trade_date = %s ORDER BY arrival_id DESC LIMIT 30",
            (plan_date,),
        )
        arrivals = [dict(r) for r in cur.fetchall()]
        cur.execute(
            "SELECT dd.decision_id::text AS decision_id, dd.task_id, dd.code, dd.action, dd.playbook_ref, dd.offlist, "
            "dd.card_sent_at, dd.user_response, dd.quick_check->>'line' AS quick_line, dd.basis_kind, dd.basis_readings, "
            "dd.timing_only, dd.response_note, dd.responded_at, dd.response_scope, "
            # 2026-10-23:被改挂取代的旧指令照列,但标出来(读的人别把它当活单)
            # 🔴 #1017(2026-10-26):执行官撤回的指令同一个作废口径(voided_at)、另标 withdrawn —— 段 C 照复盘「发得对 · 撤得对」,
            #    不并进取代它的那张(撤回没有新单);撤回时刻 / 场次 / 理由读 update_log 审计(成交回报清掉 voided_at 后仍在)
            "(d.voided_at IS NOT NULL AND NOT starts_with(COALESCE(d.void_reason, ''), 'desk_withdraw') "
            # 0336 · 成交被冲正(fill_status=voided)也写 voided_at,但它不是被新单取代 ⇒ 不标 superseded(看 fill_status)
            "AND dd.fill_status IS DISTINCT FROM 'voided') AS superseded, "
            "(d.voided_at IS NOT NULL AND starts_with(COALESCE(d.void_reason, ''), 'desk_withdraw')) AS withdrawn, "
            "w.e->>'at' AS withdrawn_at, w.e->>'by' AS withdrawn_by, w.e->>'reason' AS withdraw_reason, "
            "d.void_reason, "
            # 🔴 DEC-332 §5.1:直接成交期的成交状态(resting 挂单中 · filled 已成交 · expired_unfilled 当日未成交 · withdrawn)
            "dd.fill_status, dd.filled_at, dd.fill_price, dd.fill_source, "
            "dd.fill_detail->>'reason_cn' AS fill_rest_reason, dd.fill_detail->>'price_now' AS fill_price_now "
            "FROM desk_directives dd LEFT JOIN decisions d ON d.decision_id = dd.decision_id "
            "LEFT JOIN LATERAL (SELECT e FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e "
            "  WHERE e->>'audit' = 'desk_withdraw' ORDER BY e->>'at' DESC LIMIT 1) w ON true "
            "WHERE dd.trade_date = %s ORDER BY dd.created_at",
            (plan_date,),
        )
        directives = [dict(r) for r in cur.fetchall()]
        # 竞价全景只取汇总那一行(W2b 回修 · 逐线竞价行另有 category)
        cur.execute(
            "SELECT data_layer FROM intraday_analysis WHERE date = %s AND task_id = 'auction_panorama' "
            "AND category = 'summary' ORDER BY id DESC LIMIT 1",
            (plan_date,),
        )
        auc = (cur.fetchone() or {}).get("data_layer")
        # W1-E E.5(迁移 0304)· 🔴 DEC-341(`gates.rejections_logged` · 迁移 0345):当日被拦的指令 = 快核拒 ∪ 写口闸拒,
        #   按时刻排 · 每行带 `source`(quick_check / write_gate)· 读口只此一个 `desk_rejections.rejections_of`
        #   (表未迁 ⇒ savepoint 回滚 · 读口不炸 · 列印空)
        rejections: list[dict[str, Any]] = []
        try:
            from src.db.desk_rejections import rejections_of

            with conn.transaction():
                rejections = rejections_of(conn, plan_date)
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"battle_plan_snapshot · 被拦指令留痕读取失败(列印空)· {type(e).__name__}: {e!s:.100}"
            )
    from src.db.accounts import account_equity
    from src.db.desk_floors import live_equity

    # 🔴 2026-10-23:当日按实时价算(与快核同一函数 · 原持仓表价开盘前 = 昨收 ⇒ 停手线读数与快核两口径)
    eq_now, eq_basis = (
        live_equity(conn, "main") if plan_date == now_cn().date() else (None, "持仓表现价")
    )
    if eq_now is None and plan_date < now_cn().date():
        # 🔴 `#1080` ④(2026-11-02):历史日按那一天的收盘权益算(原来拿当下权益配历史基准 ⇒ 当日盈亏 / 停手线读数是错位的)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT equity FROM account_equity_daily WHERE account_id = 'main' AND trade_date = %s",
                (plan_date,),
            )
            _r = cur.fetchone()
        if _r and _r.get("equity") is not None:
            eq_now, eq_basis = float(_r["equity"]), f"{plan_date} 收盘权益(account_equity_daily)"
        else:
            eq_basis = f"持仓表现价(15 分钟一刷 · {plan_date} 无收盘权益行 · 读数与那天对不上)"
    if eq_now is None:
        # 🔴 台账 #1174 D4:在本读口这条连接上读(原自己再开会话 ⇒ 面板外层已持一条时嵌套开连接)
        eq_now = account_equity("main", conn=conn)
        eq_basis = eq_basis if "无收盘权益行" in eq_basis else "持仓表现价(15 分钟一刷)"
    b = equity_baselines(conn, "main", plan_date)
    floors = {
        "equity_now": eq_now,
        "equity_basis": eq_basis,
        "prev_close_equity": b.get("prev_equity"),
        "day_pnl_pct": pnl_vs(b.get("prev_equity"), eq_now, b.get("flow_today") or 0.0),
        "week_base_equity": b.get("week_base_equity"),
        "week_stop_active": week_stop_active(b, eq_now),
        # 🔴 2026-11-16 R1 · 市场亏钱闸(`env.loss_gate`)一句人话:锁没锁 · 开盘锁 / 盘中锁 · 怎么放(执行官与面板读这一句)
        "loss_gate_text": loss_gate_text(
            st,
            open_lock_close=None if env is None else bool(env.get("quick_gate_close")),
            plan_ice_lock=(plan or {}).get("ice_lock"),
        ),
        # 盘中锁(快核键 quick_gate):锁存态 · 最近一次锁存时刻 · 放行记录(按先后 · 没有 = [])
        "quick_gate_hit": bool(st.get("quick_gate_hit")),
        "quick_gate_at": st.get("quick_gate_at"),
        "quick_gate_releases": quick_gate_releases(st),
        "quick_gate_text": quick_gate_status_text(st) if st else None,
        "last_loss_n": st.get("last_loss_n"),
        # 开盘锁(快核键 ice_lock):昨收亏钱信号 ≥3 ∧ 没放(计划行 ∨ env_intraday_state 放行记录 · 与快核同一读口)
        "ice_lock_active": bool((env or {}).get("quick_gate_close"))
        and open_lock_release((plan or {}).get("ice_lock"), st) is None,
        # 开盘锁放行记录原样露出(at · by · path = 'two_beats' 机器相邻两拍 0 个 · 历史行 'manual' 手动 / 'auction' / 'intraday' 旧路径 · 未放 = None)
        "ice_lock": open_lock_release((plan or {}).get("ice_lock"), st),
    }
    # 数据日(plan_date 前一页日)的市场两层状态:只带标签与研判场的同意 / 反驳(DEC-338 起不再带名额与宽度)
    market_state: dict[str, Any] | None = None
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT trade_date, machine_label, smoothed_label, days_in_label, ruling "
                "FROM market_state_daily WHERE trade_date < %s ORDER BY trade_date DESC LIMIT 1",
                (plan_date,),
            )
            _ms = cur.fetchone()
        market_state = dict(_ms) if _ms else None
    except Exception as e:  # noqa: BLE001
        logger.warning(f"battle_plan_snapshot · 市场状态读取失败 · {type(e).__name__}: {e!s:.100}")
    trial: list[dict[str, Any]] = []
    rot_sells: list[dict[str, Any]] | None = None
    for c in quick_check_codes or []:
        try:
            ctx = load_context(conn, code=c)
            px = (ctx.quote or {}).get("price")
            lot = 200 if c.startswith(("688", "689")) else 100
            intent = OrderIntent(
                code=c, side="buy", shares=lot, price=px, voice="ai", has_stop=True
            )
            r = quick_check(intent, ctx)
            row = {"code": c, **r.as_dict()}
            # rule:desk.rotation_exempt · 撞上持仓数 / 档位 / 停手线 ⇒ 按今天可配对的换仓卖单再试(11-05 两场都漏了这条路)
            if not r.ok:
                try:
                    from src.db.desk_act import rotation_sells_for_trial, rotation_trial

                    if rot_sells is None:
                        rot_sells = rotation_sells_for_trial(conn, plan_date)
                    rt = rotation_trial(intent, ctx, r, rot_sells)
                    if rt is not None:
                        row["rotation_trial"] = rt
                except Exception as e:  # noqa: BLE001 · 换仓试算失败只标 · 原试算行照留
                    row["rotation_trial"] = {
                        "ok": None,
                        "why": f"换仓试算失败 · {type(e).__name__}: {e!s:.100}",
                    }
            trial.append(row)
        except Exception as e:  # noqa: BLE001 · 试算失败只标
            trial.append({"code": c, "error": f"{type(e).__name__}: {e!s:.120}"})
    return {
        "plan_date": plan_date.isoformat(),
        "has_plan": plan is not None,
        # 计划行的元信息:哪一晚的庭写的 · 最后一次写入时刻 · 第几版(同夜重交 +1)
        "court_day": (plan or {}).get("court_day"),
        "updated_at": (plan or {}).get("updated_at"),
        "version": (plan or {}).get("version"),
        "gear": {
            "machine": (env or {}).get("machine_gear"),
            "machine_label": eg.gear_label((env or {}).get("machine_gear")),
            "night": (plan or {}).get("gear"),
            "effective": (plan or {}).get("gear_effective"),
            "effective_label": eg.gear_label((plan or {}).get("gear_effective")),
            "cap_pct": eg.GEAR_CAP_PCT.get(str((plan or {}).get("gear_effective") or "")),
            "reasons": (plan or {}).get("gear_reasons"),
            "log": (plan or {}).get("gear_log"),
            "env_as_of": (env or {}).get("as_of_date"),
            # 2026-10-12(作战面板补缺):机器锚读的是宽松读 —— 服务今天的那行缺时会退到更早一行;
            # 显式标出来,读方别把旧锚当今天的(冰点锁快核侧按日期严格读 · 两边口径见 env_gear_store.latest_daily)
            "machine_for_today": bool(env) and (env or {}).get("for_trade_date") == plan_date,
            "env_signals": {
                "loss": (env or {}).get("loss_hits"),
                "win": (env or {}).get("win_hits"),
                "loss5": (env or {}).get("loss5"),
                "win5": (env or {}).get("win5"),
            },
        },
        "holdings_scripts": (plan or {}).get("holdings_scripts") or [],
        # 恐慌腿(恐慌格那晚 · 三只宽基 ETF · DEC-323 · 迁移 0341)· 09:25:40 机器发 `panic_leg_due` 叫醒执行官
        "panic_legs": (plan or {}).get("panic_legs") or [],
        # 数据日的市场两层状态(标签 · 研判场的同意 / 反驳)· 只作背景
        "market_state": market_state,
        # W1-E E.4(迁移 0304):段 A 第 0 格账户回撤格原文 · 作战面「要你先定的事」优先读它,None 再退回终稿 PORTFOLIO_LINE 行
        "portfolio_line": (plan or {}).get("portfolio_line"),
        "floors": floors,
        "auction": auc,
        "arrivals": arrivals,
        "directives": directives,
        # W1-E E.5:当日被快核拒的 AI 买入指令留痕(reasons = 快核 fails [{key, msg}])· 执行官开场看哪条底线在拦
        "rejections": rejections,
        "quick_check_trial": trial,
        **desk_d_blocks(conn, plan_date),
    }


#: 派工单 D 的六块 → 读函数(`query_battle_plan` 与看板同读这一份)
def desk_d_blocks(conn: Any, plan_date: date) -> dict[str, Any]:
    """打法表(`playbook`)· 登记条件(`conditions`)· 主动出手答法(`initiative`)· 落对象(`catalyst_disposals`)·
    用户提示(`user_hints`)· (略)(`fact_disputes`)—— 每块一个保存点,读失败那一块印 `{missing, note}` 不拖垮读口."""
    from src.db import catalyst_disposals as _cd
    from src.db import desk_conditions as _dc
    from src.db import desk_initiative as _di
    from src.db import fact_disputes as _fd
    from src.db import playbook as _pb
    from src.db import user_hints as _yh

    readers: dict[str, Any] = {
        "playbook": lambda: _pb.snapshot_block(conn, plan_date),
        "conditions": lambda: _dc.of_day(conn, plan_date),
        "initiative": lambda: _di.answers_of(conn, plan_date),
        "catalyst_disposals": lambda: _cd.disposals_block(conn, plan_date),
        "user_hints": lambda: _yh.active_targets(conn, plan_date),
        "fact_disputes": lambda: _fd.of_day(conn, plan_date),
    }
    out: dict[str, Any] = {}
    for k, fn in readers.items():
        try:
            with conn.transaction():
                out[k] = fn()
        except Exception as e:  # noqa: BLE001 · 一块读失败只少这一块(表未迁 / 读坏)
            logger.warning(
                f"battle_plan_snapshot · {k} 读失败(这一块印缺)· {type(e).__name__}: {e!s:.100}"
            )
            out[k] = {"missing": "unknown", "note": f"读失败 · {type(e).__name__}"}
    return out


# ── 给作战计划之外的读方留的常量(DEC-338 起写口不再用 · 留给接缝清扫删 · 读方见 W5n 回执)──────────────────
#: 晚确认截止的上限(DEC-320 A · 已退役 · `desk_act` 还 import)
LATE_CONFIRM_BY_MAX = "14:30"
# 🪦 2026-11-24 已删(DEC-338 · 全仓 `git grep -w` 零调用方):买入放弃降级腿的两个留痕键名常量(历史腿上的键原样留着)·
#    旧在途买单状态集 · 清单项按代码 / 按决策号的两个查找函数


def item_flags_text(it: dict[str, Any]) -> str:
    """清单项标注的卡面尾巴(纯函数 · 作战计划页 / 作战面同用):换人理由只有研究层(DEC-313 S-I)."""
    out = ""
    if it.get("why_not_scale") == WHY_NOT_SCALE_RESEARCH_ONLY:
        out += " · ⚠️ 换掉最强票的理由只有研究层(待补日尺度)"
    return out


# ── 整链 1.2 · 研判场终稿 `EMERGENT:` 行解析(冒头候选页的点名来源 · 作战计划冒头槽 `emergent[]` 与它的买法表已随 DEC-338 退役)──


#: 研判场终稿点名冒头的机器行:`EMERGENT: <line_key> <线名> · <读数>`(P4 spec 写法 · line_key 是第一个词)。
#:   #1112 审计:冒号前后的加粗 / 反引号(`**EMERGENT:** …` · `` `EMERGENT:` … ``)与全角冒号 `EMERGENT:` 都认;
#:   第一个词到空白 / 反引号 / `·` / `*` / `|` / 逗号 / 分号为止(线键里可以有括号 · 如 `reason:新型烟草(电子烟)`)。
EMERGENT_LINE_RE = re.compile(
    r"^[ \t>*+\-]*(?:\d+[.)、][ \t]*)?[`*_]*EMERGENT[`*_]*[ \t]*[:：][`*_ \t]*([^\s`·*|,，;；]*)",
    re.M,
)


#: 第一个词以这些开头 ⇒ 今晚没点名(`无` · `无(今晚不点名)` · `无,…` · `none` · `—` · `-`)。
#:   「无」后面紧跟汉字 / 字母的不算(`无人机` 是一条线的名字);`无冒头` / `无点名` / `无候选` 照算没点名。
_EMERGENT_NONE_RE = re.compile(r"^(?:无(?!\w)|无(?:冒头|点名|候选)|none(?![a-z0-9_])|[—–\-])", re.I)


#: 线键前缀(`reason:` 等)· 全角冒号也认
_EMERGENT_KEY_PREFIX_RE = re.compile(r"^[A-Za-z_]+[:：]")


#: 比对线身份时去掉的字符:markdown 加粗 / 反引号 · 直引号 / 弯引号 / 书名号 · 空白
_EMERGENT_KEY_NOISE_RE = re.compile(r"[`*\s\"'“”‘’「」『』]+")


def parse_emergent_named(md: str | None) -> list[str]:
    """研判场终稿里 `EMERGENT:` 行点名的线(纯函数 · 去重保序 · 字面词剥掉加粗 / 反引号后原样返回).

    「没点名」:第一个词以「无」(后面不紧跟字)/ `none` / `—` / `-` 开头,或冒号后是空的。
    去重按同一条线认(`emergent_line_ident` 不带簇号表 · `reason:PCB` 与 `**reason:PCB**` 算一条)。
    """
    out: list[str] = []
    seen: set[str] = set()
    for m in EMERGENT_LINE_RE.finditer(md or ""):
        k = m.group(1).strip().strip("`*_").strip()
        if not k or _EMERGENT_NONE_RE.match(k):
            continue
        ident = emergent_line_ident(k)
        if ident not in seen:
            seen.add(ident)
            out.append(k)
    return out


def emergent_key_bare(key: Any) -> str:
    """线键去噪后的「词」(纯函数):去掉加粗 / 反引号 / 引号 / 空白,再去掉 `reason:` 这类前缀,大小写不分.

    `reason:“东方系”` · `“东方系”` · `` `reason:东方系` `` ⇒ `东方系`;`885418.TI` / `XXXXXX_302436` 原样(无字母前缀)。
    """
    t = _EMERGENT_KEY_NOISE_RE.sub("", str(key or ""))
    return _EMERGENT_KEY_PREFIX_RE.sub("", t, count=1).casefold()


def emergent_line_ident(key: Any, id_by_key: Mapping[str, Any] | None = None) -> str:
    """冒头线的身份(纯函数)· 同一条线的几种写法规范到同一个值.

    - 去噪后是纯数字(`1417` · `cluster:1417`)⇒ 簇号 `cid:1417`;
    - `id_by_key`(主线页 {cluster_key: cluster_id})里能按去噪后的词对上 ⇒ 那条线的簇号(`reason:“东方系”` ⇒ `cid:1417`);
    - 否则按去噪后的词 `w:<词>`(字面相等 / 去掉前缀与引号后相等 ⇒ 同一条线)。
    """
    return emergent_key_resolver((), id_by_key)(key)[0]


def emergent_key_resolver(
    candidates: Iterable[str] = (), id_by_key: Mapping[str, Any] | None = None
) -> Callable[[Any], tuple[str, str]]:
    """{写法 ⇒ (线身份, 该印的键)} 解析器(纯函数工厂)· 该印的键 = 冒头候选表 `line_key` 原样(对不上候选就印去掉加粗的原词).

    写口回执 / 报错印这个键,庭照它写 `emergent[].line_key` 或 `emergent_skips` 就对得上。
    """
    bare_id: dict[str, int] = {}
    for k, cid in (id_by_key or {}).items():
        if cid is not None:
            bare_id.setdefault(emergent_key_bare(k), int(cid))

    def _ident(key: Any) -> str:
        b = emergent_key_bare(key)
        if b.isdigit():
            return f"cid:{int(b)}"
        cid = bare_id.get(b)
        return f"cid:{cid}" if cid is not None else f"w:{b}"

    cand: dict[str, str] = {}
    for c in candidates:
        cand.setdefault(_ident(c), str(c))

    def resolve(key: Any) -> tuple[str, str]:
        i = _ident(key)
        return i, cand.get(i) or str(key or "").strip().strip("`*_").strip()

    return resolve


#: 庭按线覆写 09:26 门槛的键:P4 spec 写 `auction_ruler_override`,施工单 / 早期写法 `auction_override` —— 两个都认(前者优先)
AUCTION_OVERRIDE_KEYS: tuple[str, ...] = ("auction_ruler_override", "auction_override")


def line_auction_override(item: Any) -> Any:
    """作战计划 `lines[]` / `emergent[]` 项里庭写的线竞价确认覆写(两个键名都认 · 纯函数)."""
    if not isinstance(item, dict):
        return None
    for k in AUCTION_OVERRIDE_KEYS:
        if item.get(k) is not None:
            return item.get(k)
    return None


#: 研判场终稿的任务名(`var/cowork_outputs/mainline_review-<庭日>-final.md`)
MAINLINE_FINAL_TASK = "mainline_review"


def _read_mainline_final(court_day: date) -> str | None:
    """当晚研判场终稿全文(根目录优先 · 其次 archived/<YYYY-MM>/)· 缺 ⇒ None(测试打桩点)."""
    from src.fetch.desk_face_cards import read_final

    return read_final(MAINLINE_FINAL_TASK, court_day.strftime("%Y%m%d"))


def strongest_pick_tiers(md: str) -> tuple[set[str], set[str]]:
    """研判场终稿最强票分级 → (线级码, 只在研究方向席出现的码) · 纯函数 · DEC-330 B1.

    🔴 分级按研判场写的 `pick_kind` 认(`headline.parse_strongest_picks` 每码一行 · 同码两级都写了留级别高的):
    `pick_kind ∈ headline.LINE_PICK_KINDS`(main 明日主攻线 · line 线席)= 线级 —— 必答 / 清单默认首位 / 自动双挂只认它;
    `research`(研究方向席)= 许可面。庭侧不自己解析行首段(研判场分支 `fix/mainline-spec-1106` 定的接口 · 别两处说两样)。
    分级接口读不到(`LINE_PICK_KINDS` 不在 · 两条分支没并齐)或某行没有 `pick_kind` ⇒ 那只按线级算(判不出不放松 · 必答照旧)。
    """
    from src.feishu import headline as hl

    kinds = getattr(hl, "LINE_PICK_KINDS", None)
    picks = hl.parse_strongest_picks(md or "")
    line = {
        p["code"]
        for p in picks
        if kinds is None or p.get("pick_kind") is None or p.get("pick_kind") in kinds
    }
    return line, {p["code"] for p in picks} - line


# 🪦 DEC-338 最后一轮清扫:已退役写口校验的十五个空壳(etf_line_leg_errs · late_confirm_errs · line_confirm_gate_errs ·
#    validate_playbook · same_line_errs · validate_strongest_pick · why_not_scale · annotate_scale · validate_emergent ·
#    emergent_slots_for · ticket_reading_keys · _hard_fact_clauses · line_pick_coverage_errs · line_pick_context ·
#    rewrite_legacy_narrow_stops)无调用方,连登记表执行点一起删


__all__ = [
    "BattlePlanError",
    "NEW_CONFIRM_MIN_CHARS",
    "PORTFOLIO_LINE_MIN_CHARS",
    "RETIRED_PAYLOAD_KEYS",
    "RETIRED_TIME_STOP_KEYS",
    "SAME_LINE_MAX",
    "SHORT_IGNITION_WINDOW_MAX",
    "TACTICS",
    "TIME_STOP_CLAUSE_RE",
    "append_gear_log",
    "battle_plan_snapshot",
    "beta_rebound_panic_errs",
    "court_window_start",
    "expiry_exit_errs",
    "holding_stop_facts",
    "holding_stop_ratchet_errs",
    "read_plan",
    "record_battle_plan_impl",
    "retired_payload_errs",
    "short_ignition_due_facts",
    "strongest_pick_tiers",
    "time_stop_clause_err",
    "time_stop_errs",
    "upgrades_today",
    "upsert_plan",
    "validate_holdings_scripts",
]
