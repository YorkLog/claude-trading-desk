"""🪦 线级授权 + 线内梯队(DEC-289 P8 · W17)已退役(DEC-338 起退场:夜里不再出买单)· 薄模块.

DEC-338 之前(已退役):庭为每条明日主攻线写一条作战计划 `lines[]`(线额度 · 梯队替补 · 主攻线外转正组 · 转正条件 · 走强路径),
本模块做写口核与机器预审。DEC-338 起作战计划写口停收 `lines`(`battle_plan.RETIRED_PAYLOAD_KEYS`),
线的强 / 坏条件、线内角色与「明日主攻」改写在线卡判断栏(`record_card_judgement(kind='line')`),买入由执行官白天按盘面下。

这里只剩两个被别的文件 import 的现役符号(签名不变):`stock_names`(认 ST 板幅 · `arrival_router`)·
`GAP_STOP_PCT_RANGE`(白天买入次日剧本的低开止损幅度 · `desk_act.validate_next_day_plan`)。
中性落点(`board_rules` / `desk_act`)在钱路文件里,读方改 import 之前原样留在这里。
🪦 2026-11-24 已删(DEC-338 · 全仓 `git grep -w` 零生产调用方):主攻线外组的机器 key 与一天转正只数上限(规则
`bench.conversion_money_hypothesis` 的原语同批删)与已退役的走强路径三种形态的中文名表。
"""

from __future__ import annotations

from typing import Any

from psycopg.rows import dict_row

# ── 被作战计划之外的文件 import 的符号(签名不变)──────────────────────────────────────────

#: DEC-309 ③(2026-10-27 · `#1019`)· 次日低开止损幅度的合法区间(%)· 白天盘中买入的次日剧本照用(`desk_act`)
GAP_STOP_PCT_RANGE: tuple[float, float] = (1.0, 20.0)


def stock_names(conn: Any, codes: list[str]) -> dict[str, str]:
    """`stocks.name`(板幅要认 ST / 未股改:主板 ST 与 S 打头的票不是 10%)· 读不到的票不在结果里."""
    if not codes:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT code, name FROM stocks WHERE code = ANY(%s)", (codes,))
        return {str(r["code"]): str(r["name"]) for r in cur.fetchall() if r["name"]}


# 🪦 DEC-338 最后一轮清扫:六个空壳(validate_lines_shape · validate_bench_script · validate_strong_path · strong_path_errs ·
#    validate_lines_db · premise_answer_errs)无调用方,连登记表执行点与原语 `strong_path_errs` 一起删
