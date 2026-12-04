"""市场主线簇跨日身份探针(纯读 · 不落库)—— D3 `cluster_id` 的验收仪器(总方案 PLAN-2026-09-25 §2.B D3 3.1 · 交接件 09-25 段一)

用途:回答「同一条市场主线簇,今天的行能不能找到昨天的行」。
表源:`limit_list_daily` + `ths_concept_member` × `ths_concept_index`(经 `market_mainline_daily.build_clusters` 纯函数重算 · 与写方同一份聚簇)
窗口:命令行 `--from / --to`(默认最近 8 个有涨停池的交易日)
真值:写方自己的 `streak_days ≥ 2`(这个概念昨天也有 ≥2 家涨停)= 「真持续簇」;它是持续率的上界 ——
      09-15 ~ 09-24 实测 top-12 只有 60% 真持续、全体 39%,所以「全体继承率 ≥70%」这把尺量的是题材轮动速度,
      不是身份稳不稳;身份稳不稳要量「真持续簇召回」与「非持续簇误链」两个数。
方案(逐个量):
  samekey      同 `cluster_key`(现状 · 概念码即身份)
  members_j    写方 `Cluster.members`(概念全体成员)Jaccard ≥ 阈值 —— 拍板 D3 字面(成员 Jaccard ≥0.5);概念成员日间几乎不变 ⇒ 与 samekey 同值
  hit_j        当日涨停集 `hit` Jaccard ≥ 阈值 —— 09-25 交接件段一的口径(hit / hit∪surge)
  keyset       共享任一概念码(含被并入的别名概念 · `merged` 名→码)即继承,按 |共享码| → members Jaccard 择一
  keyset_mat   keyset 加材料门:共享的那个概念码在两日各自都 ≥2 家涨停(不是 2 只票的巧合重叠)
  keyset_rep   代表包含:今日主键 ∈ 昨日键集 或 昨日主键 ∈ 今日键集
产出:每方案 全体继承率 / 真持续簇召回 / 非持续簇误链 三个数(top-12 与全体两档)+ 抽查行;结果去向 = 回执 / DEC-242,不写文件。

    uv run python scripts/cluster_persistence_probe.py [--from 2026-09-15 --to 2026-09-24] [--thr 0.5] [--top 12]
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import src.fetch.market_mainline_daily as mmd  # noqa: E402
from src.db.pool import db_session  # noqa: E402


def jac(a: set[str], b: set[str]) -> float:
    u = a | b
    return len(a & b) / len(u) if u else 0.0


def load_day(conn: Any, d: date) -> list[dict[str, Any]]:
    """一天的簇(与写方同一份 build_clusters)+ 每簇 streak / 键集 / 各概念当日家数."""
    day_rows = [dict(r) for r in conn.execute(mmd._SQL_LIMIT_DAY, {"d": d}).fetchall()]
    ups = {str(r["code"]) for r in day_rows if r.get("limit_status") == "U"}
    if not ups:
        return []
    codes = sorted({str(r["code"]) for r in day_rows})
    concept_rows = [dict(r) for r in conn.execute(mmd._SQL_CONCEPTS, {"codes": codes}).fetchall()]
    name2key = {str(c["name"]): str(c["ts_code"]) for c in concept_rows}
    concept_hits = {
        str(c["ts_code"]): len({str(x) for x in (c.get("members") or [])} & ups)
        for c in concept_rows
    }
    hist_rows = conn.execute(mmd._SQL_LIMIT_HISTORY, {"d": d, "n": mmd.HISTORY_TD}).fetchall()
    hb: dict[date, dict[str, int]] = defaultdict(dict)
    for r in hist_rows:
        hb[r["trade_date"]][str(r["code"])] = int(r.get("limit_times") or 1)
    d15 = set(sorted(hb)[-mmd.LOOKBACK_TD :])
    history = {k: set(v) for k, v in hb.items() if k in d15}
    clusters, _ = mmd.build_clusters(day_rows, concept_rows)
    out = []
    for i, c in enumerate(clusters):
        mem = c.members if c.members else set(c.hit)
        streak, _, _ = mmd.streak_and_peak(mem, history, d)
        keys = {c.key, *(name2key.get(m, m) for m in c.merged)}
        out.append(
            {
                "rank": i + 1,
                "key": c.key,
                "name": c.name,
                "hit": set(c.hit),
                "mem": mem,
                "keys": keys,
                "streak": streak,
                "n_up": len(c.hit),
                "concept_hits": {
                    k: concept_hits.get(k, len(c.hit) if k.startswith("reason:") else 0)
                    for k in keys
                },
            }
        )
    return out


def link_samekey(t: dict, prev: list[dict], thr: float) -> dict | None:
    return next((p for p in prev if p["key"] == t["key"]), None)


def link_members_j(t: dict, prev: list[dict], thr: float) -> dict | None:
    best = max(prev, key=lambda p: jac(t["mem"], p["mem"]), default=None)
    return best if best and jac(t["mem"], best["mem"]) >= thr else None


def link_hit_j(t: dict, prev: list[dict], thr: float) -> dict | None:
    best = max(prev, key=lambda p: jac(t["hit"], p["hit"]), default=None)
    return best if best and jac(t["hit"], best["hit"]) >= thr else None


def link_keyset(t: dict, prev: list[dict], thr: float) -> dict | None:
    best = max(
        prev, key=lambda p: (len(t["keys"] & p["keys"]), jac(t["mem"], p["mem"])), default=None
    )
    return best if best and t["keys"] & best["keys"] else None


def link_keyset_material(t: dict, prev: list[dict], thr: float) -> dict | None:
    def material(p: dict) -> set[str]:
        return {
            k
            for k in t["keys"] & p["keys"]
            if t["concept_hits"].get(k, 0) >= 2 and p["concept_hits"].get(k, 0) >= 2
        }

    best = max(prev, key=lambda p: (len(material(p)), jac(t["mem"], p["mem"])), default=None)
    return best if best and material(best) else None


def link_keyset_rep(t: dict, prev: list[dict], thr: float) -> dict | None:
    cands = [p for p in prev if t["key"] in p["keys"] or p["key"] in t["keys"]]
    return max(
        cands, key=lambda p: (len(t["keys"] & p["keys"]), jac(t["mem"], p["mem"])), default=None
    )


SCHEMES = {
    "samekey": link_samekey,
    "members_j": link_members_j,
    "hit_j": link_hit_j,
    "keyset": link_keyset,
    "keyset_mat": link_keyset_material,
    "keyset_rep": link_keyset_rep,
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="d0", default=None)
    ap.add_argument("--to", dest="d1", default=None)
    ap.add_argument("--thr", type=float, default=0.5)
    ap.add_argument("--top", type=int, default=12)
    ap.add_argument("--days", type=int, default=8, help="未给 --from 时取最近 N 个有涨停池的交易日")
    a = ap.parse_args()
    with db_session() as conn:
        if a.d0 and a.d1:
            days = [
                r["trade_date"]
                for r in conn.execute(
                    "SELECT DISTINCT trade_date FROM limit_list_daily "
                    "WHERE trade_date BETWEEN %s AND %s AND limit_status='U' ORDER BY 1",
                    (a.d0, a.d1),
                ).fetchall()
            ]
        else:
            days = sorted(
                r["trade_date"]
                for r in conn.execute(
                    "SELECT DISTINCT trade_date FROM limit_list_daily WHERE limit_status='U' "
                    "ORDER BY 1 DESC LIMIT %s",
                    (a.days,),
                ).fetchall()
            )
        per_day = {d: load_day(conn, d) for d in days}
    print(f"days: {[(d.isoformat(), len(per_day[d])) for d in days]} · thr={a.thr} · top={a.top}")
    for label, topn in ((f"rank≤{a.top}", a.top), ("全体", 10**9)):
        tot = persist = 0
        got: dict[str, int] = defaultdict(int)
        got_all: dict[str, int] = defaultdict(int)
        for x, y in zip(days, days[1:], strict=False):
            prev = per_day[x]
            for t in per_day[y]:
                if t["rank"] > topn:
                    continue
                tot += 1
                p = t["streak"] >= 2
                persist += p
                for s, f in SCHEMES.items():
                    if f(t, prev, a.thr):
                        got_all[s] += 1
                        got[s] += p
        print(
            f"\n== {label} · 今日簇 {tot} · 真持续(streak≥2){persist}={persist / max(tot, 1):.0%}"
            "(= 全体继承率的上界)=="
        )
        print(f"  {'方案':12s} {'全体继承率':>14s} {'真持续簇召回':>14s} {'非持续簇误链':>12s}")
        for s in SCHEMES:
            print(
                f"  {s:12s} {got_all[s]:>4d}/{tot}={got_all[s] / max(tot, 1):>4.0%} "
                f"{got[s]:>4d}/{persist}={got[s] / max(persist, 1):>4.0%} "
                f"{got_all[s] - got[s]:>6d}/{tot - persist}"
            )
    print(f"\n== 抽查 rank≤{a.top} · keyset_mat 的误链(streak=1 却继承)与漏召(streak≥2 却新 id)==")
    for x, y in zip(days, days[1:], strict=False):
        for t in per_day[y]:
            if t["rank"] > a.top:
                continue
            m = link_keyset_material(t, per_day[x], a.thr)
            if t["streak"] < 2 and m:
                print(
                    f"  误链 {y} #{t['rank']} {t['key']} {t['name']}(n_up {t['n_up']}) "
                    f"← {m['key']} {m['name']} · 共享 {t['keys'] & m['keys']}"
                )
            if t["streak"] >= 2 and not m:
                print(
                    f"  漏召 {y} #{t['rank']} {t['key']} {t['name']}(streak {t['streak']} · n_up {t['n_up']})"
                )


if __name__ == "__main__":
    main()
