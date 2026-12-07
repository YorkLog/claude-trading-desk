"""机会账与四条朴素基线(重大修复 W3 第 4 组 · W0-SPEC §1.9 · 表 `opportunity_ledger_daily` · `opportunity_baseline_daily` · 迁移 0341 · DEC-338).

## 它治什么

系统的记分一直拿夜里的名单和规则当尺子:「规则不许买」不算漏,照着剧本什么都不做在账上没有成本。机会账把尺子换成**当天的盘面**:
当天最强的线 × 线内前排 × 买得到的时刻 —— 每一格记「之后表现」与执行官那一栏(买了 / 放过 / 被拒 / 没看见),
旁边并排四条朴素基线。它是**读数不是闸**:不产买卖判断、不改任何规则与阈值、不往台账登到期裁定(上线后要改口径走判据变更日志)。

## 🔴 DEC-341 派工单 E2 · 名单七类(`opportunity_ledger_classes` · 规则 `score.opportunity_ledger`)

下面这段口径是第 ① 类(`source_class='core_pool'`)。② 实际买入的票 · ③ 板块强度榜前列而没涨停的另在 `opportunity_ledger_classes`;
④ 逆向候选 · ⑤ 隔夜催化指向 · ⑥ 主动出手提名与登记条件 · ⑦ 用户提示读包 D 的表(第二段)· 第 ① 类另并两张榜的簇 / 板块对象(包 B1)。「被拦」= 快核拒表 ∪ 写口闸拒表(`desk_rejections.rejections_of`)∪ 放过账 `kind='blocked'`;
每行加「当天收盘封没封」(`sealed_close`)与「那一刻买不买得到」(`buyable`);线 ETF 的快照价只经 `etf_snapshot.price_at`;
每次建 / 补之后重出「在视野里没人答」名单(`unanswered_in_view`)· 20:40 补完重推一版收盘一页(`close_page_ledger`)。

## 口径(W0-SPEC §1.9 逐字)

- **当天最强的线** = 收盘前最后一拍 `strongest_lines(n=TOP_N_CLOSE)` ∪ 当天任一拍 `strongest_lines(n=EVER_TOP_N)` 排进过的线
  (「当下最强的若干条线」只有一个取法 = `src/fetch/line_facts.strongest_lines` · W2 · 本模块只调它,不各排各的)。
  `line_rank` = 收盘那一拍的名次(收盘不在前 5、盘中进过前 3 的线写 NULL 并在 `cell_missing.line_rank` 记 not_applicable)。
- **线内前排** = 成员表里当天出现过龙头 / 前排 / 中军角色的票,每线至多 `FRONT_MAX` 只(按当天最早首封名次 · 再按成交额)。
- **买得到的时刻**(每只票每类至多一行):`first_open` = 这条线成形之后这只票第一拍「开着」或「回封窗」的价 ·
  `reseal` = 当天第一次回封那一拍(记涨停价)· `tail` = `TAIL_AT` 那一拍还「开着」的价 · 全天一个都没有 ⇒ 一行 `none`、四个收益格空。
  「线成形」= 封板家数两拍(相隔 ≥ `FORMED_GAP_S` 秒)都达到线规模门槛(`line_scale.need` 现成算法 · 峰值 = 这条线近
  `line_scale.LINE_SCALE_PEAK_DAYS` 个主线页日的归属涨停家数最大值 · 新线没有页史 ⇒ 兜底 `line_pulse.LINE_CONFIRM_UP_DEFAULT` 家)
  —— 与 W0-SPEC §5 `line_formed` 的判据同一把尺;W2b 的 `line_formed` 事件落库后改读事件(接缝,见回执)。
- **之后表现** = 那一刻的价 → 当日收盘 · 次日开盘 · 次日收盘 · 第 3 日收盘,**只经** `forward_returns.forward_from_price`
  (复权比值 · 交易日历数日 · 停牌那格空)。还没到日子的格空着、`cell_missing` 记缺失语义与原因(`_why`)。
- **补算**(W3 回修 8 · 同前向收益表的做法):补算班每次跑都回看近 `REFILL_TD` 个交易日 —— 收益格还带「可补」原因
  (`forward_returns.REFILLABLE_GAPS`)的行**只重算收益格**(不重建行 · 不动执行官那一栏)· 基线出过手而收益格还空的同样重算;
  那一天一行都没有(收盘那一班没建成)⇒ 才整天建。原写法按固定几班整天重建,D+3 那一班失败那几格就永远空。
- **执行官那一栏五选一**:`bought`(当天这只票有**任何一笔买入侧成交** · 入场 / 加仓 / 换仓买腿 / 恐慌腿 · W3 回修 3)> `blocked`(快核 / 写口拒过 · 记哪一条)>
  `passed`(放过账里点到这只票的行 · 带读数)> `unseen`(以上都没有)· `unseen` 而那一刻那一场无人值守 ⇒ `unattended`(`apply_unattended` · C-2)。
- **四条朴素基线**:`tail_two`(`TAIL_AT` 等权买线内还开着的前两只)· `tail_etf`(`TAIL_AT` 买线 ETF · 没有映射 ETF ⇒ `applicable=false`)·
  `leader_reseal`(龙头当天首次回封买 · 「龙头」= 入场那一拍线表里的 `leader_code`,不是收盘那一拍的)· `none`(不做 = 0)。
  **未扣费,是上界**。
- **角色**(`role`)= 那一刻(`moment_ts`)成员表里这只票的角色;`none` 行没有那一刻 ⇒ 记它最后一拍的角色(W3 回修 5)。
- 🔴 **名单是收盘后口径**:「当天最强的线」「线内前排」都按收盘之后才知道的整天数据选(收盘名次 · 当天出现过的角色 ·
  最早首封名次 · 最新成交额)—— 读这两张表时**不能当成盘中可知**(拿它对执行官那一栏是「盘面给过什么」,不是「盘中看得见什么」)。
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import _CN_TZ  # noqa: PLC2701
from src.db.desk_act import PASS_PRICE_MAX_AGE_MIN
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 收盘前最后一拍取前几条最强的线(W0-SPEC §1.9 · 判据五件见种子 `opportunity_ledger.TOP_N_CLOSE`)
TOP_N_CLOSE = 5
#: 当天任一拍排进过前几(午前最强、午后退潮的线也要记)
EVER_TOP_N = 3
#: 每线至多几只前排
FRONT_MAX = 8
#: 前排认哪几种角色
FRONT_ROLES: tuple[str, ...] = ("leader", "front", "core")
#: 尾盘那一拍的时刻
TAIL_AT = time(14, 50)
#: 「那一拍」最多晚到几分钟还算那一拍(5 分钟一拍 · 读数作业可能晚一两分钟落)
TICK_SLACK_MIN = 4
#: 线成形的两拍至少相隔几秒(W0-SPEC §1.4「两拍的口径统一成一个:相隔 ≥270 秒的两张涨停池快照」)
FORMED_GAP_S = 270
#: 补算班回看几个交易日(第 3 日收盘最晚 D+3 落 · 多留几天给某一班失败 / 复权因子晚到 · W3 回修 8 原 4)
REFILL_TD = 7
#: 买入侧动作(与 `desk_floors._pending_buys` 同一组 · 执行官那一栏 bought 认它们的成交)
BUY_ACTIONS: tuple[str, ...] = ("buy", "add", "add_50", "add_100", "conditional_buy")
#: 买得到的时刻(迁移 0351 放宽:`fill` 实际买入那一笔成交 · `listed` 进名单那一拍 · 见 `opportunity_ledger_classes`)
MOMENTS: tuple[str, ...] = ("first_open", "reseal", "tail", "none", "fill", "listed")
OUTCOMES: tuple[str, ...] = ("bought", "passed", "blocked", "unseen", "unattended")
#: 🔴 全盘复盘 12-03 C-2(M121):那一场执行官不在场 ⇒ 名单里那一刻落在这一场的票记「无人值守」,不记「没看见」
UNATTENDED = "unattended"
#: 场次 → 北京时段(与 `desk_seat._WINDOWS` 同一组 · 到价按时刻归场)
SESSION_WINDOWS: dict[str, tuple[time, time]] = {
    "am": (time(9, 15), time(11, 31)),
    "pm": (time(11, 31), time(15, 10)),
}
#: 放过账「放过那一刻的价」那一列(路 B 在 0356 加 · 列名以路 B 为准 · 这里按候选名经 to_jsonb 读 · 读不到印「—」)
PASS_PRICE_KEYS: tuple[str, ...] = ("price_at_pass", "pass_price", "moment_price", "price_now")
#: 多票放过逐只取价时,分钟盯盘那一拍比放过时刻旧过这么多分钟 ⇒ 读不到(写空 · 不当 0)—— 与路 B 写口同一个数
#: (单一真相 `desk_act.PASS_PRICE_MAX_AGE_MIN` · 常数登记在那边 · 主会话并入集成树时由镜像改成引用 · 12-03 · 导入在模块头)
BASELINES: tuple[str, ...] = ("tail_two", "tail_etf", "leader_reseal", "none")
#: 入场类别闭集(与迁移 0345 的 CHECK 同一份 · W0-SPEC §1.7 · §4.0 · 二十一类)
ENTRY_CLASSES: frozenset[str] = frozenset(
    {
        "leader_dip",
        "first_board_pullback",
        "weak_to_strong",
        "tail_confirm",
        "reseal",
        "absorb",
        "breakout_midway",
        "launch_second",
        "leader_second_wave",
        "core_trend",
        "catch_up",
        "ice_repair_first",
        "event_first_day",
        "line_basket_etf",
        "first_seal",
        # 🔴 DEC-341 新六类(W0-SPEC §4.0 · 迁移 0345 放宽 CHECK):突破后回踩确认 · 恐慌日宽基 · 恐慌日抗跌核心 · 超跌止跌有新催化 ·
        #    跷跷板另一头 · 控线腾空间(哪本账由 `book` 写明 · 类别不绑死账)
        "breakout_pullback",
        "panic_index_etf",
        "panic_resilient_core",
        "oversold_reversal",
        "seesaw_other_side",
        "line_control",
    }
)
#: 入场类别 → 中文(唯一一份 · 十五个名字照设计稿 §20.4 · 主会话 2026-11-23 回修单第一轮给的那一份;
#:   面板 / 作战台网页 / 指令卡 / 收盘一页 / 周会页都引这里 · 键与 `ENTRY_CLASSES` 相等由用例钉 · 查不到原样印)
ENTRY_CLASS_ZH: dict[str, str] = {
    "leader_dip": "龙头分歧低吸",
    "first_board_pullback": "首板后回踩",
    "weak_to_strong": "弱转强",
    "tail_confirm": "尾盘确认",
    "reseal": "回封",
    "absorb": "承接",
    "breakout_midway": "半路",
    "launch_second": "启动日第二身位",
    "leader_second_wave": "龙头二波",
    "core_trend": "趋势回踩",  # ⑩ 原名「中军趋势」· 12-03 第 4 层 5.1 改名 · 不限中军
    "catch_up": "补涨",
    "ice_repair_first": "冰点修复首笔",
    "event_first_day": "事件首日",
    "line_basket_etf": "行业 ETF",
    "first_seal": "首封",
    "breakout_pullback": "突破后回踩确认",
    "panic_index_etf": "恐慌日宽基",
    "panic_resilient_core": "恐慌日抗跌核心",
    "oversold_reversal": "超跌止跌有新催化",
    "seesaw_other_side": "跷跷板另一头",
    "line_control": "控线腾空间",
}
#: 前向收益助手的列 → 本表的列
RET_COLS: dict[str, str] = {
    "ret_px_c0": "ret_to_close",
    "ret_px_o1": "ret_to_o1",
    "ret_px_c1": "ret_to_c1",
    "ret_px_c3": "ret_to_c3",
}
#: 前向收益 `gaps` 的原因 ⇒ 缺失语义(认不得的原因一律 unknown —— 不写死原因的全集)
GAP_TO_MISSING: dict[str, str] = {
    "not_yet": "not_collected",
    "no_base_row": "not_collected",
    "no_limit_price": "not_collected",
    "no_adj_factor": "not_collected",
    "suspended": "not_applicable",
}
UNCHARGED_NOTE = "未扣费,是上界"
#: 收益那几格(补算只动它们 · 执行官那一栏 · 角色 · 名次不动)
RET_CELLS: tuple[str, ...] = (*RET_COLS.values(), "o1_buyable")


# ── 「当下最强的若干条线」只有一个取法(W2 · line_facts.strongest_lines)──────────


def strongest(conn: Any, d: date, as_of: datetime, n: int) -> list[str]:
    """调 W2 的 `strongest_lines` 并取线键(返回元素是线键串或带 `line_key` 的行都认)."""
    from src.fetch.line_facts import strongest_lines  # type: ignore[import-not-found,unused-ignore]

    out: list[str] = []
    for x in strongest_lines(conn, d, as_of, n) or []:
        k = x if isinstance(x, str) else (x or {}).get("line_key")
        if k and str(k) not in out:
            out.append(str(k))
    return out


def _all(cur: Any, sql: str, params: Any) -> list[dict[str, Any]]:
    cur.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


def _cn(x: datetime) -> datetime:
    return x.replace(tzinfo=_CN_TZ) if x.tzinfo is None else x.astimezone(_CN_TZ)


def _f(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _ticks(cur: Any, d: date, as_of: datetime) -> list[datetime]:
    return [
        _cn(r["tick_ts"])
        for r in _all(
            cur,
            "SELECT DISTINCT tick_ts FROM line_tick_5min WHERE trade_date = %s AND tick_kind = 'regular' AND tick_ts <= %s "
            "ORDER BY tick_ts",
            (d, as_of),
        )
    ]


def strongest_set(
    conn: Any, d: date, ticks: list[datetime]
) -> tuple[list[str], dict[str, int | None]]:
    """收盘前最后一拍前 TOP_N_CLOSE ∪ 任一拍前 EVER_TOP_N ⇒ (线键有序清单, {线键: 收盘名次 | None})."""
    if not ticks:
        return [], {}
    close = strongest(conn, d, ticks[-1], TOP_N_CLOSE)
    ranks: dict[str, int | None] = {k: i for i, k in enumerate(close, 1)}
    order = list(close)
    for t in ticks:
        for k in strongest(conn, d, t, EVER_TOP_N):
            if k not in ranks:
                ranks[k] = None
                order.append(k)
    return order, ranks


# ── 线成形(W0-SPEC §5 line_formed 同一把尺 · line_scale.need)────────────────


def _peaks(cur: Any, keys: list[str], d: date, as_of: datetime) -> dict[str, int]:
    """这条线近 LINE_SCALE_PEAK_DAYS 个主线页日(d 之前)的归属涨停家数最大值(规范线键 = 页上 cluster_key)."""
    from src.analytics.line_scale import LINE_SCALE_PEAK_DAYS

    if not keys:
        return {}
    days = [
        r["trade_date"]
        for r in _all(
            cur,
            "SELECT DISTINCT trade_date FROM market_mainline_daily WHERE trade_date < %s AND created_at <= %s "
            "ORDER BY trade_date DESC LIMIT %s",
            (d, as_of, LINE_SCALE_PEAK_DAYS),
        )
    ]
    if not days:
        return {}
    return {
        str(r["cluster_key"]): int(r["p"] or 0)
        for r in _all(
            cur,
            "SELECT cluster_key, max(n_up) AS p FROM market_mainline_daily WHERE trade_date = ANY(%s) AND cluster_key = ANY(%s) "
            "AND created_at <= %s GROUP BY cluster_key",
            (days, keys, as_of),
        )
    }


def formed_at(series: list[tuple[datetime, int | None]], peak: int | None) -> datetime | None:
    """封板家数两拍(相隔 ≥ FORMED_GAP_S 秒)都达到门槛的那后一拍(纯函数 · 数不出的拍不算达到)."""
    from src.analytics.line_scale import need
    from src.fetch.line_pulse import LINE_CONFIRM_UP_DEFAULT

    hits: list[datetime] = []
    for t, n in series:
        thr = need(peak, t.time()) if peak else None
        thr = LINE_CONFIRM_UP_DEFAULT if thr is None else thr
        if n is not None and n >= thr:
            if any((t - h).total_seconds() >= FORMED_GAP_S for h in hits):
                return t
            hits.append(t)
    return None


# ── 买得到的时刻 ──────────────────────────────────────────────────────


def _at_tick(rows: list[dict[str, Any]], at: datetime) -> dict[str, Any] | None:
    """不晚于 at、且离 at 不超过 TICK_SLACK_MIN 分钟的最后一拍(那一拍没跑 ⇒ None)."""
    best = None
    for r in rows:
        t = _cn(r["tick_ts"])
        if t <= at + timedelta(minutes=TICK_SLACK_MIN) and t >= at - timedelta(
            minutes=TICK_SLACK_MIN
        ):
            best = (
                r
                if best is None
                or abs((t - at).total_seconds()) < abs((_cn(best["tick_ts"]) - at).total_seconds())
                else best
            )
    return best


def moments_for(
    rows: list[dict[str, Any]], formed: datetime | None, tail_at: datetime
) -> dict[str, dict[str, Any]]:
    """一只票当天的三类可买时刻(纯函数 · rows = 这只票按 tick_ts 排的成员行)· {moment: 那一拍的行}."""
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        b = str(r.get("buyability") or "")
        t = _cn(r["tick_ts"])
        if (
            "first_open" not in out
            and formed is not None
            and t >= formed
            and b in ("open", "reseal_window")
        ):
            out["first_open"] = r
        if "reseal" not in out and b == "reseal_window":
            out["reseal"] = r
    tr = _at_tick(rows, tail_at)
    if tr is not None and str(tr.get("buyability") or "") == "open":
        out["tail"] = tr
    return out


def _px_at(
    snap: Mapping[tuple[str, datetime], Mapping[str, Any]], code: str, ts: datetime, col: str
) -> float | None:
    r = snap.get((code, ts))
    return _f((r or {}).get(col))


def _snapshot(
    cur: Any, d: date, as_of: datetime, codes: list[str]
) -> dict[tuple[str, datetime], dict[str, Any]]:
    if not codes:
        return {}
    return {
        (str(r["code"]), _cn(r["tick_ts"])): r
        for r in _all(
            cur,
            "SELECT code, tick_ts, price, limit_up, amount FROM market_snapshot_5min WHERE trade_date = %s AND tick_ts <= %s "
            "AND code = ANY(%s)",
            (d, as_of, codes),
        )
    }


def _returns(
    conn: Any, code: str, d: date, price: float | None, as_of: datetime
) -> tuple[dict[str, Any], dict[str, Any]]:
    """之后表现(只经 forward_from_price)· 返 ({ret_to_close…, o1_buyable}, {列: 缺失语义 · _why: 原因})."""
    from src.db.forward_returns import forward_from_price

    vals: dict[str, Any] = dict.fromkeys(RET_COLS.values())
    vals["o1_buyable"] = None
    miss: dict[str, Any] = {}
    if price is None or price <= 0:
        for c in (*RET_COLS.values(), "o1_buyable"):
            miss[c] = "not_collected"
        miss["moment_price"] = "not_collected"
        return vals, miss
    fr = forward_from_price(conn, code, d, price, as_of=as_of)
    gaps = fr.get("gaps") or {}
    why: dict[str, str] = {}
    for src_col, col in RET_COLS.items():
        v = fr.get(src_col)
        vals[col] = None if v is None else round(float(v), 6)
        if v is None:
            g = str(gaps.get(src_col) or "unknown")
            miss[col] = GAP_TO_MISSING.get(g, "unknown")
            why[col] = g
    vals["o1_buyable"] = fr.get("o1_buyable")
    if fr.get("o1_buyable") is None:
        g = str(gaps.get("o1_buyable") or "unknown")
        miss["o1_buyable"] = GAP_TO_MISSING.get(g, "unknown")
        why["o1_buyable"] = g
    if why:
        miss["_why"] = why
    return vals, miss


# ── 执行官那一栏 ─────────────────────────────────────────────────────


# rule:gates.rejections_logged
# rule:score.opportunity_ledger
def desk_outcomes(cur: Any, d: date, as_of: datetime) -> dict[str, Any]:
    """当天截至 as_of 的三本账:desk_entry 成交 · 快核 / 写口拒单 · 放过账(带读数的行).

    🔴 DEC-341 派工单 E2 · E2-1.3:「被拦」= 快核拒表 ∪ 写口闸拒表(包 A 的读口 `desk_rejections.rejections_of` · 两表并一列 ·
    每行带 `source`)∪ 放过账 `kind='blocked'`(包 D · 试算被拦没发指令)。原写法只读快核拒表 ⇒ 写口闸拒的单(11-25 起)这一格恒 0。
    """
    from src.db.desk_rejections import rejections_of

    bought: dict[str, dict[str, Any]] = {}
    # 🔴 W3 回修 3(主会话定 · SEAMS §10):当天这只票**任何一笔买入侧成交**都算 bought —— 入场 desk_entry · 盈利仓加仓 add_intraday ·
    #   换仓买腿 rotation · 恐慌腿(挂夜里那条决策下的指令)· 成交 = 指令自身 fill_status='filled' ∨ 指令那条决策 actually_executed
    #   (与 desk_floors._pending_buys 同一组买入动作 · 同一个成交口径)· 作废的决策不算
    for r in _all(
        cur,
        "SELECT dd.decision_id::text AS decision_id, dd.code, dd.action, dd.initiative_kind, dd.playbook_ref, dd.fill_price, "
        "dd.filled_at, dd.price_trace FROM desk_directives dd LEFT JOIN decisions dv ON dv.decision_id = dd.decision_id "
        "WHERE dd.trade_date = %s AND dd.action = ANY(%s) AND dd.created_at <= %s AND dv.voided_at IS NULL "
        "AND (dd.fill_status = 'filled' OR dv.actually_executed IS TRUE) AND (dd.filled_at IS NULL OR dd.filled_at <= %s) "
        "ORDER BY dd.created_at",
        (d, list(BUY_ACTIONS), as_of, as_of),
    ):
        bought.setdefault(str(r["code"]), r)
    blocked: dict[str, dict[str, Any]] = {}
    for r in rejections_of(cur.connection, d):
        if r.get("code") and _cn(r["created_at"]) <= _cn(as_of):
            blocked.setdefault(str(r["code"]), r)
    # `blocked_by`(包 D · 迁移 0348)经 to_jsonb 取:列还没有的库照样读得动(读成 NULL)
    passes = _all(
        cur,
        "SELECT p.id, p.task_id, p.line_key, p.codes, p.kind, p.reason, p.readings, to_jsonb(p) ->> 'blocked_by' AS blocked_by, "
        "to_jsonb(p) -> 'buy_if' AS buy_if, to_jsonb(p) ->> 'condition_id' AS condition_id, p.created_at, to_jsonb(p) AS _row "
        "FROM desk_pass_ledger p WHERE p.trade_date = %s AND p.created_at <= %s ORDER BY p.created_at",
        (d, as_of),
    )
    # 包 D:放过带的「哪条读数变了就买」(buy_if · 自动登记成条件)⇒ 后来变没变(条件成立 / 过期 / 撤 · 截到 as_of)
    conds: dict[int, dict[str, Any]] = {}
    ids = sorted({int(x["condition_id"]) for x in passes if x.get("condition_id")})
    if ids:
        for r in _all(
            cur,
            "SELECT id, status, met_at, met_value, closed_at FROM desk_conditions WHERE id = ANY(%s)",
            (ids,),
        ):
            met = r.get("met_at")
            st = str(r.get("status") or "")
            if st == "met" and met is not None and _cn(met) > _cn(as_of):
                st = "active"  # 截点之后才成立 ⇒ 截点那一刻还没变
            conds[int(r["id"])] = {"status": st, "met_at": met, "met_value": r.get("met_value")}
    # 🔴 评审必改 4(12-03):路 B 的 `price_at_pass` 一行只记一个价(多票的放过记第一只读得到价的)⇒ 点了几只票的放过,
    #    每只票各自按同一个源同一条规则取价(那一刻之前最近一拍分钟盯盘摘要 · 旧过 PASS_PRICE_MAX_AGE_MIN 分钟不算)
    for p in passes:
        cs = [str(c) for c in (p.get("codes") or []) if c]
        if len(cs) > 1 and p.get("created_at") is not None:
            p["_px_by_code"] = pass_prices_at(cur.connection, cs, _cn(p["created_at"]))
    return {
        "bought": bought,
        "blocked": blocked,
        "passes": passes,
        "conditions": conds,
        "presence": desk_presence(cur, d),
    }


_SQL_PRESENCE = """
SELECT
  (SELECT count(*) FROM desk_pass_ledger WHERE trade_date = %(d)s AND task_id = %(t)s) AS passes,
  (SELECT count(*) FROM desk_initiative_answers WHERE trade_date = %(d)s AND session = %(s)s) AS initiative
"""


def desk_presence(cur: Any, d: date) -> dict[str, Any]:
    """那一天两场执行官在不在场(C-2 · M121 · 只读账 · `desk_seat` 座位读数 + 放过账 + 主动出手时点作答)⇒
    `{am, pm, day}`:场次 ∈ present / unattended / unknown(账读不到)· day ∈ present / partial / unattended / unknown.

    一场里指令 · 到价裁定 · 放过(执行官自己写的)· 主动出手时点作答四样**一样都没有** ⇒ 无人值守(在场的一场至少要答主动出手时点)。"""
    from src.fetch.desk_seat import SESSIONS, seat_readings

    out: dict[str, Any] = {}
    for ses, task in SESSIONS.items():
        seat = seat_readings(cur.connection, d, ses)
        try:
            with cur.connection.transaction():
                cur.execute(_SQL_PRESENCE, {"d": d, "t": task, "s": ses})
                extra = dict(cur.fetchone() or {})
        except Exception:  # noqa: BLE001 · 某张账表读不到 ⇒ 判不了(不当缺席)
            extra = {}
        if seat is None or not extra:
            out[ses] = "unknown"
            continue
        n = (
            int(seat.get("directives") or 0)
            + int(seat.get("verdicts") or 0)
            + int(extra.get("passes") or 0)
            + int(extra.get("initiative") or 0)
        )
        out[ses] = "present" if n > 0 else UNATTENDED
    vals = {out.get("am"), out.get("pm")}
    out["day"] = (
        "unknown"
        if "unknown" in vals
        else UNATTENDED
        if vals == {UNATTENDED}
        else "present"
        if vals == {"present"}
        else "partial"
    )
    return out


def unattended_at(presence: Mapping[str, Any] | None, at: datetime | None) -> bool:
    """那一刻落在的那一场无人值守吗(纯函数)· 没有那一刻(全天买不到的 none 行)⇒ 两场都无人值守才算."""
    pr = presence or {}
    if at is None:
        return pr.get("day") == UNATTENDED
    t = _cn(at).time()
    for ses, (t0, t1) in SESSION_WINDOWS.items():
        if t0 <= t < t1:
            return pr.get(ses) == UNATTENDED
    return pr.get("day") == UNATTENDED


def apply_unattended(rows: Iterable[dict[str, Any]], presence: Mapping[str, Any] | None) -> int:
    """名单行里执行官那一栏是「没看见」而那一刻那一场无人值守 ⇒ 改记「无人值守」(就地 · 返改了几行)."""
    n = 0
    for r in rows:
        if r.get("desk_outcome") == "unseen" and unattended_at(presence, r.get("moment_ts")):
            r["desk_outcome"] = UNATTENDED
            r["desk_ref"] = {**(r.get("desk_ref") or {}), "presence": dict(presence or {})}
            n += 1
    return n


def line_passes_of(desk: Mapping[str, Any], line_key: str) -> list[dict[str, Any]]:
    """这条线那一天的**线级放过**(执行官写的 · 那一行没点任何票 · 带读数)⇒ [{pass_id, reason, at}](纯函数 · 按线计)."""
    out = []
    for p in desk.get("passes") or []:
        if (
            str(p.get("line_key") or "") == line_key
            and not (p.get("codes") or [])
            and str(p.get("task_id") or "") != MACHINE_PASS_TASK
            and str(p.get("kind") or "") != "blocked"
            and _has_readings(p.get("readings"))
        ):
            out.append({"pass_id": p["id"], "reason": p.get("reason"), "at": p.get("created_at")})
    return out


def apply_line_passes(rows: Iterable[dict[str, Any]], desk: Mapping[str, Any]) -> int:
    """名单每一行带上它那条线的线级放过条数与出处(就地 · 同线各行同值 · 读方按线去重)⇒ 有线级放过的线几条."""
    cache: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        k = str(r.get("line_key") or "")
        if k not in cache:
            cache[k] = line_passes_of(desk, k)
        lp = cache[k]
        r["line_pass_n"] = len(lp)
        r["line_pass_ref"] = lp or None
    return sum(1 for v in cache.values() if v)


def pass_price_of(p: Mapping[str, Any]) -> float | None:
    """放过账那一行「放过那一刻的价」(路 B 0356 的列 · 候选名依次找 · 读不到 ⇒ None · 印「—」).

    ⚠️ 一行只有一个价(路 B 列注释:多票的放过记第一只〔读得到价的〕)⇒ 给某只票取价走 `pass_price_for`,不直接用这个。"""
    j = p.get("_row") if isinstance(p.get("_row"), Mapping) else p
    for k in PASS_PRICE_KEYS:
        v = _f((j or {}).get(k))
        if v is not None and v > 0:
            return v
    return None


def pass_price_for(p: Mapping[str, Any], code: str) -> tuple[float | None, str]:
    """这一条放过里**这只票**放过那一刻的价(纯函数)⇒ (价, 出处).

    🔴 评审必改 4(12-03):只点了这一只 ⇒ 路 B 的 `price_at_pass`(`pass_ledger`);点了几只 ⇒ 这只票自己的价
    (`desk_outcomes` 按同一个源取好的 `_px_by_code` · `minute_watch_per_code`)· 取不到 ⇒ (None, `multi_code_unattributed`) ——
    不拿这一行唯一那个价安到每只票头上(路 B 记的是第一只读得到价的票)。"""
    cs = [str(c) for c in (p.get("codes") or []) if c]
    if str(code) not in cs:
        return None, "not_in_codes"
    if len(cs) == 1:
        return pass_price_of(p), "pass_ledger"
    v = _f((p.get("_px_by_code") or {}).get(str(code)))
    if v is not None and v > 0:
        return v, "minute_watch_per_code"
    return None, "multi_code_unattributed"


def pass_prices_at(conn: Any, codes: Sequence[str], at: datetime) -> dict[str, float]:
    """`at` 那一刻这几只票的价 ⇒ {码: 价}(读不到的码不在返回里 · 读失败 ⇒ {}).

    与路 B 写口 `desk_act.pass_prices` 同一个源同一条规则:分钟盯盘(`intraday_analysis` · task_id='minute_watch' · summary)
    `at` 之前最近一拍里的 `per_code[码].price` · 那一拍旧过 `PASS_PRICE_MAX_AGE_MIN` 分钟 / 现价 ≤0 ⇒ 不返回。
    摘要行 `created_at` 是不带时区的北京时刻 ⇒ 按北京时刻比。"""
    cs = sorted({str(c).strip() for c in codes if str(c).strip()})
    if not cs:
        return {}
    t = _cn(at)
    naive = t.replace(tzinfo=None)
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT created_at, (SELECT jsonb_object_agg(k, data_layer->'per_code'->k->'price') "
                "FROM unnest(%s::text[]) AS k) AS px FROM intraday_analysis "
                "WHERE date = %s AND task_id = 'minute_watch' AND category = 'summary' AND created_at <= %s "
                "ORDER BY created_at DESC, id DESC LIMIT 1",
                (cs, t.date(), naive),
            )
            row = cur.fetchone()
    except Exception as e:  # noqa: BLE001 · 读不到价不影响机会账别的格(写空)
        logger.warning(
            f"opportunity_ledger · 放过那一刻逐只取价读不到 · {type(e).__name__}: {e!s:.80}"
        )
        return {}
    if not row:
        return {}
    ts = row.get("created_at")
    if isinstance(ts, datetime):
        ts = ts if ts.tzinfo else ts.replace(tzinfo=_CN_TZ)
        if (t - ts).total_seconds() > PASS_PRICE_MAX_AGE_MIN * 60:
            return {}
    out: dict[str, float] = {}
    for c, v in (row.get("px") or {}).items():
        f = _f(v)
        if f is not None and f > 0:
            out[str(c)] = f
    return out


def buy_if_ref(p: Mapping[str, Any], conds: Mapping[int, Mapping[str, Any]]) -> dict[str, Any]:
    """放过那一行带的「哪条读数变了就买」后来变没变(纯函数 · 包 D 的 buy_if → 自动登记的条件)⇒ desk_ref 并进去的几键 · 没带 ⇒ {}."""
    if not p.get("buy_if") and not p.get("condition_id"):
        return {}
    cid = int(p["condition_id"]) if p.get("condition_id") else None
    c = conds.get(cid) if cid is not None else None
    st = str((c or {}).get("status") or "") or None
    return {
        "buy_if": p.get("buy_if"),
        "condition_id": cid,
        "buy_if_status": st,
        "buy_if_changed": None if st is None else st == "met",
        **({"buy_if_met_at": c.get("met_at")} if c and c.get("met_at") and st == "met" else {}),
    }


#: 放过账里机器自己记的行(线脉搏核「必答没答」补记的 unexplained · `line_pulse.TASK_ID`)—— 不是执行官的回答。
#:   🔴 2026-11-23 集成评审(交接边 ③ · 白天执行 N4):原来不分写方,事件类的机器行带触发读数 ⇒ 落成 passed「判断不买」,
#:   周会 / 收盘一页 / 自评第一屏按 `desk_outcome` 数时把「没答」算进了「放过」;必答判定 · 恐慌腿再叫 · 15:25 · 网页时间线早已排除它。
#:   执行官自己写、被写口改记 unexplained 的那种(#1111 ②)仍是回答,照算 passed。
MACHINE_PASS_TASK = "line_pulse"


def _has_readings(x: Any) -> bool:
    if isinstance(x, str):
        try:
            x = json.loads(x)
        except (TypeError, ValueError):
            return bool(x.strip())
    return bool(x)


# rule:score.opportunity_ledger
def outcome_for(
    code: str, line_key: str, desk: Mapping[str, Any]
) -> tuple[str, dict[str, Any], str | None]:
    """四选一(纯函数):bought > blocked > passed > unseen · 返 (outcome, desk_ref, entry_class)."""
    b = desk["bought"].get(code)
    if b is not None:
        pt = b.get("price_trace") if isinstance(b.get("price_trace"), Mapping) else {}
        ec = pt.get("entry_class") if pt else None
        return (
            "bought",
            {
                "decision_id": b["decision_id"],
                "initiative_kind": b.get("initiative_kind"),
                "action": b.get("action"),
                "playbook_ref": b.get("playbook_ref"),
                "fill_price": _f(b.get("fill_price")),
                "filled_at": b.get("filled_at"),
            },
            ec if ec in ENTRY_CLASSES else None,
        )
    r = desk["blocked"].get(code)
    if r is not None:
        rs = r.get("reasons") if isinstance(r.get("reasons"), list) else []
        keys = [str(x.get("key")) for x in rs if isinstance(x, Mapping) and x.get("key")]
        return (
            "blocked",
            {
                "rejection_id": r["id"],
                "source": r.get("source") or "quick_check",
                "floor_keys": keys,
            },
            None,
        )
    machine: dict[str, Any] = {}
    # 🔴 全盘复盘 12-03 续做二:票级「放过」只认**点到本票**的放过行;线级放过(那一行没点任何票)另记一列按线计
    #    (`line_passes_of` · 不算到这条线每只成员头上);点同线别的票的行两边都不算。机器补记的「没答」与执行官试算被拦照旧按
    #    「点到本票 ∨ 线级(没点票)」认(它们不是「判断不买」)。
    matched = [
        p
        for p in desk["passes"]
        if code in [str(c) for c in (p.get("codes") or [])]
        or (not (p.get("codes") or []) and str(p.get("line_key") or "") == line_key)
    ]
    for p in matched:
        # 包 D · 试算被拦没发指令 ⇒ 放过账 kind='blocked'(执行官写的 · 带闸的键)⇒ 归「被拦」(优先于他的放过)
        if (
            str(p.get("kind") or "") == "blocked"
            and str(p.get("task_id") or "") != MACHINE_PASS_TASK
        ):
            return (
                "blocked",
                {
                    "pass_id": p["id"],
                    "source": "pass_blocked",
                    "floor_keys": [str(p.get("blocked_by") or "")],
                },
                None,
            )
    for p in matched:
        if str(p.get("task_id") or "") == MACHINE_PASS_TASK:
            # 线脉搏补记的「没答」不是他的判断(放过账契约:分开记分)⇒ 不算 passed,只在 unseen 的出处里带上这一行
            machine = machine or {"unexplained_pass_id": p["id"], "reason": p.get("reason")}
            continue
        if code not in [str(c) for c in (p.get("codes") or [])]:
            continue  # 线级放过不算本票(另一列按线计)
        if _has_readings(p.get("readings")):
            # 🔴 C-2(#1394)+ 评审必改 4:放过那一刻**这只票**的价(只点它一只 = 路 B 的列 · 点了几只 = 逐只取 · 读不到 ⇒ None 印「—」)
            px, px_basis = pass_price_for(p, code)
            return (
                "passed",
                {
                    "pass_id": p["id"],
                    "kind": p.get("kind"),
                    "reason": p.get("reason"),
                    "pass_price": px,
                    "pass_price_basis": px_basis,
                    "pass_at": p.get("created_at"),
                    **buy_if_ref(p, desk.get("conditions") or {}),
                },
                None,
            )
    return "unseen", machine, None


# ── 总入口 ───────────────────────────────────────────────────────────


def _front(
    members: list[dict[str, Any]],
    snap_amount: Mapping[str, float | None],
    *,
    roles: tuple[str, ...] | None = FRONT_ROLES,
) -> list[tuple[str, str]]:
    """线内前排(纯函数):当天出现过龙头 / 前排 / 中军角色的票 · 按最早首封名次(没封过排后)· 再按成交额 · 至多 FRONT_MAX 只 · [(code, 角色)].

    `roles=None`(簇 / 板块对象 · 派工单 E2 第二段):成员都算(簇的核心池含不涨停的中军与弹性票 · 角色按池里的)。"""
    pool_order = ("leader", "front", "core", "elastic", "catch_up")
    order = roles if roles is not None else pool_order
    order_role = {r: i for i, r in enumerate(order)}
    best_role: dict[str, str] = {}
    seal: dict[str, int] = {}
    for m in members:
        c, role = str(m["code"]), str(m.get("role") or "")
        rank_of = order_role.get(role, len(order) if roles is None else None)
        if rank_of is not None and (
            c not in best_role or rank_of < order_role.get(best_role[c], len(order))
        ):
            best_role[c] = role
        sr = m.get("seal_rank")
        if sr is not None:
            seal[c] = min(seal.get(c, 10**6), int(sr))
    ranked = sorted(best_role, key=lambda c: (seal.get(c, 10**6), -(snap_amount.get(c) or 0.0), c))
    return [(c, best_role[c]) for c in ranked[:FRONT_MAX]]


def leader_reseal_entry(
    line_ticks: list[dict[str, Any]], by_code: Mapping[str, list[dict[str, Any]]]
) -> tuple[str | None, dict[str, Any] | None, list[str]]:
    """龙头首次回封那一拍(纯函数 · W3 回修 5):逐拍取**那一拍**线表里的 `leader_code`,龙头那一拍在回封窗 ⇒ 入场 ·
    返 (龙头, 那一拍的成员行, 当天按拍认过的龙头)· 没有 ⇒ (None, None, 认过的龙头)。

    原写法拿收盘那一拍的龙头回头找它当天哪一拍回封过 —— 用了收盘之后才知道的「谁是龙头」,基线占了便宜。
    """
    seen: list[str] = []
    for t in sorted(line_ticks, key=lambda r: _cn(r["tick_ts"])):
        lead = str(t.get("leader_code") or "")
        if not lead:
            continue
        if lead not in seen:
            seen.append(lead)
        m = _at_tick(by_code.get(lead, []), _cn(t["tick_ts"]))
        if m is not None and str(m.get("buyability") or "") == "reseal_window":
            return lead, m, seen
    return None, None, seen


def _avg(xs: Iterable[float | None]) -> float | None:
    vs = [x for x in xs if x is not None]
    return round(sum(vs) / len(vs), 6) if vs else None


# rule:score.opportunity_ledger
def build(conn: Any, trade_date: date, as_of: datetime) -> dict[str, Any]:
    """机会账一天(截至 as_of 的纯函数 · 写两张表 + 每类建表状态 · 这一趟真建出行的那几类才替换 · 不提交)·
    返 {lines, rows, baselines, classes, note}.

    🔴 DEC-341 派工单 E2 · E2-1:名单七类(`opportunity_ledger_classes.SOURCE_CLASSES`)· 第一段建 ① 现行的最强的线 × 线内前排 ·
    ② 实际买入的票 · ③ 板块强度榜前列而没涨停的 · ④ ~ ⑦ 读包 D 的表(某一类读不到 ⇒ skipped · 不印成 0)。
    🔴 W3 回修 2(保留):某一类输入读不到 ⇒ 那一类**不删、不建**(旧行留着)· 状态 `skipped` 写原因;七类一行都没建出 ⇒ 整天不动,
    返回 `skipped`(作业层据此写 covers_date 空 + degraded)—— 读方读成「没算」而不是「没有机会」。
    """
    from src.fetch import opportunity_ledger_classes as oc
    from src.fetch.unanswered_in_view import rebuild_for_day

    d = trade_date
    with conn.cursor(row_factory=dict_row) as cur:
        desk = desk_outcomes(cur, d, as_of)
    core = _build_core(conn, d, as_of, desk)
    status: dict[str, dict[str, Any]] = {"core_pool": core["status"]}
    rows_out: list[dict[str, Any]] = list(core["rows"])
    with conn.cursor(row_factory=dict_row) as cur:
        for name, fn in (
            ("bought", oc.bought_rows),
            ("board_top", oc.board_top_rows),
            ("contra", oc.contra_rows),
            ("catalyst", oc.catalyst_rows),
            ("initiative", oc.initiative_rows),
            ("user_hint", oc.user_rows),
        ):
            try:
                with conn.transaction():
                    got, st = fn(conn, cur, d, as_of, desk)
            except Exception as e:  # noqa: BLE001 · 一类读不到不连累别的类(那一类旧行留着 · 状态写原因)
                logger.warning(
                    f"opportunity_ledger · {d} · {name} 没建 · {type(e).__name__}: {e!s:.160}"
                )
                got, st = (
                    [],
                    {"status": "skipped", "n_rows": 0, "why": f"{type(e).__name__}: {e!s:.160}"},
                )
            rows_out += got
            status[name] = st
        seal = oc.sealed_close_map(cur, d, [str(r["code"]) for r in rows_out], as_of)
    for r in rows_out:
        v, src = seal.get(str(r["code"]), (None, "none"))
        r["sealed_close"] = v
        if v is None:
            r["cell_missing"] = {**r["cell_missing"], "sealed_close": "not_collected"}
        else:
            r["cell_missing"] = {k: x for k, x in r["cell_missing"].items() if k != "sealed_close"}
        r.setdefault("source_class", "core_pool")
        r["sealed_basis"] = src
    # 🔴 全盘复盘 12-03 C-2(M121):那一场无人值守 ⇒「没看见」改记「无人值守」(不归因成叫醒面没盖住)
    apply_unattended(rows_out, desk.get("presence"))
    # 🔴 续做二:线级放过另出一列(按线计 · 不算到成员头上)
    apply_line_passes(rows_out, desk)
    built = [k for k, s in status.items() if s["status"] in ("built", "empty")]
    if not any(s["status"] == "built" for s in status.values()) and not core["bases"]:
        out = _skipped(
            d,
            core.get("skip_code") or "nothing_built",
            "七类一行都没建出来 · "
            + " · ".join(f"{k}:{s.get('why')}" for k, s in status.items() if s.get("why"))[:400],
            n_ticks=core.get("n_ticks", 0),
        )
        out["classes"] = status
        return out
    _write(
        conn,
        d,
        rows_out,
        core["bases"],
        classes=built,
        rebuild_bases=core["status"]["status"] in ("built", "empty"),
    )
    with conn.cursor(row_factory=dict_row) as cur:
        oc.write_status(cur, d, status)
    unanswered = rebuild_for_day(conn, d, as_of, version="close")
    return {
        "trade_date": d.isoformat(),
        "lines": [{"line_key": k, "close_rank": core["ranks"].get(k)} for k in core["lines"]],
        "rows": len(rows_out),
        "baselines": len(core["bases"]),
        "n_ticks": core.get("n_ticks", 0),
        "classes": status,
        "unanswered": unanswered,
        "note": UNCHARGED_NOTE,
    }


def _build_core(conn: Any, d: date, as_of: datetime, desk: Mapping[str, Any]) -> dict[str, Any]:
    """第 ① 类(现行口径:当天最强的线 × 线内前排 × 买得到的时刻 + 四条朴素基线)· 返 {rows, bases, status, lines, ranks, n_ticks, skip_code?}."""
    with conn.cursor(row_factory=dict_row) as cur:
        ticks = _ticks(cur, d, as_of)
        if not ticks:
            return {
                "rows": [],
                "bases": [],
                "lines": [],
                "ranks": {},
                "n_ticks": 0,
                "skip_code": "no_regular_ticks",
                "status": {
                    "status": "skipped",
                    "n_rows": 0,
                    "why": "当天线 × 时刻表没有常规拍(读数作业没跑 / 没落表)",
                },
            }
        lines, ranks = strongest_set(conn, d, ticks)
        # 🔴 DEC-341 派工单 E2 第二段:第 ① 类再并两张榜上的簇 / 板块对象(包 B1 · 被拦的照收)
        from src.fetch.opportunity_ledger_classes import two_board_objects

        objs, obj_rank, obj_blocked, board_notes = two_board_objects(
            conn, ticks, close_n=TOP_N_CLOSE, ever_n=EVER_TOP_N
        )
        kinds: dict[str, str] = dict.fromkeys(lines, "reason")
        for k, kind in objs:
            if k not in kinds:
                kinds[k] = kind
                lines.append(k)
                ranks[k] = obj_rank.get(k)
        if not lines:
            return {
                "rows": [],
                "bases": [],
                "lines": [],
                "ranks": {},
                "n_ticks": len(ticks),
                "skip_code": "no_strongest_lines",
                "status": {
                    "status": "skipped",
                    "n_rows": 0,
                    "why": "当天取不到最强的线(strongest_lines 返回空)",
                },
            }
        peaks = _peaks(cur, lines, d, as_of)
        line_rows = _group(
            _all(
                cur,
                "SELECT line_key, tick_ts, n_sealed, etf_code, leader_code FROM line_tick_5min WHERE trade_date = %s "
                "AND tick_kind = 'regular' AND tick_ts <= %s AND line_key = ANY(%s) ORDER BY tick_ts",
                (d, as_of, lines),
            ),
            "line_key",
        )
        series = {
            k: [(_cn(r["tick_ts"]), r.get("n_sealed")) for r in rows]
            for k, rows in line_rows.items()
        }
        last_tick = {
            str(r["line_key"]): r
            for r in _all(
                cur,
                "SELECT DISTINCT ON (line_key) line_key, etf_code, leader_code FROM line_tick_5min WHERE trade_date = %s "
                "AND tick_kind = 'regular' AND tick_ts <= %s AND line_key = ANY(%s) ORDER BY line_key, tick_ts DESC",
                (d, as_of, lines),
            )
        }
        members = _group(
            _all(
                cur,
                "SELECT code, line_key, tick_ts, role, buyability, seal_rank FROM line_member_tick WHERE trade_date = %s "
                "AND tick_ts <= %s AND line_key = ANY(%s) ORDER BY tick_ts",
                (d, as_of, lines),
            ),
            "line_key",
        )
        obj_keys = [k for k in lines if kinds.get(k) in ("cluster", "board")]
        if obj_keys:
            ck = [k for k in obj_keys if kinds[k] == "cluster"]
            bk = [k for k in obj_keys if kinds[k] == "board"]
            for r in _all(
                cur,
                "SELECT code, line_key, tick_ts, role, buyability, seal_rank, cluster_key, board_keys FROM line_member_tick "
                "WHERE trade_date = %s AND tick_ts <= %s AND (cluster_key = ANY(%s) OR board_keys && %s::text[]) ORDER BY tick_ts",
                (d, as_of, ck, bk),
            ):
                hit = ([r["cluster_key"]] if r.get("cluster_key") in ck else []) + [
                    b for b in (r.get("board_keys") or []) if b in bk
                ]
                for k in hit:
                    members.setdefault(k, []).append({**r, "line_key": k})
        pool_roles: dict[str, dict[str, str]] = {}
        for k in [k for k in obj_keys if kinds[k] == "cluster"]:
            from src.db.theme_cluster import pool_of

            pool_roles[k] = {
                str(x["code"]): str(x.get("role") or "") for x in pool_of(conn, k, as_of)
            }
        codes = sorted({str(m["code"]) for ms in members.values() for m in ms})
        etfs = sorted({str(r["etf_code"]) for r in last_tick.values() if r.get("etf_code")})
        snap = _snapshot(cur, d, as_of, codes + etfs)
        limits = {
            str(r["code"]): _f(r["up_limit"])
            for r in _all(
                cur,
                "SELECT code, up_limit FROM stk_limit_daily WHERE trade_date = %s AND code = ANY(%s)",
                (d, codes),
            )
        }
    amount_latest: dict[str, float | None] = {}
    for (c, _t), r in sorted(snap.items(), key=lambda kv: kv[0][1]):
        amount_latest[c] = _f(r.get("amount"))
    tail_at = datetime.combine(d, TAIL_AT, tzinfo=_CN_TZ)
    rows_out: list[dict[str, Any]] = []
    base_out: list[dict[str, Any]] = []
    for k in lines:
        formed = formed_at(series.get(k, []), peaks.get(k))
        ms = members.get(k, [])
        kind = kinds.get(k, "reason")
        if kind == "cluster":
            # 簇 = 核心池(包 B1 `theme_cluster.pool_of` · 含不涨停的中军与弹性票)· 角色按池里的
            pr = pool_roles.get(k) or {}
            ms = [
                {**m, "role": pr.get(str(m["code"])) or m.get("role")}
                for m in ms
                if str(m["code"]) in pr
            ] or ms
            front = _front(ms, amount_latest, roles=None)
        elif kind == "board":
            front = _front(ms, amount_latest, roles=None)
        else:
            front = _front(ms, amount_latest)
        by_code = _group(ms, "code")
        tail_vals: list[tuple[str, dict[str, Any]]] = []
        for code, role in front:
            mrows = by_code.get(code, [])
            mom = moments_for(mrows, formed, tail_at)
            outcome, ref, ec = outcome_for(code, k, desk)
            cm_line = {"line_rank": "not_applicable"} if ranks.get(k) is None else {}
            if not mom:
                last_role = str((mrows[-1] if mrows else {}).get("role") or "") or role
                rows_out.append(
                    {
                        "trade_date": d,
                        "line_key": k,
                        "code": code,
                        "moment": "none",
                        "line_rank": ranks.get(k),
                        "role": last_role,
                        "moment_ts": None,
                        "moment_price": None,
                        **dict.fromkeys(RET_COLS.values()),
                        "o1_buyable": None,
                        "desk_outcome": outcome,
                        "desk_ref": ref,
                        "entry_class": ec,
                        "source_class": "core_pool",
                        "buyable": False,
                        "cell_missing": {
                            **cm_line,
                            **dict.fromkeys(
                                (*RET_COLS.values(), "o1_buyable", "moment_price"), "not_applicable"
                            ),
                            # cell_missing 唯一保留键 = _why(SEAMS §10 · 列名 → 一句更细的原因)
                            "_why": {
                                "moment_price": "全天买不到(没有开着 / 回封窗 / 尾盘开着的那一拍)· 不算收益",
                                "role": "没有可买的那一刻 ⇒ 记最后一拍的角色",
                            },
                        },
                    }
                )
                continue
            for moment, r in mom.items():
                ts = _cn(r["tick_ts"])
                px = _px_at(snap, code, ts, "limit_up" if moment == "reseal" else "price")
                if px is None and moment == "reseal":
                    px = limits.get(code)  # 快照没带涨停价 ⇒ 当天涨停价表
                vals, miss = _returns(conn, code, d, px, as_of)
                rows_out.append(
                    {
                        "trade_date": d,
                        "line_key": k,
                        "code": code,
                        "moment": moment,
                        "line_rank": ranks.get(k),
                        "role": str(r.get("role") or "") or None,
                        "moment_ts": ts,
                        "moment_price": px,
                        **vals,
                        "desk_outcome": outcome,
                        "desk_ref": ref,
                        "entry_class": ec,
                        "source_class": "core_pool",
                        "buyable": True,
                        "cell_missing": {**cm_line, **miss},
                    }
                )
                if moment == "tail":
                    tail_vals.append((code, vals))
        if kind != "reason":
            continue  # 四条朴素基线只给原因词线(簇 / 板块没有线 ETF 与线龙头那一套口径)
        base_out += _baselines(
            conn,
            d,
            as_of,
            k,
            tail_vals,
            last_tick.get(k),
            line_rows.get(k, []),
            by_code,
            snap,
            limits,
            tail_at,
        )
    if not rows_out and not base_out:
        st = {"status": "skipped", "n_rows": 0, "why": "最强的线有,但一行都没建出来"}
        return {
            "rows": [],
            "bases": [],
            "lines": lines,
            "ranks": ranks,
            "n_ticks": len(ticks),
            "skip_code": "nothing_built",
            "status": st,
        }
    return {
        "rows": rows_out,
        "bases": base_out,
        "lines": lines,
        "ranks": ranks,
        "n_ticks": len(ticks),
        "status": {
            "status": "built" if rows_out else "empty",
            "n_rows": len(rows_out),
            "why": None,
        },
    }


def _skipped(d: date, code: str, why: str, *, n_ticks: int = 0) -> dict[str, Any]:
    return {
        "trade_date": d.isoformat(),
        "lines": [],
        "rows": 0,
        "baselines": 0,
        "n_ticks": n_ticks,
        "skipped": code,
        "why": why,
    }


def run_summary(out: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """一趟作业的回执字段(纯函数 · SEAMS §3「covers_date 只许写这一趟真覆盖到的日子」):
    covers_date = 真建出行的最晚一天(没有 ⇒ None)· degraded = 有一天报错或被跳过 · reason = 哪几天为什么."""
    built = [
        k
        for k, v in out.items()
        if int(v.get("rows") or 0) + int(v.get("baselines") or 0) + int(v.get("refilled") or 0) > 0
        and "error" not in v
    ]
    bad = {
        k: (v.get("error") or v.get("why"))
        for k, v in out.items()
        if "error" in v or v.get("skipped")
    }
    # 🔴 DEC-341 派工单 E2:七类各建各的 —— 某一类输入读不到没建(skipped)⇒ 那一天也算降级,原因写哪一类为什么
    for k, v in out.items():
        cls = v.get("classes") if isinstance(v, Mapping) else None
        if k in bad or not isinstance(cls, Mapping):
            continue
        sk = {
            c: s.get("why")
            for c, s in cls.items()
            if isinstance(s, Mapping) and s.get("status") == "skipped"
        }
        if sk:
            bad[k] = " · ".join(f"{c} 没建:{w}" for c, w in sk.items())
    return {
        "covers_date": max((date.fromisoformat(k) for k in built), default=None),
        "degraded": bool(bad),
        "reason": bad or None,
        "rows_written": sum(
            int(v.get("rows") or 0) + int(v.get("baselines") or 0) + int(v.get("refilled") or 0)
            for v in out.values()
        ),
    }


def _group(rows: list[dict[str, Any]], key: str) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        out.setdefault(str(r.get(key)), []).append(r)
    return out


# rule:score.opportunity_ledger
def _baselines(
    conn: Any,
    d: date,
    as_of: datetime,
    k: str,
    tail_vals: list[tuple[str, dict[str, Any]]],
    last: Mapping[str, Any] | None,
    line_ticks: list[dict[str, Any]],
    by_code: Mapping[str, list[dict[str, Any]]],
    snap: Mapping[tuple[str, datetime], Mapping[str, Any]],
    limits: Mapping[str, float | None],
    tail_at: datetime,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []

    def _row(
        name: str,
        codes: list[str],
        ts: datetime | None,
        vals: Mapping[str, Any] | None,
        *,
        applicable: bool,
        note: str,
    ) -> None:
        out.append(
            {
                "trade_date": d,
                "line_key": k,
                "baseline": name,
                "codes": codes,
                "entry_ts": ts,
                **{c: (vals or {}).get(c) for c in RET_COLS.values()},
                "applicable": applicable,
                "note": note,
            }
        )

    two = tail_vals[:2]
    _row(
        "tail_two",
        [c for c, _v in two],
        tail_at if two else None,
        {c: _avg(v.get(c) for _code, v in two) for c in RET_COLS.values()} if two else None,
        applicable=True,
        note=f"{TAIL_AT:%H:%M} 等权买线内还开着的前两只 · {UNCHARGED_NOTE}"
        if two
        else f"{TAIL_AT:%H:%M} 线内前排没有开着的 ⇒ 这条基线当天不出手",
    )
    etf = str((last or {}).get("etf_code") or "")
    if not etf:
        _row("tail_etf", [], None, None, applicable=False, note="线没有映射 ETF(概念类线)⇒ 不适用")
    else:
        # 🔴 DEC-341 派工单 E2 · E2-1.4:线 ETF 的快照价只经包 E1 的读函数 `etf_snapshot.price_at`(ETF 小圈每拍快照 · 台账 #1311)
        r = etf_price_at(conn, d, etf, tail_at)
        px = _f((r or {}).get("price"))
        vals, _miss = _returns(conn, etf, d, px, as_of)
        _row(
            "tail_etf",
            [etf],
            _cn(r["tick_ts"]) if r else None,
            vals,
            applicable=True,
            note=f"{TAIL_AT:%H:%M} 买线 ETF · {UNCHARGED_NOTE}"
            + ("" if px else " · ETF 那一拍没有快照价(etf_snapshot.price_at 读不到)"),
        )
    lead, lr, seen = leader_reseal_entry(line_ticks, by_code)
    if not seen:
        _row(
            "leader_reseal",
            [],
            None,
            None,
            applicable=True,
            note="线龙头哪一拍都认不出 ⇒ 这条基线当天不出手",
        )
    elif lead is None or lr is None:
        _row(
            "leader_reseal",
            seen,
            None,
            None,
            applicable=True,
            note="每一拍的龙头在它是龙头的那一拍都没有回封 ⇒ 这条基线当天不出手",
        )
    else:
        ts = _cn(lr["tick_ts"])
        vals, _miss = _returns(
            conn, lead, d, _px_at(snap, lead, ts, "limit_up") or limits.get(lead), as_of
        )
        _row(
            "leader_reseal",
            [lead],
            ts,
            vals,
            applicable=True,
            note=f"那一拍线表的龙头首次回封买(涨停价)· {UNCHARGED_NOTE}",
        )
    _row("none", [], None, dict.fromkeys(RET_COLS.values(), 0.0), applicable=True, note="不做 = 0")
    return out


class _DictRows:
    """把任意连接包成「execute 回字典行」的样子(E1 的读函数按字典行读 · 机会账的连接两种行工厂都可能)."""

    def __init__(self, conn: Any) -> None:
        self._c = conn

    def execute(self, sql: str, params: Any = None) -> Any:
        cur = self._c.cursor(row_factory=dict_row)
        cur.execute(sql, params)
        return cur


# rule:score.opportunity_ledger
def etf_price_at(conn: Any, d: date, code: str, at: datetime) -> dict[str, Any] | None:
    """线 ETF 在 `at` 那一拍的快照价(只经 `etf_snapshot.price_at` · 往前最多 `PRICE_SLACK_MIN` 分钟)· 取不到 ⇒ None."""
    from src.fetch.etf_snapshot import price_at

    return price_at(_DictRows(conn), d, code, at)


def _jd(x: Any) -> str:
    def _d(v: Any) -> Any:
        if isinstance(v, Decimal):
            return float(v)
        if isinstance(v, datetime | date):
            return v.isoformat()
        return str(v)

    return json.dumps(x, ensure_ascii=False, default=_d)


# rule:lookback.append_only
def _write(
    conn: Any,
    d: date,
    rows: list[dict[str, Any]],
    bases: list[dict[str, Any]],
    *,
    classes: list[str] | None = None,
    rebuild_bases: bool = True,
) -> None:
    """替换那一天:只删这一趟建了的那几类(`classes` · None = 全部)的行;基线只在第 ① 类建了时替换.

    🔴 评审必改 1(12-03):删之前先把那一天现行行留旧版进版本库(`ledger_versions.archive_before_rewrite` · 内容没变不追加 ·
    同一事务)—— 重跑旧日子(如 12-01 ~ 12-03 改记无人值守)不再丢旧标签与出处。"""
    from src.db.ledger_versions import archive_before_rewrite

    archive_before_rewrite(
        conn,
        "opportunity_ledger_daily",
        d,
        ("source_class", "line_key", "code", "moment"),
        source="opportunity_ledger:before_rebuild",
    )
    if rebuild_bases:
        archive_before_rewrite(
            conn,
            "opportunity_baseline_daily",
            d,
            ("line_key", "baseline"),
            source="opportunity_ledger:before_rebuild",
        )
    with conn.cursor() as cur:
        if classes is None:
            cur.execute("DELETE FROM opportunity_ledger_daily WHERE trade_date = %s", (d,))
        else:
            cur.execute(
                "DELETE FROM opportunity_ledger_daily WHERE trade_date = %s AND source_class = ANY(%s)",
                (d, list(classes)),
            )
        if rebuild_bases:
            cur.execute("DELETE FROM opportunity_baseline_daily WHERE trade_date = %s", (d,))
        for r in rows:
            cur.execute(
                "INSERT INTO opportunity_ledger_daily (trade_date, line_key, code, moment, source_class, line_rank, role, moment_ts, "
                "moment_price, ret_to_close, ret_to_o1, ret_to_c1, ret_to_c3, o1_buyable, desk_outcome, desk_ref, entry_class, "
                "sealed_close, buyable, cell_missing, line_pass_n, line_pass_ref) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s::jsonb, %s, %s::jsonb) "
                "ON CONFLICT (trade_date, line_key, code, moment, source_class) DO NOTHING",
                (
                    r["trade_date"],
                    r["line_key"],
                    r["code"],
                    r["moment"],
                    r.get("source_class") or "core_pool",
                    r["line_rank"],
                    r["role"],
                    r["moment_ts"],
                    r["moment_price"],
                    r["ret_to_close"],
                    r["ret_to_o1"],
                    r["ret_to_c1"],
                    r["ret_to_c3"],
                    r["o1_buyable"],
                    r["desk_outcome"],
                    _jd(r["desk_ref"]),
                    r["entry_class"],
                    r.get("sealed_close"),
                    r.get("buyable"),
                    _jd(r["cell_missing"]),
                    r.get("line_pass_n"),
                    None if r.get("line_pass_ref") is None else _jd(r["line_pass_ref"]),
                ),
            )
        if not rebuild_bases:
            return
        for b in bases:
            cur.execute(
                "INSERT INTO opportunity_baseline_daily (trade_date, line_key, baseline, codes, entry_ts, ret_to_close, ret_to_o1, "
                "ret_to_c1, ret_to_c3, applicable, note) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    b["trade_date"],
                    b["line_key"],
                    b["baseline"],
                    b["codes"],
                    b["entry_ts"],
                    b["ret_to_close"],
                    b["ret_to_o1"],
                    b["ret_to_c1"],
                    b["ret_to_c3"],
                    b["applicable"],
                    b["note"],
                ),
            )


# ── 补算(W3 回修 8)─────────────────────────────────────────────────


def merge_cell_missing(old: Mapping[str, Any], new_miss: Mapping[str, Any]) -> dict[str, Any]:
    """补算后的 cell_missing(纯函数):收益那几格的缺失语义与 `_why` 换成这一次的,其余键(名次 · 角色 · 那一刻的价)原样."""
    keep = {k: v for k, v in old.items() if k not in RET_CELLS and k != "_why"}
    old_why = {k: v for k, v in dict(old.get("_why") or {}).items() if k not in RET_CELLS}
    fresh = {k: v for k, v in new_miss.items() if k != "_why"}
    why = {**old_why, **dict(new_miss.get("_why") or {})}
    return {**keep, **fresh, **({"_why": why} if why else {})}


def _refillable_path() -> str:
    from src.db.forward_returns import REFILLABLE_GAPS

    conds = " || ".join(f'@ == "{g}"' for g in REFILLABLE_GAPS)
    return f"$._why.* ? ({conds})"


def _num_eq(a: Any, b: Any) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, bool) or isinstance(b, bool):
        return bool(a) == bool(b)
    return abs(float(a) - float(b)) < 1e-9


def refill(conn: Any, trade_date: date, as_of: datetime) -> dict[str, Any]:
    """一天的补算(截至 as_of · 不提交):收益格还带「可补」原因的行**只重算收益格**(行不重建 · 执行官那一栏不动)·
    基线出过手(`entry_ts` 非空)而收益格还空的按同一个价重算 · 返 {refilled, refilled_rows, refilled_baselines}."""
    d = trade_date
    n_rows = n_base = 0
    with conn.cursor(row_factory=dict_row) as cur:
        rows = _all(
            cur,
            "SELECT line_key, code, moment, source_class, moment_price, ret_to_close, ret_to_o1, ret_to_c1, ret_to_c3, "
            "o1_buyable, cell_missing FROM opportunity_ledger_daily WHERE trade_date = %s AND moment <> 'none' "
            "AND moment_price IS NOT NULL AND jsonb_path_exists(cell_missing, %s::jsonpath)",
            (d, _refillable_path()),
        )
        bases = _all(
            cur,
            "SELECT line_key, baseline, codes, entry_ts, ret_to_close, ret_to_o1, ret_to_c1, ret_to_c3 "
            "FROM opportunity_baseline_daily WHERE trade_date = %s AND applicable AND baseline <> 'none' "
            "AND entry_ts IS NOT NULL AND (ret_to_close IS NULL OR ret_to_o1 IS NULL OR ret_to_c1 IS NULL "
            "OR ret_to_c3 IS NULL)",
            (d,),
        )
        tail_px = {
            (str(r["line_key"]), str(r["code"])): _f(r["moment_price"])
            for r in _all(
                cur,
                "SELECT line_key, code, moment_price FROM opportunity_ledger_daily WHERE trade_date = %s AND moment = 'tail'",
                (d,),
            )
        }
        snap_keys = [
            (c, _cn(b["entry_ts"]))
            for b in bases
            if b["baseline"] in ("tail_etf", "leader_reseal")
            for c in (b.get("codes") or [])[:1]
        ]
        snap = (
            {
                (str(r["code"]), _cn(r["tick_ts"])): r
                for r in _all(
                    cur,
                    "SELECT code, tick_ts, price, limit_up FROM market_snapshot_5min WHERE trade_date = %s "
                    "AND tick_ts <= %s AND code = ANY(%s)",
                    (d, as_of, sorted({c for c, _t in snap_keys})),
                )
            }
            if snap_keys
            else {}
        )
        limits = {
            str(r["code"]): _f(r["up_limit"])
            for r in _all(
                cur,
                "SELECT code, up_limit FROM stk_limit_daily WHERE trade_date = %s AND code = ANY(%s)",
                (d, sorted({c for c, _t in snap_keys})),
            )
        }
    with conn.cursor() as wcur:
        for r in rows:
            vals, miss = _returns(conn, str(r["code"]), d, _f(r["moment_price"]), as_of)
            old = dict(r.get("cell_missing") or {})
            cm = merge_cell_missing(old, miss)
            if cm == old and all(_num_eq(vals[c], r.get(c)) for c in RET_CELLS):
                continue  # 还没到日子 · 什么都没变
            wcur.execute(
                "UPDATE opportunity_ledger_daily SET ret_to_close = %s, ret_to_o1 = %s, ret_to_c1 = %s, ret_to_c3 = %s, "
                "o1_buyable = %s, cell_missing = %s::jsonb "
                "WHERE trade_date = %s AND line_key = %s AND code = %s AND moment = %s AND source_class = %s",
                (
                    vals["ret_to_close"],
                    vals["ret_to_o1"],
                    vals["ret_to_c1"],
                    vals["ret_to_c3"],
                    vals["o1_buyable"],
                    _jd(cm),
                    d,
                    r["line_key"],
                    r["code"],
                    r["moment"],
                    r.get("source_class") or "core_pool",
                ),
            )
            n_rows += wcur.rowcount or 0
        n_seal = _refill_sealed(conn, wcur, d, as_of)
        for b in bases:
            k, name, codes = str(b["line_key"]), str(b["baseline"]), list(b.get("codes") or [])
            ts = _cn(b["entry_ts"])
            if name == "tail_two":
                got = [_returns(conn, c, d, tail_px.get((k, c)), as_of)[0] for c in codes]
                new = {c: _avg(v.get(c) for v in got) for c in RET_COLS.values()} if got else {}
            elif name == "tail_etf" and codes:
                er = etf_price_at(conn, d, codes[0], ts)
                new = _returns(conn, codes[0], d, _f((er or {}).get("price")), as_of)[0]
            elif name == "leader_reseal" and codes:
                px = _px_at(snap, codes[0], ts, "limit_up") or limits.get(codes[0])
                new = _returns(conn, codes[0], d, px, as_of)[0]
            else:
                continue
            vals2 = {c: (b.get(c) if new.get(c) is None else new.get(c)) for c in RET_COLS.values()}
            if all(_num_eq(vals2[c], b.get(c)) for c in RET_COLS.values()):
                continue
            wcur.execute(
                "UPDATE opportunity_baseline_daily SET ret_to_close = %s, ret_to_o1 = %s, ret_to_c1 = %s, ret_to_c3 = %s "
                "WHERE trade_date = %s AND line_key = %s AND baseline = %s",
                (
                    vals2["ret_to_close"],
                    vals2["ret_to_o1"],
                    vals2["ret_to_c1"],
                    vals2["ret_to_c3"],
                    d,
                    k,
                    name,
                ),
            )
            n_base += wcur.rowcount or 0
    from src.fetch.unanswered_in_view import rebuild_for_day

    # 🔴 全盘复盘 12-03 C-2(#1394 · 设计稿第 6 层 5.2):被放过的主线龙头与前排之后 5 日它与篮子走了多少(到了日子才补 · 只补空格)
    n_fwd5 = refill_fwd5(conn, d, as_of)
    unanswered = rebuild_for_day(conn, d, as_of, version="refill")
    return {
        "trade_date": d.isoformat(),
        "rows": 0,
        "baselines": 0,
        "refilled_fwd5": n_fwd5,
        "refilled": n_rows + n_base + n_seal,
        "refilled_rows": n_rows,
        "refilled_baselines": n_base,
        "refilled_sealed": n_seal,
        "unanswered": unanswered,
    }


# rule:score.opportunity_ledger
def _refill_sealed(conn: Any, wcur: Any, d: date, as_of: datetime) -> int:
    """补算班重判「当天收盘封没封」:15:10 那一版多半是快照口径或判不出 ⇒ 按前向收益表 / 日线重判,变了才改 · 返改了几行."""
    from src.fetch.opportunity_ledger_classes import sealed_close_map

    with conn.cursor(row_factory=dict_row) as cur:
        rows = _all(
            cur,
            "SELECT line_key, code, moment, source_class, sealed_close, cell_missing FROM opportunity_ledger_daily "
            "WHERE trade_date = %s",
            (d,),
        )
        if not rows:
            return 0
        seal = sealed_close_map(cur, d, [str(r["code"]) for r in rows], as_of)
    n = 0
    for r in rows:
        v, _src = seal.get(str(r["code"]), (None, "none"))
        if v is None or v == r.get("sealed_close"):
            continue
        cm = {k: x for k, x in dict(r.get("cell_missing") or {}).items() if k != "sealed_close"}
        wcur.execute(
            "UPDATE opportunity_ledger_daily SET sealed_close = %s, cell_missing = %s::jsonb "
            "WHERE trade_date = %s AND line_key = %s AND code = %s AND moment = %s AND source_class = %s",
            (v, _jd(cm), d, r["line_key"], r["code"], r["moment"], r["source_class"]),
        )
        n += wcur.rowcount or 0
    return n


#: 被放过的主线龙头与前排:之后几个交易日(设计稿第 6 层 5.2 · 「放过买得到的买点」的账 · A 类)
FWD_TD = 5
#: 「对象在两张榜前 K」的 K(与机会账「收盘前几条最强的线」同一个数 · 起步值 · 两张榜由路 A 的 `line_tick_5min.board_rank` 给)
FWD_BOARD_TOP_K = TOP_N_CLOSE
#: 放过时的角色(龙头 / 前排)
FWD_ROLES: tuple[str, ...] = ("leader", "front")
#: 篮子有效成员少于它 ⇒ 篮子那一格空(与第一把尺 / 路 A 同一个数)
FWD_BASKET_MIN = 3


def fwd5_for_row(conn: Any, r: Mapping[str, Any], as_of: datetime) -> dict[str, Any] | None:
    """被放过的主线龙头 / 前排那一行:那一刻的价 → 第 FWD_TD 个交易日收盘(票 · 篮子 = 那一拍这个对象的全部成员等权)⇒
    {stock, basket, basis} · 还没到日子 ⇒ None(下一班再补)."""
    from src.db.forward_returns import forward_from_price

    d, k, code = r["trade_date"], str(r["line_key"]), str(r["code"])
    ts = _cn(r["moment_ts"])
    with conn.cursor(row_factory=dict_row) as cur:
        nd = _all(
            cur,
            "SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date > %s ORDER BY trade_date "
            "LIMIT 1 OFFSET %s",
            (d, FWD_TD - 1),
        )
        end = nd[0]["trade_date"] if nd else None
        if end is None or end > as_of.date():
            return None
        # 对象在两张榜前 K 吗(路 A `line_tick_5min.board_rank` 那一拍)· 那一列没写 ⇒ 退「当天最强的线」(第 ① 类本身就是)
        rk = _all(
            cur,
            "SELECT to_jsonb(t) ->> 'board_rank' AS board_rank FROM line_tick_5min t WHERE trade_date = %s AND line_key = %s "
            "AND tick_ts <= %s ORDER BY tick_ts DESC LIMIT 1",
            (d, k, ts),
        )
        br = rk[0].get("board_rank") if rk else None
        if br is not None:
            on_board = int(br) <= FWD_BOARD_TOP_K
            board_basis = f"board_rank={br}(两张榜那一拍)"
        else:
            on_board = str(r.get("source_class") or "core_pool") == "core_pool"
            board_basis = "board_rank 缺 ⇒ 退机会账第 ① 类(当天最强的线)"
        if not on_board:
            return {
                "stock": None,
                "basket": None,
                "basis": {"skip": "对象不在两张榜前 K", "board": board_basis},
            }
    from src.db.forward_returns import GAP_NOT_YET
    from src.fetch.trade_ruler import basket_from_moment

    stock = None
    if r.get("moment_price"):
        fw = forward_from_price(conn, code, d, float(r["moment_price"]), as_of=as_of)
        if (fw.get("gaps") or {}).get("ret_px_c5") == GAP_NOT_YET:
            return None  # 第 5 日收盘行还没落 ⇒ 下一班再补
        stock = None if fw.get("ret_px_c5") is None else round(float(fw["ret_px_c5"]) * 100.0, 4)
    bk = basket_from_moment(conn, k, d, ts, end, min_valid=FWD_BASKET_MIN)
    basket = bk["ret_pct"]
    return {
        "stock": stock,
        "basket": basket,
        "basis": {
            "end": end.isoformat(),
            "board": board_basis,
            "members": bk["n_members"],
            "basket_valid": bk["n_valid"],
            **({"basket_why": bk["why"]} if basket is None else {}),
            "member_tick": bk["member_tick"],
        },
    }


def refill_fwd5(conn: Any, d: date, as_of: datetime) -> int:
    """那一天被放过的主线龙头 / 前排(放过时角色龙头 / 前排)之后 5 日还空着的格补上 ⇒ 补了几行(不提交 · 只补空格)."""
    with conn.cursor(row_factory=dict_row) as cur:
        try:
            with conn.transaction():
                rows = _all(
                    cur,
                    "SELECT trade_date, line_key, code, moment, source_class, role, moment_ts, moment_price "
                    "FROM opportunity_ledger_daily WHERE trade_date = %s AND desk_outcome = 'passed' AND role = ANY(%s) "
                    "AND moment_ts IS NOT NULL AND fwd5 IS NULL",
                    (d, list(FWD_ROLES)),
                )
        except Exception as e:  # noqa: BLE001 · 列没建(0357 前)⇒ 不补
            logger.warning(f"opportunity_ledger · fwd5 读不到 · {type(e).__name__}: {e!s:.100}")
            return 0
    n = 0
    for r in rows:
        try:
            with conn.transaction():
                got = fwd5_for_row(conn, r, as_of)
                if got is None:
                    continue
                conn.execute(
                    "UPDATE opportunity_ledger_daily SET fwd5_stock_pct = %s, fwd5_basket_pct = %s, fwd5 = %s::jsonb "
                    "WHERE trade_date = %s AND line_key = %s AND code = %s AND moment = %s AND source_class = %s",
                    (
                        got["stock"],
                        got["basket"],
                        _jd(got["basis"]),
                        r["trade_date"],
                        r["line_key"],
                        r["code"],
                        r["moment"],
                        r["source_class"],
                    ),
                )
                n += 1
        except Exception as e:  # noqa: BLE001 · 一行补不了不连累别的
            logger.warning(
                f"opportunity_ledger · fwd5 {r.get('code')} · {type(e).__name__}: {e!s:.100}"
            )
    return n


def build_or_refill(conn: Any, trade_date: date, as_of: datetime) -> dict[str, Any]:
    """补算班的一天(不提交):那一天一行都没有 ⇒ 整天建(收盘那一班没建成);有 ⇒ 只补收益格(不重建 · 不动执行官那一栏)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT EXISTS (SELECT 1 FROM opportunity_ledger_daily WHERE trade_date = %s) "
            "OR EXISTS (SELECT 1 FROM opportunity_baseline_daily WHERE trade_date = %s) AS has",
            (trade_date, trade_date),
        )
        has = bool((cur.fetchone() or {}).get("has"))
    if not has:
        return {**build(conn, trade_date, as_of), "built_by_refill": True}
    return refill(conn, trade_date, as_of)


# ── 作业层 ───────────────────────────────────────────────────────────


def _run(days: list[date], fn: Any, as_of: datetime | None) -> dict[str, Any]:
    from src.core.time_utils import now_cn
    from src.db.job_receipts import note_receipt
    from src.db.pool import db_session

    as_of = as_of or now_cn()
    out: dict[str, Any] = {}
    with db_session() as conn:
        for d in days:
            try:
                r = fn(conn, d, as_of)
                conn.commit()
                out[d.isoformat()] = r
            except Exception as e:  # noqa: BLE001 · 一天失败不连累别的天(回执里报降级)
                conn.rollback()
                out[d.isoformat()] = {"error": f"{type(e).__name__}: {e!s:.160}"}
                logger.error(f"opportunity_ledger · {d} · {type(e).__name__}: {e!s:.160}")
    sm = run_summary(out)
    note_receipt(
        rows_written=sm["rows_written"],
        covers_date=sm["covers_date"],
        source="line_tick_5min · line_member_tick · market_snapshot_5min · forward_from_price · desk 三本账",
        degraded=sm["degraded"],
        **({"reason": sm["reason"]} if sm["reason"] else {}),
    )
    return out


def run_opportunity_ledger(days: list[date], *, as_of: datetime | None = None) -> dict[str, Any]:
    """整天建(收盘那一班 · 这一趟真建出行才替换那一天)."""
    return _run(days, build, as_of)


def run_opportunity_ledger_refill(
    days: list[date], *, as_of: datetime | None = None
) -> dict[str, Any]:
    """补算班:每一天要么补收益格,要么(一行都没有)整天建."""
    return _run(days, build_or_refill, as_of)


def _recent_trading_days(n: int, today: date) -> list[date]:
    from src.db.pool import db_session

    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT trade_date FROM trade_calendar WHERE trade_date <= %s AND is_trading_day ORDER BY trade_date DESC LIMIT %s",
            (today, n),
        )
        return sorted(r["trade_date"] for r in cur.fetchall())


@scheduled_job(
    trigger="cron",
    operation="opportunity_ledger_close",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=15,
    minute=10,
)
def job_opportunity_ledger_close() -> dict[str, Any]:
    """交易日 15:10 · 当日机会账(之后表现当天能算的先填 · 收盘价未落 ⇒ 那几格空着等补算班)."""
    from src.core.time_utils import today_cn

    return run_opportunity_ledger([today_cn()])


@scheduled_job(
    trigger="cron",
    operation="opportunity_ledger_refill",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=20,
    minute=40,
)
def job_opportunity_ledger_refill() -> dict[str, Any]:
    """交易日 20:40(前向收益 20:35 之后)· 回看近 REFILL_TD 个交易日:收益格还带可补原因的行只补收益格
    (不重建行 · 不动执行官那一栏)· 那一天一行都没有 ⇒ 整天建 · 🔴 DEC-341 派工单 E2 · E2-1.4:补完之后重推一版今天的收盘一页
    (15:10 那一版「到收盘」印的是「待补」)."""
    from src.core.time_utils import today_cn

    today = today_cn()
    out = run_opportunity_ledger_refill(_recent_trading_days(REFILL_TD, today))
    if today.isoformat() in out and "error" not in out[today.isoformat()]:
        try:
            from src.fetch.close_page_ledger import repush_close_page

            out["close_page_refill"] = repush_close_page(today)
        except Exception as e:  # noqa: BLE001 · 重推失败不影响补算(15:10 那一版还在 · 如实记进回执)
            logger.warning(
                f"opportunity_ledger · 收盘一页补齐版重推失败 · {type(e).__name__}: {e!s:.160}"
            )
            out["close_page_refill"] = {"error": f"{type(e).__name__}: {e!s:.160}"}
    return out


__all__ = [
    "BASELINES",
    "ENTRY_CLASSES",
    "ENTRY_CLASS_ZH",
    "EVER_TOP_N",
    "FRONT_MAX",
    "MOMENTS",
    "OUTCOMES",
    "TAIL_AT",
    "TOP_N_CLOSE",
    "build",
    "build_or_refill",
    "apply_line_passes",
    "apply_unattended",
    "fwd5_for_row",
    "line_passes_of",
    "refill_fwd5",
    "desk_outcomes",
    "desk_presence",
    "pass_price_for",
    "pass_price_of",
    "pass_prices_at",
    "unattended_at",
    "formed_at",
    "moments_for",
    "merge_cell_missing",
    "outcome_for",
    "refill",
    "strongest",
    "strongest_set",
]
