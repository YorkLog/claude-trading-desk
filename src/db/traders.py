"""traders / seats 表 PG 访问层(B-3 第 2 批 · alembic 0004)

⚠️ 决策 9 钦定(2026-04-27)· 主方案附录 G 5 处名字括注疑误 + 2 网络昵称身份不明
改动需 RFC · 详见 docs/PROGRESS_TRACKER.md b3-batch2 段
处理方式:traders.name = 主方案附录 G 字面 · profile.real_name = WebSearch 实证 · meta.naming_note 诚实标
不允许凭感觉改 traders.name 为 WebSearch 实证(等用户走 RFC 修订附录 G)

模块定位:seed 数据源 src/db/_traders_seed_data(ALL_TRADERS_44 · 历史 scripts/seed_traders_55.py 已 archive)+ Skill 11/38/61/63 间接调用(经 MCP get_trader_profile)
跟 src/db/holdings.py / src/db/candidate_pool.py / src/db/actions.py 范式一致

12 维 profile JSONB schema(决策 1 钦定 · 扁平 + meta 子对象):
- 12 dimensions:basic_info / track_record / win_rate / capital_style / sector_preference /
                theme_preference / operation_timing / position_characteristic / cohort_seats /
                recent_status / behavior_pattern / risk_warning
- meta:data_quality_tag (L1/L2/L3) / schema_version / last_websearch_at / last_user_review_at /
       naming_note (主方案附录 G 名字差异 / 量化小哥等身份不明 才填)
- display_name:主方案附录 G 字面(traders.name 同步)
- real_name:WebSearch 实证真名(可空)

设计取舍(防"凭感觉" · 防"提前抽象"):
- 12 维 schema hardcode TRADER_PROFILE_SCHEMA_V1 · helper 校验
- profile JSONB 整体 upsert · 不做字段级 PATCH(seed 一次性 +用户实盘后整体改)
- seat_code = "auto_" + sha1(seat_name)[:12](0001 seats.seat_code 已 UNIQUE · 幂等)
- 红线 2 不抽象基类 · 直接复用 holdings.py / candidate_pool.py 范式

红线 9 + 哲学层第 8 条:
- 数据 0(traders 空表)→ 返回 [] · 不抛 · 不写时段判断
- get_top_tier_list 走 status='active' · status='observe'(不活跃 / 身份不明)不影响主查询

WebSearch 数据时效(feedback_websearch_recent_data_only · 跨项目铁律):
- profile 9 维实证数据严格只取 2025-04 ~ 2026-04(最近 1 年)
- 章建平 1996/2007/2006 等 15+ 年前历史不入 profile 主字段
- 北八道 2018 罚单不展开 · status='observe' + meta.naming_note 一行说明
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
from typing import Any, cast

import psycopg

from src.core.logging import get_logger
from src.db.pool import db_session, transactional

logger = get_logger("db")


# === 12 维 profile JSONB schema(决策 1 钦定)===
# 主方案附录 G + Round 2 D3 钦定 12 维(line 3382-3385)
TRADER_PROFILE_SCHEMA_V1: tuple[str, ...] = (
    "basic_info",  # 维度 1 · 基础资料(姓名 / 别名 / 主席位)
    "track_record",  # 维度 2 · 战绩(代表案例 / 类型)· 最近 1 年
    "win_rate",  # 维度 3 · 胜率(近 N 周成功率)· L1 自动 sub-batch 3+
    "capital_style",  # 维度 4 · 资金风格(超短 / 中线 / 趋势)
    "sector_preference",  # 维度 5 · 板块偏好 · L1 Action 表 group by · sub-batch 3+
    "theme_preference",  # 维度 6 · 题材方向
    "operation_timing",  # 维度 7 · 操作时点(早 / 午 / 尾盘)· L1 自动 sub-batch 3+
    "position_characteristic",  # 维度 8 · 仓位特征(轻仓 / 重仓)· L1 自动 sub-batch 3+
    "cohort_seats",  # 维度 9 · 协作席位
    "recent_status",  # 维度 10 · 近期状态(活跃 / 休眠)· L1 自动 sub-batch 3+
    "behavior_pattern",  # 维度 11 · 行为模式 · L3 待用户实盘后填
    "risk_warning",  # 维度 12 · 风险警示 · L3 待用户实盘后填
)

# meta 子对象支持的 key(决策 1 钦定)
TRADER_PROFILE_META_KEYS_V1: tuple[str, ...] = (
    "data_quality_tag",  # L1-auto / L2-websearch / L3-pending-owner-realtime
    "schema_version",  # 当前 v1
    "last_websearch_at",  # ISO 8601 · WebSearch 调研时间
    "last_user_review_at",  # ISO 8601 ·用户二审时间
    "naming_note",  # 主方案附录 G 名字差异 / 量化小哥等身份不明 · 才填
)

# 顶层 profile 支持的 key = 12 维 + meta + display_name + real_name
TRADER_PROFILE_TOP_LEVEL_KEYS_V1: tuple[str, ...] = (
    *TRADER_PROFILE_SCHEMA_V1,
    "meta",
    "display_name",  # 主方案附录 G 字面(跟 traders.name 同步)
    "real_name",
)

# tier 4 档(0001 trader_tier_enum 钦定)
VALID_TIERS_V1: tuple[str, ...] = ("top1", "tier1", "institution", "tier2_active")

# status 3 档(0001 trader_status_enum 钦定)
VALID_STATUSES_V1: tuple[str, ...] = ("active", "observe", "archive")

# data_quality_tag 3 档
VALID_DATA_QUALITY_TAGS_V1: tuple[str, ...] = (
    "L1-auto",  # Action 表自动算(本批不用 · sub-batch 3 后)
    "L2-websearch",  # WebSearch 自取 ·用户二审
    "L3-pending-owner-realtime",  # 待用户实盘后填(维度 11/12)
)


def _validate_profile_schema(profile: dict[str, Any]) -> None:
    """12 维 schema 校验(决策 3 钦定 · helper 应用层 · 非 PG CHECK)

    检查:
    - 顶层 key 都在 TRADER_PROFILE_TOP_LEVEL_KEYS_V1
    - 12 维 + meta + display_name + real_name 必须全有 key(值可空)
    - meta.data_quality_tag in VALID_DATA_QUALITY_TAGS_V1
    - meta.schema_version == "v1"

    抛 ValueError(profile 不合规)
    """
    if not isinstance(profile, dict):
        raise ValueError(f"profile must be dict · got {type(profile).__name__}")

    extra_keys = set(profile.keys()) - set(TRADER_PROFILE_TOP_LEVEL_KEYS_V1)
    if extra_keys:
        raise ValueError(
            f"profile 多余 key · 不允许 · 决策 1 钦定 = {TRADER_PROFILE_TOP_LEVEL_KEYS_V1} · "
            f"多余:{sorted(extra_keys)}"
        )

    missing_keys = set(TRADER_PROFILE_TOP_LEVEL_KEYS_V1) - set(profile.keys())
    if missing_keys:
        raise ValueError(
            f"profile 缺 key · 12 维 + meta + display_name + real_name 必须全有 · "
            f"缺:{sorted(missing_keys)}"
        )

    meta = profile.get("meta", {})
    if not isinstance(meta, dict):
        raise ValueError(f"profile.meta must be dict · got {type(meta).__name__}")

    extra_meta_keys = set(meta.keys()) - set(TRADER_PROFILE_META_KEYS_V1)
    if extra_meta_keys:
        raise ValueError(
            f"profile.meta 多余 key · 决策 1 钦定 = {TRADER_PROFILE_META_KEYS_V1} · "
            f"多余:{sorted(extra_meta_keys)}"
        )

    dq_tag = meta.get("data_quality_tag")
    if dq_tag is not None and dq_tag not in VALID_DATA_QUALITY_TAGS_V1:
        raise ValueError(
            f"profile.meta.data_quality_tag 不合法 · 钦定 = {VALID_DATA_QUALITY_TAGS_V1} · "
            f"got {dq_tag!r}"
        )

    sv = meta.get("schema_version")
    if sv is not None and sv != "v1":
        raise ValueError(f"profile.meta.schema_version 仅支持 v1 · got {sv!r}")


def _seat_code_for_name(seat_name: str) -> str:
    """seed 用 seat_code 幂等键(决策 9 子项)

    seat_code = "auto_" + sha1(seat_name)[:12] · 跟手填 seat_code 区分
    防 0001 seats.seat_code UNIQUE 冲突
    """
    if not seat_name:
        raise ValueError("seat_name 不能空")
    h = hashlib.sha1(seat_name.encode("utf-8"), usedforsecurity=False).hexdigest()[:12]
    return f"auto_{h}"


def _to_str(v: Any) -> str:
    return str(v) if v is not None else ""


def _row_to_trader(row: dict) -> dict[str, Any]:
    """traders 表一行 → dict · 跟 china_market_traders.py _row_to_trader 范式一致"""
    return {
        "trader_id": _to_str(row.get("trader_id")),
        "name": str(row.get("name") or ""),
        "tier": str(row.get("tier") or ""),
        "status": str(row.get("status") or ""),
        "primary_seat_id": _to_str(row.get("primary_seat_id")),
        "profile": row.get("profile") or {},  # JSONB → dict
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }


# ---------- 只读查询 ----------


def list_active() -> list[dict[str, Any]]:
    """所有 status='active' traders · 给 Skill 11 / Hook_39/40 用"""
    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT trader_id, name, tier, status, primary_seat_id, profile, "
                "created_at, updated_at FROM traders WHERE status = 'active' "
                "ORDER BY tier, name"
            ) as cur,
        ):
            return [_row_to_trader(cast(dict, r)) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"traders.list_active failed · {type(e).__name__}: {e}")
        return []


def list_by_tier(tier: str) -> list[dict[str, Any]]:
    """单 tier 的所有 active traders"""
    if tier not in VALID_TIERS_V1:
        return []
    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT trader_id, name, tier, status, primary_seat_id, profile, "
                "created_at, updated_at FROM traders "
                "WHERE tier = %s AND status = 'active' ORDER BY name",
                (tier,),
            ) as cur,
        ):
            return [_row_to_trader(cast(dict, r)) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"traders.list_by_tier({tier}) failed · {type(e).__name__}: {e}")
        return []


def get_by_name(name: str) -> dict[str, Any] | None:
    """按 traders.name(主方案附录 G 字面) 查 · None = 不存在"""
    if not name:
        return None
    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT trader_id, name, tier, status, primary_seat_id, profile, "
                "created_at, updated_at FROM traders WHERE name = %s",
                (name,),
            ) as cur,
        ):
            row = cur.fetchone()
            if row is None:
                return None
            return _row_to_trader(cast(dict, row))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"traders.get_by_name({name}) failed · {type(e).__name__}: {e}")
        return None


def count_by_tier_status() -> dict[str, int]:
    """各 (tier, status) 数量统计 · 给 seed dry-run + 运维查询用"""
    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT tier, status, COUNT(*) AS n FROM traders GROUP BY tier, status"
            ) as cur,
        ):
            stats: dict[str, int] = {}
            for r in cur.fetchall():
                d = cast(dict, r)
                key = f"{d.get('tier')}:{d.get('status')}"
                stats[key] = int(d.get("n") or 0)
            return stats
    except Exception as e:  # noqa: BLE001
        logger.warning(f"traders.count_by_tier_status failed · {type(e).__name__}: {e}")
        return {}


# ---------- 写入 ----------


@transactional(operation="traders_upsert_with_seat")
def upsert_with_seat(
    conn: psycopg.Connection[Any],
    *,
    name: str,
    tier: str,
    profile: dict[str, Any],
    primary_seat_name: str | None = None,
    primary_seat_aliases: list[str] | None = None,
    status: str = "active",
    force_overwrite: bool = False,
) -> str:
    """seed 脚本主入口 · UPSERT trader + seat(可选)

    幂等(决策 9):
    - force_overwrite=False · 默认 ON CONFLICT (name) DO NOTHING(已存在不动 · 防用户编辑被覆盖)
    - force_overwrite=True · ON CONFLICT (name) DO UPDATE(覆盖 profile / tier / status)

    seat 处理:
    - primary_seat_name 给 → seed seats 表(seat_code = "auto_" + sha1(seat_name)[:12])
      然后 traders.primary_seat_id FK
    - primary_seat_name 不给 → traders.primary_seat_id = NULL

    返回:trader_id(UUID 字符串)
    """
    # 校验
    if not name:
        raise ValueError("name 不允许空")
    if tier not in VALID_TIERS_V1:
        raise ValueError(f"tier 必须 in {VALID_TIERS_V1} · got {tier!r}")
    if status not in VALID_STATUSES_V1:
        raise ValueError(f"status 必须 in {VALID_STATUSES_V1} · got {status!r}")
    _validate_profile_schema(profile)

    # 1. seat upsert(可选)
    primary_seat_id: str | None = None
    if primary_seat_name:
        seat_code = _seat_code_for_name(primary_seat_name)
        aliases = primary_seat_aliases or []
        seat_sql = """
            INSERT INTO seats (seat_name, seat_code, aliases)
            VALUES (%(name)s, %(code)s, %(aliases)s)
            ON CONFLICT (seat_code) DO UPDATE SET
                seat_name = EXCLUDED.seat_name,
                aliases = EXCLUDED.aliases
            RETURNING seat_id
        """
        with conn.execute(
            seat_sql,
            {"name": primary_seat_name, "code": seat_code, "aliases": aliases},
        ) as cur:
            row = cur.fetchone()
            if row:
                primary_seat_id = str(cast(dict, row).get("seat_id"))

    # 2. trader upsert
    profile_json = json.dumps(profile, ensure_ascii=False)
    if force_overwrite:
        trader_sql = """
            INSERT INTO traders (name, tier, primary_seat_id, profile, status)
            VALUES (%(name)s, %(tier)s, %(seat_id)s, %(profile)s::jsonb, %(status)s)
            ON CONFLICT (name) DO UPDATE SET
                tier = EXCLUDED.tier,
                primary_seat_id = EXCLUDED.primary_seat_id,
                profile = EXCLUDED.profile,
                status = EXCLUDED.status,
                updated_at = now()
            RETURNING trader_id
        """
    else:
        trader_sql = """
            INSERT INTO traders (name, tier, primary_seat_id, profile, status)
            VALUES (%(name)s, %(tier)s, %(seat_id)s, %(profile)s::jsonb, %(status)s)
            ON CONFLICT (name) DO NOTHING
            RETURNING trader_id
        """
    trader_id: str
    with conn.execute(
        trader_sql,
        {
            "name": name,
            "tier": tier,
            "seat_id": primary_seat_id,
            "profile": profile_json,
            "status": status,
        },
    ) as cur:
        row = cur.fetchone()
        if row:
            trader_id = str(cast(dict, row).get("trader_id"))
        else:
            # ON CONFLICT DO NOTHING · 已存在 · 查 trader_id
            with conn.execute("SELECT trader_id FROM traders WHERE name = %s", (name,)) as cur2:
                r2 = cur2.fetchone()
                if r2 is None:
                    raise RuntimeError(f"traders 表 name={name!r} 应该已存在但找不到")
                trader_id = str(cast(dict, r2).get("trader_id"))

    # 3. 机构 tier seat.primary_trader_id 回填(institution = 单机构席位单 trader)
    # 超一线 / 一线 / 二线游资多用同一个聚集地席位 · 不回填(seat.primary_trader_id NULL)
    if primary_seat_id and tier == "institution":
        conn.execute(
            "UPDATE seats SET primary_trader_id = %s WHERE seat_id = %s "
            "AND (primary_trader_id IS NULL OR primary_trader_id = %s)",
            (trader_id, primary_seat_id, trader_id),
        )

    return trader_id


@transactional(operation="traders_update_profile_meta")
def update_profile_meta(
    conn: psycopg.Connection[Any],
    *,
    name: str,
    key: str,
    value: Any,
) -> bool:
    """部分更新 traders.profile.meta JSONB 子字段(b3-done sub-batch 4 · 决策 7)

    场景:飞书 traders55 表用户改"用户关注"复选框 → sync.py 写回 PG
        update_profile_meta(name='章建平', key='user_attention', value=False)

    实现:PostgreSQL jsonb_set(profile, '{meta,user_attention}', 'false'::jsonb)
    幂等:重复跑同 value 不变;改 value 覆盖 meta.<key>

    返回:True = 命中并改 · False = name 找不到(sync 跳过 + log)

    feedback_no_complexity_inflation:不加 PG 列 · 用 profile.meta 子字段(跟 b3-batch2 范式一致)
    红线 6 守 · schema 不动 · 防回归(铁律 11 grep DEC-040)
    """
    if not name:
        raise ValueError("name 不允许空")
    if not key:
        raise ValueError("key 不允许空")
    # value 转 JSONB 字面值字符串(json.dumps 处理 bool/int/str/list/dict 全类型)
    value_json = json.dumps(value, ensure_ascii=False)
    sql = """
        UPDATE traders
        SET profile = jsonb_set(
                COALESCE(profile, '{}'::jsonb),
                ARRAY['meta', %(key)s],
                %(value)s::jsonb,
                true  -- create_missing
            ),
            updated_at = now()
        WHERE name = %(name)s
          -- ⚠️ DEC-122 批5-6(2026-06-10 · INFRA-8)· diff 过滤:值没变不真写
          -- 旧版每 60s 无条件 jsonb_set 全量 UPDATE(~50 traders × 1440 次/天 ≈ 7.2 万行
          -- 无效 UPDATE/天 = MVCC 死行 + WAL 空转)· IS DISTINCT FROM 让 PG 只在真变更时写行 ·
          -- 返回语义同步变化:True = 真变更写入 · False = 找不到 name **或值未变**(同步层都按 skip 计)
          AND COALESCE(profile #> ARRAY['meta', %(key)s], 'null'::jsonb)
              IS DISTINCT FROM %(value)s::jsonb
        RETURNING trader_id
    """
    with conn.execute(sql, {"name": name, "key": key, "value": value_json}) as cur:
        return cur.fetchone() is not None


# ---------- 工具 ----------


def make_empty_profile_v1(
    *,
    display_name: str,
    real_name: str = "",
    data_quality_tag: str = "L2-websearch",
    naming_note: str = "",
    last_websearch_at: str | None = None,
) -> dict[str, Any]:
    """生成 v1 schema 空 profile(seed 脚本起点)

    维度 11/12(behavior_pattern / risk_warning)默认空 list · L3 待用户实盘后填
    维度 1-10 默认空 dict / list · seed 脚本部分填(WebSearch 2025-2026 实证)
    """
    iso_now = last_websearch_at or _dt.datetime.now(_dt.UTC).isoformat()
    return {
        "display_name": display_name,
        "real_name": real_name,
        "basic_info": {"name_zh": "", "aliases": [], "primary_seat": ""},
        "track_record": {"representative_cases": [], "strategy_type": ""},
        "win_rate": {"recent_n_weeks": 0, "success_rate": None, "data_source": ""},
        "capital_style": {"duration": "", "aggressiveness": None, "scale_yi": None},
        "sector_preference": {"favorite_sectors": [], "source": ""},
        "theme_preference": {"favorite_themes": [], "source": ""},
        "operation_timing": {"time_pattern": "", "source": ""},
        "position_characteristic": {"style": "", "avg_position_size": None},
        "cohort_seats": {"frequent_partners": []},
        "recent_status": {"is_active": True, "last_appearance_period": ""},
        "behavior_pattern": {"patterns": []},  # L3 · 待用户实盘后填
        "risk_warning": {"warnings": []},  # L3 · 待用户实盘后填
        "meta": {
            "data_quality_tag": data_quality_tag,
            "schema_version": "v1",
            "last_websearch_at": iso_now,
            "last_user_review_at": "",
            "naming_note": naming_note,
        },
    }


__all__ = [
    "TRADER_PROFILE_META_KEYS_V1",
    "TRADER_PROFILE_SCHEMA_V1",
    "TRADER_PROFILE_TOP_LEVEL_KEYS_V1",
    "VALID_DATA_QUALITY_TAGS_V1",
    "VALID_STATUSES_V1",
    "VALID_TIERS_V1",
    "_seat_code_for_name",
    "_validate_profile_schema",
    "count_by_tier_status",
    "get_by_name",
    "list_active",
    "list_by_tier",
    "make_empty_profile_v1",
    "upsert_with_seat",
]
