"""映射概念成员纯度报告(`pending_work #591` · 2026-09-17 · 只读 · 0-LLM).

用法:
    uv run python scripts/check_concept_member_purity.py            # 全部 active 方向 · 标红行列在前
    uv run python scripts/check_concept_member_purity.py --selftest # 反向自测(读到全绿时先跑)

判据唯一真相 = `src/fetch/concept_purity.py`(与证据包点火榜那一行同一个函数)。
⚠️ 只报不改:重定概念码是研判场 / 深研的判断;本脚本退出码恒 0(报表不是闸),`--selftest` 失败才非 0。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.fetch.concept_purity import PURITY_RED_LINE, purity_for_direction  # noqa: E402


def selftest() -> int:
    """反向自测:造一条「映射概念挂的全是别的环节」的方向,纯度必须 < 红线;纯的必须 ≥ 红线。"""
    members = {
        "600001": {"key_stocks"},
        "600002": {"chain"},
        "300001": {"concept:885000.TI"},
        "300002": {"concept:885000.TI"},
        "300003": {"concept:885000.TI"},
        "600003": {"concept:885001.TI"},
        "600004": {"concept:885001.TI"},
    }
    l3: dict[str, str | None] = {
        "600001": "磷肥及磷化工",
        "600002": "农药",
        "300001": "电池化学品",
        "300002": "电子化学品Ⅲ",
        "300003": "电池化学品",
        "600003": "磷肥及磷化工",
        "600004": "农药",
    }
    rows = {p.concept_code: p for p in purity_for_direction(members, l3)}
    bad = rows["885000.TI"]
    good = rows["885001.TI"]
    ok = (
        bad.purity == 0.0
        and bad.red
        and bad.top_l3[0][0] == "电池化学品"
        and good.purity == 1.0
        and not good.red
    )
    none_ref = purity_for_direction({"300001": {"concept:885000.TI"}}, {"300001": "电池化学品"})
    ok = ok and none_ref[0].purity is None and not none_ref[0].red
    print(
        f"selftest · 污染概念 {bad.purity} 🔴={bad.red} · 纯概念 {good.purity} · 无参照 None ⇒ {'PASS' if ok else 'FAIL'}"
    )
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--selftest", action="store_true")
    ns = ap.parse_args()
    if ns.selftest:
        return selftest()
    with __import__("contextlib").suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    from src.db.pool import db_session
    from src.fetch.concept_purity import load_concept_purity
    from src.fetch.direction_ignition import load_direction_members

    with db_session() as conn:
        members = load_direction_members(conn)
        purity = load_concept_purity(conn, members)
    reds = [(k, p) for k, rows in purity.items() for p in rows if p.red]
    print(f"映射概念纯度 · 红线 < {PURITY_RED_LINE:.0%} · 标红 {len(reds)} 个")
    for k, p in sorted(reds, key=lambda t: t[1].purity or 0.0):
        top = " / ".join(f"{a} {b:.0%}" for a, b in p.top_l3)
        print(
            f"  🔴 {k} · {p.concept_code} {p.concept_name or ''} · {p.purity:.0%}({p.n_in_reference}/{p.n_tagged})· 主成分 {top}"
        )
    for k, rows in purity.items():
        for p in rows:
            if not p.red:
                pct = "—" if p.purity is None else f"{p.purity:.0%}"
                print(f"     {k} · {p.concept_code} {p.concept_name or ''} · {pct}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
