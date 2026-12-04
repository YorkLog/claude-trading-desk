"""读数格(W0-SPEC §1.1 · 重大修复 W1b · 2026-11-23)· 构造与校验放一处 · 纯函数零 IO.

## 它是什么

每个读口返回的每一格都是同一个形状:

```json
{"v": 5, "unit": "count", "data_date": "2026-11-18", "as_of": "2026-11-18T10:05:00+08:00",
 "source": "line_tick_5min", "missing": null, "stale": false}
```

- `unit` 只许用交接边台账的单位词表、`missing` 只许用缺失语义五值 —— 两者都从
  `src/db/handoff_registry.py` import(`UNIT_DOMAIN` · `MISSING_SEMANTICS`),**本文件不重抄**。
- **「0 家」与「数不出」是两个值**:数出来确实是 0 ⇒ `v=0` 且 `missing=None`;数不出(快照缺 · 键认不上 ·
  原因词还没出)⇒ `v=None` 且 `missing="not_collected"` / `"unknown"` 等。任何读方不许把 `None` 当 0 加总或比较。
- ⇒ 缺失语义里的 `true_zero` **不能出现在读数格里**:它在交接边台账上描述「整条边全覆盖且为零」,
  落到一格上就是 `v=0, missing=None`(§1.1「`missing` 非空 ⇒ `v` 必为 null」与「确实是 0 ⇒ missing=null」两句合起来)。
- `stale` 照印照标,不当 0、不当否定(§0 第 3 条)。两种判法见 `is_stale`。
- `source` 写真实来源:行情走应急口的那一拍写应急口的来源常量(`src/fetch/quote_emergency.py:68-72`),
  不许写死成 iFinD(本文件不替调用方判来源 · 只核非空)。

## 刻意不做的

- 不读墙钟:`is_stale` 的「此刻」由调用方传入(W0-SPEC §0 第 2 条:构建层是截至某一刻的纯函数)。
- 不判单位换算:单位与值的量级只核值域(与 `handoff_check_job` 的量级断言同一张 `UNIT_DOMAIN`);
  换算(手 → 股 · 万元 → 元)是构建函数的事,进格之前做完。
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from src.db.handoff_registry import MISSING_SEMANTICS, UNIT_DOMAIN
from src.mcp_shared.trading_session import session_minutes_between

__all__ = [
    "CELL_KEYS",
    "CELL_MISSING",
    "CELL_OPTIONAL_KEYS",
    "CELL_UNITS",
    "CONTAINER_UNITS",
    "INTEGER_UNITS",
    "CellError",
    "assert_cell",
    "cell",
    "is_stale",
    "mark_stale",
]

_CN_TZ = timezone(timedelta(hours=8))

#: 一格必有的七个键(顺序即印出顺序)
CELL_KEYS: tuple[str, ...] = ("v", "unit", "data_date", "as_of", "source", "missing", "stale")
#: 允许附带的键(构建函数写口径注:例 §1.4 `amount_ratio_same_time` 退到时段剖面时 `basis='profile'`)
CELL_OPTIONAL_KEYS: tuple[str, ...] = ("basis", "note")
#: 单位词表(唯一真相 = `handoff_registry.UNIT_DOMAIN` 的键)
CELL_UNITS: frozenset[str] = frozenset(UNIT_DOMAIN)
#: 读数格里合法的缺失语义 = 五值去掉 `true_zero`(理由见模块头)
CELL_MISSING: tuple[str, ...] = tuple(m for m in MISSING_SEMANTICS if m != "true_zero")

#: 只收非数值的单位(`n/a`:状态词 · 名单)· `bool` 收真假 · `time_of_day` 收 "HH:MM[:SS]"
_NON_NUMERIC_UNITS = frozenset({"n/a"})
#: 🔴 回修 M2(2026-11-23):容器值(列表 / 字典)只在这些单位下收;其余单位只收标量
CONTAINER_UNITS: frozenset[str] = frozenset({"n/a"})
#: 🔴 回修 6:个数类单位只收整数(3.0 这样整数值的浮点照收)
INTEGER_UNITS: frozenset[str] = frozenset({"count", "shares", "days"})
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d(:[0-5]\d)?$")


class CellError(ValueError):
    """读数格形状不合法(构造时就抛 —— 一个错形状的格比没有格更坏:读方会把它当真值用)."""


def _iso_date(x: Any, *, field: str) -> str | None:
    if x is None:
        return None
    if isinstance(x, datetime):
        return _as_cn(x).date().isoformat()
    if isinstance(x, date):
        return x.isoformat()
    if isinstance(x, str):
        try:
            return date.fromisoformat(x[:10]).isoformat()
        except ValueError as e:
            raise CellError(f"{field}={x!r} 不是 ISO 日期") from e
    raise CellError(f"{field} 须为 date / ISO 字符串 / None · 收到 {type(x).__name__}")


def _as_cn(dt: datetime) -> datetime:
    """naive 时刻按北京时刻读(本项目一切盘中时刻都是北京时刻 · `src/core/time_utils.py:36`)."""
    return dt.replace(tzinfo=_CN_TZ) if dt.tzinfo is None else dt.astimezone(_CN_TZ)


def _iso_ts(x: Any, *, field: str) -> str | None:
    if x is None:
        return None
    if isinstance(x, datetime):
        return _as_cn(x).isoformat(timespec="seconds")
    if isinstance(x, date):
        raise CellError(f"{field} 须带时刻(datetime)· 收到只有日期的 {x!r}")
    if isinstance(x, str):
        _require_time_part(x, field=field)
        return _as_cn(_parse_ts(x, field=field)).isoformat(timespec="seconds")
    raise CellError(f"{field} 须为 datetime / ISO 字符串 / None · 收到 {type(x).__name__}")


def _require_time_part(s: str, *, field: str) -> None:
    """🔴 回修 6:截点串必须带时刻 —— 只有日期的串会被补成午夜,冒充一个时刻(盘中格立刻判陈旧)."""
    t = s.strip()
    if len(t) <= 10 or t[10] not in "T ":
        raise CellError(f"{field}={s!r} 只有日期没有时刻 —— 截点须带时刻(YYYY-MM-DDTHH:MM[:SS])")


def _parse_ts(s: str, *, field: str) -> datetime:
    try:
        return datetime.fromisoformat(s)
    except ValueError as e:
        raise CellError(f"{field}={s!r} 不是 ISO 时刻") from e


def _json_scalar_ok(x: Any) -> bool:
    if x is None or isinstance(x, bool | str | int):
        return True
    if isinstance(x, float):
        return math.isfinite(x)
    return False


def _json_value_ok(x: Any, depth: int = 0) -> bool:
    """能原样进 JSON 的值:有限数 · 字符串 · 布尔 · None · 列表 / 字典(键是字符串)逐层同核."""
    if depth > 6:
        return False
    if _json_scalar_ok(x):
        return True
    if isinstance(x, list | tuple):
        return all(_json_value_ok(y, depth + 1) for y in x)
    if isinstance(x, dict):
        return all(isinstance(k, str) and _json_value_ok(y, depth + 1) for k, y in x.items())
    return False


def _check_value(v: Any, unit: str) -> None:
    if v is None:
        return
    # 🔴 回修 M2:非有限数(±inf · NaN)对任何单位都拒 —— inf 进格后 json.dumps 出 Infinity(非法 JSON)
    if isinstance(v, float) and not math.isfinite(v):
        raise CellError(f"值是 {v}(非有限数 · NaN / ±inf)—— 数不出就写 v=None 并给 missing")
    if isinstance(v, list | tuple | dict | set | frozenset):
        if unit not in CONTAINER_UNITS:
            raise CellError(
                f"unit={unit} 不收容器值(列表 / 字典只许 {sorted(CONTAINER_UNITS)})· 收到 {type(v).__name__}"
            )
        if isinstance(v, set | frozenset) or not _json_value_ok(v):
            raise CellError("容器值里有进不了 JSON 的东西(集合 · 非有限数 · 非字符串键 · 任意对象)")
        return
    if unit in _NON_NUMERIC_UNITS:
        if not _json_scalar_ok(v):
            raise CellError(f"unit={unit} 只收字符串 / 数 / 布尔 · 收到 {type(v).__name__}")
        return
    if unit == "time_of_day":
        if not isinstance(v, str) or not _TIME_RE.match(v):
            raise CellError(f"unit=time_of_day 的值须为 'HH:MM' / 'HH:MM:SS' · 收到 {v!r}")
        return
    if unit == "bool":
        if not isinstance(v, bool):
            raise CellError(f"unit=bool 的值须为 True / False · 收到 {v!r}")
        return
    if isinstance(v, bool) or not isinstance(v, int | float):
        raise CellError(f"unit={unit} 的值须为数 · 收到 {type(v).__name__} {v!r}")
    if unit in INTEGER_UNITS and not float(v).is_integer():
        raise CellError(f"unit={unit} 是个数口径,值须为整数 · 收到 {v!r}")
    lo, hi = UNIT_DOMAIN[unit]
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        raise CellError(
            f"值 {v} 超出 unit={unit} 的值域 [{lo}, {hi}](`handoff_registry.UNIT_DOMAIN` · 多半是单位登错或没换算)"
        )


def _validate(
    v: Any,
    unit: Any,
    data_date: str | None,
    as_of: str | None,
    source: Any,
    missing: Any,
    stale: Any,
    now: datetime | None = None,
) -> None:
    if not isinstance(unit, str) or unit not in CELL_UNITS:
        raise CellError(
            f"unit={unit!r} 不在单位词表 {sorted(CELL_UNITS)}(`handoff_registry.UNIT_DOMAIN`)"
        )
    if missing is not None:
        if missing == "true_zero":
            raise CellError(
                "missing='true_zero' 不能进读数格:数出来是 0 ⇒ v=0 且 missing=None(W0-SPEC §1.1)"
            )
        if missing not in CELL_MISSING:
            raise CellError(f"missing={missing!r} 不在缺失语义 {list(CELL_MISSING)}")
        if v is not None:
            raise CellError(
                f"missing={missing!r} 非空而 v={v!r} 非空 —— 缺位的格 v 必为 None(W0-SPEC §1.1)"
            )
    elif v is None:
        # 🔴 回修 M1:值空而缺失语义也空 ⇒ 读方分不清它是 0 还是缺位
        raise CellError(
            "v=None 而 missing=None —— 数不出就写缺失语义(not_collected / unknown …),数出来是 0 就写 v=0"
        )
    _check_value(v, unit)
    if not isinstance(source, str) or not source.strip():
        raise CellError("source 必填(真实来源 · 应急口那一拍写应急口的来源常量)")
    if v is not None and data_date is None and as_of is None:
        raise CellError("有值的格必须带 data_date 或 as_of(没有截点就判不了陈旧)")
    if not isinstance(stale, bool):
        raise CellError(f"stale 须为 bool · 收到 {stale!r}")
    # 🔴 回修 6:数据日 / 截点不许在未来(参照时刻 = 调用方给的 now · 不给 ⇒ 北京墙钟;
    #    回放时墙钟只会比回放时刻更晚 ⇒ 只放宽、不误拒)
    ref = _as_cn(now) if now is not None else datetime.now(_CN_TZ)
    if data_date is not None and data_date > ref.date().isoformat():
        raise CellError(
            f"data_date={data_date} 晚于参照时刻 {ref.date().isoformat()} —— 数据日不能是未来日"
        )
    if as_of is not None and _parse_ts(as_of, field="as_of") > ref + timedelta(minutes=1):
        raise CellError(
            f"as_of={as_of} 晚于参照时刻 {ref.isoformat(timespec='seconds')} —— 截点不能在未来"
        )


def _as_of_lag_note(data_date: str | None, as_of: str | None) -> str | None:
    """截点早于数据日一天以上 ⇒ 一句提示(不拒 · 回修 6)."""
    if not data_date or not as_of:
        return None
    ao_day = _as_cn(_parse_ts(as_of, field="as_of")).date()
    if (date.fromisoformat(data_date) - ao_day).days > 1:
        return f"截点 {ao_day.isoformat()} 早于数据日 {data_date} 一天以上(夜版与盘中两种陈旧判法会给相反答案)"
    return None


def cell(
    v: Any,
    unit: str,
    data_date: Any,
    as_of: Any,
    source: str,
    missing: str | None = None,
    *,
    stale: bool = False,
    basis: str | None = None,
    note: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """造一格(不合法就抛 `CellError`)。

    - `data_date`:这一格的数据日(`date` / ISO 字符串 / None)· 夜版格必有
    - `as_of`:截点时刻(`datetime` / ISO 字符串 / None · naive 按北京时刻读)· 盘中格必有
    - `missing`:缺位时五值之一(去 `true_zero`)· 给了它 `v` 必须是 None
    - `stale`:缺省 False;要按字典的保鲜分钟数 / 期望数据日判,用 `mark_stale`
    - `v` 是 `Decimal`(PG numeric 列)⇒ 转 float 再进格(JSON 读方不认 Decimal)
    - `now`:参照时刻(构建函数传它自己的 `as_of`)· 数据日 / 截点晚于它 ⇒ 抛;不给 ⇒ 北京墙钟
    - 截点早于数据日一天以上 ⇒ 不拒,格里加一句 `note`(两种陈旧判法会给相反答案)
    """
    if isinstance(v, Decimal):
        v = float(v)
    dd = _iso_date(data_date, field="data_date")
    ao = _iso_ts(as_of, field="as_of")
    _validate(v, unit, dd, ao, source, missing, stale, now)
    lag = _as_of_lag_note(dd, ao)
    if lag:
        note = f"{note} · {lag}" if note else lag
    out: dict[str, Any] = {
        "v": v,
        "unit": unit,
        "data_date": dd,
        "as_of": ao,
        "source": source,
        "missing": missing,
        "stale": stale,
    }
    if basis is not None:
        out["basis"] = str(basis)
    if note is not None:
        out["note"] = str(note)
    return out


def assert_cell(obj: Any) -> dict[str, Any]:
    """核一个现成的对象是不是合法读数格(读口出门前 / 单测里用)· 合法返回原对象,不合法抛 `CellError`."""
    if not isinstance(obj, Mapping):
        raise CellError(f"读数格须为 dict · 收到 {type(obj).__name__}")
    keys = set(obj)
    lacking = [k for k in CELL_KEYS if k not in keys]
    if lacking:
        raise CellError(f"读数格缺键 {lacking}")
    extra = sorted(keys - set(CELL_KEYS) - set(CELL_OPTIONAL_KEYS))
    if extra:
        raise CellError(f"读数格多出键 {extra}(允许附带的只有 {list(CELL_OPTIONAL_KEYS)})")
    dd = obj["data_date"]
    if dd is not None and (not isinstance(dd, str) or _iso_date(dd, field="data_date") != dd):
        raise CellError(f"data_date={dd!r} 须为 YYYY-MM-DD 字符串")
    ao = obj["as_of"]
    if ao is not None:
        if not isinstance(ao, str):
            raise CellError(f"as_of={ao!r} 须为 ISO 时刻字符串")
        _require_time_part(ao, field="as_of")
        if _parse_ts(ao, field="as_of").tzinfo is None:
            raise CellError(f"as_of={ao!r} 须带时区(北京时刻 +08:00)")
    _validate(obj["v"], obj["unit"], dd, ao, obj["source"], obj["missing"], obj["stale"])
    return dict(obj)


def is_stale(
    c: Mapping[str, Any],
    now: datetime,
    fresh_minutes: int | float | None = None,
    expect_data_date: Any = None,
) -> bool:
    """这一格陈不陈旧(纯函数 · 「此刻」由调用方给)。两种判法,给了哪个用哪个,两个都给 ⇒ 任一不过即陈旧:

    - 盘中格:`fresh_minutes`(读数字典里这个键的保鲜分钟数)⇒ `as_of` 到 `now` 之间落在**连续竞价时段**里的分钟数
      超过它即陈旧(🔴 回修 M4:午休 · 收盘后 · 休市日不计保鲜时间 —— 11:30 那一拍到 13:00 前、14:55 那一拍到次日开盘前
      都算新鲜 · 时段判法只在 `src/mcp_shared/trading_session.py` 一处);没有 `as_of` 的格判不了新鲜 ⇒ 陈旧。
    - 夜版格:`expect_data_date`(通常 = 上一交易日)⇒ `data_date` **早于**它即陈旧;没有 `data_date` ⇒ 陈旧。
      比它新不算陈旧(例:收盘后夜链已出当天的行、读方仍按「上一交易日」期望去读 —— 新数不是旧数)。

    缺位的格(`missing` 非空)不判陈旧 ⇒ 返回 False:它没有值,缺位已经由 `missing` 说清,
    再标一层陈旧是双重标注(读方会把「缺」读成「旧值」)。两个判法都没给 ⇒ 抛 ValueError(不猜判法)。
    """
    if fresh_minutes is None and expect_data_date is None:
        raise ValueError("is_stale 要 fresh_minutes(盘中格)或 expect_data_date(夜版格)之一")
    if c.get("missing") is not None:
        return False
    stale = False
    if fresh_minutes is not None:
        ao = c.get("as_of")
        if not ao:
            stale = True
        else:
            t = ao if isinstance(ao, datetime) else _parse_ts(str(ao), field="as_of")
            stale = stale or session_minutes_between(t, now) > float(fresh_minutes)
    if expect_data_date is not None:
        want = _iso_date(expect_data_date, field="expect_data_date")
        got = c.get("data_date")
        got_iso = None if got is None else _iso_date(got, field="data_date")
        stale = stale or got_iso is None or (want is not None and got_iso < want)
    return stale


def mark_stale(
    c: Mapping[str, Any],
    now: datetime,
    fresh_minutes: int | float | None = None,
    expect_data_date: Any = None,
) -> dict[str, Any]:
    """返回一份 `stale` 按 `is_stale` 判过的副本(不改入参)."""
    out = dict(c)
    out["stale"] = is_stale(c, now, fresh_minutes=fresh_minutes, expect_data_date=expect_data_date)
    return out
