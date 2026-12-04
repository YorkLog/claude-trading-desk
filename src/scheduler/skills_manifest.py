"""DEC-161 F4 · skill 加载可验证化 · 应调集合映射 + 自报 vs 应调软核对(2026-07-11).

设计权威:docs/proposals/DEC-161-PLAN-execution-conversion-overhaul-2026-07-11.md §13.1 F4

治什么(§13.1 真缺口):
- 真缺口②·PG 声明层双向失真(实调 cluster 声明 0 / stub 步骤标题被照抄进 citations 虚报)。
- 真缺口③·skill 加载零机器闸(postflight 10 项无一核 skill 加载)。

治法(轻量机器闸 · 软可见性 · 非硬 fail · 红线9 不静默):
- record_intraday_analysis / record_decision 新增 skills_invoked 专用字段(LLM 自报本轮真实加载)·
  持久化进 meta_layer / source_chain JSONB(无 PG 新列 · 无 migration)。
- 本模块提供 code 侧 per-task「应调集合」映射(EXPECTED_SKILLS_BY_TASK)+ 归一 diff(diff_skills)·
  host 侧 postflight 遥测读回 PG 自报名单 vs 应调集合软核对(host_skills_telemetry)·
  差异只记 telemetry(不阻断产出)· 供用户/Claude 复盘。

⚠️ F4↔F5 契约(与 spec agent 约定):
- 任务「应调集合」的**权威声明**在各任务 spec 顶部(F5 · spec agent 写)。
- 本 dict = code 侧**基线**(供对账 · 聚焦 F3 接线的无条件决策门 skill)· 非唯一真相。
- cluster 集合(comprehensive fan-out 簇)属 F5 spec-top 权威 + 结构化/条件触发 · 本基线**不硬编码**
  (避免与 in-flux spec 对不齐 · 且 §13.1 真缺口是"决策门 skill 从未接线" · 基线聚焦于此最有价值)。

重大变更需用户当场拍板 · 不允许凭感觉删除。
"""

from __future__ import annotations

import re

from src.core.logging import get_logger

logger = get_logger("audit")

EXPECTED_SKILLS_BY_TASK: dict[str, frozenset[str]] = {
    "evening_recommendation": frozenset({"skill-58"}),
}

_SKILL_NUM_RE = re.compile(r"skill-(\d+)")


def canon_skill(name: str) -> str:
    """skill 名归一到规范键(跨调用形态对齐 · 供 diff).

    - 剥 plugin 前缀(取最后一段 'anthropic-skills:skill-04-...' → 'skill-04-...')
    - 含 'skill-<num>' → 'skill-<num>'(数字锚 · 忽略 -decision-confirm 后缀差异)
    - 否则 → strip + lower 的叶名(如 'skill-competence-circle')
    """
    s = (name or "").strip().lower()
    if ":" in s:
        s = s.rsplit(":", 1)[-1]
    m = _SKILL_NUM_RE.search(s)
    if m:
        return f"skill-{m.group(1)}"
    return s


def diff_skills(task: str, reported: object) -> tuple[list[str], list[str]] | None:
    """纯函数 · 自报 skill 名单 vs 任务应调集合(归一后 diff)· 无基线返 None.

    返 (missing, extra):
    - missing = 应调但自报里没有(声明层 gap / 未接线 · 值得关注)
    - extra   = 自报了但不在基线(信息性 · cluster/条件 skill · 不算问题)
    reported 容忍 list / None / 非 list(非 list 当空)。
    """
    expected = EXPECTED_SKILLS_BY_TASK.get(task)
    if not expected:
        return None
    rep = (
        {canon_skill(str(x)) for x in reported}
        if isinstance(reported, (list, tuple, set))
        else set()
    )
    exp = {canon_skill(x) for x in expected}
    missing = sorted(exp - rep)
    extra = sorted(rep - exp)
    return missing, extra


def _as_skill_list(v: object) -> list[str]:
    """PG jsonb 返回值 → skill 名 list(容忍 None / 非 list)."""
    if isinstance(v, list):
        return [str(x) for x in v if isinstance(x, str)]
    return []


def fetch_reported_skills(task_id: str, *, window_hours: int = 20) -> set[str]:
    """读 PG 近窗自报 skills_invoked(intraday_analysis.meta_layer + decisions.source_chain)· 聚合去重.

    fail-open:任一表查询异常吞掉(遥测路 · 不阻断)· 只读不写(铁律31 精神)。
    仅对 EXPECTED_SKILLS_BY_TASK 覆盖的决策类 task 调用(行数少 · 无性能问题)。
    """
    from src.db.pool import db_session

    skills: set[str] = set()
    with db_session() as conn:
        # intraday_analysis · meta_layer.skills_invoked(record_intraday_analysis F4 归并落点)
        try:
            for r in conn.execute(
                "SELECT meta_layer->'skills_invoked' AS s FROM intraday_analysis "
                "WHERE task_id = %(t)s AND created_at >= now() - make_interval(hours => %(h)s) "
                "AND meta_layer->'skills_invoked' IS NOT NULL",
                {"t": task_id, "h": window_hours},
            ).fetchall():
                skills.update(_as_skill_list(r["s"]))
        except Exception as e:  # noqa: BLE001 · 单表失败不影响另一表(遥测 fail-open)
            logger.warning(
                f"skills_manifest · intraday_analysis 读自报失败 · {type(e).__name__}: {e}"
            )
        # decisions · source_chain.skills_invoked(record_decision F4 落点)
        try:
            for r in conn.execute(
                "SELECT source_chain->'skills_invoked' AS s FROM decisions "
                "WHERE task_id = %(t)s AND created_at >= now() - make_interval(hours => %(h)s) "
                "AND source_chain->'skills_invoked' IS NOT NULL",
                {"t": task_id, "h": window_hours},
            ).fetchall():
                skills.update(_as_skill_list(r["s"]))
        except Exception as e:  # noqa: BLE001
            logger.warning(f"skills_manifest · decisions 读自报失败 · {type(e).__name__}: {e}")
    return skills


def host_skills_telemetry(task_id: str) -> str | None:
    """DEC-161 F4 · host 侧软核对:自报 skills_invoked vs 应调集合 · 返 telemetry 单行(无基线返 None).

    非阻断遥测(红线9 不静默 · 但不 reject):
    - task 无基线 → None(不遥测)。
    - 读 PG 自报名单(fail-open)· diff 应调集合 · 返回:
      · missing 非空 → "skills 应调缺 [..](自报 [..])"(声明层 gap 可见)
      · missing 空 → "skills 应调全覆盖(自报 N)"
    异常一律吞掉返 None(遥测失败不能影响推送)。
    """
    if task_id not in EXPECTED_SKILLS_BY_TASK:
        return None
    try:
        reported = fetch_reported_skills(task_id)
    except Exception as e:  # noqa: BLE001 · 遥测绝不能影响推送
        logger.warning(f"skills_manifest · host 遥测读自报异常(已吞)· {type(e).__name__}: {e}")
        return None
    diff = diff_skills(task_id, sorted(reported))
    if diff is None:
        return None
    missing, _extra = diff
    exp = sorted(canon_skill(x) for x in EXPECTED_SKILLS_BY_TASK[task_id])
    if not reported:
        return f"skills 自报缺失(应调 {exp} · source_chain/meta_layer 未见 skills_invoked)"
    if missing:
        return (
            f"skills 应调缺 {missing}(应调 {exp} · 自报 {sorted(canon_skill(x) for x in reported)})"
        )
    return f"skills 应调全覆盖({len(reported)} 自报覆盖 {len(exp)} 应调)"
