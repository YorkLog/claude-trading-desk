"""0324 · 宽基成分月度快照表 `index_membership_monthly` + 两条写错的列注释订正(纯 expand · 用户 2026-10-30(略)· 数据彻查 T4 / T5)

## 为什么

* `config/index_membership.yaml` 是 2026-08-11 手灌的快照(as_of 07-31),文件头写着「月度需刷新」却没有任何东西刷新它 ——
  过期不报错,`chip_persona` 的 nt 信号只会用旧成分(铁律 43.2:靠人记 ⇒ 换载体)。本表由 `index_membership` job 每周一取 tushare `index_weight` 写入,
  读方取最新快照,表空才退回 yaml。
* 列注释:`block_trade_history.premium_rate` 写的「折溢价率 %」实为**小数**(−0.12 = 折价 12%);
  `earnings_express.yoy_net_profit` 写的「净利同比 %」实为**去年同期修正后净利润金额(元)**。读的人照注释理解就是错的。

## 部署(铁律 33 / 35)

新表无既有代码引用 + 只改 COMMENT ⇒ 迁移先跑无害;代码先上而迁移未跑 = job 写失败有日志、读方退 yaml。无 view 依赖。
downgrade 删表、注释还原。

Revision ID: 0324
Revises: 0323
Create Date: 2026-10-31
"""

from __future__ import annotations

from alembic import op

revision = "0324"
down_revision = "0323"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS index_membership_monthly (
            as_of       DATE NOT NULL,
            index_key   TEXT NOT NULL,
            code        TEXT NOT NULL,
            weight      DOUBLE PRECISION,
            pulled_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (as_of, index_key, code),
            CONSTRAINT ck_imm_key CHECK (index_key IN ('sse50', 'hs300', 'csi500', 'csi1000'))
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE index_membership_monthly IS "
        "'宽基成分月度快照 · 写方 src/fetch/index_membership.py(每周一 tushare index_weight · 幂等)· "
        "读方 chip_persona nt 信号(取每个指数最新 as_of · 表空退 config/index_membership.yaml)'"
    )
    op.execute(
        "COMMENT ON COLUMN index_membership_monthly.weight IS '成分权重(%)· tushare index_weight.weight 原值'"
    )
    op.execute(
        "COMMENT ON COLUMN block_trade_history.premium_rate IS "
        "'折溢价率(小数不是百分数:-0.12 = 折价 12% · 对当日收盘 · 乘 100 才是百分数)'"
    )
    op.execute(
        "COMMENT ON COLUMN earnings_express.yoy_net_profit IS "
        "'去年同期修正后净利润金额(元 · tushare express 原义 · 不是同比增速)'"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS index_membership_monthly")
    op.execute("COMMENT ON COLUMN block_trade_history.premium_rate IS '折溢价率 %'")
    op.execute("COMMENT ON COLUMN earnings_express.yoy_net_profit IS '净利同比 %'")
