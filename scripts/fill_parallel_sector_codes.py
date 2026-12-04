"""`active_directions.parallel_sectors[].concept_code` 一次性补齐(DEC-218 D10 · 2026-09-04)· 默认 dry-run.

    uv run python scripts/fill_parallel_sector_codes.py            # 只看:每条环节解析到哪个码、怎么解析的
    uv run python scripts/fill_parallel_sector_codes.py --apply    # 写回缺码的项(**只动 concept_code 与留痕键**)

⭐ **DEC-230 D3(2026-09-17)补「码已不在目录」这一类**:板块目录改 iFinD 单写后只收有现行成分的同花顺概念 / 行业,
tushare 时代的 700 段(国民经济行业 / 「(A股)」口径)等码整类消失 ⇒ 引用它们的环节与「没填」同病
(`direction_ignition` 读不到成员、写口 #438 会拒收)。本脚本把这类码当缺码重解析,写回时覆盖旧码并在
`concept_code_basis` 里留 `stale:<旧码>` 痕迹;范围含 `parked`(停放方向随时可能回到 active)。

## 治什么

D6「方向内 = key_stocks ∪ 链图节点 ∪ 映射概念成员」的第三条边靠 `concept_code → ths_concept_member`。
现查(2026-09-04)active 方向 90 条并列环节只有 43 条有码 ⇒ 半数方向那条边是断的。
本脚本按名匹配 `ths_concept_index`(规则单一真相 = `src.db.concept_codes.resolve_concept_code`,
与写口 `upsert_active_direction` 常驻校验**同一份**);匹配不到的**不猜**,列给人核。

## 写回纪律

- 只 UPDATE `parallel_sectors` 一列,**不碰** `updated_at`(那是研究更新的时戳,补码是机器维护,
  伪造它会让读「研究多久没更新」的读方读到假信号 · 研判场重研位自 DEC-279 ⑧ 起已改按底稿龄轮转,不再读它)。
- 已有码的项一个字不动;补的项带 `concept_code_basis="<how>:<ths_name>"` 留痕,人工核时看得见它是
  精确同名还是包含匹配。
- 退役方向不动(它们不在任何读方的视野里);`parked` 方向照补(DEC-220 停放 ≠ 退役)。

判据(S6):跑完 `--apply` 后 `SELECT count(*) FILTER (WHERE COALESCE(ps->>'concept_code','')='')` 应为 0,
否则剩余就是「人工核」名单(本脚本末尾原样打印)。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from psycopg.types.json import Jsonb

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from src.db.concept_codes import load_concept_index, resolve_concept_code  # noqa: E402
from src.db.pool import db_session  # noqa: E402

# ── 人工核映射(施工会话 2026-09-04 · DEC-218 D10「匹配不到的人工核」)──────────────────────
#
# 机器按名解析落空的 26 条环节,逐条对 `ths_concept_index` 现查后的裁定。两种答案:
#   code   ⇒ 写 `concept_code` + `concept_code_basis="manual:<ths_name>"`(可回溯是人核的)
#   None   ⇒ 写 `concept_code_basis="no_ths_concept:<为什么>"`(显式声明 THS 无对应概念 · 写口认它)
# 🔴 宁可声明「无」也不硬套过宽概念:`芯片概念`(910 只)/ `锂电池概念`(608 只)套在一个环节上,
#    方向内点火榜就会把半个市场算成「方向内」,那比缺一条边更坏(D6 的边是**验证**用的,不是撒网)。
MANUAL_MAP: dict[tuple[str, str], tuple[str | None, str]] = {
    ("agrochem_supply_reset", "农化制剂出海"): ("881263.TI", "农化制品"),
    ("ai_compute_chain", "电子布·Q布环"): ("884059.TI", "玻璃玻纤"),
    ("ai_compute_chain", "树脂环"): ("001042_301013", "环氧树脂"),
    ("ai_compute_chain", "内存接口"): ("001042_300942", "内存"),
    ("ai_compute_chain", "HVLP铜箔环"): (
        None,
        "THS 无 HVLP/电子电路铜箔概念(PET铜箔为电池铜箔,不同物)",
    ),
    ("ai_compute_chain", "IC载板ABF·mSAP环"): ("886009.TI", "先进封装"),
    ("battery_material_repricing", "电解液/六氟磷酸锂"): (
        None,
        "THS 无电解液/六氟磷酸锂概念(锂电池概念 608 只过宽)",
    ),
    ("battery_material_repricing", "锂电设备/干法电极"): ("884311.TI", "锂电专用设备"),
    ("consumer_electronics_ai_edge", "MEMS声学传感"): ("885946.TI", "传感器"),
    ("copper_supply_chain", "电解铝"): ("001042_302172", "有色铝"),
    ("core_ambush_watchlist", "分子筛催化剂国产替代(688267)"): (
        None,
        "单票埋伏项(688267),THS 无分子筛/催化剂环节概念(钌催化剂 3 只不同物)",
    ),
    ("domestic_compute_chain", "交换芯片·ScaleUp"): (None, "THS 无交换芯片/以太网概念"),
    ("domestic_compute_chain", "服务器电源800V·HVDC"): (
        None,
        "THS 无服务器电源概念(柔性直流输电为电网口径)",
    ),
    ("domestic_compute_chain", "国产AI芯片"): (
        None,
        "THS 无国产 AI 芯片概念(GPU 概念 6 只过窄、芯片概念 910 只过宽)",
    ),
    ("domestic_compute_chain", "整机服务器"): (
        None,
        "THS 无整机服务器概念(液冷服务器为子集,不作映射)",
    ),
    ("domestic_compute_chain", "超节点·整柜ODM"): (None, "THS 无超节点/ODM 概念"),
    ("fluorspar_fluorochem_chain", "萤石资源"): ("001042_305280", "萤石"),
    ("fluorspar_fluorochem_chain", "含氟聚合物·电子氟材料"): ("885551.TI", "氟化工概念"),
    ("humanoid_robot_chain", "执行器总成"): ("886069.TI", "人形机器人"),
    ("humanoid_robot_chain", "行星滚柱丝杠"): (None, "THS 无丝杠概念"),
    ("innovative_drug_chain", "mRNA疫苗"): ("885845.TI", "生物疫苗"),
    ("innovative_drug_chain", "商业化·院外流通"): ("884199.TI", "医药流通"),
    ("passive_components_chain", "高端配方粉/陶瓷材料"): ("001042_306170", "陶瓷电容"),
    # DEC-230 D3:原「有色金属冶炼和压延加工业指数」(700680 · tushare 国民经济行业口径)在 iFinD 目录无对应;
    # 本链是贵金属链 ⇒ 取同花顺三级「贵金属Ⅲ」(黄金 / 白银冶炼与采选同在此级)
    ("precious_metals_chain", "冶炼"): ("884185.TI", "贵金属Ⅲ"),
    # DEC-230 D3:原「白银(A股)」(700469 · 1 只成分)在 iFinD 目录无对应 ⇒ 同上取「贵金属Ⅲ」
    ("precious_metals_chain", "白银"): ("884185.TI", "贵金属Ⅲ"),
    ("precious_metals_chain", "珠宝零售"): ("884141.TI", "饰品"),
    ("precious_metals_chain", "铜金伴生"): ("885973.TI", "金属铜"),
}

_SQL_DIRS = """
SELECT direction_key, parallel_sectors FROM active_directions
WHERE status IN ('active', 'parked') AND parallel_sectors IS NOT NULL
ORDER BY direction_key
"""
_SQL_WRITE = "UPDATE active_directions SET parallel_sectors = %(ps)s WHERE direction_key = %(k)s"


def plan(conn: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """返 (逐项计划, 未解析清单)· 纯读."""
    index = load_concept_index(conn)
    real = getattr(conn, "connection", conn)
    in_catalog = {
        str((dict(r) if not isinstance(r, dict) else r)["ts_code"])
        for r in real.execute("SELECT ts_code FROM ths_concept_index").fetchall()
    }
    rows = conn.execute(_SQL_DIRS).fetchall()
    items: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    for r in rows:
        row = dict(r) if not isinstance(r, dict) else r
        key = str(row["direction_key"])
        ps = row.get("parallel_sectors") or []
        if isinstance(ps, str):
            ps = json.loads(ps)
        for i, it in enumerate(ps):
            if not isinstance(it, dict):
                continue
            sector = str(it.get("sector") or "")
            old = str(it.get("concept_code") or "").strip()
            stale = bool(old) and old not in in_catalog
            if old and not stale:
                items.append(
                    {
                        "key": key,
                        "i": i,
                        "sector": sector,
                        "code": it["concept_code"],
                        "how": "kept",
                    }
                )
                continue
            hit, cands = resolve_concept_code(sector, index)
            if hit is None and (key, sector) in MANUAL_MAP:
                m_code, m_why = MANUAL_MAP[(key, sector)]
                if m_code is None:
                    items.append(
                        {
                            "key": key,
                            "i": i,
                            "sector": sector,
                            "code": None,
                            "how": "no_concept",
                            "why": m_why,
                        }
                    )
                else:
                    items.append(
                        {
                            "key": key,
                            "i": i,
                            "sector": sector,
                            "code": m_code,
                            "how": "manual",
                            "ths_name": m_why,
                        }
                    )
                if stale:
                    items[-1]["stale_code"] = old
                continue
            if hit is None:
                unresolved.append(
                    {
                        "key": key,
                        "i": i,
                        "sector": sector,
                        "candidates": cands,
                        "stale_code": old or None,
                    }
                )
                items.append(
                    {"key": key, "i": i, "sector": sector, "code": None, "how": "unresolved"}
                )
                continue
            code, ths_name, how = hit
            items.append(
                {
                    "key": key,
                    "i": i,
                    "sector": sector,
                    "code": code,
                    "how": how,
                    "ths_name": ths_name,
                }
            )
            if stale:
                items[-1]["stale_code"] = old
    return items, unresolved


def apply(conn: Any, items: list[dict[str, Any]]) -> int:
    """按计划写回(只动缺码项)· 返改动的方向数."""
    by_key: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        if it["how"] in ("kept", "unresolved"):
            continue
        by_key.setdefault(it["key"], []).append(it)
    n = 0
    for key, fills in by_key.items():
        row = conn.execute(
            "SELECT parallel_sectors FROM active_directions WHERE direction_key = %s", (key,)
        ).fetchone()
        ps = (dict(row) if not isinstance(row, dict) else row).get("parallel_sectors") or []
        if isinstance(ps, str):
            ps = json.loads(ps)
        for f in fills:
            it = ps[f["i"]]
            if not isinstance(it, dict):
                continue
            current = str(it.get("concept_code") or "").strip()
            # 有码且不是本计划判定的「码已不在目录」⇒ 一个字不动
            if current and current != f.get("stale_code"):
                continue
            trace = f" · stale:{f['stale_code']}" if f.get("stale_code") else ""
            if f["how"] == "no_concept":
                it["concept_code"] = None
                it["concept_code_basis"] = f"no_ths_concept:{f['why']}{trace}"
            else:
                it["concept_code"] = f["code"]
                it["concept_code_basis"] = f"{f['how']}:{f.get('ths_name')}{trace}"
        conn.execute(_SQL_WRITE, {"ps": Jsonb(ps), "k": key})
        n += 1
    conn.commit()
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apply", action="store_true", help="写回缺码项(默认 dry-run)")
    args = ap.parse_args(argv)
    with db_session() as conn:
        items, unresolved = plan(conn)
        kept = sum(1 for it in items if it["how"] == "kept")
        fills = [it for it in items if it["how"] not in ("kept", "unresolved")]
        print(
            f"环节 {len(items)} 条 · 已有码 {kept} · 可补 {len(fills)} · 未解析 {len(unresolved)}"
        )
        for it in fills:
            _tgt = it["code"] if it["code"] else "(无对应概念)"
            _old = f" (旧码 {it['stale_code']} 已不在目录)" if it.get("stale_code") else ""
            print(
                f"  + {it['key']:36s} {it['sector']!s:24s} → {_tgt:14s} [{it['how']}] {it.get('ths_name') or it.get('why')}{_old}"
            )
        for u in unresolved:
            print(
                f"  ? {u['key']:36s} {u['sector']!s:24s} 候选:{' / '.join(u['candidates']) or '(无)'}"
            )
        if args.apply:
            n = apply(conn, items)
            print(f"已写回 {n} 条方向(只动 concept_code · updated_at 不动)")
        else:
            print("dry-run(加 --apply 写回)")
    return 0 if not unresolved else 2


if __name__ == "__main__":
    raise SystemExit(main())
