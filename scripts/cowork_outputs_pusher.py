"""Cowork outputs → 飞书推送 watcher(BUG 13 修复 · 2026-05-03 v4 真最优 · 2026-05-04 死链真治本 · 2026-05-07 双因子防伪)

设计:
- Cowork task 写报告到 var/cowork_outputs/<taskId>-YYYYMMDD-HHMM[-suffix].md
- 本脚本 PM2 cron 每 1 分钟扫该目录**根一层**(`_work/` 分段落盘不扫)· 推飞书 · 推完 copy 归档 · **次日清根**(DEC-218 D13)
- 不依赖 sandbox bash(BUG 12 不稳)· 100% 本地 Python 调 src.feishu.dispatch
- 失败仍 move failed/ + 飞书告警

⚠️ 归档口径(DEC-218 D13 · 2026-09-05 步 11 · **取代** 2026-05-04「根目录永久保留」设计):
- 推完飞书 → copy 到 archived/<YYYY-MM>/ + 文件首行加 PUSHED_MARKER 防 60s 后重扫(双因子防伪照旧)
- 根目录**不再永久保留**:已推 / 已拒 / 过程件在**次日 12:00(北京)后**由 `_purge_root` 清出根目录
  (推送日当晚根目录只剩当日产物;08:50 `night_chain_status` 与 09:15 作战台包在清根前读得到)
- 「preview 链接永远可点」随 **HTML 附件**替代而退役:终稿全文以附件到手机,不再依赖根目录文件
- **终稿**(`<task>-<庭日>-final.md` · ⑧ `-am-final.md` 第二份)= 一张卡:标题 + 十秒摘要 + HTML 附件(`src/feishu/final_render`)
- 分段落盘写 `_work/`,推送器不扫(`WATCH_DIR.glob("*.md")` 只看根一层)

⚠️ 2026-05-07 双因子防伪升级(用户钦定 · 真生产 P0 修复):
- 真根因:LLM 在 Cowork 写 decision-archive 报告时 · 自作主张在文件首行写伪 PUSHED_MARKER
  (把模板钦定时间 21:30 复制进文件首行) · 让 pusher 误判已推 · 用户没收到飞书
- 真治本:marker 检测改双因子(原单因子 = 字符串匹配 · 易被 LLM 伪造):
  ① marker 时间不能在 datetime.now()+60s 之外(未来时间 100% LLM 假写)
  ② archived/<YYYY-MM>/<filename> 副本必须真存在(真 pusher 推完一定有副本)
  ③ marker 时间格式必须秒级精确(整点 :00:00 是 LLM 模板抄写指纹)
- 任一不满足 = 警告 + 强制重推(LLM 假 marker 不再让用户漏收消息)
- 重大变更需用户当场拍板(铁律 11 防回归)

task → priority 映射 = `_TASK_PRIORITY`(与 `cowork-projects-source/scheduled-tasks/` 的 spec 目录一一对应 ·
守卫 `tests/unit/test_cowork_pusher_priority.py` 双向钉:现役 task 不许落兜底 · 退役 task 不许留键)
"""

from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, NamedTuple

# ⚠️ DEC-157(2026-07-01)· TZ-01/03 治本:机器 2026-06-28 搬海外(UTC+10)· 裸 datetime.now()
# 返海外墙钟,比北京快 2h(UTC+11 时 +3h)· marker/归档/时间戳全部 +2h → 污染 evening 交付漂移监控
# (funnel_jobs 用北京阈值 08:15 比对 UTC+10 marker → 每 2 交易日假告警)+ 跨北京午夜/月末错档。
# 治本:pusher 所有时间戳统一【北京墙钟(naive)】· 与 LLM 写的北京口径文件名 + funnel_jobs 北京
# today_cn 对齐。marker 正则要求无 tz 后缀故用 naive。重大变更需用户拍板(铁律11)。
_CN_TZ = timezone(timedelta(hours=8))


def _now_bj() -> datetime:
    """北京墙钟(naive · DEC-157)· 替代裸 datetime.now()(搬海外后 =UTC+10 会 +2h)."""
    return datetime.now(_CN_TZ).replace(tzinfo=None)


# ⚠️ Q1 A 方案 marker · 推完写入文件首行 · 60s cron 重扫时跳过
# 重大变更需用户当场拍板(铁律 11)
PUSHED_MARKER = "<!-- pushed:"

# ⚠️ 2026-05-07 双因子防伪 · 真 marker 时间正则(秒级精确 · ISO 8601)
# 真 pusher 用 datetime.now().isoformat(timespec='seconds') 写 · 例 "2026-05-07T14:33:39"
# LLM 假写常用整点 :00:00(从 task 钦定时间 21:30 抄)· 这是真假指纹
# 2026-09-18:marker 尾部可带 ` · postflight:PASS|FAIL[…]`(下游任务读上游终稿首行就知道哪几项没过 · 不只用户看卡)
_MARKER_TIME_RE = re.compile(
    r"<!-- pushed:\s*(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\s*·[^>]*)?\s*-->"
)

# ⚠️ 2026-06-01 治本(B Cowork 报告点不开)· reject 路径原 shutil.move 走根文件 → Cowork preview
# 链接死链(用户点不开报告)· 违反 2026-05-04 "根目录永久保留 · 死链真治本"设计(成功路径 copy
# 保留根 · 但 reject 路径遗漏仍 move)。治本:reject 改 copy failed/ 留档 + 写本 marker 到根首行
# (下次扫描 _push_one_file 见 marker → already_rejected 跳过 · 不再每 60s 重扫 re-reject 刷屏)·
# 根文件保留 → Cowork preview 永远可点。重大变更需用户当场拍板(铁律 11)。
REJECTED_MARKER = "<!-- cowork_rejected:"

_PLACEHOLDER_MARKERS = ("占位文件", "基础设施失败占位", "详见后续写入")

_WRITE_QUIESCENCE_SECONDS = int(os.environ.get("COWORK_PUSHER_QUIESCENCE_SEC", "120"))

# ⚠️ DEC-082 钦定(2026-05-25)· 飞书格式硬约束 · 治 LLM 散文/书信体漂移
# 触发:5/25 R4 round_1~4 全部写成"巴菲特致用户私信"散文体 · 飞书 51-194 行 · 违反钦定 20-30 行结构化模板
# 真核证据:r4_consensus_round_3-20260525-0430.md 标题 "Buffett 致用户私信" + 正文 "用户, 凌晨四点半..."
# SKILL.md 0.4 节软约束失效 · 走代码层 hard reject:不合规 → 不发飞书 + log warning + move failed/
# 详见 docs/decisions/DEC-082-stop-patch-mode-and-code-enforce-sink-2026-05-25.md
_BANNED_TITLE_PATTERNS = re.compile(
    r"(致\s*用户|致\s*[Bb]uffett|[Bb]uffett\s*致|[Bb]uffett\s*私信|"
    r"私信|的信|致.*?的信|凌晨.*?写给|写给\s*用户)"
)
# 匹配 "用户,/用户 :/用户 ·/用户 · 我..." 散文私信开头
# 但不误伤 "用户 **当日推荐**" / "用户持仓 X" 等结构化开头
_EPISTOLARY_OPENING_PATTERNS = re.compile(r"^>?\s*用户\s*([,，:：]|·\s*[我你])")

# 让脚本独立可跑 · 不依赖 PYTHONPATH
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.core.logging import get_logger  # noqa: E402

# ⚠️ 2026-07-19 P1-3批C · 文件名契约单一真相(build/parse/glob 全走 output_naming ·
# 本文件禁止第二处硬编码 `-(\d{8})` 类 pattern · test_output_naming_contract.py 源文本守卫)
from src.core.output_naming import parse_output_filename  # noqa: E402
from src.feishu.cards import CardPayload  # noqa: E402
from src.feishu.dispatch import send_card  # noqa: E402

logger = get_logger("feishu")

WATCH_DIR = ROOT / "var" / "cowork_outputs"
ARCHIVED_DIR = WATCH_DIR / "archived"
FAILED_DIR = WATCH_DIR / "failed"
#: DEC-218 D13(2026-09-05)· 分段落盘目录(推送器不扫)· 终稿 HTML 渲染目录(不扫)· 次日清根的北京时刻
_WORK_DIR = WATCH_DIR / "_work"
_RENDER_DIR = WATCH_DIR / "_render"
_PURGE_AFTER_HOUR_BJ = 12
_REJECT_TIME_RE = re.compile(r"@\s*(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})")

_TASK_PRIORITY: dict[str, str] = {
    # ── 现役(Layer2 enabled · 名单以 `docs/generated/TASKS.md` 为准)──
    #    档位判据:**这张卡会不会改变一笔钱的去向**,不是「它重不重要」。
    "daily_council": "decision",  # 全链唯一裁决庭 · 出下注单与卖出预案 ⭐⭐⭐
    "endgame_plan": "decision",  # 尾盘预案 · 出双腿触发条件(am 档 `endgame_plan_am` 产物同名前缀 `endgame_plan-<日>-am-*`)
    "overnight_sentinel": "risk",  # 卡一 = 盘前作战面 · 四类白名单否决(能拦下一笔已裁决的下注)
    "industry_chain_research": "tenbagger",  # 周日产业链深研 = 北极星找十倍的入口
    "mainline_review": "tenbagger",  # 每日逐链研判场 = v6 把北极星研究入口从周频移到了这里
    "weekly_review": "data",
    # DEC-315 · 周锚日系统维护会(开发会话 · 修了什么 / 等拍板 / 建议删除的死件 · 不改钱的去向)
    "system_maintenance": "data",
    # DEC-260 · 夜链主干合一(主槽 / 重试槽):它们只写两段的同名终稿(`mainline_review-*` / `daily_council-*` · 由上面两行判档),
    #   自己不往根目录落任何文件(收工行在 `_work/`);登在这里只为「每条现役任务有显式档位」守卫,档位按它承载的裁决庭取
    "night_chain_trunk": "decision",
    #   `night_chain_trunk_retry` 不登:它没有自己的 spec 目录(复用主干 spec),登了会被「退役键」探测当成过期键
    # ── disabled 封存资产 3(`#72` · 重新启用时映射已就位,不必再想一次)──
    "commodity_deep": "decision",
    "commodity_screen": "data",
    "lh_pig_deep": "decision",
}

# 📦 **原 53 task 映射(2026-05-06 归档 spec · 全部已不存在)** —— 留作历史,不参与查表。
#    留而不删的理由:它是「一张表可以整体失配而系统照常跑」的活标本(铁律 43)。
_TASK_PRIORITY_V3_ARCHIVED: dict[str, str] = {
    # A 战略总览 6
    "morning-strategy": "data",
    "cross-overnight-scan": "data",
    "midday-quick-recap": "data",
    "review-daily-blackswan": "risk",
    "decision-archive": "decision",
    "messages-unread-digest": "data",
    # B 持仓+候选 4
    "stock-holdings-batch": "data",
    "holdings-sell-evaluation": "decision",  # ⭐⭐⭐
    "candidate-pool-deep": "data",
    "yangguang-deep-track": "data",
    # C 找十倍信息源 8
    "northbound-yesterday-scan": "tenbagger",
    "auction-anomaly": "tenbagger",
    "policy-window-scan": "tenbagger",
    "announcement-catalyst": "tenbagger",
    "afternoon-relay-timing": "tenbagger",
    "large-order-anomaly": "tenbagger",
    "limit-up-postclose": "data",
    "lhb-deep-evening": "tenbagger",
    # D 找十倍筛选+验证 7
    "tenbagger-narrative-radar": "tenbagger",
    "industry-research-report": "tenbagger",
    "holdings-financial-deep": "tenbagger",
    "candidate-mgmt-moat": "tenbagger",
    "business-model-competition": "tenbagger",
    "weekend-tenbagger-sat": "tenbagger",
    "smallcap-tenbagger-hunter": "tenbagger",
    # E 找十倍题材+板块+跨市场 6
    "morning-limit-up": "tenbagger",
    "sector-rotation-pm": "data",
    "ah-arbitrage-scan": "tenbagger",
    "hk-unique-watch": "tenbagger",
    "industry-theme-rotation": "tenbagger",
    "cross-market-arbitrage": "tenbagger",
    # F 找十倍周末专项 4
    "weekend-lhb-cluster": "tenbagger",
    "weekend-industry-deep": "tenbagger",
    "weekend-bse-reg-deep": "tenbagger",
    "bse-new-stock-tue": "tenbagger",
    # G 降风险 8
    "midday-correlation-guard": "risk",
    "delisting-risk-daily": "risk",
    "liquidity-check": "risk",
    "margin-risk-daily": "risk",
    "competence-circle-mon": "risk",
    "style-switch-wed": "risk",
    "hedging-strategy-fri": "risk",
    "bias-mood-weekly": "risk",
    # H 卖出层 3
    "anti-stubborn-greed-wed": "decision",
    "keep-vs-clear-mid-month": "decision",
    "batch-trim-strategy": "decision",
    # I 复盘 4
    "review-weekly": "decision",
    "monthly-mega-audit": "decision",
    "quarterly-review": "decision",
    "annual-review": "decision",
    # J 元 task 3
    "skill-usage-audit": "data",
    "data-source-stability": "data",
    "competence-circle-quarterly": "data",
}

# 4 档 priority → CardTemplate / urgency / emoji
# 🔴 template 字母按 cards.py 钦定语义对齐(2026-08-21 · DEC-200 §5.6 · 用户截图指认):
#   此前 decision→D[情绪/Hook]、tenbagger→A[异动]、risk→C[机会]、data→E[定时] ——
#   四档标签**全部语义错位**(08-18 EX-2 重建只对齐了 urgency,template 抄旧款没对齐;
#   卡一因此戴了三个月「[机会]」帽子)。正名后:裁决/预案/深研=机会 C · 哨兵核对=
#   风险报告 F · 研究/复盘产物=信息 B。⚠️ urgency 列一字未动(EX-2 拍的档位不变)。
_PRIORITY_MAP: dict[str, tuple[str, str, str]] = {
    "decision": ("C", "urgent", "🚨"),  # 裁决庭 / 尾盘预案 = 机会(💡 [机会])
    "tenbagger": ("C", "urgent", "⭐"),  # 产业链深研 / 研判场 = 找十倍机会入口
    "risk": ("F", "urgent", "🛡️"),  # 哨兵卡一 = 风险报告(🛡️ [风险报告])
    "data": ("B", "normal", "📊"),  # 研究 / 复盘 = 信息(📰 [信息])
}


def _parse_filename(filename: str) -> tuple[str, str]:
    """从文件名抽 taskId · 例 `monthly-mega-audit-20260503-skip.md` → ('monthly-mega-audit', 'skip')

    格式:`<taskId>-YYYYMMDD-HHMM[-suffix].md` 或 `<taskId>-YYYYMMDD-suffix.md`

    ⚠️ 2026-07-19 P1-3批C · 解析改走 src/core/output_naming 单一真相 · 宽容双认下划线变体:
    `evening_recommendation_20260717.md` → ('evening_recommendation', '')。07-12 批2 stub 重写
    丢 Write 教学行 → LLM 漂移下划线命名 → 旧 `-(\\d{8})` 不识 → task_id 变垃圾值
    (host 遥测盲区 + DEC-085 v8 五字段/0推荐 floor 旁路 + DEC-160 延迟遥测失效)。
    双认后下划线 evening 文件重新受 v8 硬闸(DEC-085 本意回归 · 显性行为变化 · 见 verify_v4 P1-3)。
    """
    parsed = parse_output_filename(filename)
    return parsed.task_id, parsed.suffix


_CANARY_EXCLUDE_RE = re.compile(r"^DIAGNOSTIC_|[一-鿿]")

# ⚠️ 2026-08-10 · 过程件识别(两种分隔符都认 · 详见 _push_one_file 顶部治本注)
# `weekly_review_checkpoint_20260809` / `endgame_plan-20260804-checkpoint` /
# `industry_chain_research_checkpoint2_20260809` / `industry_chain_research_draft_20260809`
# 均命中;正式产物 `weekly_review-20260809-1858` / `daily_council-20260809-summary` 不命中。
_INTERMEDIATE_ARTIFACT_RE = re.compile(
    r"(?:^|[-_])(?:checkpoint\d*|draft\d*|fsprobe)(?:[-_]|$)", re.IGNORECASE
)


def _is_known_task_id(task_id: str) -> bool:
    """已知 task = _TASKS_DIR/<task_id>/ 目录存在(任务目录=命名基线单一真相)."""
    return bool(task_id) and (_TASKS_DIR / task_id).is_dir()


def _canary_unknown_task(file_path: Path, task_id: str) -> None:
    """P1-3批C canary · host 遥测 log 一行 + 每日至多一次软告警 · fail-open(绝不影响推送主链)."""
    try:
        if not _TASKS_DIR.exists():
            return  # 任务目录基线不可见(测试隔离/布局损坏)· 无基线不判
        if _CANARY_EXCLUDE_RE.search(file_path.name):
            return  # 既有杂文件模式(DIAGNOSTIC_*/中文名)· 非契约漂移
        if _is_known_task_id(task_id):
            return
        logger.warning(
            f"cowork_pusher · 文件名契约 canary · 解析不出已知 task_id · "
            f"file={file_path.name} parsed_task={task_id!r}(疑命名契约漂移 · P1-3批C)"
        )
        with contextlib.suppress(OSError):
            line = (
                f"{_now_bj().isoformat(timespec='seconds')} · _naming_canary · "
                f"{file_path.name} · UNKNOWN_TASK[{task_id}]\n"
            )
            with _TELEMETRY_LOG.open("a", encoding="utf-8") as fh:
                fh.write(line)
        from src.feishu.alerts import alert_output_naming_anomaly

        alert_output_naming_anomaly(file_name=file_path.name, parsed_task=task_id)
    except Exception as e:  # noqa: BLE001 · canary 绝不反噬推送
        logger.debug(f"cowork_pusher · 命名 canary 异常(已吞)· {type(e).__name__}: {e}")


# 🗄️ 2026-10-18 退役(旧设计残留审计 F-12):DEC-160 交付延迟遥测(文件名 fire 时刻 vs push)对 D13 终稿名
#    `<task>-<日>-final.md` 结构上取不到 HHMM ⇒ 恒静(上次响 08-21 · 58 天);晚交付已由 `night_chain_status`
#    `late_min`(夜链各槽)与 `cowork_slot_watchdog`「· 迟 N min」承接 ⇒ 删函数 + 调用 + 卡,不留永远不响的仪器(铁律 38⑤)。


def _extract_title(content: str, task_id: str, suffix: str) -> str:
    """从 markdown 第 1 行 # 标题抽 · 否则用 task_id"""
    for line in content.split("\n"):
        line = line.strip()
        if line.startswith("# "):
            return line.lstrip("# ").strip()
    if suffix:
        return f"{task_id}({suffix})"
    return task_id


def _zh_title(title: str, task_id: str) -> str:
    """2026-11-01 用户:卡标题说中文 · H1 写了英文任务名时换成中文名 · 查不到照旧(纯函数)."""
    from src.feishu.final_render import TASK_ZH

    return title.replace(task_id, TASK_ZH[task_id], 1) if task_id in TASK_ZH else title


def _strip_slot_labels(lines: list[str]) -> list[str]:
    """手机上直接读的终稿卡(周会 · 周锚轻会 · 维护会)不印 `首屏①:` 这种槽位标签(纯函数)."""
    return [re.sub(r"^首屏[①②③][:：]", "", x) for x in lines]


def _is_real_marker(content: str, file_path: Path) -> bool:
    """⚠️ 2026-05-07 双因子防伪 · 真 marker 检测(防 LLM 伪写)

    真 marker 必须同时满足:
    ① marker 时间格式秒级精确(<!-- pushed: YYYY-MM-DDTHH:MM:SS -->)
    ② marker 时间不在未来 60s 之外(LLM 写未来时间是 100% 伪写指纹)
    ③ archived/<YYYY-MM>/<filename> 副本真存在(真 pusher 推完一定有副本)

    任一不满足 = LLM 伪写 marker · 返 False · 让 _push_one_file 强制重推。
    """
    # 因子 1+3:正则抽 marker 时间(秒级精确 · 不能整点 :00:00 全 0 但允许个别字段 0)
    m = _MARKER_TIME_RE.search(content[:300])
    if not m:
        return False
    try:
        marker_time = datetime.fromisoformat(m.group(1))
    except ValueError:
        return False

    # 因子 3(先算 · 最强防伪铁证:archived 真副本 LLM 造不出):archived/<YYYY-MM>/<filename> 存在
    # 用 marker 时间的年月找 archived 子目录(真 pusher _archive_file 用同一 _now_bj 的年月)
    archived_path = ARCHIVED_DIR / marker_time.strftime("%Y-%m") / file_path.name
    archived_exists = archived_path.exists()

    # 因子 2:marker 不在未来 60s 之外(LLM 写未来时间是伪写指纹)· 北京口径比对(DEC-157/TZ-03)
    # ⚠️ 过渡期容忍:DEC-156 前的历史文件 marker 是 UTC+10(+2h)· 若 archived 副本在 = 真 pusher
    # 推过(LLM 造不出副本)→ 判真(不因搬海外留下的 +2h 老 marker 误强制重推刷屏)。
    if marker_time > _now_bj() + timedelta(seconds=60) and not archived_exists:
        logger.warning(
            f"cowork_pusher · 伪 marker 检测 · file={file_path.name} · "
            f"marker_time={marker_time.isoformat()} 在未来且无 archived 副本 = LLM 假写"
        )
        return False

    if not archived_exists:
        logger.warning(
            f"cowork_pusher · 伪 marker 检测 · file={file_path.name} · "
            f"archived 副本不存在({archived_path.relative_to(ROOT)}) = LLM 假写"
        )
        return False

    # 全过 = 真 marker
    return True


def _check_format_compliance(content: str) -> tuple[bool, str]:
    """⚠️ DEC-082 钦定 · 飞书内容格式合规性 hard check

    返:(is_compliant, reject_reason)

    Reject 两类 LLM 散文/书信体漂移(SKILL.md 0.4 节软约束失效 · 走代码层):
    1. 标题(# 行)含 "致用户 / Buffett 致 / 私信 / 的信" 等书信体词
    2. 首句正文以 "用户," / "用户:" / "用户 ," 开头(私信感)

    全 task 适用 · LLM 同 SKILL.md 不同 round 输出风格剧烈不同(如 5/25 R4 round_1~4 散文 / round_5 结构化)
    强证明 SKILL.md 软约束失效 · 代码层 hard reject 是真治本。

    详见 docs/decisions/DEC-082-stop-patch-mode-and-code-enforce-sink-2026-05-25.md
    """
    lines = content.split("\n")
    title_line = ""
    first_text_line = ""

    # 找 title(第 1 个 # 行)和 首句正文(第 1 个非 marker/分隔符/标题的行)
    for line in lines[:30]:
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("<!--") or stripped.startswith("---"):
            continue
        if stripped.startswith("#"):
            if not title_line:
                title_line = stripped
            continue
        if not first_text_line:
            first_text_line = stripped
            break

    if title_line and _BANNED_TITLE_PATTERNS.search(title_line):
        return False, f"DEC-082 · 标题含书信体词 · title={title_line[:120]!r}"

    if first_text_line and _BANNED_TITLE_PATTERNS.search(first_text_line):
        return False, f"DEC-082 · 首句含书信体词 · first={first_text_line[:120]!r}"

    if first_text_line and _EPISTOLARY_OPENING_PATTERNS.match(first_text_line):
        return False, f"DEC-082 · 首句 '用户,' 开头 · 散文私信感 · first={first_text_line[:120]!r}"

    return True, ""


# ⚠️ DEC-082 G1 钦定(2026-05-25)· 飞书只推结论 · 完整报告用户回 Cowork session 看
# 触发:5/25 19:22 task_lhb_decode 飞书推 7+ 页报告 · 用户反馈"飞书只发结论 完整报告我回 cowork 看"
# 真因:原 _push_one_file 直接 content_lines[:50] 推完整 md 前 50 行 · 没提取"结论"段
# 治本:优先提取 "## 结论" / 【结论】 等 tag · 否则 fallback 前 12 行 · cap 12 行(原 50)
# 详见 docs/decisions/DEC-082-stop-patch-mode-and-code-enforce-sink-2026-05-25.md G1
_CONCLUSION_SECTION_TAGS = (
    "## 结论",
    "## 总结",
    "## 摘要",
    "## TL;DR",
    "## tl;dr",
    "## Tl;Dr",
    "## Conclusion",
    "## conclusion",
    "## Summary",
    "## summary",
)
_CONCLUSION_INLINE_TAGS = (
    "【结论】",
    "【判断】",
    "【总结】",
    "【摘要】",
    "**结论**",
    "**判断**",
    "**总结**",
)


def _extract_short_conclusion(content: str, max_lines: int = 12) -> tuple[list[str], int]:
    """⚠️ DEC-082 G1 · 提取飞书要推的"结论"段(替代原 content[:50] 全推)

    优先级:
    1. "## 结论" / "## TL;DR" / "## 摘要" 等 section tag → 提取段内容到下一个 ## 之前
    2. "【结论】" / "【判断】" 等 inline tag → 从 tag 行开始取 max_lines 行
    3. fallback → 取前 max_lines 行(剔除 marker / 分隔符 / DEC-082 anchor)

    返:(info_lines, total_content_lines)· info_lines 给飞书 push · total 给 footer 提示

    LLM 报告未来必含 "## 结论" 段(<=200 字)· _shared/HARD_RULES.md 第 6 节钦定 · 见 DEC-082 G2
    """
    from src.feishu.headline import SLOT_KEYS, is_conclusion_header, is_machine_line, parse_headline

    lines = content.split("\n")
    all_non_empty = [line for line in lines if line.strip()]
    total = len(all_non_empty)

    # 🔴 DEC-287 L-5(2026-10-13)· 优先 0 · 显式首屏块 `## 首屏` 三槽(契约住 `src/feishu/headline.py`)——
    #    不再靠节标题猜哪段是摘要;10-13 研判场 / 哨兵卡第一行印的是 `MR_STATUS: DONE` / `SEG_STATUS: DONE`。
    _head = parse_headline(content)
    if _head:
        return [f"首屏{k}:{_head[k]}" for k in SLOT_KEYS if k in _head][:max_lines], total

    # 优先 1 · section tag(## 结论 / ## 一 · 结论 / ## TL;DR ...)
    # 🔴 DEC-287 L-5:原只认 `## 结论` 开头,而研判场 / 哨兵 / 两场作战台终稿写 `## 一 · 结论`
    #    ⇒ 落兜底「前 6 行」(L3 §0-1)· 现同时认带序号的节头(`headline.is_conclusion_header`)。
    in_conclusion = False
    conclusion_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if is_machine_line(stripped):
            continue
        starts_conclusion = any(
            stripped.startswith(tag) for tag in _CONCLUSION_SECTION_TAGS
        ) or is_conclusion_header(stripped)
        if starts_conclusion:
            in_conclusion = True
            conclusion_lines.append(stripped)
            continue
        if in_conclusion:
            # 遇到下一个 ## 或 # section · 退出(但同名 conclusion section 不退出)
            if stripped.startswith("## ") or stripped.startswith("# "):
                break
            if stripped.startswith("---"):
                break
            if stripped:
                conclusion_lines.append(stripped)
            if len(conclusion_lines) >= max_lines:
                break
    if conclusion_lines:
        return conclusion_lines[:max_lines], total

    # 优先 2 · inline tag(【结论】 / 【判断】 ...)· 取该行 + 后续 max_lines-1 行
    for i, line in enumerate(lines):
        stripped = line.strip()
        if any(tag in stripped for tag in _CONCLUSION_INLINE_TAGS):
            sub_lines = [s.strip() for s in lines[i:] if s.strip()]
            return sub_lines[:max_lines], total

    # fallback · 前 max_lines 行(剔 marker / 分隔符 / DEC-082 anchor)
    fallback: list[str] = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("<!--") or stripped.startswith("---"):
            continue
        if is_machine_line(stripped):
            continue  # DEC-287 L-5:SEG_STATUS / MR_STATUS / H1 永不进卡面
        if stripped.startswith(">") and (
            "DEC-082" in stripped or "_shared/HARD_RULES" in stripped or "跨 task 共用" in stripped
        ):
            continue  # skip DEC-082 anchor 段
        fallback.append(stripped)
        if len(fallback) >= max_lines:
            break
    return fallback, total


# 🔴 DEC-218 追加拍板 ⑨(2026-09-05 · 步 11)· 三道 evening_recommendation 专用闸**整删**:
#   `_check_v8_required_fields`(DEC-085 v8 五字段)/ `_check_emit_recommendation`(0 推荐 hard floor ·
#   DEC-085 + DEC-128 A8)/ `_check_reductio_warning`(DEC-085 v8 reductio)。宿主 `evening_recommendation`
#   已随 DEC-171 v4 退役(2026-08-03),三道闸自那天起零命中 = 死代码;⑨ 表 #1 明写「0 推荐 hard floor …
#   死代码,步 11 删」。「宁愿没结果」已在 DEC-218 §0.3,怯懦的对冲是反向证据门(DEC-134),
#   推送器不再有任何「0 推荐」拦截(有意为之)。DEC-142 休市卡豁免 / DEC-112 U4.7 observe 豁免随之消失
#   (它们豁免的闸已不存在)。仍在的只有 DEC-082 格式闸(书信体)—— 它是全 task 通用的。


def _is_being_written(file_path: Path) -> bool:
    """文件最近修改 < _WRITE_QUIESCENCE_SECONDS 秒 = Cowork LLM 可能仍在写入(C1 防竞态)。"""
    try:
        age = time.time() - file_path.stat().st_mtime
    except OSError:
        return False
    return age < _WRITE_QUIESCENCE_SECONDS


def _strip_leading_marker(content: str) -> str:
    """剥掉首行 pusher marker(REJECTED/PUSHED)· 还原 LLM 原始内容供重判/重推(C1 Fix2)。"""
    if content.startswith(REJECTED_MARKER) or content.startswith(PUSHED_MARKER):
        nl = content.find("\n")
        return content[nl + 1 :] if nl != -1 else ""
    return content


def _passes_all_emit_checks(content: str, task_id: str) -> bool:
    """内容是否通过全部 emit 验证器 · 无副作用(不 log 不落档)。

    C1 Fix2 去粘滞用 · 复用 fresh 文件 reject 同源验证器(0 逻辑漂移)。
    DEC-218 ⑨(2026-09-05)后只剩 DEC-082 格式闸(v8 五字段 / 0 推荐 floor 随 evening 退役整删);
    `task_id` 参数保留签名兼容(四处调用 / 测试按名传)。
    """
    del task_id  # 唯一 task 专用闸已删 · 签名保留
    return _check_format_compliance(content)[0]


def _reject_or_wait(file_path: Path, content: str, task_id: str, reason: str) -> str:
    """不合规处理(C1 Fix1 防竞态):文件仍在写入 → 暂不 reject(等下轮);已稳定 → 真 reject 落档。

    治本竞态误拒:半成品不合规 ≠ 真不合规(可能还没写完)· 仅对静默稳定的文件才落 REJECTED_MARKER。
    重大变更需用户当场拍板(铁律 11)· 详见 DEC-117 C1 / DEC-104 ②B(粘滞 reject 升级)。
    """
    if _is_being_written(file_path):
        logger.debug(
            f"cowork_pusher · 文件仍在写入 · 暂缓判定(C1 防竞态)· file={file_path.name} task={task_id}"
        )
        return "skipped_writing"
    logger.warning(f"cowork_pusher · REJECT · file={file_path.name} task={task_id} reason={reason}")
    _persist_reject(file_path, content, reason)
    return "rejected"


# ⚠️ B2 治本(DEC-142 · 2026-06-20)· host 侧 postflight 确定性遥测(读权威 NTFS · 非阻断)
# 根因:postflight_check.py 原由 LLM 在沙箱 bash 跑 · 大中文报告挂载视图 stale/mid-char 截断 →
# 那次确定性校验等于没跑(退回 LLM 自检 · 即 postflight 当初要解决的"末尾自律不可靠")。
# 治本(DEC-141 §17.6 删层 · 用户拍板 host 非阻断遥测):pusher(host 原生 python · 读权威 NTFS ·
# 永不 stale)推送前把同一套确定性检查在权威内容上可靠跑一遍 · 结果记 telemetry log ·
# 🔴 绝不 reject(红线9 · 漏机会 > 骚扰 · 确定性降级为诚实遥测供用户/Claude 复盘)。
# 重大变更需用户当场拍板(铁律 11)· 详 docs/decisions/DEC-142-*.md §3 B2
_POSTFLIGHT_PATH = (
    ROOT / "cowork-projects-source" / "scheduled-tasks" / "_shared" / "postflight_check.py"
)
_TASKS_DIR = ROOT / "cowork-projects-source" / "scheduled-tasks"
_TELEMETRY_LOG = WATCH_DIR / "_postflight_telemetry.log"
_postflight_mod = None  # lazy load 缓存


def _load_postflight():  # type: ignore[no-untyped-def]
    """lazy 加载 postflight_check 模块(host 进程 · 其 ROOT/KB_ROOT 解析到权威 C:/trading-desk)."""
    global _postflight_mod
    if _postflight_mod is None and _POSTFLIGHT_PATH.exists():
        with contextlib.suppress(Exception):
            spec = importlib.util.spec_from_file_location("postflight_check_host", _POSTFLIGHT_PATH)
            if spec is not None and spec.loader is not None:
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                _postflight_mod = mod
    return _postflight_mod


def _calls_json_path(task_id: str, file_path: Path) -> Path:
    """§17.4 calls json 路径推导(`<task>_calls_<YYYYMMDD>.json`)· ymd 从文件名宽容解析(P1-3批C)."""
    parsed = parse_output_filename(file_path.name)
    ymd = parsed.ymd or _now_bj().strftime("%Y%m%d")
    # 盘中上午场终稿 `endgame_plan-<d>-am-final.md` 按文件名解析出的是 `endgame_plan`,而会话自报的清单
    # 按 Layer 2 任务名落 `endgame_plan_am_calls_<d>.json` ⇒ 不改这里,上午场的质检读的是下午场的清单(2026-10-11)
    if task_id == "endgame_plan" and parsed.suffix.startswith("am"):
        task_id = "endgame_plan_am"
    return WATCH_DIR / f"{task_id}_calls_{ymd}.json"


def _run_postflight_checks(file_path: Path, content: str, task_id: str) -> str | None:
    """postflight 全部检查复跑核心(P2-2 · 初评/终评共用 · 清单 = `postflight_check.run_all_checks`)· 无 manifest/异常返 None."""
    task_dir = _TASKS_DIR / task_id
    manifest_path = task_dir / "postflight_manifest.json"
    skill_path = task_dir / "SKILL.md"
    if not manifest_path.exists() or not skill_path.exists():
        return None  # 无 manifest 的 task(或 spec 已不在 scheduled-tasks/ 的退役 task)· 不遥测
    pf = _load_postflight()
    if pf is None:
        return None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        skill_md = skill_path.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return None

    calls_path = _calls_json_path(task_id, file_path)

    msgs: list[str] = []
    texts: dict[str, str] = {file_path.name: content}
    for pattern in manifest.get("extra_scan_globs", []):
        for p in ROOT.glob(str(pattern)):
            with contextlib.suppress(OSError):
                texts[str(p.relative_to(ROOT))] = p.read_text(encoding="utf-8")

    try:
        # 🔴 2026-09-17:清单唯一入口 `run_all_checks`(此前本处抄了一份 8 项清单,之后沙箱新增的
        #    六节 / watch_add 对账 / 月末档 / fired 必处置 / WebSearch fetch✓ / 否定存在句回执都没进来)
        results = pf.run_all_checks(
            manifest=manifest,
            skill_md=skill_md,
            report=content,
            texts=texts,
            calls_path=calls_path if calls_path.exists() else None,
            msgs=msgs,
            report_path=file_path,
        )
    except Exception as e:  # noqa: BLE001 · 遥测绝不能影响推送
        logger.warning(f"cowork_pusher · host-postflight 遥测异常(已吞 · 不影响推送)· {e}")
        return None

    failed = [k for k, v in results.items() if not v]
    return "PASS" if not failed else f"FAIL[{','.join(failed)}]"


def run_host_postflight_telemetry(file_path: Path, content: str, task_id: str) -> str | None:
    """B2(DEC-142)· host 权威读跑 postflight 确定性检查 · 非阻断 · 返 verdict str(无 manifest 返 None).

    绝不 reject/拦推(纯遥测)· 异常一律吞掉(遥测失败不能影响推送)。结果记 _TELEMETRY_LOG。
    ⚠️ P2-2(2026-07-19)· 本函数=【初评】(推卡时刻 · 时序不变):合规文件按 DEC-117 C1 立即推 ·
    修复循环晚于首次合规写入的任务(lhb 07-17 NKB 实证)初评只能评到中间版 → 终评
    _maybe_final_postflight 在后续扫描轮对已 pushed 文件复评一次(append FINAL 行 · 幂等)。
    """
    verdict = _run_postflight_checks(file_path, content, task_id)
    if verdict is None:
        return None

    # ⚠️ DEC-161 F4(2026-07-11)· skill 加载软核对(自报 skills_invoked vs 应调集合 · 红线9 不静默 ·
    # 非硬 fail · 只并进遥测行供复盘)· 读 PG 自报名单 fail-open · 无基线/异常返 None 不影响 verdict。
    skills_note: str | None = None
    with contextlib.suppress(Exception):  # 遥测绝不能影响推送
        from src.scheduler.skills_manifest import host_skills_telemetry

        skills_note = host_skills_telemetry(task_id)

    logger.info(f"cowork_pusher · host-postflight 权威遥测(非阻断)· {file_path.name} · {verdict}")
    with contextlib.suppress(OSError):
        skills_seg = f" · {skills_note}" if skills_note else ""
        line = (
            f"{_now_bj().isoformat(timespec='seconds')} · {task_id} · "
            f"{file_path.name} · {verdict}{skills_seg}\n"
        )
        with _TELEMETRY_LOG.open("a", encoding="utf-8") as fh:
            fh.write(line)
    return verdict


# ⚠️ P2-2 终评(2026-07-19 · verify_v4 P2-2 revision a-d 设计 · 用户拍板):
# 竞态铁证(07-17):lhb 推卡 21:25:25 后根文件 21:28:58 再改(+9.9KB · archived=推送版 57456B vs
# 终版 67370B);r4_consensus calls json 晚遥测 7min → 初评 FAIL[required_calls] 多为假 FAIL。
# 设计:a) 推卡时序完全不变(红线9 · 08:00 线零风险);b) 初评 FAIL 且 calls json 尚不存在 →
# DEC-157 卡内 FAIL 注入行本次不插(大概率收尾未完假 FAIL · 见 _push_one_file);c) 终评=后续扫描轮
# 对已 pushed 文件 · 满足(calls json 已存在 ∨ 距推送≥10min)∧(根文件 mtime 静默≥120s)∧
# (telemetry log 该文件无 FINAL 行)→ 复跑同套检查 append「… · FINAL:PASS/FAIL[…]」一行;
# 幂等全由文件系统状态推导(pushed marker + calls json 存在性 + log 内 FINAL 行判重)· 无内存态 ·
# 重启安全 · 每文件至多一条 FINAL;d) 终版漂移:根 mtime>archived mtime+60s 且 size 差>5% →
# FINAL 行追加「终版漂移 · 晚推送 N min 增 M KB · 飞书卡为中间版」只记录不重推(DEC-142 非阻断纪律)。
# 消费方(周审计/weekly)改读每文件最后一行。重大变更需用户当场拍板(铁律 11)。
_FINAL_EVAL_MIN_WAIT_MIN = 10.0  # calls json 未落时 · 距推送至少等待分钟数
# 终评只看近窗文件:根目录历史文件永久保留(Q1 A 方案死链治本)· 无上限回溯会在部署后首轮
# 对数百个存量文件补跑终评(telemetry 风暴 + output_globs 按今日占位必假 FAIL)→ 距推送 >24h 不评
_FINAL_EVAL_MAX_AGE_HOURS = 24.0
_FINAL_MARKER = "FINAL:"  # telemetry log 终评行判重锚
_DRIFT_MTIME_SLACK_SEC = 60.0  # 根 mtime 超 archived mtime 此秒数才算漂移候选
_DRIFT_SIZE_PCT = 0.05  # size 差 >5% 才算终版漂移


def _read_marker_time(content: str) -> datetime | None:
    """从文件首部抽真 pusher marker 时间(北京 naive · DEC-157)· 无/坏返 None."""
    m = _MARKER_TIME_RE.search(content[:300])
    if not m:
        return None
    try:
        return datetime.fromisoformat(m.group(1))
    except ValueError:
        return None


def _has_final_line(file_name: str) -> bool:
    """telemetry log 内该文件是否已有 FINAL 行(幂等判重锚 · 重启安全)· 读失败按已有(保守不重评)."""
    try:
        if not _TELEMETRY_LOG.exists():
            return False
        return f"· {file_name} · {_FINAL_MARKER}" in _TELEMETRY_LOG.read_text(encoding="utf-8")
    except OSError:
        return True  # 读不了 log 无法判重 → 保守跳过本轮(下轮再试)


def _final_drift_segment(file_path: Path, marker_time: datetime) -> str:
    """P2-2 d) 终版漂移检测 · 命中返「 · 终版漂移 …」段 · 未命中/无副本返 ''(fail-open)."""
    try:
        archived = ARCHIVED_DIR / marker_time.strftime("%Y-%m") / file_path.name
        if not archived.exists():
            return ""
        root_st, arch_st = file_path.stat(), archived.stat()
        if root_st.st_mtime <= arch_st.st_mtime + _DRIFT_MTIME_SLACK_SEC:
            return ""
        size_delta = root_st.st_size - arch_st.st_size
        if arch_st.st_size <= 0 or abs(size_delta) <= _DRIFT_SIZE_PCT * arch_st.st_size:
            return ""
        late_min = round((root_st.st_mtime - arch_st.st_mtime) / 60.0)
        kb = size_delta / 1024.0
        grow = f"增 {kb:.1f}KB" if size_delta >= 0 else f"减 {abs(kb):.1f}KB"
        return f" · 终版漂移 · 晚推送 {late_min}min {grow} · 飞书卡为中间版"
    except OSError:
        return ""


_FINAL_INPUT_QUIESCENCE_SEC = 120.0  # A22-P1-6 · 终评输入面(calls+extra_scan)静默秒数


def _mtime_silent(p: Path, sec: float) -> bool:
    """文件 mtime 距今 ≥ sec 秒(静默)· stat 失败按静默(fail-open · 不阻终评)."""
    try:
        return (time.time() - p.stat().st_mtime) >= sec
    except OSError:
        return True


def _final_inputs_quiescent(task_id: str, calls_path: Path | None) -> bool:
    """A22-P1-6(2026-07-23 FIX-6)· 终评输入面全静默判定.

    calls json(存在时)+ manifest extra_scan_globs 命中文件 mtime 全部静默
    ≥ _FINAL_INPUT_QUIESCENCE_SEC 才 True。manifest 读失败 → True(fail-open ·
    与 _run_postflight_checks 的 None 语义对齐 · 不因判定辅助卡死终评)。
    """
    if calls_path is not None and not _mtime_silent(calls_path, _FINAL_INPUT_QUIESCENCE_SEC):
        return False
    try:
        manifest_path = _TASKS_DIR / task_id / "postflight_manifest.json"
        if not manifest_path.exists():
            return True
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    for pattern in manifest.get("extra_scan_globs", []):
        try:
            hits = list(ROOT.glob(str(pattern)))
        except (OSError, ValueError):
            continue
        for p in hits:
            if not _mtime_silent(p, _FINAL_INPUT_QUIESCENCE_SEC):
                return False  # 草稿仍在改(industry 07-22 pe_static 评到 21:53 草稿案)
    return True


def _maybe_final_postflight(file_path: Path) -> str | None:
    """P2-2 c) 终评 · 对已 pushed 文件复评一次 · 幂等全由文件系统状态推导 · 绝不重推/reject.

    返 FINAL verdict(未到条件/已终评/无 manifest 返 None)。任何异常由调用方吞(fail-open)。
    """
    try:
        content = file_path.read_text(encoding="utf-8")
    except OSError:
        return None
    if PUSHED_MARKER not in content[:200]:
        return None
    marker_time = _read_marker_time(content)
    if marker_time is None:
        return None
    if (_now_bj() - marker_time).total_seconds() > _FINAL_EVAL_MAX_AGE_HOURS * 3600.0:
        return None  # 历史存量文件(根永久保留)不回溯终评 · 防部署后首轮风暴
    task_id, _suffix = _parse_filename(file_path.name)
    task_dir = _TASKS_DIR / task_id
    if not (task_dir / "postflight_manifest.json").exists() or not (task_dir / "SKILL.md").exists():
        return None  # 无 manifest task 不遥测(与初评一致)
    if _has_final_line(file_path.name):
        return None  # 已终评(每文件至多一条 FINAL)
    if _is_being_written(file_path):
        return None  # 根文件 mtime 静默期内(LLM 可能仍在写)· 等下轮
    calls_path = _calls_json_path(task_id, file_path)
    calls_exists = calls_path.exists()
    if (
        not calls_exists
        and (_now_bj() - marker_time).total_seconds() < _FINAL_EVAL_MIN_WAIT_MIN * 60.0
    ):
        return (
            None  # calls json 未落且距推送 <10min · 等下轮(会话死亡不写 calls json 时 10min 兜底)
        )
    if not _final_inputs_quiescent(task_id, calls_path if calls_exists else None):
        return None
    body = _strip_leading_marker(content)
    verdict = _run_postflight_checks(file_path, body, task_id)
    if verdict is None:
        return None
    drift_seg = _final_drift_segment(file_path, marker_time)
    logger.info(
        f"cowork_pusher · host-postflight 终评(P2-2 · 非阻断)· {file_path.name} · "
        f"{_FINAL_MARKER}{verdict}"
    )
    with contextlib.suppress(OSError):
        line = (
            f"{_now_bj().isoformat(timespec='seconds')} · {task_id} · "
            f"{file_path.name} · {_FINAL_MARKER}{verdict}{drift_seg}\n"
        )
        with _TELEMETRY_LOG.open("a", encoding="utf-8") as fh:
            fh.write(line)
    # P2-3②(2026-07-19)· 终评后连续 FAIL 升级检查(fail-open · 每日≤1 卡)
    _check_consecutive_final_fail(task_id)
    return verdict


# ⚠️ P2-3②(2026-07-19 · verify_v4 P2-3 revision · 用户拍板)· FINAL 行连续 FAIL 升级:
# endgame 07-13/14/16/17 四天全 FAIL[required_calls] 无任何升级/接管机制(遥测行只 append 无消费方)。
# 治本:终评后读 telemetry log 同 task FINAL 行 · 连续 ≥3 个【交易日】FAIL → 独立标题告警卡
# 「⚙️ postflight 连续 FAIL · <task>」(每日≤1 张 · 复用 DEC-160 节流范式 · 与「⛔ 环断」卡区分)。
# 按交易日不按自然日判连续(周末无行 · chain_risks ③)。
_FINAL_FAIL_STREAK_DAYS = 3


def _final_verdicts_by_date(task_id: str) -> dict[str, str]:
    """telemetry log → {YYYY-MM-DD: 该日最后一条 FINAL verdict}(仅该 task)· 读失败返 {}."""
    out: dict[str, str] = {}
    try:
        if not _TELEMETRY_LOG.exists():
            return out
        for raw in _TELEMETRY_LOG.read_text(encoding="utf-8").splitlines():
            parts = [p.strip() for p in raw.split(" · ")]
            if len(parts) < 4 or parts[1] != task_id:
                continue
            if not parts[3].startswith(_FINAL_MARKER):
                continue
            out[parts[0][:10]] = parts[3][len(_FINAL_MARKER) :]
    except OSError:
        return {}
    return out


def _check_consecutive_final_fail(task_id: str, *, is_td=None) -> None:  # type: ignore[no-untyped-def]
    """P2-3② · 同 task FINAL 行连续 FAIL ≥3 个交易日 → 升级卡(fail-open · 绝不反噬推送主链).

    is_td 可注入(单测)· 生产默认 src.calendar.is_trading_day(日历缺年度会 raise → 本函数吞)。
    任一近端交易日无 FINAL 行或为 PASS = 连续性断 · 不升级。
    """
    try:
        verdicts = _final_verdicts_by_date(task_id)
        if not verdicts:
            return
        if is_td is None:
            from src.calendar import is_trading_day as is_td  # noqa: PLC0415

        day = _now_bj().date()
        streak: list[str] = []
        for _ in range(30):  # 上限 30 自然日 · 防日历异常死循环
            if len(streak) >= _FINAL_FAIL_STREAK_DAYS:
                break
            if is_td(day):
                v = verdicts.get(day.isoformat())
                if v is None or not v.startswith("FAIL"):
                    return  # 该交易日无 FINAL 行 / PASS → 连续性断
                streak.append(day.isoformat())
            day -= timedelta(days=1)
        if len(streak) < _FINAL_FAIL_STREAK_DAYS:
            return
        from src.feishu.alerts import alert_postflight_consecutive_fail

        alert_postflight_consecutive_fail(task_id=task_id, dates=list(reversed(streak)))
    except Exception as e:  # noqa: BLE001 · 升级检查绝不反噬推送主链
        logger.debug(f"cowork_pusher · 连续 FAIL 升级检查异常(已吞)· {type(e).__name__}: {e}")


def _push_one_file(file_path: Path) -> str:
    """推 1 个文件 · 返 'pushed' / 'failed' / 'already_pushed' / 'already_rejected' /
    'rejected' / 'skipped_placeholder' / 'skipped_writing'

    ⚠️ Q1 A 方案(2026-05-04):marker 防重扫
    - 文件首行已含 PUSHED_MARKER + 双因子全过(2026-05-07) → return 'already_pushed'
    - 推送成功 → 写 marker 到文件首行 + 返 'pushed'
    - 推送失败 → 不写 marker · 返 'failed' · run_pusher move failed/

    ⚠️ DEC-082 钦定(2026-05-25):格式 hard reject
    - 标题/首句含书信体词 → return 'rejected' · move failed/ · log warning
    - 不重试 · 重试结果一样(LLM 已写完 reject 也不会重生成)

    ⚠️ C1 治本(DEC-117 · 2026-06-05):
    - Fix1 防竞态:不合规但 mtime 仍在静默期内(LLM 可能没写完)→ 'skipped_writing'(暂不 reject)
    - Fix2 去粘滞:已 reject 的文件剥 marker 重判当前验证器 · 现合规 → 重推(救历史卡);仍不合规 → 静默跳过
    """
    # ⚠️ 2026-08-10 治本 · **中间产物不是卡**(周复盘 2026-08-09 执行偏差 5 引出 · 真核后打击面远大于其自述)
    #
    # 症状:`weekly_review_checkpoint_20260809.md` 明明按 HARD_RULES §17.5.2 用了下划线命名
    # 「防 pusher 误推卡」,首行仍被写进 `<!-- pushed: 2026-08-09T18:28:46 -->`。
    # 真核 var/cowork_outputs:**checkpoint + draft 共 68 个中间文件从 2026-07-27 起全被推过**,
    # `industry_chain_research_draft_20260809` 还被推了**两次**(双 marker)。
    #
    # 根因是**规则与代码各走各的**:§17.5.2 那条写于「解析只认 `-YYYYMMDD-` 横杠日期」的年代,
    # 而 2026-07-19 P1-3批C 为接住 `evening_recommendation_20260717.md` 把解析改成**宽容双认
    # 下划线变体** —— 于是「用下划线就能避开」当天就失效了,没人知道。
    # `_canary_unknown_task` 其实一直在响(`weekly_review_checkpoint` 不是已知 task 目录),
    # 但 canary 是 fail-open 遥测,**响了不拦** ⇒ 又一例「检测有了 ≠ 问题治了」(DEC-173 §16)。
    #
    # ⇒ 判据改成**按产物类型**而不是按命名花样:checkpoint / draft / fsprobe 是过程件,
    #   两种分隔符都认(`endgame_plan-20260804-checkpoint.md` 与 `weekly_review_checkpoint_....md`)。
    # ⛔ 这不是「限推送数量」(v7.1 违规铁律 3):被排除的是**从来就不该成卡的过程件**,
    #   正式产物一张不少;过程件仍**完整落盘**且路径可达(违规铁律 5 中间过程必须可达)。
    if _INTERMEDIATE_ARTIFACT_RE.search(file_path.stem):
        logger.debug(f"cowork_pusher · 中间产物不推卡 · {file_path.name}(落盘保留 · 可达)")
        return "skipped_intermediate"

    try:
        content = file_path.read_text(encoding="utf-8")
    except Exception as e:
        logger.warning(f"cowork_pusher · 读文件失败 {file_path.name} · {type(e).__name__}: {e}")
        return "failed"

    # ⚠️ Q1 A 方案 + 2026-05-07 双因子防伪 · 真核对 marker 防重扫
    # 重大变更需用户当场拍板(铁律 11)
    if PUSHED_MARKER in content[:200] and _is_real_marker(content, file_path):
        return "already_pushed"

    if _is_final_output(file_path.name):
        from src.feishu.final_render import final_status_token

        _status = final_status_token(content)
        if _status is not None and _status != "DONE":
            logger.info(
                f"cowork_pusher · 终稿首行 {_status} ≠ DONE · 还在写 · 暂不推 · {file_path.name}"
            )
            return "skipped_writing"
        if _is_being_written(file_path):
            logger.info(
                f"cowork_pusher · 终稿 DONE 但 mtime < {_WRITE_QUIESCENCE_SECONDS}s · 等任务 postflight 收尾 · 暂不推 · {file_path.name}"
            )
            return "skipped_writing"

    task_id, suffix = _parse_filename(file_path.name)
    # ⚠️ P1-3批C(2026-07-19)· 文件名契约 canary(fail-open · 未知 task_id 遥测+每日≤1 软告警)
    _canary_unknown_task(file_path, task_id)

    if REJECTED_MARKER in content[:200]:
        clean = _strip_leading_marker(content)
        if _passes_all_emit_checks(clean, task_id):
            logger.info(f"cowork_pusher · 去粘滞重推(历史 reject→现合规)· {file_path.name}")
            content = (
                clean  # 用干净 body 继续(下方验证器全 PASS → push · 旧 reject marker 被 clean 抹掉)
            )
        else:
            return "already_rejected"  # 仍不合规 · 静默(DEC-104 防刷屏不回归)

    # ⚠️ 2026-06-01 治本(P2)· 短占位 stub 不推飞书(等真内容同名覆盖后再推 · 去"基础设施失败占位"噪声)
    if len(content) < 600 and any(mk in content[:400] for mk in _PLACEHOLDER_MARKERS):
        logger.info(f"cowork_pusher · 占位 stub 跳过(不推飞书 · 等真内容覆盖)· {file_path.name}")
        return "skipped_placeholder"

    # ⚠️ DEC-082 钦定(2026-05-25)· 飞书格式 hard reject · 治 LLM 散文/书信体漂移
    # ⚠️ C1 Fix1(DEC-117)· 经 _reject_or_wait:仍在写入则暂缓(防竞态)· 已稳定才真 reject
    # 重大变更需用户当场拍板(铁律 11)
    is_compliant, reject_reason = _check_format_compliance(content)
    if not is_compliant:
        return _reject_or_wait(file_path, content, task_id, f"DEC-082 {reject_reason}")

    # DEC-218 ⑨(2026-09-05):此处原有 DEC-085 v8 五字段 / 0 推荐 floor / reductio 三道 evening 闸,随宿主退役整删。

    priority = _TASK_PRIORITY.get(task_id, "data")  # 未知 task → data 兜底
    template, urgency, emoji = _PRIORITY_MAP[priority]

    title = _extract_title(content, task_id, suffix)
    title = _zh_title(title, task_id)
    # 🔴 DEC-218 D13(2026-09-05 · 步 11)· 终稿 = 一张卡:标题 + **十秒摘要** + HTML 附件(全文六节)
    is_final = _is_final_output(file_path.name)
    slot = _final_slot_label(suffix) if is_final else ""
    if is_final and task_id == "endgame_plan":
        # 两场作战台终稿各一张摘要卡进手机(用户 12-04 00:47)⇒ 标题分得出上午场 / 下午场(终稿 H1 已写就不重复)
        from src.feishu.final_pages import slot_zh

        sz = slot_zh(task_id, slot)
        if sz not in title:
            title = f"{title}({sz})"
    elif slot:
        title = f"{title}({slot})"
    # 2026-10-09:终稿 H1 自带图标(哨兵「# 🛡️ 隔夜哨兵终稿」)时不再重复加 ⇒ 卡标题原印「🛡️ 🛡️ …」
    title_with_emoji = (title if title.lstrip().startswith(emoji) else f"{emoji} {title}")[:200]

    # ⚠️ DEC-082 G1 钦定(2026-05-25)· 飞书只推结论 · 完整报告用户回 Cowork 看
    # 替代原 content_lines[:50] 全推 · 优先提取 "## 结论" / 【结论】 tag · 否则前 12 行
    # D13:终稿卡面只放十秒摘要(结论段前几行),全文在 HTML 附件;非终稿照旧 12 行
    info_lines, total_content_lines = _extract_short_conclusion(
        content, max_lines=_FINAL_SUMMARY_LINES if is_final else 12
    )
    if not info_lines:
        logger.info(f"cowork_pusher · 跳过空文件 {file_path.name}")
        return "failed"

    if is_final:
        if task_id not in FINAL_FILE_TIER_TASKS:
            info_lines = _strip_slot_labels(info_lines)
        info_lines.append(
            f"📎 终稿全文({total_content_lines} 行 · 原文一字不删)在全文网页最后的折叠里(卡上「看全文」打开云盘网页 ·"
            " 云盘没放成时网页版作为附件跟发)"
        )
    elif total_content_lines > len(info_lines):
        info_lines.append(
            f"📁 完整 {total_content_lines} 行报告 · 仓库文件 · `{file_path.relative_to(ROOT)}`"
        )

    guidance = [
        f"📌 来源:定时任务 `{task_id}`(Claude Code){f' · suffix={suffix}' if suffix else ''}",
        (
            f"📎 终稿:`{file_path.relative_to(ROOT)}` · 网页进飞书云盘「任务 / 月份」(路 D · 读回核权限)· 次日归档 archived/(DEC-218 D13)"
            if is_final
            else f"📁 完整报告:`{file_path.relative_to(ROOT)}`(仓库文件 · 详细分析在文件里)"
        ),
    ]

    # 2026-10-18(审计 E-10):Cowork 载体随 DEC-258 / 266 退役 · 定时任务 = Claude Code 本地任务
    action_block = f"**任务来源**:`{task_id}`(Claude Code 定时任务)"

    # ⚠️ DEC-157(2026-07-01 · P1-4)· postflight 前移到发卡前 · FAIL 时卡内醒目标注(此前仅落 telemetry
    # 非阻断 → 用户收到劣质卡毫不知情 · 反偷懒五件套形同虚设)。仍非阻断:FAIL 也照推(漏机会>骚扰)·
    # 只加一行可见告警让用户知情。异常已吞(遥测绝不影响推送)。
    # ⚠️ P2-2 b)(2026-07-19 · DEC-157 注入条件收紧):初评 FAIL 且 calls json 尚不存在 →
    # 大概率=收尾未完的假 FAIL(本周 race-FAIL 主型即 FAIL[required_calls] · lhb/r4_consensus 铁证)·
    # 本次不插注入行 · 真 FAIL 由终评 FINAL 行 + P2-3② 连续 FAIL 升级卡兜底。
    pf_verdict = run_host_postflight_telemetry(file_path, content, task_id)
    if pf_verdict and pf_verdict.startswith("FAIL"):
        calls_exists = False
        with contextlib.suppress(Exception):
            calls_exists = _calls_json_path(task_id, file_path).exists()
        if calls_exists:
            info_lines.insert(
                0,
                f"⚠️ 本卡未过质检 postflight · {pf_verdict} · 内容可能缺项(缺 required_calls=漏落库 / "
                f"kb=漏引知识库 / checklist=自检未齐)· 参考时留意",
            )

    try:
        payload = CardPayload(
            template=template,  # type: ignore[arg-type]
            urgency=urgency,  # type: ignore[arg-type]
            title=title_with_emoji,
            info_lines=info_lines,
            guidance=guidance,
            project_action_block=action_block,
        )
    except Exception as e:
        logger.warning(
            f"cowork_pusher · CardPayload 构造失败 {file_path.name} · "
            f"{type(e).__name__}: {str(e)[:200]}"
        )
        return "failed"

    final_tier = FINAL_FILE_TIER_TASKS.get(task_id) if is_final else None
    # 🔴 全盘复盘 12-03 · 路 D(行为表 D-3):终稿网页**先上传飞书云盘**(读回核权限)⇒ 摘要卡带「看全文」按钮指向云盘文件;
    #    上传不成 ⇒ 摘要卡照发、卡上写「网页版是下一条附件」并照旧发网页附件(兜底 · 不静默)+ 推运维卡。
    pub: _FinalPub | None = None
    if is_final:
        pub = _publish_final_html(file_path, task_id, suffix, title)
        if pub is not None:
            payload = payload.model_copy(
                update={
                    "view": final_summary_view(
                        pub, task_id=task_id, suffix=suffix, info_title="十秒摘要(终稿结论段原文)"
                    )
                }
            )
    try:
        if final_tier:
            send_card(payload, tier=final_tier)
        else:
            send_card(payload)
        logger.info(
            f"cowork_pusher · OK · file={file_path.name} task={task_id} "
            f"priority={priority} info_lines={len(info_lines)}"
        )
        # ⭐ 2026-08-28(用户提出)· 卡片之后补发**源文件附件**:卡有 30KB 硬上限,
        #    而报告原文常几万字符 ⇒ 手机上看到的永远是半份结论。开关默认关(config)。
        #    ⚠️ 放在 marker 回写**之前**、send_card **之后**:卡是业务、附件是便利,
        #    附件全程 best-effort 不抛,绝不让卡进重试队列(那会造成重复卡)。
        if is_final:
            url = pub.url if pub is not None else None
            # 研判场终稿 ⇒ 研判场线卡首屏;庭终稿 ⇒ 庭结论卡;哨兵终稿 ⇒ 晨间底图卡(三张都进手机 · 卡上「看全文」= 云盘网页 · best-effort)
            _push_headline_cards(file_path, content, task_id, full_url=url)
            if pub is not None and url is None and pub.html_path is not None:
                # 上传不成 ⇒ 网页附件兜底:有手机卡的三份跟在各自卡后 · 摘要卡本身进手机的(两场作战台 · 周会等)跟在摘要卡后
                if task_id in HEADLINE_HTML_TASKS:
                    _send_headline_html(pub.html_path, task_id)
                elif final_tier is None:
                    _send_final_html_attachment(pub.html_path, task_id, payload)
            if pub is not None and url is None:
                _alert_drive_fail(file_path, task_id, suffix, pub)
        else:
            _maybe_attach_source(file_path, payload)
        # ⚠️ DEC-157 · postflight 已在发卡前跑(FAIL 注入卡内 · 见上)· 此处不再重复
        # ⚠️ Q1 A 方案 · 推完写 marker 到文件首行 · 防 60s 后 cron 重扫(2026-05-04)
        # 用 write_bytes 强制 LF(防 CRLF Cowork 破坏 · feedback_skill_md_lf_only_no_crlf 铁律)
        # 2026-09-18 · 把 postflight 结论写进 marker:庭读研判场终稿 / 哨兵读庭终稿时首行即见
        #   `postflight:FAIL[citation_classes,…]`,对应段按缺位处理 —— 没有这一行,下游只能把上游当齐全的
        pf_seg = f" · postflight:{pf_verdict}" if pf_verdict else ""
        marker_line = f"{PUSHED_MARKER} {_now_bj().isoformat(timespec='seconds')}{pf_seg} -->\n"
        # `#733`:回写用**此刻**磁盘上的内容,不用读文件那一刻的快照 —— 推送期间任务若补写了内容,快照回写等于把它删掉
        body = content
        try:
            fresh = _strip_leading_marker(file_path.read_text(encoding="utf-8"))
            if fresh != content:
                logger.warning(
                    f"cowork_pusher · 推送期间终稿被任务改写(+{len(fresh) - len(content)} 字)· marker 回写保留新内容 · {file_path.name}"
                )
                body = fresh
        except OSError:
            pass
        new_content = marker_line + body
        file_path.write_bytes(new_content.encode("utf-8"))
        return "pushed"
    except Exception as e:  # noqa: BLE001 · 失败不抛 · 移 failed/
        logger.warning(
            f"cowork_pusher · 推送失败 {file_path.name} · {type(e).__name__}: {str(e)[:200]}"
        )
        return "failed"


def _archive_file(
    file_path: Path,
    success: bool,
    marker_time: datetime | None = None,
) -> None:
    """成功 → copy2 到 archived/<YYYY-MM>/(根**当日**保留 · 次日 `_purge_root` 清)· 失败 → move failed/

    DEC-218 D13(2026-09-05)取代 2026-05-04「根目录永久保留」:防重扫仍靠 PUSHED_MARKER + archived 副本
    (双因子防伪),根目录只留到次日 12:00 北京(08:50 / 09:15 读方之后)。

    ⚠️ 2026-05-07 P0 修复跨月边界 bug:
    - 原用 date.today() · 但 5/31 23:59:59 写 marker + 6/1 00:00 archive 时
      date.today() = 6/1 · 副本进 archived/2026-06/ 但 marker 时间是 2026-05
    - 重扫时 _is_real_marker 用 marker_time.strftime("%Y-%m") = '2026-05' 找副本
    - archived/2026-05/ 没副本 → 双因子失败 → 强制重推
    - 真治本:接受 marker_time 参数 · 用 marker 时间的年月作 archive 子目录 · 跟 _is_real_marker 对齐
    """
    # marker_time 兼容旧调用(失败场景没 marker · 用 today)
    if marker_time is None:
        marker_time = _now_bj()
    target_dir = ARCHIVED_DIR / marker_time.strftime("%Y-%m") if success else FAILED_DIR
    target_dir.mkdir(parents=True, exist_ok=True)

    target_path = target_dir / file_path.name
    # 同名文件冲突 → 加时间戳
    if target_path.exists():
        ts = _now_bj().strftime("%H%M%S")
        target_path = target_dir / f"{file_path.stem}-{ts}{file_path.suffix}"

    try:
        if success:
            # ⚠️ Q1 A · copy2 保留根 · 死链真治本(2026-05-04)
            shutil.copy2(str(file_path), str(target_path))
            logger.info(
                f"cowork_pusher · 复制 {file_path.name} → {target_path.relative_to(ROOT)}(根保留)"
            )
        else:
            # 失败仍 move 到 failed/(避免根目录积累失败文件被反复重试)
            shutil.move(str(file_path), str(target_path))
            logger.info(
                f"cowork_pusher · 失败移动 {file_path.name} → {target_path.relative_to(ROOT)}"
            )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"cowork_pusher · 归档失败 {file_path.name} · {type(e).__name__}: {e}")


def _persist_reject(file_path: Path, content: str, reason: str) -> None:
    """治本(B) 2026-06-01:reject 文件根保留(Cowork preview 不死链)+ copy failed/ 留档。

    原行为 = run_pusher 对 reject 调 _archive_file(success=False) 即 shutil.move 走根文件 →
    Cowork preview 链接死链(用户点不开)。本函数改为:
    ① 写 REJECTED_MARKER 到根文件首行(LF · 防 CRLF)· 下次扫描见 marker → already_rejected 跳过
       (不再每 60s 重扫 re-reject log 刷屏 · 也不重复 copy)
    ② copy2 到 failed/ 留失败档(供事后排查)· 根文件保留 → preview 永远可点
    marker 同时把 reject 原因写进报告首行 · 用户一眼知道为何没推飞书。
    重大变更需用户当场拍板(铁律 11)· 见本轮审计(B)。
    """
    # ① 写 reject marker 到根首行(根保留 · LF 防 CRLF 破坏 Cowork 解析)
    try:
        marker = (
            f"{REJECTED_MARKER} {reason[:140]} @ {_now_bj().isoformat(timespec='seconds')} -->\n"
        )
        file_path.write_bytes((marker + content).encode("utf-8"))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"cowork_pusher · reject marker 写入失败 {file_path.name} · {e}")
    # ② copy2 到 failed/ 留档(不 move · 根保留)
    try:
        FAILED_DIR.mkdir(parents=True, exist_ok=True)
        target = FAILED_DIR / file_path.name
        if target.exists():
            ts = _now_bj().strftime("%H%M%S")
            target = FAILED_DIR / f"{file_path.stem}-{ts}{file_path.suffix}"
        shutil.copy2(str(file_path), str(target))
        logger.info(
            f"cowork_pusher · reject 留档(根保留 · preview 可点)· "
            f"{file_path.name} → {target.relative_to(ROOT)}"
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"cowork_pusher · reject 留档失败 {file_path.name} · {e}")


def _alert_failed_push(file_path: Path, task_id: str) -> None:
    """DEC-157(2026-07-01 · P1-5)· 卡投递永久失败(move failed/)时推一张告警卡 · 治静默丢卡.

    此前:send_card 永久错(卡>30KB / 凭据失效 / 230xxx)→ 移 failed/ 仅 log · 用户毫不知情永久丢卡
    (failed/ 里 evening 5/29·6/1·6/22·6/24 多份历史实证)。治本:推一张最小告警卡(单次尝试 · 失败仅 log
    不递归 · 防飞书全挂刷屏)· 告警卡体小 · 原卡因过大/内容永久错时告警仍大概率送达。
    """
    try:
        payload = CardPayload(
            # 投递故障=系统类(D 正名后归位 · DEC-200 §5.6)
            template="D",  # type: ignore[arg-type]
            urgency="urgent",  # type: ignore[arg-type]
            title=f"⚠️ 卡投递失败(永久错)· {task_id}",
            info_lines=[
                f"📛 一张卡未能推送给你 · 已存 failed/ · task=`{task_id}`",
                f"📁 `{file_path.name}`· 查 var/cowork_outputs/failed/ 或回 Cowork session",
                "疑因:飞书凭据过期 / 卡体>30KB / 内容永久错 · 请排查(治 DEC-157 P1-5 静默丢卡)",
            ],
            guidance=["本告警仅单次尝试 · 若连它也没收到 = 飞书链路全断(查 keyring/网络)"],
            project_action_block=f"**投递失败**:`{task_id}`(永久错 · 非瞬时错队列)",
        )
        send_card(payload)
        logger.warning(f"cowork_pusher · 已推「投递失败」告警卡 · {file_path.name}")
    except Exception as e:  # noqa: BLE001 · 告警本身失败仅 log(不递归自我告警)
        logger.warning(
            f"cowork_pusher · 「投递失败」告警卡也发送失败(不递归)· {file_path.name} · "
            f"{type(e).__name__}: {str(e)[:120]}"
        )


def _normalize_future_dated(f: Path) -> Path:
    r"""文件名日期在北京今天之后 ⇒ 改名为北京今天(ISSUE-47 · 本地翻日误写)· fail-open.

    只动**未来**日期(过去日期是合法的补推/历史件);目标已存在加 `-dup` 防覆盖;
    改名失败原样返回(绝不反噬推送主链)。telemetry 记一行供 canary 面复盘。
    解析走 `src/core/output_naming` 单一真相 —— 首版自带一份 \d{8} regex,
    被 P1-3 契约守卫当场判红(同一概念两份实现),本注释即认错记录。
    """
    try:
        parsed = parse_output_filename(f.name)
        if not (parsed.is_canonical and parsed.ymd):
            return f
        today_bj = _now_bj().strftime("%Y%m%d")
        if parsed.ymd <= today_bj:
            return f
        dest = f.with_name(f.name.replace(f"-{parsed.ymd}-", f"-{today_bj}-", 1))
        if dest == f:  # 无 HHMM 段的形态(-YYYYMMDD-skip 等)
            dest = f.with_name(f.name.replace(f"-{parsed.ymd}", f"-{today_bj}", 1))
        if dest.exists():
            dest = dest.with_name(dest.stem + "-dup" + dest.suffix)
        f.rename(dest)
        logger.warning(f"cowork_pusher · 未来日期归一(ISSUE-47 本地翻日)· {f.name} → {dest.name}")
        with contextlib.suppress(OSError), _TELEMETRY_LOG.open("a", encoding="utf-8") as fh:
            fh.write(
                f"{_now_bj().isoformat(timespec='seconds')} · _future_date_normalize · "
                f"{f.name} → {dest.name}\n"
            )
        return dest
    except Exception as e:  # noqa: BLE001 · 归一绝不反噬推送
        logger.debug(f"cowork_pusher · 未来日期归一异常(已吞)· {type(e).__name__}: {e}")
        return f


#: 终稿卡面十秒摘要的行数上限(D13:标题 + 十秒摘要 + 附件)
_FINAL_SUMMARY_LINES = 6


def _is_final_output(filename: str) -> bool:
    """`<task>-<YYYYMMDD>-final.md` / `-am-final.md`(D13 终稿 · ⑧ 第二份)· 判定在 `src/feishu/final_render`."""
    from src.feishu.final_render import is_final_name

    return is_final_name(filename)


def _final_slot_label(suffix: str) -> str:
    from src.feishu.final_render import slot_label

    return slot_label(suffix)


FINAL_FILE_TIER_TASKS: dict[str, str] = {
    "mainline_review": "file",  # 手机上 = 研判场结论首屏
    "daily_council": "file",  # 庭终稿全文(G-1 ③)· 手机上 = 「庭结论」卡(D.12 M6)+ 晨间底图卡
    "overnight_sentinel": "file",  # 手机上 = 晨间底图卡(L3 §3.1:取代卡一卡面 · 键 battle_face)
}


HEADLINE_HTML_TASKS: frozenset[str] = frozenset(
    {"mainline_review", "daily_council", "overnight_sentinel"}
)


def headline_html_uuid(html_path: Path, task_id: str, body: bytes) -> str:
    """附件幂等键(飞书 uuid ≤50 字符 · 2026-10-14 实测超长报 99992402)· 同一份 HTML 同键,重渲内容变了键就变."""
    import hashlib

    from src.core.output_naming import parse_output_filename

    ymd = parse_output_filename(html_path.name).ymd or "nd"
    tag = hashlib.sha1(body).hexdigest()[:8]
    return f"html-{task_id[:18]}-{ymd}-{tag}"[:50]


def _send_headline_html(html_path: Path, task_id: str) -> bool:
    """终稿 HTML 作为附件跟在手机卡之后发 · 全程 best-effort(附件绝不反噬推卡主链)."""
    try:
        from src.feishu.attach import send_source_file

        ok = send_source_file(
            html_path,
            idempotency_uuid=headline_html_uuid(html_path, task_id, html_path.read_bytes()),
        )
        logger.info(
            f"cowork_pusher · 终稿 HTML 跟卡 {'已发' if ok else '附件失败(卡已推)'} · "
            f"{html_path.relative_to(ROOT)}"
        )
        return bool(ok)
    except Exception as e:  # noqa: BLE001 · 附件绝不反噬推卡主链
        logger.warning(f"cowork_pusher · 终稿 HTML 跟卡异常(已吞)· {type(e).__name__}: {e}")
        return False


def _push_headline_cards(
    file_path: Path, content: str, task_id: str, *, full_url: str | None = None
) -> None:
    """DEC-287 L-5 · 终稿推出后补推手机档新卡(best-effort · 失败只 log · 绝不反噬终稿主链)."""
    try:
        from src.core.output_naming import parse_output_filename

        ymd = parse_output_filename(file_path.name).ymd
        if not ymd:
            return
        iso = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
        if task_id == "mainline_review":
            from src.fetch.desk_face_cards import push_mainline_headline

            st = push_mainline_headline(content, iso, full_url=full_url)
            logger.info(f"cowork_pusher · 研判场线卡首屏 · {st} · 庭日 {iso}")
        elif task_id == "daily_council":
            # D.12 M6(W0 定):庭终稿全文进文件,手机上保一张「庭结论」= 结论段十秒摘要 + 作战计划几行(环境档 · 持仓剧本 · 恐慌腿 · W7b)
            from src.fetch.desk_face_cards import push_council_headline

            st = push_council_headline(content, iso, full_url=full_url)
            logger.info(f"cowork_pusher · 庭结论卡 · {st} · 庭日 {iso}")
        elif task_id == "overnight_sentinel":
            from datetime import date as _date

            from src.calendar import trade_calendar as _tc
            from src.fetch.desk_face_cards import push_battle_face

            d = _date.fromisoformat(iso)
            if not _tc._CALENDAR_IN_MEMORY:
                _tc.load_calendar_into_memory([d.year])
            if not _tc.is_trading_day(d):
                logger.info(f"cowork_pusher · {iso} 非交易日 · 不推晨间底图卡")
                return
            st = push_battle_face(d, sentinel_md=content, full_url=full_url)
            logger.info(f"cowork_pusher · 晨间底图卡(battle_face)· {st} · {iso}")
    except Exception as e:  # noqa: BLE001 · 新卡失败不许影响终稿 marker 回写
        logger.warning(f"cowork_pusher · 首屏新卡异常(已吞)· {type(e).__name__}: {e}")


class _FinalPub(NamedTuple):
    """一份终稿网页的落盘与上传结局(`url` 只在上传且读回核权限全对时才有)

    ⚠️ 用 NamedTuple 不用 dataclass:有用例按 `spec_from_file_location` 载本脚本而不进 `sys.modules`,
    dataclass 装饰时要查 `sys.modules[模块名]` ⇒ 载入即挂(`test_repair_20260723_batch1b` 实证)."""

    html_path: Path | None
    summary: dict[str, Any]
    url: str | None
    reason: str | None
    day: str
    slot: str
    #: 云盘里那份文件的去向一行(文件名 · 所在文件夹 · 失败后删没删成 · 没传上去 ⇒ None)
    drive_note: str | None = None


def _publish_final_html(file_path: Path, task_id: str, suffix: str, title: str) -> _FinalPub | None:
    """终稿 → `_render/<stem>.html`(五类骨架 · 数字从库里读)→ 上传云盘「任务 / 月份」→ 读回核权限 · 全程 best-effort(绝不反噬推卡主链)."""
    try:
        from src.core.output_naming import parse_output_filename
        from src.feishu.final_render import DASHBOARD_LIVE, write_final_page

        parsed = parse_output_filename(file_path.name)
        ymd = parsed.ymd or _now_bj().strftime("%Y%m%d")
        day = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
        slot = _final_slot_label(suffix)
        html_path, summary = write_final_page(
            file_path,
            out_dir=_RENDER_DIR,
            title=title,
            task_id=task_id,
            court_day=day,
            generated_at=_now_bj(),
            slot=slot,
            work_dir=_WORK_DIR,  # 分段落盘按序附在终稿之后(用户 2026-09-07 · 全文可达)
            # 读库出数只给已评审上线的任务(名单单一真相 = `final_render.DASHBOARD_LIVE`)
            with_dashboard=task_id in DASHBOARD_LIVE,
        )
    except Exception as e:  # noqa: BLE001 · 网页渲染失败 ⇒ 卡照推(十秒摘要)· 失败进日志
        logger.warning(f"cowork_pusher · 终稿网页渲染异常(已吞)· {type(e).__name__}: {e}")
        return None
    try:
        from src.feishu.drive_upload import upload_final_html

        res = upload_final_html(html_path, task_id=task_id, month=day[:7])
        url, reason = (res.url if res.ok else None), (None if res.ok else res.reason)
        drive_note = None if res.ok else res.drive_note()
    except Exception as e:  # noqa: BLE001
        url, reason, drive_note = None, f"{type(e).__name__}: {e!s:.160}", None
    logger.info(
        f"cowork_pusher · 终稿网页 {'已进云盘' if url else '没进云盘(' + str(reason) + ')'} · {html_path.relative_to(ROOT)}"
    )
    return _FinalPub(
        html_path=html_path,
        summary=summary,
        url=url,
        reason=reason,
        day=day,
        slot=slot,
        drive_note=drive_note,
    )


def final_summary_view(
    pub: _FinalPub, *, task_id: str, suffix: str, info_title: str
) -> dict[str, Any]:
    """终稿摘要卡的版面(卡片 2.0 · 第一屏数字格 + 一分钟看懂要点表 + 「看全文」按钮 · 原十秒摘要进折叠)."""
    from src.feishu import card_kit as ck
    from src.feishu.final_pages import MISSING_TEXT, slot_zh
    from src.feishu.final_render import TASK_ZH

    sm = pub.summary or {}
    head = sm.get("headline")
    sz = slot_zh(task_id, suffix)
    rows = [[k, v or MISSING_TEXT] for k, v in sm.get("brief") or []]
    blocks: list[dict[str, Any]] = [
        {"table": {"title": "一分钟看懂", "columns": [ck.col("项"), ck.col("一句")], "rows": rows}}
    ]
    blocks += list(sm.get("card_blocks") or [])
    if pub.url is None:
        blocks.append(
            {
                "note": f"⬇ 下载网页版:全文网页没放进云盘({pub.reason or '原因没写'})⇒ 网页版是这张卡后面的附件(点附件打开)· 已推运维卡"
            }
        )
    return {
        "category": ck.TASK_CATEGORY.get(task_id),
        "subtitle": f"{pub.day}{(' · ' + sz) if sz else ''} · 数据截至 {sm.get('as_of') or '—'}",
        "tags": list(sm.get("tags") or []),
        # 那句不是「一句话」而是退到首屏① ⇒ 末尾标出处(评审 12-04 M-1 · 与网页页头同一个 `headline_note`)
        "lead": (f"**{head}**" + (f"({sm['headline_note']})" if sm.get("headline_note") else ""))
        if head
        else "本场终稿没有写「一分钟看懂 · 一句话」",
        "kpis": list(sm.get("kpis") or []),
        "blocks": blocks,
        "folds": list(sm.get("card_folds") or []),
        "info_fold": info_title,
        "guide_fold": "来源与去处",
        "links": {"full": pub.url, "full_label": "看全文"},
        "footer": {
            "as_of": sm.get("as_of"),
            "source": f"{TASK_ZH.get(task_id, task_id)}终稿 · 推送器",
        },
        "overflow_pointer": "这一段超出卡片 30 KB 上限 · 原文在全文网页里",
    }


def _send_final_html_attachment(html_path: Path, task_id: str, payload: CardPayload) -> bool:
    """网页附件兜底(云盘没放成时 · 跟在摘要卡后)· best-effort."""
    try:
        from src.feishu.attach import send_source_file
        from src.feishu.cards import compute_idempotency_key

        ok = send_source_file(
            html_path,
            idempotency_uuid=compute_idempotency_key(payload.template, payload.info_lines)
            + "-html",
        )
        logger.info(
            f"cowork_pusher · 终稿网页附件兜底 {'已发' if ok else '附件失败(卡已推)'} · {html_path.name}"
        )
        return bool(ok)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"cowork_pusher · 终稿网页附件兜底异常(已吞)· {type(e).__name__}: {e}")
        return False


def _alert_drive_fail(file_path: Path, task_id: str, suffix: str, pub: _FinalPub) -> None:
    """云盘没放成 ⇒ 运维卡(出了什么 · 影响什么 · 怎么处置)· 一份终稿一张(键带日期与场次)."""
    try:
        from src.feishu.alerts import _safe_send
        from src.feishu.final_render import TASK_ZH

        zh = TASK_ZH.get(task_id, task_id)
        key = f"drive_upload:{task_id}:{pub.day}{(':' + suffix) if suffix and suffix != 'final' else ''}"
        _safe_send(
            CardPayload(
                template="D",
                urgency="normal",
                title=f"☁️ 终稿网页没放进云盘 · {zh} · {pub.day}",
                info_lines=[
                    f"出了什么:{pub.reason or '原因没写'}",
                    "影响什么:这一份的「看全文」按钮没有链接 ⇒ 已改发网页附件(手机上点附件打开)· 内容不缺",
                    f"网页在本机:`{pub.html_path.relative_to(ROOT) if pub.html_path else '—'}`",
                    *([pub.drive_note] if pub.drive_note else []),
                ],
                guidance=[
                    "权限读回不对 ⇒ 刚传的那份已当场删掉(见上面那行);查它所在文件夹的协作者 —— 文件会继承文件夹的协作者(根文件夹与子文件夹应只挂用户与应用自己 · 群只挂在每份文件上;文件读回应为:链接关闭 · 不对外 · 只可管理者分享 · 用户可管理 + 推卡群只读 + 应用自己两条 · 多一个都不行)",
                    "根文件夹没配 ⇒ config/feishu.yaml 填 folder_token(系统专用文件夹)",
                    "文件删失败 ⇒ 到上面写的云盘文件夹里手动删掉那一份(权限没核对的文件不留)",
                ],
                project_action_block=f"☁️ 终稿网页上传云盘(路 D · `src/feishu/drive_upload.py`)· {file_path.name}",
            ),
            key,
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"cowork_pusher · 云盘失败运维卡异常(已吞)· {type(e).__name__}: {e}")


def _purge_plan(files: list[Path], now_bj: datetime) -> list[tuple[Path, str, Path | None]]:
    """次日清根的**纯判据**(D13「根目录不再永久保留」)· 返 [(path, action, target)] · 不动盘.

    - 已推(真 marker · archived 副本在)且 marker 日 < 今日 且(今日 ≥ 12:00 或 marker 日 < 昨日)⇒ `delete`
    - 已拒(REJECTED marker · failed/ 副本在)同款时窗 ⇒ `delete`;副本不在 ⇒ `move_failed`
    - 过程件(checkpoint / draft / fsprobe · 从未成卡)mtime 日 < 今日 且同款时窗 ⇒ `move_archived`(仍可达)
    - 其余(当日产物 / 未推 / 仍在写)⇒ 不动
    12:00 的意义:08:50 `night_chain_status` 与 09:15 作战台包读根目录,清根排在它们之后。
    """
    plan: list[tuple[Path, str, Path | None]] = []
    today = now_bj.date()
    late_enough = now_bj.hour >= _PURGE_AFTER_HOUR_BJ

    def _due(day) -> bool:  # type: ignore[no-untyped-def]
        return day < today and (late_enough or day < today - timedelta(days=1))

    for f in files:
        try:
            head = f.read_text(encoding="utf-8", errors="replace")[:400]
        except OSError:
            continue
        if PUSHED_MARKER in head[:200]:
            m = _MARKER_TIME_RE.search(head[:300])
            if not m:
                continue
            try:
                mt = datetime.fromisoformat(m.group(1))
            except ValueError:
                continue
            if _due(mt.date()) and (ARCHIVED_DIR / mt.strftime("%Y-%m") / f.name).exists():
                plan.append((f, "delete", None))
            continue
        if REJECTED_MARKER in head[:200]:
            m = _REJECT_TIME_RE.search(head[:300])
            if not m:
                continue
            try:
                rt = datetime.fromisoformat(m.group(1))
            except ValueError:
                continue
            if not _due(rt.date()):
                continue
            if (FAILED_DIR / f.name).exists():
                plan.append((f, "delete", None))
            else:
                plan.append((f, "move_failed", FAILED_DIR / f.name))
            continue
        if _INTERMEDIATE_ARTIFACT_RE.search(f.stem):
            try:
                mday = datetime.fromtimestamp(f.stat().st_mtime, tz=_CN_TZ).replace(tzinfo=None)
            except OSError:
                continue
            if _due(mday.date()):
                plan.append((f, "move_archived", ARCHIVED_DIR / mday.strftime("%Y-%m") / f.name))
    return plan


#: `_work/` 分段落盘件留存天数(台账治本轮 A6 · 2026-09-17)· 机器读方最长只回看 2 天
#: (ckpt / 一行退 / 分链稿都按当晚或庭日窗口读 · `night_chain_status.retreat_files` 等)
_WORK_KEEP_DAYS = 7
#: 文件名里的日期:`<task>-20260916-<段>` 或 `<task>-2026-09-05-retreat-2304`
_WORK_DATE_RE = re.compile(r"-(\d{4})-?(\d{2})-?(\d{2})(?=-|$)")


def _work_purge_plan(files: list[Path], now_bj: datetime) -> list[tuple[Path, Path]]:
    """`_work/` 的**纯判据** · 返 [(path, target)] · 不动盘.

    病:D13 起分段落盘写 `_work/`,推送器只扫根一层、清根也只清根一层 ⇒ `_work/` 只进不出
    (2026-09-17 现查 266 份 / 7.0 MB · 最早 09-05)。
    判据:文件名日期(认不出就用 mtime)早于「今日 − `_WORK_KEEP_DAYS`」⇒ 移入 `archived/<该日 YYYY-MM>/_work/`。
    🔴 **移不删**:台账 `pending_work.source_doc` 会指向 `_work/` 里的分链稿(如 `#671` 指
    `_work/mainline_review-20260916-agrochem_supply_reset.md`),删了溯源就断 —— 与根目录过程件
    `move_archived` 同一条归档约定。
    """
    cutoff = now_bj.date() - timedelta(days=_WORK_KEEP_DAYS)
    plan: list[tuple[Path, Path]] = []
    for f in files:
        day = None
        m = _WORK_DATE_RE.search(f.stem)
        if m:
            with contextlib.suppress(ValueError):
                day = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date()
        if day is None:
            try:
                day = datetime.fromtimestamp(f.stat().st_mtime, tz=_CN_TZ).date()
            except OSError:
                continue
        if day < cutoff:
            plan.append((f, ARCHIVED_DIR / day.strftime("%Y-%m") / "_work" / f.name))
    return plan


def _purge_work(now_bj: datetime) -> int:
    """执行 `_work_purge_plan`(fail-open · 每个文件独立 try)· 返移走的文件数."""
    try:
        files = sorted(x for x in _WORK_DIR.glob("*") if x.is_file())
    except OSError:
        return 0
    n = 0
    for f, target in _work_purge_plan(files, now_bj):
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                target = target.with_name(
                    f"{target.stem}-{now_bj.strftime('%H%M%S')}{target.suffix}"
                )
            shutil.move(str(f), str(target))
            n += 1
        except Exception as e:  # noqa: BLE001 · 清 `_work` 绝不反噬推送
            logger.warning(f"cowork_pusher · _work 归档失败 {f.name} · {type(e).__name__}: {e}")
    if n:
        logger.info(
            f"cowork_pusher · _work 超 {_WORK_KEEP_DAYS} 天分段件移入 archived · {n} 份(A6)"
        )
    return n


def _purge_root(now_bj: datetime) -> int:
    """执行 `_purge_plan`(fail-open · 每个文件独立 try)· 返清出根目录的文件数."""
    try:
        files = sorted(WATCH_DIR.glob("*.md"))
    except OSError:
        return 0
    n = 0
    for f, action, target in _purge_plan(files, now_bj):
        try:
            if action == "delete":
                f.unlink()
            else:
                assert target is not None
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    target = target.with_name(
                        f"{target.stem}-{now_bj.strftime('%H%M%S')}{target.suffix}"
                    )
                shutil.move(str(f), str(target))
            n += 1
            logger.info(f"cowork_pusher · 次日清根 · {action} · {f.name}(D13)")
        except Exception as e:  # noqa: BLE001 · 清根绝不反噬推送
            logger.warning(f"cowork_pusher · 清根失败 {f.name} · {type(e).__name__}: {e}")
    return n


def _maybe_attach_source(file_path: Path, payload: CardPayload) -> None:
    """把源文件作为附件跟发一条(开关默认关 · 全程吞异常)。"""
    try:
        from src.feishu.attach import send_source_file
        from src.feishu.cards import compute_idempotency_key
        from src.feishu.client import load_feishu_config

        cfg = load_feishu_config()
        if not getattr(cfg, "attach_source_file", False):
            return
        send_source_file(
            file_path,
            idempotency_uuid=compute_idempotency_key(payload.template, payload.info_lines),
            config=cfg,
        )
    except Exception as e:  # noqa: BLE001 · 附件绝不反噬推卡主链
        logger.warning(f"cowork_pusher · 附件跟发异常(已吞)· {type(e).__name__}: {e}")


def run_pusher() -> dict[str, int]:
    """主入口 · 扫 WATCH_DIR · 推 + 移动 · 返回统计"""
    if not WATCH_DIR.exists():
        WATCH_DIR.mkdir(parents=True, exist_ok=True)
        return {"scanned": 0, "pushed": 0, "failed": 0}

    # D13:只扫根一层 —— `_work/`(分段落盘 · ckpt · 一行退)与 `_render/`(终稿 HTML)都不是卡
    md_files = sorted(WATCH_DIR.glob("*.md"))
    if not md_files:
        _now = _now_bj()
        return {
            "scanned": 0,
            "pushed": 0,
            "failed": 0,
            "purged": _purge_root(_now) + _purge_work(_now),
        }

    # 🔴 ISSUE-47 治本(2026-08-19)· **未来日期归一**:LLM 在本地午夜后跑(北京 22:xx)
    #   时会把文件名日期写成本地日(北京的明天)—— spec :68/:71 早明写「一律北京日期」,
    #   而 08-18 晚仍产出 `rush-20260819-2229.md`(北京 08-18 22:29)⇒ 纪律管不住,
    #   上机器面(铁律 43.2)。归一后同日两份产物的假象消失,下游按日取文件不再漏。
    md_files = [_normalize_future_dated(f) for f in md_files]

    pushed = 0
    failed = 0
    rejected = 0  # ⚠️ DEC-082 · 格式不合规 reject(散文/书信体)
    skipped = 0  # ⚠️ Q1 A 方案 · marker 命中跳过(2026-05-04)
    for md_file in md_files:
        result = _push_one_file(md_file)
        if result == "already_pushed":
            # marker 命中 · 不动文件 · 不再 archive(已 archive 过)
            skipped += 1
            # ⚠️ P2-2 c)(2026-07-19)· 终评:已 pushed 文件后续扫描轮复评一次(幂等 · fail-open ·
            # 判重锚=telemetry log FINAL 行 · 绝不重推/reject · 详见 _maybe_final_postflight 头注)
            try:
                _maybe_final_postflight(md_file)
            except Exception as e:  # noqa: BLE001 · 终评绝不反噬推送主链
                logger.debug(f"cowork_pusher · 终评异常(已吞)· {type(e).__name__}: {e}")
        elif result == "pushed":
            pushed += 1
            # ⚠️ 2026-05-07 P0 跨月 bug 修复:从刚写入的文件首行抽 marker_time
            # 跟 _is_real_marker 找副本路径完全对齐(同 marker_time.strftime("%Y-%m"))
            try:
                first_line = md_file.read_text(encoding="utf-8").split("\n", 1)[0]
                m = _MARKER_TIME_RE.search(first_line)
                marker_time = datetime.fromisoformat(m.group(1)) if m else _now_bj()
            except Exception:  # noqa: BLE001
                marker_time = _now_bj()
            _archive_file(md_file, success=True, marker_time=marker_time)
        elif result == "already_rejected":
            # ⚠️ 2026-06-01 治本(B)· 已 reject 留档(根保留 + REJECTED_MARKER 首行)· 跳过不重扫
            skipped += 1
        elif result == "skipped_placeholder":
            # ⚠️ 2026-06-01 治本(P2)· 短占位 stub · 不推 · 不动文件(等真内容覆盖后下次扫描推)
            skipped += 1
        elif result == "skipped_writing":
            # ⚠️ C1 治本 Fix1(DEC-117)· 文件仍在写入(mtime < 静默期)· 不推不拒不动文件(下轮再判)
            skipped += 1
        elif result == "skipped_intermediate":
            # ⚠️ 2026-08-10 · checkpoint/draft/fsprobe 过程件不成卡 · 不动文件(落盘保留 · 可达)
            skipped += 1
        elif result == "rejected":
            # ⚠️ DEC-082/085 · 格式不合规 · 不重试 · log 已 warn
            # ⚠️ 2026-06-01 治本(B):_push_one_file → _persist_reject 已 copy failed/ + 写
            # REJECTED_MARKER 根保留(Cowork preview 可点)· 此处不再 _archive_file(move) 走根文件
            rejected += 1
        else:  # "failed"
            failed += 1
            # DEC-157(P1-5)· 告警用户(此前静默丢卡)· move 前抽 task_id(move 后 md_file 失效)
            _alert_failed_push(md_file, _parse_filename(md_file.name)[0])
            _archive_file(md_file, success=False)  # 发送失败(feishu 永久错)· move failed/

    # 🔴 DEC-218 D13(2026-09-05)· 次日清根(已推 / 已拒 / 过程件 · 12:00 北京后)· fail-open
    _now = _now_bj()
    purged = _purge_root(_now) + _purge_work(_now)

    logger.info(
        f"cowork_pusher · 扫完 · scanned={len(md_files)} pushed={pushed} "
        f"failed={failed} rejected(DEC-082)={rejected} skipped(marker)={skipped} purged={purged}"
    )
    return {
        "scanned": len(md_files),
        "pushed": pushed,
        "failed": failed,
        "rejected": rejected,
        "skipped": skipped,
        "purged": purged,
    }


if __name__ == "__main__":
    import sys

    stats = run_pusher()
    print(
        f"DONE · scanned={stats['scanned']} pushed={stats['pushed']} "
        f"failed={stats['failed']} rejected={stats.get('rejected', 0)}"
    )
    sys.exit(0 if stats["failed"] == 0 else 1)
