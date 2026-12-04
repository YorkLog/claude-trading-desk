"""southbound vendor 单位换算 · 单一真相共享函数(A22-P0-1 治本 · 2026-07-23).

⚠️ REPAIR-PLAN-2026-07-23 FIX-1 钦定(照 DEC-166 NEW-3 news_source_tz(略)范式)·
重大变更需用户当场拍板 · 不允许凭感觉删除

背景(A22-P0-1 · FULL-ISSUE-REPORT-2026-07-22):
- em `stock_hsgt_hist_em(南向资金)` 的「历史累计净买额」vendor 单位=万亿港元
  (恒等式 cum(t)-cum(t-1)=1e-4×daily 实证 2630/2670 行 · SCAN2-3 2026-07-19)。
- DB 列 `southbound_flow_daily.cumulative_net_buy_yi` 口径=亿 → 必须 ×1e4 归一。
- 07-19 修复只改了主 job(intel_jobs)一处;第二写入路径 backfill_dec070_p0.py 漏改 →
  em 南向 T+1 披露使 16:35 EOD 永拉不到当日行 → 每晨 06:30 morning_backfill 全量 upsert
  把回填成果整表翻盘回 vendor 原值(修复失效 · 表内单位每日横跳)。
- 治本:同语义两处实现=漂移温床 → 收敛到本共享函数 · 两写入路径同调。

消费方:src/fetch/intel_jobs.py(fetch_southbound_flow_eod 主 job)+
        scripts/backfill_dec070_p0.py(backfill_southbound_flow 第二写入路径)。
"""

from __future__ import annotations

import math

_CUM_WAN_YI_TO_YI = 1e4


def southbound_cum_to_yi(raw: object) -> float | None:
    """em「历史累计净买额」vendor 值(万亿港元)→ 亿(southbound_flow_daily.cumulative_net_buy_yi 口径).

    None / 非数值 / NaN / Inf / 0 → None(0 视同缺值 · 与两条既有写入路径的 `or None` 语义一致)。
    """
    if raw is None:
        return None
    try:
        f = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f) or f == 0.0:
        return None
    return f * _CUM_WAN_YI_TO_YI
