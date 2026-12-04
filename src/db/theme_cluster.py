"""题材簇:认定写口 · 有效簇 · 簇 ↔ 线 ↔ 票 · 核心池(派工单 B1 组 B5 · DEC-341 · 规则 `cluster.theme_cluster` · `cluster.core_pool`)

## 它是什么

机器每晚提议「哪几条原因词线是同一件事」(`src/fetch/cluster_proposals.py` · 三样依据并排);模型认(研判场夜里 · 执行官盘中增删核心池)。
认下的簇有效到**认定日(服务日)起第 `CLUSTER_VALID_TD` 个交易日收盘**;过期没人再认 ⇒ 失效、成员线各自为对象。
簇是一等对象:对象键 `cluster:<簇码>`,线表 `line_tick_5min` 里每拍一行(`object_kind='cluster'` · 读数 = 成员线合并后的线读数 · 状态过同一把尺)。

## 写口

`record_cluster_ruling(conn, task_id=, service_date=, rulings=[{op, …, why, evidence}], now=)`(MCP 同名工具 · 批量 · 逐项拒收不连坐):

| op | 必带 | 做什么 |
|---|---|---|
| `merge` | `member_lines`(≥2 条 `reason:` 线)· 可带 `cluster_code`(提议码 P… 或已有簇码 C…)· `name` | 认下 / 再认一个簇(已有簇 = 续期 + 换成员线)· 机器提议原值存 `proposal_snapshot` |
| `split` | `cluster_code` · `member_lines`(要拆出去的)· 可带 `name`(拆出 ≥2 条另成新簇)| 拆光 ⇒ 簇失效 `split_empty` |
| `rename` | `cluster_code` · `name` | 改名不换码 |
| `reject` | `cluster_code`(提议码或簇码)| 不认:提议记不认 · 有效簇提前失效 `rejected` |
| `pool_add` | `cluster_code` · `codes` · `role` | 核心池增(`source='model'`)|
| `pool_remove` | `cluster_code` · `codes` | 核心池删(行留着 `removed=true` · 机器重算不再加回)|

每个 op 都带 `why`(≥ `MIN_WHY_CHARS` 字)与 `evidence`(≥2 条本对象读数 `{key, v, as_of, obj?}` · 机器核事实 · 同 `line_state_ruling.check_object_evidence`)。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Json

#: 认定写口的 op 闭集
CLUSTER_OPS: tuple[str, ...] = ("merge", "split", "rename", "reject", "pool_add", "pool_remove")
#: 核心池角色 = 写口 `pool_add` 收的闭集(龙头 · 前排 · 中军)—— 与成员表 / 买入五行第 ② 行的角色闭集一致
#:   (`member_facts.ROLES_CLOSED` · `desk_act.STOCK_ROLES` · 🔴 全盘复盘 12-03 C2:弹性是读数 `elastic_tags`、补涨是入场类别 ⑪,
#:   都不是角色;核心池不收跟风 / unknown)
POOL_ROLES: tuple[str, ...] = ("leader", "front", "core")
#: 机器初归另带的两种**进池标签**(只说这只票为什么进池 · 不是角色 · 成员表不出 · 写口不收 · 路 A 回执 C2):
#:   `elastic` = 所属板块当天涨幅靠前的 20 厘米 / 小市值票 · `catch_up` = 与簇龙头近 20 日同涨跌最紧的票;库约束 0347 照收(旧行)
MACHINE_POOL_TAGS: tuple[str, ...] = ("elastic", "catch_up")
#: 认下的簇有效几个交易日(认定日〔服务日〕算第 1 个 · 第 N 个收盘止 · 沿用「方向 / 环节标签 3 个交易日没重判即过期」· B 类)
CLUSTER_VALID_TD = 3
#: 能认簇的场次
SOURCE_TASKS: tuple[str, ...] = ("mainline_review", "endgame_plan_am", "endgame_plan", "adhoc")
#: 一条 why 至少几字
MIN_WHY_CHARS = 6
#: 簇码 / 提议码前缀
CLUSTER_CODE_PREFIX = "C"
PROPOSAL_CODE_PREFIX = "P"
#: 对象键前缀
CLUSTER_KEY_PREFIX = "cluster:"


#: 机器初归核心池:所属板块里当天涨幅靠前收几只 · 与簇龙头近 20 日同涨跌最紧收几只(B 类起步值)
POOL_BOARD_TOP_N = 4
POOL_CORR_N = 3
#: 与龙头同涨跌的相关地板(同晚候选的横截面上四分位与它取大 · 滚动口径的同晚版)
POOL_CORR_FLOOR = 0.5
#: 同涨跌窗(交易日)
POOL_CORR_TD = 20
#: 弹性票:20 厘米板(创业板 / 科创板)或流通市值低于它(亿元)
ELASTIC_MV_YI = 80.0

_CN = timezone(timedelta(hours=8))
_ROLE_ORDER = {r: i for i, r in enumerate(POOL_ROLES + MACHINE_POOL_TAGS)}


def cluster_key(cluster_code: str) -> str:
    c = str(cluster_code or "").strip()
    return c if c.startswith(CLUSTER_KEY_PREFIX) else f"{CLUSTER_KEY_PREFIX}{c}"


def code_of_key(key: str) -> str:
    k = str(key or "").strip()
    return k[len(CLUSTER_KEY_PREFIX) :] if k.startswith(CLUSTER_KEY_PREFIX) else k


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo is not None else t.replace(tzinfo=_CN)


def _all(conn: Any, sql: str, params: Any) -> list[dict[str, Any]]:
    if hasattr(conn, "cursor") and not hasattr(conn, "fetchone"):
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(sql, params)
            return [dict(r) for r in cur.fetchall()]
    conn.execute(sql, params)
    return [dict(r) for r in conn.fetchall()]


def _one(conn: Any, sql: str, params: Any) -> dict[str, Any] | None:
    rows = _all(conn, sql, params)
    return rows[0] if rows else None


def valid_until_of(conn: Any, service_date: date) -> date:
    """认定日(服务日)起第 `CLUSTER_VALID_TD` 个交易日(含服务日 · 日历缺 ⇒ 顺延工作日)."""
    rows = _all(
        conn,
        "SELECT trade_date FROM trade_calendar WHERE trade_date >= %s AND is_trading_day ORDER BY trade_date LIMIT %s",
        (service_date, CLUSTER_VALID_TD),
    )
    if len(rows) >= CLUSTER_VALID_TD:
        return rows[-1]["trade_date"]
    d, n = service_date, 1
    while n < CLUSTER_VALID_TD:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return d


_SQL_VALID = """
SELECT cluster_code, name, member_lines, ruled_by, first_ruled_on, ruled_on, valid_until, proposal_code,
       proposal_snapshot, created_at, updated_at
  FROM theme_cluster
 WHERE invalidated_at IS NULL AND updated_at <= %(t)s
   AND (valid_until > %(d)s OR (valid_until = %(d)s AND %(hm)s < '15:00:01'))
 ORDER BY cluster_code
"""


def valid_clusters(conn: Any, as_of: datetime) -> list[dict[str, Any]]:
    t = _aware(as_of).astimezone(_CN)
    try:
        rows = _all(conn, _SQL_VALID, {"d": t.date(), "t": t, "hm": t.strftime("%H:%M:%S")})
    except Exception as e:  # noqa: BLE001 · 表没建 / 读失败 ⇒ 没有有效簇(成员线各自为对象)
        from src.core.logging import get_logger  # 台账 M102 · 路 E:读不到与「没有有效簇」要分得开

        logger = get_logger("db")
        logger.warning(
            f"theme_cluster · 有效簇读不到 ⇒ 按没有有效簇 · {type(e).__name__}: {e!s:.80}"
        )
        return []
    for r in rows:
        r["cluster_key"] = cluster_key(r["cluster_code"])
        r["member_lines"] = [str(x) for x in (r.get("member_lines") or [])]
    return rows


def clusters_by_line(conn: Any, as_of: datetime) -> dict[str, str]:
    out: dict[str, str] = {}
    for c in valid_clusters(conn, as_of):
        for lk in c["member_lines"]:
            out.setdefault(lk, c["cluster_key"])
    return out


# rule:line.same_line_max
def cluster_of_line(conn: Any, line_key: str, as_of: datetime) -> str | None:
    return clusters_by_line(conn, as_of).get(str(line_key or ""))


def _cluster_row(conn: Any, key_or_code: str, as_of: datetime) -> dict[str, Any] | None:
    code = code_of_key(key_or_code)
    return next((c for c in valid_clusters(conn, as_of) if c["cluster_code"] == code), None)


def lines_of_cluster(conn: Any, cluster_key_or_code: str, as_of: datetime) -> list[str]:
    c = _cluster_row(conn, cluster_key_or_code, as_of)
    return list(c["member_lines"]) if c else []


_SQL_POOL = """
SELECT code, role, source, trade_date, basis, removed, removed_by, removed_at, updated_at
  FROM theme_cluster_pool WHERE cluster_code = %(c)s AND updated_at <= %(t)s
"""


def pool_of(
    conn: Any, cluster_key_or_code: str, as_of: datetime, *, include_removed: bool = False
) -> list[dict[str, Any]]:
    code = code_of_key(cluster_key_or_code)
    try:
        rows = _all(conn, _SQL_POOL, {"c": code, "t": _aware(as_of)})
    except Exception as e:  # noqa: BLE001 · 表没建 ⇒ 空池
        from src.core.logging import get_logger  # 台账 M102 · 路 E:读不到与「空池」要分得开

        logger = get_logger("db")
        logger.warning(
            f"theme_cluster · {code} 核心池读不到 ⇒ 按空池 · {type(e).__name__}: {e!s:.80}"
        )
        return []
    rows = [r for r in rows if include_removed or not r.get("removed")]
    return sorted(rows, key=lambda r: (_ROLE_ORDER.get(str(r["role"]), 9), str(r["code"])))


def cluster_of_code(
    conn: Any, code: str, as_of: datetime, *, home_line_key: str | None = None
) -> str | None:
    c = str(code or "").strip()
    cl = valid_clusters(conn, as_of)
    if not cl:
        return None
    for x in cl:
        if any(str(p["code"]) == c for p in pool_of(conn, x["cluster_code"], as_of)):
            return x["cluster_key"]
    hk = home_line_key
    if hk is None:
        from src.fetch.home_line import homes_asof

        h = homes_asof(conn, [c], _aware(as_of)).get(c)
        hk = getattr(h, "cluster_key", None) if h is not None else None
    if not hk:
        return None
    return next((x["cluster_key"] for x in cl if hk in x["member_lines"]), None)


# ═════════════════════ 认定写口 ═════════════════════

_SQL_PROPOSAL = """
SELECT trade_date, proposal_code, name, member_lines, n_codes, cooccur, overlap, corr20, pairs, thresholds
  FROM theme_cluster_proposal_daily WHERE proposal_code = %s ORDER BY trade_date DESC LIMIT 1
"""
_SQL_ANY_CLUSTER = "SELECT * FROM theme_cluster WHERE cluster_code = %s"
_SQL_NEXT_CODE = "SELECT count(*) AS n FROM theme_cluster WHERE cluster_code LIKE %s"
_SQL_LOG = """
INSERT INTO theme_cluster_ruling_log (service_date, task_id, op, cluster_code, payload, evidence, result)
VALUES (%s, %s, %s, %s, %s, %s, %s)
"""
_SQL_CHECK_DAY = "SELECT max(trade_date) AS d FROM line_tick_5min WHERE trade_date <= %s"
_SQL_STOCK_NAMES = "SELECT code, name FROM stocks WHERE code = ANY(%s)"


def _check_day(conn: Any, now: datetime) -> date:
    r = _one(conn, _SQL_CHECK_DAY, (_aware(now).astimezone(_CN).date(),))
    return (r or {}).get("d") or _aware(now).astimezone(_CN).date()


def _new_code(conn: Any, service_date: date) -> str:
    pre = f"{CLUSTER_CODE_PREFIX}{service_date:%Y%m%d}-"
    n = int((_one(conn, _SQL_NEXT_CODE, (pre + "%",)) or {}).get("n") or 0)
    return f"{pre}{n + 1}"


def _evidence(
    conn: Any,
    *,
    key: str,
    lines: Sequence[str],
    ev: Any,
    now: datetime,
    extra_codes: Sequence[str] = (),
) -> list[dict[str, Any]]:
    from src.db import line_state_ruling as lsr

    d = _check_day(conn, now)
    members: set[str] = set(extra_codes)
    for lk in lines:
        m, _l = lsr.object_members(conn, lk, d, now)
        members |= m
    m2, _l2 = lsr.object_members(conn, key, d, now)
    members |= m2
    return lsr.check_object_evidence(
        conn,
        object_key=key,
        evidence=list(ev or []),
        trade_date=d,
        now=now,
        member_codes=members or None,
        allow_lines=lines,
    )


def _line_keys(xs: Any) -> list[str]:
    out = [str(x).strip() for x in (xs or []) if str(x or "").strip()]
    bad = [x for x in out if not x.startswith("reason:")]
    if bad:
        raise ValueError(f"member_lines 只收原因词线 reason:<词>(收到 {bad[0]!r})")
    return sorted(dict.fromkeys(out))


def _op_merge(
    conn: Any, it: Mapping[str, Any], *, task_id: str, sd: date, now: datetime
) -> dict[str, Any]:
    lines = _line_keys(it.get("member_lines"))
    code_in = str(it.get("cluster_code") or "").strip()
    prop: dict[str, Any] = {}
    existing: dict[str, Any] | None = None
    if code_in.startswith(PROPOSAL_CODE_PREFIX):
        prop = _one(conn, _SQL_PROPOSAL, (code_in,)) or {}
        if not prop:
            raise ValueError(f"提议 {code_in} 不存在(抄证据包簇提议页的提议码)")
        lines = lines or [str(x) for x in prop.get("member_lines") or []]
    elif code_in:
        existing = _one(conn, _SQL_ANY_CLUSTER, (code_of_key(code_in),))
        if existing is None:
            raise ValueError(f"簇 {code_in} 不存在 —— 新簇写提议码 P… 或不写 cluster_code")
        lines = lines or [str(x) for x in existing.get("member_lines") or []]
    if len(lines) < 1:
        raise ValueError(
            "merge 要 ≥1 条原因词线(member_lines · 一条线也可认成簇 = 认下这件事并给它核心池)"
        )
    own = code_of_key(code_in) if existing else None
    taken = {
        lk: c["cluster_code"]
        for c in valid_clusters(conn, now)
        for lk in c["member_lines"]
        if c["cluster_code"] != own
    }
    clash = sorted(lk for lk in lines if lk in taken)
    if clash:
        raise ValueError(
            f"线 {' / '.join(clash)} 已在有效簇 {taken[clash[0]]} 里(一条线只进一个簇)⇒ 先 split 拆出来再并"
        )
    code = own or _new_code(conn, sd)
    key = cluster_key(code)
    rows = _evidence(conn, key=key, lines=lines, ev=it.get("evidence"), now=now)
    name = str(it.get("name") or (existing or {}).get("name") or prop.get("name") or code).strip()
    vu = valid_until_of(conn, sd)
    snap = (
        {k: (str(v) if isinstance(v, date) else v) for k, v in prop.items()}
        if prop
        else dict((existing or {}).get("proposal_snapshot") or {})
    )
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO theme_cluster (cluster_code, name, member_lines, ruled_by, first_ruled_on, ruled_on, valid_until,
                                       proposal_code, proposal_snapshot, evidence, created_at, updated_at)
            VALUES (%(c)s, %(n)s, %(l)s, %(by)s, %(sd)s, %(sd)s, %(vu)s, %(pc)s, %(ps)s, %(ev)s, %(t)s, %(t)s)
            ON CONFLICT (cluster_code) DO UPDATE SET name = EXCLUDED.name, member_lines = EXCLUDED.member_lines,
              ruled_by = EXCLUDED.ruled_by, ruled_on = EXCLUDED.ruled_on, valid_until = EXCLUDED.valid_until,
              evidence = EXCLUDED.evidence, invalidated_at = NULL, invalid_reason = NULL, updated_at = EXCLUDED.updated_at
            """,
            {
                "c": code,
                "n": name,
                "l": lines,
                "by": task_id,
                "sd": sd,
                "vu": vu,
                "pc": code_in
                if code_in.startswith(PROPOSAL_CODE_PREFIX)
                else (existing or {}).get("proposal_code"),
                "ps": Json(snap),
                "ev": Json(rows),
                "t": _aware(now),
            },
        )
    pool = refresh_machine_pool(conn, code, _check_day(conn, now), as_of=now)
    return {
        "op": "merge",
        "cluster_code": code,
        "cluster_key": key,
        "name": name,
        "member_lines": lines,
        "valid_until": str(vu),
        "pool": [
            {"code": p["code"], "role": p["role"], "source": p["source"]}
            for p in pool_of(conn, code, now)
        ],
        "machine_pool_added": len(pool),
        "evidence": rows,
    }


def _need_cluster(conn: Any, it: Mapping[str, Any], now: datetime) -> dict[str, Any]:
    code = code_of_key(str(it.get("cluster_code") or ""))
    if not code:
        raise ValueError("要写 cluster_code")
    c = _cluster_row(conn, code, now)
    if c is None:
        raise ValueError(f"簇 {code} 此刻不是有效簇(没认过 / 已过期 / 已失效)⇒ 先 merge 认下")
    return c


def _op_split(
    conn: Any, it: Mapping[str, Any], *, task_id: str, sd: date, now: datetime
) -> dict[str, Any]:
    c = _need_cluster(conn, it, now)
    out_lines = _line_keys(it.get("member_lines"))
    if not out_lines or any(lk not in c["member_lines"] for lk in out_lines):
        raise ValueError(
            f"split 的 member_lines 要是 {c['cluster_code']} 现有的成员线({' / '.join(c['member_lines'])})"
        )
    rows = _evidence(
        conn, key=c["cluster_key"], lines=c["member_lines"], ev=it.get("evidence"), now=now
    )
    keep = [lk for lk in c["member_lines"] if lk not in out_lines]
    with conn.cursor() as cur:
        if len(keep) >= 2:
            cur.execute(
                "UPDATE theme_cluster SET member_lines = %s, updated_at = %s WHERE cluster_code = %s",
                (keep, _aware(now), c["cluster_code"]),
            )
        else:
            cur.execute(
                "UPDATE theme_cluster SET invalidated_at = %s, invalid_reason = 'split_empty', updated_at = %s "
                "WHERE cluster_code = %s",
                (_aware(now), _aware(now), c["cluster_code"]),
            )
    res: dict[str, Any] = {
        "op": "split",
        "cluster_code": c["cluster_code"],
        "cluster_key": c["cluster_key"],
        "member_lines": keep if len(keep) >= 2 else [],
        "split_out": out_lines,
        "evidence": rows,
    }
    if it.get("name") and len(out_lines) >= 2:
        sub = _op_merge(
            conn,
            {"member_lines": out_lines, "name": it.get("name"), "evidence": it.get("evidence")},
            task_id=task_id,
            sd=sd,
            now=now,
        )
        res["new_cluster"] = {
            k: sub[k]
            for k in ("cluster_code", "cluster_key", "name", "member_lines", "valid_until")
        }
    return res


def _op_rename(conn: Any, it: Mapping[str, Any], *, now: datetime, **_: Any) -> dict[str, Any]:
    c = _need_cluster(conn, it, now)
    name = str(it.get("name") or "").strip()
    if len(name) < 2:
        raise ValueError("rename 要写新名字(≥2 字)")
    rows = _evidence(
        conn, key=c["cluster_key"], lines=c["member_lines"], ev=it.get("evidence"), now=now
    )
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE theme_cluster SET name = %s, updated_at = %s WHERE cluster_code = %s",
            (name, _aware(now), c["cluster_code"]),
        )
    return {
        "op": "rename",
        "cluster_code": c["cluster_code"],
        "cluster_key": c["cluster_key"],
        "name": name,
        "evidence": rows,
    }


def _op_reject(conn: Any, it: Mapping[str, Any], *, now: datetime, **_: Any) -> dict[str, Any]:
    code = str(it.get("cluster_code") or "").strip()
    if code.startswith(PROPOSAL_CODE_PREFIX):
        prop = _one(conn, _SQL_PROPOSAL, (code,))
        if not prop:
            raise ValueError(f"提议 {code} 不存在")
        lines = [str(x) for x in prop.get("member_lines") or []]
        rows = _evidence(conn, key=cluster_key(code), lines=lines, ev=it.get("evidence"), now=now)
        return {
            "op": "reject",
            "cluster_code": code,
            "proposal": True,
            "member_lines": lines,
            "evidence": rows,
        }
    c = _need_cluster(conn, it, now)
    rows = _evidence(
        conn, key=c["cluster_key"], lines=c["member_lines"], ev=it.get("evidence"), now=now
    )
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE theme_cluster SET invalidated_at = %s, invalid_reason = 'rejected', updated_at = %s WHERE cluster_code = %s",
            (_aware(now), _aware(now), c["cluster_code"]),
        )
    return {
        "op": "reject",
        "cluster_code": c["cluster_code"],
        "cluster_key": c["cluster_key"],
        "evidence": rows,
    }


def _codes_of(it: Mapping[str, Any]) -> list[str]:
    cs = [
        str(x).strip().zfill(6) if str(x).strip().isdigit() else str(x).strip()
        for x in (it.get("codes") or [])
    ]
    bad = [c for c in cs if not (len(c) == 6 and c.isdigit())]
    if not cs or bad:
        raise ValueError(f"codes 要 6 位代码列表(收到 {it.get('codes')!r})")
    return sorted(dict.fromkeys(cs))


def _op_pool(
    conn: Any, it: Mapping[str, Any], *, task_id: str, sd: date, now: datetime, add: bool
) -> dict[str, Any]:
    c = _need_cluster(conn, it, now)
    codes = _codes_of(it)
    known = {str(r["code"]): r.get("name") for r in _all(conn, _SQL_STOCK_NAMES, (codes,))}
    unknown = [x for x in codes if x not in known]
    if unknown:
        raise ValueError(f"{' / '.join(unknown)} 不在股票表里(名字真核不了)")
    role = str(it.get("role") or "").strip()
    if add and role not in POOL_ROLES:
        hint = (
            "(弹性是读数 elastic_tags · 补涨是入场类别 ⑪ · 都不是角色 · 按它在簇里的位置写)"
            if role in MACHINE_POOL_TAGS
            else ""
        )
        raise ValueError(f"pool_add 的 role ∈ {list(POOL_ROLES)}(收到 {role!r}){hint}")
    rows = _evidence(
        conn,
        key=c["cluster_key"],
        lines=c["member_lines"],
        ev=it.get("evidence"),
        now=now,
        extra_codes=codes,
    )
    t = _aware(now)
    with conn.cursor() as cur:
        for code in codes:
            if add:
                cur.execute(
                    """
                    INSERT INTO theme_cluster_pool (cluster_code, code, role, source, trade_date, basis, evidence, updated_at)
                    VALUES (%s, %s, %s, 'model', %s, %s, %s, %s)
                    ON CONFLICT (cluster_code, code) DO UPDATE SET role = EXCLUDED.role, source = 'model',
                      trade_date = EXCLUDED.trade_date, basis = EXCLUDED.basis, evidence = EXCLUDED.evidence,
                      removed = false, removed_by = NULL, removed_at = NULL, updated_at = EXCLUDED.updated_at
                    """,
                    (
                        c["cluster_code"],
                        code,
                        role,
                        sd,
                        Json({"why": str(it.get("why") or ""), "by": task_id}),
                        Json(rows),
                        t,
                    ),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO theme_cluster_pool (cluster_code, code, role, source, trade_date, basis, evidence,
                                                    removed, removed_by, removed_at, updated_at)
                    VALUES (%s, %s, 'catch_up', 'model', %s, %s, %s, true, %s, %s, %s)
                    ON CONFLICT (cluster_code, code) DO UPDATE SET removed = true, removed_by = EXCLUDED.removed_by,
                      removed_at = EXCLUDED.removed_at, evidence = EXCLUDED.evidence, updated_at = EXCLUDED.updated_at
                    """,
                    (
                        c["cluster_code"],
                        code,
                        sd,
                        Json({"why": str(it.get("why") or "")}),
                        Json(rows),
                        task_id,
                        t,
                        t,
                    ),
                )
    return {
        "op": "pool_add" if add else "pool_remove",
        "cluster_code": c["cluster_code"],
        "cluster_key": c["cluster_key"],
        "codes": [{"code": x, "name": known[x]} for x in codes],
        "role": role or None,
        "pool": [
            {"code": p["code"], "role": p["role"], "source": p["source"]}
            for p in pool_of(conn, c["cluster_code"], now)
        ],
        "evidence": rows,
    }


# rule:cluster.theme_cluster
def record_cluster_ruling(
    conn: Any,
    *,
    task_id: str,
    service_date: date,
    rulings: Sequence[Mapping[str, Any]],
    now: datetime,
) -> dict[str, Any]:
    from src.db.line_state_ruling import RulingError

    if task_id not in SOURCE_TASKS:
        raise ValueError(f"task_id 必须 ∈ {SOURCE_TASKS}")
    ok: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    t = _aware(now)
    for i, it in enumerate(rulings):
        it = it if isinstance(it, Mapping) else {}
        op = str(it.get("op") or "")
        try:
            with conn.transaction():
                if op not in CLUSTER_OPS:
                    raise ValueError(f"op ∈ {list(CLUSTER_OPS)}(收到 {op!r})")
                if len(str(it.get("why") or "").strip()) < MIN_WHY_CHARS:
                    raise ValueError(f"why 写一句为什么(≥{MIN_WHY_CHARS} 字)")
                kw: dict[str, Any] = {"task_id": task_id, "sd": service_date, "now": t}
                if op == "merge":
                    res = _op_merge(conn, it, **kw)
                elif op == "split":
                    res = _op_split(conn, it, **kw)
                elif op == "rename":
                    res = _op_rename(conn, it, **kw)
                elif op == "reject":
                    res = _op_reject(conn, it, **kw)
                else:
                    res = _op_pool(conn, it, add=op == "pool_add", **kw)
                with conn.cursor() as cur:
                    cur.execute(
                        _SQL_LOG,
                        (
                            service_date,
                            task_id,
                            op,
                            res.get("cluster_code"),
                            Json({k: v for k, v in it.items() if k != "evidence"}),
                            Json(res.get("evidence") or []),
                            Json({k: v for k, v in res.items() if k != "evidence"}, dumps=_dumps),
                        ),
                    )
                ok.append(res)
        except (ValueError, RulingError) as e:
            truth = [r for r in getattr(e, "rows", []) or [] if not r.get("ok")]
            rejected.append({"i": i, "op": op, "why": str(e), "truth": truth or None})
    return {
        "service_date": service_date.isoformat(),
        "task_id": task_id,
        "ok": ok,
        "rejected": rejected,
    }


def _dumps(x: Any) -> str:
    import json

    return json.dumps(x, ensure_ascii=False, default=str)


# ═════════════════════ 机器初归核心池 ═════════════════════

_SQL_LIMIT_DAY = """
SELECT code, stock_name, limit_status, limit_times, first_time FROM limit_list_daily
 WHERE trade_date = %s AND limit_status = 'U' AND code = ANY(%s)
"""
_SQL_BOARDS_OF = """
SELECT m.concept_code, count(*) AS n FROM ths_concept_member m
 WHERE m.code = ANY(%s) AND left(m.concept_code, 3) IN ('881', '885', '886')
 GROUP BY m.concept_code ORDER BY count(*) DESC, m.concept_code LIMIT 1
"""
_SQL_BOARD_CODES = "SELECT code FROM ths_concept_member WHERE concept_code = %s"
_SQL_CLOSES = """
SELECT code, trade_date, close FROM daily_quotes
 WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d0)s ORDER BY code, trade_date
"""
_SQL_MV = "SELECT code, circ_mv FROM daily_basic_daily WHERE trade_date = (SELECT max(trade_date) FROM daily_basic_daily WHERE trade_date <= %s) AND code = ANY(%s)"


def _members_of_lines(conn: Any, lines: Sequence[str], as_of: datetime) -> set[str]:
    from src.fetch.home_line import homes_asof

    d = _aware(as_of).astimezone(_CN).date()
    got = _all(
        conn,
        "SELECT DISTINCT code FROM line_member_tick WHERE trade_date = %s AND line_key = ANY(%s) AND tick_ts <= %s",
        (d, list(lines), _aware(as_of)),
    )
    codes = {str(r["code"]) for r in got}
    if not codes:  # 夜里:按归属认(近 10 日涨停 / 炸板面里归这几条线的票)
        rows = _all(
            conn,
            "SELECT DISTINCT code FROM limit_list_daily WHERE trade_date > %s - 15 AND trade_date <= %s",
            (d, d),
        )
        homes = homes_asof(conn, [str(r["code"]) for r in rows], _aware(as_of))
        codes = {c for c, h in homes.items() if getattr(h, "cluster_key", None) in set(lines)}
    return codes


def _rets(closes: Sequence[float]) -> list[float]:
    return [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes)) if closes[i - 1]]


def corr(a: Sequence[float], b: Sequence[float]) -> float | None:
    """两串等长收益的相关(纯函数 · 少于 5 个配对 / 方差为 0 ⇒ None)."""
    n = min(len(a), len(b))
    if n < 5:
        return None
    xa, xb = list(a[-n:]), list(b[-n:])
    ma, mb = sum(xa) / n, sum(xb) / n
    va = sum((x - ma) ** 2 for x in xa)
    vb = sum((x - mb) ** 2 for x in xb)
    if va <= 0 or vb <= 0:
        return None
    return sum((x - ma) * (y - mb) for x, y in zip(xa, xb, strict=False)) / (va * vb) ** 0.5


def machine_pool(
    *,
    sealed: Sequence[Mapping[str, Any]],
    board_movers: Sequence[tuple[str, float]],
    corr_with_leader: Mapping[str, float],
    small: set[str],
    exclude: set[str],
) -> list[dict[str, Any]]:
    """机器初归(纯函数)⇒ [{code, role, basis}]:涨停原因成员(龙头 = 板数最高 → 首封最早 · 其余前排)∪ 所属板块当天涨幅靠前
    (20 厘米 / 小市值 ⇒ 弹性 · 否则中军)∪ 与龙头近 20 日同涨跌最紧(补涨候选)· `exclude` = 模型增过 / 删掉的(不碰)."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set(exclude)
    ups = sorted(
        sealed,
        key=lambda u: (
            -int(u.get("limit_times") or 1),
            str(u.get("first_time") or "99"),
            str(u["code"]),
        ),
    )
    leader = str(ups[0]["code"]) if ups else None
    for i, u in enumerate(ups):
        c = str(u["code"])
        if c in seen:
            continue
        seen.add(c)
        out.append(
            {
                "code": c,
                "role": "leader" if i == 0 else "front",
                "basis": {"why": "reason_member", "boards": int(u.get("limit_times") or 1)},
            }
        )
    n = 0
    for c, pct in board_movers:
        if c in seen or n >= POOL_BOARD_TOP_N:
            continue
        seen.add(c)
        n += 1
        out.append(
            {
                "code": c,
                "role": "elastic" if c in small else "core",
                "basis": {"why": "board_top", "pct": round(pct, 4)},
            }
        )
    vals = sorted(v for v in corr_with_leader.values() if v is not None)
    p75 = vals[int(0.75 * (len(vals) - 1))] if vals else None
    floor = max(POOL_CORR_FLOOR, p75) if p75 is not None else POOL_CORR_FLOOR
    n = 0
    for c, v in sorted(corr_with_leader.items(), key=lambda x: (-x[1], x[0])):
        if c in seen or c == leader or n >= POOL_CORR_N or v < floor:
            continue
        seen.add(c)
        n += 1
        out.append(
            {
                "code": c,
                "role": "catch_up",
                "basis": {"why": "corr_leader", "corr20": round(v, 4), "floor": round(floor, 4)},
            }
        )
    return out


# rule:cluster.core_pool
# rule:lookback.append_only
def refresh_machine_pool(
    conn: Any, cluster_code: str, trade_date: date, *, as_of: datetime
) -> list[dict[str, Any]]:
    c = _cluster_row(conn, cluster_code, as_of)
    if c is None:
        return []
    t = _aware(as_of)
    members = _members_of_lines(conn, c["member_lines"], t)
    sealed = _all(conn, _SQL_LIMIT_DAY, (trade_date, sorted(members))) if members else []
    if not sealed and members:  # 盘中:当天日表还没有 ⇒ 读涨停池快照
        from src.fetch.line_facts import _limit_snapshot

        snap = _limit_snapshot(conn, t.date(), t) or {}
        sealed = [
            {"code": k, "limit_times": v.get("boards"), "first_time": v.get("first_time")}
            for k, v in (snap.get("codes") or {}).items()
            if k in members and (v or {}).get("st") == "U"
        ]
    board = _one(conn, _SQL_BOARDS_OF, (sorted(members),)) if members else None
    bcodes = (
        {str(r["code"]) for r in _all(conn, _SQL_BOARD_CODES, (board["concept_code"],))}
        if board
        else set()
    )
    pool_rows = pool_of(conn, c["cluster_code"], t, include_removed=True)
    exclude = {str(p["code"]) for p in pool_rows if p["source"] == "model" or p.get("removed")}
    # 当天涨幅:盘中读逐票快照 · 夜里读日线
    from src.db.market_snapshot import snapshot_asof

    snapq = (
        snapshot_asof(conn, t.date(), t, tick_kind="regular").get("rows") or {}
        if t.date() == trade_date
        else {}
    )
    d0 = trade_date - timedelta(days=45)
    closes: dict[str, list[tuple[date, float]]] = {}
    for r in _all(
        conn, _SQL_CLOSES, {"codes": sorted(bcodes | members), "d": trade_date, "d0": d0}
    ):
        if r.get("close") is not None:
            closes.setdefault(str(r["code"]), []).append((r["trade_date"], float(r["close"])))
    movers: list[tuple[str, float]] = []
    for code in bcodes - members:
        q = snapq.get(code)
        if q and q.get("pct_change") is not None:
            movers.append((code, float(q["pct_change"])))
        elif len(closes.get(code, [])) >= 2 and closes[code][-1][0] == trade_date:
            a, b = closes[code][-2][1], closes[code][-1][1]
            if a:
                movers.append((code, (b / a - 1.0) * 100.0))
    movers.sort(key=lambda x: (-x[1], x[0]))
    ups = sorted(
        sealed, key=lambda u: (-int(u.get("limit_times") or 1), str(u.get("first_time") or "99"))
    )
    leader = str(ups[0]["code"]) if ups else None
    cw: dict[str, float] = {}
    if leader and leader in closes:
        lr = _rets([x for _d, x in closes[leader][-(POOL_CORR_TD + 1) :]])
        for code in bcodes - {leader}:
            if code in closes:
                v = corr(_rets([x for _d, x in closes[code][-(POOL_CORR_TD + 1) :]]), lr)
                if v is not None:
                    cw[code] = v
    mv: dict[str, Any] = {}
    if bcodes:
        try:
            with conn.transaction():
                mv = {
                    str(r["code"]): r.get("circ_mv")
                    for r in _all(conn, _SQL_MV, (trade_date, sorted(bcodes)))
                }
        except Exception as e:  # noqa: BLE001 · 市值读不到 ⇒ 只按 20 厘米板认弹性
            from src.core.logging import get_logger  # 台账 M102 · 路 E:弹性认法退化要留一笔

            logger = get_logger("db")
            logger.warning(
                f"theme_cluster · 流通市值读不到 ⇒ 只按 20 厘米板认弹性 · {type(e).__name__}: {e!s:.80}"
            )
            mv = {}
    small = {
        code
        for code in bcodes
        if code.startswith(("300", "301", "688", "689"))
        or (mv.get(code) is not None and float(mv[code]) / 1e4 < ELASTIC_MV_YI)
    }
    picks = machine_pool(
        sealed=sealed, board_movers=movers, corr_with_leader=cw, small=small, exclude=exclude
    )
    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM theme_cluster_pool WHERE cluster_code = %s AND source = 'machine' AND NOT removed",
            (c["cluster_code"],),
        )
        for p in picks:
            cur.execute(
                """
                INSERT INTO theme_cluster_pool (cluster_code, code, role, source, trade_date, basis, updated_at)
                VALUES (%s, %s, %s, 'machine', %s, %s, %s)
                ON CONFLICT (cluster_code, code) DO NOTHING
                """,
                (
                    c["cluster_code"],
                    p["code"],
                    p["role"],
                    trade_date,
                    Json({**p["basis"], "board": (board or {}).get("concept_code")}),
                    t,
                ),
            )
    # 🔴 全盘复盘 12-03 C-3(M078):现行池照旧「机器行先删后插」(读方不动),这一版机器池整批**追加**进版本库 ——
    #    「那天簇的核心池是谁」读 `machine_pool_asof`(取当日那一版 · 内容没变不追加)
    from src.db.ledger_versions import append_versions

    append_versions(
        conn,
        POOL_VERSION_LEDGER,
        trade_date,
        [
            (
                c["cluster_code"],
                [
                    {
                        "code": p["code"],
                        "role": p["role"],
                        "basis": {**p["basis"], "board": (board or {}).get("concept_code")},
                    }
                    for p in picks
                ],
            )
        ],
        source="refresh_machine_pool",
    )
    return picks


#: 簇核心池机器行的版本库 ledger 名(C-3)
POOL_VERSION_LEDGER = "theme_cluster_pool"


def machine_pool_asof(
    conn: Any, cluster_key_or_code: str, d: date, *, as_of: datetime | None = None
) -> dict[str, Any] | None:
    """某簇某个数据日的机器池(C-3 · 版本库 · 当日最后一版;`as_of` 给了 ⇒ 截到那一刻)· 当日没有 ⇒ 最近一个更早数据日那一版并标 `from_date`
    · 都没有 ⇒ None。返 {cluster_code, trade_date, from_date, pool: [{code, role, basis}], computed_at}."""
    from src.db.ledger_versions import rows_asof

    code = code_of_key(cluster_key_or_code)
    got = rows_asof(conn, POOL_VERSION_LEDGER, d, as_of).get(code)
    from_d = d
    if got is None:
        r = _one(
            conn,
            "SELECT max(trade_date) AS d FROM ledger_row_versions WHERE ledger = %s AND row_key = %s "
            "AND trade_date < %s",
            (POOL_VERSION_LEDGER, code, d),
        )
        prev = (r or {}).get("d")
        if prev is None:
            return None
        got = rows_asof(conn, POOL_VERSION_LEDGER, prev, as_of).get(code)
        from_d = prev
        if got is None:
            return None
    return {
        "cluster_code": code,
        "trade_date": d,
        "from_date": from_d,
        "pool": list(got["payload"] or []),
        "computed_at": got["computed_at"],
    }


__all__ = [
    "ELASTIC_MV_YI",
    "POOL_BOARD_TOP_N",
    "POOL_CORR_FLOOR",
    "POOL_CORR_N",
    "POOL_CORR_TD",
    "corr",
    "machine_pool",
    "valid_until_of",
    "CLUSTER_CODE_PREFIX",
    "CLUSTER_KEY_PREFIX",
    "CLUSTER_OPS",
    "CLUSTER_VALID_TD",
    "MIN_WHY_CHARS",
    "MACHINE_POOL_TAGS",
    "POOL_ROLES",
    "PROPOSAL_CODE_PREFIX",
    "SOURCE_TASKS",
    "cluster_key",
    "cluster_of_code",
    "cluster_of_line",
    "clusters_by_line",
    "code_of_key",
    "lines_of_cluster",
    "pool_of",
    "record_cluster_ruling",
    "refresh_machine_pool",
    "valid_clusters",
]
