"""归属裁定登记账 `stock_line_ruling`(DEC-306 一票一源 v2 · 2026-10-26 · 迁移 0316)

## 它治的病

「这只票归哪条线」是判断 —— 市场把它当什么标的交易。机器(`home_line.home_of`)按落库说法认,拿不准的标「待裁」;
用户 10-26:(略)。本模块 = 写口(带拒收)· 裁了的行由 `home_line.load_evidence`
当档 −1 证据读 ⇒ 预裁 / 写口 / 夜闸 / 次日快核 / 盘中线脉搏 / 执行官线内额度全系统同一份。

## 边界

- 只裁「票归哪条线 / 个股行情」,不裁买卖、不立方向、不改判据(派发看线状态 · DEC-312)。
- 线**只能从当天的线里选**(主线页的簇 id ∪ 当天强概念码 ∪ 盘中涨停快照里的簇码 —— 不许自己起名:10-16 同一条线被庭写成三个名字)。
- 拒收:线不在当天的线里 · 依据 0 条 / 某条不带来源标 · 证伪一句不足 6 字 · 同时给了线又裁个股行情。
- 幂等键 `(trade_date, code, source_task)`:同场同票再裁 = 覆盖(留最新)。
"""

from __future__ import annotations

import re
from datetime import date as date_type
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Json

from src.core.logging import get_logger
from src.db.pool import db_session

logger = get_logger("db")

#: 依据每条要带的来源标(〔快讯 10:21〕〔原因 10-23〕〔公告〕〔主驱动〕〔走势〕〔盘口〕〔龙虎榜〕〔MCP:…〕〔KB〕〔WebSearch〕
#: 〔裁定 MM-DD 研判场〕〔裁定 MM-DD · 过窗〕)—— 后两种是证据包归属页印的历史裁定(`line_attribution` 渲染 · 2026-11-12 补:
#: 归属席照抄页上的话原先整项被拒「缺来源标」,该票继续待裁)
_SOURCE_TAG_RE = re.compile(
    r"[〔\[【(]\s*(快讯|原因|涨停原因|公告|主驱动|走势|盘口|分时|龙虎榜|研报|MCP|KB|WebSearch|主线页|证据包|裁定|过窗"
    # 2026-11-12 傍晚批(评审 REVIEW-G 限定核对实测):五件套的标准来源标签 `[PG:…]` / `[HIST:…]` 原先不在这张表里 ⇒
    #   线级最强票跳过理由(🪦 DEC-338 已退役)/ 冒头依据里写 `〔PG:redflag_daily@11-10〕…` 被判「缺标」(回执说没带来源,庭改不对)
    r"|PG|HIST|历史决策|知识库|就绪包|渲染包)"
)
MAX_EVIDENCE = 6
MAX_EVIDENCE_CHARS = 240
MIN_FALSIFIER_CHARS = 6
#: 能裁的场次(研判场默认 · 作战台两场盘中裁 · 对话)
SOURCE_TASKS = ("mainline_review", "endgame_plan_am", "endgame_plan", "adhoc")


def validate_ruling(
    *, cluster_key: str | None, is_none: bool, evidence: list[Any] | None, falsifier: str | None
) -> tuple[list[str], str]:
    """纯校验(单测)· 返 (规范化依据, 证伪句);不合规抛 ValueError."""
    if is_none and cluster_key:
        raise ValueError("裁「个股行情」(none=true)时不能同时给线 —— 二选一")
    if not is_none and not cluster_key:
        raise ValueError("要么给线(cluster_id / cluster_key),要么 none=true 裁个股行情")
    ev = [str(x).strip() for x in (evidence or []) if str(x or "").strip()]
    if not ev:
        raise ValueError(
            "evidence 必须 ≥1 条带来源标的依据(〔快讯 HH:MM〕原文 / 〔原因 MM-DD〕… / 〔主驱动〕…)"
        )
    if len(ev) > MAX_EVIDENCE:
        raise ValueError(f"evidence 最多 {MAX_EVIDENCE} 条")
    bad = [x for x in ev if not _SOURCE_TAG_RE.search(x)]
    if bad:
        raise ValueError(
            "每条依据同一行带来源标(〔快讯 HH:MM〕〔原因 MM-DD〕〔公告〕〔主驱动〕〔走势〕〔盘口〕〔龙虎榜〕〔MCP:…〕"
            "〔裁定 MM-DD 研判场〕〔裁定 MM-DD · 过窗〕)· "
            f"缺标的:{bad[0][:60]}"
        )
    fz = str(falsifier or "").strip()
    if len(fz) < MIN_FALSIFIER_CHARS:
        raise ValueError(
            "falsifier 写一句机器可判的证伪(例:「下一场涨停原因 / 板块异动快讯指向别的线 ⇒ 错归」)· 至少 6 字"
        )
    return [x[:MAX_EVIDENCE_CHARS] for x in ev], fz[:400]


#: 簇 id 必须在**那一页**上(≤ d 最近一个主线页日 · 评审 M5:原写法接受早几天、已不在当天页上的线)
_SQL_PAGE_ROW_BY_ID = """
SELECT cluster_id, cluster_key, cluster_name, trade_date FROM market_mainline_daily
WHERE cluster_id = %(cid)s AND trade_date = (
  SELECT max(trade_date) FROM market_mainline_daily WHERE trade_date <= %(d)s
) LIMIT 1
"""

_SQL_LATEST_PAGE = (
    "SELECT max(trade_date) AS d FROM market_mainline_daily WHERE trade_date <= %(t)s"
)

_SQL_PAGE_ROW_BY_KEY = """
SELECT cluster_id, cluster_key, cluster_name, trade_date FROM market_mainline_daily
WHERE cluster_key = %(ck)s AND trade_date = (
  SELECT max(trade_date) FROM market_mainline_daily WHERE trade_date <= %(d)s
) LIMIT 1
"""

_SQL_SNAPSHOT_CLUSTERS = """
SELECT data_layer->'clusters' AS cl FROM intraday_analysis
WHERE task_id = 'intraday_limit_watch' AND date = %(d)s ORDER BY created_at DESC LIMIT 1
"""


def resolve_line(
    cur: Any, d: date_type, cluster_id: int | None, cluster_key: str | None
) -> dict[str, Any]:
    """裁到的线 → {cluster_key, cluster_id, cluster_name}:主线页(≤ d 最近一页 · 簇 id 或簇码)∪ 当天强概念 ∪ 当天盘中涨停快照的簇;都不在 ⇒ ValueError."""
    if cluster_id is not None:
        cur.execute(_SQL_PAGE_ROW_BY_ID, {"cid": int(cluster_id), "d": d})
        r = cur.fetchone()
        if r:
            return {
                "cluster_key": str(r["cluster_key"]),
                "cluster_id": int(r["cluster_id"]),
                "cluster_name": r["cluster_name"],
            }
        raise ValueError(
            f"cluster_id={cluster_id} 不在 {d} 那一页主线页里 —— 抄归属页 / 主线页的「簇 id」,不是 # 序号也不是概念码"
        )
    ck = str(cluster_key or "").strip()
    cur.execute(_SQL_PAGE_ROW_BY_KEY, {"ck": ck, "d": d})
    r = cur.fetchone()
    if r:
        return {
            "cluster_key": str(r["cluster_key"]),
            "cluster_id": int(r["cluster_id"]),
            "cluster_name": r["cluster_name"],
        }
    from src.fetch.board_movers import strong_concept_rows
    from src.fetch.home_line import CONCEPT_CODES_LABEL
    from src.fetch.market_theme import theme_key, theme_word

    # 🔴 DEC-307 题材 = 线:抄了概念码 ⇒ 认到页上「包着这个概念码」的题材行(题材键不是板块码)
    if not ck.startswith("reason:"):
        cur.execute(
            "SELECT cluster_id, cluster_key, cluster_name, labels FROM market_mainline_daily WHERE trade_date = ("
            "SELECT max(trade_date) FROM market_mainline_daily WHERE trade_date <= %(d)s) ORDER BY rank",
            {"d": d},
        )
        for row in cur.fetchall():
            for lab in row.get("labels") or []:
                t = str(lab)
                if t.startswith(CONCEPT_CODES_LABEL) and ck in t[len(CONCEPT_CODES_LABEL) :].split(
                    "/"
                ):
                    return {
                        "cluster_key": str(row["cluster_key"]),
                        "cluster_id": int(row["cluster_id"])
                        if row.get("cluster_id") is not None
                        else None,
                        "cluster_name": row["cluster_name"],
                    }
    for s in strong_concept_rows(cur, d):
        tk = theme_key(theme_word(s["cluster_name"]))
        if s["cluster_key"] == ck or (tk is not None and tk == ck):
            # 强概念的线身份 = 题材键(与 `home_line.line_rows` 同一换算)
            return {"cluster_key": tk or ck, "cluster_id": None, "cluster_name": s["cluster_name"]}
    cur.execute(_SQL_SNAPSHOT_CLUSTERS, {"d": d})
    snap = cur.fetchone()
    for c in (snap or {}).get("cl") or []:
        if str(c.get("key") or "") == ck:
            return {"cluster_key": ck, "cluster_id": None, "cluster_name": c.get("name")}
    raise ValueError(
        f"cluster_key={ck!r} 不是 {d} 的线(主线页簇码 / 当天强概念码 / 当天盘中涨停快照簇码)—— 线只能从当天的线里选,不许自己起名"
    )


# rule:line.one_stock_one_source
def check_trade_date(cur: Any, trade_date: date_type, source_task: str) -> None:
    """裁的是哪一天(评审 M5):研判场 = 最新主线页日(数据日 · 不是庭日)· 作战台 = 今天 · 对话 = 二者之一;不对 ⇒ ValueError.

    写错日子的裁定静默无效:研判场把庭日 D+1 当 trade_date,数据日 D 的读方(预裁 / 写口 / 夜闸 / 次日快核)一律读不到。"""
    from src.core.time_utils import today_cn

    today = today_cn()
    cur.execute(_SQL_LATEST_PAGE, {"t": today})
    page = (cur.fetchone() or {}).get("d")
    ok: set[Any] = {
        "mainline_review": {page},
        "endgame_plan_am": {today},
        "endgame_plan": {today},
        "adhoc": {page, today},
    }.get(source_task, set())  # type: ignore[assignment]
    if trade_date not in ok:
        want = " / ".join(str(x) for x in sorted(x for x in ok if x is not None)) or "?"
        raise ValueError(
            f"trade_date={trade_date} 不对 —— {source_task} 只能裁 {want}"
            "(研判场 = 归属页标题那天的数据日 · 不是庭日;作战台 = 今天)"
        )


def _split_evidence(evidence: list[Any] | None) -> tuple[list[dict[str, Any]], list[str]]:
    """依据拆两半(纯函数):读数 `{key, v, as_of, obj?}`(机器核)· 文字(带来源标 · 只印不核)."""
    readings = [dict(x) for x in (evidence or []) if isinstance(x, dict)]
    texts = [str(x).strip() for x in (evidence or []) if isinstance(x, str) and str(x).strip()]
    bad = [x for x in texts if not _SOURCE_TAG_RE.search(x)]
    if bad:
        raise ValueError(
            "文字依据每条同一行带来源标(〔快讯 HH:MM〕〔原因 MM-DD〕〔公告〕〔主驱动〕〔走势〕〔盘口〕〔龙虎榜〕〔MCP:…〕)· "
            f"缺标的:{bad[0][:60]}(读数写成 {{key, v, as_of}} 不用标)"
        )
    return readings, [x[:MAX_EVIDENCE_CHARS] for x in texts[:MAX_EVIDENCE]]


# rule:desk.home_line_override
# rule:judge.machine_initial_model_final
def record_line_ruling(
    *,
    trade_date: date_type,
    code: str,
    cluster_id: int | None = None,
    cluster_key: str | None = None,
    none: bool = False,
    evidence: list[Any] | None = None,
    falsifier: str | None = None,
    source_task: str = "mainline_review",
    hard_fact_id: int | None = None,
    conn: Any = None,
    now: Any = None,
) -> dict[str, Any]:
    """登记一次归属改写 · 返落库行 + 裁之前的归属(机器认的或更早的裁定).

    🔴 DEC-341(包 B1 · 柱 0 改写三规矩 · 取代 W4d 回修 F5「交易时段把票改出待分流线必带 hard_fact_id」):
    ① `evidence` 里 ≥2 条**本对象**当下读数 `{key, v, as_of, obj?}`(改到的那条线的 `line.*` · 这只票自己的 `stock.*` · 机器核事实 ·
       只引市场级读数拒)· 文字依据(带来源标)照收只印;② 有效到 = 服务日次日 00:00(当晚复盘)· 同票之前的有效裁定置 `superseded`;
       有效期内机器当天的归属计算不覆盖它(`home_line.homes_asof` 叠在最上层)· 只有重判触发把它标「待重判」(仍不换线);
    ③ `prev_*` 留第一次裁之前机器认的样子(次日记分并排)。`hard_fact_id` 照收不用(🪦)。`conn` 给了 ⇒ 不自己开连接、不 commit。"""
    from src.core.time_utils import now_cn
    from src.db import line_state_ruling as lsr

    if source_task not in SOURCE_TASKS:
        raise ValueError(f"source_task 必须 ∈ {SOURCE_TASKS}")
    c = str(code or "").strip()
    if not re.fullmatch(r"\d{6}", c):
        raise ValueError(f"code 必须是 6 位股票代码,收到 {code!r}")
    if none and (cluster_id is not None or cluster_key):
        raise ValueError("裁「个股行情」(none=true)时不能同时给线 —— 二选一")
    if not none and cluster_id is None and not cluster_key:
        raise ValueError("要么给线(target / cluster_id / cluster_key),要么 none=true 裁个股行情")
    readings, texts = _split_evidence(evidence)
    fz = str(falsifier or "").strip()
    if len(fz) < MIN_FALSIFIER_CHARS:
        raise ValueError(
            "falsifier 写一句机器可判的证伪(例:「下一场涨停原因 / 板块异动快讯指向别的线 ⇒ 错归」)· 至少 6 字"
        )
    n = now or now_cn()
    _ = hard_fact_id  # 🪦 DEC-341 起不再要(由 ≥2 条本对象读数取代)

    def _go(cx: Any) -> dict[str, Any]:
        with cx.cursor(row_factory=dict_row) as cur:
            check_trade_date(cur, trade_date, source_task)
            line: dict[str, Any] = {"cluster_key": None, "cluster_id": None, "cluster_name": None}
            if not none:
                ck = str(cluster_key or "").strip()
                if ck.startswith(("cluster:", "board:")):
                    # 🔴 评审回修 2:改到的簇 / 板块要真存在(簇 = 此刻有效的题材簇 · 板块 = 这只票确实属于它且当天有它的对象行)
                    line = {
                        "cluster_key": ck,
                        "cluster_id": None,
                        "cluster_name": group_target_check(cx, ck, c, trade_date, n),
                    }
                else:
                    line = resolve_line(cur, trade_date, cluster_id, cluster_key)
            prev = _prev_home(cur, trade_date, c)
        orig = _home_now(cx, c, n) or prev.get("cluster_key")
        leaving_blocked = (
            bool(orig) and orig != line["cluster_key"] and _blocked_state(cx, str(orig), n)
        )
        target = line["cluster_key"] or orig or "reason:_"
        members, lines = lsr.object_members(cx, str(target), trade_date, n)
        if orig and (none or leaving_blocked):
            lines = set(lines) | {str(orig)}
        try:
            rows = lsr.check_object_evidence(
                cx,
                object_key=str(target),
                evidence=readings,
                trade_date=trade_date,
                now=n,
                member_codes=(members | {c}) if members else {c},
                allow_lines=lines,
            )
        except lsr.RulingError as e:
            raise ValueError(str(e)) from e
        # 🔴 评审回修 2:改成「无归属线」与「从待分流 / 派发确认的线里改出去」同一道门 —— 依据里至少一条是原线的读数
        #    (`line.*` · obj = 原线 · 说明它确实不跟这条线走);只引这只票自己的读数不够
        cites_orig = any(
            str(r.get("obj") or "") == str(orig) and str(r.get("key") or "").startswith("line.")
            for r in rows
        )
        if orig and (none or leaving_blocked) and not cites_orig:
            why = "改成无归属线" if none else f"从{_blocked_state(cx, str(orig), n)}的线里改出去"
            raise ValueError(
                f"{why}要引原线 {orig} 的读数(≥1 条 line.* · obj = {orig} · 说明它确实不跟这条线走)—— "
                "只引这只票自己的读数不够(规则 desk.home_line_override)"
            )
        sd = lsr.service_date_for(cx, trade_date, source_task, n)
        vu = lsr.valid_until_for(sd)
        with cx.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "UPDATE stock_line_ruling SET invalidated_at = %(t)s, invalid_reason = 'superseded' "
                "WHERE code = %(c)s AND invalidated_at IS NULL AND valid_until > %(t)s "
                "AND NOT (trade_date = %(d)s AND source_task = %(st)s)",
                {"t": n, "c": c, "d": trade_date, "st": source_task},
            )
            cur.execute(
                """
                INSERT INTO stock_line_ruling
                  (trade_date, code, source_task, cluster_key, cluster_id, cluster_name, is_none, evidence, falsifier,
                   prev_cluster_key, prev_basis, prev_pending, service_date, readings, valid_until, created_at)
                VALUES (%(d)s, %(c)s, %(st)s, %(ck)s, %(cid)s, %(cn)s, %(none)s, %(ev)s, %(fz)s, %(pk)s, %(pb)s, %(pp)s,
                        %(sd)s, %(rd)s, %(vu)s, %(now)s)
                ON CONFLICT (trade_date, code, source_task) DO UPDATE SET
                  cluster_key = EXCLUDED.cluster_key, cluster_id = EXCLUDED.cluster_id, cluster_name = EXCLUDED.cluster_name,
                  is_none = EXCLUDED.is_none, evidence = EXCLUDED.evidence, falsifier = EXCLUDED.falsifier,
                  service_date = EXCLUDED.service_date, readings = EXCLUDED.readings, valid_until = EXCLUDED.valid_until,
                  invalidated_at = NULL, invalid_reason = NULL, rejudge_due = false, rejudge_at = NULL, rejudge_trigger = NULL,
                  created_at = EXCLUDED.created_at
                  -- 评审 M6:重裁不改 prev_*(留第一次裁之前机器 / 更早裁定的样子 · 周会「改了机器 m」才数得对)
                RETURNING id, trade_date, code, source_task, cluster_key, cluster_id, cluster_name, is_none, created_at,
                          service_date, valid_until
                """,
                {
                    "d": trade_date,
                    "c": c,
                    "st": source_task,
                    "ck": line["cluster_key"],
                    "cid": line["cluster_id"],
                    "cn": line["cluster_name"],
                    "none": bool(none),
                    "ev": Json(
                        texts
                        or [
                            f"〔读数〕{r.get('key')}={r.get('cited')!r}@{r.get('as_of')}"
                            for r in rows
                        ]
                    ),
                    "fz": fz[:400],
                    "pk": prev.get("cluster_key"),
                    "pb": prev.get("basis"),
                    "pp": prev.get("pending"),
                    "sd": sd,
                    "rd": Json(rows),
                    "vu": vu,
                    "now": n,
                },
            )
            out = dict(cur.fetchone() or {})
        out["prev"] = prev
        out["readings"] = rows
        return out

    if conn is not None:
        out = _go(conn)
    else:
        with db_session() as cx:
            out = _go(cx)
            cx.commit()
    for k in ("trade_date", "created_at", "service_date", "valid_until"):
        if out.get(k) is not None:
            out[k] = str(out[k])
    out["effect"] = (
        "已登记 · 全系统认线读它(档 −1 · 有效到当晚复盘):有效期内机器当天的归属计算不覆盖它(快核 · 同线计数 · 成员表 · 盯盘面同读);"
        "碰到重判触发(对象封板归零 · 龙头跌停 · 成员新硬事实)只标待重判、不自动换线 —— 机器叫醒你重判"
    )
    return out


def _home_now(conn: Any, code: str, n: Any) -> str | None:
    """这只票此刻的归属线(唯一取法 `home_line.homes_asof` · 读失败 ⇒ None)."""
    from src.fetch import home_line as hl

    try:
        with conn.transaction():
            h = hl.homes_asof(conn, [code], n).get(code)
    except Exception as e:  # noqa: BLE001 · 归属读不到 ⇒ 退回裁之前那份(_prev_home)
        # 台账 M102(2026-12-03):退回旧归属这件事要有人知道(原先零日志)
        logger.warning(
            f"line_ruling · {code} 此刻归属读不到 ⇒ 退回裁之前那份 · {type(e).__name__}: {e!s:.80}"
        )
        return None
    k = getattr(h, "cluster_key", None) if h is not None else None
    return str(k) if k else None


def _blocked_state(conn: Any, key: str, n: Any) -> str | None:
    """原线此刻是不是待分流 / 派发确认(读状态唯一入口 `desk_floors.object_state`)⇒ 人话 | None."""
    from src.db.desk_floors import OBJECT_STATE_CN, object_state

    try:
        st = object_state(conn, key, n)["state"]
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 不当成被拦(改成无归属线那一支照样要原线读数)
        logger.warning(
            f"line_ruling · 原线 {key} 状态读不到 ⇒ 不当成被拦 · {type(e).__name__}: {e!s:.80}"
        )
        return None
    return OBJECT_STATE_CN.get(st) if st in ("pending_split", "distribution") else None


_SQL_BOARD_CODE = "SELECT ts_code FROM ths_concept_index WHERE name = %s"
_SQL_BOARD_MEMBER = (
    "SELECT 1 AS x FROM ths_concept_member WHERE concept_code = ANY(%s) AND code = %s LIMIT 1"
)
_SQL_BOARD_ROW = (
    "SELECT 1 AS x FROM line_tick_5min WHERE line_key = %s AND object_kind = 'board' "
    "AND trade_date = ANY(%s) AND tick_ts <= %s LIMIT 1"
)


# rule:desk.home_line_override
def group_target_check(conn: Any, key: str, code: str, trade_date: date_type, n: Any) -> str:
    """改归属的去向是簇 / 板块时核它真存在 ⇒ 名字 · 不存在 ⇒ ValueError(评审回修 2 · 防改到幽灵对象脱离原线的拦与同线计数).

    簇:此刻有效的题材簇(`theme_cluster.valid_clusters`)· 板块:这只票在它的成分里(`ths_concept_member`)且当天(或看的那个数据日)
    线表里有这块板块的对象行(板块强度榜前 N 名才建 · 掉榜照留)。"""
    from src.db import theme_cluster as tc

    kind, _, name = key.partition(":")
    if kind == "cluster":
        hit = next((x for x in tc.valid_clusters(conn, n) if x["cluster_key"] == key), None)
        if hit is None:
            raise ValueError(
                f"{key} 不是此刻有效的题材簇(没认过 / 已过期 / 已失效)⇒ 先 record_cluster_ruling 认下,或改到原因词线 / 板块"
            )
        return str(hit["name"])
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_BOARD_CODE, (name,))
        bcodes = [str(r["ts_code"]) for r in cur.fetchall()]
        cur.execute(_SQL_BOARD_MEMBER, (bcodes, code))
        member = cur.fetchone() is not None
        days = sorted({trade_date, n.date() if hasattr(n, "date") else trade_date})
        cur.execute(_SQL_BOARD_ROW, (key, days, n))
        built = cur.fetchone() is not None
    if not bcodes or not member:
        raise ValueError(f"{code} 不在板块「{name}」的成分里(ths_concept_member)⇒ 改不到这块板块")
    if not built:
        raise ValueError(
            f"板块「{name}」当天没有板块对象行(板块强度榜前列才建对象)⇒ 此刻改不到它;改到原因词线 / 簇,或等它上榜"
        )
    return name


#: 🪦 W4d 回修二 G1 起不再按场次认门(自报的来源不能当门 · 改按时刻 `in_ruling_session`)· 名字留给旧引用
DESK_SOURCE_TASKS: frozenset[str] = frozenset({"endgame_plan_am", "endgame_plan"})


def in_ruling_session(n: Any) -> bool:
    """此刻是不是交易日的交易时段(09:15 集合竞价起 ~ 15:00 收盘 · 北京 · 含午休:午休里改了归属、下午照样下单).

    交易时段判法用项目现成的口:时段边界 = `time_utils` 的 `_AUCTION_START` / `_INTRADAY_AFTERNOON_END`,交易日 =
    `time_utils.trading_day_or_none`(日历答不出 ⇒ 按交易日算 · 宁可多要一行硬事实)。"""
    from src.core import time_utils as tu

    t = n.astimezone(tu._CN_TZ)
    if not (tu._AUCTION_START <= t.time() <= tu._INTRADAY_AFTERNOON_END):
        return False
    return tu.trading_day_or_none(t.date()) is not False


def _prev_home(cur: Any, d: date_type, code: str) -> dict[str, Any]:
    """裁之前这只票的归属(同一把尺现算 · 读失败 ⇒ 空 · 不阻断裁定)."""
    try:
        from src.fetch.home_line import load_homes

        cur.execute(
            "SELECT trade_date, cluster_id, cluster_key, cluster_name, labels, n_up FROM market_mainline_daily "
            "WHERE trade_date = (SELECT max(trade_date) FROM market_mainline_daily WHERE trade_date <= %(d)s)",
            {"d": d},
        )
        rows = [dict(r) for r in cur.fetchall()]
        day = rows[0]["trade_date"] if rows else d
        h = load_homes(cur, rows, [code], day).get(code)
        if h is None:
            return {}
        return {
            "cluster_key": h.cluster_key,
            "basis": h.basis,
            "pending": h.pending,
            "text": h.text(),
        }
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {e!s:.80}"}


#: 🔴 DEC-341 · 一项改写是哪一种(`record_rulings` 按项上的键分:带 state ⇒ 状态 · 带 role ⇒ 角色 · 其余 ⇒ 归属)
RULING_KINDS: tuple[str, ...] = ("home", "state", "role")


def ruling_kind_of(item: dict[str, Any]) -> str:
    """一项改写的种类(纯函数):`state` 有值 ⇒ state · `role` 有值 ⇒ role · 其余 ⇒ home(归属)."""
    if item.get("state") not in (None, ""):
        return "state"
    if item.get("role") not in (None, ""):
        return "role"
    return "home"


# rule:judge.machine_initial_model_final
# rule:desk.home_line_override
def record_rulings(
    *, trade_date: date_type, rulings: list[Any], source_task: str, now: Any = None
) -> dict[str, Any]:
    """MCP `record_line_ruling` 的批量入口 ⇒ `{trade_date, source_task, ok, rejected}`(逐项拒收 · 一项拒不影响其它项 · 每项一个保存点).

    三种改写(归属 / 状态 / 龙头与角色)同一套规矩:≥2 条本对象当下读数(机器核事实)· 有效期 · 机器初判原值并排。"""
    from src.core.time_utils import now_cn
    from src.db import line_state_ruling as lsr

    n = now or now_cn()
    ok: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    if source_task not in SOURCE_TASKS:
        raise ValueError(f"source_task 必须 ∈ {SOURCE_TASKS}")
    with db_session() as conn:
        try:
            with conn.cursor(row_factory=dict_row) as cur:
                check_trade_date(cur, trade_date, source_task)
        except ValueError as e:  # 日子不对 ⇒ 每一项都拒(回执形状同逐项拒收)
            return {
                "trade_date": trade_date.isoformat(),
                "source_task": source_task,
                "ok": [],
                "rejected": [
                    {
                        "i": i,
                        "kind": ruling_kind_of(it if isinstance(it, dict) else {}),
                        "why": str(e),
                    }
                    for i, it in enumerate(rulings)
                ],
            }
        for i, it in enumerate(rulings):
            it = it if isinstance(it, dict) else {}
            kind = ruling_kind_of(it)
            code = str(it.get("code") or "")
            target = str(it.get("target") or it.get("cluster_key") or "").strip() or None
            try:
                with conn.transaction():
                    if kind == "state":
                        if code:
                            raise ValueError("状态改写不带 code(对象 = target)· 改归属另写一项")
                        if not target:
                            raise ValueError(
                                "状态改写要写 target(reason:<词> / cluster:<簇码> / board:<板块>)"
                            )
                        row = lsr.record_state_ruling(
                            conn,
                            object_key=target,
                            trade_date=trade_date,
                            state=str(it.get("state")),
                            evidence=list(it.get("evidence") or []),
                            falsifier=str(it.get("falsifier") or ""),
                            ruled_by=source_task,
                            now=n,
                        )
                    elif kind == "role":
                        if not target:
                            raise ValueError("角色改写要写 target(这只票在哪个对象里的角色)")
                        row = lsr.record_role_ruling(
                            conn,
                            object_key=target,
                            code=code,
                            trade_date=trade_date,
                            role=str(it.get("role")),
                            evidence=list(it.get("evidence") or []),
                            falsifier=str(it.get("falsifier") or ""),
                            ruled_by=source_task,
                            now=n,
                        )
                    else:
                        cid: Any = it.get("cluster_id")
                        row = record_line_ruling(
                            trade_date=trade_date,
                            code=code,
                            cluster_id=int(cid) if cid not in (None, "") else None,
                            cluster_key=target,
                            none=(
                                str(it.get("none")).strip().lower() in ("true", "1", "yes")
                                if isinstance(it.get("none"), str)
                                else bool(it.get("none"))
                            ),
                            evidence=list(it.get("evidence") or []),
                            falsifier=it.get("falsifier"),
                            source_task=str(source_task),
                            hard_fact_id=it.get("hard_fact_id"),
                            conn=conn,
                            now=n,
                        )
                ok.append({**_jsonable(row), "kind": kind})
            except (ValueError, lsr.RulingError) as e:
                truth = [r for r in getattr(e, "rows", []) or [] if not r.get("ok")]
                rejected.append(
                    {
                        "i": i,
                        "kind": kind,
                        "code": code or None,
                        "target": target,
                        "why": str(e),
                        "truth": truth or None,
                    }
                )
            except Exception as e:  # noqa: BLE001 · 逐项诚实报错 · 不静默
                rejected.append(
                    {
                        "i": i,
                        "kind": kind,
                        "code": code or None,
                        "target": target,
                        "why": f"{type(e).__name__}: {e!s:.200}",
                    }
                )
        conn.commit()
    return {
        "trade_date": trade_date.isoformat(),
        "source_task": source_task,
        "ok": ok,
        "rejected": rejected,
    }


def _jsonable(row: dict[str, Any]) -> dict[str, Any]:
    """落库行里的日期 / 时刻 ⇒ 字符串(MCP 回执)."""
    out: dict[str, Any] = {}
    for k, v in row.items():
        out[k] = v.isoformat() if hasattr(v, "isoformat") else v
    return out


__all__ = [
    "RULING_KINDS",
    "record_rulings",
    "ruling_kind_of",
    "DESK_SOURCE_TASKS",
    "SOURCE_TASKS",
    "in_ruling_session",
    "check_trade_date",
    "record_line_ruling",
    "resolve_line",
    "validate_ruling",
]
