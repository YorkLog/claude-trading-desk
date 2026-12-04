"""DEC-227 点火榜三种证据 kind 的前向收益账(`ignition_evidence_ledger` · `pending_work #827` · 2026-10-07 · 0-LLM).

## 治什么

方向内点火榜的三种拉升早段证据(`资金z5d/60d±x.x` · `60日新高` · `吸筹N日` · DEC-227 / DEC-226 §6)只在 20:08 证据包
**内存里**算、只印进 markdown,PG 零落点 ⇒ 周会 §4 ⑥b「上榜票 T+5 / T+10 相对方向内其他票」连续 4 周无读口。

## 做什么

每晚 20:17(证据包 20:08 / 重渲 20:15 之后)用**同一个** `direction_ignition_board` 重算点火榜,把**研究面全部成员**
(`key_stocks` ∪ 链图 · 含无证据的同侪)按 (数据日, 方向, 票) 落一行:kind 原串 · 三类证据拆成列 · 是否有点火 kind ·
当日收盘。tN(t1 / t5 / t10 / t20 ret 与 alpha)由 16:05 `payoff_ledger` 滚动回填 ⇒ 读口
`query_evidence_kind_ledger` 拿「kind 票 − 同方向同晚无证据票」。

- **不挂证据包渲染路径**:写失败只告警,不影响建包;与庭看到的是同一函数同一数据日的重算(20:17 时输入未变)。
- **数据日 = 点火榜实际用的 `latest_ignition_day`**:非交易日开庭夜重算的是上一交易日 ⇒ `ON CONFLICT DO NOTHING`,
  交易日当晚那份为准(长假 / 周末夜不重写)。
- `ctx:*` 类点火(依赖调用方 entry_ctx)本账不重算 —— 只影响 `ignited` 列,不影响三种证据。
- 红线 8:纯读 PG → 写一张读数表,不产判断、不挂腿。
"""

from __future__ import annotations

import datetime as _dt
import re
from typing import Any

from src.core.logging import get_logger
from src.core.reading_calibers import LABEL_FUND_Z_BOARD
from src.core.time_utils import court_day
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_ACCUM_RE = re.compile(r"^吸筹(\d+)日")
_NEW_HIGH_RE = re.compile(r"^\d+日新高")


def classify_kinds(kinds: list[str]) -> dict[str, Any]:
    """纯函数:一行 kind 原串 → 三种证据标志 + 是否有点火 kind.

    `has_evidence` = 资金z / N日新高 / 吸筹 任一;`ignited` = 除这三类与 `ctx:*` 之外还有 kind(涨停 / 放量突破 …)。
    """
    accum: int | None = None
    fund_z = False
    new_high = False
    other = False
    for k in kinds:
        m = _ACCUM_RE.match(k)
        if m:
            accum = int(m.group(1))
        elif k.startswith(LABEL_FUND_Z_BOARD):
            fund_z = True
        elif _NEW_HIGH_RE.match(k):
            new_high = True
        elif not k.startswith("ctx:"):
            other = True
    return {
        "accum_days": accum,
        "fund_z": fund_z,
        "new_high": new_high,
        "has_evidence": bool(fund_z or new_high or accum is not None),
        "ignited": other,
    }


def build_rows(
    members: list[Any],
    board: dict[str, Any],
    *,
    flow_z: dict[str, float],
    closes: dict[str, float],
    names: dict[str, str],
    data_day: _dt.date,
    court_d: _dt.date,
) -> list[dict[str, Any]]:
    """纯函数:方向成员 × 当晚点火榜 → 账本行(研究面全员 · 无 kind 的同侪也落)."""
    kinds_of: dict[tuple[str, str], list[str]] = {}
    for dd in board.get("directions") or []:
        for r in dd.get("rows") or []:
            kinds_of[(str(dd.get("key")), str(r.get("code")))] = list(r.get("kinds") or [])
    out: list[dict[str, Any]] = []
    for dm in members:
        for code, srcs in dm.members.items():
            if not ({"key_stocks", "chain"} & set(srcs)):
                continue  # 只记研究面成员(并列板块概念成员不算这条链的票 · 与点火榜三种证据同口径)
            kinds = kinds_of.get((dm.key, code), [])
            c = classify_kinds(kinds)
            out.append(
                {
                    "trade_date": data_day,
                    "direction_key": dm.key,
                    "code": code,
                    "court_day": court_d,
                    "name": names.get(code),
                    "member_sources": sorted(srcs),
                    "kinds": sorted(kinds),
                    "flow_z": flow_z.get(code),
                    "new_high": c["new_high"],
                    "accum_days": c["accum_days"],
                    "has_evidence": c["has_evidence"],
                    "ignited": c["ignited"],
                    "close": closes.get(code),
                }
            )
    return out


_SQL_INSERT = """
INSERT INTO ignition_evidence_ledger
    (trade_date, direction_key, code, court_day, name, member_sources, kinds, flow_z,
     new_high, accum_days, has_evidence, ignited, close)
VALUES (%(trade_date)s, %(direction_key)s, %(code)s, %(court_day)s, %(name)s, %(member_sources)s,
        %(kinds)s, %(flow_z)s, %(new_high)s, %(accum_days)s, %(has_evidence)s, %(ignited)s, %(close)s)
ON CONFLICT (trade_date, direction_key, code) DO NOTHING
"""


def run_ignition_evidence_ledger(court_d: _dt.date | None = None) -> dict[str, Any]:
    """重算当晚点火榜 → 研究面全员落账(幂等 · 已有数据日不重写)."""
    from src.fetch.direction_ignition import (
        _SQL_FLOW_Z,
        _rows,
        direction_ignition_board,
        flow_z_of,
        latest_ignition_day,
        load_direction_members,
    )

    cd = court_d or court_day()
    with db_session() as conn:
        data_day = latest_ignition_day(conn, cd)
        members = load_direction_members(conn)
        research = sorted(
            {c for dm in members for c, s in dm.members.items() if {"key_stocks", "chain"} & set(s)}
        )
        if not research:
            return {"court_day": cd.isoformat(), "rows": 0, "skipped": "研究面为空"}
        board = direction_ignition_board(conn, cd)
        flow_z: dict[str, float] = {}
        for r in _rows(conn, _SQL_FLOW_Z, {"codes": research, "d": data_day}):
            z = flow_z_of(r)
            if z is not None:
                flow_z[str(r["code"])] = z
        closes = {
            str(r["code"]): float(r["close"])
            for r in _rows(
                conn,
                "SELECT code, close FROM daily_quotes WHERE trade_date = %(d)s AND code = ANY(%(codes)s)",
                {"d": data_day, "codes": research},
            )
            if r.get("close") is not None
        }
        names = {
            str(r["code"]): str(r.get("name") or "")
            for r in _rows(
                conn,
                "SELECT code, name FROM stocks WHERE code = ANY(%(codes)s)",
                {"codes": research},
            )
        }
        rows = build_rows(
            members,
            board,
            flow_z=flow_z,
            closes=closes,
            names=names,
            data_day=data_day,
            court_d=cd,
        )
        with conn.cursor() as cur:
            cur.executemany(_SQL_INSERT, rows)
        conn.commit()
    out = {
        "court_day": cd.isoformat(),
        "data_day": data_day.isoformat(),
        "rows": len(rows),
        "with_evidence": sum(1 for r in rows if r["has_evidence"]),
    }
    logger.info(f"ignition_evidence_ledger · {out}")
    return out


@scheduled_job(
    trigger="cron",
    operation="ignition_evidence_ledger",
    hour=20,
    minute=17,  # 证据包 20:08 建 · 20:15 重渲之后;与庭看到的点火榜同一数据日同一函数
)
def job_ignition_evidence_ledger() -> dict[str, Any]:
    """每晚 20:17 · DEC-227 点火榜证据 kind 前向收益账(研究面全员 · 已有数据日不重写)."""
    return run_ignition_evidence_ledger()


__all__ = [
    "build_rows",
    "classify_kinds",
    "job_ignition_evidence_ledger",
    "run_ignition_evidence_ledger",
]
