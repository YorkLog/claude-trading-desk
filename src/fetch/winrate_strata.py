"""DEC-109 Phase 5 · 学习闭环证伪仪器 · EOD 分层胜率 + 仓位校准(纯 SQL/numpy · 0 LLM · 铁律30)

北极星证伪:检验「吃透产业链发现早期机会」edge 真假 —— 算早期 vs 主流 / 龙头早期 vs 跟随
胜率差,**若早期不显著更高 = edge 证伪**(如实报 · 不掩盖 · 红队精神)。

## 范式

tn_returns_backfill(decisions.t_alpha 源)+ early_footprint(纯函数 + bulk upsert)范式。
- `_FETCH_SQL`:决策 + 8 分层标签(entry_stage/link_role/position_role/confidence/action
  + DEC-111 U3:direction_key/candidate_source/task_id)一次取齐(`position_role` = 冻结的历史列 ·
  写口入参 DEC-340 已删 · 新行为空 ⇒ 这一维只有历史行落层)
  🔴 **DEC-232(2026-09-18 · ISSUE-0823W)**:读的是视图 `decision_observations` 不是原表 —— 分母是「观察」
  (同账户 × 票 × 沪日 × 方向 × 系统/人工只算一次 · 末版代表),庭一晚改三版 / 多任务各记一条不再被数 2~4 次;
  `rows_n` / `task_ids` 随行交出。切换日起 sample_n / matured_n 比旧快照小是口径变了,不是样本丢了。
- `compute_strata`:**纯函数**(可单测)· 每 (dim, value, tn) 算 sample_n/matured_n/win_rate/avg_alpha
- `compute_similar_win_rates`:**纯函数 · point-in-time**(每决策取【其之前】同层历史胜率 · 防 look-ahead)
- 写 decision_winrate_strata(db bulk upsert 幂等)+ 回填 decisions.similar_win_rate(闭环权威)

## 数据源裁定(二次验证 2026-06-02)

权威 = `decisions.t{N}_alpha`(对沪深300 超额)· **不用 recommendation_outcomes**
(0 行 · timestamptz=date bug + evening buy 稀疏 · F-12 另修)。

🔴 DEC-272(2026-10-07 · 0288 · 量尺体检 #2):每格并排再算一套 `*_x`(`win_rate_pct_x / avg_alpha_x / matured_n_x /
n_eff_x / …`)= `decisions.t{N}_alpha_x`(决策时刻之后第一个可成交开盘入场 · 减按总市值分档的指数)—— **读数主口径**;
旧列(决策日收盘基 · 沪深300)语义不变、照写,修前 / 修后同一行并排。为什么:旧尺基价落在能成交之后近 6 小时
(买入侧 N 笔收益差中位 3.25 个百分点 · 偏乐观 +1.03 个百分点),沪深300 又把小盘风格混进超额;换中证1000 复算庭 tN 胜率 53.9 → 46.1。

## win 方向语义(DEC-123 治本 + DEC-146 跨管线单一真相 · 走 src.db.action_semantics)

- 多头侧(buy/hold/conditional_buy/cover_short 等):alpha>0 = win(决策后跑赢基准)
- **卖出侧(sell/reduce_30/reduce_50/clear/residual/short_sell):alpha<0 = win**(卖/减/空后
  标的跑输基准 = 判断正确;原 alpha>0 语义把"减仓后继续涨"算 win,reduce_30 "71% 胜率"
  被 evening 当 trim 可靠性论据 = 语义用反 · QC-FUNNEL-REVIEW-2026-06-10 outputs[4] 实证)
- **无方向(整行排除):phantom_purge(数据卫生)+ switch(换股无单一方向 · DEC-122 钦定排除)**
- ⚠️ residual 归卖侧 / switch 归无方向 = DEC-146 校正(原 5 项漏 residual 与校准 6 项口径分裂)

## 红线/降级/成熟度(L6/L7)

- 红线 7:0 anthropic/openai · 纯 SQL + 算术
- L6:DB 错**传播**(job 内不裸吞 · scheduler 记 job_fail)· 单层样本不足 → win_rate=None + insufficient=True(诚实非伪造)
- L7:t20_alpha 未成熟(最早决策 ~15 交易日 · 满 20 需 ~1 周)· 早期/link_role 维度
  数据成熟需 4-6 周 · insufficient=True 透明标 · 读数由 MCP query_winrate_strata 端派生(周会只念趋势与 n · 不裁 · DEC-226)

⚠️ DEC-109 Phase 5 钦定(2026-06-02 · 用户拍板装仪器 + F-12 一起修)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-109-*.md + docs/proposals/PHASE5_LEARNING_LOOP_FALSIFICATION_DESIGN_2026-06-02.md
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date as date_type
from datetime import datetime
from typing import Any

from psycopg.rows import dict_row

from src.analytics.realization import window_bucket  # DEC-214 PLAN 5.9 · 分层桶单一真相
from src.core.logging import get_logger
from src.core.sample_size import SMALL_SAMPLE_N_EFF
from src.core.time_utils import _CN_TZ, today_cn
from src.db import decision_winrate_strata as strata_db
from src.db import decisions as decisions_db
from src.db.action_semantics import alpha_is_win as _alpha_is_win
from src.db.action_semantics import win_direction_for_row as row_win_direction
from src.db.ignition import (
    board_limit_pct_from_code,
    dist_ignition_bucket,
    pre5_bucket,
    pre20_bucket,
)
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("rule_engine")

# 回看窗口(对齐 backtest_aggregator 180d)
LOOKBACK_DAYS = 180
# 单层成熟最小样本(L6 诚实门)· 🔴 DEC-272(2026-10-07 量尺体检 · 用户拍板):= 全仓唯一小样本线
#   `src/core/sample_size.SMALL_SAMPLE_N_EFF`(原 5 · 与技能文本 10 / 仪表盘 20 / MCP description 40 四处不一)。
#   判据仍是 n_eff(算不出时退回行数);不足 ⇒ insufficient=True · win_rate_pct=NULL(只报方向)。
MIN_SAMPLE = SMALL_SAMPLE_N_EFF
# similar_win_rate point-in-time 回填的最小同层历史样本(低于 → 不写 NULL)· 同一条线(名义计数 ≥ n_eff ⇒ 偏宽松一侧)
SIMILAR_MIN_SAMPLE = SMALL_SAMPLE_N_EFF

_TN_ALPHA_COL = {"t1": "t1_alpha", "t5": "t5_alpha", "t20": "t20_alpha"}
#: 🔴 DEC-272(2026-10-07 · 0288)· 新尺 = 开盘入场 + 市值匹配(`decisions.t{N}_alpha_x` · 口径 `src.core.open_entry`)——
#:   同一 (维, 值, tN) 格里与旧尺并排算一套 `*_x` 读数(读数主口径);旧尺列语义一字不改。键与 `_TN_ALPHA_COL` 一一对应。
_TN_ALPHA_X_COL = {"t1": "t1_alpha_x", "t5": "t5_alpha_x", "t20": "t20_alpha_x"}

# ⚠️ DEC-123 钦定(2026-06-10)win 方向语义 · ⚠️ DEC-146 收敛(2026-06-21)跨管线单一真相 · 不允许凭感觉删除
# win 方向判定(row_win_direction)+ 方向感知 win(_alpha_is_win)走 src.db.action_semantics(见上方 import)·
# 卖侧 6 项含 residual / switch+phantom_purge 无方向整行排除 · 本文件不再硬写列表(治 residual 跨管线漂移)。
# DEC-128 N4:conditional_buy 归买侧(不在卖侧集合 · 自动 +1 alpha>0=win)· 详 action_semantics + DEC-146。


# 早期标 entry_stage 值(对齐 candidate_pool · _aggregate_outcome_dimensions :3120 同款)
_EARLY_STAGES = ("stage_1_germination", "stage_2_diffusion")

# 取决策 + 8 分层标签(stocks 域 · 回看窗口)· link_role 走 active_directions.key_stocks JSONB
# DEC-111 U3 加 direction_key/candidate_source/task_id(根因2 · 漏斗推荐 alpha vs ad-hoc 可数据层归因)
# ⚠️ DEC-122 批3-1(2026-06-10)· entry_stage 改用决策时点快照列(C3 根修 · cohort 固化):
#   主源 = d.entry_stage_at_decision(alembic 0067 · record_decision 落库时代码层固化 · 不可变)·
#   COALESCE 兜底 = 旧 lateral join(快照列上线前的历史行 · 随回看窗口滚动自然衰减出样本)。
#   旧版纯 lateral join 的 cohort 漂移(candidate_pool 单行 in-place 更新)= 证伪判决
#   -21pp→+9pp 翻转的根因(审计 C3)· 0041 注释预告的"entry_stage 时序快照"即本修。
_FETCH_SQL = """
    SELECT
        d.decision_id,
        d.decision_date,
        d.stock_code,
        d.action_type,
        -- DEC-173 批3 A1(ISSUE-23)· win_direction_for_row 判 T+1 降级减仓必读这两列 · 缺列会静默退回旧 bug
        d.target_position_pct,
        d.position_before,
        d.confidence,
        d.position_role,
        d.direction_key,
        d.candidate_source,
        d.task_id,
        d.holding_horizon,
        -- DEC-203 · 第 11 维 realize_basis(与三轨历史分层**并行**积累,旧分层不作废)
        d.realize_basis, d.realize_window_td, d.realize_deadline,
        d.t1_alpha, d.t5_alpha, d.t20_alpha,
        -- 🔴 DEC-272(0288)· 新尺(开盘入场 + 市值匹配)· 与旧尺并排进同一格的 `*_x` 读数
        d.t1_alpha_x, d.t5_alpha_x, d.t20_alpha_x,
        -- 🔴 PLAN 7.1(迁移 0220)· 到期日尺:逐笔按**它自己承诺的** realize_window_td 算的超额。
        --    `_matched_alpha` 优先读它;历史行(DEC-203 之前无承诺窗)本列为 NULL ⇒ 回退旧映射。
        d.realize_alpha,
        COALESCE(d.entry_stage_at_decision, cp.entry_stage) AS entry_stage,
        COALESCE(d.link_role_at_decision, adl.link_role) AS link_role,
        adl.campaign_role,
        rc.regime,
        -- DEC-232 · 观察视图随行交出:这一笔改了几版 / 哪些任务记过(改版本身是信息,不丢)
        d.rows_n, d.task_ids,
        -- 2026-09-23 周会 §5.6 ②(用户拍板)· 第 16~17 维:点火来源(F0 来源串)与点火 kind
        sl.ign_sources, tq.ignition_kind,
        -- DEC-243 D1.3 · 第 18 维:庭行引用的机械预裁名次(`update_log` 审计项 dec243_prerank_ref · 写口自动挂)
        (SELECT (e->>'rank')::int FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
          WHERE e->>'audit' = 'dec243_prerank_ref' ORDER BY e->>'at' DESC LIMIT 1) AS prerank_rank
    FROM decision_observations d
    LEFT JOIN LATERAL (
        SELECT entry_stage FROM candidate_pool
        WHERE code = d.stock_code AND added_at <= d.decision_date
        ORDER BY added_at DESC LIMIT 1
    ) cp ON TRUE
    -- ⚠️ B3-01 修(2026-06-16 审计)· link_role 维 point-in-time:主源 = decisions.link_role_at_decision
    --   (0081 · record_decision 落库时从 active_directions 当刻固化 · 同 entry_stage_at_decision 范式)·
    --   COALESCE 兜底 = 下方 lateral(快照列上线前的历史行 · 随回看窗口滚动自然衰减出样本)。
    --   根治原"读当前 active 态"的 look-ahead:active_directions direction_key PK in-place upsert
    --   周度重研究原地改 key_stocks/link_role · 历史决策被回填"未来"链位置(leader vs upstream
    --   链位置胜率差全由污染决策算出)→ 北极星 lead-lag 证伪维失真(审计病根③ 时序竞态)。
    --   注:本注释及整个 _FETCH_SQL 禁含裸百分号(走 psycopg 命名参数化 · 裸百分号会被当占位符 → 运行时崩)。
    --   lateral 兜底加 created_at<=decision_date 时序门(至少排除决策后【新建】的方向 · in-place
    --   内容变更对历史行仍有残留 · 但快照列上线后新决策走主源已根治)。
    LEFT JOIN LATERAL (
        -- ⭐ DEC-208 · 同一趟 lateral 顺带取 `campaign_role`(第 12 维)——
        --   **不新开一个 lateral**:同一行同一条件,多一列的成本是 0,多一趟 join 的成本不是。
        --   ⚠️ 时序门与 look-ahead 的取舍与 link_role **完全一致**(见上方长注释),
        --      且它**没有** `*_at_decision` 快照列 ⇒ 只有 lateral 这一个来源,
        --      残留的 in-place 变更污染同样存在。**这一点必须如实登记,不许假装它和
        --      link_role 一样已根治** —— 它比 link_role 弱一档。
        SELECT ks->>'link_role' AS link_role, ks->>'campaign_role' AS campaign_role
        FROM active_directions ad,
             jsonb_array_elements(COALESCE(ad.key_stocks, '[]'::jsonb)) ks
        WHERE ad.status = 'active' AND ks->>'code' = d.stock_code
          AND (ks->>'link_role' IS NOT NULL OR ks->>'campaign_role' IS NOT NULL)
          AND ad.created_at <= d.decision_date
        LIMIT 1
    ) adl ON TRUE
    -- DEC-128 L6 · 第 10 维 regime(决策日市场状态快照 · composite_stance=risk_on/neutral/risk_off
    -- 客观状态非系统姿态 · point-in-time 取决策日当日或之前最近一行 · 防牛市校准在熊市误导)
    LEFT JOIN LATERAL (
        SELECT composite_stance AS regime FROM regime_context
        WHERE date <= (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date
        ORDER BY date DESC LIMIT 1
    ) rc ON TRUE
    -- 2026-09-23 · 第 16 维 ignition_source:决策前最近一份 F0(shortlist_daily.sources · 「点火席+市场主线」这类多源串,
    --   写侧按 '+' 切开各计一次)· 庭在 01:30 D+1 开,所以取决策日往前 4 个自然日内最新的一份(跨周末)
    --   🔴 2026-10-09(长假普查 A14):下沿 = 「4 自然日」与「往前第 3 个交易日」取更早(原只按自然日 ⇒ 长假中 / 节后的决策丢第 16、17 维)
    LEFT JOIN LATERAL (
        SELECT string_agg(DISTINCT s.sources, '+') AS ign_sources
        FROM shortlist_daily s
        WHERE s.code = d.stock_code
          AND s.trade_date = (
              SELECT max(s2.trade_date) FROM shortlist_daily s2
              WHERE s2.code = d.stock_code
                AND s2.trade_date <= (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date
                AND s2.trade_date >= LEAST((d.decision_date AT TIME ZONE 'Asia/Shanghai')::date - 4, COALESCE((SELECT min(c.trade_date) FROM (SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date <= (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date ORDER BY trade_date DESC LIMIT 3) c), (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date - 4))
          )
    ) sl ON TRUE
    -- 2026-09-23 · 第 17 维 ignition_kind:t1_qualifier_daily.ignition_kind(ladder / limit_wave / catalyst_direct / theme_news / mainline_member_surge)
    LEFT JOIN LATERAL (
        SELECT q.ignition_kind FROM t1_qualifier_daily q
        WHERE q.code = d.stock_code
          AND q.trade_date <= (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date
          AND q.trade_date >= LEAST((d.decision_date AT TIME ZONE 'Asia/Shanghai')::date - 4, COALESCE((SELECT min(c.trade_date) FROM (SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date <= (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date ORDER BY trade_date DESC LIMIT 3) c), (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date - 4))
        ORDER BY q.trade_date DESC LIMIT 1
    ) tq ON TRUE
    WHERE d.domain = 'stocks'
      AND d.voided_at IS NULL
      -- 2026-09-07 · 猜测行(forecast · 用户拍板 ⑤)不是裁决,不进胜率分层
      AND COALESCE(d.decision_class, '') <> 'forecast'
      AND d.decision_date >= (CURRENT_DATE - %(lookback)s::int)
      -- ⚠️ DEC-132 修订(2026-06-16 · 用户拍板)· 学习闭环纯度按【决策来源】而非账户:
      --   只喂系统侧建议 source='scheduled_task'(系统分析 task:r4/evening/morning/endgame/lhb…)·
      --   人工侧 source(user_dialogue / project_dialogue / artifact_recorder / live_trading =
      --   "我自己的决策" · 招商外部仓与 main 里"没按建议"的手动仓一视同仁)照落 decisions +
      --   分析 + 给建议,但【不进】edge 度量。系统侧/人工侧分类沿用闸门10(DEC-122 批3-6 ·
      --   record_decision.py:1069-1075:系统侧=scheduled_task / 人工侧=其余4)→ 此白名单 = D6
      --   "只喂系统建议仓"原意忠实实现 · 无未来系统源被误丢(新增系统侧 source 须同步本过滤)。
      -- 取代原 C2e 账户法(is_system_managed):6/14 污染本质是"我自己决策 vs 系统建议"而非账户,
      --   账户法有洞 —— main 里的手动交易(eod_log 硬标 confidence=10)仍污染 confidence 校准
      --   (9-10 桶 avg alpha:系统建议 +2.03 vs 手动 +0.01 · 实际胜率从 54.5 被拖到 45.2)。
      --   source NOT NULL(stocks 全部已填)· 详 DEC-132 §19。
      AND d.source = 'scheduled_task'
      -- ⚠️ DEC-150(2026-06-24)· 打板 sleeve(account_id='intraday_catalyst')排除出主仓 edge 度量:
      --   打板是 t1 快进快出独立策略 · 混入会扭曲主仓 lineage edge(早期 vs 主流/链位置胜率差)。
      --   打板 EV 不读 strata(读 model_calibration by_horizon · 已按 account 分账 0087)· 无 strata reader
      --   故打板无需自有 strata · 主仓只测 account_id='main'(此为系统建议仓 edge 真值)。叠加 source 过滤之上。
      AND d.account_id = 'main'
      -- ⚠️ DEC-163 批 1(2026-07-12)· decision_class 性质轴显式化:execution 成交事实行不进
      --   edge 度量(source 轴保留[主档不动清单]· 本条防御未来通道变化 · NULL 旧行保留)。
      AND (d.decision_class IS DISTINCT FROM 'execution')
    ORDER BY d.decision_date
"""


# 🔴 DEC-243 D1.3(2026-09-25)· 机械预裁人群 `mechanical_prerank`:它们**不在** `decision_observations` 视图里
#   (机械行不进胜率分母 · 0267),所以对原表按 `source='mechanical'` **单独取行、不聚合**(DEC-232 守卫只禁「原表 + alpha 聚合」
#   同串;这里只 SELECT 行,聚合在 `compute_strata` 里按人群隔离)。要念的是「预裁名次桶 × tN」——若 1~N 桶与 >30 桶 t5 无差,
#   排序键就是错的(交接件 ③ · 回来定要不要换键,不自动改)。regime 走同一条 lateral(point-in-time)。
_FETCH_MECHANICAL_SQL = """
    SELECT
        d.decision_id, d.decision_date, d.stock_code, d.action_type,
        d.target_position_pct, d.position_before, d.confidence, d.position_role,
        d.direction_key, d.candidate_source, d.task_id, d.holding_horizon,
        d.realize_basis, d.realize_window_td, d.realize_deadline,
        d.t1_alpha, d.t5_alpha, d.t20_alpha, d.realize_alpha,
        d.t1_alpha_x, d.t5_alpha_x, d.t20_alpha_x,
        NULL::text AS entry_stage, NULL::text AS link_role, NULL::text AS campaign_role,
        rc.regime, 1 AS rows_n, ARRAY[d.task_id] AS task_ids,
        NULL::text AS ign_sources, NULL::text AS ignition_kind,
        (SELECT (e->>'rank')::int FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
          WHERE e->>'audit' = 'dec243_prerank' LIMIT 1) AS prerank_rank,
        -- 🔴 #861(2026-10-12):当晚的 top-N(预裁行自己落的 `top_n` · DEC-276 前 12 / 后 18)—— 按当晚 N 分桶
        (SELECT (e->>'top_n')::int FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
          WHERE e->>'audit' = 'dec243_prerank' AND e->>'top_n' ~ '^[0-9]+$' LIMIT 1) AS prerank_top_n
    FROM decisions d
    LEFT JOIN LATERAL (
        SELECT composite_stance AS regime FROM regime_context
        WHERE date <= (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date
        ORDER BY date DESC LIMIT 1
    ) rc ON TRUE
    WHERE d.domain = 'stocks'
      AND d.voided_at IS NULL
      AND d.source = 'mechanical'
      AND d.task_id = 'court_prerank'
      AND d.decision_date >= (CURRENT_DATE - %(lookback)s::int)
    ORDER BY d.decision_date
"""


# ── 纯函数:分层标签映射(可单测)──────────────────────────────


#: 有效换手桶边界(% · DEC-261 · 判据五件 ① 定义 · 初值 = 逻辑分档:2 / 5 / 10 / 20 是 A 股换手的常用台阶,不是回测最优)
EFF_TURNOVER_BUCKET_EDGES: tuple[float, ...] = (2.0, 5.0, 10.0, 20.0)


def eff_turnover_bucket(pct: float | None) -> str | None:
    """买前有效换手 % → 桶名 `<2` / `2~5` / `5~10` / `10~20` / `>20` · None 不点亮."""
    if pct is None:
        return None
    e = EFF_TURNOVER_BUCKET_EDGES
    if pct < e[0]:
        return f"<{e[0]:g}"
    for lo, hi in zip(e, e[1:], strict=False):
        if pct < hi:
            return f"{lo:g}~{hi:g}"
    return f">{e[-1]:g}"


def _pit_day(d: Any) -> date_type | None:
    """决策当刻**已知的最后一个数据日**(point-in-time 的日期键 · 2026-10-03 升级质量复核).

    病:此前用 `decision_date.date()`(落库的北京日历日)。庭 01:30 在 D+1 落库 ⇒ 键 = D+1 ⇒
    K 线 `trade_date ≤ D+1` 与 19:57 才算出的 D+1 博弈行都被算进「买前读数」—— 拿裁决之后那一天的价给它分桶
    (前视:pre5 / pre20 / 距点火 / 有效换手 / 买方身份五维)。两槽 14:00 的决策同理会读到当天收盘。
    治:`court_day(decision_date)`(北京 <18:00 ⇒ 前一日 · ≥18:00 ⇒ 当日)—— 正是决策当刻能看到的最后一根日线。
    date 型(无时刻)原样返回。
    """
    if isinstance(d, datetime):
        if d.tzinfo is None:
            return d.date()
        from src.core.time_utils import court_day

        return court_day(d)
    return d if isinstance(d, date_type) else None


def _attach_game_state(rows: list[dict[str, Any]]) -> int:
    """给每行挂 `gs_eff_turnover_pct` / `gs_buyer_20d`(≤ 决策日最近一行博弈状态 · point-in-time · DEC-261).

    读失败只 warning(两维缺位不拖垮已有维);表里没有那票那天的行 ⇒ 不挂键 ⇒ 两维对它不点亮。
    """
    from src.db.game_state import stock_state_history_map

    pairs: list[tuple[date_type, str]] = []
    keys: list[tuple[str, str] | None] = []
    for r in rows:
        code = str(r.get("stock_code") or "")
        day = _pit_day(r.get("decision_date"))  # 决策当刻已知的最后一个数据日(不是落库日历日)
        if code and day is not None:
            pairs.append((day, code))
            keys.append((day.isoformat(), code))
        else:
            keys.append(None)
    if not pairs:
        return 0
    try:
        gs = stock_state_history_map(pairs)
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"winrate_strata · 博弈状态两维取数失败,本批不点亮 · {type(e).__name__}: {e!s:.150}"
        )
        return 0
    n = 0
    for r, k in zip(rows, keys, strict=True):
        g = gs.get(k) if k is not None else None
        if g is None:
            continue
        r["gs_eff_turnover_pct"] = g.get("eff_turnover_pct")
        r["gs_buyer_20d"] = g.get("buyer_20d")
        n += 1
    return n


def prerank_rank_bucket(rank: int | None, top_n: int | None = None) -> str | None:
    """预裁名次桶(DEC-243 D1.3 · 第 18 维)· 边界与 `court_prerank.rank_bucket` 同源(单一真相在那边).

    🔴 #861(2026-10-12 周会登记):`top_n` = **那一晚**的 top-N(预裁行落的 `update_log.dec243_prerank.top_n`),
    不是现行 `COURT_RULE_TOP_N`。此前不传 ⇒ 每天按现行 N 回溯重分全部历史:10-08 快照是 `1~12`,10-09 起全变 `1~18`,
    `1~18` 的熟样本全来自 top-12 时代、还混进当晚不在 top-N 的 13~18 名 ⇒ 「DEC-276 前后两段分开念」结构上做不到。
    按当晚 N 分桶后两段天然分开(`1~12` / `13~30` = DEC-276 前 · `1~18` / `19~30` = 后),读时并排、不相加。
    当晚 N 取不到 ⇒ **不点亮**(不拿现行 N 回溯冒充 —— 那正是本条治的病)。
    """
    from src.fetch.court_prerank import rank_bucket

    r, n = _int_or_none(rank), _int_or_none(top_n)
    if r is None or n is None or n <= 0:
        return None
    return rank_bucket(r, n)


def entry_stage_class(entry_stage: str | None) -> str:
    """candidate_pool.entry_stage → early/mainstream(早期标 stage_1/2 = early · 其余=mainstream)."""
    return "early" if entry_stage in _EARLY_STAGES else "mainstream"


def confidence_bucket(confidence: int | None) -> str | None:
    """confidence(1-10)→ 分桶 · None/越界(<1 或 >10)→ None(不计入 confidence 维度)."""
    if confidence is None:
        return None
    c = int(confidence)
    if not 1 <= c <= 10:
        return None
    if c <= 3:
        return "1-3"
    if c <= 6:
        return "4-6"
    if c <= 8:
        return "7-8"
    return "9-10"


def _num_or_none(v: Any) -> float | None:
    """数值 → float · None/非数值 → None(三维输入缺就不点亮该维,不补 0)."""
    if v is None or isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _int_or_none(v: Any) -> int | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def allowed_stratum_dims_in_db() -> set[str] | None:
    """现查 `ck_winrate_strata_dim` CHECK 里允许的维(None = 探不到 · 不过滤).

    🔴 2026-09-23 加两维(0257)时的部署保护:CHECK 是**第三份镜像**,库没升到 0257 而代码先跑 ⇒ 写两维被拒 ⇒
    16:15 整 job 死(0212 教训原话(略))。这里让它只少两维、不死整 job,并把「库落后」印进回执。
    """
    import re as _re

    try:
        with db_session() as conn:
            row = conn.execute(
                "SELECT pg_get_constraintdef(oid) AS def FROM pg_constraint WHERE conname = 'ck_winrate_strata_dim'"
            ).fetchone()
    except Exception as e:  # noqa: BLE001 · 探不到就不过滤(照旧行为)
        logger.warning(
            f"winrate_strata · 探 ck_winrate_strata_dim 失败(不过滤)· {type(e).__name__}: {e!s:.100}"
        )
        return None
    if not row or not row.get("def"):
        return None
    return set(_re.findall(r"'([a-z_0-9]+)'", str(row["def"])))


def filter_strata_by_db_check(
    strata: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """按库里 CHECK 过滤 strata 行 · 返 (可写行, 被挡的维)."""
    allowed = allowed_stratum_dims_in_db()
    if allowed is None:
        return strata, []
    blocked = sorted(
        {str(r["stratum_dim"]) for r in strata if str(r["stratum_dim"]) not in allowed}
    )
    if blocked:
        logger.warning(
            f"winrate_strata · 库 CHECK 未含 {blocked}(migration 未跑到 0257?)· 这些维本轮不落行,其余照写 —— "
            f'跑 `$env:CHINA_INVEST_ALLOW_PROD_MIGRATION="1"; uv run alembic upgrade head` 后自动补齐'
        )
    return [r for r in strata if str(r["stratum_dim"]) in allowed], blocked


def ignition_source_tokens(raw: Any) -> list[str] | None:
    """F0 来源串 `点火席+市场主线+涨停结构` → 去重保序的来源词列表(纯函数)· 空 ⇒ None(维度不点亮)."""
    if not raw:
        return None
    out: list[str] = []
    for t in str(raw).replace("＋", "+").split("+"):
        t = t.strip()
        if t and t not in out:
            out.append(t)
    return out or None


#: DEC-262 C4「strata `ignition_source=relay` 单独记分」的桶名(中继把钟重置 ⇒ 一只跑了很久的票重进 ≤10 窗 · 开的是中继新面)
RELAY_STRATUM_TOKEN = "relay"


def _with_relay_token(tokens: list[str] | None, driver: Any) -> list[str] | None:
    """F0 来源词 + 中继标(纯函数)· 2026-10-03 升级质量复核:`ignition_source` 维此前只切 F0 来源串
    (点火席 / 市场主线 …),中继重置钟的下注永远进不了单独的桶 ⇒ DEC-262 C4 的「单独记分」从未发生。"""
    if str(driver or "") != RELAY_STRATUM_TOKEN:
        return tokens
    out = list(tokens or [])
    if RELAY_STRATUM_TOKEN not in out:
        out.append(RELAY_STRATUM_TOKEN)
    return out


def _stratum_values_for_row(row: dict[str, Any]) -> dict[str, str | list[str] | None]:
    """单决策 → 各维度的层值(None = 该维度不计入此决策;list = 一票多值各计一次 · 2026-09-23 起)."""
    _lim = board_limit_pct_from_code(str(row.get("stock_code") or ""))
    pr = row.get("position_role")
    lr = row.get("link_role")
    at = row.get("action_type")
    dk = row.get("direction_key")
    cs = row.get("candidate_source")
    tid = row.get("task_id")
    rg = row.get("regime")
    return {
        "entry_stage": entry_stage_class(row.get("entry_stage")),
        "link_role": str(lr) if lr else None,  # active_directions 空 → None(维度不点亮)
        # 🪦 历史维(DEC-340 · 写口入参已删 · 列冻结 · 新行为空 ⇒ None 不落层;历史行照算 · 维名与 CHECK 不动)
        "position_role": str(pr) if pr else None,
        "confidence_bucket": confidence_bucket(row.get("confidence")),
        "action_type": str(at) if at else None,
        # DEC-111 U3 · 3 血缘维(根因2)· 无值 → None(维度不点亮 · 方向外标 direction_key=None)
        "direction_key": str(dk) if dk else None,
        "candidate_source": str(cs) if cs else None,
        "task_id": str(tid) if tid else None,
        # DEC-128 第 9 维 · 原为三轨标签(分轨胜率)。
        # 🔴 **DEC-214 · PLAN 5.9(2026-09-03):新样本只落窗口桶 1-3 / 4-6 / 7-10。**
        #    为什么不再读 `decisions.holding_horizon`:三轨已降为「由 T 派生的显示标签」,
        #    而 DEC-214 之后它只剩 t1/swing 两个值 —— 拿两个值去分层,分辨力还不如
        #    承诺窗口本身。桶取自 `realization.window_bucket`(单一真相),不另立边界。
        #    ⚠️ **维度名 `holding_horizon` 不改**:改名要同步三份镜像(本元组 ↔ migration
        #    CHECK ↔ 写侧)且历史行会断在两个维名上;**已写下的 t1/swing/core 行照存**,
        #    切换日之后的新行落桶名 —— 两段在同一维里按 `score_date` 天然分得开。
        "holding_horizon": window_bucket(row.get("realize_window_td")),
        "regime": str(rg) if rg else None,
        # 🔴 DEC-203 第 11 维:退出纪律与信封归属都跟 `realize_basis` 走(不再跟持有周期走)
        #    ⇒ 分层也要跟着它走。**三轨旧分层不作废**(§3.5),两套并行积累。
        "realize_basis": (str(row.get("realize_basis")) if row.get("realize_basis") else None),
        "campaign_role": (str(row.get("campaign_role")) if row.get("campaign_role") else None),
        # 🔴 DEC-212 §1.4 · 第 13~15 维(2026-09-03 · 0212 CHECK 与 STRATUM_DIMS 已由总控登记,
        #    本处是三份镜像的**第三份 = 写侧产出**;少这一处 = 登记了却永远不落行)。
        #
        #    它们是追高闸 / 点火资格的**常驻量尺**(桶名随 `ignition.py` 常量派生 · 2026-09-23 起边界 = 全市场首板结构分位):审计读数(缺陷期 · 只作读数)pre5 >+15% 桶 t20 −16.5 / win 10%
        #    vs <−5% 桶 +10.1 / win 76%(lane-L11 F-01),距点火 0~3 日负、4~10 日 +5.3、
        #    21~60 日 −16(F-05)—— 周会按这三维念趋势(只提案 · DEC-226 起无到期复核)。
        #
        #    ⚠️ 桶边界与闸**同一份常量**(`src.db.ignition`),不在这里另写一套 ——
        #    尺子与闸的边界一旦分裂,量出来的就不是这道闸干的事(铁律 44)。
        #    ⚠️ 输入缺(无 K 线 / 复权因子未回填 / 无点火日)⇒ 该维**不点亮**:
        #    「从没点过火」与「点过火但已过一个月」在审计里是相反的两桶(+10.0 vs −16.0),
        #    折成同一个桶会把结论抹平。
        # 2026-09-23 用户拍板 A:桶边界按该票板幅查表(与闸同源)· 桶名是分位位置(板幅无关 · 可跨板汇总)
        "pre5_bucket": pre5_bucket(_num_or_none(row.get("pre5_pct")), _lim),
        "pre20_bucket": pre20_bucket(_num_or_none(row.get("pre20_pct")), _lim),
        "dist_ignition_bucket": dist_ignition_bucket(_int_or_none(row.get("dist_ignition_td"))),
        # 🔴 2026-09-23 周会 §5.6 ②(用户拍板)· 第 16~17 维:没有它们 §4 ②③⑥b 每周 DEP_MISSING。
        #   `ignition_source` 一票多源各计一次(「点火席+市场主线」进两个桶 · 桶间不独立,读时并排不相加);
        #   `ignition_kind` 只对当日进过 t1 资格面的票点亮(其余 None 不点亮)。
        "ignition_source": _with_relay_token(
            ignition_source_tokens(row.get("ign_sources")), row.get("ignition_driver")
        ),
        "ignition_kind": (str(row["ignition_kind"]) if row.get("ignition_kind") else None),
        # 🔴 #860(2026-10-12 · 周会 10-11 拍板清单第 2 题)第 22 维 `ignition_driver` = 驱动本轮锚的**点火来源**
        #   (`src.db.ignition.IGNITION_DRIVING_SOURCES`:relay / first_board / volume_breakout / anchor_reached /
        #   mainline_member_surge · `_attach_entry_context` 按**决策当刻已知的最后一个数据日** point-in-time 挂上)。
        #   为什么另立一维而不是继续往 `ignition_source` 里塞:那一维是 F0 来源串(点火席 / 市场主线 …),
        #   此前只有 relay 被塞进去 ⇒ 周会 spec §4 ③「四来源分读」与 registry 两条复审触发
        #   (`BREAKOUT_VOL_RATIO_MIN`「volume_breakout 的 t5」· `FIRST_BOARD_ANCHOR_PRIORITY`「各源 t5」)
        #   指向的桶结构上不存在(10-11 实测 ignition_source 8 桶无一是驱动源名)。
        #   `relay` 仍留在 `ignition_source` 里(DEC-262 C4 历史读法不断);两维桶间不独立,读时并排不相加。
        #   无点火(60 日窗内零驱动源)⇒ 不点亮(与 `dist_ignition_bucket` 同规 · 「从没点过火」不折成某一源)。
        "ignition_driver": (str(row["ignition_driver"]) if row.get("ignition_driver") else None),
        # 🔴 DEC-243(2026-09-25 · 0267)第 18 维 · 三份镜像的写侧产出(登记而未产出 = 不落行)
        #    🪦 原第 19 维(挑战前后信心差桶)随 DEC-316 挑战子代理退役撤(迁移 0321 收窄 CHECK)
        # DEC-261 · 博弈状态表两维(买前 point-in-time · `_attach_game_state` 挂键;没挂 = 不点亮)
        "eff_turnover_bucket": eff_turnover_bucket(_num_or_none(row.get("gs_eff_turnover_pct"))),
        "buyer_20d": (str(row["gs_buyer_20d"]) if row.get("gs_buyer_20d") else None),
        # #861 · 按当晚 N 分桶(机械行 SQL 直取 · 庭行 `_attach_prerank_top_n` 按庭日 × 票回连预裁行)
        "prerank_rank_bucket": prerank_rank_bucket(
            row.get("prerank_rank"), row.get("prerank_top_n")
        ),
    }


# ── 纯函数:分层胜率聚合(可单测)──────────────────────────────


#: 各 tn 窗对应的标签窗长(交易日)· 与 `_TN_ALPHA_COL` 的键一一对应
_TN_LABEL_BARS: dict[str, int] = {"t1": 1, "t5": 5, "t20": 20}


def _cell_n_eff(
    matured: list[tuple[float, int, date_type | None, str]],
    tn: str,
    bar_index: dict[date_type, int] | None,
) -> float | None:
    """一格的有效独立样本数 · 拿不到交易日历或日期 → None(诚实缺省,不编造).

    两级折减都必要,少一级都会高估独立性:
      级1 时间 —— 同一只票的 t20 标签窗横跨 20 个交易日,窗内其它决策与它高度重叠
      级2 横截面 —— 同一天的多只票吃同一批市场因子(簇 = 决策日)

    ⚠️ **按交易日序号算窗,不按自然日**:自然日会把周末塞进窗里,把重叠算小 = 高估独立性。
    """
    if not bar_index or not matured:
        return None
    from src.analytics.sample_uniqueness import Label, effective_sample_size

    span = _TN_LABEL_BARS.get(tn, 1)
    labels = [
        Label(
            key=code,
            start=bar_index[day],
            end=bar_index[day] + span - 1,
            cluster=str(day),
            outcome=1.0 if _alpha_is_win(a, d) else 0.0,
        )
        for a, d, day, code in matured
        if day is not None and day in bar_index
    ]
    if not labels:
        return None
    return round(effective_sample_size(labels).n_eff, 2)


def _trading_bar_index() -> dict[date_type, int]:
    """交易日 → 连续序号(标签窗口径)· 取不到返空 dict ⇒ 上游退回行数判据."""
    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT DISTINCT trade_date FROM daily_quotes "
                "WHERE trade_date >= CURRENT_DATE - 400 ORDER BY trade_date"
            ) as cur,
        ):
            days = [r["trade_date"] for r in cur.fetchall()]
        return {d: i for i, d in enumerate(days)}
    except Exception as e:  # noqa: BLE001 · 拿不到日历只降级判据,不毁整个 job
        logger.warning(f"winrate_strata · 交易日历取不到 · {type(e).__name__}: {e!s:.120}")
        return {}


def compute_strata(
    rows: list[dict[str, Any]],
    score_date: date_type,
    bar_index: dict[date_type, int] | None = None,
    population: str = "all",
    data_era: str = "all",
    default_direction: int | None = None,
) -> list[dict[str, Any]]:
    """决策行 → 分层胜率行(每 dim × value × tn 一行)· 纯函数。

    `default_direction`(2026-10-02 · 批 2 顺手治):`row_win_direction` 给不出方向的行(`observe` 等
    `NO_DIRECTION_ACTIONS`)缺省**丢弃**(历史语义 · observe 不是下注,win 无定义);只有 `mechanical_prerank`
    人群传 `+1` —— 庭前机械预裁行全是 `observe`,而 DEC-243 D1.3 要的是「预裁名次桶 × tN 的 alpha 趋势」,
    预裁是**买入候选排序** ⇒ 多头方向。此前没有这个参数 ⇒ 该人群自 0267(09-25)起**一行都没落过**
    (421 行机械行 · 246 行 t1 已回填 · 全被方向 None 丢掉),而写口 / 读口 / 守卫三处都绿。

    `data_era`(DEC-259 · 0279)只是**打在每行上的标签**:调用方负责先把 rows 按纪元切好再传进来
    (`_split_by_era`),本函数不看 decision_date 的年月 —— 切分口径(庭日 18:00 翻转)只在
    `strata_db.data_era_of` 一处。

    win 方向感知(DEC-123):多头侧 alpha>0=win · 卖出侧(sell/reduce_*/clear/short_sell)
    alpha<0=win · phantom_purge 无方向整行排除。matured = t{N}_alpha 非空 ·
    🔴 **`insufficient` 由「有效独立样本数」判,不由行数判**(pending_work#143 · 2026-08-16)。
    行数会把「同一天同一批产的多条决策」当成多个样本 —— 实测 `task_id=weekly_review`
    名义 **17 条 → 有效 1.00**(它每周跑一次、一次产多条,全部同日同簇),
    而卡面当时正拿这一格当「同源同轨历史胜率区间」显示(DEC-171 撤掉 confidence 后的
    替代载体 —— ⚠️ DEC-198 后卡面已改 RR+保本胜率,本格转材料面/复盘展示,n_eff 判据照用)。
    真实翻转清单 16/172 格(9.3%)· 见
    `scripts/probe_strata_effective_sample.py`(⚠️ 原登记外推的 24% 高估 2.6 倍)。
    `matured_n` 一个字不动(它仍是「有多少行」的真值)· 新增 `n_eff` 并列输出 ——
    **两个数一起给才说得清**:「名义 17 / 有效 1.0」一眼看懂这格为什么不能用,
    而只把它藏成「样本不足」是信息减少。

    `bar_index`(交易日→序号)缺省 None ⇒ 退回行数判据并把 `n_eff` 留 None ——
    **拿不到交易日历时诚实降级,不用自然日硬算**(自然日会把周末算进标签窗)。
    avg/best/worst_alpha 保持原始 alpha(卖出侧格子负 = 卖对)。

    🔴 DEC-272(2026-10-07 · 0288):同一格并排再算一套**新尺** `*_x`(`decisions.t{N}_alpha_x` = 开盘入场 + 市值匹配 ·
    读数主口径)—— 同一批行、同一方向、同一 n_eff 折减法,只换 alpha 列;旧尺各键的值与改前逐位相同(单测钉)。
    """
    # bucket[(dim, value, tn)] = list[(alpha|None, alpha_x|None, direction, 决策日, 票)]
    #   后两项只为算 n_eff:并发度按**标的**分组、簇按**决策日** —— 少任一个都算不出折减
    bucket: dict[
        tuple[str, str, str],
        list[tuple[float | None, float | None, int, date_type | None, str]],
    ] = defaultdict(list)
    for row in rows:
        # ⚠️ DEC-173 批3 A1(ISSUE-23)· 按**整行**判方向:T+1 降级减仓落库形态是
        #   action='hold' + target_position_pct 下调,只看 action_type 会记成多头(方向反)。
        #   分层维 action_type 仍取 DB 真值 'hold'(不发明枚举外的层值),只有 win 方向改判。
        direction = row_win_direction(row)
        if direction is None:
            direction = default_direction
        if direction is None:
            continue  # phantom_purge / observe 等无方向动作 · 不入任何分层统计(DEC-123)
        # decision_date 是 timestamptz;取北京日作簇键(与 `_beijing_day` 同精神)。
        # 缺列/缺值 → _day=None ⇒ 该行不进 n_eff 计算但**仍进胜率统计**
        # (少一行的独立性折减,好过整行丢掉一次真实决策)。
        _d = row.get("decision_date")
        _day: date_type | None = _d.date() if isinstance(_d, datetime) else _d
        _code = str(row.get("stock_code") or "?")
        values = _stratum_values_for_row(row)
        for dim, val in values.items():
            if val is None:
                continue
            # 2026-09-23 · 多值维(ignition_source)一票各桶计一次
            for v in val if isinstance(val, list | tuple) else (val,):
                for tn, col in _TN_ALPHA_COL.items():
                    alpha = row.get(col)
                    alpha_x = row.get(_TN_ALPHA_X_COL[tn])
                    bucket[(dim, str(v), tn)].append(
                        (
                            float(alpha) if alpha is not None else None,
                            float(alpha_x) if alpha_x is not None else None,
                            direction,
                            _day,
                            _code,
                        )
                    )

    out: list[dict[str, Any]] = []
    for (dim, val, tn), entries in bucket.items():
        old = _cell_metrics([(a, d, day, c) for a, _ax, d, day, c in entries], tn, bar_index)
        new = _cell_metrics([(ax, d, day, c) for _a, ax, d, day, c in entries], tn, bar_index)
        out.append(
            {
                "score_date": score_date,
                "stratum_dim": dim,
                "stratum_value": val,
                "tn_field": tn,
                "sample_n": len(entries),
                **old,
                # DEC-272 · 新尺并排(键 = 旧键 + `_x` · 与 `strata_db.X_METRIC_COLS` 同集合)
                **{f"{k}_x": v for k, v in new.items()},
                "population": population,
                "data_era": data_era,
            }
        )
    return out


def _cell_metrics(
    entries: list[tuple[float | None, int, date_type | None, str]],
    tn: str,
    bar_index: dict[date_type, int] | None,
) -> dict[str, Any]:
    """一格一把尺的读数(matured_n / n_eff / win_n / win_rate_pct / avg / best / worst / insufficient)· 纯函数.

    旧尺与 DEC-272 新尺共用这一个函数 —— 两尺只差喂进来的 alpha 列,判据与折减法同一份。
    """
    matured: list[tuple[float, int, date_type | None, str]] = [
        (a, d, day, code) for a, d, day, code in entries if a is not None
    ]
    matured_n = len(matured)
    n_eff = _cell_n_eff(matured, tn, bar_index)
    # 有效样本数算得出来就用它判;算不出(无交易日历/无日期)退回行数 —— 诚实降级
    insufficient = (n_eff if n_eff is not None else float(matured_n)) < MIN_SAMPLE
    if matured_n == 0:
        win_n = None
        win_rate_pct = avg_alpha = best = worst = None
    else:
        win_n = sum(1 for a, d, _day, _c in matured if _alpha_is_win(a, d))
        alphas_only = [a for a, _d, _day, _c in matured]
        avg_alpha = round(sum(alphas_only) / matured_n, 4)
        best = round(max(alphas_only), 4)
        worst = round(min(alphas_only), 4)
        win_rate_pct = None if insufficient else round(win_n / matured_n * 100, 2)
    return {
        "matured_n": matured_n,
        "n_eff": n_eff,
        "win_n": win_n,
        "win_rate_pct": win_rate_pct,
        "avg_alpha": avg_alpha,
        "best_alpha": best,
        "worst_alpha": worst,
        "insufficient": insufficient,
    }


def _split_by_era(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """按 `strata_db.data_era_of(decision_date)` 把决策行分成 pre_0917 / post_0917 两桶 · 给不出纪元的行两桶都不进.

    🔴 **不是过滤**:`all` 面照旧拿全部 rows 算(历史语义不动);本函数只产出另外两段的输入。
    给不出纪元(缺 decision_date)的行只在 `all` 里出现 —— 不猜它属于哪一段。
    """
    out: dict[str, list[dict[str, Any]]] = {"pre_0917": [], "post_0917": [], "auto_fill": []}
    for r in rows:
        era = strata_db.data_era_of(r.get("decision_date"))
        if era in out:
            out[era].append(r)
        # 🔴 DEC-332 ⑤ 执行轴(总控定 · 与数据源轴重叠):庭日 ≥ 11-11 的行同时进 post_0917 与 auto_fill · 各段不相加
        # rule:score.data_era
        if strata_db.in_auto_fill_era(r.get("decision_date")):
            out["auto_fill"].append(r)
    return out


def _compute_strata_all_eras(
    rows: list[dict[str, Any]],
    score_date: date_type,
    bar_index: dict[date_type, int] | None,
    population: str,
    default_direction: int | None = None,
) -> list[dict[str, Any]]:
    """一个人群算三段纪元:all(全部行)+ pre_0917 + post_0917(DEC-259 · 写侧每段都算,读口默认 post)."""
    kw: dict[str, Any] = {"population": population, "default_direction": default_direction}
    out = compute_strata(rows, score_date, bar_index, data_era="all", **kw)
    by_era = _split_by_era(rows)
    out += compute_strata(by_era["pre_0917"], score_date, bar_index, data_era="pre_0917", **kw)
    out += compute_strata(by_era["post_0917"], score_date, bar_index, data_era="post_0917", **kw)
    # rule:score.data_era(DEC-332 ⑤ · 直接成交期另起一段 · 不相加)
    out += compute_strata(by_era["auto_fill"], score_date, bar_index, data_era="auto_fill", **kw)
    return out


# ── 纯函数:similar_win_rate point-in-time 回填(可单测)──────────


def _row_cn_date(row: dict[str, Any]) -> Any:
    """decision_date(timestamptz aware)→ 北京交易日 date(point-in-time gate 用)."""
    dt = row["decision_date"]
    try:
        return dt.astimezone(_CN_TZ).date()
    except (AttributeError, ValueError):
        return dt.date() if hasattr(dt, "date") else dt


#: DEC-163 批 1 的三轨映射 —— **只对历史行生效**(见 `_matched_alpha` docstring)
_LEGACY_TRACK_ALPHA_COL = {"core": "t20_alpha", "swing": "t5_alpha"}


def _matched_alpha(row: dict[str, Any]) -> Any:
    """**尺子等于承诺**:优先读到期日尺 `realize_alpha`;历史行才回退三轨映射.

    ## 为什么改(PLAN 7.1 · 治 AUDIT §5.2 M7 · lane-L7 F-05)

    原实现是 `core→t20_alpha / swing→t5_alpha / 其余→t1_alpha`(DEC-163 批 1 · 2026-07-12)。
    那套映射的前提是**三轨标签**,而:
    · DEC-203 换了承诺语义(`realize_window_td` 逐笔承诺)却没换尺子;
    · DEC-214 把 `core` 退成**研究层词**,下注层只剩 T≤10 —— `core` 分支已不可达新行。

    ⇒ 结果是**一笔承诺 10 个交易日兑现的下注被 t5 量、承诺 3 日的被 t1 量**。
    审计原话:(略)。

    ## 回退不是兼容包袱,是 5.9 明写的口径

    DEC-214 5.9:「`holding_horizon` **历史分层照存**,新样本只落窗口桶」。
    DEC-203 之前的行没有 `realize_window_td` ⇒ 结构上算不出到期日尺,`realize_alpha` 恒 NULL。
    对它们回退旧映射,是**让历史分层继续可读**,不是给新行留后门
    (新行必有承诺窗 —— 闸门 15 `ge=1` + DEC-214 `le=10` 双向夹住)。

    🔑 判据写在这里:**回退命中率应随时间单调下降**;若切换很久之后新行仍在走回退,
    那说明写侧有路径没填 `realize_window_td`,而不是本函数该改。
    """
    ra = row.get("realize_alpha")
    if ra is not None:
        return ra
    hh = row.get("holding_horizon")
    col = _LEGACY_TRACK_ALPHA_COL.get(str(hh) if hh else "", "t1_alpha")
    return row.get(col)


def compute_similar_win_rates(rows: list[dict[str, Any]]) -> dict[str, float | None]:
    """每决策 → 同层【其决策日之前】历史胜率(概率 [0,1])· point-in-time 防 look-ahead。

    分层键 = (entry_stage_class, action_type)(Q3 默认)· 成熟锚 = **持有期匹配 alpha**
    (DEC-163 批 1 · 2026-07-12:原 t1_alpha 单锚给 core/swing 用次日噪声判 win · 改
    _matched_alpha:core→t20 / swing→t5 / 其余→t1 · core/swing 未成熟行不入 running=正确慢)。
    rows 必须按 decision_date 升序(_FETCH_SQL 已 ORDER BY)。
    ⚠️ code-review MEDIUM 治本:**同日决策互不串**(按北京日 gate)· 同一晚做的两个决策不能用彼此结果
    (都是同时做的 · 真 point-in-time = 严格【日期之前】)· 同日结果缓冲 · 日期推进才 flush 进 running。
    win 方向感知(DEC-123):分层键含 action_type · 卖出侧 key 的 win = alpha<0 ·
    phantom_purge 无方向 → 不取先验也不入 running。
    样本 < SIMILAR_MIN_SAMPLE → None(不写)。返 {decision_id: prob|None}。
    """
    running_total: dict[tuple[str, str], int] = defaultdict(int)
    running_win: dict[tuple[str, str], int] = defaultdict(int)
    result: dict[str, float | None] = {}
    # 当日缓冲(key, t1_alpha, direction)· 待日期推进 flush
    pending: list[tuple[tuple[str, str], float, int]] = []
    cur_date: Any = None
    for row in rows:
        did = str(row["decision_id"])
        d_date = _row_cn_date(row)
        # 日期推进 → flush 缓冲(同日决策此刻才进 running · 供严格后续日用)
        if cur_date is not None and d_date != cur_date:
            for k, a, drc in pending:
                running_total[k] += 1
                if _alpha_is_win(a, drc):
                    running_win[k] += 1
            pending = []
        cur_date = d_date
        at = row.get("action_type")
        direction = row_win_direction(row)  # DEC-173 批3 A1 · 按整行(T+1 降级减仓归卖侧)
        if not at or direction is None:
            result[did] = None
            continue
        key = (entry_stage_class(row.get("entry_stage")), str(at))
        # 取「此决策日之前」历史胜率(running 仅含严格更早日 · 不含同日)
        total = running_total[key]
        result[did] = round(running_win[key] / total, 4) if total >= SIMILAR_MIN_SAMPLE else None
        # 自己成熟结果缓冲(同日不进 running · 防同日互串)· 持有期匹配 alpha 作锚(DEC-163 批 1)
        alpha = _matched_alpha(row)
        if alpha is not None:
            pending.append((key, float(alpha), direction))
    return result


# ── job 主体 ──────────────────────────────────────────────


# ══ DEC-203 · 兑现承诺命中率(#276 ③ · wire `dec198.realize_hit_rate_calibration`)══
#
# 🔴 **它是 DEC-119 §100 那条承诺了 82 天没接上的线**。为什么以前接不上,原因很具体:
#    门槛① 写的是「第一波**数周内**有望显著兑现超额」,而账本只有**固定 t20 窗**的 alpha
#    ⇒ 一笔自报 T=3 的单和一笔自报 T=60 的单,被同一把 20 日尺子量 ——
#    **那把尺子无论量出什么,都不能回答「你承诺的兑现发生了没有」。**
#    有了 `realize_window_td` 之后,每笔按**它自己承诺的窗口**量,承诺才第一次可被证伪。
#
# ## 判据(只用真实价格,不引入任何新判断)
#
# hit = 决策日之后、**到期日之前(含)**,`daily_quotes.high` 触及过目标价。
#   · 用 `high` 不用 `close`:承诺的是「价格推到目标」,盘中触及即算推到了
#     (与预案触发/止盈的执行语义一致;若改用 close 会系统性低估命中率)。
#   · 目标价取 `decisions.target_prices` 的 **`realize_target`**(DEC-213 §1.2 兑现价单键 ·
#     买入落库时锁定、上修须显式 supersede)· 缺则退 `base_case`(= 上线前的历史行,
#     它们没有 `realize_target`;与 RR 分子同一个数,不另取)。
#     🔴 单键是本条判据的前提:目标能被追着上修的话,「承诺兑现了没有」这句话没有主语。
# matured = 到期日已过(今天 > deadline)。**未到期的不计入分母** —— 那不是「没兑现」,
#   是「还没到时候」,两者在账面上必须分开(机器①:结论 vs 缺数据)。
#
# ⚠️ **做T 腿一律排除**(`t_isolated`)—— 做飞了 3 天平掉会被记成「承诺 20 天提前兑现」,
#    把校准污染掉**而且不可观测**(账面看是「我们兑现得很快」)。#276④ 隔离契约的落地点之一。
_SQL_PROMISE_ROWS = """
SELECT d.decision_id, d.stock_code, d.decision_date, d.realize_basis,
       d.realize_window_td, d.realize_deadline,
       COALESCE(
           (d.target_prices->>'realize_target')::numeric,
           (d.target_prices->>'base_case')::numeric
       ) AS target_px,
       (SELECT max(q.high) FROM daily_quotes q
         WHERE q.code = d.stock_code
           AND q.trade_date > d.decision_date
           AND q.trade_date <= d.realize_deadline) AS max_high,
       -- DEC-289 P5(2026-10-16):到期那天一致看多仍在(锁仓 / 承接 ∧ 零失效信号)∧ 仓位仍在 = 带新确认续持
       EXISTS (
           SELECT 1 FROM stock_consensus_daily c
           WHERE c.code = d.stock_code
             AND c.trade_date = (SELECT max(c2.trade_date) FROM stock_consensus_daily c2
                                 WHERE c2.code = d.stock_code AND c2.trade_date <= d.realize_deadline)
             AND c.trade_date > d.realize_deadline - 7
             AND c.form IN ('lock', 'absorb') AND c.fail_hits = 0
       ) AND EXISTS (
           SELECT 1 FROM holdings h
           WHERE h.code = d.stock_code AND h.account_id = COALESCE(d.account_id, 'main')
             AND (h.closed_at IS NULL OR h.closed_at::date > d.realize_deadline)
       ) AS renew_confirmed
FROM decision_observations d
WHERE d.domain = 'stocks' AND d.voided_at IS NULL
  AND d.action_type IN ('buy', 'conditional_buy')
  AND d.realize_deadline IS NOT NULL AND d.realize_basis IS NOT NULL
  AND (d.t_isolated IS NOT TRUE)
  AND d.decision_date >= %(since)s
"""


def compute_promise_hit_rate(
    rows: list[dict[str, Any]], score_date: date_type, data_era: str = "all"
) -> list[dict[str, Any]]:
    """兑现承诺命中率 → `decision_winrate_strata` 行(`tn_field='promise'`)· **纯函数**.

    `data_era`(DEC-259)同 `compute_strata`:只打标签,切分由调用方按 `_split_by_era` 做。

    产两个维度的行:
    - `realize_basis`(四类催化剂各一行)—— 「靠**谁来推**的承诺兑现得更好」
    - `holding_horizon`(**窗口桶** 1-3 / 4-6 / 7-10 · DEC-214 PLAN 5.9)——
      历史的 t1/swing/core 行照存,新行落桶名

    🔴 `matured_n` = **到期日已过**的笔数(不是 t20 成熟)· `sample_n` 含未到期的
    ⇒ 两者的差就是「还在跑的承诺」,它必须看得见,不能被折进「没兑现」。
    🔴 DEC-289 P5(2026-10-16 用户拍板(略)):到期没到目标、但到期那天一致看多仍在
    (`renew_confirmed` · 锁仓 / 承接 ∧ 零失效信号 ∧ 仓位仍在)= **带新确认续持** ⇒ 不进失败分母,算「还在跑」;
    无新确认的到期未达仍记一次失败。10 天量的是入场新鲜度,不是持有多久(设计稿 §14)。
    """
    buckets: dict[tuple[str, str], list[tuple[bool, bool]]] = {}
    for r in rows:
        basis = str(r.get("realize_basis") or "")
        if not basis:
            continue
        matured = bool(r.get("realize_deadline") and r["realize_deadline"] < score_date)
        tgt, hi = r.get("target_px"), r.get("max_high")
        hit = bool(tgt is not None and hi is not None and float(hi) >= float(tgt))
        if matured and not hit and r.get("renew_confirmed") is True:
            matured = False  # DEC-289 P5 · 带新确认续持 ⇒ 不记失败(算还在跑)
        for dim, val in (
            ("realize_basis", basis),
            ("holding_horizon", window_bucket(r.get("realize_window_td")) or ""),
        ):
            if not val:
                continue
            buckets.setdefault((dim, val), []).append((matured, hit))

    out: list[dict[str, Any]] = []
    for (dim, val), pairs in sorted(buckets.items()):
        mat = [h for m, h in pairs if m]
        win_n = sum(1 for h in mat if h)
        out.append(
            {
                "score_date": score_date,
                "stratum_dim": dim,
                "stratum_value": val,
                "tn_field": "promise",
                "sample_n": len(pairs),
                "matured_n": len(mat),
                "win_n": win_n,
                # 🔴 样本不足 ⇒ `win_rate_pct=None` + `insufficient=True`(诚实缺位,不伪造)
                "win_rate_pct": (
                    round(win_n / len(mat) * 100.0, 2) if len(mat) >= MIN_SAMPLE else None
                ),
                "avg_alpha": None,  # 本窗不是 alpha 口径(它问的是「到没到目标」)
                "best_alpha": None,
                "worst_alpha": None,
                "insufficient": len(mat) < MIN_SAMPLE,
                "n_eff": None,
                "data_era": data_era,
            }
        )
    return out


def _fetch_promise_rows(lookback_days: int) -> list[dict[str, Any]]:
    """取回看窗内带兑现承诺的买入决策 · DB 错传播(L6)."""
    from datetime import timedelta

    since = today_cn() - timedelta(days=lookback_days)
    with db_session() as conn, conn.execute(_SQL_PROMISE_ROWS, {"since": since}) as cur:
        return [dict(r) for r in cur.fetchall()]


def realize_promise_hit_rate(
    *,
    score_date: date_type | None = None,
    lookback_days: int = LOOKBACK_DAYS,
    dry_run: bool = False,
) -> dict[str, Any]:
    """算兑现承诺命中率并落库 · wire `dec198.realize_hit_rate_calibration` 的消费方。

    ⚠️ **上线首月必然是 0 行** —— `realize_basis` 是 2026-08-29 才必填的,
    在此之前的决策一条都没有。**那不是本函数失效**,是样本还没产生;
    反向判据见返回值 `promise_rows`(有承诺的笔数)与 `matured_n`(已到期的笔数):
    前者 >0 而后者 =0 ⇒ 「承诺在跑,还没到期」;两者都 =0 ⇒ 「还没有人下过带承诺的注」。
    """
    sd = score_date or today_cn()
    rows = _fetch_promise_rows(lookback_days)
    strata = compute_promise_hit_rate(rows, sd, data_era="all")
    # DEC-259 · promise 窗也按纪元各算一段(读口默认 post_0917 ⇒ 不算这两段 = promise 读出来是空表)
    by_era = _split_by_era(rows)
    strata += compute_promise_hit_rate(by_era["pre_0917"], sd, data_era="pre_0917")
    strata += compute_promise_hit_rate(by_era["post_0917"], sd, data_era="post_0917")
    strata += compute_promise_hit_rate(by_era["auto_fill"], sd, data_era="auto_fill")  # DEC-332 ⑤
    written = 0 if dry_run else strata_db.upsert_strata(strata)
    stats = {
        "score_date": sd.isoformat(),
        "promise_rows": len(rows),
        "matured_n": sum(
            1 for r in rows if r.get("realize_deadline") and r["realize_deadline"] < sd
        ),
        "strata_rows": len(strata),
        "strata_written": written,
        "dry_run": dry_run,
    }
    logger.info(f"realize_promise_hit_rate · {stats}")
    return stats


def _attach_entry_context(conn: Any, rows: list[dict[str, Any]]) -> int:
    """给每行挂 `pre5_pct` / `pre20_pct` / `dist_ignition_td`(DEC-212 §1.4 · PLAN 3.14).

    🔴 **point-in-time**:按**该笔的决策日**取(不是今天)—— 用今天的 pre5 去分层等于
    拿未来的价格给过去的决策贴标签,这正是 B3-01 修 `link_role` 时治过的那个病。

    🔴 判据与桶边界**转调 `src.db.ignition`**,本模块一个阈值都不重定:
    闸(F0 chase 列 / 闸门 20 / 突破腿资格)与这把尺子必须量同一件事,
    否则周会念它的读数时,量的不是闸干的那件事(铁律 44 · DEC-226 后无到期复核)。

    取不到 K 线的行**不挂键** ⇒ 三维对它不点亮(不落行,不是落一个空行)。
    读失败只 warning:少三维好过整个 EOD 分层不产(它是新加的维,不该拖垮已有十二维)。
    """
    from src.db.ignition import load_entry_contexts

    pairs: list[tuple[str, date_type]] = []
    keys: list[tuple[str, date_type] | None] = []
    for r in rows:
        code = str(r.get("stock_code") or "")
        day = _pit_day(r.get("decision_date"))  # 决策当刻已知的最后一个数据日(不是落库日历日)
        if code and day is not None:
            pairs.append((code, day))
            keys.append((code, day))
        else:
            keys.append(None)
    if not pairs:
        return 0
    try:
        ctx = load_entry_contexts(conn, pairs)
    except Exception as e:  # noqa: BLE001 · 三维缺位不拖垮已有十二维(但降级必须看得见)
        logger.warning(
            f"winrate_strata · 点火/追高三维取数失败,本批 pre5/pre20/dist 维不点亮 · "
            f"{type(e).__name__}: {e!s:.150}"
        )
        return 0
    n = 0
    for r, k in zip(rows, keys, strict=True):
        c = ctx.get(k) if k is not None else None
        if c is None:
            continue
        r["pre5_pct"] = c.pre5_pct
        r["pre20_pct"] = c.pre20_pct
        r["dist_ignition_td"] = c.dist_ignition_td
        # DEC-262 C4 · 本轮锚的驱动源(relay = 中继重置了钟)· 进 ignition_source 维单独成桶(见 _stratum_values_for_row)
        r["ignition_driver"] = c.ignition.source if c.ignition is not None else None
        n += 1
    return n


#: #861 · 预裁行的「当晚 top-N」· 键 = 预裁幂等键 `court_prerank:<庭日>:<code>`(与 `record_decision._prerank_ref_for` 同键)
#:   只 SELECT 行、不聚合 alpha(DEC-232 守卫只禁「原表 + alpha 聚合」同串)
_SQL_PRERANK_TOP_N = """
SELECT d.idempotency_key AS k, (e->>'top_n')::int AS top_n
  FROM decisions d, jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
 WHERE d.source = 'mechanical' AND d.task_id = 'court_prerank'
   AND e->>'audit' = 'dec243_prerank' AND e->>'top_n' ~ '^[0-9]+$'
   AND d.decision_date >= (CURRENT_DATE - %(lookback)s::int - 3)
"""


def prerank_top_n_for_row(
    row: dict[str, Any], by_key: dict[str, int], by_day: dict[str, int]
) -> int | None:
    """庭行 → 它引用的那一晚的 top-N(纯函数)· 先按 (庭日, 票) 精确回连,缺则取同庭日任一预裁行的 N,再缺 ⇒ None.

    庭日 = `court_day(decision_date)`(北京 <18:00 归前一日)—— 与写口 `_prerank_ref_for` 取预裁行用的同一个日子。
    """
    if row.get("prerank_rank") is None:
        return None
    dd = row.get("decision_date")
    if not isinstance(dd, datetime) or dd.tzinfo is None:
        return None
    from src.core.time_utils import court_day

    cd = court_day(dd).isoformat()
    n = by_key.get(f"court_prerank:{cd}:{row.get('stock_code')}")
    return n if n is not None else by_day.get(cd)


def _attach_prerank_top_n(conn: Any, rows: list[dict[str, Any]], lookback_days: int) -> int:
    """#861 · 给带预裁名次的庭行挂 `prerank_top_n`(当晚 N)· 读失败只 warning(该维对这批不点亮,不回退现行 N)."""
    need = [r for r in rows if r.get("prerank_rank") is not None and r.get("prerank_top_n") is None]
    if not need:
        return 0
    try:
        with conn.execute(_SQL_PRERANK_TOP_N, {"lookback": lookback_days}) as cur:
            got = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 一维缺位不拖垮已有维(降级看得见)
        logger.warning(
            f"winrate_strata · 预裁当晚 top-N 取数失败,prerank_rank_bucket 本批不点亮 · {type(e).__name__}: {e!s:.150}"
        )
        return 0
    by_key = {str(g["k"]): int(g["top_n"]) for g in got if g.get("k")}
    by_day: dict[str, int] = {}
    for k, n in by_key.items():
        parts = k.split(":")
        if len(parts) == 3:
            by_day.setdefault(parts[1], n)
    hit = 0
    for r in need:
        top_n = prerank_top_n_for_row(r, by_key, by_day)
        if top_n is not None:
            r["prerank_top_n"] = top_n
            hit += 1
    return hit


# ══ 全盘复盘 12-03 C-4(M126 · #1395 ② ③):执行官盘中直接成交的单 ══════════════════════════════════════

#: 执行官的定时任务名(盘中作战台两场 · 机器代卖)—— 这些单的来源不是用户的自主单
DESK_TASKS: tuple[str, ...] = ("endgame_plan", "endgame_plan_am", "desk_unruled_auto_sell")
#: 买入侧动作(与机会账同一组)
_FILL_BUY_ACTIONS: tuple[str, ...] = ("buy", "add", "add_50", "add_100", "conditional_buy")
_SQL_DESK_FILLS = """
SELECT decision_id::text AS decision_id, fill_price, filled_at, basis_kind, task_id
  FROM desk_directives
 WHERE decision_id = ANY(%(ids)s::uuid[]) AND fill_status = 'filled' AND fill_price > 0
   AND action = ANY(%(acts)s)
"""
_SQL_X_EXTRA = """
SELECT decision_id::text AS decision_id, entry_open_x, t1_return_x, t5_return_x, t20_return_x
  FROM decisions WHERE decision_id = ANY(%(ids)s::uuid[])
"""


def fill_adjusted_alpha(
    alpha_x: float | None, ret_x: float | None, entry_open_x: float | None, fill_price: float | None
) -> float | None:
    """盘中直接成交的单:成本按实际成交价(纯函数 · 百分数)· 窗口终点不动(开盘入场尺的第 N 日收盘)⇒
    alpha_fill = alpha_x + (1 + ret_x/100) × (entry_open_x / fill_price − 1) × 100。
    (票收益从「入场日开盘」换成「实际成交价」· 基准窗不变 —— XXXXXX 按次日开盘 t1 N · 按成交价 N 那种差就出在这一头)
    任一缺 ⇒ None(不冒充)。失败队列(`reflections` 的 SQL)用同一个式子。"""
    try:
        a, r, o, f = float(alpha_x), float(ret_x), float(entry_open_x), float(fill_price)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if o <= 0 or f <= 0:
        return None
    return round(a + (1.0 + r / 100.0) * (o / f - 1.0) * 100.0, 4)


def apply_desk_fill_basis(conn: Any, rows: list[dict[str, Any]]) -> int:
    """就地:执行官盘中直接成交的买单 ⇒ `t{N}_alpha_x` 换成按实际成交价的版本(原值留在 `t{N}_alpha_x_open`)·
    来源 `candidate_source` 是继承来的 `user_self` 而单子不是用户坚持的 ⇒ 读成 `desk_discretion`(原值留 `candidate_source_raw`)·
    返改了几行。🔴 写口那一半(desk_act 落 candidate_source)在路 B —— 这里只在读数这一侧不把执行官的单记进人工格。"""
    ids = [str(r["decision_id"]) for r in rows if r.get("decision_id")]
    if not ids:
        return 0
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_DESK_FILLS, {"ids": ids, "acts": list(_FILL_BUY_ACTIONS)})
        fills = {str(r["decision_id"]): dict(r) for r in cur.fetchall()}
        if not fills:
            return 0
        cur.execute(_SQL_X_EXTRA, {"ids": sorted(fills)})
        extra = {str(r["decision_id"]): dict(r) for r in cur.fetchall()}
    n = 0
    for r in rows:
        f = fills.get(str(r.get("decision_id")))
        if f is None:
            continue
        x = extra.get(str(r["decision_id"])) or {}
        for tn in ("t1", "t5", "t20"):
            col = f"{tn}_alpha_x"
            r[f"{col}_open"] = r.get(col)
            r[col] = fill_adjusted_alpha(
                r.get(col), x.get(f"{tn}_return_x"), x.get("entry_open_x"), f.get("fill_price")
            )
        r["entry_basis_x"] = "desk_fill"
        if (
            str(r.get("candidate_source") or "") == "user_self"
            and str(r.get("task_id") or f.get("task_id") or "") in DESK_TASKS
            and str(f.get("basis_kind") or "") != "user_insist"
        ):
            r["candidate_source_raw"] = r["candidate_source"]
            r["candidate_source"] = "desk_discretion"
        n += 1
    return n


def _fetch_decisions(lookback_days: int) -> list[dict[str, Any]]:
    """取回看窗口内 stocks 决策 + 分层标签 · DB 错传播(L6)."""
    with db_session() as conn:
        with conn.execute(_FETCH_SQL, {"lookback": lookback_days}) as cur:
            rows = [dict(r) for r in cur.fetchall()]
        # 🔴 全盘复盘 12-03 C-4(M126 · #1395 ② ③):盘中直接成交的单主口径按实际成交价 · 执行官的单不进人工格
        apply_desk_fill_basis(conn, rows)
        # DEC-212 §1.4 · 三维常驻量尺的输入(同一个连接顺带取,不另开一趟)
        _attach_entry_context(conn, rows)
        _attach_game_state(rows)  # DEC-261 · 博弈状态两维(point-in-time)
        _attach_prerank_top_n(conn, rows, lookback_days)  # #861 · 预裁名次按当晚 N 分桶
        return rows


def _fetch_mechanical(lookback_days: int) -> list[dict[str, Any]]:
    """DEC-243 D1.3 · 机械预裁行(原表 · source='mechanical')· 只给 `mechanical_prerank` 人群 · 空表返 [] 不报错."""
    with db_session() as conn:
        with conn.execute(_FETCH_MECHANICAL_SQL, {"lookback": lookback_days}) as cur:
            rows = [dict(r) for r in cur.fetchall()]
        if rows:
            _attach_entry_context(conn, rows)
        return rows


def run_winrate_strata(
    *,
    score_date: date_type | None = None,
    lookback_days: int = LOOKBACK_DAYS,
    dry_run: bool = False,
) -> dict[str, Any]:
    """算分层胜率 + 持久化 + 回填 similar_win_rate(学习闭环证伪仪器 EOD)。

    dry_run=True 只算不写(真测/演练用)。返回统计 dict。
    纯数据 · 红线安全 · DB 错传播(scheduler 记 job_fail · L6 不裸吞)。
    """
    sd = score_date or today_cn()
    rows = _fetch_decisions(lookback_days)
    bar_idx = _trading_bar_index()
    # 🔴 DEC-259(0279 · 批 2 B1):每个人群 × 三段纪元(all / pre_0917 / post_0917)—— 读口默认 post_0917,
    #   写侧少算一段 = 那一段的读数结构性为空(与 #428「建了写口没建读口」同型,方向相反)。
    strata = _compute_strata_all_eras(rows, sd, bar_idx, population="all")
    # 🔴 **第二个人群面(0229 · `pending_work #369` · 用户 2026-09-08 拍板 A)**:
    #   PREREG-D1 / D2 / D5 立闸的依据是 **N 笔系统买入**,而 'all' 面把 observe / hold / sell
    #   全算进去 ⇒ 到期照 'all' 读会拿**两个总体**相比(现查 pre5 两桶差仅 1.6pp ≪ MDE 17.1,
    #   几乎必然裁 NOT_SUPPORTED,而那个结论测的不是立闸时的那个现象)。
    #   ⚠️ 两面**并存不替换**:'all' 是历史序列(存量 8,000+ 行的语义),不许改口径回填。
    buy_rows = [r for r in rows if str(r.get("action_type") or "") in strata_db.BUY_SIDE_ACTIONS]
    strata += _compute_strata_all_eras(buy_rows, sd, bar_idx, population="buy_side")
    # 🔴 DEC-243 D1.3 · 第三个人群 = 机械预裁行(单独取 · 与前两个人群零交集 · 只念 prerank_rank_bucket × tN 的趋势)
    mech_rows = _fetch_mechanical(lookback_days)
    # 2026-10-02 顺手治:机械行全是 observe(无方向)⇒ 缺省多头,否则该人群永远零行(见 compute_strata docstring)
    strata += _compute_strata_all_eras(
        mech_rows, sd, bar_idx, population=strata_db.MECHANICAL_POPULATION, default_direction=1
    )
    similar = compute_similar_win_rates(rows)
    similar_writable = {k: v for k, v in similar.items() if v is not None}

    written_strata = 0
    written_similar = 0
    blocked_dims: list[str] = []
    if not dry_run:
        strata, blocked_dims = filter_strata_by_db_check(strata)
        written_strata = strata_db.upsert_strata(strata)
        # 回填 similar_win_rate(COALESCE 不覆盖 LLM 已传值 · 闭环权威补缺)
        with db_session() as conn:
            for did, prob in similar_writable.items():
                written_similar += decisions_db.update_similar_win_rate(conn, did, prob)

    # 维度成熟度概览(L7 透明)
    dims_summary: dict[str, dict[str, int]] = {}
    for s in strata:
        d = dims_summary.setdefault(s["stratum_dim"], {"values": 0, "matured_rows": 0})
        d["values"] += 1
        if not s["insufficient"]:
            d["matured_rows"] += 1

    # ⭐ DEC-203 · 兑现承诺命中率(独立窗 `promise` · 与 tN 窗并行落同一张表)
    #   失败不阻断主分层(它是新加的一维,不该拖垮已有十维),但**必须留痕**。
    promise_stats: dict[str, Any]
    try:
        promise_stats = realize_promise_hit_rate(
            score_date=sd, lookback_days=lookback_days, dry_run=dry_run
        )
    except Exception as e:  # noqa: BLE001
        promise_stats = {"error": f"{type(e).__name__}: {e!s:.150}"}
        logger.error(f"realize_promise_hit_rate 失败(不阻断主分层)· {type(e).__name__}: {e}")

    stats = {
        "score_date": sd.isoformat(),
        "decisions_scanned": len(rows),
        "strata_rows": len(strata),
        "strata_written": written_strata,
        # 2026-09-23 · 非空 = 库 CHECK 落后于代码(0257 未跑)· 列出的维本轮未落行,其余照写
        "blocked_dims_by_db_check": blocked_dims,
        "promise": promise_stats,
        "similar_win_rate_candidates": len(similar_writable),
        "similar_win_rate_written": written_similar,
        "dims_summary": dims_summary,
        "dry_run": dry_run,
    }
    logger.info(f"run_winrate_strata · {stats}")
    return stats


@scheduled_job(
    trigger="cron",
    operation="winrate_strata",
    trading_day_only=True,
    hour=16,
    minute=15,  # refresh_tn_returns 16:00 回填 t_alpha 后 · 数据齐再分层
    day_of_week="mon-fri",
)
def job_winrate_strata() -> dict[str, object]:
    """每交易日 16:15 · 算分层胜率证伪仪器 + 回填 similar_win_rate(学习闭环 EOD)

    🔴 DEC-218 D5 / D9(2026-09-04):t1 熔断温度计(`risk_circuit_breaker_state` 日批)随
    三轨与 `funnel_weekly_metrics` 一并退役 —— 本 job 只算分层胜率 + 回填 similar_win_rate。
    """
    stats = run_winrate_strata()
    logger.info(f"job_winrate_strata done · {stats}")
    return stats


__all__ = [
    "LOOKBACK_DAYS",
    "MIN_SAMPLE",
    "compute_similar_win_rates",
    "compute_strata",
    "confidence_bucket",
    "entry_stage_class",
    "job_winrate_strata",
    "row_win_direction",
    "run_winrate_strata",
]
