"""0152 · `handoff_registry` 扩「契约九列」(PLAN 阶段0.2 · 2026-08-17).

## 它治什么:**变形边**

0150 建表时问的五问,答的全是「这条边**通不通**」。而 2026-08-17 一天之内抓到的三个实例
全是**通着的边**:

| 实例 | 边通吗 | 病在哪 |
|---|---|---|
| t_card 大盘轴 | ✅ 通 · iFinD 真给了 151 根 | 时间戳按 19 字符解析,真实 16 字符 ⇒ **每根静默丢弃** |
| 指数分钟线 | ✅ 表在 · 有 53,261 行 | **没有任何日更路径** ⇒ 读到的永远是 08-11 那一份 |
| 融资净买入 | ✅ 落库 · 有读方 | 精确到元的量被洗成 **60d 分位** ⇒ 下游拿不回绝对量 |

🔑 **断边会报错,变形边不会。** 0150 的五问一条都抓不到上面三个。
⇒ 本次扩的九列,每一列都是**一个变形维度的机器面**:

| 列 | 它让什么变得可判 | 不加会怎样(真实案例) |
|---|---|---|
| `unit` | 值的单位 | 声明「元」而值域 0~100 ⇒ 已被分位化而无人知(融资净买入) |
| `kind` | fact / derived / model / carrier | 把模型输出当事实引用 |
| `display_name` | **下游眼里它叫什么** | 「签名成交额」被叫成「净流入」(做T 卡 · 阶段8.1 要改的正是它) |
| `distribution_check` | 值分布的机器判据 | 恒定 / 恒 null 无人发现(`anchor_stale_flag` 全库恒 false,而闸门18 在读它) |
| `gate_reads_it` | **有没有闸在读它** | 有闸在读的量退化了,严重度与留痕用的量完全不同 ⇒ 分布退化要按这列升级 urgent |
| `coverage_expect` | 期望覆盖面 | LHB/大宗/内部人**只覆盖已异动票**,当全市场用 ⇒ 系统性追高 |
| `missing_semantics` | 🔴 **缺失 ≠ 0** | 同上 · 四种缺失语义混用是风险台第 1 条 |
| `calc_method` | 怎么算出来的 | 两点法 vs 序列法**符号相反**(Npp vs Npp · 链F 实证) |
| `answers_question` | 回答五问里的哪一个 | 市场级 5 档塞进个股表 ⇒ 跑三个月**零消费方**(粒度不匹配) |

## 🔴 刻意**不**给默认值 —— NULL 就是「没人填」

给 `unit` 一个 `DEFAULT 'n/a'` 会让验收判据「每行九列非空」**恒真** ——
那正是本方案反复警告的占位符病(0150 模块头:「不许拿恒真判据占位,那会让系统把断掉的边
报成健康,比没有判据更坏」)。

⇒ 列一律 nullable,**NULL 的语义是「这条边没人审过」**,由日跑核 job 如实报出来。
写入侧的强制放在 `upsert_edge` 的**必填 kwargs** 上(结构上不可能漏),不放在 DEFAULT 上。

## `check_detail` 不属于那九列

它与 `status` / `last_verified` 同族 —— **job 回写的运行结果**,不是边的契约声明。
分开的理由:九列是人写的(登记即审计),这一列是机器写的(重跑会覆盖)。

⚠️ PLAN 阶段0.2 配套 · 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/audits/PLAN-2026-08-17-UNIFIED-upgrade.md §5 阶段0
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0152"
down_revision = "0151"
branch_labels = None
depends_on = None

#: 🔴 `none` 与 `infra` 必须分开 —— 前者是**发现**(声称是信号却答不了任何一问 ⇒ 零消费方
#  的结构性成因),后者是**合法**(载体边本来就不回答投资问题)。
#  合成一个值 = 把 24 条正常的载体边和 1 条真缺陷混在一起,两边都看不出来。
_QUESTIONS = (
    "buy_or_not",  # 买不买
    "when_to_buy",  # 什么时候买
    "how_to_buy",  # 怎么买(执行/分批)
    "total_position",  # 总仓位
    "new_direction",  # 开不开新方向
    "research_input",  # 研究输入(喂档案/方向 · 不直接下注)
    "infra",  # 载体/基础设施边 · 合法地不回答五问
    "none",  # 🔴 声称是信号,却答不了任何一问 = 粒度错配
)

#: 🔴 风险台第 1 条的机器面。四种缺失**不许混**:
#  `no_event` 当 `true_zero` 加总 ⇒ 偏向已异动票 ⇒ 与北极星「早期埋伏」方向相反。
_MISSING = (
    "not_applicable",  # 这条边不产数值(载体边)
    "no_event",  # 🔴 只覆盖已发生该事件的票 · 缺失 = 没发生,**不是 0**
    "not_collected",  # 该采而未采(采集缺口)· 缺失 = 我们没去拿
    "true_zero",  # 全面覆盖且确实为零 · **只有这一种能当 0 加总**
    "unknown",  # 还没查清(如实标 · 不许拿 true_zero 顶)
)

_KINDS = ("fact", "derived", "model", "carrier")


def upgrade() -> None:
    op.add_column(
        "handoff_registry",
        sa.Column("unit", sa.Text, comment="值的单位 · 量级断言的依据 · 载体边写 'n/a'"),
    )
    op.add_column(
        "handoff_registry",
        sa.Column("kind", sa.Text, comment="fact / derived / model / carrier"),
    )
    op.add_column(
        "handoff_registry",
        sa.Column("display_name", sa.Text, comment="🔴 下游(卡面/LLM)眼里它叫什么"),
    )
    op.add_column(
        "handoff_registry",
        sa.Column(
            "distribution_check",
            sa.Text,
            comment="分布判据 `sql: SELECT ... lo, hi, n_distinct, n_null, n_total` 或 'manual'",
        ),
    )
    op.add_column(
        "handoff_registry",
        sa.Column(
            "gate_reads_it",
            sa.Boolean,
            comment="🔴 有没有闸在读它 · 为真则分布退化升级 urgent",
        ),
    )
    op.add_column(
        "handoff_registry",
        sa.Column("coverage_expect", sa.Text, comment="期望覆盖面(只数/全市场/仅已异动票…)"),
    )
    op.add_column(
        "handoff_registry",
        sa.Column("missing_semantics", sa.Text, comment="🔴 缺失语义 · 见 _MISSING 五值"),
    )
    op.add_column(
        "handoff_registry",
        sa.Column("calc_method", sa.Text, comment="怎么算出来的(治两点法/序列法这类口径分叉)"),
    )
    op.add_column(
        "handoff_registry",
        sa.Column("answers_question", sa.Text, comment="回答五问里的哪一个 · 见 _QUESTIONS"),
    )
    # ── job 回写列(与 status / last_verified 同族 · 不属那九列)──────────
    op.add_column(
        "handoff_registry",
        sa.Column("check_detail", sa.Text, comment="日跑核 job 回写:红在哪一条判据上"),
    )

    _q = "','".join(_QUESTIONS)
    op.create_check_constraint(
        "ck_handoff_answers_question",
        "handoff_registry",
        f"answers_question IS NULL OR answers_question IN ('{_q}')",
    )
    _m = "','".join(_MISSING)
    op.create_check_constraint(
        "ck_handoff_missing_semantics",
        "handoff_registry",
        f"missing_semantics IS NULL OR missing_semantics IN ('{_m}')",
    )
    _k = "','".join(_KINDS)
    op.create_check_constraint(
        "ck_handoff_kind_col",
        "handoff_registry",
        f"kind IS NULL OR kind IN ('{_k}')",
    )
    # 🔴 刻意**不**给 `unit` 加 CHECK:单位词表会随新边增长,而加词表要动 migration。
    #    未知单位由日跑核 job 报红(拒识优于放行)—— 失败方向对了就不必用 schema 锁死。


def downgrade() -> None:
    op.drop_constraint("ck_handoff_kind_col", "handoff_registry", type_="check")
    op.drop_constraint("ck_handoff_missing_semantics", "handoff_registry", type_="check")
    op.drop_constraint("ck_handoff_answers_question", "handoff_registry", type_="check")
    for col in (
        "check_detail",
        "answers_question",
        "calc_method",
        "missing_semantics",
        "coverage_expect",
        "gate_reads_it",
        "distribution_check",
        "display_name",
        "kind",
        "unit",
    ):
        op.drop_column("handoff_registry", col)
