"""接线契约层数据面(治本件 · 用户 2026-08-29 拍板 · 迁移 0173)

## 一条 wire 是什么

一条 wire = **一个被声明过的连接**,四类:

| kind | 生产方 | 消费方 | 本轮真实例子 |
|---|---|---|---|
| `table` | 写 PG 表的 job/MCP | 读它的 job/MCP/证据包/spec | `dossier_queue` 每天入队 80 / 零出队 |
| `field` | 写某列的地方 | 读某列的地方 | 现行实例见 `wiring_registry` 表 `kind='field'` 的行 |
| `rule` | 写规则的 spec 段 | 执行或校验它的代码/检查器 | `#112`「不得两轨同时下注」只有卡面文字无机器闸 |
| `promise` | DEC 里承诺的接线步 | 兑现它的载体 | DEC-119 §100 ①②(承诺 82 天,从未兑现) |

## 🔴 `counterproof_sql` —— 本模块存在的全部理由

本项目已经**两次**栽在同一个形状上,而且两次都写进了教训:

> 「**判据写窄比没有判据更坏**」——给点火席写的第一版 verify 测的是上游表有没有数
> (一直有 466 行),于是**当场把一个仍在发作的问题报成「疑似已修」**。
> 「**一个永远绿的守卫,和没有守卫在 CI 上长得一模一样,而前者更坏**」——ISSUE-0818A
> 的守卫用动态推导闸键,而验证器在第一条错就返回 ⇒ 推出来是空集,测试全靠硬写的一行在过。

⇒ **每条 wire 转 `active` 之前必须先证明它的探针会返假。**
做法:`counterproof_sql` 是**同形状**的一条 SQL,通常是把 `liveness_sql` 的时间窗
挪到该载体上线**之前**的日期。它**必须返回「至少一端为假」**;
两端都返真 ⇒ 该探针没有分辨率 ⇒ **代码层 raise,拒绝落库**(不是写一行 warning)。

DB 层还有一道 CHECK 兜底(`ck_wiring_active_needs_counterproof`),
两道都在,是因为「约定不是契约」正是本模块要治的病。

## 探针 SQL 契约

`liveness_sql` 与 `counterproof_sql` 都必须返回**恰好一行三列**:

    SELECT <bool> AS producer_alive, <bool> AS consumer_alive, <jsonb> AS detail

**推荐写成窗口式**(用 `%(win_start)s` / `%(win_end)s` 两个占位符)——
这样窗口由 `cadence_days` 统一算(不再是每条探针各写各的字面量),
**反证 SQL 也由代码自动派生**(同一条 SQL + 系统建库前的固定窗)⇒ 无从写错。
非窗口式探针(`rule` / `promise` 类常见)必须自带 `counterproof_sql`,由 DB CHECK 强制。

状态由 job 机械得出,**不由人写**:

| producer_alive | consumer_alive | status |
|---|---|---|
| false | false | `never_wired` |
| false | true  | `dead_producer` |
| true  | false | `dead_consumer` |
| true  | true  | `active` |

## 🔴 写探针的三条实证纪律(**都是本模块第一次真跑时当场栽出来的,不是先验**)

1. **窗口开太宽会把死线看成活线** —— 给 `dossier_queue` 写的第一版 liveness 用了
   **7 天**窗口,返 `consumer_alive=true`(`done_7d=34`);而真相是**最后一次出队
   停在 2026-08-26 03:26**,那 34 条全部落在 v6 切换(08-27)**之前**的 v5 时代。
   ⇒ **窗口必须窄到能反映「现在还在不在动」,绝不许跨越架构换代日**。
   这是「判据写窄比没有判据更坏」的**镜像形态**:判据写宽会把死线报成活线。
2. 🔴 **探针要测「生产的东西有没有被消费」,不是「两个独立计数各自非零」** ——
   这是上一条的根因,也是三条里最重要的。把 `dossier_queue` 的窗口从 7 天收到 3 天后
   **仍然报 active**,因为边界(`CURRENT_DATE - 3` = 08-26)**正好压在最后一次出队上**。
   独立计数的形状是「最近有人入队 ∧ 最近有人出队」,它在架构换代边界上**必然说谎**:
   旧纪元的消费和新纪元的生产会被算成一条活线。
   ⇒ **正确写法是把两端关联起来**:「**近 N 天入队的行里,有没有被消费掉的**」。
   这样无论窗口怎么选都不会把两个纪元缝在一起。
   写 `field` / `promise` 类探针时同理:问「**这一批新写的值有没有被读到**」,
   不要问「有没有人写过 ∧ 有没有人读过」。
3. **反向自测要真的构造「断」,不是随便换个日期** —— 第一版 counterproof 把
   `created_at >= CURRENT_DATE - 7` 换成 `>= DATE '2020-01-01'`,结果**把全表都算了进去**
   ⇒ 两端返真、当场被 `verify_counterproof` 拒绝。**正确构造是有界的历史窗**
   (`BETWEEN 载体上线前的两个日期`),不是把下界往前挪。
   ⚠️ 这条是本机制**第一次真用**时抓到的第一个 bug,而且抓的是**我自己写的探针** ——
   它证明这道闸不是装饰。

## 安全边界

探针 SQL 一律在只读 savepoint 下跑 —— 登记表里的 SQL 是我们自己写的,
但**「我们自己写的」不是安全论证**(与本模块要治的病同源:约定不是契约)。
写坏一条探针最坏只应该报错,不应该改数据。
"""

from __future__ import annotations

from datetime import date as _date
from datetime import timedelta as _timedelta
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from src.core.logging import get_logger

logger = get_logger("db")

#: 探针 SQL 必须返回的三列(顺序无关 · 缺一列即违约)
PROBE_COLUMNS: tuple[str, ...] = ("producer_alive", "consumer_alive", "detail")

#: 合法 kind(镜像 0173 CHECK)
WIRE_KINDS: tuple[str, ...] = ("table", "field", "rule", "promise")

#: 合法 status(镜像 0173 CHECK)
WIRE_STATUSES: tuple[str, ...] = (
    "active",
    "never_wired",
    "dead_producer",
    "dead_consumer",
    "retired",
    "grandfathered",
)

#: 🔴 CI 硬闸判红的状态 —— 有效 waiver 之外一条都不许有
BAD_STATUSES: frozenset[str] = frozenset({"never_wired", "dead_producer", "dead_consumer"})

#: 窗口式探针的两个占位符 —— 含它们的探针可自动派生反证
WINDOW_TOKEN = "%(win_start)s"

#: 活性窗宽度 = cadence_days × 本系数。**×2 = 留一个节律的缓冲**,不是拍的:
#: 一条日更线昨天没动可能是节假日,**连着两个节律没动才叫断**。
WINDOW_SLACK: int = 2

#: 反证窗 = 系统建库之前的一周(固定)· 任何真实载体在这个窗里都必然两端为假
#: ⚠️ 不许改成开区间或把下界往前挪 —— 那正是 0174 记的第 2 次栽法(把全表算了进去)
PRE_EXISTENCE_WINDOW: tuple[_date, _date] = (_date(2015, 1, 1), _date(2015, 1, 8))


class WiringContractError(RuntimeError):
    """探针违约 / 反向自测未通过 —— 一律 raise,不降级不静默。

    🔴 刻意用 raise 而不是 log.warning:本模块要治的病里,`#266`
    「检出了**只写日志没人看**」就是一个 warning 攒出来的。
    """


def classify(producer_alive: bool, consumer_alive: bool) -> str:
    """两端存活 → status(机械映射 · 人不参与)."""
    if producer_alive and consumer_alive:
        return "active"
    if producer_alive:
        return "dead_consumer"
    if consumer_alive:
        return "dead_producer"
    return "never_wired"


class _ProbeDone(Exception):  # noqa: N818 · 内部哨兵,不是错误
    """内部哨兵:用它强制回滚 savepoint,从而撤销 `SET LOCAL transaction_read_only`.

    🔴 为什么必须这么写:`SET LOCAL transaction_read_only = on` **设得上、设不回** ——
    PG 明令 "transaction read-write mode must be set before any query"。
    而 `SET LOCAL` 的效果在**子事务回滚时会被撤销**(PG SET 文档明写)⇒
    把探针跑在一个 savepoint 里、拿到行之后主动回滚,是唯一既能只读、
    又不把外层事务永久钉成只读的写法。行已在 Python 内存里,回滚零损失。
    """


def _back_n_trading_days(today: _date, n: int) -> _date | None:
    """从 `today` 往前数 `n` 个交易日(不含 today)· 日历读不到返 None(调用方回落自然日)."""
    try:
        from src.calendar import is_trading_day, load_calendar_into_memory

        load_calendar_into_memory()
        d, k, guard = today, 0, 0
        while k < n and guard < n * 4 + 40:
            d -= _timedelta(days=1)
            guard += 1
            if is_trading_day(d):
                k += 1
        return d if k == n else None
    except Exception as e:  # noqa: BLE001 · 日历缺年份等 ⇒ 回落自然日,并留痕
        logger.warning(f"wiring · 交易日历不可用,活性窗回落自然日 · {type(e).__name__}: {e!s:.80}")
        return None


def liveness_window(cadence_days: int, *, today: _date) -> tuple[_date, _date]:
    """活性窗 = [today 往前 cadence_days×WINDOW_SLACK 个**交易日**, today] · 单一真相在此,探针不许自写字面量.

    🔴 2026-09-21 改按交易日数:此前按自然日(cadence 1 ⇒ 2 天),每逢周一早上窗口只盖住周六 / 周日,
    而本系统的生产者(裁决庭 / 两槽)只在交易日产出 ⇒ `dec198.realize_window.court_to_ledger` /
    `dec203.f0.standing_promise_backfill` 每个周末都被判成 `never_wired` / `dead_producer`(09-20 的
    2 条「违规」全是这一型 · 与真断线长得一样)。交易日历读不到时回落自然日(宁可多探不少探)。
    守卫 `tests/integration/test_wiring_registry.py::test_liveness_window_counts_trading_days`。
    """
    n = max(1, cadence_days) * WINDOW_SLACK
    start = _back_n_trading_days(today, n)
    return (start if start is not None else today - _timedelta(days=n), today)


def is_window_probe(sql: str) -> bool:
    """探针是否窗口式(含 `%(win_start)s`)⇒ 反证可自动派生."""
    return WINDOW_TOKEN in sql


def run_probe(
    conn: psycopg.Connection[Any],
    sql: str,
    *,
    wire_id: str,
    window: tuple[_date, _date] | None = None,
) -> dict[str, Any]:
    """跑一条探针 SQL 并强制三列契约 · 只读 savepoint 内执行.

    `window` 给窗口式探针传 `%(win_start)s` / `%(win_end)s`;非窗口式探针传 None。
    返回 {"producer_alive": bool, "consumer_alive": bool, "detail": dict}
    """
    rows: list[Any] = []
    err: Exception | None = None
    params = (
        {"win_start": window[0], "win_end": window[1]}
        if (window is not None and is_window_probe(sql))
        else None
    )
    try:
        with conn.transaction():  # savepoint(嵌套事务)
            with conn.cursor() as cur:
                cur.execute("SET LOCAL transaction_read_only = on")
                try:
                    cur.execute(sql, params)  # noqa: S608 · 登记表内探针 · 只读 + 三列契约双守
                    rows = list(cur.fetchall())
                except psycopg.Error as e:
                    err = e
            raise _ProbeDone  # 强制回滚 savepoint ⇒ 撤销 SET LOCAL
    except _ProbeDone:
        pass
    if err is not None:
        raise WiringContractError(
            f"wire={wire_id} 探针执行失败(探针本身坏了,不是连接坏了)· "
            f"{type(err).__name__}: {err!s:.200}"
        ) from err
    if len(rows) != 1:
        raise WiringContractError(
            f"wire={wire_id} 探针必须返回恰好一行,实返 {len(rows)} 行 —— "
            f"多行/零行的探针无法机械判状态"
        )
    row = dict(rows[0]) if isinstance(rows[0], dict) else None
    if row is None:
        raise WiringContractError(
            f"wire={wire_id} 探针返回非 dict 行 —— 连接必须走 dict_row(铁律 26 对偶)"
        )
    missing = [c for c in PROBE_COLUMNS if c not in row]
    if missing:
        raise WiringContractError(
            f"wire={wire_id} 探针缺列 {missing} · 契约要求 (producer_alive, consumer_alive, detail)"
        )
    return {
        "producer_alive": bool(row["producer_alive"]),
        "consumer_alive": bool(row["consumer_alive"]),
        "detail": dict(row["detail"] or {}) if row["detail"] is not None else {},
    }


def verify_counterproof(
    conn: psycopg.Connection[Any],
    wire_id: str,
    liveness_sql: str,
    counterproof_sql: str | None = None,
) -> dict[str, Any]:
    """反向自测:探针必须在「连接真断」的情形下返假.

    `counterproof_sql=None` 且探针是窗口式 ⇒ **自动派生**:同一条 `liveness_sql`
    换成系统建库前的固定窗跑一遍(见 `PRE_EXISTENCE_WINDOW`)。
    这消掉了「人手写反证写错」这一整类错误 —— 0174 记的第 2 次栽法就是它。

    🔴 **两端都返真 = 该探针没有分辨率 ⇒ raise**。
    这一条就是「永远绿的守卫」的疫苗 —— 本项目已犯两次。
    """
    if counterproof_sql:
        got = run_probe(conn, counterproof_sql, wire_id=f"{wire_id}#counterproof")
    elif is_window_probe(liveness_sql):
        got = run_probe(
            conn,
            liveness_sql,
            wire_id=f"{wire_id}#counterproof(auto)",
            window=PRE_EXISTENCE_WINDOW,
        )
    else:
        raise WiringContractError(
            f"wire={wire_id} 非窗口式探针**必须**自带 counterproof_sql —— "
            f"探针里没有 {WINDOW_TOKEN},反证无从自动派生"
        )
    if got["producer_alive"] and got["consumer_alive"]:
        raise WiringContractError(
            f"wire={wire_id} 反向自测**没通过**:counterproof_sql 两端都返真 ⇒ "
            f"这条探针在连接真断时也会返绿 —— 它和没有探针在 CI 上长得一模一样,"
            f"而前者更坏。请把窗口挪到该载体上线之前,或换一个真的会返假的构造。"
            f" detail={got['detail']}"
        )
    return got


def upsert_wire(
    conn: psycopg.Connection[Any],
    *,
    wire_id: str,
    kind: str,
    producer_ref: str,
    consumer_ref: str,
    liveness_sql: str,
    declared_by: str,
    cadence_days: int = 1,
    counterproof_sql: str | None = None,
    status: str | None = None,
    waiver_until: _date | None = None,
    waiver_reason: str | None = None,
    retired_reason: str | None = None,
    today: _date | None = None,
) -> dict[str, Any]:
    """登记 / 更新一条 wire.

    - `cadence_days` = 这条线多久该动一次 ⇒ 活性窗由 `liveness_window` 统一算,
      **探针里不许再自写窗口字面量**(0174 记的第 1/3 次栽法就是它)
    - `counterproof_sql=None` 且探针窗口式 ⇒ 反证自动派生
    - `status=None`(默认)⇒ **当场跑探针机械定状态**,不接受人写状态
    - `status` 显式传 `grandfathered` / `retired` ⇒ 走存量分期 / 退役路径,
      各自的必填项由 DB CHECK 兜底(到期日+理由 / 退役依据)
    - 结果为 `active` ⇒ **先跑反向自测**,不通过 raise(见 verify_counterproof)
    """
    if kind not in WIRE_KINDS:
        raise WiringContractError(f"wire={wire_id} kind={kind!r} 不在词表 {WIRE_KINDS}")
    if status is not None and status not in WIRE_STATUSES:
        raise WiringContractError(f"wire={wire_id} status={status!r} 不在词表 {WIRE_STATUSES}")

    if cadence_days < 1:
        raise WiringContractError(f"wire={wire_id} cadence_days 必须 ≥1,收到 {cadence_days}")
    if counterproof_sql is None and not is_window_probe(liveness_sql):
        raise WiringContractError(
            f"wire={wire_id} 非窗口式探针必须自带 counterproof_sql(探针里没有 {WINDOW_TOKEN})"
        )
    win = liveness_window(cadence_days, today=today or _date.today())

    detail: dict[str, Any] = {}
    counterproof_ok = False
    counterproof_at_sql = "NULL"

    if status in ("retired",):
        if not retired_reason:
            raise WiringContractError(
                f"wire={wire_id} 退役必须写 retired_reason —— "
                f"「标退役了事」正是用户 2026-08-29 点名要根除的形状"
            )
        detail["retired_reason"] = retired_reason
    else:
        probe = run_probe(conn, liveness_sql, wire_id=wire_id, window=win)
        detail = dict(probe["detail"])
        detail["window"] = [win[0].isoformat(), win[1].isoformat()]
        detail["cadence_days"] = cadence_days
        detail["producer_alive"] = probe["producer_alive"]
        detail["consumer_alive"] = probe["consumer_alive"]
        derived = classify(probe["producer_alive"], probe["consumer_alive"])
        detail["derived_status"] = derived
        if status is None:
            status = derived
        elif status == "grandfathered" and derived == "active":
            # 存量登记时探针已经绿了 ⇒ 不必挂豁免,直接 active(少一条到期日要盯)
            status = "active"
            waiver_until = waiver_reason = None
        if status == "active":
            cp = verify_counterproof(conn, wire_id, liveness_sql, counterproof_sql)
            detail["counterproof_detail"] = cp["detail"]
            counterproof_ok = True
            counterproof_at_sql = "now()"

    with conn.cursor() as cur:
        cur.execute(
            f"""
            INSERT INTO wiring_registry (
                wire_id, kind, producer_ref, consumer_ref,
                liveness_sql, counterproof_sql, counterproof_ok, counterproof_at,
                declared_by, cadence_days, status, status_detail, waiver_until,
                waiver_reason, last_checked_at
            ) VALUES (
                %(wire_id)s, %(kind)s, %(producer_ref)s, %(consumer_ref)s,
                %(liveness_sql)s, %(counterproof_sql)s, %(counterproof_ok)s,
                {counterproof_at_sql},
                %(declared_by)s, %(cadence_days)s, %(status)s, %(detail)s,
                %(waiver_until)s, %(waiver_reason)s, now()
            )
            ON CONFLICT (wire_id) DO UPDATE SET
                kind = EXCLUDED.kind,
                producer_ref = EXCLUDED.producer_ref,
                consumer_ref = EXCLUDED.consumer_ref,
                liveness_sql = EXCLUDED.liveness_sql,
                counterproof_sql = EXCLUDED.counterproof_sql,
                counterproof_ok = EXCLUDED.counterproof_ok,
                counterproof_at = EXCLUDED.counterproof_at,
                declared_by = EXCLUDED.declared_by,
                cadence_days = EXCLUDED.cadence_days,
                status = EXCLUDED.status,
                status_detail = EXCLUDED.status_detail,
                waiver_until = EXCLUDED.waiver_until,
                waiver_reason = EXCLUDED.waiver_reason,
                last_checked_at = now(),
                updated_at = now()
            RETURNING wire_id, status, counterproof_ok, waiver_until
            """,  # noqa: S608 · counterproof_at_sql 是本模块两个字面量之一,非外部输入
            {
                "wire_id": wire_id,
                "kind": kind,
                "producer_ref": producer_ref,
                "consumer_ref": consumer_ref,
                "liveness_sql": liveness_sql,
                "counterproof_sql": counterproof_sql,
                "counterproof_ok": counterproof_ok,
                "declared_by": declared_by,
                "cadence_days": cadence_days,
                "status": status,
                "detail": Jsonb(detail),
                "waiver_until": waiver_until,
                "waiver_reason": waiver_reason,
            },
        )
        out = cur.fetchone()
    return dict(out) if isinstance(out, dict) else {"wire_id": wire_id, "status": status}


def audit_all(conn: psycopg.Connection[Any], *, today: _date | None = None) -> dict[str, Any]:
    """逐条跑 `liveness_sql` 重定状态 · 返回汇总(供每日 job 与卡面读).

    - `retired` 行**跳过**(它已经说清了为什么退,不再探)
    - `grandfathered` 行**照探**:探绿了当场升 `active` 并**清掉豁免**
      (少一条到期日要盯 · 也让「存量清偿」这件事自动收敛)
    - 探针自己坏了 ⇒ 记 `probe_error` 并**照样计入 CI 判红**
      (探针坏 = 这条线的状态不可知,不可知不许当绿)
    """
    today = today or _date.today()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT wire_id, liveness_sql, counterproof_sql, status, cadence_days, "
            "       waiver_until, counterproof_ok "
            "FROM wiring_registry WHERE status <> 'retired' ORDER BY wire_id"
        )
        rows = [dict(r) for r in cur.fetchall()]

    counts: dict[str, int] = {}
    errors: list[str] = []
    for r in rows:
        wid = str(r["wire_id"])
        try:
            win = liveness_window(int(r["cadence_days"] or 1), today=today)
            probe = run_probe(conn, str(r["liveness_sql"]), wire_id=wid, window=win)
            derived = classify(probe["producer_alive"], probe["consumer_alive"])
            detail = dict(probe["detail"])
            detail["window"] = [win[0].isoformat(), win[1].isoformat()]
            detail["producer_alive"] = probe["producer_alive"]
            detail["consumer_alive"] = probe["consumer_alive"]
            detail["derived_status"] = derived
        except WiringContractError as e:
            errors.append(f"{wid}: {e!s:.160}")
            # 探针坏掉 ⇒ 状态不可知 ⇒ 落 never_wired(不可知不许当绿)
            derived, detail = "never_wired", {"probe_error": str(e)[:400]}

        new_status = derived
        new_waiver_until = r["waiver_until"]
        new_waiver_reason: str | None = None
        keep_waiver = False
        if r["status"] == "grandfathered" and derived in BAD_STATUSES:
            # 存量仍未清偿 ⇒ 维持豁免(到期由 CI 闸按日期判,不在这里判)
            new_status, keep_waiver = "grandfathered", True

        # active 需要 counterproof_ok;已验过的沿用,没验过的降回 grandfathered/BAD
        cp_ok = bool(r["counterproof_ok"])
        if new_status == "active" and not cp_ok:
            try:
                verify_counterproof(conn, wid, str(r["liveness_sql"]), r["counterproof_sql"])
                cp_ok = True
            except WiringContractError as e:
                errors.append(f"{wid}(counterproof): {e!s:.160}")
                new_status = "dead_consumer"  # 探针无分辨率 ⇒ 不许当 active
                detail["counterproof_failed"] = str(e)[:400]

        with conn.cursor() as cur:
            cur.execute(
                "UPDATE wiring_registry SET status=%s, status_detail=%s, "
                "counterproof_ok=%s, "
                "waiver_until = CASE WHEN %s THEN waiver_until ELSE NULL END, "
                "waiver_reason = CASE WHEN %s THEN waiver_reason ELSE %s END, "
                "last_checked_at=now(), updated_at=now() WHERE wire_id=%s",
                (
                    new_status,
                    Jsonb(detail),
                    cp_ok,
                    keep_waiver,
                    keep_waiver,
                    new_waiver_reason,
                    wid,
                ),
            )
        counts[new_status] = counts.get(new_status, 0) + 1
        _ = new_waiver_until

    return {"n": len(rows), "counts": counts, "errors": errors}


def read_gate_violations(conn: psycopg.Connection[Any], *, today: _date) -> list[dict[str, Any]]:
    """🔴 CI 硬闸唯一取数口 —— 返回**必须为空**的那批行.

    两类判红:
      ① `status ∈ BAD_STATUSES`(新增断线 · 零容忍)
      ② `status='grandfathered'` 且 `waiver_until < today`(存量到期未清)
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT wire_id, kind, status, declared_by, waiver_until,
                   producer_ref, consumer_ref,
                   status_detail->>'derived_status' AS derived,
                   status_detail->>'probe_error'    AS probe_error
            FROM wiring_registry
            WHERE status = ANY(%(bad)s)
               OR (status = 'grandfathered' AND waiver_until < %(today)s)
            ORDER BY status, wire_id
            """,
            {"bad": list(BAD_STATUSES), "today": today},
        )
        return [dict(r) for r in cur.fetchall()]


def read_summary(conn: psycopg.Connection[Any], *, today: _date) -> dict[str, Any]:
    """卡面读数(ops_digest 一行)· 含最近到期日 —— 让「存量还剩多久」看得见."""
    with conn.cursor() as cur:
        cur.execute("SELECT status, count(*) n FROM wiring_registry GROUP BY 1")
        counts = {str(r["status"]): int(r["n"]) for r in cur.fetchall()}
        cur.execute(
            "SELECT min(waiver_until) d FROM wiring_registry "
            "WHERE status = 'grandfathered' AND waiver_until IS NOT NULL"
        )
        row = cur.fetchone()
        next_due = row["d"] if isinstance(row, dict) else None
    violations = read_gate_violations(conn, today=today)
    return {
        "counts": counts,
        "total": sum(counts.values()),
        "next_waiver_due": next_due,
        "violation_n": len(violations),
        "violations": violations[:8],
    }


__all__ = [
    "BAD_STATUSES",
    "PROBE_COLUMNS",
    "WIRE_KINDS",
    "WIRE_STATUSES",
    "WiringContractError",
    "PRE_EXISTENCE_WINDOW",
    "WINDOW_SLACK",
    "WINDOW_TOKEN",
    "audit_all",
    "classify",
    "is_window_probe",
    "liveness_window",
    "read_gate_violations",
    "read_summary",
    "run_probe",
    "upsert_wire",
    "verify_counterproof",
]
