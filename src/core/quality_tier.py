"""数据质量三层标签 · 单一真相(阶段 1 项1 · 2026-08-16 · DESIGN-C 机器③)

## 机器③ 的病:判断层与度量层混用同一个量

> **下游读到一个数,无法知道它是量出来的还是想出来的。**

它生产过的 issue(DESIGN-C §1 机器③ 原文):`confidence` 既是判断输出又是校准输入且 7-10 档倒挂 ·
`comprehensive_score` 既是终审结论又被当排序轴 · `valuation_anchor` 既是 LLM 判断又被当客观基准 ·
`track_affinity` 被迫填一个终审已否掉的轨道(0815C · 3/4 复现)。

## 开工前的量化(纪律:答不出「那个数会从多少变到多少」就是没找到真因)

真核 @2026-08-16,证据包 **F0 入围名单**(= `daily_council` 段0 一次 Read 的那张表,
夜链裁决段(机会法庭)的排序面)共 **12 列**,**带来源层级标记的:0 列**。逐列核下来:

| 列 | 真实来源 | 层 |
|---|---|---|
| 档案门 / 轨 / 档案分 | (历史列 · 档案家族与三轨已随 DEC-218 退役,登记随之删除) | — |
| p | 分轨校准概率(DEC-218 D9 已整链退役) | L1 · **但先验态退 0.50 中性 = 判断常量** |
| D | 位置折价(纯价格函数) | L1 |
| EV / EV_raw | p × **轨道赔率** × D − 成本 | 继承最差项 |
| 目标权重 | 凯利(p, 赔率, …) | 继承最差项 |

🔴 **最尖的一条**:EV **既是买入闸又是排序键**,而它最敏感的那一项 —— 赔率 b
(p=0.50 时 `f* = 0.5 − 0.5/b`,**全部信息都在 b 里**)—— 在卡面上**根本不出现**;
它的出处(core 走 `valuation_anchor` = LLM 判断 / swing·t1 走 PD7 拍的先验常量,
`playbook_outcomes` 85 条真实收益**从没被用来反推过**)**没有任何地方记录**。

⇒ 本轮把这个数从 **0/12 列可溯源** 抬到 **12/12 列可溯源**,并把 `p` 与赔率的
**逐行出处**(先验态? anchor? 未实证先验?)真写进卡面与库。

## 三层定义(照 DESIGN-C 机器③ 原表 · 不改语义)

| 层 | 定义 | 例 | 铁律 |
|---|---|---|---|
| **L1** | 采集/计算得到,**可复现** | 价格 / 成交量 / PE_TTM / 资金流 / LHB / NAV / 0-LLM job 的输出 | 可单独作为闸 |
| **L2** | 第三方给的**估计** | consensus EPS / 卖方评级 / 申万行业分类 / 同花顺人气 | 可作为闸,须标源与口径 |
| **L3** | **本系统自己产的判断** | `comprehensive_score` / `valuation_anchor` / `thesis` / `track_affinity` / `confidence` | 🔴 不得**单独**作为闸门或排序的唯一依据 · 🔴 必须可证伪 · 🔴 消费点必须显示层级 |

### 🔴 对 DESIGN-C 的一处补充(不是改语义 · 是补一个它漏掉的居民)

DESIGN-C 把 L3 定义为「本系统 **LLM** 推导」。但真核下来,决策面上还有一类量
**既不是量出来的、也不是 LLM 想出来的**:**写死在代码里的判断常量** ——
轨道赔率 `swing +12/−8`、`t1 +5.0/−3.5`、`_CORE_MIN_LOSS_PCT=20`、
先验态 `0.50 中性`、`0.25 凯利分数`。

它们**看起来最像事实**(是个光秃秃的数字,没有「LLM 产的」这个提示),
而机器③ 要治的正是「无法知道它是量出来的还是想出来的」⇒ **它们必须进 L3**。

⇒ 本模块给 L3 加一个 `l3_kind` 子维:`llm`(LLM 判断)/ `design_constant`(判断常量)。
三层语义不动,只是让 L3 里这两类可分。`design_constant` 那批的复核归
`constant_registry`(阶段 0 D 项),两个注册表用 `owner_ref` 互指,**不重复管理**。

## ⚠️ 命名:本项目 `L1/L2/L3` 是**五义词**,读到时先看域

| 域 | 含义 | 权威处 |
|---|---|---|
| **本模块** | 数据**质量**三层(L1 机器真值 / L2 外部 / L3 本系统判断) | 本文件 |
| **规则文本层** | L1 任务 spec / L2 Project INSTRUCTIONS / L3 打包 skill | `MAP-DATA.md` §1(1.8 之后「那 L1/L2/L3 三层是什么」一节) |
| D8.2 时效栈 | L1-L9 数据**新鲜度**分级 | CLAUDE.md D8.2 |
| 学习闭环 | L0/L1/L2/L3 = **修复批次**(L0 换源 · L1 ECE · L2 逐票概率 · L3 赔率) | `PLAN-2026-08-15-phase0.md` |

🔴 **最容易撞的是第二条**:`MAP-DATA` 的 L3 = 「打包 skill」(2026-08 快照约 414 万字符 · 现值用 `len()` 现查),
本模块的 L3 = 「LLM 产的判断」。两处都在讲数据怎么走到判断里,**同一份地图里的两个 L3**。

⇒ 本模块对外**一律带中文后缀渲染**(`L1实测` / `L2外部` / `L3判断`),
不裸写 `L3`。渲染函数 `label()` 是唯一出口,单测钉住(`test_label_never_leaks_bare_l3`)。

⚠️ 阶段 1 项1 · 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 `docs/audits/DESIGN-2026-08-15-C-root-cause-program.md` §1 机器③ / §2.3 阶段1
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

Tier = Literal["L1", "L2", "L3"]
L3Kind = Literal["llm", "design_constant"]
#: 这个字段在裁决里担什么角色 —— 决定它受哪条铁律约束
#:   gate    该字段**单独**能否决/放行(铁律①的靶心)
#:   rank    进排序键
#:   input   进某个 gate/rank 的公式,但不单独定生死
#:   display 只给人看
GateRole = Literal["gate", "rank", "input", "display"]

_ORDER: dict[str, int] = {"L1": 1, "L2": 2, "L3": 3}
_LABEL: dict[str, str] = {"L1": "L1实测", "L2": "L2外部", "L3": "L3判断"}


def label(tier: Tier | None) -> str:
    """渲染用中文标签 · 唯一出口(禁裸写 `L3` —— 本项目 L1/L2/L3 是四义词,见模块头)"""
    return _LABEL.get(str(tier), "—")


def worst(*tiers: Tier | None) -> Tier | None:
    """派生量的层 = 输入里**最差**的那一层.

    EV = f(p, 赔率, 折价, 成本):赔率是 L3 ⇒ EV 就是 L3。
    🔴 这条是本模块的核心不变量 —— 「一个 L1 的壳里裹着 L3 的芯」正是机器③ 的形态。
    """
    known = [t for t in tiers if t in _ORDER]
    if not known:
        return None
    return max(known, key=lambda t: _ORDER[str(t)])  # type: ignore[return-value]


@dataclass(frozen=True)
class FieldTier:
    """一个决策面字段的质量层声明 + 数据契约要件(机器① 的契约半也从这里起步).

    契约四问(DESIGN-C §1 机器① 落地条 1):**回答什么问题 / 单位与值域 /
    声明的消费方 / 无数据时返什么** —— 四个都必填,写不出来的字段就是下一个受害者。
    """

    key: str
    tier: Tier
    produced_by: str
    question: str  # 这个字段回答什么问题
    unit_domain: str  # 单位与值域
    consumers: tuple[str, ...]  # 声明的消费方
    on_missing: str  # 无数据时返什么
    gate_role: GateRole = "display"
    l3_kind: L3Kind | None = None  # tier=L3 时必填
    #: L3 必填:什么情况下算它错了(铁律②「必须可证伪」)
    falsifiable_by: str | None = None
    #: 该字段的层**逐行不同**时,记录逐行出处的字段名(如 `p` 的先验态 / 赔率的 anchor vs prior)
    varies_by_row: str | None = None
    #: 指向另一个注册表(如 `constant_registry.const_key`),防重复管理
    owner_ref: str | None = None
    notes: str = ""

    def __post_init__(self) -> None:
        if self.tier == "L3":
            if self.l3_kind is None:
                raise ValueError(f"{self.key}: tier=L3 必须给 l3_kind(llm / design_constant)")
            if not self.falsifiable_by:
                raise ValueError(f"{self.key}: tier=L3 必须写 falsifiable_by(铁律②可证伪)")


def _f(
    key: str,
    tier: Tier,
    produced_by: str,
    question: str,
    unit_domain: str,
    consumers: tuple[str, ...],
    on_missing: str,
    **kw: Any,
) -> FieldTier:
    return FieldTier(key, tier, produced_by, question, unit_domain, consumers, on_missing, **kw)


# 消费方简写(声明用 · `gen_system_map` 升级为契约校验时按这批名字对账 —— 阶段 2 线B)
_COUNCIL = "daily_council"
_SENTINEL = "overnight_sentinel"
_TPLAN = "intraday_t_plan"
_ENDGAME = "endgame_plan"
_PACKBUILD = "evidence_pack(20:08)"
#: 0139(阶段 2 线B 首项)· `record_decision` 从 `shortlist_daily` 读回来落决策行的字段
#: —— 它是**代码层消费方**,与 _SURFACE 那两个 LLM 消费方不同源,必须分开声明,
#: 否则契约校验(线B 第二项)扫到 MCP 里的读取会判成「未声明的消费方」。
_RECORD = "record_decision(0139 落决策行)"

_SURFACE = (_COUNCIL, _SENTINEL)


# ══════════════════════════════════════════════════════════════════════════
# 1 · F0 入围名单(证据包主文件那张表 · 夜链裁决段(机会法庭)的排序面)
# ══════════════════════════════════════════════════════════════════════════
_SHORTLIST: list[FieldTier] = [
    _f(
        "shortlist.code",
        "L1",
        "stocks 表",
        "是哪只票",
        "6 位代码",
        _SURFACE,
        "不入表",
    ),
    _f(
        "shortlist.name",
        "L1",
        "stocks.name(铁律12 name verify)",
        "票名(防 reverse-prove 幻觉)",
        "中文名",
        _SURFACE,
        "空串",
    ),
    _f(
        "shortlist.sources",
        "L1",
        "evidence_pack_render 五源机械汇入",
        "它凭什么进入围名单",
        "标签列表",
        _SURFACE,
        "不入表(无源即不入围)",
        gate_role="gate",
    ),
    # ⭐ v6-C 闸门 18 语义翻转(2026-08-27 拍板 #3 · E 组 data_quality_tier 裁定件):
    #   `gate` 从 **L3(LLM 档案终审)** 降为 **L1 机械红旗的展示文案**,判定位另立 `rf_ok`。
    #   这一改同时消掉了本表长期挂着的那条自指违规:旧 gate 是「L3 且 gate_role=gate」⇒
    #   触犯铁律①「L3 不得单独作为闸门」(`l3_sole_gates()` 一直在报它)。
    #   现在闸的输入是全市场每日机械计算的 redflag_daily,**不再有 LLM 判断进闸**。
    _f(
        "shortlist.gate",
        "L1",
        "redflag_daily(每日全市场机械红旗 · severity/state 三态)",
        "红旗门状态的**卡面文案**(判定读 rf_ok,不解析本串)",
        "红旗✓ / 红旗✓(advN须答) / 红旗✗:<flag_id> / 红旗缺数 / 红旗批过期 / 红旗读取失败",
        _SURFACE,
        "『红旗读取失败』(如实报,不假装清洁)",
        gate_role="display",
        falsifiable_by=(
            "hard 旗命中的票此后 60 日 t20_alpha 显著为正(误杀);"
            "或红旗全绿的票命中客观雷(ST/立案/质押爆)的比率显著高于命中组"
        ),
        notes=(
            "🔴 文案 ≠ 判据:调用方一律读 `rf_ok`(稳定布尔),**不许 `in` 匹配本串** —— "
            "#120 实证:旧码用 `gate == '过门'` 做资格判定,文案一改 RR/size_hint 全灭、"
            "core 轨整条不带电。判据单一真相 = `src.db.redflag_gate.redflag_verdict`"
        ),
    ),
    _f(
        "shortlist.rf_ok",
        "L1",
        "redflag_gate.redflag_verdict(hard 全 pass ⇒ True)",
        "这一行**够不够格进买入闸**(结构化判定位)",
        "True / False",
        _SURFACE,
        "False(读不到红旗 = 不可下注 · 三态铁规:缺数不折叠成 pass)",
        gate_role="gate",
        falsifiable_by=(
            "rf_ok=False 的票此后 60 日 t20_alpha 显著为正(机械门误杀);"
            "或 rf_ok=True 组的踩雷率不低于 False 组(那说明红旗判据没有分辨力)"
        ),
        notes=(
            "闸门 18 / 哨兵 provisional 激活核 / F0 渲染**同一判据**(ISSUE-0815X 疫苗:"
            "同概念两份实现会让提名侧提一只闸随后硬拒的票,且看不出是谁错)"
        ),
    ),
    _f(
        "shortlist.bands",
        "L1",
        "evidence_pack_render.compute_window_bands",
        "两档窗口各自的 RR / 保本胜率 / 止损宽度 / 目标权重(**F0 一档都不挑**)",
        "{short|mid: {...}} JSONB",
        _SURFACE,
        "某档为空 ⇒ 该档 RR 算不出(目标缺/已越过/无 ATR)· 卡面显 `—`,不折叠",
        gate_role="input",
        notes=(
            "🔴 为什么是多档不是一个数:F0 不知道 T,而止损 k / RR 线**依赖 T**"
            " ⇒ 给一个数就必须先假设一个 T,而假设 T 就是赋轨的另一种写法(DEC-203 §3.6 病根)。 "
            "🔴 DEC-214 C-1:长档(T≥41)退役 ⇒ 两档;单只上限已拉平为单值、分带信封已删,"
            "两档之间只剩止损 k 与 RR 线的差别。"
            "`record_decision._attach_size_hint` 按 `realize_window_td` 取档做机械权重对照。"
        ),
    ),
    _f(
        "shortlist.realize_window_td",
        "L3",
        "decisions(该 code 当前在途买入决策)· **回填,不是 F0 判断**",
        "这票已有一笔在跑的承诺:几天内兑现",
        "整数 ≥1 · None = 当前无在途承诺",
        _SURFACE,
        "None ⇒ 无在途承诺(**不是「没承诺过」,是当前没有在跑的**)",
        l3_kind="llm",
        falsifiable_by="见 decisions.realize_window_td(承诺命中率喂 winrate_strata)",
        notes=(
            "🔴 **F0 结构上填不出自己的窗口** —— 0176 给本表加这三列时语义写反了,"
            "0177 已订正为「在途承诺回填」。它的用途是让庭一眼看见「同一只票已有一个承诺」,"
            "避免两个互相矛盾的窗口挂在同一只票上(兑现窗到期处置会按两套规则处置它)。"
        ),
    ),
    _f(
        "shortlist.realize_basis",
        "L3",
        "decisions(该 code 当前在途买入决策)· **回填,不是 F0 判断**",
        "那笔在途承诺靠谁来推(四类催化剂之一)",
        "earnings_window / chain_leadlag / capital_accumulation / theme_ignition / None",
        _SURFACE + ("evidence_pack_render._basis_exposure_lines(按 basis 看集中度)",),
        "None ⇒ 无在途承诺",
        l3_kind="llm",
        falsifiable_by="见 decisions.realize_basis",
        notes=(
            "🔴 集中度按它看(DEC-203 §3.3):三笔同靠 `theme_ignition` 的单**风险相关**"
            "(同一波退潮一起死),旧三轨捕捉不到。**不拍 cap** —— 占比上卡面,裁量交裁决庭"
            "(同 `SAME_INDUSTRY_CAP` 先例:拍一个数 = 开新怯懦闸)。"
        ),
    ),
    _f(
        "shortlist.realize_deadline",
        "L1",
        "decisions.realize_deadline(trading_days 派生)· **回填,不是 F0 判断**",
        "那笔在途承诺哪天到期",
        "date · None = 无在途承诺",
        _SURFACE,
        "None ⇒ 无在途承诺",
        falsifiable_by="见 decisions.realize_deadline(到期后处置由 plan_sweep 按 basis 分流)",
    ),
    _f(
        "shortlist.realize_clues",
        "L1",
        "earnings_forecast / active_directions.key_stocks + daily_quotes / "
        "chip_cost_tushare_daily + ifind_individual_capital_flow_daily / "
        "limit_list_daily + t1_qualifier_daily",
        "四类兑现依据的**可核对读数**(几天后 / 已动几天 / 获利盘% / 第几板)",
        "{earnings|chain|capital|ignition: {...}} JSONB",
        _SURFACE,
        "某类缺 ⇒ 卡面显 `—`(**缺位可见**,不静默省略)",
        notes=(
            "🔴 **线索 ≠ 依据**:从读数推出 `realize_basis` 是判断,归庭。"
            "四类词表 = DEC-119 门槛① 原文的四类催化剂,不是新造的。"
        ),
    ),
    _f(
        "shortlist.friction_share_pct",
        "L1",
        "realization.friction_share_of_target(双边显性费用 / 目标毛收益)",
        "摩擦吃掉目标收益的百分之几(**只上卡面,不进 RR 公式**)",
        "0-100 的百分数",
        _SURFACE,
        "None ⇒ 目标价缺或目标 ≤ 入场(算不出)",
        notes=(
            "2026-08-15「RR 三价不加摩擦」拍板不推翻;但目标频率从 ~12 次/年 提到 ~50 次/年 ⇒ "
            "年化摩擦从约 2.4% 变约 10%,而短窗口的线只有 1.5(DEC-203 §2)。"
        ),
    ),
    _f(
        "shortlist.industry",
        "L2",
        "sw_industry_member 申万 L3(档案 industry_override 可覆盖)· 出口 src/core/industry.py",
        "这票**按主营**属于哪个行业(闸门分母用的那一个)",
        "申万 L3 行业名(L3 缺位退 L2)",
        _SURFACE,
        "None ⇒ 如实报『不知道』,**不用证监会门类顶**(那个把沪电/胜宏/旭创/某股/某股归成一类)",
        gate_role="input",
        notes=(
            "🔴 **用户2026-08-16 口径**:行业归属按**主营**(客观·稳定·做闸门分母),"
            "叙事标签 `direction_key` 按产业链故事(主观·易变·做机会发现)——**两根轴分开**。"
            "反例 XXXXXX 某股:主营环境监测(L3 环保设备Ⅲ),thesis 是算力租赁估值切换,"
            "两个都对,因为回答的不是同一个问题。"
            "真核覆盖:持仓+key_stocks+候选池 **270/270 = 100%**;F0 65 行**零 unknown**。"
        ),
    ),
    _f(
        "shortlist.industry_basis",
        "L1",
        "src/core/industry.py::resolve",
        "这个行业是哪来的",
        "sw_l3 / sw_l2 / unknown",
        _SURFACE,
        "'unknown'",
        notes="DEC-218 6-C:档案行业覆盖(`dossier_override`)随档案家族退役,只剩申万口径",
    ),
    _f(
        "shortlist.same_industry_pct",
        "L1",
        "holdings × industry.resolve 汇总",
        "该票所属行业**已经**占了多少仓位",
        "0-1 小数",
        _SURFACE,
        "0.0",
        gate_role="input",
        notes=(
            "🔴 它是 `compute_position_size` 的 `same_chain_pct` 入参 —— 那个插座自 DEC-181 建好起"
            "**从没有调用方传过值**,集中度夹取一直是死代码。本批首次真传值。"
            "⚠️ `chain_cap` 仍为 **None(不夹)**:定值需「行业集中度 vs 后续回撤」的分布,"
            "而当前持仓 3 只各在不同 L3,给不出分布 ⇒ 拍一个数 = 开一个新的怯懦闸"
            "(DEC-183 刚移除同型的)。占比上卡面,裁量交裁决庭(人在环中)。"
        ),
    ),
    _f(
        "shortlist.breakeven_p",
        "L1",
        "expected_value.breakeven_p_from_rr = 1/(1+RR)(DEC-198 起 · 与 loss/(win+loss) 恒等)",
        "**保本胜率** —— 这笔需要多高胜率才不亏(几何闸时代的卡面主展示)",
        "概率 0-1",
        _SURFACE,
        "None ⇒ RR 算不出(与 rr 同步缺位)",
        gate_role="display",
        notes=(
            "🔴 **它是恒等式不是估计**:赔率是我们自己放的(止损放哪/目标放哪),"
            "保本胜率是几何算出来的。DEC-198 起逐票逐价(旧全轨常数问题不复存在)。"
            "「我们能不能达到这个胜率」的判断权在庭 —— 卡面只给零线,不给答案。"
        ),
    ),
    _f(
        "shortlist.rr",
        "L3",
        "expected_value.rr_from_prices(entry_ref, entry_ref×(1−stop_distance_pct/100), target_ref)",
        "**这一笔的盈亏比** —— 赚一段的空间是亏一段的几倍(只印卡面与兑现腿 · DEC-218 D7)",
        "倍数(2.5 = 目标距离是止损距离的 2.5 倍)· 保本胜率 = 1/(1+RR) 同印卡面",
        _SURFACE,
        "None ⇒ 三价不全(目标缺/已越过/无 ATR)⇒ 卡面印空 · **不影响资格与仓位**(「rr 缺 ⇒ fallback」随 D7 删)",
        gate_role="display",
        varies_by_row="rr_basis",
        l3_kind="llm",
        falsifiable_by=(
            "holding_cycles 实测 RR(赢均/亏均)长期显著低于卡面 RR ⇒ 线上挂的目标/止损"
            "与实际兑现有系统性落差(卖早/止损被穿/目标定虚 · 复盘官归因)"
        ),
        notes=(
            "🔴 **不是闸也不是排序键**(DEC-218 D7 · 几何闸 `rr_gate` 已删):2026-09-18 前本行仍标"
            " `gate_role=gate` + 分轨线 ⇒ `l3_sole_gates()` 在 18:20 日报报一条已不存在的冲突。"
            " 三价全真实价格,逐票逐价有分辨率(DEC-198 · 旧 EV 22 行只有 2 个不同值)。"
            "目标价继承其来源层的可信度(方向地图目标 = 周研判断)⇒ L3。"
        ),
    ),
    _f(
        "shortlist.rr_basis",
        "L1",
        "evidence_pack_render.rr_target_ref(逐行判定)",
        "RR 的目标价是哪来的 / 算不出时是缺数据还是有结论",
        "direction_target / anchor_mid / target_reached / above_mid / none…",
        _SURFACE,
        "'none'",
        notes=(
            "DEC-198 · `target_reached`/`above_mid` 是**结论**(今天不在可下注几何上),"
            "`none`/`no_anchor` 才是**缺数据** —— 与 core_anchor_state 同族语义。"
        ),
    ),
    _f(
        "shortlist.entry_ref",
        "L1",
        "daily_quotes 当日收盘",
        "RR 复算的入场参考价",
        "元",
        _SURFACE,
        "None ⇒ 当日无收盘价",
        notes="DEC-198 · RR 三价之一(stop 由 entry_ref×(1−stop_distance_pct/100) 复算,不建列)",
    ),
    _f(
        "shortlist.px_basis",
        "L1",
        "evidence_pack_render.build_shortlist(逐行判定)",
        "`entry_ref` 是从证据包深页来的,还是从行情表兜底来的",
        "pack / quotes / none",
        _SURFACE,
        "None ⇒ 口径切换日(0202)之前写入的历史行",
        notes=(
            "DEC-208 ① · **几何与证据包解耦的降级留痕**。`quotes` = 几何齐全但"
            "**这只票没有七段深页**(几乎一定是研判场当晚新深研出来的:20:08 建包时它还不在"
            "`key_stocks` 里)⇒ 卡面标 `📄缺`,而 **`📄缺` 本身不构成落选理由** ——"
            "那是我们自己的时序,不是这只票的属性。"
            "🔴 它同时是防复发自检 `ops_digest.read_mainline_geometry_gap` 的第二层判据:"
            "只看 `entry_ref IS NULL` 会变恒绿(解耦后它几乎恒 0),"
            "`quotes` 的只数才反映「重建那一半(②)有没有在干活」。"
        ),
    ),
    _f(
        "shortlist.fund_z",
        "L1",
        "redflag_daily.swing_fund_leg_mkt(tushare 全市场 · 主力=超大+大 · 20 行窗 z vs 自身全历史基线)",
        "这只票的主力资金异动强度是多少(**事实,不是入围理由**)",
        "z 分数(带符号 · 无量纲)",
        _SURFACE,
        "None ⇒ 该票当日无读数或整源缺位(**不印 0** —— 「没读到」与「z=0」是两件事)",
        # 🔴 DEC-212 §1.1 / DEC-210 E-1(2026-09-02用户拍板)· `gate_role` 只能是 display:
        #    它 2026-09-02 前是 F0 第九个**入围源**(打「资金z证据」标 ⇒ 那票进 F0),
        #    现退成事实印在「资金角色·基因·资金z」格。**印它 ≠ 用它**。
        gate_role="display",
        notes=(
            "**纯展示字段,不落 `shortlist_daily`**(源在 `redflag_daily`,可精确复算 · "
            "同 `campaign_gene` 先例)。🔴 DEC-212 §1.1:资金流退出「方向依据」——"
            "它**不给入围权、不进排序、不豁免位置折价、不进任何闸**。"
            "依据:资金 z 在 117k 标的日 1/5/10/20 日窗零增量;"
            "`corr(main_net_inflow_pct, 当日涨跌)=+0.354` vs `corr(…, 次日涨跌)=+0.0085` "
            "(n=351,429)= **同期镜像**;交叉 pre5 后被价格位置完全吸收"
            "(同 pre5 桶内 z 落差 <5pp / 同 z 桶内 pre5 落差 20~25pp)。"
            "⚠️ **翻案门(不是上线前置门 · 铁律 42/44 共同声明)**:上面那组数字是**已经花了 "
            "351,429 个标的日得到的否决结论**,要把它变回入围或方向依据,得拿出能推翻"
            "「同期镜像」的反证(EOD 主力净流入与当日 ρ 0.354 · 次日 0.0085)。⚠️ 它拦的是**推翻旧结论**,"
            "不是拦新东西上线 —— 新读数一律直接上线走三件套。"
            "口径:主力 = **超大+大**,不是 `main_net_inflow` 源值(单一真相 `src.core.capital_flow`);"
            "数据龄闸 `_FUND_Z_MAX_AGE_TD` 交易日(过期的资金异动不是弱证据是错证据)。"
        ),
    ),
    _f(
        "shortlist.campaign_gene",
        "L1",
        "active_directions.key_stocks[].campaign_role + t1_gene_daily(全市场)",
        "这条链的**钱**在谁身上表达 + 该票的游资拉板基因(流通盘/封板成本/最高连板/上压)",
        "文本(角色 + 事实串)",
        _SURFACE,
        "'—' ⇒ 无 campaign_role 且无基因行",
        notes=(
            "DEC-208 · **纯展示字段,不落 `shortlist_daily`**(源在 `active_directions` 与 "
            "`t1_gene_daily`,可精确复算 —— 建列 = 复制数字会漂,同 `breakeven_p` 先例)。"
            "🔴 `link_role` 答「它在链上哪个环节」,`campaign_role` 答「钱在谁身上」——"
            "**两个正交问题,而此前只有前者上过桌**(它唯一的读方还把它冒充成 link_role "
            "写进账本)。⚠️ **只摆事实不打分**:谁是游资载体是判断,归研判场与庭。"
            "上方压力 ≡ 100−winner_rate **现算**(0204 撤了那一列)。"
        ),
    ),
    _f(
        "shortlist.consistency",
        "L1",
        "D0 读数(获利 / 筹宽 / 筹码日)+ t1_gene_daily(流通 / 封板成本 / 基因日)+ 包日",
        "包内自洽核的原始数:同票同量拿去与方向内点火榜那一行比(`analytics.pack_consistency`)",
        "dict(原始数 + 各自数据日)",
        _SURFACE,
        "缺键 = 该源无读数(自洽核对缺的那一项不判不一致)",
        gate_role="display",
        notes=(
            "A4(`#632` · 2026-09-17)· **纯展示原料,不落 `shortlist_daily`,不上卡面** —— 卡面只印比对结果"
            "(两页尾各一块 `⚠️包内不一致[…]`)。存原始数而不解析文案:文案改一个字就会让比对静默失效。"
        ),
    ),
    _f(
        "shortlist.cycle_reading",
        "L1",
        "src.analytics.cycle_readings(10 源批量:hot_rank / margin / limit_list / hot_money+trader_stats / "
        "ifind 资金 / shareholders / chip / daily_quotes_qfq 箱体与 20d额比 / research_reports / 调研两表 + EntryContext · "
        "口径与标签单一真相 src.core.reading_calibers)",
        "D0「拥挤与派发读数」一行:人气 / 融资 / 连板·14d炸板N日 / 游资出口 / 主力5d(超大+大)派发 / 户数趋势 / 获利筹宽 / 箱体·20d额比 / "
        "研报调研密度 / 距点火 pre5 pre20 —— **段是 LLM 判断,这行只是依据的原料**",
        "文本(缺项不印)",
        _SURFACE,
        "'读数缺位' ⇒ 十源全无该票行;'🔴读数取数失败' ⇒ 整列取数炸了(注记同步标红);'源缺:…' 段 ⇒ 逐源失败",
        gate_role="display",
        notes=(
            "DEC-218 D0(2026-09-04 · 步 9b)· **纯展示字段,不落 `shortlist_daily`**(十源全可精确复算 · "
            "同 `campaign_gene` 先例)。🔴 **不设阈值、不上色、不给结论**:与 DEC-212 §1.5 边界同款 —— "
            "这是票级读数 + LLM 判断,不是相位机、不是乘数;每票的 `cycle_phase` 由庭答(必答判断不是闸 · "
            "只有 `distribute` 禁新买 · DEC-287 E-1),依据 ≥2 条从这里取。同一行还印在方向内点火榜 / 持仓页,"
            "方向页印按 key_stocks 聚合的方向级读数(人气均 / 融资中位 / 派发日均)。"
        ),
    ),
    # ── 🔴 DEC-212 §1.4 / PLAN 3.7(2026-09-03)· 追高闸的卡面七件 ──────────────
    #   判据单一真相 `src.db.ignition`(闸 / 卡面 / strata 尺子共用同一条边界)。
    #   七个字段**全是纯展示**:不落 `shortlist_daily`(`_flatten` 不取),
    #   源在 `daily_quotes_qfq` + `trigger_ledger` 两处,可精确复算(同 `campaign_gene` 先例)。
    #   🔴 **只印不落选**(DEC-210 E-4):没有任何一个消费方可以拿它们当过滤条件或压仓位。
    _f(
        "shortlist.chase",
        "L1",
        "src.db.ignition.chase_level(pre5 / pre20 / 距点火位 · 判据 PREREG-D1)",
        "这票**已经涨了多少** —— 买入侧全史最强的单一预测量,而此前裁决链上没有一道闸读它",
        "枚举(🔴追高 / 🟡已涨 / ⚪常态 / —未判)",
        _SURFACE,
        "'—未判' ⇒ pre5 / pre20 / 点火位三项均缺(判不出 ≠ 常态 · 留白不许折成中性)",
        notes=(
            "实证 lane-L11 F-01(97 笔系统买入):pre5 >+15% 桶 t20 alpha **N / win 10%**,"
            "<−5% 桶 **+10.1% / win 76%**(差 26.6pp > MDE 17.1);pre20 与 t20 ρ=−0.45。"
            "🔴 **只印不落选**:追高票照样在名单上、照样可裁;它是**必答读数**"
            "(腿不因追高降级 · 腿型跟一致看多形态走 · DEC-298 R-2 / DEC-300 B-1),不是被删掉(哲学 7)。"
            "写入侧的对应物 = `record_decision` 闸门 20(系统买入建议缺反证即拒收 · 成交回报 / 做T /用户单只记账 · DEC-298)。"
        ),
    ),
    _f(
        "shortlist.chase_why",
        "L1",
        "src.db.ignition.chase_level 的逐条命中理由",
        "为什么是这个颜色 —— 三条判据(pre5 / pre20 / 已离开点火位)对应的处置并不相同",
        "字符串列表",
        _SURFACE,
        "[] ⇒ ⚪常态(没有任何一条命中)",
    ),
    _f(
        "shortlist.pre5_pct",
        "L1",
        "daily_quotes_qfq 最新收盘 / 5 个交易日前收盘 − 1(**前复权**)",
        "买前 5 日涨幅 —— 追高闸主判据,同时是 strata `pre5_bucket` 的输入",
        "百分点(+16.0 = 涨 16%)",
        _SURFACE,
        "None ⇒ 复权因子未回填或不足 5 根(**禁 COALESCE 回原价** · A 轮 W2-C 口径)",
    ),
    _f(
        "shortlist.pre20_pct",
        "L1",
        "daily_quotes_qfq 最新收盘 / 20 个交易日前收盘 − 1(**前复权**)",
        "买前 20 日涨幅 —— 与 t20 alpha ρ=−0.45,是四个窗里相关最强的",
        "百分点",
        _SURFACE,
        "None ⇒ 同 pre5_pct",
    ),
    _f(
        "shortlist.dist_ignition_td",
        "L1",
        "src.db.ignition.detect_ignition(60 交易日窗内最近一次点火)",
        "距最近一次点火几个交易日 —— 进场资格的**时点**维",
        "交易日数(0 = 今天点的火)",
        _SURFACE,
        "None ⇒ 窗内无点火(**不是「距点火很远」**:审计里从没点过火那一桶 t20 +10.0 / win 65%,"
        "是全表最好的一桶;折成大数值会读成最差的一桶)",
        notes="桶边界 {0~3, 4~10, 11~20, >20} 由 PREREG-D5 §8⑤ 写死,与 strata 同一份常量",
    ),
    _f(
        "shortlist.price_vs_ignition_pct",
        "L1",
        "现价 / 点火日收盘 − 1(两端都拿得到复权价时用复权对,否则退原价对)",
        "现价**离开点火位**多少 —— 进场资格的**位置**维(超板幅即 🔴追高第三条)",
        "百分点",
        _SURFACE,
        "None ⇒ 无点火位或两端价都缺",
        notes=(
            "🔴 优先复权对:两日之间若发生除权,原价对会把机械下调读成「跌回点火位了」"
            "(白送一个不追高的结论)· 用了哪一对由 `EntryContext.price_vs_ignition_basis` 带出"
        ),
    ),
    _f(
        "shortlist.ignition_source",
        "L1",
        "src.db.ignition.IGNITION_DRIVING_SOURCES(四值 · 同日多源按元组序取标签)",
        "这次点火是**哪一类** —— `direction_delta` 已不驱动本键(W1-1),只在 `by_source` 并列;"
        "`anchor_reached` = 研究锚位到价日(DEC-229 ② · 2026-09-16)",
        "枚举(first_board / volume_breakout / catalyst_landed / anchor_reached)",
        _SURFACE,
        "None ⇒ 窗内无点火",
        notes=(
            "总控 2026-09-03 裁:必须可分辨。`direction_delta` = 方向图上记了一条新证据的那天,"
            "**不是这只票的点火日** —— W1-1(2026-09-11 · #561)起它只并列落 `by_source`,"
            "不再夺 `ignition_date` / `dist_td`(此前昨夜研判过的方向每只 key_stock 次日都印 0td)。"
            "卡面一字标:板 / 量 / 催(δ 只留在 by_source 图例)。"
        ),
    ),
    _f(
        "shortlist.target_ref",
        "L3",
        "active_directions.key_stocks[].target_price(方向地图 · 档案锚已随 DEC-218 6-C 退役)",
        "RR 复算的目标价快照",
        "元",
        _SURFACE,
        "None ⇒ 方向地图无目标价(点火席行走机械板幅目标)",
        l3_kind="llm",
        falsifiable_by=(
            "该票后续 60 交易日最高价系统性够不到 target_ref(如 p75 兑现率 <30%)"
            "⇒ 目标价源(周研/深研)在定虚价 · 与 shortlist.rr 的 falsifiable_by 同源"
        ),
        notes="DEC-198 · 不落库就复算不回来(方向地图周研更新会覆盖历史值)",
    ),
    _f(
        "shortlist.anchor_disclosure",
        "L1",
        "analytics.four_price_readings.anchor_vs_disclosures(key_stocks[].anchor_as_of vs "
        "earnings_forecast / earnings_express / financial_statements 最近公告日)",
        "目标价(方向地图四价)的锚日是否**严格早于**该票最近一次业绩预告 / 快报 / 定期报告 —— "
        "锚的利润分母可能还是披露前的",
        "文本 `📢锚@MM-DD<预告@MM-DD`",
        _SURFACE,
        "None ⇒ 目标价不来自方向地图 / 锚日戳缺 / 锚日不早于任何披露;披露表取数失败另在 notes 拉红",
        gate_role="display",
        notes=(
            "ISSUE-0823C(2026-09-18)· **纯展示字段,不落 `shortlist_daily`,不进 RR / 仓位 / 排序、不是闸**"
            "(DEC-227 证据不设闸)。F0 目标价格并印,资金角色格锚日标签同源并印 `📢锚早于预告@MM-DD`;"
            "方向页四价格印 📢 并有全量汇总行。XXXXXX 实证:预告后旧锚 PE 恰贴现价 PE ⇒ 「距锚很近」假信号。"
        ),
    ),
    _f(
        "shortlist.sys_eps_lone_fy",
        "L3",
        "active_directions.key_stocks[].system_eps_forward.fy(重研位估值建模 · 每只 key_stock 各一份 · DEC-144 票级)",
        "券商同财年覆盖 <3 家的票:F0 并印的系统自测 PE 对应哪个财年",
        "财年整数(如 2027)",
        _SURFACE,
        "None ⇒ 券商覆盖 ≥3 家(双栏归 seg5)/ 该票无票级 system_eps_forward(seg5 印「无系统自测」)",
        l3_kind="llm",
        falsifiable_by=(
            "影子对账 `eps_shadow_ledger` matured ≥5 行后 system base vs 实际偏差均值系统性 >±20% "
            "⇒ 系统自测方法有偏(DEC-144 §5 ② 信心计)"
        ),
        gate_role="display",
        notes=(
            "DEC-144 票级接全(2026-09-18)· **纯展示字段,不落 `shortlist_daily`,不进 RR / 仓位 / 排序,不是闸**"
            "(§5「system_eps 永不进自动数值项」)。与 sys_eps_lone_pe 成对。"
        ),
    ),
    _f(
        "shortlist.sys_eps_lone_pe",
        "L3",
        "evidence_pack_render.build_shortlist:当日收盘 ÷ key_stocks[].system_eps_forward.eps.base(仅券商同财年覆盖 <3 家的票)",
        "F0 目标价格并印的「系统自测·孤证」隐含 PE —— 让庭看见系统自己的分母,而不是拿它当目标价的分子分母",
        "倍(1 位小数)",
        _SURFACE,
        "None ⇒ 同 sys_eps_lone_fy(覆盖足 / 无票级数 / base ≤0 / 无收盘价)",
        l3_kind="llm",
        falsifiable_by=(
            "同 sys_eps_lone_fy:影子对账 matured ≥5 行后 system base 偏差系统性 >±20% ⇒ 这个 PE 的分母有偏"
        ),
        gate_role="display",
        notes=(
            "DEC-144 票级接全(2026-09-18)· 卡面 `系统自测27E PE20.0(孤证·永不进RR)` · **纯展示,不落库、不进 RR / 排序**;"
            "券商覆盖 ≥3 家的票不印(双栏归 seg5 `forward_valuation.system_eps`)。"
        ),
    ),
    _f(
        "shortlist.atr20_pct",
        "L1",
        "analytics.volatility.atr_pct(daily_quotes_qfq 近 25 根 · DEC-212 §1.6 前复权)",
        "这只票日常波动多大 —— **止损宽度与仓位的共同分母**",
        "百分数(8.33 = 平均每日真实波幅 8.33%)",
        _SURFACE,
        "None ⇒ 止损走偏宽兜底(STOP_FLOOR_FALLBACK_PCT)、仓位按兜底止损宽度以损定仓(降级看得见 · 凯利已随 DEC-198 退役)",
        gate_role="input",
        notes=(
            "⚠️ 口径 = ATR(含跳空)不是收益标准差 —— A 股一字板/跳空正是止损被瞬间穿透的主要形态。"
            "(做T 可行性地板已随 DEC-218 D5 做T 子系统删除,别把它造回来。)"
        ),
    ),
    _f(
        "shortlist.stop_distance_pct",
        "L1",
        "`volatility.STOP_FLOOR_ATR_K`(单值 · DEC-214 C-1 起不分轨)× atr20_pct",
        "止损该放多宽 —— **它现在是仓位的分母,不是一个展示项**",
        "百分数(16.66 = 入场价下方 16.66%)",
        _SURFACE,
        "None ⇒ 算不出止损宽度 ⇒ `_fail('stop_unavailable')` 走 fallback 顶"
        "(⚠️ 原文写「退回凯利主算法」· **凯利已随 DEC-198 退役**,那条 fallback 路径不存在)",
        gate_role="input",
        notes=(
            "🔴 **DEC-193 P3 之后,决定仓位的就是它**(`仓位 = 单笔风险预算 ÷ 它`)。"
            "施工中真跑当场发现它此前**只是局部变量,卡面与库里都没有** ⇒ "
            "「这只票为什么是这个仓位」事后答不出。**看不见的分母 = 不可复算的结论。**"
            " ⚠️ 与预案落库的止损下限闸(`trade_plan_tools._stop_with_vol_floor`)**同一把尺子**,"
            "两处必须同源,否则卡面算的仓位与真正挂上去的止损会对不上。"
        ),
    ),
    _f(
        "shortlist.mcap_odds_factor",
        "L1",
        "expected_value.mcap_win_factor(evidence_pack_render 传总市值)",
        "市值 → 仓位折价系数(DEC-197 G1 改道 size 侧 · DEC-214 起不再按轨分叉)",
        "恒 1.0(DEC-272 ⑧ · 2026-10-07 起阶梯清空 · 原 0.85 / 0.5 两档撤销)",
        _SURFACE,
        "1.0(缺市值不折 —— 不惩罚缺数据)",
        gate_role="input",  # DEC-197 G1/DEC-198:只进 size_discount 压仓位(U3 位置折价自 DEC-314 A-3 起只印不乘)· 不进 RR 资格
        falsifiable_by=(
            "全市场首板 / 放量突破按市值档的单位风险收益(2×ATR 止损口径 R 倍数):某档相对 <1000 亿"
            "显著为负(CI 不含 0 · 两年同号)⇒ 翻案门重议;不拿本系统分层胜率回填(DEC-272 ①)"
        ),
        notes=(
            "🔴 DEC-272 ⑧(2026-10-07用户拍板取消):全市场 9.9 万笔事件 1000~3000 亿 +0.07R / +0.03R 跨 0、"
            "≥3000 亿突破 +0.30R 三年同号、任何环境切片无大票显著更差 ⇒ 下面那组自家小样本依据被推翻。原依据:"
            "2026-08-19用户拍板(议题2 · AUDIT-2026-08-19)· 依据 = 我们自己的买入决策"
            "按决策日总市值分桶:>3000 亿 n=33 · t20 胜率 **18.2%** · 平均 alpha **−10.01pp**"
            "(11/12 只票为负,非单票支配);1000-3000 亿 n=29 平(+0.30/41.4%)⇒ 轻折;"
            "300-1000 亿最好(+15.16/64.5%)⇒ 不折。"
            " 🔴 **否掉的方案:硬闸「≤1000 亿才许首建」** —— 1000-3000 亿桶不差(闸切错位置)"
            "+ 与哲学第 7 条 swing「不限市值」正面冲突 + 固定绝对数字闸的牛熊脆弱性。"
            " (原 core 豁免「锚已隐含市值 ⇒ 再折 = 折两次」随 DEC-214 core 退出下注层删。)"
            " ⚠️ DEC-198:折价只压仓位不进 RR(当时与 U3 位置折价同形制 · U3 自 DEC-314 A-3 起只印不乘;「反向证据门按 RR≥轨道线判达标」随 DEC-218 D7 退役)。"
        ),
    ),
    _f(
        "shortlist.d",
        "L1",
        "record_decision._position_discount_factor(纯价格函数 · 单一真相)",
        "现在这个位置追进去要打几折",
        "0-1 折价系数",
        _SURFACE,
        "1.0(不折价)",
        gate_role="input",
    ),
    _f(
        "shortlist.size_hint",
        "L3",
        "position_sizing.compute_position_size(风险预算÷止损宽度 · DEC-193 P3 主算法)",
        "建议目标权重(无偏最优 · 哲学第7条第4款)",
        "0-1 权重",
        _SURFACE + (_RECORD,),
        "None ⇒ fallback≤3% 且 sizing_basis='fallback'(可度量的降级)",
        gate_role="input",
        l3_kind="llm",
        falsifiable_by="按 size_hint 加权的组合,其风险调整后收益不优于等权 ⇒ 该 hint 无价值",
        notes=(
            "函数签名里没有任何执行侧入参(DEC-181 结构性保证)。"
            "DEC-218 D7 起前置只剩「止损宽度缺 ⇒ fallback」一道(几何闸 RR≥轨道线已删),主算法不变;"
            "**逐票分辨率来自止损宽度(ATR)与 RR** —— 旧轨级常数问题(9 行全 0.7%)"
            "已随 DEC-193 主算法 + DEC-198 几何量双双解除。"
        ),
    ),
    _f(
        "shortlist.sizing_basis",
        "L1",
        "position_sizing 返回",
        "这个权重是算出来的还是降级来的",
        "computed / fallback",
        _SURFACE + (_RECORD,),
        "None",
    ),
    _f(
        "shortlist.sizing_reason",
        "L1",
        "position_sizing 返回(PositionSizeResult.reason)",
        "这个权重处于什么状态",
        "computed / rr_below_line / rr_unavailable / stop_unavailable / compute_error"
        "(旧行:no_edge / ev_not_positive / prob_unavailable / odds_unavailable)",
        _SURFACE,
        "None",
        notes=(
            "⚠️ 0139 前**没有这一列**,而 `sizing_binding` 被误赋了本值 ⇒ 卡面「依据」列"
            "08-14 那 9 行全显 'computed'(什么也没说)。两个量各占一列后,"
            "reason 答『什么状态』· binding 答『谁夹的』。DEC-198 起枚举换成 RR 值域(几何闸 DEC-218 D7 已删 · `rr_below_line` 只出现在旧行)。"
        ),
    ),
    _f(
        "shortlist.sizing_binding",
        "L1",
        "position_sizing 返回(PositionSizeResult.binding_constraint)",
        "是哪一条约束定了这个权重",
        "risk_budget(没被夹)/ single_cap / headroom / concentration"
        "(旧行:kelly / no_edge / ev_gate / track_cap / rr_gate)",
        _SURFACE + (_RECORD,),
        "None",
        notes=(
            "卡面『依据』列 · fallback 时显 fallback≤3%(原因取 sizing_reason)。"
            "🔴 `daily_council` spec 承诺「为什么只有这么多必须看得见」的**唯一载体**。"
        ),
    ),
    _f(
        "shortlist.is_holding",
        "L1",
        "holdings 表(closed_at IS NULL)",
        "这票现在是不是持仓",
        "bool · 卡面渲染为 ★",
        _SURFACE,
        "False",
        gate_role="input",
        notes="埋伏席位排除持仓票(批4-1)· 持仓走段1 持仓法庭全覆盖",
    ),
]


# 🔴 DEC-218 D2 / 6-C(2026-09-04):原第 2 段「覆盖档案」(`coverage_dossier.*` 登记 +
#   `_DOSSIER_CONSUMERS`)随档案家族退役整段删除;表冻结(§4.6)。
# ══════════════════════════════════════════════════════════════════════════
# 3 · 证据包七段(daily_council 逐票读的那批)
# ══════════════════════════════════════════════════════════════════════════
_PACK_CONSUMERS = (_COUNCIL, _SENTINEL, _TPLAN, _ENDGAME)


def _pack_l1(seg: str, fields: dict[str, tuple[str, str]], producer: str) -> list[FieldTier]:
    """批量登记一段里的 L1 字段(question, unit_domain)· 空值语义走该段 missing_semantics"""
    return [
        _f(
            f"pack.{seg}.{k}",
            "L1",
            producer,
            q,
            u,
            _PACK_CONSUMERS,
            f"见 pack.{seg}.missing_semantics(null=真没有 / zero=真是0)",
        )
        for k, (q, u) in fields.items()
    ]


_PACK: list[FieldTier] = [
    *_pack_l1(
        "seg1_price",
        {
            "close": ("收盘价", "元"),
            "turnover": ("换手率", "%"),
            "volume_ratio": ("量比", "倍"),
            "limit_status": ("涨跌停/连板结构", "平 / UN连 / D"),
            "turnover_f_pctile_60": ("换手 60 日分位", "0-1 小数"),
            "intraday_rhythm": ("日内低点时刻中位数", "{days_n, low_time_median}"),
        },
        "fetch_daily_quotes_eod + evidence_pack",
    ),
    *_pack_l1(
        "seg2_capital",
        {
            "main_net_1d": ("主力净流入(1日)", "元"),
            "main_net_5d": ("主力净流入(5日)", "元"),
            "main_pctile_60": ("主力净流入 60 日分位", "🔴 0-1 小数(不是 0-100)"),
            "margin": ("两融余额与变化", "元 / %"),
            "lhb_30d": ("30日龙虎榜次数与席位构成", "{cnt,last_net,seat_mix}"),
            "block_30d": ("30日大宗交易", "{cnt,amt,buyer_mix}"),
            "super_ratio": ("超大单占比", "0-1"),
            "concept_flow_top": ("所属概念资金", "亿元"),
        },
        "capital/LHB/block fetch jobs",
    ),
    _f(
        "pack.seg2_capital.consensus_rev",
        "L2",
        "tushare report_rc 逐份研报(DEC-177)",
        "券商一致预期在上修还是下修 · 谁先动的",
        "{up_n,down_n,orgs_n,first_up}",
        _PACK_CONSUMERS,
        "空 = 低覆盖小盘(结构性稀疏 · 本身即信号)或回补未到窗",
        gate_role="input",
        notes=(
            "🔴 **只进信息面与 LLM 判断输入,不进任何机械闸**(双集合检验未做 · MCP description 原话)。"
            "⚠️ **阶段 1 项3 的靶心**:送转未还原 ⇒ 已实证造成过一次错误减仓。"
        ),
    ),
    *_pack_l1(
        "seg3_chip",
        {
            "chip_width": ("筹码分布宽度((95−5)÷50 分位 · tushare 筹码 · 卡面印百分数)", "0-1"),
            "winner_rate": ("获利盘比例", "%"),
            "cost_vs_price": ("平均成本 vs 现价", "%"),
            "holder_trend_pct": ("股东户数趋势(基档 = 间隔 ≥30 天里离 60 天最近一档)", "%"),
            "chip_width_pctile_250": ("筹码宽度 250 日分位", "0-1"),
            "persona_label": ("筹码画像标签", "中文标签"),
            "persona_scores": ("五主体打分", "{nt,inst,quant,retail,hotmoney} 0-100"),
            "persona_coverage_n": ("画像覆盖到的主体数", "整数"),
        },
        "chip_persona(0-LLM 本地 job · 可复现)",
    ),
    _f(
        "pack.seg4_sentiment.phase",
        "L1",
        "sentiment_phase(五相状态机 · 0-LLM 本地 job)",
        "市场情绪处在哪一相",
        "ice/repair/ferment/climax/ebb 五相",
        _PACK_CONSUMERS,
        "None ⇒ 卡面少一个标签(**不改变任何计算**)",
        # 🔴 DEC-212 §1.5 / DEC-210 E-5(2026-09-02用户拍板)· `input` → `display`
        #    五相整套退成**显示标签**:不再调仓位 / 窗口 / 腿型 / 兑现窗。
        #    (更早 DEC-198 已撤「相位分档赔率」;E-5 撤的是剩下的仓位档与腿资格。)
        #    判定与 `sentiment_phase_daily` 表照旧生产 —— 撤的是消费方,不是数据。
        gate_role="display",
    ),
    _f(
        "pack.seg4_sentiment.hot_rank",
        "L2",
        "同花顺人气榜(alt-data)",
        "散户关注度排名",
        "名次(越小越热)",
        _PACK_CONSUMERS,
        "见 missing_semantics",
        notes="第三方口径 · 反向指标用法见 sentiment-style cluster",
    ),
    _f(
        "pack.seg4_sentiment.theme_link",
        "L2",
        "同花顺概念归属",
        "该票挂在哪个热题材上",
        "{name, hot_num}",
        _PACK_CONSUMERS,
        "None",
    ),
    _f(
        "pack.seg4_sentiment.phase_fit",
        "L1",
        "evidence_pack(硬编码占位)",
        "该票 setup 与当前相位的匹配度",
        "恒 null",
        _PACK_CONSUMERS,
        "恒 null · 渲染「桶维未建·批2增维后启用」",
        notes=(
            "⚠️ **非 bug,是诚实占位**(pending_work #98):三维联合桶 225 格 ÷ 现有样本 ≈ 5-6/格,"
            "样本严重不足。**别当缺陷去修。**"
        ),
    ),
    *_pack_l1(
        "seg5_valuation",
        {
            "pe_ttm": ("trailing 12 月市盈率", "倍"),
            "pb": ("市净率", "倍"),
            "pe_pctile_365": ("PE_TTM 365 日分位", "0-1 小数"),
            "pb_pctile_365": ("PB 365 日分位", "0-1 小数"),
            "ah_premium": ("AH 溢价", "%"),
            "anchor_age_days": ("估值锚落库至今天数", "天"),
            "anchor_stale_flag": ("估值锚是否过期", "bool"),
        },
        "tushare daily_basic(DEC-117 零反爬底座)",
    ),
    _f(
        "pack.seg5_valuation.sw_industry",
        "L2",
        "申万行业分类",
        "该票归哪个申万行业",
        "行业名",
        _PACK_CONSUMERS,
        "None",
    ),
    _f(
        "pack.seg5_valuation.sw_industry_pe",
        "L2",
        "申万行业估值(sw_industry_valuation)",
        "同业 PE 中枢",
        "倍",
        _PACK_CONSUMERS,
        "None",
        gate_role="input",
        notes=(
            "🔴 口径(DEC-230 D3-B):行业 PE = iFinD 个股时点 PE_TTM 的成分求和(Σ总市值 ÷ Σ盈利 · 行业整体亏损 ⇒ None),"
            "历史段 2024-01-02 起按当前成员回算。阶段 1 项5 的教训仍成立:"
            "⚠️ 「等 11 天换一个 60 日窗」与「现在补出 2.5 年」**不是精度差异,是语义差异**:"
            "60 日分位答的是「近三个月贵不贵」,而 core 轨动态估值退出尺子要的是"
            "「在它自己历史上贵不贵」。"
        ),
    ),
    _f(
        "pack.seg5_valuation.rel_premium_pct",
        "L2",
        "pe_ttm vs sw_industry_pe",
        "相对同业贵多少",
        "%",
        _PACK_CONSUMERS,
        "None",
        notes="派生自 L2 ⇒ 继承 L2",
    ),
    *_pack_l1(
        "seg6_calendar",
        {
            "recent_ann": ("近期公告", "标题列表"),
            "earnings_due": ("财报披露窗", "日期列表"),
            "unlock_next": ("下次解禁", "日期 + 比例"),
            "dividend_ex": ("除权除息", "日期"),
            "pledge_pct": ("控股股东质押比例", "%"),
            "pledge_warn": ("质押预警", "bool"),
            "survey_30d": ("30日机构调研次数", "次"),
        },
        "交易所公告 / 深证互动 / shareholder jobs",
    ),
    *_pack_l1(
        "seg7_history",
        {
            "pool_meta": ("在候选池待了多久 / 从哪进来", "{days,source,entry_stage}"),
            "footprint_score": (
                "建仓签名(DEC-263 · 1=true 0=false None=unknown · 旧早期足迹综合分已随池内停写退役)",
                "1 / 0 / None",
            ),
            "first_contact": ("是不是第一次看这票", "bool"),
        },
        "candidate_pool / stock_game_state_daily(建仓签名 · DEC-263)",
    ),
    _f(
        "pack.seg7_history.my_decisions",
        "L3",
        "decisions 表(历史 LLM 判断)",
        "我们以前对这票怎么判的",
        "决策摘要列表",
        _PACK_CONSUMERS,
        "空列表",
        l3_kind="llm",
        falsifiable_by="历史判断的 t20_alpha 与当前判断方向一致性(winrate_strata 已在度量)",
    ),
    _f(
        "pack.seg7_history.reflections_top3",
        "L3",
        "reflections 表(LLM 复盘)",
        "以前在这票上栽过什么跟头",
        "反思摘要列表",
        _PACK_CONSUMERS,
        "空列表",
        l3_kind="llm",
        falsifiable_by="引用了该反思的决策,其后续胜率不高于未引用组 ⇒ 该反思无用",
    ),
]


# 🔴 DEC-218 D9(2026-09-04):原第 4 段「学习闭环读数」(`model_calibration.*` /
#   `calibration_metrics_daily.bss` 五条登记)随校准链退役整段删除;表冻结(§4.6)。
REGISTRY: tuple[FieldTier, ...] = tuple(_SHORTLIST + _PACK)
_BY_KEY: dict[str, FieldTier] = {ft.key: ft for ft in REGISTRY}

if len(_BY_KEY) != len(REGISTRY):  # pragma: no cover · 导入期自检
    _all_keys = [ft.key for ft in REGISTRY]
    _dupes = sorted({k for k in _all_keys if _all_keys.count(k) > 1})
    raise ValueError(f"quality_tier · field_key 重复:{_dupes}")


def tier_of(key: str) -> Tier | None:
    """查一个字段的层 · 未登记返 None(**不给默认值** —— 默认值会让新字段静默继承 L1)"""
    ft = _BY_KEY.get(key)
    return ft.tier if ft else None


def get(key: str) -> FieldTier | None:
    return _BY_KEY.get(key)


def keys_with_prefix(prefix: str) -> list[str]:
    return sorted(k for k in _BY_KEY if k.startswith(prefix))


def l3_sole_gates() -> list[FieldTier]:
    """🔴 触犯铁律①「L3 不得**单独**作为闸门或排序的唯一依据」的字段.

    ⚠️ 本函数**不修复也不阻止**,只让它可枚举 —— 这是刻意的:
    真核下来 `bet_eligible` / `shortlist.gate` 就是这样的闸,而它是 F1 档案门的全部内容。
    照铁律① 字面「不许 L3 单独作闸」去改,等于**拆掉档案门**,而档案门是
    「先覆盖后下注」(DEC-171 资格门)的载体 —— 两条钦定在这里正面冲突。

    ⇒ 按**铁律 41.6**:列冲突 + 影响 + 替代方案 → **问用户**,不自行改。
    本函数是那份「冲突清单」的机器形态,进 18:20 运维日报,不静默消化。
    """
    return [ft for ft in REGISTRY if ft.tier == "L3" and ft.gate_role in ("gate", "rank")]


def unregistered(keys: list[str]) -> list[str]:
    """给一批实际出现的字段键,返回**没有登记**的那些(漂移检测 · 新字段不许静默混入)"""
    return sorted(k for k in keys if k not in _BY_KEY)


def summary() -> dict[str, Any]:
    """注册表体检读数(seed 脚本与 18:20 运维日报共用)"""
    by_tier: dict[str, int] = {}
    by_l3kind: dict[str, int] = {}
    for ft in REGISTRY:
        by_tier[ft.tier] = by_tier.get(ft.tier, 0) + 1
        if ft.l3_kind:
            by_l3kind[ft.l3_kind] = by_l3kind.get(ft.l3_kind, 0) + 1
    return {
        "total": len(REGISTRY),
        "by_tier": by_tier,
        "by_l3_kind": by_l3kind,
        "l3_sole_gates": [ft.key for ft in l3_sole_gates()],
        "varies_by_row": [ft.key for ft in REGISTRY if ft.varies_by_row],
    }


__all__ = [
    "REGISTRY",
    "FieldTier",
    "GateRole",
    "L3Kind",
    "Tier",
    "get",
    "keys_with_prefix",
    "l3_sole_gates",
    "label",
    "summary",
    "tier_of",
    "unregistered",
    "worst",
]
