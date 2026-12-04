"""二线活跃池 10 个 · b3-done sub-batch 4 决策 6 钦定(WebSearch 2025-2026 实证)

⚠️ 数据时效(feedback_websearch_recent_data_only · 跨项目铁律):
- profile 数据严格只取 2025-04 ~ 2026-04(最近 1 年)
- 章建平 1996/2007 / 北八道 2018 等历史不展开

⚠️ 决策 6 钦定(2026-04-27 sub-batch 4)· 主方案附录 G line 3380
- 候选生成:seed_tier2_active_pool 跑 SQL group by seat_id · SUM(net_amount) top 10
- 真候选名 = actions backfill 完成后 SQL 真出 · 不是 Phase A.1 凭感觉填
- 每条 profile 走 b3-batch2 范式(L2-websearch + 维度 11/12 留 L3 待用户)

本文件每条 trader entry 由 SQL 真候选 + WebSearch 实证填充:
- name = 候选席位代表 trader 名(WebSearch 实证)
- tier = 'tier2_active'
- status = 'active'(候选已活跃 · 进入 active 主查询)
- primary_seat_name = 候选 seat_name 字面
- profile = 12 维 + meta(L2-websearch + 维度 11/12 空 list)

📋 总入库 = 7(top1) + 27(tier1) + 10(institution) + 10(tier2_active) = 54
"""

from __future__ import annotations

from typing import Any

from src.db.traders import make_empty_profile_v1

_LAST_WEBSEARCH = "2026-04-27T00:00:00+00:00"


def _tier2_active_profile(
    *,
    display_name: str,
    real_name: str,
    primary_seat: str,
    aliases: list[str] | None = None,
    track_cases: list[dict[str, str]] | None = None,
    capital_duration: str = "短中线",
    aggressiveness: int = 6,
    sectors: list[str] | None = None,
    themes: list[str] | None = None,
    naming_note: str = "",
) -> dict[str, Any]:
    """tier2_active 通用 profile 构造器(L2-websearch · 跟 b3-batch2 institution 范式一致)"""
    p = make_empty_profile_v1(
        display_name=display_name,
        real_name=real_name,
        data_quality_tag="L2-websearch",
        last_websearch_at=_LAST_WEBSEARCH,
        naming_note=naming_note,
    )
    p["basic_info"] = {
        "name_zh": real_name or display_name,
        "aliases": aliases or [],
        "primary_seat": primary_seat,
    }
    p["track_record"] = {
        "representative_cases": track_cases or [],
        "strategy_type": "二线活跃池 · 短中线 + 题材轮动",
    }
    p["capital_style"] = {
        "duration": capital_duration,
        "aggressiveness": aggressiveness,
        "scale_yi": None,
    }
    p["sector_preference"] = {
        "favorite_sectors": sectors or [],
        "source": "2025-2026 龙虎榜 SQL top10",
    }
    p["theme_preference"] = {
        "favorite_themes": themes or [],
        "source": "2025-2026 龙虎榜 SQL top10",
    }
    p["recent_status"] = {"is_active": True, "last_appearance_period": "2025-04-2026-04"}
    return p


TIER2_ACTIVE_10: list[dict[str, Any]] = []


__all__ = ["TIER2_ACTIVE_10"]
