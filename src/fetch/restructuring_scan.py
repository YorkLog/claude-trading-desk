"""重组 / 资产注入 / 控制权变更线索(全市场 · 近 5 日 · 0-LLM · DEC-229 ③ · 2026-09-16)

## 它治的病(用户 2026-09-16 晚:(略))

现查(2026-09-16):`config/intraday_catalyst_keywords.yaml` high 档早就有 重组 / 收购 / 借壳 / 资产注入 /
控制权,但 `event_sentinel` 与 `overnight_scan` 只扫**观察集**(持仓 ∪ 候选池),`company_announcement`
也只抓观察集 ⇒ 观察集外的重组一条都进不来;而 `cls_telegraph` 是全市场(近 7 天 25,352 条,
重组类命中 97 条:嘉事堂控制权变更完成 · 帅丰电器现金收购构成重大资产重组 · 华锡有色筹划控制权变更停牌 ·
贵州燃气页岩气资产注入 …)—— **原料在库里,只是没有一页把它端出来**。

## 定(证据不设闸 · 闸在动作 · DEC-227)

每日 19:58 从 `cls_telegraph` 抽近 5 日**主体码**(`telegraph_roles.subject_codes` · 被点名的财务顾问 /
交易对手不算)命中五类词的快讯,按 code 去重(取最新一条 · 记命中次数),附 `stocks` 真名 / 总市值 /
20 日涨幅 / 是否已在方向图 · 候选池 · 持仓,落 `intraday_analysis(task_id='restructuring_scan')`,
证据包在「慢涨盲区」页旁边渲染一页。**只摆事实**:是不是真增量、上不上桌,归研判场新簇立项位与周日正研
(R6 尺照判);本模块不新增任何闸、不改候选面定义。

⚠️ 「终止 / 撤回 / 未通过」类同样收(标 `negative=true`)—— 终止重组也是事件,只是方向相反。
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.db.pool import db_session
from src.fetch.telegraph_roles import load_names, subject_codes
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 五类词 · 顺序 = 卡面排序(筹划重组最前)· 正则只对**标题**判(标题是快讯的主语句)
KIND_PATTERNS: tuple[tuple[str, str], ...] = (
    ("筹划重组", r"筹划.{0,12}重组|重大资产重组|发行股份.{0,8}购买资产|购买.{0,12}资产"),
    ("资产注入/置换", r"资产注入|注入.{0,8}资产|资产置换|资产置出"),
    ("吸收合并/借壳", r"吸收合并|借壳|换股合并"),
    ("控制权变更", r"控制权.{0,6}变更|实际控制人.{0,6}变更|控股股东.{0,6}变更|易主|要约收购"),
    ("停牌", r"停牌"),
)
NEGATIVE_PATTERN = r"终止|撤回|未通过|否决|失败|取消"
WINDOW_DAYS = 5
TASK_ID = "restructuring_scan"


#: 🔴 2026-10-14(`pending_work #924` ⑤ · 铁律 50 ⑥ 查准):某类命中落在这些片段里 = 不是本类事件 ——
#:    先剔片段再重判本类,剔完仍命中照收(同一标题另有真事件不误杀)。全史命中清单(restructuring_scan 全部行):
#:    「停牌 ∧ 转债」3 条全是可转债停牌 / 转股停牌(XXXXXX 大参转债摘牌 · XXXXXX / XXXXXX 转股停牌);
#:    「易主」无控制权字样 2 条 —— XXXXXX「A 股『股王』易主」是误标,**XXXXXX「经纬股份拟易主中国软件国际子公司」是真
#:    控制权变更** ⇒ 只剔「股王…易主」,不剔裸「易主」。
FALSE_HIT_SPANS: dict[str, str] = {
    "控制权变更": r"股王.{0,3}易主",
    "停牌": r"转债[^。;;]{0,60}?停牌",
}


def classify_restructuring(title: str) -> tuple[list[str], bool]:
    """纯函数:标题 → (命中的类别列表, 是否终止类)· 单测."""
    t = title or ""
    kinds = [
        k
        for k, pat in KIND_PATTERNS
        if re.search(pat, t)
        and (k not in FALSE_HIT_SPANS or re.search(pat, re.sub(FALSE_HIT_SPANS[k], "", t)))
    ]
    negative = bool(kinds) and bool(re.search(NEGATIVE_PATTERN, t))
    return kinds, negative


def _title_regex() -> str:
    return "|".join(f"({pat})" for _, pat in KIND_PATTERNS)


def dedupe_latest_per_code(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """纯函数:同 code 多条 ⇒ 取最新一条,记 `hits`(命中次数)与 `kinds` 并集 · 单测.

    每行需含 `code` / `publish_ts` / `kinds` / `negative` / `title`。
    """
    out: dict[str, dict[str, Any]] = {}
    for r in sorted(rows, key=lambda x: str(x.get("publish_ts") or ""), reverse=True):
        code = str(r.get("code") or "")
        if not code:
            continue
        if code not in out:
            out[code] = {**r, "hits": 1, "kinds": list(r.get("kinds") or [])}
            continue
        cur = out[code]
        cur["hits"] += 1
        for k in r.get("kinds") or []:
            if k not in cur["kinds"]:
                cur["kinds"].append(k)
    return out


_SQL_CLS = """
SELECT id, publish_ts, title, matched_codes
FROM cls_telegraph
WHERE publish_ts >= %(since)s
  AND matched_codes IS NOT NULL AND array_length(matched_codes, 1) >= 1
  AND title ~ %(rx)s
ORDER BY publish_ts DESC
LIMIT 600
"""

_SQL_QUOTES = """
WITH latest AS (
    SELECT DISTINCT ON (code) code, trade_date, close, mcap_yi
    FROM daily_quotes WHERE code = ANY(%(codes)s) AND close IS NOT NULL
    ORDER BY code, trade_date DESC
), back AS (
    SELECT q.code, q.close AS close20
    FROM daily_quotes q
    JOIN latest l ON l.code = q.code
    WHERE q.trade_date = (
        SELECT trade_date FROM daily_quotes q2
        WHERE q2.code = q.code AND q2.trade_date < l.trade_date AND q2.close IS NOT NULL
        ORDER BY q2.trade_date DESC OFFSET 19 LIMIT 1
    )
)
SELECT l.code, l.trade_date, l.close, l.mcap_yi,
       CASE WHEN b.close20 > 0 THEN round(((l.close / b.close20 - 1) * 100)::numeric, 2) END AS pct_20d
FROM latest l LEFT JOIN back b ON b.code = l.code
"""

_SQL_FLAGS = """
SELECT 'dir' AS kind, e->>'code' AS code, ad.direction_key AS label
  FROM active_directions ad, jsonb_array_elements(COALESCE(ad.key_stocks, '[]'::jsonb)) e
 WHERE ad.status = 'active' AND (e->>'code') = ANY(%(codes)s)
UNION ALL
SELECT 'pool', code, source FROM candidate_pool WHERE removed_at IS NULL AND code = ANY(%(codes)s)
UNION ALL
SELECT 'held', code, 'holding' FROM holdings WHERE closed_at IS NULL AND code = ANY(%(codes)s)
"""


def run_restructuring_scan(now: datetime | None = None) -> dict[str, Any]:
    """主流程 · 返如实计数(证据包读 PG 行;本函数不推卡 · 不判真假)."""
    n = now or now_cn()
    since = n - timedelta(days=WINDOW_DAYS)
    with db_session() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_CLS, {"since": since, "rx": _title_regex()})
            raw = [dict(r) for r in cur.fetchall()]
        names = load_names(conn, [c for r in raw for c in (r.get("matched_codes") or [])])
        rows: list[dict[str, Any]] = []
        for r in raw:
            title = str(r.get("title") or "")
            kinds, negative = classify_restructuring(title)
            if not kinds:
                continue
            mc = [str(c) for c in (r.get("matched_codes") or [])]
            for code in subject_codes(mc, title=title, names=names):
                rows.append(
                    {
                        "code": code,
                        "name": names.get(code),
                        "publish_ts": r["publish_ts"].isoformat()
                        if hasattr(r["publish_ts"], "isoformat")
                        else str(r["publish_ts"]),
                        "title": title[:90],
                        "kinds": kinds,
                        "negative": negative,
                        "cls_id": r.get("id"),
                    }
                )
        by_code = dedupe_latest_per_code(rows)
        codes = sorted(by_code)
        if codes:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(_SQL_QUOTES, {"codes": codes})
                for q in cur.fetchall():
                    e = by_code.get(str(q["code"]))
                    if e is None:
                        continue
                    e["close"] = float(q["close"]) if q.get("close") is not None else None
                    e["mcap_yi"] = (
                        round(float(q["mcap_yi"]), 1) if q.get("mcap_yi") is not None else None
                    )
                    e["pct_20d"] = float(q["pct_20d"]) if q.get("pct_20d") is not None else None
                    e["quote_date"] = q["trade_date"].isoformat() if q.get("trade_date") else None
                cur.execute(_SQL_FLAGS, {"codes": codes})
                for f in cur.fetchall():
                    e = by_code.get(str(f["code"]))
                    if e is None:
                        continue
                    e.setdefault("flags", []).append(f"{f['kind']}:{f['label']}")
    ordered = sorted(
        by_code.values(),
        key=lambda e: (bool(e.get("negative")), -int(e.get("hits") or 0), str(e.get("publish_ts"))),
    )
    by_kind: dict[str, int] = {}
    for e in ordered:
        for k in e.get("kinds") or []:
            by_kind[k] = by_kind.get(k, 0) + 1
    try:
        from src.fetch.intel_jobs import insert_local_fetch

        insert_local_fetch(
            date=today_cn(),
            task_id=TASK_ID,
            category="news",
            scope="global",
            stock_codes=codes,
            data_layer={
                "source": "mcp_real",  # `insert_local_fetch` 契约:本地拉真数据 = mcp_real 语义
                "rows": ordered,
                "window_days": WINDOW_DAYS,
                "since": since.isoformat(),
                "scanned": len(raw),
            },
            analysis_layer={
                "n_codes": len(ordered),
                "n_negative": sum(1 for e in ordered if e.get("negative")),
                "by_kind": by_kind,
            },
            meta_layer={
                "version": "v1",
                "dec": "DEC-229 ③",
                "semantics": (
                    "全市场重组 / 资产注入 / 控制权变更线索 · 只对快讯**主体码**计 · 只摆事实不判真增量 ·"
                    " 上桌不上桌归研判场新簇立项位 / 周日正研(R6 尺)· 不设闸"
                ),
            },
            data_freshness="L2_recent",
            confidence=5,
        )
    except Exception as e:  # noqa: BLE001 · 落库失败要说出来(证据包会缺这一页)
        logger.error(f"restructuring_scan · 写 intraday_analysis 失败 · {type(e).__name__}: {e}")
        return {"codes": len(ordered), "pg_insert_failed": True}
    logger.info(
        f"restructuring_scan ok · 窗 {WINDOW_DAYS} 日 · 扫 {len(raw)} 条 · 主体码 {len(ordered)} 只"
        f"(终止类 {sum(1 for e in ordered if e.get('negative'))})· by_kind={by_kind}"
    )
    return {"codes": len(ordered), "scanned": len(raw), "by_kind": by_kind}


@scheduled_job(
    trigger="cron",
    operation="restructuring_scan",
    trading_day_only=False,  # 快讯天天有 · 证据包 20:08 建包前 10 分钟
    hour=19,
    minute=58,
)
def job_restructuring_scan() -> dict[str, Any]:
    """北京 19:58 · 重组 / 资产注入 / 控制权变更线索(DEC-229 ③ · 证据包 20:08 读)."""
    return run_restructuring_scan()


__all__ = [
    "KIND_PATTERNS",
    "TASK_ID",
    "classify_restructuring",
    "dedupe_latest_per_code",
    "job_restructuring_scan",
    "run_restructuring_scan",
]
