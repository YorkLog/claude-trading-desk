"""决策档案的「观察」单位 —— 视图 `decision_observations`(DEC-232 · 2026-09-18 · 治 ISSUE-0823W).

## 病根(人话)

`decisions` 表里只有「行」,没有「笔」。同一只票同一天:庭改一版多一行(300308 08-18 一晚三版)、
几个任务各记一条(XXXXXX 08-03 一天四条:哨兵 / 对话 / 庭)。它们的 T+1 / T+20 结果**完全一样**
(2026-09-18 现查 180 天:43 组同票同日多行,43 组 t1 / t20 alpha 全相等)⇒ 任何按行做的统计
都把同一笔数了 2~4 次;近 90 天 1,033 行里 **161 行**是重复(DEC-193 §7.1 测过 core 轨 50% 行重复)。

此前**每个读方自己决定去不去重**,结果是没有一个去重:胜率分层 / 反思库均 alpha / 证据包 seg7 /
人机分歧 / 技能复算脚本全按行;`intel_jobs` 推荐质量锚自己手写了一段「同码同日多庭只收当期裁决庭」
的 NOT EXISTS —— 那正是「各写各的去重」的病。

## 治法(用户2026-09-18 拍板(略))

**在数据库里定义一次「一个观察」**,所有算胜率 / alpha / 校准 / 反思的读方**一律读视图**,不再碰原表;
写口一个字不动、行全留可追溯;守卫测试禁止统计类模块再对原表聚合 alpha。去重只在一处发生,
任何读方都不可能再按行数。

## 观察键(五元)· 每键只出一行

| 键 | 取法 | 为什么 |
|---|---|---|
| `account_key` | `COALESCE(account_id, 'main')` | 主仓 vs 打板 sleeve 是两本账(DEC-150);NULL 归 main(13 行历史) |
| `stock_key` | `COALESCE(stock_code, '')` | 期货 / 生猪域行 stock_code 可空,JOIN 不许因 NULL 掉行 |
| `cn_date` | `(decision_date AT TIME ZONE 'Asia/Shanghai')::date` | 与 `tn_returns_backfill._decision_date_to_cn` / strata 的 regime 锚**同一口径**;同沪日的多行 alpha 全等(实证见上) |
| `side` | 卖侧 6 项 ∪ T+1 降级减仓 ⇒ `short`;`observe / reject / switch / phantom_purge` ⇒ `none`;其余 ⇒ `long` | 与 `action_semantics.win_direction_for_row` **同一份**判据(SQL 由那两个常量与 `t1_deferred_reduce_sql` 渲染);同票同日「减仓」与「持有」是两个判断 |
| `actor` | `source = 'scheduled_task'` ⇒ `system`,其余 ⇒ `human` | DEC-132 §19 纯度轴:系统 20:41 hold 与用户22:17 hold 不能折成一笔,否则末版是人工时系统那一笔会从 edge 度量里消失 |

**代表行 = 末版**(`created_at` 最大,同秒按 `decision_id`)—— 庭的终态就是它当晚的最后一句话。
随行交出:`rows_n`(改了几版 / 几个任务记过 · **改版本身是信息,DEC-181 讨论过不许丢**)·
`first_created_at` / `last_created_at` · `task_ids` · `action_types` · `decision_classes` · `version_ids`(按时间)。

**不进视图的行**(它们不是「有结果的判断」):`voided_at` 非空 · `decision_class='execution'`(成交事实回报)·
`decision_class='forecast'`(猜测行 ·用户2026-09-07 ⑤ · 周会另按 T+1 / T+5 对照)· **`source='mechanical'`(庭前机械预裁行 · DEC-243 D1.3 · 2026-09-25 · migration 0267 重建视图)**。
⚠️ 视图**不替读方做** source / account / domain 过滤 —— 那些是各读方自己的口径(strata 只读
`actor='system'` 即 `source='scheduled_task'` ∧ `account_id='main'`,列都还在,照旧写)。

## 谁必须读视图(守卫 `tests/unit/test_dec232_decision_observations.py` 钉)

任何对 `decisions` 做 **alpha / 胜率聚合**的 SQL:`winrate_strata`(分层 + 承诺命中率)· `reflections`
(未反思失败队列)· `evidence_pack`(Q14 历史决策 / 重复下注 / 联合胜率)· `human_machine_divergence` ·
`intel_jobs`(踏空自动反思 / 推荐质量锚)· `scripts/skill_recompute/b6h_pg*`。
**按行读是对的场景**(不切):按 `decision_id` 取单条 · 血缘 / 预案 / 触发器的存在性核 · R4 翻转检测
(它问的正是「同一票不同任务 / 轮次说了什么」)· `query_decisions` 列表(「系统说过什么」)。

## 维护约定(铁律 33 同款)

视图用 `d.*` 展开 ⇒ **给 `decisions` ADD COLUMN 的 migration 必须 DROP + CREATE 本视图**
(`tests/integration/test_decisions_view_table_parity.py` 已把它列进 parity 面,漏了会红);
DDL 单一真相 = 本模块 `VIEW_SQL`,migration 里是它的字面快照,`test_dec232_*` 钉两者相等 ——
改 `action_semantics` 的方向清单 = 必须出一条新 migration 重建视图,守卫会逼你。
"""

from __future__ import annotations

from src.core.logging import get_logger
from src.db.action_semantics import NO_DIRECTION_SQL_IN, SELL_SIDE_SQL_IN
from src.db.pending_rulings import t1_deferred_reduce_sql

logger = get_logger("db")

VIEW_NAME = "decision_observations"

#: 🔴 DEC-243 D1.3(2026-09-25)· 机械预裁行的 `decisions.source`(`court_prerank` 0-LLM 直写 · 不经 MCP 五道闸)。
#: 它们**不是判断**(每票一行式 verdict = 「上桌了 · 机械读数是这些 · 排第几」),所以**不进观察视图**
#: ⇒ 所有胜率 / alpha / 反思 / 分歧读方结构上看不见它们;要量「预裁 rank 与 t5 的关系」走
#: `winrate_strata` 的 `population='mechanical_prerank'`(它对原表按 source 单独取行 · 不聚合进任何人群)。
MECHANICAL_SOURCE = "mechanical"
#: DEC-244 D6(0269)· 隔夜复述的 hold 行(写口标 `update_log[audit=dec244_unchanged].unchanged=true`)不进观察视图
#:   —— 不是新样本(与 DEC-232「同日多版留 rows_n」不冲突:那是同一笔的版本,这是隔夜的重申)· 原行仍在 decisions
UNCHANGED_AUDIT = "dec244_unchanged"

#: 观察键(五元)· 与 `VIEW_SQL` 里的 PARTITION / GROUP 列同源
OBSERVATION_KEY: tuple[str, ...] = ("account_key", "stock_key", "cn_date", "side", "actor")

#: 视图在 `decisions` 全部列之外附加的列
EXTRA_COLUMNS: tuple[str, ...] = (
    "account_key",
    "stock_key",
    "cn_date",
    "side",
    "actor",
    "rows_n",
    "first_created_at",
    "last_created_at",
    "task_ids",
    "action_types",
    "decision_classes",
    "version_ids",
)

#: 方向判据(SQL)· 与 `action_semantics.win_direction_for_row` 同一份:卖侧 6 项 ∪ T+1 降级减仓 = short
SIDE_CASE_SQL = (
    "CASE\n"
    f"               WHEN d.action_type::text IN {SELL_SIDE_SQL_IN} THEN 'short'\n"
    f"               WHEN {t1_deferred_reduce_sql('d')} THEN 'short'\n"
    f"               WHEN d.action_type::text IN {NO_DIRECTION_SQL_IN} THEN 'none'\n"
    "               ELSE 'long'\n"
    "           END"
)

VIEW_SQL = f"""CREATE VIEW {VIEW_NAME} AS
WITH base AS (
    SELECT d.*,
           COALESCE(d.account_id, 'main')                                        AS account_key,
           COALESCE(d.stock_code, '')                                            AS stock_key,
           (d.decision_date AT TIME ZONE 'Asia/Shanghai')::date                  AS cn_date,
           CASE WHEN d.source = 'scheduled_task' THEN 'system' ELSE 'human' END  AS actor,
           {SIDE_CASE_SQL} AS side
    FROM decisions d
    WHERE d.voided_at IS NULL
      AND COALESCE(d.decision_class, '') NOT IN ('execution', 'forecast')
      AND COALESCE(d.source, '') <> '{MECHANICAL_SOURCE}'
      AND NOT EXISTS (
            SELECT 1 FROM jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
             WHERE e->>'audit' = '{UNCHANGED_AUDIT}' AND (e->>'unchanged')::boolean
          )
), grp AS (
    SELECT account_key, stock_key, cn_date, side, actor,
           count(*)                                                                 AS rows_n,
           min(created_at)                                                          AS first_created_at,
           max(created_at)                                                          AS last_created_at,
           array_agg(DISTINCT task_id) FILTER (WHERE task_id IS NOT NULL)           AS task_ids,
           array_agg(DISTINCT action_type::text)                                    AS action_types,
           array_agg(DISTINCT decision_class) FILTER (WHERE decision_class IS NOT NULL) AS decision_classes,
           array_agg(decision_id ORDER BY created_at, decision_id)                  AS version_ids
    FROM base
    GROUP BY 1, 2, 3, 4, 5
), pick AS (
    SELECT DISTINCT ON (account_key, stock_key, cn_date, side, actor) *
    FROM base
    ORDER BY account_key, stock_key, cn_date, side, actor, created_at DESC, decision_id DESC
)
SELECT p.*, g.rows_n, g.first_created_at, g.last_created_at,
       g.task_ids, g.action_types, g.decision_classes, g.version_ids
FROM pick p
JOIN grp g USING (account_key, stock_key, cn_date, side, actor)
"""

DROP_SQL = f"DROP VIEW IF EXISTS {VIEW_NAME}"


def side_of(action_type: object, target_position_pct: object, position_before: object) -> str:
    """Python 侧同判据(给 parity 测试与读方用)· 与 `SIDE_CASE_SQL` 逐字对应."""
    from src.db.action_semantics import win_direction_for_row

    w = win_direction_for_row(
        {
            "action_type": action_type,
            "target_position_pct": target_position_pct,
            "position_before": position_before,
        }
    )
    if w is None:
        return "none"
    return "short" if w < 0 else "long"


__all__ = [
    "DROP_SQL",
    "EXTRA_COLUMNS",
    "OBSERVATION_KEY",
    "SIDE_CASE_SQL",
    "UNCHANGED_AUDIT",
    "VIEW_NAME",
    "VIEW_SQL",
    "side_of",
]


#: 当晚机械预裁候选面(按最好名次排)· 读写方共用的「庭今晚会看的票」—— 2026-10-09 起五主体补算 / 22:00 博弈表 /
#: 研判场收工后证据包重建三处同用(原来三处的宇宙都不含它 ⇒ 10-08 预裁 175 只里 70 只无五主体、16 只无博弈行、15 只无证据包)
#: 预裁审计段的键 = `src.fetch.court_prerank.AUDIT`(那边 import 本模块 ⇒ 这里写字面量 · 测试钉两边相等)
PRERANK_AUDIT_KEY = "dec243_prerank"
PRERANK_FACE_SQL = (
    "SELECT d.stock_code AS code, min((e->>'rank')::int) AS rank "
    "FROM decisions d, jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e "
    "WHERE d.task_id = 'court_prerank' AND e->>'audit' = '" + PRERANK_AUDIT_KEY + "' "
    "AND e->>'data_date' = %(data_date)s AND e->>'rank' IS NOT NULL AND d.stock_code IS NOT NULL "
    "GROUP BY d.stock_code ORDER BY min((e->>'rank')::int), d.stock_code"
)


def prerank_face_codes(conn: object, data_date: object) -> list[str]:
    """数据日 `data_date` 那一班(最新一班)机械预裁的候选面代码,按最好名次排 · 读失败返 []."""
    iso = data_date.isoformat() if hasattr(data_date, "isoformat") else str(data_date)
    try:
        cur = conn.execute(PRERANK_FACE_SQL, {"data_date": iso})  # type: ignore[attr-defined]
        rows = cur.fetchall()
    except Exception as e:  # noqa: BLE001 · 这一源缺了只是少几只票,不阻断调用方 —— 但不许无痕(2026-11-12 吞异常审查 D1)
        logger.warning(
            f"prerank_face_codes · 预裁候选面读取失败 ⇒ 返空,调用方宇宙会少这批票(证据包 / 筹码画像补算)· "
            f"data_date={iso} · {type(e).__name__}: {e!s:.120}"
        )
        return []
    out: list[str] = []
    for r in rows:
        c = r["code"] if isinstance(r, dict) else r[0]
        if c:
            out.append(str(c))
    return out
