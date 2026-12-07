"""主驱动板块 + 敞口分组(DEC-289 W1 / W4 · 2026-10-16 · 0-LLM · 只出读数)

## 它答的是什么

一只票挂着 12 ~ 35 个同花顺概念(XXXXXX 金禄电子 35 个,含军工 / 低空经济 / 商业航天;XXXXXX 沪电挂「污水处理」),
标签杂到不能直接用。**主驱动** = 它所属板块里**近 20 个交易日与它日收益联动最高**的那一个 —— 钱推这只票的时候,
实际是哪条板块在带(设计稿 `docs/audits/DESIGN-2026-10-16-phase-unit-multi-membership.md` §12.5 / §12.6 · 用户 11:2x 拍板)。
只用于**短线分组与风险**(同一线 = 缝合主线 ∪ 主驱动相同 · 敞口组);研究归属(主营 / 研究链)不改。

## 判据(拍板原话(略))

1. **候选板块** = 票所属同花顺概念 ∪ 同花顺行业(`ths_concept_member` × `ths_concept_index` · ⚠️ `ths_concept_member.con_name`
   是**股票名**,板块名在 `ths_concept_index.name`)。`theme_class ∈ {pool, financial_state}` 不算(融资融券 / 深股通 /
   中报预增 / 摘帽 这类是名单或财务状态,不是驱动)。
   🔑 **行业指数选同花顺行业(`ths_concept_index.type='I'` · 二级 881 / 三级 884 · 日线同表 `ths_concept_daily`),不选申万**:
   ① 同花顺行业已在同一张成员表里(无需第二套成员映射);② 申万与同花顺有大量同名近义行业(两边都有「印制电路板」),
   两套并存 ⇒ ρ 几乎相等时谁赢看噪声,W3 / W4 按 `driver_code` 并组会把同一条线拆成两组;③ 涨停原因是同花顺词表,
   与同花顺名对得上。代价:同花顺行业日线 2026-06-01 起才全(347 只),此前只有 90 只二级行业(回补见 `scripts/backfill_main_driver.py`)。
2. **联动** = 近 `MAIN_DRIVER_WINDOW_TD` 个交易日(`trade_calendar` · 截至 trade_date 含当日)票与板块**超额**日收益
   (各减当日全 A 等权日收益 · `load_market_returns`)对齐后的 Pearson ρ 与 **β(票超额对板块超额的回归斜率 · 板块跑赢大盘 1%
   票跑赢几个点 · 设计稿 §20.3 ①)**;对齐样本 < `MAIN_DRIVER_MIN_N` 不算。原始收益口径的 ρ / β 另记 `inputs_presence.raw_rho / raw_beta`。
   为什么扣市场:原始收益里人人都有大盘 β,「最佳 ρ ≥0.5」几乎人人过(独立评审 10-16:随机 1500 只 88%)—— 那是在量大盘,不是量板块。
   票日收益 = 相邻两个**日历交易日**收盘(× `adj_factor` · 后复权因子比值 = 真实收益)之比;任一侧缺 = 那天不算(停牌跨日不冒充一日);
   🔴 **停牌行(volume 0 / 空)当缺失**(`ifind_eod` 停牌日照写 close = 前收);|收益| > `DAILY_RETURN_ABS_MAX` 视为数据异常
   (复权基数翻面幻影 · `MAP-DATA` #748)剔除并计数。板块日收益 = `pct_change / 100`。市场因子缺的那天不进对齐样本。
3. **当日涨停**(`limit_list_daily` U)⇒ 涨停原因**首词**(`market_mainline_daily._split_reason` 同一把尺)匹配票自己的候选板块名
   (整词相等,或子串互含且短 ÷ 长 ≥ `REASON_MATCH_LEN_RATIO_MIN`)⇒ `source='limit_reason'`,**只在命中板块里**取 ρ 最高的,
   仍填该板块的 ρ / β(样本不足或无日线 ⇒ ρ / β 为空,如实)。涨停日落「PCB概念」、非涨停日落「印制电路板」是同一条线 ——
   靠读方 `same_driver`(同码 ∨ 一方主驱动在另一方近义集 `inputs_presence.driver_synonyms` 里)认,不靠改主驱动的名字。
4. 否则取 ρ 最高者:≥ `MAIN_DRIVER_RHO_MIN` ⇒ `source='corr'` · `has_driver=true`;< ⇒ `has_driver=false` · `source='none'`
   (个股行情),`driver_*` 仍填最佳候选,读者看得到「最高只有多少」。`runner_up` = 除主驱动外 ρ 前 `RUNNER_UP_N` 名。

## 敞口分组(W4 · 只印读数不拦 · A 类底线不变)

持仓 + 当晚清单按「主驱动相同(`has_driver` 的才算 · `same_driver` 口径)∨ 20 日两两**超额** ρ ≥ `EXPOSURE_RHO_MIN`」
并组(并查集 · 传递闭包),组合计仓位。拍板原话(略)。

## 判据无法区分的情况(如实)

- 成员表是**当前快照**(`ths_concept_member` 无历史)⇒ 历史回补用的是今天的成员关系(回看偏差 · 新纳入的票在回补里也算成员)。
- 概念板块有日线的只约一半(`XXXXXX_*` 类 iFinD 自有概念码无日线 · 平均 17 只成员)⇒ 这些板块不进候选,计数进 `inputs_presence`。
- 市场因子是**全 A 等权**:扣掉了大盘涨跌,扣不掉大小盘 / 行业轮动等风格因子 ⇒ 零假设(随机配板块)最佳超额 ρ 仍有 13 ~ 23%
  过 0.6 线(行情离散度高的日子更多 · 见 MAIN_DRIVER_RHO_MIN ③);宽概念(成员上千)扣市场后仍可能当选,读者看名字自判。
- 「涨停原因首词」只认第一个词;首词是非题材词(「业绩预增」)⇒ 对不上任何候选,回落 ρ 最高者(`inputs_presence` 记首词与未匹配)。
- 二级 / 三级行业与同义概念 ρ 常常只差 N(XXXXXX:印制电路板 N · 元件 N)⇒ 非涨停日主驱动可能在近义码之间换名;
  🔴 **「主驱动相同」必须用 `same_driver`(带近义集),不能只比 `driver_code`** —— 只比码会把同一条线拆开(接缝声明交总控)。
- 近义按成员重叠判;宽板块(> `DRIVER_SYNONYM_MAX_MEMBERS`)与属性类(macro_policy)不进近义集 —— 宽板块当主驱动时只认同码,
  于是两只「主驱动都是某宽概念下的不同小行业」的票不会经它连起来(这是有意的:宽概念是背景不是线)。

## 读口(给总控接进证据包 / 作战计划 / 快核 facts · 本模块不碰那些文件)

- `render_main_driver_lines(conn, trade_date, codes) -> list[str]`(例「主驱动 印制电路板 ρ0.84 β1.12 n20」)
- `render_exposure_lines(conn, trade_date, positions) -> list[str]`
- 纯函数 `pairwise_rho(...)` / `exposure_groups(...)` / `pick_main_driver(...)`
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date as date_type
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("db")

# ════════════════════ 判据(铁律 50 判据五件 · constant_registry 键 main_driver.<名>) ════════════════════

MAIN_DRIVER_RHO_MIN = 0.6
MAIN_DRIVER_WINDOW_TD = 20
MAIN_DRIVER_MIN_N = 15
EXPOSURE_RHO_MIN = 0.5
#: 🔴 DEC-289 W1 · 票日收益异常剔除线(数据守卫 · 不是交易判据)。
#:    ① 定义:|相邻两日后复权收益| 超此 ⇒ 当作数据异常剔除(不进 ρ / β · 计 `inputs_presence.ret_anomaly`)
#:    ② 口径:小数(0.31 = 31%)
#:    ③ 初值来源:交易所规则推导 —— 主板 ±10% · 创业板 / 科创板 ±20% · 北交所 ±30%,超 31% 只可能是新股首日或复权基数翻面
#:       (`MAP-DATA` #748:XXXXXX / XXXXXX 幻影跳变 ±40% ~ 70%);新股首日不在 20 日窗的对齐样本里也不影响 n ≥15
#:    ④ 修正触发:交易所涨跌幅制度变更
#:    ⑤ 变更日志:2026-10-16 初版
DAILY_RETURN_ABS_MAX = 0.31
DRIVER_SYNONYM_OVERLAP_MIN = 0.85
#: 🔴 DEC-289 W1 返工(2026-10-16 · 独立评审「储能 ⊃ 逆变器」)· 近义集的宽板块线。
#:    ① 定义:成员数 > 此的板块不进近义集;主驱动本身 > 此 ⇒ 它的近义集为空(只认同码)
#:    ② 口径:`ths_concept_member` 当前成员数
#:    ③ 初值来源:与 `market_mainline_daily.MAX_CLUSTER_MEMBERS`(宽概念 = 背景 · 250)同值同义;10-16 现查(近 10 日涨停 367 只的主驱动
#:       × 近义对 ≥0.85 · 按两者较大板块的成员数分档):≤150 档 148 对几乎全是嵌套同线(白酒 ~ 白酒Ⅲ · 种子生产 ~ 玉米);151 ~ 250 档
#:       42 对以同线为主(印制电路板 ~ PCB概念 240 · 出版 ~ 文化传媒概念 197);251 ~ 350 档开始伞形(宁德时代概念 303 · 汽车零部件 277);
#:       >350 档几乎全是伞形(储能 905 · 锂电池概念 613 · 新能源汽车 1,067 · 人工智能 1,085 · 国企改革 1,476)。概念成员数 p90 = 240
#:    ④ 修正触发:近义集把不同缝合主线的龙头连在一起 ⇒ 下调;同一缝合主线内主驱动互不近义的成员占比 >1/3 ⇒ 上调
#:       ⚠️ 印制电路板 ~ PCB概念 靠 PCB概念 240 ≤ 250 成立 —— PCB概念 涨过 250 时这对会断(届时与主线页「宽概念」口径一起变,不单独调)
#:    ⑤ 变更日志:2026-10-16 初版
DRIVER_SYNONYM_MAX_MEMBERS = 250
#: 🔴 DEC-289 W1 返工 · 不进近义集的板块类(属性标签不是线)。
#:    ① 定义:`ths_concept_index.theme_class` 在此集合 ⇒ 不进近义集(主驱动候选不变 · 拍板原文只排 pool / financial_state)
#:    ② 口径:theme_class 闭集(industry / macro_policy / pool / financial_state)
#:    ③ 初值来源:10-16 现查近义对里 macro_policy 的全是属性 / 地域伞(国企改革 1,476 · 地方国企改革 923 · 乡村振兴 439 ·
#:       粤港澳大湾区 500 · 央企国企改革 393 · 福建自贸区 321 · 中俄自贸区 36)—— 当近义会把一家银行和一家煤企判同线
#:    ④ 修正触发:theme_class 分类本身调整(`concept_taxonomy` 写方)
#:    ⑤ 变更日志:2026-10-16 初版
SYNONYM_EXCLUDED_THEME_CLASSES: frozenset[str] = frozenset({"macro_policy"})
#: 🔴 DEC-289 W1 返工(独立评审「电力人工智能」同时命中电力与人工智能)· 涨停原因子串匹配的长度比线。
#:    ① 定义:原因首词与板块名(去「概念」/ 级标 / 括注后的任一变体)一方包含另一方时,短的 ÷ 长的 ≥ 此才算命中(整词相等恒算)
#:    ② 口径:Python `len()` 字符数(铁律 38①)
#:    ③ 初值来源:2026-09-01 ~ 10-15 涨停 U 1,562 行 · 首词 × 票自己候选板块的子串命中 552 对(取每板块最佳变体):
#:       0.37 档以对为主(AI服务器PCB → PCB概念 · 新能源汽车减速器 → 减速器 · 折叠屏 → 柔性屏);0.33 档对错各半
#:       (电力人工智能 → 电力 · 新能源锂电池 → 电池 · 医药 → 儿童医药医疗 · 参股长飞光纤 → 光纤概念 错 / 煤炭 → 煤炭开采加工 对);
#:       0.25 ~ 0.28 档多错(拟收购民族出版社 → 出版 · 拟参投硅臻芯片 → 芯片概念)⇒ 取 0.35,掉 27 对(4.9)回落 ρ 路径(不是丢驱动)
#:    ④ 修正触发:周会抽看 limit_reason 行 — 命中错板块的例 ≥3 / 周 ⇒ 上调;明显同线却回落 ρ 的例 ≥3 / 周 ⇒ 下调
#:    ⑤ 变更日志:2026-10-16 初版
REASON_MATCH_LEN_RATIO_MIN = 0.35
#: 🔴 DEC-289 W1 返工 · 市场因子(全 A 等权日收益)当日有效的最少参与票数。
#:    ① 定义:某交易日参与等权平均的票(两日都有成交 · 收益未被异常剔除)< 此 ⇒ 那天没有市场因子,该日不进任何对齐样本
#:    ② 口径:`daily_quotes` 当日与前一交易日都有 volume > 0 的票数
#:    ③ 初值来源:与 `evidence_pack.T_DAY_MIN_QUOTE_ROWS`(当日收盘行 < 3000 = 上游未齐)同值同义;生产现查每日约 5,550 只参与
#:    ④ 修正触发:全 A 只数结构性变化(北交所扩容等)
#:    ⑤ 变更日志:2026-10-16 初版
MARKET_MIN_STOCKS = 3000
EXCLUDED_THEME_CLASSES: frozenset[str] = frozenset({"pool", "financial_state"})
#: 次名印几个(展示数 · 不是判据)
RUNNER_UP_N = 3

SOURCE_LIMIT_REASON = "limit_reason"
SOURCE_CORR = "corr"
SOURCE_NONE = "none"
KIND_CONCEPT = "concept"
KIND_INDUSTRY = "industry"


# ═══════════════════════════════ 数据形状 ═══════════════════════════════


@dataclass(frozen=True)
class Board:
    """一个候选板块(同花顺概念或行业)."""

    code: str
    name: str
    kind: str  # concept / industry
    theme_class: str | None = None


@dataclass(frozen=True)
class Candidate:
    """候选板块的联动读数(n < min_n ⇒ rho / beta 为 None)."""

    board: Board
    rho: float | None
    beta: float | None
    n: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.board.code,
            "name": self.board.name,
            "kind": self.board.kind,
            "rho": _r4(self.rho),
            "beta": _r4(self.beta),
            "n": self.n,
        }


@dataclass
class MainDriverResult:
    """一只票一个交易日的主驱动(= `stock_main_driver_daily` 一行)."""

    trade_date: date_type
    code: str
    has_driver: bool
    source: str
    driver_code: str | None
    driver_name: str | None
    driver_kind: str | None
    rho: float | None
    beta: float | None
    n_days: int
    window_td: int
    runner_up: list[dict[str, Any]] = field(default_factory=list)
    inputs_presence: dict[str, Any] = field(default_factory=dict)

    def to_row(self) -> dict[str, Any]:
        return {
            "trade_date": self.trade_date,
            "code": self.code,
            "has_driver": self.has_driver,
            "source": self.source,
            "driver_code": self.driver_code,
            "driver_name": self.driver_name,
            "driver_kind": self.driver_kind,
            "rho": _r4(self.rho),
            "beta": _r4(self.beta),
            "n_days": self.n_days,
            "window_td": self.window_td,
            "runner_up": self.runner_up,
            "inputs_presence": self.inputs_presence,
        }


def _r4(x: float | None) -> float | None:
    return None if x is None else round(float(x), 4)


# ═══════════════════════════════ 纯函数 ═══════════════════════════════


def stock_daily_returns(
    closes: Mapping[date_type, tuple[float | None, float | None, float | None]],
    days: Sequence[date_type],
    *,
    abs_max: float = DAILY_RETURN_ABS_MAX,
) -> tuple[dict[date_type, float], dict[str, int]]:
    """票的逐日收益(纯函数).

    `closes` = {交易日: (收盘, adj_factor, 成交量)};`days` = 升序交易日历(含窗口前一日)。
    `days[i]` 的收益 = 后复权收盘(days[i]) / 后复权收盘(days[i-1]) − 1 —— 相邻**日历**交易日,任一侧缺 ⇒ 那天不算
    (停牌跨日不冒充一日收益)。
    🔴 **停牌行 ≠ 缺行**:`ifind_eod` 停牌日照写一行 close = 前收、volume = 0(偶见 NULL)⇒ 成交量 0 / 空的那一行**当缺失**,
    它当天与复牌首日(前一日是停牌行)的收益都不算 —— 否则停牌日记成 0 收益进对齐样本(抬 n 又把 ρ 拉向 0),
    复牌首日把多日涨幅记成一天(W1 独立评审 10-16 · 现查 10-09 ~ 10-15 每日 11 ~ 14 行 volume=0)。
    因子一侧缺 ⇒ 退回原价比并计 `adj_missing`(除权日会失真,如实计数)。
    返 ({日: 收益}, {"adj_missing": n, "ret_anomaly": n, "suspended": 停牌行数})。
    """
    out: dict[date_type, float] = {}
    adj_missing = 0
    anomaly = 0
    dayset = set(days)
    suspended = {
        d for d, v in closes.items() if v and d in dayset and (v[2] is None or float(v[2]) <= 0)
    }
    for prev_d, d in zip(days, days[1:], strict=False):
        cur = closes.get(d)
        prv = closes.get(prev_d)
        if not cur or not prv or d in suspended or prev_d in suspended:
            continue
        c1, a1, _v1 = cur
        c0, a0, _v0 = prv
        if c1 is None or c0 is None or c0 <= 0 or c1 <= 0:
            continue
        if a1 is not None and a0 is not None and a1 > 0 and a0 > 0:
            r = (c1 * a1) / (c0 * a0) - 1.0
        else:
            adj_missing += 1
            r = c1 / c0 - 1.0
        if abs(r) > abs_max:
            anomaly += 1
            continue
        out[d] = r
    return out, {
        "adj_missing": adj_missing,
        "ret_anomaly": anomaly,
        "suspended": len(suspended - {days[0]}) if days else 0,
    }


def excess_returns(
    rets: Mapping[date_type, float], market: Mapping[date_type, float]
) -> dict[date_type, float]:
    """超额日收益 = 收益 − 当日市场因子(纯函数 · 市场缺的那天不出 ⇒ 不进对齐样本 · 不拿原始收益顶)."""
    return {d: r - market[d] for d, r in rets.items() if d in market}


def pearson_beta(xs: Sequence[float], ys: Sequence[float]) -> tuple[float | None, float | None]:
    """(ρ, β) · β = y 对 x 的回归斜率 = cov(x, y) / var(x)(纯函数).

    `xs` = 板块(解释变量)· `ys` = 票。任一侧方差为 0 或样本 <2 ⇒ (None, None)。
    """
    n = len(xs)
    if n < 2 or n != len(ys):
        return None, None
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    if sxx <= 0 or syy <= 0:
        return None, None
    rho = sxy / math.sqrt(sxx * syy)
    rho = max(-1.0, min(1.0, rho))
    return rho, sxy / sxx


def aligned(
    a: Mapping[date_type, float], b: Mapping[date_type, float]
) -> tuple[list[float], list[float]]:
    """两条日收益按共同日期对齐(升序 · 纯函数)."""
    common = sorted(set(a) & set(b))
    return [a[d] for d in common], [b[d] for d in common]


def score_candidates(
    stock_ret: Mapping[date_type, float],
    boards: Iterable[Board],
    board_rets: Mapping[str, Mapping[date_type, float]],
    *,
    min_n: int = MAIN_DRIVER_MIN_N,
) -> list[Candidate]:
    """逐候选板块算 (ρ, β, n)(纯函数 · 无日线的板块 n=0)· 有 ρ 的按 ρ 降序在前,其余在后(按代码)."""
    out: list[Candidate] = []
    for b in boards:
        br = board_rets.get(b.code) or {}
        xs, ys = aligned(br, stock_ret)
        n = len(xs)
        rho, beta = pearson_beta(xs, ys) if n >= min_n else (None, None)
        out.append(Candidate(board=b, rho=rho, beta=beta, n=n))
    return sorted(out, key=lambda c: (c.rho is None, -(c.rho or 0.0), c.board.code))


def _name_variants(name: str) -> list[str]:
    """板块名的匹配变体:去「概念」· 去罗马数字级标(Ⅱ / Ⅲ)· 去括注(纯函数)."""
    base = str(name or "").strip()
    out: list[str] = []
    for v in (
        base,
        base.replace("概念", ""),
        base.rstrip("ⅠⅡⅢⅣ").strip(),
        base.split("(")[0].split("（")[0].replace("概念", "").strip(),
    ):
        v = v.strip()
        if v and v not in out:
            out.append(v)
    return out


def reason_word_matches(word: str, board_name: str, *, len_ratio_min: float | None = None) -> bool:
    """涨停原因词是否就是这个板块(纯函数):去「概念」等后整词相等;或一方包含另一方(两侧都 ≥2 字)
    且短的一方至少占长的一方 `REASON_MATCH_LEN_RATIO_MIN`(「电力人工智能」不命中「电力」· 「AI算力PCB」照命中「PCB」)."""
    ratio = REASON_MATCH_LEN_RATIO_MIN if len_ratio_min is None else len_ratio_min
    w = str(word or "").strip()
    if len(w) < 2:
        return False
    for v in _name_variants(board_name):
        if len(v) < 2:
            continue
        if v == w:
            return True
        if (v in w or w in v) and min(len(v), len(w)) / max(len(v), len(w)) >= ratio:
            return True
    return False


def first_reason_word(reason: Any) -> str | None:
    """涨停原因 `A+B+C` 的首词(`market_mainline_daily._split_reason` 同一把尺 · 无 ⇒ None)."""
    from src.fetch.market_mainline_daily import (
        _split_reason,  # 只 import 不改(派单边界)· 延迟 import 免循环
    )

    words = _split_reason(reason)
    return words[0] if words else None


def board_overlap(a: frozenset[str] | set[str], b: frozenset[str] | set[str]) -> float:
    """两个板块成员重叠 = |A∩B| / min(|A|, |B|)(纯函数 · 任一侧空 ⇒ 0)."""
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


def _synonym_eligible(theme_class: str | None, n_members: int, max_members: int) -> bool:
    return (
        theme_class or ""
    ) not in SYNONYM_EXCLUDED_THEME_CLASSES and 0 < n_members <= max_members


def synonyms_of(
    board_code: str,
    candidates: Iterable[Board],
    members: Mapping[str, frozenset[str]],
    *,
    overlap_min: float = DRIVER_SYNONYM_OVERLAP_MIN,
    max_members: int = DRIVER_SYNONYM_MAX_MEMBERS,
) -> list[dict[str, Any]]:
    """`board_code` 在候选里的近义板块(纯函数 · 按重叠降序 · 不含自己).

    近义 = 成员重叠 ≥ overlap_min ∧ **两边**都不是属性类(`SYNONYM_EXCLUDED_THEME_CLASSES`)∧ 成员数都 ≤ max_members
    (宽板块包住一切小行业,当近义会把不同线经它连在一起 · W1 独立评审 10-16「储能 ⊃ 逆变器」)。
    主驱动本身是宽板块 / 属性类 ⇒ 近义集为空(只认同码)。条目带 `n_members` / `theme_class` 给读方核。
    """
    cand = list(candidates)
    by_code = {b.code: b for b in cand}
    mine = members.get(board_code) or frozenset()
    me = by_code.get(board_code)
    if not _synonym_eligible(me.theme_class if me else None, len(mine), max_members):
        return []
    out: list[dict[str, Any]] = []
    for b in cand:
        if b.code == board_code:
            continue
        theirs = members.get(b.code) or frozenset()
        if not _synonym_eligible(b.theme_class, len(theirs), max_members):
            continue
        ov = board_overlap(mine, theirs)
        if ov >= overlap_min:
            out.append(
                {
                    "code": b.code,
                    "name": b.name,
                    "overlap": round(ov, 4),
                    "n_members": len(theirs),
                    "theme_class": b.theme_class,
                }
            )
    return sorted(out, key=lambda x: (-x["overlap"], x["code"]))


def pick_main_driver(
    *,
    trade_date: date_type,
    code: str,
    stock_ret: Mapping[date_type, float],
    boards: Sequence[Board],
    board_rets: Mapping[str, Mapping[date_type, float]],
    limit_reason: str | None = None,
    board_members: Mapping[str, frozenset[str]] | None = None,
    rho_min: float = MAIN_DRIVER_RHO_MIN,
    min_n: int = MAIN_DRIVER_MIN_N,
    window_td: int = MAIN_DRIVER_WINDOW_TD,
    synonym_min: float = DRIVER_SYNONYM_OVERLAP_MIN,
    synonym_max_members: int = DRIVER_SYNONYM_MAX_MEMBERS,
    runner_up_n: int = RUNNER_UP_N,
    presence: Mapping[str, Any] | None = None,
) -> MainDriverResult:
    """一只票的主驱动(纯函数 · 判据见模块头).

    `stock_ret` / `board_rets` 由调用方给(`compute_main_drivers` 给的是**扣市场因子后的超额收益**)。
    `boards` 应已剔除 `EXCLUDED_THEME_CLASSES`(本函数再兜一次)。`limit_reason` = 当日涨停原因原文(非涨停 ⇒ None)。
    `board_members` = {板块码: 成员码集}(近义集用;缺 ⇒ 不记近义集,如实记 `members_missing`)。
    """
    members = board_members or {}
    eligible = [b for b in boards if (b.theme_class or "") not in EXCLUDED_THEME_CLASSES]
    cands = score_candidates(stock_ret, eligible, board_rets, min_n=min_n)
    scored = [c for c in cands if c.rho is not None]
    ip: dict[str, Any] = dict(presence or {})
    ip.update(
        {
            "stock_ret_n": len(stock_ret),
            "candidates": len(eligible),
            "candidates_with_daily": sum(1 for c in cands if c.n > 0),
            "candidates_scored": len(scored),
            "limit_up": limit_reason is not None,
        }
    )
    if eligible and not members:
        ip["members_missing"] = True

    chosen: Candidate | None = None
    source = SOURCE_NONE
    if limit_reason is not None:
        word = first_reason_word(limit_reason)
        ip["limit_reason_first"] = word
        hits = [c for c in cands if word and reason_word_matches(word, c.board.name)]
        ip["limit_reason_matched"] = [c.board.name for c in hits]
        if hits:
            # 只在**命中板块**里取 ρ 最高的(cands 已按 ρ 降序 · 无 ρ 的在后)。
            # 🔴 2026-10-16 返工撤掉「命中 ∪ 近义 family」:近义取 min 分母 ⇒ 命中板块的行业祖先 / 子行业 / 宽概念几乎必进 family,
            #    10-12 ~ 10-15 涨停 82 行里 20 行主驱动不是原因命中板块(「储能系统」→ 逆变器)。同线一致性改由读方
            #    `same_driver`(逐对 · 近义集)承担:涨停日落「PCB概念」、非涨停日落「印制电路板」照样判同线。
            chosen = hits[0]
            source = SOURCE_LIMIT_REASON
    if chosen is None and scored:
        best = scored[0]
        chosen = best
        source = SOURCE_CORR if (best.rho or 0.0) >= rho_min else SOURCE_NONE
    if chosen is not None and members:
        ip["driver_synonyms"] = synonyms_of(
            chosen.board.code,
            eligible,
            members,
            overlap_min=synonym_min,
            max_members=synonym_max_members,
        )

    has_driver = source != SOURCE_NONE
    runner = [c for c in scored if chosen is None or c.board.code != chosen.board.code]
    return MainDriverResult(
        trade_date=trade_date,
        code=code,
        has_driver=has_driver,
        source=source,
        driver_code=chosen.board.code if chosen else None,
        driver_name=chosen.board.name if chosen else None,
        driver_kind=chosen.board.kind if chosen else None,
        rho=chosen.rho if chosen else None,
        beta=chosen.beta if chosen else None,
        n_days=chosen.n if chosen else 0,
        window_td=window_td,
        runner_up=[c.as_dict() for c in runner[:runner_up_n]],
        inputs_presence=ip,
    )


def pairwise_rho(
    returns: Mapping[str, Mapping[date_type, float]],
    codes: Sequence[str] | None = None,
    *,
    min_n: int = MAIN_DRIVER_MIN_N,
) -> dict[tuple[str, str], float]:
    """票 × 票 20 日日收益 ρ(纯函数 · 键 = 排序后的码对 · 对齐样本 < min_n 或方差 0 ⇒ 不出这对)."""
    cs = sorted(dict.fromkeys(codes if codes is not None else returns.keys()))
    out: dict[tuple[str, str], float] = {}
    for i, a in enumerate(cs):
        ra = returns.get(a) or {}
        for b in cs[i + 1 :]:
            xs, ys = aligned(ra, returns.get(b) or {})
            if len(xs) < min_n:
                continue
            rho, _ = pearson_beta(xs, ys)
            if rho is not None:
                out[(a, b)] = rho
    return out


def _pair(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def synonym_codes(row: Mapping[str, Any] | None) -> frozenset[str]:
    """一行主驱动的「主驱动 ∪ 近义板块」码集(纯函数 · 无驱动 ⇒ 空集)."""
    if not row or not row.get("has_driver") or not row.get("driver_code"):
        return frozenset()
    ip = row.get("inputs_presence") or {}
    syn = ip.get("driver_synonyms") if isinstance(ip, Mapping) else None
    out = {str(row["driver_code"])}
    for s in syn or []:
        if isinstance(s, Mapping) and s.get("code"):
            out.add(str(s["code"]))
    return frozenset(out)


def same_driver(a: Mapping[str, Any] | None, b: Mapping[str, Any] | None) -> bool:
    """两只票「主驱动相同」(纯函数 · 给 W3 同线计数与 W4 敞口共用):两边都 `has_driver`,
    且同码 ∨ 一方的主驱动落在另一方的近义集里(`DRIVER_SYNONYM_OVERLAP_MIN` · 「印制电路板」与「元件」/「PCB概念」算同一条线)."""
    if not a or not b or not a.get("has_driver") or not b.get("has_driver"):
        return False
    da, db_ = a.get("driver_code"), b.get("driver_code")
    if not da or not db_:
        return False
    if da == db_:
        return True
    return str(da) in synonym_codes(b) or str(db_) in synonym_codes(a)


def exposure_groups(
    positions: Sequence[tuple[str, float]],
    drivers: Mapping[str, str | None],
    pair_rho: Mapping[tuple[str, str], float],
    rho_min: float = EXPOSURE_RHO_MIN,
    *,
    driver_synonyms: Mapping[str, Iterable[str]] | None = None,
    driver_names: Mapping[str, str | None] | None = None,
) -> list[dict[str, Any]]:
    """敞口分组(纯函数 · 并查集):主驱动相同 ∨ 两两 ρ ≥ rho_min ⇒ 同组;组合计仓位.

    `positions` = [(code, weight_pct)](同码多行合计);`drivers` = {code: driver_code}(只放 `has_driver` 的 ·
    无驱动 / 未知 ⇒ None 或缺键,不参与「主驱动相同」);`driver_synonyms` = {code: 近义板块码}(可缺 ⇒ 只认同码);
    `pair_rho` 键为排序码对。返 [{members, weight_pct, drivers, links:[{a, b, by, value}]}],按合计仓位降序、组内按仓位降序。
    """
    syn = {c: frozenset(str(x) for x in v) for c, v in (driver_synonyms or {}).items()}
    weights: dict[str, float] = {}
    for code, w in positions:
        c = str(code)
        weights[c] = weights.get(c, 0.0) + float(w or 0.0)
    codes = list(weights)
    parent = {c: c for c in codes}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    links: list[dict[str, Any]] = []
    names = driver_names or {}
    for i, a in enumerate(codes):
        for b in codes[i + 1 :]:
            da, db_ = drivers.get(a), drivers.get(b)
            if (
                da
                and db_
                and (da == db_ or da in syn.get(b, frozenset()) or db_ in syn.get(a, frozenset()))
            ):
                union(a, b)
                na, nb = names.get(a) or da, names.get(b) or db_
                links.append(
                    {
                        "a": a,
                        "b": b,
                        "by": "driver",
                        "value": na if na == nb else "≈".join(sorted({str(na), str(nb)})),
                        "code": da,
                    }
                )
                continue
            r = pair_rho.get(_pair(a, b))
            if r is not None and r >= rho_min:
                union(a, b)
                links.append({"a": a, "b": b, "by": "rho", "value": round(r, 4)})

    groups: dict[str, list[str]] = {}
    for c in codes:
        groups.setdefault(find(c), []).append(c)
    out: list[dict[str, Any]] = []
    for members in groups.values():
        ms = sorted(members, key=lambda c: (-weights[c], c))
        mset = set(ms)
        out.append(
            {
                "members": ms,
                "weight_pct": round(sum(weights[c] for c in ms), 4),
                "drivers": sorted({d for c in ms if (d := drivers.get(c))}),
                "links": [lk for lk in links if lk["a"] in mset],
            }
        )
    return sorted(out, key=lambda g: (-g["weight_pct"], g["members"][0]))


# ═══════════════════════════════ 读库(游标级 dict_row · tuple / dict 两种连接都可用 · 铁律 26) ═══════════════════════════════

_SQL_WINDOW_DAYS = """
SELECT trade_date FROM trade_calendar
WHERE is_trading_day AND trade_date <= %(d)s
ORDER BY trade_date DESC LIMIT %(n)s
"""
_SQL_CLOSES = """
SELECT code, trade_date, close, adj_factor, volume FROM daily_quotes
WHERE code = ANY(%(codes)s) AND trade_date BETWEEN %(d0)s AND %(d1)s
"""
#: 市场因子 = 全 A 等权日收益(相邻日历交易日 · 两日都有成交 · 后复权比 · 同一条异常剔除线)· 当日参与票数 < MARKET_MIN_STOCKS ⇒ 那天没有市场因子
_SQL_MARKET = """
WITH d AS (SELECT unnest(%(days)s::date[]) AS trade_date),
dd AS (SELECT trade_date, lag(trade_date) OVER (ORDER BY trade_date) AS prev_d FROM d),
q AS (
    SELECT code, trade_date, close, adj_factor, volume FROM daily_quotes
    WHERE trade_date BETWEEN %(d0)s AND %(d1)s
),
r AS (
    SELECT dd.trade_date,
           CASE WHEN c.adj_factor > 0 AND p.adj_factor > 0
                THEN (c.close * c.adj_factor) / (p.close * p.adj_factor) - 1
                ELSE c.close / p.close - 1 END AS ret
    FROM dd
    JOIN q c ON c.trade_date = dd.trade_date
    JOIN q p ON p.code = c.code AND p.trade_date = dd.prev_d
    WHERE dd.prev_d IS NOT NULL AND c.volume > 0 AND p.volume > 0 AND c.close > 0 AND p.close > 0
)
SELECT trade_date, avg(ret) AS mkt, count(*) AS n
FROM r WHERE abs(ret) <= %(absmax)s
GROUP BY trade_date
"""
_SQL_MEMBERS = """
SELECT m.code, i.ts_code, i.name, i.type, i.theme_class
FROM ths_concept_member m
JOIN ths_concept_index i ON i.ts_code = m.concept_code
WHERE m.code = ANY(%(codes)s)
"""
_SQL_BOARD_DAILY = """
SELECT ts_code, trade_date, pct_change FROM ths_concept_daily
WHERE ts_code = ANY(%(boards)s) AND trade_date BETWEEN %(d0)s AND %(d1)s
"""
_SQL_LIMIT_REASONS = """
SELECT code, reason FROM limit_list_daily
WHERE trade_date = %(d)s AND limit_status = 'U' AND code = ANY(%(codes)s)
"""


def _rows(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return list(cur.fetchall())


def _f(x: Any) -> float | None:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def window_days(conn: Any, trade_date: date_type, window_td: int) -> list[date_type]:
    """升序交易日:截至 trade_date(含)最近 window_td + 1 个(多一天给首日收益当前收)· 日历缺 ⇒ 返回实有的."""
    rows = _rows(conn, _SQL_WINDOW_DAYS, {"d": trade_date, "n": window_td + 1})
    return sorted(r["trade_date"] for r in rows)


def load_stock_returns(
    conn: Any, codes: Sequence[str], days: Sequence[date_type]
) -> tuple[dict[str, dict[date_type, float]], dict[str, dict[str, int]]]:
    """全部票一次取收盘 → 逐票日收益(`stock_daily_returns`)· 返 (收益, 逐票计数)."""
    if not codes or len(days) < 2:
        return {}, {}
    closes: dict[str, dict[date_type, tuple[float | None, float | None, float | None]]] = {}
    for r in _rows(conn, _SQL_CLOSES, {"codes": list(codes), "d0": days[0], "d1": days[-1]}):
        closes.setdefault(str(r["code"]), {})[r["trade_date"]] = (
            _f(r["close"]),
            _f(r["adj_factor"]),
            _f(r["volume"]),
        )
    rets: dict[str, dict[date_type, float]] = {}
    stats: dict[str, dict[str, int]] = {}
    for c in codes:
        rets[c], stats[c] = stock_daily_returns(closes.get(c) or {}, days)
    return rets, stats


def load_boards(conn: Any, codes: Sequence[str]) -> tuple[dict[str, list[Board]], dict[str, int]]:
    """票 → 候选板块(已剔除 `EXCLUDED_THEME_CLASSES`)· 返 (候选, 逐票被剔除数)."""
    out: dict[str, list[Board]] = {c: [] for c in codes}
    excluded: dict[str, int] = dict.fromkeys(codes, 0)
    if not codes:
        return out, excluded
    for r in _rows(conn, _SQL_MEMBERS, {"codes": list(codes)}):
        c = str(r["code"])
        tc = r.get("theme_class")
        if (tc or "") in EXCLUDED_THEME_CLASSES:
            excluded[c] = excluded.get(c, 0) + 1
            continue
        kind = KIND_INDUSTRY if str(r.get("type") or "") == "I" else KIND_CONCEPT
        out.setdefault(c, []).append(
            Board(
                code=str(r["ts_code"]),
                name=str(r["name"] or r["ts_code"]),
                kind=kind,
                theme_class=tc,
            )
        )
    for c in out:
        out[c].sort(key=lambda b: b.code)
    return out, excluded


def load_board_returns(
    conn: Any, board_codes: Iterable[str], days: Sequence[date_type]
) -> dict[str, dict[date_type, float]]:
    """板块日收益 = `pct_change / 100`(窗口内 · 首日那天不用 · NULL 跳过)."""
    bs = sorted(set(board_codes))
    if not bs or len(days) < 2:
        return {}
    keep = set(days[1:])
    out: dict[str, dict[date_type, float]] = {}
    for r in _rows(conn, _SQL_BOARD_DAILY, {"boards": bs, "d0": days[1], "d1": days[-1]}):
        v = _f(r["pct_change"])
        if v is None or r["trade_date"] not in keep:
            continue
        out.setdefault(str(r["ts_code"]), {})[r["trade_date"]] = v / 100.0
    return out


_SQL_BOARD_MEMBERS = """
SELECT concept_code, code FROM ths_concept_member WHERE concept_code = ANY(%(boards)s)
"""


def load_board_members(conn: Any, board_codes: Iterable[str]) -> dict[str, frozenset[str]]:
    """板块 → 当前成员码集(近义判定用 · `ths_concept_member` 快照)."""
    bs = sorted(set(board_codes))
    if not bs:
        return {}
    acc: dict[str, set[str]] = {}
    for r in _rows(conn, _SQL_BOARD_MEMBERS, {"boards": bs}):
        acc.setdefault(str(r["concept_code"]), set()).add(str(r["code"]))
    return {k: frozenset(v) for k, v in acc.items()}


def load_limit_reasons(conn: Any, trade_date: date_type, codes: Sequence[str]) -> dict[str, str]:
    """当日涨停(U)票 → 涨停原因原文(空串 / NULL 不算有原因)."""
    if not codes:
        return {}
    return {
        str(r["code"]): str(r["reason"])
        for r in _rows(conn, _SQL_LIMIT_REASONS, {"d": trade_date, "codes": list(codes)})
        if r.get("reason") and str(r["reason"]).strip()
    }


def load_market_returns(
    conn: Any, days: Sequence[date_type], *, min_stocks: int | None = None
) -> dict[date_type, float]:
    """市场因子 = 全 A 等权日收益(窗口内 · 当日参与票数 < `MARKET_MIN_STOCKS` 的那天不出 · 规则同 `stock_daily_returns`)."""
    if len(days) < 2:
        return {}
    lo = MARKET_MIN_STOCKS if min_stocks is None else min_stocks
    rows = _rows(
        conn,
        _SQL_MARKET,
        {
            "days": list(days),
            "d0": days[0],
            "d1": days[-1],
            "absmax": DAILY_RETURN_ABS_MAX,
        },
    )
    out: dict[date_type, float] = {}
    for r in rows:
        v = _f(r["mkt"])
        if v is not None and int(r["n"] or 0) >= lo:
            out[r["trade_date"]] = v
    return out


def compute_main_drivers(
    conn: Any,
    trade_date: date_type,
    codes: Sequence[str],
    *,
    window_td: int = MAIN_DRIVER_WINDOW_TD,
    min_n: int = MAIN_DRIVER_MIN_N,
    rho_min: float = MAIN_DRIVER_RHO_MIN,
    market: Mapping[date_type, float] | None = None,
) -> list[MainDriverResult]:
    """读库 + 纯函数:一批票在 trade_date 的主驱动(不写库 · 写库在 `src/fetch/main_driver_job.py`).

    🔴 ρ / β 算在**超额收益**上(票与板块各减当日全 A 等权收益 · `load_market_returns`):原始收益里人人都有市场 β,
    「最佳 ρ ≥0.5」几乎人人过(W1 独立评审 10-16:随机 1500 只 88% has_driver · 最佳 ρ 中位 0.77)。
    市场因子缺的那天不进对齐样本(不拿原始收益顶);`market` 给定 ⇒ 用它(回补 / 测试)。
    原始口径的主驱动 ρ / β 记在 `inputs_presence.raw_rho` / `raw_beta`(并排可比 · 不参与判据)。
    """
    cs = list(dict.fromkeys(str(c) for c in codes if c))
    if not cs:
        return []
    days = window_days(conn, trade_date, window_td)
    stock_rets, stock_stats = load_stock_returns(conn, cs, days)
    boards, excluded = load_boards(conn, cs)
    all_boards = {b.code for bl in boards.values() for b in bl}
    board_rets = load_board_returns(conn, all_boards, days)
    members = load_board_members(conn, all_boards)
    reasons = load_limit_reasons(conn, trade_date, cs)
    mkt = dict(market) if market is not None else load_market_returns(conn, days)
    board_ex = {b: excess_returns(r, mkt) for b, r in board_rets.items()}
    base_presence: dict[str, Any] = {
        "window": [days[1].isoformat(), days[-1].isoformat()] if len(days) >= 2 else None,
        "calendar_days": max(len(days) - 1, 0),
        "factor": "excess_vs_all_a_equal_weight",
        "market_days": len(mkt),
    }
    if len(days) - 1 < window_td:
        base_presence["calendar_short"] = True
    if days and days[-1] != trade_date:
        base_presence["last_trading_day"] = days[-1].isoformat()
    out: list[MainDriverResult] = []
    for c in cs:
        pres = dict(base_presence)
        pres.update(stock_stats.get(c) or {})
        pres["excluded_theme_class"] = excluded.get(c, 0)
        raw = stock_rets.get(c) or {}
        res = pick_main_driver(
            trade_date=trade_date,
            code=c,
            stock_ret=excess_returns(raw, mkt),
            boards=boards.get(c) or [],
            board_rets=board_ex,
            limit_reason=reasons.get(c),
            board_members=members,
            rho_min=rho_min,
            min_n=min_n,
            window_td=window_td,
            presence=pres,
        )
        if res.driver_code:
            xs, ys = aligned(board_rets.get(res.driver_code) or {}, raw)
            rr, rb = pearson_beta(xs, ys) if len(xs) >= min_n else (None, None)
            res.inputs_presence["raw_rho"] = _r4(rr)
            res.inputs_presence["raw_beta"] = _r4(rb)
        out.append(res)
    return out


def stock_returns_window(
    conn: Any,
    trade_date: date_type,
    codes: Sequence[str],
    window_td: int = MAIN_DRIVER_WINDOW_TD,
    *,
    excess: bool = True,
    market: Mapping[date_type, float] | None = None,
) -> dict[str, dict[date_type, float]]:
    """敞口用:一批票同一窗口的日收益(读库 · 给 `pairwise_rho`)· 默认超额口径(同 `compute_main_drivers`)."""
    days = window_days(conn, trade_date, window_td)
    rets, _ = load_stock_returns(conn, list(dict.fromkeys(codes)), days)
    if not excess:
        return rets
    mkt = dict(market) if market is not None else load_market_returns(conn, days)
    return {c: excess_returns(r, mkt) for c, r in rets.items()}


# ═══════════════════════════════ 渲染(给总控接线 · 只读) ═══════════════════════════════

#: 读最近一行时最多往回看几个自然日(周末 + 长假 · 超过 ⇒ 当没有行,现算)
STORED_LOOKBACK_DAYS = 10

_SQL_STORED = """
SELECT DISTINCT ON (code) code, trade_date, has_driver, source, driver_code, driver_name, driver_kind,
       rho, beta, n_days, window_td, runner_up, inputs_presence
FROM stock_main_driver_daily
WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s::date - %(back)s::int
ORDER BY code, trade_date DESC
"""
_SQL_NAMES = "SELECT code, name FROM stocks WHERE code = ANY(%(codes)s)"


def load_main_drivers(
    conn: Any, trade_date: date_type, codes: Sequence[str], *, compute_missing: bool = True
) -> dict[str, dict[str, Any]]:
    """每只票最近一行(≤ trade_date · 回看 `STORED_LOOKBACK_DAYS` 自然日);缺行且 `compute_missing` ⇒ 现算(不写库 · 标 `live`).

    返 {code: row dict(表列 + `stale`: 行日 ≠ trade_date · `live`: 现算)}。表未建 / 读失败 ⇒ 走现算。
    """
    cs = list(dict.fromkeys(str(c) for c in codes if c))
    out: dict[str, dict[str, Any]] = {}
    if not cs:
        return out
    try:
        # savepoint:表未建(迁移未跑)时只回滚这一步,不把调用方(证据包建包 / 快核)的事务一起打死
        with conn.transaction():
            stored = _rows(
                conn, _SQL_STORED, {"codes": cs, "d": trade_date, "back": STORED_LOOKBACK_DAYS}
            )
        for r in stored:
            row = dict(r)
            row["stale"] = row["trade_date"] != trade_date
            row["live"] = False
            out[str(r["code"])] = row
    except Exception as e:  # noqa: BLE001 · 读表失败 ⇒ 现算兜底,不让读方整页塌
        logger.warning(f"main_driver · 读表失败走现算 · {type(e).__name__}: {e!s:.120}")
    missing = [c for c in cs if c not in out]
    if missing and compute_missing:
        for res in compute_main_drivers(conn, trade_date, missing):
            row = res.to_row()
            row["stale"] = False
            row["live"] = True
            out[res.code] = row
    return out


def _names(conn: Any, codes: Sequence[str]) -> dict[str, str]:
    try:
        with conn.transaction():
            rows = _rows(conn, _SQL_NAMES, {"codes": list(codes)})
        return {str(r["code"]): str(r["name"]) for r in rows if r.get("name")}
    except Exception:  # noqa: BLE001 · 名字缺 ⇒ 只印代码
        return {}


def _read_failed_line(what: str, e: Exception) -> str:
    return f"{what} 没读成({type(e).__name__}: {str(e)[:80]})—— 不等于「无驱动 / 无敞口」"


def _fmt2(x: Any) -> str:
    v = _f(x)
    return "—" if v is None else f"{v:.2f}"


def driver_phrase(row: Mapping[str, Any] | None) -> str:
    """一行主驱动读数的人话(纯函数 · 例「主驱动 印制电路板 ρ0.84 β1.12 n20」)."""
    if not row:
        return "主驱动 没读成(无行 · 现算也缺)"
    kind = "行业" if row.get("driver_kind") == KIND_INDUSTRY else "概念"
    name = row.get("driver_name")
    rho = _f(row.get("rho"))
    beta = _f(row.get("beta"))
    n = int(row.get("n_days") or 0)
    num = (
        f" 超额ρ{rho:.2f} β{beta:.2f}" if rho is not None and beta is not None else " 超额ρ— β—"
    ) + f" n{n}"
    src = row.get("source")
    if src == SOURCE_LIMIT_REASON:
        ip = row.get("inputs_presence") or {}
        word = ip.get("limit_reason_first") if isinstance(ip, Mapping) else None
        why = f"涨停原因首词「{word}」" if word else "涨停原因"
        return f"主驱动 {name}({kind} · {why}){num}"
    if src == SOURCE_CORR:
        return f"主驱动 {name}({kind}){num}"
    if name:
        return f"无明确驱动(个股行情)· 最高 {name}({kind}){num}"
    ip = row.get("inputs_presence") or {}
    srn = ip.get("stock_ret_n") if isinstance(ip, Mapping) else None
    nb = ip.get("candidates_with_daily") if isinstance(ip, Mapping) else None
    return f"无明确驱动 · 样本不足(票日收益 {srn if srn is not None else '—'} 天 · 有日线候选 {nb if nb is not None else '—'} 个)"


_SQL_HOLDING_WEIGHTS = """
WITH eq AS (
    SELECT equity FROM account_equity_daily WHERE account_id = 'main' AND trade_date <= %(d)s
    ORDER BY trade_date DESC LIMIT 1
)
SELECT h.code, h.quantity_shares * q.close / NULLIF((SELECT equity FROM eq), 0) * 100.0 AS w
FROM holdings h
JOIN LATERAL (
    SELECT close FROM daily_quotes WHERE code = h.code AND trade_date <= %(d)s ORDER BY trade_date DESC LIMIT 1
) q ON true
WHERE h.closed_at IS NULL AND h.account_id = 'main' AND COALESCE(h.quantity_shares, 0) > 0
"""


def holding_positions(conn: Any, as_of: date_type) -> list[tuple[str, float]]:
    """主账户活持仓 [(code, 现权重 %)](收盘价 × 股数 ÷ 最近权益 · W4 敞口读数用)· 读失败 ⇒ [](只回滚自己的 savepoint)."""
    try:
        with conn.transaction():
            rows = _rows(conn, _SQL_HOLDING_WEIGHTS, {"d": as_of})
    except Exception as e:  # noqa: BLE001
        logger.warning(f"main_driver · 持仓权重读失败 · {type(e).__name__}: {e!s:.120}")
        return []
    return [(str(r["code"]), float(r["w"] or 0.0)) for r in rows]


def render_main_driver_lines(conn: Any, trade_date: date_type, codes: Sequence[str]) -> list[str]:
    """逐票一行「代码 名称 · 主驱动 … · 次 …」(只读 · 缺行现算标「现算」· 行日旧标日期).

    🔴 永不向调用方抛:整段在 savepoint 里,任何读失败 ⇒ 一行「没读成(原因)」,调用方的事务不受影响。
    """
    cs = list(dict.fromkeys(str(c) for c in codes if c))
    if not cs:
        return []
    try:
        with conn.transaction():
            rows = load_main_drivers(conn, trade_date, cs)
    except Exception as e:  # noqa: BLE001 · 读方页不许被一块读数打塌
        logger.warning(f"main_driver · 渲染失败 · {type(e).__name__}: {e!s:.120}")
        return [_read_failed_line("主驱动", e)]
    names = _names(conn, cs)
    # 🔴 DEC-292:主驱动板块的双轴状态(`driver_board_lifecycle_daily` · 20:03)接在主驱动后面 ——
    #    推翻协议「主驱动不在退潮」与持仓法庭「主驱动板块弱 ∧ 破位 ⇒ 必出终态」读的就是这一句
    from src.analytics.segment_lifecycle import board_state_phrase
    from src.db.board_lifecycle import board_states

    bstates = board_states(
        conn,
        trade_date,
        [
            str(r.get("driver_code"))
            for r in rows.values()
            if r.get("has_driver") and r.get("driver_code")
        ],
    )
    lines: list[str] = []
    for c in cs:
        row = rows.get(c)
        head = f"{c} {names.get(c, '')}".rstrip()
        text = driver_phrase(row)
        if row and row.get("has_driver"):
            b = bstates.get(str(row.get("driver_code") or ""))
            text += " · " + (board_state_phrase(b) if b else "板块态没读成")
        tail: list[str] = []
        if row:
            ru = [x for x in (row.get("runner_up") or []) if isinstance(x, Mapping)][:2]
            if ru:
                tail.append(
                    "次 " + " / ".join(f"{x.get('name')} {_fmt2(x.get('rho'))}" for x in ru)
                )
            if row.get("live"):
                tail.append("现算")
            elif row.get("stale"):
                td = row.get("trade_date")
                tail.append(f"{td.isoformat() if isinstance(td, date_type) else td} 读数")
        lines.append(f"{head} · {text}" + (f" · {' · '.join(tail)}" if tail else ""))
    return lines


def render_exposure_lines(
    conn: Any,
    trade_date: date_type,
    positions: Sequence[tuple[str, float]],
    *,
    rho_min: float = EXPOSURE_RHO_MIN,
) -> list[str]:
    """敞口组读数(只印不拦 · W4):多只一组的逐组一行,单只成组的并一行.

    `positions` = [(code, weight_pct)] —— 持仓现权重 ∪ 清单目标权重,由调用方给(本函数不猜口径 · 百分数 17.0 = 17%)。
    🔴 永不向调用方抛(同 `render_main_driver_lines`)。
    """
    pos = [(str(c), float(w or 0.0)) for c, w in positions if c]
    if not pos:
        return []
    codes = list(dict.fromkeys(c for c, _ in pos))
    try:
        with conn.transaction():
            rows = load_main_drivers(conn, trade_date, codes)
            rets = stock_returns_window(conn, trade_date, codes)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"main_driver · 敞口渲染失败 · {type(e).__name__}: {e!s:.120}")
        return [_read_failed_line("敞口组", e)]
    drivers = {c: (r.get("driver_code") if r.get("has_driver") else None) for c, r in rows.items()}
    dnames = {c: r.get("driver_name") for c, r in rows.items()}
    syns = {c: synonym_codes(r) for c, r in rows.items()}
    pr = pairwise_rho(rets, codes)
    groups = exposure_groups(pos, drivers, pr, rho_min, driver_synonyms=syns, driver_names=dnames)
    names = _names(conn, codes)
    w = dict.fromkeys(codes, 0.0)
    for c, x in pos:
        w[c] += x
    lines: list[str] = []
    singles: list[str] = []
    n_group = 0
    for g in groups:
        ms = g["members"]
        if len(ms) == 1:
            c = ms[0]
            singles.append(f"{c} {names.get(c, '')} {w[c]:.1f}%".replace("  ", " "))
            continue
        n_group += 1
        basis: list[str] = []
        drv_vals = list(
            dict.fromkeys(str(lk["value"]) for lk in g["links"] if lk["by"] == "driver")
        )
        basis += [f"主驱动同为{v}" for v in drv_vals]
        basis += [
            f"{lk['a']}×{lk['b']} ρ{float(lk['value']):.2f}"
            for lk in g["links"]
            if lk["by"] == "rho"
        ]
        mem = " / ".join(f"{c} {names.get(c, '')} {w[c]:.1f}%".replace("  ", " ") for c in ms)
        lines.append(
            f"敞口组 {n_group} · 合计 {g['weight_pct']:.1f}% · {mem} · 依据 " + ";".join(basis)
        )
    if singles:
        lines.append(
            "各自成组(主驱动不同且两两超额 ρ <" + f"{rho_min:.2f})· " + " · ".join(singles)
        )
    return lines


__all__ = [
    "DAILY_RETURN_ABS_MAX",
    "DRIVER_SYNONYM_MAX_MEMBERS",
    "DRIVER_SYNONYM_OVERLAP_MIN",
    "MARKET_MIN_STOCKS",
    "REASON_MATCH_LEN_RATIO_MIN",
    "SYNONYM_EXCLUDED_THEME_CLASSES",
    "EXCLUDED_THEME_CLASSES",
    "holding_positions",
    "EXPOSURE_RHO_MIN",
    "MAIN_DRIVER_MIN_N",
    "MAIN_DRIVER_RHO_MIN",
    "MAIN_DRIVER_WINDOW_TD",
    "Board",
    "Candidate",
    "MainDriverResult",
    "board_overlap",
    "compute_main_drivers",
    "excess_returns",
    "load_market_returns",
    "driver_phrase",
    "exposure_groups",
    "first_reason_word",
    "load_main_drivers",
    "pairwise_rho",
    "pearson_beta",
    "pick_main_driver",
    "reason_word_matches",
    "render_exposure_lines",
    "render_main_driver_lines",
    "same_driver",
    "score_candidates",
    "stock_daily_returns",
    "stock_returns_window",
    "synonym_codes",
    "synonyms_of",
]
