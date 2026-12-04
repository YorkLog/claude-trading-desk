"""两融官网首发时刻自量(2026-11-01 · 0-LLM · 只读 · 守的对象 = `margin_detail_daily` 的取数班次)

「深市晚一拍」原来只是从问财取不取得到倒推的,系统从没量过交易所自己几点发。
交易日 07:00 ~ 09:45 每 15 分钟看一次上一交易日:上交所读 xls 的 `Last-Modified`(发布时刻),
深交所官网没有文件头,记第一次查到总量的那一拍(精度 15 分钟)。结果进 18:20 日报,用来判断取数班次该不该再挪。

判据无法区分:深交所「那一拍才查到」可能是更早发布的 —— 07:00 那一拍就有时只知道不晚于 07:00。
"""

from __future__ import annotations

import datetime as _dt
import json
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import requests

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
STATE_PATH = ROOT / "var" / "state" / "margin_first_ready.json"
_BJ = _dt.timezone(_dt.timedelta(hours=8))
_UA = {"User-Agent": "Mozilla/5.0"}
#: 只留最近这么多个数据日
KEEP_DAYS = 30


def sse_published_at(last_modified: str | None) -> str | None:
    """`Last-Modified` → 北京时间 'MM-DD HH:MM'(纯函数)· 解析不了 ⇒ None."""
    if not last_modified:
        return None
    try:
        return parsedate_to_datetime(last_modified).astimezone(_BJ).strftime("%m-%d %H:%M")
    except (TypeError, ValueError):
        return None


def szse_has_data(payload: Any) -> bool:
    """深交所总量接口有没有当日数(纯函数)· 没发时 data 为空."""
    if not isinstance(payload, list):
        return False
    return any(isinstance(t, dict) and t.get("data") for t in payload)


def _probe_sse(d: _dt.date) -> str | None:
    r = requests.head(
        f"https://www.sse.com.cn/market/dealingdata/overview/margin/a/rzrqjygk{d:%Y%m%d}.xls",
        headers={**_UA, "Referer": "https://www.sse.com.cn/"},
        timeout=15,
    )
    return sse_published_at(r.headers.get("Last-Modified")) if r.status_code == 200 else None


def _probe_szse(d: _dt.date) -> bool:
    r = requests.get(
        "https://www.szse.cn/api/report/ShowReport/data",
        params={
            "SHOWTYPE": "JSON",
            "CATALOGID": "1837_xxpl",
            "TABKEY": "tab1",
            "txtDate": d.isoformat(),
        },
        headers={**_UA, "Referer": "https://www.szse.cn/disclosure/margin/object/index.html"},
        timeout=15,
    )
    return szse_has_data(r.json())


def merge_seen(
    seen: dict[str, dict[str, str]], day: str, sse: str | None, szse_now: str | None
) -> dict[str, dict[str, str]]:
    """把这一拍并进账(纯函数)· 每所只记第一次."""
    row = dict(seen.get(day) or {})
    if sse and "SSE" not in row:
        row["SSE"] = sse
    if szse_now and "SZSE" not in row:
        row["SZSE"] = szse_now
    out = {**seen, day: row} if row else dict(seen)
    return {k: out[k] for k in sorted(out)[-KEEP_DAYS:]}


def _read_seen(path: Path) -> dict[str, dict[str, str]]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def run_probe(path: Path | None = None) -> dict[str, Any]:
    p = path or STATE_PATH
    with db_session() as conn:
        row = conn.execute(
            "SELECT max(trade_date) AS d FROM trade_calendar WHERE is_trading_day AND trade_date < %s",
            (today_cn(),),
        ).fetchone()
    d = row["d"] if row else None
    if d is None:
        return {"skipped": "交易日历空"}
    seen = _read_seen(p)
    errors: list[str] = []
    sse: str | None = None
    szse = False
    try:
        sse = _probe_sse(d)
    except (requests.RequestException, ValueError) as e:
        errors.append(f"SSE:{type(e).__name__}")
    try:
        szse = _probe_szse(d)
    except (requests.RequestException, ValueError) as e:
        errors.append(f"SZSE:{type(e).__name__}")
    new = merge_seen(seen, d.isoformat(), sse, now_cn().strftime("%m-%d %H:%M") if szse else None)
    if new != seen:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(new, ensure_ascii=False, indent=1), encoding="utf-8")
    out: dict[str, Any] = {"date": d.isoformat(), **(new.get(d.isoformat()) or {})}
    if errors:
        logger.warning(f"margin_first_ready · {errors}")
        out["probe_errors"] = errors
    return out


def first_ready_line(path: Path | None = None) -> str | None:
    """日报一行:最近一个数据日两所官网首发时刻 · 没记录 ⇒ None."""
    seen = _read_seen(path or STATE_PATH)
    if not seen:
        return None
    k = max(seen)
    r = seen[k]
    return (
        f"两融官网首发:{k} 沪市 {r.get('SSE', '未见')} · 深市不晚于 {r.get('SZSE', '09:45 前未见')}"
        "(取数班次 08:10 · 09:20 · 19:40)"
    )


@scheduled_job(
    trigger="cron",
    operation="margin_first_ready",
    trading_day_only=True,
    hour="7-9",
    minute="0,15,30,45",
)
def job_margin_first_ready() -> dict[str, Any]:
    """交易日 07:00 ~ 09:45 每 15 分钟 · 记两所官网两融首发时刻(只读)."""
    return run_probe()


__all__ = [
    "first_ready_line",
    "job_margin_first_ready",
    "merge_seen",
    "run_probe",
    "sse_published_at",
    "szse_has_data",
]
