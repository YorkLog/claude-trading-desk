"""18:20 运维日报 · DEC-287 L11 新段与「投资读数移出」(2026-10-13 用户拍板 · B-2(略)).

新增六段(读的全是现成表 · 0 新调用):
| 段 | 读什么 |
|---|---|
| 【段 C 指令复盘】 | `desk_directives`(发 / 照做 / 否 / 未回 · 快核拒)× `desk_arrival_pending`(到价 · 裁定分布 · 90 秒超时直推 · 待裁) |
| 【三段账】 | `playbook_outcomes` 三段行(夜里照做 / 指令照做 / 实际成交 · 写方 19:10 ⇒ 18:20 读到的是上一交易日)|
| 【底线读数】 | `account_equity_daily`(当日 / 本周权益 · 停手线距离)· `battle_plan_daily.gear_effective` · `env_intraday_state` 快闸 · `env_gear_daily` 明日机器锚 |
| 【两源对照】 | D.7 · `src/fetch/two_source_parity.py`(由调用方拼) |
| 【额度】 | 问财周池 `ifind_wc_call_daily`(本周累计 ÷ 15,000 · ≥80% 🔴)· 其余六池在原【iFinD 配额】段 |
| 【重启次数】 | `alert_history` `scheduler_restart_in_window` 今日行数 · `.state/pm2_restart_counts.json` |

移出日报需处置(L-8 · L11 §3.2 · 是投资读数不是运维告警 · 无处置人):对冲触发四条 · 闲置现金 · 主线名单轮换 ⇒
落 `var/outputs/invest_readings-<日>.md`(周会 / 庭段 A 读 · 一键可达 · 不删一个字)。
每段读失败只印「本段没读成(不是全正常)」,不毁整卡。
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row

from src.analytics import env_gear as eg
from src.core.logging import get_logger

logger = get_logger("fetch")

_ROOT = Path(__file__).resolve().parents[2]
INVEST_READINGS_DIR = _ROOT / "var" / "outputs"
#: 问财周池上限(iFinD 问财 · 每周一重置 · L11 §1.1)
WENCAI_WEEKLY_CAP = 15_000
WENCAI_RED_RATIO = 0.8
_SEP = "──────────"


def _pct(v: Any, nd: int = 2) -> str:
    try:
        return f"{float(v) * 100:+.{nd}f}%"
    except (TypeError, ValueError):
        return "—"


def _rows(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def _safe(title: str, fn: Any, *a: Any) -> list[str]:
    try:
        return list(fn(*a))
    except Exception as e:  # noqa: BLE001 · 段降级如实报
        logger.warning(f"ops_digest_desk · {title} 读取失败 · {type(e).__name__}: {e!s:.120}")
        return [f"{_SEP}\n【{title}】⚠️ 本段没读成({type(e).__name__})—— 不是全正常"]


# ── 段 C 指令复盘 ───────────────────────────────────────────────────────────
def desk_review_lines(conn: Any, d: date) -> list[str]:
    drs = _rows(
        conn,
        "SELECT dd.code, dd.action, dd.task_id, dd.user_response, dd.quick_check->>'ok' AS qc_ok, "
        "dd.quick_check->>'line' AS qc_line, dd.fill_status, dd.basis_kind, dd.fill_detail->>'reason_cn' AS fill_why "
        "FROM desk_directives dd "
        # 2026-10-23:被改挂取代(作废)的旧指令不进段 C 复盘(否则记成一张「未回」)
        "JOIN decisions d ON d.decision_id = dd.decision_id AND d.voided_at IS NULL "
        "WHERE dd.trade_date = %s ORDER BY dd.created_at",
        (d,),
    )
    arr = _rows(
        conn,
        "SELECT status, verdict, count(*) AS n FROM desk_arrival_pending WHERE trade_date = %s "
        "GROUP BY 1, 2 ORDER BY 1, 2",
        (d,),
    )
    # 🔴 2026-11-16 R3②(#1216 · 11-13 #62):到期行分「90 秒内没裁」与「看窗到期」(窗内裁过「看」· 不是没裁),
    #    到期之后补判 / 尾盘必答答过的另数(到价行 `facts.late_answers` · 晚裁 · 晚裁指令)—— 原写法把看窗到期也念成「90 秒内未裁」
    from src.core.arrival_router import LATE_ANSWERED_SQL, WATCH_EXPIRED_SQL

    tmo = _rows(
        conn,
        f"SELECT count(*) FILTER (WHERE NOT {WATCH_EXPIRED_SQL}) AS n_none, "
        f"count(*) FILTER (WHERE {WATCH_EXPIRED_SQL}) AS n_watch, "
        f"count(*) FILTER (WHERE {LATE_ANSWERED_SQL}) AS n_answered, "
        f"count(*) FILTER (WHERE NOT {WATCH_EXPIRED_SQL} AND NOT {LATE_ANSWERED_SQL}) AS n_none_open "
        "FROM desk_arrival_pending WHERE trade_date = %s AND status = 'timeout_pushed'",
        (d,),
    )
    tm = tmo[0] if tmo else {}
    # 🔴 #1017:执行官撤回的指令(同一个作废口径 · 上面不计)单列条数 —— 段 C 照复盘「发得对不对 · 撤得对不对」
    wdn = _rows(
        conn,
        "SELECT dd.code, dd.action FROM desk_directives dd JOIN decisions d ON d.decision_id = dd.decision_id "
        "WHERE dd.trade_date = %s AND d.voided_at IS NOT NULL AND starts_with(COALESCE(d.void_reason, ''), 'desk_withdraw') "
        "ORDER BY dd.created_at",
        (d,),
    )
    resp: dict[str, int] = {}
    for r in drs:
        k = str(r.get("user_response") or "未回")
        resp[k] = resp.get(k, 0) + 1
    qc_bad = [r for r in drs if str(r.get("qc_ok")).lower() == "false"]
    wtxt = " / ".join(f"{w.get('code')} {w.get('action')}" for w in wdn[:6])
    n_arr = sum(int(a["n"]) for a in arr)
    verdicts: dict[str, int] = {}
    timeouts = awaiting = 0
    for a in arr:
        if a["status"] == "timeout_pushed":
            timeouts += int(a["n"])
        elif a["status"] == "awaiting_ai":
            awaiting += int(a["n"])
        if a.get("verdict"):
            verdicts[str(a["verdict"])] = verdicts.get(str(a["verdict"]), 0) + int(a["n"])
    # 🔴 DEC-332 ⑤:直接成交期 = 成交 / 未成交(原因)/ 撤回 / 用户坚持(没有照做 / 否 / 未回这一步 · 旧日照旧)
    fs_rows = [r for r in drs if r.get("fill_status")]
    if fs_rows:
        why: dict[str, int] = {}
        for r in fs_rows:
            if r.get("fill_status") in ("resting", "expired_unfilled"):
                k2 = str(r.get("fill_why") or "未到价")
                why[k2] = why.get(k2, 0) + 1
        n_fill = sum(1 for r in fs_rows if r.get("fill_status") == "filled")
        n_void = sum(1 for r in fs_rows if r.get("fill_status") == "voided")
        n_ins = sum(1 for r in fs_rows if str(r.get("basis_kind") or "") == "user_insist")
        resp_txt = (
            f"(成交 {n_fill} · 未成交 {sum(why.values())}"
            + (f" · 成交已冲正 {n_void}" if n_void else "")
            + (f"〔{' / '.join(f'{k} {v}' for k, v in sorted(why.items()))}〕" if why else "")
            + (f" · 用户坚持 {n_ins}" if n_ins else "")
            + ")"
        )
    else:
        resp_txt = (
            f"(照做 {resp.get('followed', 0)} · 否 {resp.get('vetoed', 0)} · "
            f"未回 {resp.get('no_reply', 0) + resp.get('未回', 0)})"
        )
    out = [
        f"{_SEP}\n【段 C 指令复盘 · {d}】指令 {len(drs)}"
        + resp_txt
        + (f" · 执行官撤回 {len(wdn)}({wtxt})" if wdn else "")
        + f" · 快核拒 {len(qc_bad)} · 到价 {n_arr}"
        f"(裁定 {' / '.join(f'{k} {v}' for k, v in sorted(verdicts.items())) or '—'}"
        f" · 到期 {timeouts}〔90 秒内未裁 {int(tm.get('n_none') or 0)} · 看窗到期 {int(tm.get('n_watch') or 0)}"
        f" · 到期后补判 / 尾盘必答 {int(tm.get('n_answered') or 0)}〕(DEC-332 起买入腿到期未成交) · 待裁 {awaiting})"
    ]
    n_none, n_open = int(tm.get("n_none") or 0), int(tm.get("n_none_open") or 0)
    if n_none:
        out.append(
            f"　⚠️ 到价 {n_none} 次执行官 90 秒内未裁"
            + (f"(其中 {n_none - n_open} 次之后补判)" if n_none > n_open else "")
            + " —— 段 C 当晚逐条看是不是座位空了"
        )
    for r in qc_bad[:8]:
        out.append(f"　· 快核拒 {r['code']} {r['action']} · {str(r.get('qc_line') or '')[:80]}")
    return out


# ── 三段账 ─────────────────────────────────────────────────────────────────
def three_section_lines(conn: Any, d: date) -> list[str]:
    from src.fetch.three_section_ledger import SECTION_LABELS

    rows = _rows(
        conn,
        "SELECT section, max(basis_date) AS last_d, count(*) AS n, "
        "count(*) FILTER (WHERE outcome = 'executed') AS ex, "
        "count(*) FILTER (WHERE t1_ret IS NOT NULL) AS n_t1, avg(t1_ret) AS t1 "
        "FROM playbook_outcomes WHERE section IS NOT NULL AND basis_date >= %s GROUP BY section",
        (d - timedelta(days=14),),
    )
    if not rows:
        return [f"{_SEP}\n【三段账】近 14 天无行(写方 19:10 · 首个开庭夜之后才有)"]
    out = [f"{_SEP}\n【三段账 · 近 14 天 · 写方 19:10 ⇒ 读到的是上一交易日为止】"]
    for r in sorted(rows, key=lambda x: str(x["section"])):
        out.append(
            f"　· {SECTION_LABELS.get(str(r['section']), r['section'])}:{r['n']} 行 · 可成交 / 成交 {r['ex']}"
            f" · t1 有值 {r['n_t1']}"
            # t1_ret 存的是**百分数**(-9.58 = −9.58% · close_trigger ④ 同一口径)
            + (f"(均 {float(r['t1']):+.2f}%)" if r.get("t1") is not None else "")
            + f" · 最新 {r['last_d']}"
        )
    out.append(
        "　t1 空 = 未到 T+1 或照做也成交不了的 expired 行(语义见数据字典 playbook_outcomes.t1_ret)"
    )
    return out


# ── 底线读数 ───────────────────────────────────────────────────────────────
# rule:env.signals_5_6
# rule:floors.new_exposure
# rule:floors.stop_lines
def floor_lines(conn: Any, d: date) -> list[str]:
    # 🔴 D.12 M3:停手线读数复用快核同一套口径(`desk_floors.equity_baselines` / `pnl_vs` / `week_stop_active`
    #    · 自然周 · 扣本金流)—— 原「近 6 行滚动 · 不扣本金流」与快核是两个数,读的人分不清哪个在拦单
    from src.core.quick_check import DAY_STOP_PCT, WEEK_STOP_PCT
    from src.db.accounts import account_equity
    from src.db.desk_floors import equity_baselines, pnl_vs, week_stop_active

    b = equity_baselines(conn, "main", d)
    eq_rows = _rows(
        conn,
        "SELECT equity FROM account_equity_daily WHERE account_id = 'main' AND trade_date = %s",
        (d,),
    )
    eq = float(eq_rows[0]["equity"]) if eq_rows else account_equity("main")
    dp = pnl_vs(b.get("prev_equity"), eq, b.get("flow_today") or 0.0)
    wp = pnl_vs(b.get("week_base_equity"), eq, b.get("flow_week") or 0.0)
    day_s = (
        f"{_pct(dp)}(停手线 {DAY_STOP_PCT:.0%} · 距 {_pct(dp - DAY_STOP_PCT)})"
        if dp is not None
        else "—(昨收权益缺)"
    )
    week_s = (
        (
            f"本周 {_pct(wp)}(自然周 · 扣本金流 · 停手线 {WEEK_STOP_PCT:.0%})"
            + (" · ⛔ 本周停手已触发" if week_stop_active(b, eq) else "")
        )
        if wp is not None
        else "本周 —(上周收盘权益缺)"
    )
    from src.db.env_gear_store import quick_gate_status_text

    plan = _rows(
        conn, "SELECT gear, gear_effective FROM battle_plan_daily WHERE plan_date = %s", (d,)
    )
    st = _rows(
        conn,
        "SELECT quick_gate_hit, quick_gate_at, quick_gate_readings, last_loss_n FROM env_intraday_state WHERE trade_date = %s",
        (d,),
    )
    nxt = _rows(
        conn,
        "SELECT for_trade_date, machine_gear, quick_gate_close FROM env_gear_daily WHERE as_of_date = %s",
        (d,),
    )
    g = plan[0] if plan else {}
    s0 = st[0] if st else {}
    n0 = nxt[0] if nxt else {}
    return [
        f"{_SEP}\n【底线读数 · {d}】当日权益 {day_s} · {week_s}",
        f"　· 档位:夜定 {g.get('gear') or '—'} → 收盘有效 {g.get('gear_effective') or '—'}"
        f" · 市场亏钱闸盘中锁 {quick_gate_status_text(s0)}"
        f"(最新亏钱信号 {s0.get('last_loss_n') if s0 else '—'}/{len(eg.LOSS_SIGNALS)})",
        f"　· 明日机器锚:{n0.get('machine_gear') or '—(20:01 market_panorama 后才有)'}"
        + (
            " · 🧊 收盘亏钱信号 ≥3 ⇒ 明日开盘锁(相邻两拍 0 个机器放)"
            if n0.get("quick_gate_close")
            else ""
        ),
    ]


# ── 额度 ──────────────────────────────────────────────────────────────────
def wencai_week_used(rows: list[dict[str, Any]], d: date) -> int:
    """本 ISO 周(周一起)问财调用合计(纯函数)."""
    monday = d - timedelta(days=d.weekday())
    return sum(int(r.get("n_calls") or 0) for r in rows if monday <= r["call_date"] <= d)


def quota_lines(conn: Any, d: date) -> list[str]:
    monday = d - timedelta(days=d.weekday())
    rows = _rows(
        conn,
        "SELECT call_date, caller, n_calls FROM ifind_wc_call_daily WHERE call_date >= %s AND call_date <= %s",
        (monday, d),
    )
    used = wencai_week_used(rows, d)
    ratio = used / WENCAI_WEEKLY_CAP
    by: dict[str, int] = {}
    for r in rows:
        by[str(r["caller"])] = by.get(str(r["caller"]), 0) + int(r.get("n_calls") or 0)
    top = sorted(by.items(), key=lambda x: -x[1])[:5]
    mark = "🔴" if ratio >= WENCAI_RED_RATIO else "·"
    from src.fetch.ifind_etf_fund import first_ready_line
    from src.fetch.margin_first_ready import first_ready_line as margin_ready_line

    ready = first_ready_line()
    margin_ready = margin_ready_line()
    return [
        f"{_SEP}\n【额度 · 问财周池】{mark} 本周 {used:,} / {WENCAI_WEEKLY_CAP:,}({ratio:.0%})"
        f" · 周一重置 · 前五 {' · '.join(f'{k} {v}' for k, v in top) or '—'}",
        "　(iFinD 六池见【iFinD 配额】段 · 本行是问财唯一账 `ifind_wc_call_daily` 的第一个读方)",
        *([f"　{ready}"] if ready else []),
        *([f"　{margin_ready}"] if margin_ready else []),
    ]


# ── 重启次数 ─────────────────────────────────────────────────────────────
def restart_lines(conn: Any, d: date) -> list[str]:
    rows = _rows(
        conn,
        "SELECT count(*) AS n, string_agg(to_char(created_at AT TIME ZONE 'Asia/Shanghai', 'HH24:MI'), ' ' "
        "ORDER BY created_at) AS t FROM alert_history WHERE alert_key LIKE 'scheduler_restart%%' "
        "AND (created_at AT TIME ZONE 'Asia/Shanghai')::date = %s",
        (d,),
    )
    n = int((rows[0] if rows else {}).get("n") or 0)
    pm2 = "—"
    p = _ROOT / ".state" / "pm2_restart_counts.json"
    try:
        if p.exists():
            pm2 = "; ".join(
                f"{k} {v}" for k, v in json.loads(p.read_text(encoding="utf-8")).items()
            )[:200]
    except Exception as e:  # noqa: BLE001
        pm2 = f"读取失败({type(e).__name__})"
    return [
        f"{_SEP}\n【重启次数 · {d}】关键窗内调度器重启告警 {n}"
        + (f"({(rows[0] or {}).get('t')})" if n else "")
        + f" · pm2 累计 {pm2}"
    ]


# ── 段 C 打分 · 裁量对错率(DEC-287 D.8 改口径 · D-1 段 C 当晚逐条打分的机器读数)───────────────
def _has_column(conn: Any, table: str, col: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM information_schema.columns WHERE table_name = %s AND column_name = %s",
        (table, col),
    ).fetchone()
    return row is not None


def direction_right(action: str, t1_ret: Any) -> bool | None:
    """指令方向对不对(纯函数 · 只看 T+1 · 百分数):买 / 加 ⇒ t1 > 0 对;卖 / 减 ⇒ t1 < 0 对;t1 空 ⇒ None(不计)."""
    try:
        r = float(t1_ret)
    except (TypeError, ValueError):
        return None
    a = str(action or "")
    if a in ("buy", "add", "conditional_buy"):
        return r > 0
    if a in ("sell", "reduce", "trim", "clear", "exit"):
        return r < 0
    return None


def discretion_lines(conn: Any, d: date, *, days: int = 7) -> list[str]:
    """近 N 日盘中指令照做(三段账 intraday_directive 段)按指令依据分:方向对错率 · n.

    🔴 假设(DEC-287 · W1-A A.4):`desk_directives.basis_kind ∈ {hard_clause, discretion, reading_shift}` 由 W1-A 加列;
    本分支看不到 ⇒ 列不在时整体归「未分类」并如实印(不猜)。只念趋势与 n(DEC-226 · 不裁不改阈值)。
    """
    has_bk = _has_column(conn, "desk_directives", "basis_kind")
    bk = "dd.basis_kind" if has_bk else "NULL::text"
    rows = _rows(
        conn,
        f"SELECT COALESCE({bk}, '未分类') AS bk, dd.action, po.t1_ret FROM playbook_outcomes po "
        "JOIN desk_directives dd ON dd.decision_id = po.decision_id "
        "WHERE po.section = 'intraday_directive' AND po.basis_date > %s AND po.basis_date <= %s",
        (d - timedelta(days=days), d),
    )
    agg: dict[str, list[bool]] = {}
    pending = 0
    for r in rows:
        ok = direction_right(str(r["action"]), r.get("t1_ret"))
        if ok is None:
            pending += 1
            continue
        agg.setdefault(str(r["bk"]), []).append(ok)
    head = f"{_SEP}\n【段 C 打分 · 裁量对错率 · 近 {days} 日】(指令照做 T+1 方向 · 只念趋势与 n · 不裁)"
    if not agg:
        return [
            head,
            f"　· 暂无可计行(t1 未到 / 照做不可成交 {pending} 行)"
            + ("" if has_bk else " · basis_kind 列未上(W1-A)"),
        ]
    out = [head]
    for k, v in sorted(agg.items()):
        out.append(f"　· {k}:对 {sum(v)}/{len(v)}({sum(v) / len(v):.0%})")
    out.append(
        f"　· t1 未到 / 不可成交 {pending} 行不计"
        + ("" if has_bk else " · basis_kind 列未上(W1-A)⇒ 全部「未分类」")
    )
    return out


def desk_sections(conn: Any, d: date) -> list[str]:
    """六段里的五段(两源对照由 `two_source_parity` 另拼)· 每段独立降级."""
    out: list[str] = []
    for title, fn in (
        ("段 C 指令复盘", desk_review_lines),
        ("三段账", three_section_lines),
        ("段 C 打分", discretion_lines),
        ("底线读数", floor_lines),
        ("额度", quota_lines),
        ("重启次数", restart_lines),
    ):
        out += _safe(title, fn, conn, d)
    return out


def _holdings_cap_n(conn: Any, rows: list[dict[str, Any]], eq: Any, gear: Any) -> str:
    """持仓只数上限一格(DEC-341 · `sizing.holdings_count_dynamic` · 与快核同一个纯函数 `max_holdings_actual`:
    ceil(机器档上限 ÷ 全部持仓的实际平均仓位)夹 4 ~ 10 · 12-03 B-6)· 每只市值 = 这一段同一份占比 × 权益(`active_exposure`)·
    占比读不到退成本 · 市值与成本都读不到 ⇒ 「只数上限读不到 · 记缺」(不拿 0 充数);整格算不成 ⇒ 「上限没算成」(不退回固定只数)."""
    from src.feishu.night_base_map import holdings_cap

    try:
        e = float(eq) if eq else None
        pos = []
        for r in rows:
            if not r.get("code"):
                continue
            sh, cp = r.get("quantity_shares"), r.get("cost_price")
            pos.append(
                {
                    "code": str(r.get("code")),
                    "market_value": (float(r["exposure_pct"]) * e)
                    if (e and r.get("exposure_pct") is not None)
                    else None,
                    # 占比读不到 ⇒ 退成本(股数 × 成本价 · 函数印「按成本算」);两样都没有 ⇒ 整格「读不到 · 记缺」(不拿 0 充数 · 评审 12-04 S-6)
                    "cost_value": (float(sh) * float(cp)) if (sh and cp) else None,
                    "price_basis": "holding_table" if r.get("exposure_pct") is not None else "cost",
                }
            )
        cap = float(gear["machine_cap_pct"]) if gear else None
        res = holdings_cap(conn, None, [], e, cap, positions=pos)  # type: ignore[arg-type]
        if res.get("n") is None:
            miss = res.get("missing_codes") or []
            return f"—(只数上限读不到 · 记缺:{len(miss)} 只持仓市值与成本都读不到 · 不拿 0 充数)"
        return str(res["n"])
    except Exception as e:  # noqa: BLE001 · 这一格读失败不毁整段
        logger.warning(f"ops_digest_desk · 只数上限没算成 · {type(e).__name__}: {e!s:.120}")
        return "上限没算成"


# rule:env.gear_system_new_only
# rule:sizing.single_cap
# rule:sizing.holdings_count_dynamic(只数上限 = 快核同一个纯函数 · 只报数)
def cash_concentration_lines(conn: Any) -> list[str]:
    """现金 · 档位 · 单票集中度一段(只报数 · 不出建议 · 2026-10-18 周会 `#953`).

    周会 spec §5 与庭段 A 第 0 格要读「闲置现金与档位并排 · 集中度」,而投资读数文件此前只有对冲四条
    (闲置现金那行只在现金 ≥50 万时才印 · 是逆回购提示)+ 方向级暴露 ⇒ 现金 919 元的夜里两格都读不到。
    口径:占比 = `holdings.active_exposure()` 派生真占比(唯一该当占比读的键)· 档位上限 = 机器档上限,管全部持仓
    (DEC-332 §5.3 全系统仓 · DEC-287 H-2 系统 / 自主拆分退役)· 单只上限 `position_sizing.SINGLE_CAP`
    · 持仓只数上限 = `position_sizing.max_holdings_actual`(快核同一个纯函数:机器档上限 ÷ 现有持仓的实际平均仓位 · 夹在 4 ~ 10 ·
    这里用机器档、不含周停手线降一档与本单 ⇒ 只作读数)。能不能买以快核为准,本段不判。读失败如实写「没读成」。
    """
    from src.analytics.env_gear import gear_label
    from src.analytics.position_sizing import SINGLE_CAP
    from src.db.holdings import active_exposure

    head = "──────────\n【💰 现金 · 档位 · 单票集中度】(只报数 · 不出建议 · 能不能买以快核为准)"
    try:
        ex = active_exposure()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT for_trade_date, machine_gear, machine_cap_pct FROM env_gear_daily "
                "ORDER BY as_of_date DESC LIMIT 1"
            )
            gear = cur.fetchone()
    except Exception as e:  # noqa: BLE001 · 读失败只少这一段,不毁整份文件
        logger.warning(f"ops_digest_desk · 现金集中度段读取失败 · {type(e).__name__}: {e!s:.120}")
        return [
            head,
            f"　🔴 本段没读成({type(e).__name__})· 如实缺位,勿当作「现金充足 / 集中度正常」",
        ]
    rows = ex.get("rows") or []
    eq, cash = ex.get("equity"), ex.get("cash")
    total = float(ex.get("total_pct") or 0)
    cash_s = f"{cash:,.0f} 元" if cash is not None else "—"
    cash_pct = f" = 权益 {cash / eq:.2%}" if cash is not None and eq else ""
    if gear:
        cap = float(gear["machine_cap_pct"])
        gear_s = (
            f"机器档 {gear_label(gear['machine_gear'])}(上限 {cap:.0%} · 用于 {gear['for_trade_date']})"
            " ⇒ 档位 = 顺势账的预算表(顺势账的买入:全部持仓 + 在途买入 + 本单 ≤ 档 · 逆向账 / 事件账只受程序底线 · "
            "`env.gear_system_new_only`)"
        )
    else:
        gear_s = "机器档 —(env_gear_daily 无行)"
    out = [
        head,
        f"　· 现金 main {cash_s}{cash_pct} · 实仓 {total:.2%} · {gear_s}",
    ]
    if ex.get("equity_incomplete"):
        out.append(
            "　⚠️ 至少一行占比是回落口径或权益缺 ⇒ 下面的单票占比只可粗看(查 holdings 的 quantity_shares / current_price)"
        )
    singles = []
    for r in sorted(rows, key=lambda x: -float(x.get("exposure_pct") or 0)):
        pct = float(r.get("exposure_pct") or 0)
        flag = "🔴 " if pct > SINGLE_CAP else ""
        tail = (
            f" > 单只上限 {SINGLE_CAP:.0%}(冻结加仓 · 可卖 · 何时降由用户定)"
            if pct > SINGLE_CAP
            else ""
        )
        singles.append(f"{flag}{r.get('code')} {r.get('name') or ''} {pct:.1%}{tail}")
    out.append(
        "　· 单票:"
        + (" · ".join(singles) if singles else "无持仓")
        + f" · 持仓 {len(rows)}/{_holdings_cap_n(conn, rows, eq, gear)} 只"
    )
    over = [r for r in rows if float(r.get("exposure_pct") or 0) > SINGLE_CAP]
    for r in sorted(over, key=lambda x: -float(x.get("exposure_pct") or 0)):
        pct = float(r.get("exposure_pct") or 0)
        loss = f"{pct * eq * 0.10 / 10_000:,.1f} 万" if eq else "—(权益缺)"
        out.append(
            f"　· 🔴 {r.get('code')} {r.get('name') or ''} 下一个 −10% ⇒ 账户再亏 {loss}(占权益 {pct * 0.10:.1%})"
        )
    return out


def write_invest_readings(
    d: date, lines: list[str], *, out_dir: Path | None = None, header_note: str | None = None
) -> str | None:
    """移出日报的投资读数 → `var/outputs/invest_readings-<日>.md`(周会 / 庭段 A 读)· 返相对路径.

    2026-10-18(`#953`):文件末尾固定追加「现金 · 档位 · 单票集中度」一段(`cash_concentration_lines` · 现读 PG)。
    `header_note`(工单 2026-11-24 第二轮 R13-a):件头标题下加一句(22:5x 净值快照落库后重出那一版写「… 净值快照落库后重出」)。
    同一天再写 = 覆盖(18:20 那一版被当晚重出那一版替换)。组行在 `ops_digest.write_invest_readings_file`(两个写方共用)。
    """
    base = out_dir or INVEST_READINGS_DIR
    try:
        extra: list[str] = []
        try:
            from src.db.pool import db_session

            with db_session() as conn:
                extra = cash_concentration_lines(conn)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"ops_digest_desk · 现金集中度段失败 · {type(e).__name__}: {e!s:.120}")
            extra = ["──────────\n【💰 现金 · 档位 · 单票集中度】🔴 本段没读成 · 如实缺位"]
        base.mkdir(parents=True, exist_ok=True)
        p = base / f"invest_readings-{d.isoformat()}.md"
        p.write_text(
            f"# 投资读数 · {d}(DEC-287 L-8 / L11 · 从 18:20 运维日报移出 · 周会 / 庭段 A 读)\n\n"
            + (f"> {header_note}\n\n" if header_note else "")
            + "\n".join([*(lines or ["(今日无投资读数行)"]), *extra])
            + "\n",
            encoding="utf-8",
        )
        try:
            return str(p.relative_to(_ROOT)).replace("\\", "/")
        except ValueError:
            return str(p)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest_desk · 投资读数文件写失败 · {type(e).__name__}: {e!s:.120}")
        return None


__all__ = [
    "WENCAI_WEEKLY_CAP",
    "direction_right",
    "discretion_lines",
    "desk_review_lines",
    "desk_sections",
    "floor_lines",
    "quota_lines",
    "restart_lines",
    "three_section_lines",
    "wencai_week_used",
    "write_invest_readings",
]
