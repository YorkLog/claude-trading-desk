"""early_footprint_scores 表 PG 访问层(DEC-109 Phase 1c · 2026-06-02)

模块定位:
- 观察层(candidate_pool active)EOD 吸筹/领先脚印分(漏斗2 Phase 3 在 active 方向内按分选股)
- 跟 src/db/active_directions.py(独立表 · 无 view)范式一致 · 差异:打分 job(纯 SQL)写多行 · 读多行排序

设计取舍(防"凭感觉" · 防"提前抽象"):
- 独立表 early_footprint_scores(无 view · 铁律33 不适用)· 红线 2
- (score_date, code) PK · upsert 幂等(同日重跑打分安全)· bulk 单事务写
- Python 层 fail-fast 校验(镜像 migration 0037 DB CHECK:coverage 0-6 / composite≥0)

红线落实:
- 读 helper:空表 → [] / None(自然)· **DB 错传播让 MCP 工具 wrap ToolError**(L6 不裸返 [])
  ⚠️ 镜像 active_directions:唯一读消费者 = MCP query_early_footprint(query_intraday L6 黄金范式抛 ToolError)
- 红线 7 · 无 anthropic / openai · 纯 SQL

⚠️ DEC-109 Phase 1c 钦定(2026-06-02)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-109-*.md
"""

from __future__ import annotations

import datetime as _dt
import decimal as _decimal
import json
from typing import Any, cast

from psycopg.types.json import Jsonb

from src.db.pool import db_session

_JSONB_COLS = ("signals", "signals_volume_contraction")
# ⚠️ DEC-154 钦定(2026-06-25 · 用户拍板)· 有界扫描三件套 · 精瘦默认 + 按需 include_signals
# 重大变更需用户当场拍板 · 详见 docs/decisions/DEC-154-*.md · 不允许凭感觉改回默认全量
_SCALAR_COLS = (
    "score_date, code, composite_score, coverage_count, consensus_present, source, computed_at"
)
# full = 含 signals 整包(6 子信号)· get_score 详取 / include_signals=True 用
_SELECT_COLS_FULL = _SCALAR_COLS + ", signals"
# lean = 默认精瘦:砍 signals 整包,仅内联 volume_contraction 单维
# (SOFT_GATES §3.7 逐票价格分叉闸是例行门 · DEC-154 字段依赖证据保留此单维)
_SELECT_COLS_LEAN = _SCALAR_COLS + ", signals -> 'volume_contraction' AS signals_volume_contraction"
# 向后兼容别名(老引用 get_score 等走 full)
_SELECT_COLS = _SELECT_COLS_FULL


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    """date/datetime → ISO · Decimal(composite_score)→ float · jsonb str → 解析(防御)"""
    out: dict[str, Any] = {}
    for k, v in row.items():
        if isinstance(v, (_dt.datetime, _dt.date)) or hasattr(v, "isoformat"):
            out[k] = v.isoformat()
        elif isinstance(v, _decimal.Decimal):
            out[k] = _to_float(v)
        elif k in _JSONB_COLS and isinstance(v, str):
            try:
                out[k] = json.loads(v)
            except (ValueError, TypeError):
                out[k] = v
        else:
            out[k] = v
    return out


# ---------- 写入(打分 job bulk upsert · 单事务 · 同日幂等)----------


def upsert_scores(rows: list[dict[str, Any]]) -> int:
    """bulk upsert 一批脚印分 · ON CONFLICT (score_date, code) DO UPDATE(同日重跑幂等)

    每行 dict 必含:score_date(date)/ code / composite_score / coverage_count / consensus_present
    可选:signals(dict)/ source。

    Python 层 fail-fast(镜像 0037 DB CHECK · 早抛清晰 ValueError):
    - code 非空 · coverage_count ∈ [0,6] · composite_score ≥ 0

    空 list → 返 0(不开连接)。返回写入行数。
    """
    if not rows:
        return 0

    sql = """
        INSERT INTO early_footprint_scores
            (score_date, code, composite_score, signals, coverage_count,
             consensus_present, source, computed_at)
        VALUES (%(score_date)s, %(code)s, %(composite_score)s, %(signals)s,
                %(coverage_count)s, %(consensus_present)s, %(source)s, NOW())
        ON CONFLICT (score_date, code) DO UPDATE SET
            composite_score = EXCLUDED.composite_score,
            signals = EXCLUDED.signals,
            coverage_count = EXCLUDED.coverage_count,
            consensus_present = EXCLUDED.consensus_present,
            source = EXCLUDED.source,
            computed_at = NOW()
    """
    written = 0
    with db_session() as conn:
        for r in rows:
            code = str(r.get("code") or "")
            if not code:
                raise ValueError("early_footprint_scores upsert: code 必须非空")
            coverage = int(r.get("coverage_count") or 0)
            if not (0 <= coverage <= 6):
                raise ValueError(f"coverage_count 必须 ∈ [0,6] · 收到 {coverage!r}")
            composite = float(r.get("composite_score") or 0.0)
            if composite < 0:
                raise ValueError(f"composite_score 必须 ≥ 0 · 收到 {composite!r}")
            signals = r.get("signals")
            conn.execute(
                sql,
                {
                    "score_date": r["score_date"],
                    "code": code,
                    "composite_score": composite,
                    "signals": Jsonb(signals) if signals is not None else None,
                    "coverage_count": coverage,
                    "consensus_present": bool(r.get("consensus_present", False)),
                    "source": str(r.get("source") or "early_footprint_scoring"),
                },
            )
            written += 1
    return written


# ---------- 只读查询(空表 → [] / None · DB 错传播 · MCP 工具 wrap ToolError L6)----------


def query_early_footprint(
    code: str | None = None,
    score_date: _dt.date | None = None,
    min_score: float | None = None,
    limit: int | None = 50,
    include_signals: bool = False,
) -> list[dict[str, Any]]:
    """脚印分查询 · composite_score 倒序(漏斗2 排序锚)。

    - score_date=None → 取最新一批(MAX(score_date)· 全码同 EOD 打分)
    - code → 过滤单码 · min_score → composite_score ≥ 阈值
    - limit(DEC-154)→ 默认 top-50(按 composite_score DESC 截断取头部 · clamp [1,200])·
      None = 不限(逃生门 · 谨慎用)
    - include_signals(DEC-154)→ False(默认)精瘦:砍 signals 整包,仅留 volume_contraction 单维;
      True 返完整 6 子信号 · 逐信号方向钻取(DEC-123)走 include_signals=True 或 get_score(code)。
    空表自然返 [] · DB 错**传播**(MCP 工具 wrap MCPServerError · L6 不裸返 []伪造"无信号")。
    """
    where = [
        "score_date = COALESCE("
        "%(score_date)s, (SELECT MAX(score_date) FROM early_footprint_scores))"
    ]
    params: dict[str, Any] = {"score_date": score_date}
    if code:
        where.append("code = %(code)s")
        params["code"] = code
    if min_score is not None:
        where.append("composite_score >= %(min_score)s")
        params["min_score"] = float(min_score)
    select_cols = _SELECT_COLS_FULL if include_signals else _SELECT_COLS_LEAN
    sql = (
        f"SELECT {select_cols} FROM early_footprint_scores "
        f"WHERE {' AND '.join(where)} "
        "ORDER BY composite_score DESC, code"
    )
    if limit is not None:
        sql += " LIMIT %(limit)s"
        params["limit"] = max(1, min(int(limit), 200))
    with db_session() as conn, conn.execute(sql, params) as cur:
        return [_serialize_row(cast(dict, r)) for r in cur.fetchall()]


def get_score(code: str, score_date: _dt.date | None = None) -> dict[str, Any] | None:
    """单码脚印分 · score_date=None 取该码最新 · 不存在自然返 None · DB 错传播(L6)."""
    if score_date is None:
        sql = (
            f"SELECT {_SELECT_COLS} FROM early_footprint_scores "
            "WHERE code = %(code)s ORDER BY score_date DESC LIMIT 1"
        )
        params: dict[str, Any] = {"code": code}
    else:
        sql = (
            f"SELECT {_SELECT_COLS} FROM early_footprint_scores "
            "WHERE code = %(code)s AND score_date = %(score_date)s"
        )
        params = {"code": code, "score_date": score_date}
    with db_session() as conn, conn.execute(sql, params) as cur:
        row = cur.fetchone()
        if row is None:
            return None
        return _serialize_row(cast(dict, row))


def count_total() -> int:
    """early_footprint_scores 总行数(真测 verify 用)· DB 错传播."""
    with (
        db_session() as conn,
        conn.execute("SELECT COUNT(*) AS n FROM early_footprint_scores") as cur,
    ):
        row = cur.fetchone()
        return int(cast(dict, row).get("n") or 0) if row else 0


__all__ = [
    "count_total",
    "get_score",
    "query_early_footprint",
    "upsert_scores",
]
