"""P0 即时手机卡(DEC-287 G-1 第 ① 档「P0」· D.11 · 2026-10-14 总控定)—— 运维日报改「只进文件」之后,真要人立刻动的那几类不能跟着进文件.

⚠️ DEC-287 G-1 钦定 · 重大变更需用户当场拍板 · 详见 docs/decisions/DEC-287-*.md §1 G
每 30 分钟扫一遍(24/7 · 0-LLM · 只读),命中即推一张 `p0_now:<类>:<北京日>`,**每类同日只推一次**(台账有同 key 行就不推)。
卡面固定三行:**是什么 · 读数 · 要你做什么**。走 `_safe_send` 落 `alert_history`(sent);`p0_now` 在 `_NEVER_DIGEST_PREFIXES`。

| 类 `cls` | 判据(全部读现成仪器 · 不另造口径) | 要用户做什么 |
|---|---|---|
| `critical` | `errors.db` 北京当日 CRITICAL ≥1 条(读法 = `ops_digest.read_errors`) | 看最新一条;进开发会话处置 |
| `quota` | iFinD 服务器六池任一 ≥80%(`ops_digest.read_quota_pools`)· 问财周池 ≥80%(`ifind_wc_call_daily` ÷ 15,000)· Claude 额度触顶已登记停摆(`ops_pause` `declared_by='quota_parser'` 生效中) | 减量 / 换周 / 等重置;额度触顶时夜链补跑等窗口结束 |
| `floor` | 交易日:当日权益 ≤ −5%(`quick_check.DAY_STOP_PCT`)或本周停手已触发(`desk_floors.week_stop_active` · −12%) | 停新开仓、不加仓(快核按实时权益在拦 · 回到线内即恢复并推「停手线回到线内」卡 · 放开后又越线由读数作业推「停手线再次触及」卡 · 本卡同日只推一次 · DEC-314 A-4 · DEC-320 F)· 看持仓剧本要不要减 |
| `drift` | scheduler 源码新于进程启动(`job_registration_drift` 两个读口)· MCP 源码新于最早 MCP 进程(`mcp_version_drift` 两个读口)—— **只比时刻、不打日志**(别让本扫描自己往 errors.db 写 CRITICAL 再触发 `critical` 类) | scheduler:`pm2 restart`(窗外);MCP:完全退出 Claude 桌面应用再开 |
| `undelivered` | 手机档卡今日 `failed_*` ≥1(按 `tiers.tier_for` 判档 · 不含本类自己)或 `undelivered.db` 有未复核未送达行(D.12 M1)· ⚠️ 主线几何 `entry_ref` 空不进 P0(归文件档 · W0 定) | 看飞书 / 网络 / 凭据 |
| `expiry` | 即将到期:Windows 更新暂停剩 ≤3 天(`host_ops_watch.read_windows_update_pause`) | 到期前续暂停或安排重启窗 |

🔑 **「Claude 额度 ≥80%」没有读数可读**(Max 套餐无用量接口 · 只有触顶后 `quota_parser` 的停摆登记)⇒ 本类只在触顶时响,如实写在卡面;
iFinD / 问财两池有服务器真值,按 ≥80% 判。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import now_cn
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

KEY_PREFIX = "p0_now"
#: scan 能报的全部类(当日推过的类按这张表回查 · 加一类同步加这里)
CLASSES: tuple[str, ...] = ("critical", "quota", "floor", "drift", "undelivered", "expiry")
QUOTA_RED_PCT = 80.0
EXPIRY_DAYS = 3.0
_BJ = timezone(timedelta(hours=8))


@dataclass(frozen=True)
class P0:
    cls: str
    what: str
    reading: str
    todo: str


# ── 纯判据(每类一个 · 输入 = 读数字典 · 有正反测试)──────────────────────────
#: iFinD 配额烧穿的对账日志(`ifind_http._log_quota_reconciliation` · CRITICAL · 烧穿期间每进程每 30 分钟一条 · 设计内)
QUOTA_BURN_MARK = "配额被服务器判定烧穿"


def judge_critical(errors: list[dict[str, Any]], *, quota_reported: bool = False) -> P0 | None:
    """`quota_reported` = 同一扫里 `quota` 类已响 ⇒ 不再把配额烧穿那几条 CRITICAL 算进来.

    🔴 2026-10-16 00:40 实证:烧穿后每进程每 30 分钟一条「配额被服务器判定烧穿」CRITICAL ⇒ 本类在 00:4x 推出
    「errors.db 今日 CRITICAL 2 条」—— 与 00:11 那张 `quota` 卡同一根因;而本类**每天只推一次**,于是设计内的
    烧穿日志先把当天名额占掉,当天之后若出一条真的新 CRITICAL(写列漂移 / 夜链断流)反倒不推了 = 掩盖真故障。
    `quota` 读不到(没响)时照旧算进来,宁多勿漏。
    """
    crit = [e for e in errors or [] if str(e.get("level")) == "CRITICAL"]
    if quota_reported:
        crit = [e for e in crit if QUOTA_BURN_MARK not in str(e.get("msg") or "")]
    if not crit:
        return None
    n = sum(int(e.get("n") or 1) for e in crit)
    top = crit[0]
    return P0(
        "critical",
        f"errors.db 今日 CRITICAL {n} 条",
        f"最多的一条:{top.get('logger')} · {str(top.get('msg') or '')[:80]}(×{top.get('n')})",
        "进开发会话看 logs/ 与 errors.db,按那条处置(它可能意味着今晚某段会用错数据或不跑)",
    )


def judge_quota(
    pools: dict[str, dict[str, Any]] | None,
    wencai_used: int | None,
    wencai_cap: int,
    pauses: list[dict[str, Any]] | None,
) -> P0 | None:
    bits: list[str] = []
    for name, p in (pools or {}).items():
        try:
            pct = float(p.get("pct") or 0)
        except (TypeError, ValueError):
            continue
        if pct >= QUOTA_RED_PCT:
            bits.append(f"iFinD {name} {pct:.0f}%")
    if wencai_used is not None and wencai_cap and wencai_used / wencai_cap * 100 >= QUOTA_RED_PCT:
        bits.append(f"问财周池 {wencai_used:,}/{wencai_cap:,}({wencai_used / wencai_cap:.0%})")
    claude = [p for p in pauses or [] if str(p.get("declared_by")) == "quota_parser"]
    if claude:
        bits.append(f"Claude 额度触顶 · 停摆至 {str(claude[0].get('paused_until'))[:16]}")
    if not bits:
        return None
    # 🔴 2026-10-30:标题原是固定一句「额度 ≥80% 或已触顶」⇒ 三种额度(iFinD 池 / 问财 / Claude)标题一模一样,
    #    10-28 19:05 iFinD QuotesDataStat 88% 被读成 Claude 周额度(监控底稿第 59 条「看读数行别看标题」就是为它立的)。
    #    标题直接点名第一项,要你做什么只印命中那几类的
    todo: list[str] = []
    if any(b.startswith(("iFinD", "问财")) for b in bits):
        todo.append("iFinD / 问财:今天别再加跑临时查询,池子周一重置")
    if claude:
        todo.append("Claude 触顶:夜链补跑等停摆窗结束(Run now 归你)")
    return P0(
        "quota",
        f"额度告急 · {bits[0]}" + (f" 等 {len(bits)} 项" if len(bits) > 1 else ""),
        " · ".join(bits),
        ";".join(todo),
    )


def judge_floor(
    day_pnl: float | None,
    week_stop: bool,
    *,
    day_stop: float,
    pending: list[dict[str, Any]] | None = None,
) -> P0 | None:
    """停手线 P0(纯函数)· `pending` = 触发时还在途的买入指令 [{code, name, shares, price, at, rotation}].

    10-26 实证:10:27 当日 N 触发,10:05 发的 688836 梯队买入卡(非换仓)仍在途、卡上没提它 ⇒ 你照卡下单
    就是停手线之后开新仓(快核只拦执行官新发的指令,拦不住已经在你手机上的卡);同时卡写「停新开仓」,
    而卖庭判要减的仓、钱换这只的换仓腿按 DEC-303 M1 不受停手线限制(同日 10:29 688506 换仓腿快核放行)。
    """
    hit_day = day_pnl is not None and day_pnl <= day_stop
    if not hit_day and not week_stop:
        return None
    parts = []
    if day_pnl is not None:
        parts.append(f"当日权益 {day_pnl:+.2%}(停手线 {day_stop:.0%})")
    if week_stop:
        parts.append("本周停手已触发(−12% · 有效档降一档 · 收盘碰到锁到周末)")

    def _one(x: dict[str, Any]) -> str:
        at = f"({x['at']} 发)" if x.get("at") else ""
        return f"{x.get('code')} {x.get('name') or ''} {x.get('shares') or '?'} 股 ≤{x.get('price') or '?'}{at}"

    stale = [x for x in pending or [] if not x.get("rotation")]
    rot = [x for x in pending or [] if x.get("rotation")]
    if stale:
        parts.append(
            "停手线前发的买入指令还挂着:"
            + "、".join(_one(x) for x in stale)
            + " ⇒ 不再成立(挂着的买单可成交那一拍重核新增敞口底线 · DEC-334)"
        )
    if rot:
        parts.append("换仓腿照常(卖出先成交才有钱):" + "、".join(_one(x) for x in rot))
    return P0(
        "floor",
        "停手线触发",
        " · ".join(parts),
        "停新开仓、不加仓(按实时权益 · 回到线内即恢复、届时推卡 · 快核已在拦 AI 买入与加仓 · DEC-314 A-4;卖庭判要减的仓、钱换这只的换仓腿不受限 · DEC-303 M1)"
        "· 看持仓剧本要不要减 · 有新指令执行官会发",
    )


#: 在途买入指令(与 `desk_floors._pending_buys` 同一口径:未作废〔被改挂取代 · 🔴 #1017 执行官撤回〕· 未否决 · 没有其后的成交回报)
_SQL_PENDING_BUYS = """
SELECT dd.code, COALESCE(s.name, '') AS name, dd.rotation_of, dd.created_at,
       dd.quick_check -> 'facts' ->> 'shares' AS shares, dd.quick_check -> 'facts' ->> 'ref_price' AS price
FROM desk_directives dd
JOIN decisions dv ON dv.decision_id = dd.decision_id AND dv.voided_at IS NULL
LEFT JOIN stocks s ON s.code = dd.code
WHERE dd.trade_date = %s AND COALESCE(dd.user_response, '') <> 'vetoed'
  AND dd.action IN ('buy','add','add_50','add_100','conditional_buy')
  AND NOT EXISTS (SELECT 1 FROM decisions f WHERE f.stock_code = dd.code
    AND f.decision_class = 'execution' AND f.actually_executed IS TRUE AND f.created_at >= dd.created_at)
ORDER BY dd.created_at
"""


def _bj(dt: datetime | None) -> datetime | None:
    """D.12 L4:印面一律北京时间 —— `fromtimestamp()` 给的是本机当地 naive 时刻(本机不在 +08)⇒ 先当本地再转 +08."""
    if dt is None:
        return None
    from src.core.time_utils import as_cn

    return as_cn(dt)


#: 🔴 已知重启窗(AUDIT-2026-10-29 A23):深夜部署后到 04:01 自动重启前的漂移是**设计内**的 —— 10-14 ~ 10-29 连推 15 天
#:   P0「进程在跑旧代码」,全是部署后 15~30 分钟、还在禁重启窗(00:00-04:00)里的那一段。窗内不许重启 ⇒ 这时报 P0
#:   要人做一件不许做的事。现判:漂移从「源码改动」算起,到**它最早被允许重启的时刻 + 宽限**为止都不算 P0,过了还漂才报。
#: scheduler:源码改动落在禁重启窗内 ⇒ 窗尾(`ensure_scheduler_up._RESTART_SENSITIVE_WINDOWS_BJ` · 单一真相);否则改动时刻本身。
#: MCP(要用户完全退出桌面应用再开 · 夜链 / 哨兵在跑时不许请):改动落在 00:00 ~ `MCP_RESTART_MORNING` 之间 ⇒ 当日早上那一刻
#:   (上午场 08:40 开场前);落在别的禁重启窗 ⇒ 窗尾;否则改动时刻本身。
#: 判据五件登记 `constant_registry:p0.DRIFT_GRACE_MIN`(宽限)· `p0.MCP_RESTART_MORNING`(MCP 晨间重启点)
DRIFT_GRACE_MIN = 45
MCP_RESTART_MORNING = (8, 30)


def _sensitive_windows() -> tuple[tuple[tuple[int, int], tuple[int, int], str], ...]:
    try:
        from scripts.ensure_scheduler_up import _RESTART_SENSITIVE_WINDOWS_BJ

        return _RESTART_SENSITIVE_WINDOWS_BJ
    except Exception:  # noqa: BLE001 · 读不到窗表 ⇒ 只用宽限(不放宽)
        return ()


def restart_release(src: datetime, *, mcp: bool = False) -> datetime:
    """这次源码改动**最早被允许重启**的时刻(北京 · 纯函数 · 窗表来自 ensure_scheduler_up)."""
    t = (src.hour, src.minute)
    if mcp and t < MCP_RESTART_MORNING:
        return src.replace(
            hour=MCP_RESTART_MORNING[0], minute=MCP_RESTART_MORNING[1], second=0, microsecond=0
        )
    for lo, hi, _when in _sensitive_windows():
        if lo <= t < hi:
            return src.replace(hour=hi[0], minute=hi[1], second=0, microsecond=0)
    return src


def judge_drift(
    sched_src: datetime | None,
    sched_start: datetime | None,
    mcp_src: datetime | None,
    mcp_earliest: datetime | None,
    *,
    now: datetime | None = None,
) -> P0 | None:
    """进程在跑旧代码 ⇒ P0。`now` 给了就扣掉已知重启窗(A23):改动最早可重启时刻 + `DRIFT_GRACE_MIN` 之前不报。"""
    sched_src, sched_start = _bj(sched_src), _bj(sched_start)
    mcp_src, mcp_earliest = _bj(mcp_src), _bj(mcp_earliest)
    now_bj = _bj(now)
    grace = timedelta(minutes=DRIFT_GRACE_MIN)
    if now_bj is not None and sched_src is not None and now_bj < restart_release(sched_src) + grace:
        sched_src = None  # 已知重启窗内(还不许重启 / 刚改完)⇒ 不算 P0
    if (
        now_bj is not None
        and mcp_src is not None
        and now_bj < restart_release(mcp_src, mcp=True) + grace
    ):
        mcp_src = None
    bits, todo = [], []
    if sched_src and sched_start and sched_src > sched_start:
        bits.append(
            f"scheduler 跑旧代码(北京 · 源码 {sched_src:%m-%d %H:%M} > 进程 {sched_start:%m-%d %H:%M})"
        )
        todo.append("窗外 `pm2 restart china-invest-scheduler`")
    if mcp_src and mcp_earliest and mcp_src > mcp_earliest:
        bits.append(
            f"MCP 跑旧代码(北京 · 源码 {mcp_src:%m-%d %H:%M} > 最早进程 {mcp_earliest:%m-%d %H:%M})"
        )
        todo.append("完全退出 Claude 桌面应用再开")
    if not bits:
        return None
    return P0("drift", "进程在跑旧代码", " · ".join(bits), " · ".join(todo))


#: 「重试队列里未复核的未送达行」怎么销(P0 卡「要你做什么」· 18:20 日报【未送达队列】段共用这一句)
#: 🔴 台账新发现(11-16):11-09 那张「关键窗内重启」提示卡重试 15 次耗尽后一直没人复核 ⇒ 本类连推 6 天,
#:    而卡正文只写「看飞书 / 网络 / 凭据」—— 没有一个字说「复核」是什么、怎么做、做完卡会不会停
UNDELIVERED_REVIEW_HOWTO = (
    "复核 = 读原文确认内容没丢、事实面已被别处覆盖,再标已复核:开 Code 会话说「复核未送达队列」,"
    "会话先 `uv run python scripts/review_undelivered.py --list` 读原文,核完用 "
    '`uv run python scripts/review_undelivered.py --mark <id> --note "<核实结论 ≥20 字>" --apply` 标掉;'
    "没标之前本卡每天都推,标完次日不再推"
)


def judge_undelivered(failed_phone: list[dict[str, Any]], queue: list[dict[str, Any]]) -> P0 | None:
    """手机档卡今日未送达(`alert_history` failed_*)或重试队列里有未复核的未送达行(红线 9 最后一道 · D.12 M1)."""
    nq = sum(int(q.get("n_unreviewed") or 0) for q in queue or [])
    if not failed_phone and not nq:
        return None
    bits = []
    todo = []
    if failed_phone:
        top = failed_phone[0]
        bits.append(
            f"手机档今日未送达 {len(failed_phone)} 张(最近:{str(top.get('title') or '')[:40]} · {top.get('delivery_status')})"
        )
        todo.append("看飞书 / 网络 / 凭据(logs/feishu-*.log)· 没送到的那张去面板或日报里找原文")
    if nq:
        # 点名是哪几条(id · 入队时刻 · 标题)—— 「1 条」不说是哪条,读的人只能去翻 SQLite
        named = [r for q in queue or [] for r in (q.get("unreviewed_rows") or [])][:3]
        who = (
            "(" + " ; ".join(f"#{r['id']} {r['at']} {str(r['title'])[:36]}" for r in named) + ")"
            if named
            else ""
        )
        bits.append(f"重试队列未送达未复核 {nq} 条{who}")
        todo.append(UNDELIVERED_REVIEW_HOWTO)
    return P0("undelivered", "手机档卡没送到", " · ".join(bits), " ;".join(todo))


def judge_expiry(win: dict[str, Any] | None) -> P0 | None:
    left = (win or {}).get("days_left")
    if left is None:
        return None
    try:
        left_f = float(left)
    except (TypeError, ValueError):
        return None
    if left_f > EXPIRY_DAYS:
        return None
    return P0(
        "expiry",
        "Windows 更新暂停即将到期",
        f"到期 {str((win or {}).get('expiry'))[:16]} · 剩 {left_f:.1f} 天",
        "到期前续暂停,或自己挑一个非交易时段让它重启(到期自动重启可能撞上夜链 / 盘中)",
    )


# ── 采集(I/O · 每类独立降级)──────────────────────────────────────────────
def _safe(name: str, fn: Any) -> Any:
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 · 一类读不到不毁其余几类
        logger.warning(f"p0_now · {name} 读取失败 · {type(e).__name__}: {e!s:.120}")
        return None


# rule:floors.new_exposure
def scan(now: datetime | None = None) -> list[P0]:
    n = now or now_cn()
    d = n.astimezone(_BJ).date()
    out: list[P0 | None] = []

    def _errors() -> list[dict[str, Any]]:
        from src.fetch.ops_digest import read_errors

        start = datetime.combine(d, datetime.min.time(), tzinfo=_BJ)
        return read_errors(start)[0]

    errors = _safe("errors", _errors) or []

    def _wencai() -> int:
        from src.db.pool import db_session
        from src.fetch.ops_digest_desk import wencai_week_used

        with db_session() as conn:
            rows = [
                dict(r) if isinstance(r, dict) else {"call_date": r[0], "n_calls": r[1]}
                for r in conn.execute(
                    "SELECT call_date, n_calls FROM ifind_wc_call_daily WHERE call_date >= %s",
                    (d - timedelta(days=d.weekday()),),
                ).fetchall()
            ]
        return wencai_week_used(rows, d)

    def _pools() -> dict[str, Any]:
        # D.12 L8 核过:`get_data_volume` 自身零消耗(2026-08-29 真调:调用前后六池全零变动 · `ifind_http.ths_get_data_volume`
        #   头注)⇒ 每 30 分钟不烧额度,不降频。评审干跑触发的 token 刷新是**新进程首调**(进程内 6 天缓存为空)——
        #   生产里本扫描跑在 scheduler 常驻进程内、与 ifind_eod / ifind_capflow 共用同一份缓存,不会每 30 分钟刷 token。
        from src.fetch.ops_digest import read_quota_pools

        pools = (read_quota_pools() or {}).get("pools") or {}
        # AUDIT-2026-10-30 T10 · 服务器六池读数每 30 分钟落一行(零配额 · 本来就在读)⇒ 日报【服务器 vs 台账】画外部用量曲线
        #   (此前服务器值只在 18:20 摆当前读数,没有历史;「系统外约 79M」无从按时段看)· 落盘失败只记日志不影响本扫描
        from src.fetch.ifind_pool_ledger import append_server_snapshot

        append_server_snapshot(pools)
        return pools

    def _pauses() -> list[dict[str, Any]]:
        from src.db.ops_pause import active_pauses

        return active_pauses()

    from src.fetch.ops_digest_desk import WENCAI_WEEKLY_CAP

    quota = judge_quota(
        _safe("pools", _pools),
        _safe("wencai", _wencai),
        WENCAI_WEEKLY_CAP,
        _safe("pauses", _pauses),
    )
    out.append(judge_critical(errors, quota_reported=quota is not None))
    out.append(quota)

    def _floor() -> P0 | None:
        from src.calendar import trade_calendar as tc

        if not tc._CALENDAR_IN_MEMORY:
            tc.load_calendar_into_memory([d.year])
        if not tc.is_trading_day(d):
            return None
        from psycopg.rows import dict_row

        from src.core.quick_check import DAY_STOP_PCT
        from src.db.accounts import account_equity
        from src.db.desk_floors import equity_baselines, pnl_vs, week_stop_active
        from src.db.pool import db_session

        with db_session() as conn:
            b = equity_baselines(conn, "main", d)
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(_SQL_PENDING_BUYS, (d,))
                pend = [
                    {
                        "code": r["code"],
                        "name": r["name"],
                        "shares": r["shares"],
                        "price": r["price"],
                        "at": (_bj(r["created_at"]) or r["created_at"]).strftime("%H:%M")
                        if r.get("created_at")
                        else None,
                        "rotation": bool(r.get("rotation_of")),
                    }
                    for r in cur.fetchall()
                ]
        eq = account_equity("main")
        return judge_floor(
            pnl_vs(b.get("prev_equity"), eq, b.get("flow_today") or 0.0),
            bool(week_stop_active(b, eq)),
            day_stop=DAY_STOP_PCT,
            pending=pend,
        )

    out.append(_safe("floor", _floor))

    def _drift() -> P0 | None:
        from src.scheduler import job_registration_drift as jrd
        from src.scheduler import mcp_version_drift as mvd

        s = jrd.newest_source_mtime()
        st = jrd.own_process_start()
        starts = mvd.mcp_process_starts()
        # 只算语法树真变了的模块(只改注释不用重启桌面应用 · 设计稿 E1)
        m = mvd.newest_semantic_source(min(starts)) if starts else mvd.newest_source_mtime()
        return judge_drift(
            s[0] if s else None,
            st,
            m[0] if m else None,
            min(starts) if starts else None,
            now=n,
        )

    out.append(_safe("drift", _drift))

    def _undelivered() -> P0 | None:
        from src.db.pool import db_session
        from src.feishu.tiers import PHONE, tier_for
        from src.fetch.ops_digest import read_undelivered

        with db_session() as conn:
            rows = [
                dict(r)
                if isinstance(r, dict)
                else dict(zip(("alert_key", "title", "delivery_status"), r, strict=False))
                for r in conn.execute(
                    "SELECT alert_key, title, delivery_status FROM alert_history "
                    "WHERE delivery_status LIKE 'failed%%' AND alert_key NOT LIKE %s "
                    "AND (created_at AT TIME ZONE 'Asia/Shanghai')::date = %s ORDER BY id DESC",
                    (f"{KEY_PREFIX}:undelivered%", d),
                ).fetchall()
            ]
        phone = [r for r in rows if tier_for(str(r.get("alert_key")), str(r.get("title"))) == PHONE]
        return judge_undelivered(phone, read_undelivered(datetime.combine(d, datetime.min.time())))

    out.append(_safe("undelivered", _undelivered))

    def _expiry() -> P0 | None:
        from src.fetch.host_ops_watch import read_windows_update_pause

        return judge_expiry(read_windows_update_pause())

    out.append(_safe("expiry", _expiry))
    return [x for x in out if x is not None]


def card(p: P0, d: date) -> Any:
    from src.feishu.cards import CardPayload

    return CardPayload(
        template="D",
        urgency="urgent",
        priority="urgent",
        title=f"🚨 P0 · {p.what} · {d}",
        info_lines=[f"是什么:{p.what}", f"读数:{p.reading}", f"要你做什么:{p.todo}"],
        guidance=["P0 即时卡 · 每类同日只推一次 · 明细在 18:20 运维日报(文件档)"],
        project_action_block="🚨 P0 即时卡(DEC-287 G-1 ① · 0-LLM 扫描 · 只报不动)",
    )


#: 当日推过、之后某一轮扫描已不再命中的 P0 类(`{北京日: [类]}` · 18:20 自检「恒红无人处置」读它):
#:   🔴 2026-11-02:`drift` 连 19 天被判恒红,而每天都是「合入 → 报旧代码 → 重启 → 消了」—— 天天有人处置
CLEARED_FILE = "p0_now_cleared.json"
CLEARED_KEEP_DAYS = 70


def _cleared_path() -> Any:
    from src.feishu.alerts import _state_dir

    return _state_dir() / CLEARED_FILE


def read_cleared() -> dict[str, list[str]]:
    """`{北京日 ISO: [类]}` · 读失败 / 没有 ⇒ {}(只影响「恒红」判读,不影响推卡)."""
    import json

    try:
        raw = json.loads(_cleared_path().read_text(encoding="utf-8"))
        return {str(k): [str(x) for x in v] for k, v in raw.items() if isinstance(v, list)}
    except Exception:  # noqa: BLE001
        return {}


def note_cleared(d: date, found: list[str], pushed_today: list[str]) -> list[str]:
    """当日推过而这一轮已不命中的类记一笔(幂等)· 返新记的类."""
    import json

    gone = sorted(set(pushed_today) - set(found))
    if not gone:
        return []
    data = read_cleared()
    have = set(data.get(d.isoformat(), []))
    new = [c for c in gone if c not in have]
    if not new:
        return []
    data[d.isoformat()] = sorted(have | set(new))
    floor = (d - timedelta(days=CLEARED_KEEP_DAYS)).isoformat()
    data = {k: v for k, v in data.items() if k >= floor}
    try:
        p = _cleared_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        tmp.replace(p)  # 写到一半被打断不留半截 JSON(半截 ⇒ 读回 {} ⇒ 丢 70 天记录)
    except OSError as e:
        logger.warning(f"p0_now · 已消记录写失败 · {e}")
        return []
    return new


def run_p0_now(now: datetime | None = None, *, push: bool = True) -> dict[str, Any]:
    n = now or now_cn()
    d = n.astimezone(_BJ).date()
    found = scan(n)
    res: dict[str, Any] = {"date": d.isoformat(), "found": [p.cls for p in found], "pushed": {}}
    if not push:
        return res
    from src.feishu.alerts import _safe_send
    from src.feishu.tiers import attempts_today

    for p in found:
        key = f"{KEY_PREFIX}:{p.cls}:{d.isoformat()}"
        # D.12 M2:只认**送达**才算推过;首推失败 ⇒ 当日用 `:r<n>` 新 key 重推(同 key 会被同日降频吞成 digest_only)
        ok, tries = attempts_today(key)
        if ok:
            res["pushed"][p.cls] = "already_today"
            continue
        res["pushed"][p.cls] = _safe_send(card(p, d), key if tries == 0 else f"{key}:r{tries + 1}")
    try:
        sent_today = [c for c in CLASSES if attempts_today(f"{KEY_PREFIX}:{c}:{d.isoformat()}")[0]]
        if cleared := note_cleared(d, res["found"], sent_today):
            res["cleared"] = cleared
    except Exception as e:  # noqa: BLE001 · 已消记录失败不影响推卡
        logger.warning(f"p0_now · 已消核对失败 · {type(e).__name__}: {e!s:.120}")
    logger.info(f"p0_now · {res}")
    return res


@scheduled_job(
    trigger="interval",
    operation="p0_now_scan",
    trading_day_only=False,
    minutes=30,
)
def job_p0_now_scan() -> dict[str, Any]:
    """每 30 分钟(24/7)· P0 即时手机卡扫描(DEC-287 G-1 ① · D.11)· 每类同日一张."""
    return run_p0_now()


__all__ = [
    "KEY_PREFIX",
    "P0",
    "card",
    "judge_critical",
    "judge_drift",
    "judge_expiry",
    "judge_floor",
    "judge_quota",
    "judge_undelivered",
    "job_p0_now_scan",
    "run_p0_now",
    "scan",
]
