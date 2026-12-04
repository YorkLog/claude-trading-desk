"""0179 · L2 读口收口(`v_dossier_l2_current`)+ 五口载体 + L1 快照(DEC-203 第 2 步 · #277)

## 它治什么:**L2 的锚住在 `deep_memo` 里,而所有锚的读方都在读一个永久空视图**

现查(2026-08-29 · 查实物不查登记):

| 事实 | 读数 |
|---|---|
| `coverage_dossier` | **151 行全 `retired`** · `active` **0 行** |
| `v_dossier_current` 定义 | `WHERE status='active' AND dossier_type <> 'deep_memo'`(0169 拍板 #13 配套) |
| 唯一还在产的类型 | **`deep_memo`**(full/light 的生产者 = 本轮删掉的日历跑步机) |

⇒ 这个视图不是「现在恰好 0 行」,是**结构上永远不会再有行**。挂在它上面的读方
逐个真跑全是 0:`_ANCHOR_STALE_INPUT_SQL` 0 · `_SQL_ABOVE_MID_STALE_ANCHOR` 0 ·
`_UPGRADE_TO_FULL_SQL` 0 · `dossier_kb_reconcile` 0 · `dossier_gate_materialize` 0。

后果两条,都在 DEC-203 自己的机器里:
1. **口④(逻辑被证伪)三条腿死了两条** —— `event_anchor_stale` 与 `above_mid` 的输入都是
   这个空视图,`anchor_stale_flag` 因此**全库恒 false**。那正是 R6-2 当初治的病
   (「5 读方 / 0 写方 / 全库恒 false」)原样复发,只是机制从「没有写方」变成
   **「写方对着空视图写」**。
2. **RR 目标的「档案锚」那一优先级永久取不到值**(`record_decision.py` 档案锚 mid),
   而 DEC-203 明写目标要「引方向地图 / **档案锚** / 自报 base_case」。

## 🔴 为什么这是「新建 + 改接 + 删旧」而不是「把 deep_memo 放回旧视图」

0169 那条 🔴「`v_dossier_current` 必须排除 deep_memo」的**理由**是:
「备忘行若混入会**顶掉**同票的档案行(ver 更高)」。

**那个风险在写入侧本来就不存在** —— `record_dossier_impl` 每次落版都先
`UPDATE coverage_dossier SET status='stale' WHERE code=%s AND status='active'`,
即**每 code 至多一行 active**(实测 `codes_with_multi = 0`)。所以备忘行根本不需要
「顶掉」谁,旧档案行在它写进来的那一刻已经是 `stale`。排除条件保护不了任何东西,
只是让该 code **整个消失**。

⇒ 本迁移走 0169 自己写的那条路(**不反拍板 #13**):
「deep_memo 的读方直查 `coverage_dossier` 按类型过滤,**不走此 view**」——
新建一个语义明确的 `v_dossier_l2_current`(= 每 code **当前 L2 判断**),
把语义读方全改接过去;`v_dossier_current` 消费方归零后**删除**(DEC-183 疫苗:
不许标退役)。留一个永久空视图 = 「消费方不知道自己在读空表」,正是本轮要根除的形态。

⚠️ 删视图**是 contract 不是 expand**:这是刻意的。按铁律 43.1「读不到会报错,
读到旧的不会」——漏改的读方会**当场炸**,而不是继续静默读空。

## 三件

### ① `v_dossier_l2_current`(新)· 每 code 当前 L2 判断
`DISTINCT ON (code) ... WHERE status='active' ORDER BY code, version_n DESC`
不带 `dossier_type` 过滤:L2 = LLM 判断层,`deep_memo` 是它当前的载体(拍板 #13/A),
将来若再产 full/light 也同属 L2,一个视图一个语义。

### ② `coverage_dossier.l1_snapshot jsonb`(新列)· 拍板 C 的落点
L1 事实层**不建独立存储层**(读时现算),但**每次 L2 落版把当时的 L1 事实快照进那一版**。
用途 = **证伪**:这份 L2 判断当时是对着哪些事实做的,事后必须查得出来。
🔴 快照**只在落版那一刻写一次**,永不回填、永不刷新 —— 它是历史证据不是缓存。

### ③ 队列 CHECK · 一加一减,判据是**历史行**不是「还用不用」
- `+ mainline_entry`(口① 的主线腿 · 与 `pool_entry` 并列同口不同血缘)
- `+ deep_memo`(`ck_dq_type` · L2 工单的产物就是备忘 · 队列此前只认 full/light)
  🔴 **同批必须把列宽从 `varchar(8)` 扩到 `varchar(16)`** —— `deep_memo` 是 **9 字符**。
  这与 **0170 修 `coverage_dossier.dossier_type` 的是同一个错**(0169 扩了 CHECK 枚举
  却没扩列宽 ⇒ 首写即 `StringDataRightTruncation`)。本文件首跑**又栽了一次**:
  CHECK 放行、列宽拦下,而**测试库上跑不出来**(没有真数据触发入队)——
  是拿生产数据真跑一次 `run_dossier_event_scan()` 才炸出来的。
  🔑 教训:**放宽枚举时必须同时核列宽**,两者不在同一个 DDL 里,只改一个不会报错。
- `− rotation_refresh` / `− holding_cycle`(见下)

**判据**:一个 reason 该不该留在 CHECK 里,取决于**有没有历史行带它**,
不取决于「现在还写不写」——CHECK 作用于全表,删掉一个仍有历史行的值会让既有行违约。

⇒ 留着的死值(有历史行 · 已无写方):`monthly_baseline` 95 · `f0_shortlist` 136 ·
`event_price` 21 · `event_flow` 15 · `pre_bet_gate` 16 · `direction_map_precover` 29 ·
`upgrade_to_full` 1。**活口集合以 `src/analytics/l2_triggers.py` 为单一真相**
(约束管数据形状,语义归注册表)。

🔴 删掉的两个:`rotation_refresh` 与 `holding_cycle` —— **历史行与写方都是 0**。
后者尤其值得记:白名单守卫的豁免清单里给它写着「持仓周期归档链写」,
而全仓只有 `holding_cycles`(另一张表,另一件事)—— **那条豁免从一开始就是错的,
躺了很久没人发现**。正是铁律 38⑥「豁免让守卫变弱,不变量让守卫变具体」的实例;
本轮把守卫的豁免清单改写成了可核的不变量(见 `test_dossier_queue_reason_whitelist.py`)。

⚠️ 本文件 expand 三件 + contract 一件(删空视图)· downgrade 双向真跑验证。
🔴 `COMMENT ON` 文案里不许出现 `:` 后紧跟字母(0178 首跑教训 · SQLAlchemy 绑定参数)。
"""

from __future__ import annotations

from alembic import op

revision = "0179"
down_revision = "0178"
branch_labels = None
depends_on = None

# 与 0169/0170 同列序(逐列抄 · 不 SELECT *:视图列序漂了下游按位取会静默错位)
_VIEW_BODY = """
 SELECT DISTINCT ON (code) id,
    code,
    name,
    dossier_type,
    version_n,
    supersedes_id,
    refresh_scope,
    status,
    bet_eligible,
    veto_reason,
    track_affinity,
    thesis_statement,
    comprehensive_score,
    dims,
    valuation_anchor,
    kill_conditions,
    capital_profile,
    confidence,
    falsification,
    citations,
    training_data_pct,
    anchor_stale_flag,
    produced_by,
    created_at,
    industry_override,
    industry_override_reason,
    veto_kind,
    rearm,
    l1_snapshot
   FROM coverage_dossier
  WHERE status::text = 'active'::text
  ORDER BY code, version_n DESC
"""

# 0169/0170 的旧定义(downgrade 用 · 一字不改地还原,含它那条排除条件)
_OLD_VIEW = """
 SELECT DISTINCT ON (code) id, code, name, dossier_type, version_n, supersedes_id,
    refresh_scope, status, bet_eligible, veto_reason, track_affinity, thesis_statement,
    comprehensive_score, dims, valuation_anchor, kill_conditions, capital_profile,
    confidence, falsification, citations, training_data_pct, anchor_stale_flag,
    produced_by, created_at, industry_override, industry_override_reason, veto_kind, rearm
   FROM coverage_dossier
  WHERE status::text = 'active'::text AND dossier_type::text <> 'deep_memo'::text
  ORDER BY code, version_n DESC
"""

_REASONS_BEFORE = (
    "'pre_bet_gate','holding_event','holding_cycle','event_earnings','event_announcement',"
    "'event_price','event_flow','event_thesis_boundary','event_pledge','event_anchor_stale',"
    "'monthly_baseline','f0_shortlist','rotation_refresh','direction_map_precover',"
    "'upgrade_to_full','manual','pool_entry'"
)

_REASONS_AFTER = (
    "'pre_bet_gate','holding_event','event_earnings','event_announcement',"
    "'event_price','event_flow','event_thesis_boundary','event_pledge','event_anchor_stale',"
    "'monthly_baseline','f0_shortlist','direction_map_precover',"
    "'upgrade_to_full','manual','pool_entry','mainline_entry'"
)


def upgrade() -> None:
    # ── ② L1 快照列(先加列 —— 视图要选它)──
    op.execute("ALTER TABLE coverage_dossier ADD COLUMN IF NOT EXISTS l1_snapshot jsonb")
    op.execute(
        "COMMENT ON COLUMN coverage_dossier.l1_snapshot IS "
        "'拍板 C · L2 落版那一刻的 L1 事实快照(每格带 as_of)。用途是证伪 —— "
        "这份判断当时对着哪些事实做的。只写一次,永不回填永不刷新;"
        "平时要 L1 走 assemble_l1 读时现算,不读这一列。'"
    )

    # ── ① 新 L2 读口 + 删旧空视图(铁律 33:本表有 view,同 migration 内处理)──
    op.execute("DROP VIEW IF EXISTS v_dossier_l2_current")
    op.execute("CREATE VIEW v_dossier_l2_current AS " + _VIEW_BODY)
    op.execute(
        "COMMENT ON VIEW v_dossier_l2_current IS "
        "'每 code 当前 L2 判断(最新一版 active · 含 deep_memo)。DEC-203 §4 三层模型的 L2 读口。"
        "写入侧保证每 code 至多一行 active(record_dossier 落版先把旧 active 置 stale)。'"
    )
    # 🔴 删除不是标退役:漏改的读方当场炸,好过继续静默读空(铁律 43.1)
    op.execute("DROP VIEW IF EXISTS v_dossier_current")

    # ── ③ 队列 CHECK 放宽(承接五口)──
    op.execute("ALTER TABLE dossier_queue DROP CONSTRAINT IF EXISTS ck_dq_reason")
    op.execute(
        "ALTER TABLE dossier_queue ADD CONSTRAINT ck_dq_reason "
        f"CHECK (reason::text = ANY (ARRAY[{_REASONS_AFTER}]::text[]))"
    )
    op.execute("ALTER TABLE dossier_queue DROP CONSTRAINT IF EXISTS ck_dq_type")
    # 🔴 先扩列宽再放宽 CHECK:`deep_memo` 9 字符 > varchar(8)(0170 同型教训)
    op.execute("ALTER TABLE dossier_queue ALTER COLUMN dossier_type TYPE varchar(16)")
    op.execute(
        "ALTER TABLE dossier_queue ADD CONSTRAINT ck_dq_type "
        "CHECK (dossier_type::text = ANY (ARRAY['full','light','deep_memo']::text[]))"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE dossier_queue DROP CONSTRAINT IF EXISTS ck_dq_type")
    # ⚠️ 回滚要先把 deep_memo 行改掉再收窄列宽,否则 varchar(8) 装不下(数据会拦住 DDL)
    op.execute("UPDATE dossier_queue SET dossier_type='light' WHERE dossier_type='deep_memo'")
    op.execute("ALTER TABLE dossier_queue ALTER COLUMN dossier_type TYPE varchar(8)")
    op.execute(
        "ALTER TABLE dossier_queue ADD CONSTRAINT ck_dq_type "
        "CHECK (dossier_type::text = ANY (ARRAY['full','light']::text[]))"
    )
    op.execute("ALTER TABLE dossier_queue DROP CONSTRAINT IF EXISTS ck_dq_reason")
    op.execute(
        "ALTER TABLE dossier_queue ADD CONSTRAINT ck_dq_reason "
        f"CHECK (reason::text = ANY (ARRAY[{_REASONS_BEFORE}]::text[]))"
    )
    op.execute("DROP VIEW IF EXISTS v_dossier_l2_current")
    op.execute("DROP VIEW IF EXISTS v_dossier_current")
    op.execute("CREATE VIEW v_dossier_current AS " + _OLD_VIEW)
    op.execute("ALTER TABLE coverage_dossier DROP COLUMN IF EXISTS l1_snapshot")
