"""regime_context 表 PG 访问层(P3 三源合一 regime feed · DEC-091 · 2026-05-30)

模块定位:
- 三源合一 regime 上下文(breadth 战术 + four-box 战略 + 汇金代理)→ 攻防档
- regime_context_build(18:00 evening · DEC-132 §19.4 从 16:30 改 · EOD 数据齐+lhb 前)写 · r4_early_scan(次晨 03:30)链头前置读(拍板-1)
- 跟 src/db/benchmark_quotes.py(结构)+ src/db/reflections.py(校验 + JSONB)范式一致

设计取舍(防"凭感觉" · 防"提前抽象"):
- 独立表 regime_context(不混入 daily_regime 污染 breadth 单源语义 · 用户 2026-05-30 拍板)· 红线 2
- Python 层 fail-fast 校验枚举(镜像 migration 0033 DB CHECK · 早抛清晰 ValueError 不等 PG 报)
- 两融本期不接 · margin_signal 恒 None · source_presence 标缺位(红线 9 不静默 + D8.5)

红线落实:
- 红线 9 · 只读 helper 返 None 不抛 · 不写时段判断
- 红线 7 · 无 anthropic / openai · 纯 SQL

⚠️ DEC-091 钦定(2026-05-30)· 触 DEC-085 哲学层(拍板-1)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-091-winrate-p3-regime-prepend-2026-05-30.md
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

# ── 枚举(镜像 migration 0033 CHECK · 防漂移由 test_enum_constants_frozen 守护)──
STANCE_VALUES: tuple[str, ...] = ("risk_on", "neutral", "risk_off")
OFFDEF_VALUES: tuple[str, ...] = ("offensive", "balanced", "defensive")
QUADRANT_VALUES: tuple[str, ...] = ("Q1", "Q2", "Q3", "Q4")
NT_VALUES: tuple[str, ...] = ("accumulate", "neutral", "distribute")
MARGIN_VALUES: tuple[str, ...] = ("risk_on", "risk_off")

_SELECT_COLS = (
    "date, composite_stance, offensive_defensive, composite_confidence, "
    "breadth_regime, breadth_up_pct, macro_quadrant, macro_label, "
    "macro_growth_score, macro_inflation_score, national_team_signal, margin_signal, "
    "source_presence, reasons, computed_at"
)


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    """date/datetime → ISO · Decimal(breadth_up_pct)→ float · jsonb str → 解析(防御)"""
    out: dict[str, Any] = {}
    for k, v in row.items():
        if isinstance(v, (_dt.datetime, _dt.date)) or hasattr(v, "isoformat"):
            out[k] = v.isoformat()
        elif isinstance(v, _decimal.Decimal):
            out[k] = _to_float(v)
        elif k in ("source_presence", "reasons") and isinstance(v, str):
            try:
                out[k] = json.loads(v)
            except (ValueError, TypeError):
                out[k] = v
        else:
            out[k] = v
    return out


# ---------- 写入 ----------


@transactional(operation="regime_context_upsert")
def insert_regime_context(
    conn: psycopg.Connection[Any],
    *,
    date: _dt.date,
    composite_stance: str,
    offensive_defensive: str,
    composite_confidence: int,
    breadth_regime: str | None = None,
    breadth_up_pct: float | None = None,
    macro_quadrant: str | None = None,
    macro_label: str | None = None,
    macro_growth_score: int | None = None,
    macro_inflation_score: int | None = None,
    national_team_signal: str | None = None,
    margin_signal: str | None = None,
    source_presence: dict[str, Any] | None = None,
    reasons: list[Any] | None = None,
) -> None:
    """regime_context UPSERT · 幂等 ON CONFLICT (date) DO UPDATE(同日重跑安全)

    Python 层 fail-fast 校验(镜像 DB CHECK · 早抛清晰 ValueError):
    - composite_stance ∈ STANCE_VALUES
    - offensive_defensive ∈ OFFDEF_VALUES
    - composite_confidence 1-10
    - macro_quadrant None 或 ∈ QUADRANT_VALUES
    - national_team_signal None 或 ∈ NT_VALUES
    - margin_signal None 或 ∈ MARGIN_VALUES
    """
    if composite_stance not in STANCE_VALUES:
        raise ValueError(f"composite_stance 必须 ∈ {STANCE_VALUES} · 收到 {composite_stance!r}")
    if offensive_defensive not in OFFDEF_VALUES:
        raise ValueError(
            f"offensive_defensive 必须 ∈ {OFFDEF_VALUES} · 收到 {offensive_defensive!r}"
        )
    if not isinstance(composite_confidence, int) or not (1 <= composite_confidence <= 10):
        raise ValueError(f"composite_confidence 必须 1-10 整数 · 收到 {composite_confidence!r}")
    if macro_quadrant is not None and macro_quadrant not in QUADRANT_VALUES:
        raise ValueError(
            f"macro_quadrant 必须 None 或 ∈ {QUADRANT_VALUES} · 收到 {macro_quadrant!r}"
        )
    if national_team_signal is not None and national_team_signal not in NT_VALUES:
        raise ValueError(
            f"national_team_signal 必须 None 或 ∈ {NT_VALUES} · 收到 {national_team_signal!r}"
        )
    if margin_signal is not None and margin_signal not in MARGIN_VALUES:
        raise ValueError(f"margin_signal 必须 None 或 ∈ {MARGIN_VALUES} · 收到 {margin_signal!r}")

    sql = """
        INSERT INTO regime_context (
            date, composite_stance, offensive_defensive, composite_confidence,
            breadth_regime, breadth_up_pct, macro_quadrant, macro_label,
            macro_growth_score, macro_inflation_score, national_team_signal, margin_signal,
            source_presence, reasons, computed_at
        ) VALUES (
            %(date)s, %(composite_stance)s, %(offensive_defensive)s, %(composite_confidence)s,
            %(breadth_regime)s, %(breadth_up_pct)s, %(macro_quadrant)s, %(macro_label)s,
            %(macro_growth_score)s, %(macro_inflation_score)s, %(national_team_signal)s,
            %(margin_signal)s, %(source_presence)s, %(reasons)s, NOW()
        )
        ON CONFLICT (date) DO UPDATE SET
            composite_stance = EXCLUDED.composite_stance,
            offensive_defensive = EXCLUDED.offensive_defensive,
            composite_confidence = EXCLUDED.composite_confidence,
            breadth_regime = EXCLUDED.breadth_regime,
            breadth_up_pct = EXCLUDED.breadth_up_pct,
            macro_quadrant = EXCLUDED.macro_quadrant,
            macro_label = EXCLUDED.macro_label,
            macro_growth_score = EXCLUDED.macro_growth_score,
            macro_inflation_score = EXCLUDED.macro_inflation_score,
            national_team_signal = EXCLUDED.national_team_signal,
            margin_signal = EXCLUDED.margin_signal,
            source_presence = EXCLUDED.source_presence,
            reasons = EXCLUDED.reasons,
            computed_at = NOW()
    """
    conn.execute(
        sql,
        {
            "date": date,
            "composite_stance": composite_stance,
            "offensive_defensive": offensive_defensive,
            "composite_confidence": composite_confidence,
            "breadth_regime": breadth_regime,
            "breadth_up_pct": breadth_up_pct,
            "macro_quadrant": macro_quadrant,
            "macro_label": macro_label,
            "macro_growth_score": macro_growth_score,
            "macro_inflation_score": macro_inflation_score,
            "national_team_signal": national_team_signal,
            "margin_signal": margin_signal,
            "source_presence": Jsonb(source_presence if source_presence is not None else {}),
            "reasons": Jsonb(reasons if reasons is not None else []),
        },
    )


# ---------- 只读查询(红线 9 · 返 None 不抛)----------


def query_latest_regime_context() -> dict[str, Any] | None:
    """最新一行 regime_context(r4_early_scan 链头读)· None = 表空 / DB 挂"""
    try:
        with (
            db_session() as conn,
            conn.execute(
                f"SELECT {_SELECT_COLS} FROM regime_context ORDER BY date DESC LIMIT 1"
            ) as cur,
        ):
            row = cur.fetchone()
            if row is None:
                return None
            return _serialize_row(cast(dict, row))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"regime_context.query_latest failed · {type(e).__name__}: {e}")
        return None


def get_regime_context(date: _dt.date) -> dict[str, Any] | None:
    """指定日 regime_context · None = 该日无数据 / DB 挂"""
    try:
        with (
            db_session() as conn,
            conn.execute(
                f"SELECT {_SELECT_COLS} FROM regime_context WHERE date = %(date)s",
                {"date": date},
            ) as cur,
        ):
            row = cur.fetchone()
            if row is None:
                return None
            return _serialize_row(cast(dict, row))
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"regime_context.get_regime_context({date}) failed · {type(e).__name__}: {e}"
        )
        return None


def count_total() -> int:
    """regime_context 总行数(真测 verify 用)"""
    try:
        with (
            db_session() as conn,
            conn.execute("SELECT COUNT(*) AS n FROM regime_context") as cur,
        ):
            row = cur.fetchone()
            return int(cast(dict, row).get("n") or 0) if row else 0
    except Exception as e:  # noqa: BLE001
        logger.warning(f"regime_context.count_total failed · {type(e).__name__}: {e}")
        return 0


__all__ = [
    "MARGIN_VALUES",
    "NT_VALUES",
    "OFFDEF_VALUES",
    "QUADRANT_VALUES",
    "STANCE_VALUES",
    "count_total",
    "get_regime_context",
    "insert_regime_context",
    "query_latest_regime_context",
]
