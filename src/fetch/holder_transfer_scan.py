"""股东转让事件扫描(DEC-173 批3 A3 · ISSUE-O · 0 LLM · 每交易日 18:20)

⚠️ DEC-173 钦定(2026-08-08)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-173-post-v4-week1-fixes.md §12 A3 + migration 0116 docstring

## 治什么

实控人高位主动套现 = 治理维度**最强的单条信号**;而**询价转让**是大额减持最常用的通道之一
(300776 帝尔激光 2026-07-10 一次走 **11.22 亿**)。两路减持监控 —— `get_insider_trades`
(董监高级)与 `query_holder_trade`(集中竞价/大宗类)—— **双双查不到它**,因为它走
《股东询价转让计划书 / 定价情况 / 结果暨权益变动提示性公告》另一套披露通道。
现状是:**金额越大、越可能走这条通道、也就越查不到**。

## 怎么接

结构化接口(akshare / tushare)**都没有**询价转让(0116 docstring 逐一真核),只能翻**公告标题**。
2026-08-08 起逐票翻巨潮披露公告;
🔴 **DEC-230(2026-09-17)改 iFinD `report_query`**(与 `company_announcement` 同一接口 · 公告池 100 万/周,
不占基础池)。本 job:

1. 取 watch universe(active 持仓 ∪ 候选池 ∪ 方向 key_stocks)
2. **100 只一批**调 `report_query` 滚动窗口(默认 45 天)
3. 标题关键词分型 → transfer_type + stage,upsert 进 `holder_transfer_events`
4. 命中「实控人/控股股东 + 结果阶段」→ WARNING 一条;🔴 2026-10-18(审计 D-4 ·用户拍板(略)):
   原写「P0 推卡留给 event_sentinel」而哨兵从不读本表 ⇒ 只落库无出口。现:**持仓**命中 ⇒ 即时卡(每事件一张 · 台账去重);
   证据包「实控人 / 控股股东转让事件」段印近 10 日持仓 ∪ 候选池命中(`evidence_pack_render._holder_transfer_lines`)

### iFinD 口径(2026-09-17 真调 300776 @07-01~07-12 与表内巨潮行逐条对)

- **标题带「简称:」前缀**(`帝尔激光:股东询价转让计划书`)· 其余逐字相同 · 与 `company_announcement` 同样存原样
  ⇒ 主键 `(code, ann_date, title)` 与巨潮行不相撞;切换时巨潮行整体删除、用 iFinD 从 06-24 起重扫(CLI `--start` / `--purge-old`)。
- 公告日取 `reportDate`(个别公告 `ctime` 是前一晚 19:07、`reportDate` 记次日 —— 与 `company_announcement` 同口径)。
- **`url` 恒 NULL**:iFinD 的 `pdfURL` 带 token + userid + ip,是短时效签名链接,存下即在过期;
  原文走 `get_announcement_body(code, ann_date, title_contains)`。
- 多码一次请求时:坏码 / 某码窗口内无公告 ⇒ **只是不返回那只**,其余照常;**整批都无公告**才报 -4001。
  ⇒ 整批 -4001 在**同轮别的批有数据**时读成「这批窗口内无公告」;全部批都 -4001 ⇒ 读成源故障(全部记 failed)。

零新依赖 · 单批失败隔离 · 全程无判断(判断留给 LLM 裁决庭)。

## 反向面(交付前沿读写路径找过的「原来靠 X 兜底、现在不兜了」)

- **不改** `insider_trades_history` 与 `holder_trade` 的任何写入 —— 两张表口径不动,
  本表是**补集**不是替代。任何「合并呈现」只在 MCP 读侧做。
- **不存百分比**:公告里的持股比例分母会被可转债转股/股权激励改动(300776 公告写
  「降至 36.65%」,同分母可比实为 39.8419%→37.8502%,真实主动减持仅 1.9917pct)。
  存原文与股数,比例由调用方自己按同分母算。**这条写进了列注释,不只是文档。**
- 空结果语义:本 job 扫不到 ≠ 没发生(iFinD 挂了/窗口没覆盖)。job 回执分开报
  `scanned / failed / hit`,失败票数非零时**不得**被下游读成「这些票干净」。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import re
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import psycopg
from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import transactional
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

SCAN_LOOKBACK_DAYS = 45  # 覆盖「计划书→定价→结果」全过程(300776 实测跨 7 天 · 45 天留足重跑余量)
#: 一次请求的股票数(与 `announcement_job.BATCH_CODES` 同值:公告每票多行,批太大单块上千行)
BATCH_CODES = 100
SOURCE = "ifind_report_query"
#: 🔴 原「单轮上限 300 只」随 DEC-230 撤:它是给**逐票**调巨潮设的,而它按代码升序截断 ⇒
#:    注释说「其余顺延次日」,实际**每天截掉的都是同一批尾部**,尾部永远扫不到。改成分批调用后
#:    成本按批数涨(229 只 = 3 次请求),没有理由再截。

# ── 转让类型分型(按标题关键词 · 顺序即优先级)────────────────────────────
_TYPE_PATTERNS: tuple[tuple[str, str], ...] = (
    ("询价转让", "询价转让"),
    ("配售", "向特定对象配售"),
    ("协议转让", "协议转让"),
    ("转融通", "转融通出借"),
    ("大宗交易", "大宗交易转让"),
    ("权益变动", "权益变动"),
)
# ── 阶段分型(同一次转让会出 3-5 份公告 · 只有 result 是「钱已经落袋」)────
_STAGE_PATTERNS: tuple[tuple[str, str], ...] = (
    ("结果", "result"),
    ("完成", "result"),
    ("简式权益变动报告书", "result"),
    ("详式权益变动报告书", "result"),
    ("定价", "pricing"),
    ("计划书", "plan"),
    ("计划", "plan"),
    ("核查报告", "review"),
    ("提示性公告", "other"),
)
_CONTROLLER_RE = re.compile(r"(实际控制人|控股股东|实控人)")
# 标题里偶尔带「转让价格 146.08 元/股」「转让 768 万股」这类数字 · 解析得到才存,解析不到 NULL
_PRICE_RE = re.compile(r"(?:转让价格?|价格)\s*(?:为)?\s*([0-9]+(?:\.[0-9]+)?)\s*元")
_SHARES_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*(万股|股)")

_UNIVERSE_SQL = """
SELECT DISTINCT code FROM (
    SELECT code FROM holdings WHERE closed_at IS NULL
    UNION
    SELECT code FROM candidate_pool WHERE removed_at IS NULL
    UNION
    SELECT ks->>'code' AS code FROM active_directions ad,
           jsonb_array_elements(COALESCE(ad.key_stocks, '[]'::jsonb)) ks
    WHERE ad.status = 'active' AND ks->>'code' IS NOT NULL
    UNION
    -- 2026-10-18(审计 D-10):当日主线页成员(16:20 已写)· 当晚第一次上桌的龙头 / 点火簇成员也在扫描面里
    SELECT leader_code AS code FROM market_mainline_daily
          WHERE trade_date = (SELECT max(trade_date) FROM market_mainline_daily) AND leader_code IS NOT NULL
    UNION SELECT h->>'code' AS code FROM market_mainline_daily m, jsonb_array_elements(COALESCE(m.hit_codes, '[]'::jsonb)) h
          WHERE m.trade_date = (SELECT max(trade_date) FROM market_mainline_daily) AND h->>'code' IS NOT NULL
) u
WHERE code ~ '^[0-9]{6}$'
ORDER BY code
"""

_UPSERT_SQL = """
INSERT INTO holder_transfer_events
    (code, ann_date, title, transfer_type, stage, url,
     change_shares, change_amount, transfer_price, holder_name, is_controller, source)
VALUES (%(code)s, %(ann_date)s, %(title)s, %(transfer_type)s, %(stage)s, %(url)s,
        %(change_shares)s, %(change_amount)s, %(transfer_price)s, %(holder_name)s,
        %(is_controller)s, %(source)s)
ON CONFLICT (code, ann_date, title) DO UPDATE SET
    transfer_type = EXCLUDED.transfer_type,
    stage = EXCLUDED.stage,
    url = EXCLUDED.url,
    change_shares = COALESCE(EXCLUDED.change_shares, holder_transfer_events.change_shares),
    transfer_price = COALESCE(EXCLUDED.transfer_price, holder_transfer_events.transfer_price),
    is_controller = COALESCE(EXCLUDED.is_controller, holder_transfer_events.is_controller),
    source = EXCLUDED.source
"""

_TABLE_CODES_SQL = "SELECT DISTINCT code FROM holder_transfer_events ORDER BY code"
_SOURCE_COUNT_SQL = (
    "SELECT source, count(*) AS n, min(ann_date) AS first, max(ann_date) AS last "
    "FROM holder_transfer_events WHERE source <> %(src)s GROUP BY source ORDER BY source"
)
_PURGE_SQL = "DELETE FROM holder_transfer_events WHERE source <> %(src)s"


# ── 纯函数层(可单测 · 无 IO)────────────────────────────────────────────


def classify_title(title: str) -> dict[str, Any] | None:
    """公告标题 → {transfer_type, stage, is_controller, transfer_price, change_shares} · 非转让类返 None.

    ⚠️「权益变动」单独一型:它可能是转让,也可能是可转债转股稀释导致的**被动**变动 ——
    分型不等于判断,判断留给裁决庭。这里只如实标类型,不替它下结论。
    """
    t = str(title or "")
    if not t:
        return None
    ttype: str | None = None
    for kw, name in _TYPE_PATTERNS:
        if kw in t:
            ttype = name
            break
    if ttype is None:
        return None
    stage = "other"
    for kw, name in _STAGE_PATTERNS:
        if kw in t:
            stage = name
            break
    price = None
    if m := _PRICE_RE.search(t):
        price = float(m.group(1))
    shares = None
    if m2 := _SHARES_RE.search(t):
        v = float(m2.group(1))
        shares = int(v * 10000) if m2.group(2) == "万股" else int(v)
    return {
        "transfer_type": ttype,
        "stage": stage,
        "is_controller": bool(_CONTROLLER_RE.search(t)),
        "transfer_price": price,
        "change_shares": shares,
    }


def is_high_signal(row: dict[str, Any]) -> bool:
    """值得 WARNING 的组合 = 实控人/控股股东 × 已落袋阶段(计划书阶段不喊 · 常有取消)."""
    return bool(row.get("is_controller")) and str(row.get("stage")) == "result"


def build_events(code: str, disclosures: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """一只票的公告行 → 待 upsert 的转让事件(非转让类丢弃 · 纯函数)."""
    out: list[dict[str, Any]] = []
    for r in disclosures:
        cls = classify_title(r["title"])
        if cls is None:
            continue
        out.append(
            {
                "code": code,
                "ann_date": r["ann_date"],
                "title": r["title"][:500],
                "url": None,  # pdfURL 是短时效签名链接 · 不存(见模块 docstring)
                "change_amount": None,  # 标题里几乎不带总金额 · 一律 NULL 不推导
                "holder_name": None,  # 标题不稳定给股东名 · 留 NULL(正文解析不在本批范围)
                "source": SOURCE,
                **cls,
            }
        )
    return out


# ── IO 层 ───────────────────────────────────────────────────────────────


def _fetch_universe(conn: psycopg.Connection[Any]) -> list[str]:
    # 行访问走 cursor 级 dict_row 收口(2026-07-19 P0-1 治本约定 · 双端消费任意连接行为一致)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_UNIVERSE_SQL)
        return [str(r["code"]) for r in cur.fetchall()]


def _parse_day(v: Any) -> _dt.date | None:
    try:
        return _dt.date.fromisoformat(str(v or "")[:10])
    except ValueError:
        return None


def disclosures_by_code(
    codes: list[str],
    start: _dt.date,
    end: _dt.date,
    *,
    report_query: Callable[[list[str], str, str], list[dict[str, Any]]] | None = None,
) -> tuple[dict[str, list[dict[str, Any]]], list[str]]:
    """iFinD `report_query` 分批 → `({code: [{title, ann_date}]}, 读失败的码)`.

    - 单批异常(网络 / token / 配额)⇒ 该批的码全记失败,其余批照常
    - 整批 -4001:同轮别的批有数据 ⇒ 读成「这批窗口内无公告」;**没有任何一批有数据** ⇒
      读成源故障,这些码也记失败(-4001 是歧义码,不能在金丝雀全灭时读成「干净」)
    """
    if report_query is None:
        from src.fetch.ifind_http import ths_report_query  # noqa: PLC0415

        report_query = ths_report_query
    from src.fetch.code_normalize import normalize_to_tushare  # noqa: PLC0415

    by_code: dict[str, list[dict[str, Any]]] = {}
    failed: list[str] = []
    no_data: list[str] = []
    any_rows = False
    for i in range(0, len(codes), BATCH_CODES):
        batch = codes[i : i + BATCH_CODES]
        try:
            rows = report_query(
                [normalize_to_tushare(c) for c in batch], start.isoformat(), end.isoformat()
            )
        except Exception as e:  # noqa: BLE001 · 单批隔离(一批挂不拖垮全轮)
            if "errorcode=-4001" in str(e):
                no_data.extend(batch)
                continue
            failed.extend(batch)
            logger.warning(
                f"holder_transfer_scan · 批 {i // BATCH_CODES}({len(batch)} 只)读取失败 · "
                f"{type(e).__name__}: {e!s:.120}"
            )
            continue
        wanted = set(batch)
        for r in rows:
            code = str(r.get("thscode") or "").split(".")[0]
            title = str(r.get("reportTitle") or "").strip()
            day = _parse_day(r.get("reportDate"))
            if code not in wanted or not title or day is None:
                continue
            any_rows = True
            by_code.setdefault(code, []).append({"title": title, "ann_date": day})
    if no_data and not any_rows:
        logger.warning(
            f"holder_transfer_scan · 全部批次 -4001 且无任何一批有数据 ⇒ 读成源故障 · "
            f"{len(no_data)} 只记失败(不读成「窗口内无公告」)"
        )
        failed.extend(no_data)
    return by_code, failed


def _scan(
    conn: psycopg.Connection[Any],
    codes: list[str],
    start: _dt.date,
    end: _dt.date,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    by_code, failed_codes = disclosures_by_code(codes, start, end)
    failed = set(failed_codes)
    hit = high = 0
    highlights: list[str] = []
    for code in codes:
        if code in failed:
            continue
        for params in build_events(code, by_code.get(code, [])):
            if not dry_run:
                conn.execute(_UPSERT_SQL, params)
            hit += 1
            if is_high_signal(params):
                high += 1
                highlights.append(f"{code} {params['ann_date']} {params['title'][:40]}")
    if high:
        logger.warning(
            f"holder_transfer_scan · ⚠️ 实控人/控股股东**已落袋**转让 {high} 条 —— "
            f"治理维度最强单条信号 · {'; '.join(highlights[:5])}"
        )
    logger.info(
        f"holder_transfer_scan · universe={len(codes)} scanned={len(codes) - len(failed)} "
        f"failed={len(failed)} hit={hit} controller_result={high} · 窗口 {start}~{end}"
        + (f" · 失败票:{','.join(failed_codes[:10])}" if failed_codes else "")
        + (" · dry-run 未写" if dry_run else "")
    )
    return {
        "window": [start.isoformat(), end.isoformat()],
        "universe_n": len(codes),
        "scanned": len(codes) - len(failed),
        "failed": len(failed),
        "failed_codes": failed_codes[:20],
        "hit": hit,
        "controller_result": high,
        "highlights": highlights[:10],
        "dry_run": dry_run,
    }


@transactional(operation="holder_transfer_scan")
def run_holder_transfer_scan(
    conn: psycopg.Connection[Any], lookback_days: int = SCAN_LOOKBACK_DAYS
) -> dict[str, Any]:
    """扫 watch universe 的转让类公告 → 落 holder_transfer_events · 返回执.

    回执三数**分开报**(scanned / failed / hit):failed 非零时下游禁把「没命中」
    读成「这些票干净」(空结果 ≠ 事实为空 · 同 DEC-173 批2 快讯空结果分型的教训)。
    """
    today = today_cn()
    out = _scan(conn, _fetch_universe(conn), today - timedelta(days=lookback_days), today)
    try:
        out["holding_cards"] = push_holding_controller_results(conn, today)
    except Exception as e:  # noqa: BLE001 · 推卡失败不拖落库(如实进回执)
        logger.error(f"holder_transfer_scan · 持仓即时卡失败 · {type(e).__name__}: {e!s:.150}")
        out["holding_cards"] = {"error": f"{type(e).__name__}: {e!s:.150}"}
    return {"date": today.isoformat(), **out}


#: 持仓即时卡只看最近几天公告(扫描窗 45 天,旧事件不再补推)
HOLDING_CARD_RECENT_DAYS = 5

_SQL_HOLDING_CONTROLLER_RESULTS = """
SELECT e.code, COALESCE(s.name, e.code) AS name, e.ann_date, e.title, e.transfer_type, e.holder_name,
       e.change_amount, e.transfer_price
FROM holder_transfer_events e
JOIN holdings h ON h.code = e.code AND h.closed_at IS NULL
LEFT JOIN stocks s ON s.code = e.code
WHERE e.is_controller IS TRUE AND e.stage = 'result' AND e.ann_date >= %(since)s
ORDER BY e.ann_date DESC, e.code
"""


def push_holding_controller_results(conn: Any, today: _dt.date) -> dict[str, Any]:
    """持仓 × 实控人 / 控股股东 × 结果阶段 ⇒ 即时卡(每 `code+ann_date` 一张 · alert_history 已有同键即跳过 · 审计 D-4)."""
    from src.feishu.alerts import send_card_with_history
    from src.feishu.cards import CardPayload

    rows = conn.execute(
        _SQL_HOLDING_CONTROLLER_RESULTS, {"since": today - timedelta(days=HOLDING_CARD_RECENT_DAYS)}
    ).fetchall()
    sent: list[str] = []
    skipped = 0
    for r in rows:
        r = dict(r) if not isinstance(r, dict) else r
        key = f"holder_transfer:{r['code']}:{r['ann_date']}"
        seen = conn.execute(
            "SELECT 1 FROM alert_history WHERE alert_key = %s LIMIT 1", (key,)
        ).fetchone()
        if seen:
            skipped += 1
            continue
        amt = f" · 金额 {float(r['change_amount']) / 1e8:.2f} 亿" if r.get("change_amount") else ""
        px = f" · 转让价 {r['transfer_price']}" if r.get("transfer_price") else ""
        payload = CardPayload(
            template="C",
            urgency="urgent",
            title=f"🏛 持仓实控人 / 控股股东转让已落袋 · {r['code']} {r['name']}"[:200],
            info_lines=[
                f"{r['ann_date']} · {r.get('transfer_type') or '转让'} · 结果阶段 · {r.get('holder_name') or '实控人 / 控股股东'}{amt}{px}",
                f"公告:{str(r['title'])[:80]}",
            ],
            guidance=[
                "1. 这是事实不是指令(0-LLM · 红线 8):治理维度最强的单条信号之一,卖不卖由盘中执行官按持仓剧本裁 / 当晚庭段 A 补终态",
                "2. 原文:`get_announcement_body(code, ann_date, title_contains)`;同票近 10 日事件见当晚证据包「实控人 / 控股股东转让事件」段",
            ],
            project_action_block=(
                "🏛 **持仓实控人 / 控股股东转让(结果阶段)即时卡**(审计 D-4 · 2026-10-18 起 · 每事件一张)"
            ),
            priority="high",
        )
        st = send_card_with_history(payload, key)
        sent.append(f"{r['code']}:{r['ann_date']}:{st}")
    return {"candidates": len(rows), "sent": sent, "skipped_seen": skipped}


@transactional(operation="holder_transfer_backfill")
def backfill(conn: psycopg.Connection[Any], start: _dt.date, *, dry_run: bool) -> dict[str, Any]:
    """切换回扫:宇宙 = 当前 watch universe ∪ 表内出现过的码(宇宙随时间变,老事件的码可能已不在)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_TABLE_CODES_SQL)
        table_codes = {str(r["code"]) for r in cur.fetchall()}
    codes = sorted(set(_fetch_universe(conn)) | table_codes)
    return _scan(conn, codes, start, today_cn(), dry_run=dry_run)


@transactional(operation="holder_transfer_purge_old")
def purge_old_sources(conn: psycopg.Connection[Any], *, dry_run: bool) -> dict[str, Any]:
    """删非 iFinD 行(DEC-230 一表一源)· 先列出要删什么(铁律 46.2)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SOURCE_COUNT_SQL, {"src": SOURCE})
        plan = [
            {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(r).items()}
            for r in cur.fetchall()
        ]
    deleted = 0
    if not dry_run and plan:
        deleted = conn.execute(_PURGE_SQL, {"src": SOURCE}).rowcount
    logger.info(
        f"holder_transfer_scan · purge_old · plan={plan} · deleted={deleted} · dry_run={dry_run}"
    )
    return {"plan": plan, "deleted": deleted, "dry_run": dry_run}


@scheduled_job(
    trigger="cron",
    operation="holder_transfer_scan",
    trading_day_only=True,
    hour=18,
    minute=20,
    day_of_week="mon-fri",
)
def job_holder_transfer_scan() -> dict[str, Any]:
    """每交易日 18:20 扫股东转让公告(EOD 公告多在 17:00-20:00 出 · 早于 20:08 证据包与 00:01 夜链)."""
    return run_holder_transfer_scan()  # type: ignore[call-arg]  # @transactional 注入 conn


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="股东转让公告扫描(iFinD report_query)")
    ap.add_argument("--start", help="回扫起点 YYYY-MM-DD(宇宙 ∪ 表内码 · 到今天)")
    ap.add_argument("--purge-old", action="store_true", help="删非 iFinD 行(DEC-230)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.start:
        print(backfill(_dt.date.fromisoformat(a.start), dry_run=a.dry_run))  # type: ignore[call-arg]
    if a.purge_old:
        print(purge_old_sources(dry_run=a.dry_run))  # type: ignore[call-arg]
    if not a.start and not a.purge_old:
        print(run_holder_transfer_scan())  # type: ignore[call-arg]
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
