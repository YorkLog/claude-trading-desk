"""0354 · expand:庭裁硬事实正负面的写口(用户 2026-11-27 上午当场拍板(略)· DEC-341 · 回执 WO-COURT)

## 为什么

硬事实(公告类客观事件)的正负面原来只有两个人能结构化地裁:哨兵落对象(`catalyst_disposals.polarity`)与执行官盘中改裁
(`polarity_log`)。裁决庭读完公告正文后的看法只写在票卡论点那一句里 ⇒ 庭判成负面而标题初判是正面的硬事实,要等次晨哨兵落对象
裁成负面,事件账的核对才认(`docs/audits/redesign/STATE.md` 新口径 23)。

| 表 / 列 | 装什么 |
|---|---|
| `fact_polarity_rulings`(新表) | 落对象之外的正负面裁定:庭夜里核硬事实时裁(`daily_council`)· 执行官盘中改裁今天没有落对象的硬事实(作战台两场)· 一次裁定一行(只追加 · 同一写方重复写同值不另起一行)· `prev` = 这次裁定之前的现行裁定(谁 · 何时 · 什么 · 没人裁过 = 机器初判) |
| `catalyst_disposals.prior_ruling`(新列) | 哨兵落对象时这条硬事实已有的模型裁定(庭 / 执行官的那一条):沿用还是改判都记(`agreed`)· 改判时 why 写为什么 |

## 为什么另起一张表、不和落对象同表

落对象表的一行 = 哨兵对一条隔夜事实的四选一处置;它的读方(核条数 `missing_refs` / 晚到 `late_refs` · 资金确认 · 写口闸核对器
`catalyst` · 晨间底图卡与看板【落对象】· 机会账 · 票卡最近一条催化)都把「表里有一行」当「哨兵落了对象」。庭只裁正负面、不做四选一,
它的行进了那张表就会被当成已落对象 —— 漏的不再点名、资金确认去补一条没有对象的行。另起一张表,读正负面仍只有一个读口
`book_basis.model_polarity_of`(两张表一起读 · 谁最后裁谁算)。

expand-only:只建新表 + 加一列可空列。downgrade = 删这一列与这张表。

Revision ID: 0354
Revises: 0353
Create Date: 2026-11-27
"""

from __future__ import annotations

from alembic import op

revision = "0354"
down_revision = "0353"
branch_labels = None
depends_on = None

#: 三值与写方(`src/db/catalyst_disposals.py` 的 POLARITIES / RULING_WRITERS 同一份 · 单测钉)
_POLARITIES = ("positive", "negative", "neutral")
_WRITERS = ("daily_council", "endgame_plan_am", "endgame_plan")
#: why 最短字数(同 POLARITY_WHY_MIN_CHARS)
_WHY_MIN = 8


def _in(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def _comments(table: str, cols: dict[str, str]) -> None:
    for col, txt in cols.items():
        op.execute(f"COMMENT ON COLUMN {table}.{col} IS '{txt}'")


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS fact_polarity_rulings (
            id           bigserial   PRIMARY KEY,
            fact_id      bigint      NOT NULL REFERENCES hard_facts (id) ON DELETE CASCADE,
            fact_ref     text        NOT NULL,
            service_date date        NOT NULL,
            task_id      text        NOT NULL CHECK (task_id IN ({_in(_WRITERS)})),
            polarity     text        NOT NULL CHECK (polarity IN ({_in(_POLARITIES)})),
            why          text        NOT NULL CHECK (char_length(btrim(why)) >= {_WHY_MIN}),
            ruled_at     timestamptz NOT NULL DEFAULT now(),
            prev         jsonb,
            CHECK (fact_ref = 'hf:' || fact_id::text)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_fact_polarity_rulings_fact "
        "ON fact_polarity_rulings (fact_id, ruled_at DESC, id DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_fact_polarity_rulings_day ON fact_polarity_rulings (service_date)"
    )
    op.execute(
        "COMMENT ON TABLE fact_polarity_rulings IS "
        "'硬事实正负面裁定 · 落对象之外的那一路(用户 2026-11-27 拍板给庭开写口 · DEC-341 · 规则 judge.fact_polarity)· "
        "写方 desk_act(op=fact_polarity)· 庭夜里核硬事实时裁(daily_council)· 执行官盘中改裁今天没有落对象的硬事实(作战台两场 · "
        "今天已落对象的走 catalyst_polarity)· 一次裁定一行只追加 · 同一写方重复写同值不另起一行 · "
        "读方只有 book_basis.model_polarity_of(与 catalyst_disposals 一起读 · 谁最后裁谁算)· 哨兵核条数与晚到不读本表'"
    )
    _comments(
        "fact_polarity_rulings",
        {
            "fact_id": "硬事实表 hard_facts.id(写口核存在 · 外键)",
            "fact_ref": "hf：<fact_id>(与落对象表 fact_ref 同一种写法 · CHECK 钉)",
            "service_date": "这条裁定从哪个交易日起算数 · 庭 = 庭日之后第一个交易日(trading_session.night_service_date)· 执行官 = 当天",
            "task_id": "谁裁的(daily_council 裁决庭 · endgame_plan_am / endgame_plan 作战台上午场 / 下午场)",
            "polarity": "正面 positive / 负面 negative / 中性 neutral(读正文后裁 · 机器按标题的初判在 hard_facts.polarity)",
            "why": "一句为什么(带来源标签 · ≥8 字)",
            "ruled_at": "裁定时刻(谁最后裁谁算 · 与落对象的 updated_at 比)",
            "prev": "这次裁定之前的现行裁定 {source ruling / disposal / machine, ruling_id?, disposal_id?, by, at, polarity, why?} · 没人裁过 = 机器初判",
        },
    )
    op.execute("ALTER TABLE catalyst_disposals ADD COLUMN IF NOT EXISTS prior_ruling jsonb")
    op.execute(
        "COMMENT ON COLUMN catalyst_disposals.prior_ruling IS "
        "'哨兵落对象时这条硬事实已有的模型裁定(庭 / 执行官在 fact_polarity_rulings 里的那一条 · 用户 2026-11-27 拍板给庭开写口)· "
        "{source, ruling_id, by, at, polarity, why, agreed 沿用为真 · 改判为假} · NULL = 落对象之前没人裁过 · 只有 hf 硬事实才有'"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE catalyst_disposals DROP COLUMN IF EXISTS prior_ruling")
    op.execute("DROP TABLE IF EXISTS fact_polarity_rulings")
