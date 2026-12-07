"""日度运维汇总卡(0-LLM · 阶段 0 C 项 · 2026-08-15)· DEC-171 决议 7 已拍板未建.

## 它治什么

DEC-171 决议 7 原话:(略)。
2026-08-15 真核:近 14 天 `alert_history` 共 ~112 条,其中 **`cowork_stuck` 一个 key 占 73 条**
(5 张/天,连报 6 天,同一个任务)。这不是「告警太多」,是**同一件事被报了 30 次**。

同时,四个**有真数据但没有任何读方**的源:

| 源 | 真数据(2026-08-15 真核) | 此前谁在看 |
|---|---|---|
| `data/errors.db` | 203 行 · 近 7 天 39 条(含 **8 条 CRITICAL**) | **无人** |
| `data/undelivered.db` | 23 行 · 8 条 `failed` | **无人** |
| `alert_history` | 1072 行 · 但**不存正文**,答不出「报的是什么」 | 0131 已补 `body` |
| `constant_registry` 失效项(0133 · D 项) | 9 条在册 · 轨1 首跑即出真结论 | 本卡 |

## 🔴 一条被实测推翻的方案假设(留证 · 别重新发明)

`DESIGN-C` 开的方子是「`cowork_stuck` 假阳性 ⇒ **daily-cron 任务加交易日豁免**」。
**数据不支持**:`overnight_sentinel` 在 08-08(六)/08-09(日)**都正常产了**
「非交易日 → 段0 判定即退」一行卡;而 08-15(六)fire 后 **791 分钟零产物**。
⇒ 08-15 那 5 张是**真阳性**;照方子加豁免会把它**静默掉**。

**⇒ 本模块治的是「重复」不是「假阳性」**:
- **同一 (alert_key, 日) 只即时推第一张**,其余并进本卡(载体收敛,不是数量截断 —— v7.1 铁律 3)
- **P0 CRITICAL 仍即时推**(DEC-171 决议 7 原文保留的那一半)
- 🔴 **真阳性必须在卡上一眼可见**:本卡把「今天报过几次、最后一次说了什么」逐条列出,
  不做「N 条已合并」这种把内容吞掉的摘要(反面验收判据)。

红线自证:红线 7/8 —— 0 LLM,纯 SQL/SQLite 取数 + 纯函数渲染。
红线 9:本卡**不做任何数量截断**,合并的是载体不是信息。

⚠️ 0131 配套 · 重大变更需用户当场拍板 · 不允许凭感觉删除
"""

from __future__ import annotations

import contextlib
import json
import re
import sqlite3
from datetime import UTC, datetime, timedelta, timezone
from datetime import date as date_type
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import now_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
ERRORS_DB = ROOT / "data" / "errors.db"
UNDELIVERED_DB = ROOT / "data" / "undelivered.db"

#: 汇总窗口(小时)· 24h 而非「自然日」:卡在 18:20 出,自然日会把昨晚 20:08~23:59 的事漏掉
WINDOW_HOURS = 24

#: 同一 alert_key 当日重复到几次才在卡上标「重复噪声」(供后续判断该不该收敛该 key)
REPEAT_NOISE_N = 3

#: 判据变更日志(DEC-259)在 18:20 日报上回看的天数 —— 一个月内改过的参都列出来,修前后读数要并排念
CONST_CHANGE_LOG_DAYS = 30


def _changed_within_days(changed_on: Any, days: int) -> bool:
    """`last_changed_on`(date)在近 days 天内 · None / 非日期 ⇒ False."""
    from datetime import date as _date

    from src.core.time_utils import today_cn as _today_cn

    if not isinstance(changed_on, _date):
        return False
    return (_today_cn() - changed_on).days <= days


#: 常量遥测里算「失效」的四档 —— `ok`/`unknown`/`no_probe` **不算发现**
#: (分别是「正常」「样本不足」「还没接探针」· 天天列出来只会淹掉真失效项)
BAD_CONST_STATUSES = ("saturated", "never_hit", "always_hit", "drifted")


# ════════════════════════════════════════════════════════════════
# 四个源的读方(此前全是 0)
# ════════════════════════════════════════════════════════════════


#: 真正的投递失败态 —— **只有这两个**。
#  🔴 2026-08-17 审计抓到:本模块原来用「不等于 sent」当失败判据,而 0132 之后
#     `digest_only`(= 按 DEC-171 决议 7 有意收敛为日报,**不是失败**)也落在这一侧
#     ⇒ 每天把自己的载体收敛决定报成「N 条未送达」并把整张卡拉成 urgent。
#     实测 @2026-08-17:7 条 digest_only(error_detail 全 NULL)被报成未送达。
#  ⚠️ 0132 的 migration docstring 白纸黑字写着「`ops_digest.read_alerts` 的 `n_undelivered`
#     已按此口径写」—— **声明与实现相反**,而没有任何测试测这个口径。
#     这里写成显式白名单(不是取反),新增第五态时必须回来做一次决定,不会被静默归类。
#  ⚠️ DEC-195 钦定(2026-08-17)· `digest_only` 与 `sent` 同侧,永远不是失败
#  重大变更需用户当场拍板 · 详见 docs/decisions/DEC-195-*.md
_DELIVERY_FAILED_STATUSES = ("failed_permanent", "failed_unexpected")


#: 窗口起点回看上限(天)· 防首跑 / 长期没出日报时扫全史(长假最长约 10 天)
WINDOW_MAX_DAYS = 12


def digest_since(n: datetime) -> datetime:
    """本份日报窗口起点 = min(n − 24h, 上一份日报落行时刻)· 读不到上一份 ⇒ n − 24h.

    🔴 2026-10-18(旧设计残留审计 D-2):24h 窗押「每天都有一份日报」;DEC-290 休市段停机后 L 日 18:20 那份之后、
    关机之前的 `digest_only` 告警(10-16 实证 4 条:daily_fetch_health · basic_pool_fallback · evening_backfill ·
    main_driver_daily 软失败)周六那份被停机政策跳过、周日那份只回看到周六 18:20 ⇒ **永远进不了任何一份日报**(红线 9)。
    """
    floor = n - timedelta(hours=WINDOW_HOURS)
    try:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT max(created_at) AS t FROM alert_history WHERE alert_key LIKE 'ops_digest:%%' "
                "AND created_at < %(n)s AND created_at >= %(lo)s",
                {"n": n, "lo": n - timedelta(days=WINDOW_MAX_DAYS)},
            )
            row = cur.fetchone()
    except Exception as e:  # noqa: BLE001 · 读不到上一份 ⇒ 退回 24h(不因台账故障漏出日报)
        logger.warning(
            f"ops_digest · 上一份日报时刻读取失败(按 24h 窗)· {type(e).__name__}: {e!s:.100}"
        )
        return floor
    t = (row.get("t") if isinstance(row, dict) else (row[0] if row else None)) if row else None
    if t is None or t >= floor:
        return floor
    return t


def read_alerts(since: datetime) -> list[dict[str, Any]]:
    """窗口内告警,按 alert_key 聚合 · **带最后一条正文**(0131 `body` 的第一个消费方)。

    0160(§2.A 语义解耦):同时读 `urgency` 与 `priority` 两列 —— urgency 管颜色(紧迫性),
    priority 管标题前缀(注意力)。台账只聚合一维的话,解耦后读数会与卡面相反。
    """
    with db_session() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT alert_key,
                   COUNT(*)                              AS n,
                   MAX(created_at)                       AS last_at,
                   MAX(urgency)                          AS urgency,
                   (ARRAY_AGG(priority ORDER BY created_at DESC))[1] AS priority,
                   COUNT(*) FILTER (
                       WHERE delivery_status = ANY(%(failed)s)
                   )                                     AS n_undelivered,
                   COUNT(*) FILTER (
                       WHERE delivery_status = 'digest_only'
                   )                                     AS n_digest_only,
                   COUNT(*) FILTER (
                       WHERE delivery_status = 'sent'
                   )                                     AS n_sent,
                   COUNT(*) FILTER (
                       WHERE delivery_status LIKE 'queued_%%'
                   )                                     AS n_queued,
                   COUNT(*) FILTER (
                       WHERE delivery_status IN ('routed_panel', 'routed_file')
                   )                                     AS n_routed,
                   MIN(created_at)                       AS first_at,
                   (ARRAY_AGG(title ORDER BY created_at DESC))[1]    AS last_title,
                   (ARRAY_AGG(body  ORDER BY created_at DESC))[1]    AS last_body
            FROM alert_history
            WHERE created_at >= %(since)s
            GROUP BY alert_key
            ORDER BY n DESC, last_at DESC
            """,
            {"since": since, "failed": list(_DELIVERY_FAILED_STATUSES)},
        )
        return [dict(r) for r in cur.fetchall()]


def _errors_db_ts(ts: datetime) -> str:
    """一个时刻 → errors.db `timestamp` 列的**同格式串**(该列是 SQLite TEXT,只能按字符串比大小)。

    写方 `src/core/errors_db.ErrorsDB.insert` 存 `timestamp.astimezone(UTC).isoformat()`
    (2026-09-28 现查全库 27,822 行后缀全是 `+00:00`)⇒ 比较键也必须是 UTC 的 isoformat,
    与 `ErrorsDB.query(since=…)` / `ops_jobs._compact_errors_db` 同一写法。
    naive 时刻按业务时间(北京 · 与 PG 会话时区同为 +8)解释,**不交给本机时区** —— 本机时区正是病根。
    """
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=_CN_TZ)
    return ts.astimezone(UTC).isoformat()


def read_errors(since: datetime) -> tuple[list[dict[str, Any]], int]:
    """`errors.db` 近窗口 ERROR/CRITICAL —— **本项目第一个读方**(库自 2026-07-11 起攒了 203 行)。

    按 (logger, level, message 前 80 字) 归并:同一条重复报错不该在卡上刷屏。
    窗口比较键走 `_errors_db_ts`(UTC 串 · 与写方同格式)。
    """
    if not ERRORS_DB.exists():
        return [], 0
    try:
        conn = sqlite3.connect(f"file:{ERRORS_DB}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error as e:  # noqa: BLE001 · 读不到只降级本段,不毁整卡
        logger.warning(f"ops_digest · errors.db 打不开 · {e}")
        return [], 0
    try:
        rows = conn.execute(
            """
            SELECT logger, level, substr(message, 1, 80) AS msg,
                   COUNT(*) AS n, MAX(timestamp) AS last_at
            FROM errors
            WHERE timestamp >= ? AND level IN ('ERROR', 'CRITICAL')
            GROUP BY logger, level, msg
            ORDER BY (level = 'CRITICAL') DESC, n DESC
            """,
            (_errors_db_ts(since),),
        ).fetchall()
    except sqlite3.Error as e:  # noqa: BLE001
        logger.warning(f"ops_digest · errors.db 查询失败 · {e}")
        return [], 0
    finally:
        conn.close()
    out = [{"logger": r[0], "level": r[1], "msg": r[2], "n": r[3], "last_at": r[4]} for r in rows]
    return out, sum(x["n"] for x in out)


def read_undelivered_log(since: datetime) -> list[dict[str, Any]] | None:
    """`logs/undelivered/undelivered.log`(`feishu_retry` 重试窗超时 / 达上限写一行 · `undelivered_log.write_failed_record`)
    `since` 之后的行(W7b B8 · A2 §9 U01 ~ U03:这份 log 原先有写方没有活读方)· 路径读 `config/feishu.yaml`
    `undelivered_log_path`(相对路径按仓根)· 文件不在 ⇒ [] · 读挂 ⇒ None(日报写读取失败 · 不画成「没有」)."""
    try:
        from src.feishu.client import load_feishu_config
        from src.feishu.undelivered_log import read_failed_since

        path = Path(load_feishu_config().undelivered_log_path)
        if not path.is_absolute():
            path = ROOT / path
        return read_failed_since(path, since)
    except Exception as e:  # noqa: BLE001 · 该段降级不毁整卡
        logger.warning(f"ops_digest · 未送达日志读取失败 · {type(e).__name__}: {e}")
        return None


def read_undelivered_ids() -> tuple[set[str], set[str]] | None:
    """`undelivered.db` 队列里**全部**行(任何状态)的 (id 集, alert_key 集)· 给「log 与队列同一张卡不重复列」用 · 读挂 ⇒ None."""
    if not UNDELIVERED_DB.exists():
        return set(), set()
    try:
        conn = sqlite3.connect(f"file:{UNDELIVERED_DB}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error as e:  # noqa: BLE001
        logger.warning(f"ops_digest · undelivered.db 打不开 · {e}")
        return None
    try:
        rows = conn.execute("SELECT id, alert_key FROM undelivered_messages").fetchall()
    except sqlite3.Error as e:  # noqa: BLE001
        logger.warning(f"ops_digest · undelivered.db 查询失败 · {e}")
        return None
    finally:
        conn.close()
    return {str(r[0]) for r in rows}, {str(r[1]) for r in rows if r[1]}


def undelivered_log_only(
    log_rows: list[dict[str, Any]] | None,
    queue_keys: tuple[set[str], set[str]] | None,
) -> list[dict[str, Any]] | None:
    """log 里有、队列里没有的那几张(纯函数 · 同 `id` 或同 `alert_key` 算同一张 ⇒ 队列那一段已列 / 已送达)· 同一张 log 写了几行只留最新一行.

    任一边读挂 ⇒ None(判不了重没重,不猜)。`log_rows` 已按 `failed_at` 倒序(`read_failed_since`)。
    """
    if log_rows is None or queue_keys is None:
        return None
    ids, keys = queue_keys
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for r in log_rows:
        rid, key = str(r.get("id") or ""), str(r.get("alert_key") or "")
        if (rid and rid in ids) or (key and key in keys):
            continue
        tag = key or rid
        if tag in seen:
            continue
        seen.add(tag)
        out.append(r)
    return out


def _log_row_line(r: dict[str, Any]) -> str:
    """未送达日志一行 → 日报一行(北京 `MM-DD HH:MM` · 卡键 · 标题 · 重试几次 · 最后一次错)."""
    at = str(r.get("failed_at") or "")
    with contextlib.suppress(ValueError):
        at = (
            datetime.fromisoformat(at)
            .astimezone(timezone(timedelta(hours=8)))
            .strftime("%m-%d %H:%M")
        )
    return (
        f"　　· {at} · {r.get('alert_key') or r.get('id') or '—'} · {str(r.get('title') or '')[:50]}"
        f" · 重试 {r.get('retry_count') if r.get('retry_count') is not None else '—'} 次"
        f" · {str(r.get('last_error') or '')[:60]}"
    )


def read_undelivered(since: datetime) -> list[dict[str, Any]]:
    """`undelivered.db` 里**仍未送达**的消息 —— 红线 9 的最后一道:推了没到 = 等于没推。"""
    if not UNDELIVERED_DB.exists():
        return []
    try:
        conn = sqlite3.connect(f"file:{UNDELIVERED_DB}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error as e:  # noqa: BLE001
        logger.warning(f"ops_digest · undelivered.db 打不开 · {e}")
        return []
    try:
        rows = conn.execute(
            """
            SELECT status,
                   COUNT(*)                                   AS n,
                   SUM(CASE WHEN reviewed_at IS NULL THEN 1 ELSE 0 END) AS n_unreviewed,
                   MAX(first_enqueued_at)                     AS last_at,
                   MAX(last_error)                            AS last_error,
                   MAX(review_note)                           AS review_note
            FROM undelivered_messages
            WHERE status <> 'delivered'
            GROUP BY status
            """,
        ).fetchall()
        # 未复核的是哪几条(P0 卡 / 日报要点名 id 与标题 · 否则读的人不知道「1 条」是哪一条 · 台账 #1236 同批发现)
        pending_rows = conn.execute(
            "SELECT id, status, alert_key, first_enqueued_at, payload_json "
            "FROM undelivered_messages WHERE status <> 'delivered' AND reviewed_at IS NULL "
            "ORDER BY id LIMIT 20"
        ).fetchall()
    except sqlite3.Error as e:  # noqa: BLE001
        logger.warning(f"ops_digest · undelivered.db 查询失败 · {e}")
        return []
    finally:
        conn.close()
    # `since` 不参与过滤:未送达是**存量债**,不是「今天新增才算」——
    # 6 月那 8 条 failed 至今没人处置,恰恰是因为没有任何地方持续把它摆出来。
    by_status: dict[str, list[dict[str, Any]]] = {}
    for pr in pending_rows:
        by_status.setdefault(pr[1], []).append(_unreviewed_row(pr))
    return [
        {
            "status": r[0],
            "n": r[1],
            "n_unreviewed": r[2],
            "last_at": r[3],
            "last_error": (r[4] or "")[:120],
            "review_note": (r[5] or "")[:200],
            "unreviewed_rows": by_status.get(r[0], []),
        }
        for r in rows
    ]


def _unreviewed_row(r: Any) -> dict[str, Any]:
    """队列里一条未复核行 → {id, status, alert_key, at(北京 `MM-DD HH:MM`), title}(标题从 `payload_json` 取 · 取不出留空)."""
    import json as _json

    title = ""
    try:
        title = str((_json.loads(r[4]) or {}).get("title") or "")
    except (TypeError, ValueError):
        title = ""
    at = str(r[3] or "")
    with contextlib.suppress(ValueError):
        at = (
            datetime.fromisoformat(at)
            .astimezone(timezone(timedelta(hours=8)))
            .strftime("%m-%d %H:%M")
        )
    return {"id": int(r[0]), "status": r[1], "alert_key": r[2], "at": at, "title": title}


def read_constants() -> list[dict[str, Any]]:
    """常量双轨遥测的**失效项** —— D 项(0133)的读方就是这张卡。

    只取 `status` 非 ok/unknown/no_probe 的:那三档不是发现,是「正常」「样本不足」「还没接探针」,
    天天列出来只会淹掉真失效项。**但 `no_probe` 的总数要报**(见 render:接了几条、几条还没探针)。
    """
    try:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT const_key, current_value, status, status_detail, cross_check, "
                "last_changed_on, prev_value, change_trigger "
                "FROM constant_registry ORDER BY const_key"
            )
            return [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · constant_registry 读取失败 · {e}")
        return []


def _expected_redflag_ids() -> frozenset[str]:
    """「今天应该有哪些旗」的单一真相 = 生产者自己的注册表(铁律 40.3 #1)。

    🔴 PLAN 1.13(DEC-210)· 这里原来是一份**手抄副本**,而副本已经漂了:
    它漏了 `swing_fund_leg_mkt`(2026-08-30 上线的全市场资金腿)与 `no_actual_controller`
    (DEC-204)—— 这两面旗**整旗缺行也永远不会被报缺**,而覆盖面板存在的全部意义
    就是报「整旗缺行 = 计算器崩」。改成从 `FLAG_FUNCS` 派生:加旗不需要有人记得改这里。
    """
    from src.fetch.redflag_daily import FLAG_FUNCS

    return frozenset(fid for fid, _ in FLAG_FUNCS)


#: 模块级只读快照(守卫与日报共用同一个对象 · 见 `_expected_redflag_ids` docstring)
_EXPECTED_REDFLAG_IDS = _expected_redflag_ids()


def read_redflag_coverage() -> dict[str, Any]:
    """红旗门 per-flag 覆盖面板(v6 组A 2026-08-27 · 元文件只留指针,数字在这现查)。

    per-flag 当日 rows/flag/no_data;整旗缺行 = 计算器崩(单旗独立落盘的诚实缺位形态)
    ⇒ missing_flags 非空即报。"""
    try:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT flag_id, count(*) rows, "
                "count(*) FILTER (WHERE state='flag') flags, "
                "count(*) FILTER (WHERE state='no_data') no_data "
                "FROM redflag_daily WHERE as_of = ("
                "  SELECT max(as_of) FROM redflag_daily) "
                "GROUP BY flag_id ORDER BY flag_id"
            )
            per_flag = [dict(r) for r in cur.fetchall()]
            cur.execute("SELECT max(as_of) d FROM redflag_daily")
            row = cur.fetchone()
            as_of = row["d"] if row else None
        present = {p["flag_id"] for p in per_flag}
        expected = _EXPECTED_REDFLAG_IDS
        return {
            "as_of": str(as_of),
            "per_flag": per_flag,
            "missing_flags": sorted(expected - present),
        }
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · redflag 覆盖面板读取失败 · {e}")
        return {}


def read_e1_gap_fade_digest() -> dict[str, Any]:
    """今天 E1 高开走弱命中几只(`#494` · §0.2 新闸三件之二)。

    🔴 **为什么这一行非有不可**:E1 是**否决侧**读数(它支持的是「收紧保护位」)——
    **一道错的闸如果是「放行」,你会看到亏损;如果是「收紧」,你永远看不见那笔
    没被止损出局的交易**。没有一个每天会被看到的读方,这条读数就跟没上线一样。

    🔑 **「如果这道闸是错的会长什么样」**(三件之三):
    E1 说的是「高开走弱 ⇒ 该卖」。若**被 E1 标注的那批 t5 系统性跑赢没被标注的那批**,
    那就是方向反了 —— 可从 `intraday_readings_5min` 历史逐日复算(判据可为假)。
    """
    try:
        from src.analytics.e1_gap_fade import e1_hits
        from src.core.time_utils import today_cn

        with db_session() as conn:
            d = today_cn()
            hits = e1_hits(conn, d)
            held = {
                str(r["code"])
                for r in conn.execute(
                    "SELECT code FROM holdings WHERE closed_at IS NULL"
                ).fetchall()
            }
        return {
            "date": d.isoformat(),
            "n": len(hits),
            "n_held": sum(1 for h in hits if str(h["code"]) in held),
            "codes": [str(h["code"]) for h in hits][:10],
        }
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · E1 段读取失败 · {e}")
        return {}


def _e1_lines(e: dict[str, Any] | None) -> list[str]:
    """`read_e1_gap_fade_digest` → 日报行 · **0 命中也印**(0 与「没算」必须分得开)。"""
    if not e:
        return ["⚠️ E1 高开走弱段本轮没查成(不是「今天 0 只」)"]
    if not e.get("n"):
        return [f"📉 E1 高开走弱 @{e.get('date')} · 今日 **0** 只(已算,不是缺算)"]
    return [
        f"📉 E1 高开走弱 @{e.get('date')} · **{e['n']}** 只(其中持仓 {e.get('n_held', 0)} 只)"
        f" · {'/'.join(e.get('codes') or [])}"[:900]
    ]


def read_universe_hygiene() -> dict[str, Any]:
    """生产 `stocks` 里有没有**测试形状的行**(`#490` · 2026-09-08)。

    🔴 **判据**:A 股真实证券代码**永远不以 `99` 开头**
    (沪 60/68/900 · 深 00/30/200 · 北 43/83/87/920)⇒
    `stocks` 里出现 `99*` 只有一个来源:测试码写进了生产库。

    实况(2026-09-08 现查):`999901 / TEST_V4` 在生产 `stocks` 里躺了至少一个多月,
    是在市口径下**唯一**一条 `list_date IS NULL` 的行,把「全市场在市票数」
    顶成 5,577(真值 5,576),并每天被红旗门宇宙扫进去产 14 条旗行(累计 146 行)。

    🔑 **预防那半边早就有了**(`conftest.pytest_configure` 把 pytest 钉在 `china_invest_test`
    + `db_safety.guard_not_prod_during_pytest`)—— **缺的一直是检测**:
    一行脏数据在所有现有自检下都是全绿的,因为没有任何一项在问这个问题(铁律 43.2)。

    ⚠️ 恒 0 是**预期读数**;反向自测在 `tests/unit/test_ops_digest_universe_hygiene.py`
    (种一行 `99*` 必须报,不种必须不报)—— 恒绿守卫与没有守卫长得一样(铁律 38⑤)。
    """
    try:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT code, name, list_date FROM stocks "
                "WHERE code LIKE '99%' ORDER BY code LIMIT 20"
            )
            rows = [dict(r) for r in cur.fetchall()]
            cur.execute("SELECT count(*) n FROM stocks WHERE delist_date IS NULL")
            alive_row = cur.fetchone()
            alive = alive_row["n"] if alive_row else None
        return {"test_shaped": rows, "alive_universe": alive}
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 宇宙口径体检读取失败 · {e}")
        return {}


def _universe_hygiene_lines(u: dict[str, Any] | None) -> list[str]:
    """`read_universe_hygiene` → 日报行 · 干净时不占版面,脏了必须刺眼。"""
    if not u:
        return ["⚠️ 宇宙口径体检本轮没查成(不是「干净」)"]
    bad = u.get("test_shaped") or []
    if not bad:
        return []  # 干净 = 不占版面(有反向自测钉着它会响)
    names = " · ".join(f"{r['code']}/{r.get('name')}" for r in bad)
    return [
        f"🔴 生产 `stocks` 里有 {len(bad)} 行**测试形状代码**(`99*` · A 股真实码不以 99 开头)"
        f" —— 全市场在市票数 {u.get('alive_universe')} 被顶高:{names}"[:900]
    ]


def read_audit_opinion_digest() -> dict[str, Any]:
    """今天有几只票带**非标审计意见**、分别哪一档(`#489` · §0.2 新闸三件之二)。

    🔴 **为什么这一行非有不可**:`#489` 给「保留意见 / 带强调事项段」开了 advisory 档,
    而 advisory 的语义是「放行带标注」—— 它**不会拦下任何一笔交易**。
    ⇒ 一道只标注不拦截的闸,如果没有一个每天会被看到的读方,
    就跟没上线**在所有读数上一模一样**(本轮全案在治的那个形状)。

    这一行同时是 §0.2 三件之三「如果这道闸是错的会长什么样」的**校准燃料**:
    被标注那批的 t20 表现可以从 `redflag_daily` 的历史行逐日复算;
    若被标注的那批系统性跑赢没被标注的那批,则档位方向反了。
    """
    try:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT severity, detail->>'audit_opinion_label' AS label, count(*) n "
                "FROM redflag_daily "
                "WHERE as_of = (SELECT max(as_of) FROM redflag_daily) "
                "  AND flag_id = 'audit_opinion' AND state = 'flag' "
                "  AND detail ? 'audit_opinion_tier' "
                "GROUP BY 1, 2 ORDER BY 1, 3 DESC"
            )
            rows = [dict(r) for r in cur.fetchall()]
            cur.execute("SELECT max(as_of) d FROM redflag_daily")
            row = cur.fetchone()
        return {"as_of": str(row["d"]) if row else None, "by_tier": rows}
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 非标审计意见段读取失败 · {e}")
        return {}


def _audit_opinion_lines(a: dict[str, Any] | None) -> list[str]:
    """`read_audit_opinion_digest` → 日报行(纯函数 · 单测锁措辞)。

    ⚠️ **空结果不静默**:`by_tier` 为空要么是「今天全市场真的一只非标都没有」,
    要么是「这道旗今天没算出来」—— 两者长得一模一样(铁律 43.3)。
    ⇒ 用 `as_of` 区分:有 as_of 而 by_tier 空 ⇒ 如实印「0 只」;连 as_of 都没有 ⇒ 印「没查成」。
    """
    if not a:
        return ["⚠️ 非标审计意见段本轮没查成(不是「今天没有非标」)"]
    rows = a.get("by_tier") or []
    if not rows:
        return [f"📋 非标审计意见 @{a.get('as_of')} · 今日 0 只(旗已算,不是缺算)"]
    hard = [r for r in rows if r.get("severity") == "hard"]
    adv = [r for r in rows if r.get("severity") == "advisory"]
    n_hard = sum(int(r["n"]) for r in hard)
    n_adv = sum(int(r["n"]) for r in adv)
    out = [
        f"📋 非标审计意见 @{a.get('as_of')} · hard {n_hard} 只 / advisory {n_adv} 只(放行带标注)"
    ]
    # ⚠️ 档位必须印在标签上:同一个「保留意见」可以同时出现在两档
    #    (审计腿是 advisory,但该票**另有立案腿**命中 ⇒ 整旗升 hard)。
    #    不印档位,日报上会出现「保留意见:80 · 保留意见:4」这种读不通的并排。
    detail = " · ".join(f"[{r.get('severity')}]{r.get('label')}:{r['n']}" for r in rows)
    out.append(f"  · {detail}"[:900])
    return out


# ════════════════════════════════════════════════════════════════
# 渲染(纯函数 · 单测锁措辞)
# ════════════════════════════════════════════════════════════════


def read_gate_waivers(days: int = 7) -> dict[str, Any]:
    """DEC-204 / `#299` · 近 N 日各闸的 fail-open 次数与占比.

    🔴 **落库了没人看 = 又一个「写了没人读」**(本轮全案在治的就是这个形状)⇒
    `decisions.gate_waivers`(0194)必须有一个每天会被看到的读方,这里就是那个读方。

    分母 = 近 N 日**非 execution** 的决策数(成交回报不过闸,算进分母会稀释)。
    """
    sql = """
        SELECT count(*) AS total,
               count(*) FILTER (WHERE gate_waivers ? 'gate18_redflag') AS g18_redflag,
               count(*) FILTER (WHERE gate_waivers ? 'gate18_t1_qualifier') AS g18_t1,
               -- 🔴 DEC-212 §1.2(2026-09-02)· 闸19 判据从「资金腿」改判「收盘破位连续 2 日」
               --    ⇒ 留痕键同批换成 `gate19_break_2d`,**不 OR 旧键**:两套判据的豁免
               --    混进一个计数,读出来的占比就不知道是哪一道闸在放行(旧键的历史行
               --    随窗口自然滚出 7 日窗)。
               count(*) FILTER (WHERE gate_waivers ? 'gate19_break_2d') AS g19_break,
               -- A1(DEC-255 · 2026-09-28)· 闸门 8b 引用真伪:知识库根不在 / HIST 存在性读库失败 ⇒ 放行留痕
               count(*) FILTER (WHERE gate_waivers ? 'a1_kb_citation') AS g8b_kb,
               count(*) FILTER (WHERE gate_waivers ? 'a1_hist_citation') AS g8b_hist,
               -- 🔴 「一次豁免都没记过」与「真的零豁免」**在计数上一模一样** ——
               --    而列是 2026-08-30 才建的(0194),窗口里的旧行天然全 NULL。
               --    不带这一格,首周那个 0/N 会被读成「三道闸都好好的」= 本轮全案在治的形状。
               count(*) FILTER (WHERE gate_waivers IS NOT NULL) AS recorded
        FROM decisions
        WHERE decision_date > now() - (%(d)s || ' days')::interval
          AND voided_at IS NULL
          AND decision_class IS DISTINCT FROM 'execution'
    """
    with db_session() as conn:
        row = conn.execute(sql, {"d": days}).fetchone()
    return dict(row) if row else {}


def read_silent_swallow_counters() -> dict[str, Any]:
    """🔴 **仪表自己静默失败**的进程内计数(2026-09-03 · PLAN 9.9).

    治的是这一族里最难看见的那一层:**让静默可见的机制,自己静默地坏掉**。
    两个来源(都只在**同一进程**内累计,不落库 —— 落库会把处置引回它坏掉的那条路):

    - `record_decision._GATE_WAIVER_TRACE_FAILURES` —— 闸豁免留痕失败。
      失败时**放行不受影响**(那是对的),但那一笔的 fail-open **不会进 `gate_waivers`**
      ⇒ 上面那段【闸 fail-open】的百分比**会静静偏低**。
    - `position_guard._EX_DATE_LEG_FAILURES` —— 除权两条腿读失败。
      `_latest_ex_date` 仍返 None(不改契约),但那个 None 里混进了「没查成」
      —— 与「这只票本来就没除权」在返回值上完全一样。

    ⚠️ **跨进程读不到**:日报 job 与 MCP server 不在同一进程 ⇒ 本函数在日报里读到的
    `record_decision` 那一格**几乎恒为 0,而那不代表没发生过**。如实印出这句,
    别让读的人把「读不到」当成「没有」(本仓最贵的那一类错)。
    """
    out: dict[str, Any] = {"gate_waiver_trace": [], "ex_date_legs": {}, "cross_process_note": True}
    try:
        from src.mcp_servers import record_decision as _rd

        out["gate_waiver_trace"] = list(_rd._GATE_WAIVER_TRACE_FAILURES)
        # 🔴 2026-10-14 · 跨进程落点:MCP 进程失败时同时追加本地文件 ⇒ 读今日文件(读得到 ⇒ 这一格不再是「读不到」)
        import json as _json

        from src.core.time_utils import today_cn as _tcn

        f = ROOT / _rd.GATE_WAIVER_TRACE_FILE_FMT.format(ymd=_tcn().strftime("%Y%m%d"))
        if f.exists():
            for ln in f.read_text(encoding="utf-8").splitlines():
                try:
                    out["gate_waiver_trace"].append(str(_json.loads(ln).get("gate") or "?"))
                except ValueError:
                    out["gate_waiver_trace"].append("?(行坏)")
        out["cross_process_note"] = False
    except Exception as e:  # noqa: BLE001 · 读不到就说读不到
        out["gate_waiver_trace_error"] = f"{type(e).__name__}: {e!s:.80}"
    try:
        from src.fetch import position_guard as _pg

        out["ex_date_legs"] = dict(_pg._EX_DATE_LEG_FAILURES)
    except Exception as e:  # noqa: BLE001
        out["ex_date_legs_error"] = f"{type(e).__name__}: {e!s:.80}"
    return out


def _silent_swallow_lines(s: dict[str, Any] | None) -> list[str]:
    """静默面段 · **无命中也要出一行**(与 fail-open 段同一条纪律:沉默 = 这段不存在)."""
    if not s:
        return ["【静默面】取数失败(本日缺位 · 如实报,不是「零静默」)"]
    tr = list(s.get("gate_waiver_trace") or [])
    ex = dict(s.get("ex_date_legs") or {})
    if not tr and not ex:
        if s.get("cross_process_note", True):
            return [
                "【静默面】本进程内 0 次(闸豁免留痕 / 除权两条腿)· "
                "⚠️ **日报与 MCP server 不同进程** ⇒ 留痕那一格读到的 0 **是「读不到」不是「没发生」**"
            ]
        return [
            "【静默面】今日 0 次(闸豁免留痕读 MCP 落盘文件 `var/outputs/gate_waiver_trace_failures-<日>.jsonl` · "
            "除权两条腿读本进程)"
        ]
    out = ["🔴 【静默面】有仪表自己失败了 —— 下面这些读数在对应时段**不可信**:"]
    if tr:
        out.append(
            f"　· 闸豁免留痕失败 {len(tr)} 次({', '.join(sorted(set(tr))[:4])})⇒ 上方 fail-open 率**偏低**"
        )
    if ex:
        body = " · ".join(f"{k} {v} 次" for k, v in sorted(ex.items()))
        out.append(
            f"　· 除权腿读失败 {body} ⇒ 那些票的**除权重置检测没跑**(成本锚未重置,账面看不出)"
        )
    return out


def _gate_waiver_lines(w: dict[str, Any] | None) -> list[str]:
    """fail-open 段 · **无豁免时也要出一行**(沉默 = 读的人以为这段不存在)."""
    if not w:
        return ["【闸 fail-open】取数失败(本日缺位 · 如实报,不是「零豁免」)"]
    total = int(w.get("total") or 0)
    if total == 0:
        return ["【闸 fail-open】近 7 日无非 execution 决策 ⇒ **本判据无分母**(不等于零豁免)"]
    items = [
        ("闸18 红旗", int(w.get("g18_redflag") or 0)),
        ("闸18 t1资格", int(w.get("g18_t1") or 0)),
        ("闸19 破位腿", int(w.get("g19_break") or 0)),
        ("闸8b KB 引用", int(w.get("g8b_kb") or 0)),
        ("闸8b HIST 引用", int(w.get("g8b_hist") or 0)),
    ]
    body = " · ".join(f"{k} {v}/{total}({v / total:.0%})" for k, v in items)
    out = [f"【闸 fail-open】近 7 日 {body}"]
    if int(w.get("recorded") or 0) == 0:
        # 🔴 DEC-239 G5(2026-09-25 · `pending_work #760`):原句「下一次裁决庭之后它才开始有信息量」写于列刚建的 08-30,
        #    到 09-25 已 25 天 225 行 0 非空仍照印 ⇒ 过期 caveat 把「活着但从没触发」说成「还没开始计」。
        #    写口只在**读失败路径**(闸18 红旗 / 闸18 t1 资格 / 闸19 破位腿三条 except + 日线不足分支 ·
        #    2026-09-28 起加闸8b:知识库根不在 / HIST 存在性读库失败)⇒
        #    0 = 那些路径这一周没走过(闸读得到),**不是没接线**;它该响的形状由反向自测每次 pytest 种一次
        #    (`tests/unit/test_redflag_gate18.py::test_gate18_read_failure_leaves_waiver_trace`:模拟红旗读失败 ⇒ `gate_waivers` 非空)。
        out.append(
            f"　· 窗口内 {total} 笔 · 触发 0 次(写口只在读失败路径:闸18 红旗 / t1 资格 / 闸19 破位腿 except + 日线不足 · "
            "闸8b 知识库根不在 / HIST 读库失败)"
            "—— 0 = 这一周闸都读得到,不是没接线;「会响」由反向自测钉住(铁律 43.3)"
        )
    if any(v / total >= 0.5 for _, v in items):
        out.append(
            "　· 🔴 **有闸过半在放行** —— 放行本身是设计(闸坏不阻塞主链),但"
            "**一道半数以上时间不生效的闸,不该在任何地方被当成「有人在管」**"
        )
    return out


@scheduled_job(trigger="interval", operation="disk_space_guard", minutes=10)
def job_disk_space_guard() -> dict[str, Any]:
    """每 10 分钟 · 磁盘余量低于危险线即时推(2026-10-16 D 盘写满实证 · 全天候 · 红线 9).

    只读容量;当日同盘第二次起由告警分流收进 18:20 日报(不刷屏)· 日报「本机运维观察」段每天印余量。
    """
    from src.feishu.alerts import alert_disk_space_low
    from src.fetch.host_ops_watch import DISK_FREE_CRIT_BYTES, low_disks, read_disk_free

    disks = read_disk_free()
    low = low_disks(disks)
    if low:
        logger.error(f"disk_space_guard · 低于危险线 · {low}")
        alert_disk_space_low(low, DISK_FREE_CRIT_BYTES)
    return {"disks": disks, "low": [d["drive"] for d in low]}


#: 表体积观察线(`#88` 从台账改成日报机器面 · 2026-09-17)· 表名 → 字节上限。
#: 🔴 2026-10-18 订正(审计 E-13):红旗质押腿早已改读 `pledge_stat_weekly`(`redflag_daily` 注:本表 77.3% 不自洽 · 弃用)、
#:    控股股东口径读 `pledge_holder_latest`,本表机器读方只剩 MCP `query_share_pledge` 按需现查 ⇒ 原理由「质押喂 hard 红旗 ·
#:    表失控 = 红旗面失效」已不成立。用户 10-18 拍板**维持全量周快照**(源保留 · DEC-230 §9),观察线只作磁盘读数。
#:    体积实测:398 MB @08-10 → 490 MB @08-30 → 552 MB @09-17 → 708 MB @10-18(周增约 30 MB)。
TABLE_SIZE_WATCH: dict[str, tuple[int, str]] = {
    "share_pledge_history": (
        1 << 30,
        "全量周快照留存(用户 10-18 拍板维持)· 到线只作磁盘读数 · 机器读方仅 MCP query_share_pledge",
    ),
}
_TABLE_SIZE_WARN_RATIO = 0.8


def read_table_size_watch() -> dict[str, Any]:
    """观察表现体积(`pg_total_relation_size` · 含索引与 TOAST)· 表不存在列进 missing(不是 0 字节)."""
    names = list(TABLE_SIZE_WATCH)
    with db_session() as conn:
        rows = conn.execute(
            "SELECT c.relname AS t, pg_total_relation_size(c.oid) AS b FROM pg_class c"
            " JOIN pg_namespace n ON n.oid = c.relnamespace"
            " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND c.relname = ANY(%(n)s)",
            {"n": names},
        ).fetchall()
    got = {str(r["t"]): int(r["b"]) for r in rows}
    return {
        "rows": [{"table": t, "bytes": got[t]} for t in names if t in got],
        "missing": [t for t in names if t not in got],
    }


def _table_size_lines(t: dict[str, Any] | None) -> tuple[list[str], bool]:
    """表体积观察段 · 返 (行, 是否 urgent)· 到线 🔴 urgent · ≥80% ⚠️ · 读失败如实说读失败."""
    if t is None:
        return (["──────────\n【表体积观察】⚠️ 读取失败 —— 不等于「没超线」"], False)
    segs: list[str] = []
    urgent = False
    for r in t.get("rows") or []:
        limit, advice = TABLE_SIZE_WATCH.get(r["table"], (0, ""))
        if not limit:
            continue
        ratio = r["bytes"] / limit
        mark = "🔴" if ratio >= 1 else ("⚠️" if ratio >= _TABLE_SIZE_WARN_RATIO else "")
        seg = f"{mark}{r['table']} {r['bytes'] / (1 << 20):,.0f} MB / {limit / (1 << 20):,.0f} MB({ratio:.0%})"
        if mark:
            seg += f" · {advice}"
        urgent = urgent or ratio >= 1
        segs.append(seg)
    for m in t.get("missing") or []:
        segs.append(f"⚠️{m} 表不存在(改名或被删 · 观察线要跟着改)")
    if not segs:
        return ([], False)
    return (["──────────\n【表体积观察】" + "　".join(segs)], urgent)


def read_family_new_words() -> dict[str, Any]:
    """切簇词族 · 最近一个数据日**首次**并入某词族的原词(`market_mainline_daily.family_new_raw_words`)+ 当日候选词族
    (`family_candidates` · 2026-10-28 · 同一条线写法不同 ⇒ 藏线 / 拆线 · 读失败只空这一半,不拖累首次并入那一半)."""
    from src.fetch.market_mainline_daily import family_candidates, family_new_raw_words

    with db_session() as conn:
        row = conn.execute(
            "SELECT max(trade_date) AS d FROM limit_list_daily WHERE limit_status IN ('U', 'Z')"
        ).fetchone()
        day = (dict(row) if row else {}).get("d")
        if day is None:
            return {"day": None, "words": [], "candidates": []}
        out: dict[str, Any] = {"day": day, "words": family_new_raw_words(conn, day)}
        try:
            out["candidates"] = family_candidates(conn, day)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"ops_digest · 候选词族读取失败 · {type(e).__name__}: {e}")
            out["candidates"] = None
        return out


def _family_new_words_lines(f: dict[str, Any] | None) -> list[str]:
    """词族新原词段(2026-10-04 · 治「子串误并」:炒菜机器人 / 回转减速器被静默并进机器人簇)· 无新词 ⇒ 不印 · 读失败如实说."""
    if f is None:
        return ["──────────\n【切簇词族 · 首次并入的原词】⚠️ 读取失败 —— 不等于「没有新词」"]
    words = f.get("words") or []
    out: list[str] = []
    if words:
        segs = [f"{w['family']} ← {w['token']}({' · '.join(w['stocks'][:3])})" for w in words]
        out.append(
            f"──────────\n【切簇词族 · 首次并入的原词】{f.get('day')}:"
            + "　".join(segs)
            + "\n  看一眼是不是同一条线 —— 只是同字(厨电 / 医疗器械 / 光伏…)⇒ 加进 "
            "`market_mainline_daily.REASON_TOKEN_FAMILY_EXCLUDES`(改参走 `register_constant_change.py`)"
        )
    cands = f.get("candidates")
    if cands is None and "candidates" in f:
        out.append("──────────\n【切簇词族 · 候选】⚠️ 读取失败 —— 不等于「没有拆线」")
    elif cands:
        segs = [
            f"{c['core']}〔{c['kind']} · {c['n']} 只〕"
            + " / ".join(
                f"{t}({' · '.join(v[:2])}{' …' if len(v) > 2 else ''})" for t, v in c["words"][:4]
            )
            for c in cands
        ]
        out.append(
            f"──────────\n【切簇词族 · 候选(同一条线写法不同)】{f.get('day')}:"
            + "　".join(segs)
            + "\n  藏线 = 合起来够成线、单个写法都不够;拆线 = 两种写法各自成了一行。是同一条线 ⇒ 交用户拍板加进 "
            "`REASON_TOKEN_FAMILIES`;不是 ⇒ 记进 `REASON_FAMILY_NOT_MERGED` 写一句为什么(之后不再报)"
        )
    return out


def read_leader_dedupe() -> dict[str, Any]:
    """主线龙头去重 · 最近一班摘要(`intraday_analysis(task_id='market_mainline_daily').data_layer.leader_dedupe` · DEC-287 M-1)."""
    with db_session() as conn:
        row = conn.execute(
            "SELECT date, data_layer->'leader_dedupe' AS ld, data_layer->>'theme_fallback' AS fb FROM intraday_analysis "
            "WHERE task_id = 'market_mainline_daily' AND data_layer ? 'leader_dedupe' ORDER BY id DESC LIMIT 1"
        ).fetchone()
    r = dict(row) if row else {}
    return {"day": r.get("date"), "stats": r.get("ld"), "theme_fallback": r.get("fb")}


def _leader_dedupe_lines(x: dict[str, Any] | None) -> list[str]:
    """主线龙头按归属段(DEC-306 一票一源 · 原 DEC-287 M-1 摘要 · 2026-10-14 元文件审计 #850 组 B:摘要只有写方)· 本班没有换人 ⇒ 不印 · 读失败如实说."""
    if x is None:
        return ["──────────\n【龙头按归属】⚠️ 读取失败 —— 不等于「今天没有线换龙头」"]
    if x.get("theme_fallback"):  # 🔴 DEC-307 评审 M4:题材页失败退回概念切簇页 —— 不许静默
        return [
            f"──────────\n【题材页】🔴 {x.get('day')} 题材页失败、退回概念切簇页:{x.get('theme_fallback')}"
            "\n  当班主线页的键是概念码、读数按概念成员 ⇒ 跨日读方按题材换算照常,但页上家数 / 龙头是旧口径 · 交 Code 查"
        ]
    st = x.get("stats")
    if isinstance(st, dict) and st.get("mode") == "theme":
        from src.fetch.market_mainline_daily import leader_dedupe_line

        return [f"──────────\n【题材页】{x.get('day')}:{leader_dedupe_line(st)}"]
    if not isinstance(st, dict) or not (st.get("conflicts") or st.get("moved")):
        return []
    from src.fetch.market_mainline_daily import leader_dedupe_line

    moved = [
        f"{m.get('cluster_name')}:{m.get('old_leader')} → {m.get('new_leader') or '空出'}(归 {m.get('home_cluster')})"
        for m in (st.get("moved") or [])[:4]
        if isinstance(m, dict)
    ]
    return [
        f"──────────\n【龙头按归属】{x.get('day')}:{leader_dedupe_line(st)}"
        + (("\n  " + " · ".join(moved)) if moved else "")
        + "\n  周会念:换人 / 空出多的线 = 原龙头只是挂名(它的说法归了别的线)· 一票一源 DEC-306"
    ]


# ════════════════════════════════════════════════════════════════
# W2-1(2026-10-14)· DEC-287 M-2 / M-3 两个新 job 的日报接法 —— job 返回值只进 pm2 日志(registry 不落库),
#   日报从**它们写的表本身**读「这班跑没跑 · 写了几行 · 对上 / 待裁几个 · 吸筹态几个」。
#   三条路:None = 读失败(如实说「不等于 0」)· 表未建 / 无行 = 一行说明 · 有数 = 一行读数(只报 · 不 urgent)。
# ════════════════════════════════════════════════════════════════


def read_sector_taxonomy_digest(day: date_type | None = None) -> dict[str, Any]:
    """17:20 `sector_taxonomy_map` 这一班(DEC-287 M-2)· auto 行每班整表 upsert ⇒ 今天写过的 auto 行数 = 这班写了几行."""
    from src.core.time_utils import today_cn as _tcn

    d = day or _tcn()
    with db_session() as conn:
        has = conn.execute("SELECT to_regclass('public.sector_taxonomy_map') AS t").fetchone()
        if not (has and dict(has).get("t")):
            return {"day": d, "table_missing": True}
        row = conn.execute(
            "SELECT count(*) AS n,"
            " count(*) FILTER (WHERE source = 'auto'"
            "   AND (computed_at AT TIME ZONE 'Asia/Shanghai')::date = %(d)s) AS written,"
            " max(computed_at) FILTER (WHERE source = 'auto') AS last_auto,"
            " count(*) FILTER (WHERE status = 'matched') AS matched,"
            " count(*) FILTER (WHERE status = 'pending') AS pending,"
            " count(*) FILTER (WHERE status = 'ruled') AS ruled,"
            " count(*) FILTER (WHERE pending_reasons ? 'one_to_many') AS one_to_many"
            " FROM sector_taxonomy_map",
            {"d": d},
        ).fetchone()
    return {"day": d, "table_missing": False, **(dict(row) if row else {})}


def _sector_taxonomy_lines(x: dict[str, Any] | None) -> list[str]:
    """【板块对照表 · 17:20】一行:这班写了几行 · 锚 / 对上 / 待裁(一对多)/ 已裁 · 读失败如实说."""
    head = "──────────\n【板块对照表 · 17:20】"
    if x is None:
        return [head + "⚠️ 读取失败 —— 不等于「这班跑了」,也不等于「0 待裁」"]
    if x.get("table_missing"):
        return [head + "⚠️ 表 `sector_taxonomy_map` 未建(迁移 0305 未跑)—— 不等于「没有待裁」"]
    n = int(x.get("n") or 0)
    if n == 0:
        return [head + "⚠️ 表里一行都没有(17:20 那班从没写成)—— 不等于「三套分类都对上了」"]
    written = int(x.get("written") or 0)
    last = x.get("last_auto")
    last_txt = (
        last.astimezone(_CN_TZ).strftime("%m-%d %H:%M") if isinstance(last, datetime) else "—"
    )
    run = (
        f"今天这班写了 {written} 行(auto · 上次重算 {last_txt})"
        if written
        else f"⚠️ 今天这班没写(上次重算 {last_txt})—— 每班整表重算,没写 = 没跑或整班失败,不等于「没有变化」"
    )
    pending = int(x.get("pending") or 0)
    return [
        head
        + run
        + f" · 锚 {n} · 对上 {x.get('matched') or 0} · 待裁 {pending}({pending / n:.0%} · 其中一对多 {x.get('one_to_many') or 0})"
        + f" · 已裁 {x.get('ruled') or 0}"
        + "\n  修正触发(判据五件 `sector_taxonomy.OVERLAP_MIN`):待裁占比连续两周 > 50% ⇒ 复审线;概念锚天然跨线,待裁多先看对侧列"
    ]


def _accumulation_expected_day(now: datetime) -> date_type | None:
    """18:20 时该有的最近一班 = 上一个交易日 20:06 那班(当天 20:06 之后手跑则是今天)· 日历读不到 ⇒ None(不判)."""
    try:
        from src.calendar import is_trading_day, load_calendar_into_memory, prev_trading_day

        d = now.date()
        try:
            today_trading = is_trading_day(d)
        except Exception:  # noqa: BLE001 · 本进程还没载日历(手跑)⇒ 载一次再判
            load_calendar_into_memory()
            today_trading = is_trading_day(d)
        if today_trading and (now.hour, now.minute) >= (20, 6):
            return d
        return prev_trading_day(d)
    except Exception as e:  # noqa: BLE001 · 判不了就不判,段里如实说
        logger.warning(f"ops_digest · 板块吸筹应有班次判不了 · {type(e).__name__}: {e}")
        return None


def read_sector_accumulation_digest(now: datetime | None = None) -> dict[str, Any]:
    """20:06 `sector_accumulation_daily` 最近一班(DEC-287 M-3 · 按 trade_date 整日重写 · 行数 = 这班写了几行)."""
    n_ = now or now_cn()
    out: dict[str, Any] = {"expected": _accumulation_expected_day(n_), "table_missing": False}
    with db_session() as conn:
        has = conn.execute("SELECT to_regclass('public.sector_accumulation_daily') AS t").fetchone()
        if not (has and dict(has).get("t")):
            return {**out, "table_missing": True}
        row = conn.execute(
            "SELECT max(trade_date) AS d FROM sector_accumulation_daily WHERE trade_date <= %(d)s",
            {"d": n_.date()},
        ).fetchone()
        latest = dict(row).get("d") if row else None
        out["latest"] = latest
        if latest is None:
            return out
        st = conn.execute(
            "SELECT count(*) AS n,"
            " count(*) FILTER (WHERE accumulate_state = 'accumulate') AS acc,"
            " count(*) FILTER (WHERE accumulate_state = 'unknown') AS unk,"
            " max(computed_at) AS computed_at"
            " FROM sector_accumulation_daily WHERE trade_date = %(d)s",
            {"d": latest},
        ).fetchone()
        out.update(dict(st) if st else {})
        miss = conn.execute(
            "SELECT DISTINCT b FROM sector_accumulation_daily, jsonb_array_elements_text(accumulate_basis) AS b"
            " WHERE trade_date = %(d)s AND b LIKE '缺源:%%'",
            {"d": latest},
        ).fetchall()
    out["misses"] = sorted({str(dict(m).get("b") or "").removeprefix("缺源:") for m in miss} - {""})
    return out


def _sector_accumulation_lines(x: dict[str, Any] | None) -> list[str]:
    """【板块吸筹页 · 20:06】一行:最近一班是哪天 · 写了几行 · 吸筹态 / unknown 几个 · 缺源 · 该有的班没来 ⇒ ⚠️."""
    head = "──────────\n【板块吸筹页 · 20:06】"
    if x is None:
        return [head + "⚠️ 读取失败 —— 不等于「这班跑了」,也不等于「0 个板块在吸筹」"]
    if x.get("table_missing"):
        return [
            head
            + "⚠️ 表 `sector_accumulation_daily` 未建(迁移 0305 未跑)—— 不等于「没有板块在吸筹」"
        ]
    latest, exp = x.get("latest"), x.get("expected")
    if latest is None:
        return [head + "⚠️ 表里一行都没有(20:06 那班从没写成 / 首日)—— 不等于「没有板块在吸筹」"]
    n = int(x.get("n") or 0)
    acc, unk = int(x.get("acc") or 0), int(x.get("unk") or 0)
    at = x.get("computed_at")
    at_txt = f"(写于 {at.astimezone(_CN_TZ):%m-%d %H:%M})" if isinstance(at, datetime) else ""
    seg = (
        f"最近一班 @{latest}{at_txt}:写了 {n} 行 · 吸筹态 {acc}({acc / n:.1%})· unknown {unk}({unk / n:.1%})"
        if n
        else f"最近一班 @{latest}:0 行"
    )
    seg += f" · 缺源 {'/'.join(x['misses'])}" if x.get("misses") else " · 缺源 无"
    warn = ""
    if exp is None:
        warn = "\n  (交易日历读不到 · 没判「该有的那班来没来」)"
    elif latest < exp:
        warn = f"\n  ⚠️ 应有 @{exp} 那班、最近一班停在 @{latest} —— 20:06 没跑或整日失败(查 job_fail 台账 / pm2 日志)· 不等于「没有板块在吸筹」"
    if x.get("misses"):
        warn += "\n  ⚠️ 缺源 = 那几列整列空(该源读失败 · 吸筹判据用到的资金流缺 ⇒ 多半落 unknown)"
    return [
        head
        + seg
        + warn
        + "\n  修正触发(判据五件 `sector_accumulation.ACC_*`):吸筹态占比恒 < 2% 或 > 30% ⇒ 线过严 / 过松;unknown 连续 5 日 > 20% ⇒ 资金流断供"
    ]


# ── 读数用没用账(W8 第 9 组 · DEC-338 · 设计稿 §14.6 F11 · 接替旧「用没用」账 `design_usage_ledger`)──────────
#: 日报里逐键列几条(按出现次数排 · 读数按全部算 · 只截展示)
READING_USAGE_TOP = 8
#: 「近 N 周没人引」名单印几条(其余印个数)
READING_UNUSED_SHOW = 12


def read_reading_usage_digest(
    day: date_type | None = None, conn: Any | None = None
) -> dict[str, Any]:
    """18:20 日报读口 · 读数用没用账(`reading_usage_ledger` · 交易日 18:15 `reading_usage.build` 写).

    返 {day, empty, first_day, last_day, rows[{reading_key, n_support, n_against, n_mismatch, n_gap, n_cited, not_in_dictionary}],
    unused[读数键], unused_weeks};账里一行都没有 ⇒ {empty: True}(段里写「还没有记录」· 不列「没人引」);读失败照抛(调用方接)。
    """
    from psycopg.rows import dict_row

    from src.core.time_utils import today_cn as _tcn
    from src.fetch.reading_usage import UNUSED_WEEKS, unused_readings

    d = day or _tcn()

    def _read(c: Any) -> dict[str, Any]:
        with c.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT min(trade_date) AS first_day, max(trade_date) AS last_day FROM reading_usage_ledger "
                "WHERE trade_date <= %s",
                (d,),
            )
            m = dict(cur.fetchone() or {})
            if m.get("last_day") is None:
                return {"day": d, "empty": True}
            cur.execute(
                "SELECT reading_key, n_support, n_against, n_mismatch, n_gap, detail FROM reading_usage_ledger "
                "WHERE trade_date = %s ORDER BY reading_key",
                (m["last_day"],),
            )
            rows = []
            for r in cur.fetchall():
                det = r.get("detail") if isinstance(r.get("detail"), dict) else {}
                rows.append(
                    {
                        "reading_key": str(r["reading_key"]),
                        **{
                            k: int(r.get(k) or 0)
                            for k in ("n_support", "n_against", "n_mismatch", "n_gap")
                        },
                        "n_cited": int(det.get("n_cited") or 0),
                        "not_in_dictionary": bool(det.get("not_in_dictionary")),
                    }
                )
        return {
            "day": d,
            "empty": False,
            "first_day": m["first_day"],
            "last_day": m["last_day"],
            "rows": rows,
            "unused": unused_readings(c, d, UNUSED_WEEKS),
            "unused_weeks": UNUSED_WEEKS,
        }

    if conn is not None:
        return _read(conn)
    with db_session() as c:
        return _read(c)


def _reading_usage_lines(x: dict[str, Any] | None) -> list[str]:
    """【读数用没用】段(纯函数 · 只报 · 不 urgent · 死件候选只提议不自动删 · 铁律 53)."""
    head = "──────────\n【读数用没用 · 18:15】"
    if x is None:
        return []
    if x.get("error"):
        return [head + f"⚠️ 读失败({x['error']})—— 不等于「没人引」,也不等于「全都在用」"]
    if x.get("empty"):
        return [
            head
            + "还没有记录(`reading_usage_ledger` 一行都没有 · 作业交易日 18:15)⇒ 不列「没人引」(不是全都没人用)"
        ]
    rows: list[dict[str, Any]] = list(x.get("rows") or [])
    last, day = x.get("last_day"), x.get("day")
    seg = f"最近一天 @{last}"
    if last != day:
        seg += f"(@{day} 账里没有行:作业没跑,或那天没有指令 / 放过 / 不符拒单可数)"
    if not rows:
        seg += ":0 个读数键"
    else:
        tot = {
            k: sum(r[k] for r in rows) for k in ("n_support", "n_against", "n_mismatch", "n_gap")
        }
        seg += (
            f":{len(rows)} 个读数键 · 引作支持 {tot['n_support']} 次 · 反对 {tot['n_against']} 次 · "
            f"与事实不符 {tot['n_mismatch']} 次 · 写成缺位 {tot['n_gap']} 次"
        )
    lines = [head + seg]
    if rows:
        top = sorted(rows, key=lambda r: (-(r["n_cited"] + r["n_gap"]), r["reading_key"]))
        parts = [
            f"`{r['reading_key']}` 支{r['n_support']}/反{r['n_against']}/不符{r['n_mismatch']}/缺{r['n_gap']}"
            + ("(字典里没有)" if r["not_in_dictionary"] else "")
            for r in top[:READING_USAGE_TOP]
        ]
        more = len(top) - READING_USAGE_TOP
        lines.append("  逐键:" + " · ".join(parts) + (f" · …另 {more} 个" if more > 0 else ""))
        bad = [r["reading_key"] for r in rows if r["n_mismatch"]]
        if bad:
            lines.append("  ⚠ 所引与事实不符的读数:" + " · ".join(f"`{k}`" for k in bad))
        nd = [r["reading_key"] for r in rows if r["not_in_dictionary"]]
        if nd:
            lines.append(
                "  ⚠ 引了读数字典里没有的键(写口 / 字典有一边没跟上):"
                + " · ".join(f"`{k}`" for k in nd)
            )
    unused = list(x.get("unused") or [])
    w = x.get("unused_weeks")
    first = x.get("first_day")
    young = (
        isinstance(first, date_type)
        and isinstance(day, date_type)
        and (day - first).days < 7 * int(w or 0)
    )
    shown = " · ".join(f"`{k}`" for k in unused[:READING_UNUSED_SHOW]) + (
        f" · …另 {len(unused) - READING_UNUSED_SHOW} 个"
        if len(unused) > READING_UNUSED_SHOW
        else ""
    )
    if not unused:
        lines.append(f"  近 {w} 周没人引的读数:0 个")
    elif young:
        lines.append(
            f"  近 {w} 周没人引的读数 {len(unused)} 个(账从 @{first} 起才有行 · 不满 {w} 周 ⇒ 只是「至今没人引」,不当死件候选):{shown}"
        )
    else:
        lines.append(
            f"  ⚠ 近 {w} 周没人引的读数 {len(unused)} 个(死件候选 · 交周日系统维护会 · 只提议不自动删 · 铁律 53):{shown}"
        )
    return lines


def read_exright_shift_today() -> list[str]:
    """今日除权平移落盘的行(`var/outputs/exright_shift-<今日>.md` · 06:55 作业写 · 没有文件 = 今日无除权事件)."""
    from src.core.time_utils import today_cn as _tcn

    f = ROOT / "var" / "outputs" / f"exright_shift-{_tcn().strftime('%Y%m%d')}.md"
    if not f.exists():
        return []
    return [ln[2:] for ln in f.read_text(encoding="utf-8").splitlines() if ln.startswith("- ")]


def _exright_lines(rows: list[str] | None) -> list[str]:
    """除权日平移 + 派息对账提醒(2026-10-04 · 情况矩阵)· 无事件不印 · 读失败如实说."""
    nl = chr(10)
    head = "──────────" + nl + "【除权平移 · 派息对账】"
    if rows is None:
        return [head + "⚠️ 读取失败 —— 不等于「今日无除权」"]
    if not rows:
        return []
    return [
        head
        + "(06:55 盘前机械平移 · 派息不自动入现金账 —— 核券商现金后 set_account_cash)"
        + nl
        + "  "
        + (nl + "  ").join(rows)
    ]


def read_large_order_flow_parity() -> dict[str, Any] | None:
    """主动买卖差(内外盘)5 分钟序列(`large_order_flow_5m` · 16:30 job)最近一次汇总行的写入与对账结果 + 烧穿日应急源覆盖.

    读 `intraday_analysis(task_id='fetch_large_orders_eod')` 最新一行的 `analysis_layer.flow_5m`;没有行 ⇒ None(不印)。
    2026-10-12 补:对账不等原本只记在汇总行与 warning 日志 ⇒ 没有人会去看(铁律 43.2 换载体)。
    2026-11-06 补(审计 B3 / B5):同一行的 `vendors` / `bj_missing` + 同日分钟线归档的供数源与北交所缺位(`bars`)——
    烧穿日腾讯顶上、北交所全缺,此前没有任何地方说。
    2026-11-11 补(P3 集成 · 盯盘面如实):同一行的 `universe_source` / `surface_notes`(这一班取数面是不是盯盘面全量 ·
    写方 `large_orders_job.print_universe`)⇒ `universe_note` 一句人话(退回 SQL / 缺 N 类来源;全量或旧行没有这两个键 ⇒ None 不印)。
    """
    with db_session() as conn:
        row = conn.execute(
            "SELECT date, analysis_layer->'flow_5m' AS f, analysis_layer->'vendors' AS v, "
            "analysis_layer->'bj_missing' AS bj, analysis_layer->>'universe_source' AS us, "
            "analysis_layer->'surface_notes' AS sn FROM intraday_analysis "
            "WHERE task_id = 'fetch_large_orders_eod' ORDER BY date DESC, id DESC LIMIT 1"
        ).fetchone()
    if not row or not row.get("f"):
        return None
    f = dict(row["f"])
    f["date"] = row["date"]
    f["vendors"] = dict(row.get("v") or {})
    f["bj_missing"] = list(row.get("bj") or [])
    # 盯盘面窄没窄(键不存在的旧行 ⇒ us / sn 都是 NULL ⇒ 不印)
    _src = str(row.get("us") or "")
    _notes = [str(n) for n in (row.get("sn") or []) if n] if isinstance(row.get("sn"), list) else []
    if _src == "fallback_sql":
        f["universe_note"] = "这一班盯盘面取不到,退回基础宇宙(持仓 ∪ 活的卖出腿 ∪ 持仓剧本)"
    elif _notes:
        f["universe_note"] = f"这一班盯盘面缺 {len(_notes)} 类来源:{'; '.join(_notes[:4])[:160]}"
    else:
        f["universe_note"] = None
    try:
        f["bars"] = read_bars_emergency_coverage(row["date"])
    except Exception as e:  # noqa: BLE001 · 分钟线那半读不到只少这半句
        f["bars"] = {"error": f"{type(e).__name__}: {e!s:.80}"}
    return f


def read_bars_emergency_coverage(day: Any) -> dict[str, Any]:
    """同日分钟线归档(`intraday_bars_daily` · 16:25)的供数源分布 + 采集面里北交所缺几只(审计 B4 / B5 · 2026-11-06)."""
    from src.fetch.intraday_bars_archive import target_codes
    from src.fetch.tx_tick import is_bj

    with db_session() as conn:
        rows = conn.execute(
            "SELECT code, source FROM intraday_bars_daily WHERE trade_date = %s AND granularity = '1min' "
            "GROUP BY code, source",
            (day,),
        ).fetchall()
    sources: dict[str, int] = {}
    have: set[str] = set()
    for r in rows:
        sources[str(r["source"])] = sources.get(str(r["source"]), 0) + 1
        have.add(str(r["code"]))
    bj_target = [c for c in target_codes(day) if is_bj(c)]
    return {
        "sources": sources,
        "bj_target": len(bj_target),
        "bj_missing": sorted(c for c in bj_target if c not in have),
    }


def _emergency_coverage_lines(f: dict[str, Any]) -> list[str]:
    """【烧穿日应急源】一段:主动买卖差 / 分钟线有非 iFinD 供数或北交所缺才印(正常日不印 · 纯函数)."""
    from src.fetch.large_orders_job import bj_gap_note

    vend = dict(f.get("vendors") or {})
    bj = list(f.get("bj_missing") or [])
    raw_bars = f.get("bars")
    bars: dict[str, Any] = raw_bars if isinstance(raw_bars, dict) else {}
    bsrc = dict(bars.get("sources") or {})
    bbj = list(bars.get("bj_missing") or [])
    off_ifind = any(k != "ifind" for k in vend) or any(k != "ifind" for k in bsrc)
    # 正常日(全 iFinD)北交所缺是别的原因(停牌 / 瞬时空返 · 归档日志已列)⇒ 不在这段报;烧穿日才是「腾讯不覆盖」
    if not (off_ifind or bj or bars.get("error")):
        return []
    nl = chr(10)
    parts = [
        f"主动买卖差尾盘 3 秒档 · 数据日 {f.get('date')} · 供数 {vend or '无'}"
        + (f" · 🔴 {bj_gap_note(bj)}" if bj else "")
    ]
    if bars.get("error"):
        parts.append(f"分钟线归档 · 读取失败({bars['error']})—— 不等于「没缺」")
    else:
        parts.append(
            f"分钟线归档 · 供数 {bsrc or '无'}"
            + (
                f" · 🔴 {bj_gap_note(bbj)} / 采集面北交所 {bars.get('bj_target', 0)} 只"
                if bbj and any(k != "ifind" for k in bsrc)
                else (f" · 北交所缺 {len(bbj)} 只(非应急日 · 看 16:25 归档日志)" if bbj else "")
            )
        )
    return [
        "──────────"
        + nl
        + "【烧穿日应急源(iFinD 行情池断 ⇒ 腾讯顶上 · 北交所无应急源)】"
        + nl
        + "  "
        + (nl + "  ").join(parts)
    ]


def _large_order_parity_lines(f: dict[str, Any] | None | bool) -> list[str]:
    """大单序列对账一段:写失败 / 对账不等才印(正常不印 · 读失败如实说)."""
    nl = chr(10)
    head = "──────────" + nl + "【DEC-026 大单全天序列 · 对账】"
    if f is None:
        return []
    if f is True:
        return [head + "⚠️ 读取失败 —— 不等于「对账正常」"]
    if not isinstance(f, dict):
        return []
    emerg = _emergency_coverage_lines(f)
    bad = list(f.get("parity_mismatch") or [])
    err = f.get("error")
    # 盯盘面窄了(`read_large_order_flow_parity` 读的 universe_note)⇒ 跟一句人话 · ⚠️ = 黄(`line_severity` 认 ⚠️)
    unote = f.get("universe_note")
    uline = f"⚠️ {unote}(取数面不是盯盘面全量 · 作战台读不到面外票的尾盘主动买卖)" if unote else None
    if not bad and not err:
        if uline:
            return [head + nl + "  " + f"数据日 {f.get('date')} · {uline}", *emerg]
        return emerg
    parts = [f"数据日 {f.get('date')} · 写入 {f.get('codes', 0)} 只 / {f.get('rows', 0)} 行"]
    if uline:
        parts.append(uline)
    if err:
        parts.append(f"🔴 写入失败:{str(err)[:120]}(汇总照写 · 5 分钟槽缺)")
    if bad:
        parts.append(
            f"🔴 槽合计 ≠ 汇总 {len(bad)} 只:{', '.join(map(str, bad[:8]))}"
            "(取数端筛线与 DEC-026 谓词漂了 · 看汇总行 dropped_non_dec026)"
        )
    return [head + nl + "  " + (nl + "  ").join(parts), *emerg]


#: 18:20 那一版回撤是上一交易日的数时,那一行行尾的提醒(工单 2026-11-24 第二轮 R13-b · 净值快照 22:52 才落 ⇒ 当晚重出)
DRAWDOWN_STALE_NOTE = "⚠️ 截至上一交易日(净值快照 22:52 才落 · 当晚重出)"


def invest_reading_lines(
    hedge: dict[str, Any] | None,
    idle_cash: dict[str, Any] | None,
    *,
    nav_expected: date_type | None = None,
) -> tuple[list[str], bool]:
    """对冲触发四条 + 闲置现金的印面(原 `render_digest` 内联段 · DEC-287 L-8 抽出 · 文字一字未改).

    `nav_expected` = 今晚该有净值快照的那一天(交易日的 18:20 = 件的日期 · 非交易日 None):回撤日期早于它 ⇒ 那一行行尾加
    `DRAWDOWN_STALE_NOTE`(第二轮 R13-b · 庭段 A 11-23 夜把 11-20 的 −0.65% 当成了当天的数)。
    """
    lines: list[str] = []
    urgent = False
    # 对冲触发四条(`pending_work#131` · 铁律 43.2 换载体)· **只报数不出建议**
    if hedge:
        dd = hedge.get("drawdown_pct")
        dd_s = f"{dd:+.2f}%" if dd is not None else "无数据"
        top = hedge.get("top_direction_pct") or 0.0
        dd_day = str(hedge.get("drawdown_date") or "")[:10]
        stale = bool(nav_expected and dd_day and dd_day < nav_expected.isoformat())
        since = hedge.get("drawdown_since_1112_pct")
        marks = [
            (
                # 台账 #1331:按「自 2026-11-12 起」口径判 · 老口径(自历史峰值)只并排印
                "①自峰值回撤≥15%",
                hedge.get("hit_drawdown"),
                (
                    f"自 2026-11-12 起 {since:+.2f}%(按它判 · DEC-332)"
                    if since is not None
                    else "🔴 **本轮判不了**(自 2026-11-12 起口径读不到)"
                )
                + f" · 老口径自历史峰值 {dd_s} @{hedge.get('drawdown_date') or '-'}(只作并排读数)"
                + (f" {DRAWDOWN_STALE_NOTE}" if stale else ""),
            ),
            (
                "②单方向暴露≥40%",
                hedge.get("hit_concentration"),
                # 🔴 降级口径下不判闸(见 read_hedge_triggers)⇒ 这一格必须说「算不出来」,
                #    不能显示一个由意图比例算出的 `top` 让人以为它是真敞口。
                (
                    f"🔴 **本轮判不了**(口径={hedge.get('exposure_basis')} · "
                    f"意图口径参考 {top:.1f}% · 查 holdings 的 cash/quantity_shares/current_price)"
                    if hedge.get("concentration_unjudgeable")
                    else f"最大 {top:.1f}%"
                ),
            ),
            ("③用户主动提出", hedge.get("hit_user"), "机器判不了"),
            (
                "④首笔期指/期权实盘",
                hedge.get("hit_first_futures"),
                f"{hedge.get('futures_executed_n', 0)} 行",
            ),
        ]
        hit_n = sum(1 for _w, h, _d in marks if h is True)
        lines.append(
            "\n".join(
                [
                    "──────────",
                    f"【对冲触发四条 · #131】命中 {hit_n}/4(只报数 · 不出建议)",
                ]
            )
        )
        for what, h, detail in marks:
            icon = "🔴" if h is True else ("—" if h is None else "·")
            lines.append(f"　{icon} {what}:{detail}")
        if hedge.get("basis") == EXPOSURE_ATTRIBUTION_BASIS:
            # 台账 #1137:② 的归属口径如实印(原「#117 未补齐前按方向算」那句 —— #117 08-18 已结、环节维已标 82/86 只)
            att = hedge.get("attribution") or {}
            dirs_top = (hedge.get("dir_exposure") or [{}])[0]
            parts = [
                f"{lbl} {len(att.get(k) or [])} 只"
                for k, lbl in (
                    ("sector", "方向内按环节"),
                    ("direction", "方向内未标环节(按方向)"),
                    ("sw", "方向外按申万行业(L3 · 缺则 L2)"),
                    ("etf", "ETF 单列"),
                )
                if att.get(k)
            ]
            line = "　· ② 归属:" + (" · ".join(parts) or "无持仓")
            if dirs_top.get("direction"):
                line += f" · 最大桶「{dirs_top['direction']}」{dirs_top.get('n', 0)} 只"
            if att.get("unattributed"):
                line += (
                    f" · ⚠️ 未归属 {len(att['unattributed'])} 只"
                    f"({'、'.join(att['unattributed'][:5])} · 不在 active 方向也查不到申万行业 ⇒ 各自成桶,只按单票计)"
                )
            lines.append(line)
        # 🔴 占比口径必须上卡面(2026-08-31)· 闸 ②(≥40%)直接读这个数
        _eb = hedge.get("exposure_basis")
        if hedge.get("concentration_unjudgeable") or hedge.get("drawdown_unjudgeable"):
            urgent = True
        if _eb and _eb != "derived":
            lines.append(
                f"　⚠️ ② 的方向权重口径 = **{_eb}** —— "
                + (
                    "**全部回落到建仓意图比例**(与派生真占比不是一个数 · 实测偏高约 20%)"
                    if _eb == "fallback"
                    else "部分行回落到意图比例 ⇒ 加总分母是拼的,**只可粗看**"
                )
                + ",查 `holdings` 的 cash / quantity_shares / current_price 缺哪一项"
            )
        # R5-2(2026-08-21):组合 β 一行(手数公式的入参 · 全史 maxDD −18.24% 期间
        # 对冲工具零使用,一个原因是这两个数从没被算过)
        beta, beta_n = hedge.get("beta"), hedge.get("beta_n") or 0
        expo = hedge.get("exposure_yuan")
        expo_wan = f"{expo / 1e4:,.0f}万" if expo is not None else "—"
        if beta is not None:
            # 口径标签用真 n 不写「60d」(复核轮:cutoff=100 自然日 ⇒ 实际 ~66-68 交易日,
            # 写死 60 = 标签漂 · 铁律 38② 族)
            lines.append(
                f"　β={beta}(vs 沪深300 · n={beta_n} 交易日)· 多头敞口 {expo_wan} · "
                f"β×敞口 = {beta * (expo or 0) / 1e4:,.0f}万(全对冲名义额)"
            )
        else:
            lines.append(f"　β=样本不足(n={beta_n})· 多头敞口 {expo_wan}")
        # R5-2 对冲 playbook(**信息件 · 仅触发命中时渲染** · 人在环执行 · 不自动执行):
        # 品种三个候选都给数,选择权在人(机器不替人挑品种);点位刻意不印
        # (日报印昨日点位会被当成执行价 —— 执行时刻现查 get_index_futures_basis)。
        if hit_n > 0 and beta is not None and expo:
            hedge_yuan = beta * expo
            lines.append(
                "　📋 对冲 playbook(触发已命中 · 人在环):\n"
                f"　　手数 = β×敞口 ÷(期指点位×乘数)≈ {hedge_yuan / 1e4:,.0f}万 ÷ 合约面值\n"
                "　　乘数:IF(沪深300)300 元/点 · IC(中证500)200 · IM(中证1000)200;"
                "小盘持仓偏 IC/IM(基差贴水成本自查)\n"
                "　　点位:执行时现查 `get_index_futures_basis`(近月合约)· 卖出开仓做空对冲\n"
                "　　解除:回撤修复至 <10% 或触发条件消除 → 平空腿;**不自动执行,不新增裁决权**"
            )

    # P-2 闲置现金提示(2026-08-21 · AUDIT §1.4 · 纯信息件零建议)· 6.6-8.3 万/年当前拿 0
    # 🔴 视角=下一交易日(18:20 时当日申报窗已关,「今日可做」是马后炮 · 复核轮修)
    if idle_cash and (idle_cash.get("cash_yuan") or 0) >= IDLE_CASH_MIN_YUAN:
        cash_wan = idle_cash["cash_yuan"] / 1e4
        days = idle_cash.get("interest_days")
        nxt = str(idle_cash.get("next_td") or "")[5:]  # MM-DD
        row = f"──────────\n【💰 闲置现金】main {cash_wan:,.0f}万 · 逆回购/货基当前拿 0"
        if days is not None and days >= 3:
            row += (
                f" · 🔴 **明日({nxt})做 1 天期计息 {days} 天**"
                "(周末/节前 · 当周最优时点 · 15:30 前申报)"
            )
        elif days is not None:  # 1 或 2(单日假日前)—— 通用行,不静默任何档(复核轮补)
            row += f" · 下一交易日({nxt})1 天期计息 {days} 天(15:30 前申报)"
        lines.append(row)

    return lines, urgent


def invest_rotation_lines(d: date_type) -> tuple[list[str], int | None]:
    """主线名单轮换段(AUDIT-2026-08-31 批3 A-10 出口② · DEC-287 L11 研判场读数 → 投资读数件)· 返 (行, 零进零出连续天数).

    原住 `run_ops_digest` 里一段内联 · 第二轮 R13 抽出(18:20 日报与净值快照后重出共用 · 行一字未改)。读挂 ⇒ 一行 ⚠️(不是全正常)。
    """
    out: list[str] = []
    streak: int | None = None
    try:
        from src.analytics.key_stock_rotation import rotation_lines, zero_churn_streak

        with db_session() as _c, _c.cursor() as _cur:
            out.extend(rotation_lines(_cur, d))
            streak = zero_churn_streak(_cur, d)
        if streak >= 3:
            out.append(
                f"　· 🔴 **连续 {streak} 个快照日零进零出** —— 验收判据(A-10)是"
                "「连续 3 晚进出数不能全为 0」,**全 0 = 轮换只停在嘴上**。"
                "查 `mainline_review` 当晚结论里有没有逐链写「核过轮出判据、无一命中」"
            )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 主线轮换段读取失败 · {e}")
        out.append(f"⚠️ 主线名单轮换段本轮没查成 —— {type(e).__name__}(不是全正常)")
    return out, streak


def _nav_expected_on(d: date_type) -> date_type | None:
    """今晚该有净值快照的那一天:`d` 是交易日 ⇒ d(净值快照 22:52 跑 · mon-fri 交易日);否则 / 日历判不出 ⇒ None(不加 ⚠️)."""
    try:
        from src.calendar import is_trading_day

        return d if is_trading_day(d) else None
    except Exception as e:  # noqa: BLE001 · 判不出就不加提醒(不许拖垮写件)
        logger.warning(
            f"ops_digest · 交易日判定失败 · 回撤行不加提醒 · {type(e).__name__}: {e!s:.100}"
        )
        return None


def write_invest_readings_file(
    d: date_type,
    hedge: dict[str, Any] | None,
    idle_cash: dict[str, Any] | None,
    *,
    header_note: str | None = None,
    out_dir: Path | None = None,
) -> tuple[str | None, bool, int | None]:
    """投资读数件「组行 + 写件」(工单 2026-11-24 第二轮 R13-a · 18:20 日报与 22:5x 净值快照后重出都调它 · 同一套行).

    行 = 对冲四条 + 闲置现金(`invest_reading_lines` · 回撤早于今晚该有的净值快照日 ⇒ 行尾 ⚠️)+ 主线名单轮换(`invest_rotation_lines`);
    写件 = `ops_digest_desk.write_invest_readings`(件头可加一句 `header_note`)。返 (相对路径 | None, urgent, 零进零出连续天数)。
    """
    from src.fetch.ops_digest_desk import write_invest_readings

    inv, urgent = invest_reading_lines(hedge, idle_cash, nav_expected=_nav_expected_on(d))
    rot, streak = invest_rotation_lines(d)
    path = write_invest_readings(d, [*inv, *rot], header_note=header_note, out_dir=out_dir)
    return path, urgent, streak


def invest_summary_line(
    hedge: dict[str, Any] | None,
    idle_cash: dict[str, Any] | None,
    zero_churn_streak: int | None,
    path: str | None,
) -> tuple[str, bool]:
    """日报里投资读数的一行摘要(纯函数 · D.12 H4)· 返 (行, urgent).

    urgent 只认「集中度判不了」(用户 08-31 拍板 · 降级时闸不出议案但(略)本身要人处置)与零进零出 ≥3 天;
    对冲命中照旧只报数不拉红(DEC-190 · 对冲与否归用户)。
    """
    h = hedge or {}
    hits = sum(
        1
        for k in ("hit_drawdown", "hit_concentration", "hit_user", "hit_first_futures")
        if h.get(k) is True
    )
    unj = bool(h.get("concentration_unjudgeable"))
    cash = (idle_cash or {}).get("cash_yuan")
    parts = [
        f"对冲命中 {hits}/4" if hedge else "对冲四条没读成",
        "🔴 **集中度本轮判不了**" if unj else "集中度可判",
        f"闲置现金 {float(cash) / 1e4:,.0f}万" if cash else "闲置现金 —",
        f"主线名单零进零出连续 {zero_churn_streak} 天"
        if zero_churn_streak is not None
        else "名单轮换 —",
    ]
    churn_red = zero_churn_streak is not None and zero_churn_streak >= 3
    line = (
        "──────────\n【投资读数 · 摘要】"
        + " · ".join(parts)
        + f" → 全文 `{path or '写失败(见日志)'}`(周会 / 庭段 A 读 · DEC-287 L-8)"
    )
    return line, unj or churn_red


def test_db_stale_lines(issues: dict[str, Any] | None) -> list[str]:
    """台账判据体检里「测试库落后 ⇒ pytest 判据不可判」那两行(台账 M101 · 2026-12-03).

    主检出测试库按 DEC-335 G 不自动迁 ⇒ 落后时只把补迁命令印出来,由开发会话手跑;不标红(不是代码回归)。
    """
    stale = (issues or {}).get("test_db_stale_items") or []
    if not stale:
        return []
    tdb = (issues or {}).get("test_db") or {}
    out = [
        f"　⚠️ 测试库落后 · {len(stale)} 条 pytest 判据不可判"
        f"({tdb.get('db')} 在 {tdb.get('at') or '无版本'} · 迁移头 {tdb.get('head')}):"
        + "、".join(str(k) for k in stale[:8])
        + ("…" if len(stale) > 8 else "")
    ]
    if tdb.get("command"):
        out.append(f"　　补迁命令(主检出测试库不自动迁 · DEC-335 G):`{tdb['command']}`")
    return out


def render_digest(
    alerts: list[dict[str, Any]],
    errors: list[dict[str, Any]],
    err_total: int,
    undelivered: list[dict[str, Any]],
    constants: list[dict[str, Any]] | None = None,
    tier_conflicts: list[dict[str, Any]] | None = None,
    stub_drift: dict[str, Any] | None = None,
    pool: dict[str, Any] | None = None,
    issues: dict[str, Any] | None = None,
    downgrades: list[dict[str, Any]] | None = None,
    monthly: dict[str, Any] | None = None,
    chain: dict[str, Any] | None = None,
    handoff: dict[str, Any] | None = None,
    clock_drift: dict[str, Any] | None = None,
    hedge: dict[str, Any] | None = None,
    orphans: dict[str, Any] | None = None,
    mcp_probe: dict[str, Any] | None = None,
    idle_cash: dict[str, Any] | None = None,
    ledger: dict[str, Any] | None = None,
    quota: dict[str, Any] | None = None,
    pauses: list[dict[str, Any]] | None = None,
    waivers: dict[str, Any] | None = None,
    unguarded: dict[str, Any] | None = None,
    mlgap: dict[str, Any] | None = None,  # DEC-208 ① 防复发判据(**keyword-only 传**)
    # 🔴 PLAN 8.3 · 夜链日期语义 —— **必须加在参数表末尾且 keyword 传**:
    #    上面那一长串是位置参,插在中间会把 r11/hedge/orphans… 全体错位一格
    #    (调用点是位置传的,而错位后类型仍然「像」dict ⇒ 不会报错,只会静默渲染错东西)。
    date_semantics: dict[str, Any] | None = None,
    # 🔴 DEC-211 §1.3 / PLAN 2.8 · 存活核回执(`plan_survival.read_plan_survival_receipt`)—— 同样末尾 keyword 传
    plan_survival: dict[str, Any] | None = None,
    # 🔴 DEC-211 §1.1 / §1.4 · PLAN 2.11 · 三个预案探针(stuck_born / missing_carrier_buy / plan_review)的日报出口
    plan_probes: dict[str, Any] | None = None,
    # 🔴 PLAN 9.9 · 仪表自己静默失败的进程内计数 —— 同样末尾 keyword 传
    silent: dict[str, Any] | None = None,
    # 🔴 B2-5(2026-09-08)· 列级消费方审计 —— 同样**末尾 keyword 传**(理由见上面那段错位警告)
    col_consumers: dict[str, Any] | None = None,
    mirror_drift: dict[str, Any] | None = None,
    skill_drift: dict[str, Any] | None = None,
    # 🔴 `pending_work #333`(2026-09-11)· 09:00 哨兵卡一兜底回执(原机械放行档那一半 DEC-338 已退役)—— 同样末尾 keyword 传
    sentinel_guard: dict[str, Any] | None = None,
    # 🔴 DEC-245 W4(2026-09-26)· tushare 日更备源核对账(`tushare_backup.read_latest`)—— 同样末尾 keyword 传
    tushare_backup: dict[str, Any] | None = None,
    # 🔴 DEC-246 W3(2026-09-26)· 八项 tushare 新维度校准读口(`tushare_dimensions.read_calibration`)—— 末尾 keyword 传;
    #    `False` = 调用方没接这段(旧调用点)· None = 接了但没读成(段里印「没读成」)
    w3_dimensions: dict[str, Any] | None | bool = False,
    # 🔴 `pending_work #340`(2026-09-11 用户拍板)· 保护位退让型再到价(不单推 · 并入本段)—— 末尾 keyword 传
    retreat_refires: list[dict[str, Any]] | None = None,
    # 🔴 A6(2026-09-17)· 终稿印的四价有没有落库 —— 同样末尾 keyword 传;`False` = 调用方没接这段(旧调用点)
    final_price_drift: dict[str, Any] | None | bool = False,
    # 🔴 `#88` 改载体(2026-09-17)· 表体积观察 —— 同样末尾 keyword 传;`False` = 调用方没接这段
    table_sizes: dict[str, Any] | None | bool = False,
    # 🔴 `#606` / `#624` 改载体(2026-09-18)· 本机运维观察(Windows 更新暂停到期 · Claude 桌面版新版)
    host_ops: dict[str, Any] | None | bool = False,
    # 🔴 2026-10-04 · 切簇词族首次并入的原词 —— 同样末尾 keyword 传;`False` = 调用方没接这段
    family_words: dict[str, Any] | None | bool = False,
    leader_dedupe: dict[str, Any] | None | bool = False,
    # 🔴 2026-10-04 · 除权平移 + 派息对账提醒 —— 同样末尾 keyword 传;`False` = 调用方没接这段
    exright: list[str] | None | bool = False,
    large_order_parity: dict[str, Any] | None | bool = None,
    # 🔴 W2-1(2026-10-14)· DEC-287 M-2 / M-3 两个新 job + F3「自检上次真响」—— 同样末尾 keyword 传;`False` = 调用方没接这段
    sector_taxonomy: dict[str, Any] | None | bool = False,
    sector_accumulation: dict[str, Any] | None | bool = False,
    liveness: dict[str, Any] | None | bool = False,
    # 🔴 读数用没用账(W8 第 9 组 · DEC-338 · 接替整链 1.10 的旧「用没用」账 · `read_reading_usage_digest` 的返回)—— 末尾 keyword 传;
    #    `False` = 调用方没接这段 · 名字照旧(参数名不改 · 形状改了 · W8 回执接缝声明)
    usage_ledger: dict[str, Any] | None | bool = False,
    # 🔴 W7b B8 · 未送达日志里队列没有的那几张(`undelivered_log_only`)—— 末尾 keyword 传;`False` = 调用方没接这段 · None = 读挂
    undelivered_log: list[dict[str, Any]] | None | bool = False,
) -> tuple[list[str], str]:
    """返 (卡面行, 严重度)· 严重度 ∈ {'normal','urgent'}.

    🔴 **不做「N 条已合并」式摘要**:重复的 key 照样把「报了几次 + 最后一条正文」列出来。
    合并的是**载体**(一天一张卡),不是**信息**(v7.1 铁律 3 / 红线 9)。
    """
    lines: list[str] = []
    urgent = False

    # ⭐ DEC-204 · 人为停机登记(2026-08-30 用户拍板)· **排在告警段之前**
    # 理由:它是「本轮告警该怎么读」的前提 —— 有暂停在生效时,夜链状态段里的缺席
    # 是被解释过的沉默,不是「一切正常」。放在告警之后读的人已经先形成了判断。
    # 🔴 暂停本身照常显形(红线 9 禁的是系统层静默;人这一侧的安排必须看得见)。
    if pauses:
        lines.append(f"【人为暂停】{len(pauses)} 条生效中 —— watchdog 期间不报它们")
        for p_ in pauses:
            _t = str(p_.get("task_name") or "?")
            _u = p_.get("paused_until")
            _until = "(到期时刻缺)"
            if _u is not None and hasattr(_u, "strftime"):
                _until = _u.strftime("%m-%d %H:%M")
            lines.append(
                f"　· {'全部任务' if _t == '*' else _t} → 到 {_until} · "
                f"{p_.get('reason')}(登记人 {p_.get('declared_by')})"
            )

    lines.extend(_gate_waiver_lines(waivers))  # DEC-204/#299 · 闸 fail-open 率
    lines.extend(_silent_swallow_lines(silent))  # PLAN 9.9 · 仪表自己静默失败
    lines.extend(_column_consumer_lines(col_consumers))  # B2-5 · 列级消费方(建了没读方 = 记得跑)
    if _ov := _override_count_line():
        lines.append(_ov)
    try:
        from src.fetch.auto_refill import digest_line as _refill_line

        if _rf := _refill_line(now_cn().date()):
            lines.append(f"· {_rf}")
    except Exception as _rf_err:  # noqa: BLE001 · 只印的读数
        logger.warning(f"ops_digest · 自动补数读数失败 · {_rf_err}")
    if mirror_drift is not None:  # pending_work#358 · 触发器镜像 ↔ 台账
        from src.fetch.trigger_mirror_reconcile import reconcile_lines

        lines.extend(reconcile_lines(mirror_drift))
    if skill_drift is not None:  # 2026-09-03 · 沙箱技能三方漂移
        from src.scheduler.sandbox_skill_drift import drift_lines

        lines.extend(drift_lines(skill_drift))
    if final_price_drift is not False:  # A6 · 终稿四价落库核
        lines.extend(
            _final_price_drift_lines(
                final_price_drift if isinstance(final_price_drift, dict) else None
            )
        )

    from src.fetch.ops_digest_html import fmt_time, group_alerts

    _g = group_alerts(alerts)
    _fams = sorted(_g["business"].values(), key=lambda b: -b["n"])
    _n_cards = sum(b["n"] for b in _fams)
    _n_self = sum(int(a.get("n") or 0) for a in _g["self"])
    lines.append(
        f"【告警】近 {WINDOW_HOURS}h 共 {sum(a['n'] for a in alerts)} 条 · {len(alerts)} 类"
        f"(运维族 {len(_g['ops'])} 类全文 · 业务卡 {_n_cards} 张只记投递账 · 日报自身 {_n_self} 张)"
    )
    if not _g["ops"]:
        lines.append("　(运维族:无)")
    for a in _g["ops"]:
        tag = "🔁" if a["n"] >= REPEAT_NOISE_N else "·"
        head = f"{tag} {a['alert_key']} ×{a['n']}"
        if a["n_undelivered"]:
            head += f" ⚠️ 其中 {a['n_undelivered']} 条未送达"
            urgent = True
        # 🔴 收敛进本卡的那部分**要报数,但不拉 urgent** —— 它正是「按决议 7 合并到日报」的
        #   那批,而这张卡就是它们的落点。报数是为了让「今天这件事其实报了几次」可数(0132
        #   建这一态的全部理由);拉红则会把一次成功的载体收敛天天说成故障。
        if a.get("n_digest_only"):
            head += f"(其中 {a['n_digest_only']} 条按决议 7 收敛进本卡 · 非失败)"
        lines.append(head)
        lines.append(f"　　{str(a.get('last_title') or '')[:90]}")
        body = str(a.get("last_body") or "").strip()
        if body:
            # 正文只取前两行 —— 够回答「报的是哪个东西」,这正是 0131 之前答不出来的;全文在 HTML 附件
            for ln in body.splitlines()[:2]:
                lines.append(f"　　│ {ln[:110]}")
        else:
            lines.append("　　│ (无正文 · 该告警在 0131 之前推送,或调用方未传 info_lines)")
    if _fams:
        lines.append(
            f"　业务卡投递账 · {_n_cards} 张 / {len(_fams)} 族"
            "(每张当天已独立送达 · 这里只答「送到没有」· 逐张清单在 HTML 附件)"
        )
    for b in _fams:
        head = f"· {b['label']}(`{b['fam']}`)×{b['n']} · sent {b['sent']}"
        if b["digest_only"]:
            head += f" · 收敛 {b['digest_only']}"
        if b.get("routed"):
            # DEC-287 G-1 三档路由:面板 / 文件档不推飞书,台账照落 —— 不是未送达
            head += f" · 面板/文件档 {b['routed']}"
        if b["queued"]:
            head += f" · 排队 {b['queued']}"
        if b["undelivered"]:
            head += f" ⚠️ 其中 {b['undelivered']} 张未送达"
            urgent = True
        head += f" · {fmt_time(b['first'])}~{fmt_time(b['last'])}"
        lines.append(head)
        lines.append(f"　　{str(b['last_title'] or '')[:90]}")
    if _g["self"]:
        _bad_self = sum(int(a.get("n_undelivered") or 0) for a in _g["self"])
        if _bad_self:
            urgent = True
        lines.append(
            f"· 上一份日报 {_n_self} 张 · " + (f"⚠️ 未送达 {_bad_self}" if _bad_self else "全部送出")
        )

    n_crit = sum(e["n"] for e in errors if e["level"] == "CRITICAL")
    lines.append(f"──────────\n【errors.db】近 {WINDOW_HOURS}h · {err_total} 条(CRITICAL {n_crit})")
    if n_crit:
        urgent = True
    if not errors:
        lines.append("　(无)")
    for e in errors[:10]:
        lines.append(
            f"{'🔴' if e['level'] == 'CRITICAL' else '·'} [{e['logger']}] {e['msg']} ×{e['n']}"
        )
    if len(errors) > 10:
        lines.append(
            f"　…另有 {len(errors) - 10} 类(全量见 data/errors.db · 本卡不截断信息只截显示)"
        )

    lines.append("──────────\n【未送达队列】")
    log_only = undelivered_log if isinstance(undelivered_log, list) else None
    if not undelivered and not log_only and undelivered_log is not None:
        lines.append("　✅ 无未送达(推了就是到了)")
    for u in undelivered:
        # 🔴 **缺字段 ⇒ 当作全部未核**(fail-safe)。首版默认成 0(= 已核)是错的:
        # 那会让一个读不到 `reviewed_at` 列的旧库/旧调用方**静默把告警降级**。
        # 观测层的默认值必须朝「多报」偏,不朝「少报」偏。
        raw = u.get("n_unreviewed")
        unrev = int(u["n"]) if raw is None else int(raw)
        if unrev:
            # 未核实 = 真欠账,拉 urgent
            lines.append(
                f"⚠️ {u['status']} ×{u['n']}(**未核 {unrev}**)· 最近 {u['last_at']} · {u['last_error']}"
            )
            for _r in (u.get("unreviewed_rows") or [])[:5]:
                lines.append(f"　　· 未核 #{_r['id']} · {_r['at']} · {str(_r['title'])[:50]}")
            from src.fetch.p0_now import UNDELIVERED_REVIEW_HOWTO

            lines.append(f"　　怎么销:{UNDELIVERED_REVIEW_HOWTO}")
            urgent = True
        else:
            # 🔴 已逐条核实过内容未丢 ⇒ 仍然列出(行还在、失败事实还在),但**不再拉 urgent**。
            # 天天为一件已经查清的事报红,正是「训练出忽略告警的习惯」那条病。
            lines.append(f"· {u['status']} ×{u['n']} · **已全部核实** · 最近 {u['last_at']}")
            if u.get("review_note"):
                lines.append(f"　　核实结论:{u['review_note'][:150]}")
    # W7b B8:重试到上限写进 `logs/undelivered/undelivered.log` 而队列里没有的那几张(同一张卡两处只列一次)
    if undelivered_log is None:
        lines.append(
            "⚠️ 未送达日志(logs/undelivered/undelivered.log)读取失败 —— 队列外有没有没送到的卡判不了"
        )
        urgent = True
    elif log_only:
        lines.append(f"⚠️ 未送达日志里另有 {len(log_only)} 张(重试到上限 · 队列里没有同一张):")
        lines.extend(_log_row_line(r) for r in log_only)
        urgent = True

    consts = constants or []
    if consts:
        bad = [c for c in consts if c["status"] in BAD_CONST_STATUSES]
        no_probe = sum(1 for c in consts if c["status"] == "no_probe")
        # 🔴 `track1_only` 与 `no_probe` 必须分开报(2026-08-16):
        #   前者 = 轨1 已有观测、只差轨2 互核(**该去埋探针**);
        #   后者 = 两轨都没有(**该去写 distribution_sql**)。
        #   混成一个数,下一轮就不知道该干哪件事 —— 而这套机制上一次正是因为
        #   「27 条全是 no_probe」被读成「一条都没测过」,真相是 20 条测了但状态机不认。
        track1 = sum(1 for c in consts if c["status"] == "track1_only")
        lines.append(
            f"──────────\n【常量双轨遥测】{len(consts)} 条在册 · "
            f"失效 {len(bad)} · 轨1已观测待互核 {track1} · 两轨皆无 {no_probe}"
        )
        for c in bad:
            # DEC-259 · 判据首次出现处印「现值 · 上次修改日」—— 修前后读数要并排念,先知道它改没改过
            lines.append(
                f"🔴 {c['const_key']}={c['current_value']} · 上次修改 {c.get('last_changed_on') or '未改过'} · {c['status']}"
            )
            lines.append(f"　　{str(c.get('status_detail') or '')[:110]}")
            if c.get("cross_check"):
                lines.append(f"　　互核:{str(c['cross_check'])[:110]}")
            urgent = True
        if not bad:
            lines.append(
                "　✅ 无失效项 · ⚠️ 「尚无探针」不等于健康,只等于**没测**(轨2 未接入该路径)"
            )
        # 判据五件 ⑤ · 变更日志(DEC-259):近 30 天改过参的判据逐条印;改了没写触发读数 = 🔴(改参不留痕当天看见)
        recent = [
            c
            for c in consts
            if _changed_within_days(c.get("last_changed_on"), CONST_CHANGE_LOG_DAYS)
        ]
        if recent:
            lines.append(f"【判据变更日志 · 近 {CONST_CHANGE_LOG_DAYS} 天 {len(recent)} 条】")
            for c in recent:
                trig = str(c.get("change_trigger") or "").strip()
                head = f"{c['const_key']} · {c.get('prev_value')} → {c['current_value']} · {c['last_changed_on']}"
                if trig:
                    # 触发读数是引文,里面的红点不是本段的状态(10-30 因「🔴追高」三个字被算成需处置)
                    quoted = "".join(ch for ch in trig if ch not in "🔴❌⛔⚠️🟠🕓")
                    lines.append(f"📝 {head} · 触发:{quoted[:90]}")
                else:
                    lines.append(
                        f"🔴 {head} · 改参无变更日志 ⇒ `scripts/register_constant_change.py --key {c['const_key']} --trigger …`"
                    )
                    urgent = True

    # 🔴 三层质量标签 · 铁律① 冲突清单(阶段 1 项1)· **列出不修**(铁律 41.6 待用户裁)
    if tier_conflicts:
        lines.append(
            f"──────────\n【L3 单独作闸/排序】{len(tier_conflicts)} 项 · "
            "机器③ 铁律①「L3 不得单独作为闸门或排序的唯一依据」与现行钦定冲突,待拍板"
        )
        for c in tier_conflicts:
            lines.append(f"　{c['field_key']} [{c['gate_role']}] {c['question']}")

    # 🔴 Layer 1 stub 备份缺口(ISSUE-0816P)· 缺失 = 恢复路径断,比不一致严重
    if stub_drift and stub_drift.get("available"):
        miss = stub_drift.get("missing") or []
        mism = stub_drift.get("mismatch") or []
        if miss or mism:
            lines.append(
                f"──────────\n【Layer1 stub 镜像】缺 {len(miss)} · 不一致 {len(mism)} · "
                "C: 是 daemon 每次 fire 真读的那份,缺的那些在 git 里没有第二份拷贝"
            )
            if miss:
                lines.append(f"　缺失(丢了无处还原):{'、'.join(miss)}")
                urgent = True
            if mism:
                lines.append(f"　不一致(需逐个 diff 定方向后再同步):{'、'.join(mism)}")

    # 候选池构成(用户拍板② · **只观测不动手** —— 不出建议、不触发驱逐、不进任何闸)
    if pool:
        b = pool.get("boxes") or {}
        lines.append(
            # 🔴 2026-08-18(#206 用户拍板③):`cap` 已**不是闸**,只是观测刻度。
            #    写「旧刻度」而不是 `120/120`,是不让人以为「到 120 就会有人来清」——
            #    那条路径已整条拆掉,GC 只清真死票(退市/长停)。
            f"──────────\n【候选池构成】{pool['total']} 只(旧刻度 {pool['cap']} · **已非闸**)· "
            f"受保护 {pool['protected']} · 凑数 {pool['filler']}"
        )
        lines.append("　四箱:" + (" ".join(f"{k}={v}" for k, v in sorted(b.items())) or "(空)"))
        # 🔴 清理器真跑面(2026-08-30)· 「有清理器」与「池在被清理」是两件事,分开报。
        #    `removed_dead=0` 是**预期值**(#206 后只清退市/长停)⇒ 不设阈值告警。
        if "gc_dead_total" in pool:
            lines.append(
                f"　周日 GC(只清真死票 · TTL/容量已随 #206 废):累计清 "
                f"{pool['gc_dead_total']} 只 · 最近一次 {pool['gc_dead_last_at'] or '从未'}"
                f" · 池上次任何出池 {pool['gc_any_removed_last_at'] or '从未'}"
                "(0 是预期 —— 反过来才要看:开始清了多半是行情采集断了)"
            )
    # MCP 工具真调健康(`pending_work#217`)· 三态分开印
    if mcp_probe and mcp_probe.get("ok") is not None:
        nb = int(mcp_probe.get("broken") or 0)
        newly = int(mcp_probe.get("newly_broken") or 0)
        # 🔴 **三个数分开印,不合成「N/M 正常」** —— 合成就等于把 skip 洗成 ok(#217 陷阱②)。
        lines.append(
            f"──────────\n【MCP 真调健康】ok {mcp_probe.get('ok')} · "
            f"broken {nb}(**其中新坏 {newly}**)· skipped {mcp_probe.get('skipped')}"
            f"(写工具按性质排除 + 缺探针参数 + 已登记 stub · **不是通过**)"
            + (
                f" · 另有 {mcp_probe['stale_rows']} 行 / {mcp_probe.get('stale_servers')} 个 server "
                f"超 {MCP_PROBE_STALE_DAYS} 天没被探(已退役旧 server 冻结行 · 不计入)"
                if mcp_probe.get("stale_rows")
                else ""
            )
        )
        for b in mcp_probe.get("broken_list") or []:
            if not b.get("last_ok_at"):
                tag, mark = "**从没成功过**", "🔴"
            elif b.get("newly_broken"):
                tag, mark = f"**新坏 · 上次好 {str(b['last_ok_at'])[:10]}**", "🔴"
            else:
                tag, mark = f"长期坏 · 上次好 {str(b['last_ok_at'])[:10]}", "🟠"
            lines.append(f"　{mark} {b['server']}.{b['tool']} · {tag} · {b.get('err') or ''}")
        # 🔴 **只有新坏才拉红**:长期坏的归宿是台账不是今晚的告警;
        #    天天红 = 两周后这一格等于不存在(#217 陷阱②的孪生形态)。
        if newly:
            urgent = True

    # 孤儿承诺(铁律 45.5 机器面)· 与台账判据体检同族,放一起读
    if orphans:
        n = int(orphans.get("orphan_n", 0))
        alive = orphans.get("detector_alive")
        # 🔴 探测器死了比孤儿多更严重:孤儿数是**欠账**(慢),探测器失灵是**仪器坏**(会让欠账
        #   无限期隐形)。所以拉红的是 alive=False,不是 n 变大 —— 按数量拉红只会训练人忽略它。
        if alive is False:
            lines.append(
                "──────────\n【孤儿承诺】🔴 **探测器自检未通过 ⇒ 本行的数字不可信**"
                "(查 `_COMMIT_PAT` / `_DISPOSED_PAT` / `SCAN_GLOBS`)"
            )
            urgent = True
        else:
            top_files = list((orphans.get("by_file") or {}).items())[:3]
            tail = (
                "　" + " · ".join(f"{f.split('/')[-1]} {c}" for f, c in top_files)
                if top_files
                else ""
            )
            lines.append(
                f"──────────\n【孤儿承诺】{n} 条 / 扫 {orphans.get('scanned_files', 0)} 份 "
                f"· 探测器自检 ✅{('　' + tail) if tail else ''}"
            )

    # 🔴 DEC-208 ① · 主线票的几何有没有到桌上(**两层判据,单看一层会变恒绿**)
    if mlgap and not mlgap.get("skipped") and not mlgap.get("error"):
        _nz = int(mlgap.get("null_entry_n") or 0)
        _qz = int(mlgap.get("quotes_n") or 0)
        _mn = int(mlgap.get("mainline_in_f0") or 0)
        if _nz > 0:
            # 第一层破 = fail-safe 破了:主线票带着研究背书上桌,却一个数都没有 ⇒ 庭裁不了它
            urgent = True
            _nm = "、".join(mlgap.get("names") or [])
            lines.append(
                f"──────────\n🔴🔴 **【主线几何】{_nz}/{_mn} 只主线票 `entry_ref` 为空** —— "
                f"它们会以**没有任何数字的空行**上庭桌(DEC-208 ① 解耦本应让这个数恒 0)"
                f"{('　' + _nm) if _nm else ''}"
            )
        elif _qz > 0:
            # 第二层:票在桌上、几何齐全,只是深页缺 ⇒ 可用但降级,**不拉红**(拉红会训练人忽略)
            lines.append(
                f"──────────\n【主线几何】✅ {_mn} 只全有几何 · "
                f"其中 **{_qz} 只无七段深页**(`px_basis=quotes` · 卡面标 `📄缺`)"
                f" —— 研判场当晚新产的票,`evidence_pack_refresh` 重建没赶上或没跑成(DEC-208 ②)"
            )
        else:
            lines.append(f"──────────\n【主线几何】✅ {_mn} 只全有几何 · 深页齐全")
        # 🔴 PLAN 1.17:点火席那一半 —— 主线口径全绿时缺包可能全在这里(08-31:156/277 缺包,
        #    主体是点火席 157 行)。**只报主线 = 守卫绿着而病在别处。**
        _ft = int(mlgap.get("f0_total") or 0)
        _fq = int(mlgap.get("f0_quotes_n") or 0)
        _fn = int(mlgap.get("f0_null_entry_n") or 0)
        if _ft and (_fq or _fn):
            lines.append(
                f"　· **F0 全表(含点火席){_ft} 行**:`entry_ref` 空 **{_fn}** · "
                f"无七段深页 **{_fq}**(占 {(_fq / _ft):.0%})—— 缺包不只在主线那一侧;"
                f"`📄缺` **不构成落选理由**,但它多到这个量级时,庭的深页面实际上是关着的"
            )
        # 🔴 PLAN 3.6 · 点火席**可裁性**(与上面的「有没有现价」是两件事:
        #    有现价而无目标价照样裁不了 —— 那正是点火席行 RR 空占比 100% 的形态)。
        _ign = int(mlgap.get("ignition_seat_n") or 0)
        if _ign:
            _rate = float(mlgap.get("ignition_rr_null_rate") or 0.0)
            _board = int(mlgap.get("ignition_board_n") or 0)
            _ok = "✅" if _rate < _IGNITION_RR_NULL_MAX_RATE else "🔴"
            lines.append(
                f"　· {_ok} **点火席 {_ign} 行**:RR 空 **{_rate:.0%}**"
                f"(关账线 <{_IGNITION_RR_NULL_MAX_RATE:.0%} · 上线前 100%)· "
                f"其中吃一板机械目标 **{_board}** 行 —— "
                f"两个数一起看:空占比低而 `ignition_board` 为 0 = 今晚点火席本来就少,"
                f"不是这条腿在干活(DEC-212 §1.4 / PLAN 3.6)"
            )

    # 🔴 DEC-245 W4(2026-09-26)· tushare 日更备源核对:四项每日印数(验收尺能为假 · 备源没到与 0 分开)
    if tushare_backup is not None:
        try:
            from src.fetch.tushare_backup import render_lines as _tb_render

            _tb_lines, _tb_sev = _tb_render(tushare_backup, today=datetime.now().date())
            lines.extend(_tb_lines)
            if _tb_sev == "bad":
                urgent = True
        except Exception as e:  # noqa: BLE001 · 渲染失败印一行,不毁整卡
            lines.append(
                f"──────────\n【W4 备源核对】⚠️ 本段没渲染成({type(e).__name__})· 不是「全一致」"
            )

    # 🔴 DEC-246 W3(2026-09-26)· 八项 tushare 新维度:每表每日行数 = 期望 + 四组核对读数(0 行印出来 · 首版 advisory 只印)
    if w3_dimensions is not False:
        try:
            from src.fetch.tushare_dimensions import render_lines as _w3_render

            _w3_lines, _w3_sev = _w3_render(
                w3_dimensions if isinstance(w3_dimensions, dict) else None
            )
            lines.extend(_w3_lines)
            if _w3_sev == "bad":
                urgent = True
        except Exception as e:  # noqa: BLE001
            lines.append(
                f"──────────\n【W3 校准】⚠️ 本段没渲染成({type(e).__name__})· 不是「全达标」"
            )

    # 🔴 `#305` · 持仓无保护腿 —— **不依赖夜链的那条喊话**(2026-08-30)
    if unguarded and unguarded.get("unreachable"):
        # 🔴 「没查成」必须与「查了没有」长得不一样 —— 本格自称是夜链停摆时的唯一出口,
        #    静默缺席会被读成「全都有保护」。同 `read_quota_pools` 的 unreachable 范式。
        urgent = True
        lines.append(
            "🔴🔴 **持仓保护面:本轮没查成**(不是「没有裸奔仓」)—— "
            f"{unguarded.get('err') or '未知原因'} ⇒ 请手工调 "
            "`query_pending_rulings` 核一次持仓保护面,别把本行的缺席当作全绿。"
        )
    elif unguarded and unguarded.get("n"):
        urgent = True
        lines.append(
            f"🔴🔴 **持仓保护面 {unguarded['n']} 项待裁**(`guard_breached_no_leg` / "
            "卖出侧 `superseded_pending_court` / `dead_leg_live_plan`)—— 这几类的唯一处置口是"
            "**持仓法庭**;夜链停着时本行是它们**唯一**的出口。"
        )
        for r in unguarded["rows"]:
            _k = str(r.get("check_key") or r.get("pending_kind"))
            _c = r.get("code") or r.get("plan_id") or "—"
            _n = r.get("name") or ""
            _d = str(r.get("details") or "")[:110]
            lines.append(f"　· [{_k}] {_c} {_n} · {_d}")
        if _more := int(unguarded.get("truncated") or 0):
            # ⚠️ 截断必须自报 —— 上面那个 n 是**真总数**,列出来的只有前 8 条。
            lines.append(f"　· …… 另有 {_more} 项未列出(全量走 `query_pending_rulings`)")
        lines.append(
            "　⇒ 处置三选一(**禁「什么都不裁」** —— 无保护必须是一个**被裁决过的**状态,"
            "不是一个没人注意的状态):① 重挂新保护位(挂**卖出侧**下行腿 · advisory 也算)"
            "② 减仓 ③ 显式认定不需保护并写明理由。"
            "　②③ 走 `upsert_holding_thesis(guard_waived_reason=…)` 落显式豁免即自动消行"
            "(0199);豁免只对**本次**击穿有效,日后再击穿要重裁。"
        )

    # 承诺总账五类分布(migration 0181)· 紧跟孤儿承诺 —— 两者都是「欠账面」
    if ledger and ledger.get("counts"):
        counts: dict[str, int] = ledger["counts"]
        n_defect = int(counts.get("defect", 0))
        unclassified = int(counts.get("(未定类)", 0))
        others = " · ".join(
            f"{k} {counts[k]}"
            for k in ("calendar", "research", "conclusion", "project")
            if counts.get(k)
        )
        # 🔴 拉红的是 defect 有没有、以及有没有「藏在未定类里的」——**不按总数拉红**:
        #    总数天天有(日历与研究议程本来就该长期存在),按总数报红两周后这一格等于不存在。
        head = "✅ 缺陷清零" if n_defect == 0 else f"🔴 **缺陷 {n_defect} 条未清**"
        tail = f"　其余 {others}" if others else ""
        warn = (
            f"\n　⚠️ **{unclassified} 条 confirmed 未定类** —— 它们不在任何默认视图里,"
            "查 `ck_pw_confirmed_needs_category` 是不是被绕过了"
            if unclassified
            else ""
        )
        lines.append(f"──────────\n【承诺总账】{head}{tail}{warn}")
        if unclassified:
            urgent = True
        # 🔴 到期面(2026-08-30)· 不依赖夜链 —— date 型条目每条到期都直接打到买卖面
        #    (DST 漂 1h ⇒ 竞价扳机错时 / 财报窗 / 质押表喂红旗)。
        #    ⚠️ 拉红:到期了没人办正是这张表存在的全部理由,不到期则一个字都不占。
        due_rows = ledger.get("due") or []
        if due_rows:
            # 🔴 总数走 `due_total`(不带 LIMIT 的 count),不是 `len(due_rows)` ——
            #    明细取数带 limit=20,数明细行会让这个数**永远停在 20**,
            #    而本行自称答的正是「今天总共有几条到期没人办」= 清单完整性。
            _due_total = int(ledger.get("due_total") or len(due_rows))
            lines.append(
                f"　🔴 **{_due_total} 条已到期**(date 型 · 处置出口 = **周日周会到期清算**;"
                f"施工型只列不清、转 Claude Code。⚠️ 裁决庭**不读本表**,要庭办的事走 `pending_rulings` 或两槽议案)"
            )
            for d in due_rows[:5]:
                lines.append(
                    f"　　· `#{d['id']}` 到期 {d['due_date']} · {d.get('owner') or '未指派'}"
                    f" · {d['item']}"
                )
            if _due_total > 5:
                lines.append(
                    f"　　· …… 另有 {_due_total - 5} 条未列出(全量走 `query_pending_work`)"
                )
            urgent = True

    # 🔴 DEC-301 M2 · 等你拍板的台账项(交出去的另一半必须有出口 · 不标红 · 每天列到你回应为止)
    _yo = (ledger or {}).get("user_open") or []
    if _yo:
        lines.append(
            f"　🟡 **待你拍板 {len(_yo)} 条**(台账 owner = 用户 · 周会(略)段同列 · 回一句就结)"
        )
        for y in _yo[:5]:
            lines.append(f"　　· `#{y.get('id')}` · {y.get('item')}")
        if len(_yo) > 5:
            lines.append(f"　　· …… 另有 {len(_yo) - 5} 条(全量走 `query_pending_work`)")

    # 🔴 DEC-301 M3 · 判据到复审(修正触发的机器面 · 不标红)
    from src.fetch.recheck_eval import render_lines as _recheck_lines

    lines.extend(_recheck_lines((ledger or {}).get("rechecks")))

    # 🔴 #991 ⓑ · 停手线今日触发来源(按持仓来源拆 · 全市场等权 · 快闸 · 只记不闸 · 不标红)
    from src.fetch.day_stop_attribution import render_line as _ds_line

    _ds = _ds_line((ledger or {}).get("day_stop"))
    if _ds:
        lines.append(f"　{_ds}")

    # iFinD 配额六池(2026-08-29 夜 A3 改读服务器真值)· 紧跟承诺总账 —— 都是「还剩多少余量」面
    if quota:
        from src.fetch.quote_quota_guard import POOL_HOT_RATIO, POOL_LABELS

        pools = quota.get("pools") or {}
        if not pools:
            # 🔴 读不到就说读不到 —— 不退回本地估算冒充真值(那正是 89.66% 被显示成
            #    17.7% 的机制)。**一个读不到的数要看起来像读不到。**
            lines.append(
                "──────────\n【iFinD 配额】⚠️ 服务器六池读不到"
                f"({quota.get('err', 'get_data_volume 无返回')})· 本段无本地兜底(刻意)"
            )
            urgent = True
        else:
            hot_pools = [k for k, v in pools.items() if v["pct"] >= POOL_HOT_RATIO * 100]
            mark = "🔴" if hot_pools else "✅"
            # 六池全列 —— 🔴 **不按「用量>0」过滤**:`noticeDownLoadStat` 只有 100/日(2026-10-04 订正 · 日窗口)、
            #    `SpecialDataStat` 只有 2 万/周,它们从 0 跳到危险只需要一个新 job,
            #    而「今天是 0 所以不显示」会让那一跳第一次出现时**没有对照**。
            segs = [
                f"{POOL_LABELS.get(k, k)} {v['pct']:.1f}%({v['usage']:,}/{v['limit']:,})"
                for k, v in pools.items()
            ]
            # `#693`(2026-09-17):剩余额度按每日实盘预留折成「还能撑几个交易日」,对照本周剩余交易日 ——
            #    切换后盘中报价 / 扳机只走 iFinD,池空即失明到下周一,所以撑不到周五要当天就看见
            reserve_line = ""
            short_pools: list[str] = []
            reserve_days = quota.get("reserve_days")
            if isinstance(reserve_days, int):
                from src.fetch.quote_quota_guard import LIVE_RESERVE_PER_TRADING_DAY

                rsegs = []
                for k, per_day in LIVE_RESERVE_PER_TRADING_DAY.items():
                    v = pools.get(k)
                    if not v or not per_day:
                        continue
                    left = max(int(v["limit"]) - int(v["usage"]), 0)
                    can = left // per_day
                    flag = ""
                    if can < reserve_days:
                        flag = "⚠️"
                        short_pools.append(POOL_LABELS.get(k, k))
                    rsegs.append(
                        f"{flag}{POOL_LABELS.get(k, k)}余 {left:,} ≈ 可撑 {can} 日"
                        f"(每日实盘预留 {per_day:,})"
                    )
                if rsegs:
                    reserve_line = f"\n　本周剩余 {reserve_days} 个交易日 · " + "　".join(rsegs)
                if short_pools:
                    reserve_line += (
                        f"\n　⚠️ {'/'.join(short_pools)}按日常用量撑不到本周最后一个交易日 · "
                        "盘中报价 / 扳机只走 iFinD、池空即失明 ⇒ 当晚停回补,再议换源 / 升账户"
                    )
            if short_pools:
                mark = "🔴"
            lines.append(
                f"──────────\n【iFinD 配额】{mark} "
                + "　".join(segs)
                + reserve_line
                + (
                    "\n　⚠️ 对策 = **换源 / 提高账户等级**,不是收紧取数(2026-08-29 拍板)"
                    if hot_pools
                    else ""
                )
            )
            # 2026-09-18 · 分池真值之后紧跟「是谁烧的」(逐调用台账 · 轻量版)
            lines.extend(read_ifind_usage_lines())
            if hot_pools or short_pools:
                urgent = True

    # 表体积观察(`#88` 改载体 · 2026-09-17)· 同属「还剩多少余量」面,紧跟配额段
    if table_sizes is not False:
        ts_lines, ts_urgent = _table_size_lines(table_sizes)  # type: ignore[arg-type]
        lines.extend(ts_lines)
        urgent = urgent or ts_urgent

    # 切簇词族首次并入的原词(2026-10-04 · 只报不改 · 不 urgent)
    if family_words is not False:
        lines.extend(_family_new_words_lines(family_words))  # type: ignore[arg-type]

    # 主线龙头去重(2026-10-14 · DEC-287 M-1 摘要的读方 · 只报 · 不 urgent)
    if leader_dedupe is not False:
        lines.extend(_leader_dedupe_lines(leader_dedupe))  # type: ignore[arg-type]

    # W2-1(2026-10-14)· 三套分类对照表 17:20 / 板块吸筹页 20:06 两个新 job 各一行读数(只报 · 不 urgent)
    if sector_taxonomy is not False:
        lines.extend(_sector_taxonomy_lines(sector_taxonomy))  # type: ignore[arg-type]
    if sector_accumulation is not False:
        lines.extend(_sector_accumulation_lines(sector_accumulation))  # type: ignore[arg-type]
    # 读数用没用账(W8 第 9 组 · 只报 · 不 urgent · 死件候选只提议 · 铁律 53)
    if usage_ledger is not False:
        lines.extend(_reading_usage_lines(usage_ledger))  # type: ignore[arg-type]

    # 除权平移 + 派息对账(2026-10-04 · 只报 · 不 urgent)
    if exright is not False:
        lines.extend(_exright_lines(exright))  # type: ignore[arg-type]
    lines.extend(_large_order_parity_lines(large_order_parity))

    # 本机运维观察(`#606` / `#624` 改载体 · 2026-09-18)· 读不到如实印读不到
    if host_ops is not False:
        from src.fetch.host_ops_watch import host_ops_lines

        _h = host_ops if isinstance(host_ops, dict) else {}
        ho_lines, ho_urgent = host_ops_lines(
            _h.get("win"), _h.get("claude"), _h.get("disks", False), _h.get("pg_acl", False)
        )
        lines.extend(ho_lines)
        urgent = urgent or ho_urgent

    # F3 假绿机器面(W2-1 · 2026-10-14)· 自检「上次真响」:疑似死透 / 写方无人调用 / 恒红无人处置(只报 · 不 urgent ——
    #   一个天天把日报拉 urgent 的检查器正是它自己要抓的「恒红」;处置人 = Claude 周读 + 开发会话)
    if liveness is not False:
        from src.fetch.selfcheck_liveness import liveness_lines

        lines.extend(liveness_lines(liveness))  # type: ignore[arg-type]

    # 台账判据体检(问题二治本)· **只报疑似,不自动改标题** ——
    # 自动改前缀会制造更坏的错:判据写窄 ⇒ 系统自己把没修的标成已修,此后再没人看它。
    if issues and issues.get("open") is not None:
        sus = issues.get("suspected_fixed") or []
        # 🔴 「判不出」拆三格(2026-08-17)· 合成一个数会让「没人写」伪装成「测不了」:
        #   没写判据 = 便宜且可做 / manual = 真判断题不可做 / 判据坏了 = 得去修那条判据。
        lines.append(
            f"──────────\n【台账判据体检】未结 {issues['open']} · "
            f"带判据 {issues.get('with_verify', 0)} · "
            f"**没写判据 {issues.get('no_criterion', 0)}**(可补)· "
            f"manual {issues.get('manual', 0)}(不可做)· "
            f"判据坏了 {issues.get('broken_criterion', 0)}"
        )
        if sus:
            lines.append(f"　🟢 **{len(sus)} 条判据已满足 ⇒ 疑似已修**(请核后回写标题前缀):")
            for x in sus:
                lines.append(f"　　{x['key']} · {str(x.get('note') or '')[:60]}")
        # 🔴 已结条目判据转假 = 疑似回归 —— 首版只扫未结,**一条已修的 ISSUE 回归了机制永远不会发现**
        #   (标题划着线,谁也不会再去看它)。2026-08-17 补做时当场抓到 `ISSUE-42`。
        regs = issues.get("regressions") or []
        if regs:
            lines.append(
                f"　🔴 **{len(regs)} 条已结 ISSUE 的判据现在为假 ⇒ 疑似回归**"
                "(或判据写错 —— 两种都要看):"
            )
            for r in regs[:5]:
                lines.append(f"　　{r['key']} · {str(r.get('note') or '')[:70]}")
                # 台账 #1123:判假当时的命中行(`count(*)=0` 形判据 · 事后台账没有状态历史,不印就查不清是哪一行)
                for h in (r.get("hits") or [])[:3]:
                    lines.append(f"　　　命中:{str(h)[:160]}")
            urgent = True
        # 台账 M101(2026-12-03):测试库版本 ≠ 迁移头 ⇒ `pytest:` 判据判「不可判」(不再报成疑似回归)· 点名补迁命令
        lines.extend(test_db_stale_lines(issues))
        if issues.get("broken_criterion"):
            lines.append(
                f"　🔴 {issues['broken_criterion']} 条判据跑不出布尔(SQL 报错/超时)—— "
                "**坏判据比没判据更坏**:它让那条 ISSUE 永远停在「判不出」而不会被人补"
            )
            urgent = True
        cov = issues.get("with_verify", 0)
        if issues["open"] and cov / issues["open"] < 0.3:
            lines.append(
                f"　⚠️ 判据覆盖率仅 {cov}/{issues['open']} —— "
                "没判据的那些仍然只能靠人肉审计(写新 ISSUE 时顺手补 verify 行)"
            )

    # executable → advisory 降级(ISSUE-42)· **裁决庭说「到价照做」而机器只推「看一眼」**
    if downgrades:
        lines.append(
            f"──────────\n【执行包降级】近 {WINDOW_HOURS}h {len(downgrades)} 条腿"
            "由 executable 降为 advisory(缺执行包字段)"
        )
        for d in downgrades[:6]:
            lines.append(
                f"　{d.get('code')} {d.get('arm_side')} · 缺 {d.get('missing')} "
                f"· armed_by={d.get('armed_by')}"
            )
        lines.append("　⚠️ 照做卡 vs 信息卡在盯盘那一刻是两种行为 —— 缺字段的该由生产方补齐")

    # chain.md 归档链(R2)· 上游一直在产,下游断了 44 天而所有自检全绿
    if chain and chain.get("status") == "ok":
        nf, ns = len(chain["failed"]), len(chain["stale"])
        if nf or ns:
            lines.append(f"──────────\n【链图归档】待归档草稿 {nf} 份没过结构校验 · STALE {ns} 条")
            for f in chain["failed"][:6]:
                lines.append(f"　❌ {f['file']} · {'; '.join(f['issues'])[:100]}")
            for st in chain["stale"]:
                lines.append(
                    f"　🔴 STALE {st['key']}:KB 停在 {st['archiving_mtime']},"
                    f"而 {st['newer_mtime']} 的新稿({st['newer_rejected']})没过校验"
                    f" —— **读到旧的不会报错**"
                )
                urgent = True
        # A6(2026-09-17):KB 有链图而 INDEX §1 对照表无行 ⇒「按 direction_key 找不到链图」会被读成「缺研究」
        if chain.get("index_drift"):
            lines.append(
                f"──────────\n【链图归档】KB 索引 §1 缺行 {len(chain['index_drift'])} 条(同名 / 异名需人工判):"
                + "、".join(chain["index_drift"][:8])
            )

    # 交接边日跑核(R13 · PLAN 阶段0)· 五问抓断边,契约九列抓**变形边**
    if handoff and handoff.get("total"):
        nb = len(handoff.get("broken") or [])
        lines.append(
            f"──────────\n【交接边台账】在册 {handoff['total']} · ok {handoff.get('ok', 0)} · "
            f"broken {nb} · 无机器判据 {handoff.get('no_criterion', 0)}"
        )
        for b in (handoff.get("broken") or [])[:8]:
            lines.append(f"🔴 {b['edge_key']}")
            for r in b["reds"][:2]:
                lines.append(f"　　{str(r)[:150]}")
        # 🔴 未审边(契约九列有 NULL)= 「登记即审计」这条纪律的机器面。
        #    不摆出来,下一条新边照样裸奔登记 —— 08-17 那两条新边就是这么产生的。
        for u in (handoff.get("unaudited") or [])[:6]:
            lines.append(f"⚠️ 未审:{u['edge_key']} · 缺 {'/'.join(u['gaps'])}")
        for nc in (handoff.get("no_consumer") or [])[:4]:
            lines.append(f"　∅ {nc['edge_key']} —— {str(nc['why'])[:110]}")
        for db in (handoff.get("dist_broken") or [])[:4]:
            lines.append(f"🔴 判据本身坏了:{db['edge_key']} · {str(db['note'])[:110]}")
        for t in (handoff.get("thin_sample") or [])[:4]:
            lines.append(f"　🕓 样本不足:{t['edge_key']} n={t['n']} —— **还没测**,不是测过没问题")
        if handoff.get("urgency") == "urgent":
            urgent = True

    # 🔴 AUDIT-2026-08-31 批 0.1 · 夜链时间戳 vs 文件 mtime(治「一块快两小时的表让整批工作不做」)
    if clock_drift and clock_drift.get("drifted"):
        lines.append(
            "──────────\n🕐 **夜链时间戳与文件 mtime 不符** "
            f"{len(clock_drift['drifted'])} 处(扫 {clock_drift.get('checked', 0)} 个 +08:00 戳)"
        )
        for cd in clock_drift["drifted"][:6]:
            lines.append(
                f"　· {cd['file']}:标 `{cd['stamped']}` vs mtime {cd['mtime']} "
                f"(差 {cd['delta_min']} 分钟)"
            )
        lines.append(
            "　⚠️ **mtime 来自宿主文件系统,不受沙箱时钟漂移影响 ⇒ 以 mtime 为准**。"
            "夜链跑在 UTC+10 容器里,LLM 会把容器墙钟直接贴成 +08:00;"
            "2026-08-30 就是这样让庭自判「备忘批无窗口」(真实还剩 69 分钟)"
        )

    # 🔴 PLAN 8.3 / DEC-210(L6 F-01)· 夜链**日期语义**(与上面的时钟对账是两个病:
    #    时钟对账问「戳对不对」,本段问「这份东西属于哪一天」)
    if date_semantics:
        for cm in (date_semantics.get("ckpt_mismatch") or [])[:4]:
            lines.append(
                f"🔴 **ckpt 日期 ≠ {cm['field']}**:`{cm['file']}` 标 {cm['field']}={cm['value']} "
                f"· 应为 {cm['expect']} —— 这份 ckpt 挂错了晚上,当晚 cron 场会读到别人的完成度"
                "(09-02 实发:15 席全读成已完成、整场空转)"
            )
        for ss in (date_semantics.get("stale_summary") or [])[:4]:
            lines.append(
                f"🔴 **STALE_SUMMARY** · {ss['day']}:{ss['why']} —— "
                "补跑必须沿用**被补那晚**的日期(`FILING_DATE := D_data 的庭日`),禁按补跑当日"
            )
        if date_semantics.get("ckpt_mismatch") or date_semantics.get("stale_summary"):
            urgent = True

    # 🔴 DEC-211 §1.3 / PLAN 2.8(A 轮总控接线 2026-09-02)· **预案存活核**回执一行。
    #    「今天撤 0 张」与「今天存活核根本没跑」在日报上必须分得开(43.1 最毒的形态);
    #    `absent` 照印不升 urgent(非交易日两轮本就不跑);**fail-safe skip / 撤销失败 /
    #    进庭写入失败 / 回执读不出**才升 urgent —— 那四种都是「存活核在但没起作用」。
    if plan_survival:
        lines.append(
            str(plan_survival.get("digest_line") or "⚠️ 存活核回执缺 digest_line(结构漂了)")
        )
        _ps_bad = (
            plan_survival.get("status") == "unreadable"
            or int(plan_survival.get("skipped_runs") or 0) > 0
            or int(plan_survival.get("today_veto_failed") or 0) > 0
            or int(plan_survival.get("today_review_write_failed") or 0) > 0
        )
        if _ps_bad:
            urgent = True

    if sentinel_guard:
        _sg_absent = sentinel_guard.get("status") == "absent"
        if not _sg_absent or _is_trading_day_for_digest():
            lines.append(
                str(
                    sentinel_guard.get("digest_line")
                    or "⚠️ 哨兵卡一兜底回执缺 digest_line(结构漂了)"
                )
            )
        if sentinel_guard.get("urgent"):
            urgent = True

    lines.extend(_retreat_refire_lines(retreat_refires or []))

    # 🔴 DEC-211 §1.1 / §1.4 · PLAN 2.11(A 轮总控接线)· **预案探针三项**的 18:20 出口:
    #    `stuck_born`(born 单跨日没人放行 · 09:00 后应 0)· `missing_carrier_buy`(庭裁了买入却零载体 ·
    #    原 `missing_carrier` 是卖出侧专用,这是 W2-A 2.2 现查补的买入侧)· `plan_review`(存活核判
    #    「轮出 / 证伪」进庭必办,0-LLM 不撤)。`query_pending_rulings` 是它们的第一出口,本段是第二出口 ——
    #    夜链停着时(Cowork 全停的日子正是现在)这一行是唯一有人看的地方。
    #    「查了 0 项」与「没查成」必须长得不一样(43.1);`unreachable` 升 urgent。
    if plan_probes:
        if plan_probes.get("unreachable"):
            urgent = True
            lines.append(
                "🔴 **预案探针本轮没查成**(不是「三项全 0」)—— "
                f"{plan_probes.get('err') or '未知原因'} ⇒ 手工调 `query_pending_rulings` 核 "
                "stuck_born / missing_carrier_buy / plan_review"
            )
        elif int(plan_probes.get("n") or 0):
            urgent = True
            _pc = plan_probes.get("counts") or {}
            lines.append(
                f"🔴 **预案探针 {plan_probes['n']} 项待办**(stuck_born {_pc.get('stuck_born', 0)} · "
                f"missing_carrier_buy {_pc.get('missing_carrier_buy', 0)} · plan_review "
                f"{_pc.get('plan_review', 0)})—— 唯一处置口 = 裁决庭 / 哨兵(`query_pending_rulings`);"
                "stuck_born = 有单没人放行 · missing_carrier_buy = 裁了买入却没有任何腿 · "
                "plan_review = 存活核判要人裁(轮出 / 证伪),0-LLM 不撤"
            )
            for r in plan_probes.get("rows") or []:
                _k = str(r.get("pending_kind") or "")
                _c = r.get("code") or r.get("plan_id") or "—"
                _d = str(r.get("details") or r.get("detail") or "")[:110]
                lines.append(f"　· [{_k}] {_c} · {_d}")
            if _more := int(plan_probes.get("truncated") or 0):
                lines.append(f"　· …… 另有 {_more} 项未列出(全量走 `query_pending_rulings`)")
        else:
            lines.append(
                "预案探针:stuck_born / missing_carrier_buy / plan_review 三项**查了都为 0**"
            )

    # 🔴 DEC-287 L-8 / L11(2026-10-13):对冲四条 / 闲置现金 = 投资读数,不进运维日报需处置
    #    (16/16 份占住需处置段 · 设计上「只报数」⇒ 结构上无处置人)⇒ `run_ops_digest` 传 None,
    #    同一份印面由 `invest_reading_lines` 落 `var/outputs/invest_readings-<日>.md`(周会 / 庭段 A 读)。
    if hedge or idle_cash:
        _inv, _inv_urgent = invest_reading_lines(hedge, idle_cash)
        lines.extend(_inv)
        urgent = urgent or _inv_urgent

    # 月度动作机器账(R15-2)· **改对了判据仍然不知道做没做,所以要有账**
    if monthly:
        lines.append(f"──────────\n【月度动作】上一个月末档 {monthly['slot']}(月 {monthly['ym']})")
        for item in monthly["items"]:
            mark = "✅" if item["ok"] else ("🕰️" if item["legacy_gap"] else "❌")
            lines.append(f"　{mark} {item['what']} · {item['detail']}")
            if not item["ok"] and not item["legacy_gap"]:
                urgent = True
        if any(i["legacy_gap"] for i in monthly["items"]):
            lines.append(
                "　🕰️ = **判据修复前的历史缺口**(旧判据 2026 全年只触发 1 次)· "
                "补不补走 `pending_work`,不是今天的故障 —— 刻意不拉红,防训练出忽略本段的习惯"
            )

    return lines, ("urgent" if urgent else "normal")


#: 定时任务 prompt 文件的真身(DEC-258 · Claude Code `~/.claude/scheduled-tasks/`)与 git 镜像目录
#: (铁律 40.1「改 prompt / stub → 同步 commit」)· 比对只看正文(`prompt_body` · frontmatter 由载体自写)
_STUBS_DIR = Path.home() / ".claude" / "scheduled-tasks"
_STUBS_MIRROR = ROOT / "backups" / "layer1_stubs"


def read_layer1_stub_drift() -> dict[str, Any]:
    """Layer 1 stub 的 C: 真身 vs git 镜像 · 缺失 / 不一致清单(ISSUE-0816P · 2026-08-17).

    🔴 **为什么进日报而不是留一个脚本**:铁律 40.1 早就有硬条款「改 Layer 1 stub →
    `backups/layer1_stubs/` 同步 commit」,一致性检查脚本也一直存在**而且报得准** ——
    但它是**手动跑的**,不在任何 job 里,也没进 `SYSTEM_SELF_CHECKS`。
    结果:2026-08-17 真跑一次,**6 个现役 v4 stub 在 C: 有、git 里没有**
    (daily_council / dossier_pipeline / dossier_pipeline_rush / endgame_plan /
    intraday_t_plan / overnight_sentinel),另 3 个两边不一致 ——
    而 Layer 2 的 `filePath` 指向 C:,那 6 份**没有第二份拷贝**,丢了无处还原。
    与 ISSUE-41 / DEC-173 §16 同型:**检出能力存在,但没有触发面**(铁律 36.3)。

    只读比对 · 不写不同步(同步方向必须人核:C: 与 git 谁新不一定 —— 本次三个不一致里
    C: 是新的[cron 改时后 description 跟着改],但反向也可能发生)。
    """
    out: dict[str, Any] = {"missing": [], "mismatch": [], "available": False}
    if not _STUBS_DIR.exists() or not _STUBS_MIRROR.exists():
        return out  # 非本机(如 CI)· 静默跳过,不伪造「全绿」
    out["available"] = True
    for d in sorted(p for p in _STUBS_DIR.iterdir() if p.is_dir()):
        src = d / "SKILL.md"
        if not src.exists():
            continue
        mirror = _STUBS_MIRROR / d.name / "SKILL.md"
        if not mirror.exists():
            out["missing"].append(d.name)
        else:
            from src.scheduler.task_runner_registry import prompt_body

            if prompt_body(src.read_text(encoding="utf-8")) != prompt_body(
                mirror.read_text(encoding="utf-8")
            ):
                out["mismatch"].append(d.name)
    return out


def read_tier_conflicts() -> list[dict[str, Any]]:
    """`data_quality_tier` 里 L3 却单独作闸/排序的字段(0137)· 铁律① 冲突清单.

    ⚠️ **列出不修**:真核下来 `coverage_dossier.bet_eligible` 就是这样的闸,而它是
    「先覆盖后下注」(DEC-171 资格门)的全部载体 —— 照铁律① 字面改等于拆掉档案门,
    两条钦定正面冲突。按**铁律 41.6**:列冲突 → 问用户,不自行改。
    进日报是为了**让冲突可见,不被静默消化**。
    """
    try:
        with (
            db_session() as conn,
            conn.execute(
                "SELECT field_key, gate_role, l3_kind, question FROM data_quality_tier "
                "WHERE tier = 'L3' AND gate_role IN ('gate','rank') ORDER BY field_key"
            ) as cur,
        ):
            return [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · data_quality_tier 读取失败 · {e}")
        return []


# ════════════════════════════════════════════════════════════════
# job
# ════════════════════════════════════════════════════════════════


def read_tier_downgrades(since: datetime) -> list[dict[str, Any]]:
    """近窗口内被降级成 advisory 的 executable 腿 + **缺了哪几个字段**(ISSUE-42 · 2026-08-16).

    ## 为什么这一段值得在日报上占位

    ISSUE-42 登记为「买入侧恒写 advisory ⇒ 待裁:代码缺口 vs 设计意图」。真核 4 条做T 买入腿后
    答案**都不是**:每次恰好缺一两个执行包字段(#1353 缺仓位+止损 · #1343/44/45 缺有效窗),
    降级机制**如实降了级**,而那条 WARNING 没有任何读方 ⇒ 在外面看就成了「恒 advisory 的
    神秘默认值」,还被当成设计意图讨论了好几天。

    🔑 差别在业务上不是措辞:**照做卡和信息卡在盯盘那一刻是两种完全不同的行为**。
    """
    try:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT code, armed_by, arm_side, "
                "       mechanical_checks -> 'tier_downgrade' ->> 'missing' AS missing, "
                "       count(*) OVER () AS _n, armed_at "
                "FROM trigger_ledger "
                "WHERE armed_at >= %s AND mechanical_checks ? 'tier_downgrade' "
                "ORDER BY armed_at DESC LIMIT 12",
                (since,),
            )
            return [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 该段降级不毁整卡
        logger.warning(f"ops_digest · tier_downgrade 读取失败 · {e}")
        return []


def read_issue_verify() -> dict[str, Any]:
    """台账判据体检结果(DESIGN-2026-08-17 问题二 · 2026-08-16).

    读方就是本卡 —— 判据跑出来没人看,等于又造了一个「检出了但没人看得见」。

    ⏱️ **2026-08-30 实测:本函数 108.9s,占 `run_ops_digest` 全跑 115.9s 的 94%。**
    逐段计时结果:本段 108.92s · `read_handoff_check` 4.96s · **其余 22 段合计 <2s**。
    ⇒ **不是慢查询**(上一轮交接件猜的方向是错的)—— 病因是
    `run_issue_verify()` 在 **18:10 独立 job** 里已经完整跑过一遍,
    而本读方**又原地重跑了一遍**;那个 job 的 docstring 自己写着
    「刻意排在 18:20 运维日报**之前**,让它当天就能被日报读到」——
    读方却没有读,是重算。`read_handoff_check`(18:12 job)同款。

    🔴 **本轮判「不修」,理由写在这里免得下一轮再花时间找慢查询**:
    · 要真正读 18:10 的结果,得先有一张 **job 结果持久化表**(现查全库没有:
      只有 `apscheduler_jobs`,无 job_runs 之类)⇒ 修它是新增基础设施,不是改十行;
    · 而 116s 发生在 18:20 的非交易时段、无下游等待、不影响任何买卖判断
      ⇒ 按用户 2026-08-30 判据④(略),现在修它不划算。
    · **真正的代价是口径**:18:10 job 发的告警与 18:20 卡上的数来自两次独立计算,
      十分钟内判据翻转会让两者不一致。⇒ 若哪天要建 job 结果表(别的需求带出来),
      **本段与 `read_handoff_check` 一起改成真读**,那时收益才对得起成本。

    ✅ **2026-11-02 已改成真读**:本段涨到 203 s(日报 618 s)· 不用建表,18:10 那班把结果落成 `.state/issue_verify_result.json`
    (`issue_verify.save_result`),这里读当天那份,没有才重跑。`read_handoff_check`(10 s)照旧重算。
    """
    # 🔴 2026-11-02 改读:18:10 那班跑完落 `.state/issue_verify_result.json`(当天的才用),读不到才重跑 ——
    #    不用建 job 结果表(上面 08-30 判「不修」的前提);两次计算的口径不一致也跟着没了
    try:
        from src.core.time_utils import today_cn
        from src.fetch.issue_verify import load_today_result, run_issue_verify

        cached = load_today_result(today_cn())
        return cached if cached is not None else run_issue_verify()
    except Exception as e:  # noqa: BLE001 · 该段降级不毁整卡
        logger.warning(f"ops_digest · issue_verify 读取失败 · {e}")
        return {}


def read_handoff_check() -> dict[str, Any]:
    """交接边日跑核结果(R13 第 12 步 · PLAN 阶段0.1)· 读方就是本卡。

    ⚠️ 与 `read_issue_verify` 同款理由:判据跑出来没人看 = 又造一个「检出了但没人看得见」。
    """
    try:
        from src.fetch.handoff_check_job import run_handoff_check

        return run_handoff_check()
    except Exception as e:  # noqa: BLE001 · 该段降级不毁整卡
        logger.warning(f"ops_digest · handoff_check 读取失败 · {e}")
        return {}


#: 列级消费方审计的缓存(**同进程当天只跑一次** —— 它要全仓文本扫描,不是廉价查询)
_COLUMN_AUDIT_CACHE: dict[str, Any] = {}


def read_column_consumers() -> dict[str, Any]:
    """列级消费方审计(B2-5 · 2026-09-08)· **读方就是本卡**。

    ## 为什么必须接进来

    `scripts/audit_column_consumers.py` 建成时只能人跑 —— 而
    「**建了没读方 = 只是把『记得做』换成『记得跑』**」(铁律 43.2)。
    同款先例 `audit_plan_completeness`:建成当天就抓到一条孤儿 54 天的欠账,
    而它之所以被抓到,正是因为有人**恰好**跑了它一次。

    ## 报什么(三档分开,不是把 241 行糊上来)

    * `nobody_carries`(`schema_only` + `write_only`)= **压根没人碰**的列 ——
      数量小(现 33),每条都值得逐条裁,**列出来**;
    * `no_llm_reader` = 代码在用、LLM 面一个字没提 —— **候选池**(现 241),
      正确读法是**看变化不看存量** ⇒ 只报**数**与**较上次的增量**。
      🔑 把 241 行每天糊进日报 = 没人看 = `DEC-196` 的死法(常态红 = 没有检查器)。

    ⏱️ 它要做一次全仓文本扫描 ⇒ 同进程内缓存,一天只跑一次。
    """
    from src.core.time_utils import today_cn

    if _COLUMN_AUDIT_CACHE.get("day") == today_cn().isoformat():
        return dict(_COLUMN_AUDIT_CACHE.get("data") or {})
    try:
        import json as _json
        import subprocess
        import sys as _sys

        out = subprocess.run(  # noqa: S603 · 固定参数、无外部输入
            [_sys.executable, "scripts/audit_column_consumers.py", "--json"],
            capture_output=True,
            text=True,
            # ⚠️ Windows 控制台默认 GBK,子进程输出含中文/emoji ⇒ 不显式指定 utf-8 会
            #    在 `fh.read()` 处抛 UnicodeDecodeError,而**外层只会看到「读取失败」**
            #    —— 又一个「错和没数据长得一样」(2026-09-08 接线当场踩到)。
            encoding="utf-8",
            errors="replace",
            timeout=600,
            cwd=str(Path(__file__).resolve().parents[2]),
        )
        payload = _json.loads((out.stdout or "").strip().splitlines()[-1])
    except Exception as e:  # noqa: BLE001 · 该段降级不毁整卡
        logger.warning(f"ops_digest · column_consumers 读取失败 · {e}")
        return {}
    # 2026-10-09 · 反方向「有读口、近 30 天从没被写」(`scripts/audit_unwritten_columns.py`)——
    #   结构扫描找不到「不存在的写方」,只能看数据:0207 两列(预案方向 / 持仓兑现)加了列没接写方,
    #   存活核方向两条与兑现过期判定从上线起没求值过,全靠一次人工普查才发现。
    try:
        out2 = subprocess.run(  # noqa: S603 · 固定参数、无外部输入
            [_sys.executable, "scripts/audit_unwritten_columns.py", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            cwd=str(Path(__file__).resolve().parents[2]),
        )
        payload["unwritten"] = _json.loads((out2.stdout or "").strip().splitlines()[-1]).get(
            "unwritten", []
        )
    except Exception as e:  # noqa: BLE001 · 该行降级不毁整段
        logger.warning(f"ops_digest · unwritten_columns 读取失败 · {e}")
        payload["unwritten"] = None
    _COLUMN_AUDIT_CACHE.update(day=today_cn().isoformat(), data=payload)
    return payload


def _override_count_line() -> str | None:
    """推翻单读数:近 30 天用了几次推翻协议(DEC-289 P6 · 0 次也是读数 · 周会念)."""
    try:
        with db_session() as conn:
            r = conn.execute(
                "SELECT count(*) AS n FROM decisions WHERE override_of IS NOT NULL "
                "AND created_at >= now() - interval '30 days'"
            ).fetchone()
        n = 0 if r is None else int(r["n"] if isinstance(r, dict) else r[0])
        return f"· 推翻单近 30 天 {n} 次(推翻协议 · 只印)"
    except Exception as e:  # noqa: BLE001 · 只印的读数
        logger.warning(f"ops_digest · 推翻单读数失败 · {e}")
        return None


def _column_consumer_lines(c: dict[str, Any] | None) -> list[str]:
    """列级消费方审计 → 日报行(缺位如实说,不静默省略)."""
    if not c:
        return ["【列级消费方】⚪ 本轮未取到(扫描失败 · 不是「没有孤儿列」)"]
    counts = c.get("counts") or {}
    nobody = list(c.get("nobody_carries") or [])
    lines = [
        f"【列级消费方】压根没人碰 **{len(nobody)}** 列 · "
        f"代码在用但 LLM 面没提 {counts.get('no_llm_reader', 0)} 列(候选池 · 看变化不看存量)"
    ]
    if nobody:
        head = " / ".join(nobody[:8])
        more = f" …… 另 {len(nobody) - 8} 条" if len(nobody) > 8 else ""
        lines.append(f"  · 逐条裁「这一列给 LLM 看会不会改变某个判断」:{head}{more}")
        lines.append("  · 全量:`uv run python scripts/audit_column_consumers.py`")
    unwritten = c.get("unwritten")
    if unwritten is None:
        lines.append("  · 有读口从没被写:⚪ 本轮未取到(不是「没有」)")
    elif unwritten:
        lines.append(
            f"  · 🔴 有读口、近 30 天从没被写 **{len(unwritten)}** 列(写方漏接 / 或该进白名单):"
            + " / ".join(unwritten[:8])
            + " · `uv run python scripts/audit_unwritten_columns.py`"
        )
    return lines


#: 夜链产物里 `+08:00` 时间戳与文件 mtime 的容忍差(分钟)· 超过即认定时钟贴错
#: 30min 的来历:落盘与写时间戳之间正常只差秒级;沙箱时区偏差最小是 **整小时**
#: (UTC+10−CST=2h · 半时区最小 30min)⇒ 30min 之内不可能是时区错,之外几乎必然是。
_CLOCK_DRIFT_TOLERANCE_MIN = 30
#: `read_nightchain_date_semantics` 扫描的 `var/` 根(None = 本仓 `var/`;测试注入 tmp 根用)
_NIGHTCHAIN_VAR_ROOT: Path | None = None
#: 北京时区 · 对账必须与戳同坐标系(见 `read_nightchain_clock_drift` 里那段「判据会测反」)
_CN_TZ = timezone(timedelta(hours=8))


def read_nightchain_clock_drift(days_back: int = 2) -> dict[str, Any]:
    """夜链产物的 `+08:00` 时间戳 vs 文件 mtime 对账(🔴 AUDIT-2026-08-31 批 0.1).

    ## 治什么

    夜链任务跑在容器里(TZ=UTC+10/UTC+10),而产物里的时间戳是 LLM 自己贴的
    —— 它把**容器本地墙钟**直接标成了 `+08:00`。2026-08-30 夜实证:
    `daily_council-20260830.ckpt` 写「`2026-08-31T04:40+08:00` … 庭 04:40 收工 >
    memo_batch 04:00 上限,**当晚备忘批无窗口**」,而同一文件 mtime 换算 CN 是 **02:40**
    —— 表快了两小时,**时间其实是够的**。

    🔑 后果不止于记错时间:当晚恰好 0 张下注单所以没人损失;换成有下注单的晚上,
    同样一眼表就会让**当晚所有下注票的深备忘整批不做**,而当年 06:15 哨兵放行 provisional(DEC-338 已退役)
    的判据正是「当晚 deep_memo 已产」⇒ **第二天早上一张单都下不出去,且全链无人报错**
    (每一步都「按规矩」执行了)。

    ## 为什么是机器核对而不是只加一条纪律

    同目录 `orphan_output_patrol` 的原话:前两次修法都是(略),
    那是**让判断层去做核对层的活**(CLAUDE.md 哲学 3:判断归 LLM,核对归机器)。
    ⇒ spec 侧确实加了「取时间走 `TZ=CST-8 date`」(2026-10-04 订正:原 `TZ=Asia/Shanghai` 在本机 Git Bash 静默返回 UTC),但**真相以本对账为准**:
    `mtime` 来自宿主文件系统,不受沙箱时钟漂移影响。

    ⚠️ **只报不改**:时间戳是产物内容,机器不回写(改内容 = 篡改留痕)。
    ⚠️ 判据无法区分(铁律 42.2):「时区贴错」与「LLM 事后补写一个更早的真实时刻」——
    后者是合法行为。故容忍差取 30min,并只报**超过两小时级**的典型时区偏差。
    """
    import re as _re
    from pathlib import Path as _Path

    from src.core.time_utils import today_cn

    out: dict[str, Any] = {"checked": 0, "drifted": []}
    try:
        root = _Path(__file__).resolve().parents[2] / "var" / "cowork_outputs"
        ckpt = _Path(__file__).resolve().parents[2] / "var" / "checkpoints"
        cutoff = today_cn() - timedelta(days=days_back)
        pat = _re.compile(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}):(\d{2})(?::\d{2})?\s*\+08:?00")
        for d in (root, ckpt):
            if not d.exists():
                continue
            for p in list(d.glob("*.md")) + list(d.glob("*.ckpt")):
                st = p.stat()
                # 🔴 **必须 tz-aware**:`fromtimestamp` 不带 tz 给的是**宿主本地钟**(本机 UTC+10),
                #    而戳自称是 +08:00 ⇒ 那样比出来的「差 120 分钟」恰恰是**戳正确**的样子,
                #    戳错(把容器墙钟贴成 +08:00)反而差 0 —— **判据会整个测反**。
                #    施工时我第一版就是这么写的,首跑 29 个戳报 20 处「漂移」而其中大半是对的。
                #    ⇒ 直接把 mtime 取成 CST 墙钟,与戳同一坐标系再比。
                mt = datetime.fromtimestamp(st.st_mtime, _CN_TZ)
                if mt.date() < cutoff:
                    continue
                try:
                    text = p.read_text("utf-8", errors="replace")[:20000]
                except OSError:
                    continue
                worst: tuple[int, str] | None = None
                for m in pat.finditer(text):
                    out["checked"] += 1
                    try:
                        stamped = datetime.strptime(
                            f"{m.group(1)} {m.group(2)}:{m.group(3)}", "%Y-%m-%d %H:%M"
                        ).replace(tzinfo=_CN_TZ)
                    except ValueError:
                        continue
                    # 🔴 **单边判据**(第二版 · 第一版用 abs() 把正文引用的历史戳全误报了):
                    #    产物**不可能诚实地声称自己完成于「文件被写下之后」** ——
                    #    正常写法是「先取时间 T,δ 秒后落盘」⇒ `stamped ≤ mtime`;
                    #    而把容器 UTC+10 墙钟贴成 +08:00 时 `stamped ≈ mtime + 120min` ⇒ **戳跑到未来**。
                    #    取符号后:引用历史(戳早得多)自动不算,时区贴错必被抓。
                    delta = int((stamped - mt).total_seconds() // 60)
                    if delta > _CLOCK_DRIFT_TOLERANCE_MIN and (worst is None or delta > worst[0]):
                        worst = (delta, m.group(0))
                if worst is not None:
                    out["drifted"].append(
                        {
                            "file": p.name,
                            "stamped": worst[1],
                            "mtime": mt.strftime("%Y-%m-%d %H:%M"),
                            "delta_min": worst[0],
                        }
                    )
    except Exception as e:  # noqa: BLE001 · 该段降级不毁整卡(同 read_handoff_check 纪律)
        logger.warning(f"ops_digest · 夜链时钟对账失败 · {type(e).__name__}: {e}")
        return {"checked": 0, "drifted": [], "error": f"{type(e).__name__}: {e}"}
    return out


def _is_trading_day_for_digest(d: Any = None) -> bool:
    """`#333` · 非交易日不印「放行档无回执」(那天本就不跑)· 日历读不到当交易日处理(宁多印)."""
    try:
        from src.calendar import is_trading_day
        from src.core.time_utils import today_cn as _today_cn

        return bool(is_trading_day(d or _today_cn()))
    except Exception as e:  # noqa: BLE001 · 读不到当交易日(宁多印)· 但必须留痕
        logger.warning(f"ops_digest · 交易日判断失败 ⇒ 按交易日印 · {type(e).__name__}: {e}")
        return True


_SQL_RETREAT_REFIRES = """
SELECT t.code, COALESCE(s.name, '') AS name, t.value, t.fired_price, t.fired_at,
       t.mechanical_checks->'retreat_refire' AS rr
FROM trigger_ledger t LEFT JOIN stocks s ON s.code = t.code
WHERE t.armed_by = 'position_guard' AND t.trigger_type = 'below' AND t.status = 'fired'
  AND t.fired_at::date = %(d)s AND t.mechanical_checks ? 'retreat_refire'
ORDER BY t.code
"""


def _retreat_refire_lines(rows: list[dict[str, Any]]) -> list[str]:
    """`#340` · 纯函数:退让型再到价逐条一行(线 上次→本次 · 下移 % · 到价价 · 本周期第 N 次)· 无则不印."""
    if not rows:
        return []
    out = [
        f"【保护位退让型再到价 · 并入日报不单推】{len(rows)} 条 —— 线退让后被同一段下跌再穿过,"
        "不是新破位;线上移后再破照推卡(`#340` · DEC-213 §6 附)· 今晚持仓法庭照裁"
    ]
    for r in rows:
        _rr_raw = r.get("rr")
        rr: dict[str, Any] = _rr_raw if isinstance(_rr_raw, dict) else {}
        try:
            _pv, _nv = rr.get("prev_value"), r.get("value")
            if _pv is None or _nv is None:
                raise ValueError("缺线")
            prev_v, new_v = float(_pv), float(_nv)
            move = f"下移 {(1 - new_v / prev_v) * 100:.1f}%" if prev_v else "—"
            line = f"线 {prev_v:.2f}→{new_v:.2f}({move})"
        except (TypeError, ValueError):
            line = "线读不出"
        _fp_raw = r.get("fired_price")
        try:
            fp = f"{float(_fp_raw):.2f}" if _fp_raw is not None else "—"
        except (TypeError, ValueError):
            fp = "—"
        n = (
            int(rr.get("n_prev") or 0) + 1
        )  # n_prev = 本周期已 fired 的条数(含上一条)⇒ 本次是第 n_prev+1 次
        out.append(
            f"　· {r.get('code')} {r.get('name') or ''} · {line} · 到价 {fp} · "
            f"本周期第 {n} 次(上次 {str(rr.get('prev_fired_on') or '?')[5:]})"
        )
    return out


#: 终稿里「四价 a/b/c/d」的印法 —— 甜点 / 确认 / 目标 / 离场(与 key_stocks 四列同序 · 研判场 spec「四价全序」)。
#: 代码在前 ≤80 字内、**同一行**、中间**不许夹着另一只票的 6 位码**;6 位码前后不许紧邻数字。
#: 🔴 后两条是首跑真抓到的误报形状(2026-09-17 · 近 12 日终稿):
#:    「XXXXXX 四方达 …⏎- 估值锚:XXXXXX 四价 N/N/N/N」—— 四价是 XXXXXX 的;
#:    「XXXXXX 泸天化甜点 N → null · semiconductor 新增 XXXXXX 四价 N/…」—— 四价是 XXXXXX 的。
_FINAL_FOUR_PRICE_RE = re.compile(
    r"(?<!\d)(\d{6})(?!\d)(?:(?!\d{6})[^\n]){0,80}?四价\D{0,6}"
    r"(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?)"
)
_FOUR_PRICE_KEYS = ("forward_sweet_price", "breakout_confirm_price", "target_price", "exit_price")
#: 研判场 / ICR 终稿(`<task>-<YYYYMMDD>-final.md` · 根目录或 pusher 归档后的 `archived/<YYYY-MM>/`)
_PRICE_FINAL_TASKS = ("mainline_review", "industry_chain_research")


def _final_paths(root: Path, d: date_type) -> list[tuple[str, Path]]:
    ymd = d.strftime("%Y%m%d")
    out: list[tuple[str, Path]] = []
    for task in _PRICE_FINAL_TASKS:
        for base in (root, root / "archived" / d.strftime("%Y-%m")):
            fp = base / f"{task}-{ymd}-final.md"
            if fp.exists():
                out.append((task, fp))
                break
    return out


def final_four_prices(text: str) -> dict[str, tuple[float, float, float, float]]:
    """终稿文本 → `{code: 四价}`(纯函数 · 同一只票印了多次取**最后**一次 = 该稿最后的说法).

    🔴 「席议」不算:ICR spec 格一印法 = 库内值印「四价 a/b/c/d」、席议未写库印「席议 a/b/c/d(未写库 · 交研判场)」
    (`#611`:09-13 把席议印成现值 · 已判不写库)⇒ 匹配段里出现「席议」的一律跳过,只核「声称是库内值」的那种。
    """
    got: dict[str, tuple[float, float, float, float]] = {}
    for m in _FINAL_FOUR_PRICE_RE.finditer(text):
        if "席议" in m.group(0):
            continue
        got[m.group(1)] = (
            float(m.group(2)),
            float(m.group(3)),
            float(m.group(4)),
            float(m.group(5)),
        )
    return got


def _four_prices_equal(entry: dict[str, Any], want: tuple[float, float, float, float]) -> bool:
    """`key_stocks` 一项的四价与终稿印的四价逐位相等(±0.005 · 任一缺 / 非数 ⇒ 不等)."""
    try:
        return all(
            entry.get(k) is not None and abs(float(entry[k]) - w) <= 0.005
            for k, w in zip(_FOUR_PRICE_KEYS, want, strict=True)
        )
    except (TypeError, ValueError):
        return False


def compare_final_prices(
    printed: dict[str, tuple[float, float, float, float]],
    final_day: date_type,
    pg: dict[str, list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """纯函数:终稿印的四价 vs `key_stocks` 现值 → 没落库的行.

    同票在任一条方向里四价一致(±0.005)⇒ 落库了;不一致但**每条**方向的 `anchor_as_of` 都晚于终稿日 ⇒
    终稿之后又重锚过(以库为准 · 不报);其余报 —— 含「终稿印了四价、`key_stocks` 里却没有这只票」。
    """
    out: list[dict[str, Any]] = []
    for code, want in sorted(printed.items()):
        entries = pg.get(code) or []
        if not entries:
            out.append(
                {"code": code, "final_day": final_day, "printed": want, "kind": "not_in_key_stocks"}
            )
            continue
        if any(_four_prices_equal(e, want) for e in entries):
            continue
        anchors = [str(e.get("anchor_as_of") or "")[:10] for e in entries]
        if all(a and a > final_day.isoformat() for a in anchors):
            continue
        out.append(
            {
                "code": code,
                "final_day": final_day,
                "printed": want,
                "kind": "mismatch",
                "pg": [
                    {
                        "direction_key": e.get("direction_key"),
                        "prices": tuple(e.get(k) for k in _FOUR_PRICE_KEYS),
                        "anchor_as_of": str(e.get("anchor_as_of") or "")[:10] or None,
                    }
                    for e in entries
                ],
            }
        )
    return out


def read_final_price_drift(days_back: int = 2, *, root: Path | None = None) -> dict[str, Any]:
    """研判场 / ICR 终稿印的四价有没有落进 `key_stocks`(A6 · 18:20 · 0-LLM · **只报不改**).

    病:终稿写「新建四价 49/54/60/72」而 `update_key_stock_prices` 没调成(或调了别的数)⇒ 第二天点火榜 / 扳机 /
    RR 全按库里的旧价走,**读到旧的不会报错**。近 `days_back` 日(含今天)两类终稿逐只对。
    """
    from src.core.time_utils import today_cn

    base = root or Path(__file__).resolve().parents[2] / "var" / "cowork_outputs"
    files: list[tuple[str, Path, date_type]] = []
    for i in range(days_back):
        d = today_cn() - timedelta(days=i)
        files.extend((task, fp, d) for task, fp in _final_paths(base, d))
    out: dict[str, Any] = {
        "days_back": days_back,
        "files": [f"{fp.name}" for _t, fp, _d in files],
        "checked": 0,
        "drift": [],
    }
    if not files:
        return out
    pg: dict[str, list[dict[str, Any]]] = {}
    with db_session() as conn:
        for r in conn.execute(
            "SELECT direction_key, key_stocks FROM active_directions WHERE status <> 'retired'"
        ).fetchall():
            for ks in r["key_stocks"] or []:
                if isinstance(ks, dict) and ks.get("code"):
                    pg.setdefault(str(ks["code"]), []).append(
                        {**ks, "direction_key": r["direction_key"]}
                    )
    for task, fp, d in files:
        printed = final_four_prices(fp.read_text(encoding="utf-8"))
        out["checked"] += len(printed)
        for row in compare_final_prices(printed, d, pg):
            out["drift"].append({**row, "file": fp.name, "task": task})
    return out


def _final_price_drift_lines(fd: dict[str, Any] | None) -> list[str]:
    """日报段:空也印一行(扫到几份终稿 · 核了几只)· 读失败由调用方传 None ⇒ 印「没查成」."""
    if fd is None:
        return ["──────────\n【终稿四价落库】本轮没查成(见日志 · 不是「都落库了」)"]
    if not fd.get("files"):
        return []
    drift = fd.get("drift") or []
    head = (
        f"──────────\n【终稿四价落库】近 {fd.get('days_back', 2)} 日终稿 {len(fd['files'])} 份"
        f" · 印四价 {fd.get('checked', 0)} 只"
    )
    if not drift:
        return [head + " · 全部已落 key_stocks"]
    lines = [
        head
        + f" · 🔴 **{len(drift)} 只终稿印了、库里不是这个数**(第二天点火榜 / 扳机 / RR 按库里的走)"
    ]
    for r in drift[:8]:
        want = "/".join(f"{x:g}" for x in r["printed"])
        if r["kind"] == "not_in_key_stocks":
            lines.append(f"　· {r['code']} 终稿 {want}({r['file']})· key_stocks 里没有这只票")
            continue
        pgs = " ; ".join(
            f"{e['direction_key']} {'/'.join('—' if v is None else f'{float(v):g}' for v in e['prices'])}"
            f"@{e['anchor_as_of'] or '?'}"
            for e in r["pg"]
        )
        lines.append(f"　· {r['code']} 终稿 {want}({r['file']})· 库 {pgs}")
    return lines


def read_retreat_refires_today() -> list[dict[str, Any]]:
    """`#340` · 当日「退让型再到价」腿(读 `trigger_ledger.mechanical_checks.retreat_refire`)· 读失败返空."""
    from src.core.time_utils import today_cn as _today_cn

    try:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(_SQL_RETREAT_REFIRES, {"d": _today_cn()})
            return [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 退让型再到价读取失败 · {type(e).__name__}: {e!s:.120}")
        return []


def read_sentinel_guard_digest() -> dict[str, Any] | None:
    """薄壳:真正的读口是 `council_watchdog.read_sentinel_guard_receipt`(`#333`)."""
    try:
        from src.fetch.council_watchdog import read_sentinel_guard_receipt

        return read_sentinel_guard_receipt()
    except Exception as e:  # noqa: BLE001
        return {
            "status": "unreadable",
            "urgent": True,
            "digest_line": f"⚠️ 哨兵卡一兜底回执读口异常({type(e).__name__})",
        }


def read_plan_survival_digest() -> dict[str, Any] | None:
    """DEC-211 §1.3 / PLAN 2.8 · 读当日存活核回执给 18:20 日报(总控接线 · A 轮 2026-09-02).

    薄壳:真正的读口是 `plan_survival.read_plan_survival_receipt`(它区分 absent / unreadable / ok,
    「无回执 ≠ 0 张」那句文案也在那边)。这里只做两件事:① 让日报的读方全部长一个样
    (`read_*` 返 dict,失败返 None 不冒泡 · 红线 9);② 模块缺失时(分支未合并 / 回滚)不让日报整张塌。
    """
    try:
        from src.fetch.plan_survival import read_plan_survival_receipt

        return read_plan_survival_receipt()
    except Exception as e:  # noqa: BLE001 · 观测件不许成为新故障源
        logger.warning(f"ops_digest · 存活核回执读取失败 · {type(e).__name__}: {e}")
        return None


#: DEC-211 · 三个预案探针的 `pending_kind`(卡面文案与计数键共用 · 守卫钉常量不钉字面量)
_PLAN_PROBE_KINDS: tuple[str, ...] = ("stuck_born", "missing_carrier_buy", "plan_review")
_PLAN_PROBE_LIST_MAX = 8


def read_plan_probes(days: int = 3) -> dict[str, Any]:
    """DEC-211 §1.1 / §1.4 · PLAN 2.11(A 轮总控接线 2026-09-02)· 三个预案探针 → 18:20 日报.

    直调 `holdings_read` 的三个行生成器(与 `read_unguarded_positions` 同一取舍:不走
    `query_pending_rulings_pg` 整条编排 —— 那条走裸 `psycopg.connect` 读另一套 env,而本 job 其余读方
    全走 `db_session()` 池)。`stuck_born` 与 `stuck_triggered` 同出 `_stuck_plan_rows`,这里只收前者
    (后者在 DEC-211 §④ 日终复位后语义已变,归 `plan_sweep` 回执)。

    返 `{unreachable, n, counts, rows, truncated}`;「没查成」返 `unreachable=True`(卡面升 urgent),
    **绝不返「看起来像三项全 0」的空 dict**。
    """
    try:
        from src.mcp_servers.holdings_read import (
            _missing_carrier_buy_rows,
            _plan_review_rows,
            _stuck_plan_rows,
        )
    except Exception as e:  # noqa: BLE001 · import 真断了也要出声
        logger.warning(f"ops_digest · 预案探针 import 失败 · {type(e).__name__}: {e}")
        return {"unreachable": True, "err": f"import: {type(e).__name__}", "n": 0, "rows": []}
    rows: list[dict[str, Any]] = []
    try:
        with db_session() as conn:
            rows += [
                r
                for r in _stuck_plan_rows(conn, limit=50)
                if str(r.get("pending_kind") or "") == "stuck_born"
            ]
            rows += _missing_carrier_buy_rows(conn, limit=50, days=days)
            rows += _plan_review_rows(conn, limit=50, days=days)
    except Exception as e:  # noqa: BLE001 · 「我没查成」与「查了没有」在卡面上必须长得不一样
        logger.warning(f"ops_digest · 预案探针读取失败 · {type(e).__name__}: {e}")
        return {"unreachable": True, "err": f"{type(e).__name__}: {e!s:.120}", "n": 0, "rows": []}
    counts = {
        k: sum(1 for r in rows if str(r.get("pending_kind") or "") == k) for k in _PLAN_PROBE_KINDS
    }
    return {
        "unreachable": False,
        "n": len(rows),
        "counts": counts,
        "rows": rows[:_PLAN_PROBE_LIST_MAX],
        "truncated": max(0, len(rows) - _PLAN_PROBE_LIST_MAX),
    }


def _night_data_day(night: date_type) -> date_type:
    """庭日那晚该用的数据日:≤ 庭日的最近交易日(与 `time_utils.data_day` 同口径 · 按需加载该年日历)· 答不出 ⇒ 当天(旧口径)."""
    from src.core.time_utils import trading_day_or_none

    for k in range(15):
        t = night - timedelta(days=k)
        v = trading_day_or_none(t)
        if v is None:
            return night
        if v:
            return t
    return night


def read_nightchain_date_semantics(days_back: int = 2) -> dict[str, Any]:
    """夜链产物的**日期语义**对账(🔴 PLAN 8.3 / DEC-210 · L6 F-01)· 与时钟对账同段渲染.

    ## 治什么(与上面那条时钟对账是**两个病**,别合并)

    时钟对账问「戳对不对」;本条问「**这份东西属于哪一天**」。
    09-02 晨间手工补跑研判场,把 ckpt / summary / 17 份分链文件全写成**补跑当日**
    (`FILING_DATE: 2026-09-02` 而 `D_DATA: 2026-09-01`),后果两层:
      ① 当晚 20:30 的 cron 场读同名 ckpt ⇒ 15 席全 DONE ⇒ **整场空转**;
      ② 22:00 起的 refresh 轮询读到那份**晨间**的 `MR_STATUS: DONE` ⇒ 立刻重建重渲
         并写下 marker ⇒ 今晚 F0 的几何按**昨天的研究**定死。
    ⇒ 补跑必须沿用**被补那晚的日期**;本段就是那条纪律的机器面(铁律 43.2:
    「靠人记得」的东西必然漏,给它一个每天 18:20 会自己说话的载体)。

    两条判据(**分开报** · 处置不同):
      · `ckpt_mismatch`:ckpt 文件名日期 ≠ 正文 `D_DATA:`(或 `FILING_DATE:` ≠ `D_DATA:`)
        ⇒ 这份 ckpt 挂错了晚上,当晚 cron 会读到别人的完成度;
      · `stale_summary`:summary 首行 `MR_STATUS: DONE` 但 `ts` 早于那晚 20:00
        ⇒ 它是补跑产物,不是今晚的 DONE(判据本体在
        `night_chain_jobs._mr_status_done`,这里只**复用**,不另发明一套)。

    只读 · 任何错误降级返空(同 `read_nightchain_clock_drift` 的纪律:该段不毁整卡)。
    """
    import re as _re
    from pathlib import Path as _Path

    from src.core.time_utils import today_cn

    out: dict[str, Any] = {"checked": 0, "ckpt_mismatch": [], "stale_summary": []}
    try:
        from src.fetch.night_chain_jobs import _mr_status_done

        root = _NIGHTCHAIN_VAR_ROOT or (_Path(__file__).resolve().parents[2] / "var")
        cutoff = today_cn() - timedelta(days=days_back)
        d_re = _re.compile(r"^(FILING_DATE|D_DATA)\s*:\s*(\d{4}-\d{2}-\d{2})", _re.MULTILINE)
        # DEC-218 D13 / AGENT_IDENTITY §6(2026-09-05 · 阶段 3 第 3 批 b):研判场 ckpt 改住
        # `var/cowork_outputs/_work/mainline_review-<庭日>-ckpt.md`;旧 `var/checkpoints/*.ckpt`
        # 过渡期仍扫(只扫旧路径 = 本段从改名那晚起静默失明 · 铁律 43.1)。
        fn_re_old = _re.compile(r"^mainline_review-(\d{8})\.ckpt$")
        fn_re_new = _re.compile(r"^mainline_review-(\d{8})-ckpt\.md$")
        candidates: list[tuple[_Path, _re.Pattern[str]]] = [
            (p, fn_re_old) for p in sorted((root / "checkpoints").glob("mainline_review-*.ckpt"))
        ] + [
            (p, fn_re_new)
            for p in sorted((root / "cowork_outputs" / "_work").glob("mainline_review-*-ckpt.md"))
        ]
        for p, fn_re in candidates:
            m = fn_re.match(p.name)
            if m is None:
                continue
            try:
                fn_day = datetime.strptime(m.group(1), "%Y%m%d").date()
            except ValueError:
                continue
            if fn_day < cutoff:
                continue
            out["checked"] += 1
            try:
                head = p.read_text("utf-8", errors="replace")[:4000]
            except OSError:
                continue
            fields = dict(d_re.findall(head))
            d_data = fields.get("D_DATA")
            filing = fields.get("FILING_DATE")
            # 🔴 2026-11-02:庭日是周末 / 节假日时数据日 = 上一个交易日(11-01 周日 D_DATA=10-30 是对的,原判据报红 3 天)
            expect = _night_data_day(fn_day).isoformat()
            if d_data and d_data != expect:
                out["ckpt_mismatch"].append(
                    {"file": p.name, "field": "D_DATA", "value": d_data, "expect": expect}
                )
            elif filing and filing != fn_day.isoformat():
                out["ckpt_mismatch"].append(
                    {
                        "file": p.name,
                        "field": "FILING_DATE",
                        "value": filing,
                        "expect": fn_day.isoformat(),
                    }
                )
            done, why = _mr_status_done(fn_day)
            if not done and "STALE_SUMMARY" in why:
                out["stale_summary"].append({"day": fn_day.isoformat(), "why": why[:160]})
    except Exception as e:  # noqa: BLE001 · 该段降级不毁整卡
        logger.warning(f"ops_digest · 夜链日期语义对账失败 · {type(e).__name__}: {e}")
        return {"checked": 0, "ckpt_mismatch": [], "stale_summary": [], "error": str(e)[:120]}
    return out


#: DEC-287 L11 · 探针行超过这么多天没被探 = 已退役 server 的冻结行(不计入健康读数)
MCP_PROBE_STALE_DAYS = 3


def read_mcp_tool_probe() -> dict[str, Any]:
    """MCP 工具真调健康(`pending_work#217`)· 读**当天已落库的**结果,不在本卡里重跑.

    🔴 探测跑在 18:05 的独立 job(`mcp_tool_probe`),本卡只读表 ——
    210 个工具真调要几分钟,塞进日报生成会把一张运维卡拖成一个长任务。
    ⚠️ 因此本段可能读到**昨天**的结果(今天 job 没跑成时),故一并返 `checked_at` 让卡面自己说。
    """
    _stale = f"{int(MCP_PROBE_STALE_DAYS)} days"
    try:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT count(*) FILTER (WHERE status='ok') AS ok,
                       count(*) FILTER (WHERE status='broken') AS broken,
                       count(*) FILTER (WHERE status='skipped') AS skipped,
                       max(checked_at) AS checked_at
                FROM mcp_tool_probe_log
                WHERE checked_at > now() - interval '{_STALE}'
                """.replace("{_STALE}", _stale)
            )
            row = dict(cur.fetchone() or {})
            # 🔴 DEC-287 L11(2026-10-13):表里 99 行属 14 个 10-03 已并掉的旧 server(eia / futures_market …),
            #    `checked_at` 全停在 10-02 —— 探针早不探它们,日报却照读(eia 长期坏 9/9 份)。
            #    ⇒ 只读近 N 天被探过的行;冻结行单独计数如实印(清理脚本 `scripts/prune_stale_mcp_probe_rows.py`)。
            cur.execute(
                "SELECT count(*) AS n, count(DISTINCT server) AS s FROM mcp_tool_probe_log "
                "WHERE checked_at <= now() - interval '{_STALE}'".replace("{_STALE}", _stale)
            )
            _st = dict(cur.fetchone() or {})
            row["stale_rows"] = int(_st.get("n") or 0)
            row["stale_servers"] = int(_st.get("s") or 0)
            cur.execute(
                """
                SELECT server, tool, left(coalesce(error,''), 60) AS err, last_ok_at,
                       (last_ok_at IS NOT NULL
                        AND last_ok_at > now() - interval '3 days'
                        AND consecutive_broken >= 2) AS newly_broken
                FROM mcp_tool_probe_log WHERE status='broken'
                  AND checked_at > now() - interval '{_STALE}'
                ORDER BY (last_ok_at IS NOT NULL AND last_ok_at > now() - interval '3 days'
                          AND consecutive_broken >= 2) DESC,
                         last_ok_at NULLS FIRST, server, tool
                LIMIT 8
                """.replace("{_STALE}", _stale)
            )
            row["broken_list"] = [dict(r) for r in cur.fetchall()]
            # 🔴 **把 broken 拆成「新坏」与「长期坏」**(2026-08-18 自查改):
            #    实测 broken 在 10~12 之间**逐日波动**(em 反爬 / EIA 超时是间歇性的)。
            #    若 `broken>0` 就拉红 ⇒ 这一格**天天红** ⇒ 两周内没人看 —— 那是 `#217` 自己写下的
            #    陷阱②(「跳过和通过长一样」)的孪生形态:**常态红和真故障长一样,一样会被忽略**。
            #    判据用 `last_ok_at` + `consecutive_broken`:近 3 天还成功过、**且连续坏 ≥2 轮**
            #    = 新坏(真信号);从没成功过 / 坏很久了 = 长期坏,归宿是台账不是今晚的告警。
            #    🔴 **`>=2` 那半条是当天实测逼出来的**:只用 `last_ok_at` 时当场抓到 2 条「新坏」,
            #    查出来是 `eia.get_eia_petroleum`/`get_eia_natural_gas` —— 19:00 那轮还好、
            #    19:21 那轮超时,是**网络抖动不是故障**。单次快照分不开抖动与真断,只有连续性分得开。
            #    ⚠️ 代价写明:真故障会**晚一轮(一天)**才拉红。这是有意的取舍 ——
            #    一个每天都红的检查器,发现真故障的能力是 0;晚一天的,能力是 1。
            cur.execute(
                """
                SELECT count(*) AS n FROM mcp_tool_probe_log
                 WHERE status='broken' AND last_ok_at IS NOT NULL
                   AND last_ok_at > now() - interval '3 days'
                   AND consecutive_broken >= 2
                   AND checked_at > now() - interval '{_STALE}'
                """.replace("{_STALE}", _stale)
            )
            row["newly_broken"] = int(dict(cur.fetchone() or {}).get("n") or 0)
        return row
    except Exception as e:  # noqa: BLE001 · 该段降级不毁整卡
        logger.warning(f"ops_digest · mcp_tool_probe 读取失败 · {e}")
        return {}


#: 点火席行 RR 空占比的关账线(DEC-212 §5 · 上线前 100%)· 改它 = 改关账判据,走 DEC
_IGNITION_RR_NULL_MAX_RATE = 0.2


_SQL_PACK_COVERAGE = """
SELECT trade_date, status, total, degraded_n, built_at, input_coverage
FROM evidence_pack_manifest
WHERE trade_date <= %(d)s ORDER BY trade_date DESC LIMIT 1
"""


def read_pack_coverage_lines(d: date_type) -> list[str]:
    """18:20 日报「证据包输入覆盖」段(DEC-218 D10 · ISSUE-0902B 的机器面替代).

    只在两种情形出声:degraded 超 30% 线(段头拉红 + 缺得最重的三类)· manifest 无覆盖表(build 早于
    0223 / 没跑)。健康且有表时一行「✅」—— 让「今天看过了」是一个读数,不是沉默。
    """
    from src.fetch.evidence_pack import QUALITY_GATE_DEGRADED_PCT

    with db_session() as conn:
        row = conn.execute(_SQL_PACK_COVERAGE, {"d": d}).fetchone()
    if row is None:
        return ["──────────\n【证据包输入覆盖】—(无 manifest 行 · 如实缺位)"]
    r = dict(row)
    cov = r.get("input_coverage") or {}
    if isinstance(cov, str):
        try:
            cov = json.loads(cov)
        except (TypeError, ValueError):
            cov = {}
    tot, deg = int(r.get("total") or 0), int(r.get("degraded_n") or 0)
    pct = (deg / tot) if tot else None
    head = f"──────────\n【证据包输入覆盖 @{r.get('trade_date')}】degraded {deg}/{tot}"
    if pct is not None:
        head += f" = {pct:.0%}"
    if not cov:
        return [head + " · ⚠️ manifest 无覆盖表(build 早于 0223 或未跑)"]
    inputs = cov.get("inputs") or {}
    worst = sorted(
        (
            (
                (int(v.get("ks_present_n") or 0) / int(v.get("ks_total_n") or 1)),
                k,
                v,
            )
            for k, v in inputs.items()
            if int(v.get("ks_total_n") or 0) > 0
        ),
        key=lambda x: x[0],
    )[:3]
    if pct is not None and pct > QUALITY_GATE_DEGRADED_PCT:
        out = [
            head
            + f" 🔴🔴 **超 {QUALITY_GATE_DEGRADED_PCT:.0%} 线**(不停开 · 庭终稿必须写「缺哪类、影响哪几只」)"
        ]
        for share, k, v in worst:
            out.append(
                f"　· {k}:key_stocks 覆盖 {v.get('ks_present_n')}/{v.get('ks_total_n')}({share:.0%})"
                f" · 缺 {','.join(v.get('missing_ks') or []) or '—'}"
            )
        return out
    return [head + " ✅ 未超线 · 覆盖表已进包头"]


def read_mainline_geometry_gap() -> dict[str, Any]:
    """主线票的几何有没有到桌上(DEC-208 ① 的防复发判据 · 判据 = **本次病的形状本身**).

    ## 它在看什么

    **当晚 F0 表里,active 主线 `key_stocks` 有几只 `entry_ref IS NULL`。健康值恒 0。**

    这不是间接代理 —— 它就是那个病:研判场 ≥20:30 产出新 `key_stocks`,而证据包 20:08
    已经建完 ⇒ 新票拿不到包 ⇒ `entry_ref=None` ⇒ `rr=None` ⇒ 无仓位 ⇒
    **庭在 F0 表上看到一行没有任何数字的票,裁不了**。
    实测 08-30 反例 0 个:有包 54 只全部有 `entry_ref`,无包 12 只全部无。
    缺包率 08-27 **16/66(24%)** / 08-28 12% / 08-30 18% —— **每晚 12~24% 的最新研究结论蒸发**。

    ## 🔴 为什么同时报 `px_basis` 分布(只报一个数会变成假绿)

    ① 解耦之后 `entry_ref` 几乎不会再是 NULL ⇒ 单看它会**永远是 0 = 恒绿守卫**(铁律 38⑤)。
    真正要盯的是**第二层**:`px_basis='quotes'` 的只数 = 「② 重建那一半有没有在干活」。
    - `null_n > 0`  ⇒ **①解耦失效**(fail-safe 破了 · 最严重)
    - `quotes_n > 0` ⇒ **②重建没跑成或没赶上**(票还在桌上,但深页缺 · 可用但降级)
    - 两个都 0     ⇒ 真健康

    ⚠️ 表里当日无行(非交易日/未渲染)⇒ `skipped`,**不报 0** —— 「没跑」与「跑了没问题」
    必须分得开(三态铁规)。

    ## 🔴 PLAN 1.17(DEC-210 · L1 F-06)· 同时报**点火席**那一半

    本判据原来只看 active 主线 `key_stocks`,而 08-31 实测 F0 277 行里 156 行 `📄缺`,
    **主体是点火席 157 行**(它们不在任何 `key_stocks` 上)⇒ 缺包最严重的那一群
    在这块面板上**一格都不显示**,守卫是绿的而病在别处。
    ⇒ 全表口径与主线口径**并排报**:两者都为 0 才是真健康。
    """
    try:
        with db_session() as conn:
            d = conn.execute("SELECT max(trade_date) AS d FROM shortlist_daily").fetchone()
            td = d["d"] if d else None
            if td is None:
                return {"skipped": "shortlist_daily 无行"}
            row = conn.execute(
                """
                WITH ml AS (
                    SELECT DISTINCT ks->>'code' AS code
                    FROM active_directions, jsonb_array_elements(key_stocks) ks
                    WHERE status = 'active' AND retired_at IS NULL
                      AND COALESCE(ks->>'code', '') <> ''
                )
                SELECT count(*) AS n,
                       count(*) FILTER (WHERE s.entry_ref IS NULL) AS null_n,
                       count(*) FILTER (WHERE s.px_basis = 'quotes') AS quotes_n,
                       count(*) FILTER (WHERE s.px_basis IS NULL)  AS legacy_n
                FROM shortlist_daily s JOIN ml ON ml.code = s.code
                WHERE s.trade_date = %s
                """,
                (td,),
            ).fetchone()
            all_row = conn.execute(
                """
                SELECT count(*) AS n,
                       count(*) FILTER (WHERE entry_ref IS NULL) AS null_n,
                       count(*) FILTER (WHERE px_basis = 'quotes') AS quotes_n
                FROM shortlist_daily WHERE trade_date = %s
                """,
                (td,),
            ).fetchone()
            # 🔴 DEC-212 §1.4 / PLAN 3.6 · **点火席那一段**:它此前 RR 空占比 100%
            #   —— 入围权归信号自己的行既不在 key_stocks 上、也多半无 L2 档案,
            #   `rr_target_ref` 的两级优先级双双落空 ⇒ 庭在 F0 表上看到一整片没有数字的行。
            #   接上机械短档目标(入场×(1+板幅) · `rr_basis='ignition_board'`)之后,
            #   这一段的健康值 = **RR 空占比 <0.2**(DEC-212 §5 关账线)。
            #   ⚠️ 同时报 `ignition_board_n`:只报空占比会变成假绿 —— 空占比降下来
            #   也可能是当晚点火席行本来就少;两个数一起看才知道是不是这条腿在干活
            #   (与上面 `px_basis` 分布并报同一个理由)。
            #   ⚠️ 铁律 38③:`LIKE` 的通配符在 psycopg 里要写 `%%`(注释里也一样)。
            ig_row = conn.execute(
                """
                SELECT count(*) AS n,
                       count(*) FILTER (WHERE rr IS NULL) AS rr_null_n,
                       count(*) FILTER (WHERE rr_basis = 'ignition_board') AS board_n
                FROM shortlist_daily
                WHERE trade_date = %s
                  AND (sources LIKE '%%点火席%%' OR sources LIKE '%%涨停结构%%')
                """,
                (td,),
            ).fetchone()
            names: list[str] = []
            if row and int(row["null_n"] or 0) > 0:
                names = [
                    f"{r['code']}{r['name'] or ''}"
                    for r in conn.execute(
                        "SELECT s.code, s.name FROM shortlist_daily s"
                        " WHERE s.trade_date = %s AND s.entry_ref IS NULL LIMIT 12",
                        (td,),
                    ).fetchall()
                ]
        # 🔴 `row is None` 与 `n == 0` 是**两件事**,不许折叠成一句(三态铁规):
        #    前者 = 聚合查询没返行(异常形态),后者 = 当日 F0 表内确实没有主线票(正常形态)。
        #    ⚠️ 原写 `(row or {}).get(...)` 把两者合成了一个 skip,mypy 也当场指出后续下标不安全。
        if row is None:
            return {"skipped": f"{td} 聚合查询无返回行"}
        n = int(row["n"] or 0)
        if not n:
            return {"skipped": f"{td} F0 表内无主线票"}
        out: dict[str, Any] = {
            "trade_date": str(td),
            "mainline_in_f0": n,
            "null_entry_n": int(row["null_n"] or 0),
            "quotes_n": int(row["quotes_n"] or 0),
            "legacy_n": int(row["legacy_n"] or 0),
            "names": names,
        }
        if all_row is not None and int(all_row["n"] or 0):
            # PLAN 1.17:全表口径(含点火席)· 主线为 0 而全表不为 0 = 缺包在点火席那一半
            out["f0_total"] = int(all_row["n"] or 0)
            out["f0_null_entry_n"] = int(all_row["null_n"] or 0)
            out["f0_quotes_n"] = int(all_row["quotes_n"] or 0)
        # PLAN 3.6 · 点火席可裁性(关账线 rr_null_rate < 0.2 · 现 1.00)
        if ig_row is not None and int(ig_row["n"] or 0):
            _ig_n = int(ig_row["n"] or 0)
            out["ignition_seat_n"] = _ig_n
            out["ignition_rr_null_n"] = int(ig_row["rr_null_n"] or 0)
            out["ignition_rr_null_rate"] = round(int(ig_row["rr_null_n"] or 0) / _ig_n, 3)
            out["ignition_board_n"] = int(ig_row["board_n"] or 0)
        return out
    except Exception as e:  # noqa: BLE001 · 读不到不毁整卡
        logger.warning(f"ops_digest · mainline_geometry_gap 读取失败 · {e}")
        return {"error": f"{type(e).__name__}: {e!s:.120}"}


def read_orphan_promises() -> dict[str, Any]:
    """孤儿承诺扫描(铁律 45.5 的机器面 · `scripts/audit_plan_completeness.py`).

    🔴 **为什么必须接进日报**:2026-08-18 那轮把 42 条清到 0,而这个脚本当时**没有任何自动读方**
    —— 它只在有人想起来时才跑。那正是铁律 45 自己在治的病(「只写了做法,没给工具 ⇒ 依赖人记得」),
    只是换成了「有了工具 ⇒ 依赖人记得跑」。⇒ 载体合并进本卡(红线 9 + DEC-171 决议 7:
    合并的是载体不是信息),**不新开告警通道**。

    ⚠️ **同跑 selftest**:`0 条` 有两种成因(真清干净 / 探测器坏了),终端上长得一模一样。
    卡面必须把「0」和「探测器活着」一起报,否则这一格会变成本轮反复抓到的那种「永远绿」。
    """
    try:
        from scripts.audit_plan_completeness import ROOT, scan_file
        from scripts.audit_plan_completeness import run as run_orphan

        r = run_orphan()
        # 自检:丢一份必然命中的临时件 → 扫 → 删(与脚本 --selftest 同一判据)
        probe = ROOT / "docs" / "audits" / "_SELFTEST-orphan-detector.md"
        probe.unlink(missing_ok=True)
        probe.write_text(
            "# 探测器自检临时件(运维日报生成并立即删除)\n\n"
            "- 这一条**留第二轮**处理,同行与上下 2 行都没有归属标记 ⇒ 必然是孤儿。\n",
            encoding="utf-8",
        )
        try:
            alive = bool(scan_file(probe))
        finally:
            probe.unlink(missing_ok=True)
        return {
            "orphan_n": int(r.get("orphan_n", 0)),
            "scanned_files": int(r.get("scanned_files", 0)),
            "by_file": r.get("by_file") or {},
            "detector_alive": alive,
        }
    except Exception as e:  # noqa: BLE001 · 该段降级不毁整卡
        logger.warning(f"ops_digest · orphan_promises 读取失败 · {e}")
        return {}


#: 逐调用台账目录(与 `ifind_http._USAGE_LEDGER_DIR` 同址 · 读方只读)
_USAGE_DIR = ROOT / "var" / "outputs"


def read_ifind_usage(day: date_type | None = None) -> dict[str, Any]:
    """读 `var/outputs/ifind_usage-<日>.jsonl`(`ifind_http._append_usage_ledger` 逐调用追加)→ 按池与调用方聚合.

    2026-09-18 用户:(略)。服务器六池只给分池真值,不给分 job;
    本段答「今天哪个 job 在哪个池烧了多少」。文件不在 ⇒ `{"missing": True}`(重启前的调用不记,如实说)。
    """
    d = day or now_cn().date()
    path = _USAGE_DIR / f"ifind_usage-{d:%Y%m%d}.jsonl"
    if not path.exists():
        return {"date": d.isoformat(), "missing": True, "calls": 0, "pools": {}, "top": []}
    pools: dict[str, dict[str, int]] = {}
    by_caller: dict[tuple[str, str, str], dict[str, int]] = {}
    calls = 0
    bad = 0
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            rec = json.loads(ln)
            vol = int(rec.get("vol") or 0)
            pool = str(rec.get("pool") or "?")
            key = (pool, str(rec.get("caller") or "?"), str(rec.get("api") or "?"))
        except (ValueError, TypeError, AttributeError):
            bad += 1
            continue
        calls += 1
        p = pools.setdefault(pool, {"vol": 0, "calls": 0})
        p["vol"] += vol
        p["calls"] += 1
        c = by_caller.setdefault(key, {"vol": 0, "calls": 0})
        c["vol"] += vol
        c["calls"] += 1
    top: list[dict[str, Any]] = [
        {"pool": k[0], "caller": k[1], "api": k[2], "vol": v["vol"], "calls": v["calls"]}
        for k, v in by_caller.items()
    ]
    top.sort(key=lambda x: -int(x["vol"]))
    return {
        "date": d.isoformat(),
        "missing": False,
        "calls": calls,
        "bad": bad,
        "pools": pools,
        "top": top,
    }


def read_ifind_usage_lines(day: date_type | None = None, *, top_n: int = 8) -> list[str]:
    """日报段:一行总量 + 分池 + 前 N 个调用方(池 · 调用方:API · 点数(次数))."""
    try:
        u = read_ifind_usage(day)
    except Exception as e:  # noqa: BLE001 · 本段降级不毁整卡
        return [f"【iFinD 逐调用】读取失败({type(e).__name__}: {e!s:.80})"]
    if u.get("missing"):
        return [
            f"【iFinD 逐调用】{u['date']} 无台账文件(scheduler 本次启动前的调用不记 · 或今日零调用)"
        ]
    try:
        from src.fetch.quote_quota_guard import POOL_LABELS
    except Exception:  # noqa: BLE001
        POOL_LABELS = {}  # type: ignore[assignment]  # noqa: N806
    pool_seg = "　".join(
        f"{POOL_LABELS.get(k, k)} {v['vol']:,} 点 / {v['calls']} 次"
        for k, v in sorted(u["pools"].items(), key=lambda kv: -kv[1]["vol"])
    )
    lines = [f"【iFinD 逐调用】{u['date']} 共 {u['calls']} 次 · {pool_seg or '无'}"]
    for t in u["top"][:top_n]:
        lines.append(
            f"　· {POOL_LABELS.get(t['pool'], t['pool'])} · `{t['caller']}` {t['api']} · {t['vol']:,} 点({t['calls']} 次)"
        )
    if u.get("bad"):
        lines.append(f"　⚠️ {u['bad']} 行坏记录被跳过(并发交错)")
    return lines


def read_quota_pools() -> dict[str, Any]:
    """iFinD **服务器侧六池**配额用量(2026-08-29 夜 A3 重写 · 零消耗一次调用).

    ## 为什么这一段被整条换掉

    原来这里读的是**本地文件账本**的估算量,分母写死两个池。2026-08-29 夜 A3 真调
    发现服务器一直提供 `get_data_volume`(自身零消耗),同一时刻:

    | | 本地账本 | 服务器真值 |
    |---|---|---|
    | 行情池 | 27.5M = **17.7%** | 134,491,876 / 150,000,000 = **89.66%** |

    差 5 倍,且**方向永远偏低**(账本 read-modify-write + Windows 并发 `os.replace`
    抛 `PermissionError` 被 `except` 咽掉 · 实测丢 94% 的写)。
    ⇒ **一盏为「该换源/升级账户了」而建的信号灯,结构上只会说「还早得很」。**

    同时纠正两处口径:**池是六个不是两个**(EDB / 公告 / 公告下载 / 专题各自独立,
    其中 `noticeDownLoadStat` 仅 **100/周**、`SpecialDataStat` 仅 **2 万/周**),
    且**分母用服务器自己给的 `limit`**,不再由我们写死。

    🔴 读不到时返 `{}` —— 卡面会**明说读不到**,不会退回本地估算冒充真值。
    """
    try:
        from src.fetch.quote_quota_guard import server_pool_usage

        pools = server_pool_usage()
        if not pools:
            return {"pools": {}, "unreachable": True}
        # `#693`:本周还要给实盘留几个交易日(18:20 已收盘 ⇒ 不含今天)· 卡面据此算「剩余额度撑不撑得到周五」
        from src.fetch.quote_quota_guard import live_reserve_days

        return {"pools": pools, "reserve_days": live_reserve_days()}
    except Exception as e:  # noqa: BLE001 · 该段降级不毁整卡
        logger.warning(f"ops_digest · quota_pools 读取失败 · {e}")
        return {"pools": {}, "unreachable": True, "err": f"{type(e).__name__}: {e!s:.120}"}


#: `#305` 这一格直接按 `pending_kind` 收的两类(与持仓安全直接相关)。
#: ⚠️ 加新类前先核**生产者真发的字段** —— 见 `read_unguarded_positions` docstring 第二轮订正。
_UNGUARDED_KINDS: frozenset[str] = frozenset(
    {
        "guard_breached_no_leg",
        "superseded_pending_court",
        # B2-1(2026-09-08)· A 层断 ∧ B 层承接位更低 ∧ 庭未显式认过 —— 保护被**静默放松**,
        # 与「完全无腿」同属持仓安全面 ⇒ 同格出口(否则它又是一条只有队列没有读方的类)。
        "guard_downgraded_no_ruling",
    }
)
#: 挂在 `pending_kind='ledger_health'` 下、靠 `check_key` 区分的那一类。
#: 🔴 只放行 dead_leg_live_plan —— `ledger_health` 是个筐(cycle_truncated / horizon_drift / …),整筐倒进来
#: 会把本格变成第二本台账,而 urgent 会被稀释(卡面横幅的处置语义也只对保护类成立)。
#: 🪦 DEC-245 8.3 的 `guard_breach_terminal`(保护面首行)随队列删(DEC-342 · 12-03 死件确认 · 计数集合为空、恒 0 行)
_UNGUARDED_LEDGER_CHECKS: frozenset[str] = frozenset({"dead_leg_live_plan"})


def read_unguarded_positions() -> dict[str, Any] | None:
    """🔴 `pending_work#305` · **不依赖夜链**的持仓裸奔告警(2026-08-30 建).

    ## 为什么必须挂在 18:20 这一格

    探测器早就有(`query_pending_rulings` 的 `guard_breached_no_leg` / `dead_leg_live_plan` /
    `superseded_pending_court`),**队列也在攒**;断的是**消费方** ——
    那几类的唯一处置口是**持仓法庭**,而持仓法庭随夜链走。
    2026-08-28 起夜链被人为停用 ⇒ 这几类在夜链停摆期间**没有任何推送出口**。

    ⇒ 本段的全部意义是:**夜链停着的时候,它仍然会喊。**

    🔴 **2026-08-30 订正(本段建段当天写下的举证是错的,留在这里当反例)**:
    原文写「两只持仓(合计 38.1%)保护腿击穿后裸奔 9 个交易日,系统一声没吭」——
    **三处都不对**,而且错法各不相同,值得逐条记:
    · **「裸奔」错**:`guard_breached_no_leg` 的判据只查 `armed_by='position_guard'`,
      而 XXXXXX/XXXXXX 当时各有庭裁的 armed 下行腿(kill⑤ N / 硬止损 N + N)
      —— 一个 armer 范围的事实被读成了整仓结论。判据已于本日加「全 armer 排除面」治本。
    · **「38.1%」错**:那是 `holdings.position_size` 表列(建仓**意图**比例)之和;
      派生真占比是 14.22% + 16.07% = **30.29%**。同一个数两处口径。
    · **「系统一声没吭」错**:持仓法庭 08-23 / 08-24 **各裁过一次**并写进了 `holding_thesis`,
      是那两条队列行**结构上销不掉**(见上一条),看起来才像没人管。
    ⇒ 本段要喊的仍然成立(夜链停时队列确实没有出口),但**举证换成实时读数,不写死数字**。
    判据刻意只取**与持仓安全直接相关**的那几类,不把整个队列倒上来 ——
    队列里还有 `stale_commitment` / `horizon_drift` 等,那些进别的格。

    ## 🔴 2026-08-31 第二轮订正 —— 首版的「三类」有两类是接不上的

    上面那句「只取三类 `pending_kind`」写下时**没有核过生产者真发的是什么**,结果两类落空:

    1. **`dead_leg_live_plan` 根本不是 `pending_kind`** —— 它是 `LEDGER_CHECKS` 的 key,
       出行时 `pending_kind='ledger_health'`、名字在**另一个字段** `check_key` 里。
       按 `pending_kind` 匹配这个字面量 ⇒ 该类**结构上永远进不来**,
       而卡面横幅还点着它的名说「夜链停着时本行是它们唯一的出口」。
       ⚠️ 守卫当时断言的是「这个字面量在不在 `want` 里」⇒ **测试是绿的,功能是空的**。
    2. **`superseded_pending_court` 不分买卖侧** —— `_superseded_plan_rows` 没有 side 过滤,
       一张重复的**买入**预案(合法且常见)会被端进「持仓保护面 · 无保护必须被裁」的横幅下,
       而处置三选一全是保护语义 ⇒ 答非所问,还把整卡拉 urgent。

    ⇒ 现在按**生产者真发的字段**分两路收:`pending_kind` 收直接发的那两类(重复预案只收卖出侧)、
    `check_key` 收挂在 `ledger_health` 下的那一类。两个集合都提到模块级常量,守卫钉常量不钉字面量。
    """
    try:
        from src.db.pending_rulings import PLAN_SELL_SIDES
        from src.mcp_servers.holdings_read import (
            _guard_breached_rows,
            _ledger_health_rows,
            _superseded_plan_rows,
        )
    except Exception as e:  # noqa: BLE001 · 读不到不毁整卡
        # 🔴 2026-08-31:首版这条分支**一个字都不 log** ⇒ import 真断了也无声无息。
        logger.warning(f"ops_digest · unguarded 探测器 import 失败 · {type(e).__name__}: {e}")
        return {"unreachable": True, "err": f"import: {type(e).__name__}", "n": 0, "rows": []}
    hits: list[dict[str, Any]] = []
    try:
        # 🔴 2026-08-31 · 直调三个行生成器,不再走 `query_pending_rulings_pg` 整条编排。
        #    两个理由,都不是洁癖:
        #    ① **口径**:那条编排里 `days_back` 只影响我们**全部丢弃**的那几类
        #       (unlinked_fill / divergence / trigger_no_reason),而我们要的三类都是
        #       无时间窗的状态查询 ⇒ 首版传 `days_back=30, limit=200` 是把 ~9 类不相干的行
        #       按最重的档跑一遍再扔掉。
        #    ② 🔴 **它连的是另一个库**:`query_pending_rulings_pg` 内部走 `psycopg.connect`
        #       裸连接,读 `PG_HOST`(默认 `localhost`)——而本 job 其余 20 多个读方全走
        #       `db_session()` 连接池,读 `CHINA_INVEST_DB_HOST`(默认 `127.0.0.1`)。
        #       两套 env 命名空间、两个默认值,而 Windows 上 `localhost` 先解析成 `::1`。
        #       实测当前环境能连通(psycopg 会回落 IPv4),**但这一格因此可能读到另一个库**,
        #       而且是整张卡上唯一一个不走池的读方。⇒ 收口到 `db_session()`。
        with db_session() as conn:
            hits += _guard_breached_rows(conn, limit=50)
            # ⚠️ 重复预案**只收卖出侧**:`_superseded_plan_rows` 没有 side 过滤,买入侧
            #    同标重复单也会出行(合法且常见);而本格的横幅写的是「持仓保护面 · 无保护
            #    必须被裁」、处置三选一全是保护语义 ⇒ 把一张重复的**买入**预案端进来,
            #    既答非所问又会把整卡拉 urgent。
            hits += [
                r
                for r in _superseded_plan_rows(conn, limit=50)
                if str(r.get("side") or "") in PLAN_SELL_SIDES
            ]
            # 🔴 `dead_leg_live_plan` **不是 `pending_kind`**,它是 `LEDGER_CHECKS` 的 key,
            #    出行时 `pending_kind='ledger_health'`、名字在 `check_key` 里
            #    (`holdings_read._ledger_health_rows`)。首版按 `pending_kind` 匹配这个字面量
            #    ⇒ 该类**结构上永远不会出现在本格**,而卡面横幅还点名说它「唯一出口在这里」。
            #    ⚠️ 只放行 `_UNGUARDED_LEDGER_CHECKS` 里那几个 check_key,不是整个 `ledger_health` ——
            #    队列里还有 cycle_truncated / horizon_drift 等,那些进别的格。
            hits += [
                r
                for r in _ledger_health_rows(conn, limit=200)
                if str(r.get("check_key") or "") in _UNGUARDED_LEDGER_CHECKS
            ]
    except Exception as e:  # noqa: BLE001
        # 🔴 失败不许返回「看起来像没事」。`read_quota_pools` 的 `unreachable` 是本文件既有范式:
        #    「我没查成」与「查了没有」在卡面上必须长得不一样 —— 尤其本格自称是夜链停摆时的唯一出口。
        logger.warning(f"ops_digest · unguarded_positions 读取失败 · {type(e).__name__}: {e}")
        return {"unreachable": True, "err": f"{type(e).__name__}: {e!s:.120}", "n": 0, "rows": []}
    # 🔴 生产者若改了自己的 `pending_kind`,卡面横幅点的那几个名字就会变陈旧 ——
    #    而这一格改成直调生成器之后,那种漂移**不会让行消失**(所以看不出来)。
    #    ⇒ 留一条只报不拦的核对:收上来的 kind 超出预期集就 log,别静默。
    _seen = {str(r.get("pending_kind") or "") for r in hits}
    if _unexpected := _seen - _UNGUARDED_KINDS - {"ledger_health"}:
        logger.warning(f"ops_digest · unguarded 出现预期外 pending_kind:{sorted(_unexpected)}")
    return {"n": len(hits), "rows": hits[:8], "truncated": max(0, len(hits) - 8)}


def read_pending_ledger() -> dict[str, Any]:
    """承诺总账五类分布(`pending_work` · migration 0181 · 2026-08-29 用户拍板).

    🔴 **为什么这一行必须上日报**:此前用户每次看到的都是(略),
    而那 45 条里只有约四分之一是真欠他的 —— 另外三十几条是**日历事件**(还没到)、
    **研究议程**(永远清不完)、**已裁定的结论**(已经结束了只是没销)、
    **专项工作量**(消 = 做掉)。**「永远消不完」的机制不是条数,是混装。**

    ⇒ 卡面报 `defect` 那个数当欠账,**其余四类同时报出来但不当欠账**:
    只报 defect 会让人以为另外那些消失了;只报总数就回到「永远清不完」。

    ⚠️ **`(未定类)` 那一格是本段的假绿防线**:一条 confirmed 却没有 category 的条目,
    在「只看 defect」的默认视图里**看不见** —— 若不在这里单列,新欠账可以靠「没定类」永久隐身。
    DB 侧 `ck_pw_confirmed_needs_category` 本就拒绝这种行,这一格是它坏掉时的第二道网。
    """
    try:
        from src.db.pending_work import CATEGORIES
        from src.db.pool import get_pool

        with get_pool().connection() as conn:
            from src.db.pending_work import category_counts, due_count, due_items

            counts = category_counts(conn)
            # 🔴 2026-08-30 · 到期面接进本卡(`#38` 重判时撞到 · 与 `#305` 同型病)
            #
            # `due_items()`(已确认 ∧ date 型 ∧ 已到期)此前**唯一消费方是 `daily_council` 段1**,
            # 而段1 随夜链走 ⇒ 夜链一停,所有到期承诺就没有任何出口。
            # 这正是 `#305` 那条(探测器在跑、队列在攒、唯一消费方停了)的复刻,
            # 只是对象从「保护腿」换成「到期承诺」。
            #
            # ⚠️ **为什么这一格值得占位置**(它不是「又一个提醒」):台账里 date 型的条目
            # 每一条漏做都直接打到买卖面,而其中**只有最要命的两条有专职提醒 job**:
            #   · `#38` DST 10-04(Cowork cron 集体漂 +1h ⇒ 竞价扳机跑在错误时刻)
            #     → 已有 `src/fetch/dst_cron_reminders.py`(4/10 月日频 dispatcher · enabled)✅
            #   · `#39` 激进期回滚 → 🪦 2026-10-18 DEC-294 激进期整层退役,`dec071_reminders` 已停用(不再有回滚日)
            #   · `#242` 三季报窗 09-27(`earnings_window` = DEC-203 四类兑现依据之一)→ **无专职 job**
            #   · `#88` 质押表 12-31(原「质押喂 hard 红旗」已过期 · 红旗改读 pledge_stat_weekly · 10-18 订正)→ **无专职 job**
            # ⇒ 本行是**兜底面**:给「重要到该做、但没重要到值得专门写一个 job」的那些条目
            #   一个不依赖夜链的出口,并且**未来新增的 date 型条目自动进来**,不必每条再写一个 job。
            # ⚠️ 与两个专职 job **刻意重复**(它们会各自发卡,本行也会列出来)——
            #   重复在这里是对的:专职 job 发的是「该动手了」的操作卡,本行答的是
            #   「今天总共有几条到期没人办」,后者是**清单完整性**,前者是**单条可执行性**。
            # 🔴 2026-08-31 · 总数与明细分开取:明细带 limit(卡面只列前几条),
            #    而红行上那个数是**清单完整性**,数明细行会把它永远钉死在 limit 上。
            _today_cn = now_cn().date()
            due_total = due_count(conn, _today_cn)
            due = due_items(conn, _today_cn, limit=20)
            # 🔴 DEC-301 M2:等用户拍板的未结项(owner 含 owner · 交出去的另一半不再靠销账消失)
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, left(item, 80) AS item, category FROM pending_work "
                    "WHERE status IN ('detected','confirmed') AND owner ILIKE '%%owner%%' ORDER BY id"
                )
                _y = cur.fetchall()
            user_open = [
                dict(r) if isinstance(r, dict) else {"id": r[0], "item": r[1], "category": r[2]}
                for r in _y
            ]
            # 🔴 DEC-301 M3:修正触发由机器每天数(到条件 ≠ 改参 · 只提示该看了)
            from src.fetch.recheck_eval import evaluate as _recheck_eval

            rechecks = _recheck_eval(conn)
            # 🔴 #991 ⓑ:停手线今日触发来源(16:20 写 · 没触发 ⇒ None)
            from src.fetch.day_stop_attribution import read_day as _ds_read

            day_stop = _ds_read(conn, _today_cn)
        return {
            "user_open": user_open,
            "rechecks": rechecks,
            "day_stop": day_stop,
            "counts": counts,
            "known": list(CATEGORIES),
            "due_total": due_total,
            "due": [
                {
                    "id": d.get("id"),
                    "due_date": str(d.get("due_date")) if d.get("due_date") else None,
                    "owner": d.get("owner"),
                    "item": str(d.get("item") or "")[:80],
                }
                for d in due
            ],
        }
    except Exception as e:  # noqa: BLE001 · 该段降级不毁整卡
        logger.warning(f"ops_digest · pending_ledger 读取失败 · {e}")
        return {}


#: 月末档判据修复生效的月份(R15-1 · 2026-08-17 用户拍板)。
#  在此之前的缺口标 `legacy_gap` **不拉红** —— 旧判据「月末那天正好是周日」
#  2026 全年只会触发 1 次(仅 05-31),所以 01~07 月的缺口是**判据造成的**,
#  不是当月漏做。把它们报成今天的故障,只会训练出「这一段一直是红的,不用看」。
_MONTHLY_FIX_FROM = (2026, 8)


def _last_sunday_of(y: int, m: int) -> date_type:
    """当月最后一个周日 —— 与 weekly_briefing INSTRUCTIONS 的「月末档」判据同源。"""
    import calendar

    d = date_type(y, m, calendar.monthrange(y, m)[1])
    return d - timedelta(days=(d.weekday() - 6) % 7)


def read_monthly_actions(today: date_type) -> dict[str, Any]:
    """上一个**已过去的月末档**该产的三件东西,到底产了没有(R15-2).

    ## 为什么这一段必须存在

    R15-1 只把判据改对了。改对判据**不等于知道这个月做没做** ——
    E8 那件事的全部教训就是:一个动作没发生时,系统里**没有任何东西会说话**。
    ⇒ 判据改对了要配一本机器账,否则下一次静默跳过仍然要等 22 天才被人发现。

    ## 它检的是「文件在不在」,不是「写得好不好」

    刻意只检存在性:内容质量归复盘本身,机器判不了也不该判。
    但**存在性正是此前失效的那一环**(`monthly-attribution` 停 06-10 · KB 有目录、
    有 README 写明写入方,而没有任何可执行指令要求写)。
    """
    y, m = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
    slot = _last_sunday_of(y, m)
    if today <= slot:  # 上月的月末档还没到(只可能发生在月初几天)⇒ 再往前退一个月
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
        slot = _last_sunday_of(y, m)
    ym = f"{y}-{m:02d}"
    legacy = (y, m) < _MONTHLY_FIX_FROM

    kb = ROOT / "knowledge-base"
    items: list[dict[str, Any]] = []

    f = kb / "monthly-attribution" / f"{ym}.md"
    items.append(
        {
            "what": "月度归因档",
            "detail": f"{f.relative_to(ROOT)} {'存在' if f.exists() else '**缺**'}",
            "ok": f.exists(),
            "legacy_gap": legacy and not f.exists(),
        }
    )

    # 🔴 判「有没有当月那一节」用**正文里有没有该年月**,不用文件 mtime ——
    #   mtime 会被 git checkout / 打包 / 备份还原重置,是个会说谎的判据
    #   (而说谎的方向恰好是「看起来做过了」= 假绿,正是铁律 38⑤ 那一族)。
    ev = kb / "user_personal_decisions" / "competence_circle" / "evolution.md"
    ev_ok = ev.exists() and ym in ev.read_text(encoding="utf-8", errors="ignore")
    items.append(
        {
            "what": "能力圈演化档",
            "detail": (
                f"evolution.md {'正文无' if ev.exists() else '文件不存在'} {ym} 段"
                if not ev_ok
                else f"evolution.md 已有 {ym} 段"
            ),
            "ok": ev_ok,
            "legacy_gap": legacy and not ev_ok,
        }
    )

    if m in (3, 6, 9, 12):
        q = kb / "quarterly-attribution" / f"{y}-Q{(m - 1) // 3 + 1}.md"
        items.append(
            {
                "what": "季度归因档",
                "detail": f"{q.relative_to(ROOT)} {'存在' if q.exists() else '**缺**'}",
                "ok": q.exists(),
                "legacy_gap": legacy and not q.exists(),
            }
        )

    return {"ym": ym, "slot": slot.isoformat(), "items": items}


#: 对冲 ② 的归属口径名(台账 #1137 · 2026-11-11):方向内按环节、方向外按申万行业、ETF 单列
EXPOSURE_ATTRIBUTION_BASIS = "sector_sw"


def exposure_bucket(row: dict[str, Any]) -> tuple[str, str]:
    """一行持仓(× 所属方向)→ (② 的聚合桶, 归属类) · 纯函数(台账 #1137).

    病:此前桶 = 方向键,不属任何 active 方向的持仓全进同一个「(不属任何 active 方向)」桶 ⇒ 11-02~11-08
    XXXXXX 某股(申万 环保设备Ⅲ)与 XXXXXX 某股(印制电路板)两只不同行业的票被算成「同一方向 N」
    = 总仓位 51.16%,② 退化成总仓位。而 #117(2026-08-18 已结)早给了方向内的环节维 `key_stocks[].sector`(现查 82/86 只已标)。
    ⇒ 方向内有环节 ⇒ 「方向 · 环节」;方向内没标环节 ⇒ 方向键;方向外 ⇒ 申万行业(`industry.resolve` · L3 缺则 L2 ·
    用户 2026-08-16 主营口径);
    ETF ⇒ 各自一桶(指数本身已分散);都没有 ⇒ 「(未归属 · 码)」各自一桶(只按单票计 · 回执点名)。
    """
    dk, sector, code = row.get("dk"), row.get("sector"), str(row.get("code") or "")
    if dk and sector:
        return f"{dk} · {sector}", "sector"
    if dk:
        return str(dk), "direction"
    # ETF 判法单一真相(16 号段是 LOF 不算 · 第三轮评审低 2)
    from src.core.board_rules import is_etf_code

    if is_etf_code(code):
        return f"ETF · {code}", "etf"
    if row.get("industry"):
        return f"申万 · {row['industry']}", "sw"
    return f"(未归属 · {code})", "unattributed"


def _aggregate_direction_exposure(
    rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], str]:
    """整账户持仓行 → 按 active 方向聚合的**派生真占比**敞口 + 口径标记 · 纯函数.

    🔴 派生公式走 `apply_derived_position_size` **单一实现**,这里不另写一份 ——
    「同一概念两份实现」是本项目病史第一复发点,而占比这个概念今天已经因此栽过一次
    (`guard_breached_no_leg` 报「38.1% 裸奔」)。

    `basis` 三值,**必须上卡面**:
    · `derived`   全部行都算出了真占比 ⇒ 数可信;
    · `mixed`     部分行回落 ⇒ 加总的分母是拼的,只可粗看;
    · `fallback`  全部回落到意图列 ⇒ **与旧口径同值**,读的时候要知道它偏高。
    ⚠️ 不把 `mixed`/`fallback` 悄悄显示成 `derived` —— 缺失语义不许混。
    """
    from src.db.accounts import MAIN_ACCOUNT, apply_derived_position_size

    if not rows:
        return [], "derived"
    # 🔴 **先按 code 去重再派生** —— 一只票同时属于两条主线时 SQL 会返两行,
    #    直接喂 `apply_derived_position_size` 会把它的市值在权益分母里算两次
    #    ⇒ 所有占比被系统性压低。去重只用于**算分母**;方向聚合仍按原始多行走。
    uniq: dict[tuple[str, str], dict[str, Any]] = {}
    for r in rows:
        uniq.setdefault((str(r.get("account_id") or MAIN_ACCOUNT), str(r["code"])), r)
    cash_by_account: dict[str, Any] = {}
    for r in uniq.values():
        cash_by_account.setdefault(str(r.get("account_id") or MAIN_ACCOUNT), r.get("account_cash"))
    derived = apply_derived_position_size(list(uniq.values()), cash_by_account)
    # 🔴 2026-08-31 · 键必须与去重键同为 `(account_id, code)`,不能是裸 `code`。
    #    上面 `uniq` 已经知道要用二元组(`holdings` 主键就是它 · migration 0078),
    #    而这里首版收成 `{code: pct}` ⇒ 同一只票在两个账户里的两个**不同**真占比
    #    (`apply_derived_position_size` 按账户分组算权益分母)会互相覆盖,
    #    随后聚合循环再把幸存的那一个按原始行数**重复累加**。
    #    ⇒ 方向权重可以错到一个数量级,而它直接喂 `hit_concentration = top >= 40.0`。
    #    实测当前三只持仓全在 `main` ⇒ 今天读数不受影响;`intraday_catalyst`
    #    是已种下的真 sleeve(migration 0087),这条是潜伏不是假设。
    pct_by_key = {
        (str(r.get("account_id") or MAIN_ACCOUNT), str(r["code"])): float(
            r.get("position_size") or 0.0
        )
        for r in derived
    }
    bases = {str(r.get("position_size_basis") or "fallback") for r in derived}
    basis = (
        "derived" if bases == {"derived"} else ("fallback" if "derived" not in bases else "mixed")
    )
    agg: dict[str, dict[str, Any]] = {}
    for r in rows:
        # 台账 #1137:有 `bucket`(read_hedge_triggers 按环节 / 申万行业算好的桶)就按桶聚,否则按方向键(旧形状)
        dk = str(r.get("bucket") or r.get("dk") or "(不属任何 active 方向)")
        slot = agg.setdefault(dk, {"direction": dk, "n": 0, "_w": 0.0})
        slot["n"] += 1
        slot["_w"] += pct_by_key.get(
            (str(r.get("account_id") or MAIN_ACCOUNT), str(r["code"])), 0.0
        )
    out = [
        {"direction": v["direction"], "n": v["n"], "weight_pct": round(v["_w"] * 100, 1)}
        for v in agg.values()
    ]
    out.sort(key=lambda d: d["weight_pct"], reverse=True)
    return out, basis


def read_hedge_triggers() -> dict[str, Any]:
    """`pending_work#131` 对冲触发四条 —— **换载体,不加纪律**(铁律 43.2 · 2026-08-18).

    ## 为什么这四条要从条目文本搬进日报

    DEC-190 裁定②(2026-08-16)把「需要对冲」从人的记忆改成「机器可判触发」,
    但落地形态是「`weekly_review` 每周读 `pending_work` 时自己对照」—— **那仍然是靠 LLM 记得算**。
    实证:2026-08-18 才第一次真算,而条件是 2026-08-16 定的。
    `#131` 自己的处置里已经写下这句:「若 08-23 周会仍未真算,应把这四条读数改成日报里的一行」。
    🔑 **一个动作若「高频 + 低注意力 + 零机器面」,漏是必然不是偶然** —— 这里不等 08-23。

    ## 只报数,不出建议(用户 2026-08-17 明令的同族纪律)

    本函数**不触发任何动作**:不推荐对冲、不进任何闸、不改仓位。
    它只回答「今天这四条命中没有」,让周会与 ad-hoc 有个不依赖记性的读数。

    ## 四条的口径与它们各自的坑

    ① 组合自峰值回撤 ≥15% —— 走 `nav_eod_snapshot(main).drawdown_pct`(**已是负数**,取绝对值比)。
    ② 单方向暴露 ≥40% —— 🔴 **按方向算是错的口径**:`defense_military_chain` 六只的中位残差相关
       只有 0.014、还有一对 −0.415 反向 ⇒ 在一个内部互相对冲的「方向」上量集中度。
       `#117`(2026-08-18 已结)给了 `key_stocks[].sector`(环节维 · 现查 82/86 只已标)⇒ 🔴 2026-11-11 台账 #1137 起
       **按环节算**(`exposure_bucket`:方向内「方向 · 环节」· 方向外按申万行业 · ETF 单列 · `basis='sector_sw'`);
       此前不属任何 active 方向的持仓全进一个桶,11-02~11-08 两只不同行业的票算成「同一方向 51.2%」= 总仓位。
    ③ 用户主动提出 —— 机器判不了,恒 `None`。**不许拿一个恒 False 冒充「未命中」**。
    ④ 首笔期指/期权实盘 —— `decisions` 里 `actually_executed` 真 ∧ 期指代码/期货域。
    """
    out: dict[str, Any] = {"basis": EXPOSURE_ATTRIBUTION_BASIS}
    with db_session() as conn:
        with conn.execute(
            "SELECT snapshot_date, drawdown_pct FROM nav_eod_snapshot "
            " WHERE account_id='main' ORDER BY snapshot_date DESC LIMIT 1"
        ) as cur:
            row = cur.fetchone() or {}
        dd = row.get("drawdown_pct")
        out["drawdown_pct"] = float(dd) if dd is not None else None
        out["drawdown_date"] = str(row.get("snapshot_date") or "")
        # DEC-332 §5.6:峰值回撤加「自 2026-11-12 起」口径(百分数 · 与 drawdown_pct 同单位 · 旧序列照印)
        try:
            from src.db.exposure_series import nav_drawdown_since

            _ds = nav_drawdown_since(conn)
            out["drawdown_since_1112_pct"] = None if _ds is None else round(_ds * 100.0, 2)
        except Exception as e:  # noqa: BLE001 · 读数缺不毁整段
            out["drawdown_since_1112_pct"] = None
            logger.warning(f"ops_digest · 自 11-12 起回撤读取失败 · {type(e).__name__}: {e!s:.100}")
        with conn.execute(
            "SELECT h.code, h.account_id, h.direction, h.quantity_shares, h.current_price,"
            # DEC-215 §1.3 · 列改名 `intent_pct`(此处是**派生的 fallback 输入**,
            #   与 `a.cash` 一起喂 `apply_derived_position_size`,不是当占比直读)
            "       h.intent_pct AS position_size, a.cash AS account_cash,"
            # 台账 #1137:方向内带环节(`key_stocks[].sector` · #117)· 方向外的行业走 `src.core.industry.resolve`(唯一出口)
            "       m.direction_key AS dk, m.sector AS sector"
            "  FROM holdings h"
            "  LEFT JOIN accounts a ON a.account_id = h.account_id"
            "  LEFT JOIN LATERAL ("
            "       SELECT DISTINCT ad.direction_key, NULLIF(ks->>'sector', '') AS sector"
            "         FROM active_directions ad, jsonb_array_elements(ad.key_stocks) ks"
            "        WHERE ad.status = 'active' AND ks->>'code' = h.code) m ON true"
            " WHERE h.closed_at IS NULL"
        ) as cur:
            _rows = [dict(r) for r in cur.fetchall()]
        # 台账 #1137:桶 = 方向 · 环节 / 方向 / 申万行业 / ETF / 未归属(见 `exposure_bucket`)· 多归属照旧每条各计
        #   行业 = `industry.resolve` 的 primary(申万 L3 · 缺则 L2 · 用户 08-16 主营口径 · 下游不许自己 join 申万表)
        from src.core.industry import resolve as _industry_resolve

        _tags = _industry_resolve(sorted({str(r["code"]) for r in _rows if not r.get("dk")}))
        _kinds: dict[str, set[str]] = {}
        for _r in _rows:
            _t = _tags.get(str(_r["code"]))
            _r["industry"] = _t.primary if _t is not None and _t.known else None
            _r["bucket"], _k = exposure_bucket(_r)
            _kinds.setdefault(_k, set()).add(str(_r["code"]))
        out["basis"] = EXPOSURE_ATTRIBUTION_BASIS
        out["attribution"] = {k: sorted(v) for k, v in _kinds.items()}
        dirs, out["exposure_basis"] = _aggregate_direction_exposure(_rows)
        with conn.execute(
            "SELECT count(*) AS n FROM decisions "
            " WHERE actually_executed IS TRUE "
            "   AND (domain <> 'stocks' OR stock_code ~ '^(IF|IH|IC|IM)')"
        ) as cur:
            out["futures_executed_n"] = int((cur.fetchone() or {}).get("n") or 0)
    out["dir_exposure"] = dirs
    top = max((d["weight_pct"] for d in out["dir_exposure"]), default=0.0)
    out["top_direction_pct"] = top
    # 🔴 台账 #1331(2026-11-26):① 按「自 2026-11-12 起」口径判(DEC-332 §5.6 另起的口径)。老口径是净值指数自历史峰值
    #    (103.99 → 49.77 = −52.14% · 执行官直接成交期之前的历史)⇒ 天天命中、对冲剧本天天印「已命中」,真到要对冲那天分不出来;
    #    老口径只作并排读数。新口径读不到 ⇒ 判不了(不退回老口径 · 不拿「读不到」冒充「没命中」)
    _since = out.get("drawdown_since_1112_pct")
    out["drawdown_unjudgeable"] = _since is None
    out["hit_drawdown"] = _since is not None and abs(float(_since)) >= 15.0
    _basis = str(out.get("exposure_basis") or "derived")
    out["concentration_unjudgeable"] = _basis != "derived"
    out["hit_concentration"] = (not out["concentration_unjudgeable"]) and top >= 40.0
    out["hit_user"] = None  # 机器判不了 —— 刻意不填 False
    out["hit_first_futures"] = out["futures_executed_n"] > 0
    # ⭐ R5-2(2026-08-21 · AUDIT round5)· 组合 beta + 敞口 —— 对冲手数公式的两个入参。
    # 全史 maxDD −18.24% 期间对冲工具零使用,一个原因是「手数该是多少」从没被算过。
    # 口径:**当前持仓固定权重**(最新市值权重 · 非逐日再平衡)的组合日收益,
    # 对沪深300(benchmark_quotes '000300')60 交易日回归 β = cov/var ——
    # 对冲要回答的本来就是「**今天这个组合**对指数的敏感度」,固定权重正是对的口径。
    out["beta"], out["beta_n"], out["exposure_yuan"] = _portfolio_beta_exposure()
    return out


def file_concentration_unjudgeable(
    hedge: dict[str, Any] | None, day: date_type
) -> dict[str, Any] | None:
    """「集中度判不了」⇒ 写进欠账(`weekly_review` §5 · 用户 2026-08-31 拍板(略)· 台账 #1137).

    此前只在投资读数文件里拉红 + 一句指向 #117(08-18 已结)的提示 ⇒ 欠账里没有它、也没人登 ⇒ 周会六份文件天天「判不了」。
    机器自登 `machine:invest_readings`(同键天天扫到只更新证据 · 销账后再判不了 ⇒ 复发条)· 判得了 ⇒ 不登 · 写不进 ⇒ None(日报照印)。
    """
    if not hedge or not hedge.get("concentration_unjudgeable"):
        return None
    try:
        from src.db.pending_work import file_machine_defect

        with db_session() as conn:
            return file_machine_defect(
                conn,
                job="invest_readings",
                key="concentration_unjudgeable",
                title=(
                    f"投资读数 ② 单方向暴露本轮判不了(占比口径 = {hedge.get('exposure_basis')} · "
                    "持仓的现金 / 股数 / 现价有缺 ⇒ 只能回落建仓意图比例,闸不出议案)"
                ),
                evidence=(
                    f"{day} · 口径 {hedge.get('exposure_basis')} · 意图口径参考最大桶 "
                    f"{hedge.get('top_direction_pct')}% · 查 holdings.quantity_shares / current_price 与 accounts.cash"
                ),
                first_seen=day,
            )
    except Exception as e:  # noqa: BLE001 · 写不进欠账不毁日报(段内照拉红)
        logger.warning(f"ops_digest · 集中度判不了转欠账失败 · {type(e).__name__}: {e!s:.120}")
        return None


_BETA_SQL = """
WITH pos AS (
    SELECT code, quantity_shares FROM holdings
    WHERE closed_at IS NULL AND quantity_shares > 0
),
w AS (
    SELECT pos.code, pos.quantity_shares * q0.close AS mv
    FROM pos
    JOIN LATERAL (
        SELECT close FROM daily_quotes WHERE code = pos.code
        ORDER BY trade_date DESC LIMIT 1
    ) q0 ON TRUE
),
q AS (
    SELECT dq.code, dq.trade_date,
           dq.close / NULLIF(LAG(dq.close) OVER (PARTITION BY dq.code ORDER BY dq.trade_date), 0)
           - 1 AS r
    FROM daily_quotes dq JOIN pos ON pos.code = dq.code
    WHERE dq.trade_date >= %(cutoff)s
),
port AS (
    SELECT q.trade_date, SUM(q.r * w.mv) / NULLIF(SUM(w.mv), 0) AS r
    FROM q JOIN w ON w.code = q.code
    WHERE q.r IS NOT NULL
    GROUP BY q.trade_date
),
bench AS (
    SELECT trade_date,
           close / NULLIF(LAG(close) OVER (ORDER BY trade_date), 0) - 1 AS rb
    FROM benchmark_quotes WHERE code = '000300' AND trade_date >= %(cutoff)s
)
SELECT covar_pop(port.r, bench.rb) / NULLIF(var_pop(bench.rb), 0) AS beta,
       COUNT(*) AS n,
       (SELECT SUM(mv) FROM w) AS exposure
FROM port JOIN bench ON bench.trade_date = port.trade_date
WHERE bench.rb IS NOT NULL AND port.r IS NOT NULL
"""


def _portfolio_beta_exposure() -> tuple[float | None, int, float | None]:
    """组合 β(60 交易日 vs 000300)+ 多头敞口(元)· 失败返 (None, 0, None) 不毁 hedge 段."""
    try:
        with (
            db_session() as conn,
            conn.execute(_BETA_SQL, {"cutoff": now_cn().date() - timedelta(days=100)}) as cur,
        ):
            row = cur.fetchone() or {}
        beta = row.get("beta")
        expo = row.get("exposure")
        n = int(row.get("n") or 0)
        # n<30 β 不稳,如实降级 None(样本门 · 不产伪精度)
        if beta is None or n < 30:
            return None, n, float(expo) if expo is not None else None
        return round(float(beta), 2), n, float(expo) if expo is not None else None
    except Exception as e:  # noqa: BLE001 · β 段降级不毁整卡
        logger.warning(f"ops_digest · portfolio_beta 计算失败 · {type(e).__name__}: {e}")
        return None, 0, None


#: P-2 · 闲置现金提示线(元)—— 低于此不提示(没什么可滚的)
IDLE_CASH_MIN_YUAN = 500_000.0


def read_idle_cash() -> dict[str, Any]:
    """P-2(2026-08-21 · AUDIT §1.4)· 闲置现金 + **下一交易日**做 1 天期逆回购的计息天数.

    机会成本实证:main 现金 N 万 × 逆回购/货基 N~N ≈ N~N 万/年当前拿 0,
    系统无任何提醒能力。本段 = **纯信息件**(非策略 · 不出买卖建议 · 红线内零风险)。

    🔴 视角必须是**下一交易日**,不是「今日」(2026-08-21 复核轮修 · agent B P-2 观察引出):
    本段 18:20 上日报,当日 15:30 申报窗**已经关了** ——「今日 15:30 前可做」在日报上
    是马后炮。正确语义 = 提示**明天**的机会:周四 18:20 报「明日(周五)做 1 天期计息
    3 天」恰好落在最有用的时刻(2017 新规按资金实际占款计息:周五卖出 1 天期占款
    五六日 3 个自然日)。计息天数 = 下一交易日到再下一交易日的自然日间隔。
    不印利率数字(利率日日变,印死必漂 · 铁律 40.3;执行时券商页面自见)。
    """
    from src.calendar.trade_calendar import is_trading_day

    cash: float | None = None
    try:
        with db_session() as conn:
            with conn.execute("SELECT cash FROM accounts WHERE account_id = 'main'") as cur:
                row = cur.fetchone() or {}
            cash = float(row["cash"]) if row.get("cash") is not None else None
    except Exception as e:  # noqa: BLE001 · 信息件降级不毁整卡
        logger.warning(f"ops_digest · idle_cash 读取失败 · {type(e).__name__}: {e}")
        return {"cash_yuan": None, "interest_days": None, "next_td": None}

    def _next_td(d: Any) -> Any:
        n = d + timedelta(days=1)
        for _ in range(15):  # 春节窗上限防御
            if is_trading_day(n):
                return n
            n += timedelta(days=1)
        return None

    today = now_cn().date()
    days = None
    nxt = None
    try:
        nxt = _next_td(today)  # 下一交易日(在它 15:30 前做 1 天期)
        after = _next_td(nxt) if nxt else None  # 再下一交易日(资金归位日)
        if nxt and after:
            days = (after - nxt).days
    except Exception as e:  # noqa: BLE001 · 日历缺当年数据时如实缺
        logger.warning(f"ops_digest · idle_cash 日历判定失败 · {type(e).__name__}: {e}")
    return {
        "cash_yuan": cash,
        "interest_days": days,
        "next_td": nxt.isoformat() if nxt else None,
    }


def read_pool_composition() -> dict[str, Any]:
    """候选池「受保护 n / 凑数 n」+ 覆盖缺口(用户 2026-08-16 拍板②).

    ## 用户的原话与它排除掉的做法

    「候选池 120 —— **不要按「改成真天花板」做**。52 只凑数票全是早期发现通道产出、
    中位滞留 6 天,硬清等于掐死它。改做:『受保护 n / 凑数 n』进日报观察。」

    ⇒ 本函数**只观测不动手**:不出建议、不触发驱逐、不进任何闸。

    ## 判据一律走 `pool_gc` 真函数

    `is_keep` 是保留面的**唯一判据**(TTL 豁免 / 容量豁免 / 四箱「留」三处共用)。
    这里再写一份就是本项目已经栽过四次的「同一概念两份实现」——
    而且这一份会**看起来永远是对的**,因为日报没人拿去跟 GC 的实际驱逐结果对账。
    """
    from src.fetch.pool_gc import POOL_CAP, classify_box, fetch_pool_facts, is_keep

    with db_session() as conn:
        rows = fetch_pool_facts(conn)
    boxes: dict[str, int] = {}
    for r in rows:
        b = classify_box(r)
        boxes[b] = boxes.get(b, 0) + 1
    keep_n = sum(1 for r in rows if is_keep(r))
    return {
        "total": len(rows),
        "cap": POOL_CAP,
        "protected": keep_n,
        "filler": len(rows) - keep_n,
        "boxes": boxes,
        **read_pool_gc_state(),
    }


def read_pool_gc_state() -> dict[str, Any]:
    """周日 GC **真跑结果**(2026-08-30 · 用户(略)问出来的缺口).

    🔴 **为什么必须单列一行**:日报此前只报「候选池构成」(总数/受保护/凑数/四箱),
    那回答的是「池里有什么」,**不回答「清理器跑没跑、清了几只」** ——
    而这两件事完全可以背离,本项目正好栽在这个形状上:

    2026-08-30 交接件照 `pool_gc.py` 一段**过期的文件头 docstring** 写出
    「清理器被安全闸卡死 · 每周空转 · 一行都没真清过」,并当成活缺陷端上桌请用户拍板。
    三条举证全假(闸 08-16 已拆、TTL/容量 08-18 #206 已废、日报里早有候选池段)。
    **但那个问题本身是对的** —— 只是当时没有任何一处能一眼答出「上次真清是什么时候、清了几只」,
    所以只能去读源码,而源码的文件头在骗人。⇒ 补这一行,把答案放在会被看到的地方。

    ⚠️ **本行不设阈值告警**:`removed_dead=0` 是**预期值**(#206 之后 GC 只清退市/长停,
    而在池的都是正常交易的票)。⚠️ 当日读数不写进本 docstring —— **这一行自己就是那个读数**
    (铁律 40.3 #1:写死的数必漂,而漂了的数会被下一个人当规格读)。
    反过来才要警惕:**它开始清了**多半意味着行情采集断了导致 `no_quote_days` 虚高。
    ⇒ 只报事实、标明「0 是预期」,不制造一个每周都响的假故障(见 `read_pool_composition`
    里那句「假故障是训练人忽略告警最快的方式」)。
    """
    try:
        # 🔴 2026-08-31 治本 · `removed_reason` **不会在重新入池时被清掉**:
        with db_session() as conn:  # noqa: SIM117 · 注释与 with 之间不合并(说明属于下面那条 SQL)
            #    `candidate_pool._add_raw` 的 ON CONFLICT 与 `mark_fast_track` 都只把
            #    `removed_at` 置 NULL,`removed_reason` 原样留着(两处现查均如此)。
            #    ⇒ 一只被 GC 清掉、后来复牌又被重新发现的票,会**永远**计进「累计清 N 只」,
            #      而它此刻就在池子里。本行的文案偏偏写着「0 是预期 —— 反过来才要看:
            #      开始清了多半是行情采集断了」⇒ 一个由重新入池造出来的非零值,
            #      会把人送去查一次根本没发生过的行情采集故障。**必须同时要求 removed_at 非空。**
            #    ⚠️ 两次全表扫合并成一次(同一张表、同一批行,`FILTER` 一趟出三个数)。
            with conn.execute(
                "SELECT count(*) FILTER ("
                "         WHERE removed_reason = 'dead_ticket' AND removed_at IS NOT NULL"
                "       ) AS dead_n,"
                "       (max(removed_at) FILTER ("
                "         WHERE removed_reason = 'dead_ticket' AND removed_at IS NOT NULL"
                "       ))::date AS dead_last_at,"
                # 任何原因的最近一次出池(含 #206 前的 TTL/容量清)—— 说明「上次动过池子是什么时候」
                # (max 天然忽略 NULL,这里不需要再加 removed_at IS NOT NULL)
                "       max(removed_at)::date AS any_last_at"
                "  FROM candidate_pool"
            ) as cur:
                agg = dict(cur.fetchone() or {})
    except Exception as e:  # noqa: BLE001 · 该段降级不毁整卡
        logger.warning(f"ops_digest · pool_gc 状态读取失败 · {e}")
        return {}
    return {
        "gc_dead_total": int(agg.get("dead_n") or 0),
        "gc_dead_last_at": (str(agg["dead_last_at"]) if agg.get("dead_last_at") else None),
        "gc_any_removed_last_at": (str(agg["any_last_at"]) if agg.get("any_last_at") else None),
    }


def run_ops_digest(now: datetime | None = None) -> dict[str, Any]:
    n = now or now_cn()
    since = digest_since(n)  # 审计 D-2:接上一份日报,停机 / 长假不丢 L 日晚间告警
    if since < n - timedelta(hours=WINDOW_HOURS):
        logger.info(f"ops_digest · 窗口起点接上一份日报 {since:%m-%d %H:%M}(> 24h · 休市段 / 缺日)")
    alerts = read_alerts(since)
    errors, err_total = read_errors(since)
    undelivered = read_undelivered(since)
    constants = read_constants()
    tier_conflicts = read_tier_conflicts()
    stub_drift = read_layer1_stub_drift()
    pool = read_pool_composition()
    issues = read_issue_verify()
    handoff = read_handoff_check()
    col_consumers = read_column_consumers()  # B2-5 · 列级消费方审计(建了没读方 = 记得跑)
    clock_drift = read_nightchain_clock_drift()
    date_semantics = read_nightchain_date_semantics()  # PLAN 8.3 · 补跑日期语义(L6 F-01)
    plan_survival = read_plan_survival_digest()  # DEC-211 §1.3 / PLAN 2.8 · 存活核回执(总控接线)
    sentinel_guard = read_sentinel_guard_digest()  # `#333` · 09:00 放行档回执
    retreat_refires = read_retreat_refires_today()  # `#340` · 退让型再到价并入日报
    plan_probes = (
        read_plan_probes()
    )  # DEC-211 · PLAN 2.11 · stuck_born / missing_carrier_buy / plan_review
    orphans = read_orphan_promises()
    mlgap = read_mainline_geometry_gap()  # DEC-208 ① 防复发判据
    ledger = read_pending_ledger()
    try:  # `#305` · 持仓无保护腿(读不到不毁整卡)
        unguarded = read_unguarded_positions()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · unguarded_positions 读取失败 · {e}")
        unguarded = None
    try:  # DEC-245 W4 · 备源核对账(读不到印「没读成」而不是「全一致」)
        from src.fetch.tushare_backup import read_latest as _tb_read

        with db_session() as _c:
            tushare_backup: dict[str, Any] | None = _tb_read(_c)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · tushare_backup 读取失败 · {type(e).__name__}: {e}")
        tushare_backup = {"trade_date": None, "rows": [], "error": f"{type(e).__name__}"}
    try:  # DEC-246 W3 · 八项新维度校准读口(读不到印「没读成」而不是「全达标」)
        from src.fetch.tushare_dimensions import read_calibration as _w3_read

        with db_session() as _c:
            w3_dimensions: dict[str, Any] | None = _w3_read(_c, today=datetime.now().date())
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · w3_dimensions 读取失败 · {type(e).__name__}: {e}")
        w3_dimensions = None
    quota = read_quota_pools()
    try:  # `#606` / `#624` 改载体 · 本机运维观察(读不到 ⇒ 段里印「读不到」)
        from src.fetch.host_ops_watch import (
            read_claude_desktop_release,
            read_disk_free,
            read_pg_datadir_acl,
            read_windows_update_pause,
        )

        host_ops: dict[str, Any] | None = {
            "win": read_windows_update_pause(),
            "claude": read_claude_desktop_release(),
            "disks": read_disk_free(),
            "pg_acl": read_pg_datadir_acl(),  # 台账 #1356 ③ · 数据目录权限自检
        }
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 本机运维观察读取失败 · {type(e).__name__}: {e}")
        host_ops = None
    try:  # 2026-10-04 · 切簇词族首次并入的原词(读不到 ⇒ 段里印「读取失败」)
        family_words: dict[str, Any] | None = read_family_new_words()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 词族新原词读取失败 · {type(e).__name__}: {e}")
        family_words = None
    try:  # 2026-10-14 · 主线龙头去重摘要(读不到 ⇒ 段里印「读取失败」)
        leader_dedupe: dict[str, Any] | None = read_leader_dedupe()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 主线龙头去重读取失败 · {type(e).__name__}: {e}")
        leader_dedupe = None
    try:  # W2-1 · 三套分类对照表 17:20 这一班(读不到 ⇒ 段里印「读取失败 · 不等于 0」)
        sector_taxonomy: dict[str, Any] | None = read_sector_taxonomy_digest(n.date())
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 板块对照表读取失败 · {type(e).__name__}: {e}")
        sector_taxonomy = None
    try:  # W2-1 · 板块吸筹页 20:06 最近一班(读不到 ⇒ 段里印「读取失败 · 不等于 0」)
        sector_accumulation: dict[str, Any] | None = read_sector_accumulation_digest(n)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 板块吸筹页读取失败 · {type(e).__name__}: {e}")
        sector_accumulation = None
    try:  # 读数用没用账 18:15 这一班(W8 第 9 组 · 读失败 ⇒ 段里如实印)
        usage_ledger: dict[str, Any] | None = read_reading_usage_digest(n.date())
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 读数用没用账读取失败 · {type(e).__name__}: {e}")
        usage_ledger = {"error": f"{type(e).__name__}: {e!s:.100}"}
    try:  # W2-1 · F3 自检「上次真响」(扫代码 + 只读台账 · 读不到 ⇒ 段里印「不等于全都活着」)
        from src.fetch.selfcheck_liveness import read_selfcheck_liveness

        liveness: dict[str, Any] | None = read_selfcheck_liveness(n.date())
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · selfcheck_liveness 读取失败 · {type(e).__name__}: {e}")
        liveness = None
    try:  # 2026-10-04 · 除权平移 + 派息对账(没有文件 = 今日无除权)
        exright: list[str] | None = read_exright_shift_today()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 除权平移读取失败 · {type(e).__name__}: {e}")
        exright = None
    try:  # 2026-10-12 · DEC-026 大单全天序列对账(写失败 / 槽合计 ≠ 汇总才印)
        large_order_parity: dict[str, Any] | None | bool = read_large_order_flow_parity()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 大单序列对账读取失败 · {type(e).__name__}: {e}")
        large_order_parity = True
    try:  # `#88` 改载体 · 表体积观察(读不到 ⇒ 段里印「读取失败」)
        table_sizes: dict[str, Any] | None = read_table_size_watch()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 表体积观察读取失败 · {type(e).__name__}: {e}")
        table_sizes = None
    try:  # DEC-204/#299 · 闸 fail-open 率(读不到不毁整卡)
        waivers = read_gate_waivers()
        silent = read_silent_swallow_counters()  # PLAN 9.9 · 只读进程内计数,不连库
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · gate_waivers 读取失败 · {e}")
        waivers = None
        silent = None
    try:
        from src.fetch.trigger_mirror_reconcile import run_trigger_mirror_reconcile

        # ⚠️ 日报只**读**不自愈 —— 自愈归 18:05 那一班(一个动作一个出口)
        mirror_drift = run_trigger_mirror_reconcile(dry_run=True)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 镜像 drift 取数失败 · {type(e).__name__}: {e}")
        mirror_drift = None
    try:
        from src.scheduler.sandbox_skill_drift import run_sandbox_skill_drift

        skill_drift = run_sandbox_skill_drift()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 沙箱技能漂移取数失败 · {type(e).__name__}: {e}")
        skill_drift = None
    try:  # A6 · 终稿四价落库核(读失败 ⇒ 段里印「没查成」,不是「都落库了」)
        final_price_drift: dict[str, Any] | None = read_final_price_drift()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 终稿四价落库核取数失败 · {type(e).__name__}: {e}")
        final_price_drift = None
    try:  # DEC-204 · 人为停机登记(读不到不毁整卡 · 降级 = 不显示,不是伪装成「没有」)
        from src.db.ops_pause import active_pauses

        pauses = active_pauses()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · ops_pause 读取失败 · {e}")
        pauses = None
    mcp_probe = read_mcp_tool_probe()
    downgrades = read_tier_downgrades(since)
    try:
        hedge = read_hedge_triggers()
    except Exception as e:  # noqa: BLE001 · 该段降级不毁整卡
        logger.warning(f"ops_digest · hedge_triggers 读取失败 · {e}")
        hedge = None
    file_concentration_unjudgeable(hedge, n.date())  # 台账 #1137:判不了 ⇒ 写进欠账
    try:
        idle_cash = read_idle_cash()
    except Exception as e:  # noqa: BLE001 · 该段降级不毁整卡
        logger.warning(f"ops_digest · idle_cash 读取失败 · {e}")
        idle_cash = None
    try:
        monthly = read_monthly_actions(n.date())
    except Exception as e:  # noqa: BLE001 · 该段降级不毁整卡
        logger.warning(f"ops_digest · monthly_actions 读取失败 · {e}")
        monthly = None
    try:
        # 现算 dry-run 而不是读 06:00 写的状态文件 —— 状态文件会漂,dry-run 永远是此刻真相
        from src.fetch.chain_archive_job import archive_status

        chain = archive_status()
    except Exception as e:  # noqa: BLE001 · 该段降级不毁整卡
        logger.warning(f"ops_digest · chain_archive 状态读取失败 · {e}")
        chain = None
    lines, urgency = render_digest(
        alerts,
        errors,
        err_total,
        undelivered,
        constants,
        tier_conflicts,
        stub_drift,
        pool,
        issues,
        downgrades,
        monthly,
        chain,
        handoff,
        clock_drift,
        None,  # hedge · DEC-287 L-8:移出日报 → invest_readings 文件(见下)
        orphans,
        mcp_probe,
        None,  # idle_cash · 同上
        ledger,
        quota,
        pauses,  # DEC-204 · 人为停机登记(排在告警段之前 · 它是「告警该怎么读」的前提)
        waivers,  # DEC-204/#299 · 闸 fail-open 率
        unguarded,  # `#305` · 持仓无保护腿(夜链停用时它是唯一出口)
        mlgap=mlgap,  # DEC-208 ① · 主线票的几何有没有到桌上(keyword 传 · 上面全是位置参)
        date_semantics=date_semantics,  # PLAN 8.3 · ckpt 日期 ≠ D_DATA / STALE_SUMMARY
        plan_survival=plan_survival,  # DEC-211 §1.3 / PLAN 2.8 · 存活核回执(keyword 传)
        sentinel_guard=sentinel_guard,
        tushare_backup=tushare_backup,  # `#333` · 09:00 放行档回执(keyword 传)
        w3_dimensions=w3_dimensions,  # DEC-246 W3 · 八项新维度校准(keyword 传)
        retreat_refires=retreat_refires,  # `#340`(keyword 传)
        plan_probes=plan_probes,  # DEC-211 · PLAN 2.11 · 三个预案探针(keyword 传)
        silent=silent,  # PLAN 9.9 · 仪表自己静默失败(keyword 传)
        col_consumers=col_consumers,  # B2-5 · 列级消费方审计(keyword 传)
        mirror_drift=mirror_drift,  # pending_work#358
        skill_drift=skill_drift,  # 2026-09-03 沙箱技能三方漂移
        final_price_drift=final_price_drift,  # A6 · 终稿印的四价有没有落库
        table_sizes=table_sizes,  # `#88` · 表体积观察
        host_ops=host_ops,  # `#606` / `#624` · 本机运维观察
        family_words=family_words,  # 2026-10-04 · 切簇词族首次并入的原词
        leader_dedupe=leader_dedupe,  # 2026-10-14 · 主线龙头去重摘要(DEC-287 M-1)
        exright=exright,  # 2026-10-04 · 除权平移 + 派息对账
        large_order_parity=large_order_parity,  # 2026-10-12 · DEC-026 大单序列对账
        sector_taxonomy=sector_taxonomy,  # W2-1 · 三套分类对照表 17:20(DEC-287 M-2)
        sector_accumulation=sector_accumulation,  # W2-1 · 板块吸筹页 20:06(DEC-287 M-3)
        liveness=liveness,  # W2-1 · F3 自检「上次真响」
        usage_ledger=usage_ledger,  # 读数用没用账(W8 第 9 组 · 接替 DEC-331 旧「用没用」账)
        undelivered_log=undelivered_log_only(read_undelivered_log(since), read_undelivered_ids()),
    )
    # DEC-218 D4(2026-09-04)· 夜链状态段(`night_chain_status` · 接替「死亡扫描水位」与
    # 「Cowork 死活表」两段 · append 式 · 降级如实报不伪装成全正常)
    try:
        from src.fetch.night_chain_status import render_digest_section as _nc_section

        lines.extend(_nc_section(n))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · night_chain_status 段读取失败 · {e}")
        lines.append(f"⚠️ 夜链状态段本轮没查成 —— {type(e).__name__}(不是全正常)")
    # DEC-218 D10(2026-09-04 · 步 9b)· 证据包输入覆盖段:degraded 超 30% 进日报(append 式 · 降级如实)
    try:
        lines.extend(read_pack_coverage_lines(n.date()))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 输入覆盖段读取失败 · {e}")
        lines.append(f"⚠️ 证据包输入覆盖段本轮没查成 —— {type(e).__name__}(不是全正常)")
    # `pending_work #1025`(2026-10-29)· 错误日志新面孔:WARNING 此前零读方(10-27 夜链 INTRANS 报 8 次无人看)
    #    近窗口 = 本份日报窗口 `since`(停机 / 缺日时接上一份,与【告警】【errors.db】同窗)· 读不到如实说
    errlog_new_n: int | None = None
    try:
        from src.fetch.errlog_new_faces import render_digest_section as _errlog_section

        _el_lines, errlog_new_n = _errlog_section(n, since)
        lines.extend(_el_lines)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 错误日志新面孔段读取失败 · {type(e).__name__}: {e}")
        lines.append(
            f"──────────\n【错误日志新面孔】⚠️ 本轮没查成 —— {type(e).__name__}(不等于没有新面孔)"
        )
    # DEC-314 B-6 / 设计稿 §5 G6(2026-10-29):规则时效 —— 线上工作区全量跑规则检查 + 豁免台账 + 钩子自身异常 +
    #    主检出直接改动(钩子管不到的改动由这里兜 · 不新增调度任务)· 读不到如实说
    rule_red: int | None = None
    try:
        from src.fetch.rule_currency_digest import render_digest_section as _rule_section

        _rc_lines, rule_red = _rule_section(n, since)
        lines.extend(_rc_lines)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 规则时效段读取失败 · {type(e).__name__}: {e}")
        lines.append(f"──────────\n【规则时效】⚠️ 本轮没查成 —— {type(e).__name__}(不是全正常)")
    # AUDIT-2026-10-30 T9 · 数据完整性三段(整类覆盖 · 不是一条缺陷一个检查器):
    #    ① 全表逐列基线(L1 填充 / 行数 / 缺日 · L2 值域 · 18:35 + 21:50 两拍 · 只报新增 · 连续 3 日升级)
    #    ② 供应商接口失败账(L3 · job 返回值递归扫描 + tushare 日志 · 连续 ≥2 日 / 超限类进处置)
    #    ③ 服务器 vs 台账(iFinD 六池 30 分钟快照 · 外部用量曲线)
    #    🔴 项进「需处置」段(`ops_digest_html` 按段内 🔴 判)· 连续 3 日另自动转 `pending_work` · 读不到如实说「不等于都正常」
    # 2026-11-12 · 终稿写了「交 Code」却没登台账号 ⇒ 逐条列 + 机器代登台账(`code_handoff_scan` · 只报 · 不 urgent · 不推手机)
    #    11-01 起 50 条「交 Code」里 5 条无号没人接 —— 终稿不是 Code 会话的入口,台账才是;台账写不进段照出
    try:
        from src.fetch.code_handoff_scan import digest_lines as _ch_lines
        from src.fetch.code_handoff_scan import run_code_handoff_scan

        lines.extend(_ch_lines(run_code_handoff_scan(n)))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 终稿交 Code 扫描段读取失败 · {type(e).__name__}: {e!s:.120}")
        lines.append(
            f"──────────\n【终稿交 Code 无台账号】⚠️ 本轮没查成 —— {type(e).__name__}(不是 0 条)"
        )
    data_vitals_red: int | None = None
    vendor_fail_red: int | None = None
    try:
        from src.fetch.data_vitals import render_digest_section as _dv_section

        _dv_lines, data_vitals_red = _dv_section(n, since)
        lines.extend(_dv_lines)
        if data_vitals_red:
            urgency = "urgent"
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 数据完整性段读取失败 · {type(e).__name__}: {e!s:.120}")
        lines.append(f"──────────\n【数据完整性】⚠️ 本轮没查成 —— {type(e).__name__}(不是全正常)")
    try:
        from src.fetch.vendor_fail_ledger import render_digest_section as _vf_section

        _vf_lines, vendor_fail_red = _vf_section(n)
        lines.extend(_vf_lines)
        if vendor_fail_red:
            urgency = "urgent"
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 接口失败账段读取失败 · {type(e).__name__}: {e!s:.120}")
        lines.append(f"──────────\n【接口失败账】⚠️ 本轮没查成 —— {type(e).__name__}(不是全正常)")
    # 台账 M027(2026-12-03 · 路 E E-2):作业连续 ≥2 个跑过的日子软失败 ⇒ 红项(告警账里只是琥珀 · `morning_backfill` 11-30 ~ 12-03
    #   连续 4 天没人处置)· 连红 3 份由出口跟踪照常转台账 · 读不到如实说
    try:
        from src.fetch.job_fail_streak import render_digest_section as _jfs_section

        _jfs_lines, _jfs_red = _jfs_section(n)
        lines.extend(_jfs_lines)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 作业连续软失败段读取失败 · {type(e).__name__}: {e!s:.120}")
        lines.append(f"──────────\n【作业连续软失败】⚠️ 本轮没查成 —— {type(e).__name__}(不是 0 个)")
    try:
        from src.fetch.ifind_pool_ledger import render_digest_section as _pool_section

        _pl_lines, _pl_warn = _pool_section(n)
        lines.extend(_pl_lines)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 服务器 vs 台账段读取失败 · {type(e).__name__}: {e!s:.120}")
        lines.append(
            f"──────────\n【服务器 vs 台账】⚠️ 本轮没查成 —— {type(e).__name__}(不是全正常)"
        )
    # v6 组B(2026-08-27 · 拍板 #18)· 机会捕获对账段(append 式 · 降级不毁整卡)
    try:
        from src.fetch.opportunity_audit_job import render_digest_section

        lines.extend(render_digest_section(n.date()))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · opportunity_audit 段读取失败 · {e}")
    # 🔴 DEC-341 派工单 E2 · 记分与对账段(三本账读得到吗 · 机会账七类 · 尺子记分卡 · 三本账各记自己的账 · 读数不是开关)
    try:
        from src.fetch.scorecards_job import render_digest_section as _score_section

        lines.extend(_score_section(n.date()))
    except Exception as e:  # noqa: BLE001 · 段降级不毁整卡
        logger.warning(f"ops_digest · 记分段读取失败 · {type(e).__name__}: {e!s:.120}")
        lines.append(f"──────────\n🧮 记分与对账段 ⚠️ 本轮没查成 —— {type(e).__name__}(不是全 0)")
    # 作战面三张卡送达(2026-11-01 · 原周会手工核 · 改每天机器核)
    try:
        from src.fetch.desk_face_cards import render_delivery_digest

        lines.extend(render_delivery_digest(n.date()))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 作战面送达段读取失败 · {type(e).__name__}: {e!s:.120}")
        lines.append(f"──────────\n【作战面送达】⚠️ 本轮没查成 —— {type(e).__name__}")
    # v6 组A(2026-08-27)· 红旗门 per-flag 覆盖面板段(append 式 · 元文件只留指针)
    try:
        rf = read_redflag_coverage()
        if rf:
            miss = rf.get("missing_flags") or []
            head = f"🚩 红旗门覆盖 @{rf.get('as_of')}"
            if miss:
                head += f" · 🔴 缺旗 {len(miss)}:{'/'.join(miss)}(计算器崩,查 redflag 日志)"
                urgency = "urgent"
            lines.append(head)
            pf = rf.get("per_flag") or []
            lines.append(
                " · ".join(f"{p['flag_id']}:{p['flags']}旗/{p['no_data']}缺" for p in pf)[:900]
            )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · redflag 覆盖段渲染失败 · {e}")
    # `#489`(2026-09-08)· 非标审计意见段 —— advisory 档只标注不拦截,
    # 没有这一行它跟没上线在所有读数上一样(§0.2 新闸三件之二)
    try:
        lines.extend(_audit_opinion_lines(read_audit_opinion_digest()))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 非标审计意见段渲染失败 · {e}")
    # `#490`(2026-09-08)· 宇宙口径体检 —— 测试行写进生产 `stocks` 此前零机器面
    # `#494`(2026-09-08)· E1 高开走弱 —— 否决侧读数,没有日报读方就等于没上线(§0.2 三件之二)
    try:
        lines.extend(_e1_lines(read_e1_gap_fade_digest()))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · E1 段渲染失败 · {e}")
    # DEC-289 W1(2026-10-16)· 主驱动板块 20:05 一行(该有的班没来 / 表未建都如实说 · 读失败印「读取失败」)
    try:
        from src.db.pool import db_session as _ds
        from src.fetch.main_driver_job import main_driver_digest_lines, read_main_driver_digest

        try:
            with _ds() as _c:
                _md = read_main_driver_digest(_c, n.date())
        except Exception as e:  # noqa: BLE001
            logger.warning(f"ops_digest · 主驱动读数失败 · {type(e).__name__}: {e!s:.120}")
            _md = None
        lines.extend(main_driver_digest_lines(_md))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 主驱动段渲染失败 · {e}")
    try:
        _uh = _universe_hygiene_lines(read_universe_hygiene())
        if _uh:
            lines.extend(_uh)
            urgency = "urgent"
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 宇宙口径体检渲染失败 · {e}")
    # 🔴 接线体检段(0173/0174 · 用户 2026-08-29 拍板)· append 式 · 降级不毁整卡
    #    这一行是治本件的**出口②** —— 缺了它,`wiring_registry` 就退化成
    #    「又一个没人天天读的 markdown」,与它要治的那三个部分解药同型(铁律 39.3)。
    try:
        from src.fetch.wiring_audit import render_digest_section as _wiring_section

        _w_lines, _w_urgent = _wiring_section(n.date())
        lines.extend(_w_lines)
        if _w_urgent:
            urgency = "urgent"
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · wiring 接线段读取失败 · {e}")
    _streak: int | None = None
    # 🔁 主线名单轮换段(AUDIT-2026-08-31 批3 A-10 出口②)· 进投资读数件 —— 第二轮 R13 起住 `invest_rotation_lines`
    #    (18:20 与净值快照后重出同一套行 · 由下面 `write_invest_readings_file` 组行时调)
    # 🔴 DEC-287 L11 / B-2(2026-10-13):执行官一整层进日报(段 C 指令复盘 · 三段账 · 底线 · 额度 · 重启)
    #    + D.7 盘中读数两源对照 —— DEC-283 承诺「停手线读数进 18:20 日报」此前 grep 0 行
    try:
        from src.db.pool import db_session as _sess3
        from src.fetch.ops_digest_desk import desk_sections

        with _sess3() as _c3:
            lines.extend(desk_sections(_c3, n.date()))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 执行官段读取失败 · {type(e).__name__}: {e}")
        lines.append(
            f"⚠️ 执行官段(段 C / 三段账 / 底线 / 额度 / 重启)本轮没查成 —— {type(e).__name__}(不是全正常)"
        )
    try:
        from src.fetch.two_source_parity import digest_lines as _two_src

        lines.extend(_two_src(n.date()))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 两源对照段读取失败 · {type(e).__name__}: {e}")
        lines.append(f"⚠️ 盘中读数两源对照段本轮没查成 —— {type(e).__name__}(不是全正常)")
    # DEC-287 L-8:投资读数(对冲四条 · 闲置现金 · 主线名单轮换)全文落文件 · 日报留**一行摘要 + urgent 位**
    #    (D.12 H4 · W0 定:集中度「判不了 ⇒ 拉红」是用户 08-31 拍板 · 不许随换载体丢掉)
    try:
        # 第二轮 R13-a:组行 + 写件 = 一个函数(22:5x 净值快照落库后 `invest_readings_after_nav` 用同一个重出当天这份)
        _inv_path, _inv_urgent, _streak = write_invest_readings_file(n.date(), hedge, idle_cash)
        _summ, _summ_urgent = invest_summary_line(hedge, idle_cash, _streak, _inv_path)
        lines.append(_summ)
        if _inv_urgent or _summ_urgent:
            urgency = "urgent"
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 投资读数文件失败 · {type(e).__name__}: {e}")
    # 📚 深研底稿龄(2026-10-11 全量复审 · DEC-279 ⑧ 的机器面)—— 重研位原按 `updated_at` 轮转,被普通位每晚刷新
    #    ⇒ 10-04 后 0 席而没有任何东西会说;改按底稿龄后,这一行是「它又悄悄不排了」的出口(超 2×线 ⇒ 🔴)。
    try:
        from scripts.chain_baseline_ages import digest_lines as _baseline_lines
        from src.db.pool import db_session as _sess2

        with _sess2() as _c2:
            _bl, _bl_urgent = _baseline_lines(_c2, n.date())
        lines.extend(_bl)
        if _bl_urgent:
            urgency = "urgent"
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 底稿龄段读取失败 · {e}")
    # 🔴 AUDIT-2026-10-29 M4 / A15 · 日报的机器出口(运维日报没有处置人 ⇒ 信号自动转 `pending_work` · 周日系统维护会处置)
    #    ① 段连红 / 恒绿恒同:先拿**本份已有的段**记快照(出口段与 NAS 段自己不进历史 ⇒ 不自我引用)
    #    ② NAS 备份健康标记距今时长(`.last_success` 此前零读方)
    try:
        from src.fetch.ops_outlets import render_nas_backup_section, track_digest_sections

        _outlet = track_digest_sections(n.date().isoformat(), list(lines))
        lines.extend(_outlet)
        lines.extend(render_nas_backup_section(n))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"ops_digest · 机器出口段失败 · {type(e).__name__}: {e}")
        lines.append(f"──────────\n【日报出口 · 自动转待办】⚠️ 本轮没跑成 —— {type(e).__name__}")
    _unrev = 0
    for u in undelivered:
        _raw = u.get("n_unreviewed")
        _unrev += int(u["n"]) if _raw is None else int(_raw)
    pushed = _push(
        n.date(),
        lines,
        urgency,
        alerts=alerts,
        err_total=err_total,
        n_critical=sum(e["n"] for e in errors if e["level"] == "CRITICAL"),
        undelivered_unreviewed=_unrev,
        now=n,
    )
    _html_path = _html_out_path(n.date())
    # 🔴 `counts` 读到了但没有 defect 键 = **0**,不是 None(None 留给「没读到」)· 2026-09-23 日志里
    #    `pending_defect_n: None` 与卡面「缺陷清零」并排,读起来像没查成
    _counts = ledger.get("counts")
    res = {
        "date": n.date().isoformat(),
        "alert_keys": len(alerts),
        "alert_rows": sum(a["n"] for a in alerts),
        "error_rows": err_total,
        "errlog_new_faces": errlog_new_n,  # `#1025` · None = 读不到(不是 0)
        "rule_currency_red": rule_red,  # DEC-314 B-6 · 红格数 · None = 读不到
        "data_vitals_red": data_vitals_red,  # AUDIT-2026-10-30 T9 L1/L2 · 红项数 · None = 读不到
        "vendor_fail_red": vendor_fail_red,  # AUDIT-2026-10-30 T9 L3 · 红项数 · None = 读不到
        "undelivered": sum(u["n"] for u in undelivered),
        "mcp_tools_broken": mcp_probe.get("broken"),
        "pending_defect_n": int(_counts.get("defect", 0)) if _counts else None,
        "pending_unclassified_n": int(_counts.get("(未定类)", 0)) if _counts else None,
        "html_path": (
            str(_html_path.relative_to(ROOT)).replace("\\", "/") if _html_path.exists() else None
        ),
        "orphan_n": orphans.get("orphan_n"),
        "orphan_detector_alive": orphans.get("detector_alive"),
        "constants_bad": sum(1 for c in constants if c["status"] in BAD_CONST_STATUSES),
        "tier_conflicts": len(tier_conflicts),
        "stub_missing": len(stub_drift.get("missing") or []),
        "stub_mismatch": len(stub_drift.get("mismatch") or []),
        "pool_protected": pool["protected"],
        "pool_filler": pool["filler"],
        "issues_suspected_fixed": len(issues.get("suspected_fixed") or []),
        "handoff_broken": len(handoff.get("broken") or []),
        "handoff_unaudited": len(handoff.get("unaudited") or []),
        "tier_downgrades": len(downgrades),
        "chain_failed": len((chain or {}).get("failed") or []),
        "chain_stale": len((chain or {}).get("stale") or []),
        "monthly_missing": sum(
            1 for i in (monthly or {}).get("items", []) if not i["ok"] and not i["legacy_gap"]
        ),
        "urgency": urgency,
        "pushed": pushed,
    }
    logger.info(f"ops_digest · {res}")
    return res


_DIGEST_MAX_LINES_PER_CARD = 60
_DIGEST_MAX_CHARS_PER_CARD = 3600  # 4000 的安全边距:脱敏后长度可能变,标题 / 分卡头另占


def _chunk_lines(
    lines: list[str],
    *,
    max_lines: int = _DIGEST_MAX_LINES_PER_CARD,
    max_chars: int = _DIGEST_MAX_CHARS_PER_CARD,
) -> list[list[str]]:
    """把日报正文按「行数 ∧ 字符数」切成若干张卡的正文 · 纯函数 · 顺序不变、有内容的行一行不丢.

    单行超过 `max_chars` 的行单独成卡(不再往里切 —— 切行会把一条告警拆成两半);
    空行 / 纯空白行剥掉(飞书卡载荷拒收它们 · 2026-09-20 整卡因此没送出)。
    """
    parts: list[list[str]] = []
    cur: list[str] = []
    cur_len = 0
    for raw in lines:
        s = str(raw)
        if not s.strip():
            continue
        if cur and (len(cur) >= max_lines or cur_len + len(s) + 1 > max_chars):
            parts.append(cur)
            cur, cur_len = [], 0
        cur.append(s)
        cur_len += len(s) + 1
    if cur:
        parts.append(cur)
    return parts


def _html_out_path(day: date_type) -> Path:
    from src.fetch.ops_digest_html import OUT_DIR

    return OUT_DIR / f"ops-digest-{day.isoformat()}.html"


_DIGEST_GUIDANCE = [
    "**本卡 = 唯一运维载体**(DEC-171 决议 7)· P0 CRITICAL 仍即时单推,不等本卡",
    "🔁 标记 = 同一告警当日重复 ≥3 次 —— 先看它是**真阳性没人处置**还是**该收敛**",
    "合并的是载体不是信息:运维族照样列「报了几次 + 最后一条正文」;业务卡只记投递账(本体当天已单推)",
]
_DIGEST_ACTION_BLOCK = (
    "⚡ 要追某一条 → Claude Code 施工会话输入「运维日报追溯:"
    "<alert_key> 近 7 天全部正文与投递状态」(读 alert_history · 运维不进投研 Project)"
)

#: 摘要卡「已在路上」的三态 —— queued_* 由 `feishu_retry` 接力,卡终会到,附件照发
_CARD_ON_ITS_WAY = ("sent", "queued_transient", "queued_breaker_open")


def _push(
    day: date_type,
    lines: list[str],
    urgency: str,
    *,
    alerts: list[dict[str, Any]] | None = None,
    err_total: int = 0,
    n_critical: int = 0,
    undelivered_unreviewed: int = 0,
    now: datetime | None = None,
) -> bool:
    """推日报 · 2026-09-23 起 = **一张摘要卡 + 一份 HTML 附件**;附件任一步失败 ⇒ 回落 09-19 分卡.

    ① 渲染 HTML 并落盘 `var/ops_digest/ops-digest-<日>.html`(本机永远可达);
    ② **先上传拿 file_key** —— 拿不到就不推摘要卡(摘要卡说「全文在附件」,附件没到就是截断);
    ③ 推摘要卡(key `ops_digest:<日>` · 与 09-19 之前同 key · 台账连续);
    ④ 发文件消息(单聊 + 群镜像 · 与卡同面);
    ⑤ ②③④ 任一步失败 ⇒ `_push_chunked`(09-19 分卡 · key `ops_digest:<日>:i` · 一行不丢)。
    历史两处治本(§2.A 2026-08-21)照旧:走 `send_card_with_history` 落台账;`priority` 恒 normal。
    """
    try:
        from src.feishu.alerts import send_card_with_history
        from src.feishu.attach import send_file_key, upload_file
        from src.feishu.cards import CardPayload
        from src.fetch.ops_digest_html import render_html, summary_card_lines, write_html

        n = now or now_cn()
        html_path: Path | None = None
        file_key: str | None = None
        try:
            html_text = render_html(
                day=day,
                lines=lines,
                urgency=urgency,
                generated_at=n,
                alerts=alerts,
                err_total=err_total,
                n_critical=n_critical,
                undelivered_unreviewed=undelivered_unreviewed,
                repeat_n=REPEAT_NOISE_N,
                window_hours=WINDOW_HOURS,
            )
            html_path = write_html(html_text, day)
            # 🔴 DEC-287 G-1:运维日报 = 第 ③ 档「只进文件 / 日报(Claude 每周读 · B-2)」⇒ HTML 照落盘、
            #    摘要卡照落 `alert_history`(routed_file),**不上传附件、不推飞书**;档位改回 phone 时本分支自动不走。
            from src.feishu.tiers import FILE as _FILE
            from src.feishu.tiers import tier_for as _tier_for

            if _tier_for(f"ops_digest:{day.isoformat()}") == _FILE:
                try:
                    rel_f = str(html_path.relative_to(ROOT)).replace("\\", "/")
                except ValueError:
                    rel_f = str(html_path)
                st = send_card_with_history(
                    CardPayload(
                        template="D",
                        urgency="urgent" if urgency == "urgent" else "normal",
                        title=f"🧰 运维日报 · {day}"[:200],
                        info_lines=summary_card_lines(
                            lines=lines, alerts=alerts, html_rel_path=rel_f, repeat_n=REPEAT_NOISE_N
                        ),
                        guidance=_DIGEST_GUIDANCE,
                        project_action_block=_DIGEST_ACTION_BLOCK,
                        priority="normal",
                    ),
                    f"ops_digest:{day.isoformat()}",
                )
                logger.info(f"ops_digest · 第 ③ 档(只进文件)· 台账 {st} · {rel_f}")
                from src.feishu.tiers import delivered_ok as _ok

                return _ok(st)
            file_key = upload_file(html_path)
        except Exception as e:  # noqa: BLE001 · HTML 侧任何失败都不许毁日报 ⇒ 回落分卡
            logger.warning(
                f"ops_digest · HTML 渲染/落盘/上传失败 · 回落分卡 · {type(e).__name__}: {str(e)[:150]}"
            )
            file_key = None
        if html_path is not None and file_key:
            try:
                rel = str(html_path.relative_to(ROOT)).replace("\\", "/")
            except ValueError:
                rel = str(html_path)
            info = summary_card_lines(
                lines=lines, alerts=alerts, html_rel_path=rel, repeat_n=REPEAT_NOISE_N
            )
            status = send_card_with_history(
                CardPayload(
                    template="D",
                    urgency="urgent" if urgency == "urgent" else "normal",
                    title=f"🧰 运维日报 · {day}"[:200],
                    info_lines=info,
                    guidance=_DIGEST_GUIDANCE,
                    project_action_block=_DIGEST_ACTION_BLOCK,
                    priority="normal",
                ),
                f"ops_digest:{day.isoformat()}",
            )
            if status in _CARD_ON_ITS_WAY:
                if send_file_key(file_key, idempotency_uuid=f"ops-digest-{day.isoformat()}"):
                    logger.info(f"ops_digest · 摘要卡 {status} + HTML 附件已发 · {rel}")
                    return status == "sent"
                logger.warning("ops_digest · HTML 文件消息没发出 · 回落分卡补送全文(摘要卡已推)")
                return _push_chunked(
                    day, lines, urgency, note="HTML 附件本次没送出,回落分卡补送全文"
                )
            logger.warning(f"ops_digest · 摘要卡未送出({status})· 回落分卡")
        return _push_chunked(day, lines, urgency, note="HTML 附件本次没送出,回落分卡")
    except Exception as e:  # noqa: BLE001
        logger.error(f"ops_digest · 推卡失败 · {type(e).__name__}: {str(e)[:150]}")
        return False


def _push_chunked(day: date_type, lines: list[str], urgency: str, *, note: str = "") -> bool:
    """09-19 分卡路径(HTML 附件失败时的回落 · 一行不丢):标题带 `(i/n)`、alert_key 带 `:i`."""
    try:
        from src.feishu.alerts import send_card_with_history
        from src.feishu.cards import CardPayload

        parts = _chunk_lines(lines) or [["今日无运维事件(如实)"]]
        n_parts = len(parts)
        all_sent = True
        for i, part in enumerate(parts, start=1):
            suffix = f"({i}/{n_parts})" if n_parts > 1 else ""
            if n_parts > 1:
                head = [
                    f"📄 同一份日报分 {n_parts} 张送 · 本张 {i}/{n_parts}(不是截断)"
                    + (f" · {note}" if note else "")
                ]
            else:
                head = [f"📄 {note}"] if note else []
            status = send_card_with_history(
                CardPayload(
                    template="D",
                    urgency="urgent" if urgency == "urgent" else "normal",
                    title=f"🧰 运维日报 · {day}{suffix}"[:200],
                    info_lines=head + part,
                    guidance=_DIGEST_GUIDANCE,
                    project_action_block=_DIGEST_ACTION_BLOCK,
                    priority="normal",
                ),
                f"ops_digest:{day.isoformat()}" + (f":{i}" if n_parts > 1 else ""),
            )
            all_sent = all_sent and status == "sent"
        return all_sent
    except Exception as e:  # noqa: BLE001
        logger.error(f"ops_digest · 分卡推送失败 · {type(e).__name__}: {str(e)[:150]}")
        return False


#: 净值快照(`nav_eod_snapshot` 22:52)这一轮落库最多等多久 / 多久看一次(工单 2026-11-24 第二轮 R13 · 净值快照本身秒级)
NAV_WAIT_MAX_S = 600
NAV_POLL_S = 15
#: 重出那一版件头那一句(`{hm}` = 重出时刻)
NAV_REBUILT_NOTE = "🔁 {hm} 净值快照落库后重出(18:20 那一版的回撤是上一交易日的数 · 这一版是当天的)"


def wait_nav_snapshot(
    d: date_type,
    *,
    max_s: float = NAV_WAIT_MAX_S,
    poll_s: float = NAV_POLL_S,
    sleep: Any = None,
    clock: Any = None,
) -> bool:
    """等净值快照这一轮落库:`nav_eod_snapshot` 有 main 账户 `d` 这一天的行 ⇒ True;等满 `max_s` 还没有 ⇒ False(不重出).

    看的是表里有没有当天那一行(不是回执):段前最后交易日净值快照由 20:22 `break_eve` 先跑(调原函数 · 不经作业包装),
    那一晚它不留回执,行照样在。"""
    import time as _time

    sleep = sleep or _time.sleep
    clock = clock or _time.monotonic
    deadline = clock() + max_s
    while True:
        with db_session() as conn:
            row = conn.execute(
                "SELECT 1 AS ok FROM nav_eod_snapshot WHERE account_id = 'main' AND snapshot_date = %s LIMIT 1",
                (d,),
            ).fetchone()
        if row:
            return True
        if clock() >= deadline:
            return False
        sleep(poll_s)


def rebuild_invest_readings_after_nav(
    d: date_type | None = None,
    *,
    wait: Any = None,
    out_dir: Path | None = None,
) -> dict[str, Any]:
    """净值快照当天这一轮落库之后,重出一次当天的投资读数件(工单 2026-11-24 第二轮 R13-a · 同一个组行写件函数 · 同一套行).

    18:20 运维日报写的那一版回撤读 `nav_eod_snapshot` 最新一行,而净值快照 22:52 才跑 ⇒ 读到的永远是上一个交易日(那一行带 ⚠️ ·
    R13-b);这里在快照落库后用同一个 `write_invest_readings_file` 覆盖当天这份,件头加一句「22:5x 净值快照落库后重出」。
    净值快照失败 / 没跑(等满 `NAV_WAIT_MAX_S` 表里没有当天行)⇒ 不重出,18:20 那一版留着(返 `skipped_reason`)。
    `wait` / `out_dir` 给用例注入。
    """
    from src.core.time_utils import today_cn
    from src.db.job_receipts import note_receipt

    d = d or today_cn()
    landed = (wait or wait_nav_snapshot)(d)
    if not landed:
        return {
            "rebuilt": False,
            "skipped_reason": "nav_snapshot_not_landed",
            "date": d.isoformat(),
        }
    try:
        hedge = read_hedge_triggers()
    except Exception as e:  # noqa: BLE001 · 与 18:20 同一套降级:该段缺 ⇒ 不印,不毁整份
        logger.warning(f"invest_readings_after_nav · hedge_triggers 读取失败 · {e}")
        hedge = None
    try:
        idle_cash = read_idle_cash()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"invest_readings_after_nav · idle_cash 读取失败 · {e}")
        idle_cash = None
    path, _urgent, _streak = write_invest_readings_file(
        d,
        hedge,
        idle_cash,
        header_note=NAV_REBUILT_NOTE.format(hm=now_cn().strftime("%H:%M")),
        out_dir=out_dir,
    )
    note_receipt(
        rows_written=1 if path else 0,
        covers_date=d,
        source="var/outputs/invest_readings-<日>.md ← nav_eod_snapshot(当天行)· ops_digest.write_invest_readings_file",
    )
    if not path:
        return {
            "rebuilt": False,
            "error": "投资读数件重出写失败(见 ops_digest_desk 日志)",
            "date": d.isoformat(),
        }
    return {
        "rebuilt": True,
        "path": path,
        "date": d.isoformat(),
        "drawdown_date": (hedge or {}).get("drawdown_date"),
    }


@scheduled_job(
    trigger="cron",
    operation="invest_readings_after_nav",
    trading_day_only=True,
    hour=22,
    minute=54,
    day_of_week="mon-fri",
)
def job_invest_readings_after_nav() -> dict[str, Any]:
    """每交易日 22:54 · 守投资读数件(`var/outputs/invest_readings-<日>.md`)回撤那一行的「当天」:净值快照 22:52 落库后重出当天这份
    (18:20 那一版回撤是上一交易日 · 庭段 A 夜里读它写账户回撤格 · 第二轮 R13)· 净值快照没落 ⇒ 不重出 · 0 LLM."""
    return rebuild_invest_readings_after_nav()


@scheduled_job(trigger="cron", operation="ops_digest", hour=18, minute=20)
def job_ops_digest() -> dict[str, Any]:
    """北京 18:20 · 日度运维汇总卡(**含周末** —— 运维事故不挑交易日).

    18:20 的理由:早于 20:08 证据包 / 00:01 夜链 —— 运维问题要在当晚决策链开工**之前**摆到桌上。
    """
    return run_ops_digest()


__all__ = [
    "compare_final_prices",
    "final_four_prices",
    "read_final_price_drift",
    "read_alerts",
    "read_constants",
    "read_pending_ledger",
    "read_quota_pools",
    "read_errors",
    "read_handoff_check",
    "read_monthly_actions",
    "read_undelivered",
    "read_undelivered_ids",
    "read_undelivered_log",
    "undelivered_log_only",
    "render_digest",
    "run_ops_digest",
    "invest_rotation_lines",
    "rebuild_invest_readings_after_nav",
    "wait_nav_snapshot",
    "write_invest_readings_file",
]
