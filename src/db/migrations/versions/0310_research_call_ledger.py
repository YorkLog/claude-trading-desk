"""0310 · 研究预判机器账 `research_call_ledger`(2026-10-18 · 研究 → 交易链路设计梳理 §6 C · 纯 expand · 铁律 35)

## 为什么有这张表

「研究层有没有辅助决策」系统此前答不出数据:周会的方向预判记分卡每周从终稿散文里逐晚判赢 / 输、不累计;
周日 ICR 上周 5 条预判 0 对 5 错只躺在一份 HTML 里;每晚分链的「预判核对」也是散文。哲学 7 要的是把研究优势转成
**可度量**的超额收益 ⇒ 本表把研究层每一个可结算的判断落成一行,0-LLM 日跑按复权收盘结算 T+1 / T+w,
周会、证据包、庭读同一本账。**只是量尺**:读数天天念,不自动改任何权重(DEC-226)。

## 口径(一行 = 一个判断)

- `kind` · `strongest_pick` 研判场最强票(对照 = 同链 key_stocks 其余成员等权)· `main_line` 作战计划主攻线
  (= 研判场明日主攻 · 篮子 = 该线清单票并梯队 · 对照 = 全 A 中位)· `predict` 研判场 / ICR 的 `PREDICT:` 行
  (up / down / beat 三种方向)· `court_bet` 庭当晚买入类裁决(`tag` 分「挂研究链 / 不挂」两组 · 对照 = 全 A 中位)。
- 入场价 = `call_date` 当日或之前最近一个交易日收盘(研判场庭日 = 当晚收盘 · ICR 周日 = 周五收盘)· 复权 = `close × adj_factor`。
- 篮子收益 = 成员等权均值(缺价的成员不计 · 全缺 ⇒ 不结算)· `bench_kind` · peers 同链成员等权 / all_a 全 A 中位 / basket 指定对照篮子。
- `verdict` · hit / miss 在 T+w 结算(up = 收益 大于 0 · down = 小于 0 · 其余 = 大于对照)· void = 窗口后再过 10 个交易日仍无价。

部署:代码先上而本迁移未跑 ⇒ 19:06 job 返 error(表不存在)走软失败、读方印「研究记分没读成」;迁移先跑而代码未上 ⇒ 表空。
本表为新表,无 view 依赖(铁律 33 不涉)。⚠️ 注释里只用「· 」/ 全角冒号(SQLAlchemy text() 把 ASCII 冒号当 bind 参数)· 不用单引号与百分号。

Revision ID: 0310
Revises: 0309
Create Date: 2026-10-18
"""

from __future__ import annotations

from alembic import op

revision = "0310"
down_revision = "0309"
branch_labels = None
depends_on = None

#: 闭集(与 `src/fetch/research_call_ledger.py` 同词 · 守卫测试钉)
CALL_KINDS = ("strongest_pick", "main_line", "predict", "court_bet")
CALL_DIRECTIONS = ("up", "down", "beat")
BENCH_KINDS = ("peers", "all_a", "basket")
VERDICTS = ("hit", "miss", "void")


def _in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


#: 建表 DDL 单一出处(测试读它在测试库建表)
DDL_CREATE = f"""
CREATE TABLE IF NOT EXISTS research_call_ledger (
    id             bigserial   PRIMARY KEY,
    call_date      date        NOT NULL,
    kind           text        NOT NULL,
    source_task    text        NOT NULL,
    subject        text        NOT NULL,
    tag            text,
    codes          text[]      NOT NULL,
    direction      text        NOT NULL DEFAULT 'beat',
    bench_kind     text        NOT NULL,
    bench_codes    text[],
    window_td      integer     NOT NULL DEFAULT 5,
    basis          text,
    source_ref     text,
    entry_date     date,
    ret_t1         numeric(10,4),
    bench_t1       numeric(10,4),
    ret_tw         numeric(10,4),
    bench_tw       numeric(10,4),
    settled_t1_on  date,
    settled_tw_on  date,
    verdict        text,
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_research_call UNIQUE (call_date, kind, source_task, subject, codes, direction, window_td),
    CONSTRAINT ck_research_call_kind CHECK (kind IN {_in(CALL_KINDS)}),
    CONSTRAINT ck_research_call_direction CHECK (direction IN {_in(CALL_DIRECTIONS)}),
    CONSTRAINT ck_research_call_bench CHECK (bench_kind IN {_in(BENCH_KINDS)}),
    CONSTRAINT ck_research_call_verdict CHECK (verdict IS NULL OR verdict IN {_in(VERDICTS)}),
    CONSTRAINT ck_research_call_window CHECK (window_td BETWEEN 1 AND 20)
)
"""

DDL_INDEX = (
    "CREATE INDEX IF NOT EXISTS ix_research_call_kind_date ON research_call_ledger (kind, call_date DESC)",
    "CREATE INDEX IF NOT EXISTS ix_research_call_unsettled ON research_call_ledger (call_date) WHERE verdict IS NULL",
)

_COMMENTS: tuple[str, ...] = (
    "COMMENT ON TABLE research_call_ledger IS '研究预判机器账 · 一行一个研究层可结算的判断(研判场最强票 · 主攻线 · PREDICT 行 · 庭买入裁决分挂不挂研究链)· "
    "0-LLM 按复权收盘结算 T+1 与 T+w 对照组 · 只是量尺不改权重 · 写方 src/fetch/research_call_ledger.py 每日 19 点 06 分 · "
    "读方 = MCP query_research_scorecard · 证据包研究记分行 · 周会方向预判记分卡'",
    "COMMENT ON COLUMN research_call_ledger.tag IS 'court_bet 分组 research_linked 或 non_research · 其余 kind 可空'",
    "COMMENT ON COLUMN research_call_ledger.bench_kind IS 'peers 同链其余成员等权 · all_a 全 A 中位 · basket 指定对照篮子 bench_codes'",
    "COMMENT ON COLUMN research_call_ledger.verdict IS 'T+w 结算 · up 收益大于 0 · down 小于 0 · beat 大于对照 · void 窗口后 10 个交易日仍无价'",
)


def upgrade() -> None:
    op.execute(DDL_CREATE)
    for stmt in DDL_INDEX:
        op.execute(stmt)
    for stmt in _COMMENTS:
        op.execute(stmt)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS research_call_ledger")
