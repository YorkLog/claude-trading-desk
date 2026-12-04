"""哨兵卡一兜底(R1 §1.3 · 0-LLM)· 09:00

- 卡一兜底:哨兵未产卡一 → 从 trade_plans 机械渲染「未经隔夜核对版卡一」(卖出 / 保护腿照裁决执行 · fail-open 本来就 armed ·
  机械可核项读 06:57 预核包 · 美股读数一行)+ 到期未裁单点名(DEC-214 C-4 · 按状态直查)。
- 🪦 **09:00 机械放行档已删(W5j · 2026-11-23 · 重大修复「夜里不再出买单」)**:原 `run_mechanical_release` / `judge_release` /
  竞价腿封存 `_hold_auction_legs` / 放行腿 `_arm_legs`(DEC-211 §1.4 · 否决面全清的 born 买单 → armed)与卡面买入行、放行结论、
  放行补充卡都已删 —— 夜里不再出买单(W0-SPEC §6.1 `night.plan_gate` 已退役 · 设计稿 §16.1 第 1 行),本作业从此**不碰任何预案单的状态**。

🔴 **DEC-218 D4(2026-09-04)· 本文件原有的 04:30「研究会 0 张断流降级终态」兜底已整段删除**:
它机械写 `SEG_STATUS:` DONE 行,而那行被哨兵与备忘批当成真实终态(2026-08-02 同型事故)。
「庭有没有收工」现在只有一个出口 = `night_chain_status`(08:50 汇报 · 只读不写终态);
D14 第 4 条测试(`tests/unit/test_no_fabricated_terminal_state.py`)守着「0-LLM 不写终态」。
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import now_cn, today_cn
from src.db.ops_pause import paused_banner_line
from src.db.pool import db_session
from src.db.trade_plans import list_plans_for_date
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")


def _rerun_pointer() -> str:
    """09:00 机械版作战面卡末的补跑指路(审计 F3):今天没有作战计划 = 主干没收工 ⇒ 先续跑主干,哨兵补跑只会一行退.

    11-04 实证:主干整夜没开庭,卡末却指「补跑 overnight_sentinel」—— 哨兵开场要庭终稿 `SEG_STATUS: DONE`。
    """
    try:
        from src.db.battle_plan import read_plan

        with db_session() as conn:
            has_plan = read_plan(conn, today_cn()) is not None
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 两步都写
        logger.warning(f"council_watchdog · 作战计划读取失败 · {type(e).__name__}: {e!s:.100}")
        has_plan = False
    if has_plan:
        return "⚡ 补跑:Claude 桌面应用 Code 标签页 → Routines → overnight_sentinel → Run now"
    return (
        "⚡ 补跑:今天没有作战计划 = 夜链主干没收工 ⇒ 先 Routines → night_chain_trunk → Run now"
        "(读 ckpt 从最早未 DONE 段续跑)· 庭收工后再 Run now overnight_sentinel(只补买入侧)"
    )


def _paused_banner() -> str | None:
    """LLM 层停摆横幅(PLAN 8.1 · 判据本体 = `src.db.ops_pause.paused_banner_line` · W2-D 交付).

    契约:无生效停摆返 None(**不许塞空行**),有则返一行 markdown。
    ⚠️ try/except **不是合并前的占位**,是契约的一部分:横幅是信息面,读库失败一律
    fail-open 返 None —— 一张兜底卡不该因为查不到停摆登记就推不出去。
    """
    try:
        return paused_banner_line()
    except Exception as e:  # noqa: BLE001 · 读库失败 ⇒ 不印行,绝不拖垮兜底卡
        logger.debug(f"council_watchdog · 停摆横幅不可用(按无停摆处理)· {type(e).__name__}: {e}")
        return None


_OUTPUTS = Path("var/cowork_outputs")
#: 兜底卡本地回执目录(与 t_plan 回执同目录 · 测试可 monkeypatch 隔离)
_RECEIPT_DIR = Path("var/outputs")


def _is_trading_day(d: date) -> bool | None:
    """北京日 d 是否交易日 · **三态**:`True` / `False` / **`None` = 判不出**.

    🔴 **2026-09-03(PLAN 9.9)从 fail-open 改成 fail-closed + 判不出可分辨**。

    原实现在日历载入失败时 `return True`(「保守继续,不吞真断流」)。方向是错的:
    本函数的调用方 `run_sentinel_card_guard` **在返回 True 时会推一张紧急兜底卡**;
    （已删的 04:30 兜底更会写一行「0 张断流降级」终态 —— 2026-08-02 的真事故:一次直调
    伪造出这条降级终态,「当晚下游任务把它当真实证据写进判定链」。）
    ⇒ 日历坏掉时继续跑 = **在一个不知道今天是不是交易日的状态下伪造证据**,
    比漏一次断流危险得多。

    🔑 **但只改成 `False` 是不够的** —— 那会让「日历坏了」和「今天本来就不是交易日」
    在调用方眼里长得一模一样(SELF_CHECKS「持仓无保护腿告警」那一行早写死了这条纪律:
    **「没查成」与「查了没有」在卡面上必须不一样**)。⇒ 返回**三态**:
    调用方把 `None` 当成 skip(fail-closed),但 `reason` 印 `calendar_unavailable`
    并升 urgent,而不是静静地当成「今天休市」。
    """
    try:
        from src.calendar import trade_calendar as tc

        if not tc._CALENDAR_IN_MEMORY:
            tc.load_calendar_into_memory([d.year])
        return bool(tc.is_trading_day(d))
    except Exception as e:  # noqa: BLE001 · 判不出就说判不出,不替调用方猜
        logger.error(
            f"council_watchdog · 交易日判定失败 · **判不出**(fail-closed · 不产降级证据)· "
            f"d={d} · {type(e).__name__}: {e}"
        )
        return None


#: 🔴 DEC-214 C-4(2026-09-03 · PLAN 5.5)· 到期未裁单的**按状态直查**。
#:
#: 为什么必须单独一条查询,而不是并进兜底卡原有的取数口:
#: 原口径是 `list_plans_for_date(...)` **再按 `LIVE_STATUS` 筛**,而
#: `expired_recourt_pending` 是**终态**(0218 把它写进了唯一索引谓词 = 不占席位)
#: ⇒ 走那条路它**永远查不到**,而且不报错、不变红,只是每天少点名一次。
#: 🔑 可见性 ≠ 非终态:状态是账本事实,点名是推送职责 —— 把两者绑在一起,
#: 就是拿账本状态当待办清单(DEC-209 §根因第一层点名的老病)。
#: W5n 回修 R7:活单 / 卖出侧两个词表取单一真相(`trade_plans.LIVE_STATUS` · `pending_rulings.PLAN_SELL_SIDES`)
def _sql_in(values: Any) -> str:
    return ", ".join(f"'{v}'" for v in values)


from src.db.pending_rulings import PLAN_SELL_SIDES as _PLAN_SELL_SIDES  # noqa: E402
from src.db.trade_plans import LIVE_STATUS as _LIVE_STATUS  # noqa: E402

_LIVE_SQL_IN = _sql_in(_LIVE_STATUS)
_SELL_SIDES_SQL_IN = _sql_in(_PLAN_SELL_SIDES)

_SQL_RECOURT_PENDING = f"""
SELECT tp.plan_id, tp.code, COALESCE(s.name, tp.code) AS name, tp.side,
       tp.trade_date, d.realize_basis, d.realize_deadline, d.realize_window_td,
       'terminal' AS kind
FROM trade_plans tp
LEFT JOIN stocks s ON s.code = tp.code
LEFT JOIN decisions d ON d.decision_id = tp.source_decision_id
WHERE tp.status = 'expired_recourt_pending'
UNION ALL
-- 🔴 W5n 回修 R7(主会话裁定 C11):持有期保护腿不过期 ⇒ 15:25 不再把「仍持仓 ∧ 名下有活的下行保护腿」的卖出侧单收成
--    `expired_recourt_pending` —— 这里另接一个不依赖终态的判据,别让它因为单没收终态就从点名里消失:
--    活的卖出侧单 ∧ 来源买入裁决到期日已过 ∧ 仍持有 ∧ 到期日当天起没有庭的裁决。
--    两支按 `tp.status` 互斥(终态 vs `LIVE_STATUS`)⇒ 同一张单不会被点两次名;`kind` 分两句卡面话(`_recourt_pending_lines`)。
--    第二轮 S2:来源裁决口径与 15:25 ④.5(`close_trigger._SQL_EXPIRED_RECOURT_PENDING`)同(未作废 · stocks · 买入类 ·
--    非做T 隔离);庭的裁决按**北京日** `>=` 到期日算销账(到期日当晚 21:00 庭裁了 ⇒ 次日 09:00 不再点名)
SELECT tp.plan_id, tp.code, COALESCE(s.name, tp.code) AS name, tp.side,
       tp.trade_date, d.realize_basis, d.realize_deadline, d.realize_window_td,
       'held' AS kind
FROM trade_plans tp
LEFT JOIN stocks s ON s.code = tp.code
JOIN decisions d ON d.decision_id = tp.source_decision_id
WHERE tp.status IN ({_LIVE_SQL_IN})
  AND tp.side IN ({_SELL_SIDES_SQL_IN})
  AND d.domain = 'stocks' AND d.voided_at IS NULL
  AND d.action_type IN ('buy', 'conditional_buy')
  AND (d.t_isolated IS NOT TRUE)
  AND d.realize_deadline IS NOT NULL
  AND d.realize_deadline < (now() AT TIME ZONE 'Asia/Shanghai')::date
  AND EXISTS (SELECT 1 FROM holdings h WHERE h.code = tp.code AND h.closed_at IS NULL
                                      AND COALESCE(h.quantity_shares, 0) > 0)
  AND NOT EXISTS (SELECT 1 FROM decisions d2 WHERE d2.stock_code = tp.code AND d2.domain = 'stocks'
                    AND d2.voided_at IS NULL AND d2.task_id = 'daily_council'
                    AND (d2.decision_date AT TIME ZONE 'Asia/Shanghai')::date >= d.realize_deadline)
ORDER BY realize_deadline NULLS LAST, code
"""


def read_recourt_pending(conn: Any) -> list[dict[str, Any]]:
    """按状态直查到期未裁单(**不经 `LIVE_STATUS`** · 见上方注释)· 读失败返 []。"""
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_RECOURT_PENDING)
            return [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 读侧降级不冒泡(红线 9 兜底),但留痕
        logger.error(f"council_watchdog · 到期未裁单读取失败(本日不点名)· {type(e).__name__}: {e}")
        return []


def _recourt_row_lines(rows: list[dict[str, Any]]) -> list[str]:
    out = []
    for r in rows[:8]:
        _dl = r.get("realize_deadline")
        out.append(
            f"　· {r['code']} {r.get('name') or ''} · {r.get('side') or ''} · "
            f"到期 {_dl or '?'} · 依据 {r.get('realize_basis') or '缺'}"
            f"(T={r.get('realize_window_td') or '?'})"
        )
    if len(rows) > 8:
        out.append(f"　· …另 {len(rows) - 8} 张(全量走 query_pending_rulings)")
    return out


def _recourt_pending_lines(rows: list[dict[str, Any]]) -> list[str]:
    """到期未裁单 → 卡面点名行(纯函数 · 单测钉住「有行就印得出来」).

    W5n 第二轮 S2:按 `kind` 分两句 —— `terminal`(机器已收成 `expired_recourt_pending` · 腿已撤防)与
    `held`(仓还在 ⇒ 出场单与止损腿留着 · 到期日逐日顺延)。没带 `kind` 的行按 `terminal` 读(旧调用方)。
    """
    if not rows:
        return []
    terminal = [r for r in rows if str(r.get("kind") or "terminal") != "held"]
    held = [r for r in rows if str(r.get("kind") or "") == "held"]
    out: list[str] = []
    if terminal:
        out.append(
            f"🔴 **到期未裁 · 必办终态 {len(terminal)} 张**(DEC-214 C-4)—— 承诺已到期而昨晚无人裁,"
            "机器已把载体单收成终态、腿已撤防;**庭必须逐条补一个终态**:"
            "`exit` 离场 / `renew_with_new_thesis` 以新判断续期(DEC-289 P5:带新确认不记失败 · 无新确认记一次失败)。"
        )
        out.extend(_recourt_row_lines(terminal))
    if held:
        out.append(
            f"🔴 **兑现到期没人裁 · 仓还在 {len(held)} 张** —— 兑现到期没人裁 · 仓还在 ⇒ 出场单与止损腿留着"
            "(到期日逐日顺延)· 请持仓法庭裁离场或以新判断续期"
            "(`exit` / `renew_with_new_thesis` · DEC-289 P5)。"
        )
        out.extend(_recourt_row_lines(held))
    out.append(
        "　· 🔴 **「浮亏 X%」不是理由**(哲学 7 反怯懦③)—— 必办终态要的是**二选一**,"
        "不是必须卖;「绝不因近期没翻倍砍仓」守的是方向图论点,不是这笔 ≤10 天的下注。"
    )
    return out


_SENTINEL_DONE_RE = re.compile(r"^\s*SEG_STATUS:\s*DONE\b", re.MULTILINE)


def _sentinel_final_present(ymd: str, outputs: Path | None = None) -> bool:
    """哨兵今晨在不在场(09:00 兜底卡的唯一开关).

    D13 起哨兵只写一份终稿 `overnight_sentinel-<ymd>-final.md`,首屏 `SEG_STATUS: DONE` 才算在场
    (`WRITING` 占位 = 还在写 = 不在场);过渡期兼容旧 `-card1*.md`。
    🔴 首夜实证(2026-09-07 · DEC-218 §N N6):本函数此前只认 `-card1*` ⇒ 哨兵 08:43 已收工、
    09:00 仍推「哨兵未跑(未经隔夜核对版)」兜底卡且回执 `mode=mechanical`,与哨兵在场事实相反。
    """
    root = outputs or _OUTPUTS
    fin = root / f"overnight_sentinel-{ymd}-final.md"
    if fin.exists():
        try:
            head = fin.read_text(encoding="utf-8", errors="replace")[:600]
        except OSError as e:
            # 终稿在但读不出 ⇒ 按不在场处理会推「哨兵未跑」兜底卡,卡面原因是错的 ⇒ 真因必须留痕
            logger.warning(
                f"council_watchdog · 哨兵终稿读不出 {fin.name} · {type(e).__name__}: {e}"
            )
            head = ""
        if _SENTINEL_DONE_RE.search(head):
            return True
    return bool(list(root.glob(f"overnight_sentinel-{ymd}-card1*.md")))


def merge_same_side_plans(plans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """同标同向的活单合成一行(用户2026-09-07 拍板 A · 首夜回执 §5)· 纯函数.

    定义:**同标 · 同向 · 同目标权重 = 一个预案**,可以挂上下两条互斥腿(XXXXXX:09-03 那张 #1623 below 178
    + 09-07 那张 close 腿 ≥ 178,同一目标 8.0%);唯一索引按 `trade_date` 分席位,所以它们是两行 plan,
    卡上却只该是一行。目标权重不一致才是真冲突 —— 那由 `pending_rulings.same_side_target_conflict` 端进段 C。
    返回每组第一张(按 trade_date 最早)的副本,附 `_n_plans` / `_targets`。
    """
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for p in sorted(plans, key=lambda x: str(x.get("trade_date") or "")):
        groups.setdefault((str(p["code"]), str(p["side"])), []).append(p)
    out: list[dict[str, Any]] = []
    for members in groups.values():
        head = dict(members[0])
        head["_n_plans"] = len(members)
        head["_targets"] = sorted(
            {
                str(m.get("target_position_pct"))
                for m in members
                if m.get("target_position_pct") is not None
            }
        )
        out.append(head)
    return out


def _same_side_suffix(p: dict[str, Any]) -> str:
    n = int(p.get("_n_plans") or 1)
    if n <= 1:
        return ""
    targets = p.get("_targets") or []
    if len(targets) <= 1:
        tgt = f"同目标 {float(targets[0]) * 100:.1f}%" if targets else "同目标"
        return f" · {n} 张活单({tgt} · 上下互斥腿 = 一个预案)"
    return f" · ⚠️ {n} 张活单目标权重不一致({' / '.join(targets)})· 段 C 必收口其一"


# rule:holding.protection_rolls_daily
def run_sentinel_card_guard() -> dict[str, Any]:
    """09:00 · 哨兵卡一未产时的兜底卡(R1 §1.3)+ 到期未裁点名(DEC-214 C-4).

    🪦 09:00 机械放行档(DEC-211 §1.4)随 W5j 退场(2026-11-23):本函数**不迁移任何预案单的状态**。
    """
    # ⚠️ 2026-08-03 治本(同上)· 非交易日无执行窗,不该推「卡一兜底」紧急卡 · 直调同挡
    _td = _is_trading_day(today_cn())
    if _td is None:
        logger.error(
            f"council_watchdog · {today_cn()} **交易日判不出** ⇒ 不推卡一兜底(fail-closed)· "
            f"若今天真是交易日且哨兵缺席,这一次兜底没发生,需要人核日历载入"
        )
        return {"status": "skip", "reason": "calendar_unavailable", "urgent": True}
    if not _td:
        logger.info(f"council_watchdog · {today_cn()} 非交易日 · 无执行窗 · skip 卡一兜底")
        return {"status": "skip", "reason": "non_trading_day"}
    ymd = f"{today_cn():%Y%m%d}"
    sentinel_present = _sentinel_final_present(ymd)
    with db_session() as conn:
        plans = list_plans_for_date(conn, today_cn())
        # 🔴 DEC-214 C-4 · 与活单**并列**的第二个来源(按状态直查 · 见 `_SQL_RECOURT_PENDING`)
        recourt_rows = read_recourt_pending(conn)
    # ⭐ v6 组T 顺手修(2026-08-27):默认返回含历史 expired 单,兜底卡上一排死单
    #   冒充「照裁决执行」是噪音——只列活单(LIVE_STATUS 单一真相,不硬写状态串)。
    from src.db.trade_plans import LIVE_STATUS

    plans = [p for p in plans if str(p.get("status")) in LIVE_STATUS]
    # 🔴 DEC-214 C-4:**活单为空不等于没事要说**。到期未裁单是终态 ⇒ 上面那道
    #    `LIVE_STATUS` 筛天然把它滤掉;若这里照旧 `if not plans: return`,
    #    C-4 唯一的出口就被静默关掉了(不报错、不变红,只是每天少点名一次)。
    if not plans and not recourt_rows:
        return {"status": "no_plans", "action": "none"}
    if not plans:
        _push_recourt_only_card(ymd, recourt_rows)
        return {
            "status": "recourt_pending_only",
            "action": "card_pushed",
            "recourt_pending_n": len(recourt_rows),
        }

    from src.fetch.auction_trigger import stock_names

    names = stock_names(sorted({str(p["code"]) for p in plans}))

    # ⭐ v6 组T 升级(2026-08-27 · T1-② 全量机械核对版):哨兵缺席时不再一律
    #   「未经隔夜核对 · 建议放弃」——05:58 机械预核包(mechanical_precheck_daily
    #   scope='sentinel_am')已核完停牌/跳空/kill/美股降档,兜底卡按机械结论渲染:
    #   机械三类全清 = 「唯公告语义未核」;任一 hit = 点名命中项。预核也缺 = 旧文案。
    pre_by_code: dict[str, dict[str, str]] = {}
    us_line = ""
    try:
        from src.db.mechanical_precheck import MARKET_CODE, read_precheck

        with db_session() as conn:
            pre_rows = read_precheck(conn, trade_date=today_cn(), scope="sentinel_am")
        for r in pre_rows:
            if r["code"] == MARKET_CODE:
                if r["check_kind"] == "us_shock":
                    det = r.get("detail") or {}
                    us_line = (
                        # DEC-277 ③′:市场级不拦 ⇒ 档位只剩 none / shock_reading(旧档进 legacy_level 影子账本)
                        f"美股读数:worst {det.get('worst_pct')}% · 档={det.get('degrade_level', 'none')}"
                        + (
                            f"(旧闸本会 {det['legacy_level']} · 不拦)"
                            if det.get("legacy_level") not in (None, "none")
                            else ""
                        )
                        if r["verdict"] != "no_data"
                        else "美股读数:no_data"
                    )
                continue
            pre_by_code.setdefault(str(r["code"]), {})[str(r["check_kind"])] = str(r["verdict"])
    except Exception as e:  # noqa: BLE001 · 预核读取失败 → 退回旧文案,不拖垮兜底卡
        logger.warning(f"council_watchdog · 预核包读取失败退回旧文案: {e}")

    # 🪦 W5j(2026-11-23):09:00 机械放行档(DEC-211 §1.4 · born 买单 → armed)与卡面买入行 / 放行结论已删 ——
    #    夜里不再出买单;本作业从此不碰任何预案单的状态,卡面只剩卖出 / 保护行与到期未裁点名。
    sell_rows: list[str] = []
    for p in merge_same_side_plans(plans):
        if str(p["side"]) not in ("sell", "reduce"):
            continue
        label = f"{p['code']} {names.get(str(p['code']), '')}".rstrip()
        line = f"{label} [{p.get('track') or '—'}] status={p['status']}{_same_side_suffix(p)}"
        sell_rows.append(f"🔴 {line} · **照裁决庭裁决执行**(fail-open 已武装)")
    mode_line = (
        "⚠️ 哨兵未跑(09:00 兜底 · **机械核对版**:停牌/跳空/kill 已由 06:45 预核包核过)"
        if pre_by_code
        else "⚠️ 哨兵未跑(09:00 本地兜底)· 以下预案**未做四类白名单核对**"
    )
    body = [
        # 🔴 PLAN 8.1 · 停摆窗内「哨兵没跑」是已登记的预期(W2-D `ops_pause` 提供)
        *([b] if (b := _paused_banner()) else []),
        mode_line,
        *([us_line] if us_line else []),
        "── 卖出/保护(照常执行)──",
        *(sell_rows or ["(无)"]),
        # 🔴 DEC-214 C-4 · 到期未裁单点名(按状态直查 · 与活单并列,不经 LIVE_STATUS)
        *(["── 到期未裁 · 必办终态 ──"] if recourt_rows else []),
        *_recourt_pending_lines(recourt_rows),
    ]
    # 🔴 DEC-287 G-3 / L-5(2026-10-14):「今日作战面送没送到」读**送达账**(`alert_history` `battle_face:<日>`),
    #    不再按「终稿文件在不在」判会话在不在(M2 族)。
    from src.fetch.desk_face_cards import battle_face_pushed_today, push_battle_face, read_final

    face_ok = battle_face_pushed_today(today_cn())
    if sentinel_present:
        if not face_ok:
            # 终稿 DONE 了但推送器没推出作战面(推送器挂 / 新卡失败)⇒ 这里补一张(带哨兵首屏)
            push_battle_face(today_cn(), sentinel_md=read_final("overnight_sentinel", ymd))
        # 🔴 DEC-214 C-4:到期未裁单**卡一里也没有**(哨兵读的是活单)⇒ 有就补一张小卡,没有就彻底静默
        #    (零噪声 ≠ 静默 · 红线 9 禁的是「有事不报」)。
        if recourt_rows:
            _push_recourt_only_card(ymd, recourt_rows)
        return _write_guard_receipt(
            ymd,
            mode="sentinel_present",
            plans=plans,
            card_ok=bool(recourt_rows),
            us_line=us_line,
            body=[],
            result={"status": "ok", "action": "face_checked"},
        )
    # 🔴 DEC-287 L-5:哨兵缺席 ⇒ 09:00 推**机械版今日作战面**(手机第 ① 档),原「卡一兜底」正文整段并进它的展开区
    #    (同一件事一张卡 · 换载体不砍内容 · 原卡键 `card:D:⚠️ 卡一兜底…` 不再单推)。作战面已送达 ⇒ 不重推。
    try:
        if face_ok:
            card_ok = True
        else:
            from src.feishu.tiers import delivered_ok

            st = push_battle_face(
                today_cn(),
                mechanical=True,
                extra_lines=[
                    "── 兜底明细(原「卡一兜底」· 卖出 / 保护照裁决执行)──",
                    *body[:30],
                    _rerun_pointer(),
                ],
            )
            card_ok = delivered_ok(st) or str(st).startswith(("queued", "already_delivered"))
    except Exception as e:  # noqa: BLE001
        card_ok = False
        logger.error(f"council_watchdog · 机械版作战面失败 · {type(e).__name__}: {str(e)[:120]}")

    # 🔴 本地回执(v6-T 2026-08-27 · `t_plan_dashboard_receipt` 同范式)
    #
    # **为什么非要它**:兜底卡走 `dispatch.send_card`,而该路径**不写 `alert_history`**
    # (2026-08-27 真核:今晚两张 t_plan urgent 卡在该表零行)⇒ 卡推了什么**只存在于飞书**,
    # 本地与 PG 都查不到。后果与 DEC-175 §6.7 仪表盘那个「成功路径本地什么都看不见」同型:
    # 事后无法复核「那天兜底卡到底给了什么结论」,而这恰是哨兵缺席日**唯一**到达用户的判据。
    # 令「回执存在 ⟺ 本段真跑过」,且 `mode` 三态把「走机械版 / 退回旧文案 / 没跑」分开
    # ——三者在飞书之外原本长得一模一样。
    # ⚠️ 只写回执不改推送行为;失败不拖垮主链(推卡已完成)。
    return _write_guard_receipt(
        ymd,
        mode="mechanical" if pre_by_code else "legacy_copy",
        plans=plans,
        card_ok=card_ok,
        us_line=us_line,
        body=body,
        result={
            "status": "fallback_card1",
            "plans": len(plans),
            "card_sent": card_ok,
        },
    )


def _write_guard_receipt(
    ymd: str,
    *,
    mode: str,
    plans: list[dict[str, Any]],
    card_ok: bool,
    us_line: str,
    body: list[str],
    result: dict[str, Any],
) -> dict[str, Any]:
    """本地回执(哨兵在场 / 缺席两条路共用 · 失败不拖垮已完成的推送).

    ⚠️ `mode` **四态**:`mechanical`(缺席 + 预核在)/ `legacy_copy`(缺席 + 无预核)/
    `sentinel_present`(哨兵在场 · 只核了作战面送达与到期未裁)/ 无回执(= 本段根本没跑)。
    (原 `buy_verdicts` / `mechanical_release` 两格随 09:00 机械放行档 DEC-338 退役删除 · W5j)
    """
    try:
        import json as _json

        _RECEIPT_DIR.mkdir(parents=True, exist_ok=True)
        (_RECEIPT_DIR / f"sentinel_card_guard_receipt_{ymd}.json").write_text(
            _json.dumps(
                {
                    "trade_date": f"{today_cn()}",
                    "mode": mode,
                    "plans_live": len(plans),
                    "card_sent": card_ok,
                    "us_line": us_line or None,
                    "body": body,
                    "generated_at": now_cn().isoformat(),
                },
                ensure_ascii=False,
                indent=1,
            ),
            encoding="utf-8",
        )
    except Exception as e:  # noqa: BLE001 · 回执失败不影响已完成的推送
        logger.warning(f"council_watchdog · 兜底卡回执写入失败(推送不受影响): {e}")
    return result


def _push_recourt_only_card(ymd: str, rows: list[dict[str, Any]]) -> None:
    """到期未裁单**独立**兜底卡(DEC-214 C-4)· 活单为空或哨兵在场时走它。

    🔴 它存在的全部理由:`expired_recourt_pending` 是终态 ⇒ 任何「先取活单」的取数口
    都看不见它。少这张卡的表现是**每天少点名一次**,不报错、不变红。
    """
    if not rows:
        return
    try:
        from src.feishu.cards import CardPayload
        from src.feishu.dispatch import send_card

        send_card(
            CardPayload(
                template="D",
                urgency="urgent",
                title=f"🔴 到期未裁 · 必办终态 {len(rows)} 张 · {ymd}",
                info_lines=_recourt_pending_lines(rows)[:30],
                guidance=[
                    "逐条补终态:exit 离场 / renew_with_new_thesis 以新判断续期(带新确认不记失败 · DEC-289 P5)",
                    "「浮亏 X%」不是理由 —— 必办终态要的是二选一,不是必须卖",
                ],
                project_action_block=(
                    "⚡ 今晚夜链裁决庭段 A 必办队列会自动接(`query_pending_rulings`);"
                    "等不到今晚就在投研对话里说「补终态:按 DEC-214 C-4 逐条给 exit / renew_with_new_thesis」"
                    "(Cowork 裁决庭 Project 已随 DEC-266 退役)"
                ),
                priority="urgent",
            ),
            # 语义键(2026-10-14 · W2-1 交回):看门狗告警进【自检上次真响】分母(不传 ⇒ 归业务卡族看不见)
            history_alert_key="council_watchdog_recourt",
        )
    except Exception as e:  # noqa: BLE001 · 推卡失败不拖垮主链,但必须留痕
        logger.error(f"council_watchdog · 到期未裁卡推送失败 · {type(e).__name__}: {str(e)[:120]}")


@scheduled_job(
    trigger="cron",
    operation="sentinel_card_guard",
    trading_day_only=True,
    # DEC-218 D1(2026-09-04):09:00 → 09:00 —— 哨兵 07:30 起(重启点 08:30),放行档只补它没放的;
    # 09:00 固定北京时刻,九月过渡期先于哨兵第二槽跑,不冲突(仍在 09:15 作战台包与 09:26 竞价扳机之前)
    hour=9,
    minute=0,
    day_of_week="mon-fri",
)
def job_sentinel_card_guard() -> dict[str, object]:
    """每交易日 09:00 · 卡一送达兜底(哨兵死时 trade_plans 卖出 / 保护行机械渲染 · R1 §1.3)+ 到期未裁点名"""
    return run_sentinel_card_guard()


__all__ = [
    "job_sentinel_card_guard",
    "read_recourt_pending",
    "run_sentinel_card_guard",
]


def read_sentinel_guard_receipt(day: date | None = None) -> dict[str, Any]:
    """18:20 日报读口(`pending_work #333` · 2026-09-11)—— 09:00 卡一兜底当天的回执一行.

    「今天哨兵在场」「今天缺席走了机械版」「今天这段根本没跑」三者在日报上必须长得不一样(43.1)。
    🪦 原「放行档三档没盖全 ⇒ urgent」随 09:00 机械放行档退场删(W5j · 2026-11-23);读到旧回执里的
    `mechanical_release` 格不再解读(只印 mode / 预案数 / 卡送没送)。非交易日回执缺是正常的,由调用方决定印不印。
    """
    import json as _json

    d = day or today_cn()
    path = _RECEIPT_DIR / f"sentinel_card_guard_receipt_{d:%Y%m%d}.json"
    if not path.exists():
        return {
            "status": "absent",
            "trade_date": d.isoformat(),
            "urgent": False,
            "digest_line": f"哨兵卡一兜底 {d} **无回执**(09:00 段没跑 · 非交易日属正常)",
        }
    try:
        doc = _json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        return {
            "status": "unreadable",
            "trade_date": d.isoformat(),
            "urgent": True,
            "error": f"{type(e).__name__}: {str(e)[:160]}",
            "digest_line": f"⚠️ 哨兵卡一兜底 {d} 回执读不出({type(e).__name__})",
        }
    mode = str(doc.get("mode") or "?")
    line = (
        f"哨兵卡一兜底 {d} · mode **{mode}** · 预案 {doc.get('plans_live', 0)}"
        f" · 卡 {'已推' if doc.get('card_sent') else '未推'}"
    )
    return {
        "status": "ok",
        "trade_date": d.isoformat(),
        "mode": mode,
        "urgent": False,
        "digest_line": line,
    }
