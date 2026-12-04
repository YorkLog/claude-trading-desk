"""skills 转录遥测 · Cowork 会话 audit.jsonl 真实 Skill 调用 vs PG 自报对账(P1-1/P1-2).

⚠️ 2026-07-19 修复计划批2 钦定(用户拍板)· 行级证据:
docs/audits/2026-07-19-repair-evidence/verify_v6_skills_telemetry.md
重大变更需用户当场拍板 · 不允许凭感觉删除

治什么(DEC-161 F4 honor-system 盲区实证):
- P1-1 · skills_invoked 自报虚报(evening 本周 4/4 · morning 07-16 · 模板字面量被抄)
  与漏报(r4_final 07-16 自报 6 实调 10)——PG 自报层双向不可信 · 只有转录是真相。
- P1-2 · r4_final 决策门缺件(07-14 缺 58/04/81 · 07-16 缺 04/81)+ r4_consensus
  零落库(07-14 四重缺席)从未被机器看见。

治法(host 侧纯只读转录遥测 · 非阻断 · 红线 9 不静默):
- 数据源(Cowork · 回滚窗内)= %APPDATA%/Claude/local-agent-mode-sessions/<top>/<ws>/local_<id>/audit.jsonl
- 🔴 数据源(Claude Code · DEC-258 2026-10-02 起现役 · 批 0 后补 0.4 2026-10-03 接)= 注册表会话 meta(`task_runner_registry.scan_scheduled_sessions`
  · `cliSessionId`)→ `~/.claude/projects/<cwd slug>/<cliSessionId>.jsonl`(+ 同名子目录里的 sub-agent 转录);事件形状与 Cowork 同构
  (`type=assistant` · `message.content[].type=tool_use`),无 `result` 终结事件 ⇒ 按 mtime 宽限判终结;插件 SKILL.md 的 Read 走 `_RE_CODE_PLUGIN_SKILL_READ`。
  (Cowork 内部格式无契约 · 解析全程 fail-open · 0 会话自告警)。🔴 2026-09-23 起新会话目录改为
  `<ws>/<uuid 前 8 位>/audit.jsonl`(meta `cwd` 指向它)· 两种布局由 `transcript_path_for` 统一找,找不到的会话
  计「无审计日志」并上记分卡,不静默丢(`#771` c)。
- 会话-任务映射 = local_<id>.json 元数据 initialMessage 的 <scheduled-task name="..."> 标签
  + createdAt · 无标签 fallback scheduledTaskId(不猜文件名 · 与 P1-3 文件名契约解耦)。
- 规则(2026-10-29 起两条 · 同一张卡分两行 · 都自动转待办 · 系统维护会处置):
  ① **开发规则注入投资会话**(会话 Read 了 `.claude/rules` paths 命中的开发路径 ⇒ 规则文本整份进投资会话上下文 ·
     #797 ④ · DEC-266 补记的运行时一半);
  ② **虚报**(写口自报 `skills_invoked` 里有、转录里没有那次调用 ⇒ 自报不可信的形状 · P1-1 原病)。
  🔴 原「漏报」(转录有、自报无)**2026-10-29 撤**(AUDIT-2026-10-29 A11):`skills_invoked` 已没有任何 spec 要求填
  (`_shared/AGENT_IDENTITY.md` 只列为可选字段)⇒ 没写不算错;30 天 14 次告警里 10 次是它,同卡的真信号被淹掉。
  虚报一半保留(独立评审 2026-10-29 #8):自报是可选,但**写了就得是真的** —— 30 天 4 次,每次都是「声称调了而没调」。
  skill 是否被调用的全貌改由记分卡(下)念给周会。
  原「r4_consensus 迟写时序反向」检测同批撤:两个主体任务只存在于 Cowork(08-18 删除 · Cowork 10-06 移除 · 无回滚窗)。
  原规则②③(2026-08-18 退役)见下方常量段注释。
- 🔴 **不查什么**(全盘复盘 12-03 C-4 · M054 · 说法与实物对齐):**只查上面两类**(开发规则注入 · 技能自报虚报)。
  不查「凭印象的句子」(数据类陈述没带出处 / 拿训练数据当现查)、不查技能「该调没调」、不读会话正文判对错 ——
  那几样分别归写口五件套(`record_decision` 闸门 · 数据类陈述零训练数据)与周会;交接件曾把「查凭印象的句子」写成本模块的职责,是错的。
- 告警走飞书 alerts 通道(非阻断信息卡)· 每日 08:10 BJ 跑(APScheduler tz=Asia/Shanghai)·
  会话未终结(无 result 事件且 mtime 30min 内)fail-open 留次跑(seen-state 去重兜 191min 长尾)。
- 只读转录 + 只读 PG 自报 · 零 token · 落盘 = .state seen-state 去重文件 + 命中时 `pending_work` 机器待办(`file_machine_defect`)。

⚠️ `EXPECTED_SKILLS_BY_TASK`(在 `skills_manifest`)本模块**不再 import** —— 规则②已退役、无消费方。
   那份 dict 保留在 manifest 里是**历史事实**(供历史审计读数不失真 · 铁律 11),不是活基线。
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path, PureWindowsPath
from typing import Any

from src.core.logging import get_logger
from src.scheduler.registry import scheduled_job
from src.scheduler.skills_manifest import canon_skill

logger = get_logger("audit")

_BJ_TZ = timezone(timedelta(hours=8))
_TASK_TAG_RE = re.compile(r'<scheduled-task name="([^"]+)"')
_UNTERMINATED_GRACE_SEC = 30 * 60  # 无 result 事件且 mtime 30min 内 = 仍在写 → 留次跑
_LOOKBACK_HOURS = 72  # 默认窗口 · seen-state 去重保证每会话只审一次(漏跑日次跑补)
_SEEN_PRUNE_DAYS = 14



# #250:沙箱 skill 真源路径(铁律 34)· 兼容正反斜杠与 ws/space 任意层级
_RE_SANDBOX_SKILL_READ = re.compile(
    r"skills-plugin[/\\](?:[^/\\]+[/\\])*skills[/\\]([\w.-]+)[/\\]SKILL\.md", re.IGNORECASE
)
#: DEC-258(2026-10-02):Claude Code 会话里技能 = 已装插件 `china-invest-skills` 的 model-invoke,Read 路径形如
#: `~/.claude/plugins/.../china-invest-skills/.../skills/<slug>/SKILL.md`(铁律 34 · 与沙箱正则同义 · 两条都认)
_RE_CODE_PLUGIN_SKILL_READ = re.compile(
    r"(?:plugins|china-invest-skills)[/\\](?:[^/\\]+[/\\])*skills[/\\]([\w.-]+)[/\\]SKILL\.md",
    re.IGNORECASE,
)


@dataclass
class TranscriptFacts:
    """单会话解析结果(转录侧真相 · 主转录 + sub-agent 转录合并)."""

    skills: set[str] = field(default_factory=set)  # canon 后的真实 Skill tool_use 集合
    record_intraday: int = 0
    record_decision: int = 0
    terminated: bool = False  # 见到 type=result 终结事件
    #: 已计数的 tool_use id —— **sub-agent 的事件也会写进主转录 audit.jsonl**,
    #: 不去重则 record_* 计数翻倍(2026-08-12 实测:114 个事件两处都有,sub 独有仅 2 个)。
    #: `skills` 是 set 天然免疫;两个计数器必须靠这个去重。
    seen_tool_ids: set[str] = field(default_factory=set)
    #: 被注入进本会话的 paths-scoped 开发规则(`.claude/rules/*.md` 文件名 · 去重保序)
    #: —— 投资会话 Read 开发路径(src/ 等)即触发官方 paths 注入(`nested_memory` 附件)。#797 ④
    rule_injections: list[str] = field(default_factory=list)


#: `nested_memory` 附件里的规则文件路径(正反斜杠皆认)
_RE_RULE_FILE = re.compile(r"[/\\]\.claude[/\\]rules[/\\]([\w.-]+\.md)$", re.IGNORECASE)


def _session_base() -> Path:
    """会话根目录 · 复用 funnel_jobs 四级路径解析器(DEC-162 P1-1 已测 · reparse 失明治本)."""
    try:
        from src.scheduler.funnel_jobs import _resolve_cowork_layer2_base

        return _resolve_cowork_layer2_base()
    except Exception as e:  # noqa: BLE001 · fail-open 兜底(遥测路不抛)
        logger.warning(f"skills_transcript_audit · 路径解析器失败退 APPDATA · {type(e).__name__}")
        appdata = os.environ.get("APPDATA", "C:/Users/you/AppData/Roaming")
        return Path(appdata) / "Claude" / "local-agent-mode-sessions"


def discover_sessions(base: Path, start_bj: datetime, end_bj: datetime) -> list[dict[str, Any]]:
    """扫 <top>/<ws>/local_<id>.json 元数据 · 映射 (task, created_bj, 会话目录)· 全程 fail-open.

    映射不猜文件名:initialMessage <scheduled-task name> 标签优先 · fallback scheduledTaskId。
    """
    sessions: list[dict[str, Any]] = []
    for meta_path in sorted(base.glob("*/*/local_*.json")):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not isinstance(meta, dict) or meta.get("sessionType") != "scheduled":
            continue
        created_ms = meta.get("createdAt")
        if not isinstance(created_ms, (int, float)):
            continue
        created_bj = datetime.fromtimestamp(created_ms / 1000.0, tz=UTC).astimezone(_BJ_TZ)
        if not (start_bj <= created_bj < end_bj):
            continue
        m = _TASK_TAG_RE.search(meta.get("initialMessage") or "")
        task = m.group(1) if m else meta.get("scheduledTaskId")
        if not isinstance(task, str) or not task:
            continue
        audit_path, found = transcript_path_for(meta_path, meta)
        sessions.append(
            {
                "task": task,
                "session_id": meta_path.stem,  # local_<uuid>
                "created_bj": created_bj,
                "audit_path": audit_path,
                "transcript_found": found,
            }
        )
    return sessions


def _code_project_dir(cwd: str | None) -> Path:
    """Claude Code 的转录目录 = `~/.claude/projects/<cwd slug>`(`C:\\trading-desk` → `C--trading-desk` · 非字母数字一律 `-`)."""
    raw = str(cwd or "C:\\trading-desk")
    slug = re.sub(r"[^A-Za-z0-9]", "-", raw)
    return Path.home() / ".claude" / "projects" / slug


def discover_sessions_code(start_bj: datetime, end_bj: datetime) -> list[dict[str, Any]]:
    """DEC-258 · Claude Code 载体的定时会话(批 0 后补 0.4 · 2026-10-03)· 全程 fail-open.

    任务名单 = `schedule_expected.yaml` 里 runner=claude_code 的任务(含重试槽);会话 = 注册表目录的 `local_*.json`
    (`scan_scheduled_sessions` · 认 `scheduledTaskId`)· 转录 = `~/.claude/projects/<cwd slug>/<cliSessionId>.jsonl`。
    `session_id` 带 `code:` 前缀 ⇒ 与 Cowork 的 `local_<uuid>` 在 seen-state 里不撞。
    """
    try:
        from src.scheduler.task_runner_registry import (
            RUNNER_CLAUDE_CODE,
            load_expected,
            read_registry,
            scan_scheduled_sessions,
        )

        exp = load_expected()
    except Exception as e:  # noqa: BLE001 · 期望表 / 注册表读不到 ⇒ 只剩 Cowork 源(日志留痕 · 不拖垮)
        logger.warning(
            f"skills_transcript_audit · Code 会话源不可用 · {type(e).__name__}: {e!s:.120}"
        )
        return []
    regs = read_registry(RUNNER_CLAUDE_CODE) or {}
    tasks = sorted(t for t, et in exp.tasks.items() if et.runner == RUNNER_CLAUDE_CODE)
    out: list[dict[str, Any]] = []
    for task in tasks:
        try:
            sess = scan_scheduled_sessions(RUNNER_CLAUDE_CODE, task, start_bj, end_bj) or []
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"skills_transcript_audit · {task} Code 会话扫描失败 · {type(e).__name__}: {e!s:.100}"
            )
            continue
        _tr = regs.get(task)
        proj = _code_project_dir(_tr.cwd if _tr is not None else None)
        for s in sess:
            cli = s.get("cli_session_id")
            if not cli:
                continue  # 没起 CLI 会话(排队 / 失败)⇒ 没有转录可审,不是「无审计日志」
            p = proj / f"{cli}.jsonl"
            out.append(
                {
                    "task": task,
                    "session_id": f"code:{cli}",
                    "created_bj": s["created_at"],
                    "audit_path": p,
                    "transcript_found": p.is_file(),
                    "runner": RUNNER_CLAUDE_CODE,
                }
            )
    return out


def transcript_path_for(meta_path: Path, meta: dict[str, Any]) -> tuple[Path, bool]:
    """会话转录 `audit.jsonl` 在哪 · 返 (路径, 是否存在)· 只探文件,不猜文件名.

    🔴 `#771` c(2026-09-28 现查)· 会话目录有两种布局,旧写法只认第一种 ⇒ 新布局会话全被当「解析失败」静默丢掉:
    - 旧:`<ws>/local_<uuid>/audit.jsonl`(目录名 = meta 文件名去 `.json`)
    - 新(桌面版更新后 · 首例 2026-09-23 02:06 `mainline_review`):`<ws>/<uuid 前 8 位>/audit.jsonl` ——
      目录名**不再**等于 meta 文件名;meta 的 `cwd` 字段 = `<会话目录>/outputs`。
    ⇒ 取 `cwd` 父目录的**名字**拼回 meta 所在目录(不直接信 cwd 绝对路径:MSIX 下读到的根可能是另一套 ·
    `funnel_jobs._resolve_cowork_layer2_base`),拼不中再试 cwd 绝对路径。转录格式两种布局同构(同一解析器读得通)。
    现查近 40 天 286 场定时会话:旧 262 场 cwd 父名 = 旧目录名 · 新 24 场 = 8 位短名,按本函数 286/286 命中。
    """
    candidates: list[Path] = [meta_path.parent / meta_path.stem / "audit.jsonl"]
    cwd = meta.get("cwd")
    if isinstance(cwd, str) and cwd.strip():
        name = PureWindowsPath(cwd).parent.name  # Windows 路径串 · 正反斜杠都认
        if name:
            candidates.append(meta_path.parent / name / "audit.jsonl")
        candidates.append(Path(cwd).parent / "audit.jsonl")
    for c in candidates:
        if c.exists():
            return c, True
    # 都不在:报最可能的那个(有 cwd 按新布局)· 调用方据 False 计「无审计日志」,不许静默丢
    return (candidates[1] if len(candidates) > 1 else candidates[0]), False


def _iter_transcript_files(audit_path: Path) -> list[Path]:
    """主会话 audit.jsonl **+ 同目录 sub-agent 转录 `agent-*.jsonl`**。

    ⚠️ **2026-08-12 订正**(首版结论「漏报 50%」是错的 · 那是重复计数):
    实测 10 天窗 —— 同一 `tool_use id` 在主转录与 sub-agent 转录**各出现一次**,
    交集 114 个、**sub 独有仅 2 个**、主独有 1 个。所以 sub-agent 的事件**本来就会写进主转录**,
    读 `agent-*.jsonl` 的真实增益是那 2 个边角事件,不是翻倍。

    仍然聚合两者的理由:那 2 个是真的(主转录没有),且成本为零。
    🔴 **但计数必须按 `tool_use id` 去重** —— `skills` 是 set 天然免疫,
    `record_intraday`/`record_decision` 是计数器,不去重直接翻倍。
    """
    files = [audit_path] if audit_path.exists() else []
    parent = audit_path.parent
    if audit_path.name == "audit.jsonl":
        # Cowork 布局:每个会话独占一个目录(`local_<id>/audit.jsonl`)⇒ 同目录 rglob 只会扫到本会话的 sub-agent
        if parent.exists():
            files += sorted(parent.rglob("agent-*.jsonl"))
        return files
    # DEC-258 · Claude Code 布局:主转录 `<project>/<id>.jsonl` 的 sub-agent 转录在同名子目录 `<id>/subagents/` 下。
    # 🔴 2026-10-07(周会 S3 核出):原写法对 Code 布局也 `parent.rglob` —— parent = **全部会话共享的项目目录**
    #    (当日 549 个子代理转录)⇒ 每个 Code 会话被记上全目录 skill 并集,记分卡六个 skill 恰好 × 会话数、
    #    「点名任务 0 命中 = defect」对 Code 载体任务结构上恒不响。⇒ 只读本会话同名子目录。
    sub = parent / audit_path.stem
    if audit_path.suffix == ".jsonl" and sub.is_dir():
        files += sorted(p for p in sub.rglob("*.jsonl") if p not in files)
    return files


def parse_transcript(audit_path: Path) -> TranscriptFacts | None:
    """解析主转录 + sub-agent 转录 · 提取 Skill tool_use 集合 + record_* 调用数 + 终结标记.

    坏行逐条跳过(内部格式无契约)· 主文件不可读返 None(调用方计入解析失败)。
    """
    facts = TranscriptFacts()
    files = _iter_transcript_files(audit_path)
    if not files:
        return None
    ok = False
    for path in files:
        if _parse_one(path, facts):
            ok = True
    return facts if ok else None


def _parse_one(audit_path: Path, facts: TranscriptFacts) -> bool:
    """把单个转录文件的事实并进 facts · 返回是否读成功。"""
    try:
        with audit_path.open(encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(ev, dict):
                    continue
                ev_type = ev.get("type")
                if ev_type == "result":
                    facts.terminated = True
                    continue
                if ev_type == "attachment":
                    att = ev.get("attachment") or {}
                    if isinstance(att, dict) and att.get("type") == "nested_memory":
                        m_rule = _RE_RULE_FILE.search(str(att.get("path") or ""))
                        if m_rule and m_rule.group(1) not in facts.rule_injections:
                            facts.rule_injections.append(m_rule.group(1))
                    continue
                if ev_type != "assistant":
                    continue
                content = (ev.get("message") or {}).get("content")
                if not isinstance(content, list):
                    continue
                for block in content:
                    if not (isinstance(block, dict) and block.get("type") == "tool_use"):
                        continue
                    name = str(block.get("name") or "")
                    # 同一 tool_use 会在主转录与 sub-agent 转录各出现一次 ⇒ 计数前按 id 去重
                    tid = block.get("id")
                    if isinstance(tid, str) and tid:
                        if tid in facts.seen_tool_ids:
                            continue
                        facts.seen_tool_ids.add(tid)
                    if name == "Skill":
                        skill = (block.get("input") or {}).get("skill")
                        if isinstance(skill, str) and skill:
                            facts.skills.add(canon_skill(skill))
                    elif name == "Read":
                        # 🔴 #250(v6 组E 2026-08-27 提前到切换批):Read 沙箱 skills-plugin 的
                        # SKILL.md = 官方等价的 model-invoke 第②路径(铁律 34 · DEC-115 §7.6:
                        # 生产 multi-agent fan-out 走 sub-agent Read 沙箱真源是**正解非 anti-pattern**)。
                        # v6 套娃(研判场/备忘批 sub-agent)下 Read 是主路径 —— 只认 Skill tool_use
                        # 会把「真调了」判成「没调」,自报 skills_invoked 被成批误判虚报。
                        fp = str((block.get("input") or {}).get("file_path") or "")
                        m_skill = _RE_SANDBOX_SKILL_READ.search(
                            fp
                        ) or _RE_CODE_PLUGIN_SKILL_READ.search(fp)
                        if m_skill:
                            facts.skills.add(canon_skill(m_skill.group(1)))
                    elif "record_intraday_analysis" in name:
                        facts.record_intraday += 1
                    elif "record_decision" in name:
                        facts.record_decision += 1
    except OSError:
        return False
    return True


def fetch_pg_reported(
    start_bj: datetime, end_bj: datetime
) -> dict[tuple[str, date], set[str]] | None:
    """读 PG 自报 skills_invoked · 按 (task_id, 北京日) 聚合(canon 后)· 失败返 None(跳虚报核).

    intraday_analysis.created_at = timestamp 无 tz(北京墙钟)→ naive 参数;
    decisions.created_at = timestamptz → aware 参数。纯只读。
    """
    reported: dict[tuple[str, date], set[str]] = {}

    def _merge(task: object, day: date, val: object) -> None:
        if not isinstance(task, str) or not isinstance(val, list):
            return
        skills = {canon_skill(str(x)) for x in val if isinstance(x, str)}
        if skills:
            reported.setdefault((task, day), set()).update(skills)

    try:
        from src.db.pool import db_session

        with db_session() as conn:
            for r in conn.execute(
                "SELECT task_id, created_at, meta_layer->'skills_invoked' AS s "
                "FROM intraday_analysis "
                "WHERE created_at >= %(s)s AND created_at < %(e)s "
                "AND meta_layer->'skills_invoked' IS NOT NULL",
                {"s": start_bj.replace(tzinfo=None), "e": end_bj.replace(tzinfo=None)},
            ).fetchall():
                _merge(r["task_id"], r["created_at"].date(), r["s"])
            for r in conn.execute(
                "SELECT task_id, created_at, source_chain->'skills_invoked' AS s "
                "FROM decisions "
                "WHERE created_at >= %(s)s AND created_at < %(e)s "
                "AND source_chain->'skills_invoked' IS NOT NULL",
                {"s": start_bj, "e": end_bj},
            ).fetchall():
                _merge(r["task_id"], r["created_at"].astimezone(_BJ_TZ).date(), r["s"])
    except Exception as e:  # noqa: BLE001 · PG 不可达时规则注入仍要跑(fail-open)
        logger.warning(f"skills_transcript_audit · PG 自报读取失败 · {type(e).__name__}: {e}")
        return None
    return reported


def _is_trading(d: date) -> bool:
    """交易日判定 · 日历失败 fail-open 按交易日处理(宁多告警不静默 · 红线 9)."""
    try:
        from src.calendar import is_trading_day

        return is_trading_day(d)
    except Exception:  # noqa: BLE001
        return True


def merge_segment_reports(
    reported: dict[tuple[str, date], set[str]] | None,
    groups: dict[tuple[str, date], TranscriptFacts],
    seg_of: dict[str, tuple[str, ...]] | None = None,
) -> dict[tuple[str, date], set[str]] | None:
    """DEC-260 合一会话的虚报核接线(2026-10-03 复审补 · DEC-260 §3 表「对合一会话的 Skill 计数」那一行).

    病:转录按**任务**记(`night_chain_trunk` / `_retry`),PG 自报 `skills_invoked` 按**段名**记(`mainline_review` /
    `daily_council`)⇒ 两把钥匙永远对不上:trunk 组找不到自报(跳过),两段的自报找不到转录(也跳过)——
    合一夜的规则① **结构上失明**,而日志上与「没有发现」一模一样(铁律 43)。
    治:把段的自报并到 trunk 键上(并集 · 同日 ∪ 次日,庭段写库常在 01:xx 落次日),重试槽按父任务的段算;
    `seg_of` 不传则从 `schedule_expected.yaml` 读(`segments` / `retry_of`);读不到 ⇒ 原样返回(少一类核,不误报)。
    纯函数(seg_of 传入时零 IO)。
    """
    if reported is None:
        return None
    if seg_of is None:
        try:
            from src.scheduler.task_runner_registry import load_expected

            exp = load_expected()
            seg_of = {}
            # 🔴 2026-10-03 升级质量复核:影子期(`shadow: true`)不并 —— 段的自报属于照跑的一比一任务
            #    (yaml `shadow` 定义:不认领任何段的产物),干跑会话写口走纸面调用不落自报;并进来 = 拿真庭的自报
            #    去比干跑会话的转录,每晚一对假虚报 / 漏报。切换(yaml 去 shadow)后自动生效。
            for name, et in exp.tasks.items():
                if et.segments and not et.shadow:
                    seg_of[name] = tuple(et.segments)
            for name, et in exp.tasks.items():
                if et.retry_of and et.retry_of in seg_of and not et.shadow:
                    seg_of[name] = seg_of[et.retry_of]
        except Exception as e:  # noqa: BLE001 · 期望表读不到 ⇒ 不合并(少一类核 · 日志留痕)
            logger.warning(
                f"skills_transcript_audit · 合一任务段表读取失败 · 规则① 对 trunk 会话不合并 · {type(e).__name__}: {e!s:.100}"
            )
            return reported
    if not seg_of:
        return reported
    out = dict(reported)
    for task, day in groups:
        segs = seg_of.get(task)
        if not segs:
            continue
        merged: set[str] = set()
        for seg in segs:
            for d in (day, day + timedelta(days=1)):
                merged |= set(reported.get((seg, d), set()))
        if merged:
            out[(task, day)] = set(out.get((task, day), set())) | merged
    return out


def fold_retry_groups(
    groups: dict[tuple[str, date], TranscriptFacts],
    retry_parent: dict[str, str] | None = None,
) -> dict[tuple[str, date], TranscriptFacts]:
    """重试槽的转录并进父任务同日那一组(主干 + 重试槽 = 一个家族 · 转录取并集).

    2026-10-12 起为治「一行退的重试槽被比成虚报」而建;规则① 撤销(2026-10-29)后仍有用:规则注入按家族一组报,
    同一夜主干 + 重试槽不报成两条;主干死后由重试槽接管时,它的转录照样进家族并集。
    `retry_parent` 不传则从 `schedule_expected.yaml` 读 `retry_of`;读不到 ⇒ 原样返回(纯函数 · 传入时零 IO)。
    """
    if retry_parent is None:
        try:
            from src.scheduler.task_runner_registry import load_expected

            exp = load_expected()
            retry_parent = {
                name: et.retry_of for name, et in exp.tasks.items() if et.retry_of and not et.shadow
            }
        except Exception as e:  # noqa: BLE001 · 期望表读不到 ⇒ 不折(维持旧行为 · 日志留痕)
            logger.warning(
                f"skills_transcript_audit · 重试槽父任务表读取失败 · 不折叠 · {type(e).__name__}: {e!s:.100}"
            )
            return groups
    if not retry_parent:
        return groups
    out: dict[tuple[str, date], TranscriptFacts] = {}
    for (task, day), facts in groups.items():
        key = (retry_parent.get(task, task), day)
        g = out.setdefault(key, TranscriptFacts())
        g.skills |= facts.skills
        g.record_intraday += facts.record_intraday
        g.record_decision += facts.record_decision
        g.terminated = g.terminated or facts.terminated
        for r in facts.rule_injections:
            if r not in g.rule_injections:
                g.rule_injections.append(r)
    return out


#: 定时任务形态、做的却是**开发**的会话(读开发规则是本职 · 不是注入)—— 按任务名排除
#: `system_maintenance` = 周日系统维护会(DEC-315 · 开发会话 · 消费 `machine:` 待办 · 2026-10-29)
DEV_SESSION_TASKS: frozenset[str] = frozenset({"system_maintenance"})


def audit_groups(
    groups: dict[tuple[str, date], TranscriptFacts],
    reported: dict[tuple[str, date], set[str]] | None = None,
) -> list[dict[str, Any]]:
    """对 (task, 北京日) 聚合后的转录事实应用两条规则(规则注入 · 虚报)· 返 findings(纯函数 · 不发卡).

    `reported` = PG 自报(`fetch_pg_reported` + `merge_segment_reports`)· None = PG 读失败 ⇒ 跳虚报核(规则注入照跑)。
    🔴 只报**虚报**(自报有 · 转录无);转录有而自报无(漏报)不报 —— 自报不是必填项(AUDIT-2026-10-29 A11)。
    """
    findings: list[dict[str, Any]] = []
    for (task, day), facts in sorted(groups.items()):
        rep = reported.get((task, day)) if reported is not None else None
        misreport = sorted(rep - facts.skills) if rep else []
        if misreport:
            findings.append(
                {
                    "rule": "misreport",
                    "task": task,
                    "date": day.isoformat(),
                    "skills": misreport,
                    "detail": (
                        f"虚报 {misreport}(写口自报调了 · 转录里没有那次调用 · 自报 {sorted(rep or ())} ·"
                        f" 转录 {sorted(facts.skills)})"
                    ),
                }
            )
        # 定时任务会话除开发会话名单外一律是投资会话(#797 ④ · DEC-266 补记的运行时一半)
        if facts.rule_injections and task not in DEV_SESSION_TASKS:
            findings.append(
                {
                    "rule": "rule_injection",
                    "task": task,
                    "date": day.isoformat(),
                    "rules": list(facts.rule_injections),
                    "detail": (
                        f"开发规则被注入投资会话 {facts.rule_injections}(会话 Read 了 `.claude/rules` paths 命中的开发路径 ·"
                        " 规则文本进上下文稀释注意力 · 核该会话读了哪个 src/ · docs/ 文件、spec 是否该给它现成读口)"
                    ),
                }
            )
    return findings


# ---------- seen-state 去重(OS 文件 · 非 PG · 未终结会话不入 seen = 留次跑) ----------


def _default_state_path() -> Path:
    override = os.environ.get("CHINA_INVEST_STATE_DIR")
    root = Path(override) if override else Path(__file__).resolve().parent.parent.parent / ".state"
    return root / "skills_transcript_audit_seen.json"


def _load_seen(path: Path) -> dict[str, str]:
    try:
        if path.exists():
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                return {str(k): str(v) for k, v in loaded.items()}
    except (OSError, json.JSONDecodeError, ValueError):
        pass  # fail-open · 最坏重复告警一次(宁多不静默)
    return {}


def _save_seen(path: Path, seen: dict[str, str], now_bj: datetime) -> None:
    cutoff = (now_bj - timedelta(days=_SEEN_PRUNE_DAYS)).date().isoformat()
    pruned = {k: v for k, v in seen.items() if v >= cutoff}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(pruned, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        logger.warning(f"skills_transcript_audit · seen-state 写失败(fail-open)· {e}")


# ---------- 飞书告警(仿 src/feishu/alerts.py alert_* 范式 · 非阻断信息卡) ----------

_REPEAT_WINDOW_DAYS = 4
_REPEAT_HISTORY_PATH = Path("var/state/skills_audit_task_history.json")


def _merge_repeat_history(
    history: dict[str, list[str]], findings: list[dict[str, Any]], *, keep_days: int = 14
) -> tuple[dict[str, list[str]], set[str]]:
    """纯函数:merge 本次 findings 进 task→dates 台账,返回 (新台账, 连续复发 task 集合)."""
    merged: dict[str, list[str]] = {k: list(v) for k, v in history.items()}
    for f in findings:
        task, day = str(f.get("task", "?")), str(f.get("date", ""))
        if day and day not in merged.setdefault(task, []):
            merged[task].append(day)
    all_days = sorted({d for ds in merged.values() for d in ds})
    if all_days:
        keep_cut = all_days[-1]
        merged = {
            t: sorted(
                d
                for d in ds
                if (date.fromisoformat(keep_cut) - date.fromisoformat(d)).days < keep_days
            )
            for t, ds in merged.items()
        }
        merged = {t: ds for t, ds in merged.items() if ds}
    repeat: set[str] = set()
    for f in findings:
        task = str(f.get("task", "?"))
        ds = merged.get(task, [])
        recent = [
            d
            for d in ds
            if all_days
            and (date.fromisoformat(all_days[-1]) - date.fromisoformat(d)).days
            < _REPEAT_WINDOW_DAYS
        ]
        if len(set(recent)) >= 2:
            repeat.add(task)
    return merged, repeat


def _load_repeat_history(path: Path) -> dict[str, list[str]]:
    try:
        if path.exists():
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return {str(k): [str(x) for x in v] for k, v in raw.items() if isinstance(v, list)}
    except (OSError, json.JSONDecodeError, ValueError):
        pass  # fail-open · 最坏丢一次连续记忆(降级为 normal 卡,不静默)
    return {}


#: 规则注入卡的告警键(前缀仍是 `skills_transcript_audit` ⇒ 投递档与日报分组不变 · 卡与去重键自成一家)
_INJECTION_ALERT_KEY = "skills_transcript_audit_rule_injection"
_JOB = "skills_transcript_audit"


def _send_rule_injection_card(findings: list[dict[str, Any]]) -> bool:
    """「开发规则注入投资会话」+「虚报」同一张卡分两段 · 全量列出(v7.1 #3/#4 禁限卡数/禁过滤)· 发送失败吞掉只记日志.

    卡键沿用 `skills_transcript_audit_rule_injection`(投递档不变 · 虚报 2026-10-29 并入 · 独立评审 #8)。
    """
    try:
        from src.feishu.alerts import _safe_send, _should_send
        from src.feishu.cards import CardPayload

        if not _should_send(_INJECTION_ALERT_KEY):
            return False
        history, repeat_tasks = _merge_repeat_history(
            _load_repeat_history(_REPEAT_HISTORY_PATH), findings
        )
        try:
            _REPEAT_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
            _REPEAT_HISTORY_PATH.write_text(
                json.dumps(history, ensure_ascii=False), encoding="utf-8"
            )
        except OSError as e:
            logger.warning(f"skills_transcript_audit · 复发台账写失败(fail-open)· {e}")
        inj = [f for f in findings if f.get("rule") == "rule_injection"]
        mis = [f for f in findings if f.get("rule") == "misreport"]
        info: list[str] = []
        if inj:
            info += [
                "【规则注入】定时任务(投资会话)Read 了 `.claude/rules` paths 命中的开发路径 ⇒ 开发规则整份进上下文"
                "(DEC-266 隔离的运行时漏口):",
                *(f"{f['date']} {f['task']} · {f['detail']}" for f in inj),
            ]
        if mis:
            info += [
                "【虚报】写口自报 `skills_invoked` 里有、转录里没有那次调用(自报可不写,写了必须是真的 · 漏报不报):",
                *(f"{f['date']} {f['task']} · {f['detail']}" for f in mis),
            ]
        repeat_note = f" · 🔴 连续复发:{'/'.join(sorted(repeat_tasks))}" if repeat_tasks else ""
        payload = CardPayload(
            template="D",  # 运维审计=系统类(DEC-200 §5.6 · 终审轮补)
            urgency="urgent" if repeat_tasks else "normal",  # DEC-201:连续复发即时触达
            title=f"🧾 转录对账 · 规则注入 {len(inj)} · 虚报 {len(mis)}{repeat_note}",
            info_lines=info,
            guidance=[
                "每项已自动转 `pending_work`(machine:skills_transcript_audit · defect)· 周日系统维护会处置",
                "规则注入处置 = 核该会话读了哪个 src/ · docs/ 文件 → 给 spec 一个现成读口(MCP / 证据包),或收窄 rules 的 paths",
                "虚报处置 = 核该任务的写口自报从哪抄来(模板字面量 / 凭记忆)→ 改 spec 让它只填真调过的,或不填",
            ],
            project_action_block=(
                "🧾 **转录遥测**(只读)\n\n"
                "```bash\n"
                "grep skills_transcript_audit logs/audit-$(date +%Y%m%d).log | tail -5\n"
                "```"
            ),
            freshness_grade="realtime",
        )
        _safe_send(payload, _INJECTION_ALERT_KEY)
        return True
    except Exception as e:  # noqa: BLE001 · 告警失败绝不拖垮遥测 job
        logger.warning(f"skills_transcript_audit · 告警发送失败 · {type(e).__name__}: {e}")
        return False


def _file_injection_pending(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """规则注入 / 虚报 ⇒ 自动转待办(注入:一个 task × 一份规则文件一条 · 虚报:一个 task 一条 · 去重)· fail-open.

    AUDIT-2026-10-29 §4.1 出口;虚报 2026-10-29 恢复(独立评审 #8)。
    """
    out: list[dict[str, Any]] = []
    try:
        from src.db.pending_work import file_machine_defect
        from src.db.pool import db_session

        with db_session() as conn:
            for f in findings:
                if f.get("rule") == "misreport":
                    got = file_machine_defect(
                        conn,
                        job=_JOB,
                        key=f"misreport:{f['task']}",
                        title=(
                            f"`{f['task']}` 写口自报调了 {f.get('skills')} 而转录里没有 —— 核自报从哪抄来"
                            "(只填真调过的,或不填)"
                        ),
                        evidence=f"最近一次 {f['date']} · {f['detail']}",
                        first_seen=date.fromisoformat(f["date"]),
                    )
                    out.append({**got, "task": f["task"], "rule": "misreport"})
                    continue
                for rule_file in f.get("rules") or []:
                    got = file_machine_defect(
                        conn,
                        job=_JOB,
                        key=f"rule_injection:{f['task']}:{rule_file}",
                        title=(
                            f"开发规则 `{rule_file}` 被注入投资会话 `{f['task']}`"
                            " —— 该会话 Read 了开发路径,给它现成读口或收窄 paths"
                        ),
                        evidence=f"最近一次 {f['date']} · {f['detail']}",
                        first_seen=date.fromisoformat(f["date"]),
                    )
                    out.append({**got, "task": f["task"], "rule_file": rule_file})
    except Exception as e:  # noqa: BLE001 · 转待办失败不拖垮遥测(卡照发 · 日志留痕)
        logger.warning(f"skills_transcript_audit · 转待办失败 · {type(e).__name__}: {e!s:.120}")
    return out


def _send_blind_card(window_desc: str, detail: str) -> bool:
    """0 会话/全解析失败自告警(schema 变化即失明 · fail-open 显性化)."""
    try:
        from src.feishu.alerts import _safe_send, _should_send
        from src.feishu.cards import CardPayload

        alert_key = "skills_transcript_audit_blind"
        if not _should_send(alert_key):
            return False
        payload = CardPayload(
            template="D",
            urgency="normal",
            title="⚠️ skills 转录遥测失明 · 窗口内 0 会话可解析",
            info_lines=[
                f"窗口 {window_desc} 未解析到任何 scheduled 会话转录 · {detail}",
                "可能:audit.jsonl/元数据 schema 变化(Cowork 内部格式无契约)或会话根目录漂移",
                "影响:P1-1 虚报 / P1-2 决策门缺件 恢复不可见(honor-system 盲区回归)",
            ],
            guidance=["查 logs/audit-*.log grep skills_transcript_audit 看解析统计定位失明层"],
            project_action_block=(
                "🔍 **诊断**(转录遥测失明)\n\n"
                "```bash\n"
                "grep skills_transcript_audit logs/audit-$(date +%Y%m%d).log | tail -5\n"
                "```"
            ),
            freshness_grade="realtime",
        )
        _safe_send(payload, alert_key)
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning(f"skills_transcript_audit · 失明告警发送失败 · {type(e).__name__}: {e}")
        return False


def run_skills_transcript_audit(
    *,
    base: Path | None = None,
    window: tuple[datetime, datetime] | None = None,
    state_path: Path | None | str = "default",
    send_alerts: bool = True,
) -> dict[str, Any]:
    """主流程 · 扫窗口内会话 → 解析转录 → 规则注入 + 虚报(读 PG 自报)→ 同卡分行 + 转待办 + 日志.

    state_path='default' 用 .state 去重文件;None 关闭去重(历史回放用)。
    window=None 默认 (now-72h, now) · seen-state 保证每会话只审一次。
    """
    now_bj = datetime.now(_BJ_TZ)
    start_bj, end_bj = window if window else (now_bj - timedelta(hours=_LOOKBACK_HOURS), now_bj)
    root = base if base is not None else _session_base()
    seen_file = _default_state_path() if state_path == "default" else state_path
    seen = _load_seen(Path(seen_file)) if seen_file else {}

    sessions = discover_sessions(root, start_bj, end_bj) if root.exists() else []
    sessions += discover_sessions_code(
        start_bj, end_bj
    )  # DEC-258 · 两套载体同审(回滚窗内 Cowork 仍可能有会话)
    groups: dict[tuple[str, date], TranscriptFacts] = {}
    audited: list[dict[str, Any]] = []
    skipped_unterminated = 0
    skipped_seen = 0
    parse_failed = 0
    #: `#771` c:转录文件在哪个已知位置都找不到的会话 —— 与「文件在但读不成」分开数、点名,不许静默丢
    no_transcript: list[str] = []
    now_epoch = time.time()

    for s in sessions:
        if s["session_id"] in seen:
            skipped_seen += 1
            continue
        facts = parse_transcript(s["audit_path"])
        if facts is None:
            if s.get("transcript_found") is False:
                no_transcript.append(f"{s['created_bj']:%m-%d %H:%M} {s['task']} {s['session_id']}")
            else:
                parse_failed += 1
            continue
        if not facts.terminated:
            try:
                fresh = (now_epoch - s["audit_path"].stat().st_mtime) < _UNTERMINATED_GRACE_SEC
            except OSError:
                fresh = False
            if fresh:  # 仍在写 → fail-open 留次跑(不入 seen)
                skipped_unterminated += 1
                continue
        day = s["created_bj"].date()
        g = groups.setdefault((s["task"], day), TranscriptFacts())
        g.skills |= facts.skills
        g.record_intraday += facts.record_intraday
        g.record_decision += facts.record_decision
        for r in facts.rule_injections:
            if r not in g.rule_injections:
                g.rule_injections.append(r)
        audited.append(s)

    # 重试槽并进父任务家族(一行退的槽不再被比成「虚报」· 同一夜主干 + 重试槽按一组报 · 2026-10-12)
    groups = fold_retry_groups(groups)
    reported = fetch_pg_reported(start_bj, end_bj) if groups else {}
    # DEC-260 · 合一会话:段的自报并到 trunk 键(否则虚报核对合一夜结构上失明 · 2026-10-03 复审)
    reported = merge_segment_reports(reported, groups)
    findings = audit_groups(groups, reported)

    # 0 会话失明自告警(窗口覆盖交易日才判 · 周末空窗/全未终结不误报)
    window_days = {
        (start_bj + timedelta(days=i)).date() for i in range((end_bj - start_bj).days + 1)
    }
    blind = (
        not audited
        and not skipped_seen
        and not skipped_unterminated
        and any(_is_trading(d) for d in window_days)
    )

    for f in findings:
        logger.warning(
            f"skills_transcript_audit · {f['rule']} · {f['date']} {f['task']} · {f['detail']}"
        )
    logger.info(
        f"skills_transcript_audit · sessions={len(sessions)} audited={len(audited)} "
        f"seen_skip={skipped_seen} unterminated={skipped_unterminated} "
        f"parse_failed={parse_failed} no_transcript={len(no_transcript)} "
        f"findings={len(findings)} blind={blind}"
    )
    if no_transcript:
        logger.warning(
            f"skills_transcript_audit · 无审计日志 {len(no_transcript)} 会话(已知两种目录布局都找不到 audit.jsonl ⇒ "
            f"这些会话的规则注入与 skill 记分本轮看不见 · 先核会话目录是否又换了布局):{no_transcript[:10]}"
        )

    pending: list[dict[str, Any]] = []
    if send_alerts:
        if findings:
            _send_rule_injection_card(findings)
            pending = _file_injection_pending(findings)
        if blind:
            _send_blind_card(
                f"{start_bj:%m-%d %H:%M}~{end_bj:%m-%d %H:%M}",
                f"glob 命中 {len(sessions)} · 解析失败 {parse_failed}",
            )

    if seen_file and audited:
        for s in audited:
            seen[s["session_id"]] = s["created_bj"].date().isoformat()
        _save_seen(Path(seen_file), seen, now_bj)

    return {
        "sessions_discovered": len(sessions),
        "sessions_audited": len(audited),
        "sessions_seen_skip": skipped_seen,
        "sessions_unterminated": skipped_unterminated,
        "sessions_parse_failed": parse_failed,
        "sessions_no_transcript": len(no_transcript),
        "no_transcript": no_transcript[:20],
        "findings": findings,
        "blind": blind,
        "pending_filed": pending,
    }


#: 周会 §3「skill 调用记分卡」的读方文件(DEC-218 第 6 批 · 2026-09-05)。
#: 为什么挂在本 job 而不是新开一个:同一批会话、同一套解析、同一口径(`audit_skill_catalog` A 面);
#: 沙箱里的周会读不到 %APPDATA%,所以要有一个宿主侧的机械写方 —— 铁律 43.2:读方不能靠「人记得去跑脚本」。
_SCORECARD_PATH = Path("var/outputs/skill_scorecard-latest.md")
_SCORECARD_DAYS = 30


def build_skill_scorecard(
    *, base: Path | None = None, days: int = _SCORECARD_DAYS, now: datetime | None = None
) -> str:
    """近 N 天定时会话 · 每任务「有 skill 会话 / 总会话」+ 每 skill 命中会话数 · 纯只读、不走 seen-state.

    口径与 `scripts/audit_skill_catalog.py` A 面一致:`Skill` tool_use 与 Read 沙箱 `SKILL.md` 各计一次,
    按 `tool_use id` 去重(`parse_transcript` 已做)。ad-hoc 对话在会话库里零转录,标盲区不猜。
    """
    from collections import Counter

    now_bj = now or datetime.now(_BJ_TZ)
    root = base if base is not None else _session_base()
    sessions = (
        discover_sessions(root, now_bj - timedelta(days=days), now_bj) if root.exists() else []
    )
    sessions += discover_sessions_code(
        now_bj - timedelta(days=days), now_bj
    )  # DEC-258 · Code 会话同源
    per_task: dict[str, dict[str, Any]] = {}
    total_hits: Counter[str] = Counter()
    #: `#771` c:读不到转录的会话按任务计数、上表 —— 原来 `continue` 静默丢,09-23 起新目录布局的 24 场
    #: (含 09-27 深研与周会)就这样从记分卡里消失,分母少了而表上看不出来
    no_log: Counter[str] = Counter()
    for s in sessions:
        facts = parse_transcript(s["audit_path"])
        if facts is None:
            no_log[s["task"]] += 1
            continue
        row = per_task.setdefault(s["task"], {"sessions": 0, "with_skill": 0, "hits": Counter()})
        row["sessions"] += 1
        if facts.skills:
            row["with_skill"] += 1
            row["hits"].update(facts.skills)
            total_hits.update(facts.skills)
    for task in no_log:  # 只有无日志会话的任务也得有一行,不许整行消失
        per_task.setdefault(task, {"sessions": 0, "with_skill": 0, "hits": Counter()})
    n_no_log = sum(no_log.values())
    lines = [
        f"# skill 调用记分卡 · 近 {days} 天定时会话 {len(sessions)} 场(Cowork {sum(1 for s in sessions if s.get('runner') != 'claude_code')} · "
        f"Claude Code {sum(1 for s in sessions if s.get('runner') == 'claude_code')} · 无审计日志 {n_no_log} 会话 · 不进下表分母)"
        f" · 生成 {now_bj:%Y-%m-%d %H:%M} 北京 · ad-hoc 对话零转录 = 盲区(如实标 · 不猜)",
        "",
        "| task | 会话 | 有 skill | 命中(会话数 · top5) | 无审计日志 |",
        "|---|---:|---:|---|---:|",
    ]
    for task, row in sorted(per_task.items(), key=lambda kv: (-kv[1]["sessions"], kv[0])):
        hits = ", ".join(f"{k}×{v}" for k, v in row["hits"].most_common(5)) or "—"
        lines.append(
            f"| {task} | {row['sessions']} | {row['with_skill']} | {hits} | {no_log.get(task, 0)} |"
        )
    lines += [
        "",
        "按 skill 计(会话数):"
        + (", ".join(f"{k}×{v}" for k, v in total_hits.most_common(30)) or "—"),
    ]
    if n_no_log:
        lines += [
            "",
            f"⚠️ 无审计日志 {n_no_log} 会话("
            + ", ".join(f"{k}×{v}" for k, v in no_log.most_common())
            + ")—— 已知两种会话目录布局(`local_<uuid>/` 与 meta `cwd` 指向的短名目录)都找不到 audit.jsonl;"
            "这些会话的 skill 使用**不可见**,不是「没调」。",
        ]
    return "\n".join(lines) + "\n"


def write_skill_scorecard(path: Path | None = None, **kw: Any) -> Path:
    """写记分卡文件(整文件覆盖 · 只有一份「latest」,周会 Read 它)."""
    out = path if path is not None else _SCORECARD_PATH
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build_skill_scorecard(**kw), encoding="utf-8")
    return out


@scheduled_job(
    trigger="cron",
    operation="skills_transcript_audit",
    # 🔴 `#771` c(2026-09-28)· 原 `mon-sat`「周日无会话跳」前提不成立:`industry_chain_research`(周日 11:00 北京)与
    #    `weekly_review`(周日 20:30 北京)都是周日会话,而周会读的记分卡停在周六 08:10 那版。每天跑:72h 窗 + seen-state
    #    去重保证每场只审一次,多跑一天不重复告警。
    trading_day_only=False,
    hour=8,
    minute=10,
    day_of_week="*",
)
def job_skills_transcript_audit() -> dict[str, Any]:
    """每日 08:10 北京(APScheduler tz=Asia/Shanghai · 盘前链 ~07:55 收尾后)· 纯只读遥测."""
    result = run_skills_transcript_audit()
    # 记分卡 fail-open:它是读方文件,不许拖垮告警主流程
    try:
        scorecard = str(write_skill_scorecard())
    except Exception as e:  # noqa: BLE001
        logger.warning(f"skills_transcript_audit · 记分卡写入失败 · {type(e).__name__}: {e}")
        scorecard = ""
    # registry C7 软失败检测吃 dict:findings 是业务信号非 error · 转 str 数避免误判
    return {**result, "findings": len(result["findings"]), "scorecard": scorecard}


__all__ = [
    "TranscriptFacts",
    "audit_groups",
    "build_skill_scorecard",
    "discover_sessions",
    "discover_sessions_code",
    "job_skills_transcript_audit",
    "parse_transcript",
    "run_skills_transcript_audit",
    "transcript_path_for",
    "write_skill_scorecard",
]
