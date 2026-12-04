"""候选股池 PG 访问层(B-3 第 1 批 · L-B2-18 修复 · DEC-047 修 L-B2-27 timezone bug)

⚠️ DEC-047 钦定(2026-04-27 · 已物理删 · 2026-05-09 master_plan_v2 Step 7)· timezone 用 UTC+8(中国 A 股市场)· 不允许凭感觉改回 UTC
改动需用户当场拍板(DEC-062 钦定 · 废除 RFC + 24h)· 详见 docs/archive/master_plan_v2.md 附录 A UTC+8 时间工具迁移
历史背景:b3-batch1 用 UTC date · 跨天切换发生在北京 13 点(L-B2-27)· 本次修复

模块定位:Hook_38 真数据源 · `src/hooks/data_loaders.load_hook_38_candidate_diff` 调用入口

设计取舍(防"凭感觉" · 防"提前抽象"):
- 单表 candidate_pool · 飞书 ↔ PG 双向同步留 B-3 第 4 批(决策 2a · 路线图)
- 软删除 removed_at IS NULL = in pool(list_today / list_prior_n_days 走 IS NULL 过滤)
- source 字段对齐 Hook_38 docstring(user_self / user_friend / system / weekly_screen)
  · b3-batch3 加 'user_self'(决策 12 钦定 · 2026-04-27)·用户自选股(同花顺自选股录入)
- 跟 src/db/holdings.py 范式一致(_to_X / db_session / @transactional)
- DEC-047 D-5:_today_local() 用 UTC+8 · 修 L-B2-27 timezone bug · 已迁出到 src/core/time_utils.py:today_cn()(2026-05-09 master_plan_v2 Step 7 物理删 throttle.py)

Hook_38 数据契约:
- today_candidates: list[dict] · 今天加入的候选(code/name/industry/source)
- prior_codes: set[str] · 过去 N 天(默认 7 · 不含今天)出现过的 code 集合
- Hook 主体逻辑:today_candidates 中 code 不在 prior_codes → 新候选 → 触发 R_T1_038
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, cast

import psycopg

from src.core import time_utils as _time_utils
from src.core.logging import get_logger
from src.db.pool import db_session, transactional

logger = get_logger("db")


def _today_local() -> date:
    """今天(北京)· 每次现取 `time_utils.today_cn`(DEC-065 砍 Hook · 原 DEC-047 钦定的 UTC+8 口径).

    🔴 2026-11-23:原来是 `from … import today_cn as _today_local` —— 导入那一刻把函数对象绑在本模块上。别的用例在把
    `time_utils.today_cn` 打桩成固定日期间第一次导入本模块,假函数就永远留在这里(软删守卫拿固定日当今天 · 整批红单跑绿)。
    改成每次经模块现取,打桩还原后本模块也跟着还原。
    """
    return _time_utils.today_cn()


def _to_float(v: Any) -> float | None:
    """复用 holdings 范式 · 安全 float 转(给 list_expired_candidates 算 days_since 用)"""
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _row_to_candidate(row: dict) -> dict[str, Any]:
    """candidate_pool 表一行 → dict

    alembic 0003 Tier 3 第 2 批扩展:
    - last_catalyst_at TIMESTAMP NULL · 给 Hook_44 用(30 天无催化清退)
    - NULL 默认 · helper 用 COALESCE(last_catalyst_at, added_at) 兜底
    """
    return {
        "code": str(row.get("code") or ""),
        "name": str(row.get("name") or row.get("code") or ""),
        "industry": str(row.get("industry") or "未知"),
        "source": str(row.get("source") or "system"),
        "added_at": row.get("added_at"),
        "removed_at": row.get("removed_at"),
        "last_catalyst_at": row.get("last_catalyst_at"),  # alembic 0003 Tier 3 第 2 批
        # DEC-158 C2(0091)· active/dormant 分层(SELECT 未带此列时默认 active)
        "tracking_tier": str(row.get("tracking_tier") or "active"),
        "notes": str(row.get("notes") or ""),
    }


def _today_utc() -> date:
    """⚠️ DEC-047 修 L-B2-27 · 改用 UTC+8(_today_local · 实为 src/core/time_utils.today_cn)· 此函数保留兼容 deprecated · 不要在新代码用"""
    return _today_local()


# ---------- 只读查询 ----------


def list_today() -> list[dict[str, Any]]:
    """今天 added_at 的候选(removed_at IS NULL · 已被移出的不算)

    给 Hook_38 today_candidates · expected params 字段:code/name/industry/source
    """
    today = _today_local()  # DEC-047 修 L-B2-27 · UTC+8
    try:
        with db_session() as conn:
            sql = """
                SELECT code, name, industry, source, added_at, removed_at, notes
                FROM candidate_pool
                WHERE DATE(added_at) = %s AND removed_at IS NULL
                ORDER BY added_at DESC
            """
            with conn.execute(sql, (today,)) as cur:
                return [_row_to_candidate(cast(dict, r)) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"candidate_pool.list_today failed · {type(e).__name__}: {e}")
        return []


def list_prior_n_days(n: int = 7) -> set[str]:
    """过去 N 天 added_at 的 code 集合(不含今天 · removed_at IS NULL)

    给 Hook_38 prior_codes · 防止把已知 code 当新候选误报
    """
    if n <= 0:
        return set()
    today = _today_local()  # DEC-047 修 L-B2-27 · UTC+8
    cutoff = today - timedelta(days=n)
    try:
        with db_session() as conn:
            sql = """
                SELECT DISTINCT code
                FROM candidate_pool
                WHERE DATE(added_at) >= %s AND DATE(added_at) < %s
                  AND removed_at IS NULL
            """
            with conn.execute(sql, (cutoff, today)) as cur:
                return {str(cast(dict, r).get("code") or "") for r in cur.fetchall()}
    except Exception as e:  # noqa: BLE001
        logger.warning(f"candidate_pool.list_prior_n_days failed · {type(e).__name__}: {e}")
        return set()


def list_in_pool() -> list[dict[str, Any]]:
    """所有未移出候选池的记录(removed_at IS NULL)· 给飞书表格同步 / 运维查询用"""
    try:
        with db_session() as conn:
            sql = """
                SELECT code, name, industry, source, added_at, removed_at,
                       last_catalyst_at, tracking_tier, notes
                FROM candidate_pool
                WHERE removed_at IS NULL
                ORDER BY added_at DESC
            """
            with conn.execute(sql) as cur:
                return [_row_to_candidate(cast(dict, r)) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"candidate_pool.list_in_pool failed · {type(e).__name__}: {e}")
        return []


# ⚠️ DEC-158 C2/C3 钦定(2026-07-04 ·用户拍板 §2-8 dormant 分层替代硬清退)
# 前身 list_expired_candidates(Hook_44 · 主方案 line 1045 · 30 天硬清退)· Hook 已 DEC-065 砍 ·
# 死函数改造为 dormant 降档查询底座(C3)。30 天阈值语义保留 · 「清退」升级为「降 dormant 不删除」。
# 降档三条件(缺一不降):
# ① COALESCE(last_catalyst_at, added_at) 超 N 天(last_catalyst_at 自 C3 起由 record_decision 维护)
# ② 近 N 天 decisions 无该 code 任何决策(belt:护 C3 接通前 last_catalyst_at 恒 NULL 的存量行)
# ③ trigger_ledger 无 armed / fired 未处置行(武装中 = 等买点 · fired 未处置 = 必须有人接)
_DORMANT_ELIGIBLE_WHERE = """
    cp.removed_at IS NULL
    AND cp.tracking_tier = 'active'
    AND COALESCE(cp.last_catalyst_at, cp.added_at) < (now() - (%(days)s || ' days')::interval)
    AND NOT EXISTS (
        SELECT 1 FROM decisions d
        WHERE d.stock_code = cp.code
          AND COALESCE(d.source, '') <> 'mechanical'  -- DEC-243:机械预裁行不算「有人看过它」
          AND d.decision_date >= now() - (%(days)s || ' days')::interval
    )
    AND NOT EXISTS (
        SELECT 1 FROM trigger_ledger tl
        WHERE tl.code = cp.code
          AND (tl.status = 'armed' OR (tl.status = 'fired' AND tl.disposed_at IS NULL))
    )
"""


def list_dormant_eligible(days: int = 30) -> list[dict[str, Any]]:
    """DEC-158 C3 · dormant 降档候选查询底座(demote_stale_candidates 同款 WHERE 只读预览)

    返回 list[dict] · 含 code/name/industry/tracking_tier/days_since_catalyst/last_catalyst_at
    """
    if days <= 0:
        return []
    try:
        with db_session() as conn:
            sql = f"""
                SELECT cp.code, cp.name, cp.industry, cp.source, cp.added_at, cp.removed_at,
                       cp.last_catalyst_at, cp.tracking_tier, cp.notes,
                       EXTRACT(EPOCH FROM (now() - COALESCE(cp.last_catalyst_at, cp.added_at)))
                           / 86400.0 AS days_since_catalyst
                FROM candidate_pool cp
                WHERE {_DORMANT_ELIGIBLE_WHERE}
                ORDER BY days_since_catalyst DESC
            """
            with conn.execute(sql, {"days": str(days)}) as cur:
                rows: list[dict[str, Any]] = []
                for r in cur.fetchall():
                    d = cast(dict, r)
                    rec = _row_to_candidate(d)
                    days_since = _to_float(d.get("days_since_catalyst")) or 0.0
                    rec["days_since_catalyst"] = int(days_since)
                    rows.append(rec)
                return rows
    except Exception as e:  # noqa: BLE001
        logger.warning(f"candidate_pool.list_dormant_eligible failed · {type(e).__name__}: {e}")
        return []


@transactional(operation="candidate_pool_demote_dormant")
def demote_stale_candidates(conn: psycopg.Connection[Any], *, days: int = 30) -> list[str]:
    """DEC-158 C2 · 每日降档:30 天无催化/无新决策/无活跃触发器 → tracking_tier='dormant'

    不删除(removed_at 不动 · 脚印打分保留)· 唤醒走 promote_dormant_on_activity /
    record_decision 活动 / 再入池。返回本次降档 code 列表(job 层如实登记)。
    """
    if days <= 0:
        return []
    with conn.execute(
        f"UPDATE candidate_pool cp SET tracking_tier = 'dormant' "
        f"WHERE {_DORMANT_ELIGIBLE_WHERE} RETURNING cp.code",
        {"days": str(days)},
    ) as cur:
        return sorted(str(cast(dict, r)["code"]) for r in cur.fetchall())


@transactional(operation="candidate_pool_promote_dormant")
def promote_dormant_on_activity(
    conn: psycopg.Connection[Any],
    *,
    pct_threshold: float = 5.0,
    fire_lookback_days: int = 2,
) -> dict[str, list[str]]:
    """DEC-158 C2 · 异动唤醒:单日 |涨幅|>5% / 触发器 fire / 新 LHB → dormant 升回 active

    华正新材式错杀不可能:dormant 只是降低对账面 · 任何异动即自动回到 active 层。
    返回 {"price_move": [...], "trigger_fire": [...], "lhb": [...]}(job 层如实登记)。
    """
    promoted: dict[str, list[str]] = {"price_move": [], "trigger_fire": [], "lhb": []}

    # ① 单日 |涨幅| > pct_threshold(最近两个交易日 close 环比 · 近 10 天窗防停牌陈旧比对)
    with conn.execute(
        """
        WITH latest2 AS (
            SELECT dq.code, dq.close,
                   ROW_NUMBER() OVER (PARTITION BY dq.code ORDER BY dq.trade_date DESC) AS rn
            FROM daily_quotes dq
            JOIN candidate_pool cp ON cp.code = dq.code
                AND cp.removed_at IS NULL AND cp.tracking_tier = 'dormant'
            WHERE dq.trade_date >= CURRENT_DATE - INTERVAL '10 days'
        )
        UPDATE candidate_pool SET tracking_tier = 'active'
        WHERE code IN (
            SELECT a.code FROM latest2 a
            JOIN latest2 b ON a.code = b.code AND a.rn = 1 AND b.rn = 2
            WHERE b.close > 0 AND ABS(a.close / b.close - 1) * 100 > %(pct)s
        )
        RETURNING code
        """,
        {"pct": pct_threshold},
    ) as cur:
        promoted["price_move"] = sorted(str(cast(dict, r)["code"]) for r in cur.fetchall())

    # ② 触发器 fire(近 N 天 fired · 含未处置)
    with conn.execute(
        """
        UPDATE candidate_pool cp SET tracking_tier = 'active'
        WHERE cp.removed_at IS NULL AND cp.tracking_tier = 'dormant'
          AND EXISTS (
              SELECT 1 FROM trigger_ledger tl
              WHERE tl.code = cp.code AND tl.fired_at >= now() - make_interval(days => %(d)s)
          )
        RETURNING cp.code
        """,
        {"d": int(fire_lookback_days)},
    ) as cur:
        promoted["trigger_fire"] = sorted(str(cast(dict, r)["code"]) for r in cur.fetchall())

    # ③ 新 LHB 上榜(lhb_list 最新交易日)
    with conn.execute(
        """
        UPDATE candidate_pool cp SET tracking_tier = 'active'
        WHERE cp.removed_at IS NULL AND cp.tracking_tier = 'dormant'
          AND EXISTS (
              SELECT 1 FROM lhb_list l
              WHERE l.code = cp.code
                AND l.trade_date = (SELECT MAX(trade_date) FROM lhb_list)
          )
        RETURNING cp.code
        """,
    ) as cur:
        promoted["lhb"] = sorted(str(cast(dict, r)["code"]) for r in cur.fetchall())
    return promoted


# ---------- 写入 ----------


# ⚠️ 决策 12 钦定(2026-04-27 b3-batch3)· 加 'user_self' 类别
#用户自选股(同花顺自选股 / 自维护清单)语义 ≠ user_friend / system / weekly_screen
# 不允许凭感觉移除 'user_self' · 重大变更需用户当场拍板
# 历史背景:用户2026-04-27 给截图录入 6 持仓 + 4 自选 · 4 自选 source='user_self'
#
# DEC-085 v8 钦定(2026-05-28 · Step 9)· 加 4 v8 早期发现 source
# 重大变更需用户当场拍板 · 不允许凭感觉移除
_VALID_SOURCES = (
    # DEC-233 候选面第一项(市场主线龙头 / 卡位 / 强候选)· `#749` ① · 五层对齐 0256(2026-09-23)
    "market_mainline",
    # v1-v3 老 source
    "user_self",
    "user_friend",
    "system",
    "weekly_screen",
    # DEC-085 v8 NEW(2026-05-28 · Step 9)· 4 早期发现 source
    "r1_early",  # v8 19:30 R1 早期物理筛旁路(funnel_jobs.py)
    "sunday_briefing",  # v8 周日 19:00 周末扫底(Cowork task · Step 15)
    "narrative_radar",  # v8 22:00 跨市场早期(Cowork task · Step 15)
    "earnings_pivot",  # v8 业绩拐点(可选 source · 喂料 R4 early_scan)
    # ⚠️ DEC-112 批5.5 NEW(2026-06-03 · U4.3 拍板 key_stocks 方案 · 数据源真测推翻 tushare 扫链)
    # 周末 industry_chain_research 写 active_directions.key_stocks 沿链精选标的 → funnel r1_early 主动扫入
    # source 仅 Python 层校验(candidate_pool.source 无 DB CHECK · migration 0025 注释证)· 0 alembic
    "industry_chain",
    # ⚠️ DEC-128 NEW(2026-06-12 · A3 r1_leader 双模式)· 活跃方向 key_stocks 龙头通道(不限市值)
    # r1_leader_discovery(18:35)· 回调至 forward 甜点 OR 放量突破确认 · 写入即同步 armed_triggers
    # 五层对齐:PG ck_decisions_candidate_source(0075)+ record_decision.CandidateSourceLiteral
    # + 本枚举 + decisions.VALID_CANDIDATE_SOURCES_V1 + holdings_read.CandidateSourceLiteral
    # (test_candidate_source_alignment 守护 · N3 治本 2026-06-24 文案五层化)
    "leader_channel",
    # ⚠️ DEC-150 NEW(2026-06-24)· 盘中催化打板候选来源(account_id='intraday_catalyst' sleeve)
    # 五层对齐 + migration 0087 · evening 读候选传 exclude_sources=['intraday_catalyst'] 代码层排除
    # (N1 治本 · 不靠注释 · 见 holdings_read.list_candidate_pool_pg)防重复
    "intraday_catalyst",
    # ⚠️ DEC-158 C4 NEW(2026-07-04)· 池外脚印高分自动发现通道(early_footprint 扩围 · 治 96% 失明)
    # 当日 LHB / 大宗折溢价异常 / 股东户数环比降>5% 触发池外补算 6 源脚印 · 高分自动 watch_add
    # 五层对齐 + migration 0091(test_candidate_source_alignment 守护 12 值)
    "footprint_discovery",
)

# DEC-085 v8 钦定(2026-05-28 · Step 9)· 6 entry_stage 跟 alembic 0025 CHECK 一致
_VALID_ENTRY_STAGES = (
    "stage_1_germination",
    "stage_2_diffusion",
    "stage_3_main_rise",
    "stage_4_division",
    "stage_5_decline",
    "stage_6_recurrence",
)


def _add_raw(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    source: str,
    name: str | None = None,
    industry: str | None = None,
    notes: str | None = None,
    entry_stage: str | None = None,
    early_signals: dict[str, Any] | None = None,
    armed_triggers: list[dict[str, Any]] | None = None,
    armed_by_default: str | None = None,
    source_decision_id: str | None = None,
) -> list[int]:
    """裸版本 add · 接受外部 conn · 不 commit · 不重试 · 返本次武装落到的 trigger_id(逐腿 · 无腿 ⇒ [])

    DEC-072 加(2026-05-18)· 供 record_decision MCP 内部 dispatch 调用时共享同一 conn 实现真原子事务
    旧 public 函数 `add`(下面)保留为 thin wrapper · 旧调用方 0 改动

    DEC-085 v8 NEW(2026-05-28 · Step 9)· 加 entry_stage + early_signals 参数
    - entry_stage Optional · 若提供必 in _VALID_ENTRY_STAGES(alembic 0025 CHECK 约束)
    - early_signals dict[str, Any] · 早期信号证据包(Q1 业绩 / 研报密度 / mcap甜点 等 · ⚠️ 北向已退役 DEC-113)· JSONB

    ⚠️ DEC-158 B2 改造(2026-07-04 · 原 DEC-128 A4 整组 COALESCE 语义废除):
    - armed_triggers 不再整组写 candidate_pool.armed_triggers(旧语义 = 新传非空整组覆盖 ·
      07-03 lhb 武装被 r1_leader 抹掉实证)→ 逐条路由 `trigger_ledger.arm_from_jsonb`
      按 (code, armed_by, trigger_type) 幂等 upsert · 多武装方并存 · fired 历史永久留存。
    - candidate_pool.armed_triggers 降为镜像列(trigger_ledger.sync_mirror 唯一写方 ·
      旧读方 trigger_scan/list_candidate_pool 零改动)。
    - armed_by_default:触发器项缺 armed_by 时的兜底(调用方传 task_id · 治 unknown 13)。
    - source_decision_id:武装来源决策 UUID(台账血缘)。
    """
    if source not in _VALID_SOURCES:
        raise ValueError(f"source must be in {_VALID_SOURCES} · got {source!r}")
    if entry_stage is not None and entry_stage not in _VALID_ENTRY_STAGES:
        raise ValueError(f"entry_stage must be in {_VALID_ENTRY_STAGES} · got {entry_stage!r}")
    if armed_triggers is not None and not isinstance(armed_triggers, list):
        raise ValueError(f"armed_triggers must be list[dict] · got {type(armed_triggers).__name__}")

    import json as _json  # local import 防全局污染

    early_signals_json = _json.dumps(early_signals, ensure_ascii=False) if early_signals else None

    # DEC-158 C2/C3(2026-07-04):入池/再入池 = 催化活动 → last_catalyst_at 刷新(死字段接通)
    # + tracking_tier 唤醒 active(dormant 候选被任何 source 再发现即回对账面)
    sql = """
        INSERT INTO candidate_pool (code, name, industry, source, notes, entry_stage,
                                    early_signals, last_catalyst_at, tracking_tier)
        VALUES (%(code)s, %(name)s, %(industry)s, %(source)s, %(notes)s,
                %(entry_stage)s, %(early_signals)s::jsonb, now(), 'active')
        ON CONFLICT (code) DO UPDATE SET
            name = COALESCE(EXCLUDED.name, candidate_pool.name),
            industry = COALESCE(EXCLUDED.industry, candidate_pool.industry),
            -- DEC-085 v8 Step 25 审计修(P2)· 保护用户手工 source(user_self / user_friend)
            -- 不被后续 system / r1_early / narrative_radar 自动扫描覆盖(决策12 钦定 user_self 语义保留)
            -- DEC-128:leader_channel(18:35 行情确认)不被 19:30 industry_chain 无条件扫链降级覆盖
            -- (行情确认 > 纯血缘 · 反向 industry_chain→leader_channel 升级允许)
            source = CASE
                -- DEC-218 D9(2026-09-04):源竞赛/静音线随度量层退役 ⇒ 原「muted 源不改写活源归因」
                -- 分支删除(`source_registry` 表冻结 · 再无源会被判 muted)
                WHEN candidate_pool.source IN ('user_self', 'user_friend') THEN candidate_pool.source
                WHEN candidate_pool.source = 'leader_channel' AND EXCLUDED.source = 'industry_chain'
                    THEN candidate_pool.source
                -- DEC-150(2026-06-24):打板(intraday_catalyst)watch_add 不抢主仓既有候选 source
                -- (candidate_pool PK=code 单行 · 打板 lineage 记 decisions.candidate_source ·
                --  防 evening『WHERE source != intraday_catalyst』漏读本是主仓的候选)
                WHEN EXCLUDED.source = 'intraday_catalyst'
                    AND candidate_pool.source <> 'intraday_catalyst' THEN candidate_pool.source
                ELSE EXCLUDED.source
            END,
            notes = COALESCE(EXCLUDED.notes, candidate_pool.notes),
            entry_stage = COALESCE(EXCLUDED.entry_stage, candidate_pool.entry_stage),
            -- ⚠️ A22-P1-4 fast_track 防覆盖(2026-07-23 FIX-9):既有行 fast_track_date 命中
            -- 今日及以后(未消费窗)→ 合并写(old || new · fast_track 键存活);其余行保持
            -- DEC-085 原语义(EXCLUDED 非空整列覆盖)· 治「upsert 路径无感清除排庭标记」
            early_signals = CASE
                WHEN (candidate_pool.early_signals->>'fast_track_date') >= %(today)s
                    THEN candidate_pool.early_signals
                         || COALESCE(EXCLUDED.early_signals, '{}'::jsonb)
                ELSE COALESCE(EXCLUDED.early_signals, candidate_pool.early_signals)
            END,
            last_catalyst_at = now(),
            tracking_tier = 'active',
            removed_at = NULL,
            added_at = CASE
                WHEN candidate_pool.removed_at IS NOT NULL THEN now()
                ELSE candidate_pool.added_at
            END
    """
    conn.execute(
        sql,
        {
            "code": code,
            "name": name,
            "industry": industry,
            "source": source,
            "notes": notes,
            "entry_stage": entry_stage,
            "early_signals": early_signals_json,
            # FIX-9 · fast_track 活窗判定锚(ISO 文本字典序 = 日期序 · 免 ::date cast 毒值风险 ·
            # NULL >= text 结果 NULL → CASE 走 ELSE = 原语义)
            "today": _today_local().isoformat(),
        },
    )
    if not armed_triggers:
        return []
    # DEC-158 B2 · 逐条进台账(幂等合并)+ 镜像同步(arm_from_jsonb 内含 sync_mirror)
    from src.db import trigger_ledger as _tl

    # 逐腿 trigger_id 原样返回(2026-09-28 · 写口武装回执:腿进几条、台账落几行,调用方对账)
    return _tl.arm_from_jsonb(
        conn,
        code=code,
        triggers=armed_triggers,
        default_armed_by=armed_by_default or source,
        source_decision_id=source_decision_id,
    )


@transactional(operation="candidate_pool_add")
def add(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    source: str,
    name: str | None = None,
    industry: str | None = None,
    notes: str | None = None,
    entry_stage: str | None = None,
    early_signals: dict[str, Any] | None = None,
    armed_triggers: list[dict[str, Any]] | None = None,
) -> None:
    """加入候选池 · upsert(已存在则 reset removed_at + 更新)

    source 必须 in _VALID_SOURCES(对齐 Hook_38 docstring)
    entry_stage 可选 · 必 in _VALID_ENTRY_STAGES(alembic 0025 CHECK)
    early_signals dict · 早期信号证据包(JSONB)
    armed_triggers list[dict] · 触发条件数组(DEC-158 B2:路由 trigger_ledger 幂等合并 ·
    不再整组覆盖 · candidate_pool.armed_triggers 降为镜像列)

    DEC-072(2026-05-18)· thin wrapper · 装饰器自拿 conn 自 commit · 内部调 _add_raw
    DEC-085 v8 NEW(2026-05-28 · Step 9)· 加 entry_stage + early_signals 参数
    DEC-128 NEW(2026-06-12)· 加 armed_triggers 参数 · DEC-158 B2 改台账合并语义
    """
    _add_raw(
        conn,
        code=code,
        source=source,
        name=name,
        industry=industry,
        notes=notes,
        entry_stage=entry_stage,
        early_signals=early_signals,
        armed_triggers=armed_triggers,
    )


def _remove_raw(conn: psycopg.Connection[Any], code: str) -> None:
    """裸版本 remove · 接受外部 conn · 不 commit · 不重试

    DEC-072 加(2026-05-18)· 供 record_decision MCP 内部 dispatch 调用时共享同一 conn 实现真原子事务
    旧 public 函数 `remove`(下面)保留为 thin wrapper · 旧调用方 0 改动
    """
    _ft_row = conn.execute(
        "SELECT early_signals->>'fast_track_date' AS ftd FROM candidate_pool "
        "WHERE code = %s AND removed_at IS NULL",
        (code,),
    ).fetchone()
    _ftd_raw = (
        (_ft_row.get("ftd") if isinstance(_ft_row, dict) else _ft_row[0])
        if _ft_row is not None
        else None
    )
    if _ftd_raw:
        try:
            _ftd = date.fromisoformat(str(_ftd_raw)[:10])
        except ValueError:
            _ftd = None
        if _ftd is not None and _ftd >= _today_local():
            logger.warning(
                f"[fast_track_guard] candidate_pool 软删被拒 · code={code} · "
                f"fast_track_date={_ftd}(未消费窗)· 排庭指令保命(A22-P1-4)· "
                f"窗口过期后可正常清理"
            )
            return
    conn.execute(
        "UPDATE candidate_pool SET removed_at = now() WHERE code = %s AND removed_at IS NULL",
        (code,),
    )


@transactional(operation="candidate_pool_remove")
def remove(conn: psycopg.Connection[Any], code: str) -> None:
    """从候选池移出 · 软删 · removed_at = now()

    DEC-072(2026-05-18)· thin wrapper · 装饰器自拿 conn 自 commit · 内部调 _remove_raw
    """
    _remove_raw(conn, code)


# ---------- DEC-161 C3.2 · evening 血缘门快速通道(migration-free · early_signals JSONB) ----------
# ⚠️ DEC-161 C3.2 钦定(2026-07-11)· 重大变更需用户当场拍板
# 背景(§4 C3.2):evening 血缘门开快速通道——盘后新发现(lhb/narrative/footprint)仍不允许当日
# 买入侧(防冲动)· 但强制注入次日 r4_early_scan 深研名单(而非现在的"只允许 observe 自生自灭")。
# migration-free 落点:存进 candidate_pool.early_signals JSONB 键 fast_track_date(ISO 日期串)·
# 施工单钦定 Batch C **无 migration**(candidate_pool 无 fast_track 列)。
# ⚠️ 写路径必须 JSONB **合并**(early_signals || new)· 不能整列覆盖(_add_raw 的 COALESCE 语义会丢
# early_signals 既有键 Q1业绩/研报密度/mcap 等)。读路径 = r4_early_scan Phase 0.55 查命中今日/次日的候选。
# LLM 侧读:走既有 MCP list_candidate_pool(include_signals=True)读 early_signals.fast_track_date;
# 本 list_fast_tracked 是 DB 层等价 helper(可测底座 · 供任意消费方 / 未来 MCP 直连)。
# 详见 docs/proposals/DEC-161-PLAN-execution-conversion-overhaul-2026-07-11.md §4 C3.2


@transactional(operation="candidate_pool_mark_fast_track")
def mark_fast_track(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    fast_track_date: date,
    reason: str,
) -> dict[str, Any]:
    """DEC-161 C3.2 · 标记 code 进 fast_track(次日 r4_early_scan 深研强制注入名单).

    early_signals JSONB **合并**写入(|| 运算 · 保留既有信号键)fast_track_date(ISO 串)+
    fast_track_reason。code 不在池 → 先建极简行(source='system')再标;在池 → 合并 + 唤醒 active +
    刷 last_catalyst_at(fast_track = 催化活动)。软删过的行 reset(removed_at=NULL · added_at 重置)。

    返回 {code, fast_track_date, marked}。
    """
    if not code or not code.strip():
        raise ValueError("code 必须非空")
    if not isinstance(fast_track_date, date):
        raise ValueError(f"fast_track_date 必须是 date · 收到 {type(fast_track_date).__name__}")
    if not reason or not reason.strip():
        raise ValueError("reason 必填(快速通道注入必须给一行理由 · 反偷懒)")

    import json as _json  # local import 防全局污染(同 _add_raw 范式)

    fast_json = _json.dumps(
        {"fast_track_date": fast_track_date.isoformat(), "fast_track_reason": reason},
        ensure_ascii=False,
    )
    sql = """
        INSERT INTO candidate_pool (code, name, source, early_signals, last_catalyst_at, tracking_tier)
        VALUES (%(code)s, (SELECT name FROM stocks WHERE code = %(code)s),
                'system', %(fj)s::jsonb, now(), 'active')
        ON CONFLICT (code) DO UPDATE SET
            name = COALESCE(candidate_pool.name, EXCLUDED.name),
            early_signals = COALESCE(candidate_pool.early_signals, '{}'::jsonb) || %(fj)s::jsonb,
            last_catalyst_at = now(),
            tracking_tier = 'active',
            removed_at = NULL,
            added_at = CASE
                WHEN candidate_pool.removed_at IS NOT NULL THEN now()
                ELSE candidate_pool.added_at
            END,
            -- 🔴 2026-10-18(周会 #966):软删行被快速通道复活 = 这一次是 system 发现的 ⇒ 来源改记 system
            --    (原样保留旧来源 ⇒ 002134 / 603906 以「r1_early · 10-16 / 10-09 入池」出现,而 r1_early 写方早已停)·
            --   用户手工来源照旧保护;在池行不动来源
            source = CASE
                WHEN candidate_pool.source IN ('user_self', 'user_friend') THEN candidate_pool.source
                WHEN candidate_pool.removed_at IS NOT NULL THEN 'system'
                ELSE candidate_pool.source
            END
    """
    conn.execute(sql, {"code": code, "fj": fast_json})
    return {"code": code, "fast_track_date": fast_track_date.isoformat(), "marked": True}


def list_fast_tracked(on_date: date | None = None, horizon_days: int = 1) -> list[dict[str, Any]]:
    """DEC-161 C3.2 · 读命中窗口的 fast_track 候选(r4_early_scan Phase 0.55 深研强制注入).

    窗口 = [on_date, on_date + horizon_days](默认 on_date=today_cn · horizon_days=1 = 今日/次日)·
    容忍 evening 把 fast_track_date 盖成"次日"、r4_early_scan 次晨读到"今日"的两侧口径。
    返回 list[dict] · 含 code/name/industry + early_signals + fast_track_date/fast_track_reason。
    空/DB 错 → [](读侧薄 · 同 list_in_pool 范式)。
    """
    target = on_date or _today_local()
    hi = target + timedelta(days=max(0, int(horizon_days)))
    try:
        with db_session() as conn:
            sql = """
                SELECT code, name, industry, source, added_at, removed_at,
                       last_catalyst_at, tracking_tier, notes, early_signals,
                       early_signals->>'fast_track_date' AS fast_track_date,
                       early_signals->>'fast_track_reason' AS fast_track_reason
                FROM candidate_pool
                WHERE removed_at IS NULL
                  AND early_signals->>'fast_track_date' IS NOT NULL
                  AND (early_signals->>'fast_track_date')::date >= %(lo)s
                  AND (early_signals->>'fast_track_date')::date <= %(hi)s
                ORDER BY (early_signals->>'fast_track_date')::date ASC, added_at DESC
            """
            with conn.execute(sql, {"lo": target, "hi": hi}) as cur:
                rows: list[dict[str, Any]] = []
                for r in cur.fetchall():
                    d = cast(dict, r)
                    rec = _row_to_candidate(d)
                    rec["early_signals"] = d.get("early_signals")
                    rec["fast_track_date"] = d.get("fast_track_date")
                    rec["fast_track_reason"] = d.get("fast_track_reason")
                    rows.append(rec)
                return rows
    except Exception as e:  # noqa: BLE001
        logger.warning(f"candidate_pool.list_fast_tracked failed · {type(e).__name__}: {e}")
        return []


# ---------- DEC-128 armed_triggers(A4 observe 强制武装 + N6 盘中触发扫描) ----------


def list_armed_candidates() -> list[dict[str, Any]]:
    """所有带未触发 armed_triggers 的在池候选 · 给 trigger_scan job(盘中 5 分钟)用

    ⚠️ DEC-128 钦定(2026-06-12)· 纯 SQL 0 LLM(哲学 3)· 行数小(<100)全扫无索引
    返回 code/name/armed_triggers(原始 JSONB list · 过期/已 fired 的过滤在 job 层做 ·
    保持 DB 层薄 · 触发语义集中在 trigger_scan_job)
    """
    try:
        with db_session() as conn:
            sql = """
                SELECT cp.code, COALESCE(s.name, cp.name, cp.code) AS name, cp.armed_triggers
                FROM candidate_pool cp
                LEFT JOIN stocks s ON s.code = cp.code
                WHERE cp.removed_at IS NULL AND cp.armed_triggers IS NOT NULL
                ORDER BY cp.added_at DESC
            """
            with conn.execute(sql) as cur:
                return [
                    {
                        "code": str(cast(dict, r).get("code") or ""),
                        "name": str(cast(dict, r).get("name") or ""),
                        "armed_triggers": cast(dict, r).get("armed_triggers") or [],
                    }
                    for r in cur.fetchall()
                ]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"candidate_pool.list_armed_candidates failed · {type(e).__name__}: {e}")
        return []


# ⚠️ update_armed_triggers 已删(DEC-164 JSONB contract 收口 · 2026-07-12):
# DEC-158 B6 起 armed_triggers 降为镜像列(台账=单一真相 · sync_mirror 唯一写点)·
# 整组覆写接口会破坏镜像一致性 · 2026-07-12 真核全仓 0 生产调用方 → 按 DEC-158 预告删除。
# 镜像重建走 trigger_ledger.sync_mirror(conn, code) · 勿重新引入整组覆写。


__all__ = [
    "add",
    "demote_stale_candidates",
    "list_armed_candidates",
    "list_dormant_eligible",
    "list_fast_tracked",
    "list_in_pool",
    "list_prior_n_days",
    "list_today",
    "mark_fast_track",
    "promote_dormant_on_activity",
    "remove",
]
