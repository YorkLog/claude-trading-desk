"""规则预算审计:LLM 任务有效加载字符统计 → rule_budget_snapshot(周日 19:10 · 0 LLM)

⚠️ DEC-171 钦定(2026-08-01 · v4 全链重构批1 ④ 本地 job 群)· 重大变更需用户当场拍板
   施工权威 = docs/redesign-2026-08/modules/design_E_feedback.md §2.3(当时叫「规则预算 zero-sum」· 2026-08-18 改审计触发线 · 2026-10-11 预算线取消 · DEC-279 ⑨)

三层结构(early_footprint 范式):
- 数据层:FS 扫 cowork-projects-source/scheduled-tasks/<task>/SKILL.md(Layer3)+ _shared 引用
  + Project INSTRUCTIONS(config/rule_budget_map.yaml 映射)· PG 读上期快照/写本期快照
- 纯函数层:_shared 引用正则抽取 / 预算映射 / 快照行组装(全可单测零 IO)
- 编排层:run_rule_budget_audit + @scheduled_job(周日 19:10 · trading_day_only=False)

口径(design_E §2.3-2.4):
- 有效加载字符 = Layer3 SKILL.md + 其显式引用的 _shared 文件 + Project INSTRUCTIONS(映射到才计)
- 字符 = len(text)(代码块/示例都算——LLM 都要读 · 负担一样);_shared 被多任务共享重复计入
  各任务(故意的:每任务的加载负担就是含共享部分的全量)
- 🔴 **预算线已取消(DEC-279 ⑨ · 2026-10-11 用户拍板(略))**:只算字数与周变化,
  不再有「预算 / 超线」。那条线不直接限制分析,但名字叫预算会把人往「规则少加、压一压」推(铁律 36.1 早禁为删而删);
  规则会不会写乱交给死引用检查(`audit_spec_dead_refs` / `audit_meta_files`)与「一条规则一个家」(DEC-218 D11)。
  原档(8000 / 12500 / 现值 +10%)与依据见 git 历史、DEC-173 批4、`pending_work #796`、`docs/rules_graveyard.md` 2026-10-11 条。
- delta_vs_prev = 与上一次快照差(无上期 → NULL)
- 批1 基线模式:不推卡(legacy 超标是已知事实 = 批3 大赦材料)· 只落快照 + log
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import psycopg
import yaml

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
TASKS_ROOT = ROOT / "cowork-projects-source" / "scheduled-tasks"
PROJECTS_ROOT = ROOT / "cowork-projects-source"
MAP_PATH = ROOT / "config" / "rule_budget_map.yaml"


# spec 里显式引用的 _shared 文件(md/py/html · 任务书钦定正则)
_SHARED_REF_RE = re.compile(r"_shared[/\\]([\w\-.]+\.(?:md|py|html))")

# ⚠️ 批0 0.6 钦定(2026-08-09 · 用户拍板)· 重大变更需当场拍板 · 不允许凭感觉删除
#
# **载荷分类**:`_SHARED_REF_RE` 把 `.py` / `.html` 也算进「规则字符」,但那两类不是 LLM 读的规则:
#   · `postflight_check.py`(**28,363 字符** @2026-08-09)是 **Bash 跑的自检脚本**,LLM 不读它;
#   · `DASHBOARD_TEMPLATE.html`(4,233)是渲染模板,同理。
# 计进总量不算错(它们确实是任务的一部分),但**混进「LLM 有效加载字符」就把预算账灌歪了** ——
# 预算这条铁律要管的是「LLM 每次要读多少规则」,不是「这个任务牵涉多少文件」。
# ⇒ `total_chars` 保持原口径不动(向后兼容 · 历史快照可比),另出 `llm_read_chars` 供周会看。
_BASH_EXEC_SUFFIXES = (".py",)
_TEMPLATE_SUFFIXES = (".html",)


def payload_kind(filename: str) -> str:
    """_shared 载荷分类:llm_read(规则文本)/ bash_exec(脚本)/ template(渲染模板)."""
    low = filename.lower()
    if low.endswith(_BASH_EXEC_SUFFIXES):
        return "bash_exec"
    if low.endswith(_TEMPLATE_SUFFIXES):
        return "template"
    return "llm_read"


# ============================================================================
# 纯函数层(零 IO · 全单测)
# ============================================================================


def extract_shared_refs(text: str) -> list[str]:
    """抽取 spec 显式引用的 _shared 文件名(去重保序 · 只认 md/py/html)"""
    seen: list[str] = []
    for m in _SHARED_REF_RE.finditer(text):
        name = m.group(1)
        if name not in seen:
            seen.append(name)
    return seen


def shared_on_demand_refs(shared_dir: Path) -> dict[str, list[str]]:
    """`_shared` 文件**内部**再引用的 `_shared` 文件 → {被引文件: [引它的文件]}.

    🔴 **为什么要有这个函数**(2026-08-17 踩过一次 · 2026-08-18 差点又踩):
    `extract_shared_refs` 只扫**任务 spec**,不跟随 `_shared` 文件内部的条件 `Read` 指令。
    于是 `HARD_RULES_APPENDIX.md` 在任何「谁引用了它」的统计里都是 **0 读方**,
    长得**和一个可以归档的死文件一模一样** —— 而 `HARD_RULES.md:476` 明写
    「需要上述任一节完整正文时 → `Read _shared/HARD_RULES_APPENDIX.md`」(DEC-154 P-D 有意拆分)。
    2026-08-17 就是照那个读数判它「活读方 0 ⇒ 可归档」,`pending_work#193` 专门写了
    「别再照那句做」。

    ⚠️ **刻意不把它计进每轮负载** —— 它本来就是「按需 Read」,计进去等于取消 DEC-154 的收益。
    本函数只负责让它在名册里显示成 `on_demand` 而不是 `零活读方`:
    **账没算错,是报表会误导人。**
    """
    out: dict[str, list[str]] = {}
    if not shared_dir.is_dir():
        return out
    for f in sorted(shared_dir.glob("*.md")):
        try:
            text = f.read_text(encoding="utf-8")
        except Exception:  # noqa: BLE001 · 读不到就跳过,不猜
            continue
        for ref in extract_shared_refs(text):
            if ref == f.name:  # 自引(如「本文件 = ...」)不算
                continue
            out.setdefault(ref, []).append(f.name)
    return out


def build_snapshot_row(
    *,
    task_id: str,
    layer3_chars: int,
    shared_chars: dict[str, int | None],
    instructions_chars: int | None,
    instructions_state: str,
    prev_total: int | None,
    task_enabled: bool | None = None,
    layer3_source: str | None = None,
) -> dict[str, Any]:
    """快照行组装(纯计算):total/delta_vs_prev/details(预算线已取消 · `budget_chars` / `over_budget` 恒 None · DEC-279 ⑨)

    shared_chars 值 None = 引用了但 _shared 缺文件(details 标 missing · 不计字符不猜)。
    instructions_state ∈ counted / unmapped / missing_file。

    ⚠️ 批0 0.6 新增三维(`total_chars` 口径一个字没动 · 历史快照仍可比):
    - `task_enabled`:Layer2 真值 · None = Layer2 不可达(如实标缺位,不默认 True)
    - `llm_read_chars`:剔除 bash_exec / template 载荷后的「LLM 真要读的字符」
    - (原 `instructions_ui_chars` + `instructions_drift` 两维 = Cowork UI 手贴副本 · 2026-10-29 停写:Cowork 10-06 移除、
      两列近两期只对停用任务有值(AUDIT A12)· 列本身待代码上线 + 重启后另一支 contract 迁移 DROP · 铁律 35)
    """
    shared_sum = sum(v for v in shared_chars.values() if v is not None)
    # LLM 真读的那部分:只算 llm_read 类 _shared(postflight_check.py 是 Bash 跑的、
    # DASHBOARD_TEMPLATE.html 是渲染模板 —— 计进 total 不算错,混进「规则负担」就是灌歪账)
    llm_shared_sum = sum(
        v for k, v in shared_chars.items() if v is not None and payload_kind(k) == "llm_read"
    )
    total = layer3_chars + shared_sum + (instructions_chars or 0)
    llm_read = layer3_chars + llm_shared_sum + (instructions_chars or 0)
    details: dict[str, Any] = {
        "layer3_chars": layer3_chars,
        "shared_files": shared_chars,
        "shared_chars_sum": shared_sum,
        "instructions_chars": instructions_chars,
        "instructions": instructions_state,
        "shared_payload_kinds": {k: payload_kind(k) for k in shared_chars},
    }
    if layer3_source and layer3_source != task_id:
        # 复用别人 spec 的任务(历史例:industry_chain_research_wed → 周日档 · v6 拍板#2 已删档,机制保留)
        details["layer3_source"] = layer3_source
    if instructions_state == "unmapped":
        details["instructions_unmapped"] = True
    missing = sorted(k for k, v in shared_chars.items() if v is None)
    if missing:
        details["shared_missing"] = missing
    return {
        "task_id": task_id,
        "total_chars": total,
        "budget_chars": None,  # DEC-279 ⑨ 预算线取消(列保留 · 新行 NULL · 迁移 0291)
        "over_budget": None,
        "delta_vs_prev": (total - prev_total) if prev_total is not None else None,
        "details": details,
        "task_enabled": task_enabled,
        "llm_read_chars": llm_read,
    }


# ============================================================================
# 数据层(FS 扫描 + PG 读写)
# ============================================================================


def load_task_project_map(path: Path | None = None) -> dict[str, str | None]:
    """task_id → project 目录名映射(config/rule_budget_map.yaml · 缺文件 → 全 unmapped)"""
    p = path if path is not None else MAP_PATH
    if not p.is_file():
        logger.warning(f"rule_budget_audit · 映射缺失 {p} · 全部任务 INSTRUCTIONS 不计入")
        return {}
    raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    tasks = raw.get("tasks") or {}
    out: dict[str, str | None] = {}
    for k, v in tasks.items():
        out[str(k)] = str(v) if v else None
    return out


# ⚠️ 批0 0.6 · 注册表 = enabled 与「真 task 清单」的唯一真相;DEC-258(2026-10-02)起两套调度器
#   (Cowork / Claude Code Desktop)同构,读口收口到 `task_runner_registry.read_all_task_regs`
#   (每任务取 yaml 声明的 runner 那条;Cowork disabled 的同名条目不覆盖 Claude Code enabled 的)。
#   本模块起初自己写了一份 glob —— 那就是第三份实现,正是这批在治的病。删掉,改 import。


def load_layer2_registry(path: Path | None = None) -> dict[str, dict[str, Any]]:
    """注册表 → {task_id: {enabled, cron, layer1_stub, runner}}(读不到 → 空 dict 如实降级).

    ⚠️ task_id 取自 `filePath` 所在目录名(prompt / stub 的父目录)—— 那才是两套 daemon 认的名字。
    传 `path` = 只读那一份(Cowork 语义 · 测试注入);不传 = 两套合并(DEC-258)。
    """
    from src.scheduler.task_runner_registry import (
        RUNNER_COWORK,
        read_all_task_regs,
        read_registry,
    )

    if path is not None:
        regs = read_registry(RUNNER_COWORK, path)
        if regs is None:
            logger.warning(
                f"rule_budget_audit · 注册表读取失败 {path} · enabled 维度缺位(如实标 None)"
            )
            return {}
        merged = regs
    else:
        merged, readable = read_all_task_regs()
        if not any(readable.values()):
            logger.warning(
                "rule_budget_audit · 两套注册表都不可达 · enabled 维度本轮缺位(如实标 None)"
            )
            return {}
    out: dict[str, dict[str, Any]] = {}
    for name, t in merged.items():
        if not t.file_path:
            continue
        out[name] = {
            "enabled": bool(t.enabled),
            "cron": t.cron,
            "layer1_stub": t.file_path,
            "runner": t.runner,
        }
    return out


def _normalize_text(text: str) -> str:
    """行尾 / 首尾空白归一(git INSTRUCTIONS 字数口径 · 原借 `instructions_drift._normalize`,该模块 Cowork 分支 2026-10-29 撤后自带)."""
    return "\n".join(
        line.rstrip() for line in (text or "").replace("\r\n", "\n").split("\n")
    ).strip()


# 🪦 `load_ui_instructions` / `load_drifted_projects`(Cowork spaces.json 手贴副本字数 + 漂移判定)2026-10-29 删(AUDIT A12)。


# prompt / stub 里指向完整 spec 的那一行(stub 的唯一职责就是引路 · 两套载体的 prompt 文件同款)
_LAYER3_REF_RE = re.compile(r"scheduled-tasks[/\\]([\w\-.]+)[/\\]SKILL\.md")


def resolve_layer3_dir(stub_path: str) -> str | None:
    """从 prompt / stub 正文解析它真正指向的 spec 目录名(Claude Code `~/.claude/scheduled-tasks/<t>/SKILL.md` 同款).

    ⚠️ **不按 task 名猜目录**:`industry_chain_research_wed`(enabled · 周三档)没有自己的
    Layer3 目录,stub 明写「Read `industry_chain_research/SKILL.md` 全文 · 与周日同一份 spec」
    ⇒ 按目录遍历它**完全不入账**,真实负载 155,783 字符凭空消失。
    反向的坑同样真:`sunday_briefing_prep` 在 Layer2 里但**已退役**(stub 616 字符 ·
    DEC-163 批4 2026-07-12 就裁定要删,至今没删)—— 它没有 Layer3 指向,如实返 None 不入账。
    """
    p = Path(stub_path)
    if not p.is_file():
        return None
    m = _LAYER3_REF_RE.search(p.read_text(encoding="utf-8"))
    return m.group(1) if m else None


def scan_task_specs(tasks_root: Path | None = None) -> list[dict[str, Any]]:
    """扫 scheduled-tasks/<task>/SKILL.md(排除 _shared)→ layer3 字符 + _shared 引用清单"""
    root = tasks_root if tasks_root is not None else TASKS_ROOT
    out: list[dict[str, Any]] = []
    if not root.is_dir():
        logger.warning(f"rule_budget_audit · 任务目录缺失 {root}")
        return out
    for d in sorted(p for p in root.iterdir() if p.is_dir() and p.name != "_shared"):
        skill = d / "SKILL.md"
        if not skill.is_file():
            logger.warning(f"rule_budget_audit · {d.name} 无 SKILL.md · 计 0 字符入账(如实)")
            out.append(
                {"task_id": d.name, "layer3_chars": 0, "shared_refs": [], "layer3_source": d.name}
            )
            continue
        text = skill.read_text(encoding="utf-8")
        out.append(
            {
                "task_id": d.name,
                "layer3_chars": len(text),
                "shared_refs": extract_shared_refs(text),
                "layer3_source": d.name,
            }
        )
    return out


def load_segments_map() -> dict[str, tuple[str, ...]]:
    """`schedule_expected.yaml` → {任务: 它运行时还要 Read 的段 spec}(DEC-260 合一任务 · 2026-10-03 升级质量复核收尾).

    `segments` 声明的任务直接取;`retry_of` 指向它的重试槽继承父任务的段(同一份 spec 与 ckpt)。
    读不到 yaml ⇒ 空表(如实:主干只计自己那份,与改前同口径,不猜)。
    """
    try:
        from src.scheduler.task_runner_registry import load_expected

        exp = load_expected()
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"rule_budget_audit · 读不到 schedule_expected.yaml · 段 spec 不计入({e!s:.100})"
        )
        return {}
    out: dict[str, tuple[str, ...]] = {n: t.segments for n, t in exp.tasks.items() if t.segments}
    for n, t in exp.tasks.items():
        if t.retry_of and t.retry_of in out and n not in out:
            out[n] = out[t.retry_of]
    return out


def append_segment_specs(
    row: dict[str, Any], segments: tuple[str, ...], root: Path
) -> dict[str, Any]:
    """把合一任务运行时要 Read 的段 spec 并进它的 layer3 账(纯 FS 读 · 同名 `_shared` 引用去重).

    🔴 病(2026-10-03 · 原 `TASK_BUDGET_OVERRIDES` 注里写着的口径缺口 · 该常量已随 DEC-279 ⑨ 预算线取消删除):`night_chain_trunk` 的 spec 只有 3 万字符,
    而它开场就 Read 研判场 + 庭两份段 spec(合计 20 万+)⇒ 账面只记三分之一,字数读数对真负载失明。
    缺的段 spec 计 0 并记进 `segment_missing`(如实 · 不猜)。
    """
    if not segments:
        return row
    refs = list(row.get("shared_refs") or [])
    seg_chars = 0
    sources: list[str] = []
    missing: list[str] = []
    for seg in segments:
        f = root / seg / "SKILL.md"
        if not f.is_file():
            missing.append(seg)
            continue
        t = f.read_text(encoding="utf-8")
        seg_chars += len(t)
        sources.append(seg)
        for r in extract_shared_refs(t):
            if r not in refs:
                refs.append(r)
    out = {
        **row,
        "layer3_chars": int(row.get("layer3_chars") or 0) + seg_chars,
        "shared_refs": refs,
        "segment_sources": sources,
        "segment_chars": seg_chars,
    }
    if missing:
        out["segment_missing"] = missing
    return out


def scan_registered_tasks(
    registry: dict[str, dict[str, Any]] | None = None,
    tasks_root: Path | None = None,
    segments_map: dict[str, tuple[str, ...]] | None = None,
) -> list[dict[str, Any]]:
    """按 **Layer2 注册表** 遍历真 task 清单(批0 0.6)· 返 scan_task_specs 同形状 + enabled.

    ⚠️ 与 `scan_task_specs`(按目录遍历)的差别就是这批要治的那两个漏:
      · `industry_chain_research_wed`(**enabled** · 周三)没有自己的 Layer3 目录,
        stub 明写复用周日那份 ⇒ 按目录遍历时**整个任务不入账**(真实负载 155,783 字符)。
      · 反向:`sunday_briefing_prep` 在 Layer2 里但**已退役**(2026-07-12 就裁定要删,
        至今 28 天没删)· 无 Layer3 指向 ⇒ 如实计 0 并标 `layer3_source=None`,不硬凑。
    Layer2 不可达 → **回落按目录遍历 + enabled=None**(如实标缺位,不假装全 enabled)。
    """
    root = tasks_root if tasks_root is not None else TASKS_ROOT
    reg = registry if registry is not None else load_layer2_registry()
    segs_of = segments_map if segments_map is not None else load_segments_map()
    if not reg:
        return [
            append_segment_specs(
                {**s, "task_enabled": None}, segs_of.get(str(s["task_id"]), ()), root
            )
            for s in scan_task_specs(root)
        ]
    out: list[dict[str, Any]] = []
    for task_id, meta in sorted(reg.items()):
        src_dir = resolve_layer3_dir(str(meta.get("layer1_stub") or "")) or task_id
        skill = root / src_dir / "SKILL.md"
        if not skill.is_file():
            logger.warning(
                f"rule_budget_audit · {task_id} 无 Layer3 spec(stub 指向 {src_dir})· "
                f"计 0 字符入账(如实 · enabled={meta.get('enabled')})"
            )
            out.append(
                {
                    "task_id": task_id,
                    "layer3_chars": 0,
                    "shared_refs": [],
                    "layer3_source": None,
                    "task_enabled": bool(meta.get("enabled")),
                }
            )
            continue
        text = skill.read_text(encoding="utf-8")
        out.append(
            append_segment_specs(
                {
                    "task_id": task_id,
                    "layer3_chars": len(text),
                    "shared_refs": extract_shared_refs(text),
                    "layer3_source": src_dir,
                    "task_enabled": bool(meta.get("enabled")),
                },
                segs_of.get(task_id, ()),
                root,
            )
        )
    return out


def resolve_shared_chars(
    refs: list[str], shared_dir: Path, cache: dict[str, int | None]
) -> dict[str, int | None]:
    """_shared 引用 → {文件名: 字符数|None(缺文件)}(跨任务 cache 防重复 IO)"""
    result: dict[str, int | None] = {}
    for name in refs:
        if name not in cache:
            f = shared_dir / name
            cache[name] = len(f.read_text(encoding="utf-8")) if f.is_file() else None
        result[name] = cache[name]
    return result


def fetch_prev_totals(conn: psycopg.Connection[Any], before: date) -> dict[str, int]:
    """每任务上一次快照 total_chars(audit_date 严格早于本期 → 同日重跑幂等)"""
    sql = """
        SELECT DISTINCT ON (task_id) task_id, total_chars
        FROM rule_budget_snapshot
        WHERE audit_date < %(before)s
        ORDER BY task_id, audit_date DESC
    """
    with conn.execute(sql, {"before": before}) as cur:
        return {str(r["task_id"]): int(r["total_chars"]) for r in cur.fetchall()}


def fetch_prev_enabled_llm_read(conn: psycopg.Connection[Any], before: date) -> int | None:
    """上一期 enabled 侧 **LLM 真读**字符合计 · 无历史返 None.

    🔴 **它才是铁律 36 真正要管的数**。铁律 36 的依据是「指令遵守率随规则数指数衰减」——
    那说的是**进 LLM 上下文的规则文本**。而 `total_chars` 里混着 `payload_kind='bash_exec'`
    的东西:`postflight_check.py` **31,511 字符 × 2 个槽 = 63,022**,占 enabled 总量 **13.4%**,
    它是被 bash 执行的脚本,**一个字都不进 LLM 上下文**。
    ⇒ 拿 total 当预算 = 把一个脚本的体积算进「规则太多了」。
    ⚠️ **两个数都继续报**(total 留历史可比),换的是**判据**不是仪器 —— 与 PLAN §2.5 裁定二同一条理由。
    """
    sql = """
        WITH last AS (
            SELECT max(audit_date) AS d FROM rule_budget_snapshot WHERE audit_date < %(before)s
        )
        SELECT coalesce(sum(llm_read_chars), 0) AS s
        FROM rule_budget_snapshot
        WHERE audit_date = (SELECT d FROM last) AND task_enabled
    """
    with conn.execute(sql, {"before": before}) as cur:
        row = cur.fetchone()
    if row is None or row.get("s") is None:
        return None
    return int(row["s"]) or None


def fetch_prev_enabled_sum(conn: psycopg.Connection[Any], before: date) -> int | None:
    """上一期 **enabled 侧**字符合计(PLAN §2.5 裁定二 · 验收判据的真分母)· 无历史返 None.

    🔴 **必须按「上一期自己的 enabled 名单」算,不能拿本期名单去回溯** ——
    否则一个任务从 enabled 转 disabled 会在账上表现成「减负成功」,
    而它一个字都没删(阶段2 的 A/B 实测已经证明这条路走得通:total −271,627 而 enabled ±0)。
    """
    sql = """
        WITH last AS (
            SELECT max(audit_date) AS d FROM rule_budget_snapshot WHERE audit_date < %(before)s
        )
        SELECT coalesce(sum(total_chars), 0) AS s
        FROM rule_budget_snapshot
        WHERE audit_date = (SELECT d FROM last) AND task_enabled
    """
    with conn.execute(sql, {"before": before}) as cur:
        row = cur.fetchone()
    if row is None or row.get("s") is None:
        return None
    return int(row["s"]) or None


_SNAPSHOT_UPSERT_SQL = """
INSERT INTO rule_budget_snapshot
    (audit_date, task_id, total_chars, budget_chars, over_budget, delta_vs_prev, details,
     task_enabled, llm_read_chars, computed_at)
VALUES (%(audit_date)s, %(task_id)s, %(total_chars)s, %(budget_chars)s, %(over_budget)s,
        %(delta_vs_prev)s, %(details)s::jsonb,
        %(task_enabled)s, %(llm_read_chars)s, now())
ON CONFLICT (audit_date, task_id) DO UPDATE SET
    total_chars = EXCLUDED.total_chars,
    budget_chars = EXCLUDED.budget_chars,
    over_budget = EXCLUDED.over_budget,
    delta_vs_prev = EXCLUDED.delta_vs_prev,
    details = EXCLUDED.details,
    task_enabled = EXCLUDED.task_enabled,
    llm_read_chars = EXCLUDED.llm_read_chars,
    computed_at = now()
"""


# ============================================================================
# 编排层
# ============================================================================


def run_rule_budget_audit(audit_date: date | None = None) -> dict[str, Any]:
    """审计主流程:FS 扫描 → 字符账 → 写快照(幂等 upsert)· 批1 只出基线账不推卡"""
    ad = audit_date or today_cn()
    task_map = load_task_project_map()
    # 批0 0.6:遍历源改 Layer2 注册表(带 enabled + 解析 stub 真实指向)· 不可达则回落按目录
    specs = scan_registered_tasks()
    shared_cache: dict[str, int | None] = {}
    instructions_cache: dict[str, int | None] = {}
    rows: list[dict[str, Any]] = []
    for spec in specs:
        task_id = str(spec["task_id"])
        shared_chars = resolve_shared_chars(
            spec["shared_refs"], TASKS_ROOT / "_shared", shared_cache
        )
        project = task_map.get(task_id)
        if not project:
            instr_chars: int | None = None
            instr_state = "unmapped"
        else:
            if project not in instructions_cache:
                f = PROJECTS_ROOT / project / "INSTRUCTIONS.md"
                instructions_cache[project] = (
                    len(_normalize_text(f.read_text(encoding="utf-8"))) if f.is_file() else None
                )
            instr_chars = instructions_cache[project]
            instr_state = "counted" if instr_chars is not None else "missing_file"
        rows.append(
            build_snapshot_row(
                task_id=task_id,
                layer3_chars=int(spec["layer3_chars"]),
                shared_chars=shared_chars,
                instructions_chars=instr_chars,
                instructions_state=instr_state,
                prev_total=None,  # 占位 · 下面统一回填(先拿 DB 上期)
                task_enabled=spec.get("task_enabled"),
                layer3_source=spec.get("layer3_source"),
            )
        )
        if spec.get("segment_sources") or spec.get("segment_missing"):
            # 合一任务:layer3_chars 已含段 spec(`append_segment_specs`)· details 留来源,周会能拆开看
            rows[-1]["details"]["segment_sources"] = spec.get("segment_sources") or []
            rows[-1]["details"]["segment_chars"] = spec.get("segment_chars") or 0
            if spec.get("segment_missing"):
                rows[-1]["details"]["segment_missing"] = spec["segment_missing"]
    with db_session() as conn:
        prev = fetch_prev_totals(conn, ad)
        prev_enabled_sum = fetch_prev_enabled_sum(conn, ad)
        prev_llm_read = fetch_prev_enabled_llm_read(conn, ad)
        for row in rows:
            pt = prev.get(row["task_id"])
            row["delta_vs_prev"] = (row["total_chars"] - pt) if pt is not None else None
            conn.execute(
                _SNAPSHOT_UPSERT_SQL,
                {
                    "audit_date": ad,
                    "task_id": row["task_id"],
                    "total_chars": row["total_chars"],
                    "budget_chars": row["budget_chars"],
                    "over_budget": row["over_budget"],
                    "delta_vs_prev": row["delta_vs_prev"],
                    "details": json.dumps(row["details"], ensure_ascii=False),
                    "task_enabled": row["task_enabled"],
                    "llm_read_chars": row["llm_read_chars"],
                },
            )
    # 🔴 批0 0.6 的正主:**周会只该看这一档**。
    # 真核 @2026-08-08 快照:19 行超预算里只有 5 行是 enabled ⇒ 74% 是停用任务的死重。
    # 不是数字错,是信噪比错 —— 加 enabled 列的价值就在这一行。
    live = [r for r in rows if r["task_enabled"]]
    enabled_sum = sum(int(r["total_chars"]) for r in live)
    enabled_delta = (enabled_sum - prev_enabled_sum) if prev_enabled_sum is not None else None
    llm_read_sum = sum(int(r["llm_read_chars"]) for r in live)
    llm_read_delta = (llm_read_sum - prev_llm_read) if prev_llm_read is not None else None
    top3 = sorted(live or rows, key=lambda r: -int(r["total_chars"]))[:3]
    result = {
        "audit_date": ad.isoformat(),
        "tasks_n": len(rows),
        "enabled_n": len(live),
        "total_chars_sum": sum(int(r["total_chars"]) for r in rows),
        "enabled_chars_sum": enabled_sum,
        # 🔴 PLAN §2.5 裁定二(2026-08-17)· **验收判据换成 enabled 侧的趋势**。
        #   仪器一直在分开报 enabled 与 total(批0 0.6 加的),缺的是**趋势**:
        #   只有水平没有方向,「首次净下降」就无从验收 —— 而 total 侧的下降是可以在
        #   **完全不减负**的情况下达成的(A/B 实测:归档 52,582 字符死 spec ⇒ total −271,627,
        #   而 enabled 真实负载 537,659 → 537,659,**一个字没减**)。
        #   ⇒ 26 任务里 enabled 仅 11,**73% 的「预算」来自永远不加载的 spec**。
        #   ⚠️ 分母只算 enabled 且**按上一期同样口径重算**(不是拿上期的 total 减)——
        #   否则一个任务从 enabled 转 disabled 会被读成「减负成功」。
        "enabled_chars_delta": enabled_delta,
        "enabled_llm_read_sum": llm_read_sum,
        # 🔴 **规则文本负担的读数看这一个数**(2026-08-18 现查订正 · 2026-10-11 预算线取消后只作读数 · 见
        # `fetch_prev_enabled_llm_read` 的口径说明):铁律 36 管的是**进 LLM 上下文的规则文本**,
        # 而 `total` 里混着 `bash_exec`(postflight_check.py 31,511 × 2 槽 = enabled 的 13.4%)。
        # 三个数都报:total(历史可比)/ enabled(去掉不加载的 disabled)/ **llm_read(判据)**。
        "enabled_llm_read_delta": llm_read_delta,
        "top3": [{"task_id": r["task_id"], "total_chars": r["total_chars"]} for r in top3],
    }
    logger.info(
        f"rule_budget_audit · tasks={result['tasks_n']}(enabled {result['enabled_n']})"
        f" total_sum={result['total_chars_sum']}(enabled {result['enabled_chars_sum']}"
        f" Δ={result['enabled_chars_delta']}"
        f" · **LLM 真读 {result['enabled_llm_read_sum']} Δ={result['enabled_llm_read_delta']}**"
        f" ← 字数读数 · 预算线已取消 DEC-279 ⑨)"
        f" top3={result['top3']}(周会只看 enabled 那一档)"
    )
    return result


@scheduled_job(
    trigger="cron",
    operation="rule_budget_audit",
    trading_day_only=False,
    day_of_week="sun",
    hour=19,
    minute=10,
)
def job_rule_budget_audit() -> dict[str, Any]:
    """周日 19:10 规则预算审计(design_E §2.3 · 批1 基线模式 log-only 不推卡)"""
    return run_rule_budget_audit(today_cn())


__all__ = [
    "build_snapshot_row",
    "extract_shared_refs",
    "fetch_prev_totals",
    "job_rule_budget_audit",
    "load_task_project_map",
    "resolve_shared_chars",
    "shared_on_demand_refs",
    "run_rule_budget_audit",
    "scan_task_specs",
]
