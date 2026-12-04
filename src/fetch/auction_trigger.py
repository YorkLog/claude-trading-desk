"""竞价扳机(09:26 · 两阶段:快照存档 + 预案机械核对 · 0-LLM · 红线 7/8 安全)

⚠️ DEC-171 钦定(2026-08-01)· 施工权威 = design_C_trigger.md §2 + review_R1 §1.4/P1-7
批2 ③:与批 1 auction_archiver 合并为一 job 两阶段(同一次行情快照两用,预算 20s)。

时序:09:25:00 撮合完成 → 09:26:00 本 job 启动 → Phase 1 存档(auction_snapshot_daily)
→ Phase 2 预案核对(trade_plans 竞价腿 + trigger_ledger t+1_auction 腿)→ stale 票
09:26:40 单批重拉终判(R1 P1-7)→ 卡二 09:27 前送达 →用户09:27-09:30 挂单。

降级总原则(design_C §2.3):扳机只有三种输出——激活/放弃(机读原因码)/数据缺失
(保持 armed);任何异常不得把 armed 腿转终态。零激活也发卡(红线 9 非静默)。

🪦 **买入半已退场(W5j · 2026-11-23 · 重大修复「夜里不再出买单」)**:预案竞价**买**腿与台账竞价**买**腿不再求值
(「未放行」「竞价腿已封」「高于目标不激活」三种买入行 · 入场带首版与卡二尾段一并删)—— 夜里不再武装买入腿,
恐慌腿改住作战计划 `panic_legs` 一列、09:25 由机器发事件叫醒执行官(W0-SPEC §3「带恐慌腿」),**不再有任何买入腿经过本扳机**。
留:Phase 1 竞价快照存档 · 卖出预案竞价腿(`auction_exit`)与台账隔夜止损 / 尾盘退出线 · 持仓跌停红行 ·
撤单率落 `auction_snapshot_daily.cancel_rate`(取数面 = 持仓 ∪ 持仓剧本,出卡后盯盘面补取)。
"""

from __future__ import annotations

import time
from datetime import date as date_type
from typing import Any

from psycopg.rows import dict_row

from src.core.exec_card import cycle_lines_for_decision, order_limit_price
from src.core.logging import get_logger
from src.core.position_format import format_position_pct
from src.core.time_utils import now_cn, today_cn
from src.db.pool import db_session
from src.db.trade_plans import list_plans_for_date, record_leg_check, transition_plan
from src.db.trigger_ledger import judge_leg_side, mark_fired, record_check, sync_mirror
from src.fetch.auction_archiver import run_auction_archive
from src.fetch.market_fuse import _fetch_quote_rows
from src.fetch.plan_triggers import LegVerdict, eval_auction_leg
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_CANCEL_RATE_CAP = 48


_RETRY_AT_SECOND = 40  # stale 票重试时点(09:26:40 · R1 P1-7)


# ════════════════════ 增强源:iFinD 撤单率(失败只跳子项) ════════════════════


def _persist_cancel_rates(day: date_type, cache: dict[str, float | None]) -> int:
    """把已取到的竞价撤单率写进 `auction_snapshot_daily.cancel_rate`(零额外配额).

    只 UPDATE 不 INSERT:该表的行由 09:26 竞价快照那条链建(source='ifind_realtime' · 切换前的行为 'tencent'),
    这里只是**补上它缺的那一列**。行还没建就跳过 —— 不为了填一列去造一行半空的快照。
    """
    rows = {c: v for c, v in cache.items() if v is not None}
    if not rows:
        # 🔴 不许静默返 0(`pending_work #381` 同批 · 2026-09-08):原码在这里一行日志都不打,
        #    于是「今天一只都没取到」与「今天没有票要取」在日志上**长得一模一样** ——
        #    而前者正是这一列空了 493 行的那种日子。取数面非空却全 None = 增强源在挂,要看得见。
        if cache:
            logger.warning(
                f"auction_trigger · 撤单率 {len(cache)} 只**全部取空**(iFinD snap_shot 未返)· "
                f"cancel_rate 本日零落库 —— 这不是「没票要取」"
            )
        return 0
    try:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE auction_snapshot_daily SET cancel_rate = v.rate "
                "FROM (SELECT unnest(%(codes)s::text[]) AS code, "
                "             unnest(%(rates)s::numeric[]) AS rate) v "
                "WHERE auction_snapshot_daily.code = v.code "
                "  AND auction_snapshot_daily.trade_date = %(d)s",
                {"codes": list(rows), "rates": list(rows.values()), "d": day},
            )
            n = cur.rowcount
        logger.info(f"auction_trigger · 撤单率落库 {n}/{len(rows)} 行(零额外配额 · ISSUE-0816R)")
        return int(n)
    except Exception as e:  # noqa: BLE001 · 落库失败不阻断竞价扳机主链
        logger.warning(f"auction_trigger · 撤单率落库失败 · {type(e).__name__}: {e!s:.120}")
        return 0


def _fetch_desk_codes(day: date_type) -> list[str]:
    """当日持仓剧本 ∪ 在持仓(DEC-287 L11 `#916` · 撤单率出卡前的取数面)· 取不到返空(不阻塞).

    🪦 W5j(2026-11-23):清单 `items` 与线内梯队两类随夜里买单退场摘掉(W0-SPEC §6.1 `night.buy_list` / `night.bench`)。
    """
    try:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT x->>'code' AS code FROM battle_plan_daily b, "
                "jsonb_array_elements(COALESCE(b.holdings_scripts, '[]'::jsonb)) x WHERE b.plan_date = %(d)s "
                "UNION SELECT code FROM holdings WHERE closed_at IS NULL",
                {"d": day},
            )
            rows = cur.fetchall()
        return sorted(
            {
                str(r["code"] if isinstance(r, dict) else r[0])
                for r in rows
                if (r["code"] if isinstance(r, dict) else r[0])
            }
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"auction_trigger · 持仓 / 持仓剧本取数失败(撤单率本轮只剩出卡后的盯盘面补取)· {type(e).__name__}: {e!s:.100}"
        )
        return []


def _fetch_cancel_rate(code: str, day_iso: str) -> float | None:
    """9:15-9:20 撤单率(iFinD snap_shot delta 近似)· 任何失败返 None(防呆#7 只跳子项)

    🔴 2026-10-16 09:26 实证:iFinD 行情池烧穿(-4302)后本函数仍逐只直调 snap_shot,48 只每只白等约 1 秒 ⇒
    竞价扳机 52.5 s 才出卡(正常数秒 · DEC-225 竞价价也算到价)。撤单率没有应急源(设计内缺)⇒ 闩住中直接返 None;
    首次撞 -4302 顺手挂闩,同一轮后面的票不再白等。
    """
    from src.fetch.quote_emergency import is_burned, is_quota_burned_error, mark_burned

    if is_burned():
        return None
    try:
        from src.fetch.ifind_http import ths_snap_shot
        from src.mcp_servers.level2_book import (
            _ASK_SIZE_INDS,
            _BID_SIZE_INDS,
            _compute_cancel_from_series,
            _normalize_thscode,
        )

        thscode = _normalize_thscode(code)
        inds = f"tradeTime,latest,{_BID_SIZE_INDS},{_ASK_SIZE_INDS}"
        rows = ths_snap_shot(thscode, inds, f"{day_iso} 09:15:00", f"{day_iso} 09:20:05")
        if not rows or len(rows) < 2:
            return None
        bid = _compute_cancel_from_series(rows, "bidSize")
        ask = _compute_cancel_from_series(rows, "askSize")
        total_cancel = bid["cancel_volume"] + ask["cancel_volume"]
        total_submit = bid["submit_volume"] + ask["submit_volume"]
        return round(total_cancel / total_submit, 4) if total_submit > 0 else 0.0
    except Exception as e:  # noqa: BLE001 · 增强源失败不阻断主链
        if is_quota_burned_error(e):
            mark_burned()
        logger.info(f"auction_trigger · 撤单率获取失败 {code} · {type(e).__name__}: {str(e)[:80]}")
        return None


# ════════════════════ 运行时事实(相位/保险丝 · 非证据包依赖) ════════════════════


def _latest_phase() -> str | None:
    """最近相位(sentiment_phase_daily verified 槽优先)· 缺 → None.

    🔴 DEC-212 §1.5 / DEC-210 E-5(2026-09-02):本值**只进卡二头行显示**,
    不再流进 `eval_auction_leg`(原相位闸 `phase_fail` 已整条删除 · 疫苗在 `plan_triggers`)。
    ⇒ 相位缺位现在只是卡面少一个标签,不改变任何一条腿的裁定。
    """
    # ⚠️ 2026-08-03 治本(铁律 32)· 列名是 `date` 不是 `trade_date`(0096/0100 建表口径 ·
    # 全仓另外 5 处查询都用 date,只有本处写错)→ 原 SQL 恒抛 UndefinedColumn,被下面
    # except 吞成 WARNING → **相位恒为 None**,09:26 竞价卡的相位行永远缺位。
    # 切换前夜干跑 auction_trigger 时由日志 `相位读取失败 · UndefinedColumn` 暴露。
    # 0162(DEC-199)· 槽过滤:表里另有 rt1000/rt1330 粗估行(phase=NULL)· 五相读方必须排除
    sql = """
        SELECT phase FROM sentiment_phase_daily
        WHERE slot IN ('intraday','verified')
        ORDER BY date DESC, (slot = 'verified') DESC LIMIT 1
    """
    try:
        with db_session() as conn, conn.execute(sql) as cur:
            row = cur.fetchone()
            return str(row["phase"]) if row else None
    except Exception as e:  # noqa: BLE001
        logger.warning(f"auction_trigger · 相位读取失败 · {type(e).__name__}: {str(e)[:120]}")
        return None


def _latest_fuse_stampede() -> bool:
    """最近保险丝踩踏状态(昨晚 verified;当日 14:33 槽 09:26 尚未存在)"""
    sql = """
        SELECT stampede_state FROM market_fuse_daily
        ORDER BY trade_date DESC, slot DESC LIMIT 1
    """
    try:
        with db_session() as conn, conn.execute(sql) as cur:
            row = cur.fetchone()
            return bool(row and str(row["stampede_state"]).startswith("L2"))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"auction_trigger · 保险丝读取失败 · {type(e).__name__}")
        return False


# rule:desk.stop_one_effective
def _ledger_auction_legs() -> list[dict[str, Any]]:
    """trigger_ledger 竞价窗腿(valid_window='t+1_auction' armed · overnight_stop 卖出腿等)

    🔴 2026-11-23(集成评审 · 钱的路径 I-3):只读到期日还没过的腿(`expiry IS NULL OR expiry >= 今天`)。
    原来不看日期 ⇒ 16:20 那一班漏跑一天时,只该活昨天竞价的腿今天竞价照响(到价扫描早有这道日期核,竞价扫描没有)。
    """
    sql = """
        SELECT trigger_id, code, trigger_type, value, mechanical_checks, leg, playbook_id,
               template_id, stop_price, suggested_position_pct, track, action_on_fire, armed_by,
               arm_side, tier
        FROM trigger_ledger
        WHERE status='armed' AND valid_window='t+1_auction'
          AND (expiry IS NULL OR expiry >= %(today)s::date)
          -- 派工单 C 组 C1(0346):生效日晚于今天的腿不响(当天买入成交挂的卖出腿 · 生效日空 = 已生效)
          AND (effective_from IS NULL OR effective_from <= %(today)s::date)
        ORDER BY code
    """
    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, {"today": today_cn().isoformat()})
        return [dict(r) for r in cur.fetchall()]


def _holding_codes() -> set[str]:
    with (
        db_session() as conn,
        conn.execute("SELECT DISTINCT code FROM holdings WHERE closed_at IS NULL") as cur,
    ):
        return {str(r["code"]) for r in cur.fetchall()}


def stock_names(codes: list[str]) -> dict[str, str]:
    """卡渲染 name 真核:stocks 表批量取(preflight §4.6:禁从 LLM 产物文本抄名)"""
    if not codes:
        return {}
    with (
        db_session() as conn,
        conn.execute("SELECT code, name FROM stocks WHERE code = ANY(%s)", (codes,)) as cur,
    ):
        return {str(r["code"]): str(r["name"]) for r in cur.fetchall()}


# ════════════════════ 核对编排 ════════════════════


def _plan_ref_price(leg: dict[str, Any], plan: dict[str, Any]) -> float | None:
    """腿参考价(除权防呆锚):优先腿 stop_price/trigger_price,兜底无"""
    for k in ("ref_price", "trigger_price", "stop_price"):
        v = leg.get(k)
        if v is not None:
            try:
                return float(v)
            except (TypeError, ValueError):
                continue
    return None


def _eval_one_plan_leg(
    plan: dict[str, Any],
    leg_idx: int,
    leg: dict[str, Any],
    quotes: dict[str, Any],
    prev_amt: dict[str, float],
    today: date_type,
    fuse_stampede: bool,
    cancel_cache: dict[str, float | None],
) -> LegVerdict:
    code = str(plan["code"])
    q = quotes.get(code)
    checks = dict(leg.get("mechanical_checks") or {})
    # 🔴 2026-09-02 · PLAN 1.16 / DEC-210(L1 F-04)· 读侧兜底:腿顶层的 `price_band` 也认。
    #   写入侧(`trade_plan_tools._normalize_auction_leg`)已把它复制进 mechanical_checks,
    #   但那只对**新落的单**生效 —— 现查(09-02)库里还有 1 条 born/armed 腿是旧形态
    #   (000807 `80ac44e0` legs[0]:price_band [26.6, 27.19] 而 mechanical_checks 是 {}),
    #   只改写入侧的话,它今天照样以「零判据」求值。两处同改 = 存量与增量都被守住。
    if "price_band" not in checks and leg.get("price_band") is not None:
        checks["price_band"] = leg["price_band"]
    amount_wan = (q or {}).get("amount_wan")
    auction_amount = amount_wan * 1e4 if amount_wan is not None else None
    prev = prev_amt.get(code)
    amt_ratio = (auction_amount / prev) if (auction_amount is not None and prev) else None
    cancel_rate = None
    if checks.get("cancel_rate_max") is not None:
        cancel_rate = cancel_cache.get(code)
    # 🪦 W5j:买入侧竞价腿「竞价价 ≥ 兑现价不激活」(2026-10-14 · DEC-271 G1)随买入半退场删 —— 本函数只剩卖出预案竞价腿在调
    return eval_auction_leg(
        code=code,
        checks=checks,
        quote=q,
        trade_date=today,
        amt_ratio=amt_ratio,
        cancel_rate=cancel_rate,
        ref_price=_plan_ref_price(leg, plan),
        track=plan.get("track"),
        fuse_stampede=fuse_stampede,
        side=str(plan["side"]),
    )


# rule:arrival.ai_first
def run_auction_trigger() -> dict[str, Any]:
    """主流程(job 入口拆出便于测试):Phase 1 存档 → Phase 2 预案核对 → 卡二"""
    today = today_cn()
    started = now_cn()

    # ── Phase 1:快照存档(批1 逻辑原样 · 返 quotes/prev_amt 复用)──
    archive = run_auction_archive()
    quotes: dict[str, Any] = archive.get("quotes") or {}
    prev_amt: dict[str, float] = archive.get("prev_amt") or {}

    # ── Phase 2:预案核对(🪦 W5j:只剩卖出侧 —— 买入预案 / 买入台账腿在这里就筛掉,不取价、不求值、不上卡)──
    with db_session() as conn:
        all_plans = list_plans_for_date(
            conn, today, statuses=("armed", "born", "provisional"), include_open_expiry=True
        )
    plans = [p for p in all_plans if str(p.get("side")) in _SELL_SIDES]
    all_ledger = _ledger_auction_legs()
    ledger_legs, buy_leg_detail, unknown_side_detail = _split_ledger_legs(all_ledger)
    buy_ignored = (len(all_plans) - len(plans), len(buy_leg_detail))
    if buy_ignored[0]:
        logger.info(
            f"auction_trigger · 买入预案 {buy_ignored[0]} 张不再求值(W5j · 夜里买单退场 · 只留卖出侧)"
        )
    phase = _latest_phase()
    fuse_stampede = _latest_fuse_stampede()
    holding_set = _holding_codes()

    # 覆盖集补拉:plan/ledger 码不在 archiver 覆盖集(如新裁决未武装 ledger)时补一批
    extra = sorted(
        {str(p["code"]) for p in plans} | {str(x["code"]) for x in ledger_legs} - set(quotes)
    )
    extra = [c for c in extra if c not in quotes]
    if extra:
        quotes.update(_fetch_quote_rows(extra))

    # 撤单率取数面(出卡前 · ≤ `_CANCEL_RATE_CAP`):卖出预案竞价腿闸用的票排最前 ⇒ 持仓 ∪ 持仓剧本;
    #   出卡后再按盯盘面补取(`_surface_cancel_rates` · 不封顶)。
    # 🪦 W5j(2026-11-23):原「清单 ∪ 梯队 ∪ 当日快照面(`#381`)∪ F0 下注漏斗(2026-08-17 选项 A)」随夜里买单退场摘掉 ——
    #   那几类服务的是买入闸与 F0 打分;`chip_persona` 读这一列照旧(`_persist_cancel_rates` 原样落),覆盖面变窄如实记回执。
    need_cancel: list[str] = []
    for p in plans:
        for leg in p.get("legs") or []:
            if str(leg.get("leg", "")).startswith("auction") and (
                (leg.get("mechanical_checks") or {}).get("cancel_rate_max") is not None
            ):
                need_cancel.append(str(p["code"]))
    need_cancel.extend(_fetch_desk_codes(today))
    cancel_cache: dict[str, float | None] = {}
    for code in dict.fromkeys(need_cancel):
        if len(cancel_cache) >= _CANCEL_RATE_CAP:
            logger.warning(
                f"auction_trigger · 撤单率票数超上限 {_CANCEL_RATE_CAP} · 余票跳子项(no silent caps)"
            )
            break
        cancel_cache[code] = _fetch_cancel_rate(code, today.isoformat())
    # ⭐ ISSUE-0816R 半(2026-08-16)· **取到了就落库,零额外配额**。
    #   `auction_snapshot_daily.cancel_rate` 这一列早就在(建表即有),真核 132 行**全 NULL** ——
    #   因为撤单率一直只活在上面这个内存 cache 里,用完即弃。
    #   而下游 `chip_persona.RETAIL_WEIGHTS.auction_cancel`(**权重 0.15**)硬编码读 None
    #   ⇒ 该维恒 null,置零测试实测 **0/226**。链条断在两处,而**数据本来就在取**。
    #   ⚠️ 刻意**不提 `_CANCEL_RATE_CAP`**:它是配额保护,而 iFinD 周配额已烧穿过两次
    #   (ISSUE-0813F,L2 三工具是全市场无免费替代的唯一源)。为一个 0.15 权重的信号
    #   去多拉两百只**我们并不交易的票**,风险与收益不成比例 —— 落的是「已经取了的那 8 只」。
    _persist_cancel_rates(today, cancel_cache)

    card_rows: list[str] = []
    stats = {"fired": 0, "rejected": 0, "missing": 0, "sell_fired": 0, "unarmed_note": 0}
    retry_pool: list[tuple[dict[str, Any], int, dict[str, Any]]] = []

    names = stock_names(
        sorted({str(p["code"]) for p in plans} | {str(x["code"]) for x in ledger_legs})
    )

    def _handle_verdict(
        plan: dict[str, Any], leg_idx: int, leg: dict[str, Any], v: LegVerdict
    ) -> None:
        code, side = str(plan["code"]), str(plan["side"])
        name = names.get(code, "")
        pid = str(plan["plan_id"])
        with db_session() as conn:
            record_leg_check(
                conn,
                pid,
                leg_idx,
                result=("pass" if v.outcome == "fire" else f"{v.outcome}:{v.reason_code}"),
                checked_at_iso=now_cn().isoformat(),
            )
        if v.outcome == "fire":
            with db_session() as conn:
                ok = transition_plan(conn, pid, to_status="triggered", actor="auction_trigger")
            # ⚠️ 批2 A-1(2026-08-09)· 卖出侧原本**一个执行参数都不给**(只有 v.detail):
            #   `_exec_params_line` 的 sell 分支在 DEC-173 收尾批就写好了「减到 X%/清仓」的正确口径,
            #   但生产上**根本到不了那段代码** —— 卖出侧压根没调它,是到不了的死代码。
            #   卖出与买入同样需要「减到多少 / 止损 / 限价 / 有效期」才下得了单(design_C §2.4 规则②
            #   没有把卖出侧排除在四要素之外)。
            stats["sell_fired" if side in ("sell", "reduce") else "fired"] += 1
            tag = "🔴【卖出激活】" if side in ("sell", "reduce") else "✅【激活】"
            extra_s = _exec_params_line(plan, leg)
            flag_s = f" ⚠{'/'.join(v.flags)}" if v.flags else ""
            _row = f"{tag}{code} {name} · {v.detail}{flag_s}\n   → {extra_s}"
            # 🔴 DEC-283 R9 · 竞价价也算到价(DEC-225)⇒ 全部到价腿先交执行官(同一张路由表 · DEC-332 §5.2 起含保护卖出腿)
            from src.core.arrival_router import defer_row, exit_role, routed_row_text

            _sell = side in ("sell", "reduce", "trim")
            _route, _aid = defer_row(
                path="auction",
                code=code,
                name=name,
                lines=[_row],
                action_on_fire="buy" if not _sell else "sell",
                origin=str(plan.get("origin") or ""),
                # 合入前复核 P2:竞价兑现腿与 close 路径同口径认 role(向上兑现 / 保护卖出都先交执行官 · DEC-332 §5.2)
                role=exit_role(dict(leg)) if _sell else None,
                plan_id=pid,
                leg=str(leg.get("leg") or "auction"),
                # W4d 回修二 G6(评审 R1-8):judge_leg_side 的两层依据一并给(预案腿 · 方向 = 这里判完的 side)
                tier=str(leg.get("tier") or "executable"),
                arm_side="sell" if _sell else "buy",
            )
            card_rows.append(routed_row_text(_route, code, name, _aid, _row))
            card_rows.extend(
                cycle_lines_for_decision(
                    plan.get("source_decision_id"), buy_side=side not in ("sell", "reduce", "trim")
                )
            )
            if not ok:
                logger.warning(f"auction_trigger · plan {pid} 状态迁移未生效(已非 armed?)")
        elif v.outcome == "reject":
            stats["rejected"] += 1
            card_rows.append(f"❌【放弃】{code} {name} · {v.detail}")
            card_rows.extend(
                cycle_lines_for_decision(
                    plan.get("source_decision_id"), buy_side=side not in ("sell", "reduce", "trim")
                )
            )
        else:
            stats["missing"] += 1
            card_rows.append(f"⚠️【数据缺失】{code} {name} · {v.detail} · 预案保持武装")
            card_rows.extend(cycle_lines_for_decision(plan.get("source_decision_id")))

    # plan 竞价腿(只剩卖出预案 · 买入预案在 Phase 2 开头已筛掉)
    for plan in plans:
        code = str(plan["code"])
        status = str(plan["status"])
        legs = plan.get("legs") or []
        auction_leg_ids = [
            (i, leg)
            for i, leg in enumerate(legs)
            if str(leg.get("leg", "")) in ("auction", "auction_exit")
        ]
        if not auction_leg_ids:
            continue
        if status == "provisional":
            stats["unarmed_note"] += 1
            card_rows.append(f"⏸【档案未就绪】{code} · provisional 未转 armed · 今日不激活")
            continue
        for i, leg in auction_leg_ids:
            # 🪦 W5j:腿级 hold「⏸【竞价腿已封】」(09:00 机械放行档只给买入单盖 `hold_reason`)随放行档退场删
            v = _eval_one_plan_leg(
                plan, i, leg, quotes, prev_amt, today, fuse_stampede, cancel_cache
            )
            if v.outcome == "data_missing" and v.retryable:
                retry_pool.append((plan, i, leg))
            else:
                _handle_verdict(plan, i, leg, v)

    # ledger t+1_auction 腿(overnight_stop 卖出核对等)
    for row in ledger_legs:
        code = str(row["code"])
        q = quotes.get(code)
        checks = dict(row.get("mechanical_checks") or {})
        # W5j 回修 1:方向只认台账层共用判法(腿型 / 写方 / arm_side 压过文案 · 与 14:48 · 盘中到价同一个函数)
        if judge_leg_side(row).eval_side == "sell":
            side = "sell"
            if "gap_stop_pct" not in checks and row.get("value") is not None:
                # below 型止损腿:value 即绝对止损价 → 转 gap_stop 语义由 eval 内比价不便,
                # 用价格线兜底:竞价价 ≤ value → fire
                price = (q or {}).get("price")
                prev_close = (q or {}).get("last_close")
                if price is None or price <= 0:
                    card_rows.append(f"⚠️【数据缺失】{code} · 双源无竞价数据 · 止损腿保持武装")
                    stats["missing"] += 1
                    with db_session() as conn:  # 2026-10-09 矩阵 G15:没核成也留痕
                        record_check(
                            conn,
                            int(row["trigger_id"]),
                            "auction0926_data_missing:no_auction_price@—",
                        )
                    continue
                with db_session() as conn:
                    record_check(
                        conn,
                        int(row["trigger_id"]),
                        f"auction0926_{'fire' if float(price) <= float(row['value']) else 'reject'}:price_line@{price}",
                    )
                if float(price) <= float(row["value"]):
                    with db_session() as conn:
                        mark_fired(conn, trigger_id=int(row["trigger_id"]), fired_price=price)
                        sync_mirror(conn, code)
                    stats["sell_fired"] += 1
                    gap_s = f"{(price / prev_close - 1) * 100:+.1f}%" if prev_close else "—"
                    # DEC-278 ⑦ · 隔夜止损腿(尾盘买单)带股数:卖的是昨日尾盘买入的那一笔
                    _es_raw = checks.get("exit_structure")
                    _es: dict[str, Any] = _es_raw if isinstance(_es_raw, dict) else {}
                    _sh = _es.get("shares") if row.get("leg") == "overnight_stop" else None
                    _qty = (
                        f" · 卖 {float(_sh):,.0f} 股(昨日尾盘买入那笔 · 🌙 隔夜止损)" if _sh else ""
                    )
                    _prow = f"🔴【卖出激活】{code} · 竞价 {gap_s} 破止损线 {row['value']}{_qty}"
                    from src.core.arrival_router import defer_row as _defer
                    from src.core.arrival_router import exit_role as _xr
                    from src.core.arrival_router import routed_row_text as _rrt

                    _r2, _aid2 = _defer(
                        path="auction",
                        code=code,
                        name=names.get(code, ""),
                        lines=[_prow],
                        action_on_fire=str(row.get("action_on_fire") or "sell"),
                        armed_by=str(row.get("armed_by") or ""),
                        role=_xr(dict(row)),
                        trigger_id=int(row["trigger_id"]),
                        plan_id=str(row["playbook_id"]) if row.get("playbook_id") else None,
                        leg=str(row.get("leg") or ""),
                        fired_price=price,
                        tier=str(row.get("tier") or "") or None,
                        arm_side=str(row.get("arm_side") or "") or None,
                    )
                    card_rows.append(_rrt(_r2, code, names.get(code, ""), _aid2, _prow))
                    card_rows.extend(cycle_lines_for_decision(row.get("source_decision_id")))
                else:
                    card_rows.append(f"·【持有】{code} · 竞价 {price} 未破止损线 {row['value']}")
                continue
        else:
            # 只剩观察档买入腿(advisory · executable 买腿在 Phase 2 开头已筛掉)走这一支,按买入侧求值出信息行。
            # (W5j 回修 1 之前「台账写着卖出、文案缺旧卖出标记」的腿也落到这里按买入求值 —— 判法统一后它走上面卖出那支)
            side = "buy"
        v = eval_auction_leg(
            code=code,
            checks=checks,
            quote=q,
            trade_date=today,
            amt_ratio=None,
            cancel_rate=None,
            ref_price=float(row["value"]) if row.get("value") is not None else None,
            track=row.get("track"),
            fuse_stampede=fuse_stampede,
            side=side,
        )
        with db_session() as conn:  # 2026-10-09 矩阵 G15:台账腿 09:26 的核对结论落账
            record_check(
                conn,
                int(row["trigger_id"]),
                f"auction0926_{v.outcome}:{getattr(v, 'reason_code', '') or ''}@{(q or {}).get('price', '—')}",
            )
        if v.outcome == "fire":
            with db_session() as conn:
                price = (q or {}).get("price")
                mark_fired(conn, trigger_id=int(row["trigger_id"]), fired_price=price)
                sync_mirror(conn, code)
            key = "sell_fired" if side == "sell" else "fired"
            stats[key] += 1
            emoji = "🔴【卖出激活】" if side == "sell" else "✅【激活】"
            _row = f"{emoji}{code} · {v.detail}(ledger#{row['trigger_id']})"
            from src.core.arrival_router import (  # DEC-283 R9 · 同一张路由表
                defer_row,
                exit_role,
                routed_row_text,
            )

            _route, _aid = defer_row(
                path="auction",
                code=code,
                name=names.get(code, ""),
                lines=[_row],
                action_on_fire=str(row.get("action_on_fire") or side),
                armed_by=str(row.get("armed_by") or ""),
                role=exit_role(dict(row)) if side in ("sell", "reduce", "trim") else None,
                trigger_id=int(row["trigger_id"]),
                plan_id=str(row["playbook_id"]) if row.get("playbook_id") else None,
                leg=str(row.get("leg") or ""),
                fired_price=(q or {}).get("price"),
                # W4d 回修二 G6(评审 R1-8):台账行的 tier / arm_side 一并给(否则 judge_leg_side 少两层依据)
                tier=str(row.get("tier") or "") or None,
                arm_side=str(row.get("arm_side") or "") or None,
            )
            card_rows.append(routed_row_text(_route, code, names.get(code, ""), _aid, _row))
            card_rows.extend(cycle_lines_for_decision(row.get("source_decision_id")))
        elif v.outcome == "reject":
            stats["rejected"] += 1
            card_rows.append(f"❌【放弃】{code} · {v.detail}(ledger#{row['trigger_id']})")
            card_rows.extend(cycle_lines_for_decision(row.get("source_decision_id")))
        else:
            stats["missing"] += 1
            card_rows.append(f"⚠️【数据缺失】{code} · {v.detail}(ledger#{row['trigger_id']})")
            card_rows.extend(cycle_lines_for_decision(row.get("source_decision_id")))

    # ── stale 重试(09:26:40 单批 · R1 P1-7)──
    if retry_pool:
        wait_s = _RETRY_AT_SECOND - (now_cn() - started).total_seconds()
        if wait_s > 0:
            time.sleep(min(wait_s, _RETRY_AT_SECOND))
        retry_codes = sorted({str(p["code"]) for p, _, _ in retry_pool})
        quotes.update(_fetch_quote_rows(retry_codes))
        for plan, i, leg in retry_pool:
            v = _eval_one_plan_leg(
                plan, i, leg, quotes, prev_amt, today, fuse_stampede, cancel_cache
            )
            if v.outcome == "data_missing" and v.retryable:
                v = LegVerdict("data_missing", "stale_after_retry", "快照重试后仍旧值 · 保持武装")
            _handle_verdict(plan, i, leg, v)

    # ── 持仓票跌停红行(防呆#4 kill 联动)──
    for code in sorted(holding_set):
        q = quotes.get(code)
        price, prev_close = (q or {}).get("price"), (q or {}).get("last_close")
        if price and prev_close and price > 0 and prev_close > 0:
            from src.fetch.plan_triggers import board_limit, limit_prices

            lim = board_limit(code)
            if lim:
                _, limit_down = limit_prices(float(prev_close), lim)
                if float(price) <= limit_down * 1.002:
                    card_rows.append(
                        f"🆘【持仓警报】{code} · 跌停开盘 · 立即核 kill 条件(卡外 ad-hoc)"
                    )

    card2_ok = _push_card2(today.isoformat(), card_rows, stats, phase, fuse_stampede)
    logger.info(f"auction_trigger · {today} · {stats} · rows={len(card_rows)} · card={card2_ok}")
    result: dict[str, Any] = {
        "archive": {k: archive[k] for k in ("codes_n", "written")},
        **stats,
        # W5j · 不再求值的买入预案 / 买入台账竞价腿条数(如实进回执 · 不上卡)
        "buy_plans_ignored": buy_ignored[0],
        "buy_ledger_legs_ignored": buy_ignored[1],
        # W5j 回修 1 · 筛掉的可执行买腿逐条明细 · 方向判不清、按卖出保护腿照常求值的 executable 腿
        "buy_ledger_legs_ignored_detail": buy_leg_detail,
        "executable_unknown_side_legs": unknown_side_detail,
    }
    if not card2_ok:
        # AUDIT-2026-08-20 B5:卡二推送失败必须进 job 返回值(`*_failed=True` →
        # registry 软失败检测 → 飞书告警)。此前失败只留一行 ERROR 日志,零读方。
        result["card2_push_failed"] = True
    try:
        result["cancel_rate_surface"] = _surface_cancel_rates(today, cancel_cache)
    except Exception as e:  # noqa: BLE001 · 只少盯盘面的撤单率(卡已推)
        logger.warning(f"auction_trigger · 盯盘面撤单率失败 · {type(e).__name__}: {e!s:.100}")
    return result


def _surface_cancel_rates(day: date_type, cache: dict[str, float | None]) -> dict[str, int]:
    """盯盘面(`watch_surface.load_surface` · DEC-338 起不由夜里的名单定:当下最强若干条线的成员 ∪ 持仓所在线成员 ∪ 持仓 ∪
    执行官当天点名 ∪ 面里线对应的行业 ETF · 竞价时当天还没有成员表 ⇒ 用最近一个交易日最后一拍的面)里出卡前没取到的票补取撤单率并落库.

    `read_plan` 读出的作战计划照传,但 `load_surface` 不读它(形参只为调用面不动)。
    不设票数上限(Q2 · 去 48);行情池烧穿时 `_fetch_cancel_rate` 自己短路(闩住直接返 None · 不白等)。返 {要补 · 取到}。"""
    from src.db.battle_plan import read_plan
    from src.fetch.watch_surface import load_surface

    with db_session() as conn:
        plan = read_plan(conn, day)
        surf, _notes = load_surface(conn, day, plan)
    extra = sorted(c for c in surf if c not in cache)
    got: dict[str, float | None] = {}
    for code in extra:
        got[code] = _fetch_cancel_rate(code, day.isoformat())
    cache.update(got)
    _persist_cancel_rates(day, got)
    n_ok = sum(1 for v in got.values() if v is not None)
    logger.info(f"auction_trigger · 盯盘面撤单率补取 {len(extra)} 只 · 取到 {n_ok}")
    return {"wanted": len(extra), "got": n_ok}


#: 卖出侧预案(`trade_plans.side` 闭集 buy / add / sell / reduce · `src/db/trade_plans.py:33`)
_SELL_SIDES: tuple[str, ...] = ("sell", "reduce")


def _is_buy_ledger_leg(row: dict[str, Any]) -> bool:
    """台账竞价窗腿是不是 DEC-338 已退役的**可执行买入**腿(W5j · 纯函数)= 台账层共用判法 `judge_leg_side(row).retired_buy`.

    W5j 回修 1:原来自带一套文案判法(不剔「买卖」、不认「离场」)且没有档位门 ⇒ 观察档买腿也被丢;
    现在三个扫描器同一个函数:executable ∧ 方向判出买 ⇒ 是;观察档(advisory)照旧求值。"""
    return bool(judge_leg_side(row).retired_buy)


def _split_ledger_legs(
    rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """竞价窗台账腿分三份(纯函数 · W5j 回修 1):(照常求值的, 筛掉的可执行买腿明细, 方向判不清的 executable 腿明细).

    写方已不产 executable 买腿 ⇒ 出现即异常:每条一行 warning 进明细(取的都是 `status='armed'` · 没有已 fired 的)。
    方向判不清(文案与 `arm_side` 都缺)的 executable 腿不筛,按卖出保护腿求值,同样一行 warning。
    """
    keep: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    unknown: list[dict[str, Any]] = []
    for row in rows:
        v = judge_leg_side(row)
        brief = {
            "trigger_id": row.get("trigger_id"),
            "code": str(row.get("code") or ""),
            "armed_by": str(row.get("armed_by") or ""),
            "leg": str(row.get("leg") or ""),
            "action": str(row.get("action_on_fire") or "")[:40],
        }
        if v.retired_buy:
            dropped.append(brief)
            logger.warning(
                f"auction_trigger · 筛掉可执行买腿 #{brief['trigger_id']} {brief['code']} armed_by={brief['armed_by']} "
                f"leg={brief['leg'] or '—'} 文案「{brief['action']}」(写方已不产 executable 买腿 ⇒ 出现即异常 · W5j)"
            )
            continue
        if v.side == "unknown" and str(row.get("tier") or "advisory") == "executable":
            unknown.append(brief)
            logger.warning(
                f"auction_trigger · executable 腿方向判不清 #{brief['trigger_id']} {brief['code']} "
                f"armed_by={brief['armed_by']}(文案与 arm_side 都缺)⇒ 不筛 · 按卖出保护腿求值(W5j 回修 1)"
            )
        keep.append(row)
    return keep, dropped, unknown


def _exec_params_line(plan: dict[str, Any], leg: dict[str, Any]) -> str:
    """执行参数四要素行(限价/仓位/止损/分仓)· 名/金额换算由渲染层(任务⑤)增强

    ⚠️ DEC-173 收尾批(2026-08-08 存量真核)· **卖出侧不能拿 target × split**:
    `target_position_pct` 是 DEC-163 目标权重制下的**终点权重**,不是「这次卖多少」。
    买入侧乘 split 有意义(竞价腿建 40% 目标仓 → 1.2%);卖出侧乘 split 是**没有语义的乘法**,
    而且真出过事:XXXXXX 那张 08-10 竞价减仓单 `tp=N · split=1` → 卡面渲染成
    **「仓位 0.0%」**(该显示「减到 3%」)· 存量里同款 5 处,3 处显示 0.0%。
    卖出侧改为直报终点权重(0 = 清仓),分仓单独一格显示,两个数字各说各的事。
    """
    parts: list[str] = []
    tp = plan.get("target_position_pct")
    split = leg.get("position_split_pct")
    side = str(plan.get("side") or "")
    if tp is not None:
        if side in ("sell", "reduce", "trim"):
            tp_pct = float(tp) * 100
            parts.append("清仓(目标 0%)" if tp_pct < 0.005 else f"减到 {tp_pct:.1f}%")
            # 分仓只有 ≥2 条腿时才有意义;单腿计划的 split 一律是全额,写出来只会添乱
            # (存量里单腿写 `split=1` 的有 4 处 —— 分数/百分数混淆,不猜意图,直接不显示)
            n_legs = len(plan.get("legs") or [])
            if n_legs >= 2 and split is not None and float(split) not in (0.0, 100.0):
                parts.append(f"本腿分仓 {float(split):.0f}%")
        else:
            pct = float(tp) * (float(split) / 100 if split else 1.0)
            # ⚠️ 批1 1.1:本处写法原本就是对的(把 pct 当 0-1 小数),但仍改调共用函数 ——
            #   目的不是修 bug,是**消灭「两种写法并存」**:同一字段两套读法时,
            #   新增读方等于掷硬币。留一个正确的孤例仍会诱导下一个人抄错的那个。
            parts.append(f"仓位 {format_position_pct(pct)}")
    # ⚠️ 批2 A-1(2026-08-09)· 补限价与有效期(design_C §2.4 规则② 四要素 · §6 卡一样板
    #   明写「限价≤21.35」)。限价由**计划价 + 已有滑点常量**推导,不要求写入侧多写字段 ——
    #   生产真核 @2026-08-09:23 条 executable 腿 limit_price 字段 0/23,靠写入侧补等于存量全废。
    #   竞价腿走模板占板比、没有单一计划价 ⇒ 推不出就不印(不臆造)。
    ref_px = leg.get("trigger_price") if leg.get("trigger_price") is not None else leg.get("value")
    if (
        lim := order_limit_price(_to_f(ref_px), is_sell=side in ("sell", "reduce", "trim"))
    ) is not None:
        parts.append(f"限价 {'≥' if side in ('sell', 'reduce', 'trim') else '≤'}{lim}")
    if leg.get("stop_price") is not None:
        # DEC-245 8.2:卡二每腿印止损**口径**(与执行卡 `_stop_line` 同一渲染口 · 未声明明写「按收盘价」)
        from src.core.exec_card import render_stop_basis_label
        from src.mcp_servers.trade_plan_tools import leg_checks_with_basis

        parts.append(
            f"止损 {leg['stop_price']}("
            f"{render_stop_basis_label(leg_checks_with_basis(leg), sell_down=side in ('sell', 'reduce', 'trim'))})"
        )
    if leg.get("price_band"):
        parts.append(f"带 {leg['price_band']}")
    if plan.get("expiry") is not None:
        exp = plan["expiry"]
        parts.append(f"有效期至 {exp.isoformat() if hasattr(exp, 'isoformat') else str(exp)[:10]}")
    parts.append(f"轨 {plan.get('track') or '—'}")
    if plan.get("source_decision_id"):
        parts.append(f"决策 {str(plan['source_decision_id'])[:8]}")
    return " · ".join(parts)


def _to_f(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _push_card2(
    today_iso: str,
    rows: list[str],
    stats: dict[str, int],
    phase: str | None,
    fuse_stampede: bool,
) -> bool:
    """卡二(§2.4 五段式)· 零激活也发(红线 9)· 推送失败只 log 不冒泡

    2026-08-20(AUDIT B1/B5):改走 `send_card_with_history` —— 卡二此前是全系统唯一
    两张(另一张卡三)不落 `alert_history` 的执行链关键卡,推没推只能翻 90 天日志;
    且失败被本函数吞掉后 job 返回值无标记 ⇒ registry 软失败检测永远看不见。
    """
    try:
        from src.feishu.alerts import send_card_with_history
        from src.feishu.cards import CardPayload

        n_act = stats["fired"] + stats["sell_fired"]
        title = f"🔔 竞价扳机 09:26 · {today_iso} · 激活 {n_act}"
        head = f"相位:{phase or '未知'} · 保险丝:{'🩸 踩踏' if fuse_stampede else '正常'}"
        body = rows if rows else ["今日无竞价窗预案 · 0 条腿核对(如实)"]
        payload = CardPayload(
            template="H",
            urgency="urgent" if n_act else "normal",
            title=title[:200],
            info_lines=[head, *body[:40]],
            guidance=[
                "到价腿(含止损)一律先交执行官裁(竞价价也算到价 · DEC-225 / DEC-332)· 尾盘扳机 14:48 见卡三",
                "机器判定(0 LLM)· 执行官的指令在行情可成交时由机器直接记成交(同一账本 · 不等用户确认 · DEC-332) · 现在是记账期 —— 真实下单在用户",
            ],
            project_action_block=(
                "⚡ 有疑问进 Claude Code「盘中作战台」(Code 标签页新会话说「开作战台」) · 输入「竞价扳机结果核对:"
                "对激活/放弃行给出预案 decision_id 级追溯与执行官裁定复核」(用户在作战台提意见:执行官先自己判断 · 一致即执行 · 分歧先说建议 ·用户坚持即照办)"
            ),
            priority="urgent" if n_act else "normal",
        )
        return send_card_with_history(payload, f"trigger_card2:{today_iso}") == "sent"
    except Exception as e:  # noqa: BLE001 · 推送失败不阻断台账主链
        logger.error(f"auction_trigger · 卡二推送失败 · {type(e).__name__}: {str(e)[:150]}")
        return False


@scheduled_job(
    trigger="cron",
    operation="auction_trigger",
    trading_day_only=True,
    hour=9,
    minute=26,
    day_of_week="mon-fri",
)
def job_auction_trigger() -> dict[str, object]:
    """每交易日 09:26 · 两阶段:竞价快照存档(批1 逻辑)+ 预案机械核对(批2)→ 卡二;
    派工单 C 组 C5.4:随后结算持仓次日预期表的「竞价后」那一次(09:25 竞价那一拍已落 · 失败只少这一段)."""
    out = run_auction_trigger()
    try:
        from src.db.expect_settlement import settle
        from src.db.pool import db_session as _dbs

        n = now_cn()
        with _dbs() as conn:
            res = settle(conn, n.date(), check_point="auction", now=n)
            conn.commit()
        if isinstance(out, dict):
            out["expect_settle_auction"] = res
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"auction_trigger · 次日预期表竞价后结算失败 · {type(e).__name__}: {e!s:.160}"
        )
    return out


__all__ = ["job_auction_trigger", "run_auction_trigger"]
