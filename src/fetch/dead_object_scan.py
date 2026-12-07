"""死对象扫描 · 0-LLM 日跑(AUDIT-2026-10-29 M6 / §4.2 · 治「job / 测试 / 检查器只增不减,没有生命周期」).

三件,都**只转待办不动手**(删代码要过开发会话 + 合入门;人判 dropped 即永不再登):

① **停用 job 的回滚窗到期**:`@scheduled_job(enabled=False)` 在册的 job,停用日(那一行 `enabled=False` 的 `git blame` 提交日 ·
   取不到退回 `disabled_reason` 里最晚的日期)+ `ROLLBACK_DAYS` 天到期 ⇒ 转待办「回滚窗已过 ⇒ 删代码(git 可找回)」。
   此前「停用可回滚」没有到期日 ⇒ 24 个停用里约 19 个停在 09-25 / 26 永久挂着(审计 §4.2)。
② **自检台账行点名的文件已不存在**:复用 `scripts/gen_system_map.collect_checkers`(CHECKERS.md 的同一把尺 · ORPHAN =
   判读文本点名的文件已删而文本没跟上 · 带退役标记的 RETIRED 不算)⇒ 转待办「改现况列或删行」。
③ **测试里的死对象**:a) 测试源码里写死的仓内路径(`src/…py` · `docs/…md` …)已不存在;b) `monkeypatch.setattr("src.x.y.attr")`
   点名的模块 / 符号已不存在;c) 反向断言(`"<旧句>" not in …`)的旧句已登进 `config/rule_registry.yaml` 的退役说法 ——
   规则登记表审计已全仓扫它,这条测试是重复看守(DEC-314 · 审计 §4.2:51 个反向断言待逐个核)⇒ 按测试文件一条待办「该删」。
   🔴 重复的前提是「审计真会报这句」:先过审计**同一个**豁免函数(`audit_rule_registry.doc_line_annotated` · 旧句后同一句内接「→ / ⇒」
   的句子审计放行),被豁免的那一句回潮时审计不响 ⇒ 这条测试是唯一看守,不报(台账 #1227 · #1191 误判)。

④ **对象登记表**(重大修复 W9 · DEC-338):起子进程跑 `scripts/audit_object_registry.py --census --json`(同合入门 `RULE_GATE`
   那一行 · 不在调度器进程里解析全仓)每天一次;红项按对象一条待办「改载体 / 补登记 / 写 keep」;子进程跑不成 / 输出读不懂 ⇒
   一条「今天没核」(读不到按红算)。转待办每条一个事务 / 保存点,一条坏的不连坐别的件。

⚠️ 判据无法区分的情况(如实):① 停用日以「`enabled=False` 那一行最后一次被改」为准,同一行后来改过别的字就会被推迟;
② 路径字面量可能是故意钉「这个文件不许回来」的反向守卫 —— 同行带 `not` + `exists` / `assert not` / `tmp` 的跳过,别的写法会误报
(转待办由人判,判 dropped 不再登);③ 反向断言被登记表覆盖 ≠ 这条测试没有别的作用(可能同时钉了正向句)—— 只列出来给人删。
"""

from __future__ import annotations

import inspect
import re
import subprocess
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
_BJ = timezone(timedelta(hours=8))

#: 停用 job 的回滚窗(天)· 默认停用后 30 天到期(登记 `constant_registry:lifecycle.ROLLBACK_DAYS` · 用户 10-29 拍板默认值)
ROLLBACK_DAYS = 30
_JOB = "dead_object_scan"
_DATE_RE = re.compile(r"20\d{2}-\d{2}-\d{2}")
#: Windows 上 pm2 起的 scheduler 每拉一次 git 子进程都会闪一个控制台窗(独立评审 2026-10-29 #8)⇒ 不建窗;
#: 非 Windows 没有这个常量 ⇒ 0(POSIX 上 creationflags 必须是 0)
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_TEST_PATH_RE = re.compile(
    r"[\"']((?:src|scripts|docs|config|cowork-projects-source|backups|knowledge-base|tests)/[\w./-]+\.(?:py|md|yaml|yml|json|txt|cmd|bat))[\"']"
)
_SETATTR_STR_RE = re.compile(r"monkeypatch\.setattr\(\s*[\"'](src(?:\.\w+)+)[\"']")
_REVERSE_RE = re.compile(r"[\"']([^\"'\n]{6,})[\"']\s+not\s+in\s+")
#: 行尾写「非重复看守」= 这条反向断言核的不是文件文本(如运行时渲染出的页面 · 库里旧行可能带旧说法)
#: ⇒ 登记表审计看不到它 ⇒ 不算重复看守(12-04 · test_rd_e2_stage2_pg 记分卡页旧列名那一条)
_REVERSE_SKIP = re.compile(
    r"\btmp|assert\s+not\b|not\s+\(?[\w.()/\"' ]*\.exists\(|\.exists\(\)\s+is\s+False|非重复看守"
)
#: 路径字面量只在「这一行真去读它」时才算引用(测试里大量合成路径 `src/x.py` 是喂给被测函数的输入,不是引用 · 首跑实测 25 条里 20+ 条是它)
_READS_FILE = re.compile(
    r"read_text\(|read_bytes\(|\bopen\(|\.stat\(\)|import_module\(|spec_from_file_location\("
)
#: 一眼可判的合成文件名
_SYNTHETIC = re.compile(
    r"(?:^|/)(?:x|y|z|a|b|c|nope|whatever|demo|test_demo|itest[\w]*|fake[\w]*|dummy[\w]*)\.\w+$"
)


# ════════════════════════════════════════════════════════════════
# ① 停用 job 回滚窗
# ════════════════════════════════════════════════════════════════


def _git_line_date(path: Path, lineno: int) -> date | None:
    try:
        out = subprocess.run(
            ["git", "blame", "-L", f"{lineno},{lineno}", "--porcelain", "--", str(path)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
            creationflags=_NO_WINDOW,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"^committer-time (\d+)$", out, re.M)
    if not m:
        return None
    return datetime.fromtimestamp(int(m.group(1)), tz=_BJ).date()


def disabled_since(src_path: Path, operation: str, reason: str | None) -> tuple[date | None, str]:
    """停用日 + 来源(`git blame` 那一行 `enabled=False` / 理由里的日期 / 取不到)."""
    try:
        lines = src_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    for i, ln in enumerate(lines):
        if f'operation="{operation}"' in ln or f"operation='{operation}'" in ln:
            for j in range(max(0, i - 12), min(len(lines), i + 16)):
                if re.search(r"\benabled\s*=\s*False", lines[j]):
                    d = _git_line_date(src_path, j + 1)
                    if d is not None:
                        return d, "git blame(enabled=False 那一行)"
            break
    dates = sorted(_DATE_RE.findall(reason or ""))
    if dates:
        try:
            return date.fromisoformat(dates[-1]), "停用理由里最晚的日期"
        except ValueError:
            pass
    return None, "取不到"


def expired_disabled_jobs(today: date, jobs: list[Any] | None = None) -> list[dict[str, Any]]:
    if jobs is None:
        from src.scheduler.registry import collect_registered

        jobs = [j for j in collect_registered(include_disabled=True) if not j.enabled]
    out: list[dict[str, Any]] = []
    for j in jobs:
        try:
            src = Path(inspect.getsourcefile(inspect.unwrap(j.func)) or "")
        except (TypeError, OSError):
            src = Path()
        since, how = disabled_since(src, j.operation, j.disabled_reason)
        due = since + timedelta(days=ROLLBACK_DAYS) if since else None
        if due is None or today > due:
            rel = (
                str(src.relative_to(ROOT)).replace("\\", "/")
                if src.is_absolute() and ROOT in src.parents
                else str(src)
            )
            out.append({"op": j.operation, "file": rel, "since": since, "how": how, "due": due})
    return out


# ════════════════════════════════════════════════════════════════
# ② 自检台账 ORPHAN 行
# ════════════════════════════════════════════════════════════════


def orphan_selfcheck_rows() -> list[dict[str, Any]]:
    from scripts.gen_system_map import collect_checkers

    return [r for r in collect_checkers([]) if r.get("status") == "ORPHAN"]


# ════════════════════════════════════════════════════════════════
# ③ 测试里的死对象
# ════════════════════════════════════════════════════════════════


def _symbol_alive(dotted: str, root: Path = ROOT) -> bool:
    """`src.a.b.attr` → 模块文件在 ∧ 文件里定义了 attr(def / class / 赋值 / import as)· 模块本身被点名时只核文件."""
    parts = dotted.split(".")
    for k in range(len(parts), 0, -1):
        mod = root.joinpath(*parts[:k])
        f = mod.with_suffix(".py") if not (mod / "__init__.py").exists() else mod / "__init__.py"
        if f.exists():
            if k == len(parts):
                return True
            attr = parts[k]
            txt = f.read_text(encoding="utf-8", errors="replace")
            # 定义 / 赋值 / 再导出(多行 `from .x import (\n  attr,\n)` 也算)⇒ 名字作为整词出现即算在
            return bool(re.search(rf"\b{re.escape(attr)}\b", txt))
    return False


def _retired_phrases(root: Path = ROOT) -> set[str]:
    import yaml

    try:
        data = (
            yaml.safe_load((root / "config" / "rule_registry.yaml").read_text(encoding="utf-8"))
            or {}
        )
    except (OSError, ValueError) as e:
        logger.warning(
            f"dead_object_scan · rule_registry.yaml 读失败 ⇒ 退役句表为空,死测试扫描会读成「没发现退役句」 · "
            f"{type(e).__name__}: {e!s:.100}"
        )
        return set()
    rules = data.get("rules") if isinstance(data, dict) else data
    out: set[str] = set()
    for r in rules or []:
        if isinstance(r, dict):
            out |= {
                " ".join(str(p).split()) for p in r.get("retired_phrases") or [] if str(p).strip()
            }
    return out


_AUDIT_MODS: dict[Path, Any] = {}


def _audit_module(root: Path) -> Any | None:
    """按文件路径载入 `scripts/audit_rule_registry.py`(scripts 不是包 · 与 `rule_currency_digest` 同一载法)· 载不了 ⇒ None."""
    import importlib.util
    import sys

    if root in _AUDIT_MODS:
        return _AUDIT_MODS[root]
    mod = None
    try:
        path = root / "scripts" / "audit_rule_registry.py"
        name = f"_dos_audit_rule_registry_{abs(hash(str(root)))}"
        spec = importlib.util.spec_from_file_location(name, path)
        if spec is not None and spec.loader is not None:
            mod = importlib.util.module_from_spec(spec)
            sys.modules[name] = mod  # 先登再执行(脚本里的 dataclass 按模块名回查注解)
            spec.loader.exec_module(mod)
    except Exception as e:  # noqa: BLE001 · 载不了 ⇒ 退回不核豁免(照旧报 · 宁多报不静默)
        logger.warning(
            f"dead_object_scan · 登记表审计载不了,反向断言重复看守不核审计豁免 · {type(e).__name__}: {e!s:.100}"
        )
        mod = None
    _AUDIT_MODS[root] = mod
    return mod


def audit_would_flag(literal: str, phrases: set[str], root: Path = ROOT) -> bool:
    """规则登记表审计(`scripts/audit_rule_registry.py`)若在文档里读到这句,会不会报它 —— 反向断言「重复看守」的前提.

    🔴 台账 #1227(#1191 误判):审计对「旧句后(同一句内)接 → / ⇒ 新说法」的文档句放行(`doc_line_annotated` · 约 :497 行),
    这类句子回潮时审计不响 ⇒ 那条反向断言是**唯一**看守,不是重复。这里用审计**同一个**豁免函数逐个命中点核:
    每个命中都被审计豁免 ⇒ 审计看不见它 ⇒ 不算重复;只要有一个命中审计会报 ⇒ 重复(审计已全仓扫)。
    载不了审计 / 一个命中点都没找到(退役说法被反引号 / 加粗拆开)⇒ 返 True(沿用旧判 · 宁多报不静默)。
    """
    arr = _audit_module(root)
    if arr is None:
        return True
    text = arr.plain(literal)
    found = False
    for p in phrases:
        pp = arr.plain(p)
        if not pp:
            continue
        pos = text.find(pp)
        while pos >= 0:
            found = True
            if not arr.doc_line_annotated(text, pos, len(pp)):
                return True
            pos = text.find(pp, pos + 1)
    return not found


def dead_test_objects(root: Path = ROOT) -> dict[str, dict[str, list[str]]]:
    """{测试文件: {dead_path: [...], dead_symbol: [...], dup_reverse: [...]}}(只收有发现的文件)."""
    phrases = _retired_phrases(root)
    out: dict[str, dict[str, list[str]]] = {}
    for f in sorted((root / "tests").rglob("*.py")):
        if "__pycache__" in f.parts:
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel = str(f.relative_to(root)).replace("\\", "/")
        if rel == "tests/unit/fetch/test_dead_object_scan.py":
            continue  # 它的假路径是造给扫描器看的 fixture(`#1048` `#1049` 误报)
        rec: dict[str, list[str]] = {"dead_path": [], "dead_symbol": [], "dup_reverse": []}
        for i, ln in enumerate(text.splitlines(), start=1):
            if _REVERSE_SKIP.search(ln):
                continue
            if _READS_FILE.search(ln):
                for p in _TEST_PATH_RE.findall(ln):
                    if not (root / p).exists() and "*" not in p and not _SYNTHETIC.search(p):
                        rec["dead_path"].append(f"L{i} {p}")
            for d in _SETATTR_STR_RE.findall(ln):
                if not _symbol_alive(d, root):
                    rec["dead_symbol"].append(f"L{i} {d}")
            for lit in _REVERSE_RE.findall(ln):
                norm = " ".join(lit.split())
                if (
                    norm in phrases or any(len(p) >= 6 and p in norm for p in phrases)
                ) and audit_would_flag(norm, phrases, root):
                    rec["dup_reverse"].append(f"L{i} 「{norm[:40]}」")
        if any(rec.values()):
            out[rel] = {k: v for k, v in rec.items() if v}
    return out


# ════════════════════════════════════════════════════════════════
# ④ 对象登记表(W9 · DEC-338 · W0-SPEC §8.4「日跑并进 dead_object_scan」)
# ════════════════════════════════════════════════════════════════

#: 对象登记表审计的子进程墙钟上限(全仓普查真仓约 20 ~ 40 秒 · 给足余量)
AOR_TIMEOUT_S = 900
_AOR_SCRIPT = ROOT / "scripts" / "audit_object_registry.py"


def _run_object_audit(root: Path) -> tuple[int, str, str]:
    """起一个**子进程**跑 `audit_object_registry.py --census --json`(第二轮回修 · 评审 J5:不在调度器进程里解析全仓 AST ——
    私有载入会在进程里留一份全仓语法树缓存,src 子集实测约 430 MB)· 返回 (退出码, stdout, stderr)."""
    import sys

    p = subprocess.run(  # noqa: S603 · 参数是本仓脚本路径与字面量
        [sys.executable, str(_AOR_SCRIPT), "--census", "--json", "--root", str(root)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=AOR_TIMEOUT_S,
        check=False,
        creationflags=_NO_WINDOW,
    )
    return p.returncode, p.stdout or "", p.stderr or ""


def _clean(s: str) -> str:
    """待办文本里去掉 NUL(被扫文件的行进证据 · NUL 会让写口 DataError)."""
    return s.replace("\x00", "")


def object_registry_items(today: date, root: Path = ROOT) -> list[dict[str, Any]]:
    """对象登记表结构核 + 活引用普查的红 ⇒ 按对象一条待办(同一对象天天红只更新证据)· 子进程跑不成 / 读不懂 ⇒ 一条「没核」."""
    import json

    try:
        rc, out, err = _run_object_audit(root)
    except (OSError, subprocess.SubprocessError) as e:
        rc, out, err = -1, "", f"{type(e).__name__}: {e!s:.200}"
    data: Any = None
    if rc in (0, 1):
        try:
            data = json.loads(out.strip().splitlines()[-1]) if out.strip() else None
        except (ValueError, IndexError):
            data = None
    if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
        tail = (err or out).strip().splitlines()[-3:]
        return [
            {
                "key": "object_registry:_error",
                "title": "对象登记表审计子进程跑不成 / 输出读不懂 ⇒ 今天没核(读不到按红算)",
                "evidence": _clean(f"{today} · rc={rc} · " + " ⏎ ".join(tail)[:600]),
                "first": today,
            }
        ]
    by_key: dict[str, list[dict[str, Any]]] = {}
    for f in data["findings"]:
        if isinstance(f, dict):
            by_key.setdefault(str(f.get("key")), []).append(f)
    items: list[dict[str, Any]] = []
    for key, fs in sorted(by_key.items()):
        codes = sorted({str(f.get("code")) for f in fs})
        ev = " · ".join(
            f"{f.get('code')} {f.get('where') or ''} {str(f.get('msg'))[:80]}".strip()
            for f in fs[:15]
        )
        items.append(
            {
                "key": f"object_registry:{key}"[:200],
                "title": _clean(
                    f"对象登记表 `{key}`:{len(fs)} 处红({' · '.join(codes)})⇒ 改载体 / 补登记 / 写 keep"
                ),
                "evidence": _clean(f"{today} · {ev}"),
                "first": today,
            }
        )
    return items


# ════════════════════════════════════════════════════════════════
# job
# ════════════════════════════════════════════════════════════════

_TEST_LABEL = {
    "dead_path": "写死的仓内路径已不存在",
    "dead_symbol": "monkeypatch 点名的模块 / 符号已不存在",
    "dup_reverse": "反向断言的旧句已登进规则登记表退役说法(登记表审计已全仓扫 · 这条是重复看守)",
}


def run_dead_object_scan(today: date | None = None, *, file_pending: bool = True) -> dict[str, Any]:
    d = today or datetime.now(_BJ).date()
    items: list[dict[str, Any]] = []
    try:
        for j in expired_disabled_jobs(d):
            since = j["since"].isoformat() if j["since"] else "取不到"
            items.append(
                {
                    "key": f"disabled_job:{j['op']}",
                    "title": f"停用 job `{j['op']}` 的回滚窗已过({ROLLBACK_DAYS} 天 · 停用于 {since})⇒ 删代码(git 可找回)",
                    "evidence": f"{d} · `{j['file']}` · 停用日来源:{j['how']} · 到期 {j['due'] or '—'}",
                    "first": j["due"] or d,
                }
            )
    except Exception as e:  # noqa: BLE001 · 一件失败不拖另两件
        logger.warning(f"dead_object_scan · ① 停用 job 失败 · {type(e).__name__}: {e!s:.120}")
    try:
        for r in orphan_selfcheck_rows():
            items.append(
                {
                    "key": f"selfcheck_orphan:{r['name'][:60]}",
                    "title": f"SYSTEM_SELF_CHECKS 行「{r['name'][:60]}」点名的文件已不存在 ⇒ 改现况列或删行",
                    "evidence": f"{d} · 段「{r.get('section')}」· 缺 {', '.join(r.get('missing') or [])[:300]}",
                    "first": d,
                }
            )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"dead_object_scan · ② 自检台账失败 · {type(e).__name__}: {e!s:.120}")
    try:
        for rel, rec in dead_test_objects().items():
            for kind, hits in rec.items():
                items.append(
                    {
                        "key": f"test_{kind}:{rel}",
                        "title": f"测试 `{rel}`:{_TEST_LABEL[kind]}({len(hits)} 处)⇒ 该删 / 该改",
                        "evidence": f"{d} · " + " · ".join(hits[:15]),
                        "first": d,
                    }
                )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"dead_object_scan · ③ 测试死对象失败 · {type(e).__name__}: {e!s:.120}")
    try:
        items += object_registry_items(d)
    except Exception as e:  # noqa: BLE001 · 审计器自己抛 ⇒ 记一条没核(读不到按红算)
        logger.warning(f"dead_object_scan · ④ 对象登记表失败 · {type(e).__name__}: {e!s:.120}")
        items.append(
            {
                "key": "object_registry:_error",
                "title": "对象登记表审计跑挂了 ⇒ 今天没核(读不到按红算)",
                "evidence": f"{d} · {type(e).__name__}: {e!s:.300}",
                "first": d,
            }
        )
    filed: list[dict[str, Any]] = []
    file_failed: list[str] = []
    if file_pending and items:
        try:
            from src.db.pending_work import file_machine_defect
            from src.db.pool import db_session

            with db_session() as conn:
                for it in items:
                    # 每条一个事务 / 保存点:一条坏条目只丢它自己,不连坐别的件(第二轮回修 · 评审 I-2)
                    try:
                        with conn.transaction():
                            got = file_machine_defect(
                                conn,
                                job=_JOB,
                                key=it["key"],
                                title=it["title"],
                                evidence=it["evidence"],
                                first_seen=it["first"],
                            )
                        filed.append({**got, "key": it["key"]})
                    except Exception as e:  # noqa: BLE001 · 记一笔接着登下一条
                        file_failed.append(it["key"])
                        logger.warning(
                            f"dead_object_scan · 转待办一条失败 {it['key'][:80]} · {type(e).__name__}: {e!s:.120}"
                        )
        except Exception as e:  # noqa: BLE001
            logger.warning(f"dead_object_scan · 转待办失败 · {type(e).__name__}: {e!s:.120}")
            return {"items": len(items), "error": str(e)[:200]}
    by_kind: dict[str, int] = {}
    for it in items:
        k = it["key"].split(":", 1)[0]
        by_kind[k] = by_kind.get(k, 0) + 1
    res = {
        "date": d.isoformat(),
        "items": len(items),
        "by_kind": by_kind,
        "filed": len(filed),
        "file_failed": len(file_failed),
    }
    logger.info(f"dead_object_scan · {res}")
    return res


@scheduled_job(
    trigger="cron",
    operation="dead_object_scan",
    trading_day_only=False,
    hour=18,
    minute=14,
)
def job_dead_object_scan() -> dict[str, Any]:
    """北京 18:14 每日(18:20 运维日报前)· 停用 job 到期 / 自检台账孤儿行 / 测试死对象 / 对象登记表红项 ⇒ 自动转待办(系统维护会处置)."""
    return run_dead_object_scan()


__all__ = [
    "ROLLBACK_DAYS",
    "dead_test_objects",
    "disabled_since",
    "expired_disabled_jobs",
    "object_registry_items",
    "orphan_selfcheck_rows",
    "run_dead_object_scan",
]
