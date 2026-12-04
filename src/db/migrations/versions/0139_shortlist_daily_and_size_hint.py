"""0139 · F0 入围表落库 + `size_hint` 进决策行(2026-08-16 · 阶段 2 线B 首项 · pending_work#118)

## 病因量化(开工前必做 · 本方案的前一版描述有两处不符,逐条订正)

**订正①** —— `pending_work#118` 与 `DESIGN-C §2.3` 都写「必须与 `hint_confidence` 标签同批」。
**那个标签方案 DEC-181 已经推翻了**(`SYSTEM_ISSUES_BACKLOG` ISSUE-0815L:「标签是折中 ·
铁律 41 伪装2,改为与真正的仓位计算函数同批,参数不确定性做成显式凯利分数项而非装饰标签」),
并已落地为 `position_sizing._FRACTION_BY_ODDS_SOURCE`(empirical 0.50 / anchor·prior 0.25)。
⇒ **这一半的工作已经完成,本批不重做。**

**订正②** —— 「`record_decision` 拿不到当日的 `size_hint`」**现象对,机制猜浅了**。
真相不是「没接线」,是 **`build_shortlist()` 的整张表在 PG 里根本不存在** ——
它只被 `render_pack_file()` 渲染成一个 markdown 文本表。
⇒ 不是 record_decision 拿不到,是**任何下游都拿不到**;要拿只能正则解析 md(本次量化就是这么做的)。
⇒ 同时解释了为什么 `quality_tier` 里 25 个 `shortlist.*` 字段声明了 `consumers` 却无法被
   `gen_system_map` 契约校验(线B 第二项)对账 —— **声明有了,物理载体没有。**

## 「修完那个数从多少变到多少」(纪律判据 · 答不出就是没找到真因)

| | 现状(真核 07-31~08-14) | 修完 |
|---|---|---|
| 买入侧决策有机械 hint 对照 | **0 / 22 条** | 每条都有,可对账 |
| LLM 实报 `conditional_buy` 权重 | 1.5% ~ 3.0% | **不变**(不拿常数去压它) |
| 机械 `size_hint`(08-14 重跑) | **0.7% · swing 轨 9 行全同值** | 同上 |

🔴 **第三行是本批的设计约束来源**:swing 轨 `p=0.4164`、`odds=+12/−8` **都是轨级常数**
⇒ 同轨所有票 `size_hint` 必然相同。ISSUE-0815K 订正过一次「真病是仓位与 edge 无关」——
**机械 hint 现在也与 edge 无关**。所以本批**刻意不做双向闸**:
拿一个不含标的信息的常数去卡逐票裁量,只会把 3.0% 压成 0.7%,那是**加剧怯懦**,
正对着哲学第 7 条第 4 款「建议侧无偏」。⇒ 落地形态见下。

## 落地形态:落库 + 对账 + **单向下偏闸**

- **落库**:`shortlist_daily`(20:08 build 幂等覆盖写)· 决策行带 `size_hint / sizing_basis /
  sizing_binding / size_deviation`
- **单向下偏闸**:只有 `target_position_pct` **显著低于** `size_hint` 时才要求写理由
  (`size_deviation_reason`)。**上偏不管** —— 上偏由信封/Kelly/集中度/EV 四道既有闸拦
  (闸门 15/16 + `_SINGLE_CAP_BY_TRACK`),而下偏正是第 4 款要治的怯懦,现有闸**一道都不拦**。
  🔑 这个非对称不是折中,是**对称哲学的正确实现**:闸拦上限,理由拦下偏。

## 为什么逐票化归阶段 3 是合法分期(铁律 41.2 三判据 · 逐条)

1. **真阻塞** ✅ 逐票 `p` 要 `winrate_strata` 分层样本;逐票 `odds` 要 `playbook_outcomes`
   85 条反推。都是具体的数据阻塞,不是「它属于哪一类」。
2. **真子集** ✅ 落库通道不变,阶段 3 只换输入(`p` / `odds` 变逐票),本批的表与列全部复用。
3. **等待自产解药** ✅ 🔴 **落库对账本身就在生产解药** —— 每晚一条
   `(size_hint, 实报, 偏离, 后续 t20_alpha)`。没有它,阶段 3 反推赔率时**没有对照组**。

## 铁律核对

- **铁律 33**:`decisions` 有 3 个 view(`view_stocks/futures/lh_decisions`)· 同 migration DROP+CREATE
- **铁律 35**:纯 expand(只加列不 drop)· 部署后 scheduler + Cowork app 双重启
- **铁律 41.5**(拿改动语义核已拍板清单):本改动业务语义 = 「给目标权重加一个机械对照 +
  下调时要求说明」。逐条核过 —— DEC-181/哲学第7条第4款(**要求**这么做)· DEC-123 不硬凑买入
  (不冲突:本闸不推买入)· DEC-134 反向证据门(同族,不冲突)· DEC-183 移除怯懦闸
  (**同向**:本闸只拦下调,不拦上调)· §6.2「交易摩擦 · 已拍板不做」(未触碰)。

⚠️ 阶段 2 线B 首项 · 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-185-size-hint-on-decision-row-2026-08-16.md
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0139"
down_revision = "0138"
branch_labels = None
depends_on = None


def _drop_decision_views() -> None:
    """⚠️ 铁律 33 · view 以 SELECT * 在 CREATE 时展开列定义 ⇒ 加列不 refresh 则 view 永远缺列."""
    op.execute("DROP VIEW IF EXISTS view_stocks_decisions")
    op.execute("DROP VIEW IF EXISTS view_futures_decisions")
    op.execute("DROP VIEW IF EXISTS view_lh_decisions")


def _recreate_decision_views() -> None:
    _drop_decision_views()
    op.execute(
        "CREATE VIEW view_stocks_decisions AS SELECT * FROM decisions WHERE domain = 'stocks'"
    )
    op.execute(
        "CREATE VIEW view_futures_decisions AS "
        "SELECT * FROM decisions WHERE domain = 'commodity_futures'"
    )
    op.execute("CREATE VIEW view_lh_decisions AS SELECT * FROM decisions WHERE domain = 'lh_pig'")


def upgrade() -> None:
    # ══ ① F0 入围表落库 ══════════════════════════════════════════════
    # 🔴 这张表此前**不存在** —— shortlist 只活在一个 md 文本表里。
    #    列与 `build_shortlist()` 返回的 row dict 一一对应,便于契约校验(线B 第二项)。
    op.create_table(
        "shortlist_daily",
        sa.Column("id", sa.BigInteger, autoincrement=True, nullable=False),
        sa.Column("trade_date", sa.Date, nullable=False),
        sa.Column("code", sa.Text, nullable=False),
        sa.Column(
            "track",
            sa.Text,
            comment="core/swing/t1 · NULL=判不出轨(无档案/档案没写 affinity)· 如实报不猜",
        ),
        sa.Column("name", sa.Text),
        sa.Column("sources", sa.Text, comment="五源机械预排命中的源(展示串 · 与卡面同)"),
        sa.Column("gate", sa.Text, comment="过门 / 档案bet✗ / 无档案(F1 档案门)"),
        sa.Column("track_affinity", sa.Text),
        sa.Column("industry", sa.Text, comment="申万 L3 主营(闸门分母 · 非叙事标签)"),
        sa.Column("industry_basis", sa.Text),
        sa.Column("same_industry_pct", sa.Numeric),
        sa.Column("multi_track", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("rank_in_track", sa.Integer),
        sa.Column("p", sa.Numeric, comment="该轨 calibrated_prob"),
        sa.Column("p_basis", sa.Text),
        sa.Column("odds_win", sa.Numeric),
        sa.Column("odds_loss", sa.Numeric),
        sa.Column("odds_basis", sa.Text),
        sa.Column("anchor_premium_pct", sa.Numeric),
        sa.Column("d", sa.Numeric, comment="位置折价"),
        sa.Column("ev", sa.Numeric),
        sa.Column("ev_raw", sa.Numeric),
        sa.Column("score", sa.Numeric, comment="档案 comprehensive_score"),
        sa.Column("is_holding", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("size_hint", sa.Numeric, comment="分数凯利机械算出的目标权重(0-1 小数)"),
        sa.Column("sizing_basis", sa.Text, comment="computed / fallback"),
        sa.Column(
            "sizing_reason",
            sa.Text,
            comment="PositionSizeResult.reason:computed / no_edge / ev_not_positive / "
            "prob_unavailable / odds_unavailable / compute_error",
        ),
        sa.Column(
            "sizing_binding",
            sa.Text,
            comment="PositionSizeResult.binding_constraint:最终夹住它的那一条 —— "
            "kelly(没被夹)/ single_cap / track_cap / headroom / concentration。"
            "🔴 daily_council spec 承诺『为什么只有这么多必须看得见』,靠的就是这一列",
        ),
        sa.Column("built_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id", name="pk_shortlist_daily"),
    )
    # 幂等覆盖写的落点 · PG15+ `NULLS NOT DISTINCT` ⇒ 无轨行(track IS NULL)同样受唯一约束
    # (默认 NULL <> NULL 会让同一只无轨票每次 build 都插一条新行)
    op.execute(
        "CREATE UNIQUE INDEX uq_shortlist_daily_key ON shortlist_daily "
        "(trade_date, code, track) NULLS NOT DISTINCT"
    )
    op.create_index("ix_shortlist_daily_date_track", "shortlist_daily", ["trade_date", "track"])

    # ══ ② size_hint 进决策行 ═════════════════════════════════════════
    _drop_decision_views()  # 铁律 33 · 加列前先释放 view 依赖
    op.add_column(
        "decisions",
        sa.Column(
            "size_hint",
            sa.Numeric,
            comment="当日 F0 表机械算的目标权重(0-1)· 代码层查 shortlist_daily 填 · LLM 不传",
        ),
    )
    op.add_column(
        "decisions", sa.Column("sizing_basis", sa.Text, comment="computed / fallback(同上)")
    )
    op.add_column(
        "decisions",
        sa.Column("sizing_binding", sa.Text, comment="是哪一条约束定了机械权重(同上)"),
    )
    op.add_column(
        "decisions",
        sa.Column(
            "size_deviation",
            sa.Numeric,
            comment="target_position_pct − size_hint(0-1 小数差)· 正=裁决报得比机械大 · "
            "🔴 用绝对差不用相对差:size_hint 可以是 0(no_edge / ev_gate),相对差会爆",
        ),
    )
    op.add_column(
        "decisions",
        sa.Column(
            "size_deviation_reason",
            sa.Text,
            comment="下偏超容差时必填的理由(单向下偏闸)· 上偏不要求 —— 上偏由信封/Kelly/"
            "集中度/EV 四道既有闸拦,下偏没有任何闸拦而它正是哲学第7条第4款要治的怯懦",
        ),
    )
    _recreate_decision_views()


def downgrade() -> None:
    _drop_decision_views()
    op.drop_column("decisions", "size_deviation_reason")
    op.drop_column("decisions", "size_deviation")
    op.drop_column("decisions", "sizing_binding")
    op.drop_column("decisions", "sizing_basis")
    op.drop_column("decisions", "size_hint")
    _recreate_decision_views()
    op.drop_index("ix_shortlist_daily_date_track", table_name="shortlist_daily")
    op.execute("DROP INDEX IF EXISTS uq_shortlist_daily_key")
    op.drop_table("shortlist_daily")
