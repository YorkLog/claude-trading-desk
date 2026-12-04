"""0186 · 全市场资金确认腿 `swing_fund_leg_mkt`(2026-08-30 ·用户点名(略))

## 它补的洞:资金证据这条腿对 94% 的市场是结构性 no_data

现查 2026-08-28 `redflag_daily`:`swing_fund_leg` **no_data 5,245 / pass 325**(分母 5,570)
⇒ **94.2% 的票根本没有资金确认腿**。

后果不是「少一列」——`f0_nomination` 的**主线外机械发现席第②闸**原文是
「当日真实资金/席位证据(`lhb_list` 当日席位净买 >0 **∨** `swing_fund_leg` z ≥ 0.95)」,
而资金那一半只覆盖 325 只 ⇒ **它在结构上发现不了观察面以外的票**,发现新票实际只靠席位那一半。
对一个把「漏机会比骚扰严重 100 倍」写进哲学层的系统,这是发现面的一个硬缺口。

**根因是 scope 不是 bug**:`swing_fund_leg` 读 `individual_capital_flow_daily`,
而那张表的写方(`intel_jobs.job_fetch_individual_cap_flow_eod`)口径 = `holdings ∪ candidate_pool`
(每股一次 akshare 调用,全市场跑不起)⇒ 每日 123~235 只。这是**有意的设计**,不是坏了。

## 为什么不是「把消费方指到镜像表」

全市场资金流**一直都在库里**:`ifind_individual_capital_flow_daily` 里 `source_vendor='tushare'`
的行 —— **339,429 行 / 60 个交易日 / 6,008 只 / 7 个内容列 100% 填充 / ≥20 天的 5,896 只**,
每日 6,000 行在写,**零读方**。

但**不能混写进主表**:两家的「主力」定义不同 —— 实测同码同日符号会反
(000009 akshare −525.9 万 vs tushare +672.5 万;000430 +1,594.2 万 vs −198.1 万),
中位比 0.92(同单位、同量级,**不同定义**)。`gap_selfheal.REPORT_ONLY_TABLES` 早就写死了这条纪律:
「唯一历史源 tushare moneyflow 与现役 em 口径不同…混写会污染 `swing_fund_leg` 的 20 日 z
⇒ **污染 z 比缺一天更坏**」。

⇒ 正解是**并行第二条腿,各自口径内自洽**:
`swing_fund_leg`(em 口径 · 观察面 · 原样不动)+ `swing_fund_leg_mkt`(tushare 口径 · 全市场)。
**两者的 z 不可比、不可混算**,detail 里各自自报口径。

## 为什么走 `redflag_daily` 而不是算在 f0 里

① 拍板 #7 已把(略)定为 `severity='swing_gate'` 的一行,同构;
② 它要**看得见** —— 庭要能回答「凭什么提名这只没深研过的票」,算在提名函数里就只剩一个结论;
③ `severity='swing_gate'` **不进买入闸**(`redflag_gate:207`「informational / swing_gate:
不进买入闸」)⇒ 对闸门 18 与那 48 格矩阵**完全透明**,不改任何现有判定。

Revision ID: 0186
Revises: 0185
"""

from __future__ import annotations

from alembic import op

revision = "0186"
down_revision = "0185"
branch_labels = None
depends_on = None

_CK = "ck_redflag_flag_id"

#: 现有 11 项(0167 后)+ 本次新增 —— 单一真相仍是 INTERFACES §2 契约
_IDS_OLD = (
    "st_delist",
    "audit_opinion",
    "pledge",
    "goodwill",
    "rr_geometry",
    "deduct_valuation",
    "ocf_triangle",
    "holder_reduction",
    "unlock",
    "chips",
    "consensus_gap",
    "segment",
    "direction_context",
    "swing_fund_leg",
    "major_asset_event",
)
_IDS_NEW = (*_IDS_OLD, "swing_fund_leg_mkt")


def upgrade() -> None:
    op.drop_constraint(_CK, "redflag_daily", type_="check")
    op.create_check_constraint(_CK, "redflag_daily", f"flag_id IN {_IDS_NEW!r}")


def downgrade() -> None:
    # 先删新旗的行,否则旧约束建不回来
    op.execute("DELETE FROM redflag_daily WHERE flag_id = 'swing_fund_leg_mkt'")
    op.drop_constraint(_CK, "redflag_daily", type_="check")
    op.create_check_constraint(_CK, "redflag_daily", f"flag_id IN {_IDS_OLD!r}")
