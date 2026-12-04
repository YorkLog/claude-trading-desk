"""一致预期上修事件读侧(`consensus_report_rc` 的消费入口 · 2026-08-11)

## 为什么读的是"上修事件"而不是原始研报行

原始行 = 券商 × 报告日 × 预测年度,一只热门票一年上千行。**判断需要的不是行,是变化**:

> 谁在哪天,把哪一年的 EPS,从多少改到了多少 —— 以及**这是不是第一家**。

立表时的假设是「首家上修」领先一致预期均值 2-6 周(DEC-109 北极星 · Cohen-Frazzini 经济链可预测)——
**已被 DEC-263 E2 本库检验证伪**(见下「用」一行):首家上修是研究层线索读数,不是领先信号。

## 与 `consensus_history` 的分工(两张表都留 · 不是替代)

| | `consensus_history`(旧) | `consensus_report_rc`(新) |
|---|---|---|
| 形态 | 每周**自拍截面快照** | **逐份研报明细** |
| 起点 | 2026-05-06(3 个月) | 可回补 ≥2022(4 年) |
| 强项 | `org_count` 截面口径(`industry_avg` 随 DEC-230 换 iFinD 后为空) | **券商维 + 真 report_date + 目标价 + 评级** |
| 能答 | 「本周均值比上周高吗」 | 「**谁先动的**」「幅度分位」「上修后 t20 超额」 |

⇒ 截面问题查旧表,**时序与归因问题查本模块**。

## 谁写 / 谁读 / 怎么用

- 写 = `src/fetch/consensus_rc.py`(19:50 日更 + 一次性 4 年回补)
- 读 = 本模块 → MCP `query_consensus_revision`
- 用 = **叙事温度计**(2026-10-03 按 DEC-263 E2 改读法):DEC-263 E2 本库检验:首家 EPS 上修 >2% 后 t20 中位 −1.27% vs 基准 −0.53% · n=1,367,跟进上修更差 ⇒
  研报 / 一致预期是对已发生价格的追认,**不是早期信号、不当兑现窗内的反证**;卖方覆盖阶段(`sellside_stage`)
  过度共识 = 拥挤读数。原「资金流入 ∧ 上修 = 吸筹坐实」读法作废 —— 吸筹 / 派发看博弈表建仓 / 派发签名。

🔴 **纪律**:只进信息面与 LLM 判断输入,**不进任何机械闸**(要改读法 ⇒ 一句提案交用户· DEC-226 无到期检验)。
"""

from __future__ import annotations

import re
from datetime import date as date_type
from datetime import timedelta
from typing import Any

from src.core.const_probe import probe_gate
from src.db.pool import db_session

_SQL_ROWS = """
SELECT ts_code, report_date, org_name, quarter, stock_name, report_type,
       eps, np, tp AS total_profit, min_price, max_price, rating, report_title
FROM consensus_report_rc
WHERE ts_code = %(code)s AND report_date BETWEEN %(start)s AND %(end)s
ORDER BY report_date DESC, org_name, quarter
"""

#: 全市场事件面:某日/某窗口内出现最多新预测的票(方向扫描用)
_SQL_TOP = """
SELECT ts_code, max(stock_name) AS stock_name,
       count(*) AS rows_n,
       count(DISTINCT org_name) AS orgs_n,
       max(report_date) AS last_date
FROM consensus_report_rc
WHERE report_date BETWEEN %(start)s AND %(end)s
GROUP BY ts_code
ORDER BY orgs_n DESC, rows_n DESC
LIMIT %(limit)s
"""


def _f(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


_ORG_SUFFIXES: tuple[str, ...] = (
    "证券股份有限公司",
    "证券有限责任公司",
    "股份有限公司",
    "有限责任公司",
    "有限公司",
    "证券研究所",
    "研究所",
    "证券",
    "公司",
    "股份",
    "集团",
    "国际",
)
_ORG_PAREN_RE = re.compile(r"[(\uff08][^)\uff09]*[)\uff09]")


def normalize_org_name(name: Any) -> str:
    """机构名归一(ISSUE-0904C):去空白 / 括号注 / 常见后缀(可重复剥)· 空 ⇒ '?'."""
    s = _ORG_PAREN_RE.sub("", str(name or "")).replace(" ", "").replace("　", "").strip()
    changed = True
    while changed and len(s) > 2:
        changed = False
        for suf in _ORG_SUFFIXES:
            if s.endswith(suf) and len(s) > len(suf) + 1:
                s = s[: -len(suf)]
                changed = True
                break
    return s or "?"


def sell_side_targets(rows: list[dict[str, Any]], close: float | None = None) -> dict[str, Any]:
    """卖方目标价汇总(阶段 1 项4 · 2026-08-16 · 治 ISSUE-0815B)

    **每家券商只取它最新一份报告的目标价**(同一份研报会按预测年度拆成多行,
    不去重会把一家的观点数三遍 —— 真核样本里 603733/301087 都是一份研报三行)。

    字段语义(真核定名,别再猜):
    - `min_price` 两者都有时 = 区间下沿;**只有它时 = 单点目标价**(18,983 行,占比最大的形态)
    - `max_price` = 区间上沿(仅 346 行有)
    - ⇒ `target_high = COALESCE(max_price, min_price)`,`target_low = min_price`

    Returns:
        {orgs_n, target_low_median, target_high_median, target_high_max,
         upside_pct_median(相对 close), rows[](逐家最新), coverage_note}
        · 无任何目标价 → `orgs_n=0` 且 note 写明「该票无卖方目标价」(**不是故障**)
    """
    latest: dict[str, dict[str, Any]] = {}
    raw_names: dict[str, set[str]] = {}
    for r in rows:
        lo, hi = _f(r.get("min_price")), _f(r.get("max_price"))
        if lo is None and hi is None:
            continue
        org = str(r.get("org_name") or "?")
        key = normalize_org_name(org)  # ISSUE-0904C · 按归一名去重,显示名取最新那份的原名
        raw_names.setdefault(key, set()).add(org)
        d = str(r.get("report_date") or "")
        if key not in latest or d > latest[key]["report_date"]:
            latest[key] = {
                "org_name": org,
                "org_key": key,
                "report_date": d,
                "target_low": lo,
                "target_high": hi if hi is not None else lo,
                "rating": r.get("rating"),
            }
    picks = sorted(latest.values(), key=lambda x: x["report_date"], reverse=True)
    # 机械判据(ISSUE-0904C verify):同一票下两条 org_name 归一后相同 ⇒ 点名(消费方印到卡面/包里)
    dup_orgs = {k: sorted(v) for k, v in raw_names.items() if len(v) > 1}
    if not picks:
        return {
            "orgs_n": 0,
            "target_low_median": None,
            "target_high_median": None,
            "target_high_max": None,
            "upside_pct_median": None,
            "rows": [],
            "dup_orgs": {},
            "note": "该票窗口内无卖方目标价 —— **不是故障**:全市场近 180 天覆盖约 61%,"
            "小盘/低覆盖票本就没有。三档锚 high 端此时缺这条交叉验证腿,应如实标注。",
        }

    def _med(vals: list[float]) -> float | None:
        v = sorted(x for x in vals if x is not None)
        if not v:
            return None
        m = len(v) // 2
        return round(v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2.0, 3)

    hi_med = _med([p["target_high"] for p in picks])
    lo_med = _med([p["target_low"] for p in picks])
    upside = (
        round((hi_med / close - 1.0) * 100.0, 2)
        if (hi_med is not None and close and close > 0)
        else None
    )
    return {
        "orgs_n": len(picks),
        "target_low_median": lo_med,
        "target_high_median": hi_med,
        "target_high_max": max((p["target_high"] for p in picks if p["target_high"]), default=None),
        "upside_pct_median": upside,
        "rows": picks[:12],
        "dup_orgs": dup_orgs,
        "note": "每家券商只取其最新一份报告(同一研报按预测年度拆多行,不去重会把一家数三遍)"
        + (
            "· ⚠️ 机构名归一合并(ISSUE-0904C):"
            + " / ".join(f"{k}←{'|'.join(v)}" for k, v in dup_orgs.items())
            if dup_orgs
            else ""
        ),
    }


_FLAT_PCT = 0.5


def _revisions(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """同一(券商, 预测年度)序列上的**盈利预测**变化 = 上修/下修事件。

    ⚠️ **只在同一券商内部比**:不同券商的预测本来就不同,跨券商比是噪声不是修正。

    ---

    ## 🔴 阶段 1 项3(2026-08-16)· 口径从 `eps` 换到 `np` —— 治 ISSUE-0815A

    **病**:送股/转增后每股盈利被机械摊薄(100 股变 140 股,每股自然变少,而公司一分钱没少赚),
    旧码按 `eps` 绝对值比 ⇒ **送转过的票被系统性误判为「共识下修」**。

    **已实证造成一次错误减仓**:2026-08-14 裁决庭对 **XXXXXX 某股**提减仓,
    自陈「唯一支持减仓的证据是 revision 上修 2 / 下修 9」——
    而 XXXXXX 在 **2026-06-11 总股本 ×N**(真核 `daily_basic_daily`,同窗内 2025-05-28 还有一次 ×N)。

    **受害面不止一票**(真核 @2026-08-16):近 365 天 **2,159** 只发生过股本变动、
    **474** 只变动 >15%;其中**有券商覆盖 ∧ 近 180 天股本变动 >15% 的 = 248 只**
    —— 这 248 只的 `direction` 全都系统性偏向「下修」。

    ### 治法:比 `np`(净利润)而不是 `eps` —— 而不是去 join 股本序列做归一

    真核发现 `consensus_report_rc.np` 覆盖 **63,799/65,197 = 97.9%**,
    且 `np / eps ≈ N`(= XXXXXX 的总股本 N.7 万股)⇒ **`np` 本身就是股本中性的**。
    ⇒ 不需要 join `daily_basic_daily` 的股本时间线(那条路要处理停牌/新股/回补缺口,
    多一个可能静默失败的依赖),**直接换度量即可**。

    ### 效果(同一批真实数据 · XXXXXX 近 180 天 42 行)

    | 口径 | 事件数 | 上修 | 下修 |
    |---|---|---|---|
    | 旧 `eps` | 13 | **3** | **10** |
    | 新 `np` | 16 | **11** | **5** |

    逐家核对与 ISSUE 里的人工还原**完全一致**:国盛 **+0.0%**(纯摊薄)· 高盛 **+7.1%** ·
    华鑫 **+61.4%** · 长江 2026Q4 **+9.2%**。

    ### 为什么是**改默认值**,不是新增一个 `direction_adjusted` 字段

    ISSUE 原修复建议是「新增 `direction_adjusted`,旧字段保留但文档标注勿裸用」。
    **不采纳**:本项目反复栽在「加了字段/体检 ≠ 有人消费」(铁律 36.2 / DEC-173 §16),
    而 `direction` 已有两个在跑的消费方(MCP 返回体 + 证据包 seg2)。
    留一个错的默认值 + 一句文档注解 = **默认路径继续错**。
    ⇒ `direction`/`change_pct` **直接是正确口径**,旧口径以 `*_eps` 后缀保留供审计。
    """
    by_key: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in rows:
        # ISSUE-0904C · 同券商改名后的两份也要配对(按归一名),否则中间那次修正读不到
        by_key.setdefault((normalize_org_name(r["org_name"]), str(r["quarter"])), []).append(r)
    events: list[dict[str, Any]] = []
    for (org, qt), seq in by_key.items():
        seq = sorted(seq, key=lambda x: x["report_date"])
        for prev, cur in zip(seq, seq[1:], strict=False):
            pe, ce = _f(prev.get("eps")), _f(cur.get("eps"))
            pn, cn = _f(prev.get("np")), _f(cur.get("np"))
            # 主口径 np(股本中性);两端任一缺 np 才退回 eps,并如实标 basis
            if pn is not None and cn is not None and pn != 0:
                basis, pv, cv = "np", pn, cn
            elif pe is not None and ce is not None and pe != 0:
                basis, pv, cv = "eps", pe, ce
            else:
                continue
            # 🔴 **完全没变 = 不是事件**(券商原样重申一遍预测),与旧行为一致。
            #    `flat` 只留给「变了但幅度可忽略」——那才是送转摊薄残差该落的格。
            #    两者混在一起会让 `flat_n` 把「重申」也算进去,读起来像有一堆修正其实没有。
            if pv == cv:
                continue
            chg = round((cv / pv - 1.0) * 100.0, 2)
            direction = "flat" if abs(chg) < _FLAT_PCT else ("up" if cv > pv else "down")
            probe_gate(  # ISSUE-0817C 轨2:摊薄残差带(hit = 判成 flat)
                "consensus_revision.FLAT_PCT",
                value=abs(chg),
                threshold=_FLAT_PCT,
                hit=abs(chg) < _FLAT_PCT,
            )
            chg_eps = (
                round((ce / pe - 1.0) * 100.0, 2)
                if (pe is not None and ce is not None and pe != 0)
                else None
            )
            events.append(
                {
                    "report_date": str(cur["report_date"]),
                    "org_name": org,
                    "quarter": qt,
                    "eps_from": pe,
                    "eps_to": ce,
                    "np_from": pn,
                    "np_to": cn,
                    # 🔴 主口径 = 股本中性(np)· 送转不再被读成下修
                    "change_pct": chg,
                    "direction": direction,
                    "basis": basis,
                    # 旧口径留档供审计:两者差得大 = 期间发生过送转/配股/增发
                    "change_pct_eps": chg_eps,
                    "dilution_gap_pp": (
                        round(chg - chg_eps, 2) if chg_eps is not None and basis == "np" else None
                    ),
                    "prev_date": str(prev["report_date"]),
                }
            )
    return sorted(events, key=lambda e: e["report_date"], reverse=True)


#: 公开别名 —— 证据包 seg2 复用同一套「只在同券商同预测年度内比」的语义。
#: ⚠️ 不要在别处另写一份:跨券商比 EPS 是噪声不是修正,这条会静默出错
#: (`tests/unit/db/test_consensus_revision.py` 钉住了三条语义)。
compute_revisions = _revisions


def query_consensus_revision(
    code: str | None = None, days_back: int = 180, limit: int = 300
) -> dict[str, Any]:
    """单票上修事件时序;`code=None` 时改出全市场覆盖热度榜(方向扫描面)。"""
    end = date_type.today()
    start = end - timedelta(days=max(1, days_back))
    close: float | None = None
    with db_session() as conn, conn.cursor() as cur:
        if code:
            cur.execute(_SQL_ROWS, {"code": code, "start": start, "end": end})
            rows = [dict(r) for r in cur.fetchall()]
            # 目标价要换算成 upside 才有判读价值 ⇒ 取最新收盘价(拿不到就只报绝对目标价)
            cur.execute(
                "SELECT close FROM daily_basic_daily WHERE code = %(c)s "
                "ORDER BY trade_date DESC LIMIT 1",
                {"c": code},
            )
            crow = cur.fetchone()
            close = _f(dict(crow).get("close")) if crow else None
        else:
            cur.execute(_SQL_TOP, {"start": start, "end": end, "limit": limit})
            top = [
                {
                    "ts_code": str(r["ts_code"]),
                    "stock_name": r["stock_name"],
                    "rows_n": int(r["rows_n"]),
                    "orgs_n": int(r["orgs_n"]),
                    "last_date": str(r["last_date"]),
                }
                for r in cur.fetchall()
            ]
            return {
                "mode": "market_coverage",
                "window": [str(start), str(end)],
                "rows": top,
                "notes": [
                    "orgs_n = 窗口内出预测的券商家数 · 覆盖跃迁 = 新主线动能 proxy",
                    "🔴 只进信息面,不进闸",
                ],
            }

    events = _revisions(rows)
    ups = [e for e in events if e["direction"] == "up"]
    downs = [e for e in events if e["direction"] == "down"]
    flats = [e for e in events if e["direction"] == "flat"]
    first_up = min(ups, key=lambda e: e["report_date"]) if ups else None
    latest = rows[:20]
    notes = [
        "revisions 只在**同一券商同一预测年度**内部比 —— 跨券商比是噪声不是修正",
        "first_up = 窗口内最早的一次上修 ⇒ 「谁先动的」· 🔴 不是领先信号(DEC-263 E2 本库检验:首家 EPS 上修 >2% 后 t20 中位 −1.27% vs 基准 −0.53% · n=1,367 · 卖方追认已发生的价格)",
        "🔴 只进信息面与 LLM 判断输入,不进任何机械闸(双集合检验未做)",
        "🔴 **口径 = `np` 净利润(股本中性),不是 `eps`**(阶段1项3 · ISSUE-0815A):"
        "送转后每股盈利被机械摊薄,按 eps 比会把送转读成「共识下修」—— "
        "**已实证造成一次错误减仓**(XXXXXX · 2026-08-14 · 该票 06-11 总股本 ×N)。"
        f"`flat` = |变化| < {_FLAT_PCT}%(纯摊薄残差,不计进 up_n/down_n)。",
    ]
    # 送转/配股/增发在窗口内发生过 ⇒ 新旧口径会明显分叉,把它显式说出来
    diluted = [e for e in events if (e.get("dilution_gap_pp") or 0) >= 5.0]
    if diluted:
        notes.append(
            f"⚠️ **窗口内有 {len(diluted)} 条修正受股本变动影响**"
            f"(新旧口径差 ≥5pp · 最大 {max(e['dilution_gap_pp'] for e in diluted):+.1f}pp)"
            f" —— 若你看到别处引用的是旧 `eps` 口径 up/down,那个数是错的。"
        )
    if not rows:
        notes.append(
            "⚠️ 该票窗口内 0 行 —— 可能是低覆盖小盘(结构性稀疏 · 本身即信号),"
            "也可能是 4 年回补尚未跑到该窗口(回补从近往远,远端后到)"
        )
    _cap = max(1, min(int(limit), 300))
    _rev_list = events[:_cap]
    if len(events) > len(_rev_list):
        notes.append(
            f"⚠️ revisions 列表截到 {len(_rev_list)}/{len(events)} 条(limit={limit})—— "
            "up_n / down_n / flat_n / first_up 仍按窗口**全样本**算(W1-20 · #565)"
        )
    return {
        "mode": "single_stock",
        "code": code,
        "window": [str(start), str(end)],
        "rows_n": len(rows),
        "orgs_n": len({normalize_org_name(r["org_name"]) for r in rows}),  # ISSUE-0904C 归一计数
        "revisions": _rev_list,
        # W1-20:计数在全样本上算 · 截断显式
        "total_pairs": len(events),
        "truncated": len(events) > len(_rev_list),
        "up_n": len(ups),
        "down_n": len(downs),
        "flat_n": len(flats),
        "first_up": first_up,
        # 🔴 阶段 1 项4:`tp` 改名 `total_profit`(它是**利润总额**不是目标价)+ 真目标价另列
        "latest_reports": [
            {
                "report_date": str(r["report_date"]),
                "org_name": r["org_name"],
                "quarter": r["quarter"],
                "eps": _f(r["eps"]),
                "np": _f(r["np"]),
                "total_profit": _f(r["total_profit"]),
                "target_low": _f(r["min_price"]),
                "target_high": _f(r["max_price"]) or _f(r["min_price"]),
                "rating": r["rating"],
                "report_type": r["report_type"],
            }
            for r in latest
        ],
        "sell_side_target": sell_side_targets(rows, close=close),
        "notes": notes,
    }
