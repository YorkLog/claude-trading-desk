"""超一线 7 个 · 完整 12 维画像(决策 9 钦定 · WebSearch 2025-2026 实证)

⚠️ 数据时效:profile 数据严格只取 2025-04 ~ 2026-04(最近 1 年)
⚠️ 维度 11/12(behavior_pattern / risk_warning)留空 · L3 待用户实盘后填

📊 名单与差异(WebSearch 实证 vs 主方案附录 G line 3364-3371):
1. 章建平(章盟主)· ✅ 名字一致 · 资金 ~50 亿 · 主炒 AI 算力 / 机器人(寒武纪 49 亿)
2. 赵老哥(孙卫东)· ⚠️ 主方案括注疑误:赵老哥本名 = 赵强 · 孙卫东 = 古北路(独立游资)
3. 炒股养家(孙国栋)· ⚠️ 主方案括注疑误:炒股养家 ≠ 孙国栋(2 个不同游资)
4. 葛卫东 · ✅ 名字一致 · "十大牛散" · 价值博弈
5. 方新侠(方新村)· ⚠️ 笔误:实际叫方新侠 · 没"方新村"
6. 量化小哥 · ❓ WebSearch 未找到 2025-2026 明确身份 · status='observe' + naming_note
7. 做 T 大佬 · ❓ WebSearch 未找到 2025-2026 明确身份 · status='observe' + naming_note

⚠️ 决策 9 钦定:traders.name = 主方案字面 · profile.real_name = WebSearch 实证
"""

from __future__ import annotations

from typing import Any

from src.db.traders import make_empty_profile_v1

_LAST_WEBSEARCH = "2026-04-27T00:00:00+00:00"


def _profile_zhang_jianping() -> dict[str, Any]:
    """章建平(章盟主)· 主方案 line 3365 · WebSearch 2025-2026"""
    p = make_empty_profile_v1(
        display_name="章建平",
        real_name="章建平",
        data_quality_tag="L2-websearch",
        last_websearch_at=_LAST_WEBSEARCH,
    )
    p["basic_info"] = {
        "name_zh": "章建平",
        "aliases": ["章盟主"],
        "primary_seat": "国泰君安证券上海海阳西路营业部",
    }
    p["track_record"] = {
        "representative_cases": [
            {
                "year": "2025",
                "case": "寒武纪重仓持股 ~600 万股 · 一季报参考市值 ~38 亿",
            },
            {
                "year": "2025",
                "case": "近 50 亿资金重仓 3 家科技股(2025-Q1 已披露十大流通股东)",
            },
        ],
        "strategy_type": "权重大票主升浪 · 巨量重仓",
    }
    p["capital_style"] = {
        "duration": "波段 · 中线",
        "aggressiveness": 9,
        "scale_yi": 50,
    }
    p["sector_preference"] = {"favorite_sectors": ["科技", "AI 算力"], "source": "2025 年报+一季报"}
    p["theme_preference"] = {
        "favorite_themes": ["AI 算力", "人形机器人", "光模块"],
        "source": "2025-2026 龙虎榜",
    }
    p["operation_timing"] = {
        "time_pattern": "盘中买入 · 不集合竞价",
        "source": "WebSearch 多次提及",
    }
    p["position_characteristic"] = {"style": "重仓", "avg_position_size": None}
    p["cohort_seats"] = {
        "frequent_partners": [
            "国泰君安证券上海江苏路营业部",
            "国泰君安证券宁波彩虹北路营业部",
        ]
    }
    p["recent_status"] = {"is_active": True, "last_appearance_period": "2025-04-2026-04"}
    return p


def _profile_zhao_laoge() -> dict[str, Any]:
    """赵老哥(孙卫东)· 主方案 line 3366 · WebSearch 2025-2026"""
    p = make_empty_profile_v1(
        display_name="赵老哥(孙卫东)",
        real_name="赵强",
        data_quality_tag="L2-websearch",
        last_websearch_at=_LAST_WEBSEARCH,
        naming_note=(
            "主方案附录 G 钦定括注'孙卫东' · WebSearch 2025-2026 实证赵老哥本名 = 赵强 · "
            "孙卫东实为独立游资'古北路' · 是 2 个人 ·用户待后续 RFC 修订附录 G"
        ),
    )
    p["basic_info"] = {
        "name_zh": "赵强",
        "aliases": ["赵老哥"],
        "primary_seat": "华泰证券浙江分公司",
    }
    p["track_record"] = {
        "representative_cases": [
            {
                "year": "2025-02",
                "case": "买入润建股份近 7961 万元 · 次日一字板涨停 · 板块龙头",
            },
            {"year": "2025", "case": "龙虎榜买入个股次日上涨概率 100% · 平均涨幅 10%"},
        ],
        "strategy_type": "首板龙头短线 · 板块波段",
    }
    p["capital_style"] = {
        "duration": "短线 · 首板打板",
        "aggressiveness": 10,
        "scale_yi": None,
    }
    p["sector_preference"] = {"favorite_sectors": ["AI", "DeepSeek 概念"], "source": "2025 龙虎榜"}
    p["theme_preference"] = {
        "favorite_themes": ["AI 应用", "DeepSeek", "云计算"],
        "source": "2025 Q1",
    }
    p["operation_timing"] = {"time_pattern": "首板尾盘买", "source": "WebSearch 多次提及"}
    p["position_characteristic"] = {"style": "重仓首板", "avg_position_size": None}
    p["cohort_seats"] = {"frequent_partners": ["古北路席位(中信证券上海分公司)"]}
    p["recent_status"] = {"is_active": True, "last_appearance_period": "2025-04-2026-04"}
    return p


def _profile_chao_gu_yang_jia() -> dict[str, Any]:
    """炒股养家(孙国栋)· 主方案 line 3367 · WebSearch 2025-2026"""
    p = make_empty_profile_v1(
        display_name="炒股养家(孙国栋)",
        real_name="炒股养家(本名未公开 · WebSearch 仅游资 ID)",
        data_quality_tag="L2-websearch",
        last_websearch_at=_LAST_WEBSEARCH,
        naming_note=(
            "主方案附录 G 钦定括注'孙国栋' · WebSearch 2025-2026 实证炒股养家与孙国栋是不同游资 · "
            "孙国栋是宁波涨停三剑客之一(已退役多年)· 炒股养家是独立 ID(华鑫上海红宝石路席位)· "
            "用户待后续 RFC 修订附录 G"
        ),
    )
    p["basic_info"] = {
        "name_zh": "炒股养家(网络 ID)",
        "aliases": [],
        "primary_seat": "华鑫证券上海红宝石路营业部",
    }
    p["track_record"] = {
        "representative_cases": [
            {
                "year": "2025",
                "case": "华鑫上海红宝石路席位龙虎榜净买入次日胜率 70%(短期突出 · 后期回落 50% 以下)",
            },
        ],
        "strategy_type": "超短线 · 一字板 · 趋势中线兼顾",
    }
    p["capital_style"] = {"duration": "超短", "aggressiveness": 9, "scale_yi": None}
    p["sector_preference"] = {"favorite_sectors": ["科技", "热门题材"], "source": "2025 龙虎榜"}
    p["theme_preference"] = {
        "favorite_themes": ["AI 算力", "DeepSeek", "机器人"],
        "source": "2025-2026",
    }
    p["operation_timing"] = {
        "time_pattern": "盘中追涨 + 低吸反抽",
        "source": "养家心法 + WebSearch",
    }
    p["position_characteristic"] = {"style": "分仓滚动", "avg_position_size": None}
    p["cohort_seats"] = {"frequent_partners": []}
    p["recent_status"] = {"is_active": True, "last_appearance_period": "2025-04-2026-04"}
    return p


def _profile_ge_weidong() -> dict[str, Any]:
    """葛卫东 · 主方案 line 3368 · WebSearch 2025-2026"""
    p = make_empty_profile_v1(
        display_name="葛卫东",
        real_name="葛卫东",
        data_quality_tag="L2-websearch",
        last_websearch_at=_LAST_WEBSEARCH,
    )
    p["basic_info"] = {
        "name_zh": "葛卫东",
        "aliases": ["东哥"],
        "primary_seat": "(机构投资者 · 走十大流通股东 · 非游资席位)",
    }
    p["track_record"] = {
        "representative_cases": [
            {"year": "2025-2026", "case": "视觉中国操作 · 跟章盟主 / 交易猿等顶级游资同场博弈"},
        ],
        "strategy_type": "价值博弈 · 长期持有",
    }
    p["capital_style"] = {"duration": "中长线", "aggressiveness": 6, "scale_yi": None}
    p["sector_preference"] = {
        "favorite_sectors": ["科技", "新能源", "高科技"],
        "source": "2025 公开持仓",
    }
    p["theme_preference"] = {"favorite_themes": ["AI", "硬科技"], "source": "2025-2026"}
    p["operation_timing"] = {"time_pattern": "波段建仓 · 不打板", "source": ""}
    p["position_characteristic"] = {"style": "重仓中长线", "avg_position_size": None}
    p["cohort_seats"] = {"frequent_partners": []}
    p["recent_status"] = {"is_active": True, "last_appearance_period": "2025-04-2026-04"}
    return p


def _profile_fang_xinxia() -> dict[str, Any]:
    """方新侠(方新村)· 主方案 line 3369 · WebSearch 2025-2026"""
    p = make_empty_profile_v1(
        display_name="方新侠(方新村)",
        real_name="方新侠",
        data_quality_tag="L2-websearch",
        last_websearch_at=_LAST_WEBSEARCH,
        naming_note=(
            "主方案附录 G 钦定括注'方新村' · WebSearch 2025-2026 实证实际叫方新侠 · "
            "无'方新村'此人 · 笔误 ·用户待后续 RFC 修订附录 G"
        ),
    )
    p["basic_info"] = {
        "name_zh": "方新侠",
        "aliases": [],
        "primary_seat": "(顶级游资 · 多席位)",
    }
    p["track_record"] = {
        "representative_cases": [
            {"year": "2025-09", "case": "多只科技股龙虎榜上榜 · 跟章盟主 / 小鳄鱼同场"},
            {"year": "2024-12", "case": "利欧股份 15 天 10 板 · 高位忙抢筹"},
        ],
        "strategy_type": "大开大合 · 大成交趋势票",
    }
    p["capital_style"] = {"duration": "趋势波段", "aggressiveness": 10, "scale_yi": 30}
    p["sector_preference"] = {
        "favorite_sectors": ["科技", "热门题材"],
        "source": "2025 Q3-2026 Q1",
    }
    p["theme_preference"] = {
        "favorite_themes": ["AI 算力", "机器人", "DeepSeek"],
        "source": "2025-2026",
    }
    p["operation_timing"] = {"time_pattern": "盘中放量买", "source": ""}
    p["position_characteristic"] = {"style": "重仓趋势", "avg_position_size": None}
    p["cohort_seats"] = {"frequent_partners": ["章盟主席位", "小鳄鱼席位"]}
    p["recent_status"] = {"is_active": True, "last_appearance_period": "2025-04-2026-04"}
    return p


def _profile_quant_guy() -> dict[str, Any]:
    """量化小哥 · 主方案 line 3370 · WebSearch 2025-2026 未找到明确身份"""
    p = make_empty_profile_v1(
        display_name="量化小哥",
        real_name="(WebSearch 未找到 2025-2026 明确身份)",
        data_quality_tag="L2-websearch",
        last_websearch_at=_LAST_WEBSEARCH,
        naming_note=(
            "主方案附录 G 钦定 · WebSearch 2025-2026 未找到此人明确身份 / 真名 / 主席位 / 战绩 · "
            "可能是网络昵称 · status='observe' · 等用户实盘后告知真实身份或转 archive"
        ),
    )
    p["basic_info"] = {
        "name_zh": "量化小哥",
        "aliases": [],
        "primary_seat": "(身份不明)",
    }
    p["recent_status"] = {"is_active": False, "last_appearance_period": "WebSearch 未找到"}
    return p


def _profile_t_dalao() -> dict[str, Any]:
    """做 T 大佬 · 主方案 line 3371 · WebSearch 2025-2026 未找到明确身份"""
    p = make_empty_profile_v1(
        display_name="做 T 大佬",
        real_name="(WebSearch 未找到 2025-2026 明确身份)",
        data_quality_tag="L2-websearch",
        last_websearch_at=_LAST_WEBSEARCH,
        naming_note=(
            "主方案附录 G 钦定 · WebSearch 2025-2026 未找到此人明确身份 / 真名 / 主席位 / 战绩 · "
            "可能是网络昵称(类似'T 王')· status='observe' · 等用户实盘后告知或转 archive"
        ),
    )
    p["basic_info"] = {
        "name_zh": "做 T 大佬",
        "aliases": ["T 王"],
        "primary_seat": "(身份不明)",
    }
    p["recent_status"] = {"is_active": False, "last_appearance_period": "WebSearch 未找到"}
    return p


# === 7 超一线完整数据 ===
TOP1_7: list[dict[str, Any]] = [
    {
        "name": "章建平",
        "tier": "top1",
        "status": "active",
        "primary_seat_name": "国泰君安证券上海海阳西路营业部",
        "primary_seat_aliases": ["章盟主席位"],
        "profile": _profile_zhang_jianping(),
    },
    {
        "name": "赵老哥(孙卫东)",
        "tier": "top1",
        "status": "active",
        "primary_seat_name": "华泰证券浙江分公司",
        "primary_seat_aliases": ["赵老哥席位"],
        "profile": _profile_zhao_laoge(),
    },
    {
        "name": "炒股养家(孙国栋)",
        "tier": "top1",
        "status": "active",
        "primary_seat_name": "华鑫证券上海红宝石路营业部",
        "primary_seat_aliases": ["炒股养家席位"],
        "profile": _profile_chao_gu_yang_jia(),
    },
    {
        "name": "葛卫东",
        "tier": "top1",
        "status": "active",
        "primary_seat_name": None,
        "primary_seat_aliases": None,
        "profile": _profile_ge_weidong(),
    },
    {
        "name": "方新侠(方新村)",
        "tier": "top1",
        "status": "active",
        "primary_seat_name": None,
        "primary_seat_aliases": None,
        "profile": _profile_fang_xinxia(),
    },
    {
        "name": "量化小哥",
        "tier": "top1",
        "status": "observe",  # WebSearch 未找到 · status='observe' 不影响 active 主查询
        "primary_seat_name": None,
        "primary_seat_aliases": None,
        "profile": _profile_quant_guy(),
    },
    {
        "name": "做 T 大佬",
        "tier": "top1",
        "status": "observe",  # WebSearch 未找到 · status='observe' 不影响 active 主查询
        "primary_seat_name": None,
        "primary_seat_aliases": None,
        "profile": _profile_t_dalao(),
    },
]

__all__ = ["TOP1_7"]
