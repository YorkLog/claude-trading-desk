"""前瞻一致预期 EPS —— **全系统单一口径**(2026-09-08 · PLAN B5-6 / 治机器③口径分裂).

## 为什么要有这个模块

2026-09-08 的列级审计抓到 `stocks.forward_pe` 是一列 **5,898 行 0 个非空的空列**,
而 `CLAUDE.md` 铁律 12 钦定(略)。
补写它的时候撞出一件更要紧的事:**LLM 面早就有一套前瞻估值**
(`evidence_pack._forward_valuation`,seg5 在给裁决庭看),而它用的是**另一个源**。

| | `stocks.forward_pe`(补写前的自然做法) | 证据包 seg5 |
|---|---|---|
| 源 | `stocks.consensus_eps_fy1`(当年 · 原列 `consensus_eps_2026` · W1a 起读相对年列 · ← 同花顺聚合口) | `consensus_report_rc`(券商研报明细) |
| 聚合 | 同花顺给的那个数 | **每家券商只取最新一篇 → 中位数** |
| 年份 | 写死在列名里 | **从数据日期推** |
| 覆盖数 | 无 | 带 `n_org` |

⇒ 照自然做法填满那一列,系统就会有**两个都叫「前瞻 PE」而数值不同**的东西 ——
   那正是用户那句病因的说明:(略)

🔑 **治法不是在两处各写一句注释说明它们不同**(那是把问题交给读的人),
   **是让两边物理上共用同一段 SQL** —— 分裂在结构上不可能发生,而不是靠纪律不发生。
   ⇒ 本模块 = 那段 SQL 与它的口径说明的**唯一住址**;
     `evidence_pack` / `four_price_readings` / `update_consensus_tracking` 都 import 它,谁都不再自己写一份。

## 口径五条(都写死在 SQL 里,不留给读者猜)

1. **每家券商只取其最新一篇** —— 同一 org 多次发报只算一次,否则勤发报的券商权重被放大
2. **取中位数不是均值** —— 一致预期的尾部很长,同一票 eps 预测能差 3 倍
3. **年份从数据日期推,不硬编码** —— `fwd_pe_2026e` 这种带年份的键名是时间炸弹
4. **`eps <= 0` 的预测不剔除、但不算 PE**(2026-10-31 · 数据彻查 T8 · XXXXXX 实证)——
   亏损预测是**真预测**,必须进「每家取最新一篇」「新鲜度」「中位」三步;`eps_fyN` 如实给中位(可为负),
   `turned_loss_fyN` = 选用集中位 ≤ 0 ⇒ 读方印「转亏」,**不算 PE / PEG / 隐含增速**(负 PE 会被读成「很便宜」)。
   旧口径先 `eps > 0` 过滤再分新鲜:一家券商披露后改成亏损预测,它的新报告被扔,**回退到它自己的旧正 EPS**,
   于是「披露后全转亏」被读成「披露后无人更新 + 旧正 EPS 的 PE」(XXXXXX:披露后 中金 N · 国泰海通 N ·
   华泰 −0.38 全转亏,旧口径卡面印「26E PE27.6 · PEG0.9 · 披露后仅 0 家更新」)。
   → 病在**过滤顺序**:剔除放在新鲜度判定之前 = 最该被看见的那批新报告恰是被剔掉的。
5. **只取该票最近一次业绩披露之后的报告(新鲜度筛 · ISSUE-0903M · 2026-09-18)** ——
   披露三源取最晚:`financial_statements.announcement_date`(定期报告)·
   `earnings_express.ann_date`(快报)· `earnings_forecast.ann_date`(预告);
   报告日 **≥** 那一天的才算「新鲜」(同日算:当天的点评已看过披露)。
   **新鲜家数 < `FRESH_MIN_ORGS`(3)⇒ 回退全窗中位并标 `stale_mix=true`**;
   披露日在库里根本查不到 ⇒ 无法筛,走全窗并标 `stale_mix=NULL`(「不知道」不写成「没混旧」)。

   > **为什么必须筛(XXXXXX 实证 · 2026-09-03 裁决庭挑战 agent 抓到)**:
   > 365 天全窗 39 家中位隐含 EPS **1.92** ⇒ 26E PE 24.9 · 较行业**折价 1.7%**;
   > 半年报(08-30 集体下修)之后 7 家中位 **1.56** ⇒ 30.7 · **溢价 21%**。
   > **同一个数字两个方向** —— 旧预测不是「多几个样本」,是另一个世界的数。
   > 只印警示不改口径 = 把剔旧的活留给读的人,ISSUE 的病继续留在读数上。

⚠️ 改这里 = 同时改证据包 seg5 / 方向页同环倍数 / `stocks.forward_pe`。**这是它的目的,不是副作用。**
"""

from __future__ import annotations

from datetime import date
from typing import Any

from psycopg.rows import dict_row

#: 新鲜家数门槛:披露后至少这么多家券商更新过,才用新鲜子集;不够就回退全窗并标 `stale_mix`
#: (3 = 中位数最少要有三个点才不是「取两个的平均」;不是拍脑袋,是中位数的最小样本)
FRESH_MIN_ORGS = 3

#: 前瞻 EPS 单一真相 SQL(口径见模块 docstring 五条)
#:
#: 🔴 **本常量原先住在 `evidence_pack.py` 里叫 `_SQL_FWD`** —— 搬出来的唯一理由是
#:    「有第二个消费方了」:`stocks.forward_pe` 也要它。留在原处会逼第二个消费方
#:    自己写一份,而第二份从写下的那一刻起就开始漂。
#:
#: 输出列(每个 fy 一组):`eps_fyN`(选用的中位)· `n_org_fyN`(选用集家数)·
#: `fresh_n_fyN`(披露后更新过的家数 · 披露日未知 ⇒ NULL)· `oldest_rd_fyN`(选用集里最旧一篇报告日)·
#: `stale_mix_fyN`(true = 新鲜不足回退全窗 · false = 用的新鲜子集 · NULL = 披露日未知)· `latest_disclosure` ·
#: `turned_loss_fyN`(选用集中位 ≤ 0 = 转亏)· `neg_n_fyN`(选用集里预测 ≤ 0 的家数)·
#: `fresh_neg_n_fyN`(披露后新鲜报告里预测 ≤ 0 的家数 · 披露日未知 ⇒ NULL ——
#: 新鲜不足 3 家回退全窗时,披露后那几家若是亏损预测,读方靠它在卡面补一句,不让旧正 EPS 的 PE 独自站台)。
#: ⚠️ `eps_fyN` 可为负;读方**不得**拿它直接算 PE / PEG / 增速 / 排序(见口径第 4 条)。
SQL_FORWARD_EPS = """
WITH disc AS (
    SELECT code, max(ann_date) AS latest_disclosure FROM (
        SELECT code, announcement_date AS ann_date FROM financial_statements
        WHERE code = ANY(%(codes)s) AND announcement_date <= %(d)s
        UNION ALL
        SELECT code, ann_date FROM earnings_express
        WHERE code = ANY(%(codes)s) AND ann_date <= %(d)s
        UNION ALL
        SELECT code, ann_date FROM earnings_forecast
        WHERE code = ANY(%(codes)s) AND ann_date <= %(d)s
    ) u GROUP BY code
), src AS (
    SELECT r.ts_code, r.quarter, r.eps, r.org_name, r.report_date,
           dd.latest_disclosure,
           (dd.latest_disclosure IS NOT NULL AND r.report_date >= dd.latest_disclosure) AS fresh,
           ROW_NUMBER() OVER (PARTITION BY r.ts_code, r.quarter, r.org_name
                              ORDER BY r.report_date DESC) AS rn
    FROM consensus_report_rc r
    LEFT JOIN disc dd ON dd.code = r.ts_code
    WHERE r.ts_code = ANY(%(codes)s)
      AND r.eps IS NOT NULL AND r.eps <> 'NaN'::numeric
      AND r.report_date <= %(d)s AND r.report_date >= %(d)s::date - 365
      AND r.quarter IN (to_char(%(d)s::date, 'YYYY') || 'Q4',
                        to_char(%(d)s::date + 365, 'YYYY') || 'Q4')
), agg AS (
    SELECT ts_code AS code, quarter, latest_disclosure,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY eps) FILTER (WHERE fresh) AS eps_fresh,
           count(*) FILTER (WHERE fresh)                                          AS n_fresh,
           min(report_date) FILTER (WHERE fresh)                                  AS oldest_fresh,
           count(*) FILTER (WHERE fresh AND eps <= 0)                             AS neg_fresh,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY eps)                       AS eps_all,
           count(*)                                                               AS n_all,
           count(*) FILTER (WHERE eps <= 0)                                       AS neg_all,
           min(report_date)                                                       AS oldest_all
    FROM src WHERE rn = 1 GROUP BY 1, 2, 3
), med AS (
    SELECT code, quarter, latest_disclosure,
           CASE WHEN n_fresh >= %(min_fresh)s THEN eps_fresh    ELSE eps_all    END AS eps_med,
           CASE WHEN n_fresh >= %(min_fresh)s THEN n_fresh      ELSE n_all      END AS n_org,
           CASE WHEN n_fresh >= %(min_fresh)s THEN oldest_fresh ELSE oldest_all END AS oldest_rd,
           CASE WHEN n_fresh >= %(min_fresh)s THEN neg_fresh    ELSE neg_all    END AS neg_n,
           CASE WHEN latest_disclosure IS NULL THEN NULL ELSE neg_fresh END      AS fresh_neg_n,
           CASE WHEN latest_disclosure IS NULL THEN NULL ELSE n_fresh END        AS fresh_n,
           CASE WHEN latest_disclosure IS NULL THEN NULL
                WHEN n_fresh >= %(min_fresh)s THEN false ELSE true END           AS stale_mix
    FROM agg
)
SELECT code,
       to_char(%(d)s::date, 'YYYY')::int              AS fy1_year,
       to_char(%(d)s::date + 365, 'YYYY')::int        AS fy2_year,
       max(eps_med)   FILTER (WHERE quarter = to_char(%(d)s::date, 'YYYY') || 'Q4')       AS eps_fy1,
       max(eps_med)   FILTER (WHERE quarter = to_char(%(d)s::date + 365, 'YYYY') || 'Q4') AS eps_fy2,
       max(n_org)     FILTER (WHERE quarter = to_char(%(d)s::date, 'YYYY') || 'Q4')       AS n_org_fy1,
       max(n_org)     FILTER (WHERE quarter = to_char(%(d)s::date + 365, 'YYYY') || 'Q4') AS n_org_fy2,
       max(fresh_n)   FILTER (WHERE quarter = to_char(%(d)s::date, 'YYYY') || 'Q4')       AS fresh_n_fy1,
       max(fresh_n)   FILTER (WHERE quarter = to_char(%(d)s::date + 365, 'YYYY') || 'Q4') AS fresh_n_fy2,
       max(oldest_rd) FILTER (WHERE quarter = to_char(%(d)s::date, 'YYYY') || 'Q4')       AS oldest_rd_fy1,
       max(oldest_rd) FILTER (WHERE quarter = to_char(%(d)s::date + 365, 'YYYY') || 'Q4') AS oldest_rd_fy2,
       bool_or(stale_mix) FILTER (WHERE quarter = to_char(%(d)s::date, 'YYYY') || 'Q4')       AS stale_mix_fy1,
       bool_or(stale_mix) FILTER (WHERE quarter = to_char(%(d)s::date + 365, 'YYYY') || 'Q4') AS stale_mix_fy2,
       bool_or(eps_med <= 0) FILTER (WHERE quarter = to_char(%(d)s::date, 'YYYY') || 'Q4')       AS turned_loss_fy1,
       bool_or(eps_med <= 0) FILTER (WHERE quarter = to_char(%(d)s::date + 365, 'YYYY') || 'Q4') AS turned_loss_fy2,
       max(neg_n)     FILTER (WHERE quarter = to_char(%(d)s::date, 'YYYY') || 'Q4')       AS neg_n_fy1,
       max(neg_n)     FILTER (WHERE quarter = to_char(%(d)s::date + 365, 'YYYY') || 'Q4') AS neg_n_fy2,
       max(fresh_neg_n) FILTER (WHERE quarter = to_char(%(d)s::date, 'YYYY') || 'Q4')       AS fresh_neg_n_fy1,
       max(fresh_neg_n) FILTER (WHERE quarter = to_char(%(d)s::date + 365, 'YYYY') || 'Q4') AS fresh_neg_n_fy2,
       max(latest_disclosure)                                                                  AS latest_disclosure
FROM med GROUP BY code
"""


def forward_eps(
    conn: Any, codes: list[str], d: date, *, min_fresh: int = FRESH_MIN_ORGS
) -> dict[str, dict[str, Any]]:
    """`{code: {fy1_year, fy2_year, eps_fy1, eps_fy2, n_org_fy*, fresh_n_fy*, oldest_rd_fy*, stale_mix_fy*,
    turned_loss_fy*, neg_n_fy*, fresh_neg_n_fy*, latest_disclosure}}`.

    🔴 `eps_fy1` / `eps_fy2` **可为负**(选用集中位 ≤ 0 ⇒ `turned_loss_fyN` = True):读方先看 `turned_loss`,
       **转亏不算 PE / PEG / 隐含增速 / 同环倍数**,卡面印「转亏」而不是一个数(口径第 4 条 · 2026-10-31)。

    ⚠️ `codes` 传 **6 位裸码** —— 列名虽然叫 `ts_code`,存的却是裸码
       (2026-09-08 实测:`WHERE ts_code='XXXXXX'` → **0 行**;
        `LIKE '%XXXXXX%'` → `'XXXXXX'`)。传全码会**静默返空**:
       SQL 不报错,只是一行都不匹配 ⇒ 上游拿到一个「这只票没有一致预期」的假结论。

    🔑 这一句是**实测**写下的,不是从列名推的 —— 我第一版就是照 `ts_code` 这个名字
       推出「应该传全码」并把它写成了警告,当场被真调打脸。
       **列名不是口径**(同一轮里 mootdx 的 `volume` 叫得像股数、真值是手,同型)。

    `min_fresh` 只给测试与回测对照用;生产一律默认 `FRESH_MIN_ORGS`。
    """
    if not codes:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(SQL_FORWARD_EPS, {"codes": list(codes), "d": d, "min_fresh": int(min_fresh)})
        return {str(r["code"]): dict(r) for r in cur.fetchall()}


__all__ = ["FRESH_MIN_ORGS", "SQL_FORWARD_EPS", "forward_eps"]
