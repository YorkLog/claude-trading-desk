"""0175 · `code_facts` 代码事实表(让 `rule` / `promise` 类 wire 有探针可写 · 并消 `pending_work#261`)

## 为什么 0173/0174 不够

接线契约层的探针契约是 **SQL**,而 `table` / `field` 两类天然可测(查 PG 表)。
另外两类测不了:

| kind | 要问的问题 | SQL 答得了吗 |
|---|---|---|
| `rule` | spec 里写了「不得两轨同时下注」,**代码里有没有闸在执行它**? | ❌ 查不了代码 |
| `promise` | DEC-119 §100 承诺「把 t20 超额接进校准」,**那个载体建了没有**? | ❌ 查不了文件 |

而台账里最扎眼的几条恰恰是这两类:`#112`「只有卡面文字,没有机器闸」·
`#209`「靠 spec 文本防漏派已经失败过一次」·`#266`「检出了只写日志没人看」。
**没有代码事实表 = 这三条永远进不了接线闸。**

## 与 `pending_work#261` 是同一件事

`#261` 原文:「检查器对象集(object_set)数据化第二段(恒绿死仪表通用治法)·
第一段已落 = `CHECKERS.md` 生成物按行核对代码载体存在性 + ORPHAN 报警(**文件级**死对象)」。
本表就是第二段:把「载体在不在」从**文件级**下沉到 **符号级 / 文本级**,并且**落成表**
(而不是又一份没人天天读的 markdown —— 那正是 `CHECKERS.md` 没治住的原因)。

## 🔴 自描述:扫什么由登记表自己说

扫描器**不另立配置** —— 它读 `wiring_registry` 的 `producer_ref` / `consumer_ref`,
把形如下面三种的值当作待核事实:

    symbol:<相对路径>::<符号名>     代码里有没有这个函数/常量/类
    text:<相对路径>::<子串>         文件里有没有这句话(spec 规则的存在性)
    file:<相对路径>                 文件在不在

闭环:**wire 说要核什么 → 扫描器核 → 探针查结果**。
不给扫描器单独的清单文件 —— 那会立刻变成第二个要对账的地方(机器⑥)。

## `scanned_at` 是探针窗口的锚

探针查 `code_facts` 时**必须带 `scanned_at BETWEEN win`**:
扫描器停了 ⇒ 事实过期 ⇒ 两端返假 ⇒ wire 判红。
**「扫描器自己死了」不许表现为「一切正常」** —— 那是本项目反复栽的恒绿形态。

⚠️ 纯新建表,不动既有对象 ⇒ 回滚安全。
"""

from __future__ import annotations

from alembic import op

revision = "0175"
down_revision = "0174"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS code_facts (
            fact_key    text        PRIMARY KEY,
            kind        text        NOT NULL,
            present     boolean     NOT NULL,
            detail      jsonb       NOT NULL DEFAULT '{}'::jsonb,
            scanned_at  timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_code_facts_kind CHECK (kind IN ('symbol', 'text', 'file'))
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_code_facts_scanned ON code_facts (scanned_at DESC)")
    op.execute(
        "COMMENT ON TABLE code_facts IS "
        "'代码事实表(0175 · 消 pending_work#261 第二段)· 扫什么由 wiring_registry 的 "
        "producer_ref/consumer_ref 自描述(symbol:/text:/file: 前缀)· "
        "探针查它时必须带 scanned_at 窗口,否则扫描器死掉会表现为一切正常'"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS code_facts")
