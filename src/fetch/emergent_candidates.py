"""冒头候选 `emergent_candidates_daily`(整链 1.4 · DEC-331 · 2026-11-09 · 0-LLM · 只印读数).

## 它是什么

今天**不在主线页前 3 名**、明天可能冲进前排的线(`rank_rising` 取第 4 ~ `EMERGENT_RANK_MIN` 名且上升的线 · 其余四个来源只取
第 `EMERGENT_RANK_MIN` 名之外的线 —— 冒头线可以在主线页上,也可以不在)—— 是线卡的一个来源
(🪦 W5j · 2026-11-23:原「研判场从里面挑 0~3 条〔名额 `market_state_daily.emergent_slots`〕交庭写冒头预案〔作战计划 `emergent[]`〕」
随夜里不再出买单退场 · 作战计划 `emergent` 列停写 · W0-SPEC §6)。🔴 每条带**这个来源的查准说明**,不统一写「一成」:

| 来源 | 判据 | 查准(`tomorrow-strength-evidence.md` Q2 · 2026-11-09) |
|---|---|---|
| `limit_plus_unsealed` | 今天有归属涨停 ∧ 线内大涨不封(主线页 `surge_codes` · 簇内未涨停强候选)≥ `UNSEALED_MIN` 只 | **历史查准约一成**(代理线两段 7.8% / 11.3% · 底数 1.7% · 只覆盖约 9% 的冒头) |
| `rank_rising` | 今天第 4 ~ 10 名且比昨天名次升(或昨天不在页上) | 未测出查准(排名升温两段 2.4% / 0.8% 不一致 · 当噪声) |
| `research_ignition` | 研究方向成员今天点火(`ignition_evidence_ledger.ignited`)且归这条线 | 未测出查准(研究方向重叠 1/27 · 个位数事件) |
| `radar_ignite` | 轮动雷达 `ignite` / `inflow` 的板块里 ≥2 只成员归这条线 | 未测出查准(概念资金流无区分力 2.6% / 1.6% / 1.8%) |
| `catalyst` | 今天有强催化(`catalyst_facts.strength='strong'`)的票归这条线 | 未测出查准(快讯条数跳升不提高查准 · 一条重磅与十条普通同权) |

- 线身份一律用主线页的 `cluster_key`(题材键 `reason:<词>`):后四个来源本来不是「线」(板块码 / 方向 key / 票),
  只在**它们的票归到某条页上的线**时才算进那条线(归属读主线页 `hit_codes[].home` 与 `surge_codes`);归不上的只计数(`unmapped`),不另造线。
- 🔴 冒头查准低是事实,不是缺陷:它给线卡供的是「这条线明天可能冲进前排」的读数,不是押注(DESIGN §8 · DEC-338 已退役的原冒头预案「条件成立才动」同理)。

## 时点

交易日 20:19(主线页 20:02 · 雷达 20:10 · 点火证据账 20:17 之后)· 研判场读的是 23:35 夜链前重建的证据包。

⚠️ DEC-331 钦定(2026-11-09)· 重大变更需用户当场拍板
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 今天排在这个名次之内的线不算冒头(已经是前排)
EMERGENT_RANK_MIN = 10
#: 大涨不封最少几只(判据五件 `emergent_candidates.UNSEALED_MIN`)
UNSEALED_MIN = 3
#: 雷达板块里至少几只成员归同一条线才算这条线的雷达读数
RADAR_MIN_MAPPED = 2
SOURCES = ("limit_plus_unsealed", "rank_rising", "research_ignition", "radar_ignite", "catalyst")
PRECISION_LIMIT_UNSEALED = "历史查准约一成(今天有涨停 ∧ 成员大涨不封 ≥3 · 两段 7.8% / 11.3% · 底数 1.7% · 只覆盖约 9% 的冒头)"
PRECISION_OTHER = "未测出查准(这几个来源 —— 排名升温 / 研究点火 / 雷达 / 催化 —— 回测没提高查准或没量过 · 只作线索)"


def code_to_line(rows: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """票 → 归属线 key(纯函数 · 归属涨停 > 簇内强候选 · 一票只认第一条)."""
    out: dict[str, str] = {}
    rows = list(rows)
    for r in rows:
        k = str(r.get("cluster_key") or "")
        for h in r.get("hit_codes") or []:
            if not isinstance(h, Mapping) or h.get("member_only"):
                continue
            home = str(h.get("home") or k)
            c = str(h.get("code") or "")
            if c and home and c not in out:
                out[c] = home
    for r in rows:
        k = str(r.get("cluster_key") or "")
        for s in r.get("surge_codes") or []:
            c = str((s or {}).get("code") or "")
            if c and c not in out:
                out[c] = k
    return out


def build_candidates(
    rows: list[Mapping[str, Any]],
    prev_rank: Mapping[str, int | None],
    *,
    research: Iterable[tuple[str, str]] = (),
    radar: Mapping[str, list[str]] | None = None,
    catalyst: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """冒头候选(纯函数)· `rows` = 当日主线页全部行 · `prev_rank` = {key: 昨天名次} · `research` = [(direction_key, code)] ·
    `radar` = {板块名: [成员码…]} · `catalyst` = 强催化票码。"""
    by_key = {str(r.get("cluster_key")): r for r in rows if r.get("cluster_key")}
    home = code_to_line(rows)

    def _eligible(k: str) -> bool:
        r = by_key.get(k)
        return r is not None and int(r.get("rank") or 10**6) > EMERGENT_RANK_MIN

    acc: dict[str, dict[str, Any]] = defaultdict(lambda: {"sources": [], "readings": {}})

    def _add(k: str, src: str, **kv: Any) -> None:
        a = acc[k]
        if src not in a["sources"]:
            a["sources"].append(src)
        for kk, vv in kv.items():
            if isinstance(vv, list):
                a["readings"].setdefault(kk, [])
                a["readings"][kk] = sorted(set(a["readings"][kk]) | set(vv))
            else:
                a["readings"][kk] = vv

    for k, r in by_key.items():
        rank = int(r.get("rank") or 10**6)
        n_up = int(r.get("n_up") or 0)
        surge = [
            str((s or {}).get("code")) for s in r.get("surge_codes") or [] if (s or {}).get("code")
        ]
        if rank > EMERGENT_RANK_MIN and n_up >= 1 and len(surge) >= UNSEALED_MIN:
            _add(k, "limit_plus_unsealed", unsealed_codes=surge, n_unsealed=len(surge))
        pr = prev_rank.get(k)
        if 4 <= rank <= EMERGENT_RANK_MIN and (pr is None or int(pr) > rank):
            _add(k, "rank_rising", prev_rank=pr)
    unmapped = {"research_ignition": 0, "radar_ignite": 0, "catalyst": 0}
    for dk, c in research:
        rk = home.get(str(c))
        if rk and _eligible(rk):
            _add(rk, "research_ignition", research_codes=[str(c)], research_directions=[str(dk)])
        else:
            unmapped["research_ignition"] += 1
    for board, members in (radar or {}).items():
        hits: dict[str, list[str]] = defaultdict(list)
        for c in members:
            mk = home.get(str(c))
            if mk and _eligible(mk):
                hits[mk].append(str(c))
        mapped = False
        for k, cs in hits.items():
            if len(cs) >= RADAR_MIN_MAPPED:
                _add(k, "radar_ignite", radar_boards=[str(board)], radar_codes=cs)
                mapped = True
        if not mapped:
            unmapped["radar_ignite"] += 1
    for c in catalyst:
        ck = home.get(str(c))
        if ck and _eligible(ck):
            _add(ck, "catalyst", catalyst_codes=[str(c)])
        else:
            unmapped["catalyst"] += 1
    out: list[dict[str, Any]] = []
    for k, a in acc.items():
        r = by_key[k]
        own = [
            str(h.get("code"))
            for h in r.get("hit_codes") or []
            if isinstance(h, Mapping) and not h.get("member_only") and str(h.get("home") or k) == k
        ]
        surge = [
            str((s or {}).get("code")) for s in r.get("surge_codes") or [] if (s or {}).get("code")
        ]
        srcs = [s for s in SOURCES if s in a["sources"]]
        out.append(
            {
                "line_key": k,
                "line_name": r.get("cluster_name"),
                "cluster_id": r.get("cluster_id"),
                "sources": srcs,
                "readings": {
                    "rank": r.get("rank"),
                    "n_up": r.get("n_up"),
                    "max_board": r.get("max_board"),
                    "leader_code": r.get("leader_code"),
                    **a["readings"],
                },
                "members": sorted(set(own) | set(surge)),
                "precision_note": PRECISION_LIMIT_UNSEALED
                if "limit_plus_unsealed" in srcs
                else PRECISION_OTHER,
            }
        )
    out.sort(
        key=lambda x: (
            "limit_plus_unsealed" not in x["sources"],
            -len(x["sources"]),
            int(x["readings"].get("rank") or 10**6),
        )
    )
    for x in out:
        x["readings"]["unmapped"] = unmapped
    return out


_SQL_ROWS = """
SELECT rank, cluster_id, cluster_key, cluster_name, n_up, max_board, leader_code, hit_codes, surge_codes
FROM market_mainline_daily WHERE trade_date = %(d)s
"""


def load_inputs(conn: Any, d: date) -> dict[str, Any]:
    """主线页当日 / 前一页日 + 研究点火 + 雷达 + 强催化(每路读失败 ⇒ 那一路空 · 记在 `failed`)."""
    out: dict[str, Any] = {
        "rows": [],
        "prev_rank": {},
        "research": [],
        "radar": {},
        "catalyst": [],
        "failed": [],
    }
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_ROWS, {"d": d})
        out["rows"] = [dict(r) for r in cur.fetchall()]
        cur.execute(
            "SELECT max(trade_date) AS p FROM market_mainline_daily WHERE trade_date < %s", (d,)
        )
        p = (cur.fetchone() or {}).get("p")
        if p is not None:
            cur.execute(
                "SELECT cluster_key, rank FROM market_mainline_daily WHERE trade_date = %s", (p,)
            )
            out["prev_rank"] = {str(r["cluster_key"]): r["rank"] for r in cur.fetchall()}
        codes = sorted(code_to_line(out["rows"]))
        for name, sql, params in (
            (
                "research",
                "SELECT direction_key, code FROM ignition_evidence_ledger WHERE trade_date = %s AND ignited",
                (d,),
            ),
            (
                "radar",
                "SELECT s.sector_name, array_agg(DISTINCT m.code) AS codes FROM sector_state_daily s "
                "JOIN ths_concept_member m ON m.concept_code = s.sector_code "
                "WHERE s.trade_date = %s AND s.state IN ('ignite', 'inflow') AND m.code = ANY(%s) GROUP BY s.sector_name",
                (d, codes),
            ),
            (
                "catalyst",
                "SELECT DISTINCT code FROM catalyst_facts WHERE trade_date = %s AND strength = 'strong'",
                (d,),
            ),
        ):
            try:
                with conn.transaction():
                    cur.execute(sql, params)
                    got = [dict(r) for r in cur.fetchall()]
            except Exception as e:  # noqa: BLE001 · 一路读失败只少一路线索
                out["failed"].append(f"{name}: {type(e).__name__}")
                logger.warning(
                    f"emergent_candidates · {name} 读失败 · {type(e).__name__}: {e!s:.120}"
                )
                continue
            if name == "research":
                out["research"] = [(str(r["direction_key"]), str(r["code"])) for r in got]
            elif name == "radar":
                out["radar"] = {str(r["sector_name"]): list(r["codes"] or []) for r in got}
            else:
                out["catalyst"] = [str(r["code"]) for r in got]
    return out


def run_emergent_candidates(as_of: date | None = None) -> dict[str, Any]:
    d0 = as_of or today_cn()
    with db_session() as conn:
        row = conn.execute(
            "SELECT max(trade_date) AS d FROM market_mainline_daily WHERE trade_date <= %s", (d0,)
        ).fetchone()
        d = (dict(row) if row else {}).get("d")
        if d is None:
            return {"status": "skip", "why": "没有主线页"}
        inp = load_inputs(conn, d)
        cands = build_candidates(
            inp["rows"],
            inp["prev_rank"],
            research=inp["research"],
            radar=inp["radar"],
            catalyst=inp["catalyst"],
        )
        conn.execute("DELETE FROM emergent_candidates_daily WHERE trade_date = %s", (d,))
        for c in cands:
            conn.execute(
                "INSERT INTO emergent_candidates_daily (trade_date, line_key, line_name, sources, readings, members, precision_note) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (
                    d,
                    c["line_key"],
                    c["line_name"],
                    c["sources"],
                    json.dumps(c["readings"], ensure_ascii=False, default=str),
                    json.dumps(c["members"], ensure_ascii=False),
                    c["precision_note"],
                ),
            )
        conn.commit()
    return {
        "status": "ok",
        "trade_date": str(d),
        "n": len(cands),
        "limit_plus_unsealed": sum(1 for c in cands if "limit_plus_unsealed" in c["sources"]),
        "failed": inp["failed"],
    }


def load_candidates(cur: Any, d: date) -> list[dict[str, Any]]:
    """数据日 `d`(≤ d 最近一天)的冒头候选(dict_row 游标 · 读失败抛给调用方)."""
    cur.execute(
        "SELECT * FROM emergent_candidates_daily WHERE trade_date = "
        "(SELECT max(trade_date) FROM emergent_candidates_daily WHERE trade_date <= %s) ORDER BY line_key",
        (d,),
    )
    return [dict(r) for r in cur.fetchall()]


#: 候选面来源标记:研判场点名的冒头线的龙头 / 前排(整链 1.2 / 1.4 · `court_prerank.load_face` · `court_face_check` 许可面)
FACE_SOURCE_EMERGENT = "emergent"


def emergent_fronts_from(
    cands: Iterable[Mapping[str, Any]],
    named: Iterable[str],
    page_rows: Mapping[str, Mapping[str, Any]],
    ruled_leaders: Mapping[str, str],
) -> dict[str, str]:
    """研判场点名的冒头线 ⇒ {票: 线 key}(纯函数 · 只认当天冒头候选里的线).

    取法认 `picks[].role` 的龙头 / 前排(leader / front):线在主线页上 ⇒ `line_burst.front_codes(页行, 裁定龙头)`;
    页上没有(未成线)⇒ 候选读数里的机器龙头 ∪ 冒头席裁定的龙头。跟风票不进(新爆线跟风默认先验)。
    """
    from src.analytics.line_burst import front_codes

    want = {str(k) for k in named}
    out: dict[str, str] = {}
    for c in cands:
        k = str(c.get("line_key") or "")
        if k not in want:
            continue
        ruled = ruled_leaders.get(k)
        row = page_rows.get(k)
        if row is not None:
            codes = front_codes(row, ruled)
        else:
            rd: dict[str, Any] = c["readings"] if isinstance(c.get("readings"), dict) else {}
            codes = {str(x) for x in (rd.get("leader_code"), ruled) if x}
        for code in sorted(codes):
            out.setdefault(code, k)
    return out


def load_emergent_fronts(conn: Any, court_d: date) -> tuple[dict[str, str], str]:
    """读库版:({票: 冒头线 key}, 一句来源说明)· 读失败抛给调用方.

    点名 = 研判场终稿 `EMERGENT:` 行(`battle_plan.parse_emergent_named` · 收工后才有)∪ 冒头席裁定
    (`line_leader_ruling.seat_kind='emergent'` · 研判场开席时写)。冒头候选 20:19 落表 ⇒ 研判场点名在 00:1x 之后 ⇒
    这批票进证据包与候选面的是**研判场收工后**那次重建(`evidence_pack_refresh`:`_rebuild_extra_codes` 并入宇宙 →
    重建 → `run_court_prerank` 的 `load_face` 打 `emergent` 标记 → 重渲),庭在其后。
    🔴 #1112:点名词按**同一条线**对候选键(`battle_plan.emergent_key_resolver` · 与作战计划写口同一把尺):
    写簇号(`1417`)/ 去了前缀或引号的词也认成候选表原样的 `line_key`。
    """
    from src.db.battle_plan import (
        _read_mainline_final,
        emergent_key_resolver,
        parse_emergent_named,
    )

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT max(trade_date) AS d FROM emergent_candidates_daily WHERE trade_date <= %s",
            (court_d,),
        )
        d = (cur.fetchone() or {}).get("d")
        if d is None:
            return {}, "冒头候选表 ≤ 庭日无行"
        cands = load_candidates(cur, court_d)
        cur.execute(
            "SELECT cluster_key, cluster_id FROM market_mainline_daily "
            "WHERE trade_date = %s AND cluster_id IS NOT NULL",
            (d,),
        )
        resolve = emergent_key_resolver(
            [str(c["line_key"]) for c in cands],
            {str(r["cluster_key"]): r["cluster_id"] for r in cur.fetchall()},
        )
        cur.execute(
            "SELECT DISTINCT ON (cluster_key) cluster_key, leader_code FROM line_leader_ruling "
            "WHERE trade_date = %s AND seat_kind = 'emergent' ORDER BY cluster_key, created_at DESC",
            (d,),
        )
        seat_rows = {resolve(r["cluster_key"])[1]: str(r["leader_code"]) for r in cur.fetchall()}
        try:
            md = _read_mainline_final(court_d)
        except Exception:  # noqa: BLE001 · 终稿读不到 ⇒ 只认冒头席
            md = None
        named = {resolve(k)[1] for k in parse_emergent_named(md)} | set(seat_rows)
        keys = sorted(named & {str(c["line_key"]) for c in cands})
        page_rows: dict[str, dict[str, Any]] = {}
        if keys:
            cur.execute(
                "SELECT cluster_key, leader_code, hit_codes FROM market_mainline_daily "
                "WHERE trade_date = %s AND cluster_key = ANY(%s)",
                (d, keys),
            )
            page_rows = {str(r["cluster_key"]): dict(r) for r in cur.fetchall()}
    fronts = emergent_fronts_from(cands, named, page_rows, seat_rows)
    why = (
        f"候选日 {d} · 研判场点名 {len(named)} 条(终稿 EMERGENT {'有' if md else '缺'} · 冒头席 {len(seat_rows)})"
        f" · 在候选里 {len(keys)} 条 · 龙头 / 前排 {len(fronts)} 只"
    )
    return fronts, why


@scheduled_job(
    trigger="cron",
    operation="emergent_candidates",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=20,
    minute=19,
)
def job_emergent_candidates() -> dict[str, Any]:
    """交易日 20:19 · 冒头候选(主线页 / 雷达 / 点火证据账之后 · 夜链前 23:35 重建的证据包读它)."""
    try:
        return run_emergent_candidates()
    except Exception as e:  # noqa: BLE001
        logger.error(f"emergent_candidates · {type(e).__name__}: {e!s:.200}")
        return {"error": f"{type(e).__name__}: {e!s:.200}"}


__all__ = [
    "FACE_SOURCE_EMERGENT",
    "emergent_fronts_from",
    "load_emergent_fronts",
    "EMERGENT_RANK_MIN",
    "PRECISION_LIMIT_UNSEALED",
    "PRECISION_OTHER",
    "SOURCES",
    "UNSEALED_MIN",
    "build_candidates",
    "code_to_line",
    "job_emergent_candidates",
    "load_candidates",
    "load_inputs",
    "run_emergent_candidates",
]
