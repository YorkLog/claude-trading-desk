"""记分卡的纯函数(派工单 E2 · 规则 `score.four_scorecards` · `meta.no_observation_no_backstop` · DEC-341).

🔴 记分卡是**读数,不是开关**(用户 2026-11-26 拍板):本模块的任何一个数都不被任何闸、任何档位、任何仓位公式读;
不写「连亏 N 次自动收紧」「命中率低于 X 自动关」「样本不足先不出」—— 样本少就印 n 少;每个比率都印分子分母与样本数;
同一天多只票的比率按交易日聚类(`n_days` = 有效样本的量级)· 没到期的格印「未到期」不印 0。

本模块只有纯函数(0 DB):分布统计 · 尺子清单 · 尺子发出的判定 · 「这把尺最近准不准」那一句 · 复核点裁了什么的归类 ·
止损类别 · 若按上限买 · 三本账读得到吗那一行。取数与落表在 `src/fetch/scorecards_job.py`。
"""

# rule:meta.no_observation_no_backstop(模块头:记分卡只是读数 · 不被任何闸 / 档位 / 仓位读 · 不设自动缩放 · 不设连亏兜底)
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

# ── 尺子清单(第一段 = 成员表里现有的五把形态尺 · 读数字典「形态」类的键)──────────────────────

#: 尺子 → (成员表列, 人话名, 场合一句)。第二段再接:可买性 · 线内角色 · 龙头认定 · 线状态四类 · 主体画像 · 强手成本 · 一致看多形态 ·
#: 红旗 · 环境档信号 · 归属线 · 群体基率 · 点火位 · 散户接盘度(主稿柱 8 那十九把 · 逐把在不在写在回执)
RULERS: dict[str, tuple[str, str, str]] = {
    "stock.form_absorb": (
        "form_absorb",
        "承接",
        "成员表里这只票这一拍「承接」成立且这一拍买得到(开着 / 回封窗)",
    ),
    "stock.form_breakout": (
        "form_breakout",
        "突破",
        "成员表里这只票这一拍「突破(半路)」成立且这一拍买得到",
    ),
    "stock.form_weak_to_strong": (
        "form_weak_to_strong",
        "弱转强",
        "成员表里这只票这一拍「弱转强」成立且这一拍买得到",
    ),
    "stock.form_reseal": (
        "form_reseal",
        "回封",
        "成员表里这只票这一拍「回封」成立且这一拍在回封窗 / 开着(价记涨停价)",
    ),
    "stock.form_tail": (
        "form_tail",
        "尾盘确认",
        "成员表里这只票这一拍「尾盘确认」成立且这一拍买得到(14:30 之后才判)",
    ),
}
#: 尺子发出时那一拍要「买得到」(成员表 buyability)
BUYABLE_STATES: tuple[str, ...] = ("open", "reseal_window")
#: 之后第几拍(线表 5 分钟一拍 ⇒ 15 分钟 · B 类起步值 · 只是读数的口径,不进任何判定)
AFTER_N_TICKS = 3
#: 两个窗(与 `meta.rolling_thresholds` 的短窗 / 长窗同一对)
WINDOWS_TD: tuple[int, ...] = (20, 120)
#: 记分卡印的四个时点(列名 → 人话)
HORIZONS: tuple[tuple[str, str, str], ...] = (
    ("after_n", "ret_after_n", f"之后 {AFTER_N_TICKS} 拍"),
    ("close", "ret_to_close", "到收盘"),
    ("o1", "ret_to_o1", "次日开"),
    ("c1", "ret_to_c1", "次日收"),
)
#: 别的包可能怎么叫一把尺(事件名 / 入场类别 / 短名)⇒ 读数字典键
RULER_ALIASES: dict[str, str] = {
    "absorb": "stock.form_absorb",
    "absorb_held": "stock.form_absorb",
    "breakout_start": "stock.form_breakout",
    "reseal_window": "stock.form_reseal",
    "form_absorb": "stock.form_absorb",
    "breakout": "stock.form_breakout",
    "breakout_midway": "stock.form_breakout",
    "form_breakout": "stock.form_breakout",
    "weak_to_strong": "stock.form_weak_to_strong",
    "form_weak_to_strong": "stock.form_weak_to_strong",
    "reseal": "stock.form_reseal",
    "form_reseal": "stock.form_reseal",
    "tail": "stock.form_tail",
    "tail_confirm": "stock.form_tail",
    "form_tail": "stock.form_tail",
}


def ruler_key(form: Any) -> str | None:
    """一把尺的读数字典键(纯函数):认字典键本身 · 成员表列名 · 事件名 / 入场类别短名 · 认不出 ⇒ None."""
    s = str(form or "").strip()
    if not s:
        return None
    if s in RULERS:
        return s
    return RULER_ALIASES.get(s) or RULER_ALIASES.get(s.removeprefix("stock."))


# rule:score.four_scorecards
def first_fires(
    rows: Iterable[Mapping[str, Any]], rulers: Mapping[str, tuple[str, str, str]] = RULERS
) -> dict[tuple[str, str], dict[str, Any]]:
    """一天成员表各拍 ⇒ 每把尺每只票第一次发出的那一拍(纯函数 · rows 须按 tick_ts 升序):这一拍这把尺 'yes' 且买得到 ⇒ {(尺, 码): 那一行}.

    同一只票挂在几条线上 ⇒ 取最早那一拍(一票一天一把尺算一次)。"""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for r in rows:
        if str(r.get("buyability") or "") not in BUYABLE_STATES:
            continue
        code = str(r.get("code") or "")
        if not code:
            continue
        for key, (col, _zh, _scene) in rulers.items():
            if str(r.get(col) or "") == "yes" and (key, code) not in out:
                out[(key, code)] = dict(r)
    return out


def _q(xs: list[float], p: float) -> float:
    """线性插值分位(xs 已排序 · 非空)."""
    if len(xs) == 1:
        return xs[0]
    pos = (len(xs) - 1) * p
    lo = int(pos)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def dist(values: Iterable[Any]) -> dict[str, Any]:
    """一组收益(小数)的分布(纯函数):{n, median, p25, p75, mean, up_share} · 一个都没有 ⇒ n=0 其余 None(不是 0)."""
    xs = sorted(float(v) for v in values if v is not None and float(v) == float(v))
    if not xs:
        return {"n": 0, "median": None, "p25": None, "p75": None, "mean": None, "up_share": None}
    return {
        "n": len(xs),
        "median": round(_q(xs, 0.5), 6),
        "p25": round(_q(xs, 0.25), 6),
        "p75": round(_q(xs, 0.75), 6),
        "mean": round(sum(xs) / len(xs), 6),
        "up_share": round(sum(1 for x in xs if x > 0) / len(xs), 4),
    }


def horizon_block(
    events: Sequence[Mapping[str, Any]], col: str, matured: Iterable[bool]
) -> dict[str, Any]:
    """一个时点的分布(纯函数):只算到期的事件(`matured` 与 events 一一对应)· 没到期的数 pending · 到期样本的交易日数 n_days."""
    mats = list(matured)
    ok = [e for e, m in zip(events, mats, strict=True) if m]
    pending = sum(1 for m in mats if not m)
    d = dist(e.get(col) for e in ok)
    d["pending"] = pending
    d["n_days"] = len({str(e.get("trade_date")) for e in ok if e.get(col) is not None})
    return d


def _pct(v: Any) -> str:
    return "—" if v is None else f"{float(v) * 100:+.2f}%"


# rule:score.four_scorecards
def recent_text(row: Mapping[str, Any] | None) -> str | None:
    """「这把尺最近准不准」那一句(纯函数 · 印在事件行 / 读数旁边)· 没有记分行 ⇒ None(不印).

    例:「近 20 日 承接:发出 17 次(3 个交易日 · 9 只)· 之后 3 拍中位 +0.40%(n 17)· 到收盘中位 +1.10%(n 16 · 上涨 69%)·
    次日收中位 −0.40%(n 12 · 未到期 4)· 读数不是闸」"""
    if not row:
        return None
    key = str(row.get("ruler") or "")
    zh = RULERS.get(key, ("", key, ""))[1] or key
    hz = row.get("horizons") if isinstance(row.get("horizons"), Mapping) else {}
    parts = [
        f"近 {row.get('window_td')} 日 {zh}:发出 {row.get('n_fired', 0)} 次({row.get('n_days', 0)} 个交易日 · {row.get('n_codes', 0)} 只)"
    ]
    for name, _col, label in HORIZONS:
        h = (hz or {}).get(name) or {}
        n = int(h.get("n") or 0)
        pend = int(h.get("pending") or 0)
        if n == 0 and pend == 0:
            continue
        s = f"{label}中位 {_pct(h.get('median'))}(n {n}"
        if name == "close" and h.get("up_share") is not None:
            s += f" · 上涨 {float(h['up_share']):.0%}"
        if pend:
            s += f" · 未到期 {pend}"
        parts.append(s + ")")
    return " · ".join(parts) + " · 读数不是闸"


# ── 复核点裁了什么 · 止损类别 ─────────────────────────────────────────

#: 复核点到了之后裁了什么(E2-3 · 四选一 + 没裁也没代卖)
REVIEW_OUTCOMES: tuple[str, ...] = ("no_sell", "trim", "exit", "unruled_fallback", "unruled_open")
REVIEW_OUTCOME_ZH: dict[str, str] = {
    "no_sell": "不卖",
    "trim": "减",
    "exit": "走",
    "unruled_fallback": "没裁兜底",
    "unruled_open": "没裁也没代卖",
}
#: 卖出动作:trim = 减;sell / clear = 走(sell 按「这一张卖光」口径归走 · 回执写明)
_TRIM_ACTIONS: tuple[str, ...] = ("trim",)
_EXIT_ACTIONS: tuple[str, ...] = ("sell", "clear")


def review_outcome(verdict: Any, directive_action: Any, auto_sold: bool) -> str:
    """复核点(到价行)之后裁了什么(纯函数):暂不卖 ⇒ 不卖 · 裁卖 ⇒ 那张指令 trim = 减 / sell · clear = 走 ·
    没裁 ⇒ 机器照腿代卖了 = 没裁兜底 · 没代卖 = 没裁也没代卖."""
    v = str(verdict or "").strip()
    a = str(directive_action or "").strip()
    if v == "hold":
        return "no_sell"
    if v == "sell" or a:
        if a in _TRIM_ACTIONS:
            return "trim"
        if a in _EXIT_ACTIONS or v == "sell":
            return "exit"
    if auto_sold:
        return "unruled_fallback"
    return "unruled_open"


#: 到价行 → 出场类别(包 C 起到价行 `facts.category` 写明;没写的旧行按腿名认)
STOP_CATEGORIES: tuple[str, ...] = ("review_point", "structure_stop", "disaster_stop")
_LEGACY_STRUCTURE_LEGS: tuple[str, ...] = ("conditional_exit", "intraday_stop")


def exit_category(
    facts: Mapping[str, Any] | None, leg: Any, leg_kind: Any
) -> tuple[str | None, bool]:
    """到价行的出场类别(纯函数)⇒ (类别 | None, 是不是按旧腿名推的):`facts.category` 优先 ·
    旧行 `disaster_stop` 腿 = 灾难止损 · `conditional_exit` / `intraday_stop` 的保护腿 = 结构止损 · 兑现腿 = 复核点."""
    cat = str((facts or {}).get("category") or "")
    if cat in STOP_CATEGORIES:
        return cat, False
    lg, lk = str(leg or ""), str(leg_kind or "")
    if lg == "disaster_stop":
        return "disaster_stop", True
    if lk in ("realize", "take_profit") or lg in ("realize", "take_profit"):
        return "review_point", True
    if lg in _LEGACY_STRUCTURE_LEGS and lk in ("protect", ""):
        return "structure_stop", True
    return None, True


# ── 若按上限买(R-1124-01)────────────────────────────────────────────


# rule:score.four_scorecards
def cap_compare(buys: Sequence[Mapping[str, Any]], *, ret_col: str = "ret_to_c1") -> dict[str, Any]:
    """若按上限买的并排读数(纯函数):每笔 实际股数 × 成交价 × 收益 对 上限股数 × 成交价 × 收益 · 上限读不到 / 收益没到期的笔不进合计.

    ⇒ {n, n_cap_known, n_matured, actual_pnl, cap_pnl, ratio_median(实际 ÷ 上限), horizon}"""
    known = [b for b in buys if b.get("cap_shares") and b.get("shares")]
    ratios = sorted(
        float(b["shares"]) / float(b["cap_shares"]) for b in known if float(b["cap_shares"]) > 0
    )
    mat = [b for b in known if b.get(ret_col) is not None and b.get("fill_price") is not None]
    act = sum(float(b["shares"]) * float(b["fill_price"]) * float(b[ret_col]) for b in mat)
    cap = sum(float(b["cap_shares"]) * float(b["fill_price"]) * float(b[ret_col]) for b in mat)
    return {
        "n": len(buys),
        "n_cap_known": len(known),
        "n_matured": len(mat),
        "actual_pnl": round(act, 2) if mat else None,
        "cap_pnl": round(cap, 2) if mat else None,
        "ratio_median": round(_q(ratios, 0.5), 4) if ratios else None,
        "horizon": ret_col,
    }


# ── 三本账读得到吗(E2-5 · 台账 #1317)────────────────────────────────

#: 四本(指令账 · 放过账 · 主动出手答复 · 登记条件)· 顺序 = 日报那一行的顺序
BOOKS_ORDER: tuple[tuple[str, str, str], ...] = (
    ("directives", "指令账", "行"),
    ("passes", "放过账", "行"),
    ("initiative", "出手答复", "个"),
    ("conditions", "条件", "条"),
)


def books_health_line(health: Mapping[str, Any] | None, *, who: str = "") -> str:
    """日报那一段的第一行(纯函数):任一本读不到 ⇒ 🔴 开头点名哪一本读不到(不印成 0)· 读到了 ⇒「指令账 n 行 · 放过账 m 行 · 出手答复 k 个 · 条件 j 条」."""
    h = dict(health or {})
    if not h:
        return f"🔴 {who}三本账读不到:一本都没核(读口本身失败)—— 下面的数不可信 · 不是 0"
    bad = [
        (name, (h.get(k) or {}).get("error"))
        for k, name, _u in BOOKS_ORDER
        if (h.get(k) or {}).get("n") is None
    ]
    ok = [
        f"{name} {int((h.get(k) or {})['n'])} {u}"
        for k, name, u in BOOKS_ORDER
        if (h.get(k) or {}).get("n") is not None
    ]
    if bad:
        return (
            f"🔴 {who}读不到:"
            + " · ".join(f"{name}({str(err or '读不到')[:80]})" for name, err in bad)
            + " —— 下面各段里这几本的数不可信 · 不是 0"
            + (f" · 读到的:{' · '.join(ok)}" if ok else "")
        )
    return f"{who}" + " · ".join(ok)


# ══ 第二段 · 记分卡 ① ② ④ 与补 1 / 补 2 / 补 5 / 补 6 的纯函数 ══════════════════════════════════

# ── 补 1 · 尺子分得开 / 分不开(判据五件登常数 · 只是读数 · 不进任何闸)──

#: 两组(发出的 vs 同场合没发出的 · 或标签两组)各至少几个交易日才判(按交易日聚类 · 一天一个样本)
SEPARABLE_MIN_DAYS = 3
#: 两组日均值之差至少是差的标准误的几倍才算「分得开」
SEPARABLE_Z = 2.0


def day_means(rows: Iterable[Mapping[str, Any]], col: str) -> list[float]:
    """一组事件按交易日聚类 ⇒ 每天一个均值(纯函数 · 同一天多只票只算一个有效样本)."""
    by: dict[str, list[float]] = {}
    for r in rows:
        v = r.get(col)
        if v is None:
            continue
        try:
            x = float(v)
        except (TypeError, ValueError):
            continue
        if x != x:
            continue
        by.setdefault(str(r.get("trade_date")), []).append(x)
    return [sum(v) / len(v) for v in by.values() if v]


def separable(a: Sequence[float], b: Sequence[float]) -> dict[str, Any]:
    """两组日均值分不分得开(纯函数)⇒ {verdict: separable / not_separable / insufficient, diff, se, z, n_a, n_b}.

    diff = 均值 a − 均值 b · se = √(var_a / n_a + var_b / n_b)(样本方差)· |z| ≥ SEPARABLE_Z ⇒ 分得开;
    任一组不足 SEPARABLE_MIN_DAYS 天 ⇒ insufficient(样本少 · 照印 n · 读法上与「分不开」同样只作背景)。"""
    na, nb = len(a), len(b)
    out: dict[str, Any] = {"n_a": na, "n_b": nb, "diff": None, "se": None, "z": None}
    if na < SEPARABLE_MIN_DAYS or nb < SEPARABLE_MIN_DAYS:
        return {**out, "verdict": "insufficient"}
    ma, mb = sum(a) / na, sum(b) / nb
    va = sum((x - ma) ** 2 for x in a) / (na - 1)
    vb = sum((x - mb) ** 2 for x in b) / (nb - 1)
    se = (va / na + vb / nb) ** 0.5
    diff = ma - mb
    z = None if se == 0 else diff / se
    verdict = (
        "separable"
        if (z is not None and abs(z) >= SEPARABLE_Z) or (se == 0 and diff != 0)
        else "not_separable"
    )
    return {
        **out,
        "verdict": verdict,
        "diff": round(diff, 6),
        "se": round(se, 6),
        "z": None if z is None else round(z, 3),
    }


SEPARABLE_ZH: dict[str, str] = {
    "separable": "分得开",
    "not_separable": "分不开 ⇒ 只作背景(不当买或不买的理由)",
    "insufficient": "样本不够判(照印 n · 只作背景)",
}


# ── 补 6 · 十九把尺逐把在不在记分里 ──

#: 主稿柱 8 那十九把尺 ⇒ (这里记在哪 · 怎么记 | None = 不在 · 为什么)
RULER_COVERAGE: dict[str, tuple[str | None, str]] = {
    "主体画像": ("ruler_label:stock.persona_label", "当天涨 ≥5% 的票按画像标签分组 · 次日 / 5 日"),
    "20 日边际买卖方": (
        None,
        "stock_game_state_daily.buyer_20d / seller_20d 是文字主体 · 没有固定闭集可分组(第三轮定分组法)",
    ),
    "强手成本": (
        "ruler_label:stock.px_vs_strong_cost",
        "当天涨 ≥5% 的票按现价在强手成本上 / 下分组",
    ),
    "上方套牢": (
        "ruler_label:stock.overhead_chip",
        "当天涨 ≥5% 的票按上方 5% 套牢盘高 / 低(中位切)分组",
    ),
    "散户接盘度": (
        "ruler_label:stock.retail_absorb",
        "当天涨 ≥5% 的票按散户接盘度 60 日分位高 / 低分组",
    ),
    "量化活跃度": (
        "ruler_label:stock.quant_participation",
        "当天涨 ≥5% 的票按量化活跃度高 / 低(中位切)分组",
    ),
    "一致看多形态与五条失效信号": (None, "形态标签与失效信号住证据包文字 · 没有逐票逐日的结构化列"),
    "主驱动板块显示态": (None, "主驱动板块是方向层读数 · 不在票级逐日表(第三轮)"),
    "点火日与点火位": (None, "距点火 / 离点火位是连续读数 · 没有发出事件(第三轮按分位切)"),
    "五种确认形态": (
        "rulers:stock.form_*",
        "成员表五把形态尺 · 发出一次记一次 · 同场合没发出的作对照",
    ),
    "可买性": (
        None,
        "可买性是这一刻买不买得到的事实(封死 / 开着)· 不是预测 · 机会账 buyable 一格已记",
    ),
    "线内角色": ("ruler_label:stock.role", "收盘那一拍原因词线成员按角色分组 · 次日 / 第 3 日"),
    "龙头认定": ("ruler_label:line.leader", "收盘那一拍线表龙头 vs 同线其余前排"),
    "线状态四类": ("ruler_label:line.machine_state", "原因词线收盘那一拍机器初判 · 次日成员均值"),
    "大单方向": (None, "大单方向是盘中读数 · 逐拍落持有期读数表 · 只覆盖持仓(第三轮扩到线成员)"),
    "群体基率": (
        None,
        "群体基率本身就是历史分布 · 规则上只作背景(reading.base_rate_background_only)· 不再记分",
    ),
    "红旗": (
        "blocked_by_gate",
        "被拦买点的之后表现按闸的键分组(红旗那一组照 redflag_verdict 的结果)",
    ),
    "环境档信号": (
        "rolling:env.loss_gate.*",
        "亏钱闸五项走滚动口径 · 每晚并排印现值 · 分位 · 原写死值",
    ),
    "归属线": ("rewrite:home", "归属改写次日判对错(模型 vs 机器)· 按对象类别累计"),
}


# ── 记分卡 ② · 机器初判对模型改写的判法(写死在这里 · 回执照抄)──

#: 状态好坏两组(次日按组比 · 不要求一模一样的那一类)
STATE_GOOD: tuple[str, ...] = ("normal", "reaccumulate")
STATE_BAD: tuple[str, ...] = ("pending_split", "distribution")
STATE_METHOD = (
    "状态(全盘复盘 12-03 C-2 · 不再用次日机器初判 = 自己判自己):改写那一拍这个对象的成员(成员表那一拍)从改写那一刻起到"
    "下一个完整交易日收盘的等权涨跌 − 中证1000 同窗 ⇒ 跑赢 = 好组(正常 / 再吸筹)对 · 跑输 = 坏组(待分流 / 派发确认)对 ·"
    " 改写与机器初判各自落在哪一组比 · 主判 1 日 · 3 日(第三个完整交易日收盘)另记在 detail"
)
HOME_METHOD = "归属:次日这只票的涨跌(收盘 ÷ 前收)更接近哪个对象次日最后一拍的成员涨幅中位 ⇒ 那个对象是实际的家 · 模型改写的目标 / 机器原来的归属谁是谁对"
ROLE_METHOD = "角色:次日最后一拍成员表里这只票在这个对象下的机器角色(模型裁定已过期 · 不读裁定)· 与模型改写 / 机器原值相同 ⇒ 对"


def state_group(state: Any) -> str | None:
    s = str(state or "")
    if s in STATE_GOOD:
        return "good"
    if s in STATE_BAD:
        return "bad"
    return None


# rule:judge.machine_initial_model_final
def state_right_by_excess(
    model: Any, machine: Any, excess: Any
) -> tuple[bool | None, bool | None, str | None]:
    """状态改写对错(纯函数 · C-2)⇒ (模型对不对, 机器对不对, 实际组):对象成员等权跑赢中证1000(excess > 0)⇒ 实际 = 好组 ·
    跑输 ⇒ 坏组 · 读数缺 / 恰好相等 ⇒ 判不出(None)· 某一方不是四态之一 ⇒ 那一方 None."""
    try:
        x = float(excess)
    except (TypeError, ValueError):
        return None, None, None
    if x != x or x == 0:
        return None, None, None
    ga = "good" if x > 0 else "bad"
    gm, gc = state_group(model), state_group(machine)
    return (None if gm is None else gm == ga), (None if gc is None else gc == ga), ga


def judge_home(
    stock_ret: Any, model_ret: Any, machine_ret: Any
) -> tuple[str | None, bool | None, bool | None]:
    """归属改写次日对错(纯函数):这只票次日涨跌离哪个对象的成员中位更近 ⇒ ('model' / 'machine' / None, 模型对, 机器对).

    任一读数缺 ⇒ 判不出;一样近 ⇒ 两个都算对。"""
    try:
        s, m, c = float(stock_ret), float(model_ret), float(machine_ret)
    except (TypeError, ValueError):
        return None, None, None
    dm, dc = abs(s - m), abs(s - c)
    if abs(dm - dc) < 1e-9:
        return "tie", True, True
    return ("model", True, False) if dm < dc else ("machine", False, True)


def judge_role(model: Any, machine: Any, actual: Any) -> tuple[bool | None, bool | None]:
    """角色改写次日对错(纯函数)⇒ (模型对, 机器对)· 次日没有角色 ⇒ None."""
    a = str(actual or "")
    if not a or a == "unknown":
        return None, None
    return (None if not model else str(model) == a), (None if not machine else str(machine) == a)


def rate_cell(rows: Sequence[Mapping[str, Any]], col: str) -> dict[str, Any]:
    """对错率一格(纯函数):{right, judged, rate, n_days} · 判不出的不进分母(照印 n)."""
    judged = [r for r in rows if r.get(col) is not None]
    right = sum(1 for r in judged if r.get(col) is True)
    return {
        "right": right,
        "judged": len(judged),
        "rate": None if not judged else round(right / len(judged), 4),
        "n_days": len({str(r.get("trade_date")) for r in judged}),
    }


# ── 记分卡 ① · 买法 × 买入那一刻的主线度档(C-2 · 状态标签只留给旧格回看)──

#: 状态标签的中文(market_state_daily 的机器标签 / 研判场裁定标签)
STATE_ZH: dict[str, str] = {
    "inst_herd": "机构抱团",
    "broad_bull": "普涨",
    "rotation": "轮动",
    "small_shrink": "小票缩量",
    "defense": "低位防御",
    "ice": "冰点",
    "repair": "修复",
    "unclassified": "未分档",
}
UNCLASSIFIED = "unclassified"
#: 🔴 全盘复盘 12-03 C-2:记分卡 ① 的列从「市场状态标签」换成买入那一刻的主线度三档(`market_mainline_degree` 那一拍 · 路 A)
TIER_ZH: dict[str, str] = {
    "wide": "有宽主线",
    "rotating": "有线不持续",
    "none": "无主线",
    "unknown": "主线度读不到",
    "missing": "主线度表无那一拍",
}
TIER_MISSING = "missing"


def range_pos(px: Any, low: Any, high: Any) -> float | None:
    """买价在当日区间的位置 0~1(纯函数 · 最低 = 0 · 最高 = 1)· 读数缺 / 区间为 0 ⇒ None."""
    try:
        p, lo, hi = float(px), float(low), float(high)
    except (TypeError, ValueError):
        return None
    if hi <= lo:
        return None
    return round(min(1.0, max(0.0, (p - lo) / (hi - lo))), 4)


def entry_state_cell(items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """一格(纯函数):笔数 · 当天封板(分子 / 分母)· 买入时较昨收已涨多少的中位 · 买价在当日区间位置的中位 · 之后四格分布(只算到期的)."""
    known = [x for x in items if x.get("sealed_close") is not None]
    return {
        "n": len(items),
        "n_days": len({str(x.get("trade_date")) for x in items}),
        "sealed": {"num": sum(1 for x in known if x["sealed_close"] is True), "den": len(known)},
        "gain_at_buy": dist(x.get("gain_at_buy") for x in items),
        "range_pos": dist(x.get("range_pos") for x in items),
        **{h: dist(x.get(h) for x in items if x.get(f"{h}_matured")) for h in ENTRY_HORIZONS},
        "pending": {h: sum(1 for x in items if not x.get(f"{h}_matured")) for h in ENTRY_HORIZONS},
    }


#: 记分卡 ① 每格的时间尺度:那一刻 → 当日收盘 · 次日开 · 次日收 · 第 3 日收 · 🔴 C-2 加「持有到出场」(第一把尺那一笔 · 了结才算到期)
ENTRY_HORIZONS: tuple[str, ...] = ("close", "o1", "c1", "c3", "hold")


# ── 记分卡 ④ · 各条发现自采用以来实际对预期(补 5)──

#: 发现 ⇒ (人话 · 期望的方向 'pos' 收益为正 / 'low_share' 占比低 · 期望说明)· 采用日 = DEC-341(2026-11-26)
DISCOVERIES: dict[str, tuple[str, str, str]] = {
    "panic_index_etf": (
        "恐慌日宽基(大跌次日全市场一起反弹 · R4)",
        "pos",
        "恐慌日买的宽基次日收为正",
    ),
    "line_basket_etf": (
        "行业 ETF 作载体(宽线买不进前排 ⇒ 映射 ETF)",
        "pos",
        "线 ETF 那几笔次日收为正",
    ),
    "sealed_next_open": ("钱在收盘封着板的票里(R2)", "pos", "机会账里收盘封住的票次日开盘为正"),
    "core_not_sealing": ("中军不封板(R3)", "low_share", "机会账里角色中军的票当天封板占比低(≤25%)"),
    "absorb_close": ("承接是三天都不亏的形态(R6)", "pos", "承接发出之后到收盘为正"),
}
DISCOVERY_ADOPTED_ON = "2026-11-26"
#: 期望是「占比低」的那几条 · 占比高过它算与期望相反
LOW_SHARE_MAX = 0.25


def discovery_flag(kind: str, values: Sequence[float], n_days: int) -> str | None:
    """效果消失了没有(纯函数 · 只是读数):样本 ≥ SEPARABLE_MIN_DAYS 个交易日而观测与期望相反 ⇒ 'effect_gone' · 否则 None."""
    if n_days < SEPARABLE_MIN_DAYS or not values:
        return None
    m = sum(values) / len(values)
    if kind == "pos":
        return "effect_gone" if m <= 0 else None
    if kind == "low_share":
        return "effect_gone" if m > LOW_SHARE_MAX else None
    return None


__all__ = [
    "DISCOVERIES",
    "DISCOVERY_ADOPTED_ON",
    "HOME_METHOD",
    "LOW_SHARE_MAX",
    "ROLE_METHOD",
    "RULER_COVERAGE",
    "SEPARABLE_MIN_DAYS",
    "SEPARABLE_Z",
    "SEPARABLE_ZH",
    "STATE_BAD",
    "STATE_GOOD",
    "STATE_METHOD",
    "ENTRY_HORIZONS",
    "STATE_ZH",
    "TIER_MISSING",
    "TIER_ZH",
    "UNCLASSIFIED",
    "day_means",
    "discovery_flag",
    "entry_state_cell",
    "judge_home",
    "judge_role",
    "range_pos",
    "rate_cell",
    "separable",
    "state_group",
    "state_right_by_excess",
    "AFTER_N_TICKS",
    "BOOKS_ORDER",
    "BUYABLE_STATES",
    "HORIZONS",
    "REVIEW_OUTCOMES",
    "REVIEW_OUTCOME_ZH",
    "RULERS",
    "RULER_ALIASES",
    "STOP_CATEGORIES",
    "WINDOWS_TD",
    "books_health_line",
    "cap_compare",
    "dist",
    "exit_category",
    "first_fires",
    "horizon_block",
    "recent_text",
    "review_outcome",
    "ruler_key",
]
