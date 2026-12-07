"""情绪五相状态机 · sentiment_phase_daily 双槽 job(DEC-163 批 3 · 2026-07-12)

模块定位(镜像 regime_context_build 纯逻辑 + intel_jobs 编排的合体轻量版):
- **judge_phase 纯函数**(可单测 · 不碰 PG / 网络):5 输入指标 + 历史行 → 五相判定
- **双槽 job**(镜像 regime 18:00+20:30 双槽范式):
  - 15:12 intraday 槽(DEC-230 D4 · iFinD 单源):涨停 / 跌停 / 炸板池 = 问财今日问法
    (`ifind_limit_pool.fetch_pools(live=True)` · 与 16:05 收盘写方同一份字段表)
    + 溢价 = T-1 limit_list_daily U 股 × iFinD 实时涨跌幅(`ifind_realtime.quotes`)
    ⇒ 5 个指标的算式与 20:00 复核槽逐项同式,两槽差异只来自「盘后 12 分钟 vs 收盘定稿」
    → 赶上全链下游(eod_log 15:30 / anchor 17:30 / r1_leader 18:35 / lhb 19:50 / 次日凌晨)
  - 20:00 verified 槽:limit_list_daily T-0 真值(iFinD 问财 16:05 已写 · DEC-230 D4)纯 PG 复算 ·
    ON CONFLICT 刷新 · T-0 未灌 → 诚实 skip 保留 intraday 行(slot 列可辨)
- 消费方(DEC-212 §1.5 起只剩显示):证据包市场段 · 研判场背景 · 周会读数 · 主线页芯片 ·
  regime_context_build reasons 信息性读入(不进加权)

五相判定(🔴 DEC-330 A5 · 2026-11-06 用户(略)· 仍是**显示标签**,不进任何闸 · DEC-212 §1.5):
  它判谁 · 量的是谁(铁律 51.1):判的是**全市场短线情绪周期在哪一步** —— 量的是全市场涨跌停家数 · 连板高度 · 昨停溢价 ·
  炸板率 · 高位梯队(≥3 板家数)· 主线集中度,不看任何一只票、不看指数。
  10-22(跌停 55 · 昨停溢价 −1.69%)/ 10-29(跌停 42)旧判据判成「高潮」、10-30(跌停 86)判成「退潮」:旧高潮 = 「高度 ≥5 ∧ 炸板 ≥35%」,
  在下跌市里那是**高位分歧**(退潮前兆),不是赚钱效应最强 —— 尺子量反了。

  | 相 | 市场含义(钱在干什么) | 判据(按此顺序 · 先中先得) |
  |---|---|---|
  | 冰点 ice | 恐慌出清或无人接力:跌停潮 / 涨停稀少,昨天涨停的今天亏钱 | 恐慌冰点:跌停 ≥ `env_gear.LIMIT_DOWN_MIN`(40)∧ 昨停溢价 < 0(**不看涨停家数**);冷冰点:涨停 < 35 ∧ 高度 ≤ 2 ∧ 溢价 < 0 |
  | 退潮 ebb | 亏钱效应从高位往下扩散:接力亏钱 · 高位梯队塌 · 高位分歧放大 | 溢价 < −2%;≥3 板家数环比腰斩(昨日 ≥3 家)∧ 溢价 < 0(DEC-312);**高度 ≥4 ∧ 炸板率 ≥35% ∧ 溢价 < 0(高位分歧 · 旧「高潮」那组读数配负溢价)** |
  | 高潮 climax | 赚钱效应最强、接力最顺(随后要退潮):涨停多 · 溢价高 · 跌停少 · 连板高度到近期新高 | 前相不是冰点 / 退潮 ∧ 涨停 ≥ max(60, 近 20 日中位 × 1.3) ∧ 溢价 ≥ 2% ∧ 跌停 < 10 ∧ 高度 ≥ max(4, 近 10 日峰值);炸板以外的亏钱信号 ≥2 ⇒ 退潮(2026-10-30 拍板) |
  | 发酵 ferment | 赚钱效应在扩散:高度抬升 · 接力有肉 · 主线聚焦 | 前相不是冰点 / 退潮(冰点后第一个强日叫修复)∧ 高度 ≥3 不降 ∧ 溢价 > 1.5% ∧(主线集中 ≥18% ∨ 涨停 ≥60)∧ 跌停 < 40 |
  | 修复 repair | 冰点 / 退潮之后赚钱效应转正:恐慌盘出清、昨天涨停的今天重新赚钱 | 前相冰点 / 退潮 ∧ 溢价 ≥ 0 ∧ 跌停 < 40;或 溢价 ≥ 0 ∧ 涨停环比回升 ∧ 炸板率没显著抬升(+5pp 容忍) |
  | (惯性) | 没有强信号 | 维持前相(防抖)· 🔴 前相高潮 ∧ 当日亏钱信号 ≥2 ⇒ 退潮(2026-10-30 拍板)· 🔴 高潮不靠惯性延续:没再满足高潮 ⇒ 回到发酵(DEC-330 A5)· 冷启动 ⇒ 修复 |

  判定优先级 = 上表顺序(强信号在前)· 核心指标(涨停数 / 高度 / 溢价)缺 ≥2 → 降级维持前相 · 条款要的读数缺 ⇒ 该条款跳过(不猜)。
  阈值来历(2024-01-02 ~ 2026-11-06 · 688 个交易日 · `market_panorama.compute_frame` 同口径):涨停 ÷ 近 20 日中位 p75 1.28 · p90 1.67;
  昨停溢价中位 +1.85% · p75 +3.05%;跌停中位 10 · p90 44;按新判据回放:高潮 34 天(4.9% · 旧判据规则命中 + 惯性约 15%)·
  冰点 47 · 退潮 37 · 发酵 319 · 修复 251(全段回放见 docs/audits/RESULT-2026-11-06-env-gear-fast-lane.md 附节 · 08 月起重算 = `scripts/backfill_sentiment_phase_dec330.py`)。
  显示标签照印进证据包市场段 / 研判场背景 / 周会;它不调仓位、不调档位(总仓上限归环境档 · DEC-283 R1)。

⚠️ DEC-163 钦定(2026-07-12 · Q4a)· DEC-198 更新(2026-08-21):相位降档链已删 ——
   🔴 **DEC-212 §1.5 / DEC-210 E-5(2026-09-02 用户拍板)· 相位整套退成显示标签**:
   不再调仓位 / 窗口 / 腿型 / 兑现窗。**判定与本表照旧生产**(撤的是消费方不是数据);
   SOFT_GATES §4.05 调制表已整段封存进 `SOFT_GATES_APPENDIX.md`。原文如下(已失效):
   ~~相位只调仓位档 + 卡面警示(SOFT_GATES §4.05),不动执行档;ebb/ice 折半腿次日由~~
   daily_council 段2 逐条重估 · 重大变更需用户当场拍板
详见 docs/decisions/DEC-163-bet-pipeline-reform-2026-07-12.md §6 + DEC-198
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.analytics.env_gear import BLOWUP_LOSS_MIN, LIMIT_DOWN_MIN, PREMIUM_NEG_MAX
from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.sentiment_phase import (
    PHASE_CN,
    PHASE_VALUES,
    insert_sentiment_phase,
    query_recent_phase_rows,
)
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

# ── 判定阈值(主档 §6 细化数值权威源 · A 股情绪周期经验档 · 后续可按回测调优)──
#: 🔴 DEC-312(2026-10-28 · 铁律 51 · 设计稿 §9 #18b):退潮辅路径由「最高板环比坍缩 ≥2 级」(一只空间板)改量全市场高位梯队 ——
#:   ≥`EBB_LADDER_MIN_BOARD` 板家数 ≤ 昨日 × `EBB_LADDER_RATIO` ∧ 昨日 ≥ `EBB_LADDER_MIN_PREV` 家 ∧ 溢价 <0。
#:   2024-01 ~ 2026-10 共 679 日:旧路径(不论溢价)108 日 · 新 69 日 · 重叠仅 21 日(旧路径多在空间板一只断掉而梯队还在时响);
#:   ≥3 板家数日中位 6 · p10 3 ⇒ 昨日 <3 家 = 梯队本来就空(冰点那一格管)。显示标签(DEC-212)· 不调仓位。
EBB_LADDER_MIN_BOARD = 3
EBB_LADDER_RATIO = 0.5
CLIMAX_HOLD_LOSS_MAX = 2
EBB_LADDER_MIN_PREV = 3
#: 🔴 DEC-330 A5(2026-11-06 · 判据五件 ①~④ 登记 `constant_registry` 前缀 `sentiment_phase.`):
#:   ① 退潮第三路「高位分歧」:高度 ≥ 此 ∧ 炸板率 ≥ EBB_DIVERGE_BLOWUP_MIN ∧ 昨停溢价 < 0 ⇒ ebb
#:   ③ 初值 = 旧高潮判据那组读数(主路径高度 ≥5 ∧ 炸板 ≥35% · 备选高度 ≥4)—— 审计 2026-11-06 发现 4:配负溢价时它说的是高位分歧、
#:      退潮前兆(10-22 / 10-27 / 10-29 都在这里);2024-01 ~ 2026-11 回放这一路新判 11 天
EBB_DIVERGE_HEIGHT_MIN = 4
EBB_DIVERGE_BLOWUP_MIN = 0.35
#:   ① 高潮须有赚钱效应:涨停 ≥ max(FERMENT_ZT_ALT, 近 ZT_MEDIAN_WINDOW 日涨停中位 × CLIMAX_ZT_RATIO)∧ 溢价 ≥ CLIMAX_PREM_MIN
#:      ∧ 跌停 < CLIMAX_LIMIT_DOWN_MAX ∧ 高度 ≥ max(CLIMAX_HEIGHT_FLOOR, 近 10 日峰值)∧ 前相不是冰点 / 退潮
#:   ② 口径:涨停 / 跌停 = limit_list_daily U / D 家数(盘后槽 = 问财今日池同一份字段)· 中位 = 今天之前 20 个有涨停池的交易日 ·
#:      溢价 = 昨日涨停股今日涨跌均值(复权)· 高度 = 当日最高连板
#:   ③ 初值来历(2024-01-02 ~ 2026-11-06 · 688 日):涨停 ÷ 近 20 日中位 p75 1.28 / p90 1.67 ⇒ 1.3 ≈ 最热的四分之一;
#:      溢价中位 +1.85% ⇒ ≥2% = 接力在赚钱(审计建议「≥ +2%」);跌停中位 10 ⇒ <10 = 亏钱面比平常小;
#:      高度到近 10 日峰值 = 「连板高度新高」;涨停 ≥60 底线 = 发酵备选同一条(冷市里 52 家不叫高潮)。回放高潮 34 天(4.9%)
#:   ④ 修正触发:周会念五相分布 —— 高潮一月 >4 天或连续 3 个月 0 天 ⇒ 复审比例与溢价线
CLIMAX_ZT_RATIO = 1.3
CLIMAX_PREM_MIN = 2.0
CLIMAX_LIMIT_DOWN_MAX = 10
CLIMAX_HEIGHT_FLOOR = 4
ZT_MEDIAN_WINDOW = 20
ZT_MEDIAN_MIN_DAYS = 10
ICE_ZT_MAX = 35  # 涨停家数低位线(冷冰点)
ICE_HEIGHT_MAX = 2  # 连板高度冰点线(≤2 = 无接力生态)
EBB_PREM_FLOOR = -2.0  # 昨涨停溢价 % 显著亏钱线(退潮)
FERMENT_HEIGHT_MIN = 3
FERMENT_PREM_MIN = 1.5  # 发酵赚钱效应线(接力有肉)
FERMENT_THEME_MIN = 0.18  # 题材 top1 集中度线(主线聚焦 · 最大一条线的封板家数 ÷ 全部涨停 · 2026-11-01 由同花顺行业改线)
FERMENT_ZT_ALT = 60  # 题材集中缺位时的活跃度备选 · 也是高潮的涨停底线(DEC-330 A5)
REPAIR_BLOWUP_TOL = 0.05  # 修复判定炸板率容忍抬升
#: 冰点 / 退潮之后的第一个强日叫修复(不跳到发酵 / 高潮 · DEC-330 A5 · 周期顺序 冰点 → 修复 → 发酵 → 高潮 → 退潮)
_COLD_PHASES = ("ice", "ebb")
_HISTORY_WINDOW = 10  # 历史行窗口(近10日峰值 / 环比)


@dataclass(frozen=True)
class PhaseInputs:
    """5 输入指标(缺位 None · 红线 9 不静默 → inputs_presence 标注)"""

    limit_up_count: int | None
    max_board_height: int | None
    blowup_rate: float | None  # 0-1
    yesterday_limit_premium: float | None  # %
    theme_top1_share: float | None  # 0-1
    #: 🔴 DEC-312 · ≥`EBB_LADDER_MIN_BOARD` 板的涨停家数(全市场高位梯队 · 退潮辅路径)· 缺 ⇒ 辅路径不判
    high_ladder_n: int | None = None
    #: 🔴 DEC-330 A5 · 跌停家数(恐慌冰点 · 高潮「跌停少」· 发酵 / 修复「跌停潮已退」)· 缺 ⇒ 这几条按缺跳过
    limit_down_count: int | None = None
    #: 🔴 DEC-330 A5 · 今天之前 ZT_MEDIAN_WINDOW 个交易日涨停家数中位(高潮「涨停多」的相对尺)· 缺 ⇒ 高潮不判
    limit_up_median20: float | None = None


def _fmt(v: Any, pct: bool = False) -> str:
    if v is None:
        return "缺"
    if pct:
        return f"{v:.0%}"
    if isinstance(v, float):
        return f"{v:.2f}"
    return str(v)


# rule:readings.sentiment_phase_label
def judge_phase(
    cur: PhaseInputs,
    prev_rows: list[dict[str, Any]],
    *,
    prev_high_ladder_n: int | None = None,
    loss_today: tuple[int, str] | None = None,
) -> tuple[str, list[str]]:
    """五相判定纯函数(可单测 · 判据表见模块头 · DEC-330 A5)· prev_rows = date DESC 的历史行(不含当日)·
    `prev_high_ladder_n` = 上一交易日 ≥3 板家数(DEC-312)· `loss_today` = (当日环境档亏钱信号命中数, 出处一句)· 读不到 = None(不猜)

    返 (phase, reasons)· 判定优先级 = 冰点 > 退潮 > 高潮 > 发酵 > 修复 > 状态机惯性。
    None-safe:条款所需指标缺位则该条款跳过;核心指标(zt/h/prem)缺 ≥2 → 维持前相降级。
    """
    zt = cur.limit_up_count
    h = cur.max_board_height
    br = cur.blowup_rate
    prem = cur.yesterday_limit_premium
    tc = cur.theme_top1_share
    ld = cur.limit_down_count
    med = cur.limit_up_median20

    prev = prev_rows[0] if prev_rows else None
    prev_phase = str(prev["phase"]) if prev and prev.get("phase") in PHASE_VALUES else None
    prev_zt = prev.get("limit_up_count") if prev else None
    prev_h = prev.get("max_board_height") if prev else None
    prev_br = prev.get("blowup_rate") if prev else None
    hist_heights = [
        int(r["max_board_height"])
        for r in prev_rows[:_HISTORY_WINDOW]
        if r.get("max_board_height") is not None
    ]
    hist_h_max = max(hist_heights) if hist_heights else None
    after_cold = prev_phase in _COLD_PHASES
    no_panic = ld is None or ld < LIMIT_DOWN_MIN

    snapshot = (
        f"涨停 {_fmt(zt)} · 跌停 {_fmt(ld)} · 高度 {_fmt(h)} · 炸板率 {_fmt(br, pct=True)} · "
        f"昨停溢价 {_fmt(prem)}% · 题材top1 {_fmt(tc, pct=True)}"
    )

    # 降级:核心三指标(zt/h/prem)缺 ≥2 → 无法判定 → 状态机惯性
    core_missing = sum(1 for v in (zt, h, prem) if v is None)
    if core_missing >= 2:
        if prev_phase is not None:
            return prev_phase, [
                f"降级:核心指标缺 {core_missing}/3 · 维持前相 {PHASE_CN[prev_phase]}"
                f"(状态机惯性)· {snapshot}"
            ]
        return "repair", [
            f"降级:核心指标缺 {core_missing}/3 且无历史 · 中性 repair 兜底 · {snapshot}"
        ]

    # 1 冰点(显示标签 · 不调仓位 · 总仓上限归环境档 DEC-283 R1)
    #   1a 恐慌冰点(DEC-330 A5):跌停潮 ∧ 昨天涨停的今天亏钱 —— 不看涨停家数(10-30 跌停 86 · 涨停 49)
    if ld is not None and prem is not None and ld >= LIMIT_DOWN_MIN and prem < PREMIUM_NEG_MAX:
        return "ice", [
            f"冰点(恐慌):跌停 {ld}≥{LIMIT_DOWN_MIN} 且 昨停溢价 {prem:.2f}%<0(跌停潮 + 接力亏钱 · 不看涨停家数 · "
            f"DEC-330 A5 · 显示标签)· {snapshot}"
        ]
    #   1b 冷冰点:涨停少 ∧ 没有接力高度 ∧ 接力亏钱
    if (
        zt is not None
        and h is not None
        and prem is not None
        and zt < ICE_ZT_MAX
        and h <= ICE_HEIGHT_MAX
        and prem < 0
    ):
        return "ice", [
            f"冰点:涨停 {zt}<{ICE_ZT_MAX} 且 高度 {h}≤{ICE_HEIGHT_MAX} 且 溢价 "
            f"{prem:.2f}%<0(冰点 = 情绪最冷的一格 · **显示标签,不调仓位** · 总仓上限归环境档 DEC-283 R1)· {snapshot}"
        ]

    # 2 退潮:亏钱效应从高位往下扩散(🔴 DEC-212 §1.5 / E-5 起只剩**卡面警示** · 不调仓位)
    if prem is not None and prem < EBB_PREM_FLOOR:
        return "ebb", [
            f"退潮:昨停溢价 {prem:.2f}% < {EBB_PREM_FLOOR}%(亏钱效应显著 · "
            f"**显示标签 · 不调仓位**〔总仓上限归环境档 · DEC-283 R1〕· 卡面警示)· {snapshot}"
        ]
    ln = cur.high_ladder_n
    if (
        prem is not None
        and prem < 0
        and ln is not None
        and prev_high_ladder_n is not None
        and prev_high_ladder_n >= EBB_LADDER_MIN_PREV
        and ln <= prev_high_ladder_n * EBB_LADDER_RATIO
    ):
        return "ebb", [
            f"退潮:≥{EBB_LADDER_MIN_BOARD}板家数 {prev_high_ladder_n}→{ln} 腰斩(高位梯队塌了 · DEC-312)且 溢价 "
            f"{prem:.2f}%<0 · {snapshot}"
        ]
    #   2c 高位分歧(DEC-330 A5):旧「高潮」那组读数(高度高 + 炸板多)配负溢价 = 退潮前兆,不是赚钱效应最强
    if (
        h is not None
        and br is not None
        and prem is not None
        and h >= EBB_DIVERGE_HEIGHT_MIN
        and br >= EBB_DIVERGE_BLOWUP_MIN
        and prem < 0
    ):
        return "ebb", [
            f"退潮(高位分歧):高度 {h}≥{EBB_DIVERGE_HEIGHT_MIN} · 炸板率 {br:.0%}≥{EBB_DIVERGE_BLOWUP_MIN:.0%} 而 昨停溢价 "
            f"{prem:.2f}%<0(高位在分歧、接力在亏 · DEC-330 A5)· {snapshot}"
        ]

    # 3 高潮(DEC-330 A5):赚钱效应最强 —— 涨停多 ∧ 溢价高 ∧ 跌停少 ∧ 连板高度到近期新高 ∧ 不是冰点 / 退潮后的第一天
    if (
        not after_cold
        and zt is not None
        and prem is not None
        and ld is not None
        and med is not None
        and h is not None
    ):
        zt_need = max(float(FERMENT_ZT_ALT), med * CLIMAX_ZT_RATIO)
        h_need = max(CLIMAX_HEIGHT_FLOOR, hist_h_max or CLIMAX_HEIGHT_FLOOR)
        if zt >= zt_need and prem >= CLIMAX_PREM_MIN and ld < CLIMAX_LIMIT_DOWN_MAX and h >= h_need:
            #   🔴 2026-10-31:规则命中高潮,而炸板以外的亏钱信号 ≥ CLIMAX_HOLD_LOSS_MAX ⇒ 不许停在高潮(见常量注释)
            if loss_today is not None:
                other_loss = loss_today[0] - (
                    1 if (br is not None and br >= BLOWUP_LOSS_MIN) else 0
                )
                if other_loss >= CLIMAX_HOLD_LOSS_MAX:
                    return "ebb", [
                        f"退潮:涨停 {zt} · 溢价 {prem:.2f}% 够得上高潮,但炸板以外的亏钱信号 {other_loss} 条 ≥{CLIMAX_HOLD_LOSS_MAX}"
                        f"({loss_today[1]} · 环境档同一组)⇒ 不判高潮(2026-10-30 用户拍板 · 显示标签 · 不调仓位)· {snapshot}"
                    ]
            return "climax", [
                f"高潮:涨停 {zt}≥{zt_need:.0f}(近{ZT_MEDIAN_WINDOW}日中位 {med:.0f} × {CLIMAX_ZT_RATIO})· 溢价 {prem:.2f}%≥"
                f"{CLIMAX_PREM_MIN}% · 跌停 {ld}<{CLIMAX_LIMIT_DOWN_MAX} · 高度 {h}≥{h_need}(近{_HISTORY_WINDOW}日峰值)"
                f"(赚钱效应最强 · **显示标签**:兑现窗与建仓档均不随相位变 · DEC-212 §1.5 · DEC-330 A5)· {snapshot}"
            ]

    # 4 发酵:高度抬升 + 赚钱效应高 + 题材集中(或家数活跃备选)· 冰点 / 退潮之后的第一个强日叫修复
    if (
        not after_cold
        and no_panic
        and h is not None
        and prem is not None
        and h >= FERMENT_HEIGHT_MIN
        and prem > FERMENT_PREM_MIN
        and (prev_h is None or h >= int(prev_h))
    ):
        theme_ok = tc is not None and tc >= FERMENT_THEME_MIN
        zt_ok = zt is not None and zt >= FERMENT_ZT_ALT
        if theme_ok or zt_ok:
            via = (
                f"题材top1 {tc:.0%}≥{FERMENT_THEME_MIN:.0%}"
                if theme_ok
                else f"涨停 {zt}≥{FERMENT_ZT_ALT}"
            )
            return "ferment", [
                f"发酵:高度 {h}≥{FERMENT_HEIGHT_MIN} 不降 且 溢价 {prem:.2f}%>"
                f"{FERMENT_PREM_MIN}% 且 {via}(**显示标签 · 不再上浮任何档位** · DEC-212 §1.5)· {snapshot}"
            ]

    # 5 修复
    #   5a 冰点 / 退潮之后赚钱效应转正 ∧ 跌停潮已退(DEC-330 A5 · 周期顺序:冰点 → 修复)
    if after_cold and prem is not None and prem >= 0 and no_panic:
        return "repair", [
            f"修复:前相{PHASE_CN[str(prev_phase)]}之后 溢价 {prem:.2f}%≥0 且 跌停 {_fmt(ld)}<{LIMIT_DOWN_MIN}"
            f"(恐慌盘出清 · 接力重新赚钱 · DEC-330 A5)· {snapshot}"
        ]
    #   5b 赚钱效应转正 + 涨停回升 + 炸板不显著抬升
    if (
        prem is not None
        and prem >= 0
        and zt is not None
        and prev_zt is not None
        and zt >= int(prev_zt)
        and (br is None or prev_br is None or br <= float(prev_br) + REPAIR_BLOWUP_TOL)
    ):
        return "repair", [
            f"修复:溢价 {prem:.2f}%≥0 且 涨停 {int(prev_zt)}→{zt} 回升 且 炸板率未显著抬升"
            f"(平时档)· {snapshot}"
        ]

    # 6 状态机惯性(防抖):无强信号 → 维持前相;冷启动 → repair 中性
    #   🔴 2026-10-30:前相是高潮而当日亏钱信号 ≥ CLIMAX_HOLD_LOSS_MAX ⇒ 不许沿用高潮,改判退潮(见常量注释)
    if prev_phase == "climax" and loss_today is not None and loss_today[0] >= CLIMAX_HOLD_LOSS_MAX:
        return "ebb", [
            f"退潮:无强信号本应沿用高潮,但当日亏钱信号 {loss_today[0]}/5 ≥{CLIMAX_HOLD_LOSS_MAX}"
            f"({loss_today[1]} · 环境档同一组)⇒ 不沿用高潮(2026-10-30 用户拍板 · 显示标签 · 不调仓位)· {snapshot}"
        ]
    #   🔴 DEC-330 A5:高潮要每天用赚钱效应读数挣来,不靠惯性延续 —— 没再满足高潮、也没有退潮信号 ⇒ 回到发酵
    if prev_phase == "climax":
        return "ferment", [
            "发酵:前相高潮,今天赚钱效应读数不够高潮(涨停 / 溢价 / 跌停 / 高度)且无退潮信号 ⇒ 不沿用高潮,回到发酵"
            f"(DEC-330 A5 · 显示标签)· {snapshot}"
        ]
    if prev_phase is not None:
        return prev_phase, [f"无强信号 · 维持前相 {PHASE_CN[prev_phase]}(状态机惯性)· {snapshot}"]
    return "repair", [f"冷启动无历史且无强信号 · 中性 repair · {snapshot}"]


# ============================================================
# 指标收集 · intraday 槽(iFinD 实时 · DEC-230 D4)
# ============================================================


def pool_metrics(
    rows: list[dict[str, Any]],
) -> tuple[int, int, float | None]:
    """`ifind_limit_pool.build_rows` 行 → (涨停家数, 最高板, 炸板率)(纯函数).

    与 `gather_verified_metrics` 的 SQL 逐项同式:炸板率 = Z ÷ (U + Z)。
    题材 top1 不在这里算:它读当日线表(`market_mainline_daily` 16:20 才有),15:12 实时槽没有 ⇒ 标缺、走涨停家数备选。
    """
    u = [r for r in rows if r.get("limit_status") == "U"]
    z_n = sum(1 for r in rows if r.get("limit_status") == "Z")
    heights = [int(r["limit_times"]) for r in u if r.get("limit_times") is not None]
    # 在涨停池里 ⇒ 至少首板(连板数缺位时记 1 · 不猜更高);池空 ⇒ 0
    height = max(heights) if heights else (1 if u else 0)
    blowup = z_n / (len(u) + z_n) if (len(u) + z_n) > 0 else None
    return len(u), height, blowup


def ladder_n(rows: list[dict[str, Any]]) -> int:
    """`ifind_limit_pool.build_rows` 行 → ≥`EBB_LADDER_MIN_BOARD` 板的涨停家数(纯函数 · 连板数缺位记 1 · DEC-312)."""
    return sum(
        1
        for r in rows
        if r.get("limit_status") == "U" and int(r.get("limit_times") or 1) >= EBB_LADDER_MIN_BOARD
    )


def limit_down_n(rows: list[dict[str, Any]]) -> int:
    """`ifind_limit_pool.build_rows` 行 → 跌停家数(纯函数 · DEC-330 A5 · 与复核槽 `limit_status = 'D'` 同式)."""
    return sum(1 for r in rows if r.get("limit_status") == "D")


def _zt_median20(today: Any) -> float | None:
    """今天之前 ZT_MEDIAN_WINDOW 个有涨停池的交易日涨停家数中位(DEC-330 A5 · 高潮「涨停多」的相对尺)· 不足 ZT_MEDIAN_MIN_DAYS 天 / 读不到 ⇒ None."""
    from statistics import median

    from src.db.pool import db_session

    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT trade_date, count(*) AS n FROM limit_list_daily WHERE limit_status = 'U' "
                "AND trade_date < %(d)s GROUP BY trade_date ORDER BY trade_date DESC LIMIT %(k)s",
                {"d": today, "k": ZT_MEDIAN_WINDOW},
            ) as cur,
        ):
            ns = [int(r["n"]) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 高潮那一条不判(不猜)
        logger.warning(
            f"sentiment_phase · 近 20 日涨停中位读取失败 · {type(e).__name__}: {e!s:.120}"
        )
        return None
    return float(median(ns)) if len(ns) >= ZT_MEDIAN_MIN_DAYS else None


def _aux(inputs: PhaseInputs) -> dict[str, Any]:
    """DEC-330 A5 新读数落 `inputs_presence.aux`(不改表结构 · 复核 / 回补可对照)."""
    return {
        "limit_down_count": inputs.limit_down_count,
        "limit_up_median20": inputs.limit_up_median20,
        "high_ladder_n": inputs.high_ladder_n,
    }


# rule:env.signals_5_6
def _loss_today(today: Any) -> tuple[int, str] | None:
    """当日环境档亏钱信号命中数 + 出处(同一组五条 · 判据单一真相 `env_gear.evaluate`).

    先读收盘锚 `env_gear_daily`(20:01 写 · 带逐条命中)· 没有 ⇒ 盘中快闸 `env_intraday_state.last_loss_n`
    (盘中每 5 分钟同一判据现算 · 14:55 为当日最后一次)。15:12 盘后槽与 20:00 复核槽通常读到后者。两处都没有 ⇒ None。
    """
    from src.analytics.env_gear import LOSS_SIGNALS
    from src.db.pool import db_session

    try:
        with db_session() as conn:
            # 🔴 全盘复盘 12-03 续做:拿当日亏钱信号算情绪五相 = 拿它当输入 ⇒ 最新重算版(B 类读口)
            from src.db.env_gear_store import recomputed_latest

            row = recomputed_latest(conn, today)
            if row and row.get("loss_n") is not None:
                lab = {sg.key: sg.label for sg in LOSS_SIGNALS}
                hits = row.get("loss_hits") or {}
                names = [lab.get(k, k) for k, v in hits.items() if v is True]
                return int(row["loss_n"]), "收盘锚:" + (" / ".join(names) or "—")
            row = conn.execute(
                "SELECT last_loss_n, last_at FROM env_intraday_state WHERE trade_date = %s",
                (today,),
            ).fetchone()
            if row and row.get("last_loss_n") is not None:
                at = row.get("last_at")
                return int(row["last_loss_n"]), f"盘中 {at:%H:%M} 读数" if at else "盘中读数"
    except Exception as e:  # noqa: BLE001 · 读不到 = 惯性照旧(不猜)
        logger.warning(f"sentiment_phase · 当日亏钱信号读取失败 · {type(e).__name__}: {e!s:.120}")
    return None


def _prev_ladder_n(today: Any) -> int | None:
    """上一交易日(limit_list_daily 最近 < today)≥3 板家数 · 读不到 / 无行 ⇒ None(辅路径不判 · 不猜)."""
    from src.db.pool import db_session

    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT count(*) FILTER (WHERE COALESCE(limit_times, 1) >= %(b)s) AS n, count(*) AS u "
                "FROM limit_list_daily WHERE limit_status = 'U' AND trade_date = "
                "(SELECT max(trade_date) FROM limit_list_daily WHERE trade_date < %(d)s AND limit_status = 'U')",
                {"d": today, "b": EBB_LADDER_MIN_BOARD},
            ) as cur,
        ):
            row = cur.fetchone()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"sentiment_phase · 昨日高位梯队读取失败 · {type(e).__name__}: {e!s:.120}")
        return None
    if not row or not int(row["u"] or 0):
        return None
    return int(row["n"] or 0)


def _read_yesterday_limit_codes(today: Any) -> list[str]:
    """T-1(limit_list_daily 最近 < today 交易日)U 涨停代码 · [] = 无/DB 挂"""
    from src.db.pool import db_session

    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT code FROM limit_list_daily WHERE trade_date = "
                "(SELECT MAX(trade_date) FROM limit_list_daily WHERE trade_date < %(today)s) "
                "AND limit_status = 'U'",
                {"today": today},
            ) as cur,
        ):
            return [str(r["code"]) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"sentiment_phase · T-1 涨停代码读取失败 · {type(e).__name__}: {e!s:.120}")
        return []


def realtime_premium(quotes: dict[str, dict[str, Any]], today: Any) -> float | None:
    """昨涨停股今日实时涨跌幅均值(纯函数)· 只收当日在交易的行(停牌 / 回报日期不是今天的剔除).

    与复核槽「两日前复权收盘比」同义:交易所昨收已按除权调整,`changeRatio` 即除权后涨跌幅。
    """
    want = today.isoformat()
    chgs = [
        float(q["change_pct"])
        for q in quotes.values()
        if q.get("change_pct") is not None
        and q.get("trade_date") == want
        and (not q.get("trade_status") or q.get("trade_status") == "交易")
    ]
    return sum(chgs) / len(chgs) if chgs else None


def gather_intraday_metrics(today: Any) -> tuple[PhaseInputs, dict[str, bool]]:
    """15:12 实时槽指标(iFinD)· 池与溢价两路独立 best-effort · 缺位 None + presence 标注."""
    from src.fetch import ifind_limit_pool as pool
    from src.fetch.ifind_realtime import quotes

    limit_up_count: int | None = None
    height: int | None = None
    blowup: float | None = None
    theme: float | None = None
    ladder: int | None = None
    limit_down: int | None = None
    pools_ok = False
    try:
        rows = pool.build_rows(today, pool.fetch_pools(today, live=True))
        limit_up_count, height, blowup = pool_metrics(rows)
        ladder = ladder_n(rows)
        limit_down = limit_down_n(rows)
        pools_ok = True
    except Exception as e:  # noqa: BLE001 · 缺位如实标注,judge_phase 按缺位降级
        logger.warning(f"sentiment_phase · 问财今日池取数失败 · {type(e).__name__}: {e!s:.160}")

    premium: float | None = None
    y_codes = _read_yesterday_limit_codes(today)
    if y_codes:
        try:
            premium = realtime_premium(quotes(y_codes, "changeRatio,tradeDate,tradeStatus"), today)
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"sentiment_phase · iFinD 实时涨跌幅取数失败 · {type(e).__name__}: {e!s:.160}"
            )

    presence = {
        "zt_pool": pools_ok,
        "blowup_pool": pools_ok,
        "premium": premium is not None,
        "theme": theme is not None,
    }
    return (
        PhaseInputs(
            limit_up_count=limit_up_count,
            max_board_height=height,
            blowup_rate=blowup,
            yesterday_limit_premium=premium,
            theme_top1_share=theme,
            high_ladder_n=ladder,
            limit_down_count=limit_down,
            limit_up_median20=_zt_median20(today),
        ),
        presence,
    )


# ============================================================
# 指标收集 · verified 槽(纯 PG · limit_list_daily T-0 真值)
# ============================================================


def gather_verified_metrics(today: Any) -> tuple[PhaseInputs, dict[str, bool]] | None:
    """20:00 复核槽指标(纯 PG)· limit_list_daily T-0 未灌 → None(诚实 skip 保留 intraday 行)"""
    from src.db.pool import db_session

    try:
        with db_session() as conn:
            with conn.execute(
                "SELECT COUNT(*) FILTER (WHERE limit_status='U') AS u, "
                "COUNT(*) FILTER (WHERE limit_status='Z') AS z, "
                "COUNT(*) FILTER (WHERE limit_status='D') AS dn, "
                "MAX(limit_times) FILTER (WHERE limit_status='U') AS h, "
                "COUNT(*) FILTER (WHERE limit_status='U' AND COALESCE(limit_times, 1) >= %(b)s) AS h3 "
                "FROM limit_list_daily WHERE trade_date = %(d)s",
                {"d": today, "b": EBB_LADDER_MIN_BOARD},
            ) as cur:
                agg = cur.fetchone()
            if agg is None or (int(agg["u"] or 0) == 0 and int(agg["z"] or 0) == 0):
                return None  # T-0 真值未灌(iFinD 16:05 涨停池未成 · 次晨回补)· 保留 intraday 行

            u_n = int(agg["u"] or 0)
            z_n = int(agg["z"] or 0)
            d_n = int(agg["dn"] or 0)
            # 与实时槽 `pool_metrics` 同式:在涨停池里至少首板(连板数缺位记 1)· 池空 0
            h = int(agg["h"]) if agg["h"] is not None else (0 if u_n == 0 else 1)
            ladder3 = int(agg["h3"] or 0)

            # 🔴 2026-11-01(审计 T5 · 用户同意):原按同花顺二级行业数 ⇒ 10-28 机器人 33 / 73 被拆到多个行业,算出 15.1%(线口径 45.2%)。
            #    判的是「主线聚焦」就量线(铁律 51):最大一条线的封板家数 ÷ 全部涨停 · 线表 16:20 首班就有。
            with conn.execute(
                "SELECT max(n_up) AS n FROM market_mainline_daily WHERE trade_date = %(d)s",
                {"d": today},
            ) as cur:
                top1 = cur.fetchone()
            theme = (int(top1["n"]) / u_n) if (top1 is not None and top1["n"] and u_n > 0) else None

            # 溢价:T-1 U 股 × (T-0 close / T-1 close - 1)(daily_quotes 无 pct_chg 列 · 两日自算)
            # 🔴 口径变更 2026-09-02(DEC-212 §1.6 / PLAN 3.3):两日收盘比价改读
            #    `daily_quotes_qfq` —— 昨日涨停股今日恰好除权时,不复权会把它记成
            #    −30% 的「溢价」拖低全样本均值(昨停股本就是高送转的高发群体)。
            #    因子缺位 ⇒ 该行 close 为 NULL ⇒ AVG 跳过它;`n` 同步改 `COUNT(q0.close)`
            #    = 真正进了均值的行数(该列当前无读方,改成诚实计数是为了将来有人读它时不骗人)。
            with conn.execute(
                "WITH t1 AS (SELECT MAX(trade_date) AS d FROM limit_list_daily "
                "             WHERE trade_date < %(d)s), "
                "y AS (SELECT code FROM limit_list_daily, t1 "
                "      WHERE trade_date = t1.d AND limit_status = 'U') "
                "SELECT AVG((q0.close - q1.close) / q1.close * 100) AS prem, "
                "       COUNT(q0.close) AS n "
                "FROM y "
                "JOIN daily_quotes_qfq q1 ON q1.code = y.code "
                "JOIN daily_quotes_qfq q0 ON q0.code = y.code AND q0.trade_date = %(d)s "
                "JOIN t1 ON q1.trade_date = t1.d "
                "WHERE q1.close > 0",
                {"d": today},
            ) as cur:
                prow = cur.fetchone()
            premium = (
                float(prow["prem"]) if (prow is not None and prow["prem"] is not None) else None
            )
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"sentiment_phase · verified 槽 PG 读取失败 · {type(e).__name__}: {e!s:.120}"
        )
        return None

    blowup = (z_n / (u_n + z_n)) if (u_n + z_n) > 0 else None
    presence = {
        "zt_pool": True,
        "blowup_pool": True,
        "premium": premium is not None,
        "theme": theme is not None,
    }
    return (
        PhaseInputs(
            limit_up_count=u_n,
            max_board_height=h,
            blowup_rate=blowup,
            yesterday_limit_premium=premium,
            theme_top1_share=theme,
            high_ladder_n=ladder3,
            limit_down_count=d_n,
            limit_up_median20=_zt_median20(today),
        ),
        presence,
    )


# ============================================================
# 编排 + 双槽 job
# ============================================================


def build_sentiment_phase(slot: str) -> dict[str, Any]:
    """判定 + 写库编排 · slot ∈ {intraday, verified}"""
    today = today_cn()
    if slot == "verified":
        gathered = gather_verified_metrics(today)
        if gathered is None:
            # ⚠️ C7 措辞:合法 skip 勿含 error/failed(registry _SOFT_FAIL_REASON_MARKERS)
            logger.info(
                f"sentiment_phase verified 槽 · {today} limit_list_daily T-0 真值未灌 · "
                f"skip 保留 intraday 行"
            )
            return {
                "date": today.isoformat(),
                "slot": slot,
                "skipped_reason": "limit_list_daily T-0 rows missing · keep intraday row",
            }
        inputs, presence = gathered
    else:
        inputs, presence = gather_intraday_metrics(today)

    prev_rows = query_recent_phase_rows(before=today, limit=_HISTORY_WINDOW)
    presence["history"] = bool(prev_rows)
    presence_out: dict[str, Any] = {**presence, "aux": _aux(inputs)}  # DEC-330 A5 · 新读数留痕
    phase, reasons = judge_phase(
        inputs,
        prev_rows,
        prev_high_ladder_n=_prev_ladder_n(today),
        loss_today=_loss_today(today),
    )

    wrote = True
    try:
        insert_sentiment_phase(
            date=today,
            phase=phase,
            slot=slot,
            limit_up_count=inputs.limit_up_count,
            max_board_height=inputs.max_board_height,
            blowup_rate=inputs.blowup_rate,
            yesterday_limit_premium=inputs.yesterday_limit_premium,
            theme_top1_share=inputs.theme_top1_share,
            inputs_presence=presence_out,
            reasons=reasons,
        )
    except Exception as e:  # noqa: BLE001
        wrote = False
        logger.error(f"sentiment_phase · INSERT 未成 · {type(e).__name__}: {e!s:.150}")

    logger.info(
        f"sentiment_phase done · date={today} slot={slot} phase={phase}({PHASE_CN[phase]}) "
        f"presence={presence} wrote={wrote}"
    )
    result: dict[str, Any] = {
        "date": today.isoformat(),
        "slot": slot,
        "phase": phase,
        "phase_cn": PHASE_CN[phase],
        "inputs_presence": presence,
        "reasons": reasons,
    }
    if not wrote:
        result["error"] = "sentiment_phase insert exception(见 log)"  # C7 软失败告警(真异常才标)
    return result


@scheduled_job(
    trigger="cron",
    operation="sentiment_phase_intraday",
    trading_day_only=True,
    hour=15,
    minute=12,
    day_of_week="mon-fri",
)
def job_sentiment_phase_intraday() -> dict[str, Any]:
    """每交易日 15:12 · 情绪五相实时槽(收盘后涨停池定型 · 错峰 trigger_scan 每 5 分格点)

    iFinD 问财今日涨停 / 炸板池 + 实时涨跌幅溢价 → judge_phase → sentiment_phase_daily(slot=intraday)。
    15:12 赶上全链下游:eod_log 15:30 / anchor 17:30 / regime 18:00 / r1_leader 18:35 /
    lhb 19:50 / 次日凌晨漏斗。
    """
    return build_sentiment_phase("intraday")


@scheduled_job(
    trigger="cron",
    operation="sentiment_phase_verify",
    trading_day_only=True,
    hour=20,
    minute=0,
    day_of_week="mon-fri",
)
def job_sentiment_phase_verify() -> dict[str, Any]:
    """每交易日 20:00 · 情绪五相真值复核槽(limit_list_daily 16:05 iFinD 已写)

    纯 PG 复算 5 指标 → ON CONFLICT 刷新当日行(slot=verified)· 镜像 regime 晚间 rebuild(现 19:56 `regime_context_rebuild_evening`)
    范式。T-0 真值未灌 → 诚实 skip(保留 intraday 行 · slot 列可辨来源)。

    🔴 2026-11-01(审计 T7 E25):`regime_context` 19:56 那班读到的是 15:12 粗估相位 ⇒ 复核后刷一次(幂等 · 失败只留痕)。
    """
    res = build_sentiment_phase("verified")
    try:
        from src.fetch.intel_jobs import build_regime_context

        build_regime_context()
    except Exception as e:  # noqa: BLE001 · 19:56 那行仍在 · 只是相位说明句偏旧
        logger.warning(
            f"sentiment_phase · 复核后刷 regime_context 失败 · {type(e).__name__}: {e!s:.150}"
        )
    return res


# ── 盘中相位粗估 rt 槽(DEC-199 · PLAN §4.5 · 0162)────────────────────
#
# 用 fetch_limit_up_15min 已落库数据(零新采集)出三档粗估(hot 过热 / normal 正常 /
# ice 冰点),写 sentiment_phase_daily(slot='rt1000'/'rt1330', phase=NULL)。
# 现只作显示读数(`t1_qualifier_daily.phase_rt` 与就绪包 · DEC-199 t1 窄口与三轨均已退役);既有五相
# 消费方照旧读 intraday/verified 槽(db 层读函数已加 slot 过滤,结构上读不到 rt 行)。
# 诚实边界:粗估无炸板率与昨停溢价盘中版 ⇒ 三档不冒充五相(PLAN 原文)。
#
# 阈值依据(近 90 天实测 · event_sentinel 点火扫描同源):日均涨停 60-106 家;
# ice<30 与 _IGNITION_WAVE_MIN_TOTAL=30 同语义(冰点相 10→25 家);hot 80 = 均值区上沿;
# 45min 净增 ≥15 与 _IGNITION_WAVE_DELTA 同源;max_boards≥5 = 高标基因确认线。
# 首发保守,周会按 rt 槽实际分布调优(DEC-199 登记)。
_RT_ICE_TOTAL = 30
_RT_HOT_TOTAL = 80
_RT_HOT_WAVE_TOTAL = 50
_RT_HOT_WAVE_DELTA = 15
_RT_HOT_MAX_BOARDS = 5


def judge_rt_coarse(
    total_now: int, total_prev: int | None, max_boards: int
) -> tuple[str, list[str]]:
    """三档粗估纯函数(0-LLM 机械判定 · 可单测)· 返 (rt_coarse, reasons)"""
    reasons: list[str] = []
    if total_now < _RT_ICE_TOTAL:
        reasons.append(f"涨停 {total_now} < {_RT_ICE_TOTAL} ⇒ ice")
        return "ice", reasons
    if total_now >= _RT_HOT_TOTAL:
        reasons.append(f"涨停 {total_now} ≥ {_RT_HOT_TOTAL} ⇒ hot")
        return "hot", reasons
    if (
        total_prev is not None
        and total_now >= _RT_HOT_WAVE_TOTAL
        and total_now - total_prev >= _RT_HOT_WAVE_DELTA
    ):
        reasons.append(
            f"涨停 {total_now} ≥ {_RT_HOT_WAVE_TOTAL} 且 45min 净增 "
            f"{total_now - total_prev} ≥ {_RT_HOT_WAVE_DELTA} ⇒ hot(点火潮)"
        )
        return "hot", reasons
    if max_boards >= _RT_HOT_MAX_BOARDS:
        reasons.append(f"最高连板 {max_boards} ≥ {_RT_HOT_MAX_BOARDS} ⇒ hot(高标确认)")
        return "hot", reasons
    reasons.append(f"涨停 {total_now} · 无过热/冰点信号 ⇒ normal")
    return "normal", reasons


_RT_SLOT_AT: dict[str, tuple[int, int]] = {"rt1000": (10, 0), "rt1330": (13, 30)}
#: 名义槽最多等多久 · 实测涨停池写方 1~2 s 落库;取 120 s 留足问财慢的余量,过了就用最近一槽并在 reasons 里写明
_RT_SLOT_WAIT_S = 120.0
_RT_SLOT_POLL_S = 5.0
#: 名义槽之后多少分钟内的行仍算「这一槽」(下一槽在 +15 min)
_RT_SLOT_UPPER_MIN = 10

_SQL_RT_SLOTS = (
    "SELECT analysis_layer, created_at FROM intraday_analysis "
    "WHERE date = %(d)s AND task_id = 'fetch_limit_up_15min' "
    "AND (%(upper)s::timestamptz IS NULL OR created_at < %(upper)s::timestamptz) "
    "ORDER BY created_at DESC LIMIT 4"
)


def build_sentiment_phase_rt(
    slot: str,
    *,
    wait_s: float = _RT_SLOT_WAIT_S,
    poll_s: float = _RT_SLOT_POLL_S,
) -> dict[str, Any]:
    """rt 槽粗估:读 fetch_limit_up_15min 当日**名义槽**(10:00 / 13:30 那一槽 + 45min 前)→ 三档 → UPSERT

    名义槽还没落库 ⇒ 每 `poll_s` 秒重读,最多等 `wait_s` 秒;仍没有 ⇒ 用最近一槽照判,
    reasons 首条写明「名义槽未到 · 用的是 HH:MM 槽」,`inputs_presence.slot_stale=True`(不静默)。
    只读名义槽 +10 分钟之前的行 ⇒ 盘中任何时刻补跑,结果与准点跑一致。

    数据缺位(开盘首小时不足 4 槽 / 采集断供)⇒ 诚实 skip 不硬凑(不写行 · 消费方
    query_latest_rt_coarse 返 None 如实标「今日无粗估」)。
    """
    import datetime as _dt
    import time as _time

    from src.core.time_utils import now_cn
    from src.db.pool import db_session
    from src.db.sentiment_phase import insert_sentiment_phase_rt

    today = today_cn()
    nominal: _dt.datetime | None = None
    upper: _dt.datetime | None = None
    if slot in _RT_SLOT_AT:
        h, m = _RT_SLOT_AT[slot]
        nominal = _dt.datetime.combine(today, _dt.time(h, m), tzinfo=now_cn().tzinfo)
        upper = nominal + _dt.timedelta(minutes=_RT_SLOT_UPPER_MIN)
    deadline = _time.monotonic() + max(wait_s, 0.0)
    while True:
        try:
            with db_session() as conn, conn.cursor() as cur:
                cur.execute(_SQL_RT_SLOTS, {"d": today, "upper": upper})
                rows = [dict(r) for r in cur.fetchall()]
        except Exception as e:  # noqa: BLE001
            logger.warning(f"sentiment_phase_rt · 读涨停池失败 · {type(e).__name__}: {e}")
            return {"status": "error", "error": f"limit_up_15min read failed: {e!s:.120}"}
        for r in rows:
            # 列是 timestamp(无时区)· 写方存北京墙钟(连接会话 TZ = UTC+8)⇒ 补北京时区再比
            # (10-16 首跑实测:不补 ⇒ naive vs aware 比较抛 TypeError;astimezone 还会按本机本地时区错算)
            ca = r.get("created_at")
            if isinstance(ca, _dt.datetime) and ca.tzinfo is None:
                r["created_at"] = ca.replace(tzinfo=now_cn().tzinfo)
        fresh = nominal is None or (
            bool(rows)
            and rows[0].get("created_at") is not None
            and rows[0]["created_at"] >= nominal
        )
        if fresh or _time.monotonic() >= deadline:
            break
        _time.sleep(poll_s)
    if not rows:
        logger.info(f"sentiment_phase_rt · 今日无涨停池槽(slot={slot})· 诚实 skip")
        return {"status": "success", "skipped_reason": "no-limit-up-slots"}
    slot_used = rows[0].get("created_at")
    slot_used_s = slot_used.astimezone(now_cn().tzinfo).strftime("%H:%M:%S") if slot_used else None
    stale_note: str | None = None
    if not fresh and nominal is not None:
        stale_note = (
            f"⚠️ {nominal:%H:%M} 名义槽 {wait_s:.0f}s 内未落库 ⇒ 用的是 {slot_used_s} 槽(读数偏旧)"
        )
        logger.warning(f"sentiment_phase_rt · {slot} · {stale_note}")
    latest = rows[0].get("analysis_layer") or {}
    try:
        total_now = int(latest.get("count_total") or 0)
    except (TypeError, ValueError):
        total_now = 0
    total_prev: int | None = None
    if len(rows) >= 4:
        try:
            total_prev = int((rows[3].get("analysis_layer") or {}).get("count_total") or 0)
        except (TypeError, ValueError):
            total_prev = None
    ladder = latest.get("ladder_2plus")
    if not isinstance(ladder, list):
        ladder = latest.get("leaders_top10") or []
    max_boards = 0
    for it in ladder:
        try:
            max_boards = max(max_boards, int((it or {}).get("consecutive_boards") or 0))
        except (TypeError, ValueError):
            continue
    coarse, reasons = judge_rt_coarse(total_now, total_prev, max_boards)
    if stale_note:
        reasons.insert(0, stale_note)
    try:
        # @transactional 装饰:conn 由装饰器注入,调用方不传(与 insert_sentiment_phase 同约定)
        insert_sentiment_phase_rt(
            date=today,
            slot=slot,
            rt_coarse=coarse,
            limit_up_count=total_now,
            max_board_height=max_boards or None,
            inputs_presence={
                "limit_up_slots": len(rows),
                "prev_45min": total_prev is not None,
                "ladder_2plus": isinstance(latest.get("ladder_2plus"), list),
                "slot_at": slot_used_s,
                "slot_stale": stale_note is not None,
            },
            reasons=reasons,
        )
    except Exception as e:  # noqa: BLE001
        logger.error(f"sentiment_phase_rt · 写入失败 · {type(e).__name__}: {e}")
        return {"status": "error", "error": f"rt upsert failed: {e!s:.120}"}
    logger.info(
        f"sentiment_phase_rt · {slot} = {coarse}(涨停 {total_now} · 最高板 {max_boards} · 槽 {slot_used_s})"
    )
    return {"status": "success", "slot": slot, "rt_coarse": coarse, "limit_up_count": total_now}


@scheduled_job(
    trigger="cron",
    operation="sentiment_phase_rt_1000",
    trading_day_only=True,
    hour=10,
    minute=0,
    day_of_week="mon-fri",
)
def job_sentiment_phase_rt_1000() -> dict[str, Any]:
    """每交易日 10:00 · 盘中相位粗估第一枪(rt1000 槽 · 三档 · 只喂 t1 面 · DEC-199)"""
    return build_sentiment_phase_rt("rt1000")


@scheduled_job(
    trigger="cron",
    operation="sentiment_phase_rt_1330",
    trading_day_only=True,
    hour=13,
    minute=30,
    day_of_week="mon-fri",
)
def job_sentiment_phase_rt_1330() -> dict[str, Any]:
    """每交易日 13:30 · 盘中相位粗估第二枪(rt1330 槽 · 覆盖午后 · DEC-199)"""
    return build_sentiment_phase_rt("rt1330")


__all__ = [
    "PhaseInputs",
    "build_sentiment_phase",
    "build_sentiment_phase_rt",
    "gather_intraday_metrics",
    "gather_verified_metrics",
    "job_sentiment_phase_intraday",
    "job_sentiment_phase_rt_1000",
    "job_sentiment_phase_rt_1330",
    "job_sentiment_phase_verify",
    "judge_phase",
    "judge_rt_coarse",
    "limit_down_n",
    "pool_metrics",
    "realtime_premium",
]
