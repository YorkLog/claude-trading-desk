"""行里的业务日期键 · 唯一一份清单(重大修复 W1b · 2026-11-23 · 设计稿 §14.6 F10「日期列名在读口层统一」).

## 为什么

原来两份平行清单各管一摊:`window_disclosure._DATE_KEYS`(10 键 · 读口窗口回报)与
`evidence_pack._COVERAGE_DATE_KEYS`(17 键 · 证据包输入覆盖表)。库里日期类列名有 68 种,高频的
`snapshot_date`(16 张表)· `as_of` · `as_of_date`(env_gear_daily)· `plan_date` · `court_day` · `event_date` ·
`float_date` · `end_date` 两份里都缺或只在一份里有(`inventory/B2` §4 末段)⇒ 同一行在两处认出的日期不一样,
一处认不出就报「没有日期」。现在两处都 import 这一份。

## 顺序(按顺序取第一个非空 · 改顺序 = 改两处读方的行为)

1. 两份旧清单各自的相对顺序都保住了 —— 只在两份冲突的那一段(`ann_date` 与 `date` / `publish_date` / `survey_date`)
   取证据包的顺序:窗口回报的三个读方(决策档案 · 机构调研 · 研报)的行里不会同时出现冲突的两个键
   (调研行 = `survey_date` + `announce_date` · 研报行 = `publish_date` · 决策行 = `decision_date`),它们的取值不变。
2. 新补的名字一律排在旧名字之后、`created_at` 之前 ⇒ 原来认得出日期的行取值不变,只有原来认不出的行(例:证据包
   `top10_float` 的 `end_date` · `cal_unlock` 的 `float_date` · `consensus_rc` 的 `report_date` · `decisions` 的
   `decision_date`)从「没有日期」变成认得出。
3. `created_at` 永远最后:它是写入时刻,不是业务日期,只在别的都没有时兜底(沿用 `window_disclosure` 原来的规矩)。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

__all__ = ["ROW_DATE_KEYS", "first_date_value"]

ROW_DATE_KEYS: tuple[str, ...] = (
    "trade_date",
    "decision_date",
    "settle_date",
    "flow_date",
    "basic_date",
    "chip_date",
    "rank_date",
    "snapshot_date",
    "cur_date",  # 户数趋势行(`holders_trend_sql`)的当前快照日
    "tdx_date",  # W3-3 通达信行
    "chip_ts_date",  # W5 筹码分位行
    "tech_date",  # W7 技术因子行
    "as_of",
    "announce_date",
    "date",
    "publish_date",
    "report_date",
    "survey_date",
    "sd",
    "ann_date",
    "last_date",
    # ── 2026-11-23 补(库里高频而两份旧清单都缺 · inventory/B2 §4 末段)──
    "as_of_date",
    "plan_date",
    "court_day",
    "for_trade_date",
    "event_date",
    "float_date",
    "end_date",
    "call_date",
    "run_day",
    "pre_date",
    "created_at",
)


def first_date_value(row: Any, keys: tuple[str, ...] = ROW_DATE_KEYS) -> Any:
    """一行里按顺序第一个非空的日期键的原值(不解析 · 不是映射 ⇒ None)."""
    if not isinstance(row, Mapping):
        return None
    for k in keys:
        v = row.get(k)
        if v is not None:
            return v
    return None
