"""`desk_auto_fill` · 执行官指令挂单扫(DEC-332 §5.1 · 2026-11-11 用户拍板 · 0-LLM · 交易日 09:25 ~ 15:01 每分钟一拍).

扫当日在途指令(未作废 · 未撤回 · 未成交)⇒ 按实时行情核可成交(`src/db/desk_fill.judge_fill`)⇒ 能成交就走唯一一条
记账路径(`src/db/execution_book.book_execution` · `fill_source='auto'`)记成交;不能成交的挂着并写明原因;
15:01 那一拍按收盘集合竞价结果核一次,余下标 `expired_unfilled`(指令当日有效)。时段表见 `desk_fill` 模块头。

🔴 红线 8:纯规则 —— 只按执行官**已发出**的指令核行情与记账,不产生任何新判断;它记的是同一本系统账(现在是记账期 · 真实下单在用户 · `era.bookkeeping_stage`)。
成交 / 挂单状态变化进作战台事件流(`DIRECTIVE_FILLED` / `DIRECTIVE_RESTING` · `scripts/desk/desk_events.py`)唤醒执行官。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import now_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

TASK_ID = "desk_auto_fill"


def in_run_window(n: datetime) -> bool:
    """09:25 ~ 15:15(北京)· 窗外不连库(纯函数)."""
    t = n.astimezone(now_cn().tzinfo).strftime("%H:%M")
    return "09:25" <= t <= "15:15"


# rule:exec.desk_auto_fill
@scheduled_job(
    trigger="cron",
    operation="desk_auto_fill",  # 字面量(`job_registration_drift` 静态扫描只认字面量)· = TASK_ID
    trading_day_only=True,
    day_of_week="mon-fri",
    hour="9-15",
    minute="*",
    max_instances=1,
    coalesce=True,
)
def job_desk_auto_fill(now: datetime | None = None) -> dict[str, Any]:
    """交易日每分钟 · 执行官在途指令按行情核可成交 ⇒ 记成交 / 挂着 / 收盘后过期(DEC-332)."""
    from src.db.desk_fill import run_fill_tick
    from src.db.pool import db_session

    n = now or now_cn()
    if not in_run_window(n):
        return {"skipped": "outside_window"}
    try:
        with db_session() as conn:
            out = run_fill_tick(conn, now=n)
            conn.commit()
    except Exception as e:  # noqa: BLE001 · 结果带错因 ⇒ registry 软失败告警
        logger.error(f"desk_auto_fill · {type(e).__name__}: {e!s:.200}")
        return {"error": f"{type(e).__name__}: {e!s:.200}"}
    if out.get("filled"):
        logger.info(
            f"desk_auto_fill · {out['phase']} · 成交 {out['filled']} 张 · {out.get('fills')}"
        )
    if out.get("fills"):
        # 台账 #1304:发出时是「挂单中」的指令后来被行情穿过成交 ⇒ 推一张成交卡(发出那张卡的标题停在 ⏳ 挂单中 · 不推他就不知道账上多了一笔)
        out["cards"] = push_resting_fills(list(out["fills"]))
    return out


#: 挂单后来成交的卡 · 告警键前缀(一张指令只推一次 · 键带指令决策号)
RESTING_FILL_KEY_PREFIX = "desk_resting_fill"


# rule:exec.desk_auto_fill
def resting_fill_card(fill: dict[str, Any], name: str | None) -> Any:
    """挂单后来成交的那张卡(纯函数)· 标题与事实行同指令卡一个写法(`desk_fill.fill_title_prefix` / `fill_card_lines`)."""
    from src.db.desk_fill import fill_card_lines, fill_title_prefix
    from src.feishu.cards import CardPayload

    did = str(fill.get("did") or "")
    code = str(fill.get("code") or "")
    lines = [
        "这张指令发出时是「⏳ 挂单中」,刚才被行情穿过成交了(挂单扫每分钟核一次 · 同一账本已记)",
        *fill_card_lines(fill),
        f"指令决策 {did[:8]}(DEC-332 · 机器按行情记成交 · 不用回报 · 系统不下真实委托)",
    ]
    return CardPayload(
        template="H",
        urgency="urgent",
        title=f"{fill_title_prefix(fill)}挂单成交 · {name or ''}({code})"[:200],
        info_lines=lines,
        guidance=[
            "账上已经多了这一笔(买入 = 新仓或加仓 · 卖出 = 减仓或清仓)· 持仓与现金以账户卡为准",
            "有意见在作战台说:执行官先自己判断 · 一致即执行 · 有分歧先说建议 · 你坚持就照办",
        ],
        project_action_block=f"✅ 挂单成交(DEC-332 直接成交 · 指令决策 {did[:8]})",
        priority="urgent",
    )


def _names_of(codes: list[str]) -> dict[str, str]:
    """代码 → 简称(持仓表优先 · 再退股票表)· 读不到 ⇒ 少这一只的名字(卡照推 · 只印代码)."""
    if not codes:
        return {}
    from src.db.pool import db_session

    out: dict[str, str] = {}
    try:
        with db_session() as conn:
            for sql in (
                "SELECT code, name FROM stocks WHERE code = ANY(%s)",
                "SELECT code, name FROM holdings WHERE code = ANY(%s) AND name IS NOT NULL",
            ):
                for r in conn.execute(sql, (codes,)).fetchall():
                    c, n = (r["code"], r["name"]) if isinstance(r, dict) else (r[0], r[1])
                    if c and n:
                        out[str(c)] = str(n)
    except Exception as e:  # noqa: BLE001 · 名字读不到不挡推卡
        logger.warning(f"desk_auto_fill · 成交卡取简称失败 · {type(e).__name__}: {e!s:.100}")
    return out


# rule:exec.desk_auto_fill
def push_resting_fills(
    fills: list[dict[str, Any]], *, names: dict[str, str] | None = None, send: Any = None
) -> list[str]:
    """逐张推「挂单成交」卡 ⇒ 每张的送达状态(一张失败不拖垮其余 · 成交事实已落库 · 失败进送达审计)."""
    if send is None:
        from src.feishu.alerts import _safe_send as send  # noqa: N813
    nm = names if names is not None else _names_of(sorted({str(f.get("code")) for f in fills}))
    out: list[str] = []
    for f in fills:
        did = str(f.get("did") or "")
        try:
            st = str(
                send(
                    resting_fill_card(f, nm.get(str(f.get("code")))),
                    f"{RESTING_FILL_KEY_PREFIX}:{did}",
                )
            )
        except Exception as e:  # noqa: BLE001
            logger.error(
                f"desk_auto_fill · 挂单成交卡推送失败 {did[:8]} · {type(e).__name__}: {e!s:.160}"
            )
            st = f"failed:{type(e).__name__}"
        out.append(st)
    return out


__all__ = [
    "RESTING_FILL_KEY_PREFIX",
    "TASK_ID",
    "in_run_window",
    "job_desk_auto_fill",
    "push_resting_fills",
    "resting_fill_card",
]
