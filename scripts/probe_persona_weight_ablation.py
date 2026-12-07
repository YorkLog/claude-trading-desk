"""筹码画像 5 组权重的**置零测试** —— 问题四 §4.4 ④ 的那把照妖镜.

## 为什么一组 Σ=1 的权重不能问「响没响」

阈值至少能问「它触发过没有」;**一组权重永远在生效、永远不报错**,
所以 `constant_registry` 的三向判据(触顶 / 恒 0 / 恒 100%)对它一条都不适用。
唯一能问的是:**把某一维的权重置零,输出会变多少?**

    变化 ≈ 0  ⇒ 这一维在**装饰**,不在决策
    变化很大  ⇒ 它实际在单独定调,而它的数据质量就是画像的天花板

已知头号嫌疑:`chip_persona.RETAIL_WEIGHTS.auction_cancel`(0.15)注释自己写着
「批1 恒 null 留接口」;以及 `margin_momo`(0.20)—— `ISSUE-0817B` 实测它的
60 日分位窗**从建成起就没填满过**(两融历史只有 42 个交易日)。

## 口径(为什么不能简单地把权重设成 0 再比)

`combine_persona` 对 null 信号做**重归一**(`acc / valid_w`),所以:
- 一维**恒 null** 时,它本来就不参与 —— 置零后输出**必然完全不变**,
  这不能读成「它没用」,只能读成「**它现在没有数据**」。两者要分开报。
- 一维有数据时,置零 = 把它的权重摊给其余维 ⇒ 变化量才是它的真实影响力。

⚠️ **本脚本只报不改**(用户 2026-08-16:「权重和阈值的修复一定要对现在最新的系统设计
有帮助再修复,有负反馈或者不一致的要慎重决定」)。

用法:`uv run python scripts/probe_persona_weight_ablation.py`
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db.pool import db_session  # noqa: E402

# ISSUE-0817C(2026-09-18):算法住 `src/fetch/weight_ablation_job.py`(每周日 17:30 自动跑并写探针),
#   本脚本只是人读的细表 —— 同一份实现,不许各写一份。
from src.fetch.weight_ablation_job import (  # noqa: E402
    PERSONA_GROUPS as _GROUPS,
)
from src.fetch.weight_ablation_job import (
    ablate_persona,
    load_persona_signal_lists,
)

#: persona 列 → 该 persona 的 signals JSON 列(chip_persona_daily 落库形态)
_SIG_COL = "signals"


def _load(conn: Any) -> list[dict[str, Any]]:
    with conn.execute(
        f"SELECT code, label, {_SIG_COL} FROM chip_persona_daily "
        "WHERE trade_date = (SELECT MAX(trade_date) FROM chip_persona_daily)"
    ) as cur:
        return [dict(r) for r in cur.fetchall()]


def main() -> None:
    with db_session() as conn:
        by_group = load_persona_signal_lists(conn)
    if not any(by_group.values()):
        print("chip_persona_daily 无数据 ⇒ 无法做置零测试(诚实退出,不用造数)")
        return
    for gname, weights in _GROUPS.items():
        sig_lists = by_group.get(gname) or []
        if not sig_lists:
            print(f"── {gname}:signals 里取不到该组 ⇒ 跳过(不猜结构)")
            continue
        rows = ablate_persona(sig_lists, weights)
        print(f"── {gname}(样本 {len(sig_lists)})")
        for d in rows:
            if d["present"] == 0:
                verdict = "🔴 该维恒 null —— **不是没用,是没数据**(置零必然零变化,读不出影响力)"
            elif d["killed"] and d["killed"] >= max(1, len(sig_lists)) * 0.5:
                verdict = f"🔵 承重墙 —— 移除它 {d['killed']}/{len(sig_lists)} 行**直接出不了分**"
            elif d["mean_delta"] < 0.5:
                verdict = "🟡 平均变化 <0.5 分 ⇒ 在装饰不在决策"
            elif d["mean_delta"] < 3:
                verdict = "🟢 有实质影响"
            else:
                verdict = "🔵 影响很大 —— 它的数据质量就是画像的天花板"
            print(
                f"   {d['dim']:22s} w={d['w']:.2f} · 有数 {d['present']:>4d}/{d['n']:<4d}"
                f" · 置零后 均变 {d['mean_delta']:5.2f} 最大 {d['max_delta']:5.2f} 出不了分 {d['killed']:>3d}  {verdict}"
            )
        print()


if __name__ == "__main__":
    main()
