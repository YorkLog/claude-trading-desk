"""Cowork 产物文件名契约 · 单一真相(2026-07-19 P1-3 批C · TESTGAP-2b/2c 治本)

canonical 契约(Layer1 stub 教学行 · 铁律 31 v4):`<task>-YYYYMMDD-HHMM[-suffix].md`(北京墙钟)。

背景(verify_v4_verify_infra P1-3 · 2026-07-19 审计):07-12 批2 stub 重写丢 3 个 Write 教学行
→ LLM 收敛到 §17.4 calls json 的下划线命名模板(r4_final_20260714.md 型)→ pusher `-(\\d{8})`
不识 → host 遥测盲区 + DEC-085 v8 闸旁路 + watchdog 假环断卡(07-17 六张)。
治本双层:X=stub 契约恢复(批A · 另批施工);Y=机器层宽容双认(本模块 · 批C)。

本模块 = build/parse/watchdog glob 的唯一实现 · 消费方:
- scripts/cowork_outputs_pusher.py(_parse_filename / 交付延迟遥测 / calls json ymd 推导)
- (原 src/scheduler/funnel_jobs.py 的 cowork_stuck watchdog / evening drift glob 已随 DEC-218 D4 删除)
禁止在上述两文件第二处硬编码该 pattern(tests/unit/test_output_naming_contract.py 源文本守卫 T5)。

⛔ watchdog 禁用 `{task}*` 前缀 glob(P1-3 chain_risks ②):industry_chain_research 是
industry_chain_research_wed 的前缀 · 前缀 glob 会把 _wed 的产物误认成 industry_chain_research
「有产物」(假阴性漏 STUCK/MISSING)。必须多个显式 glob 并列(见 output_globs_for ·
2026-08-19 起三形态:canonical 带时刻 / canonical 无后缀段 / 下划线变体)。

重大变更需用户当场拍板(铁律 11)。
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path as _Path
from pathlib import PurePath
from typing import NamedTuple

#: 本地 0-LLM job 产物目录(仓库根 / var / outputs)· 与 `t_plan_job._OUTPUTS_DIR` 同一处
_VAR_OUTPUTS_DIR = _Path(__file__).resolve().parents[2] / "var" / "outputs"

# canonical 连字符日期(`<task>-YYYYMMDD...`)· 与 2026-07-19 前 pusher._parse_filename 同语义
_HYPHEN_DATE_RE = re.compile(r"-(\d{8})")
# 宽容变体 · 下划线日期(`<task>_YYYYMMDD...` · 07-14 起 LLM 漂移形态 · 双认不豁免契约)
_UNDERSCORE_DATE_RE = re.compile(r"_(\d{8})")
# canonical 完整时间戳(`-YYYYMMDD-HHMM` · 交付延迟遥测用 · 原 pusher._FILENAME_TS_RE 同语义)
_CANONICAL_TS_RE = re.compile(r"-(\d{8})-(\d{4})(?:-|$)")


class ParsedOutputName(NamedTuple):
    """产物文件名解析结果(task_id 恒有 · 其余缺位为空串)."""

    task_id: str
    ymd: str  # 'YYYYMMDD' · 解析不出为 ''
    hhmm: str  # 'HHMM' · 仅 canonical `-YYYYMMDD-HHMM` 形态有 · 否则 ''
    suffix: str  # 日期后缀段(如 'skip' / '0621')· 下划线变体通常 ''
    is_canonical: bool  # True=连字符 canonical 契约 · False=下划线变体/不可解析


def build_output_filename(task_id: str, dt: datetime) -> str:
    """canonical 文件名构造:`<task>-YYYYMMDD-HHMM.md`(北京墙钟 · 调用方负责传北京时间)."""
    return f"{task_id}-{dt:%Y%m%d}-{dt:%H%M}.md"


def parse_output_filename(filename: str) -> ParsedOutputName:
    """宽容解析(canonical 优先 · 下划线变体次之 · 全不中返整 stem 当 task_id)。

    例:
    - 'r4_final-20260710-0621.md'            → ('r4_final', '20260710', '0621', '0621', True)
    - 'monthly-mega-audit-20260503-skip.md'  → ('monthly-mega-audit', '20260503', '', 'skip', True)
    - 'r4_final_20260714.md'                 → ('r4_final', '20260714', '', '', False)
    - 'evening_recommendation_20260717.md'   → ('evening_recommendation', '20260717', '', '', False)
    - 'DIAGNOSTIC_notes.md'                  → ('DIAGNOSTIC_notes', '', '', '', False)
    """
    stem = PurePath(filename).stem
    m = _HYPHEN_DATE_RE.search(stem)
    if m:
        ts = _CANONICAL_TS_RE.search(stem)
        return ParsedOutputName(
            task_id=stem[: m.start()],
            ymd=m.group(1),
            hhmm=ts.group(2) if ts else "",
            suffix=stem[m.end() :].lstrip("-"),
            is_canonical=True,
        )
    m = _UNDERSCORE_DATE_RE.search(stem)
    if m:
        return ParsedOutputName(
            task_id=stem[: m.start()],
            ymd=m.group(1),
            hhmm="",
            suffix=stem[m.end() :].lstrip("_-"),
            is_canonical=False,
        )
    return ParsedOutputName(task_id=stem, ymd="", hhmm="", suffix="", is_canonical=False)


def output_globs_for(task_id: str, ymd: str) -> tuple[str, str, str]:
    """watchdog 产物存在性判定的三个显式 glob(canonical 带时刻 + canonical 无后缀段 + 下划线变体)。

    ⛔ 禁改成 `{task_id}*` 单前缀 glob:industry_chain_research 是 industry_chain_research_wed
    的前缀 · 前缀 glob 会假「有产物」(P1-3 chain_risks ② · 契约测试守护)。
    下划线 glob 用 `{task_id}_{ymd}*`(日期紧跟任务名)· 同样天然免疫前缀碰撞
    (`industry_chain_research_wed_...` 不匹配 `industry_chain_research_20260719*`)。
    第三形态 `{task_id}-{ymd}.md`(2026-08-19 补 · cowork_stuck 假红治本):intraday_t_plan
    实盘产物名 `intraday_t_plan-20260819.md`(连字符日期后无 `-HHMM`/后缀段),前两个 glob
    均不命中 → 产物已送达仍报 STUCK(7 天 46 次假红的 1/3)。精确文件名无通配符 ·
    天然免疫前缀碰撞(`industry_chain_research_wed-...` 不等于 `industry_chain_research-{ymd}.md`)。
    """
    return (f"{task_id}-{ymd}-*.md", f"{task_id}-{ymd}.md", f"{task_id}_{ymd}*.md")


# ════════════════ 本地 0-LLM job 产物(`var/outputs/`)════════════════
#
# ⚠️ 与上面那一族**不是同一个契约**:上面是 Cowork LLM 会话写的产物
# (`var/cowork_outputs/<task>-YYYYMMDD-HHMM.md`,名字由 LLM 按 stub 教学行写,所以要宽容双认);
# 这里是本地 job 自己写自己读的产物,名字完全由代码决定,**不需要宽容,需要的是唯一**。
#
# 🔴 `t_plan_output_path`(做T 参数包路径)随 DEC-218 D5 做T 子系统删除(2026-09-04)。
