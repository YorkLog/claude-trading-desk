"""五主体筹码性格标签(DEC-171 批1 ④ · design_D_datalayer §2 · 本包核心)

⚠️ DEC-171 钦定(2026-08-01)· 每晚 20:03 对覆盖宇宙算 retail/hotmoney/inst/quant/nt
   五分(0-100 · NULL=不可算)+ 主导标签 · 写 chip_persona_daily。
   慢变量:盘中不重算,扳机/证据包只消费(design_D §2.6)。
重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/redesign-2026-08/modules/design_D_datalayer.md §2 + BATCH1-LOG.md

三层结构(early_footprint 范式):
- 纯 SQL 批量取数:全宇宙一次 `WHERE code = ANY(...)` · 禁逐票循环查库
- 纯函数打分:五主体逐信号(零 IO 可单测)+ 通用归一 + 主标签规则
- 编排:select_persona_universe(export 给证据包复用)→ fetch bundle → 打分 → bulk upsert
  + run_persona_backfill(首晚建史)+ job 20:03(lhb 19:50 / etf_quote 19:45 之后)

通用归一(§2 钦定):子信号先转 0-100(分位=60d percentile rank / 计数=分档映射 /
比值=线性夹断)→ 加权和。null 信号权重重归一;zero 信号按 0 分计入;单主体有效权重
合计 <0.5 → 该主体 NULL 并在 signals 标 low_conf。

缺失语义二分(§0 原则 3):「30d 无 LHB」= 结构性零(计 0 分);「源缺/非标的/明细缺」
= null(重归一 + coverage 降级)——跨票可比,不让覆盖差的票被系统性压分。

批1 已知降级(诚实标注 · 不伪造):
- 竞价撤单率信号恒 null(iFinD L2 只给持仓+法庭票 · 留接口)
- ~~宽基成分 config/index_membership.yaml 批1 空表 → nt 成分/ETF 信号 null(待周会人工灌)~~
  ✅ **已解(DEC-176 §6.7 · 2026-08-11)**:tushare `index_weight` 灌入四大宽基 **1,850 条**
  (as_of 2026-07-31)⇒ 全宇宙 `nt` 非空 **200/200**(修前全 null)。
  代码逻辑本就正确(判 `membership_loaded`),此前是 **config 空 + 注释里那句"无稳定免费源"是错前提**。
  ✅ **已解(DEC-177 + 0126 · fd_share 份额腿)**:`nt` 信号② 已从方向盲的成交额分位
  升级为「申赎方向可判」(份额日间差 = 申购/赎回 · 见本文件 :634/:1187)。
  ~~仍是方向盲 ⇒ 禁写「国家队在买」~~ 是 0126 前的旧结论(晚4 陈文清 2026-08-21);
  ⚠️ 引用方向须注明时效边界:份额当晚可能未发布(`ifind_etf_fund` 19:50 取不到 ⇒ 次日 08:40 补)。
- ETF 申赎四路不可得 → nt 信号 2 降级「旗舰 ETF 成交额 60d 分位」(BATCH1-LOG ①)

实现层备注(80% 开放 · 阈值可调 · 测试守护不漂移):
- 人气榜设计式「100-rank/50(top500 线性)」自相矛盾(rank=500 → 90 断崖)· 取
  「top500 线性」语义 100−rank/5(500 名=0 平滑衔接榜外)
- 席位匹配:lhb_inst.exalter 为全称(含「股份有限公司」),seat_tags/seats 为短名 →
  ILIKE 语义在归一化(剥公司后缀)后执行,防全漏(2026-08-01 真库实证)
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Sequence
from datetime import date as date_type
from datetime import timedelta
from pathlib import Path
from typing import Any

import psycopg
import yaml
from psycopg.types.json import Jsonb

from src.core.capital_flow import DC_READ_VENDORS, FLOW_READ_VENDORS_SQL, dc_fill_note
from src.core.logging import get_logger
from src.core.reading_calibers import holders_trend_sql
from src.core.time_utils import today_cn
from src.db.lhb_pg import (  # noqa: PLC2701 · 括号折法与 seat_key 同一份
    _PAREN_FOLD,
    counted_lhb_rows,
    dedupe_seat_rows,
    load_counted_lhb,
)
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

UNIVERSE_TARGET = (
    320  # DEC-234(2026-09-19):第四层再加簇内未涨停强候选(surge_codes)⇒ 280 → 320 不挤池
)
UNIVERSE_HARD_CAP = 320

# ── 分位窗(§0 原则 4:日频 60 交易日 · §7:不足 40d 不输出假分位)──
_PCTL_WINDOW = 60
_PCTL_MIN_N = 40

# 单主体有效信号权重下限(§2 归一化钦定:<0.5 → 该主体 NULL + low_conf)
_MIN_VALID_WEIGHT = 0.5

# ── 五主体信号权重(§2.1-2.5 钦定 · 每主体 Σ=1.0)──
RETAIL_WEIGHTS: dict[str, float] = {
    "hot_rank": 0.30,  # 人气排名(zero)
    "margin_momo": 0.20,  # 融资余额 5d 增速 60d 分位(非标的=null)
    "small_inflow": 0.20,  # (small+medium) 5d 均值 60d 分位(null)
    "auction_cancel": 0.15,  # 竞价撤单率(批1 恒 null 留接口)
    "turnover_pct": 0.15,  # turnover_rate_f 60d 分位(null)
}
HOTMONEY_WEIGHTS: dict[str, float] = {
    "lhb_freq": 0.40,  # 30d 上榜频次(zero · BJ 用准上榜 proxy)
    "seat_quality": 0.30,  # 买方席位质量(明细缺→null · BJ 恒 null)
    "direction": 0.15,  # 最近上榜游资席位合计净买(zero)
    "seal_behavior": 0.15,  # 涨停封单额/流通市值 60d 最大分档(zero)
}
INST_WEIGHTS: dict[str, float] = {
    "lhb_inst_seat": 0.25,  # 机构专用席 30d 净买(zero)
    "block_inst": 0.20,  # 大宗机构接盘(zero)
    "survey_heat": 0.25,  # 90d 调研次数分档(zero)
    "holder_structure": 0.15,  # 户数降+户均升(冻结→null)
    "report_coverage": 0.15,  # 90d 研报家数分档(zero)
}
QUANT_WEIGHTS: dict[str, float] = {
    "lhb_quant_seat": 0.35,  # 量化席位出现×规模占比(明细缺→null)
    "turnover_vs_vol": 0.25,  # 高换手低波动
    "microcap_expo": 0.20,  # 小微盘因子暴露
    "active_no_direction": 0.20,  # 无方向高活跃
}
NT_WEIGHTS: dict[str, float] = {
    "index_member": 0.50,  # 宽基成分(config 空表→null · 非成分=zero)
    "etf_heat": 0.30,  # 对应旗舰 ETF 成交额 60d 分位(降级版 · null)
    "state_fund_holder": 0.20,  # 汇金/证金/国资平台在 top10(冻结→null)
}

# ── 分档 / 阈值(钦定默认 · 实现层可调 · 测试守护)──
_HOT_RANK_TOP = 500  # 人气榜 top500 线性
_MARGIN_MOMO_LAG = 5  # 融资余额增速 lag(5 交易日)
_FREQ_BUCKETS = (0.0, 40.0, 60.0, 85.0)  # 0/1/2/≥3 次
_SEAL_TIERS = ((0.03, 100.0), (0.015, 70.0), (0.005, 40.0))  # 封单/流通市值分档
_SURVEY_BUCKETS = ((0, 0.0), (2, 40.0), (5, 70.0))  # 0 / 1-2 / 3-5 / >5 → 95
_REPORT_BUCKETS = ((0, 0.0), (3, 40.0), (8, 70.0))  # 0 / 1-3 / 4-8 / >8 → 95
_MCAP_TIERS = ((30.0, 100.0), (50.0, 80.0), (100.0, 55.0), (200.0, 25.0))  # circ_mv_yi 亿
_MICRO_PROXY_BONUS = 10.0
_QUANT_PRESENCE_GAIN = 300.0  # 量化席位 Σ(权重×规模占比) → ×300 映射 0-100
_ACT_TURNOVER_PCT = 5.0  # 换手 >5% 算高活跃日
_BJ_PROXY_PCT = 0.15  # BJ 准上榜:单日 |涨幅|≥15%(±30% 板对应主板上榜线缩放)
_BJ_PROXY_TURNOVER = 10.0  # 且换手 ≥10%
_NEW_LISTING_DAYS = 60  # 新上市 <60d → 标签强制「数据未熟」
_HOLDER_STALE_DAYS = 180  # 股东结构快照冻结阈(季频 + 披露滞后容忍)
_STATE_HOLDER_STALE_DAYS = 400  # top10 期报冻结阈
_INDEX_SCORE = {"sse50": 85.0, "hs300": 85.0, "csi500": 60.0, "csi1000": 40.0}
_INDEX_TO_ETF = {"sse50": ("510050",), "hs300": ("510300", "159919"), "csi500": ("510500",)}
# 汇金/证金/国资运营平台 持有人名匹配子串(§2.5 · 「证金」非「证券金融」子串故双列)
_STATE_FUND_PATTERNS = ("汇金", "证金", "证券金融", "国新", "诚通")
# 席位 tier → 席位质量分(traders.tier 真值域:top1/tier1/tier2_active/institution)
_HOTMONEY_TIER_SCORE = {"top1": 100.0, "tier1": 70.0, "tier2_active": 50.0, "known": 50.0}
_HOTMONEY_TAG_SCORE = 70.0  # seat_tags tag='hot_money' 人工收录席 → 一线档
_HOTMONEY_UNNAMED_SCORE = 30.0  # 无名席

_PERSONA_ORDER: tuple[str, ...] = ("retail", "hotmoney", "inst", "quant", "nt")
_PERSONA_CN = {
    "retail": "散户",
    "hotmoney": "游资",
    "inst": "机构",
    "quant": "量化",
    "nt": "宽基ETF",
}
_LABEL_DOMINANT = 60
_LABEL_SECOND = 55
_LABEL_COLD = 40
_LOW_COVERAGE_N = 3

# ⚠️ DEC-171 批1 design_D §2.6 钦定三阈值(60 主导 / 55 双主导 / 40 冷门)· **本批不动**
# 本批加的是**词汇**不是阈值 —— 详见 build_label docstring「在场 ≠ 主导」。
# 席位「在场」判据(事实层 · 二元 · 不看合成分)
_PRESENCE_MIN_LHB_DAYS = 1  # 窗口内上榜 ≥1 次
_PRESENCE_MIN_BUY_SEATS = 1  # 且有买方席位(明细可读)

# 标签显示宽度上限 —— **消费侧截断宽度必须 import 这个常量**,不许各写各的数字。
# 最长组合实测:「游资+机构参与·分歧(低覆盖)」= 15 字(双主体 + 参与 + 分歧 + 低覆盖后缀)。
# 之前 evidence_pack 硬写 `_cut(label, 10)`,而本批把方向加进标签后,10 字正好把方向切掉 ——
# 语法与显示宽度分居两个文件、各自演进,是这类「改了 A 忘了 B」的固定来源。
LABEL_MAX_CHARS = 16

_MEMBERSHIP_PATH = Path(__file__).parent.parent.parent / "config" / "index_membership.yaml"
#: 机构专用接盘的大宗:折价不超过 5%(小数口径)算浅折价 80 分,更深的 0 分
BLOCK_INST_SHALLOW_DISCOUNT = -0.05

# 公司名归一化(席位匹配用 · exalter 全称 vs seat_tags/seats 短名)
_COMPANY_SUFFIXES = ("股份有限公司", "有限责任公司", "有限公司")


# ════════════════════ 通用纯函数(零 IO 可单测) ════════════════════


def _f(v: Any) -> float | None:
    """安全 float(NaN/None/坏值 → None)"""
    if v is None:
        return None
    try:
        f = float(v)
        return None if f != f else f  # NaN guard
    except (TypeError, ValueError):
        return None


def _i(v: Any) -> int:
    try:
        return int(v) if v is not None else 0
    except (TypeError, ValueError):
        return 0


def _sig(value: Any, score: float | None, missing: str, **extra: Any) -> dict[str, Any]:
    """单信号透明结构(镜像 early_footprint:value + score + present + 缺失语义)"""
    d: dict[str, Any] = {
        "value": value,
        "score": None if score is None else round(float(score), 2),
        "present": score is not None,
        "missing": missing,
    }
    d.update({k: v for k, v in extra.items() if v is not None})
    return d


def pctl_rank_latest(values_desc: Sequence[float | None]) -> tuple[float | None, int]:
    """最新值在 60 交易日窗内的 percentile rank(0-100)· 返 (分位, 有效窗长)

    - values_desc:最新在前 · None 值剔除后取前 60
    - 窗长 <40(_PCTL_MIN_N)→ (None, n):不输出假分位(§7 钦定)
    - 并列取半(midrank):全相等序列 → 50(不偏 0/100)
    """
    clean = [float(v) for v in values_desc if v is not None][:_PCTL_WINDOW]
    n = len(clean)
    if n < _PCTL_MIN_N:
        return None, n
    latest, others = clean[0], clean[1:]
    less = sum(1 for v in others if v < latest)
    equal = sum(1 for v in others if v == latest)
    return round(100.0 * (less + 0.5 * equal) / len(others), 2), n


def rolling_mean_series(values_desc: Sequence[float | None], k: int) -> list[float | None]:
    """最新在前的 k 日滚动均值序列(窗内非 None ≥ k//2+1 才出值 · 否则 None)"""
    out: list[float | None] = []
    n = len(values_desc)
    min_present = k // 2 + 1
    for i in range(max(0, n - k + 1)):
        window = [float(v) for v in values_desc[i : i + k] if v is not None]
        out.append(round(sum(window) / len(window), 4) if len(window) >= min_present else None)
    return out


def growth_series(values_desc: Sequence[float | None], lag: int) -> list[float | None]:
    """最新在前的 lag 期增速序列:g_i = v_i / v_{i+lag} − 1(基期 ≤0 或缺 → None)"""
    out: list[float | None] = []
    for i in range(max(0, len(values_desc) - lag)):
        a, b = _f(values_desc[i]), _f(values_desc[i + lag])
        out.append(round(a / b - 1.0, 6) if a is not None and b is not None and b > 0 else None)
    return out


def normalize_seat_name(s: Any) -> str:
    """席位名归一化:全角括号折半角 + 剥公司后缀 +「证券营业部」→「营业部」+ 去空格

    实证(2026-08-01 真库):exalter=「中信建投证券股份有限公司天津解放南路证券营业部」·
    seats.seat_name=「国泰君安证券上海海阳西路营业部」→ 裸 ILIKE 全漏 · 必须归一化后 contains。
    🔴 2026-11-12(台账 #1162 · 低项 N8):重复席位合并后只留半角写法(tushare 段)· 11-05 及更早问财段的上榜行是全角括号 ⇒
    先把全角括号折成半角,折法与 `lhb_pg.seat_key` 同一份(`_PAREN_FOLD`),两边都折 ⇒ 包含匹配不因括号写法漏。
    """
    t = str(s or "").translate(_PAREN_FOLD).strip().replace(" ", "")
    for suf in _COMPANY_SUFFIXES:
        t = t.replace(suf, "")
    return t.replace("证券营业部", "营业部")


def combine_persona(
    signals: dict[str, dict[str, Any]], weights: dict[str, float]
) -> tuple[int | None, float]:
    """通用归一(§2 钦定):null 重归一 · zero 已在信号层计 0 分 · 有效权重 <0.5 → None

    返 (主体分 0-100 int | None, 有效权重合计)。
    """
    valid_w = 0.0
    acc = 0.0
    for key, w in weights.items():
        score = (signals.get(key) or {}).get("score")
        if score is None:
            continue
        valid_w += w
        acc += w * float(score)
    if valid_w < _MIN_VALID_WEIGHT:
        return None, round(valid_w, 4)
    raw = acc / valid_w
    return int(round(min(100.0, max(0.0, raw)))), round(valid_w, 4)


def _bucket_count(n: int, buckets: tuple[tuple[int, float], ...], top: float) -> float:
    """计数分档映射:n ≤ 阈值取该档 · 全超 → top"""
    for limit, score in buckets:
        if n <= limit:
            return score
    return top


def _freq_bucket(n: int) -> float:
    """上榜频次分档(§2.2:0→0 / 1→40 / 2→60 / ≥3→85)"""
    if n <= 0:
        return _FREQ_BUCKETS[0]
    if n == 1:
        return _FREQ_BUCKETS[1]
    if n == 2:
        return _FREQ_BUCKETS[2]
    return _FREQ_BUCKETS[3]


# ════════════════════ 席位匹配纯函数 ════════════════════


def match_seat_tiers(
    exalters: Sequence[str],
    seat_dir: Sequence[tuple[str, str]],
    hotmoney_patterns: Sequence[str],
) -> list[str]:
    """买方席位名 → 命中的游资 tier 列表(top1/tier1/tier2_active/known)

    - seat_dir:[(归一化席位名, tier)](seats JOIN traders · tier 空串=库内无主席位→known)
    - hotmoney_patterns:seat_tags tag='hot_money' 归一化 pattern(命中记 'known')
    - institution tier 不算游资 · 跳过(机构席走 inst 主体)
    """
    hits: list[str] = []
    for ex in exalters:
        norm_ex = normalize_seat_name(ex)
        if not norm_ex:
            continue
        for name, tier in seat_dir:
            if not name or name not in norm_ex:
                continue
            if tier == "institution":
                continue
            hits.append(tier if tier in _HOTMONEY_TIER_SCORE else "known")
        for pat in hotmoney_patterns:
            if pat and pat in norm_ex:
                hits.append("known")
    return hits


def seat_quality_score(tiers: Sequence[str]) -> float:
    """席位质量分:命中 tier 取最高档 · 无命中=无名席 30(§2.2 信号2)"""
    if not tiers:
        return _HOTMONEY_UNNAMED_SCORE
    return max(
        max(_HOTMONEY_TIER_SCORE.get(t, _HOTMONEY_TAG_SCORE) for t in tiers),
        _HOTMONEY_UNNAMED_SCORE,
    )


def quant_seat_presence(
    inst_rows: Sequence[dict[str, Any]],
    lhb_amounts: dict[Any, float],
    quant_patterns: Sequence[tuple[str, float]],
) -> float:
    """量化席位出现强度 = Σ(pattern 权重 × 该席当日买卖额 / 当日龙虎榜总额)(§2.4 信号1)

    - inst_rows:30d lhb_inst 行(买卖两侧都算 · 量化 T0 双向)
    - lhb_amounts:{trade_date: l_amount}(share 分母 · 缺/0 → 该行计 0)
    """
    presence = 0.0
    for r in inst_rows:
        norm_ex = normalize_seat_name(r.get("exalter"))
        if not norm_ex:
            continue
        w_hit = 0.0
        for pat, w in quant_patterns:
            if pat and pat in norm_ex:
                w_hit = max(w_hit, float(w))
        if w_hit <= 0:
            continue
        total = _f(lhb_amounts.get(r.get("trade_date"))) or 0.0
        traded = (_f(r.get("buy")) or 0.0) + (_f(r.get("sell")) or 0.0)
        share = min(1.0, traded / total) if total > 0 else 0.0
        presence += w_hit * share
    return presence


# ════════════════════ 五主体打分纯函数(输入=预取行 dict) ════════════════════


def score_retail(row: dict[str, Any]) -> tuple[int | None, dict[str, Any], float]:
    """§2.1 散户拥挤分 · 返 (分|None, signals, 有效权重)"""
    signals: dict[str, Any] = {}
    # ① 人气排名(zero):top500 线性 100−rank/5 · 榜外 0 · 当日源整缺 → null
    rank = row.get("hot_rank")
    if not row.get("hot_rank_present"):
        signals["hot_rank"] = _sig(None, None, "zero", note="source_missing")
    elif rank is None or int(rank) > _HOT_RANK_TOP:
        signals["hot_rank"] = _sig(rank, 0.0, "zero")
    else:
        score = max(0.0, 100.0 - float(rank) * 100.0 / _HOT_RANK_TOP)
        signals["hot_rank"] = _sig(int(rank), score, "zero")
    # ② 融资情绪(非标的=null):余额 5d 增速 60d 分位
    rzye = row.get("margin_rzye") or []
    if not rzye:
        signals["margin_momo"] = _sig(None, None, "null", note="非两融标的")
    else:
        g = growth_series(rzye, _MARGIN_MOMO_LAG)
        pct, n = pctl_rank_latest(g)
        signals["margin_momo"] = _sig(
            g[0] if g else None,
            pct,
            "null",
            window_n=n,
            low_conf=(pct is not None and n < _PCTL_WINDOW) or None,
        )
    # ③ 小单接盘(null):(small+medium)_pct 5d 均值 60d 分位
    ms = rolling_mean_series(row.get("icf_smallmid") or [], 5)
    pct, n = pctl_rank_latest(ms)
    signals["small_inflow"] = _sig(
        ms[0] if ms else None,
        pct,
        "null",
        window_n=n,
        low_conf=(pct is not None and n < _PCTL_WINDOW) or None,
        note=dc_fill_note(row.get("icf_dc5")) or None,  # DEC-254 · 5 日窗里有东财补位行
    )
    # ④ 竞价撤单率(null · 批1 恒 null 留接口):>40% = 100 线性
    cancel = _f(row.get("cancel_rate"))
    if cancel is None:
        signals["auction_cancel"] = _sig(None, None, "null", note="batch1_reserved")
    else:
        signals["auction_cancel"] = _sig(
            round(cancel, 4), min(100.0, max(0.0, cancel / 0.40 * 100.0)), "null"
        )
    # ⑤ 换手分位(null)
    tv = row.get("turnover") or []
    pct, n = pctl_rank_latest(tv)
    signals["turnover_pct"] = _sig(
        tv[0] if tv else None,
        pct,
        "null",
        window_n=n,
        low_conf=(pct is not None and n < _PCTL_WINDOW) or None,
    )
    score_v, wcov = combine_persona(signals, RETAIL_WEIGHTS)
    return score_v, signals, wcov


def score_hotmoney(row: dict[str, Any]) -> tuple[int | None, dict[str, Any], float]:
    """§2.2 游资活跃分(BJ 冷启动:信号1 准上榜 proxy · 信号2 恒 null · §2.6)"""
    signals: dict[str, Any] = {}
    is_bj = bool(row.get("is_bj"))
    lhb_days = _i(row.get("lhb_days"))
    # ① 上榜频次(zero)
    if is_bj:
        n_events = _i(row.get("bj_events"))
        signals["lhb_freq"] = _sig(n_events, _freq_bucket(n_events), "zero", proxy="bj_pseudo_lhb")
    else:
        signals["lhb_freq"] = _sig(lhb_days, _freq_bucket(lhb_days), "zero")
    # ② 席位质量(明细缺→null · BJ 恒 null 重归一)
    if is_bj:
        signals["seat_quality"] = _sig(None, None, "null", note="bj_no_lhb")
    elif lhb_days == 0:
        signals["seat_quality"] = _sig(None, None, "null", note="no_lhb_event")
    elif not row.get("lhb_detail_present"):
        signals["seat_quality"] = _sig(None, None, "null", note="detail_missing")
    else:
        latest_rows = row.get("lhb_latest_inst_rows") or []
        # 🔴 2026-10-08:DEC-230 起 `lhb_inst.side` 由 iFinD 写 `buy` / `sell`,沿用 tushare 的 '0' ⇒ 买方席位恒空
        #    (同病 09-19 已在证据包 `_SQL_LHB_SEATS` 治过,这里漏了)⇒ 两种写法都认
        buy_ex = [
            str(r.get("exalter") or "") for r in latest_rows if str(r.get("side")) in ("buy", "0")
        ]
        tiers = match_seat_tiers(buy_ex, row.get("seat_dir") or [], row.get("hotmoney_seats") or [])
        signals["seat_quality"] = _sig(
            {"buy_seats": len(buy_ex), "tier_hits": sorted(set(tiers))},
            seat_quality_score(tiers),
            "null",
        )
    # ③ 方向(zero):最近上榜游资席位合计净买(无匹配席 → 榜单总净额 fallback)
    if lhb_days == 0:
        signals["direction"] = _sig(None, 0.0, "zero")
    else:
        latest_rows = row.get("lhb_latest_inst_rows") or []
        matched_net = 0.0
        matched = False
        for r in latest_rows:
            hits = match_seat_tiers(
                [str(r.get("exalter") or "")],
                row.get("seat_dir") or [],
                row.get("hotmoney_seats") or [],
            )
            if hits:
                matched = True
                matched_net += _f(r.get("net_buy")) or 0.0
        # 明细无匹配游资席 → lhb_list 总净额代理(仍是「最近上榜方向」语义)
        net = matched_net if matched else _f(row.get("lhb_latest_net"))
        if net is None:
            signals["direction"] = _sig(None, 0.0, "zero", note="net_unknown")
        elif net > 0:
            signals["direction"] = _sig(round(net, 2), 100.0, "zero")
        elif net < 0:
            signals["direction"] = _sig(round(net, 2), 20.0, "zero")
        else:
            signals["direction"] = _sig(0.0, 40.0, "zero")
    # ④ 封单行为(zero):60 交易日窗内涨停日 max(fd_amount/float_mv) 分档
    ratio = _f(row.get("seal_max_ratio"))
    if ratio is None:
        signals["seal_behavior"] = _sig(None, 0.0, "zero")
    else:
        score = 20.0
        for th, s in _SEAL_TIERS:
            if ratio >= th:
                score = s
                break
        signals["seal_behavior"] = _sig(round(ratio, 5), score if ratio > 0 else 0.0, "zero")
    score_v, wcov = combine_persona(signals, HOTMONEY_WEIGHTS)
    return score_v, signals, wcov


def score_inst(row: dict[str, Any]) -> tuple[int | None, dict[str, Any], float]:
    """§2.3 机构参与分"""
    signals: dict[str, Any] = {}
    # ① LHB 机构席位 30d 净买(zero):正 100 / 负 30 / 持平 50 / 无 0
    net = _f(row.get("inst_seat_net"))
    if net is None:
        signals["lhb_inst_seat"] = _sig(None, 0.0, "zero")
    elif net > 0:
        signals["lhb_inst_seat"] = _sig(round(net, 2), 100.0, "zero")
    elif net < 0:
        signals["lhb_inst_seat"] = _sig(round(net, 2), 30.0, "zero")
    else:
        signals["lhb_inst_seat"] = _sig(0.0, 50.0, "zero")
    # ② 大宗机构接盘(zero):溢价接=100 · 折价≤5%=80 · 仅深折价=0(不符资格 · 过桥减持嫌疑)
    blocks = [
        r for r in (row.get("block_rows") or []) if "机构专用" in str(r.get("buyer_dept") or "")
    ]
    if not blocks:
        signals["block_inst"] = _sig({"inst_blocks": 0}, 0.0, "zero")
    else:
        prems = [_f(r.get("premium_rate")) for r in blocks]
        prems_ok = [p for p in prems if p is not None]
        if any(p > 0 for p in prems_ok):
            score = 100.0
        # 🔴 2026-10-30:`premium_rate` 是小数(−0.08 = 折价 8% · MAP-DATA §3.2 同型陷阱)· 原写 −5.0 恒成立 ⇒「仅深折价 = 0 分」从没走到
        elif any(p >= BLOCK_INST_SHALLOW_DISCOUNT for p in prems_ok):
            score = 80.0
        else:
            score = 0.0
        signals["block_inst"] = _sig(
            {"inst_blocks": len(blocks), "premium_rates": [round(p, 2) for p in prems_ok[:5]]},
            score,
            "zero",
        )
    # ③ 调研热度(zero):90d 调研日数 0/1-2/3-5/>5 → 0/40/70/95
    n_survey = _i(row.get("survey_n"))
    signals["survey_heat"] = _sig(n_survey, _bucket_count(n_survey, _SURVEY_BUCKETS, 95.0), "zero")
    # ④ 股东结构(冻结→null):户数降+户均升=80 · 单向改善 50 · 双无 20
    holders = row.get("holders_2") or []
    stale = bool(row.get("holders_stale"))
    if len(holders) < 2 or stale:
        signals["holder_structure"] = _sig(
            None, None, "null", note="frozen_or_insufficient" if stale or holders else "no_data"
        )
    else:
        cnt_now, cnt_prev = (
            _f(holders[0].get("shareholders_count")),
            _f(holders[1].get("shareholders_count")),
        )
        avg_now, avg_prev = _f(holders[0].get("avg_holdings")), _f(holders[1].get("avg_holdings"))
        if None in (cnt_now, cnt_prev):
            signals["holder_structure"] = _sig(None, None, "null", note="count_missing")
        else:
            count_down = cnt_now < cnt_prev  # type: ignore[operator]
            avg_up = avg_now is not None and avg_prev is not None and avg_now > avg_prev
            score = 80.0 if (count_down and avg_up) else 50.0 if (count_down or avg_up) else 20.0
            signals["holder_structure"] = _sig(
                {"count_down": count_down, "avg_up": avg_up}, score, "null"
            )
    # ⑤ 研报覆盖(zero):90d 家数 0/1-3/4-8/>8 → 0/40/70/95
    n_org = _i(row.get("report_org_n"))
    signals["report_coverage"] = _sig(n_org, _bucket_count(n_org, _REPORT_BUCKETS, 95.0), "zero")
    score_v, wcov = combine_persona(signals, INST_WEIGHTS)
    return score_v, signals, wcov


def score_quant(row: dict[str, Any]) -> tuple[int | None, dict[str, Any], float]:
    """§2.4 量化控盘分(设计重点 · 四信号)"""
    signals: dict[str, Any] = {}
    lhb_days = _i(row.get("lhb_days"))
    # ① LHB 量化席位(明细缺→null):Σ(权重×规模占比)×300 · 无上榜=0(无目击)
    if lhb_days == 0:
        signals["lhb_quant_seat"] = _sig(0.0, 0.0, "null", note="no_lhb_event_zero")
    elif not row.get("lhb_detail_present"):
        signals["lhb_quant_seat"] = _sig(None, None, "null", note="detail_missing")
    else:
        presence = quant_seat_presence(
            row.get("lhb_inst_rows") or [],
            row.get("lhb_amounts") or {},
            row.get("quant_seats") or [],
        )
        signals["lhb_quant_seat"] = _sig(
            round(presence, 4), min(100.0, presence * _QUANT_PRESENCE_GAIN), "null"
        )
    # ② 高换手低波动:clamp((P_t − P_a − 10)×2, 0, 100)(量化 T0 持续换手不推价)
    p_t, n_t = pctl_rank_latest(row.get("turnover") or [])
    p_a, n_a = pctl_rank_latest(row.get("amp20_series") or [])
    if p_t is None or p_a is None:
        signals["turnover_vs_vol"] = _sig(None, None, "null", window_n=min(n_t, n_a))
    else:
        signals["turnover_vs_vol"] = _sig(
            {"p_turnover": p_t, "p_amplitude": p_a},
            min(100.0, max(0.0, (p_t - p_a - 10.0) * 2.0)),
            "null",
            low_conf=(min(n_t, n_a) < _PCTL_WINDOW) or None,
        )
    # ③ 小微盘因子暴露:circ_mv_yi 分档 + 微盘代理集 +10(cap 100)
    circ = _f(row.get("circ_mv_yi"))
    if circ is None:
        signals["microcap_expo"] = _sig(None, None, "null")
    else:
        score = 0.0
        for th, s in _MCAP_TIERS:
            if circ < th:
                score = s
                break
        if row.get("in_micro_proxy"):
            score = min(100.0, score + _MICRO_PROXY_BONUS)
        signals["microcap_expo"] = _sig(
            {"circ_mv_yi": round(circ, 2), "micro_proxy": bool(row.get("in_micro_proxy"))},
            score,
            "null",
        )
    # ④ 无方向高活跃:clamp(R_act×100 − R_lim×300, 0, 100)(高活跃极少触板=算法盘)
    tv = [v for v in (row.get("turnover") or []) if v is not None][:_PCTL_WINDOW]
    if len(tv) < _PCTL_MIN_N:
        signals["active_no_direction"] = _sig(None, None, "null", window_n=len(tv))
    else:
        r_act = sum(1 for v in tv if v > _ACT_TURNOVER_PCT) / len(tv)
        r_lim = min(1.0, _i(row.get("lim_days_n")) / len(tv))
        signals["active_no_direction"] = _sig(
            {"r_act": round(r_act, 4), "r_lim": round(r_lim, 4)},
            min(100.0, max(0.0, r_act * 100.0 - r_lim * 300.0)),
            "null",
            low_conf=(len(tv) < _PCTL_WINDOW) or None,
        )
    score_v, wcov = combine_persona(signals, QUANT_WEIGHTS)
    return score_v, signals, wcov


def score_nt(row: dict[str, Any]) -> tuple[int | None, dict[str, Any], float]:
    """§2.5 国家队相关分(ETF 信号=成交额分位降级版 · BATCH1-LOG ①)"""
    signals: dict[str, Any] = {}
    index_tag = row.get("index_tag")
    # ① 宽基成分(zero):config 缺表 → null(不伪造 0)
    #    ⚠️ 2026-08-11:config 已灌 1,850 条(DEC-176 §6.7)⇒ 本分支正常态下不再命中;
    #    它现在的职责是「YAML 被清空/月度刷新失败」的诚实降级,不是常态。
    if not row.get("membership_loaded"):
        signals["index_member"] = _sig(None, None, "null", note="membership_config_empty")
    elif index_tag in _INDEX_SCORE:
        signals["index_member"] = _sig(index_tag, _INDEX_SCORE[str(index_tag)], "zero")
    else:
        signals["index_member"] = _sig(None, 0.0, "zero")
    # ② ETF 资金热度 + **申赎方向**(DEC-177 · 原来只有方向盲的成交额分位)
    #    🔴 为什么必须带方向:2026 是 ETF 净减持年(DEC-176 §6.7 ②)⇒ **高分位可能正是在卖**。
    #    只给分位 = 把「在卖」读成「在护盘」。评分口径:
    #      · 净申购(flow>0)→ 分位原样(活跃 ∧ 在进 = 真的在托)
    #      · 净赎回(flow<0)→ **分位打对折**(活跃 ∧ 在出 = 派发,不该给满分)
    #      · 方向未知(flow=None · 份额窗不足)→ 退回原行为并 note 标明,不假装有方向
    etf_pct = _f(row.get("etf_amount_pctl"))
    etf_flow = _f(row.get("etf_share_flow_pct"))
    # W3-7(DEC-246)· 篮子被动买入(元)只作 etf_heat 的**读数细化**:不改分、不改权重(首版只印)
    basket_yuan = _f(row.get("basket_passive_5d_yuan"))
    if etf_pct is None:
        signals["etf_heat"] = _sig(None, None, "null", note="no_flagship_or_window")
    else:
        base = min(100.0, max(0.0, etf_pct))
        if etf_flow is None:
            signals["etf_heat"] = _sig(etf_pct, base, "null", note="direction_unknown")
        else:
            adj = base if etf_flow >= 0 else base * 0.5
            signals["etf_heat"] = _sig(
                {
                    "amount_pctl": etf_pct,
                    "share_flow_5d_pct": etf_flow,
                    "basket_passive_5d_yuan": basket_yuan,
                },
                adj,
                "null",
                note="net_subscribe" if etf_flow >= 0 else "net_redeem",
            )
    # ③ 汇金/证金/国资平台持股(冻结→null):top10 在列 → 100 · 有数据未在列 → 0
    sh = row.get("state_holder")
    if sh is None:
        signals["state_fund_holder"] = _sig(None, None, "null", note="no_top10_data_or_stale")
    else:
        signals["state_fund_holder"] = _sig(
            {"matched": row.get("state_holder_names") or []}, 100.0 if sh else 0.0, "null"
        )
    score_v, wcov = combine_persona(signals, NT_WEIGHTS)
    return score_v, signals, wcov


# ════════════════════ 主标签(§2.6 规则) ════════════════════


def _sig_val(signals: dict[str, Any] | None, subject: str, key: str) -> Any:
    """取 signals[subject].signals[key].value(缺任一层返 None · 不抛)"""
    d = ((signals or {}).get(subject) or {}).get("signals") or {}
    f = d.get(key) or {}
    return f.get("value") if f.get("present") else None


def _sig_score(signals: dict[str, Any] | None, subject: str, key: str) -> float:
    """取该信号已算好的分(缺 → 0.0)· 用于复用打分侧既有判据,不另造一套平行标准"""
    d = ((signals or {}).get(subject) or {}).get("signals") or {}
    try:
        return float((d.get(key) or {}).get("score") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def seat_presence(signals: dict[str, Any] | None) -> dict[str, str | None]:
    """席位「在场」+ 方向(事实层 · 不看合成分)· 返 {'hotmoney': '进|出|平|None', 'inst': ...}

    ⚠️ **在场是二元事实,不是分数高低**(2026-08-09 联网核行业口径后拍板):
    龙虎榜里席位分两类 —— 「机构专用」= 机构,「XX证券XX营业部」= 游资(自然人/超级散户账户)。
    「有没有游资在打这只票」是**席位性质的事实问题**,而合成分是**强度**问题,两码事。

    近似说明(如实):`buy_seats` 数的是**全部买方席位**(明细里机构专用席也计入),
    所以「游资在场」严格说是「上榜且有买方席位」。买方若全是机构专用,`inst` 侧的
    `lhb_inst_seat` 同时会有值,标签会把两边都体现出来,不会把机构误报成游资独有。

    方向取净买符号 —— 行业口径「龙虎榜的核心是净买卖差额的方向性指引」:
    游资读 `direction`(游资席位合计净买)· 机构读 `lhb_inst_seat`(机构席位净买)。
    """
    out: dict[str, str | None] = {"hotmoney": None, "inst": None}

    def _dir(v: Any) -> str:
        try:
            f = float(v)
        except (TypeError, ValueError):
            return "平"
        return "进" if f > 0 else ("出" if f < 0 else "平")

    lhb_days = _sig_val(signals, "hotmoney", "lhb_freq")
    seat_q = _sig_val(signals, "hotmoney", "seat_quality") or {}
    buy_seats = seat_q.get("buy_seats") if isinstance(seat_q, dict) else None
    if (
        lhb_days is not None
        and int(lhb_days or 0) >= _PRESENCE_MIN_LHB_DAYS
        and int(buy_seats or 0) >= _PRESENCE_MIN_BUY_SEATS
    ):
        out["hotmoney"] = _dir(_sig_val(signals, "hotmoney", "direction"))

    inst_net = _sig_val(signals, "inst", "lhb_inst_seat")
    blocks = _sig_val(signals, "inst", "block_inst") or {}
    n_blocks = int((blocks.get("inst_blocks") or 0) if isinstance(blocks, dict) else 0)
    if inst_net not in (None, 0):
        out["inst"] = _dir(inst_net)  # 机构席位净买有真值 → 方向按符号
    elif n_blocks >= 1 and _sig_score(signals, "inst", "block_inst") > 0:
        # 只有大宗证据:`inst_blocks` 数的是**买方为机构专用**的大宗笔数 ⇒ 语义上机构在接,
        # 方向记「进」。不拿一个假数字去过 `_dir`(那是编方向,不是读方向)。
        # ⚠️ 必须同时要求该信号**得分 >0**:打分侧早已把「仅深折价」判为 0 分并注明
        # 「不符资格 · 过桥减持嫌疑」—— 那种大宗买方虽挂机构专用,实为减持通道不是建仓。
        # 只数笔数会把过桥当成「机构在进」,等于另造一套比既有判据更松的标准。
        out["inst"] = "进"
    return out


def build_label(
    scores: dict[str, int | None],
    *,
    new_listing: bool = False,
    signals: dict[str, Any] | None = None,
) -> tuple[str, int]:
    """主标签:max≥60 主导 · 第二≥55 双主导「A+B」· 全<40 冷门 · coverage<3 低覆盖后缀

    - 新上市 <60d → 强制「数据未熟」(§2.6 冷启动 · 不加后缀)
    - 全主体 NULL → 「无数据(低覆盖)」

    ## ⚠️ 2026-08-09 拍板:(略)与「主导」分开说(用户门2 抽查触发)

    **病灶(全量真核)**:27 只被判「无主导」的票里,**20 只(74%)龙虎榜上明确有游资
    买方席位、其中 7 只还含一线席位**;「无主导·冷门」里也有 3 只如此。
   用户抽查时的原话是(略)—— 他只举了一只,实际是 20 只。

    **真因不是阈值定高了,是词汇缺了一档**:60/55/40 三阈值是 §2.6 钦定(不动),
    而 [40,60) 这段设计里**根本没定义**,实现层当初补了一个「无主导」——
    这个词把「真的没人在」和「游资在打但强度没到主导」压成了同一句话,
    而后者恰恰是最该被看见的(有人在打 = 筹码在动)。

    **另一半缺失:方向**。行业口径「龙虎榜的核心在于识别主导力量及**净买卖差额的
    方向性指引**」。实测 002212 天融信(净买 **−1.68 亿**)与 002517 恺英网络
    (净买 **+2.94 亿**)游资分分别是 58 / 57 —— **几乎一样**。因为「游资活跃分」量的是
    活跃度,席位质量能把方向补回来。分数这么设计没错,但**标签只报活跃度不报方向,
    等于把「游资在进货」和「游资在出货」端成同一张脸**,对决策是相反的信号。

    ⇒ 本批:① 有在场无主导 → 「X参与」不再叫「无主导」 ② 游资/机构在场时带方向后缀
    (进/出/平)。阈值、打分公式、(低覆盖) 后缀一律不动。
    """
    coverage_n = sum(1 for k in _PERSONA_ORDER if scores.get(k) is not None)
    if new_listing:
        return "数据未熟", coverage_n
    valid = [(k, int(scores[k])) for k in _PERSONA_ORDER if scores.get(k) is not None]  # type: ignore[arg-type]
    if not valid:
        return "无数据(低覆盖)", 0
    ranked = sorted(valid, key=lambda kv: (-kv[1], _PERSONA_ORDER.index(kv[0])))
    top_key, top_val = ranked[0]
    presence = seat_presence(signals)

    def _dir_suffix(*keys: str) -> str:
        dirs = [presence[k] for k in keys if presence.get(k)]
        if not dirs:
            return ""
        uniq = set(dirs)
        return f"·{'分歧' if len(uniq) > 1 else dirs[0]}"

    if top_val >= _LABEL_DOMINANT:
        label = _PERSONA_CN[top_key]
        keys = [top_key]
        if len(ranked) > 1 and ranked[1][1] >= _LABEL_SECOND:
            label = f"{label}+{_PERSONA_CN[ranked[1][0]]}"
            keys.append(ranked[1][0])
        label += _dir_suffix(*keys)
    elif present := [k for k in ("hotmoney", "inst") if presence.get(k)]:
        # 有席位事实但强度未到主导 —— 「参与」而不是「无主导」(本批治的就是这一档)
        label = "+".join(_PERSONA_CN[k] for k in present) + "参与" + _dir_suffix(*present)
    elif all(v < _LABEL_COLD for _, v in valid):
        label = "无主导·冷门"
    else:
        label = "无主导"
    if coverage_n < _LOW_COVERAGE_N:
        label += "(低覆盖)"
    return label, coverage_n


def score_code(row: dict[str, Any]) -> dict[str, Any]:
    """单票完整打分:五主体 → 主标签 → chip_persona_daily 库行(纯函数)"""
    r_score, r_sigs, r_w = score_retail(row)
    h_score, h_sigs, h_w = score_hotmoney(row)
    i_score, i_sigs, i_w = score_inst(row)
    q_score, q_sigs, q_w = score_quant(row)
    n_score, n_sigs, n_w = score_nt(row)
    scores: dict[str, int | None] = {
        "retail": r_score,
        "hotmoney": h_score,
        "inst": i_score,
        "quant": q_score,
        "nt": n_score,
    }
    signals = {
        "retail": {
            "score": r_score,
            "weight_covered": r_w,
            "low_conf": r_w < _MIN_VALID_WEIGHT,
            "signals": r_sigs,
        },
        "hotmoney": {
            "score": h_score,
            "weight_covered": h_w,
            "low_conf": h_w < _MIN_VALID_WEIGHT,
            "signals": h_sigs,
        },
        "inst": {
            "score": i_score,
            "weight_covered": i_w,
            "low_conf": i_w < _MIN_VALID_WEIGHT,
            "signals": i_sigs,
        },
        "quant": {
            "score": q_score,
            "weight_covered": q_w,
            "low_conf": q_w < _MIN_VALID_WEIGHT,
            "signals": q_sigs,
        },
        "nt": {
            "score": n_score,
            "weight_covered": n_w,
            "low_conf": n_w < _MIN_VALID_WEIGHT,
            "signals": n_sigs,
        },
        "meta": {
            "is_bj": bool(row.get("is_bj")),
            "new_listing": bool(row.get("new_listing")),
        },
    }
    # ⚠️ 必须在 signals 组装**之后**再判标签 —— 「在场/方向」是从 signals 里的席位事实读的,
    # 只给 scores 判不出来(2026-08-09 拍板:在场是事实层,分数是强度层)。
    label, coverage_n = build_label(
        scores, new_listing=bool(row.get("new_listing")), signals=signals
    )
    return {
        "code": str(row.get("code") or ""),
        **scores,
        "label": label,
        "coverage_n": coverage_n,
        "signals": signals,
    }


# ════════════════════ 宇宙(export 给证据包模块复用) ════════════════════


def merge_universe_codes(
    tiers: Sequence[Sequence[str]],
    target: int = UNIVERSE_TARGET,
    hard_cap: int = UNIVERSE_HARD_CAP,
) -> tuple[list[str], int]:
    """按优先级去重合并 + 截断(纯函数)

    - tiers 顺序 = 优先级:持仓 > armed executable > coverage_universe > 池内 active > 池内其他
    - 前 3 层 = 必含层(持仓/armed/coverage):可突破 target 直至 hard_cap
    - 后层填充至 target;hard_cap 绝对硬顶
    返 (codes, dropped_n)· 超截断由调用方 log(no silent caps)。
    """
    out: list[str] = []
    seen: set[str] = set()
    dropped = 0
    for idx, tier in enumerate(tiers):
        mandatory = idx < 3
        for code in tier:
            c = str(code or "").strip()
            if not c or c in seen:
                continue
            cap = hard_cap if mandatory else min(target, hard_cap)
            if len(out) >= cap:
                dropped += 1
                continue
            seen.add(c)
            out.append(c)
    return out, dropped


def _pool_activity_order(conn: psycopg.Connection[Any], codes: list[str]) -> list[str]:
    """池内按活跃度排序(design_D §221「池内按活跃度」的实现 · 批3 B3-3 · 2026-08-09)

    ## 为什么必须有这个函数

    此前池内顺序 = SQL 的 `ORDER BY code` 字典序,而池 225 只要截到 120 ⇒ **尾段按代码号
    整段砍掉**。真数 @2026-08-09:入宇宙 119 只里 深主板 58 / 创业 47 / **沪主板 8 /
    科创 6 / 北交 0**;被丢 106 只里 沪主板 48 / 科创 24 / 北交 2
    —— **沪市主板 56 只只有 8 只(14%)拿到证据包,科创 30 只只有 6 只,北交所全丢。**

    这与 `early_footprint._select_discovery_rows`(2026-07-05 大排查 P1 治本)是同一个 bug,
    那边的注释原文:「旧 `[:cap]` 继承 SQL `ORDER BY code` 字典序 → 688xxx 全漏 / 沪市只算到
    600800(**科创板结构性失明** · 违「载体不静默 · 买点与卖点同为机会」)」。**同一个病换了个文件。**

    ## 排序键(前三档是「今天真有事」的票,第四档保证尾段隔日见光)

    ① 今日建仓签名 = true(DEC-263 起 · 原「足迹 ≥ floor」)—— B3-2 刚打开的 F0 源,其命中票不进宇宙就没有渲染包
       (08-07 实测:F0 入围 60 只里缺包 8 只,全是这类)
    ② 有覆盖档案 —— F1 档案门唯一能过的那批,不给包等于白有档案
    ③ 已武装触发器 —— 候选池里挂着 armed_triggers 的
    ④ 其余按 `md5(code + 日期盐)` 轮转:**超 cap 的尾段隔日见光,无板块系统性饿死**
    """
    if not codes:
        return []
    salt = today_cn().isoformat()
    fp: set[str] = set()
    dossier: set[str] = set()  # DEC-218 6-C:档案家族退役 · 恒空(保留键位免改排序函数)
    armed: set[str] = set()
    for sql, sink in (
        (
            # DEC-263(2026-10-03):足迹分停写 ⇒ 改读博弈表建仓签名 true(同一档位语义「今天真有机构脚印」)
            "SELECT code FROM stock_game_state_daily WHERE code = ANY(%(c)s) "
            "AND trade_date = (SELECT MAX(trade_date) FROM stock_game_state_daily) "
            "AND accumulate_sig = 'true'",
            fp,
        ),
        (
            "SELECT code FROM candidate_pool WHERE code = ANY(%(c)s) AND removed_at IS NULL "
            "AND armed_triggers IS NOT NULL AND jsonb_array_length(armed_triggers) > 0",
            armed,
        ),
    ):
        try:
            with conn.execute(sql, {"c": codes}) as cur:
                sink.update(str(r["code"]) for r in cur.fetchall() if r["code"])
        except Exception as e:  # noqa: BLE001 · 某一路取数失败只降级该档,不让宇宙塌成空
            logger.warning(f"chip_persona · 活跃度取数降级 · {type(e).__name__}: {e!s:.100}")

    def _key(code: str) -> tuple[int, str]:
        rank = 0 if code in fp else 1 if code in dossier else 2 if code in armed else 3
        return (rank, hashlib.md5((code + salt).encode("utf-8")).hexdigest())  # noqa: S324

    return sorted(codes, key=_key)


def select_persona_universe(conn: psycopg.Connection[Any]) -> list[dict[str, Any]]:
    """打分宇宙:持仓 ∪ armed executable ∪ **active 主线 key_stocks** ∪ **市场主线成员(DEC-233)** ∪ 候选池(优先级截断 · 硬顶 UNIVERSE_HARD_CAP)

    export 给证据包模块复用(design_D §4 覆盖集同源)。conn 需 dict_row(db_session 默认)。
    返 [{code, name}](name 取 stocks 表 · 闸门 12 对偶:包头 code+name 不手写)。
    v6-C(2026-08-27 · AUDIT §6):第三源 coverage_universe → active_directions key_stocks
    (档案宇宙制退役 · 研判场深研面 = 新的「系统在看」集合;删表前必做否则切换日报错)。
    """

    def _codes(sql: str) -> list[str]:
        with conn.execute(sql) as cur:
            return [str(r["code"]) for r in cur.fetchall() if r["code"]]

    holdings = _codes("SELECT DISTINCT code FROM holdings WHERE closed_at IS NULL ORDER BY code")
    armed = _codes(
        "SELECT DISTINCT code FROM trigger_ledger "
        "WHERE status = 'armed' AND tier = 'executable' ORDER BY code"
    )
    coverage = _codes(
        "SELECT DISTINCT ks->>'code' AS code "
        "FROM active_directions, jsonb_array_elements(key_stocks) ks "
        "WHERE status = 'active' AND ks->>'code' IS NOT NULL ORDER BY code"
    )
    with conn.execute(
        "SELECT code FROM candidate_pool WHERE removed_at IS NULL ORDER BY code"
    ) as cur:
        pool_rows = cur.fetchall()
    # 🔴 **2026-08-30 拍板 #16 治本:删掉 active/dormant 二分。**
    #
    # 原实现先按 `tracking_tier` 把池切成两段、dormant 整段排在 active 之后,再各自排序。
    # 后果:池 258 只 vs 宇宙硬顶 200 ⇒ dormant 整段被压在 active 之后按剩余名额分配。
    # 🔴 实测(2026-08-30 · 隔离上游变量,holdings/armed/coverage 置空):
    #    改前入宇宙 dormant **36** 只 → 改后 **72** 只(截断数不变 58)。
    #    ⚠️ 我先写的是「94 只结构上永远进不来」,**那是没量就下的结论,已订正** ——
    #    真实形态是 dormant 拿的是 active 用剩的名额;生产里 holdings/armed/coverage
    #    还要占位,剩得更少,但**不是 0**。差别在**分配方式**不在「进不进得来」。
    # 而 `_pool_activity_order` 第 ④ 档(`md5(code+日期盐)` 轮转)存在的**全部理由**
    # 就是「超 cap 的尾段隔日见光,无板块系统性饿死」—— 二分把那条保证降级成
    # 「dormant 只在自己那一段里轮转」,而那一段能不能轮到取决于 active 的数量。
    # ⇒ 这道二分重新制造了 `_pool_activity_order` 本身被建出来治的那个病。
    # 现在整池交给它:四档活跃度 + 日期盐轮转,dormant 不再是一个单独的等外席。
    pool = _pool_activity_order(conn, [str(r["code"]) for r in pool_rows])
    # DEC-233(2026-09-19)· 第四层:市场主线成员 —— `market_mainline_daily` 最近一日 top 簇的 hit 码
    #   (当日真涨停 · 按簇排名序)。表未建(生产迁移 0254 未跑)⇒ 空层并留痕,**先探表再查**:直接查会让
    #   UndefinedTable 把整个建包事务打死(psycopg 事务内一错全错),而这一层缺了只是少看一批票。
    mainline: list[str] = []
    try:
        with conn.execute("SELECT to_regclass('public.market_mainline_daily') AS t") as cur:
            _has_mainline = bool((cur.fetchone() or {}).get("t"))
        if _has_mainline:
            mainline = _codes(
                "SELECT DISTINCT ON (h->>'code') h->>'code' AS code "
                "FROM market_mainline_daily m, jsonb_array_elements(m.hit_codes) h "
                "WHERE m.trade_date = (SELECT max(trade_date) FROM market_mainline_daily) "
                "ORDER BY h->>'code', m.rank"
            )
            # DEC-234 A3 · 簇内未涨停强候选也进第四层(它们从此有深页 / F0 行)· 先探列(0255 未跑时不打死建包事务)
            with conn.execute(
                "SELECT 1 AS ok FROM information_schema.columns WHERE table_name = 'market_mainline_daily' "
                "AND column_name = 'surge_codes'"
            ) as cur:
                _has_surge = cur.fetchone() is not None
            if _has_surge:
                _surge = _codes(
                    "SELECT DISTINCT e->>'code' AS code FROM market_mainline_daily m, jsonb_array_elements(m.surge_codes) e "
                    "WHERE m.trade_date = (SELECT max(trade_date) FROM market_mainline_daily) AND m.rank <= 12"
                )
                _seen = set(mainline)
                mainline = mainline + [c for c in _surge if c not in _seen]
            else:
                logger.warning(
                    "chip_persona · surge_codes 列未建(生产迁移 0255 未跑)· 强候选不进宇宙"
                )
        else:
            logger.warning(
                "chip_persona · market_mainline_daily 未建(生产迁移 0254 未跑)· 市场主线层为空"
            )
    except Exception as e:  # noqa: BLE001 · 这一层缺了只是少看一批票,不阻断宇宙
        logger.warning(f"chip_persona · 市场主线层读取失败 · {type(e).__name__}: {e!s:.120}")
    codes, dropped = merge_universe_codes([holdings, armed, coverage, mainline, pool])
    if dropped:
        logger.warning(
            f"chip_persona · 宇宙截断 {dropped} 只(target={UNIVERSE_TARGET} "
            f"hard_cap={UNIVERSE_HARD_CAP} · no silent caps · "
            f"优先级=持仓>armed>主线key_stocks>市场主线成员(DEC-233)>池[今日足迹>有档案>已武装>日期盐轮转])"
        )
    if not codes:
        return []
    with conn.execute(
        "SELECT code, name, list_date FROM stocks WHERE code = ANY(%(codes)s)",
        {"codes": codes},
    ) as cur:
        meta = {str(r["code"]): r for r in cur.fetchall()}
    return [
        {
            "code": c,
            "name": (meta.get(c) or {}).get("name"),
            "list_date": (meta.get(c) or {}).get("list_date"),
        }
        for c in codes
    ]


# ════════════════════ 宽基成分 config(批1 空表诚实降级) ════════════════════


def load_index_membership(path: Path | None = None) -> dict[str, Any]:
    """读 config/index_membership.yaml → {loaded, as_of, index_of{code→tag}}

    - 四表全空 → loaded=False(nt 成分信号 null · 不伪造 0 分)
    - 同码多表:sse50 > hs300 > csi500 > csi1000 取先者
    - 文件缺/坏 → loaded=False + warning(不抛 · 标签整体照算)
    """
    p = path or _MEMBERSHIP_PATH
    try:
        with open(p, encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
    except (OSError, yaml.YAMLError) as e:
        logger.warning(f"chip_persona · index_membership.yaml 读取失败({e})· nt 成分信号降级 null")
        return {"loaded": False, "as_of": None, "index_of": {}}
    index_of: dict[str, str] = {}
    for tag in ("sse50", "hs300", "csi500", "csi1000"):
        for code in raw.get(tag) or []:
            index_of.setdefault(str(code).strip(), tag)
    return {"loaded": bool(index_of), "as_of": raw.get("as_of"), "index_of": index_of}


def _membership_latest() -> dict[str, Any]:
    """宽基成分:`index_membership_monthly` 每个指数最新快照(每周一 tushare 刷新)· 表空 / 读失败退 yaml(2026-10-31 · 手灌文件没有东西刷新它)."""
    try:
        from src.db.pool import db_session
        from src.fetch.index_membership import read_latest_membership

        with db_session() as conn:
            m = read_latest_membership(conn)
        if m["loaded"]:
            return m
    except Exception as e:  # noqa: BLE001 · 新表未迁移 / 读失败 ⇒ 退 yaml,不让 nt 信号变 null
        logger.warning(f"chip_persona · 成分快照表读失败退 yaml · {type(e).__name__}: {e!s:.100}")
    return load_index_membership()


# ════════════════════ 纯 SQL 批量取数(全宇宙一次 ANY(...) · 禁逐票) ════════════════════

_SQL_HOT_RANK = """
SELECT split_part(ts_code, '.', 1) AS code, MIN(hot_rank) AS hot_rank
FROM hot_rank_daily
WHERE market = 'ths' AND data_type = '热股' AND trade_date = %(d)s
  AND split_part(ts_code, '.', 1) = ANY(%(codes)s)
GROUP BY 1
"""

_SQL_HOT_RANK_PRESENT = """
SELECT EXISTS(
    SELECT 1 FROM hot_rank_daily
    WHERE market = 'ths' AND data_type = '热股' AND trade_date = %(d)s
) AS present
"""

_SQL_MARGIN = """
SELECT code, rzye FROM (
    SELECT code, rzye, ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM margin_detail_daily
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
) t WHERE rn <= 66 ORDER BY code, rn
"""

#: DEC-254:含 iFinD 断供日的东财补位行(`v` = 来源 · 5 日窗里有 ⇒ 小单接盘信号带「含东财替代N日」)
_SQL_ICF = f"""
SELECT code, small_net_inflow_pct AS s, medium_net_inflow_pct AS m, source_vendor AS v FROM (
    SELECT code, small_net_inflow_pct, medium_net_inflow_pct, source_vendor,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM ifind_individual_capital_flow_daily
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND {FLOW_READ_VENDORS_SQL}
) t WHERE rn <= 66 ORDER BY code, rn
"""

_SQL_BASIC = """
SELECT code, trade_date, turnover_rate_f, circ_mv_yi FROM (
    SELECT code, trade_date, turnover_rate_f, circ_mv_yi,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM daily_basic_daily
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
) t WHERE rn <= 60 ORDER BY code, rn
"""

# 🔴 口径变更 2026-09-02(DEC-212 §1.6 / PLAN 3.3 · lane-L5 F-03)· **改读 `daily_quotes_qfq`**
#   这 85 根喂两个**跨日**量:振幅 `(high−low)/前一根 close` 与 BJ 准上榜 proxy 的单日涨幅。
#   不复权时除权日那一根的「前收」还在旧坐标系里 ⇒ 振幅与涨幅同时被撑出一个假尖峰,
#   而 amp20 是 20 日滚动均值 ⇒ 一次除权污染整整一个月的性格画像。
#   因子缺位的行复权价为 NULL ⇒ 下面 `_f(...) is not None` 的既有守卫如实跳过那一根(不补零)。
_SQL_QUOTES = """
SELECT code, trade_date, high, low, close FROM (
    SELECT code, trade_date, high, low, close,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM daily_quotes_qfq
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s
) t WHERE rn <= 85 ORDER BY code, rn
"""

#: 🔴 2026-11-23(台账 #1250 ①):两段都带 reason ⇒ `fetch_persona_bundle` 取完只留算数的榜(`lhb_pg.counted_lhb_rows`)——
#:    原式最近一日净额取 DESC 第一行(两榜同在时随机拿到单日或三日累计那一行)· 席位行两榜各数一遍
_SQL_LHB_LIST = """
SELECT code, trade_date, net_amount, l_amount, reason
FROM lhb_list
WHERE code = ANY(%(codes)s)
  AND trade_date > %(d)s::date - INTERVAL '30 days' AND trade_date <= %(d)s
ORDER BY code, trade_date DESC
"""

_SQL_LHB_INST = """
SELECT code, trade_date, exalter, side, buy, sell, net_buy, reason
FROM lhb_inst
WHERE code = ANY(%(codes)s)
  AND trade_date > %(d)s::date - INTERVAL '30 days' AND trade_date <= %(d)s
ORDER BY code, trade_date DESC
"""

_SQL_SEAT_TAGS = "SELECT pattern, tag, weight FROM seat_tags WHERE active"

_SQL_SEAT_DIR = """
SELECT s.seat_name, t.tier::text AS tier
FROM seats s LEFT JOIN traders t ON t.trader_id = s.primary_trader_id
"""

_SQL_LIMIT = """
SELECT code, trade_date, limit_status, fd_amount, float_mv
FROM limit_list_daily
WHERE code = ANY(%(codes)s)
  AND trade_date > %(d)s::date - INTERVAL '130 days' AND trade_date <= %(d)s
ORDER BY code, trade_date DESC
"""

_SQL_BLOCK = """
SELECT code, buyer_dept, premium_rate
FROM block_trade_history
WHERE code = ANY(%(codes)s)
  AND trade_date > %(d)s::date - INTERVAL '30 days' AND trade_date <= %(d)s
"""

_SQL_SURVEY = """
SELECT code, COUNT(DISTINCT d) AS n FROM (
    SELECT code, survey_date AS d FROM institution_survey
    WHERE code = ANY(%(codes)s)
      AND survey_date > %(d)s::date - INTERVAL '90 days' AND survey_date <= %(d)s
    UNION
    SELECT code, surv_date AS d FROM stk_surv_records
    WHERE code = ANY(%(codes)s)
      AND surv_date > %(d)s::date - INTERVAL '90 days' AND surv_date <= %(d)s
) u GROUP BY code
"""

#: 股东结构两档 = 当前快照 + **趋势基档**(A4 `#585` · 2026-09-17):基档 = 间隔 ≥30 天里离 60 天最近的一档。
#: 原取「最近 2 档」(rn ≤ 2),而表里同月可有 3 档 ⇒ 户数降 / 户均升常是几天的噪声。
#: 输出仍是 `holders_2` 的两行形状(当前在前、基档在后),`score_inst` 不用改。
_SQL_HOLDERS = f"""
WITH ht AS ({holders_trend_sql()})
SELECT code, snapshot_date, shareholders_count, avg_holdings FROM (
    SELECT code, cur_date AS snapshot_date, cur_count AS shareholders_count,
           cur_avg AS avg_holdings, 1 AS rn
    FROM ht
    UNION ALL
    SELECT code, base_date, base_count, base_avg, 2
    FROM ht
    WHERE base_date IS NOT NULL
) t ORDER BY code, rn
"""

_SQL_REPORTS = """
SELECT code, COUNT(DISTINCT org) AS n
FROM research_reports
WHERE code = ANY(%(codes)s)
  AND publish_date > %(d)s::date - INTERVAL '90 days' AND publish_date <= %(d)s
GROUP BY code
"""

# top10 流通 ∪ top10 全部(期报 text YYYYMMDD · 取每码最新一期在列持有人)
_SQL_STATE_HOLDERS = """
WITH u AS (
    SELECT code, end_date, holder_name FROM top10_floatholders_periodic
    WHERE code = ANY(%(codes)s) AND end_date <= %(d8)s
    UNION ALL
    SELECT code, end_date, holder_name FROM top10_holders_periodic
    WHERE code = ANY(%(codes)s) AND end_date <= %(d8)s
)
SELECT u.code, u.end_date, u.holder_name
FROM u JOIN (SELECT code, MAX(end_date) AS med FROM u GROUP BY code) m
  ON m.code = u.code AND u.end_date = m.med
"""

_SQL_MICRO_PROXY = """
SELECT code FROM micro_proxy_snapshot
WHERE snapshot_date = (
    SELECT MAX(snapshot_date) FROM micro_proxy_snapshot WHERE snapshot_date <= %(d)s
)
"""

_SQL_ETF_AMOUNTS = """
SELECT code, trade_date, amount_yuan, fd_share, close FROM (
    SELECT code, trade_date, amount_yuan, fd_share, close,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM etf_quote_daily
    WHERE trade_date <= %(d)s
) t WHERE rn <= 60 ORDER BY code, rn
"""

#: W3-7(DEC-246 · 2026-09-26)· 旗舰 ETF 最近一日申赎篮子 + 成分当日收盘(权重 = qty × 收盘 ÷ Σ)· 表未建 ⇒ 跳过
_SQL_BASKET = """
SELECT b.etf_code, b.con_code, b.qty, q.close
FROM etf_basket_daily b
LEFT JOIN daily_quotes q ON q.code = b.con_code AND q.trade_date = b.trade_date
WHERE b.trade_date = (SELECT max(trade_date) FROM etf_basket_daily WHERE trade_date <= %(d)s)
"""
#: `etf_quote_daily.fd_share` 单位 = 万份(`ifind_etf_fund` 模块头)⇒ Δ份额 × 收盘 再 ×1e4 才是元
_ETF_SHARE_UNIT = 1e4


def build_basket_passive(bundle: dict[str, Any]) -> dict[str, float]:
    """W3-7 · 每只成分股近 5 日被动买入(元)= Σ_ETF(Δ份额 × ETF 收盘)× 篮子权重(纯函数 · 读 bundle 的 etf / basket)."""
    from src.fetch.tushare_dimensions import basket_passive_flow

    basket = bundle.get("basket") or []
    if not basket:
        return {}
    con_close = {
        str(r.get("con_code")): float(r["close"]) for r in basket if r.get("close") is not None
    }
    flows = basket_passive_flow(bundle.get("etf") or {}, basket, con_close, window=ETF_FLOW_WINDOW)
    return {c: round(v["passive_yuan"] * _ETF_SHARE_UNIT, 2) for c, v in flows.items()}


#: 申赎方向的窗口(交易日)· 5 日 = 一周,足够滤掉单日噪声又不至于钝化
ETF_FLOW_WINDOW = 5


def etf_share_flow_pct(rows: list[dict[str, Any]], window: int = ETF_FLOW_WINDOW) -> float | None:
    """近 `window` 个交易日的份额净变化率(%)· 正=净申购 / 负=净赎回 · 数据不足返 None。

    🔴 **这是 DEC-177 补上的那一维**:此前 `nt` 信号② 只有「成交额 60d 分位」= **方向盲**
    —— 只知道旗舰 ETF 今天活跃,不知道是申购还是赎回。而 2026 是 ETF 净减持年
    (DEC-176 §6.7 ②:总规模 2025 年末 6.02 万亿 → 2026-02 5.43 万亿)
    ⇒ **高分位在 2026 可能正是在卖**,方向盲的分位会把"在卖"读成"在护盘"。

    ⚠️ 口径诚实:份额的申赎方是**全体持有人**,不等于「国家队」。
    卡面只许写「旗舰 ETF 近 5 日净申购/净赎回 X%」,禁写「国家队在买」(DEC-176 §6.7 纪律不变)。
    ⚠️ 当晚份额可能尚未发布(问财 19:50 取不到 ⇒ 次日 08:40 补)⇒ 只取**非空**行,不因此判缺。
    """
    vals = [_f(r.get("fd_share")) for r in rows]
    seq = [v for v in vals if v is not None]  # rows 已按 trade_date DESC
    if len(seq) < window + 1:
        return None
    latest, base = seq[0], seq[window]
    if not base:
        return None
    return round((latest / base - 1.0) * 100.0, 3)


def _group_lists(rows: list[dict[str, Any]], key: str = "code") -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        out.setdefault(str(r[key]), []).append(r)
    return out


# ⭐ ISSUE-0816R 半(2026-08-16)· 竞价撤单率 —— **数据一直在取,只是没人写也没人读**。
#   `auction_trigger` 每天从 iFinD 拉最多 8 只票的撤单率,用完即弃(只活在内存 cache);
#   `auction_snapshot_daily.cancel_rate` 这一列建表即有、真核 **132 行全 NULL**;
#   而本模块此前**硬编码 `cancel_rate: None`**,于是 0.15 权重的维恒 null(实测 0/226)。
#   ⇒ 上游改成落库、本处改成读它。**零额外配额**(那 8 只本来就在拉)。
#   ⚠️ 覆盖面天然小(每天 ~8 只 = armed 预案票),这是**刻意的**:
#   为一个 0.15 权重的信号去多拉两百只我们并不交易的票,与 iFinD 配额风险不成比例
#   (ISSUE-0813F 已烧穿两次)。少数票有值 好过 全体恒 null。
_SQL_CANCEL_RATE = """
SELECT code, cancel_rate
FROM auction_snapshot_daily
WHERE trade_date = %(d)s AND code = ANY(%(codes)s) AND cancel_rate IS NOT NULL
"""


def fetch_persona_bundle(
    conn: psycopg.Connection[Any], codes: list[str], target: date_type
) -> dict[str, Any]:
    """全宇宙批量取数(≈16 个批量 SQL · 禁逐票循环 · 全部窗口 ≤ target 支持回填)"""
    p = {"codes": codes, "d": target}

    def _rows(sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        with conn.execute(sql, params) as cur:
            return [dict(r) for r in cur.fetchall()]

    hot = {r["code"]: _i(r["hot_rank"]) for r in _rows(_SQL_HOT_RANK, p)}
    with conn.execute(_SQL_HOT_RANK_PRESENT, {"d": target}) as cur:
        row = cur.fetchone()
        hot_present = bool(row and row["present"])
    margin = {
        c: [_f(r["rzye"]) for r in rs] for c, rs in _group_lists(_rows(_SQL_MARGIN, p)).items()
    }
    icf: dict[str, list[float | None]] = {}
    icf_dc5: dict[str, int] = {}
    for c, rs in _group_lists(_rows(_SQL_ICF, p)).items():
        vals: list[float | None] = []
        for r in rs:
            s, m = _f(r["s"]), _f(r["m"])
            vals.append(None if s is None and m is None else (s or 0.0) + (m or 0.0))
        icf[c] = vals
        icf_dc5[c] = sum(1 for r in rs[:5] if r.get("v") in DC_READ_VENDORS)
    basic = _group_lists(_rows(_SQL_BASIC, p))
    quotes = _group_lists(_rows(_SQL_QUOTES, p))
    raw_lhb_list = _rows(_SQL_LHB_LIST, p)
    raw_lhb_inst = _rows(_SQL_LHB_INST, p)
    # 上榜日数是事实(哪天上过榜都算一次)· 金额 / 席位只认算数的榜(台账 #1250 ① · 判法单一出处 `lhb_pg.counted_lhb_rows`)
    lhb_days_all = {
        c: len({r["trade_date"] for r in rs}) for c, rs in _group_lists(raw_lhb_list).items()
    }
    if raw_lhb_list or raw_lhb_inst:
        _keys, _days = load_counted_lhb(conn, codes, target - timedelta(days=29), target)
        raw_lhb_list = counted_lhb_rows(raw_lhb_list, _days, as_of=target, keys=_keys)[0]
        raw_lhb_inst = counted_lhb_rows(raw_lhb_inst, _days, as_of=target, keys=_keys)[0]
    lhb_list = _group_lists(raw_lhb_list)
    lhb_inst = _group_lists(raw_lhb_inst)
    seat_tags = _rows(_SQL_SEAT_TAGS, {})
    quant_seats = [
        (normalize_seat_name(r["pattern"]), float(r["weight"] or 1.0))
        for r in seat_tags
        if r["tag"] == "quant"
    ]
    hotmoney_seats = [
        normalize_seat_name(r["pattern"]) for r in seat_tags if r["tag"] == "hot_money"
    ]
    seat_dir = [
        (normalize_seat_name(r["seat_name"]), str(r["tier"] or "known"))
        for r in _rows(_SQL_SEAT_DIR, {})
        if r["seat_name"]
    ]
    limit_rows = _group_lists(_rows(_SQL_LIMIT, p))
    block = _group_lists(_rows(_SQL_BLOCK, p))
    survey_n = {r["code"]: _i(r["n"]) for r in _rows(_SQL_SURVEY, p)}
    holders = _group_lists(_rows(_SQL_HOLDERS, p))
    reports_n = {r["code"]: _i(r["n"]) for r in _rows(_SQL_REPORTS, p)}
    state_rows = _group_lists(
        _rows(_SQL_STATE_HOLDERS, {"codes": codes, "d8": target.strftime("%Y%m%d")})
    )
    micro_proxy = {str(r["code"]) for r in _rows(_SQL_MICRO_PROXY, {"d": target})}
    etf_rows = _group_lists(_rows(_SQL_ETF_AMOUNTS, {"d": target}))
    # W3-7 · 篮子(表未建 / 读失败 ⇒ 空 · 不炸 bundle)
    try:
        with conn.execute("SELECT to_regclass('public.etf_basket_daily') AS t") as cur:
            _has_basket = bool((cur.fetchone() or {}).get("t"))
        basket_rows = _rows(_SQL_BASKET, {"d": target}) if _has_basket else []
    except Exception as e:  # noqa: BLE001
        logger.warning(f"chip_persona · 篮子读取失败(按无篮子)· {type(e).__name__}: {e!s:.80}")
        basket_rows = []
    cancel_rates = {str(r["code"]): _f(r["cancel_rate"]) for r in _rows(_SQL_CANCEL_RATE, p)}
    return {
        "cancel_rate": cancel_rates,
        "hot_rank": hot,
        "hot_rank_present": hot_present,
        "margin": margin,
        "icf": icf,
        "icf_dc5": icf_dc5,
        "basic": basic,
        "quotes": quotes,
        "lhb_list": lhb_list,
        "lhb_inst": lhb_inst,
        "lhb_days_all": lhb_days_all,
        "quant_seats": quant_seats,
        "hotmoney_seats": hotmoney_seats,
        "seat_dir": seat_dir,
        "limit": limit_rows,
        "block": block,
        "survey_n": survey_n,
        "holders": holders,
        "reports_n": reports_n,
        "state_holders": state_rows,
        "micro_proxy": micro_proxy,
        "etf": etf_rows,
        "basket": basket_rows,  # W3-7
        "membership": _membership_latest(),
    }


def build_etf_index_pctl(etf_rows: dict[str, list[dict[str, Any]]]) -> dict[str, float | None]:
    """4 旗舰 ETF 成交额序列 → 每指数当日成交额 60d 分位(hs300 = 510300+159919 按日求和)"""
    series: dict[str, list[tuple[Any, float]]] = {}
    for code, rs in etf_rows.items():
        series[code] = [
            (r["trade_date"], _f(r["amount_yuan"]) or 0.0)
            for r in rs
            if r.get("amount_yuan") is not None
        ]
    out: dict[str, float | None] = {}
    for tag, etf_codes in _INDEX_TO_ETF.items():
        if len(etf_codes) == 1:
            vals: list[float | None] = [v for _, v in series.get(etf_codes[0], [])]
        else:
            by_date: dict[Any, float] = {}
            for ec in etf_codes:
                for d, v in series.get(ec, []):
                    by_date[d] = by_date.get(d, 0.0) + v
            vals = [v for _, v in sorted(by_date.items(), key=lambda kv: kv[0], reverse=True)]
        pct, _n = pctl_rank_latest(vals)
        out[tag] = pct
    out["csi1000"] = None  # 无旗舰 ETF(config 注明)
    return out


def build_etf_index_flow(
    etf_rows: dict[str, list[dict[str, Any]]],
) -> dict[str, float | None]:
    """4 旗舰 ETF 份额序列 → 每指数近 5 日**净申赎率**(%)· DEC-177 补的方向维。

    多 ETF 的指数(hs300 = 510300+159919)按**份额求和**再算变化率
    —— 不是两只各自变化率取平均:两只规模差一个量级时,平均会让小的那只主导方向。
    """
    out: dict[str, float | None] = {}
    for tag, etf_codes in _INDEX_TO_ETF.items():
        if len(etf_codes) == 1:
            out[tag] = etf_share_flow_pct(etf_rows.get(etf_codes[0], []))
            continue
        by_date: dict[Any, float] = {}
        ok_dates: set[Any] = set()
        for ec in etf_codes:
            for r in etf_rows.get(ec, []):
                v = _f(r.get("fd_share"))
                if v is None:
                    continue
                by_date[r["trade_date"]] = by_date.get(r["trade_date"], 0.0) + v
                ok_dates.add(r["trade_date"])
        merged = [{"fd_share": by_date[d]} for d in sorted(ok_dates, reverse=True)]
        out[tag] = etf_share_flow_pct(merged)
    out["csi1000"] = None  # 无旗舰 ETF
    return out


def build_code_row(
    code: str,
    meta: dict[str, Any],
    bundle: dict[str, Any],
    etf_pctl: dict[str, float | None],
    target: date_type,
) -> dict[str, Any]:
    """预取 bundle → 单票打分输入行(纯函数 · 可用合成 bundle 单测)"""
    list_date = meta.get("list_date")
    new_listing = bool(list_date and (target - list_date).days < _NEW_LISTING_DAYS)
    is_bj = str(code)[:1] in ("8", "4", "9")

    basic_rows = bundle.get("basic", {}).get(code, [])
    turnover: list[float | None] = [_f(r["turnover_rate_f"]) for r in basic_rows]
    turnover_by_date = {r["trade_date"]: _f(r["turnover_rate_f"]) for r in basic_rows}
    circ = _f(basic_rows[0]["circ_mv_yi"]) if basic_rows else None
    window_dates = {r["trade_date"] for r in basic_rows}

    quote_rows = bundle.get("quotes", {}).get(code, [])
    amps: list[float | None] = []
    for i in range(max(0, len(quote_rows) - 1)):
        hi, lo = _f(quote_rows[i]["high"]), _f(quote_rows[i]["low"])
        prev_close = _f(quote_rows[i + 1]["close"])
        amps.append(
            (hi - lo) / prev_close
            if hi is not None and lo is not None and prev_close is not None and prev_close > 0
            else None
        )
    amp20_series = rolling_mean_series(amps, 20)[:_PCTL_WINDOW]

    # BJ 准上榜 proxy:30 自然日内 |单日涨幅|≥15% 且换手 ≥10%(§2.6 冷启动)
    bj_events = 0
    if is_bj:
        cutoff = target - timedelta(days=30)
        for i in range(max(0, len(quote_rows) - 1)):
            r = quote_rows[i]
            if r["trade_date"] < cutoff:
                break
            close, prev_close = _f(r["close"]), _f(quote_rows[i + 1]["close"])
            if close is None or prev_close is None or prev_close <= 0:
                continue
            pct = abs(close / prev_close - 1.0)
            tv = turnover_by_date.get(r["trade_date"])
            if pct >= _BJ_PROXY_PCT and tv is not None and tv >= _BJ_PROXY_TURNOVER:
                bj_events += 1

    lhb_rows = bundle.get("lhb_list", {}).get(code, [])
    # 上榜日数 = 上过榜的天数(含不算数的三日榜那天 · 事实);净额 / 席位只读算数的榜(取数时已滤 · 台账 #1250 ①)
    lhb_days = (bundle.get("lhb_days_all") or {}).get(
        code, len({r["trade_date"] for r in lhb_rows})
    )
    lhb_latest_net = _f(lhb_rows[0]["net_amount"]) if lhb_rows else None
    lhb_amounts = {r["trade_date"]: _f(r["l_amount"]) or 0.0 for r in lhb_rows}
    # 2026-10-08:同席同日买卖两榜各一行(金额相同)⇒ 去重后再求和(`lhb_pg.dedupe_seat_rows`)
    inst_rows = dedupe_seat_rows(bundle.get("lhb_inst", {}).get(code, []))
    latest_inst_date = max((r["trade_date"] for r in inst_rows), default=None)
    lhb_latest_inst_rows = [r for r in inst_rows if r["trade_date"] == latest_inst_date]
    inst_seat_rows = [r for r in inst_rows if "机构专用" in str(r.get("exalter") or "")]
    inst_seat_net = (
        sum(_f(r.get("net_buy")) or 0.0 for r in inst_seat_rows) if inst_seat_rows else None
    )

    # 封单 & 触板:限窗到该码近 60 交易日集合(daily_basic 真交易日 · 防日历漂移)
    lim_rows_all = bundle.get("limit", {}).get(code, [])
    lim_rows = (
        [r for r in lim_rows_all if r["trade_date"] in window_dates]
        if window_dates
        else lim_rows_all
    )
    seal_max_ratio: float | None = None
    for r in lim_rows:
        if str(r.get("limit_status")) != "U":
            continue
        fd, fmv = _f(r.get("fd_amount")), _f(r.get("float_mv"))
        if fd is None or fmv is None or fmv <= 0:
            continue
        ratio = fd / fmv
        seal_max_ratio = ratio if seal_max_ratio is None else max(seal_max_ratio, ratio)
    lim_days_n = len({r["trade_date"] for r in lim_rows})

    holders_rows = bundle.get("holders", {}).get(code, [])
    holders_stale = bool(
        holders_rows and (target - holders_rows[0]["snapshot_date"]).days > _HOLDER_STALE_DAYS
    )

    state_rows = bundle.get("state_holders", {}).get(code, [])
    state_holder: bool | None = None
    state_names: list[str] = []
    if state_rows:
        end_date_s = str(state_rows[0].get("end_date") or "")
        stale = True
        if len(end_date_s) == 8 and end_date_s.isdigit():
            ed = date_type(int(end_date_s[:4]), int(end_date_s[4:6]), int(end_date_s[6:8]))
            stale = (target - ed).days > _STATE_HOLDER_STALE_DAYS
        if not stale:
            state_names = sorted(
                {
                    str(r["holder_name"])
                    for r in state_rows
                    if any(pat in str(r.get("holder_name") or "") for pat in _STATE_FUND_PATTERNS)
                }
            )
            state_holder = bool(state_names)

    membership = bundle.get("membership") or {}
    index_tag = (membership.get("index_of") or {}).get(code)
    etf_amount_pctl = etf_pctl.get(str(index_tag)) if index_tag else None
    etf_flow = (bundle.get("etf_flow") or {}).get(str(index_tag)) if index_tag else None

    return {
        "code": code,
        "is_bj": is_bj,
        "new_listing": new_listing,
        "hot_rank": bundle.get("hot_rank", {}).get(code),
        "hot_rank_present": bool(bundle.get("hot_rank_present")),
        "margin_rzye": bundle.get("margin", {}).get(code, []),
        "icf_smallmid": bundle.get("icf", {}).get(code, []),
        "icf_dc5": bundle.get("icf_dc5", {}).get(code, 0),
        "turnover": turnover,
        # ISSUE-0816R:改读 `auction_snapshot_daily.cancel_rate`(上游 auction_trigger 已落库)
        # 取不到仍是 None —— 那是「今天没拉这只」的诚实空,不是故障。
        "cancel_rate": bundle.get("cancel_rate", {}).get(code),
        "lhb_days": lhb_days,
        "lhb_latest_net": lhb_latest_net,
        "lhb_detail_present": bool(inst_rows),
        "lhb_inst_rows": inst_rows,
        "lhb_latest_inst_rows": lhb_latest_inst_rows,
        "lhb_amounts": lhb_amounts,
        "seat_dir": bundle.get("seat_dir", []),
        "quant_seats": bundle.get("quant_seats", []),
        "hotmoney_seats": bundle.get("hotmoney_seats", []),
        "inst_seat_net": inst_seat_net,
        "block_rows": bundle.get("block", {}).get(code, []),
        "survey_n": bundle.get("survey_n", {}).get(code, 0),
        "holders_2": holders_rows,
        "holders_stale": holders_stale,
        "report_org_n": bundle.get("reports_n", {}).get(code, 0),
        "circ_mv_yi": circ,
        "in_micro_proxy": code in bundle.get("micro_proxy", set()),
        "amp20_series": amp20_series,
        "lim_days_n": lim_days_n,
        "seal_max_ratio": seal_max_ratio,
        "bj_events": bj_events,
        "membership_loaded": bool(membership.get("loaded")),
        "index_tag": index_tag,
        "etf_amount_pctl": etf_amount_pctl,
        "etf_share_flow_pct": etf_flow,
        # W3-7 · 该票近 5 日被动买入(元 · 旗舰 ETF Δ份额 × 篮子权重 · None = 不在任何旗舰篮子 / 篮子缺)
        "basket_passive_5d_yuan": (bundle.get("basket_flow") or {}).get(code),
        "state_holder": state_holder,
        "state_holder_names": state_names,
    }


# ════════════════════ 写库(bulk upsert · 同日幂等) ════════════════════

_UPSERT_SQL = """
INSERT INTO chip_persona_daily
    (trade_date, code, retail, hotmoney, inst, quant, nt, label, signals, coverage_n)
VALUES (%(trade_date)s, %(code)s, %(retail)s, %(hotmoney)s, %(inst)s, %(quant)s, %(nt)s,
        %(label)s, %(signals)s, %(coverage_n)s)
ON CONFLICT (trade_date, code) DO UPDATE SET
    retail = EXCLUDED.retail,
    hotmoney = EXCLUDED.hotmoney,
    inst = EXCLUDED.inst,
    quant = EXCLUDED.quant,
    nt = EXCLUDED.nt,
    label = EXCLUDED.label,
    signals = EXCLUDED.signals,
    coverage_n = EXCLUDED.coverage_n,
    created_at = NOW()
"""


def upsert_persona_rows(trade_date: date_type, rows: list[dict[str, Any]]) -> int:
    """bulk upsert chip_persona_daily · 空输入返 0 不开连接 · code 空 fail-fast"""
    if not rows:
        return 0
    written = 0
    with db_session() as conn:
        for r in rows:
            code = str(r.get("code") or "")
            if not code:
                raise ValueError("chip_persona upsert: code 必须非空")
            conn.execute(
                _UPSERT_SQL,
                {
                    "trade_date": trade_date,
                    "code": code,
                    "retail": r.get("retail"),
                    "hotmoney": r.get("hotmoney"),
                    "inst": r.get("inst"),
                    "quant": r.get("quant"),
                    "nt": r.get("nt"),
                    "label": str(r.get("label") or ""),
                    "signals": Jsonb(r.get("signals")) if r.get("signals") is not None else None,
                    "coverage_n": _i(r.get("coverage_n")),
                },
            )
            written += 1
    return written


# ════════════════════ 编排 ════════════════════


def run_chip_persona_score(target: date_type | None = None) -> dict[str, Any]:
    """主流程:宇宙 → 批量取数 → 五主体打分 → 主标签 → upsert · 返统计(date 参数化供回填)"""
    d = target or today_cn()
    with db_session() as conn:
        universe = select_persona_universe(conn)
        if not universe:
            logger.warning("chip_persona · 宇宙为空(持仓/armed/coverage/池全空)· 跳过打分")
            return {
                "trade_date": d.isoformat(),
                "universe_n": 0,
                "scored_n": 0,
                "label_dist": {},
                "low_coverage_n": 0,
            }
    return _score_universe(universe, d)


def _score_universe(universe: list[dict[str, Any]], d: date_type) -> dict[str, Any]:
    """给定宇宙 ⇒ 批量取数 → 五主体打分 → 主标签 → upsert · 返统计(20:03 主跑与 21:50 补算共用)."""
    codes = [str(u["code"]) for u in universe]
    with db_session() as conn:
        bundle = fetch_persona_bundle(conn, codes, d)
    etf_pctl = build_etf_index_pctl(bundle.get("etf", {}))
    # DEC-177 · 申赎方向随 bundle 走(build_code_row 从 bundle["etf_flow"] 取,签名不变)
    bundle["etf_flow"] = build_etf_index_flow(bundle.get("etf", {}))
    # W3-7 · 篮子被动买入按票摊(同样随 bundle 走 · 篮子缺 ⇒ {})
    try:
        bundle["basket_flow"] = build_basket_passive(bundle)
    except Exception as e:  # noqa: BLE001 · 读数细化失败不拖垮打分
        logger.warning(f"chip_persona · 篮子被动买入未算 · {type(e).__name__}: {e!s:.80}")
        bundle["basket_flow"] = {}
    out_rows: list[dict[str, Any]] = []
    for u in universe:
        row = build_code_row(str(u["code"]), u, bundle, etf_pctl, d)
        out_rows.append(score_code(row))
    written = upsert_persona_rows(d, out_rows)
    label_dist = dict(Counter(str(r["label"]) for r in out_rows).most_common(5))
    low_coverage_n = sum(1 for r in out_rows if _i(r.get("coverage_n")) < _LOW_COVERAGE_N)
    return {
        "trade_date": d.isoformat(),
        "universe_n": len(universe),
        "scored_n": written,
        "label_dist": label_dist,
        "low_coverage_n": low_coverage_n,
    }


#: 21:50 补算的宇宙上限(与主跑同一个硬顶 · 只算主跑没覆盖到的庭候选面)
SUPPLEMENT_HARD_CAP = UNIVERSE_HARD_CAP


def select_persona_supplement(
    conn: Any,
    d: date_type,
    *,
    data_date: date_type | None = None,
    extra_codes: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    """补算宇宙 = 当晚庭候选面(机械预裁 `court_prerank` 按名次 ∪ F0 `shortlist_daily`)∪ `extra_codes` 里 **数据日还没有标签** 的票.

    `d` = 庭日(`shortlist_daily.trade_date` 按它记)· `data_date` = 画像的数据日(默认 = `d` · 工作日两者相同)——
    预裁候选面按数据日记(`update_log.data_date`)、标签按数据日落。
    🔴 2026-10-09(盯 10-08 夜链):主跑 20:03 的宇宙(持仓 > 武装腿 > 方向重点票 > 主线成员 > 候选池 · 硬顶 320)在 F0(20:08)
    与预裁(21:10)之前就定了 ⇒ 10-08 庭候选面 307 只里 153 只无标签(预裁 175 只里 70 只)· 证据包重建扩到 521 包后
    筹码段 201 包降级(38.6% · 超 30% 质量闸)。同 DEC-275 D 博弈表宇宙扩面:读方的面比写方的宇宙大,补齐写方。
    🔴 2026-11-09(台账 #1149):周日庭日 11-08 ≠ 数据日 11-06 ⇒ 原「按庭日 d 取、按 d 落」两头都对不上(周日 shortlist 记 11-08、
    预裁记 11-06、证据包读 ≤ 11-06 的标签)⇒ 11-08 夜重建的包 36 / 61 只筹码画像降级(周锚轻会改的关键票 + 当晚 shortlist 新进的票)。
    ⇒ 庭日取 shortlist、数据日取预裁面与已有标签;重建证据包前另传 `extra_codes`(包的整个宇宙 · `night_chain_jobs._persona_before_rebuild`)。
    """
    from src.db.decision_observations import prerank_face_codes

    dd = data_date or d
    face = prerank_face_codes(conn, dd)
    days = sorted({d.isoformat(), dd.isoformat()})
    with conn.execute(
        "SELECT DISTINCT code FROM shortlist_daily WHERE trade_date = ANY(%(ds)s::date[])",
        {"ds": days},
    ) as cur:
        f0 = [str(r["code"]) for r in cur.fetchall() if r["code"]]
    with conn.execute(
        "SELECT code FROM chip_persona_daily WHERE trade_date = %(d)s::date", {"d": dd.isoformat()}
    ) as cur:
        have = {str(r["code"]) for r in cur.fetchall()}
    codes = []
    for c in [*face, *sorted(f0), *[str(x) for x in extra_codes or [] if x]]:
        if c not in have and c not in codes:
            codes.append(c)
    dropped = max(0, len(codes) - SUPPLEMENT_HARD_CAP)
    codes = codes[:SUPPLEMENT_HARD_CAP]
    if dropped:
        logger.warning(
            f"chip_persona 补算 · 宇宙截断 {dropped} 只(硬顶 {SUPPLEMENT_HARD_CAP} · 预裁名次优先)"
        )
    if not codes:
        return []
    with conn.execute(
        "SELECT code, name, list_date FROM stocks WHERE code = ANY(%(codes)s)", {"codes": codes}
    ) as cur:
        meta = {str(r["code"]): r for r in cur.fetchall()}
    return [
        {
            "code": c,
            "name": (meta.get(c) or {}).get("name"),
            "list_date": (meta.get(c) or {}).get("list_date"),
        }
        for c in codes
    ]


def run_chip_persona_supplement(
    target: date_type | None = None,
    *,
    data_date: date_type | None = None,
    extra_codes: Sequence[str] | None = None,
) -> dict[str, Any]:
    """庭候选面补算(只算主跑没覆盖到的 · 幂等:已有数据日标签的票不在宇宙里).

    `target` = 庭日(默认今天)· `data_date` = 画像数据日(默认 = 庭日 · 周日 / 休市段重建证据包前传上一交易日 · #1149)·
    `extra_codes` = 另要补的票(重建证据包前传包的整个宇宙)。标签按数据日落(`trade_date = data_date`)。"""
    d = target or today_cn()
    dd = data_date or d
    with db_session() as conn:
        universe = select_persona_supplement(conn, d, data_date=dd, extra_codes=extra_codes)
    if not universe:
        return {
            "trade_date": dd.isoformat(),
            "universe_n": 0,
            "scored_n": 0,
            "label_dist": {},
            "low_coverage_n": 0,
        }
    return _score_universe(universe, dd)


@scheduled_job(
    trigger="cron",
    operation="chip_persona_supplement",
    trading_day_only=True,
    hour=21,
    minute=50,
    day_of_week="mon-fri",
)
def job_chip_persona_supplement() -> dict[str, Any]:
    """每晚 21:50 庭候选面五主体标签补算(21:10 预裁 · 21:40 筹码复核之后 · 22:00 博弈表重算 / 研判场收工后证据包重建读)."""
    result = run_chip_persona_supplement(today_cn())
    logger.info(
        f"chip_persona_supplement · date={result['trade_date']} universe={result['universe_n']} "
        f"scored={result['scored_n']} low_coverage={result['low_coverage_n']}"
    )
    return result


def run_persona_backfill(days_back: int) -> dict[str, Any]:
    """逐交易日回填(首晚建史 · §2.6 冷启动:纯 PG 历史数据一次性建窗 · 无需等 60 天)

    交易日取 daily_basic_daily 真实 trade_date(升序建史 · 幂等可重跑)。
    """
    n = max(1, int(days_back))
    with (
        db_session() as conn,
        conn.execute(
            "SELECT DISTINCT trade_date FROM daily_basic_daily "
            "WHERE trade_date <= %(t)s ORDER BY trade_date DESC LIMIT %(n)s",
            {"t": today_cn(), "n": n},
        ) as cur,
    ):
        dates = sorted(r["trade_date"] for r in cur.fetchall())
    total = 0
    for dt in dates:
        result = run_chip_persona_score(dt)
        total += _i(result.get("scored_n"))
        logger.info(
            f"persona_backfill · {result['trade_date']} scored={result['scored_n']} "
            f"labels={result['label_dist']}"
        )
    return {
        "days": len(dates),
        "scored_total": total,
        "from": dates[0].isoformat() if dates else None,
        "to": dates[-1].isoformat() if dates else None,
    }


@scheduled_job(
    trigger="cron",
    operation="chip_persona_score",
    trading_day_only=True,
    hour=20,
    minute=3,
    day_of_week="mon-fri",
)
def job_chip_persona_score() -> dict[str, Any]:
    """每晚 20:03 五主体筹码性格打分(lhb 19:50 / etf_quote 19:45 之后 · 20:08 证据包读)

    design_D §5 钦定时刻 · <2min 预算 · 幂等可重跑 · 失败传播 scheduler 记 job_fail(L6)。
    """
    result = run_chip_persona_score(today_cn())
    logger.info(
        f"chip_persona_score · date={result['trade_date']} universe={result['universe_n']} "
        f"scored={result['scored_n']} low_coverage={result['low_coverage_n']} "
        f"labels={result['label_dist']}"
    )
    return result


__all__ = [
    "HOTMONEY_WEIGHTS",
    "INST_WEIGHTS",
    "NT_WEIGHTS",
    "QUANT_WEIGHTS",
    "RETAIL_WEIGHTS",
    "UNIVERSE_HARD_CAP",
    "UNIVERSE_TARGET",
    "build_code_row",
    "build_etf_index_pctl",
    "build_label",
    "combine_persona",
    "fetch_persona_bundle",
    "growth_series",
    "job_chip_persona_score",
    "load_index_membership",
    "match_seat_tiers",
    "merge_universe_codes",
    "normalize_seat_name",
    "pctl_rank_latest",
    "quant_seat_presence",
    "rolling_mean_series",
    "run_chip_persona_score",
    "run_persona_backfill",
    "score_code",
    "score_hotmoney",
    "score_inst",
    "score_nt",
    "score_quant",
    "score_retail",
    "seat_quality_score",
    "select_persona_universe",
    "upsert_persona_rows",
]
