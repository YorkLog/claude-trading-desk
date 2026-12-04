"""生成 `docs/generated/DATA_SOURCES.md` —— 写方 × 源 × 付费 · 两类最容易看不见的源问题(B2-3)。

## 它治什么(主计划 §1 机器② 载体错配)

「谁在写这张表」「免费源有没有排在付费源前面」—— 这些问题此前**只有代码注释**(档位 4),
而注释没有读方:2026-09-08 一轮里三条「iFinD 拿不到」的结论全部被真调推翻。⇒ 升档 3:机器产、勿手改、可 diff。

## 🔴 DEC-230(2026-09-17):iFinD 单一主源

`fallback._CHAINS` 链路由、AKShare / BaoStock / mootdx / Tushare 四个适配器、`source_state` 状态位整体删除 ⇒
原第 1-3 节(operation × 链序 / 链序判据 / 各源最近成功)随之删除。剩下两类判据面仍然会出事:

1. **yaml 补数链双写**:`ifind_supplement` / `tushare_supplement` 写同一张表 ⇒ 主键装不装得下两家
   (`tushare` 标 `emergency_only` 的表仅用于手动应急、`retired` 的表停取,都不算日常写方)
2. **仍调免费源 akshare 的 job**(`intel_jobs._safe_akshare_call` · 单源包装 · 含经 helper 的间接调用):
   期货类按拍板保留,其余是周一基础池换源前的残留 —— 处置登记面 = `src/fetch/self_chain_registry.py`

用法:`uv run python scripts/gen_data_sources.py`(改本脚本要先跑 `--selftest`)
"""

from __future__ import annotations

import ast
import pathlib
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "docs" / "generated" / "DATA_SOURCES.md"


def _yaml_pipeline_rows() -> list[dict[str, Any]]:
    """yaml 驱动的两条补数链(iFinD / tushare)× 它们的目标表 → 双写与主源。

    🔴 **补这一段是因为它漏掉了出事的那条链**(2026-09-09):
    本生成件首版只读 `fallback._CHAINS`(DEC-230 已删),而 `ifind_supplement` /
    `tushare_supplement` 这两条 **yaml 驱动**的补数链一个都不在里面 ——
    2026-09-07/08 iFinD 主源被 tushare 整片覆盖两天,这份「数据源清单」全绿。
    🔑 一份看不见一半链路的源清单,比没有更坏:它让人以为源的事已经有人看了。
    """
    import pathlib as _pl

    import yaml

    root = _pl.Path(__file__).resolve().parents[1]

    def _load(name: str) -> dict[str, Any]:
        return yaml.safe_load((root / "config" / name).read_text(encoding="utf-8")) or {}

    ifd = _load("ifind_field_mapping.yaml").get("tables") or {}
    tus = _load("tushare_field_mapping.yaml").get("tables") or {}
    ifind_t = {
        ((cfg or {}).get("target_table") or f"ifind_{n}")
        for n, cfg in ifd.items()
        if isinstance(cfg, dict)
    }
    tus_t = {
        str((cfg or {}).get("target_table"))
        for n, cfg in tus.items()
        if isinstance(cfg, dict)
        and not cfg.get("retired")
        and not cfg.get("emergency_only")
        and (cfg or {}).get("target_table")
    }
    tus_emergency = {
        str((cfg or {}).get("target_table"))
        for n, cfg in tus.items()
        if isinstance(cfg, dict) and cfg.get("emergency_only") and (cfg or {}).get("target_table")
    }
    out: list[dict[str, Any]] = []
    for table in sorted(ifind_t | tus_t | tus_emergency):
        writers = [v for v, m in (("ifind", ifind_t), ("tushare", tus_t)) if table in m]
        out.append(
            {
                "table": table,
                "writers": writers,
                "dual": len(writers) > 1,
                "tushare_emergency": table in tus_emergency,
            }
        )
    return out


def _emergency_cols_line(table: str) -> str:
    from src.core import data_dictionary as dd

    dd.reset_cache()
    cols = dd.emergency_columns(table)
    return f"{len(cols)}:`{', '.join(cols)}`" if cols else "⚠️ 字典无认证列(应急命令会拒绝)"


#: 直连 iFinD 的形态(不含 `ifind_realtime` 单出口)· 注释行不算
_DIRECT_IFIND_RE = re.compile(r"src\.fetch\.ifind_(?!realtime\b)\w+|\bifind_(?!realtime\b)\w+\.")


def count_direct_ifind_refs(src_text: str) -> int:
    """一份 MCP server 源码里直连 iFinD 的代码行数(纯函数 · `--selftest` 钉)。"""
    n = 0
    for line in src_text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if _DIRECT_IFIND_RE.search(s):
            n += 1
    return n


def _mcp_direct_ifind_refs() -> dict[str, int]:
    out: dict[str, int] = {}
    for p in sorted((ROOT / "src" / "mcp_servers").glob("*.py")):
        if p.name.startswith("_"):
            continue
        n = count_direct_ifind_refs(p.read_text(encoding="utf-8"))
        if n:
            out[p.stem] = n
    return out


def _pk_holds_both(table: str) -> str:
    """主键里有没有能把两家分开的列(`source_vendor` 或 `period` 这类判别列)。"""
    try:
        from src.db.pool import db_session

        with db_session() as conn:
            row = conn.execute(
                "SELECT pg_get_constraintdef(c.oid) AS d FROM pg_constraint c "
                "JOIN pg_class t ON t.oid = c.conrelid "
                "WHERE t.relname = %s AND c.contype = 'p'",
                (table,),
            ).fetchone()
        pk = str((row or {}).get("d") or "")
    except Exception as e:  # noqa: BLE001
        return f"?(读不到 · {type(e).__name__})"
    if "source_vendor" in pk:
        return f"✅ `{pk}`"
    if "period" in pk:
        return f"✅ 靠 `period` 天然隔离 · `{pk}`"
    return f"🔴 **装不下 —— 会互相覆盖** · `{pk}`"


def render() -> str:
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    lines: list[str] = [
        "# 数据源清单(生成件 · 勿手改)",
        "",
        f"> `scripts/gen_data_sources.py` 生成 · {now}",
        "> 🔴 **DEC-230(2026-09-17)iFinD 单一主源**:fallback 链路由与 AKShare / BaoStock / mootdx / Tushare 适配器已删;"
        "tushare 只在 yaml 标 `emergency_only` 的表上供手动应急;免费源只剩期货 / 新闻类(拍板保留)与周一待换源的残留(见第 2 节)。",
        "",
    ]
    # ── 4 · yaml 驱动的补数链(2026-09-09 补 · 见 _yaml_pipeline_rows docstring)
    yrows = _yaml_pipeline_rows()
    duals = [r for r in yrows if r["dual"]]
    lines += [
        "## 1 · yaml 补数链 × 目标表(`ifind_supplement` / `tushare_supplement`)",
        "",
        "> 这两条 yaml 驱动的补数链写着系统里相当一部分日频落表;"
        "`tushare` 标 `emergency_only` / `retired` 的表不算日常写方。",
        "",
        f"**双写表({len(duals)} 张)** —— 两条链写同一张表 ⇒ **主键必须装得下两家**,"
        "否则谁最后跑谁赢,而「谁最后」由两个 cron 的相对时刻决定。"
        "实证:`ifind_individual_capital_flow_daily` 主键原为 `(code, trade_date)`,"
        "2026-09-07 起 tushare 的 21:30 晚间兜底班排到 iFinD 19:30 之后,"
        "**把 6,291 行付费主源整片盖掉,连续两天零告警**"
        "(migration 0237 已把 `source_vendor` 补进主键)。",
        "",
        "| 目标表 | 写方 | 主键装得下两家吗 |",
        "|---|---|---|",
    ]
    for r in duals:
        lines += [
            f"| `{r['table']}` | {' + '.join(f'`{w}`' for w in r['writers'])} | "
            f"{_pk_holds_both(str(r['table']))} |"
        ]
    emergency = [r for r in yrows if r["tushare_emergency"]]
    lines += [
        "",
        f"单写表 {len(yrows) - len(duals)} 张(略)· 判据面见 "
        "`tests/unit/fetch/test_capflow_vendor_pk_0237.py`",
        "",
        f"**tushare 手动应急表**({len(emergency)} 张 · `python -m src.fetch.tushare_supplement --emergency <表>`)—— "
        "只在 iFinD 写方断流时手动跑,恢复后必须按各写方注释用 iFinD 覆盖回去:",
        "",
    ]
    lines += (
        [f"- `{r['table']}` · 认证列 {_emergency_cols_line(str(r['table']))}" for r in emergency]
        if emergency
        else ["- (无)"]
    )
    lines += [
        "",
        "> 认证列清单的单一真相 = `config/data_dictionary.yaml` `tables.<表>.emergency.columns`(W8 · DEC-250 · 2026-09-26 从 yaml `emergency_columns` 搬入);"
        "`daily_quotes` 的备源补缺(W4 · DEC-245 §6)写方自带映射,字典登记同一份列供核对。",
        "",
    ]
    # ── 1b · 实时口单出口(W8 · 拍板 10)· MCP server 直连 iFinD 引用计数
    direct = _mcp_direct_ifind_refs()
    total = sum(direct.values())
    lines += [
        "## 1b · 实时口单出口(W8 · DEC-250)· MCP server 直连 iFinD 的引用",
        "",
        f"> 口径:`src/mcp_servers/*.py` 里引用 `src.fetch.ifind_*` / `ifind_*.` 的**代码行数**(不含 `ifind_realtime` 单出口 · 不含注释行)。"
        f"目标是按 `ifind_realtime` 样板收口,**每次动到那个 server 时顺手收**(PLAN §2.A W8 · 不专门开工)。现值 **{total}** 行 · 期望方向:下降。",
        "",
        "| server | 直连行数 |",
        "|---|---:|",
    ]
    lines += [f"| `{k}` | {v} |" for k, v in sorted(direct.items(), key=lambda kv: (-kv[1], kv[0]))]
    lines += [""]
    # ── 2 · 仍调免费源 akshare 的 job(2026-09-10 补 · `pending_work #539` · 2026-09-17 补间接调用)
    ajobs = _akshare_job_rows()
    a_fossil = [r for r in ajobs if r["fossil"]]
    a_free = [r for r in ajobs if r["all_free"]]
    a_switched = [r for r in ajobs if r.get("switched")]
    lines += [
        f"## 2 · 仍调免费源 akshare 的 job(`{_AKSHARE_JOB_FILE}` · {len(ajobs)} 个)",
        "",
        "> 🔴 调用点写在函数体里(含经 `_run_*` 这类 helper 的**间接**调用),任何模块级清单都看不见"
        "⇒ 本节按 AST 扫调用点(2026-09-10 首版曾报 `0 条 = 假绿`;2026-09-17 补认间接调用,质押两个 job 此前漏网)。",
        "> 🔑 `_safe_akshare_call` 是**单源**包装(DEC-230 起没有备用后端参数)⇒ **凡调它的 job,取数源必然是免费源**;"
        "只剩「付费源是不是先调、免费源只是应急或补列」一个问题。",
        "",
        f"**A · 化石链序**({len(a_fossil)} 个)—— 免费源在头,而**付费源就在同一个函数里兜底** "
        "⇒ 反爬时先把免费源重试穿(实测 em 6 次 × 120s = 单轮 12 分钟)才轮到付费主源。"
        "按 `DEC-230`(iFinD 唯一主源 · 一类数据一个源)这个形态本身就不该存在。",
        "",
    ]
    lines += (
        [
            f"- `{r['job']}` · 兜底见 {'/'.join(f'`{m}`' for m in r['paid_backup'])}"
            f" · **{r['disposition']}** —— {r['evidence']}"
            for r in a_fossil
        ]
        if a_fossil
        else ["- (无)"]
    )
    lines += [
        "",
        f"**B · 免费源单写**({len(a_free)} 个)—— 没有付费头源,整张表由免费源写 ⇒ 按 `DEC-230` "
        "要么换 iFinD 单写、要么有拍板豁免(处置列写明是哪一种)。"
        "⚠️ 判「iFinD 有没有等价口径」**必须带一次真调证据**,「声明式的做不到」只说明没试过。",
        "",
    ]
    lines += (
        [f"- `{r['job']}` · **{r['disposition']}** —— {r['evidence']}" for r in a_free]
        if a_free
        else ["- (无)"]
    )
    lines += [
        "",
        f"**C · 已换头**({len(a_switched)} 个)—— 付费头源 helper 先于 `_safe_akshare_call` 被调,"
        "免费源只剩应急或补列。判据认的是**调用顺序**,不是注释。"
        "⚠️ 「付费写头几列 + 免费补其余列」是**两源拼行**,按 `DEC-230` 同样要换 iFinD 单写(处置列写明)。",
        "",
    ]
    lines += (
        [
            f"- `{r['job']}` · 头源 `{r['paid_head']}` · **{r['disposition']}** —— {r['evidence']}"
            for r in a_switched
        ]
        if a_switched
        else ["- (无)"]
    )
    lines += [
        "",
        "**处置列的来源** = `src/fetch/self_chain_registry.py`(2026-09-10 · `#539` 后半 · 每条带一次真调证据"
        "与 pending_work 编号;处置值以 `DISPOSITIONS` 为单一真相:`switchable_pending` / `partial_paid_available` /"
        " `keep_by_ruling` / `blocked_by_quota` / `orphan_feed` / `switched_paid_head`)。🔴 印出 `未登记处置` 的 job = 判据面新扫到而登记面没跟上,"
        "`tests/unit/fetch/test_self_chain_registry.py` 会红。",
        "",
    ]
    return "\n".join(lines) + "\n"


#: 第三类判据面要扫的文件(仍调免费源 akshare 的 job 都住这里)
_AKSHARE_JOB_FILE = "src/fetch/intel_jobs.py"

#: 付费源标识 · 🔴 **刻意不含 `ths`** —— 同名不同物(铁律 36.4 #4):
#: `ak.stock_board_concept_name_ths()` 是 **akshare 走同花顺网页(免费)**,
#: 而 iFinD 也叫同花顺(付费)。把 `ths` 算进来会把一条纯免费链误判成「有付费备源」。
_PAID_MARKS: tuple[str, ...] = ("ifind", "tushare")


#: 付费头源 helper 的命名形态(`intel_jobs` 里换头后的函数:问财 / tushare / EDB 作头 · 免费链降应急)
_PAID_HEAD_HELPER = re.compile(r"_wencai_|_via_wencai|_via_tushare|_from_tushare|_edb_head")


class _PaidSourceProbe(ast.NodeVisitor):
    """在一个函数体内找「有没有真的调到付费源」· **只看 AST 节点,天然不看注释**.

    为什么不用文本 grep:注释会过期,而「注释里提到 iFinD」不等于「代码真的会调它」。
    AST 里没有注释 ⇒ 命中的一定是标识符 / 字符串 / import,那些才是真代码。
    """

    def __init__(self, akshare_names: frozenset[str] = frozenset({"_safe_akshare_call"})) -> None:
        self.akshare_names = akshare_names
        self.paid: set[str] = set()
        self.akshare_call = False
        self._seq = 0
        self.akshare_first_at: int | None = None
        self.paid_head_first_at: int | None = None
        self.paid_head: str | None = None

    def _chk(self, text: str | None) -> None:
        low = (text or "").lower()
        for mark in _PAID_MARKS:
            if mark in low:
                self.paid.add(mark)

    def visit_Name(self, node: ast.Name) -> None:
        self._chk(node.id)
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        self._chk(node.attr)
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, str):
            self._chk(node.value)
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        self._chk(node.module)
        for a in node.names:
            self._chk(a.name)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        fn = node.func
        name = fn.id if isinstance(fn, ast.Name) else getattr(fn, "attr", "")
        self._seq += 1
        if name in self.akshare_names:
            self.akshare_call = True
            if self.akshare_first_at is None:
                self.akshare_first_at = self._seq
        elif _PAID_HEAD_HELPER.search(name):
            # 2026-09-10 换头后的形态:job 先调付费头源 helper,再把 _safe_akshare_call 当应急 ⇒ 不是化石
            if self.paid_head_first_at is None:
                self.paid_head_first_at = self._seq
                self.paid_head = name
        self.generic_visit(node)


def _akshare_job_rows(src_text: str | None = None) -> list[dict[str, Any]]:
    """第三类判据面:**仍调免费源 akshare** 的 job × 付费源在它里面的位置(`pending_work #539`).

    🔴 **补这一段是因为模块级清单看不见它**(2026-09-10 · 同型第三次):调用点写在函数体里,
    当时 19 个调用点 / 14 个 job 全部漏网;2026-09-17 又补认经 helper 的**间接**调用(质押两个 job 此前漏网)。
    判据面的名字集合 = `self_chain_registry.akshare_call_names`(与测试共用一份)。

    🔑 **判据为什么这么写**:`_safe_akshare_call` 是单源包装(DEC-230 删了备用后端参数)
    ⇒ **凡调它的 job,取数源必然是免费源**。于是只剩一个问题:同一个 job 里**付费源在哪** ——
    - 付费 helper **先**调 ⇒ **已换头**(免费源只剩应急或补列;两源拼行按 DEC-230 仍要换单写)
    - 付费源**后**出现 ⇒ **化石链序**(免费在头、付费兜底)
    - 没有付费源 ⇒ **免费源单写**

    实证(2026-09-10 东财持续反爬 · DEC-230 前):`fetch_capital_flow_30min` = `em → ths → iFinD`,
    单轮光 em 重试就 6 次 × 120s = 12 分钟,而付费主源就在链尾等着没被用。
    """
    root = pathlib.Path(__file__).resolve().parent.parent
    text = src_text if src_text is not None else (root / _AKSHARE_JOB_FILE).read_text("utf-8")
    tree = ast.parse(text)
    from src.fetch.self_chain_registry import akshare_call_names

    ak_names = akshare_call_names(text)
    out: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or not node.name.startswith("job_"):
            continue
        probe = _PaidSourceProbe(ak_names)
        # 🔴 跳过函数 docstring:它在 AST 里也是字符串常量,「与 tushare late_retry 同范式」这种说明文字
        #    会被当成「真调了付费源」(2026-09-17 实测把质押补跑 job 误报成化石链序)
        body = node.body
        if (
            body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            body = body[1:]
        for stmt in body:
            probe.visit(stmt)
        if not probe.akshare_call:
            continue
        # 处置登记(`#539` 后半):判据面扫到的每个 job 在登记面必须有一条;没有 = 🔴 印出来
        from src.fetch.self_chain_registry import disposition_of

        entry = disposition_of(node.name)
        # 2026-09-10 换头后的第三种形态:付费头源 helper **先于** `_safe_akshare_call` 被调 ⇒ 免费链只是应急
        switched = (
            probe.paid_head_first_at is not None
            and probe.akshare_first_at is not None
            and probe.paid_head_first_at < probe.akshare_first_at
        )
        out.append(
            {
                "job": node.name,
                "free_head": not switched,  # 未换头 ⇒ 链头必然是 akshare(免费)
                "paid_head": probe.paid_head if switched else None,
                "paid_backup": sorted(probe.paid),
                # 判据①同型:免费在头 ∧ 链里有付费源 ⇒ 化石链序(已换头的不算)
                "fossil": bool(probe.paid) and not switched,
                # 免费源单写:同一个 job 里没有付费源(已换头的不算)
                "all_free": (not probe.paid) and not switched,
                "switched": switched,
                "disposition": entry["disposition"] if entry else "🔴 未登记处置",
                "evidence": entry["evidence"]
                if entry
                else "(登记面没有这个 job · 见 self_chain_registry.py)",
            }
        )
    return sorted(out, key=lambda r: str(r["job"]))


def selftest() -> int:
    """反向自测:自建链判据必须**抓得住真实犯案形态**(铁律 48.3 ②)。"""
    # ── W8 · 直连 iFinD 计数(合成源码 · 不碰生产文件)
    probe = (
        "from src.fetch.ifind_realtime import quotes\n"  # 单出口 ⇒ 不算
        "# from src.fetch.ifind_lhb import x\n"  # 注释 ⇒ 不算
        "from src.fetch.ifind_http import call\n"  # 直连 ⇒ 1
        "rows = ifind_wencai.query(q)\n"  # 直连 ⇒ 1
        "tag = 'ifind_realtime'\n"  # 字面量含 realtime ⇒ 不算
    )
    got = count_direct_ifind_refs(probe)
    if got != 2:
        print(f"  [FAIL] W8 直连 iFinD 计数 = {got}(应为 2)")
        return 1
    print("  [OK ] W8 直连 iFinD 计数 2/2(单出口与注释不算)")
    # ── 第三类判据面(`pending_work #539`)· 4 例反向自测 ──────────────────
    # 🔴 造条件走**合成源码文本**,不碰生产文件(铁律 38⑤-a:破坏与验证不许同对象)
    fossil_src = """
def job_probe_fossil():
    df, err = _safe_akshare_call("x", lambda: ak.foo())
    if err:
        ifind_agg = fetch_capital_flow_snapshot()
    return df
"""
    ajr = _akshare_job_rows(fossil_src)
    assert len(ajr) == 1 and ajr[0]["fossil"] is True, "化石链序(免费在头+iFinD 兜底)没被抓到"
    assert ajr[0]["all_free"] is False
    # 处置登记(`#539` 后半):合成 job 不在登记面 ⇒ 必须印 🔴,不许静默给默认值
    assert ajr[0]["disposition"].startswith("🔴"), "未登记的自建链 job 没被标 🔴"
    # 真文件:判据面扫到的每个 job 都得有登记(登记面落后 = 这里红,不等周会)
    unregistered = [r["job"] for r in _akshare_job_rows() if r["disposition"].startswith("🔴")]
    assert not unregistered, f"自建链 job 没有处置登记:{unregistered}"

    allfree_src = """
def job_probe_allfree():
    df, err = _safe_akshare_call("x", lambda: ak.foo())
    return df
"""
    ajr = _akshare_job_rows(allfree_src)
    assert len(ajr) == 1 and ajr[0]["all_free"] is True, "免费源单写没被抓到"
    assert ajr[0]["fossil"] is False, "无付费源却被报成化石"

    # 🔴 docstring 里提到付费源 ≠ 真调了付费源(2026-09-17 质押补跑 job 曾因此被误报成化石链序)
    docstring_trap_src = '''
def job_probe_docstring_trap():
    """与 21:30 tushare late_retry 同范式 · iFinD 恢复后换单写"""
    df, err = _safe_akshare_call("x", lambda: ak.foo())
    return df
'''
    ajr = _akshare_job_rows(docstring_trap_src)
    assert ajr[0]["all_free"] is True and ajr[0]["fossil"] is False, (
        "docstring 里的付费源字样被当成真调 —— 注释 / 说明不是代码"
    )

    # 🔴 同名不同物:`ths` 是 akshare 的同花顺网页(免费),不许被当成 iFinD(付费)
    ths_trap_src = """
def job_probe_ths_trap():
    df, err = _safe_akshare_call("x", lambda: ak.stock_board_concept_name_ths())
    return df
"""
    ajr = _akshare_job_rows(ths_trap_src)
    assert ajr[0]["all_free"] is True, "`ths`(akshare 免费口)被误当成付费源 —— 铁律 36.4 #4"

    # 不调 _safe_akshare_call 的 job 不许进判据面(否则全仓 job 都会被扫进来)
    clean_src = """
def job_probe_clean():
    return fetch_from_ifind()
"""
    assert _akshare_job_rows(clean_src) == [], "不调免费源的 job 被误收"

    # 🔴 2026-09-17 · 经 helper 的间接调用必须被认出(质押两个 job 曾因此不在 §2 里)
    indirect_src = """
def _run_probe_fetch():
    df, err = _safe_akshare_call("x", lambda: ak.foo())
    return df

def job_probe_indirect():
    return _run_probe_fetch()
"""
    ajr = _akshare_job_rows(indirect_src)
    assert [r["job"] for r in ajr] == ["job_probe_indirect"], "经 helper 的间接调用没被认出"
    assert ajr[0]["all_free"] is True

    # 🔴 2026-09-10 换头后的第三种形态:付费 helper **先于** _safe_akshare_call ⇒ 已换头,不许再报化石 / 全免费
    switched_src = """
def job_probe_switched():
    wc = _limit_up_via_wencai("20260910")
    if wc is None:
        df, err = _safe_akshare_call("x", lambda: ak.foo())
    return tushare_thing()
"""
    ajr = _akshare_job_rows(switched_src)
    assert len(ajr) == 1 and ajr[0]["switched"] is True, "已换头(付费 helper 先调)没被认出"
    assert ajr[0]["fossil"] is False and ajr[0]["all_free"] is False, "已换头被误报成化石 / 全免费"
    assert ajr[0]["paid_head"] == "_limit_up_via_wencai"
    # 反向:付费 helper 在 akshare **之后**才调(真兜底)⇒ 仍是化石,不许被「有付费 helper」这个词放过
    late_paid_src = """
def job_probe_late_paid():
    df, err = _safe_akshare_call("x", lambda: ak.foo())
    if err:
        return _block_trade_summary_via_tushare(today)
    return df
"""
    ajr = _akshare_job_rows(late_paid_src)
    assert ajr[0]["switched"] is False and ajr[0]["fossil"] is True, (
        "付费 helper 在后当兜底,却被判成已换头"
    )

    print(
        "selftest PASS · 8 例(仍调免费源 akshare 的 job:化石命中 / 免费单写命中 / docstring 不误判 / ths 不误判 / "
        "无 akshare 调用不误收 / 间接调用认出 / 已换头认出 / 付费在后仍化石)"
    )
    return 0


def main() -> int:
    if "--selftest" in sys.argv:
        return selftest()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
