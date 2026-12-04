"""DEC-171 批1 ⑦ · 竞价模板涨幅带历史回放(占板比参数 · P0-3 裁定)

⚠️ DEC-171 钦定(2026-08-01)· PROPOSAL §4.2 P0-3:所有涨幅带参数改占板比(pct_of_limit)
表达;上线前用 daily_quotes 开盘价历史回放板别版参数,不许拍脑袋。
A 股开盘价 = 集合竞价撮合价 → daily_quotes.open 即历史竞价价,gap = open/prev_close−1。

范围声明(诚实):
- 本回放只验证「涨幅带(gap band)」维参数;竞价额比/撤单率两维无历史数据
  (auction_snapshot_daily 自批1 部署起积累,≥20 交易日后批2 回放升级三维)。
- 板别:10cm(主板 60x/00x)/ 20cm(创业板 30x + 科创 688)/ 30cm(北交所 8x/4x/92x)。
  ST 剔除(池治理层排除,P0-3);上市 <10 交易日剔除(新股无限价/波动畸形);
  |gap| > 0.6×limit 以上仍保留统计,|gap| > 1.5×limit 判疑似除权剔除(防呆#5 板别版)。
- persona 维度叠加(游资/机构/散户拥挤票分组)待 chip_persona 60d 回填后批2 做;
  本轮输出全市场 + 板别分层,供模板占板比带初值定标。

输出:docs/redesign-2026-08/replay/AUCTION-REPLAY-<date>.md + stdout 摘要。
用法:uv run python scripts/replay_auction_bands.py [--days 120]
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db.pool import db_session  # noqa: E402

# 五模板涨幅带 · 占板比表达(design_C §2.2 原绝对带 ÷ 10cm 板换算的初值,回放定标)
# (name, band_lo_of_limit, band_hi_of_limit)
TEMPLATE_BANDS: list[tuple[str, float, float]] = [
    ("hot_money(游资 · 原+2~+6% @10cm)", 0.20, 0.60),
    ("inst(机构 · 原-1~+3% @10cm)", -0.10, 0.30),
    ("retail(散户拥挤 · 原-3~+1% @10cm · >0.30L 硬弃)", -0.30, 0.10),
    ("quant(量化 · 原-2~+2% @10cm)", -0.20, 0.20),
    # ⚠️ persona `nt` 中文名 DEC-177 已由「国家队」改为「宽基ETF」(它是宽基 ETF 活跃度,
    #    不是汇金持仓;旧名与已知数据方向相反)· 模板 key `national` 是历史遗留,不改动 key
    ("national(宽基ETF · 原-1.5~+2.5% @10cm)", -0.15, 0.25),
]
RETAIL_HARD_REJECT_OF_LIMIT = 0.30  # 散户拥挤票高开 >0.30×limit 机械弃(负 alpha 防火墙)

_SQL = """
WITH px AS (
    SELECT dq.code, dq.trade_date, dq.open, dq.close,
           LAG(dq.close) OVER (PARTITION BY dq.code ORDER BY dq.trade_date) AS prev_close,
           LEAD(dq.close) OVER (PARTITION BY dq.code ORDER BY dq.trade_date) AS next_close
    FROM daily_quotes dq
    WHERE dq.trade_date >= (
        SELECT MIN(d) FROM (
            SELECT DISTINCT trade_date AS d FROM daily_quotes
            ORDER BY d DESC LIMIT %(days)s
        ) w
    )
),
uni AS (
    SELECT p.*, s.name, s.list_date
    FROM px p JOIN stocks s ON s.code = p.code
    WHERE p.prev_close IS NOT NULL AND p.open IS NOT NULL AND p.open > 0
      AND s.name NOT ILIKE '%%ST%%'
      AND (s.list_date IS NULL OR p.trade_date > s.list_date + INTERVAL '14 days')
)
SELECT code, trade_date, open, close, prev_close, next_close FROM uni
"""


def board_limit(code: str) -> float | None:
    """板别涨跌幅限制(小数)· 未识别返 None 剔除"""
    if code.startswith(("688", "689", "300", "301", "302")):
        return 0.20
    if code.startswith(("600", "601", "603", "605", "000", "001", "002", "003")):
        return 0.10
    if code.startswith(("83", "87", "88", "43", "92")):
        return 0.30
    return None


def replay(days: int) -> tuple[str, list[str]]:
    with db_session() as conn, conn.cursor() as cur:
        cur.execute(_SQL, {"days": days})
        rows = cur.fetchall()

    # 分板别聚合:gap_of_limit 桶 × (t0=open→close, t1=open→next_close)
    boards: dict[str, list[tuple[float, float, float | None]]] = {
        "10cm": [],
        "20cm": [],
        "30cm": [],
    }
    dropped_exright = 0
    for r in rows:
        lim = board_limit(r["code"])
        if lim is None:
            continue
        prev = float(r["prev_close"])
        gap = float(r["open"]) / prev - 1.0
        gol = gap / lim  # gap 占板比
        if abs(gol) > 1.5:  # 疑似除权(防呆#5 板别版:1.5×limit)
            dropped_exright += 1
            continue
        t0 = float(r["close"]) / float(r["open"]) - 1.0
        t1 = (float(r["next_close"]) / float(r["open"]) - 1.0) if r["next_close"] else None
        key = "10cm" if lim == 0.10 else ("20cm" if lim == 0.20 else "30cm")
        boards[key].append((gol, t0, t1))

    lines: list[str] = []
    summary: list[str] = []
    lines.append(f"# 竞价模板涨幅带回放 · {date.today().isoformat()} · 窗口 {days} 交易日")
    lines.append("")
    lines.append("> DEC-171 批1⑦ · P0-3 占板比定标 · 数据=daily_quotes 开盘价(=竞价撮合价)")
    lines.append(
        f"> 样本:10cm {len(boards['10cm'])} / 20cm {len(boards['20cm'])} / 30cm {len(boards['30cm'])} 股日 · 疑似除权剔除 {dropped_exright}"
    )
    lines.append("")

    def _stats(subset: list[tuple[float, float, float | None]]) -> tuple[int, float, float]:
        t1s = [x[2] for x in subset if x[2] is not None]
        n = len(t1s)
        if n == 0:
            return 0, 0.0, 0.0
        avg = sum(t1s) / n * 100
        win = sum(1 for v in t1s if v > 0) / n * 100
        return n, avg, win

    for bname, lo, hi in TEMPLATE_BANDS:
        lines.append(f"## {bname} · 占板比带 [{lo:+.2f}L, {hi:+.2f}L]")
        lines.append("")
        lines.append(
            "| 板别 | 带内 n | 带内触发率 | 带内 t1 均值 | 带内 t1 胜率 | 带上方 t1 均值 | 带下方 t1 均值 |"
        )
        lines.append("|---|---|---|---|---|---|---|")
        for bd in ("10cm", "20cm", "30cm"):
            data = boards[bd]
            if not data:
                lines.append(f"| {bd} | 0 | — | — | — | — | — |")
                continue
            in_band = [x for x in data if lo <= x[0] <= hi]
            above = [x for x in data if x[0] > hi]
            below = [x for x in data if x[0] < lo]
            n_in, avg_in, win_in = _stats(in_band)
            n_ab, avg_ab, _ = _stats(above)
            n_be, avg_be, _ = _stats(below)
            trig = len(in_band) / len(data) * 100
            lines.append(
                f"| {bd} | {n_in} | {trig:.1f}% | {avg_in:+.2f}% | {win_in:.1f}% | "
                f"{avg_ab:+.2f}%(n={n_ab}) | {avg_be:+.2f}%(n={n_be}) |"
            )
        lines.append("")

    # retail 硬线专项:高开 >0.30L 的 t1(负 alpha 防火墙验证)
    lines.append(f"## retail 硬弃线专项 · 高开 > {RETAIL_HARD_REJECT_OF_LIMIT:.2f}L 的 t1 表现")
    lines.append("")
    lines.append("| 板别 | n | t1 均值 | t1 胜率 | 对照:0.10~0.30L 带 t1 均值 |")
    lines.append("|---|---|---|---|---|")
    for bd in ("10cm", "20cm", "30cm"):
        data = boards[bd]
        hot = [x for x in data if x[0] > RETAIL_HARD_REJECT_OF_LIMIT]
        mid = [x for x in data if 0.10 <= x[0] <= 0.30]
        n_h, avg_h, win_h = _stats(hot)
        _, avg_m, _ = _stats(mid)
        lines.append(f"| {bd} | {n_h} | {avg_h:+.2f}% | {win_h:.1f}% | {avg_m:+.2f}% |")
        summary.append(
            f"{bd}: 高开>{RETAIL_HARD_REJECT_OF_LIMIT}L t1均值 {avg_h:+.2f}%(n={n_h}) vs 0.1-0.3L 带 {avg_m:+.2f}%"
        )
    lines.append("")
    lines.append(
        "**局限声明**:①无竞价额比/撤单率维(auction_snapshot_daily 批1 起积累,批2 三维回放);"
        "②无 persona 分组(chip_persona 回填后叠加);③t1=open→次日 close(T+1 纪律口径);"
        "④带内均值为全市场无条件统计,模板真实触发还叠加资金/相位条件,此处只定标带边界的合理区间。"
    )
    return "\n".join(lines), summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=120)
    args = ap.parse_args()
    report, summary = replay(args.days)
    out_dir = Path("docs/redesign-2026-08/replay")
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"AUCTION-REPLAY-{date.today().isoformat()}.md"
    out.write_text(report, encoding="utf-8")
    print(f"[replay] 报告已写 {out}")
    for s in summary:
        print(" ", s)


if __name__ == "__main__":
    main()
