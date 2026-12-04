"""环境档落库与读口(DEC-283 R1 / R2 · 0-LLM)· 判据在 `src/analytics/env_gear.py`,本模块只管存取.

- `env_gear_daily`:收盘口径机器锚(写方 `market_panorama` 20:01 · 同一份 `compute_frame` 读数)
- `env_intraday_state`:市场亏钱闸的盘中锁(锁存 · 相邻两拍亏钱信号 0 个机器放 · 再 ≥3 再锁 · 2026-11-16 R1 `env.loss_gate`)+ 放行记录
  (`quick_gate_readings.releases` · 开盘锁的放行也记在这里 —— 没有作战计划的交易日放行记录写不进计划行)+ 09:25 竞价全景摘要
  (写方 `intraday_readings_job` / `auction_panorama`)

读方:证据包环境档锚页 · `record_battle_plan`(夜里 AI 定档的机器锚)· 快核(`src/db/desk_floors.py`)·
MCP `query_battle_plan` · 就绪包。

⚠️ DEC-283 钦定(2026-10-11)· 重大变更需用户当场拍板 · 详见
docs/decisions/DEC-283-shortterm-desk-night-strategy-intraday-executor-2026-10-11.md §2.2 R1 / R2
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from psycopg.rows import dict_row

from src.analytics import env_gear as eg
from src.core.logging import get_logger

logger = get_logger("db")

_CN_TZ = timezone(timedelta(hours=8))


def next_trading_day_db(conn: Any, d: date) -> date:
    """d 之后最近的交易日(读 `trade_calendar`)· 日历缺 ⇒ 退下一个工作日(周历近似 · 不猜节假日)."""
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT min(trade_date) AS d FROM trade_calendar WHERE trade_date > %s AND is_trading_day",
                (d,),
            )
            row = cur.fetchone()
        if row and row.get("d"):
            return row["d"]
    except Exception as e:  # noqa: BLE001 · 日历读不到不阻塞,退周历近似并留痕
        logger.warning(f"env_gear_store · trade_calendar 读取失败,退周历近似 · {e!s:.120}")
    n = d + timedelta(days=1)
    while n.weekday() >= 5:
        n += timedelta(days=1)
    return n


#: `env_gear_daily.readings` 里两个非信号键(DEC-330 B2 · 不改表结构):慢档原值 · 快通道说明(只在快通道把档抬上去时写)
READ_SLOW_GEAR = "慢档"
READ_FAST_LANE = "冰点修复快通道"
#: 派工单 E2 读方换滚动:这一天亏钱闸用的门槛与出处(滚动 / 写死值 · 只在调用方传了逐日门槛表时写 · 不传 ⇒ 没有这个键 · 与原来逐位相同)
READ_LOSS_THRESHOLDS = "亏钱闸门槛"
#: `env_intraday_state.last_readings` 里的非信号键(收尾 A ⑬ · M038 后半):这一拍全 A 快照的主来源(`market_snapshot.dominant_source`)·
#: 走应急口那一拍读数格据此标出来(市场对象卡此刻版 · `object_cards.quote_emergency_mark`)· 不改表结构 · 信号求值只读 READING_KEYS 不受影响
READ_QUOTE_SOURCE = "行情来源"


# rule:env.signals_5_6
# rule:env.ice_repair_fast_lane
def build_daily_rows(
    feat: Any,
    days: list[Any],
    loss_thresholds_by_day: Mapping[Any, Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """`market_panorama.compute_frame` 的读数表 → `env_gear_daily` 行(纯函数 · 不含 for_trade_date).

    慢档要近 5 日:按 `feat` 全段(含暖窗)逐日求环境档信号,再对 `days` 每天取截至当天的近 5 日均值 ——
    与 `scripts/env_gear_replay.py` 同口径(`rolling(5, min_periods=3)`)。
    🔴 DEC-330 B2:`machine_gear` = max(慢档, 冰点修复快通道下限 `env_gear.ice_repair_floor`);慢档原值记 `readings[READ_SLOW_GEAR]`。
    🔴 2026-11-12(用户拍板):快通道下限 = max(防守, min(剔除窗口内冰点日重算的档, 正常))⇒ 机器锚 = 原 5 日均档 · 防守地板 ·
    剔冰点重算档(封顶正常)三者取高;抬了才写 `readings[READ_FAST_LANE]`(冰点 · 修复日 · 重算档 · 原 5 日均档一句说清)。
    🔴 派工单 E2 读方换滚动:`loss_thresholds_by_day` = {feat 的日: `rolling_thresholds.loss_threshold_entry` 的返回}(含暖窗那几天 ·
    慢档 5 日均里每一天都按它自己那天的门槛求值)· 判法不变只换门槛 · 某天没给 ⇒ 那天写死值;
    给了表 ⇒ `readings[READ_LOSS_THRESHOLDS]` 记这一天用的门槛与出处;不给表(回放脚本)⇒ 与原来逐位相同。
    """
    idx = list(feat.index)
    loss_ns: list[int] = []
    win_ns: list[int] = []
    results: list[eg.SignalResult] = []
    for d in idx:
        row = feat.loc[d]
        th = None if loss_thresholds_by_day is None else loss_thresholds_by_day.get(d)
        r = (
            eg.evaluate({k: row.get(k) for k in eg.READING_KEYS})
            if th is None
            else eg.evaluate({k: row.get(k) for k in eg.READING_KEYS}, thresholds=th)
        )
        results.append(r)
        loss_ns.append(r.loss_n)
        win_ns.append(r.win_n)
    out: list[dict[str, Any]] = []
    want = set(days)
    for i, d in enumerate(idx):
        if d not in want:
            continue
        # 涨停池没数的日子(`compute_frame` 用 dropna(涨停家数) 剔)不出锚
        if results[i].readings.get(eg.K_LIMIT_UP) is None:
            continue
        lo = max(0, i - eg.SLOW_WINDOW + 1)
        gear, l5, w5 = eg.slow_gear(loss_ns[lo : i + 1], win_ns[lo : i + 1])
        slow = gear or "normal"
        # 🔴 DEC-330 B2 · 冰点修复快通道:窗口里的冰点已被修复、之后无新冰点 ⇒ 下限 = max(防守, 剔冰点日重算档)
        #    (2026-11-12 · 非冰点日 < 2 ⇒ 只留防守地板)· 再与慢档取高 = 三者取高
        floor, floor_note = eg.ice_repair_floor(idx[lo : i + 1], results[lo : i + 1])
        g = eg.gear_max(slow, floor)
        r = results[i]
        # 慢档与快通道说明并进 readings(读方按键取 · 印面「冰点 X 已被 Y 修复 ⇒ 剔冰点重算 = Z(原 5 日均 = W)」)· 不改表结构
        rd_out: dict[str, Any] = {**r.readings, READ_SLOW_GEAR: slow}
        if g != slow:
            rd_out[READ_FAST_LANE] = floor_note
        if loss_thresholds_by_day is not None:
            th_d = loss_thresholds_by_day.get(d)
            used = eg.loss_threshold_defaults()
            if th_d:
                used.update({k: float(v) for k, v in th_d.items() if k in used and v is not None})
            rd_out[READ_LOSS_THRESHOLDS] = {
                "source": str((th_d or {}).get("_source") or "写死值(读不到)"),
                "values": used,
                "basis": dict((th_d or {}).get("_basis") or dict.fromkeys(used, "unread")),
            }
        out.append(
            {
                "as_of_date": d,
                "loss_hits": r.loss_hits,
                "win_hits": r.win_hits,
                "loss_n": r.loss_n,
                "win_n": r.win_n,
                "loss5": None if l5 is None else round(l5, 3),
                "win5": None if w5 is None else round(w5, 3),
                "window_n": i + 1 - lo,
                "machine_gear": g,
                "machine_cap_pct": eg.GEAR_CAP_PCT[g],
                "quick_gate_close": r.quick_gate,
                "readings": rd_out,
            }
        )
    return out


_SQL_UPSERT_DAILY = """
INSERT INTO env_gear_daily (as_of_date, for_trade_date, loss_hits, win_hits, loss_n, win_n, loss5, win5,
    window_n, machine_gear, machine_cap_pct, quick_gate_close, readings, source, computed_at, served_basis)
VALUES (%(as_of_date)s, %(for_trade_date)s, %(loss_hits)s, %(win_hits)s, %(loss_n)s, %(win_n)s, %(loss5)s,
    %(win5)s, %(window_n)s, %(machine_gear)s, %(machine_cap_pct)s, %(quick_gate_close)s, %(readings)s,
    'market_panorama', now(), 'served')
ON CONFLICT (as_of_date) DO UPDATE SET for_trade_date = EXCLUDED.for_trade_date,
    loss_hits = EXCLUDED.loss_hits, win_hits = EXCLUDED.win_hits, loss_n = EXCLUDED.loss_n,
    win_n = EXCLUDED.win_n, loss5 = EXCLUDED.loss5, win5 = EXCLUDED.win5, window_n = EXCLUDED.window_n,
    machine_gear = EXCLUDED.machine_gear, machine_cap_pct = EXCLUDED.machine_cap_pct,
    quick_gate_close = EXCLUDED.quick_gate_close, readings = EXCLUDED.readings, computed_at = now(),
    served_basis = 'served'
"""
#: 🔴 全盘复盘 12-03 C-3(M023):服务日已经开始的行**不再覆盖**(当时服务的那一版留着)· 表里没有这一行才补写并标 late_fill
_SQL_LATE_FILL = """
INSERT INTO env_gear_daily (as_of_date, for_trade_date, loss_hits, win_hits, loss_n, win_n, loss5, win5,
    window_n, machine_gear, machine_cap_pct, quick_gate_close, readings, source, computed_at, served_basis)
VALUES (%(as_of_date)s, %(for_trade_date)s, %(loss_hits)s, %(win_hits)s, %(loss_n)s, %(win_n)s, %(loss5)s,
    %(win5)s, %(window_n)s, %(machine_gear)s, %(machine_cap_pct)s, %(quick_gate_close)s, %(readings)s,
    'market_panorama', now(), 'late_fill')
ON CONFLICT (as_of_date) DO NOTHING
"""

#: 服务日几点起这一行算「已在服务」(上午场 08:40 开场读计划与机器锚之前 · 之后的整窗重算只进版本库 · C-3 · M023)
#: 判据五件:定义 = 机器锚那一行冻结的时刻 · 口径 = 服务日北京时刻 · 初值来源 = 上午场任务 08:40 开场(`endgame_plan_am`)前 10 分钟 ·
#: 修正触发 = 上午场开场时刻改了 · A 类(时刻常数 · 不滚动)
SERVE_FREEZE_AT = time(8, 30)
#: 版本库里的 ledger 名
VERSION_LEDGER = "env_gear_daily"


def serve_cut(for_trade_date: date) -> datetime:
    """服务日 `for_trade_date` 的冻结时刻(北京 · 带时区)."""
    return datetime.combine(for_trade_date, SERVE_FREEZE_AT, tzinfo=_CN_TZ)


# rule:lookback.append_only
def write_daily_rows(
    conn: Any,
    rows: list[dict[str, Any]],
    *,
    now: datetime | None = None,
    report: dict[str, Any] | None = None,
) -> int:
    """写机器锚 ⇒ 处理了几行.

    🔴 全盘复盘 12-03 C-3(M023 · M045):每晚整窗重算照算,但**服务日已开始**(`now ≥ 服务日 08:30`)的行不再覆盖 ——
    它是当时服务的那一版;重算出来的这一版只追加进版本库(`ledger_row_versions` · ledger=`env_gear_daily` · 内容没变不追加)。
    还在服务日之前的行(今晚算的明天那一行 · 同夜补跑)照旧覆盖写、标 `served_basis='served'`;表里根本没有的旧日子补写一行、标 `late_fill`。

    🔴 评审建议 4(12-03):「没覆盖」要看得见 —— `report`(给了就填)= {applied 覆盖写了几行 · late_filled 补写几行 ·
    frozen 服务日已开始而没覆盖几行 · frozen_diff [这几天服务版与这一次重算的档位不同:as_of_date · for_trade_date · served · recomputed]}。
    服务日开始之后补跑(如 09:00 发现 20:01 算错)不改服务版是设计(它就是当时服务的那一版 · 盘中纠正走执行官改档 `gear_log`),
    但调用方据此把 `frozen_diff` 印进回执与日志,不再「回执照样 30 行、表里那一行没变」。"""
    from src.core.time_utils import now_cn
    from src.db.ledger_versions import append_versions

    t = now or now_cn()
    n = 0
    rep: dict[str, Any] = {"applied": 0, "late_filled": 0, "frozen": 0, "frozen_diff": []}
    for r in rows:
        ftd = next_trading_day_db(conn, r["as_of_date"])
        params = {
            **r,
            "for_trade_date": ftd,
            "loss_hits": json.dumps(r["loss_hits"], ensure_ascii=False),
            "win_hits": json.dumps(r["win_hits"], ensure_ascii=False),
            "readings": json.dumps(r["readings"], ensure_ascii=False, default=str),
        }
        if t < serve_cut(ftd):
            conn.execute(_SQL_UPSERT_DAILY, params)
            rep["applied"] += 1
        elif int(getattr(conn.execute(_SQL_LATE_FILL, params), "rowcount", 0) or 0) > 0:
            rep["late_filled"] += 1
        else:
            rep["frozen"] += 1
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT machine_gear FROM env_gear_daily WHERE as_of_date = %s",
                    (r["as_of_date"],),
                )
                cur_row = cur.fetchone()
            served = (cur_row or {}).get("machine_gear")
            if served is not None and served != r.get("machine_gear"):
                rep["frozen_diff"].append(
                    {
                        "as_of_date": str(r["as_of_date"]),
                        "for_trade_date": str(ftd),
                        "served": served,
                        "recomputed": r.get("machine_gear"),
                    }
                )
        append_versions(
            conn,
            VERSION_LEDGER,
            r["as_of_date"],
            [("anchor", {**r, "for_trade_date": ftd})],
            source="market_panorama",
        )
        n += 1
    if report is not None:
        report.update(rep)
    return n


# ══ 两种读口(全盘复盘 12-03 续做 · 一张表不扮两种角色)═══════════════════════════════════════════
#: A 要「当时用了什么」(周会档位检验 · 打法表逐行结算 · 对象卡当时档位 · 回看)⇒ 读 `env_gear_daily` 本表(服务版)/ `served_gear`;
#: B 要「最准的数」(滚动门槛收盘那一桶 · 情绪五相当日亏钱信号 · 档位翻转统计 · 证据包锚页逐日信号)⇒ 读下面的 `recomputed_*`
#:   (版本库里这一天机器锚的最新一版 · 0357 之前的日子没有版本 ⇒ 退本表那一行 —— 那时本表就是被整窗重算覆盖后的最新版)。


def _payload_row(p: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(p)
    if isinstance(out.get("as_of_date"), str):
        out["as_of_date"] = date.fromisoformat(out["as_of_date"][:10])
    if isinstance(out.get("for_trade_date"), str):
        out["for_trade_date"] = date.fromisoformat(out["for_trade_date"][:10])
    out["version_basis"] = "recomputed"
    return out


def recomputed_latest(conn: Any, as_of_date: date) -> dict[str, Any] | None:
    """B 类读口:某数据日机器锚**最新重算版**(版本库最新一版 · 没有 ⇒ 本表那一行并标 `version_basis='table'`)· 都没有 ⇒ None."""
    from src.db.ledger_versions import rows_asof

    got = rows_asof(conn, VERSION_LEDGER, as_of_date).get("anchor")
    if got is not None:
        return _payload_row(got["payload"])
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM env_gear_daily WHERE as_of_date = %s", (as_of_date,))
        r = cur.fetchone()
    return {**dict(r), "version_basis": "table"} if r else None


def recomputed_recent(conn: Any, as_of: date, n: int) -> list[dict[str, Any]]:
    """B 类读口:截到 `as_of` 的近 n 个数据日,每天各取最新重算版(按数据日倒序 · 与 `ORDER BY as_of_date DESC LIMIT n` 同形)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT as_of_date FROM env_gear_daily WHERE as_of_date <= %(d)s "
            "UNION SELECT trade_date FROM ledger_row_versions WHERE ledger = %(l)s AND trade_date <= %(d)s "
            "ORDER BY 1 DESC LIMIT %(n)s",
            {"d": as_of, "l": VERSION_LEDGER, "n": int(n)},
        )
        days = [r["as_of_date"] for r in cur.fetchall()]
    out = [recomputed_latest(conn, d) for d in days]
    return [r for r in out if r is not None]


def recomputed_versions(conn: Any, as_of_date: date) -> list[dict[str, Any]]:
    """某个数据日机器锚的全部重算版(先后 · 版本库)· 回看「后来重算成了什么」用."""
    from src.db.ledger_versions import versions_of

    return versions_of(conn, VERSION_LEDGER, as_of_date, "anchor")


_SQL_SERVED_ROW = (
    "SELECT * FROM env_gear_daily WHERE for_trade_date = %s ORDER BY as_of_date DESC LIMIT 1"
)
_SQL_SERVED_PLAN = (
    "SELECT plan_date, machine_gear, gear, gear_effective, gear_log, ice_lock, env_as_of, created_at "
    "FROM battle_plan_daily WHERE plan_date = %s"
)
#: 快核回执里当时读到的档与开盘锁(计划行缺的日子 · 当天第一条指令)
_SQL_SERVED_QC = """
SELECT created_at, quick_check -> 'facts' ->> 'gear_effective' AS gear,
       quick_check -> 'facts' ->> 'gear_source' AS gear_source,
       quick_check -> 'facts' ->> 'ice_lock_active' AS ice_lock_active
  FROM desk_directives WHERE trade_date = %s AND quick_check -> 'facts' ? 'gear_effective'
 ORDER BY created_at LIMIT 1
"""


def _gear_log(v: Any) -> list[dict[str, Any]]:
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return []
    return [e for e in v if isinstance(e, dict)] if isinstance(v, list) else []


def _bool_or_none(v: Any) -> bool | None:
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    return True if s in ("true", "t", "1") else False if s in ("false", "f", "0") else None


def _row_is_served(row: Mapping[str, Any] | None, trade_date: date) -> bool:
    """env_gear_daily 这一行是不是当时服务的那一版(纯函数):标了 served ⇒ 是;没标(0357 之前写的)且算于服务日 08:30 之前 ⇒ 是;
    算于之后 ⇒ 被整窗重算覆盖过 ⇒ 不是;late_fill ⇒ 不是(当时没有这一行)."""
    if not row:
        return False
    sb = row.get("served_basis")
    if sb == "served":
        return True
    if sb is None and row.get("computed_at") is not None:
        return bool(row["computed_at"] < serve_cut(trade_date))
    return False


def served_gear(conn: Any, trade_date: date) -> dict[str, Any]:
    """`trade_date` 那天**当时服务的**档与开盘锁(C-3 · 回看 / 周会档位检验的默认读口 · 不读重算版).

    取数先后(每一格都写出处):
    - 机器锚:`env_gear_daily` 服务这天的行 —— `_row_is_served` 成立 ⇒ 用它;已被整窗重算覆盖(0357 之前写、算于服务日 08:30 之后)⇒
      退到作战计划行的 `machine_gear`(庭落库那一刻读到的机器锚)⇒ 再退到快核回执 `gear_effective`(来历 machine_anchor 时)⇒
      都没有 ⇒ 印重算版并标 `machine_basis='recomputed'`(不冒充当时)。
    - 庭定的档 / 开盘时的有效档 / 盘中改档时间线:作战计划行(`gear` · `gear_log` 只追加 —— 夜庭与盘中改档那一刻各记一条)。
    - 开盘锁:服务版机器锚的 `quick_gate_close` · 计划行 `ice_lock`(开盘锁与放行)· 快核回执 `ice_lock_active`(先后)。
    """
    out: dict[str, Any] = {
        "trade_date": trade_date,
        "machine_gear": None,
        "machine_basis": None,
        "court_gear": None,
        "open_gear": None,
        "effective_close": None,
        "timeline": [],
        "open_lock": None,
        "open_lock_basis": None,
        "open_lock_release": None,
        "cap_pct": None,
        "notes": [],
    }
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_SERVED_ROW, (trade_date,))
        row = cur.fetchone()
        cur.execute(_SQL_SERVED_PLAN, (trade_date,))
        plan = cur.fetchone()
    qc: dict[str, Any] | None = None
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_SERVED_QC, (trade_date,))
            r = cur.fetchone()
            qc = dict(r) if r else None
    except Exception as e:  # noqa: BLE001 · 回执读不到只少一个出处
        out["notes"].append(f"快核回执读不到({type(e).__name__})")
    row = dict(row) if row else None
    plan = dict(plan) if plan else None
    served = _row_is_served(row, trade_date)
    if served and row:
        out["machine_gear"] = row.get("machine_gear")
        out["machine_basis"] = "env_gear_daily:served"
        out["open_lock"] = _bool_or_none(row.get("quick_gate_close"))
        out["open_lock_basis"] = "env_gear_daily.quick_gate_close(服务版)"
    elif plan and plan.get("machine_gear"):
        out["machine_gear"] = plan["machine_gear"]
        out["machine_basis"] = "battle_plan_daily.machine_gear(庭落库时读到的机器锚)"
    elif qc and qc.get("gear") and str(qc.get("gear_source") or "") == "machine_anchor":
        out["machine_gear"] = qc["gear"]
        out["machine_basis"] = "desk_directives.quick_check(当天第一条指令时快核读到的机器锚)"
    elif row:
        out["machine_gear"] = row.get("machine_gear")
        out["machine_basis"] = "recomputed"
        out["notes"].append(
            f"当时服务版缺:env_gear_daily 这一行算于 {row.get('computed_at')}(served_basis="
            f"{row.get('served_basis')})· 印的是重算版"
        )
    else:
        out["notes"].append("env_gear_daily 无服务这一天的行 · 作战计划行也没有")
    if row is not None and row.get("served_basis") == "late_fill":
        out["notes"].append("机器锚这一行是服务日开始之后才补写的(late_fill · 当时没有这一行)")
    if plan:
        log = _gear_log(plan.get("gear_log"))
        out["court_gear"] = plan.get("gear")
        out["timeline"] = [
            {
                "at": e.get("at"),
                "to": e.get("to"),
                "kind": e.get("kind"),
                "by": e.get("by"),
                **({"via": e["via"]} if e.get("via") else {}),
            }
            for e in log
        ]
        night = [e for e in log if str(e.get("kind") or "") == "night"]
        out["open_gear"] = (night[-1].get("to") if night else None) or plan.get("gear")
        out["effective_close"] = plan.get("gear_effective")
        ice = _as_dict(plan.get("ice_lock"))
        if ice:
            lock = bool(ice.get("open_lock")) or "open" in (ice.get("locks") or [])
            if lock or out["open_lock"] is None:
                out["open_lock"] = lock if (lock or "open_lock" in ice or "locks" in ice) else None
                if out["open_lock"] is not None:
                    out["open_lock_basis"] = "battle_plan_daily.ice_lock(当天开盘锁与放行记录)"
            if ice.get("released"):
                out["open_lock_release"] = {"at": ice.get("at"), "how": release_how(ice)}
    else:
        out["open_gear"] = out["machine_gear"]
        out["effective_close"] = (qc or {}).get("gear") or out["machine_gear"]
        out["notes"].append("当天没有作战计划行(夜链缺席)⇒ 开盘有效档 = 机器锚")
    if out["open_lock"] is None and qc and qc.get("ice_lock_active") is not None:
        out["open_lock"] = _bool_or_none(qc.get("ice_lock_active"))
        out["open_lock_basis"] = "desk_directives.quick_check.ice_lock_active(当天第一条指令时)"
    g = out["open_gear"]
    out["cap_pct"] = eg.GEAR_CAP_PCT.get(str(g)) if g else None
    return out


def latest_daily(
    conn: Any,
    *,
    for_trade_date: date | None = None,
    as_of: date | None = None,
    strict: bool = False,
) -> dict[str, Any] | None:
    """机器锚读口:给定「要服务的交易日」⇒ 取 for_trade_date = 它的那一行;否则取 as_of_date ≤ as_of 的最近一行.

    `strict=True`(冰点次日锁两处用 · 2026-10-12 补缺抓到):只认 `for_trade_date` 那一行,查不到返 None,
    **不退回全表最新一行** —— 冰点锁 = 「昨日收盘快闸命中」,拿更早一天的 `quick_gate_close` 顶上会把锁判错;
    快核那一侧本来就按日期严格读,两边口径必须一致。夜庭定档 / 印面仍走宽松读(缺锚时如实标「非今日」)。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        if for_trade_date is not None:
            cur.execute(
                "SELECT * FROM env_gear_daily WHERE for_trade_date = %s ORDER BY as_of_date DESC LIMIT 1",
                (for_trade_date,),
            )
            row = cur.fetchone()
            if row:
                return dict(row)
            if strict:
                return None
        cur.execute(
            "SELECT * FROM env_gear_daily WHERE as_of_date <= COALESCE(%s, as_of_date) "
            "ORDER BY as_of_date DESC LIMIT 1",
            (as_of,),
        )
        row = cur.fetchone()
    return dict(row) if row else None


def machine_cap_pct(conn: Any, trade_date: date | None) -> tuple[float | None, str]:
    """环境档机器锚的总仓上限(#898 · DEC-283 R1)· 返 (cap, 一句说明) · 读不到 ⇒ (None, 原因).

    取 `as_of_date ≤ trade_date` 的最近一行 = 盘中读到的是服务今天的锚、20:08 证据包读到的是 20:01 刚写的服务次日的锚。
    只是**机器锚**:夜庭可上下调一档、盘中可改档 —— 有效档以 `query_battle_plan` 为准(印面写明)。
    """
    try:
        from src.analytics.env_gear import gear_cap, gear_label

        row = latest_daily(conn, as_of=trade_date)
    except Exception as e:  # noqa: BLE001 · 读不到只少这一条上限,不毁整段
        return None, f"环境档机器锚读取失败({type(e).__name__})⇒ 只按现金线算"
    if not row:
        return None, "环境档机器锚缺(env_gear_daily 无行)⇒ 只按现金线算"
    g = str(row.get("machine_gear") or "")
    cap = row.get("machine_cap_pct")
    cap_f = float(cap) if cap is not None else gear_cap(g)
    if cap_f is None:
        return None, f"环境档机器锚 {g or '?'} 无上限值 ⇒ 只按现金线算"
    return cap_f, (
        f"环境档机器锚 {gear_label(g)} {cap_f:.0%}(服务 {row.get('for_trade_date')} · "
        "夜庭定档 / 盘中改档以 `query_battle_plan` 有效档为准)"
    )


# ── 盘中实时 ──────────────────────────────────────────────────────────


def upsert_intraday(
    conn: Any,
    trade_date: date,
    res: eg.SignalResult,
    *,
    at: datetime,
    quote_source: str | None = None,
) -> dict[str, Any]:
    """写盘中最新读数 + 快闸锁存(当天第一次 ≥3 ⇒ 记触发时刻与读数 · 读数作业不会把它改回 false).

    🔴 2026-11-16 R1(`env.loss_gate`):锁只由 `release_loss_gate`(相邻两拍亏钱信号 0 个 · 0-LLM)解开;解开后再 ≥3 ⇒ 重新锁存,
    `quick_gate_at` 改记这一次重锁的时刻(解锁记录留在 `quick_gate_readings.releases`)。
    `quote_source` = 这一拍全 A 快照的主来源 ⇒ 记进 `last_readings[READ_QUOTE_SOURCE]`(收尾 A ⑬ · 应急口那一拍读数格据此标)。
    """
    rd_out: dict[str, Any] = dict(res.readings)
    if quote_source:
        rd_out[READ_QUOTE_SOURCE] = str(quote_source)
    payload = {
        "d": trade_date,
        "hits": json.dumps(res.loss_hits, ensure_ascii=False),
        "n": res.loss_n,
        "rd": json.dumps(rd_out, ensure_ascii=False, default=str),
        "at": at,
        "gate": res.quick_gate,
    }
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            INSERT INTO env_intraday_state (trade_date, quick_gate_hit, quick_gate_at, quick_gate_readings,
                last_loss_hits, last_loss_n, last_readings, last_at, updated_at)
            VALUES (%(d)s, %(gate)s, CASE WHEN %(gate)s THEN %(at)s END,
                    CASE WHEN %(gate)s THEN %(hits)s::jsonb END, %(hits)s, %(n)s, %(rd)s, %(at)s, now())
            ON CONFLICT (trade_date) DO UPDATE SET
                quick_gate_hit = env_intraday_state.quick_gate_hit OR EXCLUDED.quick_gate_hit,
                quick_gate_at = CASE WHEN NOT env_intraday_state.quick_gate_hit AND EXCLUDED.quick_gate_hit
                                     THEN EXCLUDED.quick_gate_at
                                     ELSE COALESCE(env_intraday_state.quick_gate_at, EXCLUDED.quick_gate_at) END,
                quick_gate_readings = COALESCE(env_intraday_state.quick_gate_readings, EXCLUDED.quick_gate_readings),
                last_loss_hits = EXCLUDED.last_loss_hits, last_loss_n = EXCLUDED.last_loss_n,
                last_readings = EXCLUDED.last_readings, last_at = EXCLUDED.last_at, updated_at = now()
            RETURNING quick_gate_hit, quick_gate_at
            """,
            payload,
        )
        row = cur.fetchone() or {}
    return dict(row)


# rule:env.loss_gate
def release_loss_gate(conn: Any, trade_date: date, rec: dict[str, Any]) -> bool:
    """市场亏钱闸机器放行(2026-11-16 R1)· 盘中锁存清掉 + 放行记录追加进 `quick_gate_readings.releases` · 返当日行在不在.

    调用方已判定「锁着 ∧ 相邻两拍 0 个」:开盘锁(盘中锁存没亮)也走这里 —— 放行记录**总是**落这一行(`rec.open_lock` 标出放没放开盘锁),
    没有作战计划的交易日开盘锁的放行只有这一处去处(`open_lock_released` 两处都认)。无迁移:沿用 DEC-303 M3 的
    `{hits_at_trigger: <原值>, releases: [...]}` 形状;重锁不动它(upsert 对它 COALESCE)。
    """
    row = conn.execute(
        """
        UPDATE env_intraday_state SET quick_gate_hit = false, updated_at = now(),
            quick_gate_readings = jsonb_build_object(
                'hits_at_trigger',
                CASE WHEN jsonb_typeof(quick_gate_readings) = 'object' AND quick_gate_readings ? 'hits_at_trigger'
                     THEN quick_gate_readings->'hits_at_trigger' ELSE quick_gate_readings END,
                'releases',
                COALESCE(CASE WHEN jsonb_typeof(quick_gate_readings) = 'object' THEN quick_gate_readings->'releases' END,
                         '[]'::jsonb) || jsonb_build_array(%(rec)s::jsonb),
                'lock_cards',
                COALESCE(CASE WHEN jsonb_typeof(quick_gate_readings) = 'object' THEN quick_gate_readings->'lock_cards' END,
                         '[]'::jsonb))
         WHERE trade_date = %(d)s
        RETURNING trade_date
        """,
        {"d": trade_date, "rec": json.dumps(rec, ensure_ascii=False, default=str)},
    ).fetchone()
    return row is not None


# rule:env.loss_gate
def mark_lock_card(conn: Any, trade_date: date, beat_at: str) -> bool:
    """锁上卡的幂等记号(2026-11-16 A 路评审 ⑥):这一拍(名义时刻 `beat_at`)第一次推锁上卡 ⇒ 记进
    `quick_gate_readings.lock_cards` 并返 True;同一拍再调(补跑 / 重入)⇒ 返 False(不再推)· 当日行不在 ⇒ False."""
    row = conn.execute(
        """
        UPDATE env_intraday_state SET updated_at = now(),
            quick_gate_readings = jsonb_build_object(
                'hits_at_trigger',
                CASE WHEN jsonb_typeof(quick_gate_readings) = 'object'
                          AND (quick_gate_readings ? 'hits_at_trigger' OR quick_gate_readings ? 'releases')
                     THEN quick_gate_readings->'hits_at_trigger' ELSE quick_gate_readings END,
                'releases',
                COALESCE(CASE WHEN jsonb_typeof(quick_gate_readings) = 'object' THEN quick_gate_readings->'releases' END,
                         '[]'::jsonb),
                'lock_cards',
                COALESCE(CASE WHEN jsonb_typeof(quick_gate_readings) = 'object' THEN quick_gate_readings->'lock_cards' END,
                         '[]'::jsonb) || jsonb_build_array(%(at)s::text))
         WHERE trade_date = %(d)s
           AND NOT COALESCE(CASE WHEN jsonb_typeof(quick_gate_readings) = 'object'
                                 THEN quick_gate_readings->'lock_cards' END, '[]'::jsonb) ? %(at)s
        RETURNING trade_date
        """,
        {"d": trade_date, "at": beat_at},
    ).fetchone()
    return row is not None


def quick_gate_releases(state: dict[str, Any] | None) -> list[dict[str, Any]]:
    """`env_intraday_state` 行 → 当天的快闸解锁记录(按解锁先后 · 没有 = [])· 纯函数 · 读方共用."""
    v = (state or {}).get("quick_gate_readings")
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return []
    if not isinstance(v, dict):
        return []
    rel = v.get("releases")
    return [r for r in rel if isinstance(r, dict)] if isinstance(rel, list) else []


def _hhmm(v: Any) -> str:
    if hasattr(v, "strftime"):
        return v.strftime("%H:%M")
    t = str(v or "")
    return t[11:16] if len(t) >= 16 else (t or "?")


def _as_dict(v: Any) -> dict[str, Any]:
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return {}
    return v if isinstance(v, dict) else {}


#: 开盘锁放行记录 `path` → 人话(面板 / 日报 / 计划印面共用 · 旧路径的历史行照读)
OPEN_RELEASE_PATH_ZH: dict[str, str] = {
    "two_beats": "机器放行(相邻两拍亏钱信号 0 个)",
    "manual": "手动放行",
    "auction": "竞价放行(旧路径 · 2026-11-16 退役)",
    "intraday": "盘中机器放行(旧判法 · 2026-11-16 退役)",
}


def release_how(rec: Any) -> str:
    """一条放行记录怎么放的(人话 · 纯函数)· `path` 认不出 ⇒ `by` 里带「手动」算手动放行,其余「已放行」(不原样印内部标记)."""
    r = _as_dict(rec)
    how = OPEN_RELEASE_PATH_ZH.get(str(r.get("path") or ""))
    if how is None:
        how = "手动放行" if "手动" in str(r.get("by") or "") else "已放行"
    return how


def release_human(rec: Any) -> str:
    """一条放行记录 → 人话「怎么放的 · HH:MM」(纯函数 · 卡面 / 面板 / 看板共用 · 不把 `by` / `path` 内部标记与 ISO 时刻原样印给人)."""
    r = _as_dict(rec)
    how = release_how(r)
    return f"{how} · {_hhmm(r.get('at'))}" if r.get("at") else how


# rule:env.loss_gate
def open_lock_release(plan_ice_lock: Any, state: dict[str, Any] | None) -> dict[str, Any] | None:
    """今天开盘锁的放行记录(纯函数)· 计划行 `battle_plan_daily.ice_lock`(released)优先,其次当日 `env_intraday_state`
    放行记录里 `open_lock=true` 的第一条(没有作战计划的交易日只落这里)· 没放 ⇒ None."""
    ice = _as_dict(plan_ice_lock)
    if ice.get("released"):
        return ice
    return next((r for r in quick_gate_releases(state) if r.get("open_lock")), None)


# rule:env.loss_gate
def open_lock_released(plan_ice_lock: Any, state: dict[str, Any] | None) -> bool:
    """开盘锁今天放了没有(纯函数 · 快核 / 作战计划读口 / 改档快通道共用一处)."""
    return open_lock_release(plan_ice_lock, state) is not None


# rule:env.loss_gate
def quick_gate_status_text(state: dict[str, Any] | None) -> str:
    """市场亏钱闸**盘中锁**一句人话(夜里计划 / 日报 / 面板共用 · 纯函数):锁着 / 锁过已放 / 今天没到 3 个."""
    st = state or {}
    rel = [r for r in quick_gate_releases(st) if r.get("locked_at")]
    if st.get("quick_gate_hit"):
        tail = f"(此前锁过 {len(rel)} 次、都已放)" if rel else ""
        return f"⛔ 盘中锁着 @{_hhmm(st.get('quick_gate_at'))}(某一拍亏钱信号 ≥3 · 停新开仓与加仓 · 相邻两拍 0 个自动放){tail}"
    if rel:
        last = rel[-1]
        return (
            f"🌤 盘中锁 @{_hhmm(last.get('locked_at'))} → 放 @{_hhmm(last.get('at'))}"
            "(恢复新开仓与加仓 · 再 ≥3 个亏钱信号会再锁)"
        )
    return "今天没锁过(盘中没有一拍 ≥3)"


# rule:env.loss_gate
def loss_gate_text(
    state: dict[str, Any] | None, *, open_lock_close: bool | None, plan_ice_lock: Any = None
) -> str:
    """市场亏钱闸整把闸一句人话(纯函数 · `query_battle_plan().floors.loss_gate_text` · 面板 · 日报):锁没锁 · 哪种锁 · 怎么放."""
    st = state or {}
    rec = open_lock_release(plan_ice_lock, st)
    open_on = bool(open_lock_close) and rec is None
    intra_on = bool(st.get("quick_gate_hit"))
    if open_on or intra_on:
        why = " · ".join(
            x
            for x in (
                "开盘锁(昨收亏钱信号 ≥3)" if open_on else "",
                f"盘中锁 @{_hhmm(st.get('quick_gate_at'))}" if intra_on else "",
            )
            if x
        )
        # 「最早 09:40」只对还没放的开盘锁成立(09:35 第一拍 + 下一拍);盘中锁是哪一拍锁的就从那拍往后数两拍(2026-11-16 A 路评审 ①)
        tail = " · 最早 09:40" if open_on else ""
        return f"🔒 锁着:{why} ⇒ 停新开仓与加仓(持仓照剧本 · 相邻两拍亏钱信号 0 个机器自动放{tail})"
    if open_lock_close is None:
        return "开盘锁读不准(服务今天的机器锚缺)· " + quick_gate_status_text(st)
    rel = quick_gate_releases(st)
    if rec is not None or rel:
        last_at = (rel[-1].get("at") if rel else None) or (rec or {}).get("at")
        return (
            f"🌤 已放 @{_hhmm(last_at)}"
            + (f"(开盘锁 · {release_human(rec)})" if rec is not None else "")
            + (f" · {quick_gate_status_text(st)}" if any(r.get("locked_at") for r in rel) else "")
            + " · 再有一拍 ≥3 会再锁"
        )
    return "没锁(昨收亏钱信号 < 3 · 盘中没有一拍 ≥3)"


def write_auction_summary(
    conn: Any, trade_date: date, summary: dict[str, Any], *, at: datetime
) -> None:
    conn.execute(
        """
        INSERT INTO env_intraday_state (trade_date, auction, auction_at, updated_at)
        VALUES (%(d)s, %(a)s, %(at)s, now())
        ON CONFLICT (trade_date) DO UPDATE SET auction = EXCLUDED.auction, auction_at = EXCLUDED.auction_at,
            updated_at = now()
        """,
        {"d": trade_date, "a": json.dumps(summary, ensure_ascii=False, default=str), "at": at},
    )


def intraday_state(conn: Any, trade_date: date) -> dict[str, Any] | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM env_intraday_state WHERE trade_date = %s", (trade_date,))
        row = cur.fetchone()
    return dict(row) if row else None


__all__ = [
    "SERVE_FREEZE_AT",
    "build_daily_rows",
    "intraday_state",
    "latest_daily",
    "loss_gate_text",
    "mark_lock_card",
    "next_trading_day_db",
    "open_lock_release",
    "open_lock_released",
    "quick_gate_releases",
    "quick_gate_status_text",
    "recomputed_latest",
    "recomputed_recent",
    "recomputed_versions",
    "release_how",
    "release_human",
    "release_loss_gate",
    "serve_cut",
    "served_gear",
    "upsert_intraday",
    "write_auction_summary",
    "write_daily_rows",
]
