"""ISSUE-0817C 第①步 · 7 组权重进 constant_registry 登记面(**只登记不改值** · 幂等).

🔴 顺序不能反(ISSUE 正文钦定):① 登记面 → ② 探针 → ③ 才谈调值。
🔴 权重比阈值更隐蔽:阈值至少能问「它响过没有」,**一组和为 1 的权重连「响没响」都问不出来**
   —— 它永远在生效、永远不报错。⇒ 判据必须换成「把某一维置零,输出变多少」(置零测试)。
"""

from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from src.db.pool import db_session  # noqa: E402
from src.fetch.chip_persona import (  # noqa: E402
    HOTMONEY_WEIGHTS,
    INST_WEIGHTS,
    NT_WEIGHTS,
    QUANT_WEIGHTS,
    RETAIL_WEIGHTS,
)
from src.fetch.early_footprint import WEIGHTS as EF_WEIGHTS  # noqa: E402

ABL = "scripts/probe_persona_weight_ablation.py"
GROUPS = [
    (
        "chip_persona.RETAIL_WEIGHTS",
        "src/fetch/chip_persona.py",
        RETAIL_WEIGHTS,
        "散户主体五维信号的相对话语权 · 度量的是「五个代理指标各自解释散户参与度的份额」",
        "SELECT count(*) FILTER (WHERE retail IS NOT NULL)::float / NULLIF(count(*),0) AS retail_fill "
        "FROM chip_persona_daily WHERE trade_date = (SELECT max(trade_date) FROM chip_persona_daily)",
    ),
    (
        "chip_persona.HOTMONEY_WEIGHTS",
        "src/fetch/chip_persona.py",
        HOTMONEY_WEIGHTS,
        "游资主体四维 · 度量「上榜行为 vs 席位质量 vs 方向 vs 封板」的相对份额",
        "SELECT count(*) FILTER (WHERE hotmoney IS NOT NULL)::float / NULLIF(count(*),0) AS fill "
        "FROM chip_persona_daily WHERE trade_date = (SELECT max(trade_date) FROM chip_persona_daily)",
    ),
    (
        "chip_persona.INST_WEIGHTS",
        "src/fetch/chip_persona.py",
        INST_WEIGHTS,
        "机构主体五维 · 度量「机构席位/大宗/调研/股东结构/研报」的相对份额",
        "SELECT count(*) FILTER (WHERE inst IS NOT NULL)::float / NULLIF(count(*),0) AS fill "
        "FROM chip_persona_daily WHERE trade_date = (SELECT max(trade_date) FROM chip_persona_daily)",
    ),
    (
        "chip_persona.QUANT_WEIGHTS",
        "src/fetch/chip_persona.py",
        QUANT_WEIGHTS,
        "量化主体四维 · 度量「量化席位/高换手低波/微盘暴露/无方向高活跃」的相对份额",
        "SELECT count(*) FILTER (WHERE quant IS NOT NULL)::float / NULLIF(count(*),0) AS fill "
        "FROM chip_persona_daily WHERE trade_date = (SELECT max(trade_date) FROM chip_persona_daily)",
    ),
    (
        "chip_persona.NT_WEIGHTS",
        "src/fetch/chip_persona.py",
        NT_WEIGHTS,
        "国家队主体三维 · 度量「宽基成分/ETF 热度/国资持股」的相对份额",
        "SELECT count(*) FILTER (WHERE nt IS NOT NULL)::float / NULLIF(count(*),0) AS fill "
        "FROM chip_persona_daily WHERE trade_date = (SELECT max(trade_date) FROM chip_persona_daily)",
    ),
    (
        "early_footprint.WEIGHTS",
        "src/fetch/early_footprint.py",
        EF_WEIGHTS,
        "早期脚印六维 · 度量「共识上修/筹码集中/大宗折价/高管增持/缩量/质押安全」的相对份额 "
        "· consensus_upward 0.35 是最大单权重,北极星「沿 lead-lag 吃信息扩散时间差」的主承重",
        "SELECT count(*) AS n, avg(composite_score) AS avg_score FROM early_footprint_scores "
        "WHERE score_date = (SELECT max(score_date) FROM early_footprint_scores)",
    ),
]
SAT = (
    "🔴 权重组不能用触顶/恒0/恒100% 三向判据(那是阈值的判据)—— 唯一有效判据是**置零测试**:"
    f"跑 `{ABL}`,把某一维权重置零看输出变多少。**变化 ≈ 0 的维度 = 它在装饰不在决策**。"
    "⚠️ 置零后 valid_w 可能掉到 _MIN_VALID_WEIGHT 以下使输出变 None —— "
    "把这些行跳过会把承重墙误判成装饰(2026-08-16 首版就踩了),出分→None 必须单独计数。"
)
RECHECK = (
    "① 任一维数据源接通/断供(改变它的实际覆盖率)② 该主体出分率显著变化 "
    "③ 新增或删除一维 ④ 置零测试出现「权重不小但影响≈0」的维度"
)
OWNER = (
    "权重值为 design_A/DEC 钦定的判断常量,**本轮只登记不改值**(ISSUE-0817C 第①步)。"
    "登记面的作用是让它可被观测 —— 一组 Σ=1 的权重永远在生效、永远不报错,"
    "不登记就连「它有没有在决策」都问不出来。"
)
SQL = """
INSERT INTO constant_registry
  (const_key, module, current_value, kind, measures, distribution_sql,
   saturation_def, recheck_trigger, probe_key, status, status_detail, owner_ref, updated_at)
VALUES (%(k)s, %(m)s, %(v)s, 'judgment', %(meas)s, %(dsql)s, %(sat)s, %(rc)s,
        NULL, 'no_probe', %(sd)s, %(own)s, now())
ON CONFLICT (const_key) DO UPDATE SET
  module=EXCLUDED.module, current_value=EXCLUDED.current_value, measures=EXCLUDED.measures,
  distribution_sql=EXCLUDED.distribution_sql, saturation_def=EXCLUDED.saturation_def,
  recheck_trigger=EXCLUDED.recheck_trigger, owner_ref=EXCLUDED.owner_ref, updated_at=now()
"""
n = 0
with db_session() as conn:
    for key, mod, w, meas, dsql in GROUPS:
        val = " ".join(f"{k}={v}" for k, v in w.items())
        assert abs(sum(w.values()) - 1.0) < 1e-9, f"{key} Σ≠1"
        conn.execute(
            SQL,
            {
                "k": key,
                "m": mod,
                "v": val,
                "meas": meas,
                "dsql": dsql,
                "sat": SAT,
                "rc": RECHECK,
                "sd": f"登记面已补(2026-08-17 · ISSUE-0817C ①)· 判据 = 置零测试 `{ABL}`,不是三向阈值判据",
                "own": OWNER,
            },
        )
        n += 1
    # direction_health 两个是**阈值**不是权重组 —— 判据不同,分开登记
    # 2026-10-18(审计 D-1):direction_health._LOW_WEIGHT/_HIGH_WEIGHT 已退役(seed_constant_registry.RETIRED)· 不再登记
    n += 1
print(f"登记 {n} 条")
with (
    db_session() as c,
    c.execute("SELECT status, count(*) FROM constant_registry GROUP BY 1 ORDER BY 2 DESC") as cur,
):
    for r in cur.fetchall():
        print("  ", dict(r))
