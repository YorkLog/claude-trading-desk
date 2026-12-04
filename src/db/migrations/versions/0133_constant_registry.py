"""0133 · `constant_registry` 常量↔分布绑定 + 双轨遥测(2026-08-15 · 阶段 0 D 项 · 机器②)

## 机器② 的病:常量与它所度量的分布之间没有绑定

DESIGN-C 列了 7 条,**每一条都「从上线起就错、很久没人发现」**:

| 常量 | 真值域/真分布 | 后果 | 潜伏期 |
|---|---|---|---|
| `LIMIT 60`(哨兵读新闻) | 盘中 7~9 条/窗 → **57~65 条/窗** | 12% 盘中快讯静默丢弃 | 5 天(仍在) |
| `SAFETY_MAX_ACTIVE=150` | active 266 | GC **自锁死**,池只增不减 | 数月 |
| `footprint >= 70` | 真值域 **0~1** | 该源从上线起**恒 0 命中** | 上线至 08-09 |
| `main_pctile_60 > 95` | 真值域 **0~1** | 三源从上线起从没响过 | 同上 |
| `_quota_week_start` 周六锚 | 官方是**周一** | 周末 guard 完全失明 | 一个多月 |
| `_AMPLIFY=220` | 账本少算 **227 倍** | 配额烧穿第二次 | 至 08-13 |
| `POOL_CAP=120` | active 266 | 上限形同虚设 | 数月 |

**共同形状**:常量写下的那一刻是对的,**数据分布变了之后没有任何东西会告诉它**。

## 双轨 = 两条**独立构造**互核(DESIGN-C 纪律 8:不用自己的数验证自己的设计)

- **轨1 · 注册表重算**:每条常量登记「它度量的是哪个分布」+ 一句 SQL,周期性重算 ⇒
  **理论上**该不该触顶/命中
- **轨2 · 生产路径探针**:生产代码在真实调用点打**一行结构化日志**(零 SQL、不改异常路径 ——
  阶段 0 硬约束),job 解析日志 ⇒ **实际上**触顶/命中了多少

🔴 **两轨对不上本身就是发现**:注册表说「按分布不该触顶」而生产说「天天触顶」⇒
要么分布 SQL 写错了(注册表脱离现实),要么生产路径读的不是注册表以为的那批数据。
**任一单轨都发现不了这个**。

## 三向验收(纪律 3 · PLAN 对 D 写死的判据)

- `触顶率 > 0` ⇒ 报(`LIMIT 60` 型:数据涨上来了,常量没跟)
- `命中率 恒 0` ⇒ 报(`footprint>=70` 型:阈值在值域外,这个闸从来没起过作用)
- 🔴 `命中率 恒 100%` ⇒ **也要报**(阈值形同虚设 —— 反向失效,单向判据抓不到)

⚠️ 0133 · 重大变更需用户当场拍板 · 不允许凭感觉删除
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0133"
down_revision = "0132"
branch_labels = None
depends_on = None

_KINDS = ("limit", "threshold", "quota", "window", "factor", "judgment")
_STATUSES = ("ok", "unknown", "drifted", "never_hit", "always_hit", "saturated", "no_probe")


def upgrade() -> None:
    def _in(vals: tuple[str, ...]) -> str:
        return ", ".join(f"'{v}'" for v in vals)

    op.create_table(
        "constant_registry",
        sa.Column(
            "const_key", sa.Text, primary_key=True, comment="形如 'pool_gc.SAFETY_MAX_ACTIVE'"
        ),
        sa.Column("module", sa.Text, nullable=False, comment="定义它的模块路径"),
        sa.Column(
            "current_value", sa.Text, nullable=False, comment="当前值(文本存 · 数值/日期/枚举通吃)"
        ),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column(
            "measures",
            sa.Text,
            nullable=False,
            comment="🔴 它度量的是哪个分布 —— **必填**。写不出来的常量就是机器② 的下一个受害者",
        ),
        sa.Column(
            "distribution_sql",
            sa.Text,
            comment="重算该分布的 SQL(轨1)· 返一行,列名进 observed_json · NULL = 该分布暂无法从 PG 重算",
        ),
        sa.Column("saturation_def", sa.Text, nullable=False, comment="什么算「饱和/失效」(人读)"),
        sa.Column("recheck_trigger", sa.Text, comment="复核触发条件(条件式,不是日期式)"),
        sa.Column(
            "probe_key", sa.Text, comment="轨2 探针 key(生产日志里的 const_key)· NULL = 暂无探针"
        ),
        sa.Column("observed_json", sa.JSON, comment="轨1 最近一次重算结果"),
        sa.Column("probe_json", sa.JSON, comment="轨2 最近一窗观测(触顶率 / 命中率 / 样本数)"),
        sa.Column("status", sa.Text, nullable=False, server_default="unknown"),
        sa.Column("status_detail", sa.Text),
        sa.Column(
            "cross_check", sa.Text, comment="两轨互核结论 · 'agree' / 'disagree:<说明>' / NULL"
        ),
        sa.Column("last_checked_at", sa.TIMESTAMP(timezone=True)),
        sa.Column("owner_ref", sa.Text, comment="DEC / ISSUE 出处"),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
        sa.CheckConstraint(f"kind IN ({_in(_KINDS)})", name="ck_creg_kind"),
        sa.CheckConstraint(f"status IN ({_in(_STATUSES)})", name="ck_creg_status"),
        comment=(
            "常量↔分布绑定 + 双轨遥测(0133 · 2026-08-15 · 阶段 0 D 项 · 机器②)· "
            "轨1 注册表按 distribution_sql 重算 / 轨2 生产路径结构化日志观测 · "
            "两轨对不上本身就是发现 · 三向验收:触顶率>0 / 命中率恒0 / **命中率恒100% 也报**"
        ),
    )
    op.create_index("ix_creg_status", "constant_registry", ["status"])


def downgrade() -> None:
    op.drop_index("ix_creg_status", table_name="constant_registry")
    op.drop_table("constant_registry")
