"""个股行业归属 · 单一真相(2026-08-16 · 用户拍板口径)

## 用户定的口径(原话)

> 「AI链 只是一个宽泛的概念,但是个股属于**封测** 还是**光模块** 还是 **PCB** 需要细化…
> 在建个股档案还是什么合适的时候应该给他一个**跟他主业最相关的行业分类**,
> 不管是申万 L3 还是 L2 的分类,要是**主营业务最相关**的,
> 然后我们后期的分析和闸门才不会因为他是同一个产业链上的不同板块,
> 判断错他的持仓该有的仓位也好、还是做T 的行业板块涨跌也好、还是其他的相关分析判断」

## 🔑 两根轴必须分开(这是整件事的结构)

| 轴 | 依据 | 性质 | 用途 |
|---|---|---|---|
| **行业归属**(本模块) | **主营业务** | 客观 · 稳定 | **闸门分母**:敞口 / 集中度 / 做T 板块 / 分析口径 |
| **叙事标签** `direction_key` | 产业链故事 | 主观 · 易变 | **机会发现**:方向地图 / lead-lag |

**分开的理由是一个现成反例**:`XXXXXX 某股` 主营环境监测(申万 L3=环保设备Ⅲ),
而它的 thesis 是「押环境监测主业向算力租赁/智算中心的**估值锚切换**」。
按主营归类 ⇒ 环保设备;按股价驱动叙事 ⇒ AI 算力。**两个都对,因为它们回答的不是同一个问题。**
把它们混在一根轴上,就会出现台账担心的那种「按叙事邻接扩张,任意两只票之间都能找到 ≤3 跳路径
(光模块→数据中心→电力→电网设备→有色)—— **那不是分类,是六度分隔**」。

## 🔴 真核:要的东西已经在库里,而且是全的(2026-08-16)

申万 L3 **恰好就是用户说的那个粒度**:

    XXXXXX 某股 / XXXXXX 某股  →  L3 = 集成电路封测
    XXXXXX 某股 / XXXXXX 某股 / XXXXXX 生益科技  →  L3 = 印制电路板
    XXXXXX 中际旭创 / XXXXXX 某股    →  L3 = 通信网络设备及器件(光模块)

覆盖率:**持仓 + key_stocks + 候选池 270/270 = 100%**(`sw_industry_member`)。
⇒ 这不是「要发明一套分类标准」,是**把一张已存在、已全覆盖、粒度恰好正确的表接到下游**。

**三条独立线索指向同一答案**(交叉验证,不是单点):
① 用户的直觉(略)
② 申万 L3 本来就把这三类分开
③ 实证残差相关:光模块两只 **N/N** vs PCB 三只 **N~N** —— 确实不同步
(`docs/audits/RESULT-2026-08-16-D-direction-resonance.md` §3)

## 为什么默认取 L3 而不是 L2

L3 是**能把封测/PCB/光模块分开的最粗粒度** —— 再粗一档(L2)就会把
「集成电路封测」和「数字芯片设计」合成「半导体」,恰好抹掉用户要的那个区分。
⚠️ 代价诚实登记:L3 组内票少,一只票就可能占满一个行业 ⇒ **拿它当闸门分母时,
阈值不能按「一个行业能装几只票」来想**,要按「一个行业能占多少仓位」来想。

## ⚠️ 与 `stock_benchmark_map`(0128)的关系:**同源不同用,别合并**

那张表也存 `sw_l1/l2/l3`,但它解的是**对照物**问题:该股跟组内同伴的 30min 残差相关
过不过阈,过了才给 `bench_level=L3/L2`,不过就 `none`(256 只里 **150 只是 none**)。

🔴 **`none` 不代表「没有行业」** —— 它代表「这只票不跟它的申万同行同步走」。
- **做T 的板块涨跌参照**:必须实证通过,否则参照物没意义 ⇒ 用 `stock_benchmark_map`
- **闸门分母 / 敞口归类**:按**主营**,与实证同步性无关 ⇒ 用本模块

两者拿同一份申万分类,**判据不同、用途不同**。混用会出现「这只票没有行业」的假结论。

⚠️ 2026-08-16 用户拍板 · 重大变更需当场拍板 · 不允许凭感觉删除
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from src.core.logging import get_logger
from src.db.pool import db_session

logger = get_logger("db")

#: 归属来源 —— 卡面与落库都要能看见「这个行业是哪来的」(机器③ 溯源)
Basis = str  # 'sw_l3' | 'sw_l2' | 'unknown'(DEC-218 6-C:档案行业覆盖随档案家族退役)

_SQL_SW = """
SELECT code, l1_name, l2_name, l3_name
FROM sw_industry_member
WHERE code = ANY(%(codes)s)
"""

#: 档案覆盖 —— 只在**深研判定主业与申万不符**时填,且必须带理由(见 migration CHECK)


@dataclass(frozen=True)
class IndustryTag:
    code: str
    l1: str | None
    l2: str | None
    l3: str | None
    #: 闸门分母用的那一个 —— 默认 l3;档案覆盖时用覆盖值
    primary: str | None
    basis: Basis
    note: str | None = None

    @property
    def known(self) -> bool:
        return self.primary is not None


def resolve(codes: list[str]) -> dict[str, IndustryTag]:
    """批量解析行业归属 · **本函数是唯一出口**.

    🔴 下游不许自己 join `sw_industry_member` —— 两套口径并存正是本项目反复栽的形态
    (`position_discount` 曾有两份实现、量纲不同各自自洽;EV 曾有两份实现、差值足以翻转符号)。
    """
    if not codes:
        return {}
    uniq = sorted(set(codes))
    sw: dict[str, tuple[str | None, str | None, str | None]] = {}
    with db_session() as conn, conn.cursor() as cur:
        for r in cur.execute(_SQL_SW, {"codes": uniq}).fetchall():
            d = dict(r)
            sw[str(d["code"])] = (d.get("l1_name"), d.get("l2_name"), d.get("l3_name"))

    out: dict[str, IndustryTag] = {}
    for c in uniq:
        l1, l2, l3 = sw.get(c, (None, None, None))
        if l3:
            out[c] = IndustryTag(c, l1, l2, l3, l3, "sw_l3")
        elif l2:
            # L3 缺位时退 L2 —— 粗一档但仍是主营口径,好过 unknown
            out[c] = IndustryTag(c, l1, l2, l3, l2, "sw_l2", "L3 缺位,退 L2")
        else:
            out[c] = IndustryTag(c, None, None, None, None, "unknown", "无申万分类")
    return out


# ══ `#603` / `#613`(2026-09-17)· 申万分类 → 成员 的**唯一出口**(与 `resolve` 同一张表、同一个模块)════
#
# 病:`query_concept_flow('肉鸡')` 的诊断行指到 `sw_l3 肉鸡养殖 850173.SI`,而全工具层**没有**按申万码取成员的
#   读口(`get_industry_members` 只走东财行业分类 · 同夜还 2/2 次 RemoteDisconnected)⇒ 成员名单物理取不到,
#   研判场只能写死污染说明。数据一直在 `sw_industry_member`,只缺入口。
# DISTINCT 保留:DEC-230 D3-B 起表是 iFinD 快照(每票一行),但 tushare 时代「每码两行不同 `in_date`」
#   曾让 850173.SI 报 16 只(真值 8 只)—— 去重不花钱,留着防下一次换写方时同型复发。
# 🔴 剔已退市(`stocks.delist_date` 非空 · 表里还挂着「ST美置(退市)」这类行)· 剔除数如实回执。
#: 申万代码形态(`850173.SI`)· `get_industry_members(taxonomy='auto')` 据此直走申万
SW_CODE_RE = re.compile(r"^\d{6}\.SI$")
_SQL_SW_MATCH = """
SELECT DISTINCT level, sw_code, sw_name FROM (
    SELECT 'l3' AS level, l3_code AS sw_code, l3_name AS sw_name FROM sw_industry_member
    UNION ALL SELECT 'l2', l2_code, l2_name FROM sw_industry_member
    UNION ALL SELECT 'l1', l1_code, l1_name FROM sw_industry_member
) t
WHERE sw_code = %(q)s OR sw_name = %(q)s
"""
#: 成员 → 最近收盘 / 市值 / 换手(申万与同花顺行业共用 · `{members}` 是产出 `code` 列的子查询)
_SQL_MEMBER_QUOTES = """
WITH m AS ({members}), px AS (
    SELECT q.code, q.trade_date, q.close_raw, q.close,
           LAG(q.close) OVER (PARTITION BY q.code ORDER BY q.trade_date) AS prev_close
    FROM daily_quotes_qfq q JOIN m USING (code)
    WHERE q.trade_date >= CURRENT_DATE - 30
), last_px AS (
    SELECT DISTINCT ON (code) code, trade_date, close_raw, close, prev_close
    FROM px ORDER BY code, trade_date DESC
), last_basic AS (
    SELECT DISTINCT ON (b.code) b.code, b.trade_date, b.turnover_rate, b.total_mv_yi, b.circ_mv_yi
    FROM daily_basic_daily b JOIN m USING (code)
    WHERE b.trade_date >= CURRENT_DATE - 30
    ORDER BY b.code, b.trade_date DESC
)
SELECT m.code, st.name, st.delist_date,
       lp.trade_date AS px_date, lp.close_raw, lp.close, lp.prev_close,
       lb.trade_date AS basic_date, lb.turnover_rate, lb.total_mv_yi, lb.circ_mv_yi
FROM m
LEFT JOIN stocks st ON st.code = m.code
LEFT JOIN last_px lp ON lp.code = m.code
LEFT JOIN last_basic lb ON lb.code = m.code
ORDER BY lb.total_mv_yi DESC NULLS LAST, m.code
"""
_SQL_SW_MEMBERS = _SQL_MEMBER_QUOTES.format(
    members="""
    SELECT DISTINCT s.code
    FROM sw_industry_member s
    WHERE CASE %(level)s WHEN 'l3' THEN s.l3_code WHEN 'l2' THEN s.l2_code ELSE s.l1_code END = %(sw_code)s
      AND COALESCE(s.out_date, '') = ''
"""
)
#: 同花顺行业(iFinD · DEC-230 D3 `ifind_boards` 单写方)· 881 = 二级 · 884 = 三级
THS_INDUSTRY_CODE_RE = re.compile(r"^88[14]\d{3}\.TI$")
_SQL_THS_INDUSTRY_MATCH = """
SELECT ts_code, name FROM ths_concept_index
WHERE type = 'I' AND source_vendor = 'ifind' AND (ts_code = %(q)s OR name = %(q)s)
"""
_SQL_THS_INDUSTRY_MEMBERS = _SQL_MEMBER_QUOTES.format(
    members="""
    SELECT DISTINCT mb.code
    FROM ths_concept_member mb
    WHERE mb.concept_code = %(ts_code)s AND mb.source_vendor = 'ifind'
"""
)
#: 同名跨层时取最细的一层(L3 > L2 > L1)—— 名字相同说明作者想要的是那个粒度
_LEVEL_ORDER = {"l3": 0, "l2": 1, "l1": 2}


def _num(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _member_rows(
    members: list[dict[str, Any]], data_source: str, extra: dict[str, Any]
) -> tuple[list[dict[str, Any]], int]:
    """成员 SQL 行 → 工具行(剔已退市)· `close` 不复权收盘 · `pct_change` 前复权收盘比(跨除权也可比)."""
    rows: list[dict[str, Any]] = []
    delisted = 0
    for r in members:
        if r.get("delist_date") is not None:
            delisted += 1
            continue
        close_q, prev_q = _num(r.get("close")), _num(r.get("prev_close"))
        tmv, cmv = _num(r.get("total_mv_yi")), _num(r.get("circ_mv_yi"))
        as_of = r.get("px_date") or r.get("basic_date")
        rows.append(
            {
                "code": str(r["code"]),
                "name": str(r.get("name") or ""),
                "close": _num(r.get("close_raw")),
                "pct_change": (
                    round((close_q / prev_q - 1.0) * 100.0, 2) if close_q and prev_q else None
                ),
                "market_cap": tmv * 1e8 if tmv is not None else None,
                "circulating_market_cap": cmv * 1e8 if cmv is not None else None,
                "turnover": _num(r.get("turnover_rate")),
                "as_of": (str(as_of)[:10] if as_of is not None else None),
                "data_source": data_source,
                **extra,
            }
        )
    return rows, delisted


def ths_industry_members(query: str) -> dict[str, Any]:
    """同花顺行业(代码 `881121.TI` / `884026.TI` 或**精确**名)→ 当前成员 · 纯读(DEC-230 · 取代东财行业分类).

    返 `{query, match: {level, ths_code, ths_name} | None, rows, excluded_delisted}` · rows 与申万成员同形,
    另带 `ths_level`('l2' 二级 881 / 'l3' 三级 884)/ `ths_code` / `ths_name`。同名跨层取三级。
    """
    q = (query or "").strip()
    out: dict[str, Any] = {"query": q, "match": None, "rows": [], "excluded_delisted": 0}
    if not q:
        return out
    with db_session() as conn, conn.cursor() as cur:
        hits = [dict(r) for r in cur.execute(_SQL_THS_INDUSTRY_MATCH, {"q": q}).fetchall()]
        if not hits:
            return out
        hits.sort(
            key=lambda h: (
                0 if h["ts_code"] == q else 1,
                0 if h["ts_code"].startswith("884") else 1,
            )
        )
        match = hits[0]
        level = "l3" if match["ts_code"].startswith("884") else "l2"
        out["match"] = {"level": level, "ths_code": match["ts_code"], "ths_name": match["name"]}
        members = [
            dict(r)
            for r in cur.execute(
                _SQL_THS_INDUSTRY_MEMBERS, {"ts_code": match["ts_code"]}
            ).fetchall()
        ]
    out["rows"], out["excluded_delisted"] = _member_rows(
        members,
        "pg_ths_industry_member",
        {"ths_level": level, "ths_code": match["ts_code"], "ths_name": match["name"]},
    )
    return out


def sw_industry_members(query: str) -> dict[str, Any]:
    """申万分类(代码 `850173.SI` 或 L1/L2/L3 **精确**名)→ 当前成员 · 纯读.

    返 `{query, match: {level, sw_code, sw_name} | None, same_name_levels, rows, excluded_delisted}`;
    rows(code / name / close / pct_change / market_cap 元 / circulating_market_cap 元 /
    turnover %)外加 `as_of` / `data_source` / `sw_level` / `sw_code` / `sw_name`。不匹配 ⇒ `match=None, rows=[]`。
    `close` 是不复权收盘;`pct_change` 用前复权收盘比(跨除权也可比)。
    """
    q = (query or "").strip()
    out: dict[str, Any] = {
        "query": q,
        "match": None,
        "same_name_levels": [],
        "rows": [],
        "excluded_delisted": 0,
    }
    if not q:
        return out
    with db_session() as conn, conn.cursor() as cur:
        hits = [dict(r) for r in cur.execute(_SQL_SW_MATCH, {"q": q}).fetchall()]
        if not hits:
            return out
        hits.sort(key=lambda h: (0 if h["sw_code"] == q else 1, _LEVEL_ORDER.get(h["level"], 9)))
        match = hits[0]
        out["match"] = {
            "level": match["level"],
            "sw_code": match["sw_code"],
            "sw_name": match["sw_name"],
        }
        out["same_name_levels"] = [
            f"{h['level']}:{h['sw_code']}" for h in hits[1:] if h["sw_name"] == match["sw_name"]
        ]
        members = [
            dict(r)
            for r in cur.execute(
                _SQL_SW_MEMBERS, {"level": match["level"], "sw_code": match["sw_code"]}
            ).fetchall()
        ]
    rows, out["excluded_delisted"] = _member_rows(
        members,
        "pg_sw_industry_member",
        {"sw_level": match["level"], "sw_code": match["sw_code"], "sw_name": match["sw_name"]},
    )
    out["rows"] = rows
    return out


def exposure_by_industry(
    positions: list[dict[str, Any]], tags: dict[str, IndustryTag]
) -> dict[str, float]:
    """按行业汇总已占仓位(0-1 小数)· `unknown` 单独归一桶,**不摊到别的行业上**"""
    out: dict[str, float] = {}
    for p in positions:
        code = str(p.get("code") or "")
        try:
            pct = float(p.get("position_size") or 0.0)
        except (TypeError, ValueError):
            continue
        t = tags.get(code)
        key = (t.primary if t and t.known else None) or "(未知行业)"
        out[key] = out.get(key, 0.0) + pct
    return out


SAME_INDUSTRY_CAP: float | None = None


__all__ = [
    "SAME_INDUSTRY_CAP",
    "SW_CODE_RE",
    "THS_INDUSTRY_CODE_RE",
    "Basis",
    "IndustryTag",
    "exposure_by_industry",
    "resolve",
    "sw_industry_members",
    "ths_industry_members",
]
