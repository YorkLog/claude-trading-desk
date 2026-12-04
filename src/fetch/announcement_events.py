"""公告事件历史(设计稿 2026-11-01 A13 · `#1022` · 0-LLM · 研究层)

标准基率工具要回答「控股股东增持计划 / 终止定增之后,这种票一般怎么走」,但 `company_announcement` 只有 2026-08-24 起、
且只抓在看的票(宇宙 ≤320 只)⇒ 样本恒不足。这张表不替代它:只存这五类事件,全市场,2024-01 起。

源 = 巨潮 `hisAnnouncement/query`(官方披露站 · 免费 · 关键词 + 日期段;tushare `anns_d` 无权限 · 现查 @2026-11-01)。
按月切窗防翻页上限;标题按 `classify_title` 分类,分不清的不收(基率宁可样本少,不可混进别的事)。

⚠️ 巨潮只给日期不给时刻:`ann_date` = 披露日(T 日盘后发布的记为 T+1)⇒ 反应日 = 不早于 `ann_date` 的第一个交易日。
对账(现查 @2026-11-01 · 与 iFinD `published_at` 同题 54 条):44 条发布在 `ann_date` 前一天盘后,8 条发布在 `ann_date` 当天盘后 ⇒ 约 15% 的样本反应日早一天,
基率只作背景,不再细分。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import re
import time
from collections.abc import Iterator
from typing import Any

import requests

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

URL = "http://www.cninfo.com.cn/new/hisAnnouncement/query"
_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Origin": "http://www.cninfo.com.cn",
    "Referer": "http://www.cninfo.com.cn/new/commonUrl/pageOfSearch?url=disclosure/list/search",
}
#: 关键词组(空格 = 同时包含)· 只负责把候选捞回来,归不归类由 `classify_title` 定
SEARCH_TERMS: tuple[str, ...] = (
    "增持 控股股东",
    "增持 实际控制人",
    "终止 向特定对象发行",
    "终止 非公开发行",
    "终止 定向增发",
)
HISTORY_START = _dt.date(2024, 1, 1)
LOOKBACK_DAYS = 7
PAGE_SIZE = 30
_SLEEP_S = 0.2

#: 附属文件(律师 / 券商 / 回复)不是事件本身
_ATTACHMENT = re.compile(r"法律意见|核查意见|回复|专项说明|保荐|律师|英文|摘要")
_CONTROLLER = re.compile(r"控股股东|实际控制人|实控人")
_PLACEMENT = re.compile(r"向特定对象|非公开发行|定向增发|定增")
#: 终止的是募投项目或别的品种,不是定增本身
_NOT_PLACEMENT = re.compile(r"募投|募集资金|购买资产|可转换|可转债")
_TAG = re.compile(r"<[^>]+>")


def classify_title(title: str) -> str | None:
    """标题 → 事件(纯函数)· 分不清回 None · 同一条增持按 终止 > 完成 > 进展 > 计划 取一个."""
    t = title or ""
    if _ATTACHMENT.search(t):
        return None
    if "终止" in t and _PLACEMENT.search(t) and not _NOT_PLACEMENT.search(t):
        return "placement_stop"
    if "增持" not in t or not _CONTROLLER.search(t):
        return None
    if re.search(r"终止|取消", t):
        return "holder_buy_stop"
    if re.search(r"完成|实施结果|增持结果|届满", t):
        return "holder_buy_done"
    if re.search(r"进展|过半|触及|达到|超过|整数倍", t):
        return "holder_buy_progress"
    if re.search(r"计划|拟增持", t):
        return "holder_buy_plan"
    return None


def parse_rows(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """巨潮一页 → 落库行(纯函数)· 只收六位 A 股码 · 分不出类的丢掉."""
    out: list[dict[str, Any]] = []
    for a in raw:
        code, ann_id = str(a.get("secCode") or ""), str(a.get("announcementId") or "")
        title = _TAG.sub("", str(a.get("announcementTitle") or ""))
        ts = a.get("announcementTime")
        event = classify_title(title)
        if event is None or not ann_id or not re.fullmatch(r"\d{6}", code) or not ts:
            continue
        # 巨潮的时间戳是披露日的北京 00:00
        d = (_dt.datetime.fromtimestamp(int(ts) / 1000, tz=_dt.UTC) + _dt.timedelta(hours=8)).date()
        out.append({"ann_id": ann_id, "code": code, "ann_date": d, "title": title, "event": event})
    return out


def month_windows(start: _dt.date, end: _dt.date) -> Iterator[tuple[_dt.date, _dt.date]]:
    """[start, end] 切成自然月(纯函数)."""
    cur = start
    while cur <= end:
        first_next = (cur.replace(day=1) + _dt.timedelta(days=32)).replace(day=1)
        yield cur, min(first_next - _dt.timedelta(days=1), end)
        cur = first_next


def _fetch_term(term: str, lo: _dt.date, hi: _dt.date) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    page = 1
    while True:
        r = requests.post(
            URL,
            data={
                "pageNum": page,
                "pageSize": PAGE_SIZE,
                "column": "szse",
                "tabName": "fulltext",
                "searchkey": term,
                "seDate": f"{lo.isoformat()}~{hi.isoformat()}",
                "isHLtitle": "true",
            },
            headers=_HEADERS,
            timeout=30,
        )
        r.raise_for_status()
        j = r.json()
        rows += j.get("announcements") or []
        if not j.get("hasMore"):
            return rows
        page += 1
        time.sleep(_SLEEP_S)


def run_fetch(start: _dt.date, end: _dt.date) -> dict[str, Any]:
    n, failed = 0, []
    for lo, hi in month_windows(start, end):
        rows: dict[str, dict[str, Any]] = {}
        for term in SEARCH_TERMS:
            try:
                for row in parse_rows(_fetch_term(term, lo, hi)):
                    rows[row["ann_id"]] = row
            except (requests.RequestException, ValueError) as e:
                failed.append(f"{lo:%Y-%m}:{term}:{type(e).__name__}")
        with db_session() as conn:
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO announcement_event_history (ann_id, code, ann_date, title, event) "
                    "VALUES (%(ann_id)s, %(code)s, %(ann_date)s, %(title)s, %(event)s) "
                    "ON CONFLICT (ann_id) DO UPDATE SET title = EXCLUDED.title, event = EXCLUDED.event",
                    list(rows.values()),
                )
            conn.commit()
        n += len(rows)
    out: dict[str, Any] = {"rows": n, "start": start.isoformat(), "end": end.isoformat()}
    if failed:
        out["error"] = f"巨潮取数失败 {failed[:5]}(共 {len(failed)} 处)"
    logger.info(f"announcement_events · {out}")
    return out


@scheduled_job(trigger="cron", operation="announcement_events_daily", hour=20, minute=50)
def job_announcement_events_daily() -> dict[str, Any]:
    """每日 20:50 · 全市场增持 / 终止定增公告增量(回看 7 天 · 幂等)."""
    t = today_cn()
    return run_fetch(t - _dt.timedelta(days=LOOKBACK_DAYS), t)


if __name__ == "__main__":  # pragma: no cover
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=HISTORY_START.isoformat())
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    print(
        run_fetch(
            _dt.date.fromisoformat(a.start),
            _dt.date.fromisoformat(a.end) if a.end else today_cn(),
        )
    )


__all__ = [
    "classify_title",
    "job_announcement_events_daily",
    "month_windows",
    "parse_rows",
    "run_fetch",
]
