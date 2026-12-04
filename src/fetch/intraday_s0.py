"""盘中 S0 其余读数(DEC-283 第二档 · 2026-10-12)· 0-LLM · **读数不是开关**

讨论稿 `docs/audits/DISCUSSION-2026-10-11-shortterm-realign.md` §6.6 缺口表的四格:
G1 板块分钟强度排序 · G6 个股相对板块 / 指数强度 · G7 个股主力净流入分钟序列(全市场取到只存三类票)·
G10 大单主动买卖序列(当日不存就永久丢)。G14(点火桶漏晚封首板)在 `intraday_readings` 收码处修,不在本模块。

## 数据源能力(2026-10-12 真调 · 日期参数 2026-10-09 / 2026-09-30 · 小样本)

| 要的东西 | 拿得到吗 | 证据 |
|---|---|---|
| 全 A 快照里的板块归属 | ❌ 没有这个字段 | `ths_rq(XXXXXX, 'latest,industry')` 只回 `latest`(未知指标静默丢)⇒ 归属走 PG `ths_concept_member`(iFinD 单写 · 每交易日整类替换)|
| 全 A 快照里的分钟成交 | ⚠️ 只有当日累计 | `volume` / `amount` 是累计;分钟量走 `ths_ds`(读数表已在取)|
| 个股 5 分钟涨速 | ✅ | `ths_rq … chg_5min` XXXXXX @10-09 收盘 N |
| 板块实时 / 板块分钟线 | ✅(未接 · 按需)| `.TI` 实时 `885908.TI changeRatio −1.548 · riseCount 56`;`ths_ds(885908.TI, 10-09 09:30~09:40)` 返 11 根 |
| 个股主力 / 主动大单(实时累计)| ✅ | `ths_rq(XXXXXX, activeBuyLargeAmt / activeSellLargeAmt / mainNetInflow …)` 有值(= MCP `get_large_order_tick` 同一口)|
| 主力资金的**历史**分钟序列 | ❌ | `ths_snap_shot(…, mainNetInflow …)` 报 −4210;`ths_ds(…, close,mainNetInflow)` 只回 close ⇒ **当日不存就永久丢** |
| 3 秒档主动买卖方向(DEC-026 大单)| ⚠️ 只有最近一个交易日 | `snap_shot buyVolume` @10-09 有值 · @09-30 全 null |
| 分钟级外盘 / 内盘 | ✅ 历史日也有 | `ths_ds(XXXXXX, 'close,buyVolume,sellVolume', 09-30)` 有值(未接)|

## 这一轮算什么(每 5 分钟随读数表一轮 · 写方唯一 `intraday_readings_job`)

- **G1 板块强度**:同花顺二级行业(881 · 90 个)与概念(885 / 886 · 389 个)按**成分等权**聚合全 A 快照
  (中位涨幅 · 上涨占比 · 封板家数 · 成分 5 分钟涨速中位 · 成交额)—— 与 `ifind_capflow`「板块 = 成分求和」同一取法,
  板块数 ≡ 其成分股在系统里看到的个股数。成分 < `SECTOR_MIN_MEMBERS` 的板块照算不排名。
  active 方向按研究面(key_stocks ∪ 链图 · D6 单一真相)同法聚合。
- **G6 相对强度**:个股涨幅 − 所在板指数涨幅(`board_index`)· − 所在二级行业成分中位 · − 所属方向研究面中位;
  另给最强所属概念的名次。中证500 ETF 10:30 相对强度(RESULT-2026-08-18 SUPPORTED · informational · 只印)。
- **G7 资金序列**:问财全市场快照(读数表那一轮**同一次调用**)的 `dde大单净额`(= 主力 = 特大 + 大)按票留存,
  面扩到 S0 面(见下)· `Δ` = 本轮 − 上一轮。
- **G10 盘中主动大单**:`ths_rq` 实时口 `activeBuyLargeAmt` / `activeSellLargeAmt`(iFinD 固定分档 · **不是** DEC-026 50 万线;
  与 MCP `get_large_order_tick` 同口)按票留存 · `Δ` = 本轮 − 上一轮。

**S0 面** = 读数表三类票 ∪ 当日涨停 / 炸板池(含方向外)—— 执行官盘中会碰到的票(W5j 起不再并当日作战计划的票 · 见 `record_round`)。

## 落哪(不新建表)

`intraday_analysis(task_id='s0_readings_5min')` **每轮一行**(同一 `ts` 重跑删后插)· `analysis_layer`:
`market`(指数 · 中证500 10:30)· `sectors`(排序 · 方向 · 名称表)· `codes`(S0 面每票一格 · 短键见 `FIELD_DOC`)。

## 读方

- MCP `query_intraday_readings(include_s0=True)`:每行带 `s0`(展开成长键)· 读数表没有行的 S0 面票回 `s0_only` 行
- 就绪包 ⑨ / ④ 段:`intraday_readings.render_readings_lines` 每票一行「↳ S0」+ 段尾板块强度
- MCP `query_intraday(task_id='s0_readings_5min', limit=1)`:整行(板块排序 / 指数 / 方向)

## 🔴 红线 8

只算读数:不产判断、不武装、不推卡、不进任何乘数。每一组取不到 ⇒ 该组 None(不写 0),整段失败不拖垮读数表。
"""

from __future__ import annotations

import datetime as _dt
import json
import statistics
from dataclasses import dataclass, field
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("fetch")

TASK_ID = "s0_readings_5min"

#: 板块进排名的最少成分只数(成分等权中位在 3~5 只的板块上一只涨停就能登顶)· 照算不排名
SECTOR_MIN_MEMBERS = 10
#: 板块强度段各榜印几名(行内只存这么多 · 全量排名不落行)
CONCEPT_TOP_N = 20
INDUSTRY_TOP_N = 10
SPEED_TOP_N = 10

#: 板块体系:同花顺二级行业 881(每只票恰一个)· 概念 885 / 886(三级行业 884 与 iFinD 板块 ID 行不排名)
SECTOR_SEGMENTS: dict[str, str] = {"881": "industry", "885": "concept", "886": "concept"}

#: 指数(thscode → 简称)· 前五个是「所在板指数」
INDEX_NAMES: dict[str, str] = {
    "000001.SH": "上证指数",
    "399001.SZ": "深证成指",
    "399006.SZ": "创业板指",
    "000688.SH": "科创50",
    "899050.BJ": "北证50",
    "000300.SH": "沪深300",
    "000905.SH": "中证500",
    "000852.SH": "中证1000",
}
_INDEX_RQ = "latest,changeRatio,preClose,tradeDate,tradeTime"

#: 中证500 ETF 相对强度(RESULT-2026-08-18 · n=220 · 偏相关 ρ +0.2346 · 增量 R² 5.44%)
CSI500_PAIR: tuple[str, str] = ("510500.SH", "000905.SH")
CSI500_CUT = "10:30"
#: 10:30 那根 bar 在 10:30 整点那一轮可能还没走完 ⇒ 10:35 起那一轮再算(取 ≤10:30 的最后一根)
CSI500_READY = _dt.time(10, 35)

#: G10 · `ths_rq` 实时主动大单两列(与 MCP `get_large_order_tick` 同一口)
RQ_ACTIVE_LARGE = "activeBuyLargeAmt,activeSellLargeAmt,tradeDate"

_YI = 1e8

#: 每票一格的短键(行里存短键省体量 · 读口展开成长键)· (长键, 口径)
FIELD_DOC: dict[str, tuple[str, str]] = {
    "p": ("pct_change", "涨跌幅 %(全 A 快照 changeRatio · 对昨收)"),
    "s5": ("speed_5min", "个股 5 分钟涨速 %(iFinD chg_5min)"),
    "ri": ("rel_index", "相对所在板指数(百分点)= 个股涨幅 − 板指数涨幅"),
    "rs": ("rel_industry", "相对所在同花顺二级行业(百分点)= 个股涨幅 − 行业成分等权中位涨幅"),
    "ic": ("industry", "所在同花顺二级行业 881 码"),
    "ir": ("industry_rank", "该行业在 90 个二级行业里按成分中位涨幅的名次(1 = 最强)"),
    "tc": ("top_concept", "所属概念里名次最好的那个(885 / 886 · 成分 ≥ SECTOR_MIN_MEMBERS)"),
    "tr": ("top_concept_rank", "该概念在全部可排名概念里的名次"),
    "dk": ("direction", "所属 active 方向(研究面 key_stocks ∪ 链图)"),
    "rd": ("rel_direction", "相对所属方向研究面(百分点)= 个股涨幅 − 研究面成分等权中位涨幅"),
    "mn": (
        "main_net_yi",
        "主力净额 亿(问财 dde大单净额 = 特大 + 大 · 当日累计 · 与读数表 big_net_day 同口径)",
    ),
    "m5": ("main_net_delta_yi", "主力净额 本轮 − 上一轮(亿 · 上一轮时刻 = 行级 prev_ts)"),
    "lb": (
        "active_large_buy_yi",
        "主动买入大单额 亿(ths_rq activeBuyLargeAmt · iFinD 固定分档 · 当日累计)",
    ),
    "ls": ("active_large_sell_yi", "主动卖出大单额 亿(ths_rq activeSellLargeAmt · 同上)"),
    "l5": ("active_large_net_delta_yi", "主动大单净额(买 − 卖)本轮 − 上一轮(亿)"),
}


def _f(v: Any) -> float | None:
    try:
        f = float(v) if v is not None else None
    except (TypeError, ValueError):
        return None
    return f if (f is None or f == f) else None


def _r(v: float | None, nd: int = 3) -> float | None:
    return round(v, nd) if v is not None else None


# ══ 纯函数 ═════════════════════════════════════════════════════════════════


def board_index(code: str) -> str | None:
    """所在板指数(纯函数)· 沪主板 → 上证 · 深主板 → 深成 · 创业板 → 创业板指 · 科创板 → 科创50 · 北交所 → 北证50."""
    c = str(code or "")
    if c.startswith("68"):
        return "000688.SH"
    if c.startswith("60"):
        return "000001.SH"
    if c.startswith("30"):
        return "399006.SZ"
    if c.startswith("00"):
        return "399001.SZ"
    if c.startswith(("92", "43", "83", "87")):
        return "899050.BJ"
    return None


def _trading_today(q: dict[str, Any] | None, d: _dt.date) -> bool:
    """这一行快照是不是今天的、正在交易的(停牌 / 隔日行不进任何分母)."""
    if not q:
        return False
    if str(q.get("trade_date") or "") not in ("", d.isoformat()):
        return False
    st = q.get("trade_status")
    return not st or st == "交易"


def group_stats(
    snap: dict[str, dict[str, Any]],
    members: dict[str, set[str]],
    d: _dt.date,
    *,
    speeds: dict[str, float] | None = None,
) -> dict[str, dict[str, Any]]:
    """组(板块 / 方向)→ 成分等权读数(纯函数).

    每组:`n` 有价成分只数 · `med` 中位涨幅 % · `up` 上涨占比 · `lu` 封涨停家数 · `spd` 成分 5 分钟涨速中位 % ·
    `amt` 成交额合计 亿。一只成分都没价 ⇒ `n=0` 其余 None(不写 0)。
    """
    from src.fetch.ifind_realtime import limit_state

    out: dict[str, dict[str, Any]] = {}
    for key, codes in members.items():
        pcts: list[float] = []
        spd: list[float] = []
        lu = 0
        amt = 0.0
        for c in codes:
            q = snap.get(c)
            if not _trading_today(q, d):
                continue
            p = _f((q or {}).get("change_pct"))
            if p is None:
                continue
            pcts.append(p)
            if limit_state(q or {}) == "up_sealed":
                lu += 1
            amt += _f((q or {}).get("amount")) or 0.0
            s = _f((speeds or {}).get(c))
            if s is not None:
                spd.append(s)
        if not pcts:
            out[key] = {"n": 0, "med": None, "up": None, "lu": None, "spd": None, "amt": None}
            continue
        out[key] = {
            "n": len(pcts),
            "med": _r(statistics.median(pcts)),
            "up": _r(sum(1 for p in pcts if p > 0) / len(pcts)),
            "lu": lu,
            "spd": _r(statistics.median(spd)) if spd else None,
            "amt": round(amt / _YI, 2),
        }
    return out


def rank_groups(
    stats: dict[str, dict[str, Any]],
    keys: set[str] | list[str],
    *,
    by: str = "med",
    min_members: int = SECTOR_MIN_MEMBERS,
) -> list[str]:
    """按 `by` 降序排(纯函数)· 只排 `n ≥ min_members` 且该读数非空的组 · 同值按键排(稳定)."""
    ok = [
        k
        for k in keys
        if (s := stats.get(k)) and int(s.get("n") or 0) >= min_members and s.get(by) is not None
    ]
    return sorted(ok, key=lambda k: (-float(stats[k][by]), k))


def pct_rank(v: float | None, values: list[float]) -> float | None:
    """`v` 在 `values` 里的分位(0~100 · ≤v 的占比)· 任一缺 ⇒ None(纯函数)."""
    if v is None or not values:
        return None
    return round(100.0 * sum(1 for x in values if x <= v) / len(values), 1)


def csi500_rel(
    etf: list[tuple[str, float]], idx: list[tuple[str, float]], cut: str = CSI500_CUT
) -> float | None:
    """中证500 ETF 相对强度(百分点)= ETF 涨幅 − 指数涨幅 · 统一起点 = 当日首根 bar · 终点 = ≤ cut 的最后一根(纯函数).

    与 `scripts/probe_csi500_1030_remaining_day.py` 同一定义(PREREG §3.5 禁两点法:ETF 开盘是竞价撮合价、指数开盘是成分加权)。
    `etf` / `idx` = [(HH:MM, close)] · 任一侧没有 ≤ cut 的 bar 或价 ≤0 ⇒ None。
    """

    def _leg(rows: list[tuple[str, float]]) -> float | None:
        rs = sorted((t, c) for t, c in rows if c is not None and c > 0)
        cut_rows = [r for r in rs if r[0] <= cut]
        if not rs or not cut_rows:
            return None
        first, last = rs[0][1], cut_rows[-1][1]
        return (last - first) / first * 100.0

    a, b = _leg(etf), _leg(idx)
    if a is None or b is None:
        return None
    return round(a - b, 4)


@dataclass
class SectorMap:
    """板块成分(PG `ths_concept_member` iFinD 行)· 一个交易日一份."""

    members: dict[str, set[str]] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)
    kind: dict[str, str] = field(default_factory=dict)
    industry_of: dict[str, str] = field(default_factory=dict)
    concepts_of: dict[str, list[str]] = field(default_factory=dict)


def build_sector_map(rows: list[dict[str, Any]]) -> SectorMap:
    """`(concept_code, code, name)` 行 → `SectorMap`(纯函数)· 段不在 `SECTOR_SEGMENTS` 的行丢掉."""
    sm = SectorMap()
    for r in rows:
        sec = str(r.get("concept_code") or "")
        code = str(r.get("code") or "")
        kind = SECTOR_SEGMENTS.get(sec[:3])
        if not sec or not code or kind is None:
            continue
        sm.members.setdefault(sec, set()).add(code)
        sm.names.setdefault(sec, str(r.get("name") or ""))
        sm.kind[sec] = kind
        if kind == "industry":
            sm.industry_of[code] = sec
        else:
            sm.concepts_of.setdefault(code, []).append(sec)
    return sm


def build_code_entries(
    codes: set[str] | list[str],
    d: _dt.date,
    *,
    snap: dict[str, dict[str, Any]],
    speeds: dict[str, float] | None,
    index_pcts: dict[str, float | None],
    smap: SectorMap,
    stats: dict[str, dict[str, Any]],
    industry_rank: dict[str, int],
    concept_rank: dict[str, int],
    dir_of: dict[str, str],
    dir_stats: dict[str, dict[str, Any]],
    flow_by_code: dict[str, float | None],
    active_by_code: dict[str, tuple[float | None, float | None]],
    prev_codes: dict[str, dict[str, Any]] | None,
) -> dict[str, dict[str, Any]]:
    """S0 面每票一格(纯函数 · 短键见 `FIELD_DOC` · 值为 None 的键不落)."""
    out: dict[str, dict[str, Any]] = {}
    prev_codes = prev_codes or {}
    for code in sorted(set(codes)):
        q = snap.get(code)
        live = _trading_today(q, d)
        p = _f((q or {}).get("change_pct")) if live else None
        e: dict[str, Any] = {"p": _r(p)}
        if live:
            e["s5"] = _r(_f((speeds or {}).get(code)))
        ix = board_index(code)
        ipct = index_pcts.get(ix) if ix else None
        if p is not None and ipct is not None:
            e["ri"] = _r(p - ipct)
        ind = smap.industry_of.get(code)
        if ind:
            e["ic"] = ind
            e["ir"] = industry_rank.get(ind)
            med = (stats.get(ind) or {}).get("med")
            if p is not None and med is not None:
                e["rs"] = _r(p - float(med))
        ranked = [c for c in smap.concepts_of.get(code, []) if c in concept_rank]
        if ranked:
            best = min(ranked, key=lambda c: (concept_rank[c], c))
            e["tc"], e["tr"] = best, concept_rank[best]
        dk = dir_of.get(code)
        if dk:
            e["dk"] = dk
            dmed = (dir_stats.get(dk) or {}).get("med")
            if p is not None and dmed is not None:
                e["rd"] = _r(p - float(dmed))
        prev = prev_codes.get(code) or {}
        mn = flow_by_code.get(code)
        if mn is not None:
            e["mn"] = _r(mn, 4)
            if prev.get("mn") is not None:
                e["m5"] = _r(mn - float(prev["mn"]), 4)
        lb, ls = active_by_code.get(code, (None, None))
        if lb is not None:
            e["lb"] = _r(lb, 4)
        if ls is not None:
            e["ls"] = _r(ls, 4)
        if (
            lb is not None
            and ls is not None
            and prev.get("lb") is not None
            and prev.get("ls") is not None
        ):
            e["l5"] = _r((lb - ls) - (float(prev["lb"]) - float(prev["ls"])), 4)
        out[code] = {k: v for k, v in e.items() if v is not None}
    return out


def _top_cells(
    order: list[str], stats: dict[str, dict[str, Any]], names: dict[str, str], n: int
) -> list[list[Any]]:
    """[码, 名, n, 中位涨幅, 上涨占比, 封板家数, 涨速中位, 成交额亿] × 前 n(纯函数)."""
    out = []
    for k in order[:n]:
        s = stats.get(k) or {}
        out.append(
            [
                k,
                names.get(k, ""),
                s.get("n"),
                s.get("med"),
                s.get("up"),
                s.get("lu"),
                s.get("spd"),
                s.get("amt"),
            ]
        )
    return out


#: 榜单格的列名(`_top_cells` 与读方共用)
TOP_COLUMNS: tuple[str, ...] = (
    "code",
    "name",
    "n",
    "med_pct",
    "up_share",
    "limit_up",
    "speed_med",
    "amount_yi",
)


def build_round(
    d: _dt.date,
    *,
    snap: dict[str, dict[str, Any]],
    speeds: dict[str, float] | None,
    index_pcts: dict[str, float | None],
    smap: SectorMap,
    directions: list[tuple[str, str, set[str]]],
    universe: set[str],
    flow_by_code: dict[str, float | None],
    active_by_code: dict[str, tuple[float | None, float | None]],
    prev_codes: dict[str, dict[str, Any]] | None,
    csi500_rel_1030: float | None,
) -> dict[str, Any]:
    """一轮 S0 → `analysis_layer`(纯函数 · 快照为空 ⇒ 各组 None,codes 照出(资金组可能有值))."""
    stats = group_stats(snap, smap.members, d, speeds=speeds) if snap else {}
    ind_keys = [k for k, v in smap.kind.items() if v == "industry"]
    con_keys = [k for k, v in smap.kind.items() if v == "concept"]
    ind_order = rank_groups(stats, ind_keys)
    con_order = rank_groups(stats, con_keys)
    spd_order = rank_groups(stats, con_keys, by="spd")
    industry_rank = {k: i + 1 for i, k in enumerate(ind_order)}
    concept_rank = {k: i + 1 for i, k in enumerate(con_order)}
    spd_vals = [float(stats[k]["spd"]) for k in spd_order]
    dir_members = {k: m for k, _n, m in directions}
    dir_stats = group_stats(snap, dir_members, d, speeds=speeds) if snap else {}
    dir_of: dict[str, str] = {}
    for k, _n, m in directions:  # 方向序 = tier(main 先)→ weight · 一票多方向取第一个
        for c in m:
            dir_of.setdefault(c, k)
    entries = build_code_entries(
        universe,
        d,
        snap=snap,
        speeds=speeds,
        index_pcts=index_pcts,
        smap=smap,
        stats=stats,
        industry_rank=industry_rank,
        concept_rank=concept_rank,
        dir_of=dir_of,
        dir_stats=dir_stats,
        flow_by_code=flow_by_code,
        active_by_code=active_by_code,
        prev_codes=prev_codes,
    )
    referenced = {e.get("ic") for e in entries.values()} | {e.get("tc") for e in entries.values()}
    referenced |= set(ind_order[:INDUSTRY_TOP_N]) | set(con_order[:CONCEPT_TOP_N])
    referenced |= set(spd_order[:SPEED_TOP_N])
    sector_ref = {
        k: [
            smap.names.get(k, ""),
            (stats.get(k) or {}).get("med"),
            industry_rank.get(k) or concept_rank.get(k),
        ]
        for k in sorted(x for x in referenced if x)
    }
    return {
        "market": {
            "indices": {k: [INDEX_NAMES[k], _r(index_pcts.get(k))] for k in INDEX_NAMES},
            "csi500_etf_rel_1030": csi500_rel_1030,
            "snap_rows": len(snap),
            "speed_rows": len(speeds or {}),
        },
        "sectors": {
            "columns": list(TOP_COLUMNS),
            "concept_top": _top_cells(con_order, stats, smap.names, CONCEPT_TOP_N),
            "industry_top": _top_cells(ind_order, stats, smap.names, INDUSTRY_TOP_N),
            "speed_top": [
                [
                    *_top_cells([k], stats, smap.names, 1)[0],
                    pct_rank(float(stats[k]["spd"]), spd_vals),
                ]
                for k in spd_order[:SPEED_TOP_N]
            ],
            "n_ranked": {"industry": len(ind_order), "concept": len(con_order)},
            "directions": [
                [
                    k,
                    n,
                    *(
                        (dir_stats.get(k) or {}).get(x)
                        for x in ("n", "med", "up", "lu", "spd", "amt")
                    ),
                ]
                for k, n, _m in directions
            ],
            "ref": sector_ref,
        },
        "codes": entries,
    }


def expand_entry(
    code: str,
    e: dict[str, Any] | None,
    ref: dict[str, Any] | None = None,
    n_ranked: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """短键格 → 长键(读口用 · 纯函数)· `ref` / `n_ranked` = 同一轮行的 `sectors.ref` / `sectors.n_ranked`(补名称与名次分母)."""
    if e is None:
        return None
    out: dict[str, Any] = {FIELD_DOC.get(k, (k, ""))[0]: v for k, v in e.items()}
    ref = ref or {}
    n_ranked = n_ranked or {}
    ix = board_index(code)
    if ix:
        out["index"] = f"{ix} {INDEX_NAMES.get(ix, '')}"
    if "ic" in e:
        cell = ref.get(e["ic"]) or [None, None]
        out["industry_name"] = cell[0]
        out["industry_med_pct"] = cell[1] if len(cell) > 1 else None
        out["industry_n_ranked"] = n_ranked.get("industry")
    if "tc" in e:
        out["top_concept_name"] = (ref.get(e["tc"]) or [None])[0]
        out["concept_n_ranked"] = n_ranked.get("concept")
    return out


def _fmt(v: Any, fmt: str = "{:+.2f}") -> str:
    fv = _f(v)
    return "—" if fv is None else fmt.format(fv)


def code_line(code: str, row: dict[str, Any] | None) -> str | None:
    """就绪包每票一行「↳ S0」(纯函数)· 本票不在 S0 面 ⇒ None(不印)."""
    if not row:
        return None
    e = (row.get("codes") or {}).get(code)
    if e is None:
        return None
    ref = (row.get("sectors") or {}).get("ref") or {}
    nr = (row.get("sectors") or {}).get("n_ranked") or {}
    ix = board_index(code)
    parts = [f"相对{INDEX_NAMES.get(ix or '', '板指数')} {_fmt(e.get('ri'))}pp"]
    if "ic" in e:
        nm = (ref.get(e["ic"]) or [""])[0]
        parts.append(
            f"相对行业 {nm}(第 {e.get('ir', '—')}/{nr.get('industry', '—')}) {_fmt(e.get('rs'))}pp"
        )
    if "dk" in e:
        parts.append(f"相对方向 {e['dk']} {_fmt(e.get('rd'))}pp")
    if "tc" in e:
        parts.append(
            f"最强概念 {(ref.get(e['tc']) or [''])[0]} 第 {e.get('tr')}/{nr.get('concept', '—')}"
        )
    parts.append(f"5 分钟涨速 {_fmt(e.get('s5'))}%")
    parts.append(f"主力净额 {_fmt(e.get('mn'))} 亿(上一轮起 {_fmt(e.get('m5'))})")
    if "lb" in e or "ls" in e:
        net = (
            float(e["lb"]) - float(e["ls"])
            if e.get("lb") is not None and e.get("ls") is not None
            else None
        )
        parts.append(f"主动大单净 {_fmt(net)} 亿(上一轮起 {_fmt(e.get('l5'))})")
    return "  ↳ S0:" + " · ".join(parts)


def pack_lines(row: dict[str, Any] | None, ts: str | None = None) -> list[str]:
    """就绪包段尾「S0 盘中读数」(纯函数)· 无行如实一句(不是「板块没动」)."""
    head = (
        "**S0 盘中读数**(`query_intraday(task_id='s0_readings_5min')` · 板块 = 成分等权中位涨幅 · "
        f"成分 <{SECTOR_MIN_MEMBERS} 只不排名 · 只是读数,不是开关)"
    )
    if not row:
        return [head, "- (本日无 S0 行:读数 job 未跑到这一段 / 全 A 快照与资金快照都没取到)"]
    out = [head + (f" @{ts[11:16]}" if ts and len(ts) >= 16 else "")]
    mk = row.get("market") or {}
    idx = mk.get("indices") or {}
    out.append(
        "- 指数:"
        + " · ".join(f"{v[0]} {_fmt(v[1])}%" for v in idx.values() if isinstance(v, list))
        + f" · 中证500 ETF 10:30 相对强度 {_fmt(mk.get('csi500_etf_rel_1030'), '{:+.3f}')}pp(informational · 只印)"
    )
    sec = row.get("sectors") or {}

    def _cells(key: str, n: int) -> str:
        cells = sec.get(key) or []
        if not cells:
            return "—(快照缺)"
        return " · ".join(
            f"{c[1]} {_fmt(c[3])}%(涨停 {c[5] if c[5] is not None else '—'} · 涨速 {_fmt(c[6])}%)"
            for c in cells[:n]
        )

    out.append(f"- 概念强度前 10:{_cells('concept_top', 10)}")
    out.append(f"- 同花顺二级行业前 5:{_cells('industry_top', 5)}")
    spd = sec.get("speed_top") or []
    out.append(
        "- 概念 5 分钟涨速前 5:"
        + (
            " · ".join(
                f"{c[1]} {_fmt(c[6])}%(分位 {c[8] if c[8] is not None else '—'})" for c in spd[:5]
            )
            if spd
            else "—(涨速未取)"
        )
    )
    dirs = sec.get("directions") or []
    if dirs:
        out.append(
            "- active 方向(研究面 等权中位):"
            + " · ".join(f"{c[1] or c[0]} {_fmt(c[3])}%(n {c[2] or 0})" for c in dirs)
        )
    return out


# ══ 读写口 ═════════════════════════════════════════════════════════════════

_SQL_SECTOR_MEMBERS = """
SELECT m.concept_code, m.code, i.name
FROM ths_concept_member m
JOIN ths_concept_index i ON i.ts_code = m.concept_code AND i.source_vendor = 'ifind'
WHERE m.source_vendor = 'ifind' AND right(m.concept_code, 3) = '.TI'
  AND left(m.concept_code, 3) = ANY(%(segs)s)
"""
_SQL_DEL = "DELETE FROM intraday_analysis WHERE date = %(d)s AND task_id = %(t)s AND data_layer->>'ts' = %(ts)s"
_SQL_INS = """
INSERT INTO intraday_analysis
    (date, task_id, category, scope, themes, stock_codes,
     data_layer, analysis_layer, meta_layer, confidence, data_freshness, source_type)
VALUES (%(d)s, %(t)s, 'summary', 'cross', NULL, %(codes)s,
        %(data)s, %(analysis)s, %(meta)s, NULL, 'L1', 'local_fetch')
"""
_SQL_PREV = """
SELECT data_layer->>'ts' AS ts, analysis_layer->'codes' AS codes
FROM intraday_analysis
WHERE date = %(d)s AND task_id = %(t)s AND (data_layer->>'ts')::timestamptz < %(ts)s::timestamptz
ORDER BY (data_layer->>'ts')::timestamptz DESC, id DESC LIMIT 1
"""
_SQL_LATEST = """
SELECT data_layer->>'ts' AS ts, analysis_layer
FROM intraday_analysis WHERE date = %(d)s AND task_id = %(t)s
ORDER BY (data_layer->>'ts')::timestamptz DESC, id DESC LIMIT 1
"""
_SQL_SERIES = """
SELECT data_layer->>'ts' AS ts, analysis_layer->'codes' AS codes, analysis_layer->'sectors'->'ref' AS ref,
       analysis_layer->'sectors'->'n_ranked' AS n_ranked
FROM intraday_analysis WHERE date = %(d)s AND task_id = %(t)s
ORDER BY (data_layer->>'ts')::timestamptz, id
"""
#: latest_only 只读最新一轮(不把当日 48 轮的 codes 全拉回来)
_SQL_SERIES_LATEST = _SQL_SERIES.replace(
    "ORDER BY (data_layer->>'ts')::timestamptz, id",
    "ORDER BY (data_layer->>'ts')::timestamptz DESC, id DESC LIMIT 1",
)

_SECTOR_CACHE: dict[_dt.date, SectorMap] = {}
_CSI500_CACHE: dict[_dt.date, float] = {}


def load_sector_map(conn: Any, d: _dt.date) -> SectorMap:
    """板块成分(进程内按日缓存 · 成分每交易日 17:xx 整类替换,盘中不变)."""
    if d in _SECTOR_CACHE:
        return _SECTOR_CACHE[d]
    with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_SECTOR_MEMBERS, {"segs": list(SECTOR_SEGMENTS)})
        sm = build_sector_map([dict(r) for r in cur.fetchall()])
    if sm.members:
        _SECTOR_CACHE.clear()
        _SECTOR_CACHE[d] = sm
    return sm


def _rq_raw(codes: list[str], fields: str) -> dict[str, dict[str, Any]]:
    """`ths_rq` 原样行 `{6 位码: 行}`(`quotes` 会把不认识的指标丢掉 ⇒ 这里不走它)."""
    from src.fetch.ifind_eod import call_batched, to_ths_code
    from src.fetch.ifind_http import ths_rq
    from src.fetch.ifind_realtime import RQ_BATCH

    ths = sorted({c if "." in c else to_ths_code(c) for c in codes if c})
    if not ths:
        return {}
    from src.fetch.quote_emergency import rq_or_emergency

    bad: list[str] = []

    def _ifind() -> list[dict[str, Any]]:
        rows_, bad_ = call_batched(lambda chunk: ths_rq(chunk, fields), ths, RQ_BATCH)
        bad.extend(bad_)
        return rows_

    # 2026-10-15 夜:行情池烧穿(-4302)⇒ tushare 应急口(主动大单等 iFinD 独有指标在应急行里为空 ⇒ 读方如实缺)
    rows, _emergency = rq_or_emergency(_ifind, ths)
    if bad:
        logger.warning(f"intraday_s0 · ths_rq 坏码 {len(bad)} 个剔除 · {bad[:5]}")
    return {str(r.get("thscode") or "").split(".")[0]: r for r in rows if r.get("thscode")}


def fetch_index_pcts(d: _dt.date) -> dict[str, float | None]:
    """指数实时涨幅 `{thscode: %}` · 源自报日期 ≠ 今天 ⇒ None(不拿昨天的数冒充)."""
    from src.fetch.ifind_http import ths_rq
    from src.fetch.quote_emergency import rq_or_emergency

    out: dict[str, float | None] = dict.fromkeys(INDEX_NAMES)
    # 2026-10-15 夜:行情池烧穿(-4302)⇒ tushare 新浪指数实时(沪深指数收 · `.CSI` 等不收 ⇒ None)
    rows, _emergency = rq_or_emergency(
        lambda: ths_rq(list(INDEX_NAMES), _INDEX_RQ), list(INDEX_NAMES)
    )
    for r in rows:
        th = str(r.get("thscode") or "")
        if th in out and str(r.get("tradeDate") or "") == d.isoformat():
            out[th] = _f(r.get("changeRatio"))
    return out


def fetch_speeds(codes: list[str]) -> dict[str, float]:
    """全 A 5 分钟涨速 `{码: %}`(`ths_rq chg_5min` · 单独一次调用:失败只少涨速,不碰快闸那份快照).

    只取一列省行情池(全 A ≈ 5,600 点 / 轮);日期由同一轮全 A 快照把关 —— 下游只收快照里今天在交易的票
    (`group_stats` / `build_code_entries` 的 `_trading_today`)。
    """
    from src.fetch.ifind_realtime import quotes

    out: dict[str, float] = {}
    for code, q in quotes(codes, "chg_5min").items():
        s = _f(q.get("speed_5min"))
        if s is not None:
            out[code] = s
    return out


def fetch_active_large(
    codes: list[str], d: _dt.date
) -> dict[str, tuple[float | None, float | None]]:
    """G10 · 主动买入 / 卖出大单额(亿 · 当日累计 · 与 `get_large_order_tick` 同一口)."""
    out: dict[str, tuple[float | None, float | None]] = {}
    for code, r in _rq_raw(codes, RQ_ACTIVE_LARGE).items():
        if str(r.get("tradeDate") or "") != d.isoformat():
            continue
        b, s = _f(r.get("activeBuyLargeAmt")), _f(r.get("activeSellLargeAmt"))
        out[code] = (b / _YI if b is not None else None, s / _YI if s is not None else None)
    return out


def fetch_csi500_rel(d: _dt.date, now: _dt.datetime) -> float | None:
    """中证500 ETF 10:30 相对强度(10:35 起算一次 · 进程内按日缓存 · 之前 ⇒ None)."""
    if now.time() < CSI500_READY:
        return None
    if d in _CSI500_CACHE:
        return _CSI500_CACHE[d]
    from src.fetch.ifind_http import ths_ds

    rows = ths_ds(list(CSI500_PAIR), "close", f"{d} 09:30:00", f"{d} {CSI500_CUT}:00")
    legs: dict[str, list[tuple[str, float]]] = {k: [] for k in CSI500_PAIR}
    for r in rows:
        th = str(r.get("thscode") or "")
        t = str(r.get("time") or "")
        c = _f(r.get("close"))
        if th in legs and t[:10] == d.isoformat() and c is not None:
            legs[th].append((t[11:16], c))
    v = csi500_rel(legs[CSI500_PAIR[0]], legs[CSI500_PAIR[1]])
    if v is not None:
        _CSI500_CACHE.clear()
        _CSI500_CACHE[d] = v
    return v


def prev_round(conn: Any, d: _dt.date, ts_iso: str) -> tuple[str | None, dict[str, dict[str, Any]]]:
    """本轮之前最近一轮的 `(ts, codes)`(差分基准 · `ts <` 不是 `<=`:同 ts 重跑不能拿自己当前值)."""
    with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_PREV, {"d": d, "t": TASK_ID, "ts": ts_iso})
        r = cur.fetchone()
    if not r:
        return None, {}
    codes = r.get("codes")
    return r.get("ts"), (codes if isinstance(codes, dict) else {})


# rule:face.research_surface
def record_round(
    conn: Any,
    d: _dt.date,
    now: _dt.datetime,
    ts: _dt.datetime,
    *,
    snap: dict[str, dict[str, Any]],
    flow_snaps: list[dict[str, Any]],
    universe: set[str],
    dms: list[Any],
) -> dict[str, Any]:
    """一轮 S0:取数(各组失败只少一组)→ 计算 → 删后插(savepoint)· 返统计.

    `snap` = 读数表那一轮的全 A 快照(同一份 · 不重取);`flow_snaps` = 同一轮问财资金快照(源隔日时调用方已置空);
    `universe` = 三类票 ∪ 涨停 / 炸板池(调用方给)。🪦 W5j(2026-11-23):原「本函数再并上当日作战清单」那一步删
    (夜里不再出买单 ⇒ 清单不再是 S0 面)。
    """
    ts_iso = ts.isoformat()
    errs: dict[str, str] = {}
    universe = set(universe)
    smap = SectorMap()
    try:
        smap = load_sector_map(conn, d)
    except Exception as e:  # noqa: BLE001
        errs["sectors"] = type(e).__name__
    speeds: dict[str, float] = {}
    if snap:
        try:
            speeds = fetch_speeds(sorted(snap))
        except Exception as e:  # noqa: BLE001
            errs["speed"] = type(e).__name__
    index_pcts: dict[str, float | None] = dict.fromkeys(INDEX_NAMES)
    try:
        index_pcts = fetch_index_pcts(d)
    except Exception as e:  # noqa: BLE001
        errs["index"] = type(e).__name__
    active: dict[str, tuple[float | None, float | None]] = {}
    try:
        active = fetch_active_large(sorted(universe), d)
    except Exception as e:  # noqa: BLE001
        errs["active_large"] = type(e).__name__
    rel: float | None = None
    try:
        rel = fetch_csi500_rel(d, now)
    except Exception as e:  # noqa: BLE001
        errs["csi500"] = type(e).__name__
    flow_by_code: dict[str, float | None] = {}
    for f in flow_snaps or []:
        c = str(f.get("code") or "")
        if c in universe:
            v = _f(f.get("main_net"))
            flow_by_code[c] = v / _YI if v is not None else None
    if not flow_snaps:
        errs["flow"] = "empty_or_stale"
    prev_ts: str | None = None
    prev_codes: dict[str, dict[str, Any]] = {}
    try:
        prev_ts, prev_codes = prev_round(conn, d, ts_iso)
    except Exception as e:  # noqa: BLE001
        errs["prev"] = type(e).__name__
    directions: list[tuple[str, str, set[str]]] = []
    try:
        from src.fetch.direction_ignition import RESEARCH_FACE_SRCS

        directions = [
            (
                str(m.key),
                str(m.name),
                {c for c, srcs in m.members.items() if set(srcs) & RESEARCH_FACE_SRCS},
            )
            for m in dms or []
        ]
    except Exception as e:  # noqa: BLE001
        errs["directions"] = type(e).__name__
    analysis = build_round(
        d,
        snap=snap or {},
        speeds=speeds,
        index_pcts=index_pcts,
        smap=smap,
        directions=directions,
        universe=universe,
        flow_by_code=flow_by_code,
        active_by_code=active,
        prev_codes=prev_codes,
        csi500_rel_1030=rel,
    )
    analysis["prev_ts"] = prev_ts
    data = {
        "source": "mcp_real",
        "ts": ts_iso,
        "fetched_at": now.isoformat(),
        "universe": len(universe),
        "snap_rows": len(snap or {}),
        "speed_rows": len(speeds),
        "flow_rows": len(flow_snaps or []),
        "active_rows": len(active),
        "sector_members": len(smap.members),
        "missing": errs,
    }
    meta = {
        "reasoning": f"S0 盘中读数 @{ts:%H:%M} · S0 面 {len(universe)} 只 · 板块 {len(smap.members)} 个",
        "falsification": (
            "每组取数失败只在 data_layer.missing 记一项、该组读数为 None(不写 0)· 板块 = 成分等权中位(不是同花顺板块指数)· "
            "主力净额与主动大单是两套口径不互相校验 · 本段永不产生判断、不武装、不推卡(红线 8)"
        ),
        "citations": {"snap_rows": len(snap or {}), "universe": len(universe)},
        "training_data_pct": 0.0,
        "field_doc": {k: v[1] for k, v in FIELD_DOC.items()},
        "sector_min_members": SECTOR_MIN_MEMBERS,
        "unit": "涨幅 % · 相对强度百分点 · 资金亿元",
    }
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(_SQL_DEL, {"d": d, "t": TASK_ID, "ts": ts_iso})
        cur.execute(
            _SQL_INS,
            {
                "d": d,
                "t": TASK_ID,
                "codes": json.dumps(sorted(universe), ensure_ascii=False),
                "data": json.dumps(data, ensure_ascii=False, default=str),
                "analysis": json.dumps(analysis, ensure_ascii=False, default=str),
                "meta": json.dumps(meta, ensure_ascii=False, default=str),
            },
        )
    return {
        "universe": len(universe),
        "codes": len(analysis["codes"]),
        "ranked": analysis["sectors"]["n_ranked"],
        "missing": errs,
    }


def latest_row(conn: Any, d: _dt.date) -> tuple[str | None, dict[str, Any] | None]:
    """当日最新一轮 `(ts, analysis_layer)` · 无行 ⇒ (None, None)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_LATEST, {"d": d, "t": TASK_ID})
        r = cur.fetchone()
    if not r or not isinstance(r.get("analysis_layer"), dict):
        return None, None
    return r.get("ts"), dict(r["analysis_layer"])


def latest_row_safe(conn: Any, d: _dt.date) -> tuple[str | None, dict[str, Any] | None]:
    """就绪包用:savepoint 内读 · 任何失败 ⇒ (None, None)(S0 缺席不许拖垮读数表那一段)."""
    if conn is None:
        return None, None
    try:
        with conn.transaction():
            return latest_row(conn, d)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"intraday_s0 · 就绪包读 S0 行失败 · {type(e).__name__}: {e!s:.80}")
        return None, None


def _ts_key(v: Any) -> _dt.datetime | None:
    if isinstance(v, _dt.datetime):
        return v
    try:
        return _dt.datetime.fromisoformat(str(v))
    except (TypeError, ValueError):
        return None


def attach_s0(
    conn: Any,
    d: _dt.date,
    rows: list[dict[str, Any]],
    codes: list[str],
    *,
    latest_only: bool = True,
    limit: int = 1000,
) -> list[dict[str, Any]]:
    """读口(MCP `query_intraday_readings`)· 每行加 `s0`(长键)与 `s0_ts`;读数表没有行而 S0 面有的票补 `s0_only` 行.

    - latest_only:每票取当日最新一轮 S0;否则按行 `ts` 对齐同一轮(同一 job 同一 ts 写两边)
    - 不改入参(返新 list)· 任何失败 ⇒ 每行 `s0=None` + `s0_missing=<原因>`(缺位说出来,不静默)
    """
    out = [dict(r) for r in rows]
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_SERIES_LATEST if latest_only else _SQL_SERIES, {"d": d, "t": TASK_ID})
            series = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        why = f"read_failed:{type(e).__name__}"
        for r in out:
            r["s0"], r["s0_missing"] = None, why
        return out
    if not series:
        for r in out:
            r["s0"], r["s0_missing"] = None, "no_s0_row_today"
        return out
    by_ts = {_ts_key(s.get("ts")): s for s in series}
    last = series[-1]
    for r in out:
        code = str(r.get("code") or "")
        s = last if latest_only else by_ts.get(_ts_key(r.get("ts")))
        ent = ((s or {}).get("codes") or {}).get(code) if s else None
        if s is None or ent is None:
            r["s0"] = None
            r["s0_missing"] = "no_s0_round_at_ts" if s is None else "code_not_in_s0_face"
            continue
        r["s0"] = expand_entry(code, ent, s.get("ref"), s.get("n_ranked"))
        r["s0_ts"] = s.get("ts")
    have = {str(r.get("code")) for r in out}
    extra: list[dict[str, Any]] = []
    for code in codes:
        if code in have:
            continue
        rounds = [last] if latest_only else list(reversed(series))
        for s in rounds:
            ent = (s.get("codes") or {}).get(code)
            if ent is None:
                continue
            extra.append(
                {
                    "code": code,
                    "trade_date": d.isoformat(),
                    "buckets": [],
                    "s0_only": True,
                    "s0_ts": s.get("ts"),
                    "s0": expand_entry(code, ent, s.get("ref"), s.get("n_ranked")),
                }
            )
    return out + extra[: max(0, limit - len(out))]


__all__ = [
    "CONCEPT_TOP_N",
    "FIELD_DOC",
    "INDEX_NAMES",
    "SECTOR_MIN_MEMBERS",
    "TASK_ID",
    "SectorMap",
    "attach_s0",
    "board_index",
    "build_code_entries",
    "build_round",
    "build_sector_map",
    "code_line",
    "csi500_rel",
    "expand_entry",
    "group_stats",
    "latest_row",
    "latest_row_safe",
    "pack_lines",
    "pct_rank",
    "rank_groups",
    "record_round",
]
