"""环节双轴生命周期 + 链内迁移(DEC-289 W5 · 2026-10-16)· **纯函数**,取数 / 落库 / 渲染在 `fetch/segment_lifecycle_job.py`.

## 它治什么(设计稿 `DESIGN-2026-10-16-phase-unit-multi-membership.md` §2 ③ · §11 · §12.1 · §12.2)

段位判在「链」,资金按「环节」轮动 ⇒ 链内环节一涨一跌时整条链只能判 unknown,把**最有信息量的轮动信号**
(钱在链内往哪迁)压成了「看不清」。用户 10-16 11:1x 拍板第 1 条:链一级不再判主力周期段,改答
**主导环节 + 双轴生命周期 + 钱往哪迁**。本模块是那张表的机器版(S1 只印读数 · 不改任何闸)。

## 两根轴(§12.1 ③:只看涨停会把「海风 95% 普涨 0 涨停」判成沉寂)

- **情绪轴**(涨停 / 连板 / 炸板 / 跌停 · `limit_list_daily`)闭集 = `EMOTION_STATES`(与市场情绪五相同词 + `quiet`)。
  环节大小从 1 只到 600 只 ⇒ 家数不能用绝对线:用**涨停密度对全市场同窗密度的倍数**(`lift`)+ 家数下限,
  小环节一只两板就算热、大概念一天一只涨停不算热。
- **趋势轴**(宽度 · 站上 MA20 占比 · 20 日新高 / 新低占比 · 20 日资金相对强度)闭集 = `TREND_STATES`。
  四票制:上行 / 下行各需 ≥`TREND_VOTES_MIN` 票(缺资金时可用票 3 张 ⇒ 门槛降 1),依据逐票印出。
- **时间尺度 5 ~ 20 日**(情绪 5 日窗 + 前 5 日对照 · 趋势 5 日动量 + 20 日位置);**当日涨跌另列**(`today_pct` /
  `today_breadth`),不进判据 —— 10-16 海风那种一日普涨不改趋势态,只印在旁边。
- **翻转需约定读数连续 `FLIP_CONFIRM_DAYS`=2 日**:原始态第一天不等于确认态 ⇒ 写 `state_pending`;第二天仍不等于 ⇒ 改成当天原始态
  (旧态连续 2 日不成立才算翻转 · 理由见 `confirm_states`)。
  🔑 状态链不读昨天的表行:每次按同一份数据把近 `STATE_LOOKBACK_TD` 个交易日的原始态重算一遍再走状态机 ⇒
  首夜无需前一日行、重跑同一天结果相同(幂等),昨天的 job 失败也不会让今天冷启动。

## 显示态(`DISPLAY_STATES` · 趋势三态 × 情绪六态 = 18 格闭集)

「机构慢牛」= 上行 ∧ 情绪安静 ·「沉寂」= 横盘 ∧ 情绪安静(两轴皆无)·「阴跌」= 下行 ∧ 情绪安静 ……
显示态只用**已确认**的两轴;待确认的翻转在渲染行里另印「待确认 → X」。

## 链内迁移

同方向内按**成员 5 日涨幅中位**排名(`rank_5d`)对**前一个 5 日窗**(t−10 → t−5)排名(`rank_5d_prev`)。
🔴 **为什么按涨幅不按资金**:① 环节大小差两个数量级(钻针 1 只 vs PCB 概念 240 只),资金绝对额排名永远是大概念在两头;
② 个股资金流是**模型类**数据(`data_dictionary`:按单子大小分档,不是账户身份),涨幅是事实;
③ 「钱从 X 迁 Y」在盘面上的可观测后果就是相对强弱换位。资金相对强度(环节 vs 全市场主力净额 / 成交额)作同向 / 背离的确认印在句尾。
`rank_5d_prev` 当天用同一份数据算前一窗,不读昨天的行(同上 · 幂等)。

## 🔴 红线 8 / S1

只算读数:不产判断、不进任何闸、不推卡;不判票级主力周期段(票级四格与窄派发判据不动 · DEC-274 D / DEC-283 R3)。

## 判据五件

每个阈值是本模块常量 + `scripts/seed_constant_registry.py` 一行(初值来源全是**逻辑推导**,写在常量注释与种子 owner_ref;
修正触发 = 周会念「显示态分布 + 下一 5 日环节涨幅分层」)。改参走 `scripts/register_constant_change.py`(铁律 50)。

## 本判据无法区分的情况(铁律 42.2 · 如实写)

- 成员名单是**今天**的方向图(回放与状态链回看都用今天的名单)· 同花顺概念成分无时点版本 ⇒ 回补历史有幸存者偏差。
- 大概念(数百只)里的少数纯标的被稀释:宽度 / MA20 读的是整个概念,不是研究面那几只。
- 一个原始态在两个值之间逐日交替(上 / 平 / 上 / 平)时,确认态停在回看窗起点的值 —— 状态机设计如此(防抖),不是缺陷。
- 资金相对强度是模型量:符号能读,量级别过度解读。
"""

from __future__ import annotations

import re
import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

# ════════════════════════════════════════════════════════════════
# 闭集(🔴 与迁移 0308 `SEGMENT_EMOTION_STATES` / `SEGMENT_TREND_STATES` 同词 · 守卫测试钉)
# ════════════════════════════════════════════════════════════════

#: 情绪轴(市场情绪五相同词 + `quiet` = 没有超出大盘的涨停热度、也没有跌停主导)
EMOTION_STATES: tuple[str, ...] = ("quiet", "ice", "repair", "ferment", "climax", "ebb")
#: 趋势轴
TREND_STATES: tuple[str, ...] = ("up", "flat", "down")

EMOTION_CN: dict[str, str] = {
    "quiet": "安静",
    "ice": "冰点",
    "repair": "修复",
    "ferment": "发酵",
    "climax": "高潮",
    "ebb": "退潮",
}
TREND_CN: dict[str, str] = {"up": "上行", "flat": "横盘", "down": "下行"}

#: 显示态闭集 · (趋势, 情绪) → 人话标签(18 格 · 守卫测试钉「全覆盖 · 不重名」)
DISPLAY_STATES: dict[tuple[str, str], str] = {
    ("up", "quiet"): "机构慢牛",
    ("up", "repair"): "上行修复",
    ("up", "ferment"): "主升发酵",
    ("up", "climax"): "加速高潮",
    ("up", "ebb"): "高位分歧",
    ("up", "ice"): "上行分化",
    ("flat", "quiet"): "沉寂",
    ("flat", "repair"): "情绪修复",
    ("flat", "ferment"): "横盘发酵",
    ("flat", "climax"): "龙头独舞",
    ("flat", "ebb"): "退潮整理",
    ("flat", "ice"): "冰点",
    ("down", "quiet"): "阴跌",
    ("down", "repair"): "超跌反抽",
    ("down", "ferment"): "逆势发酵",
    ("down", "climax"): "逆势龙头",
    ("down", "ebb"): "退潮下跌",
    ("down", "ice"): "冰点杀跌",
}
#: (横盘, 安静) 但有动静时的显示态 ——「沉寂」只给真没动静的环节(§12.1:只看涨停会把「海风 95% 普涨 0 涨停」判成沉寂)
CHOP_LABEL = "震荡"
#: 显示态全集(18 格 + 震荡)· 守卫测试钉
DISPLAY_LABELS: tuple[str, ...] = (*DISPLAY_STATES.values(), CHOP_LABEL)
#: 「沉寂」要求成员 5 日涨幅中位绝对值 < 此(%)· 逻辑:A 股单日正常波动约 1.5%,5 日 3% 以内算没走出方向也没大动静
QUIET_MOVE_MAX_PCT = 3.0
#: 「沉寂」还要求当日涨幅中位绝对值 < 此(%)· 逻辑:成员中位一天动 1.5% ≈ 一次面上的普涨 / 普跌(10-16 海风中位 +1.9%)
QUIET_TODAY_MAX_PCT = 1.5


def _f(v: Any) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def display_state(trend: str, emotion: str, pct_5d: Any = None, today_pct: Any = None) -> str:
    """确认态两轴 → 显示态(纯函数)· (横盘, 安静) 且 5 日或当日有动静 ⇒「震荡」而不是「沉寂」."""
    label = DISPLAY_STATES[(trend, emotion)]
    if (trend, emotion) == ("flat", "quiet"):
        p5, p0 = _f(pct_5d), _f(today_pct)
        if (p5 is not None and abs(p5) >= QUIET_MOVE_MAX_PCT) or (
            p0 is not None and abs(p0) >= QUIET_TODAY_MAX_PCT
        ):
            return CHOP_LABEL
    return label


# ════════════════════════════════════════════════════════════════
# 🔴 DEC-292 · 交易分组(主驱动板块)上的「弱」· 持仓法庭必办项与推翻协议留痕读它
# ════════════════════════════════════════════════════════════════

#: 板块「弱」= 已确认态里 趋势下行 ∨ 情绪退潮 ∨ 显示态「沉寂」(判据五件 · 种子 `segment_lifecycle.BOARD_WEAK_RULE`)
#:   ① 定义:持仓法庭必办项 `driver_weak_break` 与推翻协议留痕读的「板块在下跌 / 退潮 / 沉寂」
#:   ② 口径:只看**确认态**(待确认的翻转不算)· 显示态「震荡」不算沉寂(横盘安静但 5 日或当日有动静)
#:   ③ 初值来源:设计稿 §11「下跌 = 生命周期 ebb · 补 quiet 沉寂」译到两轴(W5 拆两轴后:下跌 = 趋势下行 ·
#:      退潮 = 情绪 ebb · 沉寂 = 横盘 ∧ 安静 ∧ 无动静)—— 逻辑推导,不是回测
#:   ④ 修正触发:周会念「必办项触发后 5 / 20 日走势 vs 同期未触发持仓」连续 4 周无差 ⇒ 复审口径
WEAK_TRENDS: frozenset[str] = frozenset({"down"})
WEAK_EMOTIONS: frozenset[str] = frozenset({"ebb"})
WEAK_DISPLAYS: frozenset[str] = frozenset({"沉寂"})
#: 上面三集合的人话(种子 `segment_lifecycle.BOARD_WEAK_RULE` 的值 · 守卫测试钉相等 · 改集合必须同改这一句)
BOARD_WEAK_RULE = "趋势 down ∨ 情绪 ebb ∨ 显示态 沉寂"


def board_weak(trend: str | None, emotion: str | None, display: str | None) -> bool:
    """确认态两轴 + 显示态 → 是否「弱」(纯函数 · DEC-292 单一真相 · 读不到 ⇒ False 不猜)."""
    return (trend in WEAK_TRENDS) or (emotion in WEAK_EMOTIONS) or (display in WEAK_DISPLAYS)


def board_state_phrase(row: Mapping[str, Any] | None) -> str:
    """一个板块的状态人话(纯函数)· 例「板块态 阴跌(下行·安静)⚠弱」「板块态 主升发酵(上行·发酵 · 待确认→高潮?)」.

    `row` = `driver_board_lifecycle_daily` 一行(或同形 dict)· 缺 ⇒「板块态没读成」(不等于「不弱」)。
    宽概念加「宽概念·只当背景」;行日 ≠ 读者要的日子由调用方标。
    """
    if not row or not row.get("display_state"):
        return "板块态没读成(无行)"
    t, e = str(row.get("trend_state") or ""), str(row.get("emotion_state") or "")
    pend: list[str] = []
    for p in str(row.get("state_pending") or "").split(","):
        ax, _, st = p.partition(":")
        if ax == "emotion" and st:
            pend.append(f"情绪→{EMOTION_CN.get(st, st)}?")
        elif ax == "trend" and st:
            pend.append(f"趋势→{TREND_CN.get(st, st)}?")
    core = f"{TREND_CN.get(t, t)}·{EMOTION_CN.get(e, e)}" + (
        f" · 待确认 {' '.join(pend)}" if pend else ""
    )
    weak = row.get("weak")
    if weak is None:
        weak = board_weak(t, e, str(row.get("display_state")))
    tags = ("⚠弱" if weak else "") + (" · 宽概念·只当背景" if row.get("wide") else "")
    return f"板块态 {row.get('display_state')}({core}){tags}"


# ════════════════════════════════════════════════════════════════
# 宇宙 · 时间尺度
# ════════════════════════════════════════════════════════════════

#: 算哪些方向(parked 也算:W16 「parked 当晚可复位」要有读数可看)
DIRECTION_STATUSES: tuple[str, ...] = ("active", "parked")
#: 情绪窗(交易日)· 前一窗等长(t−9 … t−5)作「热度涨还是退」的对照 · 设计稿 §12.1「时间尺度 5 ~ 20 日」的短端
EMO_WINDOW_TD = 5
#: 趋势动量窗(宽度 / 中位涨幅 / 新高新低「近 N 日内出现过」)· 同上短端
MOMENTUM_WINDOW_TD = 5
#: 趋势位置窗(MA20 · 20 日新高新低 · 20 日资金)· 同上长端
TREND_WINDOW_TD = 20
#: 20 窗内至少几根有效收盘才算 MA20 / 新高新低(停牌多的票不进分母 · 逻辑:¾ 窗)
MIN_BARS_IN_WINDOW = 15
FLIP_CONFIRM_DAYS = 2
#: 状态链回看(交易日)· 每次重算这么多天的原始态再走状态机 ⇒ 不依赖昨日行 · 逻辑:≥ 2 × 情绪窗,足够让两日确认收敛
STATE_LOOKBACK_TD = 10
#: 成员少于此 ⇒ 渲染标「小样本」(设计稿 §8 · §11 风险段「小 n 标出」)
SMALL_N = 5

# ════════════════════════════════════════════════════════════════
# 情绪轴判据(优先级 = 退潮 > 高潮 > 冰点 > 发酵 > 修复 > 安静 · 见 `judge_emotion`)
# ════════════════════════════════════════════════════════════════

#: 「有热度」的涨停家数下限(5 日窗事件数)· 逻辑:1 次可能是孤立首板,≥2 次才是这一环有人在做
EMO_UP_MIN = 2
#: 「有热度」的涨停密度倍数下限(环节 5 日涨停密度 ÷ 全市场同窗密度)· 逻辑:比大盘高一半才算这一环比市场热
EMO_LIFT_MIN = 1.5
#: 「修复」的密度倍数下限 · 逻辑:至少不低于大盘平均(=1)才算情绪在修复;低于大盘的零星涨停 = 安静
EMO_REPAIR_LIFT = 1.0
#: 「高潮」的连板高度(5 日窗内最高连板)· 与 `market_mainline_daily.PHASE_CLIMAX_MIN_BOARD`=4 同值(簇级高潮线)
EMO_CLIMAX_BOARD = 4
#: 「高潮」的密度倍数(无 4 板时的另一条路)· 逻辑:比大盘热 6 倍 ≈ 大盘一日涨停 1% 时环节一日 6% 涨停
EMO_CLIMAX_LIFT = 6.0
#: 密度那条路还要 5 日涨停 ≥ 此 · 逻辑:小环节一个涨停密度就是大盘的 20 倍,不设家数下限 = 3 只票里一只两连板就叫高潮
#: (单测「小环节一只两板」当场抓到);5 = 平均每天一个
EMO_CLIMAX_UP_MIN = 5
#: 「退潮」= 前一窗有热度 ∧ 本窗涨停 ≤ 前窗 × 此 · 逻辑:腰斩(与 `market_mainline_daily` 「本波家数腰斩」同义)
EMO_EBB_RATIO = 0.5
#: 🔴 DEC-312(2026-10-28 · 铁律 51 · 设计稿 §9 #15):「腰斩」那一路要前一窗涨停 ≥ 此 —— 前窗 2 次 → 本窗 1 次是一只票的事,不是这一环在退潮
#:    (09-20 ~ 10-28 环节 ebb 124 次里 56 次前窗 ≤4 · 前窗 =2 的 24 次是最大一档)· 与 `EMO_CLIMAX_UP_MIN`(平均每天一个)同值
EMO_EBB_MIN_PREV = 5
#: 「退潮」另一路:本窗有热度但炸板率 ≥ 此且家数不增 · 逻辑:与市场五相高潮分歧线 0.35~0.40 同档取上沿
EMO_BLOW_RATE = 0.4
#: 炸板率分母下限(涨停 + 炸板事件数)· 逻辑:分母 <3 时一次炸板就是 33%~100%,读数无意义
EMO_BLOW_MIN_DENOM = 3

# ════════════════════════════════════════════════════════════════
# 趋势轴判据(四票:宽度 · MA20 · 20 日新高 / 新低 · 20 日资金相对强度)
# ════════════════════════════════════════════════════════════════

#: 上行票:5 日上涨宽度 ≥ 此;下行票:≤ 1 − 此 · 逻辑:六成成员同向才算「面」的方向,不是个别票
TREND_BREADTH_UP = 0.6
#: 上行票:站上 MA20 占比 ≥ 此;下行票:≤ 1 − 此 · 逻辑同上
TREND_MA20_UP = 0.6
#: 新高票:**今日**收在 20 日收盘新高的成员占比 ≥ 此 且 > 新低占比(下行镜像)· 逻辑:六分之一成员同日创新高 = 面在走强
#: (🔴 不用「近 5 日出过新高」:10-15 回放 海风「风电主轴承」10-09 冲高后五日 −18%,「近 5 日新高 25%」仍投上行票 = 过期读数)
TREND_EXTREME20_MIN = 0.15
#: 资金票:环节 20 日主力净额强度(净额 ÷ 成交额)减全市场同窗强度的差(百分点)超过 ±此 · 逻辑:全市场主力净额
#: 多数日为负(10-15 现查 −3.3%),绝对符号会把所有环节判成「钱出」⇒ 只看相对大盘,±0.5pp 死区防噪声
TREND_FLOW_REL_PP = 0.5
#: 资金读数覆盖下限(有资金流的成员 ÷ 有行情的成员)· 逻辑:不到一半就不投资金票(缺位不当 0)
FLOW_MIN_COVERAGE = 0.5
#: 判上行 / 下行要的票数(四票齐时)· 缺资金票时门槛 −1 · 逻辑:四票过三 = 多数且不是单维
TREND_VOTES_MIN = 3

# ════════════════════════════════════════════════════════════════
# 链内迁移
# ════════════════════════════════════════════════════════════════

#: 新旧领涨环节 5 日涨幅差 < 此(百分点)⇒ 不叫迁移(差距在噪声里)· 逻辑:A 股单票 5 日涨幅标准差约 6~8pp,
#: 环节中位的噪声约其 1/3 ⇒ 2pp 起算
MIGRATION_MIN_GAP_PP = 2.0

#: 「自建成分」类声明在 `parallel_sectors[].concept_code_basis` 里的关键词(无码环节的研究面成员声明)
DECLARED_KEYWORDS: tuple[str, ...] = ("自建成分", "载体", "成员")
#: 声明段在这些字符处截断(其后是说明 / 排除名单)· 半角与全角分号 / 括号 / 逗号 · 句号 · ⇒ · 间隔点 · 竖线
_DECL_STOP_RE = re.compile("[;；。()（）⇒·,，|]")
_CODE_RE = re.compile(r"(?<![\d._])(\d{6})(?![\d._])")
_A_SHARE_HEAD = ("0", "3", "6", "4", "8", "9")


# ════════════════════════════════════════════════════════════════
# 环节解析(方向图 → 环节 + 成员)
# ════════════════════════════════════════════════════════════════


@dataclass(frozen=True)
class Segment:
    """一个方向内的一个环节(`parallel_sectors` 一项)+ 解析好的成员."""

    direction_key: str
    direction_name: str
    segment_key: str
    segment_name: str
    concept_code: str | None
    radar_only: bool
    synthetic: bool
    members: frozenset[str]
    member_sources: dict[str, int] = field(default_factory=dict)
    #: 研究面成员(key_stocks ∪ 显式 members ∪ 链图小节 ∪ 自建成分声明)· 概念环节另印这一子集的读数
    #: (10-15 回放:「PCB概念」240 只 5 日 −9.1%,研究面 5 只 PCB 板厂 +2.4% —— 大概念会稀释研究点名的票)
    research_members: frozenset[str] = frozenset()


def norm_name(s: str) -> str:
    """环节名归一(去括注 · 去空白与分隔符 · 小写)· 只用于链图小节标题 ↔ 环节名的**精确**对上."""
    t = re.sub("[(\uff08][^)\uff09]*[)\uff09]", "", s or "")
    t = re.sub("[\\s/\u00b7\u30fb\u3001\\-_|,\uff0c:\uff1a]", "", t)
    return t.lower()


def parse_declared_codes(basis: Any) -> set[str]:
    """`concept_code_basis` 里「自建成分 / 载体 / 成员」之后到第一个截断符之前的 6 位码(纯函数).

    例:「自建成分 XXXXXX/XXXXXX/XXXXXX;XXXXXX/XXXXXX 归 … 不收」⇒ 前三只(分号后是排除名单);
    「成员 XXXXXX 深科技 · 存储半导体 …」⇒ XXXXXX;「884211.TI」这种板块码不收(后接 `.`)。
    """
    if not isinstance(basis, str) or not basis:
        return set()
    out: set[str] = set()
    for kw in DECLARED_KEYWORDS:
        start = 0
        while True:
            k = basis.find(kw, start)
            if k < 0:
                break
            tail = basis[k + len(kw) :]
            m = _DECL_STOP_RE.search(tail)
            seg = tail[: m.start()] if m else tail
            out.update(c for c in _CODE_RE.findall(seg) if c[0] in _A_SHARE_HEAD)
            start = k + len(kw)
    return out


def _key_stock_codes(key_stocks: Any, sector: str) -> set[str]:
    out: set[str] = set()
    if not isinstance(key_stocks, list):
        return out
    for it in key_stocks:
        if (
            isinstance(it, dict)
            and it.get("code")
            and str(it.get("sector") or "").strip() == sector
        ):
            out.add(str(it["code"]))
    return out


def resolve_segments(
    directions: Sequence[Mapping[str, Any]],
    concept_members: Mapping[str, set[str]],
    chain_members: Mapping[str, Mapping[str, set[str]]] | None = None,
    valid_codes: set[str] | None = None,
) -> tuple[list[Segment], list[dict[str, Any]]]:
    """方向图 → 环节列表(纯函数)· 返 (segments, skipped).

    成员来源(每只票可来自多处 · `member_sources` 记各处只数):
    - `concept`:有 `concept_code` 且**非 radar_only** ⇒ `ths_concept_member` 成分(radar_only 的映射只喂雷达,成员不计 · `#519`)
    - `key_stocks`:方向 `key_stocks` 里 `sector` = 本环节名的票
    - `explicit`:`parallel_sectors[].members`(研究层显式写的成员表 · 前向兼容接缝 · 现无此键)
    - `chain`:链图成员锚节里小节标题归一后**精确等于**环节名的那一节的码(`chain_members` 由取数层解析)
    - `declared`:无码 / radar_only 环节的 `concept_code_basis` 里「自建成分 / 载体 / 成员」声明
    `synthetic` = 没用到概念成分(全靠研究面合成)。成员 0 ⇒ 不出行,进 `skipped`(如实说为什么)。
    """
    segs: list[Segment] = []
    skipped: list[dict[str, Any]] = []
    for d in directions:
        dkey = str(d.get("direction_key") or "")
        dname = str(d.get("direction_name") or dkey)
        pss = d.get("parallel_sectors")
        if not dkey or not isinstance(pss, list):
            continue
        seen: set[str] = set()
        chain_by_name = (chain_members or {}).get(dkey) or {}
        for ps in pss:
            if not isinstance(ps, dict):
                continue
            name = str(ps.get("sector") or "").strip()
            if not name or name in seen:
                continue
            seen.add(name)
            code = str(ps.get("concept_code") or "").strip() or None
            radar_only = ps.get("radar_only") is True
            src: dict[str, set[str]] = {}
            if code and not radar_only and concept_members.get(code):
                src["concept"] = set(concept_members[code])
            ks = _key_stock_codes(d.get("key_stocks"), name)
            if ks:
                src["key_stocks"] = ks
            explicit = ps.get("members")
            if isinstance(explicit, list):
                ex = {str(c) for c in explicit if isinstance(c, str | int) and len(str(c)) == 6}
                if ex:
                    src["explicit"] = ex
            ch = chain_by_name.get(norm_name(name))
            if ch:
                src["chain"] = set(ch)
            if not code or radar_only:
                dc = parse_declared_codes(ps.get("concept_code_basis"))
                if dc:
                    src["declared"] = dc
            if valid_codes is not None:
                src = {k: v & valid_codes for k, v in src.items()}
                src = {k: v for k, v in src.items() if v}
            members = frozenset().union(*src.values()) if src else frozenset()
            if not members:
                skipped.append(
                    {
                        "direction_key": dkey,
                        "segment_name": name,
                        "concept_code": code,
                        "radar_only": radar_only,
                        "reason": (
                            "radar_only 映射不计成员且无研究面成员"
                            if radar_only
                            else (
                                "概念码无成分且无研究面成员"
                                if code
                                else "无码且无研究面成员(key_stocks / 链图 / 自建成分均空)"
                            )
                        ),
                    }
                )
                continue
            segs.append(
                Segment(
                    direction_key=dkey,
                    direction_name=dname,
                    segment_key=name,
                    segment_name=name,
                    concept_code=code,
                    radar_only=radar_only,
                    synthetic="concept" not in src,
                    members=members,
                    member_sources={k: len(v) for k, v in sorted(src.items())},
                    research_members=frozenset().union(
                        *(v for k, v in src.items() if k != "concept")
                    ),
                )
            )
    return segs, skipped


# ════════════════════════════════════════════════════════════════
# 面板数据(取数层装好 · 本模块只读)
# ════════════════════════════════════════════════════════════════


@dataclass
class Panel:
    """对齐到同一组交易日(升序)的面板 · 缺 = None(停牌 / 未上市 / 未落库)."""

    days: list[date]
    #: 复权收盘(close × adj_factor · 后复权;比值 / 均线 / 新高只看相对,与前复权等价)
    px: dict[str, list[float | None]]
    #: 成交额(元)
    amount: dict[str, list[float | None]] = field(default_factory=dict)
    #: 主力净额(元 · 超大 + 大 · `src.core.capital_flow.MAIN_NET_INFLOW_SQL`)
    flow: dict[str, list[float | None]] = field(default_factory=dict)
    #: 该行是否东财补位(DEC-254)
    flow_dc: dict[str, list[bool]] = field(default_factory=dict)
    #: 涨跌停池 · code → {日序号: (状态 U / D / Z, 连板数)}
    limits: dict[str, dict[int, tuple[str, int | None]]] = field(default_factory=dict)
    #: 全市场逐日:涨停 / 跌停 / 炸板事件数 · 有行情只数 · 主力净额和 · 有资金流的票的成交额和
    mkt_up: list[int] = field(default_factory=list)
    mkt_down: list[int] = field(default_factory=list)
    mkt_blow: list[int] = field(default_factory=list)
    mkt_n: list[int] = field(default_factory=list)
    mkt_flow: list[float | None] = field(default_factory=list)
    mkt_flow_amount: list[float | None] = field(default_factory=list)
    #: 板块指数日涨跌幅(%)· ts_code → 逐日(只有 .TI 指数有)
    index_pct: dict[str, list[float | None]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._feat: dict[str, dict[str, list[Any]]] = {}

    @property
    def n_days(self) -> int:
        return len(self.days)

    def limit_day_present(self, i: int) -> bool:
        """当日涨跌停池有没有落库(全市场 U / D / Z 都 0 ⇒ 视为没落 · 不是「没人涨停」)."""
        if i < 0 or i >= len(self.mkt_up):
            return False
        return (self.mkt_up[i] + self.mkt_down[i] + self.mkt_blow[i]) > 0

    def features(self, code: str) -> dict[str, list[Any]]:
        """每只票逐日派生量(缓存):ret1 / ret5 / ret20 · above_ma20 · high20 / low20(收盘口径)."""
        f = self._feat.get(code)
        if f is not None:
            return f
        c = self.px.get(code) or [None] * self.n_days
        n = len(c)
        ret1: list[float | None] = [None] * n
        ret5: list[float | None] = [None] * n
        ret20: list[float | None] = [None] * n
        above: list[bool | None] = [None] * n
        high: list[bool | None] = [None] * n
        low: list[bool | None] = [None] * n
        for i in range(n):
            ci = c[i]
            if ci is None or ci <= 0:
                continue
            for lag, arr in ((1, ret1), (MOMENTUM_WINDOW_TD, ret5), (TREND_WINDOW_TD, ret20)):
                j = i - lag
                if j >= 0:
                    cj = c[j]
                    if cj is not None and cj > 0:
                        arr[i] = ci / cj - 1.0
            if i >= TREND_WINDOW_TD - 1:
                win = [x for x in c[i - TREND_WINDOW_TD + 1 : i + 1] if x is not None and x > 0]
                if len(win) >= MIN_BARS_IN_WINDOW:
                    above[i] = ci > (sum(win) / len(win))
                prior = [x for x in c[i - TREND_WINDOW_TD + 1 : i] if x is not None and x > 0]
                if len(prior) >= MIN_BARS_IN_WINDOW - 1:
                    high[i] = ci >= max(prior)
                    low[i] = ci <= min(prior)
        f = {"ret1": ret1, "ret5": ret5, "ret20": ret20, "above": above, "high": high, "low": low}
        self._feat[code] = f
        return f


# ════════════════════════════════════════════════════════════════
# 读数
# ════════════════════════════════════════════════════════════════


def _share(vals: Iterable[bool]) -> tuple[float | None, int]:
    v = list(vals)
    return ((sum(1 for x in v if x) / len(v)) if v else None, len(v))


def _median_pct(vals: Iterable[float]) -> float | None:
    v = list(vals)
    return round(statistics.median(v) * 100.0, 3) if v else None


def _r(x: float | None, nd: int = 4) -> float | None:
    return None if x is None else round(float(x), nd)


def _window(i: int, w: int) -> range:
    return range(max(0, i - w + 1), i + 1)


def emotion_readings(members: Iterable[str], panel: Panel, i: int) -> dict[str, Any]:
    """情绪轴读数(第 i 日 · 5 日窗 + 前 5 日对照窗 · 纯函数)."""
    mem = list(members)
    win = _window(i, EMO_WINDOW_TD)
    prev = range(max(0, i - 2 * EMO_WINDOW_TD + 1), max(0, i - EMO_WINDOW_TD + 1))
    up = down = blow = up_prev = up_d0 = down_d0 = blow_d0 = 0
    up_days: set[int] = set()
    max_board = max_board_prev = 0
    for code in mem:
        ev = panel.limits.get(code)
        if not ev:
            continue
        for j in win:
            e = ev.get(j)
            if not e:
                continue
            st, lt = e
            if st == "U":
                up += 1
                up_days.add(j)
                max_board = max(max_board, int(lt or 1))
                if j == i:
                    up_d0 += 1
            elif st == "D":
                down += 1
                if j == i:
                    down_d0 += 1
            elif st == "Z":
                blow += 1
                if j == i:
                    blow_d0 += 1
        for j in prev:
            e = ev.get(j)
            if e and e[0] == "U":
                up_prev += 1
                max_board_prev = max(max_board_prev, int(e[1] or 1))
    n_active = sum(
        1 for code in mem if (panel.px.get(code) or [None] * panel.n_days)[i] is not None
    )
    mkt_n_w = sum(panel.mkt_n[j] for j in win) if panel.mkt_n else 0
    mkt_up_w = sum(panel.mkt_up[j] for j in win) if panel.mkt_up else 0
    mkt_dn_w = sum(panel.mkt_down[j] for j in win) if panel.mkt_down else 0
    mkt_n_p = sum(panel.mkt_n[j] for j in prev) if panel.mkt_n else 0
    mkt_up_p = sum(panel.mkt_up[j] for j in prev) if panel.mkt_up else 0
    seg_slots = n_active * len(win)
    seg_slots_p = n_active * len(prev)

    def _lift(cnt: int, slots: int, mkt_cnt: int, mkt_slots: int) -> float | None:
        if slots <= 0 or mkt_slots <= 0 or mkt_cnt <= 0:
            return None
        return (cnt / slots) / (mkt_cnt / mkt_slots)

    denom = up + blow
    return {
        "n_active": n_active,
        "up_5d": up,
        "up_d0": up_d0,
        "up_days_5d": len(up_days),
        "up_prev5d": up_prev,
        "max_board_5d": max_board,
        "max_board_prev5d": max_board_prev,
        "blow_5d": blow,
        "blow_d0": blow_d0,
        "blow_rate_5d": _r(blow / denom, 3) if denom >= EMO_BLOW_MIN_DENOM else None,
        "down_5d": down,
        "down_d0": down_d0,
        "lift": _r(_lift(up, seg_slots, mkt_up_w, mkt_n_w), 3),
        "lift_prev": _r(_lift(up_prev, seg_slots_p, mkt_up_p, mkt_n_p), 3),
        "down_lift": _r(_lift(down, seg_slots, mkt_dn_w, mkt_n_w), 3),
        "limit_day_present": panel.limit_day_present(i),
    }


def _heat(up: int, lift: float | None) -> bool:
    return up >= EMO_UP_MIN and lift is not None and lift >= EMO_LIFT_MIN


def judge_emotion(er: Mapping[str, Any]) -> tuple[str | None, str]:
    """情绪轴原始态(纯函数)· 返 (state | None, 依据句) · 当日涨跌停池没落库 ⇒ None(不判 · 状态机沿用).

    优先级(强信号在前):
    1. **退潮 ebb**:前一窗有热度 ∧ 前窗涨停 ≥ `EMO_EBB_MIN_PREV`(DEC-312)∧ 本窗涨停 ≤ 前窗 × `EMO_EBB_RATIO`;或 本窗有热度 ∧ 炸板率 ≥ `EMO_BLOW_RATE` ∧ 家数不增
    2. **高潮 climax**:本窗有热度 ∧(最高连板 ≥ `EMO_CLIMAX_BOARD` ∨(密度倍数 ≥ `EMO_CLIMAX_LIFT` ∧ 涨停 ≥ `EMO_CLIMAX_UP_MIN`))
    3. **冰点 ice**:跌停 ≥1 ∧ 跌停 > 涨停 ∧ 跌停密度倍数 ≥ `EMO_LIFT_MIN`(亏钱效应主导且比大盘重)
    4. **发酵 ferment**:本窗有热度 ∧ ≥2 个交易日有涨停
    5. **修复 repair**:有涨停 ∧ 密度倍数 ≥ `EMO_REPAIR_LIFT`
    6. **安静 quiet**:以上都不是(没有超出大盘的涨停热度 · 也没有跌停主导)
    「有热度」= 涨停 ≥ `EMO_UP_MIN` ∧ 密度倍数 ≥ `EMO_LIFT_MIN`。
    """
    up = int(er.get("up_5d") or 0)
    up_p = int(er.get("up_prev5d") or 0)
    lift = er.get("lift")
    lift_p = er.get("lift_prev")
    br = er.get("blow_rate_5d")
    down = int(er.get("down_5d") or 0)
    dl = er.get("down_lift")
    mb = int(er.get("max_board_5d") or 0)
    days = int(er.get("up_days_5d") or 0)
    snap = (
        f"5日涨停{up}(前5日{up_p})· {days}日有板 · 最高{mb}板"
        + (f" · 炸板率{br * 100:.0f}%" if br is not None else "")
        + f" · 跌停{down}"
        + (f" · 密度{lift:.1f}×大盘" if lift is not None else "")
    )
    if not er.get("limit_day_present", True):
        return None, f"当日涨跌停池未落库 ⇒ 情绪不判(沿用确认态)· {snap}"
    heat = _heat(up, lift)
    if _heat(up_p, lift_p) and up_p >= EMO_EBB_MIN_PREV and up <= up_p * EMO_EBB_RATIO:
        return "ebb", f"退潮:前5日有热度、本窗涨停腰斩 · {snap}"
    if heat and br is not None and br >= EMO_BLOW_RATE and up <= up_p:
        return "ebb", f"退潮:炸板率≥{EMO_BLOW_RATE:.0%}且家数不增 · {snap}"
    if heat and (
        mb >= EMO_CLIMAX_BOARD
        or (lift is not None and lift >= EMO_CLIMAX_LIFT and up >= EMO_CLIMAX_UP_MIN)
    ):
        return (
            "climax",
            f"高潮:≥{EMO_CLIMAX_BOARD}板或(密度≥{EMO_CLIMAX_LIFT:g}×大盘且≥{EMO_CLIMAX_UP_MIN}个)· {snap}",
        )
    if down >= 1 and down > up and dl is not None and dl >= EMO_LIFT_MIN:
        return "ice", f"冰点:跌停多于涨停且比大盘重 · {snap}"
    if heat and days >= 2:
        return "ferment", f"发酵:有热度且≥2日有板 · {snap}"
    if up >= 1 and lift is not None and lift >= EMO_REPAIR_LIFT:
        return "repair", f"修复:有涨停且不低于大盘密度 · {snap}"
    return "quiet", f"安静:无超出大盘的涨停热度 · {snap}"


def trend_readings(members: Iterable[str], panel: Panel, i: int) -> dict[str, Any]:
    """趋势轴读数(第 i 日 · 5 日动量 + 20 日位置 · 当日涨跌另列 · 纯函数)."""
    r1: list[float] = []
    r5: list[float] = []
    r20: list[float] = []
    r5p: list[float] = []
    above: list[bool] = []
    hi0: list[bool] = []
    lo0: list[bool] = []
    hi5: list[bool] = []
    n_px = 0
    for code in members:
        c = panel.px.get(code)
        if not c or c[i] is None:
            continue
        n_px += 1
        f = panel.features(code)
        if f["ret1"][i] is not None:
            r1.append(f["ret1"][i])
        if f["ret5"][i] is not None:
            r5.append(f["ret5"][i])
        if f["ret20"][i] is not None:
            r20.append(f["ret20"][i])
        jp = i - MOMENTUM_WINDOW_TD
        if jp >= 0 and f["ret5"][jp] is not None:
            r5p.append(f["ret5"][jp])
        if f["above"][i] is not None:
            above.append(bool(f["above"][i]))
        if f["high"][i] is not None:
            hi0.append(bool(f["high"][i]))
            lo0.append(bool(f["low"][i]))
            hi5.append(
                any(
                    f["high"][j] for j in _window(i, MOMENTUM_WINDOW_TD) if f["high"][j] is not None
                )
            )
    b5, n_b5 = _share(x > 0 for x in r5)
    ma, n_ma = _share(above)
    hi, n_hi = _share(hi0)
    lo, _ = _share(lo0)
    h5, _ = _share(hi5)
    tb, _ = _share(x > 0 for x in r1)
    return {
        "n_px": n_px,
        "breadth_5d": _r(b5, 3),
        "n_breadth": n_b5,
        "above_ma20": _r(ma, 3),
        "n_ma20": n_ma,
        "new_high20": _r(hi, 3),
        "new_low20": _r(lo, 3),
        "high20_in5d": _r(h5, 3),
        "n_extreme": n_hi,
        "pct_5d": _median_pct(r5),
        "pct_prev5d": _median_pct(r5p),
        "pct_20d": _median_pct(r20),
        "today_pct": _median_pct(r1),
        "today_breadth": _r(tb, 3),
    }


def flow_readings(members: Iterable[str], panel: Panel, i: int) -> dict[str, Any] | None:
    """资金读数(主力净额 = 超大 + 大 · 元 → 亿)· d0 / 5d / 20d 合计 + 5d / 20d 相对全市场强度(百分点)· 纯函数.

    强度 = Σ主力净额 ÷ Σ成交额(同一批有资金流的票、同一窗);相对 = 环节强度 − 全市场强度(×100 = 百分点)。
    有资金流的成员 < 有行情成员 × `FLOW_MIN_COVERAGE` ⇒ 返 None(缺位不当 0)。
    """
    mem = list(members)
    n_px = sum(1 for c in mem if (panel.px.get(c) or [None] * panel.n_days)[i] is not None)
    n_flow = sum(1 for c in mem if (panel.flow.get(c) or [None] * panel.n_days)[i] is not None)
    if n_px <= 0 or n_flow < n_px * FLOW_MIN_COVERAGE or n_flow == 0:
        return None

    def _sums(w: int) -> tuple[float, float, int, int]:
        fl = am = 0.0
        dc_days: set[int] = set()
        days_with = 0
        for j in _window(i, w):
            day_has = False
            for c in mem:
                fv = (panel.flow.get(c) or [None] * panel.n_days)[j]
                if fv is None:
                    continue
                av = (panel.amount.get(c) or [None] * panel.n_days)[j]
                fl += fv
                if av is not None:
                    am += av
                day_has = True
                if (panel.flow_dc.get(c) or [False] * panel.n_days)[j]:
                    dc_days.add(j)
            days_with += int(day_has)
        return fl, am, len(dc_days), days_with

    def _mkt(w: int) -> float | None:
        fl = am = 0.0
        for j in _window(i, w):
            f = panel.mkt_flow[j] if j < len(panel.mkt_flow) else None
            a = panel.mkt_flow_amount[j] if j < len(panel.mkt_flow_amount) else None
            if f is None or not a:
                continue
            fl += f
            am += a
        return (fl / am) if am > 0 else None

    f0, a0, _, _ = _sums(1)
    f5, a5, _, d5 = _sums(MOMENTUM_WINDOW_TD)
    f20, a20, dc20, d20 = _sums(TREND_WINDOW_TD)
    m5, m20 = _mkt(MOMENTUM_WINDOW_TD), _mkt(TREND_WINDOW_TD)
    rel5 = ((f5 / a5) - m5) * 100.0 if a5 > 0 and m5 is not None else None
    rel20 = ((f20 / a20) - m20) * 100.0 if a20 > 0 and m20 is not None else None
    return {
        "n_flow": n_flow,
        "coverage": _r(n_flow / n_px, 3),
        "d0_yi": _r(f0 / 1e8),
        "flow_5d_yi": _r(f5 / 1e8),
        "flow_20d_yi": _r(f20 / 1e8),
        "rel_5d_pp": _r(rel5, 3),
        "rel_20d_pp": _r(rel20, 3),
        "days_5d": d5,
        "days_20d": d20,
        "dc_fill_days_20d": dc20,
        "unit": "亿元 · 主力 = 超大 + 大(src.core.capital_flow)",
    }


def judge_trend(tr: Mapping[str, Any], fr: Mapping[str, Any] | None) -> tuple[str | None, str]:
    """趋势轴原始态(价格核心 + 四票制 · 纯函数)· 返 (state | None, 依据句) · 没有任何价格读数 ⇒ None.

    上行票:宽度 ≥ `TREND_BREADTH_UP` · 站上 MA20 ≥ `TREND_MA20_UP` · 今日 20 日新高占比 ≥ `TREND_EXTREME20_MIN` 且 > 新低占比 ·
    20 日资金相对强度 > +`TREND_FLOW_REL_PP`;下行票镜像。
    1. **价格核心**:宽度票与 MA20 票同向 ⇒ 直接定这个方向(资金是模型量,不许推翻两条价格事实同向的读数 ——
       10-14 回放「载板」宽度 0% · MA20 上 0% · 5 日 −8.7%,只因资金相对强度 +2.0pp 投了上行票就被拖成横盘)
    2. 否则四票制:上行 = 上行票 ≥ 门槛 ∧ 多于下行票;下行同理;否则横盘。门槛 = `TREND_VOTES_MIN`(四票齐)· 少一票可用就 −1(最低 2)。
    """
    b = tr.get("breadth_5d")
    ma = tr.get("above_ma20")
    hi = tr.get("new_high20")
    lo = tr.get("new_low20")
    rel = fr.get("rel_20d_pp") if fr else None
    if b is None and ma is None and hi is None:
        return None, "无行情读数 ⇒ 趋势不判"
    up_v: list[str] = []
    dn_v: list[str] = []
    avail = 0
    if b is not None:
        avail += 1
        if b >= TREND_BREADTH_UP:
            up_v.append(f"宽度{b:.0%}")
        elif b <= 1 - TREND_BREADTH_UP:
            dn_v.append(f"宽度{b:.0%}")
    if ma is not None:
        avail += 1
        if ma >= TREND_MA20_UP:
            up_v.append(f"MA20上{ma:.0%}")
        elif ma <= 1 - TREND_MA20_UP:
            dn_v.append(f"MA20上{ma:.0%}")
    if hi is not None and lo is not None:
        avail += 1
        if hi >= TREND_EXTREME20_MIN and hi > lo:
            up_v.append(f"新高{hi:.0%}")
        elif lo >= TREND_EXTREME20_MIN and lo > hi:
            dn_v.append(f"新低{lo:.0%}")
    if rel is not None:
        avail += 1
        if rel > TREND_FLOW_REL_PP:
            up_v.append(f"资金{rel:+.1f}pp")
        elif rel < -TREND_FLOW_REL_PP:
            dn_v.append(f"资金{rel:+.1f}pp")
    need = max(2, TREND_VOTES_MIN - (4 - avail))
    tally = f"上{len(up_v)}/下{len(dn_v)}/可用{avail}票(需{need})"
    core_up = b is not None and ma is not None and b >= TREND_BREADTH_UP and ma >= TREND_MA20_UP
    core_dn = (
        b is not None and ma is not None and b <= 1 - TREND_BREADTH_UP and ma <= 1 - TREND_MA20_UP
    )
    if core_up:
        return "up", f"上行(价格核心:宽度与 MA20 同向){tally}:" + " · ".join(up_v)
    if core_dn:
        return "down", f"下行(价格核心:宽度与 MA20 同向){tally}:" + " · ".join(dn_v)
    if len(up_v) >= need and len(up_v) > len(dn_v):
        return "up", f"上行 {tally}:" + " · ".join(up_v)
    if len(dn_v) >= need and len(dn_v) > len(up_v):
        return "down", f"下行 {tally}:" + " · ".join(dn_v)
    parts = up_v + dn_v
    return "flat", f"横盘 {tally}" + (":" + " · ".join(parts) if parts else "")


# ════════════════════════════════════════════════════════════════
# 状态机(两日确认)
# ════════════════════════════════════════════════════════════════


def confirm_states(
    raw: Sequence[str | None], confirm_days: int = FLIP_CONFIRM_DAYS
) -> tuple[str | None, str | None, int]:
    """原始态序列(时间升序)→ (确认态, 待确认态, 确认后第几日) · 纯函数.

    翻转判据 = **原始态连续 `confirm_days` 日都不等于确认态** ⇒ 改成最新一日的原始态:
    - 首个非空原始态 = 起点确认态(回看窗起点 · 冷启动)
    - 原始态 = 确认态 ⇒ 计数清零、待确认清空
    - 原始态 ≠ 确认态 ⇒ 计数 +1,待确认 = 当日原始态;计数到 `confirm_days` ⇒ 确认态 = 当日原始态
    - 原始态 None(当日没读数)⇒ 不改任何东西(只让确认态多过一天)

    🔑 为什么不是「同一个新值连续 2 日」:回放 10-15 海风「欧洲出海单桩」原始趋势 上 → 横 → 下,
    每天换一个新值 ⇒ 「同值连续」永远凑不齐,确认态在 MA20 上 0%、宽度 0% 时还挂着「上行」。
    「旧态连续 2 日不成立」既防单日噪声(上 / 横 / 上 / 横 交替 ⇒ 不翻),又不会卡在过期态上。
    """
    confirmed: str | None = None
    pending: str | None = None
    pcount = 0
    days = 0
    for r in raw:
        if confirmed is None:
            if r is not None:
                confirmed, days = r, 1
            continue
        days += 1
        if r is None:
            continue
        if r == confirmed:
            pending, pcount = None, 0
            continue
        pending, pcount = r, pcount + 1
        if pcount >= max(1, confirm_days):
            confirmed, pending, pcount, days = r, None, 0, 1
    return confirmed, pending, days


# ════════════════════════════════════════════════════════════════
# 一天的全部环节行
# ════════════════════════════════════════════════════════════════


def _index_pct(panel: Panel, code: str | None, i: int) -> tuple[float | None, float | None]:
    if not code:
        return None, None
    s = panel.index_pct.get(code)
    if not s:
        return None, None
    d0 = s[i]
    acc = 1.0
    n = 0
    for j in _window(i, MOMENTUM_WINDOW_TD):
        v = s[j]
        if v is not None:
            acc *= 1.0 + float(v) / 100.0
            n += 1
    return (_r(d0, 3), _r((acc - 1.0) * 100.0, 3) if n else None)


def _rank(values: list[tuple[str, float | None, int]]) -> dict[str, int]:
    """(key, 值, 成员数) → 排名(1 = 最强)· 值空不排 · 并列按成员数多者先、再按名字."""
    ok = [(k, v, n) for k, v, n in values if v is not None]
    ok.sort(key=lambda x: (-float(x[1] or 0.0), -x[2], x[0]))
    return {k: i for i, (k, _v, _n) in enumerate(ok, start=1)}


def compute_rows(
    segments: Sequence[Segment], panel: Panel, trade_date: date
) -> list[dict[str, Any]]:
    """一天的环节行(纯函数 · 不落库)· `trade_date` 必须是 `panel.days` 的最后一天.

    每个环节:近 `STATE_LOOKBACK_TD` 日逐日算原始态 → 两日确认状态机 → 今日确认态 / 待确认 / 显示态;
    今日读数原样进三个 jsonb(情绪 / 趋势 / 资金 · 依据句与原始态也在里面);同方向内按 5 日涨幅中位排名。
    """
    if not panel.days or panel.days[-1] != trade_date:
        raise ValueError(
            f"panel 末日 {panel.days[-1] if panel.days else None} ≠ trade_date {trade_date}"
        )
    i = len(panel.days) - 1
    start = max(0, i - STATE_LOOKBACK_TD)
    rows: list[dict[str, Any]] = []
    for seg in segments:
        mem = seg.members
        raw_e: list[str | None] = []
        raw_t: list[str | None] = []
        er = tr = None
        fr: dict[str, Any] | None = None
        eb = tb = ""
        for j in range(start, i + 1):
            er_j = emotion_readings(mem, panel, j)
            tr_j = trend_readings(mem, panel, j)
            fr_j = flow_readings(mem, panel, j)
            e_j, eb_j = judge_emotion(er_j)
            t_j, tb_j = judge_trend(tr_j, fr_j)
            raw_e.append(e_j)
            raw_t.append(t_j)
            if j == i:
                er, tr, fr, eb, tb = er_j, tr_j, fr_j, eb_j, tb_j
        assert er is not None and tr is not None
        if tr.get("n_px", 0) == 0:
            # 今天一只成员都没有行情 ⇒ 不出行(编不出趋势)
            continue
        ce, pe, de = confirm_states(raw_e)
        ct, pt, dt = confirm_states(raw_t)
        if ce is None or ct is None:
            continue
        pend: list[str] = []
        if pe:
            pend.append(f"emotion:{pe}")
        if pt:
            pend.append(f"trend:{pt}")
        idx_d0, idx_5d = _index_pct(panel, seg.concept_code, i)
        research: dict[str, Any] | None = None
        if not seg.synthetic and seg.research_members:
            rt = trend_readings(seg.research_members, panel, i)
            if rt.get("n_px"):
                research = {
                    "n": rt["n_px"],
                    "pct_5d": rt["pct_5d"],
                    "pct_prev5d": rt["pct_prev5d"],
                    "today_pct": rt["today_pct"],
                    "breadth_5d": rt["breadth_5d"],
                }
        er = dict(er, raw=raw_e[-1], basis=eb, state_days=de, raw_seq=raw_e)
        tr = dict(
            tr,
            raw=raw_t[-1],
            basis=tb,
            state_days=dt,
            raw_seq=raw_t,
            index_pct_d0=idx_d0,
            index_pct_5d=idx_5d,
            research=research,
        )
        cold = (i - start) < STATE_LOOKBACK_TD
        rows.append(
            {
                "trade_date": trade_date,
                "direction_key": seg.direction_key,
                "direction_name": seg.direction_name,
                "segment_key": seg.segment_key,
                "segment_name": seg.segment_name,
                "concept_code": seg.concept_code,
                "member_n": len(mem),
                "synthetic": seg.synthetic,
                "emotion_state": ce,
                "trend_state": ct,
                "display_state": display_state(ct, ce, tr.get("pct_5d"), tr.get("today_pct")),
                "state_pending": ",".join(pend) or None,
                "emotion_readings": er,
                "trend_readings": tr,
                "flow_readings": fr or {},
                "pct_5d": tr.get("pct_5d"),
                "flow_5d_yi": (fr or {}).get("flow_5d_yi"),
                "rank_5d": None,
                "rank_5d_prev": None,
                "inputs_presence": {
                    "member_sources": seg.member_sources,
                    "radar_only": seg.radar_only,
                    "quotes_n": tr.get("n_px"),
                    "flow": fr is not None,
                    "flow_n": (fr or {}).get("n_flow"),
                    "limit_day": bool(er.get("limit_day_present")),
                    "small_n": len(mem) < SMALL_N,
                    # DEC-292:样本不足的环节不出环节态 ⇒ 读侧改印成员各自的主驱动板块态(成员名单随行存,只存小环节)
                    "members": sorted(mem) if len(mem) < SMALL_N else None,
                    "cold_start": cold,
                    "lookback_td": i - start,
                },
            }
        )
    by_dir: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_dir.setdefault(r["direction_key"], []).append(r)
    for rs0 in by_dir.values():
        # 🔴 DEC-292:成员不足 `SMALL_N` 的环节不进排名 —— 一两只票的「5 日涨幅中位」是个股读数,
        #    让它当「领涨环节」会把「钱从 X 迁 Y」变成「钱迁到某一只票」
        rs = [r for r in rs0 if int(r["member_n"]) >= SMALL_N]
        now = _rank([(r["segment_key"], r["pct_5d"], r["member_n"]) for r in rs])
        prv = _rank(
            [(r["segment_key"], r["trend_readings"].get("pct_prev5d"), r["member_n"]) for r in rs]
        )
        for r in rs:
            r["rank_5d"] = now.get(r["segment_key"])
            r["rank_5d_prev"] = prv.get(r["segment_key"])
    return rows


# ════════════════════════════════════════════════════════════════
# 迁移句 · 渲染行(纯函数 · 读的是表行 / compute_rows 的行)
# ════════════════════════════════════════════════════════════════


def _jd(v: Any) -> dict[str, Any]:
    return v if isinstance(v, dict) else {}


def migration_sentence(rows: Sequence[Mapping[str, Any]]) -> str | None:
    """同一方向的环节行 → 一句「钱从 X 迁 Y」读数(纯函数)· 可排名的环节 <2 ⇒ None.

    新领涨 = 近 5 日涨幅中位第 1;旧领涨 = 前一个 5 日窗第 1。换了人且两者近 5 日涨幅差 ≥ `MIGRATION_MIN_GAP_PP` ⇒ 迁移;
    换了人但差距不够 ⇒ 「领涨换位但差距 <2pp,不算迁移」;没换人 ⇒ 「领涨未换」。
    句尾:新领涨相对旧领涨的 5 日资金相对强度同向 / 背离(模型量 · 只作确认)。
    """
    ranked = [r for r in rows if r.get("rank_5d") is not None]
    if len(ranked) < 2:
        return None
    now = min(ranked, key=lambda r: int(r["rank_5d"]))
    prev_c = [r for r in rows if r.get("rank_5d_prev") is not None]
    if not prev_c:
        return f"领涨「{now['segment_name']}」(近5日 {_f(now.get('pct_5d')) or 0:+.1f}%)· 前5日无可比读数"
    prev = min(prev_c, key=lambda r: int(r["rank_5d_prev"]))
    p_now = _f(now.get("pct_5d"))
    if now["segment_key"] == prev["segment_key"]:
        return (
            f"领涨未换:「{now['segment_name']}」近5日 {p_now or 0:+.1f}% 仍第 1"
            f"(前5日 {_f(_jd(now.get('trend_readings')).get('pct_prev5d')) or 0:+.1f}% 也第 1)"
        )
    p_old_now = _f(prev.get("pct_5d"))
    gap = (p_now - p_old_now) if (p_now is not None and p_old_now is not None) else None
    f_new = _f(_jd(now.get("flow_readings")).get("rel_5d_pp"))
    f_old = _f(_jd(prev.get("flow_readings")).get("rel_5d_pp"))
    if f_new is None or f_old is None:
        conf = "资金相对强度缺"
    elif f_new > f_old:
        conf = f"资金相对强度同向({f_new:+.1f}pp vs {f_old:+.1f}pp)"
    else:
        conf = f"资金相对强度背离({f_new:+.1f}pp vs {f_old:+.1f}pp)"
    head = (
        f"「{prev['segment_name']}」(前5日第 1 → 近5日第 {prev.get('rank_5d') or '—'} · {p_old_now or 0:+.1f}%)"
        f" → 「{now['segment_name']}」(前5日第 {now.get('rank_5d_prev') or '—'} → 近5日第 1 · {p_now or 0:+.1f}%)"
    )
    all_down = all((_f(r.get("pct_5d")) or 0.0) < 0 for r in ranked)
    tag = "(全环节 5 日皆跌 · 是相对抗跌换位,不是钱在流入)" if all_down else ""
    if gap is None or gap < MIGRATION_MIN_GAP_PP:
        return f"领涨换位但差距 <{MIGRATION_MIN_GAP_PP:g}pp,不算迁移:{head} · {conf}{tag}"
    return f"钱从「{prev['segment_name']}」迁「{now['segment_name']}」:{head} · 差 {gap:+.1f}pp · {conf}{tag}"


def _pct(v: Any, nd: int = 1) -> str:
    x = _f(v)
    return "—" if x is None else f"{x:+.{nd}f}%"


def _share_txt(v: Any) -> str:
    x = _f(v)
    return "—" if x is None else f"{x * 100:.0f}%"


def segment_line(r: Mapping[str, Any], members_text: str | None = None) -> str:
    """一个环节一行(纯函数):显示态 · 两轴读数 · 5 日 / 当日 · 成员口径.

    🔴 DEC-292:成员 < `SMALL_N` ⇒ **不出环节态**(两只票的「上涨宽度」只能是 0 / 50 / 100%,标签没有意义),
    改印「样本不足 · 不出环节态」+ `members_text`(读侧给的成员各自主驱动板块态 · 缺则只印成员数)。
    """
    n0 = int(r.get("member_n") or 0)
    if n0 < SMALL_N:
        src = "合成" if r.get("synthetic") else str(r.get("concept_code") or "板块")
        tail0 = members_text or "成员主驱动板块态没读成"
        return (
            f"· {r.get('segment_name')}[{src} n={n0} · 样本不足]:**不出环节态**"
            f"(不足 {SMALL_N} 只 · 看成员各自的主驱动板块态与票级读数)· {tail0}"
        )
    er = _jd(r.get("emotion_readings"))
    tr = _jd(r.get("trend_readings"))
    fr = _jd(r.get("flow_readings"))
    ip = _jd(r.get("inputs_presence"))
    n = int(r.get("member_n") or 0)
    tag = []
    if r.get("synthetic"):
        tag.append(f"合成 n={n}")
    else:
        tag.append(f"{r.get('concept_code') or '板块'} n={n}")
    pend: dict[str, str] = {}
    for p in str(r.get("state_pending") or "").split(","):
        ax, _, st = p.partition(":")
        if ax and st:
            pend[ax] = st
    e_pend = f"⇢{EMOTION_CN.get(pend['emotion'], pend['emotion'])}?" if "emotion" in pend else ""
    t_pend = f"⇢{TREND_CN.get(pend['trend'], pend['trend'])}?" if "trend" in pend else ""
    pend_txt = "(待确认)" if pend else ""
    br = _f(er.get("blow_rate_5d"))
    emo = (
        f"情绪{EMOTION_CN.get(str(r.get('emotion_state')), '?')}{e_pend}"
        f"(5日涨停{er.get('up_5d', '—')} · 最高{er.get('max_board_5d', '—')}板"
        + (f" · 炸板率{br * 100:.0f}%" if br is not None else "")
        + f" · 跌停{er.get('down_5d', '—')})"
    )
    rel = _f(fr.get("rel_20d_pp"))
    trd = (
        f"趋势{TREND_CN.get(str(r.get('trend_state')), '?')}{t_pend}"
        f"(宽度{_share_txt(tr.get('breadth_5d'))} · MA20上{_share_txt(tr.get('above_ma20'))}"
        f" · 新高{_share_txt(tr.get('new_high20'))}/新低{_share_txt(tr.get('new_low20'))}"
        + (f" · 资金20日{rel:+.1f}pp" if rel is not None else " · 资金缺")
        + ")"
    )
    flow5 = _f(r.get("flow_5d_yi"))
    tail = (
        f"5日 {_pct(r.get('pct_5d'))}"
        + (f"(第{r.get('rank_5d')})" if r.get("rank_5d") else "")
        + f" · 当日 {_pct(tr.get('today_pct'))}(上涨{_share_txt(tr.get('today_breadth'))})"
        + (f" · 5日主力 {flow5:+.2f}亿" if flow5 is not None else "")
    )
    rs = _jd(tr.get("research"))
    if rs.get("n"):
        tail += (
            f" · 研究面{rs['n']}只 5日 {_pct(rs.get('pct_5d'))} / 当日 {_pct(rs.get('today_pct'))}"
        )
    warn = "" if ip.get("limit_day", True) else " · ⚠当日涨跌停池未落库"
    return (
        f"· {r.get('segment_name')}[{' · '.join(tag)}]:**{r.get('display_state')}**{pend_txt} · "
        f"{emo} · {trd} · {tail}{warn}"
    )


__all__ = [
    "WEAK_DISPLAYS",
    "WEAK_EMOTIONS",
    "WEAK_TRENDS",
    "board_state_phrase",
    "board_weak",
    "DIRECTION_STATUSES",
    "CHOP_LABEL",
    "DISPLAY_LABELS",
    "DISPLAY_STATES",
    "EMOTION_CN",
    "EMOTION_STATES",
    "FLIP_CONFIRM_DAYS",
    "Panel",
    "Segment",
    "TREND_CN",
    "TREND_STATES",
    "compute_rows",
    "confirm_states",
    "display_state",
    "emotion_readings",
    "flow_readings",
    "judge_emotion",
    "judge_trend",
    "migration_sentence",
    "norm_name",
    "parse_declared_codes",
    "resolve_segments",
    "segment_line",
    "trend_readings",
]
