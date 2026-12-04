"""公司公告采集(B2 · iFinD `report_query` 主源 · 0-LLM · 2026-08-29)

## 它替代了什么

证据包 §1.6 的「公告」此前读的是 `cls_telegraph`(财联社快讯),
`ANN_SOURCE_TAG` 自己写着「官方公告增量批2接」= **当时就知道这是代替品**。
快讯是**新闻**不是**公告**:有编辑取舍、有延迟、不覆盖全部披露 ——
拿它当公告用,等于把「媒体报道了什么」当成「公司披露了什么」。

而「拿不到官方公告」这条结论(`PAID-SOURCE-INTERFACE-MATRIX-2026-08-11` 判
「不是设计疏漏,是能力边界」)**是从我们的接线推出来的**:iFinD 12 个接口
只接了 10 个,没接的两个之一正是 `report_query`。真调两分钟就推翻了。

## 宇宙 = 我们今晚真的在看的票

不拉全 A:公告对判断有用的前提是**我们在看这只票**,而全 A 每天数千条公告
既烧配额又没有读方(铁律 36.2「放进容器 ≠ 有人消费」)。

🔴 2026-10-09 订正(盯 10-08 夜链查出):原宇宙 = 持仓 ∪ 候选池,写的是「与证据包同一批票」——
那是 08-29 的事实;09-07 候选池已不是下注面(DEC-218 · 218 只 soft remove),证据包宇宙改成按优先级
排的 ≤320 只 + 当日 F0。于是 22:50 增量包「交易所正式公告」段的过滤面(key_stocks ∪ 持仓 ∪ F0 · 10-08 夜 293 只)
里大多数票**根本没被抓过公告**(10-08 全库当日 75 条、段4 只命中 5 条且全是持仓 / 少数旧池票)。
⇒ 宇宙 = 持仓 ∪ 候选池 ∪ 最近一日证据包宇宙 ∪ 当日 F0 ∪ 活腿 / 未终结预案的票 ∪ active 方向 key_stocks
(读失败的源只少那一源 · 不毁宇宙)。

## 增量窗口

每次回看 `LOOKBACK_DAYS` 个自然日(默认 5)—— 覆盖周末与节假日空档,
`seq` 幂等 ⇒ 重叠部分不会产生第二行。

⚠️ **不存 `pdfURL`**:它带 token+userid+ip,是短时效签名链接,
存下来的那一刻就在过期,而**一个过期的链接看起来和有效的一模一样**。
需要原文时按 `seq` 重取。
"""

from __future__ import annotations

import datetime as _dt
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import now_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 每次回看的自然日数(覆盖周末/节假日空档 · seq 幂等所以重叠无害)
LOOKBACK_DAYS = 5
#: 单次请求的股票数上限 —— iFinD 多码一次请求,但响应是一个大块,
#: 批太大时单块行数上千,解析与配额都不好控。100 是与 `_ifind_endgame_spot_df`(400)
#: 同量级的保守值:公告每票多行,而行情每票一行。
BATCH_CODES = 100

_UNIVERSE_SQL = """
SELECT DISTINCT code FROM (
    SELECT code FROM holdings WHERE closed_at IS NULL
    UNION
    SELECT code FROM candidate_pool WHERE removed_at IS NULL
) u
ORDER BY code
"""
#: 2026-10-09 · 宇宙补源(每源单独读 · 失败只少这一源):证据包宇宙 / 当日 F0 / 活腿 / 未终结预案 / 方向研究票
_UNIVERSE_EXTRA_SQL: tuple[tuple[str, str], ...] = (
    (
        "evidence_pack",
        "SELECT DISTINCT code FROM evidence_pack_daily "
        "WHERE trade_date = (SELECT max(trade_date) FROM evidence_pack_daily)",
    ),
    (
        "shortlist",
        "SELECT DISTINCT code FROM shortlist_daily "
        "WHERE trade_date = (SELECT max(trade_date) FROM shortlist_daily)",
    ),
    (
        "live_leg",
        "SELECT DISTINCT code FROM trigger_ledger WHERE status IN ('armed', 'pending_arm')",
    ),
    (
        "live_plan",
        "SELECT DISTINCT code FROM trade_plans "
        "WHERE status IN ('provisional', 'born', 'armed', 'triggered', 'partial')",
    ),
    (
        "key_stocks",
        "SELECT DISTINCT jsonb_array_elements(key_stocks)->>'code' AS code "
        "FROM active_directions WHERE status = 'active'",
    ),
)


def load_universe(conn: Any) -> list[str]:
    """公告宇宙(持仓 ∪ 候选池 ∪ 补源)· 6 位数字码去重排序 · 补源读失败只少那一源(WARNING 留痕)."""
    codes: set[str] = {str(dict(r)["code"]) for r in conn.execute(_UNIVERSE_SQL).fetchall()}
    for name, sql in _UNIVERSE_EXTRA_SQL:
        try:
            with conn.transaction():
                codes |= {str(dict(r)["code"] or "") for r in conn.execute(sql).fetchall()}
        except Exception as e:  # noqa: BLE001 · 单源读失败不毁宇宙
            logger.warning(
                f"announcement_job · 宇宙补源 {name} 读取失败 · {type(e).__name__}: {e!s:.100}"
            )
    return sorted(c for c in codes if len(c) == 6 and c.isdigit())


_UPSERT_SQL = """
INSERT INTO company_announcement
    (seq, code, ann_date, published_at, title, sec_name, source_vendor)
VALUES (%(seq)s, %(code)s, %(ann_date)s, %(published_at)s, %(title)s, %(sec_name)s, %(vendor)s)
ON CONFLICT (seq) DO UPDATE SET
    title = EXCLUDED.title,
    ann_date = EXCLUDED.ann_date,
    published_at = EXCLUDED.published_at
"""


def _to_ths(code: str) -> str:
    """六位码 → iFinD thscode(与 intel_jobs._to_ths_endgame 同规则)"""
    c = str(code).strip()
    if c.startswith(("60", "68", "９")) or c.startswith("5"):
        return f"{c}.SH"
    if c.startswith(("4", "8", "92")):
        return f"{c}.BJ"
    return f"{c}.SZ"


def _from_ths(thscode: str) -> str:
    return str(thscode).split(".")[0]


def _parse_ts(v: Any) -> _dt.datetime | None:
    s = str(v or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return _dt.datetime.strptime(s, fmt).replace(tzinfo=now_cn().tzinfo)
        except ValueError:
            continue
    return None


def query_window(today: _dt.date, lookback_days: int = LOOKBACK_DAYS) -> tuple[_dt.date, _dt.date]:
    """iFinD `report_query` 按**公告日**(`reportDate`)查的窗口(纯函数).

    - 起点:🔴 2026-10-09(长假普查)N 自然日与 ⌊N×5/7⌋ 交易日取更早(原 5 自然日盖不住国庆 ⇒ 09-30 晚间与
      假期里挂出的公告节后首日拉不到 · seq 幂等所以重叠无害 · 平常周与原口径相同)
    - 终点:🔴 2026-10-28 = **次一交易日**(读日历失败 ⇒ 今天 +1)—— 盘后披露的公告日大多记成次一交易日
      (10 月 15:30 后发布的 5,816 条里 4,868 条 = 84%),原窗口止于今天 ⇒ 当晚 17:15 / 22:40 两班都抓不到、
      次日 17:15 才入库:夜链(00:01)读的增量包段4 / 证据包公告面当晚基本是空的(10-27 夜 688378 奥来德 17:22 ·
      002273 水晶光电 16:15 两份三季报漏收 · 研判场 #1021 ④ · 全库 `ann_date > 入库日` 的行 = 0)。
      查未来日期无害:只返回已经发布的公告。
    """
    from src.calendar.trade_calendar import lookback_floor, next_trading_day

    begin = lookback_floor(today, lookback_days)
    try:
        end = max(today + _dt.timedelta(days=1), next_trading_day(today))
    except Exception:  # noqa: BLE001 · 日历没载入 ⇒ 至少 +1 天(周五盘后记周一的那批由次日这班补)
        end = today + _dt.timedelta(days=1)
    return begin, end


def fetch_announcements(
    *, lookback_days: int = LOOKBACK_DAYS, now: _dt.datetime | None = None
) -> dict[str, Any]:
    """拉公告宇宙(`load_universe`)的公告 → PG `company_announcement`(幂等 · 返统计)"""
    from src.fetch.ifind_http import ths_report_query

    n = now or now_cn()
    begin, end = query_window(n.date(), lookback_days)
    written = 0
    codes: list[str] = []
    batches_failed = 0
    with db_session() as conn:
        codes = load_universe(conn)
        if not codes:
            logger.warning("announcement_job · 宇宙为空(持仓 ∪ 候选池 ∪ 补源 0 只)· 本轮不拉")
            return {"universe": 0, "written": 0, "batches_failed": 0}
        for i in range(0, len(codes), BATCH_CODES):
            batch = codes[i : i + BATCH_CODES]
            try:
                rows = ths_report_query(
                    [_to_ths(c) for c in batch], begin.isoformat(), end.isoformat()
                )
            except Exception as e:  # noqa: BLE001 · 单批失败不毁整轮(其余批照拉)
                batches_failed += 1
                logger.error(
                    f"announcement_job · 批 {i // BATCH_CODES} 拉取失败({len(batch)} 只)· "
                    f"{type(e).__name__}: {e!s:.160}"
                )
                continue
            for r in rows:
                seq = str(r.get("seq") or "").strip()
                code = _from_ths(r.get("thscode") or "")
                title = str(r.get("reportTitle") or "").strip()
                ann_date = _parse_ts(r.get("reportDate"))
                # 🔴 三缺一即跳过:没有 seq 就没有幂等键、没有标题的公告等于没有公告、
                #    没有日期无法进任何时间窗。**跳过并计数,不写半条**。
                if not seq or not code or not title or ann_date is None:
                    continue
                conn.execute(
                    _UPSERT_SQL,
                    {
                        "seq": seq,
                        "code": code,
                        "ann_date": ann_date.date(),
                        "published_at": _parse_ts(r.get("ctime")),
                        "title": title,
                        "sec_name": r.get("secName"),
                        "vendor": "ifind",
                    },
                )
                written += 1
        conn.commit()
    logger.info(
        f"announcement_job · 宇宙 {len(codes)} 只 · 窗口 {begin}~{end} · 写 {written} 条"
        + (f" · **{batches_failed} 批失败**" if batches_failed else "")
    )
    return {
        "universe": len(codes),
        "written": written,
        "batches_failed": batches_failed,
        "window": [begin.isoformat(), end.isoformat()],
    }


@scheduled_job(
    trigger="cron",
    operation="company_announcement",
    trading_day_only=True,
    hour=17,
    minute=15,
    day_of_week="mon-fri",
)
def job_company_announcement() -> dict[str, Any]:
    """每交易日 17:15 · 公司公告增量(B2 · iFinD 主源).

    17:15 的理由:A 股公告集中在 **收盘后 16:00-20:00** 发布(实测 XXXXXX 的
    `ctime` 多在 20:4x),这一轮保证「今天白天之前的都在」,赶 20:08 证据包;
    当晚 17:15 之后发的由 22:40 那一轮(`job_company_announcement_late`)接。
    """
    try:
        return {"status": "success", **fetch_announcements()}
    except Exception as e:  # noqa: BLE001
        logger.error(f"announcement_job · 失败 · {type(e).__name__}: {e!s:.200}")
        return {"status": "error", "error": f"{type(e).__name__}: {e!s:.150}"}


@scheduled_job(
    trigger="cron",
    operation="company_announcement_late",
    trading_day_only=True,
    hour=22,
    minute=40,
    day_of_week="mon-fri",
)
def job_company_announcement_late() -> dict[str, Any]:
    """每交易日 22:40 · 当晚公告补抓(2026-10-09 加 · 赶 22:50 增量包段4).

    🔴 原 17:15 docstring 的前提「当晚再排一轮没有读方」在 08-31 增量包加「交易所正式公告」段之后就不成立了:
    22:50 增量包 → 夜链庭(段 C 公告类补查的线索)→ 次晨哨兵都读它。17:15 之后发的公告
    (实测 XXXXXX `ctime` 多在 20:4x)原要等次日 17:15 才进库,10-08 夜增量包段4 只有 5 条。
    同函数同宇宙 · seq 幂等(与 17:15 重叠部分不产生第二行)。
    """
    try:
        return {"status": "success", **fetch_announcements()}
    except Exception as e:  # noqa: BLE001
        logger.error(f"announcement_job(22:40)· 失败 · {type(e).__name__}: {e!s:.200}")
        return {"status": "error", "error": f"{type(e).__name__}: {e!s:.150}"}


__all__ = [
    "fetch_announcements",
    "job_company_announcement",
    "job_company_announcement_late",
    "load_universe",
]
