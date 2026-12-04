"""供应商接口失败账(L3)· AUDIT-2026-10-30 T9 · 0-LLM

## 它治什么

`scheduled_job` 包装层的软失败检测 `_detect_soft_fail` 只看**返回 dict 顶层**的三种键(`*_failed=True` / `skipped_reason` 命中词 / 裸 `error`)。
真实失败形状更多:

* `tushare supplement_all` 返 `{"fail": 4, "tables": [{"table": "tdx_stock_daily", "status": "fail", ...}]}` —— `fail` 不是 `*_failed` 键,
  **slot=17 那班 `fail>0` 连续 13 个交易日 0 告警**(审计 T9 §三);
* 宏观 `result["macro"]["indicators"]["PMI"] = "fail"` —— 嵌套;`cn_pmi` 10-28 起天天失败,只在日志留一行 WARNING,
  30 日 `alert_history` 里 macro 类 0 条;
* tushare `top10_*` / `stk_managers` 超限 —— 每族 1 行 WARNING,日报全文第 1,714 行(共 1,941 行)。

本模块两个来源,**按 (日, 供应商, 接口, 来源) 记失败次数**进 `vendor_call_failure_daily`:

1. `job_result`:`registry.scheduled_job` 包装层把每个 job 的返回值**递归**扫一遍(任意层 `status ∈ {fail, failed, error}` ·
   `indicators.* = "fail"` 一类的值 · `fail` / `failed` / `n_fail` 计数键 · `fail` / `failed` / `fail_tables` 名单 / 映射),落账。
2. `tushare_log`:读当日 `logs/fetch-<日>.log` 里 tushare 接口失败行(`接口(xxx)频率超限 / 无权限` · `tushare macro … (cn_pmi) fail` ·
   `tushare <表> · <接口> fail`),**整日重算覆盖**(日志在机器本地时区 +11,按行内时间戳折成北京日)。
   不改任何 `tushare_*` 模块 —— 失败出口在日志里,读日志不碰调用方。

同一个失败可能在两个来源各出现一次 ⇒ 读方**按来源取最大,不求和**。

## 日报【接口失败账】(`render_digest_section`)

* 🔴 处置段:连续 ≥ 2 个交易日失败 / 失败类型是「频率(额度)超限 · 无接口权限」(不在设计内名单)—— 它们不是「偶发网络抖动」;
* ⚠️ 观察段:首日出现的其余失败;
* 设计内(`BY_DESIGN`)只摆一行不计红:恒红 = 没人看(审计 #5 的教训 · 铁律 38⑤)· 每条要写明为什么是设计内。
连续 ≥ 3 个交易日 ⇒ 自动转 `pending_work` 机器待办(`machine:vendor_fail_ledger`)。

## 判据无法区分的情况(如实)

* 只记**失败**不记成功次数 ⇒ 看不出失败率,只看得出「哪天哪个接口失败过」;连续天数按交易日历数(某个交易日没有失败行 = 当天没失败或 job 没跑,分不开);
* 递归扫描认的是**约定的失败形状**(status / 计数键 / 名单),一个 job 若用别的词表达失败(如 `{"ok": False}`)扫不到 ⇒ 新增失败形状要加到本模块并补用例;
* 日志读的是文本 WARNING / ERROR,措辞改了正则就失效 ⇒ 反向用例 `tests/unit/fetch/test_vendor_fail_ledger.py` 钉三种真实措辞。
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")

_BJ = timezone(timedelta(hours=8))
ROOT = Path(__file__).resolve().parents[2]

SOURCE_JOB = "job_result"
SOURCE_LOG = "tushare_log"

#: 在包装层里递归扫描的上限(防返回值巨大的 job 拖慢)
MAX_DEPTH = 6
MAX_NODES = 20_000
#: 连续几个交易日失败 ⇒ 日报红(处置段)/ 转待办
RED_STREAK_DAYS = 2
FILE_STREAK_DAYS = 3

_FAIL_STATUS = frozenset({"fail", "failed", "error"})
_COUNT_KEYS = frozenset({"fail", "failed", "n_fail", "fail_n", "failures", "fail_count"})
_LIST_KEYS = frozenset({"fail", "failed", "fail_tables", "failed_tables", "fail_list", "failures"})
_NAME_KEYS = ("table", "name", "api", "interface", "indicator", "op", "operation", "code")
_REASON_KEYS = ("reason", "error", "err", "msg", "message")
#: 值是「失败」字样时**不当接口名**的键(收尾 A ⑭ · 台账 #1437 / #1440 的真因):说明 / 状态 / 原因类的键装的是一句话,
#:   不是被调用的接口 —— `issue_verify` 返 `{"key": …, "note": "failed"}`(判据跑出来的说明)被记成接口 `note` 连续失败 ⇒
#:   这类键不记(真失败用 `status` 表达 · 顶层裸 `error` 归包装层 `_detect_soft_fail`)
_META_KEYS = frozenset(
    {
        "status",
        "state",
        "result",
        "note",
        "notes",
        "detail",
        "details",
        "why",
        "comment",
        "text",
        "summary",
        "title",
        "label",
        "description",
        "desc",
        "hint",
        *_REASON_KEYS,
    }
)

#: 设计内的失败(只摆一行 · 不计红 · 不转待办)· 每条必须写为什么 —— 写不出理由就不该在这里
BY_DESIGN: dict[tuple[str, str], str] = {
    ("tushare", "rt_min"): (
        "应急口 rt_min 每天仅 10 次 / 每小时 1 次(`quote_emergency` 头注 · 10-16 实测)· iFinD 行情池烧穿期间每 5 分钟试一次必超限"
    ),
    # 台账 #1344(2026-11-26):逐票现抓的批量作业,零星几只超时不是「接口连续失败」(本账只记失败条数、看不出失败率 · 见模块头)
    ("other", "fetch_hot_rank_em(未归因 fail 计数)"): (
        "东财人气榜逐票现抓约 320 只 · 每天零星几只超时是常态(11-23 ~ 11-25:1 / 1 / 4 只失败 · 当天写入 330 ~ 363 行)"
        "· 整批取不到另记一条 hot_rank_em_daily 失败(作业回执 status=fail · 不在设计内)· 行数另由数据完整性检查守"
    ),
}

_RATE_RE = re.compile(r"频率超限|每分钟|每小时|次/天|次/小时|rate limit|too many", re.I)
_PERM_RE = re.compile(r"没有接口访问权限|无权限|权限不足|permission", re.I)


def classify_kind(text: str) -> str:
    if _RATE_RE.search(text or ""):
        return "rate_limit"
    if _PERM_RE.search(text or ""):
        return "no_permission"
    return "other"


def vendor_of(operation: str, interface: str = "", reason: str = "") -> str:
    """失败归哪家供应商:任务名 / 接口名 / 原因文本里点名的那家 · 认不出 = other."""
    text = f"{operation} {interface} {reason}".lower()
    if "tushare" in text or "tushare.pro" in text or "抱歉" in reason:
        return "tushare"
    if "ifind" in text or "同花顺" in text or "-4302" in text:
        return "ifind"
    if "akshare" in text:
        return "akshare"
    if "eastmoney" in text or "东财" in text:
        return "eastmoney"
    return "other"


# ════════════════════════════════════════════════════════════════
# ① 递归扫描 job 返回值(纯函数)
# ════════════════════════════════════════════════════════════════


def extract_failures(operation: str, result: Any) -> list[dict[str, Any]]:
    """递归扫 job 返回值 → `[{vendor, interface, n, kind, error}]` · 无失败返 [].

    认四种形状(见模块头):`status` 失败值 · 值为 fail 字样的映射项 · 失败名单 / 映射 · 计数键(明细对不上计数时补「未归因」余数)."""
    out: list[dict[str, Any]] = []
    budget = [MAX_NODES]

    def rec(interface: str, n: int, reason: str) -> None:
        out.append(
            {
                "vendor": vendor_of(operation, interface, reason),
                "interface": (interface or operation)[:80],
                "n": n,
                "kind": classify_kind(reason),
                "error": (reason or "")[:300],
            }
        )

    def walk(node: Any, depth: int, key_hint: str) -> int:
        """返回在本节点之下找到的失败条数(用来和计数键对账)."""
        if depth > MAX_DEPTH or budget[0] <= 0:
            return 0
        budget[0] -= 1
        found = 0
        if isinstance(node, dict):
            st = node.get("status")
            if isinstance(st, str) and st.lower() in _FAIL_STATUS:
                name = next(
                    (str(node[k]) for k in _NAME_KEYS if node.get(k)), key_hint or operation
                )
                reason = next((str(node[k]) for k in _REASON_KEYS if node.get(k)), "")
                rec(name, 1, reason)
                found += 1
            count_total = 0
            child_found = 0
            for k, v in node.items():
                if not isinstance(k, str):
                    continue
                kl = k.lower()
                if isinstance(v, str) and v.lower() in _FAIL_STATUS:
                    if kl in ("status", "state", "result"):
                        continue  # 状态键上面已按 `status` 认过(state / result 不是接口名)
                    if kl in _META_KEYS:
                        continue  # 收尾 A ⑭:说明 / 原因类键装的是一句话,不是被调用的接口 ⇒ 不记(真失败要用 status 表达)
                    rec(k, 1, "")
                    child_found += 1
                    continue
                if kl in _COUNT_KEYS and isinstance(v, int) and not isinstance(v, bool) and v > 0:
                    count_total += v
                    continue
                if kl in _LIST_KEYS and isinstance(v, (list, tuple, set)) and v:
                    for it in v:
                        if isinstance(it, str):
                            rec(it, 1, "")
                            child_found += 1
                        elif isinstance(it, dict):
                            child_found += walk(it, depth + 1, k)
                    continue
                if kl in _LIST_KEYS and isinstance(v, dict) and v:
                    for ik, iv in v.items():
                        rec(str(ik), 1, str(iv) if not isinstance(iv, (dict, list)) else "")
                        child_found += 1
                    continue
                if isinstance(v, (dict, list, tuple)):
                    child_found += walk(v, depth + 1, k)
            if count_total > child_found:
                rec(f"{key_hint or operation}(未归因 fail 计数)", count_total - child_found, "")
                child_found = count_total
            found += child_found
        elif isinstance(node, (list, tuple)):
            for it in node:
                if isinstance(it, (dict, list, tuple)):
                    found += walk(it, depth + 1, key_hint)
        return found

    try:
        walk(result, 0, "")
    except Exception as e:  # noqa: BLE001 · 扫描器自己的故障不许拖 job
        logger.warning(
            f"vendor_fail_ledger · 递归扫描失败 · {operation} · {type(e).__name__}: {e!s:.100}"
        )
    # 同一 (vendor, interface) 合并次数
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for f in out:
        k = (f["vendor"], f["interface"])
        m = merged.setdefault(k, {**f, "n": 0})
        m["n"] += f["n"]
        if m["kind"] == "other" and f["kind"] != "other":
            m["kind"] = f["kind"]
        if not m["error"] and f["error"]:
            m["error"] = f["error"]
    return list(merged.values())


_UPSERT_JOB = """
INSERT INTO vendor_call_failure_daily
  (call_date, vendor, interface, source, n_fail, kind, jobs, first_at, last_at, last_error)
VALUES (%s, %s, %s, 'job_result', %s, %s, %s, now(), now(), %s)
ON CONFLICT (call_date, vendor, interface, source) DO UPDATE SET
  n_fail = vendor_call_failure_daily.n_fail + EXCLUDED.n_fail,
  kind = CASE WHEN EXCLUDED.kind <> 'other' THEN EXCLUDED.kind ELSE vendor_call_failure_daily.kind END,
  jobs = CASE WHEN position(EXCLUDED.jobs in coalesce(vendor_call_failure_daily.jobs, '')) > 0
              THEN vendor_call_failure_daily.jobs
              ELSE left(coalesce(vendor_call_failure_daily.jobs || ',', '') || EXCLUDED.jobs, 200) END,
  last_at = now(),
  last_error = coalesce(EXCLUDED.last_error, vendor_call_failure_daily.last_error)
"""


def record_job_result(operation: str, result: Any, *, day: date | None = None) -> int:
    """`scheduled_job` 包装层调用:扫返回值 → 有失败才落账(无失败零 DB 开销)· 返回落账条数."""
    if not isinstance(result, (dict, list, tuple)):
        return 0
    fails = extract_failures(operation, result)
    if not fails:
        return 0
    from src.core.time_utils import today_cn
    from src.db.pool import db_session

    d = day or today_cn()
    with db_session() as conn:
        for f in fails:
            conn.execute(
                _UPSERT_JOB,
                (d, f["vendor"], f["interface"], f["n"], f["kind"], operation, f["error"] or None),
            )
    return len(fails)


# ════════════════════════════════════════════════════════════════
# ② tushare 日志读取
# ════════════════════════════════════════════════════════════════

_LINE_TS = re.compile(
    r"^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})(?:\.\d+)? ([+-])(\d{2})(\d{2}) \| (\w+)\s*\|"
)
_RE_IFACE = re.compile(r"接口\((?P<api>[A-Za-z0-9_]+)\)")
_RE_MACRO = re.compile(r"tushare macro (?P<ind>\w+) \((?P<api>\w+)\) fail")
_RE_TABLE_API = re.compile(r"tushare (?P<tab>\w+) · (?P<api>\w+) fail")
_RE_UNEXPECTED = re.compile(r"tushare supplement · (?P<tab>\w+) unexpected")
#: `tushare earnings_forecast · ann_date=20261024 fail · ReadTimeout` · `tushare tdx_stock_daily (bak_daily) · 0 rows @ ...`:记到表名(10-28 夜 123 行真超时曾全落「未解析接口」)
_RE_TABLE_ONLY = re.compile(r"tushare (?P<tab>[a-z][a-z0-9_]+) (?:\([a-z0-9_]+\) )?· ")
_FAIL_WORDS = ("fail", "失败", "频率超限", "权限", "抱歉")


def _bj_date_of(line: str) -> tuple[date | None, str | None]:
    m = _LINE_TS.match(line)
    if not m:
        return None, None
    sign = 1 if m.group(3) == "+" else -1
    off = timezone(sign * timedelta(hours=int(m.group(4)), minutes=int(m.group(5))))
    try:
        dt = datetime.strptime(f"{m.group(1)} {m.group(2)}", "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=off
        )
    except ValueError:
        return None, None
    return dt.astimezone(_BJ).date(), m.group(6)


def parse_tushare_log_failures(lines: list[str], day: date) -> dict[str, dict[str, Any]]:
    """日志行 → `{接口: {n, kind, error}}`(只收北京日 = `day` 的 WARNING / ERROR · 且含 tushare 与失败字样)· 纯函数."""
    out: dict[str, dict[str, Any]] = {}
    for ln in lines:
        d, level = _bj_date_of(ln)
        if d != day or level not in ("WARNING", "ERROR", "CRITICAL"):
            continue
        low = ln.lower()
        if ("tushare" not in low and "抱歉" not in ln) or not any(w in ln for w in _FAIL_WORDS):
            continue
        api: str | None = None
        for rx, g in (
            (_RE_MACRO, "api"),
            (_RE_TABLE_API, "api"),
            (_RE_UNEXPECTED, "tab"),
            (_RE_IFACE, "api"),
            (_RE_TABLE_ONLY, "tab"),
        ):
            m = rx.search(ln)
            if m:
                api = m.group(g)
                break
        if api is None:
            # 🔴 iFinD 烧穿日志常带「退 tushare」字样(10-28 ~ 30 约 276 行)⇒ 没解析出 tushare 接口又沾 iFinD 的行不算 tushare 失败
            if "tushare" not in low or "ifind" in low or "-4302" in low:
                continue
            api = "(未解析接口)"
        rec = out.setdefault(api, {"n": 0, "kind": "other", "error": ""})
        rec["n"] += 1
        k = classify_kind(ln)
        if rec["kind"] == "other" and k != "other":
            rec["kind"] = k
        if not rec["error"]:
            rec["error"] = ln.split("|", 3)[-1].strip()[:300]
    return out


def read_log_lines(day: date, log_dir: Path | None = None) -> list[str]:
    """北京日 `day` 对应的日志行:机器本地时区 +11 ⇒ 北京日跨两个文件(`fetch-<day>` 与 `fetch-<day+1>`)· 缺文件跳过."""
    base = log_dir or (ROOT / "logs")
    lines: list[str] = []
    for d in (day, day + timedelta(days=1)):
        p = base / f"fetch-{d:%Y%m%d}.log"
        if p.exists():
            try:
                lines.extend(p.read_text(encoding="utf-8", errors="replace").splitlines())
            except OSError as e:
                logger.warning(f"vendor_fail_ledger · 读日志失败 {p.name} · {e!s:.80}")
    return lines


_UPSERT_LOG = """
INSERT INTO vendor_call_failure_daily
  (call_date, vendor, interface, source, n_fail, kind, jobs, first_at, last_at, last_error)
VALUES (%s, 'tushare', %s, 'tushare_log', %s, %s, 'logs/fetch', now(), now(), %s)
ON CONFLICT (call_date, vendor, interface, source) DO UPDATE SET
  n_fail = EXCLUDED.n_fail, kind = EXCLUDED.kind, last_at = now(), last_error = EXCLUDED.last_error
"""


def record_tushare_log_failures(
    day: date | None = None, *, log_dir: Path | None = None
) -> dict[str, Any]:
    """读当日日志里 tushare 接口失败 → 整日重算覆盖落账 · 回执 `{day, interfaces, lines_scanned}`."""
    from src.core.time_utils import today_cn
    from src.db.pool import db_session

    d = day or today_cn()
    lines = read_log_lines(d, log_dir)
    fails = parse_tushare_log_failures(lines, d)
    with db_session() as conn:
        for api, rec in fails.items():
            conn.execute(_UPSERT_LOG, (d, api, rec["n"], rec["kind"], rec["error"] or None))
    return {"day": d.isoformat(), "interfaces": len(fails), "lines_scanned": len(lines)}


# ════════════════════════════════════════════════════════════════
# ③ 日报段 + 转待办
# ════════════════════════════════════════════════════════════════


def _td_prev(d: date) -> date:
    from src.calendar import trade_calendar as tc

    try:
        if not tc._CALENDAR_IN_MEMORY:
            tc.load_calendar_into_memory([d.year, d.year - 1])
        return tc.prev_trading_day(d)
    except Exception:  # noqa: BLE001 · 日历读不到 ⇒ 周历
        x = d - timedelta(days=1)
        while x.weekday() >= 5:
            x -= timedelta(days=1)
        return x


def load_daily(
    conn: Any, upto: date, days_back: int = 14
) -> dict[tuple[str, str], dict[date, dict[str, Any]]]:
    """`{(vendor, interface): {日: {n, kind, jobs, error, last_at}}}` · 同日多来源取最大不求和."""
    rows = conn.execute(
        "SELECT call_date, vendor, interface, source, n_fail, kind, jobs, last_error, last_at "
        "FROM vendor_call_failure_daily WHERE call_date <= %s::date AND call_date >= %s::date - %s",
        (upto, upto, days_back),
    ).fetchall()
    out: dict[tuple[str, str], dict[date, dict[str, Any]]] = {}
    for r in rows:
        r = (
            r
            if isinstance(r, dict)
            else dict(
                zip(
                    (
                        "call_date",
                        "vendor",
                        "interface",
                        "source",
                        "n_fail",
                        "kind",
                        "jobs",
                        "last_error",
                        "last_at",
                    ),
                    r,
                    strict=False,
                )
            )
        )
        slot = out.setdefault((r["vendor"], r["interface"]), {}).setdefault(
            r["call_date"],
            {"n": 0, "kind": "other", "jobs": "", "error": "", "last_at": None, "sources": []},
        )
        slot["n"] = max(slot["n"], int(r["n_fail"]))
        if slot["kind"] == "other" and r["kind"] != "other":
            slot["kind"] = r["kind"]
        slot["jobs"] = slot["jobs"] or (r["jobs"] or "")
        slot["error"] = slot["error"] or (r["last_error"] or "")
        slot["sources"].append(r["source"])
        if r["last_at"] and (slot["last_at"] is None or r["last_at"] > slot["last_at"]):
            slot["last_at"] = r["last_at"]
    return out


def classify_open_items(
    daily: dict[tuple[str, str], dict[date, dict[str, Any]]],
    upto: date,
    prev_td: Any = _td_prev,
) -> list[dict[str, Any]]:
    """开着的失败项(最近一次失败落在 `upto` 或上一交易日)→ 逐项算连续交易日数与档位 · 纯函数(`prev_td` 可注入)."""
    floor = prev_td(upto)
    items: list[dict[str, Any]] = []
    for (vendor, iface), per_day in daily.items():
        last = max(per_day)
        if last < floor:
            continue  # 上一交易日起没再失败 = 已恢复
        streak, d = 0, last
        while d in per_day and streak < 60:
            streak += 1
            d = prev_td(d)
        info = per_day[last]
        design = BY_DESIGN.get((vendor, iface))
        if design:
            level = "design"
        elif streak >= RED_STREAK_DAYS or info["kind"] in ("rate_limit", "no_permission"):
            level = "red"
        else:
            level = "amber"
        items.append(
            {
                "vendor": vendor,
                "interface": iface,
                "last": last,
                "streak": streak,
                "level": level,
                "design": design,
                **info,
            }
        )
    return sorted(
        items,
        key=lambda x: (
            {"red": 0, "amber": 1, "design": 2}[x["level"]],
            x["vendor"],
            x["interface"],
        ),
    )


_KIND_TXT = {"rate_limit": "频率 / 额度超限", "no_permission": "无接口权限", "other": "调用失败"}


def render_items(items: list[dict[str, Any]]) -> tuple[list[str], int]:
    lines: list[str] = []
    n_red = 0
    for it in items:
        what = f"{it['vendor']} · `{it['interface']}`:{_KIND_TXT.get(it['kind'], it['kind'])}"
        when = f"{it['last']} {it['n']} 次"
        err = f" · 「{it['error'][:60]}」" if it["error"] else ""
        jobs = f" · 来自 {it['jobs'][:60]}" if it["jobs"] else ""
        streak = it["streak"]
        if it["level"] == "red":
            n_red += 1
            run = f" · 已连续 {streak} 个交易日" if streak > 1 else ""
            lines.append(f"　🔴 {what}({when}{run}){jobs}{err}")
        elif it["level"] == "amber":
            lines.append(f"　⚠️ {what}({when} · 首日){jobs}{err}")
        else:
            lines.append(f"　⚪ {what}({when})· 设计内不计红:{it['design']}")
    return lines, n_red


def render_digest_section(now: datetime) -> tuple[list[str], int | None]:
    """18:20 日报【接口失败账】· 返 (行, 红项数) · 读不到如实说 · 只读."""
    from src.db.pool import db_session

    head = "──────────\n【接口失败账 · 供应商 × 接口 × 日】"
    upto = now.astimezone(_BJ).date()
    try:
        with db_session() as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            daily = load_daily(conn, upto)
            conn.rollback()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"vendor_fail_ledger · 日报段读取失败 · {type(e).__name__}: {e!s:.120}")
        return [f"{head}⚠️ 读取失败 —— {type(e).__name__}(不等于「接口都正常」)"], None
    items = classify_open_items(daily, upto)
    body, n_red = render_items(items)
    n_amber = sum(1 for i in items if i["level"] == "amber")
    mark = "🔴" if n_red else ("⚠️" if n_amber else "✅")
    if not daily:
        return [
            f"{head}{mark} 近 14 天账里没有任何失败行(job 返回值 fail 明细 + tushare 日志 · 两个来源都为空)"
        ], 0
    return [
        f"{head}{mark} 处置 {n_red} 项 · 新增观察 {n_amber} 项 · 来源 = job 返回值递归扫描 + tushare 日志",
        *body,
    ], n_red


def streak_after(
    per_day: dict[date, dict[str, Any]],
    last: date,
    resolved_at: datetime | None,
    prev_td: Any = _td_prev,
) -> int:
    """从最近一次失败那天往回数连续失败的交易日,只数**销账之后**的(纯函数 · 收尾 A ⑭ · LEDGER-TRIAGE 第一段 ①):
    某天的最后一次失败(`last_at`)不晚于上一条待办的销账时刻 ⇒ 那天(及更早)是销账前的旧失败,不算复发;`resolved_at` 为空 ⇒ 照常数。
    那天的 `last_at` 读不到 ⇒ 按那天的日期与销账日比(同一天按「不晚于」算 · 宁可不复发)。"""
    ra = _as_bj(resolved_at) if resolved_at is not None else None
    n, d = 0, last
    while d in per_day and n < 60:
        if ra is not None:
            la = per_day[d].get("last_at")
            if (_as_bj(la) <= ra) if isinstance(la, datetime) else (d <= ra.date()):
                break
        n += 1
        d = prev_td(d)
    return n


def _as_bj(x: datetime) -> datetime:
    """不带时区的按北京时刻读(库里 timestamptz 读回来带时区)."""
    return x.astimezone(_BJ) if x.tzinfo else x.replace(tzinfo=_BJ)


def _last_resolved_at(conn: Any, key: str) -> datetime | None:
    """这个接口上一条机器待办是「已销账」⇒ 销账时刻;没有 / 不是已销账 ⇒ None(只读)."""
    from src.db.pending_work import MACHINE_SOURCE_PREFIX

    row = conn.execute(
        "SELECT status, resolved_at FROM pending_work WHERE source_doc = %s AND source_section = %s "
        "ORDER BY id DESC LIMIT 1",
        (f"{MACHINE_SOURCE_PREFIX}vendor_fail_ledger", key[:200]),
    ).fetchone()
    if row is None:
        return None
    st, ra = (row["status"], row["resolved_at"]) if isinstance(row, dict) else (row[0], row[1])
    return ra if st == "resolved" and isinstance(ra, datetime) else None


def file_vendor_escalations(upto: date | None = None) -> int:
    """连续 ≥ 3 个交易日仍失败的接口(不含设计内)⇒ 自动转 `pending_work` 机器待办 · 幂等.

    🔴 收尾 A ⑭(LEDGER-TRIAGE 第一段 ①):上一条已销账 ⇒ 连续天数只数**销账之后**的失败(`streak_after`)——
    原先按 14 天窗里的连续失败直接判「复发」,维护会 11-29 销掉的 ETF 八条 11-30 被窗里 11-26 / 27 的旧失败又登成复发(#1427 ~ #1434)。"""
    from src.core.time_utils import today_cn
    from src.db.pending_work import file_machine_defect
    from src.db.pool import db_session

    d = upto or today_cn()
    filed = 0
    with db_session() as conn:
        daily = load_daily(conn, d)
        for it in classify_open_items(daily, d):
            if it["level"] == "design" or it["streak"] < FILE_STREAK_DAYS:
                continue
            ra = _last_resolved_at(conn, f"{it['vendor']}:{it['interface']}")
            if ra is not None:
                since = streak_after(daily[(it["vendor"], it["interface"])], it["last"], ra)
                if since < FILE_STREAK_DAYS:
                    continue  # 销账之后还没连续失败够天数 ⇒ 不是复发(旧失败留在账里照印日报)
                it = {**it, "streak": since}
            got = file_machine_defect(
                conn,
                job="vendor_fail_ledger",
                key=f"{it['vendor']}:{it['interface']}",
                title=(
                    f"{it['vendor']} 接口 `{it['interface']}` 已连续 {it['streak']} 个交易日失败"
                    f"({_KIND_TXT.get(it['kind'], it['kind'])})"
                ),
                evidence=f"{d} · 最近 {it['last']} {it['n']} 次 · {it['error'][:200]} · 来自 {it['jobs'][:100]}",
                first_seen=d,
            )
            if got.get("action") in ("created", "reopened"):
                filed += 1
    return filed


__all__ = [
    "BY_DESIGN",
    "classify_kind",
    "classify_open_items",
    "extract_failures",
    "parse_tushare_log_failures",
    "record_job_result",
    "record_tushare_log_failures",
    "render_digest_section",
    "streak_after",
    "vendor_of",
]
