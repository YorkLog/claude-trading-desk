"""催化事实表写方 + 读口(DEC-287 §6 L-4 · 2026-10-13用户拍板)· 0-LLM · 0 新调用.

⚠️ DEC-287 L-4 钦定 · 重大变更需用户当场拍板 · 详见 docs/decisions/DEC-287-*.md §6
拍板:催化落(略)(按票编码 + 强度 + 时效)作**读数**进证据包 F0 行与清单理由列,**不加权**;
周会按 `catalyst_kind` 分列记分一个月再议。⇒ 本模块只**归并现成事实**,不判断、不打分、不进任何排序 / 仓位。

## 表 `catalyst_facts`(迁移 0302)· 列名原文(W1-C 说明书 / 周会读法按这个对齐)

`code · trade_date · kind ∈ {公告, 快讯, 研报, 政策, 龙虎榜} · strength ∈ {强, 中, 弱} · title · source · source_ref · ts · expires`

## 四个源(全是已落库表 · 写方各自在册)

| kind | 源表 | 一行 = | 强度初值(判据五件 ③ · 铁律 50 · 改参走 `register_constant_change`) | 时效 |
|---|---|---|---|---|
| 公告 | `company_announcement` | 一条公告标题 | 强:`STRONG_ANN` 关键词(重大合同 / 中标 / 业绩预增 / 扭亏 / 重组 / 收购 / 控制权变更)· 中:`MEDIUM_ANN`(回购 / 增持 / 股权激励 / 定增)· 其余弱 | +7 自然日(从事件日起)|
| 快讯 | `cls_telegraph`(`matched_codes` 非空) | 一条快讯 × 每只匹配票 | 中:标题含 `MEDIUM_NEWS`(中标 / 订单 / 涨价 / 突破)· 其余弱 | +2 |
| 政策 | `cls_telegraph`(标题含 `POLICY_WORDS`:国务院 / 发改委 / 工信部 / 证监会 / 央行 / 印发 …) | 同上 | 中(政策面不判个股强弱) | +10 |
| 研报 | `research_reports` | 一份研报 | 中:`rating_change` 含 上调 / 首次 · 其余弱 | +10 |
| 龙虎榜 | `lhb_list` | 一次上榜 | 强:净买入占成交 ≥ 5% · 中:> 0 · 弱:≤ 0 | +3 |

🔑 初值来源:关键词取自现役证据包 / 事件哨兵已在用的分型词(不另造口径)· 阈值 5% 与 `lhb` 卡面「大额净买」同线 ——
**初值不是实证结论**,一个月后周会按 `catalyst_kind` 分列记分再议(拍板原文)。修正触发:某一档一个月 t5 与另两档无差 ⇒ 提案并档。
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")
_BJ = timezone(timedelta(hours=8))

KINDS: tuple[str, ...] = ("公告", "快讯", "研报", "政策", "龙虎榜")
#: 🔴 全盘复盘 12-03 · B6 / #1396:快讯正文里被顺带点名(本票不是标题或首句主语)⇒ 只记「提及」读数(迁移 0355 放宽 CHECK)
MENTION = "提及"
#: 首句的切分符(中文句号 / 叹号 / 问号 / 分号 / 换行)
_FIRST_SENTENCE_RE = re.compile(r"[。！？；!?;\n]")


def first_sentence(text: Any) -> str:
    """正文第一句(纯函数 · 去掉开头的「财联社 X 月 X 日电,」这类电头之后的第一句)."""
    t = str(text or "").strip()
    t = re.sub(r"^【[^】]*】", "", t)
    t = re.sub(r"^财联社\s*\d+\s*月\s*\d+\s*日电[,\uff0c]?", "", t)
    return _FIRST_SENTENCE_RE.split(t, maxsplit=1)[0]


def is_subject(code: str, name: str, title: Any, content: Any) -> bool:
    """本票是不是这条快讯的主语(纯函数 · #1396):名称或代码出现在标题 / 正文第一句 ⇒ 是;只在后文出现 ⇒ 否(只记「提及」)."""
    head = f"{title or ''} {first_sentence(content)}"
    nm = str(name or "").replace(" ", "")
    return bool((nm and nm in head.replace(" ", "")) or (code and code in head))


STRONG_ANN = re.compile(r"重大合同|中标|业绩预增|扭亏|重组|收购|控制权变更|实际控制人变更")
MEDIUM_ANN = re.compile(r"回购|增持|股权激励|定增|定向增发|员工持股")
MEDIUM_NEWS = re.compile(r"中标|订单|涨价|突破|量产|获批")
POLICY_WORDS = re.compile(
    r"国务院|发改委|工信部|证监会|央行|人民银行|财政部|商务部|印发|规划|指导意见"
)
LHB_STRONG_RATE = 5.0  # 净买入占成交 %(lhb_list.net_rate 单位 = %)
#: 🔴 `#1078` ⑨(2026-11-02):定期报告标题里没有强弱词(「三季度报告」)⇒ 原来一律「弱」,002881 Q3 归母净利同比 +65% 也是弱。
#:   定期报告按 `financial_statements.net_profit_yoy_pct` 判:≥ 本值 = 强 —— 与标题「业绩预增」判强同一把尺(交易所预增口径 = 净利增 50%)
PERIODIC_REPORT = re.compile(r"(?:年度|半年度|季度)报告(?!摘要更正|更正)")
PERIODIC_STRONG_YOY_PCT = 50.0
EXPIRE_DAYS: dict[str, int] = {"公告": 7, "快讯": 2, "研报": 10, "政策": 10, "龙虎榜": 3, "提及": 2}


# ── 纯函数(判据 · 有反向测试)───────────────────────────────────────────
def ann_strength(title: str, net_profit_yoy_pct: float | None = None) -> str:
    t = str(title or "")
    if STRONG_ANN.search(t):
        return "强"
    if (
        net_profit_yoy_pct is not None
        and PERIODIC_REPORT.search(t)
        and float(net_profit_yoy_pct) >= PERIODIC_STRONG_YOY_PCT
    ):
        return "强"
    if MEDIUM_ANN.search(t):
        return "中"
    return "弱"


def news_kind_strength(title: str) -> tuple[str, str]:
    t = str(title or "")
    if POLICY_WORDS.search(t):
        return "政策", "中"
    return "快讯", ("中" if MEDIUM_NEWS.search(t) else "弱")


def research_strength(rating_change: str | None) -> str:
    rc = str(rating_change or "")
    return "中" if ("上调" in rc or "首次" in rc) else "弱"


def lhb_strength(net_rate: Any) -> str:
    try:
        r = float(net_rate)
    except (TypeError, ValueError):
        return "弱"
    if r >= LHB_STRONG_RATE:
        return "强"
    return "中" if r > 0 else "弱"


def fact(
    code: str, d: date, kind: str, strength: str, title: str, source: str, ref: str, ts: Any
) -> dict[str, Any]:
    if isinstance(ts, date) and not isinstance(ts, datetime):
        ts = datetime.combine(ts, time(15, 0))
    return {
        "code": str(code),
        "trade_date": d,
        "kind": kind,
        "strength": strength,
        "title": str(title or "")[:300],
        "source": source,
        "source_ref": str(ref),
        "ts": ts,
        "expires": d + timedelta(days=EXPIRE_DAYS[kind]),
    }


# ── 归并(读四张表 → 行)────────────────────────────────────────────────
#: 至少回看几个自然日(D.12 H2:周六公告 / 周末带票快讯 / 19:58 之后发布的公告此前永远进不了表 ⇒ 周一证据包「催—」假阴性)
MIN_LOOKBACK_DAYS = 4


def _bj_date(v: Any) -> date:
    if isinstance(v, datetime):
        return (v.astimezone(_BJ) if v.tzinfo else v).date()
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def collect(conn: Any, since: date, until: date) -> list[dict[str, Any]]:
    """窗口 [since, until] 内四源事实 → 行 · 每行 `trade_date` = **事件自己的北京日期**(不是 build 日)."""
    out: list[dict[str, Any]] = []
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT a.seq, a.code, a.ann_date, a.published_at, a.title, "
            # 定期报告:同票、标题那一期(半年度 = Q2 · 一季度 = Q1 · 三季度 = Q3 · 年度 = Q4)、披露日 ±3 天的归母净利同比
            # (`#1078` ⑨ · 只用于定期报告标题;评审 11-02:按期别对,不取最新期 —— 4 月底年报与一季报同周披露)
            "(SELECT f.net_profit_yoy_pct FROM financial_statements f WHERE f.code = a.code "
            " AND f.announcement_date BETWEEN a.ann_date::date - 3 AND a.ann_date::date + 3 "
            " AND right(f.report_period, 2) = CASE WHEN a.title ~ '半年度报告' THEN 'Q2' "
            "  WHEN a.title ~ '一季度报告' THEN 'Q1' WHEN a.title ~ '三季度报告' THEN 'Q3' "
            "  WHEN a.title ~ '年度报告' THEN 'Q4' END "
            " ORDER BY f.report_period DESC LIMIT 1) AS np_yoy "
            "FROM company_announcement a WHERE a.ann_date BETWEEN %s AND %s",
            (since, until),
        )
        for r in cur.fetchall():
            ed = _bj_date(r["ann_date"])
            out.append(
                fact(
                    r["code"],
                    ed,
                    "公告",
                    ann_strength(r["title"], r.get("np_yoy")),
                    r["title"],
                    "company_announcement",
                    r["seq"],
                    r["published_at"] or r["ann_date"],
                )
            )
        cur.execute(
            "SELECT id, publish_ts, title, content, matched_codes FROM cls_telegraph "
            "WHERE (publish_ts AT TIME ZONE 'Asia/Shanghai')::date BETWEEN %s AND %s "
            "AND cardinality(matched_codes) > 0",
            (since, until),
        )
        tel = cur.fetchall()
        tel_codes = sorted({str(c) for r in tel for c in (r["matched_codes"] or [])})
        names: dict[str, str] = {}
        if tel_codes:
            cur.execute("SELECT code, name FROM stocks WHERE code = ANY(%s)", (tel_codes,))
            names = {str(x["code"]): str(x["name"] or "") for x in cur.fetchall()}
        for r in tel:
            kind, st = news_kind_strength(r["title"])
            ed = _bj_date(r["publish_ts"])
            for c in r["matched_codes"] or []:
                # 🔴 全盘复盘 12-03 · B6 / #1396:本票是标题或首句主语(名称或代码出现在标题 / 第一句)才记作本票催化;
                #   只在正文里被顺带点名 ⇒ 记「提及」读数(不进催化等级与归属)
                k = (
                    kind
                    if is_subject(str(c), names.get(str(c), ""), r["title"], r.get("content"))
                    else MENTION
                )
                out.append(
                    fact(c, ed, k, st, r["title"], "cls_telegraph", r["id"], r["publish_ts"])
                )
        cur.execute(
            "SELECT info_code, code, publish_date, org, title, rating_change FROM research_reports "
            "WHERE publish_date BETWEEN %s AND %s AND code IS NOT NULL",
            (since, until),
        )
        for r in cur.fetchall():
            out.append(
                fact(
                    r["code"],
                    _bj_date(r["publish_date"]),
                    "研报",
                    research_strength(r["rating_change"]),
                    f"{r['org'] or ''}:{r['title'] or ''}",
                    "research_reports",
                    r["info_code"],
                    r["publish_date"],
                )
            )
        cur.execute(
            "SELECT code, trade_date, reason, net_rate FROM lhb_list WHERE trade_date BETWEEN %s AND %s",
            (since, until),
        )
        for r in cur.fetchall():
            out.append(
                fact(
                    r["code"],
                    _bj_date(r["trade_date"]),
                    "龙虎榜",
                    lhb_strength(r["net_rate"]),
                    f"龙虎榜:{r['reason'] or ''}",
                    "lhb_list",
                    f"{r['trade_date']}:{r['reason'] or ''}",
                    r["trade_date"],
                )
            )
    return out


_SQL_UPSERT = """
INSERT INTO catalyst_facts (code, trade_date, kind, strength, title, source, source_ref, ts, expires)
VALUES (%(code)s, %(trade_date)s, %(kind)s, %(strength)s, %(title)s, %(source)s, %(source_ref)s, %(ts)s, %(expires)s)
ON CONFLICT (source, source_ref, code) DO UPDATE SET
  strength = EXCLUDED.strength, title = EXCLUDED.title, expires = EXCLUDED.expires
"""


def window_since(last_built: date | None, today: date) -> date:
    """窗口起点(纯函数):上次成功 build 的那天 与 今天 − MIN_LOOKBACK_DAYS 取更早的."""
    floor = today - timedelta(days=MIN_LOOKBACK_DAYS)
    return min(last_built, floor) if last_built else floor


def _last_built(conn: Any) -> date | None:
    row = conn.execute(
        "SELECT (max(created_at) AT TIME ZONE 'Asia/Shanghai')::date AS d FROM catalyst_facts"
    ).fetchone()
    v = row["d"] if isinstance(row, dict) else (row[0] if row else None)
    return v


def build(conn: Any, d: date, *, since: date | None = None) -> dict[str, Any]:
    """幂等归并 · 窗口 = 上次成功 build 日 → 今天(至少回看 MIN_LOOKBACK_DAYS 个自然日)."""
    lo = since or window_since(_last_built(conn), d)
    rows = collect(conn, lo, d)
    with conn.cursor() as cur:
        for r in rows:
            cur.execute(_SQL_UPSERT, r)
    by: dict[str, int] = {}
    for r in rows:
        by[r["kind"]] = by.get(r["kind"], 0) + 1
    return {"date": d.isoformat(), "since": lo.isoformat(), "rows": len(rows), "by_kind": by}


# ── 读口 ─────────────────────────────────────────────────────────────────
def read_live(conn: Any, codes: list[str], d: date) -> dict[str, list[dict[str, Any]]]:
    """未过期的催化(`expires >= d` ∧ `trade_date <= d`)· `{code: [行]}` 按时刻倒序 · 表不在 ⇒ 抛(调用方降级)."""
    if not codes:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT code, trade_date, kind, strength, title, ts FROM catalyst_facts "
            "WHERE code = ANY(%s) AND trade_date <= %s AND expires >= %s AND kind <> %s ORDER BY ts DESC",
            (codes, d, d, MENTION),
        )
        out: dict[str, list[dict[str, Any]]] = {}
        for r in cur.fetchall():
            out.setdefault(str(r["code"]), []).append(dict(r))
    return out


def fmt_cell(rows: list[dict[str, Any]] | None, *, max_items: int = 3) -> str:
    """一格紧凑印面(纯函数):`催 公告强·研报中` · 无 ⇒ `催—`(缺位看得见 · 不加权)."""
    if not rows:
        return "催—"
    seen: list[str] = []
    for r in rows:
        tag = f"{r['kind']}{r['strength']}"
        if tag not in seen:
            seen.append(tag)
        if len(seen) >= max_items:
            break
    return "催" + "·".join(seen)


@scheduled_job(
    trigger="cron",
    operation="catalyst_facts_build",
    trading_day_only=False,
    # D.12 H2:每天跑(含周末 · 周末公告 / 快讯要进周一证据包)· 19:58 一班(20:08 建包前)+ 23:58 补一班(晚发公告)
    hour="19,23",
    minute=58,
)
def job_catalyst_facts_build() -> dict[str, Any]:
    """每天 19:58 / 23:58 · 催化事实表归并(窗口 = 上次成功 build → 今天 · 至少 4 自然日 · DEC-287 L-4 · D.12 H2)."""
    from src.db.pool import db_session

    with db_session() as conn:
        res = build(conn, today_cn())
        conn.commit()
    logger.info(f"catalyst_facts · {res}")
    return res


__all__ = [
    "KINDS",
    "ann_strength",
    "build",
    "collect",
    "fmt_cell",
    "job_catalyst_facts_build",
    "lhb_strength",
    "news_kind_strength",
    "read_live",
    "research_strength",
]
