"""sentiment_phase_daily 表 PG 访问层(DEC-163 批 3 · 情绪五相状态机 · 2026-07-12)

模块定位:
- 情绪五相(冰点 ice / 修复 repair / 发酵 ferment / 高潮 climax / 退潮 ebb)日表读写
- job_sentiment_phase_intraday(15:12)+ job_sentiment_phase_verify(20:00)双槽写
- 消费方:r4_final 下注单相位标注 / 哨兵升级条件 / endgame 兑现窗 / trigger 退潮降档 /
  regime_context_build reasons 信息性读入(不进加权)
- 跟 src/db/regime_context.py(结构 + 枚举 fail-fast)范式一致

设计取舍:
- 独立表(不扩 regime_context · 0033/0096 先例 · 语义隔离)
- Python 层 fail-fast 校验枚举(镜像 migration 0096 DB CHECK · 早抛清晰 ValueError)
- verified 槽 ON CONFLICT (date) DO UPDATE 刷新 intraday 槽行(slot 列标记最后写入者)

红线落实:
- 红线 9 · 只读 helper 返 None/[] 不抛 · 不写时段判断
- 红线 7 · 无 anthropic / openai · 纯 SQL

⚠️ DEC-163 钦定(2026-07-12 · Q4a 情绪相位调制)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-163-bet-pipeline-reform-2026-07-12.md §6
"""

from __future__ import annotations

import datetime as _dt
import decimal as _decimal
import json
from typing import Any, cast

import psycopg
from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.db.pool import db_session, transactional

logger = get_logger("db")

# ── 枚举(镜像 migration 0096 CHECK · rt 槽 0162 扩)──
PHASE_VALUES: tuple[str, ...] = ("ice", "repair", "ferment", "climax", "ebb")
SLOT_VALUES: tuple[str, ...] = ("intraday", "verified")
# DEC-199(0162)· 盘中相位粗估专用槽(10:00 / 13:30 两枪)· 三档不冒充五相:
# rt 行 phase=NULL、只有 rt_coarse(hot/normal/ice)· **只喂 t1 面**(qualifier 行 / endgame 判读),
# 五相消费方一律走下面带 _PHASE_SLOT_FILTER 的读函数,天然读不到 rt 行。
RT_SLOT_VALUES: tuple[str, ...] = ("rt1000", "rt1330")
RT_COARSE_VALUES: tuple[str, ...] = ("hot", "normal", "ice")
RT_COARSE_CN: dict[str, str] = {"hot": "过热", "normal": "正常", "ice": "冰点"}
# 五相读方的槽过滤(0162 后表里有 rt 行 · 三个读函数原按 computed_at 排序,
# 盘中会把 rt 行当「最新」返回而 phase=NULL —— 这里统一钉死)
_PHASE_SLOT_FILTER = "slot IN ('intraday','verified')"

# 中文对照(飞书卡/LLM 读数用 · 权威中文名=主档 §6)
PHASE_CN: dict[str, str] = {
    "ice": "冰点",
    "repair": "修复",
    "ferment": "发酵",
    "climax": "高潮",
    "ebb": "退潮",
}

_SELECT_COLS = (
    "date, phase, slot, limit_up_count, max_board_height, blowup_rate, "
    "yesterday_limit_premium, theme_top1_share, inputs_presence, reasons, computed_at"
)


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    """date/datetime → ISO · Decimal → float · jsonb str → 解析(防御)"""
    out: dict[str, Any] = {}
    for k, v in row.items():
        if isinstance(v, (_dt.datetime, _dt.date)) or hasattr(v, "isoformat"):
            out[k] = v.isoformat()
        elif isinstance(v, _decimal.Decimal):
            out[k] = _to_float(v)
        elif k in ("inputs_presence", "reasons") and isinstance(v, str):
            try:
                out[k] = json.loads(v)
            except (ValueError, TypeError):
                out[k] = v
        else:
            out[k] = v
    return out


# ---------- 写入 ----------


@transactional(operation="sentiment_phase_upsert")
def insert_sentiment_phase(
    conn: psycopg.Connection[Any],
    *,
    date: _dt.date,
    phase: str,
    slot: str,
    limit_up_count: int | None = None,
    max_board_height: int | None = None,
    blowup_rate: float | None = None,
    yesterday_limit_premium: float | None = None,
    theme_top1_share: float | None = None,
    inputs_presence: dict[str, Any] | None = None,
    reasons: list[Any] | None = None,
) -> None:
    """sentiment_phase_daily UPSERT · 幂等 ON CONFLICT (date, slot) DO UPDATE

    ⚠️ A22-P2-10(2026-07-23 FIX-11c · alembic 0100 配套)· 双槽**双行**留痕:
    旧 (date) 单行 ON CONFLICT 使 20:00 verified 整行覆盖 15:12 intraday → intraday 值不留痕
    (修正率 2/4 天仅日志可见 · ebb 误判降档无从审计)。改 PK (date,slot):每日两行并存 ·
    同 (date,slot) 重跑仍幂等刷新。读方(query_sentiment_phase · 批3 FIX-25)默认取 verified ·
    无则 intraday 并标 slot。
    Python 层 fail-fast 校验(镜像 DB CHECK):phase ∈ PHASE_VALUES · slot ∈ SLOT_VALUES ·
    blowup_rate/theme_top1_share ∈ [0,1](非 None 时)。
    """
    if phase not in PHASE_VALUES:
        raise ValueError(f"phase 必须 ∈ {PHASE_VALUES} · 收到 {phase!r}")
    if slot not in SLOT_VALUES:
        raise ValueError(f"slot 必须 ∈ {SLOT_VALUES} · 收到 {slot!r}")
    if blowup_rate is not None and not (0.0 <= blowup_rate <= 1.0):
        raise ValueError(f"blowup_rate 必须 ∈ [0,1] · 收到 {blowup_rate!r}")
    if theme_top1_share is not None and not (0.0 <= theme_top1_share <= 1.0):
        raise ValueError(f"theme_top1_share 必须 ∈ [0,1] · 收到 {theme_top1_share!r}")

    sql = """
        INSERT INTO sentiment_phase_daily (
            date, phase, slot, limit_up_count, max_board_height, blowup_rate,
            yesterday_limit_premium, theme_top1_share, inputs_presence, reasons, computed_at
        ) VALUES (
            %(date)s, %(phase)s, %(slot)s, %(limit_up_count)s, %(max_board_height)s,
            %(blowup_rate)s, %(yesterday_limit_premium)s, %(theme_top1_share)s,
            %(inputs_presence)s, %(reasons)s, NOW()
        )
        ON CONFLICT (date, slot) DO UPDATE SET
            phase = EXCLUDED.phase,
            limit_up_count = EXCLUDED.limit_up_count,
            max_board_height = EXCLUDED.max_board_height,
            blowup_rate = EXCLUDED.blowup_rate,
            yesterday_limit_premium = EXCLUDED.yesterday_limit_premium,
            theme_top1_share = EXCLUDED.theme_top1_share,
            inputs_presence = EXCLUDED.inputs_presence,
            reasons = EXCLUDED.reasons,
            computed_at = NOW()
    """
    conn.execute(
        sql,
        {
            "date": date,
            "phase": phase,
            "slot": slot,
            "limit_up_count": limit_up_count,
            "max_board_height": max_board_height,
            "blowup_rate": blowup_rate,
            "yesterday_limit_premium": yesterday_limit_premium,
            "theme_top1_share": theme_top1_share,
            "inputs_presence": Jsonb(inputs_presence if inputs_presence is not None else {}),
            "reasons": Jsonb(reasons if reasons is not None else []),
        },
    )


@transactional(operation="sentiment_phase_rt_upsert")
def insert_sentiment_phase_rt(
    conn: psycopg.Connection[Any],
    *,
    date: _dt.date,
    slot: str,
    rt_coarse: str,
    limit_up_count: int | None = None,
    max_board_height: int | None = None,
    inputs_presence: dict[str, Any] | None = None,
    reasons: list[Any] | None = None,
) -> None:
    """rt 槽粗估 UPSERT(DEC-199 · 0162)· phase 落 NULL —— 三档不冒充五相

    与 insert_sentiment_phase 分开写:那边校验 phase ∈ 五相(rt 行没有五相),
    这边校验 slot ∈ RT_SLOT_VALUES · rt_coarse ∈ RT_COARSE_VALUES(镜像 0162 CHECK)。
    盘中无炸板率/昨停溢价盘中版 ⇒ 这两列不收参,恒 NULL(诚实边界 · PLAN §4.5)。
    """
    if slot not in RT_SLOT_VALUES:
        raise ValueError(f"rt slot 必须 ∈ {RT_SLOT_VALUES} · 收到 {slot!r}")
    if rt_coarse not in RT_COARSE_VALUES:
        raise ValueError(f"rt_coarse 必须 ∈ {RT_COARSE_VALUES} · 收到 {rt_coarse!r}")
    conn.execute(
        """
        INSERT INTO sentiment_phase_daily (
            date, phase, slot, rt_coarse, limit_up_count, max_board_height,
            inputs_presence, reasons, computed_at
        ) VALUES (
            %(date)s, NULL, %(slot)s, %(rt_coarse)s, %(limit_up_count)s,
            %(max_board_height)s, %(inputs_presence)s, %(reasons)s, NOW()
        )
        ON CONFLICT (date, slot) DO UPDATE SET
            rt_coarse = EXCLUDED.rt_coarse,
            limit_up_count = EXCLUDED.limit_up_count,
            max_board_height = EXCLUDED.max_board_height,
            inputs_presence = EXCLUDED.inputs_presence,
            reasons = EXCLUDED.reasons,
            computed_at = NOW()
        """,
        {
            "date": date,
            "slot": slot,
            "rt_coarse": rt_coarse,
            "limit_up_count": limit_up_count,
            "max_board_height": max_board_height,
            "inputs_presence": Jsonb(inputs_presence if inputs_presence is not None else {}),
            "reasons": Jsonb(reasons if reasons is not None else []),
        },
    )


def query_latest_rt_coarse(date: _dt.date) -> dict[str, Any] | None:
    """当日最新 rt 槽粗估(t1 面唯一读口:qualifier 合成 / endgame 判读)· None = 今日未写/DB 挂"""
    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT date, slot, rt_coarse, limit_up_count, max_board_height, "
                "reasons, computed_at FROM sentiment_phase_daily "
                "WHERE date = %(date)s AND slot IN ('rt1000','rt1330') "
                "ORDER BY computed_at DESC LIMIT 1",
                {"date": date},
            ) as cur,
        ):
            row = cur.fetchone()
            if row is None:
                return None
            return _serialize_row(cast(dict, row))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"sentiment_phase.query_latest_rt_coarse failed · {type(e).__name__}: {e}")
        return None


# ---------- 只读查询(红线 9 · 返 None/[] 不抛)----------


def query_latest_sentiment_phase() -> dict[str, Any] | None:
    """最新一行(消费方读当前相位)· None = 表空 / DB 挂

    FIX-11c 双行适配:同日两槽并存后「最新」= 最新日期的最后写入槽(computed_at DESC)·
    与旧单行 last-writer-wins 语义逐位等价(盘中读到 intraday · 20:00 后读到 verified)。
    """
    try:
        with (
            db_session() as conn,
            conn.execute(
                f"SELECT {_SELECT_COLS} FROM sentiment_phase_daily "
                f"WHERE {_PHASE_SLOT_FILTER} "
                f"ORDER BY date DESC, computed_at DESC LIMIT 1"
            ) as cur,
        ):
            row = cur.fetchone()
            if row is None:
                return None
            return _serialize_row(cast(dict, row))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"sentiment_phase.query_latest failed · {type(e).__name__}: {e}")
        return None


def get_sentiment_phase(date: _dt.date) -> dict[str, Any] | None:
    """指定日行 · None = 该日无数据 / DB 挂

    FIX-11c 双行适配:优先 verified(T-1 赔率读数权威槽 · DEC-166 拍板⑦)· 无则 intraday
    (行内 slot 字段如实标 · 消费方可辨)。
    """
    try:
        with (
            db_session() as conn,
            conn.execute(
                f"SELECT {_SELECT_COLS} FROM sentiment_phase_daily "
                f"WHERE date = %(date)s AND {_PHASE_SLOT_FILTER} "
                f"ORDER BY (slot = 'verified') DESC, computed_at DESC LIMIT 1",
                {"date": date},
            ) as cur,
        ):
            row = cur.fetchone()
            if row is None:
                return None
            return _serialize_row(cast(dict, row))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"sentiment_phase.get({date}) failed · {type(e).__name__}: {e}")
        return None


def query_recent_phase_rows(before: _dt.date, limit: int = 10) -> list[dict[str, Any]]:
    """date < before 的最近 N 行(DESC)· 判定状态机的历史输入 · [] = 无历史 / DB 挂

    ⚠️ 返回原生类型(date 保持 date · Decimal 转 float)供 judge_phase 纯函数直接比较,
    不做 ISO 序列化(与 _serialize_row 的 LLM 消费口径分开)。
    FIX-11c 双行适配:DISTINCT ON (date) 每日一行 · 偏 verified(真值)无则 intraday ——
    judge 状态机的「昨日指标」历史输入必须日粒度唯一(双行混入会双计当日)。
    """
    try:
        with (
            db_session() as conn,
            conn.execute(
                f"SELECT DISTINCT ON (date) {_SELECT_COLS} FROM sentiment_phase_daily "
                f"WHERE date < %(before)s AND {_PHASE_SLOT_FILTER} "
                f"ORDER BY date DESC, (slot = 'verified') DESC, computed_at DESC "
                f"LIMIT %(limit)s",
                {"before": before, "limit": max(1, min(limit, 30))},
            ) as cur,
        ):
            rows = cur.fetchall()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"sentiment_phase.query_recent failed · {type(e).__name__}: {e}")
        return []
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        for k, v in d.items():
            if isinstance(v, _decimal.Decimal):
                d[k] = _to_float(v)
        out.append(d)
    return out


__all__ = [
    "PHASE_CN",
    "PHASE_VALUES",
    "RT_COARSE_CN",
    "RT_COARSE_VALUES",
    "RT_SLOT_VALUES",
    "SLOT_VALUES",
    "get_sentiment_phase",
    "insert_sentiment_phase",
    "insert_sentiment_phase_rt",
    "query_latest_rt_coarse",
    "query_latest_sentiment_phase",
    "query_recent_phase_rows",
]
