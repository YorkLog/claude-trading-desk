"""预案存活核(DEC-211 §1.3 · PLAN-2026-09-02 2.8 · 0-LLM 本地判据 · 红线 8 合规)

🪦 **买入分支已退场(W5j · 2026-11-23 · 重大修复「夜里不再出买单」)**:买入侧三类硬事实撤单(硬红旗 / 方向 retired /
下单夜证伪命中 · DEC-211 §1.3 · DEC-235 · DEC-289 P2)、轮出进庭必办、部分成交证伪进庭必办、「🔴 预案自动撤销」卡
(`plan_vetoed:` · J16)与否决后连带撤在途买入指令(台账 #1173 · `withdraw_buys_for_vetoed_plan`)都已删 ——
夜里不再出买单(两个对象 `night.plan_gate` / `night.buy_leg` 已退役 · W0-SPEC §6.1 · 设计稿 §16.1 第 1 行),它们守的对象没了。
**卖出分支照旧**:卖出单挂在已无持仓的票上 ⇒ `survival_premise_gone` 收口(DEC-278 ⑬)· 已被成交了结 ⇒ 只报 ·
盘中轻量版 `settle_premise_gone` 一字未动。下面「它治什么」「边界」两节是原设计,留作来历。

## 它治什么(lane-L3 §3「方向 4」交付表 · AUDIT-2026-09-02 M2)

预案落库那一刻过了闸门 18,**落库之后没有任何东西再看它一眼**:红旗当晚变红不撤单、
所属方向退役不撤单、票被移出方向 key_stocks 也不撤单 —— `vetoed` 的 actor 白名单里
只有哨兵,「0-LLM 因硬事实撤销」在状态机里根本没有席位(F-L3-02 / F-L3-08)。

## 边界(三条,写死在这里,别在下面的代码里放宽)

1. **只撤三类硬事实 + 一条庭自写的证伪,其余一律只上桌**(DEC-211 §1.3 表 · DEC-235 补第四行):
   撤 = 硬红旗命中 / 方向已退役(**只撤研究来源的单** · 其余进庭必办 · DEC-289 P2)/ **下单夜庭写死的唯一证伪条件命中**(`trade_plans.falsifier` ·
   判据 `plan_falsifier.judge_falsifier` · 2026-09-24 用户拍板 a+c);
   轮出 = 进庭必办(研判场轮出可能是价格结构不是逻辑);资金轮出 / 论点证伪 = 判断,
   本模块**永不碰**。撤销的是「客观事实成立」或「庭自己预先写死的判断被机器核对成立」,
   不是机器产生判断(哲学 1 人在环中 · 哲学 3 核对归机器 · 红线 8)。
2. **`no_data` 只标不撤**。缺数据 ≠ 踩雷 —— 闸门 18 那边 `hard_no_data` 拦下注是对的
   (不可证清白就不新下注),但**已经下了的注不能因为今天查不到数据就被机器撤掉**:
   撤单是不可逆动作,它的举证责任比拦一次新下注高得多。
3. **任何读取异常 ⇒ 整段 skip 且回执 `skipped`**,一张单都不动。fail-safe 的方向是
   「宁可漏撤,绝不误撤」——漏撤下一轮(20:14)还会再判,误撤当天就没了。

## 载体与时点

- 15:25 `plan_eod_sweep` 段⑩(W2-A 2.8 接线)· 20:14 `kill_precheck` 同批复跑(本文件接线)。
- ⚠️ **两个时点能判的东西不一样,这是设计不是 bug**:
  * `redflag_daily` 20:05 出当晚批 ⇒ 15:25 判的是**昨晚那批**(未 stale,合法),
    20:14 判的是**今晚新算的**;
  * `direction_stage_daily` 16:10 落当日快照 ⇒ **15:25 判不了「昨在今不在」**
    (今日快照还没出),回执如实记 `rotate_judgable=false`,由 20:14 那轮判。
  回执把两轮分开记(`runs[]`),18:20 日报读合并读数。

## 与别的部件的接口

- `run_plan_survival_check(conn, today) -> dict` —— 两个调用方共用的唯一入口(不新建 job,铁律 36.3)。
- `read_plan_survival_receipt(day) -> dict` —— 18:20 日报读口(总控接 `ops_digest`)。
- `vetoed` 的 actor `plan_sweep` 与 `veto_rule` 前缀 `survival_` 由 W2-A 2.8 常量段提供。
- `event_inbox(event_type='plan_review')` 需 `ck_event_inbox_type` 含该值(总控 0209 expand)。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date as date_type
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.db.pending_rulings import SELL_SIDE_ACTIONS, is_settled_by_fill

logger = get_logger("fetch")

#: 回执目录(与 `sentinel_card_guard_receipt` / `t_plan_dashboard_receipt` 同目录 · 测试可 monkeypatch)
_RECEIPT_DIR = Path("var/outputs")
#: 生产回执目录(绝对路径 · pytest 护栏比对用)
_PROD_RECEIPT_DIR = Path(__file__).resolve().parents[2] / "var" / "outputs"


def _receipt_dir() -> Path:
    """回执目录 · 🔴 pytest 护栏(2026-10-04 全链演练修复项 8 · `#804`).

    `_RECEIPT_DIR` 是相对路径,测试从仓库根运行时就是生产 `var/outputs`:
    `test_dec211_eod_reset` 经 `_sweep_with_conn` 每跑一次全量就往生产回执追加 13 条假 run
    (10-02 / 10-03 各 117 行 no_data · 18:20 日报失真)。本机 = 生产机 ⇒ pytest 下指向生产目录时
    改写到临时目录;测试自己 monkeypatch 的目录照常生效(同扳机看板的 pytest 哨兵护栏)。
    """
    import os
    import tempfile

    from src.db.db_safety import PYTEST_RUN_ENV

    if os.environ.get(PYTEST_RUN_ENV) == "1":
        try:
            if _RECEIPT_DIR.resolve() == _PROD_RECEIPT_DIR.resolve():
                return Path(tempfile.gettempdir()) / "china_invest_pytest_outputs"
        except OSError:
            return Path(tempfile.gettempdir()) / "china_invest_pytest_outputs"
    return _RECEIPT_DIR


#: 撤销所用 actor —— **真源在 W2-A 的 `_TRANSITIONS['vetoed']`**,这里只引用名字(不抄白名单)
SURVIVAL_ACTOR = "plan_sweep"
RULE_PREMISE_GONE = "survival_premise_gone"

#: 买入侧(W5j 起 `_load_plans` 不再取它们 · 卖出侧持仓上的硬红旗是**卖的理由**,从来不拿它撤卖出单)
BUY_SIDES: tuple[str, ...] = ("buy", "add")


def _survival_from_statuses() -> tuple[str, ...]:
    """可被存活核判的状态集 = `_TRANSITIONS['vetoed']` 的 from 集(**不抄第二份**).

    W2-A 若改了 vetoed 的 from 集,这里自动跟着变;抄一份的代价 PLAN 1.1 已实测过
    (`t_plan_job` 在 plan 层白名单里、不在 armer 白名单里 ⇒ 做T 落腿 0)。

    结构(W2-A 2.6 规则化后):`_TRANSITIONS[to]` = **一组规则**,每条 = (from集, actor集)
    —— 原来的「一对」是笛卡尔积,加 `triggered→armed` 会白送 `eod_sweep` 一条
    `born→armed` 的边。本函数取**全部规则 from 集的并集**:能被撤的状态与是谁撤的无关。
    """
    from src.db.trade_plans import _TRANSITIONS

    out: list[str] = []
    for from_set, _actors in _TRANSITIONS["vetoed"]:
        for st in from_set:
            if st not in out:
                out.append(str(st))
    return tuple(out)


# ════════════════════ 判据本体(纯函数 · 可脱库单测 · 红线 8)════════════════════


@dataclass(frozen=True)
class PlanFacts:
    """一张卖出单的**已读事实**(读取归 IO 层,判断归本层 —— 判据可脱库单测).

    🪦 W5j:买入侧的红旗 / 方向状态 / 轮出 / 证伪 / 研究来源五格随买入分支退场删。
    """

    plan_id: str
    code: str
    side: str
    status: str
    still_held: bool | None = None
    """该票是否仍有持仓;None = 判不了"""
    settled_by_fill: bool | None = None
    """🔴 DEC-213 §1.1 / PLAN 4.4 · 本单建出之后是否**已被成交/清仓了结**。
    判据不在本模块 —— 走 `pending_rulings.is_settled_by_fill`(三个消费方共用的那一份)。
    None = 判不了(读取异常)。"""


@dataclass(frozen=True)
class SurvivalVerdict:
    """判据输出 · **稳定 code 不返散文**(与 `redflag_gate.RedflagVerdict` 同范式)."""

    action: str
    """premise_gone(卖侧前提没了 · DEC-278 ⑬ 起收口)/ discharged(卖侧已被成交了结 · 只报 · DEC-213 §1.1 / PLAN 4.4)/
    ok(活着)· 🪦 买入侧的 vetoed / review / no_data / no_link 四种随买入分支退场(W5j)"""
    rule: str | None = None
    detail: str = ""


def judge_plan(f: PlanFacts) -> SurvivalVerdict:
    """DEC-211 §1.3 判据表卖出侧的**唯一实现** · 纯函数(无 IO · 无副作用).

    🪦 W5j(2026-11-23):买入侧三行(硬红旗 / 方向 retired / 下单夜证伪命中 ⇒ 撤 · 轮出 ⇒ 进庭必办)随买入分支退场删;
    登记表 `direction.retired_not_block_attack` 指着本函数的空执行点 DEC-338 最后一轮清扫摘掉。
    """
    # ── 卖出侧:只判「前提消失」一条(并入现有 premise_gone 探针语义,不新造终态)──
    #    ⚠️ 反向面(`pending_rulings.py:216` 已实测过的坑):买入侧预案挂在无持仓票上是
    #    **正常**的,premise_gone 一个字都不能宽到买入侧 —— 买入单在 `_load_plans` 就不取了(W5j)。
    if f.side in BUY_SIDES:
        return SurvivalVerdict("ok", detail="买入单不再由存活核判(W5j · 夜里不再出买单)")
    if f.still_held is False:
        return SurvivalVerdict(
            "premise_gone", detail=f"卖出侧预案挂在已无持仓的 {f.code} 上 · 客观不可执行"
        )
    # 🔴 DEC-213 §1.1 / PLAN 4.4(2026-09-03)· **被成交了结**(判据 = `is_settled_by_fill`)。
    #   出场结构上线后卖出侧预案的寿命 = `realize_deadline`(不再当日死)⇒ 一张已被
    #   兑现掉的单会**合法地**在台账上多活好几天。它与 `premise_gone` 是两件事:
    #   清仓了 ⇒ 两者都成立;只兑现 50% ⇒ 仓还在(前提没消失)而这条裁决已被成交承接。
    #   ⚠️ **只报不撤**:标 executed 的权在 `mark_executed_for_fill`(成交联动的机械口),
    #   本核只负责让「它已经被办掉了」这件事在存活面上**看得见** ——
    #   `pending_rulings` 那两个消费方早就这么算,存活核再写一份就是第三份口径
    #   (:8 那条纪律 2026-08-30 已经栽过一次)。
    if f.settled_by_fill is True:
        return SurvivalVerdict(
            "discharged",
            detail=(
                f"{f.code} 本单建出后已有卖出侧成交 / 清仓 ⇒ 该裁决已被成交了结"
                f"(判据 `pending_rulings.is_settled_by_fill` 单一真相 · 只报不撤:"
                f"标 executed 归成交联动的机械口)"
            ),
        )
    return SurvivalVerdict("ok")


# ════════════════════ IO 层(读事实 → 判 → 落动作 → 回执)════════════════════


def _load_plans(conn: Any, today: date_type) -> list[dict[str, Any]]:
    """取可判的活卖出单(状态集 = vetoed 的 from 集 · 已到期的交给现有段②,本核不碰).

    🪦 W5j:买入单(`buy` / `add`)不再取 —— 买入分支随夜里买单退场;部分成交买单的证伪那一支一并删。
    读取异常 ⇒ 调用方按 fail-safe 走 `skipped`,不会误撤。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT tp.plan_id, tp.code, tp.side, tp.status, tp.expiry, tp.trade_date,
                   (h.code IS NOT NULL) AS still_held,
                   -- 🔴 DEC-213 §1.1 / PLAN 4.4 · 「被成交了结」的两个计数,列名与
                   --   `PENDING_RULINGS_SQL` 逐字同名 —— 判据函数 `is_settled_by_fill`
                   --   读的就是这两个键,同名才能共用同一份判据(不是巧合,是契约)。
                   --   起算点 = 本单的 `created_at`(它之后的卖出成交才算办掉了这张单)。
                   (SELECT count(*) FROM decisions x
                     WHERE x.stock_code = tp.code
                       AND COALESCE(x.account_id, 'main') = COALESCE(tp.account_id, 'main')
                       AND x.decision_class = 'execution'
                       AND x.action_type::text = ANY(%(sell_actions)s)
                       AND x.created_at >= tp.created_at) AS settled_exec_n,
                   (SELECT count(*) FROM holdings hc
                     WHERE hc.code = tp.code
                       AND hc.account_id = COALESCE(tp.account_id, 'main')
                       AND hc.closed_at IS NOT NULL
                       AND hc.closed_at >= tp.created_at) AS settled_closed_n
            FROM trade_plans tp
            LEFT JOIN holdings h ON h.code = tp.code AND h.closed_at IS NULL
            WHERE tp.status = ANY(%(st)s)
              AND tp.side <> ALL(%(buy)s)
              AND (tp.expiry IS NULL OR tp.expiry >= %(today)s)
            ORDER BY tp.trade_date, tp.code
            """,
            {
                "st": list(_survival_from_statuses()),
                "buy": list(BUY_SIDES),
                "today": today,
                "sell_actions": list(SELL_SIDE_ACTIONS),
            },
        )
        return [dict(r) for r in cur.fetchall()]


def _veto_one(conn: Any, plan_id: str, code: str, rule: str) -> int:
    """收口一张卖出单 + 名下腿同步 vetoed(与哨兵 veto 分支同形制 · 批2 B-4 覆盖 pending_arm).

    返回被 vetoed 的腿数;plan 迁移未生效(幂等 / 非法 from / actor 未登记)⇒ raise,
    由调用方计入 `veto_failed`(**不静默**:一张「没撤成」的单与「没判过」在账面上一样)。
    """
    from src.db.trade_plans import transition_plan
    from src.db.trigger_ledger import LIVE_OR_PENDING_SQL, sync_mirror

    ok = transition_plan(conn, plan_id, to_status="vetoed", actor=SURVIVAL_ACTOR, veto_rule=rule)
    if not ok:
        raise RuntimeError(f"transition_plan 未生效(plan={plan_id} 已非活态?)")
    # 🪦 W5j(2026-11-23):否决后连带撤在途买入指令(台账 #1173 ②)这一步删 —— 本函数只剩卖出单在调
    #    (原撤在途买入的那一处已随它的空壳一起删)· 登记表 `desk.plan_gate_vetoed_unreleased` 指着本函数的空执行点
    #    DEC-338 最后一轮清扫摘掉
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE trigger_ledger SET status='vetoed' "
            f"WHERE playbook_id=%s AND {LIVE_OR_PENDING_SQL} RETURNING code",  # noqa: S608
            (plan_id,),
        )
        n_legs = len(cur.fetchall())
    sync_mirror(conn, code)
    return n_legs


#: DEC-278 ⑬ · 盘中轻量版:只收「卖出侧单 / 卖腿挂在已无持仓的票上」这一类硬事实(全量存活核 15:25 / 20:14 照跑)
_PREMISE_GONE_PLANS_SQL = """
SELECT p.plan_id::text AS plan_id, p.code
FROM trade_plans p
WHERE p.side NOT IN ('buy', 'add') AND p.pipeline = 'main' AND p.status = ANY(%(live)s)
  AND NOT EXISTS (SELECT 1 FROM holdings h WHERE h.code = p.code AND h.closed_at IS NULL)
"""
#: 孤儿卖腿:不属于任何活单(或单已收口)、票已无持仓 —— executable 卖腿,及只为持仓服务的三类机器腿
#:   (`position_guard` 不在内:它 19:05 自己按「已非持仓」撤防 · 不抢它的活)
_PREMISE_GONE_LEGS_SQL = """
SELECT t.trigger_id, t.code
FROM trigger_ledger t
WHERE t.status IN ('armed', 'pending_arm') AND t.arm_side = 'sell'
  AND (t.tier = 'executable' OR t.armed_by IN ('kill_materialize', 'profit_guard', 'overnight_guard'))
  AND t.armed_by <> 'position_guard'
  AND NOT EXISTS (SELECT 1 FROM holdings h WHERE h.code = t.code AND h.closed_at IS NULL)
"""


def settle_premise_gone(conn: Any) -> dict[str, Any]:
    """DEC-278 ⑬ · 持仓清零 ⇒ 卖出侧活单收口 + 孤儿卖腿撤 · 返 {plans, legs}(单张失败隔离 · 不抛).

    挂点:`trigger_scan` 全量 / 竞价两档(≤5 分钟生效)· 15:25 / 20:14 全量存活核也会按同一事实收口。
    """
    from src.db import trade_plans as tp
    from src.db.trigger_ledger import disarm

    out: dict[str, Any] = {"plans": [], "legs": [], "failed": []}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_PREMISE_GONE_PLANS_SQL, {"live": list(tp.LIVE_STATUS)})
        plans = [dict(r) for r in cur.fetchall()]
    for p in plans:
        try:
            with conn.transaction():
                n = _veto_one(conn, p["plan_id"], str(p["code"]), f"{RULE_PREMISE_GONE}:持仓已清")
            out["plans"].append({"plan_id": p["plan_id"][:8], "code": p["code"], "legs": n})
        except Exception as e:  # noqa: BLE001
            out["failed"].append(
                {"plan_id": p["plan_id"][:8], "error": f"{type(e).__name__}: {e!s:.100}"}
            )
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_PREMISE_GONE_LEGS_SQL)
        legs = [dict(r) for r in cur.fetchall()]
    for g in legs:
        try:
            with conn.transaction():
                disarm(
                    conn,
                    trigger_id=int(g["trigger_id"]),
                    reason="持仓已清(股数归零)⇒ 卖腿前提消失 · 机械收口(DEC-278 ⑬)",
                )
            out["legs"].append({"trigger_id": g["trigger_id"], "code": g["code"]})
        except Exception as e:  # noqa: BLE001
            out["failed"].append(
                {"trigger_id": g["trigger_id"], "error": f"{type(e).__name__}: {e!s:.100}"}
            )
    if plans or legs:
        logger.warning(
            f"plan_survival · 持仓已清收口 · plans={out['plans']} legs={out['legs']} failed={out['failed']}"
        )
    return out


# 🪦 W5j:`_push_review`(轮出 / 部分成交证伪进庭必办)与 `_push_veto_card`(「🔴 预案自动撤销」卡 · `plan_vetoed:`)
#    随买入分支退场删


# 🪦 W5j:`next_survival_round`(DEC-235 证伪 not_yet 的「下一轮什么时候核」· #1239)与两个钟点常量随买入证伪求值删


# 🪦 W5j:`_falsifier_verdict_for` / `_write_falsifier_check`(DEC-235 下单夜证伪求值 · 只施于买入单)随买入分支退场删


@dataclass
class _Counters:
    premise_gone: int = 0
    #: DEC-213 §1.1 / PLAN 4.4 · 卖侧「已被成交了结」(只报不撤)
    discharged: int = 0
    ok: int = 0
    veto_failed: int = 0
    legs_vetoed: int = 0
    rows: list[dict[str, Any]] = field(default_factory=list)


# 🪦 买入侧「硬红旗命中 ⇒ 撤」那一支随 W5j 删 · 登记表 `redflag.hard_no_bet` 的空执行点 DEC-338 最后一轮清扫摘掉
def run_plan_survival_check(conn: Any, today: date_type | None = None) -> dict[str, Any]:
    """存活核主入口(15:25 sweep 段⑩ / 20:14 kill_precheck 同批复跑 · 两处同一函数)· W5j 起只判卖出单.

    返回本轮回执 dict(同时追加进 `var/outputs/plan_survival_receipt_<YYYYMMDD>.json`)。
    **任何读取异常 ⇒ `status='skipped'` 且一张单都不动**(边界 3 · fail-safe 绝不误撤)。
    """
    day = today or today_cn()
    started = now_cn()
    # ── 读事实(整段 try:任何一处读不出来就 skip,绝不半判)──
    try:
        plans = _load_plans(conn, day)
    except Exception as e:  # noqa: BLE001 · 读取异常 ⇒ 整段 skip(绝不误撤)
        logger.error(
            f"plan_survival · 事实读取失败 ⇒ **整段 skip,零改动** · {type(e).__name__}: {e}"
        )
        return _write_receipt(
            day,
            {
                "status": "skipped",
                "reason": f"{type(e).__name__}: {str(e)[:200]}",
                "started_at": started.isoformat(),
            },
        )

    c = _Counters()
    for p in plans:
        code, side = str(p["code"]), str(p["side"])
        facts = PlanFacts(
            plan_id=str(p["plan_id"]),
            code=code,
            side=side,
            status=str(p["status"]),
            still_held=bool(p.get("still_held")),
            # DEC-213 §1.1 / PLAN 4.4 · 判据不在本模块(三个消费方共用同一份)
            settled_by_fill=is_settled_by_fill(p),
        )
        v = judge_plan(facts)
        row: dict[str, Any] = {
            "plan_id": facts.plan_id,
            "code": code,
            "side": side,
            "status": facts.status,
            "action": v.action,
            "rule": v.rule,
            "detail": v.detail,
        }
        if v.action == "premise_gone":
            # DEC-278 ⑬ · 持仓已清 ⇒ 卖出侧单收口(否决边 · rule=survival_premise_gone · 名下腿同撤 · 不推卡:
            #   人自己卖光的,不需要再告诉他一次;行动面刷新卡会出「离场」行)
            try:
                n_legs = _veto_one(conn, facts.plan_id, code, f"{RULE_PREMISE_GONE}:持仓已清")
                c.premise_gone += 1
                c.legs_vetoed += n_legs
                row["legs_vetoed"] = n_legs
            except Exception as e:  # noqa: BLE001 · 单张失败不拖垮整批,但必须计数
                c.veto_failed += 1
                row["action"] = "veto_failed"
                row["error"] = f"{type(e).__name__}: {str(e)[:160]}"
                logger.error(
                    f"plan_survival · premise_gone 收口失败 plan={facts.plan_id} · {row['error']}"
                )
        else:
            setattr(c, v.action, getattr(c, v.action) + 1)
        if v.action != "ok":
            c.rows.append(row)

    receipt: dict[str, Any] = {
        "status": "ok",
        "trade_date": day.isoformat(),
        "started_at": started.isoformat(),
        "plans_judged": len(plans),
        "premise_gone": c.premise_gone,
        "discharged": c.discharged,
        "ok": c.ok,
        "veto_failed": c.veto_failed,
        "legs_vetoed": c.legs_vetoed,
        "rows": c.rows,
    }
    logger.info(
        f"plan_survival · {day} 判卖出单 {len(plans)} 张 · 卖侧前提没了 {c.premise_gone}(腿 {c.legs_vetoed})· "
        f"卖侧已被成交了结 {c.discharged} · 失败 {c.veto_failed}"
    )
    return _write_receipt(day, receipt)


# ════════════════════ 回执(18:20 日报读口)════════════════════

#: 当日累计的计数键(`_totals` 与日报文案共用 —— 别在两处各写一份)
#: 🪦 W5j:买入侧的 vetoed / reviewed / no_data / no_link / falsifier_* 随买入分支删;`review_write_failed` 留着
#:    (恒 0 · 18:20 日报 `ops_digest` 按这个键判 urgent · 读方在 W5j 文件集外)
_TOTAL_KEYS: tuple[str, ...] = (
    "premise_gone",
    "discharged",
    "veto_failed",
    "review_write_failed",
    "legs_vetoed",
)


def _receipt_path(day: date_type) -> Path:
    return _receipt_dir() / f"plan_survival_receipt_{day:%Y%m%d}.json"


def _totals(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """当日累计(两轮相加 · `skipped` 轮只计次数)· 日报直接读这几个键."""
    out: dict[str, Any] = {f"today_{k}": sum(int(r.get(k) or 0) for r in runs) for k in _TOTAL_KEYS}
    out["runs_n"] = len(runs)
    out["skipped_runs"] = sum(1 for r in runs if r.get("status") == "skipped")
    return out


def _write_receipt(day: date_type, run: dict[str, Any]) -> dict[str, Any]:
    """把本轮结果**追加**进当日回执(15:25 与 20:14 两轮各一条 · 不互相覆盖).

    回执写失败不影响已落库的撤销 —— 但要留痕(一个「没写成」的回执与「没跑过」在
    账面上长得一模一样,那正是 43.1 最毒的形态)。
    """
    run = {**run, "generated_at": now_cn().isoformat()}
    doc: dict[str, Any] = {"trade_date": day.isoformat(), "runs": []}
    path = _receipt_path(day)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            old = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(old, dict) and isinstance(old.get("runs"), list):
                doc = old
        doc["runs"].append(run)
        doc["latest"] = run
        doc.update(_totals(doc["runs"]))
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:  # noqa: BLE001 · 回执失败不拖垮主链(撤销已落库)
        logger.warning(f"plan_survival · 回执写入失败(撤销不受影响)· {type(e).__name__}: {e}")
    return run


def read_plan_survival_receipt(day: date_type | None = None) -> dict[str, Any]:
    """18:20 日报读口(总控接 `ops_digest`)· 无回执 ⇒ `status='absent'`(**不是 0**).

    🔴 「今天 0 张被撤」与「今天存活核根本没跑」必须分得开 —— 两者在日报上长得一样
    就是 43.1 的形态。`absent` / `skipped_runs>0` 都要在日报上显形。
    """
    d = day or today_cn()
    path = _receipt_path(d)
    if not path.exists():
        try:
            from src.calendar import is_trading_day

            trading = bool(is_trading_day(d))
        except Exception:  # noqa: BLE001
            trading = True
        if not trading:
            return {
                "status": "absent_non_trading",
                "trade_date": d.isoformat(),
                "digest_line": f"存活核 {d} 非交易日 · 15:25 轮不跑(开庭夜 20:14 轮晚于本日报)· 属设计",
            }
        return {
            "status": "absent",
            "trade_date": d.isoformat(),
            "digest_line": f"⚠️ 存活核 {d} **无回执**(15:25 / 20:14 两轮都没留痕 · 不是 0 张)",
        }
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        return {
            "status": "unreadable",
            "trade_date": d.isoformat(),
            "error": f"{type(e).__name__}: {str(e)[:160]}",
            "digest_line": f"⚠️ 存活核 {d} 回执读不出({type(e).__name__})",
        }
    skipped = int(doc.get("skipped_runs") or 0)
    failed = int(doc.get("today_veto_failed") or 0) + int(doc.get("today_review_write_failed") or 0)
    doc["status"] = "ok"
    doc["digest_line"] = (
        f"存活核(卖出单)· {d} · 跑 {doc.get('runs_n', 0)} 轮"
        + (f"(**{skipped} 轮 fail-safe skip · 零改动**)" if skipped else "")
        + f" · 卖侧前提没了收口 {doc.get('today_premise_gone', 0)}(腿 {doc.get('today_legs_vetoed', 0)})"
        f" · 卖侧已被成交了结 {doc.get('today_discharged', 0)}"
        + (f" · 🔴 收口失败 {doc.get('today_veto_failed', 0)}" if failed else "")
    )
    return doc


__all__ = [
    "BUY_SIDES",
    "PlanFacts",
    "RULE_PREMISE_GONE",
    "SURVIVAL_ACTOR",
    "SurvivalVerdict",
    "judge_plan",
    "read_plan_survival_receipt",
    "run_plan_survival_check",
]
