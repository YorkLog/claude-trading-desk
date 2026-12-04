"""死线不落跌停价(2026-11-16 R5 · 台账 #1222 ① ·用户拍板 · 0-LLM 写口机械核)

## 治的病

庭日 11-12 的清单票(清单已随 DEC-338 退役)002172:剧本死线「跌破 5.99 放弃」与竞价死线 `auction.miss_px=5.99` 正好等于 11-13 的跌停价
(6.66 × 0.9 = 5.994 → 5.99)⇒「跌破 5.99」在价格上不可能触发 —— 11-13 两次触跌停,执行官都只能判「触及未跌破」。
这是现有「死证伪拒收」(下单夜已成立的证伪不收 · `plan_falsifier.check_falsifier_liveness`)的另一半:
**服务日根本不可能触发的线也不收**。

## 判法(一句)

线的触发条件是「价 < L」(跌破 / 破 / 低于 / 收盘 <)⇒ 服务日价最低只到跌停价 `LD` ⇒ `L ≤ LD` 时那一天不可能成立。
`LD` = 服务日前最近一个收盘 × (1 − 板幅) 四舍五入到分(交易所计价口径 · 板幅单一真相 `board_rules.limit_pct`:
主板 10% · 创业板 / 科创板 20% · 北交所 30% · 主板风险警示股按生效日期分段 · 新股无涨跌幅日 ⇒ 不核)。

## 判法:持仓与卖出侧碰不到的价线只提示、照收(`plan.dead_line_above_limit_down`)

| 写口 | 线 | 处置 | 为什么 |
|---|---|---|---|
| `record_battle_plan` 持仓剧本 `holdings_scripts[]` | `stop` · `sell_plan[]` 里的跌破价 | 只提示(回执 `limit_down_hints` · `battle_plan.dead_line_floor_errs`) | 持仓的线是多日线 / 分层线(深的那层是兜底),跌停那天本来也卖不出;拒收会逼庭把止损收到一个板幅以内 |
| `record_trade_plan` 卖出侧预案 `falsifier` | `kind='price' ∧ op='close_below'` 的 `value` | 只提示(`trade_plan_tools.falsifier_limit_down_errs` 拒收文案恒空) | 同上 |
| `upsert_holding_thesis` / `update_holding_kill_condition` | 价格型向下 kill 阈值 | 只提示(回执 `limit_down_hints`) | 同上(例 XXXXXX 两层「收盘 < N 证伪 · < N 全清」) |

🪦 买入那一半(清单 / 梯队剧本的竞价死线与 `abandon[]` 跌破价 · 买入预案的 `close_below`)DEC-338 起随夜里买单退场,没有对象;
本模块的 `buy_script_lines` / `dead_line_errs` / `dead_line_partial_hints` 留作原语,模块外已没有调用方。

**读法细则**(独立评审 2026-11-16 六处收口):一句里读出几个价(「开盘 ≤X 或 盘中破 Y」)**全部**碰不到才拒,有一支活着 ⇒ 照收、
那一支进 `limit_down_hints`;前收必须是服务日**上一个交易日**的收盘(那天收盘还没入库 ⇒ 当作读不到、回执写明拿到的是哪天);
新股无涨跌幅窗口按交易日数(`board_rules.new_listing_window`);数字后跟「次 / 根 / 板 / 手 / 笔」等量词不当价;
补认裸「收 <」「竞价(低)开 <」「盘中成交 <」「且 / 或 <」「跌回 X 下」(「未跌回」不读)。

## 不核

- **买入剧本自己的 `stop`**(清单 / 梯队 / 冒头预案 / 买入预案的止损腿 · 这几样已随 DEC-338 退役):T+1 —— 服务日买进当天卖不了,止损第一天能触发是服务日次日,
  它的跌停价夜里算不出;且止损下限(`stop.floor_atr` · 2×ATR20)在落腿 / 买入指令处会把波动大的主板票止损改写到一个板幅之外,
  核它 = 与 A 类底线互斥。
- **观察 / 否的价格证伪**(`verdict_falsifier` price):按扣中证1000 的超额判(DEC-330 A8),本票跌停价约束不了超额。

读不到最近收盘 / 板别认不出 / 新股窗口 ⇒ 不拦,回执印一句未核(拒收的举证责任在「明确碰不到」,不在「查不到」)。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from psycopg.rows import dict_row

from src.core import board_rules
from src.core.logging import get_logger
from src.core.quick_check import derive_limit_prices

logger = get_logger("db")

__all__ = [
    "ServingFloor",
    "break_clause_prices",
    "dead_line_hints",
    "expected_prev_day",
    "holding_script_lines",
    "kill_floor_hints",
    "load_serving_floors",
    "serving_limit_down",
    "unchecked_note",
]


@dataclass(frozen=True)
class ServingFloor:
    """一只票在服务日的跌停价事实(读取归 IO · 判断归 `dead_line_errs`)."""

    code: str
    serving_day: date
    prev_day: date
    prev_close: float
    limit_down: float


# rule:plan.dead_line_above_limit_down
def serving_limit_down(
    code: str,
    prev_close: float | None,
    *,
    name: str | None = None,
    serving_day: date | None = None,
    list_date: date | None = None,
) -> float | None:
    """服务日跌停价(纯函数)· 板幅取 `board_rules`(经 `quick_check.derive_limit_prices` · 四舍五入到分)·
    认不出板 / 新股无涨跌幅 / 昨收缺 ⇒ None(不核)."""
    lp = derive_limit_prices(code, prev_close, name, on=serving_day, list_date=list_date)
    return None if lp is None else lp[1]


#: 一日线的一条:(哪一格, 价, 含等号, 是不是从条款文字里读出来的)
#:   含等号(「≤ X」「收盘 ≤ X」)= 价恰好等于跌停价时**能**成立 ⇒ 只有 X < 跌停价才算碰不到;
#:   不含(「跌破 X」「< X」)= 价恰好等于跌停价也不成立 ⇒ X ≤ 跌停价就碰不到(11-13 5.99 = 跌停价即此)
#:   同一句读出几个价(「开盘 ≤X 或 盘中破 Y」)= 同一个「哪一格」⇒ 按句判:几支**全部**碰不到才算这句死(评审 2026-11-16 ①)
Line = tuple[str, float, bool, bool]

#: 数字后面跟这些 ⇒ 不是价(百分比 / 家数 / 天数 / 次数 / 根数 / 板数 / 手数 / 笔数 / 金额 / 倍数 · 评审 2026-11-16 ④「破 5 次」)
_QTY = r"[%％日天个家只成倍档周月年亿万次根板手笔]"
#: 「跌破型」价格句:跌破 / 跌穿 / 击穿 / 破(不含 突破 / 不破 / 未破 / 破板)/ 价主语(现价 · 价 · 收盘 · 收 · 竞价 · 竞价(低)开 · 开盘 ·
#:   盘中 · 盘中成交 · 最低 · 且 / 或)后的 低于 · < · ≤ —— 后面跟一个**价**(「< 2 家」「−3%」「破 5 日线」「< 0.5 亿」「破 10-12 低」「破 5 次」都不是价)
_PRICE_TAIL = (
    r"\s*(?:¥|￥)?\s*(?P<px>\d+(?:\.\d+)?)(?![\d.])"
    rf"(?!\s*(?:{_QTY}|分钟|交易日|ATR|MA|R\b))(?![-/:：~～]\d)"
)
_BREAK_WORD = r"(?<![不未没突])(?:跌破|跌穿|击穿|破位?)(?!板)"
#: 单独的「价 / 价格」只在句首或连接词之后才算本票的价(「10:00 价 <593.6」「且价格 < 254.33」);
#:   「转让价 <13.16」「回购价」「发行价」不是盘面价(10-28 梯队 001219 真句)。
#:   裸「收 <」(10-28 002820「收 <10.19」)· 「竞价(低)开 <」· 「盘中成交 <」· 「且 / 或 <」= 评审 2026-11-16 ⑤ 从库里扫出的真句形态
_SUBJECT = (
    r"(?:现价|(?<![^\s且或时前后:：,，;；(（·])价格?|收盘价?|收于|收|竞价低?开|竞价价?|开盘价?"
    r"|盘中成交价?|盘中价?|最低价?|股价|且|或)"
)
_OPS_STRICT = r"<|＜|低于|跌到|跌至"
_OPS_INCL = r"≤|<=|＜="
_BREAK_RE = re.compile(
    rf"(?:{_BREAK_WORD}|{_SUBJECT}\s*(?:(?P<incl>{_OPS_INCL})|(?:{_OPS_STRICT})))" + _PRICE_TAIL
)
_FALL_BACK_RE = re.compile(
    r"(?<![不未没])跌回" + _PRICE_TAIL + r"(?=\s*(?:[(（][^)）]{0,40}[)）])?\s*(?:以)?下)"
)
#: 条款里出现别的股票代码(「002889 盘中破 14.55 ⇒ 放弃」写的是另一只票的价)⇒ 这一句的价不归本票,不核
_OTHER_CODE_RE = re.compile(r"(?<![\d.])(\d{6})(?![\d])")
#: 从文字里读出来的价离本票最近收盘低于这个比例 ⇒ 多半不是本票的价(另一只票 / 别的量)⇒ 不核(结构化字段不受此限)
PARSED_PRICE_FLOOR_RATIO = 0.5
#: 竞价死线那一格的名字(拒收文案按它补一句 `miss_ref` 同步 · 评审 2026-11-16 ②)
MISS_PX_WHERE = "auction.miss_px(竞价死线)"


# rule:plan.dead_line_above_limit_down
def break_clause_prices(text: Any, *, own_code: str | None = None) -> list[tuple[float, bool]]:
    """一句条款里「跌破型」的价 → [(价, 含等号)](纯函数 · 只认价 · 按句中出现的先后 · 读不出 ⇒ []).

    句子里出现**别的**六位股票代码(不是 `own_code`)⇒ 整句不核(价是那只票的 · 例 003021 剧本里「002889 盘中跌破 14.55」)。
    """
    s = str(text or "")
    if any(m.group(1) != str(own_code or "") for m in _OTHER_CODE_RE.finditer(s)):
        return []
    hits: list[tuple[int, float, bool]] = []
    for rx, has_incl in ((_BREAK_RE, True), (_FALL_BACK_RE, False)):
        for m in rx.finditer(s):
            try:
                v = float(m.group("px"))
            except (TypeError, ValueError):
                continue
            if v > 0:
                hits.append((m.start("px"), v, bool(has_incl and m.group("incl"))))
    return [(v, incl) for _pos, v, incl in sorted(hits)]


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x and x > 0 else None


def _clause_lines(key: str, clauses: Any, own_code: str | None) -> list[Line]:
    out: list[Line] = []
    for i, c in enumerate(clauses if isinstance(clauses, list) else []):
        for px, incl in break_clause_prices(c, own_code=own_code):
            out.append((f"{key}[{i}]「{str(c)[:30]}」", px, incl, True))
    return out


# rule:plan.dead_line_above_limit_down
def holding_script_lines(sc: Any, *, own_code: str | None = None) -> list[Line]:
    """持仓剧本(`holdings_scripts[]` · 明日剧本)的一日线:`stop`(跌破即走 · 不含等号)+ `sell_plan[]` 里的跌破价(纯函数)."""
    if not isinstance(sc, dict):
        return []
    out: list[Line] = []
    st = _f(sc.get("stop"))
    if st is not None:
        out.append(("stop(持仓止损)", st, False, False))
    return out + _clause_lines(
        "sell_plan", sc.get("sell_plan"), own_code or str(sc.get("code") or "") or None
    )


def _judge(
    lines: list[Line], floor: ServingFloor
) -> list[tuple[str, list[tuple[float, bool]], bool]]:
    """按「哪一格」(一句一格)分组判(纯函数 · 拒收与提示同一把尺)→ [(哪一格, 碰不到的那几支 (价, 含等号), 整句都碰不到)].

    一支碰不到 = 不含等号 ≤ 跌停价 · 含等号 < 跌停价;文字里读出的价低于最近收盘 × `PARSED_PRICE_FLOOR_RATIO` ⇒ 认不准归属,
    当作「活着」(宁可不拒 · 优先不误拒);整句都碰不到 = 这句读出的每一支都碰不到。只返回至少一支碰不到的格。
    """
    ld = floor.limit_down
    groups: dict[str, list[tuple[float, bool, bool]]] = {}
    for where, px, incl, parsed in lines:
        doubtful = parsed and px < floor.prev_close * PARSED_PRICE_FLOOR_RATIO
        dead = (not doubtful) and ((px < ld - 1e-9) if incl else (px <= ld + 1e-9))
        groups.setdefault(where, []).append((px, incl, dead))
    out: list[tuple[str, list[tuple[float, bool]], bool]] = []
    for where, branches in groups.items():
        dead_b = [(px, incl) for px, incl, dead in branches if dead]
        if dead_b:
            out.append((where, dead_b, len(dead_b) == len(branches)))
    return out


# rule:plan.dead_line_above_limit_down
def dead_line_hints(label: str, lines: list[Line], floor: ServingFloor | None) -> list[str]:
    """多日线(持仓剧本 `stop` / `sell_plan[]` 跌破价)服务日碰不到 ⇒ 回执提示(纯函数 · **只提示不拒** · 主会话 2026-11-16 定):
    持仓的线是多日线 / 分层线(深的那层是兜底),跌停那天本来也卖不出;拒收会逼庭把止损收到一个板幅以内。"""
    if floor is None:
        return []
    return [
        f"{label} · {where} 的价 {' / '.join(f'{px:g}' for px, _ in dead_b)} 在服务日 {floor.serving_day} 碰不到"
        f"(跌停价 {floor.limit_down:g} · {floor.prev_day} 收 {floor.prev_close:g})⇒ 明天不会触发、最早后天 · 多日线照收;"
        "要它明天就能离场就放到跌停价之上"
        for where, dead_b, _whole in _judge(lines, floor)
    ]


#: 读服务日前最近一个收盘(个股 `daily_quotes` · ETF `etf_daily_quotes` · `board_rules.quote_table` 同一判法)+ 简称 / 上市日(ST 与新股窗口)
_SQL_PREV = """
SELECT DISTINCT ON (q.code) q.code, q.trade_date, q.close
  FROM {table} q
 WHERE q.code = ANY(%(codes)s) AND q.trade_date < %(d)s AND q.close IS NOT NULL
 ORDER BY q.code, q.trade_date DESC
"""


def expected_prev_day(serving_day: date) -> date | None:
    """服务日的上一个交易日(交易日历 yaml · `src.calendar.trade_calendar` 同一份)· 日历读不到 ⇒ None(不核新鲜度 · 保持旧行为)."""
    try:
        from src.calendar import trade_calendar as tc

        need = {serving_day.year, serving_day.year - 1} - set(tc._CALENDAR_IN_MEMORY)  # noqa: SLF001 · 只按需补加载
        if need:
            tc.load_calendar_into_memory(sorted(need))
        return tc.prev_trading_day(serving_day)
    except Exception as e:  # noqa: BLE001 · 日历缺 / 未同步 ⇒ 不核新鲜度
        logger.warning(
            f"limit_down_guard · 交易日历读不到(前收新鲜度不核)· {type(e).__name__}: {e!s:.100}"
        )
        return None


# rule:plan.dead_line_above_limit_down
def load_serving_floors(
    conn: Any, codes: list[str], *, serving_day: date, why: dict[str, str] | None = None
) -> dict[str, ServingFloor | None]:
    """这些码在 `serving_day` 的跌停价事实(读库 · 自带保存点:读失败不毒化调用方事务)· 读不到 / 算不出 ⇒ 该码 None.

    🔴 评审 2026-11-16 ③:取到的前收必须是**服务日的上一个交易日**的收盘 —— 那天收盘还没入库时,旧实现会静默拿更早一天的
    收盘算跌停价;现在 ≠ 上一交易日 ⇒ 当作读不到(不拦),`why[码]` 写明拿到的是哪天的数(进回执「未核」)。
    交易日历读不到 ⇒ 不核新鲜度(保持旧行为)。新股无涨跌幅窗口按交易日数(`board_rules.new_listing_window`);
    交易日历读不到而退回自然日近似 ⇒ 也当作读不到(`why` 写明)。
    """
    want = sorted({str(c) for c in codes if c})
    out: dict[str, ServingFloor | None] = dict.fromkeys(want)
    reasons: dict[str, str] = why if why is not None else {}
    if not want:
        return out
    by_table: dict[str, list[str]] = {}
    for c in want:
        by_table.setdefault(board_rules.quote_table(c), []).append(c)
    prev: dict[str, tuple[date, float]] = {}
    meta: dict[str, dict[str, Any]] = {}
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            for table, cs in by_table.items():
                cur.execute(_SQL_PREV.format(table=table), {"codes": cs, "d": serving_day})  # noqa: S608 · 表名来自 quote_table 两个字面量
                for r in cur.fetchall():
                    prev[str(r["code"])] = (r["trade_date"], float(r["close"]))
            cur.execute("SELECT code, name, list_date FROM stocks WHERE code = ANY(%s)", (want,))
            for r in cur.fetchall():
                meta[str(r["code"])] = dict(r)
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 全部不核(回执印未核 · 不让写口因数据缺而整笔失败)
        logger.warning(
            f"limit_down_guard · 最近收盘读取失败(本次不核)· {type(e).__name__}: {e!s:.120}"
        )
        for c in want:
            reasons[c] = f"最近收盘读取失败({type(e).__name__})"
        return out
    exp = expected_prev_day(serving_day)
    for c in want:
        p = prev.get(c)
        if p is None:
            reasons[c] = f"服务日 {serving_day} 前没有收盘"
            continue
        if exp is not None and p[0] != exp:
            reasons[c] = f"取到的前收是 {p[0]} 的(服务日上一交易日 {exp} 的收盘还没入库)"
            continue
        m = meta.get(c) or {}
        ld_ = m.get("list_date")
        board = board_rules.board_of(c)
        if ld_ is not None and board is not None:
            _in, basis = board_rules.new_listing_window(board, ld_, serving_day)
            if basis == board_rules.WINDOW_BASIS_FALLBACK:
                reasons[c] = f"新股窗口(上市 {ld_})交易日历读不到 · 按自然日近似"
                continue
        ld = serving_limit_down(c, p[1], name=m.get("name"), serving_day=serving_day, list_date=ld_)
        if ld is None:
            reasons[c] = "板别认不出 / 服务日无涨跌幅(新股窗口)"
            continue
        out[c] = ServingFloor(
            code=c, serving_day=serving_day, prev_day=p[0], prev_close=p[1], limit_down=ld
        )
    return out


def unchecked_note(
    label: str, codes: list[str], serving_day: date, why: dict[str, str] | None = None
) -> str | None:
    """读不到最近收盘 / 算不出跌停价的码 ⇒ 回执一句(纯函数 · 没有 ⇒ None)· `why` 给了 ⇒ 逐码写原因(例「取到的前收是哪天的」)."""
    cs = sorted({c for c in codes if c})
    if not cs:
        return None
    if why:
        detail = " · ".join(f"{c}:{why.get(c) or '读不到'}" for c in cs[:8])
    else:
        detail = (
            f"{' / '.join(cs[:8])}:服务日 {serving_day} 前的收盘读不到 / 板别认不出 / 新股无涨跌幅"
        )
    more = " 等" if len(cs) > 8 else ""
    return f"{label} · 死线不落跌停价核(R5)未核 —— {detail}{more} —— 照收,线在不在跌停价之上请自己核一句"


# rule:plan.dead_line_above_limit_down
def kill_floor_hints(
    code: str, floors: list[tuple[float, str]], floor: ServingFloor | None
) -> list[str]:
    """持仓 kill 条款(价格型 · 向下)≤ 服务日跌停价 ⇒ 回执提示(纯函数 · **只提示不拒**:kill 是多日线 · 见模块 docstring)."""
    if floor is None:
        return []
    return [
        f"{code} kill「{cond[:40]}」阈值 {thr:g} ≤ 服务日 {floor.serving_day} 跌停价 {floor.limit_down:g}"
        f"({floor.prev_day} 收 {floor.prev_close:g})⇒ 明天碰不到(最早后天)· 这是多日线、照收;要它明天就能离场就放到跌停价之上"
        for thr, cond in floors
        if thr <= floor.limit_down + 1e-9
    ]
