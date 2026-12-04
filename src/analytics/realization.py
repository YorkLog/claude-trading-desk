"""兑现窗口单一真相(DEC-198 补时间维度 + DEC-128 三轨解除 ·用户2026-08-29 拍板)

## 病:`RR = (目标−入场)/(入场−止损)` 里**没有时间**

某股 XXXXXX 实测(2026-08-29):入场 24 / 止损 N / 目标 40 ⇒ **RR N**,
远超 core 线 3.0,**闸门一路绿灯**。而同一笔:

| 兑现时间 | 年化 |
|---|---|
| 60 天 | **+57%** |
| 250 天 | +13.6% |
| 500 天 | **+6.8%** |

**RR 这个数一动不动 4.44。** 闸门看不见这个风险 —— 那正是「埋伏票买进去一直上下波动,
可能一个月到、也可能一年到」的机器侧成因(用户2026-08-29 原话)。

## 治:每一笔必须回答「**谁来推、什么时候推**」

两个必填字段,一个都不许缺:

- `realize_window_td` —— **兑现窗口**(交易日)
- `realize_basis` —— **兑现依据**,四选一。🔴 **词表不是新造的**,
  它就是 DEC-119 门槛① 的原文四类催化剂(「业绩预告超预期 / 产业链龙头确认 /
  **主力建仓完成** / 题材点火」)—— 那条门槛写了 82 天**从没被接线**,本模块是它的兑现。

## 🔴 到期 = 兑现失败 ⇒ **四类一律必办终态**(DEC-214 C-4 · 拍板 DEC-210 §1 C-4)

DEC-203 §3.2 曾按 basis 把到期分两路:点火类**处置**,其余三类**强制上庭重审,不是强制卖**
(理由:「可能只是慢了,逻辑还在」)。**那个前提在 T≤10 的世界里不成立** ——
一笔承诺「10 个交易日内兑现」的下注到了期还没兑现,「慢了」**就是**兑现失败。

⇒ 四类到期一律 `settle` = **必办终态**,终态二选一(名字见 `DEADLINE_TERMINAL_OUTCOMES`):

| 终态 | 什么意思 |
|---|---|
| `exit` | **离场** —— 这个承诺没兑现,仓位了结 |
| `renew_with_new_thesis` | **以新判断续期** —— 🔴 DEC-289 P5:**带新确认**(到期那天一致看多仍在:锁仓 / 承接 ∧ 零失效信号 · 引读数)⇒ **不记失败**;无新确认 ⇒ 记一次失败 |

🔴 **为什么无新确认的续期仍记一次失败**:不记的话「续期」就是无成本的,而**无成本的续期 = 没有承诺**
—— 那正好回到 DEC-119 门槛写了 82 天没人接线的状态。与「改 `realize_basis` 记一次原
basis 失败」同源(见下一段),主语从「换依据」换成「到期没兑现」。
🔴 **DEC-289 P5(2026-10-16)为什么带新确认的不记**:10 天量的是**入场新鲜度**(距点火 4~10 日 +5.3% / 21~60 日 −16%),
不是持有多久;一致看多仍在(锁仓 / 承接 ∧ 零失效信号)的续持是新的、可证伪的判断,不是「再等等看」——
假设启动前持有新华传媒,一字锁仓期间第 10 天续持,这笔 +100% 的仓在旧口径下会记成一次兑现失败。
机器面:`winrate_strata.compute_promise_hit_rate` 的 `renew_confirmed`(到期那天的 `stock_consensus_daily` 读数 + 仓位仍在)。

🔴 **两条反怯懦条款原样保留**(哲学 7 · 铁律 36.1 禁删清单第 1 类):
- 裁终态时「**浮亏 X% 不是理由**」—— 必办终态说的是「必须给个终态」,不是「必须卖」;
  `renew_with_new_thesis` 是合法终态,而它要的是**新判断**,不是「再等等看」。
- 「**绝不因近期没翻倍砍仓**」**移到研究层** —— 它守的是方向图上的长周期论点
  (方向图论点不因短期没涨退役),而不是一笔已经承诺了 ≤10 天的下注。

⚠️ **basis 仍然重要,只是不再决定「卖不卖」**:它决定裁终态时该查什么
(点火类查点火逻辑是否失效 · 业绩类查预告是否延期 · 传导类查上游还动不动 ·
建仓类查**筹码脚印**还在不在[查筹码不查资金流 · DEC-212 §1.3])。
那份指引仍随事件推给庭,见 `close_trigger.sweep_realize_deadline` 的 `court_instruction`。

🔴 **防「短线套牢改口叫长线」**:改 `realize_basis` = **记一次原 basis 失败 +
走新 basis 的入场门槛重审**(与 DEC-128「转轨必须重审并计原轨失败」同构,
主语从「轨」换成「依据」)。basis 是四类**具体证据**,比「轨」更难糊弄。

## 🔴 研究层 / 下注层两分(DEC-214 C-1 · 拍板 DEC-210 §1 C-1 · 2026-09-02)

**本模块整体只描述下注层** —— 下注只在 `T ≤ BET_WINDOW_MAX_TD` 的窗口里发生。
T 更长的论点**不是未达标**,是研究层资产:进方向图 + 武装点火触发器
(advisory 观察腿),触发后再按 T≤10 进机会法庭下注。
⇒ 所以本模块里的窗口带只剩一档(DEC-218 ⑦:`bet` T1-10)。

## 🔴 DEC-218 D5 / D7(2026-09-04):三轨与 RR 线整体退役

- 三轨(core / swing / t1)退净:`TRACK_WINDOW_BOUNDS` / `_TRACK_LINE_TD` / `TRACKS` /
  `track_from_window` 全部删除;窗口带的人读标签由 `band_label` 按档界拼出(T1-10 · ⑦ 单档),
  不再有轨名。`winrate_strata` 里的历史 `t1/swing/core` 行照存(历史键),新样本只落窗口桶。
- RR 线退役:`RR_LINE_AT_ONE_TD` / `_RR_ANCHORS` / `rr_min_for_window` / `rr_line` /
  `max_window_for_rr` / `realize_window_ceiling` / `meets_rr_line` 全部删除 ——
  **RR 不再是任何闸也不是排序键,只印卡面与兑现腿**。能不能买 = 三个机械事实(在桌 · 本轮有点火 · 红旗干净 ·
  DEC-300 A-4)∧ 段 ≠ `distribute`(距点火天数与离点火位只印 · 庭必答 · DEC-298;D0 · 🔴 DEC-287 E-1 2026-10-14:
  `unknown` 可裁买入(庭裁买已随 DEC-338 退役 · 段位现在是执行官五行必答第 ② 行的一格),解判读数是它的证伪条件;所属线待分流那一天仍不新买 · DEC-312 线状态);
  买多大 = 风险预算 ÷ 止损宽度(`position_sizing`)。
- 本模块留下的是**兑现窗口 / 兑现依据 / 到期终态 / 窗口带 / strata 桶 / 摩擦份额**。
"""

from __future__ import annotations

#: A 股双边**显性**费用(%)· 只用于卡面「摩擦占目标收益」那一列,**不进 RR 公式**
#: 构成:佣金万 2.5 双边 0.05 + 印花税卖出单边 0.05 + 过户费沪市双边 0.002 ≈ **0.102**,取 0.11。
#: 🔴 **刻意不含滑点** —— 滑点随流动性/委托方式变,它不是常数;
#:    把一个会变的量塞进常数,读的人会以为它被测过。滑点的判断归庭。
#: ⚠️ 判断常量 · 改要走 `constant_registry`
ROUND_TRIP_FRICTION_PCT: float = 0.11

#: 兑现依据四类(= DEC-119 门槛① 原文的四类催化剂 · **不新造词表**)
REALIZE_BASES: tuple[str, ...] = (
    "earnings_window",  # 业绩 / 预告窗(有确切日期)
    "chain_leadlag",  # 产业链传导(上游 / 龙头已动 X 天)
    "capital_accumulation",
    "theme_ignition",  # 题材点火(第几天 / 第几棒)
)

#: 🔴 **到期未兑现的处置:四类一律 `settle` = 必办终态**(DEC-214 C-4)
#:
#: 旧值 `dispose`(点火类处置)/ `recourt`(其余三类强制上庭重审,不是强制卖)
#: **随 DEC-214 C-4 退役** —— `recourt` 的前提「可能只是慢了」在 T≤10 不成立。
#: ⚠️ 表结构保留(键 = `REALIZE_BASES` 全集 · `audit_constant_object_sets` 在核这件事),
#: 值全同不是冗余:它让「有到期日却没有 basis」仍然落到 `None` = **判不出**那条路,
#: 而判不出与「已判为终态」在账面上必须分得开(机器①)。
#: 🔴 改它 = 改哲学第 7 条,须用户拍板
DEADLINE_ACTION: dict[str, str] = {
    "theme_ignition": "settle",
    "earnings_window": "settle",
    "chain_leadlag": "settle",
    "capital_accumulation": "settle",
}

DEADLINE_TERMINAL_OUTCOMES: tuple[str, ...] = ("exit", "renew_with_new_thesis")
#: 卡面 / 写口回执「到期未兑现 ⇒ …」那半句的唯一说法(与 `DEADLINE_TERMINAL_OUTCOMES` 同源 · 2026-10-28 交接表审计 L277:
#: 卡面此前仍印 DEC-214 前的「处置 / 强制上庭重审」—— 两个已退役的终态)
DEADLINE_TERMINAL_CN = "必办终态:离场 / 以新判断续期(二选一 · 不是必须卖)"

#: 庭缺席日的机械终态(15:25 到期未裁 ⇒ 腿落这个状态 · 次日 09:00 兜底卡点名)
#: 🔴 它**不是**上面两个终态之一 —— 它是「机器已经做完它能做的,等人裁」的登记位。
#: 机械层永远不替用户选 `exit` 还是 `renew`(哲学 1),但也不许让一条到期的腿继续 armed。
EXPIRED_RECOURT_PENDING: str = "expired_recourt_pending"

#: 🔴 **下注层的兑现窗口硬上限(交易日)· DEC-214 C-1(拍板 DEC-210 §1 C-1)**
#:
#: 研究层不限周期,**下注层的兑现窗默认 ≤10 个交易日**(闸门 15 · B 类默认先验 · 可按推翻协议推翻 · DEC-289 P6);
#: 「距点火天数 / 离点火位」自 DEC-298 起是庭必答读数,不默认否决。
#: 现行理由 = **打法定义**(A 股短线 · 主线龙头 · 持有以天计 · DEC-283 K4 / DEC-289 P6)。
#: 原依据(DEC-214 C-1 时期 · 留作证据):自有账本距点火 0~3 日 alpha 为负、4~10 日 +5.3(win 75%)、
#: 21~60 日 −16(`lane-L11.md` M11 · D5);pre20 与 t20 alpha 全账本 ρ=−0.45 —— DEC-298 候选面同晚配对不复现
#: (4~10 日 t5 −3.03 n=185 · 21~60 日 −2.14 n=52),故距点火只作必答读数,不再给窗口背书。
#:
#: 🔴 **它不是「不许研究长周期」** —— T>10 的论点不是未达标,是**研究层资产**:
#: 进方向图 + 武装点火触发器(advisory 观察腿),触发后按兑现窗 ≤10 进机会法庭下注。
#: 闸门只拒收**不合规的登记方式**,永不替用户决定买不买(哲学 1)。
#:
#: ⚠️ 判断常量 · 改要用户当场拍板 + 判据五件变更日志(DEC-259)· 校准 = 周会念 strata 三维趋势(DEC-226 起无到期复核)
BET_WINDOW_MAX_TD: int = 10

# 🔴 DEC-218 D5 / D7(2026-09-04):`TRACK_WINDOW_BOUNDS` · `_TRACK_LINE_TD` · `RR_LINE_AT_ONE_TD` ·
#    `_RR_ANCHORS` · `TRACKS` · `track_from_window` · `rr_min_for_window` · `rr_line` 全部删除
#    (三轨退净 + RR 线退役)。别在这里再立任何「线」—— RR 只上卡面。

# rule:realize.window_default_prior
#: 窗口带 = 下注层的兑现窗口场景 (band_key, t_lo, t_hi) · **DEC-218 ⑦(2026-09-04)起只有一档**
#:
#: 🔴 **这是「枚举场景」,不是「赋轨」** —— 它不说「这只票是 swing」,
#: 它说「**如果**你把窗口填成 1~10 个交易日,这笔的几何长这样」。
#: 人读标签由 `band_label` 按档界拼出(`T1-10` · DEC-218 D5 后不再有轨名)。
#:
#: 🔴 **DEC-214 C-1:`("long", 41, None)` 整条退役** —— 它枚举的是一个 T≥41 的下注场景,
#:    而那种下注已被闸门 15 关掉。长周期论点在**方向图**上,不在 F0 的档里
#:    (给它一档 = 在庭面前继续摆一个已经不合法的选项)。
#: 🔴 **DEC-218 追加拍板 ⑦:`short`(T1-5)/ `mid`(T6-10)两档收成一档 `bet`(T1-10)** ——
#:    D7 之后 k / 单只上限 / 目标口径全是单值,两档几何在数值上恒相同;
#:    留两档 = 让庭在同一个数前面挑一个,挑的动作本身就是「赋轨」的残影。
#:    `STRATA_WINDOW_BUCKETS` 三桶是**事后记分尺**,与本档正交,不动。
WINDOW_BANDS: tuple[tuple[str, int, int | None], ...] = (("bet", 1, BET_WINDOW_MAX_TD),)

#: 唯一下注档的键(`WINDOW_BANDS[0][0]`)—— 读 `bands` JSONB / 取扁平列时用它,**别写字面量**
BET_BAND: str = WINDOW_BANDS[0][0]


#: 🔴 **strata 分层桶**(DEC-214 · PLAN 5.9 / 7.1)· `(桶名, T_lo, T_hi)`
#:
#: 为什么不复用 `WINDOW_BANDS` 的那一档:窗口带回答「F0 该摆几种几何场景」(一档够 · ⑦),
#: 分层桶回答「事后按承诺窗口分组看胜率」—— 后者要更细,否则 T=1 与 T=5 落同一桶,
#: 而它们在自有账本里是两种玩法。三桶是 PLAN 5.9 / 7.1 写定的口径。
#:
#: ⚠️ **历史分层照存**:`decision_winrate_strata` 里已经写下的 `t1/swing/core` 行不动
#: (它们是那一时期的真实分层);切换日之后的新行只落本表的桶名。
STRATA_WINDOW_BUCKETS: tuple[tuple[str, int, int], ...] = (
    ("1-3", 1, 3),
    ("4-6", 4, 6),
    ("7-10", 7, BET_WINDOW_MAX_TD),
)


def window_bucket(window_td: int | None) -> str | None:
    """兑现窗口 → strata 分层桶名 · 判不出 / 超出下注层 ⇒ None(不猜,也不塞进最后一桶)。"""
    if window_td is None or window_td < 1:
        return None
    for name, lo, hi in STRATA_WINDOW_BUCKETS:
        if lo <= window_td <= hi:
            return name
    return None


def band_label(band_key: str) -> str | None:
    """窗口带 → 人读标签(`T1-10`)· 由档界拼出(DEC-218 D5:不再有 t1/swing 轨名 · ⑦ 单档)。"""
    for key, lo, hi in WINDOW_BANDS:
        if key == band_key:
            return f"T{lo}-{hi}" if hi is not None else f"T≥{lo}"
    return None


def band_of_window(window_td: int | None) -> str | None:
    """兑现窗口 → 它落在哪一档窗口带 · 窗口缺 ⇒ None(判不出,不猜)。"""
    if window_td is None or window_td < 1:
        return None
    for key, lo, hi in WINDOW_BANDS:
        if window_td >= lo and (hi is None or window_td <= hi):
            return key
    return None


# 🔴 `max_window_for_rr` / `realize_window_ceiling` / `meets_rr_line`(RR 线的反函数 · 窗口上限 T_max ·
#    达线判定)随 DEC-218 D7 删除(2026-09-04)。


def deadline_action(basis: str | None) -> str | None:
    """到期未兑现的处置 · `'settle'` = 必办终态 / `None` = 判不出(没有 basis).

    🔴 DEC-214 C-4:不再按 basis 分 `dispose` / `recourt` —— 到期就是兑现失败,
    四类同样必办终态;basis 决定的是**裁终态时该查什么**,不是卖不卖。
    """
    if not basis:
        return None
    return DEADLINE_ACTION.get(basis)


def friction_share_of_target(
    entry: float | None, target: float | None, round_trip_pct: float
) -> float | None:
    """双边摩擦占目标收益的比例(%)· **只上卡面,不进 RR 公式**.

    🔴 为什么不进公式:2026-08-15用户拍板(略),该裁定不推翻 ——
    轨内 T 相近时忽略摩擦对**排序**无害。
    🔴 为什么仍要上卡面:用户2026-08-29 把目标频率从 ~12 次/年 提到 ~50 次/年,
    摩擦从约 2.4%/年 变约 10%/年,而短窗口的 RR 线只有 1.5 ——
    **「摩擦吃掉目标收益的百分之几」是这笔值不值得做的直接输入,判断权给庭。**
    ⚠️ 只给数不给解读 = 把默认解读权交给直觉(SYSTEM_NOW §0 教训 1)⇒
    卡面文案必须写成「需要多赚 X% 才回到毛 RR」,不是光印一个百分数。
    """
    if entry is None or target is None or entry <= 0 or target <= entry:
        return None
    gross_pct = (target / entry - 1.0) * 100.0
    if gross_pct <= 0:
        return None
    return round(round_trip_pct / gross_pct * 100.0, 2)


__all__ = [
    "BET_BAND",
    "BET_WINDOW_MAX_TD",
    "DEADLINE_ACTION",
    "DEADLINE_TERMINAL_CN",
    "DEADLINE_TERMINAL_OUTCOMES",
    "EXPIRED_RECOURT_PENDING",
    "ROUND_TRIP_FRICTION_PCT",
    "REALIZE_BASES",
    "STRATA_WINDOW_BUCKETS",
    "WINDOW_BANDS",
    "band_label",
    "band_of_window",
    "deadline_action",
    "friction_share_of_target",
    "window_bucket",
]
