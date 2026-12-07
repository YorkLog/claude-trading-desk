"""0348 · expand:打法表版本 · 逐行结算 · 登记条件 · 主动出手答法 · 隔夜事实清单 · 落对象 · 用户提示 · (略)· 放过账加被拦(派工单 D · DEC-341 · 2026-11-27)

## 为什么

整体修复派工单 D(打法表 · 主动出手 · 登记条件 · 落对象 · 用户提示 · W0-SPEC §2 K6 + K5 写口侧 + K9 写口侧)要落表的东西:

| 表 / 列 | 装什么 | 规则键 |
|---|---|---|
| `playbook_versions` | 打法表每一版留底(计划日 · 版本号 · 谁 · 何时 · 整块 · 改了哪几行 · 所引读数核对行 · 与前一天逐字相同的行 · 无夜版标记 · 次日对账的路径预案结算)· 当前版 = 这一天版本号最大的那一行 | `playbook.table` · `playbook.path_plan` |
| `playbook_row_settlement` | 打法表逐行的对错(每版每行一条:三本账开不开 · 偏好的票型 · 优先 / 回避的买法 · 买在哪一刻 · 持有风格 · 路径预案 · 换表条件)· 只作读数 | `playbook.table` |
| `desk_conditions` | 执行官登记的条件(对象 · 读数键 · 比较 · 值 · 有效到几点 · 成立后要答什么 · 原话)· 机器每分钟盯 · 成立写一行必答事件 | `desk.registered_conditions` |
| `desk_initiative_answers` | 主动出手时点的答法(交易日 · 场次 · 时点 · 三本账各一条 · 重答留上一版)| `desk.initiative_points` |
| `overnight_fact_list` | 哨兵预核包的隔夜事实清单(昨收之后新出的硬事实 · 收件箱政策 / 快讯急件 · 稳定的 fact_ref · 机器按标题的初判)| `sentinel.catalyst_disposal` |
| `catalyst_disposals` | 每条隔夜事实落到四选一(进候选池 / 点名盯盘 / 映射到板块或簇 / 不做)+ 三格(级别 · 新鲜度 · 正负面)· 竞价后机器补「资金确认没有」· 盘中执行官改正负面留痕 | `sentinel.catalyst_disposal` · `book.event` |
| `user_hints` | 用户盘中点名的板块 / 票(对象 · 原话 · 时刻)· 不是买单 | `hint.user_as_input` |
| `fact_disputes` | 模型指出「这个数取错了」(哪个对象 · 哪个键 · 机器给的值 · 模型认为的值与出处)· 不改数 · 进日报 | `judge.machine_initial_model_final` |
| `desk_pass_ledger` 三列 + `kind` 放宽 | `buy_if`(举证对等:哪条读数变了就买)· `blocked_by`(试算被闸拦而没发指令的闸键)· `condition_id`(自动登记的条件)· `kind` 加 `blocked` | `desk.pass_must_record` · `gates.rejections_logged` |

## expand-only(铁律 35)

只建新表 · 只加列 · 只放宽 CHECK;不碰视图。downgrade:放过账 `blocked` 的行改回 `explained`(理由与闸键原样留在行里)→ 收回 CHECK → 删三列 → 删八张新表。

## 部署

迁移 → 重启调度器(新作业 `desk_conditions_watch` 交易时段每分钟 · `catalyst_money_confirm` 交易日 09:27)→ MCP 重启(签名变了的工具见回执)。
主会话并入时把 `down_revision` 改接集成分支的链头(本工作树里接 `0350`:开工时 `alembic heads` = 0350 · 接 0346 会成两个头,`upgrade head` 跑不通)。

Revision ID: 0348
Revises: 0350
Create Date: 2026-11-27
"""

from __future__ import annotations

from alembic import op

revision = "0348"
down_revision = "0347"
branch_labels = None
depends_on = None

_BOOKS = "('trend','contra','event')"
_TARGETS = "('stock','line','cluster','board')"


def _safe(txt: str) -> str:
    """注释文字里的半角冒号换全角(半角冒号后跟字会被当成绑定参数)."""
    return txt.replace(":", "：")


def _comments(table: str, cols: dict[str, str]) -> None:
    for col, txt in cols.items():
        op.execute(f"COMMENT ON COLUMN {table}.{col} IS '{_safe(txt)}'")


def upgrade() -> None:
    # ── ① 打法表版本(每一版一行)──
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS playbook_versions (
            plan_date date NOT NULL,
            version integer NOT NULL CHECK (version >= 1),
            kind text NOT NULL CHECK (kind IN ('night','revise','still_holds','desk_base','catalyst_merge')),
            written_by text NOT NULL,
            written_at timestamptz NOT NULL DEFAULT now(),
            body jsonb NOT NULL,
            changed_rows text[] NOT NULL DEFAULT '{}'::text[],
            changes jsonb NOT NULL DEFAULT '[]'::jsonb,
            cited jsonb NOT NULL DEFAULT '[]'::jsonb,
            rows_same_as_prev text[] NOT NULL DEFAULT '{}'::text[],
            prev_plan_date date,
            no_night_version boolean NOT NULL DEFAULT false,
            still_holds_reading jsonb,
            note text,
            settlement jsonb,
            settled_at timestamptz,
            PRIMARY KEY (plan_date, version)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE playbook_versions IS "
        "'打法表每一版留底(派工单 D · DEC-341 · 规则 playbook.table · playbook.path_plan)· 当前版 = 这一天 version 最大的一行 · "
        "写方 src/db/playbook.py(研判场 record_battle_plan(playbook) · 哨兵 / 执行官 desk_act(revise_playbook) · 哨兵落对象并池)· "
        "读方 query_battle_plan().playbook · 晨间底图卡 · 夜里结算'"
    )
    _comments(
        "playbook_versions",
        {
            "plan_date": "这张打法表服务的交易日",
            "version": "第几版(研判场夜里写的是 1 · 之后每改一次 +1 · 复核不改也 +1)",
            "kind": "night 研判场夜版 · revise 修表 · still_holds 复核不改 · desk_base 执行官自写简版(无夜版)· catalyst_merge 哨兵落对象并进候选池",
            "written_by": "写这一版的任务(mainline_review · overnight_sentinel · endgame_plan_am · endgame_plan)",
            "body": "这一版的整张表(打法表块原样 · 机器补 version · written_by · written_at · rows_same_as_prev · no_night_version)",
            "changed_rows": "这一版改了哪几行(行键 · 如 books.contra · paths[0] · pools.event)· 夜版 = 全部行",
            "changes": "修表入参原样(每条 path · new · reading)",
            "cited": "所引读数核对行 [{row, key, cited, truth, as_of, diff, ok}]",
            "rows_same_as_prev": "与前一个服务日最后一版逐字相同的行(机器标 · 不拒)",
            "prev_plan_date": "比对的前一个服务日",
            "no_night_version": "执行官自写简版时为真(夜链没跑 · 无夜版)",
            "still_holds_reading": "复核不改时说明为什么还成立的那条读数",
            "settlement": "夜里对账:各路径预案与换表条件 成立 / 不成立 / 判不出 · 命中主情形还是哪个备选 · 各条几点成立 · 判不出写缺什么(只出读数)",
            "settled_at": "对账时刻",
        },
    )

    # ── ② 打法表逐行结算 ──
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS playbook_row_settlement (
            plan_date date NOT NULL,
            version integer NOT NULL,
            row_id text NOT NULL,
            row_kind text NOT NULL CHECK (row_kind IN
                ('market','book','stock_type','entry_prefer','entry_avoid','when_to_buy','hold_style','path','pool','switch')),
            claim jsonb NOT NULL,
            verdict text NOT NULL CHECK (verdict IN ('right','wrong','unknown','not_scored')),
            why text,
            basis jsonb NOT NULL DEFAULT '{}'::jsonb,
            method text NOT NULL,
            settled_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (plan_date, version, row_id)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE playbook_row_settlement IS "
        "'打法表逐行的对错(派工单 D 补 4 · 规则 playbook.table)· 每版每行一条 · 判法写在 method · 只作读数(不改任何闸与档位)· "
        "写方 src/fetch/night_settlement.py(交易日 20：25 同一作业)· 读方 记分卡与日报(包 E2)· playbook.row_settlements'"
    )
    _comments(
        "playbook_row_settlement",
        {
            "row_id": "行键(books.trend · stock_type · prefer_entries[0] · when_to_buy · hold_style · paths[1] · switch_if[0] …)",
            "row_kind": "行的种类(决定判法)",
            "claim": "这一行说了什么(原样)",
            "verdict": "right 对 · wrong 错 · unknown 判不出(why 写缺什么)· not_scored 这一行不是预判(如三条读数 · 候选池)",
            "basis": "判它用到的读数",
            "method": "判法(常量名与口径一句)",
        },
    )

    # ── ③ 执行官登记的条件 ──
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS desk_conditions (
            id bigserial PRIMARY KEY,
            trade_date date NOT NULL,
            session text NOT NULL CHECK (session IN ('am','pm')),
            task_id text NOT NULL,
            source text NOT NULL CHECK (source IN ('register','initiative','pass')),
            source_ref text,
            target_kind text NOT NULL CHECK (target_kind IN {_TARGETS}),
            target_key text NOT NULL,
            metric text NOT NULL,
            op text NOT NULL CHECK (op IN ('>=','<=','>','<','==','!=')),
            value jsonb NOT NULL,
            cond jsonb NOT NULL,
            valid_until timestamptz NOT NULL,
            on_met text NOT NULL,
            words text NOT NULL,
            status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','met','expired','cancelled')),
            created_at timestamptz NOT NULL DEFAULT now(),
            checked_tick_ts timestamptz,
            met_at timestamptz,
            met_tick_ts timestamptz,
            met_value jsonb,
            event_id bigint,
            closed_at timestamptz,
            cancel_why text,
            cancelled_by text
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_desk_conditions_day ON desk_conditions (trade_date, status)"
    )
    op.execute(
        "COMMENT ON TABLE desk_conditions IS "
        "'执行官登记的条件(派工单 D · DEC-341 · 规则 desk.registered_conditions)· 写方 desk_act(register_condition / initiative_answer 等的条件 / "
        "pass 的 buy_if)· 盯方 src/fetch/desk_conditions_watch.py(交易时段每分钟 · 0-LLM · 只读线表 / 成员表最新一拍)· "
        "成立 ⇒ intraday_analysis 一行 task_id=desk_conditions 必答事件 · 不设条数上限 · 成立只是叫醒'"
    )
    _comments(
        "desk_conditions",
        {
            "session": "哪一场登记的(am 上午场 · pm 下午场)",
            "source": "register 执行官直接登记 · initiative 主动出手时点 act=wait 自动登记 · pass 放过时的 buy_if 自动登记",
            "source_ref": "来源记录(主动出手答法 id · 放过账 id)",
            "target_kind": "对象种类(stock 票 · line 原因词线 · cluster 题材簇 · board 板块)",
            "target_key": "对象键(6 位代码 · reason：<词> · cluster：<簇码> · board：<板块名>)",
            "metric": "读数字典的键(盘中每拍有数 · 与条件句同一个判定)",
            "value": "比较的值(按键的单位解析)",
            "cond": "编好的条件结构(text · key · op · value · unit · table · column)",
            "valid_until": "有效到几点(北京)· 过了没成立 ⇒ expired",
            "on_met": "成立后要答什么(一句)",
            "words": "执行官当时那句话(成立时原样带回)",
            "status": "active 盯着 · met 成立 · expired 过期 · cancelled 撤销",
            "checked_tick_ts": "最近一次判过的那一拍",
            "met_tick_ts": "成立的那一拍",
            "met_value": "成立那一拍的值",
            "event_id": "成立事件行 intraday_analysis.id",
        },
    )

    # ── ④ 主动出手时点的答法 ──
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS desk_initiative_answers (
            id bigserial PRIMARY KEY,
            trade_date date NOT NULL,
            session text NOT NULL CHECK (session IN ('am','pm')),
            point text NOT NULL,
            task_id text NOT NULL,
            picks jsonb NOT NULL,
            answered_at timestamptz NOT NULL DEFAULT now(),
            revision integer NOT NULL DEFAULT 1,
            history jsonb NOT NULL DEFAULT '[]'::jsonb,
            condition_ids bigint[] NOT NULL DEFAULT '{}'::bigint[],
            UNIQUE (trade_date, session, point)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE desk_initiative_answers IS "
        "'主动出手时点的答法(派工单 D · DEC-341 · 规则 desk.initiative_points)· 三本账各一条(哪只 · 为什么 · 买还是等 · 用哪一档 · 等的条件)· "
        "同一场同一时点重答 = 更新并把上一版推进 history · 写方 desk_act(initiative_answer)· 读方 事件流(包 B2)· 记分(包 E2)'"
    )
    _comments(
        "desk_initiative_answers",
        {
            "point": "时点 HH：MM(desk_initiative.INITIATIVE_POINTS 之一)",
            "picks": "三本账各一条 [{book, code|null, why, act, conviction?, missing_reading?, condition?}]",
            "revision": "第几次答(重答 +1)",
            "history": "之前各版的 picks 与时刻",
            "condition_ids": "这一次答法自动登记的条件 id",
        },
    )

    # ── ⑤ 隔夜事实清单(哨兵预核包)──
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS overnight_fact_list (
            trade_date date NOT NULL,
            fact_ref text NOT NULL,
            source text NOT NULL CHECK (source IN ('hard_facts','event_inbox','cls_telegraph')),
            source_id bigint NOT NULL,
            code text,
            title text NOT NULL,
            summary text NOT NULL,
            polarity_hint text NOT NULL CHECK (polarity_hint IN ('maybe_positive','maybe_negative','unclear')),
            hint_basis text,
            event_at timestamptz,
            listed_at timestamptz NOT NULL DEFAULT now(),
            payload jsonb NOT NULL DEFAULT '{}'::jsonb,
            PRIMARY KEY (trade_date, fact_ref)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE overnight_fact_list IS "
        "'哨兵预核包的隔夜事实清单(派工单 D 组 D7 · 规则 sentinel.catalyst_disposal)· 昨收之后新出的硬事实(持仓 ∪ 盯盘面 ∪ 打法表候选池里的票)"
        "∪ 事件收件箱昨收之后的政策 / 快讯急件 ∪ 昨收之后点到这些票的财联社快讯 · 一条一个稳定的 fact_ref(hf：<硬事实 id> · inbox：<事件 id> · cls：<快讯 id>)· "
        "polarity_hint 只是机器按标题的初判 · 写方 src/fetch/readiness_sentinel_job.py(06：57 全量 + 增量)· 读方 哨兵 · catalyst_disposals 核条数'"
    )

    # ── ⑥ 落对象 ──
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS catalyst_disposals (
            id bigserial PRIMARY KEY,
            trade_date date NOT NULL,
            task_id text NOT NULL,
            fact_ref text NOT NULL,
            extra boolean NOT NULL DEFAULT false,
            level text NOT NULL CHECK (level IN ('macro','industry','company')),
            freshness text NOT NULL CHECK (freshness IN ('first','reconfirm')),
            polarity text NOT NULL CHECK (polarity IN ('positive','negative','neutral')),
            disposal text NOT NULL CHECK (disposal IN ('pool','watch','map','skip')),
            book text CHECK (book IS NULL OR book IN {_BOOKS}),
            target_kind text CHECK (target_kind IS NULL OR target_kind IN {_TARGETS}),
            target_key text,
            codes text[] NOT NULL DEFAULT '{{}}'::text[],
            why text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            history jsonb NOT NULL DEFAULT '[]'::jsonb,
            polarity_log jsonb NOT NULL DEFAULT '[]'::jsonb,
            playbook_version integer,
            confirmed_by_money jsonb,
            confirmed_at timestamptz,
            UNIQUE (trade_date, fact_ref),
            CHECK (disposal <> 'pool' OR (book IS NOT NULL AND target_key IS NOT NULL)),
            CHECK (disposal <> 'map' OR target_key IS NOT NULL),
            CHECK ((target_kind IS NULL) = (target_key IS NULL))
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE catalyst_disposals IS "
        "'每条隔夜事实落到对象(派工单 D 组 D7 · 规则 sentinel.catalyst_disposal · book.event)· 写方 desk_act(catalyst_dispose · 哨兵)· "
        "盘中执行官改正负面 desk_act(catalyst_polarity)留痕在 polarity_log · 竞价后作业 catalyst_money_confirm 补 confirmed_by_money · "
        "读方 query_battle_plan().catalyst_disposals · 晨间底图卡【落对象】· 写口闸核对器 catalyst'"
    )
    _comments(
        "catalyst_disposals",
        {
            "fact_ref": "清单里那条事实的稳定键(overnight_fact_list.fact_ref)· 清单外哨兵自己搜到的照收",
            "extra": "fact_ref 不在当天清单里(哨兵自己搜到的)",
            "level": "级别 macro 宏观 · industry 产业 · company 公司",
            "freshness": "新鲜度 first 首次 · reconfirm 再确认",
            "polarity": "正负面(哨兵读正文后裁 · 执行官盘中可改 · 改动留痕 polarity_log)",
            "disposal": "四选一 pool 进候选池 · watch 点名盯盘 · map 映射到板块或簇 · skip 不做",
            "book": "pool 进哪本账(trend · contra · event)",
            "target_kind": "对象种类(stock · line · cluster · board)",
            "target_key": "对象键",
            "codes": "指向的票(可空)",
            "history": "同一条事实重写时之前各版",
            "polarity_log": "正负面改写记录 [{at, by, from, to, why}]",
            "playbook_version": "pool 并进打法表候选池的那一版",
            "confirmed_by_money": "竞价后机器补:指向的票竞价涨幅与竞价额 ÷ 昨日成交额 · 判没判资金确认(判据常量见 catalyst_disposals 模块头)",
            "confirmed_at": "补这一格的时刻",
        },
    )

    # ── ⑦ 用户提示 ──
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS user_hints (
            id bigserial PRIMARY KEY,
            trade_date date NOT NULL,
            at_hm text NOT NULL,
            task_id text NOT NULL,
            target_kind text NOT NULL CHECK (target_kind IN {_TARGETS}),
            target_key text NOT NULL,
            words text NOT NULL,
            recorded_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_user_hints_day ON user_hints (trade_date)")
    op.execute(
        "COMMENT ON TABLE user_hints IS "
        "'用户盘中点名的板块 / 票(派工单 D 组 D8 · 规则 hint.user_as_input)· 不落买单 · 不是坚持(user_insist 是买入侧的事)· "
        "写方 desk_act(user_hint · 执行官记)· 读方 盯盘面 · 主动出手材料 · 写口闸核对器 user_hint · 记分'"
    )
    _comments(
        "user_hints",
        {
            "at_hm": "他说的时刻 HH：MM(北京)",
            "words": "他的原话",
            "task_id": "记的人(作战台哪一场)",
        },
    )

    # ── ⑧ 「这个数取错了」──
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS fact_disputes (
            id bigserial PRIMARY KEY,
            trade_date date NOT NULL,
            task_id text NOT NULL,
            object_kind text NOT NULL CHECK (object_kind IN ('account','market','line','stock','cluster','board')),
            object_key text NOT NULL,
            reading_key text NOT NULL,
            machine_value jsonb,
            model_value jsonb,
            source text NOT NULL,
            note text,
            created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_fact_disputes_day ON fact_disputes (trade_date)")
    op.execute(
        "COMMENT ON TABLE fact_disputes IS "
        "'模型指出「这个数取错了」的登记(派工单 D 补 3 · 柱 0 · 规则 judge.machine_initial_model_final)· 模型不改事实,只登记 · "
        "写方 desk_act(fact_dispute)· 读方 日报 · fact_disputes.of_day'"
    )

    # ── ⑨ 放过账:举证对等 · 被拦 ──
    op.execute("ALTER TABLE desk_pass_ledger ADD COLUMN IF NOT EXISTS buy_if jsonb")
    op.execute("ALTER TABLE desk_pass_ledger ADD COLUMN IF NOT EXISTS blocked_by text")
    op.execute("ALTER TABLE desk_pass_ledger ADD COLUMN IF NOT EXISTS condition_id bigint")
    op.execute("ALTER TABLE desk_pass_ledger DROP CONSTRAINT IF EXISTS ck_desk_pass_kind")
    op.execute(
        "ALTER TABLE desk_pass_ledger ADD CONSTRAINT ck_desk_pass_kind "
        "CHECK (kind IN ('explained', 'unexplained', 'blocked'))"
    )
    _comments(
        "desk_pass_ledger",
        {
            "buy_if": "举证对等(规则 desk.pass_must_record):放过买得到的买点时写的「哪条读数变了就买」{metric, op, value, valid_until?}",
            "blocked_by": "试算被快核 / 写口闸拦了而没发指令 ⇒ 闸的键(kind=blocked · 规则 gates.rejections_logged)",
            "condition_id": "buy_if 自动登记的条件 desk_conditions.id",
        },
    )


def downgrade() -> None:
    op.execute("UPDATE desk_pass_ledger SET kind = 'explained' WHERE kind = 'blocked'")
    op.execute("ALTER TABLE desk_pass_ledger DROP CONSTRAINT IF EXISTS ck_desk_pass_kind")
    op.execute(
        "ALTER TABLE desk_pass_ledger ADD CONSTRAINT ck_desk_pass_kind "
        "CHECK (kind IN ('explained', 'unexplained'))"
    )
    for col in ("condition_id", "blocked_by", "buy_if"):
        op.execute(f"ALTER TABLE desk_pass_ledger DROP COLUMN IF EXISTS {col}")
    for t in (
        "fact_disputes",
        "user_hints",
        "catalyst_disposals",
        "overnight_fact_list",
        "desk_initiative_answers",
        "desk_conditions",
        "playbook_row_settlement",
        "playbook_versions",
    ):
        op.execute(f"DROP TABLE IF EXISTS {t}")
