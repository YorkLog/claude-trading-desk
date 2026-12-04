"""成交事实的正口 + 记分换尺日(重大修复 W8 第 2 / 3 组 · DEC-338 · 2026-11-23).

## 它治什么

一笔成交的价、量、时刻原先有三个出处,各记分读口各取一个(`inventory/A2` §8 R08 · R09 · R17):

| 出处 | 谁写 | 什么时候有值 |
|---|---|---|
| `decisions.update_log[]` 里 `audit='dec128_execution'` 那一条的 `fill_price` / `quantity_shares` / `executed_at` | 记账唯一一条路 `src/db/execution_book.book_execution`(三个入口:MCP `record_execution` · 指令过快核即时成交 · 挂单扫 `desk_auto_fill`) | **每一笔成交都有**(人执行期用户回报 · 直接成交期机器记 · 两个纪元都写);冲正打 `voided_at`,不删 |
| `desk_directives.fill_price` / `filled_at` | 同一事务里 `execution_book.mark_directive_filled` 镜像一份(只对作战台指令 · 写失败只 warning 不拖垮记账);冲正清空 | 只在直接成交期(迁移 0331 起 · 2026-11-12)的指令上有 |
| `decisions.source_chain->>'price'` | 决策写口照写入参的价 | 对作战台指令 = **指令价 / 限价**,不是成交价;只有成交事实类决策(`decision_class='execution'` · 旧「成交事实路」· 最后一行 2026-11-06)上它才是成交价 |

生产只读核(2026-11-23 · 近 30 日):指令 71 张里 7 张有执行条目,`desk_directives.fill_price` 只有直接成交期那 1 张有值且与执行条目逐笔相同;
7 张的 `source_chain.price` 全部 ≠ 成交价(= 指令价);成交事实类决策 5 行 · 都没有执行条目。

## 正口(取谁 · 为什么)

**执行条目 > 指令账镜像 > 成交事实类决策的 `source_chain.price`**:执行条目是账户真正按它记了持仓与现金的那一笔(`book_execution`
拿同一个价写 holdings / cash_ledger),两个纪元都有、冲正可追;指令账那两列是同事务的镜像(会缺 · 不会更准);
`source_chain.price` 只在成交事实类决策上当成交价用。两处都有值而差 ≥ `PRICE_TOL` ⇒ 仍取执行条目,`conflict=true` 并把两个值都列出来(不静默取平均)。
指令决策的 `source_chain.price` 不进成交候选(那是限价)。

## 记分换尺日 `SCORE_RULER_SINCE`

W8 把记分的尺从「夜里的名单与规则」换到「当天盘面」(机会账 · 夜里结算 · 读数用没用账),并把五处「之后表现」从未复权原价换到前向收益助手
(`src/db/forward_returns.py`)。**同一个日子**在各读口里有两种用法:
- 买入侧新口径的分母只认这一天起的行(已退役的旧 `initiative_kind` 四值 `list` / `bench_sub` / `line_new_first` / `override` 与这天之前的买入行不进);
- 落库的「之后表现」(三段账 tN · 放量哨 tN)从这一天的基准日起走助手,之前的行不重算。
施工时定为下一个交易日;**部署晚于它 ⇒ 改这一处**(读口返回的口径句与 `config/data_dictionary.yaml` 的列说明都引它)。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from psycopg.rows import dict_row

from src.core.time_utils import _CN_TZ  # noqa: PLC2701

#: 记分换尺日(见模块头 · DEC-338 · 施工时定 2026-11-24 = 2026-11-23 之后的第一个交易日)
SCORE_RULER_SINCE = date(2026, 11, 24)
#: 停产的买入主动性分类(W4d · 历史行还在 · 新口径分母不认)
RETIRED_BUY_INITIATIVES: tuple[str, ...] = ("list", "bench_sub", "line_new_first", "override")
#: 两处成交价算「一致」的容差(元 · 半厘)
PRICE_TOL = 0.0005
#: 二十一类入场归回三种入口(W0-SPEC 行为表三末 · 机会账 / 自评 / 周会的分组键 · 主会话 2026-11-23 把 `catch_up` 改归当天买)
ENTRY_DOOR_OF: dict[str, str] = {
    **dict.fromkeys(
        (
            "tail_confirm",
            "reseal",
            "absorb",
            "breakout_midway",
            "launch_second",
            "catch_up",
            "ice_repair_first",
            "event_first_day",
            "first_seal",
            # DEC-341 新类:恐慌日抗跌核心 · 跷跷板另一头 · 控线腾空间都是当天看形态当天买
            "panic_resilient_core",
            "seesaw_other_side",
            "line_control",
        ),
        "same_day",
    ),
    **dict.fromkeys(
        (
            "leader_dip",
            "first_board_pullback",
            "weak_to_strong",
            "leader_second_wave",
            "core_trend",
            # DEC-341 新类:突破后回踩确认 · 超跌止跌(有新催化)都是「先有一次形态、再等确认」
            "breakout_pullback",
            "oversold_reversal",
        ),
        "next_day_confirm",
    ),
    "line_basket_etf": "line_not_stock",
    # DEC-341:恐慌日宽基 = 买指数不买票
    "panic_index_etf": "line_not_stock",
}
ENTRY_DOOR_CN: dict[str, str] = {
    "same_day": "当天买",
    "next_day_confirm": "次日分歧后的确认",
    "line_not_stock": "买线不买票",
}
SOURCES: tuple[str, ...] = ("update_log", "desk_directives", "source_chain")
SOURCE_CN: dict[str, str] = {
    "update_log": "执行条目(decisions.update_log · dec128_execution)",
    "desk_directives": "指令账成交列(desk_directives.fill_price)",
    "source_chain": "成交事实类决策(decisions.source_chain.price · decision_class=execution)",
}

#: 决策行与指令行任一在就出一行(指令账理应都有决策行;两边各缺一种的历史 / 造数行照样取得到)
_SQL = """
WITH ids AS (SELECT DISTINCT unnest(%(ids)s::uuid[]) AS id)
SELECT ids.id::text AS did, d.decision_class, d.actually_executed, d.voided_at, d.decision_date,
       d.source_chain ->> 'price' AS sc_px,
       (SELECT e FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
         WHERE e ->> 'audit' = 'dec128_execution' AND e ->> 'voided_at' IS NULL
         ORDER BY COALESCE(e ->> 'recorded_at', e ->> 'executed_at') DESC NULLS LAST LIMIT 1) AS entry,
       dd.fill_status, dd.fill_price AS dd_px, dd.filled_at AS dd_at
  FROM ids
  LEFT JOIN decisions d ON d.decision_id = ids.id
  LEFT JOIN desk_directives dd ON dd.decision_id = ids.id
 WHERE d.decision_id IS NOT NULL OR dd.decision_id IS NOT NULL
"""


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x and x > 0 else None


def _ts(v: Any) -> datetime | None:
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=_CN_TZ)
    if isinstance(v, str) and v:
        try:
            t = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return None
        return t if t.tzinfo else t.replace(tzinfo=_CN_TZ)
    return None


def pick_fill(cands: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """纯函数:{出处: {price, shares?, filled_at?}} ⇒ 正口一行(取谁见模块头).

    返回 {price, shares, filled_at, source, candidates: {出处: 价}, conflict, why}:
    一个出处都没有 ⇒ price None + why「没有成交记录」(不是 0);两处价差 ≥ `PRICE_TOL` ⇒ conflict=true(仍按优先序取)。
    """
    have = {k: v for k, v in cands.items() if v and _f(v.get("price")) is not None}
    prices = {k: _f(v.get("price")) for k, v in have.items()}
    if not have:
        return {
            "price": None,
            "shares": None,
            "filled_at": None,
            "source": None,
            "candidates": {},
            "conflict": False,
            "why": "没有成交记录(三个出处都没有值)",
        }
    src = next(k for k in SOURCES if k in have)
    vals = [p for p in prices.values() if p is not None]
    conflict = len(vals) >= 2 and (max(vals) - min(vals)) >= PRICE_TOL
    shares = next(
        (_f(have[k].get("shares")) for k in SOURCES if k in have and _f(have[k].get("shares"))),
        None,
    )
    filled_at = next(
        (
            _ts(have[k].get("filled_at"))
            for k in SOURCES
            if k in have and _ts(have[k].get("filled_at"))
        ),
        None,
    )
    return {
        "price": prices[src],
        "shares": shares,
        "filled_at": filled_at,
        "source": src,
        "candidates": prices,
        "conflict": conflict,
        "why": (
            "出处之间价不一致 ⇒ 取" + SOURCE_CN[src] + "(账户按它记的持仓与现金)"
            if conflict
            else None
        ),
    }


def candidates_of(row: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """纯函数:`_SQL` 一行 ⇒ 三个出处各自的 {price, shares, filled_at}(没有的不列)."""
    out: dict[str, dict[str, Any]] = {}
    e = row.get("entry")
    if isinstance(e, Mapping):
        out["update_log"] = {
            "price": e.get("fill_price"),
            "shares": e.get("quantity_shares"),
            "filled_at": e.get("executed_at") or e.get("recorded_at"),
        }
    if row.get("fill_status") == "filled" and row.get("dd_px") is not None:
        out["desk_directives"] = {"price": row.get("dd_px"), "filled_at": row.get("dd_at")}
    if (
        row.get("decision_class") == "execution"
        and row.get("actually_executed")
        and row.get("voided_at") is None
        and _f(row.get("sc_px")) is not None
    ):
        out["source_chain"] = {"price": row.get("sc_px"), "filled_at": row.get("decision_date")}
    return out


def fill_facts(conn: Any, decision_ids: Iterable[str]) -> dict[str, dict[str, Any]]:
    """一批决策 ⇒ {decision_id: 正口一行}(见 `pick_fill`)· 决策不存在的不出键 · 只读."""
    ids = sorted({str(x) for x in decision_ids if x})
    if not ids:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL, {"ids": ids})
        rows = [dict(r) for r in cur.fetchall()]
    return {str(r["did"]): pick_fill(candidates_of(r)) for r in rows}


def price_of(facts: Mapping[str, Mapping[str, Any]], did: Any) -> float | None:
    """便利:正口里这一笔的成交价(没有 ⇒ None)."""
    v = facts.get(str(did)) if did is not None else None
    p = (v or {}).get("price")
    return float(p) if isinstance(p, (int, float, Decimal)) else None


# ══════════════ 「之后表现」的记分读口入口(W8 第 3 组 · 换尺:未复权原价 → 前向收益助手)══════════════

#: 前向收益助手的格 → 记分读口的格(百分数 · +0.44 = +0.44%)
AFTER_COLS: dict[str, str] = {
    "ret_px_c0": "rc",
    "ret_px_o1": "o1",
    "ret_px_c1": "t1",
    "ret_px_c3": "t3",
    "ret_px_c5": "t5",
}
#: 收盘基价那一行(`forward_returns_daily`)的格 → 同名记分格
CLOSE_BASE_COLS: dict[str, str] = {
    "ret_c0_o1": "o1",
    "ret_c0_c1": "t1",
    "ret_c0_c3": "t3",
    "ret_c0_c5": "t5",
}
#: 记分读口返回的口径句(换尺那一天起 · 各读口原样带出)
AFTER_BASIS = (
    "之后表现 = 前向收益助手(`src/db/forward_returns.py` · 复权只用 adj_factor 比值 · 「第 N 日」按交易日历数 · "
    "那一天停牌那一格空、不顺延 · 次日一字 / 停牌 o1_buyable=false · 判不出 ⇒ o1_buyable 为空、原因进 gaps · "
    "ETF 读场内日线 etf_daily_quotes、未复权〔gaps 带 adj: etf_unadjusted〕)· "
    f"{SCORE_RULER_SINCE} 起换尺(原为未复权收盘 · 这只票自己的行序)"
)


def _pct(x: Any) -> float | None:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return round(v * 100.0, 4) if v == v else None


def after_returns(
    conn: Any, code: str, trade_date: date, price: Any, *, as_of: datetime | None = None
) -> dict[str, Any]:
    """盘中某一刻的价 ⇒ 之后表现(百分数)· 只经 `forward_returns.forward_from_price`(W0-SPEC §1.11 · 不各算各的).

    返回 {rc, o1, t1, t3, t5, o1_buyable, o1_unbuyable_why, gaps}:`gaps` 是助手原样的原因(读方原样带出 · 不写死全集);
    价缺 / 非正 / 那天不是交易日(助手抛 ValueError)⇒ 五格空 + `gaps={"base": <原因>}`,不报错、不当 0。
    这个码当日根本没有基价行(`no_base_row`)⇒ 买不买得到由助手判成「判不出」(`o1_buyable=None` · `gaps['o1_buyable']` 写原因 ·
    W8 回修 H2 在助手那一层治,这里原样带);ETF 由助手读场内日线(未复权 · `gaps['adj']`)。
    """
    empty: dict[str, Any] = dict.fromkeys(AFTER_COLS.values())
    if _f(price) is None:
        return {**empty, "o1_buyable": None, "o1_unbuyable_why": None, "gaps": {"base": "no_price"}}
    from src.db.forward_returns import forward_from_price

    try:
        fw = forward_from_price(conn, str(code), trade_date, float(price), as_of=as_of)
    except ValueError as e:
        return {
            **empty,
            "o1_buyable": None,
            "o1_unbuyable_why": None,
            "gaps": {"base": f"not_computable: {e!s:.80}"},
        }
    out: dict[str, Any] = {v: _pct(fw.get(k)) for k, v in AFTER_COLS.items()}
    out["o1_buyable"] = fw.get("o1_buyable")
    out["o1_unbuyable_why"] = fw.get("o1_unbuyable_why")
    out["gaps"] = dict(fw.get("gaps") or {})
    return out


def close_base_returns(conn: Any, code: str, trade_date: date) -> dict[str, Any]:
    """当日收盘为基价 ⇒ 之后表现(百分数)· 读前向收益表 `forward_returns_daily` 那一行(作业 20:35 建 · 补算近 10 日).

    那一行还没有(作业没跑到 · 那天这只票停牌不出行)⇒ 四格空 + `o1_buyable=None` + `gaps={"base": "no_forward_row"}`(不是 0 ·
    不是「次日买不到」)。🔴 ETF 走这条路仍是空:建表作业 `forward_returns.build` 只读 `daily_quotes`、不建 ETF 行
    (W8 回修 H2 只扩了盘中某价起算的 `after_returns` 那条路)。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT * FROM forward_returns_daily WHERE trade_date = %s AND code = %s",
            (trade_date, str(code)),
        )
        r = cur.fetchone()
    if not r:
        return {
            **dict.fromkeys(CLOSE_BASE_COLS.values()),
            "rc": None,
            "o1_buyable": None,
            "o1_unbuyable_why": None,
            "gaps": {"base": "no_forward_row"},
        }
    out: dict[str, Any] = {v: _pct(r.get(k)) for k, v in CLOSE_BASE_COLS.items()}
    out["rc"] = None  # 收盘基价到当日收盘 = 0 那一格没有意义 ⇒ 空(不是 0)
    out["o1_buyable"] = r.get("o1_buyable")
    out["o1_unbuyable_why"] = r.get("o1_unbuyable_why")
    out["gaps"] = dict(r.get("gaps") or {})
    return out


__all__ = [
    "AFTER_BASIS",
    "AFTER_COLS",
    "CLOSE_BASE_COLS",
    "ENTRY_DOOR_CN",
    "ENTRY_DOOR_OF",
    "PRICE_TOL",
    "RETIRED_BUY_INITIATIVES",
    "SCORE_RULER_SINCE",
    "SOURCES",
    "SOURCE_CN",
    "after_returns",
    "candidates_of",
    "close_base_returns",
    "fill_facts",
    "pick_fill",
    "price_of",
]
