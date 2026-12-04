"""0171 · shadow_positions 血缘互斥(v6 组B · 2026-08-27 · 策略纪元虚拟单真跑修复)

⚠️ v6 切换批(2026-08-27)· 重大变更需用户当场拍板 · 不允许凭感觉删除

## 它修什么(集成测试真跑抓出,不是设计时想到的)

0165 建了策略纪元(`shadow_strategy_epochs` + `shadow_virtual_orders`),语义写死
「虚拟单**不入 decisions**」—— 这是校准链隔离的核心。但 `shadow_positions.source_decision_id`
是 **NOT NULL**(decisions-源纪元时代的假设),而虚拟单的 decision 血缘恒为 NULL
⇒ **整条策略纪元链在真库上一插就炸**(NotNullViolation)。

施工时只在纯函数层测了悲观成交规则(FakeConn),**从没真跑过一次虚拟单入库** ——
典型「新分支零覆盖:测试全绿,是因为绿的那些走的全是旧分支」(2026-08-27 T 组同型自曝
后全组自查,本条即自查产物)。

## 为什么不是简单放松 NOT NULL

放松了,decisions 源纪元「忘写 source_decision_id」就会变成静默通过 —— 原 NOT NULL
的保护力凭空消失。故同批加**血缘互斥 CHECK**:

    (source_decision_id IS NULL) <> (virtual_order_id IS NULL)

即两种血缘**恰有其一**:decisions 源必须有 decision 血缘(保护力原样保留);
虚拟单必须有 virtual_order_id **且结构上不许挂 decision 血缘** ——
「虚拟单不入 decisions」由此从**写侧约定**升级为 **DB 层不变量**
(约定靠人记得,不变量靠引擎;铁律 43.2「换载体不是加纪律」的同款手法)。

## 安全性(铁律 35 expand/contract)

- 放松 NOT NULL = expand,不破坏任何运行中代码
- 新 CHECK 对存量满足:@2026-08-27 现查 22 行全部有 decision 血缘且 virtual_order_id 全 NULL
- 铁律 33 已核:`shadow_positions` 无任何依赖 view(pg_views 现查零命中)
"""

from __future__ import annotations

from alembic import op

revision = "0171"
down_revision = "0170"
branch_labels = None
depends_on = None

_LINEAGE_CK = "ck_shadow_positions_lineage_xor"


def upgrade() -> None:
    op.alter_column("shadow_positions", "source_decision_id", nullable=True)
    op.create_check_constraint(
        _LINEAGE_CK,
        "shadow_positions",
        "(source_decision_id IS NULL) <> (virtual_order_id IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(_LINEAGE_CK, "shadow_positions", type_="check")
    # 回 0170 前状态:NOT NULL 无法容纳虚拟单行 ⇒ 先清它们(它们是 0165+ 引入的形态,
    # 回退到不支持该形态的版本时删除如实 —— 与 0165 downgrade 清 backfill 行同款)
    op.execute("DELETE FROM shadow_positions WHERE virtual_order_id IS NOT NULL")
    op.alter_column("shadow_positions", "source_decision_id", nullable=False)
