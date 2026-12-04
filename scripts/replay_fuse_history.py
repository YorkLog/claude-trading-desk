"""DEC-171 批1 ⑦ · 大盘保险丝历史回放驱动(R3 §1.1 验证门 4 · 三窗全验版)

⚠️ DEC-171 钦定(2026-08-01 · 2026-08-02 冷启动补验收口):
- 批 1 时 2024-02 窗数据不可得 → 曾诚实降级只跑窗 1/2;2026-08-02 分位历史回灌到 2023-10-09 起
  (含退市名录)→ 窗 3 补验通过:L2 精确命中 2024-02-05(千股跌停日 · 跌停 1000 家)+ 2024-02-07,
  叠加 02-28 第二波。
- 三门终态(FUSE-REPLAY-2026-08-02):护盘门 ✅ 2025-04-07/08 · 误报门 ✅ L2=0 · 踩踏门 ✅

ETF 成交额:`run_fuse_replay` 缺省读 `etf_quote_daily`(4 旗舰合计 · 与实盘 `_etf_amount_rows_pg` 同一条路)。
🔴 DEC-230(2026-09-17)删掉原「tushare fund_daily 按窗注入」—— 切换回补(`etf_quote_fetch --start 2024-01-01`)
之后库里有三个窗需要的全部历史;回放读实盘同一张表,也免掉两边单位 / 对齐不一致。
输出:docs/redesign-2026-08/replay/FUSE-REPLAY-<date>.md
用法:uv run python scripts/replay_fuse_history.py
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.fetch.market_fuse import run_fuse_replay  # noqa: E402


def main() -> None:
    lines: list[str] = [
        f"# 保险丝历史回放 · {date.today().isoformat()}",
        "",
        "> DEC-171 批1⑦ · R3 验证门4 · 判定逻辑=verified 槽(市值代理集按月自建)",
        "> ⚠️ 2024-02 踩踏门:本地历史不可得(daily_basic/daily_quotes 2025-01 起 · limit_list 2026-06 起)",
        "> → 周末冷启动『分位历史回灌』后补验,本轮不假装验过。",
        "",
    ]

    # 窗 1 · 2025-04 护盘门(关税冲击周 · A∧B 必须命中)
    r1 = run_fuse_replay(date(2025, 3, 15), date(2025, 5, 15))
    rescue_days = [r["trade_date"] for r in r1 if r["rescue_state"] != "none"]
    strong_days = [r["trade_date"] for r in r1 if r["rescue_state"] == "strong_rescue"]
    lines += [
        "## 窗 1 · 2025-03-15 ~ 2025-05-15(护盘门:2025-04 初关税冲击 · 期望 A∧B 命中)",
        "",
        f"- 交易日 {len(r1)} · rescue 命中日:{rescue_days or '无'}(strong:{strong_days or '无'})",
        f"- **门判定:{'✅ 通过(2025-04 窗内有 rescue 日)' if any(d.startswith('2025-04') for d in rescue_days) else '❌ 未过(2025-04 无 rescue 命中,需查阈值/数据)'}**",
        "",
    ]

    # 窗 2 · 近 60 交易日误报门(L2≤2 · rescue 误报观察)
    r2 = run_fuse_replay(date(2026, 5, 1), date(2026, 7, 31))
    l2_days = [r["trade_date"] for r in r2 if r["stampede_state"] == "L2_stampede"]
    l1_days = [r["trade_date"] for r in r2 if r["stampede_state"] == "L1_warning"]
    resc2 = [r["trade_date"] for r in r2 if r["rescue_state"] != "none"]
    lines += [
        "## 窗 2 · 2026-05-01 ~ 2026-07-31(误报门:L2 ≤2 次 · R3 门4)",
        "",
        f"- 交易日 {len(r2)} · L2:{len(l2_days)} 次 {l2_days} · L1:{len(l1_days)} 次 · rescue:{len(resc2)} 次 {resc2}",
        f"- **门判定:{'✅ 通过(L2≤2)' if len(l2_days) <= 2 else f'❌ 未过(L2={len(l2_days)}>2 · 阈值需收紧)'}**",
        "- 注:窗内 limit_list 自 2026-06-05 起才有跌停家数 → 06-05 前 L2 不可确认(judge 内已按缺数据降级 · 见 metrics.degraded)",
        "",
    ]

    # 窗 3 · 2024-02 踩踏门(daily_quotes / daily_basic 2023-10-09 起 + limit_list 全窗)
    r3 = run_fuse_replay(date(2024, 1, 15), date(2024, 3, 15))
    l2_days3 = [r["trade_date"] for r in r3 if r["stampede_state"] == "L2_stampede"]
    l1_days3 = [r["trade_date"] for r in r3 if r["stampede_state"] == "L1_warning"]
    core = [d for d in l2_days3 if "2024-02-02" <= d <= "2024-02-08"]
    lines += [
        "## 窗 3 · 2024-01-15 ~ 2024-03-15(踩踏门:2024-02-05±3 必触 L2 · R3 门4 补验)",
        "",
        f"- 交易日 {len(r3)} · L2:{len(l2_days3)} 次 {l2_days3} · L1:{len(l1_days3)} 次 {l1_days3}",
        f"- **门判定:{'✅ 通过(2024-02-05±3 触 L2:' + str(core) + ')' if core else '❌ 未过(2024-02-05±3 无 L2 命中 · 需查代理集/阈值)'}**",
        "- 数据底座:分位历史 2023-10-09 起(含退市票)· 跌停家数 = limit_list_daily(DEC-230 起 iFinD 问财)",
        "",
    ]

    out = Path("docs/redesign-2026-08/replay") / f"FUSE-REPLAY-{date.today().isoformat()}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"[fuse-replay] 报告已写 {out}")
    # Windows GBK 控制台打不出 emoji · stdout 摘要做 ASCII 安全化(报告文件本体 UTF-8 不受影响)
    safe = "\n".join(lines[6:14]).encode("gbk", errors="replace").decode("gbk")
    print(safe)


if __name__ == "__main__":
    main()
