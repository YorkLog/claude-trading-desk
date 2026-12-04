"""错误日志新面孔(`pending_work #1025` · 2026-10-29 · 18:20 运维日报一段 · 0-LLM · 只读)

## 它治什么

调度器的 WARNING 只进 `logs/pm2-scheduler.err.log`(ERROR / CRITICAL 另进 `data/errors.db`,日报【errors.db】段读它),
**WARNING 此前没有任何读方**。实证(`docs/audits/INTRADAY-REPORT-2026-10-28.md` §3):10-27 夜链里主线页
「市场主线页 · 簇外高标读取失败 · ProgrammingError: … INTRANS」报了 8 次 WARNING,页面如实写了「读取失败 · 不等于没有」,
研判场照常收工 ⇒ 两夜少一块证据,10-28 18:4x 预渲染才被人撞见。日志里每天几百行 WARNING,老面孔(宇宙截断 · 版本漂移 ·
补跑保留 …)天天有,**新出现的那一句**淹在里面没人看得见。

本段只做一件事:把近窗口(默认 = 本份日报窗口 `ops_digest.digest_since`,通常 24 小时)里的 WARNING / ERROR / CRITICAL
按「去掉易变片段后的 模块 + 文本」去重,列出**前 7 天(第 2 ~ 8 天)没出现过**的那几种 —— 每种:条数 · 首次时刻(北京)·
级别 · 模块 · 一条样例原文(截断显示)。

## 去重键(`face_key` = 模块 + `normalize_text(文本)`)

依次替换:列表 `[…]` / 字典 `{…}` 整段(收成 `«…»`)(job 名单 · 代码清单 · payload 都是易变载荷)→ uuid → 日期时间 / 时刻 →
十六进制串(≥6 位且字母数字混排 · 预案 id 等)→ 带交易所后缀的股票代码 → 其余数字(含小数)→ 连续空白。
⇒「宇宙截断 332 只」与「宇宙截断 340 只」是同一面孔;「F0 入围 291 只,渲染包缺 3 只:['000705', …]」与「… 缺 140 只:[…]」也是。
⚠️ 中文股票名不去(认不准,宁可多报一个面孔,不错并两句不同的话)。

## 判据(铁律 50 判据五件 · `scripts/seed_constant_registry.py` 登记 `errlog_new_faces.*`)

- **新面孔** = 近窗口 `[recent_from, now]` 出现 ∧ 基线 `[recent_from − BASELINE_DAYS 天, recent_from)` 一次都没出现。
- 读的面 = 当前 `pm2-scheduler.err.log` + **全部**轮转件 `pm2-scheduler.err__*.log`(含 `.gz` · pm2-logrotate `retain`
  决定能回看多远 · 现查 @2026-10-29 retain=7、按本机 00:00 与 10M 体积两种切档)。
- **读不到 / 读不全一律如实说,绝不印「无新面孔」**(观测层默认朝多报偏):
  - `unreadable`:一份日志都没有 · 当前日志不在或读不了 · 有行但一行都认不出 WARNING+ 格式(loguru 格式变了)·
    基线里一行都没有(此时「全部都是新面孔」没有信息量);
  - `partial`:某份轮转件读不了 · 基线最早一条晚于基线起点超过 `BASELINE_SLACK_H` 小时(更早的轮转件已轮掉)·
    近窗口一条 WARNING+ 都没有(调度器停了 / 日志不写这里了)。照列读到的新面孔,段头写明「读不全 · 不等于只有这些」。

## 不核什么(仍靠人)

新面孔是不是问题(只答「以前没见过」)· 老面孔里条数暴涨(那是另一种病 · 本段不比条数)· 多行消息只取首行
(traceback 续行不进键)· 只读调度器 err 日志(MCP 进程 / 定时任务会话的日志不在这里)。

⚠️ 0-LLM · 只读(读日志文本)· 不推卡、不改任何东西 · 日报调用处读失败印「没查成 · 不是全正常」。
"""

from __future__ import annotations

import gzip
import re
import zlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
LOG_DIR = ROOT / "logs"
#: 调度器 err 日志(pm2 捕获 stderr · loguru 的 WARNING+ 全在这里 · 与 `scripts/deploy_prod_migration.ERR_LOG` 同一文件)
ERR_LOG_NAME = "pm2-scheduler.err.log"
_BJ = timezone(timedelta(hours=8))

#: ⚠️ 判据(铁律 50 · 种子 `errlog_new_faces.BASELINE_DAYS`)· 基线 = 近窗口之前这么多天(pending_work #1025 原文「前 7 天」)
BASELINE_DAYS = 7
#: ⚠️ 判据(铁律 50 · 种子 `errlog_new_faces.BASELINE_SLACK_H`)· 基线最早一条晚于基线起点不超过这么多小时仍算读全。
#: 结构性缺口:pm2-logrotate retain=7 + 本机 00:00(本地)切档 ⇒ 最老一份从 day-7 00:00 本地起,
#: 而 18:20 北京 = 21:20 本地 ⇒ 平常周最多短约 3 小时(周末停机合档的周不短)。超过 6 小时 = 真少了一段。
BASELINE_SLACK_H = 6
#: 样例原文显示截断(只截显示 · 不截条目 —— 新面孔一种不丢 · 红线 9)
SAMPLE_MAX_CHARS = 160

_LEVEL_RANK = {"WARNING": 1, "ERROR": 2, "CRITICAL": 3}

#: 一行 loguru 日志(pm2 前缀 `2026-10-29T12:45:11: ` 可有可无 · 时刻取 loguru 那段 · 带本机偏移)
_LINE_RE = re.compile(
    r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) ([+-]\d{4}) \| (WARNING|ERROR|CRITICAL) \| ([^|\s]+) \| (.*)$"
)

# ── 去重键的易变片段(顺序有意义:先吞整段载荷,再吞带结构的串,最后吞散数字)──
_LIST_RE = re.compile(r"\[[^\[\]]*\]")
_DICT_RE = re.compile(r"\{[^{}]*\}")
_UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_DATETIME_RE = re.compile(
    r"\d{4}-\d{1,2}-\d{1,2}(?:[ T]\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:[+-]\d{2}:?\d{2})?)?"
)
_CLOCK_RE = re.compile(r"\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?")
#: 十六进制串:≥6 位、字母数字混排(纯数字归下面的数字规则;纯字母多半是英文词)· 两侧不能是字母数字
_HEX_RE = re.compile(
    r"(?<![0-9A-Za-z])(?:0x)?(?=[0-9a-fA-F]*\d)(?=[0-9a-fA-F]*[a-fA-F])[0-9a-fA-F]{6,}(?![0-9A-Za-z])"
)
_CODE_RE = re.compile(r"\d{6}\.(?:SH|SZ|BJ)", re.IGNORECASE)
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")
_WS_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class LogRecord:
    """一条 WARNING+ 日志(只取首行 · traceback 续行不进)."""

    ts: datetime  # tz-aware(日志里的本机偏移)
    level: str
    module: str
    text: str


@dataclass
class LogRead:
    """读日志面的结果:记录 + 读不了的件(非致命)+ 致命原因 + 总行数."""

    records: list[LogRecord] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    fatal: list[str] = field(default_factory=list)
    n_lines: int = 0
    files: list[str] = field(default_factory=list)


def normalize_text(text: str) -> str:
    """去掉易变片段后的文本(纯函数 · 去重键的文本半)."""
    t = text
    # 嵌套载荷由内向外收,收到不再变为止 · 占位符不用括号(用括号会让外层永远「内含括号」收不掉)
    for _ in range(6):
        t2 = _LIST_RE.sub("«…»", _DICT_RE.sub("«…»", t))
        if t2 == t:
            break
        t = t2
    t = _UUID_RE.sub("<uuid>", t)
    t = _DATETIME_RE.sub("<ts>", t)
    t = _CLOCK_RE.sub("<ts>", t)
    t = _HEX_RE.sub("<hex>", t)
    t = _CODE_RE.sub("<code>", t)
    t = _NUM_RE.sub("#", t)
    return _WS_RE.sub(" ", t).strip()


def face_key(module: str, text: str) -> tuple[str, str]:
    """去重键 = (模块, 归一文本)."""
    return (module, normalize_text(text))


def parse_records(text: str) -> tuple[list[LogRecord], int]:
    """日志文本 → (WARNING+ 记录, 非空行数)· 纯函数 · 认不出的行(INFO / 进度条 / traceback 续行)跳过."""
    out: list[LogRecord] = []
    n = 0
    for ln in text.splitlines():
        if not ln.strip():
            continue
        n += 1
        m = _LINE_RE.search(ln)
        if not m:
            continue
        try:
            ts = datetime.strptime(f"{m.group(1)} {m.group(2)}", "%Y-%m-%d %H:%M:%S %z")
        except ValueError:
            continue
        out.append(LogRecord(ts=ts, level=m.group(3), module=m.group(4), text=m.group(5).rstrip()))
    return out, n


def _read_text(p: Path) -> str:
    raw = p.read_bytes()
    if p.suffix == ".gz":
        raw = gzip.decompress(raw)
    return raw.decode("utf-8", errors="replace")


def read_err_logs(log_dir: Path | None = None) -> LogRead:
    """读当前 err 日志 + 全部轮转件(只读)· 每份读失败单独记,不毁整段."""
    d = log_dir or LOG_DIR
    res = LogRead()
    cur = d / ERR_LOG_NAME
    stem = ERR_LOG_NAME.removesuffix(".log")
    try:
        rotated = sorted(
            p for p in d.glob(f"{stem}__*") if p.is_file() and p.suffix in (".log", ".gz")
        )
    except OSError as e:
        rotated = []
        res.problems.append(f"列轮转件失败 · {type(e).__name__}")
    if not cur.exists():
        res.fatal.append(f"当前日志 {cur.name} 不在")
    for p in [*rotated, cur]:
        if not p.exists():
            continue
        try:
            text = _read_text(p)
        except (OSError, EOFError, zlib.error) as e:  # BadGzipFile ⊂ OSError
            msg = f"{p.name} 读不了 · {type(e).__name__}"
            (res.fatal if p == cur else res.problems).append(msg)
            continue
        recs, n = parse_records(text)
        res.records.extend(recs)
        res.n_lines += n
        res.files.append(p.name)
    if not res.files and not res.fatal:
        res.fatal.append(f"{d} 下一份调度器 err 日志都没有")
    return res


def _hm(ts: datetime) -> str:
    return ts.astimezone(_BJ).strftime("%m-%d %H:%M")


def find_new_faces(read: LogRead, *, now: datetime, recent_from: datetime) -> dict[str, Any]:
    """近窗口里前 BASELINE_DAYS 天没出现过的面孔(纯函数).

    返回 `status` ∈ ok / partial / unreadable · `reasons` · 窗口与基线覆盖 · 近窗口行数与面孔数 · `new_faces`(已排序)。
    无时区的 `now` / `recent_from` 按北京时间解释(日志行自带本机偏移 · 两边都 aware 才能比)。
    """
    if now.tzinfo is None:
        now = now.replace(tzinfo=_BJ)
    if recent_from.tzinfo is None:
        recent_from = recent_from.replace(tzinfo=_BJ)
    base_from = recent_from - timedelta(days=BASELINE_DAYS)
    out: dict[str, Any] = {
        "now": now,
        "recent_from": recent_from,
        "baseline_from": base_from,
        "reasons": [],
        "new_faces": [],
        "recent_rows": 0,
        "recent_faces": 0,
        "coverage_from": None,
        "baseline_days": None,
    }
    if read.fatal:
        out["status"] = "unreadable"
        out["reasons"] = [*read.fatal, *read.problems]
        return out
    recs = [r for r in read.records if r.ts <= now]
    if not recs:
        out["status"] = "unreadable"
        why = (
            f"日志在({len(read.files)} 份 · {read.n_lines} 行),但一行都认不出 WARNING+ 格式(loguru 行格式变了?)"
            if read.n_lines
            else f"日志在({len(read.files)} 份)但是空的"
        )
        out["reasons"] = [why, *read.problems]
        return out
    cov = min(r.ts for r in recs)
    out["coverage_from"] = cov
    if cov >= recent_from:
        out["status"] = "unreadable"
        out["reasons"] = [
            f"基线一行都没有 · 最早一条在 {_hm(cov)},晚于近窗口起点 {_hm(recent_from)}(更早的轮转件不在)",
            *read.problems,
        ]
        return out

    baseline: set[tuple[str, str]] = set()
    recent: dict[tuple[str, str], dict[str, Any]] = {}
    for r in sorted(recs, key=lambda x: x.ts):
        k = face_key(r.module, r.text)
        if r.ts < recent_from:
            if r.ts >= base_from:
                baseline.add(k)
            continue
        f = recent.get(k)
        if f is None:
            recent[k] = {
                "module": r.module,
                "level": r.level,
                "n": 1,
                "first_ts": r.ts,
                "sample": r.text,
                "key": k[1],
            }
        else:
            f["n"] += 1
            if _LEVEL_RANK[r.level] > _LEVEL_RANK[f["level"]]:
                f["level"] = r.level
    out["recent_rows"] = sum(f["n"] for f in recent.values())
    out["recent_faces"] = len(recent)
    out["baseline_faces"] = len(baseline)
    eff_from = max(cov, base_from)
    out["baseline_days"] = (recent_from - eff_from).total_seconds() / 86400
    out["new_faces"] = sorted(
        (f for k, f in recent.items() if k not in baseline),
        key=lambda f: (-_LEVEL_RANK[f["level"]], -f["n"], f["first_ts"]),
    )

    reasons = list(read.problems)
    # 两个方向分开记:基线缺段 ⇒ 列出的可能是老面孔(多报);有件读不了 / 近窗口一条都没有 ⇒ 可能漏报
    out["maybe_old"] = False
    out["maybe_more"] = bool(read.problems)
    short_h = (cov - base_from).total_seconds() / 3600
    if short_h > BASELINE_SLACK_H:
        out["maybe_old"] = True
        reasons.append(
            f"基线只读到 {_hm(cov)} 起(比 {BASELINE_DAYS} 天起点短 {short_h:.0f} 小时 · 更早的轮转件已轮掉,或那段没有 WARNING+)"
        )
    if not recent:
        out["maybe_more"] = True
        last = max(r.ts for r in recs)
        reasons.append(
            f"近窗口 0 条 WARNING+ · 最后一条在 {_hm(last)}(调度器停了 / 日志不写这里了?)"
        )
    out["reasons"] = reasons
    out["status"] = "partial" if reasons else "ok"
    return out


def _face_line(f: dict[str, Any]) -> str:
    mark = "🔴" if _LEVEL_RANK[f["level"]] >= _LEVEL_RANK["ERROR"] else "🟠"
    s = str(f["sample"])
    if len(s) > SAMPLE_MAX_CHARS:
        s = s[:SAMPLE_MAX_CHARS] + "…"
    return (
        f"　· {mark} {f['n']} 条 · 首次 {_hm(f['first_ts'])} · {f['level']} · `{f['module']}` · {s}"
    )


def digest_lines(res: dict[str, Any] | None) -> list[str]:
    """【错误日志新面孔】一段(纯函数)· 读不到 / 读不全如实说,不印成「无新面孔」."""
    head = "──────────\n【错误日志新面孔】"
    if res is None:
        return [head + "⚠️ 本轮没查成 —— 不等于没有新面孔"]
    status = res.get("status")
    reasons = "；".join(str(x) for x in res.get("reasons") or []) or "原因未知"
    if status == "unreadable":
        return [head + f"⚠️ 读不到 · {reasons}(不等于没有新面孔)"]
    hrs = (res["now"] - res["recent_from"]).total_seconds() / 3600
    span = f"近 {hrs:.0f} 小时({_hm(res['recent_from'])} 起 · 北京)"
    base = f"基线 {BASELINE_DAYS} 天实读 {float(res.get('baseline_days') or 0):.1f} 天"
    faces: list[dict[str, Any]] = list(res.get("new_faces") or [])
    stats = f"{span} WARNING+ {res.get('recent_rows', 0)} 条 · {res.get('recent_faces', 0)} 种面孔"
    if status == "partial":
        caveat = " · ".join(
            x
            for x in (
                "下列可能含老面孔(基线缺段)" if res.get("maybe_old") else "",
                "不等于只有这些(有段没读到)" if res.get("maybe_more") else "",
            )
            if x
        )
        if faces:
            first = (
                head
                + f"⚠️ 读不全 · {reasons} ⇒ **新面孔 {len(faces)} 种** · {caveat} · {stats} · {base}"
            )
        elif res.get("maybe_more"):
            first = (
                head
                + f"⚠️ 读不全 · {reasons} · 读到的部分里没有新面孔(不等于没有) · {stats} · {base}"
            )
        else:
            # 只是基线缺段:缺段只会让老面孔被多报,不会漏 ⇒「无新面孔」仍成立,但缺段照说
            first = head + f"⚠️ 基线读不全 · {reasons} · 无新面孔 · {stats} · {base}"
    elif faces:
        first = (
            head
            + f"⚠️ **新面孔 {len(faces)} 种**(前 {BASELINE_DAYS} 天没出现过 · 逐条查到根)· {stats} · {base}"
        )
    else:
        first = head + f"✅ 无新面孔 · {stats},全在前 {BASELINE_DAYS} 天出现过 · {base}"
    return [first, *(_face_line(f) for f in faces)]


def read_errlog_new_faces(
    now: datetime, recent_from: datetime, *, log_dir: Path | None = None
) -> dict[str, Any]:
    """IO 入口:读日志面 → 判新面孔."""
    return find_new_faces(read_err_logs(log_dir), now=now, recent_from=recent_from)


def render_digest_section(
    now: datetime, recent_from: datetime, *, log_dir: Path | None = None
) -> tuple[list[str], int | None]:
    """日报调用口:(段落行, 新面孔种数 · 读不到为 None)."""
    res = read_errlog_new_faces(now, recent_from, log_dir=log_dir)
    n = None if res.get("status") == "unreadable" else len(res.get("new_faces") or [])
    return digest_lines(res), n


def _cli(argv: Sequence[str] | None = None) -> None:
    """只读手跑:`uv run python -m src.fetch.errlog_new_faces [--hours 24]`(按本机日志现算 · 不写任何东西)."""
    import argparse
    import sys

    from src.core.time_utils import now_cn

    ap = argparse.ArgumentParser(description="错误日志新面孔 · 只读手跑")
    ap.add_argument("--hours", type=float, default=24.0, help="近窗口小时数(缺省 24)")
    a = ap.parse_args(argv)
    n = now_cn()
    lines, _ = render_digest_section(n, n - timedelta(hours=a.hours))
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    print("\n".join(lines))


if __name__ == "__main__":
    _cli()
