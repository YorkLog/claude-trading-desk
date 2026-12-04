"""通用 postflight 校验器 · Cowork 定时任务收尾的确定性兜底(2026-06-11 治本).

⚠️ AGENT_IDENTITY §6 钦定(2026-06-11)· 重大变更需用户当场拍板
起因:2026-06-11 industry_chain_research 真跑 · 主编排自检表没产出 + Phase 0 漏调
query_early_footprint + KB 单点失败被夸大成"沙箱未挂" + spec 参数签名不符被静默替换。
这 4 类都是"确定性核对"漏洞 · prompt 层自律已证不可靠(AGENT_IDENTITY §6「落库即标完成」)·
本脚本把可代码兜底的部分交给代码(项目哲学 3 "规则筛是零 AI" · 同 record_decision 闸门 pattern)。

设计边界(诚实):
- 纯 stdlib · 不连 MCP 不调 LLM(沙箱连不上 china-invest MCP · 已知能力边界)
- "MCP 是否真调"无法从沙箱验证 · required_mcp_calls 核的是主编排**自报清单**(--calls)·
  forcing function:漏报/谎报会与报告正文对不上 · 判断质量仍靠 LLM +用户
- 校验对象 = 本次产出的文件/字段/清单(读 outputs/ + 飞书 md + manifest)

用法(任务主编排在飞书 md 写完后、收尾前跑 · FAIL 必须修复缺项后重跑):
  python C:/trading-desk/cowork-projects-source/scheduled-tasks/_shared/postflight_check.py \
      --task industry_chain_research \
      --report C:/trading-desk/var/cowork_outputs/<task>-<YYYYMMDD>-<HHMM>.md \
      --calls C:/trading-desk/var/cowork_outputs/<task>_calls_<YYYYMMDD>.json

calls JSON 契约(FIX-15 唯一逐字模板 · A22-P2-15):list[str] 裸工具名 · 无参数括号 ·
顶层无自创 key · 兼容 {"mcp_calls": [...]} 包裹与全限定名(取 __ 末段);dict 项/带参括号
由 FIX-7a 宽容归一 · 归一失败报独立维度 calls_format(不伪装「漏调」)。

检查项(逐项打印 ✅/❌ · 任一 ❌ → exit 2):
  1. 自检表实填:报告含 ≥ SKILL.md 模板行数的逐项实填行(✅ / ❌ / N/A 单选)· 0 行残留模板态
     "✅ / ❌"(含三值模板 "✅ / ❌ / N/A")· ❌ 行必须带原因 · "⚠️ 部分" 半填态显式报错
  2. 必调清单:manifest required_mcp_calls ⊆ --calls 自报清单
  3. 禁语扫描:报告 + 草稿不含 forbidden_phrases(如"沙箱未挂")· 命中则打印 KB 真实目录证伪
  4. KB 引用探针:报告中引用的 knowledge-base/ 路径逐个存在性 probe(死引用 = FAIL)
  5. 产物存在:required_output_globs(支持 {YYYYMMDD} / {YYYY-MM} / {YYYY-QX})每条 ≥1 个 fresh_within_hours 内的文件
  11. 月末档产物:month_end_output_globs + month_end_required_content(**仅当月最后一个周日**生效 · #209)
  13. WebSearch 引用必带 fetch✓(websearch_fetch_marker_required · #592)
  14. 否定存在句必带现查回执(negative_existence_receipt_required · #596)
  15. Citations 四类里 ≥1 类有真标签,或显式「该类无可引 + 原因」(citation_classes_required · 🔴 2026-10-14 DEC-287 E-2 内容门:
      原「四类各 ≥1」数量格退役 · KB / HIST 冒名照判 FAIL)·
      A1(2026-09-28):`[KB:]` 须解析到 knowledge-base/ 真文件、`[HIST:]` 须带 decision_id 形,冒名即 FAIL(与写口闸门 8b 同尺)
  16. 五件套核心两件:置信度数字 + 证伪(≥1 句的「证伪」标签块 **或** 结构化 verdict_falsifier)(five_piece_core_required ·
      🔴 2026-10-14 DEC-287 E-2:原 ≥50 字数量格退役 · 09-18 pm 槽两件全缺形态仍红)
  17. LINEAGE_CHAIN_SPEC §5 七行血缘自检表实填(2026-10-14 起 · 原八行)(lineage_selfcheck_required · 09-17 四份终稿全缺)
  18. 上游交庭清单逐条回执(upstream_handoff_echo · 09-17 研判场交庭四条庭两条零回应)
  19. 庭必办队列逐条回应(pending_rulings_echo_required · 读 20:14 `var/outputs/pending_rulings-<日>.json` 桥 · 与检查 9 同构)·
      🔴 DEC-327 A-4:`verdict_falsified` 行不逐条核,改核终稿 `## 上行证伪汇总` 节两问作答
  20. 终稿必含标记(required_report_markers · 哨兵仪表盘段 09-18 零字提及 · 2026-11-12 加条件标记
      required_report_markers_if_match 与「无」须带原因 report_markers_empty_needs_reason)
  清单唯一入口 = `run_all_checks`(沙箱 main 与 host 推送器遥测共用)
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# DEC-157(2026-07-01)· 机器搬海外(UTC+10)· {YYYYMMDD} 占位须北京口径(对齐 LLM 北京文件名)·
# 但 mtime 新鲜度比较仍用机器本地 now(与 os.stat mtime 同口径 · 勿混)。
_CN_TZ = timezone(timedelta(hours=8))

# 项目根 = 本文件上溯 3 级(_shared/ → scheduled-tasks/ → cowork-projects-source/ → 项目根)
ROOT = Path(__file__).resolve().parents[3]
TASKS_DIR = ROOT / "cowork-projects-source" / "scheduled-tasks"
KB_ROOT = ROOT / "knowledge-base"

# SKILL.md 自检表模板行(未填状态):| 检查项 | ✅ / ❌ | 或三值 | 检查项 | ✅ / ❌ / N/A |
# ⚠️ ISSUE-0816I 治本(2026-08-17)· 三值模板行此前**两头都不认**:既不进 n_template(分母漏)、
# 也不被 residual 检出(报告里留着未填的三值模板态无人报)· 真核 5 处 SKILL.md 在用三值行
# (endgame_strategy/eod_log ×2/evening_recommendation/industry_chain_research/morning_position_review)。
_TEMPLATE_ROW_RE = re.compile(r"^\|.+\|\s*✅\s*/\s*❌\s*(?:/\s*N/A\s*)?\|\s*$")
# 报告实填行:| 检查项 | ✅ | 或 | 检查项 | ❌ 原因 | 或 | 检查项 | N/A 原因 |
# ⚠️ ISSUE-0816I:`N/A` 计入实填(spec §5 自身就有三值行 ⇒ 只认两值 = 规则内部不自洽,
# 逼 LLM 把「本轮不适用」硬报成 ✅(虚高)或 ❌(虚低))。`⚠️ 部分` 仍不计入,但改为
# **显式报错并给出改法**,不再静默压低计数(旧行为:报「实填 34 < 模板 38」而不说是哪 6 行)。
_FILLED_ROW_RE = re.compile(r"^\|.+\|\s*(✅|❌|N/A)([^|✅❌]*)\|?\s*$")
# 半填态:状态格以 ⚠️ 开头(如「⚠️ 部分 —— 做了三件缺第四件」)· 诚实但四值化 ⇒ 明确禁用
_PARTIAL_ROW_RE = re.compile(r"^\|.+\|\s*⚠️[^|]*\|?\s*$")
# 报告中引用的 KB 路径(中英文/斜杠/点/下划线/连字符 · 截到空白或闭合符)
_KB_PATH_RE = re.compile(r"knowledge-base/[\w\-./一-鿿]+")
# ⚠️ DEC-128 后审计 P2-12 修(2026-06-12)· 标准 Citation 语法 [KB:<subpath>] 与 [KB] <span>
# 原探针只认字面 knowledge-base/ 前缀 → r4_final 06-11 编造引用「[KB] …+ mental-models/citadel」
# 从缝隙漏过(同组多引用 + 号串联 · 只抓首段也不行)。修法:抓 [KB] 组整个 span(到 ;/[/行尾),
# span 内提取所有含斜杠的 path token · 相对 knowledge-base/ 根解析(raw / +.md / 短名前缀匹配)。
_KB_GROUP_RE = re.compile(r"\[KB[:\]]([^;\[\n]*)")
_KB_TOKEN_RE = re.compile(r"[\w\-一-鿿][\w\-.一-鿿]*(?:/[\w\-.一-鿿]+)+")




def _fail(msgs: list[str], text: str) -> None:
    msgs.append(f"  ❌ {text}")


def _ok(msgs: list[str], text: str) -> None:
    msgs.append(f"  ✅ {text}")


def _load_calls(path: Path) -> tuple[list[str], list[str]]:
    """读主编排自报 MCP 调用清单 · 返 (归一后调用名, 格式病清单).

    ⚠️ A22-P2-14(2026-07-23 FIX-7a)· 富格式宽容归一 + 格式病独立上报(不再伪装「漏调」):
    - str 项:剥参数括号后缀 `tool(...)` → `tool` · 再取 `__` 最后一段
    - dict 项:取 item['tool'](evening 四天三种写法之一)· 缺 'tool' 键 → 格式病
    - 其他类型 → 格式病(dict 被 str() 字面化后永远匹配不上 required → 假「漏调」根因)
    契约唯一模板(与 spec 收尾段同步 · FIX-15):list[str] · 无参数括号 · 顶层无自创 key。
    """
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("mcp_calls", raw) if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise ValueError("calls JSON 须是 list 或 {'mcp_calls': list}")
    calls: list[str] = []
    format_errors: list[str] = []
    for c in items:
        if isinstance(c, dict):
            tool = c.get("tool")
            if isinstance(tool, str) and tool.strip():
                calls.append(_normalize_call_name(tool))
            else:
                format_errors.append(f"dict 项缺 'tool' 键:{str(c)[:60]}")
            continue
        if isinstance(c, str):
            calls.append(_normalize_call_name(c))
            continue
        format_errors.append(f"非 str/dict 项({type(c).__name__}):{str(c)[:60]}")
    return calls, format_errors


def _normalize_call_name(name: str) -> str:
    """`mcp__server__tool(args)` / `tool(args)` / `tool` → `tool`(剥参数括号 + 取末段)."""
    base = name.split("(", 1)[0]
    return base.split("__")[-1].strip()


def check_checklist(skill_md: str, report: str, msgs: list[str]) -> bool:
    """检查 1 · 自检表逐项实填进报告(治"心里过了但没产出" · AGENT_IDENTITY §6)."""
    n_template = sum(1 for line in skill_md.splitlines() if _TEMPLATE_ROW_RE.match(line))
    if n_template == 0:
        _ok(msgs, "SKILL.md 无自检表模板行 · 本检查跳过")
        return True

    report_lines = report.splitlines()
    residual = [line for line in report_lines if _TEMPLATE_ROW_RE.match(line)]
    filled: list[re.Match[str]] = []
    partial: list[str] = []
    bad_cross: list[str] = []
    for line in report_lines:
        m = _FILLED_ROW_RE.match(line)
        if m:
            filled.append(m)
        elif _PARTIAL_ROW_RE.match(line):
            partial.append(line.strip()[:70])
        elif "✅" in line and "❌" in line and line.lstrip().startswith("|"):
            bad_cross.append(line.strip())

    passed = True
    if residual:
        _fail(msgs, f"报告残留 {len(residual)} 行未实填的模板态 '✅ / ❌'(必须逐项单选实填)")
        passed = False
    if partial:
        # ISSUE-0816I:半填态不静默扣分 · 直接告诉 LLM 是哪几行、该怎么改(诚实度不降级)
        _fail(
            msgs,
            f"{len(partial)} 行用了 '⚠️ 部分' 半填态(自检表只认 ✅ / ❌ / N/A 三值)· "
            f"做了一半请报 ❌ 并写明缺哪一半,本轮不适用才用 N/A:{partial[:3]}",
        )
        passed = False
    if len(filled) < n_template:
        _fail(
            msgs,
            f"自检表实填行 {len(filled)} < SKILL 模板 {n_template} 行 · 自检表没完整产出进报告",
        )
        passed = False
    no_reason = [
        m.group(0).strip() for m in filled if m.group(1) == "❌" and len(m.group(2).strip()) < 4
    ]
    if no_reason:
        _fail(msgs, f"{len(no_reason)} 行 ❌ 未带原因(❌ 必须跟一句为什么):{no_reason[:3]}")
        passed = False
    if passed:
        _ok(msgs, f"自检表已逐项实填({len(filled)}/{n_template} 行 · 0 模板残留)")
    return passed


def check_required_calls(manifest: dict, calls_path: Path | None, msgs: list[str]) -> bool:
    """检查 2 · Phase 0 必调清单 vs 主编排自报(治 early_footprint 类漏调)."""
    required = [str(c) for c in manifest.get("required_mcp_calls", [])]
    if not required:
        _ok(msgs, "manifest 无 required_mcp_calls · 本检查跳过")
        return True
    if calls_path is None:
        _fail(msgs, "manifest 有 required_mcp_calls 但未传 --calls 自报清单(漏调无从核对)")
        return False
    try:
        called_list, format_errors = _load_calls(calls_path)
        called = set(called_list)
    except (OSError, ValueError, json.JSONDecodeError) as e:
        _fail(msgs, f"calls 清单读取失败:{e}")
        return False
    # A22-P2-14(FIX-7a)· 格式病独立维度 calls_format(不伪装「漏调」· FAIL 语义如实)
    if format_errors:
        _fail(
            msgs,
            f"calls_format:自报清单 {len(format_errors)} 项格式病(契约=list[str] 裸工具名 ·"
            f" 无参数括号 · 顶层无自创 key):{format_errors[:3]}",
        )
        return False
    missing = [c for c in required if c not in called]
    if missing:
        _fail(msgs, f"必调 MCP 缺 {len(missing)} 个:{missing}(补调后把结果并进报告再重跑)")
        return False
    _ok(msgs, f"必调 MCP 清单全覆盖({len(required)} 个)")
    return True


_FORBIDDEN_NEGATION_RE = re.compile(
    r"(?:非|不是|不算|没有|没|未必|排除|驳|反证|否定|证伪|实证非|禁(?:止|写|用)?|≠)\s*[「『\"'（(]?\s*$"
)

# ⚠️ 2026-07-19 覆盖二期(P2-4 · DEC-142 guard 的同句窗扩展)· 治 r2 07-17「声明自己未作全称否定」
# 被判违规(否定词在句级、不在 10 字紧邻前缀窗)→ 2 轮重写躲正则、最终删整个否定从句才 PASS(文风扭曲)。
# 同句窗只认「元讨论/合规声明」词(在讨论这个说法,不是在宣称它)· 词表收敛防放水:
# 裸宣称句(如「沙箱未挂载,无法读 KB」)不含这些词 → 仍 FAIL(配对抗单测)。
_FORBIDDEN_META_RE = re.compile(
    r"未作|并未(?:出现|作|写|宣称)|未出现|无此类|禁语|自查|自检|合规声明|检查项|违规判定|误报|误判|引用编号|列举|(?:此|该|这)类(?:全称)?否定"
)
_SENTENCE_SPLIT_RE = re.compile(r"[。\n;;!?!?]")


def _sentence_of(text: str, start: int, end: int) -> str:
    """取 text 中 [start,end) 所在句(以 。/换行/;/!/? 界定)· 并把该 span 本身挖空(禁语自带否定字 · 防自豁免)."""
    left = 0
    for m in _SENTENCE_SPLIT_RE.finditer(text, 0, start):
        left = m.end()
    m2 = _SENTENCE_SPLIT_RE.search(text, end)
    right = m2.start() if m2 else len(text)
    return text[left:start] + text[end:right]


def _is_forbidden_claim(text: str, phrase: str) -> bool:
    """phrase 在 text 中是否为真宣称(单处真宣称即命中 · 保守不放水).

    豁免两层(DEC-142 + 2026-07-19 二期):
    ① 前 10 字紧邻否定前缀(原 guard);
    ② 同句(挖掉 phrase 本身后)含元讨论/合规声明词(_FORBIDDEN_META_RE)= 在讨论该说法非宣称它。
    """
    for m in re.finditer(re.escape(phrase), text):
        pre = text[max(0, m.start() - 10) : m.start()]
        if _FORBIDDEN_NEGATION_RE.search(pre):
            continue
        if _FORBIDDEN_META_RE.search(_sentence_of(text, m.start(), m.end())):
            continue
        return True  # 有一处无否定前缀且句内无元讨论词 = 真宣称
    return False


def check_forbidden_phrases(manifest: dict, texts: dict[str, str], msgs: list[str]) -> bool:
    """检查 3 · 禁语扫描(治"沙箱未挂 KB"类全称否定瞎归因 · DEC-122 批7-1 · DEC-142 加否定 guard)."""
    phrases = [str(p) for p in manifest.get("forbidden_phrases", [])]
    if not phrases:
        _ok(msgs, "manifest 无 forbidden_phrases · 本检查跳过")
        return True
    hits = [
        f"{name} 含禁语「{p}」"
        for name, text in texts.items()
        for p in phrases
        if _is_forbidden_claim(text, p)
    ]
    if hits:
        for h in hits:
            _fail(msgs, h)
        probe_dir = KB_ROOT / str(manifest.get("kb_probe_subdir", "industry-supply-chain"))
        if probe_dir.is_dir():
            listing = sorted(p.name for p in probe_dir.iterdir())[:20]
            msgs.append(f"     证伪:{probe_dir.relative_to(ROOT)} 真实可读 · 内容 = {listing}")
        msgs.append(
            "     纪律:单路径失败报具体路径 + 改读 INDEX/上级目录 · 禁全称否定(AGENT_IDENTITY §6)"
        )
        return False
    _ok(msgs, f"禁语扫描通过({len(texts)} 个文件 × {len(phrases)} 词)")
    return True


def _looks_like_kb_path(token: str) -> bool:
    """⚠️ DEC-142 误报 guard(2026-06-20)· token 首段须是真实 KB 顶层目录才当 KB 路径校验.

    治"内容形状门把散文/编号里的斜杠误判成死 KB 路径 → 逼 LLM 改措辞躲正则"(census 实证复发 ≥2:
    morning 06-15「[KB:分轨分叉/价格位置]」· endgame 06-18「DEC-119/128/134/139」· r4 多起)。
    判据:剥 knowledge-base/ 双前缀后,首段必须是 `knowledge-base/` 下真实存在的子目录,
    否则 = 散文标签 / DEC 编号 / 普通带斜杠词 → 非 KB 引用 → 不校验(不误判死引用)。
    注:真实 KB 子目录开头的 token(如 tenbagger-genesis/case-999-假)仍进存在性校验 → 真死引用照样 FAIL。
    """
    t = re.sub(r"^knowledge-base/", "", token)
    first = t.split("/", 1)[0]
    if not first:
        return False
    with contextlib.suppress(OSError):
        return (KB_ROOT / first).is_dir()
    return False


def _kb_subpath_exists(subpath: str) -> bool:
    """[KB:<subpath>] 解析:raw / +.md / 短名前缀匹配 任一存在即真(相对 knowledge-base/ 根).

    短名前缀匹配:报告常用「tenbagger-genesis/case-013」短名引用真实长名目录
    「case-013-688076-诺泰生物-多肽CDMO」· 父目录存在且有子项以 leaf 开头即视为真。
    ⚠️ DEC-142:容忍「knowledge-base/」双前缀(LLM 在 [KB:] 内写全前缀 → 相对根解析成双前缀死链误报)。
    """
    subpath = re.sub(r"^knowledge-base/", "", subpath)  # DEC-142 · 双前缀容忍
    p = KB_ROOT / subpath
    if p.exists() or (KB_ROOT / f"{subpath}.md").exists():
        return True
    parent, leaf = p.parent, p.name
    if parent.is_dir() and leaf:
        with contextlib.suppress(OSError):
            return any(child.name.startswith(leaf) for child in parent.iterdir())
    return False


# ⚠️ 2026-07-19 覆盖二期(P2-4)· 反向引用 guard:治 r4_final 07-17「引用编号正为报告『它不存在』」
# 被判死引用(报告在如实上报死路径 · 不是在编造 citation)。
# 词表收敛:同句必须含「宣告不存在/编造」类词才豁免;正常引用死路径(无此语境)仍 FAIL(防放水)。
_KB_DEAD_REPORTING_RE = re.compile(
    r"不存在|死路径|死引用|幽灵|编造|已删|已移除|查无此|无此文件|上报"
)


def _is_reverse_reference(report: str, token: str) -> bool:
    """token(死 KB 路径)在 report 中是否**全部出现处**都处于「报告它不存在」语境 → 豁免."""
    occurrences = list(re.finditer(re.escape(token), report))
    if not occurrences:
        return False
    return all(
        _KB_DEAD_REPORTING_RE.search(_sentence_of(report, m.start(), m.end())) for m in occurrences
    )


def check_kb_citations(report: str, msgs: list[str]) -> bool:
    """检查 4 · 报告引用的 KB 路径存在性 probe(死引用 = 编造 citation).

    覆盖两层语法(DEC-128 后审计 P2-12 扩展 2026-06-12):
    ① 字面路径 knowledge-base/<path>(原有)
    ② 标准 Citation [KB:<subpath>] 与 [KB] <subpath>(新增 · 治 citadel 式编造引用漏检)
    2026-07-19 二期:反向引用豁免(_is_reverse_reference)· 如实上报死路径不算编造。
    """
    dead: list[str] = []
    n_cited = 0

    literal = {re.sub(r"[.。,,;;:]+$", "", c) for c in _KB_PATH_RE.findall(report)}
    n_cited += len(literal)
    dead += [c for c in literal if not (ROOT / c).exists() and not _is_reverse_reference(report, c)]

    cite_subpaths: set[str] = set()
    for span in _KB_GROUP_RE.findall(report):
        for token in _KB_TOKEN_RE.findall(span):
            cite_subpaths.add(re.sub(r"[.。,,;;:]+$", "", token))
    # ⚠️ DEC-142 · 只校验「像 KB 路径」的 token(首段=真实 KB 目录)· 散文/DEC 编号斜杠不误判死引用
    kb_like = {s for s in cite_subpaths if _looks_like_kb_path(s)}
    n_cited += len(kb_like)
    dead += [
        f"[KB:{s}]"
        for s in sorted(kb_like)
        if not _kb_subpath_exists(s) and not _is_reverse_reference(report, s)
    ]

    if n_cited == 0:
        _ok(msgs, "报告无 knowledge-base/ 路径或 [KB:] 引用 · 本检查跳过")
        return True
    if dead:
        _fail(msgs, f"报告引用了 {len(dead)} 个不存在的 KB 路径(死/编造 citation):{dead[:5]}")
        return False
    _ok(msgs, f"KB 引用路径全部存在({n_cited} 个 · 含 [KB:] 标准语法)")
    return True


_COUNT_CLAIM_RE = re.compile(r"[~约]?\s*(?<![\d-])(\d{2,4})\s*只")
_COUNT_CITED_RE = re.compile(
    r"返\s*[~约]?\s*\d{2,4}\s*只|len\(\)\s*=\s*\d{2,4}|id=\d+|\d{2,4}\s*只\s*[A-Za-z_][A-Za-z0-9_]{2,}"
)


def check_count_citations(manifest: dict, report: str, msgs: list[str]) -> bool:
    """检查 6 · 计数防注水(DEC-128 N5 · 治「~180/~200」式约数夸大覆盖面).

    manifest.count_citation_required=true 时:报告中两位数以上「N 只」计数声明,
    同一行必须存在「返 N 只」式工具引用(spec 钦定格式:`list_candidate_pool 返 37 只`)。
    1-9 的小计数(名额/主推数)不在本检查范围。约数前缀(~/约)+ 大数 + 无引用 = FAIL。
    A22-P2-17 教训:过紧边界逼 LLM 把量化数字模糊化过闸(终版精度反低于中间版飞书卡)——
    豁免面(表格/名单行 · 日期负向断言 · 认可实际引用句式)与拦截面(约数注水)分清。
    """
    if not manifest.get("count_citation_required"):
        _ok(msgs, "manifest 无 count_citation_required · 本检查跳过")
        return True
    bad: list[str] = []
    for line in report.splitlines():
        stripped = line.lstrip()
        # FIX-7b③ · 自检表/表格行 + 名单列举行豁免(计数纪律管叙事声明 · 不管结构化清单)
        if stripped.startswith("|") or stripped.startswith(("- ", "* ", "• ")):
            continue
        claims = _COUNT_CLAIM_RE.findall(line)
        if not claims:
            continue
        if _COUNT_CITED_RE.search(line):
            continue
        # 「~180 只」「约 200 只」类注水样式 · 或裸大数无工具引用
        if re.search(r"[~约]\s*(?<![\d-])\d{2,4}\s*只", line) or not re.search(r"返", line):
            bad.append(line.strip()[:60])
    if bad:
        _fail(
            msgs,
            f"计数防注水:{len(bad)} 行两位数以上计数无「返 N 只」工具引用"
            f"(N5 · 计数必须==MCP len()):{bad[:3]}",
        )
        return False
    _ok(msgs, "计数引用合规(两位数以上计数均带工具引用或无大计数声明)")
    return True


# R8(2026-06-14 治理批)· 偏差归因可核性:`## 执行偏差` 段声称 "spec 写 X" 的 X 必须能在 task SKILL.md 命中
# 治"报告把自己的幻觉错码归因给 spec"(自报 audit trail 不可信:LLM 既是行动者又是记录者)
_DEVIATION_SECTION_RE = re.compile(r"##\s*执行偏差.*?(?=\n##\s|\Z)", re.S)
_SPEC_CLAIM_RE = re.compile(
    r"(?:spec|SKILL\.?md|任务\s*note|任务书|\bnote)[^。\n]{0,14}?"
    r"(?:写法|写|提|隐含|要求)[了按]?\s*[=:：]?\s*[\"'「『`]([^\"'」』`\n]{2,40})[\"'」』`]"
)


def check_deviation_provenance(manifest: dict, skill_md: str, report: str, msgs: list[str]) -> bool:
    """检查 R8 · 偏差归因可 grep 核(2026-06-14 治理批 · AGENT_IDENTITY §6).

    `## 执行偏差` 段凡声称 "spec/note 写 `<X>`" · X 必须能在 task SKILL.md 命中 ·
    否则 = 脑补 spec 内容(自报 audit trail 不可信)。
    ⚠️ 诚实边界:只抓"可 grep 证伪的错误归因" · 抓不到无法用文件核对的因果叙事 ·
    只要记录者=LLM 自己 · 纯叙事永远有不可验证残余(工程铁律 · 非疏漏)。
    """
    if not manifest.get("deviation_provenance_required"):
        _ok(msgs, "manifest 无 deviation_provenance_required · 本检查跳过")
        return True
    section_m = _DEVIATION_SECTION_RE.search(report)
    if not section_m:
        _ok(msgs, "报告无 `## 执行偏差` 段 · 偏差归因检查跳过")
        return True
    claims = {c.strip() for c in _SPEC_CLAIM_RE.findall(section_m.group(0))}
    if not claims:
        _ok(msgs, "执行偏差段无 'spec/note 写 X' 类归因声明 · 本检查跳过")
        return True
    phantom = [c for c in claims if c not in skill_md]
    if phantom:
        _fail(
            msgs,
            f"偏差归因引用了 SKILL.md 里不存在的内容(脑补 spec · {len(phantom)} 处):{phantom[:5]}"
            " · 改用可 grep 核的客观锚(spec 原文逐字 / MCP 真实签名)",
        )
        return False
    _ok(msgs, f"偏差归因可核(执行偏差段 {len(claims)} 处 spec/note 引用全部 grep 命中 SKILL.md)")
    return True


_PE_STATIC_CHEAP_RE = re.compile(
    r"pe_static[^。\n]{0,28}?(周期底|极低估|极低位|价值洼地|甜点|抄底|便宜)"
)
_PE_STATIC_GUARD_RE = re.compile(
    # 2026-07-19 二期(P2-4)+合规声明词:治 07-19「pe_static 禁令遵守:全程未用 pe_static 判便宜」被误判
    r"勿当|别当|不当|不便宜|不算便宜|不是便宜|非便宜|假便宜|价值陷阱|便宜陷阱|警惕|陷阱|误读|误当|待核|重核|存疑"
    r"|未用|未以|未拿|不用|禁用|禁令|遵守|自查|合规"
    r"|不得当|禁止用作|误用"
    r"|周期底锚\s*\d+\s*处|处\(铁律12|DEC-080-117"  # checker 消息原文半角括号转义(自指悖论豁免 token)
)

# 🔴 ISSUE-0816H 治本(2026-08-17)· **词表白名单是打地鼠,不是判据**
# 上面那张表已经补过三轮(07-19 / 07-23 ×2),而 2026-08-17 全仓真扫 var/cowork_outputs
# 仍抓到 4 类它拦不住的**正确否定式**:「不可当便宜锚」「禁 pe_static 便宜锚」
# 「pe_static 禁当便宜锚」「pe_static16.87 是周期峰年化暴利伪便宜」——
# 每一条都在**正确复述这条禁令**,却被自己的守卫判违规。
# ⇒ 改成与 `_FORBIDDEN_NEGATION_RE`(DEC-142)同构的**结构判据**:否定词必须**紧邻**
#   被否定的那个词(正则以 $ 收尾锚死),而不是「同行出现任意否定词就放行」。
#   紧邻 = 不放水:「不高不低,极低估值区」中间隔了逗号 ⇒ 仍然 FAIL(见对抗单测)。
# 否定/证伪词元 · 带负向前瞻挡掉同字异义(「非常便宜」不是否定 ·「假设」不是「假便宜」)
_PE_STATIC_NEG_TOKEN_RE = re.compile(
    r"不|未|勿|别|禁|忌|拒|伪|谬|误|警|慎|虚|非(?!常)|假(?!设|如|若)|零(?!售)"
)
# 断句符 = 否定作用域的边界:隔了逗号/分号/句号就不算在否定同一件事(「不高不低,极低估值区」仍 FAIL)
_PE_STATIC_BREAK_RE = re.compile(r"[,,。;;!?!?]")
_NEG_WIN_BEFORE = 6  # 前窗(「不可当」便宜锚 /「禁 」pe_static)
_NEG_WIN_AFTER = 8  # 后窗(「看着便宜」**不可直接当锚** · 否定跟在被否定的词后面是中文常态)


def _neg_before(line: str, at: int) -> bool:
    """at 之前的紧邻窗内有否定词(断句符截断作用域 · 只留最后一个断句符之后的部分)."""
    pre = line[max(0, at - _NEG_WIN_BEFORE) : at]
    brs = list(_PE_STATIC_BREAK_RE.finditer(pre))
    if brs:
        pre = pre[brs[-1].end() :]
    return bool(_PE_STATIC_NEG_TOKEN_RE.search(pre))


def _neg_after(line: str, at: int) -> bool:
    """at 之后的紧邻窗内有否定词(中文里「看着便宜**不可直接当锚**」是常态语序)."""
    post = line[at : at + _NEG_WIN_AFTER]
    br = _PE_STATIC_BREAK_RE.search(post)
    if br:
        post = post[: br.start()]
    return bool(_PE_STATIC_NEG_TOKEN_RE.search(post))


def find_pe_static_misuse(text: str) -> list[str]:
    """纯函数 · 返回 text 里把 pe_static 误当便宜/周期底锚的行(无误用 = 空 list).

    pe_static 与「便宜/周期底/极低估/极低位/价值洼地/甜点/抄底」同行出现 = 疑似误用,
    三层豁免(任一成立即放行):
      ① 行内含显式警示/合规声明词(`_PE_STATIC_GUARD_RE` · 保留原表不删 · 铁律 36.1 禁删清单②);
      ② 便宜词**紧邻前或紧邻后**有否定词(「不可当便宜锚」/「看着便宜**不可直接当锚**」· ISSUE-0816H);
      ③ `pe_static` 本身**紧邻前**有否定词(「禁拿低 pe_static 当便宜锚」/「不拿 pe_static…」)。
         ⚠️ ③ 只看前不看后 —— 后窗就是便宜词所在区,由 ② 负责;两边都看会把
         「pe_static 不高不低,极低估值区间」误放行(实测过)。
    供 postflight(check_pe_static_misuse)+ 归档闸(archive_chain_drafts.py)共用同一判据。

    ⚠️ 本判据**无法区分**的情况(铁律 42.2 · 如实写出分辨率边界):
      「pe_static 极低估 但不建议满仓」—— 后窗有「不」但否定的是仓位不是估值锚,会被放行。
      这是紧邻启发式的固有代价;相比旧词表白名单(全仓真扫 46 命中里 33 条是正确否定式)仍是净改善。
    """
    hits: list[str] = []
    for line in text.splitlines():
        if "pe_static" not in line:
            continue
        if _PE_STATIC_GUARD_RE.search(line):
            continue
        for m in _PE_STATIC_CHEAP_RE.finditer(line):
            # 便宜词前/后紧邻否定 · 或 pe_static 这个 token 前紧邻否定(「禁拿低 pe_static 当便宜锚」)
            if (
                _neg_before(line, m.start(1))
                or _neg_after(line, m.end(1))
                or _neg_before(line, m.start())
            ):
                continue
            hits.append(line.strip()[:80])
            break
    return hits


def check_pe_static_misuse(manifest: dict, texts: dict[str, str], msgs: list[str]) -> bool:
    """检查(铁律12 + DEC-080/117 · 2026-06-16 某股 XXXXXX 事故治本)· pe_static 禁当便宜/周期底锚.

    把动态 PE(峰值盈利年化)误当估值便宜锚(高增长/周期峰最近季暴利→年化 PE 压极低=假便宜)→ FAIL。
    判周期顶/底只看 consensus EPS 路径(逐年下台阶=峰非底),便宜用 pe_ttm + forward。
    manifest.pe_static_anchor_guard=true 启用(默认跳过 · 不误伤他 task)。扫报告 + chain 草稿。
    """
    if not manifest.get("pe_static_anchor_guard"):
        _ok(msgs, "manifest 无 pe_static_anchor_guard · 本检查跳过")
        return True
    hits: list[str] = []
    for name, text in texts.items():
        hits.extend(f"{name}: {h}" for h in find_pe_static_misuse(text))
    if hits:
        _fail(
            msgs,
            f"pe_static 误当便宜/周期底锚 {len(hits)} 处(铁律12/DEC-080-117 · 动态 PE=峰值盈利年化非便宜)"
            f":{hits[:3]} · 改用 pe_ttm + forward consensus EPS 路径判顶底",
        )
        return False
    _ok(msgs, "pe_static 估值锚守护通过(无 'pe_static=便宜/周期底/极低估' 类误用 · 铁律12)")
    return True


def _resolve_placeholders(pattern: str, now_bj: datetime) -> str:
    """{YYYYMMDD} / {YYYY-MM} / {YYYY-QX} 三种占位 —— 后两种为 KB 月度/季度落点而加(#209)"""
    q = (now_bj.month - 1) // 3 + 1
    return (
        pattern.replace("{YYYYMMDD}", now_bj.strftime("%Y%m%d"))
        .replace("{YYYY-MM}", now_bj.strftime("%Y-%m"))
        .replace("{YYYY-QX}", f"{now_bj.year}-Q{q}")
    )


def _is_month_end_slot(now_bj: datetime) -> bool:
    """月末档 = **当月最后一个周日**(与 ops_digest._last_sunday_of 同一判据 · R15-1)

    ⚠️ 旧判据「月末那天正好是周日」2026 全年只触发 1 次(仅 05-31)—— 那不是「偶尔漏一个月」,
    是**月度迭代一年只做一次**。这里必须与已订正的那条同源,否则本闸一年只响一次。
    """
    if now_bj.weekday() != 6:  # 6 = Sunday
        return False
    return (now_bj + timedelta(days=7)).month != now_bj.month


def check_month_end_outputs(manifest: dict, msgs: list[str]) -> bool:
    """检查 11 · **月末档专属产物**(`pending_work#209` 治本 · 2026-08-29)

    ## 为什么非用「闸」不可

    KB 三落点(月度归因 / 能力圈演化 / 季度复盘)**至今零文件**,而落点要求已经写过两轮
    spec 文本:DEC-145 F4b 的 reachability 登记写在 INSTRUCTIONS §119、08-17 又补了一条
    「三落点必写文件」。**两轮都失败了** —— `monthly-attribution/` 与 `quarterly-attribution/`
    只有 README,`competence_circle/evolution.md` 停在 06-10 的种子标题。

    ⇒ 铁律 43.2:一个动作若「高频 + 低注意力 + 零机器面」,漏是必然的,**再加一条纪律
    只是把责任转移给下一个人**。这一格就是那个机器面:**月末档跑完而文件没写 ⇒ 自报不了 PASS**。

    ⚠️ **不是月末档一律跳过**(非月末周不该被它拖红)。
    ⚠️ `must_contain` 那半不可省:`evolution.md` 是**追加**式落点,文件一直存在 ⇒
    只查 glob 会恒真,必须查「本月那一节在不在」。
    """
    entries = manifest.get("month_end_output_globs") or []
    contents = manifest.get("month_end_required_content") or []
    if not entries and not contents:
        _ok(msgs, "manifest 无月末档产物要求 · 本检查跳过")
        return True
    now_bj = datetime.now(_CN_TZ).replace(tzinfo=None)
    if not _is_month_end_slot(now_bj):
        _ok(msgs, f"非月末档({now_bj:%Y-%m-%d})· 月末产物检查跳过")
        return True

    passed = True
    for pattern in entries:
        resolved = _resolve_placeholders(str(pattern), now_bj)
        if not list(ROOT.glob(resolved)):
            _fail(msgs, f"月末档产物缺失:{resolved} —— KB 落点「写进卡里」不算落地")
            passed = False
        else:
            _ok(msgs, f"月末档产物就位:{resolved}")
    for item in contents:
        try:
            rel, needle = str(item[0]), _resolve_placeholders(str(item[1]), now_bj)
        except (IndexError, TypeError):
            _fail(msgs, f"month_end_required_content 条目格式错:{item!r}(要 [路径, 必含文本])")
            passed = False
            continue
        f = ROOT / _resolve_placeholders(rel, now_bj)
        body = f.read_text(encoding="utf-8") if f.exists() else ""
        if needle not in body:
            _fail(
                msgs,
                f"月末档落点未追加本月段:{rel} 里找不到 {needle!r} —— "
                "该文件是追加式落点,**只查存在会恒真**",
            )
            passed = False
        else:
            _ok(msgs, f"月末档落点已追加:{rel} 含 {needle!r}")
    return passed


def check_output_globs(manifest: dict, msgs: list[str]) -> bool:
    """检查 5 · 必需产物存在且新鲜({YYYYMMDD} 占位 · fresh_within_hours 防拿旧文件充数)."""
    globs = [str(g) for g in manifest.get("required_output_globs", [])]
    if not globs:
        _ok(msgs, "manifest 无 required_output_globs · 本检查跳过")
        return True
    now = (
        datetime.now()
    )  # 机器本地 · 与 datetime.fromtimestamp(mtime) 同口径(勿改北京 · 否则差 +2h)
    now_bj = datetime.now(_CN_TZ).replace(tzinfo=None)  # 北京 · 仅供 {YYYYMMDD} 占位(DEC-157)
    fresh_hours = float(manifest.get("fresh_within_hours", 24))

    def _fresh(matches: list[Path]) -> list[Path]:
        return [
            p
            for p in matches
            if (now - datetime.fromtimestamp(p.stat().st_mtime)).total_seconds()
            <= fresh_hours * 3600
        ]

    passed = True
    for pattern in globs:
        resolved = _resolve_placeholders(pattern, now_bj)
        fresh = _fresh(list(ROOT.glob(resolved)))
        if not fresh:
            # ⚠️ B2(DEC-142)· settle 已删:host 权威读无 mtime 滞后;沙箱滞后走 §17.5 Read 回读收尾
            _fail(msgs, f"产物缺失:{resolved}({fresh_hours:.0f}h 内新鲜 0)")
            passed = False
        else:
            _ok(msgs, f"产物就位:{resolved}({len(fresh)} 个新鲜文件)")
    return passed


# DEC-158 B4(2026-07-04)· fired 必处置硬闸:trigger_ledger 当日 fired 未处置的 code ·
# evening/endgame 报告必须逐个给处置行(升级/放弃+理由/重新武装)· 治双环 06-24 两次真 fire
# 真送达 · evening 处置段 0 提及 · 21 天决策断档。沙箱连不上 PG → 读调度侧快照文件
# (trigger_scan 每 5min + lifecycle 16:20 + manage_trigger dispose 后即刷)。
_FIRED_SNAPSHOT = ROOT / "var" / "outputs" / "trigger_fired_undisposed.json"


def check_fired_disposition(
    manifest: dict, report: str, msgs: list[str], calls_path: Path | None = None
) -> bool:
    """检查 9 · fired 必处置(manifest.fired_disposition_check=true 时 · DEC-158 B4).

    快照里每个 fired 未处置 code 必须出现在报告正文(处置行)· 缺 = FAIL。
    快照缺失/非今日 → 跳过(调度侧未跑 = watchdog 域 · 不误伤;诚实边界:只核
    「code 是否被提及」· 处置质量仍靠 LLM +用户)。

    ⚠️ DEC-160 加严(2026-07-05 · 审计 P3-③)· calls 桥粗粒度护栏(A11 同款):
    报告提及 code 只是文字 · 真销账 = manage_trigger dispose(trigger_ledger.mark_disposed
    唯一写路径 · 升级 conditional_buy/重新武装后旧 fired 行仍须 dispose)。calls 桥可用且
    有窗口内 fired 待处置时,全日零 manage_trigger 调用 → FAIL(嘴上处置);calls 缺失/
    不可读 → 退回仅提及检查(host 遥测/旧调用向后兼容 · 零误杀)。
    """
    if not manifest.get("fired_disposition_check"):
        _ok(msgs, "manifest 无 fired_disposition_check · 本检查跳过")
        return True
    if not _FIRED_SNAPSHOT.exists():
        _ok(msgs, "fired 快照缺失(调度侧未产出)· 本检查跳过(watchdog 域)")
        return True
    try:
        snap = json.loads(_FIRED_SNAPSHOT.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        _fail(msgs, f"fired 快照读取失败:{e}")
        return False
    items = snap.get("items", [])
    # 施工单 B4 原文 =「当日 fired」硬闸 · 默认窗 3 天(盖 evening 07:30 看昨日盘中 fire 的边界)·
    # 更早的存量 fired(0090 回灌 45 条历史债)走 B6 >7 天升级告警卡 + 周度清算 · 不在每晚硬闸内。
    # fired_at 缺失的异常项保守保留(必须被处置 · 不因数据缺位漏闸)。
    window_days = int(manifest.get("fired_disposition_window_days", 3))
    cutoff_date = (datetime.now(_CN_TZ) - timedelta(days=window_days)).date().isoformat()
    items = [
        it for it in items if not it.get("fired_at") or str(it["fired_at"])[:10] >= cutoff_date
    ]
    if not items:
        _ok(msgs, f"无 {window_days} 天内 fired 未处置触发器 · 通过(存量债走 B6 告警/周度)")
        return True
    missing = [
        f"{it.get('code')}(trigger_id={it.get('trigger_id')} · fired@{it.get('fired_at')})"
        for it in items
        if str(it.get("code") or "") not in report
    ]
    if missing:
        _fail(
            msgs,
            f"fired 必处置(B4):{len(missing)} 个已触发未处置 code 在报告零提及:{missing[:5]}"
            " · 逐个给处置行(升级 conditional_buy / 放弃+理由 / 重新武装)+ manage_trigger"
            " dispose 落台账后重跑",
        )
        return False
    # DEC-160 · calls 桥粗粒度护栏:有 fired 待处置 + calls 可读 + 全日零 manage_trigger = 嘴上处置
    if calls_path is not None:
        called: set[str] = set()
        bridge_ok = False
        with contextlib.suppress(Exception):
            _bridge_calls, _fmt_errs = _load_calls(calls_path)  # FIX-7a 返 tuple · 格式病此处不拦
            called = set(_bridge_calls)
            bridge_ok = True
        if bridge_ok and not any("manage_trigger" in c for c in called):
            _fail(
                msgs,
                f"fired 必处置(B4 · DEC-160):{len(items)} 个 fired 在报告有提及,但当日"
                " calls 清单零 manage_trigger 调用 = 文字处置未落台账"
                "(真销账必须 manage_trigger dispose · 升级/重新武装后旧 fired 行同样要 dispose)"
                " · 补调后重跑",
            )
            return False
    _ok(msgs, f"fired 必处置全覆盖({len(items)} 个已触发触发器报告均有处置行)")
    return True


_WATCH_ADD_PHRASE = re.compile(r"建议(?:加入|纳入)[^\n。;;,,]{0,8}(?:候选池|观察池)")


_WEBSEARCH_CITE_RE = re.compile(r"\[WebSearch[^\]]*\]")
#: 行内代码(反引号)里是格式示例 / 规则原文,不是引用也不是断言
_INLINE_CODE_RE = re.compile(r"`[^`\n]*`")


def find_websearch_cites_without_fetch(text: str) -> list[str]:
    """报告里形如 `[WebSearch…]` 的引用,缺 `fetch✓` 标记的那些(纯函数 · 只看格式不看真伪 · 行内代码不算)."""
    bare = _INLINE_CODE_RE.sub("", text or "")
    return [m.group(0) for m in _WEBSEARCH_CITE_RE.finditer(bare) if "fetch✓" not in m.group(0)]


def check_websearch_quotes(manifest: dict, report: str, msgs: list[str]) -> bool:
    """检查 13 · WebSearch 引用必带 `fetch✓`(manifest.websearch_fetch_marker_required=true 时 · `#592`).

    AGENT_IDENTITY §4:被引句必须在 fetch 回来的正文里逐字命中,引用格式
    `[WebSearch@日期 · fetch✓ · “被引句≤20字”]`。本检查**只核格式**(有没有 fetch✓ 标记),
    真伪(逐字命中)机器核不了 —— 但没有标记的引用 = 作者自己都没声称 fetch 过,当场拒。
    🔴 **只扫本次终稿,不扫 extra_scan_globs**(2026-09-17 真扫:链图草稿里是 09-11 立规之前累积的引用,
    扫进来周日深研会被历史引用卡死在 FAIL);行内代码里的格式示例不算。
    """
    if not manifest.get("websearch_fetch_marker_required"):
        _ok(msgs, "manifest 无 websearch_fetch_marker_required · 本检查跳过")
        return True
    bad = [cite[:80] for cite in find_websearch_cites_without_fetch(report)]
    if bad:
        _fail(
            msgs,
            f"WebSearch 引用缺 fetch✓ 标记 {len(bad)} 处(格式 `[WebSearch@日期 · fetch✓ · “被引句≤20字”]` · "
            f"AGENT_IDENTITY §4 · #592):" + " | ".join(bad[:6]),
        )
        return False
    _ok(msgs, "WebSearch 引用格式抽检通过(fetch✓ 标记齐)")
    return True


#: 否定存在句(关于证券宇宙现状的数据类陈述 · DEC-219 §5 / AGENT_IDENTITY §4)
_NEG_EXIST_RE = re.compile(
    r"未上市|无上市载体|零上市载体|无上市标的|零上市标的|无对应上市标的|A ?股无对应标的|A ?股没有(?:对应|上市)"
)
#: 同一行里算「现查回执」的标记(按名找码读口 / 公司档案 / 全市场名称检索 / 联网现查)
_NEG_RECEIPT_RE = re.compile(r"resolve_security|company_profile|名称检索|\[WebSearch")
#: 引号内是在转述别人的断言(订正、复盘里常见),不是本报告的断言
_QUOTED_RE = re.compile(r"「[^」]*」|“[^”]*”")


def find_unreceipted_negative_existence(text: str) -> list[str]:
    """无现查回执的否定存在句(纯函数 · 行内有回执标记即放行 · 引号 / 行内代码里的转述与讲规则的元句不算)."""
    out: list[str] = []
    for line in _INLINE_CODE_RE.sub("", text or "").splitlines():
        if "否定存在句" in line or _NEG_RECEIPT_RE.search(line):
            continue
        for sent in re.split(r"[。;;]", line):
            if _NEG_EXIST_RE.search(_QUOTED_RE.sub("", sent)):
                out.append(sent.strip()[:120])
    return out


def check_negative_existence_receipts(manifest: dict, report: str, msgs: list[str]) -> bool:
    """检查 14 · 否定存在句必带现查回执(manifest.negative_existence_receipt_required=true 时 · `#596`).

    「X 未上市 / A 股无上市载体 / 该环零上市标的」是关于证券宇宙现状的**数据类陈述**(可现查 · 有唯一真值 ·
    会变),不是推理句。2026-09-11 研判场写「长鑫未上市」而 XXXXXX 07-27 已上市 —— 那句话没有任何回执。
    本检查只核**有没有回执标记**(`resolve_security` / `company_profile` / 名称检索 / `[WebSearch`),不核真伪;
    只扫本次终稿(同检查 13 · 链图草稿里的历史断言不在本次作者的责任面上)。
    """
    if not manifest.get("negative_existence_receipt_required"):
        _ok(msgs, "manifest 无 negative_existence_receipt_required · 本检查跳过")
        return True
    bad = find_unreceipted_negative_existence(report)
    if bad:
        _fail(
            msgs,
            f"否定存在句缺现查回执 {len(bad)} 处(先调 `resolve_security(name)` 并在同一行引回执 · "
            f"AGENT_IDENTITY §4 · DEC-219 §5 · #596):" + " | ".join(bad[:6]),
        )
        return False
    _ok(msgs, "否定存在句回执抽检通过")
    return True


# ── 2026-09-18 · 终稿层质量六项(治「分段文件里有、终稿没继承」与「靠记性的自检表」)────────
# 病(09-17 庭日五份终稿只读审):研判场终稿 Citations 只到 2 类(分链文件四条 `[HIST]` 终稿零条)·
# 庭终稿四类 0 条 · pm 槽零置信度无独立证伪 · 血缘八行自检表四份全缺 · 研判场交庭四条庭两条零回应 ·
# 哨兵仪表盘段零字提及。每一条 spec 都早写着,**而没有任何检查器看这四份终稿**(四任务无 manifest)。
# 铁律 43.2:靠人记得 = 必漏 ⇒ 给它们机器面;铁律 38⑤:每项都配「真犯案形态」反向用例。
_CITATION_CLASS_RE: dict[str, re.Pattern[str]] = {
    # PG-first:`[PG:<表>@…]` 与 `[MCP:…]` 同一类(AGENT_IDENTITY §4)
    "MCP": re.compile(r"\[(?:MCP|PG)[:\]@]"),
    "WebSearch": re.compile(r"\[WebSearch[^\]]*\]"),
    "KB": re.compile(r"\[KB[:\]]"),
    "HIST": re.compile(r"\[(?:HIST|Decision)[:\]]"),
}
_NO_CITE_TOKEN = "无可引"

# ── A1 · Citations 真伪(用户2026-09-28 拍板 · 与 `record_decision` 闸门 8b **同一把尺**)──────────────
# 病(9 月月审 Item 2):KB 类是真 knowledge-base 路径仅 2/11(skill 名 / `_shared` spec / 证据包冒 KB 8/11)·
# HIST 类是真 `decisions.<id>` 9/12(报告冒 HIST)· 归档 157 份报告 `[KB:]` 非空 60 条里 36 条机器不可解析。
# 原检查 15 只认「有没有 `[KB:` 标签」⇒ `[KB:limit-move-comprehensive …]` 这种 skill 名照样算 KB 类到齐。
# 现:检查 15 里 KB 标签必须解析到 knowledge-base/ 下**存在的文件**、HIST 标签必须是 decision_id 形
# (沙箱连不上库 ⇒ 只核形 · 存在性由写口闸门 8b 连库核)。本文件纯 stdlib 不能 import 写口 ⇒ 两份实现,
# `tests/unit/test_a1_citation_truth.py` 用同一组夹具对拍两边判定,改一边另一边必须跟。
# ⚠️ 检查 4(`check_kb_citations` · 死链探针)不动:它答「引的路径是不是编的」,DEC-142 的散文斜杠 /
#    短名前缀容忍照旧;检查 15 答「标成 KB 的是不是 KB」—— 两个问题,两把尺。
_A1_KB_PREFIX = "knowledge-base/"
_A1_KB_PATH_TOKEN_RE = re.compile(r"[\w\-.]+(?:/[\w\-.]+)+|[\w\-.]*[\w\-]\.(?:md|ya?ml)")
_A1_KB_EXT_TAIL_RE = re.compile(r"\.(?:md|ya?ml)(?=[^/]*$)")
_A1_CITE_QUOTES = "`'\"「」『』“”‘’"
_A1_HIST_ID = r"[0-9a-fA-F]{8}[0-9a-fA-F\-]*"
_A1_HIST_OPENER_RE = re.compile(
    r"^[\[【]\s*(?:HIST|Decision|historical_decision)\s*[:：\]】]\s*", re.IGNORECASE
)
_A1_HIST_PREFIX_RE = re.compile(
    r"^(?:decisions?\s*[.:：]\s*|decision_id\s*[=:：]\s*)", re.IGNORECASE
)
_A1_HIST_HEAD_RE = re.compile(rf"^({_A1_HIST_ID})")
_A1_HIST_EXPLICIT_RE = re.compile(
    rf"(?:decisions?\.|decision_id\s*[=:：]\s*)({_A1_HIST_ID})", re.IGNORECASE
)
_A1_HIST_BARE_RE = re.compile(rf"(?<![0-9A-Za-z])({_A1_HIST_ID})")
_A1_UUID_FULL_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
#: 报告里的 KB / HIST 标签(`[KB:…]` 取括号内;`[KB] …` 取到行尾 / 下一个 `[` / `;`)
_A1_KB_TAG_RE = re.compile(r"\[KB:([^\]\n]*)\]|\[KB\]\s*([^\n\[;]*)")
_A1_HIST_TAG_RE = re.compile(
    r"\[(?:HIST|Decision):([^\]\n]*)\]|\[(?:HIST|Decision)\]\s*([^\n\[;]*)"
)


def _a1_listdir(d: Path, cache: dict[str, frozenset[str]]) -> frozenset[str]:
    """目录清单(精确大小写:Windows 的 is_file 不分大小写,与 git 不同 ⇒ 按名字比,不按 exists 比)."""
    k = str(d)
    if k not in cache:
        try:
            cache[k] = frozenset(os.listdir(d))
        except OSError:
            cache[k] = frozenset()
    return cache[k]


def _a1_kb_resolve(rel: str, kb_root: Path, cache: dict[str, frozenset[str]]) -> str:
    """相对 knowledge-base/ 的路径 → file / dir / missing / unsafe(逐段精确大小写 · 末段容 `.md` 补全)."""
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        return "unsafe"
    cur = kb_root
    for i, part in enumerate(parts):
        names = _a1_listdir(cur, cache)
        if part not in names:
            if i == len(parts) - 1 and f"{part}.md" in names and (cur / f"{part}.md").is_file():
                return "file"
            return "missing"
        cur = cur / part
    if cur.is_file():
        return "file"
    return "dir" if cur.is_dir() else "missing"


def kb_citation_verdict(span: str, kb_root: Path | None = None) -> tuple[str, list[str]]:
    """A1 · 一条 KB 引用的真伪 · 返 (ok / waiver / bad, 问题清单) —— 判据与写口 `kb_citation_verdict` 逐条相同.

    含「无可引」⇒ waiver;KB 形 token = 带 `knowledge-base/` 前缀或首段精确等于 knowledge-base/ 下真实条目;
    零个 KB 形 token ⇒ bad(skill 名 / `_shared/…` / 证据包 / `docs/…`);每个 KB 形 token 必须是存在的**文件**。
    """
    root = kb_root or KB_ROOT
    s = str(span).strip().strip(_A1_CITE_QUOTES)
    if _NO_CITE_TOKEN in s:
        return "waiver", []
    cache: dict[str, frozenset[str]] = {}
    top = _a1_listdir(root, cache)
    kb_tokens: list[str] = []
    for m in _A1_KB_PATH_TOKEN_RE.finditer(s.replace("\\", "/")):
        tok = m.group(0)
        ext = _A1_KB_EXT_TAIL_RE.search(tok)
        if ext:
            tok = tok[: ext.end()]
        tok = tok.rstrip("./")
        if _A1_KB_PREFIX in tok:
            rel = tok.split(_A1_KB_PREFIX, 1)[1]
        elif tok.split("/", 1)[0] in top:
            rel = tok
        else:
            continue
        if rel and rel not in kb_tokens:
            kb_tokens.append(rel)
    head = s if len(s) <= 60 else s[:57] + "…"
    if not kb_tokens:
        return "bad", [
            f"`{head}` → 不是 knowledge-base/ 下的文件(skill / _shared / 证据包 / docs 都不是 KB;"
            f"缩写路径要写全,如 `industry-supply-chain/<方向>/chain.md`)"
        ]
    problems: list[str] = []
    for rel in kb_tokens:
        state = _a1_kb_resolve(rel, root, cache)
        if state != "file":
            why = {"dir": "是目录不是文件", "missing": "不存在", "unsafe": "路径不合法"}[state]
            problems.append(f"`knowledge-base/{rel}` → {why}")
    return ("bad", problems) if problems else ("ok", [])


def hist_citation_shape(span: str) -> str:
    """A1 · 一条 HIST 引用的形 · 返 ok / waiver / bad(沙箱不连库 ⇒ 只核「有没有 decision_id 形 token」).

    与写口 `hist_citation_tokens` 同一套取法:开头 id(可带 `[HIST:` / `decisions.` / `decision_id=`)·
    任意位置 `decisions.<id>` · 其余位置含 a-f 字母(或完整 UUID)的散落 hex —— 任一存在即 ok。
    """
    s = str(span).strip().strip(_A1_CITE_QUOTES)
    if _NO_CITE_TOKEN in s:
        return "waiver"
    body = _A1_HIST_PREFIX_RE.sub("", _A1_HIST_OPENER_RE.sub("", s, count=1), count=1)

    def _lettered(t: str) -> bool:
        return any(c in "abcdef" for c in t.lower()[:8]) or bool(_A1_UUID_FULL_RE.match(t.lower()))

    found = bool(_A1_HIST_HEAD_RE.match(body)) or bool(_A1_HIST_EXPLICIT_RE.search(s))
    found = found or any(_lettered(t) for t in _A1_HIST_BARE_RE.findall(s))
    return "ok" if found else "bad"


def _a1_tag_spans(regex: re.Pattern[str], body: str) -> list[str]:
    return [(a or b).strip() for a, b in regex.findall(body) if (a or b).strip()]


def _citation_waiver_lines(report: str, cls: str) -> list[str]:
    """显式豁免行:同一行含类名 + 「无可引」+ 原因(≥6 字)."""
    out: list[str] = []
    for ln in report.splitlines():
        if _NO_CITE_TOKEN in ln and cls.lower() in ln.lower():
            tail = ln.split(_NO_CITE_TOKEN, 1)[1]
            if len(re.sub(r"[\s·:：,,。.、()()\-—]+", "", tail)) >= 6:
                out.append(ln.strip()[:80])
    return out


def check_citation_classes(manifest: dict, report: str, msgs: list[str]) -> bool:
    """检查 15 · Citations 四类里 ≥1 类有真标签,或显式「无可引 + 原因」(manifest.citation_classes_required 列参与计数的类).

    🔴 口径变更日期 2026-10-14 · DEC-287 E-2(哲学 2 数量格改内容门):原「四类各 ≥1」退役 —— 引用只要求数据类陈述带源,
    与 `record_decision` 闸门 8「≥1 条任一类」同一把尺;manifest 里的类列表现在是**计数面**不是**必齐面**。
    A1(2026-09-28)不动:KB / HIST 两类只数**真**标签 —— `[KB:…]` 须解析到 knowledge-base/ 下存在的文件、
    `[HIST:…]` 须带 decision_id 形 token;冒名标签(skill 名 / `_shared` / 证据包 / 报告引用)逐条列出并判 FAIL,
    判据与闸门 8b 同一把尺(`kb_citation_verdict` / `hist_citation_shape`)。
    """
    need = manifest.get("citation_classes_required")
    if not need:
        _ok(msgs, "manifest 无 citation_classes_required · 本检查跳过")
        return True
    body = _INLINE_CODE_RE.sub("", report)  # 反引号里是格式示例,不算引用
    missing: list[str] = []
    hit: list[str] = []
    impostors: list[str] = []
    for cls in need:
        pat = _CITATION_CLASS_RE.get(cls)
        if pat is None:
            _fail(
                msgs,
                f"manifest citation_classes_required 含未知类 {cls!r}(合法:{sorted(_CITATION_CLASS_RE)})",
            )
            return False
        if cls == "KB":
            verdicts = [(sp, *kb_citation_verdict(sp)) for sp in _a1_tag_spans(_A1_KB_TAG_RE, body)]
            present = any(v == "ok" for _sp, v, _p in verdicts)
            impostors += [f"[KB] {p}" for _sp, v, probs in verdicts if v == "bad" for p in probs]
        elif cls == "HIST":
            spans = _a1_tag_spans(_A1_HIST_TAG_RE, body)
            present = any(hist_citation_shape(sp) == "ok" for sp in spans)
            impostors += [
                f"[HIST] `{sp[:60]}` → 没有 decision_id(报告 / 终稿引用改标 `[FILE:…]`)"
                for sp in spans
                if hist_citation_shape(sp) == "bad"
            ]
        else:
            present = bool(pat.search(body))
        if present:
            hit.append(cls)
            continue
        if _citation_waiver_lines(report, cls):
            continue
        missing.append(cls)
    if impostors:
        _fail(
            msgs,
            f"Citations 冒名 {len(impostors)} 处(A1 · 与 record_decision 闸门 8b 同一把尺):"
            + " | ".join(impostors[:6])
            + " —— `[KB:…]` 只标 knowledge-base/ 下真实文件(前缀可省 · 可带 #锚点 / :L行号 / · 备注);"
            "skill / `_shared` spec 改标 `[SKILL:…]` / `[SPEC:…]`,证据包读数改标 `[PG:evidence_pack…]`;"
            "`[HIST:…]` 只标 `decisions.<id>`,报告 / 终稿引用改标 `[FILE:…]`",
        )
    # 🔴 DEC-287 E-2:只在**一类都没有**(也无豁免)时判缺 —— 数据类陈述带源是内容门,不是四类各凑一条
    none_present = not hit and len(missing) == len(need)
    if none_present:
        _fail(
            msgs,
            f"Citations 四类零条({'/'.join(need)} 一类真标签都没有):数据类陈述同一行要带 `[MCP:…]` / `[PG:…]` / `[KB:…]` / "
            f"`[HIST:decisions.…]` / `[WebSearch…]` 之一,或写「<类名> 该类本轮无可引 · 原因」;分段文件里引了、终稿没继承 = 脱落",
        )
    if impostors or none_present:
        return False
    _ok(
        msgs,
        f"Citations ≥1 类有真标签(命中 {'/'.join(hit) or '—'} · 计数面 {'/'.join(need)} · DEC-287 E-2 内容门 · KB / HIST 为真)",
    )
    return True


_CONFIDENCE_RE = re.compile(r"置信度[^\n\d]{0,14}?(\d{1,2})(?:\s*/\s*10)?")
#: 「证伪」标签 = 行首 ≤10 字内的「证伪…:」(标签后 ≤6 字内要有冒号 / 等号 / 破折号)—— 2026-10-14 内容门把字数线从 50 降到一句后,
#:   中途句「被当日读数正面证伪,议案作废」(09-18 pm 槽形态)原本靠 <50 字挡住,现在要靠「不是标签」挡住
_FALSIFY_LABEL_RE = re.compile(
    r"^[\s#>*\-|·•\d.、()()【】\[\]]*[^\n]{0,10}?证伪[^\n:：=—-]{0,6}[:：=—-]"
)
#: 🔴 口径变更日期 2026-10-14 · DEC-287 E-2:证伪 = ≥1 句(原 ≥50 字数量格退役 · 与 `record_decision.FALSIFICATION_MIN_CHARS` 同口径)
_FIVE_PIECE_FALSIFY_MIN_CHARS = 8
#: 结构化证伪(与写口 `verdict_falsifier` / 预案 `falsifier` 同形)出现在终稿里也算证伪件
#: B.12-7(评审 M-6):只认**真结构**(与写口 `verdict_falsifier` / 预案 `falsifier` 同形的三键),提到字段名不算 ——
#:   price 要 kind + op(close_above / close_below)+ value(数);leader_break 要 leader_code(6 位);cluster_count 要 cluster_key + min_n_up
_STRUCT_FALSIFIER_RE = re.compile(
    r"kind\s*[:=：]\s*['\"]?price['\"]?[^\n]{0,160}?op\s*[:=：]\s*['\"]?close_(?:above|below)['\"]?[^\n]{0,160}?value\s*[:=：]\s*-?\d"
    r"|kind\s*[:=：]\s*['\"]?leader_break['\"]?[^\n]{0,160}?leader_code\s*[:=：]\s*['\"]?\d{6}"
    r"|kind\s*[:=：]\s*['\"]?cluster_count['\"]?[^\n]{0,160}?cluster_key\s*[:=：][^\n]{0,120}?min_n_up\s*[:=：]\s*\d",
    re.IGNORECASE,
)


def _falsification_blocks(report: str) -> list[int]:
    """以「证伪」为标签(行首 14 字内)的段落,返各段非空白字符数(不算含 `证伪` 的中途句)."""
    lines = report.splitlines()
    sizes: list[int] = []
    i = 0
    while i < len(lines):
        if _FALSIFY_LABEL_RE.match(lines[i]):
            j = i
            buf: list[str] = []
            while j < len(lines) and lines[j].strip() and not (j > i and lines[j].startswith("#")):
                buf.append(lines[j])
                j += 1
            sizes.append(len(re.sub(r"\s+", "", "".join(buf))))
            i = j
        i += 1
    return sizes


def check_five_piece_core(manifest: dict, report: str, msgs: list[str]) -> bool:
    """检查 16 · 置信度数字 + 证伪(≥1 句的「证伪」标签块 或 结构化 verdict_falsifier)(manifest.five_piece_core_required).

    🔴 口径变更日期 2026-10-14 · DEC-287 E-2:原「≥50 字证伪块」数量格退役 —— 证伪一句机器可判即合格,与写口闸门 1 同判据。
    """
    if not manifest.get("five_piece_core_required"):
        _ok(msgs, "manifest 无 five_piece_core_required · 本检查跳过")
        return True
    body = _INLINE_CODE_RE.sub("", report)
    conf = [int(m.group(1)) for m in _CONFIDENCE_RE.finditer(body) if 1 <= int(m.group(1)) <= 10]
    blocks = _falsification_blocks(body)
    ok_blocks = [n for n in blocks if n >= _FIVE_PIECE_FALSIFY_MIN_CHARS]
    structured = bool(_STRUCT_FALSIFIER_RE.search(body))
    problems: list[str] = []
    if not conf:
        problems.append("零「置信度 N/10」(卡面禁显 confidence 说的是卡面,终稿论点 / 论据段必须有)")
    if not ok_blocks and not structured:
        problems.append(
            f"无证伪件:既无以「证伪」为标签的 ≥{_FIVE_PIECE_FALSIFY_MIN_CHARS} 字(一句)段落,也无结构化 verdict_falsifier"
            f"(找到 {len(blocks)} 个标签块 · 中途句「被…证伪」不算;09-18 pm 槽形态)"
        )
    if problems:
        _fail(msgs, "五件套核心缺:" + " · ".join(problems))
        return False
    _ok(
        msgs,
        f"五件套核心齐(置信度 {len(conf)} 处 · 证伪块 {len(ok_blocks)} 个 ≥{_FIVE_PIECE_FALSIFY_MIN_CHARS} 字"
        f"{' · 结构化证伪 ✓' if structured else ''} · DEC-287 E-2 内容门)",
    )
    return True


#: `_shared/LINEAGE_CHAIN_SPEC.md` §5 七行(2026-10-14 reductio 行删 · 原八行)—— 每行取一个不会被改写的锚(改 §5 同步改这里 · 配对测试钉数量)
_LINEAGE_ROW_ANCHORS: tuple[str, ...] = (
    "读了上游终稿",
    "跨日 ≥2 confirm",
    "吸筹段票下注写清买点读数",  # DEC-287 E-1(2026-10-14)· 与 LINEAGE §5 第 3 行同批改
    "错措辞走 MCP 真核",
    # 「reductio_warning」行于 2026-10-14用户拍板删(LINEAGE §5 同批删 · 七行)
    "引用上游态度",
    "盘中买入走五行",  # LINEAGE §5 第 6 行(2026-11-23 W6b · DEC-338:夜里不出买单 ⇒ 原「买入侧候选 ⊆ 候选面」改成五行血缘)
    "parent_decision_id",
)


def check_lineage_selfcheck(manifest: dict, report: str, msgs: list[str]) -> bool:
    """检查 17 · LINEAGE §5 七行自检表实填进终稿(manifest.lineage_selfcheck_required)."""
    if not manifest.get("lineage_selfcheck_required"):
        _ok(msgs, "manifest 无 lineage_selfcheck_required · 本检查跳过")
        return True
    filled_lines = [ln for ln in report.splitlines() if _FILLED_ROW_RE.match(ln)]
    missing = [a for a in _LINEAGE_ROW_ANCHORS if not any(a in ln for ln in filled_lines)]
    if missing:
        _fail(
            msgs,
            f"血缘自检表缺 / 未实填 {len(missing)}/{len(_LINEAGE_ROW_ANCHORS)} 行:{missing[:4]}"
            " —— `LINEAGE_CHAIN_SPEC` §5 七行逐项 ✅ / ❌ / N/A 写进过程附录(09-17 四份终稿全缺)",
        )
        return False
    _ok(msgs, f"血缘自检表七行实填齐({len(filled_lines)} 行实填行)")
    return True


def check_required_markers(
    manifest: dict, report: str, msgs: list[str], report_path: Path | None = None
) -> bool:
    """检查 20 · 终稿必含标记(manifest.required_report_markers · 如哨兵「仪表盘」段).

    `required_report_markers_if_match`:{正则: [标记 …]} —— 终稿有一行命中才加核(研判场开了线席 ⇒ `LINE_VIEW:`)·
    `report_markers_empty_needs_reason`:[标记 …] —— 写「<标记> 无」时同一行要跟「· <原因>」。
    `required_report_markers_if_name_contains`:{文件名片段: [标记 …]} —— 只对文件名含该片段的终稿加核
    (作战台两场的终稿都要带「盘面对照」节 · 键 `-final` 两场的文件名都含;来历:2026-10-26 夜研判场每晚找作战台终稿里那一节,
    而终稿六节从没带过它 ⇒ 10-21 / 10-22 / 10-26 记 `AM_ABSENT`)。
    """
    need = list(manifest.get("required_report_markers") or [])
    name = report_path.name if report_path is not None else ""
    for frag, extra in (manifest.get("required_report_markers_if_name_contains") or {}).items():
        if frag and frag in name:
            need += [str(m) for m in extra]
    # 2026-11-12 · `required_report_markers_if_match`:{正则: [标记 …]} —— 终稿里有一行命中正则才加核
    #   (研判场:`LINE_SEATS:` 那行列了线席 ⇒ 必有 `LINE_VIEW:`;当晚一条线席都没开 ⇒ 不要求线判断)
    for pat, extra in (manifest.get("required_report_markers_if_match") or {}).items():
        if pat and re.search(pat, report, re.M):
            need += [str(m) for m in extra]
    if not need:
        _ok(msgs, "manifest 无 required_report_markers · 本检查跳过")
        return True
    missing = [m for m in need if m not in report]
    if missing:
        _fail(msgs, f"终稿缺必含标记 {missing}(spec 要求的段落零字提及 = 没做或没写)")
        return False
    # 2026-11-12 · `report_markers_empty_needs_reason`:标记后写「无」时同一行须跟「· <原因>」(0 条也要说为什么)
    bare = [
        m
        for m in (manifest.get("report_markers_empty_needs_reason") or [])
        if any(
            mm and not re.match(r"[ `*]*[·:—-][ `*]*\S{2,}", mm.group(1))
            # 「无」后面紧跟分隔符 / 行尾才算「0 条」(「无人机」这类线名不算)
            for mm in re.finditer(rf"{re.escape(str(m))}[ `*]*无((?=[ `*·:—-]|$).*)$", report, re.M)
        )
    ]
    if bare:
        _fail(msgs, f"标记 {bare} 写了「无」却没跟「· <一句为什么>」(0 条也要写原因)")
        return False
    _ok(msgs, f"必含标记齐({len(need)} 个)")
    return True


_ASHARE_CODE_RE = re.compile(r"(?<!\d)(?:00\d|30[01]|60\d|68\d|92\d)\d{3}(?!\d)")
_REPORT_DATE_RE = re.compile(r"(\d{8})")


def _report_ymd(report_path: Path | None) -> str | None:
    if report_path is None:
        return None
    m = _REPORT_DATE_RE.search(report_path.name)
    return m.group(1) if m else None


def _find_final(task: str, ymd: str) -> Path | None:
    """上游终稿:根目录优先,其次 archived/<YYYY-MM>/(推送器归档后的位置)."""
    root = ROOT / "var" / "cowork_outputs"
    cands = [
        root / f"{task}-{ymd}-final.md",
        root / "archived" / f"{ymd[:4]}-{ymd[4:6]}" / f"{task}-{ymd}-final.md",
    ]
    return next((c for c in cands if c.exists()), None)


def _handoff_codes(upstream: str, markers: list[str]) -> set[str]:
    """标记行本身的代码 + 标记为标题时其下到下一标题为止的代码."""
    codes: set[str] = set()
    lines = upstream.splitlines()
    for i, ln in enumerate(lines):
        if not any(mk in ln for mk in markers):
            continue
        codes.update(_ASHARE_CODE_RE.findall(ln))
        if ln.lstrip().startswith("#"):
            for nxt in lines[i + 1 :]:
                if nxt.lstrip().startswith("#"):
                    break
                codes.update(_ASHARE_CODE_RE.findall(nxt))
    return codes


def check_upstream_handoff_echo(
    manifest: dict, report: str, msgs: list[str], report_path: Path | None = None
) -> bool:
    """检查 18 · 上游终稿标记段点名的每只票,本终稿必须提及(manifest.upstream_handoff_echo)."""
    cfg = manifest.get("upstream_handoff_echo")
    if not cfg:
        _ok(msgs, "manifest 无 upstream_handoff_echo · 本检查跳过")
        return True
    ymd = _report_ymd(report_path)
    if not ymd:
        _ok(msgs, "终稿文件名无日期 · 上游交庭回执检查跳过")
        return True
    up = _find_final(str(cfg.get("task")), ymd)
    if up is None:
        _ok(msgs, f"上游终稿 {cfg.get('task')}-{ymd}-final.md 不在 · 跳过(上游缺席归开场守卫)")
        return True
    codes = _handoff_codes(up.read_text(encoding="utf-8"), list(cfg.get("markers") or ["交庭"]))
    if not codes:
        _ok(msgs, "上游标记段无票 · 通过")
        return True
    missing = sorted(c for c in codes if c not in report)
    if missing:
        _fail(
            msgs,
            f"上游 `{cfg.get('task')}` 交庭 {len(codes)} 只,本终稿零提及 {len(missing)} 只:{missing[:6]}"
            " —— 每只至少一行回执(采纳 / 不采纳一句 / unknown),09-17 XXXXXX / 688300 形态",
        )
        return False
    _ok(msgs, f"上游交庭 {len(codes)} 只本终稿全部回执")
    return True


def check_pending_rulings_echo(
    manifest: dict, report: str, msgs: list[str], report_path: Path | None = None
) -> bool:
    """检查 19 · 庭必办队列(20:14 桥文件)每只票本终稿必须提及(manifest.pending_rulings_echo_required).

    🔴 DEC-327 A-4(2026-11-05用户拍板(略)):`verdict_falsified`(庭的观察 / 否被证伪)不再逐只核提及 ——
    有这类行时改核终稿 `## 上行证伪汇总` 一节:① 这批有没有共同的错法 ② 有没有哪只今天仍值得买,两问都得有字。
    """
    if not manifest.get("pending_rulings_echo_required"):
        _ok(msgs, "manifest 无 pending_rulings_echo_required · 本检查跳过")
        return True
    ymd = _report_ymd(report_path)
    if not ymd:
        _ok(msgs, "终稿文件名无日期 · 庭必办回执检查跳过")
        return True
    snap = ROOT / "var" / "outputs" / f"pending_rulings-{ymd}.json"
    if not snap.exists():
        _ok(msgs, f"庭必办桥 {snap.name} 缺(20:14 job 未产)· 本检查跳过(watchdog 域)")
        return True
    try:
        items = json.loads(snap.read_text(encoding="utf-8")).get("items", [])
    except (OSError, json.JSONDecodeError) as e:
        _fail(msgs, f"庭必办桥读取失败:{e}")
        return False
    if not items:
        _ok(msgs, "庭必办队列空 · 通过")
        return True
    # 码为空的是桥上的 SQL_ERROR 行(读失败标记)· 不算一只命中
    falsified = [
        it
        for it in items
        if it.get("check_key") == "verdict_falsified" and str(it.get("code") or "")
    ]
    items = [it for it in items if it.get("check_key") != "verdict_falsified"]
    digest_ok = True
    if falsified:
        why = _upside_digest_problem(report)
        if why:
            _fail(
                msgs,
                f"证伪命中 {len(falsified)} 只(verdict_falsified)但终稿{why} —— DEC-327 A-4:"
                "写一节 `## 上行证伪汇总`,① 这批有没有共同的错法 ② 有没有哪只今天仍值得买(没有写「无」)",
            )
            digest_ok = False
        else:
            _ok(msgs, f"证伪命中 {len(falsified)} 只 · 终稿「上行证伪汇总」两问已答")
    if not items:
        return digest_ok
    missing = [
        f"{it.get('code')}({it.get('check_key')})"
        for it in items
        if str(it.get("code") or "") not in report
    ]
    if missing:
        _fail(
            msgs,
            f"庭必办 {len(items)} 行,本终稿零提及 {len(missing)} 行:{missing[:6]}"
            " —— 每行必答终态(改写 / 维持写 note / court_dispose / supersede),09-17 XXXXXX 复位第 7 次仍未成交零字",
        )
        return False
    _ok(msgs, f"庭必办 {len(items)} 行本终稿全部提及")
    return digest_ok


#: DEC-327 A-4 · 终稿「上行证伪汇总」节的标题与两问标记
UPSIDE_DIGEST_HEAD = "上行证伪汇总"
#: 两问原文(只抄问句不算答 · 长的在前,先剥整句)
_UPSIDE_DIGEST_QUESTIONS = (
    "这批有没有共同的错法",
    "有没有共同的错法",
    "有没有哪只今天仍值得买",
    "哪只今天仍值得买",
)


def _upside_digest_problem(report: str) -> str | None:
    """纯函数:终稿 `## 上行证伪汇总` 节缺 / 两问没答 ⇒ 一句说哪里不对;齐了 ⇒ None.

    两问按 ① / ② 两个标记认(spec 例句同款),标记后要有字 —— 只核「答了」,不核答得对不对。
    """
    lines = report.splitlines()
    start = next(
        (
            i
            for i, ln in enumerate(lines)
            if ln.lstrip().startswith("#") and UPSIDE_DIGEST_HEAD in ln
        ),
        None,
    )
    if start is None:
        return f"没有 `## {UPSIDE_DIGEST_HEAD}` 节"
    body: list[str] = []
    for ln in lines[start + 1 :]:
        if ln.lstrip().startswith("#") and not ln.lstrip().startswith("###"):
            break
        body.append(ln)
    text = "\n".join(body)
    for mark, q in (("①", "共同的错法"), ("②", "今天仍值得买")):
        k = text.find(mark)
        tail = text[k + 1 :].split("②")[0].split("\n\n")[0] if k >= 0 else ""
        # 只抄了问句不算答(两问原文剥掉后再看有没有字)
        for qtxt in _UPSIDE_DIGEST_QUESTIONS:
            tail = tail.replace(qtxt, "")
        if not re.sub(r"[\s:：·\-—*??]", "", tail):
            return f"「{UPSIDE_DIGEST_HEAD}」节 {mark}({q})没答"
    return None


def check_court_face_coverage(
    manifest: dict, msgs: list[str], report: str, report_path: Path | None = None
) -> bool:
    """检查 20 · 庭候选面必答覆盖(manifest.court_face_coverage_required ·用户2026-10-12 拍板 · DEC-285 ⑨).

    10-11 夜庭 12 只簇上桌成员无决策、终稿与分段无落选行,收工 postflight 却 PASS,
    次晨 08:50 夜链状态卡才报「必答未答 12」—— 庭早已收工。判据与 08:50 那一核同一份
    (`src.fetch.court_face_check.postflight_coverage` · 不抄第二份);正在写的终稿草稿当终稿读。
    只要求「答」(票卡判断栏或终稿答复行 · 旧夜的决策行照认),不裁买;判不出 / 非开庭夜 / 读口不可用 ⇒ 如实写明、不拦。
    """
    if not manifest.get("court_face_coverage_required"):
        _ok(msgs, "manifest 无 court_face_coverage_required · 本检查跳过")
        return True
    ymd = _report_ymd(report_path)
    if not ymd:
        _ok(msgs, "终稿文件名无日期 · 必答覆盖检查跳过")
        return True
    try:
        court_d = datetime.strptime(ymd, "%Y%m%d").date()
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from src.fetch.court_face_check import postflight_coverage

        res = postflight_coverage(court_d, report)
    except Exception as e:  # noqa: BLE001 · 读口不可用如实写「未核」,不冒充通过也不误杀
        _ok(
            msgs,
            f"必答覆盖未核(读口不可用 {type(e).__name__}: {str(e)[:80]})· 08:50 夜链状态卡兜底",
        )
        return True
    missing = res.get("missing") or {}
    if res.get("status") in ("skip", "unchecked") and not missing:
        _ok(
            msgs,
            f"必答覆盖{'跳过' if res.get('status') == 'skip' else '未核'}:{res.get('why') or '—'}",
        )
        return True
    if missing:
        names = res.get("names") or {}
        lst = [
            f"{c} {names.get(c, '')}〔{'/'.join(v)}〕".strip() for c, v in sorted(missing.items())
        ]
        _fail(
            msgs,
            f"候选面必答未答 {len(missing)} 只(没有票卡判断栏 · 终稿与 segB / segC 也没有答复行):{lst[:12]}"
            " —— 逐只作答:写票卡判断栏 `record_card_judgement(kind='stock', …)`(一句带来源的论点 + 机器可判的论点死线),"
            "或在终稿 / segB 写一行答复(行内带 6 位码 + 「不裁 / 落选 / 不动 / 顺延 / 不进庭」之一 + 理由 · "
            "例 `<码> <名> · 不裁买卖 · 票卡:… · 死线 … · 硬事实 …`)后重跑;庭不对候选票用 record_decision 落买 / 观察 / 否(DEC-338 · 写口会拒)",
        )
        return False
    _ok(msgs, "候选面必答全部有答(票卡判断栏或终稿答复行)")
    return True


def check_court_final_db_consistency(
    manifest: dict, msgs: list[str], report: str, report_path: Path | None = None
) -> bool:
    """检查 21 · 庭终稿写的段位 / 兑现依据 = 写口落库的那一个(manifest.court_final_db_consistency_required · 2026-10-27).

    10-26 夜 002422 写口传 `early_markup` · `theme_ignition`,终稿却写「cycle unknown · realize earnings_window」,
    002881 写口 `early_markup` 而结论行写「段 unknown」—— 叙述件照中间草稿抄,机器与用户读到两套判断。
    判据住 `src.fetch.court_final_consistency`(不抄第二份);只核终稿里**写了的**段位 / 兑现依据,不逼它写;
    读口不可用 / 非开庭夜 ⇒ 如实写明、不拦。
    """
    if not manifest.get("court_final_db_consistency_required"):
        _ok(msgs, "manifest 无 court_final_db_consistency_required · 本检查跳过")
        return True
    ymd = _report_ymd(report_path)
    if not ymd:
        _ok(msgs, "终稿文件名无日期 · 终稿 vs 落库对账跳过")
        return True
    try:
        court_d = datetime.strptime(ymd, "%Y%m%d").date()
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from src.fetch.court_final_consistency import postflight_final_vs_db

        res = postflight_final_vs_db(court_d, report)
    except Exception as e:  # noqa: BLE001 · 读口不可用如实写「未核」,不冒充通过也不误杀
        _ok(msgs, f"终稿 vs 落库未核(读口不可用 {type(e).__name__}: {str(e)[:80]})")
        return True
    bad = res.get("mismatches") or []
    # 🪦 2026-11-23 回修 N3:原「作战清单 N 只换掉最强票的理由只有研究层」分支已删 —— 作战清单随 DEC-338 停写,
    #   那份名单恒空,提示永远不会出现(还教人重交 record_battle_plan 的清单项)。
    if bad:
        lst = [
            f"{m['code']} {m['field']} 终稿「{m['final']}」≠ 落库「{m['db']}」(…{m['snippet'][:40]}…)"
            for m in bad
        ]
        _fail(
            msgs,
            f"终稿与写口落库不一致 {len(bad)} 处:{lst[:8]} —— 机器(写口闸 · 执行官 · 段 C · 周会)按落库走,"
            "用户读终稿;改终稿照写口回执抄,或判断真变了就先补一条裁决再改终稿,重跑",
        )
        return False
    _ok(
        msgs,
        f"终稿 vs 落库:买入类 {res.get('n_buys', 0)} 只段位 / 兑现依据一致"
        + (f"({res.get('why')})" if res.get("why") else ""),
    )
    return True


_PENDING_CLAIM_RE = re.compile(r"待裁余\s*(\d+)")


def check_attribution_pending_claim(
    manifest: dict, msgs: list[str], report: str, report_path: Path | None = None
) -> bool:
    """检查 22 · 研判场第 7 格自报「待裁余 N」不许少于归属页机器仍待裁的只数(manifest.attribution_pending_claim_check · 2026-11-02).

    11-01 夜终稿写「写库 id 186-247 · 待裁余 0」,而 10-30 归属页收工后仍 15 只待裁(301520 风向标在内 · `#1084` ①)——
    庭与执行官按机器的归属走,终稿却说全裁完了。只核写了余数的终稿(没写不逼);读口不可用如实写「未核」。
    """
    if not manifest.get("attribution_pending_claim_check"):
        _ok(msgs, "manifest 无 attribution_pending_claim_check · 本检查跳过")
        return True
    claims = _PENDING_CLAIM_RE.findall(report)
    if not claims:
        _ok(msgs, "终稿没写「待裁余 N」· 归属余数对账跳过")
        return True
    claimed = int(claims[-1])
    ymd = _report_ymd(report_path)
    if not ymd:
        _ok(msgs, "终稿文件名无日期 · 归属余数对账跳过")
        return True
    try:
        night = datetime.strptime(ymd, "%Y%m%d").date()
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from src.fetch.line_attribution import query_sheet

        res = query_sheet(trade_date=night, only_pending=True)
    except Exception as e:  # noqa: BLE001 · 读口不可用如实写「未核」,不冒充通过也不误杀
        _ok(msgs, f"归属余数未核(读口不可用 {type(e).__name__}: {str(e)[:80]})")
        return True
    rows = res.get("rows") or []
    if claimed < len(rows):
        lst = [f"{r.get('code')} {str(r.get('pending') or '')[:24]}" for r in rows][:10]
        _fail(
            msgs,
            f"终稿写「待裁余 {claimed}」,归属页(数据日 {res.get('data_day')})机器仍待裁 {len(rows)} 只:{lst} —— "
            "逐只 `record_line_ruling` 裁完(拿不准就裁「个股行情」并写证伪),或把余数如实写成机器那个数,重跑",
        )
        return False
    _ok(msgs, f"归属余数:终稿 {claimed} · 机器待裁 {len(rows)}")
    return True


def run_all_checks(
    *,
    manifest: dict,
    skill_md: str,
    report: str,
    texts: dict[str, str],
    calls_path: Path | None,
    msgs: list[str],
    report_path: Path | None = None,
) -> dict[str, bool]:
    """全部确定性检查的**唯一清单**(沙箱 `main()` 与 host 推送器遥测共用 · 2026-09-17).

    此前两边各持一份清单:host 那份停在 8 项,之后新增的「六节 / watch_add 对账 / 月末档 /
    fired 必处置」都只在沙箱跑 —— 而沙箱 bash 不可用的夜里(`#594`)host 遥测是唯一机器面。
    """
    return {
        "six_sections": check_six_sections(report, msgs),
        "checklist": check_checklist(skill_md, report, msgs),
        "required_calls": check_required_calls(manifest, calls_path, msgs),
        "forbidden": check_forbidden_phrases(manifest, texts, msgs),
        "kb": check_kb_citations(report, msgs),
        "output_globs": check_output_globs(manifest, msgs),
        "count": check_count_citations(manifest, report, msgs),
        "deviation": check_deviation_provenance(manifest, skill_md, report, msgs),
        "pe_static": check_pe_static_misuse(manifest, texts, msgs),
        "fired_disposition": check_fired_disposition(manifest, report, msgs, calls_path=calls_path),
        "watch_add_parity": check_watch_add_parity(report, calls_path, msgs),
        "month_end": check_month_end_outputs(manifest, msgs),
        "websearch_quotes": check_websearch_quotes(manifest, report, msgs),
        "negative_existence": check_negative_existence_receipts(manifest, report, msgs),
        "citation_classes": check_citation_classes(manifest, report, msgs),
        "five_piece_core": check_five_piece_core(manifest, report, msgs),
        "lineage_selfcheck": check_lineage_selfcheck(manifest, report, msgs),
        "upstream_handoff": check_upstream_handoff_echo(
            manifest, report, msgs, report_path=report_path
        ),
        "pending_rulings": check_pending_rulings_echo(
            manifest, report, msgs, report_path=report_path
        ),
        "required_markers": check_required_markers(manifest, report, msgs, report_path=report_path),
        "court_face_coverage": check_court_face_coverage(
            manifest, msgs, report, report_path=report_path
        ),
        "court_final_db": check_court_final_db_consistency(
            manifest, msgs, report, report_path=report_path
        ),
        "attribution_pending": check_attribution_pending_claim(
            manifest, msgs, report, report_path=report_path
        ),
    }


def check_watch_add_parity(report: str, calls_path: Path | None, msgs: list[str]) -> bool:
    """检查 10 · AGENT_IDENTITY §6「说了就要落库」机器闸(A11 补实装 · 2026-07-05 统一修改批).

    报告含「建议加入/纳入候选池|观察池」话术 而当日 record_decision 全日零调用 → FAIL
    (治雷赛 05-17『建议加入 candidate_pool』写了从未执行 · 30 天断档)。
    沙箱无 PG(B4 同款约束)· calls JSON 桥 = 部分护栏:有任意 record_decision 调用即放行
    (无法核 action 细粒度 · 零误杀设计);带引号(「『"')的话术 = 引用规则原文 · 不算
    (DEC-142 否定/引用容忍同款)。全量 parity(话术↔当日 watch_add 行逐条对账)待 PG 文件桥。
    """
    hits: list[str] = []
    for m in _WATCH_ADD_PHRASE.finditer(report):
        before = report[max(0, m.start() - 2) : m.start()]
        if any(q in before for q in ("「", "『", '"', "'", "“")):
            continue  # 引用规则原文 · 非真建议话术
        hits.append(m.group(0))
    if not hits:
        _ok(msgs, "watch_add parity:无入池建议话术 · skip")
        return True
    called: set[str] = set()
    if calls_path is not None:
        with contextlib.suppress(Exception):
            _wa_calls, _wa_fmt = _load_calls(calls_path)  # FIX-7a 返 tuple · 格式病此处不拦
            called = set(_wa_calls)
    if any("record_decision" in c for c in called):
        _ok(msgs, f"watch_add parity:话术 {len(hits)} 处 · 当日有 record_decision 调用 · 放行")
        return True
    msgs.append(
        f"  ❌ §20 建议入池话术 {hits[:3]} 而当日 record_decision 零调用"
        f"(建议必须当轮真调 watch_add 落库 · 禁止只写文字 · 雷赛教训)"
    )
    return False


# ── 六节契约(DEC-218 D13)· `pending_work #453` / `#347` 同批治本(2026-09-08)─────────
#: 终稿固定六节(`_shared/AGENT_IDENTITY.md`「终稿与一行退」)· 顺序不强制,**齐不齐强制**
_SIX_SECTIONS = ("结论", "论点", "论据与数据", "最强反方", "未完成清单", "过程附录")


def check_six_sections(report: str, msgs: list[str]) -> bool:
    """终稿必须六节齐 —— **这是 D13 契约唯一的机器面**(2026-09-08 新增)。

    🔴 **为什么非加不可(活样本)**:2026-09-06 周会终稿**只有 2 节 / 5,829 字符**
    (结论 + 论点),四节缺席、**五把尺一把都没有**(`分层胜率` / `人机分歧` 零命中),
    而它自己的 ckpt 写着「终稿(**六节齐**)」、`postflight_check.py` **RESULT: PASS**。
    ⇒ 本校验器当时**结构上看不见节数**:它查自检表、必调工具、禁语、KB 引用、计数引用……
    唯独不查「契约要求的六节在不在」。而 D9 五把尺的**唯一消费方就是周会** ——
    那一周的度量层等于没产出,且没有任何东西报错。

    🔑 形状:**自报「六节齐」与真的六节齐,在所有读数上长得一模一样**,直到有人去数。
    ⇒ 给它一个机器面(铁律 43.2:靠人记得 = 必漏;铁律 48 档位③)。

    判据能为假:节标题用 `## ` 开头(AGENT_IDENTITY 固定写法),缺任一节即 FAIL 并点名缺哪几节。
    """
    heads = [ln.strip().lstrip("#").strip() for ln in report.splitlines() if ln.startswith("## ")]
    missing = [name for name in _SIX_SECTIONS if not any(name in h for h in heads)]
    if missing:
        _fail(
            msgs,
            f"终稿缺 {len(missing)} 节:{'/'.join(missing)}(现有 {len(heads)} 个 `## ` 标题)· "
            f"D13 六节契约 = 结论/论点/论据与数据/最强反方/未完成清单/过程附录 · "
            f"⚠️ 2026-09-06 周会实测只写了 2 节而 ckpt 自报「六节齐」—— **自报不算数**",
        )
        return False
    _ok(msgs, f"六节齐({len(heads)} 个 `## ` 标题)")
    return True


#: 项目虚拟环境的解释器(postflight 里读项目代码的检查要它 · 见 `_reexec_in_venv`)
_VENV_PY = ROOT / ".venv" / "Scripts" / "python.exe"
_REEXEC_ENV = "POSTFLIGHT_IN_VENV"


def _reexec_in_venv() -> int | None:
    """系统 python 缺项目依赖时改用项目虚拟环境重跑本脚本 ⇒ 返子进程退出码;不需要 / 做不到 ⇒ None(照常在本进程跑).

    🔴 2026-10-21 实证:庭按 spec 用 `python …postflight_check.py` 收尾,系统 python 没有 loguru ⇒「候选面必答覆盖」
    (要 import `src.fetch.court_face_check`)落进 except 记成「未核 ✅」⇒ 夜链记 PASS;2 分钟后推送器用项目环境复核
    才查出 4 只必答未答 —— 庭早已收工,永远没机会自己补。读不到就换对的解释器重跑,不改任何判据。
    """
    import os
    import subprocess

    if os.environ.get(_REEXEC_ENV) or not _VENV_PY.exists():
        return None
    try:
        import loguru  # noqa: F401
        import psycopg  # noqa: F401

        return None  # 已在有依赖的环境里
    except ImportError:
        pass
    env = {**os.environ, _REEXEC_ENV: "1", "PYTHONIOENCODING": "utf-8"}
    return subprocess.run(
        [str(_VENV_PY), str(Path(__file__).resolve()), *sys.argv[1:]], env=env
    ).returncode


def main() -> int:
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    rc = _reexec_in_venv()
    if rc is not None:
        return rc
    ap = argparse.ArgumentParser(description="Cowork 定时任务 postflight 校验器")
    ap.add_argument("--task", required=True, help="任务名(= scheduled-tasks/<task>/ 目录名)")
    ap.add_argument("--report", required=True, help="最终报告 md 路径(将推飞书的正文)")
    ap.add_argument("--calls", default=None, help="主编排自报 MCP 调用清单 JSON 路径")
    args = ap.parse_args()

    task_dir = TASKS_DIR / args.task
    skill_path = task_dir / "SKILL.md"
    manifest_path = task_dir / "postflight_manifest.json"
    report_path = Path(args.report)

    if not skill_path.exists():
        print(f"[ERR] SKILL.md 不存在:{skill_path}")
        return 1
    if not report_path.exists():
        print(f"[ERR] 报告不存在:{report_path}(先写完飞书 md 再跑 postflight)")
        return 1
    manifest: dict = {}
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    skill_md = skill_path.read_text(encoding="utf-8")
    # ⚠️ B2(DEC-142)· settle 已删:沙箱内挂载滞后 FAIL 走 AGENT_IDENTITY §6 凭 Read 回读收尾;
    # 权威读由 host pusher run_host_postflight_telemetry 跑(读 NTFS 永不 stale)。
    msgs: list[str] = []
    report = report_path.read_text(encoding="utf-8")

    # 禁语扫描范围 = 报告 + extra_scan_globs(如 chain 草稿)
    texts: dict[str, str] = {report_path.name: report}
    for pattern in manifest.get("extra_scan_globs", []):
        for p in ROOT.glob(str(pattern)):
            with contextlib.suppress(OSError):
                texts[str(p.relative_to(ROOT))] = p.read_text(encoding="utf-8")

    results = list(
        run_all_checks(
            manifest=manifest,
            skill_md=skill_md,
            report=report,
            texts=texts,
            calls_path=Path(args.calls) if args.calls else None,
            msgs=msgs,
            report_path=report_path,
        ).values()
    )

    print(f"postflight · task={args.task} · report={report_path.name}")
    for m in msgs:
        print(m)
    if all(results):
        print("RESULT: PASS")
        return 0
    print(
        "RESULT: FAIL(修复 ❌ 项后**再跑一次**;第二次仍 FAIL 就如实收尾,把 FAIL 项写进终稿「未完成清单」 · 推送器会把结论写进终稿首行 marker,下游按缺位处理 —— 2026-09-18用户:不许为了 PASS 无限循环)"
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
