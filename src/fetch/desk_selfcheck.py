"""执行官自评页 · 当天盘面这把尺(机会账四格 + 四条基线)在第一屏 · 近 N 个交易日「指令 / 放过 / 快核拒 / 卖出腿到价没裁」⇒ 之后表现(作战台就绪包一节 · 0-LLM · 只读 · 读数不是闸).

设计稿 `docs/audits/DESIGN-2026-10-20-selection-bias-and-momentum.md` M3:庭有「庭自评」页,执行官没有 —— 本页把执行官的动作之后怎么走摆出来,
执行官开场先读、答一句「最近哪类动作在反向,今天怎么调」。

## 🔴 W8 换尺(重大修复 · DEC-338 · 设计稿 §14.6 H1 / H3 · `src/db/fill_facts.SCORE_RULER_SINCE` 起)

旧页拿「夜里的名单和规则」当尺:清单票买没买、梯队转没转正、照剧本放弃对不对 ⇒「照规则没买」从来不算漏。夜里不再出买单之后这些尺的对象不存在了,
换成**当天的盘面**:
- **第一屏 = 机会账**(W3 · `opportunity_ledger_daily` / `opportunity_baseline_daily`):当天最强的线 × 线内前排 × 买得到的时刻,
  执行官那一栏四格 —— 买了 · 判断不买(放过 · 带读数)· 底线拦(哪一条)· 没看见 —— 各几只、各格之后表现,并排四条朴素基线。
  「漏」从此只看这四格;**不再有按规则算的红标阈值**。没看见那一格承接了原「机器没产事件的机会」一节。
- **主表**:买入侧(指令 · 撤回 · 放过 · 快核拒)只认换尺日起的行,且已退役的主动性四值(`list` / `bench_sub` / `line_new_first` / `override`)不进;
  卖出侧(卖出指令 · 撤回卖单 · 机器代卖让路 · 卖出腿到价没裁)与缺席期间的机器事件照旧(口径一条没变 · `tests/**/test_w8_keep_half_pins*.py` 钉着)。
  🪦 已删的买入分支:到价放弃、只放弃今天、买入到价超时(及其「本线已确认 / 未确认」)、放过的「授权 / 额度」「转正条件未成立」两类、
  🪦 已删的拒与撤三组:本线确认门拒、夜里买单门拒、机器撤回「夜里买单已否决」—— 它们守的对象(本线确认门、只放弃今天、梯队转正、夜里买单门)随 DEC-338 已退役。
- 🪦 已删两节:条款写法的反事实、「放过 · 转正条件未成立」两本账对齐(对象随剧本条款与转正账已退役)。
- **按入场类别记分**:买入成交按指令账 `price_trace.entry_class`(十五类 · 归回三种入口:当天买 / 次日分歧后的确认 / 买线不买票)分组;
  不再回落到清单 / 梯队剧本的战法,也不再有「冒头首笔」。
- **执行官读数复核**(H3):他引的读数逐面列 —— 支持面 / 反对面 · 引的值对不对事实(写口核对结果 · 拒单留痕里的「所引不符」)· 之后表现 ——
  **不算胜率**(DEC-272:判断类任务不读系统自己的历史胜率)。
- 时延表留,事件换成现行叫醒事件(`analysis_layer.wake` · W2b 事件表);指令 / 放过 / 到价裁定任一算动作,放过账按事件号对回的也算。

## 口径(照旧的部分)

- 🔴 **基准价 = 事件那一分钟的价**(DEC-301 A8):`intraday_bars_daily` 1 分钟线里 ≤ 事件时刻的最后一根收盘(盘前 = 当日第一根开盘);
  该票没有分钟线 ⇒ 退回当日收盘并在「收盘基」列计数。
- 列:+15 分钟(分钟线)· 当日收盘 · 次日收盘 · 第 5 个交易日收盘 —— 后三列只经前向收益助手(`fill_facts.after_returns` · 复权比值 ·
  「第 N 日」按交易日历数 · 停牌那一格空不顺延 · W8 第 3 组换尺;原为未复权收盘、这只票自己的行序)。
- 卖出 / 减仓指令:之后**涨** = 卖早了(反向);卖出腿到价没裁之后跌 = 止损没走。读数不是闸,机器不改阈值;均值与中位并排。
- DEC-332 ⑤:直接成交期指令分 成交 / 未成交(原因)/ 用户坚持;自评窗不跨纪元(`era_floor`)。
"""

from __future__ import annotations

import re
import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

#: 🔴 买入动作名单只认写口那一份(W8 回修 H4 · 评审 R9):原本页自抄一份缺 `add_50` / `add_100` ⇒ 加仓类买入落进「其它指令」、读数复核不判应验
from src.db.desk_act import _BUY_ACTIONS
from src.db.fill_facts import AFTER_BASIS, RETIRED_BUY_INITIATIVES, SCORE_RULER_SINCE

logger = get_logger("fetch")

_BJ = timezone(timedelta(hours=8))

DESK_SELFCHECK_DAYS = 10
#: 卖出侧两句反向提示的门槛(卖出腿到价没裁之后次日跌 ≥ 这么多 · 原始涨幅均值 %)—— 只决定要不要标红,不是闸
#: (买入侧「放过 / 放弃之后涨了」的红标随 W8 换尺删:「漏」只看机会账四格)
DESK_SELFCHECK_MISS_PCT = 3.0
DESK_SELFCHECK_HEAD = "## 🪞 执行官自评 · 近 10 个交易日(第一屏 = 当天机会账四格 · 指令 / 放过 / 快核拒 / 卖出腿到价没裁 ⇒ 之后表现)"

#: 卖出侧本页自留的一份(不全:缺 reduce_30 / reduce_50 ⇒ 归「其它指令」· 回执 7.3-9 既有缺陷照钉 · 不在 H4 范围)
_SELL_ACTIONS = frozenset({"sell", "trim", "reduce", "clear", "sell_all"})
#: 机器撤回(撤回审计 `withdrawn_by` · `desk_fill.AUTO_SELL_WITHDRAW_BY`)
MACHINE_WITHDRAW_AUTO_SELL = "机器撤回 · 代卖让路"

#: 放过理由 → 类(纯关键词 · 按顺序取第一个命中;都不中 ⇒ 其它)
_PASS_CLASSES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("前排封死买不进", re.compile(r"封死|一字|买不进|封板买不|秒回封")),
    ("不合买法", re.compile(r"不合.{0,4}买法|不合战法|不符合买法|不是.{0,4}买法|买法不")),
)


def _buy_actions_all() -> list[str]:
    """买入侧动作(写口那一份 · 换尺切分与入场类别取数用 · SQL 参数)."""
    return sorted(_BUY_ACTIONS)


#: 交易日窗 = 行情表里 ≤ t 的最近 N 个交易日;事件价按 1 分钟线取 ≤ 事件时刻的最后一根(盘前 = 首根开盘)
#: 🔴 买入侧行(指令 · 撤回 · 放过 · 快核拒)只认 ≥ 换尺日 %(ruler)s 且主动性不是停产四值的;卖出侧与缺席事件照旧
_SQL = """
WITH days AS (
  SELECT DISTINCT trade_date AS d FROM daily_quotes
   WHERE trade_date <= %(t)s AND trade_date >= %(t)s::date - 30 AND trade_date >= %(era)s
   ORDER BY 1 DESC LIMIT %(n)s
), ev AS (
  -- DEC-332 ⑤:指令行带「成交状态 | 依据类 | 未成交原因」(直接成交期分 成交 / 未成交(原因)/ 用户坚持 · 之前的行三格全空 ⇒ 旧分组)
  SELECT dd.trade_date AS d, dd.code, dd.action AS act, 'directive' AS src,
         NULLIF(concat_ws('|', COALESCE(dd.fill_status, ''), COALESCE(dd.basis_kind, ''),
                          COALESCE(dd.fill_detail ->> 'reason_cn', '')), '||') AS why,
         dd.created_at AS ts
    FROM desk_directives dd WHERE dd.trade_date IN (SELECT d FROM days)
     AND NOT EXISTS (SELECT 1 FROM decisions x WHERE x.decision_id = dd.decision_id AND x.voided_at IS NOT NULL
                       AND starts_with(COALESCE(x.void_reason, ''), 'desk_withdraw'))
     AND (NOT dd.action = ANY(%(buy)s)
          OR (dd.trade_date >= %(ruler)s AND COALESCE(dd.initiative_kind, '') <> ALL(%(old)s)))
  UNION ALL
  -- 🔴 #1017:执行官撤回的指令按「撤回那一刻」记一笔(照做 = 撤单 ⇒ 买单撤回之后涨 = 撤错了 · 卖单撤回之后跌 = 撤错了)
  --    机器撤回(审计带 withdrawn_by)⇒ why 末尾带「|by=<谁撤的>」⇒ 「机器撤回 · 代卖让路」单列
  SELECT dd.trade_date, dd.code, dd.action, 'withdraw',
         concat_ws(' |by=', w.e ->> 'reason', w.e ->> 'withdrawn_by'), (w.e ->> 'at')::timestamptz
    FROM desk_directives dd JOIN decisions x ON x.decision_id = dd.decision_id
    CROSS JOIN LATERAL (SELECT e FROM jsonb_array_elements(CASE WHEN jsonb_typeof(x.update_log) = 'array'
                                                              THEN x.update_log ELSE '[]'::jsonb END) e
                         WHERE e ->> 'audit' = 'desk_withdraw' ORDER BY e ->> 'at' DESC LIMIT 1) w
   WHERE dd.trade_date IN (SELECT d FROM days) AND x.voided_at IS NOT NULL
     AND starts_with(COALESCE(x.void_reason, ''), 'desk_withdraw')
     AND (NOT dd.action = ANY(%(buy)s)
          OR (dd.trade_date >= %(ruler)s AND COALESCE(dd.initiative_kind, '') <> ALL(%(old)s)))
  UNION ALL
  -- 放过(此刻不买 + 理由 · 买入侧 ⇒ 只认换尺日起)
  SELECT trade_date, unnest(codes), kind, 'pass', reason, created_at
    FROM desk_pass_ledger WHERE trade_date IN (SELECT d FROM days) AND trade_date >= %(ruler)s
  UNION ALL
  -- 快核 / 写口拒单(买入侧只认换尺日起 · 卖出侧照旧)
  SELECT trade_date, code, action, 'reject', reasons::text, created_at
    FROM desk_quick_check_rejections WHERE trade_date IN (SELECT d FROM days)
     AND (NOT action = ANY(%(buy)s) OR trade_date >= %(ruler)s)
  UNION ALL
  -- 🔴 DEC-332 §5.2:卖出腿到价执行官没裁 ⇒ 不成交 · P0 卡 ⇒ 自评「缺席 / 超时」组(之后跌 = 止损没走)
  SELECT a.trade_date, a.code, a.side, 'timeout_sell', a.leg_kind,
         coalesce(a.pushed_at, a.deadline_at, a.fired_at)
    FROM desk_arrival_pending a
   WHERE a.status = 'timeout_pushed' AND a.side = 'sell' AND a.decision_id IS NULL
     AND a.trade_date IN (SELECT d FROM days)
  UNION ALL
  -- 🔴 H3 ③:场次缺席期间成立的机器事件(那一场整段没留下任何账:指令 · 到价裁定 · 放过 · 10-29 上午 / 11-04 全天)
  SELECT ia.date, ia.stock_codes ->> 0, ia.analysis_layer ->> 'event_type', 'absent', s.w, ia.created_at
    FROM intraday_analysis ia
    JOIN (SELECT dd.d, w.w, w.t0, w.t1, w.task
            FROM days dd CROSS JOIN (VALUES ('am', '09:15'::time, '11:31'::time, 'endgame_plan_am'),
                                            ('pm', '11:31'::time, '15:10'::time, 'endgame_plan')) w(w, t0, t1, task)
           WHERE NOT EXISTS (SELECT 1 FROM desk_directives x WHERE x.trade_date = dd.d AND x.task_id = w.task)
             AND NOT EXISTS (SELECT 1 FROM desk_arrival_pending x WHERE x.trade_date = dd.d AND x.verdict_by = w.task)
             AND NOT EXISTS (SELECT 1 FROM desk_pass_ledger x WHERE x.trade_date = dd.d AND x.task_id = w.task)
         ) s ON s.d = ia.date
         AND (ia.created_at AT TIME ZONE 'Asia/Shanghai')::time >= s.t0
         AND (ia.created_at AT TIME ZONE 'Asia/Shanghai')::time < s.t1
   WHERE ia.task_id IN ('tactic_events', 'minute_watch', 'line_pulse') AND ia.category = 'anomaly'
     AND ia.date IN (SELECT d FROM days) AND ia.stock_codes ->> 0 IS NOT NULL
), evt AS (
  SELECT ev.*, (ev.ts AT TIME ZONE 'Asia/Shanghai')::time AS hm FROM ev
)
SELECT evt.d, evt.code, evt.act, evt.src, evt.why, evt.ts,
       coalesce(
         (SELECT b.close FROM intraday_bars_daily b WHERE b.code = evt.code AND b.trade_date = evt.d
            AND b.granularity = '1min' AND b.bar_time <= evt.hm ORDER BY b.bar_time DESC LIMIT 1),
         (SELECT b.open FROM intraday_bars_daily b WHERE b.code = evt.code AND b.trade_date = evt.d
            AND b.granularity = '1min' ORDER BY b.bar_time LIMIT 1)
       ) AS p0,
       (SELECT b.close FROM intraday_bars_daily b WHERE b.code = evt.code AND b.trade_date = evt.d
          AND b.granularity = '1min' AND b.bar_time <= (evt.hm + interval '15 minutes')
        ORDER BY b.bar_time DESC LIMIT 1) AS p15
  FROM evt
"""


def pass_class(reason: str | None) -> str:
    """放过理由 → 类(纯函数 · 关键词按顺序取第一个命中)."""
    t = str(reason or "")
    for name, rx in _PASS_CLASSES:
        if rx.search(t):
            return name
    return "其它"


# rule:score.data_era · rule:desk.user_insist
def _group(src: str | None, act: str | None, why: str | None = None) -> str:
    if src == "pass":
        return f"放过 · {pass_class(why)}"
    if src == "timeout_sell":  # DEC-332 §5.2
        return "缺席 / 超时 · 卖出腿到价未裁"
    if src == "absent":  # H3 ③
        return "缺席期间的机器事件"
    if src == "reject":
        return "快核拒"
    if (
        src == "withdraw"
    ):  # 🔴 #1017 执行官撤回自己的指令(方向按写口同一份动作集 · 认不出归「其它」不默认卖出 · 评审 L1)
        from src.db.desk_act import _SELL_ACTIONS as _DA_SELL
        from src.db.desk_fill import AUTO_SELL_WITHDRAW_BY

        # 机器代卖撤上方挂单让路 不是执行官的判断 ⇒ 单列(不进「撤回指令 · 卖出」· 不标红)
        by = str(why or "").rpartition(" |by=")[2] if " |by=" in str(why or "") else ""
        if by == AUTO_SELL_WITHDRAW_BY:
            return MACHINE_WITHDRAW_AUTO_SELL
        if act in _BUY_ACTIONS:
            return "撤回指令 · 买入"
        if act in _DA_SELL or act in _SELL_ACTIONS:
            return "撤回指令 · 卖出"
        return "撤回指令 · 其它"
    side = (
        "买入指令"
        if act in _BUY_ACTIONS
        else ("卖出 / 减仓指令" if act in _SELL_ACTIONS else "其它指令")
    )
    # rule:score.data_era · rule:desk.user_insist(DEC-332 ⑤:直接成交期分 成交 / 未成交(原因)/ 用户坚持 · 旧行 why 空 ⇒ 旧分组)
    if src == "directive" and why:
        fs, bk, rc = (str(why).split("|") + ["", "", ""])[:3]
        if bk == "user_insist":
            return f"用户坚持 · {side}"
        if fs == "filled":
            return f"{side} · 成交"
        if fs == "voided":  # 0336 · 成交被冲正(记账更正)⇒ 单列,不混进「成交」
            return f"{side} · 成交已冲正"
        if fs in ("resting", "expired_unfilled"):
            return f"{side} · 未成交({rc or '未到价'})"
    return side


def _ret(c0: Any, cx: Any) -> float | None:
    try:
        a, b = float(c0), float(cx)
    except (TypeError, ValueError):
        return None
    return (b / a - 1.0) * 100.0 if a > 0 else None


def _stats(vals: Iterable[float | None]) -> dict[str, Any]:
    xs = [v for v in vals if v is not None]
    if not xs:
        return {"n": 0, "mean": None, "median": None}
    return {"n": len(xs), "mean": statistics.fmean(xs), "median": statistics.median(xs)}


def _returns(r: Mapping[str, Any]) -> dict[str, float | None]:
    """一行 ⇒ 相对事件价的 +15 分钟 / 当日收盘 / 次日 / 5 日(纯函数).

    +15 分钟是盘中分钟线(事件价 → 15 分钟后那一根);当日收盘 / 次日 / 5 日由 `attach_returns` 预先经前向收益助手算好放在行上
    (`rc` / `t1` / `t5` · 百分数 · W8 第 3 组换尺 · 事件价缺 ⇒ 收盘基、当日为空)。
    """
    p0 = r.get("p0")
    return {
        "r15": _ret(p0, r.get("p15")) if p0 is not None else None,
        "rc": r.get("rc"),
        "t1": r.get("t1"),
        "t5": r.get("t5"),
    }


def attach_returns(conn: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """每行补「之后表现」(W8 第 3 组 · 换尺:未复权收盘 → 前向收益助手):事件价在 ⇒ `after_returns`(那一刻的价为基);
    事件价缺(不在分钟线归档面)⇒ `close_base_returns`(当日收盘为基 · 前向收益表那一行)· `gaps` / `o1_buyable` 原样带上."""
    from src.db.fill_facts import after_returns, close_base_returns

    for r in rows:
        if r.get("p0") is not None:
            fw = after_returns(conn, str(r["code"]), r["d"], r["p0"])
        else:
            fw = close_base_returns(conn, str(r["code"]), r["d"])
        r.update(
            rc=fw.get("rc"),
            t1=fw.get("t1"),
            t5=fw.get("t5"),
            o1_buyable=fw.get("o1_buyable"),
            gaps=fw.get("gaps"),
        )
    return rows


def summarize(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """纯函数:行 ⇒ {days, groups: {组: {n, close_base, r15, rc, t1, t5}}}(n = 事件数 · 各列只算有价的)."""
    by: dict[str, list[dict[str, float | None]]] = defaultdict(list)
    close_base: dict[str, int] = defaultdict(int)
    days: set[Any] = set()
    for r in rows:
        days.add(r.get("d"))
        g = _group(r.get("src"), r.get("act"), r.get("why"))
        by[g].append(_returns(r))
        if r.get("p0") is None:
            close_base[g] += 1
    groups = {
        g: {
            "n": len(v),
            "close_base": close_base.get(g, 0),
            **{k: _stats(x[k] for x in v) for k in ("r15", "rc", "t1", "t5")},
        }
        for g, v in by.items()
    }
    return {"days": sorted(d for d in days if d is not None), "groups": groups}


def reversal_lines(summary: Mapping[str, Any]) -> list[str]:
    """纯函数:反向提示(读数 · 不是闸)—— 卖出腿到价没裁之后跌 · 卖出之后平均上涨 · 买入 N 笔.

    🔴 W8 换尺:买入侧「放过 / 放弃 / 到价超时之后涨了 ⇒ 标红」整段删 —— 「漏」只看第一屏机会账四格(没有按规则算的红标阈值)。
    卖出侧两句一字没动(`tests/**/test_w8_keep_half_pins*.py`)。
    """
    g = summary.get("groups") or {}
    out: list[str] = []
    # DEC-332 §5.2:卖出腿到价没裁(不成交)之后跌 = 止损没走
    ab = (g.get("缺席 / 超时 · 卖出腿到价未裁") or {}).get("t1") or {}
    if ab.get("n") and ab["mean"] is not None and ab["mean"] <= -DESK_SELFCHECK_MISS_PCT:
        out.append(
            f"🔴 **卖出腿到价没裁之后次日平均 {ab['mean']:+.2f}%(n {ab['n']})** —— 场次缺席 / 超时让止损没走:开场写一句怎么不再漏裁"
        )
    sold = (g.get("卖出 / 减仓指令") or g.get("卖出 / 减仓指令 · 成交") or {}).get("t5") or {}
    if sold.get("n") and sold["mean"] is not None and sold["mean"] > 0:
        out.append(
            f"🔴 **卖出 / 减仓之后 5 日平均还涨了 {sold['mean']:+.2f}%(n {sold['n']})** —— 卖早了:开场写一句哪条卖出条款在反向"
        )
    if not (
        (g.get("买入指令") or {}).get("n") or (g.get("买入指令 · 成交") or {}).get("n")
    ) and summary.get("days"):
        out.append(
            "⚠️ 窗内**买入指令 N 笔** —— 对着第一屏机会账四格看:是判断不买(放过 · 带读数)、底线拦,还是没看见?开场写一句"
        )
    return out


def _fmt(s: Mapping[str, Any] | None) -> str:
    if not s or not s.get("n"):
        return "—"
    return f"{s['mean']:+.2f} / {s['median']:+.2f}(n {s['n']})"


_ORDER = (
    "买入指令",
    "买入指令 · 成交",
    "卖出 / 减仓指令",
    "卖出 / 减仓指令 · 成交",
    "用户坚持 · 买入指令",
    "用户坚持 · 卖出 / 减仓指令",
    "缺席 / 超时 · 卖出腿到价未裁",
    "缺席期间的机器事件",
    "放过 · 前排封死买不进",
    "放过 · 不合买法",
    "放过 · 其它",
    "撤回指令 · 买入",
    "撤回指令 · 卖出",
    "快核拒",
    "机器撤回 · 代卖让路",
    "其它指令",
)


def render_lines(summary: Mapping[str, Any], *, head: str | None = None) -> list[str]:
    """纯渲染(`head` 缺 ⇒ 固定页头 · `render_desk_selfcheck` 按纪元窗给 `selfcheck_head`)."""
    days = summary.get("days") or []
    lines = [
        head or DESK_SELFCHECK_HEAD,
        f"- 窗 = 最近 {len(days)} 个有动作的交易日"
        + (f"({days[0]} ~ {days[-1]})" if days else "")
        + " · 基准 = 事件那一分钟的价(没有分钟线的退回当日收盘 · 「收盘基」列计数)· 格式「均 / 中位(n)」涨跌 % · "
        + AFTER_BASIS
        + " · 5 日只算已满 5 个交易日的 · 照做会怎样(不看成交)",
        f"- 🔴 **读法**:买入侧有没有漏 = 看第一屏机会账四格(买了 · 判断不买 · 底线拦 · 没看见),本表不再按规则标红;"
        f"买入侧的行只认 {SCORE_RULER_SINCE} 起(已退役的清单 / 梯队 / 新主线首笔 / 推翻四类不进)· "
        "卖出之后涨 = 卖早了 · 卖出腿到价没裁之后跌 = 止损没走 · 撤回买单之后涨 = 撤错了;按理由类看是哪一类在反向;"
        "**开场答一句「最近哪类动作在反向(引本页数),今天怎么调」**。读数不是闸,机器不改阈值。",
        "",
        "| 动作 · 理由类 | 事件数 | +15 分钟 | 当日收盘 | 次日 | 5 日 | 收盘基 |",
        "|---|---|---|---|---|---|---|",
    ]
    g = summary.get("groups") or {}
    names = [n for n in _ORDER if n in g] + sorted(n for n in g if n not in _ORDER)
    if "买入指令" not in g:
        lines.append("| 买入指令 | 0 | — | — | — | — | — |")
    for name in names:
        s = g[name]
        lines.append(
            f"| {name} | {s['n']} | {_fmt(s.get('r15'))} | {_fmt(s.get('rc'))} | {_fmt(s.get('t1'))} | "
            f"{_fmt(s.get('t5'))} | {s.get('close_base') or 0} |"
        )
    rv = reversal_lines(summary)
    if rv:
        lines += [""] + [f"- {x}" for x in rv]
    lines.append("")
    return lines


# rule:score.data_era
def era_floor(t: date) -> date:
    """自评窗的纪元下沿(DEC-332 ⑤ · 按纪元分段不相加):直接成交期的日子只看直接成交期 · 之前不设下沿."""
    from src.core.exec_era import AUTO_FILL_FIRST_TRADE_DAY, auto_fill_on

    return AUTO_FILL_FIRST_TRADE_DAY if auto_fill_on(t) else date(1900, 1, 1)


# rule:score.data_era
def selfcheck_head(t: date, n_window_days: int | None) -> str:
    """页头(纯函数 · 2026-11-16 R11 #1241 ①):直接成交期按纪元重开窗(DEC-332 ⑤ · 分段不相加)而窗里还不满
    `DESK_SELFCHECK_DAYS` 个交易日 ⇒ 写明「直接成交期第 1 ~ N 个交易日 · 窗口自哪天起」;满了 / 纪元之前 / 读不到天数 ⇒ 固定页头。"""
    floor = era_floor(t)
    if floor.year <= 1900 or n_window_days is None or n_window_days >= DESK_SELFCHECK_DAYS:
        return DESK_SELFCHECK_HEAD
    span = "还没有收盘日" if n_window_days <= 0 else f"第 1 ~ {n_window_days} 个交易日"
    return (
        f"## 🪞 执行官自评 · 直接成交期{span}(主表窗口自 {floor} 起 · 纪元分段不相加 · "
        f"满 {DESK_SELFCHECK_DAYS} 个交易日后按近 {DESK_SELFCHECK_DAYS} 个滚动 · 第一屏 = 当天机会账四格 · 指令 / 放过 / 快核拒 ⇒ 之后表现)"
    )


def _window_days(conn: Any, t: date) -> int | None:
    """主表窗里有几个交易日(与 `_SQL` 的 days 同一口径)· 读失败 ⇒ None(页头退固定写法)."""
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT count(*) AS n FROM (SELECT DISTINCT trade_date FROM daily_quotes WHERE trade_date <= %(t)s "
                "AND trade_date >= %(t)s::date - 30 AND trade_date >= %(era)s ORDER BY 1 DESC LIMIT %(n)s) x",
                {"t": t, "era": era_floor(t), "n": DESK_SELFCHECK_DAYS},
            )
            r = cur.fetchone() or {}
        return int(r.get("n") or 0)
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"desk_selfcheck · 窗口天数读失败(页头用固定写法)· {type(e).__name__}: {e!s:.80}"
        )
        return None


# rule:score.data_era
def fetch_rows(conn: Any, t: date) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL,
            {
                "t": t,
                "n": DESK_SELFCHECK_DAYS,
                "era": era_floor(t),
                "ruler": SCORE_RULER_SINCE,
                "buy": _buy_actions_all(),
                "old": list(RETIRED_BUY_INITIATIVES),
            },
        )
        rows = [dict(r) for r in cur.fetchall()]
    return attach_returns(conn, rows)


def render_desk_selfcheck(conn: Any, t: date) -> list[str]:
    """取数 + 渲染 · 读失败拉红,不静默成「没有记录」· 第一屏 = 第一把尺(全盘复盘 12-03 C-4)+ 机会账(各节各自读失败只少那一节)."""
    out: list[str] = []
    try:
        with conn.transaction():
            out += _ruler_first_screen(conn, t)
    except Exception as e:  # noqa: BLE001 · 第一把尺读失败不反噬整页
        logger.warning(f"desk_selfcheck · 第一把尺读失败 · {type(e).__name__}: {e!s:.120}")
        out += [
            RULER_HEAD,
            f"- 🔴 第一把尺读失败({type(e).__name__})⇒ 没算成(**不是「没有笔」**)· 直查 `trade_ruler_daily`",
            "",
        ]
    try:
        with conn.transaction():
            out += _opportunity_section(conn, t)
    except Exception as e:  # noqa: BLE001 · 机会账读失败不反噬整页
        logger.warning(f"desk_selfcheck · 机会账读失败 · {type(e).__name__}: {e!s:.120}")
        out += [
            OPP_HEAD,
            f"- 🔴 机会账读失败({type(e).__name__})⇒ 第一屏没算成(**不是「没有机会」**)· 直查 `opportunity_ledger_daily`",
            "",
        ]
    try:
        rows = fetch_rows(conn, t)
    except Exception as e:  # noqa: BLE001 · 本页读失败不反噬整包
        logger.warning(f"desk_selfcheck · 读失败 · {type(e).__name__}: {e!s:.120}")
        return [
            *out,
            DESK_SELFCHECK_HEAD,
            f"- 🔴 读失败({type(e).__name__})⇒ 本页没算成(**不是「没有反向」**)"
            "· 直查 `desk_directives` / `desk_pass_ledger` / `desk_arrival_pending`",
            "",
        ]
    head = selfcheck_head(t, _window_days(conn, t))
    if not rows:
        out += [
            head,
            "- 窗内没有指令 / 放过 / 快核拒 / 卖出腿到价没裁 ⇒ 无读数(买入 0 · 放过 0 也是读数:开场答一句为什么)",
            "",
        ]
    else:
        out += render_lines(summarize(rows), head=head)
    for fn in (_latency_section, _follow_section, _entry_class_section, _reading_review_section):
        try:
            with conn.transaction():
                out += fn(conn, t)
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"desk_selfcheck · {fn.__name__} 读失败 · {type(e).__name__}: {e!s:.120}"
            )
            out += [f"- 🔴 {fn.__name__} 没算成({type(e).__name__} · 不是「没有」)", ""]
    return out


# ══ 第一屏 · 第一把尺(全盘复盘 12-03 C-4 · 设计稿第 6 层「作战台怎么用」)══════════════════════════════

RULER_HEAD = (
    "## 🪞 第一把尺 · 最近 N 笔已了结的(每笔按实际成交价 · 未扣费 · 并排它的篮子与中证1000 · 按买入那一刻的主线度档小计 ·"
    " 读完答一句「哪一类在反向、今天怎么调」)"
)
#: 第一屏列几笔(设计稿第 6 层:最近 N 笔已了结的)
RULER_RECENT_N = 10
#: 被放过的主线龙头与前排之后 5 日:列最近几条
FWD5_RECENT_N = 8


def _names(conn: Any, codes: list[str]) -> dict[str, str]:
    if not codes:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT code, name FROM stocks WHERE code = ANY(%s)", (codes,))
        return {str(r["code"]): str(r.get("name") or "") for r in cur.fetchall()}


# rule:score.four_scorecards
def _ruler_first_screen(conn: Any, t: date) -> list[str]:
    """第一屏:最近 N 笔已了结的(赚了多少 · 篮子同期 · 中证1000)· 按主线度档一行一个小计 · 在持的另列 ·
    最近被放过的主线龙头前排之后 5 日怎样(读 `trade_ruler_daily` · `opportunity_ledger_daily.fwd5_*`)."""
    from src.fetch import trade_ruler as tr

    rows = tr.latest_rows(conn, as_of=t)
    closed = tr.recent_closed(conn, RULER_RECENT_N, as_of=t)
    opened = [r for r in rows if r.get("row_kind") == "open"]
    names = _names(conn, sorted({str(r["code"]) for r in [*closed, *opened]}))
    out = [RULER_HEAD]
    if not closed and not opened:
        out += [f"- 纪元 {tr.RULER_ERA_START} 起还没有一笔(或 18:05 作业没跑)⇒ 无读数", ""]
    for r in closed:
        out.append("- " + tr.row_line(r, names.get(str(r["code"]))))
    if opened:
        out.append("- 在持(截到最近一晚收盘):")
        out += ["　· " + tr.row_line(r, names.get(str(r["code"]))) for r in opened]
    # 🔴 评审建议 8(12-03):小计只喂已了结的笔(实现收益)· 在持的浮盈不混进同一个均值(上面「在持」另列)
    subs = tr.subtotals([r for r in rows if r.get("row_kind") == "closed"], "tier_at_buy")
    if subs:
        out.append(
            "- 按买入那一刻的主线度档(只算已了结的笔 · 在持浮盈不进 · 机器读数 · 不是开关):"
            + ";".join(tr.subtotal_line(x, "档") for x in subs)
        )
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT trade_date, code, line_key, role, moment_price, fwd5_stock_pct, fwd5_basket_pct, fwd5 "
            "FROM opportunity_ledger_daily WHERE desk_outcome = 'passed' AND role = ANY(%s) AND fwd5 IS NOT NULL "
            "AND NOT (fwd5 ? 'skip') AND trade_date <= %s ORDER BY trade_date DESC, code LIMIT %s",
            (["leader", "front"], t, FWD5_RECENT_N),
        )
        fw = [dict(r) for r in cur.fetchall()]
    if fw:
        fn = _names(conn, sorted({str(r["code"]) for r in fw}))
        out.append(
            "- 最近被放过的主线龙头 / 前排之后 5 日(放过那一刻的价起 · 篮子 = 放过那一拍对象成员等权):"
        )
        for r in fw:
            sp = r.get("fwd5_stock_pct")
            bp = r.get("fwd5_basket_pct")
            out.append(
                f"　· {r['trade_date']} {r['code']} {fn.get(str(r['code']), '')}({r['role']} · {r['line_key']}):"
                f"票 {'—' if sp is None else f'{float(sp):+.2f}%'} · 篮子 {'—' if bp is None else f'{float(bp):+.2f}%'}"
            )
    else:
        out.append(
            "- 最近被放过的主线龙头 / 前排之后 5 日:还没有到期的(放过后第 5 个交易日 20:40 补)"
        )
    out += [
        "- 读法:只念读数、不出「该不该」;样本 < N 笔的小计不下结论;🔴 不再拿「当天封没封」评自己今天买得对不对(那一格降为读数)。",
        "",
    ]
    return out


# ══ 第一屏 · 当天机会账(W3 表 · 设计稿 §14.6 H1 · 「漏」的新尺)══════════════════════════════════════

OPP_HEAD = "## 🧭 当天机会账(当天最强的线 × 线内前排 × 买得到的时刻 · 执行官四格 · 四条朴素基线 · 未扣费,是上界)"


def _pfmt(s: Mapping[str, Any] | None) -> str:
    if not s or not s.get("n"):
        return "—"
    return f"{s['mean']:+.2f} / {s['median']:+.2f}(n {s['n']})"


def render_opportunity(day: date | None, t: date, summ: Mapping[str, Any] | None) -> list[str]:
    """纯渲染:机会账一天的四格 + 四条基线(`weekly_readings.opportunity_summary` 的返回)· 空 ⇒ 如实写还没出."""
    if summ is None or not summ.get("rows_n"):
        return [
            OPP_HEAD,
            f"- 今天机会账还没出({t} · 收盘后 15:10 才建 · 20:40 补之后表现)· 窗内也没有更早的一天 ⇒ 第一屏无读数(不是「没有机会」)",
            "",
        ]
    label = f"{day}" + (
        "" if day == t else f"(今天 {t} 的机会账还没出 · 15:10 收盘后才建 ⇒ 这是最近一天)"
    )
    lines = [
        OPP_HEAD,
        f"- 机会账日 = {label} · 线 {summ['lines_n']} 条 · 行 {summ['rows_n']} · 之后表现 = 那一刻的价 → 当日收盘 / 次日开盘 / 次日收盘 / 第 3 日收盘"
        "(只经前向收益助手 · 百分数 · 格式「均 / 中位(n)」· 买不到的时刻不算收益)· "
        + str(summ.get("note") or ""),
        "",
        "| 执行官那一栏 | 票数 | 买得到的时刻 | 全天买不到 | 当日收盘 | 次日开盘 | 次日收盘 | 第 3 日 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for oc, c in (summ.get("cells") or {}).items():
        lines.append(
            f"| {c['label']} | {c['stocks_n']} | {c['moments_n']} | {c['none_n']} | {_pfmt(c.get('rc'))} | "
            f"{_pfmt(c.get('o1'))} | {_pfmt(c.get('t1'))} | {_pfmt(c.get('t3'))} |"
        )
        if oc == "blocked" and c.get("floor_keys"):
            lines.append(
                "| ↳ 拦它的底线 | "
                + " · ".join(f"{k} {n}" for k, n in sorted(c["floor_keys"].items()))
                + " | | | | | | |"
            )
    lp = summ.get("line_passed") or {}
    if lp.get("lines_n"):
        lines.append(
            f"- 线级放过(那一行没点任何票 · 按线计 · 不算到成员头上 · 不进上表):{lp['lines_n']} 条线 · {lp.get('passes_n')} 行"
        )
    # 🔴 DEC-341 派工单 E2:上表只数第 ① 类(最强对象 × 前排 · 旧口径同一个数)· 名单七类各几只另一行(不混着按行数)
    bc = summ.get("by_class") or {}
    if bc:
        from src.fetch.opportunity_ledger_classes import SOURCE_CLASS_ZH

        lines.append(
            "- 名单七类(按票 · 一只票一天一个答案):"
            + " · ".join(
                f"{SOURCE_CLASS_ZH.get(k, k)} {v['stocks_n']} 只(买了 {v['bought_n']} · 被拦 {v['blocked_n']} · "
                f"放过 {v['passed_n']} · 没看见 {v['unseen_n']}"
                + (f" · 无人值守 {v['unattended_n']}" if v.get("unattended_n") else "")
                + ")"
                for k, v in bc.items()
            )
        )
    lines += [
        "",
        "| 朴素基线 | 线数 | 适用 | 当日收盘 | 次日开盘 | 次日收盘 | 第 3 日 |",
        "|---|---|---|---|---|---|---|",
    ]
    for b in (summ.get("baselines") or {}).values():
        lines.append(
            f"| {b['label']} | {b['lines_n']} | {b['applicable_n']} | {_pfmt(b.get('rc'))} | {_pfmt(b.get('o1'))} | "
            f"{_pfmt(b.get('t1'))} | {_pfmt(b.get('t3'))} |"
        )
    lines += [
        "- 读法:只念读数,不出「该不该」;「没看见」= 那一场执行官在场而没答(多 = 叫醒面没盖住)· 「无人值守」= 那一场执行官不在场"
        "(不是叫醒面的事 · 全盘复盘 12-03 C-2)· 「判断不买」那一格之后涨 = 看放过时引的读数(下面「读数复核」);"
        "🔴 名单按收盘后口径选(最强的线 · 前排),读它时不能当成盘中可知。",
        "",
    ]
    return lines


def _opportunity_section(conn: Any, t: date) -> list[str]:
    from src.db.weekly_readings import load_opportunity, opportunity_summary

    rows, bases = load_opportunity(conn, t - timedelta(days=14), t)
    if not rows and not bases:
        return render_opportunity(None, t, None)
    day = max(r["trade_date"] for r in [*rows, *bases])
    summ = opportunity_summary(
        [r for r in rows if r["trade_date"] == day], [b for b in bases if b["trade_date"] == day]
    )
    return render_opportunity(day, t, summ)


# ══ 时延(叫醒事件 → 执行官第一个动作 · 分上午 / 下午 · 按要不要答分)══════════════════════════════════════

#: 事件之后多少分钟内的动作才算「对这条事件的反应」
LATENCY_WINDOW_MIN = 60

#: 现行叫醒事件(W2b 事件表):带 `analysis_layer.wake` 的行 · 写方五个 · 事件名 = `wake.event`
_SQL_LAT_EVENTS = """
SELECT id, task_id, date AS d, COALESCE(stock_codes ->> 0, analysis_layer -> 'wake' -> 'object' ->> 'key') AS code,
       created_at AS ts, analysis_layer -> 'wake' ->> 'event' AS event, analysis_layer -> 'wake' ->> 'answer' AS answer_written
  FROM intraday_analysis
 WHERE task_id = ANY(%(tasks)s)
   AND category = 'anomaly' AND analysis_layer ? 'wake'
   AND date IN (SELECT DISTINCT trade_date FROM daily_quotes WHERE trade_date <= %(t)s
                AND trade_date >= %(t)s::date - 30 ORDER BY 1 DESC LIMIT %(n)s)
"""
_SQL_LAT_ACTIONS = """
SELECT trade_date AS d, code, created_at AS ts, NULL::text AS ref FROM desk_directives WHERE trade_date >= %(lo)s
UNION ALL
SELECT trade_date, c.code, created_at, event_ref FROM desk_pass_ledger
  LEFT JOIN LATERAL unnest(CASE WHEN cardinality(codes) > 0 THEN codes ELSE ARRAY[NULL::text] END) AS c(code) ON TRUE
 WHERE trade_date >= %(lo)s AND task_id <> 'line_pulse'
UNION ALL
SELECT trade_date, code, verdict_at, NULL FROM desk_arrival_pending WHERE trade_date >= %(lo)s AND verdict_at IS NOT NULL
"""


def _bj_ts(ts: Any) -> Any:
    """时刻统一成北京时区(纯函数):无时区 ⇒ 当北京墙钟(`intraday_analysis.created_at` 的写法)· 有时区 ⇒ 换算到北京."""
    if not isinstance(ts, datetime):
        return ts
    return ts.replace(tzinfo=_BJ) if ts.tzinfo is None else ts.astimezone(_BJ)


def latency_stats(
    events: list[dict[str, Any]],
    actions: list[dict[str, Any]],
    *,
    window_min: int = LATENCY_WINDOW_MIN,
) -> dict[str, dict[str, Any]]:
    """纯函数:每条事件 → 事件之后 `window_min` 分钟内执行官的第一个动作(指令 / 放过 / 到价裁定)的分钟数 ·
    按上午(< 12:00)/ 下午分 · 返 {am/pm: {n_events, n_answered, median_min, p90_min}}.

    对得上 = 同票同日的动作,或(事件带 `ref` 时)放过账按事件号对回这条事件的动作(线事件没有票也对得上)。
    🔴 2026-11-16 R11(#1219 ①):事件时刻来自 `intraday_analysis.created_at`(**不带时区的北京墙钟**)、动作时刻来自 timestamptz 列
    ⇒ 先统一成北京时区再比(`_bj_ts`)。"""
    by: dict[tuple[Any, str], list[Any]] = defaultdict(list)
    by_ref: dict[str, list[Any]] = defaultdict(list)
    for a in actions:
        if a.get("ts") is None:
            continue
        if a.get("code") is not None:
            by[(a["d"], str(a["code"]))].append(_bj_ts(a["ts"]))
        if a.get("ref"):
            by_ref[str(a["ref"])].append(_bj_ts(a["ts"]))
    for v in (*by.values(), *by_ref.values()):
        v.sort()
    out: dict[str, dict[str, Any]] = {}
    evts = [{**e, "ts": _bj_ts(e["ts"])} for e in events if e.get("ts") is not None]
    for half in ("am", "pm"):
        evs = [e for e in evts if (e["ts"].hour < 12) == (half == "am")]
        lats: list[float] = []
        for e in evs:
            cands = list(by.get((e["d"], str(e.get("code"))), [])) if e.get("code") else []
            if e.get("ref"):
                cands += by_ref.get(str(e["ref"]), [])
            nxt = min((x for x in cands if x >= e["ts"]), default=None)
            if nxt is not None:
                m = (nxt - e["ts"]).total_seconds() / 60.0
                if m <= window_min:
                    lats.append(m)
        lats.sort()
        out[half] = {
            "n_events": len(evs),
            "n_answered": len(lats),
            "median_min": round(statistics.median(lats), 1) if lats else None,
            "p90_min": round(lats[int(0.9 * (len(lats) - 1))], 1) if lats else None,
        }
    return out


def _latency_section(conn: Any, t: date) -> list[str]:
    from src.fetch.line_pulse import (
        ANSWER_READ,
        ANSWERS,
        MUST_ANSWER_TASKS,
        answer_of,
        event_ref_of,
        is_listed,
    )

    with conn.cursor(row_factory=dict_row) as cur:
        # 包 B2 第二段:叫醒事件的写方以叫醒面那一份任务名单为准(定点叫醒 `desk_wake` · 登记条件 `desk_conditions` 原先漏读)
        cur.execute(
            _SQL_LAT_EVENTS, {"t": t, "n": DESK_SELFCHECK_DAYS, "tasks": list(MUST_ANSWER_TASKS)}
        )
        events = [dict(r) for r in cur.fetchall()]
        lo = min((e["d"] for e in events), default=t)
        cur.execute(_SQL_LAT_ACTIONS, {"lo": lo})
        actions = [dict(r) for r in cur.fetchall()]
    for e in events:
        ev = str(e.get("event") or "")
        e["ref"] = event_ref_of(str(e["task_id"]), int(e["id"]), ev)
        # 答法以写方写在 wake 块里的为准(条件必答按当时的范围标定 · 不带范围重算会把买得到的买点算成「进定时一页」)·
        # 名单外的事件名一律算必读(与事件流同一个认法)
        w = str(e.get("answer_written") or "")
        e["answer"] = ANSWER_READ if not is_listed(ev) else (w if w in ANSWERS else answer_of(ev))
    head = "### 时延(叫醒事件 → 执行官第一个动作 · 指令 / 放过 / 到价裁定 · 同票同日或放过账按事件号对回)"
    if not events:
        return [head, "- 窗内没有叫醒事件(带 wake 块的事件行 · W2b 起)⇒ 无读数", ""]

    def _one(name: str, s: dict[str, Any]) -> str:
        if not s["n_events"]:
            return f"{name} 无事件"
        return (
            f"{name} 事件 {s['n_events']} · {LATENCY_WINDOW_MIN} 分钟内有动作 {s['n_answered']}"
            + (
                f" · 中位 {s['median_min']} 分钟 · p90 {s['p90_min']} 分钟"
                if s["median_min"] is not None
                else ""
            )
        )

    st = latency_stats(events, actions)
    lines = [
        head,
        f"- 全部:{_one('上午', st['am'])} ∣ {_one('下午', st['pm'])} —— 下午明显慢 / 无动作占比高 = 下午场在场但没读事件流",
    ]
    for ans in ANSWERS:  # 五种答法逐一出行(「进定时一页」原先不在 ⇒ 降级的那几类事件整行消失)
        sub = [e for e in events if e.get("answer") == ans]
        if sub:
            s2 = latency_stats(sub, actions)
            lines.append(f"- {ans}:{_one('上午', s2['am'])} ∣ {_one('下午', s2['pm'])}")
    lines.append("")
    return lines


# ══ 设计稿 §G · 成交 vs 指令(区间内成交 = 照做不记偏离 · 区间外按最近一端 · 单价指令按指令价)═══════════════════

#: 窗内指令(成交价不在这里取 · 一律经成交正口 `src/db/fill_facts.fill_facts` · W8 第 2 组)
_SQL_FOLLOW = """
WITH days AS (
  SELECT DISTINCT trade_date AS d FROM daily_quotes WHERE trade_date <= %(t)s AND trade_date >= %(t)s::date - 30
   ORDER BY 1 DESC LIMIT %(n)s
)
SELECT dd.trade_date AS d, dd.code, dd.action, dd.price_trace, dd.decision_id::text AS did,
       dd.quick_check -> 'facts' ->> 'ref_price' AS ref
  FROM desk_directives dd
 WHERE dd.trade_date IN (SELECT d FROM days)
"""


def follow_rows(conn: Any, t: date) -> list[dict[str, Any]]:
    """窗内有成交的指令一行一笔(`fill` = 成交正口的价 · 没成交的不出行)."""
    from src.db.fill_facts import fill_facts, price_of

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_FOLLOW, {"t": t, "n": DESK_SELFCHECK_DAYS})
        rows = [dict(r) for r in cur.fetchall()]
    facts = fill_facts(conn, [r["did"] for r in rows])
    out = []
    for r in rows:
        px = price_of(facts, r["did"])
        if px is not None:
            out.append({**r, "fill": px})
    return out


def follow_stats(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """纯函数(设计稿 §G 段 C 照做打分):每笔指令成交 → 偏离 %(`desk_act.range_follow_deviation`)·
    区间指令:区间内 = 照做(0)· 区间外按最近一端;单价指令:买高于 / 卖低于指令价才算偏离(更好的价不算)。"""
    from src.db.desk_act import directive_range, range_follow_deviation

    out: dict[str, Any] = {
        "range_n": 0,
        "range_in": 0,
        "range_dev": [],
        "single_n": 0,
        "single_worse": [],
    }
    for r in rows:
        try:
            fill = float(r["fill"])
        except (TypeError, ValueError, KeyError):
            continue
        side = "buy" if str(r.get("action")) in _BUY_ACTIONS else "sell"
        rng = directive_range(r.get("price_trace"))
        if rng is not None:
            out["range_n"] += 1
            dev = range_follow_deviation(side, fill, rng)
            if dev == 0.0:
                out["range_in"] += 1
            elif dev is not None:
                out["range_dev"].append(dev)
            continue
        dev = range_follow_deviation(side, fill, None, _ret_ref(r.get("ref")))
        if dev is None:
            continue
        out["single_n"] += 1
        if (side == "buy" and dev > 0.05) or (side == "sell" and dev < -0.05):
            out["single_worse"].append(dev)
    return out


def _ret_ref(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x > 0 else None


def _follow_section(conn: Any, t: date) -> list[str]:
    st = follow_stats(follow_rows(conn, t))
    head = "### 成交 vs 指令(段 C 照做口径 · 区间内成交 = 照做不记偏离 · 区间外按最近一端 · 单价指令只记更差的那一边)"
    if not st["range_n"] and not st["single_n"]:
        return [head, "- 窗内没有带成交价的指令成交回报", ""]
    rd = st["range_dev"]
    sw = st["single_worse"]
    return [
        head,
        f"- 区间指令 {st['range_n']} 笔 · 区间内 {st['range_in']} · 区间外 {len(rd)}"
        + (f"(最近一端偏离均 {statistics.fmean(rd):+.2f}%)" if rd else "")
        + f" ∣ 单价指令 {st['single_n']} 笔 · 劣于指令价 {len(sw)}"
        + (f"(均 {statistics.fmean(sw):+.2f}%)" if sw else ""),
        "",
    ]


# ══ 按入场类别分开记分(W8 第 4 组 · 指令账 `price_trace.entry_class` · 十五类 + 三种入口)══════════════════════════

#: 没带入场类别的买入成交归哪组(加仓 / 换仓买腿 / 恐慌腿 / 用户坚持 · 它们不走五行)
NO_CLASS = "(没带入场类别)"
USER = "用户坚持"

#: 换尺日起的买入成交(机器记 · 人工回报)· 成交价经成交正口 · 入场类别只认指令账留痕(不回落到夜里剧本)
_SQL_ENTRY_FILLS = """
SELECT dd.trade_date AS d, dd.code, dd.decision_id::text AS did, dd.filled_at, dd.basis_kind, dd.initiative_kind,
       dd.price_trace ->> 'entry_class' AS entry_class,
       EXISTS (SELECT 1 FROM limit_list_daily l
                WHERE l.code = dd.code AND l.limit_status = 'U'
                  AND l.trade_date = (SELECT max(q.trade_date) FROM daily_quotes q
                                       WHERE q.code = dd.code AND q.trade_date < dd.trade_date)) AS prev_limit_up
  FROM desk_directives dd
 WHERE dd.fill_status = 'filled' AND dd.action = ANY(%(buy)s)
   AND dd.trade_date BETWEEN %(lo)s AND %(hi)s AND dd.trade_date >= %(ruler)s
   AND COALESCE(dd.initiative_kind, '') <> ALL(%(old)s)
"""


def entry_group(row: Mapping[str, Any]) -> tuple[str, str]:
    """一笔买入成交 → (入场类别, 入口)(纯函数):用户坚持 > 闭集里的入场类别 > 没带类别."""
    from src.db.fill_facts import ENTRY_DOOR_CN, ENTRY_DOOR_OF

    if str(row.get("basis_kind") or "") == "user_insist":
        return USER, USER
    ec = str(row.get("entry_class") or "")
    if ec in ENTRY_DOOR_OF:
        return ec, ENTRY_DOOR_CN[ENTRY_DOOR_OF[ec]]
    return NO_CLASS, NO_CLASS


def entry_point_stats(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """纯函数:入场类别 · 三种入口 × 前一日涨停 ⇒ {classes: {类: {n, door, rc, t1, t5}}, doors: {入口: {...}}, no_class_n}.

    行上 `rc` / `t1` / `t5` 是预先经前向收益助手算好的百分数(成交价为基 · `fetch_entry_rows`)。"""
    by_c: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    by_d: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    door_of: dict[str, str] = {}
    for r in rows:
        ec, door = entry_group(r)
        door_of[ec] = door
        lu = "前一日涨停" if r.get("prev_limit_up") else "前一日未涨停"
        by_c[ec].append(r)
        by_c[f"{ec} · {lu}"].append(r)
        door_of[f"{ec} · {lu}"] = door
        by_d[door].append(r)

    def _cell(rs: list[Mapping[str, Any]]) -> dict[str, Any]:
        return {"n": len(rs), **{k: _stats(x.get(k) for x in rs) for k in ("rc", "t1", "t5")}}

    return {
        "classes": {k: {**_cell(v), "door": door_of.get(k)} for k, v in by_c.items()},
        "doors": {k: _cell(v) for k, v in by_d.items()},
        "no_class_n": len(by_c.get(NO_CLASS, [])),
    }


def fetch_entry_rows(conn: Any, lo: date, hi: date) -> list[dict[str, Any]]:
    """换尺日起的买入成交 · 成交价经成交正口 · 之后表现经前向收益助手(成交价为基)."""
    from src.db.fill_facts import after_returns, fill_facts

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_ENTRY_FILLS,
            {
                "lo": lo,
                "hi": hi,
                "ruler": SCORE_RULER_SINCE,
                "old": list(RETIRED_BUY_INITIATIVES),
                "buy": _buy_actions_all(),
            },
        )
        rows = [dict(r) for r in cur.fetchall()]
    facts = fill_facts(conn, [r["did"] for r in rows])
    for r in rows:
        px = (facts.get(r["did"]) or {}).get("price")
        r["px"] = px
        fw = after_returns(conn, str(r["code"]), r["d"], px)
        r.update(rc=fw["rc"], t1=fw["t1"], t5=fw["t5"], gaps=fw["gaps"])
    return rows


def _entry_class_section(conn: Any, t: date) -> list[str]:
    """执行官自评页一节:按入场类别分开记分(读数不是闸)."""
    from src.db.fill_facts import ENTRY_DOOR_CN

    lo = max(SCORE_RULER_SINCE, t - timedelta(days=30))
    st = entry_point_stats(fetch_entry_rows(conn, lo, t))
    head = (
        "### 按入场类别分开记分(买入成交 · 成交价为基 · 当日收盘 / 次日 / 5 日 · 与「前一日是否涨停」交叉 · "
        f"{SCORE_RULER_SINCE} 起 · 读数不是闸)"
    )
    c = st["classes"]
    if not c:
        return [head, f"- 窗内没有买入成交({SCORE_RULER_SINCE} 起 · 停产的清单 / 梯队类不进)", ""]
    lines = [head, "", "| 入口 | 笔数 | 当日收盘 | 次日 | 5 日 |", "|---|---|---|---|---|"]
    for door in (*ENTRY_DOOR_CN.values(), USER, NO_CLASS):
        s_ = st["doors"].get(door)
        if s_:
            lines.append(
                f"| {door} | {s_['n']} | {_fmt(s_.get('rc'))} | {_fmt(s_.get('t1'))} | {_fmt(s_.get('t5'))} |"
            )
    lines += ["", "| 入场类别 · 入口 | 笔数 | 当日收盘 | 次日 | 5 日 |", "|---|---|---|---|---|"]
    for k in sorted(c, key=lambda x: (str(c[x].get("door")), x)):
        s_ = c[k]
        lines.append(
            f"| {k} · {s_.get('door')} | {s_['n']} | {_fmt(s_.get('rc'))} | {_fmt(s_.get('t1'))} | {_fmt(s_.get('t5'))} |"
        )
    lines.append(
        f"- 没带入场类别(加仓 / 换仓买腿 / 恐慌腿 · 它们不走五行):{st['no_class_n']} 笔 · 用户坚持单列"
    )
    lines.append("")
    return lines


# ══ 执行官读数复核(设计稿 §14.6 H3 · 逐面列 · 不算胜率)═══════════════════════════════════════════════════

#: 最多列几条(读数按全部行算 · 只截展示)
REVIEW_ROWS_CAP = 30
STANCE_CN = {"support": "支持面", "against": "反对面", None: "没写立场"}

_SQL_REVIEW_DIRECTIVES = """
SELECT dd.trade_date AS d, dd.code, dd.action, dd.decision_id::text AS did, dd.created_at AS ts,
       dd.price_trace -> 'cited' AS cited, dd.price_trace ->> 'entry_class' AS entry_class
  FROM desk_directives dd
 WHERE dd.trade_date BETWEEN %(lo)s AND %(hi)s AND jsonb_typeof(dd.price_trace -> 'cited') = 'array'
 ORDER BY dd.created_at DESC
"""
_SQL_REVIEW_REJECTS = """
SELECT r.id AS rid, r.trade_date AS d, r.code, r.action, r.created_at AS ts, r.facts -> 'cited' AS cited
  FROM desk_quick_check_rejections r
 WHERE r.trade_date BETWEEN %(lo)s AND %(hi)s AND jsonb_typeof(r.facts -> 'cited') = 'array'
   AND EXISTS (SELECT 1 FROM jsonb_array_elements(CASE WHEN jsonb_typeof(r.reasons) = 'array' THEN r.reasons
                                                       ELSE '[]'::jsonb END) x
                WHERE x ->> 'key' = ANY(%(mis)s))
 ORDER BY r.created_at DESC
"""
_SQL_REVIEW_PASSES = """
SELECT p.id AS rid, p.trade_date AS d, p.codes, p.line_key, p.event_ref, p.created_at AS ts, p.readings
  FROM desk_pass_ledger p
 WHERE p.trade_date BETWEEN %(lo)s AND %(hi)s AND jsonb_typeof(p.readings) = 'array'
   -- 🔴 全盘复盘 12-03 C-4(#1392 ④):WHERE 里各条件的求值次序不保证 ⇒ 对象形状的 readings(11-13 ~ 11-23 · 11-26 / 27 共 122 行)
   --    先被 jsonb_array_length 碰到就报 InvalidParameterValue、整节没算成 ⇒ 包进 CASE
   AND (CASE WHEN jsonb_typeof(p.readings) = 'array' THEN jsonb_array_length(p.readings) ELSE 0 END) > 0
 ORDER BY p.created_at DESC
"""


def _faces(items: Any, *, checked: bool) -> dict[str, list[str]]:
    """纯函数:读数列表 ⇒ {面: [一句]}(`checked` = 带写口核对结果:引的值 · 事实 · 对上没有)."""
    out: dict[str, list[str]] = defaultdict(list)
    for x in items if isinstance(items, list) else []:
        if not isinstance(x, Mapping) or not x.get("key"):
            continue
        st = x.get("stance") if x.get("stance") in ("support", "against") else None
        if checked:
            ok = x.get("ok")
            mark = "✓ 对上事实" if ok is True else ("✗ 与事实不符" if ok is False else "? 没核")
            truth = x.get("truth")
            out[STANCE_CN[st]].append(
                f"{x['key']} 引 {x.get('cited')} / 事实 {truth if truth is not None else '缺'} {mark}"
            )
        else:
            out[STANCE_CN[st]].append(f"{x['key']} = {x.get('v')}")
    return dict(out)


def review_key(kind: str, r: Mapping[str, Any]) -> tuple[str, str]:
    """读数复核一行的身份(纯函数 · W8 回修 H1):指令 = 决策号 `did` · 所引不符的拒单 / 放过 = 各自表的行号 `rid`.

    原按 (类, 日, 码) 做键 ⇒ 同票同日的买与加、买与卖、两条放过互相覆盖、都印成同一条的基价。行上没带身份(纯数据调用)
    ⇒ 退到 (日, 码, 时刻) —— 仍不把同票同日不同时刻的两条并成一条。
    """
    ident = r.get("did") if kind == "directive" else r.get("rid")
    if ident is None:
        code = r.get("code") or next(iter(r.get("codes") or []), "")
        ident = f"{r.get('d')}|{code}|{r.get('ts')}"
    return kind, str(ident)


def review_lines(
    directives: Sequence[Mapping[str, Any]],
    rejects: Sequence[Mapping[str, Any]],
    passes: Sequence[Mapping[str, Any]],
    after: Mapping[tuple[str, str], Mapping[str, Any]],
) -> list[str]:
    """纯函数:逐条列 —— 指令(写口核对结果)· 因所引不符被拒的单(真值)· 放过(带的读数)· 各自之后表现(次日收盘方向 · 只念不算比率).

    `after[review_key(类, 行)]` = {t1, t5}(百分数 · 没有 ⇒ 空 · 键 = 这一行自己的身份,同票同日几条各算各的基价)。
    「这一面应验了没有」按次日收盘方向标:买入指令 / 放过的支持面 = 之后涨,反对面 = 之后跌;只对单条标,不汇总成胜率(DEC-272)。
    """

    def _aft(kind: str, r: Mapping[str, Any]) -> str:
        a = after.get(review_key(kind, r)) or {}
        t1 = a.get("t1")
        if t1 is None:
            return "之后:还没有 / 算不了"
        word = "涨" if t1 > 0 else ("跌" if t1 < 0 else "平")
        t5 = a.get("t5")
        return f"之后:次日 {t1:+.2f}%({word})" + (f" · 5 日 {t5:+.2f}%" if t5 is not None else "")

    def _verdicts(faces: dict[str, list[str]], t1: Any, *, buy_side: bool) -> str:
        if t1 is None or not buy_side:
            return ""
        up = t1 > 0
        parts = []
        if faces.get("支持面"):
            parts.append("支持面" + ("应验" if up else "没应验"))
        if faces.get("反对面"):
            parts.append("反对面" + ("没应验" if up else "应验"))
        return (" · " + " / ".join(parts)) if parts else ""

    out: list[str] = []
    for r in directives:
        f = _faces(r.get("cited"), checked=True)
        t1 = (after.get(review_key("directive", r)) or {}).get("t1")
        out.append(
            f"- 指令 {r['d']} {r['code']} {r.get('action')}"
            + (f" · {r['entry_class']}" if r.get("entry_class") else "")
            + " · "
            + " ∣ ".join(f"{k}:{';'.join(v)}" for k, v in f.items())
            + f" · {_aft('directive', r)}"
            + _verdicts(f, t1, buy_side=str(r.get("action")) in _BUY_ACTIONS)
        )
    for r in rejects:
        f = _faces(r.get("cited"), checked=True)
        out.append(
            f"- 所引不符被拒 {r['d']} {r['code']} {r.get('action')} · "
            + " ∣ ".join(f"{k}:{';'.join(v)}" for k, v in f.items())
            + f" · {_aft('reject', r)}"
        )
    for r in passes:
        f = _faces(r.get("readings"), checked=False)
        codes = [str(c) for c in (r.get("codes") or [])]
        obj = " / ".join(codes) or str(r.get("line_key") or r.get("event_ref") or "—")
        first = codes[0] if codes else ""
        t1 = (after.get(review_key("pass", r)) or {}).get("t1") if first else None
        # 放过 = 此刻不买:支持面(买的理由)应验 = 之后涨(放过放早了)· 反对面(不买的理由)应验 = 之后跌
        out.append(
            f"- 放过 {r['d']} {obj} · "
            + " ∣ ".join(f"{k}:{';'.join(v)}" for k, v in f.items())
            + (f" · {_aft('pass', r)}" if first else " · 之后:线级放过 · 看机会账")
            + _verdicts(f, t1, buy_side=bool(first))
        )
    return out


def _reading_review_section(conn: Any, t: date) -> list[str]:
    from src.db.fill_facts import after_returns, fill_facts, price_of
    from src.db.weekly_readings import bar_close_at
    from src.fetch.reading_usage import MISMATCH_KEYS

    lo = max(SCORE_RULER_SINCE, t - timedelta(days=14))
    p = {"lo": lo, "hi": t, "mis": sorted(MISMATCH_KEYS)}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_REVIEW_DIRECTIVES, p)
        dirs = [dict(r) for r in cur.fetchall()]
        cur.execute(_SQL_REVIEW_REJECTS, p)
        rejs = [dict(r) for r in cur.fetchall()]
        cur.execute(_SQL_REVIEW_PASSES, p)
        passes = [dict(r) for r in cur.fetchall()]
    head = (
        "### 执行官读数复核(他引的读数逐面列 · 支持面 / 反对面 · 引的值对不对事实 · 之后表现 · 不算胜率 · "
        f"{lo} 起 · 设计稿 §14.6 H3)"
    )
    if not (dirs or rejs or passes):
        return [head, "- 窗内没有带所引读数的指令 / 所引不符的拒单 / 带读数的放过 ⇒ 还没有记录", ""]
    facts = fill_facts(conn, [r["did"] for r in dirs])
    # 键 = 这一行自己的身份(指令决策号 · 拒单 / 放过行号 · W8 回修 H1):同票同日几条各取各的基价(成交价 / 自己那一分钟的价)
    after: dict[tuple[str, str], dict[str, Any]] = {}
    with conn.cursor(row_factory=dict_row) as cur:
        for kind, rs in (("directive", dirs), ("reject", rejs), ("pass", passes)):
            for r in rs[:REVIEW_ROWS_CAP]:
                code = str(r.get("code") or (r.get("codes") or [""])[0] or "")
                if not code:
                    continue
                px = price_of(facts, r.get("did")) if kind == "directive" else None
                if px is None:
                    ts = r.get("ts")
                    hm = _bj_ts(ts).time() if isinstance(ts, datetime) else None
                    px = bar_close_at(cur, code, r["d"], hm, open_fallback=True)
                after[review_key(kind, r)] = after_returns(conn, code, r["d"], px)
    n_all = len(dirs) + len(rejs) + len(passes)
    lines = [
        head,
        f"- 共 {n_all} 条(指令 {len(dirs)} · 所引不符被拒 {len(rejs)} · 放过 {len(passes)})· 每类只列最近 {REVIEW_ROWS_CAP} 条"
        " · 「应验」按次日收盘方向逐条标(买入 / 放过:支持面应验 = 之后涨 · 反对面应验 = 之后跌)· 只念读数,不汇总成比率",
    ]
    lines += review_lines(
        dirs[:REVIEW_ROWS_CAP], rejs[:REVIEW_ROWS_CAP], passes[:REVIEW_ROWS_CAP], after
    )
    lines.append("")
    return lines


__all__ = [
    "DESK_SELFCHECK_DAYS",
    "DESK_SELFCHECK_HEAD",
    "DESK_SELFCHECK_MISS_PCT",
    "LATENCY_WINDOW_MIN",
    "MACHINE_WITHDRAW_AUTO_SELL",
    "NO_CLASS",
    "OPP_HEAD",
    "attach_returns",
    "entry_group",
    "entry_point_stats",
    "era_floor",
    "fetch_entry_rows",
    "fetch_rows",
    "follow_rows",
    "follow_stats",
    "latency_stats",
    "pass_class",
    "render_desk_selfcheck",
    "render_lines",
    "render_opportunity",
    "reversal_lines",
    "review_key",
    "review_lines",
    "selfcheck_head",
    "summarize",
]
