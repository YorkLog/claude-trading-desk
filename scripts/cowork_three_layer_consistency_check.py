#!/usr/bin/env python
"""DEC-113 批6 U5.4 · Cowork 三方一致性只读校验器(2026-06-04)

> 🪦 **2026-10-02 DEC-258 退役(cron 16:35 已 enabled=False)**:七条现役 LLM 任务搬到 Claude Code Desktop 本地定时任务,
> Cowork 三层 storage 不再是生产载体。本脚本保留可手跑(Cowork 七条 disabled 保留 90 天回滚窗 · 回滚时再对账);
> 现役的 prompt ↔ git 镜像一致性由 `ops_digest.read_layer1_stub_drift`(指 `~/.claude/scheduled-tasks/`)日报承接。

治本根因 5(spaces drift 无人发现):git INSTRUCTIONS ↔ spaces.json ↔ Layer1 stub 三方此前从未系统验证
→ 撞出 spaces 8/9 旧无北极星 + 2/13 stub 旧自包含 + _v8 死链。本脚本系统化只读校验,纳入 pre-push / 定期跑。

聚焦纯静态一致性(只读文件 · 不连 DB / 不碰 PM2 / 0 副作用 · 可离线快跑 · 对齐 preflight_consistency_check.py):
  (检查 1 · git INSTRUCTIONS ↔ Cowork spaces.json · 2026-10-29 随 Cowork 移除删)
  检查 2 · task Layer1 stub bootstrap 范式(每 stub 须「第 1 步 Read Layer3 git SKILL.md 全文」· 报自包含旧版)
  检查 3 · _v8 死链扫(cowork-projects-source + Layer1 stub · _shared 已全非 _v8 · 残留 = 死链)
  检查 4 · 北极星命中率(project INSTRUCTIONS + 决策类 skill · 吃透产业链 / lead-lag 覆盖)
  检查 6 · Layer1 stub 纯度(DEC-218 D11 ③ · 2026-09-05):正文去 frontmatter 后不许出现 时刻 / 上限 / 收口 / 循环至 / 降级
  检查 7 · 现役 spec 行数**读数**(DEC-218 D11 / D14 #2 原「≤150 · 超线不许加只许换」· 🔴 2026-10-14 用户拍(略)改只报不红:
           与 DEC-279 ⑨ 取消规则文本预算线同理 —— 开工前 endgame_plan 已 174 行,一条常年越过的线不再区分任何东西;瘦身人裁 · 36.1 禁为删而删 · 期货三份封存不计)
  `--selftest`:临时目录两组变异(纯 / 不纯 stub ⇒ 一绿一红;短 / 长 spec ⇒ 都绿、长的那份必须被点名印读数)

边界(刻意不做):Layer2 scheduled-tasks.json cron 校验(那是 Cowork app 状态 · 铁律31)· skill body 深度语义 ·
  spaces.json 不存在(非本机 / CI)→ 优雅 skip 标 WARN 不崩。

用法:
    uv run python scripts/cowork_three_layer_consistency_check.py
"""

from __future__ import annotations

import contextlib
import re
import sys
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# PLAN-2026-09-02 1.10:spaces.json 改走 src.scheduler.funnel_jobs 的 resolver ⇒ 脚本直跑时要能 import src
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
PROJ = ROOT / "cowork-projects-source"
SKILLS_ROOT = ROOT / "backups" / "skills_global"

# Layer1 stub 真权威路径(铁律31 · Cowork daemon 真扫描)· 非本机则优雅 skip
STUBS_DIR = Path(r"C:\Users\you\Documents\Claude\Scheduled")


# 🪦 检查 1(git INSTRUCTIONS ↔ Cowork spaces.json)与它的 resolver / space 映射 2026-10-29 删(AUDIT A12):
#    Cowork 10-06 移除无回滚窗,spaces.json 停在 10-03 —— 每次都对一份死文件报绿。原文在 git 历史。
_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# bootstrap 范式锚点:stub body 须引导 Read 自身 Layer3 git
_BOOTSTRAP_RE = re.compile(r"scheduled-tasks[\\/][\w-]+[\\/]SKILL\.md")
# ⚠️ 2026-08-17(ISSUE-0816P 施工时)· **退役过渡 stub 不该被判「未 bootstrap」**:
# 它是**有意自包含**的 —— 职能已并入别处、Layer2 已 enabled=false,stub 只留一句
# 「已退役 · 请在 UI 删除本任务」当安全网,防 daemon fire 读不到文件报错。
# 让它去 Read 一个不存在的 Layer3 才是错的(`sunday_briefing_prep` 的 Layer3 早已不存在)。
# 铁律 39.1 三问②「它是不是被有意收编/降级了?」—— 是,所以这条命中是误报。
# 本检查即将挂进日报(ISSUE-0816P),**一条天天红的检查等于没有检查**,故一并治掉。
_RETIRED_STUB_RE = re.compile(r"⛔\s*已退役|已退役\s*[((·]")


def check_task_stub_bootstrap() -> tuple[bool, list[str]]:
    """检查 2:Layer1 stub 全 bootstrap 范式(引导 Read Layer3 git · 非自包含旧版)。"""
    msgs: list[str] = []
    if not STUBS_DIR.exists():
        return True, [f"[warn] Layer1 stub 目录不在本机 · skip bootstrap 检查({STUBS_DIR})"]
    bad = 0
    total = 0
    for d in sorted(STUBS_DIR.iterdir()):
        sk = d / "SKILL.md"
        if not d.is_dir() or not sk.exists():
            continue
        total += 1
        body = sk.read_text(encoding="utf-8")
        if _RETIRED_STUB_RE.search(body):
            msgs.append(f"[info] stub「{d.name}」退役过渡态 · 有意自包含 · 跳过 bootstrap 判据")
            continue
        if not _BOOTSTRAP_RE.search(body):
            msgs.append(
                f"[FAIL] stub「{d.name}」未 bootstrap(无 Read scheduled-tasks/<t>/SKILL.md · 疑自包含旧版 {len(body)} chars)"
            )
            bad += 1
    if bad == 0:
        msgs.insert(0, f"[ok]   Layer1 stub 全 bootstrap · {total} stub 引导 Read Layer3 git")
        return True, msgs
    return False, msgs


# DEC-122 复审 STEP3-F2(2026-06-10):裸子串 "_v8" 误伤合法 memory 键名
# `feedback_v8_reductio_prevention`(evening SKILL.md · 批6-1 写入)→ 门常红 = 狼来了。
# 死链形态 = 文件/anchor 引用(BODY_v8 / xxx_v8.md / task_v8)· memory 键 feedback_v8* 合法
# → 负向后顾排除 feedback 前缀 · 其余敏感度不降。
_V8_DEADLINK_RE = re.compile(r"(?<!feedback)_v8")


def check_v8_deadlinks() -> tuple[bool, list[str]]:
    """检查 3:_v8 死链扫(_shared 已全非 _v8 · 残留 = 死链 · feedback_v8* 键名豁免)。"""
    msgs: list[str] = []
    hits: list[str] = []
    # cowork-projects-source 全 .md(INSTRUCTIONS + scheduled-tasks Layer3 + _shared)
    if PROJ.exists():
        for f in PROJ.rglob("*.md"):
            for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                if _V8_DEADLINK_RE.search(line):
                    hits.append(f"{f.relative_to(ROOT)}:{i}")
    # Layer1 stub
    if STUBS_DIR.exists():
        for d in STUBS_DIR.iterdir():
            sk = d / "SKILL.md"
            if sk.is_file():
                for i, line in enumerate(sk.read_text(encoding="utf-8").splitlines(), 1):
                    if _V8_DEADLINK_RE.search(line):
                        hits.append(f"[stub]{d.name}/SKILL.md:{i}")
    if not hits:
        msgs.append("[ok]   _v8 死链 0(cowork-projects-source + Layer1 stub)")
        return True, msgs
    msgs.append(f"[FAIL] _v8 死链残留 {len(hits)} 处(_shared 已非 _v8 · 应清):")
    msgs.extend(f"       {h}" for h in hits[:20])
    if len(hits) > 20:
        msgs.append(f"       ... +{len(hits) - 20} 处")
    return False, msgs


def check_northstar_coverage() -> tuple[bool, list[str]]:
    """检查 4:北极星命中率(project INSTRUCTIONS + 决策类 skill 覆盖 · 信息性 + 软门)。"""
    msgs: list[str] = []
    ns_pat = re.compile(r"北极星|DEC-109|吃透产业链|lead-lag")

    # project INSTRUCTIONS(10 = 9 runtime + holding_template)
    proj_hit = 0
    proj_total = 0
    if PROJ.exists():
        for f in sorted(PROJ.glob("*/INSTRUCTIONS.md")):
            text = f.read_text(encoding="utf-8")
            # DEC-218 D12(2026-09-05):七个 ad-hoc 目录已并入 research_dialogue,文件只剩一句指路语 ——
            # 指路语不是 Project,不进分母(否则「近全」永远达不到,检查器常态红 = 没有检查器)。
            # DEC-266(2026-10-03):作战台 / 投研对话 / 定时任务宿主迁出 Cowork,说明只剩指路语 —— 同一条不变量
            if "已并入 `research_dialogue`" in text or "已迁出 Cowork" in text:
                continue
            proj_total += 1
            if ns_pat.search(text):
                proj_hit += 1

    # 决策类 skill 的北极星覆盖(吃透产业链 / lead-lag)
    #
    # 🔴 **2026-08-18 夜换载体 + 拆逃生门**(`pending_work#215` 归档同批 · 不换就变成假绿)
    #
    # 原实现扫 `skills_global/skill-*/SKILL.md` = **v3 的 106 个单体**。106 个单体于
    # 2026-08-18 归档进 `_v1_singles/` 之后,这个 glob **一个都扫不到**
    # ⇒ `skill_total` 从 106 掉到 **0**,而下面那句软门写着 `skill_total == 0 or ...`
    # ⇒ **0/0 照样判 [ok]**。读数从「103/106」变成「0/0」,而结论一个字没变。
    #
    # 这是本轮反复抓到的同一族(分母被抽走 / 整表失配),而且是**归档动作自己造出来的**
    # —— 所以它必须跟归档在同一批修,不能留到下一轮。
    #
    # 两处改:
    # ① 载体换成**现役** `clusters/`(v4 的 21 个 cluster · 含 reference 逐份方法论);
    # ② 去掉 `== 0 就算过` 的逃生门 —— 扫不到任何文件是**故障**,不是「没有不合格的」。
    chain_pat = re.compile(r"吃透产业链|lead-lag")
    skill_files = sorted((SKILLS_ROOT / "clusters").glob("*/**/*.md"))
    skill_total = len(skill_files)
    skill_hit = sum(1 for f in skill_files if chain_pat.search(f.read_text(encoding="utf-8")))

    msgs.append(f"[info] project 北极星命中 {proj_hit}/{proj_total} INSTRUCTIONS")
    msgs.append(
        f"[info] skill 产业链/lead-lag 命中 {skill_hit}/{skill_total} cluster 文件(使命+决策+链类)"
    )
    # 软门:project 应 ≥ proj_total-1(允 1 个数据/期货纯工具不强加)· skill 命中 ≥20(使命级覆盖)
    # 🔴 **`skill_total == 0` 现在是 FAIL 不是 PASS** —— 扫不到文件说明载体路径断了,
    #    而「没有文件」与「所有文件都合格」在原实现里返同一个 True(见上方注释)。
    if skill_total == 0:
        msgs.append(
            "[FAIL] cluster 扫描面为空 ⇒ 载体路径断了(不是「全部合格」)· 查 clusters/ 是否还在"
        )
    ok = (proj_total == 0 or proj_hit >= proj_total - 1) and (skill_total > 0 and skill_hit >= 20)
    if ok:
        msgs.insert(0, "[ok]   北极星覆盖达标(project 近全 + skill 使命级 ≥20)")
    else:
        msgs.insert(0, "[FAIL] 北极星覆盖不足(project 应近全 / skill 使命级 <20 · 检查 U5.1 sync)")
    return ok, msgs


#: DEC-218 D11 ③(2026-09-05):stub 纯度 —— Layer 1 stub 只留三句(frontmatter · Read spec 全文 · 按 ckpt 续跑),
#  正文再出现时刻 / 上限 / 收口 / 循环至 / 降级 就是在复述流程(daemon 喂给 LLM 的第一段 prompt 与 spec 相反 = DEC-218 §3 否掉的备选)。
_STUB_IMPURE_RE = re.compile(r"\d{2}:\d{2}|上限|收口|循环至|降级")
#: spec 行数**读数线**(DEC-218 D11 / D14 #2 原「超线不许加只许换」· 2026-10-14 起只报不红 · DEC-287 §7 补记)
SPEC_LINE_BUDGET = 150
_FRONTMATTER_RE = re.compile(r"\A---\n.*?\n---\n", re.S)


def _stub_body(text: str) -> str:
    """去 frontmatter 后的 stub 正文(frontmatter 的 description 允许带时刻 · 判据只看正文)."""
    return _FRONTMATTER_RE.sub("", text, count=1)


def _ignored_tasks() -> set[str]:
    """`schedule_expected.yaml` 的 ignore 集(期货三份封存 + sunday_briefing_prep)· 读不到就空集."""
    try:
        from src.fetch.schedule_reconcile import load_expected

        _expected, ignore, _pending, _tz = load_expected()
        return set(ignore)
    except Exception:  # noqa: BLE001 · 读不到不阻断:多查几份比少查安全
        return set()


def check_stub_purity(
    stubs_dir: Path | None = None, ignore: set[str] | None = None
) -> tuple[bool, list[str]]:
    """检查 6(DEC-218 D11 ③):stub 正文去 frontmatter 后不许出现 `HH:MM` 时刻 / 上限 / 收口 / 循环至 / 降级."""
    d = (
        stubs_dir
        if stubs_dir is not None
        else (STUBS_DIR if STUBS_DIR.exists() else ROOT / "backups" / "layer1_stubs")
    )
    ign = ignore if ignore is not None else _ignored_tasks()
    msgs: list[str] = []
    if not d.exists():
        return True, [f"[warn] stub 目录不在({d})· skip 纯度检查"]
    bad = 0
    total = 0
    for sub in sorted(d.iterdir()):
        sk = sub / "SKILL.md"
        if not sub.is_dir() or sub.name.startswith("_") or not sk.exists() or sub.name in ign:
            continue
        total += 1
        body = _stub_body(sk.read_text(encoding="utf-8"))
        words = sorted({m.group(0) for m in _STUB_IMPURE_RE.finditer(body)})
        if words:
            bad += 1
            msgs.append(
                f"[FAIL] stub「{sub.name}」正文含流程词 {words[:6]}(D11:stub 只留三句 · 流程归 spec)"
            )
    if bad == 0:
        msgs.insert(
            0,
            f"[ok]   Layer1 stub 纯度 · {total} stub 正文无时刻 / 上限 / 收口 / 循环至 / 降级(源 {d.name})",
        )
        return True, msgs
    return False, msgs


def check_spec_line_budget(
    specs_dir: Path | None = None, ignore: set[str] | None = None, budget: int = SPEC_LINE_BUDGET
) -> tuple[bool, list[str]]:
    """检查 7(DEC-218 D11 / D14 #2 · 2026-10-14 改读数):现役 spec `scheduled-tasks/<task>/SKILL.md` 行数 · 超线只点名印读数不红."""
    d = specs_dir if specs_dir is not None else PROJ / "scheduled-tasks"
    ign = ignore if ignore is not None else _ignored_tasks()
    msgs: list[str] = []
    if not d.exists():
        return True, [f"[warn] spec 目录不在({d})· skip 行数检查"]
    over: list[tuple[str, int]] = []
    total = 0
    for sub in sorted(d.iterdir()):
        sk = sub / "SKILL.md"
        if not sub.is_dir() or sub.name.startswith("_") or not sk.exists() or sub.name in ign:
            continue
        total += 1
        n = len(sk.read_text(encoding="utf-8").splitlines())
        if n > budget:
            over.append((sub.name, n))
    if not over:
        msgs.insert(0, f"[ok]   spec 行数 · {total} 份 ≤ {budget} 行")
        return True, msgs
    msgs.append(
        f"[读数] spec 超 {budget} 行 {len(over)} 份(只报不红 · 2026-10-14 起 · 瘦身人裁 · 36.1 禁为删而删):"
    )
    msgs.extend(f"       {name} {n} 行" for name, n in over)
    return True, msgs


def selftest() -> bool:
    """临时目录两组变异:纯 stub + 短 spec ⇒ 两检查 OK;含「22:30」「降级」的 stub + 151 行 spec ⇒ 两检查 FAIL."""
    import shutil
    import tempfile

    d = Path(tempfile.mkdtemp(prefix="three_layer_selftest_"))
    try:
        stubs = d / "stubs"
        specs = d / "specs"
        for name, body in (
            (
                "pure",
                "---\nname: pure\ndescription: 22:30 起(frontmatter 允许)\n---\n第 1 步 · Read spec 全文\n第 2 步 · 按 ckpt 续跑\n",
            ),
            ("impure", "---\nname: impure\n---\n无则等 15min 循环至 22:30 后降级窄通道\n"),
        ):
            (stubs / name).mkdir(parents=True)
            (stubs / name / "SKILL.md").write_text(body, encoding="utf-8")
        (specs / "short").mkdir(parents=True)
        (specs / "short" / "SKILL.md").write_text("# s\n" * 10, encoding="utf-8")
        (specs / "long").mkdir(parents=True)
        (specs / "long" / "SKILL.md").write_text("# l\n" * (SPEC_LINE_BUDGET + 1), encoding="utf-8")
        ok_p, m_p = check_stub_purity(stubs, set())
        ok_s, m_s = check_spec_line_budget(specs, set())
        # 纯的不许被误红(⚠️ 判「pure」要带左引号,`impure」` 也含 `pure」` · 交接件 §4 踩过)
        purity_ok = (
            (not ok_p)
            and any("「impure」" in m for m in m_p)
            and not any("「pure」" in m for m in m_p)
        )
        # 2026-10-14 起行数是读数不是闸:长的那份必须被点名,结果仍 ok
        budget_ok = ok_s and any("long" in m for m in m_s) and not any(" short " in m for m in m_s)
        ok_p2, _ = check_stub_purity(stubs, {"impure"})
        ok_s2, _ = check_spec_line_budget(specs, {"long"})
        print(
            f"[selftest] stub 纯度 {'PASS' if purity_ok and ok_p2 else 'FAIL'} · "
            f"spec 行数 {'PASS' if budget_ok and ok_s2 else 'FAIL'}"
        )
        return purity_ok and budget_ok and ok_p2 and ok_s2
    finally:
        shutil.rmtree(d, ignore_errors=True)


def check_stub_git_mirror() -> tuple[bool, list[str]]:
    """检查 5:Layer1 stub C: 真权威 ↔ git 镜像一致(2026-07-05 排查补 · 复用 sync_layer1_stubs.check)。

    治「Layer-1 stub 不在 git · 改坏无从 diff/恢复」盲区(ICR 退步排查即吃此亏)。
    """
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import sync_layer1_stubs
    except Exception as e:  # noqa: BLE001 — 导入失败不阻断其余检查
        return True, [f"[warn] sync_layer1_stubs 不可导入 · skip 镜像比对({type(e).__name__})"]
    return sync_layer1_stubs.check()


def main() -> int:
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    if "--selftest" in sys.argv:
        return 0 if selftest() else 3
    checks: list[tuple[str, Callable[[], tuple[bool, list[str]]]]] = [
        ("Layer1 stub bootstrap", check_task_stub_bootstrap),
        ("Layer1 stub git 镜像", check_stub_git_mirror),
        ("_v8 死链", check_v8_deadlinks),
        ("北极星命中率", check_northstar_coverage),
        ("Layer1 stub 纯度(DEC-218 D11 ③)", check_stub_purity),
        ("spec 行数 ≤150(DEC-218 D11 / D14 #2)", check_spec_line_budget),
    ]
    all_ok = True
    print("=== Cowork 三方一致性 check(只读静态 · 0 副作用 · DEC-113 U5.4) ===")
    for name, fn in checks:
        try:
            ok, msgs = fn()
        except Exception as e:  # noqa: BLE001 — 须汇总所有检查 · 单项异常不中断
            all_ok = False
            print(f"[FAIL] {name} 检查异常: {type(e).__name__}: {e}")
            continue
        all_ok = all_ok and ok
        for m in msgs:
            print(m)
    if all_ok:
        print("\n[OK] 三方一致性检查通过")
        return 0
    print("\n[FAIL] 存在不一致 · 见上 · 修复后重跑")
    return 1


if __name__ == "__main__":
    sys.exit(main())
