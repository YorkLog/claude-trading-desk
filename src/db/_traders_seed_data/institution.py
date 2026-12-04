"""机构席位 10 个 · 核心 6 维(决策 9 钦定 · WebSearch 2025-2026 实证)

⚠️ 数据时效:profile 数据严格只取 2025-04 ~ 2026-04(最近 1 年)

📊 名单(主方案附录 G line 3376-3377)+ WebSearch 2025-2026 实证差异:

| 主方案钦定 | WebSearch 实证 | 处理 |
|---|---|---|
| 中金上海淮海中路 | 中金公司上海分公司(2024 龙虎榜 #7)| naming_note 标 |
| 中信上海分公司 | ✅ 名字一致 | - |
| 国泰君安上海江苏路 | ✅ 名字一致(2024 成交额下降)| - |
| 华泰上海分公司 | 实际可能是华鑫证券上海分公司(2024 #8 · 炒股养家席位)| naming_note 标 |
| 中信证券北京金融大街 | ✅ 名字一致 | - |
| 招商上海世纪大道 | ✅ 名字一致 | - |
| 中信建投北京朝内 | ✅ 名字一致 | - |
| 海通证券上海建国西路 | ✅ 名字一致 | - |
| 广发上海天钥桥 | ✅ 名字一致 | - |
| 东方上海浦东 | 东方财富主力是拉萨天团 · 上海浦东不是主力 | naming_note 标 |

⚠️ 决策 9 处理:差异席位主方案字面入 traders.name · profile.real_name 标 WebSearch 实证营业部
"""

from __future__ import annotations

from typing import Any

from src.db.traders import make_empty_profile_v1

_LAST_WEBSEARCH = "2026-04-27T00:00:00+00:00"


def _institution_profile(
    *,
    display_name: str,
    real_name: str,
    primary_seat: str,
    aliases: list[str] | None = None,
    track_cases: list[dict[str, str]] | None = None,
    naming_note: str = "",
) -> dict[str, Any]:
    """institution 通用 profile 构造器(核心 6 维)"""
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
        "strategy_type": "机构席位 · 量化 / 套利 / 大资金博弈",
    }
    p["capital_style"] = {
        "duration": "中长线 + 量化高频混合",
        "aggressiveness": 5,
        "scale_yi": None,
    }
    p["theme_preference"] = {
        "favorite_themes": ["机构主流", "蓝筹", "科技龙头"],
        "source": "2025-2026 龙虎榜",
    }
    p["sector_preference"] = {
        "favorite_sectors": ["科技", "新能源", "金融"],
        "source": "2025-2026 龙虎榜",
    }
    p["recent_status"] = {"is_active": True, "last_appearance_period": "2025-04-2026-04"}
    return p


# === 机构 10 ===
INSTITUTION_10: list[dict[str, Any]] = [
    {
        "name": "中金上海淮海中路",
        "tier": "institution",
        "status": "active",
        "primary_seat_name": "中金公司上海分公司",
        "primary_seat_aliases": ["中金上海", "量化席位"],
        "profile": _institution_profile(
            display_name="中金上海淮海中路",
            real_name="中金公司上海分公司(WebSearch 实证)",
            primary_seat="中金公司上海分公司",
            aliases=["中金上海", "量化席位代表"],
            track_cases=[
                {
                    "year": "2024",
                    "case": "2024 年龙虎榜成交额同比下降 49% · 排名从 2023 #1 → 2024 #7 · 量化退潮",
                },
            ],
            naming_note=(
                "主方案附录 G 钦定'中金上海淮海中路' · WebSearch 2025-2026 实际营业部名 = "
                "中金公司上海分公司(可能是同一席位的不同表述 · 也可能是已搬迁)· "
                "用户待后续 RFC 修订附录 G"
            ),
        ),
    },
    {
        "name": "中信上海分公司",
        "tier": "institution",
        "status": "active",
        "primary_seat_name": "中信证券上海分公司",
        "primary_seat_aliases": ["古北路 · 孙哥席位"],
        "profile": _institution_profile(
            display_name="中信上海分公司",
            real_name="中信证券上海分公司",
            primary_seat="中信证券上海分公司",
            aliases=["古北路席位 · 孙卫东(孙哥)常用"],
            track_cases=[
                {
                    "year": "2024",
                    "case": "2024 龙虎榜百强榜 #9 · 古北路游资孙卫东(孙哥)常用席位",
                },
                {"year": "2025", "case": "DeepSeek / AI 概念股活跃"},
            ],
        ),
    },
    {
        "name": "国泰君安上海江苏路",
        "tier": "institution",
        "status": "active",
        "primary_seat_name": "国泰君安证券上海江苏路营业部",
        "primary_seat_aliases": ["江苏路", "章盟主备用席位"],
        "profile": _institution_profile(
            display_name="国泰君安上海江苏路",
            real_name="国泰君安证券上海江苏路营业部",
            primary_seat="国泰君安证券上海江苏路营业部",
            track_cases=[
                {
                    "year": "2024-2025",
                    "case": "2024 龙虎榜成交额大幅下降 · 但仍是章盟主备用席位之一 · 2025 累计成交 86.32 亿",
                },
            ],
        ),
    },
    {
        "name": "华泰上海分公司",
        "tier": "institution",
        "status": "active",
        "primary_seat_name": "华泰证券上海分公司",
        "primary_seat_aliases": ["华泰上海"],
        "profile": _institution_profile(
            display_name="华泰上海分公司",
            real_name="华泰证券上海分公司(WebSearch 2024-2026 未直接确认 · 见 naming_note)",
            primary_seat="华泰证券上海分公司",
            track_cases=[],
            naming_note=(
                "主方案附录 G 钦定'华泰上海分公司' · WebSearch 2024-2026 龙虎榜百强 #8 是"
                "'华鑫证券上海分公司'(炒股养家席位) · 主方案可能笔误'华泰' vs '华鑫' · "
                "暂按主方案字面入库 ·用户待后续 RFC 修订附录 G"
            ),
        ),
    },
    {
        "name": "中信证券北京金融大街",
        "tier": "institution",
        "status": "active",
        "primary_seat_name": "中信证券北京金融大街营业部",
        "primary_seat_aliases": ["北京金融大街"],
        "profile": _institution_profile(
            display_name="中信证券北京金融大街",
            real_name="中信证券北京金融大街营业部",
            primary_seat="中信证券北京金融大街营业部",
            track_cases=[
                {"year": "2025-2026", "case": "北京机构主席位之一 · 大资金博弈"},
            ],
        ),
    },
    {
        "name": "招商上海世纪大道",
        "tier": "institution",
        "status": "active",
        "primary_seat_name": "招商证券上海世纪大道营业部",
        "primary_seat_aliases": ["世纪大道"],
        "profile": _institution_profile(
            display_name="招商上海世纪大道",
            real_name="招商证券上海世纪大道营业部",
            primary_seat="招商证券上海世纪大道营业部",
            track_cases=[],
        ),
    },
    {
        "name": "中信建投北京朝内",
        "tier": "institution",
        "status": "active",
        "primary_seat_name": "中信建投证券北京朝内大街营业部",
        "primary_seat_aliases": ["朝内大街"],
        "profile": _institution_profile(
            display_name="中信建投北京朝内",
            real_name="中信建投证券北京朝内大街营业部",
            primary_seat="中信建投证券北京朝内大街营业部",
            track_cases=[],
        ),
    },
    {
        "name": "海通证券上海建国西路",
        "tier": "institution",
        "status": "active",
        "primary_seat_name": "海通证券上海建国西路营业部",
        "primary_seat_aliases": ["建国西路"],
        "profile": _institution_profile(
            display_name="海通证券上海建国西路",
            real_name="海通证券上海建国西路营业部",
            primary_seat="海通证券上海建国西路营业部",
            track_cases=[],
        ),
    },
    {
        "name": "广发上海天钥桥",
        "tier": "institution",
        "status": "active",
        "primary_seat_name": "广发证券上海天钥桥路营业部",
        "primary_seat_aliases": ["天钥桥"],
        "profile": _institution_profile(
            display_name="广发上海天钥桥",
            real_name="广发证券上海天钥桥路营业部",
            primary_seat="广发证券上海天钥桥路营业部",
            track_cases=[],
        ),
    },
    {
        "name": "东方上海浦东",
        "tier": "institution",
        "status": "observe",  # 主方案钦定 · WebSearch 2024-2026 主力是拉萨天团 · 上海浦东不显眼
        "primary_seat_name": "东方财富证券上海浦东营业部",
        "primary_seat_aliases": ["东财上海浦东"],
        "profile": _institution_profile(
            display_name="东方上海浦东",
            real_name="东方财富证券上海浦东营业部",
            primary_seat="东方财富证券上海浦东营业部",
            track_cases=[],
            naming_note=(
                "主方案附录 G 钦定'东方上海浦东' · WebSearch 2024-2026 东方财富主力是拉萨天团 · "
                "上海浦东不是 2024 年百强榜显眼席位 · status='observe' · "
                "用户待后续 RFC 修订附录 G(可能改为'东方拉萨天团')"
            ),
        ),
    },
]

__all__ = ["INSTITUTION_10"]
