"""研究层视图 · 一只票在研究层是什么状态(只读 · 机器拼 · 不出结论).

⚠️ 2026-10-18 · `docs/audits/DESIGN-2026-10-18-research-to-trade.md` §6 A / B · 研究 → 决策的两条接缝

## 为什么

研究层(周日 ICR + 每晚研判场)对新买单是接上的(候选面 / 预裁榜 / 挑战输入 / 主攻线授权),
但有两处决策看不到它:

- **持仓**:庭段 A 逐仓六步与证据包持仓页没有一格摆「本仓所在研究链今夜怎么说」。实例:某股 XXXXXX(自主仓 55%)
  10-15 研判场写「kill #6 全满足第 4 晚 ⇒ 仓位止损」+「产业读数上修」,庭处置这只仓一句没引。
- **盘中新线买入**(原写「新主线首笔」· 那一类已随 DEC-338 退役):执行官快审包只有红旗 / 点火钟 / 资金结构 / 价位,看不到这条线在研究层的状态与最强票。

本模块是两处共用的读口:给一组票,返回它们各自在哪条研究链上(`active_directions.key_stocks` 口径 · active ∪ parked)、
档位 / 生命周期 / 角色 / 研究四价 / 该线最强票 / 最近一份分链文件 / 未消化便签数,以及研判场终稿里写给它的
`HOLDING_NOTE`(持仓提示)。**只摆事实,判断归庭与执行官**。

读不到的段如实标在 `missing`(不猜);不在任何方向 ⇒ `covered=False`(研究层无覆盖本身就是信息)。
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.stage_words import age_text, relations_text, stage_cn

logger = get_logger("db")

MAINLINE_TASK = "mainline_review"
_ROOT = Path(__file__).resolve().parents[2]
_OUTPUTS = _ROOT / "var" / "cowork_outputs"
#: 往回找最近一份研判场终稿 / 分链文件的日历日数(长假 + 周末 + 一晚未开链也够)
LOOKBACK_DAYS = 12
_THESIS_HEAD = 80


def latest_mainline_final(
    as_of: date, *, root: Path | None = None, lookback_days: int = LOOKBACK_DAYS
) -> tuple[date | None, str | None]:
    """庭日 ≤ `as_of` 的最近一份研判场终稿 → (庭日, 全文) · 没有 ⇒ (None, None).

    盘中(交易日 D)调 ⇒ 拿到的是 D 前一晚的终稿(D 当晚的研判场 D+1 00:01 才跑);
    证据包研判场后重渲(庭日 C)调 ⇒ 拿到 C 当晚的终稿。
    """
    from src.fetch.desk_face_cards import read_final

    for back in range(lookback_days + 1):
        d = as_of - timedelta(days=back)
        md = read_final(MAINLINE_TASK, d.strftime("%Y%m%d"), root=root)
        if md:
            return d, md
    return None, None


def latest_seat_file(
    direction_key: str,
    as_of: date,
    *,
    root: Path | None = None,
    lookback_days: int = LOOKBACK_DAYS,
) -> tuple[date | None, Path | None]:
    """该链庭日 ≤ `as_of` 的最近一份分链文件 `_work/mainline_review-<庭日>-<direction_key>.md` · 没有 ⇒ (None, None)."""
    base = (root or _OUTPUTS) / "_work"
    for back in range(lookback_days + 1):
        d = as_of - timedelta(days=back)
        p = base / f"{MAINLINE_TASK}-{d.strftime('%Y%m%d')}-{direction_key}.md"
        try:
            if p.exists():
                return d, p
        except OSError:
            continue
    return None, None


def _as_list(v: Any) -> list[Any]:
    """jsonb 列偶有以 str 落库的历史行(`active_directions` 防御性解析同款)· 解不开 ⇒ []."""
    if isinstance(v, list):
        return v
    if isinstance(v, str) and v.strip():
        import json

        try:
            got = json.loads(v)
        except ValueError:
            return []
        return got if isinstance(got, list) else []
    return []


def _f(v: Any) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _directions_for(conn: Any, codes: list[str]) -> list[dict[str, Any]]:
    with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT direction_key, status, tier, lifecycle_stage, lifecycle_as_of, line_relations, relations_as_of, "
            "thesis, key_stocks, provisional_deltas "
            "FROM active_directions WHERE status IN ('active', 'parked') "
            "AND EXISTS (SELECT 1 FROM jsonb_array_elements(COALESCE(key_stocks, '[]'::jsonb)) e "
            "            WHERE e->>'code' = ANY(%s)) "
            "ORDER BY (status = 'active') DESC, (tier = 'main') DESC, direction_key",
            (codes,),
        )
        return [dict(r) for r in cur.fetchall()]


def research_view(
    conn: Any,
    codes: list[str],
    as_of: date,
    *,
    final_md: str | None = None,
    final_day: date | None = None,
    root: Path | None = None,
) -> dict[str, dict[str, Any]]:
    """`{code: {covered, directions[], holding_notes[], mr_final_day, missing[]}}` · 每只都有一行(读失败也有).

    `final_md` / `final_day` 给了就不读盘(测试打桩 · 或调用方已读过终稿)。
    """
    from src.feishu.headline import parse_holding_notes, parse_strongest_pick_rows

    codes = [str(c) for c in codes if c]
    missing: list[str] = []
    if final_md is None:
        try:
            final_day, final_md = latest_mainline_final(as_of, root=root)
        except Exception as e:  # noqa: BLE001 · 终稿读不到只少提示与最强票两格
            missing.append(f"mainline_final:{type(e).__name__}")
            final_day, final_md = None, None
    # DEC-330 B1:每个(主体 × 码)一行 —— 同一只票也是线级最强票时,研究方向那一行照挂在它的方向下
    picks = parse_strongest_pick_rows(final_md or "")
    notes = parse_holding_notes(final_md or "")
    picks_by_dir: dict[str, list[dict[str, str]]] = {}
    for p in picks:
        picks_by_dir.setdefault(p["direction_key"], []).append(
            {"code": p["code"], "name": p["name"], "basis": p["basis"][:80]}
        )

    rows: list[dict[str, Any]] = []
    try:
        rows = _directions_for(conn, codes) if codes else []
    except Exception as e:  # noqa: BLE001 · 方向库读不到 ⇒ 如实标,不假装「无覆盖」
        missing.append(f"active_directions:{type(e).__name__}")
        logger.warning(f"research_view · 方向库读失败 · {type(e).__name__}: {e!s:.120}")

    out: dict[str, dict[str, Any]] = {}
    for code in codes:
        dirs: list[dict[str, Any]] = []
        for r in rows:
            ks = _as_list(r.get("key_stocks"))
            item = next((k for k in ks if isinstance(k, dict) and str(k.get("code")) == code), None)
            if item is None:
                continue
            dk = str(r["direction_key"])
            seat_day, seat_path = latest_seat_file(dk, as_of, root=root)
            deltas = _as_list(r.get("provisional_deltas"))
            dirs.append(
                {
                    "direction_key": dk,
                    "status": r.get("status"),
                    "tier": r.get("tier"),
                    "lifecycle_stage": r.get("lifecycle_stage"),
                    # DEC-313 · 方向一级不判段位:印研究生命周期(统一显示词 + 判断日期)与和市场线的关系
                    "lifecycle_text": (
                        f"{stage_cn('direction', r.get('lifecycle_stage'))} {age_text(r.get('lifecycle_as_of'), as_of)}"
                        if r.get("lifecycle_stage")
                        else "—"
                    ),
                    "relations_text": relations_text(
                        r.get("line_relations"), r.get("relations_as_of"), as_of, max_rows=2
                    ),
                    "thesis_head": (str(r.get("thesis") or "")[:_THESIS_HEAD]) or None,
                    "campaign_role": item.get("campaign_role"),
                    "link_role": item.get("link_role"),
                    "prices": {
                        "sweet": _f(item.get("forward_sweet_price")),
                        "confirm": _f(item.get("breakout_confirm_price")),
                        "target": _f(item.get("target_price")),
                        "exit": _f(item.get("exit_price")),
                    },
                    "strongest_picks": picks_by_dir.get(dk, []),
                    "is_strongest": any(p["code"] == code for p in picks_by_dir.get(dk, [])),
                    "seat": None
                    if seat_path is None
                    else {
                        "court_day": seat_day.isoformat() if seat_day else None,
                        "path": seat_path.relative_to(_ROOT).as_posix()
                        if seat_path.is_relative_to(_ROOT)
                        else seat_path.as_posix(),
                    },
                    "unconsumed_deltas": sum(
                        1 for x in deltas if isinstance(x, dict) and not x.get("consumed_at")
                    ),
                }
            )
        out[code] = {
            "covered": bool(dirs),
            "directions": dirs,
            "holding_notes": [
                {"direction_key": n["direction_key"], "note": n["note"]}
                for n in notes
                if n["code"] == code
            ],
            "mr_final_day": final_day.isoformat() if final_day else None,
            "missing": list(missing),
        }
    return out


def research_line(code: str, view: dict[str, Any] | None) -> str:
    """一行人话(证据包持仓页 / 卡面用):`<方向> · <档位 / 生命周期> · 角色 · 研究目标价 · 今夜提示` · 无覆盖如实写."""
    if not view:
        return "研究层读失败"
    if not view.get("covered"):
        miss = view.get("missing") or []
        return "研究层无覆盖(不在任何 active / parked 方向的 key_stocks)" + (
            f" · ⚠️读失败 {miss}" if miss else ""
        )
    parts: list[str] = []
    for d in view.get("directions") or []:
        tp = (d.get("prices") or {}).get("target")
        seg = (
            f"{d['direction_key']}({d.get('status')} · {d.get('tier') or '—'} · "
            f"{d.get('lifecycle_text') or d.get('lifecycle_stage') or '—'} · 和市场线 {d.get('relations_text') or '—'})"
            f" · 角色 {d.get('campaign_role') or '—'}"
            + (f" · 研究目标价 {tp:g}" if tp is not None else "")
            + (" · ⭐本线最强票" if d.get("is_strongest") else "")
        )
        parts.append(seg)
    return " ‖ ".join(parts)


__all__ = [
    "LOOKBACK_DAYS",
    "latest_mainline_final",
    "latest_seat_file",
    "research_line",
    "research_view",
]
