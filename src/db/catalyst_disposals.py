"""哨兵:每条隔夜事实落到对象(派工单 D 组 D7 · 补 2 · W0-SPEC §2 K9 · 规则 `sentinel.catalyst_disposal` · `book.event` · DEC-341).

## 三段

1. **机器先出清单**(`build_fact_list` · 哨兵预核包 06:57 全量 + 增量):昨天收盘之后新出的硬事实(`hard_facts` · 持仓 ∪ 盯盘面 ∪
   打法表候选池里的票)+ 事件收件箱昨收之后的政策 / 快讯急件(`event_inbox` · `policy_urgent` / `cls_urgent`);每条一个稳定的
   `fact_ref`(`hf:<硬事实 id>` · `inbox:<事件 id>`)· 一句话 · 来源 · 机器按标题标的「可能正面 / 可能负面」(`polarity_hint` · 只是初判)。
   清单落 `overnight_fact_list`(迁移 0348)。
2. **哨兵落对象**(`desk_act(op='catalyst_dispose', task_id='overnight_sentinel', items=[…])` → `catalyst_disposals`):
   每条 `{fact_ref, level, freshness, polarity, disposal, book?, target?, codes?, why}` · `pool` 必带 `book` 与 `target` ·
   `map` 必带 `target` · `skip` 的 `why` ≥ `SKIP_WHY_MIN_CHARS` 字;清单外的 `fact_ref` 照收标 `extra`;
   **机器核条数**:清单里每条都要有一行处置,漏的照收已写的、回执与读口点名 `missing_refs`(不拒 · 载体不静默);
   `pool` 的对象并进打法表那本账的候选池(新一版 · 留底)。盘中执行官读正文后可改正负面(`desk_act(op='catalyst_polarity')` · 留痕)。
   这条硬事实落对象之前已有庭 / 执行官的裁定(`fact_polarity_rulings`)⇒ 沿用还是改判都记进这一行的 `prior_ruling`(改判 why ≥8 字)。
3. **竞价后机器补一格**(`confirm_by_money` · 作业 `catalyst_money_confirm` 交易日 09:27):每条 `pool` / `watch` 指向的票竞价涨幅与
   竞价额 ÷ 昨日成交额 ⇒ `confirmed_by_money`(判据 = 两样都在当天全市场竞价的 `MONEY_CONFIRM_QUANTILE` 分位以上)。

写口闸核对器 `catalyst`(`book_basis.register_checker`):`ref` = 这只票或它所认对象今天有效的一条处置(`pool` / `watch`)。

## 落对象之外的正负面裁定(`rule_fact_polarity` · 规则 `judge.fact_polarity` · 迁移 0354 · 用户 2026-11-27 拍板给庭开写口)

庭夜里核硬事实时裁正负面(`desk_act(op='fact_polarity', task_id='daily_council', items=[{fact_ref: 'hf:<id>', polarity, why}])`)·
执行官盘中改裁今天没有落对象的硬事实(同一个 op)→ `fact_polarity_rulings`(一次裁定一行 · 只追加)。它不是落对象:
本模块的核条数(`missing_refs` / `late_refs`)、资金确认、核对器 `catalyst` 都不读那张表。读正负面只有 `book_basis.model_polarity_of`
(两张表一起读 · 谁最后裁谁算)。
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, time
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import _CN_TZ  # noqa: PLC2701

logger = get_logger("db")

#: 三格与四选一(`catalyst_disposals` 的 CHECK 同一份)
LEVELS: tuple[str, ...] = ("macro", "industry", "company")
FRESHNESS: tuple[str, ...] = ("first", "reconfirm")
POLARITIES: tuple[str, ...] = ("positive", "negative", "neutral")
DISPOSALS: tuple[str, ...] = ("pool", "watch", "map", "skip")
#: 写口闸核对器认的处置(只有进候选池与点名盯盘的算「今天有效的催化」)
CHECKER_DISPOSALS: frozenset[str] = frozenset({"pool", "watch"})
#: 对象种类
TARGET_KINDS: tuple[str, ...] = ("stock", "line", "cluster", "board")
#: 机器按标题的初判(`overnight_fact_list.polarity_hint`)
POLARITY_HINTS: tuple[str, ...] = ("maybe_positive", "maybe_negative", "unclear")
#: 清单收件箱的事件类(政策急件 · 快讯加急)
INBOX_FACT_TYPES: tuple[str, ...] = ("policy_urgent", "cls_urgent")
#: `skip` 的 why 最短字数 · 其余处置的 why 最短字数
SKIP_WHY_MIN_CHARS = 8
WHY_MIN_CHARS = 4
#: 改正负面的 why 最短字数
POLARITY_WHY_MIN_CHARS = 8
#: 写落对象的任务 · 改正负面的任务
DISPOSE_WRITERS: frozenset[str] = frozenset({"overnight_sentinel"})
POLARITY_WRITERS: frozenset[str] = frozenset(
    {"overnight_sentinel", "endgame_plan_am", "endgame_plan"}
)
#: 落对象之外的正负面裁定(`fact_polarity_rulings` · 迁移 0354 · 规则 `judge.fact_polarity` · 用户 2026-11-27 拍板给庭开写口):
#:   庭夜里核硬事实时裁 · 执行官盘中改裁今天没有落对象的硬事实(今天已落对象的走 `catalyst_polarity`)· 迁移里 CHECK 是同一份(单测钉)
COURT_TASK = "daily_council"
DESK_TASKS: frozenset[str] = frozenset({"endgame_plan_am", "endgame_plan"})
RULING_WRITERS: frozenset[str] = frozenset({COURT_TASK, *DESK_TASKS})
#: 谁裁的 → 人话(回执 · 预核包 · 核对器拒收话共用)
RULER_ZH: dict[str, str] = {
    "daily_council": "裁决庭",
    "overnight_sentinel": "哨兵",
    "endgame_plan_am": "执行官上午场",
    "endgame_plan": "执行官下午场",
    "machine": "机器初判",
}
_POLARITY_ZH = {"positive": "正面", "negative": "负面", "neutral": "中性"}
_HF_REF_RE = re.compile(r"^hf:(\d+)$")
#: 资金确认判据(B 类 · 写死方法不写死数):指向的票竞价涨幅与竞价额 ÷ 昨日成交额都在**当天全市场竞价存档**的这个分位以上 ⇒ 资金确认
#:   (11-26 现查:竞价涨幅 p90 = 2.13% · 竞价额比 p90 = 0.0115 · 两样都过的 70 只 / 5,504 只)
MONEY_CONFIRM_QUANTILE = 0.9
#: fact_ref 前缀
FACT_REF_HARD = "hf:"
FACT_REF_INBOX = "inbox:"
#: 桩之后增补(2026-11-27 · 主会话同意 · 只加一个取值):点到盯盘票面的财联社快讯
FACT_REF_CLS = "cls:"
#: 对象键的形状(与打法表候选池同一份)
_KEY_RE: dict[str, re.Pattern[str]] = {
    "stock": re.compile(r"^\d{6}$"),
    "line": re.compile(r"^reason:\S+"),
    "cluster": re.compile(r"^cluster:\S+"),
    "board": re.compile(r"^board:\S+"),
}
_CODE_RE = re.compile(r"^\d{6}$")
_POLARITY_HINT = {"positive": "maybe_positive", "negative": "maybe_negative", "neutral": "unclear"}


class CatalystError(ValueError):
    """落对象拒收(点名第几条、哪一格)."""


def _aware(x: datetime) -> datetime:
    return x if x.tzinfo else x.replace(tzinfo=_CN_TZ)


def _window_from(d: date) -> datetime | None:
    """隔夜窗的起点 = 上一交易日 15:00(北京)· 日历读不到 ⇒ None."""
    from src.mcp_shared.trading_session import prev_trading_day

    pd_ = prev_trading_day(d)
    return datetime.combine(pd_, time(15, 0), tzinfo=_CN_TZ) if pd_ else None


def scope_codes(conn: Any, d: date) -> set[str]:
    """清单盖哪些票:持仓 ∪ 盯盘面(当日点名 · 夜版票卡)∪ 打法表候选池里的票."""
    from src.db.playbook import pool_objects

    out: set[str] = set()
    sqls = (
        (
            "SELECT DISTINCT code FROM holdings WHERE closed_at IS NULL AND COALESCE(quantity_shares, 0) > 0",
            (),
        ),
        ("SELECT code FROM desk_watch_names WHERE trade_date = %s", (d,)),
        (
            "SELECT object_key AS code FROM object_card_night WHERE service_date = %s AND kind = 'stock'",
            (d,),
        ),
    )
    for sql, params in sqls:
        try:
            with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
                cur.execute(sql, params)
                out |= {str(r["code"]) for r in cur.fetchall() if r.get("code")}
        except Exception as e:  # noqa: BLE001 · 一路读不到只少这一路(日志)
            logger.warning(
                f"catalyst_disposals · 盯盘票面一路读不到 · {type(e).__name__}: {e!s:.80}"
            )
    try:
        with conn.transaction():
            for items in pool_objects(conn, d).values():
                out |= {str(x["key"]) for x in items if x.get("kind") == "stock"}
    except Exception as e:  # noqa: BLE001
        logger.warning(f"catalyst_disposals · 打法表候选池读不到 · {type(e).__name__}: {e!s:.80}")
    return {c for c in out if _CODE_RE.match(c)}


# rule:sentinel.catalyst_disposal
def build_fact_list(conn: Any, d: date, now: datetime) -> list[dict[str, Any]]:
    """隔夜事实清单(读硬事实表 · 事件收件箱 · 财联社快讯 · 不写)⇒
    `[{fact_ref, source, source_id, code, title, summary, polarity_hint, hint_basis, event_at, payload}]`.

    窗 = 上一交易日 15:00 → now。硬事实:盯盘票面里的票、`announced_at` 落在窗里(排期类照样按公告时刻认)·
    收件箱:`policy_urgent` / `cls_urgent`、`detected_at` 落在窗里 · 快讯:`publish_ts` 落在窗里且 `matched_codes` 点到盯盘票面(桩之后增补)。正负面只是机器初判(硬事实的标题规则极性 · 收件箱的方向)。
    """
    wf = _window_from(d)
    if wf is None:
        return []
    n = _aware(now)
    codes = sorted(scope_codes(conn, d))
    facts: list[dict[str, Any]] = []
    with conn.cursor(row_factory=dict_row) as cur:
        if codes:
            cur.execute(
                "SELECT h.id, h.code, s.name, h.fact_kind, h.polarity, h.title, h.announced_at, h.source, h.detected_by "
                "FROM hard_facts h LEFT JOIN stocks s ON s.code = h.code "
                "WHERE h.code = ANY(%s) AND h.announced_at > %s AND h.announced_at <= %s ORDER BY h.announced_at, h.id",
                (codes, wf, n),
            )
            for r in cur.fetchall():
                pol = str(r.get("polarity") or "neutral")
                facts.append(
                    {
                        "fact_ref": f"{FACT_REF_HARD}{r['id']}",
                        "source": "hard_facts",
                        "source_id": int(r["id"]),
                        "code": r["code"],
                        "title": str(r.get("title") or r["fact_kind"])[:300],
                        "summary": f"{r['code']} {r.get('name') or ''} · {r['fact_kind']} · {str(r.get('title') or '')[:80]}",
                        "polarity_hint": _POLARITY_HINT.get(pol, "unclear"),
                        "hint_basis": f"硬事实表标题规则极性 {pol}(只是初判 · 读正文后裁)",
                        "event_at": r.get("announced_at"),
                        "payload": {
                            "fact_kind": r["fact_kind"],
                            "source": r.get("source"),
                            "detected_by": r.get("detected_by"),
                        },
                    }
                )
        cur.execute(
            "SELECT event_id, code, sector, direction, event_type, payload, detected_at FROM event_inbox "
            "WHERE event_type = ANY(%s) AND detected_at > %s AND detected_at <= %s ORDER BY detected_at, event_id",
            (list(INBOX_FACT_TYPES), wf, n),
        )
        for r in cur.fetchall():
            p = r.get("payload") or {}
            title = str(p.get("title") or p.get("headline") or p.get("topic") or r["event_type"])[
                :300
            ]
            dirn = str(r.get("direction") or "")
            hint = (
                "maybe_positive"
                if dirn == "up"
                else "maybe_negative"
                if dirn == "down"
                else "unclear"
            )
            facts.append(
                {
                    "fact_ref": f"{FACT_REF_INBOX}{r['event_id']}",
                    "source": "event_inbox",
                    "source_id": int(r["event_id"]),
                    "code": r.get("code"),
                    "title": title,
                    "summary": f"{r['event_type']} · {r.get('code') or r.get('sector') or '市场'} · {title[:80]}",
                    "polarity_hint": hint,
                    "hint_basis": f"收件箱方向 {dirn or '无'}(只是初判 · 读正文后裁)",
                    "event_at": r.get("detected_at"),
                    "payload": {"event_type": r["event_type"], "sector": r.get("sector")},
                }
            )
        if codes:
            # 桩之后增补(2026-11-27):昨收之后点到盯盘票面(matched_codes 有交集)的快讯 · 同票同题多条各自一行(不在机器这头合并)
            cur.execute(
                "SELECT id, publish_ts, title, content, matched_codes FROM cls_telegraph "
                "WHERE publish_ts > %s AND publish_ts <= %s AND matched_codes && %s::text[] ORDER BY publish_ts, id",
                (wf, n, codes),
            )
            for r in cur.fetchall():
                hit = sorted(set(r.get("matched_codes") or []) & set(codes))
                title = str(r.get("title") or r.get("content") or "")[:300]
                facts.append(
                    {
                        "fact_ref": f"{FACT_REF_CLS}{r['id']}",
                        "source": "cls_telegraph",
                        "source_id": int(r["id"]),
                        "code": hit[0] if hit else None,
                        "title": title,
                        "summary": f"快讯 · {'、'.join(hit[:5])} · {title[:80]}",
                        "polarity_hint": _title_hint(title),
                        "hint_basis": "快讯标题关键词初判(只是初判 · 读正文后裁)",
                        "event_at": r.get("publish_ts"),
                        "payload": {
                            "matched_codes": list(r.get("matched_codes") or [])[:30],
                            "hit_codes": hit,
                        },
                    }
                )
    return facts


#: 快讯标题的正负面初判词(只是初判 · 读正文后裁 · 两边都中 / 都不中 ⇒ unclear)
_POS_WORDS = (
    "中标",
    "签订",
    "订单",
    "增长",
    "预增",
    "扩产",
    "供不应求",
    "涨价",
    "突破",
    "获批",
    "回购",
    "增持",
    "排单",
)
_NEG_WORDS = (
    "减持",
    "立案",
    "处罚",
    "问询",
    "下滑",
    "预亏",
    "亏损",
    "终止",
    "暴跌",
    "风险提示",
    "警示",
    "违规",
)


def _title_hint(title: str) -> str:
    pos = any(w in title for w in _POS_WORDS)
    neg = any(w in title for w in _NEG_WORDS)
    return (
        "maybe_positive" if pos and not neg else "maybe_negative" if neg and not pos else "unclear"
    )


def write_fact_list(
    conn: Any, d: date, facts: list[dict[str, Any]], *, now: datetime | None = None
) -> int:
    """清单落 `overnight_fact_list`(同键只补不覆盖 `listed_at` · 内容照新)· 不提交 ⇒ 新增几条."""
    from src.core.time_utils import now_cn

    listed = _aware(now or now_cn())
    added = 0
    with conn.cursor(row_factory=dict_row) as cur:
        for f in facts:
            cur.execute(
                "INSERT INTO overnight_fact_list (trade_date, fact_ref, source, source_id, code, title, summary, polarity_hint, "
                "hint_basis, event_at, payload, listed_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (trade_date, fact_ref) DO UPDATE SET title = EXCLUDED.title, summary = EXCLUDED.summary, "
                "polarity_hint = EXCLUDED.polarity_hint, hint_basis = EXCLUDED.hint_basis, payload = EXCLUDED.payload "
                "RETURNING (xmax = 0) AS inserted",
                (
                    d,
                    f["fact_ref"],
                    f["source"],
                    f["source_id"],
                    f.get("code"),
                    f["title"],
                    f["summary"],
                    f["polarity_hint"],
                    f.get("hint_basis"),
                    f.get("event_at"),
                    _j(f.get("payload") or {}),
                    listed,
                ),
            )
            added += int(bool((cur.fetchone() or {}).get("inserted")))
    return added


def fact_list(conn: Any, d: date) -> list[dict[str, Any]]:
    """读这一天的清单(哨兵 · 读口)⇒ 形状同 `build_fact_list` + `listed_at`."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT * FROM overnight_fact_list WHERE trade_date = %s ORDER BY event_at NULLS LAST, fact_ref",
            (d,),
        )
        return [dict(r) for r in cur.fetchall()]


def _j(x: Any) -> Jsonb:
    return Jsonb(json.loads(json.dumps(x, ensure_ascii=False, default=str)))


def _item_problems(it: Any, i: int) -> tuple[dict[str, Any] | None, list[str]]:
    w = f"items[{i}]"
    if not isinstance(it, dict):
        return None, [
            f"{w} 要写 {{fact_ref, level, freshness, polarity, disposal, book?, target?, codes?, why}}"
        ]
    p: list[str] = []
    ref = str(it.get("fact_ref") or "").strip()
    if not ref:
        p.append(f"{w}.fact_ref 缺(预核包隔夜事实清单里那条的键 · 清单外的自己起一个)")
    for k, vals in (
        ("level", LEVELS),
        ("freshness", FRESHNESS),
        ("polarity", POLARITIES),
        ("disposal", DISPOSALS),
    ):
        if it.get(k) not in vals:
            p.append(f"{w}.{k} ∈ {list(vals)}(收到 {it.get(k)!r})")
    disp = it.get("disposal")
    book = it.get("book")
    tgt = it.get("target")
    tk = tkey = None
    if tgt is not None:
        if not isinstance(tgt, dict) or tgt.get("kind") not in TARGET_KINDS:
            p.append(f"{w}.target 要写 {{kind ∈ {list(TARGET_KINDS)}, key}}")
        else:
            tk, tkey = str(tgt["kind"]), str(tgt.get("key") or "").strip()
            if tk == "stock" and tkey.isdigit():
                tkey = tkey.zfill(6)
            if not _KEY_RE[tk].match(tkey):
                p.append(
                    f"{w}.target.key 写法不对(stock 6 位码 · line reason:<词> · cluster cluster:<簇码> · board board:<板块>)"
                )
    if disp == "pool":
        if book not in ("trend", "contra", "event"):
            p.append(f"{w}:pool 必带 book ∈ trend / contra / event(进哪本账的候选池)")
        if tk is None:
            p.append(f"{w}:pool 必带 target={{kind, key}}(进池的是对象)")
    elif book is not None and book not in ("trend", "contra", "event"):
        p.append(f"{w}.book ∈ trend / contra / event")
    if disp == "map" and tk is None:
        p.append(f"{w}:map 必带 target={{kind ∈ board / cluster / line, key}}(映射到哪个板块或簇)")
    why = str(it.get("why") or "").strip()
    if disp == "skip" and len(why) < SKIP_WHY_MIN_CHARS:
        p.append(f"{w}:skip 的 why 写明不做的原因(≥{SKIP_WHY_MIN_CHARS} 字)")
    elif len(why) < WHY_MIN_CHARS:
        p.append(f"{w}.why 要一句(≥{WHY_MIN_CHARS} 字)")
    codes = it.get("codes") or []
    if not isinstance(codes, list):
        p.append(f"{w}.codes 要一个列表 [6 位码]")
        codes = []
    cs = sorted({str(c).strip().zfill(6) for c in codes if str(c).strip()})
    if any(not _CODE_RE.match(c) for c in cs):
        p.append(f"{w}.codes 只收 6 位码")
    norm = {
        "fact_ref": ref,
        "level": it.get("level"),
        "freshness": it.get("freshness"),
        "polarity": it.get("polarity"),
        "disposal": disp,
        "book": book,
        "target_kind": tk,
        "target_key": tkey,
        "codes": cs,
        "why": why[:500],
    }
    return norm, p


def hf_id(ref: Any) -> int | None:
    """`hf:<硬事实 id>` ⇒ id · 别的写法 ⇒ None."""
    m = _HF_REF_RE.match(str(ref or "").strip())
    return int(m.group(1)) if m else None


def _brief(mv: dict[str, Any]) -> dict[str, Any]:
    """一条现行裁定的留痕摘要(谁 · 何时 · 什么 · 为什么 · 出处号)."""
    return {
        "source": mv.get("source"),
        "ruling_id": mv.get("ruling_id"),
        "disposal_id": mv.get("disposal_id"),
        "by": mv.get("by"),
        "at": mv.get("at"),
        "polarity": mv.get("polarity"),
        "why": str(mv.get("why") or "")[:200],
    }


# rule:judge.fact_polarity
def _prior_rulings(
    conn: Any, norms: list[dict[str, Any]], d: date, probs: list[str]
) -> dict[str, dict[str, Any] | None]:
    """落对象之前这条硬事实已有的模型裁定(庭 / 执行官 / 别的日子的落对象)⇒ {fact_ref: prior_ruling | None}.

    沿用还是改判都记(`agreed` · `to`);改判而 why 不到 `POLARITY_WHY_MIN_CHARS` 字 ⇒ 往 `probs` 里加一条(整单拒)。
    哨兵重写自己今天这一行 ⇒ 沿用那一行原有的 `prior_ruling`(重算 agreed)。只有 `hf:` 硬事实有模型裁定。"""
    from src.core.book_basis import model_polarity_of

    out: dict[str, dict[str, Any] | None] = {}
    for i, x in enumerate(norms):
        fid = hf_id(x["fact_ref"])
        if fid is None:
            continue
        mv = model_polarity_of(conn, fid, d)
        base: dict[str, Any] | None
        if (
            mv is not None
            and mv.get("source") == "disposal"
            and mv.get("trade_date") == d.isoformat()
        ):
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT prior_ruling FROM catalyst_disposals WHERE id = %s",
                    (mv["disposal_id"],),
                )
                base = (cur.fetchone() or {}).get("prior_ruling")
        else:
            base = _brief(mv) if mv is not None else None
        if not base:
            out[x["fact_ref"]] = None
            continue
        agreed = base.get("polarity") == x["polarity"]
        out[x["fact_ref"]] = {**base, "to": x["polarity"], "agreed": agreed}
        if not agreed and len(x["why"]) < POLARITY_WHY_MIN_CHARS:
            who = RULER_ZH.get(str(base.get("by")), str(base.get("by")))
            probs.append(
                f"items[{i}]:与{who}的裁定不同({x['fact_ref']} {base.get('polarity')} → {x['polarity']})"
                f"⇒ why 写为什么(≥{POLARITY_WHY_MIN_CHARS} 字 · 读了正文哪一句)"
            )
    return out


# rule:sentinel.catalyst_disposal
def dispose(conn: Any, *, task_id: str, items: Any, now: datetime | None = None) -> dict[str, Any]:
    """落对象 ⇒ `{trade_date, written: [{disposal_id, fact_ref, disposal, extra}], extra_refs, missing_refs, merged: [{book, key, version}],
    playbook_note?}` · 提交.

    清单里每条都要有一行处置:漏的照收已写的、`missing_refs` 点名(不拒 · 载体不静默)。`pool` 的对象并进打法表那本账的候选池(新一版)。
    同一条事实再写 = 覆盖并把上一版推进 `history`。
    """
    from src.core.time_utils import now_cn
    from src.db.playbook import merge_pool_item

    if task_id not in DISPOSE_WRITERS:
        raise CatalystError(
            f"落对象只由哨兵写(task_id ∈ {sorted(DISPOSE_WRITERS)} · 收到 {task_id!r})"
        )
    if not isinstance(items, list) or not items:
        raise CatalystError("catalyst_dispose 必带 items=[…](清单里每条隔夜事实一行处置)")
    norms: list[dict[str, Any]] = []
    probs: list[str] = []
    for i, it in enumerate(items):
        nm, p = _item_problems(it, i)
        probs += p
        if nm is not None:
            norms.append(nm)
    dup = sorted(
        {x["fact_ref"] for x in norms if [y["fact_ref"] for y in norms].count(x["fact_ref"]) > 1}
    )
    if dup:
        probs.append(f"同一条事实写了两行:{dup}(一条事实一个处置)")
    if probs:
        raise CatalystError("落对象拒收:" + " · ".join(probs))
    n = _aware(now or now_cn())
    d = n.date()
    priors = _prior_rulings(conn, norms, d, probs)
    if probs:
        raise CatalystError("落对象拒收:" + " · ".join(probs))
    listed = {str(f["fact_ref"]) for f in fact_list(conn, d)}
    written: list[dict[str, Any]] = []
    merged: list[dict[str, Any]] = []
    note = None
    with conn.cursor(row_factory=dict_row) as cur:
        for x in norms:
            extra = x["fact_ref"] not in listed
            cur.execute(
                "SELECT * FROM catalyst_disposals WHERE trade_date = %s AND fact_ref = %s",
                (d, x["fact_ref"]),
            )
            old = cur.fetchone()
            prior = priors.get(x["fact_ref"])
            vals = (
                task_id,
                extra,
                x["level"],
                x["freshness"],
                x["polarity"],
                x["disposal"],
                x["book"],
                x["target_kind"],
                x["target_key"],
                x["codes"],
                x["why"],
                _j(prior) if prior is not None else None,
            )
            if old is None:
                cur.execute(
                    "INSERT INTO catalyst_disposals (task_id, extra, level, freshness, polarity, disposal, book, target_kind, "
                    "target_key, codes, why, prior_ruling, trade_date, fact_ref, created_at, updated_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                    (*vals, d, x["fact_ref"], n, n),
                )
            else:
                hist = {
                    k: old.get(k)
                    for k in (
                        "level",
                        "freshness",
                        "polarity",
                        "disposal",
                        "book",
                        "target_kind",
                        "target_key",
                        "codes",
                        "why",
                        "prior_ruling",
                        "updated_at",
                    )
                }
                cur.execute(
                    "UPDATE catalyst_disposals SET task_id = %s, extra = %s, level = %s, freshness = %s, polarity = %s, "
                    "disposal = %s, book = %s, target_kind = %s, target_key = %s, codes = %s, why = %s, prior_ruling = %s, "
                    "updated_at = %s, history = history || %s::jsonb WHERE id = %s RETURNING id",
                    (*vals, n, json.dumps([hist], ensure_ascii=False, default=str), old["id"]),
                )
            did = int((cur.fetchone() or {})["id"])
            written.append(
                {
                    "disposal_id": did,
                    "fact_ref": x["fact_ref"],
                    "disposal": x["disposal"],
                    "extra": extra,
                }
            )
            if x["disposal"] == "pool":
                item = {
                    "kind": x["target_kind"],
                    "key": x["target_key"],
                    "why": f"隔夜事实 {x['fact_ref']} 落对象({x['level']} · {x['polarity']})· {x['why'][:60]}",
                }
                ver = merge_pool_item(
                    conn,
                    plan_date=d,
                    book=str(x["book"]),
                    item=item,
                    by=task_id,
                    ref=f"catalyst#{did}",
                    now=n,
                )
                if ver is None:
                    note = "今天还没有打法表 ⇒ 落对象照收,执行官写简版(revise_playbook base='desk')时自动并进候选池"
                else:
                    cur.execute(
                        "UPDATE catalyst_disposals SET playbook_version = %s WHERE id = %s",
                        (ver, did),
                    )
                    merged.append({"book": x["book"], "key": x["target_key"], "version": ver})
        cur.execute("SELECT fact_ref FROM catalyst_disposals WHERE trade_date = %s", (d,))
        done = {str(r["fact_ref"]) for r in cur.fetchall()}
    conn.commit()
    flist = fact_list(conn, d)
    missing = [
        {"fact_ref": f["fact_ref"], "title": f["title"]} for f in flist if f["fact_ref"] not in done
    ]
    pr = [{"fact_ref": ref, **p} for ref, p in priors.items() if p is not None]
    out: dict[str, Any] = {
        "trade_date": d.isoformat(),
        "written": written,
        "extra_refs": [w["fact_ref"] for w in written if w["extra"]],
        "missing_refs": missing,
        "n_list": len(flist),
        "merged": merged,
        "prior_rulings": pr,
    }
    differ = [p for p in pr if not p.get("agreed")]
    if differ:
        out["polarity_note"] = (
            "与"
            + "、".join(
                f"{RULER_ZH.get(str(p.get('by')), p.get('by'))}的裁定不同:{p['fact_ref']} "
                f"{_POLARITY_ZH.get(str(p.get('polarity')), p.get('polarity'))} → {_POLARITY_ZH.get(str(p.get('to')), p.get('to'))}"
                for p in differ
            )
            + "(谁最后裁谁算 · 你的裁定现行 · 庭 / 执行官那一条与你的 why 都留在 prior_ruling)"
        )
    if missing:
        out["warning"] = f"清单 {len(flist)} 条里漏了 {len(missing)} 条没落对象:" + "、".join(
            m["fact_ref"] for m in missing[:12]
        )
    if note:
        out["playbook_note"] = note
    return out


# rule:judge.fact_polarity
def rejudge_polarity(
    conn: Any,
    *,
    task_id: str,
    disposal_id: int,
    polarity: str,
    why: str | None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """改一条处置的正负面(补 2)⇒ `{disposal_id, from, to, at, by, over?}` · 留痕 `polarity_log` · 提交.

    `hf:` 硬事实的「改之前」= 此刻现行的模型裁定(`model_polarity_of` · 庭在这条落对象之后又裁过 ⇒ from 是庭的 · `over` 记那一条);
    其余事实 = 这一行自己的正负面。改成与现行相同 ⇒ 拒(没改)。"""
    from src.core.book_basis import model_polarity_of
    from src.core.time_utils import now_cn

    if task_id not in POLARITY_WRITERS:
        raise CatalystError(f"改正负面只属 {sorted(POLARITY_WRITERS)}(收到 {task_id!r})")
    if polarity not in POLARITIES:
        raise CatalystError(f"polarity ∈ {list(POLARITIES)}(收到 {polarity!r})")
    w = str(why or "").strip()
    if len(w) < POLARITY_WHY_MIN_CHARS:
        raise CatalystError(f"改正负面要 why(≥{POLARITY_WHY_MIN_CHARS} 字 · 读了正文哪一句)")
    n = _aware(now or now_cn())
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id, polarity, trade_date, fact_ref FROM catalyst_disposals WHERE id = %s",
            (int(disposal_id),),
        )
        r = cur.fetchone()
        if r is None:
            raise CatalystError(f"disposal_id={disposal_id} 没有这条落对象")
        before, over = r["polarity"], None
        fid = hf_id(r["fact_ref"])
        if fid is not None:
            mv = model_polarity_of(conn, fid, n.date())
            if mv is not None and not (
                mv.get("source") == "disposal" and mv.get("disposal_id") == int(r["id"])
            ):
                before, over = mv["polarity"], _brief(mv)
        if before == polarity:
            who = f"({RULER_ZH.get(str(over['by']), over['by'])} · 现行)" if over else ""
            raise CatalystError(f"disposal_id={disposal_id} 已是 {polarity}{who}(没改)")
        rec: dict[str, Any] = {
            "at": n.isoformat(timespec="seconds"),
            "by": task_id,
            "from": before,
            "to": polarity,
            "why": w[:300],
        }
        if over is not None:
            rec["over"] = over
        cur.execute(
            "UPDATE catalyst_disposals SET polarity = %s, updated_at = %s, polarity_log = polarity_log || %s::jsonb WHERE id = %s",
            (polarity, n, json.dumps([rec], ensure_ascii=False), int(disposal_id)),
        )
    conn.commit()
    return {"disposal_id": int(disposal_id), **rec}


def _ruling_problems(it: Any, i: int) -> tuple[dict[str, Any] | None, list[str]]:
    from src.db.line_ruling import _SOURCE_TAG_RE  # noqa: PLC2701 · 来源标签与线 / 簇裁定同一张表

    w = f"items[{i}]"
    if not isinstance(it, dict):
        return None, [f"{w} 要写 {{fact_ref: 'hf:<硬事实 id>', polarity, why}}"]
    p: list[str] = []
    ref = str(it.get("fact_ref") or "").strip()
    fid = hf_id(ref)
    if fid is None:
        p.append(
            f"{w}.fact_ref 只收 hf:<硬事实 id>(收到 {ref!r} · 票卡硬事实格 / 隔夜事实清单里那条的键;"
            "收件箱与快讯的正负面在哨兵落对象里裁)"
        )
    pol = it.get("polarity")
    if pol not in POLARITIES:
        p.append(f"{w}.polarity ∈ {list(POLARITIES)}(收到 {pol!r})")
    why = str(it.get("why") or "").strip()
    if len(why) < POLARITY_WHY_MIN_CHARS:
        p.append(f"{w}.why 一句为什么(≥{POLARITY_WHY_MIN_CHARS} 字 · 读了正文哪一句)")
    elif not _SOURCE_TAG_RE.search(why):
        p.append(
            f"{w}.why 同一行带来源标签(〔公告〕〔MCP:get_announcement_body〕〔PG:hard_facts〕…)"
        )
    return {"fact_ref": ref, "fact_id": fid, "polarity": pol, "why": why[:300]}, p


# rule:judge.fact_polarity
def rule_fact_polarity(
    conn: Any, *, task_id: str, items: Any, now: datetime | None = None
) -> dict[str, Any]:
    """落对象之外的正负面裁定(用户 2026-11-27 拍板给庭开写口)⇒ 一次裁定一行 `fact_polarity_rulings` · 提交.

    写方:庭(`daily_council` · 夜里核硬事实时裁 · 从庭日之后第一个交易日起算数)· 执行官两场(改裁**今天没有落对象**的硬事实 ·
    当天起算数;今天已落对象的拒并指路 `catalyst_polarity(disposal_id)`)。每条 `{fact_ref: 'hf:<id>', polarity, why}`:
    `fact_ref` 要是硬事实表里查得到的一行 · polarity 三值 · why ≥ `POLARITY_WHY_MIN_CHARS` 字且带来源标签;一条不合格整单拒。
    同一写方同值重写 ⇒ 不另起一行(`changed=false`);改值 ⇒ 新一行,`prev` = 改之前的现行裁定(没人裁过 = 机器初判)。
    只裁正负面:不落对象,哨兵的核条数(漏 / 晚到)不读这张表。

    ⇒ `{status, task_id, service_date, written: [{fact_ref, ruling_id, code, polarity, changed, from}], n_changed}`."""
    from src.core.book_basis import model_polarity_of
    from src.core.time_utils import now_cn
    from src.mcp_shared.trading_session import night_service_date

    if task_id not in RULING_WRITERS:
        raise CatalystError(
            f"fact_polarity 只收 task_id ∈ {sorted(RULING_WRITERS)}(收到 {task_id!r} · "
            "哨兵的正负面写在落对象每条的 polarity 里 · desk_act(op='catalyst_dispose'))"
        )
    if not isinstance(items, list) or not items:
        raise CatalystError(
            "fact_polarity 必带 items=[{fact_ref: 'hf:<硬事实 id>', polarity, why}](核过哪条硬事实写哪条)"
        )
    norms: list[dict[str, Any]] = []
    probs: list[str] = []
    for i, it in enumerate(items):
        nm, p = _ruling_problems(it, i)
        probs += p
        if nm is not None:
            norms.append(nm)
    refs = [x["fact_ref"] for x in norms if x["fact_id"] is not None]
    dup = sorted({r for r in refs if refs.count(r) > 1})
    if dup:
        probs.append(f"同一条硬事实写了两行:{dup}(一条一个裁定)")
    n = _aware(now or now_cn())
    ids = sorted({int(x["fact_id"]) for x in norms if x["fact_id"] is not None})
    facts: dict[int, dict[str, Any]] = {}
    with conn.cursor(row_factory=dict_row) as cur:
        if ids:
            cur.execute(
                "SELECT id, code, fact_kind, polarity, title FROM hard_facts WHERE id = ANY(%s)",
                (ids,),
            )
            facts = {int(r["id"]): dict(r) for r in cur.fetchall()}
        gone = [f"hf:{i}" for i in ids if i not in facts]
        if gone:
            probs.append(f"硬事实表里没有:{gone}(fact_ref 照票卡硬事实格 / 隔夜事实清单抄)")
        if task_id in DESK_TASKS and refs:
            cur.execute(
                "SELECT id, fact_ref FROM catalyst_disposals WHERE trade_date = %s AND fact_ref = ANY(%s) ORDER BY id",
                (n.date(), refs),
            )
            for r in cur.fetchall():
                probs.append(
                    f"{r['fact_ref']} 今天哨兵已落对象 #{r['id']} ⇒ 改裁走 "
                    f"desk_act(op='catalyst_polarity', disposal_id={r['id']}, polarity, why)"
                )
    if probs:
        raise CatalystError("正负面裁定拒收:" + " · ".join(probs))
    sd = night_service_date(n) if task_id == COURT_TASK else n.date()
    written: list[dict[str, Any]] = []
    with conn.cursor(row_factory=dict_row) as cur:
        for x in norms:
            fid = int(x["fact_id"])
            f = facts[fid]
            mv = model_polarity_of(conn, fid, sd)
            if (
                mv is not None
                and mv.get("source") == "ruling"
                and mv.get("by") == task_id
                and mv.get("polarity") == x["polarity"]
            ):
                written.append(
                    {
                        "fact_ref": x["fact_ref"],
                        "ruling_id": mv["ruling_id"],
                        "code": f["code"],
                        "polarity": x["polarity"],
                        "changed": False,
                        "from": None,
                        "note": f"同值 · 沿用裁定 #{mv['ruling_id']}(没另起一行)",
                    }
                )
                continue
            prev = (
                _brief(mv)
                if mv is not None
                else {
                    "source": "machine",
                    "by": "machine",
                    "polarity": f["polarity"],
                    "why": "硬事实表标题规则极性(只是初判)",
                }
            )
            cur.execute(
                "INSERT INTO fact_polarity_rulings (fact_id, fact_ref, service_date, task_id, polarity, why, ruled_at, prev) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (fid, x["fact_ref"], sd, task_id, x["polarity"], x["why"], n, _j(prev)),
            )
            written.append(
                {
                    "fact_ref": x["fact_ref"],
                    "ruling_id": int((cur.fetchone() or {})["id"]),
                    "code": f["code"],
                    "polarity": x["polarity"],
                    "changed": True,
                    "from": prev,
                }
            )
    conn.commit()
    return {
        "status": "recorded",
        "task_id": task_id,
        "service_date": sd.isoformat(),
        "written": written,
        "n_changed": sum(1 for w_ in written if w_["changed"]),
    }


def of_day(conn: Any, d: date) -> list[dict[str, Any]]:
    """这一天全部处置 ⇒ `[{disposal_id, fact_ref, extra, level, freshness, polarity, disposal, book, target:{kind,key}|None, codes, why,
    task_id, created_at, polarity_log, prior_ruling, playbook_version, confirmed_by_money, title?, source?}]`."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT c.*, f.title, f.source AS fact_source FROM catalyst_disposals c "
            "LEFT JOIN overnight_fact_list f ON f.trade_date = c.trade_date AND f.fact_ref = c.fact_ref "
            "WHERE c.trade_date = %s ORDER BY c.id",
            (d,),
        )
        rows = [dict(r) for r in cur.fetchall()]
    return [
        {
            "disposal_id": int(r["id"]),
            "fact_ref": r["fact_ref"],
            "extra": bool(r["extra"]),
            "level": r["level"],
            "freshness": r["freshness"],
            "polarity": r["polarity"],
            "disposal": r["disposal"],
            "book": r.get("book"),
            "target": {"kind": r["target_kind"], "key": r["target_key"]}
            if r.get("target_key")
            else None,
            "codes": list(r.get("codes") or []),
            "why": r["why"],
            "task_id": r["task_id"],
            "created_at": r.get("created_at"),
            "updated_at": r.get("updated_at"),
            "polarity_log": r.get("polarity_log") or [],
            "prior_ruling": r.get("prior_ruling"),
            "playbook_version": r.get("playbook_version"),
            "confirmed_by_money": r.get("confirmed_by_money"),
            "title": r.get("title"),
            "source": r.get("fact_source"),
        }
        for r in rows
    ]


def disposals_block(conn: Any, d: date) -> dict[str, Any]:
    """`query_battle_plan().catalyst_disposals` ⇒ `{items: of_day(...), n_list, n_disposed, missing_refs: [{fact_ref, title}],
    late_refs: [{fact_ref, title}](哨兵落对象之后才进清单的)}`."""
    items = of_day(conn, d)
    flist = fact_list(conn, d)
    done = {x["fact_ref"] for x in items}
    last = max((x["created_at"] for x in items if x.get("created_at")), default=None)
    missing, late = [], []
    for f in flist:
        if f["fact_ref"] in done:
            continue
        rec = {"fact_ref": f["fact_ref"], "title": f["title"]}
        if last is not None and f.get("listed_at") and f["listed_at"] > last:
            late.append(rec)
        else:
            missing.append(rec)
    return {
        "items": items,
        "n_list": len(flist),
        "n_disposed": len(items),
        "missing_refs": missing,
        "late_refs": late,
        "missing_note": (f"漏 {len(missing)} 条:" + "、".join(m["fact_ref"] for m in missing[:12]))
        if missing
        else None,
    }


def _quantile(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    k = (len(s) - 1) * q
    lo = int(k)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def confirm_by_money(conn: Any, d: date, now: datetime) -> dict[str, Any]:
    """竞价后补 `confirmed_by_money`(只读竞价存档与线表竞价拍 · 不联网)· 不提交 ⇒ `{n, confirmed, not_confirmed, unknown}`.

    判据:指向的票(`codes` ∪ 票对象)竞价涨幅与竞价额 ÷ 昨日成交额都在当天全市场竞价存档的 `MONEY_CONFIRM_QUANTILE` 分位以上 ⇒ 确认;
    只有线 / 簇 / 板块对象 ⇒ 线表竞价那一拍的竞价中位涨幅在当天各线的同一分位以上 ⇒ 确认;读不到 ⇒ unknown。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT id, codes, target_kind, target_key FROM catalyst_disposals WHERE trade_date = %s AND disposal IN ('pool', 'watch')",
            (d,),
        )
        rows = [dict(r) for r in cur.fetchall()]
        if not rows:
            return {"n": 0, "confirmed": 0, "not_confirmed": 0, "unknown": 0}
        cur.execute(
            "SELECT code, gap_pct, amt_ratio FROM auction_snapshot_daily WHERE trade_date = %s",
            (d,),
        )
        auc = {str(r["code"]): r for r in cur.fetchall()}
        cur.execute(
            "SELECT DISTINCT ON (line_key) line_key, auction_median_gap_pct FROM line_tick_5min "
            "WHERE trade_date = %s AND tick_kind = 'auction' ORDER BY line_key, tick_ts DESC",
            (d,),
        )
        laud = {str(r["line_key"]): r.get("auction_median_gap_pct") for r in cur.fetchall()}
    q_gap = _quantile(
        [float(r["gap_pct"]) for r in auc.values() if r.get("gap_pct") is not None],
        MONEY_CONFIRM_QUANTILE,
    )
    q_amt = _quantile(
        [float(r["amt_ratio"]) for r in auc.values() if r.get("amt_ratio") is not None],
        MONEY_CONFIRM_QUANTILE,
    )
    q_line = _quantile([float(v) for v in laud.values() if v is not None], MONEY_CONFIRM_QUANTILE)
    cnt = {"confirmed": 0, "not_confirmed": 0, "unknown": 0}
    for r in rows:
        codes = list(r.get("codes") or []) + (
            [r["target_key"]] if r.get("target_kind") == "stock" else []
        )
        per = []
        for c in dict.fromkeys(codes):
            a = auc.get(c)
            if (
                a is None
                or a.get("gap_pct") is None
                or a.get("amt_ratio") is None
                or q_gap is None
                or q_amt is None
            ):
                per.append({"code": c, "verdict": "unknown", "why": "竞价存档没有这只"})
                continue
            g, m = float(a["gap_pct"]), float(a["amt_ratio"])
            ok = g >= q_gap and m >= q_amt
            per.append(
                {
                    "code": c,
                    "gap_pct": g,
                    "amt_ratio": m,
                    "verdict": "confirmed" if ok else "not_confirmed",
                }
            )
        line_part = None
        if not codes and r.get("target_key") and r.get("target_kind") != "stock":
            v = laud.get(str(r["target_key"]))
            if v is None or q_line is None:
                line_part = {
                    "key": r["target_key"],
                    "verdict": "unknown",
                    "why": "线表竞价那一拍没有这个对象",
                }
            else:
                line_part = {
                    "key": r["target_key"],
                    "auction_median_gap_pct": float(v),
                    "verdict": "confirmed" if float(v) >= q_line else "not_confirmed",
                }
        verdicts = [x["verdict"] for x in per] + ([line_part["verdict"]] if line_part else [])
        if "confirmed" in verdicts:
            vd = "confirmed"
        elif verdicts and all(v == "not_confirmed" for v in verdicts):
            vd = "not_confirmed"
        else:
            vd = "unknown"
        cnt[vd] += 1
        rec = {
            "verdict": vd,
            "codes": per,
            "line": line_part,
            "thresholds": {
                "quantile": MONEY_CONFIRM_QUANTILE,
                "gap_pct": q_gap,
                "amt_ratio": q_amt,
                "line_gap_pct": q_line,
            },
            "at": _aware(now).isoformat(timespec="seconds"),
        }
        conn.execute(
            "UPDATE catalyst_disposals SET confirmed_by_money = %s, confirmed_at = %s WHERE id = %s",
            (_j(rec), _aware(now), r["id"]),
        )
    return {"n": len(rows), **cnt}


# rule:book.event
def check_catalyst_ref(
    conn: Any, *, code: str, basis: dict[str, Any], ctx: dict[str, Any]
) -> tuple[bool, str, dict[str, Any]]:
    """写口闸核对器 `catalyst`(`book_basis.register_checker`)⇒ (过没过, 一句, 明细).

    `ref` = 今天一条 `pool` / `watch` 的落对象,且指向这只票(codes ∋ 票 · 或对象就是这只票)或它所认的对象(对象键 = 五行第 ① 行 `line_key`)。
    """
    try:
        ref = int(str(basis.get("ref")).split("#")[-1])
    except (TypeError, ValueError):
        return (
            False,
            f"book_basis.ref 写落对象记录号(catalyst_disposals.id · 收到 {basis.get('ref')!r})",
            {},
        )
    d = ctx.get("trade_date")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM catalyst_disposals WHERE id = %s", (ref,))
        r = cur.fetchone()
    if r is None:
        return False, f"落对象 #{ref} 不存在", {}
    det = {
        "disposal_id": ref,
        "fact_ref": r["fact_ref"],
        "disposal": r["disposal"],
        "target": r.get("target_key"),
    }
    if d is not None and r["trade_date"] != d:
        return False, f"落对象 #{ref} 是 {r['trade_date']} 的,不是今天的", det
    if r["disposal"] not in CHECKER_DISPOSALS:
        return (
            False,
            f"落对象 #{ref} 的处置是 {r['disposal']}(只认进候选池 pool / 点名盯盘 watch)",
            det,
        )
    c = str(code)
    lk = str(ctx.get("line_key") or "")
    if c in (r.get("codes") or []) or (
        r.get("target_kind") == "stock" and r.get("target_key") == c
    ):
        return True, f"落对象 #{ref}({r['fact_ref']} · {r['disposal']})指向 {c}", det
    if lk and r.get("target_key") == lk:
        return (
            True,
            f"落对象 #{ref}({r['fact_ref']} · {r['disposal']})指向第 ① 行认的对象 {lk}",
            det,
        )
    return (
        False,
        f"落对象 #{ref} 指向 {r.get('target_key') or r.get('codes')},不是 {c} 也不是它所认的对象 {lk or '—'}",
        det,
    )


__all__ = [
    "CHECKER_DISPOSALS",
    "COURT_TASK",
    "DESK_TASKS",
    "DISPOSALS",
    "DISPOSE_WRITERS",
    "FACT_REF_HARD",
    "FACT_REF_INBOX",
    "FACT_REF_CLS",
    "FRESHNESS",
    "INBOX_FACT_TYPES",
    "LEVELS",
    "MONEY_CONFIRM_QUANTILE",
    "POLARITIES",
    "POLARITY_HINTS",
    "POLARITY_WHY_MIN_CHARS",
    "POLARITY_WRITERS",
    "RULER_ZH",
    "RULING_WRITERS",
    "SKIP_WHY_MIN_CHARS",
    "TARGET_KINDS",
    "WHY_MIN_CHARS",
    "CatalystError",
    "build_fact_list",
    "check_catalyst_ref",
    "scope_codes",
    "confirm_by_money",
    "dispose",
    "disposals_block",
    "fact_list",
    "hf_id",
    "of_day",
    "rejudge_polarity",
    "rule_fact_polarity",
    "write_fact_list",
]
