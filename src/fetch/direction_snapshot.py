"""主线名单逐日快照 job(0 LLM 纯 SQL · migration 0198)

## 它补的是 V6 输入端唯一断掉的那条反馈腿

用户 2026-08-30 拍板(略)(`f0_nomination.py` 文件头)
⇒ `active_directions.key_stocks` **就是** V6 的当日候选面 —— 整条链的输入端。
而这个输入端此前没有任何东西记录它自己选得对不对:

| 问题 | 现有的答法 | 缺口 |
|---|---|---|
| 庭从名单里**挑**得好不好 | `decisions.direction_key` × `t20_alpha`(`#246` 走的就是这条) | 有 |
| 研判场**选的名单**好不好 | —— | 🔴 **无**:名单没有历史 |

两者的修法完全不同(改选股 vs 改研究),而在没有名单历史时**结构上分不开**。

## 为什么要一个 0-LLM job,而不是靠已有的那条写口

`direction_stage_daily` 的写口挂在 `record_active_direction()` 的
`if lifecycle_stage is not None` 分支上 —— **由 LLM 写、随夜链走**。
现查该表 **0 行**,而 `active_directions` 12 条 active 全部 `updated_at = 2026-08-27`
(夜链停用日)⇒ **正因为链停了,名单才最该被记下来**:
「名单在无人维护的第 N 天表现如何」本身就是一个要回答的问题,而它恰恰是 LLM 写口记不到的那段。
⇒ 铁律 43.2:高频 + 低注意力 + 零机器面 ⇒ 漏是必然的。快照必须由机器每天做。

## 边界(刻意窄)

- **只快照,不判断**:不打分、不排名、不推卡、不进任何闸、不产生任何建议。
- **与 LLM 写口并存不冲突**:同一 `(trade_date, direction_key)` 唯一键 ——
  LLM 当晚写过 `lifecycle_stage` 的行,本 job 只**补** `key_stocks/weight/status` 三列,
  **不覆盖** LLM 写的 `lifecycle_stage` / `dominant_force` / `note`(COALESCE 保留既有值)。
- **退役链也快照**:`status='retired'` 当天同样落一行 ——
  「何时被判死」与「死前名单是什么」是同一个问题的两半。

⚠️ **本 job 今天没有读方,这是明知故建**,理由只有一条:**单向门**。
`active_directions` 是当前态表(UPDATE 覆盖),名单一改历史**永久不可回补** ——
不像 RR / 红旗 / alpha 那些可以事后重算。换成任何可回补的量,建它就是造孤儿。
读方 = `stage_streaks`(D8 连续段位判据 · 退役复核)与周会读数(预注册制度已随 DEC-226 取消)。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from src.core.logging import get_logger
from src.core.stage_words import LABEL_STALE_TD
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

# DEC-313(0318):方向级 `cycle_phase` 停写(方向一级不判段位);抄关系与判断日期;
# `stage_fresh` = 当日 lifecycle_stage 是否 `LABEL_STALE_TD` 个交易日内重判过(D8 只数新鲜日)
_SNAPSHOT_SQL = """
INSERT INTO direction_stage_daily
    (trade_date, direction_key, lifecycle_stage, dominant_force, key_stocks, weight, status, note,
     tier, line_relations, relations_as_of, stage_fresh)
SELECT %(d)s, ad.direction_key, ad.lifecycle_stage, ad.dominant_force,
       ad.key_stocks, ad.weight, ad.status, 'snapshot(0-LLM)',
       ad.tier, ad.line_relations, ad.relations_as_of,
       CASE WHEN ad.lifecycle_stage IS NULL THEN NULL
            WHEN ad.lifecycle_as_of IS NULL THEN FALSE
            ELSE (SELECT count(*) FROM trade_calendar tc
                   WHERE tc.is_trading_day AND tc.trade_date > ad.lifecycle_as_of
                     AND tc.trade_date <= %(d)s) < %(stale_td)s
       END
  FROM active_directions ad
 WHERE ad.status IN ('active', 'retired')
   -- 🔴 2026-08-31 治本 · retired 的判据从「退役当天」换成「**还没记过退役行**」。
   --
   -- 原判据 `ad.retired_at::date = %(d)s` 在生产上**几乎永远不成立**:
   -- `retired_at = NOW()` 只由 `record_active_direction`(LLM)写,而那是夜链
   -- (研判场 / 裁决庭 · 夜链 00:01 起 · 周锚轻会)—— 本 job 跑 16:10。
   -- ⇒ 22:40 退役的链带 `retired_at::date = D`,而 D 那轮 16:10 早跑完(当时还 active),
   --   D+1 那轮比的是 `= D+1` ⇒ 跳过;周日退役更是 `day_of_week='mon-fri'` 直接没机会。
   --   结果:`status='retired'` 的行**一条也写不出来**,而 0198 建这一列的全部理由就是
   --   「这条链什么时候被判死」——那个问题因此仍然答不了,且**失败是静默的**
   --   (表里全是健康的 active 行)。
   -- ⚠️ 顺带治掉时区暗坑:`retired_at` 是 timestamptz,裸 `::date` 按 **DB 会话时区**折算,
   --   而 `%(d)s` 是 `today_cn()`(北京日)—— 本仓的规范写法是
   --   `(ts AT TIME ZONE 'Asia/Shanghai')::date`。新判据不比日期,这个坑一并消失。
   -- ⇒ 新判据:退役链只要**还没有一行 status='retired' 的快照**就补一行,之后自然停。
   --   幂等、免时区、且夜间/周末退役都能在下一个交易日被接住。
   AND (ad.status = 'active' OR NOT EXISTS (
           SELECT 1 FROM direction_stage_daily dsd
            WHERE dsd.direction_key = ad.direction_key AND dsd.status = 'retired'
       ))
ON CONFLICT (trade_date, direction_key) DO UPDATE SET
    -- 🔴 六列**全部既有值优先**(2026-08-31 订正)。
    -- 首版这三列写的是 `COALESCE(EXCLUDED.x, 既有)` = **新值覆盖旧值**,而本表是
    -- 「单向门」存档:当天 16:10 抓到的名单一旦被覆盖就**永久不可回补**。
    -- 真实覆盖路径不需要多离奇:16:10 正常落库 → 当晚研判场重写 `active_directions.key_stocks`
    -- → 任何一次同日重跑(运维手跑 / APScheduler misfire 补跑 / 进程重启回放)
    --   都会把**次日的名单**盖在 `trade_date=D` 上,而所有 t+N 检验都从快照日起算
    --   ⇒ 整条检验链系统性错位一天,且没有任何报错。
    -- ⇒ 改为**首次非空写入优先**:16:10 成功 ⇒ 后续重跑不动它;16:10 整个没跑成
    --   ⇒ 行不存在,重跑照常补;LLM 夜里先建了行(key_stocks 为 NULL)⇒ 空位照补。
    key_stocks = COALESCE(direction_stage_daily.key_stocks, EXCLUDED.key_stocks),
    weight     = COALESCE(direction_stage_daily.weight,     EXCLUDED.weight),
    status     = COALESCE(direction_stage_daily.status,     EXCLUDED.status),
    lifecycle_stage = COALESCE(direction_stage_daily.lifecycle_stage, EXCLUDED.lifecycle_stage),
    dominant_force  = COALESCE(direction_stage_daily.dominant_force,  EXCLUDED.dominant_force),
    note            = COALESCE(direction_stage_daily.note,            EXCLUDED.note),
    -- DEC-218 D8(0223):同样既有值优先(单向门 · 快照日的层级不可回补)· DEC-313(0318)关系 / 新鲜度同
    tier            = COALESCE(direction_stage_daily.tier,            EXCLUDED.tier),
    line_relations  = COALESCE(direction_stage_daily.line_relations,  EXCLUDED.line_relations),
    relations_as_of = COALESCE(direction_stage_daily.relations_as_of, EXCLUDED.relations_as_of),
    stage_fresh     = COALESCE(direction_stage_daily.stage_fresh,     EXCLUDED.stage_fresh)
RETURNING direction_key, status, key_stocks
"""

# ── DEC-218 D8 · 退役硬判据 → `retire_review_due`(0-LLM 机械落 · 研判场当晚必出去留判断)──
#
# 判据原文:「`lifecycle_stage='ebb_tail'` 连续 10 个交易日,或 `time_stop_date` 到期,当晚必出去留判断,
# 不许『维持』带过」。机器只负责把到期日**落到方向行上**(方向页拉红 · `query_active_directions` 可读),
# **不 retire**(那是研究判断);研判场答完去留后 `clear_fields=['retire_review_due']` 清掉,
# 或 retire 整条方向。已落过(非 NULL)的不重复覆盖 —— 到期日是「第一次到期」的日期,不是每天刷新。
#: 连续 ebb_tail 的**交易日**数阈(DEC-218 D8 原文「连续 10 个交易日」)。
#: 🔴 `#668`(2026-09-17)· 快照 job 自 AUDIT-2026-08-31 批3 起 7 天都写行,而此前两处算法数的是
#: **快照日**(周末两行也计数)⇒ 每跨一个周末提前 2 日到期:semiconductor_localization_chain
#: 09-16 读 11/10 已命中,交易日口径只有 8/10(真触线 09-18)。与此同时 spec 写「交易日」、
#: `record_active_direction` description 写「快照日」—— 同一条链同一晚两个相反答案,任何一席都可以
#: 合法地引另一种口径把硬判据架空。⇒ 口径收成一处(`stage_streaks`):周末行**参与判断断没断**
#: (周日深研改判再改回也算改过判),**不计数**;`mark_retire_review_due` 直接读它,不再自带第二份 SQL。
EBB_TAIL_STREAK_DAYS = 10

# 判据命中的方向由 `stage_streaks` 给(单一口径),本 SQL 只负责「取更早的那个日期」落库。
_SQL_RETIRE_DUE = """
UPDATE active_directions ad
SET retire_review_due = %(d)s
-- 🔴 2026-09-08(`pending_work #436` 治本)· 原条件是 `retire_review_due IS NULL`,
--    而这一列**有两个写方语义完全不同**:0-LLM 这里写的是「硬判据今天命中了」,
--    研判场经 `record_active_direction` 写的是「我打算那天复核」。
--    ⇒ 旧条件下,**研判场先写一个较晚的日期就永久旁路了硬判据**(非 NULL 再也不会被重算),
--    而这在任何读数上都看不出来:方向行上有一个日期,看起来一切正常。
--    实证 2026-09-07:四条 ebb_tail 链的 `retire_review_due=2026-09-13` 全是 LLM 写的
--    (机械那条从没 fire 过 —— 快照表 08-30 才开张,9 个快照日 < 阈值 10)。
--    新条件 = **取更早的那个**:硬判据命中日早于已记日期时把它提前,
--    ⇒ 「第一次到期」的语义不变(只会更早不会更晚),幂等仍成立(落成 d 之后 `> d` 恒假)。
WHERE ad.status = 'active'
  AND (ad.retire_review_due IS NULL OR ad.retire_review_due > %(d)s)
  AND (
        (ad.time_stop_date IS NOT NULL AND ad.time_stop_date <= %(d)s)
        OR ad.direction_key = ANY(%(streak_keys)s::text[])
      )
RETURNING ad.direction_key,
          CASE WHEN ad.direction_key = ANY(%(streak_keys)s::text[])
               THEN 'ebb_tail_streak' ELSE 'time_stop' END AS why
"""


def mark_retire_review_due(conn: Any, d: date) -> list[dict[str, Any]]:
    """按 D8 硬判据把到期日落到方向行(幂等 · **只会把日期提前,永不推后**)· 返 `[{direction_key, why}]`.

    ebb_tail 那一半**只认 `stage_streaks` 的读数**(`#668` · 交易日口径);`streak_unknown`(最新快照缺行 /
    交易日历没覆盖到 d)的链不落 —— 读不到连续数不等于命中。
    """
    streak_keys = [
        str(s["direction_key"])
        for s in stage_streaks(conn, d)
        if s["meets_threshold"] and not s["streak_unknown"]
    ]
    with conn.execute(_SQL_RETIRE_DUE, {"d": d, "streak_keys": streak_keys}) as cur:
        return [dict(r) for r in cur.fetchall()]


# ── D8 判据的**读侧**(2026-09-08 · `pending_work #436`)────────────────────────
#
# 🔴 **缺的不是判据,是读数。** 上面 `mark_retire_review_due` 每天都在算,但它只落一个
# **二值结果**(到期日有 / 没有)⇒ 读的人答不出「这条链现在连了几天、还差几天」,
# 也分不出方向行上那个日期是**机器判据命中**还是**研判场自己写的复核日**(两个写方,同一列)。
# 而 09-13 那一晚庭要答的恰恰是后者。
#
# ⚠️ **`streak_capped_by_data` 是本函数最要紧的一格**:快照表 2026-08-30 才开张,
# 在它攒满 `EBB_TAIL_STREAK_DAYS` 天之前,**任何链的 streak 都不可能达阈** ——
# 而 `streak=9` 与「连了 9 天、第 10 天断了」在数字上一模一样。
# 不报这一格,读的人会把「表还没那么长」读成「判据没满足」(铁律 42.2「写出无法区分的情况」)。
#
# 🔴 `#668` 计数单位 = **交易日**(`trade_calendar`):满格仍按每一个快照日铺(周末行照样参与
# 「断没断」—— 周日深研改判再改回也是改过判;缺行照样算断),只是 `streak_days` / `snapshot_days` /
# `total_days` 三个数只数交易日那几格。日历没覆盖到 d(`calendar_covered=false`)⇒ 当 unknown,不当 0。
_SQL_STAGE_STREAK = """
WITH days AS (
    SELECT t.trade_date,
           ROW_NUMBER() OVER (ORDER BY t.trade_date DESC) AS rn,
           EXISTS (SELECT 1 FROM trade_calendar tc
                    WHERE tc.trade_date = t.trade_date AND tc.is_trading_day) AS is_td
    FROM (SELECT DISTINCT trade_date FROM direction_stage_daily WHERE trade_date <= %(d)s) t
),
cal AS (
    SELECT max(trade_date) AS last_td FROM trade_calendar WHERE is_trading_day
),
keys AS (
    SELECT DISTINCT direction_key FROM direction_stage_daily WHERE trade_date <= %(d)s
),
grid AS (  -- 🔴 每条链 × 每一个快照日的**满格**:缺行必须显式变成一个 NULL 格
    SELECT k.direction_key, d.rn, d.is_td, s.lifecycle_stage, s.stage_fresh,
           (s.direction_key IS NULL) AS missing   -- 「那天没行」与「那天有行但 stage 为 NULL」分开
    FROM keys k
    CROSS JOIN days d
    LEFT JOIN direction_stage_daily s
           ON s.direction_key = k.direction_key AND s.trade_date = d.trade_date
),
brk AS (  -- 从最近一天往回数,第一个「不是目标态」的格 —— **缺行也算断**
    --  DEC-313:`stage_fresh = FALSE`(那天的标签已过期 · 没重判)的格**不断也不计**(过期标签不参与任何规则)
    SELECT direction_key, MIN(rn) AS first_break
    FROM grid
    WHERE lifecycle_stage IS DISTINCT FROM %(stage)s AND stage_fresh IS NOT FALSE
    GROUP BY direction_key
),
brk_prior AS (  -- 同上,但从**上一个**快照日(rn=2)起数 —— 最新日缺行时的「截至前一日」读数(`#630`)
    SELECT direction_key, MIN(rn) AS first_break
    FROM grid
    WHERE rn >= 2 AND lifecycle_stage IS DISTINCT FROM %(stage)s AND stage_fresh IS NOT FALSE
    GROUP BY direction_key
)
SELECT g.direction_key,
       MAX(CASE WHEN g.rn = 1 THEN g.lifecycle_stage END)  AS latest_stage,
       -- 断点之前(rn 小于第一个断格)的格里,只数交易日
       count(*) FILTER (WHERE g.is_td AND g.stage_fresh IS NOT FALSE
                          AND g.rn < COALESCE(b.first_break, 2147483647))
                                                            AS streak_days,
       count(*) FILTER (WHERE g.is_td AND g.stage_fresh IS NOT FALSE AND g.rn >= 2
                          AND g.rn < COALESCE(p.first_break, 2147483647))
                                                            AS streak_days_prior_day,
       count(*) FILTER (WHERE g.is_td AND g.stage_fresh IS FALSE
                          AND g.rn < COALESCE(b.first_break, 2147483647))
                                                            AS stale_days_skipped,
       count(*) FILTER (WHERE g.is_td AND g.lifecycle_stage IS NOT NULL) AS snapshot_days,
       count(*) FILTER (WHERE g.is_td)                      AS total_days,
       bool_or(g.rn = 1 AND g.missing)                      AS latest_row_missing,
       MAX(ad.status)                                       AS current_status,
       COALESCE(MAX(cal.last_td) >= %(d)s, FALSE)           AS calendar_covered
FROM grid g
CROSS JOIN cal
LEFT JOIN brk b ON b.direction_key = g.direction_key
LEFT JOIN brk_prior p ON p.direction_key = g.direction_key
LEFT JOIN active_directions ad ON ad.direction_key = g.direction_key
GROUP BY g.direction_key
ORDER BY streak_days DESC, g.direction_key
"""


def latest_snapshot_date(conn: Any, d: date) -> date | None:
    """≤ d 最近一个有快照行的日(`#630` 读方要能看见「as_of 那天到底有没有快照」)· 空表返 None."""
    with conn.execute(
        "SELECT max(trade_date) AS d FROM direction_stage_daily WHERE trade_date <= %(d)s", {"d": d}
    ) as cur:
        row = cur.fetchone()
    v = (row[0] if isinstance(row, tuple) else row["d"]) if row else None
    return v if isinstance(v, date) else None


# rule:label.as_of_expiry
def stage_streaks(
    conn: Any,
    d: date,
    *,
    stage: str = "ebb_tail",
    threshold: int = EBB_TAIL_STREAK_DAYS,
) -> list[dict[str, Any]]:
    """每条方向在 `stage` 上的**当前连续交易日数**(D8 判据的可读形态 · 口径唯一处 · `#668`)。

    返回逐条 dict:`direction_key` / `latest_stage` / `streak_days` / `snapshot_days` /
    `threshold` / `meets_threshold` / `streak_capped_by_data` / `days_to_threshold` /
    `latest_row_missing` / `streak_unknown` / `streak_days_prior_day` / `calendar_covered` / `unit`。

    🔴 **计数单位 = 交易日**:周末快照行参与「断没断」(改过判就算断),不计数。

    🔴 **`meets_threshold` 与 `streak_capped_by_data` 必须并读**:后者为真时前者为假
    **不构成「判据不满足」的证据** —— 它只说明快照表还不够长。

    🔴 **`streak_unknown`(`#630` · 2026-09-16)**:最新快照日缺这条链的行**而它现为 active** ——
    那不是「离场」(离场的链是 parked / retired,缺行算断仍成立),是那一天的快照没写全
    (16:10 未跑 / 只有一条链被 LLM 提前建了行)。此时 `streak_days=None`(不是 0),
    `streak_days_prior_day` 给「截至上一个有行的日」的读数;`meets_threshold=False` 不构成证据。
    交易日历没覆盖到 `d`(`calendar_covered=False`)同样判 unknown —— 否则每一格都不算交易日,读出来全是 0。
    """
    with conn.execute(_SQL_STAGE_STREAK, {"d": d, "stage": stage}) as cur:
        raw = [dict(r) for r in cur.fetchall()]
    out: list[dict[str, Any]] = []
    for r in raw:
        streak = int(r["streak_days"] or 0)
        snaps = int(r["snapshot_days"] or 0)
        total = int(r["total_days"] or 0)
        covered = bool(r.get("calendar_covered"))
        meets = covered and streak >= threshold
        latest_missing = bool(r.get("latest_row_missing"))
        unknown = (latest_missing and str(r.get("current_status") or "") == "active") or not covered
        out.append(
            {
                "direction_key": r["direction_key"],
                "latest_stage": r["latest_stage"],
                "streak_days": None if unknown else streak,
                "streak_unknown": unknown,
                "latest_row_missing": latest_missing,
                "calendar_covered": covered,
                "unit": "trade_days",
                "streak_days_prior_day": int(r.get("streak_days_prior_day") or 0),
                # 这条链自己有几个**交易日**带 stage 的快照(缺行与 `lifecycle_stage IS NULL` 都不算 ——
                # 「那天没记」与「那天记了别的态」语义不同,合并会造出假 streak)
                "snapshot_days": snaps,
                # 快照表**一共**覆盖几个交易日(判「表够不够长」的分母 · 与 streak 同单位)
                "total_days": total,
                "threshold": threshold,
                "meets_threshold": meets,
                # 🔴 整段可用历史都是该 stage 而表还不够长 ⇒ streak 是被**表长**截断的,
                #    不是被一次真实的态度变化截断的。两者在 `streak_days` 上长得一模一样。
                "streak_capped_by_data": bool(not meets and streak >= total > 0),
                "days_to_threshold": None if unknown else max(0, threshold - streak),
                # DEC-313 · 连续段里标签已过期(没重判)而被跳过的交易日数 —— 不计入 streak,也不算断
                "stale_days_skipped": int(r.get("stale_days_skipped") or 0),
            }
        )
    return out


def run_direction_snapshot(today: date | None = None) -> dict[str, Any]:
    """把当日 `active_directions` 的名单/权重/状态落一行逐日快照 · 返如实回执."""
    d = today or today_cn()
    # 🔴 一条语句出两个答案(2026-08-31)· `RETURNING` 带回落库后的名单/状态。
    #    首版是两个 `db_session()` 分别查 —— 那是**两个事务**:中间任何一次
    #    `record_active_direction` 落地,都会让「名单为空」这一行描述一份并没有被快照的名单,
    #    而两条查询都成功、看不出任何异常。
    with db_session() as conn:
        with conn.execute(_SNAPSHOT_SQL, {"d": d, "stale_td": LABEL_STALE_TD}) as cur:
            snapped = [dict(r) for r in cur.fetchall()]
        # DEC-218 D8 · 快照落完再判到期(同一事务 · 判据读的正是刚落的这一行)
        due = mark_retire_review_due(conn, d)
    keys = sorted(str(r["direction_key"]) for r in snapped)
    # 🔴 名单为空的链要点名 —— `key_stocks` 为空的方向在日后的检验里是**不可用样本**,
    #    而它长得跟「那天研判场就是没选票」一模一样。NULL 与空数组都算空。
    empty = sorted(
        str(r["direction_key"])
        for r in snapped
        if str(r.get("status")) == "active" and not (r.get("key_stocks") or [])
    )
    result = {
        "date": d.isoformat(),
        "snapshotted_n": len(keys),
        "directions": keys,
        "empty_key_stocks": empty,
        # DEC-218 D8 · 本次新到期的方向(研判场当晚必出去留判断 · 方向页拉红)
        "retire_review_due": due,
    }
    logger.info(
        f"direction_snapshot · {d} 快照 {len(keys)} 条主线"
        + (f" · ⚠️ 名单为空 {len(empty)} 条:{'、'.join(empty)}" if empty else "")
        + (
            f" · 🔴 去留判断到期 {len(due)} 条:"
            + "、".join(f"{x['direction_key']}({x['why']})" for x in due)
            if due
            else ""
        )
    )
    return result


@scheduled_job(
    trigger="cron",
    operation="direction_snapshot",
    # 🔴 **AUDIT-2026-08-31 批3 · 从 `mon-fri + trading_day_only` 放开到 7 天**
    #
    # 病:v6 起研判场**周日照常跑**(周六不跑),而快照只在交易日 mon-fri 取
    # ⇒ 周五晚与周日晚两次改名单**塌进同一个周一差集**,
    # 「进 N / 出 M」在周一变成一个**跨了两晚**的数,而它看起来像一晚的。
    # A-10 要的正是「每晚轮换看得见」,口径含糊等于读数白做。
    # ⇒ 周六也取一次(它记的是周五晚研判场的结论)· 周日取一次(记周六无研判 = 与周六同)。
    # 成本 = 每周多两组行(约 24 行),换来**每一晚的轮换都可归因**。
    # ⚠️ 幂等键 `(trade_date, direction_key)` 不变 ⇒ 补跑/重跑不会重复。
    trading_day_only=False,
    hour=16,
    minute=10,
)
def job_direction_snapshot() -> dict[str, Any]:
    """每日 16:10 快照当日主线名单(7 天 · v6 研判场周日照常跑).

    时点选 16:10 的理由:收盘后、20:08 证据包与夜链(00:01 主干)**之前**。
    ⇒ 快照到的是**当日交易时该名单长什么样**,而不是当晚研判场改完之后的样子 ——
    后者会让「名单」与「那天的行情」错位一天,而所有 t+N 检验都从快照日起算。
    """
    return run_direction_snapshot(today_cn())


__all__ = [
    "EBB_TAIL_STREAK_DAYS",
    "job_direction_snapshot",
    "mark_retire_review_due",
    "run_direction_snapshot",
]
