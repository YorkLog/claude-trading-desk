"""0138 · 覆盖档案加「行业归属覆盖」通道(2026-08-16 ·用户拍板口径)

## 它补的那一句

>用户:「在建个股档案还是什么合适的时候应该给他一个**跟他主业最相关的行业分类**,
> 不管是申万 L3 还是 L2 的分类,要是主营业务最相关的」

真核 @2026-08-16:申万 L3 对**持仓 + key_stocks + 候选池 270/270 = 100% 覆盖**,
且粒度恰好(集成电路封测 / 印制电路板 / 通信网络设备及器件)。
⇒ **默认口径直接用申万 L3,不需要人工给每只票填一遍。**

本 migration 只加**覆盖通道**:深研判定「申万归错了、主营其实是别的」时才填。
`src/core/industry.py::resolve()` 是唯一出口,覆盖值优先于申万。

## 🔴 覆盖必须带理由(CHECK 约束)

一个能推翻客观分类的字段,如果可以不写理由地填,它就会变成
「LLM 觉得这票像 AI 就把它挪进 AI」的口子 —— 那正是用户要治的那个病
(「按叙事邻接扩张…那不是分类,是六度分隔」)。
⇒ `industry_override IS NULL OR industry_override_reason IS NOT NULL` 做成 DB 级 CHECK。

## 为什么放档案而不是新建一张表

覆盖是**深研的产物**(判定主营与申万不符属于产业链研究结论),档案就是深研产物的载体;
且档案有版本(`version_n` / `supersedes_id`),覆盖跟着版本走 ⇒ 改了哪一版可追。
新建一张表则要自己再造一套版本与失效语义。

⚠️ 铁律 33:本表有 view(`v_dossier_current`)⇒ 同一 migration 内必须 refresh。

⚠️ 2026-08-16用户拍板 · 重大变更需当场拍板 · 不允许凭感觉删除
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0138"
down_revision = "0137"
branch_labels = None
depends_on = None

_VIEW = "v_dossier_current"


def _recreate_view() -> None:
    """铁律 33:`CREATE VIEW … SELECT *` 在 CREATE 时就把 `*` 展开成列表存进 pg_views,
    后续 ADD COLUMN **不会**传播到 view ⇒ 加列必须同批 DROP + CREATE。
    (2026-05-22 真测铁证:alembic 0020 加列漏 refresh,3 个 view 缺列,
     `query_decisions` 直接 UndefinedColumn,R4 Round 1 四道 hard gate 全 fail。)
    """
    # ⚠️ **逐字复刻线上定义**(`pg_views` 真读 @2026-08-16),只让 `*` 重新展开以带上新列。
    #    线上 ORDER BY 是 `code, version_n DESC` —— **没有** `created_at DESC`;
    #    顺手"补齐"它就是在加列的同时**改了取版本的语义**,那是另一回事,不该混进来。
    op.execute(f"DROP VIEW IF EXISTS {_VIEW}")
    op.execute(
        f"""
        CREATE VIEW {_VIEW} AS
        SELECT DISTINCT ON (code) *
        FROM coverage_dossier
        WHERE status = 'active'
        ORDER BY code, version_n DESC
        """
    )


def upgrade() -> None:
    op.add_column(
        "coverage_dossier",
        sa.Column(
            "industry_override",
            sa.Text,
            comment="深研判定的主营行业(覆盖申万 L3)· 默认 NULL = 用申万 · 唯一出口 src/core/industry.py",
        ),
    )
    op.add_column(
        "coverage_dossier",
        sa.Column(
            "industry_override_reason",
            sa.Text,
            comment="为什么申万归错了(主营构成/客户结构证据)· 填了 override 就必须写",
        ),
    )
    op.create_check_constraint(
        "ck_dossier_industry_override_needs_reason",
        "coverage_dossier",
        "industry_override IS NULL OR industry_override_reason IS NOT NULL",
    )
    _recreate_view()


def downgrade() -> None:
    # 🔴 必须**先 DROP view 再删列** —— view 展开后真的引用了这两列,
    #    反过来会抛 `DependentObjectsStillExist`(2026-08-16 首次 round-trip 当场撞到)。
    #    铁律 33 治的是「加列忘了 refresh view」,这里是它的**对偶**:「删列忘了先拆 view」。
    op.execute(f"DROP VIEW IF EXISTS {_VIEW}")
    op.drop_constraint(
        "ck_dossier_industry_override_needs_reason", "coverage_dossier", type_="check"
    )
    op.drop_column("coverage_dossier", "industry_override_reason")
    op.drop_column("coverage_dossier", "industry_override")
    _recreate_view()
