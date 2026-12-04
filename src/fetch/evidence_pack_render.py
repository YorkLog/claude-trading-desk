"""证据包渲染文件 + F0 入围名单(DEC-171 收官批 · 2026-08-02 补缺)

⚠️ DEC-171 钦定 · design_B §3.1((略))+
design_D §8(「研究会读 evidence_pack_daily 分层渲染」)的**落地缺口补齐**:
批 1 建了 evidence_pack_daily 表与渲染列,但 daily_council(Cowork 沙箱 LLM)
没有任何读包通道(MCP 无 query_evidence_pack 工具 · 表数据到不了会场)。
本模块 = 唯一读包通道:20:08 build 成功后把「manifest 头 + F0 入围名单(轨内 RR 预排 · DEC-198)
+ 持仓/入围票全渲染包 + 其余票索引」写成单文件
    var/evidence_pack/evidence_pack-<YYYYMMDD>.md
daily_council 段0 Read 此文件(文件头=manifest 三态)· 段2 F0/F3 直接消费入围表。

🔴 DEC-198(2026-08-21 · PLAN-2026-08-20 晚 2 · 其 RR 闸已随 DEC-218 D7 退役)—— F0 口径自本日起:
- **RR = (目标−入场)/(入场−止损)**,三价全真实价格:入场=当日收盘 · 止损=波动率下限
  (k×ATR20 · 与预案落库闸同尺)· 目标=方向地图 key_stocks.target_price → 档案锚 mid
- **保本胜率 = 1/(1+RR)**(纯几何)· 🔴 DEC-218 D7:RR 无线、不排序、只上卡面
- 位置三要素(MA5 偏离 / 连板 / 5 日分位)**只印读数**:仓位只按风险预算 ÷ 止损宽度(DEC-314 A-3);市值折价只进 size_discount,不进资格
- 🔴 旧口径(校准概率 × 轨道先验赔率 = EV)已整链退役:p 三轨全 0.50 · BSS 全负 ·
  swing 21 行同一个 EV 0.33 —— 校准表照算照存,**决策读方清零**(温度计不拆,拆油门控制权)
重大变更需用户当场拍板 · 详见 docs/decisions/DEC-198-*.md
"""

from __future__ import annotations

import contextlib
import hashlib
import re
from collections.abc import Sequence
from datetime import date as date_type
from datetime import datetime
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row

from src.core.capital_flow import dc_fill_note
from src.core.logging import get_logger
from src.core.reading_calibers import LABEL_AMT_RATIO_20D, LABEL_FUND_Z_F0, format_holders_trend
from src.core.stage_words import age_text, relations_text, stage_cn
from src.core.time_utils import court_day, now_cn, today_cn
from src.core.veto_class import BASE_RATE_BACKGROUND_TAG
from src.db.active_directions import anchor_state  # 批3 B3-4 · 四价时效戳单一真相
from src.db.pool import db_session
from src.fetch.game_state_lines import IDENTITY_ZH as _GL_IDENTITY_ZH
from src.fetch.game_state_lines import sig_text as _gl_sig_text
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "var" / "evidence_pack"

# ⭐ ISSUE-0823C / 0816O(2026-09-18)· 四价读数两件(锚早于最新业绩披露 · 同环倍数一致性)· 只印不设闸
from src.analytics import four_price_readings as _fpr  # noqa: E402

# ── 交易几何 → `src.analytics.expected_value`(DEC-181 收一套 · DEC-198 2026-08-21 · RR 闸 DEC-218 D7 退役)──
# ⚠️ 原本这里有一份 _ODDS / _COST_PCT / _PHASE_BUCKET,而 record_decision 有另一份读法不同的实现。
#    🔴 交易费已随 DEC-181 撤掉(用户拍板不计交易摩擦)。**不许再复制回来。**
# 🔴 DEC-198(2026-08-21 · PLAN-2026-08-20 晚 2):`expected_value`/`edge_pp`/`phase_odds`
#    已退役 —— p 三轨全 0.50 / BSS 全负 / swing 21 行同一个 EV 0.33(它从未分辨过任何东西)。
#    F0 排序与仓位前置换 **RR = (目标−入场)/(入场−止损)**,三价全为真实价格。
from src.analytics.expected_value import (  # noqa: E402
    breakeven_p_from_rr,
    rr_from_prices,
)
from src.analytics.expected_value import mcap_win_factor as _mcap_win_factor  # noqa: E402

# 🔴 DEC-214 C-3(2026-09-03):`_TRACK_CAP`(分带信封 swing .70 / t1 .25)**已整删** ——
#    组合侧只剩**现金线**(总敞口 ≤100% 权益 · C-3b 杠杆整体移除)与**单只 25%**(DEC-283 D2)。
from src.analytics.position_sizing import (  # noqa: E402 · DEC-214 C-3b 单信封
    CASH_LINE,
    headroom_pct,
)

# 🔴 DEC-203(2026-08-29 ·用户哲学层拍板)· 三轨解除 —— F0 **不再赋轨**。
#    轨/basis 是「这一笔」的属性,不是「这只票」的属性:同一只票这个月可因业绩窗买(T=10),
#    下个月可因题材点火买(T=3)。F0 在庭做判断**之前**生成,它结构上不知道 T 和 basis,
#    硬填一个轨正是「F0 赋轨归零 ⇒ 研究票落到第 197 行」的病根。
#    ⇒ F0 改**摆窗口带的几何 + 四类兑现依据的线索**,填 T 和 basis 是庭的活
#    (DEC-218 ⑦:两档收成一档 `bet` T1-10 —— D7 后两档几何恒相同,挑档的动作本身就是赋轨残影)。
from src.analytics.realization import (  # noqa: E402
    BET_BAND,
    ROUND_TRIP_FRICTION_PCT,
    WINDOW_BANDS,
    band_label,
    friction_share_of_target,
)
from src.analytics.volatility import (  # noqa: E402 · DEC-193 P3 止损宽度=仓位分母
    STOP_FLOOR_ATR_K,
    atr_pct,
    min_stop_distance_pct,
    stop_floor_k,
)

# 🔴 DEC-212 §1.4(2026-09-03 · PLAN 3.6 / 3.7)· 追高闸三色标签**从判据模块取,不在这里抄一份**
#   —— 卡面标签一旦有第二个定义,「闸说 🔴 而卡面印 🟡」就只是时间问题(本项目实测过三次)。
from src.db.ignition import CHASE_HOT, CHASE_UNKNOWN, CHASE_WARM  # noqa: E402

# ⚠️ v6-C(2026-08-27):F0/F1 的下注资格判据 = **红旗门**,单一真相 `src.db.redflag_gate`
#   (与闸门 18 / 哨兵 provisional 激活核同答案)。**别在渲染侧复制任何资格判据字面量** ——
#   ISSUE-0815X(两份实现活两个月)与 `_F1_FRESH_DAYS`(快层新鲜度第三份字面量 · 2026-08-16
#   删)的教训同型:分裂靠的不是哪边错,是没人把两边并排看。

#: 🔴 `_TRACK_ORDER`(三轨名次序)与 `_BAND_ORDER`(两档渲染次序)随 DEC-218 ⑦ 删除(2026-09-04):
#:    F0 只有一档 `bet`(T1-10),没有「先印哪一档」这件事;三轨名在本模块已无读方
#:    (`winrate_strata` 的历史分层键住在它自己那边)。

#: 窗口带 → 人读的一句(卡面图例用 · 别在别处再写一份)· 键取自 `WINDOW_BANDS`
#: 🔴 DEC-218 ⑦:两档收成一档 —— T>10 的论点在**方向图**(研究层的「点火后可期窗口」),
#:    **不进 F0 的档**;这句话是给读代码的人的,不是一个可选值。
_BAND_CN: dict[str, str] = {BET_BAND: "下注 T1-10"}

# ⭐ R5-7(2026-08-21 · AUDIT round5)· 持仓 pairwise 相关性一行进包头
# 实测 3 持仓 pairwise 0.37-0.55 中度相关,而这一维此前只有方向集中度(#131 ②,
# 且方向内残差相关中位 0.014 = 方向 ≠ 相关)—— 庭裁新买入时看不到「与在场仓位的相关」。
_HOLDINGS_CORR_SQL = """
WITH pos AS (
    SELECT code FROM holdings WHERE closed_at IS NULL AND quantity_shares > 0
),
r AS (
    SELECT dq.code, dq.trade_date,
           dq.close / NULLIF(LAG(dq.close) OVER (PARTITION BY dq.code ORDER BY dq.trade_date), 0)
           - 1 AS ret
    -- 🔴 口径变更 2026-09-02(DEC-212 §1.6 / PLAN 3.3):日收益序列必须前复权 ——
    --    除权日会在序列里插一根三成的假跌幅,把 pairwise 相关算歪(一只票的除权
    --    与另一只的真跌撞上 = 凭空的高相关;因子缺位的行 ret 为 NULL,被下面的
    --    `ret IS NOT NULL` 如实滤掉,不补零)。
    --    ⚠️ 上一行刻意不写百分号:psycopg 在 **SQL 注释里也解析占位符**(铁律 38③)——
    --       写这条注释的初版就踩了一次,被 `test_beta_and_corr_sql_execute` 当场抓住。
    FROM daily_quotes_qfq dq JOIN pos ON pos.code = dq.code
    WHERE dq.trade_date >= %(cutoff)s
)
SELECT a.code AS c1, b.code AS c2, corr(a.ret, b.ret) AS rho, COUNT(*) AS n
FROM r a
JOIN r b ON b.trade_date = a.trade_date AND b.code > a.code
WHERE a.ret IS NOT NULL AND b.ret IS NOT NULL
GROUP BY a.code, b.code
ORDER BY a.code, b.code
"""


def _holdings_corr_line() -> str | None:
    """持仓 pairwise 60d 日收益相关一行(<2 仓或失败返 None 不占行)· 高相关 ≥0.7 标 ⚠."""
    from datetime import timedelta

    try:
        with (
            db_session() as conn,
            conn.execute(_HOLDINGS_CORR_SQL, {"cutoff": today_cn() - timedelta(days=100)}) as cur,
        ):
            rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 头部信息行降级不阻断渲染主体
        logger.warning(f"evidence_pack_render · 持仓相关性计算失败 · {type(e).__name__}: {e}")
        return None
    pairs = [r for r in rows if r.get("rho") is not None and int(r.get("n") or 0) >= 30]
    if not pairs:
        return None
    cells = []
    for r in pairs[:15]:
        rho = float(r["rho"])
        mark = "⚠" if rho >= 0.7 else ""
        cells.append(f"{r['c1']}×{r['c2']} {rho:.2f}{mark}")
    # ⚠ 计数按全量 pairs 不按展示的前 15(复核轮:两者混用会在多持仓时少报)
    high_n = sum(1 for r in pairs if float(r["rho"]) >= 0.7)
    avg = sum(float(r["rho"]) for r in pairs) / len(pairs)
    # 口径标签用真 n(cutoff=100 自然日 ⇒ ~66 交易日,写死「60d」= 标签漂 · 铁律 38② 族)
    n_min = min(int(r["n"]) for r in pairs)
    return (
        f"持仓相关性(n≈{n_min} 交易日):{' · '.join(cells)}(均值 {avg:.2f} · ⚠≥0.7 共 {high_n} 对)"
        " —— 新买入与在场仓位高相关 = 集中度实质抬升,信息面供段2 参考"
    )


def position_discount(
    bias_ma5_pct: float | None,
    limit_times: int,
    ret5_pctile: float | None,
) -> float:
    """位置折价 D · **判据走 `record_decision._position_discount_factor` 单一真相**.

    🔴 **DEC-212 §1.1 / DEC-210 E-1(2026-09-02用户拍板)· 第四参 `inflow_confirm` 已删**
    (删除疫苗 · DEC-183 式:写清删了什么、为什么,免得下一个人当成漏了再加回来)。
    它原来喂 `_position_discount_factor(fund_leg1=...)`,作用是「连 2 日超大单净流入
    ⇒ D 上调到 ≥0.90」—— 即**用资金流把位置折价豁免掉**。审计 L11 F-03 现查:
    EOD 主力净流入与**当日**涨跌 ρ=0.354、与**次日** ρ=0.0085(117k 标的日),
    它是价格的同期镜像而非前瞻量 ⇒ 「资金确认」= 把「已经涨过」翻译一遍,
    再拿它去豁免「因为已经涨过所以折价」的那道闸,**净效果是把唯一的反转闸关掉**。
    ⇒ 资金流退出方向依据,只留否决(A10 扳机「非大幅流出」)与事实(证据包资金列)。
    ⚠️ **不要因为「少了一个参数」把它加回来**:翻案门 —— 要恢复须拿反证推翻上面这组实测(ρ 同日 0.354 · 次日 0.0085)。

    ⚠️ 批1 钦定(2026-08-09 ·用户拍板(略))· 重大变更需当场拍板

    此前本模块有一份**平行实现**(`_d_ma5`/`_d_limit`/`_d_ret5` 三个私有函数)。
    两份的折价表数值一致,但**输入量纲不同**:
        本模块副本   bias_ma5 用**百分数**(5.0 = 5%)· ret5_pctile 用 **0-100**
        账本权威     ma5_dev  用**分数**  (0.05 = 5%)· pct5d_pctile 用 **0-1**
    两边各自内部自洽,所以谁都没报错 —— 但这正是最危险的形态:
    **同一个概念两套约定并存,下一个改折价表的人只会改到一边**,而两边喂的是同一批决策。
    (与 1.1 `suggested_position_pct` 同族:那个已经因此让卡面数字差了 100 倍。)

    ⇒ 本函数保留原签名与量纲(调用方不动),**内部换算后转调权威函数**:
      账本那套有 DEC-170 U3 钦定 + 19 条单测锁,证据包这边没有 ⇒ 以它为准。
    ⚠️ 先收套**不改键名、不动阈值**(FIXPLAN:单独观察 EV 排序变化,不与 F0 放开叠加)。
    """
    from src.mcp_servers.record_decision import _position_discount_factor

    return _position_discount_factor(
        ma5_dev=(bias_ma5_pct / 100.0) if bias_ma5_pct is not None else None,
        consec_limit_ups=limit_times,
        pct5d_pctile=(ret5_pctile / 100.0) if ret5_pctile is not None else None,
    )


# 🔴 DEC-198(2026-08-21):`compute_ev` 已整函数退役 —— 它的两个输入(校准概率 ×
#    轨道先验赔率)都不是测量值(R2 第一性重审)。F0 的排序键与资格参考换 RR(真实价位)。
#    别把它加回来:p≡0.50 时 EV>0 ⇔ RR>1,旧闸本就是退化的 RR 闸(几何闸 = 显式化)。


def rr_target_ref(direction_target: float | None) -> tuple[float | None, str]:
    """RR 的目标价来源(单一优先级 · 返 (target, rr_basis))· DEC-198 / DEC-218 6-C.

    优先级:**方向地图 key_stocks[].target_price**(周研逐票更新 · 数周尺度)→ None(如实缺)。
    档案估值锚 mid 那一级已随档案家族退役(D10:缺目标价 = 「无外部目标价」,不是缺陷)。
    🔴 短窗口票通常没有方向目标 ⇒ 点火席行走 `ignition_board_target` 机械板幅;其余 RR 空缺
    如实标「目标价归庭裁」(F0 层不编数字)。
    """
    if direction_target is not None and direction_target > 0:
        return float(direction_target), "direction_target"
    return None, "none"


#: 点火席 / 涨停结构 —— 走机械短档目标的两个源标签(与 `build_shortlist._tag` 字面量同源)
IGNITION_SEAT_SOURCES: tuple[str, ...] = (
    "点火席",
    "涨停结构",
    "市场主线",
)  # DEC-234 A4:市场主线行同吃一板几何


def ignition_board_target(
    sources: list[str] | tuple[str, ...] | None,
    entry: float | None,
    limit_pct: float | None,
) -> tuple[float | None, str] | None:
    """点火席 / 涨停结构行的**机械短档目标** = `入场 ×(1 + 板幅)`(DEC-212 §1.4 · PLAN 3.6).

    ## 为什么点火池此前 100% 算不出 RR

    这些行的入围权归**信号自己**(DEC-203 第 2 步),它们不在任何 `key_stocks` 上、
    也多半没有 L2 档案 ⇒ `rr_target_ref` 的两级优先级(方向地图目标 → 档案锚 mid)
    双双落空 ⇒ 目标缺 ⇒ RR 缺 ⇒ 仓位缺 ⇒ **庭在 F0 表上看到一整片没有数字的行,裁不了**
    (实测 08-31:点火席行 RR 空占比 100%,而它们是 F0 的主体)。

    ## 「吃一板」是**几何假设**,不是研究目标价

    打板 / 首板接力这一类下注的短窗几何本来就是「一个板幅」——`board_rules.limit_pct`
    是已建的单一真相(1.14),这里一个新常量都没拍。
    🔴 它**只给短档**:中 / 长档仍 None —— 一个板幅撑不起数周 / 数月尺度的赔率,
    给中长档套用它 = 拿短窗假设冒充长窗研究结论(PREREG-D5 R4 只证明「可裁」,
    **不证明「目标价对」**;目标对不对归 `exit_quality` 的 `target_touched` 去量)。

    返回 `(target, 'ignition_board')`;不适用(非点火席行 / 无价 / 认不出板 / 新股无限制)
    返 `None` —— 与「算出来是 None」分得开。
    """
    if not sources or entry is None or entry <= 0:
        return None
    if not any(s in IGNITION_SEAT_SOURCES for s in sources):
        return None
    if limit_pct is None or limit_pct == float("inf") or limit_pct <= 0:
        return None
    return round(entry * (1.0 + limit_pct), 4), "ignition_board"


# ⚠️ DEC-181 钦定(2026-08-15)· 重大变更需用户当场拍板 · 不允许凭感觉删除
# 🔴 `core_odds_from_anchor` / `_CORE_MIN_LOSS_PCT`(core 轨按档案估值锚算赔率 · 凯利仓位输入)随 DEC-218 D5/D7
#    删除(2026-09-04):core 轨已退出下注层、凯利已随 DEC-198 退役、档案家族随 D2 退役 —— 三个前提一个不剩。


# ⚠️ DEC-203 钦定(2026-08-29 ·用户哲学层当场拍板)· 重大变更需当场拍板
#
# ## `tracks_for()` 已删除(不是标记退役,是删除 · DEC-183 疫苗)
#
# 它读 `coverage_dossier.track_affinity` 给票赋轨。**赋轨这件事本身是错的** ——
# 轨是「这一笔」的属性(由兑现窗口派生),不是「这只票」的属性。F0 在庭做判断之前生成,
# 它结构上不知道 T 和 basis。⇒ 本轮**撤回过两次**「换个地方赋轨」的方案
# (① `key_stocks` 加 track ② 档案 L2 赋轨),两次都不如「不赋轨」。
#
# ## 它死前留下的两组数字(保留 · 铁律 36.1 禁删清单第 2/4 类)
#
# ① **DEC-184 治好的那个病仍然真实**:旧码 `_pick_track` 为了「让行能进全局 EV 排序」
#    把多轨塌成一轨 —— 真核 5 只含 core 的档案里 **4 只被无声改判成 swing**,
#    而 core 与 swing 的退出铁律互相排斥。⇒ **排序不许跨组比较**(本轮改成跨窗口带不比较)。
# ② **v6 切换当晚 151 份档案全 retired ⇒ 档案读口归零**(旧 `v_dossier_current`,
#    已随 0179 删除并由 `v_dossier_l2_current` 取代 —— 那个视图排除 `deep_memo`,
#    而 deep_memo 是唯一还在产的类型 ⇒ 它是**结构上**永久空,不是一时空),
#    08-27/28 两日 core/swing **非持仓票 0 只/日**(v5 期 30~39 只/日);
#    08-28 主线直通 50 只里 **40 只 `track=NULL`**,其中 **29 只 `target_ref` 是有值的** ——
#    研究的活做完了,只差最后一格,而 `if rf_ok and track:` 同时管着 RR / 保本胜率 / 目标权重
#    ⇒ 三样全算不出、排到 279 行表的第 197 行以后。
#    🔑 **这两条合起来的教训**:一个「谁来填这一格」没想清楚的字段,
#       会在它的上游换代时**静默地把整条链清零,而所有指标都是绿的**。


# 🪦 市场级仓位系数读口 `_risk_factor_today`(DEC-261 D1 · DEC-283 R8 起恒 1.0)与每档 `risk_factor` / `risk_factor_basis` 两键
#    DEC-342 死件确认删(12-03):风险预算不乘任何市场级系数(环境只由环境档管一次)· 旧 F0 行里那两键照留可读、不再有读方


def compute_window_bands(
    *,
    entry: float | None,
    target: float | None,
    atr20_pct: float | None,
    mcap_yi: float | None,
    d_price: float | None,
    exposure_used_pct: float,
    band_used_pct: dict[str, float],
    same_industry_pct: float,
    gear_cap_pct: float | None = None,
) -> dict[str, dict[str, Any]]:
    """按 `WINDOW_BANDS` 逐档算几何(RR / 保本胜率 / 止损宽度 / 目标权重)· **F0 不挑档**.

    ## 为什么按档枚举而不是直接算一个数

    F0 不知道兑现窗口 T。⇒ 按档枚举,庭填 T 之后读它那一档 —— 这是「场景」不是「赋轨」。
    🔴 DEC-218 D7(2026-09-04):RR 线已退役 —— 每档印 RR / 保本胜率 / 止损 / 目标权重,
    **不判达线、不排序、不反解窗口上限**。
    🔴 DEC-218 ⑦:k 与单只上限自 DEC-214 起为单值 ⇒ 两档几何恒相同 ⇒ `WINDOW_BANDS` 收成
    一档 `bet`(T1-10)。本函数**不写死档数**,只跟着 `WINDOW_BANDS` 走。

    🔴 **零新常量**:档界取自 `realization.WINDOW_BANDS`,k 取自 `volatility.STOP_FLOOR_ATR_K`,
    单只上限取自 `position_sizing.SINGLE_CAP` —— 全是已拍板值,本函数一个数都没新拍。

    ⚠️ `entry/target/atr20` 任一缺 ⇒ 该档 `rr=None`(**如实缺,不猜**);
    `target ≤ entry` ⇒ 目标已越过,是**结论不是缺数据**(`rr_basis` 由调用方标)。
    """
    from src.analytics.position_sizing import compute_position_size
    from src.core.industry import SAME_INDUSTRY_CAP

    out: dict[str, dict[str, Any]] = {}
    for key, _lo, _hi in WINDOW_BANDS:
        label = band_label(key) or ""
        stop_dist = (
            min_stop_distance_pct(atr20_pct, stop_floor_k(label)) if atr20_pct is not None else None
        )
        stop_px = (
            round(entry * (1.0 - stop_dist / 100.0), 4)
            if entry is not None and stop_dist is not None
            else None
        )
        rr = rr_from_prices(entry, stop_px, target)
        d_val = d_price if d_price is not None else 1.0  # rule:sizing.risk_budget_only
        f_mcap = _mcap_win_factor(mcap_yi, label)
        size = basis = reason = binding = None
        solo = solo_binding = None
        if rr is not None or stop_dist is not None:
            try:
                _r = compute_position_size(
                    rr=rr,
                    size_discount=f_mcap,  # DEC-314 A-3:D 只印不乘
                    exposure_used_pct=exposure_used_pct,
                    # 🔴 DEC-214 C-3:`track_used_pct` 随分带 cap 一并从签名删除。
                    #    `band_used_pct` 形参保留(调用面不动),但它不再进仓位计算。
                    # 🔴 cap 仍为 None 的理由不变(DEC-203 §3.3 原样沿用 SAME_INDUSTRY_CAP 先例):
                    #    定值需分布证据,拍一个数 = 开新怯懦闸;占比上卡面,裁量交裁决庭。
                    same_chain_pct=same_industry_pct,
                    chain_cap=SAME_INDUSTRY_CAP,
                    stop_distance_pct=stop_dist,
                    gear_cap_pct=gear_cap_pct,  # #898 · 只进「今日可装下」,不碰独立仓位
                )
                size, basis = _r.size, _r.sizing_basis
                reason, binding = _r.reason, _r.binding_constraint
                solo, solo_binding = _r.solo_size, _r.solo_binding
            except Exception as e:  # noqa: BLE001 · 证据包可用性优先于本档
                logger.error(
                    f"evidence_pack_render · {key} 档仓位计算失败(降级 fallback · 不影响出包)· "
                    f"{type(e).__name__}: {e!s:.150}"
                )
                basis, reason = "fallback", "compute_error"
        out[key] = {
            "label": label,
            "rr": rr,
            "breakeven_p": breakeven_p_from_rr(rr),
            "stop_distance_pct": stop_dist,
            "stop_ref": stop_px,
            "d": d_val,
            "mcap_odds_factor": f_mcap,
            # ⭐ AUDIT-2026-08-31 A-06 · **独立仓位**(建议侧的答案 · 庭填 target_position_pct
            #    读的就是它)· 只按风险预算 ÷ 止损宽度算、再过市值折价与单只上限(DEC-314 A-3 · RR 只印 DEC-218 D7)。
            "solo_size": solo,
            "solo_binding": solo_binding,
            # ⚠️ `size_hint` 自本轮起降为**组合注记**(「今日这一档装得下多少」)——
            #    它会被 headroom / concentration 以及单信封分摊改写,
            #    **不再是庭该抄的那个数**(A-06 之前它是,那正是 27 只票被压成 0.0% 的通道)。
            "size_hint": size,
            "sizing_basis": basis,
            "sizing_reason": reason,
            "sizing_binding": binding,
        }
    return out


# ── F0 **八源**机械汇入(design_B §3.1 + v6 拍板 #3 主线直通第八源 + DEC-199 点火席)──
#    🔴 DEC-212 §1.1(2026-09-02):原第九源「资金z证据」退役 ⇒ 九源变八源。

_SQL_HOLDINGS = (
    "SELECT code, name, holding_horizon, intent_pct AS position_size "
    "FROM holdings WHERE closed_at IS NULL"
)
_SQL_USER_POOL = (
    "SELECT code, name, source, entry_stage FROM candidate_pool "
    "WHERE removed_at IS NULL AND source ILIKE '%%owner%%'"
)
_SQL_FIRED = (
    "SELECT DISTINCT code FROM trigger_ledger WHERE status = 'fired' AND disposed_at IS NULL"
)
# ⚠️ 批3 B3-2 钦定(2026-08-09 ·用户拍板 floor=0.50)· 重大变更需当场拍板
# 与 B3-1 同一个病:`composite_score` 落库真值域 **0-1**(early_footprint.py:245 明写),
# 旧码判 `>= 70` ⇒ 恒 0 命中,这一源从上线起从没进过 F0。
# 🔒 floor 按真分布定,不拍脑袋(近 6 个 score_date · n=430~665):
#      max 0.60~0.72 · p99 0.527~0.565 · p95 0.460~0.480
#      `>=0.70` 每日 0-1 只(六天里五天为 0)· `>=0.60` 每日 1-2 只 · **`>=0.50` 每日 14-19 只**
#   ⇒ 0.50 是唯一能让 `LIMIT 10` 稳定给满、又不会某天塌成 0 的档位。
# 🔴 DEC-263 E2 ②(2026-10-03):`early_footprint_scores` 池内停写 ⇒ 这一源改读博弈表**建仓签名 = true** 的票
#    (机构席位净买 ∧ 户数降 ∧ 横盘缩量 ∧ 筹码收敛 ∧ 调研升 ∧ 大宗机构接盘);`_FOOTPRINT_FLOOR` 随之退役
#    (floor 0.50 是 B3-2用户拍板的分数线,签名是三值不用分数线 —— 偏离供追认 · 回执 §2)。
_SQL_FOOTPRINT_TOP = """
SELECT code, block_inst_takeover_20d_yuan FROM stock_game_state_daily
WHERE trade_date = (SELECT MAX(trade_date) FROM stock_game_state_daily)
  AND accumulate_sig = 'true'
ORDER BY block_inst_takeover_20d_yuan DESC NULLS LAST, code LIMIT 10
"""


# 🔴 `_price_gated_text`(R7 价位否决卡面文案)已随 v6-C 语义翻转删除(2026-08-27):
#   F1 gate 列换红旗门后零调用方。「不是标记退役,是删除」(DEC-183 疫苗)。
#   price 型腿的「等价」语义未丢:dossier_gate 腿 rearm 改向研判场插队(批次二 #4),
#   进场结构走 record_trade_plan 武装腿,价到扳机响。


_SQL_ATR_BARS = """
SELECT code, high, low, close, close_raw FROM (
    SELECT code, high, low, close, close_raw,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) rn
    FROM daily_quotes_qfq WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
) t WHERE rn <= 25 ORDER BY code, rn
"""
# 🔴 口径变更 2026-09-02(DEC-212 §1.6 / PLAN 3.3)· 下面两条**改读 `daily_quotes_qfq`**:
#   两个数一起喂 `position_discount`(位置折价 D):`bias_ma5 = 现价/MA5 − 1` 与
#   `ret5_pctile` 都是**跨日比较**,除权日会让它们把「除权」读成「暴跌 ⇒ 位置很低 ⇒ 该折价少」。
#   ⚠️ `bias_ma5` 的分子 `close` 取自 `close_q`(原价);分母 MA5 走复权 —— 前复权把最新一根
#   归一到 1,所以复权 MA5 与今天的原价**同坐标系**(当日有因子时最新一根复权价 ≡ 原价)。
_SQL_MA5 = """
SELECT code, AVG(close) AS ma5 FROM (
    SELECT code, close, ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) rn
    FROM daily_quotes_qfq WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
) q WHERE rn <= 5 GROUP BY code
"""
_SQL_RET5_PCTILE = """
WITH r AS (
    SELECT code, trade_date, close, LAG(close, 5) OVER (PARTITION BY code ORDER BY trade_date) c5
    FROM daily_quotes_qfq
    WHERE trade_date <= %(d)s
      AND trade_date >= %(d)s - INTERVAL '25 days'
), latest AS (
    -- 🔴 2026-10-09:原 `DISTINCT ON (code) … ORDER BY code` 没按日期排 ⇒ 从 20 天窗里任取一行、不是最新一行
    --    (这个分位流到仓位折价 `pct5d_pctile`)· 窗 20 → 25 自然日(春节后首日仍够 LAG 5 根)
    SELECT DISTINCT ON (code) code, close / NULLIF(c5, 0) - 1 AS ret5
    FROM r WHERE c5 IS NOT NULL ORDER BY code, trade_date DESC
), ranked AS (
    SELECT code, PERCENT_RANK() OVER (ORDER BY ret5) * 100 AS pctile FROM latest
)
SELECT code, pctile FROM ranked WHERE code = ANY(%(codes)s)
"""
# 🔴 **DEC-212 §1.1 / DEC-210 E-1 · `_SQL_SUPER2D` 已整条删除**(删除疫苗 · 别再造一遍)
#
# 它查的是「近 2 日 super_large 净流入是否都 >0」,唯一消费方是 `position_discount` 的
# 第四参 `inflow_confirm` ⇒ `_position_discount_factor(fund_leg1=True)` ⇒ **D 上调到 ≥0.90**,
# 即「资金确认豁免位置折价」。L11 F-03:该量与次日涨跌 ρ=0.0085(同期镜像,零前瞻),
# 拿它豁免追高折价 = 把系统里唯一的反转闸关掉。参数删 ⇒ 这条查询同批删,
# **不留「查了不用」的中间态**(那种中间态正是下一个人把它接回去的入口)。
# ⚠️ 资金流的合法角色只剩两个:否决(A10 扳机「非大幅流出」)与事实(证据包 seg2 资金段)。
# ══ DEC-203 · 四类兑现依据的线索源(F0 摆线索,填 T 和 basis 是庭的活)══════════
#
# 🔴 **词表不是新造的** —— 四类 = DEC-119 门槛① 原文的四类催化剂
# (业绩/预告窗 · 产业链传导 · 主力建仓完成 · 题材点火),`realization.REALIZE_BASES` 单一真相。
# 🔴 **只摆事实,不打分、不推荐窗口** —— 「几天后」「已动几天」「第几棒」都是可核对的读数;
#    从读数推出 T 和 basis 是**判断**,归庭(哲学第 7 条「判断归 LLM,核对归机器」)。

#: ① earnings_window —— 最近一次业绩预告/快报(未来待披露走 packs 的 seg6_calendar)
_SQL_CLUE_EARNINGS = """
SELECT DISTINCT ON (code) code, ann_date, end_date, forecast_type, p_change_min, p_change_max
FROM earnings_forecast WHERE code = ANY(%(codes)s) ORDER BY code, ann_date DESC
"""
#: ② chain_leadlag —— 该票在哪条主线上、什么角色(上游/龙头已动几天由 _SQL_CLUE_BARS 现算)
_SQL_CLUE_CHAIN = """
SELECT direction_key, ks->>'code' AS code, ks->>'link_role' AS link_role
FROM active_directions, jsonb_array_elements(key_stocks) ks
WHERE status = 'active' AND ks->>'code' IS NOT NULL
"""
#: ②b 链上成员的近 7 根日线(算「连涨几天 + 5 日涨幅」· 一次取完,逐票查会把 20:08 拖垮)
#: 🔴 口径变更 2026-09-02(DEC-212 §1.6 / PLAN 3.3)· 改读 `daily_quotes_qfq` ——
#:    「连涨几天」「5 日涨幅」都是逐日比价,除权日会凭空造出一根断链(连涨被打断 / 5 日涨幅 −30%)。
_SQL_CLUE_BARS = """
SELECT code, trade_date, close FROM (
    SELECT code, trade_date, close,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) rn
    FROM daily_quotes_qfq WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
) t WHERE rn <= 7 ORDER BY code, trade_date DESC
"""
_CLUE_LIMIT_WINDOW_DAYS = 20
_SQL_CLUE_LIMIT = f"""
SELECT DISTINCT ON (code) code, limit_times, up_stat, first_time, limit_status, trade_date
FROM limit_list_daily
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
  AND trade_date >= %(d)s - INTERVAL '{_CLUE_LIMIT_WINDOW_DAYS} days'
ORDER BY code, trade_date DESC
"""

# ── DEC-203 · 在途下注承诺(**回填自 decisions,不是 F0 的判断**)────────────────
# 让庭一眼看见「这票已经有一笔在跑的承诺:几天到期、靠什么兑现」——
# 没有这一格,同一只票可能被两晚各下一次注、各挂一个互相矛盾的窗口,而没有任何东西显示冲突。
# 🔴 PG 侧 action_type 枚举只有 buy / conditional_buy(输入侧的 add* 已被映射)· 与闸门 17 同源
_SQL_STANDING_PROMISE = """
SELECT DISTINCT ON (stock_code) stock_code AS code,
       realize_window_td, realize_basis, realize_deadline, decision_date
FROM decisions
WHERE domain = 'stocks' AND stock_code = ANY(%(codes)s) AND voided_at IS NULL
  AND action_type IN ('buy', 'conditional_buy') AND realize_window_td IS NOT NULL
ORDER BY stock_code, decision_date DESC, created_at DESC
"""

# ── 资金 z 读数(四档合成 z · `swing_fund_leg_mkt`)· 🔴 **DEC-212 §1.1 起是事实不是入围券**──
#    查询本体一个字不改(数据供应不变);变的只是消费方:`_tag` 调用已删,z 落 `fund_z`
#    事实字段印在「资金角色」格。⚠️ 别因为「查了只用来印」就把它删掉 —— 事实展示是
#    资金流在 DEC-212 后仅剩的两个合法角色之一(另一个是 A10/S7 的否决型核对)。
#
# ⚠️ **日期口径**:`redflag_daily` 是 `trading_day_only`,而 `trade_date` 可以是周日
# (v6 起周日照常开庭)⇒ 直接按 `as_of = trade_date` 查会在周日**整源落空**,
# 而落空长得和「今天没有资金异常」一模一样(又一次「缺数据」与「有结论」混成同一张脸)。
# ⇒ 取 **≤ trade_date 的最近一个 as_of**,与包自己的 `data_date` 落到同一个交易日。
#
# 🔴 PLAN 1.13(DEC-210 · L5 F-02)· 两处改动:
#  ① **只剩 `swing_fund_leg_mkt` 一条腿** —— em 腿(`swing_fund_leg`)已整条退役:
#     它的 20 日窗 z 建在**中途换过定义的序列**上(07-07 前 em 主力 / 之后 71% ths 净额),
#     μ/σ 混两种定义;两腿同码同日 z **符号相反 50%**,而 em 腿单独贡献 31% 的资金候选。
#  ② **限数据龄** —— 原查只要 `state='pass' AND z IS NOT NULL`,**不看 `data_as_of`**:
#     em 腿 337 个 pass 行里 180 行(53%)数据龄 >5 天,z≥0.95 的 56 个命中里 30 个 >5 天、
#     25 个 >20 天、最早 2026-05-15。一条 4 个月前的资金异常不是弱证据,是**错证据**
#     (与点火线索限窗同理:时点属性过期即失效)。
_FUND_Z_MAX_AGE_TD = 3
#: 资金 z 的数据龄下限 = ≤ trade_date 最近 `_FUND_Z_MAX_AGE_TD + 1` 个交易日里最早那天(超龄的行不印)
_SQL_FUND_Z_FLOOR = f"""
SELECT min(trade_date) AS min_d FROM (
    SELECT trade_date FROM trade_calendar
    WHERE is_trading_day AND trade_date <= %(d)s
    ORDER BY trade_date DESC LIMIT {_FUND_Z_MAX_AGE_TD + 1}
) t
"""


def _fund_z_facts(conn: Any, trade_date: date_type, codes: Sequence[str]) -> dict[str, float]:
    """资金 z 事实列(🔴 重大修复 W3 · 2026-11-23:旗表不再落 `swing_fund_leg_mkt` ⇒ 直接调同一个计算函数
    `redflag_daily._flag_swing_fund_leg_mkt`,口径一个字不改)· 只收 pass 且有 z 的行 · 数据龄超 `_FUND_Z_MAX_AGE_TD` 交易日的不收."""
    from src.fetch.redflag_daily import _flag_swing_fund_leg_mkt

    got = conn.execute(_SQL_FUND_Z_FLOOR, {"d": trade_date}).fetchone()
    min_d = (got or {}).get("min_d") if isinstance(got, dict) else (got[0] if got else None)
    out: dict[str, float] = {}
    for code, row in _flag_swing_fund_leg_mkt(
        trade_date, {c: {} for c in codes}, conn=conn
    ).items():
        z = (row.get("detail") or {}).get("z_vs_self_baseline")
        da = row.get("data_as_of")
        if row.get("state") != "pass" or z is None:
            continue
        if min_d is not None and da is not None and da < min_d:
            continue
        out[str(code)] = float(z)
    return out




def _streak_and_ret5(bars: Sequence[tuple[Any, float | None]]) -> tuple[int, float | None]:
    """(连涨天数, 5 日涨幅%) · `bars` 按 trade_date DESC · 不足则如实给出能算的部分。"""
    closes = [c for _d, c in bars if c is not None]
    streak = 0
    for a, b in zip(closes, closes[1:], strict=False):
        if a > b:
            streak += 1
        else:
            break
    ret5 = (
        round((closes[0] / closes[5] - 1.0) * 100.0, 2)
        if len(closes) >= 6 and closes[5] > 0
        else None
    )
    return streak, ret5


_SQL_PACKS = """
SELECT code, rendered_md, pack, coverage FROM evidence_pack_daily
WHERE trade_date = %(d)s
"""
_SQL_MANIFEST = """
SELECT status, total, degraded_n, built_at, note, input_coverage FROM evidence_pack_manifest
WHERE trade_date = %(d)s
"""


def _build_realize_clues(
    conn: Any,
    codes: list[str],
    trade_date: date_type,
    packs: dict[str, dict[str, Any]],
    ignition_rows: list[dict[str, Any]],
    readings: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """四类兑现依据的**线索**(不是判断)· 逐块 try,缺哪一类只丢哪一类。

    `readings`(A4):D0 读数 `{code: CrowdingReading}` —— `chips` 类**只从这里取**,不另查库
    (同一只票同一个量在 F0 行里只算一次);整列取数失败时调用方传 `{}` ⇒ 该类留空,注记已拉红。

    返回 `{code: {earnings|chain|chips|ignition: {...}}}` ——
    每一类都只放**可核对的读数**(几天后 / 已动几天 / 获利盘% / 第几板),
    从读数推出 `realize_window_td` 与 `realize_basis` 是**庭的判断**,本函数不碰。
    """
    out: dict[str, dict[str, Any]] = {c: {} for c in codes}
    p = {"codes": codes, "d": trade_date}

    def _blk(name: str, fn: Any) -> None:
        # D.12 M5:每类包保存点 —— 一类 SQL 抛错(如 0302 未迁的 catalyst_facts)只回滚这一段,
        # 否则事务 aborted ⇒ 20:08 出包后续 SQL 全挂
        try:
            with _savepoint(conn):
                fn()
        except Exception as e:  # noqa: BLE001 · 一类线索失败不拖垮其余三类
            logger.warning(
                f"evidence_pack_render · 兑现线索[{name}]取数失败(该类留空 · 卡面显 —)· "
                f"{type(e).__name__}: {e!s:.150}"
            )

    # ① earnings_window —— 未来待披露(seg6_calendar,已在 packs 内)+ 最近一次预告/快报
    def _earnings() -> None:
        for code in codes:
            cal = ((packs.get(code) or {}).get("pack") or {}).get("seg6_calendar") or {}
            due = [e for e in (cal.get("earnings_due") or []) if str(e.get("kind")) == "due"]
            cell: dict[str, Any] = {}
            if due:
                try:
                    from datetime import date as _d

                    dt = _d.fromisoformat(str(due[0]["date"]))
                    cell["due_in_days"] = (dt - trade_date).days
                    cell["due_date"] = str(due[0]["date"])
                except (KeyError, TypeError, ValueError):
                    pass
            if cell:
                out[code]["earnings"] = cell
        for r in conn.execute(_SQL_CLUE_EARNINGS, p).fetchall():
            c = str(r["code"])
            cell = out.setdefault(c, {}).setdefault("earnings", {})
            cell["last_ann"] = str(r["ann_date"]) if r["ann_date"] else None
            cell["forecast_type"] = r["forecast_type"]
            cell["pct_min"] = float(r["p_change_min"]) if r["p_change_min"] is not None else None
            cell["pct_max"] = float(r["p_change_max"]) if r["p_change_max"] is not None else None
            if r["ann_date"]:
                cell["ann_days_ago"] = (trade_date - r["ann_date"]).days

    # ② chain_leadlag —— 该票在哪条主线什么角色 + 同链龙头/上游已动几天
    def _chain() -> None:
        members = [dict(r) for r in conn.execute(_SQL_CLUE_CHAIN).fetchall()]
        if not members:
            return
        all_codes = sorted({str(m["code"]) for m in members} | set(codes))
        bars: dict[str, list[tuple[Any, float | None]]] = {}
        for r in conn.execute(_SQL_CLUE_BARS, {"codes": all_codes, "d": trade_date}).fetchall():
            bars.setdefault(str(r["code"]), []).append(
                (r["trade_date"], float(r["close"]) if r["close"] is not None else None)
            )
        move = {c: _streak_and_ret5(b) for c, b in bars.items()}
        by_dir: dict[str, list[dict[str, Any]]] = {}
        for m in members:
            by_dir.setdefault(str(m["direction_key"]), []).append(m)
        for m in members:
            c = str(m["code"])
            if c not in out:
                continue
            dk = str(m["direction_key"])
            # 「上游已动几天」= 同链 leader/upstream 里**连涨天数最长**的那个(取最强信号)
            peers = [
                x
                for x in by_dir.get(dk, [])
                if str(x.get("link_role")) in ("leader", "upstream") and str(x["code"]) != c
            ]
            # 🔴 ISSUE-0831E ①(2026-09-18):**读数必须带主语** —— 连同那只同链票是谁、什么角色一起记下。
            #    此前卡面只印 `上5连+38.7%`,挑战 agent 把它读成**本票**近 5 日 +38.7%(08-31 · 300308),
            #    而它其实是同链龙头 / 上游那一只的读数(同一个数同时出现在 5 只不同票上)。
            #    排序键与旧码逐字相同(连涨天数 → 5 日涨幅)· 并列时取先出现的那只(max 的稳定性)。
            _cands = [(move[str(x["code"])], x) for x in peers if move.get(str(x["code"]))]
            best_pair = max(_cands, key=lambda t: (t[0][0], t[0][1] or -999.0)) if _cands else None
            best = best_pair[0] if best_pair else None
            self_mv = move.get(c)
            out[c]["chain"] = {
                "direction_key": dk,
                "link_role": m.get("link_role"),
                "peer_code": str(best_pair[1]["code"]) if best_pair else None,
                "peer_role": str(best_pair[1].get("link_role")) if best_pair else None,
                "peer_n": len(peers),
                "peer_streak_d": best[0] if best else None,
                "peer_ret5_pct": best[1] if best else None,
                "self_streak_d": self_mv[0] if self_mv else None,
                "self_ret5_pct": self_mv[1] if self_mv else None,
            }

    # ③ capital_accumulation —— **筹码脚印**(DEC-212 §1.3 / DEC-210 E-3 · 2026-09-02 拍板)
    #
    # 🔴 **键名从 `capital` 改成 `chips`** —— 这不是美化,是防「同一个键两个含义」:
    #    2026-09-02 前这一格里有 `main_net20_yi`(主力 20 日净额),现在整格换成筹码脚印。
    #    留用旧键 = 历史行与新行长得一样而含义相反,正是本项目栽过多次的形态
    #    (`shortlist_daily.realize_clues` 里 2026-09-02 前的 `capital` 键含净流入,新行没有)。
    # 🔴 basis 枚举 `capital_accumulation` **保留**(「庄」的语义用户要留),
    #    换的只是**证据集合**:必须是**非镜像量**(筹码分布是持仓结构,不是当日成交镜像)。
    # 四件脚印:获利盘 / 筹码宽度 / 股东户数下降 / 缩量箱体。
    def _chips() -> None:
        # 🔴 键名带口径(A4):`chip_width_pct` = 筹码宽(2026-11-06 换源起 = tushare (95−5)÷50 分位 · 此前 iFinD 90% 区间宽 ÷ 中点;
        #    旧键 `chip_range_pct` 在 2026-09-17 前落库的行里是
        #    70% 区间)· `holders_trend_pct` = 长窗趋势(旧键 `holder_chg_pct` 是单步差)—— 换键不留用,
        #    与 2026-09-02 `capital` → `chips` 同一条纪律:`shortlist_daily.realize_clues` 是落库的历史。
        for c in codes:
            rd = (readings or {}).get(c)
            if rd is None:
                continue
            cell = {
                "winner_rate": rd.winner_rate,
                "chip_width_pct": rd.chip_width_pct,
                "holders_trend_pct": rd.holders_trend_pct,
                "holders_as_of": str(rd.holders_date) if rd.holders_date else None,
                "holders_base_as_of": str(rd.holders_base_date) if rd.holders_base_date else None,
                "holders_span_days": rd.holders_span_days,
                "box_width_pct": rd.box_width_pct,
                "amt_ratio_20v20": rd.amt_ratio20,
            }
            cell = {
                k: (round(v, 2) if isinstance(v, float) else v)
                for k, v in cell.items()
                if v is not None
            }
            if cell:
                out[c]["chips"] = cell

    # ④ theme_ignition —— 连板 / 首封 / 点火席那几个量
    def _ignition() -> None:
        for r in conn.execute(_SQL_CLUE_LIMIT, p).fetchall():
            c = str(r["code"])
            if c not in out:
                continue
            out[c]["ignition"] = {
                "limit_times": int(r["limit_times"]) if r["limit_times"] is not None else None,
                # `up_stat` = 「M 天 N 板」原文(如 `3/4`)· 覆盖率高于 limit_times 且信息更全
                "up_stat": r["up_stat"] if str(r["up_stat"] or "") != "0/0" else None,
                "first_limit_time": str(r["first_time"]) if r["first_time"] else None,
                "limit_status": r["limit_status"],
                "days_ago": (trade_date - r["trade_date"]).days if r["trade_date"] else None,
            }
        for q in ignition_rows:
            c = str(q.get("code"))
            if c not in out or not q.get("qualified"):
                continue
            cell = out[c].setdefault("ignition", {})
            cell["boards"] = q.get("boards")
            cell["ignition_kind"] = q.get("ignition_kind")
            cell["theme_key"] = q.get("theme_key")
            cell["seal_ratio"] = float(q["seal_ratio"]) if q.get("seal_ratio") is not None else None

    # ⑤ 催化事实(DEC-287 L-4 · `catalyst_facts` · 只作读数不加权)· 表不在 / 读失败 ⇒ 该格「催—」
    def _catalyst() -> None:
        from src.fetch.catalyst_facts import read_live

        for c, rows in read_live(conn, codes, trade_date).items():
            if c in out:
                # 🔴 2026-10-14:行里 `trade_date`(date)/ `ts`(datetime)原样进 realize_clues ⇒ F0 表落库
                #    JSONB 序列化 TypeError ⇒ **当晚整张 shortlist_daily 落不了**(record_decision 拿不到 size_hint)。
                #    10-13 没炸只因当时催化表还没有活行。按本文件约定落 ISO 串(见 `_clue_date`:JSONB 只存得下串)。
                out[c]["catalyst"] = [
                    {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()}
                    for r in rows
                ]

    _blk("earnings", _earnings)
    _blk("chain", _chain)
    _blk("chips", _chips)
    _blk("ignition", _ignition)
    _blk("catalyst", _catalyst)
    return out


def _campaign_gene_txt(
    campaign_role: str | None,
    gene: dict[str, Any] | None,
    fund_z: float | None = None,
    winner_rate: float | None = None,
) -> str:
    """资金博弈角色 + 游资拉板基因 + **资金 z 事实** 一格文本(**纯函数 · 只摆事实不打分**).

    ⚠️ 缺项一律**不显示那一段**,不填 0 也不填「—」占位 —— 「没被拉过板」与
    「拉板花 0 亿」是两件事(`seal_cost_yi=NULL` 的语义见 0203 迁移 docstring)。

    🔴 **DEC-212 §1.4 / PLAN 3.16(2026-09-03)· 「拉板基因」= 画像,不是资格**
    (与 DEC-199 ⑤「筹码集中当画像不当闸」同款)。本列**不给任何入围券、不改任何仓位**;
    标了 `hot_money_vehicle` 的票要下注,走的是**和别的票同一道门** ——
    D2 突破腿资格(降腿只剩跌势两条:价 ≤ MA20 · pre5 < 下限;距点火 / 离点火位只印 · DEC-298),
    由 `trigger_ledger._arm_one` / `record_trade_plan` 机械核,**没有按来源开的豁免口**。
    验收仪器 = `decision_winrate_strata` 第 12 维 `campaign_role`(读 `tn='t1'` 那一档)。

    🔴 **`fund_z` 是 DEC-212 §1.1 / E-1 给资金 z 安排的新落点**:它 2026-09-02 前是
    F0 第九个**入围源**(那句 _tag 调用已删),现退成**事实**印在本格 ——
    「资金流退出方向依据,只留否决与事实」。**印它 ≠ 用它**:本格不进任何排序键、
    不进任何闸;庭要不要看它,是庭的事。
    ⚠️ 缺 z(整源缺位 / 该票无读数)⇒ **不印这一段**,不印 0 —— 「没读到」与「z=0」
    是两件事,而混成一张脸正是本项目栽过多次的那个形态。

    ⇒ 本格现在同时住着**两个降级过的东西**(拉板基因 · 资金 z):**同一条纪律** ——
    它们都只回答「事实是什么」,都不回答「该不该买、该买多大」。

    🔴 A4(2026-09-17)三处口径:① 资金 z 印 `资金z20d/全史`(点火榜那个是 `资金z5d/60d`,同票可符号相反 `#619`);
    ② 基因的 `seal_cost_yi` 是 180 天涨停日封单中位,印「封板成本」(与点火榜同名 · `#576` ⑤);
    ③ 上压 ≡ 100 − 获利盘,获利盘取**调用方传的 D0 读数**(`winner_rate`)——基因表那列内容是 T−1(`#474`),
    同一行 `筹` 格印获利 51% 而这格按 14% 算上压,就是一行里自相矛盾。没传 ⇒ 不印上压。
    """
    g = gene or {}
    bits: list[str] = []
    if fund_z is not None:
        # 正负都印(带符号):流出侧同样是事实,只印流入 = 又一次「只报支持结论的那一半」
        bits.append(f"{LABEL_FUND_Z_F0}{float(fund_z):+.2f}")
    if g.get("circ_mv_yi") is not None:
        bits.append(f"流通{float(g['circ_mv_yi']):.0f}亿")
    if g.get("seal_cost_yi") is not None:
        bits.append(f"封板成本{float(g['seal_cost_yi']):.2f}亿")
    hmg = g.get("hot_money_gene") or {}
    if hmg.get("max_boards"):
        bits.append(f"最高{hmg['max_boards']}板")
    if hmg.get("limit_n"):
        bits.append(f"涨停{hmg['limit_n']}次")
    if hmg.get("lhb_n"):
        bits.append(f"龙虎{hmg['lhb_n']}次")
    if winner_rate is not None:
        # 上方套牢占比 ≡ 100 − 获利盘比例(恒等式 · 0204 撤了那一列就是因为它是纯派生)
        bits.append(f"上压{100 - float(winner_rate):.0f}%")
    head = f"**{campaign_role}**" if campaign_role else "—"
    return head + (("　" + "·".join(bits)) if bits else "")


#: 包头版本标(每加一张新页 / 一处新读法就加一项 · 读包的人据此知道包按哪版设计建)
RENDER_FEATURES_LINE = (
    "render_features: 一票一源(DEC-306 · 主线页龙头按归属 · 成员标归属 / 挂名 · 取代 M-1 龙头去重) · 对照名(M-2 · 主线页「裁对照」块 + 〔方向图:X〕) · "
    "板块吸筹页(M-3 · 主线页之后) · 🧭 归属页(DEC-306 · 主线页之后) · W1-F 2026-10-14"
)


def _savepoint(conn: Any) -> Any:
    """读失败只回滚这一段的上下文(psycopg 事务里一条 SQL 抛错 ⇒ 后续查询全部 aborted).

    `conn` 可以是连接(有 `.transaction`)或游标(`build_shortlist` 收到的是游标 ⇒ 走 `.connection`);
    都没有(单测假连接)⇒ 空上下文,行为与不包一样。
    """
    tx = getattr(conn, "transaction", None)
    if not callable(tx):
        tx = getattr(getattr(conn, "connection", None), "transaction", None)
    return tx() if callable(tx) else contextlib.nullcontext()


def _campaign_anchor_tag(anchor_raw: str, disclosure: _fpr.AnchorDisclosure | None = None) -> str:
    """资金角色格尾巴 `〔研判场文@MM-DD〕`(`#516` ②)· 锚日早于最近一次业绩披露时并印 📢(ISSUE-0823C).

    锚日戳缺 / 不是 ISO 串 ⇒ `@?`(锚日不明,📢 也判不了 —— 不猜)。
    """
    base = f"研判场文@{anchor_raw[5:10] if len(anchor_raw) >= 10 else '?'}"
    return f"〔{base}{(' · ' + disclosure.tag()) if disclosure is not None else ''}〕"


# rule:redflag.hard_no_bet
# rule:stop.floor_atr
def build_shortlist(conn: Any, trade_date: date_type) -> dict[str, Any]:
    """F0 八源机械汇入 + F1 档案门 + F3 轨内 RR 预排(DEC-198)· 返 {rows, notes, phase, ignition_rows}

    八源 = 持仓 / user_self / **主线直通**(v6 拍板 #3 · 取代 DEC-186 的(略))/
    fired未处置 / 足迹 / LHB聚焦 / 涨停结构 / **点火席**(DEC-199 ·
    t1_qualifier_daily 当日 qualified 的 ladder/limit_wave/catalyst_direct;theme_news
    成员不进主表,按题材聚合进点火席附表 —— 题材内谁最适合被炒是判断,归庭)
    (真相 = 本函数内的 `_tag` 调用清单,别处别抄数字)。
    🔴 **九源 → 八源(DEC-212 §1.1 / E-1 · 2026-09-02)**:第九源「资金z证据」退役,
    z 降为事实印在「资金角色」格(见函数体内那段删除疫苗)。

    **分两池**(DEC-203 第 2 步):研究池 = 主线直通 / user_self(入围权归产业研究);
    点火池 = 点火席 / 涨停结构 / LHB聚焦 / 足迹(信号自己入围)。
    `持仓` 与 `fired未处置` 不属任何池 —— 它们是**已经在场上**的票,不是「谁提名的」问题。
    """
    # 🔴 conn-or-cursor 归一(2026-09-04 · 步 9b 顺手治同族老病):`render_pack_file` 传进来的是 Cursor,
    #    而本函数下游多处在它上面调 `.cursor()`(`load_entry_contexts` = ISSUE-0903L 真病根;
    #    `holdings.origin_rows` / `fill_cycle_origin` 同样每晚静默返空 ⇒ 来源标签缺位)。
    #    psycopg3 `Cursor.connection` 回指真连接;假连接(单测)没有该属性 ⇒ 原样。
    conn = getattr(conn, "connection", conn)
    packs: dict[str, dict[str, Any]] = {}
    for r in conn.execute(_SQL_PACKS, {"d": trade_date}).fetchall():
        packs[str(r["code"])] = dict(r)

    sources: dict[str, list[str]] = {}

    def _tag(code: str, src: str) -> None:
        sources.setdefault(code, []).append(src)

    _ps_readpath = "list_active"
    try:
        from src.db import holdings as _holdings_db

        _hold_rows = [dict(r) for r in _holdings_db.list_active()]
    except Exception as e:  # noqa: BLE001 · 出包可用性优先,但降级必须看得见(不静默)
        logger.error(
            f"evidence_pack_render · holdings.list_active 失败,退回 raw 列 —— "
            f"**已用敞口会被高估、可分配空间会被低估**(A-01)· {type(e).__name__}: {e!s:.150}"
        )
        _hold_rows = [dict(r) for r in conn.execute(_SQL_HOLDINGS).fetchall()]
        _ps_readpath = "raw_column_fallback"
    holdings = {str(r["code"]): str(r["name"] or "") for r in _hold_rows}
    # 🪦 DEC-332 §5.3(2026-11-11):全部持仓都是系统管的仓 ⇒ 持仓行不再挂「[系统] / [自主]」来源标签(DEC-215 §1.4 归因面退役 · 视图只留作历史)
    # 🔴 DEC-203:`hold_horizon`(持仓票赋轨的入口)已删 —— F0 不再赋轨。
    #    DEC-218 D5:`holdings.holding_horizon` 冻结为历史列(新行 NULL)⇒ 它**不再是**任何分组键;
    #    ⑦ 之后信封只有一档,`_track_used` 只剩一个键(`BET_BAND`)= 实仓市值面合计。
    # DEC-181 · 组合已用敞口 + 轨级已占比(仓位夹取的两个入参)
    # ⚠️ 口径(A-01 订正 2026-08-31):求和的是 `list_active()` 读出的 **派生真占比**
    # (市值 ÷ 账户权益 · `position_size_basis='derived'`);账户 cash 缺失等情况下该行仍是
    # `fallback` 意图值 —— **逐行 basis 就在行里,不再靠猜**。
    # 🔴 上一版这里写着「宁可略高估已用敞口(夹得更紧)也不漏夹」——**那个取向在本链上是错的**:
    #    这条链的下游是「今天还能给新候选分配多少空间」,高估已用 = 少推票,而不是更安全。
    #    真正的风控闸在 `record_decision` 闸门 15(它有自己的口径),不靠本处估高来兜底。
    # 🔴 DEC-214 C-1 / PLAN 5.6(2026-09-03)· 埋伏席的候选面 = **挂着等点火观察腿的票**
    #    (旧判据 `unbounded or t_max_td > 40` 在 T≤10 世界里两个析取项恒假 ⇒ 席位永久空置,
    #     而且不报错不变红,只是每天少印一行 · 铁律 43「能跑 ≠ 在起作用」)。
    _ignition_watch_codes = read_ignition_watch_codes(conn)

    _exposure_used = 0.0
    #: 实仓市值面(`list_active()` 读时派生)= **信封分母的唯一口径**(DEC-215 §1.1)
    #: DEC-218 ⑦:单档 ⇒ 单键;不再按 `holding_horizon` 分组(D5 冻结列 · 新行 NULL)。
    _track_used_mkt: dict[str, float] = {BET_BAND: 0.0}
    for r in _hold_rows:
        try:
            ps = float(r.get("position_size") or 0.0)
        except (TypeError, ValueError):
            continue
        _exposure_used += ps
        _track_used_mkt[BET_BAND] += ps
    # ⭐ DEC-215 §1.1 · 信封分母 = 实仓市值面 —— 庭裁目标权重覆盖段已整段删除。
    #    这里**刻意不是**「先算一个再覆盖」:分母只有一个口径,没有第二条分支可漂。
    #    ⚠️ `decisions.target_position_pct` 从此**不影响** `_track_used`(用例钉在
    #    `test_audit0831_batch2.py` · 「庭裁改目标 ⇒ 分母不动」是本次改动的核心不变量)。
    _track_used: dict[str, float] = dict(_track_used_mkt)
    # 🔴 #898(2026-10-13 · DEC-283 R1):「今日可装下」把环境档总仓上限也算进去 —— 快核按档位拦新买,
    #    只按现金线算会在超档夜印出正数(10-12 夜实仓 78.6% > 正常档 70% 仍印 9.6%)。读不到 ⇒ None = 旧口径并写明。
    _gear_cap, _gear_note = machine_gear_cap(conn, trade_date)
    # 🔴 DEC-332 §5.3(2026-11-11):全系统仓 —— 信封按全部实仓算(DEC-287 H-2 来源拆分退役)
    # ⚠️ 2026-08-16用户拍板口径 · 行业归属按**主营**(申万 L3),与叙事标签 direction_key 分开:
    #   「AI链只是一个宽泛的概念,但个股属于封测还是光模块还是 PCB 需要细化…
    #    然后我们后期的分析和闸门才不会因为他是同一个产业链上的不同板块判断错」
    # 🔴 同行业已占比是 `compute_position_size` 的 `same_chain_pct` 入参。
    #    ⚠️ **原注释写「那个插座自 DEC-181 起从没有调用方传过值,集中度夹取一直是死代码」,
    #       已过期** —— 本文件 :446 现在真传 `same_chain_pct=same_industry_pct`。
    #    仍然成立的那一半:`chain_cap` **有意留 None**(DEC-203 §3.3 沿用 SAME_INDUSTRY_CAP 先例,
    #    占比上卡面、裁量交庭,不拍新 cap)⇒ **夹取分支确实不生效,但那是设计不是死代码**。
    #    🔑 两者差别很大:前者读起来像「有人忘了接线」,后者是「有人决定不夹」。
    _ind_hold: dict[str, float] = {}
    try:
        from src.core.industry import exposure_by_industry
        from src.core.industry import resolve as _resolve_industry

        _hold_tags = _resolve_industry([str(r["code"]) for r in _hold_rows])
        _ind_hold = exposure_by_industry(_hold_rows, _hold_tags)
    except Exception as e:  # noqa: BLE001 · 行业解析失败不许拖垮 20:08 出包
        logger.warning(f"evidence_pack_render · 行业敞口解析失败 · {type(e).__name__}: {e!s:.120}")

    # DEC-218 6-C(2026-09-04):档案读口(`v_dossier_l2_current` 第八源 / L2 陈旧标记)整体退役。

    for c in holdings:
        _tag(c, "持仓")
    for r in conn.execute(_SQL_USER_POOL).fetchall():
        _tag(str(r["code"]), "user_self")
    # ══ 第八源 · 主线直通(v6-C 语义翻转 2026-08-27 拍板 #3 · AUDIT §3-2)══════════════
    #
    # F0 名单若只由当日流量 tag 决定 ⇒ 深研资产没有提名权、只有否决权 —— ISSUE-0815J
    # 实测(9/9 vs 1/15 单变量分离:「不是分低被淘汰,是根本没入口」)。2026-08-16 的
    # 修法是「档案提名」源(bet_ready 过的档案直通),但档案冻结后 14-30 天静默枯死
    # (提名走快层新鲜度)⇒ v6 指定新提名源:**active 主线 key_stocks 直通 F0 ∧ 红旗
    # hard 全绿**;不指定 = 机器④回归(裁决庭只在已想到的票里挑)。
    # 历史论证细节(为什么加源不放宽 WHERE / 42% 噪声源)走 git 本段旧版。
    #
    # ## 提名判据 = 闸门 18 的放行判据(同一个判据,不许各写一份)
    # 判据收口 `src.db.redflag_gate`(与闸门 18 同答案 · ISSUE-0815X 疫苗:
    # 提名的票闸不会随后硬拒,否则白裁一轮且看不出是提名错还是闸错)。
    #
    # 🔴 **不设上限、不截断**:主线 key_stocks 本来就是最该上桌的(哲学第7条 ·
    # v7.1 违规 3 禁按数量截断)。轨内排序(DEC-184 · DEC-198 键=RR)负责各归各轨。
    _nom_skipped: list[str] = []
    try:
        from src.db.redflag_gate import read_redflags_bulk, redflag_verdict

        _ml_codes: list[str] = []
        for _r in conn.execute(
            "SELECT DISTINCT ks->>'code' FROM active_directions, "
            "jsonb_array_elements(key_stocks) ks WHERE status='active' "
            "AND ks->>'code' IS NOT NULL"
        ).fetchall():
            _c = _r[0] if not isinstance(_r, dict) else next(iter(_r.values()))
            if _c:
                _ml_codes.append(str(_c))
        if _ml_codes:
            _ml_flags = read_redflags_bulk(conn, _ml_codes, today=trade_date)
            for _code in _ml_codes:
                _v = redflag_verdict(_ml_flags[_code])
                if _v.ok:
                    _tag(_code, "主线直通")
                else:
                    # 主线票被 hard 旗/缺数拦在 F0 外 —— 必须看得见,不能静默
                    _nom_skipped.append(f"{_code}({_v.code})")
    except Exception as e:  # noqa: BLE001 · 提名失败不许拖垮 20:08 出包(降级=退回七源)
        logger.error(
            f"mainline_nominate_failed · 主线直通源不可用(F0 退回七源 · 主线本日无直通权)· "
            f"{type(e).__name__}: {e!s:.200}"
        )
    if _nom_skipped:
        logger.warning(
            f"evidence_pack_render · 主线直通拦下 {len(_nom_skipped)} 只"
            f"(hard 红旗命中/缺数 ⇒ 雷解除前不上桌)· {', '.join(_nom_skipped[:12])}"
        )
    # ══ 第九源 · 点火席(DEC-199 · 2026-08-21 晚 3 · PLAN §4.3)═══════════════
    # t1 快道的 F0 入口:当日点火 qualified 的票(直入类三源逐票;theme_news 只进附表)。
    # 读失败降级 = 退回八源(点火席当日无提名权),不拖垮 20:08 出包。
    ignition_rows: list[dict[str, Any]] = []
    ignition_qualified: set[str] = set()
    ignition_read_failed = False  # 读失败 ≠ 今日无点火(留白≠中性 · 复核轮 MINOR-1)
    try:
        from src.db.t1_fast_lane import read_today_qualifier_rows

        ignition_rows = read_today_qualifier_rows(conn, trade_date)
        for _q in ignition_rows:
            if _q.get("qualified") and str(_q.get("ignition_kind")) != "theme_news":
                _c = str(_q["code"])
                ignition_qualified.add(_c)
                if "点火席" not in sources.get(_c, []):
                    _tag(_c, "点火席")
        # 附表判读素材:每行 join 基因事实摘要(4.3c 判读要点的输入 —— 只摆事实不打分)
        if ignition_rows:
            from src.db.t1_fast_lane import read_gene_rows as _read_genes

            _ig_genes = _read_genes(
                conn, sorted({str(q["code"]) for q in ignition_rows}), trade_date
            )
            for _q in ignition_rows:
                _g = _ig_genes.get(str(_q["code"]))
                if _g:
                    _q["gene"] = {
                        "gene_date": _g.get("trade_date"),
                        "mcap_yi": float(_g["mcap_yi"]) if _g.get("mcap_yi") is not None else None,
                        "chip_range_pct": (
                            float(_g["chip_range_pct"])
                            if _g.get("chip_range_pct") is not None
                            else None
                        ),
                        "winner_rate": (
                            float(_g["winner_rate"]) if _g.get("winner_rate") is not None else None
                        ),
                        "holders_chg_pct": (
                            float(_g["holders_chg_pct"])
                            if _g.get("holders_chg_pct") is not None
                            else None
                        ),
                        "negative_flags": _g.get("negative_flags"),
                    }
    except Exception as e:  # noqa: BLE001 · 点火席失败退回八源
        ignition_read_failed = True
        logger.warning(
            f"evidence_pack_render · 点火席源不可用(F0 退回八源)· {type(e).__name__}: {e!s:.150}"
        )
    # ══ 第十源 · 市场主线(DEC-234 A4 · 2026-09-19用户拍板)═══════════════════════
    # 候选面第一项(市场主线页的龙头 / 首板 / 二板 / 高位卡位票 + 簇内未涨停强候选)此前**没有 F0 行**
    # ⇒ 庭「买多大 = 抄 F0 独立仓位列」对第一项无物可抄(F5 现查:09-18 六只主线龙头 0/6 有 F0 行)。
    # 不设红旗门(F0 红旗列自己印 · advisory 旗上桌必答 · hard 旗闸门 18 代码层同判);
    # 目标价默认「点火席·吃一板」几何(`IGNITION_SEAT_SOURCES` 已含本源)。读失败 / 表列未建 ⇒ 退回九源并留痕。
    _ml_core = (
        "WITH m AS (SELECT * FROM market_mainline_daily WHERE trade_date = "
        "  (SELECT max(trade_date) FROM market_mainline_daily WHERE trade_date <= %(d)s) AND rank <= %(n)s) "
        "SELECT DISTINCT code FROM ("
        "  SELECT leader_code AS code FROM m WHERE leader_code IS NOT NULL "
        "  UNION SELECT jsonb_array_elements_text(first_boards) FROM m "
        "  UNION SELECT jsonb_array_elements_text(second_boards) FROM m "
        "  UNION SELECT jsonb_array_elements_text(high_boards) FROM m) t WHERE code IS NOT NULL"
    )
    _ml_surge = (
        "SELECT DISTINCT e->>'code' AS code FROM market_mainline_daily m, jsonb_array_elements(m.surge_codes) e "
        "WHERE m.trade_date = (SELECT max(trade_date) FROM market_mainline_daily WHERE trade_date <= %(d)s) "
        "AND m.rank <= %(n)s"
    )
    _ml_wave = (
        "SELECT DISTINCT e->>'leader_code' AS code FROM intraday_analysis ia, "
        "LATERAL jsonb_array_elements(CASE WHEN jsonb_typeof(ia.data_layer->'wave_leaders') = 'array' "
        "  THEN ia.data_layer->'wave_leaders' ELSE '[]'::jsonb END) e "
        "WHERE ia.id = (SELECT max(id) FROM intraday_analysis WHERE task_id = 'market_mainline_daily' AND date = "
        "  (SELECT max(trade_date) FROM market_mainline_daily WHERE trade_date <= %(d)s))"
    )
    for _label, _sql in (("龙头/卡位", _ml_core), ("强候选", _ml_surge), ("同波龙头", _ml_wave)):
        try:
            from src.fetch.market_mainline_daily import TOP_N as _ML_TOP_N

            with conn.transaction():
                _ml_rows = conn.execute(_sql, {"d": trade_date, "n": _ML_TOP_N}).fetchall()
            for _r in _ml_rows:
                _c = _r.get("code") if isinstance(_r, dict) else _r[0]
                if _c:
                    _tag(str(_c), "市场主线")
        except Exception as e:  # noqa: BLE001 · 市场主线源不可用 ⇒ 退回九源(留痕 · 不拖垮出包)
            logger.warning(
                f"evidence_pack_render · 第十源 市场主线({_label})不可用(0254/0255 未跑?)· {type(e).__name__}: {e!s:.120}"
            )
    for r in conn.execute(_SQL_FIRED).fetchall():
        _tag(str(r["code"]), "fired未处置")
    for r in conn.execute(_SQL_FOOTPRINT_TOP).fetchall():
        _tag(str(r["code"]), "建仓签名✔")  # DEC-263 · 三值签名 · 不再是百分制足迹分
    _fund_z: dict[str, float] = {}  # code → z(**事实** · 不再是入围判据)
    _fund_z_read_ok = True
    try:
        _fund_z.update(_fund_z_facts(conn, trade_date, list(packs)))
    except Exception as e:  # noqa: BLE001 · 读不到就整源缺位(**不退回已判不可信的源值**)
        _fund_z_read_ok = False
        logger.error(
            f"evidence_pack_render · 资金证据源(redflag_daily._flag_swing_fund_leg_mkt)读取失败 ⇒ "
            f"**本包资金 z 事实列整源缺位**(刻意不退回 em/ths 源值分位:那个口径与「超大+大」"
            f"符号相反的比例见 `src.core.capital_flow` docstring,退回等于把已知错误重新接上)"
            f"· {type(e).__name__}: {e!s:.150}"
        )
    for code, row in packs.items():
        pack = row.get("pack") or {}
        cap = pack.get("seg2_capital") or {}
        price = pack.get("seg1_price") or {}
        if ((cap.get("lhb_30d") or {}).get("cnt") or 0) >= 2:
            _tag(code, "LHB聚焦")
        if str(price.get("limit_status") or "").startswith("U"):
            _tag(code, "涨停结构")

    # F1 档案门 + F3 几何预排(`dossiers` 已在第八源那里读好 —— 它现在既提名也否决)
    # 🔴 DEC-198(2026-08-21):`model_calibration.by_horizon` 的读取已摘 —— 校准表照算照存,
    #    **决策读方清零**(温度计不拆,拆油门控制权)。别把 _SQL_CALIB 接回来。

    # 🔴 2026-10-07 DEC-272(用户拍板):实测赔率(DEC-192 / #137 / DEC-215 §1.4 三组行)撤出证据包 ——
    #    判断类任务不读本系统历史胜率 / 赔率(样本跨策略更替与缺陷期 · 同日量尺体检查出基准与起算点错);
    #    周会照读 `query_exit_quality.realized_odds_by_origin` 评估系统。

    codes = sorted(sources)
    phase = None
    if packs:
        any_pack = next(iter(packs.values()))
        phase = ((any_pack.get("pack") or {}).get("header") or {}).get("phase")

    ma5 = {}
    ret5p = {}
    atr20: dict[str, float] = {}  # DEC-193 P3 · 逐股 ATR20(止损宽度 + 仓位共用)
    close_q: dict[str, float] = {}
    mcap_by_code: dict[str, float] = {}  # 2026-08-19 议题2 · EV 市值折价输入
    names: dict[str, str] = {}
    # DEC-212 §1.4 · (code, trade_date) → 点火 + 位置读数(取数在下方 try 块)
    entry_ctx: dict[tuple[str, date_type], Any] = {}
    # 🔴 ISSUE-0903L(DEC-218 §4.3 · 2026-09-04):取数失败必须**拉红**,不许长得像一个结论。
    #    这一位为 True 时:包头首行印 `entry_ctx_failed=1`、F0 注记第一条标红、
    #    点火席行的 RR 缺位原因印「取数失败」而不是「无研究目标价」。
    _entry_ctx_failed = False
    if codes:
        params = {"codes": codes, "d": trade_date}
        try:
            _bars: dict[str, list[dict[str, Any]]] = {}
            for _r in conn.execute(_SQL_ATR_BARS, params).fetchall():
                _rr = dict(_r)
                _bars.setdefault(str(_rr["code"]), []).append(_rr)
            for _c, _bs in _bars.items():
                _a = atr_pct(_bs)
                if _a is not None:
                    atr20[_c] = _a
                # `_SQL_ATR_BARS` 已按 trade_date DESC 排序 ⇒ 首行就是最新收盘。
                # 复用它 = **零新查询**,且与 ATR20 严格同源同日(两个数来自同一次取数,
                # 结构上不可能出现「现价是今天、ATR 是昨天」这类错位)。
                # 🔴 取 `close_raw` 不是 `close`(DEC-212 §1.6 · 2026-09-02):这个数是
                #   `entry_ref` → RR → 仓位的**现价**,要的是真下单价;`close` 在本查询里
                #   已是复权价(当日有因子时二者相等,因子缺位时只有 raw 侧还有值)。
                _c0 = _bs[0].get("close_raw") if _bs else None
                if _c0 is not None:
                    close_q[_c] = float(_c0)
        except Exception as e:  # noqa: BLE001 · ATR 取不到只丢仓位新算法,不丢整包
            logger.warning(f"evidence_pack_render · ATR20 批量取数失败 · {type(e).__name__}: {e}")
        names = {
            str(r["code"]): str(r["name"] or "")
            for r in conn.execute(
                "SELECT code, name FROM stocks WHERE code = ANY(%(codes)s)", params
            ).fetchall()
        }
        ma5 = {
            str(r["code"]): float(r["ma5"])
            for r in conn.execute(_SQL_MA5, params).fetchall()
            if r["ma5"]
        }
        ret5p = {
            str(r["code"]): float(r["pctile"])
            for r in conn.execute(_SQL_RET5_PCTILE, params).fetchall()
            if r["pctile"] is not None
        }
        # 🔴 DEC-212 §1.4 / PLAN 3.7 · 追高闸的三个输入(pre5 / pre20 / 距点火位)一次批量取。
        #   判据与桶边界的单一真相 = `src.db.ignition`(闸 · 卡面 · strata 尺子共用同一份),
        #   本处只负责取数与摆列 —— **只印不落选**(DEC-210 E-4):下面任何地方都不许拿
        #   `chase` 当过滤条件,追高票照样在名单上、照样算 RR / 仓位。
        try:
            from src.db.ignition import load_entry_contexts

            # 🔴 ISSUE-0903L 真病根(2026-09-04 拉红后当场现形):`render_pack_file` 传进来的是
            #    **Cursor**,而 `load_entry_contexts` 在它上面调 `.cursor()` ⇒ `AttributeError`
            #    ⇒ 旧的静默 except 把它吞成「全表无目标价」(09-04 只读复跑:199/214 点火席行)。
            #    conn-or-cursor 归一(psycopg3 `Cursor.connection` 回指真连接 · 与 :2355 同款范式)。
            entry_ctx = load_entry_contexts(
                getattr(conn, "connection", conn), [(c, trade_date) for c in codes]
            )
        except Exception as e:  # noqa: BLE001 · 取不到只丢这一列 —— 但必须**拉红**(ISSUE-0903L)
            # 🔴 ISSUE-0903L 补正的那一课:`except → entry_ctx = {}` 曾是一次**静默降级** ——
            #    它把「板幅取不到」变成「这 163 只票没有目标价」,而下游读到的是后者,
            #    庭据此逐行写下「机械落选:无研究目标价」。对 fail-open 的正确处理是把
            #    「算不出来」本身拉红(稳定 token 进 errors.db 读方 · 包头 / 注记 / 行级三处可见)。
            _entry_ctx_failed = True
            logger.error(
                f"entry_ctx_load_failed · 点火 + 位置读数整列取数失败 ⇒ 本包**点火席行机械短档目标"
                f"全部算不出、追高列全 `?`** —— 这是取数故障,不是「无研究目标价」"
                f"· {type(e).__name__}: {e!s:.200}"
            )
            entry_ctx = {}
        # ⭐ 2026-08-19 议题2 · 总市值(亿)供 EV 市值折价(swing/t1 win 侧 · core 豁免)。
        #   取 daily_basic_daily 各票最新一行(≤trade_date)· 取不到留缺 ⇒ factor=1.0 不折
        #   (不惩罚缺数据 · 判据单一真相 = expected_value.mcap_win_factor)。
        try:
            mcap_by_code = {
                str(r["code"]): float(r["total_mv_yi"])
                for r in conn.execute(
                    """
                    SELECT DISTINCT ON (code) code, total_mv_yi
                    FROM daily_basic_daily
                    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND total_mv_yi > 0
                    ORDER BY code, trade_date DESC
                    """,
                    params,
                ).fetchall()
            }
        except Exception as e:  # noqa: BLE001 · 市值取不到只丢折价,不丢整包
            logger.warning(f"evidence_pack_render · 市值批量取数失败 · {type(e).__name__}: {e}")
            mcap_by_code = {}

    # 🔴 DEC-218 D0(2026-09-04 · 步 9b)· 逐票「拥挤与派发读数」行(机器摆读数不打分 · 段是 LLM 判断)
    #    印在 F0 行 / 方向内点火榜 / 持仓页 / 方向页;取数单一真相 `analytics.cycle_readings`。
    #    读失败 ⇒ 整列缺位且注记标红(不静默 · 与 0903L 同一条纪律)。
    _readings: dict[str, Any] = {}
    _readings_failed: str | None = None
    if codes:
        try:
            from src.analytics.cycle_readings import load_crowding_readings

            _readings = load_crowding_readings(
                getattr(conn, "connection", conn), codes, trade_date, entry_ctx=entry_ctx
            )
        except Exception as e:  # noqa: BLE001 · 整列缺位必须看得见
            _readings_failed = f"{type(e).__name__}: {e!s:.150}"
            logger.error(
                f"cycle_readings_load_failed · F0「主力周期读数」整列缺位 · {_readings_failed}"
            )

    # 行业标签(候选侧)· 与持仓侧同一个解析出口,不许各 join 各的
    _cand_tags: dict[str, Any] = {}
    try:
        from src.core.industry import resolve as _resolve_industry2

        _cand_tags = _resolve_industry2(codes)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"evidence_pack_render · 候选行业解析失败 · {type(e).__name__}: {e!s:.120}")

    # ⭐ DEC-198(2026-08-21)· 方向地图目标价 {code: target_price} —— RR 目标价第一优先源
    #   (key_stocks 四价由周日大研/周三档逐票更新 · anchor_state 判 stale 的同一组价)。
    #   读失败只丢这一优先级(退档案锚),不丢整包。
    _dir_target: dict[str, float] = {}
    # ⭐ DEC-208 · 顺带取 `campaign_role`(资金博弈角色 · 与 link_role 产业位置正交)——
    #    **同一趟循环,零额外查询**。它此前只有一个读方而且是错的
    #    (`payoff_ledger` 曾拿它冒充 `link_role` 写进账本)⇒ 庭在证据包上**看不见它**。
    #    现查 43/68 有值,里面早就有交易载体语言(`elastic` / `ignition_relay` / `弹性题材腿`),
    #    而**没有任何东西把它端上桌** —— 这正是「装了没通电」的形状(DEC-204 同款教训)。
    _dir_campaign: dict[str, str] = {}
    #: DEC-144 票级(2026-09-18)· {code: key_stocks[].system_eps_forward}(同一趟循环 · 零额外查询)
    _dir_sys_eps: dict[str, dict[str, Any]] = {}
    #: ISSUE-0823C · 目标价**那一项**的锚日原串(与 `_dir_target` 同一项、同一遍循环、后写覆盖同规)
    _dir_target_anchor: dict[str, str] = {}
    #: 资金角色格原料 {code: (角色, note, 锚日原串, 该项有无四价)} —— 锚日标签要等披露表读完才拼得出
    _campaign_raw: dict[str, tuple[str, str, str, bool]] = {}
    try:
        for _row in conn.execute(
            "SELECT key_stocks FROM active_directions WHERE status = 'active'"
        ).fetchall():
            _ks = _row["key_stocks"] if isinstance(_row, dict) else _row[0]
            for _item in _ks or []:
                if not isinstance(_item, dict):
                    continue
                _c = str(_item.get("code") or "")
                _sef = _item.get("system_eps_forward")
                if _c and isinstance(_sef, dict):
                    _dir_sys_eps[_c] = _sef
                _cr = _item.get("campaign_role")
                _anc = str(_item.get("anchor_as_of") or "")
                if _c and _cr:
                    # `#516` ②(2026-09-11):`campaign_role` 是**研判场写的散文**,里面常带当时算的数
                    #   (301035「距甜点仅+1.60%」= 09-02 的数,09-10 的包照印)。机器不改研判场的字,
                    #   但把它的锚日印在旁边 —— 读者才知道这句话是哪天的(铁律 38②:动态数字有半衰期)。
                    # 2026-09-13 · 写口把「<规范值> · <说明>」拆成规范值 + `note` 后,「为什么是它」住在
                    #    `note` 里 ⇒ 这里把它接回来印(截 160 字),否则拆分等于把研判场的依据从包上抹掉。
                    _note = str(_item.get("note") or "").strip().replace("\n", " ")
                    if len(_note) > 160:
                        _note = _note[:160] + "…"
                    _campaign_raw[_c] = (str(_cr), _note, _anc, _fpr.has_any_price(_item))
                _tp_raw: Any = _item.get("target_price")
                try:
                    _tp = float(_tp_raw)
                except (TypeError, ValueError):
                    continue
                if _c and _tp > 0:
                    _dir_target[_c] = _tp
                    _dir_target_anchor[_c] = _anc
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"evidence_pack_render · 方向目标价读取失败 · {type(e).__name__}: {e!s:.120}"
        )
    # ⭐ DEC-144 票级接全(2026-09-18用户拍板)· 券商覆盖缺或 <3 家的票:F0 目标价格并印票级系统自测 base 隐含 PE,
    #    标「孤证」· **永不进 RR / 排序 / 仓位**(DEC-144 §5)· 覆盖 ≥3 家的票不印(双栏归 seg5)。
    _sys_eps_lone: dict[str, tuple[int | None, float]] = {}
    if _dir_sys_eps:
        try:
            from src.db.consensus_forward import FRESH_MIN_ORGS, forward_eps

            _cov = forward_eps(conn, sorted(_dir_sys_eps), trade_date)
            for _c, _sef in _dir_sys_eps.items():
                _n = (_cov.get(_c) or {}).get("n_org_fy1")
                if isinstance(_n, (int, float)) and _n >= FRESH_MIN_ORGS:
                    continue
                try:
                    _base = float((_sef.get("eps") or {}).get("base") or "nan")
                    _fy = int(str(_sef.get("fy")))
                except (TypeError, ValueError):
                    continue
                if _base > 0:
                    _sys_eps_lone[_c] = (_fy, _base)
        except Exception as e:  # noqa: BLE001 · 只丢这一格
            logger.warning(
                f"evidence_pack_render · 票级系统自测 EPS 读取失败 · {type(e).__name__}: {e!s:.120}"
            )

    _disc_latest: dict[str, dict[str, date_type]] = {}
    _disc_failed: str | None = None
    _disc_codes = sorted(set(_campaign_raw) | set(_dir_target_anchor))
    if _disc_codes:
        try:
            with _savepoint(conn):
                _disc_latest = _fpr.read_latest_disclosures(conn, _disc_codes, trade_date)
        except Exception as e:  # noqa: BLE001 · 披露表读不到只丢 📢 标记,不丢 F0
            _disc_failed = f"{type(e).__name__}: {e!s:.120}"
            logger.warning(
                f"evidence_pack_render · 锚 vs 业绩披露取数失败 ⇒ F0 📢 标记整列缺位 · {_disc_failed}"
            )
    for _c, (_cr, _note, _anc, _has_px) in _campaign_raw.items():
        # 四价全空 ⇒ 锚日戳管的对象不存在,不判 📢(与方向页同规)
        _ad = _fpr.anchor_vs_disclosures(_anc, _disc_latest.get(_c)) if _has_px else None
        _dir_campaign[_c] = (
            f"{_cr}{(' · ' + _note) if _note else ''}{_campaign_anchor_tag(_anc, _ad)}"
        )
    #: {code: `📢锚@MM-DD<预告@MM-DD`} —— 只对目标价来自方向地图的票(渲染时并进目标价格)
    _target_disclosure: dict[str, str] = {}
    for _c, _anc in _dir_target_anchor.items():
        _ad = _fpr.anchor_vs_disclosures(_anc, _disc_latest.get(_c))
        if _ad is not None:
            _target_disclosure[_c] = _ad.short()

    # ⭐ DEC-208 · 游资拉板基因(`t1_gene_daily` · **全市场表**,不受证据包 200 硬顶限制)
    #   四件客观事实上 F0 表:流通盘 / 实测封板成本 / 最高连板 / 上方压力(=100−winner_rate 现算)。
    #   🔴 **只摆事实不打分**(继承 `t1_gene_daily` 建表原则:分是判断,归庭)。
    #   读失败只丢这一列,不丢整包(同本模块其余降级)。
    _hm_gene: dict[str, dict[str, Any]] = {}
    if codes:
        try:
            for _r in conn.execute(
                "SELECT code, trade_date, circ_mv_yi, seal_cost_yi, hot_money_gene"
                " FROM t1_gene_daily WHERE code = ANY(%(codes)s)"
                "   AND trade_date = (SELECT max(trade_date) FROM t1_gene_daily"
                "                     WHERE trade_date <= %(d)s)",
                {"codes": codes, "d": trade_date},
            ).fetchall():
                _hm_gene[str(_r["code"])] = dict(_r)
        except Exception as e:  # noqa: BLE001 · 基因读不到只丢该列
            logger.warning(
                f"evidence_pack_render · 游资基因(t1_gene_daily)读取失败 ⇒ "
                f"F0「资金角色·拉板基因」列缺位 · {type(e).__name__}: {e!s:.120}"
            )

    from src.db.redflag_gate import read_redflags_bulk as _rf_bulk
    from src.db.redflag_gate import redflag_verdict as _rf_verdict

    try:
        _rf_readouts = _rf_bulk(conn, list(codes), today=trade_date)
    except Exception as e:  # noqa: BLE001 · 渲染侧读失败不拖垮 20:08 出包
        logger.error(
            f"redflag_bulk_read_failed · F1 红旗列全票标读取失败 · {type(e).__name__}: {e!s:.200}"
        )
        _rf_readouts = {}

    def _redflag_gate_text(_c: str) -> str:
        """红旗门列文案(稳定 code → 卡面 · 与闸门 18 判定逐格同源)."""
        ro = _rf_readouts.get(_c)
        if ro is None:
            return "红旗读取失败"
        v = _rf_verdict(ro)
        if v.code == "no_daily_data":
            return "红旗门无当日数据"
        if v.code == "data_stale":
            return "红旗批过期"
        if v.code == "no_rows_for_code":
            return "红旗缺行(hard缺判)"
        if v.code == "hard_flag":
            _ids = ",".join(str(r["flag_id"]) for r in v.hard_hits[:3])
            return f"红旗✗:{_ids}"
        if v.code == "hard_no_data":
            _ids = ",".join(str(r["flag_id"]) for r in v.hard_no_data[:3])
            return f"红旗缺数:{_ids}"
        n_adv = len(v.advisory_hits)
        if not n_adv:
            return "红旗✓"
        # 🔴 pending_work #439(裁决庭 2026-09-06 首夜):advisory 只印个数 ⇒ 「adv1 须答」在工具层
        #    结构上答不了(庭拿不到那条旗的身份,只能反推);照 hard 分支同形印 flag_id
        _aids = ",".join(str(r.get("flag_id", "?")) for r in v.advisory_hits[:3])
        return f"红旗✓(adv{n_adv}:{_aids} 须答)"

    # ══ DEC-203 · 四类兑现依据线索 + 在途承诺(pending_work#276 ①⑥)══════════════
    # 🔴 读失败**逐块降级**(缺哪一类就哪一类留空),不许一块失败拖垮 20:08 出包 ——
    #    但也**不许静默**:缺位会以 `—` 显示在卡面,庭看得见「这一类线索今天没有」。
    clues = _build_realize_clues(conn, codes, trade_date, packs, ignition_rows, _readings)
    standing: dict[str, dict[str, Any]] = {}
    try:
        standing = {
            str(r["code"]): dict(r)
            for r in conn.execute(_SQL_STANDING_PROMISE, {"codes": codes}).fetchall()
        }
    except Exception as e:  # noqa: BLE001 · 在途承诺读不到只丢这一列
        logger.warning(f"evidence_pack_render · 在途承诺回填失败 · {type(e).__name__}: {e!s:.150}")

    rows: list[dict[str, Any]] = []
    for code in codes:
        pk = packs.get(code) or {}
        pack = pk.get("pack") or {}
        price = pack.get("seg1_price") or {}  # 批3 B3-1:真键 seg1_price(旧码 seg_price 恒空)
        name = (
            ((pack.get("header") or {}).get("name")) or holdings.get(code) or names.get(code) or ""
        )
        close = price.get("close")
        px_basis = "pack" if close is not None else None
        if close is None:
            close = close_q.get(code)
            px_basis = "quotes" if close is not None else "none"
        # ⚠️ 刻意**不另设 `pack_absent` 列**:`px_basis` 已经把这件事说完了,
        #    多一个没有读方的字段 = DEC-204 那条教训的复刻(「没有读端就没有可维护的对象」)。
        # v6:gate 列 = 红旗门状态(全轨全票 · hard 五雷 t1 也生效);点火票后缀点火态
        # (DEC-199 t1 点火资格照旧并行 —— 点火是 t1 的资格面,红旗是全轨的排雷面,正交)。
        gate = _redflag_gate_text(code)
        if code in ignition_qualified:
            gate = f"{gate}·t1点火✓"
        # 🔴 资格用**结构化判定**不用文案匹配(#120 · 旧码 `gate == "过门"` 是字符串判 ——
        #   文案一改 RR/size_hint 全灭,core 轨永不带电;判据返 code 不返散文的纪律同源)。
        _ro = _rf_readouts.get(code)
        rf_ok = bool(_ro is not None and _rf_verdict(_ro).ok)
        # 🔴 DEC-203:`track_affinity` 的读取已删 —— 它是「给这只票赋一条轨」,
        #    而轨是「这一笔」的属性。档案仍供 `valuation_anchor` / `comprehensive_score`
        #    (资料),但不再供轨(判断)。wire `v6.f0.track_from_research_asset` 随之 retired。

        # 位置折价 D(纯价格函数 · 与窗口带无关 ⇒ 每票算一次 · 只印在行上的 `d` 键,不乘进仓位 · DEC-314 A-3)
        bias_ma5 = None
        if close and ma5.get(code):
            bias_ma5 = (float(close) / ma5[code] - 1.0) * 100.0
        lim_txt = str(price.get("limit_status") or "")
        lim_n = 0
        if lim_txt.startswith("U"):
            try:
                lim_n = int(lim_txt[1:].split("连")[0])
            except (ValueError, IndexError):
                lim_n = 1
        d_price = position_discount(bias_ma5, lim_n, ret5p.get(code))

        # ⚠️ DEC-203 · **一票一行**(轨已删 · 见 `compute_window_bands` 上方墓碑注释)。
        # 行业归属 + 该行业已占仓位(闸门分母按主营,不按叙事标签 ——用户2026-08-16 口径)
        _tag_i = _cand_tags.get(code)
        _industry = getattr(_tag_i, "primary", None)
        _industry_basis = getattr(_tag_i, "basis", "unknown")
        _same_ind_pct = float(_ind_hold.get(_industry or "", 0.0)) if _industry else 0.0

        # ── 目标价与估值锚状态(**与窗口带无关** · 每票只算一次)────────────────
        # `rr_target_ref` 本来就不读轨(签名里的 track 参数从未被使用)⇒ 删参无语义变化。
        _px = float(close) if close is not None else None
        _target, rr_basis = rr_target_ref(_dir_target.get(code))
        # ⭐ DEC-144 票级 · 券商 <3 家的票并印系统自测 base 隐含 PE(纯展示 · 不进 `shortlist_daily` · 永不进 RR)
        _se = _sys_eps_lone.get(code)
        _se_pe = round(_px / _se[1], 1) if (_se and _px and _se[1] > 0) else None
        _a20 = atr20.get(code)
        _mcap = mcap_by_code.get(code)
        # 🔴 DEC-212 §1.4 · 该票的点火 + 位置读数(3.6 板幅 / 3.7 chase 列共用同一份)
        _ctx = entry_ctx.get((code, trade_date))
        _chase, _chase_why = (
            _ctx.chase()
            if _ctx is not None
            else (CHASE_UNKNOWN, ["🔴取数失败" if _entry_ctx_failed else "无 K 线"])
        )

        # v6-C:资格 = 红旗清洁(rf_ok · 结构化)—— 点火票同过红旗(hard 五雷全轨生效)。
        # 🔴 DEC-203:**资格判据里不再有 `and track`** —— 那一格正是 08-28 那 29 只
        #    「target_ref 有值却算不出 RR」的票被静默掐死的地方。
        bands: dict[str, Any] = {}
        if rf_ok:
            bands = compute_window_bands(
                entry=_px,
                target=_target,
                atr20_pct=_a20,
                mcap_yi=_mcap,
                d_price=d_price,
                exposure_used_pct=_exposure_used,
                band_used_pct=_track_used,
                same_industry_pct=_same_ind_pct,
                gear_cap_pct=_gear_cap,
            )
            if _target is not None and _px is not None and _target <= _px:
                # 目标已越过 = 该口径给不出正赔率(结论不是缺数据 · above_mid 同族)
                rr_basis = "target_reached"
            # 🔴 DEC-212 §1.4 / PLAN 3.6 · 点火席机械板幅目标(**只在研究目标价真缺时**)。
            #   研究目标价永远优先 —— 它是数周尺度的判断,一个板幅只是短窗几何假设。
            #   DEC-218 ⑦ 单档之后不再有「只取短档」这一层:下注档就是 T1-10 一档,
            #   一个板幅在 ≤10 td 的窗口里是合法几何假设(PREREG-D5 §3 明写 R4 只证明「可裁」,
            #   不证明「目标价对」;目标对不对归 `exit_quality.target_touched` 去量)。
            if _target is None:
                _ig = ignition_board_target(
                    sources.get(code), _px, (_ctx.limit_pct if _ctx is not None else None)
                )
                if _ig is not None:
                    _target, rr_basis = _ig
                    bands = compute_window_bands(
                        entry=_px,
                        target=_target,
                        atr20_pct=_a20,
                        mcap_yi=_mcap,
                        d_price=d_price,
                        exposure_used_pct=_exposure_used,
                        band_used_pct=_track_used,
                        same_industry_pct=_same_ind_pct,
                        gear_cap_pct=_gear_cap,
                    )
                elif (
                    _ctx is None
                    and _entry_ctx_failed
                    and any(_s in IGNITION_SEAT_SOURCES for _s in (sources.get(code) or []))
                ):
                    # 🔴 ISSUE-0903L:点火席行因**取数失败**算不出板幅 ⇒ 行级原因如实标「取数失败」,
                    #    与「无研究目标价」分得开(后者是结论,前者是故障)。
                    rr_basis = "ctx_failed"

        # 🔴 DEC-218 D7(2026-09-04):T_max(RR 反解的窗口上限)随 RR 线退役;扁平列 = 唯一档
        #    `BET_BAND`(⑦)的读数;不再有「几何撑得起多长」这个 RR 派生量。
        _lead = bands.get(BET_BAND) or {}

        rows.append(
            {
                "code": code,
                "name": name,
                "sources": sources[code],
                "gate": gate,
                # v6-C #120:结构化资格位(红旗清洁)· 排序/统计读它,不许匹配 gate 文案
                "rf_ok": rf_ok,
                "industry": _industry,
                "industry_basis": _industry_basis,
                "same_industry_pct": round(_same_ind_pct, 4),
                # ── DEC-203 · 三档窗口带 + 窗口上限(替代 track / multi_track / rank_in_track)──
                "bands": bands,
                # 🔴 DEC-218 D7:`t_max_td` / `t_max_state` / `t_max_band` / `rank_in_band` 停产
                #    (`shortlist_daily` 列冻结 · 新行 NULL · contract 另开迁移)。
                # ── RR 三价 · **扁平列 = 短档(T≤5)读数**(bands 里是全量 · RR 只上卡面 · D7)──
                "rr": _lead.get("rr"),
                "rr_basis": rr_basis,
                "entry_ref": _px,
                "chase": _chase,
                "chase_why": _chase_why,
                "pre5_pct": None if _ctx is None else _ctx.pre5_pct,
                "pre20_pct": None if _ctx is None else _ctx.pre20_pct,
                "dist_ignition_td": None if _ctx is None else _ctx.dist_ignition_td,
                "price_vs_ignition_pct": None if _ctx is None else _ctx.price_vs_ignition_pct,
                # 点火来源(四值 · `direction_delta` = 代理路 · 总控 2026-09-03 裁「必须可分辨」)
                "ignition_source": None if _ctx is None else _ctx.ignition.source,
                # 🔴 DEC-208 ①:现价来源三态随行(pack/quotes/none)· 降级必须可见。
                #    `quotes` = 几何齐全但**没有七段深页** ⇒ 庭据此权衡,不是「一样的票」。
                "px_basis": px_basis,
                # ⭐ DEC-208 · 资金博弈角色 + 游资拉板基因摘要(**只摆事实,不打分**)
                #   `link_role` 答「它在链上的哪个环节」;`campaign_role` 答「这条链的钱
                #   在谁身上表达」—— 两个正交的问题,而**此前只有前者上过桌**。
                #   基因四件全是半年窗客观记录:流通盘 / 实测封板成本 / 最高连板 / 涨停次数;
                #   🔴 上方压力 ≡ `100−winner_rate` **现算不建列**(0204:建列 = 复制数字会漂)。
                #   ⚠️ 纯展示字段 —— 不进 `shortlist_daily`(`_flatten` 不取它),
                #      源数据在 `active_directions.key_stocks` 与 `t1_gene_daily`,可精确复算。
                "campaign_gene": _campaign_gene_txt(
                    _dir_campaign.get(code),
                    _hm_gene.get(code),
                    _fund_z.get(code),
                    _readings[code].winner_rate if code in _readings else None,
                ),
                # 包内自洽核原始数(A4 · `pack_consistency` · 与点火榜同量比对 · 纯展示不落库)
                "consistency": {
                    "winner_rate": _readings[code].winner_rate if code in _readings else None,
                    "chip_width_pct": _readings[code].chip_width_pct if code in _readings else None,
                    "chip_date": _readings[code].chip_date if code in _readings else None,
                    "circ_mv_yi": (_hm_gene.get(code) or {}).get("circ_mv_yi"),
                    "seal_cost_yi": (_hm_gene.get(code) or {}).get("seal_cost_yi"),
                    "gene_date": (_hm_gene.get(code) or {}).get("trade_date"),
                    "ctx_date": trade_date,
                },
                # ⭐ DEC-212 §1.1 · 资金 z **事实**(不是入围券 · 不进排序 · 不进闸)
                "fund_z": _fund_z.get(code),
                # ⭐ DEC-218 D0 · 拥挤与派发读数行(纯展示 · 不进 `shortlist_daily` · 段归庭判)
                "cycle_reading": (
                    _readings[code].line()
                    if code in _readings
                    else ("🔴读数取数失败" if _readings_failed else "读数缺位")
                ),
                "target_ref": _target,
                # ⭐ ISSUE-0823C · 目标价(方向地图四价)的锚日早于最近一次业绩披露 ⇒ `📢锚@MM-DD<预告@MM-DD`
                #   (纯展示 · 不进 `shortlist_daily`:`_flatten` 不取它 · 不进 RR / 仓位 / 排序)
                "anchor_disclosure": _target_disclosure.get(code),
                "sys_eps_lone_fy": _se[0] if _se else None,
                "sys_eps_lone_pe": _se_pe,
                # 保本胜率 = 1/(1+RR) 纯几何 · 卡面主展示(「这笔需要 X% 胜率才不亏」)
                "breakeven_p": _lead.get("breakeven_p"),
                # ⭐ 市值折价系数(DEC-197 G1 起只进 size_discount · 保留展示)
                "mcap_odds_factor": _lead.get("mcap_odds_factor"),
                # ⭐ DEC-193 P3 · **现在决定仓位的就是这两个数,必须看得见**
                "atr20_pct": _a20,
                "stop_distance_pct": _lead.get("stop_distance_pct"),
                "d": _lead.get("d"),
                "is_holding": code in holdings,
                "size_hint": _lead.get("size_hint"),
                "sizing_basis": _lead.get("sizing_basis"),
                "sizing_reason": _lead.get("sizing_reason"),
                "sizing_binding": _lead.get("sizing_binding"),
                # ⭐ DEC-203 · 摩擦吃掉目标收益的百分之几(只上卡面,不进 RR 公式)
                "friction_share_pct": friction_share_of_target(
                    _px, _target, ROUND_TRIP_FRICTION_PCT
                ),
                # ⭐ DEC-203 · 四类兑现依据线索(F0 摆线索 · 填 T 和 basis 是庭的活)
                "realize_clues": clues.get(code) or {},
                # ⭐ DEC-203 · 在途下注承诺(回填自 decisions · **不是 F0 的判断**)
                "realize_window_td": (standing.get(code) or {}).get("realize_window_td"),
                "realize_basis": (standing.get(code) or {}).get("realize_basis"),
                "realize_deadline": (standing.get(code) or {}).get("realize_deadline"),
            }
        )

    # 🔴 **2026-08-30 · 拆掉「档案分」这个死排序键(用户当场拍板)**
    #
    # DEC-202 AUDIT §9 已把它判为消解项:「0820-④ 档案分 tie-break —— **红旗门后档案分
    # 概念退役**,排序 tie-break **新键切换 DEC 定义**」。而**那个新键从来没有被定义过**,
    # 旧键就一直留在两处生产排序里(本处全表 + 埋伏席位挑选),并印在埋伏席位那一行上。
    #
    # 现查它已经是常量:`shortlist_daily.score` 08-27 **0/66** · 08-28 **0/289** 全 NULL
    # ——不是列坏了,是**上游档案面整体 retired**(DEC-203:151 行全 retired,
    # 唯一在产的 `deep_memo` 只有 1 行)。⇒ `-float(score or 0)` 恒等于 `0.0`,
    # 于是无 RR 的行(按 `#289`,那是绝大多数)在 `rf_ok` 之后**退化成按股票代码字母序**。
    # 而卡面印的是「档案分 —」,**看起来像缺一个数,不像一个死掉的排序键**。
    #
    # 换成什么:**日期盐轮转**(`md5(code + 交易日)`)——项目已有先例
    # `chip_persona._pool_activity_order` 第 ④ 档,它存在的全部理由就是
    # 「超 cap 的尾段隔日见光,**无板块系统性饿死**」。
    # 🔴 刻意**不**另拍一个新的排序分:无 RR 的行之间我们**没有**任何经过检验的优劣依据,
    #    拍一个数 = 开新怯懦闸(DEC-203 §3.3 对 `SAME_INDUSTRY_CAP` 的同一条裁定)。
    #    字母序假装有序而实际是系统性偏好 600xxx;轮转如实承认无序,并保证尾段轮得到。
    _rot_salt = str(trade_date)

    def _rotate(code: str) -> str:
        return hashlib.md5((str(code) + _rot_salt).encode("utf-8")).hexdigest()  # noqa: S324

    # 🔴 DEC-218 D7(2026-09-04):**F0 不再按 RR 排序,也没有带内名次** —— RR 不是排序键。
    #    行序只剩两条无优劣含义的规则:红旗清洁优先,其余日期盐轮转(如实承认无序 · 尾段轮得到)。
    #    本表不排「明天先买谁」:先买谁、买谁由执行官白天当场定(本票筹码与资金意图 · 五行必答 · DEC-303 · DEC-338);机器不用任何几何量给出名次。
    # 🔴 DEC-261(2026-10-02 · 批 3):每行挂当日票级博弈状态(19:57 写 · 20:08 建包读 · 一次批量取 · 读数不进闸)
    try:
        # `#1084`:周日开庭 trade_date = 庭日,当天没有博弈行 ⇒ 非交易日才取 ≤ 庭日最近一行(每格注明数据日);
        #   交易日当晚 19:57 没跑就是无行,不拿昨天顶
        from src.core.time_utils import trading_day_or_none as _td_or_none
        from src.db.game_state import stock_state_map as _gs_exact
        from src.db.game_state import stock_state_map_leq as _gs_leq

        # 答不出(日历读不到)⇒ 按交易日:宁可无行,不拿旧行顶
        _gs_map = _gs_leq if _td_or_none(trade_date) is False else _gs_exact
        _gs = _gs_map(trade_date, [r["code"] for r in rows])
    except Exception as e:  # noqa: BLE001 · 博弈列缺位不毁包,但要看得见
        logger.warning(
            f"evidence_pack_render · 博弈状态表取数失败,F0 博弈列全缺 · {type(e).__name__}: {e!s:.120}"
        )
        _gs = {}
    for r in rows:
        r["game_state"] = _gs.get(r["code"])
        _gd = str((r["game_state"] or {}).get("trade_date") or "")
        r["game_lag"] = f"@{_gd[5:]} · " if _gd and _gd != str(trade_date) else ""
    rows.sort(key=lambda r: (not r.get("rf_ok"), _rotate(r["code"])))

    # 🔴 W1-10(2026-09-11 · AUDIT-2026-09-11 N8):**「今日可装下」不再逐行扣减一个池**。
    #    原 DEC-193 P3「剩余空间按行序递减扣减」的前提是「行有序 —— 前面的先拿」;DEC-218 D7
    #    取消 RR 排序后行序只剩日期盐轮转(**无优劣含义**),按它扣减 = 把一个随机顺序当成先买谁:
    #    09-10 包 179/186 行印 0.0%(非 0 的 4 行只是盐轮到前面的),两槽两次据此写「装不下」,
    #    `record_decision` 回执引用它。⇒ 每行独立对池:`size_hint = min(独立仓位, 池余量)`,
    #    池余量 = `headroom_pct(实仓市值占比)`(唯一算式 · 在途不是减数)—— `compute_position_size`
    #    已经这么算了(依据列 `headroom` = 被池夹住;`single_cap` / `risk_budget` = 没被池夹),
    #    本处**不再改写**任何一格。「同一晚庭若选多只,后面的只能拿前面剩下的」仍然成立,
    #    但那是庭裁完之后的会计;先买谁归庭(D7),机器不替它排队。
    #    池余量本身与「0.00% 行数」印在 `_band_budget_lines`。
    # 扁平列取唯一档 ⇒ 同步回去,否则卡面主列与 bands 会分叉
    for r in rows:
        _c = (r.get("bands") or {}).get(BET_BAND) or {}
        r["size_hint"] = _c.get("size_hint")
        r["sizing_binding"] = _c.get("sizing_binding")
        # ⭐ A-06 · 扁平列同步**独立仓位**(庭抄的就是它 · 与 size_hint 并列,不互相覆盖)
        r["solo_size"] = _c.get("solo_size")
        r["solo_binding"] = _c.get("solo_binding")
    _weakest = _weakest_holding_by_band(conn)
    notes = [
        *(
            [
                "🔴🔴 **本包点火 + 位置读数整列取数失败(`load_entry_contexts`)** —— 点火席行的"
                "机械板幅目标**全部算不出**、追高列全 `?`、`距点火` 全缺。**这是取数故障,不是"
                "「这些票没有目标价」**;点火席行 RR 缺位原因已逐行标「取数失败」。"
                "庭对点火席行**不得**据此写「机械落选:无研究目标价」(ISSUE-0903L)。"
            ]
            if _entry_ctx_failed
            else []
        ),
        *(
            [
                f"🔴 **本包「主力周期读数」整列取数失败({_readings_failed})** —— F0 / 点火榜 / 持仓页的 D0 读数行"
                "全缺,F0「兑现线索」的 `筹` 格同源一并缺位(A4 起它直接吃 D0 读数);"
                "这是取数故障,不是「这些票没有拥挤读数 / 没有筹码脚印」;段照答,依据改引渲染包与深页。"
            ]
            if _readings_failed
            else []
        ),
        *(
            [
                f"🔴 **本包「锚 vs 最新业绩披露」取数失败({_disc_failed})** —— F0 目标价格与资金角色格的 "
                f"{_fpr.MARK_DISCLOSURE_AFTER_ANCHOR} 标记**全缺**:这是没核成,不是「锚都比披露新」;"
                "拿方向地图目标价论证「已越目标 / 空间不足」前,先现查该票预告 / 快报 / 定期报告披露日(ISSUE-0823C)。"
            ]
            if _disc_failed
            else []
        ),
        f"{_fpr.MARK_DISCLOSURE_AFTER_ANCHOR} **锚早于最新业绩披露**(ISSUE-0823C):目标价(方向地图)格印 "
        "`📢锚@MM-DD<预告@MM-DD`、资金角色格锚日标签并印 `📢锚早于预告@MM-DD`(预告 / 快报 / 定期报告三源 · "
        "锚日**严格早于**公告日才标)—— 四价的利润分母可能还是披露前的,「距锚很近 ⇒ 空间不足」可能是假信号。"
        "**只印读数:不改价、不进 RR / 仓位 / 排序、不是闸**;带 📢 的锚要不要重定归研判场 / ICR,"
        "庭据它论证贵贱前先看披露(无 📢 且锚日为 `?` = 锚日戳缺,判不了)。",
        "🔴 **窗口带(DEC-203 · 2026-08-29用户哲学层拍板 · DEC-214 收窄到 T≤10)**:F0 **不再赋轨** —— "
        "轨/basis 是「**这一笔**」的属性,不是「这只票」的属性(同一只票这个月可因业绩窗买 T=10,"
        "下个月可因题材点火买 T=3)。F0 在你做判断**之前**生成,它结构上不知道 T 和 basis。"
        "⇒ 表里给的是**下注档(T1-10)的几何**(DEC-218 ⑦:两档收成一档 —— D7 后 k / 单只上限 / "
        "目标口径全单值,两档几何恒相同,挑档的动作本身就是赋轨残影),"
        f"止损下限 **k = {STOP_FLOOR_ATR_K:g} × ATR20 单值**(DEC-214 起三轨分档退役)。"
        "🔴 **今晚不下买单 ⇒ 庭不填任何买入字段**(DEC-338):这一档几何只作庭写票卡判断栏(一句论点 + 论点死线)"
        "与持仓剧本时的参考读数;兑现窗(T≤10 默认先验 · DEC-289 P6)由执行官白天下单时在五行 ④ 风险里答;"
        "长周期论点是**研究层资产** ⇒ 方向图 + 点火触发器。",
        "🔴 **RR 只上卡面(DEC-218 D7)**:印 RR 与保本胜率,**没有线、没有达标/不达标、"
        "没有窗口上限**。买入的闸分四档(`gates.buy_hard_three`):硬拦两类(程序底线 · 走不掉类硬旗)· 默认拦可带证据推翻(派发确认先改判再买 · 兑现窗 · 游资出口日)· 必答读数(待分流 · 质押 · 商誉 · 缺数据)· 其余只印(票的段位是必答判断不是闸 · DEC-287 E-1);"
        "距点火 / 离点火位是必答读数(DEC-298);**今晚不下买单**(夜里场次的买入类裁决一律拒(`plan.night_buy_only_panic_leg`)· 恐慌日的宽基由执行官当天尾盘按逆向账买(`etf.beta_rebound`))—— "
        "先买谁、买谁由执行官白天当场定(本票筹码与资金意图 · 五行必答);"
        "庭对候选票只核硬事实、给线级最强票写一句论点与论点死线;"
        "买多大 = 风险预算 ÷ 止损宽度(独立仓位列)。缺目标价不是落选理由:点火票默认一个板幅、"
        "方向票默认方向图内十天可达位,可改。",
        "🔴 **本表不按 RR 排序**(DEC-218 D7):行序 = 红旗清洁优先 + 日期盐轮转(无优劣含义);"
        "本表不给「明天先买谁」排序,先买谁由执行官白天当场定,不看本表名次。",
        "🔴 **保本胜率 = 1/(1+RR)**(纯几何恒等式不是估计)—— 这笔需要多高胜率才不亏,"
        "判断「我们能不能达到这个胜率」归庭。校准表照算照存但**决策零读方**"
        "(温度计不拆,拆油门控制权 · DEC-198)。",
        "🔴 **兑现依据线索列 = 四类催化剂的可核对读数**(DEC-119 门槛① 原文词表,不新造):"
        "`业绩` 待披露几天后 / 最近预告几天前 · `链` 本票角色 + **同链另一只** leader/upstream"
        "(连涨最长那只 · 印角色与代码)的连涨天数与 5 日涨幅 —— **不是本票自己的涨幅** · "
        "`筹码` 获利盘% · 筹码宽度%((95−5)÷50 分位 · tushare 筹码)· 股东户数趋势(两端日期·跨度)· 箱体宽度% · 20d额比"
        "(DEC-212 §1.3 起**不含**主力净流入 · A4 起与 D0 读数同源同数)· `点火` 第几板 + 首封时间。"
        "⚠️ **它们只是线索** —— 从读数推出「谁来推、什么时候推」是**判断**:庭写票卡论点时引它,"
        "执行官白天五行 ④ 答它;**答不出就如实写答不出,不许凑**(哲学 7「判断不硬凑」)。",
        "🔴 **摩擦列 = 双边显性费用吃掉目标毛收益的百分之几**"
        f"(佣金+印花税+过户费 ≈ {ROUND_TRIP_FRICTION_PCT}% 双边 · **刻意不含滑点**,滑点随流动性变、"
        "不是常数,它的判断归庭)。**不进 RR 公式**(2026-08-15「三价不加摩擦」拍板不推翻),"
        "但目标频率已从 ~12 次/年 提到 ~50 次/年 ⇒ 年化摩擦从约 2.4% 变约 10%,"
        "而短窗口的线只有 1.5 ⇒ **短窗口要多赚这一列的百分比才回到毛 RR**。",
        "🔴 **独立仓位 vs 今日可装下 —— 两列各答一个问题,别混着读**"
        "(AUDIT-2026-08-31 批1 治本原则):"
        "**① 独立仓位 = 「这一笔该买多大」**(建议侧 · 波动率定量 `单笔风险预算 ÷ 止损宽度`,"
        "不读任何历史胜率;只被**候选自身**的两件事夹过 —— 折价 / 单只上限 · 几何闸 rr_gate 已删 · DEC-218 D7)"
        "· 是读数不是买单:这一列只作庭写票卡判断栏 / 持仓剧本时的参考读数(DEC-338 今晚不下买单 · "
        "白天执行官下单时股数由以损定仓机器算;DEC-181 建议侧无偏:**建议侧永不因为「今天没位置」打折**)。"
        "**② 今日可装下 = min(独立仓位, 池余量)**(组合注记 · 池余量 = 现金线 − 实仓市值占比,"
        "算式 `headroom_pct` 唯一,在途不是减数;**每行独立对池,不逐行扣减** —— W1-10:逐行扣减的"
        "前提「行有序」已随 DEC-218 D7 消失;依据列 `headroom` = 被池夹住,`single_cap` / "
        "`risk_budget` = 没被池夹)。"
        "🔴 **`今日可装下 = 0.00%` 不是「这票不好」** —— 它是**组合记账事实**;"
        "**`独立仓位 = 0.00%` 才是候选侧结论**(该档 RR 不达线 · 依据列写 `rr_gate`)。"
        "**两者含义完全不同**:前者是今天组合装不下(换仓由执行官白天在底线内定),后者是真的不该买。"
        "· **fallback≤3% = 算不出**(rr_unavailable:目标缺/已越过 · stop_unavailable:无 ATR)· "
        "· `†` = 该档不是它的 `T_max` 档,**没参加这一档的预算排队**(A-07)",
        "🔴 **在途承诺列** = 该票**已有一笔在跑的持仓论点**(回填自 `decisions`,不是 F0 的判断):"
        "`T=n/basis/到期日` —— 庭段 A 与票卡论点照它读;"
        "两个互相矛盾的窗口挂在同一只票上,兑现窗到期处置会同时按两套规则处置它。",
        # 🔴 DEC-212 §1.1 / E-1 · 资金 z **从入围券降为事实列**(口径 + 降级可见照旧)
        (
            f"🔴 **`{LABEL_FUND_Z_F0}` = 事实,不是入围券**(DEC-212 §1.1 · 2026-09-02用户拍板):"
            f"主力(**超大+大**)20 日窗 z vs 自身全历史基线"
            f"(`redflag_daily.swing_fund_leg_mkt` · iFinD 全市场序列 · DEC-230 D2 · "
            f"数据龄 ≤{_FUND_Z_MAX_AGE_TD} 交易日)· 本包有读数 **{len(_fund_z)}** 只 · "
            "⚠️ 点火榜证据 kind 里的 `资金z5d/60d` 是**另一个量**(5 日合计相对 60 日),同票可符号相反(`#619`)· "
            "印在「资金角色」那一格,**不给任何票入围权、不参与排序、不豁免位置折价**。"
            "⚠️ 为什么降级:它与**当日**涨跌 ρ=0.354、与**次日** ρ=0.0085(117k 标的日)"
            "= 价格的**同期镜像**;交叉 pre5 后完全被价格位置吸收(同 pre5 桶内 z 落差 <5pp,"
            "同 z 桶内 pre5 落差 20~25pp)⇒ **「资金确认」只是「已经涨过」的另一种说法**。"
            "· 口径:主力 = 超大+大,不是 `main_net_inflow` 源值(源值与两档符号相反的比例见 "
            "`src.core.capital_flow`)· 资金流保留的角色只剩**否决**(扳机「非大幅流出」/ S7 告警)"
            "与**事实**(本列 + seg2 资金段)"
            if _fund_z_read_ok
            else "🔴 **资金 z 事实列整源缺位**:`redflag_daily.swing_fund_leg_mkt` 读取失败 ⇒ "
            "本包资金 z 全列留白(刻意不退回 em/ths 源值分位:那个口径与两档"
            "符号相反的比例见 `src.core.capital_flow`)· "
            "⚠️ 这是**缺数据不是结论** —— 别读成「今天没有资金异常」;"
            "⚠️ 它**不影响入围名单**(DEC-212 §1.1 起 z 不再是入围券)"
        ),
        _research_supply_line(rows),
        *_two_pool_lines(rows),
        _ambush_seat_line(rows, trade_date, watch_codes=_ignition_watch_codes),
        *_band_budget_lines(
            rows,
            _exposure_used,
            weakest=_weakest,
            gear_cap=_gear_cap,
            gear_note=_gear_note,
        ),
        # A-01:降级必须看得见 —— 退回 raw 列时已用敞口会被高估、可分配空间会被低估
        *(
            []
            if _ps_readpath == "list_active"
            else [
                "🔴 **已用敞口口径降级**:`holdings.list_active()` 读失败,本包退回直读 "
                "`holdings.position_size` raw 列 ⇒ **已用敞口被高估、下面各档「可分配」被低估**"
                "(实测量级约 8.5pp)· 今晚各档 0.00% 的行里可能有本该有仓位的票,**按此打折读**"
            ]
        ),
        # DEC-215 §1.2 · 在途三桶 + 全成交最坏敞口 + 现金可买上限(只报不拦 · 在途不占信封)
        *_standing_bet_lines(conn, _exposure_used, _hold_rows, trade_date=trade_date),
        # PLAN 1.15:三条集中度行改吃 `_hold_rows`(读时派生占比),不再直接对表列求和
        *_basis_exposure_lines(conn, _hold_rows),
        *_direction_exposure_lines(conn, _hold_rows),  # DEC-204 · 方向(主线链)级 —— 第三个面
        *_industry_concurrency_lines(conn, _ind_hold),  # 挂起项 B · 同行业买入侧并发显形
        *_discovery_metric_lines(conn, rows),
    ]
    return {
        "rows": rows,
        "notes": notes,
        "phase": phase,
        # DEC-199 · 点火席附表原料(当日 qualifier 全行 · 含 theme_news 聚合用)
        "ignition_rows": ignition_rows,
        "ignition_read_failed": ignition_read_failed,
        # ⭐ AUDIT-2026-08-31 A-08 · 换仓议案(结构化 · 渲染成 F0-B 段 · 庭必须逐条回答)
        "displacement_motions": _displacement_motions(rows, _weakest),
        # 🔴 ISSUE-0903L · 点火 + 位置读数取数失败 ⇒ 包头首行拉红(渲染方读它)
        "entry_ctx_failed": _entry_ctx_failed,
        # DEC-218 D0 / D6 · 逐票读数与点火读数复用给点火榜 / 方向页 / 持仓页(同一份,不各查一次)
        "cycle_readings": _readings,
        "entry_ctx": entry_ctx,
        # ⭐ DEC-215 §1.1 · 信封已占(**唯一口径** = 实仓市值面 · `list_active()` 派生)
        #    旧的 `band_used_court` / `band_used_mkt` 两键随庭裁覆盖段一并删除
        #    (两键全仓零消费方 · F-L4-11)—— 一个量只留一个数。
        "band_used": dict(_track_used),
    }


_SQL_ARMED_BUY = """
SELECT DISTINCT ON (code) code, trigger_id, suggested_position_pct, track
FROM trigger_ledger
WHERE status = 'armed' AND arm_side IN ('buy', 'add')
ORDER BY code, trigger_id DESC
"""


def group_armed_by_industry(
    legs: list[dict[str, Any]], tags: dict[str, Any]
) -> dict[str, list[dict[str, Any]]]:
    """把 armed 买入腿按**主营行业**分组(纯函数 · 双向验收测试的挂点).

    🔴 分组键必须是行业不是 `direction_key` —— 双向验收:
    沪电+胜宏 同为「印制电路板」**要抓到**;某股+某股 分属两个行业**不许误伤**。
    """
    by_ind: dict[str, list[dict[str, Any]]] = {}
    for x in legs:
        t = tags.get(str(x.get("code")))
        key = (getattr(t, "primary", None) if t else None) or "(未知行业)"
        by_ind.setdefault(key, []).append(x)
    return by_ind


def _industry_concurrency_lines(conn: Any, hold_exposure: dict[str, float]) -> list[str]:
    """同行业买入侧并发显形(挂起项 B)· **只报不拦** · 取数失败降级一行不阻断证据包"""
    try:
        from src.core.industry import resolve as _res

        legs = [dict(r) for r in conn.execute(_SQL_ARMED_BUY).fetchall()]
        if not legs:
            return []
        by_ind = group_armed_by_industry(legs, _res([str(x["code"]) for x in legs]))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"evidence_pack_render · 同行业并发行降级 · {type(e).__name__}: {e!s:.100}")
        return ["⚠️ 同行业并发检查取数失败(不阻断证据包 · 挂起项 B 本日缺位)"]

    dup = {k: v for k, v in by_ind.items() if len(v) >= 2}
    if not dup:
        return [
            f"🧩 **同行业买入侧并发:0**(在武装的买入腿覆盖 {len(by_ind)} 个行业,无一行业 ≥2 只)"
            " · 判据=同一申万 L3 行业内**不同 code** 的 armed 买入腿(挂起项 B · **只报不拦**)"
        ]
    out = [
        "🧩 **同行业买入侧并发**(挂起项 B · **只报不拦** · 判据=同申万 L3 内不同 code 的 armed 买入腿)"
    ]
    for ind, xs in sorted(dup.items(), key=lambda kv: -len(kv[1])):
        held = hold_exposure.get(ind, 0.0)
        want = sum(float(x["suggested_position_pct"] or 0.0) for x in xs)
        detail = " + ".join(
            f"{x['code']}(#{x['trigger_id']}"
            + (f" {float(x['suggested_position_pct']):.1%}" if x["suggested_position_pct"] else "")
            + ")"
            for x in xs
        )
        out.append(
            f"　🔴 **{ind}**:{len(xs)} 只同时在武装 —— {detail}"
            f" · 该行业**已持仓 {held:.1%}** · 拟增 {want:.1%} ⇒ 合计约 {held + want:.1%}"
        )
    out.append(
        "　⚠️ **并发不等于错**(同行业两只票可以各有各的理由)· 但裁决庭须**显式回答**:"
        "是同一个逻辑下的重复下注,还是两个独立判断?—— 不回答等于默认它没被看见"
    )
    return out


_SQL_RESTING_BUY_DIRECTIVES = """
SELECT dd.code, COALESCE(s.name, '') AS name, dd.action, dd.trade_date, dd.fill_status,
       dd.fill_detail ->> 'reason_cn' AS rest_reason,
       d.target_position_pct AS pct,
       d.source_chain ->> 'price' AS px, d.source_chain ->> 'quantity_shares' AS qs
  FROM desk_directives dd
  JOIN decisions d ON d.decision_id = dd.decision_id
  LEFT JOIN stocks s ON s.code = dd.code
 WHERE dd.trade_date >= %(d)s
   AND dd.action = ANY(%(acts)s)
   AND d.voided_at IS NULL AND d.actually_executed IS NOT TRUE
   AND COALESCE(dd.user_response, '') <> 'vetoed'
   AND (dd.fill_status IS NULL OR dd.fill_status = 'resting')
 ORDER BY dd.trade_date, dd.created_at
"""


def _standing_bet_lines(
    conn: Any,
    exposure_used: float | None = None,
    hold_rows: list[dict[str, Any]] | None = None,
    trade_date: date_type | None = None,
) -> list[str]:
    """在途买入读数 —— **执行官已发、还没成交的买入指令** + 全成交最坏敞口 + 现金可买上限(只报不拦).

    🔴 2026-11-23 换对象(DEC-338 夜里不出买单):原读买入侧预案(`trade_plans`)∪ 无预案的活买腿,
    分三桶 + 由庭给每张单排成交优先级 —— 夜里不再有买入预案 ⇒ 那段恒 0;庭今晚真要知道的「在途」是
    指令账里挂着的买单(`desk_directives` · 取数口径同 `query_battle_plan` 的 `directives` 块与
    `desk_fill` 挂单判据:未作废 · 未成交 · `fill_status` 空或 `resting` · 没被否)。
    当日未成交 15:00 失效(DEC-332),开庭时通常为无 ⇒ 如实印「在途买入指令:无」。

    ⚠️ **在途不占信封**(它没花钱)· 本段是**读数不是闸**。读失败 ⇒ 返空(调用方印「没查成」,不假装为无)。
    """
    from src.desk_panel.waiting import DESK_BUY_ACTIONS

    d0 = trade_date or today_cn()
    try:
        rows = [
            dict(r)
            for r in conn.execute(
                _SQL_RESTING_BUY_DIRECTIVES, {"d": d0, "acts": sorted(DESK_BUY_ACTIONS)}
            ).fetchall()
        ]
    except Exception as e:  # noqa: BLE001 · 读数失败只丢这一段(不拖垮出包)
        logger.warning(f"evidence_pack_render · 在途读数失败 · {type(e).__name__}: {e!s:.120}")
        return []

    pct_all = sum(float(r["pct"]) for r in rows if r.get("pct") is not None)
    n_no_pct = sum(1 for r in rows if r.get("pct") is None)
    _worst_txt = ""
    if exposure_used is not None:
        _worst_txt = (
            f" · 🧮 **全成交最坏敞口 = 实仓 {exposure_used:.1%} + 在途 {pct_all:.1%} "
            f"= {exposure_used + pct_all:.1%}**"
        )
    _cash_txt = _cash_headroom_text(hold_rows, pct_all)
    src = "(执行官已发未成交的买入指令 · 指令账 `desk_directives` 挂单中 · 当日未成交 15:00 失效 · DEC-332)"
    if not rows:
        out = [f"🎯 **在途买入指令:无**{src}" + _worst_txt + _cash_txt]
    else:
        out = [
            f"🎯 **在途买入指令 {len(rows)} 张 · 合计 {pct_all:.1%}(不占信封"
            + (f" · 最坏敞口 {exposure_used + pct_all:.1%}" if exposure_used is not None else "")
            + f")**{src}"
            + _worst_txt
            + _cash_txt
        ]
        for r in rows[:12]:
            px, qs = r.get("px"), r.get("qs")
            out.append(
                f"　· {r['code']}{r.get('name') or ''} · {r.get('action')} · 交易日 {r.get('trade_date')}"
                + (f" · {qs} 股" if qs else "")
                + (f" @ {px}" if px else "")
                + (
                    f" · 目标 {float(r['pct']):.1%}"
                    if r.get("pct") is not None
                    else " · 无目标权重"
                )
                + f" · {'挂单中' if r.get('fill_status') == 'resting' else '未成交'}"
                + (f"({r['rest_reason']})" if r.get("rest_reason") else "")
            )
        if len(rows) > 12:
            out.append(f"　· …另 {len(rows) - 12} 张")
        if n_no_pct:
            out.append(
                f"　· ⚠️ **{n_no_pct} 张没有目标权重** ⇒ 上面的合计是**下界不是全量**,最坏敞口同理只会更高"
            )
    out.append(
        "　· 🔴 **这是读数不是闸**:在途**不占信封**(它没花钱),也**禁止把它读回成一个上限** —— "
        "**今晚不下买单**(夜里场次的买入类裁决一律拒(`plan.night_buy_only_panic_leg`)· 恐慌日的宽基由执行官当天尾盘按逆向账买(`etf.beta_rebound`));**执行官白天下几张单不设限**"
        "(买哪只、先买谁由他当场定 · 五行必答)。"
        "**持仓数另有程序底线**:同时持仓只数上限 = ceil(档位上限 ÷ 全部持仓的实际平均仓位)、夹在 4 ~ 10 只"
        "(`sizing.holdings_count_dynamic` · 快核守买入侧)。"
        "现在管这件事的是:**单只上限 = 权益 25% 与该票 20 日日均成交额 2% 取小**(`sizing.single_cap` · 单只合计含全部持仓与加仓)+ "
        "**环境档 = 顺势账的预算表**(顺势账的买入:全部持仓 + 在途买入 + 本单 ≤ 档 · 逆向账 / 事件账只受程序底线 · `env.gear_system_new_only`)+ **现金线**"
        "(总敞口 ≤100% 权益 · C-3b 杠杆整体移除)+ **三条集中度显形行**(basis / 申万行业 / 主线链)。"
    )
    return out


def _cash_headroom_text(hold_rows: list[dict[str, Any]] | None, pct_all: float) -> str:
    """现金可买上限(cash ÷ equity)· 拿不到就如实留白,**不编一个数**(哲学 7 数据缺位分级)。

    ⚠️ 无融资时它就是**物理上买得起多少**的天花板:三张 20% 的单同时成交在物理上做不到,
    真风险不是「敞口 103%」而是**先到价的单吃掉现金、最好的单没钱买**(审计 Q-A)。
    """
    if not hold_rows:
        return ""
    try:
        from src.db.accounts import MAIN_ACCOUNT, compute_account_equity, get_account_cash

        cash = get_account_cash(MAIN_ACCOUNT)
        if cash is None:
            return "　· ⚠️ **现金可买上限:未知**(账户 cash 未录 ⇒ 不 capital-aware)"
        rows = [r for r in hold_rows if str(r.get("account_id") or MAIN_ACCOUNT) == MAIN_ACCOUNT]
        equity = compute_account_equity(cash, rows)
        if not equity or equity <= 0:
            return "　· ⚠️ **现金可买上限:算不出**(权益 ≤0 或缺市值输入)"
        ratio = float(cash) / float(equity)
        _verdict = (
            f"在途 {pct_all:.1%} **仍在现金线内**(还剩 {ratio - pct_all:.1%} 可买)"
            if pct_all <= ratio
            else f"🔴 **在途 {pct_all:.1%} 已超现金线 {pct_all - ratio:.1%}** —— "
            "全成交在物理上做不到,**先到价的单会吃掉现金**"
        )
        return (
            f" · 💰 **现金可买上限 {ratio:.1%}**(cash ÷ 权益 · **无融资** ⇒ 这是物理天花板)· "
            f"{_verdict}"
        )
    except Exception as e:  # noqa: BLE001 · 现金行失败只丢这一句
        logger.warning(
            f"evidence_pack_render · 现金可买上限读取失败 · {type(e).__name__}: {e!s:.120}"
        )
        return ""


def machine_gear_cap(conn: Any, trade_date: date_type | None) -> tuple[float | None, str]:
    """环境档机器锚的总仓上限(#898 · DEC-283 R1)· 实现住 `env_gear_store.machine_cap_pct`(写口回执共用一份)."""
    from src.db.env_gear_store import machine_cap_pct

    return machine_cap_pct(conn, trade_date)


#: DEC-264 G1 夜表成员归簇依据 → 卡面一词(2026-10-14 · 元文件审计 #850 组 B:字段算了没人印)·
#: `concept` = 只因概念成员身份归进来、自身涨停原因不含这条线 ⇒ 庭读「卡位票」时要知道它是不是同一件事
_ASSIGN_BASIS_CN = {
    "reason_name": "原因含簇名",
    "reason_token": "原因含题材词",
    "concept": "仅概念成员",
}


def mainline_assign_basis_tag(basis: object) -> str:
    """旧行(DEC-306 之前)成员格尾巴「 · 归簇:…」(纯函数 · 无该键 ⇒ 空串不印)."""
    cn = _ASSIGN_BASIS_CN.get(str(basis or ""))
    return f" · 归簇:{cn}" if cn else ""


def mainline_member_home_tag(x: Any) -> str:
    """成员格尾巴(纯函数):DEC-306 起读归属标签(`home_tag` · 归属本线 / 挂名 · 归「X」/ 挂名 · 无线);
    旧行只有 `assign_basis` ⇒ 照旧印 DEC-264 G1 三档。"""
    t = str(x.get("home_tag") or "").strip()
    return f" · {t}" if t else mainline_assign_basis_tag(x.get("assign_basis"))


def surge_homes(conn: Any, rows: list[dict[str, Any]], d: date_type) -> dict[str, Any]:
    """主线页强候选的归属(`home_line.load_homes` · 截至 d 收盘的说法 + 模型裁定)· 读不到返 {}(只少一个标,不挡页)."""
    codes = {
        str(x.get("code"))
        for r in rows
        for x in (r.get("surge_codes") or [])
        if isinstance(x, dict) and x.get("code")
    }
    if not codes:
        return {}
    try:
        from src.fetch.home_line import load_homes

        return load_homes(conn, rows, codes, d)
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"evidence_pack_render · 强候选认线失败(本段不标挂名)· {type(e).__name__}: {e!s:.120}"
        )
        return {}


def surge_home_tail(h: Any, cluster_key: Any) -> str:
    """强候选尾巴(纯函数):归属已认到**别的线** ⇒「 · 挂名 · 归「X」」;归本线 / 认不出(未涨停的票多半没说法)⇒ 空串.

    认不出不标「挂名 · 无线」:强候选本来就是「还没涨停的概念成员」,没说法是常态,标了就是满屏噪声(与涨停成员的读法不同)。
    """
    if h is None or not getattr(h, "cluster_key", None) or h.cluster_key == str(cluster_key or ""):
        return ""
    return f" · 挂名 · 归「{h.cluster_name or h.cluster_key}」"


def render_capacity_lines(conn: Any, *, trade_date: date_type | None = None) -> list[str]:
    """「🧮 组合侧四数」段 —— 三份就绪包与证据包共用的组合侧读数(0-LLM · DEC-215 D-1 / §1.2).

    四个数:① **今日可装下**(`size` 的组合侧夹取值 = `headroom_pct(实仓市值占比)`)·
    ② 在途合计 · ③ 全成交最坏敞口 · ④ 现金可买上限 —— **只有 ① 是「装不装得下」的答案**,
    ②③④ 是读数不是闸(`_standing_bet_lines` 原样复用,不另算一份)。

    🔴 **为什么要有这一段**(2026-09-10 pm 槽实证):此前只有夜间证据包印这四个数,09:55 / 13:55
    两份就绪包一个都不印 ⇒ 槽里的 LLM 自己拿 `list_active_holdings` + `list_trade_plans` 相加,
    把「实仓 42.29% + 在途 62.30% = 104.59% > 现金线」写成「**组合侧今天装不下任何新仓**」,
    还把「该腾仓位」交给了段 A —— 而按 DEC-215 D-1 在途不是减数,真值是 57.71%;超现金线的处置
    是成交优先级 + 执行卡现金核对(卖不卖是用户的判断),不是任何段的卖出义务。
    ⇒ 算式收口到 `headroom_pct` 一处,读法写进段尾;两槽 spec 改为「只抄不算」。

    读失败 ⇒ 返回一段「没查成」并写明正确算式,**不返回空列表**(空 = 槽又得自己算)。
    """
    from src.db import holdings as _holdings_db

    head = "## 🧮 组合侧四数(机械读数 · 两槽只抄不算 · DEC-215 D-1 / §1.2)"
    _fallback_how = (
        "别自己相加:① 今日可装下 = 现金线 "
        f"{CASH_LINE:.0%} − 实仓市值占比(`get_holdings_summary().total_position`),"
        "**在途不是减数**;②③④ 在途 = 执行官已发未成交的买入指令(`query_battle_plan` 的 `directives` 挂单中)只报不拦;"
        "算不出写 `unknown`。"
    )
    try:
        expo = _holdings_db.active_exposure()
    except Exception as e:  # noqa: BLE001 · 单段失败不毁整包,但必须写明算式(别让槽自己减在途)
        logger.warning(
            f"render_capacity_lines · active_exposure 失败 · {type(e).__name__}: {e!s:.120}"
        )
        return [head, f"- ⚠️ **本段没查成**({type(e).__name__})。{_fallback_how}"]
    used = float(expo.get("total_pct") or 0.0)
    rows = list(expo.get("rows") or [])
    gcap, gnote = machine_gear_cap(conn, trade_date)
    # 🔴 DEC-341:环境档 = 顺势账的预算表 —— 全部持仓都算进分子(DEC-332 §5.3 全系统仓 · 来源拆分退役),只管顺势账的买入(逆向 / 事件账不受)
    left = headroom_pct(used, gcap)
    if gcap is not None:
        formula_txt = (
            f"min(现金线 {CASH_LINE:.0%}, 档位 {gcap:.0%}) − 实仓市值占比 {used:.2%} = {left:.2%}"
        )
        caliber_txt = "(全部持仓都算 · DEC-332 §5.3)"
    else:
        formula_txt = f"现金线 {CASH_LINE:.0%} − 实仓市值占比 {used:.2%} = {left:.2%}"
        caliber_txt = ""
    lines = [
        head,
        f"- ① **今日可装下 `size` = {formula_txt}**{caliber_txt}"
        + (
            "(⚠️ 至少一仓占比是回退值 / 权益缺 ⇒ 实仓数不完整,按 `?` 读)"
            if expo.get("equity_incomplete")
            else ""
        )
        + " —— 这是 `size` 的组合侧夹取值(算式 `headroom_pct` · 与证据包 / 闸门同一个);"
        "**在途买入指令不是 `size` 的减数**(它没花钱 · 快核在可成交那一拍另算全部持仓 + 在途买入 + 本单)。"
        + f" · {gnote}"
        + (
            f" · 🔴 **超档 {used - gcap:.1%} ⇒ 先降仓**:快核拦一切新买直到实仓 ≤ 档位(DEC-332 §5.3 · 全部持仓都算)"
            if gcap is not None and used > gcap
            else ""
        ),
        "- ②③④ 在途合计 / 全成交最坏敞口 / 现金可买上限(**读数不是闸**):",
    ]
    standing = _standing_bet_lines(conn, used, rows, trade_date=trade_date)
    if standing:
        lines += standing
    else:
        lines.append(
            "　· ⚠️ 在途读数没查成 —— 走 `query_battle_plan` 的 `directives`(挂单中的买入指令)只报不拦;"
            "① 不受影响(它本来就不减在途)"
        )
    # 🪦 「市场级仓位系数:已退役」说明一句(DEC-283 R8)随系数读口删(DEC-342 · 12-03 死件确认 · 环境只由环境档管一次)
    lines.append(
        "- 🔴 **读法**:① > 0 = 今天装得下 ① 这么多;②③④ 超现金线**不撤任何一张、不产「腾仓位」议案、"
        "不把它读成「装不下」**(DEC-215 拍板 D-1 · DEC-206(略))—— "
        "钱不够时谁先成交由执行官白天当场定(快核 · 钱只印缺口不拦 · DEC-296)。"
        "`solo_size` 与 ① 并排读,两个 0 理由不同(前者真不该买 · 后者才是「今天装不下」)。"
    )
    return lines


def _weakest_holding_by_band(conn: Any) -> dict[str, tuple[str, float]]:
    """浮亏最深的持仓(code, pnl_pct)· displacement 对照的输入 · 失败返空不带挂包.

    🔴 DEC-218 D5(2026-09-04):三轨退净,`holdings.holding_horizon` 冻结(新行 NULL)⇒
    不再「每轨各取最弱」,改为**全部活跃持仓里浮亏最深的一只**,并映射到每个窗口带标签
    (调用面 `weakest.get(band_label)` 不动)。函数名保留是为了调用面与测试不漂。

    ⚠️ 「最弱」判据 = **浮亏最深**,这是个**排序键不是卖出理由** ——
    真正的卖出裁决只能走段1 kill 语义(DEC-134 反向证据门:「浮亏 X%」不是理由)。
    本函数只负责把「谁排在队尾」摆上桌,换不换、按什么理由换,归庭。
    """
    try:
        # 🔴 conn-or-cursor 归一(v6-C 2026-08-27 · T 组实测:render_pack_file 传的是 cursor,
        #   Cursor 无 .cursor ⇒ 换仓对照段恒降级)。psycopg3 Cursor.connection 回指真连接,
        #   与 :1408 select_persona_universe 同款既有范式。
        conn = getattr(conn, "connection", conn)
        with conn.cursor() as cur:
            cur.execute(
                "SELECT code, "
                "  ((current_price / NULLIF(cost_price, 0)) - 1) * 100 AS pnl_pct "
                "FROM holdings WHERE closed_at IS NULL AND cost_price > 0 "
                "  AND current_price IS NOT NULL"
            )
            weakest: tuple[str, float] | None = None
            for row in cur.fetchall():
                code = str(row["code"] if isinstance(row, dict) else row[0])
                pnl = float(row["pnl_pct"] if isinstance(row, dict) else row[1])
                if weakest is None or pnl < weakest[1]:
                    weakest = (code, pnl)
            if weakest is None:
                return {}
            return {(band_label(k) or k): weakest for k, _lo, _hi in WINDOW_BANDS}
    except Exception as e:  # noqa: BLE001 · 对照行失败只丢一行提示,不丢包
        logger.warning(f"evidence_pack_render · 换仓对照读持仓失败 · {type(e).__name__}: {e}")
        return {}


# rule:stop.floor_atr
def _band_budget_lines(
    rows: list[dict[str, Any]],
    exposure_used: float,
    weakest: dict[str, tuple[str, float]] | None = None,
    gear_cap: float | None = None,
    gear_note: str = "",
) -> list[str]:
    """DEC-193 P3 · 下注档剩余空间 + **0.00% 行的语义**(不写明必被误读成怯懦)。

    🔴 DEC-218 ⑦(2026-09-04):第二个入参从 `band_used: dict` 改成 `exposure_used: float` ——
    单信封单档之后「已占」只有一个数(实仓市值面合计),按标签查字典的那层没有对象了
    (旧版按 `band_label` 查一个按 `holding_horizon` 分组的字典,两边键永远对不上 ⇒ 已占恒 0)。
    同批删掉 `t_max_band == bkey` 的入池条件:`t_max_band` 自 D7 起停产,留着它 = 恒空。

    🔴 W1-10(2026-09-11 · N8):**不再按行序分摊** —— 每行「今日可装下」= min(独立仓位, 池余量),
    池余量对所有行是同一个数;只有池余量本身为 0 时才有 0.00% 行。
    那**不是**「这只票不值得买」,是「**今天没空间了**」——
    两者的处置完全相反(前者该换票,后者该先腾仓位或改窗口)。

    🔴 **DEC-214 C-3(2026-09-03)**:`position_sizing._TRACK_CAP`(分带信封)**已整删**
    —— 上一版这里写着「一个数都没改」,那句话现在是假的。信封只剩**一个**:
    现金线(总敞口 ≤100% 权益);两档读的是同一个 cap,差别只在「已占」各自是多少。
    🔴 **不为 basis 另拍 cap**(DEC-203 §3.3 · SAME_INDUSTRY_CAP 先例):
    basis 集中度**只上卡面**(见 `_basis_exposure_lines`),裁量交裁决庭。

    ⭐ 2026-08-19 · zeros 存在时附**换仓对照**(displacement):满仓后系统结构性不产生
    换仓建议是当前最大机会漏损之一(A3 §P3)—— 候补票与「持仓同档最弱一只」并排给出,
    换不换权在裁决庭(卖出必经段1 kill 语义,本行只是把比较摆上桌)。

    ---
    🔴 **AUDIT-2026-08-31 批1 起,本段全部读数降为「组合注记」** ——
    庭抄的目标权重改读 F0 表的 **独立仓位** 列(A-06)。本段回答的是另一个问题:
    「**今天这一档还装得下多少**」。两个答案并排出现,后者不许把前者改写成 0。
    ⭐ **分母 = 实仓市值面**(DEC-215 §1.1 · 拍板 DEC-210 D-1 推翻 08-31 #2 计划面)——
    分母答「真钱占了多少」;并列口径行与 `no_court_target` 行随之删除(一个量只印一个数)。
    在途预案**不占**本段任何一档,但每晚在 `_standing_bet_lines` 印三桶 + 最坏敞口。
    """
    out: list[str] = []
    for bkey, _lo, _hi in WINDOW_BANDS:
        lab = band_label(bkey) or ""
        cap = CASH_LINE  # DEC-214 C-3:单信封 —— 一个 cap,不按标签取
        # 参与分摊 = 该档算得出 `size_hint` 的行(⑦ 后不再有「T_max 档」的入池条件)
        rs = [
            r for r in rows if ((r.get("bands") or {}).get(bkey) or {}).get("size_hint") is not None
        ]
        if not rs:
            continue
        used = float(exposure_used or 0.0)
        # 🔴 DEC-332 §5.3:全部持仓都算(DEC-287 H-2 系统口径退役)· 唯一算式(DEC-215 D-1 · 在途不是减数 · #898 含档位上限)
        left = headroom_pct(used, gear_cap)
        zeros = [r for r in rs if float(r["bands"][bkey]["size_hint"] or 0) <= 0]
        # W1-10:每行独立对池 ⇒ 「被池夹住」的行 = 独立仓位 > 池余量(依据列 `headroom`)
        clamped = [r for r in rs if str(r["bands"][bkey].get("sizing_binding") or "") == "headroom"]
        line = (
            f"🔑 **{_BAND_CN.get(bkey, bkey)} 档空间**(标签 {lab} · **组合注记,不是建议侧的数**):"
            + (
                f"信封 min(现金线 {cap:.0%}, 档位 {gear_cap:.0%})"
                if gear_cap is not None
                else f"信封 {cap:.0%}"
            )
            + f" − **实仓市值占比 {used:.1%}** = 池余量 **{left:.2%}** · "
            f"每行「今日可装下」= min(独立仓位, 池余量),**不逐行扣减**"
            f"(W1-10 · DEC-218 D7 后行序无优劣)· 被池夹住 {len(clamped)}/{len(rs)} 行"
        )
        if gear_note:
            line += f" · {gear_note}"
        if gear_cap is not None and used > gear_cap:
            line += (
                f" · 🔴 **超档 {used - gear_cap:.1%} ⇒ 先降仓**:快核拦一切新买直到实仓 ≤ 档位"
                "(DEC-283 R1 · 来源拆分读不到 ⇒ 按总仓口径 · 下面 0.00% 行的成因是档位,不是候选质量)"
            )
        if zeros:
            line += (
                f" · ⚠️ **另 {len(zeros)} 行「今日可装下」= 0.00%,而它们的独立仓位不为 0** —— "
                "**这是组合记账事实,不是候选质量结论**(要它们就先腾仓位或换一档窗口)· "
                "🔴 庭必须逐只给理由,**不许并进 `rr_gate` 桶走免五件套通道**(A-04/A-05)"
            )
            wk = (weakest or {}).get(lab)
            if wk is not None:
                _top = zeros[0] if zeros else None  # DEC-218 D7:无带内名次 · 取行序首位
                _top_code = str(_top.get("code")) if _top else "—"
                line += (
                    f" · 🔁 **换仓对照**:候补第 1 名 {_top_code} vs 持仓同档最弱 "
                    f"{wk[0]}(浮盈亏 {wk[1]:+.1f}%)—— 逐条议案见 **F0-B 换仓议案**段"
                )
        out.append(line)
    if not out:
        return out
    out.append(
        "　· 🔴 **独立仓位 = 波动率定量**(DEC-193):`单笔风险预算 ÷ 止损宽度`,"
        f"**不读任何历史胜率**。止损宽度 = **k {STOP_FLOOR_ATR_K:g} × 该股 ATR20**(DEC-214 C-1 拉平为单值)⇒ "
        "**波动大的票自然买得少,而每笔亏损金额相同**。"
    )
    out.append(
        "　· ⭐ **信封分母 = 实仓市值面**(DEC-215 · 拍板 D-1 推翻 08-31 #2(略)):"
        "分母只答「**真钱占了多少**」—— 与总敞口、闸门 15、四条账**同一个分母**。"
        "⚠️ 总敞口比的是**现金线 100% 权益**(DEC-214 C-3b 杠杆已移除)。"
        "⚠️ **在途预案(含庭已裁的目标权重)不占这里的任何一档** —— 它没花钱;"
        "它的读数在下面「在途建议」三桶与「全成交最坏敞口」行,**那两个数不是上限**。"
    )
    return out


def _displacement_motions(
    rows: list[dict[str, Any]],
    weakest: dict[str, tuple[str, float]] | None,
    *,
    top_n: int = 3,
) -> list[dict[str, Any]]:
    """每档「可装下=0 但独立仓位>0」的候补 top-N × 该档最弱持仓 · 结构化议案(纯函数)."""
    motions: list[dict[str, Any]] = []
    for bkey, _lo, _hi in WINDOW_BANDS:
        lab = band_label(bkey) or ""
        # 🔴 DEC-214 C-3:原有一道「该标签没有分带 cap 就跳过」的守卫 —— 分带 cap 删了,
        #    守卫也随之删。它当年的副作用正是 DEC-214 §0 点名的病:`core` 档从来没被排过队。
        wk = (weakest or {}).get(lab)
        # 🔴 触发判据 = **可装下 0 ∧ 独立仓位 > 0**(不是「显 0.00%」)——
        #    后者与 `rr_gate` 的 0 长得一模一样,而两者处置完全相反(A-04 病根)。
        # DEC-218 ⑦:`t_max_band == bkey` 入池条件删(T_max 已随 D7 停产 · 留着恒空)
        cands = [
            r
            for r in rows
            if not r.get("is_holding")
            and float(((r.get("bands") or {}).get(bkey) or {}).get("size_hint") or 0) <= 0
            and float(((r.get("bands") or {}).get(bkey) or {}).get("solo_size") or 0) > 0
        ]
        if not cands or wk is None:
            continue
        motions.append(
            {
                "band": bkey,
                "band_cn": _BAND_CN.get(bkey, bkey),
                "track_label": lab,
                "incumbent": {"code": wk[0], "pnl_pct": wk[1]},
                "challengers": [
                    {
                        "code": str(r["code"]),
                        "name": str(r.get("name") or ""),
                        "rr": ((r.get("bands") or {}).get(bkey) or {}).get("rr"),
                        "solo_size": ((r.get("bands") or {}).get(bkey) or {}).get("solo_size"),
                        "realize_clues": r.get("realize_clues") or {},
                    }
                    for r in cands[:top_n]
                ],
                "squeezed_n": len(cands),
            }
        )
    return motions


def _render_displacement_block(
    motions: list[dict[str, Any]], face: dict[str, str] | None = None
) -> list[str]:
    """F0-B 换仓议案段(A-08)· 空则产一行「本晚无满档窗口」—— **不静默消失**。

    `face`(`#526`):点火榜上的票 → 方向键 = D6 候选面**机械那一半**;另一半(研判场当晚建议)
    建包时还不存在,由庭对照。None = 点火榜没读到(列里印「?」,不许印成「不在」)。
    """
    lines = [
        "## F0-B 换仓议案(displacement · A-08 机械产 · **庭必须逐条回答**)",
        "",
    ]
    if not motions:
        lines += [
            "- ✅ **本晚无满档窗口** —— 每一档的「今日可装下」都还有空间,不需要换仓即可下注。",
            "",
        ]
        return lines
    lines += [
        "- 🔴 **这一段存在 = 有档窗口满了**,而满档下的正确动作是「**比较**」不是「**沉默**」。",
        "  候补票的**独立仓位**已在 F0 表给出(那是建议侧的答案,不受满档影响);",
        "  本段回答的是另一半:**要装下它,得先腾谁**。",
        "- ⚖️ **裁决路径**:换仓 = 段1 卖出裁决(kill 语义 · `reduce/sell` 必附结构破坏/"
        "逻辑证伪/估值过热之一 + 数据)+ 段2 买入裁决(全要件),**两庭各走各的闸**。",
        "  🔴 「浮亏 X%」**不是**卖出理由(DEC-134)—— 下面的浮盈亏只是**排序键**,"
        "用来指出谁排在队尾,不构成任何卖出证据。",
        "- 🔴 **庭对每条议案只有三种终态**:①换(段1 出 kill 裁决 + 段2 出买入裁决)"
        "②不换并写明**为什么现任比候补更值得占这个位置**(对比要具体到 RR/兑现依据/催化时点)"
        "③改窗口(候补换一档下注,避开满档)。**不回答 = 默认它没被看见。**",
        "- 🔴 **候补得先在候选面里**(D6 = 研判场当晚建议 ∪ 方向内点火榜 · `#526`):下表「候选面」列 ✗ "
        "且研判场没建议它 ⇒ 这张议案**只剩一种终态**「不换 · 候补在候选面外」—— 写进终稿与 segB,"
        "**不落 `candidate_verdict`**(那一行会让 N3「candidate_verdict ⊆ 候选面」机械核报红,"
        "而这是记账口径冲突、不是越权裁决;方向外的票本来就不裁,只进新簇线索)。",
        "",
    ]
    for m in motions:
        inc = m["incumbent"]
        lines.append(
            f"### {m['band_cn']} 档(标签 {m['track_label']})· 被挤掉 {m['squeezed_n']} 只 "
            f"· 现任队尾 **{inc['code']}**(浮盈亏 {inc['pnl_pct']:+.1f}%)"
        )
        lines.append("")
        lines.append("| 候补 | code | name | 候选面(D6) | RR | 独立仓位 | 兑现线索 |")
        lines.append("|---|---|---|---|---|---|---|")
        for i, c in enumerate(m["challengers"], 1):
            _rr = f"{c['rr']:.2f}" if isinstance(c.get("rr"), (int, float)) else "—"
            _sz = f"{c['solo_size']:.1%}" if isinstance(c.get("solo_size"), (int, float)) else "—"
            if face is None:
                _fc = "?(点火榜未读到)"
            elif str(c["code"]) in face:
                _fc = f"✓ 点火榜 · {face[str(c['code'])]}"
            else:
                _fc = "✗ 不在点火榜"
            lines.append(
                f"| 第 {i} | {c['code']} | {c['name']} | {_fc} "
                f"| {_rr} | {_sz} | {_fmt_clues(c.get('realize_clues'))} |"
            )
        lines.append("")
    return lines


#: 在场持仓按**兑现依据**分组的敞口(DEC-203 §3.3 · pending_work#276 ⑤)
#: 🔴 三笔同靠 `theme_ignition` 的单**风险相关**(同一波情绪退潮一起死),
#:    而旧三轨捕捉不到这个相关性 —— 信封以为分散了,其实是一笔。
#
# 🔴 PLAN 1.15(DEC-210 · L4 F-02)· 三条集中度行原来直接对 holdings 的 position_size 表列求和,
#    而那是**建仓意图比例**不是当前占比:09-01 的包印「ai_compute_chain 38.1% / 半导体 20.4%」,
#    派生真值是 **29.0% / 14.9%** —— 高估 9.1pp。同一个病 08-30 已在 `ops_digest`
#    与 `holdings_read` 修过并写下「38.1% 错」,证据包这三行**没跟上**(本项目病史第一复发点)。
#    ⇒ SQL 只负责**分组关系**(哪只票挂哪个 basis / 哪条链),占比一律由
#    `list_active()` 的读时派生行在 Python 侧聚合(与 `_track_used_mkt` 同一份 `_hold_rows`,
#    零新 SQL、零第四份实现)。
_SQL_BASIS_BY_CODE = """
SELECT h.code, d.realize_basis
FROM holdings h
JOIN LATERAL (
    SELECT realize_basis FROM decisions
    WHERE domain = 'stocks' AND stock_code = h.code AND voided_at IS NULL
      AND action_type IN ('buy', 'conditional_buy') AND realize_basis IS NOT NULL
    ORDER BY decision_date DESC, created_at DESC LIMIT 1
) d ON TRUE
WHERE h.closed_at IS NULL
"""


_SQL_DIRECTION_BY_CODE = """
SELECT DISTINCT d.direction_key, ks->>'code' AS code
FROM active_directions d, jsonb_array_elements(d.key_stocks) ks
WHERE d.status = 'active' AND ks->>'code' IS NOT NULL
"""

#: 在途 armed 买入腿按链聚合(「这条链上还挂着几张没落地的单」= 集中度的**前瞻**那一半)
_SQL_DIRECTION_ARMED = """
WITH dc AS (
    SELECT DISTINCT d.direction_key, ks->>'code' AS code
    FROM active_directions d, jsonb_array_elements(d.key_stocks) ks
    WHERE d.status = 'active' AND ks->>'code' IS NOT NULL
)
SELECT dc.direction_key, count(DISTINCT t.code) AS n,
       string_agg(DISTINCT t.code, '/') AS codes
FROM dc JOIN trigger_ledger t
  ON t.code = dc.code AND t.status = 'armed' AND t.arm_side IN ('buy', 'add')
GROUP BY dc.direction_key ORDER BY n DESC
"""


def _pct_of(row: dict[str, Any]) -> float:
    """一条派生持仓行的当前占比(取不到当 0 · 上游 `list_active` 已保证有 basis 标)。"""
    v = row.get("position_size")
    try:
        return float(v) if v is not None else 0.0
    except (TypeError, ValueError):
        return 0.0


def _with_origin(row: dict[str, Any]) -> str:
    """集中度行里的 code(DEC-332 §5.3 起不再跟来源标签 · 函数名留给调用点)."""
    return str(row.get("code") or "")


def _exposure_group(
    hold_rows: list[dict[str, Any]], key_by_code: list[tuple[str, str]]
) -> list[dict[str, Any]]:
    """按 (分组键, code) 关系把**派生占比**聚合成集中度行(纯函数 · 与 SQL 侧口径无关)。

    一票可属多组(多链)⇒ 各组之和天然可 >100%,那不是算错(见 `_direction_exposure_lines`)。
    """
    by_code = {str(r.get("code") or ""): r for r in hold_rows}
    agg: dict[str, list[str]] = {}
    for key, code in key_by_code:
        if code in by_code:
            agg.setdefault(key, []).append(code)
    out = [
        {
            "key": key,
            "n": len(codes),
            "pct": sum(_pct_of(by_code[c]) for c in codes),
            # DEC-215 §1.4 · 每个 code 跟一个来源标签(只作归因显示 · 不进任何闸)
            "codes": "/".join(_with_origin(by_code[c]) for c in sorted(codes)),
        }
        for key, codes in agg.items()
    ]
    return sorted(out, key=lambda r: float(r["pct"]), reverse=True)


def _fallback_note(hold_rows: list[dict[str, Any]]) -> str:
    """占比里有几行是 fallback(意图值)—— 有就必须说,否则读者把它当真占比。"""
    n = sum(1 for r in hold_rows if str(r.get("position_size_basis") or "") != "derived")
    if not n:
        return ""
    return (
        f" · ⚠️ 其中 **{n} 行是 fallback 意图值**(缺账户 cash / 真股数 / 现价)"
        f"—— 那几行的占比不随行情变,读的时候按此打折"
    )


def _direction_exposure_lines(conn: Any, hold_rows: list[dict[str, Any]]) -> list[str]:
    """按主线链看集中度 · **只报不拦 · 不设 cap**(DEC-204 · 同 DEC-203 §3.3 先例)。

    三格:① 每条链的**已建仓**占比 ② 每条链的**在途 armed 买入腿** ③ **不在任何链上**的持仓。
    取数失败只丢本行,不丢包(与 basis / 行业两行同纪律)。
    """
    out: list[str] = []
    try:
        pairs = [
            (str(r["direction_key"]), str(r["code"]))
            for r in conn.execute(_SQL_DIRECTION_BY_CODE).fetchall()
        ]
        armed = [dict(r) for r in conn.execute(_SQL_DIRECTION_ARMED).fetchall()]
    except Exception as e:  # noqa: BLE001 · 本行失败只丢一行,不丢包
        logger.warning(f"evidence_pack_render · 方向集中度行降级 · {type(e).__name__}: {e!s:.120}")
        return ["⚠️ **方向级集中度取数失败**(本日缺位 · 如实报,不是「无集中」)"]
    held = _exposure_group(hold_rows, pairs)
    on_chain = {c for _k, c in pairs}
    orphan = sorted(
        (r for r in hold_rows if str(r.get("code") or "") not in on_chain),
        key=_pct_of,
        reverse=True,
    )

    if held:
        body = " · ".join(
            f"**{r['key']}** {float(r['pct']):.1%}({r['n']} 只:{r['codes']})" for r in held
        )
        out.append(f"🧭 **按主线链的集中度(已建仓)**:{body}{_fallback_note(hold_rows)}")
    else:
        out.append(
            "🧭 **按主线链的集中度(已建仓):当前持仓无一只落在 active 链的 `key_stocks` 上** · "
            "**本行为空 ≠ 已分散**(它同时可能意味着持仓与研究资产脱节 —— 见下面孤儿行)"
        )
    if armed:
        out.append(
            "　· **在途 armed 买入腿**:"
            + " · ".join(f"{r['direction_key']} {r['n']} 张({r['codes']})" for r in armed)
            + " ⇒ 落地后叠加在上面那一行上"
        )
    if orphan:
        out.append(
            f"　· ⚠️ **{len(orphan)} 只持仓不在任何 active 链上**:"
            + " · ".join(f"{_with_origin(r)}({_pct_of(r):.1%})" for r in orphan[:8])
            + " —— 它们的论点当前没有主线在托,持仓法庭该问一句凭什么还拿着"
        )
    out.append(
        "　· 🔴 **不设 cap,只显形**(DEC-204 · 同 DEC-203 §3.3):一条链上的票可以横跨"
        "**多个申万行业、挂不同 `realize_basis`** ⇒ basis 行与行业行**都照不到它们是同一件事**。"
        "**一票可属多链,各链占比之和可 >100%,那不是算错。** "
        "裁决庭须显式回答:今晚这一注是不是又加在同一条链上?—— 不回答等于默认它没被看见。"
    )
    return out


def _basis_exposure_lines(conn: Any, hold_rows: list[dict[str, Any]]) -> list[str]:
    """按兑现依据看集中度 · **只报不拦 · 不拍 cap**(DEC-203 §3.3 · SAME_INDUSTRY_CAP 先例)。

    🔴 为什么不拍一个数:定值需要「同 basis 集中度 vs 后续回撤」的分布证据,
    拍一个数 = 开一个新的怯懦闸(DEC-183 刚移除过一批)。**占比上卡面,裁量交裁决庭。**
    """
    try:
        pairs = [
            (str(r["realize_basis"]), str(r["code"]))
            for r in conn.execute(_SQL_BASIS_BY_CODE).fetchall()
        ]
    except Exception as e:  # noqa: BLE001 · 本行失败只丢一行,不丢包
        logger.warning(
            f"evidence_pack_render · basis 集中度行降级 · {type(e).__name__}: {e!s:.120}"
        )
        return ["⚠️ **basis 集中度取数失败**(本日缺位 · 如实报,不是「无集中」)"]
    rows = _exposure_group(hold_rows, pairs)
    if not rows:
        return [
            "🧭 **按兑现依据的集中度:无在途承诺**(现有持仓均建于 DEC-203 兑现窗口上线之前 ⇒ "
            "`realize_basis` 为空)· 新下注开始带 basis 后本行自然长出来 · **本行为空 ≠ 已分散**"
        ]
    body = " · ".join(
        f"**{r['key']}** {float(r['pct']):.1%}({r['n']} 只:{r['codes']})" for r in rows
    )
    return [
        f"🧭 **按兑现依据的集中度**:{body}{_fallback_note(hold_rows)}",
        "　· 🔴 **不设 cap,只显形**(DEC-203 §3.3 · 同 `SAME_INDUSTRY_CAP` 先例):"
        "三笔同靠 `theme_ignition` 的单是**风险相关**的(同一波情绪退潮一起死),"
        "旧三轨捕捉不到这个相关性。裁决庭须**显式回答**:今晚这一注是不是又押在同一个「谁来推」上?"
        "—— 不回答等于默认它没被看见。",
    ]


#: 涨停状态字面 → 人读(`limit_list_daily.limit_status` 真值域,现查 U/Z/D)
_LIMIT_STATUS_CN: dict[str, str] = {"U": "涨停", "Z": "炸板", "D": "跌停"}


def _hhmm(raw: Any) -> str:
    """涨停首封时间 → `HH:MM` · 取不到返空串。

    ⚠️ 施工首跑连踩两次,两次都是「**看起来像时间但不是时间**」:
    ① `str(...)[:5]` 把 `130941` 印成 `13094`;
    ② 上午的真值是 **5 位** `HMMSS`(`93609` = 09:36:09)⇒ 取前两位得到 `93:60`。
    ⇒ 先补零到 6 位再切。**宁可留空,也不印一个半截数** —— 读的人不会怀疑它。
    """
    t = "".join(ch for ch in str(raw or "") if ch.isdigit())
    if len(t) == 5:
        t = "0" + t  # 上午 9 点档:HMMSS → HHMMSS
    return f"{t[:2]}:{t[2:4]}" if len(t) >= 4 else ""


def _as_date(v: Any) -> date_type | None:
    """`realize_clues` 里的 ISO 日期串(落库 JSONB 只存得下串)→ date · 取不到 ⇒ None(不印日期,不猜)."""
    if isinstance(v, date_type):
        return v
    try:
        return date_type.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


#: 点火来源 → 卡面一字标(值域 = `src.db.ignition.IGNITION_SOURCES`)· 代理路 `δ` 必须看得出来
_IGNITION_SRC_TXT: dict[str, str] = {
    "first_board": "板",
    "volume_breakout": "量",
    "catalyst_landed": "催",
    "anchor_reached": "锚",  # DEC-229 ②:研究锚位到价日(方向图确认价被穿越 · 观察腿 fired 日)
    "mainline_member_surge": "主",  # DEC-234 A3:市场主线 top 簇内未涨停强候选日(≥+5% ∧ 站上 MA20 ∧ 收在振幅上半)
    "relay": "继",  # DEC-262 C4:中继点火(本轮 ≥5 日未破位 · ≥3 日缩量回落 · 放量新高 ⇒ 钟重置)
    "accel": "加",  # DEC-289 P5:持续加速确认(新高 / 涨停 ∧ 一致看多锁仓或承接 ∧ 无失效信号 ⇒ 钟重置)
    "direction_delta": "δ",  # 方向图新证据日 · **代理**(C 轮 5.6 换成真武装腿的 fire 日)
}


# DEC-261 批 3 后半:身份词表单一出处 `game_state_lines.IDENTITY_ZH`(F0 格 / 深页 / 回踩窗页同一份 · 守卫 test_dec261b)
_IDENTITY_ZH = _GL_IDENTITY_ZH


def _fmt_game(r: dict[str, Any]) -> str:
    """F0「博弈」格(DEC-261):有效换手(basis)· 现价 vs 强手成本 ‖ 筹码均价(用户2026-10-30 拆开)· 20 日买/卖方 · 弱手接盘度 · 全是读数."""
    g = r.get("game_state") or {}
    if not g:
        return "—(无当日博弈行)"
    turn = g.get("eff_turnover_pct")
    basis = str(g.get("eff_float_basis") or "")
    b_mark = "" if basis == "top10_locked" else ("ᶠ" if basis.startswith("free_share") else "ᵒ")
    turn_txt = f"换手{float(turn):.1f}%{b_mark}" if turn is not None else "换手—"
    pv = g.get("px_vs_strong_cost_pct")
    pv_txt = f"强手{float(pv):+.0f}%" if pv is not None else "强手—"
    pc = g.get("px_vs_chip_cost_pct")
    pv_txt += f" · 筹码均价{float(pc):+.0f}%" if pc is not None else " · 筹码均价—"
    roles = f"{_IDENTITY_ZH.get(str(g.get('buyer_20d')), '?')}买/{_IDENTITY_ZH.get(str(g.get('seller_20d')), '?')}卖"
    ra = g.get("retail_absorb_score")
    ra_txt = f"弱手{float(ra):.0f}" if ra is not None else "弱手—"
    # 批 3 后半:上方 +5% 筹码(C5 读数 · 只印不否决 · DEC-272 ⑨)+ 两签名三值(派发签名只作本票卖出 / 拥挤读数 · 不改机械段位 · DEC-314 A-2)
    oh = g.get("overhead_chip_pct_5")
    oh_txt = f"压5 {float(oh):.0f}%" if oh is not None else "压5 —"
    # 2026-11-12 · ⑦b 模型可能低估上方套牢(真实 − 模型 +10% ≥ 20pp)⇒ 这一格带真实数(全句在深页博弈行 · 只印不否决)
    from src.fetch.game_state_lines import overhead_real_short

    oh_txt += overhead_real_short(g)
    sig_txt = f"签 派{_gl_sig_text(g, 'distribute')}建{_gl_sig_text(g, 'accumulate')}"
    return f"{r.get('game_lag') or ''}{turn_txt} · {pv_txt} · {roles} · {ra_txt} · {oh_txt} · {sig_txt}"


def _fmt_chase(r: dict[str, Any]) -> str:
    """追高列压成一格:色 + 三个输入(pre5 / pre20 / 距点火位)· DEC-212 §1.4 · PLAN 3.7.

    🔴 **只印不落选**(DEC-210 E-4 原话(略))——
    本函数只产文本;把这一列当过滤条件用、或据它把仓位压成 0,都是违拍板。
    DEC-298 起追高 = 庭必答读数(答得出照常下 · 腿不降级),不是从名单里删掉(哲学 7)。

    三个数并排印而不是只印一个色:只印色的话,「为什么是红的」要庭自己猜,
    而三条判据(pre5>15 / pre20>30 / 已离开点火位)对应的处置并不相同。
    """
    lv = str(r.get("chase") or CHASE_UNKNOWN)

    def _p(key: str) -> str:
        v = r.get(key)
        return f"{v:+.0f}" if isinstance(v, (int, float)) else "—"

    d = r.get("dist_ignition_td")
    seat = r.get("price_vs_ignition_pct")
    # 🔴 点火来源必须印出来(总控 2026-09-03 裁):`direction_delta` 是**代理路**
    #   (方向图上记了新证据的那天,不是真催化落地)—— 与首板 / 放量突破混着读会读错。
    src = _IGNITION_SRC_TXT.get(str(r.get("ignition_source") or ""), "")
    seat_txt = (
        f"{seat:+.0f}%@点火{src}+{d}d" if isinstance(seat, (int, float)) and d is not None else "—"
    )
    return f"{lv} {_p('pre5_pct')}/{_p('pre20_pct')}/{seat_txt}"


def _fmt_chain_peer(ch: dict[str, Any]) -> str:
    """「链」格里**同链龙头 / 上游那一只**的读数(ISSUE-0831E ① · 2026-09-18)—— 主语必须印出来.

    旧印法 `上5连+38.7%` 有两处读歧义,08-31 庭的挑战 agent 两处都踩了:
    ① **主语**:读成「本票近 5 日 +38.7%」,而它是同链 leader/upstream 里连涨最长的**另一只**票
       (同一个数同时出现在 5 只票的格里);② **「5连」**在 A 股语境是「5 连板」,这里是**连涨 5 日**。
    ⇒ 印成 `·同链leader XXXXXX:连涨5日·5日N`:角色 + 代码 = 主语,「连涨N日」「5日±X%」= 量名。
    本票自己的 5 日涨幅**不在这里印**(已在「追高」列 pre5 · 同一行印两个口径不同的 5 日涨幅 = `#632` 同型)。

    缺位分开说(铁律 43.1):`同链无龙头/上游` = 本方向里没有别的 leader/upstream 成员(结构事实);
    `同链龙头/上游无K线` = 有成员但一只都没取到日线(取数缺位)。
    2026-09-18 前落库的旧行没有 `peer_code` / `peer_n` ⇒ 有读数印 `(未记码)`,无读数不印(不猜)。
    """
    ps, pr = ch.get("peer_streak_d"), ch.get("peer_ret5_pct")
    if ps is not None:
        who = (
            f"同链{ch.get('peer_role') or '龙头/上游'} {ch['peer_code']}"
            if ch.get("peer_code")
            else "同链龙头/上游(未记码)"
        )
        ret = f"{float(pr):+.1f}%" if isinstance(pr, (int, float)) else "—"
        return f"·{who}:连涨{int(ps)}日·5日{ret}"
    n = ch.get("peer_n")
    if n is None:
        return ""
    return "·同链无龙头/上游" if int(n) == 0 else "·同链龙头/上游无K线"


def _fmt_clues(clues: Any) -> str:
    """四类兑现依据线索 → 一个紧凑格(缺的类**不省略**,显 `—` · 缺位必须看得见)。

    🔴 只摆读数,不下结论 —— 「due+3」是事实,「所以填 T=3 走 earnings_window」是判断,归庭。
    """
    c = clues if isinstance(clues, dict) else {}
    parts: list[str] = []
    e = c.get("earnings") or {}
    if e.get("due_in_days") is not None:
        parts.append(f"业due+{e['due_in_days']}d")
    elif e.get("ann_days_ago") is not None:
        _p = e.get("pct_max")
        parts.append(f"业预{e['ann_days_ago']}d前" + (f"{_p:+.0f}%" if _p is not None else ""))
    else:
        parts.append("业—")
    ch = c.get("chain") or {}
    if ch.get("link_role"):
        parts.append(f"链{ch['link_role']}{_fmt_chain_peer(ch)}")
    else:
        parts.append("链—")
    # 🔴 「筹」= **筹码脚印**(DEC-212 §1.3 / E-3 · 2026-09-02 拍板)· 四件全是**非镜像量**:
    #    获利盘 / 筹码宽度((95−5)÷50 分位 · 2026-11-06 换 tushare 筹码)/ 股东户数趋势(两端日期 · 跨度)/ 缩量箱体(箱宽 + 20d额比)。
    #    ⚠️ 原来还有一格 `主20{净额}亿`(主力 20 日净额)—— **已删,别加回来**:
    #    它与当日涨跌 ρ=0.354、与次日 0.0085(同期镜像),而「建仓」是持仓结构问题;
    #    庭读到它就会填 `capital_accumulation`,而那个 basis 的退出纪律最宽松。
    #    资金流的事实面另有专列(seg2 资金段 + F0「资金角色·基因·资金z20d/全史」格)。
    #    🔴 只认 A4 新键(`chip_width_pct` / `holders_trend_pct`):2026-09-17 前落库的旧键是另一个口径
    #    (70% 区间 / 单步差),读回来当新键印 = 同一个名字两个量。
    chips = c.get("chips") or {}
    if chips:
        _bits = []
        if chips.get("winner_rate") is not None:
            _bits.append(f"获利{chips['winner_rate']:.0f}%")
        if chips.get("chip_width_pct") is not None:
            _bits.append(f"宽{chips['chip_width_pct']:.0f}%")
        # 户数**降**才是集中信号 ⇒ 带符号印,两端日期与跨度一起上卡(季报节奏 · 数据龄天然大)
        _ht = format_holders_trend(
            chips.get("holders_trend_pct"),
            _as_date(chips.get("holders_base_as_of")),
            _as_date(chips.get("holders_as_of")),
            chips.get("holders_span_days"),
        )
        if _ht:
            _bits.append(_ht)
        if chips.get("box_width_pct") is not None:
            _bits.append(f"箱{chips['box_width_pct']:.0f}%")
        if chips.get("amt_ratio_20v20") is not None:
            _bits.append(f"{LABEL_AMT_RATIO_20D}{chips['amt_ratio_20v20']:.2f}")
        parts.append("筹" + "/".join(_bits) if _bits else "筹—")
    else:
        parts.append("筹—")
    ig = c.get("ignition") or {}
    # 🔴 「第几天第几棒」优先取 `up_stat`(N/M = M 天 N 板),不取 `limit_times` ——
    #    现查:`limit_times` 在 `limit_status='Z'`(炸板)行上恒 NULL,覆盖 83/99;
    #    而 `up_stat` 覆盖 98/99 **且信息更全**(它就是「第几天第几棒」本身)。
    _boards = ig.get("boards") or ig.get("up_stat") or ig.get("limit_times")
    # 🔴 **跌停不是点火**:`limit_status='D'` 是风险事实(红旗门/价格段已在报),
    #    把它塞进「题材点火」这一格是**范畴错误** —— 卡面上它会和涨停板长得一样近,
    #    而两者对 `realize_basis` 的含义完全相反。本格只收 U(涨停)与 Z(炸板 = 点火未封住)。
    _st = str(ig.get("limit_status") or "")
    if _boards and _st != "D":
        _bits = [_LIMIT_STATUS_CN.get(_st, ""), f"{_boards}板"]
        _t = _hhmm(ig.get("first_limit_time"))
        if _t:
            _bits.append(f"封{_t}")
        # 🔴 「几天前封的」必须和「今天封的」长得不一样 —— 点火是**时点**属性;
        #    一个 12 天前的板贴在今天的卡面上读起来和今天的一模一样,那是**错信号不是弱信号**。
        _ago = ig.get("days_ago")
        if _ago is not None:
            _bits.append("今日" if _ago == 0 else f"{_ago}d前")
        parts.append("火" + "·".join(x for x in _bits if x))
    else:
        parts.append("火—")
    # DEC-287 L-4:催化事实(公告 / 快讯 / 研报 / 政策 / 龙虎榜 × 强中弱 · 未过期)· 只摆读数 · 不加权
    from src.fetch.catalyst_facts import fmt_cell

    parts.append(fmt_cell(c.get("catalyst")))
    return " ".join(parts)


def _fmt_standing(r: dict[str, Any]) -> str:
    """在途下注承诺(回填自 `decisions`)· 无在途 = `—`(**不是「没承诺过」,是当前没有在跑的**)。"""
    w, b, dl = r.get("realize_window_td"), r.get("realize_basis"), r.get("realize_deadline")
    if w is None and b is None:
        return "—"
    return f"T={w or '?'}/{b or '?'}" + (f"/到期{dl}" if dl else "")


_RESEARCH_SOURCES: tuple[str, ...] = ("主线直通", "user_self")

#: **点火池**的入围源(信号自己入围 · **不要求研究背书** · DEC-128 t1 不变)
#: ⚠️ **池 ≠ 轨**:池是**提名来源**,与兑现窗口正交 —— 研究池的票照样可以按 T=3 下注,
#:    点火池的票也可以按 T=60 下注。分池分的是「谁把它放上桌」,不是「它该持有多久」。
#
# 🔴 **DEC-212 §1.1 / DEC-210 E-1(2026-09-02)· `资金z证据` 已从本表删除**
#    (删除疫苗 · DEC-183 式 —— 前一次同型是 `档案提名`:它在这张表里躺到 2026-08-29
#     才被查出来 `_tag` 早已不产它。这次两处**同一个 commit 一起改**。)
#    资金 z 不再是入围源,它降成**事实**印在「资金角色」那一格
#    (`_campaign_gene_txt(fund_z=…)`)。⚠️ 别把这行加回来:
#    翻案门:要恢复须拿反证推翻审计 L11 F-03 实测(EOD 主力净流入与当日 ρ=0.354、与次日 ρ=0.0085 · 117k 标的日
#    = 同期镜像,不得当方向依据)。
_IGNITION_SOURCES: tuple[str, ...] = (
    "点火席",
    "涨停结构",
    "LHB聚焦",
    "建仓签名",  # 前缀匹配(标签形如 `建仓签名✔` · DEC-263 起 · 原「足迹NN」分数线随池内停写退役)
)


def _in_pool(row: dict[str, Any], pool_sources: tuple[str, ...]) -> bool:
    """该行是否属于某个池 · 前缀匹配(`足迹NN` 这类带数字后缀的标签)."""
    return any(s.startswith(p) for s in (row.get("sources") or []) for p in pool_sources)


def _research_supply_line(rows: list[dict[str, Any]]) -> str:
    """「研究池今晚供给 N 只」(PLAN §2 改B · 治「表看起来是满的」)。

    🔴 判据 = **有产业研究背书**(主线直通 / user_self)且**非持仓**且红旗清洁。
    表里 279 行看着很满,而其中真正由研究定池、今天可下注的可能只有个位数 ——
    这一行就是把那个数**单独印出来**,不许它被行数淹没。
    """
    supply = [
        r
        for r in rows
        if r.get("rf_ok") and not r.get("is_holding") and _in_pool(r, _RESEARCH_SOURCES)
    ]
    with_rr = [r for r in supply if r.get("rr") is not None]
    total_ok = sum(1 for r in rows if r.get("rf_ok") and not r.get("is_holding"))
    if not supply:
        return (
            "📚 **研究池今晚供给 0 只**(红旗清洁 ∧ 非持仓 ∧ 有研究背书[主线直通/user_self])"
            f" · 全表红旗清洁非持仓 {total_ok} 只全部是**信号自己找上来的**。"
            "⚠️ **这不是「今天没机会」,是「研究管线今天没往里送票」** —— "
            "连续多日为 0 ⇒ 该查主线研判场与 key_stocks 维护,而不是放宽信号阈值。"
        )
    return (
        f"📚 **研究池今晚供给 {len(supply)} 只**(红旗清洁 ∧ 非持仓 ∧ 有研究背书)· "
        f"其中 **{len(with_rr)} 只算得出 RR**(有目标价)· 全表红旗清洁非持仓 {total_ok} 只 ⇒ "
        f"研究背书占比 **{len(supply) / total_ok:.0%}**。"
        if total_ok
        else f"📚 **研究池今晚供给 {len(supply)} 只**"
    )


def _two_pool_lines(rows: list[dict[str, Any]]) -> list[str]:
    """F0 **分两池** + 反馈回路(DEC-203 第 2 步 · PLAN §2 改B)。

    ## 两池的区别是**入围权归谁**,不是排版

    | 池 | 谁把它放上桌 | 信号的角色 |
    |---|---|---|
    | **研究池** | 产业研究(主线 `key_stocks` / owner 自选) | 🔴 **只做池内排序 + 资料列 —— 不能提名进来,也不能踢出去** |
    | **点火池** | 信号自己(点火席 / 涨停结构 / LHB / 足迹 · **DEC-212 §1.1 起不含资金 z**) | 入围权本身(**不要求研究背书** · DEC-128 t1 不变) |

    ## 反馈回路:**点火池有、研究池没有**的票 = 研究线索

    信号先看见了、而产业研究还没覆盖到的票,正是「研究该往哪看」的最强提示。
    ⇒ 这些票归当晚研判场按「方向内点火榜」反向核方向(DEC-218 D6);本行只**报数并点名**,
    不在渲染层做动作(渲染层产判断 = 越权)。

    ⚠️ **池 ≠ 轨**:池与兑现窗口正交 —— 研究池的票照样可以按 T=3 下注。
    """
    live = [r for r in rows if r.get("rf_ok") and not r.get("is_holding")]
    research = {str(r["code"]) for r in live if _in_pool(r, _RESEARCH_SOURCES)}
    ignition = {str(r["code"]) for r in live if _in_pool(r, _IGNITION_SOURCES)}
    both = research & ignition
    # 🔴 线索要分两档:**已经有立项路径的**(队列里已有单 / 已有 L2 判断)不是新线索。
    #    不分的后果是具体的:2026-08-28 真数据下「研究线索」= **205 只** ——
    #    一张卡上点 205 个代码,人不会去看,而其中绝大多数早已由口① 的候选池腿在排队。
    #    ⇒ 报**两个数**:总缺口(说明研究覆盖面)+ 无路径的(今天真需要动作的)。
    lead_all = sorted(ignition - research)
    lead_new = list(lead_all)  # DEC-218 6-C:L2 立项路径随档案家族退役 ⇒ 线索不再分「已在路径上」
    out = [
        f"🪣 **F0 两池** · 研究池 **{len(research)}** 只(入围权=产业研究)· "
        f"点火池 **{len(ignition)}** 只(入围权=信号自己)· 两池都在 **{len(both)}** 只 · "
        f"全表红旗清洁非持仓 {len(live)} 只"
    ]
    if not lead_all:
        out.append(
            "🔎 **研究线索 0 只** —— 点火池的票研究池全都覆盖到了(或今天点火池本身为空,看上一行)。"
        )
        return out
    # no silent caps:点名前 12 只,但**两个总数都照报**(截断了要看得见)
    shown = "、".join(lead_new[:12]) + ("…" if len(lead_new) > 12 else "")
    out.append(
        f"🔎 **研究线索 {len(lead_all)} 只**(点火池有 · 研究池没有)= 信号先看见、研究还没覆盖 ⇒ "
        f"归当晚研判场按方向内点火榜核(DEC-218 D6 · 档案立项口已退役)"
        + (f":{shown}" if lead_new else "(今天没有)")
    )
    if len(lead_all) > 0 and len(lead_all) >= max(1, len(live)) * 0.5:
        out.append(
            f"⚠️ 线索占比 **{len(lead_all) / len(live):.0%}** —— 信号看见的票里过半研究没覆盖。"
            "这是**研究覆盖面**的读数,不是今晚要做的事;连续多日高位 ⇒ 该查主线维护与候选池进出。"
        )
    return out


#: 🔴 DEC-214 C-1(2026-09-03 · PLAN 5.6)· **研究层观察腿**的读口。
#:
#: 判据 = `trigger_ledger` 里 **armed 的 advisory `above` 买腿,且 action 带点火标记**
#: —— 那正是 `active_directions.ignition_watch_legs` 产、庭武装上去的那一批。
#: ⚠️ **不认 executable**:executable 是下注层的腿(第三条武装路径 · DEC-211 A-1 禁),
#:    而埋伏席问的是「哪条**研究层论点**在等点火」。
_SQL_IGNITION_WATCH_CODES = """
SELECT DISTINCT code
FROM trigger_ledger
WHERE status = 'armed' AND tier = 'advisory'
  AND trigger_type = 'above' AND arm_side = 'buy'
  AND action_on_fire LIKE %(marker)s
"""


def read_ignition_watch_codes(conn: Any) -> set[str]:
    """挂着 advisory 观察腿(等点火)的票 · 读失败返空集(读侧降级不冒泡 · 但留痕)。"""
    from src.db.active_directions import IGNITION_WATCH_ACTION

    marker = IGNITION_WATCH_ACTION.split(" · ")[0] + "%"
    try:
        rows = conn.execute(_SQL_IGNITION_WATCH_CODES, {"marker": marker}).fetchall()
        return {str(r[0] if not isinstance(r, dict) else r["code"]) for r in rows}
    except Exception as e:  # noqa: BLE001
        logger.error(
            f"evidence_pack_render · 观察腿读取失败(埋伏席退回空置文案)· "
            f"{type(e).__name__}: {e!s:.150}"
        )
        return set()


def _ambush_seat_line(
    rows: list[dict[str, Any]], trade_date: Any = None, watch_codes: set[str] | None = None
) -> str:
    """埋伏席位(每晚 4 个深研名额里固定留 1 个给**长窗口**候选)· 机械挑 + 空置如实回报.

    ⚠️ 批4-1 钦定(2026-08-10 ·用户当场拍板(略))· 重大变更需当场拍板

    ## 它为什么存在(真核数字,不是推演)
    旧全局排序把 core(算不出 EV)结构性甩到末尾 —— 2026-08-07 真跑:F0 60 只里
    swing 17 / core **1** / 无轨 42,那唯一一只 core 排 **第 39 名**,
    而第 12 名的 swing 票 EV = **−0.95(负的)** 仍在它前面。
    core 轨 = 北极星那条(核心埋伏 / 找十倍股)⇒ 永远轮不上深研 = **北极星没有每日执行面**。
    ⇒ 席位是**名额分配**规则,与排序是两件事:就算长档在带内排得好好的,
    深研名额仍可能被中/短档的数量优势吃光。

    ## 🔴 判据换过两次,第二次是 DEC-214 C-1(2026-09-03)

    | 代 | 判据 | 为什么废 |
    |---|---|---|
    | DEC-184 前 | `track == "core"`(档案说它是 core) | 依赖 `track_affinity` ⇒ 档案归零当晚候选面变空集 |
    | DEC-203 | `t_max_state == "unbounded"` 或 `t_max_td > 40` | 🔴 **DEC-214 C-1 之后两个析取项恒假** |
    | **现行** | **该票挂着等点火的 advisory 观察腿** | 见下 |

    第二代废掉的方式很值得记:下注层封顶 10 之后 `unbounded` 不再产出、`t_max_td` 最大 10
    ⇒ 判据**恒不命中,埋伏席永久空置** —— 而它**不报错、不变红,只是每天少印一行**
    (铁律 43「能跑 ≠ 在起作用」)。

    ## 现行判据为什么是「有没有观察腿」

    C-1 有两半:下注 = 兑现窗 ≤10 的论点(前半 · 默认先验 · DEC-289 P6)· **三年十倍照研究、进方向图、武装点火触发器**(后半)。
    DEC-214 §1.5 的验收原文:「方向图每条 T>10 论点有 advisory 观察腿 ——
    **没有它研究层就真的没有下注通道**」。⇒ **埋伏席正是那后半边在卡面上的位置**:
    它问的不再是「几何撑得起多长」(那个问题在 T≤10 的世界里没有意义),
    而是「**哪条研究层论点正在等点火**」。
    ⚠️ 它同样**不依赖任何研究资产是否存在**(腿在 `trigger_ledger` 里,是机器可读的事实),
    所以第一代那个「档案归零就清零」的病不会回来。

    ## 席位**排除持仓票**(2026-08-10 首跑当场暴露:第一版选中 core 轨**持仓** XXXXXX)
    持仓已由段1 持仓法庭逐只全覆盖,加仓议案走轻裁通道(不占名额)
    ⇒ 席位给持仓票 = 白留一席 + 与段1 重复劳动。本席用途是给**新埋伏机会**一次被挖透的机会。
    """
    _watch = watch_codes or set()
    longs = [r for r in rows if not r.get("is_holding") and str(r.get("code")) in _watch]
    n_long = sum(1 for r in rows if str(r.get("code")) in _watch)
    if not longs:
        _held = sum(1 for r in rows if r.get("is_holding") and str(r.get("code")) in _watch)
        return (
            "🪑 **埋伏席位:今日空置**(F0 内无「挂着等点火观察腿」的**非持仓**候选)⇒ "
            "该席位**回流给中/短档**,深研名额由研判场/庭按方向内强势度补足(DEC-218 D7:不按 RR 序)。"
            f"⚠️ 空置的成因分两种,今日:**{_held} 只有观察腿但已是持仓**"
            "(段1 持仓法庭已逐只覆盖 ⇒ 不占本席)· "
            f"**{len(rows) - n_long} 只没有观察腿**。"
            "🔴 后者连续多日 = **研究层没有下注通道**(DEC-214 §1.5:方向图每条 T>10 论点"
            "都该有一条 advisory 观察腿)⇒ 该查方向图的四价与武装链,**而不是加名额**:"
            "没有观察腿的时候,「三年十倍照研究」这半句在卡面上是看不见的。"
        )

    # 红旗清洁优先,其余日期盐轮转(🔴 DEC-218 D7:RR 不再是排序键 —— 原「中档 RR 高者优先」删;
    #    席位在多只候选之间怎么选归研判场/庭,机器只保证尾段轮得到)
    longs.sort(
        key=lambda r: (
            not r.get("rf_ok"),
            hashlib.md5(  # noqa: S324
                (str(r["code"]) + str(trade_date or "")).encode("utf-8")
            ).hexdigest(),
        )
    )
    top = longs[0]
    others = "".join(f" · 备选 {r['code']}({r['gate']})" for r in longs[1:3])
    # 🔴 DEC-184 · 席位票若**现价已高于档案自己的合理中枢**,必须当场说破,并把它变成
    #    一个具体的研究问题 —— 否则等于让人去「深研」一只自家估值说贵了的票,还不说为什么。
    _rb_top = str(top.get("rr_basis") or "")
    if _rb_top == "target_reached":
        stance = " · ⚠️ **现价已越方向地图目标价 ⇒ 几何口径给不出正 RR(结论不是缺数据)**"
    elif _rb_top == "none":
        stance = " · ⚠️ **无研究目标价(方向地图缺)⇒ 归研判场补四价,不是先判买卖**"
    else:
        stance = ""
    _above = sum(1 for r in rows if str(r.get("rr_basis")) == "target_reached")
    tail = f" · 📊 全表 **{_above} 只目标价已越过**" if _above else ""
    return (
        f"🪑 **埋伏席位(批4-1 · 4 个深研名额固定留 1)= {top['code']} {top['name']}**"
        f"(档案门 {top['gate']} · "
        f"候选 {n_long} 只(分母 = 挂着观察腿的票 · DEC-218 D7 无 RR 名次)· 中档(T6-10)RR "
        f"{((top.get('bands') or {}).get('mid') or {}).get('rr') or '—'}"
        f"[目标源 {top.get('rr_basis')}]){stance}{others}{tail}。"
        f"另 3 个名额归中/短档(顺序归研判场/庭 · DEC-218 D7 不按 RR)"
    )


# ⚠️ 批3 B3-7 钦定(2026-08-09 ·用户拍板)· 重大变更需当场拍板
# 发现面放开的**唯一刹车**。规矩(§3.2 判读线,先写死免得事后各说各话):
#   · 转化率**连续 5 个交易日 <20%** = 放开过头 ⇒ 回退阈值或抬产能,**二选一,不许两边都不做**
#   · 闸门18 四条件不合格率掉下去 = 产能跟上了;涨上去 = 只是看见更多但进不去
# 🔴 度量印在**机器产物**里,不是写进规则文本 ⇒ 机器算比 LLM 记可靠(铁律 36.1)且段2 必然看到
#    ——「加了体检 ≠ 问题治好了,必须当场指认读方」(DEC-173 §16)。
_SQL_METRICS = """
SELECT
  -- ⭐ 2026-08-29(#268)· 从已退役的 `coverage_universe` 切到 v6 口径。
  -- 与 `dossier_jobs.fetch_scan_scope` / `chip_persona` / `intraday_bars_backfill` 同源。
  -- 实测切换零损失:旧 50 只全在新口径的 260 只里(旧表本是 key_stocks 的同步子集)。
  (SELECT count(DISTINCT ks->>'code') FROM active_directions, jsonb_array_elements(key_stocks) ks
    WHERE status = 'active' AND COALESCE(ks->>'code','') <> '')          AS universe_n,
  (SELECT count(*) FROM candidate_pool WHERE removed_at IS NULL)      AS pool_n
"""


def _discovery_metric_lines(conn: Any, rows: list[dict[str, Any]]) -> list[str]:
    """发现面放开的度量三行(转化率 / 覆盖面 / 产能)· 取数失败降级一行不阻断证据包"""
    try:
        m = dict(conn.execute(_SQL_METRICS).fetchone() or {})
        from src.fetch.chip_persona import UNIVERSE_TARGET, select_persona_universe

        # 🔴 2026-08-09 批4 收尾 · **不要把 getattr 简化回 `select_persona_universe(conn)`**
        # 本函数的 `conn` 形参**真身是 Cursor**(render_pack_file 传 `cur`,build_shortlist 原样转手),
        # 而 select_persona_universe 契约要 Connection,内部用 `with conn.execute(sql) as cur:` ——
        # psycopg3 里 **`Cursor.execute()` 返回 self**(Connection.execute() 才新建 cursor)⇒
        # 那个 with 退出时关掉的是**调用方的 cursor**,后续 _regime_lines / _position_risk_lines /
        # _SQL_PACKS 全部 `InterfaceError: the cursor is closed`,整份证据包文件产不出来。
        # 真库验证(2026-08-09 23:34):传 cursor → 抛 + cur.closed=True;传 Connection → 正常返 200 只。
        # getattr 两端都对:Cursor → 取 .connection;Connection → 取自己。
        # ⚠️ 病根是 B3-7(061ea902 21:42)引入本行,而最后一次真渲染在 20:38 ⇒ **落地后从没真跑过一次**。
        # 单测当时全绿是因为 mock 了 conn(铁律26 mock 形态同构 · 铁律38 改口径必须真表跑出非零)。
        universe_n = len(select_persona_universe(getattr(conn, "connection", conn)))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"evidence_pack_render · 度量行降级 · {type(e).__name__}: {e!s:.100}")
        return ["⚠️ 发现面度量取数失败(不阻断证据包;§3.2 三个数今日缺)"]
    # 🔴 DEC-184 · 分母必须按**去重代码**数,不是按行数 —— 一票多轨后 rows > codes,
    # 照旧写法这条被监控的转化率会**无声变义**(同一只票的两条轨行会被数两遍)。
    # 「连续 5 日 <20% 就回退」的判读线依赖这个分母,口径一漂判读线就废了(铁律 38②)。
    _codes = {str(r["code"]) for r in rows}
    _ok_codes = {str(r["code"]) for r in rows if r.get("rf_ok")}
    n, ok = len(_codes), len(_ok_codes)
    rate = f"{ok * 100 / n:.0f}%" if n else "—"
    entry_n = int(m.get("pool_n") or 0) + int(m.get("universe_n") or 0)
    return [
        f"📊 **F0→红旗清洁率 {ok}/{n} = {rate}**(v6-C:过门=红旗 hard 全 pass · 非档案门)· "
        "🔴 连续 5 个交易日 <20% = 排雷面覆盖或 F0 入口质量问题 ⇒ 查 redflag_daily_job 与提名源",
        f"📊 覆盖面:证据包宇宙 **{universe_n}**/target {UNIVERSE_TARGET} · 入口 ~{entry_n}"
        f"(池 {m.get('pool_n')} + universe {m.get('universe_n')})· 截断数见 chip_persona 日志",
    ]


# ⚠️ DEC-172(2026-08-04)· ISSUE-08 治本 · 重大变更需用户当场拍板
# spec 段3 写「读证据包方向信号页 + 方向库」,但证据包只有三段(F0 名单 / 个股渲染包 /
# 其余票索引)—— **方向信号页从来没有过**。2026-08-03 现场改去调 query_active_directions,
# 单次返回逾 4 万字符(7 条方向全文),是当晚断流的最大单笔上下文贡献。
# 治法:证据包生成侧机械产一页方向摘要(4 万 → 约 2 千),要全文才走 direction_keys 精准取。
# 🔴 DEC-204(2026-08-30)· v6 五列进方向页 —— 它们此前**结构上到不了裁决庭**
#
# `mainline_review` spec 要求逐链维护这 6 列(当时 `daily_council` spec 把 `dominant_force` 写成改变腿型的输入;
# 现行腿型跟一致看多形态走 · DEC-300 B-1 · `dominant_force` 只是描述标签);而本 SELECT 与 `active_directions._SELECT_COLS`
# 两处**都不含它们** ⇒ 庭读到的方向页从来就没有这几格。实测填充 0/12。
# 病根不是「LLM 忘写」,是**没有读端就没有可维护的对象**(写了第二晚自己也读不回)。
# ⚠️ `position_budget_pct` 不在此列:它随 DEC-204 撤销(方向级集中度改走
#    `_direction_exposure_lines` 显形,与 basis/行业两行同族 —— 不设 cap)。
_SQL_DIRECTIONS = """
SELECT direction_key, direction_name, weight, thesis, consensus_gap, time_stop_date,
       key_stocks, valuation_anchor, provisional_deltas, updated_at,
       lifecycle_stage, dominant_force, campaign_type, capital_evidence, kill_conditions,
       tier, retire_review_due, parallel_sectors, capital_sponsor,
       line_relations, relations_as_of, lifecycle_as_of
FROM active_directions WHERE status = 'active'
ORDER BY CASE tier WHEN 'main' THEN 0 WHEN 'watch' THEN 1 ELSE 2 END,
         weight DESC NULLS LAST, updated_at DESC
"""

#: 方向页雷达列:parallel_sectors[].concept_code → ths 名 → sector_state_daily 行(DEC-218 D10)
_SQL_CONCEPT_NAMES = "SELECT ts_code, name FROM ths_concept_index WHERE ts_code = ANY(%(codes)s)"
#: `#518`:雷达名 → 它在雷达表里**任何一天**出现过的最近日期(分清「雷达不覆盖」与「今天没行」)
_SQL_RADAR_SEEN = """
SELECT sector_name, max(trade_date) AS d FROM sector_state_daily
WHERE sector_name = ANY(%(names)s) AND data_time_point = 'eod'
GROUP BY sector_name
"""

#: `pending_work #411`(2026-09-05 登记 · 2026-09-11 条件命中:`precious_metals_chain` 已是 `main` 且
#: kill#⑤ / 周期读数都引沪金 AU0 持仓量)· 方向页「上游期货读数」列。
#: 账户边界 = 全现金、无期货通道 ⇒ **期货只作上游读数,不产指令**;这一列只印数,不进任何闸。
#: 🔴 映射是研究层的判断,不是机器猜的:要给一条方向加期货读数,往这张表加一行 ——
#:    `(主连 symbol · 按 futures_daily_archive 原样大小写 | None, 基差 variety · 按 futures_basis_daily | None)`。
#:    尿素主连不在日线镜像(`futures_daily_archive`),所以氮肥只印基差。
_DIRECTION_FUTURES: dict[str, list[tuple[str | None, str | None]]] = {
    "precious_metals_chain": [("au0", "AU"), ("ag0", "AG")],
    "nitrogen_fert_export_reset": [(None, "UR")],
}
_SQL_FUT_DAILY = """
SELECT trade_date, close, open_interest FROM futures_daily_archive
WHERE symbol = %(s)s AND trade_date <= %(d)s ORDER BY trade_date DESC LIMIT 21
"""
_SQL_FUT_BASIS = """
SELECT snapshot_date, basis_rate FROM futures_basis_daily
WHERE variety = %(v)s AND snapshot_date <= %(d)s ORDER BY snapshot_date DESC LIMIT 60
"""


def _pct(a: Any, b: Any) -> str:
    try:
        fa, fb = float(a), float(b)
    except (TypeError, ValueError):
        return "—"
    if fb == 0:
        return "—"
    return f"{(fa / fb - 1) * 100:+.1f}%"


def _format_upstream_futures(
    symbol: str | None,
    variety: str | None,
    daily: Sequence[dict[str, Any]],
    basis: Sequence[dict[str, Any]],
) -> str:
    """一条主连的读数文本(纯函数 · `#411`)—— 收盘 5d/20d · 持仓 5d 与距 21 日峰 · 基差率与 60d 分位.

    缺件分开说(43.1):`日线镜像无行` ≠ `基差表无行` ≠ 「今天没变化」。
    """
    parts: list[str] = []
    if symbol:
        if not daily:
            parts.append(f"{symbol} 日线镜像无行")
        else:
            d0 = daily[0]
            c0 = d0.get("close")
            oi0 = d0.get("open_interest")
            c5 = daily[5].get("close") if len(daily) > 5 else None
            c20 = daily[20].get("close") if len(daily) > 20 else None
            oi5 = daily[5].get("open_interest") if len(daily) > 5 else None
            _ois = [float(_v) for _v in (x.get("open_interest") for x in daily) if _v is not None]
            oi_peak = max(_ois) if _ois else None
            try:
                _c0 = f"{float(c0):,.2f}" if c0 is not None else "—"
            except (TypeError, ValueError):
                _c0 = "—"
            try:
                _oi0 = f"{int(float(oi0)):,}" if oi0 is not None else "—"
            except (TypeError, ValueError):
                _oi0 = "—"
            parts.append(
                f"{symbol} 收 {_c0}(5d {_pct(c0, c5)} · 20d {_pct(c0, c20)})· "
                f"持仓 {_oi0}(5d {_pct(oi0, oi5)} · 距 21d 峰 {_pct(oi0, oi_peak)})"
                f"@{str(d0.get('trade_date'))[5:]}"
            )
    if variety:
        if not basis:
            parts.append(f"{variety} 基差表无行")
        else:
            b0 = basis[0]
            try:
                _br_raw = b0.get("basis_rate")
                if _br_raw is None:
                    raise ValueError("basis_rate None")
                br = float(_br_raw)
                vals = [float(_v) for _v in (x.get("basis_rate") for x in basis) if _v is not None]
                pct = sum(1 for v in vals if v <= br) * 100 // max(len(vals), 1)
                parts.append(
                    f"{variety} 基差率 {br * 100:+.2f}%({len(vals)}d 分位 {pct}%)"
                    f"@{str(b0.get('snapshot_date'))[5:]}"
                )
            except (TypeError, ValueError):
                parts.append(f"{variety} 基差率读不出")
    return " · ".join(parts) if parts else "—"


def _upstream_futures_cells(trade_date: date_type) -> dict[str, str]:
    """方向 → 上游期货读数文本(`_DIRECTION_FUTURES` 里没有的方向不印)· 取数失败只丢这一列."""
    out: dict[str, str] = {}
    if not _DIRECTION_FUTURES:
        return out
    try:
        with db_session() as conn, conn.cursor() as cur:
            for dk, pairs in _DIRECTION_FUTURES.items():
                cells: list[str] = []
                for sym, var in pairs:
                    daily = (
                        [
                            dict(r)
                            for r in cur.execute(
                                _SQL_FUT_DAILY, {"s": sym, "d": trade_date}
                            ).fetchall()
                        ]
                        if sym
                        else []
                    )
                    basis = (
                        [
                            dict(r)
                            for r in cur.execute(
                                _SQL_FUT_BASIS, {"v": var, "d": trade_date}
                            ).fetchall()
                        ]
                        if var
                        else []
                    )
                    cells.append(_format_upstream_futures(sym, var, daily, basis))
                out[dk] = "<br>".join(cells)
    except Exception as e:  # noqa: BLE001 · 只丢这一列
        logger.warning(
            f"evidence_pack_render · 方向页上游期货列失败 · {type(e).__name__}: {e!s:.120}"
        )
    return out


def _upstream_spot_cells(trade_date: date_type) -> dict[str, str]:
    """方向 → 现货价读数文本(`#949` · `DIRECTION_SPOT` 里没有的方向不印)· 取数失败只丢现货这一半."""
    from src.fetch.ifind_chem_price_edb import spot_cells

    try:
        with db_session() as conn, conn.cursor() as cur:
            return spot_cells(cur, trade_date)
    except Exception as e:  # noqa: BLE001 · 只丢现货这一半
        logger.warning(
            f"evidence_pack_render · 方向页现货价格失败 · {type(e).__name__}: {e!s:.120}"
        )
        return {}


def _radar_cell_text(
    ps: dict[str, Any],
    concept_names: dict[str, str],
    radar: dict[str, dict[str, Any]],
    radar_seen: dict[str, Any],
) -> str:
    """方向页雷达列的一格(`#518` · 纯函数)—— 没有读数的四种原因分开说,不再一律印「未映射」.

    🔴 病(2026-09-10):`nitrogen_fert_export_reset` 的主环映射了 `884026.TI 氮肥`,当时雷达资金流源只到
    同花顺二级行业与概念,这一格印「未映射」,读的人去核映射,真相是**雷达覆盖面够不着**。
    DEC-230 D2(2026-09-17)起资金流按 iFinD 成分求和,二级(881)与三级(884)行业、全部现行概念都有雷达行;
    仍保留「雷达不覆盖」分支给 iFinD 独有概念板块(`001042_*` 无指数、不进雷达)。
    """
    from src.fetch.sector_state import radar_cell

    cc = str(ps.get("concept_code") or "")
    if not cc:
        return "无映射"
    nm = concept_names.get(cc)
    if nm is None:
        return f"码未入库({cc})"
    row = radar.get(nm)
    if row:
        return radar_cell(row)
    seen = radar_seen.get(nm)
    if seen is None:
        return f"雷达不覆盖({cc} {nm})"
    return f"雷达今日无行(最近 {str(seen)[5:10]})"


#: DEC-204 · 逐链维护的五格 → 人读标签(缺一格就在方向页上点名,不静默)
_V6_CHAIN_FIELDS: tuple[tuple[str, str], ...] = (
    ("lifecycle_stage", "研究生命周期"),
    ("dominant_force", "主导"),
    ("campaign_type", "playbook"),
    ("capital_evidence", "资金证据"),
    ("kill_conditions", "方向kill"),
)


def _render_orphan_watch(trade_date: date_type) -> list[str]:
    """孤儿观察面(ISSUE-0817A · 2026-08-16)· `revisit_watch` / `missed_opportunity_watch`.

    ## 为什么这一页存在

    两个本地 0-LLM job 每天照常写(近 14 天各 10 行),而它们的读方写在
    `evening_recommendation` §d/§e —— **那个宿主 v4 已 `enabled=false`** ⇒ 规则永不执行。
    「代码层的能活,spec 层挂宿主的会丢」(铁律 31 v4 自己写下的规律)又应验一次,
    与 DEC-169 #8 下注单仪表盘静默消失 17 天同型。

    ## 为什么落这里而不是把那两段规则搬进 `daily_council` spec

    能放进机械层的优先放机械层(铁律 36.1:机器算比 LLM 记可靠)。证据包是裁决庭的**唯一读物** ⇒
    摆在这里一定被看见。

    🔴 **只摆事实不给指令**:两个 job 自己产的 `instruction` 原样带出,
    由裁决庭按既有处置纪律走 —— 机械层不发明新的裁决口径。
    """
    lines = ["## 观察面(读方随退役宿主失效 · ISSUE-0817A · **摆事实不给指令**)"]
    try:
        with db_session() as conn, conn.cursor() as cur:
            rows = [
                dict(r)
                for r in cur.execute(
                    "SELECT DISTINCT ON (task_id) task_id, date, stock_codes, analysis_layer "
                    "FROM intraday_analysis "
                    "WHERE task_id IN ('revisit_watch','missed_opportunity_watch') "
                    # 🔴 2026-10-09(长假普查):7 → 15 自然日(假日夜包按建包日回看,国庆隔 9 天以上即空 · 仍取最新一份)
                    "  AND date >= %s::date - 15 "
                    "ORDER BY task_id, date DESC, created_at DESC",
                    (trade_date,),
                ).fetchall()
            ]
    except Exception as e:  # noqa: BLE001 · 本页失败不阻断证据包主体
        logger.warning(f"evidence_pack_render · 观察面失败 · {type(e).__name__}: {e}")
        return [*lines, "(观察面读取失败 · 不阻断主体)"]
    if not rows:
        return [*lines, "(近 7 天两个观察面均无产出)"]
    for r in rows:
        det = r.get("analysis_layer") or {}
        codes = r.get("stock_codes") or []
        head = (
            f"- **{r['task_id']}** @{r['date']} · {len(codes)} 只:{'、'.join(map(str, codes[:8]))}"
        )
        lines.append(head)
        instr = str(det.get("instruction") or "").strip()
        if instr:
            lines.append(f"  · 产出方自带口径:{instr[:180]}")
        # 计数类字段原样列(HIGH/MED/LOW 等)· 不重新解释
        counts = {k: v for k, v in det.items() if k.endswith("_count") or k in ("listed",)}
        if counts:
            lines.append("  · " + " ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    return lines


def _render_kill_precheck(trade_date: date_type) -> list[str]:
    """20:10 机械预核逐条(`mechanical_precheck_daily` scope='kill_evening')· DEC-217 同批接线.

    ## 为什么这一页存在

    `daily_council/SKILL.md` §S2 **硬性要求**「先读 20:10 机械预核」,而在此之前:
    证据包全文零命中 · 无对应 MCP 读口 ⇒ **庭只能走降级条款做全量自查并标 `DEP_MISSING`**。
    这已被庭**连续记录 2 次**(`pending_work#345` 自述:council spec 第 419 行写着
    2026-08-30 那晚同一条发现丢失,两本台账双双 0 命中)。
    🔑 **表一直在产**(现查 21~24 行/交易日,末 09-02)—— 坏的不是生产者,是**通道**。

    ## 为什么落这里而不是新建 MCP 读口

    与 `_render_orphan_watch` 同一条理由(铁律 36.1):新建 MCP 工具要占规则文本预算、
    要改 spec、且**必须等 Cowork 重启才生效**;而证据包是裁决庭的唯一读物,
    摆在这里一定被看见,**零预算、零重启**。

    🔴 **只摆读数不给结论**:`verdict` 与 `detail` 原样带出。
    「clear 了就可以不管」是**判断**,归庭 —— 机械层不发明新的裁决口径。
    """
    lines = ["## 20:10 机械预核(kill_evening · 逐条 · **摆读数不给结论** · spec §S2 的读口)"]
    try:
        with db_session() as conn, conn.cursor() as cur:
            rows = [
                dict(r)
                for r in cur.execute(
                    "SELECT code, check_kind, item_key, verdict, detail "
                    "FROM mechanical_precheck_daily "
                    "WHERE scope='kill_evening' AND trade_date=%s "
                    "ORDER BY code, item_key",
                    (trade_date,),
                ).fetchall()
            ]
    except Exception as e:  # noqa: BLE001 · 本页失败不阻断证据包主体
        logger.warning(f"evidence_pack_render · 预核页失败 · {type(e).__name__}: {e}")
        return [*lines, "(预核页读取失败 · 不阻断主体 · **这不等于「预核没跑」**)"]
    if not rows:
        # 🔴 空与「读不到」必须分开说 —— 两者在终端上长得一样(铁律 47.2 第 3 条)
        return [
            *lines,
            f"(@{trade_date} 无 kill_evening 预核行 —— 20:10 那班**没跑或零命中**,"
            "庭按 spec §S2 降级条款走全量自查并标 `DEP_MISSING`)",
        ]
    by_verdict: dict[str, int] = {}
    for r in rows:
        by_verdict[str(r["verdict"])] = by_verdict.get(str(r["verdict"]), 0) + 1
    lines.append(
        f"- 合计 **{len(rows)}** 条 / {len({r['code'] for r in rows})} 只 · "
        + " · ".join(f"{k}={v}" for k, v in sorted(by_verdict.items()))
    )
    # ⭐ ISSUE-0823C2(2026-09-18)· 价格型条款的阈值若由动态量冻出(筹码成本 / WAC / 均线 …)⇒ 逐条标 + 页尾汇总
    #   (只印读数:verdict 原样不动,机器不替庭重算阈值;比值表达的求值口改动见施工报告)
    from src.analytics.kill_dynamic_refs import (
        PRICE_CHECK_KIND,
        RATIO_CHECK_KIND,
        frozen_dynamic_ref,
        frozen_ref_note,
        frozen_ref_summary,
    )

    n_price = n_frozen = n_ratio = 0
    for r in rows:
        det = r.get("detail") or {}
        why = str(det.get("why") or det.get("metric") or "")[:90] if isinstance(det, dict) else ""
        frozen = ""
        if str(r.get("check_kind")) == PRICE_CHECK_KIND:
            n_price += 1
            term = frozen_dynamic_ref(r.get("check_kind"), det if isinstance(det, dict) else None)
            if term:
                n_frozen += 1
                frozen = f" · {frozen_ref_note(term, det.get('threshold'))}"
        elif str(r.get("check_kind")) == RATIO_CHECK_KIND:
            # ISSUE-0823C2 · 比值条款:把「比值怎么算出来的」印全(分母值 + 分母日期 = 它不漂的证据)
            n_ratio += 1
            if isinstance(det, dict) and det.get("note"):
                frozen = f" · {det['note']}"
        lines.append(
            f"- `{r['item_key']}` **{r['code']}** · {r['check_kind']} · "
            f"**{r['verdict']}**" + (f" · {why}" if why else "") + frozen
        )
    lines.append(frozen_ref_summary(n_price, n_frozen, n_ratio))
    return lines


def _render_sellside_abandon(trade_date: date_type) -> list[str]:
    """DEC-263 E2 ② · 持仓「卖方弃守」读数(`mechanical_precheck_daily` scope='sellside_abandon' · 20:14 同班)· 只摆读数."""
    out = [
        "",
        "### 卖方弃守读数(sellside_abandon · DEC-263 · 覆盖券商 60 日无新报告占比 ≥50% = hit · 只摆读数)",
    ]
    try:
        with db_session() as conn, conn.cursor() as cur:
            rows = [
                dict(r)
                for r in cur.execute(
                    "SELECT code, verdict, detail FROM mechanical_precheck_daily "
                    "WHERE scope='sellside_abandon' AND trade_date=%s ORDER BY code",
                    (trade_date,),
                ).fetchall()
            ]
    except Exception as e:  # noqa: BLE001
        return [*out, f"(读取失败 {type(e).__name__} · 不等于「没跑」)"]
    if not rows:
        return [*out, f"(@{trade_date} 无行 —— 20:14 那班没跑或无持仓)"]
    for r in rows:
        det = r.get("detail") or {}
        if isinstance(det, str):
            try:
                import json as _json

                det = _json.loads(det)
            except (TypeError, ValueError):
                det = {}
        mark = {"hit": "🔴", "clear": "🟢", "no_data": "⚪"}.get(str(r["verdict"]), "")
        out.append(
            f"- **{r['code']}** {mark} {r['verdict']} · {det.get('why', '')} · 阶段 {det.get('stage') or '—'}"
        )
    return out


def _render_line_premise(trade_date: date_type) -> list[str]:
    """DEC-311 ④ · 线前提复盘(`mechanical_precheck_daily` scope='line_premise' · 20:14 同班)· 研判场自审 / 庭必答同一份 · 只摆读数."""
    out = [
        "",
        "### 线前提复盘(line_premise · DEC-311 ④ · DEC-312 · 今天作战计划的主攻线:本线线状态 ≥2 类〔线待分流 / 派发确认〕"
        "/ 点名的主导环节零封板而线状态 <2 类 = hit · 龙头断板只是读数、不单独成 hit · "
        "hit 行庭交作战计划须在 `premise_answers` 逐条答 hold / revise / drop · 研判场终稿「前提自审」块先答)",
    ]
    try:
        with db_session() as conn, conn.cursor() as cur:
            rows = [
                dict(r)
                for r in cur.execute(
                    # `#1084`:周日补核的是周五的计划,行落在周五 ⇒ 取 ≤ 庭日最近一批(与必答队列 max(trade_date) 同一口径)
                    "SELECT trade_date, code, item_key, verdict, detail FROM mechanical_precheck_daily "
                    "WHERE scope='line_premise' AND trade_date = (SELECT max(trade_date) FROM mechanical_precheck_daily "
                    "WHERE scope='line_premise' AND trade_date <= %s) ORDER BY verdict = 'hit' DESC, item_key",
                    (trade_date,),
                ).fetchall()
            ]
    except Exception as e:  # noqa: BLE001
        return [*out, f"(读取失败 {type(e).__name__} · 不等于「没跑」)"]
    if not rows:
        return [*out, f"(@{trade_date} 无行 —— 20:14 那班没跑或今天计划没有主攻线)"]
    if str(rows[0].get("trade_date")) != str(trade_date):
        out.append(f"(下面是最近一批:数据日 {rows[0].get('trade_date')},不是今天)")
    for r in rows:
        det = r.get("detail") or {}
        if isinstance(det, str):
            try:
                import json as _json

                det = _json.loads(det)
            except (TypeError, ValueError):
                det = {}
        mark = {"hit": "🔴", "clear": "🟢", "no_data": "⚪"}.get(str(r["verdict"]), "")
        segs = " · ".join(
            f"{s_.get('name')} 封 {len(s_.get('sealed') or [])}/{len(s_.get('codes') or [])}"
            for s_ in det.get("segments") or []
        )
        out.append(
            f"- **{r['item_key']}** {mark} {r['verdict']} · 线龙头 {r['code']}"
            f"{'(研判场裁定)' if det.get('leader_ruled') else ''} · 封板 {det.get('n_up_prev', '—')} → {det.get('n_up_today', '—')} 家"
            f"{' · 环节 ' + segs if segs else ''} · {det.get('why', '')}"
        )
    return out


def _render_restructuring_leads(trade_date: date_type, top_n: int = 15) -> list[str]:
    """**重组 / 资产注入线索**(全市场 · 近 5 日 · DEC-229 ③ · 2026-09-16)· 读 `restructuring_scan` 最新行.

    与上两页互补:点火簇页是**价格驱动**、慢涨盲区页是**行业涨幅驱动**,本页是**事件驱动**
    (重大资产重组 / 资产注入 / 吸收合并 / 控制权变更 / 停牌)—— 翻倍股高发区,此前系统只在观察集内
    扫这些词,观察集外一条都进不来(用户2026-09-16)。**只摆事实**:真不真增量、上不上桌归研判场
    新簇立项位与周日正研(R6 尺),本页不排序成「该做的前 N 名」。
    """
    lines = ["## 重组 / 资产注入线索 · 全市场近 5 日快讯主体(**事件驱动 · 只摆事实 · DEC-229 ③**)"]
    try:
        with db_session() as conn, conn.cursor() as cur:
            row = cur.execute(
                "SELECT date, created_at, data_layer, analysis_layer FROM intraday_analysis "
                "WHERE task_id = 'restructuring_scan' AND date <= %s "
                "ORDER BY date DESC, created_at DESC LIMIT 1",
                (trade_date,),
            ).fetchone()
    except Exception as e:  # noqa: BLE001 · 本页失败不阻断证据包主体
        logger.warning(f"evidence_pack_render · 重组线索页失败 · {type(e).__name__}: {e}")
        return [*lines, "(重组线索页读取失败 · 不阻断主体 · **这不等于「没有重组线索」**)"]
    if not row:
        return [
            *lines,
            "(`restructuring_scan` 尚无行 —— 19:58 班未跑或落库失败 · **不等于没有线索**)",
        ]
    r = dict(row)
    data = r.get("data_layer") or {}
    ana = r.get("analysis_layer") or {}
    rows = list(data.get("rows") or [])
    if not rows:
        return [*lines, f"(@{r.get('date')} 近 {data.get('window_days', 5)} 日全市场无主体码命中)"]
    lines.append(
        f"> 扫描日 {r.get('date')} · 快讯 {data.get('scanned', '?')} 条 → 主体码 {ana.get('n_codes', len(rows))} 只"
        f"(终止类 {ana.get('n_negative', 0)})· 类别计数 {ana.get('by_kind', {})}"
        " · 标记:`dir:`=已在方向图 key_stocks · `pool:`=候选池 · `held`=持仓 · ❌=终止/撤回类"
    )
    lines.append("| 码 · 名 | 类别 | 最新标题 | 时点 | 总市值(亿) | 20d% | 已在系统 | 次数 |")
    lines.append("|---|---|---|---|---:|---:|---|---:|")
    for it in rows[:top_n]:
        name = it.get("name") or ""
        neg = "❌ " if it.get("negative") else ""
        flags = " / ".join(it.get("flags") or []) or "—"
        mcap = it.get("mcap_yi")
        pct = it.get("pct_20d")
        lines.append(
            f"| {it.get('code')} {name} | {neg}{' · '.join(it.get('kinds') or [])} "
            f"| {str(it.get('title') or '')[:48]} | {str(it.get('publish_ts') or '')[5:16]} "
            f"| {mcap if mcap is not None else '—'} | {pct if pct is not None else '—'} "
            f"| {flags} | {it.get('hits', 1)} |"
        )
    if len(rows) > top_n:
        lines.append(
            f"(共 {len(rows)} 只 · 只印前 {top_n} · 全量在 `query_intraday(task_id='restructuring_scan')`)"
        )
    lines.append("")
    return lines


def _render_market_mainline(trade_date: date_type, top_n: int | None = None) -> list[str]:
    """**市场主线页**(DEC-233 · 2026-09-19用户拍板方案 §5.2)· 由资金定义的(略).

    ## 它补的是哪条断腿

    候选面三项的入口都是「点火」,主线准入是产业逻辑闸(ICR R6 表)⇒ 庭只在自己定义的产业链方向里等首板,
    再用「热 = 派发」的读数把首板否掉;`opportunity_audit` 09-16 ~ 09-18 三天 `radar_blind` 75% ~ 95%
    vs 随机基线 20% ~ 31%(「不优于随机」)。本页把**全市场当日真涨停池**按同花顺概念 + 涨停原因聚成簇,
    逐簇印家数 / 连板高度 / 龙头辨识度 / 主线第几天 / 炸板率 / 昨停溢价 / 情绪周期读数 / 卡位票 / 研究主线重叠,
    是**候选面第一项**(市场主线内的龙头与卡位票)的读数面(`daily_council` spec 段 B)。

    ## 🔴 只摆读数不给结论

    哪条是主线、龙头是谁、先手位在哪 —— 归研判场「市场主线席」与庭段 B;三道动作闸(红旗 hard / D0 `early_markup` /
    闸门 15 `T≤10`)一条不动。`读数` 列是簇级情绪周期**显示标签**(判据纯函数 `market_mainline_daily.phase_reading`),
    不是闸;板位基率全部是全市场 `limit_list_daily × daily_quotes` 复算(不是系统腿的胜率 · plan §5.7)。
    表未建(生产迁移 0254 未跑)/ 读失败 ⇒ 一行说明,**不等于今天没有主线**。
    """
    from src.fetch.market_mainline_daily import (
        BOARD_BASE_RATES,
        EXTERNAL_PROMO_LINE,
        LEADER_DEDUPE_LABEL,
        LEADER_DEDUPE_LEGEND,
        MAX_CLUSTER_MEMBERS,
        PHASE_LABELS,
        SURGE_MIN_PCT,
        TOP_N,
        WAVE_LEADER_LEGEND,
        activation_cell,
        wave_leader_cell,
        wave_leaders_line,
    )

    n = int(top_n or TOP_N)
    lines = [
        "## 市场主线页(DEC-233 · 机械产 · 由资金定义的「今天钱在哪」· **候选面第一项的读数面** · 只摆读数不给结论)"
    ]
    rows: list[dict[str, Any]] = []
    data_day: date_type | None = None
    market: dict[str, Any] | None = None
    _has_234 = False  # 0255 三列(member_readings / cluster_history / surge_codes)在不在
    _has_265 = False  # 0265 `cluster_id`(簇跨日整数句柄 · DEC-239 D3)在不在
    _n_down: int | None = None
    _n_down_px: int | None = None
    _wave_all: list[dict[str, Any]] | None = None  # DEC-257 方案 2 · 摘要行 `wave_leaders`
    # 线规模峰值(机器 `line_scale` 近 5 页日归属涨停峰值 · 线成形门槛 `line_scale.need` 按它算)· 簇 id 字符串 → 家数
    _line_base: dict[str, int] = {}
    try:
        with db_session() as conn:
            with conn.execute("SELECT to_regclass('public.market_mainline_daily') AS t") as cur:
                _has = bool((cur.fetchone() or {}).get("t"))
            if not _has:
                return [
                    *lines,
                    "- 🔴 表 `market_mainline_daily` 未建(生产迁移 0254 未跑)—— **不等于今天没有主线**;"
                    "临时走 `query_limit_list_daily(days_back=1)` 自聚类,并在终稿未完成清单点名",
                ]
            try:
                with conn.execute(
                    "SELECT 1 AS ok FROM information_schema.columns WHERE table_name = 'market_mainline_daily' "
                    "AND column_name = 'surge_codes'"
                ) as cur:
                    _has_234 = cur.fetchone() is not None
            except Exception as e:  # noqa: BLE001 · 探列失败 = 按没 0255 渲染,不打死整页
                logger.warning(f"市场主线页 · 0255 探列失败(按无三列渲染)· {type(e).__name__}: {e}")
                _has_234 = False
            try:
                with conn.execute(
                    "SELECT 1 AS ok FROM information_schema.columns WHERE table_name = 'market_mainline_daily' "
                    "AND column_name = 'cluster_id'"
                ) as cur:
                    _has_265 = cur.fetchone() is not None
            except Exception as e:  # noqa: BLE001 · 0265 簇 id 列缺 = 按无 id 渲染
                logger.warning(
                    f"市场主线页 · 0265 探列失败(按无簇 id 渲染)· {type(e).__name__}: {e}"
                )
                _has_265 = False
            with conn.execute(
                "SELECT max(trade_date) AS d FROM market_mainline_daily WHERE trade_date <= %s",
                (trade_date,),
            ) as cur:
                _r = cur.fetchone()
            data_day = _r.get("d") if _r else None
            if data_day is None:
                return [
                    *lines,
                    f"- (@{trade_date} 无主线行 —— 16:20 / 20:02 那两班没跑或涨停池空 · **不等于没有主线**)",
                ]
            with conn.execute(
                "SELECT rank, cluster_key, cluster_name, labels, n_up, n_blowup, blowup_rate, max_board, "
                "       leader_code, leader_name, leader_boards, leader_first_time, leader_open_times, "
                "       leader_fd_yi, leader_float_mv_yi, streak_days, days_in_window, peak_up_in_window, "
                "       premium_yesterday, premium_n, market_premium, market_premium_sd, premium_negative_sig, "
                "       amount_yi, float_mv_median_yi, phase_reading, phase_basis, "
                "       research_overlap, hit_codes, first_boards, second_boards, high_boards, blowup_codes, "
                "       n_members, lead_score "
                + (", member_readings, cluster_history, surge_codes " if _has_234 else "")
                + (", cluster_id " if _has_265 else "")
                + "FROM market_mainline_daily WHERE trade_date = %s ORDER BY rank LIMIT %s",
                (data_day, n),
            ) as cur:
                rows = [dict(r) for r in cur.fetchall()]
            try:
                with conn.execute(
                    "SELECT count(*) AS n FROM limit_list_daily WHERE trade_date = %s AND limit_status = 'D'",
                    (data_day,),
                ) as cur:
                    _dn = cur.fetchone()
                _n_down = int((dict(_dn) if _dn else {}).get("n") or 0)
                with conn.execute(
                    "SELECT count(*) AS n FROM daily_quotes q JOIN stk_limit_daily l USING (code, trade_date) "
                    "WHERE q.trade_date = %s AND q.amount > 0 AND q.close <= l.down_limit",
                    (data_day,),
                ) as cur:
                    _dp = cur.fetchone()
                _n_down_px = int((dict(_dp) if _dp else {}).get("n") or 0)
            except Exception as e:  # noqa: BLE001 · 跌停家数缺不阻断
                logger.warning(f"市场主线页 · 跌停家数读取失败 · {type(e).__name__}: {e}")
            try:
                # DEC-257 方案 2 · 同波龙头全量(本 job 摘要行 · 最新一班 · null = 那班没算出来)
                from src.fetch.market_mainline_daily import load_wave_leaders

                with conn.transaction():
                    _wave_all = load_wave_leaders(conn, data_day)
            except Exception as e:  # noqa: BLE001 · 同波清单缺不阻断(格子里照样按行上的键印)
                logger.warning(f"市场主线页 · 同波龙头摘要读取失败 · {type(e).__name__}: {e}")
            try:
                # 🔴 2026-10-27:机器 `line_scale` 的门槛按**近 5 页日归属涨停峰值**算(当年梯队那一半 DEC-338 已退役);
                #    本页「峰值家数」是按涨停原因数的连续段峰值(相位读数用)—— 10-26 机器人线 44 vs 机器 42,
                #    庭只看得到前者就拿它当乘数写剧本 ⇒ 并排印机器那个数(读失败 ⇒ 不印 · 不编)
                from src.analytics.line_scale import peaks_for_lines

                _ids = {
                    str(r["cluster_id"]): [int(r["cluster_id"])]
                    for r in rows
                    if r.get("cluster_id") is not None
                }
                if _ids:
                    with conn.transaction():
                        _line_base = peaks_for_lines(conn, _ids, data_day)
            except Exception as e:  # noqa: BLE001 · 线规模峰值缺不阻断(只少一格读数)
                logger.warning(f"市场主线页 · 线规模峰值读取失败 · {type(e).__name__}: {e}")
            try:
                with conn.execute(
                    "SELECT phase, limit_up_count, max_board_height, blowup_rate, yesterday_limit_premium "
                    "FROM sentiment_phase_daily WHERE date = %s AND slot IN ('verified','intraday') "
                    "ORDER BY (slot = 'verified') DESC, computed_at DESC LIMIT 1",
                    (data_day,),
                ) as cur:
                    _m = cur.fetchone()
                market = dict(_m) if _m else None
            except Exception as e:  # noqa: BLE001 · 市场头缺不阻断簇表
                logger.warning(f"市场主线页 · 情绪相位行读取失败 · {type(e).__name__}: {e}")
    except Exception as e:  # noqa: BLE001 · 本页失败不阻断证据包主体
        logger.warning(f"evidence_pack_render · 市场主线页失败 · {type(e).__name__}: {e}")
        return [*lines, "(市场主线页读取失败 · 不阻断主体 · **这不等于「今天没有主线」**)"]
    if not rows:
        return [
            *lines,
            f"- (@{data_day} 主线行为空 —— 当日无 ≥2 只同题材涨停 · 扩散日本身就是读数)",
        ]

    # 2026-10-08 · 夜闸 / 预裁判派发用的是 `direction_phase_leg_guard` 那一把尺(🔴 DEC-312 起 = 线状态四类 · 原上一日龙头断板),
    # 而本页「读数」列只印 `phase_reading` ⇒ 10-07 夜机器人簇页上「高潮」、机器却按昨日词族龙头 603949 跌停判派发,
    # 研判场以为机器漏判(`#841`)。读数列并印同一把尺的判据;簇外高标断板行标出「昨日是哪簇的龙头」。
    _dist_why: dict[str, str] = {}
    _prev_leader_cl: dict[str, dict[str, Any]] = {}
    try:
        from src.fetch.direction_phase_leg_guard import (
            load_split_states,
            prev_leaders_by_cluster,
        )

        with db_session() as _c, _c.cursor(row_factory=dict_row) as _cur:
            _two, _q, _states = load_split_states(_cur, data_day)
        # 🔴 DEC-312:「机器判线状态」格分三态印 —— 线待分流 / 派发确认 / 再吸筹(态按线状态 · DEC-283 R3 三态保留)·
        #    依据句本身以态名开头(`line_state.judge_state` 的依据句)⇒ 这里只加标记,不再重复态名
        _dist_why = {
            **{k: f"⏳ {v[1]}" for k, v in _states["pending"].items()},
            **{k: f"🔻 {v[1]}" for k, v in _states["distribute"].items()},
            **{k: f"🔄 {v[1]}" for k, v in _states["reclaim"].items()},
        }
        _prev_leader_cl = prev_leaders_by_cluster(_two, _states)  # DEC-306 · 上一日归属龙头
    except Exception as e:  # noqa: BLE001 · 派发判据读失败不阻断主线页(格子留空 ≠ 不派发)
        logger.warning(f"市场主线页 · 簇派发判据读取失败 · {type(e).__name__}: {e}")

    head = f"- 数据日 **{data_day}**" + (f"(庭日 {trade_date})" if data_day != trade_date else "")
    if market:
        head += (
            f" · 涨停 {market.get('limit_up_count')} · 最高板 {market.get('max_board_height')}"
            + (
                f" · 炸板率 {float(market['blowup_rate']) * 100:.0f}%"
                if market.get("blowup_rate") is not None
                else ""
            )
            + (
                f" · 昨停溢价 {float(market['yesterday_limit_premium']):+.2f}%"
                if market.get("yesterday_limit_premium") is not None
                else ""
            )
            + (f" · 相位 {market.get('phase')}(显示标签)" if market.get("phase") else "")
        )
    total_up = int(market.get("limit_up_count") or 0) if market else 0
    top1 = int(rows[0]["n_up"] or 0)
    if total_up:
        head += f" · **top1 簇占全部涨停 {top1 / total_up * 100:.0f}%**(低 = 扩散日 · 高 = 有主线)"
    if _n_down is not None:
        _px_note = (
            f" · 按收盘价 {_n_down_px} 只"
            if _n_down_px is not None and _n_down_px != _n_down
            else ""
        )
        head += f" · 跌停 {_n_down}{_px_note}(连板网:零跌停日 1→2 20.5% vs 20 家跌停日 18.1% · 4 板+续板 61.6%→39.0%)"
    _mp = rows[0].get("market_premium") if rows else None
    if _mp is not None:
        head += f" · 全市场昨停溢价 {float(_mp):+.1f}%(簇溢价的对照基线 · DEC-272 ②)"
        # 横截面 sd 与各 n 的显著线(2026-10-07 夜:研判场按研究面算方向级溢价时拿不到 sd 原值,只能按「约 7」示意)
        _msd = rows[0].get("market_premium_sd")
        if _msd is not None and float(_msd) > 0:
            _sd = float(_msd)
            _bars = " · ".join(f"n{k} {-2 * _sd / k**0.5:.1f}pp" for k in (5, 8, 12))
            head += f" · 横截面 sd {_sd:.2f}(「显著转负」= 簇或研究面溢价 − 全市场 < −2×sd/√n 且 n≥5:{_bars})"
    lines.append(head)
    lines.append(
        "- 读法:`家数/炸` = 簇内当日真涨停 / 炸板 · `第几天` = 连续多少个交易日簇内涨停 ≥2(窗内天数 / 峰值家数并印 · "
        "峰值家数按涨停原因数、只看连续段,是相位读数;`线规模峰值` = 机器按一票一源归属数的近 5 页日涨停峰值,"
        "**线成形门槛(`line_scale.need`)按线规模峰值算,不是峰值家数**)· "
        "`昨停溢价` = 昨日簇内涨停票今日均涨幅(**昨天追的人今天赚不赚**)· 括号里 n = 样本数 · 「显著转负」= 簇溢价 − 全市场溢价"
        " < −2 × 横截面 sd / √n 且 n ≥ 5(DEC-272 ②:单票次日涨跌 sd 约 7 个点,n=2~3 的负溢价多半是噪声)· 🔴 **它只是读数,"
        "不是单独的派发判据** —— 🔴 **派发看这条线自己的状态(机器初判 · 模型裁定 · 规则 `phase.line_state`)**:线状态五类(H 高度断层:线内今日最高封板 < 昨日且昨日 ≥2 板 · B 广度收缩:封板家数 ≤ 昨日 × 0.5 且昨日 ≥3 · L 亏钱效应:线内炸板率 ∨ 线内跌停 · 门槛按这条线近期分布滚动 · M 昨停股今日亏钱:溢价显著转负 ∨ 昨日涨停今日大面 · "
        "价:价格广度转弱 ∧ 跨日破位两条同时成立才算一类;板块与当天 0 封 0 炸的对象只看价;依据句印这一拍真用的门槛),"
        "两类同时成立 = ⏳ 线待分流(**必答读数 · 不拦**:买入第 ① 行所认的对象处在待分流 ⇒ 五行多答一句分流往哪边);次日仍 ≥2 类 = 🔻 派发确认(题材簇 / 原因词线默认拦 · 先改判再买;板块的派发确认是必答读数、不拦);待分流后 <2 类且封板家数不少于昨日 = 🔄 再吸筹 · 龙头断板 / 换龙只是高度里的一个事实(照印读数)· 见「读数 · 依据」列里的「机器判线状态」 · "
        "`读数` = 簇级情绪周期显示标签 · "
        "龙头 = 归属这个题材的涨停票里连板最高 → 首封最早 → 封单/流通最厚(DEC-306 / 307)· `研究重叠` 空 = **研究面之外的钱**(研判场市场主线席必答立不立)· "
        "🔴 **一行 = 一个题材(线 = 题材 · DEC-307)**:簇名 = 市场自己的话(涨停原因词 · 词族归一),簇 id 跟题材走、跨日不变;家数 / 炸板 / 最高板 / 龙头 / 第几天 / 峰值 / 昨停溢价 / 读数**全按归属这个题材的票算**(一票一源 DEC-306)· 〔并入:…〕= 这个题材的别名(包着它的同花顺概念名)· 〔包装:…〕= 当天把它的票包进去的概念(只是包装 · 不是线)· "
        "〔成员原因各异〕= 概念只是包装,不算达激活判据(仍印)· 〔理由一致 a/n〕= 涨停原因含簇名的家数 · "
        "`簇 id` = 题材号(跟题材键走 · 跨日不变 · 休眠后同词复出用回原号 · DEC-307):盘中撤腿 `distribution:<簇 id>` 与研判场改写登记 "
        "`record_cluster_phase_override(cluster_id=…)` 抄这一格,不抄 # 也不抄概念码"
    )
    lines.append(f"- {WAVE_LEADER_LEGEND}")
    # DEC-287 M-2(W1-F F.2)· 概念簇行旁印方向图人话名〔方向图:X〕(对照表 display_name ≠ 簇名时才印 · 表未建 ⇒ 不印)
    _disp: dict[str, dict[str, Any]] = {}
    try:
        from src.db.sector_taxonomy import display_name_map

        with db_session() as _c, _c.transaction():
            from src.fetch.home_line import row_concept_codes

            _disp = display_name_map(
                _c,
                sorted(
                    {
                        str(x)
                        for r in rows
                        for x in [str(r.get("cluster_key") or ""), *row_concept_codes(r)]
                        if str(x).endswith(".TI")
                    }
                ),
            )
    except Exception as e:  # noqa: BLE001 · 人话名缺不阻断主线页
        logger.warning(f"市场主线页 · 对照名读取失败(按簇名印)· {type(e).__name__}: {e!s:.120}")
        _disp = {}
    lines += [
        "",
        "| # | 簇 id | 题材〔市场自己的话〕 | 家数/炸(归属本题材) | 最高板 | 龙头(归属 · 辨识度) | 同波龙头 | 第几天(窗/峰) | 昨停溢价 | 读数 · 依据 | 激活(Q2/B4) | 研究重叠 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        labels = list(r.get("labels") or [])
        # DEC-306:「归属 N 家 · 挂名 M 家」并进家数格、龙头换人标印在龙头格 ⇒ 通用标签不再占这两类的位置
        _home_lab = next((str(x) for x in labels if str(x).startswith("归属 ")), "")
        _gen = [x for x in labels if not str(x).startswith(("归属 ", LEADER_DEDUPE_LABEL))]
        lab = f"〔{' · '.join(str(x) for x in _gen[:4])}〕" if _gen else ""
        # 🔴 DEC-307:题材行的键不是板块码 ⇒ 方向图人话名按「这条题材包着的概念码」查(第一个有人话名的)
        _dn = next(
            (
                (_disp.get(x) or {}).get("display_name")
                for x in [str(r.get("cluster_key") or ""), *row_concept_codes(r)]
                if (_disp.get(x) or {}).get("display_name")
            ),
            None,
        )
        if _dn and str(_dn) != str(r.get("cluster_name") or ""):
            lab += f"〔方向图:{_dn}〕"
        ld = ""
        if r.get("leader_code"):
            parts = [
                f"{r['leader_code']} {r.get('leader_name') or ''} {r.get('leader_boards') or 1}板"
            ]
            ft = str(r.get("leader_first_time") or "")
            if ft:
                parts.append(f"首封{ft[:2]}:{ft[2:4]}")
            if r.get("leader_open_times") is not None:
                parts.append(
                    "未开板"
                    if int(r["leader_open_times"]) == 0
                    else f"开板{int(r['leader_open_times'])}次"
                )
            if r.get("leader_fd_yi") is not None and r.get("leader_float_mv_yi"):
                parts.append(
                    f"封单{float(r['leader_fd_yi']):.2f}亿/流通{float(r['leader_float_mv_yi']):.0f}亿"
                )
            ld = " · ".join(parts)
        # DEC-306 一票一源(取代 DEC-287 M-1):换人 / 空出的行把「龙头按归属」标印在龙头格(labels 前 4 个可能截不到它)
        _dd = [str(x) for x in labels if str(x).startswith(LEADER_DEDUPE_LABEL)]
        if _dd:
            ld = (ld + " · " if ld else "") + _dd[0]
        # DEC-272 ② · 溢价旁印样本数与显著性(全市场基线在页头一行)· 单看溢价会把 1~3 只票的噪声读成派发
        prem = (
            f"{float(r['premium_yesterday']):+.1f}%(n{r.get('premium_n') if r.get('premium_n') is not None else '?'}"
            + ("·显著转负" if r.get("premium_negative_sig") is True else "")
            + ")"
            if r.get("premium_yesterday") is not None
            else "—"
        )
        ov = ", ".join(str(x) for x in (r.get("research_overlap") or [])) or "🔴 研究面之外"
        _cid = r.get("cluster_id")
        lines.append(
            f"| {r['rank']} | {_cid if _cid is not None else '—'} | **{r['cluster_name']}**{lab} | {r['n_up']}/{r['n_blowup']}{'(' + _home_lab.split(' · ')[0] + ')' if _home_lab else ''} | {r.get('max_board') or '-'} | {ld or '-'} | "
            f"{wave_leader_cell(r)} | "
            f"{r['streak_days']}({r['days_in_window']}/{r.get('peak_up_in_window') or '-'}"
            + (
                f" · 线规模峰值 {_line_base[str(_cid)]}"
                if _cid is not None and _line_base.get(str(_cid))
                else ""
            )
            + f") | {prem} | "
            f"**{PHASE_LABELS.get(str(r['phase_reading']), str(r['phase_reading']))}** · {r.get('phase_basis') or ''}"
            + (
                f" · 🧭 **机器判线状态**:{_dist_why[str(r.get('cluster_key'))]}(夜闸降腿 / 预裁段位同一把尺)"
                if str(r.get("cluster_key")) in _dist_why
                else ""
            )
            + f" | {activation_cell(r)} | {ov} |"
        )
    if _wave_all:
        lines.append("")
        lines.append(f"- {wave_leaders_line(_wave_all)}")
    # 🔴 DEC-319(2026-10-30 · 独立评审):线死掉那天留下的 0 封行排名垫底、上不了前 n 行 ⇒ 研判场在页上看不到它的线状态;
    #    机器闸 / 预裁 / 白天快核读全量行不受影响 —— 这里把「机器判了线状态、却不在本页表里」的线补印一段(读数 · 不是闸)
    _shown = {str(r.get("cluster_key")) for r in rows}
    _off = [k for k in _dist_why if k not in _shown]
    if _off:
        try:
            with db_session() as _oc, _oc.cursor(row_factory=dict_row) as _ocur:
                _ocur.execute(
                    "SELECT cluster_key, cluster_name, rank, n_up FROM market_mainline_daily "
                    "WHERE trade_date = %s AND cluster_key = ANY(%s) ORDER BY rank",
                    (data_day, _off),
                )
                _orows = [dict(x) for x in _ocur.fetchall()]
        except Exception as e:  # noqa: BLE001 · 补印只是读数,读失败不毁页
            logger.warning(f"市场主线页 · 表外线状态读取失败 · {type(e).__name__}: {e}")
            _orows = [
                {"cluster_key": k, "cluster_name": k, "rank": None, "n_up": None} for k in _off
            ]
        lines.append("")
        lines.append(
            f"- 🧭 **表外但机器判了线状态的线**(排名在前 {n} 行之后 · 多是线死掉那天的 0 封行 · DEC-319"
            " · 夜闸 / 预裁读全量行同一把尺):"
        )
        for x in _orows:
            k = str(x.get("cluster_key"))
            n_up_txt = x.get("n_up") if x.get("n_up") is not None else "—"
            lines.append(
                f"  - {x.get('cluster_name') or k}(第 {x.get('rank') or '—'} 名 · 封板 {n_up_txt} 家):"
                f"{_dist_why.get(k, '—')}"
            )
    # 🔴 DEC-307 · 包装概念(成员原因各异 · 不是题材 · 只是读数):一个概念包里今天有几只在涨、各归哪个题材
    try:
        from src.fetch.market_mainline_daily import load_theme_packages

        with db_session() as _pc, _pc.transaction():
            _pk = load_theme_packages(_pc, data_day)
        if _pk:
            lines.append("")
            lines.append(
                "- 〔包装概念 · 成员原因各异 · **不是线**(DEC-307)〕"
                + " · ".join(
                    f"{p.get('name')} {p.get('n_up')} 家(归 {'/'.join(p.get('homes') or []) or '无线'})"
                    for p in _pk
                )
            )
    except Exception as e:  # noqa: BLE001 · 包装概念只是读数
        logger.warning(f"市场主线页 · 包装概念读取失败 · {type(e).__name__}: {e}")
    lines.append("")
    # DEC-287 M-2(W1-F F.2)· 裁对照块:三个数 + 待裁清单(今日主线簇 ∪ 方向图引用 ∪ 雷达 ignite)· 表未建印「未建」不毁页
    lines += _render_taxonomy_ruling_block(data_day, rows)
    lines.append(
        "**逐簇卡位票**(首板 / 二板 / 高位板 / 炸板 · 只印不闸 · 龙头 2 板分歧日与首次回踩 5 日线是合法入场形态,由庭判):"
    )
    for r in rows:
        names = {str(h.get("code")): str(h.get("name") or "") for h in (r.get("hit_codes") or [])}

        def _fmt(codes: list[Any] | None, _names: dict[str, str] = names) -> str:
            return " ".join(f"{c}{_names.get(str(c), '')}" for c in (codes or [])[:8]) or "—"

        lines.append(
            f"- **{r['cluster_name']}**:首板 {_fmt(r.get('first_boards'))} · 二板 {_fmt(r.get('second_boards'))} · "
            f"高位 {_fmt(r.get('high_boards'))} · 炸板 {_fmt(r.get('blowup_codes'))}"
        )
    if _has_234:
        # DEC-234 A3 · 簇内未涨停强候选(第五点火源的数据面)
        lines.append("")
        lines.append(
            f"**簇内未涨停强候选**(DEC-234 A3 · 第五点火源 `mainline_member_surge` · 成员 ∧ 当日 ≥+{SURGE_MIN_PCT:.0f}% ∧ 未涨停 ∧ 站上 MA20 ∧ 收在振幅上半 · "
            "命中日 = 点火日,闸门 15「距点火」从此对它可求值 · 只印不闸 · "
            "**「挂名 · 归「X」」= 这只票的归属已认到别的线(含研判场 / 执行官裁定 · DEC-306 一票一源),不算本线的强候选**):"
        )
        # 🔴 2026-10-27(研判场 10-26 终稿未完成清单):强候选是按概念成员挑的,写页时还没有当晚的归属裁定 ⇒
        #    300494 裁成「游戏」后重建页仍挂在「机器人」下。印的时候按最新裁定现算归属(与 `court_prerank` 跳挂名同一把尺)
        #    自己开连接:函数开头那个 `conn` 的 with 块早已结束、连接已还回池 —— 拿它读会在池里留一条未结束的事务,
        #    下一个取连接的人(簇外高标)设隔离级别即抛 INTRANS(10-27 夜链起主线页「簇外高标:读取失败」)
        with db_session() as _hc:
            _surge_homes = surge_homes(_hc, rows, data_day)
        _any_surge = False
        for r in rows:
            sc = r.get("surge_codes") or []
            if not sc:
                continue
            _any_surge = True
            lines.append(
                f"- **{r['cluster_name']}**:"
                + " · ".join(
                    f"{x.get('code')}{x.get('name') or ''} {float(x.get('pct') or 0):+.1f}%(MA20 上 {float(x.get('above_ma20_pct') or 0):+.1f}% · 收位 {float(x.get('close_pos') or 0):.2f}"
                    f"{surge_home_tail(_surge_homes.get(str(x.get('code'))), r.get('cluster_key'))})"
                    for x in sc[:8]
                )
            )
        if not _any_surge:
            lines.append("- (top 簇内今日无未涨停强候选)")
        # DEC-234 A2 · 逐簇卡位票读数(筹码 / 户数 / 主力 5 日 / 首棒席位 / 3 日快讯·公告·研报)
        lines.append("")
        lines.append(
            "**逐簇卡位票读数**(DEC-234 A2 · 0-LLM 备料 · 获利盘 / 筹码宽((95−5)÷50 分位)/ 户数Δ(最近两档)/ 主力 5 日(超大+大 · 印该源最新日)/ "
            "龙虎榜首棒(席位身份 · 机构 / 股通/境外 / 游资·派系 / 量化 / 拉萨散户 / 普通营业部 · 按派系名认 · **只作出口 / 首棒描述,不作买入依据** · 证券时报 2025 百强营业部净买入次日胜率过半仅 24 家)/ 近 3 日 快讯·公告·研报条数 · 缺印 —):"
        )
        for r in rows:
            mr = r.get("member_readings") or []
            if not mr:
                continue
            cells = []
            for x in mr:
                wr = x.get("winner_rate")
                cw = x.get("chip_width_pct")
                hc = x.get("holders_chg_pct")
                m5 = x.get("main5_yi")
                cells.append(
                    f"{x.get('code')}{x.get('name') or ''}[{x.get('role')}{('' if x.get('boards') is None else str(x.get('boards')) + '板')}] "
                    f"获利盘{'—' if wr is None else f'{float(wr):.0f}%'} · 筹宽{'—' if cw is None else f'{float(cw):.0f}%'} · "
                    f"户数{'—' if hc is None else f'{float(hc):+.1f}%'} · 主力5d{'—' if m5 is None else f'{float(m5):+.2f}亿@' + str(x.get('main5_asof') or '')[5:]}"
                    f"{'(' + dc_fill_note(x.get('main5_dc_days')) + ')' if dc_fill_note(x.get('main5_dc_days')) else ''} · "
                    # 2026-11-06 首棒身份按派系名认(`lhb_first_buyer_identity`);11-06 以前的行只有问财营业部类型 `lhb_dept_type`(没标 = 未归类)
                    f"首棒{(x.get('lhb_first_buyer_identity') or x.get('lhb_dept_type') or '未归类') if x.get('lhb_first_buyer') else '无榜'} · "
                    f"3日 快讯{x.get('news3d', 0)}/公告{x.get('ann3d', 0)}/研报{x.get('rr3d', 0)}"
                    f"{mainline_member_home_tag(x)}"
                )
            lines.append(f"- **{r['cluster_name']}**:" + " ‖ ".join(cells))
        # DEC-234 B1 · 簇档案一行(近 30 日峰值 / 有涨停的天数)
        hist_cells = []
        for r in rows:
            ch = r.get("cluster_history") or []
            if ch:
                pk = max(ch, key=lambda z: int(z.get("n_up") or 0))
                hist_cells.append(
                    f"{r['cluster_name']} {len(ch)}天/峰{pk.get('n_up')}@{str(pk.get('d'))[5:]}"
                )
        if hist_cells:
            lines.append("")
            lines.append(
                "**簇档案(近 30 日 · 有涨停的天数 / 峰值家数@日 · 全量在 `cluster_history` 列 · DEC-234 B1)**:"
                + " · ".join(hist_cells)
            )
    else:
        lines.append("")
        lines.append(
            "- 🔴 0255 三列未建(成员读数 / 簇档案 / 强候选缺 · 生产迁移未跑)—— 市场主线席按缺位处理并在终稿未完成清单点名"
        )
    # ── W3-4(DEC-246 · 2026-09-26)· 通达信板块横截面旁证(tushare tdx_daily · 不进簇判据 · 读失败一行说明)
    try:
        from src.fetch.tushare_dimensions import render_tdx_board_lines

        with db_session() as conn:
            with conn.execute("SELECT to_regclass('public.tdx_board_daily') AS t") as cur:
                _has_tdx = bool((cur.fetchone() or {}).get("t"))
            if _has_tdx:
                with conn.execute(
                    "SELECT max(trade_date) AS d FROM tdx_board_daily WHERE trade_date <= %s",
                    (trade_date,),
                ) as cur:
                    _tdx_day = (cur.fetchone() or {}).get("d")
                _tdx_rows: list[dict[str, Any]] = []
                if _tdx_day is not None:
                    with conn.execute(
                        "SELECT b.board_code, i.name, i.idx_type, b.limit_up_num, b.lu_days, b.up_num, b.down_num, "
                        "       b.pct_change, b.ret_5d, b.bm_net "
                        "FROM tdx_board_daily b LEFT JOIN tdx_board_index i USING (board_code) "
                        "WHERE b.trade_date = %s",
                        (_tdx_day,),
                    ) as cur:
                        _tdx_rows = [dict(r) for r in cur.fetchall()]
                lines += render_tdx_board_lines(_tdx_rows, _tdx_day)
            else:
                lines += [
                    "",
                    "- 通达信板块横截面:表 `tdx_board_daily` 未建(0271 未跑)· 不等于没有板块",
                ]
    except Exception as e:  # noqa: BLE001 · 旁证读失败不阻断主线页
        lines += [
            "",
            f"- 通达信板块横截面:读取失败({type(e).__name__})· 不阻断主线页 · 不等于没有板块",
        ]
    lines += _render_offpage_high_boards(data_day, rows, prev_leader_cl=_prev_leader_cl)
    lines += _render_dropped_cluster_premium(data_day, rows)
    lines += [
        "",
        # rule:reading.base_rate_background_only(群体基率行首标背景 · DEC-316)
        f"- {BASE_RATE_BACKGROUND_TAG}板位基率(全市场 · 不是系统腿):{' · '.join(f'{k}:{v}' for k, v in BOARD_BASE_RATES.items())}",
        f"- 外部对照:{EXTERNAL_PROMO_LINE}",
        f"- {LEADER_DEDUPE_LEGEND}",
        f"- 🔑 **判读纪律**:宽概念(成员 > {MAX_CLUSTER_MEMBERS} 只)只作背景不上表;「人气榜前列 / 连板高位」是主升期的形状,"
        "**不单独构成派发证据**(DEC-233 Q3);🔴 派发看**这条线自己的状态**(DEC-312:高度断层 / 广度收缩 / 亏钱效应 / 昨停溢价显著转负,两类同时成立 = 线待分流,次日仍成立 = 派发确认 · 龙头断板只是高度里的一个事实 · 跟风补涨须同带本线待分流 / 派发确认读数);"
        "这一页答「钱在哪、第几天」,**不答买不买** —— 研判场市场主线席答「立不立 · 先手位」,庭段 B 按三个机械事实(在桌 · 本轮有点火 · 红旗干净)+ 段位裁(段位必答不是闸 · 只有 distribute 禁新买);"
        "全量走 `query_intraday(task_id='market_mainline_daily')`。"
        "**激活列**(判据 DEC-233 Q2 + DEC-234 B4 · **DEC-239 D3 起只是读数**):✓ = 簇达激活判据,市场主线席据此排先手位 / 建议进庭;"
        "**簇不立成方向**(不 `record_active_direction` · 簇只住主线表 · 候选面第一项直接读本页 · 现存簇方向已 parked 可回滚 · DEC-242);**✓ ≠ 下注**,三道动作闸不动。",
    ]
    return lines


def _render_taxonomy_ruling_block(data_day: Any, rows: list[dict[str, Any]]) -> list[str]:
    """「裁对照」块(DEC-287 M-2 · W1-F F.2 · 研判场市场主线席当晚裁一次 · 只印不裁).

    三个数(自动对上 / 待裁 / 一对多)+ 待裁清单,清单只取**今日主线簇 ∪ 方向图引用 ∪ 当日雷达 ignite** 的锚(全量待裁几百条,
    页上印那些研判场今晚真会碰到的);表未建(0305 未跑)⇒ 一行「未建」;读失败 ⇒ 一行说明,不毁主线页。
    裁的写口(MCP · `record_active_direction` 加字段或独立工具)归总控;写口未到之前研判场把裁定写在终稿「裁对照」小节,次日人工落。
    """
    from src.db.sector_taxonomy import OVERLAP_MIN, pending_line, pending_rows

    head = (
        f"- 🧭 **裁对照(DEC-287 M-2 · 三套分类对照表 `sector_taxonomy_map` · 成员重叠 ≥{OVERLAP_MIN:.0%} 自动对 · "
        "研判场市场主线席当晚裁一次)**:"
    )
    try:
        with db_session() as conn:
            with conn.transaction():
                has = conn.execute(
                    "SELECT to_regclass('public.sector_taxonomy_map') AS t"
                ).fetchone()
            if not (has and has.get("t")):
                return [
                    head + "表未建(生产迁移 0305 未跑)· 对照名按同花顺名印 · 不等于没有对照",
                    "",
                ]
            with conn.transaction():
                cnt = conn.execute(
                    "SELECT status, count(*) AS n FROM sector_taxonomy_map GROUP BY status"
                ).fetchall()
                o2m = conn.execute(
                    "SELECT count(*) AS n FROM sector_taxonomy_map WHERE pending_reasons ? 'one_to_many'"
                ).fetchone()
                by = {str(x["status"]): int(x["n"]) for x in cnt}
                from src.fetch.home_line import row_concept_codes

                # 🔴 DEC-307:题材行包着的概念码也进待裁对照(题材键不是板块码)
                codes: set[str] = {
                    str(x)
                    for r in rows
                    for x in [str(r.get("cluster_key") or ""), *row_concept_codes(r)]
                    if str(x).endswith(".TI")
                }
                for x in conn.execute(
                    "SELECT DISTINCT ps->>'concept_code' AS c FROM active_directions a, "
                    "jsonb_array_elements(COALESCE(a.parallel_sectors, '[]'::jsonb)) ps "
                    "WHERE a.status = 'active' AND ps->>'concept_code' IS NOT NULL"
                ).fetchall():
                    codes.add(str(x["c"]))
                for x in conn.execute(
                    "SELECT i.ts_code AS c FROM sector_state_daily s JOIN ths_concept_index i "
                    "ON i.name = s.sector_name AND i.ts_code LIKE '%%.TI' "
                    "AND i.type = CASE s.sector_type WHEN 'industry' THEN 'I' ELSE 'N' END "
                    "WHERE s.trade_date = %s AND s.data_time_point = 'eod' AND s.state = 'ignite'",
                    (data_day,),
                ).fetchall():
                    codes.add(str(x["c"]))
                pend = pending_rows(conn, codes=codes, limit=12)
                n_scope = conn.execute(
                    "SELECT count(*) AS n FROM sector_taxonomy_map "
                    "WHERE status = 'pending' AND anchor_code = ANY(%s)",
                    (sorted(codes),),
                ).fetchone()
    except Exception as e:  # noqa: BLE001 · 本块失败不阻断主线页
        return [head + f"读取失败({type(e).__name__})· 不等于没有对照", ""]
    total = sum(by.values())
    out = [
        head
        + f"自动对上 {by.get('matched', 0)} / 待裁 {by.get('pending', 0)} / 已裁 {by.get('ruled', 0)}"
        f"(锚 {total} · 一对多 {int((o2m or {}).get('n') or 0)});"
        f"今晚会碰到的锚(主线簇 ∪ 方向图引用 ∪ 雷达 ignite){len(codes)} 个里待裁 {int((n_scope or {}).get('n') or 0)} 个"
        + (" —— 待裁清单(前 12 · 按成员数):" if pend else " —— 无待裁")
    ]
    for r in pend:
        out.append(f"  - {pending_line(r)}")
    if pend:
        out.append(
            "  - 读法:概念天然横跨多条申万线,待裁 ≠ 算错;裁时按候选列挑一条(申万二级 / 一级 / 同花顺对侧),"
            "或裁「不对照」并写一句为什么;裁定先写进终稿「裁对照」小节(MCP 写口归总控),"
            "人话名以 `display_name` 为准 —— 雷达 / 主线表 / 方向图三处同名"
        )
    out.append("")
    return out


def _render_dropped_cluster_premium(data_day: Any, rows: list[dict[str, Any]]) -> list[str]:
    """昨日在页(前 N)今日掉榜的簇 · 补印昨停溢价(2026-10-04 全链演练小问题 F06 · 只补证据).

    病:簇一掉出前 12,次日它的「昨停溢价」(昨天追的人今天赚不赚 · DEC-233 派发判据之一)页上不再印,
    庭只能逐只自算 —— 而掉榜那天恰恰是最该看溢价有没有转负的一天。
    口径:昨日该簇涨停成员(`hit_codes`)今日收盘涨跌幅的均值(`daily_quotes` 收盘 / 前收)。
    「转负」与主线页同一判据(DEC-272 ② · `premium_negative_significant`:簇 − 全市场 < −2×sd/√n 且 n ≥ 5);
    均值为负但样本不足或不显著 ⇒ 只印 n 与全市场溢价,不标转负(2026-10-07 夜检查优化官:此前 <0 即标「⚠️ 转负」,
    n=3 的 −5.1% 与 n=8 的 −2.0% 都被标成派发读数,与 DEC-272 ② 相反)。
    """
    from src.fetch.market_mainline_daily import premium_negative_significant

    today_ids = {int(r["cluster_id"]) for r in rows if r.get("cluster_id") is not None}
    n_page = len(rows)
    try:
        with db_session() as conn:
            prev = conn.execute(
                "SELECT max(trade_date) AS d FROM market_mainline_daily WHERE trade_date < %s",
                (data_day,),
            ).fetchone()
            prev_day = (dict(prev) if prev else {}).get("d")
            if prev_day is None or not n_page:
                return []
            mkt_row = conn.execute(
                "SELECT market_premium, market_premium_sd FROM market_mainline_daily "
                "WHERE trade_date = %s AND market_premium IS NOT NULL LIMIT 1",
                (data_day,),
            ).fetchone()
            mkt = dict(mkt_row) if mkt_row else {}
            mkt_prem = (
                float(mkt["market_premium"]) if mkt.get("market_premium") is not None else None
            )
            mkt_sd = (
                float(mkt["market_premium_sd"])
                if mkt.get("market_premium_sd") is not None
                else None
            )
            prev_rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT cluster_id, cluster_name, hit_codes FROM market_mainline_daily "
                    "WHERE trade_date = %s AND cluster_id IS NOT NULL ORDER BY rank LIMIT %s",
                    (prev_day, n_page),
                ).fetchall()
            ]
            dropped = [r for r in prev_rows if int(r["cluster_id"]) not in today_ids]
            out_rows: list[str] = []
            for r in dropped:
                codes = [
                    str(h.get("code")) if isinstance(h, dict) else str(h)
                    for h in (r.get("hit_codes") or [])
                ]
                if not codes:
                    continue
                px = [
                    dict(x)
                    for x in conn.execute(
                        "SELECT t.code, 100.0 * (t.close / NULLIF(y.close, 0) - 1) AS pct "
                        "FROM daily_quotes t JOIN daily_quotes y ON y.code = t.code AND y.trade_date = %s "
                        "WHERE t.trade_date = %s AND t.code = ANY(%s)",
                        (prev_day, data_day, codes),
                    ).fetchall()
                ]
                vals = [float(x["pct"]) for x in px if x.get("pct") is not None]
                if not vals:
                    continue
                avg = sum(vals) / len(vals)
                n = len(vals)
                sig = premium_negative_significant(avg, n, mkt_prem, mkt_sd)
                mkt_txt = f" · 全市场{mkt_prem:+.1f}%" if mkt_prem is not None else ""
                tag = ""
                if sig is True:
                    tag = " ⚠️ 显著转负"
                elif avg < 0:
                    tag = "【为负但未达显著 · 只印】"
                out_rows.append(
                    f"簇 {r['cluster_id']}「{r.get('cluster_name') or ''}」{prev_day:%m-%d} 停 {len(codes)} 只 · 今均 {avg:+.1f}%(n{n}{mkt_txt}){tag}"
                )
    except Exception as e:  # noqa: BLE001 · 旁证读失败不阻断主线页
        logger.warning(f"市场主线页 · 掉榜簇昨停溢价读取失败 · {type(e).__name__}: {e}")
        return ["", "- 掉榜簇昨停溢价:读取失败 · 不阻断主线页"]
    if not out_rows:
        return []
    return [
        "",
        "- 📉 **昨日在页、今日掉榜的簇 · 昨停溢价**(F06 · 掉榜那天最该看溢价转没转负 · 「显著转负」判据同主线页 DEC-272 ②):"
        + " · ".join(out_rows),
    ]


#: 簇外高标的板数门槛(≥3 连板 = 市场辨识度够的高标)· 与 DEC-233 Q3「三板以上新开须附两条读数」同一刻度
OFFPAGE_HIGH_BOARD_MIN = 3

#: 「真成交」谓词(SQL 版 · 与 `analytics.consensus.is_traded` 同一把尺:量 · 额 · 最高价都 > 0)·
#: 停牌日 `daily_quotes` 照落一行(OHLC = 昨收或 0 · 量额 0 / 空)⇒ 有行 ≠ 成交
_TRADED_SQL = (
    "(COALESCE({q}.volume, 0) > 0 AND COALESCE({q}.amount, 0) > 0 AND COALESCE({q}.high, 0) > 0)"
)

#: 簇外高标「断板 / 停牌」候选(台账 #1250 ②):上一个**真成交日**(y)≥ N 板涨停、今日没封 ——
#:   y 之后到今日之前没有真成交日(停牌期间)· 今日有成交 ⇒ 断板(含复牌首日)· 今日停牌 ⇒ 停牌行 ·
#:   今日没有日线行 ⇒ 只在 y 就是日历上一交易日时列(更早的票没行 = 退市 / 缺数,不天天列)
_SQL_OFFPAGE_BROKEN = f"""
SELECT y.code, y.stock_name, y.trade_date AS y_day, y.limit_times AS y_boards,
       t.limit_status AS t_status,
       (q.code IS NOT NULL) AS t_has_quote,
       {_TRADED_SQL.format(q="q")} AS t_traded,
       CASE WHEN {_TRADED_SQL.format(q="q")}
            THEN COALESCE(t.pct_chg, 100.0 * (q.close / NULLIF(qp.close, 0) - 1)) END AS t_pct
FROM limit_list_daily y
LEFT JOIN limit_list_daily t ON t.code = y.code AND t.trade_date = %(d)s
LEFT JOIN daily_quotes q ON q.code = y.code AND q.trade_date = %(d)s
LEFT JOIN daily_quotes qp ON qp.code = y.code AND qp.trade_date = y.trade_date
WHERE y.trade_date < %(d)s AND y.limit_status = 'U' AND y.limit_times >= %(n)s
  AND COALESCE(t.limit_status, '') <> 'U'
  AND NOT EXISTS (
      SELECT 1 FROM daily_quotes z
       WHERE z.code = y.code AND z.trade_date > y.trade_date AND z.trade_date < %(d)s
         AND {_TRADED_SQL.format(q="z")})
  AND (y.trade_date = %(prev)s OR q.code IS NOT NULL)
ORDER BY y.limit_times DESC, y.trade_date DESC
"""


def _render_offpage_high_boards(
    data_day: Any,
    rows: list[dict[str, Any]],
    *,
    prev_leader_cl: dict[str, dict[str, Any]] | None = None,
) -> list[str]:
    """簇外高标两行(2026-10-04 全链演练修复项 13 第二档 · 只补证据不改切簇算法).

    病(`#802` · 子代理只读核):机器人零部件线被拆进 290 / 313 两簇,线级龙头 603949 09-29 一字 4 板却只进了排第 15 名的小簇
    (页面只印前 12)、09-30 跌停(切簇只收涨停 / 炸板)⇒ 两夜研判场靠人工改写承接。
    ⇒ 本页列出 ① 当日 ≥3 连板而不在本页任何簇的票 ② 昨日 ≥3 连板、今日断板(未涨停 / 跌停)而不在本页任何簇的票 ——
    后者正是 DEC-233 派发判据「龙头断板」的读数来源。只摆读数,立不立簇 / 算不算龙头归研判场。

    🔴 2026-11-23(台账 #1250 ②):**停牌不是断板**。605255 天普股份 11-13 4 板、当晚公告停牌核查,11-16 ~ 11-18 停牌
    (`daily_quotes` 停牌行 OHLC = 昨收 · 量额 0)⇒ 旧写法 11-16 印「昨4板→今未涨停 +0.0%」,读成龙头断板;
    11-19 复牌一字跌停才是真断板,旧写法却因「昨」按日历取上一交易日(11-18 停牌没有涨停行)把它漏了。
    ⇒「昨」= 这只票**上一个真成交日**(`analytics.consensus.is_traded` 同一把尺:量 · 额 · 最高价都 > 0)·
    今日停牌 ⇒ 另起一行「高标停牌」(不是断板 · 不进龙头断板读数)· 复牌首日没封 ⇒ 照常进断板行并标「复牌首日」·
    今日没有日线行 ⇒ 只在「昨」就是上一交易日时印进停牌 / 无日线那一行(不判断板 · 不冒充),更早的不再列。
    """
    # hit_codes 是对象列表 [{code, name, boards, …}](旧行可能是纯代码串)· 龙头 / 高位板列也并进来
    on_page: set[str] = set()
    for r in rows:
        for c in r.get("hit_codes") or []:
            on_page.add(str(c.get("code")) if isinstance(c, dict) else str(c))
        for k in ("high_boards", "second_boards", "first_boards", "blowup_codes"):
            on_page.update(str(x) for x in (r.get(k) or []) if not isinstance(x, dict))
        if r.get("leader_code"):
            on_page.add(str(r["leader_code"]))
    try:
        with db_session() as conn:
            prev = conn.execute(
                "SELECT max(trade_date) AS d FROM trade_calendar WHERE is_trading_day AND trade_date < %s",
                (data_day,),
            ).fetchone()
            prev_day = (dict(prev) if prev else {}).get("d")
            today_hi = [
                dict(r)
                for r in conn.execute(
                    "SELECT code, stock_name, limit_times, first_time FROM limit_list_daily "
                    "WHERE trade_date = %s AND limit_status = 'U' AND limit_times >= %s "
                    "ORDER BY limit_times DESC, first_time",
                    (data_day, OFFPAGE_HIGH_BOARD_MIN),
                ).fetchall()
            ]
            cand: list[dict[str, Any]] = []
            if prev_day is not None:
                cand = [
                    dict(r)
                    for r in conn.execute(
                        _SQL_OFFPAGE_BROKEN,
                        {"d": data_day, "prev": prev_day, "n": OFFPAGE_HIGH_BOARD_MIN},
                    ).fetchall()
                ]
    except Exception as e:  # noqa: BLE001 · 旁证读失败不阻断主线页
        logger.warning(f"市场主线页 · 簇外高标读取失败 · {type(e).__name__}: {e}")
        return ["", "- 簇外高标:读取失败 · 不阻断主线页 · **不等于没有簇外高标**"]
    hi = [r for r in today_hi if str(r["code"]) not in on_page]
    cand = [r for r in cand if str(r["code"]) not in on_page]
    # 今日真成交 ⇒ 断板(复牌首日没封也是);停牌 / 没有日线 ⇒ 不是断板,另起一行
    br = [r for r in cand if r.get("t_traded")]
    halted = [r for r in cand if not r.get("t_traded")]

    def _y_txt(r: dict[str, Any]) -> str:
        yd = r.get("y_day")
        same = yd is None or yd == prev_day
        return f"昨{r['y_boards']}板" if same else f"{yd:%m-%d} {r['y_boards']}板"

    out = [
        "",
        f"- 🔭 **簇外高标**(≥{OFFPAGE_HIGH_BOARD_MIN} 板而不在本页任何簇 · 修复项 13 · 立不立簇归研判场):",
    ]
    out.append(
        "  · 当日连板:"
        + (
            " · ".join(f"{r['code']} {r['stock_name'] or ''} {r['limit_times']}板" for r in hi[:10])
            if hi
            else "无"
        )
    )
    _st = {"D": "跌停", "Z": "炸板"}
    out.append(
        f"  · 高标断板(上一个成交日 ≥{OFFPAGE_HIGH_BOARD_MIN} 板 · 今日成交未涨停 · DEC-233「龙头断板」读数 · 停牌不算):"
        + (
            " · ".join(
                f"{r['code']} {r['stock_name'] or ''} {_y_txt(r)}→今"
                + (_st.get(str(r.get("t_status") or ""), "未涨停"))
                + (f" {float(r['t_pct']):+.1f}%" if r.get("t_pct") is not None else "")
                + ("(复牌首日)" if r.get("y_day") not in (None, prev_day) else "")
                + (
                    f"(昨日为簇「{(prev_leader_cl or {})[str(r['code'])]['cluster_name']}」龙头 · 已计入该簇派发判据)"
                    if str(r["code"]) in (prev_leader_cl or {})
                    else ""
                )
                for r in br[:10]
            )
            if br
            else "无"
        )
    )
    if halted:
        out.append(
            f"  · 高标停牌(上一个成交日 ≥{OFFPAGE_HIGH_BOARD_MIN} 板 · 今日停牌 / 无日线 · **不是断板** · 不进「龙头断板」读数):"
            + " · ".join(
                f"{r['code']} {r['stock_name'] or ''} {_y_txt(r)}→今"
                + ("停牌" if r.get("t_has_quote") else "无日线(停牌或缺数 · 不判)")
                + (
                    f"(昨日为簇「{(prev_leader_cl or {})[str(r['code'])]['cluster_name']}」龙头 · 停牌不是断板)"
                    if str(r["code"]) in (prev_leader_cl or {})
                    else ""
                )
                for r in halted[:10]
            )
        )
    return out


def board_limit_pct(code: str, name: str = "") -> float | None:
    """该票一个涨跌停板幅(**百分数** 5 / 10 / 20 / 30)· 规则单一真相 = `ignition.board_limit_pct_from_code`(那边返小数)."""
    from src.db.ignition import board_limit_pct_from_code

    v = board_limit_pct_from_code(code, name)
    return None if v is None else round(v * 100.0, 1)


#: 「有家」的方向(慢涨盲区页 · 与周会 §1 覆盖债同一判据 · `#838` ② 2026-10-07用户拍板):active ∪ 有价位的 parked
#: (≥1 只关键票带甜点 / 确认 / 目标价之一)—— 无价位的 parked 空壳(10-07 停放的 6 个市场主线簇 · 权重 / 估值锚 / 价位全空)
#: 不算覆盖,否则它们会把出版 / 地产这类正在涨的行静默挡出盲区清单。SQL 片段要求表别名 `ad`。
_HOME_DIRECTION_SQL = (
    "(ad.status = 'active' OR (ad.status = 'parked' AND EXISTS ("
    "SELECT 1 FROM jsonb_array_elements(COALESCE(ad.key_stocks, '[]'::jsonb)) hk "
    "WHERE COALESCE(hk->>'forward_sweet_price', hk->>'breakout_confirm_price', hk->>'target_price') IS NOT NULL)))"
)


def _render_slow_mover_blind_spots(trade_date: date_type, top_n: int = 8) -> list[str]:
    """**慢涨盲区**:20 日涨幅 top 行业里没有任何 active 方向覆盖的(`pending_work #425` · 2026-09-08).

    ## 它补的是哪条断腿(与上一页 `_render_cluster_leads` 互补,不重复)

    新簇立项线索页(`ignition_cluster_leads`)是 **点火驱动**的 —— 它的键是
    `n_ignited` / `ignite_ratio` / `lead_score`,只有**今天涨停/炸板/资格单直入**的方向外票
    才进得去。⇒ **一个慢涨的板块,涨得再多也不会出现在那一页上。**

    🔴 **2026-09-08 实测的活样本**(`#425` 挂了两档没人办的真因):
    20 日复合涨幅 **前三名全是农业** —— 种植业与林业 **+27.34%** / 农产品加工 **+15.75%** /
    养殖业 **+13.35%**,而它们**一只都没涨停** ⇒ 对点火通道完全不可见;
    同时 10 条 active 方向里生猪 / 种业 / 粮食 / 转基因覆盖 **= 0**。

    ## 为什么之前没人接住

    周会 §5「周末扫底」看得见(它读涨幅榜),**但周会没有立项权**(不写方向图);
    研判场有立项权(新簇立项位 ≤3/晚),**但它的线索通道是点火驱动的**。
    两个任务各缺一半,而 `pending_work` **不被任何一个读**
    (全仓只有 `weekly_review` 调 `query_pending_work`)⇒ 登记了也到不了能办的人手上。
    **本页就是那条缺失的交接**:把慢涨盲区放进研判场每晚必读的证据包。

    ## 口径(与周会 §5 覆盖债清单同源,刻意不另立)

    近 30 自然日窗内逐日复合 `avg_change_pct`(`industry_flow_history`),要求 ≥12 个交易日样本;
    与「有家」的方向(`_HOME_DIRECTION_SQL`:active ∪ 有价位的 parked · 与周会覆盖债同一判据 · `#838` ②)的 `direction_name` / `thesis` / `parallel_sectors`
    做**包含匹配**判覆盖 —— 匹配不上就算没覆盖(**宁可多报一行,不可漏一个盲区**)。

    🔴 **只摆读数不给结论**:立不立项是研判场的判断,本页不排序成「该做的前 N 名」,
    只回答「**这些在涨的东西,我们一条方向都没有**」。
    """
    lines = [
        f"## 慢涨盲区 · 20 日涨幅 top{top_n} 中无方向覆盖的(active ∪ 有价位的 parked)"
        "(**非点火源** · 补点火线索页看不见的那一半 · `#425`)"
    ]
    try:
        with db_session() as conn, conn.cursor() as cur:
            rows = [
                dict(r)
                for r in cur.execute(
                    "SELECT sector_name, "
                    "  round(((exp(sum(ln(1 + avg_change_pct/100.0))) - 1) * 100)::numeric, 2) "
                    "    AS chg20, count(*) AS n_days "
                    "FROM industry_flow_history "
                    "WHERE period = 'day' AND snapshot_date > %s::date - 30 "
                    "  AND avg_change_pct IS NOT NULL AND avg_change_pct > -99 "
                    "GROUP BY 1 HAVING count(*) >= 12 "
                    # 只算最新快照日还在写的行业 —— 退出板块目录的旧名字(切换夜 700 段)
                    # 会带着 30 日内的旧行留在表里,不滤就被当成「没人覆盖的慢涨行业」报出来
                    "  AND max(snapshot_date) = (SELECT max(snapshot_date) FROM industry_flow_history"
                    "    WHERE period = 'day' AND snapshot_date <= %s::date) "
                    "ORDER BY 2 DESC NULLS LAST LIMIT %s",
                    (trade_date, trade_date, top_n * 3),
                ).fetchall()
            ]
            dirs = [
                dict(r)
                for r in cur.execute(
                    "SELECT direction_key, direction_name, COALESCE(thesis,'') AS thesis, "
                    "       COALESCE(parallel_sectors::text,'') AS ps "
                    f"FROM active_directions ad WHERE {_HOME_DIRECTION_SQL}"
                ).fetchall()
            ]
            # `#723` / `#736` / `#738`(三夜四例假盲区):行业名(同花顺行业 881/884)与方向图的环节名(概念名)是两套词表,
            #   包含匹配结构上对不上(印制电路板 vs 「PCB概念」环 · 地面兵装 vs defense 子环)⇒ 第二条覆盖判据 =
            #   **成员覆盖**:该行业(`ths_concept_index` type='I')的成员里 ≥2 只是某条 active 方向的 key_stock。
            #   与新簇线索页同一条门槛(1 只重叠不算 · 偏向「不标已覆盖」)。
            ks_dir: dict[str, str] = {}
            for r in cur.execute(
                "SELECT ad.direction_key, ks->>'code' AS code FROM active_directions ad, "
                f"jsonb_array_elements(ad.key_stocks) ks WHERE {_HOME_DIRECTION_SQL} AND COALESCE(ks->>'code','') <> ''"
            ).fetchall():
                rr = dict(r)
                ks_dir.setdefault(str(rr["code"]), str(rr["direction_key"]))
            members_by_sector: dict[str, list[str]] = {}
            for r in cur.execute(
                "SELECT i.name, m.code FROM ths_concept_index i JOIN ths_concept_member m ON m.concept_code = i.ts_code "
                "WHERE i.type = 'I' AND i.name = ANY(%s)",
                ([str(x["sector_name"]) for x in rows],),
            ).fetchall():
                rr = dict(r)
                members_by_sector.setdefault(str(rr["name"]), []).append(str(rr["code"]))
    except Exception as e:  # noqa: BLE001 · 本页失败不阻断证据包主体
        logger.warning(f"evidence_pack_render · 慢涨盲区页失败 · {type(e).__name__}: {e}")
        return [*lines, "(慢涨盲区页读取失败 · 不阻断主体 · **这不等于「没有盲区」**)"]
    if not rows:
        return [*lines, f"(@{trade_date} `industry_flow_history` 无足量样本 —— **不等于没有盲区**)"]

    blob = " ".join(f"{d['direction_name']} {d['thesis']} {d['ps']}" for d in dirs)
    covered_by_members: list[str] = []
    thin: list[str] = []
    uncovered: list[dict[str, Any]] = []
    for r in rows:
        sec = str(r["sector_name"])
        hits_by_dir: dict[str, list[str]] = {}
        for c in members_by_sector.get(sec, []):
            dk = ks_dir.get(c)
            if dk:
                hits_by_dir.setdefault(dk, []).append(c)
        best = max(hits_by_dir.items(), key=lambda kv: len(kv[1]), default=None)
        member_covered = best is not None and len(best[1]) >= 2
        # 匹配不上就算没覆盖(名 / thesis / parallel_sectors 三处都对不上 ∧ 成员也没被方向 key_stocks 覆盖)—— 宁可多报一行
        if sec not in blob and not member_covered:
            if best is not None:
                # #980 ②(2026-10-20):只 1 只成员在某方向 key_stocks(10-19 药店 · 603939 益丰药房在创新药链)——
                #   门槛照旧不算「已覆盖」,但也不是「无方向覆盖」:单列一行,让读的人知道研究层碰过它
                thin.append(
                    f"{sec}({float(r['chg20']):+.2f}%)→ `{best[0]}` 只有 {len(best[1])} 只({' '.join(sorted(best[1])[:4])})"
                )
                continue
            uncovered.append(r)
            continue
        if sec not in blob and best is not None:
            covered_by_members.append(
                f"{sec}({float(r['chg20']):+.2f}%)→ `{best[0]}` 的 {len(best[1])} 只 key_stocks({' '.join(sorted(best[1])[:4])})"
            )
    uncovered = uncovered[:top_n]
    if thin:
        lines.append(
            "- ⚠️ 成员覆盖不足 2 只(不算已覆盖 · 也不是无覆盖 · 研究层碰过 1 只 · #980 ②):"
            + " · ".join(thin)
        )
    if covered_by_members:
        lines.append(
            "- ℹ️ 名不匹配但**成员已覆盖**(不算盲区 · `#736` / `#738` 两夜四例假盲区的治法):"
            + " · ".join(covered_by_members)
        )
    if not uncovered:
        return [
            *lines,
            "- ✅ 20 日涨幅 top 行业**全部**有 active 方向覆盖(这一格今天是空的,是好事)",
        ]
    lines += [
        "",
        "| 行业 | 20 日复合涨幅 | 样本日 | 覆盖 |",
        "|---|---:|---:|---|",
    ]
    lines += [
        f"| {r['sector_name']} | {r['chg20']}% | {r['n_days']} | 🔴 无方向覆盖 |" for r in uncovered
    ]
    lines += [
        "",
        "> 🔑 **这一页不排「该做的前 N 名」** —— 它只回答「**这些在涨的东西,我们一条方向都没有**」。",
        "> 立不立项是你的判断:立 ⇒ 走新簇立项位 `record_active_direction`;"
        "判定不做 ⇒ **在终稿里写一句理由**(显式排除也是答案,**挂空不是**)。",
    ]
    return lines


_SQL_COURT_PRERANK_PAGE = """
SELECT d.stock_code AS code, d.source_chain->>'stock_name' AS name, e
  FROM decisions d, jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
 WHERE d.task_id = 'court_prerank' AND d.source = 'mechanical' AND d.voided_at IS NULL
   AND d.idempotency_key LIKE %(prefix)s
   AND e->>'audit' = 'dec243_prerank' AND e->>'court_day' = %(cd)s
 ORDER BY (e->>'rank')::int
"""


# rule:prerank.no_stage_prior
def _prerank_line_groups(rows: list[dict[str, Any]]) -> list[str]:
    """预裁行按所属线分组 · 一行一组(DEC-327 A-1 · 纯函数):组序 = 主线页簇名次(排序键第 6 位 · 市场自己的顺序),组内按码;
    每只印 板位 / 机械段位 / D2 / 红旗 / 🪑 —— 不印名次。"""
    groups: dict[str, list[dict[str, Any]]] = {}
    order: dict[str, float] = {}
    for r in rows:
        ent = r["e"] or {}
        cl = ent.get("cluster") or {}
        rd = ent.get("readings") or {}
        if cl.get("cluster_name") and not cl.get("outside_concept"):
            g = (
                f"{cl['cluster_name']}#{cl.get('cluster_id') if cl.get('cluster_id') is not None else '?'}"
                f"{offpage_rank_note(cl.get('cluster_rank'))}"  # #1104 ③
            )
        else:
            # 所属说明形如「归「PCB」(板块异动快讯「PCB」 @11-03)」⇒ 只按线名分组(同一条线不因归属日期 / 来源拆成几组)
            home = str(rd.get("home") or "")
            m = re.match(r"\s*归「([^」]+)」", home)
            if m:
                g = f"线外 · 所属「{m.group(1)}」"
            elif home.startswith("无线"):
                g = "线外 · 无归属线(机器不认线 · 待研判场裁 / 今天不是线)"
            else:
                g = f"线外 · 所属 {home}" if home else "线外 · 不在主线页"
        groups.setdefault(g, []).append(r)
        key = ent.get("key") or []
        try:
            rk = float(key[5]) if len(key) > 5 and key[5] is not None else 999.0
        except (TypeError, ValueError):
            rk = 999.0
        order[g] = min(order.get(g, 999.0), rk)
    out = [
        "",
        f"**候选面按所属线分组({len(rows)} 只 · {len(groups)} 组 · 组序 = 主线页簇名次 · 组内按码 · 不是名次)**",
    ]
    for g in sorted(groups, key=lambda x: (order[x], x)):
        cells = []
        for r in sorted(groups[g], key=lambda x: str(x.get("code"))):
            ent = r["e"] or {}
            rd = ent.get("readings") or {}
            flag = (
                "⛔" + str(ent.get("veto"))
                if ent.get("veto")
                else ("adv" if rd.get("redflag_advisory") else "净")
            )
            cells.append(
                f"{r['code']} {r.get('name') or ''}"
                f"({(ent.get('cluster') or {}).get('board') or (ent.get('cluster') or {}).get('role') or '—'}"
                f" · 段 {ent.get('machine_phase') or '—'} · D2 {rd.get('d2') or '—'} · {flag}"
                f"{' · 🪑' if ent.get('seat') else ''})"
            )
        out.append(f"- **{g}**({len(cells)} 只):" + " ; ".join(cells))
    return out


def offpage_rank_note(rank: Any) -> str:
    """簇在主线页之外(行号 > `market_mainline_daily.TOP_N`)⇒ 预裁行的簇读数前标「主线页外 · 第几行」(纯函数).

    🔴 `#1104 ③`(2026-11-06):11-04 短剧 #910 排第 14 行、主线页只印前 12 ⇒ 研判场终稿记它「掉出主线页」,
    预裁行却照印「短剧#910 · ferment · 第 3 天」不带行号 ⇒ 庭读成两边说法不一致。读数本身没错(机器表当天有这一行),
    缺的是「它已不在页上」这一句。行号缺 / 999(未知)⇒ 不印。
    """
    from src.fetch.market_mainline_daily import TOP_N

    if isinstance(rank, int) and TOP_N < rank < 999:
        return f"(主线页外 · 第 {rank} 行 · 页只印前 {TOP_N})"
    return ""


# rule:court.self_select_attention
def _render_court_prerank(trade_date: date_type) -> list[str]:
    """庭前机械预裁页(DEC-239 D1 · DEC-243 · 🔴 DEC-327 A-1 2026-11-05:**不印名次**,按所属线分组 · 庭自选深裁).

    名次照算、只进读数(`update_log.dec243_prerank.rank` · 周会 / strata 检验排序有没有区分力);本页不按名次截断、不印名次,
    必答只剩 主线龙头留席 · 研判场线级最强票(main: / line: · DEC-330 B1)(持仓归段 A)—— 其余候选面是许可面(研究方向席的最强票也在许可面)。

    读 `decisions(task_id='court_prerank')` **本庭日**的行(20:10 首班在 20:08 建包**之后** ⇒ 首渲为空,
    22:00 起 `evidence_pack_refresh` 重建 + 重渲带上;研判场收工后 refresh 里再预裁一班(并入研判场建议)并重渲一次 · 2026-09-29)。
    🔴 按**庭日**取,不按数据日(2026-09-28 核对):建包 / 重渲传进来的 `trade_date` 在两类夜里都是庭日
    (非交易日夜 = 庭日 ≠ 数据日),而写方行键 = (court_day, data_date);原先按 `data_date = trade_date` 取
    ⇒ 周日夜 / 长假末夜这一页必空(09-27 夜庭日 09-27、数据日 09-24:同一条 SQL 按 09-27 取 0 行、按 09-24 取 135 行),
    庭按「预裁榜缺」退回候选面原序裁 —— DEC-243 上线后第一个非交易日开庭夜才碰出来(09-25 冒烟在交易日)。
    只摆读数不给结论:段位是机械默认行(D2.1),LLM 只能加读数或带 ≥1 条新增 D0 硬读数改判。
    """
    from src.fetch.court_prerank import role_text

    lines = [
        "## 机械预裁 · 候选面读数(按所属线分组 · 机器不排名次 · DEC-327 · 0-LLM · **不是判断**)"
    ]
    try:
        with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                _SQL_COURT_PRERANK_PAGE,
                {
                    "cd": trade_date.isoformat(),
                    "prefix": f"court_prerank:{trade_date.isoformat()}:%",
                },
            )
            rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 页内拉红不阻断整包
        lines.append(f"- 🔴 预裁榜读取失败({type(e).__name__}: {e!s:.100})—— 不是「今夜无预裁」")
        lines.append("")
        return lines
    if not rows:
        lines.append(
            "- —(本庭日尚无预裁行:20:10 首班在建包之后 · 22:00 起 refresh 重渲会带上;"
            "若 01:30 仍空 = `court_prerank` 没跑,进未完成清单)"
        )
        lines.append("")
        return lines
    n = len(rows)
    veto_n = sum(1 for r in rows if (r["e"] or {}).get("veto"))
    lines.append(
        f"- 候选面 {n} 只(主线页 ∪ 研判场建议 ∪ 点火榜 ∪ 簇上桌 ∪ 研究回踩窗 ∪ 强概念大涨不封板)· 红旗否决 {veto_n} 只 · "
        "**必答只剩三类**:主线龙头留席(下面 🪑)· 研判场线级最强票(研判场终稿 `STRONGEST_PICK` 行首 `main:` / `line:` · 研究方向席的最强票是许可面 · DEC-330 B1)· 在场持仓(段 A);"
        "其余是许可面 —— **你自己挑要深裁的票**(数量不设上下限),终稿写一行「本夜深裁哪几只 · 为什么是它们」(DEC-327 A-1 / A-2)"
    )
    lines.append(
        "- 机器排序键照算、只进读数(不印 · 周会检验它有没有区分力):"
        "排序键 = 否决档 → 派发档(机械段位 distribute 排后 · 线待分流照排照留席、只印读数)→ 主线页角色(龙头 = 同波龙头 > 二板/高位板 > 首板 > 强候选 > 不在主线页 · "
        "不是同波龙头的本行龙头按自己的板位 · 不在主线页任何一行的同波龙头也上桌、段位格按「无簇读数」· DEC-257 方案 2)"
        "→ D2 资格 → 昨停溢价 → 簇名次;段位与距点火只印不排"
        "(全部印在行上 · `update_log.dec243_prerank`)"
    )
    from src.db.pre_ignition_footprint import READING_NOTE as _PRE_FP_NOTE

    lines.append(f"- 距点火列「前脚印」= {_PRE_FP_NOTE}")
    lines.append(
        "- 🔴 **读法**:必答 = 研判场线卡里 `leader` 角色的票 + 🪑 留席,每只写票卡判断栏(一句带来源的论点 + 机器可判的论点死线)"
        "或在终稿写一行答复(`court_face_check` 核答完率);庭对候选票只核硬事实,不裁买 / 观察 / 否(DEC-338);"
        "给这页上的票答段位时(持仓裁决)「机械段位」是 D2.1 默认行 —— "
        "`cycle_phase_basis` 前两条由写口自动前置本页两条机械读数,只能加读数;机器判 `distribute` 而你要判更松的段,"
        "必须带 ≥1 条页上没有的新增 D0 硬读数(写口拒收裸改判)。"
    )
    from src.fetch.court_prerank import (
        CLIMAX_LEADER_CHANNEL,
        CLIMAX_LEADER_CHANNEL_OPEN,
        CLIMAX_LEADER_SHADOW,
        OVERHEAT_BASE_RATE_TEXT,
        overheat_text,
        prior_wave_note,
    )

    if CLIMAX_LEADER_CHANNEL_OPEN:
        lines.append(
            "- 🔥 **高潮龙头通道**(DEC-253 P3 · 段位格带 🔥):主线页前 10 行 climax ∧ 未判派发 ∧ 本票 = 该簇自己的同波龙头"
            " ⇒ 机械默认 early_markup;判买时入场腿 = `valid_window='t+1_auction'` 竞价直入。"
        )
    else:
        lines.append(
            "- 🧯 **高潮龙头 · 读数照印、庭必答**(DEC-272 ⑦ 关通道 · 🔴 DEC-298 · 2026-10-19 起不再默认否决):主线前 10 簇 climax 同波龙头机械段位 = `unknown`(机器不替你定段);"
            "要下注:段可留 `unknown`(带 `unknown_kind` + `unknown_resolver` · DEC-287 E-1)或带读数改判段位(簇级软棘轮照旧),并在 `disconfirming_evidence` 写一句为什么这个位置仍下(写口追高门必答 · 腿不再因追高降级),腿型跟当天一致看多形态走(锁仓 / 承接 ⇒ 确认型突破腿 · 分歧 / 无形态 ⇒ 回踩为主 · DEC-300 B-1)。"
            "这批票逐只印「过热五项」与全市场基率(见表下「高潮龙头 · 过热五项」块)。"
        )
    seat_rows = [r for r in rows if (r["e"] or {}).get("seat")]
    if seat_rows:
        from src.fetch.market_panorama_lines import LEADER_FAST_CAVEAT, leader_fast_text

        s0 = (seat_rows[0]["e"] or {}).get("seat") or {}
        fast = s0.get("fast")
        lines.append(
            "- 🪑 **主线龙头留席 · 必答**(DEC-270 ④ · DEC-327 A-2 · 只保证被裁到,买不买归你):"
            + " · ".join(
                f"{r['code']} {r.get('name') or ''} {((r['e'] or {}).get('seat') or {}).get('basis')}"
                for r in seat_rows
            )
            + ";资格 = 候选面最高板(≥3 板)与主线前 5 波同波龙头,否决 / 派发段不留。"
        )
        lines.append(
            "  - 龙头接力快读数"
            + (f"(@{s0.get('fast_date')}):{leader_fast_text(fast)}" if fast else ":—(全景表无行)")
        )
        lines.append(f"  - 读法:{LEADER_FAST_CAVEAT}")
    lines.append("")
    lines.append(
        "| 标 | 码 name | 来源 | 簇#id · 读数 · 第几天 · 昨停溢价 | 本票角色/板 | 机械段位 | D2 | 距点火 | pre5 | 红旗 | 入场参考 · 回踩限价(分歧 / 无形态时的回踩支撑价 · 只作参考读数 · DEC-300 B-1) | 流通 · 分位 · β(只印) |"
    )
    _hdr = lines[-1]
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|")

    def _line(r: dict[str, Any]) -> str:
        ent = r["e"] or {}
        cl = ent.get("cluster") or {}
        rd = ent.get("readings") or {}
        prem = cl.get("premium_yesterday")
        if cl.get("outside_concept"):
            cl_txt = f"{cl.get('cluster_name') or '同波簇 ?'}(不在主线页任何一行 · 无簇读数)"
            role = role_text(cl)
        elif cl.get("offpage_high"):
            # DEC-276 · 簇外高标(≥3 连板 · 不在任何簇):没有簇读数,只印板数 / 首封 / 开板
            cl_txt = (
                f"簇外高标(不在任何簇 · 无簇读数)· 首封 {cl.get('first_time') or '—'}"
                f" · 开板 {cl.get('open_times') if cl.get('open_times') is not None else '—'} 次"
            )
            role = role_text(cl)
        elif cl:
            cid = cl.get("cluster_id") if cl.get("cluster_id") is not None else "?"
            sd = cl.get("streak_days") if cl.get("streak_days") is not None else "—"
            cl_txt = (
                f"{cl.get('cluster_name') or '—'}#{cid}{offpage_rank_note(cl.get('cluster_rank'))}"
                f" · {cl.get('phase_reading') or '—'} · 第 {sd} 天"
                f"{prior_wave_note(cl.get('streak_days'), cl.get('days_in_window'))} · "
                f"{f'{float(prem):+.1f}%' if prem is not None else '—'}"
            )
            role = role_text(cl)
        else:
            cl_txt, role = "—(不在主线页)", "—"
        # DEC-306 v2 · 所属线(一票一源 · 含研判场裁定)+ 待裁原因
        if rd.get("home"):
            cl_txt += f" ‖ 所属线:{rd['home']}" + (
                f" ⚠待裁:{rd['home_pending']}" if rd.get("home_pending") else ""
            )
        pre5 = rd.get("pre5_pct")
        dist = rd.get("dist_ignition_td")
        adv = rd.get("redflag_advisory") or []
        flag = (
            f"⛔ {ent.get('veto')}"
            if ent.get("veto")
            else (f"adv {','.join(adv)}" if adv else "干净")
        )
        return (
            f"| {'🪑' if ent.get('seat') else ''} | "
            f"{r['code']} {r.get('name') or ''} | "
            f"{'+'.join(ent.get('face_sources') or [])} | {cl_txt} | {role} | "
            f"{'🔥' if ent.get('channel') == CLIMAX_LEADER_CHANNEL else ('🧯' if ent.get('channel') == CLIMAX_LEADER_SHADOW else '')}{ent.get('machine_phase') or '—'}({ent.get('machine_phase_why') or ''}) | {rd.get('d2') or '—'} | "
            f"{dist if dist is not None else '—'}"
            + (f" · 前脚印 {rd['pre_ign_fp']}" if rd.get("pre_ign_fp") else "")
            + " | "
            f"{f'{float(pre5):+.1f}%' if pre5 is not None else '—'}({rd.get('pre5_bucket') or '—'}) | {flag} | "
            f"{ent.get('entry_ref') if ent.get('entry_ref') is not None else '—'}"
            f" · 回踩 {ent.get('pullback_limit') if ent.get('pullback_limit') is not None else '—'} | "
            f"{rd.get('size_line') or '—'} |"
        )

    # 🔴 DEC-327 A-1:不按名次截前 N —— 留席逐票全表,其余按所属线分组一行一只精简读数(组序 = 主线页簇名次 · 组内按码)
    for r in seat_rows:
        lines.append(_line(r))
    lines.extend(_prerank_line_groups(rows))
    lines.append(
        "- 每只的全量机械读数:`query_decisions(task_id='court_prerank', include_mechanical=true)`;"
        "名次只作读数、没有目标值 —— 机会对账在视野里的漏票按执行官那一栏归因"
        "(被底线拦 / 看过并放过 / 在视野里没人答 · DEC-340),不按这张表裁没裁"
    )
    # DEC-272 ⑦ · 高潮龙头(通道判据成立的那批)逐只印过热五项 + 全市场基率 —— 不论名次(它们是庭最可能想改判的票)
    hot_rows = [
        r
        for r in rows
        if (r["e"] or {}).get("channel") in (CLIMAX_LEADER_CHANNEL, CLIMAX_LEADER_SHADOW)
    ]
    if hot_rows:
        lines.append("")
        lines.append(
            f"**高潮龙头 · 过热五项(DEC-272 ⑦ · {len(hot_rows)} 只 · 🔺 = 踩线)**:{OVERHEAT_BASE_RATE_TEXT}。"
            "能排除坏的,挑不出中位为正的子集 —— 改判 early_markup 时把这一行当起点,不是结论。"
        )
        for r in hot_rows:
            ent = r["e"] or {}
            lines.append(
                f"- {r['code']} {r.get('name') or ''} · {overheat_text(ent.get('overheat'))}"
            )
    from src.fetch.court_prerank import FACE_SOURCE_WAVE_OUTSIDE

    wave_rows = [
        r for r in rows if FACE_SOURCE_WAVE_OUTSIDE in ((r["e"] or {}).get("face_sources") or [])
    ]
    if wave_rows:
        lines.append("")
        lines.append(
            f"**簇外同波龙头(许可面 · DEC-257 · DEC-327 · {len(wave_rows)} 只)**:按同波首封 + 涨停原因认出的龙头,"
            "但不在主线页任何一行 ⇒ 没有簇读数(段位不猜 · 派发 / 高潮通道不适用);"
            "要不要深裁由你定;判买时段位按页上与 `tape/` 读数判,答不出写 `unknown`。"
        )
        lines.append(_hdr)
        lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
        for r in wave_rows:
            lines.append(_line(r))
    # 设计稿 DESIGN-2026-10-20 M4-5 · 强概念大涨不封板(涨停聚簇看不见的票 · 许可面不必答 · 排序靠后 ⇒ 不论名次再列一遍)
    from src.fetch.board_movers import FACE_SOURCE_BOARD_MOVERS

    mover_rows = [
        r for r in rows if FACE_SOURCE_BOARD_MOVERS in ((r["e"] or {}).get("face_sources") or [])
    ]
    if mover_rows:
        lines.append("")
        lines.append(
            f"**强概念 · 大涨不封板(候选面新入口 · {len(mover_rows)} 只 · 许可面不必答)**:涨停聚簇结构上看不见它们"
            "(创业板 / 科创板涨 8~15% 不进涨停池)· 不在主线页 ⇒ 别的页上看不见,这里单列;"
            "要不要裁、裁什么由你按页上读数判(读数不是买入资格)。"
        )
        for r in mover_rows:
            ent = r["e"] or {}
            rd = ent.get("readings") or {}
            lines.append(
                f"- {r['code']} {r.get('name') or ''} · {rd.get('mover_line') or '—'}"
                f" · {rd.get('size_line') or '—'} · 段位 {ent.get('machine_phase') or '—'} · D2 {rd.get('d2') or '—'}"
            )
    lines.append("")
    return lines


# ── ISSUE-0824D · 庭对候选的旧裁定页(人裁章 + 决策证伪段 · 0-LLM 原句摘录)────────────────
# 病(2026-08-24 · 复查 2026-10-12 仍在):庭机械可见的旧结论只有「昨庭 observe / reject 复核」页(只覆盖一夜)
# 与兑现承诺 ⇒ 同票隔周再上桌,庭要么重新推导一遍,要么漏看自己写过的反证(603267「扣非仅占归母 40.7% = 假便宜锚」
# 写在台账 28 天,08-21 那一庭仍拿 PE 分位当支柱,08-24 挑战 agent 才独立重新发现)。
# 读的是**人裁章** `trade_plans.court_ruling` / `trigger_ledger.court_ruling` + **决策证伪段**
# (`decisions.falsification` · `observe_resolver` · `unknown_resolver` · `verdict_falsifier` + 20:14 机械判定);
# 🔴 不读 `disposed_action` —— DEC-173 起它是纯机械章(eod_sweep 等),庭的理由不在那里。
#: 回看窗 = 最近 N 个交易日的庭(按 `trade_calendar` 取第 N 个交易日 · 不用 `CURRENT_DATE − N`:长假 / 周末会把窗吃短)。
#: 显示窗不是判据(不定任何闸 / 必答格,只决定摘多远)· 20 = 两个下注窗(T≤10 · DEC-214):隔一个下注窗再上桌仍看得见上一轮。
COURT_HISTORY_WINDOW_TD = 20
#: 每票最多摘几条(决策 / 人裁章各自 · 新的在前)· 多出的印读口指针,不静默截断
COURT_HISTORY_MAX_DECISIONS = 3
COURT_HISTORY_MAX_RULINGS = 2
#: 原句截断字数(`len()` 口径 · 铁律 38①)
COURT_HISTORY_CLIP = 60
#: 写进 `court_ruling` 列、但不是庭的判断的机械收口章 —— 不印(另加 `plan_falsifier.SYSTEM_CUTOVER_RULING_PREFIXES`)
COURT_HISTORY_MECHANICAL_RULING_HEADS: tuple[str, ...] = (
    "被换单取代",  # `trade_plan_tools` 同事务原子换单(DEC-211 §1.1)
    "腿级终态联动",  # `trade_plans.settle_plan_if_legs_dead`(#622)
)
COURT_HISTORY_HEAD = (
    f"## 近 {COURT_HISTORY_WINDOW_TD} 交易日庭对候选的旧裁定"
    "(ISSUE-0824D · 人裁章 + 决策证伪段 · 0-LLM 原句摘录 · **不是判断**)"
)

_SQL_COURT_HISTORY_NTH_TD = """
SELECT trade_date AS d FROM trade_calendar
 WHERE is_trading_day AND trade_date <= %(d)s
 ORDER BY trade_date DESC OFFSET %(off)s LIMIT 1
"""

_SQL_COURT_HISTORY_DECISIONS = """
SELECT d.stock_code AS code, d.decision_id::text AS decision_id, d.created_at, d.decision_class,
       d.action_type::text AS action_type, d.cycle_phase, d.falsification, d.observe_resolver,
       d.verdict_falsifier,
       (SELECT e->>'resolver' FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
         WHERE e->>'audit' = 'dec257_unknown_resolver' LIMIT 1) AS unknown_resolver,
       (SELECT m.verdict FROM mechanical_precheck_daily m
         WHERE m.scope = 'verdict_falsifier' AND m.item_key = left(d.decision_id::text, 8)
         ORDER BY m.trade_date DESC LIMIT 1) AS falsifier_verdict
  FROM decisions d
 WHERE d.task_id = 'daily_council' AND d.domain = 'stocks' AND d.voided_at IS NULL
   AND d.decision_class IN ('candidate_verdict', 'portfolio_action')
   AND d.stock_code = ANY(%(codes)s)
   AND d.created_at >= %(lo)s AND d.created_at < %(hi)s
 ORDER BY d.stock_code, d.created_at DESC
"""

_SQL_COURT_HISTORY_RULINGS = """
SELECT 'plan' AS src, p.code, p.court_ruling_at AS ruled_at, p.side AS side, p.status,
       NULL::text AS kind, p.court_ruling AS ruling, left(p.plan_id::text, 8) AS ref
  FROM trade_plans p
 WHERE p.code = ANY(%(codes)s) AND p.court_ruling IS NOT NULL
   AND p.court_ruling_at >= %(lo)s AND p.court_ruling_at < %(hi)s
UNION ALL
SELECT 'leg' AS src, g.code, g.court_ruling_at AS ruled_at, g.arm_side AS side, g.status,
       g.court_ruling_kind AS kind, g.court_ruling AS ruling, g.trigger_id::text AS ref
  FROM trigger_ledger g
 WHERE g.code = ANY(%(codes)s) AND g.court_ruling IS NOT NULL
   AND g.court_ruling_at >= %(lo)s AND g.court_ruling_at < %(hi)s
 ORDER BY 2, 3 DESC
"""

_SQL_COURT_HISTORY_NAMES = "SELECT code, name FROM stocks WHERE code = ANY(%(codes)s)"


def _ch_rows(conn: Any, sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    """本页唯一取数口(测试打桩点)。"""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def court_history_window(
    conn: Any, t: date_type, n_td: int = COURT_HISTORY_WINDOW_TD
) -> tuple[datetime, datetime, date_type] | None:
    """`[lo, hi)` + 窗内最早交易日 · 日历读不到 / 不足 N 个交易日 ⇒ None(调用方拉红,不静默成「无旧裁定」).

    lo = 第 N 个交易日(≤ 庭日 `t`)前一天 18:00 北京 = 服务那个交易日的那一庭开庭(开庭夜 = 交易日 − 1 · `prev_council_night` 同一把尺);
    hi = 今夜 18:00 —— 今夜这一庭的行不是「旧裁定」(22:00 起的重渲会在庭开工后跑,不能把今夜刚写的行印回去)。
    """
    from datetime import time as _time
    from datetime import timedelta as _td
    from zoneinfo import ZoneInfo

    rows = _ch_rows(conn, _SQL_COURT_HISTORY_NTH_TD, {"d": t, "off": max(n_td, 1) - 1})
    first = rows[0].get("d") if rows else None
    if not isinstance(first, date_type):
        return None
    cn = ZoneInfo("Asia/Shanghai")
    return (
        datetime.combine(first - _td(days=1), _time(18), tzinfo=cn),
        datetime.combine(t, _time(18), tzinfo=cn),
        first,
    )


def _is_mechanical_ruling(text: str) -> bool:
    from src.db.plan_falsifier import SYSTEM_CUTOVER_RULING_PREFIXES

    return text.startswith(
        (*COURT_HISTORY_MECHANICAL_RULING_HEADS, *SYSTEM_CUTOVER_RULING_PREFIXES)
    )


def load_court_history(
    conn: Any, codes: set[str] | list[str], lo: datetime, hi: datetime
) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """{code: {decisions: [...], rulings: [...]}} · 只收有记录的票(无记录的票不出现 ⇒ 渲染不造空段)."""
    out: dict[str, dict[str, list[dict[str, Any]]]] = {}
    if not codes:
        return out
    p = {"codes": sorted({str(c) for c in codes}), "lo": lo, "hi": hi}
    for r in _ch_rows(conn, _SQL_COURT_HISTORY_DECISIONS, p):
        out.setdefault(str(r["code"]), {"decisions": [], "rulings": []})["decisions"].append(r)
    for r in _ch_rows(conn, _SQL_COURT_HISTORY_RULINGS, p):
        if _is_mechanical_ruling(str(r.get("ruling") or "").strip()):
            continue
        out.setdefault(str(r["code"]), {"decisions": [], "rulings": []})["rulings"].append(r)
    _far = datetime.min.replace(tzinfo=hi.tzinfo)
    for h in out.values():
        h["decisions"].sort(key=lambda r: r.get("created_at") or _far, reverse=True)
        h["rulings"].sort(key=lambda r: r.get("ruled_at") or _far, reverse=True)
    return out


def _ch_clip(s: Any, n: int = COURT_HISTORY_CLIP) -> str:
    """原句压成一行 + 截断(`len()` 口径)· 表格分隔符 `|` 换成 `/`."""
    txt = " ".join(str(s or "").split()).replace("|", "/")
    return txt if len(txt) <= n else txt[: n - 1] + "…"


def _ch_day(ts: Any) -> str:
    """时刻 → 庭日 `MM-DD`(18:00 翻转 · 凌晨写的行归前一晚的庭)."""
    if not isinstance(ts, datetime):
        return "—"
    try:
        return court_day(ts).strftime("%m-%d")
    except ValueError:  # naive 时刻(不该有)⇒ 退日历日,不抛
        return ts.strftime("%m-%d")


def _ch_decision_line(r: dict[str, Any]) -> str:
    parts = [f"庭 {_ch_day(r.get('created_at'))} `{r.get('action_type') or '—'}`"]
    if r.get("decision_class") == "portfolio_action":
        parts[0] += "(持仓)"
    parts.append(f"段 {r.get('cycle_phase') or '—'}")
    if r.get("falsification"):
        parts.append(f"证伪「{_ch_clip(r['falsification'])}」")
    res = r.get("observe_resolver") or r.get("unknown_resolver")
    if res:
        parts.append(f"解判「{_ch_clip(res)}」")
    f = r.get("verdict_falsifier") or {}
    if isinstance(f, dict) and f:
        from src.db.plan_falsifier import falsifier_brief  # 2026-11-16 R6:簇型带家数与方向

        judge = {"hit": "🔴命中", "clear": "✅未命中", "no_data": "⚪无数据"}.get(
            str(r.get("falsifier_verdict")), "⚪未求值"
        )
        parts.append(f"结构化证伪 `{falsifier_brief(f) or f.get('kind')}` → {judge}")
    return "  - " + " · ".join(parts)


def _ch_ruling_line(r: dict[str, Any]) -> str:
    if r.get("src") == "leg":
        who = f"腿 #{r.get('ref')}({r.get('kind') or '—'} · {r.get('side') or '—'})"
    else:
        who = f"预案 {r.get('ref')}({r.get('side') or '—'} · {r.get('status') or '—'})"
    return f"  - 人裁章 {_ch_day(r.get('ruled_at'))} {who}:「{_ch_clip(r.get('ruling'))}」"


def render_court_history_lines(
    hist: dict[str, dict[str, list[dict[str, Any]]]],
    *,
    n_candidates: int,
    first_td: date_type,
    t: date_type,
    names: dict[str, str] | None = None,
    extra_note: str | None = None,
) -> list[str]:
    """纯渲染(不取数)· 每只**有记录**的候选一段;无记录的票不印。"""
    names = names or {}
    lines = [
        COURT_HISTORY_HEAD,
        f"- 窗 = 最近 {COURT_HISTORY_WINDOW_TD} 个交易日({first_td.isoformat()} 起 · 按交易日历取)的庭 · 不含今夜({t.isoformat()})这一庭 · "
        f"候选 {n_candidates} 只(F0 ∪ 点火榜 ∪ 回踩窗 ∪ 本庭日预裁榜)· 有旧裁定 **{len(hist)}** 只 · 无记录的票不印",
        "- 🔴 **读法**:裁到这些票时先读它上一轮自己写的证伪 / 解判条件与人裁章 —— 仍成立就沿用并写出来;要推翻就写「哪条读数变了」。"
        "原句已截断(决策 ≤"
        f"{COURT_HISTORY_MAX_DECISIONS} 条 · 人裁章 ≤{COURT_HISTORY_MAX_RULINGS} 条 · 新的在前),全文走行尾读口。"
        "`disposed_action` 是机械章(DEC-173)不在本页;机械收口章(换单取代 / 腿级终态联动 / 上线切换)不印。",
    ]
    if extra_note:
        lines.append(f"- {extra_note}")
    lines.append("")
    for code in sorted(hist):
        h = hist[code]
        decs, ruls = h.get("decisions") or [], h.get("rulings") or []
        lines.append(
            f"- **{code} {names.get(code) or ''}**(决策 {len(decs)} 条 · 人裁章 {len(ruls)} 条)"
        )
        lines.extend(_ch_decision_line(r) for r in decs[:COURT_HISTORY_MAX_DECISIONS])
        lines.extend(_ch_ruling_line(r) for r in ruls[:COURT_HISTORY_MAX_RULINGS])
        more_d = len(decs) - COURT_HISTORY_MAX_DECISIONS
        more_r = len(ruls) - COURT_HISTORY_MAX_RULINGS
        if more_d > 0 or more_r > 0:
            lines.append(
                f"  - …另 决策 {max(more_d, 0)} 条 · 人裁章 {max(more_r, 0)} 条 → "
                f"`query_decisions(stock_code='{code}', task_id='daily_council')` · "
                f"`list_trade_plans(code='{code}')` · `list_trigger_ledger(code='{code}', full_text=True)`"
            )
    lines.append("")
    return lines


def _render_court_selfcheck(trade_date: date_type) -> list[str]:
    """庭自评页(`src/fetch/court_selfcheck.py` · 0-LLM 只读)· 连库失败也拉红,不静默."""
    from src.fetch.court_selfcheck import COURT_SELFCHECK_HEAD, render_court_selfcheck

    try:
        with db_session() as conn:
            return render_court_selfcheck(conn, trade_date)
    except Exception as e:  # noqa: BLE001 · 本页失败不反噬整包
        logger.warning(f"court_selfcheck · 连库失败 · {type(e).__name__}: {e!s:.100}")
        return [COURT_SELFCHECK_HEAD, f"- 🔴 连库失败({type(e).__name__})⇒ 本页没算成", ""]


def _render_court_history(trade_date: date_type, candidate_codes: set[str]) -> list[str]:
    """ISSUE-0824D 读方 · 候选面(F0 ∪ 点火榜 ∪ 回踩窗 ∪ 本庭日预裁榜)每只票近 N 交易日庭的旧裁定。读失败拉红,不静默成「无旧裁定」."""
    codes = {str(c) for c in candidate_codes if c}
    note: str | None = None
    try:
        with db_session() as conn:
            try:  # 预裁榜(20:10 首班在建包之后 ⇒ 首渲为空,refresh 重渲带上)· 读不到只少一个来源
                codes |= {
                    str(r["code"])
                    for r in _ch_rows(
                        conn,
                        _SQL_COURT_PRERANK_PAGE,
                        {
                            "cd": trade_date.isoformat(),
                            "prefix": f"court_prerank:{trade_date.isoformat()}:%",
                        },
                    )
                }
            except Exception as e:  # noqa: BLE001
                note = f"⚠️ 预裁榜读取失败({type(e).__name__})⇒ 本页候选只含 F0 ∪ 点火榜 ∪ 回踩窗"
                logger.warning(f"court_history · 预裁榜读取失败 · {type(e).__name__}: {e!s:.100}")
            win = court_history_window(conn, trade_date)
            if win is None:
                return [
                    COURT_HISTORY_HEAD,
                    "- 🔴 交易日历读不到 / 不足窗长 ⇒ 窗口判不出(**不是「候选无旧裁定」**)· 直查 `query_decisions(stock_code=…)`",
                    "",
                ]
            lo, hi, first = win
            hist = load_court_history(conn, codes, lo, hi)
            names = (
                {
                    str(r["code"]): str(r.get("name") or "")
                    for r in _ch_rows(conn, _SQL_COURT_HISTORY_NAMES, {"codes": sorted(hist)})
                }
                if hist
                else {}
            )
    except Exception as e:  # noqa: BLE001 · 页内拉红不阻断整包
        logger.error(f"court_history_failed · {type(e).__name__}: {e!s:.200}")
        return [
            COURT_HISTORY_HEAD,
            f"- 🔴 读取失败({type(e).__name__}: {e!s:.100})—— **不是「候选无旧裁定」** · 直查 `query_decisions(stock_code=…)`",
            "",
        ]
    return render_court_history_lines(
        hist, n_candidates=len(codes), first_td=first, t=trade_date, names=names, extra_note=note
    )


def _render_cluster_leads(trade_date: date_type, top_n: int = 5) -> list[str]:
    """新簇立项线索 top-N(`ignition_cluster_leads` 按 `lead_score`)· DEC-217 同批接线.

    ## 为什么这一页存在

    该表每交易日产 ~300 行(全表 1,241 行),而全仓 `FROM ignition_cluster_leads`
    **只命中它自己的生产者** ⇒ **零消费方**(`pending_work#357` ①)。
    设计意图写在 `f0_nomination` 的注释里:给研判场「≤3/晚 新簇立项线索」——
    **意图有、产出有、通道没有**,于是它躺了下来。

    ## 为什么 top-5 而不是全量(DEC-227 前是 top-3)

    设计意图原写 ≤3/晚(研判场新簇立项位);DEC-227 起庭也读,放宽到 5。全量 300 行进证据包 = 拿注意力换信息量,
    而**注意力是本系统最稀缺的资源**(铁律 N 引的 ETH Zurich 实证:
    被动上下文本身会通过注意力稀释拉低性能)。按 `lead_score` 取前 3 是**排序**不是**过滤**——
    完整表随时可查,这里只负责让它每天被看见一次。

    🔴 **只摆读数不给结论**:`ignite_ratio` / `specificity` / `lead_score` 原样带出,
    「这个簇值不值得立项」归研判场。
    """
    lines = [
        f"## 方向外机械点火簇 · 新簇立项线索 top-{top_n}(按 `lead_score` · **摆读数不给结论** · "
        "**DEC-227 起裁决庭也读:上桌成员 = 候选面第三项**)"
    ]
    scout_rows: list[dict[str, Any]] = []
    t1_ok: set[str] | None = None
    names_map: dict[str, str] = {}
    pct10: dict[str, float] = {}
    rf_map: dict[str, Any] = {}
    try:
        with db_session() as conn, conn.cursor() as cur:
            # 🔴 `#620`(A4):同两只票常挂在几个概念上 ⇒ 多取 top_n×5 行再去重,并入的簇不另占席位
            from src.fetch.ignition_cluster_leads import dedup_cluster_rows

            rows = dedup_cluster_rows(
                [
                    dict(r)
                    for r in cur.execute(
                        "SELECT concept_code, concept_name, n_members, n_ignited, ignite_ratio, "
                        "       specificity, lead_score, in_active_direction, in_direction_basis, "
                        "       hit_codes, all_member_codes "
                        "FROM ignition_cluster_leads WHERE trade_date=%s "
                        "ORDER BY lead_score DESC NULLS LAST LIMIT %s",
                        (trade_date, top_n * 5),
                    ).fetchall()
                ],
                top_n,
            )
            # 🔴 2026-10-04 全链演练修复项 3(`#806`):非交易庭日(周日 / 长假末夜)簇行与入池表按**庭日**写,
            #    而涨停表 `limit_list_daily` / T1 资格表 `t1_qualifier_daily` 只有**交易日**行
            #    ⇒ 按庭日查恒空 ⇒「当日真涨停」全印 0(10-03 庭日 5 簇实为 2/2/3/2/5)、T1 资格全空
            #    —— 庭按 0 读会把点火最猛的簇判成零点火。⇒ 这两张表按数据日(≤ 庭日的最近交易日)取。
            d_data = trade_date
            try:
                _dd = cur.execute(
                    "SELECT max(trade_date) AS d FROM trade_calendar "
                    "WHERE is_trading_day AND trade_date <= %s",
                    (trade_date,),
                ).fetchone()
                if _dd and _dd["d"]:
                    d_data = _dd["d"]
            except Exception as e:  # noqa: BLE001 · 读不到日历 = 退回庭日(交易日夜两者相同)
                logger.warning(f"簇页 · 数据日读取失败(退回庭日)· {type(e).__name__}: {e}")
            if d_data != trade_date:
                lines.append(
                    f"- 📅 庭日 {trade_date} 非交易日 ⇒ `当日真涨停` / T1 资格按数据日 **{d_data}** 取"
                )
            # DEC-227 · 上桌成员四列(T1 资格 / 红旗 hard / 10d 涨幅 / 名字)+ scout 台账并列 —— 各自兜底
            _all_codes = sorted({str(c) for r in rows for c in (r.get("hit_union") or [])})
            if _all_codes:
                try:
                    names_map = {
                        str(r["code"]): str(r["name"] or "")
                        for r in cur.execute(
                            "SELECT code, name FROM stocks WHERE code = ANY(%s)", (_all_codes,)
                        ).fetchall()
                    }
                except Exception as e:  # noqa: BLE001
                    logger.warning(f"簇页 · 名字读取失败 · {type(e).__name__}: {e}")
                try:
                    t1_ok = {
                        str(r["code"])
                        for r in cur.execute(
                            "SELECT code FROM t1_qualifier_daily WHERE trade_date=%s AND qualified "
                            "AND code = ANY(%s)",
                            (d_data, _all_codes),
                        ).fetchall()
                    }
                except Exception as e:  # noqa: BLE001
                    logger.warning(f"簇页 · T1 资格读取失败 · {type(e).__name__}: {e}")
                try:
                    for r in cur.execute(
                        "WITH b AS (SELECT code, close, row_number() OVER (PARTITION BY code "
                        "ORDER BY trade_date DESC) rn FROM daily_quotes_qfq "
                        "WHERE code = ANY(%s) AND trade_date <= %s) "
                        "SELECT c.code, 100.0*(c.close/NULLIF(p.close,0)-1) AS pct "
                        "FROM b c JOIN b p ON p.code=c.code AND p.rn=11 WHERE c.rn=1",
                        (_all_codes, trade_date),
                    ).fetchall():
                        if r["pct"] is not None:
                            pct10[str(r["code"])] = float(r["pct"])
                except Exception as e:  # noqa: BLE001
                    logger.warning(f"簇页 · 10d 涨幅读取失败 · {type(e).__name__}: {e}")
                try:
                    from src.db.redflag_gate import read_redflags_bulk

                    rf_map = read_redflags_bulk(conn, _all_codes, today=trade_date)
                except Exception as e:  # noqa: BLE001
                    logger.warning(f"簇页 · 红旗读取失败 · {type(e).__name__}: {e}")
            try:
                scout_rows = [
                    dict(r)
                    for r in cur.execute(
                        "SELECT DISTINCT ON (concept_key) concept_key, eval_date, source_task, "
                        "       streak_evals, verdict, left(verdict_reason, 140) AS reason "
                        "FROM mainline_scout_ledger WHERE eval_date >= %s::date - 45 "
                        "ORDER BY concept_key, eval_date DESC",
                        (trade_date,),
                    ).fetchall()
                ]
            except Exception as e:  # noqa: BLE001
                logger.warning(f"簇页 · scout 台账读取失败 · {type(e).__name__}: {e}")
            try:
                src_map: dict[str, str] | None = {
                    str(r["code"]): str(r["sources"] or "")
                    for r in cur.execute(
                        "SELECT code, sources FROM shortlist_daily WHERE trade_date=%s",
                        (trade_date,),
                    ).fetchall()
                }
            except Exception as e:  # noqa: BLE001
                logger.warning(f"新簇页 · shortlist 来源读取失败 · {type(e).__name__}: {e}")
                src_map = None
            try:
                limit_up: set[str] | None = {
                    str(r["code"])
                    for r in cur.execute(
                        "SELECT code FROM limit_list_daily "
                        "WHERE trade_date=%s AND limit_status='U'",
                        (d_data,),
                    ).fetchall()
                }
                # 全市场一只涨停都没有 ≈ 涨停表当日未落库 ⇒ 印 n/a,不印 0(「没查到」≠「没涨停」)
                if not limit_up:
                    logger.warning(f"新簇页 · limit_list_daily @{d_data} 零涨停行(疑未落库)⇒ n/a")
                    limit_up = None
            except Exception as e:  # noqa: BLE001
                logger.warning(f"新簇页 · limit_list_daily 读取失败 · {type(e).__name__}: {e}")
                limit_up = None
    except Exception as e:  # noqa: BLE001 · 本页失败不阻断证据包主体
        logger.warning(f"evidence_pack_render · 新簇页失败 · {type(e).__name__}: {e}")
        return [*lines, "(新簇页读取失败 · 不阻断主体 · **这不等于「今天没有新簇」**)"]
    if not rows:
        return [
            *lines,
            f"(@{trade_date} 无 `ignition_cluster_leads` 行 —— 20:05 那班没跑或零命中,"
            "**不等于今天没有新簇**)",
        ]

    def _n(v: Any, spec: str) -> str:
        # 🔴 NULL 与 0 必须分得开 —— 「点火率 0.0%」和「算不出来」是两件事
        return format(float(v), spec) if v is not None else "n/a"

    for r in rows:
        codes = r.get("hit_codes") or []
        head = f"- **{r['concept_name']}**(`{r['concept_code']}`)"
        if r.get("in_active_direction"):
            # `in_direction_basis`(0240)说明**凭什么**算覆盖 —— 印出来才看得见
            # 「名窄码宽」的映射(如整行业码 881263.TI 一挂就吃掉 61 只票)· `#496`
            _b = r.get("in_direction_basis")
            head += f" · 已在方向 `{r['in_active_direction']}` 内" + (f"(凭 {_b})" if _b else "")
        else:
            # 🔴 DEC-220 起判据是 `status <> 'retired'`(含 `parked`),不是 `status = 'active'` ——
            #   旧文案写「不在任何 **active** 方向内」会让读的人以为 parked 的方向不算数,
            #   而 parked 的语义是「论点没死、只是这周排不进前 10」= **已经认识的**。
            head += " · **不在任何已知方向内**(`active` ∪ `parked` · 新簇候选)"
            _rb = str(r.get("in_direction_basis") or "")
            if _rb.startswith("retired_hint:"):
                # `#719`:成员里有近期退役方向的 key_stock —— 认识过又放弃的,立项前先读那条方向的退役理由
                head += f" · ⚠️ **曾属退役方向** `{_rb[len('retired_hint:') :]}`(立项前读其退役理由,别当新发现)"
        lines.append(head)
        # 🔴 三态,不是两态:「不在当日 shortlist」= **不知道**,不许并进「其余来源」——
        #   那等于把「没查到」说成「查过了不是涨停」(本文件对 n/a vs 0 的一贯口径)。
        if src_map is None:
            split = "**涨停结构入池 n/a** / 其余来源 n/a · ⚠️ shortlist 读取失败,不是「没有」"
        else:
            n_u = sum(1 for c in codes if "涨停结构" in src_map.get(str(c), ""))
            n_unknown = sum(1 for c in codes if str(c) not in src_map)
            n_other = len(codes) - n_u - n_unknown
            split = f"**涨停结构入池 {n_u}** / 其余来源 {n_other}"
            if n_unknown:
                split += f" / 未知 {n_unknown}(不在当日 shortlist)"
        # 当日**真**涨停:直取 `limit_list_daily`,与入池来源分类是两件事(`#495`)
        if limit_up is None:
            real_u = "**当日真涨停 n/a**(⚠️ 涨停表读取失败或数据日未落库,不是「今天没涨停」)"
        else:
            real_u = f"**当日真涨停 {sum(1 for c in codes if str(c) in limit_up)}**"
        lines.append(
            f"  · 成员 {r['n_members']} · 入池 {r['n_ignited']}"
            f"({split}) · {real_u} · "
            f"入池率 {_n(r.get('ignite_ratio'), '.1%')} · 特异度 {_n(r.get('specificity'), '.2f')} · "
            f"lead_score **{_n(r.get('lead_score'), '.3f')}**"
        )
        if codes:
            # `hit_codes` = 入池码(0249 起 · 旧列 `member_codes` 名为成员实为入池码,已停写)
            lines.append(f"  · 入池码:{'、'.join(map(str, list(codes)[:10]))}")
        _merged = r.get("merged") or []
        if _merged:
            # `#620`:并入的簇不另占席位 · 分不叠加(分只属于它自己那个簇)· 入池码并进上桌成员池
            lines.append(
                f"  · **并入 {len(_merged)} 簇**(不另占席位 · 分不叠加):"
                + " ‖ ".join(
                    f"{m.get('concept_name')}(`{m.get('concept_code')}` · {m.get('reason')} · "
                    f"lead_score {_n(m.get('lead_score'), '.3f')})"
                    for m in _merged
                )
                + f" · 入池并集 {len(r.get('hit_union') or [])} 只"
            )
        _seats = r.get("seat_codes") or []
        if _seats:
            # DEC-227 · 上桌成员(≤5)· 四列摆全:T1 资格 / 红旗 hard / 10d 涨幅 / 名字 —— 庭据此答统一性
            # `#701` · 顺序 = 20:12 写库时按当日强度排(真涨停 → 当日涨幅 → 代码),不再按代码序截断
            lines.append(
                "  · **上桌成员(候选面第三项 · ≤5 · 按当日强度排:真涨停 → 当日涨幅)**:"
                + " ‖ ".join(
                    _cluster_member_cell(str(c), names_map, t1_ok, rf_map, pct10) for c in _seats
                )
            )
        _all = [str(c) for c in (r.get("all_member_codes") or [])]
        if _all:
            # `#566` ②:全体成员名单落库即丢 ⇒ 新簇立项位没法逐只真核;0249 起写库时存下 20:12 那一刻的快照
            _cap = 60
            lines.append(
                f"  · 全体成员(20:12 快照 · {len(_all)} 只):{'、'.join(_all[:_cap])}"
                + (
                    f" …另 {len(_all) - _cap} 只(全名单 PG `ignition_cluster_leads.all_member_codes`)"
                    if len(_all) > _cap
                    else ""
                )
            )
    lines.append(
        "  · 🔴 **口径**:`入池` = `shortlist_daily` 四类来源之一(涨停结构 / 点火席 / "
        "LHB聚焦 / 足迹)· **不等于「今天涨停了这么多只」**;`lead_score` 与 `入池率` "
        "的分子仍是四类合计(**只拆显示、未重算权重** · `pending_work #465`)。"
        "`涨停结构入池` 数的是**入池来源分类**(该票是靠哪一类进的池),"
        "`当日真涨停` 直取 `limit_list_daily.limit_status='U'` —— "
        "**两栏问的是两件事,别互相当代理**(`pending_work #495`:2026-09-08 尿素簇"
        "前者 0 而后者 5,照前者读会把当日点火最猛的簇判成「零点火」而不立项)。"
        "要按真涨停重排,读 `当日真涨停` 那一栏自己算。"
        f"🔴 **去重**(`#620`):按 `lead_score` 取前 {top_n * 5} 行,后簇入池码 ≥50% 已在前簇桌上、"
        "或与前簇同属一条已知方向 ⇒ **并入**前簇(不另占席位 · 分不叠加 · 上桌成员并集仍 ≤5)。"
    )
    # DEC-227 · 研究层已判过的簇并列 —— 庭据此答「互斥」:今天的簇证据与 scout 裁定理由冲突否
    if scout_rows:
        lines.append(
            f"- **研究层已判过的簇(`mainline_scout_ledger` 近 45 天 · {len(scout_rows)} 键 · 判互斥用)**:"
        )
        for r in scout_rows[:14]:
            lines.append(
                f"  · `{r.get('concept_key')}` · **{r.get('verdict')}** @{r.get('eval_date')} "
                f"(第 {r.get('streak_evals')} 档 · {r.get('source_task')}):{str(r.get('reason') or '')}…"
            )
    else:
        lines.append(
            "- 研究层近 45 天无 scout 裁定行(或读取失败 · 见日志)—— 互斥那一问按「无既有裁定」答"
        )
    lines.append(
        "- 🔴 **庭对每簇必答(DEC-227 · 2026-09-11用户拍板)**:①统一性 —— 簇内多票同向 · 资金 · 催化是否讲同一件事;"
        "②互斥 —— 与上面 scout 裁定的理由冲突否(冲突 = 今日证据推翻了它,写出来);⇒ 三选一:**建议研判场立项** / "
        "**直接上桌裁**(与方向内票同规:红旗 hard 命中不得下注 · D0 段位必答 · 只有 `distribute` 禁新买〔DEC-287 E-1〕· 闸门 15 `T≤10`)/ "
        "**不动写理由**。上桌成员计入候选面(N3 机械核按三项之并)。不给证据 = 证据缺失,与预注册同病 —— 这一页不再是研判场专属。"
    )
    return lines


def _cluster_member_cell(
    code: str,
    names: dict[str, str],
    t1_ok: set[str] | None,
    rf_map: dict[str, Any],
    pct10: dict[str, float],
) -> str:
    """簇页上桌成员一格(纯函数 · DEC-227)—— 四列缺一分开说(n/a ≠ ✗)."""
    t1 = "T1 n/a" if t1_ok is None else ("T1✓" if code in t1_ok else "T1–")
    ro = rf_map.get(code)
    if ro is None:
        rf = "红旗 n/a"
    else:
        st = getattr(ro, "status", None)
        if st != "ok":
            rf = f"红旗 {st or 'n/a'}"
        else:
            _hard = [
                r
                for r in (getattr(ro, "rows", None) or [])
                if r.get("severity") == "hard" and r.get("state") in ("flag", "no_data")
            ]
            rf = (
                "红旗✓"
                if not _hard
                else f"红旗✗({'/'.join(str(r.get('flag_id')) for r in _hard[:2])})"
            )
    p10 = pct10.get(code)
    p_txt = f"10d {p10:+.1f}%" if p10 is not None else "10d n/a"
    return f"{code} {names.get(code, '')} · {t1} · {rf} · {p_txt}"


def _render_ignition_annex(
    qrows: list[dict[str, Any]],
    *,
    read_failed: bool = False,
    readings: dict[str, Any] | None = None,
) -> list[str]:
    """点火席附表(DEC-199 · t1 快道)· 直入类逐票 + theme_news 按题材聚合.

    只摆事实不打分(分是判断归庭 · 判读要点六条在 daily_council spec t1 席)。
    🔴 A4(2026-09-17):市值印「总市值」(F0 印的是流通 · `#576` ⑥);获利 / 筹宽 / 户数**跟 D0 读数同源**
    (`readings` · F0 行已印同一组数)—— 基因表那三列内容是 T−1、户数是单步差,附表另印一份就是同票两个数。
    不在 F0 的行(资格✗)没有 D0 读数 ⇒ 退基因表并标 `基因表@日期`。
    今日无点火 = 一行如实(D8.5 缺位分级:空是信息不是故障);
    读取失败 ≠ 无点火(留白≠中性)—— 两种语义分开渲染,庭按需 PG 直查兜底。
    """
    lines: list[str] = ["## 点火席附表(t1 快道 · DEC-199 · 双源:sector_spike ∪ catalyst feed)"]
    if read_failed:
        lines.append(
            "- ⚠️ 点火席读取失败(见 build 日志)—— **不是「今日无点火」**;"
            "t1 席判读走 `query_t1_qualifier` 直查兜底"
        )
        lines.append("")
        return lines
    if not qrows:
        lines.append("- 今日无点火事件(双源均无行 · 如实)")
        lines.append("")
        return lines

    def _gene_txt(q: dict[str, Any]) -> str:
        g = q.get("gene") or {}
        if not g:
            return "基因缺位"
        neg = g.get("negative_flags") or {}
        neg_hits = [k for k, v in neg.items() if v is True]
        parts = []
        if g.get("mcap_yi") is not None:
            parts.append(f"总市值{g['mcap_yi']:.0f}亿")
        rd = (readings or {}).get(str(q.get("code")))
        if rd is not None:
            if rd.winner_rate is not None:
                parts.append(f"获利{rd.winner_rate:.0f}%")
            if rd.chip_width_pct is not None:
                parts.append(f"筹宽{rd.chip_width_pct:.0f}%")
            _ht = format_holders_trend(
                rd.holders_trend_pct, rd.holders_base_date, rd.holders_date, rd.holders_span_days
            )
            if _ht:
                parts.append(_ht)
        else:
            _gd = g.get("gene_date")
            _mark = f"(基因表@{str(_gd)[5:10]} · 筹码内容 T−1)" if _gd else "(基因表)"
            if g.get("winner_rate") is not None:
                parts.append(f"获利{g['winner_rate']:.0f}%")
            if g.get("chip_range_pct") is not None:
                parts.append(f"筹宽{g['chip_range_pct'] * 100:.0f}%")
            if g.get("holders_chg_pct") is not None:
                parts.append(f"户数趋势{g['holders_chg_pct']:+.1f}%")
            if len(parts) > (1 if g.get("mcap_yi") is not None else 0):
                parts.append(_mark)
        parts.append("负面:" + ("+".join(neg_hits) if neg_hits else "净"))
        return " ".join(parts)

    direct = [q for q in qrows if str(q.get("ignition_kind")) != "theme_news"]
    themed = [q for q in qrows if str(q.get("ignition_kind")) == "theme_news"]
    if direct:
        lines.append("| code | name | 点火 | 板数 | 首封 | 相位rt | 资格 | 基因事实 |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for q in direct:
            lines.append(
                f"| {q['code']} | {q.get('name') or '—'} | {q['ignition_kind']}"
                f"{('·' + str(q.get('theme_key'))) if q.get('theme_key') else ''} "
                f"| {q.get('boards') or '—'} | {q.get('first_limit_time') or '—'} "
                f"| {q.get('phase_rt') or '—'} | {'✓' if q.get('qualified') else '✗'} "
                f"| {_gene_txt(q)} |"
            )
    if themed:
        by_theme: dict[str, list[dict[str, Any]]] = {}
        for q in themed:
            by_theme.setdefault(str(q.get("theme_key") or "?"), []).append(q)
        lines.append("")
        lines.append("**题材反查成员(theme_news · 新闻是点火原因,基因是选择标准,判断在庭)**:")
        for theme, members in sorted(by_theme.items()):
            ok = [m for m in members if m.get("qualified")]
            codes_txt = " ".join(str(m["code"]) for m in ok)
            lines.append(
                f"- 「{theme}」qualified {len(ok)}/{len(members)} 只:{codes_txt or '—'}"
                f"(基因事实按需查 `t1_gene_daily` / qualifier 行)"
            )
    lines.append(
        "- 判读:六条要点见 daily_council spec t1 席(鱼头纪律 / 上午封板优先 / 强封警惕 / "
        "市值找候选不加分 / 筹码当画像 · 🔴 DEC-212 §1.5 起**相位不再折半仓位**,五相只是显示标签);资格✗ = 负面清单命中或基因缺位,"
        "闸门 18 会拦,**不必裁**。"
    )
    lines.append("")
    return lines


_SQL_HOLDING_PHASE = """
SELECT DISTINCT ON (h.code) h.code, h.name, d.cycle_phase, d.decision_date, d.task_id
FROM holdings h
LEFT JOIN decisions d
  ON d.stock_code = h.code AND d.voided_at IS NULL AND d.cycle_phase IS NOT NULL
WHERE h.closed_at IS NULL
ORDER BY h.code, d.decision_date DESC NULLS LAST, d.created_at DESC NULLS LAST
"""


def _render_driver_exposure(trade_date: date_type, candidates: list[str]) -> list[str]:
    """主驱动 + 敞口组页(DEC-289 W1 / W4 · 只印不拦 · A 类底线不变).

    持仓按现权重、今晚候选按 0% 进同一张并组(主驱动相同 ∨ 20 日两两超额收益 ρ ≥ 0.5 · 各减全 A 等权)⇒ 庭看得见「这只候选与哪几仓是同一个风险源」;
    读口 `analytics.main_driver.render_*` 永不向这里抛(读失败印「没读成」)。
    """
    from src.analytics.main_driver import (
        holding_positions,
        render_exposure_lines,
        render_main_driver_lines,
    )

    out = [
        "## 主驱动 · 敞口组(DEC-289 W1 / W4 · 只印读数不拦 · 同一线 = 缝合主线 ∪ 主驱动相同)",
    ]
    try:
        with db_session() as conn:
            hw = holding_positions(conn, trade_date)
            held = {c for c, _ in hw}
            cands = [c for c in candidates if c not in held][:40]
            drv = render_main_driver_lines(conn, trade_date, [c for c, _ in hw] + cands)
            exp = render_exposure_lines(conn, trade_date, hw + [(c, 0.0) for c in cands])
    except Exception as e:  # noqa: BLE001 · 页不许被一块读数打塌
        logger.warning(
            f"evidence_pack_render · 主驱动 / 敞口页失败 · {type(e).__name__}: {e!s:.120}"
        )
        return [*out, f"- —(读取失败 {type(e).__name__} · 如实缺位)"]
    out += [f"- {x}" for x in drv] or ["- —(无持仓也无候选)"]
    if exp:
        out.append("- **敞口组**(持仓按现权重 · 候选按 0% 计 · 今晚还没裁):")
        out += [f"  - {x}" for x in exp]
    out.append(
        "- 读法:同一敞口组 = 同一个风险源(主驱动相同或 20 日超额收益联动 ≥0.5 · 扣掉大盘同涨同跌)· 组合计仓位只印不拦;"
        "主驱动 ρ / β 是超额口径的弹性读数(板块跑赢大盘 1% 票跑赢 β 个点),不是闸。"
    )
    # 🔴 DEC-289 P7-1 / W6 · 一致看多形态 + 失效信号 ⓐ~ⓔ(持仓 + 今晚候选 · 带同形态校准徽章 W7)
    try:
        from src.fetch.consensus_job import render_consensus_lines

        with db_session() as conn:
            cons = render_consensus_lines(conn, trade_date, [c for c, _ in hw] + cands)
    except Exception as e:  # noqa: BLE001 · 读数块失败不毁页
        logger.warning(f"evidence_pack_render · 一致看多块失败 · {type(e).__name__}: {e!s:.120}")
        cons = [f"一致看多块没读成({type(e).__name__})· 没读成 ≠ 没有读数"]
    if cons:
        out.append("")
        out.append(
            "### 一致看多形态 · 失效信号(DEC-289 P7-1 · 庭 S1 / 段 B 必答形态 · 失效一条警示 / 两条离场)"
        )
        out += [f"- {x}" for x in cons]
        out.append(
            "- 读法:`lock` 锁仓 / `absorb` 承接 是买法(⑤ / ⑥),不是「已经涨多了」;「同类历史 T+5 超额」徽章 = 群体基率,"
            f"{BASE_RATE_BACKGROUND_TAG}(进首笔与止损 · 不单独构成买 / 不买 · DEC-316),不是闸"
            "· 三栏(全期 · 近 20 / 60 日 · 同市况〔强 / 震荡 / 弱〕)× 均值 / 中位 / 右尾:**近期 / 同市况栏只看方向,和全样本冲突时以全样本校正 t 为准**(DEC-309 · 样本量读「独立 N 日」不读行数 · t 为空 = 样本不足只报方向),"
            "中位为负而右尾高 = 多数小亏少数大赚(看止损与仓位,不是不买)"
        )
    return out


def _research_scorecard_lines(trade_date: date_type) -> list[str]:
    """研究层记分一行(2026-10-18 · 研究预判机器账 `research_call_ledger` · 只是量尺不改权重 · DEC-226).

    研判场与庭每晚读同一本账:研究层的最强票 / 主攻线 / PREDICT / 挂研究链的买入,过去 60 天跑赢对照几成 ——
    据它决定「研究层这句话今晚该信几分」是你的判断,机器不打折任何东西。读不到如实拉红(表未迁 / 读失败 ≠ 没有判断)。
    """
    head = "## 研究层记分(机器账 `query_research_scorecard` · 只是量尺 · 不改任何权重 · 2026-10-18)"
    try:
        from src.fetch.research_call_ledger import scorecard, scorecard_line

        with db_session() as conn:
            card = scorecard(conn, trade_date)
    except Exception as e:  # noqa: BLE001 · 表未迁 / 读失败只少这一行
        logger.warning(f"evidence_pack_render · 研究记分读取失败 · {type(e).__name__}: {e!s:.120}")
        return [head, f"- 🔴 研究记分没读成({type(e).__name__})· 如实缺位,勿当作「研究层没有判断」"]
    return [
        head,
        f"- {scorecard_line(card)}",
        "- 读法:最强票对同链其余成员 · 主攻线 / 庭买入对全 A 中位 · PREDICT 按自带方向;n 小时只读方向 —— "
        "研判场写四价 / 主攻、庭引用研究链结论时,可据此说明「研究层这类判断近来准不准」",
    ]


_SQL_HOLDING_CODES = """
SELECT code, name FROM holdings
WHERE closed_at IS NULL AND account_id = 'main' AND COALESCE(direction, 'long') = 'long'
  AND COALESCE(quantity_shares, 0) > 0
ORDER BY code
"""


def _holding_research_lines(trade_date: date_type, *, root: Any = None) -> list[str]:
    """持仓 × 研究链页(2026-10-18 · `docs/audits/DESIGN-2026-10-18-research-to-trade.md` §6 A).

    每只持仓一行:在哪条研究链(active ∪ parked 方向的 key_stocks 口径)· 档位 / 生命周期 · 角色 · 研究目标价 · 分链文件指针,
    下挂研判场终稿写给它的 `HOLDING_NOTE`。两版:研判场开工前那版告诉普通位「本链有哪些持仓、今晚要写持仓提示」;
    研判场收工后重渲那版带上当夜提示 ⇒ 庭段 A 逐仓答 `holdings_scripts[].research_view`(写口对在链上的仓必收这一格)。
    读失败如实拉红,不当作「无覆盖」。
    """
    from src.db.research_view import research_line, research_view

    head = (
        "## 持仓 × 研究链(研判场 `HOLDING_NOTE` 的机器读方 · 段 A 在链上的仓必答 `research_view`:一致 / 冲突〔听谁的〕/ 今夜无研究判断 · "
        "不是闸 · 2026-10-18)"
    )
    try:
        with db_session() as conn, conn.cursor() as cur:
            hold = [dict(r) for r in cur.execute(_SQL_HOLDING_CODES).fetchall()]
            codes = [str(r["code"]) for r in hold]
            view = research_view(conn, codes, trade_date, root=root) if codes else {}
    except Exception as e:  # noqa: BLE001
        logger.warning(f"evidence_pack_render · 持仓研究链页读取失败 · {type(e).__name__}: {e}")
        return [head, f"- 🔴 读取失败 {type(e).__name__} · 如实缺位,勿当作「研究层无覆盖」"]
    if not hold:
        return [head, "- —(无 active 持仓 · 如实)"]
    any_view = next(iter(view.values()), {}) if view else {}
    fday = any_view.get("mr_final_day")
    if fday == trade_date.isoformat():
        out = [head, f"- 研判场终稿:{fday} ✅ 今夜(下面的持仓提示是今夜的)"]
    else:
        out = [
            head,
            f"- 研判场终稿:🕗 今夜还没收工 · 下面的持仓提示取自上一份({fday or '无'})· "
            "**普通位:本链 key_stocks 里有下面标「在链上」的仓 ⇒ 分链文件与终稿各落一行 "
            "`HOLDING_NOTE: <direction_key> · <码 名> · <本链今夜结论对这只仓意味着什么>`**;研判场收工后本页重渲成今夜版",
        ]
    names = {str(r["code"]): str(r.get("name") or "") for r in hold}
    for c in codes:
        v = view.get(c) or {}
        line = f"- **{c}** {names.get(c, '')} · {research_line(c, v)}"
        dirs = v.get("directions") or []
        seats = [f"`{d['seat']['path']}`({d['seat']['court_day']})" for d in dirs if d.get("seat")]
        if dirs:
            line += " · 在链上" + (f" · 分链 {' / '.join(seats)}" if seats else " · 分链文件缺")
        out.append(line)
        notes = v.get("holding_notes") or []
        for n in notes:
            out.append(
                f"  - 📝 研判场持仓提示({n['direction_key']}):{n['note'] or '—(只写了码没写结论)'}"
            )
        if dirs and not notes:
            out.append(
                "  - ⚠️ 本链终稿里没有写给这只仓的 `HOLDING_NOTE` ⇒ 段 A 自读上面的分链文件(底稿核对 · kill · 三答 · 预判核对)再答 research_view"
            )
    out.append(
        "- 读法:研究层是**判断的另一条路**,不是指令 —— 本仓剧本与它一致就写一致;打架就写哪条读数打架、本仓剧本听谁的(`follows`)。"
        "不在任何研究链的仓写「无覆盖」不必答。"
    )
    return out


def _holding_cycle_lines(trade_date: date_type, readings: dict[str, Any]) -> list[str]:
    """持仓主力周期读数段(DEC-218 D0 · 2026-09-04)· 每仓一行:昨夜段 + 读数行.

    段 A 持仓法庭**每仓先答 `cycle_phase`**(派发段必出终态 · 第五类离场证据 `distribution` 归步 10);
    这里把「上一次判的段」与「今晚的读数」并排摆,让「段还成不成立」是对着读数答的。
    0 仓 / 读失败也如实印一行(缺位可见 ≠ 无持仓)。
    """
    out = ["## 持仓主力周期读数(DEC-218 D0 · 段 A 每仓必答 `cycle_phase` + 依据 ≥2 条 · 只摆读数)"]
    headwinds: dict[str, str] = {}
    try:
        with db_session() as conn, conn.cursor() as cur:
            rows = [dict(r) for r in cur.execute(_SQL_HOLDING_PHASE).fetchall()]
            # DEC-270 ③ 风格逆风必答(量能缩量持续 ∧ 行业公募超配 ≥1.5×)· 读不到不施(helper 内 warning)
            from src.analytics.style_headwind import headwind_for, headwind_line

            for r in rows:
                h = headwind_for(conn, str(r["code"]))
                if h:
                    headwinds[str(r["code"])] = headwind_line(h)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"evidence_pack_render · 持仓周期段读取失败 · {type(e).__name__}: {e}")
        return [*out, f"- —(读取失败 {type(e).__name__} · 如实缺位,勿当作「无持仓」)"]
    if not rows:
        return [*out, "- —(无 active 持仓 · 如实)"]
    for r in rows:
        code = str(r["code"])
        rd = readings.get(code)
        line = rd.line() if rd is not None and hasattr(rd, "line") else "读数缺位"
        ph = r.get("cycle_phase")
        ph_txt = (
            f"{ph}(@{r.get('decision_date')} · {r.get('task_id') or '—'})"
            if ph
            else "**未判**(还没有任何一笔带 cycle_phase 的决策)"
        )
        out.append(f"- **{code}** {r.get('name') or ''} · 上次段:{ph_txt} · 读数:{line}")
        if code in headwinds:
            out.append(f"  - {headwinds[code]}")
    out.append(
        "- 读法:`distribute` ⇒ 持仓必出终态(兑现腿上移 / 减仓议案 · 不施资金腿);`early_markup` 维持,"
        "兑现腿照挂;`accumulate` / `unknown` 维持一句话。**段是你判的,读数只是依据。**"
    )
    return out


def _retire_due_line(
    key: str,
    due: Any,
    time_stop: date_type | None,
    streak: dict[str, Any] | None,
    trade_date: date_type,
) -> str:
    """方向页「去留到期」一行 · 纯函数(`#522` · 2026-09-10).

    `retire_review_due` 有**两个写方**:0-LLM `mark_retire_review_due`(D8 硬判据命中当天落)与
    研判场 `record_active_direction`(自定复核日)。原文案一律印「D8 硬判据 · 0-LLM 快照落的」,
    让今晚每个读到它的席位都以为机械层已经判过了 —— 台账 `#522` 实证:`nitrogen_fert_export_reset`
    立项当晚手写 `2026-09-12`,而快照 ebb_tail 连 4/10、time_stop 09-30,两条机械判据都没命中。
    ⇒ **不猜是谁写的**(表里没有写方列),只印判据现况,命中与否让事实说。
    ⚠️ `streak_capped_by_data` 为真时「没满阈值」**不构成**判据未命中的证据(`stage_streaks` 契约)。
    ⚠️ `streak_unknown`(最新快照缺行 / 交易日历没覆盖)同理:读不到 ≠ 没命中,不许印「不是 D8 硬判据命中」。
    连续数单位 = 交易日(`#668` · 周末快照行只判断没断、不计数)。
    """
    ts_hit = bool(time_stop and time_stop <= trade_date)
    eb_hit = bool(streak and streak.get("meets_threshold") and not streak.get("streak_unknown"))
    eb_unknown = not streak or bool(streak.get("streak_unknown"))
    if streak and not streak.get("streak_unknown"):
        eb = f"ebb_tail 连 {streak.get('streak_days', 0)}/{streak.get('threshold')} td"
        if streak.get("streak_capped_by_data"):
            eb += f"(快照表仅 {streak.get('total_days')} 个交易日 · 判不出是否已满)"
    elif streak:
        eb = (
            "ebb_tail 连续数读不到("
            + (
                "交易日历没覆盖到当日"
                if streak.get("calendar_covered") is False
                else f"最新快照缺这条链的行 · 截至前一快照日 {streak.get('streak_days_prior_day', 0)} td"
            )
            + ")"
        )
    else:
        eb = "ebb_tail 连续数读不到"
    facts = f"{eb} · time_stop {time_stop.isoformat() if time_stop else '—'}"
    if ts_hit or eb_hit:
        return (
            f"- 🔴 **{key} 去留判断到期 @{due}** —— **D8 硬判据命中**({facts})"
            " · 研判场今晚**必出去留判断**,不许「维持」带过;"
            "答完 `clear_fields=['retire_review_due']` 或 retire"
        )
    if eb_unknown:
        return (
            f"- 🟠 **{key} 去留复核日到期 @{due}** —— **D8 ebb_tail 判据今晚读不到**({facts})"
            " ⇒ 读不到 ≠ 没命中:先 `query_direction_stage(direction_key=...)` 现查连续数,"
            "再按期给出去留判断;答完 `clear_fields=['retire_review_due']` 或 retire"
        )
    return (
        f"- 🟠 **{key} 去留复核日到期 @{due}** —— **不是 D8 硬判据命中**(机械判据现况:{facts})"
        " ⇒ 这是研判场自定的复核日(或早先命中、之后连续已断)· 按期复核给出去留判断;"
        "答完 `clear_fields=['retire_review_due']` 或 retire"
    )


def _four_price_inputs(
    trade_date: date_type, rows: list[dict[str, Any]]
) -> tuple[dict[str, dict[str, date_type]], str | None, _fpr.RingScan | None, str | None]:
    """方向页四价读数两件的取数(ISSUE-0823C / 0816O)· 返 (披露, 披露失败, 同环分组, 同环失败).

    🔴 **各开独立会话、各自 try**:① 不毒化方向页主事务;② 一件失败只丢那一行,且失败原因随返回值
    交给渲染方印出来(「没核成」≠「核了没有」)。
    """
    codes = sorted(
        {
            str(k.get("code"))
            for r in rows
            for k in (r.get("key_stocks") or [])
            if isinstance(k, dict) and k.get("code")
        }
    )
    disc: dict[str, dict[str, date_type]] = {}
    disc_err: str | None = None
    scan: _fpr.RingScan | None = None
    ring_err: str | None = None
    if not codes:
        return disc, None, _fpr.build_ring_scan(rows, {}, {}, fy_year=trade_date.year), None
    try:
        with db_session() as conn_d:
            disc = _fpr.read_latest_disclosures(conn_d, codes, trade_date)
    except Exception as e:  # noqa: BLE001 · 只丢「锚 vs 披露」一行
        disc_err = f"{type(e).__name__}: {e!s:.100}"
        logger.warning(f"evidence_pack_render · 方向页锚 vs 披露取数失败 · {disc_err}")
    try:
        with db_session() as conn_r:
            fwd, closes = _fpr.read_ring_inputs(conn_r, codes, trade_date)
        scan = _fpr.build_ring_scan(rows, fwd, closes, fy_year=trade_date.year)
    except Exception as e:  # noqa: BLE001 · 只丢「同环倍数」一块
        ring_err = f"{type(e).__name__}: {e!s:.100}"
        logger.warning(f"evidence_pack_render · 方向页同环倍数取数失败 · {ring_err}")
    return disc, disc_err, scan, ring_err


def _reverse_dcf_cell(ks: list[dict[str, Any]]) -> str:
    """G2(2026-10-07)· 方向内 reverse-DCF 乐观体检读数(机器算 `key_stocks[].reverse_dcf` · EPS_DUAL_COLUMN_SPEC §4.1)."""
    cells: list[dict[str, Any]] = [c for k in ks if isinstance(c := k.get("reverse_dcf"), dict)]
    judged = [c for c in cells if c.get("passed") is not None]
    if not judged:
        return ""
    fails = [
        f"{k.get('code')} {k['reverse_dcf'].get('gap_pct'):+.0f}%"
        for k in ks
        if isinstance(k.get("reverse_dcf"), dict) and k["reverse_dcf"].get("passed") is False
    ]
    return f" · reverse-DCF 未过 {len(fails)}/{len(judged)}" + (
        f"({' '.join(fails[:5])}{'…' if len(fails) > 5 else ''})" if fails else ""
    )


def _research_layer_lines(rows: list[dict[str, Any]]) -> list[str]:
    """DEC-263 批 6(2026-10-03)· 方向页逐方向「研究层」行:系统 EPS 覆盖格(E1 验收格 · ≥80% 达标)· 腿价来源 · 目标三源 · 画像行(E3).

    只摆读数:覆盖不达标印 🔴 并点名缺的码(研判场 / 周日正研当晚补 typed 或写 `system_eps_not_computable_reason`);
    目标低于现价(`below_price`)照印不藏 —— 那是「已透支」的读数;画像行来自 20:03 `research_layer_fill`,没写就说没写。
    """
    from src.analytics.research_layer import (
        EPS_COVERAGE_MIN_PCT,
        eps_coverage,
    )
    from src.core.capital_sponsor import capital_sponsor_line

    out = [
        f"- 🧭 **研究层(DEC-263 · 四价拆两层)**:腿价(甜点 / 确认)20:03 机器兜底必有(`mechanical` · 研判场改了标 `research`);"
        f"目标三源并排 `target_price_sources`(系统 EPS × 近 250 日有效 pe_ttm 中位 / 券商 90 日中位〔叙事上限〕/ 几何)· 目标低于现价照写标 `below_price`;"
        f"**系统 EPS 覆盖格 ≥{EPS_COVERAGE_MIN_PCT:.0f}% 达标**(typed 或 `system_eps_not_computable_reason` ∈ cyclical / loss / restructuring / data_gap)。"
    ]
    for r in rows:
        ks = [k for k in (r.get("key_stocks") or []) if isinstance(k, dict)]
        cov = eps_coverage(ks)
        mech = sum(
            1
            for k in ks
            for key in ("forward_sweet_price", "breakout_confirm_price")
            if k.get(f"{key}_source") == "mechanical"
        )
        below = [str(k.get("code")) for k in ks if k.get("below_price") is True]
        no_src = sum(1 for k in ks if not isinstance(k.get("target_price_sources"), dict))
        cov_txt = (
            f"{'🔴' if cov['ok'] is False else '✅'} 系统 EPS 覆盖 {cov['n_typed']}+{cov['n_reason']}/{cov['n_ks']}({cov['pct']}%)"
            + (
                f" 缺 {' '.join(cov['missing'][:6])}{'…' if len(cov['missing']) > 6 else ''}"
                if cov["missing"]
                else ""
            )
            if cov["n_ks"]
            else "系统 EPS 覆盖 —(无 key_stocks)"
        )
        out.append(
            f"  - **{r['direction_key']}** · {cov_txt} · 腿价机器兜底 {mech} 价"
            + (f" · ⚠️ 目标低于现价 {len(below)} 只({' '.join(below[:5])})" if below else "")
            + (f" · 目标三源未算 {no_src} 只(20:03 未跑)" if no_src and ks else "")
            + _source_drift_cell(ks)
            + _reverse_dcf_cell(ks)
            + f" · {capital_sponsor_line(r.get('capital_sponsor'))}"
        )
    return out


def _inst_inst_note(mk: dict[str, Any] | None) -> str:
    """市场级「其中机↔机 X%」(`#924` ③ · 与就绪包同一读口 `game_state_lines.inst_inst_note`)."""
    from src.fetch.game_state_lines import inst_inst_note

    return inst_inst_note(mk)


def _source_drift_cell(ks: list[dict[str, Any]]) -> str:
    """「目标价 ≠ 所标来源当晚值」一格(`#924` ② · 只印不闸 · 交研判场 / ICR 决定换不换)."""
    from src.analytics.research_layer import target_source_drift

    dr = target_source_drift(ks)
    if not dr:
        return ""
    body = " / ".join(
        f"{d['code']} {d['source']} {d['target']:g} vs 当晚 {d['now']:g}({d['pct'] * 100:+.0f}%)"
        for d in dr[:4]
    )
    return f" · ⚠️ 目标价 ≠ 所标来源当晚值 {len(dr)} 只({body}{'…' if len(dr) > 4 else ''} · RR 仍按目标价算)"


def _render_direction_page(
    trade_date: date_type, readings: dict[str, Any] | None = None
) -> list[str]:
    """方向信号页(机械摘要 · 段3 唯一读物)· 每方向 ≤3 行 + 未消化增量.

    DEC-218 D8 / D0 / D10(2026-09-04 · 步 9b)加四格:层级/周期段(`tier` / `cycle_phase`)·
    雷达(映射板块四态 · `sector_state.radar_cell`)· 方向级读数(成员人气均值 / 融资变化中位 ·
    `cycle_readings.direction_aggregate` 按 key_stocks)· 去留判断到期(`retire_review_due` 拉红)。
    `readings` = `build_shortlist` 已算的逐票读数(F0 面);缺的 key_stock 不算进方向级均值。
    """
    lines = [
        "## 方向信号页(active 方向机械摘要 · DEC-172 · 段3 读此页,不要拉方向库全文)",
    ]
    radar: dict[str, dict[str, Any]] = {}
    concept_names: dict[str, str] = {}
    radar_seen: dict[str, Any] = {}
    #: `#522`:D8 读侧(`stage_streaks`)—— 去留到期那一行要说清「机械判据现在命不命中」
    streaks: dict[str, dict[str, Any]] = {}
    try:
        with db_session() as conn, conn.cursor() as cur:
            rows = [dict(r) for r in cur.execute(_SQL_DIRECTIONS).fetchall()]
            # 雷达列取数(整页失败只丢这一列 · 不阻断方向页)
            try:
                from src.fetch.sector_state import radar_rows

                _codes = sorted(
                    {
                        str(ps.get("concept_code"))
                        for r in rows
                        for ps in (r.get("parallel_sectors") or [])
                        if isinstance(ps, dict) and ps.get("concept_code")
                    }
                )
                if _codes:
                    concept_names = {
                        str(x["ts_code"]): str(x["name"])
                        for x in cur.execute(_SQL_CONCEPT_NAMES, {"codes": _codes}).fetchall()
                    }
                    radar = radar_rows(cur, trade_date, names=list(concept_names.values()))
                    radar_seen = {
                        str(x["sector_name"]): x["d"]
                        for x in cur.execute(
                            _SQL_RADAR_SEEN, {"names": list(concept_names.values())}
                        ).fetchall()
                    }
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    f"evidence_pack_render · 方向页雷达列失败 · {type(e).__name__}: {e!s:.120}"
                )
            # 🔴 放在本块**最后**:它若抛错会让事务进 aborted 态,排在雷达前面就会连坐雷达列
            try:
                from src.fetch.direction_snapshot import stage_streaks

                streaks = {str(s["direction_key"]): s for s in stage_streaks(conn, trade_date)}
            except Exception as e:  # noqa: BLE001 · 读不到只丢「判据现况」这一句,不阻断方向页
                logger.warning(
                    f"evidence_pack_render · 方向页 D8 读侧失败 · {type(e).__name__}: {e!s:.120}"
                )
    except Exception as e:  # noqa: BLE001 · 方向页失败不阻断证据包主体
        logger.warning(f"evidence_pack_render · 方向页失败 · {type(e).__name__}: {e}")
        return [
            *lines,
            "(方向库读取失败 · 段3 降级走 query_active_directions(direction_keys=[...]))",
        ]
    if not rows:
        return [*lines, "(暂无 active 方向 · 非故障)"]
    # ⭐ AUDIT-2026-08-31 批3 A-10 · 名单轮换读数(**进了谁 / 出了谁**,只报事实不判好坏)
    try:
        from src.analytics.key_stock_rotation import rotation_lines

        with db_session() as conn2, conn2.cursor() as cur2:
            lines.extend(rotation_lines(cur2, trade_date))
        lines.append("")
    except Exception as e:  # noqa: BLE001 · 读数失败只丢这几行
        logger.warning(f"evidence_pack_render · 轮换读数失败 · {type(e).__name__}: {e!s:.120}")
    fut_cells = _upstream_futures_cells(trade_date)  # `#411` · 只对 `_DIRECTION_FUTURES` 里的方向
    spot_cells = _upstream_spot_cells(trade_date)  # `#949` · 只对 `DIRECTION_SPOT` 里的方向
    for _dk, _txt in spot_cells.items():
        fut_cells[_dk] = f"{fut_cells[_dk]}<br>{_txt}" if fut_cells.get(_dk) else _txt
    lines.append(
        "| 方向 | 权重 | 研究生命周期/主导 | **层级 · 和市场线的关系** | 时间止损 | 关键标的(四价:甜点/确认/目标/退出) "
        "| **雷达(映射板块 · 四态×连续日 · z分位·20d净额)** | **方向级读数(D0)** "
        "| **上游读数(期货 `#411` / 现货价 `#949` · 只对商品主线方向 · 只印数不进闸)** | 论点一句 |"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    delta_lines: list[str] = []
    # DEC-218 D8 · 去留判断到期(0-LLM 快照按硬判据落 · 研判场当晚必出去留判断,不许「维持」带过)
    due_lines: list[str] = []
    from src.analytics.cycle_readings import direction_aggregate, format_direction_aggregate

    # DEC-204 · 逐链维护缺格点名(不给默认值 —— 给了会把「没写」变成「看起来写了」,那更坏)
    unmaintained: list[str] = []
    # 批3 B3-4:四价时效戳汇总 —— 「检出了必须有读方」(DEC-173 §16)。
    # 段2 靠这一行知道哪些四价是 stale 的,而不是去读方向级 basis 里那句中文「沿用 08-05」。
    anchor_tot = anchor_stale_n = 0
    eps_typed_n = 0
    ks_total = ks_eps_typed_n = 0  # DEC-144 票级(2026-09-18)· 票级 system_eps_forward 覆盖计数
    # ⭐ ISSUE-0823C / 0816O(2026-09-18)· 四价读数两件(锚 vs 最新业绩披露 · 同环倍数一致性)
    #   取数在独立会话里(失败只丢各自那一行,且失败印出来)· **只印读数不设闸**(DEC-227)
    _disc, _disc_err, _ring_scan, _ring_err = _four_price_inputs(trade_date, rows)
    #: (code, 披露) —— 锚日早于最近一次业绩披露的 key_stock(全量,不止表里印的前 5 只)
    _disc_flagged: list[tuple[str, _fpr.AnchorDisclosure]] = []
    _disc_judgeable = _disc_no_stamp = _disc_no_price = 0

    def _disc_mark(k: dict[str, Any]) -> str:
        """逐 key_stock:计数 + 返卡面后缀(📢 / 空)· 锚日戳缺 / 四价全空 = 不可判(🕗 已计)."""
        nonlocal _disc_judgeable, _disc_no_stamp, _disc_no_price
        if _fpr.parse_date(k.get("anchor_as_of")) is None:
            _disc_no_stamp += 1
            return ""
        if not _fpr.has_any_price(k):
            _disc_no_price += 1
            return ""
        _disc_judgeable += 1
        if _disc_err:
            return ""
        _ad = _fpr.anchor_vs_disclosures(k.get("anchor_as_of"), _disc.get(str(k.get("code"))))
        if _ad is None:
            return ""
        _disc_flagged.append((str(k.get("code")), _ad))
        return _fpr.MARK_DISCLOSURE_AFTER_ANCHOR

    sweet_broken_n = 0  # 甜点在现价之上(支撑全破)的机器腿价 · 图例里印计数

    def _leg_px(k: dict[str, Any], key: str) -> str:
        """四价里的腿价格:值 + 来源标(DEC-263 · ⚙ = 20:03 机器兜底)+ 破位标(2026-10-03 升级质量复核).

        病:`sweet_fallback` 在三档支撑全在现价之上时取最低一档(`all_above_close`)—— 那是**已被跌破的支撑**,
        不是回踩到了甜点;依据句只住 `leg_price_basis`,方向页只印数字 ⇒ 庭看到「甜点 34.0 · 现价 32.83」会读成「已到甜点」。
        """
        nonlocal sweet_broken_n
        v = k.get(key, "—")
        basis = (
            str((k.get("leg_price_basis") or {}).get(key) or "")
            if isinstance(k.get("leg_price_basis"), dict)
            else ""
        )
        if key == "forward_sweet_price" and "below_all_supports" in basis:
            sweet_broken_n += 1  # 2026-10-03 起:三档 + 深两档全在现价之上 ⇒ 机器不填
            return "—⚙⚠破位"
        if k.get(f"{key}_source") != "mechanical":
            return f"{v}"
        if key == "forward_sweet_price" and ("all_above_close" in basis or "取更深一档" in basis):
            sweet_broken_n += 1
            return f"{v}⚙⚠破位"
        return f"{v}⚙"

    for r in rows:
        ks = r.get("key_stocks") or []
        ks_total += sum(1 for k in ks if isinstance(k, dict))
        ks_eps_typed_n += sum(
            1 for k in ks if isinstance(k, dict) and isinstance(k.get("system_eps_forward"), dict)
        )
        parts: list[str] = []
        for k in ks[:5]:
            if not isinstance(k, dict):
                continue
            st = anchor_state(k, trade_date)
            anchor_tot += 1
            if st["stale"]:
                anchor_stale_n += 1
            parts.append(
                f"{k.get('code', '?')}"
                f"({_leg_px(k, 'forward_sweet_price')}/{_leg_px(k, 'breakout_confirm_price')}"
                f"/{k.get('target_price', '—')}/{k.get('exit_price', '—')})"
                + ("🕗" if st["stale"] else "")
                + _disc_mark(k)
            )
        for k in ks[5:]:
            if isinstance(k, dict):
                anchor_tot += 1
                if anchor_state(k, trade_date)["stale"]:
                    anchor_stale_n += 1
                _disc_mark(k)
        if isinstance(r.get("valuation_anchor"), dict) and r["valuation_anchor"].get(
            "system_eps_forward"
        ):
            eps_typed_n += 1
        if len(ks) > 5:
            parts.append(f"…共{len(ks)}只")
        thesis = str(r.get("thesis") or "").replace("\n", " ")[:80]
        tsd = r.get("time_stop_date")
        # ⭐ DEC-204 · 相位/主导上表 + 缺格点名。
        # `dominant_force` 的 spec 原文是「判错方向比不判更坏」⇒ **绝不机械猜一个值**;
        # 机器只负责让「这条链没人维护」这件事**看得见**(载体换成机器面,判断仍归 LLM)。
        # 🔴 `pending_work #463`(2026-09-08 · **今晚研判场自己撞到并登记的**):
        #    缺格点名原来只印**人读标签**(如「playbook」),而写口参数叫 `campaign_type`
        #    ⇒ 子代理拿标签去 `record_active_direction` 找入参,**找不到**,
        #    于是判成「规则要求补的字段,工具层没有写口」并登记成缺陷(#463)。
        #    真相是**一个东西两个名字**(与本窗 `#383` job 名 / `#391` dc 源标签同族)。
        #    ⇒ 标签后面**带上真字段名**,让读的人一眼知道去写口找哪个参数。
        _miss = [
            (lab if lab == col else f"{lab}[{col}]")
            for col, lab in _V6_CHAIN_FIELDS
            if not r.get(col)
        ]
        # ⭐ AUDIT §1.7 · `key_stocks` 为空 = **这条链产不出任何买入候选**,却照常占研判场
        #    一个子代理席位。实测 @2026-08-30:12 条 active 链里 2 条如此
        #    (`precious_metals_chain` / `defense_military_chain`,且 `weight` 也是 NULL)。
        #    机器**不擅自 retire**(那是研究判断),只负责让它每晚出现在庭和研判场眼前。
        if not (r.get("key_stocks") or []):
            _miss.insert(0, "**key_stocks 空(产不出候选)**")
        if _miss:
            _age = ""
            _u = r.get("updated_at")
            if _u is not None:
                try:
                    _age = f" · 停 {(trade_date - _u.date()).days}d"
                except Exception:  # noqa: BLE001 · 龄算不出不许拖垮方向页
                    _age = ""
            unmaintained.append(f"{r['direction_key']}(缺 {'/'.join(_miss)}{_age})")
        # DEC-313 · 研究生命周期印统一显示词 + 判断日期(3 个交易日没重判 ⇒ 「过期 · 未重判」· 只印不进规则)
        _ls = stage_cn("direction", r.get("lifecycle_stage"))
        if r.get("lifecycle_stage"):
            _ls = f"{_ls} {age_text(r.get('lifecycle_as_of'), trade_date)}"
        _df = str(r.get("dominant_force") or "—")
        # DEC-218 D8 · 层级(缺 = 研判场还没答 · 不给默认值)· DEC-313 · 方向答和市场线的关系(取代方向级段位)
        _tier = str(r.get("tier") or "—")
        _rel = relations_text(r.get("line_relations"), r.get("relations_as_of"), trade_date)
        _rrd = r.get("retire_review_due")
        if _rrd:
            # 🔴 `#522`:这个日期有两个写方 —— 措辞由判据现况定,见 `_retire_due_line`
            due_lines.append(
                _retire_due_line(
                    str(r["direction_key"]),
                    _rrd,
                    tsd,
                    streaks.get(str(r["direction_key"])),
                    trade_date,
                )
            )
        # DEC-218 D10 · 雷达列:每个映射板块一格(`#518`:没有读数的四种原因分开印)
        _radar_cells: list[str] = []
        for ps in r.get("parallel_sectors") or []:
            if not isinstance(ps, dict):
                continue
            _cell = _radar_cell_text(ps, concept_names, radar, radar_seen)
            _ro = "(只喂雷达)" if ps.get("radar_only") is True else ""  # `#519`
            _radar_cells.append(f"{ps.get('sector')}{_ro}:{_cell}")
        _radar_txt = "<br>".join(_radar_cells) if _radar_cells else "—(无并列板块)"
        # DEC-218 D0 · 方向级读数(按 key_stocks · 只对本包已算读数的成员)
        _ks_codes = [str(k.get("code")) for k in ks if isinstance(k, dict) and k.get("code")]
        _agg_txt = (
            format_direction_aggregate(
                direction_aggregate([readings[c] for c in _ks_codes if readings and c in readings])
            )
            if readings
            else "读数未算"
        )
        lines.append(
            f"| {r['direction_key']} {r.get('direction_name') or ''} "
            f"| {r.get('weight') if r.get('weight') is not None else '—'} "
            f"| {_ls}/{_df} | {_tier} · {_rel}"
            f"| {tsd.isoformat() if tsd else '—'} | {' · '.join(parts) or '—'} "
            f"| {_radar_txt} | {_agg_txt} | {fut_cells.get(str(r['direction_key']), '—')} | {thesis} |"
        )
        for d in r.get("provisional_deltas") or []:
            if isinstance(d, dict) and not d.get("consumed_at"):
                delta_lines.append(
                    f"- [{r['direction_key']}] {d.get('delta_type')} · {d.get('text')} "
                    f"({str(d.get('at') or '')[:10]} by {d.get('source_task')})"
                )
    if due_lines:
        lines.extend(due_lines)
    lines.append(
        "- 🔴 **层级 · 关系列(DEC-218 D8 · DEC-313)**:`tier` main = 明日主攻(研判场每晚从缝合主线选 ≤3 · "
        "只有研判场写)/ watch = 观察;**方向一级不判主力周期段**(段位只在票级),答它和市场线的关系 —— "
        "先手 / 共振 / 跟随补涨 / 脱节 / 独立行情 / 无市场线(跨多条线分行);线的状态看主线页(生命周期 + 线状态),"
        "所属市场线派发确认 / 线待分流 ⇒ 不列主攻。关系与研究生命周期带判断日期,3 个交易日没重判印「过期 · 未重判」"
        "(过期标签不参与任何规则);`—` / 未答 = 没写(不给默认值)。**雷达列**只印状态与读数,`ignite/inflow` 是相对自身历史的位置"
        "**不是净流入**(z 未剔市场 beta · 看 z分位);**方向级读数**只印数不打分。"
    )
    lines.append(
        "- 🔴 **雷达列没有读数时分四种说(`#518`)**:`无映射`(THS 无对应概念)· `码未入库` · "
        "`雷达不覆盖`(雷达的资金流源只到同花顺二级行业与概念,三级行业 884xxx 与 700 / 703 族"
        "算不出四态 —— **不是映射断了**,要这一环的读数就改映射覆盖内的板块)· `雷达今日无行`;"
        "`(只喂雷达)` = 该映射声明了 `radar_only`,其成员不计入本方向的点火榜与候选面(`#519`)。"
    )
    lines.append(
        "- 📈 **上游期货读数列(`#411`)**:只对以商品为主线的方向印(映射表 `_DIRECTION_FUTURES` · 研究层维护),"
        "主连收盘 5d/20d · 持仓量 5d 与距 21 日峰 · 基差率与其 60d 分位;账户无期货通道 ⇒ **只作上游读数,不产指令、不进闸**;"
        "`—` = 该方向没有期货映射,`日线镜像无行` / `基差表无行` = 数据缺,不是没变化。"
    )
    lines.append(
        "- 🧪 **同一列的现货价(`#949` / `#992`)**:iFinD 经济数据库的生意社基准价 / 同花顺周度市场价 / DRAMexchange 存储现货 / 内蒙古煤炭交易中心坑口价"
        "(映射 `ifind_chem_price_edb.DIRECTION_SPOT` · 研究层维护),"
        "最新价 · 近 5 期均 · 5 / 20 期变化 · `@价格日期 · 机构`;条款写「周均」的拿「近 5 日均」核,写「连续 2 周」的看相邻两周;"
        "`无行` = 18:07 写方没落库(数据缺,不是没变化)· `⚠️停更?` = 最新价格日期离今天超过 10 天(周频 16 天 · 月频 45 天)。军工方向印的是中国新造船价格指数 CNPI(月频),**不是**条款写的克拉克森指数(iFinD 没有)。"
        "🔴 动力煤:CCTD 环渤海 5500 现货 iFinD 没有,印的是生意社港口动力煤**指数**,后面「≈ CCTD … 元/吨(推算 · ×系数)」是按四个 CCTD 公开点折算的"
        "(比值 8.29~8.33)—— 拿到新的 CCTD 公开价先拿它核这个折算,差 >2% 以公开价为准并登 Code 会话改系数。"
        "H酸 / 还原物 / 分散黑 / 六氟磷酸锂国内价 / 7628 电子布 / 有机硅开工率 / 华东煤焦油 iFinD 拿不到"
        "(2026-10-22 / 2026-10-23 超级命令网页版 `search/associate(keyword=品种名)` 现查:元数据标「(停)」、点开弹「权限申请」或无在更序列"
        " —— 供应商停更 / 无权限的结构性边界,不是调用报错 · 逐条见写方模块头),这几条仍按条款写的具名机构报道核。"
    )
    # 2026-10-03 升级质量复核 · 腿价来源 / 破位标图例(依据句此前只住 leg_price_basis,方向页看不见)
    lines.append(
        "- ⚙ **腿价来源**:带 ⚙ 的甜点 / 确认价是 20:03 `research_layer_fill` 机器兜底(DEC-263 · 研判场改过即不带);"
        f"**⚙⚠破位 = 现价已跌破三档支撑(点火位 / 筹码 70% 下沿 / MA20 全在现价之上)· 本页 {sweet_broken_n} 只** —— "
        "带价的那格是往下取的更深一档(筹码 90% 下沿 / 60 日前低 · 2026-10-03用户拍板),(略)= 深两档也已跌破、机器不填;"
        "破位票的「甜点」不是回踩到位,别据它判「已到甜点」。"
    )
    # 批3 B3-4 · 四价时效 + EPS 双栏 typed 的机械读方(此前只写在 basis 自由文本里 · 机器读不到)
    lines.append(
        f"- 🕗 **四价时效**:{anchor_stale_n}/{anchor_tot} 只 key_stock 的四价为 **stale**"
        "(判据:无 `anchor_as_of` 戳 / 龄 >14d / 四价不齐 / 显式 `target_stale`)。"
        "**带 🕗 的票不得单以「已越 target」判 observe** —— 那是用过期锚论证贵贱(循环论证,"
        "系统自己在 08-09 basis 里承认过);要么先触发重定四价,要么显式记 disconfirming evidence。"
    )
    # ⭐ ISSUE-0823C · 锚 vs 最新业绩披露(🕗 管「锚多老」,📢 管「锚之后利润分母变没变」—— 两个正交的时效问题)
    lines.extend(
        _fpr.anchor_disclosure_lines(
            _disc_flagged,
            judgeable=_disc_judgeable,
            no_stamp=_disc_no_stamp,
            no_price=_disc_no_price,
            error=_disc_err,
        )
    )
    # ⭐ ISSUE-0816O · 同环倍数一致性(同方向 × 同 link_role × 同 sector 环 · 目标隐含 FY1 倍数极差)
    lines.extend(_fpr.ring_multiple_lines(_ring_scan, error=_ring_err))
    lines.extend(_research_layer_lines(rows))  # DEC-263 · 四价两层 / 系统 EPS 覆盖格 / 画像行
    lines.append(
        f"- **EPS 双栏 typed**:方向级 {eps_typed_n}/{len(rows)} 条带 `valuation_anchor.system_eps_forward` · "
        f"**票级 {ks_eps_typed_n}/{ks_total} 只 key_stock 带 `system_eps_forward`**"
        "(DEC-144 票级接全 2026-09-18:夜链重研位估值建模每只拟入 key_stock 各产一份;缺 = 该票的系统自测 EPS 只在自由文本里,"
        "seg5 / 同环倍数 / F0 对券商 <3 家的票印「无系统自测」而不是猜一个)"
    )
    # ⭐ DEC-204 · 逐链维护缺格点名(铁律 43.2 换载体:高频+低注意力+零机器面 ⇒ 漏是必然的)
    if unmaintained:
        lines.append(
            f"- 🔴 **逐链维护缺格 {len(unmaintained)}/{len(rows)} 条链**:"
            + " · ".join(unmaintained)
        )
        lines.append(
            "　· `dominant_force` 缺 ⇒ 研究面读者少一格「谁在推这条链」的背景(描述标签 · 不是闸 · 判错方向比不判更坏)"
            "· `kill_conditions` 缺 ⇒ 持仓法庭对该方向少一维 kill。"
            "**本行不给默认值**:给了会把「没写」变成「看起来写了」,那比空着更坏 —— "
            "缺格由今晚研判场该链的子代理补,补不出就如实说补不出。"
            "　· 🔴 **方括号里是 `record_active_direction` 的真入参名**(`#463` · 2026-09-08):"
            "人读标签与写口参数名不是一回事,拿标签去找参数会找不到 —— "
            "「playbook」的写口参数是 **`campaign_type`**。"
        )
    else:
        lines.append(f"- ✅ **逐链维护 {len(rows)}/{len(rows)} 条链五格齐全**")
    lines.append(
        "- 共识差 / 反向证据 / 锚依据全文**不进本页**:需要某条方向的全文时走 "
        "`query_active_directions(direction_keys=['<key>'], compact=false)` 单取(禁拉全量)"
    )
    if delta_lines:
        lines.append("")
        lines.append(
            f"**未消化方向增量 {len(delta_lines)} 条**(研判场普通位当晚消化 · DEC-279 ⑤ · 停放方向的归周日正研):"
        )
        lines.extend(delta_lines)
    # 🔴 DEC-289 P1 / W5 · 环节谱(每方向一行迁移句 + 每环节显示态 · 情绪 × 趋势两轴 · 5~20 日)——
    #   研判场必答 ① 改「主导环节 + 各环节生命周期 + 钱往哪迁」读这一块;读口永不抛(没读成如实一行)
    try:
        from src.fetch.segment_lifecycle_job import render_segment_spectrum_lines

        _keys = [str(r.get("direction_key")) for r in rows if r.get("direction_key")]
        with db_session() as _c:
            _spec = render_segment_spectrum_lines(_c, trade_date, _keys)
        if _spec:
            lines.append("")
            lines.extend(_spec)
            lines.append(
                "- 读法:迁移句是**相对强弱换位**(全环节皆跌时句尾已标「相对抗跌换位,不是钱在流入」)· "
                "显示态是描述标签,不是闸 · 方向一级不判段位(段位只在票级 · DEC-313)"
            )
    except Exception as e:  # noqa: BLE001 · 环节谱读失败不毁方向页
        logger.warning(f"evidence_pack_render · 环节谱渲染失败 · {type(e).__name__}: {e!s:.120}")
        lines.append(f"- 环节谱没读成({type(e).__name__})· 没读成 ≠ 没有读数")
    # 数据彻查 T4 · 风格面相对强弱(小盘 / 大盘 · 成长 / 价值 · 北证 / A500)—— 研判场答「钱往哪迁」的面上读数 · 只印(读口永不抛)
    try:
        from src.fetch.benchmark_style_indices import style_rotation_lines

        with db_session() as _c:
            lines.extend(style_rotation_lines(_c, trade_date))
    except Exception as e:  # noqa: BLE001 · 读失败不毁方向页
        logger.warning(f"evidence_pack_render · 风格面读失败 · {type(e).__name__}: {e!s:.120}")
        lines.append(f"- 风格面没读成({type(e).__name__})· 没读成 ≠ 没有差别")
    return lines


_SQL_REGIME_CTX = """
SELECT date, composite_stance, offensive_defensive, composite_confidence,
       breadth_regime, macro_quadrant, macro_label, source_presence
FROM regime_context WHERE date <= %(d)s ORDER BY date DESC LIMIT 1
"""

_SQL_REGIME_LEGACY = """
SELECT date, regime, confidence FROM daily_regime WHERE date <= %(d)s ORDER BY date DESC LIMIT 1
"""


def etf_lag_note(mk: dict[str, Any] | None) -> str:
    """市场博弈行里宽基 ETF / 国家队两格的读数日早于行日 ⇒「(@10-16 · 当日值未落)」(纯函数 · #980 ① · 与就绪包同一读口)."""
    from src.fetch.game_state_lines import as_of_lag_note

    return as_of_lag_note(mk, "etf")


def basis_lag_note(mk: dict[str, Any] | None) -> str:
    """期指年化基差的读数日早于行日 ⇒「(@10-23 · 当日值未落)」(2026-10-26 夜 · 16:10 取数时近月合约当日行未出)."""
    from src.fetch.game_state_lines import as_of_lag_note

    return as_of_lag_note(mk, "basis")


def _volume_axis_txt(mk: dict[str, Any]) -> str:
    """量能轴一句(DEC-270 ②)·「缩量持续 · 近 20 日非增量 100% · 距最后增量普涨 >20 日」· 旧行无读数 ⇒ 如实说."""
    lb = mk.get("label_basis") or {}
    ax = lb.get("volume_axis") if isinstance(lb, dict) else None
    if not ax:
        return "量能轴:该行无读数(DEC-270 前写入)"
    share = ax.get("non_incr_share")
    since = ax.get("days_since_incr")
    return (
        f"量能轴:{ax.get('state') or '不判'} · 近 {ax.get('window')} 日非增量 "
        f"{f'{float(share) * 100:.0f}%' if share is not None else '样本不足'} · "
        + (
            f"距最后增量普涨 {since} 日"
            if since is not None
            else f"近 {ax.get('window')} 日无增量普涨"
        )
    )


_SQL_PACK_DATA_DAY = (
    "SELECT max(trade_date) AS d FROM trade_calendar WHERE is_trading_day AND trade_date <= %(d)s"
)


def _pack_data_day(cur: Any, t: date_type) -> date_type:
    """庭日 → 数据日(≤ 庭日的最近交易日)· 读不到退回庭日(与修前行为一致).

    🔴 2026-10-12 第 ① 场监控:周日 / 长假末夜(庭日非交易日)的包里,regime / 资金主导方 /
    市场全景 / 持仓风险旗 / 出场质量 八处一律印「⚠️stale@<周五>」—— 而周五**就是**最新数据日,
    同一包的 `night_readiness.data_date` 早按这个口径判 ready(`night_chain_jobs._data_date`)。
    每周一次的假 stale 会让庭把新鲜读数当过期读数打折;真 stale(数据日当天 job 没产行)照旧标。
    """
    try:
        row = cur.execute(_SQL_PACK_DATA_DAY, {"d": t}).fetchone()
        v = (row.get("d") if isinstance(row, dict) else row[0]) if row else None
        return v if isinstance(v, date_type) else t
    except Exception as e:  # noqa: BLE001 · 读不到 = 按庭日判(宁可多标 stale,不可漏标)
        logger.warning(
            f"evidence_pack_render · 数据日探测失败,按庭日判 stale · {type(e).__name__}: {e}"
        )
        return t


def _is_fresh(row_date: Any, t: date_type, data_day: date_type | None) -> bool:
    """行日期 = 庭日,或 = 数据日(庭日非交易日时)⇒ 不是 stale."""
    s = str(row_date)
    return s == t.isoformat() or (data_day is not None and s == data_day.isoformat())


def _market_panorama_lines(t: date_type, data_day: date_type | None = None) -> list[str]:
    """DEC-270 ⑤ · 市场全景页(`market_panorama.latest_panorama` · 20:01 job)· 读不到如实一行(不拖垮建包)."""
    try:
        from src.db.game_state import latest_market_state
        from src.fetch.market_panorama import latest_panorama
        from src.fetch.market_panorama_lines import panorama_page_lines

        p = latest_panorama(t)
        if p and not _is_fresh(p.get("date"), t, data_day):
            p = {**p, "date": f"{p.get('date')} ⚠️ 非今日(20:01 job 未产今日行)"}
        return ["", *panorama_page_lines(p, latest_market_state(t))]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"evidence_pack_render · 市场全景页读取失败 · {type(e).__name__}: {e}")
        return [
            "",
            f"## 市场全景页 —(读取失败 {type(e).__name__} · 调 query_intraday(task_id='market_panorama_daily'))",
        ]


def _env_gear_page(t: date_type) -> list[str]:
    """DEC-283 R1 · 环境档锚页(读不到如实一行 · 不拖垮建包)."""
    try:
        from src.fetch.battle_plan_lines import env_gear_page_lines

        with db_session() as conn:
            return ["", *env_gear_page_lines(conn, t)]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"evidence_pack_render · 环境档锚页读取失败 · {type(e).__name__}: {e}")
        return ["", f"## 🎚 环境档锚页 —(读取失败 {type(e).__name__} · 调 query_battle_plan)"]


def _regime_lines(cur: Any, t: date_type, data_day: date_type | None = None) -> list[str]:
    """证据包全局头的 regime 一行(design_D §250)· 缺位如实标,不猜不兜底."""
    try:
        ctx = cur.execute(_SQL_REGIME_CTX, {"d": t}).fetchone()
        legacy = cur.execute(_SQL_REGIME_LEGACY, {"d": t}).fetchone()
    except Exception as e:  # noqa: BLE001 · 头部一行失败不阻断整包(降级=少一行,不是断供)
        logger.warning(f"evidence_pack_render · regime 头行失败 · {type(e).__name__}: {e}")
        return ["regime:—(读取失败 · 段0 请自行调 query_regime_context)"]
    if ctx is None:
        return ["regime:—(regime_context 无数据 · **不得用 daily_regime 顶替**,如实降级)"]
    c = dict(ctx)
    present = c.get("source_presence") or {}
    n_src = sum(1 for v in present.values() if v)
    stale = "" if _is_fresh(c.get("date"), t, data_day) else f" ⚠️stale@{c.get('date')}"
    line = (
        f"regime:**{c.get('composite_stance')} / {c.get('offensive_defensive')}** "
        f"(conf {c.get('composite_confidence')} · 广度 {c.get('breadth_regime')} · "
        f"宏观 {c.get('macro_quadrant')} {c.get('macro_label')} · 源 {n_src}/4){stale} "
        f"— 判定源 `regime_context`(DEC-091 P3 三源合一 · **单一真源**)"
    )
    out = [line]
    # 🔴 DEC-261 D1(2026-10-02):市场级资金主导方日读数(七格 ⇒ 标签 ⇒ 仓位系数)· 读不到如实一行
    try:
        from src.db.game_state import latest_market_state

        mk = latest_market_state(t)
    except Exception as e:  # noqa: BLE001
        mk = None
        out.append(
            f"资金主导方:—(market_game_state 读取失败 {type(e).__name__} · 调 query_market_game_state)"
        )
    if mk:
        stale_m = (
            ""
            if _is_fresh(mk.get("trade_date"), t, data_day)
            else f" ⚠️stale@{mk.get('trade_date')}"
        )
        nt = mk.get("nt_flow_yuan")
        etf_lag = etf_lag_note(mk)
        nt_txt = (f"{float(nt) / 1e8:+.1f}亿" if nt is not None else "—") + etf_lag
        pb = mk.get("passive_broad_yuan")
        pb_txt = (f"{float(pb) / 1e8:+.1f}亿" if pb is not None else "—") + etf_lag
        pct = mk.get("eff_turnover_pctile_60d")
        out.append(
            f"资金主导方(当日读数):**{mk.get('regime_label') or '—'}**"
            f"({_volume_axis_txt(mk)})"
            f"(有效换手 {mk.get('eff_turnover_pct')}% · 60 日分位 {pct if pct is not None else '—'} · "
            f"两融 5 日 Δ {mk.get('margin_delta5_pct') if mk.get('margin_delta5_pct') is not None else '—'}% · "
            f"游资−机构/涨停池 {mk.get('lhb_hot_minus_inst_ratio')} · 大宗机构接盘 {mk.get('block_inst_take_ratio')}{_inst_inst_note(mk)} · "
            f"宽基 ETF Δ {pb_txt} · top1 簇 {mk.get('top1_cluster_concentration')} · 国家队 {nt_txt} 回归={mk.get('nt_return')} · "
            f"IM/IC 年化基差 {mk.get('im_basis_annualized_pct')}/{mk.get('ic_basis_annualized_pct')}{basis_lag_note(mk)}){stale_m} "
            f"— 源 `market_game_state_daily`(DEC-261 · 标签与七格只作读数 · **不定段不当闸不调仓位** · 环境只由环境档管 · DEC-283 R8)"
        )
    elif mk is None and not any("资金主导方" in x for x in out):
        out.append("资金主导方:—(market_game_state_daily 无行 · 19:54 job 未产)")
    try:
        from src.fetch.limit_open_times_check import diff_line
        from src.fetch.money_structure import structure_lines

        with db_session() as _ms_conn:
            out.extend(structure_lines(_ms_conn, data_day or t))
            if _diff := diff_line(_ms_conn, data_day or t):
                out.append(_diff)
            _hr = _ms_conn.execute(
                "SELECT max(rank_time) AS rt, max(ifind_pulled_at) AS pa FROM hot_rank_daily WHERE trade_date = %s",
                (data_day or t,),
            ).fetchone()
            if _hr and (_hr["rt"] or _hr["pa"]):
                out.append(
                    f"人气榜取自 {_hr['rt'] or _hr['pa']}(盘后榜不是盘中榜 · 位次按这个时点读)"
                )
    except Exception as e:  # noqa: BLE001 · 只印的读数 · 读失败如实说,不拖垮证据包
        out.append(f"钱的结构:读取失败({type(e).__name__})")
    if legacy is not None:
        lg = dict(legacy)
        out.append(
            f"  └ 参考(informational · **不作闸门输入**):`daily_regime` "
            f"{lg.get('date')} {lg.get('regime')} conf {lg.get('confidence')}"
            "(单源广度模型 · 与上行不一致时以 `regime_context` 为准)"
        )
    return out


_SQL_POSITION_RISK = """
SELECT date, data_layer, analysis_layer
FROM intraday_analysis
WHERE task_id = 'position_risk_watch' AND date <= %(d)s
ORDER BY date DESC LIMIT 1
"""

_RISK_FLAG_LABEL = {
    "stop_loss_hits": "止损位命中",
    # 台账 #1293:这一类只有方向行(写方 `position_risk_watch` 分支 ②)· 持仓的时间止损已撤(DEC-314 A-5)⇒ 标签写全,不叫「时间止损」
    "time_stop_hits": "方向时间止损到期",
}


_SQL_HOLDER_TRANSFER = """
SELECT e.code, COALESCE(s.name, e.code) AS name, e.ann_date, e.transfer_type, e.stage, e.holder_name, e.title,
       (h.code IS NOT NULL) AS held
FROM holder_transfer_events e
LEFT JOIN holdings h ON h.code = e.code AND h.closed_at IS NULL
LEFT JOIN stocks s ON s.code = e.code
WHERE e.is_controller IS TRUE AND e.ann_date >= %(since)s AND e.ann_date <= %(d)s
  AND (h.code IS NOT NULL OR e.code IN (SELECT code FROM candidate_pool WHERE removed_at IS NULL))
ORDER BY (h.code IS NOT NULL) DESC, e.ann_date DESC, e.code
LIMIT 30
"""


def _holder_transfer_lines(cur: Any, t: date_type) -> list[str]:
    """实控人 / 控股股东转让事件(近 10 日 · 持仓 ∪ 候选池)· 🔴 2026-10-18(审计 D-4 ·用户拍板):
    `holder_transfer_scan` 18:20 分好型却只落库,庭只能从公告原文自己认 —— 接进来(读不到不阻断出包)."""
    from datetime import timedelta as _td

    try:
        rows = [
            dict(r)
            for r in cur.execute(
                _SQL_HOLDER_TRANSFER, {"d": t, "since": t - _td(days=10)}
            ).fetchall()
        ]
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"evidence_pack_render · 实控人转让事件读取失败 · {type(e).__name__}: {e!s:.100}"
        )
        return []
    out = [
        "## 实控人 / 控股股东转让事件(近 10 日 · 持仓 ∪ 候选池 · 判定源 `holder_transfer_scan` 18:20 · 0-LLM)"
    ]
    if not rows:
        out.append("- 近 10 日 0 条(扫描面 = 持仓 ∪ 候选池 ∪ 方向 key_stocks)")
        return out
    for r in rows:
        stage = {"result": "**结果阶段 · 已落袋**", "plan": "计划阶段(常取消)"}.get(
            str(r.get("stage")), str(r.get("stage") or "?")
        )
        out.append(
            f"- {'📌持仓 ' if r.get('held') else ''}{r['code']} {r['name']} · {r['ann_date']} · "
            f"{r.get('transfer_type') or '转让'} · {stage} · {r.get('holder_name') or ''} · {str(r.get('title') or '')[:50]}"
        )
    out.append(
        "- 读法:实控人 / 控股股东权益变动(增持 / 减持 / 协议转让 / 询价转让 · 方向看标题);高位主动套现是治理维度最强的单条信号之一 · 原文 `get_announcement_body` · 卖出与否由庭 / 执行官裁"
    )
    return out


def _position_risk_lines(cur: Any, t: date_type, data_day: date_type | None = None) -> list[str]:
    """持仓票风险旗(design_D §250)· 0 命中也如实印一行,不静默省略."""
    try:
        row = cur.execute(_SQL_POSITION_RISK, {"d": t}).fetchone()
    except Exception as e:  # noqa: BLE001 · 不阻断主体
        logger.warning(f"evidence_pack_render · 风险旗读取失败 · {type(e).__name__}: {e}")
        return []
    if row is None:
        return ["## 持仓风险旗", "- —(`position_risk_watch` 当日无行 · 如实缺位,勿当作「无风险」)"]
    r = dict(row)
    data = r.get("data_layer") or {}
    stale = "" if _is_fresh(r.get("date"), t, data_day) else f" ⚠️stale@{r.get('date')}"
    out = [f"## 持仓风险旗(判定源 `position_risk_watch` 19:30 · 0-LLM){stale}"]
    total = 0
    for key, label in _RISK_FLAG_LABEL.items():
        for h in data.get(key) or []:
            total += 1
            if not h.get("code") and h.get("direction_key"):
                # 台账 #1293(2026-11-24):`time_stop_hits` 是**方向**行(`position_risk_watch` 分支 ② · 取
                #   `active_directions.time_stop_date`),本来就没有 code ⇒ 原先统一印 `?`,庭读不出是谁,
                #   还会读成「某只持仓的时间止损」(持仓的时间止损已撤 · DEC-314 A-5)
                _dn = str(h.get("direction_name") or "").strip()
                out.append(
                    f"- 🚩 方向 **{h['direction_key']}**{f'({_dn})' if _dn else ''} {label}"
                    f" · 到期日 {h.get('time_stop_date') or '缺'}"
                    "(研究方向的复核日 · 不是某只持仓的止损 · 去留归研判场)"
                )
                continue
            code = str(h.get("code") or "").strip()
            _nm = str(h.get("name") or "").strip()
            code = (
                (code if not _nm or _nm == code else f"{code} {_nm}")
                if code
                else "对象缺(这一行既没有代码也没有方向键)"
            )
            extra = " · ".join(
                f"{k}={h[k]}"
                for k in (
                    "stop_loss_trigger",
                    "decision_stop",
                    "close",
                    "trade_date",
                    "track",
                    "pnl_pct",
                    "days_held",
                    "held_days",
                    "trigger",
                )
                if h.get(k) is not None
            )
            out.append(f"- 🚩 **{code}** {label}{(' · ' + extra) if extra else ''}")
    if total == 0:
        out.append("- 两类触发(止损位命中 / 方向时间止损到期)**当日 0 命中**")
    _age = [h for h in data.get("ambush_age_hits") or [] if h.get("code")]
    if _age:
        out.append(
            "- 持有天数读数(**不是风险触发** · DEC-289 P5 持有不挂日历):"
            + " · ".join(
                f"{h['code']} {h.get('held_days') or h.get('days_held') or '?'} 天" for h in _age
            )
        )
    out.append(
        "- 语义:**重审提醒非自动卖**(人在环中)· 庭段 A 持仓法庭 kill 逐条核对时作机械比对输入之一"
    )
    out.append(
        "- 🔴 判定价(A4 `#576` ③ · 10-18 改):「止损位命中」比的是**在场保护腿的止损价**(DEC-291 改写后的生效止损 · 没有保护腿才退最新决策的 `stop_loss_trigger`,两者都印);"
        "「机械预核」页的 `kill_price` 是 kill 腿的价 —— 与生效止损可以不同;`decision_stop` 与生效止损不同 = "
        "庭 / 执行官原写的止损窄于 A 类下限已被改写(DEC-291),以生效止损为准。"
    )
    return out


def _exit_quality_lines(
    conn: Any,
    t: date_type,
    pack_rows: list[dict[str, Any]],
    data_day: date_type | None = None,
) -> list[str]:
    """持仓出场质量段(DEC-213 §1.4 读方① 的日报面 · B 轮总控接线 2026-09-03).

    数据与文案**一个字不在这里算**:行由 16:10 `exit_quality` job 落 `exit_quality_daily`,
    文案走 `exit_quality.render_exit_quality_line` 单一口 —— 每票渲染包里已印同一行
    (`evidence_pack.build` 把它写进 `lines`),这里是日报持仓段的**并排读数**:
    让回吐在段0 就看得见,不必翻每票全文才知道哪一仓正在把浮盈还回去
    (lane-L2 20 个周期、某股 18% 回吐 = 没有这一行的代价)。
    现价取当日每票包 `seg1_price.close`(与渲染包同源);包缺位 ⇒ 行里如实「现价缺」。
    🔴 0 行 / 读失败也如实印一行(与风险旗同纪律):缺位可见 ≠ 无回吐。
    """
    try:
        from src.fetch.exit_quality import latest_exit_quality_rows, render_exit_quality_line

        rows = latest_exit_quality_rows(conn, as_of=t)
    except Exception as e:  # noqa: BLE001 · 不阻断主体
        logger.warning(f"evidence_pack_render · 出场质量读取失败 · {type(e).__name__}: {e}")
        return [
            "## 持仓出场质量",
            f"- —(`exit_quality_daily` 读取失败 {type(e).__name__} · 如实缺位,勿当作「无回吐」)",
        ]
    out = ["## 持仓出场质量(判定源 `exit_quality_daily` 16:10 · 0-LLM · DEC-213 §1.4)"]
    if not rows:
        out.append(
            "- —(`exit_quality_daily` 当日无 open 行:job 未跑 / 无持仓 · 如实缺位,勿当作「无回吐」)"
        )
        return out
    close_by_code: dict[str, Any] = {}
    for pr in pack_rows:
        close = (((pr.get("pack") or {}).get("seg1_price")) or {}).get("close")
        if close is not None:
            close_by_code[str(pr.get("code"))] = close
    # 🪦 DEC-332 §5.3:持仓段不再印来源标签(全部持仓都是系统管的仓)
    for code in sorted(rows):
        r = rows[code]
        stale = "" if _is_fresh(r.get("as_of"), t, data_day) else f" ⚠️stale@{r.get('as_of')}"
        out.append(
            f"- **{code}** {render_exit_quality_line(r, live_price=close_by_code.get(code))}{stale}"
        )
    out.append(
        "- 语义:**读数非指令**(回吐 ≥ `reflections.GIVEBACK_FAILURE_PCT` 进反思臂 · "
        "卖腿由成交同事务的兑现腿与止损腿 + 残仓 trailing 机械执行 · 人在环中)"
    )
    return out


#: F0 几何时点行(ISSUE-0823A / B-03)· 单独成函数是为了让守卫钉得住这行的存在
_GEOM_MARK_FRESH = "研判场后重渲 ✅"
_GEOM_MARK_STALE = "🕗 研判场之前的几何(方向图已比它新)"


def _mr_done_ts(court_d: date_type) -> datetime | None:
    """当晚研判场终稿首行 `MR_STATUS: DONE … ts=<ISO>` 的 ts(没 DONE / 没文件 ⇒ None)· 只读不判."""
    from src.fetch.night_chain_jobs import _COWORK_OUT_DIR, _MR_FINAL_GLOB

    for g in (_MR_FINAL_GLOB,):
        p = _COWORK_OUT_DIR / g.format(d=court_d.strftime("%Y%m%d"))
        if not p.exists():
            continue
        try:
            head = p.read_text(encoding="utf-8", errors="replace")[:600]
        except OSError as e:
            # 读不出与「没 DONE」同样返 None ⇒ 包面会印「研判场未收工」· 真因只在这一行
            logger.warning(
                f"evidence_pack_render · 研判场终稿读不出 {p.name} · {type(e).__name__}: {e}"
            )
            continue
        for line in head.splitlines()[:5]:
            s = line.strip()
            if not s.startswith("MR_STATUS:") or " DONE" not in s.split("ts=")[0]:
                continue
            m = re.search(r"ts=(\S+)", s)
            if not m:
                return None
            try:
                return datetime.fromisoformat(m.group(1))
            except ValueError:
                return None
    return None


def _radar_partial_banner(data_date: date_type) -> str | None:
    """包头红行(2026-09-18用户拍板 B):数据日雷达全是 partial 行 ⇒ 庭与研判场读包第一屏就知道.

    与 `night_chain_jobs._check_night_readiness` 的 `warnings` 同一判据(数据日 eod 行=0 ∧ 有 partial 行);
    这里再算一遍而不读那个 JSON,是因为包 20:08 先于就绪面 20:20,且包要独立成立。取不到返 None(不拉红也不假绿)。
    """
    try:
        with db_session() as conn, conn.cursor() as cur:
            r = cur.execute(
                "SELECT count(*) FILTER (WHERE data_time_point='eod') AS eod_n, count(*) AS total_n, "
                "max(metrics->'partial_reason'->>'latest_snap') AS latest_snap "
                "FROM sector_state_daily WHERE trade_date=%s",
                (data_date,),
            ).fetchone()
    except Exception as e:  # noqa: BLE001 · 包头一行取不到不阻断整包
        logger.warning(
            f"evidence_pack_render · 雷达 partial 判定失败 · {type(e).__name__}: {e!s:.120}"
        )
        return None
    row = dict(r) if r is not None and not isinstance(r, dict) else (r or {})
    total_n = int(row.get("total_n") or 0)
    eod_n = int(row.get("eod_n") or 0)
    if total_n == 0 or eod_n > 0:
        return None
    snap = row.get("latest_snap") or "?"
    return (
        f"🔴 **雷达 partial**(数据日 {data_date:%m-%d} 无 eod 行 · 行业 / 概念资金流最新 **{snap}** · 多为 iFinD 配额烧穿致资金流写方没跑完 · 查 18:20 日报 `fetch_ifind_capflow`)"
        f" —— 方向页雷达列与 20 日净额是**沿用态、不判翻转**,资金维度按缺位处理:主力周期段依据换当日有的读数"
        f"(涨停结构 / 龙虎榜 / 两融 / 人气 / 筹码),资金增量自行联网搜板块级新闻并标 `[WebSearch@日 · fetch✓]`,"
        f"终稿未完成清单点名「雷达 partial · 资金流停在 {snap}」"
    )


def _geometry_asof_line(court_d: date_type | None = None) -> str:
    """F0 几何 as_of + 方向图最新写库时刻的对照(**这一行是庭的开庭守卫在读的**).

    🔴 pending_work #440(裁决庭 2026-09-06 首夜实证):旧判据 `latest <= now` **恒真**(方向图最后写库
    永远早于现在)⇒ 20:08 建包时研判场还没开就印「研判场后重渲 ✅」,庭 spec §0.4 的 🕗 分支永不触发,
    首夜只能靠庭自己比对时间戳标 `F0_STALE_GEOMETRY`。改判据:**当晚研判场终稿的 `MR_STATUS: DONE ts`
    早于本次渲染时刻** 才是 ✅;研判场没 DONE ⇒ 🕗(几何是上一轮研判的)。

    ## 病(ISSUE-0823A · 2026-08-23 登记 · 8 个交易日未修 · AUDIT-2026-08-31 A-02 复发)

    证据包 20:08 建包,而 F0 的 RR 三价里的目标价来自 `active_directions.key_stocks[].target_price`
    —— 那张方向图是**当晚 20:30 之后**由研判场改写的。实测 2026-08-31:14 条方向的
    `updated_at` 全部落在 **00:25:53 ~ 02:13:59**,而庭 23:00 之后开。
    ⇒ **当晚研判的结论,结构上进不了当晚 F0 的几何**;庭读到的目标价永远是**前一轮**的。
    实证:000938 用的是旧 target N,而当晚新锚是 N。
    周研周更时代 1 天延迟无害;DEC-202 改成每晚深研后,它**每晚都发生**。

    ## 治法两件(本函数是第一件)

    ① **说出来**:包自己印出「我的几何算于何时 / 方向图最后写于何时」——
       机器知道它过期却照样拿它排序,而那条禁令只写给人看(ISSUE-0823A 原文的病根);
    ② **重渲**:`evidence_pack_refresh` job 轮询 `MR_STATUS: DONE` 后重跑 `render_pack_file`
       (见 `src/fetch/night_chain_jobs.py`)· 庭的开庭守卫核本行是否 ✅。
    """
    try:
        with db_session() as conn, conn.cursor() as cur:
            row = cur.execute(
                "SELECT max(updated_at) AS m FROM active_directions "
                "WHERE status = 'active' AND retired_at IS NULL"
            ).fetchone()
        latest = (dict(row) if row else {}).get("m")
    except Exception as e:  # noqa: BLE001 · 取不到就如实说取不到(不假装新鲜)
        logger.warning(
            f"evidence_pack_render · 方向图时点读取失败 · {type(e).__name__}: {e!s:.120}"
        )
        return (
            "🕗 **F0 几何时点未知**:方向图 `active_directions.updated_at` 读取失败 ⇒ "
            "**无法判断本包的目标价是不是当晚研判场的结论**(按陈旧处理更安全)"
        )
    now = now_cn()
    if latest is None:
        return f"F0 几何 as_of **{now:%Y-%m-%d %H:%M}**(方向图无 active 行 · 目标价全部来自档案锚)"
    mr_ts = _mr_done_ts(court_d or court_day())
    fresh = mr_ts is not None and mr_ts <= now
    mark = _GEOM_MARK_FRESH if fresh else _GEOM_MARK_STALE
    mr_txt = f"研判场 DONE **{mr_ts:%m-%d %H:%M}**" if mr_ts is not None else "研判场未收工"
    return (
        f"F0 几何 as_of **{now:%Y-%m-%d %H:%M}** · 方向图最后写库 **{latest:%Y-%m-%d %H:%M}** · "
        f"{mr_txt} · {mark}"
        + (
            ""
            if fresh
            else " —— ⚠️ 本包 RR 用的目标价是**上一轮**研判的结论,别拿它当今晚的判断读"
            "(ISSUE-0823A · `evidence_pack_refresh` 轮询到研判场 DONE 后会重建重渲,庭按 spec §0.4 等 🕗 变 ✅)"
        )
    )


# rule:face.research_window
# rule:stop.floor_atr
def render_pack_file(
    trade_date: date_type | None = None, *, persist: bool = True, first_edition: bool = False
) -> dict[str, Any]:
    """渲染当日证据包单文件(council 唯一读包通道)· 幂等覆盖写.

    `first_edition=True` = 20:08 / 20:12 / 20:15 首版:只按原宇宙建包,F0 与预裁候选面里原宇宙外的票没有包行是**设计内**
    (23:35 重建并入 · 审计 F12 ① 现查 10-27 起首版每晚缺 114~169、重建后 0)⇒ 缺票只记 INFO 说明,不报 WARNING;
    两次重建(23:35 · 研判场收工后)缺票照旧 WARNING(那才是真缺)。

    `persist=False` = 干跑:**不**把 F0 表落 `shortlist_daily`(pending_work #313:2026-08-31 端到端验渲染时
    把 OUT_DIR 换到 scratch 守住了文件面,却让 `persist_shortlist` DELETE+INSERT 覆盖了 08-30 那 119 行 ——
    验证与写库必须能分开)。
    """
    t = trade_date or today_cn()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"evidence_pack-{t.strftime('%Y%m%d')}.md"
    with db_session() as conn, conn.cursor() as cur:
        mrow = cur.execute(_SQL_MANIFEST, {"d": t}).fetchone()
        if mrow is None:
            logger.warning(f"evidence_pack_render · {t} 无 manifest 行 · 不产文件(ABSENT)")
            return {"status": "absent", "trade_date": t.isoformat()}
        manifest = dict(mrow)
        shortlist = build_shortlist(cur, t)
        # ⚠️ 0139(阶段 2 线B 首项)· F0 表落库 —— 此前 shortlist **只活在这个 md 文件里**,
        #    PG 无结构化副本 ⇒ `record_decision` 想拿 size_hint 只能解析 markdown。
        #    落库放在渲染**之前**:落库失败不该让整包没有(夜链庭靠这个文件开会),
        #    但必须响 —— logger.error 稳定 token 进 errors.db 读方(阶段 0 项2)。
        try:
            from src.db.shortlist import persist_shortlist

            if persist:
                _n = persist_shortlist(cur, t, shortlist["rows"])
                logger.info(f"evidence_pack_render · shortlist_daily 落库 {_n} 行 · {t}")
            else:
                logger.info(
                    f"evidence_pack_render · 干跑 persist=False · shortlist_daily 不落库 · {t}"
                )
        except Exception as e:  # noqa: BLE001 · 落库失败不阻断出包(降级=下游少一个通道,不是没包)
            logger.error(
                f"shortlist_persist_failed · {t} F0 表落库失败(证据包照出 · "
                f"record_decision 当日拿不到 size_hint 对照)· {type(e).__name__}: {e!s:.200}"
            )
        _dday = _pack_data_day(cur, t)  # 庭日非交易日 ⇒ 最近交易日(stale 判据 · 2026-10-12)
        regime_lines = _regime_lines(cur, t, _dday)  # 批0 0.7 · design_D §250 全局头 regime 一行
        # DEC-257 读数 · 长假前两夜印点火票过长假跳空基率(平常夜为空 · 读不到不阻断出包)
        try:
            from src.fetch.holiday_gap import holiday_gap_lines

            regime_lines = [*regime_lines, *holiday_gap_lines(conn, t)]
        except Exception as e:  # noqa: BLE001
            logger.error(f"holiday_gap_lines_failed · {type(e).__name__}: {e!s:.200}")
        risk_lines = _position_risk_lines(cur, t, _dday)  # 批0 0.3 · design_D §250 持仓风险旗
        risk_lines = [*risk_lines, "", *_holder_transfer_lines(cur, t)]  # 审计 D-4 · 实控人转让事件
        pack_rows = [dict(r) for r in cur.execute(_SQL_PACKS, {"d": t}).fetchall()]
        eq_lines = _exit_quality_lines(
            conn, t, pack_rows, _dday
        )  # DEC-213 §1.4 · 持仓出场质量(读方① 日报面)

    listed = {r["code"] for r in shortlist["rows"]}
    # 🔴 DEC-218 D6 · 方向内点火榜 **先算后印**(A4 · 2026-09-17):包内自洽核要在 F0 页尾就印出
    #    「F0 行 vs 榜行」的不一致,榜必须在 F0 渲染之前算好;印的位置不变(仍在点火席附表之后)。
    _board: dict[str, Any] | None = None
    _board_err: Exception | None = None
    try:
        from src.fetch.direction_ignition import direction_ignition_board

        with db_session() as conn_b:
            _board = direction_ignition_board(
                conn_b,
                t,
                entry_ctx=shortlist.get("entry_ctx") or {},
                readings=shortlist.get("cycle_readings") or {},
            )
    except Exception as e:  # noqa: BLE001 · 本页失败不阻断证据包主体,但必须看得见
        _board_err = e
        logger.error(f"direction_ignition_board_failed · {type(e).__name__}: {e!s:.200}")
    # 🔴 DEC-257 ① · 研究选票回踩窗(候选面第七源 · 庭必答 · 定义单一真相 `research_window` · 预裁同一个函数)
    _rwin: dict[str, dict[str, Any]] | None = None
    _rwin_day: date_type | None = None
    _rwin_err: str | None = None
    try:
        from src.fetch.research_window import data_day_on_or_before, load_research_window

        with db_session() as conn_w:
            _rwin_day = data_day_on_or_before(conn_w, t)
            _rwin = load_research_window(conn_w, _rwin_day) if _rwin_day else {}
    except Exception as e:  # noqa: BLE001 · 本页失败不阻断证据包主体,但必须看得见
        _rwin_err = f"{type(e).__name__}: {e!s:.80}"
        logger.error(f"research_window_failed · {_rwin_err}")
    from src.analytics.pack_consistency import compare as _pack_compare
    from src.analytics.pack_consistency import render_lines as _pack_consistency_lines

    _mism, _common = _pack_compare(shortlist["rows"], _board)
    tape_paths: dict[str, str] = {}
    try:
        from src.fetch.evidence_tape import render_tapes

        # 🔴 DEC-184 · **按 code 去重**:一票多轨后同一只票有多行,不去重会把同一份深页
        #    渲染两遍(白烧一次 IO,且日志里出现「同一只票产了两次」的假象)。
        _tape_targets = list(
            {r["code"]: (r["code"], r["name"]) for r in shortlist["rows"]}.values()
        )
        tape_paths = render_tapes(_tape_targets, trade_date=t)
    except Exception as e:  # noqa: BLE001 · 深页失败不阻断证据包主体(降级=少一层细节,不是断供)
        logger.warning(f"evidence_pack_render · 深页批量失败 · {type(e).__name__}: {e}")
    lines: list[str] = [
        f"# EVIDENCE_PACK {t.isoformat()} · manifest:{manifest['status']}"
        f" total={manifest.get('total')} degraded={manifest.get('degraded_n')}"
        f" built={manifest.get('built_at')}"
        # 🔴 ISSUE-0903L · 取数故障拉红到首行(段0 只读文件头也看得见)
        + (" entry_ctx_failed=1" if shortlist.get("entry_ctx_failed") else ""),
        # ⭐ ISSUE-0823A / B-03 治本(AUDIT-2026-08-31 批1)· **F0 几何的时点必须自己说出来**
        _geometry_asof_line(t),
        # DEC-287 M-1 / M-2 / M-3(W1-F · 2026-10-14)· 包头版本标:段0 只读文件头也能看出本包按哪版设计建(工单 §2.5 ④)
        RENDER_FEATURES_LINE,
        # 2026-09-18用户拍板 B · 雷达 partial 只拉红不阻塞 ⇒ 红行必须在第一屏
        *([_rp] if (_rp := _radar_partial_banner(t)) else []),
        f"相位:{shortlist.get('phase') or '—'}(判定源 sentiment_phase_daily · 单一真源)",
        *regime_lines,
        *_market_panorama_lines(
            t, _dday
        ),  # DEC-270 ⑤ · 市场全景页(六轴读数 + 状态档 × 打法历史表现 · 读数不是预测)
        *_env_gear_page(t),  # DEC-283 R1 · 环境档锚页(夜庭定档 · 风险上限不是预测)
    ]
    if manifest.get("note"):
        lines.append(f"note:{manifest['note']}")
    corr_line = _holdings_corr_line()
    if corr_line:
        lines.append(corr_line)
    lines.append("")
    # 🔴 DEC-218 D10 · 输入覆盖表进包头(研判场与庭终稿首屏必须引用它 · degraded 超 30% 段头拉红)
    from src.fetch.evidence_pack import render_input_coverage

    lines.extend(render_input_coverage(manifest.get("input_coverage")))
    lines.append("")
    lines.append(
        "## F0 入围名单(**八源**机械预排 · design_B §3.1 + DEC-199 点火席 · DEC-212 §1.1 起不含资金 z · "
        "DEC-203 窗口带:F0 **不赋轨**,摆下注档(T1-10 · DEC-218 ⑦ 单档)几何 + 四类兑现依据线索,"
        "填 T 和 basis 是你的活)· "
        "**不按 RR 排序**(DEC-218 D7 · 行序 = 红旗清洁优先 + 日期盐轮转;本表不给「明天先买谁」排序 —— 先买谁、买谁由执行官白天当场定(本票筹码与资金意图 · 五行必答))"
    )
    # ⭐ 列形(DEC-203 · DEC-218 ⑦ 单档):RR / 保本胜率 / 止损 / 独立仓位 / 今日可装下 各一个值。
    # 🔴 为什么曾是「三档并列」而现在是一列:挑一档印 = 先假设一个 T = 赋轨的另一种写法
    #   (DEC-203 §3.6 病根);而 D7 之后 k / 单只上限 / 目标口径全单值,各档几何恒相同 ——
    #   并列印两个一样的数不是「不做假设」,是让庭在同一个数前面挑一个(⑦)。
    lines.append(
        "| code | name | **行业(主营)** | 源 | 红旗门 "
        "| **RR** | **保本胜率** | 目标价(源) "
        "| 止损% | **摩擦** | **独立仓位** "
        "| 今日可装下 | 依据 "
        "| **追高** | **兑现线索** | **资金角色·基因·资金z20d/全史** | 在途承诺 | **主力周期读数(D0)** "
        "| **博弈(DEC-261)** |"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    lines.append(
        "> `止损%` 带 **⚠️<板幅N%** = 止损宽度窄于该票一个涨跌停板幅(主板 10 / 创业·科创 20 / 北交所 30 / ST 5):一个跌停直接跳过止损价,"
        "真实单笔最大损失 ≥ 板幅,RR 与保本胜率的分母按板幅读(`#728` · 只印不改数)"
    )
    # 🔴 RR 拿不到的原因必须分开显示(机器①:区分「无数据」与「有结论」)
    rr_none_txt = {
        "target_reached": "目标已越过",  # ← 结论:按该目标口径今天给不出正赔率
        # 🔴 DEC-212 §1.4 / PLAN 3.6:点火席行接上机械板幅目标后,这一桶只剩**真无价**的行
        #    ⇒ 措辞从「无目标价」改成说清「缺的是哪一种」:缺的是**研究**目标价,不是没几何。
        "none": "无研究目标价 · 未裁(方向地图缺 · 非点火席行 · 档案锚已随 DEC-218 退役)",
        "no_price": "当日无收盘价",
        # 🔴 ISSUE-0903L · 点火席行因**取数失败**算不出板幅 —— 是故障不是结论
        "ctx_failed": "🔴点火读数取数失败 · 非无目标价(见包头 entry_ctx_failed)",
    }
    rr_basis_txt = {
        "direction_target": "方向地图",
        # DEC-212 §1.4 · 机械板幅目标 = 吃一个板幅(几何假设 · 研究目标价缺时)
        "ignition_board": "点火席·吃一板",
    }
    _BC = tuple(k for k, _lo, _hi in WINDOW_BANDS)  # noqa: N806 · 档序跟 WINDOW_BANDS 走(⑦:一档)

    def _cells(r: dict[str, Any], key: str, fmt: Any) -> str:
        """各档同一个量 · 每档缺就显 `—`(缺位可见,不折叠)· 多档时 `\\|` 连接(⑦ 后只有一档)。"""
        cells = []
        for b in _BC:
            v = ((r.get("bands") or {}).get(b) or {}).get(key)
            cells.append(fmt(v) if isinstance(v, (int, float)) else "—")
        return r"\|".join(cells)

    _all_dash = r"\|".join("—" for _ in _BC)
    for r in shortlist["rows"]:
        hold_mark = "★" if r["is_holding"] else ""
        # RR 只印数(DEC-218 D7:没有线,没有 ⚠️)
        _rb = str(r.get("rr_basis") or "none")
        _rr_txt = _cells(r, "rr", lambda v: f"{v:.2f}")
        if _rr_txt == _all_dash:
            _rr_txt = f"—({rr_none_txt.get(_rb, rr_none_txt['none'])})"
        _bp_txt = _cells(r, "breakeven_p", lambda v: f"{v:.0%}")
        _stop_txt = _cells(r, "stop_distance_pct", lambda v: f"−{v:.1f}")
        _lim = board_limit_pct(str(r.get("code") or ""), str(r.get("name") or ""))
        _sd = ((r.get("bands") or {}).get(_BC[0]) or {}).get("stop_distance_pct") if _BC else None
        if isinstance(_sd, (int, float)) and _lim is not None and float(_sd) < _lim:
            _stop_txt += f" ⚠️<板幅{_lim:.0f}%"
        # ⭐ A-06 · **独立仓位**(建议侧 · 庭抄这一列)与**今日可装下**(组合注记)并列。
        _solo_txt = _cells(r, "solo_size", lambda v: f"{v:.1%}")
        _sz_txt = _cells(r, "size_hint", lambda v: f"{v:.1%}")
        _basis_cells = []
        for b in _BC:
            _c = (r.get("bands") or {}).get(b) or {}
            _bs = _c.get("sizing_basis")
            _basis_cells.append(
                str(_c.get("sizing_binding") or _c.get("sizing_reason") or "—")
                if _bs == "computed"
                else (f"fb({_c.get('sizing_reason')})" if _bs else "—")
            )
        _basis_txt = r"\|".join(_basis_cells)
        _tgt = r.get("target_ref")
        _tgt_txt = f"{_tgt}({rr_basis_txt.get(_rb, _rb)})" if _tgt is not None else "—"
        # ⭐ ISSUE-0823C · 目标价来自方向地图(含「已越过」)且锚日早于最近一次业绩披露 ⇒ 并印 📢
        #   (点火席板幅目标不是锚,不标)
        if _tgt is not None and _rb in ("direction_target", "target_reached"):
            _tgt_txt += str(r.get("anchor_disclosure") or "")
        # ⭐ DEC-144 票级(2026-09-18)· 券商 <3 家的票:并印系统自测 PE(孤证 · 永不进 RR)
        if r.get("sys_eps_lone_pe") is not None:
            _tgt_txt += f" · 系统自测{str(r.get('sys_eps_lone_fy'))[-2:]}E PE{r['sys_eps_lone_pe']}(孤证·永不进RR)"
        _fr = r.get("friction_share_pct")
        _fr_txt = f"{_fr:.1f}%" if isinstance(_fr, (int, float)) else "—"
        # 行业(主营)+ 该行业已占仓位 —— 闸门分母按主营不按叙事标签(用户2026-08-16 口径)
        _ind = r.get("industry")
        _sip = float(r.get("same_industry_pct") or 0.0)
        _ind_txt = (f"{_ind}" if _ind else "—") + (f"({_sip:.0%}已占)" if _sip > 0 else "")
        # 🔴 DEC-208 ① · 深页缺位标记 —— 现价回落 `daily_quotes` 的票**几何齐全但没有七段深页**。
        #    不标 = 庭会把它当成一张信息量相同的票来裁,而它的判断素材少一半。
        #    (这类票几乎全是**研判场当晚新深研出来的**:20:08 建包时它还不在 key_stocks 里。)
        _pk_mark = "📄缺" if r.get("px_basis") == "quotes" else ""
        # ⭐ DEC-208 · 资金博弈角色 + 游资拉板基因摘要 —— **在 `build_shortlist` 里算好**
        #   (取数在那边,渲染只负责摆;两个函数之间不再各查一次库)。
        _cr_txt = str(r.get("campaign_gene") or "—")
        lines.append(
            f"| {r['code']}{hold_mark} | {r['name']}{_pk_mark} | {_ind_txt} "
            f"| {'+'.join(r['sources'])} | {r['gate']} "
            f"| {_rr_txt} | {_bp_txt} | {_tgt_txt} | {_stop_txt} | {_fr_txt} "
            f"| {_solo_txt} | {_sz_txt} | {_basis_txt} | {_fmt_chase(r)} "
            f"| {_fmt_clues(r.get('realize_clues'))} | {_cr_txt} | {_fmt_standing(r)} "
            f"| {r.get('cycle_reading') or '—'} | {_fmt_game(r)} |"
        )
    lines.append(
        "- ⭐ **`博弈` 列(DEC-261 · `stock_game_state_daily` 19:57 · 全是读数不是闸 · 详 `query_game_state`)**:"
        "`换手` = 有效换手(流通股 − 锁定类持股;上标 ᶠ = 无前十大数据退 iFinD 自由流通 · ᵒ = 扣过头已兜底)· "
        "`强手` = 现价在强手成本带中枢之上多少 %(大宗机构价 / 机构席 VWAP / 定增 / 增持 / 回购 / 筹码中枢 的中位)· "
        "`X买/Y卖` = 20 日边际买方 / 卖方身份(机构 / 游资 / 外资 / 被动 / 融资盘)—— **段位依据优先引它(F2 · 五主体标签降为背景)** · "
        "`弱手` = 弱手接盘度 0~100(户数 Δ · 融资买入占比 · 人气名次 Δ · 热搜热度 四件归一)· "
        "`压5` = 现价 +5% 内筹码占比 %(批 3 后半 · C5 突破腿读数 · DEC-272 ⑨ 起只印不否决 · 线 15%)· "
        "`签 派✔/✘/? 建✔/✘/?` = 派发 / 建仓签名三值(DEC-253 三判据的参与方版 · 并排不替代 · ? = 可算条数 <3 不是「否」 · "
        "**✘ 后的 n/m = 可算 m 条里成立 n 条:签名是全真才 ✔ 的合取,`派✘4/5` ≠ 没有派发**,派发看这条线自己的状态 · DEC-312)。"
        "支撑方 / 量化参与度 / 强平带 / 30 日解禁 在深页「博弈」行与回踩窗页两格(`query_game_state` 全列)。"
    )
    lines.append(
        "- 🔤 **证据尺度(DEC-262 C2 · 闸门 20d)**:每条反证 / 段位依据按来源表打字母 `d` 日(价量 · 席位 · 板 · 博弈行)/ `w` 周(调研 · 公募仓位)/ "
        "`m` 月(一致预期修正 · 月度数据)/ `q` 季(财报 · 研报 · 目标价)· 写口按 `config/evidence_scale.yaml` 关键词机器推(也认显式〔d〕标签)· "
        "下注单的反证全慢 ⇒ 只打字母印读数、**不减档**(仓位不由读数个数换算 · DEC-287 E-3);`theme_ignition / chain_leadlag` 单的反证**禁研报 / 一致预期类**;"
        "拉升早段 observe 的反证全慢 ⇒ 拒收(改买 · 慢尺度只印读数,或补一条 ≤w 反证);硬事实(立案 / 正式否认 / 停牌核查 / 退市风险)例外。"
    )
    lines.append(
        "- 🔴 **`📄缺` = 该票没有七段深页**(现价与 ATR 取自 `daily_quotes`,几何齐全)。"
        "**它几乎一定是研判场当晚新深研出来的票** —— 20:08 建包时它还不在 `key_stocks` 里。"
        "⇒ **不是「这票没资料」,是「资料还没来得及产」**:研究结论就在当晚的单链结论里,"
        "看那份;真要深页,`evidence_pack_refresh` 会在研判场收工后补建(DEC-208 ②)。"
        "🔴 **`📄缺` 本身不构成落选理由**(它是我们自己的时序,不是这只票的属性)。"
    )
    lines.append(
        "- ⭐ **档位图例(DEC-203 · DEC-214 收窄到 T≤10 · DEC-218 ⑦ 收成一档)**:下注档 **T1-10** 一档;"
        "**T>10 默认 = 研究层**(方向图「点火后可期窗口」)· 今晚庭不填买入字段(DEC-338),兑现窗由执行官白天五行 ④ 答。"
        f"止损下限 **k = {STOP_FLOOR_ATR_K:g} × 该股 ATR20 单值**。"
        "🔴 DEC-218 D7:RR 只印数,**没有线、没有 ⚠️、没有窗口上限、没有名次** —— "
        "**`T ≤ 10` 是默认先验**(闸门 15 · 推翻协议可破 · DEC-289 P6);**买入的闸分四档(`gates.buy_hard_three`):硬拦两类(程序底线 · 走不掉类硬旗)· 默认拦可带证据推翻(派发确认先改判再买 · 兑现窗 · 游资出口日)· 必答读数(待分流 · 质押 · 商誉 · 缺数据)· 其余只印**;"
        "今晚不下买单(夜里场次的买入类裁决一律拒(`plan.night_buy_only_panic_leg`)· 恐慌日的宽基由执行官当天尾盘按逆向账买(`etf.beta_rebound`));先买谁、买谁由执行官白天当场定(本票筹码与资金意图 · 五行必答);"
        "庭对候选票只核硬事实、给线级最强票写一句论点与论点死线。"
    )
    lines.append(
        "- ⭐ **RR = (目标−入场)/(入场−止损)**,入场=当日收盘 · 止损=波动率下限(与预案落库闸同尺)· "
        "目标=方向地图 target_price(周研逐票)或点火席机械板幅(研究目标价缺时)。"
        "**保本胜率 = 1/(1+RR)** —— 这笔需要多高胜率才不亏,纯几何恒等式不是估计,"
        "判断「我们能不能达到」归庭。"
        "🔴 RR 继承目标价那一层的可信度 —— 方向地图价是周研判断、板幅是几何假设,"
        "**均非实测**,别当保证读。"
    )
    lines.append(
        "- ⭐ **兑现线索列**:`业`=业绩/预告窗(`due+n`=n 天后待披露 · `预n天前`=最近一次预告)· "
        "`链`=产业链传导(本票角色 + `同链<角色> <代码>:连涨N日·5日±X%` = **同链另一只** leader/upstream 里"
        "连涨最长那只的读数,**主语是那只票不是本票**;「连涨N日」不是 N 连板;本票自己的 5 日涨幅看追高列 pre5 · "
        "`同链无龙头/上游` = 本方向没有别的 leader/upstream 成员 · `同链龙头/上游无K线` = 有成员没取到日线)· "
        "`筹`=**筹码脚印**(获利盘% · 筹码宽度%[(95−5)÷50 分位 · tushare 筹码] · 户数趋势%(基档日→快照日·跨度)· 箱体宽度% · "
        "`20d额比`[近 20 日日均成交额 ÷ 前 20 日 · **不是**交易所量比])· A4 起与 D0 读数**同源同数** · "
        "🔴 **DEC-212 §1.3 起不含主力净流入** —— 四件全是**非镜像量**"
        "(持仓结构 / 横盘换手),而主力 20 日净额与当日涨跌 ρ=0.354、与次日 0.0085,"
        "它回答不了「有没有人在建仓」;资金流的事实看「资金角色·基因·资金z20d/全史」那一格· "
        "`火`=题材点火(第几板 · 首封时间)。**四类 = DEC-119 门槛① 原文催化剂,不是新造词表。** "
        "⚠️ 线索 ≠ 依据:选哪一类当 `realize_basis`、窗口填几天,是**你的判断**;"
        "**答不出「谁来推、什么时候推」就如实标 observe,不许凑**。"
    )
    lines.append(
        f"- ⭐ **追高列(DEC-212 §1.4)**:`色 pre5/pre20/离点火位@距点火`。"
        f"{CHASE_HOT} = pre5 > 1.5×板幅 ∨ pre20 > 3×板幅 ∨ 现价已高过点火日收盘×(1+板幅)(主板 = +15% / +30% · 20% 板翻倍 · DEC-234 C1 按板幅折算);"
        f"{CHASE_WARM} = pre5 > 0.5×板幅 ∨ pre20 > 1×板幅(主板 +5 / +10);{CHASE_UNKNOWN} = 三个量都缺(判不出 ≠ 常态)。"
        "点火来源一字标 **板**=首板 · **量**=放量突破(量≥2×20日均 ∧ 涨≥5%)· **催**=催化落地 · **锚**=研究锚位到价 · "
        "**主**=市场主线簇内未涨停强候选日(DEC-234 A3 · 第五驱动源)· "
        "**δ**=方向图新证据日(**代理**:那是「方向图上记了一条新证据」的日子,不是真催化落地;"
        "C 轮把方向图论点武装成观察腿后,以那条腿的 fire 日为准)。"
        "依据:97 笔系统买入里 **pre5>+15% 桶 t20 alpha −16.5% / win 10%,<−5% 桶 +10.1% / win 76%**"
        "(差 26.6pp > MDE 17.1 · pre20 与 t20 ρ=−0.45)· ⚠️缺陷期系统样本 · 只作读数不作规则依据 · 重验待系统稳定 ≥20 交易日(DEC-233 Q4)。"
        "🔴 **只印不落选** —— 追高票照样在名单上、照样可裁;它要的不是被删掉,"
        "而是**必答读数**:系统买入建议写一句为什么这个位置仍下(闸门 20 · 不写拒收),腿不因追高降级、腿型跟一致看多形态走(DEC-298 R-2 · DEC-300 B-1)。"
    )
    lines.append(
        "- ⭐ **主力周期读数列(DEC-218 D0)**:人气榜位次(同花顺 `人气#` 20d 最好;`东财人气#` 是**另一套榜**〔5574 只 vs 5000 只 · 10-14 一次同刻实测前 100 重合 72 只〕并排印、不互换不相减,`近N日` 数的是有行的采样日,无行 = 未采 ≠ 榜外 · DEC-287 F-3)—— **人气是拥挤读数 · 只进仓位与止损 · 不定段** · 融资 5d 变动 + 余额 60d 分位(**截至前一交易日** · 交易所次日早上才公布两融 · 深页另印**变动** 60d 分位,两者不是同一个量 · #443)· "
        "连板 / `14d炸板N日`(14 天炸板**日数** · 点火榜「开板」列是**当日**开板次数)· "
        "游资出口席(G-2 判据 · 净卖且 matured_n≥10)· `主力5d`(**超大+大** 5 日净额 · 不是真超大单)/派发日数 · "
        "`户数±x%(基档日→快照日·N d)`(基档 = 间隔 ≥30 天里离 60 天最近的一档 · 不是相邻两档单步差)· "
        "获利盘/筹码宽度 · 箱体宽度/`20d额比` · 研报与调研 30d 密度(前窗→本窗)· 距点火 pre5/pre20。"
        "**缺项不印**(没被拉过板 ≠ 拉板 0 次)。🔴 它是**读数不是段**:每票的 `cycle_phase` 由你答"
        "(必答判断不是闸 · 只有 `distribute` 禁新买 · DEC-287 E-1),依据 ≥2 条从这里取;答不出写 `unknown`,不许凑。"
    )
    lines.append(
        "- **标记**:★=持仓 · 行业列 `*`=深研覆盖了申万分类 · "
        "**一票一行**(DEC-203 起不再有「同一标的多轨各占一行」—— 轨已不是票的属性)· "
        "目标源 `点火席·吃一板` = **点火席机械板幅目标**(入场×(1+板幅)· 研究目标价缺时的"
        "几何假设 · DEC-212 §1.4)"
    )
    for n in shortlist["notes"]:
        lines.append(f"- {n}")
    lines.extend(_pack_consistency_lines(_mism, _common, page="F0"))
    lines.append("")
    lines.extend(
        _render_ignition_annex(
            shortlist.get("ignition_rows") or [],
            read_failed=bool(shortlist.get("ignition_read_failed")),
            readings=shortlist.get("cycle_readings") or {},
        )
    )
    # DEC-233(2026-09-19)· 市场主线页 —— 候选面**第一项**的读数面,印在方向内点火榜之前(庭先读钱在哪,再读方向内谁点火)
    lines.extend(_render_market_mainline(t))
    lines.append("")
    # 🔴 DEC-306 v2 · 归属页紧跟主线页:每只该分清的票市场按哪条线交易(机器认 · 待裁交市场主线席第 7 格裁)
    try:
        from src.fetch.line_attribution import render_attribution_page

        lines.extend(render_attribution_page(t))
    except Exception as e:  # noqa: BLE001 · 新页失败不阻断证据包主体
        logger.warning(f"evidence_pack_render · 归属页失败 · {type(e).__name__}: {e!s:.120}")
        lines.append(
            f"## 🧭 归属页:渲染失败({type(e).__name__})· 待裁名单现查 `query_line_attribution`"
        )
        lines.append("")
    # DEC-287 M-3(W1-F F.3)· 板块吸筹页(事前 · 「钱正在往哪进而价没动」)紧跟主线页(事后 · 钱已聚在哪)· 表未建印「未建」不毁包
    try:
        from src.fetch.sector_accumulation import render_accumulation_page

        lines.extend(render_accumulation_page(t))
    except Exception as e:  # noqa: BLE001 · 新页失败不阻断证据包主体
        logger.warning(f"evidence_pack_render · 板块吸筹页失败 · {type(e).__name__}: {e!s:.120}")
        lines.append(f"## 板块吸筹页:渲染失败({type(e).__name__})· 不等于没有板块在吸筹")
        lines.append("")
    # 🔴 整链(DEC-331 · 2026-11-09):全景席市场状态 · 线席读数四行 · 冒头候选 · 未来 1~5 日事件 · 结算扩展 ·
    #    近 3 个交易日新生效的执行规则(#1147)· 在途预案死腿 / 腿价不一致(#1150)—— 每块单独兜底,整块失败不毁证据包
    try:
        from src.fetch.chain_night_pages import render_chain_pages

        lines.extend(render_chain_pages(t))
    except Exception as e:  # noqa: BLE001 · 新页失败不阻断证据包主体
        logger.warning(f"evidence_pack_render · 整链新页失败 · {type(e).__name__}: {e!s:.120}")
        lines.append(f"## 整链新页:渲染失败({type(e).__name__})· 状态 / 冒头 / 事件现查 MCP")
        lines.append("")
    # 🔴 DEC-341 派工单 E1 · 研判场全景席读的两页:十维市场读数 · 路径基率(各自开连接 · 各自兜底不毁包)
    from src.fetch.rd_pages import render_rd_pages

    lines.extend(render_rd_pages(t))
    # 🔴 DEC-341 派工单 E2 · 研判场与庭开场读的两页:在视野里没人答 · 昨天的记分(各自开连接 · 各自兜底不毁包)
    from src.fetch.scorecard_pages import render_score_pages

    lines.extend(render_score_pages(t))
    # 🔴 DEC-218 D6 · 方向内点火榜 + 今日点火共振(机械产 · 候选面 = 研判场建议 ∪ 本榜 · 读失败 ≠ 无点火)
    _face: dict[str, str] | None = None  # `#526`:F0-B 候补的候选面归属(点火榜那一半)
    if _board is not None:
        from src.fetch.direction_ignition import render_board

        _board_lines = render_board(_board)
        # 自洽核块插在榜页尾(共振页标题前),与 F0 页尾那一块同文 —— 两页各自看得见;
        # 找不到共振页标题(改了文案)⇒ 印在整页末尾,不因排版锚丢了块
        _cut = next(
            (i for i, ln in enumerate(_board_lines) if ln.startswith("## 今日点火共振")),
            len(_board_lines),
        )
        lines.extend(_board_lines[:_cut])
        lines.extend(_pack_consistency_lines(_mism, _common, page="点火榜"))
        lines.extend(_board_lines[_cut:])
        _face = {}
        for _dd in _board.get("directions") or []:
            for _r in _dd.get("rows") or []:
                _face.setdefault(str(_r["code"]), str(_dd["key"]))
    else:
        lines.extend(
            [
                "## 方向内点火榜(DEC-218 D6)",
                f"- 🔴 读取失败({type(_board_err).__name__})—— **不是「今日方向内无点火」**;"
                "候选面退回研判场建议,点火面走 `query_t1_qualifier` / `limit_list_daily` 直查",
                "",
            ]
        )
    # 🔴 DEC-257 ① · 研究选票回踩窗页(紧跟点火榜 · 点火当日在榜上,点火次日起本轮仍有效的都在这一页 · 距点火 / 离点火位只印 · DEC-314 A-1)
    try:
        from src.fetch.research_window import render_lines as _rw_lines

        # DEC-261 批 3 后半:回踩窗页两格「支撑 · 量化 · 上方筹码 / 签名 · 身份 · 弱手」(读数日行 · 缺位印「—」)
        _gs_win: dict[str, dict[str, Any]] = {}
        if _rwin and _rwin_day:
            try:
                from src.db.game_state import stock_state_map as _gs_map_w

                _gs_win = _gs_map_w(_rwin_day, sorted(_rwin))
            except Exception as _e:  # noqa: BLE001 · 博弈两格缺位只少两列,页照出
                logger.warning(
                    f"research_window · 博弈状态取数失败 · {type(_e).__name__}: {_e!s:.100}"
                )
        lines.extend(_rw_lines(_rwin, as_of=_rwin_day, err=_rwin_err, game=_gs_win))
        # DEC-257 unknown 出口 · 昨庭 unknown 候选 + 它自己写的解判读数(庭先核「解开了没有」)
        from src.fetch.research_window import render_observe_recheck, render_unknown_resolvers

        with db_session() as conn_u:
            lines.extend(render_unknown_resolvers(conn_u, t))
            # DEC-262 C1 · 昨庭 observe / reject 复核页(DEC-327 A-4:证伪命中进页首汇总表 · 终稿答两问)
            lines.extend(render_observe_recheck(conn_u, t))
    except Exception as e:  # noqa: BLE001
        lines.extend(
            [
                "## 研究选票回踩窗(DEC-257 ① · 候选面 · 许可面:可裁、不必答 · DEC-327)",
                f"- 🔴 渲染失败({type(e).__name__})—— **不是「今晚没有回踩窗的研究票」**",
                "",
            ]
        )
    # 🪞 2026-10-20 · 庭自评(近 10 晚 预裁名次 × 庭裁 × 否决类 ⇒ 之后表现 · 设计稿 DESIGN-2026-10-20 M3)——
    #    放在逐票旧裁定之前:先看自己哪一类判断最近在反向,再看每只票的旧话(页内读失败自己拉红)
    lines.extend(_render_court_selfcheck(t))
    # 🔴 ISSUE-0824D · 近 20 交易日庭对候选的旧裁定(人裁章 + 决策证伪段)—— 紧跟「昨庭复核」两页:
    #    那两页只覆盖上一夜,同票隔周再上桌靠这一页看见自己上一轮写的反证(页内读失败自己拉红)
    lines.extend(_render_court_history(t, set(listed) | set(_face or {}) | set(_rwin or {})))
    # ⭐ AUDIT-2026-08-31 A-08 · 换仓议案(**空也印**,让「今晚没有满档窗口」是一个读数)
    lines.extend(
        _render_displacement_block(shortlist.get("displacement_motions") or [], face=_face)
    )
    if risk_lines:  # 批0 0.3 · 段1 持仓法庭的机械输入 · 排在 F0 之后、方向页之前
        lines.extend(risk_lines)
        lines.append("")
    lines.extend(eq_lines)  # DEC-213 §1.4 · 持仓出场质量紧跟风险旗(段1 持仓法庭同一处读两张机械面)
    lines.append("")
    # DEC-218 D0 · 持仓页:每仓昨夜 cycle_phase + 读数行(段 A 每仓必答段 + 依据 ≥2 条)
    lines.extend(_holding_cycle_lines(t, shortlist.get("cycle_readings") or {}))
    lines.append("")
    # 2026-10-18 · 持仓 × 研究链(研究 → 持仓接缝):研判场开工前告诉普通位哪些仓在链上 · 收工后重渲带当夜持仓提示给段 A
    lines.extend(_holding_research_lines(t))
    lines.append("")
    # DEC-289 W1 / W4 · 主驱动与敞口组(只印不拦 · 同一线 / 同一风险源一眼看见)
    lines.extend(_render_driver_exposure(t, sorted(listed)))
    lines.append("")
    # 2026-10-18 · 研究层记分(研究预判机器账 · 研判场与庭读同一本账)
    lines.extend(_research_scorecard_lines(t))
    lines.append("")
    lines.extend(_render_direction_page(t, readings=shortlist.get("cycle_readings") or {}))
    lines.extend(_render_orphan_watch(t))
    # DEC-217 同批接线:两张「每天在产、LLM 侧无通道」的表 ⇒ 走机械层零预算落地
    lines.extend(_render_kill_precheck(t))
    lines.extend(
        _render_sellside_abandon(t)
    )  # DEC-263 E2 ② · 持仓卖方弃守读数(与预核页同班 · 独立块)
    lines.extend(
        _render_line_premise(t)
    )  # DEC-311 ④ · 主攻线前提复盘(与预核页同班 · 研判场自审 / 庭必答)
    lines.extend(_render_cluster_leads(t))  # DEC-227:庭也读 ⇒ 默认 top-5
    lines.extend(
        _render_court_prerank(t)
    )  # DEC-243 D1 → DEC-327 A-1:庭前机械预裁读数(按线分组 · 不印名次 · 必答只剩留席)
    # 🔴 `#425`:与上一页互补 —— 上一页是点火驱动,本页专收**慢涨盲区**
    lines.extend(_render_slow_mover_blind_spots(t))
    # DEC-229 ③(2026-09-16):第三页 · 事件驱动(重组 / 资产注入 / 控制权变更)· 只摆事实
    lines.extend(_render_restructuring_leads(t))
    lines.append("")
    full_dir = OUT_DIR / "full" / t.strftime("%Y%m%d")
    full_dir.mkdir(parents=True, exist_ok=True)
    lines.append("## 持仓与入围票渲染包(逐票指针 · 全文在第二个文件)")
    lines.append(
        "> 🔴 **主会话不要 Read 下面任何路径** —— 那是段2 sub-agent 的活(上下文纪律 · DEC-172)。"
        "每票两个指针:**渲染包**(价格/资金/筹码/估值锚/情绪相位/日历排雷 七段全文)与"
        "**深页**(60 日线 + 26 周线 + 20 日筹码演化 + 20 日资金五档 + LHB/大宗明细)。"
        "深研 sub-agent **必须** Read 该票的渲染包 + 深页,并回答深页内「形态判读要求」四项"
        "(结构位 / 量价关系 / 筹码位置 / 资金一致性)。"
    )
    index_lines: list[str] = []
    rendered_codes: set[str] = set()
    for pr in pack_rows:
        code = str(pr["code"])
        rendered = str(pr.get("rendered_md") or "")
        if code in listed:
            fp = full_dir / f"{code}.md"
            fp.write_text(f"# {code} 渲染包 · {t.isoformat()}\n\n{rendered}\n", encoding="utf-8")
            rendered_codes.add(code)
            tape = tape_paths.get(code)
            lines.append(
                f"- **{code}** 渲染包 `{fp.as_posix()}`"
                + (f" · 深页 `{tape}`" if tape else " · 深页 —(本票未产)")
            )
        else:
            index_lines.append(rendered.split("\n", 1)[0] if rendered else f"【{code}】—")
    lines.append("")
    missing_render = sorted(listed - rendered_codes)
    if missing_render:
        (logger.info if first_edition else logger.warning)(
            f"evidence_pack_render · F0 入围 {len(listed)} 只,渲染包缺 {len(missing_render)} 只:"
            f"{missing_render}(evidence_pack_daily 无对应行)"
            + (" · 首版设计内(原宇宙外的票 23:35 重建并入)" if first_edition else "")
        )
        lines.append("## ⚠️ 渲染包缺失自检(F0 入围但无渲染包文件)")
        lines.append(
            # 🔴 PLAN 1.17(DEC-210 · L1 F-06)· **两段图例合一**。本段原写「过门票**不可与
            #    其他候选同台比较**」,而上面 F0 表的图例写「`📄缺` 本身**不构成落选理由**」
            #    —— 同一份文件里两句互相矛盾,读的人只能挑一句信,而挑「不可比较」那句
            #    等于把「资料还没产」变成落选。
            #    「不可同台比较」是 **EV 排序时代**的遗物(那时排序要同源估值锚);
            #    DEC-198 之后 RR 只吃三价(entry/target/stop),深页缺不影响可裁性。
            f"缺 {len(missing_render)}/{len(listed)}:{', '.join(missing_render)} —— "
            "上游 `evidence_pack_daily` 当日无该 code 行。"
            "🔴 **`📄缺` = 无七段深页,不构成落选理由**(它是我们自己的时序,不是这只票的属性;"
            "几何 RR 只吃三价,不依赖深页)。**要深页就去读 tape / PG**,别因为缺它而不裁。"
        )
        lines.append("")
        # 头部也标一份(段0 只读文件头也能看见 · manifest.degraded_n 说的是 build 侧,不含本项)
        lines[0] += f" render_missing={len(missing_render)}"
    lines.append(
        "## 其余覆盖票索引(首行摘要 · 全包按 code 在本文件外无第二来源,深查走 PG query 工具)"
    )
    lines.extend(index_lines)
    body = "\n".join(lines)
    out_path.write_text(body, encoding="utf-8")
    # 批3 B3-8:主文件字符数进日志 = 该条的机械验证钩子(**len() 不是 wc -c** · 铁律38①)
    logger.info(
        f"evidence_pack_render · {out_path.name} 写盘 · 入围 {len(listed)} · 全包 {len(pack_rows)}"
        f" · 主文件 {len(body)} 字符 · 渲染包另存 {len(rendered_codes)} 份 → {full_dir.as_posix()}"
    )
    return {
        "status": "rendered",
        "trade_date": t.isoformat(),
        "path": str(out_path),
        "shortlist_n": len(listed),
        "packs_n": len(pack_rows),
        "missing_codes": missing_render,
    }


@scheduled_job(
    trigger="cron",
    operation="evidence_pack_render_late",
    trading_day_only=False,
    hour=20,
    minute=15,
    day_of_week="*",
)
def job_evidence_pack_render_late() -> dict[str, Any]:
    """20:15 · **纯重渲**(不重建)· 让 20:10 / 20:12 两班的产物进包(研判场 00:01 读的是 23:35 那次重建重渲 · 见下).

    🔴 2026-10-18 时序订正:研判场已从 20:30 挪到 00:01(DEC-269 · 夜链主干)⇒ 本班不再是研判场读的最后一版;
    21:15 ~ 22:55 的晚到重算由 23:35 `night_chain_jobs.job_evidence_pack_pre_mr_rebuild`(开庭夜 · 重建 + 重渲)带进研判场。
    下面的时序帐是本班建立时(研判场 20:30)的原理,「20:12 线索必须晚于 20:08 建包」那条至今成立。

    ## 为什么非有这一班不可(时序帐,别删)

    ```
    20:08 evidence_pack_build + 首渲   ← 此刻这两张表当天还是空的
    20:10 mechanical_precheck(kill_evening)
    20:12 ignition_cluster_leads
    20:15 ← 本班:重渲一次,两段落进包
    20:30 mainline_review 研判场开工(读包)
    23:00 daily_council 裁决庭开工(读包)
    ```

    🔴 **为什么不是「把那两班提前到 20:05」**:`ignition_cluster_leads` 的 docstring
    明写「**必须晚于 `evidence_pack_build` 20:08**」—— 它读的 `shortlist_daily`
    正是建包那一步落的库,早跑会读到**昨天**的池,而**读到旧的不会报错**
    (铁律 43.1 最毒的失效形态)。⇒ 动上游是把一个「没通道」的问题换成一个「读旧数据」的问题。

    🔴 **为什么不能只靠 22:00 起的 `evidence_pack_refresh`**:那一班有前置闸
    「**研判场未收工不重渲**」⇒ 它服务的是庭,不是研判场。而 `ignition_cluster_leads`
    的设计消费方**正是研判场**(`f0_nomination` 注释:「产新簇立项线索给**研判场**(≤3/晚)」)
    ⇒ 只靠 refresh,庭能看见而研判场永远看不见 —— **接了一半等于没接**(铁律 36.2)。

    ⚠️ **只重渲不重建**:重建要重新取全量行情与因子(20:08 那班的成本),
    而这两段读的是已经落库的表,重渲足够。
    """
    from src.core.time_utils import is_council_night, trading_day_or_none

    t = today_cn()
    trading_today = trading_day_or_none(t)
    if trading_today is None:  # 日历不可用 ⇒ 退周历近似(与建包两班同口径 · 不静默)
        logger.warning(f"evidence_pack_render_late · 交易日历不可用 ⇒ 退周历近似 · {t}")
        trading_today = t.weekday() < 5
    if not trading_today and not is_council_night(t):
        return {
            "status": "skip",
            "why": f"{t} 非交易日且非开庭夜(次一日历日不开市)· 当晚没有建包也没有研判场",
        }
    res = render_pack_file(t, first_edition=True)  # 20:15 仍是首版宇宙(23:35 才重建并入)
    logger.info(f"[evidence_pack_render_late] {t} 重渲完成 · {res}")
    return {"trade_date": str(t), **(res if isinstance(res, dict) else {})}


__all__ = [
    "build_shortlist",
    "job_evidence_pack_render_late",
    "position_discount",
    "render_pack_file",
    "rr_target_ref",
]
