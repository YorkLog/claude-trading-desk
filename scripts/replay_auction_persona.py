"""DEC-171 批2 ③ · 散户高开硬弃线 persona 分组回放(BATCH1-LOG ⑦ 钦定前置)

⚠️ 批1 回放结论:「散户高开>0.3L 即弃」**无条件版不成立**(本窗强动量环境高开组 t1 为正:
10cm +0.35%/50.5%)。设计本意是 conditioned(仅散户拥挤票),须先跑 persona 分组回放
再定 templates.yaml 的 retail 硬弃线。

方法:chip_persona_daily(60d 回填 · 120 codes 宇宙)按 retail 分五分位分组,
T 日 persona × T+1 日竞价 gap(前视安全:标签是 T 日收盘后算的,gap 是次日竞价),
对比「retail 高分组 vs 低分组」在高开 >0.30L 时的 t1 表现。

输出:docs/redesign-2026-08/replay/AUCTION-PERSONA-REPLAY-<date>.md
用法:uv run python scripts/replay_auction_persona.py
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db.pool import db_session  # noqa: E402

# T 日 persona 标签 → T+1 竞价 gap → T+1 open 买入 → T+2 close 卖出(t1 口径与批1 回放一致)
_SQL = """
WITH px AS (
    SELECT dq.code, dq.trade_date, dq.open, dq.close,
           LAG(dq.close) OVER (PARTITION BY dq.code ORDER BY dq.trade_date) AS prev_close,
           LEAD(dq.close) OVER (PARTITION BY dq.code ORDER BY dq.trade_date) AS next_close,
           LAG(dq.trade_date) OVER (PARTITION BY dq.code ORDER BY dq.trade_date) AS prev_td
    FROM daily_quotes dq
    WHERE dq.trade_date >= %(start)s
)
SELECT p.code, p.trade_date, p.open, p.close, p.prev_close, p.next_close,
       cp.retail, cp.hotmoney, cp.label
FROM px p
JOIN chip_persona_daily cp
  ON cp.code = p.code AND cp.trade_date = p.prev_td   -- T-1 日标签 · 无前视
JOIN stocks s ON s.code = p.code
WHERE p.prev_close IS NOT NULL AND p.open > 0 AND s.name NOT ILIKE '%%ST%%'
"""


def board_limit(code: str) -> float | None:
    if code.startswith(("688", "689", "300", "301", "302")):
        return 0.20
    if code.startswith(("600", "601", "603", "605", "000", "001", "002", "003")):
        return 0.10
    if code.startswith(("83", "87", "88", "43", "92")):
        return 0.30
    return None


def _stats(rows: list[float]) -> tuple[int, float, float]:
    n = len(rows)
    if n == 0:
        return 0, 0.0, 0.0
    return n, sum(rows) / n * 100, sum(1 for v in rows if v > 0) / n * 100


def main() -> None:
    with db_session() as conn, conn.cursor() as cur:
        cur.execute(_SQL, {"start": date(2026, 5, 1)})
        rows = cur.fetchall()

    # (retail 分, gap_of_limit, t1)
    samples: list[tuple[int, float, float]] = []
    for r in rows:
        lim = board_limit(str(r["code"]))
        if lim is None or r["next_close"] is None:
            continue
        gap = float(r["open"]) / float(r["prev_close"]) - 1.0
        gol = gap / lim
        if abs(gol) > 1.5:
            continue
        t1 = float(r["next_close"]) / float(r["open"]) - 1.0
        samples.append((int(r["retail"] or 0), gol, t1))

    lines = [
        f"# 散户高开硬弃线 persona 分组回放 · {date.today().isoformat()}",
        "",
        "> DEC-171 批2③ · BATCH1-LOG ⑦ 钦定前置 · T-1 日 persona 标签 × T 日竞价(无前视)",
        f"> 样本:{len(samples)} 股日(persona 宇宙 120 codes × 60d 回填窗)",
        "",
        "## retail 分五分位 × 高开>0.30L 的 t1",
        "",
        "| retail 分组 | 高开>0.30L n | t1 均值 | t1 胜率 | 组内全带 n | 全带 t1 均值 |",
        "|---|---|---|---|---|---|",
    ]
    bounds = [(0, 20), (20, 40), (40, 60), (60, 80), (80, 101)]
    hard_reject_supported: list[str] = []
    for lo, hi in bounds:
        grp = [s for s in samples if lo <= s[0] < hi]
        hot = [t1 for (_, gol, t1) in grp if gol > 0.30]
        alln = [t1 for (_, _, t1) in grp]
        n_h, avg_h, win_h = _stats(hot)
        n_a, avg_a, _ = _stats(alln)
        lines.append(
            f"| retail {lo}-{hi} | {n_h} | {avg_h:+.2f}% | {win_h:.1f}% | {n_a} | {avg_a:+.2f}% |"
        )
        if lo >= 60 and n_h >= 10 and avg_h < 0:
            hard_reject_supported.append(f"retail {lo}-{hi}:{avg_h:+.2f}%(n={n_h})")

    lines += [
        "",
        "## 结论",
        "",
    ]
    if hard_reject_supported:
        concl = (
            "**retail 高分组(≥60)高开>0.30L t1 为负** → 硬弃线在 persona 条件化下成立,"
            "templates.yaml retail 模板保留硬弃线(仅 retail 主导票生效):"
            + " · ".join(hard_reject_supported)
        )
    else:
        concl = (
            "**retail 高分组高开>0.30L t1 未见显著负值(或样本不足)** → 硬弃线降级:"
            "templates.yaml retail 模板改「高开>0.30L 转 advisory 警示(卡上黄标)不机械弃」,"
            "待 auction_snapshot_daily 积满 20 交易日叠加额比/撤单率维再回放定稿。"
        )
    lines.append(concl)
    lines += [
        "",
        "**局限**:persona 宇宙=每日 top120 活跃票(冷门票不在内);60d 窗含强动量段;"
        "retail 分为 0-100 smallint(margin 历史 ~35d 部分 NULL 记 0)。",
    ]

    out_dir = Path("docs/redesign-2026-08/replay")
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"AUCTION-PERSONA-REPLAY-{date.today().isoformat()}.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"[replay] 报告已写 {out}")
    print(concl)


if __name__ == "__main__":
    main()
