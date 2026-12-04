"""成员表两列 · 线内买谁的标记(全盘复盘 12-03 · 批 2 路 B · 行为表 B-2 · 设计稿第 3 层 5.2 · 0-LLM · 只是读数 · 不拦).

## 它治的病

设计稿第 3 层 5.2「线内买谁」:题材线里先买**近 1 ~ 3 日封过板**的龙头与前排(回踩类买点 ① ② ③ ⑥ ⑯);没封过板的前排、
板块前排与有趋势的中军只走「趋势回踩」⑩;跟风不买。成员表里原来没有这两样标记,执行官排序要自己翻涨停池,必答 ② 的范围
(`tactic_events.scope_fit` · B-10)读成员表 `entry_fit` 读到的永远是空(当「不限」)。

## 两列(迁移 0356 · `line_member_tick`)

| 列 | 定义 | 读不到 |
|---|---|---|
| `sealed_recent` | 前 `SEALED_RECENT_TD` 个已收盘交易日里收盘封过涨停(`limit_list_daily.limit_status='U'` · 收盘口径 · 不含当天盘中) | 窗里某一天涨停池没落库 / 交易日历不够 ⇒ 没找到封板的票写 NULL(`cell_missing.sealed_recent = not_collected` + `_why`);找到封板的照写 true |
| `entry_fit` | 这只票当下能走的入场类别键(`opportunity_ledger.ENTRY_CLASSES` 的键 · 不是圈号字符)· 规则见 `judge_entry_fit` | 角色判不了 / 对象类别与封板都判不了 ⇒ NULL(`cell_missing.entry_fit = unknown` + `_why`)· 只是 ⑩ 判不了(跨日读数缺)⇒ 不给 ⑩ 并在 `_why.entry_fit` 写明 |

- 角色用路 A 闭集(`member_facts.ROLES_CLOSED`);退役值(`elastic` / `catch_up`)与 `unknown` 一样算判不了(NULL)。
- 「当下打法表档位」不进这一列:哪本账开、点名哪些对象由 B-10 的范围(`tactic_events.split_pool` · `scope_fit`)读打法表另核 ——
  这一列只回答「这只票本身能走哪几类」(证据不设闸 · 两处各管一半,不叠成第二道闸)。
- 跨日读数(`above_rising_ma20` · 路 A C1)先读成员表同一行(路 A 写方在同一拍拼上),这一行没有 ⇒ 读 `cross_day_readings.cross_day_for`
  同一份夜里读数(分钟盯盘的趋势回踩也读它)。

## 谁调

`intraday_readings_job.build_tick_facts`:成员表这一拍写完之后、同一个作业事务里补这一拍(另一层保存点 · 失败只记 `entry_fit_error`、
成员表照留)⇒ 战术事件 / 分钟盯盘读到这一拍的成员行时两列已经在(作业出口才提交 · 读方看不到「有行没两列」的中间态)。

⚠️ 读数不是闸(红线 8):`entry_fit` 只决定 ② 买点升不升必答(范围外照进定时一页 · 照推不静默)。
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.fetch.line_facts import NOT_COLLECTED, UNKNOWN, WHY_KEY, recent_trading_days

logger = get_logger("fetch")

TABLE = "line_member_tick"

#: 近几个已收盘交易日封过板算 `sealed_recent`(行为表 B-2「近 1 ~ 3 个交易日」· 设计稿第 3 层 5.2 · B 类起步值 · 五件见 B-2 回执 ④)
SEALED_RECENT_TD = 3
#: 封过板认哪一种涨停池记录:收盘封住(`limit_list_daily.limit_status`:U 收盘涨停 · Z 炸板 · D 跌停)
SEALED_STATUS = "U"
#: 题材线一类的对象(原因词线 · 题材簇)—— 「题材线已封过板的龙头前排」那一支只认它们(`line_facts.OBJECT_KINDS` 的前两种)
THEME_KINDS: tuple[str, ...] = ("reason", "cluster")
#: 板块对象
BOARD_KIND = "board"
#: 龙头与前排
FRONT_ROLES: tuple[str, ...] = ("leader", "front")
#: 题材线近几日封过板的龙头前排能走的回踩类(① 分歧低吸 · ② 首板后回踩 · ③ 弱转强 · ⑥ 开盘后第一次回踩承接 · ⑯ 突破后回踩)
FIT_SEALED_THEME_FRONT: tuple[str, ...] = (
    "leader_dip",
    "first_board_pullback",
    "weak_to_strong",
    "absorb",
    "breakout_pullback",
)
#: 趋势回踩 ⑩(B-5 改名「趋势回踩」· 键沿用 `core_trend` · 闭集 21 类不增不减)
FIT_TREND: tuple[str, ...] = ("core_trend",)
#: 🔴 主会话裁定(12-03 · 路 B 回执 §7 第 1 条 · 设计稿 A-6「回封窗算买得到」):龙头与前排的 `entry_fit` 一律含 ⑤ 回封窗
#:   (回封窗当下成不成立由成员表那一格 `buyability='reseal_window'` 判 · 这一列只说「它能走这一类」)· 中军 / 跟风不含
FIT_RESEAL: tuple[str, ...] = ("reseal",)
#: 本模块在 `cell_missing` 里管的两个键(只动这两个 · 其余键与 `_why` 里别的列原样留)
OWN_COLS: tuple[str, ...] = ("sealed_recent", "entry_fit")


# ═════════════════════════════ 纯函数 ═════════════════════════════


def line_kind_of(row: Mapping[str, Any]) -> str | None:
    """成员行的角色是对着哪一类对象排的(纯函数)⇒ reason / cluster / board / None(认不出).

    与成员表写方(`member_facts.compute_member_rows`)排角色的先后同一个顺序:有归属线 ⇒ 对着原因词线排(含模型改写);
    没有归属线而角色来自簇的核心池或模型对簇的改写 ⇒ 簇;都没有、机器按所在板块排 ⇒ 板块。"""
    if row.get("line_key"):
        return "reason"
    basis = str(row.get("role_basis") or "")
    if basis in ("pool", "model") and row.get("cluster_key"):
        return "cluster"
    if basis == "machine" and row.get("board_keys"):
        return BOARD_KIND
    return None


def sealed_recent_of(code: str, read: Mapping[str, Any]) -> bool | None:
    """一只票的 `sealed_recent`(纯函数):窗里封过 ⇒ True;窗里有一天读不到 ⇒ None(判不了 · 不当没封过);其余 ⇒ False."""
    if str(code) in (read.get("codes") or ()):
        return True
    if read.get("missing"):
        return None
    return False


def _trend_of(cross_day: Mapping[str, Any] | None) -> bool | None:
    v = (cross_day or {}).get("above_rising_ma20")
    return v if isinstance(v, bool) else None


def _trend_part(who: str, cross_day: Mapping[str, Any] | None) -> tuple[list[str], str, bool]:
    """⑩ 那一支 ⇒ (类别, 依据, ⑩ 判不了)."""
    trend = _trend_of(cross_day)
    if trend is True:
        return list(FIT_TREND), f"{who} · 站上上行 MA20 ⇒ 只走趋势回踩 ⑩", False
    if trend is False:
        return [], f"{who} · 没站上上行 MA20(跨日读数)⇒ 不给 ⑩", False
    return [], f"{who} · 跨日读数缺(above_rising_ma20 空)⇒ ⑩ 判不了 · 不给", True


def _judge(
    role: str | None,
    line_kind: str | None,
    sealed_recent: bool | None,
    cross_day: Mapping[str, Any] | None,
) -> tuple[list[str] | None, str, bool]:
    """`judge_entry_fit` 的本体 ⇒ (类别键列表 · None = 判不了, 一句依据, 只是 ⑩ 判不了) · 龙头 / 前排的结果再并 ⑤ 回封窗."""
    fit, why, partial = _judge_base(role, line_kind, sealed_recent, cross_day)
    if fit is not None and str(role or "") in FRONT_ROLES:
        fit = [*fit, *(k for k in FIT_RESEAL if k not in fit)]
        why = f"{why} · 龙头前排另含 ⑤ 回封窗"
    return fit, why, partial


def _judge_base(
    role: str | None,
    line_kind: str | None,
    sealed_recent: bool | None,
    cross_day: Mapping[str, Any] | None,
) -> tuple[list[str] | None, str, bool]:
    """B-2 原表那几支(① ② ③ ⑥ ⑯ · ⑩)⇒ (类别键列表 · None = 判不了, 一句依据, 只是 ⑩ 判不了)."""
    from src.fetch.member_facts import ROLES_CLOSED

    r = str(role or "")
    if not r or r == "unknown" or r not in ROLES_CLOSED:
        who = "空" if not r else f" {r} "
        return None, f"角色{who}判不了(路 A 闭集外 / unknown)⇒ entry_fit 判不了", False
    if r == "follower":
        return [], "跟风 ⇒ 不买(空)", False
    if r == "core":
        return _trend_part("中军", cross_day)
    if r not in FRONT_ROLES:  # 闭集里只剩龙头 / 前排;闭集日后加值 ⇒ 判不了(不猜)
        return None, f"角色 {r} 不在 B-2 的分支里 ⇒ 判不了", False
    if line_kind == BOARD_KIND:
        return _trend_part("板块前排", cross_day)
    if line_kind in THEME_KINDS:
        if sealed_recent is True:
            return (
                list(FIT_SEALED_THEME_FRONT),
                f"题材线 · 近 {SEALED_RECENT_TD} 日封过板的龙头前排 ⇒ ① ② ③ ⑥ ⑯",
                False,
            )
        if sealed_recent is False:
            return _trend_part(f"题材线 · 近 {SEALED_RECENT_TD} 日没封过板的前排", cross_day)
        return (
            None,
            f"题材线 · 近 {SEALED_RECENT_TD} 日封没封过板读不到 ⇒ 五类与 ⑩ 分不出 · 判不了",
            False,
        )
    if sealed_recent is False:
        return _trend_part("没封过板的前排(对象类别认不出)", cross_day)
    return None, "对象类别认不出(题材线 / 板块)且近几日封过板或读不到 ⇒ 判不了", False


# rule:desk.pass_must_record
def judge_entry_fit(
    role: str | None,
    line_kind: str | None,
    sealed_recent: bool | None,
    cross_day: Mapping[str, Any] | None,
) -> tuple[list[str] | None, str]:
    """这只票当下能走的入场类别(纯函数 · 行为表 B-2)⇒ (类别键列表 · None = 判不了, 一句依据).

    - 角色 `unknown` / 空 / 不在路 A 闭集(退役的 `elastic` · `catch_up`)⇒ None;
    - 跟风 ⇒ [](不买);
    - 中军 ⇒ 有趋势(`above_rising_ma20`)⇒ [⑩],否则 [];
    - 龙头 / 前排:题材线(原因词线 · 簇)∧ 近几日封过板 ⇒ ① ② ③ ⑥ ⑯;没封过板 ⇒ 有趋势才 [⑩];板块的 ⇒ 有趋势才 [⑩];
      判得出时一律再含 ⑤ 回封窗(主会话裁定 · 设计稿 A-6)
      (板块那一支不看封没封过);题材线封没封过读不到 ⇒ None;对象类别认不出且封过板 ⇒ None(五类与 ⑩ 分不出)。
    ⑩ 只在跨日读数说「站上上行 MA20」时给;跨日读数缺 ⇒ 不给 ⑩ 并写明(B-5 的趋势回踩本身也要这一格,缺了它判不出)。"""
    fit, why, _partial = _judge(role, line_kind, sealed_recent, cross_day)
    return fit, why


def entry_fit_of(
    role: str | None,
    line_kind: str | None,
    sealed_recent: bool | None,
    cross_day: Mapping[str, Any] | None,
) -> list[str] | None:
    """`judge_entry_fit` 的值那一半(纯函数)."""
    return judge_entry_fit(role, line_kind, sealed_recent, cross_day)[0]


def merge_cell_missing(
    cm: Mapping[str, Any] | None,
    *,
    miss: Mapping[str, str],
    why: Mapping[str, str],
) -> dict[str, Any]:
    """把本模块两列的缺失语义并进这一行原有的 `cell_missing`(纯函数 · 幂等):先清掉两列旧的键与 `_why` 里两列旧的句,
    再写这一次的;别的列与 `_why` 里别的句原样留。`_why` 不是字典(老行)⇒ 不动它、这一次的句不写进去."""
    src = dict(cm or {})
    out = {k: v for k, v in src.items() if k not in OWN_COLS}
    for k, v in miss.items():
        if k in OWN_COLS and v:
            out[k] = v
    old_why = src.get(WHY_KEY)
    if old_why is not None and not isinstance(old_why, Mapping):
        return out
    w = {k: v for k, v in dict(old_why or {}).items() if k not in OWN_COLS}
    for k, v in why.items():
        if k in OWN_COLS and v:
            w[k] = v
    if w:
        out[WHY_KEY] = w
    else:
        out.pop(WHY_KEY, None)
    return out


# ═════════════════════════════ 读 ═════════════════════════════

_SQL_SEALED = """
SELECT trade_date, count(*) AS n, array_agg(code) FILTER (WHERE limit_status = %(st)s) AS sealed
  FROM limit_list_daily
 WHERE trade_date = ANY(%(days)s)
 GROUP BY trade_date
"""
_SQL_TICK_ROWS = f"""
SELECT code, line_key, cluster_key, board_keys, surface_reason, role, role_basis,
       above_rising_ma20, cross_day_asof, cell_missing
  FROM {TABLE}
 WHERE trade_date = %(d)s AND tick_ts = %(ts)s
"""
_SQL_UPDATE = f"""
UPDATE {TABLE} AS t
   SET sealed_recent = v.sealed_recent,
       entry_fit = v.entry_fit,
       cell_missing = v.cell_missing
  FROM jsonb_to_recordset(%(rows)s::jsonb)
       AS v(code text, sealed_recent boolean, entry_fit text[], cell_missing jsonb)
 WHERE t.trade_date = %(d)s AND t.tick_ts = %(ts)s AND t.code = v.code
"""


def _rows(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params))
        return [dict(r) for r in cur.fetchall()]


def sealed_recent_read(conn: Any, d: date, window: int = SEALED_RECENT_TD) -> dict[str, Any]:
    """d 之前 `window` 个已收盘交易日里收盘封过涨停的票 ⇒ {days, codes, missing}.

    `days` = 交易日历里 d 之前最近 `window` 个交易日(新 → 旧 · 不含 d 当天);`missing` = 这几天里涨停池一行都没有的那几天
    (ISO 日期)+ 日历不够 `window` 天时的 `calendar_short`。读不到 ≠ 没封过:`sealed_recent_of` 对 `missing` 非空且没找到封板的票给 None。"""
    days = recent_trading_days(conn, d, int(window))
    missing: list[str] = []
    if len(days) < int(window):
        missing.append("calendar_short")
    codes: set[str] = set()
    have: set[date] = set()
    if days:
        for r in _rows(conn, _SQL_SEALED, {"days": list(days), "st": SEALED_STATUS}):
            if int(r.get("n") or 0) > 0:
                have.add(r["trade_date"])
            codes.update(str(c) for c in (r.get("sealed") or ()) if c)
    missing += [x.isoformat() for x in days if x not in have]
    return {"days": [x.isoformat() for x in days], "codes": codes, "missing": missing}


# rule:readings.cross_day
def _cross_day_fallback(
    conn: Any, codes: Iterable[str], as_of: datetime, notes: list[str]
) -> dict[str, dict[str, Any]]:
    """成员行没带跨日读数的票 ⇒ 读夜里那一版(`cross_day_readings.cross_day_for` · 分钟盯盘同一份)· 读不到 ⇒ {}(写 notes)."""
    cs = sorted({str(c) for c in codes if c})
    if not cs:
        return {}
    try:
        from src.fetch.cross_day_readings import cross_day_for

        with conn.transaction():
            return dict(cross_day_for(conn, cs, as_of) or {})
    except Exception as e:  # noqa: BLE001 · 跨日读数读不到 ⇒ ⑩ 判不了(不给 ⑩ 并写明 · 不当没有趋势)
        notes.append(f"跨日读数读不到({type(e).__name__}: {e!s:.60})")
        logger.warning(
            f"member_entry_fit · 跨日读数读不到 ⇒ ⑩ 判不了 · {type(e).__name__}: {e!s:.80}"
        )
        return {}


# ═════════════════════════════ 补列 ═════════════════════════════


def compute_fill_rows(
    rows: Sequence[Mapping[str, Any]],
    sealed: Mapping[str, Any],
    cross: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """这一拍每一行的两列 + 新的 `cell_missing`(纯函数)⇒ [{code, sealed_recent, entry_fit, cell_missing, why}]."""
    out: list[dict[str, Any]] = []
    miss_days = list(sealed.get("missing") or ())
    for r in rows:
        c = str(r["code"])
        sr = sealed_recent_of(c, sealed)
        cx: Mapping[str, Any] | None
        if r.get("cross_day_asof") is not None or r.get("above_rising_ma20") is not None:
            cx = {"above_rising_ma20": r.get("above_rising_ma20")}
        else:
            cx = cross.get(c)
        kind = line_kind_of(r)
        fit, why_fit, trend_unknown = _judge(r.get("role"), kind, sr, cx)
        miss: dict[str, str] = {}
        why: dict[str, str] = {}
        if sr is None:
            miss["sealed_recent"] = NOT_COLLECTED
            why["sealed_recent"] = (
                f"近 {SEALED_RECENT_TD} 个交易日涨停池读不到:{' / '.join(miss_days)} ⇒ 没找到封板的判不了"
            )
        if fit is None:
            miss["entry_fit"] = UNKNOWN
            why["entry_fit"] = why_fit
        elif trend_unknown:
            why["entry_fit"] = why_fit  # 只是 ⑩ 判不了 ⇒ 列照写(不给 ⑩)· 写明为什么
        out.append(
            {
                "code": c,
                "sealed_recent": sr,
                "entry_fit": fit,
                "cell_missing": merge_cell_missing(r.get("cell_missing"), miss=miss, why=why),
                "why": why_fit,
            }
        )
    return out


def fill_member_entry_fit(conn: Any, trade_date: date, tick_ts: datetime) -> dict[str, Any]:
    """给 `line_member_tick` 里 (trade_date, tick_ts) 这一拍的每一行补 `sealed_recent` · `entry_fit`(同一拍重跑结果相同 · 幂等 · 不 commit)
    ⇒ {rows, updated, sealed_n, sealed_missing, fit_null, fit_empty, fit_trend, fit_sealed, cross_fallback_n, notes}."""
    notes: list[str] = []
    rows = _rows(conn, _SQL_TICK_ROWS, {"d": trade_date, "ts": tick_ts})
    res: dict[str, Any] = {
        "rows": len(rows),
        "updated": 0,
        "sealed_n": 0,
        "sealed_missing": [],
        "fit_null": 0,
        "fit_empty": 0,
        "fit_trend": 0,
        "fit_sealed": 0,
        "cross_fallback_n": 0,
        "notes": notes,
    }
    if not rows:
        return res
    sealed = sealed_recent_read(conn, trade_date)
    need = [
        str(r["code"])
        for r in rows
        if r.get("cross_day_asof") is None and r.get("above_rising_ma20") is None
    ]
    cross = _cross_day_fallback(conn, need, tick_ts, notes)
    res["cross_fallback_n"] = len(cross)
    fills = compute_fill_rows(rows, sealed, cross)
    payload = json.dumps(
        [{k: f[k] for k in ("code", "sealed_recent", "entry_fit", "cell_missing")} for f in fills],
        ensure_ascii=False,
        default=str,
    )
    with conn.cursor() as cur:
        cur.execute(_SQL_UPDATE, {"rows": payload, "d": trade_date, "ts": tick_ts})
        res["updated"] = int(cur.rowcount or 0)
    res["sealed_missing"] = list(sealed.get("missing") or ())
    res["sealed_n"] = sum(1 for f in fills if f["sealed_recent"] is True)
    for f in fills:
        fit = f["entry_fit"]
        if fit is None:
            res["fit_null"] += 1
        elif not fit:
            res["fit_empty"] += 1
        elif list(fit) == list(FIT_TREND):
            res["fit_trend"] += 1
        else:
            res["fit_sealed"] += 1
    return res


_SQL_LAST_TICK = (
    f"SELECT max(tick_ts) AS t FROM {TABLE} WHERE trade_date = %(d)s AND tick_ts <= %(t)s"
)


def replay_build(conn: Any, trade_date: date, as_of: datetime) -> dict[str, Any]:
    """回放登记用(`scripts/replay/builders.py` · `w2a.member_entry_fit` · 紧跟 `w2a.members`):给截至 `as_of` 最新那一拍补两列
    (与读数作业同一个函数 · 回放里的成员表也带这两列 ⇒ 重放 ② 买点范围与生产同口径)."""
    got = _rows(conn, _SQL_LAST_TICK, {"d": trade_date, "t": as_of})
    ts = (got[0] if got else {}).get("t")
    if ts is None:
        return {"tick_ts": None, "entry_fit": {"rows": 0}}
    res = fill_member_entry_fit(conn, trade_date, ts)
    return {"tick_ts": ts, "entry_fit": {k: v for k, v in res.items() if k != "notes"}}


__all__ = [
    "BOARD_KIND",
    "FIT_SEALED_THEME_FRONT",
    "FIT_RESEAL",
    "FIT_TREND",
    "FRONT_ROLES",
    "OWN_COLS",
    "SEALED_RECENT_TD",
    "SEALED_STATUS",
    "THEME_KINDS",
    "compute_fill_rows",
    "entry_fit_of",
    "fill_member_entry_fit",
    "judge_entry_fit",
    "line_kind_of",
    "merge_cell_missing",
    "replay_build",
    "sealed_recent_of",
    "sealed_recent_read",
]
