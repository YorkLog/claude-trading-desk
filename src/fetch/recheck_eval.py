"""修正触发的机器面(DEC-301 M3 · 2026-10-22 · 0-LLM · 只读 · 读数不是闸).

判据五件 ④「修正触发」(DEC-259 · 铁律 50)原来只是 `constant_registry.recheck_trigger` 里的一句散文 ——
「上线后 n≥40 次到价 … 复审」「n≥30 后 t5 超额中位 ≤0 ⇒ 报红」「生产攒到 ≥150 个独立换龙事件 …」——
没有任何机器在数 n,到了条件也没人知道(10-22 全量清单形状 ② · 11 条)。等待本身会自产样本(铁律 41.2 判据 3 成立),
缺的只是「数」这一步:本模块每天把能机器化的那几条数一遍,到条件的进 18:20 日报【判据到复审】;
写着「n ≥ N」却没有机器面的修正触发照样计数印出来(让缺口看得见,不假装被守)。

到条件 ≠ 改参:只提示「该看了」,改什么由用户拍板(DEC-226 · 读数天天念,裁决不自动出)。
新加一条:往 `RECHECKS` 加一行(键必须在 `constant_registry` 里 · 测试钉),SQL 只许一条 SELECT、返回一列 `n`。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger

logger = get_logger("fetch")


@dataclass(frozen=True)
class Recheck:
    const_key: str
    need: int
    what: str
    sql: str


#: 能机器化的修正触发(SQL 返一列 n · 只读 · 不带参数 ⇒ 不写百分号)
RECHECKS: tuple[Recheck, ...] = (
    Recheck(
        "arrival_router.WATCH_MAX_MIN",
        40,
        "到价「看」过的次数 ⇒ 按看 → 买 / 放弃 / 到期分布复审看窗上限(只提案 · 用户拍)",
        "SELECT count(*) AS n FROM desk_arrival_pending WHERE watch_until IS NOT NULL",
    ),
    Recheck(
        "court_prerank.CLIMAX_LEADER_MAX_CLUSTER_RANK",
        30,
        "高潮龙头通道样本 ⇒ 周会念通道 t5 超额中位,≤0 报红提请关闭(DEC-253)",
        "SELECT count(*) AS n FROM decisions WHERE task_id = 'court_prerank' AND voided_at IS NULL "
        "AND (reasons::text LIKE '%climax_leader%' OR update_log::text LIKE '%climax_leader%')",
    ),
    Recheck(
        "quick_check.DAY_STOP_PCT",
        3,
        "停手线触发而市场不弱(全市场等权 ≥0 ∧ 快闸未锁 · #991)⇒ 复审这种情形改「只印不拦」(10-22 回放:"
        "账户 −5% 六成落在快闸日 · 市场好而组合 −5% 每天 0.3% · 之后买入 +0.41% · 只提案 · 用户拍)",
        "SELECT count(DISTINCT date) AS n FROM intraday_analysis WHERE task_id = 'day_stop_attribution' "
        "AND analysis_layer->>'market_not_weak' = 'true'",
    ),
)

_N_GE_RE = re.compile(r"n\s*[≥>]=?\s*(\d+)")


def evaluate(conn: Any) -> dict[str, Any]:
    """每条 RECHECKS 求 n(各自保存点 · 一条失败不连坐)+ 修正触发里写着 n≥N 却没有机器面的条数."""
    rows: list[dict[str, Any]] = []
    for r in RECHECKS:
        try:
            with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
                cur.execute(r.sql)
                got = cur.fetchone() or {}
            n = int(got.get("n") or 0)
            rows.append(
                {"key": r.const_key, "n": n, "need": r.need, "due": n >= r.need, "what": r.what}
            )
        except Exception as e:  # noqa: BLE001 · 读不到如实印,不当「没到」
            rows.append(
                {
                    "key": r.const_key,
                    "n": None,
                    "need": r.need,
                    "due": None,
                    "what": r.what,
                    "err": type(e).__name__,
                }
            )
    prose: list[str] = []
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT const_key, recheck_trigger FROM constant_registry WHERE recheck_trigger IS NOT NULL"
            )
            mech = {r.const_key for r in RECHECKS}
            prose = sorted(
                str(x["const_key"])
                for x in cur.fetchall()
                if _N_GE_RE.search(str(x.get("recheck_trigger") or ""))
                and str(x["const_key"]) not in mech
            )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"recheck_eval · 读 constant_registry 失败 · {type(e).__name__}: {e!s:.100}")
    return {"rows": rows, "prose_only": prose}


def render_lines(res: dict[str, Any] | None) -> list[str]:
    """纯渲染:到条件的 🟡 列出 · 未到的一行进度 · 只有散文的计数(不标红 · 到条件 ≠ 改参)."""
    if not res:
        return []
    out: list[str] = []
    rows = res.get("rows") or []
    due = [r for r in rows if r.get("due")]
    for r in due:
        out.append(f"　🟡 **判据到复审** `{r['key']}` · n={r['n']} ≥ {r['need']} —— {r['what']}")
    pending = [r for r in rows if r.get("due") is False]
    if pending:
        out.append(
            "　· 修正触发进度:"
            + " · ".join(f"`{r['key'].split('.')[-1]}` {r['n']}/{r['need']}" for r in pending)
        )
    bad = [r for r in rows if r.get("n") is None]
    if bad:
        out.append("　⚠️ 修正触发读不到:" + " · ".join(f"`{r['key']}`({r.get('err')})" for r in bad))
    prose = res.get("prose_only") or []
    if prose:
        out.append(
            f"　· 修正触发写着「n ≥ N」但还没有机器面 {len(prose)} 条(只能靠周会人记):"
            + " · ".join(f"`{k}`" for k in prose[:8])
        )
    return out


__all__ = ["RECHECKS", "Recheck", "evaluate", "render_lines"]
