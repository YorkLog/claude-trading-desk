"""打法表(派工单 D 组 D1 / D2 · W0-SPEC §2 K6 · 规则 `playbook.table` · `playbook.path_plan` · `state.two_layer` · DEC-341).

## 它是什么

作战计划里的一张结构化的表、有版本:研判场夜里写第一版(`record_battle_plan(source_task='mainline_review', playbook=…)`)→
哨兵按隔夜事实修 → 执行官 09:26 修、10:00 与 13:05 复核(`desk_act(op='revise_playbook')`)。告诉执行官今天往哪找,不是名单、不是买单。

每一版留底在 `playbook_versions`(迁移 0348):当前版 = 这一天版本号最大的那一行。**不住 `battle_plan_daily`**:研判场在庭之前写,
那时计划行还不存在(档位 / 有效档是必填列,造一行假档位会让快核读到假的有效档)⇒ 打法表与计划行各住各的表,
两个写方互不覆盖(`record_battle_plan` 庭那一路不碰打法表,研判场那一路不碰计划行)。

## 形状(`PLAYBOOK_FIELDS` · 每一行引一条机器核得了的读数)

```text
{
  market_line: '市场一句话(≥6 字)',
  top3_readings: [{key, v, as_of, obj?} ×3],                       # 十维里今天最要紧的三条
  books: {trend|contra|event: {open: 'on'|'half'|'off', why, reading}},
  stock_type: {mcap_band, pusher, position, reading},
  prefer_entries: [{entry_class, why, reading} ≥1],                 # entry_class ∈ 入场类别闭集
  avoid_entries:  [{entry_class, why, reading}],
  when_to_buy: {moment: 'auction'|'open_30m'|'pullback'|'tail', why, reading},
  paths: [{name, confirm_if: {metric, op, value, by: 'HH:MM', obj?}, action?|buy_when?|holdings_do?} 1~3],  # 主情形在前
  pools: {trend|contra|event: [{kind: 'stock'|'line'|'cluster'|'board', key, why}]},
  switch_if: [{metric, op, value, by?, obj?, then?} ≥1],
  # 机器填:
  version, written_by, written_at, rows_same_as_prev, no_night_version
}
```

读数 `reading = {key, v, as_of, obj?}`:`key` 必须在读数字典;`obj` = 线键(`reason:` / `cluster:` / `board:`)或 6 位票码
(线表 / 成员表的键必带 · 认哪条线 / 哪只票);`as_of` = `HH:MM`(那一拍)或 `YYYY-MM-DD`(日读数的数据日)。
机器取那一拍 / 那一日的真值按字典容差比(`check_reading`);不符 ⇒ 拒并回真值。`confirm_if` 与 `switch_if` 的条件句
过 `card_judgement.compile_condition`(同一把尺 · 次日能结算才收)。

## 行(`row_ids`)

`market_line` · `top3_readings` · `books.trend` · `books.contra` · `books.event` · `stock_type` · `prefer_entries[i]` · `avoid_entries[i]` ·
`when_to_buy` · `paths[i]` · `pools.trend` · `pools.contra` · `pools.event` · `switch_if[i]`。
「与前一天逐字相同」「改了哪几行」「逐行结算」都按这一套行键。

🪦 「持有风格」(`hold_style` 一日游 / 可持有)DEC-342 A-5 删:拿多久跟篮子与票的状态走、持有不挂日历(`playbook.table`)——
写口传了拒收并指路(`RETIRED_FIELDS`)· 修表改它同样拒;历史版本行里的那一格只在逐行结算时读(`_verdict_hold` · 不再新写)。
"""

from __future__ import annotations

import json
import re
import statistics
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import _CN_TZ  # noqa: PLC2701

logger = get_logger("db")

#: 三本账(与买入五行 `basis_readings.book` 同一个闭集 · `book_basis.BOOKS`)
BOOKS: tuple[str, ...] = ("trend", "contra", "event")
#: 每本账开不开
BOOK_OPEN: tuple[str, ...] = ("on", "half", "off")
#: 买在哪一刻(写口也收中文说法 ⇒ 规范成英文键)
MOMENTS: dict[str, str] = {
    "auction": "竞价",
    "open_30m": "开盘半小时",
    "pullback": "回踩",
    "tail": "尾盘",
}
#: 持有风格(🪦 DEC-342 A-5 删 · 只给历史版本行的逐行结算念 · 写口不收)
HOLD_STYLES: dict[str, str] = {"day_trip": "一日游", "holdable": "可持有"}
#: 退役的字段 ⇒ 传了拒收并指路(收尾 A ⑤ · DEC-342 A-5 · 规则 `playbook.table`「不写持有风格」)
RETIRED_FIELDS: dict[str, str] = {
    "hold_style": (
        "playbook.hold_style(持有风格 · 一日游 / 可持有)已退役(DEC-342 A-5)—— 拿多久跟篮子与票的状态走、持有不挂日历"
        "(规则 `playbook.table` · `holding.no_calendar`);冲高回落结构要做T 写进路径预案的 `holdings_do`。删掉这个键重交"
    ),
}
#: 候选池里对象的种类
POOL_KINDS: tuple[str, ...] = ("stock", "line", "cluster", "board")
#: 路径预案最多几个(主情形 + 至多两个备选)
PATHS_MAX = 3
#: `top3_readings` 几条
TOP_READINGS_N = 3
#: 一句话类字段的最短字数(市场一句话 · 三本账的为什么)
SENTENCE_MIN_CHARS = 6
#: 短格(票型三格 · 止损风格 · 路径名 · 动作 · 池里对象的为什么)最短字数
SHORT_MIN_CHARS = 2
#: 版本种类(`playbook_versions.kind`)
VERSION_KINDS: tuple[str, ...] = ("night", "revise", "still_holds", "desk_base", "catalyst_merge")
#: 夜版写方(`record_battle_plan(source_task=…)`)
NIGHT_WRITERS: frozenset[str] = frozenset({"mainline_review"})
#: 修表写方(`desk_act(op='revise_playbook')`)
REVISE_WRITERS: frozenset[str] = frozenset(
    {"overnight_sentinel", "endgame_plan_am", "endgame_plan"}
)
#: `revise_playbook(base=…)`:`desk` = 执行官按机器底图自写整张简版(夜链没跑 · 标无夜版)
REVISE_BASES: tuple[str, ...] = ("desk",)
#: 打法表的字段(顺序 = 印面顺序)
PLAYBOOK_FIELDS: tuple[str, ...] = (
    "market_line",
    "top3_readings",
    "books",
    "stock_type",
    "prefer_entries",
    "avoid_entries",
    "when_to_buy",
    "paths",
    "pools",
    "switch_if",
)
#: 机器填的字段(写方带了照覆盖)
MACHINE_FIELDS: tuple[str, ...] = (
    "version",
    "written_by",
    "written_at",
    "rows_same_as_prev",
    "no_night_version",
)
#: 逐行结算的判词(`playbook_row_settlement.verdict`)
ROW_VERDICTS: tuple[str, ...] = ("right", "wrong", "unknown", "not_scored")
#: 路径预案的动作格(至少一格 · 规格写 buy_when / holdings_do · 底稿写 action)
PATH_ACTION_KEYS: tuple[str, ...] = ("action", "buy_when", "holdings_do")
_OPS = (">=", "<=", "!=", "==", ">", "<")
_OP_ALIASES = {"≥": ">=", "≤": "<=", "≠": "!=", "＝": "==", "=": "=="}
_HHMM_RE = re.compile(r"^(?:[01]?\d|2[0-3]):[0-5]\d$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CODE_RE = re.compile(r"^\d{6}$")
#: 线一类对象键(原因词线 · 题材簇 · 板块)
LINE_OBJ_RE = re.compile(r"^(reason|cluster|board):\S+")
#: 候选池对象键的形状
POOL_KEY_RE: dict[str, re.Pattern[str]] = {
    "stock": _CODE_RE,
    "line": re.compile(r"^reason:\S+"),
    "cluster": re.compile(r"^cluster:\S+"),
    "board": re.compile(r"^board:\S+"),
}
#: 开盘之前算夜里(读数的「那一拍」指数据日那一天;之后指今天)
SESSION_OPEN_AT = time(9, 15)
#: 线表 / 成员表之外,写口能取真值的日读数源(表)
DAILY_SOURCES: tuple[str, ...] = ("env_gear_daily", "sentiment_phase_daily", "market_state_daily")
#: 十维读数(`market_dims_daily` · 包 E1)的函数源
MARKET_DIMS_FN = "fn:src.fetch.market_dims.latest"

# ── 逐行结算的判法常量(B 类起步值 · 五件见回执 · 只作读数)──
#: 顺势账:当日环境档赚钱信号数 − 亏钱信号数 ≥ 这个 ⇒ 顺势日 good · ≤ −这个 ⇒ 弱日 bad · 其间 mixed
TREND_NET_SIGNAL_MIN = 1
#: 逆向账:中证1000 盘中较昨收跌过这么多(%)= 跌出来的机会出现了
CONTRA_DIP_MIN_PCT = 1.0
#: 逆向账:从日内低点收回 ≥ 这么多(百分点 · 对昨收)= 接住了 good;< `CONTRA_REBOUND_BAD_PCT` = 接飞刀 bad
CONTRA_REBOUND_GOOD_PCT = 1.0
CONTRA_REBOUND_BAD_PCT = 0.5
#: 逆向账读的指数
CONTRA_INDEX_CODE = "000852"
#: 事件账:昨收之后公开的正面硬催化票当天开盘到收盘平均 ≥ 这个(%)= good · ≤ −这个 = bad
EVENT_GOOD_PCT = 1.0
#: 事件账认哪些硬事实类(与 `hard_facts.CATALYST_KINDS` 同一份)
EVENT_FACT_KINDS: tuple[str, ...] = (
    "restructuring",
    "major_contract",
    "earnings_preannounce",
    "control_transfer",
)
#: 买在哪一刻:用哪只宽基 ETF 的 1 分钟线代理 · 四个时刻的取法
MOMENT_PROXY_CODE = "512100"
MOMENT_OPEN30_AT = time(10, 0)
MOMENT_PULLBACK_AT: tuple[time, ...] = (time(10, 30), time(11, 0), time(13, 30), time(14, 0))
MOMENT_TAIL_AT = time(14, 50)
#: 1 分钟线少于这么多根 ⇒ 当天判不出
MOMENT_MIN_BARS = 30
#: 入场类别 → 成员表里机器算的那一格形态(没有对应形态的类别判不出)
ENTRY_FORM_COLS: dict[str, str] = {
    "absorb": "form_absorb",
    "reseal": "form_reseal",
    "weak_to_strong": "form_weak_to_strong",
    "breakout_pullback": "form_breakout",
    "breakout_midway": "form_breakout",
    "tail_confirm": "form_tail",
}


class PlaybookError(ValueError):
    """打法表拒收 · `problems` = 逐条原因(每条点名哪一行、为什么 · 所引读数不符的回真值)."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = list(problems)
        super().__init__(";".join(self.problems))


# ══ 形状 ══════════════════════════════════════════════════════════════════


def _s(v: Any, n: int = SENTENCE_MIN_CHARS) -> bool:
    return isinstance(v, str) and len(v.strip()) >= n


def _norm_op(op: Any) -> str | None:
    o = str(op or "").strip()
    o = _OP_ALIASES.get(o, o)
    return o if o in _OPS else None


def _reading_problem(r: Any, where: str) -> str | None:
    if not isinstance(r, Mapping):
        return (
            f"{where} 要带一条读数 reading={{key 读数字典的键, v, as_of 'HH:MM' 或 'YYYY-MM-DD', obj?}}"
            "(每一行必须引一条机器核得了的读数)"
        )
    if not _s(r.get("key"), 3):
        return f"{where}.reading 缺 key(读数字典的键)"
    if "v" not in r:
        return f"{where}.reading 缺 v(你读到的值 · 缺位写 null)"
    at = str(r.get("as_of") or "").strip()
    if not (_HHMM_RE.match(at) or _DATE_RE.match(at)):
        return f"{where}.reading.as_of 要写 'HH:MM'(那一拍)或 'YYYY-MM-DD'(日读数的数据日)· 收到 {r.get('as_of')!r}"
    if r.get("obj") is not None and not isinstance(r.get("obj"), str):
        return f"{where}.reading.obj 写线键(reason: / cluster: / board:)或 6 位票码"
    return None


def _entry_classes() -> frozenset[str]:
    from src.fetch.opportunity_ledger import ENTRY_CLASSES

    return ENTRY_CLASSES


def _cond_problem(c: Any, where: str, *, need_by: bool) -> str | None:
    if not isinstance(c, Mapping):
        return f"{where} 要写成 {{metric, op, value{', by' if need_by else ''}, obj?}}"
    if not _s(c.get("metric"), 3):
        return f"{where}.metric 缺(读数字典的键)"
    if _norm_op(c.get("op")) is None:
        return f"{where}.op ∈ {list(_OPS)}(收到 {c.get('op')!r})"
    if c.get("value") is None:
        return f"{where}.value 缺"
    by = c.get("by")
    if need_by and not (isinstance(by, str) and _HHMM_RE.match(by.strip())):
        return f"{where}.by 要写 'HH:MM'(看到什么、几点前算确认)· 收到 {by!r}"
    if by is not None and not (isinstance(by, str) and _HHMM_RE.match(by.strip())):
        return f"{where}.by 要写 'HH:MM' · 收到 {by!r}"
    return None


def pool_item_problem(it: Any, where: str) -> str | None:
    """候选池一个对象的形状(纯函数)⇒ 问题一句 | None."""
    if not isinstance(it, Mapping):
        return f"{where} 要写 {{kind, key, why}}"
    k = it.get("kind")
    if k not in POOL_KINDS:
        return f"{where}.kind ∈ {list(POOL_KINDS)}(收到 {k!r})"
    if not POOL_KEY_RE[str(k)].match(str(it.get("key") or "")):
        want = {
            "stock": "6 位代码",
            "line": "reason:<词>",
            "cluster": "cluster:<簇码>",
            "board": "board:<板块名>",
        }[str(k)]
        return f"{where}.key 要写 {want}(收到 {it.get('key')!r})"
    if not _s(it.get("why"), SHORT_MIN_CHARS):
        return f"{where}.why 要一句为什么进这个池"
    return None


def _norm_books(b: dict[str, Any], probs: list[str]) -> None:
    bk = b.get("books")
    if not isinstance(bk, Mapping):
        probs.append("books 要写 {trend, contra, event} 三本账")
        return
    for x in bk:
        if x not in BOOKS:
            probs.append(f"books 不认的账 {x!r}(三本账 {list(BOOKS)})")
    for x in BOOKS:
        row = bk.get(x)
        if not isinstance(row, Mapping):
            probs.append(f"books.{x} 缺(三本账各自 开 / 半开 / 关 · 为什么 · 一条读数)")
            continue
        if row.get("open") not in BOOK_OPEN:
            probs.append(f"books.{x}.open ∈ {list(BOOK_OPEN)}(收到 {row.get('open')!r})")
        if not _s(row.get("why")):
            probs.append(f"books.{x}.why 要一句为什么(≥{SENTENCE_MIN_CHARS} 字)")
        if (p := _reading_problem(row.get("reading"), f"books.{x}")) is not None:
            probs.append(p)


def _norm_entries(b: dict[str, Any], probs: list[str]) -> None:
    ecs = _entry_classes()
    for f, need in (("prefer_entries", True), ("avoid_entries", False)):
        if f not in b:
            continue
        lst = b.get(f)
        if not isinstance(lst, list) or (need and not lst):
            probs.append(
                f"{f} 要一个列表{'(至少 1 条)' if need else ''} [{{entry_class, why, reading}}]"
            )
            continue
        for i, it in enumerate(lst):
            w = f"{f}[{i}]"
            if not isinstance(it, Mapping):
                probs.append(f"{w} 要写 {{entry_class, why, reading}}")
                continue
            if it.get("entry_class") not in ecs:
                probs.append(f"{w}.entry_class 不在入场类别闭集里(收到 {it.get('entry_class')!r})")
            if not _s(it.get("why"), 4):
                probs.append(f"{w}.why 要一句为什么")
            if (p := _reading_problem(it.get("reading"), w)) is not None:
                probs.append(p)


def _norm_moment_style(b: dict[str, Any], probs: list[str]) -> None:
    wb = b.get("when_to_buy")
    if "when_to_buy" in b:
        if not isinstance(wb, dict):
            probs.append("when_to_buy 要写 {moment, why, reading}")
        else:
            mo = str(wb.get("moment") or "").strip()
            mo = {v: k for k, v in MOMENTS.items()}.get(mo, mo)
            if mo not in MOMENTS:
                probs.append(
                    f"when_to_buy.moment ∈ {list(MOMENTS)}(竞价 / 开盘半小时 / 回踩 / 尾盘 · 收到 {wb.get('moment')!r})"
                )
            wb["moment"] = mo
            if not _s(wb.get("why"), 4):
                probs.append("when_to_buy.why 要一句为什么")
            if (p := _reading_problem(wb.get("reading"), "when_to_buy")) is not None:
                probs.append(p)


def _norm_paths(b: dict[str, Any], probs: list[str]) -> None:
    ps = b.get("paths")
    if not isinstance(ps, list) or not (1 <= len(ps) <= PATHS_MAX):
        probs.append(f"paths 要 1 ~ {PATHS_MAX} 个(主情形在前 · 至多再带两个备选)")
        return
    for i, p_ in enumerate(ps):
        w = f"paths[{i}]"
        if not isinstance(p_, dict):
            probs.append(f"{w} 要写 {{name, confirm_if, action / buy_when / holdings_do}}")
            continue
        if not _s(p_.get("name"), SHORT_MIN_CHARS):
            probs.append(f"{w}.name 缺")
        c = p_.get("confirm_if")
        if (q := _cond_problem(c, f"{w}.confirm_if", need_by=True)) is not None:
            probs.append(q)
        elif isinstance(c, dict):
            c["op"] = _norm_op(c.get("op"))
        if not any(_s(p_.get(k), SHORT_MIN_CHARS) for k in PATH_ACTION_KEYS):
            probs.append(f"{w} 要写对应的动作(action / buy_when / holdings_do 至少一格)")


def _norm_pools_switch(b: dict[str, Any], probs: list[str]) -> None:
    po = b.get("pools")
    if "pools" in b:
        if not isinstance(po, Mapping):
            probs.append("pools 要写 {trend: [...], contra: [...], event: [...]}(对象 · 不是买单)")
        else:
            for x in po:
                if x not in BOOKS:
                    probs.append(f"pools 不认的账 {x!r}")
            for x in BOOKS:
                lst = po.get(x)
                if lst is None:
                    probs.append(f"pools.{x} 缺(没有就写 [])")
                    continue
                if not isinstance(lst, list):
                    probs.append(f"pools.{x} 要一个列表 [{{kind, key, why}}]")
                    continue
                for i, it in enumerate(lst):
                    if (q := pool_item_problem(it, f"pools.{x}[{i}]")) is not None:
                        probs.append(q)
    sw = b.get("switch_if")
    if "switch_if" in b:
        if not isinstance(sw, list) or not sw:
            probs.append("switch_if 至少 1 条(什么读数出现就改这张表)")
        else:
            for i, c in enumerate(sw):
                if (q := _cond_problem(c, f"switch_if[{i}]", need_by=False)) is not None:
                    probs.append(q)
                elif isinstance(c, dict):
                    c["op"] = _norm_op(c.get("op"))


# rule:playbook.table
def normalize(body: Any) -> tuple[dict[str, Any], list[str]]:
    """形状核 + 规范化(纯函数):中文说法 ⇒ 英文键 · 比较符别名 ⇒ 规范 ⇒ (规范化的表, 问题清单)."""
    probs: list[str] = []
    if not isinstance(body, Mapping):
        return {}, [
            f"playbook 要是一个对象(字段 {list(PLAYBOOK_FIELDS)})· 收到 {type(body).__name__}"
        ]
    b: dict[str, Any] = json.loads(json.dumps(dict(body), ensure_ascii=False, default=str))
    for k in list(b):
        if k in MACHINE_FIELDS:
            b.pop(k)  # 机器填的格:写方带了照覆盖
        elif k in RETIRED_FIELDS:
            b.pop(k)
            probs.append(RETIRED_FIELDS[k])  # 收尾 A ⑤ · 退役字段拒收并指路(不当「不认的键」)
        elif k not in PLAYBOOK_FIELDS:
            probs.append(f"playbook 不认的键 {k!r}(字段 {list(PLAYBOOK_FIELDS)})")
    for f in PLAYBOOK_FIELDS:
        if f not in b:
            probs.append(f"playbook 缺 {f}")
    if "market_line" in b and not _s(b.get("market_line")):
        probs.append(f"market_line 要一句话(≥{SENTENCE_MIN_CHARS} 字 · 今天这个市场一句话)")
    tr = b.get("top3_readings")
    if "top3_readings" in b:
        if not isinstance(tr, list) or len(tr) != TOP_READINGS_N:
            probs.append(f"top3_readings 要正好 {TOP_READINGS_N} 条读数(十维里今天最要紧的三条)")
        else:
            for i, r in enumerate(tr):
                wrapped = {"reading": r}
                if (
                    p := _reading_problem(wrapped.get("reading"), f"top3_readings[{i}]")
                ) is not None:
                    probs.append(p)
    if "books" in b:
        _norm_books(b, probs)
    st = b.get("stock_type")
    if "stock_type" in b:
        if not isinstance(st, Mapping):
            probs.append("stock_type 要写 {mcap_band, pusher, position, reading}")
        else:
            for k in ("mcap_band", "pusher", "position"):
                if not _s(st.get(k), SHORT_MIN_CHARS):
                    probs.append(f"stock_type.{k} 缺(市值段 · 谁在推 · 位置)")
            if (p := _reading_problem(st.get("reading"), "stock_type")) is not None:
                probs.append(p)
    _norm_entries(b, probs)
    _norm_moment_style(b, probs)
    if "paths" in b:
        _norm_paths(b, probs)
    _norm_pools_switch(b, probs)
    return b, probs


def validate_shape(body: Any) -> list[str]:
    """形状核(纯函数):必填行 · 闭集取值 · 每行带 `reading` · 路径 1~3 个 · 三条读数 · 候选池对象键形状 ⇒ 问题清单."""
    return normalize(body)[1]


# ══ 行 ════════════════════════════════════════════════════════════════════


def rows_of(body: Mapping[str, Any]) -> dict[str, tuple[str, Any]]:
    """一张表 ⇒ {行键: (行的种类, 这一行)}(纯函数 · 印面顺序)."""
    out: dict[str, tuple[str, Any]] = {}
    if body.get("market_line") is not None:
        out["market_line"] = ("market", body.get("market_line"))
    if body.get("top3_readings") is not None:
        out["top3_readings"] = ("market", body.get("top3_readings"))
    books = body.get("books")
    for x in BOOKS:
        if isinstance(books, Mapping) and books.get(x) is not None:
            out[f"books.{x}"] = ("book", books[x])
    if body.get("stock_type") is not None:
        out["stock_type"] = ("stock_type", body["stock_type"])
    for f, kind in (("prefer_entries", "entry_prefer"), ("avoid_entries", "entry_avoid")):
        for i, it in enumerate(body.get(f) or []):
            out[f"{f}[{i}]"] = (kind, it)
    if body.get("when_to_buy") is not None:
        out["when_to_buy"] = ("when_to_buy", body["when_to_buy"])
    if (
        body.get("hold_style") is not None
    ):  # 🪦 只有 DEC-342 A-5 之前的历史版本行有它(逐行结算照念 · 写口不再收)
        out["hold_style"] = ("hold_style", body["hold_style"])
    for i, it in enumerate(body.get("paths") or []):
        out[f"paths[{i}]"] = ("path", it)
    pools = body.get("pools")
    for x in BOOKS:
        if isinstance(pools, Mapping) and x in pools:
            out[f"pools.{x}"] = ("pool", pools[x])
    for i, it in enumerate(body.get("switch_if") or []):
        out[f"switch_if[{i}]"] = ("switch", it)
    return out


def row_ids(body: dict[str, Any]) -> list[str]:
    """一张表的全部行键(按印面顺序 · 纯函数)."""
    return list(rows_of(body))


def _strip_readings(v: Any) -> Any:
    """比「逐字相同」时去掉读数(读数每天换截点 · 比的是这一行说了什么)."""
    if isinstance(v, Mapping):
        return {k: _strip_readings(x) for k, x in v.items() if k != "reading"}
    if isinstance(v, list):
        if v and all(isinstance(x, Mapping) and "key" in x and "v" in x for x in v):
            return sorted(str(x.get("key")) for x in v)  # 三条读数:比挑了哪三个键
        return [_strip_readings(x) for x in v]
    return v.strip() if isinstance(v, str) else v


def _canon(v: Any) -> str:
    return json.dumps(_strip_readings(v), ensure_ascii=False, sort_keys=True, default=str)


def _dump(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, sort_keys=True, default=str)


def same_rows(body: Mapping[str, Any], prev: Mapping[str, Any] | None) -> list[str]:
    """与前一版逐字相同的行(去读数比 · 空行不算 · 纯函数)."""
    if not prev:
        return []
    a, b = rows_of(body), rows_of(prev)
    # 空行(候选池 [] 这类)没有字可抄 ⇒ 不算「逐字相同」
    return [
        k
        for k, (_kind, v) in a.items()
        if v not in ([], {}, "", None) and k in b and _canon(v) == _canon(b[k][1])
    ]


def changed_rows(new: Mapping[str, Any], old: Mapping[str, Any] | None) -> list[str]:
    """新旧两版哪几行不一样(含读数 · 加了 / 去了的行也算 · 纯函数)."""
    a, b = rows_of(new), rows_of(old or {})
    out = [k for k, (_kd, v) in a.items() if k not in b or _dump(v) != _dump(b[k][1])]
    out += [k for k in b if k not in a]
    return out


# ══ 所引读数核 ═════════════════════════════════════════════════════════════


def _data_date(plan_date: date) -> date | None:
    from src.mcp_shared.trading_session import prev_trading_day

    return prev_trading_day(plan_date)


def _aware(now: datetime) -> datetime:
    return now if now.tzinfo else now.replace(tzinfo=_CN_TZ)


def _tick_day(plan_date: date, now: datetime) -> date | None:
    """读数的「那一拍」指哪一天:服务日开盘前 = 数据日(上一交易日)· 之后 = 服务日当天."""
    if _aware(now) < datetime.combine(plan_date, SESSION_OPEN_AT, tzinfo=_CN_TZ):
        return _data_date(plan_date)
    return plan_date


def near_keys(key: str, n: int = 5) -> list[str]:
    """字典里与这个键名字相近的键(拒收话里列 · 纯函数)."""
    import difflib

    from src.core import reading_dictionary as rd

    ks = sorted(rd.keys())
    near = difflib.get_close_matches(key, ks, n=n, cutoff=0.5)
    tail = key.rsplit(".", 1)[-1]
    for k in ks:
        if len(near) >= n:
            break
        if tail and len(tail) >= 3 and tail in k and k not in near:
            near.append(k)
    return near[:n]


def unknown_key_msg(where: str, key: str) -> str:
    """字典里没有这个键 ⇒ 拒收那一句(与买入五行同一句 + 列近义键)."""
    from src.db.cited_readings import unknown_key_msg as _base

    near = near_keys(key)
    return _base(where, key) + (f" · 字典里名字相近的键:{'、'.join(near)}" if near else "")


def _num(v: Any) -> Any:
    if hasattr(v, "is_finite"):
        return float(v)
    return v


def _daily_truth(
    conn: Any, key: str, src: str, *, plan_date: date, data_date: date
) -> tuple[bool, Any, str | None]:
    """日读数源的真值 ⇒ (这个源写口取得到, 真值, 数据日)· 取不到这个源 ⇒ (False, None, None)."""
    if src.startswith(MARKET_DIMS_FN):
        rk = key.split(".", 1)[1]
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT trade_date, value, value_text, missing FROM market_dims_daily "
                "WHERE reading_key = %s AND trade_date <= %s ORDER BY trade_date DESC LIMIT 1",
                (rk, data_date),
            )
            r = cur.fetchone()
        if not r:
            return True, None, None
        v = r.get("value") if r.get("value") is not None else r.get("value_text")
        return True, (None if r.get("missing") else _num(v)), str(r["trade_date"])
    table, _, rest = src.partition(".")
    col, _, jkey = rest.partition("->")
    if table not in DAILY_SOURCES or not re.fullmatch(r"[a-z_0-9]+", col or ""):
        return False, None, None
    with conn.cursor(row_factory=dict_row) as cur:
        if table == "env_gear_daily":
            cur.execute(
                "SELECT * FROM env_gear_daily WHERE for_trade_date = %s ORDER BY as_of_date DESC LIMIT 1",
                (plan_date,),
            )
            r = cur.fetchone()
            day = str(r["as_of_date"]) if r else None
        elif table == "sentiment_phase_daily":
            cur.execute(
                f"SELECT {col}, date FROM sentiment_phase_daily WHERE date = %s AND {col} IS NOT NULL "  # noqa: S608
                "ORDER BY (slot = 'verified') DESC, computed_at DESC LIMIT 1",
                (data_date,),
            )
            r = cur.fetchone()
            day = str(r["date"]) if r else None
        else:
            cur.execute(
                f"SELECT {col}, trade_date FROM market_state_daily WHERE trade_date = %s",  # noqa: S608
                (data_date,),
            )
            r = cur.fetchone()
            day = str(r["trade_date"]) if r else None
    if not r:
        return True, None, None
    v = r.get(col)
    if jkey:
        v = v.get(jkey) if isinstance(v, Mapping) else None
    return True, _num(v), day


_BOOL = {"yes": True, "no": False, "true": True, "false": False}


def _bool(x: Any) -> Any:
    if isinstance(x, bool):
        return x
    if isinstance(x, str):
        return _BOOL.get(x.strip().casefold(), x)
    return x


def _tick_check(
    conn: Any,
    *,
    key: str,
    cited: Any,
    as_of: str,
    obj: str | None,
    tbl: str,
    day: date,
    now: datetime,
    where: str,
) -> tuple[dict[str, Any] | None, str | None]:
    from src.db import cited_readings as cr

    if not _HHMM_RE.match(as_of):
        return None, f"{where} {key} 是盘中逐拍的读数 ⇒ as_of 写 'HH:MM'({day} 那一拍)"
    gaps = [{"missing": key, "instead": "打法表行"}] if cited is None else []
    if key == cr.BOARD_STRENGTH_KEY:
        row, fail = cr.check_board_strength(
            conn,
            cited=cited,
            as_of_hhmm=as_of,
            stance=None,
            line_key=obj,
            trade_date=day,
            now=now,
            gaps=gaps,
            where=where,
        )
    else:
        want_line = cr.TICK_TABLES[tbl] == "line_key"
        bad = (
            not obj
            or (want_line and not LINE_OBJ_RE.match(obj))
            or (not want_line and not _CODE_RE.match(obj))
        )
        if bad:
            what = "线键(reason:<词> / cluster:<簇码> / board:<板块>)" if want_line else " 6 位票码"
            return (
                None,
                f"{where} {key} 是{'线' if want_line else '票'}的逐拍读数 ⇒ reading.obj 写{what}(认哪一个对象)",
            )
        row, fail = cr.check_one(
            conn,
            key=key,
            cited=cited,
            as_of_hhmm=as_of,
            stance=None,
            line_key=obj if want_line else None,
            code=str(obj) if not want_line else "",
            trade_date=day,
            now=now,
            gaps=gaps,
            where=where,
        )
    out: dict[str, Any] = {"row": where, "key": key, "cited": cited, "day": str(day)}
    if row:
        out.update({k: row.get(k) for k in ("truth", "as_of", "diff", "ok")})
    if obj:
        out["obj"] = obj
    return out, (fail.get("msg") if fail else None)


# rule:playbook.table
def check_reading(
    conn: Any, reading: Any, *, plan_date: date, now: datetime, where: str
) -> tuple[dict[str, Any] | None, str | None]:
    """一条所引读数核 ⇒ (核对行 `{row, key, cited, truth, as_of, diff, ok, day, obj?}`, 拒收那一句 | None).

    - 键不在读数字典 ⇒ 拒(与买入五行同一句 · 列字典里名字相近的键);
    - 源在线表 / 成员表 ⇒ 复用 `cited_readings.check_one`(要 `obj` 说是哪条线 / 哪只票 · 那一拍 = 服务日开盘前是数据日、之后是今天);
      板块强度榜 ⇒ `cited_readings.check_board_strength`;
    - 日读数(环境档机器锚 · 情绪五相 · 市场状态标签 · 十维读数)⇒ 服务日那一行 / 数据日那一行的真值按字典容差比;
    - 别的源 ⇒ 拒(写口取不到真值)· 真值缺位 ⇒ 你写 null 才收。
    """
    from src.core import reading_dictionary as rd
    from src.db import cited_readings as cr

    p = _reading_problem(reading, where)
    if p is not None:
        return None, p
    assert isinstance(reading, Mapping)
    key = str(reading.get("key")).strip()
    cited = reading.get("v")
    as_of = str(reading.get("as_of")).strip()
    obj = str(reading.get("obj") or "").strip() or None
    ent = rd.reading(key)
    if ent is None:
        return None, unknown_key_msg(where, key)
    src = str(ent.get("source") or "")
    tbl = src.partition(".")[0]
    n = _aware(now)
    if key == cr.BOARD_STRENGTH_KEY or tbl in cr.TICK_TABLES:
        day = _tick_day(plan_date, n)
        if day is None:
            return (
                None,
                f"{where} {key}:交易日历读不到 {plan_date} 的上一交易日 ⇒ 认不出是哪一天的拍",
            )
        return _tick_check(
            conn, key=key, cited=cited, as_of=as_of, obj=obj, tbl=tbl, day=day, now=n, where=where
        )
    data_date = _data_date(plan_date)
    if data_date is None:
        return None, f"{where} {key}:交易日历读不到 {plan_date} 的上一交易日"
    ok_src, truth, dday = _daily_truth(conn, key, src, plan_date=plan_date, data_date=data_date)
    if not ok_src:
        return None, (
            f"{where} {key} 的出处是 {src} ⇒ 写口取不到它的真值 · 打法表的行引 线表 / 成员表(带 obj)· 板块强度榜 · 十维读数 ·"
            " 环境档机器锚 · 情绪五相 · 市场状态标签 里的键"
        )
    if rd.unit_of(key) == "bool":
        truth, cited = _bool(truth), _bool(cited)
    if isinstance(truth, str) and truth.strip().casefold() in {
        x.strip().casefold() for x in rd.missing_values(key)
    }:
        truth = None
    row: dict[str, Any] = {
        "row": where,
        "key": key,
        "cited": cited,
        "truth": truth,
        "as_of": dday or as_of,
        "diff": None,
        "ok": False,
        "day": dday,
    }
    try:
        ok, diff = rd.within_tolerance(key, cited, truth)
    except rd.TruthMissing:
        if cited is None:
            row["ok"], row["diff"] = True, "缺位"
            return row, None
        return (
            row,
            f"{where} {key}:{dday or data_date} 那一日这一格缺位(机器取不到)而你写了 {cited!r} ⇒ 缺位写 v: null",
        )
    except rd.ToleranceUndefined:
        return row, f"{where} {key} 的容差字典没登也推不出 ⇒ 先补字典"
    row["ok"], row["diff"] = bool(ok), diff
    if ok:
        return row, None
    return (
        row,
        f"{where} {key} 写 {cited!r},{dday} 那一日真值 {truth!r}(差 {diff})⇒ 超过字典容差 · 照真值改",
    )


def _fmt_value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v).strip()


def compile_cond(c: Mapping[str, Any], where: str) -> tuple[dict[str, Any] | None, str | None]:
    """路径预案 `confirm_if` / 换表条件一条 ⇒ (编好的条件 + by / obj, 拒收那一句)· 过判断栏同一把尺(次日能结算才收)."""
    from src.db.card_judgement import ConditionError, compile_condition, writable_keys_hint

    by = str(c.get("by") or "").strip() or None
    text = f"{str(c.get('metric')).strip()} {_norm_op(c.get('op'))} {_fmt_value(c.get('value'))}"
    if by == "09:25":
        text += " @09:25"
    try:
        comp = compile_condition(text, allowed_prefixes=("line", "stock"))
    except ConditionError as e:
        msg = f"{where} {e}"
        if getattr(e, "key_rejected", False):
            msg += " · " + writable_keys_hint("stock")
        return None, msg
    obj = str(c.get("obj") or "").strip() or None
    is_line = str(comp["key"]).startswith("line.")
    if (
        not obj
        or (is_line and not LINE_OBJ_RE.match(obj))
        or (not is_line and not _CODE_RE.match(obj))
    ):
        what = "线键(reason:<词> / cluster:<簇码> / board:<板块>)" if is_line else "6 位票码"
        return None, f"{where} {comp['key']} 要写 obj = {what}(次日对着哪个对象结算)"
    return {**comp, "by": by, "obj": obj}, None


_READING_KINDS = ("book", "stock_type", "entry_prefer", "entry_avoid", "when_to_buy")


def _check_body(
    conn: Any,
    body: dict[str, Any],
    *,
    plan_date: date,
    now: datetime,
    only_rows: Sequence[str] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """表里带读数的行逐条核 + 路径预案 / 换表条件编译 ⇒ (核对行, 拒收清单)· `only_rows` 给了只核这几行."""
    cited: list[dict[str, Any]] = []
    probs: list[str] = []

    def _one(r: Any, where: str) -> None:
        row, fail = check_reading(conn, r, plan_date=plan_date, now=now, where=where)
        if row:
            cited.append(row)
        if fail:
            probs.append(fail)

    for rid, (kind, v) in rows_of(body).items():
        if only_rows is not None and rid not in only_rows:
            continue
        if rid == "top3_readings":
            for i, r in enumerate(v or []):
                _one(r, f"top3_readings[{i}]")
        elif kind in _READING_KINDS:
            _one((v or {}).get("reading"), rid)
        elif kind == "path":
            if (
                fail := compile_cond((v or {}).get("confirm_if") or {}, f"{rid}.confirm_if")[1]
            ) is not None:
                probs.append(fail)
        elif kind == "switch" and (fail := compile_cond(v or {}, rid)[1]) is not None:
            probs.append(fail)
    return cited, probs


# ══ 存取 ══════════════════════════════════════════════════════════════════


def _latest(conn: Any, plan_date: date) -> dict[str, Any] | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT * FROM playbook_versions WHERE plan_date = %s ORDER BY version DESC LIMIT 1",
            (plan_date,),
        )
        r = cur.fetchone()
    return dict(r) if r else None


#: 比「与前一天逐字相同」最多往回找几个日历日
PREV_LOOKBACK_DAYS = 10


def _prev_body(conn: Any, plan_date: date) -> tuple[date | None, dict[str, Any] | None]:
    """前一个有打法表的服务日(往回 ≤ `PREV_LOOKBACK_DAYS` 个日历日)的最后一版."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT plan_date, body FROM playbook_versions WHERE plan_date < %s AND plan_date >= %s "
            "ORDER BY plan_date DESC, version DESC LIMIT 1",
            (plan_date, plan_date - timedelta(days=PREV_LOOKBACK_DAYS)),
        )
        r = cur.fetchone()
    return (r["plan_date"], r["body"]) if r else (None, None)


def _insert_version(
    conn: Any,
    *,
    plan_date: date,
    kind: str,
    written_by: str,
    now: datetime,
    body: dict[str, Any],
    changed: list[str],
    changes: Any,
    cited: list[dict[str, Any]],
    no_night: bool,
    still_holds_reading: Any = None,
    note: str | None = None,
) -> dict[str, Any]:
    prev = _latest(conn, plan_date)
    version = int(prev["version"]) + 1 if prev else 1
    prev_day, prev_body = _prev_body(conn, plan_date)
    same = same_rows(body, prev_body)
    full = {
        **{f: body.get(f) for f in PLAYBOOK_FIELDS},
        "version": version,
        "written_by": written_by,
        "written_at": _aware(now).isoformat(timespec="seconds"),
        "rows_same_as_prev": same,
        "no_night_version": bool(no_night),
    }

    def _j(x: Any) -> Jsonb:
        return Jsonb(json.loads(json.dumps(x, ensure_ascii=False, default=str)))

    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO playbook_versions (plan_date, version, kind, written_by, written_at, body, changed_rows, changes, "
            "cited, rows_same_as_prev, prev_plan_date, no_night_version, still_holds_reading, note) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                plan_date,
                version,
                kind,
                written_by,
                _aware(now),
                _j(full),
                list(changed),
                _j(changes if changes is not None else []),
                _j(cited),
                same,
                prev_day,
                bool(no_night),
                _j(still_holds_reading) if still_holds_reading is not None else None,
                note,
            ),
        )
    return {
        "plan_date": plan_date.isoformat(),
        "version": version,
        "kind": kind,
        "written_by": written_by,
        "written_at": full["written_at"],
        "changed_rows": list(changed),
        "rows_same_as_prev": same,
        "no_night_version": bool(no_night),
        "cited": cited,
    }


# rule:playbook.table
def write_night(
    conn: Any,
    *,
    plan_date: date,
    playbook: dict[str, Any],
    task_id: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """研判场夜版 ⇒ 新一版(`kind='night'`)· 不提交 ⇒ `{plan_date, version, rows_same_as_prev, cited, warnings}`;拒 ⇒ `PlaybookError`."""
    from src.core.time_utils import now_cn

    if task_id not in NIGHT_WRITERS:
        raise PlaybookError(
            [f"打法表夜版只由研判场写(source_task ∈ {sorted(NIGHT_WRITERS)})· 收到 {task_id!r}"]
        )
    n = now or now_cn()
    body, probs = normalize(playbook)
    if probs:
        raise PlaybookError(probs)
    cited, fails = _check_body(conn, body, plan_date=plan_date, now=n)
    if fails:
        raise PlaybookError(fails)
    out = _insert_version(
        conn,
        plan_date=plan_date,
        kind="night",
        written_by=task_id,
        now=n,
        body=body,
        changed=row_ids(body),
        changes=[],
        cited=cited,
        no_night=False,
    )
    same = out["rows_same_as_prev"]
    warnings = (
        [f"与前一天逐字相同的行 {len(same)} 行:{'、'.join(same)}(不拒 · 看一眼是不是在填空)"]
        if same
        else []
    )
    return {**out, "warnings": warnings}


_PATH_TOKEN_RE = re.compile(r"^([a-z_0-9]+)(?:\[(\d+)\])?$")


def _parse_path(path: str) -> list[tuple[str, int | None]] | None:
    toks: list[tuple[str, int | None]] = []
    for part in str(path or "").strip().split("."):
        m = _PATH_TOKEN_RE.match(part)
        if not m:
            return None
        toks.append((m.group(1), int(m.group(2)) if m.group(2) is not None else None))
    return toks or None


#: 行里带 `reading` 的字段(改它里面的格 ⇒ 这条修表的读数顶上这一行的读数)
_READING_ROOTS = (
    "books",
    "stock_type",
    "when_to_buy",
    "prefer_entries",
    "avoid_entries",
)


def _set_path(
    body: dict[str, Any], toks: list[tuple[str, int | None]], new: Any, path: str
) -> str | None:
    node: Any = body
    for i, (name, idx) in enumerate(toks):
        last = i == len(toks) - 1
        if not isinstance(node, dict):
            return f"修表 path {path!r} 走不到(中途不是一个对象)"
        if idx is None:
            if last:
                node[name] = new
            else:
                if not isinstance(node.get(name), dict):
                    node[name] = {}
                node = node[name]
            continue
        lst = node.get(name)
        if not isinstance(lst, list):
            lst = []
            node[name] = lst
        if idx > len(lst):
            return f"修表 path {path!r}:{name} 现在只有 {len(lst)} 条(索引写 0 ~ {len(lst)})"
        if last:
            if new is None:
                if idx < len(lst):
                    lst.pop(idx)
            elif idx == len(lst):
                lst.append(new)
            else:
                lst[idx] = new
        else:
            if idx == len(lst):
                lst.append({})
            node = lst[idx]
    return None


def _stamp_reading(
    body: dict[str, Any], toks: list[tuple[str, int | None]], new: Any, reading: Mapping[str, Any]
) -> None:
    """这条修表的读数是改后这一行的依据:改了行里的格 ⇒ 顶上这一行的读数;整行换新而没带读数 ⇒ 补上."""
    root, ridx = toks[0]
    inner = len(toks) > 1
    if root == "books" and inner:
        tgt = (body.get("books") or {}).get(toks[1][0])
        if isinstance(tgt, dict):
            tgt["reading"] = dict(reading)
    elif root == "books":
        for tgt in (body.get("books") or {}).values():
            if isinstance(tgt, dict) and not tgt.get("reading"):
                tgt["reading"] = dict(reading)
    elif root in ("stock_type", "when_to_buy") and isinstance(body.get(root), dict):
        if inner or not (isinstance(new, Mapping) and new.get("reading")):
            body[root]["reading"] = dict(reading)
    elif root in ("prefer_entries", "avoid_entries"):
        lst = body.get(root) or []
        if ridx is not None and ridx < len(lst) and isinstance(lst[ridx], dict):
            if inner or not lst[ridx].get("reading"):
                lst[ridx]["reading"] = dict(reading)
        elif ridx is None:
            for it in lst:
                if isinstance(it, dict) and not it.get("reading"):
                    it["reading"] = dict(reading)


# rule:playbook.table
def apply_change(body: dict[str, Any], change: Mapping[str, Any]) -> str | None:
    """一条修表落到表上(就地改 · 纯函数)⇒ 拒收一句 | None.

    `path` = 字段[.子格][索引]:`books.contra.open` · `paths[0]` · `pools.event` · `top3_readings[1]` · `when_to_buy.moment` ·
    `prefer_entries`;列表索引 = 现有长度 ⇒ 追加;`new: null` 落在列表元素上 ⇒ 去掉这一条。
    改的是带读数那一类行里的格 ⇒ 这条修表的 `reading` 顶上这一行的读数。
    """
    path = str(change.get("path") or "")
    toks = _parse_path(path)
    if toks and toks[0][0] in RETIRED_FIELDS:
        return RETIRED_FIELDS[toks[0][0]]
    if not toks or toks[0][0] not in PLAYBOOK_FIELDS:
        return f"修表 path {change.get('path')!r} 认不出(行键 · 如 books.contra.open / paths[0] / pools.event / top3_readings)"
    new = change.get("new")
    if (fail := _set_path(body, toks, new, path)) is not None:
        return fail
    reading = change.get("reading")
    if toks[0][0] in _READING_ROOTS and isinstance(reading, Mapping):
        _stamp_reading(body, toks, new, reading)
    return None


def _today_pool_disposals(conn: Any, d: date) -> list[dict[str, Any]]:
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT id, fact_ref, book, target_kind, target_key, why FROM catalyst_disposals "
                "WHERE trade_date = %s AND disposal = 'pool' AND target_key IS NOT NULL ORDER BY id",
                (d,),
            )
            return [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 落对象读不到 ⇒ 简版不并池(日志 · 回执没有 merged_pool)
        logger.warning(f"playbook · 落对象读不到(简版不并池)· {type(e).__name__}: {e!s:.80}")
        return []


def _merge_into(body: dict[str, Any], book: str, item: dict[str, Any]) -> bool:
    pools = body.get("pools")
    if not isinstance(pools, dict):
        pools = {b: [] for b in BOOKS}
        body["pools"] = pools
    lst = pools.setdefault(book, [])
    if any(
        isinstance(x, Mapping) and x.get("kind") == item["kind"] and x.get("key") == item["key"]
        for x in lst
    ):
        return False
    lst.append(item)
    return True


def _revise_still_holds(
    conn: Any,
    *,
    task_id: str,
    cur_v: dict[str, Any] | None,
    reading: Any,
    why: str | None,
    d: date,
    n: datetime,
) -> dict[str, Any]:
    if cur_v is None:
        raise PlaybookError(
            [f"今天({d})没有打法表 ⇒ 复核不了 · 先写简版:revise_playbook(base='desk', changes=[…])"]
        )
    if reading is None:
        raise PlaybookError(["still_holds=true 必带 reading 一条(为什么还成立 · {key, v, as_of})"])
    row, fail = check_reading(conn, reading, plan_date=d, now=n, where="still_holds")
    if fail:
        raise PlaybookError([fail])
    out = _insert_version(
        conn,
        plan_date=d,
        kind="still_holds",
        written_by=task_id,
        now=n,
        body=dict(cur_v["body"]),
        changed=[],
        changes=[],
        cited=[row] if row else [],
        no_night=bool(cur_v.get("no_night_version")),
        still_holds_reading=reading,
        note=(str(why).strip()[:300] if why else None),
    )
    conn.commit()
    return out


def _change_readings(
    conn: Any, chs: list[Any], d: date, n: datetime
) -> tuple[list[dict[str, Any]], list[str]]:
    probs: list[str] = []
    cited: list[dict[str, Any]] = []
    for i, ch in enumerate(chs):
        if not isinstance(ch, Mapping):
            probs.append(f"changes[{i}] 要写 {{path, new, reading}}")
            continue
        if not isinstance(ch.get("reading"), Mapping):
            probs.append(
                f"changes[{i}]({ch.get('path')})必带 reading 一条(这一行为什么这么改 · 机器核)"
            )
            continue
        row, fail = check_reading(
            conn, ch.get("reading"), plan_date=d, now=n, where=f"changes[{i}]({ch.get('path')})"
        )
        if row:
            cited.append(row)
        if fail:
            probs.append(fail)
    return cited, probs


# rule:playbook.table
def revise(
    conn: Any,
    *,
    task_id: str,
    changes: list[dict[str, Any]] | None,
    still_holds: bool | None = None,
    reading: dict[str, Any] | None = None,
    base: str | None = None,
    why: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """修表 / 复核不改 / 自写简版 ⇒ 新一版 · 提交 ⇒ `{plan_date, version, kind, changed_rows, cited, rows_same_as_prev, no_night_version}`.

    - 写方:哨兵 · 作战台两场(`REVISE_WRITERS`);服务日 = 今天。
    - `changes=[{path, new, reading}]`:只改点到的行;每条必带 `reading` 并过机器核;改后的整张表再过一遍形状;
      改到的路径预案 / 换表条件过条件编译、改到的带读数的行过所引读数核。
    - `still_holds=true` 且 `changes=[]` = 复核后不改:必带 `reading`(为什么还成立)· 过核 · 留底一行(`kind='still_holds'`)。
    - `base='desk'` = 今天没有打法表(夜链没跑)⇒ 执行官按机器底图写整张简版(`changes` 覆盖全部必填行 · `no_night_version=true`)·
      今天哨兵落进候选池的对象自动并进去。
    """
    from src.core.time_utils import now_cn

    if task_id not in REVISE_WRITERS:
        raise PlaybookError(
            [
                f"修打法表只属哨兵与作战台两场 {sorted(REVISE_WRITERS)}(研判场夜版走 record_battle_plan)· 收到 {task_id!r}"
            ]
        )
    n = _aware(now or now_cn())
    d = n.date()
    cur_v = _latest(conn, d)
    if changes is not None and not isinstance(changes, list):
        raise PlaybookError(["changes 要一个列表 [{path, new, reading}]"])
    chs: list[Any] = list(changes or [])
    if base is not None and base not in REVISE_BASES:
        raise PlaybookError(
            [f"base ∈ {list(REVISE_BASES)}(desk = 今天没有打法表,自写整张简版)· 收到 {base!r}"]
        )
    if still_holds:
        if chs:
            raise PlaybookError(
                ["still_holds=true 是「复核后不改」:changes 要为空(要改就不写 still_holds)"]
            )
        return _revise_still_holds(
            conn, task_id=task_id, cur_v=cur_v, reading=reading, why=why, d=d, n=n
        )
    if not chs:
        raise PlaybookError(
            ["修表要 changes=[{path, new, reading}] 至少一条;复核不改写 still_holds=true + reading"]
        )
    cited, probs = _change_readings(conn, chs, d, n)
    if probs:
        raise PlaybookError(probs)
    if base == "desk":
        if cur_v is not None:
            raise PlaybookError(
                [
                    f"今天已有打法表 v{cur_v['version']}(写方 {cur_v['written_by']})⇒ 只改变了的行(不写 base)"
                ]
            )
        body: dict[str, Any] = {}
        kind, no_night = "desk_base", True
    else:
        if cur_v is None:
            raise PlaybookError(
                [
                    f"今天({d})没有打法表(夜链没跑 · 无夜版)⇒ revise_playbook(base='desk', changes=[整张简版 · 每行引一条读数])"
                ]
            )
        body = json.loads(json.dumps(cur_v["body"], ensure_ascii=False, default=str))
        kind, no_night = "revise", bool(cur_v.get("no_night_version"))
    for i, ch in enumerate(chs):
        if (fail := apply_change(body, ch)) is not None:
            probs.append(f"changes[{i}]:{fail}")
    if probs:
        raise PlaybookError(probs)
    merged: list[dict[str, Any]] = []
    if base == "desk":
        if isinstance(body.get("pools"), dict):
            for x in BOOKS:
                body["pools"].setdefault(x, [])
        for dsp in _today_pool_disposals(conn, d):
            item = {
                "kind": dsp["target_kind"],
                "key": dsp["target_key"],
                "why": f"隔夜事实 {dsp['fact_ref']} 落对象(哨兵)· {str(dsp.get('why') or '')[:60]}",
            }
            if (
                dsp.get("book") in BOOKS
                and isinstance(body.get("pools"), dict)
                and _merge_into(body, str(dsp["book"]), item)
            ):
                merged.append(
                    {"book": dsp["book"], "key": dsp["target_key"], "disposal_id": dsp["id"]}
                )
    body, shape = normalize(body)
    if shape:
        raise PlaybookError(
            [f"改完的整张表形状不对:{p}" for p in shape]
            + (["(今天是简版:base='desk' 的 changes 要覆盖全部必填行)"] if base == "desk" else [])
        )
    changed = changed_rows(body, None if base == "desk" else cur_v["body"])  # type: ignore[index]
    embed_cited, embed_fail = _check_body(conn, body, plan_date=d, now=n, only_rows=changed)
    if embed_fail:
        raise PlaybookError(embed_fail)
    seen = {(c.get("row"), c.get("key")) for c in cited}
    out = _insert_version(
        conn,
        plan_date=d,
        kind=kind,
        written_by=task_id,
        now=n,
        body=body,
        changed=changed,
        changes=chs,
        cited=cited + [c for c in embed_cited if (c.get("row"), c.get("key")) not in seen],
        no_night=no_night,
        note=(str(why).strip()[:300] if why else None),
    )
    conn.commit()
    if merged:
        out["merged_pool"] = merged
    return out


# rule:sentinel.catalyst_disposal
def merge_pool_item(
    conn: Any,
    *,
    plan_date: date,
    book: str,
    item: dict[str, Any],
    by: str,
    ref: str,
    now: datetime | None = None,
) -> int | None:
    """把一个对象并进某本账的候选池(哨兵落对象 `pool` · 机器并池 · 新一版 `kind='catalyst_merge'`)⇒ 新版本号;
    今天没有打法表 ⇒ None(执行官写简版时自动并)· 池里已有同一个对象 ⇒ 当前版本号(不另起一版)· 不提交."""
    from src.core.time_utils import now_cn

    cur_v = _latest(conn, plan_date)
    if cur_v is None or book not in BOOKS:
        return None
    if (p := pool_item_problem(item, f"pools.{book}")) is not None:
        raise PlaybookError([p])
    body = json.loads(json.dumps(cur_v["body"], ensure_ascii=False, default=str))
    if not _merge_into(body, book, dict(item)):
        return int(cur_v["version"])
    body = {f: body.get(f) for f in PLAYBOOK_FIELDS}
    out = _insert_version(
        conn,
        plan_date=plan_date,
        kind="catalyst_merge",
        written_by=by,
        now=now or now_cn(),
        body=body,
        changed=[f"pools.{book}"],
        changes=[{"path": f"pools.{book}", "add": dict(item), "ref": ref}],
        cited=[],
        no_night=bool(cur_v.get("no_night_version")),
        note=f"落对象并池 · {ref}",
    )
    return int(out["version"])


def current(conn: Any, plan_date: date) -> dict[str, Any] | None:
    """这一天的当前版(版本号最大那一行)⇒ `{plan_date, version, kind, written_by, written_at, body, no_night_version, rows_same_as_prev, settlement}` | None."""
    r = _latest(conn, plan_date)
    if r is None:
        return None
    return {
        "plan_date": str(r["plan_date"]),
        "version": int(r["version"]),
        "kind": r["kind"],
        "written_by": r["written_by"],
        "written_at": r["written_at"],
        "body": r["body"],
        "no_night_version": bool(r["no_night_version"]),
        "rows_same_as_prev": list(r.get("rows_same_as_prev") or []),
        "settlement": r.get("settlement"),
    }


def versions(conn: Any, plan_date: date) -> list[dict[str, Any]]:
    """这一天每一版(旧 → 新)⇒ `[{version, kind, written_by, written_at, changed_rows, note, no_night_version}]`."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT version, kind, written_by, written_at, changed_rows, note, no_night_version FROM playbook_versions "
            "WHERE plan_date = %s ORDER BY version",
            (plan_date,),
        )
        return [dict(r) for r in cur.fetchall()]


def pool_objects(conn: Any, plan_date: date) -> dict[str, list[dict[str, Any]]]:
    """当前版三本账的候选池 ⇒ `{trend: [{kind, key, why}], contra: […], event: […]}`(给盯盘面与事件流判「打法表点名的对象」· 没有表 ⇒ 三个空列表)."""
    cur_v = _latest(conn, plan_date)
    pools = ((cur_v or {}).get("body") or {}).get("pools") or {}
    return {b: [dict(x) for x in (pools.get(b) or []) if isinstance(x, Mapping)] for b in BOOKS}


def scorecard(conn: Any, plan_date: date) -> dict[str, Any] | None:
    """上一个有逐行结算的服务日(< plan_date)最后一版的逐行对错汇总(开场材料「昨天这张表逐行对了几成」)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT plan_date, version FROM playbook_row_settlement WHERE plan_date < %s "
            "ORDER BY plan_date DESC, version DESC LIMIT 1",
            (plan_date,),
        )
        k = cur.fetchone()
        if not k:
            return None
        cur.execute(
            "SELECT row_id, row_kind, verdict, why FROM playbook_row_settlement WHERE plan_date = %s AND version = %s "
            "ORDER BY row_id",
            (k["plan_date"], k["version"]),
        )
        rows = [dict(r) for r in cur.fetchall()]
    cnt = {v: sum(1 for r in rows if r["verdict"] == v) for v in ROW_VERDICTS}
    scored = cnt["right"] + cnt["wrong"]
    return {
        "plan_date": str(k["plan_date"]),
        "version": int(k["version"]),
        "counts": cnt,
        "right_rate": round(cnt["right"] / scored, 4) if scored else None,
        "rows": rows,
    }


def snapshot_block(conn: Any, plan_date: date) -> dict[str, Any]:
    """`query_battle_plan().playbook`:当前版的整张表(字段平铺)+ `has_playbook` · `version` · `written_by` · `written_at` ·
    `no_night_version` · `revisions` · `rows_same_as_prev` · `settlement` · `scorecard`(上一个服务日逐行对错汇总)· 没有 ⇒ `has_playbook=False` + `missing`."""
    cur_v = _latest(conn, plan_date)
    try:
        with conn.transaction():
            sc = scorecard(conn, plan_date)
    except Exception as e:  # noqa: BLE001 · 记分读不到不拖垮读口
        sc = {"missing": "unknown", "note": f"读失败 {type(e).__name__}"}
    if cur_v is None:
        return {
            "has_playbook": False,
            "missing": f"{plan_date} 没有打法表(夜链没跑 · 无夜版)⇒ 执行官开场按机器底图写简版 revise_playbook(base='desk')",
            "version": None,
            "revisions": [],
            "rows_same_as_prev": [],
            "settlement": None,
            "scorecard": sc,
        }
    body = cur_v["body"] or {}
    return {
        **{f: body.get(f) for f in PLAYBOOK_FIELDS},
        "has_playbook": True,
        "plan_date": str(cur_v["plan_date"]),
        "version": int(cur_v["version"]),
        "kind": cur_v["kind"],
        "written_by": cur_v["written_by"],
        "written_at": cur_v["written_at"],
        "no_night_version": bool(cur_v["no_night_version"]),
        "rows_same_as_prev": list(cur_v.get("rows_same_as_prev") or []),
        "revisions": versions(conn, plan_date),
        "settlement": cur_v.get("settlement"),
        "scorecard": sc,
    }


# ══ 夜里对账(D2)与逐行结算(补 4)══════════════════════════════════════


def _cn(x: datetime) -> datetime:
    return x.replace(tzinfo=_CN_TZ) if x.tzinfo is None else x.astimezone(_CN_TZ)


def obj_rows(
    conn: Any, d: date, obj: str, as_of: datetime
) -> tuple[list[dict[str, Any]], list[datetime]]:
    """一个对象当天的行 + 当天出现过的常规拍(与判断栏夜里结算同一取法 · 票的竞价拍取全市场快照竞价行)."""
    with conn.cursor(row_factory=dict_row) as cur:
        if LINE_OBJ_RE.match(obj):
            cur.execute(
                "SELECT * FROM line_tick_5min WHERE trade_date = %s AND tick_ts <= %s AND line_key = %s ORDER BY tick_ts",
                (d, as_of, obj),
            )
            rows = [dict(r) for r in cur.fetchall()]
            cur.execute(
                "SELECT DISTINCT tick_ts FROM line_tick_5min WHERE trade_date = %s AND tick_kind = 'regular' AND tick_ts <= %s",
                (d, as_of),
            )
        else:
            cur.execute(
                "SELECT DISTINCT ON (code) code, tick_ts, 'auction' AS tick_kind, pct_change FROM market_snapshot_5min "
                "WHERE trade_date = %s AND code = %s AND tick_kind = 'auction' ORDER BY code, tick_ts DESC",
                (d, obj),
            )
            rows = [dict(r) for r in cur.fetchall()]
            cur.execute(
                "SELECT * FROM line_member_tick WHERE trade_date = %s AND tick_ts <= %s AND code = %s ORDER BY tick_ts",
                (d, as_of, obj),
            )
            rows += [dict(r) for r in cur.fetchall()]
            cur.execute(
                "SELECT DISTINCT tick_ts FROM line_member_tick WHERE trade_date = %s AND tick_ts <= %s",
                (d, as_of),
            )
        grid = [_cn(r["tick_ts"]) for r in cur.fetchall()]
    return rows, grid


def _hhmm_dt(d: date, hm: Any) -> datetime:
    hh, mm = (int(x) for x in str(hm).split(":"))
    return datetime.combine(d, time(hh, mm), tzinfo=_CN_TZ)


def eval_cond(
    conn: Any, d: date, c: Mapping[str, Any], as_of: datetime, *, since: datetime | None = None
) -> dict[str, Any]:
    """一条编好的条件(带 by / obj)对当天判:`by` 给了 ⇒ 只看 by 及之前的拍(那之前任一拍成立 = 确认).

    🔴 12-03 B-14(#1393 · M053 · #1420):`since` = 这一版表的写入时刻 ⇒ **只认写入之后落的拍**(拍的时刻晚于写入)——
    写表之前就已成立的事实不算这版预判的命中;条件的截点(`by` / `at`)早于写入 ⇒ 判不出(`unknown` · 写明 · 不当不成立)。
    `since` 不给(盘中面板「此刻命中哪一支」)⇒ 照旧看全天。"""
    from src.fetch.night_settlement import evaluate

    rows, grid = obj_rows(conn, d, str(c["obj"]), as_of)
    by = c.get("by")
    at = c.get("at")
    base = {"text": c.get("text"), "key": c.get("key"), "obj": c.get("obj"), "by": by}
    if since is not None:
        s0 = _cn(since)
        for label, hm in (("by", by), ("at", at)):
            if (
                hm and _hhmm_dt(d, hm) <= s0
            ):  # 截点那一拍(HH:MM:00)不晚于写入 ⇒ 写入之后没有可结算的拍
                return {
                    **base,
                    "result": "unknown",
                    "since": s0.isoformat(timespec="seconds"),
                    "why": f"这版表 {s0:%H:%M} 才写,条件截点 {label} {hm} 已过(写入之后没有可结算的拍 · 判不出,不是不成立)",
                }
        rows = [r for r in rows if _cn(r["tick_ts"]) > s0]
        grid = [g for g in grid if g > s0]
    if by and by != "09:25":
        cut = _hhmm_dt(d, by) + timedelta(seconds=59)
        rows = [r for r in rows if _cn(r["tick_ts"]) <= cut]
        grid = [g for g in grid if g <= cut]
    cond = {k: c.get(k) for k in ("text", "key", "op", "value", "at", "unit", "column")}
    e = evaluate(cond, rows, grid, d)
    out = {**e, "obj": c.get("obj"), "by": by}
    if since is not None:
        out["since"] = _cn(since).isoformat(timespec="seconds")
    return out


def _met_at(p: Mapping[str, Any]) -> str:
    """一支路径成立的时刻(ISO 串 · 状态型条件取当天第一次成立的那一拍 · 没有 ⇒ '9' 排最后)."""
    return str(p.get("first_met_at") or p.get("tick") or "9")


def exclusive_paths(paths_out: list[dict[str, Any]]) -> dict[str, Any] | None:
    """路径预案几支互斥 ⇒ **至多一支成立**(就地改 · 12-03 B-14 · M053 / #1393)⇒ 命中那一支 `{idx, name, main, tick}` | None.

    成立的里头取最早成立的那一支(同一拍 ⇒ 序号小的 · 主情形在前);其余也成立的:晚于它 ⇒ `not_met` + `preempted_by`
    (「互斥:#i 先成立 @HH:MM · 本支 @HH:MM 也成立 · 一天只走一条路」· 本来的成立拍另存 `met_tick_ignored`);
    与它同一拍 ⇒ `unknown`(两支同拍都成立 ⇒ 判不出今天走的是哪条 · 这版预案两支写得不互斥)。纯函数。"""
    met = [p for p in paths_out if p.get("result") == "met"]
    if not met:
        return None
    best = min(met, key=lambda p: (_met_at(p), int(p["idx"])))
    t0 = _met_at(best)
    for p in met:
        if p is best:
            continue
        t1 = _met_at(p)
        p["met_tick_ignored"] = t1
        p["preempted_by"] = int(best["idx"])
        if t1 == t0:
            p["result"] = "unknown"
            p["why"] = (
                f"与 #{best['idx']} 同一拍 {t0[11:16]} 都成立(互斥两支同拍成立 ⇒ 判不出今天走的是哪条 · 这版两支写得不互斥)"
            )
        else:
            p["result"] = "not_met"
            p["why"] = (
                f"互斥:#{best['idx']} 先成立 @{t0[11:16]}(本支 @{t1[11:16]} 也成立 · 一天只走一条路 · 不算)"
            )
    return {
        "idx": best["idx"],
        "name": best.get("name"),
        "main": best["idx"] == 0,
        "tick": best.get("tick") or best.get("first_met_at"),
    }


def _settle_paths(
    conn: Any,
    d: date,
    body: Mapping[str, Any],
    as_of: datetime,
    *,
    written_at: datetime | None = None,
) -> dict[str, Any]:
    """一版表的路径预案与换表条件 ⇒ 结算(🔴 12-03 B-14:只认这版写入之后的拍 · 互斥几支至多一支成立)."""
    paths_out: list[dict[str, Any]] = []
    for i, p in enumerate(body.get("paths") or []):
        c, fail = compile_cond((p or {}).get("confirm_if") or {}, f"paths[{i}].confirm_if")
        if fail or c is None:
            paths_out.append(
                {
                    "idx": i,
                    "name": (p or {}).get("name"),
                    "result": "unknown",
                    "why": f"条件编不成:{fail}",
                }
            )
            continue
        paths_out.append(
            {
                "idx": i,
                "name": (p or {}).get("name"),
                **eval_cond(conn, d, c, as_of, since=written_at),
            }
        )
    sw_out: list[dict[str, Any]] = []
    for i, s in enumerate(body.get("switch_if") or []):
        c, fail = compile_cond(s or {}, f"switch_if[{i}]")
        if fail or c is None:
            sw_out.append({"idx": i, "result": "unknown", "why": f"条件编不成:{fail}"})
            continue
        sw_out.append(
            {
                "idx": i,
                **eval_cond(conn, d, c, as_of, since=written_at),
                "then": (s or {}).get("then"),
            }
        )
    hit = exclusive_paths(paths_out)
    return {
        "data_date": d.isoformat(),
        "settled_as_of": _cn(as_of).isoformat(timespec="seconds"),
        "written_at": None if written_at is None else _cn(written_at).isoformat(timespec="seconds"),
        "hit": hit,
        "paths": paths_out,
        "switch": sw_out,
    }


def _env_row(conn: Any, d: date) -> dict[str, Any] | None:
    """打法表**结算**用的那一天市场事实(赚钱 / 亏钱信号数 · 昨停溢价)⇒ 环境档机器锚的**最新重算版**(B 类读口).

    🔴 全盘复盘 12-03 路 C 评审建议 5:结算是拿市场事实量「昨晚那张表对不对」,与周会昨停溢价 · 情绪五相当日亏钱同属 B;
    原读本表(0357 起 = 当时服务版 · 服务日 08:30 起冻结)⇒ 每晚「结今天与上一交易日」时上一交易日那行已冻结,补数后的重算
    永远进不了结算。引用读数核对(`env_gear_daily.<列>` · 按 `for_trade_date` 读那一处)核的是那一天**服务**的锚 ⇒ 仍是 A,不走这里。"""
    from src.db.env_gear_store import recomputed_latest

    return recomputed_latest(conn, d)


Outcome = tuple[str | None, str, dict[str, Any]]


def _trend_outcome(conn: Any, d: date) -> Outcome:
    env = _env_row(conn, d)
    if env is None or env.get("win_n") is None or env.get("loss_n") is None:
        return None, f"{d} 的环境档机器锚没有(env_gear_daily as_of_date={d})", {}
    net = int(env["win_n"]) - int(env["loss_n"])
    g = (
        "good"
        if net >= TREND_NET_SIGNAL_MIN
        else "bad"
        if net <= -TREND_NET_SIGNAL_MIN
        else "mixed"
    )
    return (
        g,
        f"赚钱信号 {env['win_n']} − 亏钱信号 {env['loss_n']} = {net}",
        {"win_n": env["win_n"], "loss_n": env["loss_n"]},
    )


def _contra_outcome(conn: Any, d: date) -> Outcome:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT trade_date, low, close FROM benchmark_quotes WHERE code = %s AND trade_date <= %s "
            "ORDER BY trade_date DESC LIMIT 2",
            (CONTRA_INDEX_CODE, d),
        )
        bars = [dict(r) for r in cur.fetchall()]
    if (
        len(bars) < 2
        or bars[0]["trade_date"] != d
        or not bars[1].get("close")
        or bars[0].get("low") is None
    ):
        return None, f"{CONTRA_INDEX_CODE} 当天日线或昨收缺", {}
    pc = float(bars[1]["close"])
    low, close = float(bars[0]["low"]), float(bars[0]["close"])
    dip = (low / pc - 1) * 100
    reb = (close - low) / pc * 100
    if dip > -CONTRA_DIP_MIN_PCT:
        g = "mixed"
    elif reb >= CONTRA_REBOUND_GOOD_PCT:
        g = "good"
    elif reb < CONTRA_REBOUND_BAD_PCT:
        g = "bad"
    else:
        g = "mixed"
    return (
        g,
        f"中证1000 盘中较昨收 {dip:+.2f}% · 自低点收回 {reb:.2f} 个点",
        {"dip_pct": round(dip, 3), "rebound_pp": round(reb, 3)},
    )


def _event_outcome(conn: Any, d: date) -> Outcome:
    pd_ = _data_date(d)
    if pd_ is None:
        return None, "交易日历读不到上一交易日", {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT DISTINCT h.code, q.open, q.close FROM hard_facts h "
            "JOIN daily_quotes q ON q.code = h.code AND q.trade_date = %s "
            "WHERE h.polarity = 'positive' AND h.fact_kind = ANY(%s) AND h.announced_at > %s AND h.announced_at <= %s",
            (
                d,
                list(EVENT_FACT_KINDS),
                datetime.combine(pd_, time(15, 0), tzinfo=_CN_TZ),
                datetime.combine(d, time(9, 25), tzinfo=_CN_TZ),
            ),
        )
        ev = [dict(r) for r in cur.fetchall() if r.get("open") and r.get("close")]
    if not ev:
        return None, "昨收到今天竞价之间没有正面硬催化的票(没有样本 ⇒ 判不出)", {"n": 0}
    rets = [(float(r["close"]) / float(r["open"]) - 1) * 100 for r in ev]
    m = statistics.mean(rets)
    g = "good" if m >= EVENT_GOOD_PCT else "bad" if m <= -EVENT_GOOD_PCT else "mixed"
    return (
        g,
        f"正面硬催化 {len(ev)} 只 · 开盘到收盘平均 {m:+.2f}%",
        {"n": len(ev), "mean_pct": round(m, 3), "codes": [r["code"] for r in ev][:20]},
    )


_OPEN_RIGHT = {"on": "good", "half": "mixed", "off": "bad"}
_BOOK_METHOD = {
    "trend": f"环境档赚钱信号 − 亏钱信号(≥{TREND_NET_SIGNAL_MIN} good · ≤−{TREND_NET_SIGNAL_MIN} bad · 其间 mixed)· on↔good half↔mixed off↔bad",
    "contra": (
        f"中证1000 盘中跌过 {CONTRA_DIP_MIN_PCT}% 且自低点收回 ≥{CONTRA_REBOUND_GOOD_PCT} 个点 = good · "
        f"收回 <{CONTRA_REBOUND_BAD_PCT} = bad · 其余 mixed · on↔good half↔mixed off↔bad"
    ),
    "event": f"昨收后公开的正面硬催化票开盘到收盘平均 ≥{EVENT_GOOD_PCT}% = good · ≤−{EVENT_GOOD_PCT}% = bad · on↔good half↔mixed off↔bad",
}


def _mcap_band(text: str) -> tuple[float | None, float | None] | None:
    t = str(text or "").replace(" ", "")
    m = re.search(r"(\d+(?:\.\d+)?)[-~—至到](\d+(?:\.\d+)?)亿", t)
    if m:
        return float(m.group(1)), float(m.group(2))
    m = re.search(r"[<＜≤](\d+(?:\.\d+)?)亿|(\d+(?:\.\d+)?)亿(?:以下|以内)", t)
    if m:
        return None, float(m.group(1) or m.group(2))
    m = re.search(r"[>＞≥](\d+(?:\.\d+)?)亿|(\d+(?:\.\d+)?)亿以上", t)
    if m:
        return float(m.group(1) or m.group(2)), None
    return None


def _limit_pool_mv_median_yi(conn: Any, d: date) -> float | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT total_mv FROM limit_list_daily WHERE trade_date = %s AND limit_status = 'U' AND total_mv IS NOT NULL",
            (d,),
        )
        mv = [float(r["total_mv"]) / 1e8 for r in cur.fetchall()]
    return statistics.median(mv) if mv else None


def _form_ret(conn: Any, d: date, col: str) -> tuple[int, float | None]:
    """成员表里当天第一次出这一格形态的那一拍买入 ⇒ 到收盘那一拍的平均收益(%)· (样本数, 平均)."""
    if not re.fullmatch(r"form_[a-z_]+", col):
        return 0, None
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "WITH f AS (SELECT DISTINCT ON (code) code, pct_change FROM line_member_tick "  # noqa: S608 · 列名来自闭集
            f"WHERE trade_date = %s AND {col} = 'yes' AND pct_change IS NOT NULL ORDER BY code, tick_ts), "
            "c AS (SELECT DISTINCT ON (code) code, pct_change FROM line_member_tick WHERE trade_date = %s "
            "AND pct_change IS NOT NULL ORDER BY code, tick_ts DESC) "
            "SELECT f.pct_change AS p0, c.pct_change AS p1 FROM f JOIN c USING (code)",
            (d, d),
        )
        rs = [
            ((1 + float(r["p1"]) / 100) / (1 + float(r["p0"]) / 100) - 1) * 100
            for r in cur.fetchall()
        ]
    return len(rs), (statistics.mean(rs) if rs else None)


def _moment_rets(conn: Any, d: date) -> dict[str, float] | None:
    """宽基 ETF 1 分钟线代理:四个时刻买入到收盘的收益(%)· 线不全 ⇒ None."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT bar_time, open, close FROM intraday_bars_daily WHERE code = %s AND trade_date = %s "
            "AND granularity = '1min' ORDER BY bar_time",
            (MOMENT_PROXY_CODE, d),
        )
        bars = [dict(r) for r in cur.fetchall() if r.get("close") is not None]
    if len(bars) < MOMENT_MIN_BARS:
        return None

    def _t(b: Mapping[str, Any]) -> time:
        bt = b["bar_time"]
        return _cn(bt).time() if isinstance(bt, datetime) else bt  # type: ignore[no-any-return]

    def at(t: time) -> float | None:
        c = [float(b["close"]) for b in bars if _t(b) <= t]
        return c[-1] if c else None

    close = float(bars[-1]["close"])
    pull = [x for x in (at(t) for t in MOMENT_PULLBACK_AT) if x is not None]
    px: dict[str, float | None] = {
        "auction": float(bars[0].get("open") or bars[0]["close"]),
        "open_30m": at(MOMENT_OPEN30_AT),
        "pullback": statistics.mean(pull) if pull else None,
        "tail": at(MOMENT_TAIL_AT),
    }
    if any(v is None or v == 0 for v in px.values()):
        return None
    return {k: round((close / float(v) - 1) * 100, 4) for k, v in px.items() if v}


def _next_premium(conn: Any, d: date) -> tuple[float | None, str | None]:
    """次一交易日的昨停溢价(env_gear_daily 那一天的 readings)· 还没有 ⇒ (None, 次一交易日)."""
    from src.mcp_shared.trading_session import is_trading_day

    nd = d + timedelta(days=1)
    for _ in range(15):
        if is_trading_day(nd):
            break
        nd += timedelta(days=1)
    env = _env_row(conn, nd)
    if env is None:
        return None, str(nd)
    v = (env.get("readings") or {}).get("昨停溢价")
    return (float(v) if v is not None else None), str(nd)


def _verdict_book(rid: str, v: Any, outcomes: Mapping[str, Outcome]) -> dict[str, Any]:
    book = rid.split(".", 1)[1]
    g, why, basis = outcomes.get(book, (None, "判不出", {}))
    op = (v or {}).get("open")
    rec: dict[str, Any] = {"basis": basis, "method": _BOOK_METHOD[book]}
    if g is None:
        rec.update(verdict="unknown", why=why)
    else:
        rec.update(
            verdict="right" if _OPEN_RIGHT.get(str(op)) == g else "wrong",
            why=f"写 {op} · 当天 {g}:{why}",
        )
    return rec


def _verdict_stock_type(conn: Any, d: date, v: Any, cache: dict[str, Any]) -> dict[str, Any]:
    band = _mcap_band(str((v or {}).get("mcap_band") or ""))
    if "mv" not in cache:
        cache["mv"] = _limit_pool_mv_median_yi(conn, d)
    mv = cache["mv"]
    rec: dict[str, Any] = {
        "method": "当天涨停池总市值中位数落在写的市值段里 = 对(谁在推 · 位置两格机器判不了)",
        "basis": {},
    }
    if band is None:
        rec.update(verdict="unknown", why="市值段写法认不出(要写「a-b亿」/「<a亿」/「>b亿」)")
    elif mv is None:
        rec.update(verdict="unknown", why="当天涨停池没有市值")
    else:
        lo, hi = band
        ok = (lo is None or mv >= lo) and (hi is None or mv <= hi)
        rec.update(
            verdict="right" if ok else "wrong",
            why=f"涨停池总市值中位 {mv:.1f} 亿 · 写的是 {(v or {}).get('mcap_band')}",
            basis={"median_mv_yi": round(mv, 2)},
        )
    return rec


def _verdict_entry(conn: Any, d: date, kind: str, v: Any) -> dict[str, Any]:
    ec = str((v or {}).get("entry_class") or "")
    col = ENTRY_FORM_COLS.get(ec)
    rec: dict[str, Any] = {
        "method": "成员表当天第一次出这一格形态的那一拍买入到收盘平均收益:优先 >0 = 对 · 回避 ≤0 = 对",
        "basis": {},
    }
    if col is None:
        rec.update(
            verdict="unknown",
            why=f"入场类别 {ec} 没有对应的机器形态读数(只认 {sorted(ENTRY_FORM_COLS)})",
        )
        return rec
    n_, m_ = _form_ret(conn, d, col)
    if m_ is None:
        rec.update(verdict="unknown", why=f"当天成员表没有出过 {col} 的票(没有样本)")
        return rec
    good = m_ > 0
    right = good if kind == "entry_prefer" else not good
    rec.update(
        verdict="right" if right else "wrong",
        why=f"{col} {n_} 只 · 到收盘平均 {m_:+.2f}%",
        basis={"n": n_, "mean_pct": round(m_, 3)},
    )
    return rec


def _verdict_moment(conn: Any, d: date, v: Any, cache: dict[str, Any]) -> dict[str, Any]:
    if "moments" not in cache:
        cache["moments"] = _moment_rets(conn, d)
    mr = cache["moments"]
    mo = str((v or {}).get("moment") or "")
    rec: dict[str, Any] = {
        "method": f"{MOMENT_PROXY_CODE} 1 分钟线代理:竞价(开盘价)· 开盘半小时(10:00)· 回踩(10:30 / 11:00 / 13:30 / 14:00 均价)· "
        "尾盘(14:50)四刻买到收盘的收益 · 写的那一刻 ≥ 四刻中位 = 对",
        "basis": {},
    }
    if not mr or mo not in mr:
        rec.update(verdict="unknown", why=f"{MOMENT_PROXY_CODE} 当天 1 分钟线不全")
        return rec
    med = statistics.median(mr.values())
    rec.update(
        verdict="right" if mr[mo] >= med else "wrong",
        why=f"写 {MOMENTS.get(mo, mo)} · 到收盘 {mr[mo]:+.2f}%(四刻中位 {med:+.2f}%)",
        basis=mr,
    )
    return rec


def _verdict_hold(conn: Any, d: date, v: Any) -> dict[str, Any]:
    prem, nd = _next_premium(conn, d)
    sy = str((v or {}).get("style") or "")
    rec: dict[str, Any] = {
        "method": "次一交易日的昨停溢价:可持有 >0 = 对 · 一日游 ≤0 = 对",
        "basis": {},
    }
    if prem is None:
        rec.update(
            verdict="unknown", why=f"次一交易日 {nd} 的昨停溢价还没有(开盘后才有 · 次晚再结)"
        )
        return rec
    right = prem > 0 if sy == "holdable" else prem <= 0
    rec.update(
        verdict="right" if right else "wrong",
        why=f"写 {HOLD_STYLES.get(sy, sy)} · {nd} 昨停溢价 {prem:+.2f}%",
        basis={"next_day": nd, "premium_pct": prem},
    )
    return rec


def _verdict_path(rid: str, settle: Mapping[str, Any]) -> dict[str, Any]:
    idx = int(rid[rid.index("[") + 1 : -1])
    p: Mapping[str, Any] = next((x for x in settle.get("paths") or [] if x.get("idx") == idx), {})
    res = p.get("result")
    rec: dict[str, Any] = {
        "method": "路径预案 confirm_if 在这版写入之后、by 及之前成立 = 对 · 不成立 = 错 · 几支互斥至多一支成立(先成立的那支)· "
        "判不出写缺什么",
        "basis": {
            k: p.get(k)
            for k in (
                "tick",
                "value",
                "first_met_at",
                "obj",
                "by",
                "since",
                "preempted_by",
                "met_tick_ignored",
            )
            if p.get(k) is not None
        },
    }
    if res == "met":
        rec.update(
            verdict="right", why=f"成立 @{str(p.get('tick') or p.get('first_met_at') or '')[11:16]}"
        )
    elif res == "not_met":
        rec.update(verdict="wrong", why=p.get("why") or "到 by 没成立")
    else:
        rec.update(verdict="unknown", why=p.get("why") or "判不出")
    return rec


def _verdict_switch(rid: str, settle: Mapping[str, Any]) -> dict[str, Any]:
    idx = int(rid[rid.index("[") + 1 : -1])
    s: Mapping[str, Any] = next((x for x in settle.get("switch") or [] if x.get("idx") == idx), {})
    res = s.get("result")
    return {
        "verdict": "not_scored",
        "method": "换表条件只记出没出现(不是预判)",
        "why": "当天" + ("出现了" if res == "met" else "没出现" if res == "not_met" else "判不出"),
        "basis": {k: s.get(k) for k in ("result", "tick", "value", "why") if s.get(k) is not None},
    }


def row_verdicts(
    conn: Any, d: date, body: Mapping[str, Any], settle: Mapping[str, Any], cache: dict[str, Any]
) -> list[dict[str, Any]]:
    """一版的每一行 ⇒ 逐行对错(判法常量见模块头 · 只作读数)."""
    if "books" not in cache:
        cache["books"] = {
            "trend": _trend_outcome(conn, d),
            "contra": _contra_outcome(conn, d),
            "event": _event_outcome(conn, d),
        }
    out: list[dict[str, Any]] = []
    for rid, (kind, v) in rows_of(body).items():
        if kind in ("market", "pool"):
            rec: dict[str, Any] = {
                "verdict": "not_scored",
                "method": "不是预判(读数 · 对象)",
                "why": "这一行是读数或候选对象,不记对错",
                "basis": {},
            }
        elif kind == "book":
            rec = _verdict_book(rid, v, cache["books"])
        elif kind == "stock_type":
            rec = _verdict_stock_type(conn, d, v, cache)
        elif kind in ("entry_prefer", "entry_avoid"):
            rec = _verdict_entry(conn, d, kind, v)
        elif kind == "when_to_buy":
            rec = _verdict_moment(conn, d, v, cache)
        elif kind == "hold_style":
            rec = _verdict_hold(conn, d, v)
        elif kind == "path":
            rec = _verdict_path(rid, settle)
        else:
            rec = _verdict_switch(rid, settle)
        out.append({"row_id": rid, "row_kind": kind, "claim": v, **rec})
    return out


def _j(x: Any) -> Jsonb:
    return Jsonb(json.loads(json.dumps(x, ensure_ascii=False, default=str)))


# rule:playbook.path_plan
# rule:playbook.table
def settle_day(conn: Any, plan_date: date, as_of: datetime) -> dict[str, Any]:
    """夜里对账(D2 + 补 4):这一天各版的路径预案与换表条件逐条判 + 每一行的对错 ⇒ 写回 · 不提交 ⇒ `{plan_date, versions, rows, hits}`.

    只出读数:不据它改任何闸、任何档位。持有风格那一行要次一交易日的昨停溢价 ⇒ 当晚判不出、次晚重结(作业每晚结今天与上一交易日)。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT version, body, written_at FROM playbook_versions WHERE plan_date = %s ORDER BY version",
            (plan_date,),
        )
        vs = [dict(r) for r in cur.fetchall()]
    cache: dict[str, Any] = {}
    n_rows = 0
    hits: dict[int, Any] = {}
    for v in vs:
        body = v["body"] or {}
        # 🔴 12-03 B-14(#1393):只从这一版写入之后起算(盘中改的版本 · 写表前已成立的事实不算命中)
        st = _settle_paths(conn, plan_date, body, as_of, written_at=v.get("written_at"))
        hits[int(v["version"])] = st.get("hit")
        conn.execute(
            "UPDATE playbook_versions SET settlement = %s, settled_at = %s WHERE plan_date = %s AND version = %s",
            (_j(st), as_of, plan_date, v["version"]),
        )
        for r in row_verdicts(conn, plan_date, body, st, cache):
            conn.execute(
                "INSERT INTO playbook_row_settlement (plan_date, version, row_id, row_kind, claim, verdict, why, basis, method, "
                "settled_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (plan_date, version, row_id) DO UPDATE SET "
                "row_kind = EXCLUDED.row_kind, claim = EXCLUDED.claim, verdict = EXCLUDED.verdict, why = EXCLUDED.why, "
                "basis = EXCLUDED.basis, method = EXCLUDED.method, settled_at = EXCLUDED.settled_at",
                (
                    plan_date,
                    v["version"],
                    r["row_id"],
                    r["row_kind"],
                    _j(r["claim"]),
                    r["verdict"],
                    r.get("why"),
                    _j(r.get("basis") or {}),
                    r.get("method") or "",
                    as_of,
                ),
            )
            n_rows += 1
    return {"plan_date": plan_date.isoformat(), "versions": len(vs), "rows": n_rows, "hits": hits}


def settled_paths(conn: Any, d_from: date, d_to: date) -> list[dict[str, Any]]:
    """给记分卡(包 E2)的读函数:区间内每一版的路径预案对账 ⇒
    `[{plan_date, version, written_by, hit, paths:[{idx, name, result, tick?, why?}], switch:[{idx, result, tick?, why?}]}]`."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT plan_date, version, written_by, settlement FROM playbook_versions WHERE plan_date BETWEEN %s AND %s "
            "AND settlement IS NOT NULL ORDER BY plan_date, version",
            (d_from, d_to),
        )
        rows = [dict(r) for r in cur.fetchall()]
    return [
        {
            "plan_date": str(r["plan_date"]),
            "version": int(r["version"]),
            "written_by": r["written_by"],
            "hit": (r["settlement"] or {}).get("hit"),
            "paths": (r["settlement"] or {}).get("paths") or [],
            "switch": (r["settlement"] or {}).get("switch") or [],
        }
        for r in rows
    ]


def row_settlements(conn: Any, d_from: date, d_to: date) -> list[dict[str, Any]]:
    """给记分卡(包 E2)的读函数:区间内逐行对错 ⇒ `[{plan_date, version, row_id, row_kind, claim, verdict, why, basis, method}]`."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT plan_date, version, row_id, row_kind, claim, verdict, why, basis, method FROM playbook_row_settlement "
            "WHERE plan_date BETWEEN %s AND %s ORDER BY plan_date, version, row_id",
            (d_from, d_to),
        )
        return [{**dict(r), "plan_date": str(r["plan_date"])} for r in cur.fetchall()]


__all__ = [
    "BOOKS",
    "BOOK_OPEN",
    "CONTRA_DIP_MIN_PCT",
    "CONTRA_REBOUND_BAD_PCT",
    "CONTRA_REBOUND_GOOD_PCT",
    "ENTRY_FORM_COLS",
    "EVENT_GOOD_PCT",
    "HOLD_STYLES",
    "RETIRED_FIELDS",
    "MACHINE_FIELDS",
    "MOMENTS",
    "MOMENT_PROXY_CODE",
    "NIGHT_WRITERS",
    "PATHS_MAX",
    "PLAYBOOK_FIELDS",
    "POOL_KINDS",
    "REVISE_BASES",
    "REVISE_WRITERS",
    "ROW_VERDICTS",
    "SENTENCE_MIN_CHARS",
    "TOP_READINGS_N",
    "TREND_NET_SIGNAL_MIN",
    "VERSION_KINDS",
    "PlaybookError",
    "apply_change",
    "changed_rows",
    "check_reading",
    "compile_cond",
    "current",
    "eval_cond",
    "exclusive_paths",
    "merge_pool_item",
    "near_keys",
    "normalize",
    "obj_rows",
    "pool_item_problem",
    "pool_objects",
    "revise",
    "row_ids",
    "row_settlements",
    "row_verdicts",
    "rows_of",
    "same_rows",
    "scorecard",
    "settle_day",
    "settled_paths",
    "snapshot_block",
    "unknown_key_msg",
    "validate_shape",
    "versions",
    "write_night",
]
