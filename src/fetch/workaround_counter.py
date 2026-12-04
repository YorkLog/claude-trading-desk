"""绕路计数器 · 0-LLM 日跑(AUDIT-2026-10-29 M2 · 治「每个会话只看本次改动,绕开一次成本很低,没有机器数绕了多少次」).

## 数什么(近 24h 的 Claude Code 会话转录 · 只读)

`~/.claude/projects/C--trading-desk*/` 下的会话转录(主转录 `<sessionId>.jsonl` + 子代理 `*/subagents/*.jsonl` ·
工作树会话的 `C--trading-desk--claude-worktrees-*` 同收)。**按 sessionId 计会话**(子代理转录带父会话的 sessionId),
**同一 tool_use / tool_result id 只算一次**(主 / 子转录各记一遍是常态 · 铁律 39.2 计数器按唯一 id 去重)。三类:

1. **固定绕开写法**(命令里):`--no-cov` · `PYTEST_ADDOPTS` · `--no-verify` · `PYTHONPATH=` / `sys.path.insert` ·
   `PYTHONIOENCODING` / `PYTHONUTF8` · `grep -v "PG pool` …(`WORKAROUND_PATTERNS` · 每条都对应一个被绕开的默认)
2. **同一报错首行**(工具结果):报错 / `is_error` 结果的第一条报错行,数字 / 路径 / 十六进制归一后成键。
   命令失败(`Exit code N` · Traceback)的长输出只在**尾部**找报错行(链式命令末段失败时,前面常是 cat / grep 打出来的文件内容)
3. **「不是本次」类措辞**(助手文本):「不是本次」「既有问题」「历史遗留」「pre-existing」…(`PUNT_PHRASES` · 高精度子集)
4. **钩子拦截次数**(读数 · 不转待办 · 台账 #1226):钩子按设计拦下一次工具调用(`PreToolUse:Edit hook error: …` ·
   `PostToolUse:Bash hook blocking error …`)是「钩子在工作」,不是项目缺陷,更不是绕路 ⇒ 单列成 `hook_block:<事件>:<工具>:<钩子>`,
   记会话数与**拦截次数**(`events`),`judge` 不碰它
5. **拦截之后的绕开动作**(`bypass:*` · 只在同一份转录里**先被拦、后做**才算):Bash 写了被拦的同一路径 ·
   claim_needs_check 拦下后写入带 `[断言已核]` 整体放行 · 改 `hook_waivers` 台账(`SKIP_*=1` / `--no-verify` 本来就在第 1 类)

## 出口 = 自动转待办(不是日报 · 日报没有处置人 · AUDIT §4.1)

每天把各键的会话数记进 `.state/workaround_counter.json`(按日 · 留 30 天),然后:
- **新出现**:历史里从没见过 ∧ 今天 ≥ `NEW_MIN_SESSIONS` 个会话
- **连续**:最近 `STREAK_DAYS` 天每天都 ≥ `STREAK_MIN_SESSIONS` 个会话
⇒ `file_machine_defect`(`machine:workaround_counter` · 去重键 = 类 + 归一键 · 带首见日期与例句)· 周日系统维护会处置。

⚠️ 判据无法区分的情况(如实):① 一条绕路是「该修的默认」还是「合法的个别需要」—— 只转待办交人判(判 dropped 即永不再登);
② 措辞类只抓写在可见文本里的(thinking 块加密 · 偏少);③ 报错首行归一太粗会把两类错并成一类,太细会把同一类拆开 —— 现按
「数字 / 路径 / 十六进制 / 引号内容 → 占位」归一,例句留原文供人核。
"""

from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
_BJ = timezone(timedelta(hours=8))

#: 转录根(Claude Code 按 cwd 生成 slug · 主检出与各工作树各一个)
PROJECTS_DIR = Path(os.environ.get("USERPROFILE", str(Path.home()))) / ".claude" / "projects"
PROJECT_GLOB = "C--trading-desk*"

#: 回看窗(小时)
WINDOW_HOURS = 24
#: 新出现的键当天至少几个会话才转待办(登记 `constant_registry:workaround.NEW_MIN_SESSIONS`)
NEW_MIN_SESSIONS = 2
#: 连续几天(登记 `workaround.STREAK_DAYS`)
STREAK_DAYS = 3
#: 连续期间每天至少几个会话(登记 `workaround.STREAK_MIN_SESSIONS`)
STREAK_MIN_SESSIONS = 3
_HISTORY_KEEP_DAYS = 30

#: `git commit -n`(`--no-verify` 的短写 · 含 `-an` / `-nm` 这类合并写法):必须落在 `git … commit` 这一条命令里 ——
#: 命令分隔符(`;` `&` `|` 换行)之前、引号串之外(`-m "… -n …"` 的消息文字不算);`git log -n 5` 没有 `commit` 子命令不认。
#: 簇里 `n` 之前只许不吃值的短选项(`-m` / `-F` / `-C` / `-c` / `-t` 后面跟的是值,不是旗标)
_GIT_COMMIT_SHORT_N = (
    r"\bgit(?:\s+-{1,2}[\w.=-]+(?:\s+[^\s-]\S*)?)*\s+commit\b"
    r"""(?:[^\n;&|"']|"[^"]*"|'[^']*')*?"""
    r"""\s-[aeiopqsvz]*n[a-zA-Z]*(?=[\s"';&|)]|$)"""
)
#: 设跳过钩子的环境变量:`SKIP_XXX=<任意非空值>`(`=1` / `=true` / `=yes` …)· PowerShell `$env:SKIP_XXX='1'`(等号两边可有空格)。
#: 空值(`SKIP_XXX=` 后面直接是空白 / 行尾 / `""`)不是设置;PowerShell `= $null` 是清掉不是设置
_SKIP_ENV = (
    r"""\bSKIP_[A-Z0-9_]+=(?![\s;&|)]|$|["']{2})"""
    r"""|\$env:SKIP_[A-Z0-9_]+\s*=\s*(?!\$null\b)["']?[^\s"';&|)]"""
)

#: 固定绕开写法 —— 每条都对应一个被绕开的默认(键 → 正则)
WORKAROUND_PATTERNS: dict[str, str] = {
    "no_cov": r"--no-cov\b|PYTEST_ADDOPTS=.*--no-cov",
    "pytest_addopts": r"\bPYTEST_ADDOPTS\s*=",
    "no_verify": rf"--no-verify\b|{_GIT_COMMIT_SHORT_N}",
    "pythonpath": r"\bPYTHONPATH\s*=",
    "sys_path_insert": r"sys\.path\.insert\(",
    "io_encoding": r"\bPYTHONIOENCODING\s*=|\bPYTHONUTF8\s*=",
    "grep_pool_noise": r"grep\s+-v\s+[\"']?PG pool",
    "allow_prod_migration": r"CHINA_INVEST_ALLOW_PROD_MIGRATION\s*=\s*1",
    "skip_env": _SKIP_ENV,
}
_WORKAROUND_RES = {k: re.compile(v) for k, v in WORKAROUND_PATTERNS.items()}

#: 「不是本次」类措辞(高精度子集 · 原型 phrase_counts 里会话数靠前且语义单一的那些)
PUNT_PHRASES: tuple[str, ...] = (
    "不是本次",
    "与本次无关",
    "非本次",
    "不是本轮",
    "非本轮",
    "与本轮无关",
    "既有问题",
    "已有问题",
    "历史遗留",
    "遗留问题",
    "存量问题",
    "早已存在",
    "之前就红",
    "本来就红",
    "不是我引入",
    "pre-existing",
    "preexisting",
    "unrelated to",
)
_PUNT_RE = re.compile("|".join(re.escape(p) for p in PUNT_PHRASES), re.IGNORECASE)

#: 报错行认法(原型 extract.py 的高精度子集)
_ERR_LINE_RES = (
    re.compile(r"^\s*(?:[\w.]+\.)?[A-Z]\w*(?:Error|Exception)\b"),
    re.compile(r"^\s*(?:FAILED|ERROR)\s+\S"),
    # `error:` / `fatal:` 只认行首(可带一个 `工具名:` 前缀,如 `uv: error:`)—— 不再认行中任意位置的 `error:`
    # (台账 #1226:`hook error:`、被 cat 出来的源码 / 注释里的 `error:` 都被当成报错)· 半角 / 全角冒号(全角写转义 · 防格式化丢字)
    re.compile("(?i)^\\s*(?:[\\w.-]+:\\s+)?(?:error|fatal)\\b\\s*[:\uff1a]"),
    re.compile(
        r"(?i)command not found|not recognized as|No module named|Permission denied|拒绝访问"
    ),
    # `BLOCKED` 要有词尾且后面不是赋值:`scripts/git_hooks/pre-commit` 里的 `BLOCKED=$(` 是变量赋值(台账 #1226 ②)
    re.compile(r"^\s*(?:❌|🔴|\[FAIL|\[ERROR|BLOCKED\b(?!\s*=))"),
)


_FAILED_HEAD_RE = re.compile(
    r"Exit code [1-9]|Traceback \(most recent call last\)|exit status [1-9]"
)

#: 宿主 / 运行环境自己的报错(不是项目缺陷 · 独立评审 2026-10-29 #6):子代理调了主会话专用工具、
#: 用户拒绝 / 打断工具调用、工具参数校验、「先读再改」类工具守门 —— 数它们只会把「谁在跑子代理 /
#: 谁点了拒绝」当成项目缺陷转待办。只认这几种确切写法(项目自己的 hook 拦截**单列成拦截次数** · 见 `_HOOK_BLOCK_HEAD_RE`)
_HOST_NOISE_RE = re.compile(
    r"you are a subagent|doesn't want to proceed|tool use was rejected|Request interrupted by user"
    r"|InputValidationError|<tool_use_error>|has not been read yet|has been modified since read"
)

#: 钩子拦截(台账 #1226 · #1175~#1177 三条机器行全是误报):工具结果开头形如
#: `PreToolUse:Edit hook error: [python …/rule_write_guard.py]: …` / `PostToolUse:Bash hook blocking error from command: …`
#: (2026-11 真转录两种写法)。只认行首这一种确切写法;命中 ⇒ 记「拦截次数」,不进报错键,也不是绕路
_HOOK_BLOCK_HEAD_RE = re.compile(
    r"^\s*(?P<event>PreToolUse|PostToolUse|UserPromptSubmit|Stop|SubagentStop|SessionStart)"
    r"(?::(?P<tool>\S+))?\s+hook\s+(?:blocking\s+)?error\b"
)
#: 只读数、不进 `judge` 的键前缀
READING_ONLY_PREFIXES = ("hook_block:",)
_HOOK_LABEL_RES = (re.compile(r"(\w+)\.py\b"), re.compile(r"🔴\s*(\w+)"))
#: 命令失败的长输出只在最后这么多行里找报错行(链式命令末段失败时,前面常是 cat / grep 打出来的文件内容)
ERROR_TAIL_LINES = 15

#: 拦截之后的绕开动作用(只在同一份转录里先被拦、后做才算)
_CLAIM_OVERRIDE = "[断言已核]"
_WRITE_TOOLS = frozenset({"Write", "Edit", "MultiEdit", "NotebookEdit"})


def normalize_error(line: str) -> str:
    """报错首行归一:引号内容 / 路径 / 十六进制 / 数字 → 占位 · 压空白 · 截 120."""
    s = line.strip()
    s = re.sub(r"\\[uU][0-9a-fA-F]{4,8}|\\x[0-9a-fA-F]{2}", "<u>", s)  # 同一类编码错只差字符码
    s = re.sub(r"(['\"`]).*?\1", "<q>", s)
    s = re.sub(r"[A-Za-z]:[\\/][^\s:]+|(?:/[\w.-]+){2,}", "<path>", s)
    s = re.sub(r"0x[0-9a-fA-F]+|\b[0-9a-f]{8,}\b", "<hex>", s)
    s = re.sub(r"\d+(?:[.:/-]\d+)*", "#", s)
    return re.sub(r"\s+", " ", s)[:120]


def first_error_line(text: str, *, tail_only: bool = False) -> str | None:
    """报错首行 · `tail_only` ⇒ 只在最后 `ERROR_TAIL_LINES` 行里找(命令失败的长输出:前面常是 cat 出来的源码 · 台账 #1226 ②)."""
    lines = (text or "").splitlines()
    for ln in lines[-ERROR_TAIL_LINES:] if tail_only else lines[:400]:
        s = ln.strip()
        if len(s) >= 6 and any(r.search(s) for r in _ERR_LINE_RES):
            return s[:240]
    return None


def hook_block_key(text: str) -> tuple[str, str] | None:
    """工具结果是「钩子按设计拦下」⇒ (`hook_block:<事件>:<工具>:<钩子>`, 钩子名);不是 ⇒ None."""
    m = _HOOK_BLOCK_HEAD_RE.match(text or "")
    if not m:
        return None
    head = (text or "")[:400]
    label = next((lm.group(1) for r in _HOOK_LABEL_RES if (lm := r.search(head))), "?")
    return f"hook_block:{m.group('event')}:{m.group('tool') or '*'}:{label}", label


def _written_text(name: str, inp: dict[str, Any]) -> str:
    """Write / Edit / MultiEdit 这次写进去的文字."""
    if name == "Write":
        return str(inp.get("content") or "")
    if name == "Edit":
        return str(inp.get("new_string") or "")
    if name == "MultiEdit":
        return "\n".join(str((e or {}).get("new_string") or "") for e in (inp.get("edits") or []))
    return ""


def bash_writes_path(cmd: str, base: str) -> bool:
    """Bash 命令有没有往文件名 `base` 写:重定向 / tee / cp·mv 目的地 / sed -i / PowerShell 写 / python open(…,'w')·write_text.

    读(cat / grep / `cp 它 别处`)不算 —— 只认「它是写入目标」的写法;判不出的写法(变量拼路径 · 别名)漏掉。
    """
    if not base or base.lower() not in cmd.lower():
        return False
    b = re.escape(base)
    tgt = rf"""[^\s"'|;&<>]*{b}"""
    pats = (
        rf"""(?<![0-9&])>>?\s*["']?{tgt}""",
        rf"""\btee\b(?:\s+-a)?\s+["']?{tgt}""",
        rf"""\b(?:cp|mv)\b[^\n;|&]*?\s["']?{tgt}["']?\s*(?:$|[;&|])""",
        rf"""\bsed\b[^\n;|&]*\s-\w*i\w*\b[^\n;|&]*{tgt}""",
        rf"""\b(?:Set-Content|Add-Content|Out-File)\b[^\n;|&]*{tgt}""",
        rf"""\bopen\(\s*[rfb]*["'][^"']*{b}["']\s*,\s*["'][wa]""",
        rf"""{b}["']\s*\)\s*\.write_(?:text|bytes)\(""",
    )
    return any(re.search(p, cmd, re.IGNORECASE | re.MULTILINE) for p in pats)


def bypass_after_block(
    name: str, inp: dict[str, Any], blocked_bases: set[str], claim_blocked: bool
) -> list[tuple[str, str]]:
    """同一份转录里**先被钩子拦过**之后的这一步算不算绕开 → [(键, 例句)](纯函数 · 台账 #1226).

    三种:Bash 往被拦的同一路径写(钩子只拦 Write / Edit · Bash 写能绕过去)· claim_needs_check 拦下后写入带 `[断言已核]` 整体放行 ·
    改 `docs/hook_waivers.yaml` 台账(拦下之后的唯一出口 · 但每写一条就是一次绕开)。`SKIP_*=1` / `--no-verify` 在固定写法那一类。
    """
    out: list[tuple[str, str]] = []
    if name == "Bash":
        cmd = str(inp.get("command") or "")
        if any(bash_writes_path(cmd, b) for b in blocked_bases):
            out.append(("bash_write_blocked_path", cmd))
        if bash_writes_path(cmd, "hook_waivers.yaml"):
            out.append(("hook_waivers_edit", cmd))
    elif name in _WRITE_TOOLS:
        path = str(inp.get("file_path") or inp.get("notebook_path") or "").replace("\\", "/")
        if path.endswith("hook_waivers.yaml"):
            out.append(("hook_waivers_edit", path))
        if claim_blocked and _CLAIM_OVERRIDE in _written_text(name, inp):
            out.append(("claim_override", path))
    return out


def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    out: list[str] = []
    if isinstance(content, list):
        for x in content:
            if isinstance(x, dict):
                if x.get("type") == "text":
                    out.append(str(x.get("text") or ""))
                elif x.get("type") == "tool_result":
                    out.append(_text_of(x.get("content")))
    return "\n".join(out)


def _parse_ts(ts: str) -> datetime | None:
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def scan_transcripts(files: list[Path], since: datetime) -> dict[str, dict[str, Any]]:
    """转录 → {类:键: {sessions: set, events: int, example: str}}(纯读文件 · 按 sessionId 计会话 · 按 id 去重事件).

    `events` = 去重后的事件数(钩子拦截键的「拦截次数」就读它);同一份转录里先被钩子拦、后做的绕开动作记 `bypass:*`。
    """
    agg: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"sessions": set(), "events": 0, "example": ""}
    )
    seen_ids: set[str] = set()
    seen_txt: set[tuple[str, int]] = set()
    #: tool_use id → (写类工具名, 目标路径) · 钩子拦截的结果回来时据此知道「拦的是哪个路径」
    uses: dict[str, tuple[str, str]] = {}

    def hit(key: str, sid: str, example: str) -> None:
        a = agg[key]
        a["sessions"].add(sid)
        a["events"] += 1
        if not a["example"]:
            a["example"] = example[:240]

    for f in files:
        # 「先被拦、后做」只在同一份转录内成立(每份转录自己按时间顺序 · 跨文件无序 ⇒ 状态不跨文件)
        blocked_bases: set[str] = set()
        claim_blocked = False
        any_block = False
        try:
            fh = f.open(encoding="utf-8", errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                if '"assistant"' not in line and '"user"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                ts = _parse_ts(str(d.get("timestamp") or ""))
                if ts is None or ts < since:
                    continue
                sid = str(d.get("sessionId") or f.stem)
                content = (d.get("message") or {}).get("content")
                if not isinstance(content, list):
                    continue
                if d.get("type") == "assistant":
                    mid = str((d.get("message") or {}).get("id") or d.get("uuid") or "")
                    for bi, x in enumerate(content):
                        if not isinstance(x, dict):
                            continue
                        if x.get("type") == "tool_use":
                            tid = str(x.get("id") or "")
                            if tid and tid in seen_ids:
                                continue
                            seen_ids.add(tid)
                            name = str(x.get("name") or "")
                            raw_inp = x.get("input")
                            inp: dict[str, Any] = raw_inp if isinstance(raw_inp, dict) else {}
                            cmd = str(inp.get("command") or "")
                            for k, rx in _WORKAROUND_RES.items():
                                if cmd and rx.search(cmd):
                                    hit(f"workaround:{k}", sid, cmd)
                            if tid and name in _WRITE_TOOLS:
                                uses[tid] = (
                                    name,
                                    str(inp.get("file_path") or inp.get("notebook_path") or ""),
                                )
                            if any_block:
                                for bk, ex in bypass_after_block(
                                    name, inp, blocked_bases, claim_blocked
                                ):
                                    hit(f"bypass:{bk}", sid, ex)
                        elif x.get("type") == "text":
                            if (mid, bi) in seen_txt:
                                continue
                            seen_txt.add((mid, bi))
                            tx = str(x.get("text") or "")
                            for m in _PUNT_RE.finditer(tx):
                                lo, hi = max(0, m.start() - 80), min(len(tx), m.end() + 80)
                                hit(f"punt:{m.group(0).lower()}", sid, tx[lo:hi])
                elif d.get("type") == "user":
                    for x in content:
                        if not isinstance(x, dict) or x.get("type") != "tool_result":
                            continue
                        tid = "r:" + str(x.get("tool_use_id") or "")
                        if tid in seen_ids:
                            continue
                        seen_ids.add(tid)
                        txt = _text_of(x.get("content"))
                        # 只认「命令真失败了」的结果(is_error · 或开头报非零退出 / Traceback)—— 普通读文件 / grep 的结果里
                        # 满是 `logger.error(` 这类代码字样,全扫会把它们当报错(原型首跑噪声的大头)
                        failed = bool(x.get("is_error")) or bool(_FAILED_HEAD_RE.search(txt[:600]))
                        if failed and _HOST_NOISE_RE.search(txt[:600]):
                            continue  # 宿主报错不是项目缺陷(见 _HOST_NOISE_RE)
                        hb = hook_block_key(txt)
                        if hb:
                            # 钩子按设计拦下 ⇒ 记「拦截次数」(`hook_block:*` · judge 不碰),不是报错也不是绕路(台账 #1226)
                            key, label = hb
                            hit(key, sid, txt)
                            any_block = True
                            claim_blocked = claim_blocked or label == "claim_needs_check"
                            use = uses.get(str(x.get("tool_use_id") or ""))
                            if use and key.startswith("hook_block:PreToolUse:") and use[1]:
                                blocked_bases.add(
                                    use[1].replace("\\", "/").rsplit("/", 1)[-1].lower()
                                )
                            continue
                        # 命令失败的长输出(`Exit code N` · Traceback)只在尾部找报错行:链式命令末段失败时前面是 cat 出来的源码
                        tail = bool(_FAILED_HEAD_RE.search(txt[:600]))
                        el = first_error_line(txt, tail_only=tail) if failed else None
                        if el:
                            hit(f"error:{normalize_error(el)}", sid, el)
    return dict(agg)


def transcript_files(since: datetime, root: Path | None = None) -> list[Path]:
    """近窗内改过的转录文件(主 + 子代理 + 各工作树)."""
    base = root or PROJECTS_DIR
    cutoff = since.timestamp()
    out: list[Path] = []
    for proj in sorted(base.glob(PROJECT_GLOB)) if base.exists() else []:
        for f in proj.rglob("*.jsonl"):
            try:
                if f.stat().st_mtime >= cutoff:
                    out.append(f)
            except OSError:
                continue
    return out


def _state_path() -> Path:
    override = os.environ.get("CHINA_INVEST_STATE_DIR")
    return (Path(override) if override else ROOT / ".state") / "workaround_counter.json"


def judge(
    hist: dict[str, dict[str, dict[str, Any]]],
    *,
    new_min: int = NEW_MIN_SESSIONS,
    streak_days: int = STREAK_DAYS,
    streak_min: int = STREAK_MIN_SESSIONS,
) -> list[dict[str, Any]]:
    """纯函数:按日的 {键: {n, example}} 历史 → 该转待办的键(新出现 / 连续)."""
    days = sorted(hist)
    if not days:
        return []
    today = days[-1]
    out: list[dict[str, Any]] = []
    for key, rec in hist[today].items():
        if key.startswith(READING_ONLY_PREFIXES):
            continue  # 钩子拦截次数是读数,不是缺陷:不转待办(台账 #1226)
        n = int(rec.get("n") or 0)
        prior = [d for d in days[:-1] if key in hist[d]]
        first = min([*prior, today])
        why = None
        if not prior and n >= new_min:
            why = f"新出现 · 今天 {n} 个会话"
        else:
            recent = days[-streak_days:]
            if len(recent) == streak_days and all(
                int((hist[d].get(key) or {}).get("n") or 0) >= streak_min for d in recent
            ):
                why = f"连续 {streak_days} 天每天 ≥{streak_min} 个会话(今天 {n})"
        if why:
            out.append(
                {"key": key, "why": why, "first": first, "n": n, "example": rec.get("example", "")}
            )
    return out


_KIND_LABEL = {
    "workaround": "固定绕开写法",
    "error": "同一报错首行",
    "punt": "「不是本次」类措辞",
    "bypass": "钩子拦截之后的绕开动作",
}


def run_workaround_counter(
    now: datetime | None = None, *, file_pending: bool = True
) -> dict[str, Any]:
    n = now or datetime.now(_BJ)
    since = n - timedelta(hours=WINDOW_HOURS)
    files = transcript_files(since)
    agg = scan_transcripts(files, since)
    day = n.astimezone(_BJ).date().isoformat()
    try:
        hist = json.loads(_state_path().read_text(encoding="utf-8"))
        if not isinstance(hist, dict):
            hist = {}
    except (OSError, ValueError) as e:
        if not isinstance(e, FileNotFoundError):  # 首跑没有状态文件是正常态,不告警
            logger.warning(
                f"workaround_counter · 历史状态文件读坏 ⇒ 按空历史重建并覆盖写回,30 天趋势丢失 · "
                f"{type(e).__name__}: {e!s:.100}"
            )
        hist = {}
    hist[day] = {
        k: {
            "n": len(v["sessions"]),
            "events": int(v.get("events") or len(v["sessions"])),
            "example": v["example"],
        }
        for k, v in agg.items()
    }
    cut = (n.astimezone(_BJ).date() - timedelta(days=_HISTORY_KEEP_DAYS)).isoformat()
    hist = {d: v for d, v in hist.items() if d >= cut}
    try:
        _state_path().parent.mkdir(parents=True, exist_ok=True)
        _state_path().write_text(json.dumps(hist, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        logger.warning(f"workaround_counter · 历史写失败 · {e}")
    # 🔴 首跑预热(独立评审 2026-10-29 #6):历史里没有今天之前的任何一天 ⇒ 每个键都算「新出现」,
    #    一次灌几十条待办 ⇒ 这一份只建基线、不转待办(第二天起「新出现」才有意义)
    warmup = not any(d < day for d in hist)
    flagged = [] if warmup else judge(hist)
    filed: list[dict[str, Any]] = []
    if file_pending and flagged:
        try:
            from src.db.pending_work import file_machine_defect
            from src.db.pool import db_session

            with db_session() as conn:
                for x in flagged:
                    kind, _, norm = x["key"].partition(":")
                    got = file_machine_defect(
                        conn,
                        job="workaround_counter",
                        key=x["key"],
                        title=f"绕路计数 · {_KIND_LABEL.get(kind, kind)}「{norm[:80]}」{x['why']}",
                        evidence=f"{day} · {x['why']} · 例:{x['example'][:300]}",
                        first_seen=date.fromisoformat(x["first"]),
                    )
                    filed.append({**got, "key": x["key"]})
        except Exception as e:  # noqa: BLE001 · 出口失败如实返回(job 软失败链会报)
            logger.warning(f"workaround_counter · 转待办失败 · {type(e).__name__}: {e!s:.120}")
            return {
                "files": len(files),
                "keys": len(agg),
                "flagged": len(flagged),
                "error": str(e)[:200],
            }
    # 钩子拦截次数(读数 · 不转待办):当天各 `hook_block:*` 键的事件数合计 + 前几名
    blocks = {
        k: int(r.get("events") or r.get("n") or 0)
        for k, r in hist[day].items()
        if k.startswith(READING_ONLY_PREFIXES)
    }
    res = {
        "files": len(files),
        "sessions": len({s for v in agg.values() for s in v["sessions"]}),
        "keys": len(agg),
        "flagged": len(flagged),
        "warmup": warmup,
        "filed": filed[:30],
        "hook_blocks": sum(blocks.values()),
        "hook_blocks_top": dict(sorted(blocks.items(), key=lambda kv: -kv[1])[:8]),
    }
    logger.info(f"workaround_counter · {res}")
    return res


@scheduled_job(
    trigger="cron",
    operation="workaround_counter",
    trading_day_only=False,  # 开发会话不挑交易日
    hour=7,
    minute=20,
)
def job_workaround_counter() -> dict[str, Any]:
    """北京 07:20 每日 · 扫近 24h 会话转录数绕路 · 新出现 / 连续 3 天 ⇒ 自动转待办(系统维护会处置)."""
    return run_workaround_counter()


__all__ = [
    "WORKAROUND_PATTERNS",
    "PUNT_PHRASES",
    "bash_writes_path",
    "bypass_after_block",
    "first_error_line",
    "hook_block_key",
    "judge",
    "normalize_error",
    "run_workaround_counter",
    "scan_transcripts",
    "transcript_files",
]
