"""板块/主题名 → 分类体系 + 代码 的**单一真相**解析器(DEC-173 批4 B 组 · 0 LLM 纯 SQL)

⚠️ DEC-173 钦定(2026-08-08)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-173-post-v4-week1-fixes.md §13 B 组

## 为什么需要它(台账 B1/B2/B3 是同一个病)

三条报的都是「查不到」,真核下来**三条全是「没查对地方」**:

| 台账原话 | 2026-08-08 生产库真核 |
|---|---|
| `get_theme_sentiment('半导体')` 返 0 · 「工具认不出这三个字」 | 半导体是**行业**板块不是**概念**板块。该工具只查 `stock_board_concept_name_em`。真数据在 `industry_flow_history`(半导体)/ 同花顺行业指数 `881121.TI 半导体`(`ths_concept_index` type='I')/ 申万 `801081.SI 半导体`。概念侧最近的叫「第三代半导体」 |
| `query_concept_flow('医疗器械')` realtime 与 5d 均返空 | 概念表里它叫「**医疗器械概念**」(带「概念」二字);同名的「医疗器械」在**行业**表里 |
| 申万二级「医疗器械」代码未定位 · 「801155 是中药Ⅱ、801156 是医疗服务,两层都不可用」 | 申万二级医疗器械 = **`801153.SI`**,`sw_industry_member` 与 `sw_industry_daily`(19,316 行)里都有。688161 威高骨科自己那行就写着 `l2_code=801153.SI / l2_name=医疗器械 / l3_name=医疗耗材`。报告是**猜相邻码**,没查成分表 |

⇒ 病根不是数据缺,是**三套分类体系(概念 / 行业 / 申万三级)名字互不相通,而工具各查各的一套**,
查空了又只回一个 `[]`,读的人只能理解成「没有」。这与 ISSUE-14「把空集当 negative evidence」
是同一型,只不过发生在**分类维**而不是**信源维**。

## 治法

1. 一张**跨体系解析表**(本模块 · 现查现算,不落新表 —— 名字随行情源变,快照必然过期)
2. 查空的工具**追加显式诊断**,复用批2 已立的 `no_match_in_covered_sources` 语义
   (**不造第二套**),并把「它其实在哪个体系里、代码是多少」直接写进去
3. 匹配三档:精确 → 目标含查询词 → 查询词含目标(「医疗器械」↔「医疗器械概念」两向都能通)
"""

from __future__ import annotations

from typing import Any

from src.core.logging import get_logger

logger = get_logger("db")

# (taxonomy, 表, 名字列, 代码列 | None, 一句话用途)
# ⚠️ 五张表全是 iFinD 单写(DEC-230 D2 / D3 / D3-B)· 行数随写方变,别在这里硬写(铁律 40.3 #1)
_SOURCES: list[tuple[str, str, str, str | None, str]] = [
    (
        "concept",
        "concept_flow_history",
        "concept_name",
        None,
        "同花顺现行概念资金流(iFinD 成分求和 · query_concept_flow 读的就是它)",
    ),
    (
        "industry",
        "industry_flow_history",
        "sector_name",
        None,
        "同花顺行业资金流(iFinD 成分求和 · query_industry_flow)",
    ),
    (
        "industry_index",
        "ths_concept_index",
        "name",
        "ts_code",
        "同花顺行业指数K线(query_industry_index · 二级 881 / 三级 884)",
    ),
    ("sw_l1", "sw_industry_member", "l1_name", "l1_code", "申万一级"),
    ("sw_l2", "sw_industry_member", "l2_name", "l2_code", "申万二级"),
    ("sw_l3", "sw_industry_member", "l3_name", "l3_code", "申万三级"),
]


#: 同一张表装着多个体系时的行过滤(本模块常量 · 拼进 SQL)
_SOURCE_WHERE: dict[str, str] = {"industry_index": "type = 'I'"}


def resolve_sector_name(conn: Any, name: str, *, per_source_limit: int = 6) -> dict[str, Any]:
    """把一个中文板块/主题名解析到所有分类体系(精确 → 含 → 被含)

    返回 {query, matches:[{taxonomy,name,code,table,match:'exact'|'contains'|'contained_by',hint}],
          searched, note}。**永不抛** —— 单表失败隔离并如实登记到 `errors`,
    因为本函数的调用场景就是「别的查询已经空了」,再抛一次只会把诊断也弄没。
    """
    q = (name or "").strip()
    out: dict[str, Any] = {
        "query": q,
        "matches": [],
        "searched": [f"{t}({tbl})" for t, tbl, _, _, _ in _SOURCES],
        "errors": {},
    }
    if not q:
        return out
    for taxonomy, table, col, code_col, hint in _SOURCES:
        sel = f"DISTINCT {col} AS nm" + (f", {code_col} AS cd" if code_col else ", NULL AS cd")
        try:
            with conn.cursor() as cur:
                where = _SOURCE_WHERE.get(taxonomy, "TRUE")
                cur.execute(
                    f"SELECT {sel} FROM {table} "  # noqa: S608 · 表/列/过滤全为本模块常量
                    f"WHERE {where} AND ({col} = %(q)s OR {col} LIKE %(like)s OR %(q)s LIKE '%%' || {col} || '%%') "
                    f"ORDER BY 1 LIMIT %(lim)s",
                    {"q": q, "like": f"%{q}%", "lim": per_source_limit},
                )
                rows = cur.fetchall()
        except Exception as e:  # noqa: BLE001 · 单源失败隔离 · 诊断不许因为一张表挂掉而整体消失
            out["errors"][taxonomy] = f"{type(e).__name__}: {e!s:.120}"
            logger.warning(f"resolve_sector_name · {table} 查失败 · {type(e).__name__}: {e}")
            continue
        for r in rows:
            nm = str(_get(r, "nm", 0) or "")
            if not nm:
                continue
            out["matches"].append(
                {
                    "taxonomy": taxonomy,
                    "name": nm,
                    "code": _get(r, "cd", 1),
                    "table": table,
                    "match": "exact" if nm == q else ("contains" if q in nm else "contained_by"),
                    "hint": hint,
                }
            )
    # 精确优先 → 目标含查询词 → 查询词含目标(后者最弱:「医疗器械概念」查「医疗器械」时才用得上)
    order = {"exact": 0, "contains": 1, "contained_by": 2}
    out["matches"].sort(key=lambda m: (order[m["match"]], m["taxonomy"], m["name"]))
    return out


def _get(row: Any, key: str, idx: int) -> Any:
    """行访问兼容 dict_row 与 tuple conn(铁律 26 对偶条款:本模块被 MCP 直连与 pool 双端消费)"""
    if isinstance(row, dict):
        return row.get(key)
    return row[idx]


def suggestion_text(res: dict[str, Any], *, self_taxonomy: str) -> str:
    """把解析结果写成一句人能直接照做的话(嵌进空结果诊断)

    self_taxonomy = 发起查询的那个工具自己的分类体系;同体系命中要单独点出来
    (那是「名字差几个字」,跟「查错体系」是两种完全不同的修法)。
    """
    ms = res.get("matches") or []
    if not ms:
        return (
            f"「{res['query']}」在概念/行业/申万三套分类里都没有近似名 —— "
            "这一条才是真的「覆盖内没有」,不是名字没对上。"
        )
    same = [m for m in ms if m["taxonomy"] == self_taxonomy]
    other = [m for m in ms if m["taxonomy"] != self_taxonomy]
    parts: list[str] = []
    if same:
        parts.append(
            "同体系里名字不完全一样:"
            + " / ".join(f"「{m['name']}」" for m in same[:4])
            + "(照这个名字重查即可)"
        )
    if other:
        parts.append(
            "它其实在别的分类体系里:"
            + " / ".join(
                f"{m['taxonomy']}「{m['name']}」" + (f"={m['code']}" if m["code"] else "")
                for m in other[:6]
            )
        )
    # `#603`(2026-09-17):申万命中过去只给了码,拿码却取不到成员 ⇒ 把成员读口直接写出来
    sw = next((m for m in ms if str(m["taxonomy"]).startswith("sw_") and m.get("code")), None)
    if sw is not None:
        parts.append(
            f"申万成员走 `get_industry_members(industry_name='{sw['code']}', taxonomy='sw')`(PG · 当前成员去重)"
        )
    # DEC-230:同花顺二级 / 三级行业(881 / 884)同样有成员读口
    ths = next(
        (
            m
            for m in ms
            if m["taxonomy"] == "industry_index"
            and str(m.get("code") or "").startswith(("881", "884"))
        ),
        None,
    )
    if ths is not None:
        parts.append(
            f"同花顺行业成员走 `get_industry_members(industry_name='{ths['code']}', taxonomy='ths')`(PG · iFinD 当前成员)"
        )
    return " · ".join(parts)


__all__ = ["resolve_sector_name", "suggestion_text"]
