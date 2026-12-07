"""线内成员表与买点事实摘要(重大修复 W2a 组 4 · W0-SPEC §1.4 下半 · DEC-338)—— 盯盘面每只票每拍一行 `line_member_tick`.

## 对象(盯盘面 · W0-SPEC §5 头两段)

当下最强的 `STRONGEST_SURFACE_N` 条线(`line_facts.strongest_lines` · 唯一取法)的成员 ∪ 有持仓的线的成员 ∪ 持仓 ∪
执行官当天点名的票(`desk_watch_names`)—— **不由夜里的名单定**。成员 = `line_facts.load_context` 认出的一票一源成员(同一份)。

## 每组怎么算(全部只读 ≤ `as_of` 的行 · 不调行情口 · 不读墙钟 · 不读进程缓存)

| 组 | 列 | 算法 | 缺 |
|---|---|---|---|
| 身份 | line_key · home_basis | 成员认定(当天裁定 > 涨停池快照 > `homes_asof`)| 无线(持仓 / 点名票认不出线)⇒ NULL + unknown |
| | role · role_basis | 夜里线卡(`card_judgement` kind=line · `fields->'roles'` 列表 [{code, role}] · 写入 ≤ as_of)写了 ⇒ 用它(night);否则机器排(machine):当天龙头 ⇒ leader · 其余今天封过的 ⇒ front · 没封过的按成交额前 `ROLE_CORE_N` ⇒ core · 其余 ⇒ follower | 机器也排不出(快照没这只票)⇒ unknown |
| 位置 | pct_change · dist_to_limit_pct · rel_to_line_pct · dist_vwap_pct · dist_prev_close_pct | 逐票快照最近一拍;距涨停 = 涨停价 ÷ 现价 − 1;均价 = 累计额 ÷ 累计量 | 快照没这只票 / 过期 ⇒ not_collected |
| | seal_rank | 今天本线首封名次(首封时刻) | 今天没封过 ⇒ no_event |
| | dist_ignition_pct | 现价 ÷ 点火位 − 1(`stock_structure_price` ≤ as_of 最近一行的 `ignition_price`) | 结构价有行而无点火位 ⇒ not_applicable · 没有结构价行 ⇒ not_collected |
| 可买性 | buyability | 停牌 ⇒ suspended · 现价 ≤ 跌停价 ⇒ limit_down · 现价 ≥ 涨停价:开板后回封 `RESEAL_WINDOW_MIN` 分钟内 ⇒ reseal_window,否则 sealed · 其余 ⇒ open | 快照没这只票 / 过期 ⇒ unknown |
| 分时 | min_above_vwap | 当天每一拍现价 > 那一拍均价的连续竞价分钟数累计(**分辨率 = 快照的拍 · 5 分钟一格**,不读进程里的分钟线) | 快照没这只票 ⇒ not_collected |
| | drawdown_from_high_pct | (日内高 − 现价)÷ 日内高 | 日内高缺(应急一分钟行)⇒ not_collected |
| | seg_vol_ratio | 上一拍到这一拍的量 ÷(近 5 日日均量 × 这段分钟的时段占比 `tactic_events.minute_share`) | 日均量缺 ⇒ not_collected |
| 买点摘要 | form_* · form_detail | 战术事件引擎 `tactic_events.forms_asof(conn, trade_date, as_of, codes)`(另一路 W2b 提供 · 形状 `{码: {五格 yes/no/unknown, 其余读数键摊平在同一层}}`)· 五格之外的键整体进 form_detail(一层 · `split_forms`) | 导入不到 / 抛错 ⇒ 五格 `unknown` + cell_missing 记 not_collected + `_why` 写原因(form_detail 空);尾盘确认 14:30 之前 ⇒ not_applicable |
| 仓位 | lot_amount · size_cap_shares · effective_stop | 一手金额 = 现价 × 最小买入股数(`position_format.lot_size_for`);上限股数 = 以损定仓 `compute_position_size`(止损宽度 = `STOP_FLOOR_ATR_K` × ATR20 · 单只上限照夹)× 昨收权益 ÷ 现价按整手向下;生效止损 = 持仓的卖出止损腿里最紧的那条 | 权益 / ATR / 现价缺 ⇒ not_collected · 非持仓 ⇒ effective_stop not_applicable |

⚠️ 读数不是闸:成立不等于该买,买不买归执行官(红线 8 · DEC-332)。
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, time
from typing import Any

from src.analytics.volatility import ATR_WINDOW
from src.core.logging import get_logger
from src.db.accounts import MAIN_ACCOUNT
from src.db.market_snapshot import as_cn
from src.fetch.line_facts import (
    LIMIT_EPS,
    NO_EVENT,
    NOT_APPLICABLE,
    NOT_COLLECTED,
    STRONGEST_SURFACE_N,
    UNKNOWN,
    WHY_KEY,
    _f,
    _rows,
    apply_emergency,
    is_fresh,
    rank_lines,
    session_minutes,
    stock_same_time_ratio,
    strongest_lines,
)

logger = get_logger("fetch")

TABLE = "line_member_tick"

#: 开板后回封事件多少分钟内算「回封窗」(W0-SPEC §1.4 可买性 · 新判据 · 五件 `member_facts.RESEAL_WINDOW_MIN`)
RESEAL_WINDOW_MIN = 10
#: 机器排角色:没封过的成员按成交额取前几只当中军(W2a 定的逻辑初值 · 五件 `member_facts.ROLE_CORE_N` · 主会话可改)
ROLE_CORE_N = 3
#: 读数表 `line` 桶:当下最强的那几条线每条线按角色序取前几只(回修 4 · 主会话 11-23 定 · 五件 `member_facts.LINE_BUCKET_PER_LINE`)
#: —— 其余成员的读数只走成员表(按快照的拍算),不进读数作业的逐票分钟线取数
LINE_BUCKET_PER_LINE = 8
#: 角色序(龙头 → 前排 → 中军 → 其余)
ROLE_ORDER = {"leader": 0, "front": 1, "core": 2}
#: 夜里线卡里角色那一格的键(`card_judgement.fields` · W3 定键名;不同 ⇒ 改这一个常量)
NIGHT_ROLE_KEY = "roles"
#: 日均量回看交易日数 · 沿用 `tactic_events.AVG_VOL_LOOKBACK_TD`(时段剖面口径同窗)
AVG_VOL_LOOKBACK_TD = 5
#: ATR 窗口 · 沿用 `volatility.ATR_WINDOW`
ATR_LOOKBACK = ATR_WINDOW
#: 尾盘确认从几点起有意义 · 沿用 `tactic_events.TAIL_FROM_HM`
TAIL_FROM = time(14, 30)
#: 主账户(以损定仓的权益口径 · `accounts.MAIN_ACCOUNT` 同值)
ACCOUNT = MAIN_ACCOUNT

ROLES = ("leader", "front", "core", "elastic", "catch_up", "follower", "unknown")
#: 🔴 全盘复盘 12-03 · C2 角色闭集(行为表 §0 桩):龙头 · 前排 · 中军 · 跟风 · unknown —— `elastic` / `catch_up` 退出角色
#:   (弹性改读数 `elastic_tags` · 补涨是入场类别 ⑪ 不是角色)· 写口 `desk_act.STOCK_ROLES` 跟着改在批 2(路 B)
ROLES_CLOSED: tuple[str, ...] = ("leader", "front", "core", "follower", "unknown")
#: 🔴 DEC-341 · 回落守住(原名「不创新低」· 全盘复盘 12-03 D2 改名改定义):近几拍(5 分钟一拍)没再创日内新低(补 9 · B 类起步值 · 与
#:   `tactic_events.NO_NEW_LOW_MIN=5` 分钟同义的 5 分钟粒度版本:两拍 = 10 分钟)
NO_NEW_LOW_TICKS = 2
FORM_COLS: tuple[str, ...] = (
    "form_reseal",
    "form_absorb",
    "form_weak_to_strong",
    "form_breakout",
    "form_tail",
)
NULLABLE_COLUMNS: tuple[str, ...] = (
    "line_key",
    "role_basis",
    "home_basis",
    "pct_change",
    "dist_to_limit_pct",
    "rel_to_line_pct",
    "seal_rank",
    "dist_vwap_pct",
    "dist_prev_close_pct",
    "dist_ignition_pct",
    "min_above_vwap",
    "drawdown_from_high_pct",
    "seg_vol_ratio",
    "cum_vol_ratio_same_time",
    "cum_vol_ratio_basis",
    *FORM_COLS,
    "lot_amount",
    "size_cap_shares",
    "effective_stop",
    "form_no_new_low",
    "cluster_key",
)
COLUMNS: tuple[str, ...] = (
    "trade_date",
    "tick_ts",
    "code",
    "line_key",
    "role",
    "role_basis",
    "home_basis",
    "surface_reason",
    "pct_change",
    "dist_to_limit_pct",
    "rel_to_line_pct",
    "seal_rank",
    "dist_vwap_pct",
    "dist_prev_close_pct",
    "dist_ignition_pct",
    "buyability",
    "min_above_vwap",
    "drawdown_from_high_pct",
    "seg_vol_ratio",
    "cum_vol_ratio_same_time",
    "cum_vol_ratio_basis",
    *FORM_COLS,
    "form_detail",
    "lot_amount",
    "size_cap_shares",
    "effective_stop",
    "cell_missing",
    "source",
    "form_no_new_low",
    "cluster_key",
    "board_keys",
    "home_ruling_id",
    "home_rejudge_due",
)
#: 🔴 全盘复盘 12-03 · 路 A 新列(迁移 0355 · C1 相对强度 · C2 中军标 · C3 还买得到 · C4 落后篮子)—— 与 NULLABLE_COLUMNS 分开
#:   (同 `line_facts.EXTRA_NULLABLE` 的做法 · 读数字典登记由主会话并入 · 守底的缺失语义照补)
R1203_COLUMNS: tuple[str, ...] = (
    "rel_obj_now_pct",
    "rs5_obj",
    "rs20_obj",
    "rs5_bench",
    "rs20_bench",
    "new_high20",
    "new_high60",
    "above_rising_ma20",
    "dist_wave_start_pct",
    "wave_anchor_kind",
    "dist_ma20_pct",
    "pos20",
    "elastic_tags",
    "is_core",
    "cross_day_asof",
    "lag_basket_ticks",
)
#: 跨日读数那几列(夜里那一版 · `cross_day_readings.cross_day_for`)
CROSS_DAY_COLS: tuple[str, ...] = (
    "rs5_obj",
    "rs20_obj",
    "rs5_bench",
    "rs20_bench",
    "new_high20",
    "new_high60",
    "above_rising_ma20",
    "wave_anchor_kind",
    "elastic_tags",
)
COLUMNS = (*COLUMNS, *R1203_COLUMNS)
_JSON_COLS = frozenset({"form_detail", "cell_missing"})


# ═════════════════════════════ 纯函数 ═════════════════════════════


def _pct(a: float | None, b: float | None) -> float | None:
    """(a ÷ b − 1) × 100 · 缺 / 分母非正 ⇒ None."""
    if a is None or b is None or b <= 0:
        return None
    return round((a / b - 1.0) * 100.0, 4)


def vwap_of(q: Mapping[str, Any]) -> float | None:
    """累计额(元)÷ 累计量(股)· 缺 / 量为 0 ⇒ None."""
    a, v = _f(q.get("amount")), _f(q.get("volume"))
    return a / v if a is not None and v and v > 0 else None


def reseal_at(
    recs: Sequence[tuple[Any, ...]],
    series: Sequence[tuple[datetime, Mapping[str, Any]]] | None = None,
    limit_up: float | None = None,
) -> datetime | None:
    """最近一次「开过板后又封上」那一刻(纯函数 · 回修 8)· 没开过板 ⇒ None.

    涨停池快照没有「最后一次封板时刻」字段(`intraday_limit_watch` 只落 st · 板数 · 首封时间 · 开板次数 · 封单比)⇒ 用两条序列拼:
    ① 涨停池快照:Z = 开着;U = 封着;相邻两张都 U 而开板次数变大 ⇒ 两张之间开过板又回封(回封时刻记后一张);
    ② 逐票快照(5 分钟一拍):现价 ≥ 涨停价 = 封着 · 否则开着(涨停池最后一张还是 Z、逐票快照这一拍已回到涨停价 ⇒ 头几分钟也认得出)。
    合起来按时刻排,最后一个「开着」之后第一个「封着」= 回封时刻。分辨率 = 两条序列里较细的那一拍(开盘段 1 分钟 · 其余 5 分钟)。"""
    ev: list[tuple[datetime, int, bool]] = []
    prev_ot: int | None = None
    for r in recs:
        t, st = r[0], r[1]
        ot = r[4] if len(r) > 4 else None
        if st == "Z":
            ev.append((t, 0, False))
        elif st == "U":
            if prev_ot is not None and ot is not None and ot > prev_ot:
                ev.append((t, 0, False))  # 两张之间开过板:开着排在同一刻的封着之前
            ev.append((t, 1, True))
        if ot is not None:
            prev_ot = ot
    if limit_up is not None and limit_up > 0:
        for t, q in series or ():
            px = _f(q.get("price"))
            if px is not None and px > 0:
                at_lim = px >= limit_up - LIMIT_EPS
                ev.append((t, 1 if at_lim else 0, at_lim))
    ev.sort(key=lambda e: (e[0], e[1]))
    last_open = max((i for i, e in enumerate(ev) if not e[2]), default=None)
    if last_open is None:
        return None
    return next((e[0] for e in ev[last_open + 1 :] if e[2]), None)


def buyability_of(
    q: Mapping[str, Any] | None,
    recs: Sequence[tuple[Any, ...]],
    as_of: datetime,
    series: Sequence[tuple[datetime, Mapping[str, Any]]] | None = None,
) -> str:
    """可买性六态(纯函数 · 见模块头)· 回修 8:涨停价无效(空 / ≤0 / 不是价格)⇒ 当「没有涨停板」,不判 sealed;
    回封窗 = 开过板 ∧ 现在封着 ∧ 距最近一次回封 ≤ `RESEAL_WINDOW_MIN` 个连续竞价分钟(`reseal_at` 两条序列拼)。"""
    from src.fetch.line_facts import valid_limit_down, valid_limit_up

    if not q:
        return "unknown"
    if q.get("trade_status") not in (None, "", "交易"):
        return "suspended"
    px, up, dn = _f(q.get("price")), valid_limit_up(q), valid_limit_down(q)
    if px is None or px <= 0:
        return "unknown"
    if dn is not None and px <= dn + LIMIT_EPS:
        return "limit_down"
    if up is not None and px >= up - LIMIT_EPS:
        ra = reseal_at(recs, series, up)
        if ra is not None and session_minutes(ra, as_of) <= RESEAL_WINDOW_MIN:
            return "reseal_window"
        return "sealed"
    return "open"


def minutes_above_vwap(series: Sequence[tuple[datetime, Mapping[str, Any]]]) -> int | None:
    """当天每一拍现价 > 那一拍均价的连续竞价分钟数累计(拍与拍之间的分钟数记给后一拍 · 第一拍从 09:30 起)· 一拍都没有 ⇒ None."""
    if not series:
        return None
    total = 0.0
    prev: datetime | None = None
    for t, q in series:
        start = prev or as_cn(t).replace(hour=9, minute=30, second=0, microsecond=0)
        px, vw = _f(q.get("price")), vwap_of(q)
        if px is not None and vw is not None and px > vw:
            total += session_minutes(start, t)
        prev = t
    return int(round(total))


def window_share(t0: datetime | None, t1: datetime) -> float:
    """(t0, t1] 这段连续竞价分钟在全天成交量里的期望占比(`tactic_events.minute_share` 剖面)· t0 None ⇒ 从开盘(含 09:30 那根)."""
    from src.fetch.broad_pulse import window_labels
    from src.fetch.tactic_events import minute_share

    a = as_cn(t0).time() if t0 is not None else time(9, 30)
    labels = window_labels(a, as_cn(t1).time())
    share = sum(minute_share(lb) for lb in labels)
    if t0 is None:
        share += minute_share("09:30")
    return share


#: 前排 = 线内强度综合名次前这一比例且不弱于线中位(行为表 C2 · B 类起步值 30%)
FRONT_TOP_SHARE = 0.30
#: 中军 = 成交额前几只(行为表 C2「成交额前 2 · 不论强弱」· B 类起步值)
CORE_TOP_N = 2
#: 线成员少于它 ⇒ 除龙头外都 unknown(行为表 C2 边界 · 与线成员 <3 同一个数)
ROLE_MIN_MEMBERS = 3


def strength_ranks(
    members: Iterable[str],
    pcts: Mapping[str, float | None],
    rs5: Mapping[str, float | None] | None = None,
) -> dict[str, float]:
    """线内强度综合名次(纯函数 · 越小越强):此刻涨幅名次与 `rs5_obj` 名次取平均(rs5 缺的只按此刻)· 没有此刻涨幅的不排."""
    mem = sorted({str(c) for c in members if pcts.get(str(c)) is not None})
    r_now = {c: i for i, c in enumerate(sorted(mem, key=lambda c: (-float(pcts[c] or 0.0), c)), 1)}
    rs = {c: rs5.get(c) for c in mem} if rs5 else {}
    have = [c for c in mem if rs.get(c) is not None]
    r_rs = {c: i for i, c in enumerate(sorted(have, key=lambda c: (-float(rs[c] or 0.0), c)), 1)}
    return {c: ((r_now[c] + r_rs[c]) / 2.0 if c in r_rs else float(r_now[c])) for c in mem}


def core_codes(members: Iterable[str], amounts: Mapping[str, float | None]) -> set[str]:
    """中军:成交额前 `CORE_TOP_N` 只(纯函数 · 不论强弱)."""
    with_amt = sorted(
        (str(c) for c in members if amounts.get(str(c)) is not None),
        key=lambda c: (-float(amounts[c] or 0.0), c),
    )
    return set(with_amt[:CORE_TOP_N])


# rule:cluster.core_pool
def machine_roles(
    members: Iterable[str],
    leader: str | None,
    pcts: Mapping[str, float | None],
    amounts: Mapping[str, float | None],
    *,
    rs5: Mapping[str, float | None] | None = None,
) -> dict[str, str]:
    """机器排角色(纯函数 · 全盘复盘 12-03 · C2 闭集 · 「没封板就只能是中军或跟风」已删):
    龙头(给定:线内最高板同高看最先封 · 板块对象 = 板块内强度第一)⇒ leader · 线内强度综合名次前 `FRONT_TOP_SHARE` 且此刻涨幅 ≥ 线中位
    (封没封都行)⇒ front · 成交额前 `CORE_TOP_N`(不论强弱)⇒ core · 弱于线中位 ⇒ follower · 其余(读数不足 · 不弱于中位但不在前列)⇒ unknown。
    龙头 / 前排同时是中军 ⇒ 角色写龙头 / 前排(中军另印 `is_core`)。线成员 < `ROLE_MIN_MEMBERS` ⇒ 除龙头外都 unknown。"""
    mem = sorted({str(c) for c in members})
    out: dict[str, str] = {}
    if len(mem) < ROLE_MIN_MEMBERS:
        return {c: ("leader" if leader and c == leader else "unknown") for c in mem}
    vals = sorted(v for v in (pcts.get(c) for c in mem) if v is not None)
    med = (
        (
            vals[len(vals) // 2]
            if len(vals) % 2
            else (vals[len(vals) // 2 - 1] + vals[len(vals) // 2]) / 2
        )
        if vals
        else None
    )
    ranks = strength_ranks(mem, pcts, rs5)
    n_front = max(1, math.ceil(FRONT_TOP_SHARE * len(ranks))) if ranks else 0
    front_set = {c for c, _r in sorted(ranks.items(), key=lambda x: (x[1], x[0]))[:n_front]}
    cores = core_codes(mem, amounts)
    for c in mem:
        p = pcts.get(c)
        if leader and c == leader:
            out[c] = "leader"
        elif p is not None and med is not None and c in front_set and float(p) >= med:
            out[c] = "front"
        elif c in cores:
            out[c] = "core"
        elif p is not None and med is not None and float(p) < med:
            out[c] = "follower"
        else:
            out[c] = "unknown"
    return out


def strongest_of(
    members: Iterable[str],
    pcts: Mapping[str, float | None],
    rs5: Mapping[str, float | None] | None = None,
) -> str | None:
    """板块对象的龙头 = 当日板块内强度第一(纯函数 · 综合名次最小 · 同名次按码)."""
    r = strength_ranks(members, pcts, rs5)
    return min(r, key=lambda c: (r[c], c)) if r else None


def seal_ranks(
    members: Iterable[str], history: Mapping[str, Sequence[tuple[Any, ...]]]
) -> dict[str, int]:
    """本线成员今天的首封名次(首封时刻升序 · 同刻按码)· 只含今天封过的(纯函数)."""
    firsts: dict[str, str] = {}
    for c in members:
        recs = [r for r in history.get(c) or () if r[1] == "U"]
        if recs:
            firsts[c] = min((str(r[3]) for r in recs if r[3]), default="99:99:99")
    order = sorted(firsts, key=lambda c: (firsts[c], c))
    return {c: i for i, c in enumerate(order, start=1)}


def _norm_form(v: Any) -> str:
    """五格的值只认 'yes' / 'no' / 'unknown'(追加 ② 定的形状)· 其余一律 'unknown'(不猜布尔 / 别的写法)."""
    return v if v in ("yes", "no") else "unknown"


def split_forms(f: Mapping[str, Any] | None) -> tuple[dict[str, str], dict[str, Any]]:
    """`tactic_events.forms_asof` 一只票那一格 ⇒ (五格, form_detail)(纯函数 · 追加 ②).

    形状(主会话 11-23 定):`{form_reseal, form_absorb, form_weak_to_strong, form_breakout, form_tail(各 'yes' / 'no' /
    'unknown'), <其余读数键摊平在同一层>}` —— 五格按键取(短名 `reseal` 之类不认:同一层还有别的读数键,短名会撞);
    五格之外的键整体进 `form_detail`,落库后是「读数键 → 值」一层。万一引擎给了一个嵌套的 `form_detail` 字典 ⇒
    它的键摊平进同一层(同名以外层为准),绝不落 `{"form_detail": {…}}`。"""
    ff = dict(f or {})
    five = {col: _norm_form(ff.get(col)) for col in FORM_COLS}
    detail: dict[str, Any] = {
        str(k): v for k, v in ff.items() if k not in FORM_COLS and k != "form_detail"
    }
    nested = ff.get("form_detail")
    if isinstance(nested, Mapping):
        for k, v in nested.items():
            if k not in FORM_COLS:
                detail.setdefault(str(k), v)
    elif nested is not None:
        detail["form_detail"] = nested  # 不是字典 ⇒ 当一个普通读数键(仍是一层)
    return five, detail


def forms_adapter(
    conn: Any, trade_date: date, as_of: datetime, codes: Sequence[str]
) -> tuple[dict[str, dict[str, Any]] | None, str | None]:
    """战术事件引擎的买点形态(W2b 提供 `tactic_events.forms_asof`)· 导入不到 / 抛错 ⇒ (None, 原因)."""
    try:
        from src.fetch.tactic_events import forms_asof  # type: ignore[attr-defined,unused-ignore]
    except ImportError:
        return None, "tactic_events.forms_asof 未提供(W2b)"
    try:
        with conn.transaction():
            got = forms_asof(conn, trade_date, as_of, list(codes))
        return dict(got or {}), None
    except Exception as e:  # noqa: BLE001 · 形态读不到 ⇒ 五格 unknown(不拖垮成员表)
        return None, f"tactic_events.forms_asof 抛错 {type(e).__name__}: {e!s:.80}"


# ═════════════════════════════ 读库(≤ as_of)═════════════════════════════

_SQL_TICK_SERIES = """
SELECT code, tick_ts, price, volume, amount FROM market_snapshot_5min
WHERE trade_date = %(d)s AND tick_kind = 'regular' AND tick_ts <= %(t)s AND code = ANY(%(codes)s)
ORDER BY code, tick_ts
"""
_SQL_DAILY_BARS = """
SELECT code, trade_date, high, low, close, volume FROM (
  SELECT code, trade_date, high, low, close, volume,
         row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
  FROM daily_quotes WHERE code = ANY(%(codes)s) AND trade_date < %(d)s
) x WHERE rn <= %(n)s ORDER BY code, trade_date DESC
"""
_SQL_STRUCT = """
SELECT DISTINCT ON (code) code, ignition_price, ignition_date FROM stock_structure_price
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND asof <= %(t)s
ORDER BY code, asof DESC
"""
_SQL_EQUITY = """
SELECT trade_date, equity FROM account_equity_daily WHERE account_id = %(a)s AND trade_date < %(d)s
ORDER BY trade_date DESC LIMIT 1
"""
_SQL_STOPS = """
SELECT code, max(value) AS stop FROM trigger_ledger
WHERE code = ANY(%(codes)s) AND arm_side = 'sell' AND trigger_type = 'below' AND armed_at <= %(t)s
  AND (status = 'armed' OR (fired_at IS NOT NULL AND fired_at > %(t)s))
GROUP BY code
"""
_SQL_NIGHT_ROLES = """
SELECT object_key, fields->%(k)s AS roles FROM card_judgement
WHERE service_date = %(d)s AND kind = 'line' AND written_at <= %(t)s AND object_key = ANY(%(keys)s)
"""


def night_roles(
    conn: Any, trade_date: date, as_of: datetime, line_keys: Sequence[str]
) -> dict[str, dict[str, str]]:
    """夜里线卡写的线内角色 {线键: {码: 角色}}(读不到 / 表空 ⇒ {} · 机器排)."""
    if not line_keys:
        return {}
    try:
        with conn.transaction():
            got = _rows(
                conn,
                _SQL_NIGHT_ROLES,
                {"k": NIGHT_ROLE_KEY, "d": trade_date, "t": as_cn(as_of), "keys": list(line_keys)},
            )
    except Exception as e:  # noqa: BLE001 · 线卡读不到 ⇒ 全部机器排(只记)
        logger.warning(
            f"member_facts · 夜里线卡角色读不到 ⇒ 机器排 · {type(e).__name__}: {e!s:.80}"
        )
        return {}
    out: dict[str, dict[str, str]] = {}
    for r in got:
        pairs = _role_pairs(r.get("roles"))
        if pairs:
            out[str(r["object_key"])] = {c: v for c, v in pairs if v in ROLES and v != "unknown"}
    return out


def _role_pairs(roles: Any) -> list[tuple[str, str]]:
    """线卡 `fields.roles` ⇒ [(码, 角色)] —— 认写口存的形状:列表 `[{code, role}, …]`(`card_judgement.write_judgement` 规范化后只有这一种).

    🔴 2026-11-23 集成评审(交接边 ②):原来只认字典 `{码: 角色}`,而写口把 roles 规范成列表、非列表直接拒 ⇒ 研判场写的角色
    永远进不了成员表,`role_basis` 恒 machine(单测直接往表里种字典、绕过写口,所以没红)。字典形状照认(旧行 / 手种)。
    """
    if isinstance(roles, list):
        return [
            (str(x.get("code")), str(x.get("role")))
            for x in roles
            if isinstance(x, dict) and x.get("code") and x.get("role")
        ]
    if isinstance(roles, dict):
        return [(str(c), str(v)) for c, v in roles.items()]
    return []


def _series(
    conn: Any, d: date, t: datetime, codes: Sequence[str]
) -> dict[str, list[tuple[datetime, dict[str, Any]]]]:
    out: dict[str, list[tuple[datetime, dict[str, Any]]]] = {}
    for r in _rows(conn, _SQL_TICK_SERIES, {"d": d, "t": as_cn(t), "codes": list(codes)}):
        out.setdefault(str(r["code"]), []).append(
            (
                as_cn(r["tick_ts"]),
                {"price": r.get("price"), "volume": r.get("volume"), "amount": r.get("amount")},
            )
        )
    return out


def _daily(conn: Any, d: date, codes: Sequence[str]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in _rows(conn, _SQL_DAILY_BARS, {"d": d, "codes": list(codes), "n": ATR_LOOKBACK + 1}):
        out.setdefault(str(r["code"]), []).append(r)
    return out


# ═════════════════════════════ 构建 ═════════════════════════════


#: 盯盘面从两张榜各取前几名(线 / 簇一张、板块一张 · 强度榜与容量榜各取 · 不跨类比 · 行为表 B1 ② / D3 · B 类起步值)
SURFACE_TOP_K = 5
#: 板块对象在成员表里展示的「前排」只数(行为表 B2 ③:成员 = 全部成分 · 成员表展示按 C1 强度取前 15)
BOARD_FRONT_N = 15


def capacity_rank(
    rows: Sequence[Mapping[str, Any]], *, entry: float = 1.0, min_members: int = 5
) -> list[Mapping[str, Any]]:
    """容量榜的名次(纯函数 · 与 `line_facts._board` 同一组键:封板家数 → 成交额 → 成员数 · 成员 < 5 不上)."""
    cand = [
        r
        for r in rows
        if int(r.get("n_members") or 0) >= min_members
        and r.get("n_sealed") is not None
        and int(r["n_sealed"]) >= entry
    ]
    return sorted(
        cand,
        key=lambda r: (
            -int(r.get("n_sealed") or 0),
            -(_f(r.get("amount_yi")) or 0.0),
            -int(r.get("n_members") or 0),
            str(r.get("line_key")),
        ),
    )


# rule:readings.line_confirm_expand
# rule:rank.two_boards
def surface_objects(
    line_rows: Sequence[Mapping[str, Any]], k: int = SURFACE_TOP_K, *, capacity_entry: float = 1.0
) -> list[tuple[str, str]]:
    """盯盘面取哪些对象(纯函数 · 🔴 全盘复盘 12-03 · B1 ② / D3):两张榜(强度 · 容量)各取前 k,线 / 簇一张、板块一张各取 ⇒
    [(对象键, 对象类别)](有序去重 · 强度在前)。强度名次 = 线表这一拍落的 `board_rank`(`line_facts.assign_board_ranks` · 同一把尺);
    容量那一半的入榜线 `capacity_entry` = 真容量榜同一个滚动值 `rank.capacity_entry_sealed`(调用方取 · 批 1 评审必改 2:
    写死 1 会让盯盘面比容量榜宽)。
    🔴 不再按 `n_sealed` 降序取前 10 条原因词线(M110)。"""
    from src.fetch.line_facts import rank_board_of

    out: dict[str, str] = {}
    for rb in ("theme", "board"):
        mine = [r for r in line_rows if rank_board_of(r.get("object_kind")) == rb]
        strong = sorted(
            (r for r in mine if r.get("board_rank") is not None), key=lambda r: int(r["board_rank"])
        )
        for r in strong[: max(0, int(k))]:
            out.setdefault(str(r["line_key"]), str(r.get("object_kind") or "reason"))
        for r in capacity_rank(mine, entry=capacity_entry)[: max(0, int(k))]:
            out.setdefault(str(r["line_key"]), str(r.get("object_kind") or "reason"))
    return list(out.items())


def surface_of(
    ctx: Mapping[str, Any],
    ranked: Sequence[Mapping[str, Any]],
    n: int = STRONGEST_SURFACE_N,
    *,
    objects: Sequence[tuple[str, str]] | None = None,
) -> dict[str, dict[str, Any]]:
    """盯盘面(纯函数)⇒ {码: {surface_reason, line_key, why}} · 契约「盯盘面」原文(行为表 D3):
    两张榜上的对象(`objects` = `surface_objects` · 原因词线 ⇒ 全部成员 · 簇 ⇒ 成员线成员与核心池 · 板块 ⇒ 按强度的前排 `BOARD_FRONT_N` 只)
    ∪ 持仓所在的线 ∪ 持仓 ∪ 打法表候选池 ∪ 执行官点名 ∪ 用户提示(对象 ⇒ 整体并进 · 票 ⇒ 并票)。
    `objects` 不给(旧调用 / 两张榜排不出)⇒ 前 n 条原因词线 ∪ 这一拍建了对象的簇与板块。"""
    holdings = dict(ctx.get("holdings") or {})
    named = dict(ctx.get("named") or {})
    home_of = dict(ctx.get("home_of") or {})
    lines = dict(ctx.get("lines") or {})
    obj_members = dict(ctx.get("object_members") or {})
    board_front = dict(ctx.get("board_front") or {})
    if objects is not None:
        objs = list(objects)
    else:
        # 旧调用 / 两张榜这一拍还排不出(读数缺)⇒ 退回:前 n 条原因词线 ∪ 这一拍建了对象的簇与板块(不缩面)
        objs = [(str(r["line_key"]), "reason") for r in ranked[: max(0, int(n))]]
        kinds = dict(ctx.get("object_kinds") or {})
        objs += [
            (k, str(kinds.get(k)))
            for k in sorted(obj_members)
            if kinds.get(k) in ("board", "cluster")
        ]
    holding_lines = sorted({home_of[c] for c in holdings if c in home_of})
    out: dict[str, dict[str, Any]] = {}

    def _members_of(key: str, kind: str) -> list[str]:
        if kind == "reason":
            return sorted(lines.get(key) or {})
        if kind == "board":
            front = board_front.get(key)
            return (
                list(front)
                if front is not None
                else sorted(obj_members.get(key) or [])[:BOARD_FRONT_N]
            )
        return sorted(obj_members.get(key) or [])

    for key, kind in objs:
        reason = {"reason": "line", "board": "board"}.get(kind, "cluster_pool")
        for c in _members_of(key, kind):
            out.setdefault(
                c,
                {
                    "surface_reason": reason,
                    "line_key": key if kind == "reason" else home_of.get(c),
                    "why": "strongest" if kind == "reason" else key,
                },
            )
    for lk in holding_lines:
        for c in sorted(lines.get(lk) or {}):
            out.setdefault(c, {"surface_reason": "line", "line_key": lk, "why": "holding_line"})
    # 🔴 D3:打法表三本账的候选池(当日最新版 · 含庭追加的线级最强票)· 用户提示(当日有效 · 对象 ⇒ 整体并进 · 票 ⇒ 并票)
    for c in sorted(ctx.get("candidates") or []):
        out.setdefault(
            c, {"surface_reason": "candidate", "line_key": home_of.get(c), "why": "playbook"}
        )
    for key, kind in ctx.get("candidate_objects") or []:
        for c in _members_of(str(key), str(kind)):
            out.setdefault(
                c, {"surface_reason": "candidate", "line_key": home_of.get(c), "why": key}
            )
    for h in ctx.get("hints") or []:
        key = str(h.get("object_key") or "")
        codes = (
            _members_of(key, str(h.get("kind") or "reason"))
            if key
            else [str(x) for x in h.get("codes") or []]
        )
        for c in codes:
            out.setdefault(
                c, {"surface_reason": "user_hint", "line_key": home_of.get(c), "why": key or "票"}
            )
    for c in sorted(named):
        out[c] = {**out.get(c, {}), "surface_reason": "named", "line_key": home_of.get(c)}
    for c in sorted(holdings):
        out[c] = {**out.get(c, {}), "surface_reason": "holding", "line_key": home_of.get(c)}
    return out


def no_new_low(prices: Sequence[float | None], ticks: int = NO_NEW_LOW_TICKS) -> str:
    """近 `ticks` 拍有没有再创日内新低(纯函数 · 5 分钟一拍的价序列)⇒ yes(没再创 · 且此刻价高于日内低点)/ no / unknown(拍数不足或价缺)."""
    xs = [float(x) for x in prices if x is not None]
    if len(xs) < ticks + 1 or len(xs) != len(prices):
        return "unknown"
    before, recent = xs[:-ticks], xs[-ticks:]
    low0 = min(before)
    if min(recent) < low0:
        return "no"
    return "yes" if xs[-1] > low0 else "no"


#: 🔴 全盘复盘 12-03 · D2(M091 · M088 · M137):「不创新低」改名「回落守住」并改定义 —— 只在「今天先跌过 ∧ 守住昨日最低 ∧ 近两拍没再创
#:   日内新低」的票上成立;今天没跌过的票这一格 `n/a`(不再给涨着的票亮「止跌」)· 事件键 `no_new_low` 保留(读方多)· 显示名改「回落守住」
PULLBACK_HOLD_NAME = "回落守住"
NOT_APPLICABLE_FORM = "n/a"


def pullback_hold(
    prices: Sequence[float | None],
    *,
    day_low: float | None,
    pre_close: float | None,
    prev_low: float | None,
    ticks: int = NO_NEW_LOW_TICKS,
) -> str:
    """回落守住(纯函数 · D2):今天先跌过(盘中最低 < 昨收)∧ 现价 ≥ 昨日最低 ∧ 近两拍没再创日内新低 ⇒ yes;
    今天没跌过 ⇒ `n/a`;跌破昨日最低 / 近两拍又创新低 ⇒ no;读数缺 ⇒ unknown(不当 no)."""
    if day_low is None or pre_close is None or pre_close <= 0:
        return "unknown"
    if day_low >= pre_close:
        return NOT_APPLICABLE_FORM
    xs = [x for x in prices if x is not None]
    if prev_low is None or not xs:
        return "unknown"
    if xs[-1] < prev_low:
        return "no"
    nl = no_new_low(prices, ticks)
    return "yes" if nl == "yes" else nl


def prev_close_roles(conn: Any, ctx: Mapping[str, Any], codes: Sequence[str]) -> dict[str, str]:
    """竞价拍不判角色 ⇒ 上一交易日最后一拍成员表的角色(行为表 C2 边界 · 读不到 ⇒ {} · 角色 unknown)."""
    pd_ = ctx.get("prev_day")
    if pd_ is None or not codes:
        return {}
    try:
        with conn.transaction():
            got = _rows(
                conn,
                "SELECT DISTINCT ON (code) code, role FROM line_member_tick "
                "WHERE trade_date = %(d)s AND code = ANY(%(codes)s) ORDER BY code, tick_ts DESC",
                {"d": pd_, "codes": list(codes)},
            )
    except Exception:  # noqa: BLE001 · 读不到 ⇒ 竞价拍角色 unknown
        return {}
    return {str(r["code"]): str(r["role"]) for r in got if str(r["role"]) in ROLES_CLOSED}


# rule:holding.basket
def basket_lag(conn: Any, code: str, at: datetime) -> tuple[int | None, str]:
    """持仓票此刻落后篮子成员中位的连续拍数(C4 · 读 `holding_basket` 当前周期篮子 · 保存点)⇒ (拍数, 读不到的原因)."""
    from src.fetch.holding_basket import basket_tick, latest_basket

    try:
        with conn.transaction():
            b = latest_basket(conn, code)
            if b is None:
                return None, "这一持仓周期没有冻结的篮子"
            bt = basket_tick(conn, int(b["basket_id"]), at)
    except Exception as e:  # noqa: BLE001 · 篮子读不到 ⇒ 这一格缺(不当 0)
        return None, f"篮子读数读不到 {type(e).__name__}"
    v = bt.get("behind_ticks")
    return (int(v) if v is not None else None), str(bt.get("why") or "篮子当拍读数缺")


def ignition_anchor(
    row: dict[str, Any], ignition_day: Any, recent20: Sequence[Any], miss: dict[str, str]
) -> bool:
    """C3「涨停票照旧用点火位」(纯函数 · 就地写):近 20 个交易日内点火过且 `dist_ignition_pct` 有值 ⇒ 离这一波起点 = 离点火位."""
    if (
        row.get("dist_ignition_pct") is None
        or ignition_day is None
        or not recent20
        or ignition_day < min(recent20)
    ):
        return False
    row["dist_wave_start_pct"] = row["dist_ignition_pct"]
    row["wave_anchor_kind"] = "ignition"
    miss.pop("dist_wave_start_pct", None)
    miss.pop("wave_anchor_kind", None)
    return True


# rule:readings.cross_day
def r1203_fill(
    row: dict[str, Any],
    *,
    obj_key: str | None,
    obj_med: Mapping[str, float | None],
    cross: Mapping[str, Any] | None,
    price: float | None,
    miss: dict[str, str],
    why: dict[str, str],
) -> None:
    """C1 / C3 的成员表列(纯函数 · 就地写 `row`):`rel_obj_now_pct` = 此刻涨幅 − 所属对象成员涨幅中位(当拍 · 不读分钟线);
    跨日列 = 夜里那一版原样;`dist_wave_start_pct` / `dist_ma20_pct` / `pos20` = 此刻价对夜里的锚重算(当日部分拼上)。
    跨日读数没有 ⇒ 列空 + not_collected;沿用了前一晚 ⇒ `_why` 写「跨日读数缺 · 上一版 N 日前」。"""
    from src.fetch.cross_day_readings import now_distances

    med = obj_med.get(obj_key) if obj_key else None
    pc = row.get("pct_change")
    row["rel_obj_now_pct"] = (
        round(float(pc) - float(med), 4) if pc is not None and med is not None else None
    )
    if row["rel_obj_now_pct"] is None:
        miss["rel_obj_now_pct"] = UNKNOWN if not obj_key else NOT_COLLECTED
    if not cross:
        for col in (
            *CROSS_DAY_COLS,
            "dist_wave_start_pct",
            "dist_ma20_pct",
            "pos20",
            "cross_day_asof",
        ):
            row[col] = None
            miss[col] = NOT_COLLECTED
        why["cross_day"] = "跨日读数缺(夜里没算出 · 前一晚也没有)"
        return
    for col in CROSS_DAY_COLS:
        v = cross.get(col)
        row[col] = list(v) if col == "elastic_tags" and v is not None else v
        if row[col] is None:
            miss[col] = NOT_COLLECTED
    row.update(now_distances(cross, price))
    for col in ("dist_wave_start_pct", "dist_ma20_pct", "pos20"):
        if row.get(col) is None:
            miss[col] = NOT_COLLECTED
    row["cross_day_asof"] = cross.get("asof")
    if (cross.get("stale_td") or 0) >= 1:
        why["cross_day"] = f"跨日读数缺 · 上一版 {int(cross['stale_td']) + 1} 日前"


# rule:stop.floor_atr
def compute_member_rows(
    conn: Any,
    ctx: Mapping[str, Any],
    line_rows: Sequence[Mapping[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """盯盘面每只票一行(读 `ctx` + 补读)· 返 (行, 面的摘要) · 不写库."""
    from src.analytics.position_sizing import compute_position_size
    from src.analytics.volatility import STOP_FLOOR_ATR_K, atr_pct
    from src.core.position_format import lot_size_for, position_shares
    from src.fetch.line_facts import leader_of_line

    d: date = ctx["trade_date"]
    t: datetime = ctx["as_of"]
    if line_rows is None:
        # 同一拍的线行:表里这一拍已经建过就读表(`strongest_lines` 同一个排序)· 没建过就现算一份(不写)
        got = strongest_lines(conn, d, t, n=10**6)
        if got and got[0].get("tick_ts") is not None and as_cn(got[0]["tick_ts"]) == ctx["tick_ts"]:
            line_rows = got
        else:
            from src.fetch.line_facts import compute_line_rows

            line_rows = compute_line_rows(conn, ctx)
    # 🔴 DEC-341:线行里另有簇 / 板块对象 ⇒ 「当下最强的若干条线」只排原因词线(簇 / 板块成员另按对象并进盯盘面)
    from src.fetch.line_facts import _min_active

    # 批 1 评审建议 4:活跃成员下限与强度榜同一个滚动值(不再用常量 3)
    ranked = rank_lines(
        [r for r in line_rows if (r.get("object_kind") or "reason") == "reason"],
        min_active=_min_active(conn, t),
    )
    # 🔴 全盘复盘 12-03 · B1 ② / D3:盯盘面 = 两张榜(强度 · 容量 · 线 / 簇与板块各取前 K)上的对象 ∪ 持仓 ∪ 候选池 ∪ 点名 ∪ 用户提示
    from src.analytics.rolling_thresholds import current

    objs_on_board = surface_objects(
        line_rows,
        capacity_entry=current("rank.capacity_entry_sealed", 1.0, conn=conn, as_of=t),
    )
    surf = surface_of(ctx, ranked, objects=objs_on_board if objs_on_board else None)
    codes = sorted(surf)
    msnap = ctx["msnap"]
    quotes: dict[str, dict[str, Any]] = msnap.get("rows") or {}
    m_fresh = bool(quotes) and is_fresh(msnap.get("tick_ts"), t)
    source = str(msnap.get("source") or "no_market_snapshot")
    history = ctx["history"]
    lines = dict(ctx.get("lines") or {})
    by_line = {str(r["line_key"]): r for r in ranked}
    # 🔴 全盘复盘 12-03 · C1:每个对象此刻的成员涨幅中位(原因词线 · 簇 · 板块 · 同一拍线行)⇒ 票此刻相对所属对象
    obj_med = {
        str(r["line_key"]): _f(r.get("member_pct_median"))
        for r in line_rows
        if r.get("line_key") is not None
    }
    if not codes:
        return [], {"n_codes": 0, "lines": [r["line_key"] for r in ranked[:STRONGEST_SURFACE_N]]}
    series = _series(conn, d, t, codes)
    daily = _daily(conn, d, codes)
    struct = {
        str(r["code"]): r for r in _rows(conn, _SQL_STRUCT, {"codes": codes, "d": d, "t": as_cn(t)})
    }
    eq_rows = _rows(conn, _SQL_EQUITY, {"a": ACCOUNT, "d": d})
    equity = _f(eq_rows[0]["equity"]) if eq_rows else None
    stops = {
        str(r["code"]): _f(r.get("stop"))
        for r in _rows(conn, _SQL_STOPS, {"codes": codes, "t": as_cn(t)})
    }
    roles_night = night_roles(
        conn, d, t, sorted({v["line_key"] for v in surf.values() if v.get("line_key")})
    )
    forms, forms_err = forms_adapter(conn, d, t, codes)
    # 🔴 全盘复盘 12-03 · C1 / C3:跨日读数(夜里那一版 · 最多沿用 1 个交易日)
    from src.fetch.cross_day_readings import cross_day_for

    cross = cross_day_for(conn, codes, t)
    from src.fetch.line_facts import recent_trading_days

    recent20 = recent_trading_days(conn, d, 20)  # 新 → 旧 · C3 点火位「近 20 个交易日内」
    # 机器角色 · 首封名次(按线算一次 · 🔴 全盘复盘 12-03 · C2 闭集:前排按线内强度 · 中军 = 成交额前 2 · 板块对象同一套)
    mroles: dict[str, dict[str, str]] = {}
    cores: dict[str, set[str]] = {}
    ranks: dict[str, dict[str, int]] = {}
    rs5_of = {c: _f((cross.get(c) or {}).get("rs5_obj")) for c in codes}

    def _pcts(mem: Iterable[str]) -> dict[str, float | None]:
        return {c: (_f((quotes.get(c) or {}).get("pct_change")) if m_fresh else None) for c in mem}

    for lk in {v["line_key"] for v in surf.values() if v.get("line_key")}:
        mem = set(lines.get(lk) or {})
        snap_codes = (ctx.get("snap") or {}).get("codes") if ctx.get("snap") else None
        lc, _st = leader_of_line(mem, snap_codes, history)
        sr = seal_ranks(mem, history)
        amts = {c: _f((quotes.get(c) or {}).get("amount")) if m_fresh else None for c in mem}
        mroles[lk] = machine_roles(mem, lc, _pcts(mem), amts, rs5=rs5_of)
        cores[lk] = core_codes(mem, amts)
        ranks[lk] = sr
    for bk, mem_b in (ctx.get("object_members") or {}).items():
        if (ctx.get("object_kinds") or {}).get(bk) != "board":
            continue
        mb = {str(x) for x in mem_b}
        pb = _pcts(mb)
        amts_b = {c: _f((quotes.get(c) or {}).get("amount")) if m_fresh else None for c in mb}
        mroles[bk] = machine_roles(mb, strongest_of(mb, pb, rs5_of), pb, amts_b, rs5=rs5_of)
        cores[bk] = core_codes(mb, amts_b)
    auction_roles = prev_close_roles(conn, ctx, codes) if ctx.get("tick_kind") == "auction" else {}
    holdings = dict(ctx.get("holdings") or {})
    # 🔴 DEC-341 · 包 B1:模型角色改写(有效期内 · 机器不悄悄改回)· 核心池角色 · 簇 / 板块归属 · 归属裁定
    obj_members = dict(ctx.get("object_members") or {})
    obj_kinds = dict(ctx.get("object_kinds") or {})
    cluster_of_code: dict[str, str] = {}
    board_keys: dict[str, list[str]] = {}
    for k, mem in obj_members.items():
        for x in mem:
            if obj_kinds.get(k) == "cluster":
                cluster_of_code.setdefault(x, k)
            elif obj_kinds.get(k) == "board":
                board_keys.setdefault(x, []).append(k)
    pool_role: dict[str, tuple[str, str]] = {}
    for _ck, prow in (ctx.get("pool_roles") or {}).items():
        for x, role, src in prow:
            pool_role.setdefault(x, (role, src))
    try:
        from src.db.line_state_ruling import effective_role_rulings

        with conn.transaction():
            role_rul = effective_role_rulings(
                conn,
                {v["line_key"] for v in surf.values() if v.get("line_key")} | set(obj_members),
                t,
            )
    except Exception:  # noqa: BLE001 · 角色改写读不到 ⇒ 按夜里 / 机器
        role_rul = {}
    homes = dict(ctx.get("homes") or {})
    out: list[dict[str, Any]] = []
    for c in codes:
        s = surf[c]
        lk = s.get("line_key")
        miss: dict[str, str] = {}
        why: dict[str, str] = {}  # cell_missing['_why'](列 → 一句原因)
        q = quotes.get(c) if m_fresh else None
        row: dict[str, Any] = {
            "trade_date": d,
            "tick_ts": ctx["tick_ts"],
            "code": c,
            "line_key": lk,
            "surface_reason": s["surface_reason"],
            "source": str((q or {}).get("source") or source),
        }
        # 身份
        ck_c = cluster_of_code.get(c)
        row["cluster_key"] = ck_c
        row["board_keys"] = sorted(board_keys.get(c, [])) or None
        h = homes.get(c)
        hsrc = str(getattr(h, "source", "") or "")
        row["home_ruling_id"] = (
            int(hsrc.split("#", 1)[1]) if hsrc.startswith("stock_line_ruling#") else None
        )
        row["home_rejudge_due"] = bool(str(getattr(h, "pending", "") or "").startswith("待重判"))
        mr = role_rul.get((lk or "", c)) or (role_rul.get((ck_c, c)) if ck_c else None)
        # 🔴 C2:角色只出闭集(龙头 · 前排 · 中军 · 跟风 · unknown)· 写的是 elastic / catch_up 的 ⇒ 不用它(回到机器)
        if mr and str(mr["role"]) not in ROLES_CLOSED:
            mr = None
        bk0 = (row.get("board_keys") or [None])[0]
        role_obj = lk or bk0
        if auction_roles:
            # 竞价拍不判角色 · 沿用上一交易日收盘那一拍
            row["home_basis"] = (lines.get(lk) or {}).get(c) if lk else None
            row["role"] = auction_roles.get(c, "unknown")
            row["role_basis"] = "machine" if row["role"] != "unknown" else None
            why["role"] = "竞价拍不判角色 · 沿用上一交易日收盘"
            if not lk:
                miss["line_key"] = UNKNOWN
        elif mr:
            row["role"], row["role_basis"] = str(mr["role"]), "model"
            row["home_basis"] = (lines.get(lk) or {}).get(c) if lk else None
        elif lk:
            row["home_basis"] = (lines.get(lk) or {}).get(c)
            nr = (roles_night.get(lk) or {}).get(c)
            if nr and nr in ROLES_CLOSED:
                row["role"], row["role_basis"] = nr, "night"
            elif c in pool_role and pool_role[c][1] == "model" and pool_role[c][0] in ROLES_CLOSED:
                row["role"], row["role_basis"] = pool_role[c][0], "pool"
            else:
                row["role"] = (mroles.get(lk) or {}).get(c, "unknown")
                row["role_basis"] = "machine" if row["role"] != "unknown" else None
        elif c in pool_role and pool_role[c][0] in ROLES_CLOSED:
            row["home_basis"] = None
            row["role"], row["role_basis"] = pool_role[c][0], "pool"
            miss["line_key"] = UNKNOWN
        elif bk0 and bk0 in mroles:
            # 不涨停的强票经板块进来(没有归属线)⇒ 角色按它所在板块对象排
            row["home_basis"] = None
            row["role"] = mroles[bk0].get(c, "unknown")
            row["role_basis"] = "machine" if row["role"] != "unknown" else None
            miss["line_key"] = UNKNOWN
        else:
            row["home_basis"] = None
            row["role"], row["role_basis"] = "unknown", None
            miss["line_key"] = UNKNOWN
        row["is_core"] = (c in cores[role_obj]) if role_obj in cores else None
        if row["home_basis"] is None:
            miss["home_basis"] = UNKNOWN
        if row["role_basis"] is None:
            miss["role_basis"] = UNKNOWN
        # 位置
        px = _f((q or {}).get("price"))
        pre = _f((q or {}).get("pre_close"))
        row["pct_change"] = _f((q or {}).get("pct_change"))
        from src.fetch.line_facts import valid_limit_up

        up = valid_limit_up(q) if q else None
        row["dist_to_limit_pct"] = _pct(up, px)
        line_med = _f((by_line.get(lk or "") or {}).get("member_pct_median"))
        row["rel_to_line_pct"] = (
            round(row["pct_change"] - line_med, 4)
            if row["pct_change"] is not None and line_med is not None
            else None
        )
        row["dist_vwap_pct"] = _pct(px, vwap_of(q or {}))
        row["dist_prev_close_pct"] = _pct(px, pre)
        st = struct.get(c)
        ig = _f((st or {}).get("ignition_price"))
        row["dist_ignition_pct"] = _pct(px, ig)
        for col in (
            "pct_change",
            "dist_to_limit_pct",
            "rel_to_line_pct",
            "dist_vwap_pct",
            "dist_prev_close_pct",
        ):
            if row[col] is None:
                miss[col] = NOT_COLLECTED
        if row["dist_to_limit_pct"] is None and q and px and up is None:
            miss["dist_to_limit_pct"] = NOT_APPLICABLE  # 回修 8:今天没有涨停板(涨停价空 / 无效)
        if row["dist_ignition_pct"] is None:
            miss["dist_ignition_pct"] = (
                NOT_APPLICABLE if st is not None and ig is None and px else NOT_COLLECTED
            )
        row["seal_rank"] = (ranks.get(lk or "") or {}).get(c)
        if row["seal_rank"] is None:
            miss["seal_rank"] = NO_EVENT
        # 可买性
        row["buyability"] = buyability_of(q, history.get(c) or (), t, series.get(c) or [])
        # 分时
        ser = series.get(c) or []
        row["min_above_vwap"] = minutes_above_vwap(ser) if q else None
        hi = _f((q or {}).get("high"))
        row["drawdown_from_high_pct"] = (
            round((hi - px) / hi * 100.0, 4)
            if hi is not None and hi > 0 and px is not None
            else None
        )
        bars = daily.get(c) or []
        vols = [_f(b.get("volume")) for b in bars[:AVG_VOL_LOOKBACK_TD]]
        vols_ok = [v for v in vols if v is not None and v > 0]
        avg_vol = sum(vols_ok) / len(vols_ok) if vols_ok else None
        seg: float | None = None
        if q and avg_vol and len(ser) >= 1:
            v1 = _f(ser[-1][1].get("volume"))
            t0 = ser[-2][0] if len(ser) >= 2 else None
            v0 = _f(ser[-2][1].get("volume")) if len(ser) >= 2 else 0.0
            share = window_share(t0, ser[-1][0])
            if v1 is not None and v0 is not None and share > 0 and v1 >= v0:
                seg = round((v1 - v0) / (avg_vol * share), 4)
        row["seg_vol_ratio"] = seg
        for col in ("min_above_vwap", "drawdown_from_high_pct", "seg_vol_ratio"):
            if row[col] is None:
                miss[col] = NOT_COLLECTED
        # 同刻累计量比(W2a 组 6 · 回修 7:口径写进迁移 0342 加的 cum_vol_ratio_basis 列 · cell_missing 只留 _why 一个保留键)
        cv, cbasis = (
            stock_same_time_ratio(c, q, ctx.get("same_time") or {}, msnap.get("tick_ts"))
            if q
            else (None, None)
        )
        row["cum_vol_ratio_same_time"] = cv
        row["cum_vol_ratio_basis"] = str(cbasis) if cv is not None else None
        if cv is None:
            miss["cum_vol_ratio_same_time"] = miss["cum_vol_ratio_basis"] = NOT_COLLECTED
        # 买点摘要
        detail: dict[str, Any] = {}
        if forms is None:
            for col in FORM_COLS:
                row[col] = "unknown"
                miss[col] = NOT_COLLECTED
                why[col] = str(forms_err)  # 原因进 _why · form_detail 只放读数键(追加 ②)
        else:
            five, detail = split_forms((forms or {}).get(c))
            row.update(five)
        if t.time() < TAIL_FROM:
            row["form_tail"] = None
            miss["form_tail"] = NOT_APPLICABLE
        # 🔴 全盘复盘 12-03 · D2:回落守住(原「不创新低」· 列名 / 事件键照旧)—— 今天先跌过才判 · 没跌过 ⇒ n/a
        prev_bars = daily.get(c) or []
        prev_bar = prev_bars[0] if prev_bars else None
        row["form_no_new_low"] = pullback_hold(
            [_f(v.get("price")) for _ts, v in series.get(c) or []],
            day_low=_f((q or {}).get("low")),
            pre_close=_f((q or {}).get("pre_close")),
            prev_low=_f((prev_bar or {}).get("low")),
        )
        if row["form_no_new_low"] == "unknown":
            miss["form_no_new_low"] = NOT_COLLECTED
        row["form_detail"] = detail
        # 仓位
        lot_min, _step = lot_size_for(c)
        row["lot_amount"] = round(px * lot_min, 2) if px else None
        atr = atr_pct(bars) if len(bars) >= 2 else None
        size_cap: int | None = None
        if px and equity and atr:
            ps = compute_position_size(
                rr=None, stop_distance_pct=round(STOP_FLOOR_ATR_K * atr, 4), probe=False
            )
            size_cap = (
                position_shares(c, ps.solo_size, px, equity) if ps.solo_size is not None else None
            )
        row["size_cap_shares"] = size_cap
        n_tr = len(bars) - 1
        if size_cap is not None and n_tr < ATR_LOOKBACK:
            # 回修 9:ATR 不足 20 根照算(volatility.atr_pct 用现有的)⇒ 写明用了几根(偏少 ⇒ 止损宽度偏窄 · 上限偏大)
            why["size_cap_shares"] = f"ATR 只用了 {n_tr} 根真实波幅(不足 {ATR_LOOKBACK})"
        for col in ("lot_amount", "size_cap_shares"):
            if row[col] is None:
                miss[col] = NOT_COLLECTED
        if c in holdings:
            row["effective_stop"] = stops.get(c)
            if row["effective_stop"] is None:
                miss["effective_stop"] = NOT_COLLECTED
        else:
            row["effective_stop"] = None
            miss["effective_stop"] = NOT_APPLICABLE
        # 🔴 全盘复盘 12-03 · C1 / C3:相对所属对象(当拍)· 跨日读数(夜里那一版)· 距离类按此刻价对夜里的锚重算
        r1203_fill(
            row,
            obj_key=(lk or row.get("cluster_key") or ((row.get("board_keys") or [None])[0])),
            obj_med=obj_med,
            cross=cross.get(c),
            price=px,
            miss=miss,
            why=why,
        )
        # C3:涨停票照旧用点火位(近 20 个交易日内点火过 ⇒ 离这一波起点 = 离点火位 · 与 `dist_ignition_pct` 同一个数)
        ignition_anchor(row, (st or {}).get("ignition_date"), recent20, miss)
        # 🔴 全盘复盘 12-03 · C4:持仓票当日落后篮子成员中位且没收回的连续拍数(`holding_basket.basket_tick` · 不新取分钟线)
        if c in holdings:
            lag, lag_why = basket_lag(conn, c, t)
            row["lag_basket_ticks"] = lag
            if lag is None:
                miss["lag_basket_ticks"] = NOT_COLLECTED
                why["lag_basket_ticks"] = lag_why
        else:
            row["lag_basket_ticks"] = None
            miss["lag_basket_ticks"] = NOT_APPLICABLE
        row["cell_missing"] = {k: miss[k] for k in NULLABLE_COLUMNS if k in miss}
        for col in R1203_COLUMNS:
            if row.get(col) is None:
                row["cell_missing"][col] = miss.get(col, UNKNOWN)
        for col in NULLABLE_COLUMNS:
            if row.get(col) is None and col not in row["cell_missing"]:
                row["cell_missing"][col] = UNKNOWN
        if why:
            row["cell_missing"][WHY_KEY] = why
        # W2a 组 7:这只票这一拍的行情是应急口给的 ⇒ 字典里 emergency: no 的格写空 + 「应急口无此数」
        apply_emergency(
            row,
            "stock",
            (*NULLABLE_COLUMNS, "role", "buyability"),
            enum_unknown={
                **dict.fromkeys(FORM_COLS, "unknown"),
                "role": "unknown",
                "buyability": "unknown",
            },
        )
        out.append(row)
    # 读数表 line 桶(分钟线圈 · 形态圈归路 B)照旧取 `rank_lines` 前 N 条(与 `watch_surface.minute_universe_parts` 同一个取法 ·
    #   `rank_lines` 已换成强度榜同一把尺 · 圈的大小不扩 · M145)
    top = [str(r["line_key"]) for r in ranked[:STRONGEST_SURFACE_N]]
    amounts = {c: _f((quotes.get(c) or {}).get("amount")) if m_fresh else None for c in codes}
    summary = {
        "n_codes": len(out),
        "lines": top,
        "forms_missing": forms_err,
        "line_bucket": line_bucket_codes(out, top, amounts),
    }
    return out, summary


def line_bucket_codes(
    rows: Sequence[Mapping[str, Any]],
    top_lines: Sequence[str],
    amounts: Mapping[str, float | None],
    per_line: int = LINE_BUCKET_PER_LINE,
) -> list[str]:
    """读数表 `line` 桶(纯函数 · 回修 4):`top_lines`(当下最强的那几条)每条线按角色序取前 `per_line` 只 ——
    龙头 → 前排 → 中军 → 其余;同角色按首封名次(没封过排后)、再按累计成交额降序、再按码。
    返回**有序**去重的码:按 `top_lines` 的强弱序一条线一条线排,线内按上面的角色序(`watch_surface.minute_universe` 的线那一段)."""
    by: dict[str, list[Mapping[str, Any]]] = {}
    for r in rows:
        lk = r.get("line_key")
        if lk in top_lines:
            by.setdefault(str(lk), []).append(r)
    out: dict[str, None] = {}
    for lk in top_lines:
        lst = sorted(
            by.get(lk) or [],
            key=lambda r: (
                ROLE_ORDER.get(str(r.get("role")), 3),
                r.get("seal_rank") if r.get("seal_rank") is not None else 10**6,
                -(amounts.get(str(r["code"])) or 0.0),
                str(r["code"]),
            ),
        )
        for r in lst[: max(0, int(per_line))]:
            out.setdefault(str(r["code"]), None)
    return list(out)


_SQL_UPSERT = (
    f"INSERT INTO {TABLE} ({', '.join(COLUMNS)}, built_at) VALUES ("
    + ", ".join(f"%({c})s" for c in COLUMNS)
    + ", now()) ON CONFLICT (trade_date, tick_ts, code) DO UPDATE SET "
    + ", ".join(
        f"{c} = EXCLUDED.{c}" for c in COLUMNS if c not in ("trade_date", "tick_ts", "code")
    )
    + ", built_at = now()"
)


def upsert_member_ticks(conn: Any, rows: Sequence[Mapping[str, Any]]) -> int:
    """幂等写 `line_member_tick`(同一拍同一票覆盖)· 返行数 · 不 commit."""
    if not rows:
        return 0
    params = []
    for r in rows:
        p = {c: r.get(c) for c in COLUMNS}
        for c in _JSON_COLS:
            p[c] = json.dumps(p[c] or {}, ensure_ascii=False, default=str)
        params.append(p)
    with conn.cursor() as cur:
        cur.executemany(_SQL_UPSERT, params)
    return len(params)


def front_summary(rows: Sequence[Mapping[str, Any]], per_line: int = 8) -> list[dict[str, Any]]:
    """回放摘要「成员表前排」(SUMMARY_KEYS['members_front'])· 每条线龙头 / 前排 / 中军至多 `per_line` 只(按首封名次,再按码)."""
    keep = (
        "code",
        "line_key",
        "role",
        "role_basis",
        "buyability",
        "pct_change",
        "seal_rank",
        "dist_vwap_pct",
    )
    by: dict[str, list[Mapping[str, Any]]] = {}
    for r in rows:
        if r.get("role") in ("leader", "front", "core") and r.get("line_key"):
            by.setdefault(str(r["line_key"]), []).append(r)
    out: list[dict[str, Any]] = []
    for lk in sorted(by):
        lst = sorted(by[lk], key=lambda r: (r.get("seal_rank") or 10**6, str(r.get("code"))))
        out += [{k: r.get(k) for k in keep} for r in lst[:per_line]]
    return out


def build_member_ticks(
    conn: Any,
    trade_date: date,
    as_of: datetime,
    *,
    persist: bool = True,
    ctx: Mapping[str, Any] | None = None,
    line_rows: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """截至 `as_of` 这一拍的线内成员表(W0-SPEC §1.4 下半)⇒ {tick_ts, rows, members_front, surface, written}.

    `ctx` = `line_facts.load_context` 的结果(读数作业同一份,不重读)· `line_rows` = 同一拍刚算出的线行(给了就按它排最强线;
    不给 ⇒ `line_tick_5min` 里这一拍已建过就读它(`strongest_lines`),没建过就现算一份不写)· 排序都是 `rank_lines`。
    `persist=True` ⇒ 写自己的表。"""
    from src.fetch.line_facts import load_context

    c = ctx if ctx is not None else load_context(conn, trade_date, as_of)
    if "object_members" not in c and isinstance(c, dict):
        from src.fetch.line_facts import attach_objects

        attach_objects(conn, c)
    rows, summary = compute_member_rows(conn, c, line_rows)
    written = upsert_member_ticks(conn, rows) if persist else 0
    return {
        "tick_ts": c["tick_ts"],
        "rows": rows,
        "members_front": front_summary(rows),
        "surface": summary,
        "line_bucket": list(summary.get("line_bucket") or []),
        "written": written,
    }


__all__ = [
    "LINE_BUCKET_PER_LINE",
    "line_bucket_codes",
    "split_forms",
    "COLUMNS",
    "FORM_COLS",
    "NIGHT_ROLE_KEY",
    "NULLABLE_COLUMNS",
    "CROSS_DAY_COLS",
    "R1203_COLUMNS",
    "RESEAL_WINDOW_MIN",
    "ROLES_CLOSED",
    "r1203_fill",
    "ROLE_CORE_N",
    "buyability_of",
    "build_member_ticks",
    "compute_member_rows",
    "forms_adapter",
    "front_summary",
    "CORE_TOP_N",
    "FRONT_TOP_SHARE",
    "core_codes",
    "basket_lag",
    "ignition_anchor",
    "machine_roles",
    "prev_close_roles",
    "strength_ranks",
    "strongest_of",
    "minutes_above_vwap",
    "night_roles",
    "PULLBACK_HOLD_NAME",
    "pullback_hold",
    "reseal_at",
    "seal_ranks",
    "BOARD_FRONT_N",
    "SURFACE_TOP_K",
    "capacity_rank",
    "surface_objects",
    "surface_of",
    "upsert_member_ticks",
    "vwap_of",
    "window_share",
]


def replay_build(conn: Any, trade_date: date, as_of: datetime) -> dict[str, Any]:
    """回放登记用(`scripts/replay/builders.py` · `w2a.members`):同 `build_member_ticks`,只回摘要键 `members_front` 与面的摘要."""
    res = build_member_ticks(conn, trade_date, as_of)
    return {
        "members_front": res["members_front"],
        "surface": res["surface"],
        "tick_ts": res["tick_ts"],
        "written": res["written"],
    }
