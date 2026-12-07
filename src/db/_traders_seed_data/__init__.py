"""55 画像 seed 数据(B-3 第 2 批 · 决策 9 钦定 · 主方案附录 G + WebSearch 2025-2026 实证)

⚠️ 数据时效(feedback_websearch_recent_data_only · 跨项目铁律):
- profile 9 维实证数据严格只取 2025-04 ~ 2026-04(最近 1 年)
- 章建平 1996/2007/2006 等 15+ 年前历史不入 · 北八道 2018 罚单不展开

⚠️ 决策 9 钦定(2026-04-27)· 主方案附录 G 5 处名字括注疑误 + 2 网络昵称身份不明
处理方式:
- name = 主方案附录 G 字面(如 "赵老哥(孙卫东)")
- profile.real_name = WebSearch 实证(如 "赵强")
- profile.meta.naming_note = 诚实标差异
- 不活跃 / 身份不明 status='observe' · get_top_tier_list 主查询过滤掉

📋 总数(主方案附录 G):
- 7 超一线(top1)· 完整 12 维画像(WebSearch L2 + 维度 11/12 L3 待用户)
- 27 一线(tier1)· 17 主方案钦定 + 10 WebSearch 候选 · 核心 6 维 + 进阶按需
- 10 机构(institution)· 核心 6 维为主
- 10 二线池(tier2_active)· 留 sub-batch 3(Action 表 backfill 后 SQL 自动生成)

📊 主方案 28 vs 实际 27 一线:
- 主方案 line 3373-3374 钦定"28" 但列出名单 17 + 10 = 27 · 文本数差 1
- 标 L-B3-04(待用户 RFC 修订附录 G · 暂按 27 实施)

总入库 = 7 + 27 + 10 = 44 个(二线池 10 留 sub-batch 3)
"""

from __future__ import annotations

from typing import Any

from src.db._traders_seed_data.institution import INSTITUTION_10
from src.db._traders_seed_data.tier1 import TIER1_27
from src.db._traders_seed_data.top1 import TOP1_7

# 全部 44 个(二线池留 sub-batch 3)
ALL_TRADERS_44: list[dict[str, Any]] = [*TOP1_7, *TIER1_27, *INSTITUTION_10]


def get_all_seed_traders() -> list[dict[str, Any]]:
    """seed 脚本主入口 · 返回 44 trader 完整 seed 数据

    每条:
    - name: 主方案附录 G 字面(traders.name 同步)· UNIQUE
    - tier: top1 / tier1 / institution
    - status: active / observe(身份不明 / 不活跃)
    - primary_seat_name: 主席位名(可空)
    - primary_seat_aliases: 别名 list(可空)
    - profile: 12 维 + meta + display_name + real_name(make_empty_profile_v1 兜底)
    """
    return list(ALL_TRADERS_44)


__all__ = ["ALL_TRADERS_44", "INSTITUTION_10", "TIER1_27", "TOP1_7", "get_all_seed_traders"]
