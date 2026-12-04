"""主线候选 `reject` 理由的板面软核(DEC-237 ① · 2026-09-24用户拍板 b)· 纯函数 · 只标不拒

## 治的病(回执 §2.3 / §7 ④)

09-21 庭以「主营色釉陶瓷 90.56% · 叙事零关联」拒 001216(4 板)、以「H1 −81.75% · 公司自认非理性炒作」拒
603230(3 板);两票随后各两个一字板。DEC-233 说这是博弈市场,赚的是情绪溢价和先手,连板高位不单独构成派发。
质地回答的是「值不值得长期拿」,不是「情绪溢价还能不能续 2~5 天」—— 拿错尺子量,且 09-07 后 reject 桶
t1 +2.66% 高于 conditional_buy 桶(n 小只读方向)。

## 契约

对 `candidate_source='market_mainline'` ∧ `action='reject'` ∧ `cycle_phase != 'distribute'` 的行,`reasons` 里
**至少一条博弈读数或硬事实**(词表 `BOARD_READING_TERMS` / `HARD_FACT_TERMS`);缺 ⇒ **只标不拒**:
`source_chain.board_reading_missing=true` + warning,周会念条数(目标 0)。不做硬闸:关键词闸会误杀真读数,
而它守的是「庭用了哪把尺」这种语义,硬闸假绿比软核更坏(铁律 38⑤ 同理)。
"""

from __future__ import annotations

import re

from src.core.veto_class import REGULATORY_HARD_EVENT_TERMS

#: 博弈读数词表(DEC-233 Q3 派发判据 + 板面结构 + 出口)
BOARD_READING_TERMS: tuple[str, ...] = (
    "断板",
    "溢价",
    "炸板",
    "封单",
    "开板",
    "席位",
    "出口",
    "融资",
    "户数",
    "一字",
    "价位",
    "板位",
    "龙头",
    "T 字",
    "T字",
    "跟风",
    "补涨",
    "家数",
    "第几天",
    "退潮",
    "换手",
    "获利盘",
    # 🔴 2026-10-18(周会 #969):原词表只认固定写法,「跌停板反复开 59 次」「封 5 板」「涨停 8→2→1」「弱手接盘」「距点火 17 日」
    #    都是板面 / 博弈读数却被标缺(全史 39 行 market_mainline reject · 改前标缺 4 条全误报 · 改后 0)
    "跌停",
    "涨停",
    "连板",
    "首板",
    "封板",
    "烂板",
    "板开",
    "掉榜",
    "接盘",
    "点火",
    "主线页",
    "同波",
)
#: 「N 板」(2 板 · 5 板)也是板位读数
_N_BOARD_RE = re.compile(r"\d+\s?板")
#: 硬事实词表(硬红旗 / 发行人澄清 = 哨兵四类白名单第一类)· 🔴 W1a 回修 2(2026-11-23):事件词只取
#: `veto_class.REGULATORY_HARD_EVENT_TERMS`(监管 / 交易所硬事件 · 原平行八词里的六个事件词全在内)—— 不取整张硬事实词表:
#: 那张表里的业务词(订单 / 收购 / 减值 / 略增 …)让「在手订单充足」「计提减值」这类以质地为由的 reject 理由不再被标缺,
#: 而那正是这道软核要抓的病(DEC-237 ①)。本地只留「红旗 / 硬旗」两个**红旗提及**词(不是事件 · 但 reject 理由引硬红旗是合法出处)。
_REDFLAG_MENTION_TERMS: tuple[str, ...] = ("红旗", "硬旗")
HARD_FACT_TERMS: tuple[str, ...] = (*_REDFLAG_MENTION_TERMS, *REGULATORY_HARD_EVENT_TERMS)


def board_reading_missing(
    *, action: str, candidate_source: str | None, cycle_phase: str | None, reasons: list[str] | None
) -> bool:
    """该 reject 行是否**缺**板面读数 / 硬事实(纯函数)· 不适用的行恒 False."""
    if action != "reject" or (candidate_source or "") != "market_mainline":
        return False
    if (cycle_phase or "") == "distribute":
        return False  # 段位本身就是派发判断,不再要求另引板面词
    text = " ".join(str(r) for r in (reasons or []))
    if not text.strip():
        return True
    return not (
        any(t in text for t in (*BOARD_READING_TERMS, *HARD_FACT_TERMS)) or _N_BOARD_RE.search(text)
    )


__all__ = ["BOARD_READING_TERMS", "HARD_FACT_TERMS", "board_reading_missing"]
