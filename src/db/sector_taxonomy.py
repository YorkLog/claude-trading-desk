"""三套分类对照表 `sector_taxonomy_map`(DEC-287 §6.1 M-2 · 2026-10-14 用户拍板 · W1-F F.2 · 0-LLM)

## 病

同一个板块在证据包里以四个名字出现、互相对不上:雷达 `sector_state_daily.sector_name`(同花顺名)· 主线表 `cluster_key`
(同花顺概念码 · 簇名可能被真名规则改成涨停原因词)· 方向图 `parallel_sectors[].sector`(研判场写的人话名)+ `concept_code`
(同花顺码)· 公募超配 `fund_sector_allocation_quarterly.l1_code`(申万一级)· 通达信横截面 `tdx_board_index.name`(通达信名)。
读的人(研判场市场主线席 · 庭段 B · 用户)得自己在脑子里把(略)「磷肥及磷化工」「化学制品」「磷化工概念」对成一个东西。

## 治法 = 一张按锚 upsert 的对照表(行锚 = 同花顺板块码 · 881 / 884 行业 · 885 / 886 概念)

| 列 | 怎么来 | 判据 |
|---|---|---|
| `sw_l1 / sw_l2` | `ths_concept_member` × `sw_industry_member` 成员重叠 | 锚板块成员落在该申万二级的比例 ≥ `OVERLAP_MIN` ⇒ `matched`;否则 `pending` 并把前 3 候选印进 `candidates` |
| `ths_concept ↔ ths_industry` | 同花顺概念 ↔ 行业成员重叠(概念锚对 884 三级优先、再 881 二级;行业锚对 885 / 886 概念) | 同一条线 `OVERLAP_MIN`(只印 · 不定 status) |
| `tdx_board` | **名字归一化**对(`concept_codes.normalize` · 精确 → 含 ≥3 字取最长)· 通达信**无成员表** | 名匹只印,不算对上 / 待裁 |
| `direction_key / display_name` | `active_directions`(active)`parallel_sectors[].concept_code` 反查 | 人话名 = 方向图 `sector`(有且各方向不冲突)否则同花顺名去「概念 / 指数」尾缀;冲突 ⇒ `pending_reasons` 加 `direction_name_conflict` |

🔴 **判据五件(铁律 50 · `OVERLAP_MIN`)**:① 定义:成员重叠比例 = |锚成员 ∩ 对侧成员| ÷ |锚成员|,≥ 此值算同一条线;② 口径:
成员 = `ths_concept_member` 当前成员(非时点 · 目录每日刷新)· 申万 = `sw_industry_member` 当前归属(一码一行);③ 初值来源:
用户 2026-10-14 拍板原话(略)(DEC-287 §6.1 M-2 · 非回测 · 回放三个数见
`docs/audits/evidence/2026-10-14-w1f/m2_replay.md`);④ 修正触发:待裁占比连续两周 > 50% ⇒ 复审线;研判场裁的行与自动结果
反向(裁到的二级重叠 < 30%)累计 ≥ 5 条 ⇒ 复审口径;⑤ 变更日志:`constant_registry`(`register_constant_change.py`)。

## 谁写 · 谁读

- 写:`run_sector_taxonomy_map()`(17:20 `sector_taxonomy_map` · 板块目录 17:10 刷完之后 · `src/fetch/sector_taxonomy_job.py` 注册)·
  只 upsert `source='auto'` 行;`source='ruled'` 行(`rule_mapping` · 研判场当晚裁 · MCP 写口归总控)不被覆盖。
- 读:证据包主线页「裁对照」块(`evidence_pack_render._render_taxonomy_ruling_block`)· 板块吸筹页 `display_name` 列(F.3)·
  公募超配经 `sw_l1_code`(F.3)· `display_name_map(conn, codes)` 给任何想印同一个名字的页。
- 表未建(0305 未跑)⇒ 读口返 {} / 页印「未建」,不毁包(W1-D M5 保存点范式)。
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from typing import Any

from src.core.logging import get_logger
from src.db.concept_codes import normalize

logger = get_logger("db")

OVERLAP_MIN = 0.60
#: 候选印几条(申万二级 / 同花顺对侧各取前 N)
CANDIDATES_N = 3
#: 「一对多」= 没有单个申万二级 ≥ OVERLAP_MIN,但前两个二级合计 ≥ 此值(板块横跨两条行业线)
ONE_TO_MANY_TOP2_MIN = 0.60
#: 同花顺板块段 → 锚类型(与 `ifind_boards.TI_SEGMENTS` 同一真相 · 这里只认 .TI 码)
_SEG_KIND: dict[str, str] = {
    "881": "industry",
    "884": "industry",
    "885": "concept",
    "886": "concept",
}

_SQL_BOARDS = """
SELECT ts_code, name, type FROM ths_concept_index
WHERE ts_code LIKE '%%.TI' AND left(ts_code, 3) IN ('881', '884', '885', '886')
"""
_SQL_THS_MEMBERS = (
    "SELECT concept_code, code FROM ths_concept_member WHERE concept_code LIKE '%%.TI'"
)
_SQL_SW_MEMBERS = "SELECT code, l1_code, l1_name, l2_code, l2_name FROM sw_industry_member"
_SQL_TDX = """
SELECT DISTINCT ON (board_code) board_code, name, idx_type FROM tdx_board_index
WHERE idx_type IN ('概念板块', '行业板块') ORDER BY board_code, trade_date DESC
"""
_SQL_DIRECTIONS = """
SELECT direction_key, parallel_sectors FROM active_directions
WHERE status = 'active' AND parallel_sectors IS NOT NULL
"""
_SQL_RULED = "SELECT anchor_code FROM sector_taxonomy_map WHERE source = 'ruled'"
_SQL_UPSERT = """
INSERT INTO sector_taxonomy_map (
    anchor_code, anchor_kind, ths_name, display_name, direction_key, direction_refs,
    ths_concept_code, ths_concept_name, ths_industry_code, ths_industry_name, peer_overlap_pct,
    tdx_board_code, tdx_board_name, sw_l1_code, sw_l1_name, sw_l2_code, sw_l2_name, overlap_pct,
    n_members, candidates, pending_reasons, status, source, computed_at
) VALUES (
    %(anchor_code)s, %(anchor_kind)s, %(ths_name)s, %(display_name)s, %(direction_key)s, %(direction_refs)s,
    %(ths_concept_code)s, %(ths_concept_name)s, %(ths_industry_code)s, %(ths_industry_name)s, %(peer_overlap_pct)s,
    %(tdx_board_code)s, %(tdx_board_name)s, %(sw_l1_code)s, %(sw_l1_name)s, %(sw_l2_code)s, %(sw_l2_name)s, %(overlap_pct)s,
    %(n_members)s, %(candidates)s, %(pending_reasons)s, %(status)s, 'auto', now()
)
ON CONFLICT (anchor_code) DO UPDATE SET
    anchor_kind = EXCLUDED.anchor_kind, ths_name = EXCLUDED.ths_name, display_name = EXCLUDED.display_name,
    direction_key = EXCLUDED.direction_key, direction_refs = EXCLUDED.direction_refs,
    ths_concept_code = EXCLUDED.ths_concept_code, ths_concept_name = EXCLUDED.ths_concept_name,
    ths_industry_code = EXCLUDED.ths_industry_code, ths_industry_name = EXCLUDED.ths_industry_name,
    peer_overlap_pct = EXCLUDED.peer_overlap_pct, tdx_board_code = EXCLUDED.tdx_board_code,
    tdx_board_name = EXCLUDED.tdx_board_name, sw_l1_code = EXCLUDED.sw_l1_code, sw_l1_name = EXCLUDED.sw_l1_name,
    sw_l2_code = EXCLUDED.sw_l2_code, sw_l2_name = EXCLUDED.sw_l2_name, overlap_pct = EXCLUDED.overlap_pct,
    n_members = EXCLUDED.n_members, candidates = EXCLUDED.candidates, pending_reasons = EXCLUDED.pending_reasons,
    status = EXCLUDED.status, computed_at = now()
WHERE sector_taxonomy_map.source = 'auto'
"""


def _rows(conn: Any, sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    real = getattr(conn, "connection", conn)
    return [
        dict(r) if not isinstance(r, dict) else r
        for r in real.execute(sql, params or {}).fetchall()
    ]


def strip_display(name: str) -> str:
    """同花顺名 → 人话名(去「概念 / 指数」尾缀 · 纯函数)· 剥完为空 ⇒ 原名."""
    s = str(name or "").strip()
    for suf in ("概念股", "概念", "指数"):
        if s.endswith(suf) and len(s) > len(suf):
            s = s[: -len(suf)]
    return s or str(name or "")


def overlap_counts(
    members: set[str], code_to_keys: dict[str, tuple[str, ...]]
) -> list[tuple[str, float]]:
    """锚成员集 × (码 → 它的对侧键)→ [(对侧键, 锚成员落在该键的比例)] 降序(纯函数)· 空锚 ⇒ []."""
    if not members:
        return []
    cnt: Counter[str] = Counter()
    for c in members:
        for k in code_to_keys.get(c, ()):
            cnt[k] += 1
    n = len(members)
    return sorted(((k, round(v / n, 4)) for k, v in cnt.items()), key=lambda x: (-x[1], x[0]))


def match_tdx_name(
    name: str, tdx: dict[str, tuple[str, str]], prefer_type: str | None
) -> tuple[str, str] | None:
    """通达信板块按名字归一化对(纯函数):精确 → 含(≥3 字 · 取最长)· 同类板块(概念 / 行业)优先 · 对不上 ⇒ None."""
    q = normalize(name)
    if not q:
        return None
    exact: list[tuple[int, str, str]] = []
    contains: list[tuple[int, int, str, str]] = []
    for code, (nm, typ) in tdx.items():
        t = normalize(nm)
        pri = 0 if (prefer_type is None or typ == prefer_type) else 1
        if t == q:
            exact.append((pri, code, nm))
        elif len(q) >= 3 and len(t) >= 3 and (q in t or t in q):
            contains.append((pri, -min(len(q), len(t)), code, nm))
    if exact:
        pri, code, nm = sorted(exact)[0]
        return code, nm
    if contains:
        pri, _, code, nm = sorted(contains)[0]
        return code, nm
    return None


def compute_taxonomy_map(conn: Any) -> list[dict[str, Any]]:
    """全量自动算一版(只读 · 返每锚一行 · 不落库)· 四张源表任一读失败整体抛(没有半份对照表这回事)."""
    boards = _rows(conn, _SQL_BOARDS)
    ths_rows = _rows(conn, _SQL_THS_MEMBERS)
    sw_rows = _rows(conn, _SQL_SW_MEMBERS)
    tdx_rows = _rows(conn, _SQL_TDX)
    dir_rows = _rows(conn, _SQL_DIRECTIONS)

    name_of: dict[str, str] = {str(b["ts_code"]): str(b["name"] or "") for b in boards}
    kind_of: dict[str, str] = {
        str(b["ts_code"]): _SEG_KIND.get(str(b["ts_code"])[:3], "concept") for b in boards
    }
    members: dict[str, set[str]] = defaultdict(set)
    code_boards: dict[str, set[str]] = defaultdict(set)
    for r in ths_rows:
        bc, c = str(r["concept_code"]), str(r["code"])
        if bc in name_of:
            members[bc].add(c)
            code_boards[c].add(bc)
    sw_l2_of: dict[str, tuple[str, ...]] = {}
    sw_l1_of: dict[str, tuple[str, ...]] = {}
    sw_name: dict[str, str] = {}
    sw_l1_of_l2: dict[str, str] = {}
    for r in sw_rows:
        c = str(r["code"])
        l1, l2 = str(r.get("l1_code") or ""), str(r.get("l2_code") or "")
        if l2:
            sw_l2_of[c] = (l2,)
            sw_name[l2] = str(r.get("l2_name") or "")
        if l1:
            sw_l1_of[c] = (l1,)
            sw_name[l1] = str(r.get("l1_name") or "")
        if l1 and l2:
            sw_l1_of_l2[l2] = l1
    tdx: dict[str, tuple[str, str]] = {
        str(r["board_code"]): (str(r["name"] or ""), str(r["idx_type"] or "")) for r in tdx_rows
    }
    refs: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in dir_rows:
        ps = r.get("parallel_sectors")
        if isinstance(ps, str):
            try:
                ps = json.loads(ps)
            except ValueError:
                ps = []
        for item in ps or []:
            if not isinstance(item, dict) or not item.get("concept_code"):
                continue
            refs[str(item["concept_code"])].append(
                {
                    "direction_key": str(r["direction_key"]),
                    "sector": str(item.get("sector") or ""),
                    "radar_only": bool(item.get("radar_only")),
                }
            )
    # 对侧键:概念锚 → 行业(884 优先于 881 · 同码两条都给,取重叠最高的那条,平手取 884)· 行业锚 → 概念
    ind_keys: dict[str, tuple[str, ...]] = {}
    con_keys: dict[str, tuple[str, ...]] = {}
    for c, bs in code_boards.items():
        ind_keys[c] = tuple(sorted(b for b in bs if kind_of.get(b) == "industry"))
        con_keys[c] = tuple(sorted(b for b in bs if kind_of.get(b) == "concept"))

    out: list[dict[str, Any]] = []
    for bc in sorted(name_of):
        kind = kind_of[bc]
        mem = members.get(bc, set())
        ths_name = name_of[bc]
        l2s = overlap_counts(mem, sw_l2_of)
        l1s = overlap_counts(mem, sw_l1_of)
        peers_raw = overlap_counts(mem, ind_keys if kind == "concept" else con_keys)
        peers = [(k, v) for k, v in peers_raw if k != bc]
        if kind == "concept":  # 884 三级优先(更细),同重叠的 881 排后
            peers.sort(key=lambda x: (-x[1], 0 if x[0].startswith("884") else 1, x[0]))
        best_l2 = l2s[0] if l2s else None
        best_l1 = l1s[0] if l1s else None
        best_peer = peers[0] if peers else None
        pending: list[str] = []
        cands: list[dict[str, Any]] = []
        for k, v in l2s[:CANDIDATES_N]:
            cands.append(
                {"taxonomy": "sw_l2", "code": k, "name": sw_name.get(k, ""), "overlap_pct": v}
            )
        for k, v in peers[:CANDIDATES_N]:
            cands.append(
                {
                    "taxonomy": "ths_industry" if kind == "concept" else "ths_concept",
                    "code": k,
                    "name": name_of.get(k, ""),
                    "overlap_pct": v,
                }
            )
        sw_matched = best_l2 is not None and best_l2[1] >= OVERLAP_MIN
        l1_matched = best_l1 is not None and best_l1[1] >= OVERLAP_MIN
        if best_l1 is not None:
            cands.append(
                {
                    "taxonomy": "sw_l1",
                    "code": best_l1[0],
                    "name": sw_name.get(best_l1[0], ""),
                    "overlap_pct": best_l1[1],
                }
            )
        if not sw_matched:
            pending.append("sw_l2_below_min" if mem else "no_members")
        if not sw_matched and len(l2s) >= 2 and (l2s[0][1] + l2s[1][1]) >= ONE_TO_MANY_TOP2_MIN:
            pending.append("one_to_many")
        d_refs = refs.get(bc, [])
        d_names = sorted({x["sector"] for x in d_refs if x.get("sector")})
        display = strip_display(ths_name)
        if len(d_names) == 1:
            display = d_names[0]
        elif len(d_names) > 1:
            pending.append("direction_name_conflict")
            cands.append({"taxonomy": "direction", "names": d_names})
        tdx_hit = match_tdx_name(ths_name, tdx, "概念板块" if kind == "concept" else "行业板块")
        if tdx_hit is None and len(d_names) == 1:
            tdx_hit = match_tdx_name(d_names[0], tdx, None)
        out.append(
            {
                "anchor_code": bc,
                "anchor_kind": kind,
                "ths_name": ths_name,
                "display_name": display,
                "direction_key": sorted(x["direction_key"] for x in d_refs)[0] if d_refs else None,
                "direction_refs": json.dumps(d_refs, ensure_ascii=False),
                "ths_concept_code": bc
                if kind == "concept"
                else (best_peer[0] if best_peer else None),
                "ths_concept_name": ths_name
                if kind == "concept"
                else (name_of.get(best_peer[0]) if best_peer else None),
                "ths_industry_code": bc
                if kind == "industry"
                else (best_peer[0] if best_peer else None),
                "ths_industry_name": ths_name
                if kind == "industry"
                else (name_of.get(best_peer[0]) if best_peer else None),
                "peer_overlap_pct": best_peer[1] if best_peer else None,
                "tdx_board_code": tdx_hit[0] if tdx_hit else None,
                "tdx_board_name": tdx_hit[1] if tdx_hit else None,
                # 申万一级只在「二级对上(取其一级)」或「一级本身 ≥ OVERLAP_MIN」时给 —— 公募超配(F.3)读它,
                # 不许拿一个 30% 重叠的一级去印超配倍数
                "sw_l1_code": (
                    sw_l1_of_l2.get(best_l2[0])
                    if (sw_matched and best_l2)
                    else (best_l1[0] if (l1_matched and best_l1) else None)
                ),
                "sw_l1_name": None,
                "sw_l2_code": best_l2[0] if (sw_matched and best_l2) else None,
                "sw_l2_name": sw_name.get(best_l2[0]) if (sw_matched and best_l2) else None,
                "overlap_pct": best_l2[1] if best_l2 else None,
                "n_members": len(mem),
                "candidates": json.dumps(cands, ensure_ascii=False),
                "pending_reasons": json.dumps(pending, ensure_ascii=False),
                "status": "matched"
                if (sw_matched and "direction_name_conflict" not in pending)
                else "pending",
            }
        )
        out[-1]["sw_l1_name"] = (
            sw_name.get(out[-1]["sw_l1_code"] or "") if out[-1]["sw_l1_code"] else None
        )
    return out


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """回放 / 日志的三个数(纯函数):自动对上 · 待裁 · 一对多(+ 方向图叫法冲突 · 名匹到通达信 · 对侧对上)."""
    n = len(rows)
    matched = sum(1 for r in rows if r["status"] == "matched")
    pend = [r for r in rows if r["status"] == "pending"]
    o2m = [
        r
        for r in rows
        if "one_to_many" in json.loads(r["pending_reasons"])
        if isinstance(r["pending_reasons"], str)
    ]
    conflict = [
        r
        for r in rows
        if "direction_name_conflict"
        in (
            json.loads(r["pending_reasons"])
            if isinstance(r["pending_reasons"], str)
            else r["pending_reasons"]
        )
    ]
    return {
        "anchors": n,
        "matched": matched,
        "pending": len(pend),
        "one_to_many": len(o2m),
        "direction_name_conflict": len(conflict),
        "tdx_named": sum(1 for r in rows if r.get("tdx_board_code")),
        "peer_matched": sum(1 for r in rows if (r.get("peer_overlap_pct") or 0) >= OVERLAP_MIN),
        "by_kind": dict(Counter(f"{r['anchor_kind']}:{r['status']}" for r in rows)),
    }


def persist_taxonomy_map(conn: Any, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """按锚 upsert(`source='auto'` 行才写;`ruled` 行原样留)· 返统计."""
    real = getattr(conn, "connection", conn)
    ruled = {str(r["anchor_code"]) for r in _rows(conn, _SQL_RULED)}
    cur = real.cursor()
    n = 0
    for r in rows:
        if r["anchor_code"] in ruled:
            continue
        cur.execute(_SQL_UPSERT, r)
        n += 1
    return {"written": n, "ruled_kept": len(ruled)}


def run_sector_taxonomy_map() -> dict[str, Any]:
    """17:20 job 入口(0-LLM · 幂等)· 表未建 ⇒ 只 warning 返 status=table_missing."""
    from src.db.pool import db_session

    with db_session() as conn:
        with conn.transaction():
            has = conn.execute("SELECT to_regclass('public.sector_taxonomy_map') AS t").fetchone()
        if not (has and (has.get("t") if isinstance(has, dict) else has[0])):
            logger.warning("sector_taxonomy_map · 表未建(0305 未跑)· 本班跳过")
            return {"status": "table_missing"}
        rows = compute_taxonomy_map(conn)
        stats = persist_taxonomy_map(conn, rows)
        conn.commit()
    out = {"status": "ok", **summarize(rows), **stats}
    logger.info(f"sector_taxonomy_map: {out}")
    return out


def rule_mapping(
    conn: Any,
    anchor_code: str,
    *,
    ruled_by: str,
    note: str,
    sw_l2_code: str | None = None,
    sw_l1_code: str | None = None,
    display_name: str | None = None,
    tdx_board_code: str | None = None,
    no_mapping: bool = False,
) -> dict[str, Any]:
    """研判场裁对照(写口 · MCP 包装归总控):把一条锚改成 `source='ruled' / status='ruled'`,给的列覆盖、没给的留自动值.

    `note` ≥ 6 字(裁的依据一句);锚不存在 ⇒ ValueError(先跑自动一版)。申万名随码从 `sw_industry_member` 现查,查不到拒收。

    🔴 `no_mapping=True` = 裁「不对照」(2026-10-15 夜 · 研判场首用 3 锚裁不对照而写口无此选项 ⇒ 只进终稿、
    次夜仍在待裁堆里):**清空申万 / 通达信对照列**(待裁行常带自动低重叠候选 —— 冷链 tdx 880757 / 中俄贸易 tdx 880610 ·
    全表 85 条待裁行带自动申万一级;「只写 note 不给列」会把它们当成已裁的对照留下,意思正相反)· 可同给 `display_name`;
    与 `sw_l2_code` / `sw_l1_code` 互斥。
    🔴 2026-10-16(`pending_work#945` · 10-15 夜市场主线席 16 锚 21 次调用实测):**`no_mapping` + `tdx_board_code`** =
    「申万不对照 · 通达信用这个」一笔写完。原来两者互斥 ⇒ 只能先 no_mapping 清两套、再第二笔补回 TDX,而第二笔把第一笔的
    「不对照」理由覆盖掉。另:同一锚 6 小时内(同一会话)再裁 ⇒ 理由**追加**不覆盖。
    """
    if len(str(note or "").strip()) < 6:
        raise ValueError("裁对照须带依据 note(≥6 字)")
    if no_mapping and (sw_l2_code or sw_l1_code):
        raise ValueError("no_mapping(裁申万不对照)与 sw_l2_code / sw_l1_code 互斥")
    real = getattr(conn, "connection", conn)
    # 🔴 铁律 26 对偶条款(2026-10-14 合并核 · MCP 烟雾测试抓到):MCP 写口 `rule_sector_taxonomy` 用元组连接直连,
    #    游标级收口 dict_row ⇒ tuple / dict 两端都对(原写法在元组连接下 `dict(nm)` 炸)
    from psycopg.rows import dict_row

    cur = real.cursor(row_factory=dict_row)
    row = cur.execute(
        "SELECT anchor_code FROM sector_taxonomy_map WHERE anchor_code = %s", (anchor_code,)
    ).fetchone()
    if row is None:
        raise ValueError(f"锚 {anchor_code} 不在对照表(先跑 run_sector_taxonomy_map)")
    sets: list[str] = [
        "source = 'ruled'",
        "status = 'ruled'",
        "ruled_at = now()",
        "ruled_by = %(by)s",
        # 同一会话(6 小时内)再裁同一锚 ⇒ 理由追加(已含同句不重复);隔夜重裁 ⇒ 覆盖(那是新的裁决)
        "ruled_note = CASE WHEN status = 'ruled' AND ruled_at > now() - interval '6 hours'"
        " AND COALESCE(ruled_note, '') <> '' AND position(%(note)s in ruled_note) = 0"
        " THEN ruled_note || ' ‖ ' || %(note)s"
        " WHEN status = 'ruled' AND ruled_at > now() - interval '6 hours'"
        " AND position(%(note)s in COALESCE(ruled_note, '')) > 0 THEN ruled_note"
        " ELSE %(note)s END",
    ]
    params: dict[str, Any] = {"by": ruled_by, "note": note, "anchor": anchor_code}
    if no_mapping:
        sets += [
            "sw_l2_code = NULL",
            "sw_l2_name = NULL",
            "sw_l1_code = NULL",
            "sw_l1_name = NULL",
        ]
        if not tdx_board_code:
            sets += ["tdx_board_code = NULL", "tdx_board_name = NULL"]
        prefix = "申万不对照" if tdx_board_code else "不对照"
        if not str(note).lstrip().startswith(prefix):
            params["note"] = f"{prefix} · {note}"
    if sw_l2_code:
        nm = cur.execute(
            "SELECT l2_name, l1_code, l1_name FROM sw_industry_member WHERE l2_code = %s LIMIT 1",
            (sw_l2_code,),
        ).fetchone()
        if nm is None:
            raise ValueError(f"申万二级 {sw_l2_code} 不在 sw_industry_member")
        nm = dict(nm) if not isinstance(nm, dict) else nm
        sets += [
            "sw_l2_code = %(l2)s",
            "sw_l2_name = %(l2n)s",
            "sw_l1_code = %(l1)s",
            "sw_l1_name = %(l1n)s",
        ]
        params |= {
            "l2": sw_l2_code,
            "l2n": nm["l2_name"],
            "l1": nm["l1_code"],
            "l1n": nm["l1_name"],
        }
    elif sw_l1_code:
        nm = cur.execute(
            "SELECT l1_name FROM sw_industry_member WHERE l1_code = %s LIMIT 1", (sw_l1_code,)
        ).fetchone()
        if nm is None:
            raise ValueError(f"申万一级 {sw_l1_code} 不在 sw_industry_member")
        nm = dict(nm) if not isinstance(nm, dict) else nm
        sets += ["sw_l1_code = %(l1)s", "sw_l1_name = %(l1n)s"]
        params |= {"l1": sw_l1_code, "l1n": nm["l1_name"]}
    if display_name:
        sets.append("display_name = %(dn)s")
        params["dn"] = display_name
    if tdx_board_code:
        nm = cur.execute(
            "SELECT name FROM tdx_board_index WHERE board_code = %s ORDER BY trade_date DESC LIMIT 1",
            (tdx_board_code,),
        ).fetchone()
        if nm is None:
            raise ValueError(f"通达信板块 {tdx_board_code} 不在 tdx_board_index")
        nm = dict(nm) if not isinstance(nm, dict) else nm
        sets += ["tdx_board_code = %(tdx)s", "tdx_board_name = %(tdxn)s"]
        params |= {"tdx": tdx_board_code, "tdxn": nm["name"]}
    cur.execute(
        f"UPDATE sector_taxonomy_map SET {', '.join(sets)} WHERE anchor_code = %(anchor)s",  # noqa: S608 · 列名全为本模块常量
        params,
    )
    return {
        "anchor_code": anchor_code,
        "ruled_by": ruled_by,
        "no_mapping": bool(no_mapping),
        "set": [s.split(" = ")[0] for s in sets],
    }


def display_name_map(conn: Any, codes: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """{同花顺码: {display_name, ths_name, direction_key, sw_l1_code, sw_l1_name, sw_l2_name, tdx_board_name, status}} · 表未建 / 读失败 ⇒ {}(只 warning).

    🔴 读方在写路径里调它时自己包保存点(`with conn.transaction()`)—— 本函数不假设有事务。
    """
    try:
        if codes is not None and not codes:
            return {}
        sql = (
            "SELECT anchor_code, display_name, ths_name, direction_key, sw_l1_code, sw_l1_name, sw_l2_name, "
            "tdx_board_name, status FROM sector_taxonomy_map"
            + (" WHERE anchor_code = ANY(%(codes)s)" if codes is not None else "")
        )
        params = {"codes": list(codes)} if codes is not None else None
        # 🔴 自带保存点:表未建时 SELECT 抛错会把外层事务打成 aborted —— 先回滚到保存点再 except,读方的后续 SQL 才活着
        tx = getattr(getattr(conn, "connection", conn), "transaction", None)
        if callable(tx):
            with tx():
                rows = _rows(conn, sql, params)
        else:
            rows = _rows(conn, sql, params)
    except Exception as e:  # noqa: BLE001 · 表未建 / 列缺 ⇒ 没有人话名,不毁读方
        logger.warning(
            f"sector_taxonomy · 人话名读取失败(按同花顺名印)· {type(e).__name__}: {e!s:.120}"
        )
        return {}
    return {str(r["anchor_code"]): r for r in rows}


def pending_rows(
    conn: Any, *, codes: set[str] | None = None, limit: int = 12
) -> list[dict[str, Any]]:
    """待裁清单(status='pending')· `codes` 给了只取这些锚(今日主线簇 ∪ 方向图引用 ∪ 雷达 ignite)· 表未建 ⇒ 抛(调用方包保存点)."""
    sql = (
        "SELECT anchor_code, anchor_kind, ths_name, display_name, candidates, pending_reasons, n_members, overlap_pct "
        "FROM sector_taxonomy_map WHERE status = 'pending'"
        + (" AND anchor_code = ANY(%(codes)s)" if codes is not None else "")
        + " ORDER BY n_members DESC, anchor_code LIMIT %(lim)s"
    )
    return _rows(conn, sql, {"codes": sorted(codes or set()), "lim": limit})


def pending_line(r: dict[str, Any]) -> str:
    """待裁清单一行文案(纯函数):锚 · 名 · 成员数 · 为什么待裁 · 候选(申万二级 / 同花顺对侧 · 重叠)."""
    cands = r.get("candidates") or []
    if isinstance(cands, str):
        cands = json.loads(cands)
    why = r.get("pending_reasons") or []
    if isinstance(why, str):
        why = json.loads(why)
    parts = []
    for c in cands:
        if c.get("taxonomy") == "direction":
            parts.append("方向图叫法:" + " / ".join(c.get("names") or []))
        else:
            parts.append(
                f"{c.get('taxonomy')} {c.get('name') or c.get('code')} {float(c.get('overlap_pct') or 0) * 100:.0f}%"
            )
    return (
        f"{r['anchor_code']} {r.get('ths_name')}(成员 {r.get('n_members')} · {' / '.join(why) or '—'})→ "
        + (" · ".join(parts) or "无候选")
    )


__all__ = [
    "CANDIDATES_N",
    "ONE_TO_MANY_TOP2_MIN",
    "OVERLAP_MIN",
    "compute_taxonomy_map",
    "display_name_map",
    "match_tdx_name",
    "overlap_counts",
    "pending_line",
    "pending_rows",
    "persist_taxonomy_map",
    "rule_mapping",
    "run_sector_taxonomy_map",
    "strip_display",
    "summarize",
]
