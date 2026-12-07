"""DEC-171 切换日 · 触发器存量退役(runbook C3 · 09:00 执行)

⚠️ DEC-171 钦定(R3 §3.2 + design_C §5.2)· 2026-08-02 备好 · 执行时点 = 切换日 09:00:
- armed 存量批量 disarm(reason='legacy_retire_v4_cutover')· **留 position_guard 全部**
  (持仓保护现役哨兵,双链共用,R3 §5.1 保障矩阵第一行,谁都不许动)
- fired 未处置存量 → mark_disposed('legacy_sweep:v4 切换前存量清账 not_executed')
  + 同构反事实行(outcome='not_executed' · INSERT 与 close_trigger._backfill_with_conn ①
  同构、去掉 3 日窗——历史 fired 不在 job 窗内,周会第一期即有未执行成本基线)
- 退役后逐 code sync_mirror(candidate_pool.armed_triggers 镜像收口 · DEC-164 单代化)

dry-run(默认)零写库:导出逐条清单 → docs/redesign-2026-08/RETIRE-TRIGGERS-DRYRUN.md
(用户过目 10 分钟 · C 开放问题 4);--execute 真执行。
用法:uv run python scripts/retire_legacy_triggers.py [--execute]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core.logging import get_logger  # noqa: E402
from src.core.time_utils import today_cn  # noqa: E402
from src.db.pool import db_session  # noqa: E402
from src.db.trigger_ledger import disarm, mark_disposed, sync_mirror  # noqa: E402

logger = get_logger("fetch")

_DRYRUN_MD = (
    Path(__file__).resolve().parents[1] / "docs" / "redesign-2026-08" / "RETIRE-TRIGGERS-DRYRUN.md"
)

# 与 close_trigger._backfill_with_conn ① 同构(fired_price_slip 口径)· 差异仅去 3 日窗
# (历史 fired 不在每晚 job 的 today-3 窗内)· ON CONFLICT trigger_id 幂等,job 已插则跳过
_COUNTERFACTUAL_SQL = """
INSERT INTO playbook_outcomes
    (trigger_id, plan_id, code, leg, template_id, track, outcome,
     basis_price, basis_kind, basis_date, source_decision_id)
SELECT tl.trigger_id, tl.playbook_id, tl.code, tl.leg, tl.template_id, tl.track,
       'not_executed',
       CASE WHEN tl.fired_price IS NOT NULL
            THEN round(tl.fired_price * CASE WHEN COALESCE(tl.action_on_fire,'') ~* 'sell|reduce|清|减|卖'
                                             THEN 0.998::numeric ELSE 1.002::numeric END, 4) END,
       CASE WHEN tl.fired_price IS NOT NULL THEN 'fired_price_slip' ELSE 'none' END,
       tl.fired_at::date, tl.source_decision_id
FROM trigger_ledger tl
WHERE tl.status = 'fired' AND tl.disposed_at IS NOT NULL
  AND tl.disposed_action LIKE 'legacy_sweep%%'
ON CONFLICT (trigger_id) WHERE trigger_id IS NOT NULL DO NOTHING
"""


def _fetch_inventory() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    with db_session() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT trigger_id, code, trigger_type, value, armed_by, tier, expiry, "
            "armed_at::date AS armed_d FROM trigger_ledger "
            "WHERE status = 'armed' AND armed_by <> 'position_guard' "
            "ORDER BY armed_by, code"
        )
        armed = [dict(r) for r in cur.fetchall()]
        cur.execute(
            "SELECT trigger_id, code, trigger_type, armed_by, fired_at::date AS fired_d, "
            "fired_price FROM trigger_ledger "
            "WHERE status = 'fired' AND disposed_at IS NULL ORDER BY fired_at"
        )
        fired = [dict(r) for r in cur.fetchall()]
    return armed, fired


def write_dryrun_md(armed: list[dict[str, Any]], fired: list[dict[str, Any]]) -> None:
    codes = sorted({str(r["code"]) for r in armed} | {str(r["code"]) for r in fired})
    lines = [
        f"# 触发器存量退役 dry-run 清单({today_cn().isoformat()} 产 · 切换日 09:00 执行)",
        "",
        "> 用户过目 10 分钟(design_C 开放问题 4)· 批准后切换日 `--execute`。",
        f"> armed 退役 **{len(armed)}** 条(125 存量留 position_guard 3)· fired 债 **{len(fired)}** 条",
        f"> 反事实行:fired 债按 fired_price_slip 口径入 playbook_outcomes(not_executed)· sync_mirror 涉 {len(codes)} codes",
        "> ⚠️ 观察项:持仓 XXXXXX(某股)无 position_guard 止损线(position_guard 现仅覆盖 XXXXXX/XXXXXX/XXXXXX)——切换后由新链 daily_council 段 1 补齐,此处仅备案。",
        "",
        "## fired 债(disposed=legacy_sweep + 反事实 not_executed)",
        "",
        "| trigger_id | code | type | armer | fired 日 | fired 价 |",
        "|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {r['trigger_id']} | {r['code']} | {r['trigger_type']} | {r['armed_by']} | {r['fired_d']} | {r['fired_price']} |"
        for r in fired
    ]
    lines += [
        "",
        "## armed 退役(disarm=legacy_retire_v4_cutover)",
        "",
        "| trigger_id | code | type | value | armer | tier | expiry |",
        "|---|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {r['trigger_id']} | {r['code']} | {r['trigger_type']} | {r['value']} | {r['armed_by']} | {r['tier']} | {r['expiry']} |"
        for r in armed
    ]
    _DRYRUN_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"dry-run 清单已写:{_DRYRUN_MD}(armed {len(armed)} · fired {len(fired)})")


def execute(
    armed: list[dict[str, Any]],
    fired: list[dict[str, Any]],
    injected_conn: Any | None = None,
) -> dict[str, int]:
    """injected_conn 仅供集成测试注入测试库(铁律 26 同构);生产走 pool"""
    if injected_conn is not None:
        return _execute_with_conn(injected_conn, armed, fired)
    with db_session() as conn:
        stats = _execute_with_conn(conn, armed, fired)
        conn.commit()
    return stats


def _execute_with_conn(
    conn: Any, armed: list[dict[str, Any]], fired: list[dict[str, Any]]
) -> dict[str, int]:
    codes = sorted({str(r["code"]) for r in armed} | {str(r["code"]) for r in fired})
    n_disp = n_disarm = 0
    for r in fired:
        if mark_disposed(
            conn,
            trigger_id=int(r["trigger_id"]),
            disposed_action="legacy_sweep:v4 切换前存量清账 not_executed",
        ):
            n_disp += 1
    for r in armed:
        if disarm(conn, trigger_id=int(r["trigger_id"]), reason="legacy_retire_v4_cutover"):
            n_disarm += 1
    with conn.cursor() as cur:
        cur.execute(_COUNTERFACTUAL_SQL)
        n_cf = cur.rowcount
    n_mirror = sum(sync_mirror(conn, c) for c in codes)
    stats = {
        "disposed": n_disp,
        "disarmed": n_disarm,
        "counterfactual": n_cf,
        "mirror_items": n_mirror,
        "codes": len(codes),
    }
    logger.info(f"retire_legacy_triggers · {stats}")
    print(
        f"执行完成:fired 处置 {n_disp} · armed 退役 {n_disarm} · 反事实行 +{n_cf} · "
        f"sync_mirror {len(codes)} codes(镜像项 {n_mirror})"
    )
    return stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--execute", action="store_true", help="真执行(默认 dry-run 只出清单)")
    args = ap.parse_args()

    armed, fired = _fetch_inventory()
    write_dryrun_md(armed, fired)
    if not args.execute:
        return
    execute(armed, fired)


if __name__ == "__main__":
    main()
