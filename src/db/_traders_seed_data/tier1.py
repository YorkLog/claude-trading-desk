"""一线 27 个 · 核心 6 维 + 进阶按需(决策 9 钦定 · WebSearch 2025-2026 实证)

⚠️ 数据时效:profile 数据严格只取 2025-04 ~ 2026-04(最近 1 年)
⚠️ 维度 11/12(behavior_pattern / risk_warning)留空 · L3 待用户实盘后填

📊 名单(主方案附录 G line 3373-3374 · 主方案文本钦定"28" 但列名 17 + 10 候选 = 27 · 文本数差 1):
**主方案钦定 17**:徐晓峰(小鳄鱼)/ 作手新一 / 瑞鹤仙 / 欢乐海岸 / 成都系 / 上塘路 /
                  溧阳路 / 益田路 / 罗湖罗芳路 / 雄岸 / 涨停板敢死队 / 赵建平 /
                  实盘锦鲤 / 北八道 / 玉兰 / 拉萨东环路 / 西藏东方财富
**WebSearch 候选 10**:陈小群 / 呼家楼 / 宁波桑田路 / 西安朱雀大街 / 流沙河 / 交易猿 /
                      余哥 / 上海超短 / 六一中路 / 东方财富拉萨天团

⚠️ 决策 9 处理:
- 北八道 status='observe'(2024 后龙虎榜未见 · 不展开 2018 罚单详情)
- 徐晓峰(小鳄鱼)括注疑误:WebSearch 实证小鳄鱼是 90 后新生代 · 徐晓是宁波敢死队三巨头(老牌)·
  不是同一人 · status='active' 但 naming_note 标差异
"""

from __future__ import annotations

from typing import Any

from src.db.traders import make_empty_profile_v1

_LAST_WEBSEARCH = "2026-04-27T00:00:00+00:00"


def _tier1_profile(
    *,
    display_name: str,
    real_name: str,
    primary_seat: str,
    aliases: list[str] | None = None,
    capital_duration: str = "短线",
    aggressiveness: int = 8,
    favorite_themes: list[str] | None = None,
    favorite_sectors: list[str] | None = None,
    track_record_cases: list[dict[str, str]] | None = None,
    naming_note: str = "",
    is_active: bool = True,
) -> dict[str, Any]:
    """tier1 通用 profile 构造器(核心 6 维 · 简化版)"""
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
        "representative_cases": track_record_cases or [],
        "strategy_type": capital_duration,
    }
    p["capital_style"] = {
        "duration": capital_duration,
        "aggressiveness": aggressiveness,
        "scale_yi": None,
    }
    p["theme_preference"] = {
        "favorite_themes": favorite_themes or [],
        "source": "2025-2026 龙虎榜",
    }
    p["sector_preference"] = {
        "favorite_sectors": favorite_sectors or [],
        "source": "2025-2026 龙虎榜",
    }
    p["recent_status"] = {
        "is_active": is_active,
        "last_appearance_period": "2025-04-2026-04"
        if is_active
        else "WebSearch 未见 2024-2026 活跃",
    }
    return p


# === 主方案钦定 17 ===
_MAIN_PLAN_17: list[dict[str, Any]] = [
    {
        "name": "徐晓峰(小鳄鱼)",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": "中投证券南京太平南路营业部",
        "primary_seat_aliases": ["小鳄鱼席位"],
        "profile": _tier1_profile(
            display_name="徐晓峰(小鳄鱼)",
            real_name="(WebSearch 实证小鳄鱼为 90 后新生代 · 徐晓为宁波敢死队三巨头老牌 · 主方案括注疑似不一致)",
            primary_seat="中投证券南京太平南路 · 南京证券南京大钟亭",
            aliases=["小鳄鱼"],
            capital_duration="超短 · 接力高度板",
            aggressiveness=9,
            favorite_themes=["AI", "机器人", "热门题材"],
            naming_note=(
                "主方案附录 G 钦定括注'徐晓峰(小鳄鱼)' · WebSearch 2025-2026 实证小鳄鱼是 90 后新生代 · "
                "而徐晓(无'峰')是第一代宁波敢死队三巨头 · 可能是 2 个不同人混淆 · "
                "用户待后续 RFC 修订附录 G"
            ),
        ),
    },
    {
        "name": "作手新一",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": "国泰君安证券南京太平南路营业部",
        "primary_seat_aliases": ["作手新一席位"],
        "profile": _tier1_profile(
            display_name="作手新一",
            real_name="作手新一(网络 ID · 本名未公开)",
            primary_seat="国泰君安证券南京太平南路 · 国泰君安证券南京金融城",
            aliases=[],
            capital_duration="超短 · 重仓打板",
            aggressiveness=10,
            favorite_themes=["AI 算力", "机器人", "DeepSeek"],
            track_record_cases=[
                {"year": "2025-2026", "case": "活跃于各大社交论坛 · 顶级游资风范 · 高频龙虎榜"},
            ],
        ),
    },
    {
        "name": "瑞鹤仙",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": None,
        "primary_seat_aliases": None,
        "profile": _tier1_profile(
            display_name="瑞鹤仙",
            real_name="瑞鹤仙(网络 ID · 本名未公开)",
            primary_seat="(新生代游资 · 多席位)",
            capital_duration="超短 · 一字板",
            aggressiveness=9,
            favorite_themes=["热门题材", "一字板"],
        ),
    },
    {
        "name": "欢乐海岸",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": None,
        "primary_seat_aliases": None,
        "profile": _tier1_profile(
            display_name="欢乐海岸",
            real_name="欢乐海岸(网络 ID · 本名未公开)",
            primary_seat="(顶级游资 · 多席位)",
            capital_duration="高度板接力 · 4 板以上龙头",
            aggressiveness=10,
            favorite_themes=["情绪龙头", "高度板"],
            track_record_cases=[
                {"year": "2025-2026", "case": "情绪顶级游资 · 阴线战法 · 4 板以上接力专家"},
            ],
        ),
    },
    {
        "name": "成都系",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": "(成都营业部多席位)",
        "primary_seat_aliases": ["成都系"],
        "profile": _tier1_profile(
            display_name="成都系",
            real_name="(集合代称 · 成都多营业部联手)",
            primary_seat="成都多营业部",
            capital_duration="协同操作",
            aggressiveness=8,
            favorite_themes=["地方题材"],
        ),
    },
    {
        "name": "上塘路",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": "财通证券杭州上塘路营业部",
        "primary_seat_aliases": ["上塘路席位"],
        "profile": _tier1_profile(
            display_name="上塘路",
            real_name="(席位代称 · 多游资共用)",
            primary_seat="财通证券杭州上塘路营业部",
            capital_duration="超短",
            aggressiveness=8,
            favorite_themes=["热门题材"],
            track_record_cases=[
                {"year": "2025", "case": "2024 龙虎榜成交额下降但仍是杭州帮主席位之一"},
            ],
        ),
    },
    {
        "name": "溧阳路",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": "中信证券上海溧阳路营业部",
        "primary_seat_aliases": ["溧阳路席位", "孙煜席位"],
        "profile": _tier1_profile(
            display_name="溧阳路",
            real_name="孙煜(WebSearch 实证关联游资)",
            primary_seat="中信证券上海溧阳路营业部",
            capital_duration="短中期",
            aggressiveness=8,
            favorite_themes=["热门题材"],
            track_record_cases=[
                {"year": "2025", "case": "顶级游资孙煜常用席位 · 短中期胜率未过半"},
            ],
        ),
    },
    {
        "name": "益田路",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": "华泰证券深圳益田路荣超商务中心营业部",
        "primary_seat_aliases": ["益田路席位", "深圳益田路"],
        "profile": _tier1_profile(
            display_name="益田路",
            real_name="(席位代称 · 深圳活跃)",
            primary_seat="华泰证券深圳益田路荣超商务中心营业部",
            capital_duration="超短",
            aggressiveness=9,
            favorite_themes=["热门题材"],
            track_record_cases=[
                {"year": "2025", "case": "2024 全年龙虎榜成交额大幅增长 · 一线活跃席位"},
            ],
        ),
    },
    {
        "name": "罗湖罗芳路",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": "(深圳罗湖罗芳路席位)",
        "primary_seat_aliases": ["罗芳路"],
        "profile": _tier1_profile(
            display_name="罗湖罗芳路",
            real_name="(席位代称)",
            primary_seat="深圳罗湖罗芳路营业部",
            capital_duration="短线",
            aggressiveness=7,
            favorite_themes=["热门题材"],
        ),
    },
    {
        "name": "雄岸",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": "(雄岸席位)",
        "primary_seat_aliases": ["雄岸"],
        "profile": _tier1_profile(
            display_name="雄岸",
            real_name="(席位代称)",
            primary_seat="雄岸席位",
            capital_duration="超短",
            aggressiveness=8,
            favorite_themes=["热门题材"],
        ),
    },
    {
        "name": "涨停板敢死队",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": "(宁波涨停敢死队多席位)",
        "primary_seat_aliases": ["敢死队"],
        "profile": _tier1_profile(
            display_name="涨停板敢死队",
            real_name="(集合代称 · 宁波派系)",
            primary_seat="宁波多营业部",
            capital_duration="超短打板",
            aggressiveness=10,
            favorite_themes=["首板", "高度板"],
            track_record_cases=[
                {"year": "2025-2026", "case": "宁波派系新一代继续活跃打板"},
            ],
        ),
    },
    {
        "name": "赵建平",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": None,
        "primary_seat_aliases": None,
        "profile": _tier1_profile(
            display_name="赵建平",
            real_name="赵建平",
            primary_seat="(知名牛散 · 走十大流通股东)",
            aliases=["十大牛散之一"],
            capital_duration="中长线",
            aggressiveness=6,
            favorite_themes=["科技", "硬科技"],
        ),
    },
    {
        "name": "实盘锦鲤",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": None,
        "primary_seat_aliases": None,
        "profile": _tier1_profile(
            display_name="实盘锦鲤",
            real_name="实盘锦鲤(网络 ID · 本名未公开)",
            primary_seat="(社交媒体活跃游资 · 多席位)",
            capital_duration="短线",
            aggressiveness=8,
            favorite_themes=["热门题材"],
        ),
    },
    {
        "name": "北八道",
        "tier": "tier1",
        "status": "observe",  # 2018 罚单后已不活跃 · WebSearch 2024-2026 未见 · 不展开历史
        "primary_seat_name": None,
        "primary_seat_aliases": None,
        "profile": _tier1_profile(
            display_name="北八道",
            real_name="北八道(集合代称)",
            primary_seat="(已不活跃 · 主方案钦定但保留观察)",
            capital_duration="(历史超短 · 现已不活跃)",
            aggressiveness=0,
            favorite_themes=[],
            naming_note=(
                "主方案附录 G 钦定 · WebSearch 2024-2026 龙虎榜未见此席位活跃 · "
                "status='observe' · 不展开历史(feedback_websearch_recent_data_only) · "
                "用户实盘后决定升 active 或转 archive"
            ),
            is_active=False,
        ),
    },
    {
        "name": "玉兰",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": None,
        "primary_seat_aliases": None,
        "profile": _tier1_profile(
            display_name="玉兰",
            real_name="玉兰(网络 ID)",
            primary_seat="(玉兰席位)",
            capital_duration="短线",
            aggressiveness=7,
            favorite_themes=["热门题材"],
        ),
    },
    {
        "name": "拉萨东环路",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": "东方财富证券拉萨东环路第二营业部",
        "primary_seat_aliases": ["拉萨东环路", "拉萨天团之一"],
        "profile": _tier1_profile(
            display_name="拉萨东环路",
            real_name="(东方财富拉萨天团成员之一)",
            primary_seat="东方财富证券拉萨东环路第二营业部",
            capital_duration="散户集中 · 高频上榜",
            aggressiveness=7,
            favorite_themes=["热门题材"],
            track_record_cases=[
                {"year": "2024", "case": "年内交易额超 700 亿元 · 龙虎榜百强榜第二名"},
            ],
        ),
    },
    {
        "name": "西藏东方财富",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": "(东方财富证券西藏多营业部)",
        "primary_seat_aliases": ["拉萨天团"],
        "profile": _tier1_profile(
            display_name="西藏东方财富",
            real_name="(东方财富拉萨天团合体)",
            primary_seat="东方财富证券西藏多营业部",
            capital_duration="散户集中",
            aggressiveness=7,
            favorite_themes=["热门题材"],
            track_record_cases=[
                {"year": "2024", "case": "拉萨天团包揽龙虎榜百强榜前五"},
            ],
        ),
    },
]


_WEBSEARCH_10: list[dict[str, Any]] = [
    {
        "name": "陈小群",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": "中国银河证券大连黄河路营业部",
        "primary_seat_aliases": ["陈小群席位", "心跳 r"],
        "profile": _tier1_profile(
            display_name="陈小群",
            real_name="陈艳群(WebSearch 实证 · 1995 年生)",
            primary_seat="中国银河证券大连黄河路 · 东亚前海证券苏州绿园路 · 中国银河证券大连金马路",
            aliases=["心跳 r", "90 后新生代"],
            capital_duration="超短",
            aggressiveness=9,
            favorite_themes=["AI 算力", "机器人", "热门题材"],
            track_record_cases=[
                {
                    "year": "2025",
                    "case": "中国银河证券大连黄河路营业部龙虎榜成交额 320+ 亿元 · 净买入次日胜率 ~57%",
                },
            ],
        ),
    },
    {
        "name": "呼家楼",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": "财通证券杭州上塘路营业部",
        "primary_seat_aliases": ["呼家楼席位", "Happy Beans 玩法"],
        "profile": _tier1_profile(
            display_name="呼家楼",
            real_name="呼家楼(网络 ID · 本名未公开)",
            primary_seat="财通证券杭州上塘路 · 财通证券杭州体育场路 · 财通证券嘉兴分公司",
            aliases=["Happy Beans"],
            capital_duration="超短重仓",
            aggressiveness=10,
            favorite_themes=["热门题材", "板块联手"],
            track_record_cases=[
                {"year": "2025-2026", "case": "多席位联手 · 单股下注超 1 亿元 · 板块龙头打法"},
            ],
        ),
    },
    {
        "name": "宁波桑田路",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": "国盛证券宁波桑田路营业部",
        "primary_seat_aliases": ["桑田路", "宁波派系"],
        "profile": _tier1_profile(
            display_name="宁波桑田路",
            real_name="(席位代称 · 宁波多游资共用 · 资金 ~10 亿+)",
            primary_seat="国盛证券宁波桑田路营业部",
            capital_duration="超短接力",
            aggressiveness=9,
            favorite_themes=["热门题材", "连板接力"],
            track_record_cases=[
                {
                    "year": "2024-2025",
                    "case": "2024 年龙虎榜成交额大幅增长 · 一线活跃席位 · 多游资聚集",
                },
            ],
        ),
    },
    {
        "name": "西安朱雀大街",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": "中信证券西安朱雀大街营业部",
        "primary_seat_aliases": ["朱雀大街"],
        "profile": _tier1_profile(
            display_name="西安朱雀大街",
            real_name="(席位代称)",
            primary_seat="中信证券西安朱雀大街营业部",
            capital_duration="短线",
            aggressiveness=8,
            favorite_themes=["热门题材"],
            track_record_cases=[
                {"year": "2024", "case": "2024 全年龙虎榜成交额大幅增长 · 一线活跃新席位"},
            ],
        ),
    },
    {
        "name": "流沙河",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": None,
        "primary_seat_aliases": None,
        "profile": _tier1_profile(
            display_name="流沙河",
            real_name="流沙河(网络 ID)",
            primary_seat="(社交媒体知名游资 · 多席位)",
            capital_duration="短线",
            aggressiveness=8,
            favorite_themes=["热门题材"],
            track_record_cases=[
                {"year": "2025", "case": "公开发表'游资操盘手向量化投降'引市场关注"},
            ],
        ),
    },
    {
        "name": "交易猿",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": None,
        "primary_seat_aliases": None,
        "profile": _tier1_profile(
            display_name="交易猿",
            real_name="交易猿(网络 ID)",
            primary_seat="(顶级游资 · 多席位)",
            capital_duration="超短",
            aggressiveness=9,
            favorite_themes=["AI 算力", "拓维信息", "热门题材"],
            track_record_cases=[
                {
                    "year": "2025",
                    "case": "跟章盟主反复买卖拓维信息 · 视觉中国博弈 · 顶级游资集合",
                },
            ],
        ),
    },
    {
        "name": "余哥",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": None,
        "primary_seat_aliases": None,
        "profile": _tier1_profile(
            display_name="余哥",
            real_name="余哥(网络 ID)",
            primary_seat="(顶级游资 · 多席位)",
            capital_duration="超短",
            aggressiveness=9,
            favorite_themes=["热门题材", "高位股"],
            track_record_cases=[
                {"year": "2024-12", "case": "利欧股份 15 天 10 板高位忙抢筹"},
            ],
        ),
    },
    {
        "name": "上海超短",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": None,
        "primary_seat_aliases": None,
        "profile": _tier1_profile(
            display_name="上海超短",
            real_name="(集合代称 · 上海多游资共用)",
            primary_seat="(上海多营业部)",
            capital_duration="超短",
            aggressiveness=9,
            favorite_themes=["热门题材"],
            track_record_cases=[
                {"year": "2026-04", "case": "跟呼家楼 / 上海溧阳路同场博弈多只个股"},
            ],
        ),
    },
    {
        "name": "六一中路",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": "(六一中路席位)",
        "primary_seat_aliases": ["六一中路"],
        "profile": _tier1_profile(
            display_name="六一中路",
            real_name="(席位代称)",
            primary_seat="六一中路营业部",
            capital_duration="短线",
            aggressiveness=8,
            favorite_themes=["热门题材"],
            track_record_cases=[
                {
                    "year": "2024-2025",
                    "case": "跟陈小群 / 呼家楼高频组合 · 顶级游资席位胜率排名上榜",
                },
            ],
        ),
    },
    {
        "name": "东方财富拉萨天团",
        "tier": "tier1",
        "status": "active",
        "primary_seat_name": "东方财富证券拉萨多营业部合体",
        "primary_seat_aliases": [
            "拉萨天团",
            "拉萨金融城南环路",
            "拉萨东环路第一",
            "拉萨昌都两江大道",
        ],
        "profile": _tier1_profile(
            display_name="东方财富拉萨天团",
            real_name="(东方财富拉萨多营业部合体 · 散户集中代表)",
            primary_seat="东方财富证券拉萨多营业部",
            aliases=["拉萨天团"],
            capital_duration="散户集中 · 高频上榜",
            aggressiveness=7,
            favorite_themes=["热门题材"],
            track_record_cases=[
                {
                    "year": "2024",
                    "case": "拉萨金融城南环路全年龙虎榜成交额 1495.8 亿元 · 第一名 · 包揽前五",
                },
            ],
        ),
    },
]


# === 一线 27 全 ===
TIER1_27: list[dict[str, Any]] = [*_MAIN_PLAN_17, *_WEBSEARCH_10]

__all__ = ["TIER1_27"]
