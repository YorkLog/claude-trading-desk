"""三段账写方 + 「入场类别 × 环境档」分桶(DEC-283 D7 · 2026-10-12 · 第二档 `pending_work #886` · 0-LLM · 不排程).

🔴 W8 第 7 组(重大修复 · DEC-338 · 2026-11-23):夜里不再出买单 ⇒「夜里清单照做」那一段(人群 = 作战清单买区的日线回填)删,
写方不再落 `night_plan` 行、读口不再出它的历史读数(`SECTIONS` 只剩指令段与成交段);买入侧的战法桶从「回连当晚清单项的剧本战法」
改成指令账 `price_trace.entry_class`(十五类 · `opportunity_ledger.ENTRY_CLASSES`);持仓 / 卖出侧的桶照旧(卖出回连本账最近一笔同码
买入成交的桶 · 没有 ⇒ `holding`)。tN 见 close_trigger ④ / ④a(换尺日起三段行只经前向收益助手 · W8 第 3 组)。
下面是 D7 原文(夜里那段的描述只作历史)。

用户2026-10-11 拍板 D7:「**从上线那天起按『战法 × 环境档』记账**,不拿旧系统的数;周会念三段账
(夜里清单照做会怎样 / 盘中指令照做会怎样 / 实际成交)」。本模块是三段账的**唯一写方**,挂在 19:10
`close_trigger._backfill_with_conn` 的 ③c(④ tN 回填之前 · 自带 savepoint · 失败只回滚自己);读口 =
MCP `query_three_section_ledger`(ledger-read)。**不建表、不改约束**:`playbook_outcomes.decision_id` /
`section` 两列、`section` 三值 CHECK、`(decision_id, section)` 部分唯一索引全是迁移 0292 建好的。

## 三段各是什么(一行 = 一个对象 · `trigger_id` / `plan_id` 恒 NULL ⇒ 走 0292 的唯一索引)

| section | 一行 = | `decision_id` | `source_decision_id` | outcome / 基准价 |
|---|---|---|---|---|
| 🪦 `night_plan` 夜里清单照做(W8 删 · 只剩历史行)| 当日作战清单每只(首选 + 备选)若完全照剧本**买点区间**执行 | 清单项决策(`battle_plan_daily.items[].decision_id`) | 同左 | 当日日线进过 `buy_zone` ⇒ `executed`:价 = 开盘价夹进区间(开在区间内取开盘 · 高开取上沿 · 低开取下沿)× 买入滑点;没进过 ⇒ `expired` + `near_miss` / `min_gap_pct` |
| `intraday_directive` 盘中指令照做 | 执行官每条指令(`desk_directives`)若照做 | 指令决策 | 指令的父决策(K6 · 当日清单项) | 指令价(指令决策 `source_chain.price` → 快核 `facts.ref_price` → 到价 `fired_price`)当日可成交 ⇒ `executed`:价 = 指令价夹进当日区间 × 滑点,且不越过指令限价(`directive_basis` · 10-12 起);不可成交 ⇒ `expired`;三处都无价 ⇒ `unchecked` + `none`(如实:照做价取不到) |
| `actual_fill` 实际成交 | 每笔真成交(执行条目 `dec128_execution` · 成交事实类决策行)· 价与成交日经成交正口 `src/db/fill_facts.fill_facts`(W8 第 2 组) | 成交所在的决策 | 该决策的父决策(无 ⇒ 自身) | `executed` + 真成交价 `exec_price`(正口取不到价 ⇒ `none`);冲正(`void_execution`)后窗内行删除、改价重报 ⇒ 换价并清 tN |

- 反事实两段的基准价口径名一律 `fired_price_slip`(= 反事实到价价位 × 滑点 · 滑点常量与 ① 台账腿同一个 `exec_card.SLIP_*`)。
- **tN 不在这里算**:同表 ④ 段补 t1 / t3 / t5(🔴 W8 第 3 组:三段行基准日 ≥ `fill_facts.SCORE_RULER_SINCE` 起只经前向收益助手 · 之前的照旧原算式)。
- 🔴 **日线近似(写死在这里,读的人别当成分钟级)**:剧本里的竞价三档 / 当场放弃 / 止损 / 卖出档是文字条款(时间止损已撤 · DEC-314 A-5),
  机器判不了 ⇒ 夜里那段只按「买点区间当日到没到」;指令那段只按「指令价当日有没有成交过」—— 都不看到价时刻在
  指令之前还是之后。tN 是固定持有期的收盘涨跌,不模拟剧本的卖出计划。
- 🔴 **outcome 在三段行里是本段语义**(`executed` = 照做可成交 / 真成交 · `expired` = 照做也成交不了),
  与旧逐腿行(`section IS NULL`)不可混读 ⇒ 旧读方(③ / ③b 晚录修正 · `query_playbook_outcomes` · 周报卡)一律
  `section IS NULL`,三段行只经 `query_three_section_ledger` 读。

## 战法 × 环境档怎么回连

- **桶** → `template_id`(写入时定):🔴 W8 起买入侧 = 指令账 `price_trace.entry_class`(成交段经指令号回连同一张指令);
  没带入场类别的买入(加仓 / 换仓买腿 / 恐慌腿)⇒ 当天持仓剧本里有这只 = `holding`,否则 `unlisted`;卖出侧回连本账最近一笔同码买入成交的桶
  (入场类别 · 或历史行的六种买法)· 没有 ⇒ `holding`;`offlist`(清单外 · DEC-289 P8 退役后只剩历史行)与六种买法名(`battle_plan.TACTICS`)
  只在换尺之前的历史行里。
- **环境档** → **读时**按 `basis_date` 连 `battle_plan_daily.gear_effective`(当日有效档 = 夜定 + 盘中改档后的终值;
  三段同一天同一档 ⇒ 三段可并排比)· 无计划日 = NULL(读口单列「无作战计划」)· 指令发出那一刻的档另在
  `desk_directives.quick_check.facts.gear_effective`。
- `leg`:夜里 = `primary#1` 类(席位 # 名次)· 指令 = 指令动作 · 成交 = 成交动作。

## 窗口与幂等

- 窗 = `max(结果账近 3 日补跑窗起点, LEDGER_START)` ~ 今天(与 ①~④ 同一个 `_outcomes_floor`);上线日前一行不写(D7)。
- 夜里 / 指令两段 `ON CONFLICT DO NOTHING`;成交段改价重报才更新(清 tN 让 ④ 按真价重算)。
- 读不到计划 / 指令 / 行情 ⇒ **不落行**,`stats` 如实列(`no_plan_days` · `no_directive_days` · `*_no_quote`)—— 行情缺的
  下一班(窗内)再补,不冒充。

⚠️ DEC-283 钦定(2026-10-11)· 重大变更需用户当场拍板 · 详见
docs/decisions/DEC-283-shortterm-desk-night-strategy-intraday-executor-2026-10-11.md §2 D7
"""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

from psycopg.rows import dict_row

from src.core.exec_card import SLIP_BUY, SLIP_SELL
from src.core.logging import get_logger
from src.core.time_utils import _CN_TZ  # noqa: PLC2701

logger = get_logger("fetch")

#: D7「从上线那天起记 · 不拿旧系统的数」:DEC-283 10-12 00:0x 上线 ⇒ 首个交易日 2026-10-12(周一)
LEDGER_START = date(2026, 10, 12)
#: 🔴 W8 第 7 组:「夜里清单照做」`night_plan` 段删(写方不落 · 读口不出 · 迁移 0292 的 CHECK 照留 · 历史行留在表里)
SECTIONS: tuple[str, ...] = ("intraday_directive", "actual_fill")
RETIRED_SECTIONS: tuple[str, ...] = ("night_plan",)
SECTION_LABELS: dict[str, str] = {
    "intraday_directive": "盘中指令照做(反事实)",
    "actual_fill": "实际成交",
}
#: 入场类别之外的三类桶(与入场类别 · 历史行的六种买法并列成 `template_id` 的取值域)
TACTIC_EXTRA_LABELS: dict[str, str] = {
    "offlist": "清单外(已退役 · 只剩 10-16 前历史行)",
    "holding": "持仓侧(卖出 / 加仓 / 做T · 没带入场类别而当天持仓剧本里有这只)",
    "unlisted": "没带入场类别的买入(不在持仓剧本里 · 换仓买腿 / 恐慌腿 · 换尺日之前的清单 / 梯队买入也落在这)",
}
#: 读口「只报趋势」线(D7 · n<20 只念趋势与 n · 不裁)
TREND_ONLY_N = 20
#: expired 行「差一点」的口径:当日区间距买点区间 / 指令价 ≤1%(与 `close_trigger._near_miss` 同一个 ±1%)
NEAR_MISS_PCT = 1.0


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return None if x != x or x <= 0 else x


def _side_of_directive(action: str) -> str | None:
    from src.db.desk_act import _BUY_ACTIONS, _SELL_ACTIONS  # noqa: PLC2701 · 指令动作词表单一真相

    a = str(action or "").strip().lower()
    if a in _BUY_ACTIONS:
        return "buy"
    if a in _SELL_ACTIONS:
        return "sell"
    return None


def _side_of_fill(action: str) -> str | None:
    from src.fetch.close_trigger import EXEC_BUY_ACTIONS, EXEC_SELL_ACTIONS

    a = str(action or "").strip().lower()
    if a in EXEC_BUY_ACTIONS or a in ("add_50", "add_100"):
        return "buy"
    if a in EXEC_SELL_ACTIONS or a == "stop_loss":
        return "sell"
    return None


# ════════════════════ 纯函数:反事实成交价 ════════════════════


def zone_fill(
    open_: float, high: float, low: float, lo: float, hi: float
) -> tuple[str, float | None, bool | None, float | None]:
    """夜里清单照做:当日日线 × 剧本买点区间 [lo, hi] ⇒ (outcome, 未加滑点的成交价, near_miss, min_gap_pct).

    进过区间(low ≤ hi ∧ high ≥ lo)⇒ 开盘价夹进区间(开在区间内 = 开盘 · 高开 = 上沿 · 低开 = 下沿);
    没进过 ⇒ expired,min_gap = 当日区间离买点区间最近处的百分比距离。
    """
    if low <= hi and high >= lo:
        return "executed", min(max(open_, lo), hi), None, None
    gap = (low / hi - 1) * 100 if low > hi else (lo / high - 1) * 100
    return "expired", None, gap <= NEAR_MISS_PCT, round(gap, 4)


def directive_fill(
    side: str, price: float, high: float, low: float
) -> tuple[str, float | None, bool | None, float | None]:
    """盘中指令照做:指令价 × 当日区间 ⇒ (outcome, 未加滑点的成交价, near_miss, min_gap_pct).

    买:当日最低 ≤ 指令价 ⇒ 可成交,价 = min(指令价, 当日最高)(限价高过全天最高时按最高 · 保守);
    卖:当日最高 ≥ 指令价 ⇒ 可成交,价 = max(指令价, 当日最低)。日线口径不看到价时刻在指令前后。
    """
    if side == "buy":
        if low <= price:
            return "executed", min(price, high), None, None
        gap = (low / price - 1) * 100
    else:
        if high >= price:
            return "executed", max(price, low), None, None
        gap = (price / high - 1) * 100
    return "expired", None, gap <= NEAR_MISS_PCT, round(gap, 4)


def _directive_range(price_trace: Any) -> tuple[float, float] | None:
    """指令账 `price_trace.range` → (lo, hi)(纯函数 · 设计稿 §G · 单价指令 ⇒ None)."""
    pt = price_trace
    if isinstance(pt, str):
        try:
            pt = json.loads(pt)
        except ValueError:
            return None
    r = (pt or {}).get("range") if isinstance(pt, dict) else None
    if not isinstance(r, dict):
        return None
    lo, hi = _f(r.get("lo")), _f(r.get("hi"))
    if lo is None or hi is None or not (0 < lo <= hi):
        return None
    return lo, hi


def _slip(side: str, raw: float) -> float:
    return round(raw * (SLIP_BUY if side == "buy" else SLIP_SELL), 4)


def directive_basis(side: str, raw: float, limit: float) -> float:
    """指令照做的基准价 = 夹进当日区间的价 × 滑点,**但不越过指令限价**(限价单成交不会比限价更差).

    2026-10-12 实证:执行官「卖 XXXXXX N 股 ≥348」照做价记成 348 × N = N、「卖 XXXXXX N 股 ≥N」
    记成 28.3432 —— 都低于卡上写给用户的限价;买入同理不会高于限价。滑点(design_C)照旧作用在区间价上,只是被限价封顶 / 托底。
    """
    b = _slip(side, raw)
    return round(min(b, limit) if side == "buy" else max(b, limit), 4)


# ════════════════════ 读源 ════════════════════


def _rows(conn: Any, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _trading_days(conn: Any, lo: date, hi: date) -> list[date]:
    """窗内交易日(`trade_calendar`)· 读不到 ⇒ 工作日近似(只用于「哪天缺计划」留痕,不决定写什么)."""
    try:
        with conn.transaction():
            got = _rows(
                conn,
                "SELECT trade_date FROM trade_calendar WHERE trade_date BETWEEN %(lo)s AND %(hi)s "
                "AND is_trading_day ORDER BY trade_date",
                {"lo": lo, "hi": hi},
            )
        if got:
            return [r["trade_date"] for r in got]
    except Exception as e:  # noqa: BLE001 · 日历只影响留痕口径
        logger.warning(f"three_section · trade_calendar 读不到 · {type(e).__name__}: {e!s:.80}")
    out, d = [], lo
    while d <= hi:
        if d.weekday() < 5:
            out.append(d)
        d = date.fromordinal(d.toordinal() + 1)
    return out


def _quotes(
    conn: Any, codes: set[str], lo: date, hi: date
) -> dict[tuple[str, date], dict[str, Any]]:
    if not codes:
        return {}
    got = _rows(
        conn,
        "SELECT code, trade_date, open, high, low, close FROM daily_quotes "
        "WHERE code = ANY(%(codes)s) AND trade_date BETWEEN %(lo)s AND %(hi)s",
        {"codes": sorted(codes), "lo": lo, "hi": hi},
    )
    return {(str(r["code"]), r["trade_date"]): r for r in got}


def _bar(q: dict[str, Any] | None) -> tuple[float, float, float] | None:
    """(open, high, low) · 任一缺 / 非正 ⇒ None(停牌 / 未落库 · 不冒充)."""
    if not q:
        return None
    o, h, lw = _f(q.get("open")), _f(q.get("high")), _f(q.get("low"))
    if o is None or h is None or lw is None:
        return None
    return o, h, lw


def _plans(conn: Any, lo: date, hi: date) -> dict[date, dict[str, Any]]:
    """窗内作战计划行(只取持仓剧本 · W8 起不再读清单 `items`)."""
    got = _rows(
        conn,
        "SELECT plan_date, gear_effective, holdings_scripts FROM battle_plan_daily "
        "WHERE plan_date BETWEEN %(lo)s AND %(hi)s",
        {"lo": lo, "hi": hi},
    )
    return {r["plan_date"]: r for r in got}


def _holding_codes(plan: dict[str, Any] | None) -> set[str]:
    v = (plan or {}).get("holdings_scripts") or []
    if isinstance(v, str):
        v = json.loads(v)
    return {str(s.get("code")) for s in v if isinstance(s, dict) and s.get("code")}


# ════════════════════ 桶归属(W8:买入侧 = 入场类别)════════════════════


def _bucket_names() -> frozenset[str]:
    """卖出侧可以回连的买入桶(入场类别 · 历史行的六种买法)."""
    from src.db.battle_plan import TACTICS
    from src.fetch.opportunity_ledger import ENTRY_CLASSES

    return frozenset(TACTICS) | ENTRY_CLASSES


def _entry_class_of(price_trace: Any) -> str | None:
    """指令账 `price_trace.entry_class`(闭集里才认 · 纯函数)."""
    from src.fetch.opportunity_ledger import ENTRY_CLASSES

    pt = price_trace
    if isinstance(pt, str):
        try:
            pt = json.loads(pt)
        except ValueError:
            return None
    ec = (pt or {}).get("entry_class") if isinstance(pt, dict) else None
    return str(ec) if ec in ENTRY_CLASSES else None


class _Tactics:
    """桶回连(写入时定 · 一次运行内共享卖出侧「最近一笔同码买入成交」的桶)."""

    def __init__(self, conn: Any, plans: dict[date, dict[str, Any]], hi: date) -> None:
        self.plans = plans
        self.entry: dict[str, list[tuple[date, str]]] = {}
        names = _bucket_names()
        for r in _rows(
            conn,
            "SELECT code, basis_date, template_id FROM playbook_outcomes "
            "WHERE section = 'actual_fill' AND side = 'buy' AND trigger_id IS NULL AND plan_id IS NULL "
            "AND template_id = ANY(%(t)s) AND basis_date <= %(hi)s",
            {"t": sorted(names), "hi": hi},
        ):
            self.entry.setdefault(str(r["code"]), []).append(
                (r["basis_date"], str(r["template_id"]))
            )

    def note_buy(self, code: str, d: date, tactic: str) -> None:
        if tactic in _bucket_names():
            self.entry.setdefault(code, []).append((d, tactic))

    def _entry_tactic(self, code: str, d: date) -> str | None:
        hits = [x for x in self.entry.get(code, []) if x[0] <= d]
        return max(hits)[1] if hits else None

    def resolve(
        self,
        *,
        d: date,
        code: str,
        side: str,
        entry_class: str | None = None,
        offlist: bool = False,
    ) -> str:
        if offlist:
            return "offlist"
        if side == "sell":
            return self._entry_tactic(code, d) or "holding"
        if entry_class:
            return entry_class
        return "holding" if code in _holding_codes(self.plans.get(d)) else "unlisted"


# ════════════════════ 三段收集(只读 · 生产干跑也走它)════════════════════


# rule:desk.directive_price_range
def collect_sections(
    conn: Any, today: date, *, since: date | None = None, ledger_start: date | None = LEDGER_START
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """窗内三段应有的行(不写库)· 返 (行, 留痕).

    `since` 缺省 = 结果账补跑窗起点(`close_trigger._outcomes_floor`);`ledger_start` 缺省 = 上线日(传 None 只用于干跑看口径)。
    """
    from src.fetch.close_trigger import _outcomes_floor

    lo = since or _outcomes_floor(today)
    if ledger_start is not None and lo < ledger_start:
        lo = ledger_start
    stats: dict[str, Any] = {"window": [lo.isoformat(), today.isoformat()]}
    if lo > today:
        stats["before_ledger_start"] = True
        return [], stats
    plans = _plans(conn, lo, today)
    days = _trading_days(conn, lo, today)
    stats["no_plan_days"] = [d.isoformat() for d in days if d not in plans]
    tactics = _Tactics(conn, plans, today)
    out: list[dict[str, Any]] = []

    # 指令段的反事实读行情(🪦 W8 第 7 组:「夜里清单照做」段删 · 不再读清单票)
    codes: set[str] = set()
    dirs = _rows(
        conn,
        """
        SELECT dd.decision_id::text AS decision_id, dd.trade_date, dd.code, dd.action,
               dd.parent_decision_id::text AS parent_id, dd.offlist, dd.quick_check, dd.price_trace,
               d.source_chain->>'price' AS px, d.voided_at, ap.fired_price
        FROM desk_directives dd
        LEFT JOIN decisions d ON d.decision_id = dd.decision_id
        LEFT JOIN desk_arrival_pending ap ON ap.arrival_id = dd.arrival_id
        WHERE dd.trade_date BETWEEN %(lo)s AND %(hi)s
        ORDER BY dd.trade_date, dd.created_at
        """,
        {"lo": lo, "hi": today},
    )
    codes |= {str(r["code"]) for r in dirs}
    q = _quotes(conn, codes, lo, today)

    # ── 盘中指令照做 ──
    dir_days = {r["trade_date"] for r in dirs}
    stats["no_directive_days"] = [d.isoformat() for d in days if d not in dir_days]
    dir_by_id = {str(r["decision_id"]): r for r in dirs}
    n_dir = 0
    for r in dirs:
        if r.get("voided_at") is not None:
            stats["directive_voided"] = stats.get("directive_voided", 0) + 1
            continue
        side = _side_of_directive(str(r.get("action") or ""))
        if side is None:
            stats["directive_side_unknown"] = stats.get("directive_side_unknown", 0) + 1
            continue
        qc = r.get("quick_check") or {}
        if isinstance(qc, str):
            qc = json.loads(qc)
        px = (
            _f(r.get("px"))
            or _f((qc.get("facts") or {}).get("ref_price"))
            or _f(r.get("fired_price"))
        )
        code, d = str(r["code"]), r["trade_date"]
        tactic = tactics.resolve(
            d=d,
            code=code,
            side=side,
            entry_class=_entry_class_of(r.get("price_trace")),
            offlist=bool(r.get("offlist")),
        )
        row = {
            "section": "intraday_directive",
            "decision_id": str(r["decision_id"]),
            "source_decision_id": r.get("parent_id"),
            "code": code,
            "basis_date": d,
            "side": side,
            "template_id": tactic,
            "leg": str(r.get("action") or "?"),
            "outcome": "unchecked",
            "basis_price": None,
            "basis_kind": "none",
            "near_miss": None,
            "min_gap_pct": None,
        }
        if px is not None:
            bar = _bar(q.get((code, d)))
            if bar is None:
                stats["directive_no_quote"] = stats.get("directive_no_quote", 0) + 1
                continue
            # 🔴 设计稿 §G(2026-11-09用户拍板 ⑤):指令给了区间 ⇒ 照做 = 当日进过区间(开盘价夹进区间 · 原与夜里买区同一把尺 · 夜里买区已退役),
            #    限价端 = 买上沿 / 卖下沿;单价指令照旧按指令价(`directive_fill`)
            rng = _directive_range(r.get("price_trace"))
            if rng is not None:
                outcome, raw, near, gap = zone_fill(bar[0], bar[1], bar[2], rng[0], rng[1])
                px = rng[1] if side == "buy" else rng[0]
            else:
                outcome, raw, near, gap = directive_fill(side, px, bar[1], bar[2])
            row.update(
                outcome=outcome,
                basis_price=directive_basis(side, raw, px) if raw is not None else None,
                basis_kind="fired_price_slip" if raw is not None else "none",
                near_miss=near,
                min_gap_pct=gap,
            )
        else:
            stats["directive_no_price"] = stats.get("directive_no_price", 0) + 1
        out.append(row)
        n_dir += 1
    stats["directive_rows"] = n_dir

    # ── 实际成交 ──
    # 🔴 W8 第 2 组:成交价 · 成交时刻一律经成交正口 `src/db/fill_facts.fill_facts`(执行条目 > 指令账镜像 > 成交事实类决策的
    #    source_chain.price);这里只收「窗内有成交的决策」这份名单(成交事实类决策按决策日 · 有执行条目的按条目里的成交日)
    from src.db.fill_facts import fill_facts

    fills: dict[str, dict[str, Any]] = {}
    for r in _rows(
        conn,
        """
        SELECT d.decision_id::text AS decision_id, d.stock_code AS code, d.action_type::text AS action,
               d.parent_decision_id::text AS parent_id,
               (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date AS decision_day
        FROM decisions d
        WHERE d.actually_executed AND d.voided_at IS NULL AND d.domain = 'stocks' AND d.stock_code IS NOT NULL
          AND ((d.decision_class = 'execution'
                AND (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date BETWEEN %(lo)s AND %(hi)s)
               OR EXISTS (SELECT 1 FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
                           WHERE e->>'audit' = 'dec128_execution' AND e->>'voided_at' IS NULL
                             AND left(COALESCE(e->>'executed_at', e->>'recorded_at'), 10)
                                 BETWEEN %(lo_s)s AND %(hi_s)s))
        """,
        {"lo": lo, "hi": today, "lo_s": lo.isoformat(), "hi_s": today.isoformat()},
    ):
        fills[str(r["decision_id"])] = r
    facts = fill_facts(conn, list(fills))
    for did, r in list(fills.items()):
        fa = facts.get(did) or {}
        at = fa.get("filled_at")
        r["px"] = fa.get("price")
        r["fill_source"] = fa.get("source")
        r["fill_day"] = (
            at.astimezone(_CN_TZ).date() if isinstance(at, datetime) else r["decision_day"]
        )
        if fa.get("conflict"):
            stats["fill_price_conflict"] = stats.get("fill_price_conflict", 0) + 1
        if not (lo <= r["fill_day"] <= today):
            del fills[did]
    n_fill = 0
    for r in sorted(
        fills.values(),
        key=lambda x: (x["fill_day"], 0 if _side_of_fill(str(x.get("action"))) == "buy" else 1),
    ):
        side = _side_of_fill(str(r.get("action") or ""))
        if side is None:
            stats["fill_side_unknown"] = stats.get("fill_side_unknown", 0) + 1
            continue
        did, code, d = str(r["decision_id"]), str(r["code"]), r["fill_day"]
        drow = dir_by_id.get(did)
        tactic = tactics.resolve(
            d=d,
            code=code,
            side=side,
            entry_class=_entry_class_of((drow or {}).get("price_trace")),
            offlist=bool((drow or {}).get("offlist")),
        )
        if side == "buy":
            tactics.note_buy(code, d, tactic)
        px = _f(r.get("px"))
        if px is None:
            stats["fill_no_price"] = stats.get("fill_no_price", 0) + 1
        out.append(
            {
                "section": "actual_fill",
                "decision_id": did,
                "source_decision_id": r.get("parent_id") or did,
                "code": code,
                "basis_date": d,
                "side": side,
                "template_id": tactic,
                "leg": str(r.get("action") or "?"),
                "outcome": "executed",
                "basis_price": round(px, 4) if px is not None else None,
                "basis_kind": "exec_price" if px is not None else "none",
                "near_miss": None,
                "min_gap_pct": None,
            }
        )
        n_fill += 1
    stats["fill_rows"] = n_fill
    stats["lo"] = lo
    return out, stats


# ════════════════════ 写 ════════════════════

_COLS = (
    "decision_id",
    "section",
    "code",
    "leg",
    "template_id",
    "side",
    "outcome",
    "basis_price",
    "basis_kind",
    "basis_date",
    "near_miss",
    "min_gap_pct",
    "source_decision_id",
)
_SQL_INSERT = (
    f"INSERT INTO playbook_outcomes ({', '.join(_COLS)}) "
    f"VALUES ({', '.join('%(' + c + ')s' for c in _COLS)}) "
    "ON CONFLICT (decision_id, section) WHERE trigger_id IS NULL AND plan_id IS NULL "
)
_SQL_INSERT_ONCE = _SQL_INSERT + "DO NOTHING"
#: 成交段:冲正后改价 / 改日重报 ⇒ 换价换日并清 tN(④ 按真价重算);价日没变 ⇒ 只补战法归属(不动 tN)
_SQL_UPSERT_FILL = (
    _SQL_INSERT
    + """DO UPDATE SET
    basis_price = EXCLUDED.basis_price, basis_kind = EXCLUDED.basis_kind, basis_date = EXCLUDED.basis_date,
    code = EXCLUDED.code, side = EXCLUDED.side, leg = EXCLUDED.leg, template_id = EXCLUDED.template_id,
    source_decision_id = EXCLUDED.source_decision_id,
    t1_ret = CASE WHEN playbook_outcomes.basis_price IS DISTINCT FROM EXCLUDED.basis_price
                    OR playbook_outcomes.basis_date IS DISTINCT FROM EXCLUDED.basis_date
                  THEN NULL ELSE playbook_outcomes.t1_ret END,
    t3_ret = CASE WHEN playbook_outcomes.basis_price IS DISTINCT FROM EXCLUDED.basis_price
                    OR playbook_outcomes.basis_date IS DISTINCT FROM EXCLUDED.basis_date
                  THEN NULL ELSE playbook_outcomes.t3_ret END,
    t5_ret = CASE WHEN playbook_outcomes.basis_price IS DISTINCT FROM EXCLUDED.basis_price
                    OR playbook_outcomes.basis_date IS DISTINCT FROM EXCLUDED.basis_date
                  THEN NULL ELSE playbook_outcomes.t5_ret END
WHERE playbook_outcomes.basis_price IS DISTINCT FROM EXCLUDED.basis_price
   OR playbook_outcomes.basis_date IS DISTINCT FROM EXCLUDED.basis_date
   OR playbook_outcomes.template_id IS DISTINCT FROM EXCLUDED.template_id
RETURNING (xmax = 0) AS inserted"""
)
#: 窗内成交行而它的成交已被冲正(决策 voided 或回报条目全被打 voided_at)⇒ 删行 · 只认「确实没了」,不按「这次没收到」删
_SQL_DROP_VOIDED_FILLS = """
DELETE FROM playbook_outcomes po
WHERE po.section = 'actual_fill' AND po.trigger_id IS NULL AND po.plan_id IS NULL
  AND po.basis_date BETWEEN %(lo)s AND %(hi)s
  AND NOT EXISTS (
      SELECT 1 FROM decisions d
      WHERE d.decision_id = po.decision_id AND d.voided_at IS NULL AND d.actually_executed
        AND (d.decision_class = 'execution'
             OR EXISTS (SELECT 1 FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
                        WHERE e->>'audit' = 'dec128_execution' AND e->>'voided_at' IS NULL)))
RETURNING po.code, po.decision_id::text AS decision_id, po.basis_date
"""


def write_sections(conn: Any, rows: list[dict[str, Any]], *, lo: date, hi: date) -> dict[str, Any]:
    """落库(幂等)· 返计数 + 删掉的冲正成交行(逐条 · 铁律 46.2 ② 破坏性操作先列出动了什么)."""
    st: dict[str, Any] = {f"{s}_inserted": 0 for s in SECTIONS}
    st["actual_fill_updated"] = 0
    with conn.cursor(row_factory=dict_row) as cur:
        for r in rows:
            if r["section"] == "actual_fill":
                cur.execute(_SQL_UPSERT_FILL, r)
                got = cur.fetchone()
                if got is not None:
                    st["actual_fill_inserted" if got["inserted"] else "actual_fill_updated"] += 1
            else:
                cur.execute(_SQL_INSERT_ONCE, r)
                st[f"{r['section']}_inserted"] += cur.rowcount
        cur.execute(_SQL_DROP_VOIDED_FILLS, {"lo": lo, "hi": hi})
        dropped = [
            f"{x['code']}·{str(x['decision_id'])[:8]}·{x['basis_date']}" for x in cur.fetchall()
        ]
    if dropped:
        st["actual_fill_voided_removed"] = dropped
    return st


def backfill_three_sections(
    conn: Any, today: date, *, since: date | None = None, ledger_start: date | None = LEDGER_START
) -> dict[str, Any]:
    """19:10 ③c 入口:收集 → 写 → 留痕(调用方包 savepoint)."""
    rows, stats = collect_sections(conn, today, since=since, ledger_start=ledger_start)
    lo = stats.pop("lo", None)
    if lo is not None:
        stats.update(write_sections(conn, rows, lo=lo, hi=today))
    logger.info(f"three_section_ledger · {today} · {stats}")
    return stats


# ════════════════════ 读口分桶(纯函数 · `query_three_section_ledger` 用)════════════════════


def tactic_label(t: str | None) -> str:
    """桶名 → 人话(入场类别 · 入口 / 三类桶 / 历史行的六种买法)."""
    from src.db.battle_plan import TACTICS
    from src.db.fill_facts import ENTRY_DOOR_CN, ENTRY_DOOR_OF

    k = str(t or "")
    if k in ENTRY_DOOR_OF:
        return f"{k} · {ENTRY_DOOR_CN[ENTRY_DOOR_OF[k]]}"
    return TACTIC_EXTRA_LABELS.get(k) or (
        f"{TACTICS[k]}(换尺之前的历史行)" if k in TACTICS else "—"
    )


def section_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """一格(战法 × 档 × 段)的读数 · tN 只在有基准价的行里算(与放量结果账同一个统计函数)."""
    from src.fetch.close_trigger import volume_surge_bucket_stats

    priced = [r for r in rows if r.get("basis_price") is not None]
    s = volume_surge_bucket_stats(priced)
    s["filled_n"] = s.pop("n")
    s["rows_n"] = len(rows)
    s["unfillable_n"] = sum(1 for r in rows if r.get("outcome") == "expired")
    s["unpriced_n"] = sum(
        1 for r in rows if r.get("basis_price") is None and r.get("outcome") != "expired"
    )
    s["trend_only"] = min(int(s["n_t1"] or 0), int(s["n_t5"] or 0)) < TREND_ONLY_N
    return s


def bucket_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """行 ⇒ 「方向 × 战法 × 环境档」桶,每桶三段并排(段没有行也给一格 · rows_n=0)."""
    from src.analytics.env_gear import GEAR_ORDER, gear_label
    from src.db.battle_plan import TACTICS
    from src.db.fill_facts import ENTRY_DOOR_OF

    t_order = {t: i for i, t in enumerate([*sorted(ENTRY_DOOR_OF), *TACTIC_EXTRA_LABELS, *TACTICS])}
    g_order = {g: i for i, g in enumerate(reversed(GEAR_ORDER))}
    keys = sorted(
        {(str(r.get("side") or ""), r.get("tactic"), r.get("gear")) for r in rows},
        key=lambda k: (k[0], t_order.get(str(k[1]), 99), g_order.get(str(k[2]), 99)),
    )
    out: list[dict[str, Any]] = []
    for side, tac, gear in keys:
        sub = [
            r
            for r in rows
            if str(r.get("side") or "") == side and r.get("tactic") == tac and r.get("gear") == gear
        ]
        out.append(
            {
                "side": side or None,
                "tactic": tac,
                "tactic_label": tactic_label(tac),
                "gear": gear,
                "gear_label": gear_label(gear) if gear else "无作战计划",
                **{s: section_stats([r for r in sub if r.get("section") == s]) for s in SECTIONS},
            }
        )
    return out


def section_totals(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {s: section_stats([r for r in rows if r.get("section") == s]) for s in SECTIONS}


__all__ = [
    "LEDGER_START",
    "NEAR_MISS_PCT",
    "SECTIONS",
    "SECTION_LABELS",
    "TACTIC_EXTRA_LABELS",
    "TREND_ONLY_N",
    "backfill_three_sections",
    "bucket_rows",
    "collect_sections",
    "directive_fill",
    "section_stats",
    "section_totals",
    "tactic_label",
    "write_sections",
    "zone_fill",
]
