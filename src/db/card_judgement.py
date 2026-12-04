"""夜里判断栏存取(重大修复 W3 第 1 组 · W0-SPEC §1.6 · 表 `card_judgement` · 迁移 0341 · DEC-338).

## 它是什么

夜里写给白天看的判断只有三样(§1.6):市场状态句(现成 `record_market_state_ruling` · 不归本模块)·
**线卡判断栏**(研判场线席:明天怎样算强 `strong_if` · 怎样算坏 `weak_if` · 线内角色 `roles` · 一条最强反方 `counter` ·
是不是明日主攻 `attack`)· **票卡判断栏**(庭:线级最强票的一句论点 `thesis` 与复核点 `review_point` · 改名前叫 `dead_line`「论点死线」)。
后两样住这张表,主键 `(service_date, kind, object_key)`;`service_date` = 这条判断服务的交易日(夜里写给明天)。

只是给执行官的参考,**不是买单**:不授权、不进任何闸;「明日主攻」也只是一个标记(夜里结算照样给它记分)。

## 条件(`strong_if` / `weak_if` / `review_point`)必须机器可判

一句条件 = `<读数字典的键> <比较符> <值> [@HH:MM]`,例 `line.n_sealed >= 5 @10:00`:

- 键只许取读数字典(`config/reading_dictionary.yaml` · 唯一读口 `src/core/reading_dictionary.py`)里的键;
  并且次日要由机器对着当天的 `line_tick_5min` / `line_member_tick` 结算(夜里结算 · `src/fetch/night_settlement.py`)
  ⇒ 只收源在这两张表里的键(字典 `source` 写 `line_tick_5min.<列>` / `line_member_tick.<列>`);其它键编得成句子也结算不了,拒。
- 线卡只许引 `line.*`(说的是这条线自己);票卡复核点可引 `stock.*`(这只票)或 `line.*`(它的线 · 要写 `line_key`)。
- 比较符 `>=` `<=` `>` `<` `==` `!=`(`≥` `≤` `≠` `=` 照收并规范成前者);数值类键收数,布尔键收 `true` / `false`,
  状态词键(容差 `norm_exact` 的 `n/a` 键 · 例 `line.line_state`)只收 `==` / `!=` 一个词;其中代码键(键名以 `_code` 结尾 ·
  `line.leader_code` 当天龙头 · `line.etf_code`)只收 `==` / `!=` 一个 6 位代码(例 `line.leader_code == XXXXXX` · 存成字符串,
  夜里结算按字面比),线键(`stock.line_key` 这只票归哪条线)只收 `==` / `!=` 一个规范线键 `reason:<题材词>`
  (例 `stock.line_key != reason:机器人` = 这只票不再归这条线 · 题材词带空格的写不进);列表 / 一句话类的键(容差 `presence`)拒。
- 可选时刻 `@HH:MM`(09:25 ~ 15:00 · 09:25 = 竞价那一拍):在那一刻(取不晚于它的最近一拍)判;不写时刻 = 数值与形态标记按当天任一拍成立即成立,
  状态型(值是状态词 / 代码 / 角色)按收盘那一拍判并带当天第一次成立的时刻(台账 #1325 · `night_settlement.STATE_UNITS`)。
  票的键(`stock.*`)竞价那一拍只有涨幅(`stock.pct_change @09:25` 收);别的键写 `@09:25` 拒,最早 `@09:31`(台账 #1349)。
- 🔴 写得进却第二天必然「判不出」的拒(重大修复 W3 回修 6 · 评审 D / L-4):
  竞价三键(`line_tick_5min.auction_*` · 只在竞价那一拍有数、常规拍恒空)**必须** `@09:25`;
  时刻落在竞价之后开盘之前(09:25 之后 ~ 09:30)或午休(11:30 之后 ~ 13:00 之前)⇒ 那一刻没有拍,拒;15:00 之后本来就越界。
- 百分数键(单位 `pct_0_100`)写了绝对值小于 1 的数 ⇒ 照收,返回里带一条提醒(多半是把 0 ~ 1 口径写进来了)。

编不成的句子拒收,`JudgementError.problems` 逐条点名是哪一句、为什么;有句子是因为**键**不可写被拒时,
末尾再加一条列出这类卡可写的键(`writable_keys_hint` · 线卡 / 票卡各自一份)。

## 写与读

- `write_judgement(conn, *, service_date, kind, object_key, fields, by_task) -> dict`:校验 → 规范化(条件存成编好的结构,
  原句留在 `text`)→ 按主键覆盖写(重写 = 覆盖 · `written_at` 记这一次 · 旧的结算清空,因为判断换了);**不提交**(调用方提交)。
  票卡写入时把这只票登进 `desk_watch_names`(服务日 · `by_task` = 写的那个任务)⇒ 第二天一定在盯盘面里、复核点结算得了;
  那天已登过(重写 / 别的任务点过名)不重复登。返回带 `warnings`(提醒 · 不拒)与 `watch_registered`。
  线卡写入时,`roles` 点到的票若这个服务日还没有夜版票卡 ⇒ **只登记、不当场建**(台账 #1291:一只约 25 秒,缺 4 只就超过
  MCP 60 秒时限):回执 `stock_cards` = `{already, queued, built: [], failed: []}`,`warnings` 一句说哪几只没卡、什么时候能有
  (与读口 `missing_note` 同一个出字函数 `object_cards_backfill.missing_card_note` · 工单第二轮 R1-e:整份夜版没建 ⇒ 等下一次
  整份建卡 · 作业窗外 ⇒ 北京 20:00 才再开 · 否则在队列里由谁补、大约多久);缺的卡由补建作业 `src/fetch/object_cards_backfill.py`
  (每 2 分钟一拍 · 线卡 `roles` ∪ 票卡判断栏的票)补(庭要读它们的硬事实格)。票卡写入时该票没有夜版卡 ⇒ 判断栏照收、回执同样带一句。
  线卡写入时这条线没有夜版线卡(不在主线页前十 / 升温线 · 工单第二轮 R11)⇒ 判断栏照收,回执 `line_card='queued'` + 同一个函数出的一句;
  有 ⇒ `line_card='already'`。线卡同样由补建作业补(整份建卡的线名单也收判断栏点到的线 · `object_cards.night_line_set` 第三路)。
- `read_judgement(conn, *, service_date, kind, object_key, as_of=None)` · `list_judgements(conn, *, service_date, kind=None, as_of=None)`:
  `as_of` 给了 ⇒ 只认 `written_at ≤ as_of` 的行(回放 · 截至某一刻的纯读)。
- 两种行工厂都能用(函数内一律 `dict_row` 游标 · 铁律 26 双驱动)。
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("db")

__all__ = [
    "CARD_KINDS",
    "LINE_FIELDS",
    "ROLE_VALUES",
    "SETTLE_TABLES",
    "STOCK_FIELDS",
    "ConditionError",
    "JudgementError",
    "compile_condition",
    "list_judgements",
    "read_judgement",
    "writable_keys",
    "writable_keys_hint",
    "write_judgement",
]

#: 判断栏只有线卡与票卡两类(账户卡 · 市场卡没有判断栏 · 市场状态句走 `record_market_state_ruling`)
CARD_KINDS: tuple[str, ...] = ("line", "stock")
#: 线卡判断栏的键(必填:strong_if · weak_if · counter)
LINE_FIELDS: tuple[str, ...] = ("strong_if", "weak_if", "roles", "counter", "attack")
LINE_REQUIRED: tuple[str, ...] = ("strong_if", "weak_if", "counter")
#: 票卡判断栏的键(必填:thesis · review_point)· 🔴 派工单 D 组 D6(规则 night.review_point):「论点死线」改叫「复核点」——
#:   到了必答重判,不是到了就弃;键 `dead_line` → `review_point`(先加后删:写口两个键都收、只许带一个、存新键 · 读口两个键都出)
STOCK_FIELDS: tuple[str, ...] = ("thesis", "review_point", "line_key")
STOCK_REQUIRED: tuple[str, ...] = ("thesis", "review_point")
#: 复核点的新键 · 改名前的写法(旧键)
REVIEW_POINT_KEY = "review_point"
LEGACY_DEAD_LINE_KEY = "dead_line"
#: 线内角色闭集(与 `line_member_tick.role` 的 CHECK 同一份 · 去掉 unknown:夜里写角色就要写清)
ROLE_VALUES: tuple[str, ...] = ("leader", "front", "core", "follower")
#: 次日结算读的两张表(键的字典 `source` 必须落在这里)· 线 / 票各一张
SETTLE_TABLES: dict[str, str] = {"line": "line_tick_5min", "stock": "line_member_tick"}
#: 键前缀 → 这类对象在按拍事实表里按哪一列认(线一类对象 · 票)
PREFIX_OBJECT_COLUMN: dict[str, str] = {"line": "line_key", "stock": "code"}


def settle_tables_for(prefix: str) -> frozenset[str]:
    """这个前缀的键次日能对着哪些按拍事实表结算(🔴 派工单 D 补 5:不写闭集 —— 由 `cited_readings.TICK_TABLES` 一处登记推出:
    认线一类对象的表收 `line.*`,认票的表收 `stock.*`;包 B1 把簇 / 板块落线表同一套行 ⇒ 它们的新列登字典即可写)."""
    from src.db.cited_readings import TICK_TABLES

    col = PREFIX_OBJECT_COLUMN.get(prefix)
    return frozenset(t for t, c in TICK_TABLES.items() if c == col)


#: 条件里时刻的范围(09:25 = 竞价那一拍 · 15:00 = 收盘那一拍)
AT_EARLIEST, AT_LATEST = "09:25", "15:00"
#: 竞价那一拍(竞价键只在它上面有数)
AT_AUCTION = "09:25"
#: 那一刻没有拍的时段(左开右开 · 竞价之后开盘之前 · 午休)⇒ 条件写进来第二天必然判不出,拒(W3 回修 6)
AT_DEAD_WINDOWS: tuple[tuple[str, str, str], ...] = (
    ("09:25", "09:31", "竞价之后、开盘之前"),
    ("11:30", "13:00", "午休"),
)
#: 票的成员表(`line_member_tick`)每天的第一拍 —— 它没有竞价那一拍(现查 11-24 ~ 11-26:最早 09:31:00)
STOCK_FIRST_TICK = "09:31"
#: 票的条件写 `@09:25` 时判得出的列:结算拿全市场快照(`market_snapshot_5min` · `tick_kind='auction'`)的竞价行顶上,
#:   那一行与成员表同名的列只有涨幅(夜里结算 `night_settlement.settle` 与持仓次日预期表 `expect_settlement` 同一取法)
STOCK_AUCTION_COLS: frozenset[str] = frozenset({"pct_change"})
#: 竞价键 = 源列以这个前缀开头(`line_tick_5min.auction_*` · 只在竞价那一拍有数)
AUCTION_COL_PREFIX = "auction_"
#: 票卡写入时登进 `desk_watch_names` 的说明
WATCH_NOTE = "票卡判断栏(复核点次日对着成员表结算 · 要它在盯盘面里)"

_OPS = (">=", "<=", "!=", "==", ">", "<")
_OP_ALIASES = {"≥": ">=", "≤": "<=", "≠": "!=", "＝": "==", "=": "=="}
_COND_RE = re.compile(
    r"^\s*(?P<key>[a-z][a-z0-9_]*\.[a-z][a-z0-9_.]*)\s*(?P<op>>=|<=|!=|==|>|<)\s*(?P<val>[^@\s]+)"
    r"\s*(?:@\s*(?P<at>\d{1,2}:\d{2}))?\s*$"
)
_NUM_RE = re.compile(r"^[+-]?\d+(\.\d+)?$")
_WORD_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_CODE_RE = re.compile(r"^\d{6}$")
#: 数值类单位(收数 · 全部比较符)
_NUMERIC_UNITS = frozenset(
    {
        "count",
        "shares",
        "days",
        "pct_0_1",
        "pct_0_100",
        "quantile_0_1",
        "ratio",
        "price_yuan",
        "index_point",
        "yuan",
        "yuan_yi",
        "score_0_100",
    }
)
_EQ_OPS = frozenset({"==", "!="})
#: 代码键 = 键名末段以它结尾(`line.leader_code` · `line.etf_code`)· 那一列存 6 位代码,条件的值也只收 6 位代码
_CODE_KEY_SUFFIX = "_code"


def _is_code_key(key: str) -> bool:
    return key.rsplit(".", 1)[-1].endswith(_CODE_KEY_SUFFIX)


#: 线键键 = 键名末段是 `line_key`(`stock.line_key` 这只票此刻归哪条线)· 那一列存规范线键 `reason:<题材词>`
_LINE_KEY_NAME = "line_key"
#: 条件里线键的值:`reason:` 后面跟不带空白与 `@` 的题材词(条件句按空白与 `@` 切 ⇒ 带空格的题材词写不进)
_LINE_KEY_VALUE_RE = re.compile(r"^reason:[^\s@]+$")


def _is_line_key_key(key: str) -> bool:
    last = key.rsplit(".", 1)[-1]
    return last == _LINE_KEY_NAME or last.endswith("_" + _LINE_KEY_NAME)


class ConditionError(ValueError):
    """一句条件编不成(消息里点名是哪一句、为什么).

    `key_rejected=True` = 这一句是因为**键**不在这张卡可写的集合里被拒(前缀不许 · 不在读数字典 · 源不在次日结算表 ·
    列表 / 一句话类 · 单位机器比不了)⇒ 写口在整份拒收话末尾列一次这类卡可写的键(`writable_keys_hint`)。
    """

    def __init__(self, msg: str, *, key_rejected: bool = False) -> None:
        super().__init__(msg)
        self.key_rejected = key_rejected


class JudgementError(ValueError):
    """判断栏拒收 · `problems` = 逐条原因(每条点名字段与句子)."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = list(problems)
        super().__init__(";".join(self.problems))


def _norm_ops(text: str) -> str:
    out = text
    for a, b in _OP_ALIASES.items():
        # 单个 `=`(两边不是比较符的一部分)⇒ `==`;其余别名直接换
        out = re.sub(r"(?<![<>!=])=(?!=)", "==", out) if a == "=" else out.replace(a, b)
    return out


def _at_ok(at: str) -> str | None:
    hh, mm = at.split(":")
    if not (0 <= int(mm) <= 59):
        return None
    norm = f"{int(hh):02d}:{mm}"
    return norm if AT_EARLIEST <= norm <= AT_LATEST else None


def _parse_value(raw: str, *, key: str, unit: str, tol_kind: str | None, op: str, text: str) -> Any:
    if unit in _NUMERIC_UNITS:
        if not _NUM_RE.match(raw):
            raise ConditionError(f"条件「{text}」:{key} 是数值类({unit}),值要写数 · 收到 {raw!r}")
        v = float(raw)
        return int(v) if v.is_integer() and unit in ("count", "shares", "days") else v
    if unit == "bool":
        low = raw.lower()
        if low not in ("true", "false"):
            raise ConditionError(
                f"条件「{text}」:{key} 是真假类,值只收 true / false · 收到 {raw!r}"
            )
        if op not in _EQ_OPS:
            raise ConditionError(f"条件「{text}」:{key} 是真假类,只收 == / != · 收到 {op}")
        return low == "true"
    if unit == "time_of_day":
        if not re.match(r"^\d{1,2}:\d{2}$", raw):
            raise ConditionError(f"条件「{text}」:{key} 是时刻类,值要写 HH:MM · 收到 {raw!r}")
        hh, mm = raw.split(":")
        return f"{int(hh):02d}:{mm}"
    if unit == "n/a":
        if tol_kind != "norm_exact":
            raise ConditionError(
                f"条件「{text}」:{key} 是列表 / 一句话类的格(容差 {tol_kind}),机器判不了比较 · 换一个数值或状态词键",
                key_rejected=True,
            )
        code_key, line_key_key = _is_code_key(key), _is_line_key_key(key)
        if op not in _EQ_OPS:
            what = "代码键" if code_key else "线键" if line_key_key else "状态词"
            raise ConditionError(f"条件「{text}」:{key} 是{what},只收 == / != · 收到 {op}")
        if line_key_key:
            # 线键(`stock.line_key`):那一列存规范线键 `reason:<题材词>` ⇒ 值只收这个形状、原样存成字符串
            # (夜里结算 `night_settlement._cmp` 两边都是字符串、去首尾空白不分大小写按字面比 · 那一拍无线 ⇒ 判不出)
            if not _LINE_KEY_VALUE_RE.match(raw):
                raise ConditionError(
                    f"条件「{text}」:{key} 是线键(那一格存的是规范线键),值写 reason:<题材词>"
                    f"(例 {key} != reason:机器人 · 题材词里带空格的写不进条件句)· 收到 {raw!r}"
                )
            return raw
        if code_key:
            # 代码键(当天龙头 `line.leader_code` · 映射 ETF `line.etf_code`):那一列存的就是 6 位代码 ⇒ 值只收 6 位代码,
            # **存成字符串**(前导 0 不丢;夜里结算 `night_settlement._cmp` 两边都是字符串才按字面比,存成数字会永远不等)
            if not _CODE_RE.match(raw):
                raise ConditionError(
                    f"条件「{text}」:{key} 是代码键(那一格存的是 6 位代码),值写 6 位代码"
                    f"(例 {key} == XXXXXX)· 收到 {raw!r}"
                )
            return raw
        if not _WORD_RE.match(raw):
            raise ConditionError(
                f"条件「{text}」:{key} 是状态词,值写一个英文词(例 ok)· 收到 {raw!r}"
            )
        return raw
    raise ConditionError(f"条件「{text}」:{key} 的单位 {unit} 机器比不了", key_rejected=True)


def compile_condition(
    text: str,
    *,
    allowed_prefixes: Iterable[str] = ("line", "stock"),
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    """一句条件 ⇒ 编好的结构 `{text, key, op, value, at, unit, table, column}`(编不成 ⇒ `ConditionError` · 点名这一句).

    `allowed_prefixes` = 这张卡许引的键前缀(线卡 `("line",)` · 票卡 `("stock", "line")`)。
    `warnings` 给了 ⇒ 收下但可疑的写法往里追加一句提醒(不拒 · 例:百分数键写了绝对值小于 1 的数)。
    """
    from src.core import reading_dictionary as rd

    if not isinstance(text, str) or not text.strip():
        raise ConditionError(f"条件必须是一句非空的话 · 收到 {text!r}")
    raw = text.strip()
    m = _COND_RE.match(_norm_ops(raw))
    if not m:
        raise ConditionError(
            f"条件「{raw}」编不成:格式是 `<字典键> <比较符> <值> [@HH:MM]`(例 line.n_sealed >= 5 @10:00)"
        )
    key, op, val, at = m.group("key"), m.group("op"), m.group("val"), m.group("at")
    prefix = key.split(".", 1)[0]
    allowed = tuple(allowed_prefixes)
    if prefix not in allowed:
        raise ConditionError(
            f"条件「{raw}」:这张卡只许引 {' / '.join(p + '.*' for p in allowed)} 的键 · 收到 {key}",
            key_rejected=True,
        )
    entry = rd.reading(key)
    if entry is None:
        raise ConditionError(
            f"条件「{raw}」:{key} 不在读数字典里(要引新读数先登字典)", key_rejected=True
        )
    src = str(entry.get("source") or "")
    table, _, column = src.partition(".")
    want = settle_tables_for(prefix)
    if table not in want or not column or "->" in column:
        names = " / ".join(sorted(want)) or "(没有)"
        raise ConditionError(
            f"条件「{raw}」:{key} 的源是 {src},次日机器只对着 {names} 结算 ⇒ 结算不了 · 换一个源在 {names} 里的键",
            key_rejected=True,
        )
    unit = str(entry.get("unit"))
    tol = rd.tolerance_for(entry)
    value = _parse_value(val, key=key, unit=unit, tol_kind=(tol or {}).get("kind"), op=op, text=raw)
    at_norm = None
    if at is not None:
        at_norm = _at_ok(at)
        if at_norm is None:
            raise ConditionError(
                f"条件「{raw}」:时刻 @{at} 不在 {AT_EARLIEST} ~ {AT_LATEST}(09:25 = 竞价那一拍)"
            )
        for lo, hi, what in AT_DEAD_WINDOWS:
            if lo < at_norm < hi:
                raise ConditionError(
                    f"条件「{raw}」:@{at_norm} 落在{what}({lo} 之后 ~ {hi} 之前)· 那一刻没有拍,第二天必然判不出 · "
                    f"竞价写 @{AT_AUCTION},盘中写有拍的时刻"
                )
    if prefix == "stock" and at_norm == AT_AUCTION and column not in STOCK_AUCTION_COLS:
        # 台账 #1349:票的成员表没有竞价那一拍(每天第一拍 09:31)。结算时竞价那一拍取全市场快照的竞价行,
        #    里面只有 `STOCK_AUCTION_COLS` 这几列 ⇒ 别的键写 @09:25 写得进、第二天必然判「判不出」
        #    (11-24 庭 3 张票卡各一条 @09:25 的条件就是这样废掉的)
        raise ConditionError(
            f"条件「{raw}」:{key} 在竞价那一拍没有数(票的竞价拍只有涨幅 stock.pct_change)⇒ 第二天必然判不出 · "
            f"写 @{STOCK_FIRST_TICK} 或之后(例 {key} {op} {val} @{STOCK_FIRST_TICK});"
            f"要看竞价涨幅写 stock.pct_change … @{AT_AUCTION},要看线的竞价用 line.auction_* @{AT_AUCTION}"
        )
    if column.startswith(AUCTION_COL_PREFIX) and at_norm != AT_AUCTION:
        raise ConditionError(
            f"条件「{raw}」:{key} 是竞价键(只在竞价那一拍有数 · 常规拍恒空)⇒ 必须写 @{AT_AUCTION}"
            f"(例 {key} {op} {val} @{AT_AUCTION})· 收到 {'@' + at_norm if at_norm else '没写时刻'}"
        )
    if (
        warnings is not None
        and unit == "pct_0_100"
        and isinstance(value, int | float)
        and 0 < abs(value) < 1
    ):
        warnings.append(
            f"条件「{raw}」:这个键是百分数(0 ~ 100 口径),你写的 {val} 就是 {val}%"
            f"(要的是 {float(value) * 100:g}% 就写 {float(value) * 100:g})"
        )
    return {
        "text": raw,
        "key": key,
        "op": op,
        "value": value,
        "at": at_norm,
        "unit": unit,
        "table": table,
        "column": column,
    }


def writable_keys(prefixes: Iterable[str] = ("line", "stock")) -> list[str]:
    """条件句可写的键(按键名排)· 与 `compile_condition` 的键判据同一把尺(守卫用例逐键对账两边).

    = 读数字典里前缀在 `prefixes`、源在该前缀的次日结算表(`SETTLE_TABLES` · 不是 JSON 取值)、机器比得了的键
    (数值 · 真假 · 时刻 · 容差 `norm_exact` 的状态词 / 代码键);列表 / 一句话类不在里面。
    """
    from src.core import reading_dictionary as rd

    allowed = tuple(prefixes)
    out: list[str] = []
    all_keys: Iterable[str] = rd.keys()  # 模块函数(不是 dict.keys)
    for key in all_keys:
        prefix = key.split(".", 1)[0]
        if prefix not in allowed:
            continue
        entry = rd.reading(key) or {}
        table, _, column = str(entry.get("source") or "").partition(".")
        if table not in settle_tables_for(prefix) or not column or "->" in column:
            continue
        unit = str(entry.get("unit"))
        if unit in _NUMERIC_UNITS or unit in ("bool", "time_of_day"):
            out.append(key)
        elif unit == "n/a":
            try:
                tol = rd.tolerance_for(entry)
            except Exception:  # noqa: BLE001 · 容差读不出的键当作不可写(列清单不该让拒收话本身崩)
                tol = None
            if (tol or {}).get("kind") == "norm_exact":
                out.append(key)
    return sorted(out)


def writable_keys_hint(kind: str) -> str:
    """拒收话末尾那一句:这类卡的条件句可写哪些键(线卡 / 票卡各自一份 · 集成评审 N8).

    线卡 / 票卡能写的键不多而规格只举了几个例子 ⇒ 被拒时直接把清单给出来,按回执改一次即过,不用逐个试。
    """
    lk = writable_keys(("line",))
    tail = (
        "竞价键(auction_ 开头)必须写 @09:25 · 代码键(_code 结尾)的值写 6 位代码 · "
        "线键(line_key)的值写 reason:<题材词>"
    )
    if kind == "line":
        return f"线卡条件句(strong_if / weak_if)可写的键共 {len(lk)} 个:{'、'.join(lk)}({tail})"
    sk = writable_keys(("stock",))
    return (
        f"票卡复核点(review_point)可写的键:本票 {len(sk)} 个:{'、'.join(sk)};"
        f"它的线 {len(lk)} 个(引了要写 line_key):{'、'.join(lk)}({tail})"
    )


def _as_list(v: Any) -> list[Any] | None:
    if isinstance(v, str):
        return [v]
    if isinstance(v, list | tuple):
        return list(v)
    return None


def _compile_list(
    name: str,
    v: Any,
    problems: list[str],
    prefixes: tuple[str, ...],
    warnings: list[str] | None = None,
    bad_keys: list[str] | None = None,
) -> list[dict[str, Any]]:
    items = _as_list(v)
    if items is None or not items:
        problems.append(f"{name} 至少要 1 条机器可判的条件(收到 {v!r})")
        return []
    out: list[dict[str, Any]] = []
    for i, t in enumerate(items, 1):
        try:
            got: list[str] = []
            out.append(compile_condition(t, allowed_prefixes=prefixes, warnings=got))
            if warnings is not None:
                warnings.extend(f"{name} 第 {i} 句:{w}" for w in got)
        except ConditionError as e:
            problems.append(f"{name} 第 {i} 句:{e}")
            if bad_keys is not None and e.key_rejected:
                bad_keys.append(f"{name} 第 {i} 句")
    return out


def _nonempty(v: Any) -> bool:
    return isinstance(v, str) and bool(v.strip())


def _validate_line(
    fields: Mapping[str, Any],
    problems: list[str],
    warnings: list[str] | None = None,
    bad_keys: list[str] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "strong_if": _compile_list(
            "strong_if", fields.get("strong_if"), problems, ("line",), warnings, bad_keys
        ),
        "weak_if": _compile_list(
            "weak_if", fields.get("weak_if"), problems, ("line",), warnings, bad_keys
        ),
    }
    c = fields.get("counter")
    if not _nonempty(c):
        problems.append("counter 必填一条最强反方(一句非空的话)")
    else:
        out["counter"] = str(c).strip()
    roles = fields.get("roles")
    if roles is not None:
        if not isinstance(roles, list):
            problems.append(f"roles 要写成列表 [{{code, role}}, …] · 收到 {type(roles).__name__}")
        else:
            norm: list[dict[str, str]] = []
            for i, r in enumerate(roles, 1):
                code = str((r or {}).get("code") or "") if isinstance(r, Mapping) else ""
                role = str((r or {}).get("role") or "") if isinstance(r, Mapping) else ""
                if not _CODE_RE.match(code) or role not in ROLE_VALUES:
                    problems.append(
                        f"roles 第 {i} 条要 {{code: 6 位代码, role ∈ {' / '.join(ROLE_VALUES)}}} · 收到 {r!r}"
                    )
                    continue
                norm.append({"code": code, "role": role})
            out["roles"] = norm
    a = fields.get("attack")
    if a is not None:
        if not isinstance(a, bool):
            problems.append(f"attack 只收 true / false · 收到 {a!r}")
        else:
            out["attack"] = a
    return out


def _validate_stock(
    fields: Mapping[str, Any],
    problems: list[str],
    warnings: list[str] | None = None,
    bad_keys: list[str] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    t = fields.get("thesis")
    if not _nonempty(t):
        problems.append("thesis 必填一句论点(非空的话)")
    else:
        out["thesis"] = str(t).strip()
    # rule:night.review_point · 复核点:到了必答重判(不是到了就弃)· 旧键 dead_line 照收(改名前的写法)· 新旧不并存
    has_new = fields.get(REVIEW_POINT_KEY) is not None
    has_old = fields.get(LEGACY_DEAD_LINE_KEY) is not None
    if has_new and has_old:
        problems.append(
            "review_point 与 dead_line 只写一个(dead_line 是改名前的写法 · 同一件事:复核点 —— 到了必答重判,不是到了就弃)"
        )
    src_key = LEGACY_DEAD_LINE_KEY if (has_old and not has_new) else REVIEW_POINT_KEY
    if src_key == LEGACY_DEAD_LINE_KEY and warnings is not None:
        warnings.append(
            "dead_line 是改名前的写法 ⇒ 存成 review_point(复核点:到了必答重判,不是到了就弃)"
        )
    out[REVIEW_POINT_KEY] = _compile_list(
        REVIEW_POINT_KEY, fields.get(src_key), problems, ("stock", "line"), warnings, bad_keys
    )
    lk = fields.get("line_key")
    if lk is not None:
        if not _nonempty(lk) or not str(lk).startswith("reason:"):
            problems.append(f"line_key 写规范线键 reason:<题材词> · 收到 {lk!r}")
        else:
            out["line_key"] = str(lk).strip()
    if any(c["key"].startswith("line.") for c in out[REVIEW_POINT_KEY]) and "line_key" not in out:
        problems.append("review_point 引了 line.* 的键 ⇒ 要写 line_key(它的线是哪一条)")
    return out


def with_review_point_alias(row: dict[str, Any]) -> dict[str, Any]:
    """读口两个键都出(派工单 D 组 D6 · 先加后删):票卡 `fields` 与 `settlement` 里 `review_point` 与 `dead_line`(改名前的写法)是同一份."""
    if row.get("kind") != "stock":
        return row
    for col in ("fields", "settlement"):
        f = row.get(col)
        if isinstance(f, dict):
            v = f.get(REVIEW_POINT_KEY, f.get(LEGACY_DEAD_LINE_KEY))
            if v is not None:
                row[col] = {**f, REVIEW_POINT_KEY: v, LEGACY_DEAD_LINE_KEY: v}
    return row


def _check_object_key(kind: str, object_key: Any, problems: list[str]) -> None:
    k = str(object_key or "")
    if kind == "line" and not (k.startswith("reason:") and len(k) > len("reason:")):
        problems.append(f"线卡 object_key 写规范线键 reason:<题材词> · 收到 {object_key!r}")
    if kind == "stock" and not _CODE_RE.match(k):
        problems.append(f"票卡 object_key 写 6 位代码 · 收到 {object_key!r}")


def _iso(d: Any) -> date:
    if isinstance(d, datetime):
        return d.date()
    if isinstance(d, date):
        return d
    return date.fromisoformat(str(d)[:10])


def _card_status(conn: Any, service_date: date, codes: list[str]) -> tuple[list[str], bool]:
    """这几只这个服务日已有夜版票卡的(按代码排)· 这一天整份夜版建过没有(有账户卡)—— 只读一条 SQL."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT object_key, kind FROM object_card_night WHERE service_date = %s "
            "AND ((kind = 'stock' AND object_key = ANY(%s)) OR kind = 'account')",
            (service_date, codes),
        )
        rows = cur.fetchall()
    have = sorted({str(r["object_key"]) for r in rows if r["kind"] == "stock"})
    return have, any(r["kind"] == "account" for r in rows)


def _queue_warning(
    conn: Any, service_date: date, codes: list[str], base_built: bool, *, kind: str = "stock"
) -> str:
    """写口回执里那一句(工单第二轮 R1-e · R11 线卡同样):与读口 `missing_note` 同一个出字函数、同一套判法(整份没建 ·
    补建失败 · 不在补建面 / 作业窗 · 在队列里)—— `object_cards_backfill.missing_card_note(writer=True)`,这里不另写一份."""
    from src.fetch.object_cards_backfill import missing_card_note

    return missing_card_note(
        conn, service_date, codes, writer=True, base_built=base_built, kind=kind
    )


def _line_card_status(conn: Any, service_date: date, line_key: str) -> tuple[bool, bool]:
    """这条线这个服务日有没有夜版线卡 · 这一天整份夜版建过没有(有账户卡)—— 只读一条 SQL(R11)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT EXISTS (SELECT 1 FROM object_card_night WHERE service_date = %s AND kind = 'line' "
            "AND object_key = %s) AS have, EXISTS (SELECT 1 FROM object_card_night WHERE service_date = %s "
            "AND kind = 'account') AS base",
            (service_date, line_key, service_date),
        )
        row = cur.fetchone()
    return bool(row and row["have"]), bool(row and row["base"])


def _role_stock_cards(
    conn: Any, service_date: date, codes: list[str], warnings: list[str]
) -> dict[str, list[str]]:
    """线卡 `roles` 点到的票有没有这个服务日的夜版票卡 —— **只登记、不当场建**(台账 #1291 · 服务日 = 线卡自己的那一天).

    🔴 原先在这里同步补建(集成评审 N10):一只约 25 秒(群体基率格约 20 秒),缺 4 只就超过 MCP 60 秒时限,
    庭日 11-23 夜两张带 `roles` 的线卡写口次次超时。现在线卡先落库、立即返回,缺的卡由补建作业
    `src/fetch/object_cards_backfill.py`(每 2 分钟一拍 · 逐只提交)补;回执 `queued` 点名排队的票、`warnings` 说什么时候能有
    (`_queue_warning` · 与读口同一个出字函数)。
    返 {already 本来就有的, queued 排队补建的, built: [], failed: []}(`built` / `failed` 两键保留为空列表,读方不崩)。
    """
    have, base_built = _card_status(conn, service_date, codes)
    queued = [c for c in codes if c not in have]
    if queued:
        warnings.append(_queue_warning(conn, service_date, queued, base_built))
    return {"already": have, "queued": queued, "built": [], "failed": []}


# rule:court.hard_fact_and_thesis
def write_judgement(
    conn: Any,
    *,
    service_date: date | str,
    kind: str,
    object_key: str,
    fields: Mapping[str, Any],
    by_task: str,
) -> dict[str, Any]:
    """校验并按主键覆盖写一条判断栏(拒收 ⇒ `JudgementError` · problems 逐条点名)· **不提交**(调用方提交).

    返回 `{service_date, kind, object_key, fields(规范化后), by_task, written_at, overwritten, prev_written_at,
    warnings, watch_registered}`(票卡写入时登 `desk_watch_names` · 那天已登过 ⇒ watch_registered=False 不重复登);
    线卡带 `roles` 另有 `stock_cards`;线卡另有 `line_card` = `already`(这个服务日已有夜版线卡)/ `queued`(没有 · 补建作业补 · R11)。
    """
    problems: list[str] = []
    warnings: list[str] = []
    if kind not in CARD_KINDS:
        raise JudgementError([f"kind ∈ {' / '.join(CARD_KINDS)} · 收到 {kind!r}"])
    if not isinstance(fields, Mapping):
        raise JudgementError([f"fields 要写成 dict · 收到 {type(fields).__name__}"])
    if not _nonempty(by_task):
        problems.append("by_task 必填(哪个任务写的)")
    _check_object_key(kind, object_key, problems)
    allowed = LINE_FIELDS if kind == "line" else (*STOCK_FIELDS, LEGACY_DEAD_LINE_KEY)
    extra = sorted(set(fields) - set(allowed))
    if extra:
        problems.append(f"{kind} 卡判断栏不收这些键:{extra}(只收 {list(allowed)})")
    bad_keys: list[str] = []
    norm = (
        _validate_line(fields, problems, warnings, bad_keys)
        if kind == "line"
        else _validate_stock(fields, problems, warnings, bad_keys)
    )
    if problems:
        if bad_keys:
            # 有条件句是因为键不可写被拒 ⇒ 拒收话末尾列一次这类卡可写的键(按回执改一次即过 · N8)
            problems.append(writable_keys_hint(kind))
        raise JudgementError(problems)
    sd = _iso(service_date)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT written_at FROM card_judgement WHERE service_date = %s AND kind = %s AND object_key = %s",
            (sd, kind, object_key),
        )
        prev = cur.fetchone()
        cur.execute(
            "INSERT INTO card_judgement (service_date, kind, object_key, fields, by_task) "
            "VALUES (%s, %s, %s, %s::jsonb, %s) "
            "ON CONFLICT (service_date, kind, object_key) DO UPDATE SET fields = EXCLUDED.fields, "
            "by_task = EXCLUDED.by_task, written_at = clock_timestamp(), settlement = NULL, settled_at = NULL "
            "RETURNING written_at",
            (sd, kind, object_key, json.dumps(norm, ensure_ascii=False), str(by_task).strip()),
        )
        got = cur.fetchone()
        registered = False
        if kind == "stock":
            # 第二天一定在盯盘面里(surface_reason=named)· 复核点对着成员表结算得了 · 那天已登过不重复登(W3 回修 6)
            cur.execute(
                "INSERT INTO desk_watch_names (trade_date, code, by_task, note) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (trade_date, code) DO NOTHING RETURNING code",
                (sd, object_key, str(by_task).strip(), WATCH_NOTE),
            )
            registered = cur.fetchone() is not None
    stock_cards = (
        _role_stock_cards(conn, sd, [r["code"] for r in norm.get("roles") or []], warnings)
        if kind == "line" and norm.get("roles")
        else None
    )
    if kind == "stock":
        # 庭写票卡判断栏、该票没有夜版卡 ⇒ 判断栏照收;这只票已在补建面里(F2 · 补建作业取「票卡判断栏的票」)· 回执带一句
        have, base_built = _card_status(conn, sd, [str(object_key)])
        if not have:
            warnings.append(_queue_warning(conn, sd, [str(object_key)], base_built))
    line_card: str | None = None
    if kind == "line":
        # 第二轮 R11:这条线这个服务日没有夜版线卡(不在主线页前十 / 升温线 · 23:40 那一版没收它)⇒ 判断栏照收,
        #   它已在补建面里(补建作业取「有线卡判断栏的线」· 整份建卡的名单也收它)· 回执 line_card + 一句(与票卡同一个出字函数)
        have_line, line_base = _line_card_status(conn, sd, str(object_key))
        line_card = "already" if have_line else "queued"
        if not have_line:
            warnings.append(_queue_warning(conn, sd, [str(object_key)], line_base, kind="line"))
    return {
        "service_date": sd,
        "kind": kind,
        "object_key": object_key,
        "fields": norm,
        "by_task": str(by_task).strip(),
        "written_at": got["written_at"] if got else None,
        "overwritten": prev is not None,
        "prev_written_at": prev["written_at"] if prev else None,
        "warnings": warnings,
        "watch_registered": registered,
        **({"stock_cards": stock_cards} if stock_cards is not None else {}),
        **({"line_card": line_card} if line_card is not None else {}),
    }


_COLS = "service_date, kind, object_key, fields, by_task, written_at, settlement, settled_at"


def read_judgement(
    conn: Any,
    *,
    service_date: date | str,
    kind: str,
    object_key: str,
    as_of: datetime | None = None,
) -> dict[str, Any] | None:
    """一条判断栏(没有 ⇒ None · `as_of` 给了 ⇒ 只认 written_at ≤ as_of)."""
    sql = f"SELECT {_COLS} FROM card_judgement WHERE service_date = %s AND kind = %s AND object_key = %s"
    params: list[Any] = [_iso(service_date), kind, object_key]
    if as_of is not None:
        sql += " AND written_at <= %s"
        params.append(as_of)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    return with_review_point_alias(dict(row)) if row else None


def list_judgements(
    conn: Any,
    *,
    service_date: date | str,
    kind: str | None = None,
    as_of: datetime | None = None,
) -> list[dict[str, Any]]:
    """服务某一天的全部判断栏(按 kind · object_key 排 · `as_of` 给了 ⇒ 只认 written_at ≤ as_of)."""
    sql = f"SELECT {_COLS} FROM card_judgement WHERE service_date = %s"
    params: list[Any] = [_iso(service_date)]
    if kind is not None:
        sql += " AND kind = %s"
        params.append(kind)
    if as_of is not None:
        sql += " AND written_at <= %s"
        params.append(as_of)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql + " ORDER BY kind, object_key", params)
        return [with_review_point_alias(dict(r)) for r in cur.fetchall()]
