"""v6 组A 常量登记增量批(2026-08-27 · 红旗门/雷达/F0 提名阈值 · 幂等 upsert)

独立于 seed_constant_registry.py(施工期共享文件竞态防护),同表同格式。
AUDIT §2 钦定值与实验② 定标值都登——(略)。

用法:uv run python scripts/seed_constant_registry_v6a.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db.pool import db_session  # noqa: E402

# (const_key, module, value, kind, measures, distribution_sql, saturation_def,
#  recheck_trigger, probe_key, owner_ref)
ROWS: list[tuple[str, str, str, str, str, str | None, str, str, str | None, str]] = [
    (
        "redflag.PLEDGE_HARD_PCT",
        "src/fetch/redflag_daily.py",
        "50",
        "judgment",
        "总股本质押比例的 hard 线——pledge_stat_weekly.pledge_ratio 全市场分布尾部。"
        "@08-27 实测 >50 命中约 14 只(AUDIT §2)",
        "SELECT pledge_ratio FROM pledge_stat_weekly ps"
        " WHERE end_date = (SELECT max(end_date) FROM pledge_stat_weekly)",
        "命中数长期 =0 ⇒ 线太高或源断;命中 >100 ⇒ 市场系统性质押潮,线该复评而非机械挡",
        "pledge_stat_weekly 源断供 30 天,或命中数月度环比翻倍",
        None,
        "AUDIT-2026-08-27 §2 hard③ 钦定(2026-08-27用户拍板 #5)",
    ),
    (
        "redflag.GOODWILL_TIERS",
        "src/fetch/redflag_daily.py",
        "1.0/0.5/0.3",
        "judgment",
        "商誉/净资产三档线(hard/降档通道档/advisory)。@08-27 实测 flag 172 只"
        "(hard+advisory 合计),AUDIT 证据:>30% 的 133 只中 22 只现金流优质",
        "SELECT goodwill / NULLIF(shareholders_equity,0) AS r FROM ("
        "SELECT DISTINCT ON (code) goodwill, shareholders_equity"
        " FROM financial_statements WHERE goodwill IS NOT NULL"
        " ORDER BY code, report_period DESC) t",
        "降档通道命中率恒 0 ⇒ 三条件太苛(检查第三条件 insufficient_history 占比);"
        "hard 档命中爱尔眼科型白马 ⇒ 通道判据漏",
        "年报季后(5月)商誉减值集中披露完复评分档",
        None,
        "AUDIT §2 hard④ 分档 + 降档通道(拍板 #6 设)",
    ),
    (
        "redflag.OCF_RATIO_FLOOR",
        "src/fetch/redflag_daily.py",
        "0.30",
        "judgment",
        "OCF_TTM/归母_TTM 的 advisory 线。600276 反证标杆:正确形态是挂 kill 腿"
        "非资格硬闸;中报季 OCF<0 占 35.8% 是行业常态(AUDIT 错杀证据)",
        None,
        "flag 率 >30% 全市场 ⇒ 线太高(把行业常态当雷);恒 <2% ⇒ 三豁免吃掉了信号",
        "季报季后按 flag 率复评;项目制行业名单变化时同步",
        None,
        "AUDIT §2 ③ 裁定(600276 RR 4.13 反证)",
    ),
    (
        "redflag.REDUCTION_WINDOW_MAJOR_EXEC",
        "src/fetch/redflag_daily.py",
        "90d/1.0%/0.3%",
        "judgment",
        "减持观察窗/大股东重旗线(AUDIT 钦定 1%)/高管小额界限(0.3% 自定)。"
        "源钉 holder_trade(insider_trades_history 三关键列全 NULL 弃用)。"
        "实控人无机械源,holder_type='C' 做代理(detail 如实标)",
        "SELECT sum(change_ratio) FROM holder_trade WHERE in_de='DE'"
        " AND ann_date >= CURRENT_DATE - 90 GROUP BY code, holder_type",
        "flag 数恒 0 且 holder_trade 有行 ⇒ 阈值太高;C 类代理误伤率待"
        " actual_controller_snapshot 复活后互核",
        "actual_controller_snapshot 恢复更新时,C 类代理换真实控人标记",
        None,
        "AUDIT §2 ⑤ + 五项前置之五(2026-08-27)",
    ),
    (
        "redflag.UNLOCK_WINDOW_FLAG_READY",
        "src/fetch/redflag_daily.py",
        "90d/10%/500rows",
        "judgment",
        "解禁前瞻窗/占总股本 flag 线(自定)/换源完成判据(历史段 float_date 行数——"
        "旧 ann_date 增量 job 结构上拉不到历史段,只有回补产生;@08-27 回补后 ~25 万行)",
        "SELECT sum(float_ratio) FROM share_float_unlock"
        " WHERE float_date BETWEEN CURRENT_DATE AND CURRENT_DATE + 90 GROUP BY code",
        "unlock flag 恒 0 且表有未来行 ⇒ 10% 线太高;ready 判据假绿形态 = 增量 job"
        " 死而历史行还在 ⇒ 需另配 freshness 哨兵(handoff_check 已覆盖表级新鲜度)",
        "解禁高峰季(次新解禁潮)按 flag 分布复评 10% 线",
        None,
        "拍板 #8 换源(2026-08-27 实测 383→1,682 codes)",
    ),
    (
        "radar.Z_THRESHOLDS",
        "src/fetch/sector_state.py",
        "inflow +0.95 / outflow -0.95 / ignite +1.45",
        "judgment",
        "四态 z 阈值 = 历史分布 P80/P20/P95(实验② 预注册定标,n=4,860 行业窗 +"
        " 20,785 概念窗 @05-18~08-27)。设计基率 inflow/outflow 各 ~20%,ignite ~6%",
        "WITH daily AS (SELECT sector_name s, snapshot_date d, main_net_inflow_yi v"
        " FROM industry_flow_history WHERE period='realtime'),"
        " win AS (SELECT s, d, sum(v) OVER (PARTITION BY s ORDER BY d"
        " ROWS BETWEEN 19 PRECEDING AND CURRENT ROW) w,"
        " row_number() OVER (PARTITION BY s ORDER BY d) rn FROM daily)"
        " SELECT (w - avg(w) OVER (PARTITION BY s)) / NULLIF(stddev_samp(w)"
        " OVER (PARTITION BY s),0) FROM win WHERE rn >= 20",
        "实际态分布长期偏离设计基率 2 倍以上(如 ignite 恒 >15%)⇒ 基线漂移重定标;"
        " 全场恒 quiet ⇒ z 管道断",
        "数据窗满 150 交易日后重跑 scripts/calibrate_radar_thresholds.py 复核分位",
        None,
        "实验② 预注册 EXP-A-radar-redflag-prereg.md(2026-08-27)",
    ),
    (
        "radar.IGNITE_LIMIT_COUNT",
        "src/fetch/sector_state.py",
        "6",
        "judgment",
        "行业当日涨停数 ignite 线 = 含零展开 P99(n=26,676)。密度分母判死"
        "(limit_list_daily.industry 与 stocks.industry 仅 4/123 重合)改自我相对化;"
        " 小行业与大行业 6 涨停不可区分(预注册已列为无法区分的情况)",
        "SELECT count(*) FROM limit_list_daily WHERE limit_status='U'"
        " AND industry IS NOT NULL GROUP BY industry, trade_date",
        "ignite 涨停腿月命中恒 0 ⇒ 线太尾;恒 >5 行业/日 ⇒ 该腿失去点火语义",
        "同 radar.Z_THRESHOLDS 复定标节奏",
        None,
        "实验② 定标(2026-08-27)",
    ),
    (
        "f0.MECH_GATES",
        "src/fetch/f0_nomination.py",
        "top12 / fund_z 0.95 / industry_n>=3",
        "judgment",
        "主线外机械发现面三道闸参数(拍板 #11:top 10-15 取 12;资金 z 线与雷达"
        " inflow 同源;机械锚行业样本下限=主持锚口径三弃权代理)。"
        "@08-27 首跑漏斗 3,694→54→43→8(锚弃权 35,共识覆盖仅 6% 所致)",
        None,
        "mechanical 提名恒 0 ⇒ 检查闸②资金证据面(lhb+icf 覆盖);恒满 12 且庭全否"
        " ⇒ 锚口径产假 RR(如行业中位被高增长票拉爆),复评行业分组粒度",
        "共识覆盖扩容或 forward_pe 列回填后,锚弃权率应显著下降——不降即复查",
        None,
        "拍板 #11 + 主持机械锚口径裁定(2026-08-27)",
    ),
]


def main() -> None:
    with db_session() as conn:
        cur = conn.cursor()
        for row in ROWS:
            cur.execute(
                """
                INSERT INTO constant_registry
                  (const_key, module, current_value, kind, measures, distribution_sql,
                   saturation_def, recheck_trigger, probe_key, owner_ref)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (const_key) DO UPDATE SET
                  module=EXCLUDED.module, current_value=EXCLUDED.current_value,
                  kind=EXCLUDED.kind, measures=EXCLUDED.measures,
                  distribution_sql=EXCLUDED.distribution_sql,
                  saturation_def=EXCLUDED.saturation_def,
                  recheck_trigger=EXCLUDED.recheck_trigger,
                  owner_ref=EXCLUDED.owner_ref, updated_at=now()
                """,
                row,
            )
        n = conn.execute("SELECT count(*) c FROM constant_registry").fetchone()
    print(f"RESULT seeded {len(ROWS)} v6a rows, registry total {n['c'] if n else '?'}")


if __name__ == "__main__":
    main()
