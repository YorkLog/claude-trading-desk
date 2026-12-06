"""ISSUE-46 治本 · `pledge_stat_weekly` 当期质押快照(2026-08-16)

## 真病:三条生产路径在拿一张**回答不了这个问题**的表算「当前质押比例」

`share_pledge_history` 每行是一次质押**事件**(含转质押、解押未冲抵、跨年股本口径变化),
它是**历史累计 ledger**,不是快照。ISSUE-46 登记的是「下游 LLM 把它 SUM 了」——
本轮真核发现**代码路径也是错的**:`evidence_pack.py` / `early_footprint.py` /
`dossier_jobs.py` 三处都用 `MAX(pledge_pct_of_total)`,而 MAX 同样答不出「现在还押着多少」。

三源对照 @2026-08-16(真值走 tushare `pledge_stat`,DEC-105 已拍板的权威源):

| code           | ledger SUM(LLM 走的) | ledger MAX(**代码走的**) | 真值 |
|----------------|---------------------|-------------------------|------|
| XXXXXX         | N              | N                  | **0%** |
| 600760         | 35.44%              | 16.76%                  | **0%** |
| XXXXXX(**持仓**)| N            | **N**              | **0%** |
| 688150         | 98.62%              | 41.67%                  | **0%** |
| 002273         | 225.15%             | 31.48%                  | 6.87% |

**5/5 偏高 · 4/5 真值是 0%**。池内 **84/120 只**都在吃这个伪值,而「高比例质押」是
治理黑天鹅 6 项里的 VETO 级信号 —— 错值直接影响 `bet_eligible`。

🔑 与本项目最高频那族病同型:**正确的源 DEC-105(2026-06-01)就换好了**,
只不过换在 MCP 层(`get_share_pledge_status` 走 tushare),而三条 PG 生产路径没跟着改,
继续读那张 ledger。**不是没有能力,是没接线。**

## 为什么必须落 PG 而不是让 job 去调 MCP

三个消费方都是纯 SQL 的 0-LLM job(证据包 / 早期脚印 / 事件扫描),让它们各自去发 HTTP
= 三份重试/限频/降级逻辑,而 `pledge_stat` **限速 1 次/小时**。落表一次、三处读,
与其它 tushare 全市场表同构。

## 表形态(真调核过,不是照文档抄)

`pro.pledge_stat(end_date=...)` 单期 **2,219 行一次返完**(offset=3000 追加 0 行 ⇒ 无需翻页);
**只有周五与部分月末有数**(20260813/20260812/20260630 均 0 行,20260814/20260807/20260731
有数)⇒ 周频快照,配置侧 `allow_empty: true`。历史至少回溯一年(20250815 返 2,283 行)。
⚠️ **零质押的票根本不在表里**(2219 行里 2208 行 ratio>0)⇒ 读方**必须把「查不到」读成
「无当期质押」而不是「数据缺失」**,这与 MCP 侧 `_note` 的语义一致。

⚠️ 无 view 依赖(新表 · 铁律 33 不适用)· 纯 expand(只加表,不动任何现有列 · 铁律 35)。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0146"
down_revision = "0145"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pledge_stat_weekly",
        sa.Column("end_date", sa.Date(), nullable=False, comment="快照期末日(周频 · 多为周五)"),
        sa.Column("code", sa.String(length=10), nullable=False, comment="6 位代码(已剥后缀)"),
        sa.Column("pledge_count", sa.Integer(), comment="质押笔数"),
        sa.Column("unrest_pledge", sa.Numeric(20, 4), comment="无限售股质押数量(万股)"),
        sa.Column("rest_pledge", sa.Numeric(20, 4), comment="限售股质押数量(万股)"),
        sa.Column("total_share", sa.Numeric(20, 4), comment="总股本(万股)"),
        sa.Column(
            "pledge_ratio",
            sa.Numeric(8, 4),
            comment="🔴 当期质押比例 %% —— 这是「现在还押着多少」的唯一正确口径。"
            "禁用 share_pledge_history 聚合替代:那是历史累计 ledger,SUM 与 MAX 都答不出本问题"
            "(ISSUE-46 · 实测 5/5 偏高、4/5 真值为 0)",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()")),
        sa.PrimaryKeyConstraint("end_date", "code"),
        comment="tushare pledge_stat 当期质押快照(周频)· ISSUE-46 治本 · "
        "⚠️ 零质押的票不在表里 ⇒ 查不到 = 无当期质押(安全),不是数据缺失",
    )
    op.create_index("ix_psw_code_date", "pledge_stat_weekly", ["code", "end_date"])


def downgrade() -> None:
    op.drop_index("ix_psw_code_date", table_name="pledge_stat_weekly")
    op.drop_table("pledge_stat_weekly")
