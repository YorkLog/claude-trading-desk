"""博弈状态表(DEC-261 · 批 3 · F1 / D1 · 0-LLM · 19:54 市场级 · 19:57 票级)

## 它回答什么(比散户深一层的「底层真实情况」· 方案 §9.3 · 全部先作读数印出来、不进闸 · DEC-227)

| 列组 | 问题 | 尺度 |
|---|---|---|
| ① 有效流通 / 有效换手 | 今天到底换了多少**真**筹码(扣掉不会动的锁定盘) | d |
| ② 强手成本带 ‖ 筹码均价带 | 真强手(机构席 · 大宗 · 定增 · 增持 · 回购)的成本在哪 ‖ 筹码模型的均价在哪,现价各在它上面还是下面(🔴用户2026-10-30 拍板拆开:筹码是模型估算,不是强手 · 没有真来源 ⇒ 强手列 NULL) | w |
| ③ 20 日边际身份 | 这一段是谁在推、谁在走(机构 / 游资 / 外资 / 被动 / 融资盘) | d |
| ④ 被动盘 | 宽基 ETF 申赎按篮子权重落到这票上有多少钱 | d |
| ⑤ 弱手接盘度 | 户数 / 融资 / 人气 / 热搜 四件合起来,散户在不在接 | d |
| ⑥ 量化参与度(0281) | 盘中噪声是不是量化 / T0 的(上影线频率 · VWAP 回归半衰期 · 尾盘 15 分钟占比 · 分钟成交额变异系数)⇒ 腿型用收盘还是盘中 | d |
| ⑦ 上方 / 下方筹码密度(0281) | 突破位上面有多厚的供给(C5 否决读数)· 下方 5% 内有多少承接 | d |
| ⑧ 回踩支撑方(0281) | 回踩会落到谁的买区:下方筹码峰 / MA5 / MA10 / MA20 / VWAP −1σ / 融资强平带 / 强手成本带上沿 ⇒ C5 ③ 回踩限价 | d |
| ⑨ 供给日历(0281) | 未来 30 日解禁 ÷ 有效流通(减持预披露无源 · 标 data_gap) | d |
| ⑪ 结构分位三件(0282 · 批 4) | 有效换手 60 日分位(C5 ① 突破日 >p95 · DEC-272 ⑨ 起只印不否决)· 弱手接盘度 / 融资买入占比 60 日结构分位(C7 ≥p90 兑现腿收盘分批 · C8 >p90 减档)· 接盘度 Δ(C8 游资出口日) | d |
| ⑫ 卖方覆盖阶段 / 停更率(0283 · 批 6 E2) | 叙事已公开到什么程度(90 日家数 × 30 日增速 × 首发券商层级 ⇒ 未被发现 / 刚被发现 / 共识中 / 过度共识)· 覆盖券商 60 日无新报告占比 = 卖方弃守(kill 信号源)| w |
| ⑬ 机构关注度(0283 · 批 6 E2) | 谁在去调研(90 日机构家数分档 × 30 日增速 × 类型 fund / broker / insurance / private)⇒ 研究层排序与博弈四问 Q3 | w |
| ⑩ 派发 / 建仓签名(0281 · 0283 第六条「大宗机构接盘」) | D0 派发三判据的参与方版 / `accumulate` 的参与方版 · 三值 true / false / unknown(可算 <3 条 = unknown)· 与 DEC-253 三判据并排不替代 | d |

市场级七格 ⇒ `regime_label` 四选一(原还出 `risk_budget_factor` 接仓位 · 列已删 2026-11-01 · 🔴 DEC-283 R8 起市场级仓位系数退役、恒 1.0,环境只由环境档管一次;七格读数与标签照产只印)。

## 口径(F1 拍板 2026-10-02)

锁定 = 控股股东及一致行动人全部 + 国家队系(汇金 / 证金 / 国新 / 诚通)+ 社保 / 养老 / 年金 + 未解禁限售(不在流通股本里,天然不算);
保险 / 公募 / QFII 仅当**连续 ≥2 个季末持股不变**才算锁定;HKSCC(北向)按自由流通算。
`top10_floatholders_periodic` 只有 531 只 × 2 季(iFinD 拉取面)⇒ 没有前十大的票退 iFinD `free_share`,并把 `eff_float_basis` 标 `free_share_fallback` —— **读数要带 basis 看**。
一致行动人没有字段 ⇒ 用「与控股股东同名前缀 ≥4 字」近似,写进 `locked_detail` 让人看得见。

## 判据五件(铁律 50)—— 本模块常量全部登记 `constant_registry`(`scripts/seed_constant_registry.py` · 初值来源 = 逻辑 / 结构分位,不是回测最优)
"""

from __future__ import annotations

import json
import math
import re
import statistics
from collections import defaultdict
from collections.abc import Mapping
from datetime import date, timedelta
from typing import Any

from src.calendar.trade_calendar import lookback_floor
from src.core.etf_index_map import index_code_of, national_team_codes
from src.core.logging import get_logger
from src.core.reading_calibers import MIN_PLAUSIBLE_HOLDERS
from src.core.time_utils import today_cn
from src.db.decision_observations import PRERANK_FACE_SQL
from src.db.game_state import hot_keyword_heat, upsert_market_state, upsert_stock_states
from src.db.lhb_pg import (
    counted_lhb_rows,
    dedupe_seat_rows,
    lhb_trade_days,
    seat_identity,
    seat_key,
)
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

# ──────────────────────── 常量(判据五件 ① 定义 · 登记见 seed_constant_registry)────────────────────────
#: 强手成本带回看窗(交易日)· 大宗 / 机构席位 LHB 看这么久;定增 / 增持 / 回购看 365 自然日
STRONG_COST_WINDOW_TD = 60
#: 🔴用户2026-10-30 拍板(数据彻查 C1 · 现查 @10-29:有 `strong_cost_mid` 的 1,095 只里 637 只只有筹码来源)· 强手成本带只认这五家真来源
#: ⚠️ 重大变更需用户当场拍板 · 规则 `desk.stop_anchor_strong_cost` · 把筹码放回来 = 止损锚与派发签名重新量筹码模型
STRONG_COST_SOURCES: tuple[str, ...] = (
    "block_inst",
    "lhb_inst_vwap",
    "placement",
    "holder_increase",
    "repurchase",
)
#: 筹码模型两个均价(`chip_cost_*` 列 · 给人和模型看时叫「筹码均价」· 不许叫强手)
CHIP_COST_SOURCES: tuple[str, ...] = ("chip_weight_avg", "chip_cost50")
#: 回购均价相对回购期末收盘价的最大偏离(比例)· 超出 ⇒ 不是二级市场回购(授予价注销 / 单位错位),不进强手成本带
REPURCHASE_MKT_DEV_MAX = 0.3
#: 边际身份回看窗(交易日)
IDENTITY_WINDOW_TD = 20
#: 保险 / 公募 / QFII 要连续几个季末持股不变才算锁定
CONDITIONAL_LOCK_QUARTERS = 2
#: 市场级:有效换手 60 日分位 ≥ 此 = 「放量」(增量普涨的必要条件)
TURNOVER_HOT_PCTILE = 0.6
#: 市场级:有效换手 60 日分位 < 此 = 「缩量」(存量博弈)
TURNOVER_COLD_PCTILE = 0.4
#: 市场级:大宗机构接盘占比 ≥ 此 ⇒ 机构主导的必要条件(2026-10-03 0.5 → 0.45 ≈ 4~9 月 125 日分布 p75 0.463 ·用户授权按回放重标 · `#795`)
INST_TAKE_RATIO_MIN = 0.45
#: 市场级:涨停池 top1 簇家数占比 ≥ 此 ⇒ 游资接力的必要条件(2026-10-03 0.25 → 0.10 · 只读回算 2026-01-05 ~ 09-30 共 181 日 p75 0.110、近 90 日 p75 0.1056 · 0.25 只有 2/181 日够得着 · `#795` · 每季按近 90 日 p75 复审)
TOP1_CONC_MIN = 0.10
#: 国家队回归:沪深300 当日跌幅 ≥ 此(%)算「大跌日」
NT_BIG_DROP_PCT = 1.0
#: 国家队回归:七只旗舰 ETF 当日净申购 ≥ 此(元)
NT_RETURN_YUAN = 5_000_000_000.0
VOLUME_AXIS_WINDOW_TD = 20
#: 缩量持续判据:窗口内非增量普涨日占比 ≥ 此 ⇒ 缩量持续(初值 = 回填 07-17 55% / 07-24 75% 之间那条线 · 见上)
VOLUME_AXIS_COLD_SHARE = 0.75
#: 窗口内有标签的天数少于此 ⇒ 不判(系数 1.0 · 读数如实标「样本不足」)
VOLUME_AXIS_MIN_DAYS = 10
# 🪦 量能轴两档仓位系数 `VOLUME_AXIS_RISK_FACTORS`(缩量持续 0.8 / 常态 1.0)与「+1 档」档序 `RISK_FACTOR_LADDER`
#    DEC-283 R8 起不乘进风险预算、0 处读 ⇒ DEC-342 死件确认删(12-03 · 普查第 3 项);量能轴「缩量持续」**标签**照活(风格逆风必答门)
#: 市场级以「全市场自由流通市值」作分母的格:当日 daily_basic 行数 ÷ daily_quotes 行数 < 此 ⇒ 不算(2026-10-03 升级质量复核
#: · 06-16 / 06-26 只有 1 行 ⇒ 两融 5 日 Δ 算出 194% / 225%)· 0.8 = 缺两成就不可比(逻辑锚点 · 正常交易日实测 ≈1.0)
MARKET_DENOM_MIN_COVERAGE = 0.8

# ── 第二批列常量(0281 · 批 3 后半 · 全部登记 seed_constant_registry · 初值 = 逻辑锚点不是回测最优)──
#: ⑥ 尾盘窗口:14:45 起算「尾盘 N 分钟成交占比」
QUANT_LAST_MIN = 15
#: ⑥ 1 分钟 K 上影线算「冲高被压回」的最小幅度(占收盘价 %)
QUANT_SHADOW_MIN_PCT = 0.15
#: ⑥ 四件归一锚点 {件: (0 分处, 1 分处)} · 两端线性夹取;半衰期 / 变异系数越小越像量化,所以 1 分处更小
QUANT_NORM_ANCHORS: dict[str, tuple[float, float]] = {
    "upper_shadow_freq": (0.20, 0.50),
    "vwap_halflife_min": (60.0, 10.0),
    "last15_amt_share": (0.08, 0.20),
    "minute_amt_cv": (2.0, 0.8),
}
#: ⑦ 上方筹码密度两个带宽(现价之上 +5% / +10%)
OVERHEAD_BANDS_PCT: tuple[float, float] = (5.0, 10.0)
#: ⑦⑧ 下方筹码密度 / 下方筹码峰搜索带(现价之下 5%)
BELOW_CHIP_BAND_PCT = 5.0
#: ⑦b 上方套牢真实成交核对(2026-11-12 · 读数标注 · 不是闸):供应商筹码模型对复牌后 / 高换手票衰减太快
#:   (002388 模型上方 +5% 0.52% · 10-22 ~ 10-27 在 6.6 ~ 7.5 元真实成交约 25.6 亿;11-11 抽核 894 只:模型 2% ~ 10% 那档
#:   三分之一近 20 日上方 10% 区间真实成交换手 ≥ 有效流通 15%)⇒ 用 `daily_quotes` 近 OVERHEAD_REAL_WINDOW_TD 个交易日
#:   典型价 (高 + 低 + 收) / 3 落在 (现价, 现价 × (1 + 带宽)] 的那些天的成交量 ÷ 有效流通股 与模型 +10% 带并排
OVERHEAD_REAL_WINDOW_TD = 20
#: 真实 − 模型 ≥ 此(百分点)⇒ 印「⚠ 模型可能低估上方套牢」(只印不否决)
OVERHEAD_UNDERSTATE_GAP_PP = 20.0
#: ⑧ 融资强平带系数:维持担保比例 130% ÷(自有 1 + 融资 1)= 0.65 × 融资盘估算成本
MARGIN_LIQ_RATIO = 0.65
#: ⑨ 供给日历窗(自然日)
SUPPLY_WINDOW_DAYS = 30
#: ⑩ 签名可判的最少条数(少于它写 unknown · 哲学第 7 条「答不出写 unknown」)
SIG_MIN_CONDITIONS = 3
#: ⑩ 派发签名「弱手接盘度高」线(0~100)
SIG_RETAIL_ABSORB_MIN = 60.0
#: ⑩ 建仓签名「缩量回踩」量比线(5 日均量 ÷ 20 日均量)
SIG_SHRINK_VOL_RATIO = 0.8
#: 批 4(DEC-262 · 0282)· 60 日结构分位的回看窗(自然日 · 全宇宙汇总分布 · 表只积了几日时 = 近似横截面)
PCTILE_POOL_DAYS = 90
#: 筹码分布读取回落窗(自然日)· 2026-10-03:19:57 第一遍读 ≤ td 最近一行(晚间槽当日行 ~20:01 才落),22:00 重算换当日
CHIP_DIST_FALLBACK_DAYS = 7
#: ⑩ 签名三值词表
SIG_VALUES: tuple[str, ...] = ("true", "false", "unknown")
# ── 批 6 E2(DEC-263 · 0283 · 2026-10-03)· 卖方覆盖阶段 / 停更率 / 机构关注度(初值 = 2026-10-02 截面分位 · 周会念读数 · 改参走变更日志)──
#: ⑫ 卖方覆盖:近 90 日 stock 类研报券商家数 ≤ 此 = just_discovered(截面 n=1,561 覆盖票 · p50=1 · p80=3)
SELLSIDE_JUST_MAX = 2
#: ⑫ 卖方覆盖:90 日家数 ≥ 此 = over_consensus(截面 p95=5 · max 12)
SELLSIDE_OVER_MIN = 5
#: ⑫ 卖方覆盖:30 日家数 − 前 30 日 ≥ 此 ∧ 已 >SELLSIDE_JUST_MAX 家 ⇒ 也判 over_consensus(覆盖在 30 日内加速 = 叙事已公开)
SELLSIDE_SURGE_DELTA = 3
#: ⑫ 停更率:近 180 日覆盖券商 ≥ 此才算得出停更率(少于它写 None · 「3 家里 2 家停更」才有意义)
SELLSIDE_STALE_MIN_COV = 3
#: ⑫ 停更:券商最近一份报告距数据日 > 此(自然日)= 该券商已停更
SELLSIDE_STALE_DAYS = 60
#: ⑫ 卖方弃守线:停更率 ≥ 此 ⇒ kill 预核 scope sellside_abandon 命中(截面 n=458 · p50=0 · p80=0.33 · p90=0.50)
SELLSIDE_ABANDON_RATIO = 0.5
#: ⑫ 研报表落后数据日超过此(自然日)⇒ 卖方阶段写 None(表没跟上不是「没人覆盖」)
SELLSIDE_TABLE_LAG_MAX_DAYS = 10
#: ⑬ 机构关注度:近 90 日调研机构家数 ≥ 此 = warm(截面 n=2,340 · p80=18)
INST_ATT_WARM_MIN = 18
#: ⑬ 机构关注度:近 90 日调研机构家数 ≥ 此 = heavy(截面 p90=39)
INST_ATT_HEAVY_MIN = 39
#: ⑬ 机构关注度:30 日家数 − 前 30 日 ≥ 此 = rising(升温)
INST_ATT_RISING_DELTA = 5
#: ⑫ 卖方阶段词表 · ⑬ 关注度词表
SELLSIDE_STAGES: tuple[str, ...] = (
    "undiscovered",
    "just_discovered",
    "consensus",
    "over_consensus",
)
INST_ATT_STAGES: tuple[str, ...] = ("none", "light", "warm", "heavy")
#: ⑬ 调研机构类型归并(institution_survey.org_type → 五类)
SURVEY_TYPE_MAP: dict[str, str] = {
    "基金管理公司": "fund",
    "证券公司": "broker",
    "保险资产管理公司": "insurance",
    "寿险公司": "insurance",
    "财产保险公司": "insurance",
    "保险公司": "insurance",
    "投资公司": "private",
    "资产管理公司": "private",
    "创业投资公司": "private",
    "信托公司": "private",
    "其它金融公司": "other",
    "期货经纪公司": "other",
    "其它": "other",
}

REGIME_LABELS: tuple[str, ...] = ("机构主导", "游资接力", "存量博弈", "增量普涨")
#: 🔴 DEC-321(2026-10-31 · 数据完整性审计 T7)第五个取值 = 「数据缺」:有效换手分位 / 增量资金两格缺(烧穿日 `free_share` 空 ⇒ 全空)时,
#: 没有任何正向规则命中 ≠ 「无主导信号」—— 原写法落到缺省「存量博弈」且无缺失角标(10-30 周日夜庭读烧穿的周五)。
#: 不属于 `REGIME_LABELS`(那是四个真标签);量能轴 `volume_axis` 不把它算进有标签天数(缺失不是「非增量普涨」)。
REGIME_DATA_MISSING = "数据缺"
#: 🔴 全盘复盘 12-03 · A4 / M043:卡面与读口的显示名(库里的枚举值不改 · 读方多 · 只改显示层)——
#:   「增量普涨」只看「宽基 ETF 扣国家队净申购 > 0 ∨ 两融 5 日 Δ > 0」一条弱腿 + 放量分位 ⇒ 改名「资金净流入普涨(宽基或两融)」
REGIME_DISPLAY: dict[str, str] = {"增量普涨": "资金净流入普涨(宽基或两融)"}
REGIME_DISPLAY_NOTE = "背景 · 不进打法表开关"


def regime_display(label: str | None) -> str:
    """市场格局标签的显示名(纯函数 · 库值 ⇒ 人话 · 其余原样)."""
    return REGIME_DISPLAY.get(str(label or ""), str(label or "—"))


IDENTITIES: tuple[str, ...] = ("inst", "hotmoney", "foreign", "passive", "margin_retail")

_NT_RE = re.compile(r"汇金|证金|中证金融|国新|诚通|梧桐树|外汇管理局")
_PENSION_RE = re.compile(r"社保|养老|年金")
_HK_RE = re.compile(r"香港中央结算|HKSCC", re.I)
_QFII_RE = re.compile(r"QFII|合格境外|RQFII", re.I)
_PENSION_TYPES = frozenset({"社保基金、社保机构", "基本养老保险基金", "企业年金"})
_CONDITIONAL_TYPES = frozenset(
    {
        "保险投资组合",
        "保险资管产品",
        "金融机构—保险公司",
        "保险公司",
        "开放式投资基金",
        "其他金融产品",
        "基金专户理财",
        "基金管理公司",
        "券商集合资产管理计划",
        "资产管理公司",
        "信托公司集合信托计划",
        "信托公司单一证券信托",
    }
)
_CONTROLLER_LIKE_TYPES = frozenset({"一般企业", "国资局", "投资公司", "自然人", "风险投资公司"})
_INST_SEAT = "机构专用"


def _f(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# ════════════════════════════════════════════════════════════════
# ① 有效流通(纯函数)
# ════════════════════════════════════════════════════════════════


def classify_holder(name: str, holder_type: str | None, controller_name: str | None) -> str:
    """一个前十大流通股东 → 类别:controller / national_team / pension / hk_free / conditional / other."""
    n = str(name or "")
    t = str(holder_type or "")
    if _HK_RE.search(n):
        return "hk_free"
    if _NT_RE.search(n):
        return "national_team"
    if t in _PENSION_TYPES or _PENSION_RE.search(n):
        return "pension"
    if controller_name and (
        n == controller_name or (len(controller_name) >= 4 and n[:4] == controller_name[:4])
    ):
        return "controller"
    if t in _CONDITIONAL_TYPES or _QFII_RE.search(n):
        return "conditional"
    return "other"


def locked_shares(
    holders_by_quarter: dict[str, list[dict[str, Any]]], controller_name: str | None
) -> tuple[float, dict[str, Any]]:
    """最近一季前十大流通股东 → (锁定股数, 明细) · 保险 / 公募 / QFII 要连续 CONDITIONAL_LOCK_QUARTERS 季持股不变.

    `holders_by_quarter` = {end_date: [{holder_name, holder_type, hold_amount, hold_change}]};没有控股股东名时
    把最近一季**第一大流通股东**(类型像法人 / 自然人)当控股股东(写进明细 `controller_inferred=True`)。
    """
    if not holders_by_quarter:
        return 0.0, {"holders_quarter": None}
    quarters = sorted(holders_by_quarter)
    latest = holders_by_quarter[quarters[-1]]
    prevs = [holders_by_quarter[q] for q in quarters[:-1]][-(CONDITIONAL_LOCK_QUARTERS - 1) :]
    ctrl = controller_name
    inferred = False
    if not ctrl:
        top = max(latest, key=lambda r: _f(r.get("hold_amount")) or 0.0, default=None)
        if (
            top
            and str(top.get("holder_type") or "") in _CONTROLLER_LIKE_TYPES
            and not _HK_RE.search(str(top.get("holder_name") or ""))
        ):
            ctrl = str(top.get("holder_name") or "")
            inferred = True
    detail: dict[str, Any] = {
        "holders_quarter": quarters[-1],
        "controller_name": ctrl,
        "controller_inferred": inferred,
        "controller": 0.0,
        "national_team": 0.0,
        "pension": 0.0,
        "conditional_locked": 0.0,
        "conditional_free": 0.0,
        "hk_free": 0.0,
        "other": 0.0,
        "names": {"controller": [], "national_team": [], "pension": [], "conditional_locked": []},
    }
    prev_amounts: list[dict[str, float]] = [
        {str(r.get("holder_name")): (_f(r.get("hold_amount")) or 0.0) for r in p} for p in prevs
    ]
    locked = 0.0
    for r in latest:
        name = str(r.get("holder_name") or "")
        amt = _f(r.get("hold_amount")) or 0.0
        cls = classify_holder(name, r.get("holder_type"), ctrl)
        if cls in ("controller", "national_team", "pension"):
            detail[cls] += amt
            detail["names"][cls].append(name)
            locked += amt
        elif cls == "conditional":
            # 连续 CONDITIONAL_LOCK_QUARTERS 季末持股不变 = 上一季同名股东在且数量相等;上一季没它 / 数量变了都不锁
            # (`hold_change` 列缺失率高且与跨季比对不是同一个量,不拿它当证据)
            unchanged = len(prev_amounts) >= CONDITIONAL_LOCK_QUARTERS - 1 and all(
                abs(pa.get(name, -1.0) - amt) < 1.0 for pa in prev_amounts
            )
            if unchanged:
                detail["conditional_locked"] += amt
                detail["names"]["conditional_locked"].append(name)
                locked += amt
            else:
                detail["conditional_free"] += amt
        elif cls == "hk_free":
            detail["hk_free"] += amt
        else:
            detail["other"] += amt
    return locked, detail


def eff_float(
    float_share: float | None, free_share: float | None, locked: float, has_holders: bool
) -> tuple[float | None, str]:
    """→ (有效流通股, basis)."""
    if has_holders and float_share:
        eff = float_share - locked
        if eff <= 0:
            eff = (
                min(float_share, free_share or float_share) * 0.5
            )  # 扣过头(前十大口径与流通股本不同源)⇒ 不出负数,标 basis
            return eff, "top10_locked_overshoot"
        return eff, "top10_locked"
    if free_share:
        return free_share, "free_share_fallback"
    if float_share:
        return float_share, "float_share_only"
    return None, "no_share_data"


# ════════════════════════════════════════════════════════════════
# ② 强手成本带(纯函数)
# ════════════════════════════════════════════════════════════════


def strong_cost_band(
    sources: dict[str, float | None],
) -> tuple[float | None, float | None, float | None]:
    """一组锚价 → (中位, 下沿, 上沿)(纯函数 · 真强手带与筹码均价带同一算法 · 🔴 进来的是哪组由调用方分开 · `split_cost_sources`)."""
    vals = [v for v in sources.values() if v is not None and v > 0]
    if not vals:
        return None, None, None
    return round(statistics.median(vals), 4), round(min(vals), 4), round(max(vals), 4)


# rule:desk.stop_anchor_strong_cost
def split_cost_sources(
    sources: dict[str, float | None],
) -> tuple[dict[str, float | None], dict[str, float | None]]:
    """全部锚价 → (真强手来源, 筹码模型来源)(纯函数 · 回算脚本读旧行 `strong_cost_sources` 同一份 · 未知键归不进任何一边)."""
    strong = {k: sources.get(k) for k in STRONG_COST_SOURCES if k in sources}
    chip = {k: sources.get(k) for k in CHIP_COST_SOURCES if k in sources}
    return strong, chip


def px_vs_cost_pct(close: float | None, mid: float | None) -> float | None:
    """现价相对一条成本带中枢的 %(纯函数 · 任一缺 ⇒ None)."""
    return round((close / mid - 1.0) * 100.0, 4) if (close and mid) else None


def repurchase_is_market(avg_px: float, close: float | None) -> bool:
    """回购均价是不是二级市场成交价:有当时收盘价且偏离 ≤ `REPURCHASE_MKT_DEV_MAX` · 无收盘价 ⇒ 核不了,不收."""
    if not close or close <= 0 or avg_px <= 0:
        return False
    return (
        abs(avg_px / close - 1.0) <= REPURCHASE_MKT_DEV_MAX + 1e-9
    )  # 浮点边界(13.0 / 10.0 − 1 = 0.30000000000000004)


def _wavg(pairs: list[tuple[float, float]]) -> float | None:
    """(price, weight) 加权均价 · 权重全 0 退简单均."""
    pairs = [(p, w) for p, w in pairs if p is not None and p > 0]
    if not pairs:
        return None
    tw = sum(w for _p, w in pairs if w and w > 0)
    if tw <= 0:
        return round(sum(p for p, _w in pairs) / len(pairs), 4)
    return round(sum(p * w for p, w in pairs if w and w > 0) / tw, 4)


# ════════════════════════════════════════════════════════════════
# ③ 身份 · ④ 被动 · ⑤ 弱手(纯函数)
# ════════════════════════════════════════════════════════════════


def lhb_identity_nets(
    lhb_rows: list[dict[str, Any]],
    hm_seat: dict[tuple[Any, str], tuple[str, float | None]],
    gaps: list[tuple[Any, str, str]] | None = None,
) -> tuple[float, float]:
    """龙虎榜席位 → (外资净额, 游资净额)(纯函数 · 2026-10-08 · 缺位见 `gaps` / `identity_gap_note`).

    `lhb_rows` 已先按 `lhb_pg.counted_lhb_rows` 只留算数的榜(同一天的买卖额只算一次 · 台账 #1250 ①)、
    再按 `lhb_pg.dedupe_seat_rows` 去重(买卖两榜同席同额只留一行);`hm_seat` 里只在被剔窗口榜上的席位已由调用方拿掉;
    `hm_seat` = {(交易日, 归一席位名): (派系名, 派系表净额)}(iFinD ∪ tushare · iFinD 优先)。
    身份按 `lhb_pg.seat_identity` 判(只认派系名 · 2026-11-06 起不看问财营业部类型 · 境外机构 / 量化 / 股通不算游资);
    金额取榜单行,派系表只认人。🔴 2026-11-23(台账 #1250 第三轮 · 主会话定案):派系表里有、榜单席位表没对上的席位
    **不再用派系表自己的净额补**(派系表没有榜别列,两榜同在的日子它的净额可能是三日累计那份)⇒ 那几席(认作游资 / 外资的)
    追加进 `gaps`(给了才填 · [(日, 席位, 派系名)])· 读方记缺位并在读数里写明(博弈表 `as_of.identity_faction_gap` ·
    一致看多 `inputs_presence.identity_faction_gap_20d`)。只在不算数的榜上的席位调用方已从 `hm_seat` 拿掉(不是缺位)。
    """
    foreign = hot = 0.0
    seen: set[tuple[Any, str]] = set()
    for r in lhb_rows:
        sk = (r["trade_date"], seat_key(r.get("exalter")))
        seen.add(sk)
        # rule:data.lhb_seat_identity_by_faction
        who = seat_identity(r.get("exalter"), (hm_seat.get(sk) or ("",))[0])
        if who == "foreign":
            foreign += _f(r.get("net_buy")) or 0.0
        elif who == "hotmoney":
            hot += _f(r.get("net_buy")) or 0.0
    if gaps is not None:
        gaps.extend(
            sorted(
                (sk[0], sk[1], hm_name)
                for sk, (hm_name, _net) in hm_seat.items()
                if sk not in seen and seat_identity(None, hm_name) in ("hotmoney", "foreign")
            )
        )
    return foreign, hot


#: 博弈表行 `as_of` 里的缺位说明键(读数行 `game_state_lines` 读它)
IDENTITY_GAP_KEY = "identity_faction_gap"


def identity_gap_note(gaps: list[tuple[Any, str, str]]) -> str | None:
    """缺位一句(纯函数):派系表有、龙虎榜明细无 N 席(派系名)· 不拿派系表金额兜底 · 无缺位 ⇒ None."""
    if not gaps:
        return None
    names = "/".join(sorted({g[2] for g in gaps}))
    return f"派系表有、龙虎榜明细无 {len(gaps)} 席({names})· 不拿派系表金额兜底"


def identity_roles(net: dict[str, float | None]) -> tuple[str, str]:
    """五路 20 日净额 → (买方, 卖方) · 全 None ⇒ ('unknown', 'unknown') · 无正净额买方 none · 无负净额卖方 none."""
    known = {k: v for k, v in net.items() if v is not None}
    if not known:
        return "unknown", "unknown"
    pos = {k: v for k, v in known.items() if v > 0}
    neg = {k: v for k, v in known.items() if v < 0}
    buyer = max(pos, key=lambda k: pos[k]) if pos else "none"
    seller = min(neg, key=lambda k: neg[k]) if neg else "none"
    return buyer, seller


def _clip01(x: float) -> float:
    return max(0.0, min(1.0, x))


def retail_absorb(parts: dict[str, float | None]) -> tuple[float | None, dict[str, Any]]:
    """四件 → 0~100 · 缺件如实 · 归一规则写死在这里(判据五件 ② 口径).

    holders_delta_pct(两次披露间户数变化 %):+5% → 1.0 · −5% → 0(线性)
    margin_buy_share(20 日融资买入 ÷ 成交额):0 → 0 · 0.15 → 1.0
    hot_rank_delta(5 日人气名次上升**按榜长缩放后**的格数 · `analytics.consensus.hot_rank_scaled_delta` · 半个榜 ⇒ ±50 · 正 = 上升):0 → 0.5 · +50 → 1.0 · −50 → 0;不在榜 = None
    hot_keyword_heat(当日热搜概念热度 Σ):0 → 0 · 100 → 1.0
    """
    norm: dict[str, float | None] = {
        "holders_delta_pct": None
        if parts.get("holders_delta_pct") is None
        else _clip01((parts["holders_delta_pct"] + 5.0) / 10.0),  # type: ignore[operator]
        "margin_buy_share": None
        if parts.get("margin_buy_share") is None
        else _clip01(parts["margin_buy_share"] / 0.15),  # type: ignore[operator]
        "hot_rank_delta": None
        if parts.get("hot_rank_delta") is None
        else _clip01(0.5 + parts["hot_rank_delta"] / 100.0),  # type: ignore[operator]
        "hot_keyword_heat": None
        if parts.get("hot_keyword_heat") is None
        else _clip01(parts["hot_keyword_heat"] / 100.0),  # type: ignore[operator]
    }
    have = [v for v in norm.values() if v is not None]
    score = round(100.0 * sum(have) / len(have), 2) if have else None
    return score, {"raw": parts, "norm": norm, "coverage": f"{len(have)}/4"}


# ════════════════════════════════════════════════════════════════
# 市场级(纯函数)
# ════════════════════════════════════════════════════════════════


def pctile(values: list[float], x: float) -> float | None:
    """x 在 values 里的分位(0~1 · 小于等于 x 的占比)· 样本 <10 返 None."""
    vals = [v for v in values if v is not None]
    if len(vals) < 10:
        return None
    return round(sum(1 for v in vals if v <= x) / len(vals), 4)


def classify_regime(cells: dict[str, Any]) -> tuple[str | None, dict[str, Any]]:
    """七格 → 四标签之一 · 规则顺序即优先级 · 命中规则与读数并排进 basis(可为假)."""
    p = cells.get("eff_turnover_pctile_60d")
    passive = cells.get("passive_broad_yuan")
    margin = cells.get("margin_delta5_pct")
    hot_inst = cells.get("lhb_hot_minus_inst_ratio")
    conc = cells.get("top1_cluster_concentration")
    take = cells.get("block_inst_take_ratio")
    inst_net = cells.get("lhb_inst_net_yuan")
    basis: dict[str, Any] = {
        "cells": {
            k: cells.get(k)
            for k in (
                "eff_turnover_pctile_60d",
                "passive_broad_yuan",
                "margin_delta5_pct",
                "lhb_hot_minus_inst_ratio",
                "top1_cluster_concentration",
                "block_inst_take_ratio",
                "block_inst_inst_ratio",
                "lhb_inst_net_yuan",
            )
        },
        "thresholds": {
            "TURNOVER_HOT_PCTILE": TURNOVER_HOT_PCTILE,
            "TURNOVER_COLD_PCTILE": TURNOVER_COLD_PCTILE,
            "INST_TAKE_RATIO_MIN": INST_TAKE_RATIO_MIN,
            "TOP1_CONC_MIN": TOP1_CONC_MIN,
        },
    }
    if p is None and hot_inst is None and take is None:
        basis["rule"] = "insufficient_cells"
        return None, basis
    passive_ex_nt = None if passive is None else passive - (cells.get("nt_flow_yuan") or 0)
    basis["cells"]["passive_broad_ex_nt_yuan"] = passive_ex_nt
    if (
        p is not None
        and p >= TURNOVER_HOT_PCTILE
        and ((passive_ex_nt or 0) > 0 or (margin or 0) > 0)
    ):
        basis["rule"] = "放量 ∧(宽基 ETF 扣国家队七只后净申购 ∨ 两融净增)⇒ 增量普涨"
        return "增量普涨", basis
    if hot_inst is not None and hot_inst > 0 and conc is not None and conc >= TOP1_CONC_MIN:
        basis["rule"] = "LHB 游资净买 > 机构 ∧ top1 簇家数占涨停池 ≥ TOP1_CONC_MIN ⇒ 游资接力"
        return "游资接力", basis
    # 🔴 2026-10-03(`#795`):原「机构席净买 ≥ 游资」—— 龙虎榜是大涨大跌票的榜,游资几乎天天净买更多(125 日 p25 仍为正)
    #    ⇒ 改看机构专用席**自己**净买 > 0(125 日 37 天为正);接盘线 0.45。
    if take is not None and take >= INST_TAKE_RATIO_MIN and inst_net is not None and inst_net > 0:
        basis["rule"] = "大宗机构接盘 ≥ 线 ∧ 龙虎榜机构专用席净买 > 0 ⇒ 机构主导"
        return "机构主导", basis
    if p is not None and p < TURNOVER_COLD_PCTILE:
        basis["rule"] = "缩量(60 日分位 < 0.4)⇒ 存量博弈"
        return "存量博弈", basis
    # 🔴 DEC-321:缺省「存量博弈」只在**该判的格都在**时成立。放量判断要有效换手分位;放量时要排除「增量资金」还得有宽基 / 两融至少一路。
    missing = regime_missing_cells(cells)
    if missing:
        basis["rule"] = (
            f"数据缺:{'、'.join(missing)} 缺 ⇒ 不走缺省「存量博弈」(无法排除增量普涨 / 缩量)"
        )
        basis["missing_cells"] = missing
        return REGIME_DATA_MISSING, basis
    basis["rule"] = "无主导信号 ⇒ 存量博弈(缺省)"
    return "存量博弈", basis


def regime_missing_cells(cells: dict[str, Any]) -> list[str]:
    """缺省分支的前提格是否齐(纯函数)· 返缺的格名(空 = 齐)."""
    p = cells.get("eff_turnover_pctile_60d")
    missing: list[str] = []
    if p is None:
        missing.append("有效换手 60 日分位")
    elif (
        p >= TURNOVER_HOT_PCTILE
        and cells.get("passive_broad_yuan") is None
        and cells.get("margin_delta5_pct") is None
    ):
        missing.append("宽基 ETF 净申购与两融 5 日 Δ(放量日无法排除增量资金)")
    return missing


def volume_axis(labels: list[str | None]) -> dict[str, Any]:
    """量能轴持续度(DEC-270 ②)· `labels` = 近 N 个交易日的 regime_label(**时间正序 · 含当日**)· 纯函数.

    返 {state: '缩量持续' | '常态' | None, non_incr_share, n_days, days_since_incr, window}:
    - `non_incr_share` = 窗口内「非增量普涨」天数 ÷ 有标签天数;
    - `days_since_incr` = 距最近一个增量普涨日的交易日数(窗口里没有 ⇒ None,读法「> 窗口」);
    - 有标签天数 < VOLUME_AXIS_MIN_DAYS ⇒ state=None(不判 · 系数 1.0)。
    """
    win = list(labels[-VOLUME_AXIS_WINDOW_TD:])
    # 「数据缺」(DEC-321)不是标签:缺失日不算「非增量普涨」,也不算有标签天数
    win = [None if x == REGIME_DATA_MISSING else x for x in win]
    valid = [x for x in win if x]
    n = len(valid)
    out: dict[str, Any] = {"window": VOLUME_AXIS_WINDOW_TD, "n_days": n}
    since = None
    for i, x in enumerate(reversed(win)):
        if x == "增量普涨":
            since = i
            break
    out["days_since_incr"] = since
    if n < VOLUME_AXIS_MIN_DAYS:
        out.update(state=None, non_incr_share=None)
        return out
    share = round(sum(1 for x in valid if x != "增量普涨") / n, 4)
    out["non_incr_share"] = share
    out["state"] = "缩量持续" if share >= VOLUME_AXIS_COLD_SHARE else "常态"
    return out


# ════════════════════════════════════════════════════════════════
# 第二批列 · 纯函数(0281 · 每个都可单测 · 全部返「值 + 依据」)
# ════════════════════════════════════════════════════════════════


def board_pct(code: str) -> float:
    """板幅 %:创业板 / 科创板 20 · 北交所 30 · 其余 10(ST 5% 这里不认,签名判据用它只差一档)."""
    c = str(code or "")
    if c.startswith(("30", "68")):
        return 20.0
    if c.startswith(("4", "8", "92")):
        return 30.0
    return 10.0


def _norm(x: float | None, lo: float, hi: float) -> float | None:
    """线性归一:lo → 0 · hi → 1(hi < lo 即反向)· 两端夹取."""
    if x is None or hi == lo:
        return None
    return _clip01((float(x) - lo) / (hi - lo))


def _bar_minute(t: Any) -> int | None:
    try:
        return int(t.hour) * 60 + int(t.minute)
    except (AttributeError, TypeError, ValueError):
        return None


def quant_participation(bars: list[dict[str, Any]]) -> tuple[float | None, dict[str, Any]]:
    """⑥ 量化 / T0 参与度 0~100 · 输入 = 当日 1 分钟 K(按时间序)· 返 (score, parts).

    四件:上影线频率(冲高被压回)· VWAP 回归半衰期(AR(1) · 分钟)· 尾盘 QUANT_LAST_MIN 分钟成交占比 ·
    分钟成交额变异系数(算法切单越均匀越小)。<2 件可算 ⇒ score None(parts 仍回)。
    另回 `vwap_day` / `dev_sigma` 给回踩支撑方算「VWAP −1σ」。
    """
    parts: dict[str, Any] = {"bars_n": len(bars)}
    if len(bars) < 60:
        parts["coverage"] = 0
        parts["note"] = "分钟线不足 60 根"
        return None, parts
    n_ok = n_sh = 0
    cum_a = cum_v = 0.0
    devs: list[float] = []
    amts: list[float] = []
    last_amt = 0.0
    for b in bars:
        o, h, lo_, c = _f(b.get("open")), _f(b.get("high")), _f(b.get("low")), _f(b.get("close"))
        a, v = _f(b.get("amount")), _f(b.get("volume"))
        if a is not None:
            amts.append(a)
            m = _bar_minute(b.get("bar_time"))
            if m is not None and m >= 15 * 60 - QUANT_LAST_MIN:
                last_amt += a
        if a and v:
            cum_a += a
            cum_v += v
        if cum_v > 0 and c:
            devs.append(c / (cum_a / cum_v) - 1.0)
        if None in (o, h, lo_, c) or not c:
            continue
        n_ok += 1
        top, bot = max(o, c), min(o, c)  # type: ignore[type-var]
        up, down = h - top, bot - lo_  # type: ignore[operator]
        if up / c * 100.0 >= QUANT_SHADOW_MIN_PCT and up > down:
            n_sh += 1
    parts["upper_shadow_freq"] = round(n_sh / n_ok, 4) if n_ok else None
    # VWAP 回归半衰期:dev_t = φ·dev_{t-1} ⇒ 半衰期 = −ln2 / ln φ(前 5 根不算 · 开盘 VWAP 还没站稳)
    d = devs[5:]
    hl: float | None = None
    if len(d) >= 30:
        num = sum(d[i] * d[i - 1] for i in range(1, len(d)))
        den = sum(x * x for x in d[:-1])
        if den > 0:
            phi = num / den
            if phi <= 0:
                hl = 1.0  # 每分钟都反向过头 = 立刻回归
            elif phi < 1:
                hl = min(240.0, -math.log(2) / math.log(phi))
            else:
                hl = 240.0  # 不回归(单边趋势)
    parts["vwap_halflife_min"] = round(hl, 1) if hl is not None else None
    sigma = statistics.pstdev(d) if len(d) >= 30 else None
    parts["dev_sigma"] = round(sigma, 5) if sigma is not None else None
    parts["vwap_day"] = round(cum_a / cum_v, 4) if cum_v > 0 else None
    tot = sum(amts)
    parts["last15_amt_share"] = round(last_amt / tot, 4) if tot > 0 else None
    if len(amts) >= 30 and tot > 0:
        mean = tot / len(amts)
        parts["minute_amt_cv"] = round(statistics.pstdev(amts) / mean, 4) if mean > 0 else None
    else:
        parts["minute_amt_cv"] = None
    scores = [
        s_
        for s_ in (_norm(parts.get(k), *anchors) for k, anchors in QUANT_NORM_ANCHORS.items())
        if s_ is not None
    ]
    parts["coverage"] = len(scores)
    score = round(sum(scores) / len(scores) * 100.0, 2) if len(scores) >= 2 else None
    return score, parts


def chip_bands(dist: list[tuple[float, float]], close: float | None) -> dict[str, float | None]:
    """⑦ 筹码分布 → 上方 +5% / +10% 内占比 · 下方 5% 内占比 · 下方 5% 内密度最高的价位(回踩支撑候选).

    `dist` = [(price, percent)] 且 Σpercent ≈ 100(tushare 口径)。空 / 无价 ⇒ 全 None。
    """
    out: dict[str, float | None] = {
        "overhead_5": None,
        "overhead_10": None,
        "below_5": None,
        "chip_dense_below": None,
    }
    if not dist or not close:
        return out
    b5, b10 = OVERHEAD_BANDS_PCT
    hi5, hi10, lo5 = (
        close * (1 + b5 / 100),
        close * (1 + b10 / 100),
        close * (1 - BELOW_CHIP_BAND_PCT / 100),
    )
    o5 = o10 = below = 0.0
    dense: tuple[float, float] | None = None
    for price, pct in dist:
        if price is None or pct is None:
            continue
        if close < price <= hi5:
            o5 += pct
        if close < price <= hi10:
            o10 += pct
        if lo5 <= price < close:
            below += pct
            if dense is None or pct > dense[1]:
                dense = (price, pct)
    out["overhead_5"], out["overhead_10"], out["below_5"] = (
        round(o5, 2),
        round(o10, 2),
        round(below, 2),
    )
    out["chip_dense_below"] = dense[0] if dense else None
    return out


def overhead_real_turnover(
    hist: list[tuple[Any, float | None, float | None, float | None, float | None]],
    close: float | None,
    eff_float_shares: float | None,
    *,
    window: int = OVERHEAD_REAL_WINDOW_TD,
) -> dict[str, Any] | None:
    """⑦b 近 `window` 个交易日上方 +10% 区间真实成交换手(纯函数).

    `hist` = [(交易日, 高, 低, 收, 成交量〔股 · `daily_quotes.volume`〕)] 升序、截至当天;取最后 `window` 行。
    典型价 (高 + 低 + 收) / 3 落在 (close, close × (1 + OVERHEAD_BANDS_PCT[1] / 100)] 的日子成交量合计 ÷ 有效流通股 × 100。
    高 / 低 / 收任一缺的日子不计(记 `skipped`);现价或有效流通缺 / 窗口里没有一行 ⇒ None(不猜)。
    """
    if not close or not eff_float_shares or eff_float_shares <= 0:
        return None
    rows = list(hist)[-window:]
    if not rows:
        return None
    hi10 = close * (1 + OVERHEAD_BANDS_PCT[1] / 100)
    vol = 0.0
    days = skipped = 0
    for _d, h, lo, c, v in rows:
        if h is None or lo is None or c is None:
            skipped += 1
            continue
        tp = (h + lo + c) / 3.0
        if close < tp <= hi10:
            days += 1
            vol += v or 0.0
    return {
        "real_turn_10_pct": round(vol / eff_float_shares * 100.0, 2),
        "days_in_band": days,
        "window_n": len(rows),
        "skipped": skipped,
    }


def overhead_check(
    real: dict[str, Any] | None, model_10_pct: float | None
) -> dict[str, Any] | None:
    """⑦b 真实成交 vs 模型 +10% 带并排(纯函数)· 真实 − 模型 ≥ OVERHEAD_UNDERSTATE_GAP_PP ⇒ `understate=True`.

    模型缺(筹码分布没覆盖这只)⇒ 只记真实数,`understate=None`(比不了 · 不是「没低估」)。
    """
    if real is None:
        return None
    out = {**real, "model_10_pct": model_10_pct, "gap_pp": None, "understate": None}
    if model_10_pct is not None:
        gap = round(float(real["real_turn_10_pct"]) - float(model_10_pct), 2)
        out["gap_pp"] = gap
        out["understate"] = gap >= OVERHEAD_UNDERSTATE_GAP_PP
    return out


def margin_liq_price(buys: list[tuple[float, float]], rzye: float | None) -> float | None:
    """⑧ 融资强平带 = 融资盘估算成本 × MARGIN_LIQ_RATIO · `buys` = [(融资买入额, 当日 VWAP)] 60 日 · 无融资余额 ⇒ None."""
    if not rzye or rzye <= 0:
        return None
    tot = sum(a for a, v in buys if a and v and v > 0)
    shares = sum(a / v for a, v in buys if a and v and v > 0)
    if shares <= 0:
        return None
    return round(tot / shares * MARGIN_LIQ_RATIO, 4)


def pullback_support(
    close: float | None, cands: dict[str, float | None]
) -> tuple[float | None, str | None]:
    """⑧ 现价下方各候选里**最近**的一档 =(价, 谁的买区)· 全缺 ⇒ (None, None)(C5 ③ 此时才退 −3%)."""
    if not close:
        return None, None
    below = {k: float(v) for k, v in cands.items() if v is not None and 0 < float(v) < close}
    if not below:
        return None, None
    k = max(below, key=lambda kk: below[kk])
    return round(below[k], 4), k


def supply_calendar(
    events: list[dict[str, Any]], eff_float: float | None
) -> tuple[float | None, dict[str, Any]]:
    """⑨ 未来 SUPPLY_WINDOW_DAYS 日解禁 ÷ 有效流通 × 100 · parts 带前 5 条事件;减持预披露无源 ⇒ 'data_gap'."""
    shares = sum(_f(e.get("float_share")) or 0.0 for e in events)
    parts: dict[str, Any] = {
        "unlock_shares": round(shares),
        "events": [
            {
                "date": str(e.get("float_date")),
                "shares": round(_f(e.get("float_share")) or 0.0),
                "type": e.get("share_type"),
            }
            for e in sorted(events, key=lambda x: str(x.get("float_date")))[:5]
        ],
        "holder_sell_plan": "data_gap",
    }
    pct = round(shares / eff_float * 100.0, 4) if eff_float else None
    return pct, parts


def signature(conds: dict[str, bool | None]) -> str:
    """⑩ 三值签名:可算 < SIG_MIN_CONDITIONS 条 ⇒ unknown;全真 ⇒ true;否则 false."""
    known = [v for v in conds.values() if v is not None]
    if len(known) < SIG_MIN_CONDITIONS:
        return "unknown"
    return "true" if all(known) else "false"


def distribute_conditions(
    *,
    px_vs_strong_cost_pct: float | None,
    board: float,
    seller_20d: str | None,
    retail_absorb_score: float | None,
    elg_net_20d: float | None,
    ret_20d_pct: float | None,
) -> dict[str, bool | None]:
    """⑩ 派发签名五条(博弈层稿 §4 第 11 列):现价高于强手成本 >1 板幅 ∧ 卖方 = 强手 ∧ 弱手接盘度高 ∧ 超大单净卖 ∧ 价涨.

    🔴用户2026-10-30 拍板:第一条只认真强手成本带 ⇒ 没有真来源这条 = None(不可算 · 不拿筹码均价顶替 · 签名按其余条数判)。
    """
    strong = {"inst", "hotmoney", "foreign"}
    return {
        "above_strong_cost_1board": None
        if px_vs_strong_cost_pct is None
        else px_vs_strong_cost_pct > board,
        "seller_is_strong": None if seller_20d in (None, "unknown") else seller_20d in strong,
        "retail_absorb_high": None
        if retail_absorb_score is None
        else retail_absorb_score >= SIG_RETAIL_ABSORB_MIN,
        "elg_net_sell_20d": None if elg_net_20d is None else elg_net_20d < 0,
        "price_up_20d": None if ret_20d_pct is None else ret_20d_pct > 0,
    }


def accumulate_conditions(
    *,
    buyer_20d: str | None,
    holders_delta_pct: float | None,
    ret_20d_pct: float | None,
    board: float,
    vol5_over_vol20: float | None,
    chip_now: dict[str, Any] | None,
    chip_prev: dict[str, Any] | None,
    survey_cur: int | None,
    survey_prev: int | None,
    block_inst_takeover_20d_yuan: float | None = None,
) -> dict[str, bool | None]:
    """⑩ 建仓签名六条(§4 第 12 列 + DEC-263 E2 ②):买方 = 机构 ∧ 户数降 ∧ 价横盘或缩量回踩 ∧ 筹码峰收敛下移 ∧ 调研升 ∧ 大宗机构接盘.

    第六条 = `early_footprint` 退役的 consensus 源的替代(机构脚印不是卖方叙事 · round3 §1.4):20 日内有机构专用席位在大宗接盘 ⇒ True;
    窗内有大宗但无机构买方 ⇒ False;窗内无大宗 ⇒ None(没数不是「没接」)。
    """
    flat_or_shrink: bool | None
    if ret_20d_pct is None:
        flat_or_shrink = None
    else:
        flat = abs(ret_20d_pct) <= board
        shrink = (
            ret_20d_pct < 0
            and vol5_over_vol20 is not None
            and vol5_over_vol20 <= SIG_SHRINK_VOL_RATIO
        )
        flat_or_shrink = flat or shrink
    converge: bool | None = None
    if chip_now and chip_prev:
        w_now = _chip_width(chip_now)
        w_prev = _chip_width(chip_prev)
        a_now, a_prev = _f(chip_now.get("weight_avg")), _f(chip_prev.get("weight_avg"))
        if None not in (w_now, w_prev, a_now, a_prev):
            converge = bool(w_now < w_prev and a_now <= a_prev)  # type: ignore[operator]
    survey: bool | None
    if survey_cur is None or survey_prev is None or (survey_cur == 0 and survey_prev == 0):
        survey = None  # 两段都没有调研 = 没信息,不是「没升」
    else:
        survey = survey_cur > survey_prev
    return {
        "buyer_is_inst": None if buyer_20d in (None, "unknown") else buyer_20d == "inst",
        "holders_down": None if holders_delta_pct is None else holders_delta_pct < 0,
        "flat_or_shrink_pullback": flat_or_shrink,
        "chip_peak_converge_down": converge,
        "survey_up": survey,
        "block_inst_takeover": (
            None if block_inst_takeover_20d_yuan is None else block_inst_takeover_20d_yuan > 0
        ),
    }


def sellside_stage(
    cov90: int | None, delta30: int | None, *, table_lag_days: int | None
) -> str | None:
    """⑫ 卖方覆盖阶段(纯函数 · DEC-263 E2 ①)· 90 日家数分档 × 30 日增速 ⇒ 四档;研报表落后太多 ⇒ None.

    「研报不是买入信号也不是反证,是叙事已公开到什么程度的温度计」(round3 §1.1 · 首次覆盖后 10 日 −1.64% vs 基准 −1.59% · n=1,996)。
    """
    if cov90 is None or (
        table_lag_days is not None and table_lag_days > SELLSIDE_TABLE_LAG_MAX_DAYS
    ):
        return None
    if cov90 <= 0:
        return "undiscovered"
    if cov90 >= SELLSIDE_OVER_MIN:
        return "over_consensus"
    if cov90 > SELLSIDE_JUST_MAX and delta30 is not None and delta30 >= SELLSIDE_SURGE_DELTA:
        return "over_consensus"
    if cov90 <= SELLSIDE_JUST_MAX:
        return "just_discovered"
    return "consensus"


# rule:market.mainline_degree
def sellside_readings(
    reports: list[dict[str, Any]], td: date, *, table_as_of: date | None
) -> dict[str, Any]:
    """⑫ 一只票的卖方读数(纯函数)· 入参 = 该票近 270 日 stock 类研报行 [{publish_date, org}].

    返 {cov_90d, cov_30d_delta, first_org, first_tier, stage, stale_ratio, parts}。
    停更率:近 180 日有报告的券商里,最近一份已 >SELLSIDE_STALE_DAYS 日的占比;覆盖 <SELLSIDE_STALE_MIN_COV 家 ⇒ None。
    首发:近 90 日内最早一份的券商;只有 90~270 日零覆盖时 `parts.first_cover=True`(真「刚被发现」),否则只是本窗最早。
    """
    from src.core.sellside_tiers import tier_of

    d90, d30, d60, d180, d270 = (td - timedelta(days=n) for n in (90, 30, 60, 180, 270))
    rows = [
        (r["publish_date"], str(r.get("org") or "").strip())
        for r in reports
        if r.get("publish_date") is not None and d270 < r["publish_date"] <= td
    ]
    orgs90 = {o for d_, o in rows if d_ > d90 and o}
    orgs30 = {o for d_, o in rows if d_ > d30 and o}
    orgs_prev30 = {o for d_, o in rows if d60 < d_ <= d30 and o}
    orgs_prior = {o for d_, o in rows if d270 < d_ <= d90 and o}
    last_by_org: dict[str, date] = {}
    for d_, o in rows:
        if d_ > d180 and o:
            last_by_org[o] = max(last_by_org.get(o, d_), d_)
    cov180 = len(last_by_org)
    stale_n = sum(1 for d_ in last_by_org.values() if (td - d_).days > SELLSIDE_STALE_DAYS)
    stale_ratio = round(stale_n / cov180, 4) if cov180 >= SELLSIDE_STALE_MIN_COV else None
    first_org: str | None = None
    first_tier: str | None = None
    in90 = sorted(((d_, o) for d_, o in rows if d_ > d90 and o), key=lambda x: x[0])
    if in90:
        first_org = in90[0][1]
        first_tier = tier_of(first_org)
    lag = (td - table_as_of).days if table_as_of else None
    delta30 = len(orgs30) - len(orgs_prev30)
    stage = sellside_stage(len(orgs90), delta30, table_lag_days=lag)
    return {
        "cov_90d": len(orgs90),
        "cov_30d_delta": delta30,
        "first_org": first_org,
        "first_tier": first_tier,
        "stage": stage,
        "stale_ratio": stale_ratio,
        "parts": {
            "cov30": len(orgs30),
            "cov_prev30": len(orgs_prev30),
            "cov180": cov180,
            "stale_n": stale_n,
            "first_cover": bool(in90) and not orgs_prior,
            "table_as_of": table_as_of.isoformat() if table_as_of else None,
            "table_lag_days": lag,
        },
    }


def inst_attention(surveys: list[dict[str, Any]], td: date) -> tuple[int, int, dict[str, Any], str]:
    """⑬ 机构关注度(纯函数 · DEC-263 E2 ③)· 入参 = 该票近 90 日调研行 [{survey_date, org_name, org_type}].

    返 (orgs_90d, orgs_30d_delta, type_mix, stage)· stage ∈ INST_ATT_STAGES(按 90 日家数分档)·
    type_mix = 五类计数 + fund_share(基金 + 保险 ÷ 全部 · 博弈四问 Q3 读数)+ rising(30 日增速 ≥ INST_ATT_RISING_DELTA)。
    """
    d90, d30, d60 = (td - timedelta(days=n) for n in (90, 30, 60))
    rows = [
        (
            r["survey_date"],
            str(r.get("org_name") or "").strip(),
            SURVEY_TYPE_MAP.get(str(r.get("org_type") or ""), "other"),
        )
        for r in surveys
        if r.get("survey_date") is not None and d90 < r["survey_date"] <= td
    ]
    orgs90 = {o for _d, o, _t in rows if o}
    orgs30 = {o for d_, o, _t in rows if o and d_ > d30}
    orgs_prev30 = {o for d_, o, _t in rows if o and d60 < d_ <= d30}
    mix: dict[str, Any] = {"fund": 0, "broker": 0, "insurance": 0, "private": 0, "other": 0}
    seen: set[str] = set()
    for _d, o, t in rows:
        if o and o not in seen:
            seen.add(o)
            mix[t] = int(mix.get(t, 0)) + 1
    n = len(orgs90)
    mix["fund_share"] = round((mix["fund"] + mix["insurance"]) / n, 4) if n else None
    delta = len(orgs30) - len(orgs_prev30)
    mix["rising"] = delta >= INST_ATT_RISING_DELTA
    if n <= 0:
        stage = "none"
    elif n >= INST_ATT_HEAVY_MIN:
        stage = "heavy"
    elif n >= INST_ATT_WARM_MIN:
        stage = "warm"
    else:
        stage = "light"
    return n, delta, mix, stage


def block_inst_takeover_20d(blocks: list[dict[str, Any]], w20: date, td: date) -> float | None:
    """⑫ 大宗机构接盘 20 日 Σ(元 · 买方 = 机构专用)· 窗内无任何大宗 ⇒ None(没数不是 0)."""
    inwin = [r for r in blocks if r.get("trade_date") is not None and w20 <= r["trade_date"] <= td]
    if not inwin:
        return None
    return round(
        sum(
            (_f(r.get("deal_amount")) or 0.0)
            for r in inwin
            if str(r.get("buyer_dept") or "") == _INST_SEAT
        ),
        2,
    )


#: `_chip_width` 读的列 —— 当日 `_SQL_CHIP_NOW` 与 20 日前 `_SQL_CHIP_PREV` 两条取数都必须带齐(守卫测试核)
CHIP_WIDTH_COLS: tuple[str, ...] = ("cost_15pct", "cost_85pct", "weight_avg")


def _chip_width(c: dict[str, Any]) -> float | None:
    lo_, hi_, avg = _f(c.get("cost_15pct")), _f(c.get("cost_85pct")), _f(c.get("weight_avg"))
    if lo_ is None or hi_ is None or not avg:
        return None
    return (hi_ - lo_) / avg


# 🔴 2026-10-27 夜:当日这条原来只取 weight_avg / cost_50pct / winner_rate,缺 cost_15pct / cost_85pct ⇒ `_chip_width(chip_now)`
#    恒 None ⇒ 建仓签名「筹码峰收敛下移」自 09-29 上线在 14,657 行里 0 次可算(签名只用其余五条 · 纯函数单测喂齐全字典所以一直绿);
#    20 日前那条一直取对。修后现查 10-27:可算 806 / 808 · 签名 true 12 → 24(6 只因筹码未收敛转 false · 18 只由 unknown 转 true)
_SQL_CHIP_NOW = (
    "SELECT code, weight_avg, cost_50pct, winner_rate, cost_15pct, cost_85pct FROM chip_cost_tushare_daily "
    "WHERE code = ANY(%s) AND trade_date = %s"
)
_SQL_CHIP_PREV = (
    "SELECT DISTINCT ON (code) code, trade_date, cost_15pct, cost_85pct, weight_avg FROM chip_cost_tushare_daily "
    "WHERE code = ANY(%s) AND trade_date <= %s AND trade_date >= %s ORDER BY code, trade_date DESC"
)


# ════════════════════════════════════════════════════════════════
# 取数(全部批量 · 禁逐票查库)
# ════════════════════════════════════════════════════════════════


def resolve_trade_date(conn: Any, d: date) -> date:
    row = conn.execute(
        "SELECT MAX(trade_date) AS d FROM daily_quotes WHERE trade_date <= %s", (d,)
    ).fetchone()
    return row["d"] if row and row["d"] else d


def _td_back(conn: Any, td: date, n_td: int) -> date:
    """td 往前第 n 个交易日(按 daily_quotes 的 trade_date 列表)· 不够就取最早."""
    rows = conn.execute(
        "SELECT DISTINCT trade_date FROM daily_quotes WHERE trade_date <= %s ORDER BY trade_date DESC LIMIT %s",
        (td, n_td + 1),
    ).fetchall()
    return rows[-1]["trade_date"] if rows else td - timedelta(days=int(n_td * 1.5))


def load_universe(conn: Any, td: date, *, include_live: bool = True) -> dict[str, str]:
    """候选面 ∪ 持仓 ∪ 方向 key_stocks ∪ 主线页成员 ∪ 活腿 ∪ 未终结预案 ∪ 当日资格单 → {code: 来源}(先到先得)."""
    uni: dict[str, str] = {}

    def _add(c: Any, src: str) -> None:
        s = str(c or "")[:6]
        if len(s) == 6 and s.isdigit():
            uni.setdefault(s, src)

    for r in conn.execute("SELECT code FROM holdings WHERE closed_at IS NULL").fetchall():
        _add(r["code"], "holding")
    for r in conn.execute(
        "SELECT DISTINCT code FROM shortlist_daily WHERE trade_date = %s", (td,)
    ).fetchall():
        _add(r["code"], "F0")
    for r in conn.execute(
        "SELECT direction_key, jsonb_array_elements(key_stocks)->>'code' AS code FROM active_directions WHERE status='active'"
    ).fetchall():
        _add(r["code"], f"direction:{r['direction_key']}")
    for r in conn.execute(
        "SELECT cluster_key, leader_code, member_readings, surge_codes FROM market_mainline_daily WHERE trade_date = %s",
        (td,),
    ).fetchall():
        ck = str(r["cluster_key"])
        _add(r["leader_code"], f"mainline:{ck}")
        for m in r["member_readings"] or []:
            if isinstance(m, dict):
                _add(m.get("code"), f"mainline:{ck}")
        for c in r["surge_codes"] or []:
            _add(c, f"mainline:{ck}")
    if not include_live:
        return uni
    for sql, params, src in (
        (
            "SELECT DISTINCT code FROM trigger_ledger WHERE status IN ('armed', 'pending_arm')",
            None,
            "armed_leg",
        ),
        (
            "SELECT DISTINCT code FROM trade_plans "
            "WHERE status IN ('born', 'armed', 'triggered', 'partial')",
            None,
            "live_plan",
        ),
        (
            "SELECT DISTINCT code FROM t1_qualifier_daily WHERE trade_date = %s AND qualified",
            (td,),
            "t1_qualified",
        ),
        # 🔴 2026-10-09:当晚机械预裁候选面(21:10 起有 · 22:00 重算读得到)—— 10-08 预裁 175 只里 16 只无博弈行
        #    (全是主线页解析出来的 `board` 源),庭对它们读不到「博弈」格、写口 C8 两闸也不施
        (PRERANK_FACE_SQL, {"data_date": td.isoformat()}, "court_face"),
    ):
        try:
            with conn.transaction():
                for r in conn.execute(sql, params).fetchall():
                    _add(r["code"], src)
        except Exception as e:  # noqa: BLE001 · 一源读失败不毁整个宇宙(如实留痕)
            logger.warning(f"game_state · 宇宙补源 {src} 读取失败 · {type(e).__name__}: {e!s:.100}")
    return uni


def _fetch_bundle(conn: Any, td: date, codes: list[str]) -> dict[str, Any]:
    """一次把所有源按 code = ANY 取齐 · 返 bundle(各源 as_of 一并记)."""
    b: dict[str, Any] = {"as_of": {}}
    rows = conn.execute(
        "SELECT b.code, b.float_share, b.free_share, b.close AS b_close, q.volume, q.amount, q.close "
        "FROM daily_quotes q LEFT JOIN daily_basic_daily b ON b.code = q.code AND b.trade_date = q.trade_date "
        "WHERE q.trade_date = %s AND q.code = ANY(%s)",
        (td, codes),
    ).fetchall()
    b["basics"] = {str(r["code"]): dict(r) for r in rows}
    # 前十大流通股东(全部季度)+ 实控人
    rows = conn.execute(
        "SELECT code, end_date, holder_name, holder_type, hold_amount, hold_change FROM top10_floatholders_periodic WHERE code = ANY(%s)",
        (codes,),
    ).fetchall()
    hq: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        hq[str(r["code"])][str(r["end_date"])].append(dict(r))
    b["holders"] = {k: dict(v) for k, v in hq.items()}
    b["as_of"]["holders"] = max((str(r["end_date"]) for r in rows), default=None)
    rows = conn.execute(
        "SELECT DISTINCT ON (code) code, top1_holder_name FROM actual_controller_snapshot WHERE code = ANY(%s) ORDER BY code, snapshot_date DESC",
        (codes,),
    ).fetchall()
    b["controller"] = {str(r["code"]): r["top1_holder_name"] for r in rows if r["top1_holder_name"]}
    # 窗口起点
    w60 = _td_back(conn, td, STRONG_COST_WINDOW_TD)
    w20 = _td_back(conn, td, IDENTITY_WINDOW_TD)
    b["w60"], b["w20"] = w60, w20
    # 60 日 VWAP(机构席 LHB 买入日用)
    rows = conn.execute(
        "SELECT code, trade_date, amount, volume, high, low, close FROM daily_quotes WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s",
        (codes, w60, td),
    ).fetchall()
    vwap: dict[tuple[str, date], float] = {}
    amt20: dict[str, float] = defaultdict(float)
    hist: dict[str, list[tuple[date, float | None, float | None]]] = defaultdict(list)
    #: ⑦b 上方套牢真实成交核对用(高 · 低 · 收 · 量〔股〕)· 与 px_hist 同一批行
    hlc: dict[str, list[tuple[date, float | None, float | None, float | None, float | None]]] = (
        defaultdict(list)
    )
    for r in rows:
        a, v = _f(r["amount"]), _f(r["volume"])
        if a and v:
            vwap[(str(r["code"]), r["trade_date"])] = a / v
        if r["trade_date"] >= w20 and a:
            amt20[str(r["code"])] += a
        hist[str(r["code"])].append((r["trade_date"], _f(r["close"]), v))
        hlc[str(r["code"])].append(
            (r["trade_date"], _f(r["high"]), _f(r["low"]), _f(r["close"]), v)
        )
    for lst in hist.values():
        lst.sort(key=lambda x: x[0])
    for lst5 in hlc.values():
        lst5.sort(key=lambda x: x[0])
    b["vwap"], b["amt20"], b["px_hist"], b["hlc_hist"] = vwap, amt20, hist, hlc
    # 大宗
    rows = conn.execute(
        "SELECT code, trade_date, deal_price, deal_amount, buyer_dept, seller_dept FROM block_trade_history WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s",
        (codes, w60, td),
    ).fetchall()
    b["block"] = defaultdict(list)
    for r in rows:
        b["block"][str(r["code"])].append(dict(r))
    b["as_of"]["block"] = max((r["trade_date"].isoformat() for r in rows), default=None)
    # 龙虎榜(60 日 · 机构席 / 游资席 / 股通席)
    # 🔴 2026-11-23(台账 #1250 ①):哪几张榜算数只经 `lhb_pg.counted_lhb_keys`(同一天的买卖额只算一次 · 三日榜只在覆盖期里
    #    没有单日榜时算 · 重叠链只算最新一张)⇒ 起点往前多取 `WINDOW_LOOKBACK_TD` 个交易日看覆盖期;先判算数再去重
    # 🔴 2026-10-08:同席位同日买卖两榜各一行(金额相同)⇒ 先去重再分组,否则三类净额都按两倍算
    lhb_days = lhb_trade_days(conn, w60, td)
    rows = conn.execute(
        "SELECT code, trade_date, exalter, buy, sell, net_buy, reason FROM lhb_inst WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s",
        (codes, lhb_days[0] if lhb_days else w60, td),
    ).fetchall()
    b["lhb"] = defaultdict(list)
    lhb_kept, lhb_win_only = counted_lhb_rows((dict(x) for x in rows), lhb_days, as_of=td)
    for r in dedupe_seat_rows(lhb_kept):
        if r["trade_date"] >= w60:
            b["lhb"][str(r["code"])].append(r)
    b["as_of"]["lhb"] = max((r["trade_date"].isoformat() for r in rows), default=None)
    # 游资派系(20 日)· iFinD ∪ tushare 两家叠加 —— **只用来认席位是谁**,金额取 `lhb_inst` 那一行(每席只算一次);
    # 派系表有、龙虎榜席位表没对上的行才用派系表自己的净额补(iFinD 优先 · 同席同日只取一家)。
    rows = conn.execute(
        "SELECT code, trade_date, hm_name, hm_orgs, net_amount, 0 AS pri FROM hot_money_detail "
        "WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s "
        "UNION ALL SELECT code, trade_date, hm_name, hm_orgs, net_amount, 1 AS pri FROM hot_money_detail_ts "
        "WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s ORDER BY pri",
        (codes, w20, td, codes, w20, td),
    ).fetchall()
    b["hm_seat"] = defaultdict(dict)
    for r in rows:
        k = (r["trade_date"], seat_key(r["hm_orgs"]))
        if (str(r["code"]), *k) in lhb_win_only:
            continue  # 只在不算数的榜上的席位:不许拿派系表净额补回来(`lhb_pg.counted_lhb_rows`)
        b["hm_seat"][str(r["code"])].setdefault(k, (str(r["hm_name"] or ""), _f(r["net_amount"])))
    # 定增 / 增持 / 回购(365 日)
    y1 = td - timedelta(days=365)
    rows = conn.execute(
        "SELECT code, fo_price_act, ann_date FROM seasoned_offering WHERE code = ANY(%s) AND fo_price_act IS NOT NULL AND ann_date >= %s",
        (codes, td - timedelta(days=730)),
    ).fetchall()
    b["placement"] = defaultdict(list)
    for r in rows:
        b["placement"][str(r["code"])].append(_f(r["fo_price_act"]))
    rows = conn.execute(
        "SELECT code, avg_price, change_vol FROM holder_trade WHERE code = ANY(%s) AND in_de = 'IN' AND avg_price IS NOT NULL AND ann_date >= %s",
        (codes, y1),
    ).fetchall()
    b["increase"] = defaultdict(list)
    for r in rows:
        b["increase"][str(r["code"])].append((_f(r["avg_price"]), _f(r["change_vol"]) or 0.0))
    rows = conn.execute(
        "SELECT r.code, r.amount, r.vol, px.close AS px FROM repurchase_announcements r "
        "LEFT JOIN LATERAL (SELECT q.close FROM daily_quotes q WHERE q.code = r.code "
        "  AND q.trade_date <= COALESCE(r.end_date, r.ann_date) ORDER BY q.trade_date DESC LIMIT 1) px ON TRUE "
        "WHERE r.code = ANY(%s) AND r.amount IS NOT NULL AND r.vol IS NOT NULL AND r.vol > 0 AND r.ann_date >= %s",
        (codes, y1),
    ).fetchall()
    b["repurchase"] = defaultdict(list)
    for r in rows:
        a, v, px = _f(r["amount"]), _f(r["vol"]), _f(r["px"])
        if a and v and repurchase_is_market(a / v, px):
            b["repurchase"][str(r["code"])].append((a / v, v))
    # 筹码
    rows = conn.execute(_SQL_CHIP_NOW, (codes, td)).fetchall()
    b["chip"] = {str(r["code"]): dict(r) for r in rows}
    b["as_of"]["chip"] = td.isoformat() if rows else None
    # 融资(20 日净买)
    rows = conn.execute(
        "SELECT code, SUM(rzmre) AS buy, SUM(rzche) AS repay FROM margin_detail_daily WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s GROUP BY code",
        (codes, w20, td),
    ).fetchall()
    b["margin"] = {str(r["code"]): ((_f(r["buy"]) or 0.0), (_f(r["repay"]) or 0.0)) for r in rows}
    b["as_of"]["margin"] = (
        conn.execute(
            "SELECT MAX(trade_date) AS d FROM margin_detail_daily WHERE trade_date <= %s", (td,)
        ).fetchone()
        or {}
    ).get("d")
    # 户数(最近两次披露)
    rows = conn.execute(
        f"SELECT code, snapshot_date, shareholders_count FROM shareholders_history WHERE code = ANY(%s) AND snapshot_date <= %s AND shareholders_count >= {MIN_PLAUSIBLE_HOLDERS} ORDER BY code, snapshot_date DESC",
        (codes, td),
    ).fetchall()
    sh: dict[str, list[tuple[date, float]]] = defaultdict(list)
    for r in rows:
        if len(sh[str(r["code"])]) < 2 and r["shareholders_count"]:
            sh[str(r["code"])].append((r["snapshot_date"], float(r["shareholders_count"])))
    b["holders_count"] = sh
    # 人气榜(今日与 5 个交易日前)
    d5 = _td_back(conn, td, 5)
    rows = conn.execute(
        "SELECT ts_code, trade_date, hot_rank FROM hot_rank_daily WHERE market='ths' AND trade_date IN (%s, %s) AND LEFT(ts_code, 6) = ANY(%s)",
        (td, d5, codes),
    ).fetchall()
    hr: dict[str, dict[date, int]] = defaultdict(dict)
    for r in rows:
        hr[str(r["ts_code"])[:6]][r["trade_date"]] = int(r["hot_rank"])
    b["hot_rank"], b["d5"] = hr, d5
    b["as_of"]["hot_rank"] = td.isoformat() if any(td in v for v in hr.values()) else None
    # 🔴 DEC-289 W6 交回 ①(2026-10-16):人气榜当日榜长(max 名次)—— 名次差按「榜长的几成」缩放后再归一
    _n = conn.execute(
        "SELECT MAX(hot_rank) AS n FROM hot_rank_daily WHERE market='ths' AND trade_date = %s",
        (td,),
    ).fetchone()
    b["hot_rank_n"] = int(_n["n"]) if _n and _n.get("n") else None
    # 热搜概念热度
    b["hot_kw"] = hot_keyword_heat(td, codes)
    # ── 第二批列的源(0281)──
    # 筹码分布(每票 ~100 档)· 🔴 2026-10-03 收尾改读 **≤ td 最近一行**(回看 CHIP_DIST_FALLBACK_DAYS 自然日):
    #    观察面扩到博弈表宇宙后,19:40 晚间槽的 cyq_chips 逐码拉 ≈1,900 码要 ~21 分钟,当日行 ~20:01 才落,
    #    19:57 本 job 读 `trade_date = td` 必空 ⇒ 上方 / 下方筹码与「筹码峰」支撑整夜缺位(C5 ① 又回到「缺位不判」)。
    #    第一遍(19:57)读上一日筹码并在 as_of 标 `chip_dist_stale_n`;22:00 `stock_game_state_recompute` 再算一遍换上当日行,
    #    研判场终稿后 pack_refresh 重建证据包 / 预裁读到的就是 22:00 那一遍(DEC-180 起跑 = 最后一个输入落库 + 边际)。
    rows = conn.execute(
        "WITH last AS (SELECT code, max(trade_date) AS d FROM chip_dist_tushare_daily "
        "  WHERE code = ANY(%s) AND trade_date <= %s AND trade_date >= %s GROUP BY code) "
        "SELECT c.code, c.price, c.percent, c.trade_date FROM chip_dist_tushare_daily c "
        "JOIN last l ON l.code = c.code AND l.d = c.trade_date",
        # 🔴 2026-10-09(长假普查 A8):回落下沿按交易日(国庆后首日 19:57 读「上一日筹码」要退到 09-30)
        (codes, td, lookback_floor(td, CHIP_DIST_FALLBACK_DAYS)),
    ).fetchall()
    b["chip_dist"] = defaultdict(list)
    _chip_dates: dict[str, date] = {}
    for r in rows:
        b["chip_dist"][str(r["code"])].append((_f(r["price"]), _f(r["percent"])))
        _chip_dates[str(r["code"])] = r["trade_date"]
    b["as_of"]["chip_dist"] = max(_chip_dates.values()).isoformat() if _chip_dates else None
    b["as_of"]["chip_dist_stale_n"] = sum(1 for d_ in _chip_dates.values() if d_ < td)
    # 20 个交易日前的筹码成本行(筹码峰收敛下移用)
    rows = conn.execute(_SQL_CHIP_PREV, (codes, w20, w20 - timedelta(days=10))).fetchall()
    b["chip_prev"] = {str(r["code"]): dict(r) for r in rows}
    # 当日 1 分钟 K(ifind 优先 · router 回补期有重叠)
    rows = conn.execute(
        "SELECT DISTINCT ON (code, bar_time) code, bar_time, open, high, low, close, volume, amount "
        "FROM intraday_bars_daily WHERE trade_date = %s AND granularity = '1min' AND instrument_kind = 'stock' "
        "AND code = ANY(%s) ORDER BY code, bar_time, (source = 'ifind') DESC",
        (td, codes),
    ).fetchall()
    b["bars"] = defaultdict(list)
    for r in rows:
        b["bars"][str(r["code"])].append(dict(r))
    b["as_of"]["bars"] = td.isoformat() if rows else None
    # 融资 60 日逐日(买入额 + 余额 · 强平带估成本)
    rows = conn.execute(
        "SELECT code, trade_date, rzmre, rzye FROM margin_detail_daily WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s ORDER BY code, trade_date",
        (codes, w60, td),
    ).fetchall()
    b["margin_series"] = defaultdict(list)
    for r in rows:
        b["margin_series"][str(r["code"])].append(dict(r))
    # 解禁日历(未来 SUPPLY_WINDOW_DAYS 自然日)
    rows = conn.execute(
        "SELECT code, float_date, float_share, share_type FROM share_float_unlock WHERE code = ANY(%s) AND float_date > %s AND float_date <= %s",
        (codes, td, td + timedelta(days=SUPPLY_WINDOW_DAYS)),
    ).fetchall()
    b["unlock"] = defaultdict(list)
    for r in rows:
        b["unlock"][str(r["code"])].append(dict(r))
    # 机构调研:近 30 日 vs 前 30 日家数
    rows = conn.execute(
        "SELECT code, COUNT(*) FILTER (WHERE survey_date > %s) AS cur, COUNT(*) FILTER (WHERE survey_date <= %s) AS prev "
        "FROM institution_survey WHERE code = ANY(%s) AND survey_date > %s AND survey_date <= %s GROUP BY code",
        (td - timedelta(days=30), td - timedelta(days=30), codes, td - timedelta(days=60), td),
    ).fetchall()
    b["survey"] = {str(r["code"]): (int(r["cur"] or 0), int(r["prev"] or 0)) for r in rows}
    # ── 批 6 E2(DEC-263)· 卖方研报 270 日明细 / 调研 90 日明细(含机构类型)──
    rows = conn.execute(
        "SELECT code, publish_date, org FROM research_reports WHERE report_type = 'stock' AND code = ANY(%s) "
        "AND publish_date > %s AND publish_date <= %s",
        (codes, td - timedelta(days=270), td),
    ).fetchall()
    b["reports"] = defaultdict(list)
    for r in rows:
        b["reports"][str(r["code"])].append(dict(r))
    row = conn.execute(
        "SELECT MAX(publish_date) AS d FROM research_reports WHERE report_type = 'stock' AND publish_date <= %s",
        (td,),
    ).fetchone()
    b["reports_as_of"] = row["d"] if row and row["d"] else None
    b["as_of"]["reports"] = b["reports_as_of"].isoformat() if b["reports_as_of"] else None
    rows = conn.execute(
        "SELECT code, survey_date, org_name, org_type FROM institution_survey WHERE code = ANY(%s) AND survey_date > %s AND survey_date <= %s",
        (codes, td - timedelta(days=90), td),
    ).fetchall()
    b["survey_rows"] = defaultdict(list)
    for r in rows:
        b["survey_rows"][str(r["code"])].append(dict(r))
    # 超大单 20 日净额(tushare L2 口径 · 只用符号与相对大小)
    rows = conn.execute(
        "SELECT code, SUM(COALESCE(buy_elg_amount, 0) - COALESCE(sell_elg_amount, 0)) AS net FROM moneyflow_l2_daily "
        "WHERE code = ANY(%s) AND trade_date BETWEEN %s AND %s GROUP BY code",
        (codes, w20, td),
    ).fetchall()
    b["elg_net20"] = {str(r["code"]): _f(r["net"]) for r in rows}
    # ── 批 4(0282)· 本票上一行(接盘度 Δ)+ 近 60 交易日全宇宙池(结构分位 · 不含当日)──
    rows = conn.execute(
        "SELECT DISTINCT ON (code) code, trade_date, retail_absorb_score FROM stock_game_state_daily "
        "WHERE code = ANY(%s) AND trade_date < %s ORDER BY code, trade_date DESC",
        (codes, td),
    ).fetchall()
    b["prev_row"] = {str(r["code"]): dict(r) for r in rows}
    rows = conn.execute(
        "SELECT retail_absorb_score, margin_buy_share FROM stock_game_state_daily "
        "WHERE trade_date < %s AND trade_date >= %s",
        (td, td - timedelta(days=PCTILE_POOL_DAYS)),
    ).fetchall()
    b["pool_retail"] = [
        float(r["retail_absorb_score"]) for r in rows if r["retail_absorb_score"] is not None
    ]
    b["pool_margin_share"] = [
        float(r["margin_buy_share"]) for r in rows if r["margin_buy_share"] is not None
    ]
    # 被动盘:宽基篮子权重 + ETF 份额 Δ
    b["passive"] = _passive_bundle(conn, td, codes)
    return b


def _etf_shares_series(
    conn: Any, codes: list[str], lo: date, hi: date
) -> dict[str, list[tuple[date, float, float]]]:
    """{fund_code: [(snapshot_date, shares, nav)]} 升序 · shares = 规模 ÷ 净值."""
    rows = conn.execute(
        "SELECT fund_code, snapshot_date, unit_nav, fund_scale_yuan FROM etf_fund_daily WHERE fund_code = ANY(%s) AND snapshot_date BETWEEN %s AND %s "
        "AND unit_nav IS NOT NULL AND unit_nav > 0 AND fund_scale_yuan IS NOT NULL ORDER BY fund_code, snapshot_date",
        (codes, lo, hi),
    ).fetchall()
    out: dict[str, list[tuple[date, float, float]]] = defaultdict(list)
    for r in rows:
        nav, scale = _f(r["unit_nav"]), _f(r["fund_scale_yuan"])
        if nav and scale is not None:
            out[str(r["fund_code"])].append((r["snapshot_date"], scale / nav, nav))
    return out


def _flow_from_series(series: list[tuple[date, float, float]], back: int = 1) -> float | None:
    """最近一点 vs 往前 back 个点:Δ份额 × 最近净值(元)."""
    if len(series) <= back:
        return None
    d1, s1, nav1 = series[-1]
    _d0, s0, _nav0 = series[-1 - back]
    return (s1 - s0) * nav1


def _passive_bundle(conn: Any, td: date, codes: list[str]) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT MAX(trade_date) AS d FROM etf_basket_daily WHERE trade_date <= %s", (td,)
    ).fetchone()
    bd = rows["d"] if rows and rows["d"] else None
    if bd is None:
        return {"weights": {}, "flows": {}, "basket_date": None}
    rows = conn.execute(
        "SELECT etf_code, con_code, qty FROM etf_basket_daily WHERE trade_date = %s", (bd,)
    ).fetchall()
    cons = sorted({str(r["con_code"])[:6] for r in rows})
    closes = {
        str(r["code"]): _f(r["close"])
        for r in conn.execute(
            "SELECT code, close FROM daily_quotes WHERE trade_date = %s AND code = ANY(%s)",
            (td, cons),
        ).fetchall()
    }
    val: dict[str, dict[str, float]] = defaultdict(dict)
    for r in rows:
        c = str(r["con_code"])[:6]
        px = closes.get(c)
        qty = _f(r["qty"])
        if px and qty:
            val[str(r["etf_code"])][c] = px * qty
    weights: dict[str, dict[str, float]] = {}
    for etf, m in val.items():
        tot = sum(m.values())
        if tot > 0:
            weights[etf] = {c: v / tot for c, v in m.items() if c in codes}
    series = _etf_shares_series(conn, sorted(weights), td - timedelta(days=45), td)
    flows = {
        etf: (_flow_from_series(s, 1), _flow_from_series(s, IDENTITY_WINDOW_TD))
        for etf, s in series.items()
    }
    return {
        "weights": weights,
        "flows": flows,
        "basket_date": bd.isoformat(),
        "etf_as_of": max((s[-1][0].isoformat() for s in series.values() if s), default=None),
    }


# ════════════════════════════════════════════════════════════════
# 票级编排
# ════════════════════════════════════════════════════════════════


def compute_stock_rows(
    td: date, universe: dict[str, str], b: dict[str, Any]
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for code, src in sorted(universe.items()):
        basics = b["basics"].get(code)
        if not basics:
            continue  # 当日无行情(停牌 / 新股)⇒ 不落行(有行才有换手)
        close = _f(basics.get("close"))
        float_share, free_share = _f(basics.get("float_share")), _f(basics.get("free_share"))
        volume = _f(basics.get("volume"))
        # ① 有效流通
        hq = b["holders"].get(code) or {}
        locked, detail = locked_shares(hq, b["controller"].get(code))
        eff, basis = eff_float(float_share, free_share, locked, bool(hq))
        eff_turn = round(volume / eff * 100.0, 4) if (eff and volume) else None
        # ② 强手成本带 ‖ 筹码均价带(🔴用户2026-10-30 拍板拆开 · 筹码模型不再混进强手)
        blk = b["block"].get(code) or []
        src_prices: dict[str, float | None] = {
            "block_inst": _wavg(
                [
                    (_f(r["deal_price"]) or 0.0, _f(r["deal_amount"]) or 0.0)
                    for r in blk
                    if str(r.get("buyer_dept") or "") == _INST_SEAT
                ]
            ),
            "lhb_inst_vwap": _wavg(
                [
                    (b["vwap"].get((code, r["trade_date"])) or 0.0, _f(r["buy"]) or 0.0)
                    for r in (b["lhb"].get(code) or [])
                    if str(r.get("exalter") or "") == _INST_SEAT
                    and (_f(r["buy"]) or 0.0) > 0
                    and b["vwap"].get((code, r["trade_date"]))
                ]
            ),
            "placement": _wavg([(p, 1.0) for p in (b["placement"].get(code) or []) if p]),
            "holder_increase": _wavg(b["increase"].get(code) or []),
            "repurchase": _wavg(b["repurchase"].get(code) or []),
            "chip_weight_avg": _f((b["chip"].get(code) or {}).get("weight_avg")),
            "chip_cost50": _f((b["chip"].get(code) or {}).get("cost_50pct")),
        }
        strong_src, chip_src = split_cost_sources(src_prices)  # rule:desk.stop_anchor_strong_cost
        mid, lo, hi = strong_cost_band(strong_src)
        px_vs = px_vs_cost_pct(close, mid)
        chip_mid, chip_lo, chip_hi = strong_cost_band(chip_src)
        # ③ 身份(20 日)
        lhb20 = [r for r in (b["lhb"].get(code) or []) if r["trade_date"] >= b["w20"]]
        inst = sum(
            _f(r["net_buy"]) or 0.0 for r in lhb20 if str(r.get("exalter") or "") == _INST_SEAT
        )
        inst += sum(
            (_f(r["deal_amount"]) or 0.0)
            * (1 if str(r.get("buyer_dept") or "") == _INST_SEAT else 0)
            - (_f(r["deal_amount"]) or 0.0)
            * (1 if str(r.get("seller_dept") or "") == _INST_SEAT else 0)
            for r in blk
            if r["trade_date"] >= b["w20"]
        )
        # 🔴 2026-10-08:外资 / 游资按席位身份分(`lhb_pg.seat_identity`)· 派系名两家叠加认人、金额取榜单行、每席一次
        #    旧式「问财游资营业部之和 + 派系表净额之和」把同一席位加两遍,还把境外机构 / 量化 / 股通算成游资
        hm_seat = {k: v for k, v in (b["hm_seat"].get(code) or {}).items() if k[0] >= b["w20"]}
        # 🔴 台账 #1250 第三轮:派系表有、明细没有那一席不拿派系表金额兜底 ⇒ 记缺位(行 `as_of.identity_faction_gap`)·
        #    只有派系表行、没有任何榜单 / 大宗行 ⇒ 游资 / 机构净额判不了(None · 不是 0)
        id_gaps: list[tuple[Any, str, str]] = []
        foreign, hot = lhb_identity_nets(lhb20, hm_seat, id_gaps)
        has_lhb = bool(lhb20) or bool(blk)
        mpair = b["margin"].get(code)
        mb: float | None = mpair[0] if mpair else None
        mr: float | None = mpair[1] if mpair else None
        margin_net: float | None = (mb - mr) if (mb is not None and mr is not None) else None
        # ④ 被动
        pw = b["passive"]["weights"]
        pf1 = pf20 = 0.0
        in_basket = False
        for etf, wmap in pw.items():
            w = wmap.get(code)
            if w:
                in_basket = True
                f1, f20 = b["passive"]["flows"].get(etf, (None, None))
                pf1 += (f1 or 0.0) * w
                pf20 += (f20 or 0.0) * w
        passive_basis = "basket5" if in_basket else "not_in_broad_basket"
        net = {
            "inst": inst if has_lhb else None,
            "hotmoney": hot if has_lhb else None,
            "foreign": foreign if lhb20 else None,
            "passive": (pf20 if in_basket else None),
            "margin_retail": margin_net,
        }
        buyer, seller = identity_roles(net)
        # ⑤ 弱手接盘度
        hc = b["holders_count"].get(code) or []
        holders_delta = (
            round((hc[0][1] / hc[1][1] - 1.0) * 100.0, 3) if len(hc) == 2 and hc[1][1] > 0 else None
        )
        amt20 = b["amt20"].get(code) or 0.0
        margin_buy_share = round(mb / amt20, 4) if (mb is not None and amt20 > 0) else None
        hr = b["hot_rank"].get(code) or {}
        r_today, r_prev = hr.get(td), hr.get(b["d5"])
        # 🔴 DEC-289 W6 交回 ①(2026-10-16):原「名次差 ±50 格饱和」按百名榜写,而 ths 榜长自 06-16 起恒 5,000 ⇒
        #   10-09 → 10-15 全榜 |Δ| 中位 300 格、89% 的票恒饱和 0 / 1(抛硬币)⇒ 游资出口日(retail_absorb_delta > 0)
        #   38 次触发里 11 次是这一件一步翻面。改按榜长缩放(半个榜 = 满格 · 保留原意)· 与 `stock_consensus_daily` 同一函数
        from src.analytics.consensus import hot_rank_scaled_delta

        hot_rank_delta = hot_rank_scaled_delta(r_today, r_prev, b.get("hot_rank_n"))
        kw = b["hot_kw"].get(code)
        score, parts = retail_absorb(
            {
                "holders_delta_pct": holders_delta,
                "margin_buy_share": margin_buy_share,
                "hot_rank_delta": hot_rank_delta,
                "hot_keyword_heat": kw,
            }
        )
        # ⑥ 量化参与度(当日 1 分钟 K)
        q_score, q_parts = quant_participation(b.get("bars", {}).get(code) or [])
        # 价史:MA5 / 10 / 20 · 20 日涨幅 · 量比(5 日均量 ÷ 20 日均量)
        ph = [(d_, c_, v_) for d_, c_, v_ in (b.get("px_hist", {}).get(code) or []) if c_]
        closes = [c_ for _d, c_, _v in ph]
        ma = {
            f"ma{n}": (round(sum(closes[-n:]) / n, 4) if len(closes) >= n else None)
            for n in (5, 10, 20)
        }
        ret20 = (
            round((closes[-1] / closes[-21] - 1.0) * 100.0, 4)
            if len(closes) >= 21 and closes[-21]
            else (
                round((closes[-1] / closes[0] - 1.0) * 100.0, 4)
                if len(closes) >= 15 and closes[0]
                else None
            )
        )
        vols20 = [v_ for _d, _c, v_ in ph[-20:] if v_]
        vol_ratio = (
            round((sum(vols20[-5:]) / 5.0) / (sum(vols20) / len(vols20)), 4)
            if len(vols20) >= 20 and sum(vols20) > 0
            else None
        )
        # ⑦ 筹码带
        cb = chip_bands(b.get("chip_dist", {}).get(code) or [], close)
        # ⑦b 上方套牢真实成交核对(2026-11-12 · 只印不否决 · 进 sig_basis.overhead_check · 不加列)
        oh_chk = overhead_check(
            overhead_real_turnover(b.get("hlc_hist", {}).get(code) or [], close, eff),
            cb["overhead_10"],
        )
        # ⑧ 回踩支撑方
        mseries = b.get("margin_series", {}).get(code) or []
        liq = margin_liq_price(
            [
                ((_f(r_["rzmre"]) or 0.0), b["vwap"].get((code, r_["trade_date"])) or 0.0)
                for r_ in mseries
            ],
            _f(mseries[-1]["rzye"]) if mseries else None,
        )
        vwap_day, dev_sigma = q_parts.get("vwap_day"), q_parts.get("dev_sigma")
        vwap_1s = (
            round(vwap_day * (1.0 - dev_sigma), 4) if (vwap_day and dev_sigma is not None) else None
        )
        cands: dict[str, float | None] = {
            "chip_dense": cb["chip_dense_below"],
            "ma5": ma["ma5"],
            "ma10": ma["ma10"],
            "ma20": ma["ma20"],
            "vwap_1sigma": vwap_1s,
            "margin_liq": liq,
            "strong_cost_hi": hi,
        }
        sup_px, sup_kind = pullback_support(close, cands)
        # ⑨ 供给日历
        sup_pct, sup_parts = supply_calendar(b.get("unlock", {}).get(code) or [], eff)
        # ⑩ 签名
        bp = board_pct(code)
        svy = b.get("survey", {}).get(code)
        d_conds = distribute_conditions(
            px_vs_strong_cost_pct=px_vs,
            board=bp,
            seller_20d=seller,
            retail_absorb_score=score,
            elg_net_20d=b.get("elg_net20", {}).get(code),
            ret_20d_pct=ret20,
        )
        # ── 批 6 E2(DEC-263)· 卖方 / 调研 / 大宗机构接盘读数 ──
        blk_inst20 = block_inst_takeover_20d(b.get("block", {}).get(code) or [], b["w20"], td)
        ss = sellside_readings(
            b.get("reports", {}).get(code) or [], td, table_as_of=b.get("reports_as_of")
        )
        svy_n, svy_delta, svy_mix, svy_stage = inst_attention(
            b.get("survey_rows", {}).get(code) or [], td
        )
        a_conds = accumulate_conditions(
            buyer_20d=buyer,
            holders_delta_pct=holders_delta,
            ret_20d_pct=ret20,
            board=bp,
            vol5_over_vol20=vol_ratio,
            chip_now=b["chip"].get(code),
            chip_prev=b.get("chip_prev", {}).get(code),
            survey_cur=svy[0] if svy else None,
            survey_prev=svy[1] if svy else None,
            block_inst_takeover_20d_yuan=blk_inst20,
        )
        # ── 批 4(0282)· 五列 ──
        # 有效换手 60 日分位:量 ÷ 当日有效流通(同分母 ⇒ 等价于量的分位)· 不含当日
        vols60 = [v_ for _d, _c, v_ in ph[:-1] if v_]
        eff_turn_pctile = (
            pctile(vols60, volume) if (volume is not None and len(vols60) >= 20) else None
        )
        # 弱手接盘度 / 融资买入占比的「60 日结构分位」= 当日值在近 60 交易日全宇宙池里的分位(池含当日前的全部行;
        # 池空(表刚建)⇒ 退当日横截面:用本批宇宙的 retail 原值,留 basis 可查)
        pool_r = b.get("pool_retail") or []
        pool_m = b.get("pool_margin_share") or []
        retail_pctile = pctile(pool_r, score) if (score is not None and len(pool_r) >= 50) else None
        margin_pctile = (
            pctile(pool_m, margin_buy_share)
            if (margin_buy_share is not None and len(pool_m) >= 50)
            else None
        )
        prev = b.get("prev_row", {}).get(code)
        prev_score = _f(prev.get("retail_absorb_score")) if prev else None
        retail_delta = (
            round(score - prev_score, 2) if (score is not None and prev_score is not None) else None
        )
        out.append(
            {
                "trade_date": td,
                "code": code,
                "universe_src": src,
                "eff_float_shares": round(eff) if eff else None,
                "eff_float_basis": basis,
                "locked_shares": round(locked) if hq else None,
                "locked_detail": detail
                if hq
                else {
                    "holders_quarter": None,
                    "note": "无前十大流通股东数据 · 退 iFinD free_share",
                },
                "eff_turnover_pct": eff_turn,
                "strong_cost_mid": mid,
                "strong_cost_lo": lo,
                "strong_cost_hi": hi,
                "strong_cost_sources": {k: v for k, v in strong_src.items() if v is not None},
                "px_vs_strong_cost_pct": px_vs,
                "chip_cost_mid": chip_mid,
                "chip_cost_lo": chip_lo,
                "chip_cost_hi": chip_hi,
                "px_vs_chip_cost_pct": px_vs_cost_pct(close, chip_mid),
                "buyer_20d": buyer,
                "seller_20d": seller,
                "identity_net_yuan": {
                    k: (round(v, 2) if v is not None else None) for k, v in net.items()
                },
                "passive_flow_yuan": round(pf1, 2) if in_basket else None,
                "passive_flow_20d_yuan": round(pf20, 2) if in_basket else None,
                "passive_flow_basis": passive_basis,
                "retail_absorb_score": score,
                "retail_absorb_parts": parts,
                # ── 第二批列(0281)──
                "quant_participation": q_score,
                "quant_parts": q_parts,
                "overhead_chip_pct_5": cb["overhead_5"],
                "overhead_chip_pct_10": cb["overhead_10"],
                "below_chip_pct_5": cb["below_5"],
                "pullback_support": sup_px,
                "pullback_support_kind": sup_kind,
                "pullback_support_parts": {
                    **{k: v for k, v in cands.items() if v is not None},
                    "close": close,
                    "ret_20d_pct": ret20,
                    "vol5_over_vol20": vol_ratio,
                },
                "margin_liq_price": liq,
                "supply_calendar_30d_pct": sup_pct,
                "supply_calendar_parts": sup_parts,
                "distribute_sig": signature(d_conds),
                "accumulate_sig": signature(a_conds),
                "sig_basis": {
                    "distribute": d_conds,
                    "accumulate": a_conds,
                    "board_pct": bp,
                    # ⑦b 上方套牢真实成交核对(真实 vs 模型 +10% · 读方 game_state_lines.overhead_understate_note)
                    "overhead_check": oh_chk,
                },
                # ── 批 4 五列(0282 · DEC-262)──
                "eff_turnover_pctile_60d": eff_turn_pctile,
                "retail_absorb_pctile_60d": retail_pctile,
                "margin_buy_share": margin_buy_share,
                "margin_buy_share_pctile_60d": margin_pctile,
                "retail_absorb_delta": retail_delta,
                # ── 批 6 E2(0283 · DEC-263)──
                "sellside_cov_90d": ss["cov_90d"],
                "sellside_cov_30d_delta": ss["cov_30d_delta"],
                "sellside_first_org": ss["first_org"],
                "sellside_first_tier": ss["first_tier"],
                "sellside_stage": ss["stage"],
                "sellside_stale_ratio": ss["stale_ratio"],
                "sellside_parts": ss["parts"],
                "survey_orgs_90d": svy_n,
                "survey_orgs_30d_delta": svy_delta,
                "survey_type_mix": svy_mix,
                "inst_attention_stage": svy_stage,
                "block_inst_takeover_20d_yuan": blk_inst20,
                "as_of": {
                    **{
                        k: (v.isoformat() if isinstance(v, date) else v)
                        for k, v in b["as_of"].items()
                    },
                    "basket": b["passive"].get("basket_date"),
                    "etf": b["passive"].get("etf_as_of"),
                    "holders_count": hc[0][0].isoformat() if hc else None,
                    IDENTITY_GAP_KEY: identity_gap_note(id_gaps),
                },
                "scale": {
                    "eff_float": "d",
                    "strong_cost": "w",
                    "chip_cost": "w",
                    "identity": "d",
                    "passive": "d",
                    "retail": "d",
                    "quant": "d",
                    "chip_bands": "d",
                    "support": "d",
                    "supply": "d",
                    "signature": "d",
                    "sellside": "w",
                    "inst_attention": "w",
                },
            }
        )
    return out


def run_stock_game_state(d: date | None = None) -> dict[str, Any]:
    with db_session() as conn:
        td = resolve_trade_date(conn, d or today_cn())
        uni = load_universe(conn, td)
        codes = sorted(uni)
        bundle = _fetch_bundle(conn, td, codes) if codes else {"as_of": {}, "basics": {}}
    rows = compute_stock_rows(td, uni, bundle) if codes else []
    # 🔴 批 4(0282)· 结构分位的冷启动兜底:池(近 60 交易日全宇宙)不足 50 行 ⇒ 用本批横截面算分位,
    #    并在 as_of 里标 `pctile_basis='cross_section'`;池够了自动切回 `pool_60d`(读方只看分位,不看 basis 也不会错方向)
    for key_v, key_p in (
        ("retail_absorb_score", "retail_absorb_pctile_60d"),
        ("margin_buy_share", "margin_buy_share_pctile_60d"),
    ):
        if rows and all(r.get(key_p) is None for r in rows):
            xs = [float(r[key_v]) for r in rows if r.get(key_v) is not None]
            for r in rows:
                if r.get(key_v) is not None and len(xs) >= 20:
                    r[key_p] = pctile(xs, float(r[key_v]))
                r.setdefault("as_of", {})[f"{key_p}_basis"] = "cross_section"
        else:
            for r in rows:
                r.setdefault("as_of", {})[f"{key_p}_basis"] = "pool_60d"
    written = upsert_stock_states(rows)
    basis_n: dict[str, int] = defaultdict(int)
    for r in rows:
        basis_n[str(r["eff_float_basis"])] += 1
    res = {
        "trade_date": td.isoformat(),
        "universe": len(codes),
        "rows": written,
        "eff_float_basis": dict(basis_n),
        "non_null": {
            k: sum(1 for r in rows if r.get(k) is not None)
            for k in (
                "eff_turnover_pct",
                "strong_cost_mid",
                "chip_cost_mid",
                "buyer_20d",
                "passive_flow_yuan",
                "retail_absorb_score",
                "quant_participation",
                "overhead_chip_pct_5",
                "pullback_support",
                "supply_calendar_30d_pct",
                "eff_turnover_pctile_60d",
                "retail_absorb_pctile_60d",
                "retail_absorb_delta",
            )
        },
    }
    sig_n: dict[str, dict[str, int]] = {
        "distribute": defaultdict(int),
        "accumulate": defaultdict(int),
    }
    for r in rows:
        sig_n["distribute"][str(r.get("distribute_sig"))] += 1
        sig_n["accumulate"][str(r.get("accumulate_sig"))] += 1
    res["signatures"] = {k: dict(v) for k, v in sig_n.items()}
    if codes and not written:
        res["error"] = "stock_game_state · 宇宙非空却零行写入(当日行情缺?)"
    logger.info(f"stock_game_state · {res}")
    return res


# ════════════════════════════════════════════════════════════════
# 市场级编排
# ════════════════════════════════════════════════════════════════


#: ≤ 某日最近一个两融汇总**交易所齐全**的日子(沪深两所都在 · 北交所可缺)及其三所余额合计 —— 见 `compute_market_cells` 第 2 格
_MARGIN_COMPLETE_SQL = (
    "SELECT trade_date, SUM(rzrqye) AS bal FROM margin_summary_daily WHERE trade_date <= %s "
    "GROUP BY trade_date HAVING bool_or(exchange_id = 'SSE') AND bool_or(exchange_id = 'SZSE') "
    "ORDER BY trade_date DESC LIMIT 1"
)


#: ETF 份额派生的三格(A4 / M042)
ETF_CELLS: tuple[str, ...] = ("passive_broad_yuan", "passive_sector_yuan", "nt_flow_yuan")
PENDING = "pending"


def etf_pending(cells: dict[str, Any], td: date) -> bool:
    """ETF 份额 as_of ≠ 当日 ⇒ 三格写空 + `as_of.etf_pending`(纯函数 · 就地 · 不抄上一日)⇒ 是否 pending."""
    ao = (cells.get("as_of") or {}).get("etf")
    if ao == td.isoformat():
        return False
    for k in ETF_CELLS:
        cells[k] = None
    cells.setdefault("as_of", {})["etf_pending"] = (
        f"{PENDING} · ETF 份额 as_of={ao or '缺'} ≠ {td.isoformat()}(23:20 后补算)"
    )
    return True


def compute_market_cells(conn: Any, td: date) -> dict[str, Any]:
    cells: dict[str, Any] = {"trade_date": td, "as_of": {}}
    # 1 · 全市场有效换手 60 日分位
    rows = conn.execute(
        "SELECT q.trade_date, SUM(q.amount) / NULLIF(SUM(b.free_share * b.close), 0) * 100 AS t "
        "FROM daily_quotes q JOIN daily_basic_daily b ON b.code = q.code AND b.trade_date = q.trade_date "
        "WHERE q.trade_date BETWEEN %s AND %s AND b.free_share > 0 GROUP BY q.trade_date ORDER BY q.trade_date",
        (td - timedelta(days=100), td),
    ).fetchall()
    series = [(r["trade_date"], _f(r["t"])) for r in rows if r["t"] is not None]
    today_t = next((t for d_, t in series if d_ == td), None)
    hist = [t for d_, t in series if d_ < td][-60:]
    cells["eff_turnover_pct"] = round(today_t, 4) if today_t is not None else None
    cells["eff_turnover_pctile_60d"] = (
        pctile([x for x in hist if x is not None], today_t) if today_t is not None else None
    )
    num = conn.execute(_MARGIN_COMPLETE_SQL, (td,)).fetchone()
    num_d = num["trade_date"] if num else None
    d5 = _td_back(conn, num_d, 5) if num_d else _td_back(conn, td, 5)
    den = conn.execute(_MARGIN_COMPLETE_SQL, (d5,)).fetchone()
    bal = {
        td: _f(num["bal"]) if num else None,
        d5: _f(den["bal"]) if den else None,
    }
    fmv = conn.execute(
        "SELECT SUM(free_share * close) AS mv, COUNT(*) AS n, "
        "(SELECT COUNT(*) FROM daily_quotes WHERE trade_date = %s) AS n_quotes "
        "FROM daily_basic_daily WHERE trade_date = %s AND free_share > 0",
        (td, td),
    ).fetchone()
    mv = _f(fmv["mv"]) if fmv else None
    # 🔴 2026-10-03 升级质量复核:分母覆盖率闸 —— 06-16 / 06-26 当日 daily_basic 只有 1 行 ⇒ 分母成了单票流通市值,
    #    两融 5 日 Δ 算出 194% / 225%(全市场两融余额 ÷ 一只票)。覆盖 < MARKET_DENOM_MIN_COVERAGE ⇒ 不算(如实 None + as_of 写原因)。
    _n_b, _n_q = (int(fmv["n"] or 0), int(fmv["n_quotes"] or 0)) if fmv else (0, 0)
    if _n_q and _n_b < MARKET_DENOM_MIN_COVERAGE * _n_q:
        cells["as_of"]["margin_denominator"] = (
            f"daily_basic 覆盖 {_n_b}/{_n_q} < {MARKET_DENOM_MIN_COVERAGE:.0%} ⇒ 不算"
        )
        mv = None
    b_td, b_d5 = bal.get(td), bal.get(d5)
    if b_td is not None and b_d5 is not None and mv:
        cells["margin_delta5_pct"] = round((b_td - b_d5) / mv * 100.0, 4)
    else:
        cells["margin_delta5_pct"] = None
    cells["as_of"]["margin"] = num_d.isoformat() if num_d else None
    # 3 · LHB 游资 − 机构 ÷ 涨停池成交
    # 🔴 2026-10-08:与个股身份同一判法(`lhb_pg.seat_identity`)—— 买卖两榜同席同额两行先去重;
    #    游资 = 两家派系表点名的游资(2026-11-06 起不看问财营业部类型 · `data.lhb_seat_identity_by_faction`),境外机构 / 量化 / 股通不算
    #    🔴 2026-11-23(台账 #1250 ①):哪几张榜算数只经 `lhb_pg.counted_lhb_rows`(覆盖期要看前几天 ⇒ 多取几天再留当日 · 先判再去重)
    _mdays = lhb_trade_days(conn, td, td)
    _mrows = [
        dict(x)
        for x in conn.execute(
            "SELECT code, trade_date, exalter, buy, sell, net_buy, reason FROM lhb_inst WHERE trade_date BETWEEN %s AND %s",
            (_mdays[0] if _mdays else td, td),
        ).fetchall()
    ]
    seat_rows = dedupe_seat_rows(
        r for r in counted_lhb_rows(_mrows, _mdays, as_of=td)[0] if r["trade_date"] == td
    )
    hm_names: dict[tuple[str, str], str] = {}
    for x in conn.execute(
        "SELECT code, hm_name, hm_orgs, 0 AS pri FROM hot_money_detail WHERE trade_date = %s "
        "UNION ALL SELECT code, hm_name, hm_orgs, 1 AS pri FROM hot_money_detail_ts WHERE trade_date = %s ORDER BY pri",
        (td, td),
    ).fetchall():
        hm_names.setdefault((str(x["code"]), seat_key(x["hm_orgs"])), str(x["hm_name"] or ""))
    inst_sum = hot_sum = 0.0
    for x in seat_rows:
        # rule:data.lhb_seat_identity_by_faction
        who = seat_identity(
            x.get("exalter"),
            hm_names.get((str(x["code"]), seat_key(x.get("exalter")))),
        )
        if who == "inst":
            inst_sum += _f(x.get("net_buy")) or 0.0
        elif who == "hotmoney":
            hot_sum += _f(x.get("net_buy")) or 0.0
    row = {"inst": inst_sum, "hot": hot_sum, "n": len(seat_rows)}
    pool = conn.execute(
        "SELECT SUM(amount) AS amt, COUNT(*) AS n FROM limit_list_daily WHERE trade_date = %s",
        (td,),
    ).fetchone()
    pool_amt, pool_n = (_f(pool["amt"]) if pool else None), (int(pool["n"]) if pool else 0)
    if row and row["n"] and pool_amt:
        cells["lhb_hot_minus_inst_ratio"] = round(
            ((_f(row["hot"]) or 0.0) - (_f(row["inst"]) or 0.0)) / pool_amt, 4
        )
    else:
        cells["lhb_hot_minus_inst_ratio"] = None
    # 机构专用席自己的净买(元)· 机构主导判据用(2026-10-03 `#795`)· 只进 label_basis,不落表列
    cells["lhb_inst_net_yuan"] = _f(row["inst"]) if row and row["n"] else None
    # 4 · 大宗机构接盘占比
    row = conn.execute(
        "SELECT SUM(CASE WHEN buyer_dept = %s THEN deal_amount ELSE 0 END) AS inst, "
        "SUM(CASE WHEN buyer_dept = %s AND seller_dept = %s THEN deal_amount ELSE 0 END) AS inst_inst, "
        "SUM(deal_amount) AS tot FROM block_trade_history WHERE trade_date = %s",
        (_INST_SEAT, _INST_SEAT, _INST_SEAT, td),
    ).fetchone()
    tot = _f(row["tot"]) if row else None
    cells["block_inst_take_ratio"] = round((_f(row["inst"]) or 0.0) / tot, 4) if tot else None
    cells["block_inst_inst_ratio"] = round((_f(row["inst_inst"]) or 0.0) / tot, 4) if tot else None
    # 5 · 被动盘 宽基 / 行业 · 国家队
    rows = conn.execute(
        "SELECT fund_code, fund_name, fund_type FROM etf_fund_daily WHERE snapshot_date = (SELECT MAX(snapshot_date) FROM etf_fund_daily WHERE snapshot_date <= %s)",
        (td,),
    ).fetchall()
    meta = {str(r["fund_code"]): (r["fund_name"], r["fund_type"]) for r in rows}
    series_all = _etf_shares_series(conn, sorted(meta), td - timedelta(days=20), td)
    broad = sector = nt = 0.0
    nt_codes = set(national_team_codes())
    etf_as_of = None
    for fc, s in series_all.items():
        f1 = _flow_from_series(s, 1)
        if f1 is None:
            continue
        etf_as_of = max(etf_as_of or s[-1][0], s[-1][0])
        cat = index_code_of(fc, meta[fc][0], meta[fc][1]).category
        if cat == "broad":
            broad += f1
        elif cat == "sector":
            sector += f1
        if fc in nt_codes:
            nt += f1
    cells["passive_broad_yuan"] = round(broad, 2) if series_all else None
    cells["passive_sector_yuan"] = round(sector, 2) if series_all else None
    cells["nt_flow_yuan"] = round(nt, 2) if series_all else None
    cells["as_of"]["etf"] = etf_as_of.isoformat() if etf_as_of else None
    # 🔴 全盘复盘 12-03 · A4 / M042(晚一天):ETF 份额 23:20 后才到 ⇒ 19:54 那一遍份额的 as_of ≠ 当日 ⇒ 宽基 / 行业 / 国家队三格写 pending
    #   (不拿上一日的份额抄成今天)· 23:20 之后补算一遍(`run_market_game_state_late`)换上当日份额
    etf_pending(cells, td)
    # 6 · top1 簇集中度
    row = conn.execute(
        "SELECT n_up FROM market_mainline_daily WHERE trade_date = %s ORDER BY rank LIMIT 1", (td,)
    ).fetchone()
    cells["top1_cluster_concentration"] = (
        round(int(row["n_up"]) / pool_n, 4) if (row and pool_n) else None
    )
    # 7 · 国家队回归(大跌日连 2 日 ≥ 50 亿)
    rows = conn.execute(
        "SELECT trade_date, close FROM benchmark_quotes WHERE code = '000300' AND trade_date <= %s ORDER BY trade_date DESC LIMIT 3",
        (td,),
    ).fetchall()
    drops: dict[date, float] = {}
    for i in range(len(rows) - 1):
        c1, c0 = _f(rows[i]["close"]), _f(rows[i + 1]["close"])
        if c1 and c0:
            drops[rows[i]["trade_date"]] = (c1 / c0 - 1.0) * 100.0
    prev_td = _td_back(conn, td, 1)
    # 上一交易日的国家队净申购:对七只旗舰取 back=2 与 back=1 的差
    nt_prev_total = 0.0
    nt_prev_seen = False
    for fc in nt_codes:
        s = series_all.get(fc) or []
        if len(s) >= 3:
            nt_prev_seen = True
            nt_prev_total += (s[-2][1] - s[-3][1]) * s[-2][2]
    nt_prev = nt_prev_total if nt_prev_seen else None
    big_today = drops.get(td) is not None and drops[td] <= -NT_BIG_DROP_PCT
    big_prev = drops.get(prev_td) is not None and drops[prev_td] <= -NT_BIG_DROP_PCT
    cells["nt_return"] = (
        bool(
            big_today
            and big_prev
            and (cells["nt_flow_yuan"] or 0) >= NT_RETURN_YUAN
            and (nt_prev or 0) >= NT_RETURN_YUAN
        )
        if cells["nt_flow_yuan"] is not None
        else None
    )
    cells["as_of"]["nt_prev_flow_yuan"] = round(nt_prev, 2) if nt_prev is not None else None
    cells["as_of"]["hs300_drop_pct"] = round(drops[td], 3) if td in drops else None
    # 8 · IM / IC 年化基差(离到期 ≤5 天读次月 · 个位数分母的年化是噪声 · annualized_reading)
    from src.fetch.index_futures_basis import annualized_reading

    basis_days = []
    for variety in ("IM", "IC"):
        ann, as_of_d = annualized_reading(conn, variety, td)
        if as_of_d is None:
            continue
        cells[f"{variety.lower()}_basis_annualized_pct"] = (
            round(ann, 4) if ann is not None else None
        )
        basis_days.append(as_of_d)
    # 两个品种读数日不一致时取早的那天(读方据它标「当日值未落」)
    cells["as_of"]["basis"] = min(basis_days).isoformat() if basis_days else None
    cells.setdefault("im_basis_annualized_pct", None)
    cells.setdefault("ic_basis_annualized_pct", None)
    label, basis = classify_regime(cells)
    cells["regime_label"] = label
    # DEC-270 ②:量能轴持续度(前 N−1 个交易日的已落标签 + 当日)⇒ 仓位系数;读数落 label_basis.volume_axis
    prev = conn.execute(
        "SELECT regime_label FROM market_game_state_daily WHERE trade_date < %s "
        "ORDER BY trade_date DESC LIMIT %s",
        (td, VOLUME_AXIS_WINDOW_TD - 1),
    ).fetchall()
    axis = volume_axis([r["regime_label"] for r in reversed(prev)] + [label])
    basis["volume_axis"] = axis
    cells["label_basis"] = basis
    return cells


def run_market_game_state(d: date | None = None, *, pass_name: str = "evening") -> dict[str, Any]:
    with db_session() as conn:
        td = resolve_trade_date(conn, d or today_cn())
        cells = compute_market_cells(conn, td)
    upsert_market_state(cells)
    record_version(td, cells, pass_name)
    res = {
        k: cells.get(k)
        for k in (
            "trade_date",
            "regime_label",
            "volume_axis",
            "eff_turnover_pctile_60d",
            "lhb_hot_minus_inst_ratio",
            "block_inst_take_ratio",
            "passive_broad_yuan",
            "nt_flow_yuan",
            "nt_return",
        )
    }
    res["trade_date"] = td.isoformat()
    if cells.get("regime_label") is None:
        res["error"] = (
            f"market_game_state · {td} 七格不足以出标签({(cells.get('label_basis') or {}).get('rule')})"
        )
    logger.info(f"market_game_state · {res}")
    return res


_SQL_VERSION = """
INSERT INTO market_game_state_versions (trade_date, pass, regime_label, etf_as_of, cells)
VALUES (%(d)s, %(p)s, %(lab)s, %(etf)s, %(cells)s::jsonb)
"""


def record_version(td: date, cells: Mapping[str, Any], pass_name: str) -> None:
    """每一遍算出的市场级七格另存一版(只追加 · 带 computed_at · A4 / M042 · 回看取「当时那一版」)· 失败只记日志."""
    try:
        with db_session() as conn:
            conn.execute(
                _SQL_VERSION,
                {
                    "d": td,
                    "p": pass_name,
                    "lab": cells.get("regime_label"),
                    "etf": (cells.get("as_of") or {}).get("etf"),
                    "cells": json.dumps(dict(cells), ensure_ascii=False, default=str),
                },
            )
            conn.commit()
    except Exception as e:  # noqa: BLE001 · 版本行写不上不影响当日行
        logger.warning(f"market_game_state · 版本行写不上 · {type(e).__name__}: {e!s:.100}")


def run_market_game_state_late(d: date | None = None) -> dict[str, Any]:
    """23:20 ETF 份额到齐之后补算当日行(A4 / M042 · 用当日份额 · 当日行覆盖 + 另存一版 `late_recompute`)."""
    return run_market_game_state(d, pass_name="late_recompute")


@scheduled_job(trigger="cron", operation="market_game_state_late", hour=23, minute=35)
def job_market_game_state_late() -> dict[str, Any]:
    """23:35 · ETF 份额(23:20)到齐后补算市场级当日行 · 当日行覆盖 + 另存一版 `late_recompute`(A4 / M042)."""
    return run_market_game_state_late()


@scheduled_job(trigger="cron", operation="market_game_state", hour=19, minute=54)
def job_market_game_state() -> dict[str, Any]:
    """北京 19:54 · 市场级七格 → regime_label(仓位系数随 DEC-283 R8 退役 · 只印)(19:56 regime_context 读国家队格 · 20:08 证据包首屏印)."""
    return run_market_game_state()


@scheduled_job(trigger="cron", operation="stock_game_state", hour=19, minute=57)
def job_stock_game_state() -> dict[str, Any]:
    """北京 19:57 · 票级博弈状态表(宇宙 = 候选面 ∪ 持仓 ∪ 方向 ∪ 主线页成员 · 20:08 证据包 F0 行读)· 筹码分布读 ≤ td 最近一行(当日行 22:00 换上)."""
    return run_stock_game_state()


@scheduled_job(trigger="cron", operation="stock_game_state_recompute", hour=22, minute=0)
def job_stock_game_state_recompute() -> dict[str, Any]:
    """北京 22:00 · 当日筹码分布(19:40 晚间槽 ≈1,900 码 · ~20:01 落库 · 21:40 完整性重试后)落完,重算最近交易日的票级行 ——
    19:57 那一遍读的是 ≤ td 上一日筹码(as_of `chip_dist_stale_n`),本遍把当日行换上;研判场终稿后 pack_refresh(~00:48)
    重建证据包与预裁读到的是本遍(2026-10-03 收尾 · DEC-180 起跑 = 最后一个输入落库 + 边际 · 幂等 upsert)."""
    return run_stock_game_state()


__all__ = [
    "BELOW_CHIP_BAND_PCT",
    "CHIP_DIST_FALLBACK_DAYS",
    "MARGIN_LIQ_RATIO",
    "OVERHEAD_BANDS_PCT",
    "OVERHEAD_REAL_WINDOW_TD",
    "OVERHEAD_UNDERSTATE_GAP_PP",
    "overhead_check",
    "overhead_real_turnover",
    "QUANT_NORM_ANCHORS",
    "SIG_MIN_CONDITIONS",
    "SIG_VALUES",
    "SUPPLY_WINDOW_DAYS",
    "accumulate_conditions",
    "board_pct",
    "chip_bands",
    "distribute_conditions",
    "margin_liq_price",
    "pullback_support",
    "quant_participation",
    "signature",
    "supply_calendar",
    "IDENTITIES",
    "REGIME_DATA_MISSING",
    "REGIME_LABELS",
    "VOLUME_AXIS_COLD_SHARE",
    "VOLUME_AXIS_MIN_DAYS",
    "VOLUME_AXIS_WINDOW_TD",
    "classify_holder",
    "classify_regime",
    "ETF_CELLS",
    "etf_pending",
    "record_version",
    "regime_display",
    "run_market_game_state_late",
    "compute_market_cells",
    "compute_stock_rows",
    "eff_float",
    "identity_roles",
    "load_universe",
    "locked_shares",
    "pctile",
    "retail_absorb",
    "run_market_game_state",
    "run_stock_game_state",
    "CHIP_COST_SOURCES",
    "STRONG_COST_SOURCES",
    "px_vs_cost_pct",
    "split_cost_sources",
    "strong_cost_band",
]
