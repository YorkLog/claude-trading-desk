"""0134 · `cls_telegraph` 加 `source` / `seen_in` / `url`(2026-08-15 · 阶段 0 E 项)

## 为什么这三列一起加

**`source`** —— 表里躺着 7 个源(cls/ths/em/futu/sina + bloomberg/reuters)的行,
**没有任何一列说得出某一行是谁报的**。后果不是"不好看",是三件具体的事做不了:
1. **分源配额做不了**:全局 `LIMIT 60` 让财联社的洪水可以把当天唯一一条路透独家挤出候选集 ——
   而 DEC-173 建外媒源的**全部理由**就是那条被挤掉的独家(2026-08-04 光模块禁令)。
   fetch 层已经改成并集了,**读层还在单队列排队**。
2. **分源健康度做不了**:某个源静默死掉(返空/被封)时,总量看不出来,因为别的源还在灌。
3. **匹配面不对称无法度量**:见下。

**`seen_in`** —— `job_fetch_cls_telegraph_5min` **已经算出了这个值**(哪几个源同时报了这条),
用完就扔。多源重合度是「这条消息有多硬」的免费信号,存一列的成本换它持续可得。

**`url`** —— 外媒行此前把**链接塞在 `content` 里**(`content` 位放原文链接,不冒充正文)。
诚实,但代价是:下游统一按 `title + ' ' + content` 匹配关键词 ⇒
**中文行匹配「标题+正文」,外媒行匹配「标题+一串 URL」**。这就是方案 §5 #2 说的
「匹配面不对称」的真实形态。链接挪进 `url` 后,`content` 的语义在全表统一为「正文或 NULL」。

## 回填口径(**不猜**)

- 外媒行(`content` 以 http 开头)· 按 URL host 判:`www.reuters.com`→`reuters` /
  `www.bloomberg.com`→`bloomberg` · 同时把 `content` 挪进 `url` 并置 `content=NULL`
  (**不是删数据**:同一个字符串换了个语义正确的列)
- 中文历史行 · **一律 `unknown_pre_0134`**。五个中文源的归属**无法从已有列反推**
  (title_hash 不带源信息)⇒ 诚实标未知,**不按"财联社占多数"猜一个众数填进去**。
  猜出来的 source 会让 §分源配额 按假分布配额,比没有这一列更坏。

## 已知边界

回填后 `source='unknown_pre_0134'` 的行在分源配额里按**独立一档**处理(不并进 cls),
随时间自然衰减 —— 新行都带真 source。**不做历史行的二次归因**。

⚠️ 0134 · DEC-173(外媒源)/ DEC-117(多源 fallback)相关 · 重大变更需用户当场拍板
详见 docs/audits/RESULT-2026-08-15-E-cls-telegraph-loss-channels.md
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0134"
down_revision = "0133"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "cls_telegraph",
        sa.Column(
            "source",
            sa.Text,
            comment="首报源 cls/ths/em/futu/sina/bloomberg/reuters · "
            "unknown_pre_0134=0134 之前的中文历史行(无法从已有列反推 · 诚实标未知不猜众数)",
        ),
    )
    op.add_column(
        "cls_telegraph",
        sa.Column(
            "seen_in",
            sa.dialects.postgresql.ARRAY(sa.Text),
            comment="本轮同时报了这条的全部源(5min job 原本算完即扔)· 多源重合度=消息硬度信号",
        ),
    )
    op.add_column(
        "cls_telegraph",
        sa.Column(
            "url",
            sa.Text,
            comment="原文链接 · 外媒行此前塞在 content 里,导致下游 title+content 匹配面不对称",
        ),
    )

    # 回填 ①:外媒行 —— URL 从 content 挪进 url,source 按 host 判
    op.execute(
        """
        UPDATE cls_telegraph
        SET url = content,
            content = NULL,
            source = CASE
                WHEN content LIKE 'https://www.reuters.com/%%'   THEN 'reuters'
                WHEN content LIKE 'https://www.bloomberg.com/%%' THEN 'bloomberg'
                ELSE 'unknown_foreign'
            END
        WHERE content LIKE 'http%%'
        """
    )
    # 回填 ②:其余(中文历史行)—— 诚实标未知
    op.execute("UPDATE cls_telegraph SET source = 'unknown_pre_0134' WHERE source IS NULL")

    # 分源配额按 (source, publish_ts DESC) 取每源前 N ⇒ 没有这条索引就是每轮全表扫
    op.create_index("ix_cls_source_publish", "cls_telegraph", ["source", "publish_ts"])
    # 🔴 水位增量读(E1)按 id 递增扫「我还没看过的行」· PK 已可用,但读方还要按 publish_ts
    #    做限龄护栏 ⇒ 复合索引让「id > 水位 且 publish_ts 不太老」一次走完
    op.create_index("ix_cls_id_publish", "cls_telegraph", ["id", "publish_ts"])


def downgrade() -> None:
    op.drop_index("ix_cls_id_publish", table_name="cls_telegraph")
    op.drop_index("ix_cls_source_publish", table_name="cls_telegraph")
    # ⚠️ 回滚会把外媒行的链接留在 url 列里一并删掉 —— 先搬回 content 再删列(不丢数据)
    op.execute("UPDATE cls_telegraph SET content = url WHERE url IS NOT NULL AND content IS NULL")
    op.drop_column("cls_telegraph", "url")
    op.drop_column("cls_telegraph", "seen_in")
    op.drop_column("cls_telegraph", "source")
