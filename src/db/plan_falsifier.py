"""下注单「唯一证伪条件」(DEC-235 · 2026-09-24用户拍板 a+c)· 形状 · 判据 · 读数 · 记分 · 0 LLM

## 治的病(回执 `RECEIPT-2026-09-24-cowork-week-report-audit.md` §3.1 设计冲突 ①)

本周 8 张 `theme_ignition` 下注单 7 张次晚被庭以「判断变了」撤回(存活 1~2 个交易日),
而单上写的兑现窗是 3~8 个交易日;08-01 起该 basis 14 张若照单持有 t5 均 +1.62%(n5=6 · 只读方向)。
下单夜写的证伪条件是可求值的(000725「3 日未站上 6.30」守住了),次晚庭却换了另一把尺
(簇家数 / 方向级段位 / 龙头断板)—— **同一个庭对同一只票两晚两把尺 = 每晚重裁**。

## 契约(三条 · 写死在这里)

1. **下单夜写死、三选一、只有一条**:`price`(收盘价线)/ `leader_break`(龙头断板)/
   `cluster_count`(簇涨停家数 · 跌破型;🔴 2026-11-16 R6 加上行型 `direction:'up'`,只许庭的观察 / 否用 · 预案拒收)。
   买入侧 `theme_ignition` 单写口必填(`record_trade_plan_impl`),
   缺 / 形状错 / 条件下单夜已成立 ⇒ 整单拒收(「死证伪」= 永远不会命中 = 单子没有终态)。
2. **次晚只核它,不重裁**:存活核(15:25 / 20:14)按 `judge_falsifier` 求值 —— 命中 ⇒ `vetoed`
   (`veto_rule='survival_falsifier:<kind>'`)· 不命中保留 · 缺数据只标不撤(DEC-211 §1.3 边界 2)。
   这是庭**自己的判断**被机器**核对**(哲学 3「核对归机器」),不是机器产生判断(红线 8)。
   三类硬事实(硬红旗 / 方向 retired / 前提消失)与线状态降腿(线待分流 / 派发确认 · DEC-312 · `direction_phase_leg_guard`)照旧,不动。
3. **命中率进周会记分**(c):`falsifier_scorecard` 念「下单夜证伪次晚命中率」与「庭改尺撤单 n(目标 0)」。
   校准的是庭写证伪的质量,不是撤单的勇气。

## 与别的部件的接口

- 写口:`src/mcp_servers/trade_plan_tools.record_trade_plan_impl`(`normalize_falsifier` + `check_falsifier_liveness`)
- 核口:`src/fetch/plan_survival.run_plan_survival_check`(`load_falsifier_facts` → `judge_falsifier`)
- 读口:`list_trade_plans`(`falsifier` / `falsifier_check`)· `query_falsifier_scorecard`(周会 §2)
- 数据源:`daily_quotes.close`(15:30 写)· `limit_list_daily.limit_status`(16:05 写 · U 涨停 / Z 炸板 / D 跌停)
  · `market_mainline_daily.n_up`(16:20 / 20:02 写 · `cluster_key` 跨日稳定)
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date as date_type
from datetime import time as _dt_time
from datetime import timedelta as _dt_timedelta
from datetime import timezone as _dt_timezone
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import now_cn

logger = get_logger("db")

#: 三种证伪(唯一真相 · spec / MCP description / 卡面都引用这里的名字)
FALSIFIER_KINDS: tuple[str, ...] = ("price", "leader_break", "cluster_count")
#: 价格线的两个方向
PRICE_OPS: tuple[str, ...] = ("close_below", "close_above")
CLUSTER_DIRECTIONS: tuple[str, ...] = ("below", "up")
CLUSTER_DIRECTION_DEFAULT = "below"
CLUSTER_UP = "up"
#: 连续日上限(兑现窗本身 ≤ BET_WINDOW_MAX_TD · 证伪要在窗内就能命中)
MAX_CONSECUTIVE_DAYS = 5
#: 存活核 veto_rule 前缀(与 `plan_survival.RULE_*` 同族 · `VETO_RULE_PREFIXES` 收 `survival_` 已覆盖)
RULE_FALSIFIER = "survival_falsifier"
#: 哪些单必须带证伪:买入侧 ∧ 母决策 `realize_basis` ∈ 本集合 ∧ origin ∈ `FALSIFIER_REQUIRED_ORIGINS`
FALSIFIER_REQUIRED_BASES: tuple[str, ...] = ("theme_ignition",)
FALSIFIER_REQUIRED_ORIGINS: tuple[str, ...] = ("opportunity_court",)
#: 价格线离最新收盘的合理带(±50% 之外十有八九是写错了价 · 与 kill–rearm 闸同理:拒收比放行便宜)
PRICE_SANITY_BAND = 0.50
#: 写口「必带证伪」生效的首个执行日(0258 生产库 2026-09-24 11:38 升级 · 当晚庭产的单 trade_date = 09-28 首个交易日)。
#: 记分卡 `required_missing_n` 只数它之后的单 —— 之前的 theme_ignition 单本来就没有这一列,数进去是把历史当违规。
FALSIFIER_REQUIRED_SINCE = date_type(2026, 9, 25)
#: 记分卡「真求值」的判词(`FalsifierVerdict.action` 的子集):只有这两种是拿到数据、下了命中否的结论。
#: `not_yet`(执行日尚无收盘)/ `no_data`(表没写 · 只标不撤)都是「这一轮没判」,进分母会把命中率压向 0(`#877` ①)。
EVALUATED_VERDICTS: tuple[str, ...] = ("hit", "clear")

_CODE_RE = re.compile(r"^\d{6}$")


# ════════════════════ 形状(纯函数 · 写口与测试共用)════════════════════


def cluster_direction(f: dict[str, Any] | None) -> str:
    """`cluster_count` 证伪的方向(纯函数 · 读方单一入口):没写 / 旧行 ⇒ `below`(跌破型 · 现行默认)."""
    d = str((f or {}).get("direction") or "").strip().lower()
    return d if d in CLUSTER_DIRECTIONS else CLUSTER_DIRECTION_DEFAULT


def falsifier_brief(f: Any) -> str:
    """一条结构化证伪的一行读法(纯函数 · 卡面 / 证据包 / 求值页 / 自评页共用 · 2026-11-16 R6).

    `price` ⇒ `price close_below 5.99`(连续 N 日 > 1 时带「×N 日」)· `leader_break` ⇒ `leader_break 002172` ·
    `cluster_count` ⇒ `cluster_count 簇 <键> 封板 <N 家`(跌破型)/ `cluster_count 簇 <键> 封板 ≥N 家(上行型)`。
    原先各读方只拼 `kind op 值`,簇型丢了家数下限、也分不出方向。不是 dict / 空 ⇒ 空串(调用方自己印占位)。
    """
    if not isinstance(f, dict) or not f:
        return ""
    kind = str(f.get("kind") or "")
    if kind == "price":
        days = int(f.get("consecutive_days") or 1)
        tail = f" ×{days} 日" if days > 1 else ""
        return f"price {f.get('op') or ''} {f.get('value') if f.get('value') is not None else ''}{tail}".strip()
    if kind == "leader_break":
        return f"leader_break {f.get('leader_code') or ''}".strip()
    if kind == "cluster_count":
        n = f.get("min_n_up")
        if cluster_direction(f) == CLUSTER_UP:
            return f"cluster_count 簇 {f.get('cluster_key') or '?'} 封板 ≥{n} 家(上行型)"
        return f"cluster_count 簇 {f.get('cluster_key') or '?'} 封板 <{n} 家"
    return kind


def normalize_falsifier(
    raw: Any, *, own_code: str | None = None, allow_cluster_up: bool = False
) -> dict[str, Any]:
    """校验 + 归一化证伪条件 · 形状错 raise ValueError(文案直接给庭看 · 说清怎么写才对).

    🔴 DEC-312(2026-10-28 · 铁律 51):`leader_break` 只许填**本票**(`own_code`)—— 拿另一只票封没封板去证伪本票的论点 = 拿一个点判线;
    看线改用 `cluster_count`(线涨停家数)。`own_code` 不传(旧调用方)⇒ 不核。

    🔴 2026-11-16 R6(#1204):`cluster_count` 可带 `direction` ∈ `CLUSTER_DIRECTIONS`(默认 `below` 跌破型);
    `up` 上行型只在 `allow_cluster_up=True`(庭对候选票观察 / 否的 `verdict_falsifier` · 闸门 20d')时收,
    买单 / 预案 / 持仓的证伪传 `up` ⇒ 拒收(论点证伪只认「线散了」,「线走强」不是论点被破)。

    返回只含已知键的新 dict(多余键剥掉 · 加 `registered_at` · 上行型带 `direction:'up'`,跌破型不带 = 旧行同形)。
    """
    if not isinstance(raw, dict):
        raise ValueError(
            "falsifier 必须是 dict:{kind: 'price'|'leader_break'|'cluster_count', text: '一句证伪(≥6 字)', …}"
        )
    kind = str(raw.get("kind") or "").strip()
    if kind not in FALSIFIER_KINDS:
        raise ValueError(f"falsifier.kind 必须 ∈ {FALSIFIER_KINDS} · 收到 {kind!r}")
    text = str(raw.get("text") or "").strip()
    if len(text) < 6:
        raise ValueError("falsifier.text 必须是一句可读的证伪条件(≥6 字 · 卡面与终稿原样印)")
    out: dict[str, Any] = {"kind": kind, "text": text[:200]}
    if kind == "price":
        op = str(raw.get("op") or "").strip()
        if op not in PRICE_OPS:
            raise ValueError(
                f"price 型 falsifier.op 必须 ∈ {PRICE_OPS}(close_below = 收盘跌破即证伪 · "
                f"close_above = 收盘站上即证伪)· 收到 {op!r}"
            )
        v_raw = raw.get("value")
        try:
            value = float(v_raw) if v_raw is not None else float("nan")
        except (TypeError, ValueError) as e:
            raise ValueError("price 型 falsifier.value 必须是价格数值") from e
        if v_raw is None or value != value:  # None / NaN
            raise ValueError("price 型 falsifier.value 必须是价格数值")
        if not value > 0:
            raise ValueError("price 型 falsifier.value 必须 > 0")
        days_raw = raw.get("consecutive_days", 1)
        try:
            days = int(days_raw)
        except (TypeError, ValueError) as e:
            raise ValueError("price 型 falsifier.consecutive_days 必须是整数(默认 1)") from e
        if not 1 <= days <= MAX_CONSECUTIVE_DAYS:
            raise ValueError(
                f"price 型 falsifier.consecutive_days 必须 ∈ [1, {MAX_CONSECUTIVE_DAYS}]"
                "(证伪要在兑现窗内就能命中)"
            )
        out.update({"op": op, "value": round(value, 4), "consecutive_days": days})
    elif kind == "leader_break":
        leader = str(raw.get("leader_code") or "").strip()
        if not _CODE_RE.match(leader):
            raise ValueError(
                "leader_break 型 falsifier.leader_code 必须是 6 位股票代码(只许本票 · DEC-312)"
            )
        if own_code and leader != str(own_code):
            raise ValueError(
                f"DEC-312 · leader_break 型 falsifier.leader_code 只许填本票 {own_code}(收到 {leader})—— "
                "另一只票封没封板证伪不了本票的论点;要看这条线,改用 "
                "{kind:'cluster_count', cluster_key:'<主线页 cluster_key>', min_n_up:<家数>, text:'…'}"
            )
        out["leader_code"] = leader
    else:  # cluster_count
        ck = str(raw.get("cluster_key") or "").strip()
        if not ck:
            raise ValueError(
                "cluster_count 型 falsifier.cluster_key 必填 —— 抄证据包「市场主线页」/ "
                "`market_mainline_daily.cluster_key` 原字面(DEC-307 起一行 = 一个题材 ⇒ 如 `reason:机器人` / `reason:AI应用`;旧页的概念码求值时按那一行换成题材键)"
            )
        n_raw = raw.get("min_n_up")
        try:
            min_n = int(n_raw) if n_raw is not None else -1
        except (TypeError, ValueError) as e:
            raise ValueError(
                "cluster_count 型 falsifier.min_n_up 必须是整数(簇涨停家数跌破它即证伪)"
            ) from e
        if min_n < 1:
            raise ValueError("cluster_count 型 falsifier.min_n_up 必须 ≥ 1")
        out.update({"cluster_key": ck[:120], "min_n_up": min_n})
        d_raw = str(raw.get("direction") or "").strip().lower()
        if d_raw and d_raw not in CLUSTER_DIRECTIONS:
            raise ValueError(
                f"cluster_count 型 falsifier.direction 必须 ∈ {CLUSTER_DIRECTIONS}"
                "(below = 本线封板 < min_n_up 家即命中 · 跌破型 · 默认;up = 本线封板 ≥ min_n_up 家即命中 · 上行型)"
                f" · 收到 {raw.get('direction')!r}"
            )
        if d_raw == CLUSTER_UP:
            # rule:court.falsifier_cluster_direction
            if not allow_cluster_up:
                raise ValueError(
                    "cluster_count 上行型(direction='up' · 本线封板 ≥N 家即命中)只许庭对候选票的观察 / 否用"
                    "(verdict_falsifier:等的线走强来了 = 观察错了);买单 / 预案 / 持仓的证伪是「论点被破」,"
                    "只认跌破型 —— 去掉 direction(默认 below:本线封板 < min_n_up 家即证伪)"
                )
            out["direction"] = CLUSTER_UP
    out["registered_at"] = now_cn().isoformat()
    return out


def falsifier_required(*, side: str, origin: str, realize_basis: str | None) -> bool:
    """这张单是否必须带证伪(DEC-235 契约 1)· 纯函数."""
    return (
        side in ("buy", "add")
        and origin in FALSIFIER_REQUIRED_ORIGINS
        and (realize_basis or "") in FALSIFIER_REQUIRED_BASES
    )


# ════════════════════ 判据(纯函数 · 可脱库单测 · 红线 8)════════════════════


@dataclass(frozen=True)
class FalsifierFacts:
    """一张单的证伪**已读事实**(读取归 IO 层 · 判断归 `judge_falsifier`)."""

    data_date: date_type | None
    """本次可判的数据日(≥ 执行日 且 ≤ today)· None = 执行日尚无收盘数据(not_yet)"""
    closes: tuple[tuple[date_type, float], ...] = ()
    """price 型:执行日起到 data_date 的 (日, 收盘) 升序"""
    limit_rows_on_day: bool = False
    """leader_break 型:`limit_list_daily` 在 data_date 有行(没有 = 表没写 ⇒ no_data)"""
    leader_status: str | None = None
    """leader_break 型:龙头当日 `limit_status`(U 涨停 / Z 炸板 / D 跌停)· None = 不在池里"""
    leader_pct: float | None = None
    """leader_break 型(DEC-312):本票当日收盘涨跌幅(%)· `daily_quotes` 当日收 ÷ 前收 · None = 行情缺"""
    leader_red: bool | None = None
    """leader_break 型(DEC-312):本票当日收阴(收 < 开)· None = 行情缺"""
    leader_half_board_pct: float | None = None
    """leader_break 型(DEC-312):本票半个板幅(%)· 板幅认不出 ⇒ None"""
    mainline_rows_on_day: bool = False
    """cluster_count 型:`market_mainline_daily` 在 data_date 有行"""
    cluster_n_up: int | None = None
    """cluster_count 型:簇当日涨停家数 · None = 簇已不在主线页"""


@dataclass(frozen=True)
class FalsifierVerdict:
    action: str
    """hit(命中 ⇒ 撤)/ clear(未命中 ⇒ 保留)/ no_data(数据缺位 ⇒ 只标不撤)/ not_yet(执行日尚无数据)"""
    detail: str = ""
    data_date: date_type | None = None

    def as_check(self) -> dict[str, Any]:
        """落 `trade_plans.falsifier_check` 的形状(周会与 `list_trade_plans` 读)."""
        return {
            "verdict": self.action,
            "detail": self.detail,
            "data_date": self.data_date.isoformat() if self.data_date else None,
            "checked_at": now_cn().isoformat(),
        }


def judge_falsifier(f: dict[str, Any], facts: FalsifierFacts) -> FalsifierVerdict:
    """DEC-235 契约 2 的**唯一实现** · 纯函数.

    `hit` 只在事实明确成立时给;数据缺位一律 `no_data`(只标不撤 · 撤单不可逆,举证责任高)。
    """
    kind = str(f.get("kind") or "")
    if facts.data_date is None:
        return FalsifierVerdict("not_yet", "执行日尚无收盘数据 · 本轮不求值")
    d = facts.data_date
    if kind == "price":
        if not facts.closes:
            return FalsifierVerdict("no_data", f"{d} 无 daily_quotes 收盘 · 只标不撤", d)
        op = str(f.get("op"))
        value = float(f.get("value") or 0.0)
        need = int(f.get("consecutive_days") or 1)
        tail = list(facts.closes)[-need:]
        if len(tail) < need:
            return FalsifierVerdict(
                "clear",
                f"需连续 {need} 日,执行日起仅 {len(tail)} 个收盘 · 未命中(继续核)",
                d,
            )
        cond = (lambda c: c < value) if op == "close_below" else (lambda c: c > value)
        if all(cond(c) for _, c in tail):
            seq = " / ".join(f"{dd.isoformat()[5:]} {c:.2f}" for dd, c in tail)
            word = "跌破" if op == "close_below" else "站上"
            return FalsifierVerdict(
                "hit", f"收盘连续 {need} 日{word} {value:.2f}({seq})· 证伪命中", d
            )
        last_d, last_c = tail[-1]
        return FalsifierVerdict(
            "clear",
            f"{last_d.isoformat()[5:]} 收 {last_c:.2f} vs 线 {value:.2f}(需连续 {need} 日)· 未命中",
            d,
        )
    if kind == "leader_break":
        if not facts.limit_rows_on_day:
            return FalsifierVerdict("no_data", f"{d} `limit_list_daily` 无行(表未写)· 只标不撤", d)
        leader = str(f.get("leader_code"))
        if facts.leader_status == "U":
            return FalsifierVerdict(
                "clear", f"证伪票 {leader} {d.isoformat()[5:]} 仍封板(U)· 未命中", d
            )
        st = facts.leader_status or "不在涨停池"
        # 🔴 DEC-312(设计稿 §5):断板 = 收跌 ≥ 半个板幅 ∨ 炸板收阴(与 R3 个股断板定义同一把尺)· 只是没封(+6% 收)不算
        pct, half, red = facts.leader_pct, facts.leader_half_board_pct, facts.leader_red
        if pct is None and not (facts.leader_status == "Z" and red is True):
            return FalsifierVerdict(
                "no_data",
                f"证伪票 {leader} {d.isoformat()[5:]} 未封({st})· 收盘行情缺 · 断没断判不了 · 只标不撤",
                d,
            )
        dropped = pct is not None and half is not None and pct <= -half
        blown_red = facts.leader_status == "Z" and red is True
        if dropped or blown_red:
            why = f"收 {pct:+.2f}% ≤ −半个板幅 {half:.1f}%" if dropped else "炸板收阴"
            return FalsifierVerdict(
                "hit", f"证伪票 {leader} {d.isoformat()[5:]} 断板({st} · {why})· 证伪命中", d
            )
        pct_txt = f"收 {pct:+.2f}%" if pct is not None else "收盘涨跌缺"
        return FalsifierVerdict(
            "clear",
            f"证伪票 {leader} {d.isoformat()[5:]} 未封({st} · {pct_txt})但没断板(未收跌半个板幅 · 未炸板收阴)· 未命中",
            d,
        )
    if kind == "cluster_count":
        if not facts.mainline_rows_on_day:
            return FalsifierVerdict(
                "no_data", f"{d} `market_mainline_daily` 无行(表未写)· 只标不撤", d
            )
        ck = str(f.get("cluster_key"))
        min_n = int(f.get("min_n_up") or 1)
        if cluster_direction(f) == CLUSTER_UP:
            # 🔴 R6(2026-11-16 · #1204)上行型:本线封板 ≥ N 家 ⇒ 命中(观察 / 否等的线走强来了);不在页 = 0 家 ⇒ 未命中
            n_up = facts.cluster_n_up or 0
            seen = "已不在主线页(0 家)" if facts.cluster_n_up is None else f"涨停 {n_up} 家"
            if n_up >= min_n:
                return FalsifierVerdict(
                    "hit", f"簇 {ck} {d.isoformat()[5:]} {seen} ≥ {min_n}(上行型)· 证伪命中", d
                )
            return FalsifierVerdict(
                "clear", f"簇 {ck} {d.isoformat()[5:]} {seen} < {min_n}(上行型)· 未命中", d
            )
        if facts.cluster_n_up is None:
            return FalsifierVerdict(
                "hit", f"簇 {ck} {d.isoformat()[5:]} 已不在主线页(家数 0 < {min_n})· 证伪命中", d
            )
        if facts.cluster_n_up < min_n:
            return FalsifierVerdict(
                "hit",
                f"簇 {ck} {d.isoformat()[5:]} 涨停 {facts.cluster_n_up} 家 < {min_n} · 证伪命中",
                d,
            )
        return FalsifierVerdict(
            "clear",
            f"簇 {ck} {d.isoformat()[5:]} 涨停 {facts.cluster_n_up} 家 ≥ {min_n} · 未命中",
            d,
        )
    return FalsifierVerdict("no_data", f"未知 kind={kind!r} · 只标不撤")


# ════════════════════ IO(读事实 · 写口活性核 · 记分)════════════════════


def _latest_day_leq(conn: Any, table: str, day: date_type) -> date_type | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(f"SELECT max(trade_date) AS d FROM {table} WHERE trade_date <= %s", (day,))  # noqa: S608 · 表名字面量
        row = cur.fetchone()
    return row["d"] if row else None


def load_falsifier_facts(
    conn: Any, *, code: str, falsifier: dict[str, Any], plan_trade_date: date_type, today: date_type
) -> FalsifierFacts:
    """按 kind 读它需要的那一份事实(每种 kind 的 data_date 由各自的表决定).

    数据日必须 ≥ 执行日(`plan_trade_date`):下单夜庭看的那天的数据不算(条件下单夜已成立
    的单在写口就被拒了),15:25 那轮在执行日当天读不到今日收盘 ⇒ `not_yet`,20:14 那轮才判。
    """
    kind = str(falsifier.get("kind") or "")
    if kind == "price":
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT trade_date, close FROM daily_quotes WHERE code=%s AND trade_date BETWEEN %s AND %s "
                "AND close IS NOT NULL ORDER BY trade_date",
                (code, plan_trade_date, today),
            )
            rows = [(r["trade_date"], float(r["close"])) for r in cur.fetchall()]
        if not rows:
            return FalsifierFacts(data_date=None)
        return FalsifierFacts(data_date=rows[-1][0], closes=tuple(rows))
    if kind == "leader_break":
        d = _latest_day_leq(conn, "limit_list_daily", today)
        if d is None or d < plan_trade_date:
            return FalsifierFacts(data_date=None)
        with conn.cursor(row_factory=dict_row) as cur:
            code0 = str(falsifier.get("leader_code"))
            cur.execute(
                "SELECT limit_status FROM limit_list_daily WHERE trade_date=%s AND code=%s",
                (d, code0),
            )
            row = cur.fetchone()
            # DEC-312 · 本票当日收盘涨跌与阴阳(`daily_quotes` 当日 vs 前一交易日收)
            cur.execute(
                "SELECT q.open, q.close, q.adj_factor AS af, p.close AS pc, p.adj_factor AS paf, s.name "
                "FROM daily_quotes q "
                "LEFT JOIN daily_quotes p ON p.code = q.code AND p.trade_date = "
                "(SELECT max(trade_date) FROM daily_quotes WHERE code = %s AND trade_date < %s) "
                "LEFT JOIN stocks s ON s.code = q.code WHERE q.code = %s AND q.trade_date = %s",
                (code0, d, code0, d),
            )
            q = cur.fetchone()
        pct = red = half = None
        if q and q.get("close") is not None and q.get("pc"):
            # 复权折算(除权日原始收盘比前收会假跌 · 两日复权因子都在才折)
            af, paf = q.get("af"), q.get("paf")
            ratio = (float(af) / float(paf)) if (af and paf) else 1.0
            pct = (float(q["close"]) * ratio / float(q["pc"]) - 1.0) * 100.0
        if q and q.get("close") is not None and q.get("open") is not None:
            red = float(q["close"]) < float(q["open"])
        from src.db.ignition import board_limit_pct_from_code

        bp = board_limit_pct_from_code(code0, str((q or {}).get("name") or ""))
        half = bp * 100.0 / 2.0 if bp else None
        return FalsifierFacts(
            data_date=d,
            limit_rows_on_day=True,
            leader_status=(str(row["limit_status"]) if row else None),
            leader_pct=pct,
            leader_red=red,
            leader_half_board_pct=half,
        )
    if kind == "cluster_count":
        d = _latest_day_leq(conn, "market_mainline_daily", today)
        if d is None or d < plan_trade_date:
            return FalsifierFacts(data_date=None)
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT n_up FROM market_mainline_daily WHERE trade_date=%s AND cluster_key=%s",
                (d, str(falsifier.get("cluster_key"))),
            )
            row = cur.fetchone()
            if not row:
                # 🔴 DEC-307 题材 = 线:下单夜抄的是旧概念码(10-26 前的页)⇒ 按那一行换成题材键再找(找不到才算「不在页」)
                ck0 = str(falsifier.get("cluster_key"))
                tk = resolve_theme_key(cur, ck0, d)
                if tk is None and not ck0.startswith("reason:"):
                    # 评审 M6:旧概念码换不出题材(当年那行是成员原因各异的包装)⇒ 无数据,不判「不在页 = 证伪」(不许误撤单)
                    return FalsifierFacts(data_date=None)
                if tk and tk != ck0:
                    cur.execute(
                        "SELECT n_up FROM market_mainline_daily WHERE trade_date=%s AND cluster_key=%s",
                        (d, tk),
                    )
                    row = cur.fetchone()
        return FalsifierFacts(
            data_date=d,
            mainline_rows_on_day=True,
            cluster_n_up=(int(row["n_up"]) if row and row["n_up"] is not None else None),
        )
    return FalsifierFacts(data_date=None)


def resolve_theme_key(cur: Any, cluster_key: str, d: date_type) -> str | None:
    """旧簇键 → 题材键(🔴 DEC-307):`reason:` 键原样;概念码 ⇒ 它最近一次落库那一行(≤ d)按 `market_theme.theme_key_of_row` 换算
    (并入的词簇 · 真名的题材词)· 找不到那一行 ⇒ d 那天标签「概念码:」里包着它的题材行 · 都没有 ⇒ None。`cur` 须 dict_row。"""
    from src.fetch.market_theme import CONCEPT_CODES_LABEL, theme_key_of_row

    if cluster_key.startswith("reason:"):
        return cluster_key.split("@", 1)[0]
    cur.execute(
        "SELECT cluster_key, cluster_name, labels FROM market_mainline_daily WHERE cluster_key=%s AND trade_date<=%s "
        "ORDER BY trade_date DESC LIMIT 1",
        (cluster_key, d),
    )
    row = cur.fetchone()
    if row:
        tk = theme_key_of_row(dict(row))
        if tk:
            return tk
    cur.execute(
        "SELECT cluster_key, labels FROM market_mainline_daily WHERE trade_date=%s ORDER BY rank",
        (d,),
    )
    for r in cur.fetchall():
        for lab in r.get("labels") or []:
            t = str(lab)
            if t.startswith(CONCEPT_CODES_LABEL) and cluster_key in t[
                len(CONCEPT_CODES_LABEL) :
            ].split("/"):
                return str(r["cluster_key"])
    return None


def check_falsifier_liveness(
    conn: Any, *, code: str, falsifier: dict[str, Any], as_of: date_type
) -> str:
    """写口活性核:条件在下单夜就已成立 / 指向不存在的簇 / 价明显写错 ⇒ raise(「死证伪」拒收).

    返回一句回执(登记了什么 · 拿什么数核过)。读不到数据不拒(warning + 回执说明)——
    拒收的举证责任在「明确错了」,不在「查不到」。
    """
    kind = str(falsifier["kind"])
    if kind == "price":
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT trade_date, close FROM daily_quotes WHERE code=%s AND trade_date<=%s AND close IS NOT NULL "
                "ORDER BY trade_date DESC LIMIT 1",
                (code, as_of),
            )
            row = cur.fetchone()
        if not row:
            return f"price 线 {falsifier['value']} 已登记(最新收盘读不到 · 未做活性核)"
        last_close, last_d = float(row["close"]), row["trade_date"]
        value = float(falsifier["value"])
        if abs(value - last_close) / last_close > PRICE_SANITY_BAND:
            raise ValueError(
                f"falsifier 价格线 {value} 离 {last_d} 收盘 {last_close:.2f} 超过 ±{PRICE_SANITY_BAND:.0%} —— 十有八九写错了价,拒收"
            )
        if falsifier["op"] == "close_below" and last_close < value:
            raise ValueError(
                f"falsifier「收盘跌破 {value}」在下单夜已成立({last_d} 收 {last_close:.2f} < {value})—— 死证伪拒收:线要在现价之下"
            )
        if falsifier["op"] == "close_above" and last_close > value:
            raise ValueError(
                f"falsifier「收盘站上 {value}」在下单夜已成立({last_d} 收 {last_close:.2f} > {value})—— 死证伪拒收:线要在现价之上"
            )
        return f"price 线 {value}({falsifier['op']} · 连续 {falsifier['consecutive_days']} 日)· 对照 {last_d} 收 {last_close:.2f} 活性 ✓"
    if kind == "leader_break":
        d = _latest_day_leq(conn, "limit_list_daily", as_of)
        if d is None:
            return "leader_break 已登记(`limit_list_daily` 无行 · 未做活性核)"
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT limit_status, limit_times FROM limit_list_daily WHERE trade_date=%s AND code=%s",
                (d, falsifier["leader_code"]),
            )
            row = cur.fetchone()
        if not row or str(row["limit_status"]) != "U":
            st = str(row["limit_status"]) if row else "不在涨停池"
            raise ValueError(
                f"falsifier 龙头 {falsifier['leader_code']} 在 {d} 未封板({st})—— 「龙头断板」下单夜已成立或龙头码写错,拒收"
            )
        return (
            f"leader_break 龙头 {falsifier['leader_code']}({d} U · {row['limit_times']} 板)活性 ✓"
        )
    # cluster_count
    d = _latest_day_leq(conn, "market_mainline_daily", as_of)
    if d is None:
        return "cluster_count 已登记(`market_mainline_daily` 无行 · 未做活性核)"
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT n_up FROM market_mainline_daily WHERE trade_date=%s AND cluster_key=%s",
            (d, falsifier["cluster_key"]),
        )
        row = cur.fetchone()
        if not row:
            cur.execute(
                "SELECT cluster_key, cluster_name FROM market_mainline_daily WHERE trade_date=%s ORDER BY rank LIMIT 12",
                (d,),
            )
            keys = " · ".join(f"{r['cluster_key']}({r['cluster_name']})" for r in cur.fetchall())
            raise ValueError(
                f"falsifier cluster_key {falsifier['cluster_key']!r} 不在 {d} 主线页 —— 抄原字面。当日簇:{keys}"
            )
    n_up = int(row["n_up"] or 0)
    min_n = int(falsifier["min_n_up"])
    if cluster_direction(falsifier) == CLUSTER_UP:
        # 🔴 R6(2026-11-16 · #1204)上行型的「当晚已成立」= 今晚已 ≥ N 家(20:14 立刻命中 = 假证伪)
        if n_up >= min_n:
            raise ValueError(
                f"falsifier「簇 {falsifier['cluster_key']} 封板 ≥ {min_n} 家(上行型)」在下单夜已成立({d} 已 {n_up} 家)"
                f"—— 死证伪拒收:上行型的线要写在今晚家数之上(> {n_up})"
            )
        return f"cluster_count 上行型 簇 {falsifier['cluster_key']}({d} {n_up} 家 < {min_n})活性 ✓"
    if n_up < min_n:
        raise ValueError(
            f"falsifier「簇 {falsifier['cluster_key']} 涨停家数 < {falsifier['min_n_up']}」在下单夜已成立({d} 仅 {n_up} 家)—— 死证伪拒收"
            "(庭的观察 / 否若是在等线走强,写上行型 direction:'up' —— 封板 ≥N 家即命中)"
        )
    return f"cluster_count 簇 {falsifier['cluster_key']}({d} {n_up} 家 ≥ {falsifier['min_n_up']})活性 ✓"


#: 系统切换收口的人裁章前缀 —— 不计「庭改尺」(那一刀是上线切换,不是同一个庭两晚两把尺)
#: 机器收口而非「庭两晚两把尺」的 court_ruling 前缀 —— 不算庭改尺(`falsifier_court_recut`)
#:   · `dec283_cutover`:DEC-283 上线 10-11 23:38 一刀收口旧庭买单
#:   · `LEG_TERMINAL_RULING_PREFIX`:`trade_plans.close_plan_if_legs_terminal` 腿级终态联动(#622 · 名下台账腿全终态 ⇒ 单随之收口 ·
#:     例「回踩窗失效:已离开点火位」)—— 10-18 周会 #958:本周 5 张「庭改尺」里 4 张是它(cbf0e22b / 01a02ec9 / e8942dd4 / 5c975b86)
LEG_TERMINAL_RULING_PREFIX = "腿级终态联动(#622"
SYSTEM_CUTOVER_RULING_PREFIXES: tuple[str, ...] = ("dec283_cutover", LEG_TERMINAL_RULING_PREFIX)


def _falsifier_hit(r: dict[str, Any]) -> bool:
    return str(r.get("veto_rule") or "").startswith(RULE_FALSIFIER)


def falsifier_evaluated(r: dict[str, Any]) -> bool:
    """这张带证伪的单是否**真被求值过**(纯函数 · 记分卡分母的唯一判据).

    真求值 = 最近一次 `falsifier_check.verdict` ∈ `EVALUATED_VERDICTS`,或已被证伪撤单(`veto_rule` 前缀)。
    🔴 `#877` ①(2026-10-11 周会):此前判据是「`falsifier_check` 非空」⇒ 执行日 15:25 那轮落的 `not_yet`
    也进了分母(周会实测真求值 1/6 而读数 1/15)。`no_data` 同理:求值器跑了但没拿到事实,不是「未命中」。
    """
    if _falsifier_hit(r):
        return True
    fc = r.get("falsifier_check") or {}
    return str(fc.get("verdict") or "") in EVALUATED_VERDICTS


def unevaluated_reason(r: dict[str, Any]) -> str | None:
    """没进分母的原因(纯函数):`not_yet` / `no_data` / `never_checked`(从没轮到求值)· 真求值过的返 None."""
    if falsifier_evaluated(r):
        return None
    fc = r.get("falsifier_check") or {}
    v = str(fc.get("verdict") or "")
    return v if v else "never_checked"


#: 「同一夜」收口的开盘界(北京):建单那一夜里、开盘前就被庭自己收口 = 同一场庭当晚改写,不是「两晚两把尺」
SAME_NIGHT_OPEN = _dt_time(9, 15)


def _same_court_night(created_at: Any, ruling_at: Any) -> bool:
    """人裁章与建单是同一夜(同一庭日 · `court_day` 18:00 翻转)、且早于次日开盘(纯函数)· 任一缺 ⇒ False(退回旧判法 · 不放过).

    评审 2026-10-26 ⑦:原写法按「同一北京日」判,DEC-269 之前庭 23:00 开、写库跨 0 点的那几夜(09-28 ~ 10-06)会漏;
    庭日单一真相是 `time_utils.court_day`。

    2026-10-25 周会 `#1006` ②:庭日 10-20 / 10-21 两夜 9 张「庭改尺」全是同一场庭建单后 10 分钟内、开盘前,
    因作战计划写口「同一线 ≤2」并线收口改走梯队(人裁章「同庭收口:作战计划写口机器并线、同一线 ≤2 …」)——
    那是同一夜的改写,DEC-235 要抓的是隔夜改尺。按文字前缀排除会脆(庭每晚措辞不同),按时刻判。
    """
    if created_at is None or ruling_at is None:
        return False
    bj = _dt_timezone(_dt_timedelta(hours=8))
    try:
        c = created_at.astimezone(bj) if created_at.tzinfo else created_at.replace(tzinfo=bj)
        a = ruling_at.astimezone(bj) if ruling_at.tzinfo else ruling_at.replace(tzinfo=bj)
    except AttributeError:
        return False
    from src.core.time_utils import court_day

    cd = court_day(c)
    if court_day(a) != cd or a < c:
        return False
    return a.date() == cd or a.time() < SAME_NIGHT_OPEN


def falsifier_court_recut(r: dict[str, Any]) -> bool:
    """庭改尺撤单(纯函数 · `court_recut_n` 的唯一判据):带证伪的单在到期日之前被庭以人裁章收口(`expired`),
    且证伪没命中(无 `veto_rule`)—— 同一个庭两晚两把尺(DEC-235 要治的病 · 目标 0)."""
    cra = r.get("court_ruling_at")
    exp = r.get("expiry")
    return (
        bool(r.get("falsifier"))
        and r.get("status") == "expired"
        and cra is not None
        and exp is not None
        and cra.date() < exp
        and not r.get("veto_rule")
        # 系统切换收口(DEC-283 上线 10-11 23:38 · 11 张旧庭买单一刀 `court_dispose`)不是「庭两晚两把尺」
        and not str(r.get("court_ruling") or "").startswith(SYSTEM_CUTOVER_RULING_PREFIXES)
        # 同一夜开盘前的收口(建单当夜 · 写口并线)不是「两晚两把尺」(#1006 ②)
        and not _same_court_night(r.get("created_at"), cra)
    )


def falsifier_scorecard(conn: Any, *, days: int = 28) -> dict[str, Any]:
    """周会 §2「下单夜证伪命中率」(DEC-235 c)· 只对买入侧 · 数字由这里算,LLM 只 echo.

    三个读数各念各的,**不合并**:
    - `hit_n / evaluated_n`:证伪次晚(或窗内)命中率 —— 校准庭写证伪的质量(分母判据 `falsifier_evaluated`);
    - `court_recut_n`:带证伪却被庭在到期前以人裁章收口且证伪未命中 = **庭改尺撤单**(目标 0 · 每行带
      `court_recut` 标记,逐张点名不用重跑 SQL · `#877` ②);
    - `required_missing_n`:该带证伪而没带的 `theme_ignition` 庭单(写口拒收后应恒 0 · 非 0 = 写口被绕过)。
    """
    d = max(1, min(int(days), 180))
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT tp.plan_id::text AS plan_id, tp.trade_date, tp.code, s.name, tp.origin, tp.status, tp.expiry,
                   tp.veto_rule, tp.court_ruling_at, tp.court_ruling, tp.falsifier, tp.falsifier_check, tp.created_at,
                   d.realize_basis
            FROM trade_plans tp
            LEFT JOIN stocks s ON s.code = tp.code
            LEFT JOIN decisions d ON d.decision_id = tp.source_decision_id
            WHERE tp.side IN ('buy','add') AND tp.trade_date >= CURRENT_DATE - %s
            ORDER BY tp.trade_date DESC, tp.code
            """,
            (d,),
        )
        rows = [dict(r) for r in cur.fetchall()]
    with_f = [r for r in rows if r.get("falsifier")]
    hit = [r for r in with_f if _falsifier_hit(r)]
    # 🔴 2026-10-04 全链演练修复项 9(`#805`):分母只算**真被求值过**的单。
    #    单日有效的带证伪买单 15:25 先过期、20:14 求值轮已看不到它 ⇒ falsifier_check 恒 null;
    #    原先照样进分母 ⇒ 命中率被压向 0,记分卡至今没有一个已求值样本却印着「0%」。
    # 🔴 `#877` ①(2026-10-11):`#805` 的判据「falsifier_check 非空」仍把 `not_yet` / `no_data` 算成已求值
    #    ⇒ 判据收到 `falsifier_evaluated`(verdict ∈ hit / clear · 或已证伪撤单)。
    evaluated = [r for r in with_f if falsifier_evaluated(r)]
    unevaluated_by_reason: dict[str, int] = {}
    for r in with_f:
        why = unevaluated_reason(r)
        if why is not None:
            unevaluated_by_reason[why] = unevaluated_by_reason.get(why, 0) + 1
    recut = [r for r in with_f if falsifier_court_recut(r)]
    required_missing = [
        r
        for r in rows
        if not r.get("falsifier")
        and r.get("trade_date") is not None
        and r["trade_date"] >= FALSIFIER_REQUIRED_SINCE
        and falsifier_required(
            side="buy", origin=str(r.get("origin") or ""), realize_basis=r.get("realize_basis")
        )
    ]
    by_kind: dict[str, dict[str, int]] = {}
    for r in with_f:
        k = str((r.get("falsifier") or {}).get("kind") or "?")
        b = by_kind.setdefault(k, {"n": 0, "hit": 0})
        b["n"] += 1
        if _falsifier_hit(r):
            b["hit"] += 1

    def _row(r: dict[str, Any]) -> dict[str, Any]:
        fc = r.get("falsifier_check") or {}
        return {
            "plan_id": r["plan_id"][:8],
            "trade_date": r["trade_date"].isoformat(),
            "code": r["code"],
            "name": r.get("name"),
            "kind": (r.get("falsifier") or {}).get("kind"),
            "text": (r.get("falsifier") or {}).get("text"),
            "status": r.get("status"),
            "veto_rule": r.get("veto_rule"),
            "last_check": fc.get("verdict") or ("hit" if _falsifier_hit(r) else "unevaluated"),
            "last_check_date": fc.get("data_date"),
            # `#877`:逐行标出它进没进命中率分母、算不算庭改尺 —— 两个计数都能逐张点名,不必重跑 SQL
            "evaluated": falsifier_evaluated(r),
            "court_recut": falsifier_court_recut(r),
            "expiry": r["expiry"].isoformat() if r.get("expiry") else None,
            "court_ruling_at": r["court_ruling_at"].isoformat()
            if r.get("court_ruling_at")
            else None,
        }

    return {
        "days": d,
        "buy_plans_n": len(rows),
        "with_falsifier_n": len(with_f),
        "evaluated_n": len(evaluated),
        "unevaluated_n": len(with_f) - len(evaluated),
        "unevaluated_by_reason": unevaluated_by_reason,
        "hit_n": len(hit),
        # 分母 = 真求值(未求值 ≠ 未命中 · n/a 与 0 分开)
        "hit_rate_pct": (round(100.0 * len(hit) / len(evaluated), 1) if evaluated else None),
        "court_recut_n": len(recut),
        "required_missing_n": len(required_missing),
        "by_kind": by_kind,
        "rows": [_row(r) for r in with_f],
        "required_missing_rows": [_row(r) for r in required_missing],
        "required_since": FALSIFIER_REQUIRED_SINCE.isoformat(),
        "note": (
            "DEC-235 · 三个读数各念各的不合并:hit_rate 校准的是庭写证伪的质量(次晚就命中 = 条件写得太近或下单夜已可算)"
            f"· 分母 = evaluated_n(最近一次判词 ∈ {'/'.join(EVALUATED_VERDICTS)} 或已证伪撤单 · 行内 `evaluated`);"
            "unevaluated_n = 没拿到命中否结论的单(not_yet 执行日尚无收盘 / no_data 表没写 / never_checked 过期前没轮到 · "
            "拆在 unevaluated_by_reason),照实念、不当未命中;"
            "court_recut_n = 带证伪却被庭在到期前改尺撤单(目标 0 · 非 0 按行内 `court_recut=true` 逐张点名);"
            f"required_missing_n 只数 trade_date ≥ {FALSIFIER_REQUIRED_SINCE.isoformat()} 的单,应恒 0(写口拒收 · 非 0 = 写口被绕过);"
            "之前的 theme_ignition 单本来没有这一列,不算违规。with_falsifier_n < 10 只报趋势。"
        ),
    }


__all__ = [
    "CLUSTER_DIRECTIONS",
    "CLUSTER_UP",
    "EVALUATED_VERDICTS",
    "FALSIFIER_KINDS",
    "FALSIFIER_REQUIRED_BASES",
    "FALSIFIER_REQUIRED_ORIGINS",
    "FALSIFIER_REQUIRED_SINCE",
    "MAX_CONSECUTIVE_DAYS",
    "PRICE_OPS",
    "RULE_FALSIFIER",
    "FalsifierFacts",
    "FalsifierVerdict",
    "check_falsifier_liveness",
    "cluster_direction",
    "falsifier_brief",
    "falsifier_court_recut",
    "falsifier_evaluated",
    "falsifier_required",
    "falsifier_scorecard",
    "judge_falsifier",
    "load_falsifier_facts",
    "normalize_falsifier",
    "unevaluated_reason",
]
