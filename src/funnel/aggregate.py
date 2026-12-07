"""R4 投票阈值常量(DEC-065 钦定)· 投票算法本体已废(2026-06-16 审计批4 删)

⚠️ 2026-06-16 全系统审计批4 死代码治本(A1-04 · 用户拍板保守范围):
- R4 5+1 Self-Consistency 投票聚合算法(`aggregate_consensus` + `AggregateInput`/`AggregateOutput`
  dataclasses)**已删** —— DEC-085 v8 废 r4_aggregate 20:30 投票聚合 / DEC-112 R4 重定义为
  递进三阶段(扫名单→多维材料卡→skill-82 聚焦裁决 · 非投票)· 函数体**零生产调用** = 死代码
  (连同 `tests/unit/test_funnel_aggregate.py` 一并删)。
- ⭐ **SIGMA_THRESHOLD / UNANIMITY_THRESHOLD 两常量保留**(删不得):仍被
  `src/mcp_servers/query_decisions.py` 的 `query_r4_divergence`(evening 内联调 · DEC-092)
  **live 引用**作 R4 阶段间 σ/方向一致性判据阈值 · `funnel_jobs.py::_aggregate_consensus`
  (DEC-085 下线·保留)亦同款阈值。

⚠️ DEC-065 钦定阈值(2026-05-09)· 重大变更需用户当场拍板 · 不允许凭感觉降(铁律 11):
- σ_THRESHOLD = 2.5(置信度方差)· UNANIMITY_THRESHOLD = 0.6(方向一致性)
- 详 docs/decisions/DEC-065 + master_plan_v2 第 20.4.2 节 + 第 24.3 节
"""

from __future__ import annotations

# ⚠️ DEC-065 钦定阈值(2026-05-09)· query_decisions.query_r4_divergence(evening 内联)live 引用
# 不允许凭感觉降(σ ≥ 2.5 触发 skip · unanimity < 0.6 触发 skip · C 折中)· 重大变更需用户拍板
SIGMA_THRESHOLD = 2.5
UNANIMITY_THRESHOLD = 0.6
