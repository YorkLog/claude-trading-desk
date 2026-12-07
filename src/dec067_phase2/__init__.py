"""DEC-067 Phase 2.2 · Bridgewater codify(2026-05-11 ship)· Tier A 4 已退役(审计 P1-3 · 2026-06-17)

真核 north star(原设计):
- 决策准确度 ~70% → ~88-92%(SkillsBench +16.2pp + Programmatic Tool +8.6pp + Bridgewater 8%→1.6%)
- 30% codify(规则 deterministic)+ 70% LLM(reasoning)真核 hybrid

⚠️ **Tier A 闲置 codify 已退役清理(2026-06-17 · 全系统审计 §7④ + 用户拍板 F 组)**:
- 退役模块(共 5 · 防回归 tombstone 全名单):decision_history_query / trigger_scanner /
  hard_limit_arbiter / skill_invocation_planner / snapshot_builder(游离 codify 模块 · 同批退役)
- 退役根因:DEC-086(铁律 34)钦定(略)后,这 4 个「30% Python codify」
  从未在沙箱跑通(沙箱无 src/ · backups thin wrapper `from src.dec067_phase2.X import main`
  ImportError)· 业务逻辑已由 LLM reasoning 路径(skill-58 LLM-apply-hard-code + R4 三阶段)实质承担
- 亲核证据:0 runtime caller(src/scripts grep 仅 4 模块内部交叉引用 + backups sandbox wrapper)·
  git log 自 165935e Phase 2.2 GATE 起冻结未动 · 删后全量 pytest 0 回归
- 防回归(铁律 11):若后续要恢复 deterministic codify,先读 DEC-067/DEC-086 + 本注释,走用户拍板

真核保留 2 script(Tier B · 已真接通 runtime · 不动):
1. regime_classifier · Bridgewater four box(增长/通胀 4 象限)→ regime_context_build.py 真调
2. backtest_aggregator · 同类决策 t20 accuracy aggregation → query_decisions.py query_decision_prior 真调

钦定真核(防回归铁律 11):
- DEC-067 Phase 2.2(详见 docs/decisions/DEC-067-skills-bridgewater-architecture-upgrade.md 第 3 节)
- DEC-086 技能沙箱 model-invoke(铁律 34 · 撤 platform 层强制 invoke 路径)
- query_decisions MCP 真核复用(详见 src/mcp_servers/query_decisions.py)

ship 路径(保留 2 script):
- src/dec067_phase2/{regime_classifier,backtest_aggregator}.py · 真核 library + CLI 双用
- tests/unit/dec067_phase2/test_{regime_classifier,backtest_aggregator}.py
"""

from __future__ import annotations

import contextlib
import sys

__version__ = "0.1.0"


def _ensure_utf8_stdout() -> None:
    """真核 Windows cmd 真核默认 gbk 真核会卡 emoji/中文输出 · 真核 reconfigure utf-8."""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is None:
            continue
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        # 真核测试 capture(_pytest CaptureIO)真核或 non-TTY 真核 silent suppress
        with contextlib.suppress(AttributeError, ValueError, OSError):
            reconfigure(encoding="utf-8", errors="replace")


_ensure_utf8_stdout()
