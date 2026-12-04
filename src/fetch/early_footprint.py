"""DEC-109 Phase 1c · 吸筹/领先脚印 EOD 打分(纯 SQL 取数 + 纯 Python 打分 · 0 LLM · 红线安全)

北极星落地:给观察层(candidate_pool active)算"早期信号分"。🔴 DEC-263(2026-10-03):头号 consensus 源权重归零、池内打分停写 ——
观察层早期信号改读 `stock_game_state_daily.accumulate_sig`;本模块只剩池外发现通道(五维脚印)。
治 consensus_history 双断的 reader 半边(打分 job 即 reader)。漏斗2(Phase 3)在 active 方向内按分选股。

## 范式

missed_opportunity_watch(intel_jobs.py)纯 SQL 模板 + benchmark_jobs 独立模块范式。
- `_RAW_FETCH_SQL`:6 源**各 DISTINCT ON / 窗口取最新**(频率不齐:consensus 周/shareholders 季冻/
  block 日/quotes 日/pledge 周/insider 日)· LEFT JOIN 到 active 候选 · 一次取齐 raw 证据
- `score_*` 6 个**纯函数**(可单测·权重/阈值可调·实现层 80% 开放)→ {value, sub_score, present}
- `compute_composite`:**奖励多源印证**(缺源=0 贡献·加权求和·用户钦定)+ coverage_count + consensus_present
- 写 early_footprint_scores(db 层 bulk upsert·同日幂等)

## 红线/降级

- 红线 7:0 anthropic/openai · 纯 SQL + 纯算术
- L6:DB 错**传播**(job 内不裸吞·让 scheduler 记 job_fail)· 单源缺数据 = sub_score 0(诚实"无证据"非伪造)
- consensus 头号信号 writer 注册后需累积 ≥2 周快照才有 revision(L7 数据成熟·present=False 透明标)

## 频率不齐 / 冻结诚实(二次验证 2026-06-02 真库)

shareholders_history R5 冻结(max 2026-05-15·F-04)· top10_concentration_pct 仅 30 行非空(F-05·
集中度降级:户数撑主力·集中度有则加分无不惩罚)· ~~consensus 当前 0/87 覆盖~~
**已成熟(晚4 陈文清 2026-08-21:consensus_history 现 9,654 行 · 「0/87 数周成熟」是
2026-06 上线时点的旧数,勿再引用)**。

⚠️ DEC-109 Phase 1c 钦定(2026-06-02 ·用户拍板 daily 拍快照 + 全 87 active + 奖励多源印证)
⚠️ DEC-117 阶段D-⑤(2026-06-06)· ④ insider_buying 数据源扩展:高管(insider_trades_history)
   UNION 股东级(holder_trade)+ 回购实施(repurchase_announcements proc∈实施/完成)加分 · **权重不变 6 源**
详见 docs/decisions/DEC-109-*.md + DEC-117-*.md
"""

from __future__ import annotations

from datetime import date as date_type
from typing import Any

from src.core.const_probe import probe_gate
from src.core.logging import get_logger
from src.core.reading_calibers import holders_trend_sql, plausible_holder_count
from src.core.time_utils import today_cn
from src.db import early_footprint_scores as efp_db
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("rule_engine")

# ── 6 子信号权重(Σ=1.00)· 🔴 DEC-263 E2 ②(2026-10-03用户拍板):consensus 源权重 **归零** ──
#    本库检验(round3 §1.4 · 2026-03~09 · n=1,367):同券商同票 45 日内首家 EPS 上修 >2% 后 20 日中位 −1.27% vs 基准 −0.53%,
#    胜率 46% vs 48%;跟进上修更差(前 20 日已涨 +3.7%)⇒ 「首家上修领先 2~6 周」不成立,它是对已发生价格的追认。
#    键保留(signals 仍算 · consensus_present 仍透明印),权重 0;其余五维按原比例粗调成整数份额 Σ=1。
#    池内打分(run_scoring)同批停写 —— 观察层早期信号改读 `stock_game_state_daily.accumulate_sig`(机构脚印六条);
#    池外发现(run_discovery)照跑,只用五维脚印。
SIGNAL_KEYS: tuple[str, ...] = (
    "consensus_upward",  # ① 头号:分析师 EPS 上修起点
    "chip_concentration",  # ② 户数降+集中升(左侧吸筹)
    "block_discount",  # ③ 折价大宗承接
    "insider_buying",  # ④ 内部人(高管+股东)增持 + 回购实施(DEC-117 扩展)
    "volume_contraction",  # ⑤ 缩量
    "pledge_safety",  # ⑥ 质押稳/低(安全门)
)
WEIGHTS: dict[str, float] = {
    "consensus_upward": 0.0,  # DEC-263 · 归零(叙事成熟度读数 · 不是早期信号)
    "chip_concentration": 0.30,
    "block_discount": 0.25,
    "insider_buying": 0.25,
    "volume_contraction": 0.15,
    "pledge_safety": 0.05,
}
#: DEC-263(2026-10-03):池内全量打分停写之日 · 之后 `early_footprint_scores` 只剩 `source=footprint_discovery` 新行(表留读)
POOL_SCORING_RETIRED_ON = "2026-10-03"

# ── 阈值(钦定默认·实现层可调·测试守护不漂移)──
_CONSENSUS_STRONG = 0.05  # year_2026 共识 EPS 环比上修 ≥5% = 强上修起点
_CONSENSUS_MILD = 0.02
_CONSENSUS_FLAT_LOW = -0.005  # 持平带下沿(轻微噪声容忍)
_HOLDERS_STRONG_DROP = -0.05  # 户数环比降 ≥5% = 强筹码集中
_HOLDERS_MILD_DROP = -0.02
_HOLDERS_RISE = 0.02  # 户数环比升 >2% = 散户进场(脚印反向)
_VOL_STRONG_CONTRACT = 0.6  # 近 5d 均量 / 前 20d 均量 ≤0.6 = 强缩量
_VOL_MILD_CONTRACT = 0.8
_PLEDGE_SAFE = 10.0  # 总质押 <10% = 安全
_PLEDGE_MID = 30.0
_PLEDGE_HIGH = 50.0


def _f(v: Any) -> float | None:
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


# ════════════════════ 6 纯打分函数(可单测) ════════════════════


def score_consensus(eps_latest: float | None, eps_prior: float | None) -> dict[str, Any]:
    """① 头号:consensus **近年(当年 · 相对年列 eps_fy1 · W1a 补 3 前读 year_2026)** EPS 上修起点(需 ≥2 快照 · 当前 0 覆盖数周成熟)

    设计:只用当年(最近预测年="上修起点"最干净的近端信号)· 不混 2027/2028(跨年比较语义模糊)。
    局限(可调):2026 共识 NULL 但 2027 上修的标的(如新上市/年中财年)present=False → 登记 F-06 候选。
    """
    el, ep = _f(eps_latest), _f(eps_prior)
    if el is None or ep is None or ep == 0:
        return {"value": None, "sub_score": 0.0, "present": False}
    revision = (el - ep) / abs(ep)
    if revision >= _CONSENSUS_STRONG:
        sub = 1.0
    elif revision >= _CONSENSUS_MILD:
        sub = 0.6
    elif revision >= _CONSENSUS_FLAT_LOW:
        sub = 0.3
    else:
        sub = 0.0  # 下修 = 领先看空 · 不加分
    return {"value": round(revision, 4), "sub_score": sub, "present": True}


def score_chip(
    holders_latest: float | None,
    holders_prior: float | None,
    conc_latest: float | None,
    conc_prior: float | None,
) -> dict[str, Any]:
    """② 户数降(筹码集中)+ 集中度升 · 户数撑主力 · 集中度有则加分(F-05 几乎全 NULL)"""
    hl, hp = _f(holders_latest), _f(holders_prior)
    if hl is None or hp is None or hp <= 0:
        return {"value": None, "sub_score": 0.0, "present": False}
    # 2026-10-31 · 名册口径的户数(< 200)不是户数:任一端不合理 ⇒ 不算变化率(86,804 → 6 = −99.99% 是假信号)
    if not (plausible_holder_count(hl) and plausible_holder_count(hp)):
        return {"value": None, "sub_score": 0.0, "present": False}
    delta = (hl - hp) / hp  # 负 = 户数降 = 吸筹
    if delta <= _HOLDERS_STRONG_DROP:
        sub = 0.8
    elif delta <= _HOLDERS_MILD_DROP:
        sub = 0.5
    elif delta <= _HOLDERS_RISE:
        sub = 0.2
    else:
        sub = 0.0  # 户数明显增 = 散户进场
    # 集中度上升加分(有数据才加 · F-05 大面积 NULL)
    cl, cp = _f(conc_latest), _f(conc_prior)
    conc_delta = None
    if cl is not None and cp is not None:
        conc_delta = round(cl - cp, 4)
        if cl > cp:
            sub = min(1.0, sub + 0.2)
    return {
        "value": {"holders_delta_pct": round(delta * 100, 2), "conc_delta": conc_delta},
        "sub_score": round(sub, 4),
        "present": True,
    }


def score_block(discount_cnt: int, discount_amt: float | None, total_cnt: int) -> dict[str, Any]:
    """③ 折价大宗承接(premium_rate<0)· 60d 内 · 机构折价接货 = 吸筹脚印

    present 语义 = "本源有大宗数据可评"(跟 ⑤缩量/④增持 一致:present=有数据·sub_score=多看多)。
    有大宗但全溢价 → present=True + sub_score=0.1(看过=非缺位 · 但非折价承接)· coverage 含此源。
    """
    if total_cnt <= 0:
        return {"value": None, "sub_score": 0.0, "present": False}
    dc = _i(discount_cnt)
    if dc >= 3:
        sub = 1.0
    elif dc == 2:
        sub = 0.7
    elif dc == 1:
        sub = 0.5
    else:
        sub = 0.1  # 有大宗但全溢价(非折价承接)
    return {
        "value": {"discount_cnt": dc, "discount_amt": _f(discount_amt), "total_cnt": _i(total_cnt)},
        "sub_score": sub,
        "present": True,
    }


def score_volume(vol5: float | None, vol20: float | None) -> dict[str, Any]:
    """⑤ 缩量 · 近 5d 均量 / 前 20d(rn6-25)均量 · 抛压衰竭企稳 = 吸筹后期"""
    v5, v20 = _f(vol5), _f(vol20)
    if v5 is None or v20 is None or v20 <= 0:
        return {"value": None, "sub_score": 0.0, "present": False}
    ratio = v5 / v20
    if ratio <= _VOL_STRONG_CONTRACT:
        sub = 1.0
    elif ratio <= _VOL_MILD_CONTRACT:
        sub = 0.6
    elif ratio <= 1.0:
        sub = 0.3
    else:
        sub = 0.0  # 放量
    return {"value": round(ratio, 3), "sub_score": sub, "present": True}


def score_pledge(pledge_pct: float | None) -> dict[str, Any]:
    """⑥ 质押稳/低(安全门)· 无质押记录 = 无质押 = 安全(present=True · 信息确定)"""
    pp = _f(pledge_pct)
    if pp is None:
        # 无质押记录 = 大概率无质押 = 安全(信息确定·非缺位)· 给安全分
        return {"value": 0.0, "sub_score": 1.0, "present": True}
    if pp < _PLEDGE_SAFE:
        sub = 1.0
    elif pp < _PLEDGE_MID:
        sub = 0.6
    elif pp < _PLEDGE_HIGH:
        sub = 0.3
    else:
        sub = 0.0  # 高质押 = 暗雷风险
    return {"value": round(pp, 2), "sub_score": sub, "present": True}


def score_insider(
    buy_cnt: int, sell_cnt: int, buy_shares: float | None, buyback_cnt: int = 0
) -> dict[str, Any]:
    """④ 内部人/公司看多脚印 · 180d 净增持(高管 + 股东级合并)+ 回购实施加分

    ⚠️ DEC-117 钦定(2026-06-06)· 阶段D-⑤ 回购/增减持接 early_footprint
    数据源扩展:insider_trades_history(高管级)UNION holder_trade(股东级·更广)·
    回购(repurchase_announcements proc∈实施/完成)= 公司真金白银看多 → sub_score +0.3(封顶 1.0)。
    **权重不变**(仍 0.15 · 6 源结构不变)· 仅扩展 ④ 语义为"内部人 + 股东 + 公司层面看多"。
    详见 docs/decisions/DEC-117-northstar-tushare-data-connectivity-2026-06-05.md
    """
    bc, sc = _i(buy_cnt), _i(sell_cnt)
    bbc = _i(buyback_cnt)
    if bc == 0 and sc == 0 and bbc == 0:
        return {"value": None, "sub_score": 0.0, "present": False}
    net = bc - sc
    if bc == 0 and sc == 0:
        sub = 0.0  # 无个人增减持事件 · net 基础 0(仅靠回购加分 · 不误判"持平"0.3)
    elif net >= 2:
        sub = 1.0
    elif net == 1:
        sub = 0.7
    elif net == 0:
        sub = 0.3  # 有买有卖且相等 = 持平
    else:
        sub = 0.0  # 净减持 = 内部人/股东不看好
    # ⭐ DEC-117:回购实施/完成 = 公司层面真金白银看多 · 加分(封顶 1.0 · 即使净减持也部分抵消)
    if bbc >= 1:
        sub = min(1.0, sub + 0.3)
    return {
        "value": {"buy_cnt": bc, "sell_cnt": sc, "buy_shares": _f(buy_shares), "buyback_cnt": bbc},
        "sub_score": round(sub, 4),
        "present": True,
    }


def compute_composite(signals: dict[str, dict[str, Any]]) -> tuple[float, int, bool]:
    """综合分 = 奖励多源印证(缺源=0 贡献 · 加权求和 · Σ权重=1 → composite∈[0,1])

    返回 (composite_score, coverage_count, consensus_present)。
    """
    composite = 0.0
    coverage = 0
    for key in SIGNAL_KEYS:
        sig = signals.get(key) or {}
        sub = float(sig.get("sub_score") or 0.0)
        composite += WEIGHTS[key] * sub
        if sig.get("present"):
            coverage += 1
    consensus_present = bool((signals.get("consensus_upward") or {}).get("present"))
    return round(composite, 4), coverage, consensus_present


def score_candidate(raw: dict[str, Any]) -> dict[str, Any]:
    """单候选 raw 证据行 → 完整打分行(signals + composite + coverage)"""
    signals = {
        "consensus_upward": score_consensus(raw.get("eps_latest"), raw.get("eps_prior")),
        "chip_concentration": score_chip(
            raw.get("holders_latest"),
            raw.get("holders_prior"),
            raw.get("conc_latest"),
            raw.get("conc_prior"),
        ),
        "block_discount": score_block(
            _i(raw.get("discount_cnt")), raw.get("discount_amt"), _i(raw.get("total_block_cnt"))
        ),
        "insider_buying": score_insider(
            _i(raw.get("buy_cnt")),
            _i(raw.get("sell_cnt")),
            raw.get("buy_shares"),
            _i(raw.get("buyback_cnt")),
        ),
        "volume_contraction": score_volume(raw.get("vol5"), raw.get("vol20")),
        "pledge_safety": score_pledge(raw.get("pledge_pct")),
    }
    composite, coverage, consensus_present = compute_composite(signals)
    return {
        "code": str(raw.get("code") or ""),
        "composite_score": composite,
        "signals": signals,
        "coverage_count": coverage,
        "consensus_present": consensus_present,
    }


# ════════════════════ 纯 SQL 6 源取数(DISTINCT ON / 窗口取最新) ════════════════════

# ⚠️ DEC-158 C4(2026-07-04)· 打分宇宙 CTE 模板化:
# - 池内全量(DEC-122 REG-1 钦定职能=池内质量门 · 不变)
# - 池外触发式补算(发现通道 · 当日 LHB/大宗折溢价异常/股东户数环比降 → unnest codes)
_UNIVERSE_POOL_CTE = "SELECT code, name FROM candidate_pool WHERE removed_at IS NULL"
_UNIVERSE_CODES_CTE = (
    "SELECT c.code, s.name FROM unnest(%(codes)s::text[]) AS c(code) "
    "LEFT JOIN stocks s ON s.code = c.code"
)

_RAW_FETCH_SQL_TEMPLATE = """
WITH act AS (
    {universe_cte}
),
-- ① consensus:最近 2 周快照 → 当年(相对年列 eps_fy1 · W1a 补 3 · 原读写死年份的 year_2026)EPS revision(>0 = 上修起点)
--    前一档读同一个财年:基年相同读 eps_fy1;前一档基年早一年(跨了元旦)读它的 eps_fy2 —— 不拿两个财年互比
cons AS (
    SELECT code, snapshot_date, base_year, eps_fy1, eps_fy2,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY snapshot_date DESC) AS rn
    FROM consensus_history WHERE code IN (SELECT code FROM act)
),
consensus AS (
    SELECT l.code, l.eps_fy1 AS eps_latest,
           CASE WHEN p.base_year = l.base_year THEN p.eps_fy1
                WHEN p.base_year = l.base_year - 1 THEN p.eps_fy2 END AS eps_prior
    FROM cons l LEFT JOIN cons p ON p.code = l.code AND p.rn = 2
    WHERE l.rn = 1
),
-- ② shareholders:户数趋势 + 集中度(同一基档)· A4 `#585`(2026-09-17):基档 = 间隔 ≥30 天里离 60 天
--    最近的一档 —— 原「最近 2 季快照」假设快照是季频,而表里同月可有 3 档(相邻 ≤7 天 4,039 对),
--    rn=2 读到的常是几天前那档 ⇒ 打分量的是噪声(F-05 集中度稀照旧)
shareholders AS (
    SELECT ht.code,
           ht.cur_count AS holders_latest, ht.base_count AS holders_prior,
           ht.cur_conc AS conc_latest, ht.base_conc AS conc_prior
    FROM (__HOLDERS_TREND__) ht
    WHERE ht.code IN (SELECT code FROM act)
),
-- ③ block:60d 折价大宗(premium_rate<0)笔数/金额
block AS (
    SELECT code,
           COUNT(*) FILTER (WHERE premium_rate < 0) AS discount_cnt,
           COALESCE(SUM(deal_amount) FILTER (WHERE premium_rate < 0), 0) AS discount_amt,
           COUNT(*) AS total_block_cnt
    FROM block_trade_history
    WHERE code IN (SELECT code FROM act) AND trade_date >= CURRENT_DATE - INTERVAL '60 days'
    GROUP BY code
),
-- ⑤ volume:近 5d 均量 vs 前 20d(rn6-25)均量(70d 窗口一次扫)
vol_ranked AS (
    SELECT code, volume,
           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM daily_quotes
    WHERE code IN (SELECT code FROM act) AND trade_date >= CURRENT_DATE - INTERVAL '70 days'
),
vol AS (
    SELECT code,
           AVG(volume) FILTER (WHERE rn <= 5) AS vol5,
           AVG(volume) FILTER (WHERE rn BETWEEN 6 AND 25) AS vol20
    FROM vol_ranked GROUP BY code
),
-- ⑥ pledge:**当期**质押比例(ISSUE-46 治本 · 2026-08-16 换源)
--    原实现读 share_pledge_history 取 MAX —— 那是历史累计 ledger,答不出「现在还押着多少」。
--    实测 5 票 5/5 偏高、4/5 真值为 0(XXXXXX 持仓票伪值 43.44 个百分点)。正确源 = tushare
--    ⚠️ 本段刻意一个百分号字符都不写:psycopg 在 SQL 注释里照样解析占位符,裸百分号后面
--    跟任意字符都会被当成占位符抛 ProgrammingError。铁律 38③ 记着「第二次是在写这句警告时
--    又用了一个」—— 本轮连踩两次(先是「43.44 百分号)」,再是警告文里的「裸 百分号 」)。
--    pledge_stat(DEC-105 已拍板,此前只换在 MCP 层,本 SQL 没跟着改)。
--    ⚠️ 零质押的票不在该表里 ⇒ 下游 LEFT JOIN 后 NULL = 无当期质押(安全),不是数据缺失。
pledge AS (
    SELECT DISTINCT ON (code) code, pledge_ratio AS pledge_pct
    FROM pledge_stat_weekly
    WHERE code IN (SELECT code FROM act)
    ORDER BY code, end_date DESC
),
-- ④ insider:180d 净增持(高管 insider_trades_history + 股东 holder_trade 合并 · ⭐ DEC-117)
insider_events AS (
    SELECT code,
           CASE WHEN change_type = '增持' THEN 1 ELSE 0 END AS is_buy,
           CASE WHEN change_type = '减持' THEN 1 ELSE 0 END AS is_sell,
           -- 🔴 ISSUE-0817M(2026-08-17):`insider_trades_history` 的股数单位是**万股**,
           --    而下面 UNION 进来的 `holder_trade.change_vol` 是**股** ⇒ 差 1 万倍。
           --    两者被 SUM 进同一列 `buy_shares`,而**没有任何东西会报错**。
           --    实证:601009「江苏交通控股」按万股读 = 持股 15.0000 个百分点(整数),
           --    按股读只有 0.0015 个百分点;两表中位数 56 vs 563,900 —— 正好 1 万倍。
           --    ⚠️ 上一行刻意写「个百分点」不写百分号:本 SQL **是带参执行的**,
           --       psycopg 在**注释里也解析占位符**,裸百分号会直接抛 ProgrammingError
           --       (铁律 38③ · 这是同一个坑第三次,前两次也都是在写警告文时踩的)。
           --    ⚠️ 只归一化**这里**,不改存储:存的是供应商原始口径,改存储要回填 14.6 万行,
           --    且会让 upsert 失去幂等。单位声明见 0153 的列注释与 MCP description。
           CASE WHEN change_type = '增持'
                THEN COALESCE(change_shares, 0) * 10000 ELSE 0 END AS buy_sh
    FROM insider_trades_history
    WHERE code IN (SELECT code FROM act) AND announce_date >= CURRENT_DATE - INTERVAL '180 days'
      -- 2026-10-31 · 持有人名「机构专用」= 大宗成交的机构席位,不是股东 / 内部人(见 evidence_pack `_SQL_DISPOSAL` 注释)
      AND COALESCE(holder_name, '') !~ '^机构专用$|营业部$'
    UNION ALL
    SELECT code,
           CASE WHEN in_de = 'IN' THEN 1 ELSE 0 END AS is_buy,
           CASE WHEN in_de = 'DE' THEN 1 ELSE 0 END AS is_sell,
           CASE WHEN in_de = 'IN' THEN COALESCE(change_vol, 0) ELSE 0 END AS buy_sh
    FROM holder_trade
    WHERE code IN (SELECT code FROM act) AND ann_date >= CURRENT_DATE - INTERVAL '180 days'
      AND COALESCE(holder_name, '') !~ '^机构专用$|营业部$'
),
insider AS (
    SELECT code,
           SUM(is_buy) AS buy_cnt,
           SUM(is_sell) AS sell_cnt,
           SUM(buy_sh) AS buy_shares
    FROM insider_events GROUP BY code
),
-- 回购:180d proc∈实施/完成(真金白银落地)→ 并入 ④ insider 看多加分(⭐ DEC-117 · 不新增信号源)
repurchase AS (
    SELECT code, COUNT(*) AS buyback_cnt
    FROM repurchase_announcements
    WHERE code IN (SELECT code FROM act)
      AND ann_date >= CURRENT_DATE - INTERVAL '180 days'
      AND proc IN ('实施', '完成')
    GROUP BY code
)
SELECT a.code, a.name,
       c.eps_latest, c.eps_prior,
       s.holders_latest, s.holders_prior, s.conc_latest, s.conc_prior,
       b.discount_cnt, b.discount_amt, b.total_block_cnt,
       v.vol5, v.vol20,
       pl.pledge_pct,
       i.buy_cnt, i.sell_cnt, i.buy_shares,
       rp.buyback_cnt
FROM act a
LEFT JOIN consensus c ON c.code = a.code
LEFT JOIN shareholders s ON s.code = a.code
LEFT JOIN block b ON b.code = a.code
LEFT JOIN vol v ON v.code = a.code
LEFT JOIN pledge pl ON pl.code = a.code
LEFT JOIN insider i ON i.code = a.code
LEFT JOIN repurchase rp ON rp.code = a.code
"""

# 户数趋势构造器按占位替换(模板里还要 `.format` 宇宙 CTE,构造器输出不含花括号 · 截止日 = 当日)
_RAW_FETCH_SQL_TEMPLATE = _RAW_FETCH_SQL_TEMPLATE.replace(
    "__HOLDERS_TREND__",
    holders_trend_sql(date_param="d", codes_param=None).replace("%(d)s", "CURRENT_DATE"),
)
_RAW_FETCH_SQL = _RAW_FETCH_SQL_TEMPLATE.format(universe_cte=_UNIVERSE_POOL_CTE)
_RAW_FETCH_CODES_SQL = _RAW_FETCH_SQL_TEMPLATE.format(universe_cte=_UNIVERSE_CODES_CTE)


def fetch_raw_evidence() -> list[dict[str, Any]]:
    """6 源 raw 证据(active 候选 LEFT JOIN)· DB 错传播(job 内不裸吞 · L6 scheduler 记 fail)

    SQL 用 CURRENT_DATE 锚 60/70/180d lookback 窗口:真核 PG tz=Asia/Kuala_Lumpur(UTC+8)→
    CURRENT_DATE = 北京交易日 = today_cn()(2026-06-02 真测一致)· 跟 missed_opportunity_watch 同库范式。
    score_date(行键)由 Python today_cn() 显式传 · lookback 边界 ±1 天对窗口均值无实质影响。
    """
    with db_session() as conn, conn.execute(_RAW_FETCH_SQL) as cur:
        return [dict(r) for r in cur.fetchall()]


# ════════════════════ DEC-158 C4 · 池外触发式发现通道 ════════════════════

# ⚠️ DEC-158 C4 钦定(2026-07-04 ·用户拍板)· 治 96% 失明:打分宇宙=池内 220 只 ·
# 全市场 5216 只永远无脚印分。池外补算按当日事件触发(非全市场每日全算 · 控成本):
# ① 当日 LHB 上榜(lhb_list 最新交易日)② 大宗折溢价异常(3 天内溢价成交 或 深折价 ≤-8%)
# ③ 股东户数环比降 >5%(最新快照 35 天内新披露)。高分自动 watch_add 入池
# source='footprint_discovery'(五层对齐 0091)· dormant 分层(C2)接管后续跟踪。
# 阈值为启发值首跑校准(施工单 C8 同款纪律):
# 🔴 `premium_rate` 是**小数**(−0.12 = 折价 12% · 表内全史 −0.46 ~ +0.39)。2026-07-04 首版写成 −8.0
#    ⇒ 「深折价」一腿对着小数列比 −8.0,**上线起一行都没命中过**(2026-09-17 核:4 月以来每月真实 ≤ −8%
#    的成交 800 ~ 1,900 笔,命中 0 笔),大宗异常触发只剩「溢价 / 平价成交」一半 · 测试也把种子写成 −9.5 同错
_DISCOVERY_DEEP_DISCOUNT = -0.08  # 大宗深折价异常阈值(premium_rate ≤ −0.08 = 折价 ≥ 8%)
_DISCOVERY_HOLDERS_DROP = -0.05  # 股东户数环比降 >5%
_DISCOVERY_SCORING_CAP = 300  # 单日池外补算上限(预期 50-150 · 超限截断必 log · no silent caps)
_DISCOVERY_WATCH_ADD_MIN_SCORE = 0.35  # 自动入池 composite 阈值(池外 consensus 天然缺 · 中等档)
_DISCOVERY_WATCH_ADD_MIN_COVERAGE = 2  # 至少 2 源在场(防 pledge 兜底单源 0.05 假阳性)
_DISCOVERY_WATCH_ADD_DAILY_CAP = 10  # 单日自动入池上限(超限截断必 log)

_DISCOVERY_TRIGGERS_SQL = """
WITH pool AS (
    SELECT code FROM candidate_pool WHERE removed_at IS NULL
),
lhb_today AS (
    SELECT DISTINCT code, 'lhb'::text AS trig
    FROM lhb_list
    WHERE trade_date = (SELECT MAX(trade_date) FROM lhb_list)
),
block_anom AS (
    SELECT DISTINCT code, 'block_anomaly'::text AS trig
    FROM block_trade_history
    WHERE trade_date >= CURRENT_DATE - INTERVAL '3 days'
      AND (premium_rate >= 0 OR premium_rate <= %(deep_discount)s)
),
holders_drop AS (
    -- 户数趋势降超过 5 个百分点(A4 `#585`:基档 = 间隔 ≥30 天里离 60 天最近的一档,不是相邻两档单步差)
    SELECT ht.code, 'holders_drop'::text AS trig
    FROM (__HOLDERS_TREND__) ht
    WHERE ht.cur_date >= CURRENT_DATE - INTERVAL '35 days'
      AND ht.base_count IS NOT NULL AND ht.base_count > 0
      AND (ht.cur_count - ht.base_count)::numeric / ht.base_count <= %(holders_drop)s
),
merged AS (
    SELECT code, trig FROM lhb_today
    UNION ALL SELECT code, trig FROM block_anom
    UNION ALL SELECT code, trig FROM holders_drop
)
SELECT m.code, array_agg(DISTINCT m.trig) AS trigs
FROM merged m
WHERE m.code NOT IN (SELECT code FROM pool)
GROUP BY m.code
ORDER BY m.code
"""


_DISCOVERY_TRIGGERS_SQL = _DISCOVERY_TRIGGERS_SQL.replace(
    "__HOLDERS_TREND__",
    holders_trend_sql(date_param="d", codes_param=None).replace("%(d)s", "CURRENT_DATE"),
)


def fetch_discovery_trigger_codes() -> list[dict[str, Any]]:
    """池外触发扫描:三事件源 UNION → 排除在池 code → {code, trigs} 列表 · DB 错传播(L6)."""
    with (
        db_session() as conn,
        conn.execute(
            _DISCOVERY_TRIGGERS_SQL,
            {
                "deep_discount": _DISCOVERY_DEEP_DISCOUNT,
                "holders_drop": _DISCOVERY_HOLDERS_DROP,
            },
        ) as cur,
    ):
        return [dict(r) for r in cur.fetchall()]


def _is_st_name(name: Any) -> bool:
    """ST/*ST/退市标的判定(2026-07-05 统一修改批 · 自动入池过滤用 · 打分不受限)."""
    n = str(name or "").strip()
    return n.startswith(("ST", "*ST", "退市")) or n.startswith("退")


def _select_discovery_rows(
    trig_rows: list[dict[str, Any]], cap: int, salt: str
) -> list[dict[str, Any]]:
    """cap 截断按信号优先 + 日期盐轮转 · 非字典序(2026-07-05 大排查 P1 治本).

    07-04 首跑实证:触发 360 > cap 300 · 旧 [:cap] 继承 SQL ORDER BY code 字典序 →
    688xxx 全漏 / 沪市只算到 600800(科创板结构性失明 · 违「载体不静默 · 买点与卖点同为机会」)。
    排序:① 多源共振优先(len(trigs) DESC)② 同级按 md5(code+日期盐)轮转 →
    超 cap 的尾段隔日见光 · 无板块系统性饿死;超 cap 仍由调用方如实 log(no silent caps)。
    """
    import hashlib

    def _key(r: dict[str, Any]) -> tuple[int, str]:
        code = str(r.get("code") or "")
        return (
            -len(r.get("trigs") or []),
            hashlib.md5((code + salt).encode("utf-8")).hexdigest(),
        )

    return sorted(trig_rows, key=_key)[:cap]


def run_discovery(today: date_type | None = None) -> dict[str, Any]:
    """DEC-158 C4 · 池外发现主流程:触发扫描 → 6 源补算 → 高分自动 watch_add · 返统计.

    与 run_scoring(池内全量 · DEC-122 REG-1 职能不变)互补 · 同一 job 顺序执行。
    """
    score_date = today or today_cn()
    trig_rows = fetch_discovery_trigger_codes()
    dropped_scoring = 0
    if len(trig_rows) > _DISCOVERY_SCORING_CAP:
        dropped_scoring = len(trig_rows) - _DISCOVERY_SCORING_CAP
        logger.warning(
            f"footprint_discovery · 触发 code {len(trig_rows)} 超单日补算上限 "
            f"{_DISCOVERY_SCORING_CAP} · 截断 {dropped_scoring}(no silent caps · "
            f"多源共振优先+日期盐轮转 · 尾段隔日见光)"
        )
        trig_rows = _select_discovery_rows(
            trig_rows, _DISCOVERY_SCORING_CAP, score_date.isoformat()
        )
    if not trig_rows:
        return {
            "score_date": score_date.isoformat(),
            "discovered": 0,
            "scored": 0,
            "watch_added": [],
            "dropped_scoring": 0,
            "dropped_watch_add": 0,
        }
    codes = [str(r["code"]) for r in trig_rows]
    trig_map = {str(r["code"]): list(r.get("trigs") or []) for r in trig_rows}
    with db_session() as conn, conn.execute(_RAW_FETCH_CODES_SQL, {"codes": codes}) as cur:
        raw_rows = [dict(r) for r in cur.fetchall()]
    names = {str(r.get("code") or ""): r.get("name") for r in raw_rows}
    score_rows: list[dict[str, Any]] = []
    for raw in raw_rows:
        scored = score_candidate(raw)
        if not scored["code"]:
            continue
        scored["score_date"] = score_date
        scored["source"] = "footprint_discovery"
        score_rows.append(scored)
    written = efp_db.upsert_scores(score_rows)

    # 高分自动入池(watch_add 语义 · dormant 分层 C2 接管后续跟踪)
    from src.db import candidate_pool as cp_db

    # 2026-07-05 统一修改批(用户拍板):ST/*ST/退市标的不自动入池(LHB 触发源天然富集
    # ST 妖票 · 07-04 首跑 10 只入池含 2 只 ST)· 打分保留 + 人工 watch_add 不受限
    st_skipped = [
        r["code"]
        for r in score_rows
        if _is_st_name(names.get(r["code"]))
        and r["composite_score"] >= _DISCOVERY_WATCH_ADD_MIN_SCORE
        and r["coverage_count"] >= _DISCOVERY_WATCH_ADD_MIN_COVERAGE
    ]
    if st_skipped:
        logger.info(
            f"footprint_discovery · ST/退市 {len(st_skipped)} 只达标不自动入池"
            f"(打分保留 · 人工不受限):{st_skipped}"
        )
    for r in score_rows:  # ISSUE-0817C 轨2:入池分数线逐候选(hit = 达线)
        probe_gate(
            "early_footprint.DISCOVERY_WATCH_ADD_MIN_SCORE",
            value=float(r["composite_score"]),
            threshold=_DISCOVERY_WATCH_ADD_MIN_SCORE,
            hit=r["composite_score"] >= _DISCOVERY_WATCH_ADD_MIN_SCORE,
        )
    eligible = sorted(
        (
            r
            for r in score_rows
            if r["composite_score"] >= _DISCOVERY_WATCH_ADD_MIN_SCORE
            and r["coverage_count"] >= _DISCOVERY_WATCH_ADD_MIN_COVERAGE
            and not _is_st_name(names.get(r["code"]))
        ),
        key=lambda r: r["composite_score"],
        reverse=True,
    )
    dropped_watch_add = max(0, len(eligible) - _DISCOVERY_WATCH_ADD_DAILY_CAP)
    if dropped_watch_add:
        logger.warning(
            f"footprint_discovery · 达标 {len(eligible)} 超单日入池上限 "
            f"{_DISCOVERY_WATCH_ADD_DAILY_CAP} · 截断 {dropped_watch_add}(no silent caps)"
        )
    watch_added: list[str] = []
    for r in eligible[:_DISCOVERY_WATCH_ADD_DAILY_CAP]:
        code = r["code"]
        cp_db.add(
            code=code,
            source="footprint_discovery",
            name=names.get(code),
            notes=(
                f"脚印发现 {score_date.isoformat()} · composite={r['composite_score']} "
                f"coverage={r['coverage_count']} · 触发={','.join(trig_map.get(code, []))}"
            ),
        )
        watch_added.append(code)
    return {
        "score_date": score_date.isoformat(),
        "discovered": len(trig_rows),
        "scored": written,
        "watch_added": watch_added,
        "dropped_scoring": dropped_scoring,
        "dropped_watch_add": dropped_watch_add,
    }


def run_scoring(today: date_type | None = None) -> dict[str, Any]:
    """打分主流程:取 raw → 逐候选打分 → bulk upsert early_footprint_scores · 返统计"""
    score_date = today or today_cn()
    raw_rows = fetch_raw_evidence()
    score_rows: list[dict[str, Any]] = []
    for raw in raw_rows:
        scored = score_candidate(raw)
        if not scored["code"]:
            continue
        scored["score_date"] = score_date
        scored["source"] = "early_footprint_scoring"
        score_rows.append(scored)
    written = efp_db.upsert_scores(score_rows)
    consensus_mature = sum(1 for r in score_rows if r["consensus_present"])
    avg_coverage = (
        round(sum(r["coverage_count"] for r in score_rows) / len(score_rows), 2)
        if score_rows
        else 0.0
    )
    return {
        "score_date": score_date.isoformat(),
        "candidates": len(raw_rows),
        "scored": written,
        "consensus_mature": consensus_mature,
        "avg_coverage": avg_coverage,
    }


@scheduled_job(
    trigger="cron",
    operation="early_footprint_scoring",
    trading_day_only=True,
    # ⚠️ DEC-171 批1⑤(2026-08-01)· 22:00→19:55 前移(preflight_I §3.2:v4 消费者=20:08
    # 证据包 §1.7(研判场 00:01 / 庭读 · 原 20:30 研究会 F0);打分 6 源最晚输入=consensus 18:00 快照 · 无 lhb/chip
    # 依赖;发现路径当日 LHB 触发在 19:40 晚间轮尾部 · 偶发半灌次日自愈)
    hour=19,
    minute=55,
    day_of_week="mon-fri",
)
def job_early_footprint_scoring() -> dict[str, object]:
    """EOD 19:55 · 🔴 DEC-263(2026-10-03)起只跑**池外发现**;池内全量打分停写(表留读 · 读方改读建仓签名)

    DEC-109 Phase 1c 的「头号 = consensus 上修起点」已由 DEC-263 取代(本库检验不成立 · 见 WEIGHTS 上方);
    观察层早期信号 = `stock_game_state_daily.accumulate_sig`(机构席位净买 ∧ 户数降 ∧ 横盘缩量 ∧ 筹码收敛 ∧ 调研升 ∧ 大宗机构接盘)。
    DEC-158 C4 · 池外触发式发现照跑(LHB / 大宗异常 / 户数骤降 → 五维脚印补算 + 高分自动入池 · source=footprint_discovery)。
    `run_scoring` 保留为 ad-hoc 函数(不再被 job 调用)。
    """
    result: dict[str, Any] = {
        "score_date": today_cn().isoformat(),
        "pool_scoring": f"retired {POOL_SCORING_RETIRED_ON} (DEC-263 · 读 accumulate_sig)",
    }
    discovery = run_discovery(today_cn())
    logger.info(
        f"footprint_discovery · discovered={discovery['discovered']} "
        f"scored={discovery['scored']} watch_added={discovery['watch_added']}"
    )
    result["discovery"] = discovery
    return result


__all__ = [
    "POOL_SCORING_RETIRED_ON",
    "SIGNAL_KEYS",
    "WEIGHTS",
    "compute_composite",
    "fetch_discovery_trigger_codes",
    "fetch_raw_evidence",
    "job_early_footprint_scoring",
    "run_discovery",
    "run_scoring",
    "score_block",
    "score_candidate",
    "score_chip",
    "score_consensus",
    "score_insider",
    "score_pledge",
    "score_volume",
]
