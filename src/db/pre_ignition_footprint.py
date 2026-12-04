"""点火前安静期吸筹脚印 —— 读数(只印 · 不是闸 · 不改排序)· 庭(预裁行 / 深页)与执行官(快审包)同一口径

⚠️ 2026-10-27 夜用户拍板(盯盘监控会话 · 三轮问答):(略)——
推荐原文:把「点火前安静期吸筹脚印」印给执行官和庭:第一次拉起来的票有脚印可优先,没脚印要多一条资金读数才下;不当闸、不改排序。
研究 `docs/audits/evidence/2026-10-27-accumulate-preignition/README.md`(含拆口径与无前视重测)。

## 是什么(判据 · 只此一份)

本轮首次点火日(`ignition.IgnitionRead.ignition_date`)之前的 20 个交易日里,有没有某一天**同时**满足:
- **安静**:那天往前 20 个交易日(含当天)票自己没点过火(无涨停 · 无单日涨幅 ≥ 半个板幅);
- **横盘或缩量回踩**:|20 日涨跌| ≤ 一个板幅,或 20 日下跌 ∧ 5 日均量 ÷ 20 日均量 ≤ 0.8(复权收盘);
- **户数降**:最近两期 `shareholders_history`(≤ 那天)户数下降;
- **调研升**:近 30 日调研条数 > 前 30 日 —— **按公告日**(`announce_date` · 缺按调研日 +7)· 调研是公告后才看得到的。

🔴 **不是生产的「建仓签名」**(`game_state.accumulate_conditions`:六条里 ≥3 条可算且全真):那条判据允许没有调研时靠「横盘 + 户数 + 筹码」
三条成立,按它分组点火后 有 / 无 没有差别(研究 V4:T+10 均值 −1.12% vs +0.20%)—— 信号在「调研升 + 安静期」上,所以另起名字、不占「建仓签名」。

## 为什么只印读数

无前视重测(2026-06 ~ 09 · 首次盘中摸到半个板幅的票 · 本模块同一代码路径):有脚印的 10 日超额中位 −0.6% · 均值 +0.01% ·
跌超 10% 占 15%(75 日 / 337 只次);没有的 −2.5% · −1.5%(校正 t −2.0)· 22%(79 日 / 467);不可算 −1.8% · 17%(86 日 / 3,876)·
研究脚本另测盘中买 / 收盘买 / 次日开盘买三种买点同形 ⇒ **挑票避坑**的读数,不是「更早介入就多赚」的读数;
有脚印但没点火的票之后 10 日点火比例与普通票一样(11%)⇒ 不预示启动,未点火直接买的通道不开(契约使命段「触发才进庭」)。5 个月一个市况 ⇒ 只看方向。

## 判据无法区分的情况(如实)

- 调研表 2026-04 起才有 ⇒ 点火前窗口早于 2026-06 的票多半「不可算」;没有任何调研记录的票恒「不可算」(没信息不是「没脚印」)。
- 户数 `snapshot_date` 若是报告期末而非披露日,仍有轻微前视。
- 买方身份 / 大宗 / 筹码三类不在判据里(研究里它们稀释信号)。
"""

from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from psycopg.rows import dict_row

from src.core.reading_calibers import MIN_PLAUSIBLE_HOLDERS

#: 点火前回看几个交易日(用户拍板的读数定义 · 不是可调阈值)
WINDOW_TD = 20
#: 「安静」= 那天往前多少个交易日(含当天)没点过火
QUIET_TD = 20
#: 缩量回踩量比线(与生产 `game_state.SIG_SHRINK_VOL_RATIO` 同值 · 判据同源)
SHRINK_VOL_RATIO = 0.8
#: 调研没有公告日时的假定披露滞后(自然日)· 研究实测公告平均晚 6.6 天
SURVEY_ANN_LAG_DAYS = 7

#: 读法一句(预裁页图例 · 深页 · 快审包共用)
READING_NOTE = (
    "点火前安静期吸筹脚印 = 本轮首次点火前 20 个交易日里,某天票自己还没点火(前 20 日无涨停 / 无半板幅大涨)而"
    "横盘或缩量回踩 ∧ 股东户数降 ∧ 调研升(按公告日)同时成立 ·「有 k/20(最近一次)」/「无(可算 m/20)」/「不可算」(没调研或户数数据 · 不是没脚印)· "
    "**只印读数,不进排序、不是闸**(2026-10-27 夜用户拍板)· 用法:同样第一次拉起来的票,有脚印的可优先;没脚印的要多一条本票资金意图读数才下 · "
    "历史(2026-06 ~ 09 · 首次盘中摸到半个板幅 · 入场 = 半板幅价 · 本模块同一代码路径 `scripts/research/pre_ignition_footprint_baserate.py` · 只看方向):"
    "10 日超额中位 有 −0.6% / 无 −2.5% / 不可算 −1.8% · 跌超 10% 占 15% / 22% / 17%(各约 75 ~ 86 个独立日)· 八成多首次拉升票「不可算」"
)


@dataclass(frozen=True)
class Footprint:
    """一只票点火前窗口的脚印读数."""

    ignition_date: date
    window_n: int
    known_n: int  # 户数与调研都可算的日子
    hit_n: int
    last_hit: date | None

    @property
    def state(self) -> str:
        if self.hit_n > 0:
            return "有"
        return "无" if self.known_n > 0 else "不可算"

    def compact(self) -> str:
        """一格:「有 3/20(10-21)」「无(可算 14/20)」「不可算」."""
        if self.hit_n > 0:
            last = f"({self.last_hit:%m-%d})" if self.last_hit else ""
            return f"有 {self.hit_n}/{self.window_n}{last}"
        if self.known_n > 0:
            return f"无(可算 {self.known_n}/{self.window_n})"
        return "不可算"

    def text(self) -> str:
        return f"点火前吸筹脚印 {self.compact()}"


def summarize_window(ignition_date: date, days: Iterable[tuple[date, bool, bool]]) -> Footprint:
    """纯函数:窗内每日 [(日, 可算, 命中)] ⇒ 读数(命中蕴含可算)."""
    rows = sorted(days)
    hits = [d for d, _k, h in rows if h]
    return Footprint(
        ignition_date=ignition_date,
        window_n=len(rows),
        known_n=sum(1 for _d, k, _h in rows if k),
        hit_n=len(hits),
        last_hit=max(hits) if hits else None,
    )


def board_pct(code: str) -> float:
    """板幅 %(与 `game_state.board_pct` 同表:创业 / 科创 20 · 北交所 30 · 其余 10)."""
    c = str(code or "")
    if c.startswith(("30", "68")):
        return 20.0
    if c.startswith(("4", "8", "92")):
        return 30.0
    return 10.0


def day_hit(
    *,
    ret20_pct: float | None,
    vol_ratio: float | None,
    board: float,
    holders_down: bool | None,
    survey_up: bool | None,
    quiet: bool,
) -> tuple[bool, bool]:
    """纯函数:一天的 (可算, 命中) · 可算 = 户数与调研都有信息;命中 = 安静 ∧ 横盘或缩量回踩 ∧ 户数降 ∧ 调研升."""
    known = holders_down is not None and survey_up is not None
    if ret20_pct is None:
        return known, False
    flat = abs(ret20_pct) <= board
    shrink = ret20_pct < 0 and vol_ratio is not None and vol_ratio <= SHRINK_VOL_RATIO
    hit = bool(known and quiet and (flat or shrink) and holders_down and survey_up)
    return known, hit


def load_footprints(conn: Any, ignitions: Mapping[str, date | None]) -> dict[str, Footprint]:
    """{码: 本轮首次点火日} ⇒ {码: 读数} · 点火日缺的票不进结果 · 批量(禁逐票查库)· 双端可用(游标级 dict_row)."""
    ign = {str(c): d for c, d in ignitions.items() if d is not None}
    if not ign:
        return {}
    codes = sorted(ign)
    d_max = max(ign.values())
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT DISTINCT trade_date FROM daily_quotes WHERE trade_date <= %s ORDER BY trade_date DESC LIMIT %s",
            (d_max, WINDOW_TD + QUIET_TD + 25 + 80),
        )
        tds = sorted(r["trade_date"] for r in cur.fetchall())
        if not tds:
            return {}
        lo = tds[0]
        cur.execute(
            "SELECT code, trade_date, close * adj_factor AS adj, volume FROM daily_quotes "
            "WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s ORDER BY code, trade_date",
            (codes, lo, d_max),
        )
        px: dict[str, list[tuple[date, float | None, float | None]]] = defaultdict(list)
        for r in cur.fetchall():
            px[str(r["code"])].append(
                (
                    r["trade_date"],
                    None if r["adj"] is None else float(r["adj"]),
                    None if r["volume"] is None else float(r["volume"]),
                )
            )
        cur.execute(
            "SELECT code, trade_date FROM limit_list_daily WHERE limit_status = 'U' AND code = ANY(%s) "
            "AND trade_date BETWEEN %s AND %s",
            (codes, lo, d_max),
        )
        lu: dict[str, set[date]] = defaultdict(set)
        for r in cur.fetchall():
            lu[str(r["code"])].add(r["trade_date"])
        cur.execute(
            "SELECT code, snapshot_date, shareholders_count FROM shareholders_history "
            # 2026-10-31 · 名册口径的户数(< 200)不是户数,不进「户数降」判据(`reading_calibers.MIN_PLAUSIBLE_HOLDERS`)
            f"WHERE code = ANY(%s) AND snapshot_date <= %s AND shareholders_count >= {MIN_PLAUSIBLE_HOLDERS} "
            "ORDER BY code, snapshot_date",
            (codes, d_max),
        )
        holders: dict[str, list[tuple[date, float]]] = defaultdict(list)
        for r in cur.fetchall():
            holders[str(r["code"])].append((r["snapshot_date"], float(r["shareholders_count"])))
        cur.execute(
            f"SELECT code, COALESCE(announce_date, survey_date + {SURVEY_ANN_LAG_DAYS}) AS d FROM institution_survey "
            "WHERE code = ANY(%s) AND survey_date IS NOT NULL AND COALESCE(announce_date, survey_date) BETWEEN %s AND %s",
            (codes, lo - timedelta(days=70), d_max),
        )
        surveys: dict[str, list[date]] = defaultdict(list)
        for r in cur.fetchall():
            surveys[str(r["code"])].append(r["d"])
    for lst in surveys.values():
        lst.sort()

    out: dict[str, Footprint] = {}
    for code in codes:
        series = [(d, c, v) for d, c, v in px.get(code) or [] if c]
        if not series:
            continue
        sd = [d for d, _c, _v in series]
        closes = [c for _d, c, _v in series]
        vols = [v for _d, _c, v in series]
        half = board_pct(code) / 2.0
        ups = lu.get(code) or set()
        # 每个交易日是不是点火日(涨停 ∨ 复权涨幅 ≥ 半个板幅)
        ign_day = [
            (d in ups)
            or (i > 0 and closes[i - 1] > 0 and (closes[i] / closes[i - 1] - 1) * 100 >= half)
            for i, d in enumerate(sd)
        ]
        i_ign = bisect_right(sd, ign[code]) - (1 if ign[code] in set(sd) else 0)
        window_idx = range(max(0, i_ign - WINDOW_TD), i_ign)
        hs = holders.get(code) or []
        hs_d = [h[0] for h in hs]
        sv = surveys.get(code) or []
        days: list[tuple[date, bool, bool]] = []
        for i in window_idx:
            d = sd[i]
            quiet = not any(ign_day[max(0, i - QUIET_TD + 1) : i + 1])
            ret20 = (closes[i] / closes[i - 20] - 1) * 100 if i >= 20 and closes[i - 20] else None
            v20 = [x for x in vols[max(0, i - 19) : i + 1] if x]
            vr = (
                (sum(v20[-5:]) / 5.0) / (sum(v20) / len(v20))
                if len(v20) >= 20 and sum(v20) > 0
                else None
            )
            k = bisect_right(hs_d, d)
            hd = (hs[k - 1][1] < hs[k - 2][1]) if k >= 2 else None
            a = bisect_right(sv, d)
            b = bisect_right(sv, d - timedelta(days=30))
            c0 = bisect_right(sv, d - timedelta(days=60))
            cur_n, prev_n = a - b, b - c0
            su = (cur_n > prev_n) if (cur_n + prev_n) > 0 else None
            known, hit = day_hit(
                ret20_pct=ret20,
                vol_ratio=vr,
                board=board_pct(code),
                holders_down=hd,
                survey_up=su,
                quiet=quiet,
            )
            days.append((d, known, hit))
        if days:
            out[code] = summarize_window(ign[code], days)
    return out


def load_for_codes(conn: Any, codes: list[str], as_of: date) -> dict[str, Footprint]:
    """证据包深页 / 快审包用:现算本轮首次点火日(`load_entry_contexts` · 与预裁同一读口)再算窗口."""
    from src.db.ignition import load_entry_contexts

    ctxs = load_entry_contexts(conn, [(c, as_of) for c in codes])
    return load_footprints(
        conn,
        {
            c: (
                ctx.ignition.ignition_date if ctx is not None and ctx.ignition is not None else None
            )
            for (c, _d), ctx in ctxs.items()
        },
    )


__all__ = [
    "READING_NOTE",
    "WINDOW_TD",
    "Footprint",
    "day_hit",
    "load_footprints",
    "load_for_codes",
    "summarize_window",
]
