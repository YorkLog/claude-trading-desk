"""悬空承诺总账(批5 防遗忘机制 · 2026-08-10)

⚠️ 批5 钦定(2026-08-10 · 用户拍板)· 重大变更需当场拍板 · 不允许凭感觉删除
   施工权威 = FIXPLAN-2026-08-09 §2.10 · migration 0121 · 范式 DEC-173 §16

## 这张表存在的理由(一句话)

带日期/带条件的承诺,**写完之后没有任何机制会在到期那天把它端到人面前**。

活体标本:`HARD_RULES §16 CAL-03` 由 DEC-144(2026-06-20)立下,条文自己写着
「4-6 周复评」—— 2026-08-10 复核时已是**第 7 周**,复评从未发生;
而那条过期前提正在**压制 core/北极星最需要的 t20 长尺度证据**。
不是没人负责,是没有捞它的东西。

## 两段状态机(刻意的 · 别改成一段)

`detected` → `confirmed` → 到期才进必办队列。
首灌 292 条里只导 **B 类日期 23 + C 类条件 14 = 37 条**,且**一律入 detected**:
**一次端 292 条上桌 = 第一天就被忽略 = 又造一个没人看的东西**(FIXPLAN §2.10 原话)。
机器扫出来的新条目同样只进 `detected`,**周会批量确认后**才有资格进 daily_council 段1。
"""

from __future__ import annotations

import hashlib
import re
from datetime import date as date_type
from typing import Any

import psycopg

TRIGGER_KINDS = ("date", "condition", "manual", "none")
STATUSES = ("detected", "confirmed", "resolved", "dropped")

_HANDOFF_RE = re.compile(
    r"(由|交|等|待|请)\s*用户(?![^。;]{0,16}\d{1,4}-\d{2})(?![^。;]{0,12}当场)[^。;:\uff1a]{0,12}"
    r"(拍板|定夺|决定|裁|定)(?![:\uff1a了过走的\u300d])"
    r"|用户\s*看读数"
    r"|看读数(再|后)?(拍板|定)"
    r"|是\s*用户\s*拍板事项"
)
#: 落点标记:已做 / 不必做 / 读数(指针)—— 要等人拍板的不销账,改 owner='owner' 留在台账(周会与 18:20 日报列它)
_LANDING_RE = re.compile("\\u3010落点[:\\uff1a](已做|不必做|读数)\\u3011")


def handoff_without_landing(resolution: str | None) -> bool:
    """纯函数(DEC-301 M2):销账理由把另一半交给人、却没写落点 ⇒ True(写口拒收)."""
    t = str(resolution or "")
    return bool(_HANDOFF_RE.search(t)) and not _LANDING_RE.search(t)


CATEGORIES = ("defect", "calendar", "research", "conclusion", "project")

BLOCKED_BY_MIN_CHARS = 15


def needs_blocked_by(source_doc: str | None) -> bool:  # noqa: ARG001 · 签名留给调用方(来源不再区分)
    """新登记要不要写阻塞依据 —— 2026-10-18 起一律要(见上 · 原按来源路径豁免 Cowork 终稿)."""
    return True


def dedup_key(source_doc: str | None, item: str) -> str:
    """稳定散列 = 首灌/机器扫可重跑不重复(UNIQUE 落在这一列)"""
    raw = f"{source_doc or ''}||{' '.join(str(item).split())}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:32]  # noqa: S324 · 去重非加密用途


_UPSERT_SQL = """
INSERT INTO pending_work
    (dedup_key, item, source_doc, source_section, trigger_kind, trigger_value, due_date, owner,
     status, category)
VALUES
    (%(dedup_key)s, %(item)s, %(source_doc)s, %(source_section)s, %(trigger_kind)s,
     %(trigger_value)s, %(due_date)s, %(owner)s, %(status)s, %(category)s)
ON CONFLICT (dedup_key) DO UPDATE SET
    item = EXCLUDED.item,
    source_section = EXCLUDED.source_section,
    trigger_value = EXCLUDED.trigger_value,
    due_date = EXCLUDED.due_date,
    owner = EXCLUDED.owner,
    -- category 只补不覆盖:人裁过的类别不许被机器重扫改掉(与 status 同纪律)
    category = COALESCE(pending_work.category, EXCLUDED.category)
-- ⚠️ **不更新 status** —— 重跑首灌不得把已 confirmed/resolved 的条目打回 detected
RETURNING id
"""


def upsert_item(
    conn: psycopg.Connection[Any],
    *,
    item: str,
    trigger_kind: str,
    source_doc: str | None = None,
    source_section: str | None = None,
    trigger_value: str | None = None,
    due_date: date_type | None = None,
    owner: str | None = None,
    status: str = "detected",
    category: str | None = None,
) -> int:
    """写入一条(幂等 · 重跑不改已有 status / 不覆盖已有 category)"""
    if trigger_kind not in TRIGGER_KINDS:
        raise ValueError(f"trigger_kind 必须 ∈ {TRIGGER_KINDS} · 收到 {trigger_kind!r}")
    if status not in STATUSES:
        raise ValueError(f"status 必须 ∈ {STATUSES} · 收到 {status!r}")
    if trigger_kind == "date" and due_date is None:
        raise ValueError("trigger_kind='date' 必须带 due_date —— 否则到期提醒永远不会响")
    if category is not None and category not in CATEGORIES:
        raise ValueError(f"category 必须 ∈ {CATEGORIES} · 收到 {category!r}")
    # 🔴 约束落在 confirmed 那一格,不落在 detected:机器扫出来的原始堆分不了类,
    #    逼它填就是编。定类发生在**唯一有上下文的那一刻**(周会人裁),
    #    与「date 型必须给 due_date」同一道理 —— 入账前先说清它是哪种账。
    if status == "confirmed" and category is None:
        raise ValueError(
            f"status='confirmed' 必须同时给 category ∈ {CATEGORIES} —— "
            "不定类就入账,正是「45 条永远清不完」的成因(五种性质混装在一个分母里)"
        )
    with conn.cursor() as cur:
        cur.execute(
            _UPSERT_SQL,
            {
                "dedup_key": dedup_key(source_doc, item),
                "item": item,
                "source_doc": source_doc,
                "source_section": source_section,
                "trigger_kind": trigger_kind,
                "trigger_value": trigger_value,
                "due_date": due_date,
                "owner": owner,
                "status": status,
                "category": category,
            },
        )
        row = cur.fetchone()
    if row is None:  # ON CONFLICT DO UPDATE 必返行;None 只可能是驱动异常
        raise RuntimeError("pending_work upsert 未返回 id(不静默吞 · 上层要能看见)")
    return int(row[0] if isinstance(row, tuple) else row["id"])


# ⚠️ 必办队列取数:**只认 confirmed** —— detected 是机器/首灌的原始堆,
# 进段1 会把裁决庭淹掉(292 条的教训)。周会批量确认才是入口。
# 🔴 **本查询刻意不按 category 过滤** —— `calendar` 条目的全部价值就在到期那一天响。
# 默认视图只看 defect 是**评审面**的事,
# 到期必办队列**五类通吃**;把日历滤掉才是真的把提醒删了。
#: 「已到期必办」的 WHERE —— 明细与计数**共用同一份**(2026-08-31)。
#: 🔴 抽出来的理由很具体:`due_items` 带 `LIMIT`,而 18:20 运维日报把
#: `len(due_items(...))` 当作「今天总共有几条到期」印在一条红行上 ⇒ 一旦到期条目
#: 超过 limit,那个数就**永远停在 limit**,而它自称的用途正是「清单完整性」。
#: ⇒ 计数必须走不带 LIMIT 的同一 WHERE,不能靠数明细行。
_DUE_WHERE = """
WHERE status = 'confirmed'
  AND trigger_kind = 'date'
  AND due_date IS NOT NULL
  AND due_date <= %(today)s
"""

_DUE_SQL = f"""
SELECT id, item, source_doc, source_section, trigger_kind, trigger_value, due_date, owner,
       category,
       (%(today)s::date - due_date) AS overdue_days
FROM pending_work
{_DUE_WHERE}
ORDER BY due_date, id
LIMIT %(limit)s
"""

_DUE_COUNT_SQL = f"SELECT count(*) AS n FROM pending_work {_DUE_WHERE}"

# 周会用:condition/manual/none 三型 + 尚未确认的 detected(批量确认的对象)
_REVIEW_SQL = """
SELECT id, item, source_doc, source_section, trigger_kind, trigger_value, due_date, owner, status,
       category
FROM pending_work
-- 🔴 2026-10-15 夜(`#938` ⑤ · 研判场席位报):原首行硬写 `status IN ('detected','confirmed')`,
--    与下一行的 statuses 参数取交集 ⇒ 显式查 resolved / dropped 永远返空(#889 只能 adhoc 直查)。
--    缺省口径不变:不传 statuses ⇒ 只看未结两态;传了就按传的查。
WHERE status = ANY(COALESCE(%(statuses)s::text[], ARRAY['detected', 'confirmed']))
  AND (%(kinds)s::text[] IS NULL OR trigger_kind = ANY(%(kinds)s))
  -- category IS NULL 永远进评审面:那是「机器扫出来还没人定类」的堆,
  -- 按类过滤时把它们藏起来 = 新欠账可以靠「没定类」永久隐身
  AND (%(cats)s::text[] IS NULL OR category = ANY(%(cats)s) OR category IS NULL)
ORDER BY (status = 'detected') DESC, trigger_kind, due_date NULLS LAST, id
LIMIT %(limit)s
"""

#: 五类分布(18:20 运维日报 + 周会开场读的那一行)
_COUNTS_SQL = """
SELECT COALESCE(category, '(未定类)') AS category, count(*) AS n
FROM pending_work
WHERE status = 'confirmed'
GROUP BY 1
"""


def due_items(
    conn: psycopg.Connection[Any], today: date_type, limit: int = 50
) -> list[dict[str, Any]]:
    """已确认 ∧ 日期型 ∧ 已到期 → daily_council 段1 必办队列"""
    with conn.cursor() as cur:
        cur.execute(_DUE_SQL, {"today": today, "limit": limit})
        cols = [c.name for c in cur.description or []]
        return [
            dict(zip(cols, r, strict=False)) if isinstance(r, tuple) else dict(r)
            for r in cur.fetchall()
        ]


def due_count(conn: psycopg.Connection[Any], today: date_type) -> int:
    """已到期条目**总数**(不带 LIMIT · 与 `due_items` 共用 `_DUE_WHERE`).

    🔴 存在的唯一理由:`due_items` 带 `LIMIT`,而 18:20 运维日报要在红行上印
    「今天总共有几条到期没人办」——那是**清单完整性**,数明细行会把总数钉死在 limit 上,
    而且越积压越看不出来(超过 limit 之后这个数**永远不变**)。
    """
    with conn.cursor() as cur:
        cur.execute(_DUE_COUNT_SQL, {"today": today})
        row = cur.fetchone()
    if row is None:
        return 0
    return int(row[0] if isinstance(row, tuple) else row["n"])


def review_items(
    conn: psycopg.Connection[Any],
    *,
    kinds: list[str] | None = None,
    statuses: list[str] | None = None,
    categories: list[str] | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """周会评审面(detected 排最前 = 待批量确认的)

    `categories=None` = 不过滤(全五类)。**默认值刻意留在调用方(MCP 视图层)**,
    不在这里 —— 访问层给的是真相,「默认只看 defect」是一个视图选择。
    """
    if categories is not None:
        bad = [c for c in categories if c not in CATEGORIES]
        if bad:
            raise ValueError(f"categories 含非法值 {bad} · 合法 ∈ {CATEGORIES}")
    with conn.cursor() as cur:
        cur.execute(
            _REVIEW_SQL,
            {"kinds": kinds, "statuses": statuses, "cats": categories, "limit": limit},
        )
        cols = [c.name for c in cur.description or []]
        return [
            dict(zip(cols, r, strict=False)) if isinstance(r, tuple) else dict(r)
            for r in cur.fetchall()
        ]


def set_status(
    conn: psycopg.Connection[Any],
    item_id: int,
    status: str,
    resolution: str | None = None,
    category: str | None = None,
) -> bool:
    """周会/裁决庭的处置口(confirmed / resolved / dropped)

    `status='confirmed'` 时**必须**这一行已有 category 或本次传一个 ——
    DB 侧 `ck_pw_confirmed_needs_category` 也压着,这里先报一个能读懂的错。
    """
    if status not in STATUSES:
        raise ValueError(f"status 必须 ∈ {STATUSES} · 收到 {status!r}")
    if category is not None and category not in CATEGORIES:
        raise ValueError(f"category 必须 ∈ {CATEGORIES} · 收到 {category!r}")
    with conn.cursor() as cur:
        if status == "confirmed" and category is None:
            cur.execute("SELECT category FROM pending_work WHERE id = %s", (item_id,))
            row = cur.fetchone()
            existing = (
                None if row is None else (row["category"] if isinstance(row, dict) else row[0])
            )
            if existing is None:
                raise ValueError(
                    f"确认 id={item_id} 必须同时定 category ∈ {CATEGORIES} —— "
                    "不定类就入账,正是「45 条永远清不完」的成因(五种性质混装在一个分母里)"
                )
        cur.execute(
            "UPDATE pending_work SET status = %(s)s, resolution = COALESCE(%(r)s, resolution),"
            " category = COALESCE(%(c)s, category),"
            " confirmed_at = CASE WHEN %(s)s = 'confirmed' THEN now() ELSE confirmed_at END,"
            " resolved_at = CASE WHEN %(s)s IN ('resolved','dropped') THEN now() ELSE resolved_at END"
            " WHERE id = %(i)s",
            {"s": status, "r": resolution, "c": category, "i": item_id},
        )
        return cur.rowcount > 0


def category_counts(conn: psycopg.Connection[Any]) -> dict[str, int]:
    """confirmed 条目的五类分布 —— 18:20 运维日报与周会开场读的那一行.

    🔴 卡面报的是 `defect` 那个数,**其余四类同时报出来但不当欠账** ——
    只报 defect 会让人以为另外 34 条消失了;只报总数就回到「45 条永远清不完」。
    """
    with conn.cursor() as cur:
        cur.execute(_COUNTS_SQL)
        out: dict[str, int] = {}
        for r in cur.fetchall():
            k = r["category"] if isinstance(r, dict) else r[0]
            v = r["n"] if isinstance(r, dict) else r[1]
            out[str(k)] = int(v)
    return out


# ── 机器自动转待办(AUDIT-2026-10-29 §4.1 · M2 / M4 / M6 / A11 / A15 共用一个写口)──────────────────────
# 🔴 为什么出口是台账不是运维日报:18:20 日报没有处置人(现查 10-29:没有任何 spec / 钩子 / 技能读它的红项),
#    「进日报」= 放进一个没人读的地方。台账有出口:周日「系统维护会」(开发会话 · W-C spec)按 `source_doc LIKE 'machine:%'`
#    逐条处置(修 / 合入 / 契约类只提议)。机器只**登记**,定类之外不替人裁(status 永远从 detected 起)。
#: 机器条目的来源前缀(系统维护会按它取数)
MACHINE_SOURCE_PREFIX = "machine:"
#: 机器条目的阻塞依据(铁律 49 ≥15 字 · 真实依据:机器发现的缺陷要开发会话在工作树里改并过合入门)
MACHINE_BLOCKED_BY = "待系统维护会处置 · 机器发现(0-LLM 检查器自动登记)· 修代码 / 配置要开发会话在工作树里改并过合入门"
#: 默认承接人
MACHINE_OWNER = "系统维护会"


def file_machine_defect(
    conn: psycopg.Connection[Any],
    *,
    job: str,
    key: str,
    title: str,
    evidence: str,
    first_seen: date_type,
    blocked_by: str = MACHINE_BLOCKED_BY,
    owner: str = MACHINE_OWNER,
) -> dict[str, Any]:
    """机器发现 ⇒ 自动转一条 `defect` 待办(幂等)· 返回 `{"action": created|updated|skip_dropped|reopened, "id"}`.

    - 去重键 = (`machine:<job>`, `key`):同一件事天天被扫到只更新 `trigger_value`(最新证据),不新开
    - 上一条 `dropped`(人判不必办)⇒ **不再登**(尊重裁定;要翻案是人的事)
    - 上一条 `resolved` 而又被扫到 ⇒ 新开一条「复发」(否则修过又坏的东西会因 upsert 不改 status 而永久隐身)
    - `blocked_by` 照铁律 49 并进正文(≥15 字 · 写口同款格式)
    """
    if len(blocked_by.strip()) < BLOCKED_BY_MIN_CHARS:
        raise ValueError(f"blocked_by 少于 {BLOCKED_BY_MIN_CHARS} 字(铁律 49)")
    source_doc = f"{MACHINE_SOURCE_PREFIX}{job}"
    section = key[:200]
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, status, resolved_at FROM pending_work "
            "WHERE source_doc = %s AND source_section = %s ORDER BY id DESC LIMIT 1",
            (source_doc, section),
        )
        row = cur.fetchone()
    last = None
    if row is not None:
        last = (
            (row["id"], row["status"], row["resolved_at"])
            if isinstance(row, dict)
            else (row[0], row[1], row[2])
        )
    if last is not None and last[1] in ("detected", "confirmed"):
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE pending_work SET trigger_value = %s WHERE id = %s",
                (evidence[:2000], last[0]),
            )
        return {"action": "updated", "id": int(last[0])}
    if last is not None and last[1] == "dropped":
        return {"action": "skip_dropped", "id": int(last[0])}
    reopened = last is not None and last[1] == "resolved"
    head = f"【机器发现 · {job}】{title}(首见 {first_seen.isoformat()})"
    if last is not None and reopened:
        when = last[2].date().isoformat() if last[2] is not None else "?"
        head += f"(复发 · 上一条 #{last[0]} {when} 销账)"
    new_id = upsert_item(
        conn,
        item=f"{head}\n【为什么不当场办 · 铁律 49】{blocked_by.strip()}",
        trigger_kind="condition",
        source_doc=source_doc,
        source_section=section,
        trigger_value=evidence[:2000],
        owner=owner,
        status="detected",
        category="defect",
    )
    return {"action": "reopened" if reopened else "created", "id": new_id}


__all__ = [
    "BLOCKED_BY_MIN_CHARS",
    "CATEGORIES",
    "MACHINE_BLOCKED_BY",
    "MACHINE_OWNER",
    "MACHINE_SOURCE_PREFIX",
    "STATUSES",
    "TRIGGER_KINDS",
    "category_counts",
    "dedup_key",
    "due_items",
    "file_machine_defect",
    "needs_blocked_by",
    "review_items",
    "set_status",
    "upsert_item",
]
