"""读数字典加载器 · `config/reading_dictionary.yaml` 的唯一读口(重大修复 W1b · 2026-11-23).

## 它是什么

列字典(`config/data_dictionary.yaml` · 读口 `src/core/data_dictionary.py`)答「这张表 / 这一列是什么、单位是什么」;
**读数字典答「给执行官看的这一格答什么问题、改变哪个决定、截点是哪一拍、缺了写什么、机器核他引的数时容差多少」**。
它指向列字典里的表列(`source`),**不把列字典的内容抄一遍**;单位必须与列字典里那一列的单位一致
(检查器 `scripts/audit_reading_dictionary.py` 核)。

| 消费方 | 读什么 |
|---|---|
| 买入写口的「所引读数」核(W4 · W0-SPEC §4 行为表三) | `reading(key)` 认键(字典里没有 ⇒ 拒)· `within_tolerance(key, cited, truth)` 判差 · `missing_values(key)` |
| 读数格构建函数 / 对象卡(W2 · W3) | `fresh_minutes(key)` 判陈旧(`src/mcp_shared/cells.is_stale`)· `unit_of(key)` 造格 |
| 判断栏条件(W3 `record_card_judgement` · W0-SPEC §1.6) | `keys()` —— 条件只许引字典里的键 |
| 生成件 `scripts/gen_readings_doc.py` → `docs/generated/READINGS.md` | `readings()` · `families()` 全量 |
| 检查器 `scripts/audit_reading_dictionary.py` | `validate()` 结构核 + 自己的迁移 / 列字典交叉核 |

## 每条的字段(派工单 WO-W1b §三)

`key` 是 yaml 映射的键;其余见 `REQUIRED_FIELDS`。`tolerance` 可写 `null` ⇒ 按单位推缺省
(家数类 0 · 百分比类 0.5 个百分点 · 价格类 0.5% · W0-SPEC §4 行为表三);推不出(金额 · 比值 · 状态词 · 时刻)⇒ 必须显式写。
时刻类读数单位记 `n/a`(单位词表里没有时刻单位),容差显式写 `{kind: minutes, value: 5}`。

🔴 同一个 yaml 映射里键写两遍,`yaml.safe_load` 会静默留后一份 ⇒ 本读口用不许重复键的加载器,重复即抛。
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from src.db.handoff_registry import MISSING_SEMANTICS, UNIT_DOMAIN

DICT_PATH = Path(__file__).resolve().parents[2] / "config" / "reading_dictionary.yaml"

#: 每条必有的字段(`key` 是映射键 · 不在此列)· `synonym_family` 可空,其余不许空
REQUIRED_FIELDS: tuple[str, ...] = (
    "name",
    "answers",
    "changes",
    "source",
    "unit",
    "denominator",
    "as_of_rule",
    "missing_rule",
    "sample_unit",
    "fresh_minutes",
    "emergency",
    "tolerance",
    "cannot_judge",
    "basis",
    "synonym_family",
)
#: 可空的字段(写 `null`)
NULLABLE_FIELDS: frozenset[str] = frozenset({"fresh_minutes", "tolerance", "synonym_family"})
#: 可选字段:`planned` = 源表还没建(写哪一包 · 哪一节)· `exposed_at` = 哪些读口 / 卡印这一格 · `note`
OPTIONAL_FIELDS: frozenset[str] = frozenset({"planned", "exposed_at", "note"})

#: 键的前缀 = 它属于哪一类对象(四张卡 · W0-SPEC §1.5)
KEY_PREFIXES: tuple[str, ...] = ("account", "market", "line", "stock")
KEY_RE = re.compile(r"^(account|market|line|stock)\.[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$")

#: 独立样本单位(WO-W1b:票日 / 线日 / 交易日;另有账户日 · 仓日 · 事件)
SAMPLE_UNITS: frozenset[str] = frozenset(
    {"stock_day", "line_day", "trade_day", "account_day", "position_day", "event"}
)
#: 行情走应急口时有没有(`inventory/B1` §10)
EMERGENCY_VALUES: frozenset[str] = frozenset({"yes", "no", "derived"})
#: 读数格合法的缺失语义 = 五值去 `true_zero`(W0-SPEC §1.1 · 与 `src/mcp_shared/cells.CELL_MISSING` 同一判法)
MISSING_VALUES: tuple[str, ...] = tuple(m for m in MISSING_SEMANTICS if m != "true_zero")
#: 容差种类:abs = |差| ≤ value(读数自己的单位)· rel = |差| / |真值| ≤ value · minutes = 时刻差 ≤ value 分钟 ·
#:   exact = 必须相等 · 🔴 回修 8(2026-11-23 主会话定):
#:   rel_or_abs = |差| ≤ max(value × |真值|, floor)(金额类:执行官引数时会四舍五入,只按相对差会把对的引用错拒)·
#:   norm_exact = 去首尾空白、不分大小写后相等(文本枚举:线状态 · 可买性 · 角色 …)·
#:   presence = 只核「那一拍这一格有值」,不比内容(一句判断 · 列表 · 字典类的格)
TOLERANCE_KINDS: frozenset[str] = frozenset(
    {"abs", "rel", "minutes", "exact", "rel_or_abs", "norm_exact", "presence"}
)
#: 不带数值参数的容差种类
VALUELESS_KINDS: frozenset[str] = frozenset({"exact", "norm_exact", "presence"})
#: 按单位推的缺省容差(W0-SPEC §4 行为表三:家数类 0 · 百分比类 ±0.5 个百分点 · 价格类 ±0.5%)
#:   比例 0~1 / 分位 0~1 的 0.5 个百分点 = 0.005;布尔 = 必须相等。
#:   金额(yuan · yuan_yi)· 无量纲比值(ratio)· 状态词与时刻(n/a)推不出 ⇒ 条目必须显式写。
DEFAULT_TOLERANCE_BY_UNIT: dict[str, dict[str, Any]] = {
    "count": {"kind": "abs", "value": 0},
    "shares": {"kind": "abs", "value": 0},
    "days": {"kind": "abs", "value": 0},
    "pct_0_100": {"kind": "abs", "value": 0.5},
    "pct_0_1": {"kind": "abs", "value": 0.005},
    "quantile_0_1": {"kind": "abs", "value": 0.005},
    "price_yuan": {"kind": "rel", "value": 0.005},
    "index_point": {"kind": "rel", "value": 0.005},
    "bool": {"kind": "exact", "value": None},
    # 🔴 回修 8 / 9(2026-11-23 主会话定):金额类「相对 5% 与绝对下限取大」(下限 500 万元 · 亿元口径 0.05)·
    #    时刻类 ±5 分钟(W0-SPEC §4 行为表三写了而原缺省表里没有)
    "yuan": {"kind": "rel_or_abs", "value": 0.05, "floor": 5_000_000.0},
    "yuan_yi": {"kind": "rel_or_abs", "value": 0.05, "floor": 0.05},
    "time_of_day": {"kind": "minutes", "value": 5},
}

_CACHE: dict[str, Any] | None = None


class ReadingDictionaryError(ValueError):
    """字典文件本身读不成(重复键 · 不是映射)."""


class TruthMissing(ValueError):  # noqa: N818 · 名字照主会话给 W4 的接口名
    """🔴 回修 M5:真值缺位(None · NaN · ±inf)—— 写口对它**放行**并要 `gaps` 里的缺位说明(W0-SPEC §4:缺位不当否定)."""


class ToleranceUndefined(ValueError):  # noqa: N818 · 同上
    """🔴 回修 M5:这个键的容差没登也推不出 —— 写口对它**要拦**(字典没登全,别当缺位放过去)."""


class _UniqueKeyLoader(yaml.SafeLoader):
    """同一映射里重复的键 ⇒ 抛(`safe_load` 默认留后一份,一条登记会静默消失)."""


def _construct_mapping(loader: _UniqueKeyLoader, node: yaml.MappingNode, deep: bool = False) -> Any:
    seen: set[Any] = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in seen:
            raise ReadingDictionaryError(
                f"重复键 {key!r}(第 {key_node.start_mark.line + 1} 行)· 同一映射里一个键只能登一次"
            )
        seen.add(key)
    return loader.construct_mapping(node, deep=deep)


_UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_mapping,  # type: ignore[arg-type]
)


def parse(text: str) -> dict[str, Any]:
    """解析一份字典文本(不许重复键)· 检查器的反向自测也走这里."""
    data = yaml.load(text, Loader=_UniqueKeyLoader) or {}  # noqa: S506 · SafeLoader 子类
    if not isinstance(data, dict):
        raise ReadingDictionaryError("读数字典顶层须为映射")
    return data


def load(path: Path | None = None) -> dict[str, Any]:
    """整份字典(带 cache · 测试用 `reset_cache()`)。文件缺失 ⇒ 抛,不静默当成空(它是读口不是可选项)."""
    global _CACHE
    if path is not None:
        return parse(path.read_text(encoding="utf-8"))
    if _CACHE is None:
        _CACHE = parse(DICT_PATH.read_text(encoding="utf-8"))
    return _CACHE


def reset_cache() -> None:
    global _CACHE
    _CACHE = None


def _norm_emergency(v: Any) -> Any:
    # yaml 1.1 把裸写的 yes / no 读成布尔 ⇒ 读口按原意归回
    if v is True:
        return "yes"
    if v is False:
        return "no"
    return v


def _norm_entry(key: str, raw: Mapping[str, Any]) -> dict[str, Any]:
    e = dict(raw)
    e["key"] = key
    if "emergency" in e:
        e["emergency"] = _norm_emergency(e["emergency"])
    return e


def readings(data: Mapping[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """键 → 条目(条目里补上 `key`)."""
    d = load() if data is None else data
    raw = d.get("readings") or {}
    if not isinstance(raw, Mapping):
        return {}  # 形状错 ⇒ validate / 检查器点名(shape_problems)· 读口不崩
    return {
        str(k): _norm_entry(str(k), v or {})
        for k, v in raw.items()
        if isinstance(v, Mapping) or v is None
    }


def reading(key: str) -> dict[str, Any] | None:
    """一个键的条目 · 字典里没有 ⇒ None(写口据此拒「引了字典里没有的键」)."""
    return readings().get(key)


def keys() -> frozenset[str]:
    return frozenset(readings())


def families(data: Mapping[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """同义族 → {question, canonical, members[]}."""
    d = load() if data is None else data
    raw = d.get("synonym_families") or {}
    if not isinstance(raw, Mapping):
        return {}
    return {str(k): dict(v or {}) for k, v in raw.items() if isinstance(v, Mapping) or v is None}


def unit_of(key: str) -> str | None:
    e = reading(key)
    return None if e is None else str(e.get("unit"))


def _trim(x: float, n: int) -> str:
    """定小数位后去掉尾随 0(5.6745 → 5.67 · 25.0 → 25 · −0.001 → 0)."""
    s = f"{x:.{n}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def display_value(key: str, v: Any) -> str:
    """一条读数的值 → 给人看的写法:按读数字典里这个键的**单位**定小数位与后缀(台账 #1305 · 卡面原样印 4 位小数).

    守的对象:指令卡 / 面板上的所引读数 —— 只管「怎么印」,不改值、不参与任何核对(核对走 `within_tolerance`)。
    缺(None)⇒「—」;布尔 ⇒ 是 / 否;字典里没有的键或非数值 ⇒ 数值按 2 位小数、其余原样。
    """
    if v is None:
        return "—"
    unit = unit_of(key) if key else None
    if isinstance(v, bool) or (unit == "bool" and v in (0, 1)):
        return "是" if v else "否"
    if not isinstance(v, (int, float)):
        return str(v)
    x = float(v)
    if x != x or x in (float("inf"), float("-inf")):
        return "—"
    if unit == "pct_0_100":
        return f"{_trim(x, 2)}%"
    if unit == "pct_0_1":
        return f"{_trim(x * 100, 1)}%"
    if unit in ("count", "shares", "days"):
        return str(int(round(x))) if abs(x - round(x)) < 1e-9 else _trim(x, 2)
    if unit == "yuan":
        if abs(x) >= 1e8:
            return f"{_trim(x / 1e8, 2)} 亿元"
        if abs(x) >= 1e4:
            return f"{_trim(x / 1e4, 1)} 万元"
        return f"{_trim(x, 0)} 元"
    if unit == "yuan_yi":
        return f"{_trim(x, 2)} 亿"
    if unit == "price_yuan":
        s = f"{x:.3f}"
        return s[:-1] if s.endswith("0") else s
    if unit == "score_0_100":
        return _trim(x, 1)
    return _trim(x, 2)


def fresh_minutes(key: str) -> int | None:
    """盘中格的保鲜分钟数 · 夜版格 / 不认得的键 ⇒ None."""
    e = reading(key)
    v = None if e is None else e.get("fresh_minutes")
    return None if v is None else int(v)


def missing_values(key: str) -> tuple[str, ...]:
    """这个键缺位时可能写的缺失语义(`missing_rule.values`)."""
    e = reading(key) or {}
    mr = e.get("missing_rule") or {}
    return tuple(str(x) for x in (mr.get("values") or []))


def default_tolerance(unit: str) -> dict[str, Any] | None:
    t = DEFAULT_TOLERANCE_BY_UNIT.get(unit)
    return None if t is None else dict(t)


def tolerance_for(entry_or_key: str | Mapping[str, Any]) -> dict[str, Any] | None:
    """一条的容差:显式写的优先;`null` ⇒ 按单位推缺省(`inferred=True`);推不出 ⇒ None."""
    e = reading(entry_or_key) if isinstance(entry_or_key, str) else entry_or_key
    if not e:
        return None
    t = e.get("tolerance")
    if isinstance(t, Mapping):
        out = {"kind": t.get("kind"), "value": t.get("value"), "inferred": False}
        if "floor" in t:
            out["floor"] = t.get("floor")
        return out
    d = default_tolerance(str(e.get("unit")))
    return None if d is None else {**d, "inferred": True}


def _minutes_of(x: Any) -> float | None:
    """'10:05' / '10:05:30' / ISO 时刻 → 当天第几分钟(只比同一天的时刻)."""
    s = str(x)
    m = re.search(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", s)
    if not m:
        return None
    h, mi, se = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    return h * 60 + mi + se / 60.0


def _truth_missing(truth: Any) -> bool:
    if truth is None:
        return True
    if isinstance(truth, float | Decimal):
        try:
            return not math.isfinite(float(truth))
        except (OverflowError, ValueError):
            return True
    return False


def _norm_text(x: Any) -> str:
    return str(x).strip().casefold()


def within_tolerance(
    entry_or_key: str | Mapping[str, Any], cited: Any, truth: Any
) -> tuple[bool, Any]:
    """执行官写的值 `cited` 与卡面真值 `truth` 差不差过容差(纯函数 · W4 的「所引读数对事实」那一步用).

    返回 (是否在容差内, 差)。两种不比的情形用**两个不同的异常类**(都继承 ValueError · 回修 M5):
    - `TruthMissing`:真值缺位(None · NaN · ±inf)⇒ 写口放行并要 `gaps` 里的缺位说明(W0-SPEC §4)
    - `ToleranceUndefined`:这个键的容差没登也推不出 ⇒ 写口要拦(字典没登全)
    种类:abs · rel · rel_or_abs(max(value×|真值|, floor))· minutes · exact · norm_exact(去空白不分大小写)·
    presence(只核这一格有值 · 不比内容)。
    """
    if _truth_missing(truth):
        raise TruthMissing("真值缺位(None / NaN / ±inf)⇒ 按缺位处理(gaps),不比容差")
    t = tolerance_for(entry_or_key)
    if t is None:
        raise ToleranceUndefined("这个键的容差没登也推不出 —— 先补字典")
    kind = t["kind"]
    val = float(t.get("value") or 0.0)
    if kind == "presence":
        return True, None
    if kind == "exact":
        return cited == truth, None if cited == truth else {"cited": cited, "truth": truth}
    if kind == "norm_exact":
        ok = cited is not None and _norm_text(cited) == _norm_text(truth)
        return ok, None if ok else {"cited": cited, "truth": truth}
    if kind == "minutes":
        a, b = _minutes_of(cited), _minutes_of(truth)
        if a is None or b is None:
            return False, None
        diff = abs(a - b)
        return diff <= val, round(diff, 2)
    try:
        a, b = float(cited), float(truth)
    except (TypeError, ValueError):
        return False, None
    if not math.isfinite(a):
        return False, None
    diff = abs(a - b)
    if kind == "abs":
        return diff <= val + 1e-12, round(diff, 6)
    if kind == "rel":
        if b == 0:
            return diff == 0, round(diff, 6)
        rel = diff / abs(b)
        return rel <= val + 1e-12, round(rel, 6)
    if kind == "rel_or_abs":
        allowed = max(val * abs(b), float(t.get("floor") or 0.0))
        return diff <= allowed + 1e-12, round(diff, 6)
    raise ToleranceUndefined(f"容差种类 {kind!r} 不认得")


def _nonempty_str(v: Any, n: int = 2) -> bool:
    return isinstance(v, str) and len(v.strip()) >= n


#: 🔴 回修 7 ①:绝对差容差占单位值域跨度的上限(超过 ⇒ 量级与单位不配:例 pct_0_1 配 abs 0.5 = 50 个百分点)
ABS_TOLERANCE_MAX_SPAN_FRAC = 0.01
#: 相对差容差的上限(超过 20% 的「容差」等于不核)
REL_TOLERANCE_MAX = 0.2
#: 时刻容差的上限(分钟)
MINUTES_TOLERANCE_MAX = 30
#: 只配状态词 / 列表 / 一句话(n/a)的容差种类 · 时刻容差只配时刻单位与 n/a
_TEXT_ONLY_KINDS = frozenset({"norm_exact", "presence"})


def _tolerance_magnitude_problems(p: str, kind: Any, value: Any, unit: Any) -> list[str]:
    """容差的量级与单位值域配不配(回修 7 ①)· 推不出跨度的单位(无界)只核种类与单位的搭配."""
    out: list[str] = []
    if unit not in UNIT_DOMAIN:
        return out
    if kind in _TEXT_ONLY_KINDS and unit != "n/a":
        out.append(
            f"{p}.tolerance.kind={kind} 只配 n/a(状态词 / 列表 / 一句话)· unit={unit} 是要比数的 ⇒ 等于不核"
        )
    if kind == "minutes" and unit not in ("time_of_day", "n/a"):
        out.append(f"{p}.tolerance.kind=minutes 只配时刻(time_of_day / n/a)· unit={unit}")
    if not isinstance(value, int | float) or isinstance(value, bool):
        return out
    lo, hi = UNIT_DOMAIN[unit]
    if kind == "abs" and lo is not None and hi is not None and hi > lo:
        lim = (hi - lo) * ABS_TOLERANCE_MAX_SPAN_FRAC
        if value > lim:
            out.append(
                f"{p}.tolerance abs {value} 与单位 {unit} 的值域 [{lo}, {hi}] 量级不配(上限 {lim:g} · 多半是 0~1 与 0~100 口径混了)"
            )
    if kind in ("rel", "rel_or_abs") and value > REL_TOLERANCE_MAX:
        out.append(f"{p}.tolerance 相对差 {value} > {REL_TOLERANCE_MAX}(这样的容差等于不核)")
    if kind == "minutes" and value > MINUTES_TOLERANCE_MAX:
        out.append(f"{p}.tolerance 时刻差 {value} 分钟 > {MINUTES_TOLERANCE_MAX}")
    return out


def validate_entry(key: str, e: Mapping[str, Any], fams: Mapping[str, Any]) -> list[str]:
    """一条的结构核(纯函数 · 不碰迁移 / 列字典 —— 那两样归检查器)."""
    probs: list[str] = []
    p = f"readings.{key}"
    if not KEY_RE.match(key):
        probs.append(f"{p}: 键须形如 <{'|'.join(KEY_PREFIXES)}>.<小写下划线名>")
    for f in REQUIRED_FIELDS:
        if f not in e:
            probs.append(f"{p}.{f} 缺")
        elif e[f] is None and f not in NULLABLE_FIELDS:
            probs.append(f"{p}.{f} 不许为空")
    unknown = sorted(set(e) - set(REQUIRED_FIELDS) - OPTIONAL_FIELDS - {"key"})
    if unknown:
        probs.append(f"{p}: 不认得的字段 {unknown}")
    for f in (
        "name",
        "answers",
        "changes",
        "source",
        "as_of_rule",
        "cannot_judge",
        "basis",
        "denominator",
    ):
        if f in e and e[f] is not None and not _nonempty_str(e[f]):
            probs.append(f"{p}.{f} 须为非空字符串")
    unit = e.get("unit")
    if unit is not None and unit not in UNIT_DOMAIN:
        probs.append(f"{p}.unit={unit!r} 不在单位词表 {sorted(UNIT_DOMAIN)}")
    mr = e.get("missing_rule")
    if mr is not None:
        if not isinstance(mr, Mapping):
            probs.append(f"{p}.missing_rule 须为 {{values: [...], when: ...}}")
        else:
            vals = mr.get("values")
            if not isinstance(vals, list) or not vals:
                probs.append(f"{p}.missing_rule.values 须为非空列表(五值里缺位时写哪几个)")
            else:
                for v in vals:
                    if v == "true_zero":
                        probs.append(
                            f"{p}.missing_rule.values 含 true_zero —— 数出来是 0 写 v=0,不是缺位(W0-SPEC §1.1)"
                        )
                    elif v not in MISSING_SEMANTICS:
                        probs.append(f"{p}.missing_rule.values 含 {v!r} · 不在缺失语义五值")
            if not _nonempty_str(mr.get("when"), 4):
                probs.append(f"{p}.missing_rule.when 须写什么情形缺(≥4 字)")
    su = e.get("sample_unit")
    if su is not None and su not in SAMPLE_UNITS:
        probs.append(f"{p}.sample_unit={su!r} 不在 {sorted(SAMPLE_UNITS)}")
    fm = e.get("fresh_minutes")
    if fm is not None and (isinstance(fm, bool) or not isinstance(fm, int) or fm <= 0):
        probs.append(f"{p}.fresh_minutes 须为正整数分钟或 null(夜版格)")
    em = _norm_emergency(e.get("emergency"))
    if "emergency" in e and em not in EMERGENCY_VALUES:
        probs.append(f"{p}.emergency={em!r} 不在 {sorted(EMERGENCY_VALUES)}")
    tol = e.get("tolerance")
    if tol is None:
        if "tolerance" in e and unit in UNIT_DOMAIN and default_tolerance(str(unit)) is None:
            probs.append(
                f"{p}.tolerance 缺且单位 {unit!r} 推不出缺省(只有家数 / 百分比 / 价格 / 布尔有缺省)⇒ 显式写"
            )
    elif not isinstance(tol, Mapping):
        probs.append(f"{p}.tolerance 须为 {{kind, value}} 或 null")
    else:
        k = tol.get("kind")
        if k not in TOLERANCE_KINDS:
            probs.append(f"{p}.tolerance.kind={k!r} 不在 {sorted(TOLERANCE_KINDS)}")
        elif k not in VALUELESS_KINDS:
            v = tol.get("value")
            if isinstance(v, bool) or not isinstance(v, int | float) or v < 0:
                probs.append(f"{p}.tolerance.value 须为 ≥0 的数")
            if k == "rel_or_abs":
                fl = tol.get("floor")
                if isinstance(fl, bool) or not isinstance(fl, int | float) or fl < 0:
                    probs.append(f"{p}.tolerance.floor 须为 ≥0 的数(rel_or_abs 的绝对下限)")
            probs.extend(_tolerance_magnitude_problems(p, k, v, unit))
        else:
            probs.extend(_tolerance_magnitude_problems(p, k, None, unit))
    sf = e.get("synonym_family")
    if sf is not None and sf not in fams:
        probs.append(f"{p}.synonym_family={sf!r} 不在 synonym_families")
    ex = e.get("exposed_at")
    if ex is not None and (not isinstance(ex, list) or not all(_nonempty_str(x) for x in ex)):
        probs.append(f"{p}.exposed_at 须为非空字符串列表")
    pl = e.get("planned")
    if pl is not None and not _nonempty_str(pl, 4):
        probs.append(f"{p}.planned 须写哪一包 · 哪一节(≥4 字)")
    return probs


def validate_families(data: Mapping[str, Any]) -> list[str]:
    """同义族核:每族恰有一个正口(写明为什么)· 正口键在字典里且登回本族 · 成员字段齐 · 单位在词表."""
    probs: list[str] = []
    rs = readings(data)
    for fk, f in families(data).items():
        p = f"synonym_families.{fk}"
        if not _nonempty_str(f.get("question"), 4):
            probs.append(f"{p}.question 缺(这一族都在答哪个问题)")
        if not _nonempty_str(f.get("canonical_why"), 4):
            probs.append(f"{p}.canonical_why 缺(为什么是这一个当正口)")
        members = f.get("members") or []
        if not isinstance(members, list) or len(members) < 2:
            probs.append(f"{p}.members 须 ≥2 个(一个成员不成族)")
            members = members if isinstance(members, list) else []
        canon = [m for m in members if isinstance(m, Mapping) and m.get("canonical") is True]
        if len(canon) != 1:
            probs.append(f"{p}: 正口须恰有一个(现 {len(canon)} 个 · 成员 canonical: true)")
        ck = f.get("canonical")
        if not ck:
            probs.append(f"{p}.canonical 缺(指定正口的读数键)")
        elif ck not in rs:
            probs.append(f"{p}.canonical={ck!r} 不是字典里的读数键")
        else:
            if rs[ck].get("synonym_family") != fk:
                probs.append(f"{p}.canonical={ck!r} 那一条的 synonym_family 不是 {fk!r}")
            if canon and canon[0].get("key") != ck:
                probs.append(f"{p}: canonical 成员的 key 与族的 canonical 不是同一个")
        names: set[str] = set()
        for i, m in enumerate(members):
            mp = f"{p}.members[{i}]"
            if not isinstance(m, Mapping):
                probs.append(f"{mp} 须为映射")
                continue
            for fld in ("name", "defined_at", "unit", "denominator"):
                if not _nonempty_str(m.get(fld), 1):
                    probs.append(f"{mp}.{fld} 缺")
            nm = str(m.get("name") or "")
            if nm in names:
                probs.append(f"{mp}.name={nm!r} 族内重名(同名异物要各起各的名)")
            names.add(nm)
            if m.get("unit") is not None and m.get("unit") not in UNIT_DOMAIN:
                probs.append(f"{mp}.unit={m.get('unit')!r} 不在单位词表")
            if m.get("canonical") is not True and not _nonempty_str(m.get("differs"), 4):
                probs.append(f"{mp}.differs 缺(不是正口 ⇒ 写清与正口差在哪)")
            mk = m.get("key")
            if mk is not None:
                if mk not in rs:
                    probs.append(f"{mp}.key={mk!r} 不是字典里的读数键")
                elif rs[mk].get("synonym_family") != fk:
                    probs.append(f"{mp}.key={mk!r} 那一条的 synonym_family 不是 {fk!r}")
    # 反向:登了族却不在族成员里
    for k, e in rs.items():
        sf = e.get("synonym_family")
        if sf and sf in families(data):
            mkeys = {
                m.get("key")
                for m in (families(data)[sf].get("members") or [])
                if isinstance(m, Mapping)
            }
            if k not in mkeys:
                probs.append(f"readings.{k}.synonym_family={sf!r} 但族成员里没有它")
    return probs


def shape_problems(data: Any) -> list[str]:
    """🔴 回修 7 ③:字典文件形状核(不是映射 · 缺顶层键 · 条目不是映射)—— 点名哪一处,不让后面的核崩."""
    if not isinstance(data, Mapping):
        return [f"读数字典顶层须为映射 · 收到 {type(data).__name__}"]
    probs: list[str] = []
    if "readings" not in data:
        probs.append("缺顶层键 readings")
    raw = data.get("readings")
    if raw is not None and not isinstance(raw, Mapping):
        probs.append(f"readings 须为映射(键 → 条目)· 收到 {type(raw).__name__}")
    elif isinstance(raw, Mapping):
        for k, v in raw.items():
            if v is not None and not isinstance(v, Mapping):
                probs.append(f"readings.{k} 须为映射(一条的十几个字段)· 收到 {type(v).__name__}")
    fams = data.get("synonym_families")
    if fams is not None and not isinstance(fams, Mapping):
        probs.append(f"synonym_families 须为映射 · 收到 {type(fams).__name__}")
    elif isinstance(fams, Mapping):
        for k, v in fams.items():
            if v is not None and not isinstance(v, Mapping):
                probs.append(f"synonym_families.{k} 须为映射 · 收到 {type(v).__name__}")
            elif (
                isinstance(v, Mapping)
                and v.get("members") is not None
                and not isinstance(v.get("members"), list)
            ):
                probs.append(f"synonym_families.{k}.members 须为列表")
    return probs


def validate(data: Mapping[str, Any] | None = None) -> list[str]:
    """整份字典的结构核(纯函数 · 空 = 过)· 迁移里找不找得到表列、单位与列字典一不一致归检查器."""
    d = load() if data is None else data
    shape = shape_problems(d)
    if shape:
        return shape  # 形状错先点名 · 后面的核建立在形状对的前提上
    probs: list[str] = []
    rs = readings(d)
    if not rs:
        probs.append("readings 为空(一张什么都没登的字典 = 假绿)")
    fams = families(d)
    for k, e in rs.items():
        probs.extend(validate_entry(k, e, fams))
    probs.extend(validate_families(d))
    return probs


__all__ = [
    "DEFAULT_TOLERANCE_BY_UNIT",
    "DICT_PATH",
    "EMERGENCY_VALUES",
    "KEY_PREFIXES",
    "MISSING_VALUES",
    "REQUIRED_FIELDS",
    "SAMPLE_UNITS",
    "TOLERANCE_KINDS",
    "VALUELESS_KINDS",
    "ReadingDictionaryError",
    "ToleranceUndefined",
    "TruthMissing",
    "default_tolerance",
    "families",
    "fresh_minutes",
    "keys",
    "load",
    "missing_values",
    "parse",
    "reading",
    "readings",
    "reset_cache",
    "shape_problems",
    "tolerance_for",
    "unit_of",
    "validate",
    "validate_entry",
    "validate_families",
    "within_tolerance",
]
