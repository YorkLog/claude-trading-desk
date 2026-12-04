"""终稿「交 Code」无台账号扫描(0-LLM · 2026-11-12 · 18:20 运维日报取数步骤).

## 为什么要有它

11-12 夜核:11-01 以来各任务终稿里写了「交 Code 会话」的事项 50 条,其中 5 条**没有台账号、没人接** ——
终稿是给人读的,写一句「交 Code」不等于有人接;Code 会话只认台账(`pending_work`)。
⇒ 换载体:每个交易日 18:20 日报取数时扫上一个庭日以来的各任务终稿,
同一行(或其后一行)没有 `#数字` 台账号的「交 Code」句 ⇒ ① 日报出一段逐条列;② 自动登一条台账(机器代登)。

## 口径

- 扫哪些:`var/cowork_outputs/<task>-<YYYYMMDD>[-<后缀>]-final.md`(根目录优先 · 其次 pusher 归档后的
  `archived/<YYYY-MM>/`)· 日子 = 上一个交易日(含)到昨天(含)—— 周一扫周五到周日,周末两会的终稿不漏。
  带时刻后缀的副本(`…-final-084739.md`)不扫(同一份终稿的旧版)。
- 哪行算:含「交 Code」或「Code 会话」;同一行或其后一行(**续行** · 下一条列表项 / 标题 / 表格行不算)有台账号 ⇒ 有人接,不算。
- 🔴 什么算台账号(台账 M040 · 2026-12-03):`#N` 只有在 `pending_work` 里查得到 N 才算 —— 腿号(`#5282`)· 条件号(`#11 ~ #19`)·
  事件号 · 线号都长成 `#数字`,原口径一律当台账号 ⇒ 11-27 庭日终稿 4 句「交 Code」漏登 3 句;`#N` 前面紧挨着「腿 / 条件 / 指令 /
  事件 / 挂单 / 委托 / 线卡 / 簇 / LINE_」的也不算(那是别的编号碰巧落在台账号段里)。台账查不成 ⇒ 退回旧口径(任何 `#两位数字`
  都算)并在日报写「台账号核不了」。
- 扫描面(台账 M040 同批):终稿之外加**分段**(`_work/<任务>-<日>-seg<字母>.md` · 裁决庭三段)与**分链**
  (`_work/mainline_review-<日>-<链键>.md` · 研判场每条链一份)—— 有 3 句只写在这两类文件里、终稿没抄;同一句在终稿也有 ⇒ 按终稿列一次。
- 去重键 = 任务 + 原句归一化(去空白与 markdown 记号)后的哈希:同一句连续几晚出现只登一次;
  已有同键未关闭的只更新证据(`pending_work.file_machine_defect` 同一写口:人判不必办的不再登 · 销账后又出现 = 复发)。
- 台账写不进 ⇒ 日报照出段 + warning(不毁整卡)。
- 明确否定的句子(「无需交 Code」「不用交 Code 会话」「不必交 Code」…· `_NEGATED_RE`)不是交接 ⇒ 不代登台账,
  只列进日报并标「否定句 · 未登」(人看一眼是不是真不用交);「已交 Code #…」带号本来就不算,「未交 Code」是还没交 ⇒ 照登。
- 手跑(进程里没载交易日历)⇒ 先载一次日历再算扫描日(同 `ops_digest._accumulation_expected_day`)· 周一手跑也扫到周五。

🔴 红线 8:纯规则 —— 只认字面「交 Code」与有没有 `#数字`,不读意思、不产判断、不推手机卡(日报一段)。
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Collection
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import now_cn

logger = get_logger("fetch")

_ROOT = Path(__file__).resolve().parents[2]
OUTPUTS = _ROOT / "var" / "cowork_outputs"
#: 台账来源名(`machine:<JOB>` · 周日系统维护会按 `machine:` 前缀取数)
JOB = "code_handoff_scan"
OWNER = "code_session"
BLOCKED_BY = (
    "要改代码 / 配置,交 Code 会话(终稿写了「交 Code」却没登台账号 · 机器代登 · "
    "开发会话在工作树里改并过合入门)"
)
_HANDOFF_RE = re.compile(r"交\s*Code|Code\s*会话", re.IGNORECASE)
#: 明确否定「要交 Code」的写法(不代登 · 日报标「否定句 · 未登」)·「未交 Code」= 还没交,不算否定;
#:   低项 N5(2026-11-12 · 台账 #1172 ③):「可不交 / 不必交 / 无需交 Code」(含「交给 Code 会话」写法)按否定;
#:   双重否定「不得不交」「不能不交」「不可不交」是要交、「会不交 / 敢不交」含糊 ⇒ 光杆「不交」前面紧跟 得 / 能 / 会 / 敢 或「不可」
#:   不算否定(照登 · 宁多勿漏);「可不交」(可以不交)前面不是「不」⇒ 算否定
_NEGATED_RE = re.compile(
    r"(无需|无须|毋需|毋须|不需要|不需|不用|不必|没必要|不要|不该|不应)\s*(再|另)?\s*交\s*给?\s*Code(?:\s*会话)?"
    r"|(?<![得能会敢])(?<!不可)不\s*(?:再\s*)?交\s*给?\s*Code(?:\s*会话)?"
    r"|(无需|无须|不需要|不需|不用|不必|没必要)\s*(再|另)?\s*(走|开|找|派|交给|交)?\s*Code\s*会话",
    re.IGNORECASE,
)
#: 编号形 `#数字`(两位以上 · 不认 markdown 标题的 `#`)· 算不算台账号另核(`pending_work` 里查得到 · 台账 M040)
_LEDGER_NO_RE = re.compile(r"#(\d{2,})")
#: `#N` 前面紧挨着这些词 ⇒ 是腿号 / 条件号 / 事件号 / 线号,不是台账号(台账 M040 · 11-27 庭日「结构止损腿 #5282」「撤了 #11 ~ #19」)
_NON_LEDGER_PREFIX_RE = re.compile(
    r"(腿|条件|指令|事件|挂单|委托|线卡|簇|LINE_?)\s*$", re.IGNORECASE
)
#: 续行之外的下一行(新列表项 · 标题 · 表格行 · 引用)⇒ 不借它的编号
_NEW_BLOCK_RE = re.compile(r"^\s*(?:[-*+]\s|\d+[.、)]\s|#{1,6}\s|\||>)")
_FINAL_RE = re.compile(
    r"^(?P<task>[a-z][a-z0-9_]*)-(?P<ymd>\d{8})(?:-(?P<suffix>[a-z][a-z0-9_]*))?-final\.md$"
)
#: 分段(裁决庭 segA / segB / segC …)· 备料段 `prep-seg*` 不扫(子代理备料 · 不是交接)
_SEG_RE = re.compile(r"^(?P<task>[a-z][a-z0-9_]*)-(?P<ymd>\d{8})-seg[A-Z][A-Za-z0-9]*\.md$")
#: 分链(研判场每条链一份 · `mainline_review-<日>-<链键>.md`)· 进度 / 背景件不算
_CHAIN_RE = re.compile(
    r"^(?P<task>mainline_review)-(?P<ymd>\d{8})-(?P<key>[A-Za-z][A-Za-z0-9_]*)\.md$"
)
_CHAIN_SKIP = frozenset({"ckpt", "background", "hand", "final", "prep"})
#: 归一化去掉的记号(空白 · markdown 强调 / 列表 / 引用 / 代码 · 中点)
_NORM_STRIP_RE = re.compile(r"[\s`*_>|~·•\-]+")
#: 日报每段最多逐条列几条(全数照报 · 超出的写「另 N 条见台账」· 不截断信息:台账里每条都在)
SHOW_MAX = 30


def normalize(line: str) -> str:
    """原句归一化(纯函数):去空白与 markdown 记号 · 同一句换行缩进 / 加粗不同也认成同一句."""
    return _NORM_STRIP_RE.sub("", str(line or ""))


def dedup_key(task: str, line: str) -> str:
    """去重键 = 任务 + 原句归一化后的哈希(纯函数 · 跨晚同一句同一键)."""
    h = hashlib.sha1(normalize(line).encode("utf-8")).hexdigest()[:16]  # noqa: S324 · 去重非加密用途
    return f"{task}:{h}"


def ref_numbers(line: str) -> list[int]:
    """一行里可能是台账号的 `#N`(纯函数 · 去掉前面紧挨「腿 / 条件 / 事件 …」的编号)."""
    s = str(line or "")
    return [
        int(m.group(1))
        for m in _LEDGER_NO_RE.finditer(s)
        if not _NON_LEDGER_PREFIX_RE.search(s[: m.start()])
    ]


def _continuation(nxt: str) -> bool:
    """下一行是不是本行的续行(非空 · 不是新列表项 / 标题 / 表格行 / 引用)."""
    return bool(nxt.strip()) and not _NEW_BLOCK_RE.match(nxt)


def handoff_lines(text: str) -> list[tuple[int, str, list[int]]]:
    """终稿里含「交 Code」的行 → [(行号 1 起, 原句, 本行与续行里的候选台账号)](纯函数)."""
    rows = str(text or "").splitlines()
    out: list[tuple[int, str, list[int]]] = []
    for i, ln in enumerate(rows):
        if not _HANDOFF_RE.search(ln):
            continue
        nxt = rows[i + 1] if i + 1 < len(rows) else ""
        nums = ref_numbers(ln) + (ref_numbers(nxt) if _continuation(nxt) else [])
        out.append((i + 1, ln.strip(), nums))
    return out


def numberless_lines(text: str, known: Collection[int] | None = None) -> list[tuple[int, str]]:
    """含「交 Code」而本行与续行都没有台账号的行 → [(行号 1 起, 原句)](纯函数).

    `known` = 台账里查得到的号(台账 M040):给了 ⇒ `#N` 只有在里面才算台账号;None = 台账核不了 ⇒ 旧口径(任何候选号都算)。
    """
    out: list[tuple[int, str]] = []
    for lineno, ln, nums in handoff_lines(text):
        has = any(n in known for n in nums) if known is not None else bool(nums)
        if not has:
            out.append((lineno, ln))
    return out


def is_negated(line: str) -> bool:
    """这句是不是明确否定「要交 Code」(纯函数 · 「无需交 Code」「不用交 Code 会话」…).

    句里每一处「交 Code / Code 会话」都落在某个否定写法的范围里才算否定;混合句(既有「需交 Code」又有「不用交 Code」)
    里有一处没被否定 ⇒ 按要交处理(照登 · 宁可多登一条让人判不必办)."""
    s = str(line or "")
    neg = [m.span() for m in _NEGATED_RE.finditer(s)]
    if not neg:
        return False
    return all(
        any(a <= m.start() and m.end() <= b for a, b in neg) for m in _HANDOFF_RE.finditer(s)
    )


def scan_days(today: date) -> list[date]:
    """上一个交易日(含)到昨天(含)· 本进程没载交易日历(手跑)⇒ 先载一次再算 · 仍读不到 ⇒ 只扫昨天."""
    try:
        from src.calendar import load_calendar_into_memory, prev_trading_day

        try:
            start = prev_trading_day(today)
        except Exception:  # noqa: BLE001 · 本进程还没载日历(手跑)⇒ 载一次再算(同 ops_digest._accumulation_expected_day)
            load_calendar_into_memory()
            start = prev_trading_day(today)
    except Exception as e:  # noqa: BLE001 · 日历载不到 ⇒ 退回只扫昨天(如实记)
        logger.warning(
            f"code_handoff_scan · 交易日历读不到 ⇒ 只扫昨天 · {type(e).__name__}: {e!s:.80}"
        )
        start = today - timedelta(days=1)
    days: list[date] = []
    d = start
    while d < today:
        days.append(d)
        d += timedelta(days=1)
    return days or [today - timedelta(days=1)]


def final_files(root: Path, days: list[date]) -> list[tuple[str, date, Path]]:
    """这几天的终稿 [(任务 · 日 · 路径)] · 同名根目录优先(纯文件系统 · 目录不在 ⇒ 空)."""
    want = {d.strftime("%Y%m%d"): d for d in days}
    seen: dict[str, tuple[str, date, Path]] = {}
    bases = [root, *sorted({root / "archived" / d.strftime("%Y-%m") for d in days})]
    for base in bases:
        if not base.is_dir():
            continue
        for p in sorted(base.iterdir()):
            m = _FINAL_RE.match(p.name)
            if not m or m.group("ymd") not in want or p.name in seen:
                continue
            task = m.group("task") + (f"-{m.group('suffix')}" if m.group("suffix") else "")
            seen[p.name] = (task, want[m.group("ymd")], p)
    return sorted(seen.values(), key=lambda x: (x[1], x[0]))


def part_files(root: Path, days: list[date]) -> list[tuple[str, date, Path]]:
    """这几天的分段 / 分链文件 [(任务 · 日 · 路径)](`_work/` · 根目录优先 · 其次归档 · 台账 M040)."""
    want = {d.strftime("%Y%m%d"): d for d in days}
    seen: dict[str, tuple[str, date, Path]] = {}
    bases = [
        root / "_work",
        *sorted({root / "archived" / d.strftime("%Y-%m") / "_work" for d in days}),
    ]
    for base in bases:
        if not base.is_dir():
            continue
        for p in sorted(base.iterdir()):
            if p.name in seen or not p.is_file():
                continue
            m = _SEG_RE.match(p.name)
            if m is None:
                m = _CHAIN_RE.match(p.name)
                if m is not None and m.group("key").lower() in _CHAIN_SKIP:
                    m = None
            if m is None or m.group("ymd") not in want:
                continue
            seen[p.name] = (m.group("task"), want[m.group("ymd")], p)
    return sorted(seen.values(), key=lambda x: (x[1], x[0], x[2].name))


def candidate_numbers(root: Path, days: list[date]) -> set[int]:
    """扫描面里「交 Code」行与续行出现的全部候选台账号(给调用方一次查库用)."""
    out: set[int] = set()
    for _t, _d, p in [*part_files(root, days), *final_files(root, days)]:
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for _no, _ln, nums in handoff_lines(text):
            out.update(nums)
    return out


def scan(root: Path, days: list[date], known: Collection[int] | None = None) -> dict[str, Any]:
    """扫终稿 + 分段 / 分链 → {days, files, parts, items: [{task, day, lineno, line, path, key}]}(纯读文件 · 读坏一份只跳过那一份).

    `known` = 台账里查得到的号(None = 核不了 · 旧口径)。同一句在分段 / 分链与终稿都有 ⇒ 按终稿列一次(去重键只看任务 + 原句)。
    """
    items: list[dict[str, Any]] = []
    files = final_files(root, days)
    parts = part_files(root, days)
    unread: list[str] = []
    # 分段 / 分链先、终稿后 ⇒ 同键时终稿那一条盖掉(日报指向终稿)
    for task, d, p in [*parts, *files]:
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            logger.warning(f"code_handoff_scan · 读终稿失败 {p.name} · {type(e).__name__}: {e}")
            unread.append(p.name)
            continue
        try:
            rel = p.relative_to(_ROOT).as_posix()
        except ValueError:
            rel = p.as_posix()
        for lineno, ln in numberless_lines(text, known):
            items.append(
                {
                    "task": task,
                    "day": d.isoformat(),
                    "lineno": lineno,
                    "line": ln,
                    "path": rel,
                    "key": dedup_key(task, ln),
                    "negated": is_negated(ln),
                }
            )
    # 同一句连续几晚出现 ⇒ 日报只列一次(取最新那份终稿)
    uniq: dict[str, dict[str, Any]] = {}
    for it in items:
        uniq[it["key"]] = it
    return {
        "days": [d.isoformat() for d in days],
        "files": len(files),
        "parts": len(parts),
        "unread": unread,
        "items": list(uniq.values()),
    }


def ledger_ids(nums: set[int]) -> set[int]:
    """这些号里哪些在 `pending_work` 里查得到(只读 · 一次查询)· 查不成抛(调用方退回旧口径)."""
    if not nums:
        return set()
    from src.db.pool import db_session

    with db_session() as conn:
        rows = conn.execute(
            "SELECT id FROM pending_work WHERE id = ANY(%s)", (sorted(nums),)
        ).fetchall()
    return {int(r["id"] if isinstance(r, dict) else r[0]) for r in rows}


def register(conn: Any, items: list[dict[str, Any]], today: date) -> dict[str, int]:
    """每条无号事项登一条 `defect` 台账(`pending_work.file_machine_defect` · 幂等 · 调用方提交)→ 各动作计数.

    明确否定的句子(`negated`)不登 —— 只在日报标「否定句 · 未登」."""
    from src.db.pending_work import file_machine_defect

    counts: dict[str, int] = {}
    for it in items:
        if it.get("negated"):
            continue
        res = file_machine_defect(
            conn,
            job=JOB,
            key=str(it["key"]),
            title=f"{it['task']} 终稿写了「交 Code」但没登台账号:{str(it['line'])[:120]}",
            evidence=(
                f"终稿 {it['path']} 第 {it['lineno']} 行({it['day']})· 原句:{str(it['line'])[:600]}"
            ),
            first_seen=today,
            blocked_by=BLOCKED_BY,
            owner=OWNER,
        )
        it["ledger"] = res
        counts[str(res.get("action"))] = counts.get(str(res.get("action")), 0) + 1
    return counts


def run_code_handoff_scan(
    now: datetime | None = None,
    *,
    root: Path | None = None,
    do_register: bool = True,
    lookup: Callable[[set[int]], set[int]] | None = None,
) -> dict[str, Any]:
    """日报取数步骤:扫 → 登台账(写不进只 warning · 段照出)→ 返日报那一段要的数."""
    n = now or now_cn()
    today = n.astimezone(now_cn().tzinfo).date()
    base, days = root or OUTPUTS, scan_days(today)
    # 台账 M040:`#N` 只有在台账里查得到才算台账号 · 查不成 ⇒ 旧口径 + 日报写明
    known: set[int] | None
    try:
        known = (lookup or ledger_ids)(candidate_numbers(base, days))
    except Exception as e:  # noqa: BLE001 · 台账号核不了 ⇒ 退回旧口径(不毁日报段)
        logger.warning(
            f"code_handoff_scan · 台账号核不了(按旧口径认 #数字)· {type(e).__name__}: {e!s:.120}"
        )
        known = None
    res = scan(base, days, known)
    if known is None:
        res["ledger_check"] = "unavailable"
    if do_register and any(not it.get("negated") for it in res["items"]):
        try:
            from src.db.pool import db_session

            with db_session() as conn:
                res["ledger"] = register(conn, res["items"], today)
                conn.commit()
        except Exception as e:  # noqa: BLE001 · 台账写不进不毁日报段
            logger.warning(
                f"code_handoff_scan · 台账写不进(日报段照出)· {type(e).__name__}: {e!s:.160}"
            )
            res["ledger_error"] = f"{type(e).__name__}: {e!s:.120}"
    return res


def digest_lines(res: dict[str, Any] | None) -> list[str]:
    """18:20 日报一段(纯函数 · 只报 · 不 urgent · 不推手机)."""
    if res is None:
        return ["──────────\n【终稿交 Code 无台账号】⚠️ 本轮没查成(不是 0 条)"]
    all_items = list(res.get("items") or [])
    items = [it for it in all_items if not it.get("negated")]
    negated = [it for it in all_items if it.get("negated")]
    days = res.get("days") or []
    span = f"{days[0]}~{days[-1]}" if len(days) > 1 else (days[0] if days else "?")
    if not res.get("files"):
        return [
            f"──────────\n【终稿交 Code 无台账号】{span} 没找到终稿(夜链没跑 / 已归档到别处 · 不是 0 条)"
        ]
    head = f"──────────\n【终稿交 Code 无台账号 · {len(items)} 条】扫 {span} 终稿 {res['files']} 份"
    if res.get("parts"):
        head += f" · 分段 / 分链 {res['parts']} 份"
    if res.get("ledger_check") == "unavailable":
        head += " · ⚠️ 台账号核不了(库读不成 · 按旧口径认 #数字)"
    if res.get("unread"):
        head += f" · 读坏 {len(res['unread'])} 份:{' / '.join(res['unread'][:3])}"
    if negated:
        head += f" · 否定句 {len(negated)} 条(「无需 / 不用交 Code」· 不算无号事项 · 未登台账 · 逐条列在后面)"
    led = res.get("ledger") or {}
    if res.get("ledger_error"):
        head += f" · ⚠️ 台账没登成({res['ledger_error']})"
    elif items:
        head += (
            f" · 已代登台账(新登 {led.get('created', 0) + led.get('reopened', 0)} · 已在台账 {led.get('updated', 0)}"
            f" · 人判不必办 {led.get('skip_dropped', 0)})· owner=code_session"
        )
    neg_lines = [
        f"　· 否定句 · 未登 · {it['task']} · {str(it['line'])[:120]} · {it['path']}"
        for it in negated
    ]
    if not items:
        return [head + "(要交 Code 的句子都带了台账号)", *neg_lines]
    out = [head]
    for it in items[:SHOW_MAX]:
        no = (it.get("ledger") or {}).get("id")
        out.append(
            f"　· {it['task']} · {str(it['line'])[:120]} · {it['path']}"
            + (f" · 台账 #{no}" if no else "")
        )
    if len(items) > SHOW_MAX:
        out.append(f"　· 另 {len(items) - SHOW_MAX} 条见台账(source_doc=machine:{JOB})")
    return out + neg_lines


__all__ = [
    "BLOCKED_BY",
    "JOB",
    "OWNER",
    "dedup_key",
    "digest_lines",
    "candidate_numbers",
    "final_files",
    "handoff_lines",
    "is_negated",
    "ledger_ids",
    "normalize",
    "numberless_lines",
    "part_files",
    "ref_numbers",
    "register",
    "run_code_handoff_scan",
    "scan",
    "scan_days",
]
