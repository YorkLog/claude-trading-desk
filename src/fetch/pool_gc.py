"""候选池 GC:**只清真死票**(周日 19:00 · 0 LLM)

⚠️ DEC-171 钦定(2026-08-01)· 后经 **2026-08-16 ISSUE-0815I** 与 **2026-08-18 #206** 两次
  用户拍板大改;重大变更需用户当场拍板。

🔴 **本段 2026-08-30 重写 —— 旧版 docstring 已经造成过一次真实事故,值得把经过写在这里。**

旧版这段写的是「TTL 30 天无晋级出池 + 池上限 120 超限驱逐 + 安全闸 >150 转 dry-run」。
**三条在 2026-08-30 全部已经不成立**,而它下方 30 行的常量注释与 `decide_mode` / `plan_gc`
的 docstring 都写着「已作废/闸已拆」—— 也就是说**同一个文件里,文件头与函数体互相矛盾**。
2026-08-30 的交接件照文件头写出了一份完整的「活缺陷」报告:
「清理器被自己的安全闸永久卡死 · 258>150 每周空转 · 一行都没真清过」,
并据此把一个**拓扑级设计变更**端到用户面前请他拍板。三条举证**全是假的**。
⇒ 教训不是「注释要更新」这么轻 —— 是**文件头的摘要会被当成规格读,而函数体不会**。
   摘要与实现分叉时,**先信实现**;而写下摘要的人有义务让它不分叉。

## 现在的真规则(逐条对着代码,不对着历史)

| 出池路径 | 状态 | 依据 |
|---|---|---|
| **真死票** `delist_date` 已到 / 连续 60 **日历日**无行情 | ✅ **唯一在用** | `is_dead_ticket` |
| 容量驱逐(池 >120 按滞留/footprint 驱逐) | ❌ **2026-08-18 #206 整条拆掉** | `plan_gc` |
| TTL(入池 >30 天且无晋级事件) | ❌ **2026-08-18 #206 整条拆掉** | `plan_gc` |
| 安全闸(active >150 → dry-run 零写库) | ❌ **2026-08-16 拆掉** · `decide_mode` **恒返 `'execute'`** | `decide_mode` |

`POOL_CAP` / `TTL_DAYS` / `SAFETY_MAX_ACTIVE` 三个常量**都还在,但都只是观测刻度不作闸**
(保留而不删 = 让「这条闸曾经是什么、为什么拆」留在调用现场 · 见各自注释)。

## 为什么「不清」是设计,不是缺陷

候选池在 v4/v6 里 **不是待裁清单,是机器盯盘的宇宙** —— 现查 **28 个模块**读它
(`event_sentinel` / `early_footprint` / `chip_persona` / `claims_job` / `dossier_jobs` /
`announcement_job` / `osint_supplement` / `trigger_scan` …),而下注侧不读它。
⇒ 砍入池 = 间接关掉几只眼睛,直接撞哲学 7「载体不静默 · 买点卖点同为机会」(DEC-218 ⑨ · 原口号「漏机会比骚扰严重 100 倍」)。
⇒ **池里多一只票的成本 = 若干个 0-LLM job 多扫一行**,不占 LLM 产能、不进任何决策闸。

📌 **「每天清空重写的当日唯一候选面」不是本表** —— 那个面已经存在,是
`active_directions.key_stocks`(主线研判场每晚重写)+ 证据包通道①主线直通,
依据是用户2026-08-30 拍板(略)(见 `f0_nomination.py` 文件头)。
两个对象语义不同,**不要再把它们混成一个**:一个回答「今天研究谁」,一个回答「哨兵盯着谁」。

⚠️ **要数就现查,别读这里** —— 池子大小与累计出池数**看 18:20 运维日报的候选池段**
(`ops_digest.read_pool_composition` / `read_pool_gc_state`,本轮同批接上的)。
🔴 2026-08-31 订正:本段原来写着「真跑读数(2026-08-30):active 258 · dead_ticket 累计出池 0 只」——
**而这一整段文件头存在的理由,正是上一版把过期读数当规格读、写出了一份三条举证全假的「活缺陷」报告**。
转手又在同一段里写死两个当日读数,是同型复发(铁律 40.3 #1:能引用就不要复制数字)。
语义结论保留(它不会过期):**GC 自 #206 起基本不清票,因为在池的都是正常交易的票 —— 这是预期行为**;
若哪天它开始清,那才该看一眼(多半是行情采集断了导致 `no_quote_days` 虚高)。

## 三层结构(early_footprint 范式)

- 数据层:单 SQL 取全量 active 候选事实面(晋级事件 4 类 + 保留面 5 类 + footprint 分 + 死票两判据)
- 纯函数层:`is_dead_ticket` / `is_keep` / `plan_gc` / `classify_box`(全可单测零 IO)
- 编排层:`run_candidate_pool_gc`(支持 `dry_run`)+ `@scheduled_job`(周日 19:00 · 非交易日也跑)

footprint 口径注记:原 early_footprint_scores.composite_score ∈ [0,1] · design_D §6 清 B 箱
「footprint_score <40」按 0-100 语境等价折算为 <0.40(2026-08-01 真核列域后钦定折算)。
🔴 2026-10-03(DEC-263 E2 ② 池内停写 · 复审改读):`footprint_score` 改由博弈表 `accumulate_sig` 三值映射
(true=1.0 / false=0.0 / unknown=NULL),阈 0.40 的语义不变 = 「今天没有机构建仓签名」。
"""

from __future__ import annotations

from datetime import date
from typing import Any

import psycopg

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

# ── 钦定参数(design_D §6 · 实现层可调 · 测试守护不漂移)──
# 🔴 2026-08-18用户拍板(#206 选项③):**POOL_CAP 与 R10 一起作废** —— 两者都不再是闸。
#
# 为什么:候选池在 v4 里**已经不是「待裁清单」,是「机器盯盘的宇宙」**。现查读方——
#   · LLM 侧:11 个 enabled 任务里只有 `weekly_review` 提过 1 次,
#     `daily_council`(夜链裁决段 · 机会法庭)**零命中**;读候选池五源的三个 spec 全是已删任务。
#   · 机器侧:**6 个 0-LLM job 拿它当扫描宇宙**(`event_sentinel` / `early_footprint` /
#     `chip_persona` / `trigger_ledger` / `claims_job` / `dossier_jobs`)。
# ⇒ 砍入池 = **间接砍掉另外几只眼睛的视野**,直接撞哲学 7「载体不静默 · 买点卖点同为机会」(DEC-218 ⑨ · 原口号「漏机会比骚扰严重 100 倍」)。
# ⇒ 而 `POOL_CAP=120` 的原推导(「研究会每晚 ≤2 深研 · 120 = 60 晚消化量」)是 **v3 语义**,
#   v4 下注侧根本不读候选池 ⇒ 超编真正影响的是**机器扫描 CPU**,不是 LLM 产能。
#   这也解释了为什么「超编」从来没造成过可观测损失。
#
# **GC 的新职责 = 只清真死票**(退市 / 长停),不再按「年龄」或「容量」清。
# ⚠️ 历史账:`over_capacity` 154 + `capacity_evicted` 125 = **279 只是被容量清掉的**,
#    而 `ttl_expired` 只有 55 ⇒ 被作废的这条路径是过去出池的**主路径**。
POOL_CAP = 120  # ⚠️ **观测刻度,不作闸**(同 SAFETY_MAX_ACTIVE 的处置)· ops_digest 仍显示它
TTL_DAYS = 30  # ⚠️ **观测刻度,不作闸** · 「滞留 >30 天」仍在报告里显示,但不再触发出池
DEAD_NO_QUOTE_DAYS = 60  # 长停判据:连续无日线行情的**日历日**数(保守 · 宁可留不可误清)
# 🔴 2026-08-31 订正 · 本行原写「安全闸:active 超此数 = 一次性清理未走 → 强制 dry-run 零写库」,
#    那是 2026-08-16 就已作废的语义:`decide_mode` **恒返 'execute'**,并且给 `probe_gate`
#    传的是写死的 `hit=False`(= 一个永远不会说话的探针)。文件头写着三个常量「都只是观测刻度
#    不作闸 · **见各自注释**」,而读者顺着指针到这里,看到的仍是闸的说法 ——
#    **文件头刚治完的「摘要与实现分叉」,在同一个文件的第 93 行原地复发。**
SAFETY_MAX_ACTIVE = 150  # ⚠️ **观测刻度,不作闸**(闸 2026-08-16 已拆 · decide_mode 恒 'execute')
EXEMPT_SOURCES: tuple[str, ...] = ("user_self", "user_friend")  # 人工来源人工清
CLEAN_A_SOURCES: tuple[str, ...] = ("leader_channel", "narrative_radar", "industry_chain")
STALE_60D = 60  # 清 B 箱滞留阈
FOOTPRINT_LOW = 0.40  # 清 B 箱 footprint 阈(composite ∈[0,1] · §6 表 <40 的 0-1 折算)

# ============================================================================
# 数据层(单 SQL 事实面 · DB 错传播 L6)
# ============================================================================

_POOL_FACTS_SQL = """
WITH pool AS (
    SELECT code, name, source, added_at, last_catalyst_at, tracking_tier
    FROM candidate_pool
    WHERE removed_at IS NULL
),
dec30 AS (
    SELECT DISTINCT stock_code AS code FROM decisions
    WHERE decision_date >= now() - INTERVAL '30 days'
      AND COALESCE(source, '') <> 'mechanical'  -- DEC-243:机械预裁行不算决策(否则每只上桌票都永远不出池)
      AND stock_code IN (SELECT code FROM pool)
),
exec_fired AS (
    SELECT DISTINCT code FROM trigger_ledger
    WHERE tier = 'executable' AND fired_at >= now() - INTERVAL '30 days'
),
armed AS (
    SELECT code,
           bool_or(TRUE) AS has_armed,
           bool_or(tier = 'executable') AS has_armed_exec
    FROM trigger_ledger
    WHERE status = 'armed' AND (expiry IS NULL OR expiry >= CURRENT_DATE)
    GROUP BY code
),
holding AS (
    SELECT DISTINCT code FROM holdings WHERE closed_at IS NULL
),
-- 🔴 2026-08-16(ISSUE-0815I)· 方向地图 key_stocks 进保留面。
--    `key_stocks` 是**对象数组** `[{"code":…,"name":…,"link_role":…}]`,不是字符串数组 ——
--    用 `jsonb_array_elements_text` 会取到整个对象的 JSON 文本,读出「0 只在池」的假读数
--    (本轮第 3 次口径事故,全部是我自己的查询)。
key_stock AS (
    SELECT DISTINCT jsonb_array_elements(key_stocks)->>'code' AS code
    FROM active_directions WHERE status = 'active'
),
-- 🔴 DEC-263 E2 ②(2026-10-03 复审改读):`early_footprint_scores` 池内已停写(表留读 = 冻结在 10-02),
--    「脚印分」改读博弈表**建仓签名**三值(true=1.0 / false=0.0 / unknown=NULL · 与证据包 `_sig_to_score` 同口径);
--    列名 `footprint_score` 不改(清 B 箱 / 驱逐排序的纯函数与单测照用)。
efp AS (
    SELECT DISTINCT ON (code) code,
           CASE accumulate_sig WHEN 'true' THEN 1.0 WHEN 'false' THEN 0.0 ELSE NULL END AS composite_score
    FROM stock_game_state_daily
    ORDER BY code, trade_date DESC
),
-- 🔴 2026-08-18 · 真死票两个客观判据的事实面(#206)
--    ⚠️ 两列都可能是 NULL(股票不在 stocks / 从没有过行情)—— NULL **一律当「不是死票」**,
--    因为「查不到」与「已退市」是两件事,把前者当后者会静默清掉正常票(铁律:缺失语义不许混)。
dead AS (
    SELECT p.code,
           st.delist_date,
           (SELECT max(q.trade_date) FROM daily_quotes q WHERE q.code = p.code) AS last_quote_date
    FROM pool p
    LEFT JOIN stocks st ON st.code = p.code
)
SELECT p.code, p.name, p.source,
       EXTRACT(EPOCH FROM (now() - p.added_at)) / 86400.0 AS stay_days,
       (d.code IS NOT NULL) AS has_decision_30d,
       (ef.code IS NOT NULL) AS exec_fired_30d,
       COALESCE(a.has_armed, FALSE) AS has_armed,
       COALESCE(a.has_armed_exec, FALSE) AS has_armed_exec,
       (h.code IS NOT NULL) AS is_holding,
       (p.last_catalyst_at IS NOT NULL
        AND p.last_catalyst_at >= now() - INTERVAL '30 days') AS catalyst_30d,
       (ks.code IS NOT NULL) AS is_key_stock,
       fp.composite_score AS footprint_score,
       dd.delist_date,
       CASE WHEN dd.last_quote_date IS NULL THEN NULL
            ELSE (CURRENT_DATE - dd.last_quote_date) END AS no_quote_days
FROM pool p
LEFT JOIN dec30 d ON d.code = p.code
LEFT JOIN exec_fired ef ON ef.code = p.code
LEFT JOIN armed a ON a.code = p.code
LEFT JOIN holding h ON h.code = p.code
LEFT JOIN key_stock ks ON ks.code = p.code
LEFT JOIN efp fp ON fp.code = p.code
LEFT JOIN dead dd ON dd.code = p.code
ORDER BY p.code
"""

_MARK_REMOVED_SQL = """
UPDATE candidate_pool
SET removed_at = now(), removed_reason = %(reason)s
WHERE code = ANY(%(codes)s) AND removed_at IS NULL
"""


def fetch_pool_facts(conn: psycopg.Connection[Any]) -> list[dict[str, Any]]:
    """全量 active 候选事实面(晋级事件/豁免/箱分类所需字段一次取齐)"""
    with conn.execute(_POOL_FACTS_SQL) as cur:
        rows = []
        for r in cur.fetchall():
            d = dict(r)
            d["stay_days"] = float(d.get("stay_days") or 0.0)
            fp = d.get("footprint_score")
            d["footprint_score"] = float(fp) if fp is not None else None
            nq = d.get("no_quote_days")
            d["no_quote_days"] = int(nq) if nq is not None else None
            rows.append(d)
        return rows


def mark_removed(conn: psycopg.Connection[Any], codes: list[str], reason: str) -> int:
    """软删出池(removed_at + removed_reason · 幂等:removed_at IS NULL 守卫)"""
    if not codes:
        return 0
    cur = conn.execute(_MARK_REMOVED_SQL, {"codes": codes, "reason": reason})
    return int(cur.rowcount or 0)


# ============================================================================
# 纯函数层(零 IO · 全单测)
# ============================================================================


def is_dead_ticket(row: dict[str, Any], *, today: date | None = None) -> bool:
    """🔴 **GC 的唯一出池判据**(2026-08-18 · #206用户拍板 ③)—— 只认(略).

    两条,都必须是**客观且不可逆**的:

    1. `delist_date` 已到(退市 / 终止上市)
    2. 连续 `DEAD_NO_QUOTE_DAYS`(60 **日历日**)无日线行情 = 长停

    ## 三条刻意的保守设计(每条都对应一个会误清的形状)

    · **NULL 一律不算死** —— `delist_date IS NULL` 是常态;`last_quote_date IS NULL`
      可能是「这票从没进过 `daily_quotes`」(新股 / 采集缺口),**不是退市**。
      把「查不到」当「已退市」会静默清掉正常票。
    · **60 日历日不是交易日** —— 用日历日更保守(60 日历日 ≈ 41 交易日),
      长假 + 短停加起来也够不着;宁可多留 20 天,也不误清一只在停牌重组的票。
    · 🔴 **`is_keep` 仍然一票否决**(见 `plan_gc`)—— 持仓 / 有档案 / 有活腿 / key_stock /
      owner 源的票**即使命中死票判据也不清**。理由:那些票有人在用它们,
      清掉会打断正在跑的东西;真退市了由持仓法庭处理,不由一个 GC job 代劳。
    """
    d = today or today_cn()
    dl = row.get("delist_date")
    if dl is not None and dl <= d:
        return True
    nq = row.get("no_quote_days")
    return nq is not None and int(nq) >= DEAD_NO_QUOTE_DAYS


def is_promoted(row: dict[str, Any]) -> bool:
    """晋级事件命中任一(design_D §6-2):30d 决策 / 有档案 / executable 30d fired / 30d 催化"""
    return bool(row.get("has_decision_30d") or row.get("exec_fired_30d") or row.get("catalyst_30d"))


def is_keep(row: dict[str, Any]) -> bool:
    """🔴 **保留面的唯一判据** —— TTL 豁免、容量豁免、四箱「留」三处共用(2026-08-16 收一套).

    ## 收一套之前是两份实现,而且它们**不一致**

    - `is_exempt`(真正决定驱不驱逐)= owner源 / `has_armed` / 持仓 —— **不含 `has_dossier`**
    - `classify_box` 的 `keep`(只用于 dry-run 报告)= 持仓 / **有档案** / `has_armed_exec` /
      30d 决策 / owner源

    ⇒ **被分进「留」箱的票照样会被容量驱逐**,而报告只会告诉你它在「留」箱里。
    真核 @2026-08-16:keep 箱 **128** 只,而清完只剩 **120** ⇒ 至少 8 只「留」箱票被清。
    更严重的是逐票看:**15 只 `bet_eligible` 档案票无任何豁免**,且它们入池 05-25~08-03
    正是「滞留最久」那批 ⇒ 驱逐排序把它们排在**最前面**,其中包括
    **600276 恒瑞(分 6.50 · core 轨 · EV 1.40)** —— 系统刚刚才第一次让它上桌(DEC-186)。

    本轮第 4 次「同一概念两份实现」(前三:EV 成本口径 ISSUE-0815X / 「够不够格下注」DEC-186 /
    快层新鲜度三份字面量)。

    ## 判据(合并时的三处取舍,逐条记 —— 都是量化后定的,不是取并集)

    1. `has_armed` vs `has_armed_exec`:取**宽的** `has_armed` —— 有任何活腿在盯就不该清,
       保留比驱逐安全。
    2. 新增 `is_key_stock`(方向地图 key_stocks)—— ISSUE-0815I 明列的一项。
    3. 🔴 **`has_decision_30d` 刻意不进本面** —— 它属于 **TTL 晋级面**(`is_promoted`),
       两个面本来就该不同:
         · TTL 面问「最近有没有动静」⇒ 有动静就别按 30 天没人管去清 ✅ 该含它
         · 本面问「这票挤不挤得出去」⇒ 容量驱逐治的正是「池子超过研究能力」
       量化后定的(不是拍的):含它 ⇒ 保留 **142** > 上限 120,**清不到目标**;
       不含 ⇒ 保留 67、清 146、**剩正好 120**。而只靠它留着的那 **75** 只里
       —— **`bet_eligible` 0 只 · `key_stock` 0 只 · 有档案 0 只**,
       纯粹是「30 天内被 verdict 过一次(多半是 observe)」。
       ⇒ 它们该进「悬 suspend」箱由用户逐票勾选,不该占容量豁免。
    """
    return bool(
        str(row.get("source") or "") in EXEMPT_SOURCES
        or row.get("is_holding")
        or row.get("has_armed")
        or row.get("is_key_stock")
    )


#: 向后兼容别名 —— 旧名语义已被 `is_keep` 收编(单测与外部引用仍可用)
is_exempt = is_keep


def eviction_sort_key(row: dict[str, Any]) -> tuple[float, int, float]:
    """超上限驱逐排序:滞留最久 → 无分/低分优先.

    🔴 DEC-218 D9(2026-09-04):原首键「静音源优先」随源竞赛退役删除(`source_registry` 冻结,
    再无源会被判 muted)。
    """
    fp = row.get("footprint_score")
    return (
        -float(row.get("stay_days") or 0.0),  # 滞留最久在前
        0 if fp is None else 1,  # 无 footprint 分在前
        fp if fp is not None else 0.0,  # 有分则低分在前
    )


def classify_box(row: dict[str, Any]) -> str:
    """design_D §6 四箱分类(dry-run 报告统计用 · 与常态 TTL 双轨并存)

    留 keep:持仓 / 有档案 / 未过期 executable 触发器 / 30d 内有决策 / user_* 来源
    清 A clean_a:负 alpha 源(leader_channel/narrative_radar/industry_chain)且无保留条件
    清 B clean_b:其余源滞留 >60d 且 footprint <0.40(或无分)
    悬 suspend:剩余(30-60d 滞留 / 有部分信号 ·用户逐票勾选箱)
    """
    # 🔴 2026-08-16 收一套:与真正决定驱逐的判据**同一个函数**(见 is_keep docstring)。
    #    收之前这里另写一份,于是「留」箱里的票照样被驱逐,而报告说它在留箱。
    if is_keep(row):
        return "keep"
    if str(row.get("source") or "") in CLEAN_A_SOURCES:
        return "clean_a"
    fp = row.get("footprint_score")
    if float(row.get("stay_days") or 0.0) > STALE_60D and (fp is None or fp < FOOTPRINT_LOW):
        return "clean_b"
    return "suspend"


def decide_mode(active_n: int) -> str:
    """⚠️ **已语义反转(2026-08-16 · ISSUE-0815I ·用户授权)· 永远返 'execute'**.

    ## 旧语义为什么必须整条拆掉,而不是把 150 调大

    旧:`active > SAFETY_MAX_ACTIVE(150)` → `dry_run` 零写库。
    它**自锁死了数月**,而且是**结构性**的:

        池超 150 ⇒ 拒绝执行 ⇒ 只增不减 ⇒ 更超 150 ⇒ 更拒绝执行

    注释自己写着「412 只一次性清理未走(属**周末冷启动用户批准流程**)」——
    **那次批准从没发生过**,而闸把「等一个从没发生的批准」变成了永久状态。
    真核 @2026-08-16:active **266** / 上限 120,`would_remove=146`,**每周日都在空跑**。

    🔴 **调大阈值治不了它** —— 那只是把自锁死的触发点往后挪。
    这条闸的失败模式是「**拒绝执行**」,而拒绝执行本身就是它要防的那个后果的成因。
    ⇒ 一个「靠不执行来保证安全」的闸,在这个场景里没有正确的阈值。

    ## 新的安全保证在哪(不是没有了,是换了形态)

    1. **逐票保留面 `is_keep`** —— 持仓 / 有档案 / 有活腿 / 30d 有决策 / owner源 / key_stocks。
       逐票判据比一个总量闸靠谱得多:总量闸不知道**清的是哪一只**。
    2. **软删**:`removed_at` + `removed_reason`,数据不删、可再入池。
    3. **驱逐数天然有界**:只清到 `POOL_CAP`,不是清空。
    4. **可观测**:探针改测「驱逐比例」的分布,而不是「闸响没响」。

    ⚠️ 保留本函数(而不是删掉调用)= 让「这条闸曾经是什么、为什么拆」留在调用现场。
    `SAFETY_MAX_ACTIVE` 仍在 `constant_registry` 里,但现在只作**观测刻度**不作闸。
    """
    from src.core.const_probe import probe_gate

    # ISSUE-0817C(2026-09-18):`hit` 改记**真值**(active 是否超刻度)—— 闸虽已拆,「刻度被超过的频率」正是
    #   注册表要问的「这个数在真实分布里还有没有意义」;恒 False 是一个永远不会说话的探针。
    probe_gate(
        "pool_gc.SAFETY_MAX_ACTIVE",
        value=float(active_n),
        threshold=float(SAFETY_MAX_ACTIVE),
        hit=active_n > SAFETY_MAX_ACTIVE,
    )
    probe_gate(
        "pool_gc.POOL_CAP",
        value=float(active_n),
        threshold=float(POOL_CAP),
        hit=active_n > POOL_CAP,
    )
    return "execute"


def plan_gc(
    rows: list[dict[str, Any]],
    *,
    cap: int = POOL_CAP,
    ttl_days: int = TTL_DAYS,
) -> dict[str, Any]:
    """GC 计划(纯计算)· 🔴 **2026-08-18 起只清真死票**(#206用户拍板 ③).

    ## 两条出池路径都已作废(不是调阈值,是整条拆掉)

    | 路径 | 旧判据 | 现状 |
    |---|---|---|
    | 容量驱逐 | 存活票 > `POOL_CAP` → 按 `eviction_sort_key` 驱逐至 cap | ❌ **作废** · 历史清掉 279 只 |
    | TTL 出池 | 入池 > `ttl_days` 且无晋级事件 | ❌ **作废** · 历史清掉 55 只 |
    | 真死票 | `delist_date` 已到 / 连续 60 日历日无行情 | ✅ **唯一出池路径** |

    **为什么两条都拆**:候选池 = **机器盯盘的宇宙**(6 个 0-LLM job 的扫描面),不是待裁清单;
    下注侧根本不读它。「年龄大」和「池子满」都**不代表这只票不值得被哨兵盯着**,
    而清掉它 = 关掉几只眼睛 ⇒ 撞哲学 7「载体不静默」(DEC-218 ⑨)。详见文件头常量段。

    ## `is_keep` 对死票仍然一票否决

    持仓 / 有档案 / 有活腿 / key_stock / owner 源的票**即使命中死票判据也不清** ——
    那些票有人在用,真退市了由持仓法庭处理,不由一个 GC job 代劳。
    `exempt_n` 现在的语义 = **本应按死票清、被保留面拦下的票数**(旧语义是「本应 TTL 被拦下」)。

    ⚠️ `cap` / `ttl_days` 两个入参**保留但不再影响出池** —— 它们只用于报告里的观测口径
    (「现在有多少票滞留超 30 天」「池子相对旧上限多大」)。
    保留入参而不是删掉签名,是为了让**旧调用点不静默改变行为**,同时让「这两个数不再是闸」
    在调用现场可见(同 `decide_mode` 的处置)。
    """
    dead_codes: list[str] = []
    exempt_n = 0
    for r in rows:
        if not is_dead_ticket(r):
            continue
        if is_keep(r):
            exempt_n += 1
        else:
            dead_codes.append(str(r["code"]))
    # 观测口径(不出池 · 只进报告):仍按旧 TTL 定义数「滞留久且无晋级」的票
    stale_observed = [
        str(r["code"])
        for r in rows
        if float(r.get("stay_days") or 0.0) > ttl_days and not is_promoted(r)
    ]
    boxes: dict[str, list[str]] = {"keep": [], "clean_a": [], "clean_b": [], "suspend": []}
    for r in rows:
        boxes[classify_box(r)].append(str(r["code"]))
    return {
        "dead_codes": sorted(dead_codes),
        #: 🔴 两个旧键恒空数组 —— **刻意保留键名**,让读旧键的消费方拿到「0 只」而不是 KeyError,
        #:    并且在读数上一眼看出「这条路径已作废」(删键会让消费方静默改走 except 分支)。
        "ttl_codes": [],
        "capacity_codes": [],
        "stale_observed_n": len(stale_observed),
        "over_cap_n": max(0, len(rows) - cap),
        "exempt_n": exempt_n,
        "boxes": boxes,
    }


# ============================================================================
# 编排层
# ============================================================================

_BOX_CODES_PREVIEW = 30  # dry-run 报告每箱最多列码数(计数全量 · 码单截断防日志爆炸)


def run_candidate_pool_gc(today: date | None = None, *, dry_run: bool = False) -> dict[str, Any]:
    """GC 主流程 · 🔴 **2026-08-18 起只清真死票**(#206)· 支持 `dry_run` 只读预演.

    ⚠️ **`dry_run` 是 2026-08-18 补的,补它的理由是一次真实事故**:
    本函数此前**没有只读模式,调用即执行**,而它是 `SYSTEM_SELF_CHECKS` 那份清单里
    **唯一有业务副作用**的一条。2026-08-18 我照「先真跑已有的」逐个跑自检器时,
    以为它有只读模式 ⇒ **提前 5 天真跑了 GC,清了 49 只**。
    ⇒ 一个会写库的东西混在「自检器」清单里,迟早会被当成只读的跑一次。
    """
    gc_day = today or today_cn()
    with db_session() as conn:
        rows = fetch_pool_facts(conn)
        active_n = len(rows)
        plan = plan_gc(rows)
        boxes_stat = {
            k: {"n": len(v), "codes": v[:_BOX_CODES_PREVIEW]} for k, v in plan["boxes"].items()
        }
        if dry_run:
            logger.info(
                f"candidate_pool_gc · DRY-RUN 零写库 · active={active_n} "
                f"would_remove_dead={len(plan['dead_codes'])} exempt={plan['exempt_n']} "
                f"stale_observed={plan['stale_observed_n']} over_cap={plan['over_cap_n']}"
            )
            return {
                "gc_date": gc_day.isoformat(),
                "dry_run": True,
                "active_n": active_n,
                "would_remove_n": len(plan["dead_codes"]),
                "would_remove_dead": len(plan["dead_codes"]),
                "dead_codes": plan["dead_codes"],
                "exempt_n": plan["exempt_n"],
                "stale_observed_n": plan["stale_observed_n"],
                "over_cap_n": plan["over_cap_n"],
                "boxes": boxes_stat,
            }
        removed_dead = mark_removed(conn, plan["dead_codes"], "dead_ticket")
    result = {
        "gc_date": gc_day.isoformat(),
        "dry_run": False,
        "active_n": active_n,
        "removed_dead": removed_dead,
        #: 两个旧键恒 0 —— 路径已作废,保留键名让旧消费方读到 0 而不是 KeyError
        "removed_ttl": 0,
        "removed_capacity": 0,
        "exempt_n": plan["exempt_n"],
        "keep_n": sum(1 for r in rows if is_keep(r)),
        #: 观测口径(不再驱动出池):滞留久且无晋级 / 相对旧上限超编数
        "stale_observed_n": plan["stale_observed_n"],
        "over_cap_n": plan["over_cap_n"],
    }
    logger.info(
        f"candidate_pool_gc · active={active_n} removed_dead={removed_dead} "
        f"keep={result['keep_n']} exempt={plan['exempt_n']} "
        f"stale_observed={plan['stale_observed_n']} over_cap={plan['over_cap_n']} "
        f"dead_codes={plan['dead_codes']}"
    )
    return result


@scheduled_job(
    trigger="cron",
    operation="candidate_pool_gc",
    trading_day_only=False,
    day_of_week="sun",
    hour=19,
    minute=0,
)
def job_candidate_pool_gc() -> dict[str, Any]:
    """周日 19:00 候选池 GC(R1 #16 挪出周会窗 · 批1 基线模式 log-only 不推卡)"""
    return run_candidate_pool_gc(today_cn())


__all__ = [
    "CLEAN_A_SOURCES",
    "DEAD_NO_QUOTE_DAYS",
    "EXEMPT_SOURCES",
    "FOOTPRINT_LOW",
    "POOL_CAP",
    "SAFETY_MAX_ACTIVE",
    "TTL_DAYS",
    "classify_box",
    "decide_mode",
    "eviction_sort_key",
    "fetch_pool_facts",
    "is_dead_ticket",
    "is_exempt",
    "is_keep",
    "is_promoted",
    "job_candidate_pool_gc",
    "mark_removed",
    "plan_gc",
    "run_candidate_pool_gc",
]
