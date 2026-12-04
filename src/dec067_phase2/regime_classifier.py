"""regime_classifier · Bridgewater 全天候 4 象限 codify(DEC-067 Phase 2.2 Tier B #5)

钦定真核:
- DEC-067 Phase 2.2 Tier B #5(强烈推荐 · quality boost)
- skill-87 SKILL.md 第 175-264 行真核 Bridgewater 4 象限 hard-code 真核 source of truth
- 真核**不调用 MCP**(MCP get_china_macro 真核 LLM 真核单独调 · 把数字真核传入本 script)
- 真核**纯 Python rules engine** · 把宏观数字真核 map 到 4 象限 · 输出 regime state + A 股风格
- 🪦 资产配置输出(股 / 债 / 商 / 现比例)已删(DEC-338 · 设计稿 §16.3 死件:零读方 · 本系统单一 A 股账户、仓位以损定仓)

真核作用:
LLM 真核**每周 / 每月战略复盘**时 · prepare 真核 macro snapshot(MCP get_china_macro + akshare 大宗) ·
bash invoke 本 script → 输出 JSON regime + A 股板块偏好

真核 Bridgewater 4 象限(skill-87 SKILL.md 第 56-67 行):
```
                  通胀 ↑
       Q3 (低增长 + 高通胀)         Q2 (高增长 + 高通胀)
                                      (过热 / 周期 + 资源)
       Q4 (低增长 + 低通胀)         Q1 (高增长 + 低通胀)
                                      (理想 / 成长 + 高股息)
                                          (滞胀 / 黄金 + 现金)
                                          (衰退 / 防御 + 高股息)
       增长 ↓                        增长 ↑
```

真核 input(MacroSnapshot · LLM 真核 prepare):
- pmi: float(PMI 制造业 · >50 扩张 · <50 收缩)
- gdp_yoy: float | None(GDP 同比 % · None 真核走 PMI fallback)
- industrial_value_yoy: float | None(工业增加值 yoy % · 真核**增长轴**)
- cpi_yoy: float(CPI 同比 % · 真核**通胀轴**)
- ppi_yoy: float(PPI 同比 % · 真核通胀传导早期信号)
- m2_yoy: float | None(M2 同比 % · 流动性端 · None 不算)
- bond_10y_yield: float | None(10 年国债 % · 流动性 + 紧缩信号)
- vix: float | None(VIX · 风险偏好)
- northbound_flow_30d: float | None(北向资金 30 天净流入 亿元 · 风险偏好)

真核 output(RegimeResult):
- current_regime: Q1 / Q2 / Q3 / Q4
- growth_axis_score: int(-10 ~ +10 · skill-87 第 72-84 行真核 hard-code 表)
- inflation_axis_score: int(-10 ~ +10)
- regime_label: 中文(理想 / 过热 / 滞胀 / 衰退)
- a_share_style: 成长 / 周期 / 防御 / 现金
- a_share_sector: 创业板/科创板 / 周期+资源 / 中证红利 / 防御+高股息
- confidence: 1-10(信号同向数)
- signals_aligned: int(4 轴真核同向数 · 真核 ≥3 真核 confidence 高)
- summary: str

真核 CLI usage:
  echo '{"pmi": 50.1, "cpi_yoy": 0.3, "ppi_yoy": -1.5, "industrial_value_yoy": 5.5}' | \\
    uv run python -m src.dec067_phase2.regime_classifier

真核 library usage:
  from src.dec067_phase2.regime_classifier import classify_regime, MacroSnapshot
  result = classify_regime(MacroSnapshot(pmi=50.1, cpi_yoy=0.3, ppi_yoy=-1.5))
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

logger = logging.getLogger("dec067_phase2.regime_classifier")


RegimeQuadrant = Literal["Q1", "Q2", "Q3", "Q4"]


# ────────────────────────────────────────────────────────────
# skill-87 第 91-97 行真核 hard-code 表:4 象限 → A 股偏好
# ────────────────────────────────────────────────────────────


REGIME_PROFILE: dict[str, dict[str, Any]] = {
    "Q1": {
        # 高增长 + 低通胀(理想状态 · 美股 2010-2019 大牛市类比)
        "label": "增长 + 紧缩(理想)",
        "a_share_style": "成长 + 防御",
        "a_share_sector": "创业板 / 科创板成长龙头 + 消费",
        "overseas_analog": "美股 2010-2019 大牛市",
    },
    "Q2": {
        # 高增长 + 高通胀(过热 · 美股 2021 大宗牛类比)
        "label": "增长 + 通胀(过热)",
        "a_share_style": "周期 + 价值",
        "a_share_sector": "周期 + 资源(煤炭 / 钢铁 / 有色)+ 大宗股",
        "overseas_analog": "美股 2021 大宗牛",
    },
    "Q3": {
        # 低增长 + 高通胀(滞胀 · 美股 1970s 滞胀类比)
        "label": "衰退 + 通胀(滞胀)",
        "a_share_style": "防御 + 现金",
        "a_share_sector": "中证红利 + 必需消费 + 黄金",
        "overseas_analog": "美股 1970s 滞胀",
    },
    "Q4": {
        # 低增长 + 低通胀(衰退 · 日本 1990s 失落十年类比)
        "label": "衰退 + 紧缩(衰退)",
        "a_share_style": "防御 + 高股息",
        "a_share_sector": "防御 + 高股息 + 公用事业",
        "overseas_analog": "日本 1990s 失落十年",
    },
}


# ────────────────────────────────────────────────────────────
# Input / Output schema
# ────────────────────────────────────────────────────────────


class MacroSnapshot(BaseModel):
    """Bridgewater 4 象限真核 input(LLM 真核 prepare · MCP get_china_macro)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    pmi: float = Field(
        ...,
        ge=0,
        le=100,
        description="PMI 制造业指数 · >50 扩张 · <50 收缩(增长轴主导信号)",
    )
    cpi_yoy: float = Field(
        ...,
        ge=-50,
        le=50,
        description="CPI 同比 % · 通胀轴主导信号",
    )
    ppi_yoy: float = Field(
        ...,
        ge=-50,
        le=50,
        description="PPI 同比 % · 通胀传导早期信号",
    )
    gdp_yoy: float | None = Field(
        None,
        ge=-50,
        le=50,
        description="GDP 同比 % · 增长辅助信号 · None 真核 fallback PMI",
    )
    industrial_value_yoy: float | None = Field(
        None,
        ge=-50,
        le=50,
        description="工业增加值 yoy % · 增长辅助 · None 不算",
    )
    m2_yoy: float | None = Field(
        None,
        ge=-50,
        le=50,
        description="M2 同比 % · 流动性端 · None 不算",
    )
    bond_10y_yield: float | None = Field(
        None,
        ge=0,
        le=30,
        description="10 年国债收益率 % · 流动性 + 紧缩信号",
    )
    vix: float | None = Field(
        None,
        ge=0,
        le=200,
        description="VIX · 风险偏好",
    )
    # ⚠️ DEC-113 批6 U2.1(2026-06-04)· northbound_flow_30d_yi 字段已删(北向全删干净)
    # 北向 2024-08-19 政策死 · regime_context_build 恒传 None · 死参数从不参与分类 · risk_on 仅 VIX


class RegimeResult(BaseModel):
    """regime 分类真核 output."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    current_regime: RegimeQuadrant
    regime_label: str
    growth_axis_score: int = Field(..., ge=-10, le=10)
    inflation_axis_score: int = Field(..., ge=-10, le=10)
    a_share_style: str
    a_share_sector: str
    overseas_analog: str
    confidence: int = Field(..., ge=1, le=10)
    signals_aligned: int = Field(..., ge=0, le=4)
    growth_signals: list[str]
    inflation_signals: list[str]
    summary: str


# ────────────────────────────────────────────────────────────
# Axis scoring(skill-87 第 72-89 行真核 hard-code 转化)
# ────────────────────────────────────────────────────────────


def _score_growth(snap: MacroSnapshot) -> tuple[int, list[str]]:
    """增长轴 -10~+10 · skill-87 真核 hard-code 表."""
    signals: list[str] = []

    # PMI 真核主导信号(权重 · ±10)
    if snap.pmi >= 53:
        pmi_score = 7
        signals.append(f"PMI {snap.pmi:.1f} ≥ 53 · 强扩张")
    elif snap.pmi >= 51:
        pmi_score = 5
        signals.append(f"PMI {snap.pmi:.1f} ≥ 51 · 扩张")
    elif snap.pmi >= 50:
        pmi_score = 2
        signals.append(f"PMI {snap.pmi:.1f} 临界 · 弱扩张")
    elif snap.pmi >= 49:
        pmi_score = -2
        signals.append(f"PMI {snap.pmi:.1f} 临界 · 弱收缩")
    elif snap.pmi >= 47:
        pmi_score = -5
        signals.append(f"PMI {snap.pmi:.1f} < 49 · 收缩")
    else:
        pmi_score = -8
        signals.append(f"PMI {snap.pmi:.1f} < 47 · 强收缩")

    # 工业增加值辅助(权重 ±3)
    iv_score = 0
    if snap.industrial_value_yoy is not None:
        if snap.industrial_value_yoy >= 6:
            iv_score = 3
            signals.append(f"工业增加值 +{snap.industrial_value_yoy:.1f}% ≥ 6%")
        elif snap.industrial_value_yoy >= 3:
            iv_score = 1
            signals.append(f"工业增加值 +{snap.industrial_value_yoy:.1f}% ≥ 3%")
        elif snap.industrial_value_yoy >= 0:
            iv_score = 0
        elif snap.industrial_value_yoy >= -3:
            iv_score = -1
            signals.append(f"工业增加值 {snap.industrial_value_yoy:+.1f}% < 0%")
        else:
            iv_score = -3
            signals.append(f"工业增加值 {snap.industrial_value_yoy:+.1f}% < -3%")

    # GDP 辅助(权重 ±2)
    gdp_score = 0
    if snap.gdp_yoy is not None:
        if snap.gdp_yoy >= 6:
            gdp_score = 2
            signals.append(f"GDP yoy +{snap.gdp_yoy:.1f}% ≥ 6%")
        elif snap.gdp_yoy >= 4:
            gdp_score = 1
        elif snap.gdp_yoy >= 0:
            gdp_score = 0
        else:
            gdp_score = -2
            signals.append(f"GDP yoy {snap.gdp_yoy:+.1f}% < 0%")

    raw = pmi_score + iv_score + gdp_score
    score = max(-10, min(10, raw))
    return score, signals


def _score_inflation(snap: MacroSnapshot) -> tuple[int, list[str]]:
    """通胀轴 -10~+10 · CPI + PPI · skill-87 hard-code."""
    signals: list[str] = []

    # CPI 真核主导(权重 ±8)
    if snap.cpi_yoy >= 5:
        cpi_score = 8
        signals.append(f"CPI {snap.cpi_yoy:+.1f}% ≥ 5% · 严重通胀")
    elif snap.cpi_yoy >= 3:
        cpi_score = 5
        signals.append(f"CPI {snap.cpi_yoy:+.1f}% ≥ 3% · 通胀上行")
    elif snap.cpi_yoy >= 2:
        cpi_score = 2
        signals.append(f"CPI {snap.cpi_yoy:+.1f}% ≥ 2% · 温和")
    elif snap.cpi_yoy >= 0:
        cpi_score = -2
        signals.append(f"CPI {snap.cpi_yoy:+.1f}% 0~2% · 低通胀")
    elif snap.cpi_yoy >= -2:
        cpi_score = -5
        signals.append(f"CPI {snap.cpi_yoy:+.1f}% < 0 · 通缩")
    else:
        cpi_score = -8
        signals.append(f"CPI {snap.cpi_yoy:+.1f}% ≤ -2% · 严重通缩")

    # PPI 辅助(权重 ±3)
    if snap.ppi_yoy >= 5:
        ppi_score = 3
        signals.append(f"PPI {snap.ppi_yoy:+.1f}% ≥ 5%")
    elif snap.ppi_yoy >= 0:
        ppi_score = 1
        signals.append(f"PPI {snap.ppi_yoy:+.1f}% > 0")
    elif snap.ppi_yoy >= -3:
        ppi_score = -1
    else:
        ppi_score = -3
        signals.append(f"PPI {snap.ppi_yoy:+.1f}% < -3%")

    raw = cpi_score + ppi_score
    score = max(-10, min(10, raw))
    return score, signals


def _signal_alignment_count(snap: MacroSnapshot, regime: str) -> int:
    """skill-87 第 263 行:4 维度同向数 · ≥3 同向真核切换信号强."""
    expected: dict[str, dict[str, str]] = {
        "Q1": {"growth": "up", "inflation": "down"},
        "Q2": {"growth": "up", "inflation": "up"},
        "Q3": {"growth": "down", "inflation": "up"},
        "Q4": {"growth": "down", "inflation": "down"},
    }
    exp = expected[regime]
    count = 0

    # 增长端 · PMI
    pmi_up = snap.pmi >= 50
    if (exp["growth"] == "up" and pmi_up) or (exp["growth"] == "down" and not pmi_up):
        count += 1

    # 通胀端 · CPI
    cpi_up = snap.cpi_yoy > 2
    if (exp["inflation"] == "up" and cpi_up) or (exp["inflation"] == "down" and not cpi_up):
        count += 1

    # 流动性端 · M2 / 10 年国债(若有 · M2 升 + bond 降 真核宽)
    if snap.m2_yoy is not None:
        m2_loose = snap.m2_yoy >= 8  # >8% 真核宽松
        # 真核 m2 loose 对应 growth_up 真核**正相关**
        if (exp["growth"] == "up" and m2_loose) or (exp["growth"] == "down" and not m2_loose):
            count += 1
    elif snap.bond_10y_yield is not None:
        # 国债低 (<2.5%) 真核宽松信号
        bond_loose = snap.bond_10y_yield < 2.5
        if (exp["growth"] == "up" and bond_loose) or (exp["growth"] == "down" and not bond_loose):
            count += 1

    # 风险偏好端 · VIX(DEC-113 批6 U2.1:北向死源已删干净 · risk_on 仅由 VIX 定)
    risk_on: bool | None = None
    if snap.vix is not None:
        risk_on = snap.vix < 20

    if risk_on is not None and (
        (exp["growth"] == "up" and risk_on) or (exp["growth"] == "down" and not risk_on)
    ):
        count += 1

    return count


# ────────────────────────────────────────────────────────────
# Quadrant decision
# ────────────────────────────────────────────────────────────


def _decide_quadrant(growth: int, inflation: int) -> RegimeQuadrant:
    """真核 (growth, inflation) → Q1-Q4 · 阈值 0 真核分界."""
    if growth >= 0 and inflation < 2:
        # 真核 inflation <2 真核 inflation 轴**真核低**(skill-87 真核 CPI <2 真核 low)
        return "Q1"
    if growth >= 0 and inflation >= 2:
        return "Q2"
    if growth < 0 and inflation >= 2:
        return "Q3"
    return "Q4"


# ────────────────────────────────────────────────────────────
# Main entry
# ────────────────────────────────────────────────────────────


def classify_regime(snap: MacroSnapshot) -> RegimeResult:
    """主入口 · 算 growth + inflation 轴 · 决 quadrant · profile lookup."""
    growth_score, growth_signals = _score_growth(snap)
    inflation_score, inflation_signals = _score_inflation(snap)
    quadrant = _decide_quadrant(growth_score, inflation_score)
    profile = REGIME_PROFILE[quadrant]
    aligned = _signal_alignment_count(snap, quadrant)

    # confidence 1-10 · 真核 aligned 同向数 + 信号强度
    # base = aligned * 2(0/2/4/6/8)+ axis 强度 bonus(growth abs + inflation abs 真核 max 20 真核 /4 = max 5)
    axis_strength_bonus = min(2, (abs(growth_score) + abs(inflation_score)) // 5)
    confidence = max(1, min(10, aligned * 2 + axis_strength_bonus))

    summary_parts = [
        f"regime = {quadrant} {profile['label']}",
        f"增长轴 {growth_score:+d} · 通胀轴 {inflation_score:+d}",
        f"A 股风格:{profile['a_share_style']}",
        f"同向 {aligned}/4 · confidence {confidence}/10",
    ]

    return RegimeResult(
        current_regime=quadrant,
        regime_label=profile["label"],
        growth_axis_score=growth_score,
        inflation_axis_score=inflation_score,
        a_share_style=profile["a_share_style"],
        a_share_sector=profile["a_share_sector"],
        overseas_analog=profile["overseas_analog"],
        confidence=confidence,
        signals_aligned=aligned,
        growth_signals=growth_signals,
        inflation_signals=inflation_signals,
        summary=" · ".join(summary_parts),
    )


# ────────────────────────────────────────────────────────────
# CLI entry
# ────────────────────────────────────────────────────────────


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="DEC-067 Phase 2.2 #5 · Bridgewater 4 象限分类",
    )
    parser.add_argument("--input-json", help="MacroSnapshot JSON · 不传读 stdin")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    raw = args.input_json if args.input_json else sys.stdin.read()

    try:
        data: dict[str, Any] = json.loads(raw)
    except json.JSONDecodeError as e:
        print(
            json.dumps({"error": "json_parse_error", "detail": str(e)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 2

    try:
        snap = MacroSnapshot(**data)
    except ValidationError as e:
        print(
            json.dumps({"error": "validation_error", "detail": str(e)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1

    result = classify_regime(snap)
    logger.info(
        "classify_regime quadrant=%s growth=%d inflation=%d confidence=%d",
        result.current_regime,
        result.growth_axis_score,
        result.inflation_axis_score,
        result.confidence,
    )
    print(result.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
