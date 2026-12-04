"""0347 · expand:对象与状态(派工单 B1 · DEC-341 · 2026-11-27)—— 线状态一把尺 · 模型改写三张账 · 题材簇 · 板块对象 · 两张榜 · 跷跷板 · 滚动门槛

## 为什么

整体修复派工单 B1(W0-SPEC §2 K2 的状态与归属那一半 · K7 · K10 的滚动门槛接口)要落表的东西:

| 改动 | 装什么 | 规则键 |
|---|---|---|
| `line_tick_5min` 加列 | `object_kind`(reason 原因词线 · cluster 题材簇 · board 板块 —— 三类对象同一套行 · 读数字典 `line.*` 键对三类一视同仁)· `machine_state` / `machine_basis`(**机器初判** · 四类读数一把尺 `line_state.judge_state` · 带防抖记忆)· `state` / `state_source` / `state_ruling_id`(此刻生效的状态 · 有效的模型裁定 ⇒ model · 否则 machine)· `established_at` / `members_empty`(当天成立过的对象当天每拍都有行)· 高度原料 `max_board` / `prev_max_board` · 两张榜的排序读数(`sealed_share` · `amount_yi` · `peak10_ratio`)· 线级回踩 / 止跌 / 承接(`member_absorb_share` · `member_no_new_low_share` · `member_pullback_median`)· 催化与梯队(`catalyst_level` · `catalyst_fresh` · `catalyst_date` · `ladder` · `ladder_shape`)· 可写读数扩面(`leader_price` · `front_vs_core_pp` · `board_up_share` · `seesaw_spread`)| `phase.line_state` · `judge.machine_initial_model_final` · `board.first_class_object` · `rank.two_boards` |
| `line_member_tick` 加列 · 放宽 CHECK | `form_no_new_low`(不创新低 / 止跌形态格)· `cluster_key` / `board_keys`(票此刻在哪个簇 / 哪些上榜板块里)· `home_ruling_id` / `home_rejudge_due`(有效的归属裁定 · 待重判);`role` 加 `elastic` / `catch_up`;`role_basis` 加 `model` / `pool`;`surface_reason` 加 `board` / `cluster_pool` | `desk.home_line_override` · `cluster.core_pool` |
| `stock_line_ruling` 加列 | 归属改写的有效期与失效原因 · 核过的读数 · 待重判三列 | `desk.home_line_override` |
| `line_state_ruling`(新)| 状态裁定(对象键 · 状态 · 裁定人 · 时刻 · 依据 · 裁定那一刻的机器初判原值 · 有效到 · 失效原因 · 待重判)| `judge.machine_initial_model_final` · `gates.default_block_overridable` |
| `object_role_ruling`(新)| 龙头与角色改写(对象 × 票 · 角色 · 机器原值 · 有效到)| `judge.machine_initial_model_final` · `line.leader_judged_branch` |
| `object_rejudge_facts`(新)| 重判触发的事实行(封板归零 · 龙头跌停 · 成员新硬事实)· 给事件流发 `WAKE state_rejudge` | `judge.machine_initial_model_final` |
| `theme_cluster_proposal_daily` · `theme_cluster` · `theme_cluster_ruling_log` · `theme_cluster_pool`(新)| 机器每晚的簇提议(三样依据并排)· 认下的簇(有效到第 3 个交易日收盘)· 每次认定的留痕 · 核心池(五种角色 · 机器初归 / 模型增删)| `cluster.theme_cluster` · `cluster.core_pool` |
| `seesaw_pairs_daily`(新)| 板块 / 簇两两近 20 日与近 120 日日收益相关(反向最明显几对 · 同向最紧几组 · 两窗并排)| `seesaw.rolling_pairs` |
| `rolling_threshold_daily`(新)| 滚动门槛每晚的现值 · 分位 · 短窗 / 长窗 · 样本数 · 口径(短窗 / 长窗 / 默认值)· 按时刻分桶 | `meta.rolling_thresholds` |

## expand-only(铁律 35)

只加列 · 加表 · 放宽 CHECK;`line_tick_5min` / `line_member_tick` / `stock_line_ruling` 上没有视图(现查迁移全集 grep `VIEW` @2026-11-27)⇒ 不用刷视图。
历史行:`object_kind` 缺省 `reason`(旧行全是原因词线)· 新状态列为空 = 那一拍还没有一把尺(读方按旧列 `line_state`)。
downgrade:删新表 → 收回放宽的 CHECK(先把新值的行改回旧闭集里最近的值)→ 删列。

## 部署

迁移 → 重启调度器(新作业 `cluster_proposals` · `seesaw_pairs` · `rolling_thresholds`;未迁移就重启:读数作业写新列报 UndefinedColumn ⇒ 那一拍整拍回滚 · 不静默)。
主会话并入时把 `down_revision` 改接集成分支的链头(派工单开工须知第 5 条写的是接 `0346`;本工作树里 `0350` 已接在 `0346` 后面,
接 `0346` 会出两个头、`alembic upgrade head` 失败 ⇒ 工作树里接 `0350`)。

Revision ID: 0347
Revises: 0350
Create Date: 2026-11-27
"""

from __future__ import annotations

from alembic import op

revision = "0347"
down_revision = "0350"
branch_labels = None
depends_on = None

#: 状态闭集(机器初判多一个 unknown = 判不出 · 模型裁定只收前四个)
_STATES = "'normal', 'pending_split', 'distribution', 'reaccumulate'"
_STATES_U = _STATES + ", 'unknown'"
#: 重判触发闭集(`line_state_ruling.REJUDGE_TRIGGERS`)
_TRIGGERS = "'sealed_zero', 'leader_limit_down', 'new_hard_fact'"
#: 失效原因闭集(裁定人自己再改 · 当晚复盘 · 重判触发 · 撤回)
_INVALID = "'superseded', 'review', 'rejudge_trigger', 'withdrawn'"
#: 核心池角色(规则 `cluster.core_pool`)
_POOL_ROLES = "'leader', 'front', 'core', 'elastic', 'catch_up'"


def _raw(sql: str) -> None:
    """注释类语句走驱动原样执行(说明文字里的「:词」不当绑定参数 · 文字里不写百分号)."""
    op.get_bind().exec_driver_sql(sql)


def _c(table: str, col: str, text: str) -> None:
    _raw(f"COMMENT ON COLUMN {table}.{col} IS '{text}'")


def upgrade() -> None:
    # ── line_tick_5min:三类对象同一套行 + 机器初判 ‖ 生效状态 + 榜与读数扩面 ─────────────────────────────
    op.execute(
        f"""
        ALTER TABLE line_tick_5min
          ADD COLUMN IF NOT EXISTS object_kind text NOT NULL DEFAULT 'reason'
              CHECK (object_kind IN ('reason', 'cluster', 'board')),
          ADD COLUMN IF NOT EXISTS machine_state text CHECK (machine_state IS NULL OR machine_state IN ({_STATES_U})),
          ADD COLUMN IF NOT EXISTS machine_basis jsonb NOT NULL DEFAULT '{{}}'::jsonb,
          ADD COLUMN IF NOT EXISTS state text CHECK (state IS NULL OR state IN ({_STATES_U})),
          ADD COLUMN IF NOT EXISTS state_source text CHECK (state_source IS NULL OR state_source IN ('model', 'machine')),
          ADD COLUMN IF NOT EXISTS state_ruling_id bigint,
          ADD COLUMN IF NOT EXISTS established_at timestamptz,
          ADD COLUMN IF NOT EXISTS members_empty boolean NOT NULL DEFAULT false,
          ADD COLUMN IF NOT EXISTS max_board integer,
          ADD COLUMN IF NOT EXISTS prev_max_board integer,
          ADD COLUMN IF NOT EXISTS sealed_share numeric,
          ADD COLUMN IF NOT EXISTS amount_yi numeric,
          ADD COLUMN IF NOT EXISTS peak10_ratio numeric,
          ADD COLUMN IF NOT EXISTS member_absorb_share numeric,
          ADD COLUMN IF NOT EXISTS member_no_new_low_share numeric,
          ADD COLUMN IF NOT EXISTS member_pullback_median numeric,
          ADD COLUMN IF NOT EXISTS catalyst_level text
              CHECK (catalyst_level IS NULL OR catalyst_level IN ('macro', 'industry', 'company', 'none')),
          ADD COLUMN IF NOT EXISTS catalyst_fresh text
              CHECK (catalyst_fresh IS NULL OR catalyst_fresh IN ('first', 'reconfirm', 'none')),
          ADD COLUMN IF NOT EXISTS catalyst_date date,
          ADD COLUMN IF NOT EXISTS ladder jsonb,
          ADD COLUMN IF NOT EXISTS ladder_shape text
              CHECK (ladder_shape IS NULL OR ladder_shape IN ('complete', 'gapped', 'single_tier', 'none')),
          ADD COLUMN IF NOT EXISTS leader_price numeric,
          ADD COLUMN IF NOT EXISTS front_vs_core_pp numeric,
          ADD COLUMN IF NOT EXISTS board_up_share numeric,
          ADD COLUMN IF NOT EXISTS seesaw_spread numeric
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_line_tick_5min_kind ON line_tick_5min (trade_date, object_kind, tick_ts)"
    )
    t = "line_tick_5min"
    for col, text in (
        (
            "object_kind",
            "对象类别:reason 原因词线 · cluster 题材簇(cluster:<簇码>)· board 板块(board:<板块名>)· 三类同一套列",
        ),
        (
            "machine_state",
            "机器初判(line_state.judge_state 一把尺 · 带防抖):normal / pending_split 待分流 / distribution 派发确认 / reaccumulate 再吸筹 / unknown 判不出",
        ),
        (
            "machine_basis",
            "机器初判的依据:{classes:[{class, reading, values}], beat, entered_at, entered_sealed, in_streak, out_streak, why}",
        ),
        (
            "state",
            "此刻生效的状态(唯一入口 desk_floors.object_state:有效的模型裁定 ⇒ 裁定值 · 否则机器初判)",
        ),
        ("state_source", "生效状态的来源:model 模型裁定(line_state_ruling)/ machine 机器初判"),
        ("state_ruling_id", "生效的模型裁定行 id(line_state_ruling.id · 机器初判时空)"),
        ("established_at", "这个对象当天第一次成立的那一拍(当天成立过 ⇒ 之后每一拍都有行)"),
        ("members_empty", "成员已空(当天成立过、此刻成员掉到 0 · 行照留 · 读数照写)"),
        ("max_board", "此刻本对象封着的最高连板数(高度读数 · H 类原料)"),
        ("prev_max_board", "上一交易日本对象最高板(剔今天停牌的票 · 复牌按停牌前板数)"),
        ("sealed_share", "封板占比(百分数)(封板家数 ÷ 成员数 × 100 · 强度榜)"),
        ("amount_yi", "成员此刻累计成交额合计(亿元 · 容量榜)"),
        (
            "peak10_ratio",
            "此刻强度 ÷ 自己近 10 个交易日的日峰值(原因词线 / 簇按封板家数 · 板块按上涨占比 · 强度榜)",
        ),
        ("member_absorb_share", "成员里分时承接成立(form_absorb=yes)的占比(百分数)(线级承接读数)"),
        (
            "member_no_new_low_share",
            "成员里不创新低 / 止跌成立(form_no_new_low=yes)的占比(百分数)(线级止跌读数)",
        ),
        ("member_pullback_median", "成员自日内高点回撤的中位(百分数)(线级回踩读数)"),
        (
            "catalyst_level",
            "本对象最近一条催化的级别:macro 宏观 · industry 产业 · company 公司 · none 近期没有",
        ),
        ("catalyst_fresh", "那条催化的新鲜度:first 首次 · reconfirm 再确认 · none"),
        ("catalyst_date", "那条催化的日期"),
        ("ladder", "梯队:{连板数: 此刻封着的家数}"),
        (
            "ladder_shape",
            "梯队一格:complete 1 板到最高板每档都有人 · gapped 中间断档 · single_tier 只有一档 · none 没人封",
        ),
        ("leader_price", "龙头此刻价(元 · 逐票快照)"),
        ("front_vs_core_pp", "前排涨幅中位 − 中军涨幅中位(百分点 · 同角色强弱)"),
        (
            "board_up_share",
            "本对象成员最重合的那个上榜板块此刻的上涨占比(百分数)(板块读数 · 板块对象 = 自己)",
        ),
        (
            "seesaw_spread",
            "本对象所在跷跷板对里此刻与对面的强弱差(百分点 · 成员涨幅中位之差 · 没有对 ⇒ 空)",
        ),
    ):
        _c(t, col, text)

    # ── line_member_tick:不创新低形态格 · 簇 / 板块归属 · 归属裁定 · 放宽四个 CHECK ────────────────────
    op.execute(
        """
        ALTER TABLE line_member_tick
          ADD COLUMN IF NOT EXISTS form_no_new_low text
              CHECK (form_no_new_low IS NULL OR form_no_new_low IN ('yes', 'no', 'unknown')),
          ADD COLUMN IF NOT EXISTS cluster_key text,
          ADD COLUMN IF NOT EXISTS board_keys text[],
          ADD COLUMN IF NOT EXISTS home_ruling_id bigint,
          ADD COLUMN IF NOT EXISTS home_rejudge_due boolean NOT NULL DEFAULT false
        """
    )
    for col, new in (
        ("role", "'leader', 'front', 'core', 'elastic', 'catch_up', 'follower', 'unknown'"),
        ("role_basis", "'night', 'machine', 'model', 'pool'"),
        ("surface_reason", "'line', 'holding', 'named', 'board', 'cluster_pool'"),
    ):
        op.execute(
            f"ALTER TABLE line_member_tick DROP CONSTRAINT IF EXISTS line_member_tick_{col}_check"
        )
        null_ok = "" if col in ("role", "surface_reason") else f"{col} IS NULL OR "
        op.execute(
            f"ALTER TABLE line_member_tick ADD CONSTRAINT line_member_tick_{col}_check CHECK ({null_ok}{col} IN ({new}))"
        )
    m = "line_member_tick"
    for col, text in (
        (
            "form_no_new_low",
            "不创新低 / 止跌:近 NO_NEW_LOW_MIN 分钟没再创日内新低且回到均价线附近(yes / no / unknown)",
        ),
        ("cluster_key", "这只票此刻所在的有效题材簇(cluster:<簇码> · 成员线或核心池 · 没有 ⇒ 空)"),
        ("board_keys", "这只票所属、此刻建了对象的上榜板块(board:<板块名> 数组)"),
        (
            "home_ruling_id",
            "有效的归属裁定行(stock_line_ruling.id · line_key 取裁定值 · 机器当天不覆盖)",
        ),
        ("home_rejudge_due", "这条归属裁定碰到了重判触发(待重判 · 仍不自动换线)"),
    ):
        _c(m, col, text)

    # ── stock_line_ruling:有效期 · 失效原因 · 核过的读数 · 待重判 ─────────────────────────────────
    op.execute(
        f"""
        ALTER TABLE stock_line_ruling
          ADD COLUMN IF NOT EXISTS service_date date,
          ADD COLUMN IF NOT EXISTS readings jsonb,
          ADD COLUMN IF NOT EXISTS valid_until timestamptz,
          ADD COLUMN IF NOT EXISTS invalidated_at timestamptz,
          ADD COLUMN IF NOT EXISTS invalid_reason text CHECK (invalid_reason IS NULL OR invalid_reason IN ({_INVALID})),
          ADD COLUMN IF NOT EXISTS rejudge_due boolean NOT NULL DEFAULT false,
          ADD COLUMN IF NOT EXISTS rejudge_at timestamptz,
          ADD COLUMN IF NOT EXISTS rejudge_trigger text CHECK (rejudge_trigger IS NULL OR rejudge_trigger IN ({_TRIGGERS}))
        """
    )
    s = "stock_line_ruling"
    for col, text in (
        (
            "service_date",
            "这条归属裁定生效的交易日(盘中 = 当天 · 夜里研判场 = 数据日之后的下一个交易日)",
        ),
        (
            "readings",
            "核过的当下读数(cited_readings 同一个核法 · [{key, cited, truth, as_of, ok, obj}])",
        ),
        ("valid_until", "有效到(裁定人再改 / 当晚复盘:服务日次日 00:00 北京 · 三者最早)"),
        ("invalidated_at", "提前失效的时刻(再改 · 撤回)"),
        (
            "invalid_reason",
            "失效原因:superseded 再改 · review 当晚复盘 · rejudge_trigger 重判触发 · withdrawn 撤回",
        ),
        ("rejudge_due", "碰到重判触发(待重判 · 归属仍按裁定 · 不自动换线)"),
        ("rejudge_at", "标待重判的时刻"),
        ("rejudge_trigger", "哪一种重判触发(sealed_zero / leader_limit_down / new_hard_fact)"),
    ):
        _c(s, col, text)

    # ── line_state_ruling:状态裁定 ──────────────────────────────────────────────────────────
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS line_state_ruling (
            id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            object_key       text        NOT NULL,
            object_kind      text        NOT NULL CHECK (object_kind IN ('reason', 'cluster', 'board')),
            trade_date       date        NOT NULL,
            service_date     date        NOT NULL,
            state            text        NOT NULL CHECK (state IN ({_STATES})),
            ruled_by         text        NOT NULL,
            ruled_at         timestamptz NOT NULL DEFAULT now(),
            evidence         jsonb       NOT NULL,
            falsifier        text        NOT NULL,
            machine_state    text        CHECK (machine_state IS NULL OR machine_state IN ({_STATES_U})),
            machine_basis    jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            valid_until      timestamptz NOT NULL,
            invalidated_at   timestamptz,
            invalid_reason   text        CHECK (invalid_reason IS NULL OR invalid_reason IN ({_INVALID})),
            rejudge_due      boolean     NOT NULL DEFAULT false,
            rejudge_at       timestamptz,
            rejudge_trigger  text        CHECK (rejudge_trigger IS NULL OR rejudge_trigger IN ({_TRIGGERS}))
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_line_state_ruling_obj ON line_state_ruling (object_key, service_date, ruled_at DESC)"
    )
    _raw(
        "COMMENT ON TABLE line_state_ruling IS '状态裁定(模型对线 / 簇 / 板块状态的最终改写 · 写方 record_line_ruling 的 state 项 · "
        "读方唯一入口 desk_floors.object_state · 规则 judge.machine_initial_model_final)'"
    )
    for col, text in (
        ("object_key", "对象键 reason:<词> / cluster:<簇码> / board:<板块名>"),
        ("trade_date", "裁定人看的是哪一天的读数(研判场 = 数据日 · 作战台 = 当天)"),
        ("service_date", "生效的交易日"),
        ("state", "裁定的状态 normal / pending_split / distribution / reaccumulate"),
        (
            "ruled_by",
            "裁定人(source_task:mainline_review / endgame_plan_am / endgame_plan / adhoc)",
        ),
        (
            "evidence",
            "核过的当下读数(≥2 条 · 本对象的读数 · [{key, cited, truth, as_of, ok, obj, stance}])",
        ),
        ("machine_state", "裁定那一刻的机器初判原值(次日记分并排)"),
        ("machine_basis", "裁定那一刻的机器初判依据"),
        ("valid_until", "有效到 = 服务日次日 00:00 北京(当晚复盘)· 再改 / 重判触发更早"),
        ("invalid_reason", "失效原因 superseded / review / rejudge_trigger / withdrawn"),
        ("rejudge_due", "碰到重判触发 ⇒ true(同时失效 · 机器初判接手 · 事件流叫醒重判)"),
    ):
        _c("line_state_ruling", col, text)

    # ── object_role_ruling:龙头与角色改写 ──────────────────────────────────────────────────────
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS object_role_ruling (
            id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            object_key       text        NOT NULL,
            object_kind      text        NOT NULL CHECK (object_kind IN ('reason', 'cluster', 'board')),
            code             text        NOT NULL,
            trade_date       date        NOT NULL,
            service_date     date        NOT NULL,
            role             text        NOT NULL CHECK (role IN ({_POOL_ROLES})),
            ruled_by         text        NOT NULL,
            ruled_at         timestamptz NOT NULL DEFAULT now(),
            evidence         jsonb       NOT NULL,
            falsifier        text        NOT NULL,
            machine_role     text,
            valid_until      timestamptz NOT NULL,
            invalidated_at   timestamptz,
            invalid_reason   text        CHECK (invalid_reason IS NULL OR invalid_reason IN ({_INVALID})),
            rejudge_due      boolean     NOT NULL DEFAULT false,
            rejudge_at       timestamptz,
            rejudge_trigger  text        CHECK (rejudge_trigger IS NULL OR rejudge_trigger IN ({_TRIGGERS}))
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_object_role_ruling_obj ON object_role_ruling (object_key, service_date, code)"
    )
    _raw(
        "COMMENT ON TABLE object_role_ruling IS '龙头与角色改写(record_line_ruling 的 role 项 · 成员表 role_basis=model · 机器不悄悄改回)'"
    )

    # ── object_rejudge_facts:重判触发的事实行 ────────────────────────────────────────────────────
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS object_rejudge_facts (
            id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            trade_date   date        NOT NULL,
            object_key   text        NOT NULL,
            trigger      text        NOT NULL CHECK (trigger IN ({_TRIGGERS})),
            ruling_kind  text        NOT NULL CHECK (ruling_kind IN ('state', 'home', 'role')),
            ruling_id    bigint      NOT NULL,
            code         text,
            fact_at      timestamptz NOT NULL,
            detail       jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            created_at   timestamptz NOT NULL DEFAULT now(),
            UNIQUE (trade_date, ruling_kind, ruling_id, trigger)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_object_rejudge_facts_day ON object_rejudge_facts (trade_date, created_at)"
    )
    _raw(
        "COMMENT ON TABLE object_rejudge_facts IS '重判触发事实(REJUDGE_TRIGGERS 闭集 · 一条裁定一种触发一行 · 事件流据此发 WAKE state_rejudge · 写方 line_state_ruling.scan_rejudge_triggers)'"
    )

    # ── 题材簇四张 ─────────────────────────────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS theme_cluster_proposal_daily (
            trade_date     date        NOT NULL,
            proposal_code  text        NOT NULL,
            name           text        NOT NULL,
            member_lines   text[]      NOT NULL,
            n_codes        integer     NOT NULL,
            cooccur        numeric,
            overlap        numeric,
            corr20         numeric,
            pairs          jsonb       NOT NULL DEFAULT '[]'::jsonb,
            thresholds     jsonb       NOT NULL DEFAULT '{}'::jsonb,
            built_at       timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, proposal_code)
        )
        """
    )
    _raw(
        "COMMENT ON TABLE theme_cluster_proposal_daily IS '机器每晚的题材簇提议(0-LLM · 作业 cluster_proposals · 三样依据并排:原因词共现 · 成员重合度 · 近 20 日同涨跌)· 研判场逐个认'"
    )
    for col, text in (
        (
            "proposal_code",
            "提议码 P<YYYYMMDD>-<n>(认下后沿用为簇码的来历 · theme_cluster.proposal_code)",
        ),
        ("member_lines", "提议并成一簇的原因词线键"),
        (
            "cooccur",
            "原因词共现:成员线两两里同一只票同一天带两个原因词的票数 ÷ 较小一条线成员数(取各对最小值)",
        ),
        ("overlap", "成员重合度:两两成员 Jaccard 的最小值(近 MEMBER_LOOKBACK_TD 日成员面)"),
        ("corr20", "近 20 日同涨跌:两两成员篮子日收益相关的最小值"),
        ("pairs", "每对线的三样值 [{a, b, cooccur, overlap, corr20, n20}]"),
        ("thresholds", "当晚用的三样门槛(rolling_thresholds 现值与口径)"),
    ):
        _c("theme_cluster_proposal_daily", col, text)

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS theme_cluster (
            cluster_code      text        PRIMARY KEY,
            name              text        NOT NULL,
            member_lines      text[]      NOT NULL,
            ruled_by          text        NOT NULL,
            first_ruled_on    date        NOT NULL,
            ruled_on          date        NOT NULL,
            valid_until       date        NOT NULL,
            proposal_code     text,
            proposal_snapshot jsonb       NOT NULL DEFAULT '{}'::jsonb,
            evidence          jsonb       NOT NULL DEFAULT '[]'::jsonb,
            invalidated_at    timestamptz,
            invalid_reason    text        CHECK (invalid_reason IS NULL OR invalid_reason IN ('rejected', 'split_empty', 'merged')),
            created_at        timestamptz NOT NULL DEFAULT now(),
            updated_at        timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    _raw(
        "COMMENT ON TABLE theme_cluster IS '认下的题材簇(record_cluster_ruling · 有效到 = 认定日〔服务日〕起第 3 个交易日收盘 · 过期没人再认 ⇒ 失效、成员线各自为对象)'"
    )
    for col, text in (
        ("cluster_code", "簇码 C<YYYYMMDD>-<n>(对象键 cluster:<簇码> · 改名不换码)"),
        ("ruled_on", "最近一次认定(merge 或再认)的服务日"),
        ("valid_until", "最后一个有效的交易日(当天收盘止 · 认定日起第 CLUSTER_VALID_TD 个交易日)"),
        ("proposal_snapshot", "认定那一刻的机器提议原值(三样依据 · 次日记分并排)"),
        (
            "invalid_reason",
            "提前失效:rejected 不认 · split_empty 拆光 · merged 并进别的簇(过期不写这一列:valid_until 已表达)",
        ),
    ):
        _c("theme_cluster", col, text)

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS theme_cluster_ruling_log (
            id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            service_date  date        NOT NULL,
            task_id       text        NOT NULL,
            op            text        NOT NULL CHECK (op IN ('merge', 'split', 'rename', 'reject', 'pool_add', 'pool_remove')),
            cluster_code  text,
            payload       jsonb       NOT NULL,
            evidence      jsonb       NOT NULL,
            result        jsonb       NOT NULL DEFAULT '{}'::jsonb,
            created_at    timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_theme_cluster_ruling_log ON theme_cluster_ruling_log (service_date, cluster_code)"
    )
    _raw(
        "COMMENT ON TABLE theme_cluster_ruling_log IS '每次簇认定 / 增删核心池的留痕(op · 入参 · 核过的读数 · 结果)'"
    )

    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS theme_cluster_pool (
            cluster_code  text        NOT NULL,
            code          text        NOT NULL,
            role          text        NOT NULL CHECK (role IN ({_POOL_ROLES})),
            source        text        NOT NULL CHECK (source IN ('machine', 'model')),
            trade_date    date        NOT NULL,
            basis         jsonb       NOT NULL DEFAULT '{{}}'::jsonb,
            evidence      jsonb,
            removed       boolean     NOT NULL DEFAULT false,
            removed_by    text,
            removed_at    timestamptz,
            updated_at    timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (cluster_code, code)
        )
        """
    )
    _raw(
        "COMMENT ON TABLE theme_cluster_pool IS '题材簇核心池(五种角色 · 机器初归 = 簇内涨停原因成员 ∪ 所属板块当天涨幅靠前 / 与簇龙头近 20 日同涨跌最紧的若干只 · 模型 pool_add / pool_remove · 模型删掉的机器不再加回)'"
    )
    for col, text in (
        (
            "role",
            "池内角色 leader 龙头 · front 前排 · core 中军 · elastic 弹性 · catch_up 补涨候选",
        ),
        ("source", "machine 机器初归 / model 模型增"),
        ("trade_date", "机器初归那个数据日 / 模型增删的服务日"),
        ("basis", "机器为什么收它:{why: reason_member | board_top | corr_leader, values}"),
        ("removed", "模型 pool_remove 删掉(行留着 · 机器重算不再加回)"),
    ):
        _c("theme_cluster_pool", col, text)

    # ── seesaw_pairs_daily ─────────────────────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS seesaw_pairs_daily (
            trade_date  date        NOT NULL,
            a_key       text        NOT NULL,
            b_key       text        NOT NULL,
            a_name      text,
            b_name      text,
            direction   text        NOT NULL CHECK (direction IN ('opposite', 'together')),
            corr20      numeric,
            corr120     numeric,
            gap         numeric,
            n20         integer     NOT NULL,
            n120        integer     NOT NULL,
            rank        integer     NOT NULL,
            built_at    timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, a_key, b_key)
        )
        """
    )
    _raw(
        "COMMENT ON TABLE seesaw_pairs_daily IS '跷跷板对(0-LLM · 作业 seesaw_pairs · 板块 / 簇两两近 20 日与近 120 日日收益相关 · 反向最明显几对 opposite · 同向最紧几组 together · 两窗并排 · 不合成结论)'"
    )
    for col, text in (
        ("a_key", "对象键 board:<板块名> / cluster:<簇码>(a < b 字典序)"),
        ("direction", "按短窗排进哪一类:opposite 反向最明显 / together 同向最紧"),
        ("corr20", "近 20 个交易日日收益相关"),
        ("corr120", "近 120 个交易日日收益相关"),
        ("gap", "两窗差 corr20 − corr120"),
        ("rank", "在本类里按短窗的名次(1 起)"),
    ):
        _c("seesaw_pairs_daily", col, text)

    # ── rolling_threshold_daily ────────────────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS rolling_threshold_daily (
            key            text        NOT NULL,
            calc_date      date        NOT NULL,
            bucket         text        NOT NULL DEFAULT '',
            value          numeric,
            pctile         numeric     NOT NULL,
            short_value    numeric,
            long_value     numeric,
            n_short        integer     NOT NULL,
            n_long         integer     NOT NULL,
            basis          text        NOT NULL CHECK (basis IN ('short', 'long', 'default')),
            default_value  numeric,
            method         jsonb       NOT NULL DEFAULT '{}'::jsonb,
            built_at       timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (key, calc_date, bucket)
        )
        """
    )
    _raw(
        "COMMENT ON TABLE rolling_threshold_daily IS '滚动门槛现值(0-LLM · 作业 rolling_thresholds · 键登记在 src/analytics/rolling_thresholds.REGISTRY · 短窗 20 日 / 长窗 120 日 · 样本不足退回长窗、再不足退回默认值 · 程序底线不进这张表)'"
    )
    for col, text in (
        ("bucket", "时刻分桶(HH:MM · 按同一时刻比的键 · 其余空串)"),
        ("value", "生效的门槛值(basis 那一窗的分位)"),
        ("pctile", "取的分位(0~1)"),
        ("short_value", "短窗(20 个交易日)分位值"),
        ("long_value", "长窗(120 个交易日)分位值"),
        ("basis", "value 取自哪一窗:short / long / default(样本都不足)"),
    ):
        _c("rolling_threshold_daily", col, text)


def downgrade() -> None:
    for tbl in (
        "rolling_threshold_daily",
        "seesaw_pairs_daily",
        "theme_cluster_pool",
        "theme_cluster_ruling_log",
        "theme_cluster",
        "theme_cluster_proposal_daily",
        "object_rejudge_facts",
        "object_role_ruling",
        "line_state_ruling",
    ):
        op.execute(f"DROP TABLE IF EXISTS {tbl}")
    op.execute(
        """
        ALTER TABLE stock_line_ruling
          DROP COLUMN IF EXISTS service_date, DROP COLUMN IF EXISTS readings, DROP COLUMN IF EXISTS valid_until,
          DROP COLUMN IF EXISTS invalidated_at, DROP COLUMN IF EXISTS invalid_reason, DROP COLUMN IF EXISTS rejudge_due,
          DROP COLUMN IF EXISTS rejudge_at, DROP COLUMN IF EXISTS rejudge_trigger
        """
    )
    # 收回放宽的 CHECK:新值的行先改回旧闭集里最近的值
    op.execute(
        "UPDATE line_member_tick SET role = 'follower' WHERE role IN ('elastic', 'catch_up')"
    )
    op.execute(
        "UPDATE line_member_tick SET role_basis = 'machine' WHERE role_basis IN ('model', 'pool')"
    )
    op.execute(
        "UPDATE line_member_tick SET surface_reason = 'line' WHERE surface_reason IN ('board', 'cluster_pool')"
    )
    for col, old in (
        ("role", "role IN ('leader', 'front', 'core', 'follower', 'unknown')"),
        ("role_basis", "role_basis IS NULL OR role_basis IN ('night', 'machine')"),
        ("surface_reason", "surface_reason IN ('line', 'holding', 'named')"),
    ):
        op.execute(
            f"ALTER TABLE line_member_tick DROP CONSTRAINT IF EXISTS line_member_tick_{col}_check"
        )
        op.execute(
            f"ALTER TABLE line_member_tick ADD CONSTRAINT line_member_tick_{col}_check CHECK ({old})"
        )
    op.execute(
        """
        ALTER TABLE line_member_tick
          DROP COLUMN IF EXISTS form_no_new_low, DROP COLUMN IF EXISTS cluster_key, DROP COLUMN IF EXISTS board_keys,
          DROP COLUMN IF EXISTS home_ruling_id, DROP COLUMN IF EXISTS home_rejudge_due
        """
    )
    op.execute("DROP INDEX IF EXISTS ix_line_tick_5min_kind")
    op.execute("DELETE FROM line_tick_5min WHERE object_kind <> 'reason'")
    op.execute(
        """
        ALTER TABLE line_tick_5min
          DROP COLUMN IF EXISTS object_kind, DROP COLUMN IF EXISTS machine_state, DROP COLUMN IF EXISTS machine_basis,
          DROP COLUMN IF EXISTS state, DROP COLUMN IF EXISTS state_source, DROP COLUMN IF EXISTS state_ruling_id,
          DROP COLUMN IF EXISTS established_at, DROP COLUMN IF EXISTS members_empty, DROP COLUMN IF EXISTS max_board,
          DROP COLUMN IF EXISTS prev_max_board, DROP COLUMN IF EXISTS sealed_share, DROP COLUMN IF EXISTS amount_yi,
          DROP COLUMN IF EXISTS peak10_ratio, DROP COLUMN IF EXISTS member_absorb_share,
          DROP COLUMN IF EXISTS member_no_new_low_share, DROP COLUMN IF EXISTS member_pullback_median,
          DROP COLUMN IF EXISTS catalyst_level, DROP COLUMN IF EXISTS catalyst_fresh, DROP COLUMN IF EXISTS catalyst_date,
          DROP COLUMN IF EXISTS ladder, DROP COLUMN IF EXISTS ladder_shape, DROP COLUMN IF EXISTS leader_price,
          DROP COLUMN IF EXISTS front_vs_core_pp, DROP COLUMN IF EXISTS board_up_share, DROP COLUMN IF EXISTS seesaw_spread
        """
    )
