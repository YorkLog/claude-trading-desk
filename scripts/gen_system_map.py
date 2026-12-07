"""系统全貌地图 · 机器生成附录(2026-08-12 建 · DEC-178)

为什么存在
----------
手写的清单必然漂(实证:SYSTEM_NOW 写 jobstore=132,真值 133;
`.claude/rules/development.md` 已为同一原因把 PROJECT_NAMING_AUTHORITY 改成纯引用式)。
凡是能从代码/DB 导出的,一律机器导出;手写只留判断性内容(为什么这么设计 / 边界在哪)。

跑法
----
    uv run python scripts/gen_system_map.py

输出 `docs/generated/*.md`(git 跟踪 · 新会话直接读)。

方法上的三个坑(上一轮两版审计脚本翻车的地方 · 改方法前先看这里)
-----------------------------------------------------------------
1. **MCP 工具是薄封装** —— SQL 在 `src/db/*.py`,只扫工具函数体必假阴性
   ⇒ 本脚本 AST 展开调用链深度 2。
2. **SQL 常在模块级常量里**(如 `src/db/intraday_path.py` 的 `FROM intraday_bars_daily`)
   ⇒ 函数索引必须并入所属模块的模块级字符串常量。⚠️ **这是粗粒度,有意保留**:同模块别的函数的 SQL
   也会算到它头上(例:`ifind_eod.call_batched` 带上该模块的 `INSERT INTO stocks` ⇒ 经它取数的几个只读工具
   在 `MCP_TOOLS.md` 显示「写 stocks」)。2026-09-28 实测两种精确挂法(只挂函数按名引用的常量 / 再加同模块
   传递调用到的)都会从 507 条连线里丢掉约 200 条,其中有真连线(`get_lhb_detail` ← `lhb_list` ·
   `query_pending_rulings` ← `event_inbox`)⇒ 不是直接替代;读 L2 列时,**只读工具名下的「写」先当粗粒度看**。
3. **同名函数合并 = 头号污染源** —— `_f` 在 17 个模块各有一份,并入各自模块常量后
   合并成 6.4 万字符、含全部 148 表,任何调它的工具都被判成读了所有表
   ⇒ 只索引「同名唯一 + 名字长度 >4」的函数。
   同理 alembic `versions/` 的 upgrade/downgrade 各 126 个同名,整目录排除。

改本脚本后**必须重跑 --verify**:内置 9 个案例反验(含 3 条反向),不过就别信输出。
"""

from __future__ import annotations

import argparse
import ast
import collections
import functools
import hashlib
import inspect
import pathlib
import re
import sys
from datetime import UTC
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[1]
# W0 合并核(2026-10-14):仓库根按脚本位置算 —— 硬写 "C:/trading-desk" 在 worktree / 集成分支里会把主树的 src 导进来(生成件照主树旧代码生成而不报错)
sys.path.insert(0, str(ROOT))
OUTDIR = ROOT / "docs" / "generated"

# MCP server 模块 -> build 函数 · 🔴 DEC-265 批 9(2026-10-03)起唯一清单住 `src.mcp_servers.CANONICAL_BUILDERS`
#   (生产 5 进程 · 本脚本 / mcp_tool_probe / sync_mcp_config_msix 同源 · 不抄第二份);第 18 个 server akshare-one 已随 DEC-230 下线
from src.mcp_servers import CANONICAL_BUILDERS  # noqa: E402

BUILDERS = [(mod, fn) for _key, mod, fn in CANONICAL_BUILDERS]

READ_KW = r"(?:FROM|JOIN|USING)"
WRITE_KW = r"(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM|COPY|TRUNCATE)"

#: 基础设施表 —— LLM 本来就不该读它们,「零消费方」是正确状态不是缺陷
INFRA_TABLES = {
    "alembic_version",
    "apscheduler_jobs",
    "alert_history",
    "system_config",
    "rule_registry",
    "feishu_outbox",
    "errors",
}

DECIDED_NOT_WIRED: dict[str, str] = {
    "ifind_industry_index_history": (
        "用户 2026-10-14 拍板登记不接(不删)· 板块指数日 K 由 `ths_concept_daily` 供数"
        "(1,661 个 `.TI` · 2025-01 起 · DEC-230 D3 `query_industry_index` 读它)· 本表 0018 建后从无写方"
    ),
}
DATE_COLS = (
    "trade_date",
    "report_date",
    "date",
    "as_of_date",
    "snapshot_date",
    "created_at",
    "recorded_at",
    "updated_at",
    "decided_at",
    "ann_date",
    "end_date",
)

HEADER = (
    "> 🤖 **机器生成 · 请勿手改** —— 改了下次跑就没了。\n"
    "> 生成命令 `uv run python scripts/gen_system_map.py` · 生成时刻 {ts}\n"
    "> 判断性内容(为什么这么设计 / 边界在哪)写在 `docs/MAP-*.md`,不写这里。\n"
)


# ---------------------------------------------------------------- job 注册表
def _import_job_modules() -> None:
    """复刻 scripts/scheduler/main.py Step 2 的 import(import 即注册)。"""
    import importlib

    mods = [
        "scripts.scheduler.update_consensus_tracking",
    ]
    for pkg, names in (
        (
            "src.fetch",
            "auction_trigger benchmark_jobs chip_persona close_trigger "
            "consensus_rc council_watchdog direction_health "
            "disclosure_date dst_cron_reminders early_footprint etf_quote_fetch event_sentinel evidence_pack "
            "holder_transfer_scan holdings_snapshot ifind_supplement "
            "ifind_token_monitor instructions_drift intel_jobs intraday_bars_archive "
            "intraday_bars_backfill intraday_jobs kill_materialize "
            "large_orders_job ledger_health market_fuse micro_proxy osint_supplement pool_gc "
            "position_guard position_risk_watch revisit_watch rule_budget schedule_reconcile "
            "sentiment_phase shareholders_refresh tn_returns_backfill "
            "trader_stats tushare_supplement tushare_token_monitor winrate_strata",
        ),
        (
            "src.scheduler",
            "cowork_pusher_job "
            "feishu_retry funnel_jobs mcp_data_probe mcp_health_check mcp_version_drift "
            "ops_jobs runtime_jobs silent_fail_verify skills_transcript_audit "
            "trigger_scan_job",
        ),
    ):
        mods += [f"{pkg}.{n}" for n in names.split()]
    for base in ("src/fetch", "src/scheduler"):
        for f in sorted((ROOT / base).glob("*.py")):
            if f.name.startswith("_"):
                continue
            try:
                if "@scheduled_job" not in f.read_text(encoding="utf-8"):
                    continue
            except OSError:
                continue
            mods.append(f"{base.replace('/', '.')}.{f.stem}")
    for m in dict.fromkeys(mods):  # 去重保序
        importlib.import_module(m)


def _cron_days(kw: dict[str, str]) -> str:
    """cron 的「哪几天」列:星期 + 月内日 + 月份都要印(只印 day_of_week 会把「每月 1-7 日」印成 daily)"""
    parts = []
    if "month" in kw:
        parts.append(f"{kw['month']} 月")
    if "day" in kw:
        parts.append(f"每月 {kw['day']} 日")
    if "day_of_week" in kw:
        parts.append(kw["day_of_week"])
    return " · ".join(parts) or "daily"


def collect_jobs() -> list[dict[str, Any]]:
    _import_job_modules()
    from src.scheduler.registry import collect_registered

    out = []
    # 🔴 `include_disabled=True`(DEC-203 第 3 步):停用的 job **必须仍然出现在生成文档里**。
    #    只列启用的话,一个 job 被停用后会从 JOBS.md 里凭空少一行 ——
    #    「它为什么没了 / 它的活谁接了」就没有任何机器面能回答,那正是「标退役」的最坏形态。
    for j in collect_registered(include_disabled=True):
        kw = {k: str(v) for k, v in j.trigger_kwargs.items()}
        out.append(
            {
                "operation": j.operation,
                "trigger": j.trigger,
                "trading_day_only": j.trading_day_only,
                "hour": kw.get("hour", ""),
                "minute": kw.get("minute", ""),
                "dow": _cron_days(kw),
                # 间隔型 job 的周期折成秒(装饰器可写 seconds / minutes / hours · 2026-10-16 前只认 seconds ⇒ 全部印成「?s」)
                "seconds": (
                    int(kw.get("seconds") or 0)
                    + int(kw.get("minutes") or 0) * 60
                    + int(kw.get("hours") or 0) * 3600
                )
                or "",
                "module": j.func.__module__,
                "doc": (j.func.__doc__ or "").strip().split("\n")[0][:110],
                "enabled": j.enabled,
                "disabled_reason": j.disabled_reason or "",
            }
        )
    return sorted(out, key=lambda r: r["operation"])


# ---------------------------------------------------------------- PG 表
def collect_tables() -> list[dict[str, Any]]:
    from src.db.pool import db_session

    rows: list[dict[str, Any]] = []
    with db_session() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT c.relname, c.relkind FROM pg_class c "
            "JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname='public' AND c.relkind IN ('r','v','m') ORDER BY c.relname"
        )
        objs = [(r["relname"], r["relkind"]) for r in cur.fetchall()]
        cur.execute(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema='public'"
        )
        cols: dict[str, set[str]] = {}
        for r in cur.fetchall():
            cols.setdefault(r["table_name"], set()).add(r["column_name"])

        for name, kind in objs:
            e: dict[str, Any] = {
                "name": name,
                "kind": {"r": "table", "v": "view", "m": "matview"}[kind],
                "ncols": len(cols.get(name, set())),
            }
            try:
                cur.execute(f'SELECT count(*) AS n FROM "{name}"')  # noqa: S608 · 名来自 pg_class
                row = cur.fetchone()
                e["rows"] = row["n"] if row else None
            except Exception:  # noqa: BLE001
                e["rows"] = None
                conn.rollback()
            dc = next((d for d in DATE_COLS if d in cols.get(name, set())), None)
            e["date_col"] = dc
            e["latest"] = None
            if dc and e.get("rows"):
                try:
                    cur.execute(f'SELECT max("{dc}") AS m FROM "{name}"')  # noqa: S608
                    mrow = cur.fetchone()
                    v = mrow["m"] if mrow else None
                    e["latest"] = str(v)[:19] if v is not None else None
                except Exception:  # noqa: BLE001
                    conn.rollback()
            rows.append(e)
    return rows


# ---------------------------------------------------------------- SQL 扫描
#: 模块级表名常量(`TABLE = "large_order_flow_5m"`)+ SQL 里 f-string 引用 `{TABLE}` —— DEC-287 L11:
#: 此前生成器看不见这种写法 ⇒ `large_order_flow_5m` 被印成「四条路径全无」假 🔴(写方 / MCP 读口其实都在)
_RE_TABLE_CONST = re.compile(
    r"^([A-Z_][A-Z0-9_]*)\s*(?::\s*str)?\s*=\s*[\"']([a-z_][a-z0-9_]*)[\"']\s*$", re.M
)


def expand_table_consts(text: str) -> str:
    """把 `{NAME}` 换成同文件里 `NAME = "表名"` 的值(只换全大写常量 · 纯函数)."""
    consts = dict(_RE_TABLE_CONST.findall(text))
    if not consts:
        return text
    return re.sub(r"\{([A-Z_][A-Z0-9_]*)\}", lambda m: consts.get(m.group(1), m.group(0)), text)


def scan_sql(text: str, tables: list[str]) -> tuple[set[str], set[str]]:
    reads: set[str] = set()
    writes: set[str] = set()
    text = expand_table_consts(text)
    for t in tables:
        if t not in text:
            continue
        if re.search(rf"{READ_KW}\s+{re.escape(t)}\b", text, re.IGNORECASE):
            reads.add(t)
        if re.search(rf"{WRITE_KW}\s+{re.escape(t)}\b", text, re.IGNORECASE):
            writes.add(t)
    return reads, writes


#: 函数段与所属模块常量的分隔行 —— 🔴 `called_names` 只解析这一行**之前**的函数段(2026-09-28 修):
#:    模块常量并进来的是**字符串的值**(SQL 原文 / 文案),拼在函数源码后面就不再是 Python ⇒ 整段 `ast.parse`
#:    失败、这个函数的调用名全丢 ⇒ `scan_mcp` 第二跳断掉,表只在第二跳 helper 里读的 MCP 工具被少报(L2 列偏低,
#:    会把有读方的表显成零读方)。修前现查:索引 3,723 个函数里 1,649 个因此丢调用名,生成器还打 SyntaxWarning 噪声。
#:    常量仍并在分隔行之后供 `scan_sql` 扫(坑 2 不变);分隔行本身是注释,不含任何表名。
_CONST_BLOB_SEP = "\n# ── 以下为所属模块的模块级字符串常量(只供 SQL 扫描 · 不参与调用名解析)──\n"


def build_func_index() -> dict[str, str]:
    """函数名 -> 源码(+ 分隔行 + 所属模块的模块级字符串常量)。见文件头「三个坑」与 `_CONST_BLOB_SEP`。"""
    idx: dict[str, list[str]] = {}
    for f in (ROOT / "src").rglob("*.py"):
        if "__pycache__" in f.parts or "versions" in f.parts:
            continue
        try:
            txt = f.read_text(encoding="utf-8", errors="ignore")
            tree = ast.parse(txt)
        except (OSError, SyntaxError):
            continue
        lines = txt.splitlines()
        consts: list[str] = []
        for stmt in tree.body:
            if isinstance(stmt, ast.Assign | ast.AnnAssign) and stmt.value is not None:
                v = stmt.value
                if isinstance(v, ast.Constant) and isinstance(v.value, str):
                    consts.append(v.value)
                elif isinstance(v, ast.JoinedStr | ast.BinOp):
                    consts.append("\n".join(lines[stmt.lineno - 1 : (stmt.end_lineno or 0)]))
        blob = "\n".join(consts)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                seg = "\n".join(lines[node.lineno - 1 : (node.end_lineno or node.lineno)])
                idx.setdefault(node.name, []).append(seg + _CONST_BLOB_SEP + blob)
    return {k: v[0] for k, v in idx.items() if len(v) == 1 and len(k) > 4}


def called_names(src: str) -> set[str]:
    # 只解析函数段 · 模块常量不是 Python(见 `_CONST_BLOB_SEP`)
    src = src.split(_CONST_BLOB_SEP, 1)[0]
    for candidate in (inspect.cleandoc(src), src.strip()):
        try:
            tree = ast.parse(candidate)
            break
        except SyntaxError:
            tree = None
    if tree is None:
        return set()
    out: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            fn = n.func
            if isinstance(fn, ast.Name):
                out.add(fn.id)
            elif isinstance(fn, ast.Attribute):
                out.add(fn.attr)
    return out


def _imported_src_names(txt: str) -> set[str]:
    """`from src.x import f as g` ⇒ {f}:别名调用(`g(...)`)在 `called_names` 里只剩 `g`,一跳要认的是 `f`.

    实证(2026-10-02 首跑 verify 案例 7 FAIL):`evidence_pack_render` 写的是
    `from src.db.game_state import stock_state_map as _gs_map` ⇒ 调用名 `_gs_map` 不在函数索引里,
    F0 博弈格这条真读边被漏掉 —— **导入了一个读表函数 = 用了它**,按导入名认。
    """
    try:
        tree = ast.parse(txt)
    except SyntaxError:
        return set()
    out: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and (n.module or "").startswith("src"):
            out |= {a.name for a in n.names if a.name != "*"}
    return out


def _defined_names(txt: str) -> set[str]:
    try:
        tree = ast.parse(txt)
    except SyntaxError:
        return set()
    return {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)}


def scan_code(
    tables: list[str], idx: dict[str, str] | None = None
) -> dict[str, dict[str, set[str]]]:
    """本地模块 × 表:直读(文本里有 `FROM <表>`)+ **一跳**(调用了 src 里某个**函数体**直读该表的函数).

    🔴 一跳为什么非加不可(2026-10-02 · DEC-261 批 3 后半 · 铁律 47.1 D4「量尺先量自己」):
    `stock_game_state_daily` 的真读方是 `evidence_pack_render`(F0 博弈格)/ `intel_jobs`(regime 国家队格)/
    `winrate_strata`(两维)/ `readiness_packs_job`(首屏)—— 它们全经 `src/db/game_state.py` 的读函数走,
    文本里一个表名都没有 ⇒ 旧量尺把它记成「`game_state.py` 自己读自己」= 零消费方。
    **方案验收「消费方矩阵新增行数 = 读方数」用的尺子本身少一跳,先修尺再量。**
    ⚠️ 只跳一步、只认**函数体**(不含所属模块的常量 blob):常量 blob 会把「调了 `wilson_interval`」
    记成「读了 evidence_pack 的几十张表」,那是更贵的假阳性(铁律 38④ 宽守卫误伤)。
    自己文件里定义的函数不算跳(那是直读,文本扫描已经算过)。
    """
    res: dict[str, dict[str, set[str]]] = {t: {"read": set(), "write": set()} for t in tables}
    files = list((ROOT / "src").rglob("*.py")) + list((ROOT / "scripts").rglob("*.py"))
    body_reads: dict[str, set[str]] = {}
    if idx:
        for nm, seg in idx.items():
            body = seg.split(_CONST_BLOB_SEP, 1)[0]
            r_, _w_ = scan_sql(body, tables)
            if r_:
                body_reads[nm] = r_
    for f in files:
        if {"archive", "__pycache__", "versions", "one_time", "_retired"} & set(f.parts):
            continue
        try:
            txt = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        r, w = scan_sql(txt, tables)
        rel = str(f.relative_to(ROOT)).replace("\\", "/")
        if body_reads:
            here = _defined_names(txt)
            for nm in (called_names(txt) | _imported_src_names(txt)) & set(body_reads):
                if nm not in here:
                    r |= body_reads[nm]
        for t in r:
            res[t]["read"].add(rel)
        for t in w:
            res[t]["write"].add(rel)
    return res


def scan_mcp(
    tables: list[str], idx: dict[str, str]
) -> tuple[dict[str, dict[str, set[str]]], list[dict[str, Any]]]:
    res: dict[str, dict[str, set[str]]] = {t: {"read": set(), "write": set()} for t in tables}
    meta: list[dict[str, Any]] = []
    for mod_name, builder in BUILDERS:
        mod = __import__(mod_name, fromlist=[builder])
        server = getattr(mod, builder)()
        for tobj in getattr(server, "_tool_manager").list_tools():  # noqa: B009
            fn = getattr(tobj, "fn", None)
            try:
                body = inspect.getsource(fn) if fn else ""
            except (OSError, TypeError):
                body = ""
            blob = body
            seen: set[str] = set()
            frontier = called_names(body)
            for _ in range(2):
                nxt: set[str] = set()
                for nm in frontier:
                    if nm in seen or nm not in idx:
                        continue
                    seen.add(nm)
                    blob += "\n" + idx[nm]
                    nxt |= called_names(idx[nm])
                frontier = nxt - seen
            r, w = scan_sql(blob, tables)
            desc_full = getattr(tobj, "description", "") or ""
            # 失败模式 4 兜底(动态表名):表名作函数参数传入时 SQL 扫描必漏,
            # 例 `_valuation_series("index_valuation_daily", …)` ⇒ query_index_valuation 被误判零读方。
            # MCP description 是 **LLM 真读的那份**,里面写着「查询 PG <表>」= 声明的消费意图。
            # 只在 SQL 扫描完全为空时启用,避免污染已经准确的结果(description 常提及别的工具/表)。
            if not r:
                r = {t for t in tables if re.search(rf"\bPG\s+{re.escape(t)}\b", desc_full)}
            for t in r:
                res[t]["read"].add(tobj.name)
            for t in w:
                res[t]["write"].add(tobj.name)
            meta.append(
                {
                    "server": mod_name.rsplit(".", 1)[-1],
                    "tool": tobj.name,
                    "reads": sorted(r),
                    "writes": sorted(w),
                    "desc": (getattr(tobj, "description", "") or "").strip().split("\n")[0][:120],
                    # v6-E:description 全文哈希 —— description 是 LLM 真读的契约,
                    # 漂了没有任何测试会红(铁律 40.3 #4);哈希进 git diff = 漂移可见
                    "desc_sha8": hashlib.sha1(desc_full.encode("utf-8")).hexdigest()[:8],
                    "desc_len": len(desc_full),
                }
            )
    return res, meta


_LLM_DEAD_PARTS = frozenset({"_archive", "_retired", "_v1_singles", "_eval_workspace", "evals"})

#: 「这一处只是在说它已死」的写法(口径不准之③):技能 / spec 里「别把 `X` 当现役」「`X` 冻结」
#:    「`X` 已随 DEC-218 退役」是**防 LLM 走死路的标注**,不是在读它。⚠️ 只按**提到它的那一小句**判
#:    (同一行里断句符之间 · 最多左右各 `_CLAUSE_SPAN` 字):整行判会把「退役硬判据(D8)…`query_direction_stage`」
#:    这种长规则行里的真读方误杀(首版实测 5 张在用表被误判零读方);同一份文件只要有一处不带这些词地提到它,
#:    就仍算读方(宁可多算一个读方,不冤枉在用的表)。
_DEAD_MENTION = re.compile(
    r"退役|已删|删除|DROP|冻结|停采|停写|当现役|不是现役|非现役|已废|作废|🪦|⛔|retired",
    re.IGNORECASE,
)
#: 断句符(全角一律写转义 · 防编辑 / 格式化把全角孪生丢成半角重复 · `test_regex_fullwidth_guard` 同款)
_CLAUSE_DELIM = re.compile("[\u3002;\uff1b:\uff1a|()\uff08\uff09\u00b7,\uff0c!\uff01?\uff1f]")
_CLAUSE_SPAN = 60


def _clause_around(line: str, start: int, end: int) -> str:
    """`line[start:end]` 所在的那一小句(断句符之间 · 左右各最多 `_CLAUSE_SPAN` 字)."""
    lo = max(0, start - _CLAUSE_SPAN)
    left = [m.end() for m in _CLAUSE_DELIM.finditer(line, lo, start)]
    m_right = _CLAUSE_DELIM.search(line, end, min(len(line), end + _CLAUSE_SPAN))
    return line[(left[-1] if left else lo) : (m_right.start() if m_right else end + _CLAUSE_SPAN)]


def llm_carrier_files() -> dict[str, list[pathlib.Path]]:
    """LLM 真读的三层规则文本(现役载体 · DEC-258 / DEC-266 之后).

    - **L1** = 定时任务 spec(`cowork-projects-source/scheduled-tasks/**` · 含 `_shared` 身份件)
    - **L2** = 定时任务 stub 文本(`backups/layer1_stubs/<task>/SKILL.md` · 定时会话开场先读的那一份
      · 含 description 字段)—— 🔴 修前 L2 是 Cowork Project `INSTRUCTIONS.md`,已随 DEC-266 退役
      (口径不准之②:13 份死件被当成读方)
    - **L3** = 打包进插件的技能簇(`build_skill_zips.CLUSTER_SLUGS` / `STANDALONE_SLUGS` · 入口名单唯一真相)
      —— 未打包的簇、单件、评测区不算
    三层都剔掉 `_LLM_DEAD_PARTS` 目录段。
    """
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        from build_skill_zips import (  # type: ignore[import-not-found]
            CLUSTER_SLUGS,
            STANDALONE_SLUGS,
        )
    finally:
        sys.path.remove(str(ROOT / "scripts"))

    def _live(files: list[pathlib.Path]) -> list[pathlib.Path]:
        return sorted(f for f in files if not (_LLM_DEAD_PARTS & set(f.relative_to(ROOT).parts)))

    skills = ROOT / "backups/skills_global"
    l3: list[pathlib.Path] = []
    for slug in CLUSTER_SLUGS:
        l3 += list((skills / "clusters" / slug).rglob("*.md"))
    for slug in STANDALONE_SLUGS:
        l3 += list((skills / slug).rglob("*.md"))
    return {
        "L1": _live(list((ROOT / "cowork-projects-source/scheduled-tasks").rglob("*.md"))),
        "L2": _live(list((ROOT / "backups/layer1_stubs").glob("*/SKILL.md"))),
        "L3": _live(l3),
    }


def live_mention(
    txt: str, needles: tuple[str, ...] | list[str], *, word: str | None = None
) -> bool:
    """`txt` 里有没有**一处**提到 `word`(按词边界)或任一 `needles`(子串),且那一小句不是「它已死」的标注."""
    pats = [re.compile(rf"\b{re.escape(word)}\b")] if word else []
    pats += [re.compile(re.escape(n)) for n in needles if n]
    if not any(p.search(txt) for p in pats):
        return False  # 快路径:整份都没提
    for line in txt.splitlines():
        for p in pats:
            for m in p.finditer(line):
                if not _DEAD_MENTION.search(_clause_around(line, m.start(), m.end())):
                    return True
    return False


def scan_llm(
    tables: list[str], tool_readers: dict[str, set[str]]
) -> dict[str, dict[str, set[str]]]:
    """LLM 三层消费方:命中「表名」或「读该表的 MCP 工具名」都算(载体与口径见 `llm_carrier_files` / `live_mention`)."""
    layers = llm_carrier_files()
    res: dict[str, dict[str, set[str]]] = {t: {k: set() for k in layers} for t in tables}
    for layer, files in layers.items():
        for f in files:
            try:
                txt = f.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            rel = str(f.relative_to(ROOT)).replace("\\", "/")
            tag = rel.split("/")[-2]
            for t in tables:
                if live_mention(txt, sorted(tool_readers.get(t, ())), word=t):
                    res[t][layer].add(tag)
    return res


def load_retired_tables() -> dict[str, str]:
    """从 tushare 字段映射 yaml 读「有意停采」的表 → 原因。

    这类表零消费方是**拍板结果不是缺陷**:`retired: true`(失权/退役)与
    `eod_slot: none`(2026-06-17 用户(略)· 0 reader 省 quota)。
    读配置而不是硬编码清单 —— 清单会漂,配置是执行时真读的那份。
    """
    out: dict[str, str] = {}
    cfg = ROOT / "config" / "tushare_field_mapping.yaml"
    if not cfg.exists():
        return out
    try:
        import yaml

        data = yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001 · 配置读不了不该拖垮整份报告
        return out
    for sec in data.values():
        if not isinstance(sec, dict):
            continue
        for _key, tcfg in sec.items():
            if not isinstance(tcfg, dict):
                continue
            tbl = tcfg.get("target_table")
            if not isinstance(tbl, str):
                continue
            if tcfg.get("retired"):
                out[tbl] = "retired=true(失权/退役)"
            elif str(tcfg.get("eod_slot", "")) == "none":
                out[tbl] = "eod_slot=none(2026-06-17 拍板(略)· 0 reader 省 quota)"
    return out


def classify_orphan(
    tbl: str,
    tnames_set: set[str],
    code_read: set[str],
    mcp_read: set[str],
    retired: dict[str, str],
) -> tuple[str, str]:
    """给「LLM 四条路径全无」的表定性 —— 返回 (裁定, 依据)。

    🔴 **只有最后一类需要行动**。前六类零消费方都是正确状态,
    把它们一起当待办会淹掉真正那一两张(2026-08-12 实证:52 张里真需处理的只有 1 张)。
    """
    if tbl in INFRA_TABLES:
        return "登记不接", "基础设施表 · LLM 本就不该读"
    if tbl.startswith("ifind_") and tbl[6:] in tnames_set:
        return "登记不接", f"镜像表 · 读方读主表 `{tbl[6:]}`"
    if "_bak" in tbl:
        return "登记不接", "备份表"
    if tbl in retired:
        return "登记不接", retired[tbl]
    if tbl in DECIDED_NOT_WIRED:
        return "登记不接", DECIDED_NOT_WIRED[tbl]
    if code_read and mcp_read:
        return (
            "本地规则层在用 + ad-hoc 通道",
            f"{len(code_read)} 个模块**日常读**(断供会影响决策面)· 另有 MCP "
            f"{', '.join(sorted(mcp_read))} 供人问",
        )
    if code_read:
        return "本地规则层在用", f"{len(code_read)} 个模块读 · 规则层数据本就不进 LLM"
    if mcp_read:
        return "已有 ad-hoc 通道", f"MCP {', '.join(sorted(mcp_read))} · 人问才调,无日常消费"
    return "🔴 待裁定", "四条路径全无 + 无本地读方 —— 接线 or 登记不接(禁「以后再说」)"


# ---------------------------------------------------------------- DEC 反向索引
def scan_dec_xref() -> dict[str, set[str]]:
    """代码/表/任务文件 -> 它引用的 DEC 号。"""
    pat = re.compile(r"DEC-(\d{3})")
    xref: dict[str, set[str]] = collections.defaultdict(set)
    roots = [
        ROOT / "src",
        ROOT / "scripts",
        ROOT / "cowork-projects-source",
    ]
    for base in roots:
        for f in list(base.rglob("*.py")) + list(base.rglob("*.md")):
            if {"__pycache__", "archive"} & set(f.parts):
                continue
            try:
                txt = f.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            hits = set(pat.findall(txt))
            if hits:
                rel = str(f.relative_to(ROOT)).replace("\\", "/")
                xref[rel] |= hits
    return xref


# ---------------------------------------------------------------- 告警
def collect_alerts() -> list[dict[str, Any]]:
    from src.db.pool import db_session

    try:
        with db_session() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT alert_key, count(*) AS n, max(created_at) AS last "
                "FROM alert_history WHERE created_at > now() - interval '30 days' "
                "GROUP BY alert_key ORDER BY n DESC"
            )
            return [
                {"key": r["alert_key"], "n": r["n"], "last": str(r["last"])[:16]}
                for r in cur.fetchall()
            ]
    except Exception as e:  # noqa: BLE001
        return [{"key": f"<查询失败 {type(e).__name__}>", "n": 0, "last": ""}]


# ---------------------------------------------------------------- 渲染
# ------------------------------------------------- v6-E 三件生成物(AUDIT §5)
#: 两套注册表都找不到时的标记串 —— 同时写进 TASKS.md 源行与 stderr;main() 据它 exit 2(PLAN 1.10 · DEC-258 两套载体)。
LAYER2_NOT_FOUND = "(scheduled-tasks.json 未找到 · 两套载体 resolver 五级候选全 miss)"
#: Layer 2 任务 → Layer 3 spec 目录别名(同 spec 多槽 · DEC-218 ⑧);不在表里 = 同名
_L3_SPEC_ALIAS: dict[str, str] = {
    "endgame_plan_am": "endgame_plan",
    # DEC-260 · 重试槽与主槽共用同一份编排壳 spec
    "night_chain_trunk_retry": "night_chain_trunk",
}


def _yaml_note(r: dict[str, Any]) -> str:
    """当日值与 yaml 稳态值不同时,把 yaml 原值并排印出来 —— 两个数各自成立,别只留一个。"""
    y = str(r.get("beijing_yaml") or "")
    return f" <br>(yaml 稳态 {y})" if y and y != r.get("beijing_expected") else ""


def _beijing_today(beijing_yaml: str, tz: str) -> str:
    """yaml 的稳态北京时刻 → **当日真实**北京时刻(`pending_work #461` · 2026-09-08).

    `beijing` 写的是「按该任务声明的 tz 换算出的北京时刻」;本地当日实际偏移与声明 tz 不同时
    (九月:声明 UTC+11=11、当日 UTC+10=10),真实 fire 时刻 = yaml + (声明偏移 − 当日偏移)。
    ⇒ 九月里 tz=UTC+11 的任务实际**晚 1 小时**,与 `schedule_reconcile` docstring 一致。

    tz 缺省 / 未知 ⇒ 原样返回(与 reconcile 的 `task_offset_h` 同语义)。多槽逗号表逐槽换算。
    🔴 **10-04 后两者数值重合** —— 那时本函数返回值 == yaml 值,缺陷会自己隐身到明年 4 月,
    所以判据钉的是「渲染读了 tz」这个事实,不是某个具体时刻(见守卫)。
    """
    if not beijing_yaml or not tz:
        return beijing_yaml
    try:
        from datetime import datetime

        from src.fetch.schedule_reconcile import _TZ_OFFSET_H, local_offset_hours

        declared = _TZ_OFFSET_H.get(tz)
        if declared is None:
            return beijing_yaml
        delta_h = declared - local_offset_hours(datetime.now(UTC))
        if not delta_h:
            return beijing_yaml
        out: list[str] = []
        for slot in beijing_yaml.split(","):
            hm = slot.strip()
            if ":" not in hm:
                out.append(hm)
                continue
            h, m = hm.split(":")
            total = (int(h) * 60 + int(m) + int(round(delta_h * 60))) % 1440
            out.append(f"{total // 60:02d}:{total % 60:02d}")
        return ",".join(out)
    except Exception:  # noqa: BLE001 · 生成物不该因换算失败而崩;退回 yaml 值
        return beijing_yaml


def collect_cowork_tasks() -> tuple[list[dict[str, Any]], str]:
    """LLM 定时任务拓扑(DEC-258 两套载体):yaml 单一真相 + 两套注册表真扫 + prompt / spec 存在性对账。

    手写任务清单曾 26→14 靠手工订正(AUDIT §5)—— 本函数就是那张清单的生成管道。
    行 = yaml 登记的任务(按声明 runner 取注册表条目)∪ 两套注册表里 yaml 没登记的任务(ignore / 未登记)。
    """
    # ⚠️ PLAN-2026-09-02 1.10(L6 F-05):此前直接拿 APPDATA 环境变量拼路径(MSIX reparse 点 · pm2 态失明)。
    # 治本 = 复用 funnel_jobs 的五级 resolver;DEC-258 起经 `task_runner_registry`(两套载体同一解析器)。
    # 🔴 本函数不许再直接读 APPDATA 环境变量或硬写 Roaming 路径 —— tests/unit/test_cowork_layer2_resolver_guard.py 钉住。
    from src.scheduler.funnel_jobs import (
        _find_cowork_layer2_json,  # noqa: F401 · 守卫要求经 resolver(见上)
    )
    from src.scheduler.task_runner_registry import (
        RUNNERS,
        find_registry_json,
        load_expected,
        read_registry,
    )

    per_runner = {r: read_registry(r) for r in RUNNERS}
    if not any(v is not None for v in per_runner.values()):
        return [], LAYER2_NOT_FOUND
    exp = load_expected()
    exp_tasks = set(exp.tasks)
    exp_ignore = set(exp.ignore)

    def _row(name: str, runner: str, t: Any, *, legacy_enabled: bool | None) -> dict[str, Any]:
        fp = t.file_path if t is not None else ""
        l3 = (
            ROOT
            / "cowork-projects-source"
            / "scheduled-tasks"
            / _L3_SPEC_ALIAS.get(name, name)
            / "SKILL.md"
        )
        # 🔴 `pending_work #461`:yaml 的 `beijing` 是按声明 tz 写的稳态值,印「当日真实」要按当日偏移换算
        beijing = exp.tasks[name].beijing if name in exp_tasks else ""
        beijing_tz = (exp.tasks[name].tz or "") if name in exp_tasks else ""
        yaml_cron = (exp.tasks[name].cron or "") if name in exp_tasks else ""
        return {
            "name": name,
            "runner": runner,
            "enabled": bool(t.enabled) if t is not None else False,
            "in_registry": t is not None,
            "cron": (t.cron or "") if t is not None else "",
            "yaml_cron": yaml_cron,
            "cron_match": (
                t is not None and " ".join((t.cron or "").split()) == " ".join(yaml_cron.split())
            )
            if yaml_cron
            else None,
            "model": str((t.raw.get("model") if t is not None else "") or ""),
            "beijing_expected": _beijing_today(beijing, beijing_tz),
            "beijing_tz": beijing_tz,
            "beijing_yaml": beijing,
            "l1_stub": pathlib.Path(fp).exists() if fp else False,
            "l3_spec": l3.exists(),
            "last_run": (
                t.last_run_at.strftime("%Y-%m-%dT%H:%M")
                if (t is not None and t.last_run_at)
                else ""
            ),
            "legacy_enabled": legacy_enabled,
            "registered": (
                "tasks" if name in exp_tasks else ("ignore" if name in exp_ignore else "❌未登记")
            ),
        }

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for name, et in exp.tasks.items():
        regs = per_runner.get(et.runner) or {}
        other = [r for r in RUNNERS if r != et.runner]
        legacy = None
        for r in other:
            o = (per_runner.get(r) or {}).get(name)
            if o is not None:
                legacy = bool(o.enabled)
        rows.append(_row(name, et.runner, regs.get(name), legacy_enabled=legacy))
        seen.add(name)
    # yaml 没登记载体的(ignore / 未登记):与 `merge_task_regs` 同一条合并规则 —— 后一套(Claude Code)覆盖前一套,
    # 另一套里同名条目的 enabled 进「旧载体仍 enabled」列(2026-10-03:原先先到先得 ⇒ DEC-260 停用的两条被标成 cowork)
    for r in reversed(RUNNERS):
        for name, t in (per_runner.get(r) or {}).items():
            if name in seen:
                continue
            legacy = None
            for r2 in RUNNERS:
                o = (per_runner.get(r2) or {}).get(name) if r2 != r else None
                if o is not None:
                    legacy = bool(o.enabled)
            rows.append(_row(name, r, t, legacy_enabled=legacy))
            seen.add(name)
    rows.sort(key=lambda x: (not x["enabled"], x["name"]))
    srcs = " · ".join(
        f"{r}: `{find_registry_json(r)}`" for r in RUNNERS if per_runner.get(r) is not None
    )
    return rows, srcs


_SELF_CHECKS_PATH = ROOT / "docs" / "SYSTEM_SELF_CHECKS.md"
#: 🔴 **`.claude/hooks/` 必须在内**(2026-08-31 补 · 第三次「分母少一类」):
#:    hook 是铁律 48 的**第 1 档载体**(可 exit 2 直接拦),而本正则原来只认
#:    `src|scripts|tests` ⇒ **整个 Prevent 层对机器影子不可见**,
#:    新建一个 hook 不登记也不会有任何东西报。
#: ① 路径形态 —— 🔴 **2026-09-03 分母订正之二**:原正则要求整段反引号内容**就是**一个路径
#:    (`^...$` 语义),于是 `` `uv run python scripts/probe_ev_term_discrimination.py` `` 这种
#:    **命令行写法整行漏掉**。现在改成「反引号内容里**出现**路径」即算。
_RE_CODE_REF = re.compile(
    r"`[^`]*?((?:src|scripts|tests|\.claude/hooks)/[\w/.\-]+\.py)(?:::(\w+))?[^`]*?`"
)

#: ② 点号模块形态 —— 🔴 **2026-09-03 分母订正之三**:`SYSTEM_SELF_CHECKS` 里**大量**载体写成
#:    `analytics.volatility::apply_stop_floor` / `ifind_supplement.backfill_capflow_5tier_from_mirror`
#:    这种**点号模块路径**,而不是文件路径 —— 原正则一个都认不出,于是它们全被判 `no_code_ref`
#:    = **「这个检查器没有载体」**,而它们个个都有。
#:    🔑 这与 2026-08-31 那次「3 列表整体不可见」是**同一个病的第二第三种形态**:
#:    判据一个字没错,**分母少了一整类写法**(铁律 47.1 D6 的招牌病)。
#:    ⚠️ **只认解析得到真文件的**(下面 `_resolve_dotted` 要求 `src/<...>.py` 真的存在)——
#:    否则「随便一个带点的词」都会被当成模块,把 `no_code_ref` 换成一堆假 `ok`,那更坏。
_RE_DOTTED_REF = re.compile(r"`([a-z_][\w]*(?:\.[a-z_][\w]*)+)(?:::(\w+))?`")

#: ③ 非 .py 载体 —— `windows_pm2_autostart.bat` / OS 计划任务 / `.sql` / `.yaml`。
#:    它们**有载体**,只是不是 Python ⇒ 与「压根没写载体」必须分开报,
#:    否则一份「谁在看什么」的清单会把 3 个真实运维件说成「没有代码」。
_RE_NONPY_REF = re.compile(r"`[^`]*?([\w/.\-]+\.(?:bat|ps1|sql|ya?ml|cmd))[^`]*?`")


@functools.cache
def _py_module_index() -> dict[str, str]:
    """`<模块名或点号后缀>` → 仓库相对路径 · 一次建好.

    键做成**多级后缀**(`volatility` / `analytics.volatility` / `src.analytics.volatility`),
    因为 `SYSTEM_SELF_CHECKS` 里三种写法都有。⚠️ **同名模块冲突时不收**——
    一个会认错载体的影子比一个少报的影子更贵(它会说谎)。
    """
    idx: dict[str, str] = {}
    dup: set[str] = set()
    for f in (ROOT / "src").rglob("*.py"):
        rel = str(f.relative_to(ROOT)).replace("\\", "/")
        parts = rel[:-3].split("/")
        for depth in range(1, len(parts) + 1):
            key = ".".join(parts[-depth:])
            if key in idx and idx[key] != rel:
                dup.add(key)
            idx[key] = rel
    for dup_key in dup:
        idx.pop(dup_key, None)
    return idx


def _resolve_dotted(dotted: str) -> str | None:
    """`analytics.volatility::apply_stop_floor` / `ifind_supplement.backfill_x` → 真文件路径.

    🔴 三种写法都要认(实测样本就是这三种):
    ① `fetch.ops_digest`(模块)· ② `analytics.volatility::fn`(模块 + `::` 函数)·
    ③ `ifind_supplement.backfill_capflow_5tier_from_mirror`(模块 + **点号**函数)——
    ③ 最容易漏,因为它和 ① 长得一模一样,只有**查一次文件在不在**才分得开。

    🔴 **存在性是本函数的全部意义**:它既防「随便一个带点的词被当成模块」,
    又让**载体被删**这件事自动落进 ORPHAN。少报好过说谎。
    """
    idx = _py_module_index()
    if (hit := idx.get(dotted)) is not None:
        return hit
    if "." in dotted:  # 末段可能是函数名,去掉再试(写法 ③)
        return idx.get(dotted.rsplit(".", 1)[0])
    return None


#: 「已被替代 / 已删除」标记 —— 与 `audit_spec_dead_refs._RE_RETIRED_MARK` 同族
#: ⚠️ `已删` 而不是 `已删除`(`pending_work #459` · 2026-09-08):`night_chain_runs` 那一行写的是
#: 「`src/db/cowork_task_runs.py` **已删**」,被这条正则**差一个字**漏掉,于是一条已经写清楚的
#: 主动删除被当成孤儿报了三周。`已删` 同时覆盖 `已删除`,不放宽任何别的形态。
_RE_REPLACED_MARK = re.compile(r"替代|已删|已随|退役|订正|~~|已被")
#: 🗄️ **显式**退役标记(`pending_work #459`)· 刻意比 `_RE_REPLACED_MARK` 窄得多:
#: 只认「🗄️」与「标退役」两种**主动声明**,不认「退役 / 订正 / ~~」这类在判读文本里到处都是的词 ——
#: 宽词当豁免 = 把真孤儿一起放过去(那比多报几条噪声坏得多)。
_RE_RETIRED_MARK = re.compile(r"🗄️|标退役")


def collect_checkers(jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """SELF_CHECKS 的机器影子:逐表格行提取 checker,核对载体是否还活着。

    孤儿注释报警(AUDIT §5):判读文本提到的模块文件已不存在 ⇒ ORPHAN——
    SELF_CHECKS 110KB 拆分后,清单列以本函数输出为准,判读文本按行挂靠。
    """
    job_modules = {j["module"].replace(".", "/") + ".py" for j in jobs}
    txt = _SELF_CHECKS_PATH.read_text(encoding="utf-8", errors="replace")
    out: list[dict[str, Any]] = []
    section = ""
    for ln in txt.splitlines():
        if ln.startswith("#"):
            section = ln.lstrip("# ").strip()[:40]
            continue
        if not ln.startswith("|") or ln.startswith("|--") or ln.startswith("|:-"):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if cells[0] in ("能力", "---") or set(cells[0]) <= {"-", ":", " "}:
            continue
        refs = _RE_CODE_REF.findall(ln)
        # 点号模块形态 → 解析成真文件路径后并进 refs(解析不出的丢掉,不猜)
        refs += [
            (rel, fn)
            for dotted, fn in _RE_DOTTED_REF.findall(ln)
            if (rel := _resolve_dotted(dotted)) is not None
        ]
        nonpy = sorted(set(_RE_NONPY_REF.findall(ln)))
        # 🔴 **2026-08-31 分母订正**:原判据是 `len(cells) < 4 ⇒ 跳过`,而 `SYSTEM_SELF_CHECKS`
        #    里有大量 **3 列**表(「对账 | 判据 | 陷阱」这种)⇒ **86 行整体不可见,其中 35 行
        #    带真实代码引用** —— 包括 `audit_plan_completeness` / `audit_card_templates` /
        #    `audit_ifind_field_mapping` / `gap_selfheal` / record_decision 5 道闸门 / 候选池 GC …
        #    也就是说:**这份「系统在自己看什么」的机器影子,漏掉了约两成有代码的检查器,
        #    而它们因此从没被做过 ORPHAN 体检**(载体被删也不会有人知道)。
        #    ⇒ 3 列行**只在它带代码引用时**收(`refs` 非空),既补回那 35 行,
        #    又不把 51 行纯文字行灌成 `no_code_ref` 噪声。**宁可少报,不可噪声。**
        if len(cells) < 3 or (len(cells) == 3 and not refs):
            continue
        files = sorted({f for f, _fn in refs})
        missing = [f for f in files if not (ROOT / f).exists()]
        # 🔴 **「已被替代」不是孤儿**(2026-08-31 补 · `audit_spec_dead_refs` 早有同款先例)
        #    这一行既点了**已删的旧载体**、又点了**活着的新载体**,且带退役/替代标记
        #    ⇒ 它就是**修复本身**,不是缺陷。不加这条,守卫会把自己产出的订正文字判成新 ORPHAN,
        #    而每一条「X 已被 Y 替代」的教训都会变成一个永久假红 —— 几次之后没人再看 ORPHAN。
        #    ⚠️ **全部文件都不存在时仍判 ORPHAN**:那时没有任何活载体可指,不是替代是真死。
        replaced = bool(missing) and len(missing) < len(files) and _RE_REPLACED_MARK.search(ln)
        # 🔴 第五态 `RETIRED`(`pending_work #459` · 2026-09-08)· **与 ORPHAN 分开的理由**:
        #    ORPHAN 的语义是「**有人删了载体而判读文本没跟上**」= 一条需要有人去处理的缺陷;
        #    而「**我们主动退役了它并且在同一行写明了**」是**已处理完毕**的状态。
        #    两者此前取同一个值 ⇒ 孤儿报警里长期挂着几条**必然出现、必然无害**的行,
        #    而那正是训练人忽略告警最快的方式(本仓查询工具的镜像表清单吃过同款亏 · 该机制已随 DEC-230 删除)。
        #    ⚠️ 判据要求**显式退役标记**(🗄️ 或「标退役」),不接受 `_RE_REPLACED_MARK` 那组宽词 ——
        #    「退役 / 订正 / ~~」在判读文本里太常见,拿它当豁免会把真孤儿一起放过去。
        retired_row = bool(missing) and len(missing) == len(files) and _RE_RETIRED_MARK.search(ln)
        # 🔴 三态 → 四态:`non_py_carrier`(有载体但不是 Python)必须与
        #    `no_code_ref`(压根没写载体)分开 —— 把 `.bat` / OS 计划任务说成「没有代码」
        #    会让一份「系统在自己看什么」的清单对自己的运维件撒谎。
        if retired_row:
            status = "RETIRED"
        elif missing and not replaced:
            status = "ORPHAN"
        elif files:
            status = "ok"
        elif nonpy:
            status = "non_py_carrier"
        else:
            status = "no_code_ref"
        registered = any(f.replace("\\", "/") in job_modules for f in files)
        name = re.sub(r"\*+", "", cells[0])[:60]
        # 🔴 **反向自测覆盖面**(2026-08-31 · DEC-207 后续 · 业界叫 mutation testing)
        #    "A green suite can still lie" —— 一个检查器**报 0 条**有两种成因:
        #    真的干净,和**它自己坏了**,而两者在终端上长得一模一样。
        #    唯一能分开它们的是「打一个定向变异,看它会不会红」= 本项目的 `--selftest`。
        #    ⇒ 这一列答:**这个检查器有没有那个东西**。没有 ⇒ 它的绿不可信。
        #    ⚠️ 只对 `scripts/*.py` 判(`src/**` 的守卫靠 pytest,不走这条)。
        #    ⚠️ **两种合法形态都算**(首版只认第一种,把 14 个报成缺,其中数个其实有):
        #       ① 脚本自带 `--selftest`  ② 同一行点名了 `tests/**` 的配对反向自测
        #       (如 `check_wiring_gate` 的 `test_wiring_registry.py` 19 例)。
        #       只认一种 = 「一个只认得一种写法的守卫,和没有守卫长得一模一样」(铁律 38⑤)。
        selftest = None
        has_paired_test = any(f.startswith("tests/") for f in files)
        for f in files:
            if f.startswith("scripts/") and (ROOT / f).exists():
                has = "--selftest" in (ROOT / f).read_text(encoding="utf-8", errors="replace")
                selftest = bool(selftest) or has or has_paired_test
        out.append(
            {
                "section": section,
                "name": name,
                "files": files,
                "missing": missing,
                "cadence": cells[2][:40] if len(cells) > 2 else "",
                "registered_job": registered,
                "status": status,
                "selftest": selftest,
            }
        )
    return out


def collect_cards() -> tuple[
    list[tuple[str, str, int, str, str]], list[tuple[str, str, str, str, str]], dict[str, str]
]:
    """飞书卡全量:复用 scripts/audit_card_templates.collect(零遗漏拉取已固化,不复刻)。"""
    import importlib

    mod = importlib.import_module("scripts.audit_card_templates")
    rows = mod.collect()
    labels: dict[str, str] = dict(mod._LABEL)
    from scripts.cowork_outputs_pusher import _PRIORITY_MAP, _TASK_PRIORITY

    pusher = [
        (
            tier,
            tpl,
            urg,
            emoji,
            ", ".join(sorted(k for k, v in _TASK_PRIORITY.items() if v == tier)),
        )
        for tier, (tpl, urg, emoji) in _PRIORITY_MAP.items()
    ]
    return rows, pusher, labels


def collect_card_key_families(
    card_rows: list[tuple[str, str, int, str, str]], root: pathlib.Path = ROOT
) -> list[dict[str, Any]]:
    """`src/feishu/tiers.py::TIER_RULES` 登记的卡键族 → 谁在拼这个键 · 上面 CardPayload 直调表有没有覆盖那个文件(台账 #1200).

    🔴 `collect_cards` 只认「一行里写着 `template="A"~"H"`」的 CardPayload 直调;卡的键与档是运行时拼、登在 `tiers.py` 的,
    在别处造 payload 的卡(例:借另一张卡的载荷再
    `model_copy` 改标题的那种 · 机器撤回卡 `desk_plan_withdraw` 随夜里买单退场(DEC-338 已退役))一行都不在直调表里 ⇒ 卡清单少一张、读的人以为系统没有这张卡。本函数把登记表整张列出来,并标出没被覆盖的。
    `status`:`ok` = 拼键的文件在直调表里 · `uncovered` = 拼键的文件**不在**直调表(只在这一节看得见)· `no_site` = 源码里没有拼键处
    (只走事件流 / 推送器按 task_id 显式传档)。
    """
    from src.feishu.tiers import TIER_RULES

    card_files = {str(r[1]).replace("\\", "/") for r in card_rows}
    texts: dict[str, str] = {}
    for p in (root / "src").rglob("*.py"):
        rel = p.relative_to(root).as_posix()
        if "migrations" in p.parts or "archive" in p.parts or "__pycache__" in p.parts:
            continue
        if rel == "src/feishu/tiers.py":
            continue  # 登记表自己不算「拼键处」
        texts[rel] = p.read_text(encoding="utf-8", errors="ignore")
    out: list[dict[str, Any]] = []
    for prefix, tier, why in TIER_RULES:
        pat = re.compile(r"""["']""" + re.escape(prefix) + r"""(?:[:"'{]|\b)""")
        sites = sorted(rel for rel, t in texts.items() if pat.search(t))
        covered = [x for x in sites if x in card_files]
        status = "ok" if covered else ("uncovered" if sites else "no_site")
        out.append({"prefix": prefix, "tier": tier, "why": why, "sites": sites, "status": status})
    return out


def render_card_key_family_lines(fams: list[dict[str, Any]]) -> list[str]:
    """卡键族登记表 → CARDS.md 的一节(纯函数)."""
    n_unc = sum(1 for f in fams if f["status"] == "uncovered")
    lines = [
        "",
        "## 卡键族登记(`src/feishu/tiers.py::TIER_RULES` · 键是运行时拼的卡也在这里)",
        "",
        f"共 {len(fams)} 族 · 其中 {n_unc} 族的拼键文件**不在上面的 CardPayload 直调表里**(⚠️ 行 · 这类卡只在本节看得见)。",
        "`⚠️ 直调表没有` = 卡载荷在别处造(借别的卡 `model_copy` / 工厂函数)· `—` = 源码里没有拼键处(只走事件流或推送器显式传档)。",
        "",
        "| 键前缀 | 档 | 拼键的源文件 | 直调表覆盖 | 为什么在这一档 |",
        "|---|---|---|---|---|",
    ]
    for f in fams:
        sites = ", ".join(f"`{x}`" for x in f["sites"][:3]) or "—"
        mark = {"ok": "✅", "uncovered": "⚠️ 直调表没有", "no_site": "—"}[f["status"]]
        lines.append(f"| `{f['prefix']}` | {f['tier']} | {sites} | {mark} | {str(f['why'])[:60]} |")
    return lines


def _pg_comment_counts(tables: list[str]) -> dict[str, dict[str, Any]]:
    """每表 {ncols, ncommented, comments:{col: text}}(PG `col_description` 现读 · 列定义的单一真相)。"""
    from src.db.pool import db_session

    out: dict[str, dict[str, Any]] = {}
    if not tables:
        return out
    with db_session() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT k.relname AS t, a.attname AS c, col_description(a.attrelid, a.attnum) AS cm "
            "FROM pg_attribute a JOIN pg_class k ON k.oid = a.attrelid "
            "JOIN pg_namespace n ON n.oid = k.relnamespace "
            "WHERE n.nspname = 'public' AND k.relname = ANY(%s) AND a.attnum > 0 AND NOT a.attisdropped",
            (list(tables),),
        )
        for r in cur.fetchall():
            e = out.setdefault(r["t"], {"ncols": 0, "ncommented": 0, "comments": {}})
            e["ncols"] += 1
            if r["cm"]:
                e["ncommented"] += 1
                e["comments"][r["c"]] = r["cm"]
    return out


def render_data_dictionary_section(tnames: list[str]) -> list[str]:
    """W8 · DEC-250:`config/data_dictionary.yaml` 印进 TABLES.md —— 覆盖数能为假(登记 N / 全部 M)。"""
    from src.core import data_dictionary as dd

    dd.reset_cache()
    tabs = dd.tables()
    reg = [t for t in tnames if t in tabs]
    ghost = sorted(set(tabs) - set(tnames))
    kinds = {
        k: sum(1 for t in reg if tabs[t].get("kind") == k) for k in ("fact", "model", "derived")
    }
    n_em = sum(1 for t in reg if (tabs[t].get("emergency") or {}).get("columns"))
    n_par = sum(1 for t in reg if tabs[t].get("parity"))
    pgc = _pg_comment_counts(reg)
    lines = [
        "",
        "## 列字典覆盖(W8 · `config/data_dictionary.yaml` · DEC-250)",
        "",
        f"登记 **{len(reg)} / {len(tnames)}** 表(事实 {kinds['fact']} · 模型 {kinds['model']} · 系统自算 {kinds['derived']})· "
        f"应急认证列 {n_em} 表 · 第二家供应商对账 {n_par} 表"
        + (f" · ⚠️ 字典登记了库里不存在的表 {len(ghost)}:{', '.join(ghost)}" if ghost else ""),
        "",
        "> 列定义的单一真相 = migration `COMMENT`(PG `col_description` 现读),字典只补 PG 没有的:机器可读单位 / 口径修正 / 人话名(§A)。",
        "> `since` = 口径起点日(读跨那天的序列先看 `MAP-DATA` §3.2)· `parity` = 只核对不替换的第二家供应商与对账数 · `认证列` = DEC-231 应急许写列。",
        "",
        "| 表 | 性质 | 认证写方 | 口径起点 | 第二家供应商 · 对账数 · 测试 | 应急认证列 | 字典补列 / PG 注释列 / PG 列 |",
        "|---|---|---|---|---|---|---:|",
    ]
    kind_cn = {"fact": "事实", "model": "模型", "derived": "系统自算"}
    for t in reg:
        m = tabs[t]
        p = m.get("parity") or {}
        par = (
            f"vs `{p.get('against')}` · {p.get('reading', '—')} · `{p.get('test', '—')}`"
            if p
            else "—"
        )
        em = (m.get("emergency") or {}).get("columns") or []
        emc = f"{len(em)} 列({(m.get('emergency') or {}).get('vendor', '?')})" if em else "—"
        c = pgc.get(t, {"ncols": 0, "ncommented": 0})
        lines.append(
            f"| `{t}` | {kind_cn.get(str(m.get('kind')), m.get('kind'))} | {m.get('vendor')} | {m.get('since')} | "
            f"{par} | {emc} | {len(m.get('columns') or {})} / {c['ncommented']} / {c['ncols']} |"
        )
    return lines


def _fmt(n: Any) -> str:
    return f"{n:,}" if isinstance(n, int) else "—"


def render(ts: str) -> dict[str, str]:
    jobs = collect_jobs()
    tables_raw = collect_tables()
    tnames = [r["name"] for r in tables_raw if r["kind"] == "table"]
    idx = build_func_index()
    code = scan_code(tnames, idx)  # 一跳:经 src/db 读函数读表的模块也算读方(2026-10-02)
    mcp, tools = scan_mcp(tnames, idx)
    llm = scan_llm(tnames, {t: mcp[t]["read"] for t in tnames})
    xref = scan_dec_xref()
    alerts = collect_alerts()
    head = HEADER.format(ts=ts)
    out: dict[str, str] = {}

    # --- JOBS
    def sk(r: dict[str, Any]) -> tuple[int, int, str]:
        h = r["hour"].split("-")[0].split(",")[0]
        m = r["minute"].split("-")[0].split(",")[0]
        return (int(h) if h.isdigit() else 99, int(m) if m.isdigit() else 0, r["operation"])

    _on = [j for j in jobs if j.get("enabled", True)]
    _off = [j for j in jobs if not j.get("enabled", True)]
    lines = [f"# 本地 0-LLM job 注册表(在册 {len(jobs)} · 启用 {len(_on)} · 停用 {len(_off)})\n"]
    lines += [head, ""]
    lines += [
        "## cron(按北京时刻)\n",
        "| 时刻 | 哪几天(月 · 月内日 · 星期) | 交易日限 | operation | 模块 |",
        "|---|---|:-:|---|---|",
    ]
    for r in sorted([j for j in _on if j["trigger"] == "cron"], key=sk):
        t = f"{r['hour']}:{r['minute'].zfill(2) if r['minute'].isdigit() else r['minute']}"
        lines.append(
            f"| {t} | {r['dow']} | {'✅' if r['trading_day_only'] else ''} | "
            f"`{r['operation']}` | `{r['module'].replace('src.', '')}` |"
        )
    lines += ["", "## interval\n", "| 周期 | operation | 模块 |", "|---|---|---|"]
    for r in sorted([j for j in _on if j["trigger"] == "interval"], key=lambda x: x["operation"]):
        sec = r["seconds"]
        every = (
            "?"
            if not sec
            else (
                f"{sec // 60} 分钟"
                if sec % 60 == 0 and sec < 3600
                else (f"{sec // 3600} 小时" if sec % 3600 == 0 else f"{sec}s")
            )
        )
        lines.append(f"| {every} | `{r['operation']}` | `{r['module']}` |")
    # 🔴 停用段:在册但不注入 scheduler · **必须带去向**(铁律 31 v4「停用必出功能迁移清单」)
    if _off:
        lines += [
            "",
            "## 已停用(在册 · 不注入 scheduler · `enabled=False` 改回 `True` 即回滚)\n",
            "| operation | 模块 | 停用依据 + 功能去向 |",
            "|---|---|---|",
        ]
        for r in sorted(_off, key=lambda x: x["operation"]):
            reason = r.get("disabled_reason", "").replace("|", "/").replace("\n", " ")
            lines.append(f"| `{r['operation']}` | `{r['module'].replace('src.', '')}` | {reason} |")
    out["JOBS.md"] = "\n".join(lines) + "\n"

    # --- TABLES(核心:表 × 写方 × 三层消费方)
    lines = [
        f"# 数据资产 × 消费方矩阵({len(tnames)} 表 + {len(tables_raw) - len(tnames)} view)\n",
        head,
    ]
    # 📦 = 走证据包(20:08 机械渲染 → 20:30 裁决庭)· **日常主通道,不是 MCP**
    # 漏掉这一列会把 intraday_bars_daily 这种主力表误标成孤儿(2026-08-12 验收实测踩到)
    in_pack = {t for t in tnames if any("evidence_pack" in x for x in code[t]["read"])}
    lines += [
        "",
        "**列义**:`写方`=代码里 INSERT/UPDATE 它的文件 · `代码读`=**只读不写**它的 job/模块"
        "(2026-09-03 补 · 此前主表只有 MCP 读 ⇒ 只被 job 读的表看着像零消费方)· `MCP 读`=会 SELECT 它的 MCP 工具 · `本地读` 含一跳(调用了 src 里直读该表的函数的模块 · 2026-10-02)·",
        "**`📦`=被 `evidence_pack.py` 读 ⇒ 20:08 渲染进证据包 ⇒ 20:30 裁决庭看得到(日常主通道)** ·",
        "`L1/L2/L3`=定时任务 spec(含 `_shared`)/ 定时任务 stub 文本 / 打包进插件的技能簇里提到它(或提到读它的 MCP 工具)"
        " · 不算 `_archive` / `_retired` / 未打包件 / evals,也不算只在说「它已退役 / 冻结 / 别当现役」的那一行(AUDIT-2026-10-29 A10)。",
        "",
        "⭐ **2026-08-29 改判:标记本身带上裁定结果**(DEC-203 第 4 步③)。",
        "此前主表的 🔴 只表示「📦 与 L1/L2/L3 全空」= 一个**事实**,而「该不该修」的裁定",
        "在下面另一节 —— 于是每次读这张表的人都得先跨节交叉引用,**否则就会把 52 个 🔴 当成 52 条待办**。",
        "实测:2026-08-29 逐张裁定后**真需行动的是 0 张**,而主表照样打着 52 个 🔴。",
        "",
        "| 标记 | 含义 |",
        "|---|---|",
        "| 🔴 | **真无读方,需要行动** —— 四条路径全无 ∧ 无本地读方 ∧ 非基础设施/镜像/备份/停采 |",
        "| ⚪ | 四条路径全无,但**已裁定为正确状态**(基础设施 / `ifind_*` 镜像 / `_bak` 备份 / 有意停采 / 本地规则层在用)· 具体依据见下方逐张裁定表 |",
        "| (空) | LLM 至少有一条路径能看到它 |",
        "",
        "判读方法见 [`../MAP-DATA.md`](../MAP-DATA.md) §2 的七类解构表。",
        "",
        "| 表 | 行数 | 最新 | 写方(代码) | 代码读 | MCP 读 | 📦 | L1 | L2 | L3 |",
        "|---|---:|---|---|---|---|:-:|---|---|---:|",
    ]
    byname = {r["name"]: r for r in tables_raw}
    # 🔴 先算裁定,再渲染主表 —— 这样主表的标记**就是**裁定结果,
    #    不必让读的人跨节交叉引用(交叉引用没人做,52 个 🔴 就会被当成 52 条待办)
    _retired = load_retired_tables()
    _tset = set(tnames)
    _verdict_of = {
        t: classify_orphan(t, _tset, code[t]["read"], mcp[t]["read"], _retired)[0]
        for t in tnames
        if not (llm[t]["L1"] or llm[t]["L2"] or llm[t]["L3"] or t in in_pack)
    }
    for t in tnames:
        m = byname[t]
        cw = ", ".join(f"`{x.split('/')[-1]}`" for x in sorted(code[t]["write"])[:2]) or "—"
        mr = ", ".join(f"`{x}`" for x in sorted(mcp[t]["read"])[:3]) or "—"
        # 🔴 **2026-09-03 补这一列**(`pending_work#359`③):此前主表**只有 MCP 读**,
        #    于是「只被 job / 模块读」的表在账面上长得像零消费方。实测 `dividend_events`
        #    消费方列写着 3 个 MCP 工具,而真读方还有 `evidence_pack` / `position_guard`
        #    (除权重置两条腿之一)/ `query_intraday` —— **少的那几个恰恰是决策路径上的**。
        #    ⚠️ `scan_code` 一直在算 `read`,**是渲染把它丢了** —— 数据在,报表没端上桌。
        #    去掉同时是写方的文件:自己写自己读不叫「有消费方」。
        _cr = sorted(code[t]["read"] - code[t]["write"])
        cr = ", ".join(f"`{x.split('/')[-1]}`" for x in _cr[:3]) or "—"
        if len(_cr) > 3:
            cr += f" +{len(_cr) - 3}"
        l1 = ", ".join(sorted(llm[t]["L1"])[:3]) or "—"
        l2 = str(len(llm[t]["L2"])) if llm[t]["L2"] else "—"
        l3 = str(len(llm[t]["L3"])) if llm[t]["L3"] else "—"
        ep = "📦" if t in in_pack else ""
        reachable = bool(llm[t]["L1"] or llm[t]["L2"] or llm[t]["L3"] or t in in_pack)
        # 🔴 只留给真需行动的那一类;其余零消费方是**正确状态**,标 ⚪ 免得淹掉真的
        _todo = _verdict_of.get(t, "").startswith("🔴")
        flag = "" if reachable else ("🔴 " if _todo else "⚪ ")
        lines.append(
            f"| {flag}`{t}` | {_fmt(m['rows'])} | {m['latest'] or '—'} | {cw} | {cr} | {mr} | {ep} | "
            f"{l1} | {l2} | {l3} |"
        )
    orphan = list(_verdict_of)
    # 逐张裁定(规则在 classify_orphan · 不手写清单,手写的会漂)
    verdicts = [
        (t, *classify_orphan(t, _tset, code[t]["read"], mcp[t]["read"], _retired)) for t in orphan
    ]
    todo = [v for v in verdicts if v[1].startswith("🔴")]
    lines += [
        "",
        f"## LLM 四条路径全无:{len(orphan)} / {len(tnames)} 张 —— **逐张裁定**",
        "",
        f"🔴 **其中真正需要行动的:{len(todo)} 张**(主表里打 🔴 的就是这几张;",
        "其余零消费方标 ⚪ = **已裁定为正确状态**)。",
        "把它们一起当待办会淹掉真正那几张 —— 2026-08-29 实测 52 张里真需处理的是 **0 张**。",
        "",
        "| 表 | 行数 | 裁定 | 依据 |",
        "|---|---:|---|---|",
    ]
    order = {"🔴 待裁定": 0, "已有 ad-hoc 通道": 1, "本地规则层在用": 2, "登记不接": 3}
    for t, verdict, why in sorted(verdicts, key=lambda v: (order.get(v[1], 9), v[0])):
        lines.append(f"| `{t}` | {_fmt(byname[t]['rows'])} | {verdict} | {why} |")
    lines += render_data_dictionary_section(tnames)
    out["TABLES.md"] = "\n".join(lines) + "\n"

    # --- MCP
    lines = [f"# MCP 工具 × 读写的表(共 {len(tools)} 工具 / {len(BUILDERS)} 本仓 server)\n", head]
    lines += [
        "",
        "> DEC-265(2026-10-03)起生产进程面 = 5 个合并 server(工具名不改只换前缀);退役模块原文在 `src/mcp_servers/_retired/`。",
        "> 读口**实际返回的字段名**与**默认参调用体量**(机器采样)见 `MCP_RETURNS.md`。",
        "",
    ]
    lines += [
        "",
        "> `desc#` = description 全文 sha1 前 8 位 · 长度 —— description 是 LLM 真读的契约,",
        "> 漂了没有测试会红(铁律 40.3 #4);哈希变化会出现在本文件的 git diff 里 = 漂移可见。",
        "",
    ]
    for srv in sorted({t["server"] for t in tools}):
        sub = [t for t in tools if t["server"] == srv]
        lines += [
            f"## `{srv}`({len(sub)} 工具)· 调用名前缀 `mcp__china-invest-{srv.replace('_', '-')}__`",
            "",
            "| 工具 | 读表 | 写表 | desc# |",
            "|---|---|---|---|",
        ]
        for tm in sorted(sub, key=lambda x: x["tool"]):
            reads_s = ", ".join(f"`{x}`" for x in tm["reads"]) or "—(外部 API)"
            writes_s = ", ".join(f"`{x}`" for x in tm["writes"]) or "—"
            lines.append(
                f"| `{tm['tool']}` | {reads_s} | {writes_s} | `{tm['desc_sha8']}`·{tm['desc_len']} |"
            )
        lines.append("")
    out["MCP_TOOLS.md"] = "\n".join(lines) + "\n"

    # --- DEC 反向索引
    lines = ["# DEC 反向索引 · 代码/任务 → 管它的 DEC 号\n", head]
    lines += [
        "",
        "**怎么用**:要改某个文件前,先在这里查它挂着哪些 DEC —— 那是「看似冗余的代码」的",
        "免死金牌(铁律 11:删除/改回前必须先读 DEC 档案)。",
        "",
        "## 按 DEC 号反查(哪些文件归它管)",
        "",
        "| DEC | 文件数 | 文件 |",
        "|---|---:|---|",
    ]
    by_dec: dict[str, list[str]] = collections.defaultdict(list)
    for f, decs in xref.items():
        for d in decs:
            by_dec[d].append(f)
    for d in sorted(by_dec):
        fs = sorted(by_dec[d])
        shown = ", ".join(f"`{x}`" for x in fs[:6])
        more = f" …+{len(fs) - 6}" if len(fs) > 6 else ""
        lines.append(f"| DEC-{d} | {len(fs)} | {shown}{more} |")
    lines += ["", "## 按文件正查(它引用了哪些 DEC)", "", "| 文件 | DEC |", "|---|---|"]
    for f in sorted(xref):
        lines.append(f"| `{f}` | {', '.join('DEC-' + d for d in sorted(xref[f]))} |")
    out["DEC_XREF.md"] = "\n".join(lines) + "\n"

    # --- 告警(按族聚合 · 不然 trigger_advisory:<code>:<dir>:<price> 会炸成几百行)
    fam: dict[str, dict[str, Any]] = {}
    for a in alerts:
        k = str(a["key"])
        parts = k.split(":")
        name = ":".join(parts[:2]) if parts[0] == "job_soft_fail" else parts[0]
        ent = fam.setdefault(name, {"n": 0, "variants": 0, "last": ""})
        ent["n"] += a["n"]
        ent["variants"] += 1
        ent["last"] = max(ent["last"], a["last"])
    lines = ["# 飞书告警 30 天频次(按族聚合)\n", head]
    lines += [
        "",
        "🔴 **频次高 ≠ 真问题;频次高也 ≠ 假问题** —— 本表只数次数,",
        "逐族真假的判读在 `docs/SYSTEM_SELF_CHECKS.md` §5(唯一权威),不在这里。",
        "",
        "⚠️ **本段刻意不再给任何一族下结论**(2026-09-02 订正):原文写死一句",
        "「`cowork_stuck` 刷了最多次却全是历史误判」,而 §5 早已把那个归因**推翻**",
        "(那些是真阳性),2026-09-02 逐条复核再证 —— `deep_memo_batch` 停在 08-30、",
        "`overnight_sentinel` / `premarket_briefing` 停在 08-31,零产出,死于用量限额。",
        "🔑 一句冻在**生成器**里的判读,权威源改了它也不会跟着改,只会每晚重印一遍,",
        "**教人忽略一条真告警** —— 恰是它自己引用的「假阳性比漏报更毒」那条教训的反面实例。",
        "⇒ 生成物只落**可数的事实**,判断进 `MAP-*` / `SELF_CHECKS`(本文件抬头的规矩,",
        "这一段此前是唯一的例外)。",
        "",
        "`变体数` = 该族下不同 alert_key 的个数(带股票代码/价格的业务卡天然一事一 key)。",
        "",
        "| 告警族 | 30 日次数 | 变体数 | 最后一次 |",
        "|---|---:|---:|---|",
    ]
    for fam_name, ent in sorted(fam.items(), key=lambda kv: -int(kv[1]["n"])):
        lines.append(f"| `{fam_name}` | {ent['n']} | {ent['variants']} | {ent['last']} |")
    out["ALERTS.md"] = "\n".join(lines) + "\n"

    # --- TASKS(v6-E · 定时任务拓扑生成管道 —— 手写清单曾 26→14 靠手工订正 · DEC-258 两套载体)
    ctasks, layer2_src = collect_cowork_tasks()
    n_en = sum(1 for r in ctasks if r["enabled"])
    lines = [
        f"# LLM 定时任务拓扑(yaml 单一真相 · 两套注册表真扫 · enabled {n_en} / 总 {len(ctasks)})\n",
        head,
        "",
        f"> 注册表源:{layer2_src or LAYER2_NOT_FOUND}(本地墙钟 cron)。",
        "> **载体**(`runner`)= `config/schedule_expected.yaml` 声明的调度器(DEC-258 · 2026-10-02 起现役 = `claude_code`",
        "> Claude Code Desktop 本地定时任务;`cowork` 七条 disabled 保留 90 天回滚窗)。`cron=yaml` 列 = 注册表 cron 原文",
        "> 与 yaml 逐字一致否(`schedule_reconcile` 09:00 同一把尺);`旧载体仍 enabled` 非空 = 双载体同时启用(切换日先关那边)。",
        "> **期望北京(当日真实)** = yaml `beijing`(按该任务声明的 `tz` 写的稳态值)按**当日**本地偏移换算。",
        "> 10-04 本地进 UTC+11 后与稳态值重合,`(yaml 稳态 …)` 那一段会自动消失。`❌未登记` = 任务没进期望表(哨兵特性)。",
        "",
        "| 任务 | 载体 | enabled | cron(注册表) | cron=yaml | **期望北京(当日真实)** | cron 按哪个 tz 写 | model "
        "| prompt 文件 | spec | 登记 | 旧载体仍 enabled | lastRun |",
        "|---|:-:|:-:|---|:-:|---|:-:|---|:-:|:-:|---|:-:|---|",
    ]
    for r in ctasks:
        cm = r.get("cron_match")
        cm_txt = "—" if cm is None else ("✅" if cm else f"🔴≠`{r['yaml_cron']}`")
        legacy = r.get("legacy_enabled")
        legacy_txt = "" if legacy is None else ("🔴是" if legacy else "否")
        lines.append(
            f"| `{r['name']}` | {r['runner']} | {'✅' if r['enabled'] else ('—' if r['in_registry'] else '🔴缺')} | "
            f"`{r['cron']}` | {cm_txt} | {r['beijing_expected'] or '—'}{_yaml_note(r)}"
            f" | {r.get('beijing_tz') or '—'} | {r['model'] or '—'} | "
            f"{'✅' if r['l1_stub'] else '🔴缺'} | {'✅' if r['l3_spec'] else '🔴缺'} | "
            f"{r['registered']} | {legacy_txt} | {r['last_run']} |"
        )
    out["TASKS.md"] = "\n".join(lines) + "\n"

    # --- CHECKERS(v6-E · SELF_CHECKS 机器影子:清单机器导,判读文本留手写)
    checkers = collect_checkers(jobs)
    orphans = [c for c in checkers if c["status"] == "ORPHAN"]
    no_st = [c for c in checkers if c["selftest"] is False]
    lines = [
        f"# 自检器清单(SELF_CHECKS 机器影子 · {len(checkers)} 行 · 孤儿 {len(orphans)}"
        f" · scripts 类无反向自测 {len(no_st)})\n",
        head,
        "",
        "> 本表逐行核对 `docs/SYSTEM_SELF_CHECKS.md` 表格里引用的代码载体是否存在、",
        "> 是否仍在 job 注册表。**ORPHAN = 判读文本提到的文件已不存在**(载体被删而文本没更新",
        "> —— SELF_CHECKS 拆分后清单列以本表为准,判读/病史文本按行挂靠)。",
        "> 🗄️ **`RETIRED` 与 `ORPHAN` 是两回事**(`pending_work #459` · 2026-09-08):",
        "> `ORPHAN` = **有人删了载体而判读文本没跟上** ⇒ 需要有人去处理;",
        "> `RETIRED` = **主动退役且已在同一行写明**(🗄️ / 「标退役」)⇒ **已处理完毕,不是欠账**。",
        "> 此前两者取同一个值,孤儿报警里长期挂着必然出现、必然无害的行 —— 那是训练人忽略告警最快的方式。",
        "",
        '> 🔴 **自测列 = 变异测试覆盖面**(业界:*"A green suite can still lie"*)——',
        "> 一个检查器**报 0 条**有两种成因:真的干净,和**它自己坏了**,",
        "> 而两者在终端上长得一模一样。唯一能分开的是「打一个定向变异,看它会不会红」。",
        "> ❌ = 该 `scripts/*.py` 里没有 `--selftest` ⇒ **它的绿不可信**;— = 非 scripts 类(靠 pytest)。",
        "",
    ]
    if no_st:
        lines += ["## ⚠️ 无反向自测的检查器(它的「0 条」不可信)", ""]
        for c in no_st:
            lines.append(f"- **{c['name']}** — {', '.join(c['files'][:2])}")
        lines.append("")
    if orphans:
        lines += ["## 🔴 孤儿注释报警", ""]
        for c in orphans:
            lines.append(f"- **{c['name']}**(§{c['section']}):缺 {', '.join(c['missing'])}")
        lines.append("")
    lines += [
        "| 检查器 | 节 | 代码载体 | 注册job | 自测 | 状态 |",
        "|---|---|---|:-:|:-:|---|",
    ]
    for c in checkers:
        carrier_s = ", ".join(f"`{f}`" for f in c["files"][:2]) or "—"
        lines.append(
            f"| {c['name'][:48]} | {c['section'][:18]} | {carrier_s} | "
            f"{'✅' if c['registered_job'] else '—'} | "
            f"{'✅' if c['selftest'] else ('❌' if c['selftest'] is False else '—')} | "
            f"{c['status']} |"
        )
    out["CHECKERS.md"] = "\n".join(lines) + "\n"

    # --- CARDS(v6-E · audit_card_templates 固化拉取的生成物形态)
    card_rows, pusher, labels = collect_cards()
    lines = [
        f"# 飞书卡全量清单(CardPayload 直调 {len(card_rows)} 处 + Cowork 推送四档 + 键族登记)\n",
        head,
        "",
        "> 语义单一真相 = `src/feishu/cards.py` 两张映射表;审计法与八类语义见",
        "> `scripts/audit_card_templates.py` docstring。本表 = 那张终审表的 nightly 生成物形态。",
        "",
    ]
    cur = None
    for t, path, ln_no, fn, title in sorted(card_rows, key=lambda r: (r[0], r[1], r[2])):
        if t != cur:
            cur = t
            lines += [
                "",
                f"## {t} · {labels.get(t, '?')}",
                "",
                "| 调用点 | 函数 | 卡标题 |",
                "|---|---|---|",
            ]
        lines.append(f"| `{path}:{ln_no}` | `{fn}` | {title[:50]} |")
    lines += [
        "",
        "## Cowork 产物推送四档(`cowork_outputs_pusher._PRIORITY_MAP`)",
        "",
        "| 档 | 模板 | 紧急度 | emoji | 任务 |",
        "|---|---|---|---|---|",
    ]
    for tier, tpl, urg, emoji, tasks in pusher:
        lines.append(f"| {tier} | {tpl} [{labels.get(tpl, '?')}] | {urg} | {emoji} | {tasks} |")
    lines += render_card_key_family_lines(collect_card_key_families(card_rows))
    out["CARDS.md"] = "\n".join(lines) + "\n"

    return out


VERIFY_CASES = {
    "intraday_bars_daily": "query_intraday_path",
    "financial_statements": "query_financial_statements",
    "decision_winrate_strata": "query_winrate_strata",
}

#: 第二跳案例(2026-09-28 加 · 见 `_CONST_BLOB_SEP`)—— 表只在 MCP 工具的**第二跳** helper 里读 / 写。
#:    修前这两条都看不见:helper 所在模块有模块级字符串常量 ⇒ 它的调用名整段解析失败 ⇒ 第二跳断,
#:    `record_reflection` 在 `MCP_TOOLS.md` 里显示「不写任何表」。(表, 工具, 读 / 写)
VERIFY_SECOND_HOP = (
    ("reflections", "record_reflection", "write"),
    ("redflag_daily", "query_pending_rulings", "read"),
)


def verify() -> int:
    """方法反验:已知案例(表→MCP 读方 · 第二跳 · 点号模块三种写法 + 反向乱词)。不过 = 输出不可信,禁止采信。"""
    tables_raw = collect_tables()
    tnames = [r["name"] for r in tables_raw if r["kind"] == "table"]
    mcp, _ = scan_mcp(tnames, build_func_index())
    ok = True
    for tbl, want in VERIFY_CASES.items():
        got = mcp[tbl]["read"]
        good = want in got and "get_company_profile" not in got
        ok &= good
        print(f"  [{'OK ' if good else 'FAIL'}] {tbl:26s} mcp_read={sorted(got)}")
    for tbl, want, side in VERIFY_SECOND_HOP:
        got = mcp[tbl][side]
        good = want in got
        ok &= good
        print(f"  [{'OK ' if good else 'FAIL'}] 2hop {tbl:21s} mcp_{side}={sorted(got)}")
    # ── 案例 4~6(2026-09-03 加)· `SYSTEM_SELF_CHECKS` 载体写法的三种形态 ──
    #    🔴 **为什么非加不可**:这三种写法此前一种都认不出 ⇒ 50 个**有真载体**的检查器
    #    被判 `no_code_ref`(ok 136→186 / no_code_ref 75→39),
    #    而 `no_code_ref` 的语义是「这个检查器没有载体」⇒ **它们从没被做过 ORPHAN 体检**,
    #    载体被删也不会有人知道。判据一个字没错,**分母少了三整类写法**(铁律 47.1 D6)。
    for dotted, want in (
        ("fetch.ops_digest", "src/fetch/ops_digest.py"),  # ① 纯模块
        ("analytics.volatility::apply_stop_floor", "src/analytics/volatility.py"),  # ② :: 分函数
        (
            "ifind_supplement.supplement_table",  # ③ 点号连函数
            "src/fetch/ifind_supplement.py",
        ),
    ):
        hit = _resolve_dotted(dotted.split("::")[0])
        good = hit == want
        ok &= good
        print(f"  [{'OK ' if good else 'FAIL'}] dotted {dotted[:44]:44s} -> {hit}")
    # 🔴 反向那一半:乱词**必须**解析不出。只测正向 ⇒ 判据宽到「什么都算模块」也照样绿,
    #    而那会把 `no_code_ref` 换成一堆假 `ok` —— **认错载体的影子比少报的影子更贵,它会说谎。**
    for junk in ("some.random.words", "a.b", "已被替代.见下"):
        hit = _resolve_dotted(junk)
        good = hit is None
        ok &= good
        print(f"  [{'OK ' if good else 'FAIL'}] junk   {junk[:44]:44s} -> {hit}(应为 None)")
    # ── 案例 7(2026-10-02 · DEC-261 批 3 后半)· 本地读方一跳:经 `src/db/game_state.py` 读函数读表的模块要算读方,
    #    而不调它的模块不能被算进去(反向)。
    idx_ = build_func_index()
    code_ = scan_code(tnames, idx_)
    for tbl, want, side in (
        ("stock_game_state_daily", "src/fetch/evidence_pack_render.py", "read"),
        ("market_game_state_daily", "src/fetch/intel_jobs.py", "read"),
    ):
        if tbl not in code_:
            print(f"  [SKIP] 1hop {tbl} 表不存在(未迁移)")
            continue
        good = want in code_[tbl][side]
        ok &= good
        print(f"  [{'OK ' if good else 'FAIL'}] 1hop {tbl:26s} code_{side} ∋ {want}")
    if "stock_game_state_daily" in code_:
        junk_hit = "src/fetch/ops_digest.py" in code_["stock_game_state_daily"]["read"]
        ok &= not junk_hit
        print(
            f"  [{'OK ' if not junk_hit else 'FAIL'}] 1hop 反向 ops_digest ∉ stock_game_state_daily 读方"
        )
    # ── 案例 8(2026-10-29 · AUDIT A10)· LLM 载体口径:死目录不算 · 退役 INSTRUCTIONS 不算 · 「它已死」那一小句不算
    carriers = llm_carrier_files()
    dead = [
        str(f.relative_to(ROOT))
        for fs in carriers.values()
        for f in fs
        if _LLM_DEAD_PARTS & set(f.relative_to(ROOT).parts) or f.name == "INSTRUCTIONS.md"
    ]
    good = not dead and all(carriers.values())
    ok &= good
    print(
        f"  [{'OK ' if good else 'FAIL'}] carriers 三层非空 ∧ 无死目录 / INSTRUCTIONS 件(命中 {dead[:3]})"
    )
    for sample, word, expect in (
        (
            "档案家族已随 DEC-218 D2 退役(`coverage_dossier` 冻结 · `record_dossier` 已删)",
            "coverage_dossier",
            False,
        ),
        (
            "- **把 `stk_account_weekly` / 「45 家共识」当现役口径**:开户数表 2019 起停采",
            "stk_account_weekly",
            False,
        ),
        (
            "3. **退役硬判据(D8)**:`lifecycle_stage='ebb_tail'` 连续 10 个交易日 ⇒ 当晚必出去留判断;"
            "🔴 **连续天数只认一个数**:`direction_stage_daily` 的 `streak_days`",
            "direction_stage_daily",
            True,
        ),
    ):
        seen = live_mention(sample, (), word=word)
        good = seen is expect
        ok &= good
        print(f"  [{'OK ' if good else 'FAIL'}] live_mention {word:22s} -> {seen}(应为 {expect})")
    print("METHOD_VERIFIED" if ok else "METHOD_BROKEN · 输出不可采信")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true", help="只跑方法反验(3 已知案例)")
    args = ap.parse_args()
    if args.verify:
        return verify()

    from src.core.time_utils import now_cn

    ts = now_cn().strftime("%Y-%m-%d %H:%M")
    OUTDIR.mkdir(parents=True, exist_ok=True)
    rendered = render(ts)
    for fname, body in rendered.items():
        (OUTDIR / fname).write_text(body, encoding="utf-8")
        print(f"  wrote docs/generated/{fname}  ({len(body):,} 字符)")
    if LAYER2_NOT_FOUND in rendered.get("TASKS.md", ""):
        # PLAN-2026-09-02 1.10:生成物已写全,但 Layer2 没找到 ⇒ TASKS.md 是空表。
        # exit 2(区别于 1 = 生成失败)让 system_map_nightly 报 soft_fail,而不是像 08-28~09-01 那样静默五晚。
        print(f"{LAYER2_NOT_FOUND} ⇒ TASKS.md 空表 · exit 2", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
