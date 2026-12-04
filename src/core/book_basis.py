"""三本账的引用核对(整体修复包 A · DEC-341 · 规则 `book.three_books` · W0-SPEC §4.0「哪本账」)

每笔买入先答属于哪本账(`basis_readings.book`):`trend` 顺势 · `contra` 逆向 · `event` 事件。逆向与事件必带
`book_basis`(凭什么买):逆向引当下的大跌 / 恐慌读数,事件引一条催化或硬事实记录。机器核的是**引用是不是事实**
(不核跌多少、不核催化够不够强);**核不过不拒单**:`book_effective='trend'`,回执与指令账写明「引用没核过 ⇒ 按顺势账过闸」
(受环境档与亏钱闸管)。核过 ⇒ `book_effective=book`(逆向 / 事件不受环境档 · 开盘锁 · 盘中锁管,程序底线照拦)。

## 核对器表(可插拔 · 键 = `book_basis.kind`)

| kind | 账 | 机器核什么 ⇒ 过 |
|---|---|---|
| `panic_grid` | 逆向 | 今天盘中恐慌格成立(`panic_grid_intraday.panic_grid_today` · 14:40 那一拍的事实行)或上一交易日收盘口径恐慌格成立(`battle_plan.beta_rebound_panic_errs` · 只读调用)|
| `drawdown` | 逆向 | `reading={key, v, as_of}` 的键在 `DRAWDOWN_KEYS` 闭集 ∧ 与那一拍真值相符(`cited_readings.check_one` · 同一把容差)∧ 真值确实是跌(涨跌类 < 0 · 回撤类 > 0)· 只核是事实,不核跌多少 |
| `hard_fact` | 事件 | `ref` = 硬事实表里这只票截至此刻已公开、未过期的一行 **且是推力**:模型裁过正负面(庭 / 哨兵 / 执行官 · 谁最后裁谁算 · 读口 `model_polarity_of` · 规则 `judge.fact_polarity`)⇒ 只认裁成正面的;没裁 ⇒ 机器初判(`EVENT_PUSH_FACT_KINDS` 里的类 ∧ 标题规则极性正面)才认 · 交易所异动 / 监管函 / 问询 / 立案 / 风险提示这类默认不认(派工单 D 补 · 主稿 L257「正面硬事实」· L294)|
| `research_leg` | 事件 | `ref` = `trigger_ledger` 里这只票的研究观察腿(`armed_by='ignition_watch_materialize'`)今天已到价 |
| `line_control` | 事件 | `evidence=[≥ LINE_CONTROL_MIN_EVIDENCE 条 {key, v, as_of}]` 逐条与真值相符 |
| `catalyst` · `user_hint` | 事件 | 包 D:今天一条进候选池 / 点名盯盘的落对象 · 今天一条用户提示(见各自模块)|

新核对器:`register_checker(kind, fn)`(`fn(conn, *, code, basis, ctx) -> (ok, why, detail)`)· 没注册的 kind 一律核不过。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

_CN = timezone(timedelta(hours=8))

#: 三本账(与迁移 0345 `ck_desk_directives_book` 同一份 · 用例钉)
BOOK_TREND = "trend"
BOOK_CONTRA = "contra"
BOOK_EVENT = "event"
BOOKS: tuple[str, ...] = (BOOK_TREND, BOOK_CONTRA, BOOK_EVENT)
BOOK_CN: dict[str, str] = {BOOK_TREND: "顺势账", BOOK_CONTRA: "逆向账", BOOK_EVENT: "事件账"}
#: 逆向账依据的 kind(W0-SPEC §4.0)
CONTRA_KINDS: tuple[str, ...] = ("panic_grid", "drawdown")
#: 事件账依据的 kind(W0-SPEC §4.0)
EVENT_KINDS: tuple[str, ...] = (
    "hard_fact",
    "catalyst",
    "research_leg",
    "user_hint",
    "line_control",
)
#: `drawdown` 认的「跌」类事实键(读数字典里源在线表 / 成员表、能按拍核的那几个)→ 跌的方向:
#:   `chg` = 涨跌类(真值 < 0 才算跌)· `dd` = 回撤类(真值 > 0 才算跌)
#:   指数级读数现在不在按拍落表的事实表里(核不了)⇒ 不进闭集;要引先登字典并落表
DRAWDOWN_KEYS: dict[str, str] = {
    "stock.pct_change": "chg",
    "stock.dist_prev_close_pct": "chg",
    "stock.drawdown_from_high_pct": "dd",
    "line.member_pct_median": "chg",
}
#: 🔴 DEC-341(主会话补 · 主稿 L258「买入必须引当下的大跌 / 恐慌读数,机器核」)· `drawdown` 不只核「是事实 · 是跌」,还核**量级**:
#:   所引读数要落在**这个键自己**近 `DRAWDOWN_WINDOW_TD` 个交易日分布最差的 `DRAWDOWN_QUANTILE` 以内(涨跌类取下尾 · 回撤类取上尾)·
#:   方法写死、数滚动(B 类 · 判据五件见回执 constants)· 包 B1 的统一滚动门槛模块接上后由它取代 `drawdown_threshold` 的内部实现
#:   否则引一条 −0.3% 的真读数就能让任何买入躲开环境档 · 开盘锁 · 盘中亏钱闸(分档就空了)
DRAWDOWN_QUANTILE = 0.10
DRAWDOWN_WINDOW_TD = 120
#: 日频历史少于这么多根 ⇒ 算不出分布 ⇒ 用键级默认值(`basis='default'`)· 半个窗口(新股 · 停牌久 · 线表历史短)
DRAWDOWN_MIN_SAMPLES = 60
#: 算不出分布时的键级默认门槛(B 类起步值 · 现查 @2026-11-27:个股日涨跌下尾 10% 的量级 ≈ −5% · 日内自高点回撤上尾 ≈ 5% ·
#:   线成员涨幅中位下尾 ≈ −3%;门槛 = 「到这么深才算大跌」)
DRAWDOWN_DEFAULTS: dict[str, float] = {
    "stock.pct_change": -5.0,
    "stock.dist_prev_close_pct": -5.0,
    "stock.drawdown_from_high_pct": 5.0,
    "line.member_pct_median": -3.0,
}
#: 🔴 DEC-341(主会话补 · 主稿 L423 第 2 件):恐慌日宽基「次日补另一半」只在竞价至 10:00 收(上一交易日恐慌格那一支)· 当天 14:40 那一支不受
PANIC_TOPUP_WINDOW: tuple[str, str] = ("09:25", "10:00")
#: `line_control` 至少几条当下读数(规则 `book.event` · 控线腾空间引 ≥2 条读数 · 与改判三规矩同一个数)
LINE_CONTROL_MIN_EVIDENCE = 2
#: 研究观察腿的武装来源(`ignition_watch_materialize` 作业 · 06:30 物化)
RESEARCH_LEG_ARMED_BY = "ignition_watch_materialize"
#: 核不过 ⇒ 回执与指令账那一句(用例钉原文)
DOWNGRADE_NOTE = "引用没核过 ⇒ 按顺势账过闸"


class BookShapeError(ValueError):
    """`book` / `book_basis` 形状不对(拒单 · 点名)."""


@dataclass
class BookCheck:
    """一张买入的哪本账核对结论(进 `price_trace.book` · `book_effective` 落指令账)."""

    book: str
    book_effective: str
    kind: str | None = None
    ok: bool | None = None
    why: str = ""
    detail: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "book": self.book,
            "book_effective": self.book_effective,
            "kind": self.kind,
            "checked": self.ok,
            "why": self.why,
            "detail": self.detail,
        }

    @property
    def downgraded(self) -> bool:
        return self.book != self.book_effective


def _reading_shape(r: Any, where: str) -> list[str]:
    if not isinstance(r, dict):
        return [f"{where} 要一条读数 {{key, v, as_of}}"]
    out: list[str] = []
    if not str(r.get("key") or "").strip():
        out.append(f"{where}.key 缺(读数字典的键)")
    if "v" not in r:
        out.append(f"{where}.v 缺")
    if not str(r.get("as_of") or "").strip():
        out.append(f"{where}.as_of 缺(HH:MM)")
    return out


# rule:book.three_books
def validate_book_shape(rd: dict[str, Any], *, required: bool) -> tuple[str, dict[str, Any] | None]:
    """`basis_readings.book` / `book_basis` 形状核(纯函数)⇒ (book, book_basis | None) · 不对 ⇒ `BookShapeError`.

    `required=True`(五行买入)⇒ `book` 必填;`False`(用户坚持)⇒ 不写缺省 `trend`,写了照核。
    逆向 / 事件必带 `book_basis`;`kind` 与账对得上;逆向 `drawdown` 必带 `reading`;事件除 `line_control` 外必带 `ref`;
    `line_control` 必带 `evidence` ≥ `LINE_CONTROL_MIN_EVIDENCE` 条。"""
    book = rd.get("book")
    if book is None:
        if required:
            raise BookShapeError(
                f"哪本账 basis_readings.book 必填 ∈ {list(BOOKS)}(顺势 / 逆向 / 事件 · 规则 book.three_books)"
            )
        book = BOOK_TREND
    book = str(book).strip()
    if book not in BOOKS:
        raise BookShapeError(f"basis_readings.book ∈ {list(BOOKS)}(收到 {book!r})")
    basis = rd.get("book_basis")
    if book == BOOK_TREND:
        if basis is not None and not isinstance(basis, dict):
            raise BookShapeError("basis_readings.book_basis 须是字典(顺势账可不写)")
        return book, (dict(basis) if isinstance(basis, dict) else None)
    if not isinstance(basis, dict) or not basis:
        need = "当下的大跌 / 恐慌读数" if book == BOOK_CONTRA else "一条催化或硬事实记录"
        kinds = CONTRA_KINDS if book == BOOK_CONTRA else EVENT_KINDS
        raise BookShapeError(
            f"{BOOK_CN[book]}必带 basis_readings.book_basis(引{need} · kind ∈ {list(kinds)})"
        )
    kind = str(basis.get("kind") or "").strip()
    kinds = CONTRA_KINDS if book == BOOK_CONTRA else EVENT_KINDS
    if kind not in kinds:
        raise BookShapeError(f"{BOOK_CN[book]} book_basis.kind ∈ {list(kinds)}(收到 {kind!r})")
    probs: list[str] = []
    if kind == "drawdown":
        probs += _reading_shape(basis.get("reading"), "book_basis.reading")
    elif kind == "panic_grid":
        if basis.get("reading") is not None:
            probs += _reading_shape(basis.get("reading"), "book_basis.reading")
    elif kind == "line_control":
        ev = basis.get("evidence")
        if not isinstance(ev, list) or len(ev) < LINE_CONTROL_MIN_EVIDENCE:
            probs.append(
                f"book_basis.evidence 至少 {LINE_CONTROL_MIN_EVIDENCE} 条当下读数 {{key, v, as_of}}(控线腾空间)"
            )
        for i, r in enumerate(ev if isinstance(ev, list) else []):
            probs += _reading_shape(r, f"book_basis.evidence[{i}]")
    elif basis.get("ref") in (None, ""):
        probs.append(f"book_basis.ref 缺(引的那条记录 id · kind={kind})")
    if probs:
        raise BookShapeError("哪本账的依据不全:" + " · ".join(probs))
    return book, dict(basis)


# ══ 核对器 ══════════════════════════════════════════════════════════════════

#: 核对器签名:`fn(conn, *, code, basis, ctx) -> (ok, why, detail)` · ctx = {trade_date, now, line_key, five}
Checker = Callable[..., tuple[bool, str, dict[str, Any]]]
CHECKERS: dict[str, Checker] = {}


def register_checker(kind: str, fn: Checker) -> None:
    """注册 / 替换一个 kind 的核对器(包 D 建好催化 / 提示表之后在这里接上 `catalyst` / `user_hint`)."""
    CHECKERS[str(kind)] = fn


def _prev_trading_day(d: date) -> date | None:
    from src.mcp_shared.trading_session import prev_trading_day

    try:
        return prev_trading_day(d)
    except Exception:  # noqa: BLE001 · 日历读不到 ⇒ 不猜上一交易日(只认今天盘中那一行)
        return None


# rule:book.contra
# rule:etf.beta_rebound
def check_panic_grid(
    conn: Any, *, code: str, basis: dict[str, Any], ctx: dict[str, Any]
) -> tuple[bool, str, dict[str, Any]]:
    """今天盘中恐慌格成立(14:40 那一拍 · 尾盘先买一半)∨ 上一交易日收盘口径恐慌格成立且此刻在 `PANIC_TOPUP_WINDOW`
    (次日竞价至 10:00 补另一半)⇒ 过."""
    from src.core.board_rules import BETA_REBOUND_ETFS
    from src.fetch.panic_grid_intraday import panic_grid_today

    _ = basis
    if str(code) not in BETA_REBOUND_ETFS:
        # 规则 `etf.beta_rebound` / `book.contra`:恐慌格是**宽基**那一支的依据(大跌次日是全市场一起反弹 · 用宽基吃);
        # 个股与板块侧「只做跌出来的」要引它自己 / 它的线的大跌读数(`kind='drawdown'` · 核量级)—— 不绑的话恐慌日 14:40 之后
        # 任何一只票都能凭市场级的恐慌格进逆向账、躲开环境档与亏钱闸(整体评审甲第 10 条)
        return (
            False,
            f"恐慌格依据只给三只恐慌宽基({' / '.join(sorted(BETA_REBOUND_ETFS))})· {code} 不是 ⇒ 个股与板块侧的逆向买入引它自己或"
            "它的线的大跌读数(book_basis.kind='drawdown')",
            {"via": None, "not_index_etf": True},
        )
    d: date = ctx["trade_date"]
    now: datetime = ctx["now"]
    with conn.transaction():
        ok_today, fact = panic_grid_today(conn, d, now)
    if ok_today:
        return (
            True,
            f"今天盘中恐慌格成立({(fact or {}).get('why')})",
            {"via": "intraday", "fact": fact},
        )
    hm = (now.astimezone(_CN) if now.tzinfo else now).strftime("%H:%M")
    lo, hi = PANIC_TOPUP_WINDOW
    if not lo <= hm <= hi:
        return (
            False,
            f"今天盘中没有成立的恐慌格事实行 · 上一交易日那一支(次日补另一半)只在 {lo} ~ {hi} 收(现在 {hm})",
            {"via": None, "fact": fact, "window": [lo, hi]},
        )
    prev = _prev_trading_day(d)
    if prev is None:
        return (
            False,
            "今天盘中没有成立的恐慌格事实行 · 交易日历读不到上一交易日",
            {"via": None, "fact": fact},
        )
    from src.db.battle_plan import beta_rebound_panic_errs

    with conn.transaction():
        errs = beta_rebound_panic_errs(conn, [{"code": code}], prev)
    if not errs:
        return (
            True,
            f"上一交易日 {prev} 收盘口径恐慌格成立",
            {"via": "prev_close", "prev": str(prev)},
        )
    return (
        False,
        f"今天盘中没有成立的恐慌格事实行 · 上一交易日 {prev}:{'; '.join(errs)}",
        {"via": None, "prev": str(prev), "fact": fact},
    )


def tail_threshold(
    values: list[float], direction: str, q: float = DRAWDOWN_QUANTILE
) -> float | None:
    """分布最差那一尾的门槛(纯函数 · 线性插值分位):涨跌类 `chg` = 下尾 q 分位 · 回撤类 `dd` = 上尾(1 − q 分位)· 空 ⇒ None."""
    xs = sorted(float(v) for v in values if v is not None)
    if not xs:
        return None
    p = q if direction == "chg" else 1.0 - q
    pos = p * (len(xs) - 1)
    i = int(pos)
    j = min(i + 1, len(xs) - 1)
    return round(xs[i] + (xs[j] - xs[i]) * (pos - i), 4)


_SQL_STOCK_DAILY = (
    "SELECT trade_date, high, close FROM {table} WHERE code = %s AND trade_date < %s "  # noqa: S608 · 表名来自常量函数
    "ORDER BY trade_date DESC LIMIT %s"
)
_SQL_LINE_DAILY = (
    "SELECT DISTINCT ON (trade_date) trade_date, member_pct_median FROM line_tick_5min "
    "WHERE line_key = %s AND trade_date < %s AND tick_kind = 'regular' AND member_pct_median IS NOT NULL "
    "ORDER BY trade_date DESC, tick_ts DESC LIMIT %s"
)


def drawdown_history(
    conn: Any,
    key: str,
    *,
    code: str,
    line_key: str | None,
    before: date,
    window: int = DRAWDOWN_WINDOW_TD,
) -> list[float]:
    """这个键自己的日频历史(取数 · 今天之前最近 `window` 个交易日):涨跌类 = 日涨跌幅 %(收盘 ÷ 前收 − 1)·
    回撤类 = 收盘距当日高点 %((高 − 收)÷ 高)· 线成员涨幅中位 = 线表每天最后一拍常规拍 · 读不到 ⇒ []."""
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        if key == "line.member_pct_median":
            if not line_key:
                return []
            cur.execute(_SQL_LINE_DAILY, (line_key, before, window))
            return [float(r["member_pct_median"]) for r in cur.fetchall()]
        from src.core.board_rules import quote_table

        cur.execute(_SQL_STOCK_DAILY.format(table=quote_table(code)), (code, before, window + 1))
        rows = list(reversed(cur.fetchall()))
    out: list[float] = []
    for prev, cur_row in zip(rows, rows[1:], strict=False):
        c, pc, h = cur_row.get("close"), prev.get("close"), cur_row.get("high")
        if DRAWDOWN_KEYS.get(key) == "chg":
            if c is not None and pc:
                out.append((float(c) / float(pc) - 1.0) * 100.0)
        elif c is not None and h:
            out.append((float(h) - float(c)) / float(h) * 100.0)
    return out[-window:]


def drawdown_threshold(
    conn: Any, key: str, *, code: str, line_key: str | None, before: date
) -> dict[str, Any]:
    """这个键「算大跌」的门槛 ⇒ `{threshold, basis: 'rolling' | 'default', n, quantile, window, why?}`(读失败 / 历史不够 ⇒ 键级默认值)."""
    out: dict[str, Any] = {"quantile": DRAWDOWN_QUANTILE, "window": DRAWDOWN_WINDOW_TD}
    try:
        with conn.transaction():  # 保存点:读失败不毒化写口这条连接
            hist = drawdown_history(conn, key, code=code, line_key=line_key, before=before)
    except Exception as e:  # noqa: BLE001 · 读不到历史 ⇒ 默认值(如实记)
        hist = []
        out["why"] = f"历史读不到({type(e).__name__})"
    out["n"] = len(hist)
    th = tail_threshold(hist, DRAWDOWN_KEYS[key]) if len(hist) >= DRAWDOWN_MIN_SAMPLES else None
    if th is None:
        out.setdefault("why", f"日频历史 {len(hist)} 根 < {DRAWDOWN_MIN_SAMPLES}")
        return {**out, "threshold": DRAWDOWN_DEFAULTS[key], "basis": "default"}
    return {**out, "threshold": th, "basis": "rolling"}


# rule:book.contra
def check_drawdown(
    conn: Any, *, code: str, basis: dict[str, Any], ctx: dict[str, Any]
) -> tuple[bool, str, dict[str, Any]]:
    """读数键在「跌」类闭集 ∧ 与那一拍真值相符 ∧ 真值确实是跌 ∧ **落在这个键自己近 120 个交易日分布最差的 10% 以内**
    (`drawdown_threshold` · 算不出分布 ⇒ 键级默认值 · 留痕 `basis`)⇒ 过;量级不够 ⇒ 不过(按顺势账过闸 · 留痕写明是量级)."""
    from src.db.cited_readings import check_one, current_age_limit

    r = basis.get("reading") or {}
    key = str(r.get("key") or "").strip()
    direction = DRAWDOWN_KEYS.get(key)
    if direction is None:
        return False, f"{key!r} 不在「跌」类事实键闭集 {sorted(DRAWDOWN_KEYS)}", {"key": key}
    row, fail = check_one(
        conn,
        key=key,
        cited=r.get("v"),
        as_of_hhmm=r.get("as_of"),
        stance=None,
        line_key=ctx.get("line_key"),
        code=code,
        trade_date=ctx["trade_date"],
        now=ctx["now"],
        gaps=[],
        where="book_basis.reading",
        max_age_min=current_age_limit(key),  # 「当下的大跌」:不许拿上午的一拍当下午的依据
    )
    detail = {"key": key, "row": row}
    if fail is not None:
        return False, str(fail.get("msg")), detail
    truth = (row or {}).get("truth")
    if not isinstance(truth, int | float):
        return False, f"{key} 那一拍真值读不到", detail
    falls = truth < 0 if direction == "chg" else truth > 0
    if not falls:
        return False, f"{key} 那一拍真值 {truth:g} 不是跌", detail
    th = drawdown_threshold(
        conn, key, code=code, line_key=ctx.get("line_key"), before=ctx["trade_date"]
    )
    detail["magnitude"] = th
    thr = float(th["threshold"])
    deep = truth <= thr if direction == "chg" else truth >= thr
    src = (
        f"近 {th['n']} 个交易日分布最差的 {DRAWDOWN_QUANTILE:.0%}"
        if th["basis"] == "rolling"
        else f"键级默认值({th.get('why')})"
    )
    if not deep:
        return (
            False,
            f"{key}={truth:g} 量级不够:没到「大跌」门槛 {thr:g}({src})",
            detail,
        )
    return (
        True,
        f"{key}={truth:g}@{(row or {}).get('as_of')}(是跌 · 与真值相符 · 达到门槛 {thr:g} · {src})",
        detail,
    )


def _ref_int(v: Any) -> int | None:
    try:
        n = int(str(v).strip().split(":")[-1])
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


#: 🔴 派工单 D 补(三天重放 REPLAY-3DAY「可能要改设计的」第 2 条 · 主稿 L257「正面硬事实」· L294「机器初判 · 模型读正文后裁」):
#:   事件账的硬事实依据要是**推力**。机器初判 = 这几类 ∧ 标题规则极性 `EVENT_PUSH_POLARITY`(与 `hard_facts.CATALYST_KINDS` 同一份 ·
#:   「硬催化」:重组 · 重大合同 / 订单 · 业绩预告 · 控制权转让);其余类(交易所异动 · 监管函 · 问询 · 立案 · ST / 退市风险 · 审计 ·
#:   减值 · 诉讼 · 冻结 · 减持 · 质押 · 解禁 · 财报日 · 停牌)机器初判一律「不是推力」—— 模型读正文后裁成正面才认
def _push_kinds() -> tuple[str, ...]:
    from src.db.hard_facts import CATALYST_KINDS

    return tuple(CATALYST_KINDS)


EVENT_PUSH_POLARITY = "positive"
#: 模型的正负面裁定读哪里(规则 `judge.fact_polarity` · 读口只有 `model_polarity_of` 一个):两路一起读、谁最后裁谁算 ——
#:   ① 落对象 `catalyst_disposals`(`fact_ref = 'hf:<id>'` · 哨兵落对象时裁 · 执行官盘中 `catalyst_polarity` 改 · 时刻 = `updated_at`)
#:   ② 落对象之外的裁定 `fact_polarity_rulings`(迁移 0354 · 庭夜里核硬事实时裁 · 执行官改裁今天没有落对象的硬事实 · 时刻 = `ruled_at`)
HARD_FACT_REF_PREFIX = "hf:"


class PolarityReadError(RuntimeError):
    """正负面裁定读不到(表不在 / 查询出错)—— 不当「没裁过」:当没裁过会退回机器初判,把庭裁成负面的正面标题当成推力."""


def _bj_iso(ts: Any) -> str | None:
    if not isinstance(ts, datetime):
        return None
    t = ts if ts.tzinfo else ts.replace(tzinfo=_CN)
    return t.astimezone(_CN).isoformat(timespec="seconds")


def _log_is_current(entry: dict[str, Any], updated_at: Any) -> bool:
    """改写记录最后一条是不是这一行现在的正负面(之后哨兵又重写过这一行 ⇒ 不是)· 时刻读不出 ⇒ 当是(旧行为)."""
    try:
        at = datetime.fromisoformat(str(entry.get("at")))
    except (TypeError, ValueError):
        return True
    if not isinstance(updated_at, datetime):
        return True
    at = at if at.tzinfo else at.replace(tzinfo=_CN)
    up = updated_at if updated_at.tzinfo else updated_at.replace(tzinfo=_CN)
    return at >= up - timedelta(seconds=1)


def _disposal_verdict(r: dict[str, Any]) -> dict[str, Any]:
    log = r.get("polarity_log") or []
    last = log[-1] if log and isinstance(log[-1], dict) else None
    if last is not None and _log_is_current(last, r.get("updated_at")):
        by, at, why = last.get("by") or r["task_id"], last.get("at"), last.get("why")
        prior = last.get("over") or {
            "source": "disposal",
            "disposal_id": int(r["id"]),
            "by": r["task_id"],
            "polarity": last.get("from"),
        }
    else:
        by, at, why = r["task_id"], _bj_iso(r.get("updated_at")), r.get("why")
        prior = r.get("prior_ruling")
    return {
        "polarity": r["polarity"],
        "by": by,
        "at": at,
        "why": why,
        "trade_date": str(r["trade_date"]),
        "source": "disposal",
        "disposal_id": int(r["id"]),
        "ruling_id": None,
        "prior": prior,
        "_t": r.get("updated_at"),
    }


def _ruling_verdict(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "polarity": r["polarity"],
        "by": r["task_id"],
        "at": _bj_iso(r.get("ruled_at")),
        "why": r.get("why"),
        "trade_date": str(r["service_date"]),
        "source": "ruling",
        "disposal_id": None,
        "ruling_id": int(r["id"]),
        "prior": r.get("prev"),
        "_t": r.get("ruled_at"),
    }


# rule:judge.fact_polarity
def model_polarity_of(conn: Any, fact_id: int, day: date) -> dict[str, Any] | None:
    """这条硬事实截至 `day` 最近一次模型裁定的正负面 ⇒
    `{polarity, by, at, why, trade_date, source ∈ disposal / ruling, disposal_id, ruling_id, prior}` | None(没人裁过).

    两路一起读,谁最后裁谁算(落对象按 `updated_at` · 落对象之外的裁定按 `ruled_at` · 同一刻算落对象):落对象 `trade_date ≤ day` ·
    裁定 `service_date ≤ day`(庭夜里裁的从庭日之后第一个交易日起算数)。`by` = 谁裁的(`daily_council` 庭 · `overnight_sentinel` 哨兵 ·
    `endgame_plan_am` / `endgame_plan` 执行官两场)· `prior` = 这次裁定之前的那一条(没人裁过 = 机器初判 · 可能为 None)。
    读不到(表不在 / 查询出错)⇒ 抛 `PolarityReadError`,不当没裁过。"""
    from psycopg.rows import dict_row

    fid = int(fact_id)
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT id, polarity, task_id, why, updated_at, trade_date, polarity_log, prior_ruling FROM catalyst_disposals "
                "WHERE fact_ref = %s AND trade_date <= %s ORDER BY updated_at DESC, id DESC LIMIT 1",
                (f"{HARD_FACT_REF_PREFIX}{fid}", day),
            )
            d = cur.fetchone()
            cur.execute(
                "SELECT id, polarity, task_id, why, ruled_at, service_date, prev FROM fact_polarity_rulings "
                "WHERE fact_id = %s AND service_date <= %s ORDER BY ruled_at DESC, id DESC LIMIT 1",
                (fid, day),
            )
            r = cur.fetchone()
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 抛(调用方如实印「读不到」· 不退回机器初判)
        raise PolarityReadError(
            f"硬事实 #{fid} 的正负面裁定读不到({type(e).__name__}: {e!s:.120})"
        ) from e
    cands = [
        v
        for v in (
            _disposal_verdict(dict(d)) if d else None,
            _ruling_verdict(dict(r)) if r else None,
        )
        if v
    ]
    if not cands:
        return None
    if len(cands) == 2 and all(isinstance(c["_t"], datetime) for c in cands):
        best = cands[0] if cands[0]["_t"] >= cands[1]["_t"] else cands[1]
    else:
        best = cands[0]
    best.pop("_t", None)
    return best


def verdict_label(mv: dict[str, Any]) -> str:
    """一条模型裁定的出处一句(纯函数 · 回执 / 预核包 / 核对器拒收话共用):「裁决庭 · 裁定 #12」/「哨兵 · 落对象 #34」."""
    from src.db.catalyst_disposals import RULER_ZH

    who = RULER_ZH.get(str(mv.get("by") or ""), str(mv.get("by") or "模型"))
    if mv.get("source") == "ruling":
        return f"{who} · 裁定 #{mv.get('ruling_id')}"
    return f"{who} · 落对象 #{mv.get('disposal_id')}"


# rule:book.event
def hard_fact_first_day(fact: dict[str, Any], now: datetime) -> tuple[bool, str]:
    """这条硬事实对 `now` 这个交易日算不算「首日」(纯函数 + 交易日历)⇒ (是不是, 一句为什么).

    首日 = 公开时刻晚于上一交易日 15:00(昨天收盘后 · 周末 · 今天盘前盘中公开的都算);没有公开时刻的按事件日 ≥ 今天认。
    上一交易日读不到 ⇒ (False, 读不到)—— 不猜。"""
    n = now.astimezone(_CN) if now.tzinfo else now.replace(tzinfo=_CN)
    prev = _prev_trading_day(n.date())
    if prev is None:
        return False, "交易日历读不到上一交易日(判不出是不是首日)"
    cut = datetime.combine(prev, time(15, 0), tzinfo=_CN)
    ann = fact.get("announced_at")
    if isinstance(ann, datetime):
        a = ann.astimezone(_CN) if ann.tzinfo else ann.replace(tzinfo=_CN)
        if a > cut:
            return True, f"公开于 {a:%m-%d %H:%M}(晚于上一交易日 {prev} 收盘)"
        return False, f"公开于 {a:%m-%d %H:%M}(早于上一交易日 {prev} 收盘)"
    ev = fact.get("event_date")
    if isinstance(ev, date) and ev >= n.date():
        return True, f"事件日 {ev}(没有公开时刻 · 按事件日认)"
    return False, f"事件日 {ev}(没有公开时刻 · 早于今天 {n.date()})"


# rule:book.event
def check_hard_fact(
    conn: Any, *, code: str, basis: dict[str, Any], ctx: dict[str, Any]
) -> tuple[bool, str, dict[str, Any]]:
    """`ref` = 硬事实表里这只票截至此刻已公开、未过期的一行(可见性同 `hard_facts.latest_facts`)**且是推力** ⇒ 过.

    推力:模型裁过 ⇒ 只认裁成正面的(裁成负面 / 中性 ⇒ 不认);没裁过 ⇒ 机器初判(`_push_kinds()` ∧ 极性正面)才认。
    核不过 ⇒ 调用方按顺势账过闸(事件账账面不拒单)· 第 ① 行认 `event:<id>` 时同一条规矩(`check_event_object` 走这个核对器)。"""
    from psycopg.rows import dict_row

    from src.db.hard_facts import _asof_pair  # noqa: PLC2701 · 与 latest_facts 同一个可见性截点

    fid = _ref_int(basis.get("ref"))
    if fid is None:
        return False, f"book_basis.ref {basis.get('ref')!r} 不是硬事实行号", {}
    day, ts = _asof_pair(ctx["now"])
    with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id, code, fact_kind, polarity, event_date, announced_at, title, valid_until FROM hard_facts "
            "WHERE id = %(id)s AND code = %(c)s AND (valid_until IS NULL OR valid_until >= %(d)s) "
            "AND (announced_at <= %(ts)s OR (announced_at IS NULL AND event_date <= %(d)s))",
            {"id": fid, "c": code, "d": day, "ts": ts},
        )
        row = cur.fetchone()
    if row is None:
        return (
            False,
            f"硬事实表里查不到 {code} 截至此刻已公开、未过期的 #{fid}",
            {"ref": fid},
        )
    hit = dict(row)
    det: dict[str, Any] = {
        "ref": fid,
        "fact_kind": hit.get("fact_kind"),
        "polarity": hit.get("polarity"),
    }
    head = f"硬事实 #{fid} {hit.get('fact_kind')}「{str(hit.get('title') or '')[:40]}」"
    # 规则 `book.event`:事件账收的是**硬催化首日** —— 上一交易日收盘之后才公开的才算(公告类硬事实没有到期日 ⇒ 不核这一条的话
    # 一个月前的正面公告今天仍能当催化、躲开环境档与亏钱闸 · 整体评审甲第 1 条)。日历读不到 ⇒ 判不出首日 ⇒ 不认(按顺势账过闸)
    first_day, fd_why = hard_fact_first_day(hit, ctx["now"])
    det["first_day"] = first_day
    if not first_day and ctx.get("first_day_only", True):
        # 只管「哪本账」:第 ① 行认它为推手(`check_event_object`)不受首日限制 —— 事件第二天还在推的票要说得出谁在推,
        # 只是不再享受事件账的豁免(按顺势账过闸)
        return False, f"{head} {fd_why} ⇒ 不是硬催化首日,不能当事件账依据", det
    try:
        mv = model_polarity_of(conn, fid, day)
    except PolarityReadError as e:
        # 读不到 ≠ 没裁过:不退回机器初判(庭可能已裁成负面)⇒ 判不出是不是推力 ⇒ 按顺势账过闸(不拒单)
        det["model_polarity_error"] = str(e)
        return False, f"{head} 模型正负面裁定读不到({e})⇒ 判不出是不是推力,不能当事件账依据", det
    if mv is not None:
        det["model_polarity"] = mv
        if mv["polarity"] == EVENT_PUSH_POLARITY:
            return True, f"{head} · 模型裁定正面({verdict_label(mv)})", det
        return (
            False,
            f"{head} 模型裁定为 {mv['polarity']}({verdict_label(mv)})⇒ 这条硬事实不是推力,不能当事件账依据",
            det,
        )
    machine_push = (
        hit.get("fact_kind") in _push_kinds() and hit.get("polarity") == EVENT_PUSH_POLARITY
    )
    det["machine_push"] = machine_push
    if machine_push:
        return True, f"{head} · 机器初判正面(硬催化)", det
    return (
        False,
        f"{head} 这条硬事实机器初判不是推力({hit.get('fact_kind')} · 标题规则极性 {hit.get('polarity')})⇒ 要当事件账依据,"
        "先读正文裁成正面:今天已落对象的改那条落对象(catalyst_polarity · disposal_id)· 没有落对象的直接裁"
        f"(desk_act op='fact_polarity' · fact_ref='hf:{fid}')",
        det,
    )


def check_research_leg(
    conn: Any, *, code: str, basis: dict[str, Any], ctx: dict[str, Any]
) -> tuple[bool, str, dict[str, Any]]:
    """`ref` = 这只票的研究观察腿(`armed_by='ignition_watch_materialize'`)今天已到价 ⇒ 过."""
    from psycopg.rows import dict_row

    tid = _ref_int(basis.get("ref"))
    if tid is None:
        return False, f"book_basis.ref {basis.get('ref')!r} 不是腿号", {}
    now: datetime = ctx["now"]
    d: date = ctx["trade_date"]
    with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT trigger_id, code, armed_by, fired_at, last_fired_on, value FROM trigger_ledger "
            "WHERE trigger_id = %s",
            (tid,),
        )
        row = cur.fetchone()
    if row is None:
        return False, f"trigger_ledger 里没有腿 #{tid}", {"ref": tid}
    r = dict(row)
    if str(r.get("code")) != str(code) or str(r.get("armed_by") or "") != RESEARCH_LEG_ARMED_BY:
        return (
            False,
            f"腿 #{tid} 不是 {code} 的研究观察腿(code={r.get('code')} · armed_by={r.get('armed_by')})",
            {"ref": tid},
        )
    fired = r.get("fired_at")
    fired_today = isinstance(fired, datetime) and (
        fired.astimezone(now.tzinfo).date() == d and fired <= now + timedelta(minutes=1)
    )
    if not fired_today and r.get("last_fired_on") != d:
        return False, f"研究观察腿 #{tid} 今天还没到价", {"ref": tid}
    return True, f"研究观察腿 #{tid} 今天已到价(观察价 {r.get('value')})", {"ref": tid}


# rule:book.event
def check_line_control(
    conn: Any, *, code: str, basis: dict[str, Any], ctx: dict[str, Any]
) -> tuple[bool, str, dict[str, Any]]:
    """这只票有机器建的**控线证据单**(`reg_line_evidence` · 不早于上一交易日的那一版)∧ `evidence` 里 ≥ 2 条**不同键**的当下读数
    逐条与真值相符 ⇒ 过.

    整体评审甲第 1 条:原来只数条数 —— 同一条读数写两遍、或随便两条为真的读数就能过,而「控线」这件事本身没有任何机器核,
    于是任何一只票都能声称控线腾空间进事件账、躲开环境档与亏钱闸。控线是不是事实 = 机器的证据单在不在(五条指纹由它算 ·
    「主动控 / 碰巧 / 判不出」三选一仍是执行官的判断);读数那两条是「此刻」的佐证,要新鲜、要不同键。"""
    from src.db.cited_readings import check_one, current_age_limit

    d: date = ctx["trade_date"]
    sheet: dict[str, Any] | None = None
    try:
        from src.fetch.reg_line import evidence as reg_evidence

        with conn.transaction():
            sheet = reg_evidence(conn, d, code)
    except Exception as e:  # noqa: BLE001 · 证据单读不到 ⇒ 核不过(按顺势账过闸 · 写明)
        return False, f"控线证据单读不到({type(e).__name__}: {e!s:.60})", {"sheet": None}
    prev = _prev_trading_day(d)
    sd = (sheet or {}).get("trade_date")
    if sheet is None or not isinstance(sd, date) or sd < (prev or d):
        return (
            False,
            f"控线证据单(reg_line_evidence)里没有 {code} 不早于 {prev or d} 的那一版"
            + (f"(最近一版是 {sd})" if isinstance(sd, date) else "")
            + " ⇒ 「控线腾空间」没有机器证据,不能当事件账依据",
            {"sheet": {"trade_date": str(sd) if sd else None}},
        )
    rows: list[dict[str, Any]] = []
    bad: list[str] = []
    for i, r in enumerate(basis.get("evidence") or []):
        k = str((r or {}).get("key") or "")
        row, fail = check_one(
            conn,
            key=k,
            cited=(r or {}).get("v"),
            as_of_hhmm=(r or {}).get("as_of"),
            stance=None,
            line_key=ctx.get("line_key"),
            code=code,
            trade_date=d,
            now=ctx["now"],
            gaps=[],
            where=f"book_basis.evidence[{i}]",
            max_age_min=current_age_limit(k),
        )
        if row is not None:
            rows.append(row)
        if fail is not None:
            bad.append(str(fail.get("msg")))
    det = {"rows": rows, "sheet": {"trade_date": str(sd), "edition": sheet.get("edition")}}
    distinct = {str(r.get("key")) for r in rows if r.get("ok")}
    if bad or len(distinct) < LINE_CONTROL_MIN_EVIDENCE:
        return (
            False,
            " · ".join(bad)
            or f"能核的读数只有 {len(distinct)} 个不同的键(要 ≥ {LINE_CONTROL_MIN_EVIDENCE} 个 · 同一条写两遍不算两条)",
            det,
        )
    return (
        True,
        f"控线证据单 {sd}({sheet.get('edition')} 版)在 · 当下读数 {len(distinct)} 个键逐条与真值相符",
        det,
    )


for _k, _fn in (
    ("panic_grid", check_panic_grid),
    ("drawdown", check_drawdown),
    ("hard_fact", check_hard_fact),
    ("research_leg", check_research_leg),
    ("line_control", check_line_control),
):
    register_checker(_k, _fn)


def _check_catalyst(
    conn: Any, *, code: str, basis: dict[str, Any], ctx: dict[str, Any]
) -> tuple[bool, str, dict[str, Any]]:
    """事件账 `catalyst`:今天一条进候选池 / 点名盯盘的落对象(包 D · `catalyst_disposals.check_catalyst_ref`)."""
    from src.db.catalyst_disposals import check_catalyst_ref

    return check_catalyst_ref(conn, code=code, basis=basis, ctx=ctx)


def _check_user_hint(
    conn: Any, *, code: str, basis: dict[str, Any], ctx: dict[str, Any]
) -> tuple[bool, str, dict[str, Any]]:
    """事件账 `user_hint`:今天一条用户提示(包 D · `user_hints.check_user_hint_ref`)."""
    from src.db.user_hints import check_user_hint_ref

    return check_user_hint_ref(conn, code=code, basis=basis, ctx=ctx)


# 派工单 D 组 D7 第 7 条:催化与用户提示两个核对器(表在 0348 · 实现在各自模块)
register_checker("catalyst", _check_catalyst)
register_checker("user_hint", _check_user_hint)


# rule:book.three_books
#: 第 ① 行单票事件键 `event:<…>` 认得的记录种类(与事件账同一批核对器 · 规则 `desk.who_is_pushing`):
#:   `event:<id>` / `event:hard_fact:<id>` = 硬事实记录 · `event:research_leg:<腿 id>` = 研究观察腿
EVENT_OBJECT_KINDS: tuple[str, ...] = ("hard_fact", "research_leg")


def parse_event_key(line_key: Any) -> tuple[str, int] | None:
    """`event:<id>` / `event:<种类>:<id>` ⇒ (种类, 记录 id)· 写法不对 ⇒ None(纯函数)."""
    lk = str(line_key or "").strip()
    if not lk.startswith("event:"):
        return None
    parts = [x.strip() for x in lk.split(":")[1:]]
    if len(parts) == 1:
        kind, raw = EVENT_OBJECT_KINDS[0], parts[0]
    elif len(parts) == 2 and parts[0] in EVENT_OBJECT_KINDS:
        kind, raw = parts[0], parts[1]
    else:
        return None
    ref = _ref_int(raw)
    return None if ref is None else (kind, ref)


# rule:desk.who_is_pushing
def check_event_object(
    conn: Any, *, code: str, line_key: str, trade_date: date, now: datetime
) -> tuple[bool, str, dict[str, Any]]:
    """五行第 ① 行认单票事件 ⇒ 那条记录是不是这只票此刻的事实(同事件账的核对器 · 读失败 = 核不过)⇒ (过没过, 一句, 明细)."""
    pr = parse_event_key(line_key)
    if pr is None:
        return (
            False,
            f"事件键 {line_key!r} 写法不对(event:<硬事实记录 id> · event:research_leg:<研究观察腿 id>)",
            {},
        )
    kind, ref = pr
    fn = CHECKERS.get(kind)
    if fn is None:
        return False, f"事件种类 {kind} 没有核对器", {"kind": kind, "ref": ref}
    # 认推手 ≠ 进事件账:硬事实不要求是首日(规则 `desk.who_is_pushing`:一条截至此刻已公开、未过期的硬事实)·
    # 首日只是事件账依据的条件(`book.event` · `check_hard_fact` 缺省核)
    ctx = {"trade_date": trade_date, "now": now, "line_key": line_key, "first_day_only": False}
    try:
        with conn.transaction():  # 保存点:核对读失败不毒化写口这条连接
            ok, why, detail = fn(conn, code=code, basis={"kind": kind, "ref": ref}, ctx=ctx)
    except Exception as e:  # noqa: BLE001 · 核对读失败 = 核不过(认不出这个对象 ⇒ 写口拒并点名)
        return False, f"核对读失败({type(e).__name__}: {e!s:.80})", {"kind": kind, "ref": ref}
    return bool(ok), why, {"kind": kind, **(detail or {}), "ref": ref}


def check_book(
    conn: Any,
    *,
    code: str,
    book: str,
    basis: dict[str, Any] | None,
    trade_date: date,
    now: datetime,
    line_key: str | None = None,
) -> BookCheck:
    """核这张买入引的依据 ⇒ `BookCheck`(核不过不抛 · `book_effective='trend'` + 原因)."""
    if book == BOOK_TREND:
        return BookCheck(book=book, book_effective=BOOK_TREND, ok=None, why="顺势账")
    kind = str((basis or {}).get("kind") or "")
    fn = CHECKERS.get(kind)
    if fn is None:
        return BookCheck(
            book=book,
            book_effective=BOOK_TREND,
            kind=kind,
            ok=False,
            why=f"kind={kind} 本轮没有核对器(对应的表还没建)· {DOWNGRADE_NOTE}",
        )
    ctx = {"trade_date": trade_date, "now": now, "line_key": line_key}
    try:
        with conn.transaction():  # 保存点:核对读失败不毒化写口这条连接
            ok, why, detail = fn(conn, code=code, basis=dict(basis or {}), ctx=ctx)
    except Exception as e:  # noqa: BLE001 · 核对读失败 = 核不过(按顺势账过闸 · 不拒单)
        ok, why, detail = False, f"核对读失败({type(e).__name__}: {e!s:.80})", {}
    if ok:
        return BookCheck(book=book, book_effective=book, kind=kind, ok=True, why=why, detail=detail)
    return BookCheck(
        book=book,
        book_effective=BOOK_TREND,
        kind=kind,
        ok=False,
        why=f"{why} · {DOWNGRADE_NOTE}",
        detail=detail,
    )


__all__ = [
    "BOOKS",
    "BOOK_CN",
    "BOOK_CONTRA",
    "BOOK_EVENT",
    "BOOK_TREND",
    "CHECKERS",
    "CONTRA_KINDS",
    "DOWNGRADE_NOTE",
    "DRAWDOWN_DEFAULTS",
    "DRAWDOWN_KEYS",
    "DRAWDOWN_MIN_SAMPLES",
    "DRAWDOWN_QUANTILE",
    "DRAWDOWN_WINDOW_TD",
    "PANIC_TOPUP_WINDOW",
    "drawdown_history",
    "drawdown_threshold",
    "tail_threshold",
    "EVENT_KINDS",
    "EVENT_OBJECT_KINDS",
    "check_event_object",
    "parse_event_key",
    "LINE_CONTROL_MIN_EVIDENCE",
    "PolarityReadError",
    "model_polarity_of",
    "verdict_label",
    "RESEARCH_LEG_ARMED_BY",
    "BookCheck",
    "BookShapeError",
    "check_book",
    "register_checker",
    "validate_book_shape",
]
