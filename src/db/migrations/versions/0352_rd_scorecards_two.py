"""0352 · expand:记分侧第二段的两张表(派工单 E2 第二段 · DEC-341 · 2026-11-27)

## 为什么

| 表 | 装什么 | 规则键 |
|---|---|---|
| `scorecard_cells_daily` | 记分卡 ① 买法 × 市场状态 · ② 机器初判对模型改写(按对象类别 × 改写种类累计)· ④ 规律记分卡(路径预案命中 · 跷跷板方向 · 外盘联动 · 打法表逐字相同占比 · 各条发现自采用以来实际对预期)· 滚动门槛并排一行 —— 一卡一格一行 · 两窗 | `score.four_scorecards` · `meta.rolling_thresholds` |
| `ruling_judgement_daily` | 每一次归属 / 状态 / 龙头与角色的改写次日各判一次对错(模型改写对不对 · 机器初判对不对 · 判法写死在 method)· 改判后 30 分钟内同对象买入单列 | `score.four_scorecards` ② · `judge.machine_initial_model_final` |

都是对账读数,不进任何闸 / 档位 / 仓位。expand-only:只建新表。downgrade = 删这两张表。

Revision ID: 0352
Revises: 0351
Create Date: 2026-11-27
"""

from __future__ import annotations

from alembic import op

revision = "0352"
down_revision = "0351"
branch_labels = None
depends_on = None

_CARDS = ("entry_state", "rewrite", "regularity", "rolling", "ruler_label")
_RULING_KINDS = ("home", "state", "role")
_OBJECT_KINDS = ("reason", "cluster", "board", "stock")


def _in(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def _comments(table: str, cols: dict[str, str]) -> None:
    for col, txt in cols.items():
        op.execute(f"COMMENT ON COLUMN {table}.{col} IS '{txt}'")


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS scorecard_cells_daily (
            calc_date   date        NOT NULL,
            card        text        NOT NULL CHECK (card IN ({_in(_CARDS)})),
            row_key     text        NOT NULL,
            col_key     text        NOT NULL,
            window_td   integer     NOT NULL,
            n           integer     NOT NULL DEFAULT 0,
            n_days      integer     NOT NULL DEFAULT 0,
            cells       jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            flag        text,
            note        text,
            built_at    timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (calc_date, card, row_key, col_key, window_td)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE scorecard_cells_daily IS "
        "'记分卡格(派工单 E2 第二段 · DEC-341 · 规则 score.four_scorecards)· card entry_state 买法 × 市场状态 / rewrite 机器初判对模型改写 / "
        "regularity 规律记分卡 / rolling 滚动门槛并排 / ruler_label 标签类尺子(画像 · 筹码 · 角色 · 龙头 · 状态初判)· 一卡一格一行 · 两窗(交易日)· 只用 calc_date 之前到期的格 · 读数不是开关 · "
        "写方 src/fetch/scorecards_job.py 作业 scorecards_eod(交易日 18:05)· 读方 日报记分段 · 证据包「昨天的记分」页 · 周会'"
    )
    _comments(
        "scorecard_cells_daily",
        {
            "row_key": "行(entry_state = 入场类别 · _passed / _blocked 同一状态下放过 / 被拦的那几格;rewrite = 对象类别:改写种类;regularity = 哪一条规律;rolling = 滚动门槛键;ruler_label = 尺子键)",
            "col_key": "列(entry_state = 市场状态标签;ruler_label = 标签值 · _sep 分得开 / 分不开;rewrite / regularity / rolling = all 或子项)",
            "n": "样本数(笔 / 次 / 条)",
            "n_days": "样本落在几个交易日(同一天多只票按交易日聚类 · 有效样本的量级)",
            "cells": "JSON · 这一格的读数(收益是小数 · 比率 0~1 · 每个比率带分子分母)",
            "flag": "机器标记(只是读数)· effect_gone 效果消失 / not_separable 分不开 / big_gap 滚动值与原写死值差得离谱 · NULL = 没有",
        },
    )
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS ruling_judgement_daily (
            ruling_kind   text        NOT NULL CHECK (ruling_kind IN ({_in(_RULING_KINDS)})),
            ruling_id     bigint      NOT NULL,
            trade_date    date        NOT NULL,
            judged_on     date,
            object_key    text        NOT NULL,
            object_kind   text        NOT NULL CHECK (object_kind IN ({_in(_OBJECT_KINDS)})),
            code          text,
            ruled_by      text,
            ruled_at      timestamptz,
            model_value   text,
            machine_value text,
            actual_value  text,
            model_right   boolean,
            machine_right boolean,
            method        text        NOT NULL,
            detail        jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            buys_30m      jsonb       NOT NULL DEFAULT '[]'::jsonb,
            built_at      timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (ruling_kind, ruling_id)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE ruling_judgement_daily IS "
        "'机器初判对模型改写 · 次日各判一次对错(派工单 E2 第二段 · DEC-341 · 规则 score.four_scorecards ② · judge.machine_initial_model_final)· "
        "一次改写一行 · 判法写死在 method · 次日还没到 ⇒ judged_on NULL 两格 NULL(未到期 · 不是错)· 改判后 30 分钟内同对象买入在 buys_30m 单列 · "
        "写方 src/fetch/scorecards_job.py · 读方 记分卡 rewrite 格 · 日报 · 周会 · 读数不是开关'"
    )
    _comments(
        "ruling_judgement_daily",
        {
            "ruling_kind": "home 归属(stock_line_ruling)/ state 状态(line_state_ruling)/ role 龙头与角色(object_role_ruling)",
            "ruling_id": "那张裁定表的行号",
            "judged_on": "判对错用的那个交易日(改写那天的下一个交易日)· NULL = 还没到",
            "object_kind": "对象类别 reason 原因词线 / cluster 题材簇 / board 板块 / stock(归属改写挂在票上 · 目标对象另记 detail)",
            "model_value": "模型改写成什么(状态 / 归属对象键 / 角色)",
            "machine_value": "改写那一刻机器初判是什么",
            "actual_value": "次日实际(状态 = 次日最后一拍机器初判 · 归属 = 次日与它同涨跌更近的那个对象 · 角色 = 次日最后一拍成员表角色)",
            "model_right": "模型改写对不对(状态按好坏两组比:正常 / 再吸筹 = 好 · 待分流 / 派发确认 = 坏)· NULL = 判不出",
            "machine_right": "机器初判对不对(同一判法)· NULL = 判不出",
            "buys_30m": "JSON · 改判后 30 分钟内同对象的买入 [{decision_id, code, filled_at, fill_price, ret_to_close, ret_to_c1}]",
        },
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS ruling_judgement_daily")
    op.execute("DROP TABLE IF EXISTS scorecard_cells_daily")
