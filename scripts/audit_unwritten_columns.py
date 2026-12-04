#!/usr/bin/env python
"""执行链主表里「有读口、近 30 天从没被写过」的列(2026-10-09 · 检查优化官 · 只读)

## 它治的病 —— 10-09 上午一次抓到两列

0207(DEC-211 §1.2 / §1.3)给三张表加了列,其中两件**加了列、没接写方**:
- `trade_plans.direction_key`:141 张单 0 张有值 ⇒ 存活核「方向 retired ⇒ 撤 / 轮出 ⇒ 进庭」从上线起没求值过;
- `holdings.realize_*`:28 行全空 ⇒ 待裁队列「兑现单键已锁无上行腿」过了兑现期限照样报。
同天还抓到一列「有写方、但写在别的语义上」:现金核对读 `trigger_ledger.last_fired_on` 判「今天响的」,
而开火函数从不写它 ⇒ DEC-215 那条防护从上线起没起作用(测试夹具手写了这一列 ⇒ 一直绿)。

现有两道列审计都看**结构**:`audit_write_only_columns`(有写无读)· `audit_column_consumers`(谁在读)。
**反方向「有读口、没写方」只能看数据**:读方写在 SQL 里、写方压根不存在 —— 结构扫描找不到「不存在的东西」。

## 判据

一列报 `unwritten` 需同时满足:
1. 表在 `TABLES` 里(执行链主表 · 只看近 `WINDOW_DAYS` 天的行 · 行数 ≥ `MIN_ROWS` 才判);
2. 窗内该列 **0 行非空**;
3. 列名在 `src/**/*.py`(不含迁移)里有**读形态**的出现:`SELECT` / `WHERE` / `AND` / `JOIN` / `COALESCE(`
   同行出现,或 `.get("<列>")` / `["<列>"]`;
4. 不在 `KNOWN_EMPTY`(带理由的白名单:已退役机制 / 天然稀疏 / 口径住在别处)。
⚠️ 判 `unwritten` ≠ 判该修:它是**待裁清单** —— 可能是写方漏接(今天两例),也可能是该进白名单的合法空列。

## 反向自测(`--selftest`)

用合成数据跑判据纯函数:有读口的全空列必须被抓到;有值的列、白名单列、无读口的列都不许报。
抓不到 ⇒ exit 2。

用法:
    uv run python scripts/audit_unwritten_columns.py [--json]
    uv run python scripts/audit_unwritten_columns.py --selftest
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(ROOT))

WINDOW_DAYS = 30
MIN_ROWS = 20

#: 表 → 「近 N 天」用哪一列切(holdings 行少 ⇒ 全量)
TABLES: dict[str, str | None] = {
    "trade_plans": "created_at",
    "trigger_ledger": "armed_at",
    "holdings": None,
    "holding_thesis": None,
    "decisions": "created_at",
}

#: 已知合法的空列(**写明理由** · 加一行 = 裁过一次;理由过期就删掉让它重新报)
KNOWN_EMPTY: dict[tuple[str, str], str] = {
    ("trigger_ledger", "superseded_by"): "只在腿被替换时写 · 近期无替换是常态",
    ("decisions", "override_of"): "推翻协议没人用是读数不是缺陷 · 日报单独印「推翻单 N 次」",
    ("decisions", "override_basis"): "同上",
    ("decisions", "catalysts"): "写方早撤 · 随死件删列(设计稿 F)",
    ("decisions", "fetched_at"): "写方早撤 · 随死件删列(设计稿 F)",
    ("trigger_ledger", "template_id"): "竞价模板腿才有 · 近两月竞价腿 2 张",
    ("trade_plans", "pair_id"): (
        "天然稀疏:只有同一决策同时产一买一卖才写(`autopair_by_decision` · 建单 / 改单两路都调)· 做T 配对单随 DEC-218 D9 退役、"
        "盘中做T 归执行官实时定(DEC-288)⇒ 最后一次 2026-10-09(全史 4 行)· 11-08 首次掉出 30 天窗变红 · 写方仍接着"
    ),
    ("trigger_ledger", "overnight_risk"): "尾盘腿的隔夜风险三键住预案 legs JSON,台账列无读方",
    ("decisions", "gate_waivers"): (
        "天然稀疏:只在某道闸读库失败、放行(fail-open)时才写(`record_decision` 闸 fail-open 留痕 · DEC-204 / 0194)"
        "· 全史 5 行 / 10,325 行、最后一次 2026-10-13 · 近 30 天没有闸读失败 = 健康;读口 `ops_digest.read_gate_waivers` 每天在看"
        "(台账 #1225 ② · 2026-11-16 复核)"
    ),
    ("holdings", "margin_balance"): "全现金账户 · DEC-214 C-3b 移除杠杆",
    ("holdings", "margin_ratio"): "同上",
    ("holdings", "liquidation_price"): "同上",
    ("holdings", "short_notional"): "无融券 · direction=short 才写",
    # decisions:已退役机制的列(EV / 凯利 / 校准 / Brinson / 三轨 · DEC-198 / DEC-214 / DEC-218 D5 D7 D9)
    **{
        ("decisions", c): "已退役机制的历史列(DEC-198 / DEC-214 / DEC-218)"
        for c in [
            "annualized_expected_return",
            "benchmark_snapshot",
            "sell_dimension_scores",
            "decision_score",
            "financing_net_return",
            "position_after",
            "account_snapshot",
            "pillars",
            "scorecard",
            "execution_gap_reason",
            "age_seconds",
            "freshness_grade",
            "data_timeliness_snapshot",
            "max_drawdown_threshold",
            "confidence_color",
            "decision_quality_score",
            "outcome_score",
            "analysis_hours",
            "brinson_allocation_pct",
            "brinson_stock_pct",
            "brinson_timing_pct",
            "brinson_sector_pct",
            "prior_confidence",
            "posterior_confidence",
            "bayes_factor",
            "ff5_exposures",
            "quality_factor",
            "liquidity_factor",
            "similar_cases_count",
            "contrarian_ratio",
            "consensus_score",
            "bias_flags",
            "cowork_output_link",
            "calibrated_by_history",
            "holding_horizon",
            "ev_computed",
            "ev_position_discount",
            "t_parent_decision_id",
            "line_override_reason",
        ]
    },
    # decisions:远期回填列 · 30 天窗内天然未到期
    **{
        ("decisions", c): "远期结果回填列 · 窗内未到期"
        for c in [
            "t20_return",
            "t20_alpha",
            "t60_pnl_pct",
            "t120_pnl_pct",
            "t250_pnl_pct",
            "t20_return_x",
            "t20_alpha_x",
        ]
    },
}

_READ_LINE_RE = re.compile(r"SELECT|WHERE|\bAND\b|\bJOIN\b|COALESCE\(|ORDER BY|\bON\b", re.I)


def _src_blob_lines() -> list[str]:
    lines: list[str] = []
    for p in SRC.rglob("*.py"):
        if "migrations" in p.parts or "__pycache__" in p.parts:
            continue
        try:
            lines.extend(p.read_text(encoding="utf-8").splitlines())
        except (OSError, UnicodeDecodeError):
            continue
    return lines


def has_reader(col: str, lines: list[str]) -> bool:
    """列名在 src 里有没有读形态的出现(纯函数)."""
    word = re.compile(rf"\b{re.escape(col)}\b")
    get_form = re.compile(
        rf"""(\.get\(\s*["']{re.escape(col)}["']|\[\s*["']{re.escape(col)}["']\s*\])"""
    )
    for ln in lines:
        if get_form.search(ln):
            return True
        if word.search(ln) and _READ_LINE_RE.search(ln) and "INSERT" not in ln.upper():
            return True
    return False


def judge(
    counts: dict[str, dict[str, int]],
    n_rows: dict[str, int],
    lines: list[str],
    *,
    known: dict[tuple[str, str], str] | None = None,
    min_rows: int = MIN_ROWS,
) -> list[dict[str, Any]]:
    """判据纯函数:{表: {列: 非空数}} + 行数 + src 行 ⇒ unwritten 清单."""
    known = KNOWN_EMPTY if known is None else known
    out: list[dict[str, Any]] = []
    for tbl, cols in counts.items():
        if n_rows.get(tbl, 0) < min_rows:
            continue
        for col, nn in cols.items():
            if nn != 0 or (tbl, col) in known:
                continue
            if has_reader(col, lines):
                out.append({"table": tbl, "column": col, "rows": n_rows[tbl]})
    return out


def _counts() -> tuple[dict[str, dict[str, int]], dict[str, int]]:
    from src.db.pool import db_session

    counts: dict[str, dict[str, int]] = {}
    n_rows: dict[str, int] = {}
    with db_session() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        for tbl, ts in TABLES.items():
            cols = [
                str(r["column_name"])
                for r in conn.execute(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema='public' AND table_name=%s ORDER BY ordinal_position",
                    (tbl,),
                ).fetchall()
            ]
            if not cols:
                continue
            where = f"{ts} > now() - interval '{WINDOW_DAYS} days'" if ts else "TRUE"
            sel = ", ".join(f'count("{c}") AS "{c}"' for c in cols)
            row = conn.execute(f"SELECT count(*) AS __n, {sel} FROM {tbl} WHERE {where}").fetchone()  # noqa: S608 · 表名 / 列名来自 information_schema
            if row is None:
                continue
            n_rows[tbl] = int(row["__n"])
            counts[tbl] = {c: int(row[c]) for c in cols}
    return counts, n_rows


def _selftest() -> int:
    lines = [
        "SELECT p.plan_id, p.zz_read_col FROM trade_plans p",
        "    x = plan.get('zz_get_col')",
        "INSERT INTO trade_plans (zz_write_only) VALUES (%s)",
    ]
    counts = {
        "trade_plans": {
            "zz_read_col": 0,  # 有读口 · 全空 ⇒ 必须报
            "zz_get_col": 0,  # .get 读形态 · 全空 ⇒ 必须报
            "zz_filled": 5,  # 有值 ⇒ 不报
            "zz_known": 0,  # 白名单 ⇒ 不报
            "zz_write_only": 0,  # 只有写口 ⇒ 另一类 · 不报
            "zz_nobody": 0,  # 谁都没提 ⇒ 不报
        }
    }
    known = {("trade_plans", "zz_known"): "selftest"}
    got = {h["column"] for h in judge(counts, {"trade_plans": 50}, lines, known=known)}
    want = {"zz_read_col", "zz_get_col"}
    if got != want:
        print(f"🔴 探测器失真:应报 {sorted(want)} · 实报 {sorted(got)}")
        return 2
    if judge(counts, {"trade_plans": 5}, lines, known=known):
        print("🔴 行数不足仍报 —— 小表噪声闸失效")
        return 2
    print("✅ 探测器活着 · 有读口全空列抓得到 · 有值 / 白名单 / 只写 / 无人提 / 小表均不误报")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if "--selftest" in args:
        return _selftest()
    counts, n_rows = _counts()
    hits = judge(counts, n_rows, _src_blob_lines())
    if "--json" in args:
        print(
            json.dumps(
                {
                    "unwritten": [f"{h['table']}.{h['column']}" for h in hits],
                    "tables": n_rows,
                    "window_days": WINDOW_DAYS,
                },
                ensure_ascii=False,
            )
        )
        return 0
    print(
        f"执行链主表「有读口、近 {WINDOW_DAYS} 天从没被写」的列 **{len(hits)}** 个(行数:{n_rows})"
    )
    for h in hits:
        print(f"  🔴 {h['table']}.{h['column']}(窗内 {h['rows']} 行全空)")
    if not hits:
        print("  (0 个 · 读到 0 时先跑 --selftest 确认探测器活着)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
