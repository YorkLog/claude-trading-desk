"""机器核执行官所引读数(DEC-338 · W0-SPEC §4「所引读数」四行 · 0-LLM)—— 只比事实,不评价够不够强.

执行官买入指令的五行(`basis_readings`)里每条读数 = 字典键 + 他写的值 + 截点(`HH:MM`)+ 支持还是反对。写口逐条:

| 情形 | 机器怎么做 |
|---|---|
| 字典里没有这个键 | 拒(读数必须有出处;要引新读数先登字典 `config/reading_dictionary.yaml`) |
| 这个键的出处不是按拍落表的事实表(`line_tick_5min` · `line_member_tick`) | 拒(写口取不到那一拍的真值 · 与判断栏编条件同一个范围) |
| 取 `as_of` 那一拍(取不到取之前最近一拍)的真值,按字典容差比 · 不符 | 拒,回真值与截点 |
| 那一拍没有 / 这一格缺位(`TruthMissing` · 含表里存字典 `missing_rule.values` 里的缺位语义词 · 如形态格 `unknown`) | 要 `v: null` 且 `gaps` 里写「缺 X · 改读 Y」(`{missing: X, instead: Y}`);引了一个值或没写 gaps ⇒ 拒 |
| `unit: bool` 的键(表里存 `yes` / `no`) | 两边归成布尔再比:他写 `true` / `false` / `'yes'` / `'no'` 都认 |
| 容差没登也推不出(`ToleranceUndefined`) | 拒(字典没登全 · 先补字典) |
| `distance` 三个百分数(成员表)· 可带 `distance.as_of`(`HH:MM` · 与每条读数的 `as_of` 同一个意思) | 写了 ⇒ 取那一拍核(他读卡到写完之间落了新一拍照收 · 核对行 `as_of` 记按哪一拍核的);那一拍落后成员表最新一拍超过 `DISTANCE_MAX_TICKS_BEHIND` 拍 ⇒ 拒(距离要的是入场这一刻的位置);没写 ⇒ 按写那一刻最新一拍核,对不上的回执提示带 `as_of` |
| `distance.ignition_td`(距点火几个交易日 · 契约使命段 M5 · 唯一一条出处是函数的:`entry_context`) | 读到 ⇒ 必须相等,不等拒并回真值;读不到(没有点火事件 / 没有日 K)⇒ 写 null 要 gaps,**写了数放行**,核对行 `diff` 记「未核 · 为什么」;天数再大不拒 |
| `market.board_strength_top`(板块强度榜 · DEC-341 · 第 ① 行认板块 / 单票事件时引 · 出处是 S0 那一拍的 `sectors` 段) | `v` = 板块名(或 `board:<名>` · 认 `board:` 时也可写名次);按 `as_of` 那一拍(取不到取之前最近一拍)核「这块此刻在榜上」(字典容差 `presence`);不在榜 ⇒ 拒并回那一拍的前几名;那一拍没有 ⇒ 缺位(写 null 要 gaps) |

核对结果的形状写死(记分那一包的「读数用没用账」照它读 · SEAMS §10):
`[{key, cited, truth, as_of, diff, ok, stance}]` —— `ok` 是布尔(在容差内 / 真值缺位而 gaps 已写 = true)·
`stance` 抄自那条读数(`support` / `against` · 距离四个数没有立场 ⇒ None)。

**任何读数再弱也不因此拒**:本模块从不看值的大小(封板 0 家、溢价为负照收),只看他写的是不是那一拍的事实。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row

_CN = timezone(timedelta(hours=8))
_HHMM_RE = re.compile(r"^\s*(\d{1,2}):(\d{2})\s*$")

#: 写口能按拍取真值的事实表 → 这张表按什么认对象(线表按线键 · 成员表按票码)
TICK_TABLES: dict[str, str] = {"line_tick_5min": "line_key", "line_member_tick": "code"}
#: 截点比此刻晚超过这么多分钟 ⇒ 拒(写的是未来的一拍 · 留一分钟给读数作业晚落)
FUTURE_SLACK_MIN = 1
#: 距离三个数 → 成员表的字典键(W0-SPEC §1.7「distance 三个数 · 机器按成员表核」)
DISTANCE_KEYS: dict[str, str] = {
    "vs_vwap_pct": "stock.dist_vwap_pct",
    "vs_prev_close_pct": "stock.dist_prev_close_pct",
    "vs_ignition_pct": "stock.dist_ignition_pct",
}
#: `distance` 里可带的截点键(`HH:MM` · 与每条读数的 `as_of` 同一个意思:三个百分数取那一拍核 · 集成评审 N3)
DISTANCE_AS_OF = "as_of"
#: `distance.as_of` 那一拍最多落后成员表最新一拍几拍:读卡到写完之间落了新一拍是常事(照收 · 按他读的那一拍核),
#: 再旧就不是「入场这一刻离均价 / 昨收 / 点火位多远」了 ⇒ 拒并回最新两拍的时刻
DISTANCE_MAX_TICKS_BEHIND = 1
#: 拒单留痕里的键(`desk_quick_check_rejections.reasons[].key` · 读数用没用账 `reading_usage.MISMATCH_KEYS` 认第一个)
MISMATCH_KEY = "cited_mismatch"
#: 引的那一拍太旧(只在调用方要「当下读数」时核 · `check_one(max_age_min=…)`:哪本账的依据 · 改写的依据)
STALE_KEY = "cited_stale"
GAP_KEY = "cited_gap"
UNKNOWN_KEY = "cited_unknown_key"
IGNITION_TD_NAME = "ignition_td"
IGNITION_TD_KEY = "stock.dist_ignition_td"
#: 机器读不到距点火天数而他写了数 ⇒ 放行,核对行的 `diff` 记这个词(`ok` 仍是布尔 true · 形状不变)
UNVERIFIED = "未核"
#: 🔴 DEC-341 · 出处不是线表 / 成员表、但写口另有取真值办法的键(板块强度榜 · S0 那一拍 · `check_board_strength`)
BOARD_STRENGTH_KEY = "market.board_strength_top"
#: 板块不在榜时回执里印那一拍的前几名
BOARD_TOP_SHOWN = 5


@dataclass
class CitedResult:
    """一张指令的核对结果 · `rows` 进 `price_trace.cited` · `fails` 进拒单留痕(形状同快核 fails)."""

    rows: list[dict[str, Any]] = field(default_factory=list)
    fails: list[dict[str, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.fails

    @property
    def facts(self) -> dict[str, Any]:
        return {"cited": self.rows}


def _as_of_dt(d: date, hhmm: Any) -> datetime | None:
    m = _HHMM_RE.match(str(hhmm or ""))
    if not m:
        return None
    hh, mm = int(m.group(1)), int(m.group(2))
    if hh > 23 or mm > 59:
        return None
    return datetime.combine(d, time(hh, mm, 59), tzinfo=_CN)


# rule:desk.cited_readings_checked
def current_age_limit(key: str) -> float | None:
    """「当下读数」最多旧几分钟 = 读数字典里这个键的保鲜分钟(`fresh_minutes` · 卡面判陈旧的同一个数)· 没登(夜版 / 日频格)⇒ None 不核."""
    from src.core.reading_dictionary import fresh_minutes

    fm = fresh_minutes(str(key or "").strip())
    return float(fm) if fm else None


def _source_of(key: str) -> tuple[str, str] | None:
    from src.core.reading_dictionary import reading

    ent = reading(key) or {}
    src = str(ent.get("source") or "")
    tbl, _, col = src.partition(".")
    if tbl in TICK_TABLES and re.fullmatch(r"[a-z_0-9]+", col or ""):
        return tbl, col
    return None


#: 🔴 全盘复盘 12-03 · D1:出处不是线表 / 成员表、但写口另有取真值办法的读数(读数字典 `source` = `<出处>.<路径>`):
#:   主线度(`market_mainline_degree.<字段或 widest.width 这种路径>` · 截点那一拍 / 收盘行)· 多周市道(`market_multiweek.<键>` ·
#:   上一交易日那一版)· 持仓篮子(`holding_basket_daily.<列>` · 这只票当前周期篮子最近一晚)
EXTRA_SOURCES: tuple[str, ...] = (
    "market_mainline_degree",
    "market_multiweek",
    "holding_basket_daily",
)


def _extra_source_of(key: str) -> tuple[str, str] | None:
    from src.core.reading_dictionary import reading

    src = str((reading(key) or {}).get("source") or "")
    tbl, _, path = src.partition(".")
    if tbl in EXTRA_SOURCES and re.fullmatch(r"[a-z_0-9.]+", path or ""):
        return tbl, path
    return None


def _dig(obj: Any, path: str) -> Any:
    cur = obj
    for part in path.split("."):
        if not isinstance(cur, Mapping):
            return None
        cur = cur.get(part)
    return cur


def extra_truth(
    conn: Any, *, table: str, path: str, code: str, trade_date: date, as_of: datetime
) -> tuple[Any, str | None, bool]:
    """D1 · 主线度 / 多周市道 / 持仓篮子的真值 ⇒ (值, 那一拍的时刻或日期, 缺位)(取不到 ⇒ (None, None, True))."""
    if table == "market_mainline_degree":
        from src.analytics.mainline_degree import market_mainline_degree

        got = market_mainline_degree(conn, as_of)
        ts = got.get("as_of")
        at = ts.astimezone(_CN).strftime("%H:%M") if isinstance(ts, datetime) else None
        v = _dig(got, path)
        if path == "tier" and v == "unknown":
            v = None
    elif table == "market_multiweek":
        from src.analytics.mainline_degree import multiweek
        from src.fetch.line_facts import prev_trading_day

        p = prev_trading_day(conn, trade_date)
        got = multiweek(conn, p) if p is not None else {"readings": {}}
        v = (got.get("readings") or {}).get(f"market.{path}")
        at = str(got.get("data_date")) if got.get("data_date") else None
    elif table == "holding_basket_daily":
        from src.fetch.holding_basket import basket_daily_latest, latest_basket

        b = latest_basket(conn, code)
        row = basket_daily_latest(conn, int(b["basket_id"])) if b else None
        v = (row or {}).get(path)
        at = str(row.get("trade_date")) if row else None
    else:
        return None, None, True
    if hasattr(v, "is_finite"):
        v = float(v)
    return v, at, v is None


def truth_at(
    conn: Any, *, table: str, column: str, obj: str, trade_date: date, as_of: datetime
) -> tuple[Any, str | None, bool]:
    """`as_of` 那一拍(取不到取之前最近一拍)这一格的真值 ⇒ (值, 那一拍的时刻, 缺位)· 那一拍都没有 ⇒ (None, None, True)."""
    who = TICK_TABLES[table]
    sql = (
        f"SELECT {column} AS v, tick_ts, cell_missing FROM {table} "  # noqa: S608 · 表名 / 列名来自闭集与字典
        f"WHERE trade_date = %s AND {who} = %s AND tick_ts <= %s ORDER BY tick_ts DESC LIMIT 1"
    )
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, (trade_date, obj, as_of))
        row = cur.fetchone()
    if not row:
        return None, None, True
    ts = row.get("tick_ts")
    at = ts.astimezone(_CN).strftime("%H:%M") if isinstance(ts, datetime) else None
    v = row.get("v")
    miss = v is None or column in {
        k for k in (row.get("cell_missing") or {}) if not str(k).startswith("_")
    }
    if hasattr(v, "is_finite"):  # Decimal ⇒ float(字典容差按 float 比)
        v = float(v)
    return (None if miss else v), at, miss


def _missing_words(key: str) -> frozenset[str]:
    """这个键在字典里登的缺位语义词(`missing_rule.values` · 比较时去空白不分大小写)."""
    from src.core.reading_dictionary import missing_values

    return frozenset(x.strip().casefold() for x in missing_values(key))


def _unit(key: str) -> str:
    from src.core.reading_dictionary import reading

    return str((reading(key) or {}).get("unit") or "")


#: `unit: bool` 的键认哪些写法(表里存 yes / no · 他写 true / false 或 'yes' / 'no')
_BOOL_WORDS: dict[str, bool] = {"yes": True, "no": False, "true": True, "false": False}


def _as_bool(x: Any) -> bool | None:
    """布尔读数归一:True / False / 'yes' / 'no' / 'true' / 'false' ⇒ bool;别的 ⇒ None(照原值比 · 对不上就拒)."""
    if isinstance(x, bool):
        return x
    if isinstance(x, str):
        return _BOOL_WORDS.get(x.strip().casefold())
    return None


def _gap_written(gaps: Any, key: str) -> bool:
    for g in gaps or []:
        if (
            isinstance(g, dict)
            and str(g.get("missing") or "").strip() == key
            and str(g.get("instead") or "").strip()
        ):
            return True
    return False


def unknown_key_msg(where: str, key: str) -> str:
    """字典里没有这个键 ⇒ 拒单那一句(所引读数核与五行回填前的键核同一句 · W4d 回修五)."""
    return f"{where} 引了字典里没有的键 {key!r} ⇒ 读数必须有出处(要引新读数先登读数字典)"


def five_line_key_problem(where: str, key: str) -> str | None:
    """第 ① / ② 行一条读数的键能不能进五行 ⇒ 不能就返拒收那一句(纯函数 · 读字典 yaml)· 能 ⇒ None.

    字典里没有 ⇒ 同所引读数核那一句;出处不是线表 / 成员表(函数现算 · 别的表)⇒ 点名这个键并指路。
    """
    from src.core.reading_dictionary import reading

    k = str(key or "").strip()
    if reading(k) is None:
        return unknown_key_msg(where, k)
    if k == BOARD_STRENGTH_KEY:
        return None  # 板块强度榜:写口按 S0 那一拍核(`check_board_strength`)
    if _source_of(k) is None:
        return (
            f"{where}引的 `{k}` 出处不是线表 / 成员表,不能进五行;市场级、资金级读数另写进 reasons;"
            "距点火天数写在 `distance.ignition_td`"
        )
    return None


# rule:desk.cited_readings_checked
# rule:desk.line_count_two_snaps(五行引线家数 ⇒ 按那一拍线表核)
# rule:auction.line_confirm_table(五行引竞价三个读数 ⇒ 按线表竞价行核)
def check_one(
    conn: Any,
    *,
    key: str,
    cited: Any,
    as_of_hhmm: Any,
    stance: Any,
    line_key: str | None,
    code: str,
    trade_date: date,
    now: datetime,
    gaps: Any,
    where: str,
    max_age_min: float | None = None,
) -> tuple[dict[str, Any] | None, dict[str, str] | None]:
    """核一条读数 ⇒ (cited 行, 拒单那一条)· 拒的那条形状 = 快核 fails 元素 `{key, msg}`.

    `max_age_min`(调用方要的是**当下**读数时给 · 哪本账的依据 / 改写状态与归属的依据):真值取到的那一拍离此刻超过这么多
    **交易分钟**(午休不计)⇒ 拒 `STALE_KEY` —— 不给时只拦「未来的一拍」(五行引读数自带截点 · 引旧拍是他明写的)。
    取哪一拍的时刻算:表里真取到的那一拍(他写的截点之前最近一拍),不是他写的截点 —— 线表停更时写「此刻」也骗不过。"""
    from src.core.reading_dictionary import (
        ToleranceUndefined,
        TruthMissing,
        reading,
        within_tolerance,
    )

    k = str(key or "").strip()
    if reading(k) is None:
        return None, {"key": UNKNOWN_KEY, "msg": unknown_key_msg(where, k)}
    if k == BOARD_STRENGTH_KEY:
        return check_board_strength(
            conn,
            cited=cited,
            as_of_hhmm=as_of_hhmm,
            stance=stance,
            line_key=line_key,
            trade_date=trade_date,
            now=now,
            gaps=gaps,
            where=where,
        )
    src = _source_of(k)
    extra = _extra_source_of(k) if src is None else None
    if src is None and extra is None:
        return None, {
            "key": UNKNOWN_KEY,
            "msg": f"{where} {k} 的出处不是按拍落表的线表 / 成员表 · 也不是主线度 / 多周市道 / 持仓篮子 ⇒ 写口取不到那一拍的真值"
            "(只收 line.* / stock.* 里源在 line_tick_5min · line_member_tick 的键 · 及 market_mainline_degree · market_multiweek · "
            "holding_basket_daily 出处的键)",
        }
    at = _as_of_dt(trade_date, as_of_hhmm) if as_of_hhmm is not None else now
    if at is None:
        return None, {"key": GAP_KEY, "msg": f"{where} {k} 的截点 {as_of_hhmm!r} 不是 HH:MM"}
    if at - now > timedelta(minutes=FUTURE_SLACK_MIN):
        return None, {
            "key": GAP_KEY,
            "msg": f"{where} {k} 的截点 {as_of_hhmm} 晚于此刻 {now:%H:%M}(写的是未来的一拍)",
        }
    if extra is not None:
        truth, tick_at, _miss = extra_truth(
            conn,
            table=extra[0],
            path=extra[1],
            code=code,
            trade_date=trade_date,
            as_of=min(at, now),
        )
    else:
        assert src is not None
        tbl, col = src
        obj = line_key if TICK_TABLES[tbl] == "line_key" else code
        if not obj:
            return None, {
                "key": GAP_KEY,
                "msg": f"{where} {k} 是线读数,但五行第 ① 行没写 line_key ⇒ 认不出是哪条线",
            }
        truth, tick_at, _miss = truth_at(
            conn, table=tbl, column=col, obj=str(obj), trade_date=trade_date, as_of=min(at, now)
        )
    # 🔴 W4d 回修 F4:① 真值先按字典的 `missing_rule.values` 判缺位(对所有键:表里存的是缺位语义词 ⇒ 缺位,
    #    不当真值比)② `unit: bool` 的键表里存 yes / no ⇒ 归成布尔;他写的值收 true / false / 'yes' / 'no'
    if isinstance(truth, str) and truth.strip().casefold() in _missing_words(k):
        truth, _miss = None, True
    if _unit(k) == "bool":
        truth = _as_bool(truth) if truth is not None else None
        b = _as_bool(cited)
        cited = b if b is not None else cited
    row: dict[str, Any] = {
        "key": k,
        "cited": cited,
        "truth": truth,
        "as_of": tick_at or (str(as_of_hhmm) if as_of_hhmm is not None else f"{now:%H:%M}"),
        "diff": None,
        "ok": False,
        "stance": stance if stance in ("support", "against") else None,
    }
    if max_age_min is not None and tick_at is not None:
        tick_dt = _as_of_dt(trade_date, tick_at)
        if tick_dt is not None:
            from src.mcp_shared.trading_session import session_minutes_between

            age = session_minutes_between(tick_dt, now)
            if age > float(max_age_min) + 1e-9:
                return row, {
                    "key": STALE_KEY,
                    "msg": f"{where} {k} 取到的是 {tick_at} 那一拍,离此刻 {now:%H:%M} 已 {age:.0f} 个交易分钟"
                    f"(这里要当下的读数 · 最多 {float(max_age_min):g} 分钟)⇒ 引最新一拍",
                }
    try:
        ok, diff = within_tolerance(k, cited, truth)
    except TruthMissing:
        if cited is not None:
            # 🔴 回修 F4:那一拍缺位(含表里存的缺位语义词 · 如形态格 unknown)⇒ 不能引一个值 —— 写 v: null + gaps
            return row, {
                "key": GAP_KEY,
                "msg": f"{where} {k} 在 {row['as_of']} 那一拍缺位(那一拍没有 · 这一格数不出 · 或表里是缺位语义词)"
                f"而你写了 {cited!r} ⇒ 缺位引不了值:写 v: null 并在 gaps 写「缺 {k} · 改读 Y」({{missing, instead}})",
            }
        if _gap_written(gaps, k):
            row["ok"] = True
            return row, None
        return row, {
            "key": GAP_KEY,
            "msg": f"{where} {k} 在 {row['as_of']} 那一拍缺位(那一拍没有或这一格数不出)⇒ gaps 里写「缺 {k} · 改读 Y」"
            "({missing, instead})· 缺位不当否定",
        }
    except ToleranceUndefined:
        return row, {"key": UNKNOWN_KEY, "msg": f"{where} {k} 的容差字典没登也推不出 ⇒ 先补字典"}
    row["ok"], row["diff"] = bool(ok), diff
    if ok:
        return row, None
    return row, {
        "key": MISMATCH_KEY,
        "msg": f"{where} {k} 写 {cited!r},{row['as_of']} 那一拍真值 {truth!r}(差 {diff})⇒ 超过字典容差",
    }


def _board_name(cited: Any, line_key: str | None) -> str | None:
    """板块强度那一条核哪一块:`v` 写了板块名(可带 `board:` 前缀)⇒ 那一块;写的是名次 / 没写名 ⇒ 第 ① 行认的 `board:<名>`."""
    if isinstance(cited, str) and cited.strip():
        name = cited.strip()
        return name.split(":", 1)[1].strip() if name.startswith("board:") else name
    lk = str(line_key or "")
    if lk.startswith("board:") and lk.split(":", 1)[1].strip():
        return lk.split(":", 1)[1].strip()
    return None


# rule:desk.cited_readings_checked
# rule:desk.who_is_pushing(认板块 / 单票事件的那条板块强弱读数 ⇒ 按 S0 那一拍核在不在榜)
def check_board_strength(
    conn: Any,
    *,
    cited: Any,
    as_of_hhmm: Any,
    stance: Any,
    line_key: str | None,
    trade_date: date,
    now: datetime,
    gaps: Any,
    where: str,
) -> tuple[dict[str, Any] | None, dict[str, str] | None]:
    """`market.board_strength_top` 一条核 ⇒ (核对行, 拒单那一条)· 真值 = 那一块在 S0 那一拍板块强度榜上的名次(字典容差 presence:在榜即对).

    那一拍 = `as_of`(取不到取之前最近一拍 · 与线表 / 成员表同一个取法)· 今天还没有一拍 ⇒ 缺位(写 null 要 gaps)。"""
    from src.db.desk_floors import s0_round_at

    k = BOARD_STRENGTH_KEY
    at = _as_of_dt(trade_date, as_of_hhmm) if as_of_hhmm is not None else now
    if at is None:
        return None, {"key": GAP_KEY, "msg": f"{where} {k} 的截点 {as_of_hhmm!r} 不是 HH:MM"}
    if at - now > timedelta(minutes=FUTURE_SLACK_MIN):
        return None, {
            "key": GAP_KEY,
            "msg": f"{where} {k} 的截点 {as_of_hhmm} 晚于此刻 {now:%H:%M}(写的是未来的一拍)",
        }
    ts, tops = s0_round_at(conn, trade_date, min(at, now))
    tick_at = ts.astimezone(_CN).strftime("%H:%M") if isinstance(ts, datetime) else None
    name = _board_name(cited, line_key)
    hit = tops.get(name) if name else None
    row: dict[str, Any] = {
        "key": k,
        "cited": cited,
        "truth": None if hit is None else int(hit["rank"]),
        "as_of": tick_at or (str(as_of_hhmm) if as_of_hhmm is not None else f"{now:%H:%M}"),
        "diff": None if name is None else {"board": name},
        "ok": False,
        "stance": stance if stance in ("support", "against") else None,
    }
    if ts is None:
        if cited is None and _gap_written(gaps, k):
            row["ok"] = True
            return row, None
        return row, {
            "key": GAP_KEY,
            "msg": f"{where} {k}:S0 板块强度榜今天截至 {row['as_of']} 没有一拍 ⇒ 缺位:写 v: null 并在 gaps 写「缺 {k} · 改读 Y」",
        }
    if name is None:
        if cited is None and _gap_written(gaps, k):
            row["ok"] = True
            return row, None
        return row, {
            "key": GAP_KEY,
            "msg": f"{where} {k} 要写是哪一块(v = 板块名 · 第 ① 行认 board:<名> 时也可写名次)",
        }
    if hit is None:
        shown = " / ".join(
            f"{n}#{t['rank']}"
            for n, t in sorted(tops.items(), key=lambda x: x[1]["rank"])[:BOARD_TOP_SHOWN]
        )
        return row, {
            "key": MISMATCH_KEY,
            "msg": f"{where} {k}:{name} 不在 {tick_at} 那一拍板块强度榜上(前列:{shown or '空'})",
        }
    row["ok"] = True
    return row, None


def _recent_member_ticks(
    conn: Any, *, code: str, trade_date: date, now: datetime, n: int
) -> list[datetime]:
    """成员表里这只票截至此刻最近 n 拍的时刻(新 → 旧)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT DISTINCT tick_ts FROM line_member_tick WHERE trade_date = %s AND code = %s AND tick_ts <= %s "
            "ORDER BY tick_ts DESC LIMIT %s",
            (trade_date, code, now, n),
        )
        return [r["tick_ts"] for r in cur.fetchall() if isinstance(r.get("tick_ts"), datetime)]


def distance_as_of_fail(
    conn: Any, *, as_of_hhmm: Any, code: str, trade_date: date, now: datetime
) -> dict[str, str] | None:
    """`distance.as_of` 能不能用 ⇒ None 能用 / 拒单那一条(形状 = 快核 fails 元素).

    与每条读数的 `as_of` 同一个取法(那一拍 · 取不到取之前最近一拍),只多一条:取到的那一拍不许落后成员表最新一拍
    超过 `DISTANCE_MAX_TICKS_BEHIND` 拍(距离是入场这一刻的位置读数 · 跨一拍照收 · 跨两拍拒)。"""
    where = f"distance.{DISTANCE_AS_OF}"
    at = _as_of_dt(trade_date, as_of_hhmm)
    if at is None:
        return {"key": GAP_KEY, "msg": f"{where} {as_of_hhmm!r} 不是 HH:MM"}
    if at - now > timedelta(minutes=FUTURE_SLACK_MIN):
        return {
            "key": GAP_KEY,
            "msg": f"{where} {as_of_hhmm} 晚于此刻 {now:%H:%M}(写的是未来的一拍)",
        }
    ticks = _recent_member_ticks(
        conn, code=code, trade_date=trade_date, now=now, n=DISTANCE_MAX_TICKS_BEHIND + 1
    )
    if not ticks or any(t <= min(at, now) for t in ticks):
        return None  # 一拍都没有 ⇒ 交给逐键核按缺位报;取到的那一拍在容许的最近几拍里 ⇒ 能用
    hm = [t.astimezone(_CN).strftime("%H:%M") for t in ticks]
    return {
        "key": GAP_KEY,
        "msg": f"{where} {as_of_hhmm} 取到的那一拍已落后成员表最新一拍({hm[0]})超过 {DISTANCE_MAX_TICKS_BEHIND} 拍"
        f" ⇒ 距离要写入场这一刻的位置:按 {' 或 '.join(hm)} 那一拍重读三个百分数重交(as_of 写你读的那一拍)",
    }


#: 读不到距点火天数的三种情形 ⇒ 回执 / 核对行里的人话
_IGNITION_TD_WHY: dict[str, str] = {
    "no_ignition": "在点火回看窗内没找到这只票的点火事件",
    "no_bars": "读不到这只票的日 K(复权视图 daily_quotes_qfq 没有行)",
    "unreadable": "读点火读数出错",
}


def ignition_td_truth(conn: Any, code: str, trade_date: date) -> tuple[int | None, str]:
    """距点火几个交易日的真值 ⇒ (天数, '') / (None, 读不到的原因键 ∈ `_IGNITION_TD_WHY`).

    口径 = `entry_context(conn, code, trade_date).dist_ignition_td`(= `IgnitionRead.dist_td`):`daily_quotes_qfq` 里
    `trade_date ≤ 请求日` 的日 K 倒序下标 —— 本轮第一次点火那根是第几根,**点火日当天 = 0**,按交易日 K 线数。
    盘中当天的 K 线还没落(日 K 收盘才写)⇒ 第 0 根是最近一个已收盘的交易日:昨天点的火盘中读 0。
    与盘中快审 `query_quick_review.clock.dist_td` 同一个函数同一个 as_of(执行官看到的就是这个数)。
    """
    from src.db.ignition import entry_context

    try:
        with conn.transaction():  # 保存点:读失败不污染写口这条连接上后面的核对
            ctx = entry_context(conn, str(code), trade_date)
    except Exception:  # noqa: BLE001 · 读不到 ⇒ 按缺位处理(他写了数就放行标未核 · 不拒)
        return None, "unreadable"
    if ctx is None:
        return None, "no_bars"
    if ctx.dist_ignition_td is None:
        return None, "no_ignition"
    return int(ctx.dist_ignition_td), ""


# rule:desk.cited_readings_checked
def check_ignition_td(
    conn: Any, *, cited: Any, code: str, trade_date: date, gaps: Any
) -> tuple[dict[str, Any], dict[str, str] | None]:
    """`distance.ignition_td` 一条核 ⇒ (核对行, 拒单那一条 | None)· 只比是不是事实,天数再大也不拒.

    - 真值读到 ⇒ 他写的必须相等(交易日整数 · 不给容差);写 null 而这只票有点火事件 ⇒ 拒并回真值
    - 真值读不到(没有点火事件 / 没有日 K / 读错)⇒ 照「缺位要 gaps」:写 null ⇒ gaps 里要有「缺 stock.dist_ignition_td」;
      **写了数 ⇒ 放行**,核对行 `diff` 记「未核 · 为什么」(`ok` 仍是 true)
    """
    where = f"distance.{IGNITION_TD_NAME}"
    truth, why = ignition_td_truth(conn, code, trade_date)
    row: dict[str, Any] = {
        "key": IGNITION_TD_KEY,
        "cited": cited,
        "truth": truth,
        "as_of": trade_date.isoformat(),
        "diff": None,
        "ok": False,
        "stance": None,
    }
    if truth is not None:
        if cited is None:
            return row, {
                "key": MISMATCH_KEY,
                "msg": f"{where} 写 null,而这只票有点火事件:截至 {trade_date} 距点火 {truth} 个交易日"
                "(按交易日 K 线数 · 点火日当天 = 0)⇒ 写这个数",
            }
        row["diff"] = int(cited) - truth
        if int(cited) == truth:
            row["ok"] = True
            return row, None
        return row, {
            "key": MISMATCH_KEY,
            "msg": f"{where} 写 {cited},真值 {truth}(截至 {trade_date} · 按交易日 K 线数 · 点火日当天 = 0 · "
            "与 query_quick_review 的 clock.dist_td 同一个数)",
        }
    why_cn = _IGNITION_TD_WHY.get(why, why)
    if cited is None:
        if _gap_written(gaps, IGNITION_TD_KEY):
            row["ok"] = True
            return row, None
        return row, {
            "key": GAP_KEY,
            "msg": f"{where} 写 null:机器{why_cn} ⇒ gaps 里写「缺 {IGNITION_TD_KEY} · 改读 Y」({{missing, instead}})",
        }
    row["ok"] = True
    row["diff"] = f"{UNVERIFIED} · 机器{why_cn}"
    return row, None


# rule:desk.cited_readings_checked
def check_basis(
    conn: Any,
    *,
    basis: dict[str, Any],
    code: str,
    trade_date: date,
    now: datetime,
) -> CitedResult:
    """五行里全部读数(第 ① 行线 · 第 ② 行票 · 第 ⑤ 行反方)+ 距离三个数(成员表)+ 距点火几个交易日(`entry_context`)逐条核 ⇒ `CitedResult`."""
    res = CitedResult()
    line = basis.get("line") or {}
    lk = str(line.get("line_key") or "").strip() or None
    gaps = basis.get("gaps") or []
    items: list[tuple[str, dict[str, Any], Any]] = []
    for part in ("line", "stock"):
        for r in (basis.get(part) or {}).get("readings") or []:
            items.append((f"第 {'①' if part == 'line' else '②'} 行", r, r.get("stance")))
    ctr = (basis.get("counter") or {}).get("reading")
    if isinstance(ctr, dict):
        items.append(("第 ⑤ 行", ctr, ctr.get("stance") or "against"))
    for where, r, st in items:
        row, fail = check_one(
            conn,
            key=str(r.get("key") or ""),
            cited=r.get("v"),
            as_of_hhmm=r.get("as_of"),
            stance=st,
            line_key=lk,
            code=code,
            trade_date=trade_date,
            now=now,
            gaps=gaps,
            where=where,
        )
        if row is not None:
            res.rows.append(row)
        if fail is not None:
            res.fails.append(fail)
    dist = basis.get("distance") or {}
    # 🔴 集成评审 N3:三个百分数与第 ① ② ⑤ 行的读数用同一种办法认拍 —— `distance.as_of`(HH:MM)写了就取那一拍核;
    #    没写 = 写那一刻的最新一拍(他读卡到写完之间落了新一拍会对不上 ⇒ 回执提示带 as_of)
    d_as_of = dist.get(DISTANCE_AS_OF)
    stale = (
        distance_as_of_fail(conn, as_of_hhmm=d_as_of, code=code, trade_date=trade_date, now=now)
        if d_as_of is not None
        else None
    )
    if stale is not None:
        res.fails.append(stale)
    for name, key in () if stale is not None else DISTANCE_KEYS.items():
        row, fail = check_one(
            conn,
            key=key,
            cited=dist.get(name),
            as_of_hhmm=d_as_of,
            stance=None,
            line_key=lk,
            code=code,
            trade_date=trade_date,
            now=now,
            gaps=gaps,
            where=f"distance.{name}",
        )
        if row is not None:
            res.rows.append(row)
        if fail is not None:
            if d_as_of is None and fail.get("key") == MISMATCH_KEY and row is not None:
                fail = {
                    **fail,
                    "msg": fail["msg"]
                    + f"(distance 没写 as_of ⇒ 按写这一刻成员表最新一拍 {row['as_of']} 核;你读卡用的是上一拍 ⇒ "
                    f"在 distance 里带 as_of='HH:MM' 重交 · 最多落后最新一拍 {DISTANCE_MAX_TICKS_BEHIND} 拍)",
                }
            res.fails.append(fail)
    # 第四个数:距点火几个交易日(契约使命段 M5 · 形状核已保证键在)
    if IGNITION_TD_NAME in dist:
        row, fail = check_ignition_td(
            conn, cited=dist.get(IGNITION_TD_NAME), code=code, trade_date=trade_date, gaps=gaps
        )
        res.rows.append(row)
        if fail is not None:
            res.fails.append(fail)
    return res


__all__ = [
    "BOARD_STRENGTH_KEY",
    "BOARD_TOP_SHOWN",
    "check_board_strength",
    "DISTANCE_AS_OF",
    "DISTANCE_KEYS",
    "DISTANCE_MAX_TICKS_BEHIND",
    "GAP_KEY",
    "IGNITION_TD_KEY",
    "IGNITION_TD_NAME",
    "MISMATCH_KEY",
    "TICK_TABLES",
    "UNKNOWN_KEY",
    "CitedResult",
    "UNVERIFIED",
    "check_basis",
    "check_ignition_td",
    "check_one",
    "distance_as_of_fail",
    "five_line_key_problem",
    "ignition_td_truth",
    "truth_at",
    "unknown_key_msg",
]
