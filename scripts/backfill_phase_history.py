"""相位史回填 200+ 交易日(v6 组B · 2026-08-27 · 蓝图 §1-L6)

⚠️ v6 切换批钦定(2026-08-27 · 00-PLAN §0)· DEC-194 两融回补先例的相位版

## 它治什么

sentiment_phase_daily 只有 34 天(2026-07-13 起)——相位条件化胜率(「ebb 相买入的
t20 表现 vs ferment 相」)在 n≈34 下**永远检验不了**(铁律 42.1 MDE)。
limit_list_daily 有 641 个交易日(2024-01-02 起),judge_phase 是纯函数 ⇒
逐日重放即可回填全史。

## 口径(与 gather_verified_metrics 完全同源 · 参数化日期)

- 5 指标纯 PG 复算:limit_list_daily U/Z 家数 + 最高连板 + 题材 top1 + T-1 U 股溢价
  (daily_quotes 两日 close 自算)
- 状态机 prev_rows 用**回填链自己的行**(slot='backfill' 升序推进)——链内自洽;
  与现役 verified 行独立(起点不同,重叠段可对照验收)
- 写 slot='backfill'(0165 CHECK 已扩)· **现役读函数 _PHASE_SLOT_FILTER 只认
  intraday/verified ⇒ 决策面结构上读不到回填行** —— 消费方是 L6 检验,不是决策面
  (校准链是温度计非油门 · DEC-198)

## 用法

    uv run python scripts/backfill_phase_history.py            # 全量回填(幂等)
    uv run python scripts/backfill_phase_history.py --verify   # 只跑重叠段一致性对照
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import argparse
import datetime as _dt
import json
from typing import Any

from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.db.pool import db_session
from src.fetch.sentiment_phase import PhaseInputs, judge_phase

logger = get_logger("fetch")

_HISTORY_WINDOW = 10
_CHECKPOINT_EVERY = 50  # 铁律 37:每 50 天报一次进度


def _gather_metrics_for(conn: Any, day: _dt.date) -> PhaseInputs | None:
    """单日 5 指标(gather_verified_metrics 同源 SQL · 参数化日期)· 当日无 U/Z → None"""
    with conn.execute(
        "SELECT COUNT(*) FILTER (WHERE limit_status='U') AS u, "
        "COUNT(*) FILTER (WHERE limit_status='Z') AS z, "
        "MAX(limit_times) FILTER (WHERE limit_status='U') AS h "
        "FROM limit_list_daily WHERE trade_date = %(d)s",
        {"d": day},
    ) as cur:
        agg = cur.fetchone()
    if agg is None or (int(agg["u"] or 0) == 0 and int(agg["z"] or 0) == 0):
        return None
    u_n, z_n = int(agg["u"] or 0), int(agg["z"] or 0)
    h = int(agg["h"]) if agg["h"] is not None else (0 if u_n == 0 else None)

    with conn.execute(
        "SELECT industry, COUNT(*) AS n FROM limit_list_daily "
        "WHERE trade_date = %(d)s AND limit_status = 'U' AND industry IS NOT NULL "
        "GROUP BY industry ORDER BY n DESC LIMIT 1",
        {"d": day},
    ) as cur:
        top1 = cur.fetchone()
    theme = (int(top1["n"]) / u_n) if (top1 is not None and u_n > 0) else None

    with conn.execute(
        "WITH t1 AS (SELECT MAX(trade_date) AS d FROM limit_list_daily "
        "             WHERE trade_date < %(d)s), "
        "y AS (SELECT code FROM limit_list_daily, t1 "
        "      WHERE trade_date = t1.d AND limit_status = 'U') "
        "SELECT AVG((q0.close - q1.close) / q1.close * 100) AS prem "
        "FROM y "
        "JOIN daily_quotes q1 ON q1.code = y.code "
        "JOIN daily_quotes q0 ON q0.code = y.code AND q0.trade_date = %(d)s "
        "JOIN t1 ON q1.trade_date = t1.d "
        "WHERE q1.close > 0",
        {"d": day},
    ) as cur:
        prow = cur.fetchone()
    premium = float(prow["prem"]) if (prow is not None and prow["prem"] is not None) else None

    blowup = (z_n / (u_n + z_n)) if (u_n + z_n) > 0 else None
    # DEC-312 · 退潮辅路径读的 ≥3 板家数(与 live 槽同口径)
    with conn.execute(
        "SELECT count(*) FILTER (WHERE limit_status = 'U' AND COALESCE(limit_times, 1) >= 3) AS h3 "
        "FROM limit_list_daily WHERE trade_date = %(d)s",
        {"d": day},
    ) as cur:
        lrow = cur.fetchone()
    return PhaseInputs(
        limit_up_count=u_n,
        max_board_height=h,
        blowup_rate=blowup,
        yesterday_limit_premium=premium,
        theme_top1_share=theme,
        high_ladder_n=int(lrow["h3"] or 0) if lrow else None,
    )


def run_backfill() -> dict[str, Any]:
    """全量回填(升序推进 · 幂等 ON CONFLICT 刷新)· 链内 prev = backfill 自己的行"""
    written = skipped = 0
    prev_chain: list[dict[str, Any]] = []  # date DESC(judge_phase 约定)· 内存推进免重查
    prev_ladder: int | None = None  # DEC-312 · 上一交易日 ≥3 板家数(退潮辅路径)
    with db_session() as conn:
        with conn.execute(
            "SELECT DISTINCT trade_date FROM limit_list_daily ORDER BY trade_date"
        ) as cur:
            days = [r["trade_date"] for r in cur.fetchall()]
        logger.info(f"phase_backfill · limit_list_daily 覆盖 {len(days)} 交易日 · 开始重放")
        for day in days:
            inputs = _gather_metrics_for(conn, day)
            if inputs is None:
                skipped += 1
                continue
            phase, reasons = judge_phase(inputs, prev_chain, prev_high_ladder_n=prev_ladder)
            prev_ladder = inputs.high_ladder_n
            conn.execute(
                """
                INSERT INTO sentiment_phase_daily
                    (date, phase, slot, limit_up_count, max_board_height, blowup_rate,
                     yesterday_limit_premium, theme_top1_share, inputs_presence, reasons)
                VALUES (%(d)s, %(phase)s, 'backfill', %(zt)s, %(h)s, %(br)s,
                        %(prem)s, %(theme)s, %(presence)s, %(reasons)s)
                ON CONFLICT (date, slot) DO UPDATE SET
                    phase = EXCLUDED.phase,
                    limit_up_count = EXCLUDED.limit_up_count,
                    max_board_height = EXCLUDED.max_board_height,
                    blowup_rate = EXCLUDED.blowup_rate,
                    yesterday_limit_premium = EXCLUDED.yesterday_limit_premium,
                    theme_top1_share = EXCLUDED.theme_top1_share,
                    inputs_presence = EXCLUDED.inputs_presence,
                    reasons = EXCLUDED.reasons
                """,
                {
                    "d": day,
                    "phase": phase,
                    "zt": inputs.limit_up_count,
                    "h": inputs.max_board_height,
                    "br": round(inputs.blowup_rate, 4) if inputs.blowup_rate is not None else None,
                    "prem": (
                        round(inputs.yesterday_limit_premium, 4)
                        if inputs.yesterday_limit_premium is not None
                        else None
                    ),
                    "theme": (
                        round(inputs.theme_top1_share, 4)
                        if inputs.theme_top1_share is not None
                        else None
                    ),
                    "presence": Jsonb({"source": "backfill_replay", "history": bool(prev_chain)}),
                    "reasons": Jsonb(reasons),
                },
            )
            written += 1
            prev_chain.insert(
                0,
                {
                    "phase": phase,
                    "limit_up_count": inputs.limit_up_count,
                    "max_board_height": inputs.max_board_height,
                    "blowup_rate": inputs.blowup_rate,
                },
            )
            del prev_chain[_HISTORY_WINDOW:]
            if written % _CHECKPOINT_EVERY == 0:
                logger.info(f"phase_backfill · 进度 {written}/{len(days)} · 最近 {day}")
    out = {"days_total": len(days), "written": written, "skipped_no_data": skipped}
    logger.info(f"phase_backfill · done {json.dumps(out, ensure_ascii=False)}")
    return out


def run_verify() -> dict[str, Any]:
    """重叠段一致性对照(backfill vs verified 同日相位)· 分歧率高 = 指标源或口径有裂缝"""
    with (
        db_session() as conn,
        conn.execute(
            """
            SELECT b.date, b.phase AS bf, v.phase AS ver
            FROM sentiment_phase_daily b
            JOIN sentiment_phase_daily v ON v.date = b.date AND v.slot = 'verified'
            WHERE b.slot = 'backfill'
            ORDER BY b.date
            """
        ) as cur,
    ):
        rows = [dict(r) for r in cur.fetchall()]
    n = len(rows)
    agree = sum(1 for r in rows if r["bf"] == r["ver"])
    diffs = [f"{r['date']}: bf={r['bf']} vs ver={r['ver']}" for r in rows if r["bf"] != r["ver"]]
    out = {
        "overlap_days": n,
        "agree": agree,
        "agree_pct": round(agree / n * 100, 1) if n else None,
        "diffs": diffs[:20],
        "note": (
            "分歧的合法来源:状态机起点不同(backfill 从 2024 起 · verified 从 2026-07 冷启动)"
            "+ verified 槽当日数据修订;分歧率 >20% 才当口径裂缝查"
        ),
    }
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true", help="只跑重叠段一致性对照")
    args = ap.parse_args()
    if args.verify:
        run_verify()
    else:
        print(json.dumps(run_backfill(), ensure_ascii=False))
        run_verify()
