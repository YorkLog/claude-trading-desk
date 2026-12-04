"""0196 · 倒T 反事实回填改「真成交条件」· `pending_work#300` §3③(2026-08-30用户拍板)

## 病:一个假设凭空造出 +210bp

`t_card_job._backfill` 对 `advice_side='dao_t'` 的行**无条件**算 pnl —— 分支写的是
`elif side == 'dao_t' and ref:`,**没有任何成交条件**。等价于假设「挂在当日最高价的
卖单必然成交」。0195 已经让列**自报**这是 `optimistic_upper`,但没改算法(那属于口径
变更,当时刻意不动以保历史可比)。

本轮把它改掉,因为实测证明这不是「略乐观」而是**方向性错误**:

| 口径 | 10:30 | 13:30 |
|---|---:|---:|
| 真实成交率(slot 后价格是否回到 ref) | **39.7%** | **19.8%** |
| 现口径(必然成交) | **+181.4bp** | **+224.4bp** |
| 诚实(未成交=0 · 扣 11bp) | **−11.7bp** | **−4.8bp** |

样本 = `intraday_bars_daily` 1min · 349 只(= 做T 的真实作用人群)× 234 交易日 ×2 时点
= 75,083 标的日。用系统真推过的 9 张倒T 卡逐张重算,两个独立样本对上了:
现记 hypo 均值 **+202.6bp** → 诚实 **−7.7bp**;log 里最漂亮的三个数
(+704.26 / +398.59 / +384.62)**全部从未成交**,唯二真成交的两张都是亏的。

## 为什么加值域而不是改现有值

- `realized_fill` —— 倒T:**过了成交条件**(slot 之后最高价 ≥ ref)才算,收盘买回。
- `fill_unmet` —— 倒T:分钟线在库、但价格没回到 ref ⇒ 当天**没有这笔交易**,pnl=0。
- `fill_unknown` —— 倒T:该 (code, date) **没有分钟线**,成交与否**判不了**
  ⇒ pnl 记 **NULL**(三态铁规:no_data ≠ 0;折成 0 正是本轮在治的那种病)。

🔴 旧值 `optimistic_upper` **保留不删**:历史 9 行是按旧算法算的,改标签会让
「那几个数当时是怎么来的」查不出来。新旧并存 + 各自自报 = 唯一能同时保住
可比性与诚实性的做法(与 0195 同一思路)。

Revision ID: 0196
Revises: 0195
"""

from __future__ import annotations

from alembic import op

revision = "0196"
down_revision = "0195"
branch_labels = None
depends_on = None

_NEW_CHECK = (
    "hypo_basis IN ('lower_bound', 'optimistic_upper', 'not_applicable', "
    "'realized_fill', 'fill_unmet', 'fill_unknown')"
)
_OLD_CHECK = "hypo_basis IN ('lower_bound', 'optimistic_upper', 'not_applicable')"


def upgrade() -> None:
    # CHECK 约束名由 PG 自动生成,按 conrelid+contype 找它(不硬写名字 —— 硬写会在
    # 主/测两库不同名时静默失败,而 CHECK 放宽失败是「新值写不进去」这种延迟爆炸)
    op.execute(
        f"""
        DO $$
        DECLARE cname text;
        BEGIN
          SELECT con.conname INTO cname
            FROM pg_constraint con
            JOIN pg_class rel ON rel.oid = con.conrelid
           WHERE rel.relname = 'intraday_t_card_log'
             AND con.contype = 'c'
             AND pg_get_constraintdef(con.oid) ILIKE '%hypo_basis%';
          IF cname IS NOT NULL THEN
            EXECUTE format('ALTER TABLE intraday_t_card_log DROP CONSTRAINT %I', cname);
          END IF;
          ALTER TABLE intraday_t_card_log
            ADD CONSTRAINT ck_itcl_hypo_basis CHECK ({_NEW_CHECK});
        END $$;
        """
    )
    op.execute(
        # ⚠️ 铁律 38③ 同族:SQLAlchemy `text()` 把 `:word` 当绑定参数 ——
        #    首版这条 COMMENT 写「新算法:realized_fill(…」当场被解析成 `%(realized_fill)s` 报错。
        #    ⇒ 冒号后面**不许直接跟标识符字符**(用「 = 」或全角冒号「:」)。
        "COMMENT ON COLUMN intraday_t_card_log.hypo_basis IS "
        "'#290/#300 · hypo_pnl_bp 这一行是哪种口径。正T = lower_bound(有触发条件·收盘平掉)。"
        "倒T 新算法(0196)= realized_fill(slot 后价格回到 ref = 真成交)/ fill_unmet(没回到 ⇒ 当天无此笔·pnl=0)/ "
        "fill_unknown(无分钟线·成交与否判不了 ⇒ pnl 记 NULL,不折 0)。"
        "倒T 旧算法遗留 = optimistic_upper(必然成交假设 · 实测高估约 +210bp · 保留供历史可比,禁与新值混算)。"
        "not_applicable = 对照组。🔴 禁跨 basis 池化统计'"
    )


def downgrade() -> None:
    # 先把新值行归回旧值,否则旧 CHECK 加不上(现存行会当场炸 —— 0165 已踩过这个坑)
    op.execute(
        "UPDATE intraday_t_card_log SET hypo_basis='optimistic_upper' "
        "WHERE hypo_basis IN ('realized_fill','fill_unmet','fill_unknown')"
    )
    op.execute(
        f"""
        DO $$
        DECLARE cname text;
        BEGIN
          SELECT con.conname INTO cname
            FROM pg_constraint con
            JOIN pg_class rel ON rel.oid = con.conrelid
           WHERE rel.relname = 'intraday_t_card_log'
             AND con.contype = 'c'
             AND pg_get_constraintdef(con.oid) ILIKE '%hypo_basis%';
          IF cname IS NOT NULL THEN
            EXECUTE format('ALTER TABLE intraday_t_card_log DROP CONSTRAINT %I', cname);
          END IF;
          ALTER TABLE intraday_t_card_log
            ADD CONSTRAINT ck_itcl_hypo_basis CHECK ({_OLD_CHECK});
        END $$;
        """
    )
