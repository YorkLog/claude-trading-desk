"""口径版本(spec cohort)· 校准统计的分段维度(阶段 1 项1 同批 · DEC-183 §7)

## 用户的原话与它需要的口径订正

> 「随着我们胜率的好转,还需要把**早期的一些不稳定的数据剔除**统计范围」

**方向正确,照字面做会引入 survivorship bias**:如果由我们**回头看着胜率好坏来选切点**,
等于「把难看的那段砍掉」而不是「把不可比的那段分开」,而这种污染**不可观测、不可归因、
自我强化** —— 它在数据上表现为「我们胜率就是这么高」,没有任何东西能把它认出来。

⇒ **正确形态(DEC-183 §7 定案)**,三条同时满足:

1. **切点与结果无关** —— 只能用**口径变更日**切,不能用胜率高低选
2. **事先声明** —— 切点写死在代码里(就是本模块),不是每次统计时现挑
3. **零删除** —— 早期数据一行不删,只是**标上它属于哪一段**,让「哪一段能比」成为可查事实

## 三个真实切点(DEC-183 §7 逐条 · 每一条都改了 win 标签或裁决宿主的语义)

| 起点 | 代号 | 那天改了什么 | 为什么它使前后不可比 |
|---|---|---|---|
| 系统起 | `C0_pre_CAL02` | — | win 标签是 t1 口径,对 core/swing 是**错的尺子** |
| 2026-06-21 | `C1_CAL02` | DEC-144 CAL-02:win 改 **horizon-matched** | 同一笔决策的对错判定从 t1 换成 t5/t20 ⇒ 分子换了 |
| 2026-07-12 | `C2_DEC163b1` | DEC-163 批1:core/swing **停打 t1 标** | `recommendation_outcomes.win` 对 core/swing 结构性恒 NULL ⇒ 分母换了 |
| 2026-08-02 | `C3_DEC171v4` | DEC-171 v4:裁决庭**换宿主** | 出决策的是另一套流程/另一批规则 ⇒ 被统计的对象换了 |

真核 @2026-08-16 各段决策数(`decisions` 全量)与**校准可配对样本**(90 天窗 · horizon-matched)::

    段            决策数   t20 成熟   校准配对(main/全轨)   BSS       ECE
    C0_pre_CAL02   631      618          20              −0.1905   0.2000
    C1_CAL02       345      345         218              −0.0565   0.1257
    C2_DEC163b1    345       76         206              −0.0698   0.1900
    C3_DEC171v4    119        0          51              −0.1779   0.2301   ← 当前口径
    ────────────────────────────────────────────────────────────────────
    不分段(旧口径)                      495              −0.0516   0.1461

🔴 **加这一维当场买到的三条**(在此之前全部不可见):

1. **当前口径只占 51/495 = 10.3% 的样本** —— 在用的校准读数近九成来自**已经作废的口径**。
2. **不分段的数在美化现状**:全窗 BSS −0.0516,而**当前口径 −0.1779**(ECE 0.2301 也更差)。
   混着算等于拿两个作废口径的表现给现在的系统背书。
3. **core 轨在当前口径下配对样本 = 0**(C1 54 / C2 12 / **C3 0**)—— core 是北极星那条轨,
   它当时的校准概率完全建立在两版旧口径上,而 C1 那段的 **BSS = −1.2158**。

⚠️ 「t20 成熟 0」与「校准配对 51」不矛盾:配对走 **horizon-matched**(core→t20 / swing→t5 /
t1→t1),C3 那 51 条几乎全是 swing(t5 已成熟)+ 2 条 t1。**core 那格才是真的 0。**

## ⚠️ 刻意不做的两件(防扩解)

1. **不删、不加权、不排除任何一段** —— 本模块只**贴标签**。
   谁该被排除是**读数方按用途决定**的事,而那个决定必须是显式的、写在读数方那里的。
2. **不拿分段结果去调任何阈值** —— 那是阶段 3。分段现在的用途是让
   「这个读数建立在哪一段上」变成可查事实,仅此而已。

⚠️ DEC-183 §7 登记项 · 重大变更需用户当场拍板 · 不允许凭感觉加切点
详见 docs/decisions/DEC-183-remove-winrate-maturity-gates-2026-08-16.md §7
"""

from __future__ import annotations

from datetime import date
from typing import NamedTuple


class Cohort(NamedTuple):
    key: str
    start: date  # 含
    reason: str  # 这个切点改了什么(必写 —— 写不出来的切点就是 survivorship bias)
    dec_ref: str


#: 🔴 **只增不改**:改一个已有切点会让所有历史分段读数悄悄换义。
#: 加新切点的唯一合法理由 = 「那天确实改了 win 标签口径 / 裁决宿主」,**不是**「那天以后胜率变好了」。
COHORTS: tuple[Cohort, ...] = (
    Cohort(
        "C0_pre_CAL02",
        date(2000, 1, 1),
        "系统起 · win 标签走 t1 口径(对 core/swing 是错的尺子)",
        "—",
    ),
    Cohort(
        "C1_CAL02",
        date(2026, 6, 21),
        "win 标签改 horizon-matched(core→t20 / swing→t5 / t1→t1)· 分子换了",
        "DEC-144 CAL-02",
    ),
    Cohort(
        "C2_DEC163b1",
        date(2026, 7, 12),
        "core/swing 停打 t1 win 标 ⇒ recommendation_outcomes.win 结构性恒 NULL · 分母换了",
        "DEC-163 批1",
    ),
    Cohort(
        "C3_DEC171v4",
        date(2026, 8, 2),
        "裁决庭换宿主(daily_council 一次成庭)· 被统计的对象换了",
        "DEC-171 v4",
    ),
    # v6 切换(2026-08-27 用户拍板 · 00-PLAN §0):裁决庭拆三段(研判场/庭/备忘批)+
    # 档案闸换机械红旗门 + DEC-198 RR 判据下(该 RR 闸后随 DEC-218 D7 退役)首个完整口径 —— 出决策的流程与放行判据都换了。
    # 切点 = 拍板日(当晚新夜链首战);合法性:改的是裁决宿主与闸,不是看着胜率挑的。
    Cohort(
        "C4_v6",
        date(2026, 8, 27),
        "v6 切换:庭拆三段 + 红旗门替代档案闸(先证伪后下注)· 流程与放行判据都换了",
        "v6 切换批(2026-08-27 拍板 · 00-PLAN §0)",
    ),
)

CURRENT: str = COHORTS[-1].key


def cohort_of(d: date) -> str:
    """一个决策日属于哪个口径段 · 早于全部切点 ⇒ 最早那段(零删除:任何一天都有归属)"""
    out = COHORTS[0].key
    for c in COHORTS:
        if d >= c.start:
            out = c.key
        else:
            break
    return out


def is_current(d: date) -> bool:
    return cohort_of(d) == CURRENT


#: 给 SQL 用的 CASE 片段 · **纯常量拼接,无用户输入**(铁律 38③:里面不许出现裸 `%`)
def sql_case(date_expr: str) -> str:
    """返回 `CASE WHEN ... END` 文本,把一个日期表达式映射成 cohort key.

    用法:`f"SELECT {sql_case('d.decision_date::date')} AS spec_cohort, ..."`
    """
    parts = []
    for c in reversed(COHORTS[1:]):  # 从最新切点往回,先命中先返回
        parts.append(f"WHEN {date_expr} >= DATE '{c.start.isoformat()}' THEN '{c.key}'")
    return "CASE " + " ".join(parts) + f" ELSE '{COHORTS[0].key}' END"


def describe() -> list[dict[str, str]]:
    """给运维日报 / 文档渲染用"""
    return [
        {"key": c.key, "start": c.start.isoformat(), "reason": c.reason, "dec_ref": c.dec_ref}
        for c in COHORTS
    ]


PROCESS_DEPENDENT_METRICS: dict[str, str] = {
    # 🔴 DEC-218 D9(2026-09-04):唯一成员 `model_calibration` 随校准链退役 ——
    #   全系统现在**零处**按 cohort 裁剪。清单留空不删:它是「加成员前先在这里读到理由」的落点。
}

#: 明确判定为**流程无关**的量 —— 它们量的是市场事实,换 spec 不改变事实 ⇒ **禁 clamp**。
#: 列出来不是为了被查询,是为了下一个人动 clamp 之前先在这里读到「为什么不该动」。
PROCESS_AGNOSTIC_METRICS: dict[str, str] = {
    "exit_quality_daily": "卖出后价格怎么走 —— 市场事实,与谁裁决的无关",
    "realized_odds": "真金白银成交出来的赔率 —— 市场事实",
    "decision_winrate_strata": "分层胜率的分层维是市场结构(窗口桶 / 位置 / 情绪),不是流程",
    "playbook_outcomes": "逐腿反事实价与 tN —— 价格事实",
}


def is_process_dependent(metric: str) -> bool:
    """这个量该不该按 cohort 断代?· 不在两张清单里的一律返 False(**默认不 clamp**).

    默认值选 False 是有意的:clamp 是**减少样本**的动作,默认不做的代价是
    「一个该断代的量没断代」(看得见 —— 数会突变);默认做的代价是
    「一个不该断代的量永远攒不够样本」(**看不见** —— 它只是一直显示「样本不足」)。
    两种错的可见性差得很远,所以默认往看得见那一侧靠。
    """
    return metric in PROCESS_DEPENDENT_METRICS


__all__ = [
    "COHORTS",
    "CURRENT",
    "PROCESS_AGNOSTIC_METRICS",
    "PROCESS_DEPENDENT_METRICS",
    "Cohort",
    "cohort_of",
    "describe",
    "is_current",
    "is_process_dependent",
    "sql_case",
]
