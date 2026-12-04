"""名字 → 证券 的读口(`pending_work #596` · 2026-09-17)—— 否定存在句的现查回执.

## 病

2026-09-11 研判场写「上游颗粒 A 股零上市载体(长鑫 / 长江均未上市)」,而某股 XXXXXX
2026-07-27 已上市(PG `stocks` / `company_profile` 都有行)。六层归因的根因一句话:
**现有读口全是 code → name**(`get_realtime_quote_extended(codes)` / `query_company_profile(stock_code)`),
没有 name → code ⇒ agent 要验证「XX 上没上市」手里没有低摩擦工具,规则(AGENT_IDENTITY §4「否定存在句
必带现查回执」)就形同虚设。同夜 poultry 席把概念映射工具的 `name_not_found_anywhere` 读成「A 股无载体」
是同一个缺口的另一面:分类表里没有这个名字 ≠ 市场上没有这类公司。

## 读什么、答什么

- 宇宙 = `stocks`(A 股全部证券 · **含已退市** · `delist_date` 非空即 delisted)`LEFT JOIN company_profile`;
- 匹配面 = 代码精确 + 五个名字列:简称 `stocks.name` / `company_profile.a_share_name` / 公司全称
  `company_name` / 英文名 `english_name` / 曾用名 `former_names`(`>>` 串 · 如「宝 利 来>> *ST 宝投」,
  去空白后比);
- 排序 = 精确 > 前缀 > 包含,同档按上市日新到旧;
- **查无 ⇒ 返一行 `is_diagnostic`**(带宇宙时点 `stocks_as_of` 与宇宙只数)—— 它就是「截至该时点 A 股已上市 /
  曾上市证券里没有这个名字」的回执;⚠️ **未上市公司(IPO 受理 / 辅导中)本来就不在宇宙里**,
  回执只证明「没上市」,不证明「不存在这家公司」。

⚠️ 纯读(红线 8)· 调用方连接由参数传入(MCP 包装与测试各自管连接)。
"""

from __future__ import annotations

import re
from typing import Any

from psycopg.rows import dict_row

#: 候选上限(先在 SQL 侧粗筛再在 Python 侧排序 · 名字极短如「中国」时能命中上千行)
_CANDIDATE_CAP = 300
_LIMIT_CAP = 50
_WS = re.compile(r"\s+")

_SQL_CANDIDATES = """
SELECT s.code, s.name, s.list_date, s.delist_date,
       p.company_name, p.english_name, p.former_names, p.a_share_name, p.listing_date
FROM stocks s
LEFT JOIN company_profile p ON p.code = s.code
WHERE s.code = %(q)s
   OR regexp_replace(COALESCE(s.name, ''), '\\s', '', 'g') ILIKE %(like)s
   OR regexp_replace(COALESCE(p.a_share_name, ''), '\\s', '', 'g') ILIKE %(like)s
   OR regexp_replace(COALESCE(p.company_name, ''), '\\s', '', 'g') ILIKE %(like)s
   OR COALESCE(p.english_name, '') ILIKE %(like_raw)s
   OR regexp_replace(COALESCE(p.former_names, ''), '\\s', '', 'g') ILIKE %(like)s
LIMIT %(cap)s
"""
_SQL_UNIVERSE = """
SELECT count(*) AS n, count(*) FILTER (WHERE delist_date IS NULL) AS n_listed, max(updated_at) AS as_of
FROM stocks
"""

#: 名字列(机器名 → 回执里的 match_on)
_NAME_COLS: tuple[tuple[str, str], ...] = (
    ("name", "short_name"),
    ("a_share_name", "short_name"),
    ("company_name", "company_name"),
    ("english_name", "english_name"),
    ("former_names", "former_name"),
)
_RANK = {"exact": 0, "prefix": 1, "contains": 2}


def _norm(v: Any) -> str:
    return _WS.sub("", str(v or "")).lower()


def former_names_list(v: Any) -> list[str]:
    """`company_profile.former_names`(`A>> B>> C` 串)→ 去重保序列表."""
    out: list[str] = []
    for part in str(v or "").split(">>"):
        p = part.strip()
        if p and p not in out:
            out.append(p)
    return out


def rank_match(row: dict[str, Any], query: str) -> tuple[str, str] | None:
    """一行候选对查询词的最好匹配 · 返 `(match_rank, match_on)` · 不匹配 ⇒ None(纯函数).

    曾用名按 `>>` 拆开逐个比(整串做「包含」会让「宝利来」精确命中被读成包含)。
    """
    q = _norm(query)
    if not q:
        return None
    if str(row.get("code") or "") == query.strip():
        return ("exact", "code")
    best: tuple[str, str] | None = None
    for col, label in _NAME_COLS:
        names = former_names_list(row.get(col)) if col == "former_names" else [row.get(col)]
        for nm in names:
            n = _norm(nm)
            if not n:
                continue
            if n == q:
                kind = "exact"
            elif n.startswith(q):
                kind = "prefix"
            elif q in n:
                kind = "contains"
            else:
                continue
            if best is None or _RANK[kind] < _RANK[best[0]]:
                best = (kind, label)
    return best


def resolve_security(conn: Any, query: str, limit: int = 10) -> list[dict[str, Any]]:
    """名字 / 简称 / 曾用名 / 英文名 / 代码 → 证券(精确 > 前缀 > 包含)· 查无返一行诊断(见模块头注)."""
    q = (query or "").strip()
    limit = max(1, min(int(limit), _LIMIT_CAP))
    if not q:
        raise ValueError("query 不能为空")
    q_ns = _WS.sub("", q)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_CANDIDATES,
            {"q": q, "like": f"%{q_ns}%", "like_raw": f"%{q}%", "cap": _CANDIDATE_CAP},
        )
        cands = [dict(r) for r in cur.fetchall()]
        ranked: list[tuple[int, str, dict[str, Any], tuple[str, str]]] = []
        for r in cands:
            m = rank_match(r, q)
            if m is None:
                continue
            listing = r.get("list_date") or r.get("listing_date")
            ranked.append((_RANK[m[0]], str(listing or ""), r, m))
        if not ranked:
            cur.execute(_SQL_UNIVERSE)
            u = cur.fetchone() or {}
            as_of = u.get("as_of")
            return [
                {
                    "is_diagnostic": True,
                    "result_kind": "no_security_match",
                    "query": q,
                    "stocks_as_of": str(as_of) if as_of is not None else None,
                    "universe_n": u.get("n"),
                    "universe_listed_n": u.get("n_listed"),
                    "note": (
                        f"【查询回执 · 非数据行】A 股证券宇宙(`stocks` · 含已退市 · 截至 {as_of})的代码 / 简称 / "
                        f"公司全称 / 英文名 / 曾用名里都没有「{q}」⇒ 可写「截至该时点未在 A 股上市」并引本回执;"
                        "⚠️ 未上市公司(IPO 受理 / 辅导中)本来就不在宇宙里 —— 本回执证明「没上市」,"
                        "不证明「没有这家公司」。换简称 / 全称 / 英文名再查一次更稳。"
                    ),
                }
            ]
    # 精确 > 前缀 > 包含;同档上市日新到旧(空日期最后);再按代码(三次稳定排序)
    ranked.sort(key=lambda t: str(t[2].get("code")))
    ranked.sort(key=lambda t: t[1], reverse=True)
    ranked.sort(key=lambda t: t[0])
    out: list[dict[str, Any]] = []
    for _, _, r, (kind, on) in ranked[:limit]:
        listing = r.get("list_date") or r.get("listing_date")
        delist = r.get("delist_date")
        out.append(
            {
                "code": str(r["code"]),
                "name": r.get("name") or r.get("a_share_name"),
                "status": "delisted" if delist is not None else "listed",
                "listing_date": str(listing)[:10] if listing is not None else None,
                "delist_date": str(delist)[:10] if delist is not None else None,
                "company_name": r.get("company_name"),
                "english_name": r.get("english_name"),
                "former_names": former_names_list(r.get("former_names")),
                "match_rank": kind,
                "match_on": on,
            }
        )
    return out


__all__ = ["former_names_list", "rank_match", "resolve_security"]
