"""持仓表 PG 访问层(B-3 第 1 批 · L-B2-15+21 修复)

模块定位:Hook_5/20/37/21 真数据源 · `src/hooks/data_loaders.py` 调用入口

设计取舍(防"凭感觉" · 防"提前抽象"):
- 单表 holdings + cost_basis_history JSONB(决策 1c · 红线 2)
- position_size 用比例 0-1.0(NUMERIC(8,6) NOT NULL · capital_agnostic)
- 软删除 closed_at IS NULL = active(list_active 默认过滤)
- 跟 src/mcp_servers/china_market_traders.py 范式一致(_to_str / _to_float / db_session / @transactional)
- record_high 用 GREATEST(high_price, current_price) 单 SQL 完成(防竞态)
- monthly_pnl_pct 加权平均(决策 4 · 主方案附录 F)

并发安全:
- list_active / get / monthly_pnl_pct · 走 db_session READ COMMITTED(默认)
- upsert / record_high / sync_intraday_prices_and_high / close · 走 @transactional READ COMMITTED
- 5min 三 wrapper(5/20/37)共享前置 _sync_holdings_prices_if_stale · 60s 窗口

红线 9 + 哲学层第 8 条:
- 数据缺(无 PG 行 / 无行情)→ 返回空 list / None · 不抛 · 不写时段判断
- 调用方负责 data_quality_tag 标注 · Hook 主体跳过 cost<=0 / current<=0 不误报
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any, cast

import psycopg

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.accounts import MAIN_ACCOUNT, apply_derived_position_size
from src.db.action_semantics import SELL_SIDE_ACTION_SET
from src.db.pool import db_session, transactional

logger = get_logger("db")


# ---------- helpers ----------


#: 持仓来源四值 · **三份镜像之一**(↔ 0216 的两处 DB CHECK ↔ 写口)
#:
#: 🔴 改这里必须同批改 `holding_cycles.origin` / `exit_quality_daily.origin` 两处 CHECK,
#: 守卫 = `tests/integration/test_migration_0215_0216.py` 的**双向集合相等**断言
#: (单向断言有盲区:0076 扩 CHECK 而 Python 镜像漏扩时照样绿,16:15 首跑即 ValueError · 2026-06-12 抓获)。
#:
#: 判据的唯一权威 = 视图 `v_holding_origin`(DEC-215 §1.4 · 0216 docstring 三条现查订正):
#: `system` = 该 entry 的 decision `source='scheduled_task'` **或** 其 `parent_decision_id`
#: 指向的 decision 是 `scheduled_task`(**不是**「parent 非空」—— 那列已被「单日叠加」占用,
#: 按非空判会把自主仓判成系统仓)· `owner` = 非 system ∧ source ∈ `HUMAN_SOURCES` ·
#: `unlinked` = 无 decision_id / 查不到 / source 不在两词表内 · `mixed` = 两侧均 ≥20%。
#:
#: 🔴 **kill / guard / 信封对 origin 盲,origin 只进归因面**(DEC-215 §1.4 spec 硬句):
#: 标签一出现,「那是用户自己买的」会成为不裁的理由。
HOLDING_ORIGINS: tuple[str, ...] = ("system", "owner", "mixed", "unlinked")

#: 🔴 **origin 口径生效日**(铁律 46.2 ③:origin 会流到 KPI —— 它一改「系统胜率」这个数就变了)。
#:
#: 每一行 origin 读数都带上这个日期,读方与周会卡必须原样印出来:切换日之前的成绩单是按
#: **旧口径(没有来源标签 · 26 个周期 100% 当系统赔率印)** 算的,之后是按本口径算的。
#: 不留这一行,下一次周会读到的曲线会在切换日出现一个**无法解释的跳变**(`#180` 的教训)。
ORIGIN_BASIS_SINCE = "2026-09-03"

#: 归不了因 / 视图还没落 / 该仓不在视图里 —— 读方一律用它,**不许省略成空串**
#: (省略之后「系统买的」和「不知道谁买的」在卡面上长得一样)。
ORIGIN_UNKNOWN_LABEL = "[来源未算]"

#: 系统裁决的 `decisions.source` · **镜像 0216 视图里的 `_SYSTEM_SOURCE`**
#: (`decisions.source` 真实分布:scheduled_task 1355 / user_dialogue 159 /
#: live_trading 7 / project_dialogue 3)。人工侧词表**不在这里另抄一份** ——
#: 唯一真相 = `src/db/human_machine_divergence.HUMAN_SOURCES`。
SYSTEM_DECISION_SOURCE = "scheduled_task"

#: `mixed` 的门槛(拍板 D-2:两侧均 ≥20%)· 镜像 0216 的 `_MIXED_FLOOR`
ORIGIN_MIXED_FLOOR = 0.20

#: `cost_basis_history.action` 的**卖出侧**词表 —— 只在 `qty_pct` 缺失时兜底(见 `is_opening_entry`)。
#:
#: 从 `action_semantics.SELL_SIDE_ACTION_SET`(DEC-146 跨管线单一真相)**派生**而不是另抄:
#: 中心加一个卖出词会自动传导到这里。两处差异各有理由,写在这里免得下次有人「对齐」回去:
#: - **减** `short_sell`:在 `decisions.action_type` 语义里它是卖侧,但在**账本**里它
#:   **开仓**(`_upsert_raw` + 正 `qty_pct`)—— 账本问的是「这笔让持仓变大还是变小」。
#: - **加** `trim` / `cover_short` / `cover_partial`:这三个只作为账本 action 出现,
#:   从不作为 `decisions.action_type`,所以中心那份里没有它们。
_LEDGER_SELL_ACTIONS: frozenset[str] = (
    SELL_SIDE_ACTION_SET | {"trim", "cover_short", "cover_partial"}
) - {"short_sell"}


#: `v_holding_origin` 八列(0216 · DEC-215 §1.4)· **只含在场持仓**(视图自带 `closed_at IS NULL`)
_ORIGIN_VIEW_SQL = """
SELECT account_id, code, origin, system_share, user_share,
       n_entries, unlinked_n, weight_basis
FROM v_holding_origin
"""


def is_opening_entry(entry: Mapping[str, Any]) -> bool:
    """这一条 `cost_basis_history` 是不是**建仓侧**(买 / 加仓 / 回补)· 纯函数.

    🔴 **判据 = 「非卖出」的补集,不是买入 action 白名单**(DEC-215 §1.4 订正 ②)· 三步,
    每一步都只**认卖出**,认不出来才算建仓侧:

    1. action 在 `_LEDGER_SELL_ACTIONS` 里 ⇒ 卖出侧(**符号说什么都不听**,见下方 🔴);
    2. 带 `realized_pnl` ⇒ 卖出侧(只有卖出侧写它 · `record_decision:8138` 的 reduce
       在 `cur_pos is None` 时 `qty_pct` 写 `None`,靠这一条兜住);
    3. 都不是 ⇒ `qty_pct` **符号说了算**(`< 0` 卖出侧,其余建仓侧);连 `qty_pct` 也没有
       (`seed`)⇒ 建仓侧。

    ⚠️ **禁止改回逐个列举买入 action** —— 白名单每加一个新买入词就静默漏一批,
    **而漏掉的表现看起来像好消息**(成交变少 / 分歧变少 / 锁定股数变少)。同型警告原文见
    `human_machine_divergence.py:73`;这一条已经真发生过两次:
    `exit_quality._BUY_ACTIONS` 漏 `conditional_buy` 让 6 笔真实买入不进 `entry_vwap`;
    `holdings._BUY_HISTORY_ACTIONS` 漏同一个词,让 `locked_shares_today` **把今日买入当昨仓**
    (T+1 fail-open · DEC-074 钦定的那道闸)、`recompute_shares_after_purge` 把它**当减仓减掉**。
    清单是**卖出侧**的,补集方向因此安全:新的**买入**词永远不会被漏;而新的**卖出**词只要
    `qty_pct` 写了负号,第 3 步照样认得出。

    🔴 **为什么 action 在符号之前(而不是反过来)**:`recompute_shares_after_purge` 的病史
    (PLAN N)就是「只加 buy 不减 reduce」,XXXXXX 因此会被算成真实持仓的 **N 倍**,
    而 cash 一分不动、**没有任何东西会报错**。一条 `action='trim'` 而 `qty_pct` 误写成正数的
    流水,在「符号优先」下会被**加**进股数 —— 那是同一个病换个入口复发。先认 action
    则最坏只是把一条畸形买入记成卖出(股数偏小 = fail-safe 方向)。

    ⚠️ 已知与 0216 视图的**一处差异**:视图用纯符号(`qty_pct IS NULL OR qty_pct > 0`),
    对「卖出 action + 正 `qty_pct`」这种畸形行会判成建仓侧。生产零此类行(4 笔 trim 全负号),
    两边在真实数据上逐字段相等(守卫见 `test_dec215_origin_readers.py`)。**已交总控**:
    视图那一侧要不要同款加固,归它的迁移。
    """
    # 元事件(`phantom_purge` 留痕 · `corporate_action` 除权平移)不是成交,既不是建仓也不该被当卖出数 ——
    # 绝大多数读方已先按 `_META_HISTORY_ACTIONS` 滤掉;这里再兜一层,给没滤的读方(来源分类 / 兑现单键取数)
    # 一个安全的默认(2026-10-04 · 除权平移元事件上线时补)。
    if _history_action(entry) in _META_HISTORY_ACTIONS:
        return False
    if _history_action(entry) in _LEDGER_SELL_ACTIONS:
        return False
    # `realized_pnl` 只在卖出侧写(`_ledger_apply_sell` → `_close_raw` / `_reduce_raw`)
    if entry.get("realized_pnl") is not None:
        return False
    v = entry.get("qty_pct")
    if v is not None and not isinstance(v, bool):
        try:
            return float(v) >= 0
        except (TypeError, ValueError):
            return True  # 值坏掉 ⇒ 不猜方向,计入建仓侧(计入而不是静默丢掉)
    return True


def classify_origin_from_entries(
    entries: list[dict[str, Any]] | None,
    *,
    decision_meta: Mapping[str, tuple[str | None, str | None]],
) -> dict[str, Any]:
    """`v_holding_origin` 判据的 **Python 镜像**(纯函数)· 给已平仓周期用.

    在场持仓一律走视图(`origin_rows`);**已平仓周期视图里没有那一行了**
    (它自带 `closed_at IS NULL`),而 `holding_cycles.origin` 快照只有 0216 之后归档的
    周期才有 ⇒ 历史周期的来源只能从 `cost_basis_history` 现算 —— 那正是「26 个周期
    100% 自主成交却当系统赔率印」这件事要治的样本本身。

    🔴 **一份判据两个实现 = 两把尺子**,所以配了一条守卫:
    `tests/integration/test_dec215_origin_readers.py::test_python_mirror_agrees_with_the_view`
    拿同一批数据同时跑视图与本函数,断言六个字段逐字相等。改任一边不改另一边 ⇒ 当场红。

    `decision_meta` = `{decision_id: (source, parent_source)}` —— 由调用方一次查完
    (逐条查会把 16:10 那批 job 拖垮)。查不到的 decision_id 传 `("", "")` 或干脆不传,
    都会落进 `unlinked`(归不了因就说归不了因,不静默塞进 owner)。

    返回六件套,与视图列名逐字对齐:
    `{origin, system_share, user_share, n_entries, unlinked_n, weight_basis}`。
    """
    from src.db.human_machine_divergence import HUMAN_SOURCES

    opens = [e for e in (entries or []) if isinstance(e, dict) and is_opening_entry(e)]
    if not opens:
        return {
            "origin": None,
            "system_share": None,
            "user_share": None,
            "n_entries": 0,
            "unlinked_n": 0,
            "weight_basis": None,
        }

    def _num(e: Mapping[str, Any], key: str) -> float | None:
        v = e.get(key)
        if v is None or isinstance(v, bool):
            return None
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    weighted = [e for e in opens if (_num(e, "qty_pct") or 0.0) > 0]
    # 视图:`bool_and(shares IS NOT NULL) FILTER (WHERE qty_pct > 0)` · 无此类行时 false
    all_have_shares = bool(weighted) and all(
        _num(e, "quantity_shares") is not None for e in weighted
    )
    weight_basis = "shares" if all_have_shares else "qty_pct"

    w_total = w_system = w_user = 0.0
    unlinked_n = 0
    for e in opens:
        qty = _num(e, "qty_pct") or 0.0
        # seed 之类给不出权重的(qty_pct 缺 / ≤0)⇒ 计数照进、加权记 0(与视图一致)
        w = ((_num(e, "quantity_shares") or 0.0) if all_have_shares else qty) if qty > 0 else 0.0
        did = e.get("decision_id")
        src, parent_src = decision_meta.get(str(did), (None, None)) if did else (None, None)
        is_system = SYSTEM_DECISION_SOURCE in (src, parent_src)
        is_human = src in HUMAN_SOURCES
        w_total += w
        if is_system:
            w_system += w
        elif is_human:
            w_user += w
        else:
            unlinked_n += 1

    if w_total <= 0:
        sys_share = user_share = None
    else:
        sys_share = round(w_system / w_total, 6)
        user_share = round(w_user / w_total, 6)

    if sys_share is None or user_share is None:
        origin = "unlinked"
    elif sys_share >= ORIGIN_MIXED_FLOOR and user_share >= ORIGIN_MIXED_FLOOR:
        origin = "mixed"
    elif sys_share > user_share:
        origin = "system"
    elif user_share > sys_share:
        origin = "owner"
    else:
        origin = "unlinked"
    return {
        "origin": origin,
        "system_share": sys_share if sys_share is not None else 0.0,
        "user_share": user_share if user_share is not None else 0.0,
        "n_entries": len(opens),
        "unlinked_n": unlinked_n,
        "weight_basis": weight_basis,
    }


def decision_meta_for_entries(
    conn: psycopg.Connection[Any], entries_lists: list[list[dict[str, Any]] | None]
) -> dict[str, tuple[str | None, str | None]]:
    """`{decision_id: (source, parent_source)}` · **一次查完多份 `cost_basis_history`**.

    查不到的 id 不进字典 ⇒ 归 `unlinked`(归不了因就说归不了因,不静默塞进 owner)。
    """
    from psycopg.rows import dict_row

    ids = sorted(
        {
            str(e["decision_id"])
            for lst in entries_lists
            for e in (lst or [])
            if isinstance(e, dict) and e.get("decision_id")
        }
    )
    if not ids:
        return {}
    out: dict[str, tuple[str | None, str | None]] = {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT d.decision_id::text AS id, d.source::text AS src, p.source::text AS psrc "
            "FROM decisions d LEFT JOIN decisions p ON p.decision_id = d.parent_decision_id "
            "WHERE d.decision_id = ANY(%s::uuid[])",
            (ids,),
        )
        for r in cur.fetchall():
            out[str(r["id"])] = (r.get("src"), r.get("psrc"))
    return out


def fill_cycle_origin(
    conn: psycopg.Connection[Any], cycles: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """给 `holding_cycles` 行补 `origin` —— 有快照用快照,没有的**从归档账本现算**.

    ## 为什么必须现算,不能一律归「分不开」

    `holding_cycles.origin` 快照只有 0216(2026-09-03)之后归档的周期才有,而**要治的病
    正好全在之前**:26 个已平仓周期被当作系统赔率印。若把它们一律丢进「上线前 · 分不开」,
    真实赔率那两行就永远是空的 —— 那不是如实,那是把一个**能算出来的答案**说成算不出。
    这些周期的 `cost_basis_history` 原样归档着,`decision_id` 也在,判据就是视图那一套。

    ⚠️ 迁移 docstring 的「**不回填**」说的是**不往 DB 列里写** —— 那条不变(回填会把
    一个派生值冻进列里,以后判据一改就是另一处漂)。本函数只在**读时**补,不写库。

    每行加 `origin_basis`:`snapshot`(归档时落的)/ `derived`(本函数现算)/
    `None`(算不出 —— 该周期归档账本里没有任何建仓 entry,如 ISSUE-G 历史截断的两只)。
    """
    if not cycles:
        return cycles
    need = [c for c in cycles if not c.get("origin")]
    meta: dict[str, tuple[str | None, str | None]] = {}
    if need:
        try:
            meta = decision_meta_for_entries(
                conn,
                [c.get("cost_basis_history") for c in need],  # type: ignore[misc]
            )
        except Exception as e:  # noqa: BLE001 · 红线 9:补不上就如实留空,不抛
            logger.warning(
                f"holdings.fill_cycle_origin · decision 元数据读取失败 · {type(e).__name__}: {e}"
            )
    for c in cycles:
        if c.get("origin"):
            c["origin_basis"] = "snapshot"
            continue
        hist = c.get("cost_basis_history")
        if hist is None:
            # 调用方没 SELECT 这一列 ⇒ 说出来,别让它静默变成「这批周期分不开」
            c["origin_basis"] = None
            logger.warning(
                f"holdings.fill_cycle_origin · {c.get('code')} 行缺 cost_basis_history ⇒ "
                "origin 补不出(调用方需把该列一起 SELECT 出来)"
            )
            continue
        res = classify_origin_from_entries(list(hist or []), decision_meta=meta)
        c["origin"] = res["origin"]
        c["system_share"] = res["system_share"]
        c["origin_basis"] = "derived" if res["origin"] else None
    return cycles


def _origin_row(row: Mapping[str, Any]) -> dict[str, Any]:
    """视图一行 → dict(Decimal → float · 带口径生效日)."""
    return {
        "account_id": str(row.get("account_id") or "main"),
        "code": str(row.get("code") or ""),
        "origin": str(row.get("origin")) if row.get("origin") is not None else None,
        "system_share": _to_float(row.get("system_share")),
        "user_share": _to_float(row.get("user_share")),
        "n_entries": int(row.get("n_entries") or 0),
        "unlinked_n": int(row.get("unlinked_n") or 0),
        # 「这个 share 按什么算的」· shares / qty_pct(0216 第 8 列 · 不留则口径不可知)
        "weight_basis": str(row.get("weight_basis")) if row.get("weight_basis") else None,
        "origin_basis_since": ORIGIN_BASIS_SINCE,
    }


def origin_rows(
    account_id: str | None = None, *, conn: psycopg.Connection[Any] | None = None
) -> list[dict[str, Any]]:
    """在场持仓的来源标签行(DEC-215 §1.4 · 读 `v_holding_origin` · 判据唯一真相在视图里).

    🔴 **kill / guard 对 origin 盲,origin 只进归因面**(DEC-215 §1.4 spec 硬句):
    标签一出现,「那是用户自己买的」就会成为**不裁的理由** —— 本函数的读数
    只许进归因 / 成绩单 / 卡面标签,**不许进 kill / guard 的输入**。
    🪦 原唯一例外 DEC-287 H-2(快核 `gear_cap` 与信封按系统仓 / 自主仓分开算 · `exposure_by_origin`)已随 DEC-332 §5.3
    (2026-11-11 全系统仓)退役 ⇒ 本读数**只**进归因面(视图留作历史标签)。

    红线 9:视图不存在(库还没 apply 0216)或查不动 ⇒ 返 `[]` 并 warn,**不抛**
    —— 来源标签缺位只该让卡面少一个标,不该让持仓读方整个塌掉。

    `conn` 可注入(与 `exit_quality.run_exit_quality` 同范式 · 铁律 26 同构):集成测试要能
    在**未提交的事务里**读自己刚写的行,走 pool 另开连接看不到。生产调用一律不传。
    """
    sql = _ORIGIN_VIEW_SQL
    params: tuple[Any, ...] = ()
    if account_id is not None:
        sql += " WHERE account_id = %s"
        params = (account_id,)
    sql += " ORDER BY code"
    try:
        if conn is not None:
            from psycopg.rows import dict_row

            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(sql, params)
                return [_origin_row(r) for r in cur.fetchall()]
        with db_session() as c:
            return [_origin_row(r) for r in c.execute(sql, params).fetchall()]
    except Exception as e:  # noqa: BLE001 · 见 docstring 红线 9
        logger.warning(
            f"holdings.origin_rows · 读 v_holding_origin 失败 · {type(e).__name__}: {e} · "
            "本次返空(来源标签缺位 ≠ 判成自主 —— 读方请印 ORIGIN_UNKNOWN_LABEL)"
        )
        return []


def origin_map(
    account_id: str | None = None, *, conn: psycopg.Connection[Any] | None = None
) -> dict[tuple[str, str], dict[str, Any]]:
    """{(account_id, code): 来源标签行} · `origin_rows` 的按键形态(读方批量 join 用)."""
    return {(r["account_id"], r["code"]): r for r in origin_rows(account_id, conn=conn)}


def origin_label(origin: str | None, system_share: float | None = None) -> str:
    """卡面来源标签 —— **文案单一生成口**(五个读方不许各拼一份 · 铁律 40.2).

    `[系统]` / `[自主]` / `[混合 系统 x%]` / `[来源不明]` / `[来源未算]`。

    🔴 `unlinked`(归不了因)与 `None`(没算 / 视图没行)**必须长得不一样**:
    前者是「查过了,那几笔挂不上任何决策」,后者是「这一仓根本没算过」——
    两者印成同一个标,下次就会有人把「没算过」读成「已经确认没来源」。
    """
    if origin == "system":
        return "[系统]"
    if origin == "owner":
        return "[自主]"
    if origin == "mixed":
        pct = "" if system_share is None else f" 系统 {system_share * 100:.0f}%"
        return f"[混合{pct}]"
    if origin == "unlinked":
        return "[来源不明]"
    return ORIGIN_UNKNOWN_LABEL


def _derive_cycle_origin(
    conn: psycopg.Connection[Any], *, code: str, account_id: str
) -> str | None:
    """归档时现场取该仓 origin 快照 —— **直接读视图,不另算一遍**(两把尺子比没有尺子更坏).

    ⚠️ 必须在 `_close_raw` 置 `closed_at` **之前**调:视图自带 `closed_at IS NULL`,
    置了就查不到了(与 `_read_position_for_ledger` 同一时序约束)。

    走 savepoint 包住:视图不存在 / 查不动 ⇒ 返 `None`(`holding_cycles.origin` 留空 =
    「上线前/算不出的旧周期,读方按旧口径归类不猜」)· **绝不让来源标签拖垮一笔真实清仓**。
    """
    from psycopg.rows import dict_row

    try:
        # savepoint(`conn.transaction()`)· 失败只回滚这一段,不毒化外层事务
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT origin FROM v_holding_origin WHERE account_id = %s AND code = %s",
                (account_id, code),
            )
            row = cur.fetchone()
    except Exception as e:  # noqa: BLE001 · 见 docstring
        logger.warning(
            f"holdings · {code} 归档取 origin 失败 · {type(e).__name__}: {e} · "
            "本周期 holding_cycles.origin 留 NULL(如实缺位,不猜)"
        )
        return None
    if row is None or not hasattr(row, "get"):
        return None
    val = row.get("origin")
    if val is None:
        return None
    val = str(val)
    # 三份镜像守卫的运行时对偶:视图给出四值以外的东西 ⇒ 不写(写进去会撞 CHECK 而崩清仓)
    if val not in HOLDING_ORIGINS:
        logger.warning(
            f"holdings · {code} 视图返回未登记 origin={val!r} · "
            f"不写(HOLDING_ORIGINS={HOLDING_ORIGINS})"
        )
        return None
    return val


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _row_to_holding(row: dict) -> dict[str, Any]:
    """holdings 表一行 → dict · cost_basis_history 已 JSONB → list/dict

    DEC-047 Tier 3 第 2 批扩展(2026-04-27 · alembic 0003 · 2026-05-09 master_plan_v2 Step 7 Hook 全砍 · UTC+8 工具沿用 src/core/time_utils.py):
    - margin_balance / margin_ratio / liquidation_price · NULL 默认(用户不融资 = 全 NULL)
    - 数据 0 时 helper 优雅返回 [] · 不写时段判断 ·用户真融资后录入自动激活

    DEC-078 NEW(2026-05-23 · alembic 0023):
    - direction · 'long' / 'short' · 默认 'long'(旧持仓回填 + 新行 server_default)
    - short_notional · 融券负债 notional · direction='short' 时填 · long 时 NULL
    """
    return {
        "code": str(row.get("code") or ""),
        "name": str(row.get("name") or row.get("code") or ""),
        "cost_price": _to_float(row.get("cost_price")) or 0.0,
        "current_price": _to_float(row.get("current_price")) or 0.0,
        "high_price": _to_float(row.get("high_price")) or 0.0,
        "position_size": _to_float(row.get("position_size")) or 0.0,
        # alembic 0079 DEC-132 Phase 2(2026-06-15)· 真实持股数(NULL = 未录入真股数 · 走 position_size fallback)
        "quantity_shares": _to_float(row.get("quantity_shares")),
        "cost_basis_history": row.get("cost_basis_history") or [],
        # alembic 0003 Tier 3 第 2 批 · 融资字段(NULL 默认)
        "margin_balance": _to_float(row.get("margin_balance")),  # 元 · NULL = 不融资
        "margin_ratio": _to_float(row.get("margin_ratio")),  # 0-1.0 · NULL = 未算
        "liquidation_price": _to_float(row.get("liquidation_price")),  # 元 · NULL = 未算
        "first_added_at": row.get("first_added_at"),
        "last_updated_at": row.get("last_updated_at"),
        # alembic 0019 DEC-074(2026-05-20)· last_buy_date · T+1 check 用
        "last_buy_date": row.get("last_buy_date"),
        "closed_at": row.get("closed_at"),
        # alembic 0023 DEC-078(2026-05-23)· direction + short_notional
        "direction": str(row.get("direction") or "long"),  # 'long' / 'short'
        "short_notional": _to_float(row.get("short_notional")),  # 融券负债 · long 时 NULL
        # alembic 0078 DEC-132 Phase 1(2026-06-15)· 账户维度(默认 main · 多账户隔离)
        "account_id": str(row.get("account_id") or "main"),
        # alembic 0076 DEC-128 · 三轨道标签(core/swing/t1 或 None · NAV/止损分轨用)
        "holding_horizon": (
            str(row["holding_horizon"]) if row.get("holding_horizon") is not None else None
        ),
    }



_LEDGER_MISSING = "ledger_gap"


def _ledger_apply_buy(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    account_id: str,
    price: float | None,
    shares: float | None,
) -> None:
    """买入侧入账:total_invested += 价×股数 · 缺任一 → ledger_gap_n += 1(不反推)."""
    if price is None or price <= 0 or shares is None or shares <= 0:
        conn.execute(
            "UPDATE holdings SET ledger_gap_n = ledger_gap_n + 1 "
            "WHERE code = %s AND account_id = %s AND closed_at IS NULL",
            (code, account_id),
        )
        logger.warning(
            f"holdings 账本 · {code} 买入缺股数/价(price={price} shares={shares})· "
            "记 ledger_gap_n(净投入口径本周期不可靠 · DEC-173 不反推不凑数)"
        )
        return
    conn.execute(
        "UPDATE holdings SET total_invested = total_invested + %s "
        "WHERE code = %s AND account_id = %s AND closed_at IS NULL",
        (float(price) * float(shares), code, account_id),
    )


def _ledger_apply_sell(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    account_id: str,
    price: float | None,
    shares: float | None,
    cost_price: float | None,
    direction: str = "long",
) -> dict[str, Any]:
    """卖出侧入账:realized_pnl += (价−卖出时WAC)×股数 · total_recovered += 价×股数.

    short 方向盈亏反向((cost−price)×shares · 融券卖高买低赚)。
    ⚠️ 必须在仓位变更**之前**调(cost_price / quantity_shares 变了就算不准)。
    返回 {"recovered":…, "realized":…, "shares":…} 供调用方写进 history_event(治
    ISSUE-D 修法 ⑥「卖出侧 cost_basis_history 必须补写 quantity_shares」—— 现全部缺失,
    只能靠 cash_ledger 除法反推,遇滑点/分笔即失准)。
    """
    if price is None or price <= 0 or shares is None or shares <= 0 or cost_price is None:
        conn.execute(
            "UPDATE holdings SET ledger_gap_n = ledger_gap_n + 1 "
            "WHERE code = %s AND account_id = %s AND closed_at IS NULL",
            (code, account_id),
        )
        logger.warning(
            f"holdings 账本 · {code} 卖出缺股数/价/成本(price={price} shares={shares} "
            f"cost={cost_price})· 记 ledger_gap_n(DEC-173 不反推不凑数)"
        )
        return {"recovered": None, "realized": None, "shares": None, "reason": _LEDGER_MISSING}
    recovered = float(price) * float(shares)
    if direction == "short":
        realized = (float(cost_price) - float(price)) * float(shares)
    else:
        realized = (float(price) - float(cost_price)) * float(shares)
    conn.execute(
        "UPDATE holdings SET total_recovered = total_recovered + %s, "
        "realized_pnl = realized_pnl + %s "
        "WHERE code = %s AND account_id = %s AND closed_at IS NULL",
        (recovered, realized, code, account_id),
    )
    return {"recovered": round(recovered, 2), "realized": round(realized, 2), "shares": shares}


def _read_position_for_ledger(
    conn: psycopg.Connection[Any], code: str, account_id: str
) -> dict[str, Any] | None:
    """账本用的仓位快照(cost_price / quantity_shares / direction)· 仅 active 行."""
    from psycopg.rows import dict_row

    # 铁律 26 对偶条款 · cursor 级 dict_row 收口(本模块被 MCP tuple 连接与 pool dict_row 双端消费)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT cost_price, quantity_shares, direction, cycle_seq, cycle_opened_at, "
            "first_added_at, total_invested, total_recovered, realized_pnl, ledger_gap_n, "
            # pending_work#137 · 轨道必须在清仓**之前**读走 —— 平仓后 holdings 那行会被清零,
            # 归档时不带上它,真实赔率就只能算全账户口径(而 EV 是分轨用的)
            "holding_horizon, cost_basis_history FROM holdings "
            "WHERE code = %s AND account_id = %s AND closed_at IS NULL",
            (code, account_id),
        )
        row = cur.fetchone()
    # 铁律 26 对偶条款 · 防御:本函数被 raw psycopg(tuple 行工厂)/ pool(dict_row)/ 单测 mock
    # 三端消费。cursor 级 dict_row 已收口生产两端;非映射形态(mock / 未来新调用面)一律
    # 返 None 而不是 `dict(tuple)` 当场炸 —— 账本读不到快照 = 记 gap,不阻断成交主流程。
    if row is None or not hasattr(row, "get"):
        return None
    return dict(row)


def _archive_cycle_raw(
    conn: psycopg.Connection[Any], *, code: str, account_id: str, note: str | None = None
) -> int | None:
    """清仓时把整个持仓周期**归档**进 holding_cycles(ISSUE-G 治本:归档而非擦写).

    ⚠️ 病灶原文:`holdings` 行 closed_at 后重开时 `cost_basis_history` 被重置,而
    `first_added_at` 保留旧值 —— XXXXXX first_added 06-22 但账本只剩 07-28 一行,
    中间 36 天(6 次减仓 + 07-09 @545 清仓)整段蒸发,「这只票我到底赚了还是亏了」答不出来。
    归档后:当前周期看 holdings,历史周期看 holding_cycles,`lifetime_realized_pnl` = 两者之和。

    幂等:同 (account_id, code, cycle_seq) 已归档 → 不重复写(ON CONFLICT DO NOTHING)。
    必须在 `_close_raw` 置 closed_at **之前**调(否则读不到 active 行)。
    """
    import json

    snap = _read_position_for_ledger(conn, code, account_id)
    if snap is None:
        return None
    # DEC-215 §1.4 · 来源快照:归档这一刻按 `v_holding_origin` **同一把尺子**现场派生。
    # 之所以是快照不是实列:`cost_basis_history` 之后不会再变,而视图只看在场持仓 ——
    # 平仓后这只票的来源在视图里就消失了,不落快照 = 已平仓周期的成绩单永远分不开系统与自主。
    origin_snap = _derive_cycle_origin(conn, code=code, account_id=account_id)
    conn.execute(
        """
        INSERT INTO holding_cycles (account_id, code, cycle_seq, opened_at, closed_at,
                                    total_invested, total_recovered, realized_pnl,
                                    ledger_gap_n, holding_horizon, cost_basis_history, note,
                                    origin)
        VALUES (%(acct)s, %(code)s, %(seq)s, %(opened)s, now(),
                %(inv)s, %(rec)s, %(pnl)s, %(gap)s, %(horizon)s, %(hist)s::jsonb, %(note)s,
                %(origin)s)
        ON CONFLICT (account_id, code, cycle_seq) DO NOTHING
        """,
        {
            "acct": account_id,
            "code": code,
            "seq": int(snap.get("cycle_seq") or 1),
            "opened": snap.get("cycle_opened_at") or snap.get("first_added_at"),
            "inv": snap.get("total_invested") or 0,
            "rec": snap.get("total_recovered") or 0,
            "pnl": snap.get("realized_pnl") or 0,
            "gap": int(snap.get("ledger_gap_n") or 0),
            "horizon": snap.get("holding_horizon"),  # pending_work#137 · 分轨赔率
            "hist": json.dumps(
                snap.get("cost_basis_history") or [], ensure_ascii=False, default=str
            ),
            "note": note,
            "origin": origin_snap,  # DEC-215 §1.4 · NULL = 算不出/视图未落(如实缺位)
        },
    )
    return int(snap.get("cycle_seq") or 1)


# ---------- 只读查询 ----------


def list_active(account_id: str | None = None) -> list[dict[str, Any]]:
    """所有未清仓的持仓 · closed_at IS NULL · 给 data_loaders 用

    DEC-132 Phase 1(2026-06-15)· account_id 维度:
    - account_id=None(默认)→ 全账户(数据采集类 universe · 行情/公告/资金流要全 · D3)
    - account_id='main' 等 → 仅该账户(风控/建议/持仓监控类 · 系统建议仓走 main · D3)

    返回 list[dict] · 字段含 code/name/cost_price/current_price/high_price/position_size/
    quantity_shares/account_id + alembic 0003 扩展:margin_balance/margin_ratio/liquidation_price

    DEC-132 Phase 2 C2b(2026-06-15)· position_size 读时派生(市值÷账户权益):
    - 账户 cash 非空 + 该行有真股数 + 现价 → position_size = 派生真占比(basis='derived')
    - 账户 cash 为 NULL(当前生产态)/ 缺股数现价 / short → position_size 保持列里 quantity_pct(basis='fallback')
    - 派生零行为变化直到用户录本金 + 真股数 = 最低风险向后兼容(见 src/db/accounts.py)
    """
    try:
        with db_session() as conn:
            sql = """
                SELECT code, name, cost_price, current_price, high_price,
                       -- DEC-215 §1.3 · 列改名 `position_size` → `intent_pct`;
                       --   python 侧键名保持 `position_size`,因为它是
                       --   `accounts.apply_derived_position_size` 的接口名(派生的 fallback 输入)。
                       intent_pct AS position_size, quantity_shares, cost_basis_history,
                       margin_balance, margin_ratio, liquidation_price,
                       first_added_at, last_updated_at, last_buy_date, closed_at,
                       direction, short_notional, account_id, holding_horizon
                FROM holdings
                WHERE closed_at IS NULL
            """
            params: tuple[Any, ...] = ()
            if account_id is not None:
                sql += " AND account_id = %s"
                params = (account_id,)
            sql += " ORDER BY first_added_at DESC"
            with conn.execute(sql, params) as cur:
                rows = [_row_to_holding(cast(dict, r)) for r in cur.fetchall()]
            # DEC-132 Phase 2 C2b · position_size 读时派生 · cash 走同一 conn 读(与持仓同事务快照 ·
            # 防 cash/价格跨事务不一致 TOCTOU + 单 session · 对抗审查 F2)· cash NULL → 全 fallback 零变化
            cash_by_account: dict[str, Any] = {}
            if account_id is not None:
                with conn.execute(
                    "SELECT cash FROM accounts WHERE account_id = %s", (account_id,)
                ) as ccur:
                    crow = ccur.fetchone()
                cash_by_account = {account_id: crow["cash"] if crow else None}
            else:
                with conn.execute("SELECT account_id, cash FROM accounts") as ccur:
                    cash_by_account = {str(r["account_id"]): r["cash"] for r in ccur.fetchall()}
        return apply_derived_position_size(rows, cash_by_account)
    except Exception as e:  # noqa: BLE001 · PG 失败兜底
        logger.warning(f"holdings.list_active failed · {type(e).__name__}: {e}")
        return []


def get(code: str, account_id: str = "main") -> dict[str, Any] | None:
    """单股 active 持仓查询 · None = 未在 holdings 表 active(已清仓 closed_at IS NOT NULL · 或从未持有)

    DEC-132 Phase 1(2026-06-15)· account_id 维度(默认 main · 多账户同 code 独立行 · 按账户查)

    ⚠️ DEC-078 hot fix(2026-05-23)· 真核加 `AND closed_at IS NULL` 跟 docstring 一致
    真因:cowork 5/23 周日 reconcile 跑 short_sell XXXXXX stuck · 闸门 6 误报"long 未平"
    根因:之前 SQL 是 `WHERE code = %s` 无 closed_at 过滤 · 已 trim 1.0 close 后仍返 closed row direction='long'
    · record_decision _dispatch short_sell/cover_short/cover_partial 3 处用 holdings.get 都受影响
    详见 docs/decisions/DEC-078-holdings-schema-gaps-fix-2026-05-23.md + cowork "Stock position update" 对话深查
    """
    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT * FROM holdings WHERE code = %s AND account_id = %s AND closed_at IS NULL",
                (code, account_id),
            ) as cur,
        ):
            row = cur.fetchone()
            if row is None:
                return None
            return _row_to_holding(cast(dict, row))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"holdings.get({code}) failed · {type(e).__name__}: {e}")
        return None


# ══ DEC-215 §1.3 / PLAN 6.6 · 已用敞口的**一处收口** ═══════════════════════════════
#
# 【它治什么 —— F-L4-08 / Q-C】
# `holdings.intent_pct`(改名前叫 `position_size`)是**建仓意图比例**,它**永不随行情变**;
# 真占比只在 `list_active()` 读时派生(市值 ÷ 账户权益),**从不回写列**。
# 而全仓有 **12 处** SQL 直接 `SELECT position_size FROM holdings` 当占比读 ⇒
# 同一个「已用敞口」在系统里有两个数。实测代价:证据包敞口高估 **8.54pp**;
# kill 条件「收盘仓位 >14%」对着一个**永远不动**的数(F-L4-03);
# 08-31 那次「中档预算被压到 31.92%」的举证 = 70% − raw 列之和 38.08%(精确相等)——
# **一个 bug 推翻了一次拍板**(DEC-215 §0 D7)。
#
# 同一个病 08-30 在 `ops_digest` / `holdings_read` 修过两次,证据包**又复发**
# ⇒ 靠注释和 HANDOFF 表守不住(已复发三次)。两条治法**同时**上:
#   ① 本函数 = 唯一派生出口(读方全部改走它,不再各自写一份 SQL)
#   ② 列改名 `position_size` → `intent_pct`(0215 expand · contract 后 drop)
#      —— **让「读错列」在语法层报错**,而不是产出一个看起来很正常的错数。
#
# 【为什么返回 `basis` 与 `equity_incomplete` 而不是只返一个数】
# cash 未录 / 缺股数 / 缺现价 时,派生算不出来,`apply_derived_position_size` 会**沿用意图值**
# (`basis='fallback'`)。那个值长得跟真占比一模一样 —— 不标出来,下游会把「算不出」
# 当成「算出来是这个数」。⇒ 逐行带 `basis`,整体带 `equity_incomplete`,
# 信封 / NAV / kill 面按 DEC-215 §1.3 显示「?」并明标缺位(哲学 7 数据缺位分级)。
def active_exposure(account_id: str | None = MAIN_ACCOUNT) -> dict[str, Any]:
    """活跃持仓的**派生真占比**一处收口(DEC-215 §1.3)· 读失败返空结构不抛。

    返回:
    - `rows`:`list_active()` 的行 + `exposure_pct`(派生真占比 · 0-1)+ `basis`
      (`derived` / `fallback`)· **`exposure_pct` 是这层唯一该被当占比读的键**
    - `equity` / `cash`:账户权益与现金(`None` = 未 capital-aware)
    - `equity_incomplete`:True = 至少一行算不出真占比,或权益本身缺 ⇒
      **下游必须显示「?」而不是把 fallback 值当真占比印**
    - `total_pct` / `by_horizon`:合计与按窗口带分组(信封分母就读这两个)
    - `basis`:`derived`(全派生)/ `fallback`(全回退)/ `mixed`(两者都有)

    ⚠️ 本函数**不做任何裁量** —— 它只回答「真钱现在占了多少」。
    夹取、kill、信封由各自的调用方按自己的判据做。
    """
    rows = list_active(account_id=account_id)
    acct = account_id or MAIN_ACCOUNT
    cash: Any = None
    equity: float | None = None
    try:
        from src.db.accounts import compute_account_equity, get_account_cash

        cash = get_account_cash(acct) if account_id is not None else None
        if account_id is not None:
            equity = compute_account_equity(cash, rows)
    except Exception as e:  # noqa: BLE001 · 权益算不出 ⇒ 如实标缺位(不编一个数)
        logger.warning(f"holdings.active_exposure 权益读取失败 · {type(e).__name__}: {e}")

    out_rows: list[dict[str, Any]] = []
    by_horizon: dict[str, float] = {}
    total = 0.0
    n_fallback = 0
    for r in rows:
        row = dict(r)
        basis = str(row.get("position_size_basis") or "fallback")
        pct = _to_float(row.get("position_size")) or 0.0
        if basis != "derived":
            n_fallback += 1
        row["exposure_pct"] = pct
        row["basis"] = basis
        out_rows.append(row)
        total += pct
        hz = str(row.get("holding_horizon") or "")
        if hz:
            by_horizon[hz] = by_horizon.get(hz, 0.0) + pct

    if n_fallback == 0:  # 含空集:没有一行是回退的
        overall = "derived"
    elif n_fallback == len(out_rows):
        overall = "fallback"
    else:
        overall = "mixed"
    return {
        "rows": out_rows,
        "equity": equity,
        "cash": float(cash) if cash is not None else None,
        # 🔴 任何一行回退 = 这份敞口读数**不完整**;权益本身缺也算(分母都没有)
        "equity_incomplete": bool(n_fallback) or (account_id is not None and equity is None),
        "total_pct": round(total, 6),
        "by_horizon": by_horizon,
        "basis": overall,
        "n_fallback": n_fallback,
    }


def exposure_map(account_id: str | None = None) -> dict[str, dict[str, Any]]:
    """`{code: {"exposure_pct", "basis"}}` —— 给「已经有一批持仓行、只缺真占比」的读方用。

    🔴 存在的理由:12 处 raw 列读方各有各的 SQL(带 JOIN、带筛选、带排序),
    要它们全部改成调 `active_exposure()` 拿行,等于重写它们的查询 —— 那是**在治口径的时候
    顺手改了别的东西**,风险面无谓地扩大。⇒ 它们保留自己的 SQL(只删掉 raw 占比列),
    再用本 map 补一列真占比。派生仍然只发生在 `active_exposure` 一处。
    """
    return {
        str(r["code"]): {"exposure_pct": r["exposure_pct"], "basis": r["basis"]}
        for r in active_exposure(account_id=account_id)["rows"]
    }


def exposure_pct_display(pct: float | None, basis: str | None) -> str:
    """占比的**卡面写法**:派生 → `12.3%`;回退/缺 → `12.3%?`(DEC-215 §1.3「显示 ? 并明标缺位」)。

    🔴 那个 `?` 不是装饰:回退值是**建仓意图**,它不随行情动。不标出来,
    读卡的人会把「算不出」读成「算出来就是这个数」。
    """
    if pct is None:
        return "—(算不出)"
    return f"{pct * 100:.1f}%" if basis == "derived" else f"{pct * 100:.1f}%?"


def monthly_pnl_pct() -> float | None:
    """月度浮盈百分比 · 敞口加权平均(决策 4 · 主方案附录 F)

    `Σ((current − cost) × w) / Σ(cost × w) × 100`,**w = 派生真占比**(DEC-215 §1.3)。

    🔴 **口径换过一次(2026-09-03 · PLAN 6.6)**:原 SQL 直接对 `holdings.position_size`
    raw 列加权 —— 那是**建仓意图**,永不随行情变 ⇒ 一只票涨了 30%,它在这个加权平均里的
    权重却还是买入当天的。改走 `active_exposure()` 一处收口的派生真占比。
    ⚠️ 权重缺位(cash 未录 / 缺股数)时 `basis='fallback'` 行沿用意图值 —— 与旧行为等价,
    不会因为改口径而突然算不出数(向后兼容),但整体口径已由 `active_exposure` 标记。

    返回 None:无 active holdings / 无 current_price / 分母 0
    """
    try:
        num = 0.0
        den = 0.0
        for r in active_exposure(account_id=None)["rows"]:
            w = _to_float(r.get("exposure_pct")) or 0.0
            cost = _to_float(r.get("cost_price"))
            cur_px = _to_float(r.get("current_price"))
            if w <= 0 or cost is None or cost <= 0 or cur_px is None:
                continue
            num += (cur_px - cost) * w
            den += cost * w
        if den == 0:
            return None
        return num / den * 100
    except Exception as e:  # noqa: BLE001
        logger.warning(f"holdings.monthly_pnl_pct failed · {type(e).__name__}: {e}")
        return None


# ---------- 写入 ----------


def _upsert_raw(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    cost_price: float,
    position_size: float,
    name: str | None = None,
    current_price: float | None = None,
    high_price: float | None = None,
    history_event: dict[str, Any] | None = None,
    direction: str = "long",
    short_notional: float | None = None,
    holding_horizon: str | None = None,
    quantity_shares: float | None = None,
    account_id: str = "main",
) -> None:
    """裸版本 upsert · 接受外部 conn · 不 commit · 不重试

    DEC-072 加(2026-05-18)· 供 record_decision MCP 内部 dispatch 调用时共享同一 conn 实现真原子事务
    旧 public 函数 `upsert`(下面)保留为 thin wrapper · 旧调用方(funnel_jobs / feishu/sync)0 改动

    DEC-132 Phase 2 C2c NEW(2026-06-15 ·用户Q2 拍板):
    - quantity_shares 参数(真实持股数 · 调用方提供时写 · None=不写不回算不编造)· INSERT 写 · 加仓累加
    - **WAC by shares**:加仓两侧都有真股数 → cost_price 按 quantity_shares 加权 + 累加股数;
      任一无真股数 → 维持 WAC by position_size(legacy)· quantity_shares 置 NULL(总股数不可加=诚实未知 · 待对账 SET 真值)
    - position_size(fallback 意图比例)继续累加 · **(0,1.0] 上限放宽**(DEC-132 §4.2 派生真值杠杆可 >1;
      单笔意图 ≤ 轨道 cap 由闸门15 + pydantic quantity_pct field_validator 上游 enforce 防 ×100 错位)

    DEC-078 NEW(2026-05-23 · alembic 0023):
    - direction 参数('long' 默认 · 'short' 仅 short_sell action)· INSERT 写 + ON CONFLICT 不改既有 direction
    - short_notional 参数(direction='short' 时 broker 融券负债 · long 时 None)
    - **WAC 聚合 SQL 改造**:多次 buy/add 同 stock_code 时 · cost_price 按 position_size 加权累加
      旧 latest-only:cost_price = EXCLUDED.cost_price(5/19 + 5/23 华工 → 只剩 5/23 N · Gap 3 根因)
      新 WAC:cost = (old_cost*old_pos + new_cost*new_pos)/(old_pos+new_pos)
             position = old_pos + new_pos
      · capital_agnostic 简化(不引入 shares 列 · 红线 2)· cost_basis_history 仍 audit trail
    - direction 字段 ON CONFLICT 不动(防意外切方向 · short_sell business rule 已拦)
    - short_notional ON CONFLICT 用 EXCLUDED(新值覆盖旧值 · short 加仓时刷新负债)
    """
    if cost_price <= 0:
        raise ValueError(f"cost_price must be > 0 · got {cost_price}")
    # DEC-132 C2c · 撤 position_size > 1.0 硬上限(派生真值杠杆下可 >1 · §4.2)·
    # 单笔意图 ≤ 轨道 cap 由闸门15 + pydantic quantity_pct field_validator 上游 enforce(防 ×100 错位)
    if position_size <= 0:
        raise ValueError(f"position_size must be > 0 · got {position_size}")
    if direction not in ("long", "short"):
        raise ValueError(f"direction must be 'long' or 'short' · got {direction!r}")
    # DEC-128 · 轨道标签校验(对齐 ck_holdings_holding_horizon · 0076)
    if holding_horizon is not None and holding_horizon not in ("core", "swing", "t1"):
        raise ValueError(f"holding_horizon must be core/swing/t1 or None · got {holding_horizon!r}")
    # DEC-132 C2c · 真股数若提供必 > 0(0/负无意义 · None 沿 fallback)
    if quantity_shares is not None and quantity_shares <= 0:
        raise ValueError(f"quantity_shares must be > 0 or None · got {quantity_shares}")

    # DEC-074(2026-05-20)· last_buy_date = today_cn() · T+1 check 用
    # buy/add upsert 时刷新 · 行情同步(record_high_for_code)不动 · 防 last_updated_at 噪音
    today = today_cn()

    # DEC-078 NEW(2026-05-23)· WAC 仅适用 active 持仓(同方向加仓)
    # 已 closed 行 reactivate 时 = 重新建仓 · 旧 cost / position 已实现 P&L · latest-only
    # (旧 cost_basis_history 已是已平 audit · 重新建仓 reset history 不 append)
    # CASE-WHEN closed_at IS NOT NULL THEN EXCLUDED ELSE WAC
    params: dict[str, Any]
    if history_event is None:
        sql = """
            INSERT INTO holdings (account_id, code, name, cost_price, current_price, high_price,
                                  intent_pct, quantity_shares, cost_basis_history, last_buy_date,
                                  direction, short_notional, holding_horizon)
            VALUES (%(account_id)s, %(code)s,
                    -- 🔴 DEC-204 · 调用方没传名字就**机械兜底查 `stocks.name`**(2026-08-30)
                    -- 病:3 只 active 持仓 `holdings.name` 全 NULL,而铁律 12 要求任何含
                    -- `stock_code` 的输出必带真名(chat/报告/卡面同为闸门 12 的对偶要求)。
                    -- 多数读方会另查 `stocks.name` 兜底 ⇒ **这是个沉默的坑**:它平时看不见,
                    -- 只在某个没兜底的读方那里变成一行「代码没有名字」。
                    -- 治法放写口不放调用方:靠每个调用方记得传 = 铁律 43.2 说的必漏形态。
                    COALESCE(%(name)s, (SELECT s.name FROM stocks s WHERE s.code = %(code)s)),
                    %(cost_price)s, %(current_price)s, %(high_price)s,
                    %(position_size)s, %(quantity_shares)s, %(history)s::jsonb, %(last_buy_date)s,
                    %(direction)s, %(short_notional)s, %(holding_horizon)s)
            ON CONFLICT (account_id, code) DO UPDATE SET
                name = COALESCE(EXCLUDED.name, holdings.name),
                cost_price = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN EXCLUDED.cost_price
                    -- DEC-132 C2c · WAC by shares(加仓两侧都有真股数时优先 · 真股数加权才精确)
                    WHEN holdings.quantity_shares IS NOT NULL AND EXCLUDED.quantity_shares IS NOT NULL
                         AND holdings.quantity_shares + EXCLUDED.quantity_shares > 0
                    THEN (holdings.cost_price * holdings.quantity_shares
                          + EXCLUDED.cost_price * EXCLUDED.quantity_shares)
                         / (holdings.quantity_shares + EXCLUDED.quantity_shares)
                    WHEN holdings.intent_pct + EXCLUDED.intent_pct <= 0 THEN EXCLUDED.cost_price
                    ELSE (holdings.cost_price * holdings.intent_pct
                          + EXCLUDED.cost_price * EXCLUDED.intent_pct)
                         / NULLIF(holdings.intent_pct + EXCLUDED.intent_pct, 0)
                END,
                current_price = COALESCE(EXCLUDED.current_price, holdings.current_price),
                high_price = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN EXCLUDED.high_price
                    ELSE COALESCE(EXCLUDED.high_price, holdings.high_price)
                END,
                intent_pct = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN EXCLUDED.intent_pct
                    ELSE holdings.intent_pct + EXCLUDED.intent_pct
                END,
                -- DEC-132 C2c · 真股数累加(两侧都有→加 · 任一未知→NULL 诚实不编造 · reactivate→新值)
                quantity_shares = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN EXCLUDED.quantity_shares
                    WHEN holdings.quantity_shares IS NOT NULL AND EXCLUDED.quantity_shares IS NOT NULL
                    THEN holdings.quantity_shares + EXCLUDED.quantity_shares
                    ELSE NULL
                END,
                cost_basis_history = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN EXCLUDED.cost_basis_history
                    ELSE holdings.cost_basis_history
                END,
                last_updated_at = now(),
                last_buy_date = EXCLUDED.last_buy_date,
                direction = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN EXCLUDED.direction
                    ELSE holdings.direction
                END,
                short_notional = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN EXCLUDED.short_notional
                    ELSE COALESCE(EXCLUDED.short_notional, holdings.short_notional)
                END,
                holding_horizon = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN EXCLUDED.holding_horizon
                    ELSE COALESCE(EXCLUDED.holding_horizon, holdings.holding_horizon)
                END,
                -- ⚠️ DEC-173 ISSUE-G · 清仓后重开 = **新周期**:序号 +1、起点重置、
                -- 账本三列归零(旧周期已由 _close_raw 归档进 holding_cycles · 不擦不丢)
                cycle_seq = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN holdings.cycle_seq + 1
                    ELSE holdings.cycle_seq
                END,
                cycle_opened_at = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN now()
                    ELSE COALESCE(holdings.cycle_opened_at, holdings.first_added_at)
                END,
                total_invested = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN 0 ELSE holdings.total_invested
                END,
                total_recovered = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN 0 ELSE holdings.total_recovered
                END,
                realized_pnl = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN 0 ELSE holdings.realized_pnl
                END,
                ledger_gap_n = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN 0 ELSE holdings.ledger_gap_n
                END,
                closed_at = NULL
        """
        params = {
            "code": code,
            "name": name,
            "cost_price": cost_price,
            "current_price": current_price,
            "high_price": high_price,
            "position_size": position_size,
            "quantity_shares": quantity_shares,
            "history": "[]",
            "last_buy_date": today,
            "direction": direction,
            "short_notional": short_notional,
            "holding_horizon": holding_horizon,
            "account_id": account_id,
        }
    else:
        import json

        ev_json = json.dumps(history_event, ensure_ascii=False)
        sql = """
            INSERT INTO holdings (account_id, code, name, cost_price, current_price, high_price,
                                  intent_pct, quantity_shares, cost_basis_history, last_buy_date,
                                  direction, short_notional, holding_horizon)
            VALUES (%(account_id)s, %(code)s,
                    -- 🔴 DEC-204 · 调用方没传名字就**机械兜底查 `stocks.name`**(2026-08-30)
                    -- 病:3 只 active 持仓 `holdings.name` 全 NULL,而铁律 12 要求任何含
                    -- `stock_code` 的输出必带真名(chat/报告/卡面同为闸门 12 的对偶要求)。
                    -- 多数读方会另查 `stocks.name` 兜底 ⇒ **这是个沉默的坑**:它平时看不见,
                    -- 只在某个没兜底的读方那里变成一行「代码没有名字」。
                    -- 治法放写口不放调用方:靠每个调用方记得传 = 铁律 43.2 说的必漏形态。
                    COALESCE(%(name)s, (SELECT s.name FROM stocks s WHERE s.code = %(code)s)),
                    %(cost_price)s, %(current_price)s, %(high_price)s,
                    %(position_size)s, %(quantity_shares)s, %(ev)s::jsonb, %(last_buy_date)s,
                    %(direction)s, %(short_notional)s, %(holding_horizon)s)
            ON CONFLICT (account_id, code) DO UPDATE SET
                name = COALESCE(EXCLUDED.name, holdings.name),
                cost_price = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN EXCLUDED.cost_price
                    -- DEC-132 C2c · WAC by shares(加仓两侧都有真股数时优先 · 真股数加权才精确)
                    WHEN holdings.quantity_shares IS NOT NULL AND EXCLUDED.quantity_shares IS NOT NULL
                         AND holdings.quantity_shares + EXCLUDED.quantity_shares > 0
                    THEN (holdings.cost_price * holdings.quantity_shares
                          + EXCLUDED.cost_price * EXCLUDED.quantity_shares)
                         / (holdings.quantity_shares + EXCLUDED.quantity_shares)
                    WHEN holdings.intent_pct + EXCLUDED.intent_pct <= 0 THEN EXCLUDED.cost_price
                    ELSE (holdings.cost_price * holdings.intent_pct
                          + EXCLUDED.cost_price * EXCLUDED.intent_pct)
                         / NULLIF(holdings.intent_pct + EXCLUDED.intent_pct, 0)
                END,
                current_price = COALESCE(EXCLUDED.current_price, holdings.current_price),
                high_price = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN EXCLUDED.high_price
                    ELSE COALESCE(EXCLUDED.high_price, holdings.high_price)
                END,
                intent_pct = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN EXCLUDED.intent_pct
                    ELSE holdings.intent_pct + EXCLUDED.intent_pct
                END,
                -- DEC-132 C2c · 真股数累加(两侧都有→加 · 任一未知→NULL 诚实不编造 · reactivate→新值)
                quantity_shares = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN EXCLUDED.quantity_shares
                    WHEN holdings.quantity_shares IS NOT NULL AND EXCLUDED.quantity_shares IS NOT NULL
                    THEN holdings.quantity_shares + EXCLUDED.quantity_shares
                    ELSE NULL
                END,
                cost_basis_history = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN %(ev)s::jsonb
                    ELSE holdings.cost_basis_history || %(ev)s::jsonb
                END,
                last_updated_at = now(),
                last_buy_date = EXCLUDED.last_buy_date,
                direction = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN EXCLUDED.direction
                    ELSE holdings.direction
                END,
                short_notional = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN EXCLUDED.short_notional
                    ELSE COALESCE(EXCLUDED.short_notional, holdings.short_notional)
                END,
                holding_horizon = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN EXCLUDED.holding_horizon
                    ELSE COALESCE(EXCLUDED.holding_horizon, holdings.holding_horizon)
                END,
                -- ⚠️ DEC-173 ISSUE-G · 清仓后重开 = **新周期**:序号 +1、起点重置、
                -- 账本三列归零(旧周期已由 _close_raw 归档进 holding_cycles · 不擦不丢)
                cycle_seq = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN holdings.cycle_seq + 1
                    ELSE holdings.cycle_seq
                END,
                cycle_opened_at = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN now()
                    ELSE COALESCE(holdings.cycle_opened_at, holdings.first_added_at)
                END,
                total_invested = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN 0 ELSE holdings.total_invested
                END,
                total_recovered = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN 0 ELSE holdings.total_recovered
                END,
                realized_pnl = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN 0 ELSE holdings.realized_pnl
                END,
                ledger_gap_n = CASE
                    WHEN holdings.closed_at IS NOT NULL THEN 0 ELSE holdings.ledger_gap_n
                END,
                closed_at = NULL
        """
        params = {
            "code": code,
            "name": name,
            "cost_price": cost_price,
            "current_price": current_price,
            "high_price": high_price,
            "position_size": position_size,
            "quantity_shares": quantity_shares,
            "ev": "[" + ev_json + "]",
            "last_buy_date": today,
            "direction": direction,
            "short_notional": short_notional,
            "holding_horizon": holding_horizon,
            "account_id": account_id,
        }
    conn.execute(sql, params)
    # ⚠️ DEC-173 ISSUE-D · 买入侧入账(必须在 upsert 之后:INSERT 分支要先有行才 UPDATE 得到)
    # cycle_opened_at 首次建仓补写(INSERT 分支无 ON CONFLICT · 上面的 CASE 够不着)
    conn.execute(
        "UPDATE holdings SET cycle_opened_at = COALESCE(cycle_opened_at, first_added_at) "
        "WHERE code = %s AND account_id = %s AND closed_at IS NULL",
        (code, account_id),
    )
    # 🔴 2026-10-09 · DEC-211 §1.2「兑现承诺挂持仓」:0207 加了 holdings.realize_* 三列却**没有写方**
    #   (28 行全空)⇒ 待裁队列「兑现单键已锁无上行腿」过了兑现期限仍报。买入成交对应的决策若带兑现两问,
    #   就把它挂到持仓上;决策没有就保留原值(加仓不清旧承诺)。所有买入写口都经这里(一处修)。
    _dec_id = (history_event or {}).get("decision_id")
    if _dec_id:
        conn.execute(
            "UPDATE holdings h SET "
            "  realize_window_td = COALESCE(d.realize_window_td, h.realize_window_td), "
            "  realize_basis = COALESCE(d.realize_basis, h.realize_basis), "
            "  realize_deadline = COALESCE(d.realize_deadline, h.realize_deadline) "
            "FROM decisions d "
            "WHERE d.decision_id::text = %s AND h.code = %s AND h.account_id = %s "
            "  AND h.closed_at IS NULL",
            (str(_dec_id), code, account_id),
        )
    _ledger_apply_buy(
        conn, code=code, account_id=account_id, price=cost_price, shares=quantity_shares
    )


@transactional(operation="holdings_upsert")
def upsert(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    cost_price: float,
    position_size: float,
    name: str | None = None,
    current_price: float | None = None,
    high_price: float | None = None,
    history_event: dict[str, Any] | None = None,
    direction: str = "long",
    short_notional: float | None = None,
    quantity_shares: float | None = None,
    account_id: str = "main",
) -> None:
    """新增 / 更新一条持仓 · 加仓走 cost_basis_history append + WAC 聚合 cost_price + 累加 position_size

    加仓示例:
        upsert(code="600519", cost_price=N, position_size=N,
               name="某股",
               history_event={"date":"2026-04-26","action":"buy","qty":100,"price":1700.5})

    DEC-078 NEW(2026-05-23 · WAC 聚合 + direction 参数 + short_notional)
    · 加仓 cost_price = WAC by position_size · position_size 累加
    · cost_basis_history 仍 audit trail
    · direction='short' 走融券开空 · short_notional 填 broker 融券负债
    · 减仓走 reduce / phantom_purge / close 各 helper · 本函数不处理减仓

    DEC-072(2026-05-18)· thin wrapper · 装饰器自拿 conn 自 commit · 内部调 _upsert_raw
    """
    _upsert_raw(
        conn,
        code=code,
        cost_price=cost_price,
        position_size=position_size,
        name=name,
        current_price=current_price,
        high_price=high_price,
        history_event=history_event,
        direction=direction,
        short_notional=short_notional,
        quantity_shares=quantity_shares,
        account_id=account_id,
    )


@transactional(operation="holdings_record_high")
def record_high_for_code(
    conn: psycopg.Connection[Any],
    code: str,
    current_price: float,
    day_high: float | None = None,
) -> None:
    """单股 · 写 current_price + high_price = max(high, current[, 当日最高])

    SQL 用 GREATEST 单语句完成(防 read/write 竞态)
    若 code 不在 holdings 表(已清仓或从未持有)· UPDATE 0 行 · 不抛

    `day_high`(2026-10-11 补):盘中每 15 分钟只采一次现价 ⇒ 两次采样之间冲出的盘中高点漏掉
    (10-09 实证:XXXXXX 记 N / 真 N · XXXXXX 记 N / 真 N)。传了就并进峰值 ——
    **但只在持仓周期开始日早于今天时**:入场当天的日内高点可能在成交之前,不属于本周期浮盈峰值
    (与 R1 `profit_guard`「入场日只认成交后」同口径);那天只认采样现价。
    """
    if current_price <= 0:
        return  # 防无效价 · 不抛(数据缺时静默)
    sql = """
        UPDATE holdings
        SET current_price = %(p)s,
            high_price = GREATEST(
                COALESCE(high_price, 0),
                %(p)s,
                CASE
                    WHEN CAST(%(h)s AS numeric) IS NOT NULL
                     AND (COALESCE(cycle_opened_at, first_added_at) AT TIME ZONE 'Asia/Shanghai')::date
                         < (now() AT TIME ZONE 'Asia/Shanghai')::date
                    THEN CAST(%(h)s AS numeric)
                    ELSE 0
                END
            ),
            last_updated_at = now()
        WHERE code = %(code)s AND closed_at IS NULL
    """
    h = day_high if day_high is not None and day_high > 0 else None
    conn.execute(sql, {"code": code, "p": current_price, "h": h})


def _close_raw(
    conn: psycopg.Connection[Any],
    code: str,
    account_id: str = "main",
    *,
    price: float | None = None,
    history_event: dict[str, Any] | None = None,
) -> None:
    """裸版本 close · 接受外部 conn · 不 commit · 不重试

    DEC-072 加(2026-05-18)· 供 record_decision MCP 内部 dispatch 调用时共享同一 conn 实现真原子事务
    旧 public 函数 `close`(下面)保留为 thin wrapper · 旧调用方 0 改动
    DEC-132 Phase 1(2026-06-15)· account_id 维度(默认 main · 按账户平仓)

    ⚠️ DEC-173(2026-08-08)· 清仓 = 一个持仓周期的终点,本函数因此多做三件事(全部可选参数
    驱动 · **不传 price 的旧调用方行为不变**,只是账本记一次 gap):
      ① 卖出侧入账(realized_pnl / total_recovered · ISSUE-D)
      ② `cost_basis_history` 补一条清仓流水**带真股数**(ISSUE-D 修法⑥:卖出侧历来无股数,
         只能靠 cash_ledger 除法反推,遇滑点/分笔即失准)
      ③ **归档整个周期**进 holding_cycles(ISSUE-G:原来是重开时擦写,整段历史蒸发)
    三件事都必须在置 closed_at **之前**做(之后读不到 active 行)。
    """
    import json

    snap = _read_position_for_ledger(conn, code, account_id)
    if snap is not None:
        sold = _to_float(snap.get("quantity_shares"))
        led = _ledger_apply_sell(
            conn,
            code=code,
            account_id=account_id,
            price=price,
            shares=sold,
            cost_price=_to_float(snap.get("cost_price")),
            direction=str(snap.get("direction") or "long"),
        )
        if history_event is not None:
            ev = {**history_event, "quantity_shares": led.get("shares")}
            if led.get("realized") is not None:
                ev["realized_pnl"] = led["realized"]
            conn.execute(
                "UPDATE holdings SET cost_basis_history = cost_basis_history || %s::jsonb "
                "WHERE code = %s AND account_id = %s AND closed_at IS NULL",
                ("[" + json.dumps(ev, ensure_ascii=False) + "]", code, account_id),
            )
        _archive_cycle_raw(conn, code=code, account_id=account_id, note="清仓归档(DEC-173 ISSUE-G)")
    conn.execute(
        "UPDATE holdings SET closed_at = now() "
        "WHERE code = %s AND account_id = %s AND closed_at IS NULL",
        (code, account_id),
    )


@transactional(operation="holdings_close")
def close(conn: psycopg.Connection[Any], code: str, account_id: str = "main") -> None:
    """软删 · closed_at = now() · 不删行(保历史)

    DEC-072(2026-05-18)· thin wrapper · 装饰器自拿 conn 自 commit · 内部调 _close_raw
    """
    _close_raw(conn, code, account_id)


# ---------- DEC-078 NEW(2026-05-23)· partial reduce + phantom_purge helpers ----------


def _reduce_raw(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    reduce_pct: float,
    history_event: dict[str, Any],
    account_id: str = "main",
) -> None:
    """裸版本 partial reduce · position_size *= (1 - reduce_pct) · cost_price 不变(WAC by design)

    DEC-078 NEW(2026-05-23 · Gap 1 治本 · cover_partial / trim partial 共用)

    钦定:
    - reduce_pct ∈ (0, 1) · 减仓比例(0.5 = 减半)· >= 1.0 调用方应走 _close_raw
    - cost_price 不变 · WAC 真核:减仓不动 cost(剩下仓位 cost basis 不变)
    - DEC-132 C2c · quantity_shares 同步按 (1-pct) 缩(真股数减仓 · NULL 自动保持 NULL)
    - ⚠️ cost_basis_history append reduce 事件 · **qty_pct 单位统一钦定(2026-07-05
      统一修改批 ·用户授权)= 负的权益绝对占比**(-(OLD.position_size × reduce_pct) ·
      SQL 内用 OLD 行值现场覆写调用方传值 · 单点治三套约定混存[buy=权益占比 /
      旧 dispatch=持仓相对 / E3③=绝对]→ sum(qty_pct) 数学成立 · purge/void 重算不再错平)
    - last_updated_at 刷 · last_buy_date 不动(reduce 不算 buy)

    域:仅 active(closed_at IS NULL) holdings · UPDATE 0 行不抛
    """
    if not (0 < reduce_pct < 1.0):
        raise ValueError(
            f"reduce_pct must be in (0, 1) · got {reduce_pct} · "
            f"减 100% 调用方应走 _close_raw · 减 0 无意义"
        )

    import json

    # ⚠️ DEC-173 ISSUE-D · 卖出侧入账必须在仓位变更**之前**(cost_price 是「卖出时 WAC」·
    # quantity_shares 变了就算不出卖了多少股)。卖出股数按与下方 SQL **完全同一个公式**
    # 推导:新股数 = ROUND(旧×(1−pct)) ⇒ 卖出 = 旧 − 新(不用 旧×pct,避免与 ROUND 差一股)。
    snap = _read_position_for_ledger(conn, code, account_id)
    sold_shares: float | None = None
    ledger: dict[str, Any] = {}
    if snap is not None:
        old_shares = _to_float(snap.get("quantity_shares"))
        if old_shares is not None:
            sold_shares = float(old_shares) - float(round(old_shares * (1 - reduce_pct)))
            if old_shares > 0 and 0 < sold_shares < old_shares:
                _reduce_by_shares_raw(
                    conn,
                    code=code,
                    sold_shares=sold_shares,
                    history_event=history_event,
                    account_id=account_id,
                    intent_frac=reduce_pct,
                )
                return
        ledger = _ledger_apply_sell(
            conn,
            code=code,
            account_id=account_id,
            price=_to_float(history_event.get("price")),
            shares=sold_shares,
            cost_price=_to_float(snap.get("cost_price")),
            direction=str(snap.get("direction") or "long"),
        )
    # DEC-173 ISSUE-D 修法⑥ · 卖出侧 history 补真股数 + 本笔已实现盈亏(原来全缺,
    # 只能靠 cash_ledger delta ÷ 成交价反推,遇滑点/分笔即失准)
    ev: dict[str, Any] = {**history_event, "quantity_shares": ledger.get("shares")}
    if ledger.get("realized") is not None:
        ev["realized_pnl"] = ledger["realized"]
    ev_json = json.dumps(ev, ensure_ascii=False)
    sql = """
        UPDATE holdings SET
            intent_pct = intent_pct * (1 - %(pct)s),
            quantity_shares = ROUND(quantity_shares * (1 - %(pct)s)),
            cost_basis_history = cost_basis_history || jsonb_set(
                %(ev)s::jsonb, '{0,qty_pct}',
                to_jsonb(round((-intent_pct * %(pct)s)::numeric, 6))
            ),
            last_updated_at = now()
        WHERE code = %(code)s AND account_id = %(account_id)s AND closed_at IS NULL
    """
    conn.execute(
        sql,
        {"code": code, "pct": reduce_pct, "ev": "[" + ev_json + "]", "account_id": account_id},
    )


def _reduce_by_shares_raw(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    sold_shares: float,
    history_event: dict[str, Any],
    account_id: str = "main",
    intent_frac: float | None = None,
) -> dict[str, Any]:
    """按**真实卖出股数**部分减仓(2026-09-16 · XXXXXX 卖出登记事故治本 · 股数为主、比例派生).

    为什么要有这一条:此前减仓只收 `reduce_pct`,而这个比例的口径按 action 变(买入 = 权益占比 /
    减仓 = 占持仓比例)、按年代变(台账三代约定),每一次「股数 → 比例」都由 LLM 在调用现场换算。
    XXXXXX 2026-09-16 卖 N 股被按「权重差 N」传参,工具按「占持仓 N」结算成 N 股。
    券商成交单上的**股数**才是事实,比例是派生量 —— 本函数把这个方向钉死。

    钦定:
    - `sold_shares` ∈ (0, 持股) · 卖光走 `_close_raw`(调用方判)· 持仓无真股数 ⇒ ValueError
      (那种仓位只能走 `_reduce_raw` 的比例路径)
    - `intent_frac`:intent_pct 的缩放比例;缺省 = sold/held。`_reduce_raw` 委托进来时传原 pct,
      保证「比例路径」的 intent 结果与改前逐位相同(修的是股数来源,不是换算法)
    - cost_price 不动(WAC · 卖出不改成本)· 卖出侧入账在仓位变更**之前**(卖出时 WAC)
    - 流水 entry 带 `quantity_shares` = 卖出股数(正数)+ `realized_pnl`;`qty_pct` 由 SQL 现场
      覆写为 −(intent_pct × 缩放)(2026-07-05 统一口径 · 与 `_reduce_raw` 同形)
    返回 {shares_before, shares_after, sold, reduce_frac, realized, recovered}。
    """
    import json

    snap = _read_position_for_ledger(conn, code, account_id)
    if snap is None:
        raise ValueError(f"reduce_by_shares · code={code} 未在 active holdings")
    old = _to_float(snap.get("quantity_shares"))
    if old is None or old <= 0:
        raise ValueError(
            f"reduce_by_shares · code={code} 持仓无真股数(quantity_shares={old})· "
            "不能按股数减仓 —— 先 set 真股数对账,或走比例路径 _reduce_raw"
        )
    sold = float(sold_shares)
    if not (0 < sold < old):
        raise ValueError(
            f"reduce_by_shares · sold_shares 必须在 (0, 持股 {old:g}) 之间 · got {sold:g} · "
            "卖光请走 _close_raw"
        )
    frac = sold / old
    scale = float(intent_frac) if intent_frac is not None else frac
    if not (0 < scale < 1.0):
        raise ValueError(f"reduce_by_shares · intent_frac must be in (0, 1) · got {scale}")
    ledger = _ledger_apply_sell(
        conn,
        code=code,
        account_id=account_id,
        price=_to_float(history_event.get("price")),
        shares=sold,
        cost_price=_to_float(snap.get("cost_price")),
        direction=str(snap.get("direction") or "long"),
    )
    ev: dict[str, Any] = {**history_event, "quantity_shares": sold}
    if ledger.get("realized") is not None:
        ev["realized_pnl"] = ledger["realized"]
    sql = """
        UPDATE holdings SET
            intent_pct = intent_pct * (1 - %(scale)s),
            quantity_shares = quantity_shares - %(sold)s,
            cost_basis_history = cost_basis_history || jsonb_set(
                %(ev)s::jsonb, '{0,qty_pct}',
                to_jsonb(round((-intent_pct * %(scale)s)::numeric, 6))
            ),
            last_updated_at = now()
        WHERE code = %(code)s AND account_id = %(account_id)s AND closed_at IS NULL
    """
    conn.execute(
        sql,
        {
            "code": code,
            "sold": sold,
            "scale": scale,
            "ev": "[" + json.dumps(ev, ensure_ascii=False) + "]",
            "account_id": account_id,
        },
    )
    return {
        "shares_before": old,
        "shares_after": old - sold,
        "sold": sold,
        "reduce_frac": frac,
        "realized": ledger.get("realized"),
        "recovered": ledger.get("recovered"),
    }


def _unreduce_raw(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    account_id: str,
    decision_id: str,
    purge_decision_id: str,
) -> dict[str, Any]:
    """撤销一笔**减仓**成交(`void_execution` 减仓分支 · 2026-09-16 治本)· **精确逆运算,不是重算**.

    病史:减仓冲正此前复用买入用的 `_phantom_purge_raw`,它把被删 entry 的 `quantity_shares`
    **减**掉 —— 而减仓 entry 的股数是「卖出 423 股」,删掉它应当**加回** 423;同一内核还按
    buy-only 口径覆写 cost_price(235.96 → 264.08)并把 realized / total_recovered 标成缺口。
    XXXXXX 2026-09-16:5081 − 423 = 4658,库里既不是成交前也不是成交后。

    减仓的逆运算就在被删的那条 entry 里:
    - `quantity_shares` += entry.quantity_shares(卖出股数)
    - `intent_pct` += |entry.qty_pct|(统一口径 = 负的权益绝对占比)
    - `realized_pnl` −= (price − cost_price) × 股数(cost_price 不随卖出变,现值就是卖出时 WAC)
    - `total_recovered` −= price × 股数
    - `cost_price` **不动**
    成立条件(任一不成立 ⇒ ValueError 走人工,不给一个看着对的错数):
    entry 在台账 · 是卖出侧 · 带股数 · 其后**没有建仓 entry**(后续买入的 WAC 已按减仓后的股数
    加权,撤销会改它们的 WAC,那才是「结构性重算」)。
    返回 {restored_shares, shares_before, shares_after, exact, notes}。
    """
    import json

    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT cost_basis_history, quantity_shares, intent_pct, cost_price, direction "
            "FROM holdings WHERE code = %s AND account_id = %s AND closed_at IS NULL",
            (code, account_id),
        )
        row = cur.fetchone()
    if row is None:
        raise ValueError(
            f"unreduce · code={code} 未在 active holdings(该笔减仓若已把仓位卖光,请人工处理)"
        )
    history: list[dict[str, Any]] = list(row.get("cost_basis_history") or [])
    idxs = [
        i
        for i, e in enumerate(history)
        if isinstance(e, dict)
        and e.get("decision_id") == decision_id
        and _history_action(e) not in _META_HISTORY_ACTIONS
    ]
    if not idxs:
        raise ValueError(
            f"unreduce · decision_id={decision_id} 不在 holdings.cost_basis_history"
            f"(code={code} · {len(history)} entries)"
        )
    if len(idxs) > 1:
        raise ValueError(
            f"unreduce · decision_id={decision_id} 对应 {len(idxs)} 条 entry · 请人工处理"
        )
    i = idxs[0]
    entry = history[i]
    if is_opening_entry(entry):
        raise ValueError(
            f"unreduce · decision_id={decision_id} 那条 entry 是建仓侧(action={entry.get('action')})· "
            "不是减仓 · 走 phantom_purge"
        )
    sold = _to_float(entry.get("quantity_shares"))
    if sold is None or sold <= 0:
        raise ValueError(
            "unreduce · 该减仓 entry 无股数(DEC-173 之前的旧 trim)· 精确逆运算不成立 · 请人工重算"
        )
    later_opening = [
        x
        for x in history[i + 1 :]
        if isinstance(x, dict)
        and _history_action(x) not in _META_HISTORY_ACTIONS
        and is_opening_entry(x)
    ]
    if later_opening:
        raise ValueError(
            f"unreduce · 该减仓之后又有 {len(later_opening)} 条建仓 entry,其 WAC 已按减仓后的股数加权 · "
            "撤销会改它们的成本 = 结构性重算 · 请人工处理"
        )
    cur_shares = _to_float(row.get("quantity_shares"))
    if cur_shares is None:
        raise ValueError("unreduce · 持仓现值无股数 · 无法加回")
    notes: list[str] = []
    qty_pct = _to_float(entry.get("qty_pct"))
    intent_delta = abs(qty_pct) if qty_pct is not None else 0.0
    if qty_pct is None:
        notes.append("entry 无 qty_pct · intent_pct 未复原")
    price = _to_float(entry.get("price"))
    cost = _to_float(row.get("cost_price"))
    exact = price is not None and price > 0 and cost is not None
    realized_back = 0.0
    recovered_back = 0.0
    if price is not None and cost is not None and exact:
        direction = str(row.get("direction") or "long")
        realized_back = (cost - price) * sold if direction == "short" else (price - cost) * sold
        recovered_back = price * sold
    else:
        notes.append(
            "entry 缺 price 或持仓缺 cost_price · realized_pnl / total_recovered 未回退(记 gap)"
        )
    meta: dict[str, Any] = {
        "date": today_cn().isoformat(),
        # 复用既有 meta action:所有读方都已跳过它(见 _META_HISTORY_ACTIONS / 0216 视图)
        "action": "phantom_purge",
        "kind": "void_reduce",
        "phantom_decision_id": decision_id,
        "decision_id": purge_decision_id,
        "restored_shares": sold,
    }
    new_history = [x for j, x in enumerate(history) if j != i] + [meta]
    conn.execute(
        """
        UPDATE holdings SET
            quantity_shares = quantity_shares + %(sold)s,
            intent_pct = intent_pct + %(idelta)s,
            realized_pnl = realized_pnl - %(realized)s,
            total_recovered = total_recovered - %(recovered)s,
            cost_basis_history = %(hist)s::jsonb,
            last_updated_at = now()
        WHERE code = %(code)s AND account_id = %(account_id)s AND closed_at IS NULL
        """,
        {
            "sold": sold,
            "idelta": intent_delta,
            "realized": realized_back,
            "recovered": recovered_back,
            "hist": json.dumps(new_history, ensure_ascii=False),
            "code": code,
            "account_id": account_id,
        },
    )
    return {
        "restored_shares": sold,
        "shares_before": cur_shares,
        "shares_after": cur_shares + sold,
        "exact": exact,
        "notes": notes,
    }


def _unclose_raw(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    account_id: str,
    decision_id: str,
    purge_decision_id: str,
) -> dict[str, Any]:
    """撤销一笔**清仓**成交(`void_execution` 卖出分支 · 台账 #1133 / #1126 · 2026-11-11)· 精确逆运算.

    病史(XXXXXX · 11-06):卖出冲正原先只把 `closed_at` 置回 NULL —— **那笔清仓的 history 条目留在原地**,
    `total_recovered` / `realized_pnl` 也没退。随后按 N 股重报 ⇒ `_close_raw` 再追加一条同款条目、再加一次回笼与
    已实现 ⇒ 同一笔清仓在账上**两次**:NAV 起点账本(`load_day_book`)按两笔卖出倒推起点持股 N 股 ⇒ 11-06 日收益
    −8.75%(权益曲线 −5.46%);出场质量按批次尺两行;影子做T 执行差两行;归档周期 realized −157.7 万(真值 −100.7 万)。

    逆运算就在那条清仓条目里(`_close_raw` 写的:股数 = 清仓时全部持股 · 带 `realized_pnl`):
    - 从 history 移除该条目,追加 `phantom_purge` 元事件留痕(`kind='void_close'` · 读方一律跳过)
    - `total_recovered` −= 价 × 股数 · `realized_pnl` −= 条目里的 `realized_pnl`(缺则 (价 − cost_price) × 股数)
    - `closed_at` → NULL(股数 / 成本 / intent 在 `_close_raw` 里本来就没动)
    成立条件:closed 行在 · 该决策的清仓条目恰好是**最后一条成交条目**(清仓之后不可能再有成交)· 带股数与价。
    任一不成立 ⇒ 只重开不动账(= 改前行为)并返 `exact=False`(调用方走当场重放 / 记缺口)。
    返回 {exact, reopened, restored_shares, notes}。
    """
    import json

    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT cost_basis_history, cost_price, direction FROM holdings "
            "WHERE code = %s AND account_id = %s AND closed_at IS NOT NULL",
            (code, account_id),
        )
        row = cur.fetchone()
    if row is None:
        return {
            "exact": False,
            "reopened": False,
            "restored_shares": None,
            "notes": ["无 closed 行"],
        }
    history: list[dict[str, Any]] = list(row.get("cost_basis_history") or [])
    trade_idx = [
        i
        for i, e in enumerate(history)
        if isinstance(e, dict) and _history_action(e) not in _META_HISTORY_ACTIONS
    ]
    notes: list[str] = []
    exact = False
    entry: dict[str, Any] | None = None
    same_did = [i for i in trade_idx if history[i].get("decision_id") == decision_id]
    last = history[trade_idx[-1]] if trade_idx else None
    last_did = str(last.get("decision_id") or "") if last else ""
    # 🔴 第三轮评审(2026-11-11):这笔清仓**之后**还有别的成交(同周期里它不是最后一条 · 或它在更早的周期、这一行最近一次
    #   清仓是另一决策的)⇒ 重开 = 让一个已经被后来的成交清掉的仓凭空重现,写口随后还会按当前 cycle_seq 删掉后一次清仓的归档。
    #   ⇒ **拒收**:不重开、不动账、不删归档(调用方整笔冲正回滚)· 人工 / 修复脚本处理。
    refuse_why: str | None = None
    if same_did and last_did != decision_id:
        refuse_why = (
            f"这笔之后还有别的成交(最后一条成交是决策 {last_did[:8] or '?'})"
            " · 不能直接重开 · 需人工 / 修复脚本处理"
        )
    elif not same_did and last is not None and last_did and not is_opening_entry(last):
        refuse_why = (
            f"这一行最近一次清仓是另一决策 {last_did[:8]} 的(这笔清仓在更早的周期 · 之后又建仓再清仓)"
            " · 不能直接重开 · 需人工 / 修复脚本处理"
        )
    if refuse_why is not None:
        return {
            "exact": False,
            "reopened": False,
            "refused": True,
            "restored_shares": None,
            "notes": [refuse_why],
        }
    if len(same_did) > 1:
        notes.append(
            f"该决策在台账里有 {len(same_did)} 条成交条目(被冲正过的旧条目没清)⇒ 不做逆运算 · "
            "先跑 scripts/repair_voided_fill_ledger.py"
        )
    elif trade_idx and history[trade_idx[-1]].get("decision_id") == decision_id:
        entry = history[trade_idx[-1]]
        if is_opening_entry(entry):
            notes.append("最后一条成交条目是建仓侧 ⇒ 不是这笔清仓")
            entry = None
    else:
        # 只剩这一种:台账里没有能对上的成交条目、最后一条也不是别的决策的清仓(DEC-173 之前的旧清仓没写流水)⇒ 照旧只重开
        notes.append("该决策的清仓条目不在台账(旧形态)⇒ 只重开不动账")
    sold = _to_float(entry.get("quantity_shares")) if entry else None
    price = _to_float(entry.get("price")) if entry else None
    if entry is not None and sold and sold > 0 and price and price > 0:
        # 优先按 cost_price 现算:清仓不动 cost_price ⇒ 它就是卖出时 WAC,与 `_ledger_apply_sell` 加进去的那个数逐位相同
        # (条目里的 `realized_pnl` 是两位小数的回执值 · 只作 cost_price 缺时的兜底)
        realized_back: float | None = None
        cost = _to_float(row.get("cost_price"))
        if cost is not None:
            direction = str(row.get("direction") or "long")
            realized_back = (cost - price) * sold if direction == "short" else (price - cost) * sold
        else:
            realized_back = _to_float(entry.get("realized_pnl"))
        if realized_back is not None:
            exact = True
            i = trade_idx[-1]
            meta: dict[str, Any] = {
                "date": today_cn().isoformat(),
                "action": "phantom_purge",
                "kind": "void_close",
                "phantom_decision_id": decision_id,
                "decision_id": purge_decision_id,
                "restored_shares": sold,
            }
            new_history = [x for j, x in enumerate(history) if j != i] + [meta]
            conn.execute(
                """
                UPDATE holdings SET closed_at = NULL,
                    total_recovered = total_recovered - %(rec)s,
                    realized_pnl = realized_pnl - %(realized)s,
                    cost_basis_history = %(hist)s::jsonb,
                    last_updated_at = now()
                WHERE code = %(code)s AND account_id = %(acct)s AND closed_at IS NOT NULL
                """,
                {
                    "rec": price * sold,
                    "realized": realized_back,
                    "hist": json.dumps(new_history, ensure_ascii=False),
                    "code": code,
                    "acct": account_id,
                },
            )
        else:
            notes.append("清仓条目无 realized_pnl 且持仓无 cost_price ⇒ 已实现退不回 · 只重开")
    elif entry is not None:
        notes.append("清仓条目缺股数或价(DEC-173 之前的形态)⇒ 只重开不动账")
    if not exact:
        conn.execute(
            "UPDATE holdings SET closed_at = NULL, last_updated_at = now() "
            "WHERE code = %s AND account_id = %s AND closed_at IS NOT NULL",
            (code, account_id),
        )
    return {
        "exact": exact,
        "reopened": True,
        "restored_shares": sold if exact else None,
        "notes": notes,
    }


def wac_after_purge(
    *,
    history: list[dict[str, Any]],
    phantom_index: int,
    current_cost: float | None,
    current_shares: float | None,
) -> tuple[float | None, str]:
    """purge 掉 `history[phantom_index]` 这条**建仓** entry 之后的 WAC(纯函数)· 返 `(cost, mode)`.

    🔴 2026-09-16(XXXXXX 冲正把成本 N 覆写成 N 的治本):加权平均成本**与买卖顺序有关**
    —— 卖出不改 WAC,但改了下一次买入时的权重(剩余股数)。「只算买入」的重算只在
    **两次建仓之间没有卖出**时才成立;对「买-卖-买」序列它一定是错的。四档,只取能精确的:

    1. `buy_only_*`:剩余 entry 里两次建仓之间无卖出 ⇒ buy-only 加权精确(有股数按股数,否则退 qty_pct)
    2. `incremental`:phantom 之后只有卖出(且都带股数)⇒ 由现值逆推
       `(C·S' − p·q) / (S' − q)`,S' = 现股数 + 其后卖出股数
    3. `replay`:剩余 entry 全部带股数与价格 ⇒ 顺序重放
    4. 都不行 ⇒ `(None, 'keep_current')`:**保持现值不覆写**(宁可留一个已知偏差的数,
       也不用一个公式上就错的数冒充真值 · DEC-173 纪律)
    `cost=None` 且 mode 为 `no_opening` ⇒ 剩余没有建仓,调用方走 close。
    """
    live_idx = [
        j
        for j, e in enumerate(history)
        if isinstance(e, dict) and _history_action(e) not in _META_HISTORY_ACTIONS
    ]
    if phantom_index not in live_idx:
        return None, "phantom_is_meta"
    phantom = history[phantom_index]
    remaining = [history[j] for j in live_idx if j != phantom_index]
    later = [history[j] for j in live_idx if j > phantom_index]
    opening = [
        e for e in remaining if is_opening_entry(e) and _to_float(e.get("price")) is not None
    ]
    if not opening:
        return None, "no_opening"

    def _sh(e: Mapping[str, Any]) -> float | None:
        v = _to_float(e.get("quantity_shares"))
        return v if v is not None and v > 0 else None

    # ① 两次建仓之间无卖出 ⇒ buy-only 精确
    last_open = max(j for j, e in enumerate(remaining) if is_opening_entry(e))
    sells_between = any(not is_opening_entry(e) for e in remaining[:last_open])
    if not sells_between:
        all_shares = all(_sh(e) is not None for e in opening)
        weights = [(_sh(e) if all_shares else _to_float(e.get("qty_pct"))) or 0.0 for e in opening]
        tot = sum(weights)
        if tot > 0:
            cost = sum(float(e["price"]) * w for e, w in zip(opening, weights, strict=True)) / tot
            return cost, ("buy_only_shares" if all_shares else "buy_only_qty_pct")
    # ② phantom 之后只有卖出且都带股数 ⇒ 由现值逆推
    q = _sh(phantom)
    p = _to_float(phantom.get("price"))
    if (
        current_cost is not None
        and current_shares is not None
        and q is not None
        and p is not None
        and all((not is_opening_entry(e)) and _sh(e) is not None for e in later)
    ):
        s_after = float(current_shares) + sum(_sh(e) or 0.0 for e in later)
        if s_after - q > 0:
            return (float(current_cost) * s_after - p * q) / (s_after - q), "incremental"
    # ③ 全史带股数与价格 ⇒ 顺序重放
    if all(_sh(e) is not None and _to_float(e.get("price")) is not None for e in remaining):
        wac = 0.0
        sh = 0.0
        for e in remaining:
            qty = _sh(e) or 0.0
            px = _to_float(e.get("price")) or 0.0
            if is_opening_entry(e):
                wac = (wac * sh + px * qty) / (sh + qty) if sh + qty > 0 else px
                sh += qty
            else:
                sh = max(0.0, sh - qty)
        if sh > 0:
            return wac, "replay"
    return None, "keep_current"


@transactional(operation="holdings_reduce")
def reduce(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    reduce_pct: float,
    history_event: dict[str, Any],
    account_id: str = "main",
) -> None:
    """部分减仓 · thin wrapper · 装饰器自拿 conn 自 commit · 内部调 _reduce_raw

    DEC-078 NEW(2026-05-23)· trim / cover_partial action 触发
    """
    _reduce_raw(
        conn, code=code, reduce_pct=reduce_pct, history_event=history_event, account_id=account_id
    )


_META_HISTORY_ACTIONS = ("phantom_purge", "corporate_action")


def _history_action(entry: Mapping[str, Any]) -> str:
    """`cost_basis_history` 条目的**归一 action**(去掉 `execution:` 前缀).

    🔴 DEC-213 §1.1 / PLAN 4.9(2026-09-03)· 同一件事在这张表里有**两种写法**:
    `record_decision` 的 dispatch 路写裸 `'buy'`,而 `record_execution` 写
    `'execution:buy'`(见 `record_decision.py` 那两处 `history_event`)。
    按份额算 T+1 的判据要数「今天买进来多少股」—— 只认裸写法会把经
    `record_execution` 回报的那一半**整个漏掉**,而漏掉的方向是**放行**
    (今日买入被当成昨仓 ⇒ T+1 被绕过),那是最不能出错的方向。
    ⚠️ `recompute_shares_after_purge` 现在也走本函数(它此前只认裸写法,同一个洞)。
    """
    return str(entry.get("action") or "").split(":", 1)[-1].strip()


def locked_shares_today(
    entries: list[dict[str, Any]] | None, *, today: date | None = None
) -> float:
    """**今日买入锁定的股数**(A 股 T+1:当日买进的份额当日不可卖)· 纯函数.

    🔴 DEC-213 §1.1 / PLAN 4.9 · lane-L2 F-10 治本。
    原判据是 `holdings.last_buy_date >= today` ⇒ **整仓封锁**:今天做T 加了 100 股,
    昨天的 N 股也一起卖不了 —— 而卡面同时印着「卖昨仓 · 今仓不可卖」,
    **系统自己前后矛盾**。DEC-074 的 T+1 enforce 一个字不改,变的是**分母**:
    从「整仓」改成「今日买入的那部分份额」。

    口径:
    - 只数**今日**(北京日历日)的**买入类**条目;卖出/减仓条目不抵扣
      —— A 股 T+1 锁的是**当日买进的那一笔**,当天再卖别的份额不会解锁它。
    - 条目缺 `quantity_shares` ⇒ **按「不可判」处理**:返回 `inf`(整仓锁死)。
      这一格是**故意的 fail-closed** —— 算不出今日买了多少股时,放行等于拿
      「不知道」当「没买」,那是违规下单;而多锁一天只是少一次机会。
      (与闸门 7 原本对 `last_buy_date IS NULL` 的 fail-closed 同方向。)
    """
    day = today or today_cn()
    total = 0.0
    for e in entries or []:
        if not isinstance(e, dict):
            continue
        action = _history_action(e)
        # 🔴 数值补集(见 `is_opening_entry`)· 原为 action 白名单,漏 `conditional_buy`
        #    ⇒ 今日 `execution:conditional_buy` 买入不计锁定股数 = T+1 被绕过
        if action in _META_HISTORY_ACTIONS or not is_opening_entry(e):
            continue
        if str(e.get("date") or "")[:10] != day.isoformat():
            continue
        shares = e.get("quantity_shares")
        if shares is None:
            return float("inf")  # 今日有买入但不知道几股 ⇒ 整仓锁死(fail-closed)
        try:
            total += float(shares)
        except (TypeError, ValueError):
            return float("inf")
    return total


def sellable_shares_today(
    conn: psycopg.Connection[Any], *, code: str, account_id: str = "main", today: date | None = None
) -> dict[str, float | None]:
    """该仓**今日可卖股数** = 持有股数 − 今日买入锁定股数(DEC-213 §1.1 / PLAN 4.9).

    返回 `{'held': 持有股数, 'locked': 今日锁定, 'sellable': 可卖}`;
    读不到持仓行 ⇒ 三个键全 None(**不是 0** —— 「没有这行」与「持有 0 股」不是一回事,
    券商端有仓而 PG 没有是已知形态,闸门 7 对它一直是放行的)。
    `locked = inf`(今日买入股数不可判)⇒ `sellable = 0`(fail-closed,见 `locked_shares_today`)。
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT quantity_shares, cost_basis_history FROM holdings "
            "WHERE code = %(c)s AND account_id = %(a)s AND closed_at IS NULL LIMIT 1",
            {"c": code, "a": account_id},
        )
        row = cur.fetchone()
    if row is None:
        return {"held": None, "locked": None, "sellable": None}
    held_raw = row[0] if isinstance(row, tuple) else row.get("quantity_shares")
    entries = row[1] if isinstance(row, tuple) else row.get("cost_basis_history")
    held = _to_float(held_raw)
    locked = locked_shares_today(list(entries or []), today=today)
    if held is None:
        # 股数未知 ⇒ 可卖数算不出;但「今天买过」这个事实仍然可判,交调用方按整仓口径兜底
        return {"held": None, "locked": locked, "sellable": None}
    sellable = 0.0 if locked == float("inf") else max(0.0, float(held) - locked)
    return {"held": float(held), "locked": locked, "sellable": sellable}


def shares_after_purge(
    *,
    current_shares: float | None,
    phantom_entries: list[dict[str, Any]],
    remaining_entries: list[dict[str, Any]],
) -> tuple[float | None, str | None]:
    """purge 后的真股数(**增量法为主 · 全史重算只当交叉核对**)· 返 `(股数, 留痕)`。

    🔴 PLAN 1.15(DEC-210)· 为什么是增量不是重算:
    `holdings.quantity_shares` 的**现值就是当下真相**(每笔成交都在维护它)。
    purge 要做的只是「把这一条 phantom 买入从账上拿掉」⇒ 新值 = 现值 − 该 entry 的股数。
    全史重算(Σbuy − Σreduce)在**任何一笔缺股数**时都算不出来,而 XXXXXX 恰好有 4 笔
    DEC-173 之前的 trim 没有股数 ⇒ 拿重算当主路径会把一个**已知的** 5,504 抹成 NULL。
    比原来的 23,084 好,但**把知道的数抹成不知道,同样是新错**。

    三条规则:
    1. 现值已知 ∧ phantom 有股数 ⇒ 现值 − phantom 股数(phantom 有股数才被计入过);
    2. 现值已知 ∧ phantom 股数为 NULL ⇒ 它从没进过股数 ⇒ **现值不变**;
    3. 现值本身为 NULL(从没记过股数)⇒ 才退回全史重算,算不出仍是 NULL(那才是如实)。

    交叉核对:全史算得出且与增量结果不等 ⇒ 返一句留痕(**不改写结果**)——
    两条路算出两个数是账本自身不一致的信号,值得被看见,但不该让一个推导覆盖一个事实。
    """
    incremental: float | None = None
    if current_shares is not None:
        removed = 0.0
        for e in phantom_entries:
            v = e.get("quantity_shares")
            if v is None:
                continue
            try:
                removed += float(v)
            except (TypeError, ValueError):
                continue
        incremental = float(current_shares) - removed
    full = recompute_shares_after_purge(remaining_entries)
    if incremental is None:
        return full, None
    note = None
    if full is not None and abs(full - incremental) > 0.5:
        note = (
            f"purge 股数两条路不一致:增量法 {incremental:g} vs 全史重算 {full:g} "
            f"⇒ **按增量法写库**(现值是事实,重算是推导);差额说明 cost_basis_history "
            f"与 quantity_shares 已有历史漂移,值得单独查一次"
        )
    return incremental, note


def recompute_shares_after_purge(entries: list[dict[str, Any]]) -> float | None:
    """按 `cost_basis_history` 全史重算真股数 = **Σbuy − Σreduce**(纯函数 · 交叉核对用)。

    🔴 PLAN 1.15(DEC-210 · L4 F-04)· 这里原来**只加 buy 不减 reduce**:
    `remaining_buy` 只含买入类 entry,而减仓 entry 的 `quantity_shares`
    (`_reduce_raw` 写的是**正数**卖出股数)从不参与。
    对任何做过部分减仓的持仓调用一次 `phantom_purge`,股数就会跳到「从没卖过」的水平。
    实测 XXXXXX(2026-09-02 现查):7 条 buy 股数合计 **N**,而真实持仓 **N**
    ⇒ 一次 purge 会把它改成 4.2 倍,派生占比瞬间 ≈62%,集中度 kill / 信封 / guard 全部误响,
    而 cash 一分不动 —— **没有任何东西会报错**。这是本工单里最贵的一条潜伏缺陷。

    ⚠️ **任一 entry 缺股数 ⇒ 返 None**(诚实未知,沿 DEC-132 C2c 既有语义):
    XXXXXX 的 4 笔 trim 是 DEC-173(08-08)之前的行,`quantity_shares` 为 NULL ⇒
    它的股数**本来就重建不出来**,返 None 正是如实说「算不出」,而不是给一个 4 倍的数。
    """
    total = 0.0
    counted = 0
    for e in entries:
        # 🔴 PLAN 4.9(2026-09-03)· 归一 `execution:` 前缀:`record_execution` 写的是
        #   `'execution:buy'`,裸匹配会把它当**减仓**记(落进 `else` 分支变成 −shares)
        #   ⇒ 全史重算越算越小。与 `locked_shares_today` 共用 `_history_action`。
        action = _history_action(e)
        if action in _META_HISTORY_ACTIONS:
            continue
        shares = e.get("quantity_shares")
        if shares is None:
            return None  # 有一笔不知道股数 ⇒ 整个重算不成立
        try:
            val = float(shares)
        except (TypeError, ValueError):
            return None
        # 同上:数值补集判方向(白名单漏 `conditional_buy` 会把买入当减仓减掉)
        total += val if is_opening_entry(e) else -val
        counted += 1
    if counted == 0:
        return None
    return total


def _phantom_purge_raw(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    phantom_decision_id: str,
    purge_decision_id: str,
    account_id: str = "main",
) -> None:
    """裸版本 phantom_purge · 清 cost_basis_history 某 decision_id 项 + WAC 重算 cost_price + 累加 position_size

    DEC-078 NEW(2026-05-23 · Gap 4 治本 · 5/19 华工 dff16f12 phantom 死结)

    钦定行为:
    1. SELECT cost_basis_history WHERE code AND closed_at IS NULL
    2. 若 phantom_decision_id 不在 cost_basis_history → raise ValueError(防 LLM 误传)
    3. 删除 phantom entry · 计算剩余 entries 的 WAC cost + SUM position
       · WAC 仅算 buy 类 entries(buy/add/add_50/add_100/short_sell)· 不算 reduce/cover_partial/phantom_purge
       · position SUM 含所有(buy 正数 + reduce 负数 + purge meta 不计)
    4. 若剩 0 entries 或 position <= 0 → _close_raw(归零)
    5. else UPDATE cost_price + position_size + cost_basis_history(删 phantom · append purge meta)

    purge meta 事件:
        {"date": today, "action": "phantom_purge",
         "phantom_decision_id": phantom_decision_id, "decision_id": purge_decision_id}
    · 留 audit trail · 不参与 WAC 计算

    边界:phantom_purge 后剩仓位走 broker 真核 baseline · cost_price 跟 broker 真平均成本一致
    """
    import json

    from psycopg.rows import dict_row

    # 🔴 cursor 级 `row_factory=dict_row`(铁律 26 对偶条款 · 2026-08-17 补做)
    #   `src/db` 是 tuple(MCP 直连)与 dict_row(scheduler 池)双端消费区,
    #   位置索引在 dict 侧抛的是 KeyError 而非 psycopg.Error ⇒ 谁也接不住。
    #   收在 cursor 上,不依赖调用方怎么建连接。
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            # PLAN 1.15:同时取 `quantity_shares` 现值 —— 增量法的锚(见 `shares_after_purge`)
            # 2026-09-16:再取 `cost_price` 现值 —— `wac_after_purge` ② 增量逆推的锚
            "SELECT cost_basis_history, quantity_shares, cost_price FROM holdings "
            "WHERE code = %s AND account_id = %s AND closed_at IS NULL",
            (code, account_id),
        )
        row = cur.fetchone()
        if row is None:
            raise ValueError(
                f"phantom_purge · code={code} 未在 active holdings · "
                f"无法 purge(可能已 closed 或从未建仓)"
            )
        history: list[dict[str, Any]] = row["cost_basis_history"] or []
        cur_shares = _to_float(row.get("quantity_shares"))
        cur_cost = _to_float(row.get("cost_price"))

    matching = [e for e in history if e.get("decision_id") == phantom_decision_id]
    if not matching:
        raise ValueError(
            f"phantom_purge · phantom_decision_id={phantom_decision_id} "
            f"不在 holdings.cost_basis_history(code={code} · {len(history)} entries)· "
            f"防 LLM 误传 · 请先 list_active_holdings 看 cost_basis_history verify ID"
        )

    # ⚠️ qty_pct 单位已统一(2026-07-05 统一修改批 ·用户拍板):全部减仓 entry =
    # 负的权益绝对占比(_reduce_raw SQL 单点覆写 + 生产存量已回填换算)→ sum(qty_pct)
    # 数学成立 · 原「混合约定诚实拒绝」安全闸随统一撤除(2026-07-05 上午加 · 同日治本)。

    # 删除 phantom entry · 排除既有 purge meta(不参与 WAC + position 计算)
    # 🔴 2026-09-16:建仓判据改走 `is_opening_entry`(数值补集 · 认 `execution:` 前缀)——
    #    原裸白名单 ("buy","add",…) 漏掉 `execution:conditional_buy`(生产 3 个已平仓位有此类 entry),
    #    对它们冲正会把那笔买入从 WAC 里整个抹掉。
    remaining = [e for e in history if e.get("decision_id") != phantom_decision_id]
    remaining_buy = [
        e
        for e in remaining
        if _history_action(e) not in _META_HISTORY_ACTIONS
        and is_opening_entry(e)
        and e.get("price") is not None
    ]
    # position 含所有 entries 的 qty_pct(buy 正 / reduce 负 / purge meta 略过)
    remaining_for_pos = [e for e in remaining if _history_action(e) not in _META_HISTORY_ACTIONS]

    new_position_size = sum(float(e.get("qty_pct") or 0) for e in remaining_for_pos)
    if new_position_size <= 0 or not remaining_buy:
        # 全空或剩 reduce 类不应留 active · 走 close
        _close_raw(conn, code, account_id)
        return

    phantom_index = next(
        j for j, e in enumerate(history) if e.get("decision_id") == phantom_decision_id
    )
    new_cost_price, wac_mode = wac_after_purge(
        history=history,
        phantom_index=phantom_index,
        current_cost=cur_cost,
        current_shares=cur_shares,
    )
    if new_cost_price is None:
        if cur_cost is not None:
            logger.warning(
                f"phantom_purge · code={code} · WAC 无法精确重算(mode={wac_mode}:两次建仓之间有卖出且"
                f"部分 entry 缺股数)⇒ **保持现值 {cur_cost} 不覆写**;账本已由调用方标 gap"
            )
            new_cost_price = cur_cost
        else:
            # 现值都没有(mock / 极旧行)⇒ 退回旧 buy-only qty_pct 口径,至少不让 purge 失败
            wac_qty = sum(float(e.get("qty_pct") or 0) for e in remaining_buy)
            if wac_qty <= 0:
                _close_raw(conn, code, account_id)
                return
            new_cost_price = (
                sum(float(e["price"]) * float(e.get("qty_pct") or 0) for e in remaining_buy)
                / wac_qty
            )
            wac_mode = "legacy_qty_pct_fallback"
    logger.info(f"phantom_purge · code={code} · WAC mode={wac_mode} · cost={new_cost_price}")

    # DEC-132 C2c · 真股数(PLAN 1.15 治本:原来**只加 buy 不减 reduce** ⇒ 4.19 倍)
    new_quantity_shares, _shares_note = shares_after_purge(
        current_shares=cur_shares,
        phantom_entries=matching,
        remaining_entries=remaining,
    )
    if _shares_note:
        logger.warning(f"phantom_purge · code={code} · {_shares_note}")
    if new_quantity_shares is not None and new_quantity_shares <= 0:
        # 股数被减到 0 或负 ⇒ 这只票已经没有了(与 position_size <= 0 同规则)
        _close_raw(conn, code, account_id)
        return

    # cost_basis_history 真删 phantom + append purge meta(audit)
    purge_meta: dict[str, Any] = {
        "date": today_cn().isoformat(),
        "action": "phantom_purge",
        "phantom_decision_id": phantom_decision_id,
        "decision_id": purge_decision_id,
    }
    new_history = [*remaining, purge_meta]

    sql = """
        UPDATE holdings SET
            cost_price = %(cost)s,
            intent_pct = %(pos)s,
            quantity_shares = %(shares)s,
            cost_basis_history = %(hist)s::jsonb,
            last_updated_at = now()
        WHERE code = %(code)s AND account_id = %(account_id)s AND closed_at IS NULL
    """
    conn.execute(
        sql,
        {
            "code": code,
            "cost": new_cost_price,
            "pos": new_position_size,
            "shares": new_quantity_shares,
            "hist": json.dumps(new_history, ensure_ascii=False),
            "account_id": account_id,
        },
    )


@transactional(operation="holdings_phantom_purge")
def phantom_purge(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    phantom_decision_id: str,
    purge_decision_id: str,
    account_id: str = "main",
) -> None:
    """thin wrapper · 装饰器自拿 conn 自 commit · 内部调 _phantom_purge_raw

    DEC-078 NEW(2026-05-23)· phantom_purge action 触发
    """
    _phantom_purge_raw(
        conn,
        code=code,
        phantom_decision_id=phantom_decision_id,
        purge_decision_id=purge_decision_id,
        account_id=account_id,
    )


# ---------- 批量行情同步(给 wrapper_hook_5/20/37 共享前置用) ----------


def sync_intraday_prices_and_high() -> int:
    """遍历所有 active holdings · iFinD 批量拉最新价 · 更新 PG 的 current_price + high_price(占比派生用).

    ⚠️ DEC-157(2026-07-01 · P0-2 治本):此函数**此前从未注册为定时任务** → 持仓 current_price 长期 NULL
    → 占比派生退 fallback 意图比例 → 连日误导减仓。已注册为 `intraday_jobs.job_sync_holdings_current_price`。

    ⚠️ DEC-230(2026-09-17)· 取价源 = **iFinD `ths_rq` 单源**(原 mootdx → iFinD → 分钟线 → EOD 收盘四级链删除)。
    取不到价的票**本轮不更新**(保留上一次的 current_price),而**不是**拿昨日 EOD 收盘冒充现价 ——
    旧链第四级正是把「我没取到」写成一个看起来正常的数。

    返回:成功 sync 的股数(没取到价的不计)
    """
    holdings = list_active()
    if not holdings:
        return 0
    from src.fetch.ifind_realtime import quotes

    codes_all = [str(rec["code"]) for rec in holdings]
    try:
        # 现价 + 当日最高(同一次 ths_rq · 只多一个指标)· 当日最高并进峰值的口径见 `record_high_for_code`
        batch = quotes(codes_all, "latest,high")
        batch_prices = {c: float(q["price"]) for c, q in batch.items() if (q.get("price") or 0) > 0}
        batch_highs = {c: q.get("high") for c, q in batch.items()}
    except Exception as e:  # noqa: BLE001 · 整批取价失败 ⇒ 本轮 0 更新,如实留痕(不换源 · DEC-230)
        logger.warning(
            f"holdings.sync · iFinD 实时批量取价失败 · 本轮 0 只更新 · {type(e).__name__}: {e!s:.160}"
        )
        return 0
    synced = 0
    for rec in holdings:
        code = rec["code"]
        close_price = batch_prices.get(str(code), 0.0)
        if close_price <= 0:
            logger.warning(
                f"holdings.sync · {code} iFinD 现价缺位 · 本轮不更新(不拿 EOD 收盘冒充现价)"
            )
            continue
        try:
            record_high_for_code(code, close_price, batch_highs.get(str(code)))
            synced += 1
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"holdings.sync_intraday_prices_and_high · "
                f"record_high {code} failed · {type(e).__name__}: {e}"
            )
    if synced > 0:
        logger.info(f"holdings.sync_intraday_prices_and_high · synced={synced}/{len(holdings)}")
    return synced


__all__ = [
    "HOLDING_ORIGINS",  # DEC-215 §1.4(2026-09-03 · 0216 三份镜像)
    "ORIGIN_BASIS_SINCE",  # 口径生效日 · 读方必印(铁律 46.2 ③)
    "ORIGIN_MIXED_FLOOR",
    "ORIGIN_UNKNOWN_LABEL",
    "SYSTEM_DECISION_SOURCE",
    "close",
    "classify_origin_from_entries",  # DEC-215 §1.4 · v_holding_origin 的 Python 镜像
    "decision_meta_for_entries",
    "fill_cycle_origin",  # 已平仓周期读时补 origin(有快照用快照 · 没有的现算)
    "get",
    "is_opening_entry",  # 建仓侧数值补集判据(禁改回 action 白名单)
    "list_active",
    "monthly_pnl_pct",
    "origin_label",  # DEC-215 §1.4 · 卡面标签文案单一生成口
    "origin_map",
    "origin_rows",
    "phantom_purge",  # DEC-078 NEW(2026-05-23)
    "record_high_for_code",
    "reduce",  # DEC-078 NEW(2026-05-23)
    "sync_intraday_prices_and_high",
    "upsert",
]
