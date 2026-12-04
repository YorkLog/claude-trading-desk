"""打新日历信息卡(P-3 · AUDIT-2026-08-21 §5 · PLAN-2026-08-20 晚 4 · 2026-08-21)

## 为什么(机会成本审计)

XXXXXX 打新中签 +408% ROI 曾被账本当 outlier 拦(#224)—— 系统对「打新」这类
零成本期权型现金流**既无提醒能力也无账本认知**。审计裁定:只做**信息件**
(每日可申购新股日历),不做策略化(中签是彩票不是判断,无 alpha 可建模)。

## 形态(0-LLM 纯机械 · 红线 8 合规)

- 每交易日 08:25(申购窗 9:30-15:00 之前)拉 iFinD 问财新股申购表(DEC-230 · 2026-09-17 起)
  问法「新股申购日期为{年}年{月}月 申购代码 发行价格 申购上限」· 回报列 申购日期 / 申购代码 /
  首发价格 / 单账户顶格(**元** · 顶格申购金额:百瑞吉 920201 6,206,577 ÷ 16.77 = N 股 ·
  与东财「申购上限」股口径逐位一致)
- **当日可申购**新股 ≥1 只 → 推一张 normal 信息卡(名/代码/申购代码/发行价/上限);
  无 → 不推(logger 留痕,零骚扰)
- 落事件日历(W1a · 2026-11-23 · 原来只推卡不落库):本月申购日 ≥ 今天的新股写进 `event_calendar`
  (`kind='ipo_subscription'` · `recorded_by='machine_calendar'` · `src/fetch/event_calendar_machine.record_ipo_events`)——
  读方 = 证据包「未来 1~5 日」块 · `query_event_calendar`;落库失败只留 warning,不挡推卡。推卡照旧走 `send_card_with_history`(落 alert_history)
- 问财挂 → job 软失败链自然接住(job_soft_fail),不静默 · 没有备用源(DEC-230 原则 2)

⚠️ 账本侧的另一半(ledger_ratio 打新特例标注)在 `src/db/pending_rulings.py`(同批)。
"""

from __future__ import annotations

from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_ALERT_KEY = "ipo_calendar_daily"


_QUERY = "新股申购日期为{y}年{m}月 申购代码 发行价格 申购上限"


def _num(v: Any) -> float | None:
    if v is None or v == "" or v == "--":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def _fmt_quota(price: float | None, full_amount_yuan: float | None) -> str:
    """顶格申购 → ` · 顶格 X 股(约 Y 万元)`(纯函数可单测)· 缺价或缺金额 ⇒ 空串.

    问财「单账户顶格」是**金额(元)**,股数 = 金额 ÷ 发行价(取整到百股粒度以内的整数)。
    """
    if not price or not full_amount_yuan:
        return ""
    shares = int(round(full_amount_yuan / price))
    return f" · 顶格 {shares:,} 股(约 {full_amount_yuan / 10_000:.1f} 万元)"


def _today_applies(rows: list[dict[str, Any]], today_str: str) -> list[dict[str, Any]]:
    """问财新股行里申购日期 == 今日的 → 精简 dict(纯函数可单测)."""
    out: list[dict[str, Any]] = []
    for r in rows or []:
        if str(r.get("申购日期") or "")[:10] != today_str:
            continue
        out.append(
            {
                "code": str(r.get("股票代码") or "").split(".")[0],
                "name": str(r.get("股票简称") or ""),
                "apply_code": str(r.get("申购代码") or "") or "待公布",
                "price": _num(r.get("首发价格")),
                "full_amount_yuan": _num(r.get("单账户顶格")),
            }
        )
    return out


def run_ipo_calendar() -> dict[str, Any]:
    """拉当日可申购新股 → 有则推 normal 信息卡 · 返回如实清单."""
    from src.fetch.ifind_http import IfindAPIError, ths_wc

    today = today_cn()
    try:
        raw, _ = ths_wc(_QUERY.format(y=today.year, m=today.month), caller="ipo_calendar")
    except IfindAPIError as e:
        if e.errorcode != -4001:
            raise
        raw = []  # -4001 = 本月无新股申购行
    if raw:
        try:
            from src.fetch.event_calendar_machine import record_ipo_events

            cal = record_ipo_events(raw, today)
            logger.info(f"ipo_calendar · 事件日历 {cal}")
        except Exception as e:  # noqa: BLE001 · 落事件日历失败不挡推卡
            logger.warning(f"ipo_calendar · 落事件日历失败 · {type(e).__name__}: {e!s:.120}")
    else:
        logger.info(f"ipo_calendar · {today} 问财本月无行(-4001 / 空)· 事件日历不同步删")
    rows = _today_applies(raw, today.isoformat())
    if not rows:
        logger.info(f"ipo_calendar · {today} 无可申购新股(不推卡)")
        return {"date": today.isoformat(), "n": 0, "pushed": False}

    from src.feishu.alerts import send_card_with_history
    from src.feishu.cards import CardPayload

    def _fmt(r: dict[str, Any]) -> str:
        price = f"{r['price']:g} 元" if r.get("price") is not None else "价待定"
        quota = _fmt_quota(r.get("price"), r.get("full_amount_yuan"))
        return f"**{r['name']}**({r['code']} · 申购码 {r['apply_code']})· {price}{quota}"

    payload = CardPayload(
        template="B",
        urgency="normal",
        title=f"📅 今日可申购新股 ×{len(rows)}",
        info_lines=[_fmt(r) for r in rows[:8]]
        + [
            "申购窗 9:30-15:00 · 中签缴款 T+2 · **纯信息件**(P-3 · 打新=零成本期权,"
            "不占仓位不进任何闸)"
        ],
        guidance=[
            "券商 app 新股申购页一键顶格(需对应市值 · 申购是真实下单 · 在用户);中签不会自动进系统账(系统账只记执行官指令的成交 · DEC-332)",
            # W7b 回修 N3:周会流水倍数检查 `pending_rulings` ledger_ratio 仍按 holding_cycles.note 里的 ipo_lottery 豁免打新周期
            "中签那一笔若记进了系统账,那个周期的 holding_cycles.note 要带 [ipo_lottery] 标记(周会流水倍数检查按它豁免打新的数倍回笼 · 不打会被当成错账)",
        ],
        project_action_block=(
            "⚡ **直接动作**(信息件 · 不进 Project)\n\n"
            "券商 app → 新股申购 → 顶格申购(9:30-15:00 · 现在是记账期 · 申购在用户的券商 app 里做);"
            "中签不会自动进系统账(系统账只记执行官指令的成交 · DEC-332);"
            "若记进了系统账,那个周期 holding_cycles.note 带 [ipo_lottery](ledger_ratio 豁免 · P-3)"
        ),
    )
    status = send_card_with_history(payload, _ALERT_KEY)
    logger.info(f"ipo_calendar · {today} 可申购 {len(rows)} 只 · 推卡 {status}")
    return {"date": today.isoformat(), "n": len(rows), "pushed": True, "delivery": status}


@scheduled_job(
    trigger="cron",
    operation="ipo_calendar",
    trading_day_only=True,
    hour=8,
    minute=25,
    day_of_week="mon-fri",
)
def job_ipo_calendar() -> dict[str, Any]:
    """每交易日 08:25(申购窗前 · overnight_scan 06:05 与卡一 06:15 之后不冲突)."""
    return run_ipo_calendar()
