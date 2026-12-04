#!/usr/bin/env python
"""接线登记表存量播种(0173/0174/0175 ·用户2026-08-29 拍板)

## 播种口径:**只播能写出真探针的**,不凑数

用户拍板的两条基调直接决定了本脚本的边界:
- **新增零容忍,存量带到期日** ⇒ 存量一律 `grandfathered` + `waiver_until`
- **「不能像以前有残留、标退役、或者数据消费方不知道」** ⇒ 每条 wire 的两端都要指名道姓

🔴 **刻意不做的:批量播 `TABLES.md` 的 🔴 行。**
那张表自己写着「打了 🔴 也**不等于该修** —— 基础设施表 / `ifind_*` 镜像表 / `_bak` 备份表 /
有意停采的表都会命中」。批量播进来 = 一次造出几十条假欠账 ⇒ 闸变噪声 ⇒ 没人再读它
⇒ **和它要治的那三个部分解药死于同一个死因**。那批要逐条裁定,归第 4 步台账批,
已落 `pending_work` 带到期日。

## 存量豁免到期日怎么定(不是拍的)

| 组 | 到期日 | 依据 |
|---|---|---|
| 本轮 v6 断线(F0 赋轨 / 孤儿队列 / deep_memo) | **+3 天** | 它们正是本轮 1~3 步要修的东西,修完自动转绿 |
| 台账接线类 | **+14 天** | 逐条要判断,归第 4 步台账批(逐批问用户) |
| `constant_registry` 无探针 | **+30 天** | 21 条要各配一个分布判据,是研究工作不是工程工作 |

到期未清 ⇒ `check_wiring_gate` 判红。**到期日不许无期**(DB CHECK 兜底)。

用法:
    uv run python scripts/seed_wiring_registry.py --dry-run
    uv run python scripts/seed_wiring_registry.py
    uv run python scripts/seed_wiring_registry.py --only <wire_id>[,<wire_id>]   # 补登单条新线(不重播存量)
"""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db.code_facts import code_fact_probe  # noqa: E402 · D 组 rule 线的标准探针模板

# ═══════════════════════════════════════════════════════════════════════
# 探针写法三条纪律(0174 实测逼出来的 · 每条都在下面的 SQL 里体现)
#   1. 窗口由 cadence 算,SQL 里用 %(win_start)s/%(win_end)s,不写字面量
#   2. 测**关联**(产出的那批有没有被消费),不测两个独立计数
#   3. 窗口式探针的反证自动派生,不手写
# ═══════════════════════════════════════════════════════════════════════

# ── A · 本轮审计查出的断线 ───────────────────────────────────────────

_A_DOSSIER_QUEUE = """
SELECT (SELECT count(*) FROM dossier_queue
          WHERE created_at::date BETWEEN %(win_start)s AND %(win_end)s) > 0 AS producer_alive,
       (SELECT count(*) FROM dossier_queue
          WHERE created_at::date BETWEEN %(win_start)s AND %(win_end)s
            AND status = 'done') > 0 AS consumer_alive,
       jsonb_build_object(
         'enqueued', (SELECT count(*) FROM dossier_queue
                       WHERE created_at::date BETWEEN %(win_start)s AND %(win_end)s),
         'of_which_done', (SELECT count(*) FROM dossier_queue
                       WHERE created_at::date BETWEEN %(win_start)s AND %(win_end)s
                         AND status = 'done'),
         'last_done_at', (SELECT max(updated_at) FROM dossier_queue WHERE status = 'done')
       ) AS detail
"""

# F0 赋轨:研究资产(档案 track_affinity)→ 非持仓票拿到 core/swing 轨
# 关联式:窗内**产出的 F0 行**里,有没有非持仓票真的拿到了 core/swing
_A_F0_TRACK = """
SELECT (SELECT count(*) FROM shortlist_daily
          WHERE trade_date BETWEEN %(win_start)s AND %(win_end)s) > 0 AS producer_alive,
       (SELECT count(*) FROM shortlist_daily
          WHERE trade_date BETWEEN %(win_start)s AND %(win_end)s
            AND track IN ('core', 'swing') AND NOT is_holding) > 0 AS consumer_alive,
       jsonb_build_object(
         'f0_rows', (SELECT count(*) FROM shortlist_daily
                      WHERE trade_date BETWEEN %(win_start)s AND %(win_end)s),
         'core_swing_nonhold', (SELECT count(*) FROM shortlist_daily
                      WHERE trade_date BETWEEN %(win_start)s AND %(win_end)s
                        AND track IN ('core','swing') AND NOT is_holding),
         'dossier_current_rows', (SELECT count(*) FROM v_dossier_l2_current)
       ) AS detail
"""

# 主线直通:active_directions.key_stocks → F0 的「主线直通」源
_A_MAINLINE_NOM = """
SELECT (SELECT count(*) FROM active_directions
          WHERE status = 'active' AND key_stocks IS NOT NULL
            AND jsonb_array_length(key_stocks) > 0) > 0 AS producer_alive,
       (SELECT count(*) FROM shortlist_daily
          WHERE trade_date BETWEEN %(win_start)s AND %(win_end)s
            AND sources LIKE '%%主线直通%%') > 0 AS consumer_alive,
       jsonb_build_object(
         'directions_with_ks', (SELECT count(*) FROM active_directions
                WHERE status='active' AND coalesce(jsonb_array_length(key_stocks),0) > 0),
         'f0_mainline_rows', (SELECT count(*) FROM shortlist_daily
                WHERE trade_date BETWEEN %(win_start)s AND %(win_end)s
                  AND sources LIKE '%%主线直通%%')
       ) AS detail
"""

# 做T 授权 → 执行留痕:窗内发出的授权里,有没有对应的做T 卡行
_A_T_GRANT = """
SELECT (SELECT count(*) FROM t_grant_daily
          WHERE grant_date BETWEEN %(win_start)s AND %(win_end)s) > 0 AS producer_alive,
       (SELECT count(*) FROM t_grant_daily g
          WHERE g.grant_date BETWEEN %(win_start)s AND %(win_end)s
            AND EXISTS (SELECT 1 FROM intraday_t_card_log l
                         WHERE l.code = g.code AND l.trade_date = g.grant_date)) > 0
         AS consumer_alive,
       jsonb_build_object(
         'grants', (SELECT count(*) FROM t_grant_daily
                     WHERE grant_date BETWEEN %(win_start)s AND %(win_end)s),
         'with_card', (SELECT count(*) FROM t_grant_daily g
                     WHERE g.grant_date BETWEEN %(win_start)s AND %(win_end)s
                       AND EXISTS (SELECT 1 FROM intraday_t_card_log l
                                    WHERE l.code = g.code AND l.trade_date = g.grant_date))
       ) AS detail
"""

# v6 的档案替代品 deep_memo:当晚下注票 → 深备忘产出
_A_DEEP_MEMO = """
SELECT (SELECT count(*) FROM decisions
          WHERE decision_date::date BETWEEN %(win_start)s AND %(win_end)s
            AND decision_class = 'candidate_verdict' AND voided_at IS NULL) > 0
         AS producer_alive,
       (SELECT count(*) FROM coverage_dossier
          WHERE dossier_type = 'deep_memo'
            AND created_at::date BETWEEN %(win_start)s AND %(win_end)s) > 0 AS consumer_alive,
       jsonb_build_object(
         'verdicts', (SELECT count(*) FROM decisions
                       WHERE decision_date::date BETWEEN %(win_start)s AND %(win_end)s
                         AND decision_class='candidate_verdict' AND voided_at IS NULL),
         'deep_memo_rows_total', (SELECT count(*) FROM coverage_dossier
                       WHERE dossier_type = 'deep_memo')
       ) AS detail
"""

# ── B · 台账接线类(SQL 可测的那几条)─────────────────────────────────

# #267 shadow_virtual_orders 零写方
_B_SHADOW_ORDERS = """
SELECT (SELECT count(*) FROM shadow_virtual_orders
          WHERE created_at::date BETWEEN %(win_start)s AND %(win_end)s) > 0 AS producer_alive,
       (SELECT count(*) FROM shadow_virtual_orders
          WHERE created_at::date BETWEEN %(win_start)s AND %(win_end)s) > 0 AS consumer_alive,
       jsonb_build_object('rows_total', (SELECT count(*) FROM shadow_virtual_orders)) AS detail
"""

# R6 主线侦察跨档台账:ICR/研判场 写 → 下一档 ICR 读 streak_evals(跨档棘轮的判据源)
# 🔴 producer/consumer 刻意**不同口径**:producer = 近窗有没有人写;
#    consumer = 有没有出现过 streak_evals >= 2 的行 —— 即**棘轮真的被喂到过**。
#    只看「表里有行」会把「每周写一批全新 concept_key、跨档永远连不上」判成健康,
#    而那恰恰是本台账失效的样子(每档都是第 1 档 = 棘轮永不触发)。
_B_SCOUT_LEDGER = """
SELECT (SELECT count(*) FROM mainline_scout_ledger
          WHERE eval_date BETWEEN %(win_start)s AND %(win_end)s) > 0 AS producer_alive,
       (SELECT count(*) FROM mainline_scout_ledger
          WHERE eval_date BETWEEN %(win_start)s AND %(win_end)s
            AND streak_evals >= 2) > 0 AS consumer_alive,
       jsonb_build_object(
         'rows_total', (SELECT count(*) FROM mainline_scout_ledger),
         'concepts', (SELECT count(DISTINCT concept_key) FROM mainline_scout_ledger),
         'max_streak', COALESCE((SELECT max(streak_evals) FROM mainline_scout_ledger), 0)
       ) AS detail
"""

# #150 可证伪声明回路:decisions 产出 → verifiable_claims 落行
_B_CLAIMS = """
SELECT (SELECT count(*) FROM decisions
          WHERE decision_date::date BETWEEN %(win_start)s AND %(win_end)s
            AND voided_at IS NULL) > 0 AS producer_alive,
       (SELECT count(*) FROM verifiable_claims
          WHERE created_at::date BETWEEN %(win_start)s AND %(win_end)s) > 0 AS consumer_alive,
       jsonb_build_object(
         'decisions', (SELECT count(*) FROM decisions
             WHERE decision_date::date BETWEEN %(win_start)s AND %(win_end)s AND voided_at IS NULL),
         'claims', (SELECT count(*) FROM verifiable_claims
             WHERE created_at::date BETWEEN %(win_start)s AND %(win_end)s)
       ) AS detail
"""

# #216 intraday_t_card_log 的读方(EOD 回填 job 有没有在跑)
#
# 🔴 **2026-09-03 口径订正(PLAN 9.8 · 铁律 46.2 ③ 口径变更)**:原判据用
#    `hypo_pnl_bp IS NOT NULL` 当 consumer_alive,而那一列**结构性地对一整类行恒空** ——
#    现查全表按 advice_side 分组:`none` **47 行 / hypo 0**、`zheng_t` 28 / 2、`dao_t` 9 / 9。
#    「今天没给做T 建议」是**最正常的一天**,而它会让这条 wire 报 dead_consumer。
#    ⇒ 那不是接线断了,是**探针把一个业务结果当成了接线信号**(判据分辨率错,不是分母错)。
#
# 🔑 真正的 consumer 是 `run_eod_fill`:它 15:50 扫 `filled_at IS NULL` 的行并写
#    `filled_at=now()`(`src/fetch/t_card_job.py` INSERT 那句)。**`filled_at` 才是「回填 job 跑过」**;
#    `hypo_pnl_bp` 是「这张卡有建议且触发了」——后者为 0 是行情,不是故障。
#    ⇒ consumer_alive 读 `filled_at`;`hypo_pnl_bp` 计数**留在 detail 里当观测量**,不当判据。
#    ⚠️ 这条 wire 要守的真需求没变:**EOD 回填 job 断了要有人知道**(那时 filled_at 才会空)。
_B_T_CARD_CONSUMER = """
SELECT (SELECT count(*) FROM intraday_t_card_log
          WHERE trade_date BETWEEN %(win_start)s AND %(win_end)s) > 0 AS producer_alive,
       (SELECT count(*) FROM intraday_t_card_log
          WHERE trade_date BETWEEN %(win_start)s AND %(win_end)s
            AND filled_at IS NOT NULL) > 0 AS consumer_alive,
       jsonb_build_object(
         'cards', (SELECT count(*) FROM intraday_t_card_log
                    WHERE trade_date BETWEEN %(win_start)s AND %(win_end)s),
         'eod_filled', (SELECT count(*) FROM intraday_t_card_log
                    WHERE trade_date BETWEEN %(win_start)s AND %(win_end)s
                      AND filled_at IS NOT NULL),
         'hypo_nonnull', (SELECT count(*) FROM intraday_t_card_log
                    WHERE trade_date BETWEEN %(win_start)s AND %(win_end)s
                      AND hypo_pnl_bp IS NOT NULL)
       ) AS detail
"""

# constant_registry 单条:登记面(producer)→ 生产探针实测绑定(consumer)· 同一行关联
_C_CONST_TMPL = """
SELECT (SELECT count(*) FROM constant_registry WHERE const_key = {key!r}) > 0 AS producer_alive,
       (SELECT count(*) FROM constant_registry
          WHERE const_key = {key!r} AND probe_json IS NOT NULL
            AND last_checked_at::date BETWEEN %(win_start)s AND %(win_end)s) > 0
         AS consumer_alive,
       jsonb_build_object('const_key', {key!r},
         'status', (SELECT status FROM constant_registry WHERE const_key = {key!r}),
         'has_probe', (SELECT probe_json IS NOT NULL FROM constant_registry
                        WHERE const_key = {key!r})) AS detail
"""


# ── D · ISSUE-0824D 补登(2026-10-12)· 庭的旧结论 → 证据包候选页 ──────────────
# 病:庭写过的证伪 / 解判条件 / 人裁章在候选面**零读方**(603267「扣非仅占归母 40.7% = 假便宜锚」躺 28 天)。
# 读方 = `evidence_pack_render._render_court_history`(近 20 交易日 · 每只候选一段 · HANDOFF §3.40)。
# 🔴 读的是人裁章 `court_ruling` + 决策证伪段,**不是** `disposed_action`(DEC-173 起纯机械章)。
# 两条线各问一件事:
#   ① 生产 → 渲染:庭在窗内有裁定行 ∧ 证据包在窗内建过 ∧ 渲染函数在(code_facts · 只证载体在)
#   ② 渲染 → spec 读法:`daily_council` spec 写了「读这一页」(铁律 36.2 放进容器 ≠ 有人消费)
_COURT_HISTORY_RENDER_FACT = "symbol:src/fetch/evidence_pack_render.py::_render_court_history"
_COURT_HISTORY_SPEC_FACT = (
    "text:cowork-projects-source/scheduled-tasks/daily_council/SKILL.md::庭对候选的旧裁定"
)

_D_COURT_HISTORY_PAGE = f"""
SELECT (SELECT count(*) FROM decisions
          WHERE task_id = 'daily_council' AND domain = 'stocks' AND voided_at IS NULL
            AND decision_class IN ('candidate_verdict', 'portfolio_action')
            AND created_at::date BETWEEN %(win_start)s AND %(win_end)s) > 0 AS producer_alive,
       (coalesce((SELECT present FROM code_facts
                   WHERE fact_key = '{_COURT_HISTORY_RENDER_FACT}'
                     AND scanned_at::date BETWEEN %(win_start)s AND %(win_end)s), false)
        AND EXISTS (SELECT 1 FROM evidence_pack_manifest
                     WHERE trade_date BETWEEN %(win_start)s AND %(win_end)s)) AS consumer_alive,
       jsonb_build_object(
         'council_rows', (SELECT count(*) FROM decisions
                WHERE task_id = 'daily_council' AND domain = 'stocks' AND voided_at IS NULL
                  AND decision_class IN ('candidate_verdict', 'portfolio_action')
                  AND created_at::date BETWEEN %(win_start)s AND %(win_end)s),
         'plan_rulings', (SELECT count(*) FROM trade_plans
                WHERE court_ruling IS NOT NULL
                  AND court_ruling_at::date BETWEEN %(win_start)s AND %(win_end)s),
         'leg_rulings', (SELECT count(*) FROM trigger_ledger
                WHERE court_ruling IS NOT NULL
                  AND court_ruling_at::date BETWEEN %(win_start)s AND %(win_end)s),
         'note', 'producer=庭窗内有裁定行 · consumer=证据包窗内建过 ∧ 渲染函数在(只证载体在 · 庭是否照读看 ② 号线)'
       ) AS detail
"""


def _wires(today: date) -> list[dict[str, Any]]:
    d3 = today + timedelta(days=3)
    d14 = today + timedelta(days=14)
    return [
        # ── D 组:ISSUE-0824D 补登(2026-10-12)· 先 grandfathered,18:15 体检探绿自动升 active ──
        {
            "wire_id": "issue0824d.court_history.candidate_page",
            "kind": "field",
            "producer_ref": (
                "decisions(task_id='daily_council')证伪段 falsification / observe_resolver / "
                "unknown_resolver / verdict_falsifier + 人裁章 trade_plans.court_ruling / "
                "trigger_ledger.court_ruling"
            ),
            "consumer_ref": _COURT_HISTORY_RENDER_FACT,
            "liveness_sql": _D_COURT_HISTORY_PAGE,
            "declared_by": "ISSUE-0824D · 2026-10-12 补读方 · HANDOFF §3.40",
            "cadence_days": 1,
            "waiver_until": d3,
            "waiver_reason": "本轮新建 · 待同批 code_facts 扫描后由 18:15 体检机械定状态",
        },
        {
            "wire_id": "issue0824d.court_history.council_spec_reads",
            "kind": "rule",
            "producer_ref": _COURT_HISTORY_RENDER_FACT,
            "consumer_ref": _COURT_HISTORY_SPEC_FACT,
            "liveness_sql": code_fact_probe(_COURT_HISTORY_RENDER_FACT, _COURT_HISTORY_SPEC_FACT),
            "declared_by": "ISSUE-0824D · 铁律 36.2(页在包里 ≠ 庭会读)· HANDOFF §3.40",
            "cadence_days": 1,
            "waiver_until": d3,
            "waiver_reason": (
                "daily_council spec 段 B 读法句待补(须含「庭对候选的旧裁定」)· 补上 + 下一次 code_facts 扫描即转绿;"
                "到期仍缺 ⇒ check_wiring_gate 判红(页在包里而庭不知道要读)"
            ),
        },
        # ── A 组:本轮 v6 断线 · 到期 +3 天(1~3 步修完即自动转绿)──────
        {
            "wire_id": "v6.dossier_queue.enqueue_vs_claim",
            "status": "retired",
            "retired_reason": "DEC-218 D2(2026-09-04 · 步 6-C):`dossier_jobs` 删除,`dossier_queue` 冻结",
            "kind": "table",
            "producer_ref": "src/fetch/dossier_jobs.py::run_dossier_requeue_stale",
            # 🔴 2026-09-03 订正:原写「claim_dossier_jobs · 现役 spec 0 个调用方」,那是
            #    DEC-203 拍板 B 之前的老话。真消费链是活的:memo_batch_trigger → deep_memo_batch
            #    → record_dossier 自动销账(105 张 queued 单的 reason 全在 L2_EVENT_REASONS 白名单内)。
            #    现在的问题**不是没有消费方,是产能** ≈1 单/晚,外加 09-01 LLM 周限额断流。
            "consumer_ref": (
                "memo_batch_trigger → deep_memo_batch → record_dossier 自动销账"
                "(消费链在役 · 瓶颈是产能不是接线 · 2026-09-03 订正)"
            ),
            "liveness_sql": _A_DOSSIER_QUEUE,
            "declared_by": "pending_work#257 · AUDIT-2026-08-29",
            "cadence_days": 1,
            "waiver_until": d3,
            "waiver_reason": "第 3 步孤儿清偿:七类事件改接 L2 触发口 + 停 5 job + 清队列",
        },
        {
            "wire_id": "v6.f0.track_from_research_asset",
            "status": "retired",
            "retired_reason": "DEC-218 D5 / D2(2026-09-04):三轨与档案家族退役,F0 不再读 `coverage_dossier.track_affinity`",
            "kind": "field",
            "producer_ref": "coverage_dossier.track_affinity(v_dossier_l2_current)",
            "consumer_ref": "src/fetch/evidence_pack_render.py::tracks_for → shortlist_daily.track",
            "liveness_sql": _A_F0_TRACK,
            "declared_by": "AUDIT-2026-08-29 F0 赋轨归零",
            "cadence_days": 1,
            "waiver_until": d3,
            "waiver_reason": "第 1/2 步:轨降为 T 派生标签 + F0 删 track 列改摆兑现线索",
        },
        {
            "wire_id": "v6.f0.mainline_nomination",
            "kind": "table",
            "producer_ref": "active_directions.key_stocks(每日研判场写)",
            "consumer_ref": "shortlist_daily.sources 含「主线直通」",
            "liveness_sql": _A_MAINLINE_NOM,
            "declared_by": "AUDIT-2026-08-29 §1.35",
            "cadence_days": 1,
        },
        {
            "wire_id": "v6.t_grant.execution_trace",
            "status": "retired",
            "retired_reason": "DEC-218 D5(2026-09-04 · 步 6-A):做T 固定价格子系统删除,`t_grant_daily` 冻结(§4.6)",
            "kind": "table",
            "producer_ref": "t_grant_daily(裁决庭 S6 段逐持仓授权)",
            "consumer_ref": "intraday_t_card_log(做T 卡逐票留痕)",
            "liveness_sql": _A_T_GRANT,
            "declared_by": "AUDIT-2026-08-29 做T 隔离契约",
            "cadence_days": 1,
            "waiver_until": d14,
            "waiver_reason": "做T 挂母单隔离规则待落(第 1 步顺带):做T 盈亏不进母单兑现命中率",
        },
        {
            "wire_id": "v6.deep_memo.production",
            "status": "retired",
            "retired_reason": "DEC-218 D2(2026-09-04 · 步 6-C · pending_work#360):深备忘批与档案家族退役,`coverage_dossier` 冻结",
            "kind": "table",
            "producer_ref": "daily_council 当晚下注票名单",
            "consumer_ref": "coverage_dossier(dossier_type='deep_memo')· record_dossier 写口",
            "liveness_sql": _A_DEEP_MEMO,
            "declared_by": "pending_work#275 · DEC-202 档案替代品",
            "cadence_days": 1,
            "waiver_until": d3,
            "waiver_reason": "第 2 步:档案三层 L2 五个触发口(deep_memo 是其中第⑤口)",
        },
        # ── B 组:台账接线类 · 到期 +14 天(归第 4 步逐批问用户)──────
        {
            "wire_id": "ledger.267.shadow_virtual_orders_writer",
            "status": "retired",
            "retired_reason": "DEC-218 D9(2026-09-04 · 步 6-B):影子仓退役,`shadow_nav` 删除,四张影子表冻结",
            "kind": "table",
            "producer_ref": "(无写方 · v6 切换夜全表扫出)",
            "consumer_ref": "src/fetch/shadow_nav.py 影子净值",
            "liveness_sql": _B_SHADOW_ORDERS,
            "declared_by": "pending_work#267",
            "cadence_days": 1,
            "waiver_until": d14,
            "waiver_reason": "第 4 步台账批逐条裁定(建写方 / 退役并写清依据)",
        },
        {
            # 🔴 2026-08-30 补登 —— 它此前**在 wiring_registry 里一行都没有**,
            # 接线闸从来没看过它。而表 2026-08-27 就建了、两份现役 spec 已在引用它,
            # 写口却拖到 08-30 才补上(只登记在 INTERFACES.md = 非任何检查器扫描面)。
            # ⇒ 「新表 + 新写口」这一批的登记面漏了,这是那个漏的补丁。
            "wire_id": "ledger.284.mainline_scout_ratchet",
            "kind": "table",
            "producer_ref": (
                "industry_chain_research / mainline_review 逐概念裁定 · "
                "record_scout_eval 写口(2026-08-30 上线)"
            ),
            "consumer_ref": (
                "下一档 ICR 读 streak_evals 走跨档棘轮 · "
                "mainline_review 读 verdict='promote' 未立项行"
            ),
            "liveness_sql": _B_SCOUT_LEDGER,
            "declared_by": "v6 遗留补件 · AFTER-RESTART §7-6",
            "cadence_days": 7,  # 周频(ICR 周日档)· 不能按日判死
            "waiver_until": d14,
            "waiver_reason": (
                "首档写入后至少要再等一个周日档才可能出现 streak>=2 ⇒ "
                "consumer_alive 在两个周日档之前必然 False,不是坏"
            ),
        },
        {
            "wire_id": "ledger.150.falsification_claims_loop",
            "status": "retired",
            "retired_reason": "DEC-218 D9(2026-09-04 · 步 6-B):可证伪声明回路退役,`verifiable_claims` 冻结",
            "kind": "table",
            "producer_ref": "decisions(record_decision 写 falsification)",
            "consumer_ref": "verifiable_claims(可证伪声明回路)",
            "liveness_sql": _B_CLAIMS,
            "declared_by": "pending_work#150",
            "cadence_days": 1,
            "waiver_until": d14,
            "waiver_reason": "第 4 步台账批:claims_health 回路填充率(曾 0/44)",
        },
        {
            "wire_id": "ledger.216.t_card_log_consumer",
            "status": "retired",
            "retired_reason": "DEC-218 D5(2026-09-04 · 步 6-A):`t_card_eod_fill` 与 `intraday_t_card_log` 读方删除,表冻结",
            "kind": "field",
            "producer_ref": "src/fetch/t_card_job.py 做T 卡逐票落行",
            "consumer_ref": (
                "run_eod_fill 15:50 回填 → intraday_t_card_log.filled_at"
                "(hypo_pnl_bp 只是其中「有建议且触发」那一档 · 2026-09-03 口径订正)"
            ),
            "liveness_sql": _B_T_CARD_CONSUMER,
            "declared_by": "pending_work#216",
            "cadence_days": 1,
            "waiver_until": d14,
            "waiver_reason": "第 4 步台账批:读方是否只有它自己的回填 job",
        },
    ]


def _const_wires(conn: Any, today: date) -> list[dict[str, Any]]:
    """`constant_registry` 里 `no_probe` 的每条各成一条 wire(登记面 → 实测绑定)."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT const_key, module FROM constant_registry "
            "WHERE status = 'no_probe' ORDER BY const_key"
        )
        rows = [dict(r) for r in cur.fetchall()]
    due = today + timedelta(days=30)
    return [
        {
            "wire_id": f"const.{r['const_key']}",
            "kind": "field",
            "producer_ref": f"constant_registry.{r['const_key']}(登记面 · {r['module']})",
            "consumer_ref": "constant_registry.probe_json(生产探针实测绑定)",
            "liveness_sql": _C_CONST_TMPL.format(key=str(r["const_key"])),
            "declared_by": "pending_work#154 · constant_registry no_probe",
            "cadence_days": 5,
            "waiver_until": due,
            "waiver_reason": "21 条常量各需一个分布判据 —— 研究工作,归常量专项",
        }
        for r in rows
    ]


def _only_ids(argv: list[str]) -> set[str] | None:
    """`--only a,b` ⇒ 只播这几条(补登单条新线时用 · 不重播存量、不重置别的线的豁免到期日)."""
    if "--only" not in argv:
        return None
    i = argv.index("--only")
    raw = argv[i + 1] if i + 1 < len(argv) else ""
    ids = {x.strip() for x in raw.split(",") if x.strip()}
    if not ids:
        raise SystemExit("--only 后面要跟 wire_id(逗号分隔)")
    return ids


_KNOWN_FLAGS = ("--dry-run", "--only")


def _argv_error(argv: list[str]) -> str | None:
    """未知参数 ⇒ 返错误文案(纯函数).

    🔴 2026-10-12 实证:`--help` 不在认得的参数里,脚本照常走**全量播种**(写库)——
    想看帮助的人反而把 78 条常量线一次播进了生产。写库脚本对认不出的参数一律拒跑,不猜意图。
    """
    rest = argv[1:]
    for i, a in enumerate(rest):
        if a in _KNOWN_FLAGS:
            continue
        if i > 0 and rest[i - 1] == "--only":
            continue  # `--only` 的取值
        return f"认不出的参数 {a!r}(只认 {', '.join(_KNOWN_FLAGS)})"
    return None


def main() -> int:
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(__doc__)
        return 0
    err = _argv_error(sys.argv)
    if err:
        print(f"🔴 {err} · 不写库 · 看用法:--help")
        return 2
    dry = "--dry-run" in sys.argv
    only = _only_ids(sys.argv)
    today = date.today()
    from src.db.code_facts import scan_code_facts
    from src.db.pool import db_session
    from src.db.wiring import WiringContractError, read_summary, upsert_wire

    with db_session() as conn:
        if only is not None:
            specs = [s for s in _wires(today) if s["wire_id"] in only]
            missing = only - {s["wire_id"] for s in specs}
            if missing:
                print(f"🔴 `_wires()` 里找不到 {sorted(missing)}")
                return 2
        else:
            specs = _wires(today) + _const_wires(conn, today)
        print(f"[seed] 待播 {len(specs)} 条 wire · dry_run={dry}")
        if dry:
            for s in specs:
                print(f"  - {s['wire_id']}({s['kind']})· 到期 {s.get('waiver_until', '—')}")
            return 0
        ok = fail = 0
        for s in specs:
            try:
                # 🔴 存量一律先按 grandfathered 意图落 —— 探针若当场就绿,
                #    upsert_wire 会自动把它升成 active 并清掉豁免(少一条到期日要盯)
                _retired = s.get("status") == "retired"
                got = upsert_wire(
                    conn,
                    status="retired"
                    if _retired
                    else ("grandfathered" if s.get("waiver_until") else None),
                    today=today,
                    **{
                        k: v
                        for k, v in s.items()
                        if k != "status"
                        and not (_retired and k in ("waiver_until", "waiver_reason"))
                    },
                )
                print(f"  ✓ {got['wire_id']} → {got['status']}")
                ok += 1
            except WiringContractError as e:
                print(f"  ✗ {s['wire_id']} · {e!s:.200}")
                fail += 1
        facts = scan_code_facts(conn)
        print(f"[seed] 代码事实扫描:{facts['present']}/{facts['n']} 在位")
        summary = read_summary(conn, today=today)
        print(f"[seed] 落库 {ok} 成功 / {fail} 失败 · 当前分布 {summary['counts']}")
        print(f"[seed] 违规 {summary['violation_n']} 条 · 最近到期 {summary['next_waiver_due']}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
