"""0302 · `catalyst_facts`:催化事实表(DEC-287 §6 L-4 · 2026-10-13 用户拍板 · 纯 expand · 铁律 35)

拍板原文要点:催化落(略)(按票编码 + 强度 + 时效)作**读数**进证据包 F0 行与清单理由列,**不加权**;
周会按 `catalyst_kind` 分列记分一个月再议;市值不进排序。

一行 = 一只票的一条催化事实(同一条源记录对多只票 = 多行)· 写方唯一 `src/fetch/catalyst_facts.py`
(从现成四张表归并:`company_announcement` 公告 · `cls_telegraph` 快讯 / 政策 · `research_reports` 研报 · `lhb_list` 龙虎榜 ·
0 新调用)· 幂等键 `(source, source_ref, code)`。强度三档与时效是**机械初值**(判据五件 ③ 在模块头 · 铁律 50),不进任何权重。

部署顺序无硬依赖:代码先上而本迁移未跑 ⇒ 写方 job 报错落 job_fail(不影响证据包 · 读方查不到表时该格印「催—」);
迁移先跑而代码未上 ⇒ 空表无人写。铁律 33:新表,无 view 依赖。

⚠️ revision 号:W1-D 分支自取(避开同批 W1-A / W1-B);合并时由总控按实际链改 `down_revision`。

Revision ID: 0302
Revises: 0301
Create Date: 2026-10-14
"""

from __future__ import annotations

from alembic import op

revision = "0302"
down_revision = "0301"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE catalyst_facts (
            id          bigserial PRIMARY KEY,
            code        text NOT NULL,
            trade_date  date NOT NULL,
            kind        text NOT NULL CHECK (kind IN ('公告', '快讯', '研报', '政策', '龙虎榜')),
            strength    text NOT NULL CHECK (strength IN ('强', '中', '弱')),
            title       text NOT NULL,
            source      text NOT NULL,
            source_ref  text NOT NULL,
            ts          timestamptz NOT NULL,
            expires     date NOT NULL,
            created_at  timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_catalyst_facts_src UNIQUE (source, source_ref, code)
        )
        """
    )
    op.execute("CREATE INDEX ix_catalyst_facts_code_live ON catalyst_facts (code, expires DESC)")
    op.execute("CREATE INDEX ix_catalyst_facts_date ON catalyst_facts (trade_date)")
    op.execute(
        "COMMENT ON TABLE catalyst_facts IS 'DEC-287 L-4 · 催化事实表(按票编码 · 强度三档 · 时效)· 写方唯一 "
        "src/fetch/catalyst_facts.py(归并 company_announcement / cls_telegraph / research_reports / lhb_list · 0 新调用)· "
        "读方:证据包 F0 行「兑现线索」格的「催」子格 · 今日作战面清单行 · 周会 catalyst_kind 分列 · 只作读数不加权'"
    )
    op.execute(
        "COMMENT ON COLUMN catalyst_facts.kind IS '催化类型 catalyst_kind:公告 / 快讯 / 研报 / 政策 / 龙虎榜(周会按它分列记分)'"
    )
    op.execute(
        "COMMENT ON COLUMN catalyst_facts.strength IS '机械强度三档 强 / 中 / 弱(关键词与阈值初值见写方模块头 · 不是权重)'"
    )
    op.execute(
        "COMMENT ON COLUMN catalyst_facts.expires IS '时效截止日(含)· 读方只读 expires >= 当日的行'"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS catalyst_facts")
