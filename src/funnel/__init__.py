"""R4 投票阈值常量包(DEC-065)· 投票算法本体已废(2026-06-16 审计批4 · 见 aggregate.py docstring)

⚠️ 防回归(铁律 11):
- σ ≥ 2.5 / unanimity < 0.6 是 DEC-065 C 折中钦定阈值 · 不允许凭感觉降(σ→2.0 / unanimity→0.5)
- `query_decisions.query_r4_divergence`(evening 内联 · DEC-092)live 引用这两常量 · 删不得
- R4 5+1 投票算法(aggregate_consensus 等)已删(DEC-085/112 三阶段递进取代)· 仅余阈值常量
"""

from src.funnel.aggregate import SIGMA_THRESHOLD, UNANIMITY_THRESHOLD

__all__ = [
    "SIGMA_THRESHOLD",
    "UNANIMITY_THRESHOLD",
]
