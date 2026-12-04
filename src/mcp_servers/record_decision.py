"""record-decision-mcp · DEC-065 决策档案写入 MCP Server(2026-05-10 Step 2 ship)

钦定真核(防回归铁律 11):
- DEC-065 钦定 system_redesign_2026_05_09 · Cowork-Native 架构
- master_plan_v2.md 第 16.1 节 钦定 record_decision = stdio MCP(系统侧 · 跟既有 11 同款)
- master_plan_v2.md 第 18.2.2 节 钦定 pydantic 5 道闸门
- output_contract_zod_schema_2026_05_09.md 第 8 节 RecordDecisionInputSchema(P0-1 ship 真权威)

5 道闸门(P0-1 schema 第 8 节钦定):
- 闸门 1 反偷懒五件套**内容门**(🔴 口径变更日期 2026-10-14 · DEC-287 E-2 · 原数量格「3-5 条 / ≥50 字 / 四类 / training_data_pct」退役)
  · confidence(1-10)+ reasons(≥1 条 · **每条带来源标签** `[MCP:…]` / `[PG:…]` / `[KB:…]` / `[HIST:…]` / `[WebSearch…]`)
  + falsification(≥1 句)∨ verdict_falsifier(结构化 · 机器可判)+ citations(≥1 条 · A1 真伪核保留)· training_data_pct 可选忽略
- 闸门 2 数据源分级 · data_source enum(mcp_real / llm_generated / manual)
- 闸门 3 实盘 vs 建议分流 · source enum(5 enum)+ captured_from + raw_dialogue_excerpt(≤500)
- 闸门 4 错误事后 flag · user_feedback nullable
- 闸门 5 跨域 query 拒绝 · domain enum(stocks / commodity_futures / lh_pig)

action 真核映射(LLM P0-1 10 enum → PG action_type_enum 8 enum):
- buy / add / add_50 / add_100 → buy(加仓本质是买)
- hold / observe / wait_catalyst / reject → hold(不操作)
- sell → sell(1:1)
- trim → reduce_30(默认)/ reduce_50(quantity_pct > 0.30)/ clear(quantity_pct >= 1.0)

INSERT PG decisions 11 字段(直接映射)+ source_chain JSONB 暂存余 5 字段:
- 直接映射:stock_code / action_type / confidence / reasons / falsification
            + source / domain / cowork_output_link / calibrated_by_history(0010 加)
            + data_freshness_layer
- JSONB 暂存:price / quantity_pct / quantity_shares / citations / training_data_pct
              / data_source / captured_from / raw_dialogue_excerpt / user_feedback

跟既有 11 MCP server 同款风格:
- src.mcp_shared.make_mcp_server / wrap_data_source_error
- @server.tool 注册业务 + health_ping
- src.core.exceptions.MCPServerError 错误标准化
- src.core.secrets.get_secret 读 pg_password(env.py 同款)

错误处理(DEC-008):
- pydantic ValidationError → MCPServerError("validation_error" component)
- psycopg Error → MCPServerError("pg_insert_error" component)
- 5 闸门违反 → MCPServerError("gate_violation" component)
"""

from __future__ import annotations

import json
import os
import re
import threading  # 低项 M8 · 现金告警 flush 进程内锁
import unicodedata  # 2026-07-19 闸门12 NFKC 归一(治「京东方Ａ」全角误拦)
from datetime import date as _date_t  # 2026-08-29 · realize_deadline 类型
from pathlib import Path  # A1(2026-09-28)· KB 引用真伪核的仓库根定位
from typing import Any, Literal, get_args
from uuid import UUID

import psycopg
from mcp.server.fastmcp import FastMCP
from psycopg.rows import dict_row, tuple_row
from psycopg.types.json import Jsonb
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

# A.11-10(评审 LOW · 铁律 40.3 #4):description 里的数字一律引常量,不写死 —— 常量一改,LLM 读到的契约跟着改
from src.core.arrival_router import WATCH_MAX_MIN  # noqa: E402
from src.core.coverage_keys import (
    COVERAGE_INPUT_KEYS,
)  # DEC-243 D2.2 · unknown_gap_sources 键集(轻镜像)
from src.core.exceptions import MCPServerError, SecretMissingError
from src.core.logging import get_logger
from src.core.secrets import get_secret
from src.core.stage_words import DIRECTION_PHASE_CITE_RE
from src.core.time_utils import court_day, now_cn, today_cn  # DEC-079 P0-10 T+1 enforce hard gate
from src.core.veto_class import (  # DEC-300 A-1 · 否决类闭集与解析单一真相 · DEC-316 本票读数 vs 群体基率
    base_rate_only,
    checked_none_found,
    classify_clauses,
    has_own_or_hard_reading,
)
from src.db.desk_act import (  # noqa: E402
    READING_SHIFT_MIN,
)
from src.db.trigger_ledger import (  # noqa: E402
    court_down_leg_live_pred as _court_down_leg_live_pred,
)
from src.mcp_servers._code_param import OptCode, OptRef, OptRefOrList
from src.mcp_shared import make_mcp_server

logger = get_logger("mcp")

#: DEC-257 闸门 20c · unknown 解判读数最少字数(`len()` 口径 · 一条「出现 X ⇒ 判 Y」写不到 15 字说明没写读数)
UNKNOWN_RESOLVER_MIN_CHARS = 15


# ────────────────────────────────────────────────────────────
# 1 · enum 钦定(P0-1 schema 第 8 节真权威)
# ────────────────────────────────────────────────────────────

ActionLiteral = Literal[
    "buy",
    "add",
    "add_50",
    "add_100",
    "hold",
    "observe",
    "sell",
    "trim",
    "reject",
    "wait_catalyst",
    "watch_add",  # DEC-072 NEW(2026-05-18)· 加入候选池 · 不动 holdings
    "watch_remove",  # DEC-072 NEW(2026-05-18)· 移出候选池 · 不动 holdings
    # DEC-078 NEW(2026-05-23 · 4 件 schema gap 治本)
    "short_sell",  # 融券开空 · stocks domain · holdings INSERT direction='short'(short_sell 前 long 必须已平)
    "cover_short",  # 平空(全部)· stocks domain · holdings.close direction='short' 那条 · T+1 check 同 sell
    "cover_partial",  # 部分平空 · 对称 trim · holdings UPDATE position_size *= (1 - quantity_pct)
    "phantom_purge",  # 清 cost_basis_history phantom entry + WAC 重算 · 必填 phantom_decision_id
    # DEC-085 v8 P1-2 NEW(2026-05-29 · 上线后审计 · evening SKILL.md final action 对齐 ·用户拍板)
    "conditional_buy",  # 条件买入 · ⭐ DEC-128 N4(2026-06-12):独立落 PG 'conditional_buy'(0074 enum · 不再折叠 buy)· dispatch 同 buy 组(armed 落池)
    "reduce_30",  # 减 30% · 映射 PG 'reduce_30' · dispatch 同 trim(reduce_pct 默认 0.30)· T+1 enforce
    "clear",  # 清仓 · 映射 PG 'sell' · dispatch 同 sell(全平 + T+1 enforce)
]

CandidateSourceLiteral = Literal[
    "user_self",
    "user_friend",
    "system",
    "weekly_screen",
    # DEC-085 v8 NEW(2026-05-29 · Step 25 审计修)· 跟 candidate_pool._VALID_SOURCES 对齐
    "r1_early",  # v8 19:30 R1 早期物理筛旁路
    "sunday_briefing",  # v8 周日 19:00 周末扫底
    "narrative_radar",  # v8 06:30 跨市场早期
    "earnings_pivot",  # v8 业绩拐点早期标
    # DEC-112 批5.5(2026-06-03 · U4.3 扫链)· 产业方向 key_stocks 主动扫链 candidate_pool source
    "industry_chain",
    # DEC-128 A3(2026-06-12)· r1_leader 龙头通道(active 方向 key_stocks 全市值 · 五层对齐 0075)
    "leader_channel",
    # DEC-150(2026-06-24)· 盘中催化打板候选/决策来源(account_id='intraday_catalyst' sleeve · 五层对齐 0087)
    "intraday_catalyst",
    # DEC-158 C4(2026-07-04)· 池外脚印高分自动发现通道(early_footprint 扩围 · 五层对齐 0091)
    "footprint_discovery",
    # DEC-233(2026-09-19)候选面第一项 = 证据包「市场主线页」龙头 / 卡位票 / 簇内未涨停强候选 ·
    # `#749` ①(2026-09-23 · 五层对齐 0256):此前庭只能填 'system',候选源分层胜率把市场主线票与机器扫描票混装
    "market_mainline",
]

SourceLiteral = Literal[
    "project_dialogue",
    "scheduled_task",
    "artifact_recorder",
    "user_dialogue",
    "live_trading",
]

# ⚠️ DEC-173 批4 F3(c)(2026-08-08 · ISSUE-19 剩余一半)
# 台账写「先真核该列在 PG 是 enum 还是 text,是 enum 就得走 migration」——
# **真核结论:它根本不是 PG 列**。`decisions` 表只有 `source_chain`(jsonb)/`source`(text)/
# `candidate_source`(text);`data_source` 只是 pydantic 的 Literal,随 payload 进 source_chain JSONB。
# ⇒ 加枚举值 = 纯 Python 放宽,**零 migration、零回填**,存量行一个不动。
# 加 `evidence_pack` 的理由(ISSUE-19 ③):DEC-171 起裁决庭的主路径是「读当日物化证据包」,
# 而三值里没有一个对应它 → 所有走证据包的决策都被迫记成 `mcp_real`,
# 事后无法区分「读了哪天的证据包」与「现场调了 MCP」= 这个字段的审计价值归零。
DataSourceLiteral = Literal[
    "mcp_real",
    "llm_generated",
    "manual",
    "evidence_pack",
]

DomainLiteral = Literal[
    "stocks",
    "commodity_futures",
    "lh_pig",
]

DecisionClassLiteral = Literal["candidate_verdict", "portfolio_action", "execution", "forecast"]

# 🔴 `PositionRoleLiteral`(observe / trial / add / concentrate / exit · DEC-109 Phase 1a 立 · 为漏斗 3「观察 → 试仓 → 集中」
#    三层晋级设计的确信梯队标签)随 DEC-340 退役删除(2026-11-24 ·用户拍板):三层晋级早已不在,写口从不拿它做判断,
#    执行官下指令的路(`desk_act`)不带它。`decisions.position_role` 冻结为历史列(`winrate_strata` 历史分层键照读 ·
#    新行为空),CHECK `ck_decisions_position_role` 与列不动(contract 另开迁移 · 铁律 35)。入参、INSERT 列与
#    `_DECISIONS_INSERT_COLUMNS` 同批去掉;调用方再传 ⇒ 不落库(工具入口丢弃未知参数 · `DecisionInput` extra=forbid 直接拒 ·
#    `tests/integration/test_position_role_e2e.py` 钉)。

# 🔴 `HoldingHorizonLiteral`(core/swing/t1 · DEC-128 立 · 2026-08-29 降显示标签)随 DEC-218 D5 三轨退净
#    删除(2026-09-04):`decisions.holding_horizon` / `holdings.holding_horizon` 冻结为历史列
#    (`winrate_strata` 历史分层键照读 · 新行 NULL),CHECK 与列不动(contract 另开迁移 · 铁律 35)。
#    卡面只显 `T=<n>`;下注面的分层键 = `cycle_phase`(D0)+ 窗口桶(`realization.WINDOW_BANDS`)。

# ⭐ 兑现依据枚举(DEC-119 门槛① 原文四类催化剂 · **不新造词表** · 与 0176 CHECK 对齐)
#    退出纪律跟它走(`analytics.realization.DEADLINE_ACTION` 单一真相):
#    theme_ignition 到期 → 处置 · 其余三类到期 → 强制上庭重审(不是强制卖)
RealizeBasisLiteral = Literal[
    "earnings_window", "chain_leadlag", "capital_accumulation", "theme_ignition"
]

CyclePhaseLiteral = Literal["accumulate", "early_markup", "distribute", "unknown"]

DistributeSignalLiteral = Literal[
    "leader_break",
    "limit_premium_negative",
    "follower_catchup",
    "leader_break_confirmed",
    "line_state_confirmed",
]
#: 引「方向级段位」当依据的读数(DEC-253 P2 · 09-23/24 庭拿方向级派发否票的形状)·
#: DEC-313(2026-10-29)起扩到全部取值:段位只在票级,方向一级不判段位 ⇒ 票级依据引它一律拒收(闸 `_gate_direction_phase_cite`)·
#: 正则单一出处 `stage_words.DIRECTION_PHASE_CITE_RE`(作战台继承父依据时用同一个滤掉旧句)
_DIRECTION_PHASE_CITE_RE = DIRECTION_PHASE_CITE_RE

EvidenceTagLiteral = Literal[
    "structure_break",
    "thesis_falsified",
    "valuation_excess",
    "target_reached",
    "distribution",
    "t_trade",
    "discretionary",
    "rebalance",
]
#: 闸门 14 拒收文案的中文注脚(**只是注脚**:合法值从 `EvidenceTagLiteral` 现取 · 缺注脚的新值照样印出 · 铁律 40.3 #4)
_EVIDENCE_TAG_LABELS: dict[str, str] = {
    "structure_break": "结构破坏",
    "thesis_falsified": "逻辑证伪",
    "valuation_excess": "估值过热",
    "target_reached": "目标兑现·窗口到期·剧本「冲高不板减半」",
    "distribution": "派发",
    "t_trade": "做T 高抛",
    "discretionary": "主观操作",
    "rebalance": "仓位调整",
}


def evidence_tag_choices_text() -> str:
    """闸门 14 文案里的合法值清单 —— 从 Literal 现取,不写个数(枚举一变,散文就在说谎)."""
    return " / ".join(
        f"{v} {_EVIDENCE_TAG_LABELS[v]}" if v in _EVIDENCE_TAG_LABELS else str(v)
        for v in get_args(EvidenceTagLiteral)
    )


# 🔴 DEC-218 追加拍板 ⑧-2(2026-09-05 · 步 10b)· 盘中动作四类依据(只落 `update_log` jsonb · 不加列):
#   pre_registered(读数腿命中 · 扳机做的,不是 LLM)/ hard_red_flag / distribution / carrier_conversion
#   (涨停锁死转次日竞价卖等载体转换)。凭「感觉不好 / 等等看 / 相位不好」不在表里 ⇒ 写不进去 = 棘轮生效。
#   🔴 `#533`(2026-09-10):第五值 `upstream_fact_check` —— 上游(哨兵 / 庭)点名的公告或事实补核,
#   结论是「不撤腿 / 不收紧」的议案。此前四值里语义最近的是 pre_registered(原意「读数腿命中 · 扳机做的不是你」),
#   两槽各自取近似值 ⇒ 记分卡把两类混在一起。
# 🔴 指令类依据(作战台两场):`desk_entry`(DEC-338 · 盘中买入 —— 新开与加仓 —— 只收它:五行依据 · 不挂父决策 · 规则键
#   `desk.buy_five_lines`)/ `playbook_clause`(挂夜里那一条:持仓剧本的卖出 · 做T 两腿 · 当日恐慌腿的买入 · 缺的五件套从父继承 · K6)/
#   `reading_shift`(剧本外持仓卖出)。🪦 `line_new_first` / `offlist_approved` 退役(闸门 21 拒收并指路 · 值留给历史行)。
#   原五值照旧(盘中非指令类动作的依据)。「感觉不好 / 等等看」仍不在表里。
ReasonClassLiteral = Literal[
    "pre_registered",
    "hard_red_flag",
    "distribution",
    "carrier_conversion",
    "upstream_fact_check",
    "playbook_clause",
    # 🔴 DEC-338 · 盘中买入(新开与加仓)的唯一依据类:五行(W0-SPEC §1.7)· 不挂父决策
    "desk_entry",
    # 🪦 退役 · 闸门 21 拒收并指路 desk_entry · 值留给历史行
    "offlist_approved",
    # 🔴 DEC-287 D-1(2026-10-13)· 剧本外持仓卖出的合法路:带时间戳读数(DEC-289 P4-B 起 ≥1 条)· 只许卖 / 减不许买(basis_kind 同名)
    "reading_shift",
    # 🪦 DEC-338 退役 · 闸门 21 拒收并指路 desk_entry · 值留给历史行
    "line_new_first",
]

REALIZE_TARGET_KEY = "realize_target"
#: 兑现价派生优先级 —— 买入落库时若没显式给 `realize_target`,按这个序**锁定**一个
#: (与 `_compute_rr_advisory` 取目标同源:base_case 优先于交易几何别名 target)。
_REALIZE_TARGET_FALLBACK_KEYS = ("base_case", "target", "target_base", "t2", "t1")
#: 上修判据的相对容差 —— 浮点回写 / 分位取整不算「上修」(0.5% = 一个最小价位跳动量级)。
REALIZE_TARGET_RAISE_TOL = 0.005

# gate14 覆盖的减仓类 action(sell/clear 整体离场不在列 · sell t5 82.6% 准 · 病在修剪不在离场)
_REDUCE_GATED_ACTIONS = frozenset({"trim", "reduce_30"})

# 🪦 0139 单向下偏闸的两条容差(`SIZE_DEV_REL_TOL` 0.10 · `SIZE_DEV_ABS_TOL` 0.005)随闸删(DEC-342 · 12-03 死件确认 · 普查第 2 项:
#    DEC-338 起执行官的买入不写 `target_position_pct`,11-23 起买入行全空 ⇒ 闸一次没进过判定);`size_deviation_reason` 列照写

# 🔴 DEC-218 D7(2026-09-04)· 几何线对称门整体退役:`line_override_reason` 字段 / 长度常量 /
#    `_gate_line_override` / `rr_detail.meets_line` / `rr_min` 全部删除 —— RR 不再是任何闸也不是
#    排序键,只印卡面与兑现腿;没有线就没有「不达线」,对称门失去对象。
#    历史列 `decisions.line_override_reason` 冻结不写(contract 另开迁移 · 铁律 35)。

#: 🔴 0139 `size_deviation_reason` 的长度上限 —— 必须是常量(人机同口径 · 2026-09-03)。
#:
#: ⚠️ **刻意不与 `LINE_OVERRIDE_REASON_MAX_LEN` 共用一个常量**:两者今天恰好都是 500,
#: 但那是**巧合不是契约** —— 共用一个,将来改其中一个会**静默改掉另一个**
#: (它们问的是两件事:一条治怯懦「为什么买得比机械值少」,一条治冒进「为什么不达线还买」)。
#: ⇒ 两个常量、两条守卫断言。
SIZE_DEV_REASON_MAX_LEN: int = 500

# gate15 覆盖的买入类 action(必带兑现窗口/依据 + 主力周期段 · stocks domain)
_BUY_CLASS_ACTIONS = frozenset({"buy", "add", "add_50", "add_100", "conditional_buy"})
_REDUCE_FILL_ACTIONS = frozenset({"trim", "reduce_30", "reduce_50"})

_PG_BUY_SIDE_ACTION_TYPES = ("buy", "conditional_buy")


def _require_fill_shares(*, action: str, quantity_shares: int | None, where: str) -> None:
    """成交回报的买入侧必带真股数(PLAN 1.7 · DEC-210 · L4 F-08).

    两个写口共用一条判据(`record_decision` 的 execution 通道 + `record_execution` 工具):
    没有股数 ⇒ `holdings.quantity_shares` 落 NULL ⇒ 占比只能沿 `position_size` 这个
    **意图列**假派生(PLAN 1.15 治的正是它),且 `_phantom_purge_raw` 重算无从下手。
    🔴 2026-09-16 起**减仓侧同样必带股数**(XXXXXX 卖出登记事故治本):原注「卖出/减仓按持仓里的
    真股数结算,要 LLM 再报一次股数反而会引入第二个真相」方向反了 —— 券商成交单上的股数就是
    唯一真相,比例(`quantity_pct`)才是派生量,而且它的口径按 action 变(买入 = 权益占比 /
    减仓 = 占持仓比例),LLM 在现场换算必然有一天换错(07-17 9cf73d7c · 09-16 6d6a2a65)。
    只有 sell / clear(卖光)可不传:语义确定 = 全部持股。
    """
    if action in _REDUCE_FILL_ACTIONS:
        if quantity_shares is None or quantity_shares <= 0:
            raise ValueError(
                f"成交回报减仓侧必带 quantity_shares(真实卖出股数 · >0)· {where} · "
                f"action='{action}' · 收到 {quantity_shares!r} · "
                f"为什么:quantity_pct 的口径按 action 变(买入=权益占比 / 减仓=占持仓比例),"
                f"2026-09-16 XXXXXX 按权重差填 N 被结算成 N 股(真实 N 股)—— "
                f"股数是券商成交单上的事实,比例由系统派生。 "
                f"🔴 问一句「卖了多少股」即可;卖光(sell/clear)可不传 = 全部持股。"
            )
        return
    if action not in _BUY_CLASS_ACTIONS:
        return
    if quantity_shares is None or quantity_shares <= 0:
        raise ValueError(
            f"成交回报买入侧必带 quantity_shares(真实成交股数 · >0)· {where} · "
            f"action='{action}' · 收到 {quantity_shares!r} · "
            f"为什么:没有股数,持仓占比只能沿 position_size(**意图列**,不随行情变)假派生,"
            f"kill 条件与集中度都会对着一个假数判;phantom_purge 重算也无从下手。 "
            f"🔴 报的是**已经成交的事实**,股数是这条事实的一部分 —— 问一句「买了多少股」即可。"
        )


# ⚠️ DEC-160 钦定(2026-07-05 · 审计 P1-② 治本)· 闸门 8 kb 必含的豁免面:
# 纯记账/池维护动作(KB 引用对其无决策语义)· D8.3「每决策类 ≥1 KB 引用」只施于真决策 ·
# 重大变更需用户当场拍板 · 详 docs/decisions/DEC-160-*.md
_KB_EXEMPT_ACTIONS = frozenset({"phantom_purge", "watch_remove"})
#: 🔴 DEC-287 E-2 / E-5 ②(2026-10-14 · 口径变更):闸门 8「KB 类必含」只对**夜链研究层**的写方 ——
#:   写口白名单里只有这两个是研究层(裁决庭候选裁决 / 持仓判断 · 周会裁决);作战台两场 / 哨兵 / 投研对话 / 成交回报 / 猜测行免
_KB_REQUIRED_TASKS = frozenset({"daily_council", "weekly_review"})
#: 闸门 1 内容门:证伪散文最少几字(一句)—— 结构化 `verdict_falsifier` 给了可不写散文
FALSIFICATION_MIN_CHARS = 8

# ══ 🔴 A1 · Citations 真伪进写口(用户2026-09-28 拍板 · 月审 2026-09 Item 2 · 闸门 8 的第二半)══
# 病:闸门 8 只核「键归哪一类」,不核「值是不是那一类」。9 月月审抽 12 行:KB 类的值是真
#   knowledge-base 路径仅 **2/11**(skill 名 / `_shared` spec / 证据包冒 KB **8/11**),HIST 类是真
#   `decisions.<id>` **9/12**(报告 / candidate_pool 冒 HIST 3/12)⇒ 标签齐 ≠ 引用真。
# 治:KB 类每条**文本值**必须解析到 `knowledge-base/` 下**存在的文件**;HIST 类每条文本值必须引
#   **已存在**的 `decisions.decision_id`(完整 UUID 或唯一的 ≥8 位 hex 前缀)。
#   postflight 检查 15 用同一把尺(`postflight_check.kb_citation_verdict` / `hist_citation_shape` ·
#   沙箱纯 stdlib 不能 import 本模块 ⇒ 两份实现,`tests/unit/test_a1_citation_truth.py` 对拍钉同)。
# 边界(落笔即写死 · 铁律 42.2):
#   ① 显式「该类无可引 · 原因」不是引用 ⇒ 不核真伪、仍按键计类(AGENT_IDENTITY §4 教的写法 · 与改前同);
#   ② 非文本值(旧 P0-1 计数形 `{"kb_static": 1}`)无从核真伪 ⇒ 不拒收,落
#      `update_log[audit=a1_citation_unverifiable]` 显形(生产近 45 天 1288 个值 0 个计数形 · 存量测试夹具还在用);
#   ③ 成交事实回报(`_is_execution_class`)豁免 —— 与闸门 1 同法理,豁免不得扩类;
#   ④ 不设「N 周后自动降 advisory」(DEC-226 已废自动裁决条款)。
#: 知识库根(仓库根 / knowledge-base)· 单测可 monkeypatch 到 tmp 目录
_KB_ROOT = Path(__file__).resolve().parents[2] / "knowledge-base"
_KB_PREFIX = "knowledge-base/"
#: 显式豁免词(与 postflight `_NO_CITE_TOKEN` 同一个词)
_NO_CITE_TOKEN = "无可引"
#: 路径形 token:含 ≥1 个 `/` 的段串,或裸 `.md` / `.yaml` 文件名(`\w` 含中文 · `#锚` / `:L12` / ` · 备注` /
#: 引号 / 括号天然截断;扩展名后**紧贴**的中文由 `_KB_EXT_TAIL_RE` 切掉 —— `INDEX.md第2节` 不许被读成死链)
_KB_PATH_TOKEN_RE = re.compile(r"[\w\-.]+(?:/[\w\-.]+)+|[\w\-.]*[\w\-]\.(?:md|ya?ml)")
_KB_EXT_TAIL_RE = re.compile(r"\.(?:md|ya?ml)(?=[^/]*$)")
#: HIST 引用里的 decision_id 形 token(≥8 位 hex 起头 · 后接 hex / `-`)
_HIST_ID_TOKEN = r"[0-9a-fA-F]{8}[0-9a-fA-F\-]*"
_HIST_OPENER_RE = re.compile(
    r"^[\[【]\s*(?:HIST|Decision|historical_decision)\s*[:：\]】]\s*", re.IGNORECASE
)
_HIST_PREFIX_RE = re.compile(r"^(?:decisions?\s*[.:：]\s*|decision_id\s*[=:：]\s*)", re.IGNORECASE)
_HIST_HEAD_RE = re.compile(rf"^({_HIST_ID_TOKEN})")
#: 显式声明:`decisions.<id>` / `decision_id=<id>` 出现在条目任何位置
_HIST_EXPLICIT_RE = re.compile(
    rf"(?:decisions?\.|decision_id\s*[=:：]\s*)({_HIST_ID_TOKEN})", re.IGNORECASE
)
#: 散落 hex(条目开头 / `decisions.` 之外的 · 须含 a-f 字母以排除 `20260923` 这类日期):只用于「整条至少一个
#: 能解析」,解析不到**不**拒 —— 注文里常夹 plan / trigger 的 id(`名下 plan a5095a20 与 025a15de`),
#: 把它们当声明会误拒合法条目(prod 45 天实测一例);代价:`68f6bc69(…)· fake1234(…)` 这种 id 列表的第二个起不核
_HIST_BARE_RE = re.compile(rf"(?<![0-9A-Za-z])({_HIST_ID_TOKEN})")
_UUID_FULL_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_CITE_QUOTES = "`'\"「」『』“”‘’"


def _citation_class_of_key(key: str) -> str | None:
    """闸门 8 的键 → 四类(`mcp` / `websearch` / `kb` / `historical_decision`)· 不认得 ⇒ None.

    ⚠️ 判据与 DEC-079 P0-11 / DEC-160 / DEC-161 G3 一字未改(2026-09-28 A1 只是把原内联循环抽成函数,
    让「值的真伪核」与「键的计类」用同一份归类)。
    """
    key_lower = key.lower()
    if key_lower == "mcp" or key_lower.startswith(("mcp_", "pg_")) or "mcp_real" in key_lower:
        return "mcp"
    if key_lower == "ws" or key_lower.startswith("websearch") or "web_search" in key_lower:
        return "websearch"
    if key_lower == "kb" or key_lower.startswith(("kb_", "knowledge")):
        return "kb"
    if (
        key_lower == "hist"
        or key_lower.startswith("historical")
        or "decision" in key_lower
        or "actions_pg" in key_lower
    ):
        return "historical_decision"
    return None


def _citation_text_values(value: Any) -> tuple[list[str], int]:
    """一个 citations 值 → (文本条目, 非文本条目数)· 串 = 一条;list 逐项;其余(计数 / dict)算非文本."""
    if isinstance(value, str):
        return ([value] if value.strip() else []), 0
    if isinstance(value, list | tuple):
        texts = [v for v in value if isinstance(v, str) and v.strip()]
        return texts, sum(1 for v in value if not isinstance(v, str))
    return [], 1


def _kb_listdir(d: Path, cache: dict[str, frozenset[str]]) -> frozenset[str]:
    """目录清单(精确大小写:Windows 的 is_file 不分大小写,与 git 不同 ⇒ 按名字比,不按 exists 比)."""
    k = str(d)
    if k not in cache:
        try:
            cache[k] = frozenset(os.listdir(d))
        except OSError:
            cache[k] = frozenset()
    return cache[k]


def _kb_resolve(rel: str, kb_root: Path, cache: dict[str, frozenset[str]]) -> str:
    """`knowledge-base/` 下相对路径 → 'file' / 'dir' / 'missing' / 'unsafe'(逐段精确大小写 · 末段容 `.md` 补全)."""
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        return "unsafe"
    cur = kb_root
    for i, part in enumerate(parts):
        names = _kb_listdir(cur, cache)
        if part not in names:
            last = i == len(parts) - 1
            if last and f"{part}.md" in names and (cur / f"{part}.md").is_file():
                return "file"
            return "missing"
        cur = cur / part
    if cur.is_file():
        return "file"
    return "dir" if cur.is_dir() else "missing"


def kb_citation_verdict(entry: str, kb_root: Path | None = None) -> tuple[str, list[str]]:
    """A1 · 一条 KB 类引用(文本)的真伪 · 返 (verdict, problems) · verdict ∈ ok / waiver / bad.

    判据(与 postflight `kb_citation_verdict` 对拍同一把尺):
    - 含「无可引」⇒ waiver(显式声明本类无引用,不是引用 · 不核);
    - 抽路径形 token;**KB 形** = 带 `knowledge-base/` 前缀(可在绝对路径中段),或首段精确等于
      `knowledge-base/` 下一个真实条目名(`industries/…` / `INDEX.md`);
    - 零个 KB 形 token ⇒ bad(skill 名 / `skills/…` / `_shared/…` / 证据包 / `docs/…` / `SKILL.md` 都落这里);
    - 每个 KB 形 token 必须解析到**存在的文件**(逐段精确大小写 · 末段可省 `.md`)· 目录 / 缺失 / `..` ⇒ bad。
    """
    root = kb_root or _KB_ROOT
    s = str(entry).strip().strip(_CITE_QUOTES)
    if _NO_CITE_TOKEN in s:
        return "waiver", []
    cache: dict[str, frozenset[str]] = {}
    top = _kb_listdir(root, cache)
    kb_tokens: list[str] = []
    for m in _KB_PATH_TOKEN_RE.finditer(s.replace("\\", "/")):
        tok = m.group(0)
        ext = _KB_EXT_TAIL_RE.search(tok)
        if ext:
            tok = tok[: ext.end()]
        tok = tok.rstrip("./")
        if _KB_PREFIX in tok:
            rel = tok.split(_KB_PREFIX, 1)[1]
        elif tok.split("/", 1)[0] in top:
            rel = tok
        else:
            continue  # 不是 KB 形(散文斜杠 / DEC 编号 / skill 路径)· 不算引用也不算死链
        if rel and rel not in kb_tokens:
            kb_tokens.append(rel)
    head = s if len(s) <= 60 else s[:57] + "…"
    if not kb_tokens:
        return "bad", [
            f"`{head}` → 不是 knowledge-base/ 下的文件(skill 名 / skills/… / _shared/… / "
            f"证据包 / docs/… / SKILL.md 都不是 KB;缩写路径要写全,如 "
            f"`industry-supply-chain/<方向>/chain.md`)"
        ]
    problems: list[str] = []
    for rel in kb_tokens:
        state = _kb_resolve(rel, root, cache)
        if state == "file":
            continue
        why = {
            "dir": "是目录不是文件(引到目录里的具体文件,如 INDEX.md 或案例文件)",
            "missing": "knowledge-base/ 下不存在(大小写要与磁盘一致 · 缩写路径要写全)",
            "unsafe": "路径不合法(含 `..` 或为空)",
        }[state]
        problems.append(f"`knowledge-base/{rel}` → {why}")
    return ("bad", problems) if problems else ("ok", [])


def _hist_norm(tok: str) -> str:
    return tok.lower().rstrip("-")[:36]


def _hist_has_letter(tok: str) -> bool:
    return any(c in "abcdef" for c in tok.lower()[:8])


def hist_citation_tokens(entry: str) -> tuple[bool, list[str], list[str]]:
    """A1 · 一条 HIST 类引用 → (是否显式豁免, 显式 id 声明, 散落 hex) · 纯函数(不连库).

    显式声明(**每个都必须解析到已存在的 decision_id**):条目开头的 id(可带 `[HIST:` / `decisions.` /
    `decision_id=` 前缀)· 任何位置的 `decisions.<id>` / `decision_id=<id>`。
    散落 hex(其余位置 · 须含 a-f 字母或是完整 UUID):只用于「整条至少一个能解析」,解析不到**不**拒
    (注文里的 plan / trigger id)。
    """
    s = str(entry).strip().strip(_CITE_QUOTES)
    if _NO_CITE_TOKEN in s:
        return True, [], []
    body = _HIST_PREFIX_RE.sub("", _HIST_OPENER_RE.sub("", s, count=1), count=1)
    explicit: list[str] = []
    m = _HIST_HEAD_RE.match(body)
    if m:
        explicit.append(_hist_norm(m.group(1)))
    explicit += [_hist_norm(t) for t in _HIST_EXPLICIT_RE.findall(s)]
    exp_u = list(dict.fromkeys(explicit))
    bare = [
        _hist_norm(t)
        for t in _HIST_BARE_RE.findall(s)
        if (_hist_has_letter(t) or _UUID_FULL_RE.match(t.lower())) and _hist_norm(t) not in exp_u
    ]
    return False, exp_u, list(dict.fromkeys(bare))


def _is_execution_class(input_data: Any) -> bool:
    """成交事实回报(与 `_derive_decision_class` 纯判据同一条:显式 execution ∨ 未传 ∧ 真成交 ∧ 人侧来源)."""
    dc = getattr(input_data, "decision_class", None)
    if dc == "execution":
        return True
    return (
        dc is None
        and getattr(input_data, "actually_executed", None) is True
        and getattr(input_data, "source", None) in ("user_dialogue", "live_trading")
    )


def _citation_truth_scan(
    citations: dict[str, Any] | None, *, check_kb: bool = True
) -> dict[str, Any]:
    """A1 纯函数面(不连库):逐类逐条核 KB 文件 / HIST 形状 · 返 {offenders, hist_claims, unverifiable}.

    - offenders:`[(类标签, 问题句)]` —— KB 类非文件 / HIST 类零个 id 形 token;
    - hist_claims:`[(条目摘录, 显式 ids, 散落 ids)]` —— 交写口连库核存在(`_gate_8b_hist_citations_exist`);
    - unverifiable:`{类: 非文本条目数}` —— 旧计数形,落 update_log 显形不拒收。
    `check_kb=False`:知识库根不在(部署异常)⇒ 不核 KB(闸坏不阻塞主链 · 调用方留 gate_waivers)。
    """
    offenders: list[tuple[str, str]] = []
    hist_claims: list[tuple[str, list[str], list[str]]] = []
    unverifiable: dict[str, int] = {}
    for key, value in (citations or {}).items():
        cls = _citation_class_of_key(str(key))
        if cls not in ("kb", "historical_decision"):
            continue
        texts, n_nontext = _citation_text_values(value)
        if n_nontext:
            unverifiable[cls] = unverifiable.get(cls, 0) + n_nontext
        for t in texts:
            if cls == "kb":
                if not check_kb:
                    continue
                verdict, problems = kb_citation_verdict(t)
                if verdict == "bad":
                    offenders += [(f"KB[{key}]", p) for p in problems]
                continue
            head = t.strip() if len(t.strip()) <= 60 else t.strip()[:57] + "…"
            waiver, explicit, bare = hist_citation_tokens(t)
            if waiver:
                continue
            if not explicit and not bare:
                offenders.append(
                    (
                        f"HIST[{key}]",
                        f"`{head}` → 没有 decision_id(报告 / 研判场终稿 / query 回执 / "
                        f"reflections / candidate_pool 都不是 HIST)",
                    )
                )
                continue
            hist_claims.append((head, explicit, bare))
    return {"offenders": offenders, "hist_claims": hist_claims, "unverifiable": unverifiable}


#: 🔴 B.12-4(评审 M-1 · 2026-10-14):闸门 1 **自己的**来源标签正则 —— A2 的 `_A2_SOURCE_RE` 是读数计数器(宽进严出都无所谓),
#:   当闸门用过窄(`[历史决策:…]` `[知识库]` 不认)又过宽(`[source:…]` `[FILE:…]` `[x.md 随便]` 都放)。
#:   认:四类 + 中文别名 + 证据包家族 + 执行官引剧本条款 `[剧本:…]` / desk_act 前缀 `【剧本 …】` + 裸 MCP 工具名;KB / HIST 的值复用 8b 真伪核。
_GATE1_SOURCE_RE = re.compile(
    r"[\[【]\s*(?:MCP|PG|KB|知识库|HIST|历史决策|WebSearch|WS|搜索|证据包|就绪包|渲染包|剧本)\s*(?:[:：\]】]|\s)"
    r"|(?<![A-Za-z0-9_])(?:query|get|list|search|resolve)_[a-z0-9_]{3,}",
    re.IGNORECASE,
)
_GATE1_KB_TAG_RE = re.compile(
    r"[\[【]\s*(?:KB|知识库)\s*[:：]\s*([^\]】\n]+?)\s*[\]】]", re.IGNORECASE
)
_GATE1_HIST_TAG_RE = re.compile(
    r"[\[【]\s*(?:HIST|历史决策)\s*[:：]\s*([^\]】\n]+?)\s*[\]】]", re.IGNORECASE
)
#: desk_act K6 补齐父理由时自己加的前缀(写口加的,不是 LLM 写的)⇒ 闸门 1 不核那几条的来源(评审 M-2:豁免只给写口自己补的行)
_INHERITED_REASON_PREFIX = "(继承清单项)"


def _reason_source_problems(reason: Any) -> list[str]:
    """一条理由的来源问题(闸门 1 · 纯函数):空 / 没有来源标签 / KB 冒名 / HIST 没有 decision_id · 空列表 = 合格."""
    txt = str(reason or "").strip()
    if not txt:
        return ["空 · 没有来源标签"]
    if txt.startswith(_INHERITED_REASON_PREFIX):
        return []
    if not _GATE1_SOURCE_RE.search(txt):
        return ["没有来源标签"]
    probs: list[str] = []
    if _KB_ROOT.is_dir():
        for m in _GATE1_KB_TAG_RE.finditer(txt):
            verdict, ps = kb_citation_verdict(m.group(1))
            if verdict == "bad":
                probs += [f"KB 冒名:{p}" for p in ps]
    for m in _GATE1_HIST_TAG_RE.finditer(txt):
        waiver, explicit, bare = hist_citation_tokens(m.group(1))
        if not waiver and not explicit and not bare:
            probs.append(f"HIST 没有 decision_id:`{m.group(1)[:40]}`")
    return probs


def _citation_truth_error(offenders: list[tuple[str, str]], *, gate: str) -> str:
    """A1 拒收文案(闸门 8b 形状面 / 连库面共用 · 逐条列冒名 token + 什么才算有效)."""
    shown = " ; ".join(f"{label} {problem}" for label, problem in offenders[:8])
    more = f" …(另 {len(offenders) - 8} 条)" if len(offenders) > 8 else ""
    return (
        f"{gate} · Citations 真伪(A1 ·用户2026-09-28 拍板 · 9 月月审:KB 类是真 knowledge-base 路径仅 2/11、"
        f"HIST 类是真 decisions.<id> 仅 9/12 —— 标签齐 ≠ 引用真)· 下列引用不成立:{shown}{more} · "
        f"{_CITATION_TRUTH_HOWTO}"
    )


_CITATION_TRUTH_HOWTO = (
    "怎么改(改一次即过):① KB 类只放 `knowledge-base/` 下**真实存在的文件**(`knowledge-base/` 前缀可省 · "
    "可带 `#锚点` / `:L12` / ` · 备注` · 大小写与磁盘一致 · 目录要引到里面的具体文件);② skill 名 / spec / "
    "`_shared/…` 文件挪到不计类的键(如 `skill` / `spec`),证据包读数挪到 `pg_evidence_pack`(PG-first = MCP 类),"
    "报告 / 终稿引用挪到 `report`,或删掉;③ HIST 类每条都要引 `decisions.<decision_id>`(完整 UUID 或唯一的 "
    "≥8 位前缀,如 `decisions.b5961d93` · 先 `query_decisions` 拿真 id);plan / trigger / reflection 的 id 不是 "
    "decision_id;④ 本类确实无可引 ⇒ 写一条 `该类无可引 · <原因>`,**不要拿非本类引用凑**。"
)

from src.analytics.expected_value import breakeven_p_from_rr as _breakeven_p_from_rr  # noqa: E402
from src.analytics.expected_value import rr_from_prices as _rr_from_prices  # noqa: E402
from src.analytics.position_sizing import SINGLE_CAP as _SINGLE_CAP  # noqa: E402
from src.analytics.position_sizing import headroom_pct as _headroom_pct  # noqa: E402 · W1-10
from src.analytics.realization import (  # noqa: E402 · DEC-214 C-1 · 下注窗口硬上限单一真相
    BET_WINDOW_MAX_TD as _BET_WINDOW_MAX_TD,
)
from src.analytics.realization import (  # noqa: E402
    DEADLINE_TERMINAL_CN as _DEADLINE_TERMINAL_CN,
)
from src.analytics.realization import (  # noqa: E402
    ROUND_TRIP_FRICTION_PCT as _ROUND_TRIP_FRICTION_PCT,
)
from src.analytics.realization import (  # noqa: E402
    deadline_action as _deadline_action,
)
from src.analytics.realization import (  # noqa: E402
    friction_share_of_target as _friction_share_of_target,
)

# ⭐ B-05 / ISSUE-0823D 假 RR 陷阱(AUDIT-2026-08-31 批1)· 止损宽度的 ATR 量尺
from src.analytics.volatility import (  # noqa: E402
    STOP_WIDTH_MIN_ATR as _STOP_WIDTH_MIN_ATR,
)
from src.analytics.volatility import (  # noqa: E402
    stop_width_in_atr as _stop_width_in_atr,
)
from src.db.trading_days import realize_deadline as _realize_deadline  # noqa: E402

# t1 阶梯(前 20 笔 matured ≤6% · matured≥20 且胜率≥55% 解锁 10%)
# 🔴 已移除(2026-08-16用户拍板 · DEC-183)· 原 t1 阶梯三常量
# `_T1_LADDER_IMMATURE_CAP=0.06 / _T1_LADDER_MATURED_N=20 / _T1_LADDER_WINRATE_PCT=55.0`
# 语义:matured<20 或 t1 胜率<55% ⇒ 单笔硬砍到 6%(建议侧 raise,不是 advisory)。
# 移除理由见 DEC-183:它以「我们自己的统计不成熟」为由压低仓位,而**压低仓位又让统计更慢成熟**
# —— 判据关掉了产生自己所需数据的那个动作(与 `pool_gc.SAFETY_MAX_ACTIVE` 自锁死同型)。
# ⚠️ 不要重新发明:t1 单笔上限仍受闸门 15 信封(≤10%)与轨级 ≤25% 约束,那两条不基于胜率。

# 出口任务(conditional_buy 必带 armed_triggers · 无条件的条件买自相矛盾)
# ⚠️ 现役集 = {endgame_plan} 一名(🔴 DEC-211 §1.1 / PLAN 2.2 · 2026-09-02 移出 daily_council)。
#   为什么移出庭:**载体唯一** —— 庭的载体是预案腿(`record_trade_plan`),不是直挂触发器。
#   本闸原是 DEC-128 A4「直挂时代」的产物,与 DEC-171「载体 = trade_plans · 哨兵唯一放行」
#   两代契约叠加,逼出「同一裁决两条载体」:09-01 #1604(直挂 · 无 plan · 09:30 推执行卡)
#   与 #1605(预案腿 · pending_arm 等哨兵)同价 27.20 并存 ⇒ 09:26 卡二「未放行」与
#   09:30 执行卡「可直接执行」互相矛盾(审计 M1 · 活 executable 腿 26 条里 10 条无 plan 血缘)。
#   ⚠️ **载体义务没有消失,只是换了承接方**:「庭裁了却没有任何载体」由
#   `missing_carrier_buy` 探针每日报(`pending_rulings` + `query_pending_rulings` · 报不拦),
#   不再由写口 raise —— 写口拦只会把庭逼回直挂。
#   🔴 **订正(2026-09-02 · PLAN 2.11)**:DEC-211 §1.1 与 PLAN 2.2 原文写的是
#   「由 `missing_carrier` 承接」,施工时现查**那一面是卖出侧专用**
#   (`SELL_SIDE_ACTIONS` · `tp.side IN (sell…)` · `tl.arm_side='sell'`)⇒ 买入侧无人接。
#   故新增买入侧同形面 `missing_carrier_buy`(总控 2026-09-02 裁定 · DEC/PLAN 同批订正)。
#   ⚠️ **advisory 观察腿算载体**(CLAUDE.md 系统使命段)—— 探针问的是「有没有人接」不是「接得够不够硬」。
#   endgame_plan 留下:它的 t1 直入腿是 DEC-199 self-arm 例外(尾盘预案自带触发器,不等哨兵)。
#   v6-C B1(2026-08-27):旧三名(evening_recommendation/endgame_strategy/r4_final)随旧任务
#   物理删除已移除;历史沿革走 git 与 DEC-163/171/211 档案。
_CONDITIONAL_EXIT_TASKS = frozenset(
    {
        "endgame_plan",
        # 🔴 DEC-283 K10(2026-10-11):上午场也是执行官 —— 它的 conditional_buy 同样必带触发条件
        "endgame_plan_am",
    }
)

# self-arm 例外任务集(闸门 15b · DEC-211 §1.1 唯一豁免「executable 只经 record_trade_plan」)
# ⚠️ 只有 endgame_plan:DEC-199 §2.6 给它 t1 受限买入权,产单链 record_decision → record_trade_plan
#   → **self-arm**(授权依据 = 时序:常规放行方 06:15 在明晨,而尾盘腿 14:48 就要被扳机核对)。
#   它豁免的是「谁放行」,不是「有没有载体」—— 载体照旧是预案单。
# 🔴 DEC-283 K10(2026-10-11用户拍板):两场都是执行官 ⇒ 都可 self-arm 自己当日产的单(DEC-244 D5「am 退出」被取代)
_SELF_ARM_TASKS = frozenset({"endgame_plan", "endgame_plan_am"})

_BUY_SIDE_DENY_TASKS = frozenset({"overnight_sentinel"})

#: 盘中作战台两场(上午场 / 下午场 · 同一份 spec)· 🔴 DEC-283 起 = **执行官**(清单与上限内裁量执行 · 每条指令先过快核),
#: 不再是「只许收紧的棘轮」;止损盘中只升不降那一半照旧(`tighten_check` · 蓝图 §12.4)。名字沿用(闸门名单 / 测试 / 读方都按它)。
_INTRADAY_REVIEW_TASKS = frozenset({"endgame_plan", "endgame_plan_am"})

# ══ 🔴 闸门 20 · D0 主力周期段一致性闸(DEC-218 D0 · 2026-09-04用户拍板)══════════════
# 决策立场 = 主力周期段:买入类必答;🔴 DEC-287 E-1(2026-10-14)起**只有 `distribute` 拒新买**(派发禁新买保留 ·
#   判据 = 线状态连续两日 ≥2 类 DEC-312);`accumulate` / `unknown` 可买(unknown 必带 unknown_kind + unknown_resolver
#   「哪条读数成立就改判」· 20b / 20c);旧「买入类 ∧ ≠ early_markup ⇒ 拒收」退役。
# D0 票级必答在本闸:**裁决庭每只候选票 + 持仓法庭每仓** ⇒ task_id ∈ 下集时任何 stocks
#   action 都必答(四值之一,`unknown` 合法);段位只在票级 —— 方向写口自 DEC-313 A-1 起停收段位,方向答 `line_relations`。
# 唯一豁免 = 成交事实回报(decision_class='execution' ∧ actually_executed=True):账本记事实,段判断
#   不是事实行的义务(与闸门 1 / 15 同法理 · 豁免不得扩类);传了照记,不核一致性。
# ⚠️ 刻意不做:0-LLM 数字阈值自动否决(DEC-218 D0「唯一刻意不做的」)—— 段是 LLM 判断,
#   闸只核「有没有答、动作是否与段一致」。
# ⑧-2(2026-09-05):两槽同进必答集 —— am 答「昨夜段是否仍成立」,升级 distribute 单向(`_gate_cycle_phase_ratchet`)。
_CYCLE_PHASE_REQUIRED_TASKS = frozenset({"daily_council", *_INTRADAY_REVIEW_TASKS})

COURT_LIGHT_ACTIONS: frozenset[str] = frozenset({"observe", "reject"})


# rule:content.five_piece_gate
def is_court_light_verdict(
    task_id: str | None, domain: str | None, action: str | None, decision_class: str | None
) -> bool:
    """庭对候选票的观察 / 否(纯函数 · DEC-327 A-3)· `decision_class` 未传按候选裁决算(写库前映射矩阵才推出)."""
    return (
        task_id == "daily_council"
        and domain == "stocks"
        and str(action or "") in COURT_LIGHT_ACTIONS
        and decision_class in (None, "candidate_verdict")
    )


def _court_light(input_data: Any, decision_class: str | None = None) -> bool:
    """写库前各闸用的同一判定(`decision_class` 传了用推导值 · 没传用入参值 · 测试替身没这几个属性按 None)."""
    return is_court_light_verdict(
        getattr(input_data, "task_id", None),
        getattr(input_data, "domain", None),
        getattr(input_data, "action", None),
        decision_class
        if decision_class is not None
        else getattr(input_data, "decision_class", None),
    )


# ⚠️ DEC-082 钦定(2026-05-25)· task_id 白名单 enforce(闸门 10):只有真正持有裁决/记录权的
#   task 才能写 PG decisions 表;中间环节一律走 record_intraday_analysis 写数据/证据/候选
#   (真因:5/25 R4 5 round 串行写入 · holdings 被 phantom cascade 污染 · 详 DEC-082/084/085)。
#   phantom cascade 第一道防御 = DEC-081 actually_executed=False guard,本闸是第二道。
# ⚠️ 现役白名单 = v6 拓扑 5 名(2026-08-27 v6-C B1 收口 · 词表见 v6-construction/INTERFACES §1):
#   v6 删任务 dossier_pipeline / dossier_pipeline_rush 同批移除(任务已删 · 功能迁移清单随
#   切换 DEC);v6 新任务不入册——mainline_review 研判场只产地图(走 record_active_direction ·
#   同 industry_chain_research 先例)、premarket_briefing 盘前会读产物渲染不裁量、
#   deep_memo_batch 备忘批走 record_dossier 写口(拍板 #13/#14)——买入裁决权唯一归
#   daily_council(DEC-171 §6 · 裁决一次成庭)。
#   历史沿革(v7 17→v8 10→…→v4 7→v6 5)走 git 与 DEC-082/084/085/112/163/171 档案(铁律 40.5)。
#   PG 历史行与读侧合法性不受影响(白名单只管写入侧);任何残留脚本用旧名写 decisions
#   会被本闸当场拒绝 —— 这正是要的效果。
_RECORD_DECISION_WHITELIST: frozenset[str] = frozenset(
    {
        "user_dialogue",  #用户真买卖对话(actually_executed=True · eod_log 也借此名义写)
        "weekly_review",  # 周日晚 周会(念读数 · 只提案不裁 · DEC-226;影子账本记分 v6 #10)
        "daily_council",  # 裁决庭(事件驱动 · 最早 23:00 · 夜里定战略 · 作战计划裁决段 · DEC-283 K1)
        "overnight_sentinel",  # 06:15 隔夜哨兵(白名单否决 · 断流日 sentinel_fallback 代产保护预案时写)
        "endgame_plan",  # 14:00 尾盘预案(轻裁 · t1 受限产单权照旧 · DEC-199)
        "endgame_plan_am",  # 10:00 盘中复核 am 槽(DEC-218 ⑧ · 同 spec · 棘轮 · 零买入 · DEC-244 D5 撤 C4b 窄口)
    }
)


# ────────────────────────────────────────────────────────────
# 2 · pydantic DecisionInput(5 道闸门 hard-code)
# ────────────────────────────────────────────────────────────


def desk_self_arm_leg_ok(
    trig: dict[str, Any], *, task_id: str | None, source: str | None = None
) -> tuple[bool, str]:
    """作战台 self-arm 的一条可执行腿能不能挂(纯函数 · 闸门 15b 用)⇒ (放, 为什么拒).

    🔴 W4d 回修 F6 · 回修二 G4 ①(评审 R1-4):与台账 `trigger_ledger._arm_one` **同一个口径** —— 写方取法同
    `arm_from_jsonb`(`trig.armed_by` 缺 ⇒ 本决策的 task_id · 再归一 `normalize_armer`);腿型在 `BUY_LEG_KINDS`
    ⇒ 不看文案一律拒;否则 `judge_leg_side({tier, leg, armed_by, arm_side=arm_side_of(文案), action_on_fire})`
    判成 sell 才放 · buy 拒 · unknown 拒。两处放行的集合相等(用例并排钉),不会出现「15b 放了、台账拒了」。"""
    from src.db.trigger_ledger import BUY_LEG_KINDS, arm_side_of, judge_leg_side, normalize_armer

    fire = trig.get("action_on_fire")
    leg = trig.get("leg")
    armed_by = normalize_armer(str(trig.get("armed_by") or task_id or source or "manual"))
    if str(leg or "") in BUY_LEG_KINDS:
        return False, (
            f"是入场腿型 {leg!r}(买入腿 · 不看文案)⇒ 拒:🪦 可执行买入腿已退役(DEC-338)· 白天买入走 desk_entry 指令"
        )
    v = judge_leg_side(
        {
            "tier": "executable",
            "leg": leg,
            "armed_by": armed_by,
            "arm_side": arm_side_of(fire),
            "action_on_fire": fire,
        }
    )
    if v.side == "buy":
        return False, (
            f"判成**买入**方向的执行档腿(action_on_fire={fire!r} · 判据 {v.basis})⇒ 拒:🪦 可执行买入腿已退役(DEC-338)——"
            "白天买入一律 reason_class='desk_entry' 指令,成交后的保护腿由出场结构给;这条要是卖出腿,文案写明卖出"
            "(action_on_fire 含 sell / 卖 / 止损 / 离场 …)"
        )
    if v.side != "sell":
        return False, (
            "可执行腿判不出方向(action_on_fire 为空 · 腿型不是卖出腿 · 写方不是只产卖出腿的那几位)⇒ 拒:"
            "卖出腿写 action_on_fire='sell'(或用卖出腿型);作战台的可执行腿只收卖出腿"
        )
    return True, ""


class DecisionInput(BaseModel):
    """record_decision MCP 输入契约 · P0-1 schema 第 8 节钦定 · 5 道闸门 hard-code.

    DEC-008 严格性钦定:extra='forbid' 防 LLM 真 fork 时拼写错字段静默丢失
    (审计 Agent 4 真核 P0 钦定 · 2026-05-10 真核加固)

    2026-05-13 真核 P0 治本(DEC-065 Day 4 续 · cross-cutting bug 修复):
    - stock_code: str → str | None(改 Optional · 期货 task 真核传 None)
    - 加 symbol Optional(期货代码 · max_length=20 · 不限格式 · 走 source_chain JSONB)
    - model_validator 真核强制:
        domain='stocks' → stock_code 必填(走 stocks 表 + FK)
        domain ∈ ('commodity_futures','lh_pig') → symbol 必填(stock_code 应空)
    - alembic 0011 配套(decisions.stock_code NOT NULL → NULL)
    """

    model_config = ConfigDict(extra="forbid")

    # 基础字段
    stock_code: str | None = Field(
        None, min_length=6, max_length=6, pattern=r"^[0-9]{6}$"
    )  # stocks domain 必填(走 PG decisions.stock_code · 6 位纯数字 + FK→stocks.code)
    stock_name: str | None = Field(
        None,
        max_length=50,
        description=(
            "DEC-085 v8 NEW(2026-05-28 · Step 7)· 股票名(可选传)· "
            "若提供 · 闸门 12 真核 verify 跟 stocks.name 一致 · 防 LLM 反推 name 错配 · "
            "你的 name 走 mcp__china-invest-ledger-read__list_active_holdings(DEC-265 · 原 holdings-read 前缀已并入 ledger-read) 返字段 name "
            "OR mcp__china-invest-china-market__get_realtime_quote_extended(codes=[...])"
        ),
    )
    symbol: str | None = Field(
        None, min_length=2, max_length=20
    )  # 期货代码(commodity_futures/lh_pig domain 必填 · 走 source_chain.symbol JSONB · 不限格式 · 真核兼容 LH2511 / IF2509 / m2509 / cu2509C70000 期权 等)
    action: ActionLiteral
    price: float | None = None
    executed_at: str | None = Field(
        None,
        description=(
            "🔴 #787(2026-10-02)· **真实成交时刻**(ISO · 北京 · 如 `2026-09-29T10:12:00+08:00`)· 只对成交事实回报"
            "(`decision_class='execution'` ∧ `actually_executed=true`)有意义:落 `update_log`(audit=fill_executed_at),"
            "成交 → 预案连线按它的**日期**找窗口内候选;不传 = 按录入时刻(09-29 实证:上午成交 14:59 录入,账上成交时刻就是 14:59)。"
        ),
    )
    quantity_pct: float | None = Field(
        None,
        ge=0,
        le=1,
        description=(
            "⚠️⚠️⚠️ **必须 小数 0-1 · NOT 百分比 0-100** ⚠️⚠️⚠️ · "
            "⭐ 2026-07-19 P2-6 口径拆分(两义性治本 · 按 action 分口径):"
            "① **买入类(buy/add/conditional_buy 等)= 账户权益占比**(8% 持仓 → 0.08)· "
            "② **trim/reduce 减仓类 = 本次仓位减幅**(减掉现有仓位的 30% → 0.30 · 减半 → 0.50 · "
            "NOT 减仓后剩余的权益占比;减到目标权重请另传 target_position_pct · 系统按 "
            "(before−target)/before 优先归桶)· "
            "例:半仓 → 0.50(NOT 50.0)· 全仓 → 1.0(NOT 100.0)· "
            "trim 映射 PG action_type:<= 0.30 → reduce_30 / > 0.30 且 < 1.0 → reduce_50 / "
            ">= 1.0 → clear(position_before+target_position_pct 齐备时按派生减幅归桶 · qty 仅 fallback)· "
            "**输入 > 1.0 直接 reject · 看似 100x 错位** · "
            "audit B6(2026-05-10)+ Phase 3.3 Bug 3 fix(2026-05-11)+ P2-6 口径拆分(2026-07-19)"
        ),
    )
    quantity_shares: int | None = Field(
        None,
        description=(
            "真实成交股数(DEC-132 C2c)· 写 holdings.quantity_shares 供占比派生[市值÷账户权益]。 "
            "🔴 **成交事实回报的买入侧必填 >0**(`decision_class='execution'` ∧ "
            "`actually_executed=true` ∧ buy 类 · PLAN 1.7 / DEC-210):缺了占比只能沿 "
            "`position_size` 这个**意图列**假派生(不随行情变),kill 条件与集中度都会对着假数判。 "
            "建议侧(未成交)与卖出/减仓侧不必传(后者按持仓真股数结算)。"
        ),
    )

    # 闸门 1 · 反偷懒五件套**内容门**(🔴 口径变更日期 2026-10-14 · DEC-287 E-2 · 哲学 2 从数量格改内容门)
    # ⚠️ DEC-163 Q2b(2026-07-12 · 哲学 2 修订用户拍板)· 字段级 Optional 但**条件必填**:
    # decision_class != 'execution'(分析判断类)→ _gate_1_five_piece_conditional;仅 execution 成交事实回报豁免(落 NULL 不编造)。
    # 分析判断永不豁免,豁免不得扩类。内容门:reasons ≥1 条且每条带来源标签(与 A2 同一把尺 `_A2_SOURCE_RE`)·
    # falsification ≥1 句 ∨ verdict_falsifier 结构化 · citations ≥1 条(A1 真伪核保留)· training_data_pct 可选忽略(照存不核)。
    # 旧「3-5 条 / ≥50 字 / 四类各 ≥1 / training_data_pct」是数量格:1,040 条规则里证据门不对称,缩手零成本(DEC-287 §0)。
    confidence: int | None = Field(None, ge=1, le=10)
    reasons: list[str] | None = Field(None, min_length=1)
    falsification: str | None = Field(None)
    citations: dict[str, Any] | None = Field(None, min_length=1)
    # B.12-7(评审 L-3):E-2 原文「删 training_data_pct」—— 字段留作 A2 自报对照(照存不核),不再用 <0.10 拦;只核是 0~1 的小数形
    training_data_pct: float | None = Field(None, ge=0, le=1)

    # ⚠️ DEC-163 批 1 NEW(2026-07-12)· 决策分类(度量卫生地基)
    decision_class: DecisionClassLiteral | None = Field(
        None,
        description=(
            "DEC-163 决策分类四选一(可选传 · 不传由代码按映射矩阵推导):"
            "'candidate_verdict'(漏斗/分析任务对非持仓标的)· "
            "'portfolio_action'(对持仓标的的判断)· "
            "'execution'(直报成交事实 · 必须 actually_executed=true 且 "
            "source ∈ {user_dialogue, live_trading} · 豁免五件套[成交事实不编造信心与证伪])· "
            "'forecast'(2026-09-07用户拍板 · 裁决庭(略):不受 T≤10 / early_markup 约束时"
            "「我猜明天最大概率大涨的是谁」· action='observe' + stock_name 真核 + 五件套 · "
            "不进扳机 / 下注单 / 候选面 · 周会按 T+1 / T+5 对照 = 给前置条件一把尺)"
        ),
    )
    # ⚠️ DEC-163 批 1 NEW(2026-07-12)· 下注单目标权重(DEC-159 qty_pct 扩展不推翻:
    # quantity_pct=本次动作增量 · target_position_pct=该标的目标总权重[决策层权威]·
    # position_after 退役为派生展示)· 同款 100x 守卫
    target_position_pct: float | None = Field(
        None,
        ge=0,
        le=1,
        description=(
            "⚠️ 目标总权重(该标的占账户权益的目标比例)· **小数 0-1 · NOT 百分比** · "
            "例:目标 15% 仓位 → target_position_pct=0.15(NOT 15.0)· "
            "与 quantity_pct(本次动作增量)正交:'加到 15%'→ target=0.15 + qty=增量差 · "
            "daily_council 下注单/持仓管理必带(幂等 · 治同日反向搓单)"
        ),
    )
    # ⚠️ DEC-163 批 1 NEW(2026-07-12)· 反向证据(Q2c:达标未下注必附 · 反向证据门落库)
    disconfirming_evidence: str | None = Field(
        None,
        description=(
            "反向证据门落库(DEC-134 / DEC-163 Q2c 语义 · 判据 DEC-218 D0):"
            "达标却缩手时必传最强反方证据(具体数据,不是'不确定')—— 两种情形:"
            "① 你自己判 cycle_phase='early_markup' 却 action='observe' / 'reject'(`_gate_disconfirming_evidence`);"
            "distribute 不施(派发段缩手是正解);按当夜预裁行三个机械事实开口的那一种 DEC-338 起已删(不再拦);"
            "② 🔴 闸门 20g(2026-10-07):daily_council 候选裁决的当夜机械预裁段 = early_markup,你改判 unknown / accumulate"
            "(改段 = 缩手 · 反证全是月 / 季慢尺度也拒收,同意机器段按下注单裁;慢尺度只印读数不减档 · DEC-287 E-3)· "
            "对称于 falsification(买入侧证伪)"
        ),
    )
    # ⚠️ 0130 阶段 0 A 项 NEW(2026-08-15)· 可证伪声明回路 · **expand 段:optional**
    # 真核动机:`falsification` 7 月起 636/648 已填、均长 358 字、带 ①②③④ 编号子句,
    # 而 `recommendation_outcomes.hit_falsifiable` **82 行全 NULL —— 从上线起没有任何东西判过它**。
    # 🔴 不做散文解析(低召回会在台账上伪装成已覆盖 · 铁律 39)⇒ **在写入时要结构**。
    # contract 段(转 required)等填充率稳定后再走,届时同步本注释。
    falsification_clauses: list[dict[str, Any]] | None = Field(
        None,
        description=(
            "可证伪子句的**机器可判版**(与 falsification 散文并存 · 散文不变)· 每条:"
            "{clause_no:int, text:str, due_days:int, condition:{metric,op,value,"
            "window_days?,consecutive?,aggregate?,anchor?}} · "
            "metric ∈ close|pct_chg|amount_yi|turnover_rate|ret_from_anchor_pct(白名单外判 undecidable)· "
            "**判不了的条件照样传**,给 {mechanical:false} 即可 —— 它会被计入「能力边界」而不是被丢掉。"
            "例:「收盘连续 2 日站不回 255.90」→ "
            "{clause_no:1, text:'...', due_days:10, condition:{metric:'close',op:'<',"
            "value:255.90,consecutive:2,window_days:10}}"
        ),
    )
    # ⚠️ DEC-170 U5 NEW(2026-07-25)· 叠加冷却门增量证据(闸门 17 · 同标的当日第 2+ 次买入侧必填)
    incremental_evidence: str | None = Field(
        None,
        description=(
            "DEC-170 U5 冷却门(闸门 17):同标的**当日(北京日界)第 2 次及以上**买入侧决策必传——"
            "较当日前次新增了什么事实(新价格结构 / 新资金证据 / 新公告催化,不是复述原论点)· "
            "同时 parent_decision_id 必须指向当日前次买入侧决策 · 治账本实锤单日叠加"
            "(富创 7 次 / 某股 4 次 conf10 破位逆势叠加 = 周 N 净值首因)· "
            "当日首次买入侧不需要传 · decision_class='execution' 成交回报豁免闸但计数"
        ),
    )

    # 闸门 2 · 数据源分级
    data_source: DataSourceLiteral = Field(
        ...,
        description=(
            # ⚠️ DEC-173 批4:旧文案被一次批量替换弄坏了(通篇「真核 reasoning 真核**真核 source」
            # 这类断句),LLM 读不出语义。重写为可读文本,规则本身一条不减。
            "⚠️ **Literal 四选一 · 禁自造字符串**:"
            "'mcp_real'(本轮现调 MCP 拿到的实时数据 · L1-L3 新鲜档)· "
            "'llm_generated'(LLM 推理产出 · 没有外部数据源背书)· "
            "'manual'(用户手动输入 · 离线场景)· "
            "⭐ 'evidence_pack'(**DEC-173 批4 新增**:主要依据是当日物化证据包/深页 —— "
            "DEC-171 起这是裁决庭的主路径。此前没有对应枚举,只能硬塞 mcp_real,"
            "事后分不清「读了哪天的包」和「现场调的 MCP」)· "
            "**禁自造**(如 'china-invest-china-market+alt-data')· 自造 = schema 校验 fail 直接拒收。"
        ),
    )

    # 闸门 3 · 实盘 vs 建议分流
    source: SourceLiteral
    captured_from: str = Field(..., min_length=1)
    # ⚠️ 2026-07-19 P2-8(拍板⑦批)· 原 max_length=500 硬拒收 → 服务端安全截断(留痕不静默):
    # spec 已教「≤500 字」但 LLM 数不准(周内 35 次验证拒收 · 裁决庭反复重试烧额度)· 本字段纯
    # 记录件(source_chain JSONB 存 · 全仓无下游判断消费)→ >500 截 495+'…[截断]' 标记存 ≤500 ·
    # advisory_notes 记原长 · 截断逻辑见 _truncate_raw_dialogue_excerpt(model_validator)。
    raw_dialogue_excerpt: str = Field(
        ...,
        description=(
            "对话摘录(≤500 字 · 超长服务端自动截断存 500 字含 '…[截断]' 标记 + advisory 留痕原长 · "
            "P2-8 2026-07-19 · 摘录本义即节选 · 不再硬拒收)"
        ),
    )

    # 闸门 4 · 错误事后 flag
    user_feedback: str | None = None

    # 闸门 5 · 跨域 query 拒绝
    domain: DomainLiteral

    # DEC-072 加(2026-05-18)· watch_add 候选池 source · 默认 None → dispatch fallback 'system'
    candidate_source: CandidateSourceLiteral | None = Field(
        None,
        description=(
            "DEC-072 NEW(2026-05-18)· 候选池 source enum 11 选 1 · "
            "action='watch_add' 时映射 candidate_pool.source · "
            "默认 None → dispatch 时 fallback 'system' · "
            "Cowork user_dialogue 源建议传 'user_self'(用户自选股语义)· "
            "取值以代码 CandidateSourceLiteral 为准(15 值):user_self / user_friend / system / "
            "weekly_screen / r1_early / sunday_briefing / narrative_radar / earnings_pivot / "
            "industry_chain / leader_channel / intraday_catalyst / footprint_discovery / "
            "project_dialogue / scheduled_task / artifact_recorder"
            "(仍在写入的只有 system / footprint_discovery / industry_chain / user_self · #538;"
            "其余 source 的写方已退役,传它们只查得到历史行)"
        ),
    )

    # DEC-085 v8 NEW(2026-05-29 · Step 25 审计修)· watch_add 时透传 candidate_pool 早期标
    entry_stage: str | None = Field(
        None,
        description=(
            "DEC-085 v8 · 候选股题材生命周期阶段(watch_add 时落 candidate_pool.entry_stage)· "
            "6 stage:stage_1_germination / stage_2_diffusion / stage_3_main_rise / "
            "stage_4_division / stage_5_decline / stage_6_recurrence · 校验在 candidate_pool._add_raw"
        ),
    )
    early_signals: dict[str, Any] | None = Field(
        None,
        description=(
            "DEC-085 v8 · 早期信号证据包 JSONB(watch_add 时落 candidate_pool.early_signals)· "
            "例:{'q1_yoy_pct': 600, 'mcap_yi': 134, 'southbound_30d': 1.2, 'lhb_first': true}"
        ),
    )

    # P1-3 stub(2026-05-09 加 · ship 后第 31 天激活)
    calibrated_by_history: str | None = None

    # 可选 · Cowork 对话回链
    cowork_output_link: str | None = None

    # 可选 · 数据时效栈层(P0-1 9 层时效栈 R36)
    data_freshness_layer: str = Field("L1", max_length=10)

    # DEC-075 NEW(2026-05-21)· lineage chain query 走列(alembic 0020 加)
    task_id: str | None = Field(
        None,
        max_length=100,
        description=(
            "DEC-075 NEW(2026-05-21)· cron task 标识 · 现役白名单见闸门 10 "
            "(daily_council / endgame_plan / overnight_sentinel / weekly_review / user_dialogue)· "
            "lineage chain query_decisions(task_id=...) 走此列 · 跟 intraday_analysis.task_id 平齐"
        ),
    )
    parent_decision_id: str | None = Field(
        None,
        description=(
            "DEC-075 NEW(2026-05-21)· 上游决策 UUID 字符串 · FK self · "
            "overnight_sentinel 综合 R4 round 上游时填上游 decision_id · 机械追溯 lineage"
        ),
    )

    # ⚠️ DEC-161 F4 NEW(2026-07-11)· skill 加载可验证化(轻量机器闸)· LLM 自报本轮真实加载的
    # skill 名单 · 治 §13.1 声明层双向失真(实调 cluster 声明 0 / stub 步骤标题被照抄进 citations
    # 虚报)· 走 source_chain JSONB 暂存(不落 PG 新列 · 无 migration · _DECISIONS_INSERT_COLUMNS 不变)·
    # postflight 侧读回 vs 任务应调集合软核对(src/scheduler/skills_manifest.py)。可选默认 None 向后兼容。
    # 重大变更需用户当场拍板 · 不允许凭感觉删除 · 详见 DEC-161-PLAN §13.1 F4
    skills_invoked: list[str] | None = None

    # DEC-078 NEW(2026-05-23)· phantom_purge action 必填 · 清 holdings.cost_basis_history 某 entry
    phantom_decision_id: str | None = Field(
        None,
        description=(
            "DEC-078 NEW(2026-05-23)· phantom_purge action 必填 UUID 字符串 · "
            "holdings.cost_basis_history 内要清除的 phantom decision_id · "
            "执行后 cost_price + position_size 按剩余 entries WAC 重算 · "
            "若剩 0 entries 走 holdings._close_raw · 防 LLM 误传:phantom_decision_id 不在 history → raise · "
            "其他 action 必须 None(闸门 6 拦)· "
            "真用场景:5/19 evening 推 LLM phantom decision用户未真买 · 5/22 broker reconcile 才发现 · 调本 action 干净清"
        ),
    )

    # DEC-078 NEW(2026-05-23)· short_sell 必填 broker 融券负债 notional · 其他 action None
    short_notional: float | None = Field(
        None,
        ge=0,
        description=(
            "DEC-078 NEW(2026-05-23)· short_sell action 必填 · broker 融券负债 notional(元)· "
            "如沪电 5000 short @ N → short_notional = 570485 · "
            "其他 action 必须 None(闸门 6 拦)· holdings.short_notional 列存"
        ),
    )

    # ────────────────────────────────────────────────────────────
    # DEC-079 P0-09 NEW(2026-05-23)· 10 高价值核心字段
    # A4 audit:record_decision INSERT 只 15/75 列 · 60 列 silent NULL · 18.7% 兑现
    # 治本(80/20):ship 10 核心字段 + 剩余 26 字段写 SYSTEM_NOW follow-up
    # 全 Optional · default None · 老调用 100% backwards compat · 新调用可选填
    # ────────────────────────────────────────────────────────────

    # 反偷懒五件套深度(P0-1 钦定 · LLM 决策核心论点)
    thesis_statement: str | None = Field(
        None,
        max_length=2000,
        description=(
            "DEC-079 P0-09 NEW(2026-05-23)· 决策核心论点(1-2 句话总结) · "
            "如 '中芯 PCB AI 主线龙头 5/22 真封涨停 · 主力净流入 +792 亿 · 减半仓兑现'"
        ),
    )
    pillars: list[str] | None = Field(
        None,
        max_length=10,
        description=(
            "DEC-079 P0-09 NEW · 支撑论点的 3-5 个支柱(超出 reasons 的深度展开 · jsonb array)"
        ),
    )
    risks: list[str] | None = Field(
        None,
        max_length=10,
        description=(
            "DEC-079 P0-09 NEW · 风险列表 3-5 条(jsonb array · 跟 falsification 不同 · risks 是可知风险 falsification 是 unknown unknowns)"
        ),
    )
    catalysts: list[str] | None = Field(
        None,
        max_length=10,
        description=(
            "DEC-079 P0-09 NEW · 催化剂列表(jsonb array · 上涨/下跌触发事件 · 如 '5/27 鲍威尔讲话'/'6/15 业绩预披'/etc)"
        ),
    )

    # 决策质量评估(P0-1 钦定 · LLM 自评 + 历史 outcome 跟踪)
    scorecard: dict[str, Any] | None = Field(
        None,
        description=(
            "DEC-079 P0-09 NEW · 多维度评分 jsonb · 如 {'fundamental': 8, 'technical': 7, 'sentiment': 6, 'risk_reward': 9}"
        ),
    )
    decision_quality_score: int | None = Field(
        None,
        ge=1,
        le=10,
        description=(
            "DEC-079 P0-09 NEW · LLM 自评本决策真核质量 1-10 · 跟 confidence 不同 · "
            "confidence 是预测信心 · quality 是分析过程完整度(走 5 件套 / 5 round / D8.1 三件套等)"
        ),
    )

    # 时效栈快照(D8.2 9 层时效栈钦定)
    data_timeliness_snapshot: dict[str, Any] | None = Field(
        None,
        description=(
            "DEC-079 P0-09 NEW · L1-L9 9 层时效栈快照 jsonb · "
            "如 {'L1_mcp_realtime': 5, 'L2_daily_pg': 12, 'L3_history_pg': 8, 'L7_training_data': 0} · "
            "数字 = 引用该层数据条数 · L7 训练数据应 0(铁律 12)"
        ),
    )

    # 🔴 **`kelly_fraction` 输入字段已删(DEC-208 · 2026-08-31)**
    #
    # 凯利公式随 **DEC-198**(2026-08-21 几何闸)退役,主算法换成
    # `风险预算 ÷ 止损宽度`(`analytics.position_sizing` · 公式里没有 p)。
    # 但这个 **input 字段连同它的 description 一直活着**,description 里写着
    # 「Kelly = (b*p − q) / b」—— **它每天都在教 LLM 算一个已经不存在的东西**。
    # 这是「退役了但还在教」最典型的形态:代码路径早就没有了,而**契约面还在**。
    # ⚠️ spec 层零引用(`cowork-projects-source` + `backups/skills_global` grep 全空)·
    #    近 60 天仅 1 行传过 ⇒ 删除面风险已核。
    # ⚠️ **DB 列 `decisions.kelly_fraction` 本批不删**(铁律 35 expand/contract):
    #    代码先停写 → Cowork app 重启 → 下一批才 drop。历史 2 行真值保留可读。

    # 历史 calibration(P0-1 钦定 · 跟 similar cases 对照)
    similar_cases_count: int | None = Field(
        None,
        ge=0,
        description=(
            "DEC-079 P0-09 · 同形态历史样本数 · 只认 `query_form_base_rate` 的有效样本(独立信号日 · DEC-309 ①);"
            "60 个十倍股案例只作研究层类比(方向图 / 立项),不进下注校准(DEC-283 K4)"
        ),
    )
    similar_win_rate: float | None = Field(
        None,
        ge=0,
        le=1,
        description=("DEC-079 P0-09 NEW · 历史相似 case 真核胜率 0-1 小数 · 0.65 = 65% 胜率"),
    )

    # ────────────────────────────────────────────────────────────
    # DEC-079 P0-09 follow-up NEW(2026-05-23 marathon Phase B1)· 剩 26 字段扩
    # PG schema 75 列真核 verify 真核已存在 · 不需新 alembic · 直接扩 pydantic + INSERT
    # 全 Optional · default None · 老调用 100% backwards compat · LLM 可选填
    # 70 列承诺 = 25(已 ship)+ 26(本扩)= 51 / 75 = 68% 兑现(剩 24 系统/审计列)
    # ────────────────────────────────────────────────────────────

    # 收益止损 5 · 决策回测 + 风险管理
    annualized_expected_return: float | None = Field(
        None,
        description=(
            "DEC-079 P0-09 follow-up · 年化预期收益(小数 · 0.25 = 25%/年)· "
            "对照 benchmark 真核算 expected alpha"
        ),
    )
    target_prices: dict[str, Any] | None = Field(
        None,
        description=(
            "DEC-079 P0-09 follow-up · 目标价位 jsonb · 如 "
            "{'bull_case': 200, 'base_case': 150, 'bear_case': 100, 'time_horizon_days': 60}"
            " · 交易几何形态 {'target': 62.9, 'entry': 45.6, 'stop': 40.2} 同样被认"
            "(rr_computed 机械复算取目标按 **realize_target(DEC-213 单键)→ base_case → target → 方向图**"
            " · 入场按 entry → 其余 entry_* 价键取最高(区间 / 双腿按最差成交)→ 收盘 · ISSUE-0821K / #672)"
            "· 🔴 三价必须是**终裁值**,被否决的旧锚禁留在载荷"
        ),
    )
    benchmark_snapshot: dict[str, Any] | None = Field(
        None,
        description=(
            "DEC-079 P0-09 follow-up · benchmark 快照 jsonb · 如 "
            "{'index': '沪深 300', 'index_value': 4112.90, 'snapshot_at': '2026-05-22T15:00+08:00'}"
        ),
    )
    stop_loss_trigger: float | None = Field(
        None,
        description=(
            "DEC-079 P0-09 follow-up · 止损价位(numeric · 元)· "
            "突破即触发 sell · 跟 max_drawdown_threshold 配合(后者按 pct)· "
            "⭐ 配 `stop_loss_basis` 声明**看盘中还是看收盘**(DEC-173 批4)"
        ),
    )
    stop_loss_basis: Literal["close", "intraday"] | None = Field(
        None,
        description=(
            "止损口径(DEC-173 批4 · 生死攸关的一层语义,别省)· "
            "'close'=**日收盘价**跌破才算触发(防 ATR 大的票被盘中插针扫损)· "
            "'intraday'=**盘中任一时刻**触及即触发。"
            "不传 = 未声明(账上记 unknown)· 消费侧按 **close** 执行(保守侧)。"
            "⚠️ 传了本字段就必须同时传 `stop_loss_trigger`(只有口径没有价 = 无意义)。"
        ),
    )
    buy_case: str | None = Field(
        None,
        max_length=2000,
        description=(
            "🔴 DEC-316 · 最强加强证据(观察 / 否这一侧的反向最强证据):反向证据门开口的 observe / reject 行"
            "(自判 early_markup 而缩手)**必填** —— 这只票最强的买入理由,"
            "只认硬事实与本票日尺度读数(筹码 / 资金意图 · 价量 · 板);群体基率不算;找不到写「已查 X 未见 Y」。"
            "白天转正条件写在 `observe_resolver`。落 source_chain JSONB。"
        ),
    )
    max_drawdown_threshold: str | None = Field(
        None,
        max_length=50,
        description=(
            "DEC-079 P0-09 follow-up · 最大回撤阈值(字符串描述 · PG col varchar)· "
            "如 '-15%' / '-20% trailing' / 'no_stop'(不止损)· 跟 stop_loss_trigger 配合"
        ),
    )

    # Brinson 4 · 业绩归因分解
    brinson_allocation_pct: float | None = Field(
        None,
        description=(
            "DEC-079 P0-09 follow-up · Brinson 配置效应(小数 · 0.02 = 2%)· "
            "选行业/板块对 portfolio 的贡献"
        ),
    )
    brinson_stock_pct: float | None = Field(
        None,
        description=(
            "DEC-079 P0-09 follow-up · Brinson 选股效应(小数)· 同板块内 vs benchmark 平均的 alpha"
        ),
    )
    brinson_timing_pct: float | None = Field(
        None,
        description=("DEC-079 P0-09 follow-up · Brinson 时机效应(小数)· 买卖时点贡献"),
    )
    brinson_sector_pct: float | None = Field(
        None,
        description=(
            "DEC-079 P0-09 follow-up · Brinson 行业效应(小数 · 跟 allocation 不同)· "
            "行业 beta exposure 贡献"
        ),
    )

    # Bayes 3 · 信心校准
    prior_confidence: float | None = Field(
        None,
        ge=0,
        le=1,
        description=(
            "DEC-079 P0-09 follow-up · Bayes 先验信心(0-1 小数)· "
            "决策前历史胜率/base rate · 如 0.55 = 55% 历史胜率"
        ),
    )
    posterior_confidence: float | None = Field(
        None,
        ge=0,
        le=1,
        description=(
            "DEC-079 P0-09 follow-up · Bayes 后验信心(0-1 小数)· "
            "结合本次 evidence 真核 update 后信心 · 跟 confidence 1-10 不同 · "
            "posterior 是 Bayes 框架真核值 · confidence 是 LLM 自评 1-10 truncated"
        ),
    )
    bayes_factor: float | None = Field(
        None,
        ge=0,
        description=(
            "DEC-079 P0-09 follow-up · Bayes factor(>1 = evidence 支持 hypothesis)· "
            "如 3.0 = 3x 倾向支持本决策 vs null hypothesis"
        ),
    )

    # FF5 3 · Fama-French 5 因子风险暴露
    ff5_exposures: dict[str, Any] | None = Field(
        None,
        description=(
            "DEC-079 P0-09 follow-up · FF5 5 因子 exposure jsonb · "
            "{'mkt': 1.2, 'smb': 0.3, 'hml': -0.1, 'rmw': 0.5, 'cma': 0.2}"
        ),
    )
    quality_factor: float | None = Field(
        None,
        description=(
            "DEC-079 P0-09 follow-up · 质量因子 exposure(numeric · 可负)· "
            "RMW = robust minus weak(ROE 高 - ROE 低)· 跟 FF5.rmw 独立 col 方便 query"
        ),
    )
    liquidity_factor: float | None = Field(
        None,
        description=(
            "DEC-079 P0-09 follow-up · 流动性因子 exposure(numeric · 可负)· "
            "Pastor-Stambaugh 流动性因子 · 越大越流动性敏感"
        ),
    )

    # 偏见 3 · 反共识 + 偏见检测
    contrarian_ratio: float | None = Field(
        None,
        ge=0,
        le=1,
        description=(
            "DEC-079 P0-09 follow-up · 反共识比例(0-1 小数)· "
            "1.0 = 完全反共识 · 0.0 = 跟共识完全一致 · 跟 skill-83 反共识 + skill-39 魔鬼代言配合"
        ),
    )
    consensus_score: int | None = Field(
        None,
        ge=0,
        le=10,
        description=(
            "DEC-079 P0-09 follow-up · 共识强度评分 0-10 整数 · "
            "PG col integer · 10 = 强共识 · 0 = 无共识 / 信息空白"
        ),
    )
    bias_flags: list[str] | None = Field(
        None,
        max_length=20,
        description=(
            "DEC-079 P0-09 follow-up · 偏见 flag list(jsonb array)· "
            "['anchoring', 'recency', 'confirmation', 'overconfidence', 'hindsight'] "
            "跟 skill-49 偏见检查配合 · LLM 自检列触发的偏见类型"
        ),
    )

    # 执行 outcome 3 · 决策落地跟踪
    actually_executed: bool | None = Field(
        None,
        description=(
            "DEC-079 P0-09 + DEC-081(2026-05-25)· 真核用户是否真核执行此决策(boolean)· "
            "True = broker 真买/卖 /用户confirm / 券商截图 reconcile · 触发 holdings dispatch · "
            "False = AI 推荐 / cron task /用户skip · ⭐ DEC-081 真核跳过 holdings dispatch · 只落 decisions · 防 phantom · "
            "None(默认) = 待确认 · 兼容老 callers · 仍 dispatch · "
            "cron LLM task 真核必传 False(SKILL.md DEC-081 hard rule)"
        ),
    )
    execution_gap_reason: str | None = Field(
        None,
        max_length=500,
        description=(
            "DEC-079 P0-09 follow-up · 决策 vs 执行差距原因(text)· "
            "actually_executed=False 时填 · 如 'price gap >2%' / 'liquidity insufficient' / "
            "'用户风险偏好 override'"
        ),
    )
    allow_duplicate: bool = Field(
        False,
        description=(
            "DEC-158 E2(2026-07-04)· 同日同票同向重复成交回报守卫的显式放行开关:"
            "actually_executed=True 且同 account+code+action 当日已有成交记录 → 默认拒收"
            "(防口头双录双扣现金)·用户当日真的分两笔买同一只 → 传 True 显式放行"
        ),
    )
    outcome_score: int | None = Field(
        None,
        ge=1,
        le=10,
        description=(
            "DEC-079 P0-09 follow-up · 真核 outcome 评分 1-10(PG integer)· "
            "事后真核 review 真核决策对错(跟 t1/t5/t20_return 配合)· "
            "10 = 完美决策 + 完美执行 · 1 = 完全错"
        ),
    )

    # collateral 5 · 仓位 + 账户快照 + 分析时长(原「Kelly leverage」已随 DEC-208 删)
    position_before: float | None = Field(
        None,
        ge=0,
        le=1,
        description=(
            "DEC-079 P0-09 follow-up · 决策前仓位(0-1 小数)· "
            "如 0.08 = 8% · buy 前 0 / add 前 0.05 / trim 前 0.20"
        ),
    )
    position_after: float | None = Field(
        None,
        ge=0,
        le=1,
        description=(
            "DEC-079 P0-09 follow-up · 决策后仓位(0-1 小数)· "
            "如 0.15 = 15%(add) · 0.10 = 10%(trim 后)"
        ),
    )
    # 🪦 `position_role` 入参随 DEC-340 删(2026-11-24 · 列冻结为历史列 · 见文件头 `PositionRoleLiteral` 那段)
    # DEC-111 U3 NEW(2026-06-03)· 产业方向血缘(漏斗2 在 active 方向内选股时记来源方向)
    direction_key: str | None = Field(
        None,
        max_length=128,
        description=(
            "DEC-111 U3 · 产业方向血缘 slug(落 decisions.direction_key · FK active_directions)· "
            "漏斗2 在某 active 方向内选出的推荐 → 记它来自哪条产业方向(如 'ai_compute_chain')· "
            "证伪仪器按 direction_key 分层算胜率(验 lead-lag edge · 漏斗推荐 vs ad-hoc)· "
            "方向外早期标 / 无方向 → 留 None(红线9 不排除方向外标 · 不强制每条都有方向)· "
            "闸门 13 校验:非 None 时必须 ∈ 当前 active 方向(active_directions.status='active')· LLM 不许瞎填"
        ),
    )
    # ⭐ DEC-198 补时间维度 + DEC-128 三轨解除(2026-08-29 ·用户拍板)
    realize_window_td: int | None = Field(
        None,
        ge=1,
        description=(
            "🔴 **兑现窗口(交易日)· 买入类 action 必填 · 上限 10**"
            " —— 我预期这笔在几个交易日内兑现。"
            "从买入日起算,`1` = 次日兑现(A 股 T+1 下最短)。 "
            "**为什么必填**:RR=(目标−入场)/(入场−止损) 里没有时间 —— 某股 XXXXXX 实测 "
            "RR 4.44 远超线,而同一笔在 60/250/500 天兑现年化是 +57%/+13.6%/+6.8%,"
            "RR 一动不动。答不出「什么时候推」的票如实标 observe(不硬凑买入侧)。 "
            "🔴 **唯一豁免 = 成交事实回报**(`decision_class='execution'` ∧ `actually_executed=true`):"
            "成交是已经发生的事实不是承诺 ⇒ **不填**(填了也不入库,回执会告诉你已丢弃)· "
            "要给这笔仓位一个承诺请另出一条 `portfolio_action` 行 · PLAN 1.7 / DEC-210。 "
            "🔴 **上限 10 个交易日(DEC-214 C-1 · 闸门 15 · 默认先验 · 可按推翻协议推翻 · DEC-289 P6)** —— 下注层的兑现窗 "
            "≤10 个交易日(谁来推、什么时候推);距点火天数与离点火位是另一回事:必答读数、不默认否决(DEC-298)。**兑现窗 >10 的论点是研究层资产**:"
            "走 `record_active_direction` 进方向图 + 武装点火触发器(advisory 观察腿),"
            "触发后再按兑现窗 ≤10 进机会法庭下注 —— 不是在这里把窗口填成 40。 "
            "RR 与保本胜率只印卡面与兑现腿,不是闸也不是排序键(DEC-218 D7)。"
        ),
    )
    realize_basis: RealizeBasisLiteral | None = Field(
        None,
        description=(
            "🔴 **兑现依据 = 谁来把价格推到目标 · 买入类 action 必填**。四选一,"
            "词表 = DEC-119 门槛① 原文四类催化剂(**不是新造的**,那条门槛写了 82 天没接线):"
            "`earnings_window` 业绩/预告窗(有确切日期)· "
            "`chain_leadlag` 产业链传导(上游/龙头已动 X 天,历史传导中位 Y 天)· "
            "`capital_accumulation` 主力建仓完成(筹码脚印:获利盘/筹码宽度/股东户数/缩量箱体 · 不含净流入 · DEC-212 §1.3)· "
            "`theme_ignition` 题材点火(第几天/第几棒)。 "
            "🔴 **到期未兑现**(DEC-214 C-4 · 四类同):**必办终态** —— 离场 `exit` / 以新判断续期 `renew_with_new_thesis` 二选一(不是必须卖 · 带新确认的续期不记失败 · DEC-289 P5)"
            "(「绝不因近期没翻倍砍仓」照旧)。 "
            "🔴 **改 basis = 记一次原 basis 失败 + 走新 basis 入场门槛重审** —— "
            "防「短线套牢改口叫长线」(与 DEC-128 转轨纪律同构)。 "
            "🔴 **唯一豁免 = 成交事实回报**(同 `realize_window_td`:execution 通道不填 · PLAN 1.7)"
        ),
    )
    # ══ 🔴 DEC-218 D0(2026-09-04)· 主力周期段 · 决策立场 = 主力视角 ═══════════════════
    cycle_phase: CyclePhaseLiteral | None = Field(
        None,
        description=(
            "🔴 **主力周期段(DEC-218 D0 · 决策立场 = 主力视角:每个买卖判断先答「主力周期的哪一段」)**。"
            "🔴 **DEC-287 E-1(2026-10-14):段位是必答判断,不是买入闸** —— 买入硬闸只有 红旗 hard / 程序底线 / 派发禁新买 三道;T≤10 与游资出口日是默认先验(DEC-289 P6 · 可按 `override_of` + `override_basis` 推翻)。"
            "四选一:`accumulate` 吸筹(利空满天飞、板块无人问津、筹码结实、前方有催化;方向图 + 观察腿照挂,**但不再拦买**:"
            "要买就带兑现窗 ≤10 的下注单要素照裁 · 写清为什么现在就是买点〔≥2 条读数〕)/ "
            "`early_markup` 拉升早段(点火后、散户尚未涌入;距点火天数与离点火位是必答读数 · DEC-298)/ "
            "`distribute` 派发(**必同传 `distribute_signal='line_state_confirmed'`** · DEC-312:这条线连续两日 ≥2 类成立〔H 高度断层 · B 广度收缩过半 · L 亏钱效应〔炸板率 / 跌停〕· M 昨停股今日亏钱〔溢价显著转负 / 大面〕〕· 第一天 = 线待分流 · 段写 unknown;依据引 ≥2 类本线读数;"
            "龙头断板 / 昨停溢价转负单独都只是一类读数 ⇒ **派发禁新买**;"
            "持仓侧必出终态:兑现腿上移 / 减仓议案 · DEC-253 P1;「连板高位 / 人气榜前列」是主升期的形状 · DEC-233)/ "
            "`unknown` 判不出(**可买**,但必带 `unknown_kind` + `unknown_resolver`「哪条读数成立就改判」· 20b / 20c)。 "
            "🔴 **买入类 action 必答**;只有 `distribute` 拒新买(闸门 20 · 派发禁新买);旧「买入必须 = early_markup」已随 DEC-287 E-1 退役 "
            "(实证:庭买单次日 N n=34 · observe N n=116 含 27 只涨停);**裁决庭(daily_council)每票必答**(候选票 + 持仓法庭每仓);"
            "其余任务可选。依据 ≥2 条读数写进 `cycle_phase_basis`(证据包 D0 行)。🔴 **拥挤读数不决定段位**(人气榜位次 · "
            "融资 5 日变动与 60 日分位 · 连板高度与 14 日炸板日数 · 龙虎榜游资出口 · 主力(超大+大)5 日净额 · 股东户数趋势 · "
            "获利盘 / 筹码宽度):它们进**仓位与止损**(缩仓位 / 收止损)—— 实证 AUDIT-2026-09-27 §N:派发 30 条里 20 条只靠它们判出,"
            "之后 t5 超额中位 +9.04%(DEC-253 P1)。⭐ 高潮龙头(DEC-272 ⑦ 通道开关不变 · DEC-298 R-3):climax 龙头机械段位印 unknown(机器不替你定段 · 预裁格带 🧯 过热五项读数)—— 它是**必答读数**,不默认否决、**不必走推翻协议**;要下注段可留 unknown(带 `unknown_kind` + `unknown_resolver`)或带读数改判。 "
            "首板日是点火不是派发;「无人问津」不能直接当买点(埋伏仓 1~4 周 alpha 为负 · DEC-214 §0)。 "
            "豁免 = 成交事实回报(`decision_class='execution'` ∧ `actually_executed=true` · 账本记事实,"
            "传了照记不核一致性)· 期货/生猪 domain 留 None(域隔离,传了拒收)。答不出写 `unknown`,不许凑。"
        ),
    )
    # 🔴 DEC-218 D0(2026-09-04 · 步 10)· 段的**依据**(≥2 条读数)结构化落 `update_log`,
    #    卡面「主力周期段:X · 依据 2 条」从这里取(执行卡 / 复核卡 / 就绪包持仓行)。
    #    ⚠️ 阶段 2 不在代码闸里强制 ≥2(那是 spec 三处必答的判据 · 首夜 N8 核终稿);
    #       这里只保证「答了就能被卡面看见」—— 与 `falsification_clauses` 同款「写入时要结构」。
    cycle_phase_basis: list[str] | None = Field(
        None,
        description=(
            "🔴 DEC-218 D0 · `cycle_phase` 的**依据读数**(≥2 条 · 每条一句带数字,取自证据包 D0 行:"
            "如 '人气#12(20d最好#5)' / '主力5d-1.20亿/派发3日于5' / '户数+11.2%(06-30→08-26·57d)' / '距点火2td pre5+8%')。"
            "落 `update_log`(audit=dec218_cycle_phase_basis)并印上执行卡 / 复核卡 / 作战台持仓行"
            "「主力周期段:X · 依据 n 条」。传了 `cycle_phase` 就该传它;答不出段的写 unknown,依据可空。 "
            "⭐ DEC-243 D2.1(2026-09-25):裁决庭的票若在当夜「机械预裁榜」上,写口**自动把机械默认行两条前置**"
            "(簇读数 / 龙头在位或断板 / 昨停溢价 / 本票角色与板 / 距点火 / D2)—— 你传的是**新增**读数;"
            "机器段位 ≠ 你的 `cycle_phase` 时,本字段**至少 1 条**(簇级软棘轮 · 裸改判拒收)。 "
            "🔴 DEC-313(2026-10-29):段位只在票级 —— 依据引「方向级段位」(方向拉升 / 方向派发 / 方向段 …)**一律拒收**;"
            "线 / 环节的状态可作背景,写明量级与日期(例「所属线 #492 · 分歧第 9 天 · 10-28」)。"
        ),
    )
    unknown_kind: Literal["data_gap", "judgment"] | None = Field(
        None,
        description=(
            "🔴 DEC-243 D2.2 · `cycle_phase='unknown'` 时**必填**(闸门 20b · stocks 域 · 成交回报豁免):"
            "`data_gap` = 判不出是因为**数据缺位**(资金流断供 / 筹码无行 / 红旗缺批 …)⇒ 必同传 `unknown_gap_sources` 点名缺的源;"
            "`judgment` = 数据齐全但**博弈读数互相矛盾**(分歧日 / 高潮日 / 读数两头)⇒ 不点源。"
            "两义分桶记账(周会 `query_decision_aggregates.unknown_kinds` 各桶 t5 · data_gap 桶随 W2 落地下降)。"
            "`cycle_phase` ≠ unknown 时传了忽略不落账。🔴 DEC-287 E-1:unknown 可买(买入类 + unknown 同样过本闸)。"
        ),
    )
    unknown_gap_sources: list[str] | None = Field(
        None,
        description=(
            "DEC-243 D2.2 · `unknown_kind='data_gap'` 时**必填 ≥1**:缺的输入源键,与证据包包头「输入覆盖表」的「输入类」列**同名**"
            "(price / basic / flow / flow_dc / margin / block / chip / holders / hot / lhb / lhb_seats / hot_money / limit / auction / "
            "footprint / pledge / survey / concept / sw / fwd / sys_eps / … 全集 = `src/core/coverage_keys.COVERAGE_INPUT_KEYS`);"
            "键外拒收(周会要按覆盖表对分母)。`judgment` 不点源(传了拒收);段 ≠ unknown 时忽略不落账。"
        ),
    )
    unknown_resolver: str | None = Field(
        None,
        description=(
            "🔴 DEC-257 · 候选裁决(`decision_class='candidate_verdict'`)`cycle_phase='unknown'` 时**必填**"
            "(闸门 20c · ≥15 字):**出现什么读数就能判** —— 至少一条「出现 X ⇒ 判 early_markup」或「出现 Y ⇒ 判 distribute」,"
            "X / Y 必须是次日机械面读得到的读数(价位 / 量比 / 板 / 簇读数 / 资金 / 公告 …),不许写「继续观察」。"
            "次晚庭先核它到没到(证据包「昨庭 unknown 解判读数」页);机器不另挂提醒腿(`unknown_pullback_watch` 2026-10-18 起停用),"
            "要挂观察腿自己按剧本写。段 ≠ unknown / 非候选裁决时传了忽略不落账。"
            "🔴 DEC-287 E-1(2026-10-14):unknown 不再拦买 —— 买入类 + unknown 同样必带本字段(「哪条读数成立就改判」是 unknown 下注的解判条件)。"
        ),
    )
    game_q: dict[str, Any] | None = Field(
        None,
        description=(
            "🔴 博弈四问(DEC-262 C6 · 🔴 DEC-287 M-4 2026-10-14:**daily_council 票级答了 cycle_phase 就必答 · 四键缺一拒收 · 无配额(原「两问有读数」要求退役)** · 闸门 20e):"
            "`{q1_who_made_this:'谁造成现状', q2_who_sells_to_me:'谁卖给我', q3_who_is_with_me:'谁与我同向', q4_who_takes_over:'谁来接'}`,"
            "每问一句**带读数**(F0 博弈格 / `query_game_state`:20 日买方 / 卖方身份 · 弱手接盘度 · 派发 / 建仓签名 · 回踩支撑方 · 上方筹码),"
            "答不出写 **`unknown · 缺 <哪条读数>`**(或 `unknown · 无读数:<原因>` · ≥`GAME_Q_MIN_CHARS` 字 · 含「缺」/「无读数」);裸 'unknown' / 缺键 / 未知键拒收。"
            "落 update_log(audit=dec262_game_q · answered = 非 unknown 问数)并印执行卡 / 复核卡。"
            "四问只在票级:`record_active_direction` 自 DEC-313 A-1 起停收 `game_q`(传了拒收 · 方向改答 `line_relations`)。"
            "词表单一出处 `src/core/game_questions.py`。"
        ),
    )
    verdict_falsifier: dict[str, Any] | None = Field(
        None,
        description=(
            "🔴 DEC-262 C1 · 候选裁决 `action ∈ {observe, reject}` **必填**(闸门 20d' · daily_council · stocks):结构化证伪子句,"
            "与 `record_trade_plan.falsifier` **同形同求值器**(`plan_falsifier.normalize_falsifier` / `judge_falsifier`):"
            "`{kind:'price', op:'close_above'|'close_below', value:<价>, consecutive_days?:1~5, text:'…'}` / "
            "`{kind:'leader_break', leader_code:'本票 6 位(DEC-312 只许本票 · 看线用 cluster_count)'}` / "
            "`{kind:'cluster_count', cluster_key:'…', min_n_up:<n>, direction?:'up'}`(🔴 R6:不写 direction = 跌破型 · 本线封板 < n 家即命中;"
            "`direction:'up'` = 上行型 · 本线封板 ≥ n 家即命中 —— 等线走强写上行型,上行型只在这里收,预案 / 买单 / 持仓拒)。"
            "语义 = 「出现什么就证明本次 observe / reject 错了」:上行(`close_above` / 家数上行型)= 该买没买;下行(`close_below` / 龙头断板 / 簇散)"
            "= 裁决依据被破;两种命中都进必办。写口过与预案同一个活性核(当晚已成立〔跌破型今晚已 < n · 上行型今晚已 ≥ n〕/ 离收盘 >±50% / 簇键不在主线页 ⇒ 拒收);"
            "20:14 与 kill 预核同班机械求值 ⇒ 命中行进次夜必办队列 `verdict_falsified`,庭必须给终态(改判 / 维持并写新读数)。"
            "买入类 / 持仓行 / 成交回报不收(传了忽略)。"
        ),
    )
    observe_resolver: str | None = Field(
        None,
        description=(
            "🔴 DEC-262 C1 · 候选裁决 observe / reject **必填**(≥15 字 · 同 20c 口径):**出现什么读数就该改判** —— "
            "读数须次日机械面读得到(价位 / 量比 / 板 / 簇 / 博弈行 …)。`cycle_phase='unknown'` 的行可与 `unknown_resolver` 同句(漏传时自动沿用)。"
            "次夜证据包「昨庭 observe / reject 复核」页把它与机械读数并排,价升 / 放量的票标 🔴 必答。"
        ),
    )
    # 🔴 DEC-253 P1(2026-09-27 ·用户拍板 A)· 派发必须落在三判据之一上(写口硬约束 · `_gate_distribute_signal`)
    distribute_signal: DistributeSignalLiteral | None = Field(
        None,
        description=(
            "🔴 DEC-253 P1 · `cycle_phase='distribute'` 时**必填**(stocks 域 · 成交回报豁免 · 机械预裁按本线线状态已判派发的票豁免;票级派发签名判出的不算 · DEC-314 A-2):"
            "🔴 DEC-312(2026-10-28)起派发 = **这条线自己的状态**连续两日 ≥2 类成立 ⇒ 传 `line_state_confirmed`:"
            "H 高度断层(线内今日最高封板 < 昨日且昨日 ≥2 板 · 有人接上高度 = 换龙 ⇒ 不成立)· B 广度收缩(封板家数 ≤ 昨日一半且昨日 ≥3)· "
            "L 亏钱效应(炸板率 ≥40% 分母 ≥5 / 线内跌停 ≥2)· M 昨停股今日亏钱(昨停溢价显著转负 / 昨日本线涨停今日大面 ≥2)(DEC-272 ② 口径);"
            "第一天 = 线待分流(段写 unknown + 解判读数 · 不新买)· 待分流后 <2 类且封板不少于昨日 = 再吸筹。"
            "`leader_break`(龙头断板)/ `limit_premium_negative`(溢价转负)单独只是一类 ⇒ 写口拒收;`leader_break_confirmed` / `follower_catchup` 旧值照收但同样要 ≥2 类读数。"
            "`cycle_phase_basis` 引 ≥2 类本线读数(带数字);依据引方向级段位一律拒收(DEC-313 · 段位只在票级)。"
            "拥挤读数(人气 / 融资 / 连板高度 / 炸板 / 游资出口 / 主力派发 / 户数 / 获利盘)不决定段位,进仓位与止损。"
            "段 ≠ distribute 时传了忽略不落账。"
        ),
    )
    # 🔴 DEC-218 ⑧-2(2026-09-05 · 步 10b)· 盘中复核两槽每个动作的依据类(闸门 21 必填 · 落 update_log)
    reason_class: ReasonClassLiteral | None = Field(
        None,
        description=(
            "盘中作战台两场(endgame_plan / endgame_plan_am)每个动作必带(闸门 21 · 规则键 desk.directive_basis):"
            "**买入**(新开与加仓)= `desk_entry`(basis_kind='discretion' + basis_readings 五行 · 或 basis_kind='user_insist' · "
            "不挂父决策 · 规则键 desk.buy_five_lines · 恐慌日的宽基同样:逆向账五行 · DEC-341);"
            "**卖出 / 做T** = `playbook_clause`(parent_decision_id = 持仓那条段 A 决策 + playbook_ref · 缺的五件套从父继承)或 "
            "`reading_shift`(剧本外卖 / 减 · 带时间戳读数);**非指令动作**五选一 pre_registered / hard_red_flag / distribution / "
            "carrier_conversion / upstream_fact_check,与 parent_decision_id 同带。其他 task 传了拒收。"
        ),
    )
    # 🔴 DEC-283(2026-10-11)· 盘中执行官指令的三个附带字段(只落 update_log · 不加列)
    playbook_ref: str | None = Field(
        None,
        max_length=80,
        description="playbook_clause 指令触发了夜里那一条的哪一款(持仓剧本 stop / falsification / sell_plan[i] / auction.* · 恐慌腿那条的条款)"
        "· desk_entry 买入不带",
    )
    arrival_id: int | None = Field(
        None,
        description="DEC-283 R9 · 本指令裁的是哪一次到价(desk_arrival_pending)· 带上 ⇒ 只推一张带机械到价事实的裁定卡",
    )
    offlist_code: str | None = Field(
        None,
        max_length=12,
        description="⛔ 已退役(DEC-287 D-2 拍板码 · 传了忽略不报错)",
    )
    # 🪦 DEC-287 D-2 清单外凭据 · DEC-289 P8 起退役(闸门 21 拒收 offlist_approved)· 参数留着只为旧调用不报错
    user_ack: dict[str, Any] | str | None = Field(
        None,
        description=(
            "🪦 已退役(DEC-289 P8)· 传了不落库 ·用户坚持买 / 卖走 basis_kind='user_insist'"
        ),
    )
    # 🔴 DEC-287 D-1(2026-10-13用户拍板 方案 C)· 执行官指令的依据类 + 读数(落 desk_directives.basis_kind / basis_readings · 印卡面 · 段 C 打分)
    basis_kind: Literal["hard_clause", "discretion", "reading_shift", "user_insist"] | None = (
        Field(
            None,
            description=(
                "执行官每条指令必带(规则键 desk.directive_basis):`discretion` —— 买入(reason_class='desk_entry')带五行"
                "(见 basis_readings · 规则键 desk.buy_five_lines);卖出带四样读数 + intent。`hard_clause` —— 只给卖出侧:引持仓剧本"
                "硬条款 stop / falsification / sell_plan[i] / auction.*(stop / falsification 另带 hard_condition 机器核)。"
                f"`reading_shift` —— 剧本外持仓卖出 · reason_class 同名 · ≥{READING_SHIFT_MIN} 条带 HH:MM 读数 · 只许卖 / 减。"
                "`user_insist` ——用户坚持而你判断不同:basis_readings 带 user_words(原话)+ desk_view(你的不同意见 · 带读数)· "
                "买卖都收 · 不要求五行 · 快核底线照拦(规则键 desk.user_insist)。"
            ),
        )
    )
    basis_readings: dict[str, Any] | list[Any] | None = Field(
        None,
        description=(
            "**买入五行**(reason_class='desk_entry' · basis_kind='discretion'):{entry_class ∈ 十五类(规则键 desk.entry_classes), "
            "line: {line_key: 'reason:<词>', readings: [读数≥1]}, stock: {role, cycle_phase, confirm_form, readings: [读数≥1]}, "
            "risk: {driver, window_td, size_note 用机器上限的几成 + 为什么}, counter: {reading: 读数, note}, "
            "distance: {vs_vwap_pct 距今日均价 %, vs_prev_close_pct 距昨收 %, vs_ignition_pct 离点火位 %, ignition_td 距点火几个交易日(整数 · 点火日当天 = 0 · 查不到点火事件写 null 并在 gaps 写缺 stock.dist_ignition_td), as_of?: 'HH:MM'(可带 · 三个百分数按那一拍核 · 最多落后成员表最新一拍 1 拍)}, first_seal?: {kind ∈ emotion / one_day_hot_money / "
            "hard_catalyst, hard_fact_id?}, gaps?: [{missing, instead}], confidence?: 1-10(与顶层 confidence 给其一)};每条读数 = {key 读数字典的键, v 值, as_of 'HH:MM', "
            "stance support / against} —— 写口逐条按那一拍的线表 / 成员表核事实(规则键 desk.cited_readings_checked · 不评价强弱)。"
            "**卖出** discretion ⇒ {tape_absorb, big_order_dir, sector_strength, order_book} 各一句带数字或时点 + intent 一句资金意图;"
            f"reading_shift ⇒ ['09:41 读数', …] ≥{READING_SHIFT_MIN} 条每条带时间戳;user_insist ⇒ {{user_words, desk_view}}"
        ),
    )
    hard_condition: dict[str, Any] | None = Field(
        None,
        description=(
            "DEC-287 L-3 · basis_kind='hard_clause' 引 stop / falsification 时必带:{op: below|above|close_below|close_above, value: 条款值"
            "(stop 须等于剧本 stop), observed: 盘中读数, at: 'HH:MM'} —— 写口机器求值,条件不成立拒收"
        ),
    )
    order_style: Literal["counterparty", "limit"] | None = Field(
        None,
        description=(
            "DEC-286 ⑤ · 指令的下单方式:`counterparty` 对手价(破位 / 开盘卖 / 不等反抽 / 跌破走 —— 价只作参考,别挂限价等价回来)· "
            "`limit` 限价(冲高 X 减半 / 到 X 兑现 / 回踩到 X 买)· 不填 = 卡面按限价印(≥ 卖价 / ≤ 买价)"
        ),
    )
    price_range: list[float] | None = Field(
        None,
        min_length=2,
        max_length=2,
        description=(
            "作战台指令 · 可下区间 [下沿, 上沿](执行官按盘口定宽度)· 买:股数 / 涨跌停按**上沿**核,price 可不填"
            "(写口置为上沿)· 卖:price 置为**下沿**(区间内都可卖)· 区间内成交 = 照做,区间外按最近一端记偏离 · "
            "止损 / 证伪仍是一条线(stop_loss_trigger · 不收区间)· 不给 = 旧单价写法"
        ),
    )
    range_direction: Literal["buy_once", "buy_split2", "sell_rebound", "sell_spike"] | None = Field(
        None,
        description="配 price_range:买 = buy_once 一次 / buy_split2 分两笔 · 卖 = sell_rebound 反抽卖 / sell_spike 冲高卖(缺 ⇒ 买一次 / 反抽卖)",
    )
    #: 写口内部:K6 继承上下文(工具层装 · 不来自调用方 · 不入库)
    desk_context: dict[str, Any] | None = Field(None, exclude=True)
    #: DEC-289 W19 · 写口内部(快核前算好的主动性分类 / 价位留痕 / 换车单号 · 不入库)
    desk_extra: dict[str, Any] | None = Field(None, exclude=True)
    #: 裁定 C14 · 写口内部:五件套里哪几项是机器从五行回填的(进指令账 `price_trace.five_piece_filled` 与审计行 · 不来自调用方)
    _five_piece_filled: list[str] = PrivateAttr(default_factory=list)
    # ══ DEC-244 D6(DEC-239 D6 · 2026-09-25)· 段 A hold 行的反死扛 / 反贪婪四档(机器守「连续 2 庭命中必出议案」的落点)══
    stubborn_grade: Literal["无死扛", "轻", "中", "重"] | None = Field(
        None,
        description=(
            "🔴 DEC-244 D6 · 段 A(daily_council)每仓 hold 行**必填**:skill-61 反死扛四档(无死扛 / 轻 / 中 / 重)。"
            "`中` / `重` = 命中;今夜命中 ∧ 昨庭同码也命中 ⇒ 闸门 22 查**今夜有没有议案载体**"
            "(`record_trade_plan(origin='position_court', side='reduce'|'sell')` 或 `set_holding_divergence(state='open')`);"
            "🔴 2026-10-14 起**只贴档不强制议案**(用户拍板 · W1-E E.1):没有载体 hold 行照收,回执 advisory 提示「连续两庭命中 · 建议出议案」"
            "并留痕 motion_missing;枚举外的档位值仍拒收。非 hold / 非段 A 传了忽略。"
        ),
    )
    greed_grade: Literal["轻度贪婪", "中等贪婪", "强烈贪婪", "顶部贪婪"] | None = Field(
        None,
        description=(
            "🔴 DEC-244 D6 · 段 A 每仓 hold 行**必填**:skill-62 反贪婪四档(按目标达成度 · 轻度 / 中等 / 强烈 / 顶部)。"
            "`强烈贪婪` / `顶部贪婪` = 命中,与 stubborn_grade 同闸(闸门 22)。"
        ),
    )
    stubborn_score: float | None = Field(
        None,
        ge=0,
        le=10,
        description=(
            "DEC-244 D6 · skill-61 五偏见综合(0~10 · 可选);≥ `hold_terminal.HOLD_MOTION_SCORE_MIN`(5.0)= 命中(与四档任一即算)。"
        ),
    )
    # ══ DEC-203 #276④ · 做T 隔离契约(2026-08-29 ·用户问出来的真风险)══════════
    t_isolated: bool = Field(
        default=False,
        description=(
            "做T 隔离(DEC-203)· `true` = 本条是**做T 腿**,不是一个新的下注承诺 ⇒ "
            "① **母单的 `realize_window_td` / `realize_basis` 一个字不改**(做T 不改变「谁来推、"
            "什么时候推」)· ② 盈亏**单独记账**,**不进母单的兑现命中率统计** · "
            "③ 本条自身**豁免**闸门 15 的「兑现窗口 + 兑现依据必填」(它没有新承诺要答)。"
            "🔴 不隔离的后果很具体:做飞了 3 天平掉会被记成「承诺 20 天提前兑现」,"
            "把周度校准**污染掉而且不可观测**(账面看是「我们兑现得很快」)。"
            "配 `t_parent_decision_id` 一起传,缺一即拒。"
        ),
    )
    t_parent_decision_id: str | None = Field(
        default=None,
        description=(
            "做T 腿指向的**母单 decision_id**(`t_isolated=true` 时必填)· "
            "母单的兑现承诺一个字不改 —— 本字段只是把做T 的盈亏挂回它,便于单独记账。"
        ),
    )
    # ══ DEC-289 P6 / P7-3 · 推翻协议(2026-10-16 · B 类预测型先验降为默认 + 可带证据推翻)══════
    override_of: list[str] | None = Field(
        default=None,
        description=(
            "🔴 DEC-289 P6 推翻协议 · 本条**推翻了哪几条默认先验**(闭集 `override_protocol.OVERRIDE_KINDS`):"
            "`bet_window`(兑现窗 >10 · 闸门 15 · 距点火天数与离点火位不在此列:必答读数、不必推翻 · DEC-298)· `breakout_quality`(突破腿资格:价在 MA20 下 / pre5 低于下限 · "
            "不推翻则突破腿自动降 advisory · DEC-298 起距点火 >10 与已离开点火位只印不降)· `climax_channel`(高潮龙头 · DEC-298 起不再默认否决 · 不必推翻)· `hot_money_exit`(游资出口日 · C8)· "
            "(原买区栏杆那一值 🪦 已退役 · DEC-338 起退出闭集:盘中买入不再核夜里的买区栏杆 · 新写入传了拒收并指路 · 历史行照读)· "
            "`new_burst_follower`(新爆线跟风:归属线今天涨停 ≥ 自身 20 日均 × 6 而本票不是龙头 / 前排 · 整链 1.9 · DEC-331)。默认照旧否决 —— 依据是平均结局,不是对每一只票的判决;"
            "**A 类底线(T+1 · 涨跌停 · 单只 25% · 持仓 4 · 环境档 · 停手线 · 止损下限 · 现金只印缺口不拦 DEC-296)· 红旗 hard · 派发禁新买不可推翻**。"
            "必配 `override_basis`;仓位照以损定仓,不另设上限;周会单列推翻单读数。不推翻就别传。"
        ),
    )
    override_basis: dict[str, Any] | None = Field(
        default=None,
        description=(
            "推翻依据 = `{readings: [{key, reading, source}, …], line_state: '…'}` —— readings ≥2 **类**独立的筹码 / 资金结构读数"
            "(key 闭集 `override_protocol.STRUCTURE_READING_FAMILY`:consensus_form 形态 · buyer_20d / buyer_5d / seller_20d / inst_seat / "
            "hot_money_seat 谁在里面 · lock_turnover / seal_ratio / open_times 锁没锁 · strong_hand_cost / chip_profit 成本 · "
            "retail_absorb_delta / margin_change 弱手 · large_order_net 钱往哪走;同一类两条不算独立)每条一句带数字的读数 + 来源;"
            "`line_state` = 主驱动 / 缝合主线不在退潮的那句读数(带数字 · 引证据包主驱动行的板块态或 `query_quick_review.line_state`);"
            "写口自动附机器读数 `machine_line_state`(缝合主线簇相位 + 主驱动板块态 · DEC-292),与你写的冲突照收、回执说破、周会单列。例:澳弘电子 10-14「buyer_20d 机构 +2.1 亿 [PG:stock_game_state_daily]」"
            "+「lock_turnover 换手 14% ≈ 自身 20 日中位 · 回撤 3% 收在高位 [PG:daily_basic_daily]」+ line_state「PCB 线 20 日新高占比 45% · 5 日资金 +12 亿」。"
        ),
    )
    # ══ DEC-289 P8 · 执行官 = 交易员(2026-10-16)══════
    substitute_of: str | None = Field(
        default=None,
        description=(
            "🪦 已退役(DEC-338):换车随夜里的替补名单一起退场 —— 盘中买入一律 reason_class='desk_entry' 五行;"
            "写口不再读这个字段(传了不生效 · 字段只为旧客户端留着)。"
        ),
    )
    rotation_of: str | None = Field(
        default=None,
        description=(
            "🔴 DEC-289 P8 · 换仓配对:本条买入与哪条卖出指令(decision_id · 完整 UUID 或 ≥8 位前缀)是同一次以弱换强。"
            "🔴 DEC-303 M1(2026-10-23):卖的是当日持仓剧本 thesis_holds=false 的仓、卖单申报价不高于现价 1%(现在能成交)、"
            "本单金额 ≤ 卖单金额(股数 × min(申报价, 现价))⇒ 净敞口不增,买腿**不受当日 / 周停手线与档位上限拦**"
            "(单只上限 · 持仓只数上限 · 快闸 · 冰点锁 · 所属线待分流 · 红旗 · 派发照核);不满足任一条 ⇒ 不享豁免、照常核(回执写原因)。"
            "现金不拦(DEC-296)· 先落卖单再落买单。"
        ),
    )
    # rule:reading.base_rate_standard_tool(盘中买单的次日分布只认标准工具那一行 · DEC-309)
    next_day_plan: dict[str, Any] | None = Field(
        default=None,
        description=(
            "🔴 DEC-309 ③ · DEC-341 · **执行官盘中买入的次日预期表**(T+1 当天卖不了 ⇒ 买之前先想清楚明天怎么卖 · `holding.next_day_three_branches`)。"
            "三支:`beat` 超预期(高开且开盘承接强 ⇒ 持有 · 可升档)· `inline` 符合(⇒ 持有 · 带一个复核点)· `miss` 不及"
            "(竞价或开盘 15 ~ 30 分钟弱于写下的预期 ⇒ 走),各 `{if: 能核对的读数句(≥8 字带数字或时点 · 价 · 时点 · 读数字典的键), do: 动作}`"
            "(`if` 写成 `<字典键> <比较符> <值> [@HH:MM]` 的,机器编成条件次日结算 · 编不成照收);"
            "另三键:`realize_target`(复核点 · 须高于申报价 · 同时是成交后论点行的兑现复核位)· `gap_stop_pct`(次日低开到 −X% 就在竞价走 · 1~20 · "
            "成交当晚 19:05 机器挂次日竞价离场腿)· `base_rate`(**原样抄 `query_form_base_rate` 返回的 `card_line`** · 只作背景)。"
            "不写按天数的条款(`holding.no_calendar`)。🪦 旧的一句 `sell_rule` 已退役(写了拒并指路三支)。"
            "盘中买入(desk_entry ·用户坚持 · 新开 / 加仓 / 换仓买)都要;缺哪一支 / 哪一键 ⇒ 拒收并点名 · 卡面印「次日预期表」一行。"
        ),
    )
    stop_basis: Literal["hold_15m", "close", "touch"] | None = Field(
        default=None,
        description=(
            "🔴 DEC-341 · 买入的 `stop_loss_trigger` = **结构止损**(这笔买点错了的位置),本键 = 它的口径:"
            "`hold_15m` 跌破后 15 分钟没收回(**缺省**)· `close` 收盘在其下(`stop.two_kinds`);**不收 `touch`**(盘中一碰)——"
            "结构止损不按盘中一碰认,一碰就走的是机器挂的灾难止损(传了拒并指路)。"
            "落指令账 `desk_directives.stop_basis`(成交后挂结构止损腿按它的口径)· 灾难止损另由机器按成交价 − 灾难止损宽度挂(= max(2 × ATR20, 结构止损宽度 + 半个 ATR20) · 永远低于结构止损 · `volatility.disaster_width_pct`)。"
            "五行回填的证伪一句带这个口径。卖出不用传。"
        ),
    )
    supersedes: list[str] | str | None = Field(
        default=None,
        description=(
            "🔴 2026-10-23 · 改挂 / 改价同一目标:本条取代今天哪几条**还没成交**的同票同向执行官指令(decision_id 或 ≥8 位前缀 · "
            "一条写字符串、多条写列表 —— 例:收口卖完一张取代前面挂的几档反抽卖单)。"
            "写口核同票 · 同日 · 同买卖方向 · 未作废 · 那张之后没有同向成交回报(有 = 部分成交过 ⇒ 新发一张写清剩余股数),"
            "通过后把那张标作废(三段账「照做」不再重复算),卡面印「↻ 取代 xxx · 那张请撤」。不写 = 新增一张(两张都算数)。"
        ),
    )
    # DEC-128 gate14(A5)· 减仓证据 tag(治"怕"驱动修剪 · reduce_30 方向感知胜率 32%)
    evidence_tag: EvidenceTagLiteral | None = Field(
        None,
        description=(
            "DEC-128 闸门 14 · 减仓证据闭集(structure_break 结构破坏 / thesis_falsified 逻辑证伪 / "
            "valuation_excess 估值过热 / **target_reached 目标兑现·窗口到期** / distribution 派发段离场 / "
            "**t_trade 做T 高抛 · discretionary 主观操作 · rebalance 仓位调整**[#786 ·用户自主操作的真实理由 · "
            "成交回报用,不施反证不进闸门 19])· "
            "**trim/reduce_30 必填**(缺 = 拒收 · '浮亏 X%'不是理由 · 自主操作如实选后三值,不填假占位)· "
            "需在 reasons 附数据支撑 · 其他 action 必须 None(字段语义干净)· "
            "⭐ DEC-213 §1.2:`target_reached` = 价格到了单键锁定的 `target_prices.realize_target` "
            "(或兑现窗口到期)⇒ 按纪律兑现 50%,**不施反证义务、不进闸门 19 的破位确认**"
            "(闸门 19 只管 structure_break)· 「赚够了走」是理由,不是怯懦"
        ),
    )
    # 🔴 DEC-213 §1.2 / PLAN 4.2 · 兑现价上修的**显式确认位**(默认 False = 禁上修)
    realize_target_supersede: bool = Field(
        False,
        description=(
            "DEC-213 §1.2 · **兑现价上修显式确认**(默认 False)· "
            "`target_prices.realize_target` 是买入落库时锁定的单键;把它调**高**(超过 "
            "0.5% 容差)默认拒收 —— 目标到达当晚上修正是 F-L2-02 的病本身"
            "(某股 120→129→147→165,每上修一次就等于一次兑现失败)。"
            "确要上修:传 True 显式 supersede,系统会在 `update_log` 记一条"
            "「兑现价上修」事件行(dec213_realize_target_raise)供周会统计兑现失败次数。"
            "下修 / 首次锁定不需要本位。"
        ),
    )
    armed_triggers: list[dict[str, Any]] | None = Field(
        None,
        description=(
            "DEC-128 A4 · 触发条件数组(落 candidate_pool.armed_triggers · 盘中 trigger_scan 5 分钟机器扫)· "
            "advisory 档基础 5 键:[{type: 'above'|'below'|'event', value: 84.29, confirm: '超大单≥3000万', "
            "expiry: 'YYYY-MM-DD', action_on_fire: '...'}] · "
            "🔴 **本参数只产 advisory 观察腿**(DEC-211 §1.1 载体唯一 · 2026-09-02):"
            "闸门 15b **硬拒** `tier='executable'` —— 执行档只能由 `record_trade_plan` "
            "产生(直挂腿 `playbook_id IS NULL`,预案层的同标同向唯一对它管不到;"
            "09-01 #1604 直挂腿与同价 #1605 预案腿两张卡互相矛盾是当年的实证)。"
            "🪦 DEC-338 起 `record_trade_plan` 只收持仓的卖出预案:想要持仓「价到了就交执行官」的卖出腿 ⇒ 调它建卖出预案腿,"
            "别在这里写 tier;买入没有到价执行卡 —— 白天执行官按五行直接下 `desk_entry` 指令。"
            "本参数写的是**观察**:价到了推一张「不是指令」的信息卡(`arrival.ai_first`),不预授权买卖。"
            "唯一例外:作战台两场(`endgame_plan` / `endgame_plan_am`)自己挂的**卖出**腿可写 executable(self-arm · "
            "买入类决策不挂可执行腿 · DEC-338)。"
            "⛔ **条件方向 lint 硬拒两类**(DEC-173 A2 · 08-04 双踏空治本):① 买入腿的 mechanical_checks 里"
            "方向权重类条款用 `<=`/`<`(那是 kill 侧语义 · 买入侧要写 `>=` 门槛,或整条移到卖出腿)"
            "② 触发与确认方向相反 —— **只认同一个价格量**(`below V` 配 `price`/`low_price >= V` · "
            "或 `above V` 配 `price <= V`);跨 metric 的上限型确认合法(如 `above 29.72` 触发 + "
            "`pct_chg <= 7` = 突破但一字高开不追 · 盘中扳机按当日涨跌幅核 · 2026-09-10 `#527`)—— 要「回踩后收回」"
            "请把触发价与确认价写成**不同的两个价**(如 below 110 触发 + low_price >= 103.23 确认)· "
            "**作战台两场(`endgame_plan` / `endgame_plan_am`)的 conditional_buy 必填**(无条件的条件买自相矛盾 · 闸门 15;"
            "庭夜里不收买入类裁决 · 恐慌日的宽基也由执行官白天买 · `plan.night_buy_only_panic_leg`)· "
            "observe 强烈建议带(observe 池 63% 胜率 · 武装才能变现)· "
            "触发即飞书 C 类机会卡(分钟级 · 不等任务时点)"
        ),
    )
    # ⚠️ DEC-132 Phase 1 NEW(2026-06-15)· 账户维度(多账户隔离 · 落 decisions.account_id)
    account_id: str = Field(
        "main",
        max_length=64,
        description=(
            "DEC-132 · 账户标识(默认 'main' 主账户 · 全部持仓由系统管 · DEC-332)· 多账户隔离根 · "
            "actually_executed=True 的真实成交必须显式指明账户(D2 · 漏报会串账)· "
            "外部/自主账户(is_system_managed=false)的持仓走各自 account_id · "
            "持仓 dispatch + holdings 写入按此隔离(防 2026-06-14 跨账户串仓事件)"
        ),
    )
    account_snapshot: float | None = Field(
        None,
        ge=0,
        description=(
            "DEC-079 P0-09 follow-up · 账户净值快照(numeric · 元)· "
            "如 850000 = 85 万 · PG col 是 numeric 单值不是 jsonb · 决策时刻账户总值"
        ),
    )
    # 🔴 `kelly_leverage_applied` 输入字段已删(DEC-208)· 全库非空 **0 行**,
    #    且它的 description 里引用的 `kelly_fraction` 本身也已删。
    # 🔴 DEC-214 C-3b(2026-09-03):**杠杆整体移除** —— `compute_position_size` 的
    #    `leverage_cap` 参数已删,总敞口只对**现金线**(`position_sizing.CASH_LINE`
    #    = 100% 权益)。账户全现金、无融资,这是事实不是配置。
    analysis_hours: float | None = Field(
        None,
        ge=0,
        description=(
            "DEC-079 P0-09 follow-up · 分析耗时(numeric · 小时数)· "
            "如 0.5 = 30 分钟 / 2.0 = 2 小时 · 跟 decision_quality_score 配合 · 时间投入 vs 质量分布"
        ),
    )

    # ────────────────────────────────────────────────────────────
    # DEC-079 Phase H4 final marathon ship(2026-05-23 周六晚)· 剩 22 字段扩 · 75/75 完整 100% 兑现
    # 真核 4 类:outcome 13 / freshness meta 3 / override 2 / system meta 4
    # 全 Optional · default None · 老调用 100% backwards compat
    # outcome 类 真核 LLM record_decision 时 真核 None · cron outcome_review 真核回写
    # ────────────────────────────────────────────────────────────

    # outcome 13(post-execution · cron 真核回写)
    sell_dimension_scores: dict[str, Any] | None = Field(
        None,
        description=(
            "DEC-079 Phase H4 · sell 维度评分 jsonb · 如 "
            "{'fundamental_breakdown': 7, 'technical_signal': 8, 'risk_management': 9}"
        ),
    )
    decision_score: float | None = Field(
        None,
        description="DEC-079 Phase H4 · 综合决策评分(numeric · 多维度加权后单值)",
    )
    financing_net_return: float | None = Field(
        None,
        description=(
            "DEC-079 Phase H4 · 融资融券净收益(numeric · 元)· "
            "净收益 vs cost / 利息扣除后。 "
            "🔴 **DEC-214 C-3b:本账户全现金、无融资** ⇒ 这个字段在当前账户上恒为空;留列是为了历史行与将来真开融资时不必改 schema,**不是**「可以用杠杆」的暗示。"
        ),
    )
    t1_return: float | None = Field(
        None,
        description="DEC-079 Phase H4 · T+1 真核收益率(小数 · 0.025 = +2.5%)· cron 回写(`tn_returns_backfill`)",
    )
    t5_return: float | None = Field(
        None,
        description="DEC-079 Phase H4 · T+5 真核收益率(小数)· cron 回写",
    )
    t20_return: float | None = Field(
        None,
        description="DEC-079 Phase H4 · T+20 真核收益率(小数)· cron 回写",
    )
    t1_alpha: float | None = Field(
        None,
        description="DEC-079 Phase H4 · T+1 vs 沪深 300 alpha(小数 · stock_return - benchmark)",
    )
    t5_alpha: float | None = Field(
        None,
        description="DEC-079 Phase H4 · T+5 vs benchmark alpha(小数)",
    )
    t20_alpha: float | None = Field(
        None,
        description="DEC-079 Phase H4 · T+20 vs benchmark alpha(小数)",
    )
    update_log: list[dict[str, Any]] | None = Field(
        None,
        max_length=100,
        description=(
            "DEC-079 Phase H4 · 决策更新 log jsonb array · "
            "[{at: ISO, by: 'owner'/'system', field: 'confidence', from: 5, to: 7, reason: '...'}, ...]"
        ),
    )
    t60_pnl_pct: float | None = Field(
        None,
        description="DEC-079 Phase H4 · T+60 PnL %(小数 · long-term outcome 跟踪)",
    )
    t120_pnl_pct: float | None = Field(
        None,
        description="DEC-079 Phase H4 · T+120 PnL %(小数 · 半年级 outcome)",
    )
    t250_pnl_pct: float | None = Field(
        None,
        description="DEC-079 Phase H4 · T+250 PnL %(小数 · 年级 outcome)",
    )

    # freshness meta 3
    fetched_at: str | None = Field(
        None,
        max_length=50,
        description=(
            "DEC-079 Phase H4 · 数据 fetch 时间戳(ISO 字符串)· "
            "如 '2026-05-22T15:30:00+08:00' · 防 LLM 凭训练数据答 · 真核 data freshness 真证"
        ),
    )
    age_seconds: int | None = Field(
        None,
        ge=0,
        description="DEC-079 Phase H4 · 数据 age 秒数(decision_date - fetched_at · 秒级精度)",
    )
    freshness_grade: str | None = Field(
        None,
        max_length=10,
        description=(
            "DEC-079 Phase H4 · 数据时效等级 L1-L9(跟 data_freshness_layer 不同 · 后者全局 · "
            "此处 per-decision)· 如 'L1' 实时 / 'L7' 训练数据 · CLAUDE.md 9 层时效栈"
        ),
    )

    # ⚠️ DEC-132 Phase 1(2026-06-15)· 闸门15 既成事实超信封 advisory 旗标
    # (替代 DEC-079 override_constraint/override_reason 死旗标 · 全仓 0 闸门读取 · 已 0078 drop 列)
    over_envelope: bool = Field(
        False,
        description=(
            "DEC-132 · 既成事实(actually_executed=True)的 quantity_pct 超轨道信封上限时 · "
            "闸门15 不再硬拦 · 改记真值 + 置此旗标 True(advisory · 系统照常提示集中度风险 · 哲学层人在环中)· "
            "建议侧(actually_executed≠True)仍维持轨道软上限拒收 · "
            "⚠️ LLM 不直接传(闸门15 代码层按 actually_executed 自动置)· "
            "🔴 DEC-214 C-3:轨级信封与 `_advise_track_envelope` 已整删(单信封 · 无分带)⇒ "
            "本旗标现在**只由闸门 15 的单只上限置**(`SINGLE_CAP` · DEC-283 D2 起 25%);组合层「装不装得下」改由现金线 + 快核底线回答· "
            "t1 熔断 advisory 已 DEC-199 摘除(熔断态转 report-only · 周会复盘读)"
        ),
    )

    # ⚠️ DEC-171 批1⑧(2026-08-01)· 接力重跑防复读幂等键(preflight_L §5.2 定死形态:
    # 可空 + partial unique)· 新链(批2 daily_council/relay spec)必传,格式约定
    # '<task>:<YYYYMMDD>:<code>:<action>:<hash8>';旧链不传=NULL 永不冲突。
    # 命中已存在 key → 返已存在 decision_id(status='idempotent_hit')· 全部闸门与副作用
    # 跳过(检查在闸门之前:重试的卖单否则会被 T+1 等状态型闸门误拒)
    idempotency_key: str | None = Field(
        None,
        max_length=160,
        description="DEC-171 幂等键(可选)· 同 key 重复调用返已存在 decision_id 不重写",
    )

    # ⚠️ DEC-136(2026-06-16)· 运行时 advisory 收集(轨级信封/t1 熔断 · exclude=True 不持久化)·
    # 既成事实层 conn 闸读 DB 写入此列表 → record_decision 响应回贴给 LLM caller(治"over_envelope
    # write-only zombie":advisory 不只写库还回贴调用方)· LLM 不直接传(代码层填)
    advisory_notes: list[str] = Field(
        default_factory=list,
        exclude=True,
        description="DEC-136 运行时 advisory(轨级信封超限/t1 熔断)· 代码层填 · 不入 INSERT · 回贴 response",
    )

    # 🔴 DEC-204 / `pending_work#299` · **fail-open 留痕**(2026-08-30)
    #
    # 闸门 18(redflag / t1_qualifier)与闸门 19(减仓破位腿)在「读失败 / 数据不足」时
    # 一律**放行**(设计如此 · 「闸坏不阻塞主链」),放行时此前只写一行 `logger.warning`。
    # 而 `ops_digest` 的 errors 面**只收 ERROR/CRITICAL**、`advisory_notes` **不落库**
    # ⇒ **一道闸可以连续 100% fail-open,而所有读数、卡面、检查器都完全正常**。
    # 🔑 这是「有闸 ≠ 拦得住」的第三种形态,也是最难发现的一种 ——
    #    判据恒真/输入恒空至少在数据里看得出来,**这一种连痕迹都不留**。
    # ⇒ 收集到这里,INSERT 后落 `decisions.gate_waivers`(0194):
    #    既能按 `decision_id` 回查「这一笔当时哪几道闸没拦」,也能算 fail-open 率做分母。
    gate_waivers: dict[str, Any] = Field(
        default_factory=dict,
        exclude=True,
        description="DEC-204/#299 · 本笔因读失败/缺数据 fail-open 的闸 · 代码层填 · INSERT 后单独落库",
    )

    # 🪦 `pending_size_discounts`(C2 慢尺度机器减档的待施清单 · 2026-10-03)于 2026-10-14 随 DEC-287 E-3 删除:
    #    「仓位不由读数个数换算」(讨论件 A-105 胜)—— 慢反证 / 拥挤读数只打标只印,不再机械减档。

    redflag_advisory: dict[str, Any] = Field(
        default_factory=dict,
        exclude=True,
        description="拍板 #12/0197 · 下注当时的 advisory 旗面 + 反证长度 · 代码层填 · INSERT 后单独落库",
    )

    # system meta 4
    confidence_color: str | None = Field(
        None,
        max_length=20,
        description=(
            "DEC-079 Phase H4 · confidence 真核可视化 color tag · "
            "'green' 真核 8-10 / 'yellow' 5-7 / 'red' 1-4 · 飞书卡渲染用"
        ),
    )
    # ⚠️ DEC-144 D1/1c(2026-06-20)· 系统侧复算 EV advisory 对账锚(_compute_ev_advisory 代码层填 ·
    #   LLM 不直接传 · 同 over_envelope 范式)· 永为 advisory 不进任何 gate(对齐 DEC-139 · 升 gate 须另走 DEC)
    # 🔴 DEC-198(2026-08-21 · RR 闸已随 DEC-218 D7 退役 · 只印)· 系统侧 RR 复算对账锚(代码层 _compute_rr_advisory 填 ·
    #   LLM 不传 · 同 ev_computed 范式)· 反向证据门读 rr_computed 判「几何达标却缩手」
    realize_deadline: _date_t | None = Field(
        None,
        description=(
            "兑现到期日(**系统按交易日历从 realize_window_td 派生 · LLM 不传**)· "
            "到期未兑现 ⇒ 必办终态(离场 / 以新判断续期二选一 · 四类同 · DEC-214 C-4)"
        ),
    )
    rr_computed: float | None = Field(
        None,
        description=(
            "DEC-198 · 系统侧复算 RR=(目标−入场)/(入场−止损) 对账锚(代码层填 · LLM 不传)· "
            "🔴 2026-08-29 起线由 **realize_window_td** 决定(锚点 T=5→1.5 / 20→2.0 / 60→3.0 "
            "分段线性),窗缺才退回轨道常数 · 三价与线的溯源见 rr_detail"
        ),
    )
    rr_detail: dict[str, Any] | None = Field(
        None,
        description=(
            "DEC-198 · RR 三价明细 {entry, stop, stop_basis, target, target_basis, "
            "breakeven_p, friction_share_of_target_pct}(代码层填 · LLM 不传 · "
            "🔴 DEC-218 D7:RR 只上卡面与兑现腿,无线无闸无排序)"
        ),
    )
    ev_computed: float | None = Field(
        None,
        description=(
            "⚠️ DEC-198(2026-08-21)起停写恒 None(几何闸替代 · 列保留历史行可读)· "
            "原 DEC-144 D1 · 系统侧复算 EV advisory 对账锚(代码层 _compute_ev_advisory 填 · LLM 不直接传)· "
            "= 该轨校准概率(校准链已随 DEC-218 D9 退役)× 轨道赔率 − 成本(p×win−(1−p)×loss)· "
            "t1 5.0/3.5 · swing 12/8 · core 无定点赔率(动态估值退出)→ None · "
            "⭐ DEC-170 U3(2026-07-25)起 = **位置折价后 EV**(win×折价系数 D · 真实可下注口径 · "
            "明细与未折价 ev_raw 在 ev_position_discount)· "
            "永为 advisory 不拦(对账/审计锚 · 升 gate 须另走 DEC)"
        ),
    )
    # ⚠️ DEC-170 U5(2026-07-25)· 当日买入侧序号(代码层闸门 17 填 · LLM 不传 · 同 ev_computed 范式)
    same_day_seq: int | None = Field(
        None,
        description=(
            "DEC-170 U5 · 该 code 当日(北京日界)第几次买入侧决策(闸门 17 代码层查 PG 填 · "
            "LLM 不直接传)· >=3 = 硬警告标(advisory_notes 稳定 token cooldown_seq_N · "
            "周报按 same_day_seq>=3 派生计数)· 非买入侧决策留 None"
        ),
    )
    # ⚠️ DEC-198(2026-08-21)起停写恒 None(几何闸替代 · 列保留历史行可读)
    ev_position_discount: dict[str, Any] | None = Field(
        None,
        description=(
            "⚠️ DEC-198 起停写恒 None(几何判据换 rr_detail)· 原 DEC-170 U3 位置折价明细 · "
            "历史行:{factor, ma5_dev, consec_limit_ups, pct5d_pctile, fund_leg1, ev_raw, "
            "odds_win, odds_loss}"
        ),
    )
    # ══ 0139 阶段 2 线B 首项(2026-08-16 · pending_work#118)· 机械目标权重对账 ═════════
    # size_hint / sizing_basis / sizing_binding / size_deviation 全部**代码层查 PG 填**
    # (同 ev_computed / same_day_seq 范式)· LLM 不传 —— 让它传等于让它抄一个数进来,
    # 那就不是独立对照了(它可以抄成任何支持自己结论的值)。
    size_hint: float | None = Field(
        None,
        description=(
            "0139 · 对照锚(卡面读数 · 没有下偏闸 · DEC-342 已删)= 庭日 F0 行的**独立仓位** `solo_size`(0-1 小数 · 代码层查 `shortlist_daily` 填 ·"
            " LLM 不传)· 算法 = 风险预算 ÷ 止损宽度 × 位置 / 市值折价,再夹单只上限(DEC-193 P3 · 公式无 p 无执行侧入参 ·"
            " 不含组合侧夹取 · A-06)· 行无 solo_size 时退回旧 `size_hint` 并留 advisory · "
            "单一真相 `src/analytics/position_sizing.py` · 查不到留 None(**不猜、不回退到别的日期**)"
        ),
    )
    sizing_basis: str | None = Field(
        None, max_length=32, description="0139 · computed / fallback(代码层填)"
    )
    sizing_binding: str | None = Field(
        None,
        max_length=64,
        description=(
            "0139 · 是哪一条约束定了对照锚(代码层填 · 枚举以 `position_sizing.PositionSizeResult` 为单一真相):"
            "现行 = `solo_binding` 二选一 risk_budget(没被夹)/ single_cap;退回旧锚的行取 `sizing_binding`"
            "(历史行还可见 headroom / concentration 与已退役的 track_cap / rr_gate / kelly / no_edge / ev_gate)"
        ),
    )
    size_deviation: float | None = Field(
        None,
        description=(
            "0139 · target_position_pct − size_hint(0-1 小数差 · 代码层算)· 正=裁决报得比机械大。"
            "🔴 绝对差不用相对差:对照锚可以是 0(退回旧锚的历史行),相对差会爆"
        ),
    )
    size_deviation_reason: str | None = Field(
        None,
        max_length=SIZE_DEV_REASON_MAX_LEN,
        description=(
            f"仓位说明 · **≤{SIZE_DEV_REASON_MAX_LEN} 字**(选填 · 哲学第 7 条第 4 款「建议侧无偏」的留痕格)· "
            "执行官的五行买入不用传:写口把第 ④ 行 `risk.size_note`(用机器上限的几成 + 一句为什么)填进这一格;"
            "其余买入想写为什么比上限用得少,写在这里 —— 同行业已占过高 / 流动性不够 / 止损宽度读数不可信 等具体理由,"
            "「谨慎起见」「先小仓试试」「用户可能不照做」「今天没位置」不算理由(DEC-181 / DEC-206)。"
            "没有下偏闸(DEC-342 · 12-03 死件确认):不写不拒收;上限由单只上限(`sizing.single_cap`)与快核拦"
        ),
    )

    # ⚠️ 2026-06-16 审计批4(I3-03 ·用户拍板保守范围)· Hook-era 死列**停写**(expand/contract 步1):
    #   routine_source / hook_source / multi_session_id 是 DEC-065 砍 81 Hook 后的半迁移残留 plumbing
    #   (永久 NULL · 零 caller 填)· 已从 DecisionInput 字段 + 入参 + INSERT SQL + _DECISIONS_INSERT_COLUMNS
    #   一并移除(停止写入路径)· **DB 列暂保留**(实际 DROP COLUMN 走独立 expand/contract 窗口 + 铁律33
    #   refresh 3 view · 避免重演 0078 事故A:旧代码仍写已 drop 列致全失败)· 可逆(re-add 即恢复)。
    #   重大变更需用户当场拍板 · 详 docs/FULL_SYSTEM_AUDIT_2026-06-16_REPORT.md(I3-03)

    @field_validator("quantity_pct", "target_position_pct", mode="before")
    @classmethod
    def _detect_100x_error(cls, v: float | None, info: ValidationInfo) -> float | None:
        """真核 Phase 3.3 Bug 3 fix(2026-05-11) · catch 100x scale error 真核 informative message.

        真核 first-round 真测真核 LLM 真核 输入 8.0(应是 0.08)· Pydantic default error message 真核**真核 not informative**(只说 'less than or equal to 1')·
        本 validator 真核 catch 1 < v ≤ 100 真核 raise 详细 hint 真核 LLM 真核 fix。
        DEC-163 批 1:target_position_pct 复用同款守卫(下注单目标权重同为 0-1 小数)。
        """
        if v is None:
            return v
        field = info.field_name or "quantity_pct"
        if 1.0 < v <= 100.0:
            raise ValueError(
                f"⚠️ {field}={v} 真核**真核 100x 错位**(看似输入百分比)· "
                f"真核 {field} 真核**必须 小数 0-1**(NOT 百分比)· "
                f"真核**真核 fix**:{field}={v / 100}(NOT {v})· "
                f"例:8% 持仓 → 0.08(NOT 8.0)· 30% 减仓 → 0.30(NOT 30.0)"
            )
        if v > 100.0:
            raise ValueError(
                f"⚠️ {field}={v} 真核**远超合理范围** · "
                f"真核 {field} 真核**必须 小数 0-1**(NOT 百分比 NOT 任何其他单位)"
            )
        return v

    @model_validator(mode="after")
    def _truncate_raw_dialogue_excerpt(self) -> DecisionInput:
        """2026-07-19 P2-8 · excerpt >500 服务端安全截断(留痕不静默 · 替代原 max_length 硬拒收).

        存储 ≤500 字(495 + '…[截断]' 5 字标记)· advisory_notes 记原长(响应回贴 · 不静默)·
        本字段纯记录件(闸门 3 分流读 source 不读本字段)· 周内 35 次验证拒收治本。
        """
        marker = "…[截断]"
        limit = 500
        if len(self.raw_dialogue_excerpt) > limit:
            orig_len = len(self.raw_dialogue_excerpt)
            self.raw_dialogue_excerpt = self.raw_dialogue_excerpt[: limit - len(marker)] + marker
            self.advisory_notes.append(
                f"raw_dialogue_excerpt 原长 {orig_len} 字 >500 · 已服务端截断存 "
                f"{len(self.raw_dialogue_excerpt)} 字(含 '{marker}' 标记 · P2-8 留痕不静默)"
            )
        return self

    @model_validator(mode="after")
    def _desk_buy_class_first(self) -> DecisionInput:
        """W4d 回修五:作战台买入没写依据类 / 依据类不对 ⇒ 指路 desk_entry 那句先于闸门 1「缺五件套」给出(同一句 · 闸门 21 原处调同一个函数)."""
        p = _desk_buy_class_problem(self)
        if p:
            raise ValueError(p)
        return self

    # rule:content.five_piece_gate
    # rule:desk.buy_five_lines
    @model_validator(mode="after")
    def _five_piece_from_five_lines(self) -> DecisionInput:
        """裁定 C14 · 带五行的盘中买入(desk_entry · discretion)的五件套由五行回填 —— 定义在闸门 1 之前(after 校验按定义序跑).

        契约改写稿哲学层第 2 条:「盘中买入指令 = 五行必答:判断 · 置信度 · 带源理由 · 证伪都在五行里」。
        - `confidence` 必答:顶层或五行 `basis_readings.confidence`(1-10)给其一;两处都给而不一致 ⇒ 拒;都没给 ⇒ 拒并指路
        - `reasons` / `citations` / `falsification` 没传 ⇒ 从(已核形状的)五行合成(`desk_act.five_piece_from_five_lines`);
          传了 ⇒ 照收照核(不回填、不合并)· 回填之后照过闸门 1(判据一字不动 · 回填的理由同样核来源标签)
        - 回填了哪几项记 `_five_piece_filled` ⇒ 指令账 `price_trace.five_piece_filled` + 审计行 `dec283_directive.five_piece_filled`
        `user_insist` 的买入 · 恐慌腿 · 卖出 · 别的任务 一个字不变。
        """
        rd = self.basis_readings
        if not (
            self.task_id in _INTRADAY_REVIEW_TASKS
            and self.domain == "stocks"
            and self.reason_class == "desk_entry"
            and self.basis_kind == "discretion"
            and self.action in _BUY_CLASS_ACTIONS
            and not self.t_isolated
            and self.decision_class != "execution"
            and isinstance(rd, dict)
        ):
            return self
        from src.db.desk_act import (
            DeskActError,
            five_line_confidence_ok,
            five_piece_from_five_lines,
            validate_buy_five_lines,
        )

        filled: list[str] = []
        five_conf = rd.get("confidence")
        if five_conf is not None and not five_line_confidence_ok(five_conf):
            raise ValueError(
                f"闸门 1 · 五行 basis_readings.confidence 须是 1-10 的整数(与顶层 confidence 同范围 · 收到 {five_conf!r})"
            )
        if self.confidence is not None and five_conf is not None and self.confidence != five_conf:
            raise ValueError(
                f"闸门 1 · 置信度两处不一致:顶层 confidence={self.confidence} · 五行 basis_readings.confidence={five_conf}"
                " ⇒ 只写一处,或两处写成一样"
            )
        if self.confidence is None and five_conf is None:
            raise ValueError(
                "闸门 1 · 盘中买入(五行)置信度必答:顶层 confidence 或五行 basis_readings.confidence(1-10 整数)给其一"
                "(裁定 C14 · reasons / citations / falsification 没写可由写口从五行回填;置信度机器不合成,要你自己答)"
            )
        if self.confidence is None and five_conf is not None:
            self.confidence = int(five_conf)  # 写在五行里 ⇒ 抄到顶层(记一格「confidence」:取自五行)
            filled.append("confidence")
        need = [
            n
            for n, missing in (
                ("reasons", self.reasons is None),
                ("citations", self.citations is None),
                ("falsification", not (self.falsification or "").strip()),
            )
            if missing
        ]
        if need:
            try:
                five = validate_buy_five_lines(rd)
            except DeskActError as e:  # 形状先核(W0-SPEC §4 的次序)· 与写口同一个函数同一句
                raise ValueError(f"闸门 DEC-287 D-1 · {e}") from e
            if "falsification" in need and self.stop_loss_trigger is None:
                raise ValueError(
                    "闸门 21 · desk_entry 必带 price(申报价)与 stop_loss_trigger(止损)—— 五行买入的证伪由结构止损合成"
                    "(带 stop_basis 口径 ⇒ 这笔的论点失效)"
                )
            if "reasons" in need:
                # 🔴 W4d 回修五:合成理由之前先核第 ① ② 行每条读数的键 —— 否则回执只剩闸门 1「第 N 条:没有来源标签」,不点名是哪个键
                from src.db.cited_readings import five_line_key_problem

                for part, where in (("line", "第 ① 行"), ("stock", "第 ② 行")):
                    for r in (five.get(part) or {}).get("readings") or []:
                        why = five_line_key_problem(where, str((r or {}).get("key") or ""))
                        if why:
                            raise ValueError(f"闸门 desk.cited_readings_checked · {why}")
            syn = five_piece_from_five_lines(
                five,
                stop=None if self.stop_loss_trigger is None else float(self.stop_loss_trigger),
                stop_basis=self.stop_basis,
            )
            for n in need:
                setattr(self, n, syn[n])
                filled.append(n)
        self._five_piece_filled = filled
        return self

    # rule:content.five_piece_gate
    @model_validator(mode="after")
    def _gate_1_five_piece_conditional(self) -> DecisionInput:
        """闸门 1(DEC-163 Q2b 修订 2026-07-12 · 🔴 DEC-287 E-2 2026-10-14 数量格改**内容门**)· 五件套条件必填.

        - decision_class != 'execution'(含 None=分析判断类默认)→ confidence / reasons / citations 必填;
          reasons 每条带来源标签(`_A2_SOURCE_RE` · 与 A2 无来源数据句同一把尺);falsification ≥1 句 ∨ verdict_falsifier 结构化;
          training_data_pct 可选忽略(DEC-219 零训练数据不动 · A2 机器算,不再靠自报)
        - decision_class == 'execution'(成交事实回报)→ 豁免(落 NULL 不编造信心与证伪)·
          且强制一致性:actually_executed 必须 True + source ∈ {user_dialogue, live_trading}
          (成交事实只来自真实买卖回报 · 防 scheduled_task 分析行借道逃逸五件套)
        分析判断永不豁免,豁免不得扩类。
        """
        if self.decision_class == "execution":
            if self.actually_executed is not True:
                raise ValueError(
                    "decision_class='execution' 是成交事实回报 · actually_executed 必须显式 True ·"
                    " 分析/建议类请用 candidate_verdict/portfolio_action/forecast(五件套必填)"
                )
            if self.source not in ("user_dialogue", "live_trading"):
                raise ValueError(
                    f"decision_class='execution' 只允许 source ∈ {{user_dialogue, live_trading}}"
                    f"(成交回报通道 · eod_log 借道 user_dialogue)· 收到 source='{self.source}' ·"
                    " scheduled_task 分析行不得借道豁免五件套(哲学 2:豁免不得扩类)"
                )
            return self
        light = is_court_light_verdict(self.task_id, self.domain, self.action, self.decision_class)
        missing = [
            name
            for name, val in (
                ("confidence", self.confidence),
                ("reasons", self.reasons),
                # DEC-327 A-3:庭的观察 / 否不要求引用四类(理由行上的来源标签就是引用)
                ("citations", None if light else self.citations),
            )
            if val is None and not (light and name == "citations")
        ]
        fals = (self.falsification or "").strip()
        # 观察 / 否的结构化证伪由写库前 20d′ 核(形状 + 活性);这里与别的分析判断同一条
        if len(fals) < FALSIFICATION_MIN_CHARS and not self.verdict_falsifier:
            missing.append("falsification | verdict_falsifier")
        if missing:
            raise ValueError(
                f"闸门 1 反偷懒五件套必填(内容门 · DEC-287 E-2 · 分析判断类 decision_class="
                f"{self.decision_class or '未传(默认分析判断)'})· 缺:{missing} · "
                f"要求:confidence 1-10 · reasons ≥1 条且每条带来源标签 · 证伪 = ≥{FALSIFICATION_MIN_CHARS} 字一句或 "
                "`verdict_falsifier` 结构化子句 · citations ≥1 条;training_data_pct 可选。"
                "仅 decision_class='execution' 成交事实回报豁免(DEC-163 Q2b · 哲学 2 修订)"
            )
        problems = {
            i + 1: ps
            for i, r in enumerate(self.reasons or [])
            if (ps := _reason_source_problems(r))
        }
        if problems:
            shown = " ; ".join(
                f"第 {i} 条:{' / '.join(ps)}" for i, ps in list(problems.items())[:6]
            )
            raise ValueError(
                f"闸门 1 内容门(DEC-287 E-2 · B.12-4)· reasons 来源不成立 —— {shown} —— 每条理由同一行要带 "
                "`[MCP:<工具名>]` / `[PG:<表 · 证据包页>]` / `[KB:<knowledge-base/ 下真文件>]` / `[HIST:decisions.<id>]` / "
                "`[WebSearch:<日期 · 来源>]`(中文别名 `[知识库:…]` `[历史决策:…]` `[搜索:…]` · `【证据包…】` · 执行官引剧本条款 `[剧本:<条款>]` 也算 · "
                "裸写 MCP 工具名如 `get_realtime_quote_extended` 也算);`[source:…]` `[FILE:…]` `[x.md]` 这类自由词不算;"
                "KB 冒名 / HIST 无 id 与闸门 8b 同一把尺。一条带读数带来源的理由就够,不带来源的再多也不算理由"
            )
        return self

    @field_validator("skills_invoked")
    @classmethod
    def _normalize_skills_invoked(cls, v: list[str] | None) -> list[str] | None:
        """DEC-161 F4 · 自报 skill 名单归一(strip + 去空 + 去重 + 界)· 非法元素报错(防拼错静默).

        每元素:非空 string · length ≤64 · 列表 ≤50 · 保序去重;None / 空列表规整为 None(向后兼容)。
        与 record_intraday_analysis 同款(声明层可信度对偶治理)。
        """
        if v is None:
            return None
        if len(v) > 50:
            raise ValueError("skills_invoked 元素数 ≤50(单轮 skill 数上界)")
        cleaned: list[str] = []
        seen: set[str] = set()
        for s in v:
            if not isinstance(s, str):
                raise ValueError(f"skills_invoked 元素须 string · 收到 {s!r}")
            name = s.strip()
            if not name:
                continue
            if len(name) > 64:
                raise ValueError(f"skills_invoked 元素 length ≤64 · 收到 {name!r}(len={len(name)})")
            if name not in seen:
                seen.add(name)
                cleaned.append(name)
        return cleaned or None

    @model_validator(mode="after")
    def _gate_5_domain_identifier(self) -> DecisionInput:
        """闸门 5 真核扩展(2026-05-13 加 · cross-cutting bug 修复):

        domain stocks → stock_code 必填(走 PG stocks.code FK)
        domain commodity_futures / lh_pig → symbol 必填(走 source_chain.symbol JSONB)

        真核防混淆:同一 record 真核只用 stock_code 或 symbol 一个 · 不允许同时填(语义冲突)。
        """
        if self.domain == "stocks":
            if not self.stock_code:
                raise ValueError(
                    "闸门 5 · domain='stocks' 真核 stock_code 必填(6 位纯数字 · 走 PG stocks.code FK)"
                )
            if self.symbol:
                raise ValueError(
                    "闸门 5 · domain='stocks' 真核不允许传 symbol(symbol 真核仅给"
                    " commodity_futures / lh_pig domain 用 · 防语义冲突)"
                )
        elif self.domain in ("commodity_futures", "lh_pig"):
            if not self.symbol:
                raise ValueError(
                    f"闸门 5 · domain='{self.domain}' 真核 symbol 必填"
                    "(期货代码 · 走 source_chain.symbol JSONB · 跟商品期货.md by design 一致)"
                )
            if self.stock_code:
                raise ValueError(
                    f"闸门 5 · domain='{self.domain}' 真核不允许传 stock_code(期货代码"
                    " 真核走 symbol 字段 · stock_code 仅给 stocks domain 用 · 防语义冲突)"
                )
        return self

    @model_validator(mode="after")
    def _gate_8_citations_4_types(self) -> DecisionInput:
        """闸门 8(DEC-079 P0-11 NEW 2026-05-23 · DEC-160 加严 2026-07-05)· Citations 4 类强校验

        A4 audit: source_chain 4 类 Citations(MCP/WebSearch/KB/历史决策)0/36 (0%) 达标
        真因:`citations` dict free-form keys · 无 schema 校验 · LLM 真核可填任意 keys
        治本:categorize citations dict keys 真核 4 类 · 至少 2 类 hit · 否则 raise

        CLAUDE.md 哲学第 2:Citations 4 类钦定:
        1. mcp(real-time / KB-replaced · 如 'mcp_real' / 'mcp_china_market' / 'pg_intraday')
        2. websearch(WebSearch 24h 真核 / 政策官方 · 如 'websearch_24h' / 'web_search')
        3. kb(知识库 static · 60 真十倍股案例 / Skill 知识 · 如 'kb' / 'kb_static' / 'knowledge_base')
        4. historical_decision(decisions / actions PG 表 query · 如 'historical_decision' / 'decisions_pg')

        🔴 DEC-287 E-2(2026-10-14):≥1 条归得进四类即过(原「≥2 类」数量格退役 · 真伪由 8b 守);KB 必含只在研究层

        ⚠️ DEC-160 加严(2026-07-05 · 审计 P1-② 治本):**决策类 action kb 类必含**——
        D8.3「每决策类 Skill 输出 ≥1 知识库段引用」是 CLAUDE.md 永久契约,原「任意 2 类即过」
        对 kb 不设防 = 契约字面在代码层无兜底(抽样 15/15 实践合规但纯靠 LLM 自律)。
        纯记账动作豁免(_KB_EXEMPT_ACTIONS:phantom_purge 清 phantom / watch_remove 出池维护 ·
        KB 引用对记账无语义)· 裸 'kb' 键同步纳入识别(生产真实在用 · 防加严误杀存量形态)。

        🔴 闸门 8b(A1 · 2026-09-28用户拍板):上面只核**键**,8b 核**值** —— KB 类文本值必须是
        `knowledge-base/` 下存在的文件,HIST 类文本值必须引 decision_id(存在性在写口连库核)。
        判据 / 边界全文见模块级「A1 · Citations 真伪进写口」注释块。
        """
        # ⚠️ DEC-163 Q2b(2026-07-12)· execution 成交事实回报豁免五件套 → citations 可 None ·
        # 非 execution 时闸门 1(_gate_1_five_piece_conditional · 定义序在前)已保证非 None
        if self.citations is None:
            return self
        # 🔴 DEC-327 A-3:庭的观察 / 否传了引用照存,不核四类 / KB 必引
        if is_court_light_verdict(self.task_id, self.domain, self.action, self.decision_class):
            return self
        # ⚠️ DEC-161 G3(2026-07-11)· 大写缩写别名止血:12 spec 模板曾教 citations={MCP,WS,KB,HIST}
        # 裸缩写(lower 后 mcp/ws/hist 不含前缀 → 仅 kb 命中 → 首拒 40%)· spec 已改小写(Step 2)·
        # 此处加裸缩写别名(mcp/ws/hist)双保险(存量/漂移 LLM 仍写缩写也过闸)。
        # 🔴 A1(2026-09-28)· 归类判据抽成 `_citation_class_of_key`(一字未改)· 值的真伪核共用同一份归类
        categorized: set[str] = {
            c for c in (_citation_class_of_key(str(k)) for k in self.citations) if c is not None
        }
        # 🔴 DEC-287 E-2(2026-10-14):原「四类至少 2 类」数量格退役 —— citations ≥1 条任一类即可(数据类陈述带源 · A1 真伪核保留)
        if len(categorized) < 1:
            raise ValueError(
                f"闸门 8 · Citations 至少 1 条归得进四类 · 真核命中: {sorted(categorized)} · "
                f"4 类钦定:1) mcp(mcp_/pg_ 前缀)· 2) websearch(websearch 前缀)· "
                f"3) kb(kb 裸键/kb_/knowledge 前缀)· 4) historical_decision(historical/decision 含)· "
                f"传入 citations keys: {list(self.citations.keys())} · "
                f"DEC-079 P0-11 治本(防 LLM 单类填 fake silent pass · CLAUDE.md 哲学第 2)"
            )
        # 🔴 DEC-287 E-2 / E-5 ②(2026-10-14):KB 必含只在夜链裁决段(庭 / 周会 · `_KB_REQUIRED_TASKS`);执行与盘中类免
        if "kb" not in categorized and self._kb_required():
            raise ValueError(
                f"闸门 8 · 研究层 task_id='{self.task_id}' action='{self.action}' kb 类必含(D8.3 每决策类输出 ≥1 知识库段"
                f"引用 · DEC-287 E-5 ② 只在夜链研究层)· 真核命中类: {sorted(categorized)} · "
                f"传入 citations keys: {list(self.citations.keys())} · 补 kb 引用键"
                f"(裸 'kb' / 'kb_<xxx>' / 'knowledge<xxx>' 前缀均可 · 引用真实 KB 段落)后重试 · "
                f"纯记账动作 {sorted(_KB_EXEMPT_ACTIONS)} 豁免本条"
            )
        # 🔴 闸门 8b · A1 值的真伪(形状面 · 不连库):KB 类文本值 = knowledge-base/ 下真文件;HIST 类文本值
        #   至少含一个 decision_id 形 token(「存在与否」交写口 `_gate_8b_hist_citations_exist` 连库核)。
        #   成交事实回报豁免(`_is_execution_class` · 与闸门 1 同法理 · 豁免不得扩类)。
        if not _is_execution_class(self):
            kb_ok = _KB_ROOT.is_dir()
            if not kb_ok:  # 部署异常(仓库根下无 knowledge-base)· 闸坏不阻塞主链,但留痕
                _record_gate_waiver(self, "a1_kb_citation", f"知识库根不存在:{_KB_ROOT}")
            scan = _citation_truth_scan(self.citations, check_kb=kb_ok)
            if scan["offenders"]:
                raise ValueError(_citation_truth_error(scan["offenders"], gate="闸门 8b"))
        return self

    def _kb_required(self) -> bool:
        """闸门 8 KB 必含的适用面(DEC-287 E-5 ②):研究层任务 ∧ 非成交回报 / 猜测行 ∧ 非纯记账动作."""
        return (
            self.task_id in _KB_REQUIRED_TASKS
            and self.action not in _KB_EXEMPT_ACTIONS
            and self.decision_class not in ("execution", "forecast")
        )

    @model_validator(mode="after")
    def _gate_6_dec078_bindings(self) -> DecisionInput:
        """闸门 6(DEC-078 NEW 2026-05-23)· phantom_purge 与 short_sell 字段绑定真核:

        - action='phantom_purge' → phantom_decision_id 必填(stocks domain · 防 LLM 忘传 ID)
        - action='short_sell' → short_notional 建议填(broker 融券负债 · 缺则 holdings.short_notional NULL)
        - 其他 action → phantom_decision_id 必为 None(防 LLM 串字段)
        - 其他 action → short_notional 必为 None(防 long action 误填 short 负债)
        """
        if self.action == "phantom_purge":
            if not self.phantom_decision_id:
                raise ValueError(
                    "闸门 6 · action='phantom_purge' 必填 phantom_decision_id "
                    "(UUID 字符串 · holdings.cost_basis_history 内要清的 entry decision_id)"
                )
            if self.domain != "stocks":
                raise ValueError(
                    "闸门 6 · phantom_purge 仅 stocks domain(holdings 表仅 stocks domain dispatch)"
                )
        elif self.phantom_decision_id:
            raise ValueError(
                f"闸门 6 · phantom_decision_id 仅 phantom_purge action 用 · "
                f"当前 action='{self.action}' 不允许传(防 LLM 串字段)"
            )

        if self.action == "short_sell":
            if self.domain != "stocks":
                raise ValueError("闸门 6 · short_sell 仅 stocks domain")
        elif self.short_notional is not None:
            raise ValueError(
                f"闸门 6 · short_notional 仅 short_sell action 用 · "
                f"当前 action='{self.action}' 不允许传(long 持仓没有融券负债 · 防 LLM 串字段)"
            )
        return self

    @model_validator(mode="after")
    def _gate_10_task_id_whitelist(self) -> DecisionInput:
        """闸门 10(DEC-082 NEW 2026-05-25)· task_id 白名单 enforce

        真因(Q2 audit 2026-05-25 + DEC-081 phantom cascade 真实案例):
        - 20 cron task 里 17 个都调 record_decision 写 PG decisions 表
        - 5/25 04:00-06:00 R4 round_1~5 5 round 串行 53 条 decisions 写入(vs 5/24 9 条)
        - holdings 表被 cascade phantom 污染 · evening_recommendation 拿不到原始证据
        - LLM context 被前 17 个 "verdict echo" 锚定 · reflexivity 失效 + 共识趋同

        治本路径(SKILL.md 软约束失效 · 走代码层 hard enforce):
        - 中间 task 必须改 record_intraday_analysis 写数据/证据/候选(不下决断)
        - 只有白名单 task 才能写 decisions · **名单以 `_RECORD_DECISION_WHITELIST` 常量为
          单一真相**(v6 现役 5 名 · 演变史走 git 与 DEC-082/085/112/163/171 档案 ·
          此处不复制名单防漂移 · 铁律 40.3 #4)

        task_id=None 不 enforce(老 caller 兼容 · 但建议显式传 task_id 走白名单)。

        详见 docs/decisions/DEC-082-stop-patch-mode-and-code-enforce-sink-2026-05-25.md
        """
        if self.task_id is None:
            if self.source == "scheduled_task":
                raise ValueError(
                    "闸门 10 · DEC-122 批3-6 收紧:source='scheduled_task' 时 task_id 必填"
                    "(血缘链不可静默绕过 · 传你的 task 名如 'daily_council' 走白名单)· "
                    "人工侧 source(user_dialogue 等)task_id 仍可 None · "
                    "详见 docs/decisions/DEC-122-*.md 批3-6"
                )
            # ⚠️ DEC-157(2026-07-01 · EOD-01)· user_dialogue 源自动补 task_id='user_dialogue'
            # 治 6/30·7/1 eod_log 手动交易漏传 task_id(写成 NULL)→ query_decisions(task_id='user_dialogue')
            # 查不到这几笔 → skill-47 月度审计 / DEC-132 §19 source 隔离对账 / lineage 回溯全漏。
            # 'user_dialogue' 已在白名单(第 221 行)· 自动补而非 reject = 不阻断用户记录真交易。
            if self.source == "user_dialogue":
                object.__setattr__(self, "task_id", "user_dialogue")
            return self  # 其余人工侧 source 老 caller 兼容(建议显式传 task_id 走白名单)

        if self.task_id not in _RECORD_DECISION_WHITELIST:
            raise ValueError(
                f"闸门 10 · DEC-082 task_id 白名单 enforce · "
                f"task_id='{self.task_id}' 不在白名单 "
                f"{sorted(_RECORD_DECISION_WHITELIST)} · "
                f"中间环节请走 record_intraday_analysis 写数据/证据/候选 · "
                f"不允许 record_decision 写决策(防 phantom cascade · DEC-081/082)· "
                f"详见 docs/decisions/DEC-082-stop-patch-mode-and-code-enforce-sink-2026-05-25.md"
            )
        return self

    @model_validator(mode="after")
    def _gate_14_reduce_evidence(self) -> DecisionInput:
        """闸门 14(DEC-128 A5 NEW 2026-06-12)· 减仓证据门

        真因(施工单 §1 数字底座):reduce_30 方向感知胜率 32%(t1)/34%(t5)· n=50 两周期一致 ·
        减后标的次日均超额 N —— "怕"驱动的修剪在持续亏钱。"浮亏 X%"不是减仓理由。

        enforce:trim/reduce_30 必带 evidence_tag(合法值 = `EvidenceTagLiteral` · 拒收文案由
        `evidence_tag_choices_text()` 现取,不写个数)· 缺 = 拒收(不只 prompt 劝)。sell/clear
        整体离场不拦(sell t5 82.6% 准 · 病在修剪不在离场)。其他 action 带 tag = 字段语义错位 · 拒。
        跨 domain 一致(期货修剪同纪律)。详 docs/decisions/DEC-128-*.md

        🔴 DEC-213 §1.2 / PLAN 4.2(2026-09-03)· 第四值 `target_reached`(目标兑现 / 窗口到期):
        本闸只管「有没有证据」,**不给 `target_reached` 追加任何额外义务** —— 它不进
        `_gate_disconfirming_evidence`(那道门只管 observe 侧的「达标却缩手」),
        也不进闸门 19(`_gate_reduce_structure_break_confirm` 里有显式 `target_reached` 早退 ·
        拍板 DEC-210 B-3;那道闸 2026-09-02 已改判为(略),不再是资金腿)。
        理由见 DEC-213 §2:
        DEC-128 A5 的 32% 是 t1 时代 `endgame_strategy` 批量 reduce_30 的数,
        拿它给「到目标位按纪律兑现」加反证义务是铁律 44「对谁」错配。
        """
        if self.action in _REDUCE_GATED_ACTIONS and self.evidence_tag is None:
            raise ValueError(
                f"闸门 14 · DEC-128 减仓证据门 · action='{self.action}' 必带 evidence_tag"
                f"(取值:{evidence_tag_choices_text()} · 选一 · 并在 reasons 附数据)· '浮亏 X%'不是理由 · "
                f"历史 reduce_30 方向感知胜率仅 32% · 减后标的次日均超额 +3.95% · "
                f"无证据请改 hold 并武装 armed_triggers · 详 docs/decisions/DEC-128-*.md"
            )
        _t1_downgraded_reduce = (
            self.action == "hold"
            and self.target_position_pct is not None
            and self.position_before is not None
            and float(self.target_position_pct) < float(self.position_before)
        )
        _fill_report_sell = self.decision_class == "execution" and self.actually_executed is True
        if (
            self.action not in _REDUCE_GATED_ACTIONS
            and self.evidence_tag is not None
            and not _t1_downgraded_reduce
            and not _fill_report_sell
        ):
            raise ValueError(
                f"闸门 14 · evidence_tag 仅 trim/reduce_30 用 · "
                f"当前 action='{self.action}' 不允许传(减仓证据字段语义干净 · 防 LLM 串字段)· "
                f"⚠️ 唯一例外 = **T+1 阻断日的降级减仓**:action='hold' 且 "
                f"target_position_pct < position_before(两者都必须传)—— 那是被闸门 7 推迟的"
                f"减仓裁决,证据必须留(DEC-173 ISSUE-16)· "
                f"🔴 要清仓又要留证据标签 ⇒ action='trim' + target_position_pct=0(写口记 clear);"
                f"不留标签 ⇒ action='sell' 并删掉 evidence_tag —— 不要为了带标签把清仓改成部分减仓"
            )
        return self

    # rule:hot_money.exit_day_prior
    @model_validator(mode="after")
    def _gate_override_protocol(self) -> DecisionInput:
        """DEC-289 P6 / P7-3 推翻协议格式核(2026-10-16):写了 override_of 就必须带合格依据;只施于 stocks 买入类."""
        from src.core.override_protocol import normalize_override_of, override_errors

        raw = normalize_override_of(self.override_of)
        # 🔴 W4d 回修 F7 · 回修二 G3(评审 R1-3):新爆线跟风改成只印 ⇒ 这个键不再对应任何默认否决 = 「不需要推翻的键」——
        #    传了(带不带 override_basis)都不报错,印一句;剥掉之后若没有别的键,为它写的依据一并不核(老写法
        #    `override_of=['new_burst_follower'] + override_basis` 修前被拒「传了 override_basis 却没写 override_of」)。别的键的校验一字不动。
        kinds = [k for k in raw if k != "new_burst_follower"]
        if len(kinds) != len(raw):
            self.advisory_notes.append(
                "新爆线跟风已改成只印读数,不需要推翻(override_of 里的 new_burst_follower 已忽略)"
            )
            if not kinds:
                self.override_of = None
                self.override_basis = None
                return self
        if not kinds and not self.override_basis:
            self.override_of = kinds or None
            return self
        if self.domain != "stocks" or self.action not in _BUY_CLASS_ACTIONS:
            raise ValueError(
                f"推翻协议只施于 stocks 买入类 action(收到 domain={self.domain} action={self.action})—— "
                "卖出 / 观察不需要推翻任何买入先验"
            )
        errs = override_errors(kinds, self.override_basis)
        if errs:
            raise ValueError(
                "推翻协议拒收(DEC-289 P6 · 默认先验照旧,推翻要写明推翻哪条、凭什么):\n- "
                + "\n- ".join(errs)
            )
        self.override_of = kinds
        return self

    # rule:realize.window_default_prior
    # rule:sizing.single_cap
    @model_validator(mode="after")
    def _gate_15_horizon_envelope(self) -> DecisionInput:
        """闸门 15(DEC-128 立 · DEC-214 C-1/C-3 · DEC-218 D5 三轨退净 2026-09-04)· 买入侧承诺与单只上限

        - stocks 买入类(buy/add/add_50/add_100/conditional_buy)必带 realize_window_td(≤10)
          + realize_basis(四选一);成交事实回报与做T 腿豁免(见下)
        - 单只上限 = `position_sizing.SINGLE_CAP`(单信封 · DEC-214 C-3);建议侧硬拦、既成事实侧
          只置 over_envelope 旗标(DEC-132 §4.3)
        - 🔴 三轨(core/swing/t1)已退役(DEC-218 D5):`holding_horizon` 字段已删,不再派生、不再按轨分档;
          「t1 必带止损」随轨退役(止损仍由 stop_loss_basis/trigger 配对守卫)
        - `_CONDITIONAL_EXIT_TASKS`(现役只剩 endgame_plan)的 conditional_buy 必带
          armed_triggers(无条件的条件买自相矛盾)· 🔴 daily_council 已移出(DEC-211 §1.1 /
          PLAN 2.2):庭的载体唯一 = 预案腿,载体义务由 `missing_carrier_buy` 探针承接
          (2026-09-02 订正:原写 `missing_carrier`,而那一面是卖出侧专用 · PLAN 2.11)
        - 期货/生猪 domain 不适用(域隔离)
        详 docs/decisions/DEC-218-*.md D5 / D7
        """
        if self.domain != "stocks":
            return self
        if self.action in _BUY_CLASS_ACTIONS:
            # ⭐ DEC-163 批 4 · 闸门 15c · 买入侧 deny(白名单内无买入裁决权任务的纵深第二道;
            # 真实成交回报走 execution 通道[user_dialogue/live_trading]不经此)
            if self.task_id in _BUY_SIDE_DENY_TASKS:
                raise ValueError(
                    f"闸门 15c(DEC-163 批 4 · DEC-283)· {self.task_id} "
                    f"不允许买入侧 action {self.action!r}(哨兵只否决不裁量 · 三禁);"
                    f"买入指令归夜庭作战计划与盘中执行官(作战台上午场 / 下午场 · DEC-283)· "
                    f"发现级请改 action='watch_add' 入池 + mark_fast_track 排当晚裁决庭"
                )
            # 🔴 兑现窗口 + 兑现依据必填(2026-08-29用户拍板 · DEC-198 补时间维度)
            #    为什么是买入侧而不是全表:observe / reject / 成交事实回报本来就不该被要求
            #    回答「谁来推」—— 在 DB 层写 NOT NULL 会把诚实的 observe 也拒掉,
            #    那正是哲学第 7 条「不硬凑买入侧」要防的反面。
            #    ⚠️ 与「不硬凑买入侧」不冲突:答不出「什么时候推、谁来推」的票**如实标 observe**,
            #    而不是随便填一个窗口把它凑成 buy。
            # 🔴 做T 腿豁免(DEC-203 #276④):它不是一个新的承诺,母单的承诺一个字不改。
            #    ⚠️ 这**不是**给「答不出就填 t_isolated」开的后门 —— 下面的隔离契约校验会拦:
            #    做T 腿必须指向一个**真实存在的母单**,而母单自己必带承诺。
            # 🔴 成交事实回报豁免(PLAN 1.7 · DEC-210 · L1 F-05 · 2026-09-03)
            #    为什么:`decision_class='execution'` 是**已经发生的买卖**,不是一个承诺。
            #    要求它回答「谁来推、什么时候推」= 逼用户的自主买入编一个窗口,
            #    而那一行随后会进 F0 在途承诺列 / sweep_realize_deadline / basis 集中度 /
            #    winrate_strata promise —— **一个假承诺污染四个读方**。
            #    与闸门 1 五件套豁免同法理(成交事实不编信心与证伪),豁免同样不得扩类:
            #    只认 decision_class='execution' ∧ actually_executed is True
            #    (闸门 1 已 enforce 两者同真 + source ∈ {user_dialogue, live_trading})。
            #    事后要给自主买入一个承诺,走独立 portfolio_action 行,不改这条事实行。
            _is_fill_report = self.decision_class == "execution" and self.actually_executed is True
            if _is_fill_report:
                # 事实行不携带承诺:传了也不落库(否则 SQL 判据「execution 买入 realize_* 恒 NULL」
                # 只能靠人自觉),但**留痕回贴 advisories,不静默改写**(D3 静默改写正是审计在治的病)。
                if self.realize_window_td is not None or self.realize_basis is not None:
                    self.advisory_notes.append(
                        f"execution_promise_dropped · 成交事实回报不带兑现承诺 · "
                        f"已丢弃 realize_window_td={self.realize_window_td} / "
                        f"realize_basis={self.realize_basis}(不入库)· "
                        f"要给这笔仓位一个承诺请另出一条 portfolio_action 行 · PLAN 1.7 / DEC-210"
                    )
                    self.realize_window_td = None
                    self.realize_basis = None
                # 🔴 但事实本身必须完整:没有股数的买入回报,占比只能沿 position_size 假派生
                #    (raw 意图列 = PLAN 1.15 治的病),phantom_purge 重算也无从下手 ⇒ 必填。
                #    ⚠️ 这不与「记账永不拒」冲突:拒的不是这笔交易的**纪律**,是这条回报的**残缺**。
                _require_fill_shares(
                    action=self.action,
                    quantity_shares=self.quantity_shares,
                    where="record_decision(decision_class='execution')",
                )
            elif self.t_isolated:
                pass
            elif self.realize_window_td is None or self.realize_basis is None:
                raise ValueError(
                    f"闸门 15 · **买入类 action 必带兑现窗口与兑现依据** · action='{self.action}' · "
                    f"realize_window_td={self.realize_window_td} / "
                    f"realize_basis={self.realize_basis} · "
                    f"为什么:RR=(目标−入场)/(入场−止损) 里**没有时间** —— 某股 XXXXXX 实测 "
                    f"RR 4.44 远超线,而同一笔在 60/250/500 天兑现年化是 +57%/+13.6%/+6.8%,"
                    f"RR 一动不动,闸看不见这个风险。 "
                    f"realize_basis 四选一(DEC-119 门槛① 原文):earnings_window 业绩/预告窗 · "
                    f"chain_leadlag 产业链传导 · capital_accumulation 主力建仓完成 · "
                    f"theme_ignition 题材点火。 "
                    f"🔴 **答不出就如实标 observe**,不许为了凑买入侧随便填一个窗口。"
                )
            # 🔴 DEC-214 C-1(拍板 DEC-210 §1 C-1 · 2026-09-02)· **下注层窗口上限 = 10 交易日**
            #    为什么在这里而不是 Field(le=10):Field 级约束会在 model_validator 之前触发,
            #    ① 上面那条**成交事实回报豁免**就再也走不到 —— 一条带 realize_window_td=40 的
            #       execution 回报本该被「丢弃并留痕 advisory」,却会变成整条拒收
            #       (违反 DEC-132 §4.3「账本绝不拒记真实持仓」);
            #    ② pydantic 的默认文案只会说 "less than or equal to 10",而这条拒收的**全部价值**
            #       在于告诉 LLM 该改走哪条路(与 `_detect_100x_error` 同法理:默认文案 not informative)。
            #    ⚠️ 只施于**买入类**:observe / reject / sell 侧的长周期窗口是研究层的话,不受此闸
            #       (关账判据也只查买入类:`DEC 日起买入类 max(realize_window_td) ≤ 10`)。
            elif int(self.realize_window_td) > _BET_WINDOW_MAX_TD and "bet_window" in (
                self.override_of or []
            ):
                # 🔴 DEC-289 P6(2026-10-16):T≤10「无例外」改默认先验 —— 已按推翻协议推翻(依据由 `_gate_override_protocol` 核过)
                self.advisory_notes.append(
                    f"override_bet_window · realize_window_td={self.realize_window_td} > {_BET_WINDOW_MAX_TD} · "
                    f"按推翻协议推翻默认先验(DEC-289 P6)· 周会单列 override_of 读数"
                )
            elif int(self.realize_window_td) > _BET_WINDOW_MAX_TD:
                raise ValueError(
                    f"闸门 15 · **下注层兑现窗口上限 {_BET_WINDOW_MAX_TD} 个交易日** · "
                    f"action='{self.action}' · realize_window_td={self.realize_window_td} · "
                    f"🔴 **这不是「你这笔不够好」,是「你把它登记错了地方」**(哲学 1:闸只拒收"
                    f"不合规的登记方式,永不替用户决定买不买)。 "
                    f"为什么是 10:这是打法定义 —— 做主线、不限周期(主线龙头 · 分歧 / 回踩 / 确认 · DEC-283 K4),"
                    f"下注层的兑现窗 ≤{_BET_WINDOW_MAX_TD} 是默认先验(DEC-289 P6);距点火天数与离点火位是另一回事,"
                    f"只是必答读数(DEC-298)。 "
                    f"🔴 **兑现窗 >{_BET_WINDOW_MAX_TD} 的论点是研究层资产** —— 正确走法:"
                    f"① `record_active_direction` 把这条论点写进**方向图**(四价:入场/止损/目标/离场)· "
                    f"② 给它武装**点火触发器 = advisory 观察腿**(above 点火位 / event 催化)· "
                    f"③ 点火触发后机器叫醒执行官,由执行官白天按五行下(兑现窗 ≤{_BET_WINDOW_MAX_TD})。 "
                    f"「三年十倍的早期埋伏」照研究照进方向图,**只是不在今晚以 T=40 的名义下注**。 "
                    f"🔴 **DEC-289 P6(2026-10-16)起这是默认先验,不是无例外**:若你有 ≥2 类独立的筹码 / 资金结构读数"
                    f"(如一致看多锁仓 / 承接 · 20 日买方机构 · 强手成本远低于现价)且主线不在退潮,"
                    f"传 `override_of=['bet_window']` + `override_basis` 推翻(仓位照以损定仓)。 "
                    f"详 DEC-214 C-1 / DEC-210 §1 C-1 / DEC-289 P6"
                )
            # 🔴 DEC-218 D5(2026-09-04):「买入类必带 holding_horizon」与「t1 必带止损」随三轨退役删除。
            # 🔴 DEC-218 D5:统一引用 position_sizing.SINGLE_CAP(单信封 · DEC-214 C-3 单值 20%)
            cap = _SINGLE_CAP
            if self.quantity_pct is not None and self.quantity_pct > cap:
                # ⚠️ DEC-132 §4.3(line 80)钦定(2026-06-15)· 账本记事实 · 闸门管建议:
                #   conn 层按 actually_executed 分流:True/None → 不 raise,写 over_envelope advisory 旗标;
                #   False(系统建议侧 20 cron task 必传)→ 维持轨道软上限硬拦(防系统建议侧超**单股上限**)。
                #   (哲学层 人在环中/Authority B · 系统只建议不拦截用户真实买入 · 哪怕单票全仓)
                # ⚠️ G-01 修(2026-06-16 审计)· 原 `is True` 把 None(默认/手动对话/券商对账 reconcile)
                #   误落 else 拒记 · 与 §4.3「True/None 豁免」+ dispatch 层(:1381 None→照常写仓)矛盾
                #   → 改 `is not False` 对齐(账本绝不拒记真实持仓)· 重大变更需用户当场拍板
                #   不允许凭感觉删除 · 详见 docs/decisions/DEC-132-*.md §4.3 + §G-01
                if self.actually_executed is not False:
                    self.over_envelope = True
                else:
                    raise ValueError(
                        f"闸门 15 · 单只上限超限(系统建议侧)· 单只上限 {cap:.0%}"
                        f"(position_sizing.SINGLE_CAP · 单信封 · DEC-214 C-3)· "
                        f"传入 quantity_pct={self.quantity_pct}(={self.quantity_pct:.0%})· "
                        f"DEC-132 §4.3:仅系统建议侧(actually_executed=False)硬拦 · True/None 记真值+advisory 旗标不拦"
                    )
            # ⚠️ DEC-163 批 2(2026-07-12)· target_position_pct(下注单目标总权重)同步复核信封 cap:
            #   目标权重超轨道单只上限与增量超限同罪(下注单是决策层权威 · 不复核 = 信封被 target 绕过)·
            #   同款 §4.3 分流:建议侧硬拦 / 既成事实侧 over_envelope 旗标不拦。
            if self.target_position_pct is not None and self.target_position_pct > cap:
                if self.actually_executed is not False:
                    self.over_envelope = True
                else:
                    raise ValueError(
                        f"闸门 15 · 下注单目标权重超单只上限(系统建议侧 · DEC-163)· "
                        f"单只上限 {cap:.0%}(position_sizing.SINGLE_CAP)· 传入 target_position_pct="
                        f"{self.target_position_pct}(={self.target_position_pct:.0%})· "
                        f"目标权重是决策层权威 · 超信封请给降档 target 或走用户拍板"
                    )
            if (
                self.action == "conditional_buy"
                and self.task_id in _CONDITIONAL_EXIT_TASKS
                and not self.armed_triggers
            ):
                raise ValueError(
                    f"闸门 15 · 出口任务 {self.task_id} 的 conditional_buy 必带 armed_triggers"
                    f"(触发条件数组)· 无条件的条件买自相矛盾 · 条件落库后盘中 trigger_scan "
                    f"5 分钟机器盯(替代人肉多轮重查 · DEC-128 N6)"
                )
        # ⚠️ DEC-173 批4 F3(b):只有口径没有价 = 无意义(且会让消费侧以为有止损)。
        # 反过来**不拦**(有价无口径 = 存量 210 笔的常态,按 unknown→close 保守执行)。
        # 🔴 位置在闸门15 全块**之后**、与 `return self` 同缩进 —— 首版误插进买入侧分支中间,
        #   把 Kelly 信封那一整段变成 raise 之后的死代码(闸门15 直接失效)。既有守卫真红了 6 个。
        if self.stop_loss_basis is not None and self.stop_loss_trigger is None:
            raise ValueError(
                f"stop_loss_basis='{self.stop_loss_basis}' 但没传 stop_loss_trigger —— "
                "只有口径没有价位,机械层无从核对。要么两个都传,要么都别传。"
            )
        return self

    # rule:gates.g20_family
    @model_validator(mode="after")
    def _gate_20_cycle_phase_consistency(self) -> DecisionInput:
        """闸门 20(DEC-218 D0 · 2026-09-04)· 主力周期段一致性闸(pydantic 层 · 0-DB)

        - stocks 买入类(_BUY_CLASS_ACTIONS)**必答** `cycle_phase`;🔴 DEC-287 E-1(2026-10-14 · 口径变更)起**只有 distribute 拒新买**
          (派发禁新买 · 判据 = 本线线状态 · DEC-312);accumulate / unknown 可买(unknown 必带 unknown_kind + unknown_resolver · 20b / 20c)。
          旧「必须 = early_markup」退役:庭买单次日 +2.4%(n=34)· observe +0.8%(n=116 · 27 只涨停)· reject −0.4%(n=26)。
        - 裁决庭(`_CYCLE_PHASE_REQUIRED_TASKS`)每票必答(候选票 + 持仓法庭每仓 · 四值任一)。
        - 豁免:成交事实回报(execution ∧ actually_executed)· 做T 腿(t_isolated · 不是新承诺)。
        - 期货/生猪 domain 传了拒收(域隔离 · 同闸门 15 款式)。
        🔴 顺序:在闸门 15 之后 —— 缺兑现窗口的买入先被 15 拒(它的文案教「如实标 observe」),
           本闸只在承诺齐全后再问「哪一段」;两闸文案不互相淹没。
        详 docs/decisions/DEC-218-*.md D0(动作跟段走表 + 判据「买入类传 distribute 被拒」)
        """
        if self.domain != "stocks":
            if self.cycle_phase is not None:
                raise ValueError(
                    f"闸门 20 · 域隔离 · domain='{self.domain}' 不适用主力周期段 cycle_phase"
                    f"(DEC-218 D0 是 A 股题材行情的主力视角 · 期货/生猪 domain 留 None)· "
                    f"传入 '{self.cycle_phase}' 拒收"
                )
            return self
        if self.decision_class == "execution" and self.actually_executed is True:
            return self  # 账本记事实(DEC-132 §4.3)· 段不是事实行的义务 · 传了照记
        if self.decision_class == "forecast" and self.action not in _BUY_CLASS_ACTIONS:
            # `#853` ①(2026-10-09 · 10-08 夜庭实测被拦两次):猜测行按定义「不受 T≤10 / early_markup 约束」
            #   (2026-09-07用户拍板 · action='observe' · 不进扳机 / 下注单 / 候选面)⇒ 不是候选裁决,不施
            #   「庭每票必答段位」;传了照记。买入类 forecast 不存在(仍走下面的买入闸)。
            return self
        if self.action in _BUY_CLASS_ACTIONS:
            if self.t_isolated:
                return self  # 做T 腿不是新承诺(DEC-203 #276④)· 母单已答过段
            if self.cycle_phase is None:
                raise ValueError(
                    f"闸门 20 · **买入类 action 必答主力周期段 `cycle_phase`**(DEC-218 D0 · "
                    f"决策立场 = 主力视角)· action='{self.action}' · 四选一:`accumulate` 吸筹 / "
                    f"`early_markup` 拉升早段 / `distribute` 派发 / `unknown` 判不出;依据 ≥2 条"
                    f"读数写进 `cycle_phase_basis`(证据包 D0 行);派发看这条线自己的状态(`distribute_signal='line_state_confirmed'` · 依据引 ≥2 类本线读数 · DEC-312),"
                    f"拥挤读数(人气 / 融资 / 连板高度 / 炸板 / 游资出口 / 主力派发 / 户数 / 获利盘)进仓位与止损、"
                    f"不决定段位。🔴 DEC-287 E-1:段位不是买入闸 —— 只有 `distribute` 拒新买;答不出写 `unknown`"
                    f"(带 unknown_kind + unknown_resolver)照样可以买入,不许凑段。"
                )
            if self.cycle_phase == "distribute":
                raise ValueError(
                    f"闸门 20 · **派发段禁新买**(DEC-218 D0 · DEC-287 E-1 保留的那一半)· action='{self.action}' "
                    f"是买入类,而 cycle_phase='distribute'(判据 = 这条线自己的状态连续两日 ≥2 类成立 = 派发确认 · DEC-312):"
                    f"⇒ 如实标 observe / 持仓侧出终态;不许把段改掉来凑买入。"
                    f"(accumulate / unknown 自 2026-10-14 起不再拦买 —— unknown 必带 unknown_kind + unknown_resolver)"
                )
            # 🔴 DEC-287 E-1:accumulate / unknown 的买入放行 ⇒ unknown 的两义记账 + 解判读数(20b / 20c)对买入类同样生效
            self._gate_20b_unknown_kind()
            return self
        if is_court_light_verdict(self.task_id, self.domain, self.action, self.decision_class):
            return (
                self  # DEC-327 A-3:庭的观察 / 否不必答段位;传了照存(不核 unknown 两义 / 解判读数)
            )
        if self.task_id in _CYCLE_PHASE_REQUIRED_TASKS and self.cycle_phase is None:
            raise ValueError(
                f"闸门 20 · **裁决庭 / 盘中作战台两场每票必答主力周期段 `cycle_phase`**(DEC-218 D0「三处必答」:庭每只"
                f"候选票 + 持仓法庭每仓)· task_id='{self.task_id}' · action='{self.action}' · 四选一 "
                f"accumulate / early_markup / distribute / unknown,依据 ≥2 条读数写进 reasons;"
                f"答不出写 `unknown`,不许凑。持仓侧 `distribute` 必出终态(兑现腿上移 / 减仓议案 · "
                f"离场证据第五类 distribution)。"
            )
        self._gate_20b_unknown_kind()
        return self

    # rule:gates.g20_family
    def _gate_20b_unknown_kind(self) -> None:
        """闸门 20b(DEC-243 D2.2 · 2026-09-25)· `unknown` 两义记账 —— data_gap 必点名缺的源,judgment 不点源.

        病(AUDIT-2026-09-25 §4.3):`unknown` 54/117 = 46%,主成因之一是资金数据缺位(基础池烧穿 → 雷达 partial),
        数据层病直接变成决策层零产出,而账上分不出「判不出」与「没数据」。治:拆两义分桶(「unknown 不下注」已随 DEC-287 E-1 退役)。
        🔴 DEC-287 E-1(2026-10-14)起买入类 + unknown 也过本闸(unknown 可买 · 必带 kind + resolver)。
        """
        if self.cycle_phase != "unknown":
            # 段不是 unknown ⇒ 两义字段没有意义:**忽略不落账**(不拒收 —— 一个过期模板字段不该让整条裁决写不进去;
            # 也不许为了记账改段)。`update_log` 只在 unknown_kind 非空时写 dec243_unknown_kind,清掉即不落。
            self.unknown_kind = None
            self.unknown_gap_sources = None
            self.unknown_resolver = None
            return
        if self.unknown_kind is None:
            raise ValueError(
                f"闸门 20b · **`cycle_phase='unknown'` 必带 `unknown_kind`**(DEC-243 D2.2 · 两义记账):"
                f"`data_gap`(数据缺位 · 同传 `unknown_gap_sources` 点名缺的源,键与证据包覆盖表同名)/ "
                f"`judgment`(数据齐全但读数矛盾)· {self.stock_code} · task_id='{self.task_id}' · "
                f"DEC-287 E-1 起 unknown 可买,这一格让周会分得出「判不出」与「没数据」。"
            )
        if self.unknown_kind == "data_gap":
            if not self.unknown_gap_sources:
                raise ValueError(
                    "闸门 20b · `unknown_kind='data_gap'` 必点名缺的源 `unknown_gap_sources`(≥1 · 键 ∈ 证据包覆盖表:"
                    + " / ".join(COVERAGE_INPUT_KEYS[:12])
                    + " …)—— 说不出缺哪个源的「缺数据」不是 data_gap,改 judgment"
                )
            bad = [x for x in self.unknown_gap_sources if x not in COVERAGE_INPUT_KEYS]
            if bad:
                raise ValueError(
                    f"闸门 20b · `unknown_gap_sources` 含覆盖表外的键 {bad} · 合法键 = `coverage_keys.COVERAGE_INPUT_KEYS`"
                    f"(与证据包包头「输入覆盖表」的「输入类」列同名 · 周会要按它对分母)"
                )
        elif self.unknown_gap_sources:
            raise ValueError(
                "闸门 20b · `unknown_kind='judgment'` 不点源(`unknown_gap_sources` 留空);"
                "数据真缺就改 data_gap 并点名"
            )
        if self.decision_class is None:
            return  # 未传 ⇒ 写库前由映射矩阵推出后再核(`_gate_20c_resolver_at_write`)
        if self.decision_class != "candidate_verdict":
            self.unknown_resolver = None
            return
        if len((self.unknown_resolver or "").strip()) < UNKNOWN_RESOLVER_MIN_CHARS:
            raise ValueError(gate_20c_message(self.stock_code))

    # rule:desk.directive_basis
    # rule:desk.buy_five_lines
    @model_validator(mode="after")
    def _gate_21_intraday_reason_class(self) -> DecisionInput:
        """闸门 21 · 作战台两场的动作必带依据类(DEC-218 ⑧-2 · DEC-283 K3 / K6 · DEC-338 改写买入半).

        - task_id ∈ 作战台两场 ∧ stocks ∧ 非成交回报 ⇒ 必带 `reason_class`;其他 task 传了拒收(它是作战台的词)
        - 买入(新开与加仓 · 非做T)只收两类:`desk_entry`(五行或用户坚持 · 不挂父决策 · 规则键 desk.buy_five_lines)·
          (DEC-341 起恐慌日的宽基也走 desk_entry 五行 · `book='contra'`)· 买入的 `playbook_clause` 一律拒并指路。`line_new_first` / `offlist_approved` 已退役(DEC-338 · 拒收并指路)
        - 做T 先买腿(`t_isolated`)照旧直过(母单已答过 · 快核另核「只许先卖后买」)
        - 卖出 / 非指令动作照旧:必带 reason_class + parent_decision_id
        """
        if self.task_id not in _INTRADAY_REVIEW_TASKS:
            if self.reason_class is not None:
                raise ValueError(
                    f"闸门 21 · reason_class 只属盘中作战台两场 {sorted(_INTRADAY_REVIEW_TASKS)} · "
                    f"task_id='{self.task_id}' 传了拒收(DEC-218 ⑧-2 · DEC-283)"
                )
            return self
        if self.domain != "stocks":
            return self
        if self.decision_class == "execution" and self.actually_executed is True:
            return self
        if self.reason_class in ("offlist_approved", "line_new_first"):
            raise ValueError(
                f"闸门 21 · reason_class='{self.reason_class}' 已退役(DEC-338)—— 盘中买入(新开与加仓)一律 "
                "reason_class='desk_entry' + basis_kind='discretion' + basis_readings 五行(不挂父决策 · 规则键 desk.buy_five_lines);"
                "用户坚持的买入 basis_kind='user_insist'"
            )
        if self.reason_class == "desk_entry":
            if self.action not in _BUY_CLASS_ACTIONS or self.t_isolated:
                raise ValueError(
                    "闸门 21 · reason_class='desk_entry' 只收买入(新开与加仓 · 不是做T 腿);卖出走 playbook_clause / reading_shift"
                )
            if (p := _desk_buy_class_problem(self)) is not None:
                raise ValueError(p)
            if self.parent_decision_id:
                raise ValueError(
                    "闸门 21 · desk_entry 不挂父决策(parent_decision_id 留空)—— 买入的依据就是这一张的五行(恐慌日的宽基同样:book='contra' 五行)"
                )
            if str(self.playbook_ref or "").strip():
                raise ValueError(
                    "闸门 21 · desk_entry 不引剧本条款(playbook_ref 留空)—— 夜里不再出买单剧本;入场类别写在 basis_readings.entry_class"
                )
            if self.basis_kind == "discretion" and (
                self.price is None or self.stop_loss_trigger is None
            ):
                raise ValueError(
                    "闸门 21 · desk_entry 必带 price(申报价)与 stop_loss_trigger(止损 = 生效止损 · 股数上限按它与 2 × ATR 较宽的算)"
                )
            return self
        if self.action in _BUY_CLASS_ACTIONS and not self.t_isolated:
            # 🔴 DEC-341:买入挂父 / 引条款那一路(连恐慌腿那一支)退了 ⇒ 一律 desk_entry
            raise ValueError(
                _desk_buy_class_problem(self) or f"闸门 21 · {_desk_buy_playbook_retired()}"
            )
        if self.action in _BUY_CLASS_ACTIONS:
            # 做T 先买腿(t_isolated)· 母单已答过(快核另核「只许先卖后买」)
            # 🔴 集成评审 M2(2026-11-23 · 探针:亏钱闸锁着时 t_isolated + 不写依据类 + 随便挂一条买入母单 ⇒ 当场成交):
            #    做T 只对有底仓的票(作战台规格 §1.3)⇒ 先买腿必带 playbook_clause + parent_decision_id;同票 / 有底仓在写口连库核
            if self.reason_class != "playbook_clause" or not self.parent_decision_id:
                raise ValueError(
                    f"闸门 21 · {T_BUY_NOT_A_T} · 做T 先买腿必带 reason_class='playbook_clause' 与 parent_decision_id"
                    "(= 该仓那条持仓决策:近 5 个交易日作战计划里这只票持仓剧本挂的那条夜庭决策 · 作战台规格 §1.3;母单 t_parent_decision_id = 该仓那笔带兑现承诺的买入)"
                )
            return self
        # 作战台自放行的 executable 腿(闸门 15b 例外 · 原 DEC-199 尾盘产单 · DEC-283 起两场同权)是**产单**不是盘中动作的议案:
        # 它没有夜庭母决策可挂;候选资格(方向内 ∧ 红旗干净 ∧ early_markup)由闸门 20 与 spec 管。
        if self.task_id in _SELF_ARM_TASKS and any(
            str(t.get("tier") or "").lower() == "executable" for t in (self.armed_triggers or [])
        ):
            return self
        if self.reason_class is None:
            raise ValueError(
                f"闸门 21 · 盘中作战台 task_id='{self.task_id}' 的动作 action='{self.action}' **必带 reason_class**:"
                f"指令(卖 / 减 / 做T)按持仓剧本 = playbook_clause(+ playbook_ref)· 剧本外持仓卖出 = reading_shift(basis_kind 同名 · "
                f"≥{READING_SHIFT_MIN} 条带时间戳读数 · DEC-287 D-1 · DEC-289 P4-B);非指令动作五选一 pre_registered / hard_red_flag / "
                f"distribution / carrier_conversion / upstream_fact_check(DEC-218 ⑧-2 · #533 · DEC-283)· "
                f"凭「感觉不好 / 等等看」不在表里;其余想法写 action='observe' 议案"
            )
        if not self.parent_decision_id:
            raise ValueError(
                f"闸门 21 · 盘中复核槽的动作必带 parent_decision_id(夜庭那条决策 · 挂回去才能被记分)· "
                f"task_id='{self.task_id}' action='{self.action}' reason_class='{self.reason_class}'"
            )
        return self

    @model_validator(mode="after")
    def _gate_15b_armed_trigger_value_numeric(self) -> DecisionInput:
        """闸门 15b(DEC-129 体检治本 2026-06-13)· armed_triggers value 类型守卫

        above/below 是 trigger_scan 5 分钟机器扫的价格触发器(纯 float 比对 ·
        trigger_scan_job._trigger_matches 对非数字 float() 失败静默 return False)·
        LLM 把人类语义('回调至26-28甜点')塞进 value → 武装空转永不 fire → 漏机会
        (红线 9 · 06-13 narrative_radar 首跑 3 条文字 value 实证:601899/XXXXXX/XXXXXX)。
        修:above/below 的 value 必须可 float;区间/文字条件进 confirm;事件类用 type='event'。
        ⚠️ DEC-129 钦定 · 重大变更需用户当场拍板(铁律 11)。
        """
        if not self.armed_triggers:
            return self
        # 2026-07-05 统一修改批:同组重复 type 拒收 —— 台账幂等键 (code,armed_by,type) 下
        # 阶梯挂价第二档会静默覆盖第一档(只盯最后一档 · 漏 fire)· 阶梯合并进 confirm 或拆 event
        seen_types: set[str] = set()
        for i, trig in enumerate(self.armed_triggers):
            # 🔴 DEC-211 §1.1 / PLAN 2.3(2026-09-02)· **executable 只能由 record_trade_plan 产生**。
            #   直挂路(本工具 → candidate_pool._add_raw → trigger_ledger.arm_from_jsonb → _arm_one)
            #   产出的 executable 腿 **不经预案层**:没有 playbook_id ⇒ 当年的哨兵放行(🪦 DEC-338 随夜里买单已退役)、寿命=入场窗、
            #   同标同向唯一这三条契约对它一条都管不到(审计 M1:活 executable 腿 26 条里
            #   10 条无 plan 血缘;09-01 #1604 直挂腿 09:30 就推了执行卡,而同价 #1605 预案腿
            #   还停在 pending_arm 等哨兵)。
            #   ⚠️ 硬拒不降级:静默降 advisory 会让庭以为「执行档已挂上」而其实只是观察腿
            #     —— 那正是本轮要治的「假的可执行性」。要 executable 就走 `record_trade_plan`。
            #   唯一例外 `endgame_plan`:t1 直入腿 self-arm(DEC-199 §2.6 · 腿 14:48 就要被扳机
            #     核对,等不到次晨常规放行方),它的载体仍是预案,只是自己放行。
            #   🔴 DEC-338(W4d · 回修 F6):这一例外只剩卖出腿 —— 方向与台账同一个判法(`trigger_ledger.judge_leg_side` ·
            #     腿型 → 写方 → `arm_side_of(文案)` → 文案):判成 sell 才放;buy 拒(白天买入不挂腿 · 走 desk_entry 指令);
            #     unknown(空文案)拒(卖出腿写 action_on_fire='sell')。夜里写口 `trigger_ledger._arm_one` 同口径拒「可执行 ∧ 不是 sell」,
            #     两边合起来不会出现「15b 放了、台账拒了」⇒ 整条决策回滚。
            if str(trig.get("tier") or "").lower() == "executable":
                if self.task_id not in _SELF_ARM_TASKS:
                    raise ValueError(
                        f"闸门 15b · armed_triggers[{i}].tier='executable' 拒收(DEC-211 §1.1 载体唯一)· "
                        f"task_id={self.task_id!r} · executable 执行档**只能由 `record_trade_plan` 产生** "
                        f"—— 直挂腿没有 playbook_id,预案层的同标同向唯一对它管不到"
                        f"(09-01 #1604 直挂腿 09:30 推执行卡,同价 #1605 预案腿还在等哨兵,"
                        f"两张卡互相矛盾 · 当年的实证)· "
                        f"正解:本工具只落决策 + advisory 观察腿(去掉 tier 或写 tier='advisory'),"
                        f"持仓的卖出执行档另调 `record_trade_plan` 建卖出预案腿(DEC-338 起它只收卖出侧)· "
                        f"例外只有 {sorted(_SELF_ARM_TASKS)} 的卖出腿"
                    )
                # 🔴 回修二 G4 ②(评审 R1-12):买入类决策(desk_entry · 恐慌腿 · 换仓买腿 · 加仓 · 条件买)不挂任何可执行腿 ——
                #    白天的买入指令不挂腿,成交后的保护腿由出场结构给;卖出类 / 持有类决策挂可执行卖出腿照旧
                if self.action in _BUY_CLASS_ACTIONS:
                    raise ValueError(
                        f"闸门 15b · 买入类决策(action={self.action!r})不挂可执行腿(armed_triggers[{i}])—— "
                        "🪦 白天买入指令挂可执行腿已退役(DEC-338):止损写 stop_loss_trigger · 兑现位写 next_day_plan.realize_target;"
                        "成交后的保护腿由出场结构给"
                    )
                ok, why = desk_self_arm_leg_ok(trig, task_id=self.task_id, source=self.source)
                if not ok:
                    raise ValueError(f"闸门 15b · armed_triggers[{i}] {why}")
            ttype = str(trig.get("type", "")).lower()
            if ttype in seen_types:
                raise ValueError(
                    f"闸门 15b · armed_triggers[{i}] 重复 type={ttype!r} · "
                    f"台账幂等键 (code,armed_by,type) 下同组第二档静默覆盖第一档(漏 fire)· "
                    f"阶梯价请合并成一条(区间写进 confirm)或拆 type='event'"
                )
            seen_types.add(ttype)
            if ttype not in ("above", "below", "event"):
                raise ValueError(
                    f"闸门 15b · armed_triggers[{i}].type={trig.get('type')!r} 非法 · "
                    f"∈ {{above, below, event}}(above/below=价格触发 机器扫 · event=事件触发 LLM 域)"
                )
            if ttype in ("above", "below"):
                raw = trig.get("value")
                try:
                    float(raw)  # type: ignore[arg-type]
                except (TypeError, ValueError):
                    raise ValueError(
                        f"闸门 15b · armed_triggers[{i}](type={ttype})的 value={raw!r} "
                        f"必须是数字价格 · trigger_scan 是纯 float 比对 · 非数字=武装空转"
                        f"永不 fire=漏机会(红线 9)· 区间/文字条件写进 confirm · 取触发"
                        f"边界价作 value(如'回调至26-28甜点'→ value=28 type=below + "
                        f"confirm='进入26-28甜点区间')· 事件类条件改 type='event'"
                    ) from None
        return self


# ────────────────────────────────────────────────────────────
# 3 · action 10→8 enum 真核映射(P0-1 → PG action_type_enum)
# ────────────────────────────────────────────────────────────


def _derive_reduce_fraction(
    position_before: float | None, target_position_pct: float | None
) -> float | None:
    """2026-07-19 P2-6 · 派生真实减幅 = (before−target)/before · 纯函数.

    仅 before>0 且 target<before(真是减仓)时有效 · 否则返 None(调用方 fallback quantity_pct)。
    治 quantity_pct 双口径失真:9cf73d7c 真实减半(0.187→0.094)按 qty=0.0934(权益占比口径)
    误落 reduce_30 · 污染 winrate_strata 减仓分桶(DEC-123 方向感知 win)。
    """
    if position_before is None or target_position_pct is None:
        return None
    try:
        before = float(position_before)
        target = float(target_position_pct)
    except (TypeError, ValueError):
        return None
    if before <= 0 or target < 0 or target >= before:
        return None
    return (before - target) / before


def _ledger_position_before(conn: Any, code: str, account_id: str) -> float | None:
    """本账户本票此刻的派生真占比(DEC-132 · 市值 ÷ 账户权益 · 与 `list_active_holdings` 同一装配)· 拿不到 ⇒ None.

    整账户取数(派生式的分母要全集 · `holdings_read._derived_position_size_by_key` 同理)· 保存点里读,失败不污染外层事务。
    """
    from src.db.accounts import apply_derived_position_size

    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT h.code, h.account_id, h.direction, h.quantity_shares, h.current_price,"
                "       h.intent_pct AS position_size, a.cash AS account_cash"
                "  FROM holdings h LEFT JOIN accounts a ON a.account_id = h.account_id"
                " WHERE h.closed_at IS NULL AND h.account_id = %s",
                (account_id,),
            )
            rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 补不上就按原样归桶(不拦写)
        logger.warning(f"record_decision · 账本仓位读取失败 · {type(e).__name__}: {e!s:.120}")
        return None
    if not rows:
        return None
    for r in apply_derived_position_size(rows, {account_id: rows[0].get("account_cash")}):
        if str(r.get("code")) == str(code) and r.get("position_size") is not None:
            return float(r["position_size"])
    return None


def _position_before_for_mapping(conn: Any, input_data: Any) -> float | None:
    """`trim` 归桶用的 position_before:调用方传了就用;没传而目标 >0 ⇒ 从账本补(2026-10-28 · 只用于归桶,不写回入参).

    病:10-28 夜庭段 A XXXXXX `trim` 目标 5%(实仓 N)没传 position_before ⇒ 减幅算不出 ⇒ 默认 reduce_30(真实减 90%)。
    """
    pb = getattr(input_data, "position_before", None)
    tgt = getattr(input_data, "target_position_pct", None)
    if (
        pb is not None
        or getattr(input_data, "action", None) != "trim"
        or tgt is None
        or float(tgt) <= 0
    ):
        return pb
    if getattr(input_data, "domain", None) != "stocks" or conn is None:
        return pb
    return _ledger_position_before(
        conn,
        str(getattr(input_data, "stock_code", "")),
        str(getattr(input_data, "account_id", "") or "main"),
    )


def _map_action_to_pg(
    action: str,
    quantity_pct: float | None,
    *,
    position_before: float | None = None,
    target_position_pct: float | None = None,
) -> str:
    """LLM P0-1 10 enum → PG action_type_enum 8 enum 真核映射.

    钦定:
    - buy / add / add_50 / add_100 → buy(加仓本质是买)
    - hold / wait_catalyst → hold(不操作)
    - ⭐ observe → observe · reject → reject(2026-07-23 拍板② 案A · A22-P2-2/3 · 0101 enum
      扩值:verdict 观察/拒绝不再折叠 hold[三天 22 条全 hold 分层失真实证]· 旧注「v2 加
      action_subtype 列」方案就此 supersede · win 侧二者入 NO_DIRECTION 不进买卖胜率
      [action_semantics 2026-07-23 同步 · DEC-146 修订])
    - sell → sell(1:1)
    - trim → 减幅细分(⭐ 2026-07-19 P2-6:position_before 与 target_position_pct 齐备时
      优先按派生真实减幅 (before−target)/before 归桶 · quantity_pct 仅 fallback · 桶界沿既有):
        - target_position_pct == 0 → clear(2026-10-28 · 不看 position_before)
        - >= 1.0 → clear(清仓 · pydantic schema le=1 真核 1.0 是唯一触发值)
        - > 0.30 → reduce_50
        - 否则(0 ~ 0.30 含)→ reduce_30(默认)

    PG action_type_enum(0001 钦定 · 0074 +conditional_buy 等 · 0101 +observe/reject):
    buy/sell/reduce_30/reduce_50/residual/clear/hold/switch/short_sell/cover_short/
    phantom_purge/conditional_buy/observe/reject。residual/switch 仅留旧 hook 系统(已废)
    写入路径 · record_decision 新写入路径永不触发(防回归铁律 11 · 旧数据兼容)。

    纯函数 · 不携带 infrastructure exception · raise ValueError 由调用方包装 MCPServerError
    (审计 Agent 1 真核 MEDIUM 钦定 · 2026-05-10 真核纠正)。
    """
    if action in ("buy", "add", "add_50", "add_100"):
        return "buy"
    if action in ("hold", "wait_catalyst"):
        return "hold"
    if action in ("observe", "reject"):
        # 2026-07-23 拍板② 案A · 1:1 落 PG 真枚举(0101)· 不再折叠 hold
        return action
    if action in ("watch_add", "watch_remove"):
        # DEC-072 钦定(2026-05-18)· watch_add/remove 是候选池操作 · 不动持仓 ·
        # PG action_type 映射 "hold"(PG enum 不加 watch_* · 真不动)· 真核 dispatch 走
        # _dispatch_to_holdings_or_candidate_pool 调 candidate_pool._add_raw/_remove_raw
        return "hold"
    if action == "sell":
        return "sell"
    if action == "trim":
        if target_position_pct is not None and float(target_position_pct) <= 0:
            return "clear"
        # 2026-07-19 P2-6 · before/target 齐备时按派生真实减幅归桶(quantity_pct 仅 fallback)
        reduce_frac = _derive_reduce_fraction(position_before, target_position_pct)
        if reduce_frac is None:
            reduce_frac = quantity_pct
        if reduce_frac is None:
            return "reduce_30"
        if reduce_frac >= 1.0:
            return "clear"
        if reduce_frac > 0.30:
            return "reduce_50"
        return "reduce_30"
    # DEC-078 NEW(2026-05-23 · 4 件 schema gap 治本 · alembic 0023 加 3 新 PG enum)
    if action == "short_sell":
        return "short_sell"  # PG enum NEW(0023)
    if action == "cover_short":
        return "cover_short"  # PG enum NEW(0023)
    if action == "cover_partial":
        # 对称 trim · 对 short 减仓 · 跟 long trim 走相同 PG 减仓 enum
        if quantity_pct is None:
            return "reduce_30"
        if quantity_pct >= 1.0:
            return "cover_short"  # 全平 → cover_short
        if quantity_pct > 0.30:
            return "reduce_50"
        return "reduce_30"
    if action == "phantom_purge":
        return "phantom_purge"  # PG enum NEW(0023)
    # DEC-085 v8 P1-2 NEW(2026-05-29)→ ⚠️ DEC-128 N4 改独立映射(2026-06-12 · PG enum 0074 加值)
    # 旧映射 'buy' 污染买侧胜率统计(条件未触发的建议被当确定买入计)· 独立落 'conditional_buy' ·
    # 方向语义归买侧(action_semantics.SELL_SIDE 不含 conditional_buy → win_direction +1 · DEC-146 单一真相)·
    # dispatch 仍 buy-class(真执行时建仓)
    if action == "conditional_buy":
        return "conditional_buy"  # PG enum NEW(0074 · DEC-128 N4)
    if action == "reduce_30":
        return "reduce_30"  # 减 30% → PG reduce_30 enum(与 trim+0.30 映射一致)
    if action == "clear":
        return "sell"  # 清仓 → PG sell(用户拍板)
    raise ValueError(
        f"未知 action='{action}' · 不在 DEC-085 v8 钦定 20 enum"
        f"(原 12 + DEC-078 新 5 + DEC-085 v8 新 3:conditional_buy/reduce_30/clear)"
    )


# ────────────────────────────────────────────────────────────
# 4 · source_chain JSONB(暂存 P0-1 多余字段 · 防 PG schema 漂移)
# ────────────────────────────────────────────────────────────


def _build_source_chain(input_data: DecisionInput) -> dict[str, Any]:
    """P0-1 schema 多余字段装 source_chain JSONB · 防 PG schema 漂移真核.

    2026-05-13 真核加 symbol(期货代码 · commodity_futures/lh_pig domain 走该字段 ·
    跟商品期货.md L60 SQL `WHERE source_chain->>'symbol' = '<期货代码>'` by design 一致)。
    schema_version 真核升 v2 · 防真核新老 row 混读。
    """
    return {
        "p0_1_action": input_data.action,
        "symbol": input_data.symbol,
        "price": input_data.price,
        "quantity_pct": input_data.quantity_pct,
        "quantity_shares": input_data.quantity_shares,
        "citations": input_data.citations,
        "training_data_pct": input_data.training_data_pct,
        "data_source": input_data.data_source,
        "captured_from": input_data.captured_from,
        "raw_dialogue_excerpt": input_data.raw_dialogue_excerpt,
        "user_feedback": input_data.user_feedback,
        # DEC-161 F4(2026-07-11)· 自报本轮加载 skill 名单(提供时)· 无 PG 新列 · postflight vs 应调集合软核对
        "skills_invoked": input_data.skills_invoked,
        # ⚠️ DEC-173 批4 F3(b)· 止损口径(无 PG 新列 · 同 data_source 先例走 source_chain JSONB)。
        # 不传 → 显式记 'unknown' 而不是省略键:省略键在事后审计里跟「这条根本没止损」长得一样,
        # 而 'unknown' 明确说的是「有止损但当时没声明口径」——两者要能区分。
        "stop_loss_basis": (
            input_data.stop_loss_basis
            if input_data.stop_loss_basis is not None
            else ("unknown" if input_data.stop_loss_trigger is not None else None)
        ),
        # DEC-316(2026-10-29)· 最强加强证据(反向证据门开口的观察 / 否行 · 无 PG 新列 · 同 stop_loss_basis 先例)
        "buy_case": input_data.buy_case,
        "schema_version": "p0_1_v2_2026_05_13",
    }



#: update_log 审计键(周会 / 月审读 · 与 dec122_raw_action 同范式:写口机器派生、LLM 不传)
UNSOURCED_NUMERIC_AUDIT = "dec219_unsourced_numeric"
_A2_SAMPLE_MAX = 3
_A2_SAMPLE_CHARS = 60
_A2_NUM = r"[+\-−]?\d[\d,]*(?:\.\d+)?"
#: 数据形数字 = 带单位(% 亿 万 元 倍 股 手 只 家 板 pp bp)或 ≥2 位小数(价 / 比率);
#: 前一字符是 ASCII 字母 / 数字 / `_` / `#` / `§` / `.` 的不算(t5 / L839 / #2497 / §1.1 / T+1 这类标识)
_A2_CLAIM_RE = re.compile(
    rf"(?<![A-Za-z0-9_#§.])(?:({_A2_NUM})\s*(?:%|％|pp|bp|亿|万|元|倍|股|手|只|家|板)"
    rf"|([+\-−]?\d+\.\d{{2,}})(?![\d%％]))"
)
#: 紧跟在这些词 / 符号后的数是**阈值**(证伪条款 / 预案价位),不是数据陈述
_A2_THRESHOLD_OPS: tuple[str, ...] = (
    "≥",
    "≤",
    ">",
    "<",
    "＞",
    "＜",
    "跌破",
    "站上",
    "突破",
    "低于",
    "高于",
    "超过",
    "不足",
    "重回",
    "回到",
    "收在",
    "上破",
    "下破",
    "越过",
    "越",
    "升破",
)
#: 同一行(reasons 一条 / 证伪一行)里出现即算「带来源」:四类 + PG 标签 · 证据包家族 · MCP 工具名 · 文件引用
_A2_SOURCE_RE = re.compile(
    r"[\[【]\s*(?:MCP|PG|KB|HIST|WebSearch|WS|FILE|Decision|source|historical_decision)(?![A-Za-z])"
    r"|[\[【]\s*(?:证据包|就绪包|渲染包)"
    r"|(?<![A-Za-z0-9_])(?:query|get|list|search|resolve)_[a-z0-9_]{3,}"
    r"|[\[【][^\]】\n]*?\.(?:ya?ml|json|md|csv)",
    re.IGNORECASE,
)
_A2_SENT_SPLIT_RE = re.compile(r"(?<=[。！？!?；;])")
#: 条件句 = 假设不是陈述(证伪条款的主体)· 开头可带「反向:」「证伪②:」「①」这类标签 —— 整句不计
#: (prod 30 日试算:不排条件句时证伪段贡献了大半假阳;排掉后「证伪②:今日超大单 +13.69 亿」这类真陈述照数)
_A2_CONDITIONAL_RE = re.compile(
    r"^(?:[^\s:：,,。]{0,8}[:：]\s*)?(?:[①-⑳]|[(（]?\d{1,2}[)）.、])?\s*"
    r"(?:若|如果|如若|倘若|假如|一旦|只要|要是)"
)


def _a2_claims(sentence: str) -> list[str]:
    """一句里的数据形数字(已剔阈值)· 返数字核(去符号 / 千分位)."""
    out: list[str] = []
    for m in _A2_CLAIM_RE.finditer(sentence):
        pre = sentence[max(0, m.start() - 4) : m.start()].rstrip()
        if pre.endswith(_A2_THRESHOLD_OPS):
            continue
        tok = m.group(1) or m.group(2) or ""
        core = re.sub(r"[,+\-−]", "", tok)
        if core:
            out.append(core)
    return out


def _a2_cite_numbers(citations: dict[str, Any] | None) -> set[str]:
    """citations 全文里的数字核(去千分位)· 句中数字若出现在这里 = 该数来自某条引用."""
    if not citations:
        return set()
    txt = json.dumps(citations, ensure_ascii=False, default=str)
    txt = re.sub(r"(?<=\d),(?=\d{3})", "", txt)
    return {m.group(0) for m in re.finditer(r"\d+(?:\.\d+)?", txt)}


def _a2_distinctive(core: str) -> bool:
    """够「独特」才拿去 citations 里对:小数或 ≥3 位整数(1~2 位整数在日期里随手就能撞上)."""
    return "." in core or len(core) >= 3


def unsourced_numeric_reading(
    reasons: list[str] | None,
    falsification: str | None,
    citations: dict[str, Any] | None,
    training_data_pct: float | None,
) -> dict[str, Any]:
    """A2 · 无来源数据句机器计数(**读数不是闸** · 确定性 · 纯函数除 `at` 时间戳).

    单位 = 句(reasons 每条、falsification 每行,再按 `。!?;` 切;**不按英文 `.` 切** —— 价格有小数点)。
    一句算「数据句」⟺ 不是条件句(若 / 如果 / 倘若 / 假如 / 一旦 / 只要 … 开头 · 前面可带「反向:」「证伪②:」
    「①」标签 —— 那是假设不是陈述)∧ 含 ≥1 个数据形数字(带单位 % 亿 万 元 倍 股 手 只 家 板 pp bp,或 ≥2 位小数;
    紧跟 ≥ ≤ > < 跌破 站上 突破 低于 高于 超过 不足 重回 回到 收在 上破 下破 越(过)升破 的数算阈值不算数据)。
    数据句算「有来源」⟺ ① 它所在的**那一行**有来源标签(`[MCP:…]` `[PG:…]` `[KB:…]` `[HIST:…]`
    `[WebSearch…]` `[WS…]` `[FILE:…]` `[Decision:…]` `[source:…]` · `[证据包…]` `[就绪包…]` `[渲染包…]` ·
    MCP 工具名 `query_*` / `get_*` / `list_*` / `search_*` / `resolve_*` · `[….yaml/json/md/csv]` 文件引用),或
    ② 句中某个「独特」数字(小数或 ≥3 位整数)原样出现在 citations 全文里。

    返 `{audit, unsourced_numeric_n, numeric_units_n, samples[≤3 · ≤60 字], self_reported_training_data_pct, at}`。

    ⚠️ 已知假阳(会多数):决策自己的参数(目标权重 20.0% / 止损宽 17.2%)· 本句推导出的数(距 50.00 需反拉
    8.0%)而底数不在 citations · 只挂 `[研判场…]` 这类转述标签 · `9.24` 式日期。
    ⚠️ 已知假阴(会漏数):一行一个标签覆盖整行所有句 · 句里一个数对上 citations 就整句算有来源 ·
    无单位且 ≤1 位小数的数(PE 28 / 量比 5.6)不识别 · 紧跟阈值词的数与整条条件句一律不计(证伪条款里夹带的
    真数据会漏,如「若收盘 <5.75(09-17 起涨日收盘)」里的 09-17 收盘价)·
    行内标签只认形不核真(真伪由闸门 8b 核 citations,不核 reasons 里的行内标签)。
    ⇒ 用法:周会 / 月审把 `unsourced_numeric_n` 当**线索**读,`samples` 逐条人工判,不当判决。
    """
    cite_nums = _a2_cite_numbers(citations)
    units = 0
    unsourced: list[str] = []
    texts = [str(r) for r in (reasons or [])] + ([str(falsification)] if falsification else [])
    for item in texts:
        for line in item.splitlines():
            if not line.strip():
                continue
            line_sourced = bool(_A2_SOURCE_RE.search(line))
            for sent in _A2_SENT_SPLIT_RE.split(line):
                s = sent.strip()
                claims = _a2_claims(s) if s and not _A2_CONDITIONAL_RE.match(s) else []
                if not claims:
                    continue
                units += 1
                if line_sourced or any(_a2_distinctive(c) and c in cite_nums for c in claims):
                    continue
                unsourced.append(s)
    return {
        "audit": UNSOURCED_NUMERIC_AUDIT,
        "unsourced_numeric_n": len(unsourced),
        "numeric_units_n": units,
        "samples": [
            s if len(s) <= _A2_SAMPLE_CHARS else s[: _A2_SAMPLE_CHARS - 1] + "…"
            for s in unsourced[:_A2_SAMPLE_MAX]
        ],
        "self_reported_training_data_pct": training_data_pct,
        "at": now_cn().isoformat(timespec="seconds"),
    }


# ────────────────────────────────────────────────────────────
# 5 · PG INSERT(11 字段直接映射 + JSONB 暂存)
# ────────────────────────────────────────────────────────────


def _build_pg_conn_str() -> str:
    """构建 PG 连接字符串 · 跟 alembic env.py 同款 keyring + 环境变量."""
    pw = get_secret("pg_password")
    host = os.environ.get("CHINA_INVEST_DB_HOST", "127.0.0.1")
    port = os.environ.get("CHINA_INVEST_DB_PORT", "5432")
    user = os.environ.get("CHINA_INVEST_DB_USER", "china_invest")
    from src.db.db_safety import db_name_from_env  # A20 · 库名唯一读口

    dbname = db_name_from_env()
    # ⚠️ DEC-132 Phase A 防呆(2026-06-15)· pytest 运行期拒连生产库 · 详见 src/db/db_safety.py
    from src.db.db_safety import guard_not_prod_during_pytest

    guard_not_prod_during_pytest(dbname)
    return f"host={host} port={port} user={user} password={pw} dbname={dbname}"


_BUY_ACTIONS = frozenset({"buy", "add", "add_50", "add_100", "conditional_buy"})
_SELL_FULL_ACTIONS = frozenset({"sell", "clear"})
_REDUCE_ACTIONS = frozenset({"trim", "reduce_30", "reduce_50"})


def _read_held_shares(conn: psycopg.Connection, code: str, account_id: str) -> int | None:
    """读某持仓当前真股数(row-factory-agnostic:pool=dict_row / MCP=tuple)· 无行/NULL 返 None。"""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT quantity_shares FROM holdings "
            "WHERE code = %s AND account_id = %s AND closed_at IS NULL",
            (code, account_id),
        )
        row = cur.fetchone()
    if row is None:
        return None
    v = row["quantity_shares"] if isinstance(row, dict) else row[0]
    return int(v) if v is not None else None


def _equity_before_fill(conn: psycopg.Connection[Any], account_id: str) -> float | None:
    """成交前账户权益(现金 + long 持仓市值)· 同一连接读(本事务内尚未扣款)· 读不到 ⇒ None。

    买入侧成交回报「股数为主 · 比例派生」用(2026-10-04 情况矩阵):口径 = `accounts.compute_account_equity`
    (用户2026-06-15 拍板:分母 = 现金 + 持仓市值)。
    """
    from src.db.accounts import compute_account_equity

    try:
        with conn.cursor() as cur:
            cur.execute("SELECT cash FROM accounts WHERE account_id = %s", (account_id,))
            row = cur.fetchone()
            cash = (row[0] if isinstance(row, tuple) else row.get("cash")) if row else None
            cur.execute(
                "SELECT direction, quantity_shares, current_price, cost_price FROM holdings "
                "WHERE account_id = %s AND closed_at IS NULL",
                (account_id,),
            )
            rows = []
            for r in cur.fetchall():
                d = (
                    dict(
                        zip(
                            ("direction", "quantity_shares", "current_price", "cost_price"),
                            r,
                            strict=True,
                        )
                    )
                    if isinstance(r, tuple)
                    else dict(r)
                )
                # current_price 缺(刚建仓、行情未刷)⇒ 用成本价估市值,别让分母少一块
                if d.get("current_price") is None:
                    d["current_price"] = d.get("cost_price")
                rows.append(d)
    except Exception as e:  # noqa: BLE001 · 折算失败退回「要求传比例」的原路径
        logger.warning(f"_equity_before_fill({account_id}) 失败 · {type(e).__name__}: {e!s:.120}")
        return None
    return compute_account_equity(cash, rows)


def _auto_cash_on_trade(
    conn: psycopg.Connection,
    *,
    account_id: str | None,
    decision_id: Any,
    code: str,
    action: str,
    price: float | None,
    input_shares: int | None,
    reduce_pct: float | None = None,
    strict: bool = False,
) -> dict[str, Any] | None:
    """DEC-157 · 真实成交自动增减 accounts.cash(买-卖+ · 忽略费用)· 仅真实成交调用。

    🔴 2026-11-12 全面审计(walk-3 F5):现金流水写失败不再只打 warning ⇒ `logger.error` + 推一张 P0 告警卡(同一决策进程内只推一次)
    + 返 `{"error": …}`(调用方写进成交回执「现金流水没写成」);`strict`(机器入口 `fill_source='auto'`)⇒ 再抛出,
    整笔成交随事务回滚(持仓与现金同进同退 · 不会「有仓无扣款」· 指令照挂 · 下一拍再核)。成功 / 跳过 ⇒ None。

    买:cash -= price×真股数(input_shares 缺 → 跳过 · 不反推 · 待 set_account_cash true-up)
    卖/清:cash += price×当前持仓真股数(必须在 _close_raw 之前调 · 否则读不到已软删行)
    减仓:cash += price×当前真股数×reduce_pct(必须在 _reduce_raw 之前调)
    short/cover/watch/hold 不自动记账(融券口径复杂 · 沿 DEC-132 short 边界)。
    幂等由 accounts._apply_trade_cash_delta_raw 的 cash_ledger(decision_id UNIQUE)保证 ·
    savepoint 包裹:cash 记账失败(如迁移未跑)绝不反噬成交落库(true-up 兜底)。
    """
    from decimal import Decimal

    from src.db import accounts as _acct

    if price is None or price <= 0 or account_id is None:
        return None
    p = Decimal(str(price))
    delta: Decimal | None = None
    if action in _BUY_ACTIONS:
        if not input_shares or input_shares <= 0:
            logger.info(f"auto_cash skip · {action} {code} 无真股数 · cash 不动(待 true-up)")
            return None
        delta = -(p * Decimal(int(input_shares)))
    elif action in _SELL_FULL_ACTIONS or action in _REDUCE_ACTIONS:
        if input_shares and input_shares > 0:
            sold = int(input_shares)
        else:
            held = _read_held_shares(conn, code, account_id)
            if not held or held <= 0:
                logger.info(
                    f"auto_cash skip · {action} {code} 持仓无真股数 · cash 不动(待 true-up)"
                )
                return None
            sold = (
                held if action in _SELL_FULL_ACTIONS else int(round(held * float(reduce_pct or 0)))
            )
        if sold <= 0:
            return None
        delta = p * Decimal(int(sold))
    else:
        return None
    if delta is None:
        return None
    try:
        with conn.transaction():  # savepoint · 失败回滚到此不反噬成交主事务
            _acct._apply_trade_cash_delta_raw(
                conn,
                account_id=account_id,
                decision_id=decision_id,
                code=code,
                delta=delta,
                reason=action,
            )
    except Exception as e:  # noqa: BLE001 · 人工入口:成交照落 + 回执标明 + P0 卡;机器入口(strict)整笔回滚
        err = f"{type(e).__name__}: {e!s:.160}"
        logger.error(
            f"auto_cash 现金流水没写成 · {action} {code} delta={delta} · decision={str(decision_id)[:8]} · "
            f"{'整笔成交回滚(机器入口)' if strict else '持仓已记、现金没扣 ⇒ 账本对不上'} · {err}"
        )
        _cash_ledger_alarm(
            decision_id=decision_id, code=code, action=action, delta=delta, err=err, strict=strict
        )
        if strict:
            raise
        return {"error": f"现金流水没写成({err})· 持仓已记、现金没扣 · 请 set_account_cash 对账"}
    return None


#: 现金流水失败 P0 卡进程内去重(机器入口整笔回滚后挂单扫每分钟重试 ⇒ 同一决策只推一次)
_CASH_ALARM_SENT: set[str] = set()
#: 🔴 评审 11-12 #9:告警**不在持锁事务里同步发**(推卡要走网络 · 账户行锁会被拖住)⇒ 先收集,事务提交 / 回滚之后
#:   由调用方 `flush_cash_alarms()` 发;发成功才记进 `_CASH_ALARM_SENT`(发失败 ⇒ 留着下次 flush 再发)
_CASH_ALARM_PENDING: dict[str, Any] = {}
#: 低项 M8:两处同时 flush(挂单扫线程 / 写口)不重复发 —— 进程内锁 + 已发集合;同一轮 flush 每条只试一次
_CASH_ALARM_LOCK = threading.Lock()


def _cash_ledger_alarm(
    *, decision_id: Any, code: str, action: str, delta: Any, err: str, strict: bool
) -> None:
    """现金流水写失败 ⇒ 收集一张 P0 告警卡(事务结束后由 `flush_cash_alarms` 发 · 同一决策只发一次)."""
    key = f"cash_ledger_fail:{decision_id}"
    if key in _CASH_ALARM_SENT or key in _CASH_ALARM_PENDING:
        return
    try:
        from src.feishu.cards import CardPayload

        _CASH_ALARM_PENDING[key] = CardPayload(
            template="H",
            urgency="urgent",
            title=f"🚨 现金流水没写成 · {code} {action} · 决策 {str(decision_id)[:8]}"[:200],
            info_lines=[
                f"成交记账时现金流水(cash_ledger / accounts.cash)写失败:{err}",
                (
                    "机器入口:整笔成交已回滚(持仓与现金都没动)· 指令照挂 · 挂单扫下一拍再核;同样的错会一直重试"
                    if strict
                    else f"人工入口:持仓已记、现金没扣(应变动 {delta})⇒ 账本对不上 · 后续买单的现金上限会读到虚高的钱"
                ),
            ],
            guidance=["开发会话查错因;人工入口那一笔用 set_account_cash 按券商真值对账"],
            project_action_block="🚨 现金流水写失败(walk-3 F5 · P0)",
            priority="urgent",
        )
    except Exception as e:  # noqa: BLE001 · 告警失败不反噬成交路径(日志已记 error)
        logger.error(f"auto_cash · P0 告警卡没收集上 · {type(e).__name__}: {e!s:.120}")


def flush_cash_alarms() -> int:
    """事务提交 / 回滚之后发收集到的现金流水 P0 卡 · 发成功(送达 / 入重试队列)才记已发 · 返发成几张.

    调用点:挂单扫每张单提交 / 回滚之后(`desk_fill.run_fill_tick` · `finish_fills`)· 写口即时成交之后(`_desk_fill_now`)·
    MCP `record_execution` 结束时 · 成交事实路提交之后 · 机器代卖之后(`arrival_router._unruled_auto_sell`)。
    """
    if not _CASH_ALARM_PENDING:
        return 0
    from src.feishu.alerts import _safe_send
    from src.feishu.tiers import DELIVERED_OR_QUEUED

    with _CASH_ALARM_LOCK:
        return _flush_cash_alarms_locked(_safe_send, DELIVERED_OR_QUEUED)


def _flush_cash_alarms_locked(_safe_send: Any, delivered: Any) -> int:
    """`flush_cash_alarms` 持进程内锁的那一段(低项 M8):每条键这一轮只试一次 · 已发集合里的键直接丢掉不再发."""
    sent = 0
    for key in list(_CASH_ALARM_PENDING):
        payload = _CASH_ALARM_PENDING.get(key)
        if key in _CASH_ALARM_SENT:
            _CASH_ALARM_PENDING.pop(key, None)
            continue
        if payload is None:
            continue
        try:
            st = str(_safe_send(payload, key))
        except Exception as e:  # noqa: BLE001 · 发失败 ⇒ 留着下次再发
            logger.error(
                f"auto_cash · P0 告警卡推送失败(留着下次再发)· {type(e).__name__}: {e!s:.120}"
            )
            continue
        if st in delivered or st == "digest_only":
            _CASH_ALARM_SENT.add(key)
            _CASH_ALARM_PENDING.pop(key, None)
            sent += 1
        else:
            logger.error(f"auto_cash · P0 告警卡没送达({st})· 留着下次再发 · {key}")
    return sent


def _dispatch_reduce_fill(
    conn: psycopg.Connection,
    *,
    input_data: DecisionInput,
    decision_id: Any,
    code: str,
    acct: str,
    action_label: str,
    reduce_pct: float | None,
) -> None:
    """trim / reduce_30 的 holdings 分派 · **股数为主、比例派生**(2026-09-16 · XXXXXX 治本).

    - 传了 `quantity_shares` 且持仓有真股数 ⇒ 按股数:cash += price×股数 · 股数 ≥ 持股 ⇒ 清仓
      (`_close_raw`),否则 `_reduce_by_shares_raw`;`quantity_pct` 此时只是核对项,不参与结算
    - 没股数 ⇒ 退回 `reduce_pct`(占持仓比例 0-1)旧路径;两者都没有 ⇒ ValueError
    只在 `actually_executed is True` 时记 cash(与原 trim / reduce_30 两分支同)。
    原先 trim 与 reduce_30 各写一份分派,正是「两条写路必然漂移」的形态 —— 现共用本函数。
    """
    from src.db import holdings as _holdings

    shares = input_data.quantity_shares
    ev: dict[str, Any] = {
        "date": today_cn().isoformat(),
        "action": action_label,
        "price": input_data.price,
        "decision_id": str(decision_id),
    }
    if shares is not None and shares > 0:
        held = _read_held_shares(conn, code, acct)
        if held is not None and held > 0:
            if shares > held:
                raise ValueError(
                    f"DEC-078 dispatch · {action_label} 的 quantity_shares={shares} 超过持仓 {held} 股 · "
                    "先 get_holding 核对再回报"
                )
            if input_data.actually_executed is True:
                _auto_cash_on_trade(
                    conn,
                    account_id=acct,
                    decision_id=decision_id,
                    code=code,
                    action=action_label,
                    price=input_data.price,
                    input_shares=int(shares),
                )
            if shares >= held:
                _holdings._close_raw(
                    conn, code, acct, price=input_data.price, history_event={**ev, "qty_pct": -1.0}
                )
            else:
                _holdings._reduce_by_shares_raw(
                    conn,
                    code=code,
                    sold_shares=float(shares),
                    history_event=ev,
                    account_id=acct,
                )
            return
        if reduce_pct is None:
            raise ValueError(
                f"DEC-078 dispatch · {action_label} 传了 quantity_shares={shares} 但持仓无真股数"
                f"(held={held})· 无法按股数结算 —— 先 set 真股数对账,或补传 quantity_pct(占持仓比例 0-1)"
            )
    if reduce_pct is None:
        raise ValueError(
            f"DEC-078 dispatch · {action_label} 必填 quantity_shares(真实卖出股数 · 首选)"
            "或 quantity_pct(占持仓比例 0-1 · 0.5 = 减半 · 1.0 = 全清)"
        )
    ev["qty_pct"] = -float(reduce_pct)
    if input_data.actually_executed is True:
        _auto_cash_on_trade(
            conn,
            account_id=acct,
            decision_id=decision_id,
            code=code,
            action=action_label,
            price=input_data.price,
            input_shares=None,
            reduce_pct=float(reduce_pct),
        )
    if reduce_pct >= 1.0:
        _holdings._close_raw(conn, code, acct, price=input_data.price, history_event=ev)
    else:
        _holdings._reduce_raw(
            conn,
            code=code,
            reduce_pct=float(reduce_pct),
            history_event=ev,
            account_id=acct,  # DEC-132 Phase 1 · 账户隔离
        )


#: 成交回报里走「卖出侧股数解析」的 PG action(`clear` 落 PG 时已映射 sell,收进来只为稳妥)
_SELL_FILL_ACTIONS = frozenset({"sell", "clear", "reduce_30", "reduce_50"})


def _resolve_sell_fill(
    *,
    pg_action: str,
    quantity_shares: int | None,
    quantity_pct: float | None,
    held: float | None,
    dec_qty: float | None,
    position_before: float | None,
    target_position_pct: float | None,
) -> dict[str, Any]:
    """成交回报卖出侧:把「卖了多少」定成**股数**(纯函数 · 2026-09-16 XXXXXX 卖出登记事故治本).

    病:`record_execution` 的减仓分支只收 `quantity_pct`,描述没写口径;LLM 手里有「N 股」这个
    事实却只能换算成比例,而它周围所有数字(目标权重 / position_before / 卡面)都是**组合权重**口径,
    它换出 0.0768(权重差),工具按「占持仓 7.68%」结算成 423 股。同一分支在 `qty=None` 时**静默跳过**
    holdings,却仍把决策标成已执行(D2)。

    规则(股数是事实 · 比例只作核对 · 判不出即拒,拒的时候把两种口径各折成股数印出来):
    - 有 `quantity_shares`:≤ 持股;≥ 持股 ⇒ 清仓;`quantity_pct` 若与之不符只进 notes
    - 无股数 · sell/clear ⇒ 全部持股(语义确定)
    - 无股数 · 减仓 · 持仓有股数 ⇒ **拒收**,并印「按占持仓口径 = X 股 / 按权重差 ≈ Y 股 /
      决策派生减幅 ≈ Z 股」
    - 无股数 · 减仓 · 持仓无股数 ⇒ 只能走比例路径(`pct_legacy` · 股数保持 NULL),比例不可用即拒
    返回 {sold_shares, held, close, mode, reduce_frac, notes[, reduce_pct]}。
    """
    full = pg_action in _SELL_FULL_ACTIONS
    notes: list[str] = []
    if quantity_shares is not None and quantity_shares > 0:
        sold = float(quantity_shares)
        if held is not None:
            if sold > held + 0.5:
                raise ValueError(
                    f"报的卖出股数 {sold:g} 超过持仓 {held:g} 股 · 先 get_holding 核对再回报"
                )
            close = sold >= held - 0.5
            if quantity_pct is not None:
                implied = held * float(quantity_pct)
                if abs(implied - sold) > max(1.0, 0.01 * held):
                    notes.append(
                        f"quantity_pct={float(quantity_pct):g} 按占持仓口径 = {implied:.0f} 股,"
                        f"与所报 {sold:g} 股不一致 · 以股数为准(比例只作核对,未参与结算)"
                    )
            return {
                "sold_shares": held if close else sold,
                "held": held,
                "close": close,
                "mode": "shares",
                "reduce_frac": None if close else sold / held,
                "notes": notes,
            }
        if full:
            return {
                "sold_shares": None,
                "held": None,
                "close": True,
                "mode": "close_all_unknown_held",
                "reduce_frac": None,
                "notes": notes,
            }
        raise ValueError(
            f"持仓无真股数(quantity_shares NULL),传来的 {sold:g} 股无法换成占持仓比例 · "
            "先 set 真股数对账(或退回 quantity_pct 比例路径)"
        )
    if full:
        return {
            "sold_shares": held,
            "held": held,
            "close": True,
            "mode": "close_all",
            "reduce_frac": None,
            "notes": notes,
        }
    pct: float | None = (
        float(quantity_pct)
        if quantity_pct is not None
        else (float(dec_qty) if dec_qty is not None else None)
    )
    if held is None:
        if pct is None or not (0 < pct < 1.0):
            raise ValueError(
                "减仓成交回报缺 quantity_shares,且持仓无真股数、比例也不可用 ⇒ 无法结算 · "
                "先 set 真股数对账"
            )
        notes.append(
            "持仓无真股数 · 按 quantity_pct(占持仓比例)缩 intent_pct,股数保持 NULL(待对账)"
        )
        return {
            "sold_shares": None,
            "held": None,
            "close": False,
            "mode": "pct_legacy",
            "reduce_pct": pct,
            "reduce_frac": pct,
            "notes": notes,
        }
    parts = [
        f"减仓成交回报必带 quantity_shares(真实卖出股数)· 持仓 {held:g} 股 · 缺股数时比例的口径没法核"
    ]
    if pct is not None:
        parts.append(f"quantity_pct={pct:g} 按「占持仓比例」= {round(held * pct):g} 股")
        if position_before is not None and position_before > 0:
            parts.append(f"按「组合权重差」≈ {round(held * pct / position_before):g} 股")
    if (
        position_before is not None
        and target_position_pct is not None
        and position_before > target_position_pct >= 0
    ):
        frac = (position_before - target_position_pct) / position_before
        parts.append(
            f"决策目标 {position_before:.4f}→{target_position_pct:.4f} 的派生减幅 {frac:.4f}"
            f" ≈ {round(held * frac):g} 股"
        )
    parts.append(
        "⇒ 请传 quantity_shares=<券商成交股数>"
        "(2026-09-16 XXXXXX 实证:N 被按占持仓口径结算成 N 股,真实 N 股)"
    )
    raise ValueError(" · ".join(parts))


def _apply_sell_fill(
    conn: psycopg.Connection,
    *,
    code: str,
    acct: str,
    decision_id: Any,
    pg_action: str,
    fill_price: float,
    resolved: dict[str, Any],
    strict: bool = False,
) -> dict[str, Any]:
    """按 `_resolve_sell_fill` 的结果落 cash / holdings / 流水(成交回报卖出侧唯一写路 · 2026-09-16).

    三种形态:清仓(`_close_raw`)/ 按股数减仓(`_reduce_by_shares_raw`)/ 无股数持仓的比例路径
    (`_reduce_raw`)。cash 在仓位变更**之前**记(读的是成交前股数 · DEC-157 同约定)。
    返回给回执用的 {fill_shares, shares_before, shares_after, reduce_fraction, realized_pnl, closed,
    fill_mode[, advisories]}。
    `strict`(机器入口)⇒ 现金流水写失败整笔回滚(见 `_auto_cash_on_trade`);人工入口 ⇒ 回执 `cash_ledger_error` 如实写。
    """
    from src.db import holdings as _holdings

    mode = str(resolved.get("mode"))
    ev_base: dict[str, Any] = {
        "date": today_cn().isoformat(),
        "action": f"execution:{pg_action}",
        "price": fill_price,
        "decision_id": str(decision_id),
    }
    out: dict[str, Any] = {"fill_mode": mode}
    if resolved.get("notes"):
        out["advisories"] = list(resolved["notes"])
    if resolved.get("close"):
        held = resolved.get("held")
        _cr = _auto_cash_on_trade(
            conn,
            account_id=acct,
            decision_id=decision_id,
            code=code,
            action=pg_action,
            price=fill_price,
            input_shares=int(round(float(held))) if held else None,
            strict=strict,
        )
        if _cr and _cr.get("error"):
            out["cash_ledger_error"] = _cr["error"]
        _holdings._close_raw(
            conn, code, acct, price=fill_price, history_event={**ev_base, "qty_pct": -1.0}
        )
        out.update(
            {
                "fill_shares": held,
                "shares_before": held,
                "shares_after": 0 if held is not None else None,
                "closed": True,
            }
        )
        return out
    if mode == "pct_legacy":
        pct = float(resolved["reduce_pct"])
        _cr = _auto_cash_on_trade(
            conn,
            account_id=acct,
            decision_id=decision_id,
            code=code,
            action=pg_action,
            price=fill_price,
            input_shares=None,
            reduce_pct=pct,
            strict=strict,
        )
        if _cr and _cr.get("error"):
            out["cash_ledger_error"] = _cr["error"]
        _holdings._reduce_raw(
            conn,
            code=code,
            reduce_pct=pct,
            history_event={**ev_base, "qty_pct": -pct},
            account_id=acct,
        )
        out.update({"fill_shares": None, "reduce_fraction": pct, "closed": False})
        return out
    sold = float(resolved["sold_shares"])
    _cr = _auto_cash_on_trade(
        conn,
        account_id=acct,
        decision_id=decision_id,
        code=code,
        action=pg_action,
        price=fill_price,
        input_shares=int(round(sold)),
        strict=strict,
    )
    if _cr and _cr.get("error"):
        out["cash_ledger_error"] = _cr["error"]
    res = _holdings._reduce_by_shares_raw(
        conn, code=code, sold_shares=sold, history_event=ev_base, account_id=acct
    )
    out.update(
        {
            "fill_shares": sold,
            "shares_before": res["shares_before"],
            "shares_after": res["shares_after"],
            "reduce_fraction": round(float(res["reduce_frac"]), 6),
            "realized_pnl": res["realized"],
            "closed": False,
        }
    )
    return out


#: 武装观察(watchlist)路径认的动作 · `actually_executed=False` 时四个都走(DEC-128 A4)
_WATCH_ARM_ACTIONS = ("observe", "conditional_buy", "wait_catalyst", "hold")
#: `actually_executed` 未传(None)时也走武装观察的动作(不动 holdings 的三个 · 2026-09-28 静默丢腿治本)
_WATCH_ARM_ACTIONS_AE_NONE = ("observe", "wait_catalyst", "hold")
#: 武装回执对不齐的审计键(腿进 N 条、台账落 M 行且 M < N)
ARM_RECEIPT_AUDIT = "arm_receipt_mismatch"
#: 腿并进他方同价活腿(A22-P3-2 去重)的审计键 —— 那一行的到期与撤防归对方,决策侧留痕才不会被对方重挂抹掉
ARM_MERGED_AUDIT = "arm_merged_into_other"


def _arm_watch_legs(
    conn: psycopg.Connection,
    input_data: DecisionInput,
    decision_id: UUID,
    *,
    subpath: str,
) -> None:
    """武装观察:决策带的 `armed_triggers` → 候选池 + 台账(逐腿)· 回执写进 advisory,对不齐再落 update_log.

    ⚠️ 2026-07-19 拍板⑤ 第2层 · 武装子路径 savepoint 降级:意外异常(未来未知 trigger_ledger/镜像 bug)→
    决策本体已保 + CRITICAL/advisory/update_log 留痕同 commit(`_register_arm_failure`)· 预期校验异常
    (ValueError/MCPServerError)原样上抛(闸门语义拒收整单 · 不属「意外异常」降级面)。
    """
    from src.db import candidate_pool as _cp

    if not input_data.stock_code or not input_data.armed_triggers:
        return
    try:
        with conn.transaction():  # savepoint · 仿 :1689/:2636/:2702 范式
            ids = _cp._add_raw(
                conn,
                code=input_data.stock_code,
                source=input_data.candidate_source or "system",
                notes=f"DEC-128 armed · action={input_data.action} · decision_id={decision_id}",
                entry_stage=input_data.entry_stage,
                early_signals=input_data.early_signals,
                armed_triggers=input_data.armed_triggers,
                # DEC-158 B2 · 台账血缘:缺 armed_by 的触发器兜底到 task_id(治 unknown 13)
                armed_by_default=input_data.task_id or input_data.source or "manual",
                source_decision_id=str(decision_id),
            )
    except (MCPServerError, ValueError):
        raise
    except Exception as arm_err:  # noqa: BLE001 · 拍板⑤ · 意外异常降级保决策本体
        _register_arm_failure(conn, input_data, decision_id, subpath, arm_err)
        return
    _arm_receipt(conn, input_data, decision_id, ids=list(ids or []), subpath=subpath)


def arm_receipt_text(legs_in: int, ids: list[int]) -> tuple[str, bool]:
    """武装回执一句话 + 是否对不齐(纯函数)· 对不齐 = 台账行数 < 传入腿数(同键合并 / 跨武装方同价去重 / 非 dict 腿)."""
    rows = list(dict.fromkeys(ids))
    shown = "/".join(f"#{i}" for i in rows[:8]) + (f"…(+{len(rows) - 8})" if len(rows) > 8 else "")
    if len(rows) >= legs_in:
        return f"武装回执:{legs_in} 条腿 → 台账 {len(rows)} 行 {shown}", False
    return (
        f"⚠️ 武装回执对不齐:传入 {legs_in} 条腿,台账只落 {len(rows)} 行 {shown or '(零行)'} —— "
        f"同 (类型, 方向) 的腿没写不同的 `leg` 名会原地合并成一行;他方已有同价同向活腿会去重并入对方那一行;"
        f"非 dict 的腿被跳过。要两条都活着 ⇒ 给每条腿写不同的 `leg` 名后重落,或 `list_trigger_ledger` 核一遍",
        True,
    )


def _arm_receipt(
    conn: psycopg.Connection,
    input_data: DecisionInput,
    decision_id: UUID,
    *,
    ids: list[int],
    subpath: str,
) -> None:
    """回执进 advisory(每次);对不齐时再落 `update_log[audit=arm_receipt_mismatch]`(与决策同 commit · savepoint 隔离)."""
    legs_in = len(input_data.armed_triggers or [])
    note, mismatch = arm_receipt_text(legs_in, ids)
    input_data.advisory_notes.append(note)
    _note_merged_legs(conn, input_data, decision_id, ids=ids, subpath=subpath)
    if not mismatch:
        return
    logger.warning(f"record_decision 武装回执对不齐 · {input_data.stock_code} · {note}")
    try:
        with conn.transaction():
            conn.execute(
                "UPDATE decisions SET update_log = COALESCE(update_log, '[]'::jsonb) || %s "
                "WHERE decision_id = %s",
                (
                    Jsonb(
                        [
                            {
                                "audit": ARM_RECEIPT_AUDIT,
                                "subpath": subpath,
                                "legs_in": legs_in,
                                "rows": len(set(ids)),
                                "trigger_ids": list(dict.fromkeys(ids)),
                                "at": now_cn().isoformat(timespec="seconds"),
                            }
                        ]
                    ),
                    decision_id,
                ),
            )
    except Exception as log_err:  # noqa: BLE001 · 留痕失败不反噬(advisory 已回贴)
        logger.warning(f"武装回执留痕失败 · {type(log_err).__name__}: {log_err!s:.120}")


def _note_merged_legs(
    conn: psycopg.Connection,
    input_data: DecisionInput,
    decision_id: UUID,
    *,
    ids: list[int],
    subpath: str,
) -> None:
    """返回的 trigger_id 里,血缘不是本决策的行 = 本笔的腿并进了他方同价活腿(A22-P3-2 · 不建新行)。

    当场回执说破(那条腿的到期 / 撤防归对方维护,对方撤防时这条观察一并消失),并在本决策 `update_log` 留一条
    `arm_merged_into_other`(台账侧的 co-armed 标注归对方行,决策侧这条才是本笔自己的记录)。
    读失败只记日志 —— 回执是增强,不拦写库。
    """
    rows_ids = sorted(set(ids))
    if not rows_ids:
        return
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT trigger_id, armed_by, source_decision_id::text AS sd FROM trigger_ledger "
                "WHERE trigger_id = ANY(%s)",
                (rows_ids,),
            )
            merged = [
                {"trigger_id": int(r["trigger_id"]), "armed_by": r["armed_by"]}
                for r in cur.fetchall()
                if str(r.get("sd") or "") != str(decision_id)
            ]
        if not merged:
            return
        shown = "、".join(f"#{m['trigger_id']}({m['armed_by']})" for m in merged)
        input_data.advisory_notes.append(
            f"武装回执:{len(merged)} 条腿与他方已挂的同价同向活腿相同,已并进 {shown}(A22-P3-2 去重 · 不另建行)—— "
            f"那一行的到期与撤防归对方维护,对方撤防时这条观察一并失效;要单独一条只能换一个价位"
            f"(去重按 代码 × 类型 × 价 × 方向,不看 `leg` 名)"
        )
        with conn.transaction():
            conn.execute(
                "UPDATE decisions SET update_log = COALESCE(update_log, '[]'::jsonb) || %s "
                "WHERE decision_id = %s",
                (
                    Jsonb(
                        [
                            {
                                "audit": ARM_MERGED_AUDIT,
                                "subpath": subpath,
                                "merged": merged,
                                "at": now_cn().isoformat(timespec="seconds"),
                            }
                        ]
                    ),
                    decision_id,
                ),
            )
    except Exception as e:  # noqa: BLE001 · 回执是增强,不拦写库
        logger.warning(f"武装回执 · 并腿核对失败 · {type(e).__name__}: {e!s:.120}")


def _register_arm_failure(
    conn: psycopg.Connection,
    input_data: DecisionInput,
    decision_id: UUID,
    subpath: str,
    err: Exception,
) -> None:
    """⚠️ 2026-07-19 拍板⑤ 第2层(ARB-1 三层定案)· 武装/镜像子路径失败降级登记(决策本体已保).

    DEC-161 B2「最安全语义:不丢触发不崩 record_decision 事务」意图的完整化 —— B2 原只覆盖
    「执行包缺字段」一种预期异常;本层对**意外异常**(未来未知 trigger_ledger/镜像 bug)同样
    保决策本体。留痕三件套与降级同 commit(防静默裸 hold = 换一种方式复现 P0-1③):
    ① CRITICAL 日志(值守可见)② advisory_notes 回贴 LLM caller(响应 advisories)
    ③ decisions.update_log 审计条目(持久化 · 与决策同一 commit)。
    """
    note = (
        f"⚠️ 武装失败({type(err).__name__})· 触发器丢失 · 决策本体已保 · 需人工重武装"
        f"(重调 record_decision 补 armed_triggers 或 manage_trigger · 子路径={subpath})"
    )
    logger.critical(
        f"record_decision 武装子路径失败降级(拍板⑤ 第2层)· decision_id={decision_id} "
        f"code={input_data.stock_code} subpath={subpath} · {type(err).__name__}: {err!s:.200}"
    )
    input_data.advisory_notes.append(note)
    try:
        with conn.transaction():  # 留痕自身 savepoint 隔离(留痕失败不再反噬 · CRITICAL 已出)
            conn.execute(
                "UPDATE decisions SET update_log = COALESCE(update_log, '[]'::jsonb) || %s "
                "WHERE decision_id = %s",
                (
                    Jsonb(
                        [
                            {
                                "audit": "p01_arm_failure_demoted",
                                "subpath": subpath,
                                "error": f"{type(err).__name__}: {err!s:.200}",
                                "note": note,
                                "at": now_cn().isoformat(timespec="seconds"),
                            }
                        ]
                    ),
                    decision_id,
                ),
            )
    except Exception as log_err:  # noqa: BLE001
        logger.warning(
            f"武装失败留痕 update_log 写入失败(不阻塞)· {type(log_err).__name__}: {log_err}"
        )


# 🔴 `_sync_holding_horizon`(DEC-173 批2 · 转轨回写 holdings.holding_horizon)随 DEC-218 D5 三轨退役
#    删除(2026-09-04):没有轨就没有转轨;`holdings.holding_horizon` 冻结为历史列,新行写 NULL。


def _dispatch_to_holdings_or_candidate_pool(
    conn: psycopg.Connection,
    input_data: DecisionInput,
    decision_id: UUID,
) -> None:
    """DEC-072(2026-05-18)· 根据 action 真核 dispatch 到 holdings / candidate_pool 裸 helper.

    钦定映射:
    - buy / add / add_50 / add_100 → holdings._upsert_raw(加仓 · cost_price=price · position_size=quantity_pct[fallback]
      · DEC-132 C2c 透传 quantity_shares 真股数[有则 holdings.quantity_shares 写真值 · 占比读时派生市值÷权益])
    - sell → holdings._close_raw(全卖出 · 软删 closed_at)
    - trim → 第一版不动(stateful 需 query 旧 size · DEC-073 再补 · 仍走旧 Python script)
    - watch_add → candidate_pool._add_raw(候选池加入 · source=candidate_source or 'system')
    - watch_remove → candidate_pool._remove_raw(候选池移出 · 软删 removed_at)
    - hold / observe / wait_catalyst / reject → 不动 holdings/candidate_pool · skip

    真原子事务:同 conn 共享 record_decision INSERT decisions + 本 dispatch · 一起 commit

    域限制:仅 stocks domain 触发 dispatch(commodity_futures / lh_pig 不写 holdings/candidate_pool)
    · domain != stocks 直接 return · 期货决策只落 decisions 表(走 source_chain.symbol JSONB)
    """
    if input_data.domain != "stocks":
        return

    # ⚠️ DEC-158 C3 钦定(2026-07-04)· last_catalyst_at 死字段接通 + C2 dormant 唤醒:
    # 任何涉该 code 的决策(含 observe / actually_executed=False 的建议侧)= 系统对该票有活动
    # → 刷新候选池 last_catalyst_at(dormant 降档 30 天判据读此列)+ tracking_tier 唤醒 active。
    # 放在 actually_executed 早退 guard 之前(建议侧决策也算催化)· 池外 code UPDATE 0 行无害。
    # 重大变更需用户当场拍板 · 详见 docs/proposals/DEC-158-PLAN-*.md §4 Batch C(C2/C3)
    if input_data.stock_code:
        conn.execute(
            "UPDATE candidate_pool SET last_catalyst_at = now(), tracking_tier = 'active' "
            "WHERE code = %s AND removed_at IS NULL",
            (input_data.stock_code,),
        )

    # DEC-081(2026-05-25用户R4 round_1-5 cascade phantom 全 incident 治本)
    # actually_executed=False 真核 = AI 推荐 /用户未执行 / cron task 触发
    # 真核跳过 holdings dispatch · 只落 decisions 表 · 防 phantom 污染 holdings(仓位 cascade 扣减)
    # 配套 CLAUDE.md 哲学第 1 条 Authority Level B "AI 永不替用户做决策"
    # 配套 SKILL.md DEC-081 hard rule(20 个 cron task 必传 actually_executed=False)
    # actually_executed=None(默认) → 仍 dispatch · 兼容老 callers + 手动对话场景 + broker_reconcile_user_screenshot
    # actually_executed=True → dispatch ·用户confirm 已执行 / 券商截图 reconcile
    #
    # ⚠️ DEC-109 Phase 6 钦定(2026-06-02 ·用户拍板)· candidate_pool(观察层 watchlist)豁免本 guard:
    #   watch_add/watch_remove 是 watchlist 操作(_add_raw 幂等 · 无仓位 · 无 phantom cascade 风险)·
    #   DEC-081 治的是 holdings 仓位 cascade(5/25 incident 纯 holdings)· 原 guard 顺手跳过 candidate_pool
    #   是过宽误伤 → narrative_radar/sunday_briefing 的 watch_add(必传 actually_executed=False)自 v8
    #   起写不进候选池(F-02 · 早期发现全丢未入观察层)· 治本:watchlist 操作不受 actually_executed=False 限制。
    #   重大变更需用户当场拍板 · 不允许凭感觉删除 · 详见 docs/decisions/DEC-109-*.md
    if input_data.actually_executed is False and input_data.action not in (
        "watch_add",
        "watch_remove",
    ):
        # ⚠️ DEC-128 A4(2026-06-12)· armed_triggers 武装路径豁免(同 DEC-109 watchlist 豁免法理):
        #   observe/conditional_buy/wait_catalyst/hold 带 armed_triggers = 「武装观察」watchlist 操作
        #   (落 candidate_pool.armed_triggers · 不动 holdings · 无 phantom cascade 风险)·
        #   盘中 trigger_scan 5 分钟机器扫 → 触发即 C 类机会卡(治 N6 条件单人肉多轮重查)。
        if input_data.armed_triggers and input_data.action in _WATCH_ARM_ACTIONS:
            _arm_watch_legs(conn, input_data, decision_id, subpath="armed_observe_watchlist")
        return

    # 闸门 5 已保证 stocks domain 下 stock_code 必填 · 这里 assert 真核防开发误用
    if input_data.stock_code is None:
        raise ValueError("DEC-072 dispatch · stocks domain stock_code 必填(闸门 5 应已拦)")

    # 本地 import 真核防顶层环引(holdings / candidate_pool 不依赖 record_decision ·
    # 但本函数 reference 它们 · 局部 import 真核明确边界)
    from src.core.time_utils import today_cn
    from src.db import candidate_pool, holdings

    code = input_data.stock_code
    action = input_data.action
    acct = input_data.account_id  # DEC-132 Phase 1 · 账户隔离 · 所有 holdings dispatch 按此账户写

    if action in ("buy", "add", "add_50", "add_100", "conditional_buy"):
        if (
            input_data.quantity_pct is None
            and input_data.actually_executed is True
            and input_data.price is not None
            and input_data.quantity_shares
        ):
            _eq = _equity_before_fill(conn, acct)
            if _eq and _eq > 0:
                input_data.quantity_pct = round(
                    float(input_data.quantity_shares) * float(input_data.price) / _eq, 6
                )
                input_data.advisory_notes.append(
                    f"仓位比例由股数折算:{float(input_data.quantity_shares):,.0f} 股 × {input_data.price}"
                    f" ÷ 成交前权益 {_eq:,.0f} = {input_data.quantity_pct:.4f}(股数为主 · 比例派生)"
                )
        if input_data.price is None or input_data.quantity_pct is None:
            raise ValueError(
                f"DEC-072 dispatch · action='{action}' 加仓需 price + 股数(quantity_shares · 推荐 · 比例由机器按权益折算)"
                "或 quantity_pct;账户无现金记账时只能传 quantity_pct"
            )
        history_event: dict[str, Any] = {
            "date": today_cn().isoformat(),
            "action": action,
            "qty_pct": input_data.quantity_pct,
            "quantity_shares": input_data.quantity_shares,  # DEC-132 C2c · 真股数 audit(phantom_purge 重算用)
            "price": input_data.price,
            "decision_id": str(decision_id),
        }
        holdings._upsert_raw(
            conn,
            code=code,
            cost_price=input_data.price,
            position_size=input_data.quantity_pct,
            history_event=history_event,
            # 🔴 DEC-218 D5 · 三轨退役:holding_horizon 冻结为历史列,新行写 NULL
            #    (`_upsert_raw` 的 COALESCE 保留旧持仓已有的历史值,不改写)
            holding_horizon=None,
            # DEC-132 C2c · 真股数透传(LLM 提供时写 holdings.quantity_shares · None 沿 position_size fallback)
            quantity_shares=input_data.quantity_shares,
            account_id=acct,  # DEC-132 Phase 1 · 账户隔离
        )
        # DEC-085 v8 P2-3 治本(2026-05-29 上线后审计)· 建仓即从候选池毕业(防持仓股滞留候选池)
        # _remove_raw 幂等(仅 removed_at IS NULL 才软删)· 不在池则 no-op · 仅 actually_executed≠False 走到这
        candidate_pool._remove_raw(conn, code)
        # DEC-157 · 真实成交扣 cash(仅 actually_executed=True · None 不动 cash)
        if input_data.actually_executed is True:
            _auto_cash_on_trade(
                conn,
                account_id=acct,
                decision_id=decision_id,
                code=code,
                action=action,
                price=input_data.price,
                input_shares=input_data.quantity_shares,
            )
    elif action in ("sell", "clear"):
        # DEC-074 T+1 check(2026-05-20 钦定)· A 股当日买入禁卖
        # DEC-085 v8 P1-2:clear(清仓)= 全平 long · 走同 sell 的 T+1 + _close_raw(全卖)
        # query holdings.last_buy_date · 若 == today_cn() → reject sell · LLM 改 action=hold 或等次日
        # 走同 conn 读保证原子事务一致性(防 dispatch 中途读旧 conn 漏拦)
        today = today_cn()
        with conn.cursor() as t1_cur:
            t1_cur.execute(
                "SELECT last_buy_date FROM holdings "
                "WHERE code = %s AND account_id = %s AND closed_at IS NULL",
                (code, acct),
            )
            t1_row = t1_cur.fetchone()
        if t1_row is not None and etf_is_t0(conn, code, input_data.stock_name):
            t1_row = None  # 🔴 2026-11-09 宽线 ETF 腿:T+0 品种(跨境 / 债券 / 商品 / 货币 ETF)当日买入可卖
        if t1_row is not None:
            last_buy_date = t1_row[0]
            if last_buy_date == today:
                # DEC-079 P0-10 follow-up(2026-05-23用户Cowork T+1 enforce test verify)
                # operation 真核统一 't1_enforce_gate' 跟 _validate_t1_enforce 一致 · 真核加 DEC-079 引用
                # 真因:Cowork test 真核走 dispatch 真核 raise · _validate_t1_enforce 真核 maybe MCP cache 没 reload
                # · 真核 defensive 双层 T+1 check 真核 layered safety · 真核 message 真核统一
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="t1_enforce_gate",
                    root_cause=(
                        f"闸门 7 · T+1 enforce · stock_code={code} 今日({today.isoformat()}) "
                        f"才买入(last_buy_date={last_buy_date.isoformat()})· "
                        f"A 股规则不允许同日卖出 · 改 action='hold' 或等次日(T+1)再 sell · "
                        f"DEC-074 钦定(2026-05-20) + DEC-079 P0-10 hard gate 治本(2026-05-23)"
                    ),
                )
        # DEC-157 · 真实成交加 cash(必须在 _close_raw 前读真股数 · 卖出全平 = 卖当前全部股数)
        if input_data.actually_executed is True:
            _auto_cash_on_trade(
                conn,
                account_id=acct,
                decision_id=decision_id,
                code=code,
                action=action,
                price=input_data.price,
                input_shares=None,
            )
        # ⚠️ DEC-173 ISSUE-D/G · 清仓走账本闭环:price 传进去 → 卖出侧入账
        # (realized_pnl / total_recovered)+ history 补一条带真股数的清仓流水 + 周期归档。
        holdings._close_raw(
            conn,
            code,
            acct,
            price=input_data.price,
            history_event={
                "date": today_cn().isoformat(),
                "action": action,
                "qty_pct": -1.0,
                "price": input_data.price,
                "decision_id": str(decision_id),
            },
        )
    elif action in ("trim", "reduce_30"):
        _dispatch_reduce_fill(
            conn,
            input_data=input_data,
            decision_id=decision_id,
            code=code,
            acct=acct,
            action_label=action,
            reduce_pct=(
                float(input_data.quantity_pct)
                if input_data.quantity_pct is not None
                else (0.30 if action == "reduce_30" else None)
            ),
        )
    elif action == "short_sell":
        # DEC-078 NEW(2026-05-23 · Gap 2 治本 · 沪电 5/22 融券 5000 short)
        if input_data.price is None or input_data.quantity_pct is None:
            raise ValueError("DEC-078 dispatch · short_sell 必填 price + quantity_pct(融券开空)")
        # business rule:开 short 前 long 必须已平(broker 真不允许同股双向)
        existing = holdings.get(code, acct)
        if existing is not None and existing.get("direction") == "long":
            raise MCPServerError(
                component="mcp/record-decision",
                operation="short_sell_with_existing_long",
                root_cause=(
                    f"short_sell · stock_code={code} 当前还有 long 持仓未平 · "
                    f"broker 不允许同股双向开仓 · 请先 sell / trim 平掉 long 再 short_sell · "
                    f"DEC-078 钦定(2026-05-23)"
                ),
            )
        history_event_short: dict[str, Any] = {
            "date": today_cn().isoformat(),
            "action": "short_sell",
            "qty_pct": float(input_data.quantity_pct),
            "quantity_shares": input_data.quantity_shares,  # DEC-132 C2c · 真股数 audit
            "price": float(input_data.price),
            "decision_id": str(decision_id),
        }
        holdings._upsert_raw(
            conn,
            code=code,
            cost_price=float(input_data.price),
            position_size=float(input_data.quantity_pct),
            history_event=history_event_short,
            direction="short",
            short_notional=input_data.short_notional,
            # DEC-132 C2c · 真股数透传(空头融券股数 · None 沿 fallback)
            quantity_shares=input_data.quantity_shares,
            account_id=acct,  # DEC-132 Phase 1 · 账户隔离
        )
    elif action == "cover_short":
        # DEC-078 NEW(2026-05-23)· 平空全部 · T+1 check 同 sell(融券归还也 T+1)
        existing_cs = holdings.get(code, acct)
        if existing_cs is not None and existing_cs.get("direction") != "short":
            raise MCPServerError(
                component="mcp/record-decision",
                operation="cover_short_no_short",
                root_cause=(
                    f"cover_short · stock_code={code} 当前不是 short 持仓(direction="
                    f"{existing_cs.get('direction')!r})· 请用 sell / trim 平 long · DEC-078 钦定"
                ),
            )
        today_cs = today_cn()
        with conn.cursor() as t1_cur:
            t1_cur.execute(
                "SELECT last_buy_date FROM holdings "
                "WHERE code = %s AND account_id = %s AND closed_at IS NULL",
                (code, acct),
            )
            t1_row_cs = t1_cur.fetchone()
        if t1_row_cs is not None:
            last_buy_date_cs = t1_row_cs[0]
            if last_buy_date_cs == today_cs:
                # DEC-079 P0-10 follow-up · operation 真核统一 't1_enforce_gate' + DEC-079 引用
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="t1_enforce_gate",
                    root_cause=(
                        f"闸门 7 · T+1 enforce · stock_code={code} 今日({today_cs.isoformat()}) "
                        f"才 short_sell(last_buy_date={last_buy_date_cs.isoformat()})· "
                        f"A 股融券归还也走 T+1 · 改 action='hold' 或等次日 cover_short · "
                        f"DEC-078 钦定(2026-05-23) + DEC-079 P0-10 hard gate 治本"
                    ),
                )
        # DEC-173 · 平空全部 = 周期终点 · 走账本闭环(short 侧 realized 反向 · 见 _ledger_apply_sell)
        holdings._close_raw(
            conn,
            code,
            acct,
            price=input_data.price,
            history_event={
                "date": today_cn().isoformat(),
                "action": "cover_short",
                "qty_pct": -1.0,
                "price": input_data.price,
                "decision_id": str(decision_id),
            },
        )
    elif action == "cover_partial":
        # DEC-078 NEW(2026-05-23)· 部分平空 · 对称 trim · _reduce_raw
        if input_data.quantity_pct is None:
            raise ValueError("DEC-078 dispatch · cover_partial 必填 quantity_pct(平空 ratio 0-1)")
        existing_cp = holdings.get(code, acct)
        if existing_cp is not None and existing_cp.get("direction") != "short":
            raise MCPServerError(
                component="mcp/record-decision",
                operation="cover_partial_no_short",
                root_cause=(
                    f"cover_partial · stock_code={code} 当前不是 short 持仓(direction="
                    f"{existing_cp.get('direction')!r})· 请用 trim 减 long · DEC-078 钦定"
                ),
            )
        history_event_cp: dict[str, Any] = {
            "date": today_cn().isoformat(),
            "action": "cover_partial",
            "qty_pct": -float(input_data.quantity_pct),
            "price": input_data.price,
            "decision_id": str(decision_id),
        }
        if input_data.quantity_pct >= 1.0:
            holdings._close_raw(
                conn, code, acct, price=input_data.price, history_event=history_event_cp
            )
        else:
            holdings._reduce_raw(
                conn,
                code=code,
                reduce_pct=float(input_data.quantity_pct),
                history_event=history_event_cp,
                account_id=acct,  # DEC-132 Phase 1 · 账户隔离
            )
    elif action == "phantom_purge":
        # DEC-078 NEW(2026-05-23 · Gap 4 治本 · 5/19 华工 dff16f12 死结)
        # 闸门 6 已保证 phantom_decision_id 必填(stocks domain)
        assert input_data.phantom_decision_id is not None, "闸门 6 应保证 phantom_decision_id 必填"
        holdings._phantom_purge_raw(
            conn,
            code=code,
            phantom_decision_id=input_data.phantom_decision_id,
            purge_decision_id=str(decision_id),
            account_id=acct,  # DEC-132 Phase 1 · 账户隔离
        )
        try:
            from src.db.accounts import apply_cash_reversal_raw as _cash_rev

            with conn.transaction():  # savepoint · 回补失败回滚到此不反噬 purge/决策主事务
                with conn.cursor() as pp_cur:
                    pp_cur.execute(
                        "SELECT delta FROM cash_ledger WHERE decision_id = %s::uuid",
                        (input_data.phantom_decision_id,),
                    )
                    pp_row = pp_cur.fetchone()
                if pp_row is not None:
                    orig_delta = pp_row[0] if not isinstance(pp_row, dict) else pp_row["delta"]
                    _cash_rev(
                        conn,
                        account_id=acct,
                        marker=f"phantom_purge_reversal:{input_data.phantom_decision_id}",
                        code=code,
                        delta=-orig_delta,
                    )
        except Exception as e:  # noqa: BLE001 · cash 回补失败不反噬 purge 主体(true-up 兜底)
            logger.warning(
                f"phantom_purge cash 回补失败(purge 已生效 · 待 true-up)· {type(e).__name__}: {e}"
            )
    elif action == "watch_add":
        # ⚠️ 2026-07-19 拍板⑤ 第2层 · 武装/镜像子路径 savepoint 降级(同 armed-observe 豁免支):
        # 意外异常 → 决策本体已保 + 留痕同 commit;ValueError/MCPServerError(entry_stage 等
        # 预期校验)原样上抛拒收整单。
        try:
            with conn.transaction():
                candidate_pool._add_raw(
                    conn,
                    code=code,
                    source=input_data.candidate_source or "system",
                    notes=f"DEC-072 auto-dispatch · decision_id={decision_id}",
                    entry_stage=input_data.entry_stage,  # DEC-085 v8 · 透传早期标(Step 25 审计修)
                    early_signals=input_data.early_signals,
                    armed_triggers=input_data.armed_triggers,  # DEC-158 B2 · 台账幂等合并(原整组覆盖废)
                    armed_by_default=input_data.task_id or input_data.source or "manual",
                    source_decision_id=str(decision_id),
                )
        except (MCPServerError, ValueError):
            raise
        except Exception as arm_err:  # noqa: BLE001 · 拍板⑤ · 意外异常降级保决策本体
            _register_arm_failure(conn, input_data, decision_id, "watch_add_pool", arm_err)
    elif action == "watch_remove":
        # 2026-07-05 统一修改批:出池即撤防(armed 行滞留扫描面外 = dashboard 假可控)
        # ⚠️ 2026-07-19 拍板⑤ 第2层 + NEW-3:disarm_all_for_code → sync_mirror 曾在
        # 「fired 未处置行存在」时于 tuple 连接炸(:195)丢整单 · savepoint 降级保决策本体。
        from src.db import trigger_ledger as _tl

        try:
            with conn.transaction():
                _tl.disarm_all_for_code(
                    conn, code=code, reason=f"watch_remove 出池自动撤防(decision {decision_id})"
                )
                candidate_pool._remove_raw(conn, code)
        except (MCPServerError, ValueError):
            raise
        except Exception as arm_err:  # noqa: BLE001 · 拍板⑤ · 意外异常降级保决策本体
            _register_arm_failure(conn, input_data, decision_id, "watch_remove_disarm", arm_err)
    # DEC-079 P1-7 治本(2026-05-23 marathon Phase B3)· 野单自动入候选池
    # A4 F5:5/22 3 条野单(002428/002281/603458)source='user_dialogue' hold action
    # 不在 holdings 也不在 candidate_pool · 决策档案污染 + Skill 70 watchlist-adjust 漏
    # 治本:source='user_dialogue' + stocks domain + hold-class action
    #       · stock 不在 active holdings + 不在 active candidate_pool
    #       · 自动 candidate_pool._add_raw(source='user_self')
    elif action in ("hold", "observe", "wait_catalyst") and input_data.source == "user_dialogue":
        # 真核 check holdings active(closed_at IS NULL)+ candidate_pool active(removed_at IS NULL)
        with conn.cursor() as wild_cur:
            wild_cur.execute(
                "SELECT 1 FROM holdings WHERE code = %s AND account_id = %s AND closed_at IS NULL LIMIT 1",
                (code, acct),
            )
            in_holdings = wild_cur.fetchone() is not None
            if not in_holdings:
                wild_cur.execute(
                    "SELECT 1 FROM candidate_pool WHERE code = %s AND removed_at IS NULL LIMIT 1",
                    (code,),
                )
                in_pool = wild_cur.fetchone() is not None
            else:
                in_pool = False  # short-circuit · in_holdings 真核 OK 不需 in_pool
        if not in_holdings and not in_pool:
            # 真核野单 · auto-add candidate_pool(source='user_self' · user_dialogue 真核映射 user_self 自选股语义)
            candidate_pool._add_raw(
                conn,
                code=code,
                source="user_self",
                notes=(
                    f"DEC-079 P1-7 auto-add 野单 · source='user_dialogue' "
                    f"action='{action}' · decision_id={decision_id} · "
                    f"防 A4 F5 野单 hold 决策档案污染"
                ),
            )
            logger.info(
                f"record_decision_wild_auto_add_candidate · code={code} action={action} "
                f"source=user_dialogue · DEC-079 P1-7 治本"
            )
    # else: hold / observe / wait_catalyst / reject (非 user_dialogue source)· skip 不动

    if (
        input_data.actually_executed is None
        and input_data.armed_triggers
        and action in _WATCH_ARM_ACTIONS_AE_NONE
    ):
        _arm_watch_legs(conn, input_data, decision_id, subpath="armed_watch_ae_none")


# DEC-079 P0-10 治本(2026-05-23)· T+1 enforce hard gate
# A4 audit 真核:grep last_buy_date in record_decision.py 命中 0
# DEC-074 SYSTEM_NOW 钦定"sell action hard-code check last_buy_date < today_cn()" · 真核 0 实现
# 真因:DEC-074 ship 只加 holdings.last_buy_date 列 + 7 飞书卡 SKILL.md 文字钦定 LLM 自检
#       · 真核没机械 hard gate · LLM 偷懒 = T+1 违法静默通过 · broker 强平风险
# 治本:加 闸门 7 · sell-class action 真核 query holdings.last_buy_date · 同日真核 raise
_SELL_CLASS_ACTIONS = frozenset(
    {
        "sell",  # 全卖 long
        "trim",  # 部分减 long(DEC-078 dispatch)
        "cover_short",  # 全平 short(DEC-078)
        "cover_partial",  # 部分平 short(DEC-078)
        # DEC-085 v8 P1-2(2026-05-29 · 上线后审计)· evening final action 的 sell-class 也 T+1 enforce
        "clear",  # 清仓(全平 long · 映射 PG sell)
        "reduce_30",  # 减 30%(部分卖 long)
        # 注:phantom_purge 不算 T+1 sell · 真核清 phantom entry · 跟 broker 真核交易无关
        # 注:conditional_buy 是 buy-class · 不在此 set
    }
)


def _requested_sell_shares(input_data: DecisionInput, *, held: float | None) -> float | None:
    """本笔卖出**拟动用的股数**(闸门 7 份额口径的分子 · PLAN 4.9)· 判不出返 None.

    取数序(只认能算准的,不猜):
    1. `quantity_shares` 自报 —— 最准,卖出侧一直是选填,传了就用它;
    2. 缺股数但有 `quantity_pct` 且知道持有股数 ⇒ `held × pct`(pct 是 0-1 小数);
    3. `sell` / `clear` 整体离场 ⇒ 就是全部持有股数(语义确定,不需要自报);
    4. 其余(trim/reduce 只给了目标权重、或持仓无股数)⇒ None
       ⇒ 闸退回**整仓拦**(保守侧:分子判不出时不许拿「可能没超」当放行)。
    """
    q = input_data.quantity_shares
    if q is not None:
        try:
            v = float(q)
        except (TypeError, ValueError):
            v = -1.0
        if v > 0:
            return v
    if input_data.action in ("sell", "clear") and held is not None:
        return float(held)
    pct = input_data.quantity_pct
    if pct is not None and held is not None:
        try:
            f = float(pct)
        except (TypeError, ValueError):
            return None
        if 0 < f <= 1.0:
            return float(held) * f
    return None


# rule:t1.share_based
def etf_is_t0(conn: Any, code: str | None, name: str | None = None) -> bool:
    """这只代码是不是 T+0 交收的 ETF(跨境 / 债券 / 商品 / 货币 · `board_rules.etf_settle` 按名认)· 2026-11-09 宽线 ETF 腿运行侧.

    名字先用调用方给的,没有就读 `etf_fund_daily` 最新一行的基金简称(读失败 / 读不到 ⇒ 按 T+1 · fail-closed);
    股票型(行业 / 宽基 · 含恐慌腿三只)= T+1 照旧拦;个股恒 False。"""
    from src.core.board_rules import etf_settle, is_etf_code

    if not is_etf_code(code):
        return False
    nm = str(name or "").strip()
    if not nm:
        try:
            with conn.transaction(), conn.cursor() as cur:
                cur.execute(
                    "SELECT fund_name FROM etf_fund_daily WHERE fund_code = %s "
                    "ORDER BY snapshot_date DESC LIMIT 1",
                    (str(code),),
                )
                r = cur.fetchone()
            nm = (
                str((r[0] if isinstance(r, tuple) else (r or {}).get("fund_name")) or "")
                if r
                else ""
            )
        except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 按 T+1(不放行当日卖出)
            logger.warning(f"闸门 7 · ETF 简称读不到 {code} · {type(e).__name__}: {e!s:.80}")
            return False
    return etf_settle(code, nm) == "T+0"


def _validate_t1_enforce(input_data: DecisionInput, conn: psycopg.Connection) -> None:
    """闸门 7(DEC-079 P0-10 治本 2026-05-23)· T+1 enforce hard gate

    A 股 T+1 钦定:当日买入禁卖 · sell/trim/cover_short/cover_partial 真核 check
    holdings.last_buy_date < today_cn 真核(同日 buy + sell 真核违法 broker 强平)

    🔴 **DEC-213 §1.1 / PLAN 4.9(2026-09-03)· 分母改成「今日买入的份额」**:
    `last_buy_date >= today` 只是**进一步核对的入口**,不再直接等于拒收 ——
    只有「本笔拟卖股数 > 今日可卖股数」才拦(`holdings.sellable_shares_today` 单一真相)。
    DEC-074 的 enforce 一个字没改(今日买入份额仍禁卖),变的是它管多少股。
    算不出可卖股数 / 算不出拟卖股数 ⇒ **退回整仓拦**(fail-closed)。

    真核规则:
    - action ∈ {sell/trim/cover_short/cover_partial} · domain='stocks' · stock_code 有
      → query holdings.last_buy_date(closed_at IS NULL)
      → last_buy_date == today_cn · 按份额复核 · 超出可卖份额才 raise(T+1 violation)
      → last_buy_date IS NULL · raise(防 last_buy_date 没回填 silent pass · A4 finding 第二个 hole)
      → 真核无 holdings 行 · 跳(short_sell 之前 long 已平 · 或者 cover_short 真核 broker 真有但 PG 没)
    - 其他 action(buy/add/hold/watch_*/short_sell/phantom_purge/...)· skip
    - 期货 domain (commodity_futures/lh_pig)· skip(T+1 仅 A 股钦定)

    raise → MCPServerError 真核 LLM 立即可读 + reject record_decision
    """
    if input_data.action not in _SELL_CLASS_ACTIONS:
        return
    if input_data.domain != "stocks":
        return
    if not input_data.stock_code:
        return  # 闸门 5 真核已 reject · 这里只 defensive
    if etf_is_t0(conn, input_data.stock_code, input_data.stock_name):
        # 🔴 2026-11-09 宽线 ETF 腿(施工单 §1.12 运行侧):T+0 品种当日买入可卖 ⇒ 不进 T+1 闸(股票型 ETF 照旧 T+1)
        input_data.advisory_notes.append(
            f"T+1 闸跳过:{input_data.stock_code} 是 T+0 交收的 ETF(跨境 / 债券 / 商品 / 货币 · board_rules.etf_settle)"
        )
        return

    today = today_cn()
    # query holdings.last_buy_date 真核 closed_at IS NULL active 行
    # ⚠️ DEC-132 Phase 1(2026-06-15)· 账户隔离:T+1 安全闸必须按账户查
    # (复合主键 (account_id,code) 下同一 code 可在多账户各有一行 · 不加 account_id 会取错账户行 → 误拦/误放)
    sql = """
        SELECT last_buy_date
        FROM holdings
        WHERE code = %(code)s AND account_id = %(account_id)s AND closed_at IS NULL
        LIMIT 1
    """
    with conn.cursor() as cur:
        cur.execute(sql, {"code": input_data.stock_code, "account_id": input_data.account_id})
        row = cur.fetchone()
    if row is None:
        # active holdings 无该 code · skip(broker 真核可能有 · PG 没 · 不阻断)
        return
    last_buy_date = row[0] if isinstance(row, tuple) else row.get("last_buy_date")
    if last_buy_date is None:
        # 闸门 7 第二个 hole 治本:last_buy_date IS NULL · 默认 reject(防 silent pass)
        raise MCPServerError(
            component="mcp/record-decision",
            operation="t1_enforce_gate",
            root_cause=(
                f"闸门 7 · T+1 enforce · stock_code={input_data.stock_code} · "
                f"holdings.last_buy_date IS NULL(老持仓数据缺位)· "
                f"你的 sell-class action='{input_data.action}' 当前不可走 · "
                f"你的处理:用户broker reconcile 真填 last_buy_date 后再试 · "
                f"或你看 holdings_read 返字段 t1_status='CAN_SELL_TODAY' 时才走 sell"
                f"(DEC-074 + DEC-079 P0-10 + DEC-085 v8 Step 7 wording)"
            ),
        )
    if last_buy_date >= today:
        # 🔴 DEC-213 §1.1 / PLAN 4.9(2026-09-03)· **分母从「整仓」改成「今日买入的份额」**。
        #   lane-L2 F-10:原判据 `last_buy_date >= today` 是**持仓级**,于是今天做T 加了
        #   100 股,昨天的 N 股也一起卖不了 —— 而卡三/执行卡同时印着「卖昨仓 · 今仓
        #   不可卖」,**系统自己前后矛盾**。DEC-074 的 enforce 一个字不改(当日买入份额
        #   仍然禁卖),变的只是它管多少股。
        #   ⚠️ 算不出今日买入股数 ⇒ `sellable=0` ⇒ 仍然整仓拦(fail-closed · 见
        #   `holdings.locked_shares_today`:拿「不知道」当「没买」就是违规下单)。
        from src.db.holdings import sellable_shares_today

        try:
            q = sellable_shares_today(
                conn, code=str(input_data.stock_code), account_id=input_data.account_id, today=today
            )
        except Exception as e:  # noqa: BLE001 · 读失败退回整仓口径(保守侧,不放行)
            logger.warning(f"闸门 7 · 份额口径读失败退整仓拦 · {type(e).__name__}: {e!s:.120}")
            q = {"held": None, "locked": None, "sellable": None}
        sellable = q.get("sellable")
        want = _requested_sell_shares(input_data, held=q.get("held"))
        if sellable is not None and sellable > 0 and want is not None and want <= sellable:
            input_data.advisory_notes.append(
                f"T+1 按份额放行(DEC-213 §1.1 / PLAN 4.9):今日可卖 {sellable:,.0f} 股 · "
                f"今日买入锁定 {float(q.get('locked') or 0):,.0f} 股 · 本笔拟卖 {want:,.0f} 股"
                f" ⇒ 未超出可卖份额(DEC-074 enforce 不变,变的是分母)"
            )
            return
        # ⚠️ 历史负面自检 P2-4 治本(2026-06-24)· 此处禁建议 'trim' 逃生口:
        #   trim ∈ _SELL_CLASS_ACTIONS(上方 L1737)· 同被本闸门拦死 →
        #   旧文案(DEC-085 v8)建议「改 action='trim'」= LLM 照做重提仍 raise = 死循环建议。
        #   (trim 早在 DEC-079 P0-10 进拦截清单 · 早于该文案 5 天 · 措辞从未回收 → 落地即矛盾)
        #   🔴 PLAN 4.9 后**多了一条真出路**:按「今日可卖股数」缩量重报(下面写明具体数)。
        _sellable_txt = (
            f"{sellable:,.0f} 股"
            if sellable is not None
            else "算不出(持仓无股数 / 今日买入条目缺股数 ⇒ fail-closed 整仓拦)"
        )
        _want_txt = f"{want:,.0f} 股" if want is not None else "未给股数(quantity_shares 未传)"
        raise MCPServerError(
            component="mcp/record-decision",
            operation="t1_enforce_gate",
            root_cause=(
                f"闸门 7 · T+1 当日买入份额禁卖 · stock_code={input_data.stock_code} · "
                f"last_buy_date={last_buy_date} = today={today}(今日有买入)· "
                f"**今日可卖 {_sellable_txt}**,本笔拟卖 {_want_txt}。"
                f"A 股 T+1:今天买进来的那部分份额今天不可卖,**昨仓照常可卖**"
                f"(DEC-213 §1.1 / PLAN 4.9 起按份额算,不再整仓封锁)。"
                f"你的出路:① 按今日可卖股数缩量重报(传 quantity_shares 让机器核得动)· "
                f"② 改 action='hold' 今日先不卖 · ③ 明天起 holdings_read 的 "
                f"t1_status='CAN_SELL_TODAY' 时整仓可卖 ·"
                f"(DEC-074 钦定 + DEC-079 P0-10 hard gate · 份额口径 DEC-213)"
            ),
        )


def _resolve_parent_decision_id(conn: Any, raw: str) -> str:
    """parent_decision_id:完整 UUID 原样返回;唯一 ≥8 位 hex 前缀(可带 `decisions.`)补全;否则抛可执行文案(`#853` ③)."""
    import uuid as _uuid

    txt = str(raw).strip()
    try:
        return str(_uuid.UUID(txt))
    except ValueError:
        pass
    tok = _hist_norm(_HIST_PREFIX_RE.sub("", txt, count=1))
    if re.fullmatch(r"[0-9a-f]{8}[0-9a-f\-]*", tok):
        n, full = _resolve_decision_id_tokens(conn, [tok]).get(tok, (0, None))
        if n == 1 and full:
            return str(full)
        why = (
            f"前缀歧义(命中 {n} 条)—— 写更长的前缀或完整 UUID"
            if n > 1
            else "在 decisions 表里不存在"
        )
    else:
        why = "不是 UUID 也不是 ≥8 位 hex 前缀"
    raise MCPServerError(
        component="mcp/record-decision",
        operation="lineage_fk_gate",
        root_cause=(
            f"闸门 9 · parent_decision_id={raw!r} {why} · 传完整 UUID,或唯一的 ≥8 位前缀(写口补全 · "
            f"与 citations HIST 同口径);先 `query_decisions` 拿真 id"
        ),
    )


def _validate_lineage_same_stock(input_data: DecisionInput, conn: psycopg.Connection) -> None:
    """闸门 9(DEC-079 P1-6 治本 2026-05-23 marathon Phase B2)· lineage chain 同股 FK 校验

    A4 audit:R4 5-round 13 条 · r4_round_3 全 parent 指 r4_round_1 不同股 · r4_round_5 跨日跨 task 指 5/21 buy
    真因:parent_decision_id FK self · 但**不校验 stock_code/symbol 同股** · LLM 真核可串
    治本:parent_decision_id not None → query parent decision · 真核 stock_code/symbol 真核一致

    真核规则:
    - parent_decision_id is None · skip(允许 NULL · 不强 enforce 全链)
    - parent_decision_id not None · query PG decisions WHERE decision_id = parent_decision_id
    - parent 真核 not found · raise(orphan FK · 防 LLM 真核传 random UUID)
    - domain='stocks' · parent.stock_code != input.stock_code · raise
    - domain ∈ ('commodity_futures','lh_pig') · parent.source_chain->>'symbol' != input.symbol · raise

    raise → MCPServerError 真核 LLM 立即可读 + reject record_decision
    """
    if input_data.parent_decision_id is None:
        return
    # 🔴 `#853` ③(2026-10-09):只收完整 UUID ⇒ 庭传 8 位前缀直接 PG 报错(`::uuid` 转型失败),而 citations HIST /
    #    反思写口都收「唯一 ≥8 位前缀」—— 同一张表的 id 在三个写口三种口径。⇒ 前缀按唯一命中补全成完整 UUID。
    input_data.parent_decision_id = _resolve_parent_decision_id(
        conn, str(input_data.parent_decision_id)
    )

    # 真核 query parent decision · 取 stock_code + source_chain->>'symbol' + domain
    sql = """
        SELECT stock_code, source_chain->>'symbol' AS symbol, domain
        FROM decisions
        WHERE decision_id = %(parent_id)s::uuid
        LIMIT 1
    """
    with conn.cursor() as cur:
        cur.execute(sql, {"parent_id": input_data.parent_decision_id})
        row = cur.fetchone()
    if row is None:
        raise MCPServerError(
            component="mcp/record-decision",
            operation="lineage_fk_gate",
            root_cause=(
                f"闸门 9 · lineage FK · parent_decision_id="
                f"{input_data.parent_decision_id} 真核不在 PG decisions 表 · "
                f"orphan FK · 真核 reject(防 LLM 真核传 random UUID 真核污染 lineage)· "
                f"DEC-079 P1-6 hard gate 治本"
            ),
        )
    if isinstance(row, tuple):
        parent_stock_code, parent_symbol, parent_domain = row
    else:
        parent_stock_code = row.get("stock_code")
        parent_symbol = row.get("symbol")
        parent_domain = row.get("domain")

    # 真核 domain 一致 check(防 stocks decision 真核 parent 真核 commodity_futures 跨域 lineage)
    if parent_domain != input_data.domain:
        raise MCPServerError(
            component="mcp/record-decision",
            operation="lineage_fk_gate",
            root_cause=(
                f"闸门 9 · lineage FK · parent_decision_id={input_data.parent_decision_id} "
                f"parent.domain={parent_domain!r} != input.domain={input_data.domain!r} · "
                f"跨域 lineage 拒绝(闸门 5 跨域 query 拒绝同精神)"
            ),
        )

    if input_data.domain == "stocks":
        if parent_stock_code != input_data.stock_code:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="lineage_fk_gate",
                root_cause=(
                    f"闸门 9 · lineage FK · parent_decision_id={input_data.parent_decision_id} "
                    f"parent.stock_code={parent_stock_code!r} != input.stock_code="
                    f"{input_data.stock_code!r} · 跨股 lineage 拒绝(A4 finding 4 R4 r4_round_3 "
                    f"跨股错指真因 · DEC-079 P1-6 hard gate 治本)"
                ),
            )
    elif (
        input_data.domain in ("commodity_futures", "lh_pig") and parent_symbol != input_data.symbol
    ):
        raise MCPServerError(
            component="mcp/record-decision",
            operation="lineage_fk_gate",
            root_cause=(
                f"闸门 9 · lineage FK · parent_decision_id={input_data.parent_decision_id} "
                f"parent.symbol={parent_symbol!r} != input.symbol={input_data.symbol!r} · "
                f"跨合约 lineage 拒绝(同股 FK 校验扩展期货 domain)"
            ),
        )


#: A1 · decision_id 形 token → 命中行数(前缀 LIKE · token 只含 `[0-9a-f-]` 故无通配注入)· `%%` = 字面 %
_SQL_RESOLVE_DECISION_TOKENS = """
SELECT t.tok AS tok, count(d.decision_id) AS n, min(d.decision_id::text) AS any_id
  FROM unnest(%(toks)s::text[]) AS t(tok)
  LEFT JOIN decisions d ON d.decision_id::text LIKE t.tok || '%%'
 GROUP BY t.tok
"""


def _resolve_decision_id_tokens(conn: Any, tokens: list[str]) -> dict[str, tuple[int, str | None]]:
    """A1 / P3 共用 · 每个 decision_id 形 token → (命中行数, 唯一命中时的完整 id).

    完整 UUID 与 ≥8 位前缀一律按 `decision_id::text LIKE tok || '%'` 解析 ⇒ n=1 才算「唯一存在」;
    n=0 = 不存在 · n≥2 = 前缀歧义(要写更长)。cursor 级 dict_row(铁律 26 · MCP tuple 连接同样可用)。
    """
    toks = sorted({t for t in tokens if t})
    if not toks:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_RESOLVE_DECISION_TOKENS, {"toks": toks})
        rows = cur.fetchall()
    return {
        str(r["tok"]): (int(r["n"]), str(r["any_id"]) if int(r["n"]) == 1 else None) for r in rows
    }


def _gate_8b_hist_citations_exist(input_data: DecisionInput, conn: psycopg.Connection) -> None:
    """闸门 8b 连库面(A1 · 2026-09-28用户拍板)· HIST 类引用的 decision_id 必须真存在.

    每条 HIST 文本值:**显式声明的 id 全部**唯一命中已存在决策 ∧ 整条**至少一个** id(含散落 hex)唯一命中。
    形状面(零个 id 形 token)已在 pydantic 闸门 8b 拒;本函数只核存在。成交事实回报豁免。
    读库失败 ⇒ 放行 + `gate_waivers['a1_hist_citation']` 留痕(闸坏不阻塞主链 · DEC-204)。
    """
    if _court_light(input_data):
        return  # DEC-327 A-3:庭的观察 / 否不施
    if not input_data.citations or _is_execution_class(input_data):
        return
    claims = _citation_truth_scan(input_data.citations, check_kb=False)["hist_claims"]
    if not claims:
        return
    toks = [t for _h, exp, bare in claims for t in (*exp, *bare)]
    try:
        with conn.transaction():
            found = _resolve_decision_id_tokens(conn, toks)
    except Exception as e:  # noqa: BLE001 · 读失败放行但留痕(DEC-204 · 放行可以,无痕不行)
        logger.warning(f"闸门 8b · HIST 引用存在性读失败 · 放行 · {type(e).__name__}: {e!s:.120}")
        _record_gate_waiver(input_data, "a1_hist_citation", f"{type(e).__name__}: {e!s:.200}")
        return
    offenders: list[tuple[str, str]] = []
    for head, explicit, bare in claims:
        bad = [t for t in explicit if found.get(t, (0, None))[0] != 1]
        ok_any = any(found.get(t, (0, None))[0] == 1 for t in (*explicit, *bare))
        for t in bad:
            n = found.get(t, (0, None))[0]
            why = (
                f"前缀歧义(命中 {n} 条决策 · 写更长的前缀或完整 UUID)"
                if n > 1
                else "decisions 表里不存在(先 `query_decisions` 拿真 id;plan / trigger / reflection 的 id 不是 decision_id)"
            )
            offenders.append(("HIST", f"`{head}` 里的 `{t}` → {why}"))
        if not bad and not ok_any:
            offenders.append(("HIST", f"`{head}` → 没有任何一个 id 能解析到已存在的决策"))
    if offenders:
        raise MCPServerError(
            component="mcp/record-decision",
            operation="citation_truth_gate",
            root_cause=_citation_truth_error(offenders, gate="闸门 8b(连库)"),
        )


# ⚠️ DEC-083 钦定(2026-05-26)· phantom_purge target 真核保护 hard gate
# 重大变更需用户当场拍板 · 不允许凭感觉删除
# 详见 docs/decisions/DEC-083-phantom-purge-owner-dialogue-protection-2026-05-26.md
def _validate_phantom_purge_target(input_data: DecisionInput, conn: psycopg.Connection) -> None:
    """闸门 11(DEC-083 治本 2026-05-26)· phantom_purge target 真核保护 hard gate

    真因:5/26 evening_recommendation cowork report 真核第 2 次误推 phantom_purge da10b699
    (target source='user_dialogue' + conf=10 + actually_executed=True ·用户5/25 08:01
    手工 reconcile 重建 XXXXXX SHORT N)· DEC-081 actually_executed=False guard 真核
    只挡 dispatch · 不挡 INSERT decisions 表脏档案 + 错传 actually_executed=True 漏洞。

    治本规则:
    - action != 'phantom_purge' · skip
    - phantom_decision_id IS NULL · skip(闸门 6 已 reject 真核必填)
    - target 真核 not in PG decisions · raise(orphan FK · 防 LLM 真核传 random UUID)
    - target.source='user_dialogue' AND target.confidence>=8 AND target.actually_executed IS TRUE
      → raise MCPServerError(任何 agent / cron task 无权 purge用户broker reconcile 真持仓)
    - 其他 target · 真核 allow(phantom 误判可清)

    位置真核:在 INSERT decisions 表之前 · 双重保护:
    - 防 holdings.cost_basis_history entry 真核删(主目标)
    - 防 decisions 表脏 phantom_purge action 决策档案 INSERT(lineage 污染)

    raise → MCPServerError 真核 LLM 立即可读 + reject record_decision
    """
    if input_data.action != "phantom_purge":
        return
    if input_data.phantom_decision_id is None:
        return  # 闸门 6 已 reject 真核必填

    sql = """
        SELECT source, confidence, actually_executed, stock_code, task_id
        FROM decisions
        WHERE decision_id = %(phantom_id)s::uuid
        LIMIT 1
    """
    with conn.cursor() as cur:
        cur.execute(sql, {"phantom_id": input_data.phantom_decision_id})
        row = cur.fetchone()
    if row is None:
        raise MCPServerError(
            component="mcp/record-decision",
            operation="phantom_purge_target_gate",
            root_cause=(
                f"闸门 11 · phantom_purge target {input_data.phantom_decision_id} "
                f"真核不在 PG decisions 表 · orphan FK · 真核 reject"
                f"(防 LLM 真核传 random UUID 误删 holdings.cost_basis_history)· "
                f"DEC-083 钦定(2026-05-26)"
            ),
        )
    if isinstance(row, tuple):
        target_source, target_conf, target_executed, target_stock, target_task = row
    else:
        target_source = row.get("source")
        target_conf = row.get("confidence")
        target_executed = row.get("actually_executed")
        target_stock = row.get("stock_code")
        target_task = row.get("task_id")

    if (
        target_source == "user_dialogue"
        and target_conf is not None
        and target_conf >= 8
        and target_executed is True
    ):
        raise MCPServerError(
            component="mcp/record-decision",
            operation="phantom_purge_user_dialogue_protection",
            root_cause=(
                f"闸门 11 · phantom_purge target {input_data.phantom_decision_id} "
                f"真核是用户broker reconcile 真持仓 entry · "
                f"target.source='user_dialogue' + confidence={target_conf} + "
                f"actually_executed=True + stock_code={target_stock!r} + "
                f"task_id={target_task!r} · 任何 agent / cron task 无权 phantom_purge · "
                f"真核 reject · DEC-083 钦定(2026-05-26)· "
                f"病史(旧链任务已退役)· 5/26 误推 phantom_purge da10b699"
                f"(用户5/25 08:01 手工 rescue XXXXXX SHORT N)incident 治本"
            ),
        )


def _normalize_stock_name(name: str) -> str:
    """⚠️ D-02 修(2026-06-16 审计)· 闸门12 容差归一:剥 ST/*ST/S 风险警示前缀 + 空白。

    治本配套(主治 = 每日 refresh_stock_names 17:30 job):stocks.name 当日戴帽/摘帽未及刷新时,
    LLM 传 live 真名(含/不含 *ST)vs stale stocks.name 仅差风险警示前缀 → 归一后比对放行,
    保留反 hallucinate 本意(核心名不同仍 raise)。前缀覆盖:S*ST / SST / *ST / ST / S(未股改)。

    ⭐ ISSUE-0818B 治本(2026-08-19)· 同款容差扩到**后缀**:科创板/创业板标识后缀
    `-U`(未盈利)/`-W`(同股不同权)/`-WD` —— 实时行情带(腾讯源 `中巨芯-U`)而 `stocks`
    表不带 ⇒ 铁律 12 教「name 以实时行情为准」与闸门 12 按 stocks 核**互相打架**,LLM 照
    铁律做反而被拒(688549 实发,多一轮往返)。归一层剥后缀,核心名不同仍 raise。
    """
    s = name.strip().replace(" ", "").replace("　", "")
    # 🔴 **交易所临时前缀同样要剥**(2026-09-09 · `DEC-222` 换源时抓到的既有缺陷):
    #    `N`=上市首日 · `XD`=除息日 · `XR`=除权日 · `DR`=除权除息日 —— 它们**只挂一天**,
    #    而 `stocks.name` 是每日刷新的快照 ⇒ 两侧必然在某一天错开,闸门 12 就会误拒。
    #    **这不是换源带来的新问题**:现查 12+ 只北交所票的 `stocks.name` 冻在上市日
    #    (`N杰锋`/`N双英`,`updated_at` 恰等于各自 `list_date`),而实时行情早已是真名
    #    ⇒ **今天这个方向已经在误拒了**,只是发作在上市次日之后没人撞到。
    #    ⚠️ 多字母的放前面:`DR` 必须先于 `D`… 本表无单字母 `D`,但顺序纪律照 ST 那组同款。
    for prefix in ("S*ST", "SST", "*ST", "ST", "S", "DR", "XD", "XR", "N"):
        if s.startswith(prefix):
            s = s[len(prefix) :]
            break
    for suffix in ("-WD", "-U", "-W"):
        if s.endswith(suffix):
            return s[: -len(suffix)]
    return s


# DEC-085 v8 钦定(2026-05-28 · Step 7)· name verify hard gate
# 重大变更需用户当场拍板 · 不允许凭感觉删除
# 详见 docs/plans/V8_UPGRADE_PLAN.md Step 7
#: 止损与方向图甜点价「同一根线」的判定阈(相对甜点价)·用户2026-09-07 拍板 G(pending_work #323)
STOP_SWEET_OVERLAP_PCT = 0.01


def stop_sweet_overlap(stop: float | None, sweet: float | None) -> bool:
    """止损价与甜点价相对差 < 1% ⇒ 同一根价格线上一套说「加仓」一套说「止损」· 纯判据(单测钉)."""
    if stop is None or sweet is None or sweet <= 0:
        return False
    return abs(float(stop) - float(sweet)) / float(sweet) < STOP_SWEET_OVERLAP_PCT


def _validate_stop_vs_sweet(input_data: DecisionInput, conn: psycopg.Connection) -> None:
    """闸门 23(2026-09-07 ·用户拍板 G · #323):买入类自报止损不得与方向图甜点价重叠.

    688267 实证:长档止损 N 与单链甜点买点 N 实质同价 —— 同一根线上「跌到这里加仓」与
    「跌到这里止损」并存,优先级从未裁定。拍板:**甜点优先,那一档止损不成立、该档不可下注** ——
    庭改用更宽一档止损(止损须在甜点下方且相对差 ≥ 1%)或 observe + 武装甜点腿。
    读方向图失败 ⇒ 不拦(savepoint 隔离 · 留 warning),闸只在两个数都在时说话。
    """
    if input_data.domain != "stocks" or input_data.action not in _BUY_CLASS_ACTIONS:
        return
    stop = input_data.stop_loss_trigger
    code = input_data.stock_code or ""
    if stop is None or not code:
        return
    sweet: float | None = None
    try:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute("SELECT key_stocks FROM active_directions WHERE status = 'active'")
            for drow in cur.fetchall():
                ks = drow["key_stocks"] if isinstance(drow, dict) else drow[0]
                for item in ks or []:
                    if isinstance(item, dict) and str(item.get("code")) == code:
                        raw = item.get("forward_sweet_price")
                        if raw is None:
                            continue
                        try:
                            v = float(raw)
                        except (TypeError, ValueError):
                            continue
                        if v > 0:
                            sweet = v
    except Exception as e:  # noqa: BLE001 · 读不到方向图不拦(闸只在两数都在时说话)
        logger.warning(f"stop_sweet_overlap 读方向图失败(不拦)· {type(e).__name__}: {e!s:.120}")
        return
    if stop_sweet_overlap(float(stop), sweet):
        raise MCPServerError(
            component="mcp/record-decision",
            operation="stop_sweet_overlap_gate",
            root_cause=(
                f"闸门 23 · 止损 {float(stop):.2f} 与方向图甜点价 {sweet:.2f} 重叠(相对差 < "
                f"{STOP_SWEET_OVERLAP_PCT:.0%})⇒ 同一根线上一套说加仓一套说止损 · **甜点优先,该档不可下注**"
                "(用户2026-09-07 拍板 · #323):改用更宽一档止损(须在甜点下方 ≥ 1%),或 observe + 武装甜点腿"
            ),
        )


def _validate_name_match(input_data: DecisionInput, conn: psycopg.Connection) -> None:
    """闸门 12(DEC-085 v8 · 2026-05-28 · Step 7)· stock_name match stocks.name hard gate

    防 LLM 真核 stock_code 跟 stock_name 错配(凭印象 / 反向推 / 训练数据 anchor)
    历史 incident:5/22 XXXXXX 错称"科华数据"(真为"某股")· 5/26 XXXXXX 错称"某股"(真"某股")

    真核规则:
    - input.stock_name is None · skip(向后兼容老 caller · v8 SKILL.md 升级后 LLM 真核传 name)
    - input.domain != 'stocks' · skip(期货 domain 走 symbol · 不走 stocks 表)
    - input.stock_code is None · skip(domain 校验真核已 reject · 这里 defensive)
    - stocks 表无该 code(新 IPO 未入)· skip(不强 reject 真新股)
    - stocks.name != input.stock_name · raise MCPServerError(教育性 wording)

    raise → MCPServerError 真核 LLM 立即可读 + reject record_decision INSERT
    """
    if input_data.domain != "stocks":
        return
    if input_data.stock_name is None:
        if input_data.decision_class in ("candidate_verdict", "portfolio_action", "forecast"):
            raise MCPServerError(
                component="mcp/record-decision",
                operation="name_verify_gate",
                root_cause=(
                    f"闸门 12 · **裁决类必须传 `stock_name`** · "
                    f"stock_code={input_data.stock_code} · decision_class="
                    f"{input_data.decision_class}。"
                    f"取名走 `list_active_holdings` / `list_candidate_pool` 返的 `name` 字段,"
                    f"或 `get_realtime_quote_extended(codes=['{input_data.stock_code}'])`。"
                    "⚠️ **不许凭 code 反推**(反推容易 hallucinate:5/22 XXXXXX 误为「科华数据」"
                    "[真:某股] · 5/26 XXXXXX 误为「某股」[真:某股])。"
                    "🔑 这个字段不入库,它只用来核对**你以为你在裁哪家公司** —— "
                    "码对名错意味着你的理由写的是另一家公司。"
                ),
            )
        return
    if not input_data.stock_code:
        return

    sql = "SELECT name FROM stocks WHERE code = %(code)s LIMIT 1"
    with conn.cursor() as cur:
        cur.execute(sql, {"code": input_data.stock_code})
        row = cur.fetchone()
    if row is None:
        # 新 IPO 未入 stocks · skip(不强 reject)
        return
    real_name = row[0] if isinstance(row, tuple) else row.get("name")
    # ⚠️ 2026-07-19 闸门12 NFKC 归一(批3):比对两侧先 unicodedata.normalize('NFKC') ——
    # 治「京东方Ａ」(全角 Ａ)vs stocks.name「京东方A」(半角)类 Unicode 兼容变体误拦 ·
    # 仅比对层归一 · 存储/展示/报错原样(反 hallucinate 本意不变:核心名不同仍 raise)。
    input_name_n = unicodedata.normalize("NFKC", input_data.stock_name)
    real_name_n = unicodedata.normalize("NFKC", str(real_name)) if real_name is not None else ""
    if input_name_n != real_name_n:
        # ⚠️ D-02 修(2026-06-16 审计)· ST/前缀漂移容差:stocks.name 无每日刷新时 *ST 戴帽/摘帽 stale
        #   → exact != 误拒合法决策。归一(剥 ST 前缀)后仍不等才 raise(保留反 hallucinate 本意);
        #   归一后相等 = 仅风险警示前缀漂移 → 放行 + warning(refresh_stock_names 17:30 会刷新本体)。
        if _normalize_stock_name(input_name_n) == _normalize_stock_name(real_name_n):
            logger.warning(
                f"闸门12 · ST/前缀漂移容差放行 · input={input_data.stock_name!r} vs "
                f"stocks.name={real_name!r}(stale · 待 refresh_stock_names 刷新本体 · D-02)"
            )
            return
        raise MCPServerError(
            component="mcp/record-decision",
            operation="name_verify_gate",
            root_cause=(
                f"闸门 12 · name verify · stock_code={input_data.stock_code} · "
                f"你输入 stock_name='{input_data.stock_name}' · "
                f"stocks.name 真权威='{real_name}' · "
                f"你的处理:你的 name 走 holdings_read 返字段 name(DEC-085 v8 Step 6 加 stocks JOIN)"
                f"OR get_realtime_quote_extended(codes=['{input_data.stock_code}']) 拿真名 · "
                f"你不凭 stock_code 反推 name(反推容易 hallucinate · 5/22 XXXXXX 误为'科华数据' incident · "
                f"5/26 XXXXXX 误为'某股' incident · DEC-085 v8 Step 7 治本)"
            ),
        )


def _validate_direction_key_active(input_data: DecisionInput, conn: psycopg.Connection) -> None:
    """闸门 13(DEC-111 U3 · 2026-06-03)· direction_key 产业方向血缘校验 hard gate

    根因2 治本:漏斗推荐记产业方向血缘(decisions.direction_key)· 反偷懒防 LLM 瞎填方向。
    DB FK(0041)已保证存在性(必须 ∈ active_directions 任意行)· 本闸门**加 active 语义**:
    必须 ∈ 当前 **active** 方向(status='active')· 不许引用已 retire 方向 + 友好教育性错误。

    真核规则:
    - direction_key is None · skip(方向外早期标 / 无方向 · 红线9 不排除 · 不强制每条都有方向)
    - direction_key 非 None 但不在 active 方向集 · raise MCPServerError(教育性 wording)

    注:本门是 record_decision 第 13 道门 · 跟 DEC-103 cowork preflight「闸门13」(已不做 · spaces 层)非同一层。
    raise → MCPServerError 真核 LLM 立即可读 + reject record_decision INSERT
    """
    dk = input_data.direction_key
    if dk is None:
        return
    sql = (
        "SELECT 1 FROM active_directions WHERE direction_key = %(dk)s AND status = 'active' LIMIT 1"
    )
    with conn.cursor() as cur:
        cur.execute(sql, {"dk": dk})
        if cur.fetchone() is None:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="direction_key_active_gate",
                root_cause=(
                    f"闸门 13 · direction_key='{dk}' 不在当前 active 方向集 · "
                    "必须 ∈ active_directions(status='active') 或留 None(方向外早期标 · 红线9)· "
                    "防 LLM 瞎填不存在/已退役方向(反偷懒)· "
                    "你的处理:query_active_directions 看现有 active 方向 slug · "
                    "或方向外早期标本就该留 direction_key=None(不强凑方向)· "
                    "新方向需先 record_active_direction 建(漏斗1 industry_chain_research 产出 · DEC-112 D-8 从 weekly_review 抽出)再引用"
                ),
            )




#: 🔴 DEC-341 · 硬旗缺数据作答的出处最少几字 / 必答读数那一句最少几字 —— 唯一一份在 `desk_act`(五行形状核与闸门 18 同一个数)
from src.db.desk_act import FLAG_ANSWER_SOURCE_MIN_CHARS, FLAG_NOTE_MIN_CHARS  # noqa: E402


def _flag_answers_of(input_data: Any) -> dict[str, dict[str, Any]]:
    """买入入参 `basis_readings.flag_answers` ⇒ {flag_id: 那一条}(形状由 `desk_act.flag_answers_shape` 核过 · 别的任务没有 ⇒ {})."""
    rd = getattr(input_data, "basis_readings", None)
    raw = rd.get("flag_answers") if isinstance(rd, dict) else None
    out: dict[str, dict[str, Any]] = {}
    for a in raw if isinstance(raw, list) else []:
        if isinstance(a, dict) and str(a.get("flag_id") or "").strip():
            out[str(a["flag_id"]).strip()] = a
    return out


def _read_redflags_for_gate18(conn: psycopg.Connection, code: str) -> Any:
    """闸门18 的唯一取数口(抽成函数 = 可被测试 patch · 也让 savepoint 边界一目了然)

    v6-C 语义翻转(2026-08-27 拍板 #3/G2):闸门 18 不再读档案层的下注资格列(档案制度
    随 v6 退役,备忘批只服务当晚下注票),改读 **redflag_daily**(每日全市场机械红旗)。
    读法与时效判定收口 `src.db.redflag_gate.read_redflags`(全部消费方同一判据 ·
    ISSUE-0815X 疫苗)· 返 RedflagReadout。
    """
    from src.db.redflag_gate import read_redflags

    with conn.transaction():
        return read_redflags(conn, code, today=today_cn())


#: 🔴 **留痕失败的进程内计数**(2026-09-03 · PLAN 9.9)· 仪表自己坏掉时不许静默
#  只在**同一进程**内累计(MCP server 常驻)—— 落库会把「留痕失败」的处置引回它坏掉的那条路。
#  读法:回执里带 `gate_waiver_trace_failures`;不为空 ⇒ 那一段时间的 fail-open 率**偏低**。
_GATE_WAIVER_TRACE_FAILURES: list[str] = []
#: 🔴 2026-10-14 · 跨进程落点(元文件审计 #850 组 A 待裁 · 10-08~10-13 六份日报这一格恒「读不到」= 结构上恒 0):
#:   18:20 日报跑在调度器进程,读不到本进程内存 ⇒ 失败同时追加一行本地文件(**不走 PG** —— 留痕失败常常就是 PG 写失败,
#:   落库会把处置引回它坏掉的那条路)· 读方 `ops_digest.read_silent_swallow_counters` · 写文件再失败只记日志
GATE_WAIVER_TRACE_FILE_FMT = "var/outputs/gate_waiver_trace_failures-{ymd}.jsonl"


def _record_gate_waiver(input_data: Any, gate_key: str, reason: str) -> None:
    """DEC-204 / `#299` · 记一次 fail-open —— **放行可以,无痕不行**。

    闸门 18/19 在读失败或数据不足时放行是**对的**(「闸坏不阻塞主链」· 与
    「载体不静默 · 买点与卖点同为机会」自洽);错的是此前只写一行 `logger.warning`,
    而那一行既进不了 errors 面(只收 ERROR/CRITICAL)也不落库 ⇒
    **一道闸可以连续 100% fail-open,而所有读数都完全正常**。

    落 `decisions.gate_waivers`(0194)之后:
    - 按 `decision_id` 可回查「**这一笔**当时哪几道闸没拦、为什么」;
    - `count(*) FILTER (WHERE gate_waivers ? '<key>') / count(*)` 就是那道闸的 fail-open 率。
    """
    import datetime as _dt

    try:
        w = getattr(input_data, "gate_waivers", None)
        if w is None:
            return
        w[gate_key] = {
            "reason": str(reason)[:300],
            "at": _dt.datetime.now(_dt.UTC).astimezone().isoformat(timespec="seconds"),
        }
    except Exception as e:  # noqa: BLE001 · 留痕失败绝不能反过来影响放行本身
        # 🔴 **2026-09-03(PLAN 9.9)从 `pass` 改成有声**。
        #    `pass` 是对的那一半:留痕失败不许反过来拦下这笔决策(否则仪表变成新的闸)。
        #    错的是**另一半** —— 它连一行日志都不写,而这段代码的全部意义是
        #    「让 fail-open 率可度量」。⇒ **仪表自己静默失败时,fail-open 率会静静地偏低**,
        #    而读数看起来完全正常(和它当初要治的病一模一样,只是换了一层)。
        # 🔑 判据:一个「让静默可见」的机制,自己不许静默。
        _GATE_WAIVER_TRACE_FAILURES.append(gate_key)
        try:  # 跨进程落点(见 GATE_WAIVER_TRACE_FILE_FMT)· 再失败只记日志,绝不影响放行
            import json as _json
            from pathlib import Path as _Path

            from src.core.time_utils import now_cn as _now_cn

            _n = _now_cn()
            _f = _Path(__file__).resolve().parents[2] / GATE_WAIVER_TRACE_FILE_FMT.format(
                ymd=_n.strftime("%Y%m%d")
            )
            _f.parent.mkdir(parents=True, exist_ok=True)
            with _f.open("a", encoding="utf-8") as _fh:
                _fh.write(
                    _json.dumps(
                        {
                            "at": _n.isoformat(timespec="seconds"),
                            "gate": gate_key,
                            # 2026-10-14:带异常类型 —— 只记闸名时,真失败查不出原因
                            "err": f"{type(e).__name__}: {e!s:.120}",
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        except Exception as _e2:  # noqa: BLE001
            logger.warning(
                f"record_decision · 闸豁免留痕失败的落盘也失败 · {type(_e2).__name__}: {_e2!s:.80}"
            )
        logger.warning(
            f"record_decision · **闸豁免留痕失败**(放行不受影响)· gate={gate_key} · "
            f"{type(e).__name__}: {e!s:.120} · "
            f"⚠️ 本次 fail-open 不会进 decisions.gate_waivers ⇒ 该闸的 fail-open 率**会偏低**"
        )


def _gate_t1_qualifier_hard(input_data: DecisionInput, conn: psycopg.Connection) -> None:
    """闸门 18 点火资格分流(DEC-199 · DEC-218 D2/D5 2026-09-04:t1 轨退役,按任务 endgame_plan 分流)

    尾盘受限产单的资格门 = **当日点火资格单**(t1_qualifier_daily):它的「先覆盖后下注」对应物是
    「先点火后下注」—— 双源点火(sector_spike / catalyst feed)+ 负面清单干净 + 基因可查。

    判定(唯一取数口 `t1_fast_lane.read_t1_qualified` · 可被测试 patch):
    - True(当日有行且 bool_or(qualified))→ 放行
    - False(点火了但负面清单未过 / 基因缺位)→ 硬拦(文案指负面原因出路)
    - None(当日无点火行)→ 硬拦(文案指点火链出路 —— **不再指 dossier 队列**)
    - 读失败 → 放行 + warning(闸自己坏了不能反过来闸死主链 · 批2 C-3 同范式)

    出路文案与 dossier 闸同一设计:**判断不丢,只是不给开仓资格**(改 observe +
    武装触发器);禁止「放弃该票」措辞(载体不静默 · 买点与卖点同为机会 · 哲学 7)。
    """
    from src.db.t1_fast_lane import read_t1_qualified

    try:
        with conn.transaction():
            qualified = read_t1_qualified(conn, str(input_data.stock_code), today_cn())
    except Exception as e:  # noqa: BLE001 · 闸坏不阻塞主链
        _record_gate_waiver(
            input_data, "gate18_t1_qualifier", f"读失败 {type(e).__name__}: {e!s:.150}"
        )
        logger.warning(
            f"闸门18(t1)· t1_qualifier_daily 读失败 · **放行**(闸坏不阻塞主链)· "
            f"{type(e).__name__}: {e!s:.120}"
        )
        return
    if qualified is True:
        return
    if qualified is False:
        reason = "今日已点火但资格未过(负面清单命中或基因事实缺位)"
        detail = (
            "查 t1_qualifier_daily 该票行的 negative_pass 与 gene_date:ST/退市风险/质押≥50% "
            "命中 = 负面清单拦截(禁 ST 是资格门槛);基因行缺位 = "
            "t1_gene_daily 尚无该票事实,17:40 基因 job 后自动补。"
        )
    else:
        reason = "今日无点火事件(t1 资格单无此票)"
        detail = (
            "尾盘产单只裁**当日点火票**(sector_spike 高标/涨停潮 或 catalyst feed 题材催化 —— "
            "双源机械物化,盘中每 5 分钟刷新)。没点火 = 今天不产单,"
            "明日点火自动获得资格。"
        )
    raise MCPServerError(
        component="mcp/record-decision",
        operation="t1_qualifier_gate",
        root_cause=(
            f"闸门18(点火资格分流 · DEC-199 / DEC-218 D5)· {input_data.stock_code} {reason}。{detail} "
            f"你现在这么做(**判断不要丢**):① 改 `action='hold'` 把判断如实落成观察侧"
            f"(理由/证伪/citations 原样保留)· ② 用 `record_trade_plan` 武装触发器"
            f"(价到了照样响,alpha 不丢)· ③ 若这票是研判场方向内的研究票,归当晚裁决庭"
            f"(候选面 = 市场主线龙头与卡位票 ∪ 研判场建议 ∪ 方向内点火榜 ∪ 方向外机械点火簇上桌成员 ∪ 研究选票回踩窗 ∪ 强概念 · 大涨不封板(DEC-300 许可面)· 定义见 MAP-DECISION §3.1),不在尾盘产单。"
            f"⛔ 不要改成别的买入类 action(同被本闸拦);"
            f"⛔ 也不要因为被拦就放弃该票(载体不静默 · 买点与卖点同为机会 · 哲学 7)。"
        ),
    )


# 🔴 `_PROVISIONAL_CAP`(拍板 #11 · 主线外 provisional ≤3%)随 DEC-218 D5 退役(2026-09-04):
#    研究覆盖不再是仓位闸;仓位统一 = 风险预算 ÷ 止损宽度,单只 ≤ SINGLE_CAP。方向内点火榜(D6)
#    取代「主线外护栏」回答「这票该不该上桌」。


#: 闸门 18 话里立案腿那条标题截多少字(工单 2026-11-24 第二轮 R7)
FLAG_FILING_TITLE_CHARS = 40


def _flag_hit_text(r: dict[str, Any], width: int) -> str:
    """闸门 18 拒收话 / 上桌话里一面旗的那一段(**只是文案 · 判定不在这里**).

    明细是字典且带 `filing_title`(`redflag_daily._flag_audit_opinion` 立案腿亮旗时写的 · 台账 #1294)⇒
    `flag_id=立案腿 <filing_date>《<标题截 40 字>》`—— 原先印明细前 60 字,那 60 字里只有 `filing_leg` 与审计意见,
    执行官看不出这面旗是因为立案亮的(第二轮 R7);其余照旧 `flag_id=<明细前 width 字>`。
    """
    det = r.get("detail")
    if isinstance(det, dict) and det.get("filing_title"):
        title = str(det["filing_title"])[:FLAG_FILING_TITLE_CHARS]
        return f"{r['flag_id']}=立案腿 {det.get('filing_date') or '日期缺'}《{title}》"
    return f"{r['flag_id']}={str(det or '')[:width]}"


# rule:redflag.hard_no_bet
def _gate_redflag_bet_gate(
    input_data: DecisionInput, conn: psycopg.Connection, decision_class_resolved: str | None
) -> None:
    """闸门 18 · **机械红旗不得下注**(v6 语义翻转 · 2026-08-27 拍板 #3/G2 ·用户当场拍板)

    ## 语义翻转:「无档案不得下注」→「机械红旗不得下注」

    档案资格制度随 v6 退役(dossier 队列/monthly_baseline/加急批全删 · 备忘批只服务当晚
    下注票):任何票任何时刻都是「已筛」态(redflag_daily 每日全市场),不存在排队;
    机械门不受下注前夜动机推理影响,证伪更硬。**机械门只排雷不判贵贱**(估值高低/拥挤
    归裁决庭带反怯懦纪律的判断项)。判据单一真相 = `src.db.redflag_gate`(全部消费方
    同答案:本闸 / 哨兵 provisional 激活核 / F0 渲染红旗列 —— ISSUE-0815X 疫苗)。

    判定(INTERFACES §2 契约 · redflag_verdict 稳定 code):
    - hard ∧ flag ⇒ 拒(四种客观雷:ST/立案审计/质押爆/商誉 · 错杀期望≈0;几何矛盾 rr_geometry
      随 DEC-218 D7 降 informational,只印卡面)
    - hard ∧ no_data ⇒ 拒(三态铁规:no_data 折叠成 pass = RM2 自我复刻)
    - rr_geometry uncomputable ⇒ 不拦(缺三价平时态 · 本闸链 `_compute_rr_advisory`
      已用提交三价现算兜底)
    - advisory ∧ flag ⇒ 放行带标注:**上桌必答 · 庭推翻必附反证入账**(拍板 #12 ·
      庭侧 spec enforce;本闸把旗逐条塞 advisory_notes 保证「必答」的料在桌上)
    - informational / swing_gate ⇒ 不进买入闸;**排序禁读旗扣分**(DEC-198 排序只读 RR)
    - 表空/批次过期/该票无行 ⇒ 拒(拿旧旗或无旗装「已排雷」= 假绿)

    ## 范围与豁免(与旧闸完全一致 · 批2 C-3/批4 拍板原样继承)

    stocks 买入侧(_BUY_CLASS_ACTIONS)· 豁免:execution 成交记账(拦=账本失真 ·
    资格问题只存在于成交之前)/ actually_executed=True / 卖出侧 / 观察侧
    (退出与观察永不被资格制度阻塞 —— 防 XXXXXX 式灾难)。
    读失败 → 买入拒(未知态买入侧拒 · 集成评审 I-7 · 2026-11-23;原「放行 + warning」退役)· 观察 / 卖出不进本闸。

    ## t1 分流(DEC-199 照旧并行)

    hard 四种客观雷对全部买入生效(ST/立案/质押爆的票尾盘产单也不买)⇒ 先过红旗,
    再过当日点火资格单(t1_qualifier_daily · `_gate_t1_qualifier_hard` 原样)——
    「先点火后下注」是 t1 的资格面,与排雷门正交。

    ## 主线外票护栏(拍板 #11 ·用户附加条件:不挤占深研票买入)

    已深研面 = active 主线 key_stocks ∪ 活跃持仓(`redflag_gate.is_mainline_or_held`)。
    面外票(机械发现面)庭只有两动作:当晚新簇立项(走 record_active_direction 进研判场,
    不经本闸)或 **provisional ≤3% 试探仓** —— 未深研票直接正常仓位 = 本闸拒,
    「结构上拿不到正常仓位」。t1 不受此护栏(独立信封 · 点火资格已是它的门)。

    🔴 **真拦 ≠ 把判断丢掉**(旧闸设计核心原样继承):本闸拦**开仓资格**不拦判断;
    文案强制给出路(观察侧落档 + 武装触发器),禁止「放弃该票」措辞,禁止建议改到
    别的买入类 action(闸门7 死循环)。
    """
    resolved_class = input_data.decision_class or decision_class_resolved
    if (
        input_data.domain != "stocks"
        or not input_data.stock_code
        or input_data.action not in _BUY_CLASS_ACTIONS
        or resolved_class == "execution"
        or input_data.actually_executed is True
    ):
        return
    try:
        readout = _read_redflags_for_gate18(conn, input_data.stock_code)
    except Exception as e:  # noqa: BLE001 · 🔴 集成评审 I-7:读失败 = 未知态 ⇒ 买入侧拒(观察 / 卖出不进本闸 · 照收)
        logger.warning(
            f"闸门18 · redflag_daily 读失败 · 买入拒(未知态买入侧拒)· {type(e).__name__}: {e!s:.120}"
        )
        raise MCPServerError(
            component="mcp/record-decision",
            operation="redflag_bet_gate",
            root_cause=(
                f"闸门18 · {input_data.stock_code} 红旗表读不到 ⇒ 买入拒,稍后重试(未知态买入侧拒 · 读失败 "
                f"{type(e).__name__}: {e!s:.120})"
            ),
        ) from e
    from src.db.redflag_gate import redflag_verdict

    verdict = redflag_verdict(readout)
    answers = _flag_answers_of(input_data)

    def _hard(reason: str, detail: str) -> None:
        raise MCPServerError(
            component="mcp/record-decision",
            operation="redflag_bet_gate",
            root_cause=(
                f"闸门18 · 走不掉类硬旗不得买入(redflag.hard_no_bet)· "
                f"{input_data.stock_code} {reason}。{detail} "
                f"你现在这么做(**判断不要丢**):① 改 `action='hold'` 把这一轮的判断如实"
                f"落成观察侧(理由/证伪/citations 原样保留,不要删)· "
                f"② 用 `record_trade_plan` 把进场结构武装成触发器(价到了照样响,alpha 不丢)。"
                f"⛔ 不要改成别的买入类 action(同被本闸拦 · 闸门7 踩过这个死循环);"
                f"⛔ 也不要因为被拦就放弃该票(载体不静默 · 买点与卖点同为机会 · 哲学 7)。"
            ),
        )

    # 🔴 DEC-341 · 硬旗只留走不掉类(退市 / ST 类 · 立案 · 审计意见无法表示 / 否定):命中 ⇒ 拦(推翻协议碰不到)
    if verdict.hard_hits:
        hits = " · ".join(_flag_hit_text(r, 60) for r in verdict.hard_hits)
        _hard(
            f"走不掉类硬旗命中 {len(verdict.hard_hits)} 项",
            f"[{hits}] —— 退市 / ST 类 · 立案 · 审计意见无法表示 / 否定对全部买入生效。"
            "翻案不靠重提:雷解除(公告 / 数据变化)后次日红旗自动转 pass 即恢复资格。",
        )
    # 🔴 DEC-341 · 缺数据 = 必答(不是终点):硬旗 missing ⇒ 带 flag_answers 作答(clear + 出处 ⇒ 过 · hit ⇒ 照拦 · 没答 ⇒ 拒并点名)
    _why_missing = {
        "no_daily_data": "红旗批整表空(机械排雷没跑)",
        "data_stale": f"红旗批次过期(最新 as_of={readout.as_of})",
        "no_rows_for_code": "当日红旗批没有这只票的行",
        "hard_no_data": "这几面旗的数据缺位",
    }.get(verdict.code, "数据缺位")
    answered: list[dict[str, Any]] = []
    need_missing: list[str] = []
    for fid in verdict.missing:
        a = answers.get(fid) or {}
        if a.get("answer") == "hit":
            _hard(
                f"你当场查实 {fid} 命中",
                f"(flag_answers 出处:{str(a.get('source') or '')[:80]})—— 走不掉类硬旗命中照拦。",
            )
        if (
            a.get("answer") == "clear"
            and len(str(a.get("source") or "").strip()) >= FLAG_ANSWER_SOURCE_MIN_CHARS
        ):
            answered.append(
                {"flag_id": fid, "answer": "clear", "source": str(a["source"]).strip()[:200]}
            )
        else:
            need_missing.append(fid)
    need_must: list[str] = []
    must_notes: list[dict[str, Any]] = []
    for r in verdict.must_answer:
        fid = str(r.get("flag_id") or "")
        a = answers.get(fid) or {}
        if len(str(a.get("note") or "").strip()) >= FLAG_NOTE_MIN_CHARS:
            must_notes.append({"flag_id": fid, "note": str(a["note"]).strip()[:300]})
        else:
            need_must.append(_flag_hit_text(r, 60))
    if need_missing or need_must:
        parts: list[str] = []
        if need_missing:
            parts.append(
                f"硬旗缺数据({_why_missing})必答:{' · '.join(need_missing)} —— 当场查实后在 basis_readings.flag_answers 写 "
                f"{{flag_id, answer: 'clear' | 'hit', source: '出处 · 日期'}}(source ≥{FLAG_ANSWER_SOURCE_MIN_CHARS} 字 · 公告号 / 披露日 / 工具名)"
            )
        if need_must:
            parts.append(
                f"必答读数命中:{' · '.join(need_must)} —— 在 basis_readings.flag_answers 写 {{flag_id, note: '一句怎么看'}}"
                f"(≥{FLAG_NOTE_MIN_CHARS} 字 · 不拦 · 质押 / 商誉 / 审计意见其余非标)"
            )
        raise MCPServerError(
            component="mcp/record-decision",
            operation="redflag_bet_gate",
            root_cause=(
                f"闸门18 · {input_data.stock_code} 红旗必答没答(redflag.hard_no_bet · 缺数据是必答不是终点):"
                + ";".join(parts)
            ),
        )
    if isinstance(input_data.desk_extra, dict):
        # 留痕进指令账(price_trace.redflag):四态 · 缺数据时他怎么答的 · 必答读数他的一句
        input_data.desk_extra.setdefault("price_trace", {})["redflag"] = {
            "as_of": readout.as_of.isoformat() if readout.as_of else None,
            "states": verdict.states,
            "answered": answered,
            "must_answer": must_notes,
        }
    if answered:
        input_data.advisory_notes.append(
            "闸门18 · 硬旗缺数据,你当场查实答 clear:"
            + " · ".join(f"{x['flag_id']}({x['source'][:40]})" for x in answered)
            + "(留痕进指令账 price_trace.redflag · 次日机器能核的核)"
        )

    # ── 到此 hard 全 pass(verdict.ok=True)· advisory/缺维回贴 advisory_notes ──
    notes: list[str] = []
    if verdict.advisory_hits:
        flags = " · ".join(_flag_hit_text(r, 50) for r in verdict.advisory_hits)
        notes.append(
            f"⚠️ 闸门18(advisory 旗 {len(verdict.advisory_hits)} 项)· "
            f"{input_data.stock_code} [{flags}] —— 上桌必答:照常下注即视为推翻,"
            "reasons/falsification 必须逐旗回应并附反证数据(拍板 #12 · 无反证的推翻"
            "= 假答;禁进排序扣分)"
        )
    if verdict.advisory_no_data:
        nd = " · ".join(f"{r['flag_id']}" for r in verdict.advisory_no_data)
        notes.append(
            f"闸门18 · {input_data.stock_code} advisory 旗缺维如实标 [{nd}]"
            "(no_data 非 pass · 判断时知道这几维没看到)"
        )
    if verdict.rr_uncomputable:
        notes.append(
            f"闸门18 · {input_data.stock_code} rr_geometry=uncomputable(平时态缺三价)· "
            "已由本闸链 rr 复算用你提交的三价现算兜底"
        )

    try:
        input_data.redflag_advisory = {
            "as_of": readout.as_of.isoformat() if readout.as_of else None,
            "hits": [str(r.get("flag_id")) for r in verdict.advisory_hits],
            "no_data": [str(r.get("flag_id")) for r in verdict.advisory_no_data],
            "rebuttal_len": len((input_data.disconfirming_evidence or "").strip()),
        }
    except Exception as e:  # noqa: BLE001 · 记账失败绝不阻塞主链(观测层不得成为新故障源)
        logger.warning(f"闸门18 · advisory 记账失败(不阻塞)· {type(e).__name__}: {e!s:.120}")

    # ── 点火资格分流(DEC-199 入场路径保留 · DEC-218 D2/D5:t1 轨退役,改按任务分流 ——
    #    endgame_plan 的 T0 尾盘点火票受限产单必过当日点火资格单;不再读 holding_horizon)──
    if input_data.task_id in _CONDITIONAL_EXIT_TASKS:
        for n in notes:
            logger.warning(f"gate18_redflag_advisory · {n}")
            input_data.advisory_notes.append(n)
        # 🔴 DEC-338:盘中执行官的买入(`desk_entry` 五行 · 恐慌腿 `playbook_clause`)不过「今日点火资格」—— 距点火天数与
        #    离点火位是五行 `distance` 的必答读数(DEC-298 起不默认否决);机器只拦红旗 hard · 程序底线 · 所引读数不符(W0-SPEC §0 第 4 条)。
        #    回踩 / 次日分歧确认这几类买点恰恰是「今天不点火」(审查报告 07 §1 S2①)。
        if input_data.reason_class in ("desk_entry", "playbook_clause"):
            input_data.advisory_notes.append(
                "gate18_t1_qualifier · 执行官盘中买入 · 点火资格门不适用(DEC-338 · 距点火是五行 distance 必答读数)"
            )
            return
        _gate_t1_qualifier_hard(input_data, conn)
        return

    # 🔴 主线外票护栏(拍板 #11 · provisional ≤3%)已随 DEC-218 D5 删除(2026-09-04)。
    for n in notes:
        logger.warning(f"gate18_redflag_advisory · {n}")
        input_data.advisory_notes.append(n)


# ══ 🔴 `_advise_track_envelope` **整删**(DEC-214 C-3 · 2026-09-03)═══════════════
#
# 它是 DEC-136(2026-06-16 拍板 A4)的既成事实层轨级信封 advisory:买入类落库时按
# `holding_horizon` 聚合该轨真占比,超 `_TRACK_ENVELOPE_CAP` 就置 `over_envelope` + 回贴
# advisory(**不拦** · 账本记事实)。
#
# DEC-214 C-3 单信封之后它没有 cap 可读了,而且它守的那件事本身已被判定为病:
# ① 轨级 25%/70% 在 T=5/6 之间是一道没有论证的断崖;
# ② `core` 无轨级 cap ⇒ 13.4% 真钱不在任何带里 —— 一个盖不住全部仓位的信封不是信封。
#
# 🔴 **被它守的东西没有落空**:`over_envelope` 旗标仍由闸门 15 本体置(单只 25% 超限时),
#    组合层「装不装得下」改由**现金线**回答(DEC-215 §1.2 的最坏敞口读数,证据包侧)。
#    ⇒ 删的是「按轨记账」这个维度,不是「集中度要看得见」这件事。
# ⚠️ 别再发明一个分带 advisory —— 那是 DEC-214 §3 点名否掉的备选(「保留 core 轨为
#    可下注但 cap 更小」= 三轨原样回来)。


# ⚠️ DEC-170 U3 钦定(2026-07-25 ·用户拍板"进场赔率诚实化" + Step 4 设计稿四问全过)
# 重大变更需用户当场拍板 · 不允许凭感觉删除
# 详见 docs/decisions/DEC-170-ashare-adaptation-diagnosis-u1-u5-2026-07-25.md + docs/DEC-170-W2-design-2026-07-25.md
def _position_discount_factor(
    ma5_dev: float | None,
    consec_limit_ups: int | None,
    pct5d_pctile: float | None,
) -> float:
    """U3 位置折价系数 D(纯函数可单测)· 🔴 DEC-314 A-3(2026-10-29)起**只印读数、不乘进仓位**(仓位只按风险预算 ÷ 止损宽度)。

    折价表(设计稿 §1.2 ·用户2026-07-25 拍板初版):
    - MA5 偏离:≤+5% → 1.00 · +5~10% → 0.90 · +10~15% → 0.80 · >+15% → 0.70
    - 连板:≤1 → 1.00 · 2 板 → 0.90 · 3 板 → 0.80 · ≥4 板 → 0.65
    - 5 日涨幅全市场分位:<0.90 → 1.00 · 0.90~0.95 → 0.85 · ≥0.95 → 0.75
    - 总 D = max(0.50, ①×②×③)
    - 要素 None(数据缺位)= 该要素 1.0(fail-open · 不惩罚不豁免 · 诚实)

    🔴 **DEC-212 §1.1 / DEC-210 E-1(2026-09-02用户拍板)· 第四要素 `fund_leg1` 已删**
    (删除疫苗 · DEC-183 式 —— 这不是「漏了一个参数」,是拍板删的,别加回来)

    原第④要素:资金回流 leg1 确认(连 2 日 `super_large_net_inflow` > 0)⇒ `D = max(D, 0.90)`。
    它是一条**豁免**:前三个要素(偏离 MA5 / 连板 / 5 日涨幅分位)量的都是「这票已经涨了多少」,
    第④要素则用「资金在流入」把那个折价抬回 ≥0.90。审计 L11 F-03 现查:
    EOD 主力净流入与**当日**涨跌 ρ=0.354、与**次日**仅 0.0085(n=351,429),
    资金 z 在 117k 标的日 1/5/10/20 日窗零增量,且交叉 pre5 后被价格位置完全吸收
    ⇒ 「资金确认」在数据上**就是「已经涨过」的另一种说法**,拿它去豁免「因为已经涨过而折价」
    等于把这道闸自己关掉(实测:上浮 ×1.25 与位置折价 ×0.75~0.85 在同一条链上互相抵消)。
    ⇒ 资金流退出「方向依据」,只留**否决**(A10 扳机「非大幅流出」· S7 方向层告警)
    与**事实**(证据包资金列 / F0「资金z」事实格)。
    ⚠️ 翻案门(DEC-301 A5 · 原写「先过 PREREG-TEMPLATE §0」):要恢复须拿反证推翻审计 L11 F-03 的实测 ——
    EOD 主力净流入与当日涨跌 ρ=0.354、与次日 ρ=0.0085(117k 标的日)= 同期镜像;并由用户当场重拍。
    """
    d = 1.0
    if ma5_dev is not None:
        if ma5_dev > 0.15:
            d *= 0.70
        elif ma5_dev > 0.10:
            d *= 0.80
        elif ma5_dev > 0.05:
            d *= 0.90
    if consec_limit_ups is not None:
        if consec_limit_ups >= 4:
            d *= 0.65
        elif consec_limit_ups == 3:
            d *= 0.80
        elif consec_limit_ups == 2:
            d *= 0.90
    if pct5d_pctile is not None:
        if pct5d_pctile >= 0.95:
            d *= 0.75
        elif pct5d_pctile >= 0.90:
            d *= 0.85
    return round(max(0.50, d), 4)


def _limit_up_threshold(code: str) -> float:
    """按板块近似涨停阈值(小数 · 连板判定用)· PLAN 1.14:走 `core.board_rules` 单一真相。

    ⚠️ 原实现按前缀 `("4","8")` 认北交所 ⇒ **漏 920 号段**(现役北交所票全在那儿),
    920xxx 会落到 `else` 按 9.8% 判涨停 —— 近 60 天北交所单日 >29% 出现 53 次,
    每一次都会被这条判据当成「三连板」之类的东西。
    认不出板时退回主板阈值(最保守:不会把普通上涨判成涨停)。
    """
    from src.core.board_rules import MAIN_BOARD_DETECT_PCT, limit_detect_pct

    pct = limit_detect_pct(code)
    return (pct if pct is not None else MAIN_BOARD_DETECT_PCT) / 100


def _fetch_position_factors(conn: psycopg.Connection, code: str) -> dict[str, Any]:
    """U3 **三**要素确定性查询(全 PG 真核 · daily_quotes 全市场 5531 只 · 07-25 真核列名 trade_date/close)。

    单要素失败 → 该要素 None(fail-open · 折价函数按 1.0 处理)· 整体 savepoint 隔离不污染主事务。

    🔴 **DEC-212 §1.1 / E-1(2026-09-02)· 要素④ `fund_leg1` 与它的取数已整段删除**
    (删除疫苗 · 与 `_position_discount_factor` 同批):它读
    `individual_capital_flow_daily.super_large_net_inflow` 连 2 日 >0 当「资金回流确认」,
    用来把位置折价豁免到 ≥0.90 —— 而该量是价格的同期镜像(次日 ρ=0.0085),
    豁免的依据本身没有前瞻性。**参数删 ⇒ 取数同批删,不留「查了不用」的中间态**。
    """
    out: dict[str, Any] = {
        "ma5_dev": None,
        "consec_limit_ups": None,
        "pct5d_pctile": None,
    }
    try:
        with conn.transaction(), conn.cursor() as cur:
            # ①② · 目标股近 6 日收盘(MA5 偏离 + 连板自算 · daily_quotes 无 pct_chg 列 · 07-25 真核)
            cur.execute(
                "SELECT close FROM daily_quotes WHERE code = %s ORDER BY trade_date DESC LIMIT 6",
                (code,),
            )
            closes = [
                float(r[0] if not isinstance(r, dict) else r["close"]) for r in cur.fetchall()
            ]
            if len(closes) >= 5 and all(c > 0 for c in closes[:5]):
                ma5 = sum(closes[:5]) / 5.0
                out["ma5_dev"] = round((closes[0] - ma5) / ma5, 4)
            if len(closes) >= 2:
                th = _limit_up_threshold(code) - 0.002  # 浮点容差 · 近似判定
                streak = 0
                for i in range(len(closes) - 1):
                    prev = closes[i + 1]
                    if prev <= 0:
                        break
                    if closes[i] / prev - 1 >= th:
                        streak += 1
                    else:
                        break
                out["consec_limit_ups"] = streak
            # ③ · 5 日涨幅全市场分位(近 20 自然日窗口 · rn=1 最新 vs rn=6 五个交易日前)
            cur.execute(
                """
                WITH r AS (
                    SELECT code, close,
                           ROW_NUMBER() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
                    FROM daily_quotes
                    WHERE trade_date >= CURRENT_DATE - INTERVAL '20 days'
                ), ret AS (
                    SELECT a.code, a.close / NULLIF(b.close, 0) - 1 AS r5
                    FROM r a JOIN r b ON a.code = b.code AND b.rn = 6
                    WHERE a.rn = 1 AND b.close > 0
                )
                SELECT
                    (SELECT count(*) FROM ret x WHERE x.r5 < t.r5)::float
                    / NULLIF((SELECT count(*) FROM ret), 0)
                FROM ret t WHERE t.code = %s
                """,
                (code,),
            )
            row = cur.fetchone()
            if row is not None:
                v = row[0] if not isinstance(row, dict) else next(iter(row.values()))
                if v is not None:
                    out["pct5d_pctile"] = round(float(v), 4)
    except Exception as e:  # noqa: BLE001 · 折价要素查询失败 → 全 None(D=1.0 · 不阻塞落库)
        logger.warning(
            f"U3 位置折价要素查询失败(savepoint 已回滚 · 按无折价处理)· "
            f"{type(e).__name__}: {e!s:.120}"
        )
    return out


def _compute_rr_advisory(input_data: DecisionInput, conn: psycopg.Connection) -> None:
    """系统侧 RR 复算 advisory 对账锚(DEC-198 · 2026-08-21 起;RR 只印卡面与兑现腿,不是闸 · 几何闸已删 · DEC-218 D7)

    **supersede `_compute_ev_advisory`(DEC-144 D1)**,范式原样承接:买入类 + observe
    (带 horizon)落库时系统侧**确定性复算**,LLM 不传,给「系统侧几何」vs「LLM 侧 action」
    留对账锚。复算的从 EV(p×赔率 · 两个因子都不是测量值)换成 **RR(真实价位盈亏比)**:

        RR = (目标 − 入场) / (入场 − 止损)  ·  🔴 DEC-218 D7:RR 只上卡面与兑现腿(无线 · 不是闸不是排序键)

    三价来源(优先级 · 逐项落 `rr_detail` 溯源 · ISSUE-0821K 2026-08-21 扩别名 · `#672` 2026-09-17 再扩):
    - 入场 = 自报 `target_prices.entry`(庭终裁触发价 = 真实交易几何)→ 其余 `entry_*` 价键取**最高**
      (区间 `entry_low/entry_high`、双腿 `entry_breakout/entry_pullback` · 按最差成交算 · 保守)→ 最新收盘(≤10d)
    - 止损 = 决策自报 `stop_loss_trigger`(t1 闸门 15 必带)→ 缺则波动率下限
      入场×(1−k×ATR20/100)(与预案落库闸同尺 `analytics.volatility`)→ 双缺留 None
    - 目标 = 自报 `target_prices.realize_target`(**DEC-213 §1.2 单键 · 兑现腿 / 度量 / 卡面只读它**)
      → 自报 `base_case`(契约首选 · 不用 bull)→ 自报 `target`(庭交易几何别名)
      → 方向地图 key_stocks.target_price → 留 None
      🔴 `#672`:此前链上没有 `realize_target`,庭显式下调的目标被方向图旧价盖掉 ——
      601208 @09-16 庭传 56.8、回执印「目标 60.0[direction_target] RR=1.83」(真值 1.30);
      002636 @09-11 庭传 84.1、回执按方向图 77.0 算 RR 0.12;002281 @09-17 无 base_case 且不在方向图 ⇒ RR 算不出。

    ⚠️ **2026-09-08 订正(`pending_work #237`)**:本行原写「`rr_computed` 进反向证据门
    (RR≥线 且 observe → 必传反证)」—— **那已是 DEC-198 时代的口径**。
    `_gate_disconfirming_evidence` 现行判据是 **`cycle_phase == 'early_markup'`**(DEC-218 D7/D0)· 2026-10-14 W1-E E.7
    另加过「段 ≠ distribute ∧ 当夜预裁行机械事实全部达标」一路,DEC-338 最后一轮清扫已删,
    函数体里**一处 RR 都不读** ⇒ 「低报 `base_case` 压低 `rr_computed` 以规避该门」这条
    规避通道**已不存在**。`rr_computed` 现在只印卡面与兑现腿(RR 不是闸也不是排序键)。
    读失败 savepoint 隔离不阻塞决策写入。
    🔴 校准表(model_calibration)在本函数**零读取** —— 温度计照算照存,决策读方清零。
    """
    if input_data.domain != "stocks" or (
        input_data.action not in _BUY_CLASS_ACTIONS and input_data.action != "observe"
    ):
        return
    code = input_data.stock_code or ""
    if not code:
        return
    entry: float | None = None
    atr20: float | None = None
    dir_target: float | None = None
    try:
        # savepoint 隔离(advisory 通道通用范式):读错不污染主事务、不阻塞决策写入
        with conn.transaction(), conn.cursor() as cur:
            from src.core.board_rules import quote_table

            _qt = quote_table(code)  # ETF 日线住 etf_daily_quotes(恐慌腿 · 设计稿 §4)
            cur.execute(
                f"SELECT close::float AS px FROM {_qt} WHERE code = %s "  # noqa: S608 · 表名来自常量函数
                # 2026-10-09(长假普查):10 → 20 自然日(春节后首日盘前取不到入场价 ⇒ RR 为 None · 仍取最新一根)
                "  AND trade_date > CURRENT_DATE - 20 ORDER BY trade_date DESC LIMIT 1",
                (code,),
            )
            row = cur.fetchone()
            if row is not None:
                entry = float(row["px"] if isinstance(row, dict) else row[0])
            # ATR20 原料(25 根足够 · 与证据包 _SQL_ATR_BARS 同窗)
            cur.execute(
                "SELECT high, low, close FROM ("
                "  SELECT high, low, close, ROW_NUMBER() OVER (ORDER BY trade_date DESC) rn "
                f"  FROM {_qt} WHERE code = %s) t WHERE rn <= 25 ORDER BY rn",  # noqa: S608
                (code,),
            )
            bars = [
                dict(zip(("high", "low", "close"), r, strict=False))
                if not isinstance(r, dict)
                else r
                for r in cur.fetchall()
            ]
            # 方向地图目标价(RR 目标第二优先)
            cur.execute("SELECT key_stocks FROM active_directions WHERE status = 'active'")
            for drow in cur.fetchall():
                ks = drow["key_stocks"] if isinstance(drow, dict) else drow[0]
                for item in ks or []:
                    if isinstance(item, dict) and str(item.get("code")) == code:
                        _tp_raw: Any = item.get("target_price")
                        try:
                            tp = float(_tp_raw)
                            if tp > 0:
                                dir_target = tp
                        except (TypeError, ValueError):
                            pass
            # 档案锚 mid(RR 目标第三优先)
        from src.analytics.volatility import atr_pct as _atr_pct

        atr20 = _atr_pct(bars) if bars else None
    except Exception as e:  # noqa: BLE001 · advisory 非闸门,读失败留 None 不阻塞
        logger.warning(f"rr_computed 价位读取失败(留 None 不阻塞)· {type(e).__name__}: {e!s:.120}")
        return
    entry_basis = "latest_close"
    _tp_map = input_data.target_prices or {}

    def _pf(v: Any) -> float | None:
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        return f if f > 0 else None

    entry_self = _pf(_tp_map.get("entry"))
    # `#672`:区间 / 双腿形态(`entry_low`+`entry_high` · `entry_breakout`+`entry_pullback`)取最高价 = 最差成交
    _entry_legs = {
        k: _fv
        for k, v in _tp_map.items()
        if isinstance(k, str) and k.startswith("entry_") and (_fv := _pf(v)) is not None
    }
    if entry_self is not None:
        entry, entry_basis = entry_self, "self_reported"
    elif _entry_legs:
        _k_hi = max(_entry_legs, key=lambda k: _entry_legs[k])
        entry, entry_basis = _entry_legs[_k_hi], f"self_reported_max:{_k_hi}"
    # 🔴 入场定下来之后才算下限:原来按昨收算,而腿上的下限按触发价(`apply_stop_floor`),同一只票卡面两个数
    # ── 止损:自报优先(它是该笔真实的止损承诺)· 缺则波动率下限 ──
    stop: float | None = None
    stop_basis = "none"
    if input_data.stop_loss_trigger is not None and float(input_data.stop_loss_trigger) > 0:
        stop, stop_basis = float(input_data.stop_loss_trigger), "self_reported"
    elif entry is not None and atr20 is not None:
        from src.analytics.volatility import min_stop_distance_pct, stop_floor_k

        sd = min_stop_distance_pct(atr20, stop_floor_k())
        if sd is not None:
            stop, stop_basis = round(entry * (1.0 - sd / 100.0), 4), "vol_floor"
    # ── 目标:自报 realize_target(DEC-213 单键)→ base_case(契约首选)→ target(别名)→ 方向地图 ──
    target: float | None = None
    target_basis = "none"
    tp_realize = _pf(_tp_map.get("realize_target"))
    tp_self = _pf(_tp_map.get("base_case"))
    tp_alias = _pf(_tp_map.get("target"))
    if tp_realize is not None:
        target, target_basis = tp_realize, "self_reported_realize_target"
    elif tp_self is not None:
        target, target_basis = tp_self, "self_reported"
    elif tp_alias is not None:
        target, target_basis = tp_alias, "self_reported_target"
    elif dir_target is not None:
        target, target_basis = dir_target, "direction_target"

    _anchor_ref = dir_target
    _anchor_ref_basis = "direction_target" if dir_target is not None else None
    _target_vs_anchor_pct: float | None = None
    if (
        str(target_basis).startswith("self_reported")
        and target is not None
        and _anchor_ref is not None
        and _anchor_ref > 0
    ):
        _target_vs_anchor_pct = round((float(target) / float(_anchor_ref) - 1.0) * 100.0, 2)

    _self_stop: float | None = None
    if (
        stop_basis == "self_reported"
        and entry is not None
        and stop is not None
        and 0 < stop < entry
    ):
        from src.analytics.volatility import apply_stop_floor as _asf

        _eff, _ftr = _asf(entry_price=float(entry), stop_price=float(stop), atr20=atr20)
        if _ftr.get("reason") == "widened_to_floor" and _eff is not None:
            _self_stop, stop, stop_basis = stop, float(_eff), "a_floor_dec291"
    _swa = _stop_width_in_atr(entry, stop, atr20)
    _rr_unreliable = (
        stop_basis == "self_reported" and _swa is not None and _swa < _STOP_WIDTH_MIN_ATR
    )
    _stop_vol_floor: float | None = None
    _rr_at_vol_floor: float | None = None
    if _rr_unreliable and entry is not None and atr20 is not None:
        _stop_vol_floor = round(entry * (1.0 - _STOP_WIDTH_MIN_ATR * atr20 / 100.0), 4)
        _rr_at_vol_floor = _rr_from_prices(entry, _stop_vol_floor, target)
    rr = _rr_from_prices(entry, stop, target)
    # 🔴 DEC-218 D7(2026-09-04):RR 线(`rr_min_for_window` / `rr_line`)整体退役 —— RR 只印卡面
    #    与兑现腿,不判「达线」。下面只留三价、保本胜率与摩擦份额。
    _win = input_data.realize_window_td
    _friction = _friction_share_of_target(entry, target, _ROUND_TRIP_FRICTION_PCT)
    input_data.rr_computed = rr
    input_data.rr_detail = {
        "entry": entry,
        "entry_basis": entry_basis,
        "stop": stop,
        "stop_basis": stop_basis,
        "self_reported_stop": _self_stop,  # DEC-291 · 自报止损窄于下限时的原值(stop 已是下限价)
        "target": target,
        "target_basis": target_basis,
        # ⭐ B-05 / ISSUE-0823D 修法②:「这笔的 RR 是靠什么撑起来的」必须落库可复盘
        "atr20_pct": atr20,
        "stop_width_in_atr": _swa,
        "rr_unreliable": _rr_unreliable,
        # 诚实值并列(仅在被标 unreliable 时算)· None = 没被标或算不出
        "stop_at_vol_floor": _stop_vol_floor,
        "rr_at_vol_floor": _rr_at_vol_floor,
        # `#237` · 自报目标 vs 独立锚(方向地图 / 档案锚)· None = 自报之外的来源,或无锚可比
        "anchor_ref": _anchor_ref,
        "anchor_ref_basis": _anchor_ref_basis,
        "target_vs_anchor_pct": _target_vs_anchor_pct,
        "realize_window_td": _win,
        "realize_basis": input_data.realize_basis,
        "breakeven_p": _breakeven_p_from_rr(rr),
        # 摩擦**只报不进公式**(2026-08-15 拍板不推翻)· 语义:需要多赚 X% 才回到毛 RR
        "friction_share_of_target_pct": _friction,
    }
    if rr is not None:
        _fr = (
            f" · 摩擦吃掉目标收益 {_friction}%(需多赚这么多才回到毛 RR · 只报不进公式)"
            if _friction is not None
            else ""
        )
        _sw = f" · 止损宽度 {_swa}×ATR20" if _swa is not None else ""
        input_data.advisory_notes.append(
            f"rr_computed advisory(DEC-198 · DEC-218 D7 只上卡面)· "
            f"RR={rr}(入场 {entry}[{entry_basis}] / 止损 {stop}[{stop_basis}] / "
            f"目标 {target}[{target_basis}])· 保本胜率 {_breakeven_p_from_rr(rr)}{_sw}{_fr} "
            f"(系统侧复算对账锚 · 无线无闸 · LLM action 自裁不依赖此)"
        )
        if _rr_unreliable:
            input_data.advisory_notes.append(
                f"🔴 rr_unreliable(ISSUE-0823D 假 RR 陷阱)· 自报止损 {stop} 距入场只有 "
                f"**{_swa}×ATR20**(下限 {_STOP_WIDTH_MIN_ATR})—— 半个日均波幅级别的止损"
                f"**一天正常波动就能打掉**,而 RR 的分母正是它 ⇒ 这个 {rr} **不是真实赔率**。"
                f"诚实对照:止损放到 {_STOP_WIDTH_MIN_ATR}×ATR 处 = {_stop_vol_floor} ⇒ "
                f"RR = {_rr_at_vol_floor}"
                " · 处置:要么把止损放到下限、要么在 verdict 里写明为什么这笔的结构位真的这么近"
            )
    else:
        input_data.advisory_notes.append(
            f"rr_computed advisory(DEC-198)· RR 算不出"
            f"(入场 {entry} / 止损 {stop}[{stop_basis}] / 目标 {target}[{target_basis}] · "
            f"目标≤入场或价缺)· 如实留 None"
        )


#: 追高记账进 `decisions.update_log` 的审计键 · **每次触发一行**(`#770` ③ · 2026-09-28):
#: 行数 = 闸门 20 通电次数 · `rebuttal_len == 0` 的行 = 「无反证追高率」的分子
#: (读方:周会表⑦「通电账」· `query_decision_aggregates.chase_gate {fired_n, no_rebuttal_n}`)
CHASE_AUDIT_KEY = "dec212_chase_gate"


# 🪦 `chase_leg_downgrades`(DEC-212 §1.4 · 追高时把 above / 竞价直入腿改写 advisory)与它的 `_CHASE_AUCTION_WINDOWS`
#    于 2026-10-29 删(规则时效收尾):DEC-298 R-2(2026-10-19)起**腿不因追高降级**,`_gate_chase_advisory` 改必答,
#    生产零调用、只剩两组单测在钉它。追高现在只是必答读数(`chase.must_answer`)—— 别从 git 历史接回写口。


# rule:chase.must_answer
def _gate_chase_advisory(
    input_data: DecisionInput,
    conn: psycopg.Connection,
    *,
    prerank_ref: dict[str, Any] | None = None,
) -> None:
    """⚠️ DEC-212 §1.4 / PLAN 3.8(2026-09-03 · 拍板 DEC-210 E-4)· 追高门 · 🔴 DEC-298 R-2(2026-10-19)改必答

    买入类 ∧ 🔴追高(判法单一真相 `src/db/ignition.py::chase_level` · 主板 `pre5 > +13%` ∨ `pre20 > +32%` ∨ 现价 > 点火日收盘 ×(1+板幅) · 其余板按板幅折算 · DEC-234 C1)⇒
    ① 系统自己的买入建议必带 `disconfirming_evidence`(一句为什么这个位置仍下),**不写拒收**;
       成交事实回报 / 做T 腿 /用户自己报的单只记账不拦;
    ② **腿不因追高降级**(原「above / 竞价直入腿改写 advisory」随 DEC-298 R-2 撤);
    ③ 每次触发都把「追高读数 + 反证字数 `rebuttal_len`」落进 `update_log`(审计键 `dec212_chase_gate` ·
       `#770` ③ 起有反证也记;`rebuttal_len == 0` = 违约)。

    ## 为什么不是否决(DEC-212 §4 已否掉硬拒那个备选 · DEC-298 再撤降腿)

    硬拒违哲学 7(「达标即标强烈买入;未达标如实标 observe 且**必须落预案腿**」)——
    追高 = 必答读数:答得出照常下(腿不降级),答不出改 observe 并写 `observe_resolver`(哪条读数成立就改判),
    观察腿腿型按一致看多形态挂;不是从名单里删掉。位置读数只印、进首笔与止损(DEC-298 · DEC-314 A-3 仓位只按风险预算 ÷ 止损宽度)。

    ## 记账为什么值钱

    「无反证追高率」在此之前**结构上不可计算**(与拍板 #12 那条 advisory 账同源):
    有了 `update_log` 里这一条,周会才念得出追高闸通电账(`query_decision_aggregates.chase_gate` · 只念读数与 n · DEC-226)。

    读失败 savepoint 隔离 · 记账失败只 warning(观测层不得成为新故障源)。
    """
    if input_data.domain != "stocks" or input_data.action not in _BUY_CLASS_ACTIONS:
        return
    code = input_data.stock_code or ""
    if not code:
        return
    try:
        from src.db.ignition import CHASE_HOT, entry_context

        with conn.transaction():
            ctx = entry_context(conn, code, today_cn())
    except Exception as e:  # noqa: BLE001 · 闸读失败**放行**(闸坏不阻塞主链 · 批2 C-3 范式)
        logger.warning(
            f"闸门20 · {code} 追高读数失败 · **放行**(不拦不记账)· {type(e).__name__}: {e!s:.120}"
        )
        return
    if ctx is None:
        return
    level, why = ctx.chase()
    if level != CHASE_HOT:
        return  # 🟡已涨 / ⚪常态 / 判不出 ⇒ 本闸不触发(它只认 🔴 那一档)
    rebuttal = (input_data.disconfirming_evidence or "").strip()
    # 🔴 W4d 回修 F7(主会话裁定 C9):带五行的 desk_entry —— 反证就是第 ⑤ 行(`counter.note` · 形状已核必填)⇒
    #    追高读数照旧记账(`rebuttal_len` 取它的字数),不再另要 `disconfirming_evidence`、不拒、不改 observe
    _five_counter = _desk_five_counter_note(input_data)
    if _five_counter is not None:
        rebuttal = _five_counter
    channel = _chase_channel_exempt(input_data, prerank_ref)
    downgraded: list[dict[str, Any]] = []
    if channel is not None:
        _note_channel_chase(input_data, ctx, level, why, downgraded, rebuttal)
        return
    # 必答只管系统自己的买入建议:成交事实回报(账本永不拒记真实成交)· 做T 腿 ·用户自己报的单 一律不拦
    _system_reco = (
        getattr(input_data, "source", None) == "scheduled_task"
        and getattr(input_data, "decision_class", None) != "execution"
        and not getattr(input_data, "t_isolated", False)
    )
    if not rebuttal and _system_reco and _five_counter is None:
        raise MCPServerError(
            component="mcp/record-decision",
            operation="gate20_chase_must_answer",
            root_cause=(
                f"闸门20(追高 · 必答读数 · DEC-298)· {code} {level}:{' · '.join(why)} —— "
                "价格已离开点火位不是否决,但买入类必须在 `disconfirming_evidence` 写一句为什么这个位置仍下"
                "(谁在里面 · 锁没锁 · 回踩会不会先来 · 带读数);答不出就改 observe 并写 `observe_resolver`"
                "(哪条读数成立就改判),观察腿腿型按一致看多形态挂。腿不会因追高被降级。"
            ),
        )
    note = (
        f"🔴 闸门20(追高 advisory · DEC-212 §1.4)· {code} {level}:{' · '.join(why)}"
        f" —— 账本读数(⚠️缺陷期系统样本 · 只作读数不作规则依据 · DEC-233 Q4):97 笔系统买入里 pre5>+15% 桶 t20 alpha **−16.5% / win 10%**,"
        f"<−5% 桶 +10.1% / win 76%(差 26.6pp > MDE 17.1)。"
        + (
            f"五行买入:第 ⑤ 行反方即反证(`counter.note` {len(rebuttal)} 字 · 不另要 disconfirming_evidence)。"
            if _five_counter is not None
            else f"**买入类 + 追高 ⇒ 必答 `disconfirming_evidence`**(已附 {len(rebuttal)} 字)。"
        )
        + "DEC-298 起腿不因追高降级:读数照印、买不买由庭答。"
    )
    if downgraded:
        note += " 已改写 advisory 的腿:" + " · ".join(
            f"[{d['i']}]{d['why']}({d['tier_before']}→advisory)" for d in downgraded
        )
    logger.warning(f"gate20_chase_advisory · {note}")
    input_data.advisory_notes.append(note)
    # 🔴 记账 = **每次触发都记一行**(`#770` ③ ·用户2026-09-28 拍板),`rebuttal_len` 记本笔反证真实字数:
    #   ⇒ 带本审计键的行数 = 闸门 20「通电」次数;其中 `rebuttal_len == 0` 的行 = 「无反证追高率」的**分子**;
    #     **分母**仍走 PLAN 3.8 那条 `decisions × daily_quotes` 的 pre5 口径(与关账判据同一条 SQL,不另立分母)。
    #   为什么改:原先只记违约(有反证 ⇒ 不写),9 月闸门 20 触发 3 次、3 次都附了反证 ⇒ 本键 0 行,
    #   「通电次数」结构性为 0,周会读到的是「闸没响过」而不是「闸响了、每次都答了反证」。
    #   新旧行同形(键集一字不差):改前的行全是违约行、`rebuttal_len` 恒 0,读方按 `rebuttal_len == 0`
    #   数违约对新旧行都成立,不必分段。
    #   🪦 原「闸通电的另一半证据 = 腿上的 `chase_leg_downgraded`」随腿降级一并撤(DEC-298 R-2 · 降腿函数 2026-10-29 删);
    #     `chase_leg_downgraded` 键名照落(恒空列表 · 读方键集不变),历史行里的非空值是 10-19 之前的降腿记录。
    #   高潮龙头通道的票不走这里(`_note_channel_chase` 另立 `dec253_channel_chase` 键 · 通道单独记分)。
    try:
        entry = {
            "audit": CHASE_AUDIT_KEY,
            "chase": level,
            "reasons": why,
            "pre5_pct": None if ctx.pre5_pct is None else round(ctx.pre5_pct, 2),
            "pre20_pct": None if ctx.pre20_pct is None else round(ctx.pre20_pct, 2),
            "dist_ignition_td": ctx.dist_ignition_td,
            "price_vs_ignition_pct": (
                None if ctx.price_vs_ignition_pct is None else round(ctx.price_vs_ignition_pct, 2)
            ),
            "price_vs_ignition_basis": ctx.price_vs_ignition_basis,
            # 本笔 `disconfirming_evidence` 去空白后的字数(0 = 没附反证 = 违约)· 与
            # `redflag_advisory.rebuttal_len` 同形,读方一套解析吃两种账
            "rebuttal_len": len(rebuttal),
            "chase_leg_downgraded": downgraded,
            "at": now_cn().isoformat(timespec="seconds"),
        }
        input_data.update_log = [*(input_data.update_log or []), entry]
    except Exception as e:  # noqa: BLE001 · 记账失败绝不阻塞主链
        logger.warning(f"闸门20 · 追高记账失败(不阻塞)· {type(e).__name__}: {e!s:.120}")


def _derive_realization(input_data: DecisionInput, conn: psycopg.Connection) -> None:
    """由兑现窗口派生「到期日」(2026-08-29 立 · DEC-218 D5 2026-09-04:轨道显示标签的派生随三轨退役删除).

    到期日缺日历覆盖时走自然日近似,`basis` 如实带出(见 `src.db.trading_days`)。
    """
    win = input_data.realize_window_td
    if win is None:
        return
    start = today_cn()
    deadline, basis = _realize_deadline(conn, start=start, window_td=win)
    input_data.realize_deadline = deadline
    input_data.advisory_notes.append(
        f"兑现到期日 {deadline}(T={win} 交易日 · 口径 {basis})· "
        f"到期未兑现 ⇒ "
        f"**{_DEADLINE_TERMINAL_CN}**(DEC-214 C-4 · 四类同)"
    )


#: 上一次锁定的兑现价 —— 只在**当前持仓周期内**找(周期一换,锁重新开始)。
#: 本周期建仓日 = `COALESCE(cycle_opened_at, first_added_at)`(`first_added_at` 跨周期不变 · 清仓后重开只更新 cycle_opened_at);
#: 无持仓行(首次建仓 / 已清仓)⇒ 无前锁,本笔就是锁。
_SQL_PRIOR_REALIZE_TARGET = """
SELECT d.decision_id::text AS decision_id,
       (d.target_prices->>'realize_target')::numeric AS locked
FROM decisions d
WHERE d.domain = 'stocks'
  AND d.stock_code = %(code)s
  AND COALESCE(d.account_id, 'main') = %(acct)s
  AND d.voided_at IS NULL
  AND d.target_prices->>'realize_target' IS NOT NULL
  AND d.decision_date >= %(since)s
ORDER BY d.decision_date DESC, d.created_at DESC
LIMIT 1
"""


def _chip_anchor_note(input_data: DecisionInput, conn: psycopg.Connection, target: float) -> None:
    """W5 · 买入类落库时把 tushare 筹码 95% 分位 / 加权均价 / 获利盘与 `realize_target` 并排印成 advisory(只印 · 不改锁定值).

    表未建 / 无行 / 读失败 ⇒ 不印(与 `_lock_realize_target` 同一条「闸坏不阻塞主链」纪律);
    这是拍板 7 的(略)读方 —— 让庭看到「目标价落在筹码分布的哪一段」,方向由庭判。
    """
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT to_regclass('public.chip_cost_tushare_daily') AS t")
            r0 = cur.fetchone()
            if not r0 or not r0.get("t"):
                return
            cur.execute(
                "SELECT trade_date, cost_95pct, weight_avg, winner_rate FROM chip_cost_tushare_daily "
                "WHERE code = %(code)s ORDER BY trade_date DESC LIMIT 1",
                {"code": input_data.stock_code},
            )
            row = cur.fetchone()
    except Exception as e:  # noqa: BLE001 · 读数细化失败不阻塞主链
        logger.warning(f"筹码锚 advisory · 读失败跳过 · {type(e).__name__}: {e!s:.100}")
        return
    if not row or row.get("cost_95pct") is None:
        return
    c95 = float(row["cost_95pct"])
    rel = (target / c95 - 1.0) * 100.0 if c95 > 0 else None
    input_data.advisory_notes.append(
        f"筹码锚(W5 · tushare 筹码 @{row['trade_date']} · 只印不改锁定值):95% 分位成本 {c95:.2f} · "
        f"加权均价 {float(row['weight_avg']):.2f} · 获利盘 {float(row['winner_rate']):.1f}%"
        + (
            f" ⇒ realize_target {target:.2f} 在 95% 分位之{'上' if rel > 0 else '下'} {abs(rel):.1f}%"
            if rel is not None
            else ""
        )
        # 2026-11-06 筹码换源后全系统只此一套筹码(原尾巴「与 iFinD 获利盘不是同一模型 · 不互换」随 iFinD 筹码停用撤)
    )


def _lock_realize_target(input_data: DecisionInput, conn: psycopg.Connection) -> None:
    """🔴 DEC-213 §1.2 / PLAN 4.2 · 兑现价**单键锁定** + 上修显式 supersede(2026-09-03).

    ## 治什么(lane-L2 F-02「目标没有稳定主语」)

    `target_prices` 是 freeform jsonb,实测键形态 `base_case` / `target` / `t1`+`t2` /
    `target_base` 五花八门 —— **五个读方各取一个键,三处各一个数**;更要命的是
    到达当晚被研判场上修(某股 120→129→147→165),于是「到目标兑现」永远差一步:
    价格每次追上目标,目标就往上挪一格。

    ## 三件事(顺序不可换)

    1. **锁**:买入类落库时,若没显式给 `realize_target`,按 `_REALIZE_TARGET_FALLBACK_KEYS`
       序派生一个写回载荷 ⇒ 上线后买入行 `target_prices->>'realize_target'` 非空 = 100%
       (关账判据之一)。派生了要留痕(advisory),不静默。
    2. **pending_target**:用户自主买入常常没有自报目标 ⇒ 不硬凑一个数,
       写 `realize_target_state='pending_target'` 交持仓法庭 S1 补建(DEC-213 §1.1)。
       兑现腿此时建不出价格条款,由 4.3 的成交钩子如实标 pending。
    3. **上修闸**:与本周期已锁定值比,超过 {tol:.1%} 容差的**调高**默认拒收;
       传 `realize_target_supersede=True` 显式 supersede 才放行,并在 `update_log`
       记一条 `dec213_realize_target_raise` 事件行 —— **那一行就是一次兑现失败**,
       周会按它统计「目标被追着涨」的次数。下修不拦(缩短兑现距离不是这条病)。

    读失败 → 放行(闸坏不阻塞主链 · 批2 C-3 教训);拒收走 MCPServerError 三字段。
    """
    if input_data.domain != "stocks" or not input_data.stock_code:
        return

    def _pf(v: Any) -> float | None:
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        return f if f > 0 else None

    tp: dict[str, Any] = dict(input_data.target_prices or {})
    new_target = _pf(tp.get(REALIZE_TARGET_KEY))

    # ── ① / ② 买入类:锁定单键(派生留痕)或如实标 pending_target ──
    if new_target is None and input_data.action in _BUY_CLASS_ACTIONS:
        for k in _REALIZE_TARGET_FALLBACK_KEYS:
            v = _pf(tp.get(k))
            if v is not None:
                new_target = v
                tp[REALIZE_TARGET_KEY] = v
                input_data.advisory_notes.append(
                    f"兑现价单键锁定(DEC-213 §1.2):`target_prices.realize_target` = {v}"
                    f"(派生自 `{k}`)· 此后兑现腿 / 度量 / 卡面**只读它**;"
                    f"上修须传 `realize_target_supersede=True`(并记一次兑现失败)"
                )
                break
        if new_target is None:
            tp[REALIZE_TARGET_KEY] = None
            tp["realize_target_state"] = "pending_target"
            input_data.advisory_notes.append(
                "兑现价缺位 ⇒ 标 `pending_target`(DEC-213 §1.1)· "
                "**不硬凑一个数**;出场结构的兑现腿今晚交持仓法庭 S1 补建锚价,"
                "止损腿照落(残仓保护不等目标 · 时间腿已撤 · DEC-314 A-7)"
            )
        input_data.target_prices = tp

    if new_target is None:
        return

    # ── ③ 上修闸:与本周期已锁定值比(拒绝即抛 · 放行返回)──
    _realize_target_raise_gate(input_data, conn, new_target)

    # ── 2026-10-07 G1:兑现价不得 ≤ 入场价(建议侧拒收 · 成交回报只提示 · 成交钩子另有一道)──
    #    放在上修闸之后(与筹码锚同理:闸的取数序列在前,本闸的收盘取数不插队)
    if input_data.action in _BUY_CLASS_ACTIONS:
        _realize_vs_entry_gate(input_data, conn, new_target, tp)

    # ── W5(拍板 7 · DEC-247 · 2026-09-26)· 兑现腿参考锚:tushare 筹码 95% 分位 / 加权均价并排印(**不改 realize_target**)──
    #    放在上修闸**之后**(2026-09-26 全量单测抓到):只有放行的目标才印锚 —— 闸拒绝时决策不落库,锚没有意义;
    #    且锚的两次取数不再插在闸的取数序列前面(test_dec213 的 mock 序列被它吃掉 ⇒ 闸假放行)。
    _chip_anchor_note(input_data, conn, new_target)


def _realize_vs_entry_gate(
    input_data: DecisionInput, conn: psycopg.Connection, new_target: float, tp: dict[str, Any]
) -> None:
    """🔴 2026-10-07 检查优化官 G1(用户拍板)· 买入类的兑现价 ≤ 入场价 ⇒ 建议侧拒收.

    兑现腿 = 「到兑现价卖 50%」;兑现价若不高于入场价,买入次日首扫就卖一半。病源:方向图里「目标 < 甜点」的
    `below_price` 票(10-07 现查 11 只,如 688028 甜点 114.95 / 目标 51.98)被庭抄进决策目标。
    入场价 = 自报 `entry` → `entry_*` 取最高(与 RR 复算同口径)→ 立即买入(`action='buy'`)退最新收盘;
    条件单没自报入场价 ⇒ 判不出,不猜(成交钩子按成交成本再核一次)。成交回报(人已买)只提示不拒收。
    """

    def _pf(v: Any) -> float | None:
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        return f if f > 0 else None

    entry = _pf(tp.get("entry"))
    basis = "entry"
    if entry is None:
        legs = {
            k: f
            for k, v in tp.items()
            if isinstance(k, str) and k.startswith("entry_") and (f := _pf(v)) is not None
        }
        if legs:
            basis = max(legs, key=lambda k: legs[k])
            entry = legs[basis]
    if entry is None and input_data.action == "buy":
        try:
            with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT close FROM daily_quotes WHERE code = %(c)s AND trade_date <= %(d)s "
                    "ORDER BY trade_date DESC LIMIT 1",
                    {"c": input_data.stock_code, "d": today_cn()},
                )
                row = cur.fetchone()
            entry, basis = _pf((row or {}).get("close")), "latest_close"
        except Exception as e:  # noqa: BLE001 · 读失败不反噬写入(成交钩子还有一道)
            logger.warning(
                f"G1 · 最新收盘读取失败 {input_data.stock_code} · {type(e).__name__}: {e!s:.80}"
            )
            return
    if entry is None or new_target > entry:
        return
    if input_data.actually_executed is True:
        input_data.advisory_notes.append(
            f"🔴 兑现价 {new_target} ≤ 入场价 {entry}({basis})—— 成交钩子不会挂兑现腿,今晚持仓法庭 S1 重建兑现锚"
        )
        return
    raise MCPServerError(
        component="mcp/record-decision",
        operation="gate_realize_vs_entry",
        root_cause=(
            f"G1 · {input_data.stock_code} 兑现价 realize_target={new_target} ≤ 入场价 {entry}({basis})—— "
            "兑现腿是「到兑现价卖 50%」,挂在入场价之下 = 买入次日首扫就卖一半。方向图目标若标 below_price(目标已低于现价),"
            "它是研究层的估值读数,不是这一注的兑现价:兑现价按这一注自己的几何给(点火票默认一个板幅),或如实 observe。"
        ),
    )


def _realize_target_raise_gate(
    input_data: DecisionInput, conn: psycopg.Connection, new_target: float
) -> None:
    """DEC-213 §1.2 上修闸(2026-09-26 从 `_lock_realize_target` 抽出 · 判据一字未动):与本周期已锁定值比,
    上修超容差且未传 `realize_target_supersede` ⇒ 抛;放行 ⇒ 返回(读失败 / 无在场周期 / 无锁定值 都放行)。
    """
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                # 🔴 2026-11-16(B 路查出 · C 路改):本周期起点 = `COALESCE(cycle_opened_at, first_added_at)` ——
                #    `first_added_at` 跨周期不变(清仓后再买回不更新 · `holdings.upsert` 只重置 cycle_opened_at),
                #    拿它当起点会把上一周期锁定的兑现价当成本周期的(与 `pending_rulings` 兑现锁同一写法)
                "SELECT COALESCE(cycle_opened_at, first_added_at) AS cycle_start FROM holdings "
                "WHERE code = %(code)s AND account_id = %(acct)s AND closed_at IS NULL LIMIT 1",
                {"code": input_data.stock_code, "acct": input_data.account_id},
            )
            hrow = cur.fetchone()
            if hrow is None or hrow.get("cycle_start") is None:
                return  # 无在场周期 ⇒ 本笔就是第一把锁,没有「上修」可言
            since = hrow["cycle_start"]
            since = since.date() if hasattr(since, "date") else since
            cur.execute(
                _SQL_PRIOR_REALIZE_TARGET,
                {"code": input_data.stock_code, "acct": input_data.account_id, "since": since},
            )
            prow = cur.fetchone()
    except Exception as e:  # noqa: BLE001 · 闸坏不阻塞主链(批2 C-3 教训)
        logger.warning(f"兑现价单键闸 · 读失败放行 · {type(e).__name__}: {e!s:.120}")
        return
    if prow is None or prow.get("locked") is None:
        return
    locked = float(prow["locked"])
    if locked <= 0 or new_target <= locked * (1.0 + REALIZE_TARGET_RAISE_TOL):
        return
    if not input_data.realize_target_supersede:
        raise MCPServerError(
            component="mcp/record-decision",
            operation="realize_target_single_key",
            root_cause=(
                f"兑现价上修被拒(DEC-213 §1.2 单键约定)· {input_data.stock_code} "
                f"本周期已锁定 `realize_target`={locked}(decision {prow['decision_id'][:8]}),"
                f"本笔要改成 {new_target} = 上修 "
                f"{(new_target / locked - 1.0) * 100:.1f}%。"
                f"🔴 **目标到达当晚上修正是要治的病本身**(某股 120→129→147→165:"
                f"价格每次追上目标,目标就往上挪一格 ⇒ 兑现永远差一步)。"
                f"你的出路二选一:① 按已锁定的 {locked} 兑现 50%(action=trim/reduce_30 + "
                f"evidence_tag='target_reached'),残仓再谈新目标;"
                f"② 确要上修 ⇒ 传 `realize_target_supersede=True` 显式 supersede —— "
                f"系统会记一条「兑现价上修」事件行,**那一行按一次兑现失败统计**。"
            ),
        )
    entry = {
        "audit": "dec213_realize_target_raise",
        "code": input_data.stock_code,
        "from": locked,
        "to": new_target,
        "prior_decision_id": prow["decision_id"],
        "raise_pct": round((new_target / locked - 1.0) * 100.0, 2),
        "at": now_cn().isoformat(timespec="seconds"),
    }
    input_data.update_log = [*(input_data.update_log or []), entry]
    input_data.advisory_notes.append(
        f"🔁 **兑现价上修已登记为一次兑现失败**(DEC-213 §1.2):{locked} → {new_target}"
        f"({entry['raise_pct']:+.1f}%)· 事件行 `dec213_realize_target_raise` 已落 update_log"
    )


_RELAY_PEAK_MULT = 3.0
REALIZE_RELAY_AUDIT = "dec255_realize_relay"
_SQL_RELAY_CYCLE = """
SELECT as_of, cycle_seq, entry_vwap, mfe_high
  FROM exit_quality_daily
 WHERE code = %(code)s AND account_id = %(acct)s AND cycle_state = 'open' AND as_of <= %(d)s
 ORDER BY as_of DESC, cycle_seq DESC
 LIMIT 1
"""
_SQL_RELAY_LAST_CLOSE = (
    "SELECT close FROM daily_quotes WHERE code = %(code)s AND trade_date <= %(d)s "
    "ORDER BY trade_date DESC LIMIT 1"
)
_SQL_RELAY_PLAN_LEGS = """
SELECT plan_id::text AS plan_id, legs
  FROM trade_plans
 WHERE code = %(code)s AND origin = %(origin)s AND side = ANY(%(sides)s)
   AND created_at >= %(since)s AND status <> 'vetoed'
 ORDER BY created_at DESC
"""


def relay_leg_price(legs: Any, lo: float, hi: float) -> float | None:
    """预案腿里落在 (lo, hi) 开区间的第一个触发价(纯函数 · 只认数值 `trigger_price`)· 没有 ⇒ None."""
    if isinstance(legs, str):
        try:
            legs = json.loads(legs)
        except (TypeError, ValueError):
            return None
    for leg in legs if isinstance(legs, list) else []:
        if not isinstance(leg, dict):
            continue
        raw = leg.get("trigger_price")
        if raw is None:
            continue
        try:
            px = float(raw)
        except (TypeError, ValueError):
            continue
        if lo < px < hi:
            return px
    return None


def _gate_realize_relay(input_data: DecisionInput, conn: Any) -> None:
    """P2 后半 · 改兑现锚超本周期峰值 3 倍 ⇒ 今夜须已落中继兑现位(判据与边界见上方注释块).

    放行时若确属「需要中继位」,把读数落 `update_log[audit=dec255_realize_relay]`(周会可数「远锚」次数)。
    """
    if (
        input_data.task_id != "daily_council"
        or input_data.domain != "stocks"
        or not input_data.stock_code
    ):
        return
    raw_target = (input_data.target_prices or {}).get(REALIZE_TARGET_KEY)
    if raw_target is None:
        return
    try:
        new_target = float(raw_target)
    except (TypeError, ValueError):
        return
    if not new_target > 0:
        return
    from src.db import hold_terminal as ht

    code, acct = str(input_data.stock_code), str(input_data.account_id or "main")
    cday = court_day(now_cn())
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                # 🔴 2026-11-16(B 路查出 · C 路改):本周期起点 = `COALESCE(cycle_opened_at, first_added_at)` ——
                #    `first_added_at` 跨周期不变(清仓后再买回不更新 · `holdings.upsert` 只重置 cycle_opened_at),
                #    拿它当起点会把上一周期锁定的兑现价当成本周期的(与 `pending_rulings` 兑现锁同一写法)
                "SELECT COALESCE(cycle_opened_at, first_added_at) AS cycle_start FROM holdings "
                "WHERE code = %(code)s AND account_id = %(acct)s AND closed_at IS NULL LIMIT 1",
                {"code": code, "acct": acct},
            )
            hrow = cur.fetchone()
            if hrow is None or hrow.get("cycle_start") is None:
                return  # 无在场周期 ⇒ 这是建仓时的第一把锁,不是「改锚」
            since = hrow["cycle_start"]
            since = since.date() if hasattr(since, "date") else since
            cur.execute(_SQL_PRIOR_REALIZE_TARGET, {"code": code, "acct": acct, "since": since})
            prow = cur.fetchone()
            cur.execute(_SQL_RELAY_CYCLE, {"code": code, "acct": acct, "d": cday})
            cyc = cur.fetchone()
            cur.execute(_SQL_RELAY_LAST_CLOSE, {"code": code, "d": cday})
            lrow = cur.fetchone()
            cur.execute(
                _SQL_RELAY_PLAN_LEGS,
                {
                    "code": code,
                    "origin": ht.MOTION_PLAN_ORIGIN,
                    "sides": list(ht.MOTION_PLAN_SIDES),
                    "since": ht.court_night_start(cday),
                },
            )
            plans = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 读失败只能不核,绝不因此拦段 A
        logger.warning(f"中继兑现位闸 · 读失败不核 · {code} · {type(e).__name__}: {e!s:.120}")
        input_data.advisory_notes.append(
            f"中继兑现位闸(P2 后半)· {code} 读数失败({type(e).__name__})⇒ 本笔不核(缺数不拦)"
        )
        return
    locked = None if prow is None or prow.get("locked") is None else float(prow["locked"])
    if locked is not None and abs(new_target - locked) <= locked * REALIZE_TARGET_RAISE_TOL:
        return  # 锚没动(复述已锁值)⇒ 不是改锚
    entry = None if not cyc or cyc.get("entry_vwap") is None else float(cyc["entry_vwap"])
    peak = None if not cyc or cyc.get("mfe_high") is None else float(cyc["mfe_high"])
    if entry is None or entry <= 0 or peak is None:
        input_data.advisory_notes.append(
            f"中继兑现位闸(P2 后半)· {code} 改锚 → {new_target},但读不到在场周期的 entry_vwap / 峰值"
            f"(exit_quality_daily ≤ {cday})⇒ 本笔不核(缺数不拦)"
        )
        return
    need_pct = (new_target / entry - 1.0) * 100.0
    line = _RELAY_PEAK_MULT * max(peak, 0.0)
    if need_pct <= line:
        return
    last = None if not lrow or lrow.get("close") is None else float(lrow["close"])
    lo = last if last is not None and last < new_target else 0.0
    relay = None
    relay_plan = None
    for p in plans:
        relay = relay_leg_price(p.get("legs"), lo, new_target)
        if relay is not None:
            relay_plan = p.get("plan_id")
            break
    reading = (
        f"新锚 {new_target} = 成本基 {entry:.4g} 的 {need_pct:+.1f}% > {_RELAY_PEAK_MULT:g} × 本周期峰值 "
        f"{peak:+.2f}%(= {line:.1f}%)"
    )
    if relay is None:
        raise MCPServerError(
            component="mcp/record-decision",
            operation="gate_realize_relay",
            root_cause=(
                f"中继兑现位闸(P2 后半 · DEC-255 ·用户2026-09-28 拍板(略))· "
                f"{code} 改锚 {locked if locked is not None else '(本周期首锁)'} → {new_target}:{reading},"
                f"而今夜 {ht.court_night_start(cday):%m-%d %H:%M} 起没有本仓的庭卖出侧预案腿价位落在 "
                f"({lo:g}, {new_target:g}) 之间 ⇒ 本行拒收。二选一:① 先 `record_trade_plan(code='{code}', "
                f"origin='position_court', side='reduce', target_position_pct=<兑现后权重>, legs=[{{leg:'relay_exit', "
                f"trigger_type:'above', trigger_price:<中继价 · 最新收盘 {last if last is not None else '—'} 与新锚之间>, "
                f"action_on_fire:'sell', …}}])` 落中继兑现位,再重落本行(机器只保证它上桌,卖不卖归用户);"
                f"② 不改锚(沿用已锁值)。为什么:锚越挪越远而周期峰值远够不着时,「到目标兑现」永远差一步,"
                f"其间回吐没有任何中途载体接(XXXXXX 换锚 N vs 峰值 N · XXXXXX 回吐 N / 兑现率 N)。"
            ),
        )
    entry_log = {
        "audit": REALIZE_RELAY_AUDIT,
        "code": code,
        "from": locked,
        "to": new_target,
        "entry_vwap": round(entry, 4),
        "need_pct": round(need_pct, 2),
        "peak_pct": round(peak, 2),
        "line_pct": round(line, 2),
        "cycle_as_of": str(cyc.get("as_of")) if cyc else None,
        "last_close": last,
        "relay_price": relay,
        "relay_plan_id": relay_plan,
        "at": now_cn().isoformat(timespec="seconds"),
    }
    input_data.update_log = [*(input_data.update_log or []), entry_log]
    input_data.advisory_notes.append(
        f"中继兑现位已落(P2 后半):{reading} ⇒ 今夜庭预案 {str(relay_plan)[:8]} 的腿 {relay} 作中继兑现位"
    )




#: DEC-316 · 三个拒收回执共用的写法形状(读数与基率分句写 · 括号里的统计注释也算同句 · R3 v2:数字是占位,不给能照抄过门的完整句)
COUNTER_CASE_EXAMPLES = (
    "形状(数字换成这只票自己的):最强反方「本票主力 N 日净流出 X 亿 · 昨日炸板 N 次」或「〔出处〕日期 · 这只票发生了什么(数字)」;"
    "找不到写「已查 query_redflags 与近 7 日公告,未见立案 / 减持 / 解禁」(只认「未见 / 未发现」);"
    "基率要写就单独成句当背景(「同形 T+5 中位 −2.44% n=4,590」那句不算反方),本票读数别和它写进同一句或同一对括号。"
)
SHRINK_CASE_EXAMPLES = (
    "形状(数字换成这只票自己的):缩手反证「本票 N 日主力净流出 X 亿 · 上方 +5% 筹码 X%」或「〔出处〕日期 · 这只票发生了什么(数字)」;"
    "最强加强 `buy_case`「本票首板封单比 1.2 · 20 日买方游资 +1.2 亿」,找不到写「已查 资金流与龙虎榜,未见增量买方」;"
    "白天转正条件写进 `observe_resolver`;基率单独成句当背景,本票读数别和它写进同一句或同一对括号。"
)
SELL_REASON_EXAMPLES = (
    "形状(价位换成这只票自己的):「止损到价 X.XX」「兑现腿 realize_target X.XX 到价」「kill 条款②命中:〈哪一条〉」"
    "「派发确认:本线高度断层 + 亏钱效应两类连续两日」「一致看多失效(absorb 0/5)」「本票主力 3 日净流出 −0.6 亿」;"
    "「减仓」「建议清仓」这类结论句不是读数。"
)


# rule:reading.base_rate_background_only
def _counter_evidence_problems(input_data: DecisionInput) -> list[str]:
    """反向证据门开口时两样东西的格式核(纯函数 · DEC-316):缩手反证要有本票读数 / 硬事实;最强加强证据要写.

    返回缺什么(空 = 齐)。缩手反证不收「已查 X 未见 Y」(没查到不是缩手理由);最强加强证据收(找不到就如实写)。
    """
    out: list[str] = []
    de = (input_data.disconfirming_evidence or "").strip()
    if not de:
        out.append("`disconfirming_evidence`(缩手的最强反方证据 · 具体数据)")
    elif not has_own_or_hard_reading(de):
        from src.core.veto_class import not_fact_hint  # R3 · 惰性 import(新旧混跑安全)

        br = classify_clauses(de)["base_rate"][:2]
        nf = not_fact_hint(de)
        out.append(
            "`disconfirming_evidence` 里要有 ≥1 条确实发生了的硬事实或本票筹码 / 资金 / 价量读数"
            + (
                f"(收到的只有群体基率:{br})"
                if br
                else "(收到的认不出本票读数或硬事实 · 没查到的「未见 …」不算缩手理由)"
            )
            + (f" —— {nf}" if nf else "")
        )
    bc = (input_data.buy_case or "").strip()
    if not bc:
        out.append("`buy_case`(这只票最强的买入理由 · 与你缩手相反的那一侧)")
    elif not (has_own_or_hard_reading(bc) or checked_none_found(bc)):
        from src.core.veto_class import not_fact_hint  # R3 · 惰性 import

        nf = not_fact_hint(bc)
        out.append(
            "`buy_case` 要写本票读数或确实发生了的硬事实(找不到写「已查 X 未见 Y」),群体基率不算"
            + (f" —— {nf}" if nf else "")
        )
    return out


# rule:court.disconfirming_evidence
# rule:reading.base_rate_background_only
def _gate_disconfirming_evidence(
    input_data: DecisionInput, prerank_ref: dict[str, Any] | None = None
) -> None:
    """⚠️ DEC-163 Q2c(2026-07-12 ·用户拍板)· 反向证据门代码闸 · 🔴 DEC-218 D7/D0 换判据(2026-09-04)· 🔴 W1-E E.7 扩段(2026-10-14)

    治「单向对抗审查」病根①:buy 挨 5 道反方 · observe 挨 0 道 —— 反向证据门(DEC-134)
    在 R4 自检表零行 / postflight 零项 / record_decision 零字段,否决有闸门敢买只有口号。
    基线实证:observe 池 7 天胜率 63% > trial 46% · G2 被拦标的 Nα = 最好的判断被制度性关在场外。

    门的语义「**达标却缩手必附反证**」一个字没变;变的是「达标」的判据:
    - DEC-144 M3:`ev_raw>0` → DEC-198:`RR ≥ 轨道线/窗口线` → **DEC-218 D7:RR 不再是任何闸**
      (窗口线 `rr_min_for_window` 撤),⇒ 判据改按 **D0 立场**:庭自己判了
      `cycle_phase = early_markup`(机器 / 自判拉升早段 · DEC-287 E-1 起段位不是闸)却标 observe ⇒ 必传 disconfirming_evidence。
    - 🪦 W1-E E.7(2026-10-14)扩出的「段 ≠ distribute ∧ 当夜预裁行三个机械事实全部达标 ⇒ 必带反证」那一支
      DEC-338 最后一轮清扫删(预裁行只对庭读得到,而庭的观察 / 否已豁免 ⇒ 走不到);`prerank_ref` 形参不再读,
      只为调用方签名不变留着。
    - 🔴 DEC-213 §1.2 / PLAN 4.2:`target_reached` 不施反证(前置守卫 ·
      `test_dec213_target_reached_no_disconfirming_burden` 钉住)。
    - 🔴 **DEC-316(2026-10-29)内容口径**:此前任何一句都放行(「段判不出」「同形 T+5 中位 −2.44% n=4,590」照收)。现在门开口时
      ① `disconfirming_evidence` 要有 ≥1 条硬事实或本票筹码 / 资金 / 价量读数 —— 只有群体基率 ⇒ 拒收(与 DEC-308 ② 读数判断同一把尺 ·
      `veto_class.has_own_or_hard_reading`);② 同时必带 `buy_case`(最强加强证据 · 庭主会话自写 · 取代挑战子代理的「最强加强」)。
      白天转正条件住 `observe_resolver`(闸门 20d' 已必填)。
    """
    if _court_light(input_data):
        return  # DEC-327 A-3:庭的观察 / 否不施
    if input_data.evidence_tag in (
        "target_reached",
        "distribution",
        "t_trade",
        "discretionary",
        "rebalance",
    ):
        return  # 兑现 / 派发段离场是持仓侧的正解,不是缩手;自主操作三值是人的动作(DEC-213 B-3 · DEC-218 D0 · #786)
    if input_data.domain != "stocks" or input_data.action not in ("observe", "reject"):
        return
    if input_data.decision_class == "forecast":
        return  # `#853` ①:猜测行不是「达标却缩手」—— 它本来就不下注(不受 T≤10 / early_markup 约束 · 09-07 拍板)
    phase = input_data.cycle_phase
    if phase == "early_markup":
        missing = _counter_evidence_problems(input_data)
        if not missing:
            return
        raise MCPServerError(
            component="mcp/record-decision",
            operation="gate_disconfirming_evidence",
            root_cause=(
                f"反向证据门(DEC-163 Q2c 语义 · DEC-218 D7/D0 判据 · DEC-316 内容口径)· action='{input_data.action}' 但"
                f"cycle_phase='early_markup'(你自己判定 {input_data.stock_code} 在拉升早段)"
                f"却缩手 · 缺 {' · '.join(missing)} —— 缩手反证只认硬事实与本票日尺度读数,"
                f"同形 / 同类 / 同组的历史统计只作背景(进仓位与止损);最强加强写这只票最强的买入理由;"
                f"对称于『不硬凑买入』:无证据的达标缩手 = 系统性怯懦 · 若证据确实存在请附上重试;"
                f"若你其实该买,请改 action=buy/conditional_buy 并给下注单要素(realize_window_td ≤10 · 默认先验可推翻 · "
                f"realize_basis 四选一 · 三价);若嫌位置高 ⇒ 写出位置读数并按它调首笔与止损(DEC-298),腿型按一致看多形态挂;"
                f"若它其实不在拉升早段,把 cycle_phase 改成如实的段(⛔ 不许为了免反证把段改掉 —— "
                f"段是对主力周期的判断,不是免责开关)。{SHRINK_CASE_EXAMPLES}"
            ),
        )


#: DEC-316 · 段 A 卖出类(全清 / 减仓两套名字都收 · LLM 侧 raw `trim` 与 PG 侧 `reduce_*`)
_COURT_SELL_ACTIONS = frozenset({"sell", "clear", "trim", "reduce_30", "reduce_50"})


# rule:court.counter_case
# rule:reading.base_rate_background_only
def _gate_sell_reason_not_base_rate_only(input_data: DecisionInput) -> None:
    """🔴 DEC-316 · 段 A 卖出理由里要有一条非基率读数(同一原则的卖出侧 · 只核格式).

    施:`task_id='daily_council'` ∧ stocks ∧ action ∈ 卖出类 ∧ 非成交回报 ∧ 非人的动作(`t_trade` / `discretionary` /
    `rebalance` 是用户的操作记账)。`reasons` 里**没有一条非基率读数**(硬事实 · 机械事实〔止损到价 / 兑现腿 / kill 命中 / 派发确认 /
    一致看多失效 / 兑现窗到期〕· 本票筹码 / 资金 / 价量读数 · 本票慢尺度读数〔估值 / 财报〕)⇒ 拒收:基率只作背景(进仓位与止损),结论句与动作词(「减仓」)不是读数。
    与买入侧最强反方同一把尺(`veto_class.base_rate_only` = `has_own_or_hard_reading` 的反面 · 判不出的子句两侧都不算读数)。
    本门只核格式,不替庭判卖得对不对。
    """
    if (
        input_data.domain != "stocks"
        or input_data.task_id != "daily_council"
        or str(input_data.action or "") not in _COURT_SELL_ACTIONS
        or input_data.decision_class in ("execution", "forecast")
        or input_data.evidence_tag in ("t_trade", "discretionary", "rebalance")
    ):
        return
    if not base_rate_only(list(input_data.reasons or [])):
        return
    from src.core.veto_class import not_fact_hint as _not_fact_hint  # R3 · 惰性 import

    raise MCPServerError(
        component="mcp/record-decision",
        operation="gate_sell_reason_not_base_rate_only",
        root_cause=(
            f"DEC-316 · {input_data.stock_code} 裁 {input_data.action}:`reasons` 里没有一条非基率读数"
            f"(基率:{classify_clauses(list(input_data.reasons or []))['base_rate'][:2]})"
            + (
                f"(不算读数的:{_nf})"
                if (_nf := _not_fact_hint(list(input_data.reasons or [])))
                else ""
            )
            + "—— 同形 / 同类 / 同组的历史统计只作背景"
            "(进仓位与止损),不单独构成卖出理由。卖出理由写 kill 条款命中 · 本线线状态(DEC-312 四类)· 本票筹码 / 资金 / 价量读数 · "
            "硬事实(红旗 · 近 7 日公告)· 止损 / 兑现腿到价 中的至少一条;想表达「这类形态历史上多半回落」就把它写成收紧止损 / 减仓幅度的理由,并补本票读数。"
            f"{SELL_REASON_EXAMPLES}"
        ),
    )


# ══════════════════════════════════════════════════════════════════════════
# 0139 · 机械目标权重对账(阶段 2 线B 首项 · pending_work#118 · 下偏闸 DEC-342 已删)
# ══════════════════════════════════════════════════════════════════════════


def _check_dual_bet_conflict(input_data: DecisionInput, conn: psycopg.Connection) -> None:
    """同一标的两笔**口径冲突**的未兑现承诺 —— `pending_work#112` 的机器闸(终于建上).

    ## 它的前身与为什么前身是空的

    DEC-184 让一票在它认领的每条轨各出一行,并写下「**不得两轨同时下注**」——
    而那句话**只存在于卡面文案里,没有任何机器闸**(#112 观察了一个月)。
    DEC-203 三轨解除后,「两轨」这个主语**结构上消失了**(F0 一票一行,轨不再是票的属性),
    但**它要防的风险原样还在**,只是换了主语:

    > 同一只票上挂着两笔**兑现依据不同**的未到期承诺 ⇒
    > `plan_sweep` 的兑现窗到期处置会**同时按两套规则**处置它
    > (`theme_ignition` 说到期就处置,`capital_accumulation` 说到期上庭重审)——
    > **哪天想卖都有理由,哪天想拿也都有理由 = 纪律失效**(与 DEC-173 轨道漂移同构)。

    ## 判据与处置(**不是硬拦**,是强制答一句)

    - 同 basis 再下注 = **加仓同一个承诺** ⇒ 正常,只留一条 advisory 让它可见。
    - **换了 basis** = DEC-203 §3.4 的「改 `realize_basis`」⇒ 按拍板必须
      「**记一次原 basis 失败 + 走新 basis 的入场门槛重审**」。机械层能做的那一半是
      **逼它把话说出来**:缺 `incremental_evidence` ⇒ 拒收(教育性报错带原承诺全要件)。
      🔴 **不设硬拦**:同一只票因为新的催化剂再下一注本来就可能是对的
      (哲学 7「载体不静默 · 买点与卖点同为机会」· DEC-183 刚移除过一批怯懦闸)。
    - 原承诺的成败**不在这里记** —— 它会在自己的 `realize_deadline` 到期时,
      由 `compute_promise_hit_rate` 如实算成命中或未命中。**账本不需要这里补一笔。**
    """
    if input_data.domain != "stocks" or input_data.action not in _BUY_CLASS_ACTIONS:
        return
    if not input_data.stock_code or input_data.t_isolated:
        return  # 做T 腿不产生新承诺(#276④),不参与本判据
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT decision_id, decision_date, realize_basis, realize_window_td, "
                "       realize_deadline "
                "FROM decisions "
                "WHERE domain = 'stocks' AND stock_code = %s AND voided_at IS NULL "
                "  AND action_type IN ('buy', 'conditional_buy') "
                "  AND realize_basis IS NOT NULL AND realize_deadline >= %s "
                "  AND (t_isolated IS NOT TRUE) "
                "ORDER BY decision_date DESC LIMIT 1",
                (input_data.stock_code, today_cn()),
            )
            row = cur.fetchone()
    except Exception as e:  # noqa: BLE001 · 对照查不动不许阻塞决策落库(fail-open + 留痕)
        input_data.advisory_notes.append(
            f"dual_bet_check_failed · 在途承诺查不到(本条无冲突对照)· {type(e).__name__}: {e!s:.100}"
        )
        return
    if row is None:
        return
    # 🔴 行形态防御:本函数是**只读对照**,任何形态意外都不许把决策写不进去
    #    (铁律 26 对偶条款:本模块走 `psycopg.connect` = tuple row factory,
    #     而测试替身的 `fetchone` 千姿百态 —— 一个 advisory 检查不该因此变成阻塞)。
    if not isinstance(row, dict) and (not isinstance(row, (tuple, list)) or len(row) < 5):
        input_data.advisory_notes.append(
            f"dual_bet_check_skipped · 在途承诺对照行形态异常({type(row).__name__})⇒ 本条无冲突对照"
        )
        return
    old_basis = str(row[2] if not isinstance(row, dict) else row["realize_basis"])
    old_win = row[3] if not isinstance(row, dict) else row["realize_window_td"]
    old_dl = row[4] if not isinstance(row, dict) else row["realize_deadline"]
    old_id = str(row[0] if not isinstance(row, dict) else row["decision_id"])
    if old_basis == (input_data.realize_basis or ""):
        input_data.advisory_notes.append(
            f"same_promise_add · {input_data.stock_code} 已有在途承诺"
            f"(basis={old_basis} · T={old_win} · 到期 {old_dl} · #{old_id[:8]})· "
            f"本条 basis 相同 ⇒ 视为**加仓同一个承诺**(不是新承诺)"
        )
        return
    if not input_data.incremental_evidence:
        raise ValueError(
            f"闸门 15 · **同标的两笔口径冲突的未兑现承诺**(#112 机器闸 · DEC-203 §3.4)· "
            f"{input_data.stock_code} 已有在途承诺:basis={old_basis} / T={old_win} / "
            f"到期 {old_dl} / #{old_id[:8]},而本条报的是 basis={input_data.realize_basis}。 "
            f"两个不同的兑现依据挂在同一只票上 ⇒ 兑现窗到期处置会**同时按两套规则**处置它"
            f"({old_basis} → {'到期必办终态' if _deadline_action(old_basis) == 'settle' else '到期判不出'} vs "
            f"{input_data.realize_basis} → "
            f"{'到期必办终态' if _deadline_action(input_data.realize_basis) == 'settle' else '到期判不出'})"
            f" —— 哪天想卖都有理由,哪天想拿也都有理由 = 纪律失效。 "
            f"🔴 DEC-203 §3.4 拍板:改 `realize_basis` = **记一次原 basis 失败 + "
            f"走新 basis 的入场门槛重审**。⇒ 必传 `incremental_evidence` 写明:"
            f"原 basis 为什么不成立了 / 新 basis 的证据是什么。 "
            f"⚠️ **本条不硬拦**:写了就放行(要的是说明,不是服从)。"
        )
    input_data.advisory_notes.append(
        f"basis_changed_on_open_promise · {input_data.stock_code} 原承诺 basis={old_basis}"
        f"(T={old_win} · 到期 {old_dl} · #{old_id[:8]})→ 新 basis="
        f"{input_data.realize_basis} · **记一次原 basis 失败**(DEC-203 §3.4 防「短线套牢改口叫长线」)· "
        f"原承诺的成败仍由 `compute_promise_hit_rate` 在它自己的到期日如实结算"
    )


#: 🔴 集成评审 I-8(2026-11-23):作战台买入只在交易日北京 08:40 ~ 15:00 收(上午场 08:40 开场 · 可为 09:25 竞价下单 · 15:00 收盘)——
#:   原「夜里」按 task_id 判不按钟点 ⇒ 别的会话报 task_id='endgame_plan' 就能在夜里造出 09:25 可成交的买单;卖出侧不加(持仓保护不因时段被拒)
DESK_BUY_WINDOW: tuple[str, str] = ("08:40", "15:00")


def _desk_buy_window_problem(n: Any) -> str | None:
    """作战台买入类指令此刻收不收 ⇒ 不收就返拒收那一句(纯函数 · 时刻由调用方给 · 用例能注入)."""
    from src.core import time_utils as tu

    t = n.astimezone(tu._CN_TZ)
    hm = t.strftime("%H:%M")
    lo, hi = DESK_BUY_WINDOW
    trading = tu.trading_day_or_none(t.date()) is not False
    if trading and lo <= hm <= hi:
        return None
    why = "今天不是交易日" if not trading else f"现在 {hm}"
    return (
        f"闸门 21 · 作战台的买入指令只在交易日北京 {lo} ~ {hi} 收(上午场 {lo} 开场 · 可为 09:25 竞价下单 · {hi} 收盘)"
        f"—— {why} ⇒ 不收;夜里的判断写票卡判断栏(record_card_judgement);卖出不受这道限制"
    )


def _desk_buy_class_problem(m: Any) -> str | None:
    """作战台两场 · 买入类(非做T)· 依据类没写 / 不对 ⇒ 指路那一句(闸门 21 与闸门 1 之前的校验器共用 · 文案只此一份)· 没问题 ⇒ None."""
    if m.task_id not in _INTRADAY_REVIEW_TASKS or m.domain != "stocks":
        return None
    if m.decision_class == "execution" and m.actually_executed is True:
        return None
    if m.action not in _BUY_CLASS_ACTIONS or m.t_isolated:
        return None
    rc = m.reason_class
    if rc in ("offlist_approved", "line_new_first"):
        return None  # 退役那两类的拒收与指路归闸门 21 原处
    if rc == "desk_entry":
        if str(m.basis_kind or "") not in ("discretion", "user_insist"):
            return (
                "闸门 21 · desk_entry 的 basis_kind ∈ {discretion(五行), user_insist(用户坚持)}"
                f"(收到 {m.basis_kind!r})"
            )
        return None
    return (
        f"闸门 21 · 盘中买入指令 action='{m.action}' 必带 reason_class='desk_entry' —— {_desk_buy_playbook_retired()};"
        "用户坚持用 basis_kind='user_insist'"
    )


def _desk_buy_playbook_retired() -> str:
    from src.db.desk_act import PLAYBOOK_BUY_RETIRED_MSG

    return PLAYBOOK_BUY_RETIRED_MSG


#: 集成评审 M2 · 做T 先买腿不成立时的指路(闸门 21 与写口隔离契约同一句)
T_BUY_NOT_A_T = (
    "这不是做T:新开 / 加仓走 desk_entry 五行(reason_class='desk_entry' · basis_kind='discretion')"
)


def _enforce_t_isolation(input_data: DecisionInput, conn: psycopg.Connection) -> None:
    """做T 隔离契约(DEC-203 #276④ ·用户2026-08-29 问出来的真风险)· 三条硬约束.

    ## 病(它防的是一个**不可观测**的污染)

    做T 挂在母单上。如果做T 腿被当成一次普通的买入记账,那么:
    做飞了、3 天平掉 ⇒ 账本上写着「承诺 20 天,3 天就兑现了」——
    **兑现承诺命中率会因此变好看**,而变好看的原因与我们的判断力毫无关系。
    🔴 这个污染的要害是**它在数据上看不出来**:它不表现为「命中率异常」,
    表现为「我们兑现得很快」。⇒ 只能在**写入那一刻**用契约拦住,事后无法归因。

    ## 三条(逐条都是可拒收的硬约束)

    1. `t_isolated=true` ⇒ `t_parent_decision_id` 必填,且该母单**真实存在、未作废、
       是买入侧、且自己带着兑现承诺** —— 否则「做T 豁免」就成了绕开闸门 15 的后门。
    2. `t_isolated=true` ⇒ **不许自带 `realize_window_td` / `realize_basis`**:
       承诺是母单的,做T 不产生新承诺,也不许覆盖旧承诺。
    3. `t_isolated=false` ⇒ **不许填 `t_parent_decision_id`**(半隔离 = 最坏的状态:
       它看起来挂在母单上,统计上却仍算一笔独立承诺)。

    ⚠️ 母单侧的「一个字不改」由**本条不去写母单**天然保证 —— `record_decision` 从不 UPDATE
    既有决策行,做T 腿是**另一行**。本函数只保证这一行自己是干净的。
    """
    if not input_data.t_isolated:
        if input_data.t_parent_decision_id:
            raise ValueError(
                "闸门 15 · 做T 隔离契约:传了 `t_parent_decision_id` 却没有 `t_isolated=true` "
                "⇒ **半隔离状态被拒收**。它看起来挂在母单上,统计上却仍算一笔独立承诺 —— "
                "那比不挂更坏(不可观测)。要么两个都传,要么都不传。"
            )
        return
    if not input_data.t_parent_decision_id:
        raise ValueError(
            "闸门 15 · 做T 隔离契约:`t_isolated=true` 必带 `t_parent_decision_id`(母单 id)· "
            "做T 腿的盈亏要挂回母单单独记账;没有母单指针 = 一笔无主的盈亏,"
            "而它同时**豁免了兑现窗口必填** ⇒ 那就成了绕开闸门 15 的后门。"
        )
    if input_data.realize_window_td is not None or input_data.realize_basis is not None:
        raise ValueError(
            "闸门 15 · 做T 隔离契约:做T 腿**不许自带兑现窗口/兑现依据** "
            f"(收到 realize_window_td={input_data.realize_window_td} / "
            f"realize_basis={input_data.realize_basis})· "
            "承诺是**母单**的,做T 不产生新承诺也不覆盖旧承诺 —— "
            "允许它带,等于允许「做T 一次就把母单的窗口改短一次」。"
        )
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT action_type, realize_window_td, realize_basis, voided_at, stock_code "
                "FROM decisions WHERE decision_id = %s::uuid",
                (input_data.t_parent_decision_id,),
            )
            row = cur.fetchone()
    except Exception as e:  # noqa: BLE001 · id 非法 uuid 等
        raise ValueError(
            f"闸门 15 · 做T 隔离契约:母单 id 查不动 `{input_data.t_parent_decision_id}` · "
            f"{type(e).__name__}: {e!s:.120}"
        ) from e
    if row is None:
        raise ValueError(
            f"闸门 15 · 做T 隔离契约:母单 `{input_data.t_parent_decision_id}` **不存在** · "
            "做T 腿必须挂在一张真实存在的母单上(否则豁免变后门)"
        )
    parent_action = row[0] if not isinstance(row, dict) else row["action_type"]
    parent_win = row[1] if not isinstance(row, dict) else row["realize_window_td"]
    parent_voided = row[3] if not isinstance(row, dict) else row["voided_at"]
    if parent_voided is not None:
        raise ValueError(
            f"闸门 15 · 做T 隔离契约:母单 `{input_data.t_parent_decision_id}` **已作废** · "
            "挂在作废单上的做T 腿在账本上是孤儿"
        )
    if str(parent_action) not in _PG_BUY_SIDE_ACTION_TYPES:
        raise ValueError(
            f"闸门 15 · 做T 隔离契约:母单 action='{parent_action}' 不是买入侧 · "
            "做T 是对**一笔在场的买入承诺**做的,不是对卖出单做的"
        )
    # 🔴 集成评审 M2:做T 先买腿 = 对**这只票的底仓**做T —— 母单必须是同一只票 · 这只票此刻有持仓(未平 · 股数 > 0)
    if getattr(input_data, "action", None) in _BUY_CLASS_ACTIONS:
        parent_code = row[4] if not isinstance(row, dict) else row["stock_code"]
        code = str(getattr(input_data, "stock_code", None) or "")
        if str(parent_code or "") != code:
            raise ValueError(
                f"闸门 15 · {T_BUY_NOT_A_T} · 母单 `{str(input_data.t_parent_decision_id)[:8]}` 是 {parent_code or '—'} 的决策,"
                f"不是本票 {code}(做T 的母单 = 这只票那笔带兑现承诺的买入 · 父 parent_decision_id = 这只票持仓剧本挂的那条夜庭决策)"
            )
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM holdings WHERE code = %s AND closed_at IS NULL AND quantity_shares > 0 LIMIT 1",
                (code,),
            )
            held = cur.fetchone()
        if not held:
            raise ValueError(
                f"闸门 15 · {T_BUY_NOT_A_T} · {code} 此刻没有持仓(未平 · 股数 > 0)—— 做T 只对有底仓的票(作战台规格 §1.3)"
            )
    if parent_win is None:
        # 🔴 母单自己没有承诺 ⇒ 做T 豁免就没有意义(它豁免的是「答不出谁来推」)
        raise ValueError(
            f"闸门 15 · 做T 隔离契约:母单 `{input_data.t_parent_decision_id}` "
            "**自己就没有兑现承诺**(realize_window_td 为空 · DEC-203 上线前的老单)· "
            "⇒ 本条不能靠「挂它」豁免闸门 15。处置:该母单先由裁决庭补一次承诺(重审),"
            "或本条如实按普通买入走(自带兑现窗口与依据)"
        )


def _attach_size_hint(input_data: DecisionInput, conn: psycopg.Connection) -> None:
    """⚠️ 0139(2026-08-16 · 阶段 2 线B 首项)· 把当日机械目标权重贴到决策行(代码层填 · LLM 不传).

    ## 治什么

    `size_hint` 此前**只存在于一个 markdown 文本表里** —— `build_shortlist()` 算完直接渲染,
    PG 无结构化副本。⇒ `daily_council` spec 写着「目标权重以 F0 表该列为准 · 偏离必须写理由」,
    但**没有任何东西能事后核对这句话有没有被执行**:决策行里没有那个对照数。
    真核 2026-07-31~08-14:22 条买入侧决策,**0 条**有机械 hint 对照。

    ## 为什么代码层查而不是让 LLM 传

    让 LLM 传等于让它抄一个数进来 —— 它可以抄成任何支持自己结论的值,对照就不是独立的了。
    同 `ev_computed` / `same_day_seq` 范式。

    ## 为什么不重算而是查落库值

    重算会拿到**裁决时刻**的 p / 敞口 / 轨已占比,而 LLM 看的是 **20:08 build 时**的快照。
    两个数不同 ⇒ 「偏离」失去意义。对账必须对着 LLM 真看见的那个数。

    ⚠️ 全程 try/except:对账列缺失不该让决策写不进去(那是本末倒置)· 失败留 advisory 痕。
    重大变更需用户当场拍板 · 详 docs/decisions/DEC-185-size-hint-on-decision-row-2026-08-16.md
    """
    if input_data.domain != "stocks" or not input_data.stock_code:
        return
    hint_day = court_day()
    try:
        from src.db.shortlist import fetch_size_hint

        # 🔴 DEC-203:对照键从 `holding_horizon`(轨)换成 `realize_window_td`(兑现窗口)——
        #    F0 现在一票一行、三档窗口几何全存 `bands`,而**决定仓位的那个变量是窗口不是轨**。
        row = fetch_size_hint(conn, hint_day, input_data.stock_code, input_data.realize_window_td)
    except Exception as e:  # noqa: BLE001 · 对账列缺失不阻断决策落库
        msg = (
            f"size_hint_lookup_failed · {input_data.stock_code} 庭日 {hint_day} 机械权重查不到 "
            f"(决策照常落库 · 本条无机械对照)· {type(e).__name__}: {e!s:.120}"
        )
        input_data.advisory_notes.append(msg)
        logger.warning(f"record_decision · {msg}")
        return
    if row is None:
        # 🔴 **不猜、不回退到别的日期** —— 查不到就是查不到(该票当日不在 F0 名单里,
        #    或 20:08 build 没跑)。留 None 是可度量的缺位,编一个数是静默造假。
        if input_data.action in _BUY_CLASS_ACTIONS:
            # ⚠️ 回执必须印出**查的是哪一天** —— 不印日期,「表里没这只票」与「查错了一天」
            #    在卡面上长得一模一样(#502 就是这样躺了一个多月)。
            input_data.advisory_notes.append(
                f"no_size_hint · {input_data.stock_code} 不在庭日 {hint_day} 的 F0 入围表"
                f"(或该庭日 20:08 未 build)⇒ 本条买入侧决策无机械权重对照(卡面读数缺 · 不拦)"
            )
        return
    _solo = row.get("solo_size")
    _anchor_kind = "solo_size"
    if _solo is None:
        _solo, _anchor_kind = row["size_hint"], "size_hint_legacy"
    input_data.size_hint = None if _solo is None else float(_solo)
    input_data.sizing_basis = row["sizing_basis"]
    input_data.sizing_binding = row.get("solo_binding") or row["sizing_binding"]
    if _anchor_kind == "size_hint_legacy" and row["size_hint"] is not None:
        input_data.advisory_notes.append(
            "size_hint_anchor_legacy · 该行无 `solo_size`(0201 上线前或该档算不出)⇒ "
            "本条对照锚退回**组合夹取后**的 `size_hint`,它可能已被 track_cap/信封分摊压低 ⇒ "
            "对照偏松(A-06 口径 · 只作卡面读数)"
        )
    # 🔴 「今天装得下多少」不丢 —— 它不再当锚,但必须留在账上,否则庭事后无法解释
    #    「为什么我按独立仓位下了单而信封是满的」(A-04:两个答案必须并排出现)。
    # 🔴 W1-10(2026-09-11 · AUDIT-2026-09-11 N8):对照的「今日可装下」**改读 `headroom_pct(实仓市值占比)`**,
    #    不再读 F0 行的 `size_hint` —— 那一列此前是按日期盐行序逐行扣减一个池的结果
    #    (09-10 包 179/186 行 0.0%),拿它对照 = 把随机行序当「装不下」写进回执(两槽两次撞上)。
    #    池余量对每一行都是同一个数,活口径优先;读不到实仓面才退回 F0 落库值
    #    (现在 = min(solo, 池余量@20:08))并留痕说明用的是哪个。
    _headroom: float | None = None
    _headroom_src = "headroom_pct(active_exposure) 现查"
    try:
        from src.db.holdings import active_exposure as _active_exposure

        # #898(2026-10-13 · DEC-283 R1):池余量含环境档总仓上限,与证据包 F0 / 组合侧四数同一口径
        _gcap: float | None = None
        try:
            from src.core.time_utils import today_cn as _today_cn
            from src.db.env_gear_store import machine_cap_pct as _machine_cap_pct
            from src.db.pool import db_session as _db_session

            with _db_session() as _gc:
                _gcap, _ = _machine_cap_pct(_gc, _today_cn())
        except Exception as e:  # noqa: BLE001 · 档位读不到 ⇒ 只按现金线(留痕)
            logger.warning(
                f"record_decision · portfolio_fit 读环境档失败 · {type(e).__name__}: {e!s:.80}"
            )
        _expo = _active_exposure() or {}
        # 🔴 DEC-332 §5.3(2026-11-11):全系统仓 —— 档位管全部实仓(DEC-287 H-2 来源拆分退役)
        _headroom = _headroom_pct(float(_expo.get("total_pct") or 0.0), _gcap)
        if _gcap is not None:
            _headroom_src += f" · 含环境档上限 {_gcap:.0%}(全部持仓都算 · DEC-332 §5.3)"
    except Exception as e:  # noqa: BLE001 · 读不到实仓面 ⇒ 退回 F0 落库值(留痕说明用的是哪个)
        logger.warning(
            f"record_decision · portfolio_fit 读 active_exposure 失败 · 退回 shortlist_daily.size_hint · "
            f"{type(e).__name__}: {e!s:.100}"
        )
        if row["size_hint"] is not None:
            _headroom = float(row["size_hint"])
            _headroom_src = "shortlist_daily.size_hint(20:08 落库值 · 实仓面现查失败)"
    if (
        _anchor_kind == "solo_size"
        and _headroom is not None
        and input_data.size_hint is not None
        and _headroom < input_data.size_hint - 1e-9
    ):
        input_data.advisory_notes.append(
            f"portfolio_fit_below_solo · 独立仓位 {input_data.size_hint:.2%} vs "
            f"今日可装下 {_headroom:.2%}(池余量 = min(现金线, 环境档上限) − 实仓市值占比 · {_headroom_src} · "
            "每行独立对池,不逐行扣减 · W1-10)· "
            "**这是组合记账事实,不是候选质量结论** —— 按独立仓位下注是对的(拍板 #1 A+B 并出),"
            "同时看证据包 **F0-B 换仓议案**段"
        )
    if input_data.size_hint is not None and input_data.target_position_pct is not None:
        input_data.size_deviation = round(
            float(input_data.target_position_pct) - input_data.size_hint, 6
        )
    # 🔴 对照的是**哪一档窗口**必须看得见,不能静默(DEC-203)。
    #    `band='flat_fallback'` = 窗口缺或该档无数据 ⇒ 退回扁平列(⑦ 后 = 唯一档 T1-10)读数,
    #    那**不是**按庭填的窗口取到的那一档 —— 拿它算出来的偏离只能当参考,不能当账。
    #    (🔴 DEC-218 D7:原「窗口上限档」回退与「T > T_max」advisory 随 RR 线退役删除。)
    if row.get("band") == "flat_fallback":
        input_data.advisory_notes.append(
            f"size_hint_band_fallback · 未按兑现窗口取档(realize_window_td="
            f"{input_data.realize_window_td})⇒ 对照行取的是**扁平列(唯一档 T1-10)**读数 · "
            f"本条 size_deviation 只作参考"
        )


# 🔴 `_gate_line_override`(DEC-214 §1.6 几何线对称门)随 DEC-218 D7 删除(2026-09-04):
#    RR 不再是闸也不是排序键 ⇒ 没有「不达线」这件事可留痕。


def _desk_five_counter_note(input_data: DecisionInput) -> str | None:
    """带五行的 `desk_entry`(basis_kind=discretion)⇒ 第 ⑤ 行反方那一句 · 别的 ⇒ None.

    🔴 W4d 回修二 G6(评审 R1-7):五行形状只要求 `counter.reading` 必填、`note` 不必填 —— 有读数就算答了:
    `note` 有 ⇒ 取它;没有 ⇒ 取执行官另写的 `disconfirming_evidence`(不被空 note 盖掉);都没有 ⇒ 取那条读数本身
    (`key=v@as_of` 一句 · 长度即 `rebuttal_len`,下游不再把它读成 0 =「没答」)。"""
    rc = str(getattr(input_data, "reason_class", None) or "")
    bk = str(getattr(input_data, "basis_kind", None) or "")
    if rc != "desk_entry" or bk != "discretion":
        return None
    raw = getattr(input_data, "basis_readings", None)
    if not isinstance(raw, dict):
        return None
    c = raw.get("counter")
    counter: dict[str, Any] = c if isinstance(c, dict) else {}
    note = str(counter.get("note") or "").strip()
    if note:
        return note
    de = str(getattr(input_data, "disconfirming_evidence", None) or "").strip()
    if de:
        return de
    rd = counter.get("reading")
    if isinstance(rd, dict) and str(rd.get("key") or "").strip():
        return f"{rd.get('key')}={rd.get('v')}@{rd.get('as_of')}"
    return ""


# rule:sizing.no_discount
def _desk_entry_size_note(input_data: DecisionInput) -> None:
    """五行买入:`size_deviation_reason` 没写 ⇒ 用第 ④ 行 `risk.size_note` 填(W4d 回修 F7 · 留痕格 · 没有下偏闸 DEC-342)."""
    if str(getattr(input_data, "size_deviation_reason", None) or "").strip():
        return
    if str(getattr(input_data, "reason_class", None) or "") != "desk_entry":
        return
    raw = getattr(input_data, "basis_readings", None)
    r = raw.get("risk") if isinstance(raw, dict) else None
    risk: dict[str, Any] = r if isinstance(r, dict) else {}
    note = str(risk.get("size_note") or "").strip()
    if note:
        input_data.size_deviation_reason = f"五行第 ④ 行 · {note}"[:SIZE_DEV_REASON_MAX_LEN]


_BREAK_CONFIRM_DAYS = 2

_SQL_GATE19_GUARD = f"""
WITH cyc AS (
    SELECT COALESCE(cycle_opened_at, first_added_at)::date AS since
    FROM holdings WHERE code = %(c)s AND account_id = %(a)s AND closed_at IS NULL
),
court AS (
    SELECT max(t.value) AS v
    FROM trigger_ledger t LEFT JOIN cyc ON true
    WHERE {_court_down_leg_live_pred("%(c)s", "cyc.since")}
      AND (t.effective_from IS NULL OR t.effective_from <= %(d)s::date)
),
guard AS (
    SELECT max(t.value) AS v
    FROM trigger_ledger t LEFT JOIN cyc ON true
    WHERE t.code = %(c)s AND t.armed_by = 'position_guard' AND t.trigger_type = 'below'
      AND t.value IS NOT NULL AND t.status <> 'disarmed'
      AND (cyc.since IS NULL OR t.armed_at >= cyc.since)
      AND (t.effective_from IS NULL OR t.effective_from <= %(d)s::date)
)
SELECT COALESCE(court.v, guard.v) AS guard FROM court, guard
"""

#: 最近 N 根日线的两套收盘 + MA20(**同一次取数**,两个坐标各自自洽 · DEC-212 §1.6)
#: - `close_raw` 原价 ⇒ 与保护位(真实下单价)比;
#: - `close` 前复权 + `ma20` 前复权 ⇒ 保护位缺位时的回落锚,**两边同坐标**才可比。
#: ⚠️ 限窗 120 自然日:MA20 只需 20 根,取全史等于让一道闸去扫三千行。
_SQL_GATE19_CLOSES = """
SELECT trade_date, close_raw, close, ma20, ma20_n FROM (
    SELECT trade_date, close_raw, close,
           avg(close) OVER w AS ma20,
           count(close) OVER w AS ma20_n
    FROM daily_quotes_qfq
    WHERE code = %(c)s AND trade_date >= CURRENT_DATE - INTERVAL '120 days'
    WINDOW w AS (ORDER BY trade_date ROWS BETWEEN 19 PRECEDING AND CURRENT ROW)
) t ORDER BY trade_date DESC LIMIT %(n)s
"""


_SQL_LAST_NIGHT_PHASE = """
SELECT cycle_phase FROM decisions
WHERE stock_code = %s AND domain = 'stocks' AND task_id = 'daily_council'
  AND cycle_phase IS NOT NULL AND voided_at IS NULL
  AND created_at >= now() - interval '2 days'
ORDER BY created_at DESC LIMIT 1
"""


def _gate_cycle_phase_ratchet(input_data: DecisionInput, conn: Any) -> None:
    """闸门 20 单向面(DEC-218 追加拍板 ⑧-2 · 2026-09-05)· 两槽只能把段**升级**到 distribute,不能降回.

    task_id ∈ 两槽 ∧ 昨夜庭(近 2 天最近一条 daily_council)答 `distribute` ∧ 今传其他 ⇒ 拒收。
    要放松只能等今晚段 A。未传 / 传 distribute / 昨夜无记录 ⇒ 放行(段是判断 · 本闸只核方向)。
    """
    if input_data.task_id not in _INTRADAY_REVIEW_TASKS or input_data.domain != "stocks":
        return
    if input_data.cycle_phase in (None, "distribute"):
        return
    with conn.cursor() as cur:
        cur.execute(_SQL_LAST_NIGHT_PHASE, (input_data.stock_code,))
        row = cur.fetchone()
    if row is None:
        return
    prev = row["cycle_phase"] if isinstance(row, dict) else row[0]
    if prev == "distribute":
        raise ValueError(
            f"闸门 20 单向面(DEC-218 ⑧-2 棘轮)· 昨夜裁决庭对 {input_data.stock_code} 已答 "
            f"cycle_phase='distribute',盘中复核槽 task_id='{input_data.task_id}' 不能降回 "
            f"'{input_data.cycle_phase}' —— 翻烧饼只在「放松」方向伤人;要放松只能等今晚段 A。"
        )


_SQL_PRERANK_REF = """
SELECT e
  FROM decisions d, jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
 WHERE d.idempotency_key = %s AND d.source = 'mechanical' AND d.voided_at IS NULL
   AND e->>'audit' = 'dec243_prerank'
 LIMIT 1
"""


_GATE22_GIVEBACK_MULT = 2.0
#: 某庭日该读哪天的 exit_quality:交易日历里 ≤ 庭日的最后一个交易日(日历没覆盖 ⇒ 退「表里 ≤ 庭日的最新 as_of」)
_SQL_GATE22_EXPECTED_AS_OF = (
    "SELECT max(trade_date) AS d FROM trade_calendar WHERE trade_date <= %(d)s AND is_trading_day"
)
_SQL_GATE22_EQ_LATEST_AS_OF = "SELECT max(as_of) AS d FROM exit_quality_daily WHERE as_of <= %(d)s"
#: 在场周期那一行(同一 as_of 下 open 周期只该有一个 · 按 cycle_seq 取最新以防万一)
_SQL_GATE22_EQ_ROW = """
SELECT as_of, cycle_seq, giveback_pct, capture_ratio, mfe_high, measurable
  FROM exit_quality_daily
 WHERE code = %(code)s AND account_id = %(acct)s AND cycle_state = 'open' AND as_of = %(as_of)s
 ORDER BY cycle_seq DESC
 LIMIT 1
"""


def _gate22_machine_reading(conn: Any, code: str, account_id: str, cday: Any) -> dict[str, Any]:
    """P2 · 某庭日的机器读数(**只读 · 缺数 / 读失败一律按未命中** · 返 dict 落 update_log).

    state ∈ ok / missing(该日无在场周期行 · 或日历与表都答不出该读哪天)/ unmeasurable(账本缺口 ⇒ 比率不可信)/
    read_failed。只有 state=ok 才可能 hit=True。
    """
    from src.db.reflections import GIVEBACK_FAILURE_PCT

    line = round(_GATE22_GIVEBACK_MULT * GIVEBACK_FAILURE_PCT, 4)
    out: dict[str, Any] = {
        "hit": False,
        "state": "missing",
        "court_day": str(cday),
        "as_of": None,
        "as_of_basis": None,
        "giveback_pct": None,
        "capture_ratio": None,
        "line": line,
    }
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_GATE22_EXPECTED_AS_OF, {"d": cday})
            r = cur.fetchone()
            as_of, basis = (r or {}).get("d"), "trade_calendar"
            if as_of is None:  # 测试库日历是空表 / 日历没灌到该年 ⇒ 退表内最新(近似 · basis 如实写)
                cur.execute(_SQL_GATE22_EQ_LATEST_AS_OF, {"d": cday})
                r = cur.fetchone()
                as_of, basis = (r or {}).get("d"), "exit_quality_latest"
            if as_of is None:
                return out
            out["as_of"], out["as_of_basis"] = str(as_of), basis
            cur.execute(_SQL_GATE22_EQ_ROW, {"code": code, "acct": account_id, "as_of": as_of})
            row = cur.fetchone()
    except Exception as e:  # noqa: BLE001 · 读数坏了只能当「没命中」,绝不因此拦 hold
        out["state"] = "read_failed"
        out["error"] = f"{type(e).__name__}: {e!s:.80}"
        return out
    if not row:
        return out
    gb, cr = row.get("giveback_pct"), row.get("capture_ratio")
    out["giveback_pct"] = None if gb is None else round(float(gb), 2)
    out["capture_ratio"] = None if cr is None else round(float(cr), 4)
    if not row.get("measurable"):
        out["state"] = "unmeasurable"
        return out
    out["state"] = "ok"
    out["hit"] = bool(
        out["giveback_pct"] is not None
        and out["capture_ratio"] is not None
        and out["giveback_pct"] >= line
        and out["capture_ratio"] < 0
    )
    return out


def _gate_style_headwind(input_data: DecisionInput, conn: Any) -> None:
    """DEC-270 ③(2026-10-04用户拍板(略))· 段 A 持仓行:量能缩量持续 ∧ 所在行业公募超配 ≥1.5×
    ⇒ `cycle_phase_basis` 必含一条 `边际买家:` 开头的读数(答不出写 `边际买家:unknown`),缺则拒收。

    只管 `daily_council` 的持仓裁决(`decision_class='portfolio_action'` 且该码在 open 持仓里);
    判定读不到(无市场行 / 无超配表 / 无行业归属)⇒ 不施(`style_headwind.headwind_for` 内 warning)。
    不是闸动作 —— 它只要求「对着这个问题答一句」,不拦 hold、不逼减仓。
    """
    if (
        input_data.task_id != "daily_council"
        or input_data.domain != "stocks"
        or not input_data.stock_code
        or input_data.decision_class != "portfolio_action"
    ):
        return
    from src.analytics.style_headwind import MARGINAL_BUYER_PREFIX, headwind_for, headwind_line

    # 读数全包在 savepoint 里:任何一条读错只回滚到这里(不让外层写事务停在 INERROR)· 读不到 ⇒ 不施
    try:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM holdings WHERE code = %s AND account_id = %s AND closed_at IS NULL",
                    (input_data.stock_code, input_data.account_id),
                )
                held = cur.fetchone() is not None
            h = headwind_for(conn, str(input_data.stock_code), swallow=False) if held else None
    except Exception as e:  # noqa: BLE001 · 读不到不施
        logger.warning(f"gate_style_headwind · 读数失败不施 · {type(e).__name__}: {e!s:.80}")
        return
    if not h:
        return
    basis = [str(x) for x in (input_data.cycle_phase_basis or [])]
    if any(b.strip().startswith(MARGINAL_BUYER_PREFIX) for b in basis):
        return
    raise MCPServerError(
        component="mcp/record-decision",
        operation="style_headwind_gate",
        root_cause=(
            f"DEC-270 ③ · {input_data.stock_code} 持仓风格逆风必答未答:"
            f"{headwind_line(h)} —— 在 `cycle_phase_basis` 里加一条「{MARGINAL_BUYER_PREFIX}:…」后重报(段位 / 动作不用改)"
        ),
    )


# rule:court.stubborn_grade_tag_only
def _gate_hold_grades_required(input_data: DecisionInput) -> None:
    """🔴 R9(2026-11-12 主会话裁定「补拒收」· 台账 #1186 ②)· 段 A hold 行缺 `stubborn_grade` / `greed_grade` ⇒ 拒收.

    规格与工具说明一直写「必填」而写口默认 None 不拒(`scripts/audit_spec_mechanism_claims` 报的那一条);两档是闸门 22
    (`hold_terminal.hold_hit` · 连续两庭命中 ⇒ 建议议案 · `query_pending_rulings().hold_motion_watch`)的输入,缺了「连续命中」对这只票失效。
    现查(近 30 庭日 · 只读):闸门 22 上线(09-25)后 hold 行 32/32 两档都填 ⇒ 补拒收不会多拒一行历史写法。
    施:`task_id='daily_council'` ∧ stocks ∧ action=hold ∧ 非成交回报 / 非猜测行;只核「填了没有」,档位对不对归庭(枚举外的值照旧由字段校验拒)。
    """
    if (
        input_data.task_id != "daily_council"
        or input_data.domain != "stocks"
        or str(input_data.action or "") != "hold"
        or input_data.decision_class in ("execution", "forecast")
    ):
        return
    missing = [
        k for k in ("stubborn_grade", "greed_grade") if getattr(input_data, k, None) in (None, "")
    ]
    if not missing:
        return
    raise MCPServerError(
        component="mcp/record-decision",
        operation="gate_hold_grades_required",
        root_cause=(
            f"DEC-244 D6 · {input_data.stock_code} 段 A hold 行缺 {' / '.join(missing)}(两档必填 · 闸门 22 的输入)—— "
            "`stubborn_grade`(skill-61 反死扛四档):无死扛 / 轻 / 中 / 重 —— 看论点还在不在、浮亏里是不是在找理由;"
            "`greed_grade`(skill-62 反贪婪四档):轻度贪婪 / 中等贪婪 / 强烈贪婪 / 顶部贪婪 —— 看目标达成度与回吐;"
            "中 / 重 · 强烈 / 顶部 = 命中,连续两庭命中只贴档、回执建议出议案(不强制);`stubborn_score`(0~10)可选。"
        ),
    )


def _gate_hold_terminal(input_data: DecisionInput, conn: Any) -> list[dict[str, Any]] | None:
    """DEC-244 D6(DEC-239 D6 · 2026-09-25)· 段 A hold 行的两条机制,返 update_log 条目(非 hold / 非段 A ⇒ None).

    6.1 **unchanged 机械标记**:昨夜同码庭行段位相同 ∧ 目标权重未降 ∧ kill 预核无 hit / no_data ⇒
        `{"audit": "dec244_unchanged", "unchanged": true}`(观察视图 0269 排除 · 隔夜复述不是新样本 · 原行仍在)。
        能由写口判的不让 LLM 传:段位读昨夜行、kill 读 `mechanical_precheck_daily(kill_evening)`。
    6.2 **闸门 22 · 连续 2 庭命中必出议案**:命中 = LLM 档位(stubborn_grade ∈ {中, 重} ∨ stubborn_score ≥ 5 ∨
        greed_grade ∈ {强烈, 顶部})**∨ 机器读数**(P2 · 2026-09-28:在场周期该庭日 `exit_quality_daily` 行
        giveback_pct ≥ 2×基线 ∧ capture_ratio < 0 · `_gate22_machine_reading`);
        今夜命中 ∧ 昨庭命中(昨庭 LLM 档 ∨ 昨庭日的机器读数)⇒ 查今夜有没有议案载体(`trade_plans(origin='position_court',
        卖出侧)` 今夜新建 或 分歧态 open)。🔴 **2026-10-14用户拍板(略)(W1-E E.1)**:没有载体
        **不再拒收 hold 行** —— 档位照收照落(`update_log` 两条、卡面不变),命中仍进 `query_pending_rulings().hold_motion_watch`
        (昨庭命中名单照印),只在回执 `advisory_notes` 提示「连续两庭命中 · 建议出议案」并把 `motion_missing=true` 留痕。
        读库失败 ⇒ 只 warning、留痕 `motion.kind='unknown'`(读不到不等于没有议案);**机器侧缺数 / 读失败一律按未命中**,
        并在回执 advisory 里说破(缺数不拦)。档位非法值(枚举外)仍由 `DecisionInput` 校验拒收 —— 放宽的是「必出议案」,不是档位本身。
        议案仍归用户拍。
    """
    if (
        input_data.task_id != "daily_council"
        or input_data.domain != "stocks"
        or not input_data.stock_code
    ):
        return None
    if str(input_data.action or "") != "hold":
        return None
    from src.db import hold_terminal as ht

    if input_data.position_before is None:
        hw: float | None = None
        try:
            from src.db import desk_act as _da

            hw = _da.held_weight(
                conn, str(input_data.stock_code), str(input_data.account_id or "main")
            )
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"gate_hold_terminal · 原仓位读取失败(不补)· {input_data.stock_code} · {type(e).__name__}: {e!s:.80}"
            )
        if hw is not None and hw > 0:
            input_data.position_before = round(min(float(hw), 1.0), 4)

    now = now_cn()
    cday = court_day(now)
    night_start = ht.court_night_start(cday)
    code = str(input_data.stock_code)
    prev: dict[str, Any] | None = None
    try:
        prev = ht.read_last_court_row(conn, code, before=night_start)
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"gate_hold_terminal · 昨夜庭行读取失败 · {code} · {type(e).__name__}: {e!s:.80}"
        )
    try:
        kill = ht.read_kill_state(conn, code, cday)
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"gate_hold_terminal · kill 预核读取失败 · {code} · {type(e).__name__}: {e!s:.80}"
        )
        kill = "no_data"
    unchanged = ht.unchanged_verdict(
        prev_row=prev,
        cur_phase=input_data.cycle_phase,
        cur_tp=input_data.target_position_pct,
        kill=kill,
    )
    llm_hit = ht.hold_hit(
        stubborn_grade=input_data.stubborn_grade,
        greed_grade=input_data.greed_grade,
        stubborn_score=input_data.stubborn_score,
    )
    # 🔴 P2(2026-09-28)· 机器命中与 LLM 档位并联 · 缺数 / 读失败 = 未命中(回执说破 · 不拦)
    acct = str(getattr(input_data, "account_id", None) or "main")
    machine = _gate22_machine_reading(conn, code, acct, cday)
    hit = llm_hit or bool(machine.get("hit"))
    prev_streak = ht.prev_hit_streak(prev)
    prev_machine: dict[str, Any] | None = None
    # 昨庭行没记机器读数(改前的旧行 / 昨庭不是 hold 行)⇒ 按「昨庭那一晚的庭日」补读一次机器侧;
    # 新行已把机器读数并进 `hit` / `streak`,信它的记录(当晚读到什么就是什么,不事后改写)。
    if hit and prev_streak == 0 and prev is not None and not _motion_entry_has_machine(prev):
        prev_created = prev.get("created_at")
        if prev_created is not None and getattr(prev_created, "tzinfo", None) is not None:
            prev_machine = _gate22_machine_reading(conn, code, acct, court_day(prev_created))
            if prev_machine.get("hit"):
                if prev_machine.get("as_of") != machine.get("as_of"):
                    prev_streak = 1
                else:  # 两晚读到同一个 as_of = 同一个数据点,不能算「连续两庭」
                    prev_machine["not_counted"] = "same_as_of_as_tonight"
    streak = (prev_streak + 1) if hit else 0
    for tag, m in (("今夜", machine), ("昨庭日", prev_machine)):
        if m is not None and m.get("state") != "ok":
            input_data.advisory_notes.append(
                f"闸门 22 机器读数(P2 · 回吐 ≥ {m.get('line')}% ∧ 兑现率 < 0)· {code} {tag} "
                f"庭日 {m.get('court_day')} 的 exit_quality 读数 state={m.get('state')}"
                f"(as_of={m.get('as_of')})⇒ 机器侧按**未命中**处理(缺数不拦 · 只有你的四档在算)"
            )
    motion: dict[str, Any] | None = None
    if hit and streak >= ht.HOLD_MOTION_STREAK_MIN:
        try:
            motion = ht.motion_tonight(conn, code, since=night_start)
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"gate_hold_terminal · 议案载体读取失败 · {code} · {type(e).__name__}: {e!s:.80}"
            )
            motion = {"kind": "unknown", "error": f"{type(e).__name__}: {e!s:.80}"}
        if motion is None:
            why_machine = (
                f" · 机器读数命中(P2:exit_quality as_of {machine.get('as_of')} 回吐 {machine.get('giveback_pct')}% ≥ "
                f"{machine.get('line')}%〔2×基线〕∧ 兑现率 {machine.get('capture_ratio')} < 0 —— 目标价从没到过,"
                f"反贪婪档不会响,这条由机器补)"
                if machine.get("hit")
                else ""
            )
            input_data.advisory_notes.append(
                f"闸门 22(DEC-244 D6 · 2026-10-14 起只贴档不强制议案 · W1-E E.1)· {code} 连续两庭命中(连击 {streak} · "
                f"stubborn_grade={input_data.stubborn_grade} · greed_grade={input_data.greed_grade} · "
                f"stubborn_score={input_data.stubborn_score}{why_machine}),而今夜 {night_start:%m-%d %H:%M} 起没有本仓的议案载体 ⇒ "
                f"hold 行已收(档位照落 · 明晚 hold_motion_watch 照印)· **建议出议案**:① `record_trade_plan(code='{code}', "
                f"origin='position_court', side='reduce'|'sell', target_position_pct=<目标权重>, …)` 减仓预案(议案归用户拍);"
                f"② `set_holding_divergence(code='{code}', state='open', reason=…)`(你维持、用户不同意 · 或把(略)显式登记成待人拍的分歧)。"
                f"⚠️ 档位是 skill-61 / 62 的读数,不许为了让提示消失把档位改低。"
            )
    at = now.isoformat(timespec="seconds")
    return [
        {"audit": ht.UNCHANGED_AUDIT, **unchanged, "at": at},
        {
            "audit": ht.MOTION_AUDIT,
            # `hit` = 闸门 22 口径的命中(LLM 档 ∨ 机器读数)· 队列 `hold_motion_watch` 与次夜连击都读它
            "hit": hit,
            "streak": streak,
            "llm_hit": llm_hit,
            "machine": machine,
            "prev_machine": prev_machine,
            "stubborn_grade": input_data.stubborn_grade,
            "greed_grade": input_data.greed_grade,
            "stubborn_score": input_data.stubborn_score,
            "motion": motion,
            # W1-E E.1:连续两庭命中而今夜无议案载体(只贴档 · 不拒收)⇒ 留痕给次夜与周会读
            "motion_missing": bool(hit and streak >= ht.HOLD_MOTION_STREAK_MIN and motion is None),
            "at": at,
        },
    ]


def _motion_entry_has_machine(prev_row: dict[str, Any]) -> bool:
    """昨庭行的 `dec244_hold_motion` 条目是否已含机器读数(P2 上线后的新行 ⇒ 它的 hit/streak 已并联机器侧)."""
    from src.db import hold_terminal as ht

    ents = ht.audit_entries(prev_row.get("update_log"), ht.MOTION_AUDIT)
    return bool(ents) and isinstance(ents[-1].get("machine"), dict)


def _prerank_ref_for(input_data: DecisionInput, conn: Any) -> dict[str, Any] | None:
    """DEC-243 D2.1 · 裁决庭的票在当夜「机械预裁榜」上的那一行(读 `court_prerank` 幂等键 · 读不到返 None 不猜).

    只对 `task_id='daily_council'` ∧ stocks ∧ 有 stock_code 的行找;庭日 = `court_day()`(跨午夜仍是开链那晚)。
    返 {rank, in_top_n, machine_phase, machine_phase_why, machine_basis[2], cluster_id, entry_ref}。读失败只 warning。
    """
    if (
        input_data.task_id != "daily_council"
        or input_data.domain != "stocks"
        or not input_data.stock_code
    ):
        return None
    key = f"court_prerank:{court_day().isoformat()}:{input_data.stock_code}"
    try:
        with conn.cursor() as cur:
            cur.execute(_SQL_PRERANK_REF, (key,))
            row = cur.fetchone()
    except Exception as e:  # noqa: BLE001 · 读预裁行失败不反噬裁决写入(少一条机械默认行 · 如实 warning)
        logger.warning(f"dec243 · 预裁行读取失败 {key} · {type(e).__name__}: {e!s:.100}")
        return None
    if not row:
        return None
    ent = row["e"] if isinstance(row, dict) else row[0]
    if not isinstance(ent, dict):
        return None
    return {
        "rank": ent.get("rank"),
        "in_top_n": bool(ent.get("in_top_n")),
        "machine_phase": ent.get("machine_phase"),
        "machine_phase_why": ent.get("machine_phase_why"),
        # DEC-262 C6:第三行 = 博弈读数(身份 / 签名 / 有效换手 / 弱手)· 与前两行一起前置进 basis
        "machine_basis": [str(x)[:200] for x in (ent.get("machine_basis") or [])][:3],
        "cluster_id": ent.get("cluster_id"),
        "game": ent.get("game"),  # DEC-262 C6 · 预裁行上的博弈读数子集(写口 C8 也读它)
        "entry_ref": ent.get("entry_ref"),
        "channel": ent.get("channel"),  # DEC-253 P3 · 高潮龙头通道(追高门豁免读它)
        # 红旗否决码 / 预裁读数 / 上桌来源一并带出(反向证据门按「机械事实」开口的那一支 DEC-338 已删;别的写口门仍读这几格)
        "veto": str(ent.get("veto") or ""),
        "readings": dict(ent.get("readings") or {})
        if isinstance(ent.get("readings"), dict)
        else {},
        "face_sources": [str(x) for x in (ent.get("face_sources") or [])],
    }


# rule:line.to_stock_default
def _gate_prerank_soft_ratchet(input_data: DecisionInput, ref: dict[str, Any] | None) -> None:
    """簇级软棘轮(DEC-239 D2 · DEC-243 D2.1)· 机器段位 ≠ LLM 段位 ⇒ LLM 必带 ≥1 条**新增**读数(`cycle_phase_basis`).

    机器读数是输入不是裁决:同意 = 不必再写;改判 = 至少举一条页上没有的读数(裸改判拒收)。
    机器无段(None · 不在主线页)或 LLM 未答段 ⇒ 不核。**不区分放松 / 收紧**:两个方向都要有依据,
    否则「机器说派发我说吸筹」与「机器说拉升我说派发」在账上都只剩一个结论没有理由。
    """
    if _court_light(input_data):
        return  # DEC-327 A-3:庭的观察 / 否不施
    if not ref or not ref.get("machine_phase") or input_data.cycle_phase is None:
        return
    if input_data.cycle_phase == ref["machine_phase"]:
        return
    if input_data.cycle_phase_basis:
        return
    raise MCPServerError(
        component="mcp/record-decision",
        operation="gate_prerank_soft_ratchet",
        root_cause=(
            f"DEC-243 D2.1 簇级软棘轮 · {input_data.stock_code} 机械预裁段位 = '{ref['machine_phase']}'"
            f"({ref.get('machine_phase_why')}),你答 '{input_data.cycle_phase}' 却没传 `cycle_phase_basis` ——"
            f" 改判必须带 ≥1 条页上没有的新增 D0 硬读数(机械默认行两条已由写口前置:{ref.get('machine_basis')});"
            f" 同意机器读数就把段改回 '{ref['machine_phase']}'。"
        ),
    )


#: 与 `src.fetch.court_prerank.CLIMAX_LEADER_CHANNEL` 同值(MCP 进程不 import fetch 层 · 守卫钉两处相等)
_CLIMAX_LEADER_CHANNEL = "climax_leader"
#: 通道追高豁免的落账键(**不用** `CHASE_AUDIT_KEY`:那个键数的是**非通道**票的追高门通电与无反证率;
#: 通道票豁免了强制反证,混进来会同时灌水「通电次数」与「无反证追高率」· 通道单独记分)
CHANNEL_CHASE_AUDIT_KEY = "dec253_channel_chase"


def _chase_channel_exempt(input_data: DecisionInput, ref: dict[str, Any] | None) -> str | None:
    """DEC-253 P3 · 本笔是否走高潮龙头通道(三条同时成立才豁免 · 缺一照走追高门).

    ① 当夜预裁行 `channel == climax_leader`(主线前 10 簇 · climax · 本票 = 龙头 · 簇未判派发 · 机械判);
    ② 预裁行机械段位 = early_markup;③ 本笔 `cycle_phase` = early_markup(庭同意机器读数)。
    """
    if not ref or ref.get("channel") != _CLIMAX_LEADER_CHANNEL:
        return None
    if ref.get("machine_phase") != "early_markup" or input_data.cycle_phase != "early_markup":
        return None
    return _CLIMAX_LEADER_CHANNEL


def _note_channel_chase(
    input_data: DecisionInput,
    ctx: Any,
    level: str,
    why: list[str],
    downgraded: list[dict[str, Any]],
    rebuttal: str,
) -> None:
    """通道票的追高事实照样记账(另立审计键)+ 卡面说明豁免了什么、没豁免什么."""
    note = (
        f"🔥 高潮龙头通道(DEC-253 P3 · 当前开关见 `court_prerank.CLIMAX_LEADER_CHANNEL_OPEN` · DEC-272 ⑦ 起关闭)· {input_data.stock_code} {level}:{' · '.join(why)}"
        " —— 本笔**豁免**追高门的竞价直入腿降级与强制反证(入场口径 = 次日竞价直入;开盘封涨停扳机自动放弃);"
        "above 腿照降。证据只有 n=13(AUDIT-2026-09-27 §3.3),通道单独记分,n≥30 后 t5 超额中位 ≤0 周会报红提请关闭。"
    )
    if downgraded:
        note += " 已改写 advisory 的腿:" + " · ".join(
            f"[{d['i']}]{d['why']}({d['tier_before']}→advisory)" for d in downgraded
        )
    logger.warning(f"gate20_chase_advisory · {note}")
    input_data.advisory_notes.append(note)
    try:
        entry = {
            "audit": CHANNEL_CHASE_AUDIT_KEY,
            "channel": _CLIMAX_LEADER_CHANNEL,
            "chase": level,
            "reasons": why,
            "pre5_pct": None if ctx.pre5_pct is None else round(ctx.pre5_pct, 2),
            "pre20_pct": None if ctx.pre20_pct is None else round(ctx.pre20_pct, 2),
            "dist_ignition_td": ctx.dist_ignition_td,
            "rebuttal_len": len(rebuttal),
            "chase_leg_downgraded": downgraded,
            "at": now_cn().isoformat(timespec="seconds"),
        }
        input_data.update_log = [*(input_data.update_log or []), entry]
    except Exception as e:  # noqa: BLE001 · 记账失败绝不阻塞主链
        logger.warning(f"闸门20 · 通道追高记账失败(不阻塞)· {type(e).__name__}: {e!s:.120}")


_DISTRIBUTE_SIGNAL_TXT = (
    "`line_state_confirmed` 线状态派发确认(DEC-312:这条线连续两日 ≥2 类成立 —— H 高度断层 · B 广度收缩过半 · "
    "L 亏钱效应〔炸板率 / 跌停〕· M 昨停股今日亏钱〔溢价显著转负 / 大面〕;依据引 ≥2 类本线读数)· 旧值 `leader_break_confirmed` / "
    "`follower_catchup` 同样要 ≥2 类读数 · `leader_break` / `limit_premium_negative` 单独一类、不再接受"
)


#: DEC-312 · 依据里引到的线状态类 —— 按句(。;;· 逗号分句)核,每类要带数并过门槛;否定句(不成立 / 没有 / 未 …)不算。
#:   评审回修(2026-10-28):原整段一条宽正则 ⇒「炸板率仅 21% 不成立」「龙头 603528 跌停」都被数成 L(单点 / 否定句),
#:   而证据包自己印的「昨停溢价 −3.5%(n8 · 全市场 +1.3% · 显著转负)」M 匹配不上(中间约 22 字)。
_CITE_OPEN, _CITE_CLOSE = "(\uff08〔[", ")\uff09〕]"
_CITE_SEPS = "。;\uff1b\n·,\uff0c"
_CITE_NEG_RE = re.compile(r"不成立|未成立|没有|并未|不算|无(高度|广度|亏钱|一类)|未见")
_CITE_H_RE = re.compile(r"高度断层|没人封到|最高\s*\d+\s*板\s*[<\uff1c]\s*昨")
_CITE_B_RE = re.compile(r"广度收缩|收缩过半|腰斩|(封板|涨停|存量)[^。;\uff1b]{0,24}(一半|过半)")
_CITE_BLOW_RE = re.compile(r"炸板率\D{0,6}(\d+(?:\.\d+)?)\s*%")
_CITE_LD_RE = re.compile(r"跌停\D{0,4}(\d+)\s*只")
_CITE_BIGLOSS_RE = re.compile(r"大面\D{0,4}(\d+)\s*只")
_CITE_PREM_RE = re.compile(r"溢价.{0,30}(显著转负|显著为负)")


def _cite_clauses(text: str) -> list[str]:
    """按句切(句号 · 分号 · 换行 · 括号外的「·」与逗号)· 括号里的不切(「溢价 −3.5%(n8 · 全市场 +1.3% · 显著转负)」是一句)."""
    out: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in text:
        if ch in _CITE_OPEN:
            depth += 1
        elif ch in _CITE_CLOSE:
            depth = max(0, depth - 1)
        if ch in _CITE_SEPS and depth == 0:
            out.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    out.append("".join(buf))
    return out


# rule:reading.fact_must_have_happened
def _line_state_classes_cited(basis: list[str]) -> int:
    """依据句里引到了几类线状态读数(纯函数 · DEC-312 · 按句 · 带数过门槛 · 否定句与条件 / 推测句不算 · R3)."""
    from src.core.veto_class import is_hypothetical_reading
    from src.fetch.line_state import LINE_BIG_LOSS_MIN, LINE_BLOWUP_RATE_MIN, LINE_LIMIT_DOWN_MIN

    got: set[str] = set()
    for raw in basis:
        for cl in _cite_clauses(str(raw)):
            if not cl or not cl.strip() or _CITE_NEG_RE.search(cl) or is_hypothetical_reading(cl):
                continue  # R3(2026-11-12):条件 / 推测句(「若明日高度断层」)与否定句一样不算引到
            if _CITE_H_RE.search(cl):
                got.add("H")
            if _CITE_B_RE.search(cl):
                got.add("B")
            m = _CITE_BLOW_RE.search(cl)
            if m and float(m.group(1)) >= LINE_BLOWUP_RATE_MIN * 100:
                got.add("L")
            m = _CITE_LD_RE.search(cl)
            if m and int(m.group(1)) >= LINE_LIMIT_DOWN_MIN:
                got.add("L")
            m = _CITE_BIGLOSS_RE.search(cl)
            if m and int(m.group(1)) >= LINE_BIG_LOSS_MIN:
                got.add("M")
            if _CITE_PREM_RE.search(cl):
                got.add("M")
    return len(got)


# rule:scale.no_upward_label
def _gate_direction_phase_cite(input_data: DecisionInput) -> None:
    """🔴 DEC-313(2026-10-29 ·用户Q7(略))· 票级依据引方向级段位一律拒收(庭对候选票的观察 / 否不施 · DEC-327 A-3)(DEC-253 P2 扩到全部取值).

    施:stocks ∧ 传了 `cycle_phase` ∧ 非成交回报。只核 LLM 传的 `cycle_phase_basis`(机械默认行由写口另行前置 · 不含方向段位)。
    病(设计稿 A8):P2 原只在 `cycle_phase='distribute'` 时滤掉方向级引用,票级 early_markup 引「方向拉升早段」照样写得进 ——
    10-28 夜研判场给人形机器人方向写「拉升早段」,而所属线 #492 已是第 9 天分歧,写的其实是环节刚跟上。
    """
    if _court_light(input_data):
        return  # DEC-327 A-3:庭的观察 / 否不施
    if input_data.domain != "stocks" or input_data.cycle_phase is None:
        return
    if input_data.decision_class == "execution" and input_data.actually_executed is True:
        return
    hits = [
        str(b)
        for b in (input_data.cycle_phase_basis or [])
        if _DIRECTION_PHASE_CITE_RE.search(str(b))
    ]
    if hits:
        raise MCPServerError(
            component="mcp/record-decision",
            operation="gate_direction_phase_cite",
            root_cause=(
                f"DEC-313 · {input_data.stock_code} 的 `cycle_phase_basis` 引了方向级段位:{hits[:2]} —— "
                "段位只在票级,方向一级不判段位(方向答它和市场线的关系)。下级状态不上移、上级状态不下传:"
                "把这条换成本票读数(角色与板 / 距点火 / 主力与身份 / 承接)或本线读数(写明线号与日期,"
                "例「所属线 #492 · 分歧第 9 天 · 10-28」)后重报;段位 / 动作不用改。"
            ),
        )


# rule:phase.line_state
def _gate_distribute_signal(
    input_data: DecisionInput, ref: dict[str, Any] | None
) -> dict[str, Any] | None:
    """🔴 DEC-253 P1 / P2(2026-09-27 ·用户拍板 A)· 票级派发的判据(DEC-312 起 = 本线线状态 ≥2 类 · 方向级段位引用由 `_gate_direction_phase_cite` 先拒 · DEC-313).

    施:stocks ∧ `cycle_phase='distribute'` ∧ 非成交回报(全部任务 · 庭 / 持仓法庭 / 两槽升级同一把尺)。
    - 机器预裁已判派发(`machine_phase='distribute'` · leg guard 同一把尺:DEC-312 线状态连续两日 ≥2 类)⇒ 豁免;
    - 否则必带 `distribute_signal`(`line_state_confirmed` · 旧 `leader_break_confirmed` / `follower_catchup` 照收)∧
      `cycle_phase_basis` 里**不是**方向级段位引用的读数引到 ≥2 类本线线状态(H / B / L / M)。
    病(AUDIT-2026-09-27 §3.2):30 条派发观察里 20 条只靠拥挤读数判出(之后 t5 超额中位 +9.04%);
    09-23/24 庭拿「方向级派发」否掉两只票,那个方向的派发来自一只蹭概念的家居股。
    返落账条目(`dec253_distribute_signal`)或 None。段 ≠ distribute 时 `distribute_signal` 忽略不落账。
    """
    if _court_light(input_data):
        return None  # DEC-327 A-3:庭的观察 / 否不施
    if input_data.domain != "stocks" or input_data.cycle_phase != "distribute":
        input_data.distribute_signal = None
        return None
    if input_data.decision_class == "execution" and input_data.actually_executed is True:
        return None
    machine = (ref or {}).get("machine_phase") == "distribute"
    basis = [str(x) for x in (input_data.cycle_phase_basis or []) if str(x).strip()]
    stock_basis = [b for b in basis if not _DIRECTION_PHASE_CITE_RE.search(b)]
    n_cls: int | None = None
    if not machine:
        sig = input_data.distribute_signal
        if sig in ("leader_break", "limit_premium_negative"):
            raise MCPServerError(
                component="mcp/record-decision",
                operation="gate_distribute_signal",
                root_cause=(
                    f"DEC-312 · {input_data.stock_code} 判 distribute 用了 `{sig}` —— 它只是线状态四类里的**一类**"
                    "(龙头断板 ∈ H 高度 · 昨停溢价转负 = M 溢价),单独不定派发。派发 = 这条线连续两日 ≥2 类成立"
                    "(H 高度断层 · B 广度收缩过半 · L 亏钱效应〔炸板率 / 跌停〕· M 昨停股今日亏钱〔溢价显著转负 / 大面〕);"
                    "答得出 ⇒ 传 `line_state_confirmed` 并在 `cycle_phase_basis` 引 ≥2 类本线读数;答不出 ⇒ 段如实改 unknown / early_markup。"
                ),
            )
        if not sig:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="gate_distribute_signal",
                root_cause=(
                    f"DEC-312 · {input_data.stock_code} 判 distribute 必带 `distribute_signal='line_state_confirmed'` + "
                    "`cycle_phase_basis` 引 ≥2 类本线读数(H 高度断层 · B 广度收缩过半 · L 炸板率 / 大面 / 跌停 · M 昨停股今日亏钱 · 带数字)。"
                    "人气 / 融资 / 户数 / 获利盘这类读数不是线状态四类,不决定段位;答不出 ⇒ 段如实改 early_markup / unknown(必带 unknown_kind)。"
                ),
            )
        n_cls = _line_state_classes_cited(stock_basis)
        # 卖出侧(卖 / 减 / 平)不按引了几类拦:派发标签只让你走得更坚决,拦住一张卖单是反方向的错;
        # 作战台卖单继承的庭判(含 DEC-312 之前按旧口径落的 `leader_break_confirmed`)同理 —— 只留痕
        if n_cls < 2 and input_data.action not in _SELL_CLASS_ACTIONS:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="gate_distribute_signal",
                root_cause=(
                    f"DEC-312 · {input_data.stock_code} 判 distribute(`{sig}`)的依据只引到 {n_cls} 类线读数 —— 派发要这条线 ≥2 类同时成立:"
                    "H「高度断层(今日最高 3 板 < 昨日 5 板)」· B「广度收缩(今日封板 4 家 · 昨日 11 家 · 不到一半)」· L「炸板率 45% / 线内跌停 2 只」"
                    "· M「昨停溢价 −3.5%(n8 · 全市场 +1.3% · 显著转负)/ 昨日涨停今日大面 3 只」(每类要带数并过门槛 · 否定句不算);"
                    + (
                        "依据只引了方向级段位 —— 方向级段位是研究标签,**不作票级依据**。"
                        if basis and not stock_basis
                        else ""
                    )
                ),
            )
    return {
        "audit": "dec253_distribute_signal",
        "signal": input_data.distribute_signal,
        "source": "machine" if machine else "llm",
        "machine_phase_why": (ref or {}).get("machine_phase_why") if machine else None,
        "stock_basis_n": len(stock_basis),
        "line_classes_n": n_cls,  # DEC-312 · 依据引到几类线状态(卖出侧不拦 · 照记)
        "direction_cites_n": len(basis) - len(stock_basis),
        "at": now_cn().isoformat(timespec="seconds"),
    }


def _gate_reduce_structure_break_confirm(
    input_data: DecisionInput, conn: psycopg.Connection
) -> None:
    """⚠️ 闸门 19 · swing 轨 structure_break 减仓的**价格确认腿**(收盘破位连续 2 日)

    🔴 **2026-09-02 改判 · DEC-212 §1.2 / DEC-210 E-2(用户拍板)· supersede 2026-08-10 资金腿版**

    ## 原来是什么、为什么换掉
    2026-08-10 立闸时的判据是**资金腿**:减仓必须伴随「近 2 个交易日 `super_large_net_inflow`
    连续为负」。动机是对的(单日收盘穿越保护位是价格噪声,不足以单独构成 structure_break),
    **但它拿来确认价格噪声的那个量,本身就是价格的同期镜像** ——
    EOD 主力净流入与**当日**涨跌 ρ=0.354、与**次日** ρ=0.0085(L11 F-03)。
    ⇒ 「用镜像去过滤本体等于没过滤」(F-L11-07 四次撞墙表 08-10 那一行)。
    实测后果:判据源 `individual_capital_flow_daily` 近 10 日只覆盖 **237/5,570(4.3%)**
    ⇒ 这道闸 **96% 的时间结构上不可能拦**,而它在账面上看起来是「有人在管」。

    ## 现在是什么(把镜像换成本体)
    同样的窄口、同样的 2 日,只把确认腿换成**价格本体**:
    `action ∈ {trim, reduce_30}` ∧ `evidence_tag='structure_break'`(🔴 DEC-218 D5:原限 swing 轨,三轨退役后对全部持仓票施用)
    → 必须有**连续 2 个交易日收盘破位**:
      · 首选锚 = **保护位**(🔴 `#755` 2026-09-24 起两层:先取**庭裁的 executable 下行腿**价,
        缺才退 `position_guard` 在 `trigger_ledger` 的棘轮地板 · 原价坐标 ⇒ 与 `close_raw` 比);
      · 保护位缺位 ⇒ 回落 **MA20**(前复权 ⇒ 与前复权 `close` 比,两边同坐标)。
    两个锚都在 DEC-212 §1.2 三类合法判据的「价格结构(close / MA20 / 保护位)」里。

    ## 不施的对象(边界一个字没动 + 新增一条)
    ⛔ `thesis_falsified` / `valuation_excess`(本就不是价格噪声驱动的)·
    ⛔ `sell` / `clear`(整体离场永远畅通 = 本闸的逃生口 · sell t1 92.9% / t5 100% / t20 64.3%)·
    ⛔ `core` / `t1`(各有各的尺子)·
    ⛔ 🔴 **`target_reached` 不施**(DEC-210 B-3 · 2026-09-02):到目标位兑现是**兑现**不是破位,
       要求它先跌破保护位 2 日 = 逼着「到了目标价还得等它跌回来才准卖」,正是 L11 F-04
       查到的「卖飞」病的机器侧成因。⚠️ 现判据里 `evidence_tag` 必须 == `structure_break`
       才进闸,`target_reached` 本来就进不来 —— 这里**显式再挡一次**是给将来放宽触发条件
       的人留的护栏(枚举值由 W4-A 加进 `EvidenceTagLiteral`,本闸按字符串引用)。

    ## 拦资格不拦判断(继承批4-A 设计)
    命中时给三条出路,禁出现「放弃/别减了」这类措辞 —— 判断不该丢。
    读失败 / 日线不足 / 两个锚都取不到 → **放行并留痕**(闸坏不阻塞主链 · 批2 C-3 教训;
    且不拿缺数据当拦截理由)。留痕键 `gate19_break_2d` —— 旧键 `gate19_fund_leg` 随判据退役,
    **不留兼容别名**(两个键并存 = 两套判据的豁免混进同一个计数,正是本轮在治的形状)。
    """
    if (
        input_data.domain != "stocks"
        or input_data.action not in _REDUCE_GATED_ACTIONS
        or not input_data.stock_code
    ):
        return
    if input_data.decision_class == "execution" and input_data.actually_executed is True:
        return
    # 🔴 DEC-210 B-3:兑现类永不进本闸(显式挡一次 · 见 docstring「不施的对象」)
    if input_data.evidence_tag == "target_reached":
        return
    # #786 ①:自主操作三值同款不进破位确认(它们不是「结构破坏」的主张)
    if input_data.evidence_tag in ("t_trade", "discretionary", "rebalance"):
        return
    # 🔴 DEC-218 D0(2026-09-04):派发段离场同款 —— 派发不是破位,不施破位确认腿(显式挡一次)
    if input_data.evidence_tag == "distribution":
        return
    # 🔴 DEC-287 D-4(2026-10-13):执行官指令(作战台两场 ∧ reason_class ∈ playbook_clause / reading_shift / line_new_first · offlist_approved 已退役拒收)
    #    只过快核,不进本闸 —— 剧本 sell_plan[i] 与 reading_shift 合法路的卖出由 D-1 写口核依据类,段 C 当晚打分;
    #    本闸是为夜庭减仓议案写的价格确认腿。**豁免不得扩类**(见 `_EXECUTOR_DIRECTIVE_CLASSES` 注释)。
    if _is_executor_directive(input_data):
        return
    if input_data.evidence_tag != "structure_break":
        return
    try:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(
                _SQL_GATE19_GUARD,
                {"c": input_data.stock_code, "a": input_data.account_id, "d": today_cn()},
            )
            grow = cur.fetchall()
            cur.execute(
                _SQL_GATE19_CLOSES,
                {"c": input_data.stock_code, "n": _BREAK_CONFIRM_DAYS},
            )
            rows = cur.fetchall()
    except Exception as e:  # noqa: BLE001 · 闸坏不阻塞主链
        _record_gate_waiver(input_data, "gate19_break_2d", f"读失败 {type(e).__name__}: {e!s:.150}")
        logger.warning(f"闸门19 破位腿 · 读失败放行 · {type(e).__name__}: {e!s:.100}")
        return

    def _f(v: Any) -> float | None:
        try:
            return float(v) if v is not None else None
        except (TypeError, ValueError):
            return None

    def _col(row: Any, i: int, key: str) -> Any:
        return row[i] if isinstance(row, tuple) else row[key]

    guard = _f(_col(grow[0], 0, "guard")) if grow else None
    bars = [
        {
            "raw": _f(_col(r, 1, "close_raw")),
            "qfq": _f(_col(r, 2, "close")),
            "ma20": _f(_col(r, 3, "ma20")),
            "ma20_n": _f(_col(r, 4, "ma20_n")),
        }
        for r in rows or []
    ]
    # 日线不足 = 无法机器核对 ⇒ 放行并留痕(fail-open · 不拿缺数据当拦截理由)
    if len(bars) < _BREAK_CONFIRM_DAYS:
        _record_gate_waiver(
            input_data,
            "gate19_break_2d",
            f"日线仅 {len(bars)} 根(需 {_BREAK_CONFIRM_DAYS})· 数据不足",
        )
        logger.warning(
            f"闸门19 破位腿 · {input_data.stock_code} 日线仅 {len(bars)} 根 · 数据不足放行"
        )
        return

    if guard is not None:
        anchor_kind = "保护位"
        anchor_txt = f"{guard:.4g}"
        closes = [b["raw"] for b in bars]
        broke = [c is not None and c < guard for c in closes]
    else:
        # 回落 MA20(前复权 ⇒ 与前复权收盘同坐标)· MA20 窗口不满 20 根 ⇒ 该根不算数
        anchor_kind = "MA20(保护位缺位 · 前复权)"
        closes = [b["qfq"] for b in bars]
        anchors = [b["ma20"] if (b["ma20_n"] or 0) >= 20 else None for b in bars]
        if all(a is None for a in anchors):
            _record_gate_waiver(
                input_data,
                "gate19_break_2d",
                "保护位缺位且 MA20 不足 20 根 · 两个锚都取不到",
            )
            logger.warning(f"闸门19 破位腿 · {input_data.stock_code} 保护位与 MA20 皆缺 · 放行")
            return
        anchor_txt = "/".join("—" if a is None else f"{a:.4g}" for a in anchors)
        broke = [
            c is not None and a is not None and c < a for c, a in zip(closes, anchors, strict=False)
        ]

    if all(broke):
        return  # 收盘连续 2 日破位 ⇒ 价格本体已确认,放行

    closes_txt = "/".join("—" if c is None else f"{c:.4g}" for c in closes)
    raise MCPServerError(
        component="mcp/record-decision",
        operation="gate_reduce_structure_break_confirm",
        root_cause=(
            f"闸门19 · swing 轨 structure_break 减仓缺**连续 {_BREAK_CONFIRM_DAYS} 日收盘破位**"
            f"(2026-09-02 改判 · DEC-212 §1.2 / DEC-210 E-2用户拍板 · supersede 08-10 资金腿版)· "
            f"{input_data.stock_code} 近 {_BREAK_CONFIRM_DAYS} 日收盘 {closes_txt} vs "
            f"{anchor_kind} {anchor_txt} ⇒ 破位天数不足。"
            f"**单日收盘穿越保护位是价格噪声**,不足以单独构成 structure_break —— "
            f"真表 reduce_30 的 t20 胜率只有 27.5%、reduce_50 只有 34.8%,而 sell 是 64.3%,"
            f"病在修剪不在离场。"
            f"(⚠️ 本闸原判据是「超大单连 2 日净流出」,已因该量与次日涨跌 ρ=0.0085 = 同期镜像"
            f"而退役:用镜像过滤本体等于没过滤,实测 96% 的时间结构上拦不住。)"
            f"你现在三选一:① 真因若是逻辑证伪或估值过热 → 改 `evidence_tag` 为 "
            f"`thesis_falsified` / `valuation_excess`(本闸不管那两格);若真因是**到目标位兑现** "
            f"→ 用 `target_reached`(本闸对它不施)· "
            f"② 若判断是该整体离场 → 走 `sell`/`clear`(**清仓永远不受本闸约束**)· "
            f"③ 结构确实在破但只破了一天 → 改 `action='hold'` 并用 `record_trade_plan` "
            f"把减仓价位武装成触发器(明天再收一根破位它就该执行,判断不丢)。"
            f"⛔ 本闸不接受「就是不放心 / 浮亏太多」——那是闸门14 早就拒过的理由。"
        ),
    )


# ⚠️ DEC-170 U5 钦定(2026-07-25 ·用户拍板"同标的单日叠加冷却门")
# 重大变更需用户当场拍板 · 不允许凭感觉删除
# 详见 docs/decisions/DEC-170-ashare-adaptation-diagnosis-u1-u5-2026-07-25.md + docs/DEC-170-W2-design-2026-07-25.md
#: 夜里场次(决策写口白名单里除作战台两场与用户对话之外的任务)—— 它们的买入类裁决一律不收(DEC-341)
_NIGHT_NO_BUY_TASKS: frozenset[str] = (
    _RECORD_DECISION_WHITELIST - _INTRADAY_REVIEW_TASKS - frozenset({"user_dialogue"})
)


# rule:plan.night_buy_only_panic_leg
# rule:plan.base_map
def _gate_night_no_buy_class(
    input_data: DecisionInput,
    conn: psycopg.Connection,
    decision_class_resolved: str | None = None,
) -> None:
    """DEC-341(2026-11-26 · 整体修复)· **夜里场次一律不收买入类裁决**(原名 `_gate_night_buy_only_panic_leg` · 派工单 R4 与登记表
    执行点一起改名).

    施:stocks ∧ 买入类 ∧ 任务在 `_NIGHT_NO_BUY_TASKS`(裁决庭 · 隔夜哨兵 · 周会)∧ 不是成交事实回报 ⇒ 拒并指路(不论恐慌格成不成立):
    票的论点写票卡判断栏(`record_card_judgement`)· 买入由执行官白天按五行下(`reason_class='desk_entry'`)· 恐慌日的宽基由执行官
    当天尾盘按逆向账买(`book='contra'` · `book_basis={kind:'panic_grid'}` · 规则 `etf.beta_rebound`)—— 夜里那条「恐慌格成立那晚收宽基恐慌腿」退了。
    作战台两场与用户对话不施。
    """
    _ = conn
    if input_data.domain != "stocks" or input_data.action not in _BUY_CLASS_ACTIONS:
        return
    task = str(input_data.task_id or "")
    if task not in _NIGHT_NO_BUY_TASKS:
        return
    if "execution" in (input_data.decision_class, decision_class_resolved):
        return  # 成交事实回报是记账,不是裁决(记账永不拒)
    code = str(input_data.stock_code or "")
    raise MCPServerError(
        component="mcp/record-decision",
        operation="gate_night_buy_only_panic_leg",
        root_cause=(
            f"DEC-341 · 夜里不收买入类裁决:{task} 的 {input_data.action} {code} 拒收 —— 票的论点与硬事实写票卡判断栏"
            "(`record_card_judgement`);买入由执行官白天按五行下(`record_decision` · reason_class='desk_entry');"
            "恐慌日的宽基由执行官当天尾盘按逆向账买(book='contra' · book_basis={kind:'panic_grid'} · etf.beta_rebound),"
            "庭当晚只给已买的恐慌仓补离场剧本"
        ),
    )


def _gate_same_day_repeat_buy(input_data: DecisionInput, conn: psycopg.Connection) -> None:
    """闸门 17(DEC-170 U5 · 2026-07-25)· 同标的单日叠加冷却门 hard gate

    治账本实锤的反身性自我强化:单日同标的叠加买入(富创 7 次 / 某股 4 次 conf10 破位逆势
    叠加 = 周 N 净值首因 / 永太 3 次)· reflections 规则级教训"浮亏永远不是加仓理由"。

    真核规则(北京日界 · voided_at IS NULL · 仅 stocks 买入侧):
    - 当日第 1 次买入侧 → pass · same_day_seq=1
    - 第 2 次及以上 → parent_decision_id 必须 ∈ 当日前次买入侧集合 + incremental_evidence 必填
      (较前次新增了什么事实)· 缺任一 → raise(教育性 · 给出当日前次 id 清单)
    - 第 3 次起 → 追加硬警告(advisory_notes 稳定 token cooldown_seq_N + logger.warning ·
      周报按 same_day_seq>=3 派生计数)· **不拦**(哲学 7 · 警告是威慑与留痕非否决)
    - decision_class='execution'(成交事实回报)→ 豁免 raise(DEC-163 Q2b 精神:记账永不拒)·
      seq 照填照警告
    - 计数 SQL 失败 → fail-open 放行(seq 缺失留痕 · 不阻塞决策写入)
    """
    if input_data.domain != "stocks" or input_data.action not in _BUY_CLASS_ACTIONS:
        return
    if not input_data.stock_code:
        return
    from src.core.time_utils import today_cn

    try:
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(
                # ⚠️ 分账户计数(DEC-150 账户隔离精神 · 收尾自查 2026-07-25 补):打板 sleeve
                # (intraday_catalyst)与主仓各算各的当日叠加 · 跨账户同 code 不互相咬
                "SELECT decision_id, task_id FROM decisions "
                "WHERE stock_code = %s AND domain = 'stocks' "
                "AND account_id = %s "
                "AND action_type = ANY(%s::action_type_enum[]) "
                "AND (created_at AT TIME ZONE 'Asia/Shanghai')::date = %s "
                "AND voided_at IS NULL ORDER BY created_at",
                (
                    input_data.stock_code,
                    input_data.account_id,
                    list(_PG_BUY_SIDE_ACTION_TYPES),
                    today_cn(),
                ),
            )
            _rows = cur.fetchall()
            prior = [str(r[0] if not isinstance(r, dict) else r["decision_id"]) for r in _rows]
            prior_tasks = [str(r[1] if not isinstance(r, dict) else r["task_id"]) for r in _rows]
    except psycopg.Error as e:
        logger.warning(
            f"闸门 17 · 当日买入侧计数查询失败(savepoint 已回滚 · fail-open 放行 · seq 缺失)· "
            f"{type(e).__name__}: {e!s:.120}"
        )
        return
    seq = len(prior) + 1
    input_data.same_day_seq = seq
    if seq == 1:
        return
    if input_data.decision_class == "execution":
        note = f"cooldown_seq_{seq} · execution 成交回报豁免闸门 17(计数不拦 · DEC-163 Q2b)"
        input_data.advisory_notes.append(note)
        if seq >= 3:
            logger.warning(f"record_decision · {note} · code={input_data.stock_code}")
        return
    if input_data.reason_class == "desk_entry":
        # 🔴 DEC-338:执行官买入不挂父决策 ⇒ 只数他自己今天对这只的买入指令(夜里庭对这只的裁决不是买单 · 不算一次);
        #    同日第 2 张起照旧要 incremental_evidence(较前一张新增了什么事实)—— 冷却门的本意不变,只是不再要求挂父
        own = [d for d, t in zip(prior, prior_tasks, strict=False) if t in _INTRADAY_REVIEW_TASKS]
        input_data.same_day_seq = len(own) + 1
        if not own:
            return
        if not (input_data.incremental_evidence or "").strip():
            raise MCPServerError(
                component="mcp/record-decision",
                operation="gate_same_day_repeat_buy",
                root_cause=(
                    f"闸门 17(DEC-170 U5 冷却门)· {input_data.stock_code} 今天第 {len(own) + 1} 张买入指令"
                    f"(前几张:{[x[:8] for x in own[-3:]]})⇒ incremental_evidence 必填:较前一张**新增**了什么事实"
                    "(新价格结构 / 新资金证据 / 新公告 · 不是复述原论点 · desk_entry 不挂父决策)"
                ),
            )
        return
    parent = str(input_data.parent_decision_id) if input_data.parent_decision_id else None
    if (
        input_data.reason_class == "playbook_clause"
        and parent is not None
        and set(prior) == {parent}
    ):
        # 合入前复核 P1-6:执行官按剧本执行夜里那条裁决(K6 · 父 = 当日落库的庭决策)不是「同日重复下单」——
        #   庭决策在 00:00 后落库(北京同一自然日)时,执行官首条指令会被算成第 2 次;条款 + 读数已写进 reasons。
        #   🔴 复验 A:只豁免**首条**(当日 prior 只有父裁决本身)· 执行官对同票的第 2 条起照旧要 incremental_evidence
        input_data.advisory_notes.append(
            f"cooldown_seq_{seq} · 执行官按剧本执行父裁决 {parent[:8]}(DEC-283 K6 · 闸门 17 不当重复下单)"
        )
        return
    if parent not in prior or not (input_data.incremental_evidence or "").strip():
        raise MCPServerError(
            component="mcp/record-decision",
            operation="gate_same_day_repeat_buy",
            root_cause=(
                f"闸门 17(DEC-170 U5 冷却门)· {input_data.stock_code} 当日第 {seq} 次买入侧决策 · "
                f"必须同时:① parent_decision_id 指向当日前次买入侧决策(当日前次 id:{prior[-3:]})"
                f"② incremental_evidence 必填(较前次**新增**了什么事实——新价格结构/新资金证据/"
                f"新公告催化 · 不是复述原论点 · '浮亏 X%'不是理由)· "
                f"治单日叠加反身性自我强化(富创 7 次/某股 4 次 conf10 破位逆势叠加 = 周 N 首因 · "
                f"reflections da605b71)· 若无增量证据 · 正解 = 维持前次决策不再重复下单"
            ),
        )
    note = (
        f"cooldown_seq_{seq} · 同标的当日第 {seq} 次买入侧(闸门 17 · 已引前次+增量证据放行"
        + (" · **硬警告:反身性自我强化风险 · 周报计数**" if seq >= 3 else "")
        + ")"
    )
    input_data.advisory_notes.append(note)
    if seq >= 3:
        logger.warning(f"record_decision · {note} · code={input_data.stock_code}")




# ⚠️ DEC-150 钦定(2026-06-24)· 打板 sleeve 账户隔离 hard gate(Step G 审计 HIGH 治本)
# 重大变更需用户当场拍板 · 详 docs/decisions/DEC-150-*.md
# v6-C B1(2026-08-27):原不变式①「纯打板任务(r1/r2/r3)必落 sleeve 账户」已删——三个
#   打板 task_id 随 DEC-183 打板 sleeve 退役并移出闸门 10 白名单,写入本身进不来,①成死分支
#   (同 lhb_eod_decode 移除先例)。②③ 保留:账户串仓防御与 candidate_source 历史枚举仍活。
#
# 🔴 **本常量已不再是任何 sizing 输入**(2026-09-03 · PLAN 6.10 · DEC-215 §1.5):
#   同批删掉的那个 sleeve t1 上限常量(0.50)与闸门 15 的 sleeve 分支曾用它分流**仓位上限**;
#   现在它**只**供下面的闸门 16 判账户串仓。⇒ 在闸门 15 / 信封 / 仓位那条路上看到它 = 有人加回来了。
#
# 🔴 **为什么 PLAN 6.10 写「三处删」而这一处没删**(W6-B 2026-09-03 · 按铁律 46.2 ② 先 grep 后动手):
#   删它就等于删掉闸门 16 —— 那是一道 fail-closed 的**账户串仓防御**,不在仓位计算路径上,
#   与另外两处不是同一性质;连带 4 个用例(`test_dec150_calibration_account_isolation.py`)
#   与三份 spec,且上面第 2 行自带「重大变更需用户当场拍板」而 PLAN 没有一行写要撤闸门 16。
#   ⇒ C 轮总控 2026-09-03 裁定**保留**,只改注释。
#   ⚠️ 连带发现(已交总控登记):`candidate_pool` 里 `source='intraday_catalyst'` 仍有 **3 行**
#   未 removed(002212 / 002580 / 605179)。sleeve 退役后这 3 只若被裁决买入且 LLM 照候选池
#   填了 `candidate_source='intraday_catalyst'`,唯一合法目的地只能是 `main` ⇒ **不变式② 会
#   拒掉一笔合法买入**。方向 fail-closed(不串仓)但代价是**漏一笔**,按哲学 7「载体不静默 · 买点与卖点同为机会」
#   漏一笔买点同样是错。清理那 3 行是生产数据面,归总控 /用户,不在本工单。
_INTRADAY_SLEEVE_ACCOUNT = "intraday_catalyst"


def _validate_intraday_catalyst_account(input_data: DecisionInput) -> None:
    """闸门 16 · **打板线已退役 ⇒ 本闸从「隔离」改判为「封口」**(2026-09-03用户拍板).

    ## 原来守什么(DEC-150 · 2026-06-24)

    打板走独立 100 万 sleeve,与主仓分账。两条不变式把「打板 ⇔ 打板账户」从 LLM 自律
    升级成代码 hard gate,治的是「漏传 `account_id` 默认 `main` ⇒ 打板 t1 串进主仓
    `by_horizon['t1']` / `winrate_strata` 污染校准胜率」:
    ② `candidate_source='intraday_catalyst'` 必落同名账户 ·
    ③ ~~该账户的买入类 `holding_horizon` 必为 `t1`~~(三轨随 DEC-218 D5 退役)。

    ## 为什么改判(**不是删,是换掉它守的那件事**)

    🔴 **用户2026-09-03 当场拍板:打板(盘中催化)这条线不做了。**
    现查:sleeve 账户 `cash=0.00` · 零持仓 · **2026-07-31 后零决策**;三个打板 task
    早已随 `DEC-183` 移出闸门 10 白名单(写入进不来)。

    ⇒ 两条旧不变式在「账户已退役」之后**方向反了**:
    - ② 要求「必落同名账户」,而**不会再有人往那个账户下单** ⇒ 它的真实效果是
      **一律拒收**这一类买入。而 `_resolve_candidate_source` 会**自动**从候选池回填这个来源
      ⇒ 只要候选池里有一行旧的打板候选,一笔合法买入就会被拒。
      (2026-09-03 已清那 3 行 —— 那是拆引信,本闸改判才是拆雷。)
      **方向 fail-closed 不假,但代价是漏一笔**,而哲学 7 写着「载体不静默 · 买点与卖点同为机会」。
    - ③ 是 ② 的下游,同样失去对象。

    ## 现在守什么(**一条不变式,方向相反**)

    **④ 已退役账户不接受新决策**:`account_id='intraday_catalyst'` ⇒ 拒。
    - 语义从「打板的必须进打板账户」翻成「**没有打板了,别往那个账户写**」;
    - 仍是 fail-closed,仍在同一个位置,**历史行一行不动**(`accounts` 行保留 —— 6 张表有 FK);
    - 「把 sleeve 排除出主仓度量」的那一整套口径(`winrate_strata` / `intel_jobs` 分账校准 /
      `holdings_read.exclude_sources`)**全部保留** —— 历史数据还在,排除仍然是对的。

    ⚠️ **`candidate_source='intraday_catalyst'` 这个枚举值不删**:历史 `decisions` 与
    `candidate_pool` 引用它,删它要动五层对齐 + migration,而它**已不再触发任何拒收**。
    ⚠️ **catalyst feed 通道不动** —— 它的消费者早已换成 `t1_fast_lane` 的新闻侧点火源,
    与打板 sleeve 无关(详见 `trigger_scan_job._catalyst_feed_enabled` 那段)。
    """
    sleeve = _INTRADAY_SLEEVE_ACCOUNT
    if input_data.account_id == sleeve:
        raise MCPServerError(
            component="mcp/record-decision",
            operation="intraday_account_gate",
            root_cause=(
                f"闸门16 · **打板 sleeve 已退役**(DEC-183 ·用户2026-09-03 拍板(略))"
                f"· account_id='{sleeve}' 不再接受新决策(现查:cash=0 · 零持仓 · 2026-07-31 后零决策)。 "
                f"⇒ 落 account_id='main'。"
                f"⚠️ 历史行与分账度量口径**全部保留**,只是不再往这个账户写新的。"
            ),
        )


def _resolve_candidate_source(input_data: DecisionInput, conn: psycopg.Connection) -> str | None:
    """LLM 没传 `candidate_source` 时,从 `candidate_pool` 回填(ISSUE-0815P · 2026-08-16).

    ## 病:v4 切换日之后这条血缘断了

    空值率按周真核 @2026-08-16:
        07-13 周 11.8% · 07-20 周 7.4% · **07-27 周 10.0%**
        → **08-03 周 71.8% · 08-10 周 84.1%**
    断点正好在 **v4 切换日 2026-07-31**:新链任务(`daily_council` 等)`task_id` 100% 填,
    `candidate_source` 一条不填。而 `source_contest` 与
    `query_winrate_strata(stratum_dim='candidate_source')` 全靠它归源
    ⇒ **重构后的决策将永久拿不到源竞赛反馈**。

    ## 为什么在代码层补,而不是往 spec 里加一条「记得填」

    源信息**本来就在库里**(`candidate_pool.source`),LLM 传它只是在转录一个系统已知的事实。
    往 spec 加规则靠自觉(机器算比 LLM 记可靠 · 铁律 36.1)—— 上一次靠自觉的结果就是
    切换日之后 84% 不填。⇒ 与 `entry_stage_at_decision` / `link_role_at_decision` 同款范式:
    **代码层读、非 LLM 传**。

    🔴 **只在 LLM 没传时才回填,传了以它为准** —— 它可能知道一些池子里没有的东西
    (例如 ad-hoc 对话里用户自己点的票),覆盖它就是拿系统的猜测压掉人的输入。
    ⚠️ 读失败不阻塞决策写入(血缘是学习闭环辅助,不是闸门)· savepoint 隔离同上。
    """
    if input_data.candidate_source is not None:
        return input_data.candidate_source
    if input_data.domain != "stocks" or not input_data.stock_code:
        return None
    try:
        # 🔴 cursor 级 `row_factory=dict_row`(铁律 26 对偶条款 · 2026-08-16 验证时当场踩到):
        #   本函数会被**两种 row factory** 消费 —— MCP 走 `psycopg.connect` 直连(tuple),
        #   而 `db_session` 池默认 dict_row。用**位置索引**取值在后者上直接 KeyError。
        #   ⚠️ 本段刻意不写出那个索引表达式的字面形态:守卫钉的就是它
        #   (铁律 38④ · 本轮第四次踩「注释复述旧代码把守卫自己打红」)。
        #   ⚠️ 同文件的 `_read_entry_stage_snapshot` 曾登记为同型隐患(只因当时只跑在 tuple 侧
        #   才没发作)—— **2026-08-17 已同样收口**,两处不再有口径差。
        #   收在 cursor 上,两端都对,且不依赖调用方怎么建连接。
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT source FROM candidate_pool "
                "WHERE code = %s AND removed_at IS NULL "
                "ORDER BY added_at DESC LIMIT 1",
                (input_data.stock_code,),
            )
            row = cur.fetchone()
        if row is not None and row.get("source") is not None:
            return str(row["source"])
    except psycopg.Error as e:
        logger.warning(
            f"candidate_source 回填失败(savepoint 已回滚 · 不阻塞决策写入)· "
            f"{type(e).__name__}: {e!s:.120}"
        )
    # ⭐ 2026-08-29(`pending_work#280` 血缘治本 · 末位兜底):池里也没有 ⇒ 看**是谁在记这笔**。
    #
    # 现查近 60 天 21 条 NULL 里 **14 条来自 `user_dialogue`** —— 而 MCP description 早就写着
    # 「Cowork user_dialogue 源建议传 'user_self'」,**只是没人执行**(靠自觉的第二次失败,
    # 与本函数头注记录的第一次同型)。ad-hoc 对话里用户自己点的票,源就是他本人,
    # 这不是猜,是**任务身份本身携带的事实**。
    #
    # 🔴 **只对 `user_dialogue` 兜底,其余一律留 NULL** —— `daily_council`(6 条)与
    # `endgame_strategy`(1 条)是**庭从 F0 里挑的票**,票的真源在池子里各不相同;
    # 给它们贴一个 `system` 会把七个源的战绩记到兜底桶头上。
    # **`unknown` 桶是诚实的,编一个源不是**(哲学层「数据缺位 C 折中分级」同理)。
    if str(getattr(input_data, "task_id", "") or "") == "user_dialogue":
        return "user_self"
    return None


def _read_entry_stage_snapshot(input_data: DecisionInput, conn: psycopg.Connection) -> str | None:
    """⚠️ DEC-122 批3-1(2026-06-10)· 决策当刻 entry_stage 快照(代码层读 · 非 LLM 传)

    C3 根修配套:从 candidate_pool 当刻 active 行读 entry_stage → 落 decisions.entry_stage_at_decision
    (alembic 0067)· winrate_strata early/mainstream 分层改用快照列 → cohort 固化判决可收敛。

    - 仅 stocks domain(candidate_pool 是股票池 · 期货域返 None)
    - 池中无该股(ad-hoc/持仓外股)→ None;watch_add 此刻还没入池(INSERT 先于 dispatch)
      → 用入参 entry_stage(= dispatch 即将写入池的同一标签 · 同事务一致)
    - 读失败不阻塞决策写入(快照是学习闭环辅助 · 不是闸门)· logger.warning 留痕
    """
    if input_data.domain != "stocks" or not input_data.stock_code:
        return None
    try:
        # ⚠️ DEC-122 收尾审计 P1 修(2026-06-10)· savepoint 隔离:psycopg3 非 autocommit 下
        # SELECT 服务器侧报错会让连接进 INERROR 态 · 只吞错不 rollback → 后续 INSERT 必抛
        # InFailedSqlTransaction = "读失败不阻塞写入"承诺失效(辅助快照升级成事实闸门)。
        # savepoint(conn.transaction)失败仅回滚本读 · 事务保持可用。
        # 🔴 cursor 级 `row_factory=dict_row`(铁律 26 对偶条款 · 2026-08-17 补做):
        #   本函数与姊妹函数 `_read_candidate_source_snapshot` 同型 —— 会被**两种 row factory**
        #   消费(MCP `psycopg.connect` 直连 = tuple / `db_session` 池默认 dict_row)。
        #   姊妹函数 2026-08-16 已收口,并在注释里点名「本函数有同一处隐患,只因目前只跑在
        #   tuple 侧才没发作」——**那正是铁律 26「测试跟随初始调用方 = 陷阱」的定义**,
        #   而登记了同型隐患却不修,等于把它交给下一次调用面变化去引爆。
        #   ⚠️ 引爆形态比姊妹函数更坏:dict 上取位置索引抛的是 `KeyError`,
        #   **不属 `psycopg.Error`** ⇒ 下面那个 except 接不住 ⇒ 直接冒到顶,
        #   把「读失败不阻塞决策写入」这条承诺反过来变成「一读就挂整条 record_decision」。
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT entry_stage FROM candidate_pool "
                "WHERE code = %s AND removed_at IS NULL "
                "ORDER BY added_at DESC LIMIT 1",
                (input_data.stock_code,),
            )
            row = cur.fetchone()
        if row is not None and row.get("entry_stage") is not None:
            return str(row["entry_stage"])
    except psycopg.Error as e:
        logger.warning(
            f"entry_stage snapshot read fail(savepoint 已回滚 · 不阻塞决策写入)· "
            f"{type(e).__name__}: {e!s:.120}"
        )
        # 读失败仍走 watch_add 入参兜底(审计 catch:旧版 return None 让兜底永不可达)
    # 池中无行:watch_add 用入参(即将入池的标签)· 其余 None(决策时点真不在池)
    if input_data.action == "watch_add":
        return input_data.entry_stage
    return None


def _read_link_role_snapshot(input_data: DecisionInput, conn: psycopg.Connection) -> str | None:
    """⚠️ B3-01 修(2026-06-16 审计)· 决策当刻 link_role 快照(代码层读 · 非 LLM 传)

    审计 B3-01 坐实:winrate_strata link_role 维 LATERAL 读 active_directions
    WHERE status='active'(当前可变态 · direction_key PK in-place upsert 无时序门)→ 北极星
    lead-lag 证伪维 look-ahead 污染(leader 61.82% vs upstream 7.69% 全由污染决策算 · edge 误判)。
    镜像 entry_stage_at_decision(DEC-122 批3-1 · 0067)范式:决策落库时固化当刻 link_role 快照
    → winrate_strata COALESCE 快照优先 · cohort 固化 · 判决可收敛。

    - 仅 stocks domain(active_directions key_stocks 是股票 · 期货域返 None)
    - 取当刻 active 方向内 key_stocks 含该股的 link_role(= 决策时点真实链位置)
    - 读失败不阻塞决策写入(快照是学习闭环辅助 · 不是闸门)· savepoint 隔离 + logger.warning
    重大变更需用户当场拍板 · 详见 docs/FULL_SYSTEM_AUDIT_2026-06-16_REPORT.md(B3-01)
    """
    if input_data.domain != "stocks" or not input_data.stock_code:
        return None
    try:
        # savepoint 隔离(同 _read_entry_stage_snapshot · psycopg3 非 autocommit 读错不污染事务)
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "SELECT ks->>'link_role' "
                "FROM active_directions ad, "
                "     jsonb_array_elements(COALESCE(ad.key_stocks, '[]'::jsonb)) ks "
                "WHERE ad.status = 'active' AND ks->>'code' = %s "
                "  AND ks->>'link_role' IS NOT NULL "
                "LIMIT 1",
                (input_data.stock_code,),
            )
            row = cur.fetchone()
        if row is not None and row[0] is not None:
            return str(row[0])
    except psycopg.Error as e:
        logger.warning(
            f"link_role snapshot read fail(savepoint 已回滚 · 不阻塞决策写入)· "
            f"{type(e).__name__}: {e!s:.120}"
        )
    return None


# 成交动作 → 预案方向组(两条写路共用这一份映射 · 各写一份必然漂移)
_FILL_SIDE_GROUP: dict[str, str] = {
    "buy": "buy",
    "conditional_buy": "buy",
    "sell": "sell",
    "clear": "sell",
    "reduce_30": "sell",
    "reduce_50": "sell",
    "residual": "sell",
}


#: 🔴 DEC-213 §1.1 / PLAN 4.3 · 触发出场结构钩子的成交动作(买入侧)
_FILL_BUY_ACTIONS: frozenset[str] = frozenset({"buy", "conditional_buy"})


def _attach_exit_structure_on_fill(
    conn: psycopg.Connection,
    input_data: DecisionInput,
    decision_id: UUID,
    pg_action: str,
    decision_class_resolved: str | None,
) -> None:
    """🔴 DEC-213 §1.1 / PLAN 4.3 · 买入成交 ⇒ **同事务**落卖出侧出场腿(`record_decision` 那条写路).

    判据与 `_link_fill_to_plan` 的成交判据逐字同源(execution 类 + 真成交 + stocks + 买入侧)
    —— 两处各写一份必漂,而「只有一条写路挂了钩子」正是批2 A-2 治过的病本身。

    🔴 **异常原样抛出**:调用点在 `conn.commit()` 之前 ⇒ 整事务回滚 ⇒ 成交不落库。
    这一条与本文件里其余「联动失败只 log」的钩子**纪律相反**,是有意的:
    那些补记的是台账关系(标 executed / 打勾条款),漏了可由 19:10 对账兜底;
    而出场结构是**这笔仓在机械层的唯一出场载体**,漏了没有任何东西会报错
    (lane-L2 20 个周期、某股 18% 回吐就是这么发生的)。
    """
    if (
        (input_data.decision_class or decision_class_resolved) != "execution"
        or not input_data.actually_executed
        or input_data.domain != "stocks"
        or not input_data.stock_code
        or pg_action not in _FILL_BUY_ACTIONS
    ):
        return
    from src.mcp_servers.trade_plan_tools import build_exit_structure_on_fill

    res = build_exit_structure_on_fill(
        conn,
        decision_id=str(decision_id),
        code=str(input_data.stock_code),
        account_id=input_data.account_id,
        fill_price=float(input_data.price) if input_data.price else None,
    )
    for note in res.get("advisory_notes") or []:
        input_data.advisory_notes.append(str(note))
    logger.info(
        f"exit_structure_on_fill · record_decision · {input_data.stock_code} · "
        f"{res.get('exit_structure')} · plan={res.get('plan_id')} · legs={res.get('legs_built')}"
    )


def _fill_date_from(executed_at: str | None) -> _date_t:
    """#787 · 成交 → 预案连线按**真实成交日**找窗口(传了 `executed_at` 用它的日期,解析不出退当日)."""
    if executed_at:
        from datetime import datetime as _dt_t

        try:
            return _dt_t.fromisoformat(str(executed_at).replace("Z", "+00:00")).date()
        except ValueError:
            pass
    return today_cn()


def _link_fill_to_plan(
    *,
    code: str,
    side_group: str,
    decision_id: str | None,
    fill_price: float | None = None,
    executed_at: str | None = None,
) -> dict[str, Any]:
    """成交 → 预案连线(批2 A-2 · #787 2026-10-02 收紧)· 连不上就登记,**绝不盲标**.

    四种出口(全部有读方,没有「只写日志」那种):
      ① 精确链(成交 decision 或其 parent = 某预案 source)→ 该预案转 `executed`
      ② 兜底:同 code · 方向相容 · 成交日在窗口内 · **唯一**候选 · **且腿命中**(预案已 triggered / partial,
         或某腿已 fired,或成交价落在某腿触发价 ±1% 内)→ 转 `executed`
      ③ 多候选 / 唯一候选但腿没命中(#787 真核:XXXXXX 09-29 自主做T N 落进持仓法庭预案
         「225 卖 50% / 182.36 全清」的窗口,两腿都没触发、价位也对不上,却被标 executed)
         → **一张都不标** + `execution_unlinked` 进必办队列,裁决庭段1 认领
      ④ 零候选 → 计划外成交,本处静默(由批2 C-4 人机分歧登记承接,不重复报)
    """
    from src.db.trade_plans import mark_executed_for_fill, unlinked_fill_candidates

    out: dict[str, Any] = {}
    fill_d = _fill_date_from(executed_at)
    linked: list[dict[str, Any]] = []
    try:
        with psycopg.connect(_build_pg_conn_str()) as conn:
            n = mark_executed_for_fill(
                conn,
                code=code,
                side_group=side_group,
                fill_date=fill_d,
                decision_id=decision_id,
                fill_price=fill_price,
                detail=linked,
            )
            # 键名沿用(下游与测试读它)· 语义 = 连上的单数;落 executed 还是 partial 看 trade_plans_linked(矩阵 G13)
            out["trade_plans_executed"] = n
            if linked:
                out["trade_plans_linked"] = linked
                # 撤回记录跟着成交走:冲正(`void_execution`)按它逐项还原单状态与被消耗 / 连带撤的腿
                if decision_id:
                    with conn.cursor() as _cur:
                        _cur.execute(
                            "UPDATE decisions SET update_log = COALESCE(update_log, '[]'::jsonb) || "
                            "jsonb_build_array(jsonb_build_object('event', 'plan_link', "
                            "'at', now()::text, 'links', %s::jsonb)) WHERE decision_id = %s::uuid",
                            (json.dumps(linked, ensure_ascii=False, default=str), decision_id),
                        )
                n_partial = sum(1 for x in linked if x.get("status") == "partial")
                if n_partial:
                    out.setdefault("advisories", []).append(
                        f"这笔成交落进 {n_partial} 张分批单 ⇒ 记「部分成交」(partial)· 余腿继续等"
                        "(买单的下一份 / 卖单护余仓的止损与时间腿)· 最后一份成交才记 executed"
                    )
            if n == 0:
                cands = unlinked_fill_candidates(
                    conn, code=code, side_group=side_group, fill_date=fill_d
                )
                if cands:
                    out["execution_unlinked"] = [str(c["plan_id"]) for c in cands]
                    out.setdefault("advisories", []).append(
                        f"⚠️ 这笔成交落在 {len(cands)} 张 {side_group} 预案的窗口里但**没有腿命中**"
                        "(预案未 triggered · 腿未 fired · 成交价不在任一腿触发价 ±1% 内)或候选不唯一 ⇒ "
                        "**一张都没标 executed**(盲标 = 把自主操作记成「照系统做」· #787)· "
                        "已进必办队列 `execution_unlinked`,请在裁决庭段1 认领或作废对应预案"
                    )
            conn.commit()
    except Exception as e:  # noqa: BLE001 · 联动失败不阻断成交事实落库(与 record_execution 同纪律)
        logger.warning(f"record_decision · trade_plans 成交联动失败 · {type(e).__name__}: {e}")
    return out


def _is_unknown_answer(v: Any) -> bool:
    """四问某答案是否 unknown 态(`unknown · 缺 …` 也算)· 单一出处 `core.game_questions.is_unknown_answer`."""
    from src.core.game_questions import is_unknown_answer

    return is_unknown_answer(v)


def gate_20c_message(stock_code: str | None) -> str:
    """闸门 20c 拒收文案(validator 与写口补位共用 · 一处改两处同步)."""
    return (
        f"闸门 20c · **候选裁决 `cycle_phase='unknown'` 必带 `unknown_resolver`**(DEC-257 · ≥{UNKNOWN_RESOLVER_MIN_CHARS} 字):"
        "写明**出现什么读数就能判** —— 如「收盘站上 42.90 且放量 ≥1.5 倍 ⇒ early_markup;跌破 35.30 或簇内龙头断板 ⇒ distribute」;"
        f"读数须是次日机械面读得到的(价位 / 量比 / 板 / 簇读数 / 资金 / 公告)· {stock_code} · "
        "次晚庭先核它到没到;🔴 DEC-287 E-1 起 unknown 照样可以买入 —— 解判读数就是那笔买入的证伪条件之一"
    )


# rule:gates.g20_family
def _gate_20c_resolver_at_write(input_data: DecisionInput, decision_class: str | None) -> None:
    """DEC-257 闸门 20c 写口补位:`decision_class` 常由映射矩阵在写库前才推出(LLM 不传)⇒ validator 那道看不到.

    推出来是候选裁决 ∧ `cycle_phase='unknown'` ∧ 解判读数不足 ⇒ 拒收(同一段文案)。成交回报 / 持仓行不管。
    """
    if _court_light(input_data, decision_class):
        return  # DEC-327 A-3:庭的观察 / 否不施
    if input_data.cycle_phase != "unknown" or decision_class != "candidate_verdict":
        return
    if len((input_data.unknown_resolver or "").strip()) >= UNKNOWN_RESOLVER_MIN_CHARS:
        return
    raise MCPServerError(
        component="mcp/record-decision",
        operation="gate_20c_unknown_resolver",
        root_cause=gate_20c_message(input_data.stock_code),
    )


# 🪦 `SLOW_EVIDENCE_DISCOUNT_STEP=0.2` / `SLOW_EVIDENCE_DISCOUNT_MAX_STEPS=2`(DEC-262 C2 慢尺度反证每条减一档)与
#    `CROWDING_PCTILE_MIN=0.9` / `CROWDING_DISCOUNT_STEP=0.2`(DEC-262 C8 两条 p90 机械减档〔已退役〕· DEC-263 E2 ① / E3 再加两条)
#    于 🔴 2026-10-14 随 DEC-287 E-3 整体退役(口径变更):「仓位不由读数个数换算」(A-105)—— 反证尺度仍打字母只印、
#    拥挤读数只进卡面与止损读法,不再机械改 `target_position_pct`;C7 尾盘腿的 `RETAIL_ABSORB_TAKEOVER_PCTILE` 同值同源**不动**。
#    注册表条目随 seed `RETIRED` 删;`gate_waivers` 旧键 slow_evidence_sizing / crowding_sizing 只剩历史行(`LEGACY_MACHINE_SIZING_WAIVERS`)。
LEGACY_MACHINE_SIZING_WAIVERS: tuple[str, ...] = ("slow_evidence_sizing", "crowding_sizing")
#: DEC-262 C2 · 研报 / 一致预期类读数禁作反证的两种兑现依据(指路 E2 卖方信息温度计)
_RESEARCH_EVIDENCE_BANNED_BASES = frozenset({"theme_ignition", "chain_leadlag"})

#: DEC-262 C1 · 候选裁决里要带证伪子句的两个动作(买入类走预案 falsifier · 持仓行走 kill)
_VERDICT_FALSIFIER_ACTIONS = frozenset({"observe", "reject"})


# 🪦 `_apply_size_tier_discount` / `_apply_pending_size_discounts`(C2 / C8 机器减档公共路)于 2026-10-14 随 DEC-287 E-3 删除
#    (见上方常量墓碑);`trade_plan_tools._sync_machine_sizing` 仍认历史行上的旧豁免键,只为 10-14 前的母决策。


def _rebuttal_lines(input_data: DecisionInput) -> list[str]:
    """本笔的反证面 = `disconfirming_evidence`(散文切条)+ `risks`(逐条)· 闸门 20d 的输入."""
    from src.core.evidence_scale import split_lines

    lines = split_lines(input_data.disconfirming_evidence)
    lines += [str(x).strip() for x in (input_data.risks or []) if str(x).strip()]
    return lines


# rule:gates.g20_family
def _gate_20d_evidence_scale(input_data: DecisionInput, decision_class: str | None) -> None:
    """🔴 DEC-262 C2 闸门 20d(2026-10-02 · 🔴 2026-10-14 DEC-287 E-3 口径变更:① 机械减档撤)· 证据尺度:反证按 d / w / m / q 机器打字母.

    施:stocks ∧ daily_council ∧ candidate_verdict ∧ 非成交回报(🔴 DEC-287 D-4:执行官指令由 task_id 条件天然排除 —— 作战台两场的
    卖出 / 买入指令只过快核,不进本闸;`_is_executor_directive` 再显式挡一次,豁免不得扩类)。三条:
    ① 🪦 买入类 ∧ 反证全慢 ⇒ 原「`target_position_pct × (1 − 0.2 × n_slow)`」机械减档已撤(仓位不由读数个数换算 · A-105 · DEC-287 E-3);
       尺度字母仍打标、回执只印(`evidence_scale · 反证尺度 …`),仓位由庭按 F0 独立仓位与止损宽度定;
    ② 买入类 ∧ `realize_basis ∈ theme_ignition / chain_leadlag` ∧ 反证里有研报 / 一致预期类读数 ⇒ 拒收(指路 E2 温度计:
       那类读数是「叙事成熟度」不是点火的反证)—— 硬事实闭集(立案 / 正式否认 / 停牌核查 / 退市风险)例外放行;
    ③ 🪦 observe ∧ `early_markup` ∧ 反证全慢 ⇒ 拒收 —— DEC-327 A-3(2026-11-05)撤:庭的观察 / 否只要一句因果 + 一条证伪,尺度字母只印。
    推不出字母的条不计(既不算快也不算慢);一条反证都没有 ⇒ 本闸不施(反证门 `_gate_disconfirming_evidence` 管「有没有」)。
    """
    if (
        input_data.domain != "stocks"
        or input_data.task_id != "daily_council"
        or decision_class != "candidate_verdict"
        or (input_data.decision_class == "execution" and input_data.actually_executed is True)
        or _is_executor_directive(
            input_data
        )  # DEC-287 D-4 · 显式挡一次(task_id 条件已排除 · 防将来放宽触发面)
    ):
        return
    from src.core.evidence_scale import classify

    lines = _rebuttal_lines(input_data)
    if not lines:
        return
    prof = classify(lines)
    letters_txt = "/".join(x or "?" for x in prof["letters"])
    is_buy = input_data.action in _BUY_CLASS_ACTIONS
    if is_buy:
        if (
            input_data.realize_basis in _RESEARCH_EVIDENCE_BANNED_BASES
            and prof["research"]
            and not prof["hard_fact"]
        ):
            raise MCPServerError(
                component="mcp/record-decision",
                operation="gate_20d_evidence_scale",
                root_cause=(
                    f"DEC-262 C2 · {input_data.stock_code} realize_basis='{input_data.realize_basis}' 的反证里含研报 / 一致预期 / 目标价类读数"
                    f"(尺度 {letters_txt})—— 它们是「叙事成熟度」不是点火 / 链传导 / 主力完成的反证(DEC-109 §1 已由新 DEC 取代 · E2 卖方覆盖阶段温度计 "
                    "进拥挤读数);换成日 / 周尺度的价量 / 席位 / 博弈行读数;硬事实(立案 / 正式否认 / 停牌核查 / 退市风险)例外。"
                ),
            )
        if prof["all_slow"] and not prof["hard_fact"]:
            input_data.advisory_notes.append(
                f"evidence_scale · 反证 {prof['n_slow']} 条全是慢尺度({letters_txt} · T≤10 窗内证伪不了)· 只印不减档(DEC-287 E-3)"
            )
        input_data.advisory_notes.append(
            f"evidence_scale · 反证尺度 {letters_txt}(d 日 / w 周 / m 月 / q 季 · ? 推不出)"
        )
        return
    # 🔴 DEC-327 A-3(2026-11-05):原 ③「拉升早段 observe 反证全慢 ⇒ 拒收」撤 —— 庭的观察 / 否只要一句因果 + 一条证伪
    input_data.advisory_notes.append(
        f"evidence_scale · 反证尺度 {letters_txt}(d 日 / w 周 / m 月 / q 季 · ? 推不出)"
    )


#: 闸门 20g 管的庭段位(机器判 `early_markup` 而庭改成这几个段 ⇒ 改判要付反证)· `distribute` 不在内:它另有
#: `_gate_distribute_signal`(DEC-253 三判据)把关
MARKUP_OVERRIDE_PHASES: frozenset[str] = frozenset({"unknown", "accumulate"})


# rule:gates.g20_family
def _gate_20g_machine_markup_override(
    input_data: DecisionInput, decision_class: str | None, ref: dict[str, Any] | None
) -> None:
    """🔴 闸门 20g(2026-10-07 · 检查优化官 F2 ·用户拍板)· 机器判拉升早段而庭改判 ⇒ 必附反证,且反证不能全是慢尺度.

    病(`query_decision_aggregates.phase_vs_machine` · 09-24~09-30):有机械段的庭裁 21 条里 13 条与机器冲突,
    **13 条全是改成 unknown**(其中 12 条机器判 `early_markup`);被改判的 09-27 那 7 只到 09-30 中位 +1.9%,同期全 A −1.17%。
    已有的两道门都绕得过去:反向证据门(`_gate_disconfirming_evidence`)只在**庭自己**写 early_markup 又 observe 时施;
    闸门 20d ③(慢尺度反证不许缩手)同样只认庭写的 early_markup;软棘轮只核 `cycle_phase_basis` 非空 —— 庭每票本来就要写
    ≥2 条依据 ⇒ 恒过。⇒ **把段改掉本身就是绕过反向证据门的路**(哲学 7「无证据的达标却缩手 = 系统性怯懦」的漏口)。
    (🪦 原「同意机器段并按闸门 20d ① 减档下注」那条出路随 DEC-287 E-3 改为「按下注单裁 · 慢尺度只印」)

    施:stocks ∧ daily_council ∧ candidate_verdict ∧ 非成交回报 ∧ 当夜预裁行机械段 = early_markup ∧ 庭段 ∈ unknown / accumulate:
    ① 必传 `disconfirming_evidence`(为什么不是拉升早段 · 具体读数);
    ② 反证(`disconfirming_evidence` + `risks`)全是月 / 季尺度(≥1 条可判)⇒ 拒收:慢尺度证伪不了 T≤10 的拉升早段 ——
       同意机器段并按闸门 20d ① 减档下注,或补一条 ≤ 周尺度的价量 / 席位 / 博弈行反证;硬事实例外(同 20d)。
    机器无段 / 不在预裁榜 / 庭未答段 ⇒ 不施(不猜)。🔴 DEC-287 E-1(2026-10-14):unknown / accumulate 可买 ⇒ **买入类不施**
    (改段还下注不是缩手;本闸只管改段后 observe / reject 那一半)。
    """
    if _court_light(input_data, decision_class):
        return  # DEC-327 A-3:庭的观察 / 否不施
    if (
        input_data.domain != "stocks"
        or input_data.task_id != "daily_council"
        or decision_class != "candidate_verdict"
        or (input_data.decision_class == "execution" and input_data.actually_executed is True)
        or input_data.action in _BUY_CLASS_ACTIONS
        or not ref
        or ref.get("machine_phase") != "early_markup"
        or input_data.cycle_phase not in MARKUP_OVERRIDE_PHASES
    ):
        return
    why = ref.get("machine_phase_why") or "—"
    if not (input_data.disconfirming_evidence or "").strip():
        raise MCPServerError(
            component="mcp/record-decision",
            operation="gate_20g_machine_markup_override",
            root_cause=(
                f"闸门 20g · {input_data.stock_code} 当夜机械预裁段 = early_markup({why}),你改判 "
                f"'{input_data.cycle_phase}' 却没传 `disconfirming_evidence` —— 机器读数说它在拉升早段,改判等于缩手,"
                "必附最强反证(为什么不是拉升早段 · 具体读数 · ≤ 周尺度的价量 / 席位 / 博弈行最好);"
                "同意机器读数就把段改回 early_markup 按下注单要素裁(慢尺度顾虑写进反证只印 · 不减档 · DEC-287 E-3,不必缩手)。"
            ),
        )
    from src.core.evidence_scale import classify

    lines = _rebuttal_lines(input_data)
    prof = classify(lines)
    if prof["all_slow"] and not prof["hard_fact"]:
        letters_txt = "/".join(x or "?" for x in prof["letters"])
        raise MCPServerError(
            component="mcp/record-decision",
            operation="gate_20g_machine_markup_override",
            root_cause=(
                f"闸门 20g · {input_data.stock_code} 机械预裁段 = early_markup({why}),你改判 '{input_data.cycle_phase}'"
                f"的反证 {prof['n_slow']} 条全是慢尺度({letters_txt} · 月 / 季)—— 慢尺度证伪不了 T≤10 的拉升早段,"
                "不能拿来改段缩手:同意机器段按下注单裁(慢尺度只印读数 · 不减档 · DEC-287 E-3),"
                "或补一条 ≤ 周尺度的价量 / 席位 / 博弈行反证;硬事实(立案 / 正式否认 / 停牌核查 / 退市风险)例外。"
            ),
        )
    input_data.advisory_notes.append(
        f"闸门 20g · 改判机器拉升早段 → {input_data.cycle_phase} · 反证尺度 "
        + "/".join(x or "?" for x in prof["letters"])
    )


def _game_row_for(
    input_data: DecisionInput, ref: dict[str, Any] | None, conn: Any
) -> dict[str, Any] | None:
    """本票的博弈行:预裁行上的子集优先(同夜同数)· 否则 ≤ 庭日最近一行 · 读不到 None(不猜)."""
    if ref and isinstance(ref.get("game"), dict):
        return ref["game"]
    if not input_data.stock_code:
        return None
    try:
        from src.db.game_state import stock_state_map_leq

        return stock_state_map_leq(court_day(), [input_data.stock_code]).get(input_data.stock_code)
    except Exception as e:  # noqa: BLE001 · 读不到 = 本闸不施(如实 warning)
        logger.warning(
            f"dec262 · 博弈行读取失败 {input_data.stock_code} · {type(e).__name__}: {e!s:.100}"
        )
        return None


# 🪦 `_direction_fund_overweight_for`(DEC-263 E3 行业公募超配拥挤读数 → C8 减档)于 2026-10-14 随 DEC-287 E-3 删除;
#    读数本身仍在证据包 / 博弈表与技能簇里印(只进卡面与止损读法)。


# rule:hot_money.exit_day_prior
def _gate_c8_no_retail(input_data: DecisionInput, ref: dict[str, Any] | None, conn: Any) -> None:
    """🔴 DEC-262 C8「不做散户」· 🔴 2026-10-14 DEC-287 E-3 / §6 L-2 口径变更:**只留 ① 游资出口日**(🔴 DEC-289 P6 · 2026-10-16 起降为默认先验:不推翻照旧拒收,`override_of=['hot_money_exit']` + 合格依据可推翻).

    施:stocks ∧ 买入类 ∧ 非成交回报(全部任务 · 庭 / 两槽同一把尺)。读本票博弈行(预裁子集优先 · ≤ 庭日最近一行):
    ① 游资出口日 = `seller_20d='hotmoney'` ∧ `retail_absorb_delta > 0`(游资在卖 · 弱手在接)⇒ **拒收**(派发级事实 · 不是拥挤 · L-2 保留);
    🪦 ② 两条 p90 拥挤减档 −20% 与 ③ DEC-263 卖方过度共识 / 行业公募超配减档 **已撤**(仓位不由读数个数换算 · A-105):
       拥挤读数只进卡面与止损读法(「⚠游资双向」排雷行照印 · 证据包 / 技能簇不动)。
    读不到博弈行 ⇒ 不施并留 advisory(数据缺位不许驱动行为 · 铁律 43.1)。
    """
    if input_data.domain != "stocks" or input_data.action not in _BUY_CLASS_ACTIONS:
        return
    if input_data.decision_class == "execution" and input_data.actually_executed is True:
        return
    g = _game_row_for(input_data, ref, conn)
    if not g:
        input_data.advisory_notes.append(
            "c8_no_retail · 本票无博弈行(19:57 未落 / 不在宇宙)⇒ 游资出口日闸未施(如实)"
        )
        return
    delta = g.get("retail_absorb_delta")
    if (
        str(g.get("seller_20d")) == "hotmoney"
        and delta is not None
        and float(delta) > 0
        and "hot_money_exit" in (input_data.override_of or [])
    ):
        # 🔴 DEC-289 P6(2026-10-16):游资出口日改默认先验 —— 已按推翻协议推翻(依据由 `_gate_override_protocol` 核过)
        input_data.advisory_notes.append(
            f"override_hot_money_exit · {input_data.stock_code} 游资出口日(卖方 = 游资 · 接盘度 Δ {float(delta):+.0f})"
            "按推翻协议推翻默认先验(DEC-289 P6)· 「⚠游资双向」排雷照印 · 周会单列 override_of 读数"
        )
        return
    if str(g.get("seller_20d")) == "hotmoney" and delta is not None and float(delta) > 0:
        raise MCPServerError(
            component="mcp/record-decision",
            operation="gate_c8_hotmoney_exit_day",
            root_cause=(
                f"DEC-262 C8 · {input_data.stock_code} **游资出口日**:20 日边际卖方 = 游资 ∧ 弱手接盘度 Δ {float(delta):+.0f}"
                f"(接盘度 {g.get('retail_absorb_score')} · 分位 {g.get('retail_absorb_pctile_60d')})⇒ 新买腿拒收 —— 这是派发级事实(游资在出、散户在接),"
                "不是拥挤;要买等卖方身份换人或接盘度回落(博弈行日更 · `query_game_state`)。"
                "🔴 DEC-289 P6 起这是默认先验:有 ≥2 类独立结构读数证明游资不是在出(如龙虎榜买方席位次日未卖 · 一致看多锁仓)"
                "⇒ 传 `override_of=['hot_money_exit']` + `override_basis` 推翻。"
            ),
        )


# rule:prior.new_burst_follower
def _gate_new_burst_follower(input_data: DecisionInput, conn: Any) -> None:
    """🔴 整链 1.9(DEC-331 · 2026-11-09)· **新爆线跟风默认先验**(B 类 · 照 C8 游资出口日的推翻协议写法).

    施:stocks ∧ 买入类 ∧ 非成交回报。这只票的归属线(一票一源 · `home_line`)在最新主线页日是**新爆线**
    (今天归属涨停 ≥ 自身 20 日均值 × 6 ∧ ≥3 家 · `line_burst.is_new_burst`)且它**不是**这条线的龙头 / 前排
    (`line_burst.front_codes`:龙头〔裁过的以裁定为准〕∪ 板数 ≥ max(2, 最高板 − 1) ∪ 领同波簇的)⇒ 🔴 W4d 回修 F7
    (主会话裁定 C9)起**只印**:往 `advisory_notes` 印一行读数,对所有任务都不拒;`override_of=['new_burst_follower']` 传了不报错、不再需要。
    依据:`tomorrow-strength-evidence.md` Q1 ①(代理线 2024-01 ~ 2026-11 · ≥6 倍档 n=267):明天家数 ÷ 今天中位 0.31 · 龙头明天中位 +9.94% ·
    前后两段同向 ⇒「跟风塌、龙头独活」。读不到线读数 ⇒ 不施并留 advisory(数据缺位不许驱动行为 · 铁律 43.1)。
    命中时调一次旧「用没用」账(空壳 · 旧账已退役)。
    """
    if input_data.domain != "stocks" or input_data.action not in _BUY_CLASS_ACTIONS:
        return
    if input_data.decision_class == "execution" and input_data.actually_executed is True:
        return
    from src.analytics.line_burst import new_burst_follower_facts
    from src.core.time_utils import court_day

    code = str(input_data.stock_code or "")
    try:
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            facts = new_burst_follower_facts(cur, code, court_day())
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 不施(如实)
        input_data.advisory_notes.append(
            f"new_burst_follower · 线读数读失败 ⇒ 新爆线跟风先验未施(如实)· {type(e).__name__}: {e!s:.80}"
        )
        return
    if not facts or not facts.get("follower"):
        return
    _record_usage_hit(
        "new_burst_prior_hit",
        court_day(),
        {
            "code": code,
            "line": facts.get("line_key"),
            "task_id": str(input_data.task_id),
            "overridden": "new_burst_follower" in (input_data.override_of or []),
        },
    )
    line_txt = (
        f"{facts.get('line_name')}({facts.get('line_key')})今天 {facts.get('n_up')} 家 ≥ 自身 "
        f"{facts.get('baseline_days')} 日均 {facts.get('baseline_avg')} × 6(数据日 {facts.get('data_day')})"
    )
    # 🔴 W4d 回修 F7(主会话裁定 C9 · W0 表一第 217 行 · 设计稿 §14.7 第 13 条):对所有任务**只印**、不再拒 ——
    #    命中时往 advisory_notes 印一行读数;`override_of=['new_burst_follower']` 传了不报错、不再需要(推翻协议那一道跳过它)
    input_data.advisory_notes.append(
        f"新爆线跟风读数(只印 · 不拦)· {code} 归属新爆线 {line_txt},不是这条线的龙头 / 前排"
        f"(龙头 + 前排:{', '.join(facts.get('fronts') or []) or '—'})· 新爆线次日家数中位剩 31% · 龙头独活"
    )


def _record_usage_hit(element: str, trade_date: Any, detail: dict[str, Any]) -> None:
    """🪦 DEC-338 · 旧「用没用」账(`design_usage_ledger`)作业已退役,写口不再往里写(W3 回执局限 6)—— 空壳只为调用点签名留着.

    新账是读数用没用账(`reading_usage_ledger` · 写方在 `src/fetch/reading_usage.py`,读指令账 `price_trace.cited`)。"""
    return None


# rule:gates.g20_family
def _gate_20e_game_q(input_data: DecisionInput, decision_class: str | None) -> None:
    """🔴 闸门 20e(DEC-262 C6 · 🔴 DEC-287 M-4 2026-10-14用户拍板重开)· 票级博弈四问:答了段就必答 · 四键缺一拒 · 无配额.

    施(必答面):`task_id='daily_council'` ∧ stocks ∧ decision_class ∈ candidate_verdict / portfolio_action ∧ `cycle_phase` 已答 ∧ 非成交回报
    ⇒ `game_q` 缺 ⇒ 拒收;其它写方传了也过同一校验(写错就拒 · 不传不管)。
    判据单一出处 `core.game_questions.validate_game_q`:每问一句 ≥ GAME_Q_MIN_CHARS 字带读数,或 `unknown · 缺 <哪条读数>`
    (裸 unknown 拒);原「≥2 问非 unknown」配额(E-3 之前)与「可选读数」(E-3 当天)都退役 —— 缺什么读数本身就是读数。
    """
    if _court_light(input_data, decision_class):
        return  # DEC-327 A-3:庭的观察 / 否不施
    from src.core.game_questions import GAME_Q_KEYS, validate_game_q

    in_scope = (
        input_data.domain == "stocks"
        and input_data.task_id == "daily_council"
        and decision_class in ("candidate_verdict", "portfolio_action")
        and input_data.cycle_phase is not None
        and not (input_data.decision_class == "execution" and input_data.actually_executed is True)
    )
    if input_data.game_q is None:
        if not in_scope:
            return
        raise MCPServerError(
            component="mcp/record-decision",
            operation="gate_20e_game_q",
            root_cause=(
                f"DEC-287 M-4 · {input_data.stock_code} 答了 cycle_phase='{input_data.cycle_phase}' 就必答博弈四问 `game_q` "
                f"{list(GAME_Q_KEYS)}(每问一句带读数;答不出写 'unknown · 缺 <哪条读数>' · 四键缺一拒收 · 无配额)。"
                "读数来源:F0 博弈格 / 深页「博弈」行 / `query_game_state`(买方 / 卖方身份 · 弱手接盘度 · 签名 · 支撑方 · 上方筹码)。"
            ),
        )
    norm, why = validate_game_q(input_data.game_q, input_data.cycle_phase)
    if why:
        raise MCPServerError(
            component="mcp/record-decision",
            operation="gate_20e_game_q",
            root_cause=f"DEC-287 M-4 · {input_data.stock_code} {why}",
        )
    input_data.game_q = norm


#: LLM 定时任务(`config/schedule_expected.yaml` 的现役任务 + 合一任务的段名)· 守卫测试钉「yaml ⊆ 本集合」
LLM_SCHEDULED_TASK_IDS = frozenset(
    {
        "overnight_sentinel",
        "night_chain_trunk",
        "night_chain_trunk_retry",
        "mainline_review",
        "daily_council",
        "endgame_plan_am",
        "endgame_plan",
        "industry_chain_research",
        "weekly_review",
        "system_maintenance",
    }
)


def _gate_scheduled_not_executed(input_data: DecisionInput) -> None:
    """🔴 闸门 0f(2026-10-04 全链演练修复项 14 衍生)· LLM 定时任务的决策一律 `actually_executed=False`.

    DEC-081 的「cron task 必传 False」只是 spec 软约定:默认值 None 照样走 holdings 分发(实盘加仓路径)。
    演练庭的 conditional_buy 没传 ⇒ 掉进 `DEC-072 dispatch` 被「缺 price + quantity_pct」拒收 ——
    **若照「形状卡补写必填 price + quantity_pct」去修,庭补齐后写口会凭空记出一笔持仓(phantom)**。
    ⇒ 定时任务:None ⇒ 改写 False 并回执说明;True ⇒ 拒收(成交回报唯一入口 = 作战台 `record_execution` · DEC-266)。
    `decision_class='execution'` 不在定时任务里出现,不豁免。
    """
    if input_data.task_id not in LLM_SCHEDULED_TASK_IDS:
        return
    if input_data.actually_executed is True:
        raise MCPServerError(
            component="mcp/record-decision",
            operation="gate_scheduled_not_executed",
            root_cause=(
                f"定时任务 {input_data.task_id} 不录成交:actually_executed=True 拒收 —— "
                "成交回报唯一入口是作战台 `record_execution`(DEC-266);定时任务的决策一律是建议侧"
            ),
        )
    if input_data.actually_executed is None:
        input_data.actually_executed = False
        input_data.advisory_notes.append(
            f"写口改写:定时任务 {input_data.task_id} 的 actually_executed 未传 ⇒ 按 False 落账"
            "(DEC-081 · 建议侧不进持仓分发 · 下次请显式传 False)"
        )


# ⚠️ DEC-316 钦定(2026-10-29)· 庭主会话的反向最强证据(取代闸门 20f 逐票挑战留痕 · 挑战子代理撤)
# 重大变更需用户当场拍板 · 不允许凭感觉删除
# 详见 docs/decisions/DEC-316-retire-per-stock-challenge-base-rate-background-2026-10-29.md
# rule:court.counter_case
# rule:reading.base_rate_background_only
def _gate_counter_case(input_data: DecisionInput, decision_class: str | None) -> None:
    """🔴 DEC-316 · 庭的买入类必带最强反方(`disconfirming_evidence`),且只认硬事实与本票日尺度读数.

    施:`task_id='daily_council'` ∧ stocks ∧ action ∈ 买入类(buy / conditional_buy / add …)∧ 非成交回报 ∧ 非猜测行。
    病:挑战子代理 10-07~10-28 下调 50 次,主理由是群体基率的 22 次之后 t5 均 +3.24%(正收益 48%)——
       同形状 / 同信号的历史中位把强票压成观察;而主理由是本票读数 / 硬事实的下调之后 t5 −4.23% / −5.76%(DEC-316 §0)。
    治:不再派逐票挑战子代理(闸门 20f 撤);主会话对每张买单自写一条最强反方 —— 只认硬事实(红旗 · 近 7 日公告)与
       这只票自己的日尺度读数(筹码 / 资金意图 · 价量 · 板),找不到写「已查 X 未见 Y」;只有群体基率 ⇒ 拒收(基率只作背景,
       写进仓位与止损的理由)。判法 = `veto_class.has_own_or_hard_reading` / `checked_none_found`(与反向证据门 · 读数判断同一把尺)。
    """
    if (
        input_data.domain != "stocks"
        or input_data.task_id != "daily_council"
        or str(input_data.action or "") not in _BUY_CLASS_ACTIONS
        or input_data.decision_class == "forecast"
        or decision_class == "forecast"
        or (input_data.decision_class == "execution" and input_data.actually_executed is True)
    ):
        return
    text = (input_data.disconfirming_evidence or "").strip()
    if text and (has_own_or_hard_reading(text) or checked_none_found(text)):
        return
    from src.core.veto_class import not_fact_hint  # R3(2026-11-12)· 惰性 import(新旧混跑安全)

    nf = not_fact_hint(text) if text else ""
    got = (
        "没传 `disconfirming_evidence`"
        if not text
        else f"`disconfirming_evidence` 只有群体基率或认不出的读数({classify_clauses(text)['base_rate'][:2]})"
        + (f" —— {nf}" if nf else "")
    )
    raise MCPServerError(
        component="mcp/record-decision",
        operation="gate_counter_case",
        root_cause=(
            f"DEC-316 · {input_data.stock_code} 裁 {input_data.action}:{got} —— 庭的每张买单自写一条**最强反方**"
            "(只认确实发生了的硬事实:红旗 · 近 7 日公告〔立案 / 减持 / 解禁 / 停牌 / 澄清 / 财报事件〕· 带日期 / 数字 / 公告出处 · "
            "否定句「无减持计划」与假设句「若被立案」不算;"
            "或这只票自己的日尺度读数:筹码 / 资金意图 · 价量 · 板),找不到写「已查 X 未见 Y」。"
            "同形 / 同类 / 同组的历史统计(样本量 · 胜率 · T+N 中位 · 平均溢价 · 概率)只作背景 —— 写进仓位与止损的理由,不当反方。"
            "硬事实与基率写在同一句里会被当成基率,硬事实单独成句(` · ` / 分号隔开)。"
            f"{COUNTER_CASE_EXAMPLES}"
        ),
    )


# rule:content.five_piece_gate
def _gate_20d_verdict_falsifier(
    input_data: DecisionInput, decision_class: str | None, conn: Any = None
) -> None:
    """🔴 DEC-262 C1 闸门 20d'(2026-10-02)· 候选裁决 observe / reject 必带结构化证伪子句 + 解判读数.

    病(P0-a):09-28 庭对 002487 写「若 09-30 放量越 45 则属错失」—— 散文,没有任何 0-LLM 能判;10-01 它 +7.8% 越线,
    次夜庭零字。承诺可核 = 写口要结构(与 DEC-235 预案 falsifier 同形),机器每晚判,命中进必办。
    施:`task_id='daily_council'` ∧ stocks ∧ `decision_class='candidate_verdict'` ∧ action ∈ observe / reject ∧ 非成交回报。
    `verdict_falsifier` 走 `normalize_falsifier`(形状 + 枚举 + 价合理带);`observe_resolver` 可选(🔴 DEC-327 A-3 撤 ≥15 字 · unknown 行沿用 `unknown_resolver`)。
    🔴 2026-10-03 升级质量复核 · 再过一道与预案证伪**同一个**活性核 `check_falsifier_liveness`(as_of = 庭日):
    条件当晚已成立(20:14 立刻「命中」= 假必办)/ 价线离收盘 >±50%(写错价 ⇒ 永远不命中 = 假绿)/ 簇键不在主线页
    (永远 no_data = 假绿)/ 龙头当日未封板 ⇒ 拒收。读不到数据不拒(与预案写口同一取向 · 举证责任在「明确错了」)。
    """
    if (
        input_data.domain != "stocks"
        or input_data.task_id != "daily_council"
        or decision_class != "candidate_verdict"
        or input_data.action not in _VERDICT_FALSIFIER_ACTIONS
        or (input_data.decision_class == "execution" and input_data.actually_executed is True)
    ):
        return
    if (
        not (input_data.observe_resolver or "").strip()
        and (input_data.unknown_resolver or "").strip()
    ):
        input_data.observe_resolver = input_data.unknown_resolver
    # 🔴 DEC-327 A-3(2026-11-05):`observe_resolver` 不再必填(观察 / 否只要一句因果 + 一条结构化证伪);传了照存
    if input_data.verdict_falsifier is None:
        raise MCPServerError(
            component="mcp/record-decision",
            operation="gate_20d_verdict_falsifier",
            root_cause=(
                f"DEC-262 C1 · {input_data.stock_code} action='{input_data.action}' 必带 `verdict_falsifier`(结构化证伪 · 与预案 falsifier 同形):"
                "`{kind:'price', op:'close_above', value:<价>, consecutive_days:1, text:'收盘站上 X 即证明本次 observe 错失'}` / "
                "`{kind:'leader_break', leader_code:'本票 6 位(DEC-312 只许本票)'}` / `{kind:'cluster_count', cluster_key, min_n_up, direction?}`"
                "(看线用它 · 等线走强写上行型 `direction:'up'` = 本线封板 ≥ min_n_up 家即命中;不写 = 跌破型 < min_n_up 家即命中 · R6)。"
                "20:14 机器求值 · 命中进次夜必办(verdict_falsified)。散文 `falsification` 照写,但它判不了。"
            ),
        )
    try:
        from src.db.plan_falsifier import normalize_falsifier

        # rule:court.falsifier_cluster_direction · 观察 / 否是上行型家数证伪唯一的合法用处(R6 · #1204)
        input_data.verdict_falsifier = normalize_falsifier(
            input_data.verdict_falsifier, own_code=input_data.stock_code, allow_cluster_up=True
        )
    except Exception as e:  # noqa: BLE001 · 形状错 = 拒收并把 root_cause 原样带回(与预案写口同文案)
        raise MCPServerError(
            component="mcp/record-decision",
            operation="gate_20d_verdict_falsifier",
            root_cause=f"DEC-262 C1 · {input_data.stock_code} `verdict_falsifier` 形状不合法:{e!s:.300}",
        ) from e
    if conn is None or not input_data.stock_code:
        return
    from src.db.plan_falsifier import check_falsifier_liveness

    try:
        with conn.transaction():  # savepoint:读失败不污染外层事务
            receipt = check_falsifier_liveness(
                conn,
                code=str(input_data.stock_code),
                falsifier=input_data.verdict_falsifier,
                as_of=court_day(),
            )
    except ValueError as e:  # 死证伪 / 写错价 / 簇键不存在 = 拒收(文案与预案写口同源)
        raise MCPServerError(
            component="mcp/record-decision",
            operation="gate_20d_verdict_falsifier_liveness",
            root_cause=(
                f"DEC-262 C1 · {input_data.stock_code} `verdict_falsifier` 活性核不过:{e!s:.300} —— "
                "当晚已成立的证伪 20:14 会立刻「命中」进必办(假证伪);写错的价 / 簇键永远判不出(假绿)。"
                "线要写在当晚收盘的另一侧(observe / reject 的「错失」线通常在现价之上)。"
            ),
        ) from e
    except Exception as e:  # noqa: BLE001 · 读不到不拒(如实 advisory · 与预案写口同一取向)
        logger.warning(
            f"dec262 · verdict_falsifier 活性核读取失败 {input_data.stock_code} · {type(e).__name__}: {e!s:.100}"
        )
        input_data.advisory_notes.append("verdict_falsifier · 活性核读取失败(未拒收 · 如实)")
        return
    input_data.advisory_notes.append(f"verdict_falsifier · {receipt}")


# rule:plan.dead_line_above_limit_down
def _kill_floor_hints_for(code: str, kill_conditions: list[Any] | None) -> list[str]:
    """持仓 kill 条款(价格型 · 向下 · 待办)≤ 服务日跌停价 ⇒ 回执提示(R5 · 只提示不拒 · kill 是多日线).

    服务日 = 庭日之后第一个交易日(18:00 前 = 今天 · 之后 = 下一交易日)· 跌停价 = 之前最近收盘 × (1 − 板幅)。
    读失败 / 读不到收盘 ⇒ []:提示面坏了不许挡 kill 条款落库。
    """
    try:
        from src.db.env_gear_store import next_trading_day_db
        from src.db.limit_down_guard import kill_floor_hints, load_serving_floors
        from src.mcp_servers.trade_plan_tools import price_kill_floors

        floors = price_kill_floors(list(kill_conditions or []))
        if not floors:
            return []
        with psycopg.connect(_build_pg_conn_str(), row_factory=dict_row) as conn:
            sd = next_trading_day_db(conn, court_day())
            fl = load_serving_floors(conn, [code], serving_day=sd).get(code)
        return kill_floor_hints(code, floors, fl)
    except Exception as e:  # noqa: BLE001 · 提示面 · 不挡写入
        logger.warning(f"kill_floor_hints · {code} 读失败(不提示)· {type(e).__name__}: {e!s:.100}")
        return []


def _derive_decision_class(input_data: DecisionInput, conn: psycopg.Connection) -> str | None:
    """⚠️ DEC-163 批 1(2026-07-12)· decision_class 映射矩阵(代码层推导 · LLM 可显式传)

    钦定矩阵(主档 §5 批 1 · 三轴 source/actually_executed/持仓态):
    1. LLM 显式传 → 原样用(_gate_1_five_piece_conditional 已做 execution 一致性校验)
    2. actually_executed=True 且 source ∈ {user_dialogue, live_trading} → 'execution'
       (直报成交行 · eod_log 借道 user_dialogue 归此类 · record_execution 只 UPDATE 不产新行)
    3. 其余(分析判断类):stocks domain 查 holdings active(该 account 该 code 未平)
       → 'portfolio_action'(对持仓)/ 'candidate_verdict'(非持仓);期货域 → 'candidate_verdict'
    - 读失败 → None(进 NULL 桶=老数据口径 · 比错标干净)· savepoint 隔离不阻塞写入
    重大变更需用户当场拍板 · 详 docs/decisions/DEC-163-bet-pipeline-reform-2026-07-12.md
    """
    if input_data.decision_class is not None:
        return input_data.decision_class
    if input_data.actually_executed is True and input_data.source in (
        "user_dialogue",
        "live_trading",
    ):
        return "execution"
    if input_data.domain != "stocks" or not input_data.stock_code:
        return "candidate_verdict"
    try:
        # savepoint 隔离(同 _read_entry_stage_snapshot · 读错不污染事务)
        with conn.transaction(), conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM holdings "
                "WHERE account_id = %s AND code = %s AND closed_at IS NULL LIMIT 1",
                (input_data.account_id, input_data.stock_code),
            )
            row = cur.fetchone()
        return "portfolio_action" if row is not None else "candidate_verdict"
    except psycopg.Error as e:
        logger.warning(
            f"decision_class derive read fail(savepoint 已回滚 · 落 NULL 桶不阻塞写入)· "
            f"{type(e).__name__}: {e!s:.120}"
        )
        return None


def _gate_court_light_holding_class(input_data: DecisionInput, conn: psycopg.Connection) -> None:
    """庭的观察 / 否没传 `decision_class` 而票是在场持仓 ⇒ 拒收(DEC-327 评审 · 轻判只给候选票)."""
    if input_data.decision_class is not None or not _court_light(input_data):
        return
    if _derive_decision_class(input_data, conn) != "portfolio_action":
        return
    raise MCPServerError(
        component="mcp/record-decision",
        operation="gate_court_light_holding_class",
        root_cause=(
            f"{input_data.stock_code} 是在场持仓:持仓行请显式传 `decision_class='portfolio_action'` 再交"
            f"(持仓法庭照旧全套 —— 段位 + 依据 ≥2 条 · 五件套;DEC-327 只放宽候选票的观察 / 否)。"
        ),
    )


def insert_decision(
    input_data: DecisionInput,
    conn: psycopg.Connection,
    entry_stage_snapshot: str | None = None,
    link_role_snapshot: str | None = None,
    decision_class_resolved: str | None = None,
    candidate_source_resolved: str | None = None,
) -> tuple[UUID, str]:
    """INSERT decisions 表 · 返回 (decision_id, pg_action_type) 二元组.

    entry_stage_snapshot(DEC-122 批3-1):决策当刻 entry_stage 快照 · 由 tool 层
    `_read_entry_stage_snapshot` 计算后传入(分离读写 · 保持本函数单 INSERT cursor 契约)。

    钦定 11 PG 字段直接映射 + 1 JSONB 暂存 P0-1 多余字段:
    - stock_code(P0-1)→ stock_code
    - action(P0-1 10 enum)→ action_type(PG 8 enum 映射)
    - confidence(P0-1)→ confidence
    - reasons(P0-1)→ reasons(ARRAY)
    - falsification(P0-1)→ falsification
    - source(P0-1 5 enum 闸门 3)→ source(0010 加)
    - domain(P0-1 3 enum 闸门 5)→ domain(0010 加)
    - cowork_output_link → cowork_output_link(0010 加)
    - calibrated_by_history → calibrated_by_history(0010 加 · stub NULL)
    - data_freshness_layer → data_freshness_layer
    - source_chain(JSONB 暂存 9 字段)→ source_chain

    时区钦定:decision_date 用 NOW() · timestamptz 真核默认存 UTC + 客户端 SELECT 时
    按 session timezone 自动显示(SH client 真核显示 SH 时间)。

    ⚠️ 真核用户亲自审计真测发现真核暗坑(2026-05-10 真核纠正 v2):
    - 之前 v1 用 `NOW() AT TIME ZONE 'Asia/Shanghai'`(Agent 2 建议) → 真测发现 PG
      session=UTC 时真核 INSERT 差 **8 小时**!根因:`NOW() AT TIME ZONE 'Asia/Shanghai'`
      返回 timestamp(无 tz · SH 本地值)· INSERT 到 timestamptz column 时 PG 假设
      session timezone(UTC)真核解释这个 timestamp · 真核 cast 错。
    - 真核 fix:改回 `NOW()`(timestamptz · 真核默认 UTC + 客户端按 session timezone
      自动显示)· 真核 PG session 切 UTC 也合规。
    - 真测验证:session=UTC 真核 NOW() diff = 0:00:00 vs NOW() AT TIME ZONE diff = 8:00:00

    返回真核二元组 · 防 record_decision tool 双调 _map_action_to_pg(审计 Agent 1
    真核 HIGH 1 钦定 · 2026-05-10 真核纠正)。
    """
    # DEC-079 P0-10 闸门 7 · T+1 enforce hard gate(INSERT 之前 query holdings.last_buy_date)
    _validate_t1_enforce(input_data, conn)

    # DEC-079 P1-6 闸门 9 · lineage chain 同股 FK 校验(parent_decision_id 真核 stock/symbol 一致)
    _validate_lineage_same_stock(input_data, conn)

    # 🔴 DEC-327 A-3 · 庭轻判只放宽候选票:验证器只看入参 decision_class(没传 = None)—— 在场持仓写 observe / reject 不传
    #    class 会被当候选票轻判放过(段位 / 五件套全免)⇒ 写口先推一次,推出持仓行就拒收、要它显式传(持仓法庭照旧全套)
    _gate_court_light_holding_class(input_data, conn)

    # 🔴 闸门 8b 连库面(A1 · 2026-09-28)· HIST 类引用的 decision_id 必须真存在(形状面在 pydantic 闸门 8b)
    _gate_8b_hist_citations_exist(input_data, conn)

    # DEC-083 闸门 11 · phantom_purge target 真核保护(防误删用户broker reconcile 真持仓)
    # 5/26 evening_recommendation 误推 phantom_purge da10b699 incident 治本
    _validate_phantom_purge_target(input_data, conn)

    _validate_name_match(input_data, conn)
    _validate_stop_vs_sweet(input_data, conn)  # 闸门 23 · #323 · 2026-09-07

    # DEC-111 U3 · 闸门 13 · direction_key active 方向校验(反偷懒防 LLM 瞎填产业方向血缘)
    _validate_direction_key_active(input_data, conn)

    # DEC-150 · 闸门 16 · 打板 sleeve 账户隔离 hard gate(pure · 治 Step G 审计 HIGH fail-open)
    _validate_intraday_catalyst_account(input_data)

    # DEC-338 → DEC-341 · 夜里不出买单:夜里场次的买入类裁决一律拒(恐慌日的宽基改白天尾盘由执行官按逆向账买)
    _gate_night_no_buy_class(input_data, conn, decision_class_resolved)

    # DEC-170 U5 · 闸门 17 · 同标的单日叠加冷却门(第 2 次买入侧必引前次+增量证据 · 第 3 次起硬警告)
    _gate_same_day_repeat_buy(input_data, conn)

    # t1 阶梯 conn 层调用已 DEC-183(2026-08-16)整链移除(不因胜率/样本量降仓 · 见 L256 注释)

    # DEC-136(2026-06-16 ·用户拍板 A4 轨级风控拆两层)· 既成事实层 advisory(不拦 · INSERT 前置
    # over_envelope 旗标 + advisory_notes 回贴)· 建议侧(actually_executed=False)函数内自跳过 → spec 层自查
    # t1 熔断 advisory 调用已 DEC-199 摘除(见 _advise_t1_circuit_breaker 删除说明)
    _compute_rr_advisory(input_data, conn)  # DEC-198 · 系统侧 RR 复算(承接 DEC-144 D1 范式)
    # 🔴 闸门 20(DEC-212 §1.4 / PLAN 3.8 · DEC-298 2026-10-19 改):追高 = 必答读数 —— 系统买入建议 ∧ 🔴追高 ∧ 没写
    #   `disconfirming_evidence` ⇒ 拒收(必答 · 不是否决);**腿不再因追高降级**;每次触发照记账。
    #   ⚠️ 必须在 `armed_triggers` 落 `candidate_pool` **之前**跑 —— 它要就地改腿的 tier。
    # 🔴 DEC-253 P3:预裁行提前读(只 SELECT)· 高潮龙头通道的票豁免追高门的降腿与强制反证(仍记账)
    _prerank_ref = _prerank_ref_for(input_data, conn)
    _gate_chase_advisory(input_data, conn, prerank_ref=_prerank_ref)
    _enforce_t_isolation(input_data, conn)  # 2026-08-29 · 做T 隔离契约(#276④ · 三条硬约束)
    _check_dual_bet_conflict(input_data, conn)  # #112 机器闸(建于 2026-08-29 · DEC-203 §3.4)
    _derive_realization(input_data, conn)  # 2026-08-29 · 到期日 + 轨道显示标签(由窗口派生)
    # 🔴 DEC-213 §1.2 / PLAN 4.2 · 兑现价单键锁定 + 上修显式 supersede(必须在 INSERT 之前:
    #   它会改写 target_prices 载荷与 update_log,两者都要跟决策行同事务落库)
    _lock_realize_target(input_data, conn)
    # 🔴 P2 后半(DEC-255 · 2026-09-28)· 段 A 改兑现锚超本周期峰值 3 倍 ⇒ 今夜须已落中继兑现位(庭卖出侧预案腿)
    _gate_realize_relay(input_data, conn)
    # DEC-163 Q2c 语义 + DEC-198 判据:RR≥轨道线的 observe 必附 disconfirming_evidence
    # (supersede DEC-144 M3 仅此一条 · RR 缺失 fail-open + missing_rr 留痕 · 怯懦与硬凑同价)
    _gate_disconfirming_evidence(
        input_data, _prerank_ref
    )  # 只看自判 early_markup 却缩手(预裁行那一支已删)

    # ⚠️ 0139(2026-08-16 · 阶段 2 线B 首项 · pending_work#118)· 机械目标权重对账(`size_hint` / `size_deviation` 照写 · 卡面读数)
    _attach_size_hint(input_data, conn)
    _desk_entry_size_note(input_data)
    # 🪦 DEC-262 C2 慢尺度机器减档(`_apply_pending_size_discounts`)于 2026-10-14 随 DEC-287 E-3 删除(仓位不由读数个数换算)
    # 🔴 DEC-262 C8 · 「不做散户」:游资出口日(DEC-287 §6 L-2 · DEC-289 P6 起默认先验可推翻;两条 p90 减档已撤)
    _gate_c8_no_retail(input_data, _prerank_ref, conn)
    # 🔴 整链 1.9(DEC-331):新爆线跟风默认先验(龙头 / 前排照常 · 跟风默认不买 · override_of=['new_burst_follower'] 可推翻)
    _gate_new_burst_follower(input_data, conn)

    # ⚠️ 闸门19 · swing 轨 structure_break 减仓必带**连续 2 日收盘破位**
    #    (2026-09-02 改判 · DEC-212 §1.2 / DEC-210 E-2 · 原「必带资金腿」已退役)
    # (清仓不受约束 —— 真表 sell 92.9/100/64.3 vs reduce_30 t20 27.5:病在修剪不在离场)
    _gate_reduce_structure_break_confirm(input_data, conn)
    # 🔴 DEC-316 · 段 A 卖出理由里要有一条非基率读数(基率只作背景 · 同一原则的卖出侧)
    _gate_sell_reason_not_base_rate_only(input_data)

    # 闸门 20 单向面 · 盘中复核两槽段只升不降(DEC-218 ⑧-2 · 2026-09-05)
    _gate_cycle_phase_ratchet(input_data, conn)
    # DEC-244 D6 · 段 A hold 行两档必填(R9 · 2026-11-12 补拒收 · 规格一直写「必填」)
    _gate_hold_grades_required(input_data)
    # DEC-244 D6 · 段 A hold 行:unchanged 机械标记 + 闸门 22(连续 2 庭命中必出议案)
    _hold_terminal_entries = _gate_hold_terminal(input_data, conn)
    # DEC-270 ③ · 段 A 持仓行:风格逆风必答「边际买家」
    _gate_style_headwind(input_data, conn)

    # DEC-243 D2.1 · 机械默认行(预裁榜同码行 · 上面追高门前已读)+ 簇级软棘轮:改判必带 ≥1 条新增读数
    _gate_prerank_soft_ratchet(input_data, _prerank_ref)
    # 🪦 DEC-342(12-03 死件确认 · 普查第 1 项):「线待分流当天不新买」写口闸删 —— 结构上恒不触发(只对 daily_council 取预裁行,
    #    而夜里场次的买入类先被 `_gate_night_no_buy_class` 拒);待分流是必答读数、不拦(`phase.line_state` · `gates.buy_hard_three`)
    # 🔴 DEC-313 · 票级依据引方向级段位一律拒收(庭对候选票的观察 / 否不施 · DEC-327 A-3)(DEC-253 P2 扩到全部取值 · 段位只在票级)
    _gate_direction_phase_cite(input_data)
    # 🔴 DEC-312 · 派发 = 线状态 ≥2 类(龙头断板 / 溢价转负单独拒收 · 机器已判派发豁免)
    _distribute_entry = _gate_distribute_signal(input_data, _prerank_ref)

    _gate_redflag_bet_gate(input_data, conn, decision_class_resolved)

    # 🔴 A22-P3-13「candidate_verdict 必带 holding_horizon」随 DEC-218 D5 三轨退役删除(2026-09-04):
    #    verdict 的分层键现在是 cycle_phase(闸门 20 · 庭每票必答)与窗口桶,不再是轨。

    # 2026-07-19 P2-6 · position_before/target_position_pct 为 LLM 直传输入字段(map 前即可用 ·
    # 无取值时点重排需求)· trim 归桶优先派生真实减幅
    pg_action = _map_action_to_pg(
        input_data.action,
        input_data.quantity_pct,
        position_before=_position_before_for_mapping(conn, input_data),
        target_position_pct=input_data.target_position_pct,
    )
    source_chain = _build_source_chain(input_data)

    # ⭐ DEC-158 E2 钦定(2026-07-04)· 同日同票同向重复回报守卫:
    # 同笔成交重复口头回报 → 双写 decisions + 双扣现金(cash_ledger 幂等键 = decision_id ·
    # 新决策新 id 挡不住)。actually_executed=True + 同 account+code+当日+同 pg_action 已存在
    # → 拒收(allow_duplicate=True 显式放行 · 对齐 capital_flows 疑重复守卫范式)。
    if (
        input_data.domain == "stocks"
        and input_data.actually_executed is True
        and input_data.stock_code
        and pg_action in ("buy", "conditional_buy", "sell", "reduce_30", "reduce_50")
        and not input_data.allow_duplicate
    ):
        with conn.cursor() as dup_cur:
            dup_cur.execute(
                "SELECT decision_id, source_chain->>'quantity_shares' AS qs, "
                "source_chain->>'price' AS px FROM decisions "
                "WHERE stock_code = %s AND COALESCE(account_id, 'main') = %s "
                "AND action_type = %s::action_type_enum "
                "AND actually_executed IS TRUE "
                "AND (decision_date AT TIME ZONE 'Asia/Shanghai')::date = %s "
                "AND voided_at IS NULL",
                (
                    input_data.stock_code,
                    input_data.account_id,
                    pg_action,
                    today_cn(),
                ),
            )
            same_day = dup_cur.fetchall()
        # 🔴 2026-10-04(情况矩阵):做T / 条件单分批成交时「同日第二笔同向」是常态 —— 原守卫一律拦,逼每笔都走
        #   allow_duplicate。重复回报的形状是「同一笔再报一次」= 股数相同 ∧ 价相同;两者都给了且与当日每一笔
        #   都不同 ⇒ 独立成交,放行并留痕。任一缺股数 / 缺价(旧行或本笔)⇒ 照旧拦(分不清就保守)。
        dup_row = None
        for _r in same_day:
            _rd = (
                _r
                if isinstance(_r, dict)
                else dict(zip(("decision_id", "qs", "px"), _r, strict=True))
            )
            _qs_raw, _px_raw = _rd.get("qs"), _rd.get("px")
            try:
                _qs = float(_qs_raw) if _qs_raw is not None and _qs_raw != "" else None
                _px = float(_px_raw) if _px_raw is not None and _px_raw != "" else None
            except (TypeError, ValueError):
                _qs = _px = None
            _distinct = (
                _qs is not None
                and _px is not None
                and input_data.quantity_shares
                and input_data.price
                and (
                    abs(_qs - float(input_data.quantity_shares)) > 0.5
                    or abs(_px - float(input_data.price)) > max(0.0005 * _px, 0.005)
                )
            )
            if not _distinct:
                dup_row = (_rd["decision_id"],)
                break
        if dup_row is None and same_day:
            input_data.advisory_notes.append(
                f"当日第 {len(same_day) + 1} 笔同向成交({pg_action})· 股数 / 价与前 {len(same_day)} 笔都不同"
                " ⇒ 按独立成交入账(E2 守卫只拦「同一笔再报一次」)"
            )
        if dup_row is not None:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="duplicate_execution_guard",
                root_cause=(
                    f"E2 守卫(DEC-158):{input_data.stock_code} 今日已有同向成交记录 "
                    f"(decision_id={dup_row[0]} · action={pg_action} · account={input_data.account_id})· "
                    "疑同笔成交重复回报(会双扣现金)。确系当日第二笔独立成交 → 重调并传 "
                    "allow_duplicate=True 显式放行;若是误录 → 无需重报。"
                ),
            )

    # ⚠️ DEC-122 批3-6(2026-06-10)· raw_action 审计落 update_log JSONB
    # C6:watch_add 在 PG 折叠成 hold 且原始 action 不落任何列 → F-02 类回归再发生时无数据
    # 信号可发现。treatment:action 映射有损时(raw != pg)code 层 append 审计条目。
    update_log_entries = list(input_data.update_log) if input_data.update_log else []
    if input_data.action != pg_action:
        update_log_entries.append(
            {
                "audit": "dec122_raw_action",
                "raw_action": input_data.action,
                "pg_action": pg_action,
                "at": now_cn().isoformat(timespec="seconds"),
            }
        )

    # ⚠️ DEC-128 后审计 P2-7 修(2026-06-12)· evidence_tag 持久化:闸门 14 强制传但
    # decisions 无对应列 → 校验通过后即丢 · 未来按证据类型做减仓质量归因
    # (structure_break vs valuation_excess 分层胜率 · A5 治"怕"效果度量)无数据可算。
    # treatment:code 层 append 审计条目落 update_log JSONB(仿 dec122_raw_action 范式 ·
    # 不加列不动 schema · 升列另走新 DEC)。
    if input_data.evidence_tag is not None:
        update_log_entries.append(
            {
                "audit": "dec128_evidence_tag",
                "evidence_tag": input_data.evidence_tag,
                "at": now_cn().isoformat(timespec="seconds"),
            }
        )
    # #787(2026-10-02)· 真实成交时刻只落 update_log(decisions 无列 · 不动 schema)
    if input_data.executed_at:
        update_log_entries.append(
            {
                "audit": "fill_executed_at",
                "executed_at": str(input_data.executed_at),
                "at": now_cn().isoformat(timespec="seconds"),
            }
        )
    # 🔴 DEC-218 D0(2026-09-04 · 步 10)· 段的依据与可证伪子句**落库**(此前后者校验通过即丢:
    #    它原先注册进 `verifiable_claims`,那条链随 D9 退役 ⇒ 字段保留但零落点 = 写了没人消费)。
    #    读方:执行卡 / 复核卡 / 就绪包持仓行(卡面「主力周期段 · 依据 n 条」「证伪条款 n 条」)·
    #    `record_execution` 买入成交时用子句 seed `holding_thesis.kill_conditions`(§4.1 迁移清单
    #    「kill·rearm 语义细化 → 下注单 falsification_clauses + 成交时 holding_thesis kill 条款」)。
    # DEC-243 D2.1 · 机械默认行**前置**(预裁榜同码行的两条读数)· LLM 的是新增读数;机械 n 与机器段位一起落账
    _machine_basis: list[str] = list((_prerank_ref or {}).get("machine_basis") or [])
    _llm_basis = [str(x)[:120] for x in (input_data.cycle_phase_basis or [])][:6]
    if _llm_basis or (_machine_basis and input_data.cycle_phase is not None):
        update_log_entries.append(
            {
                "audit": "dec218_cycle_phase_basis",
                "cycle_phase": input_data.cycle_phase,
                "basis": _machine_basis + _llm_basis,
                "machine_n": len(_machine_basis),
                "machine_phase": (_prerank_ref or {}).get("machine_phase"),
                "at": now_cn().isoformat(timespec="seconds"),
            }
        )
    if _prerank_ref:
        update_log_entries.append(
            {
                "audit": "dec243_prerank_ref",
                "rank": _prerank_ref.get("rank"),
                "in_top_n": _prerank_ref.get("in_top_n"),
                "machine_phase": _prerank_ref.get("machine_phase"),
                "cluster_id": _prerank_ref.get("cluster_id"),
                "channel": _prerank_ref.get("channel"),  # DEC-253 P3 · 周会通道记分按它分组
                "at": now_cn().isoformat(timespec="seconds"),
            }
        )
    if _distribute_entry is not None:
        update_log_entries.append(_distribute_entry)
    if input_data.unknown_kind is not None:
        update_log_entries.append(
            {
                "audit": "dec243_unknown_kind",
                "kind": input_data.unknown_kind,
                "gap_sources": list(input_data.unknown_gap_sources or []),
                "at": now_cn().isoformat(timespec="seconds"),
            }
        )
    if input_data.unknown_resolver:
        update_log_entries.append(
            {
                "audit": "dec257_unknown_resolver",
                "resolver": input_data.unknown_resolver.strip(),
                "at": now_cn().isoformat(timespec="seconds"),
            }
        )
    if input_data.game_q:
        update_log_entries.append(
            {
                "audit": "dec262_game_q",
                "game_q": input_data.game_q,
                "answered": sum(1 for v in input_data.game_q.values() if not _is_unknown_answer(v)),
                "at": now_cn().isoformat(timespec="seconds"),
            }
        )
    if input_data.verdict_falsifier or input_data.observe_resolver:
        update_log_entries.append(
            {
                "audit": "dec262_verdict_falsifier",
                "falsifier": input_data.verdict_falsifier,
                "resolver": (input_data.observe_resolver or "").strip() or None,
                "at": now_cn().isoformat(timespec="seconds"),
            }
        )
    if input_data.falsification_clauses:
        update_log_entries.append(
            {
                "audit": "dec218_falsification_clauses",
                "clauses": input_data.falsification_clauses,
                "at": now_cn().isoformat(timespec="seconds"),
            }
        )
    # DEC-244 D6 · 段 A hold 行:unchanged 标记 + 命中 / 连击 / 议案载体(与 evidence_tag 同法 · 不加列)
    if _hold_terminal_entries:
        update_log_entries.extend(_hold_terminal_entries)
    # DEC-218 ⑧-2 · 盘中动作依据类(与 evidence_tag 同法 · 不加列)· 周会记分卡按它分桶
    if input_data.reason_class is not None:
        update_log_entries.append(
            {
                "audit": "dec218_reason_class",
                "reason_class": input_data.reason_class,
                "task_id": input_data.task_id,
                "at": now_cn().isoformat(timespec="seconds"),
            }
        )
    # 🔴 DEC-283 · 盘中执行官指令的剧本条款 / 到价 / 依据 / K6 继承了哪些字段(只落 update_log · 不加列)
    if (
        input_data.playbook_ref
        or input_data.arrival_id
        or input_data.reason_class == "desk_entry"
        or input_data.desk_context
    ):
        update_log_entries.append(
            {
                "audit": "dec283_directive",
                "playbook_ref": input_data.playbook_ref,
                "arrival_id": input_data.arrival_id,
                "reason_class": input_data.reason_class,
                "basis_kind": input_data.basis_kind,  # DEC-287 D-1 · 依据类(段 C 打分)
                "basis_readings": input_data.basis_readings,
                "order_style": input_data.order_style,
                "price_range": input_data.price_range,  # 设计稿 §G(区间 · 单价落限价端)
                "range_direction": input_data.range_direction,
                "inherited": (input_data.desk_context or {}).get("inherited"),
                "parent_slot": ((input_data.desk_context or {}).get("item") or {}).get("slot"),
                "script_date": ((input_data.desk_context or {}).get("item") or {}).get(
                    "script_date"
                ),
                # 裁定 C14:五件套里机器从五行回填的那几项(卡面 / 记分分得清「他写的」与「机器合成的」)
                "five_piece_filled": list(_five_filled_of(input_data)) or None,
                "at": now_cn().isoformat(timespec="seconds"),
            }
        )
    # 🔴 A1 / A2(2026-09-28 ·用户拍板)· 两条写口机器读数(与 evidence_tag 同法 · 不加列 · 成交事实回报豁免):
    #   A1 · KB / HIST 类里的非文本值(旧计数形)核不了真伪 ⇒ 不拒收但显形(否则它是闸门 8b 的一条暗道);
    #   A2 · 无来源数据句机器计数(DEC-219 · 计数不拦)· 自报 training_data_pct 原样并排,周会 / 月审两个数对着读。
    if not _is_execution_class(input_data):
        _unv = _citation_truth_scan(input_data.citations, check_kb=False)["unverifiable"]
        if _unv:
            update_log_entries.append(
                {
                    "audit": "a1_citation_unverifiable",
                    "classes": _unv,
                    "at": now_cn().isoformat(timespec="seconds"),
                }
            )
        # 裁定 C14:A2 数的是他写的句子 —— 机器从五行回填的 reasons / 证伪不计(止损那一句是他的价 · 不是无源数据句)
        _a2_reasons = None if "reasons" in _five_filled_of(input_data) else input_data.reasons
        _a2_fals = (
            None if "falsification" in _five_filled_of(input_data) else input_data.falsification
        )
        if _a2_reasons or _a2_fals:
            _a2 = unsourced_numeric_reading(
                _a2_reasons,
                _a2_fals,
                input_data.citations,
                input_data.training_data_pct,
            )
            update_log_entries.append(_a2)
            if _a2["unsourced_numeric_n"]:
                input_data.advisory_notes.append(
                    f"A2 读数(DEC-219 · 只计数不拦):reasons / 证伪里 {_a2['unsourced_numeric_n']} 句带数据而同行无来源标签、"
                    f"数字也不在 citations 里(共 {_a2['numeric_units_n']} 句带数据)· 例:{_a2['samples']} —— "
                    "下次在同一行补 `[MCP:…]` / `[PG:…]` / `[KB:…]` / `[HIST:decisions.…]` / `[WebSearch…]`;"
                    "读数落 update_log `dec219_unsourced_numeric`,周会 / 月审读"
                )

    sql = """
        INSERT INTO decisions (
            decision_date,
            stock_code,
            action_type,
            confidence,
            reasons,
            falsification,
            source,
            domain,
            cowork_output_link,
            calibrated_by_history,
            data_freshness_layer,
            source_chain,
            task_id,
            candidate_source,
            direction_key,
            entry_stage_at_decision,
            link_role_at_decision,
            parent_decision_id,
            -- DEC-079 P0-09 NEW(2026-05-23)· 10 高价值核心字段
            thesis_statement,
            pillars,
            risks,
            catalysts,
            scorecard,
            decision_quality_score,
            data_timeliness_snapshot,
            similar_cases_count,
            similar_win_rate,
            -- DEC-079 P0-09 follow-up NEW(2026-05-23 marathon Phase B1)· 26 字段扩
            annualized_expected_return,
            target_prices,
            benchmark_snapshot,
            stop_loss_trigger,
            max_drawdown_threshold,
            brinson_allocation_pct,
            brinson_stock_pct,
            brinson_timing_pct,
            brinson_sector_pct,
            prior_confidence,
            posterior_confidence,
            bayes_factor,
            ff5_exposures,
            quality_factor,
            liquidity_factor,
            contrarian_ratio,
            consensus_score,
            bias_flags,
            actually_executed,
            execution_gap_reason,
            outcome_score,
            position_before,
            position_after,
            account_snapshot,
            analysis_hours,
            -- DEC-079 Phase H4 final marathon ship(2026-05-23 周六晚)· 剩 22 字段扩 · 75/75 完整
            sell_dimension_scores,
            decision_score,
            financing_net_return,
            t1_return,
            t5_return,
            t20_return,
            t1_alpha,
            t5_alpha,
            t20_alpha,
            update_log,
            t60_pnl_pct,
            t120_pnl_pct,
            t250_pnl_pct,
            fetched_at,
            age_seconds,
            freshness_grade,
            account_id,
            over_envelope,
            confidence_color,
            ev_computed,
            rr_computed,
            rr_detail,
            realize_window_td,
            realize_basis,
            realize_deadline,
            -- DEC-163 批 1 NEW(2026-07-12)· 度量卫生 3 列
            decision_class,
            target_position_pct,
            disconfirming_evidence,
            -- DEC-170 W2 NEW(2026-07-25 · 0102)· U5 冷却门 2 列 + U3 折价明细 1 列
            incremental_evidence,
            same_day_seq,
            ev_position_discount,
            -- DEC-171 批1⑧ NEW(2026-08-01 · 0107)· 幂等键(可空 · partial unique)
            idempotency_key,
            -- 0139 NEW(2026-08-16 · 阶段 2 线B 首项)· 机械目标权重对账 5 列
            size_hint,
            sizing_basis,
            sizing_binding,
            size_deviation,
            size_deviation_reason,
            -- DEC-203 #276④ NEW(2026-08-29 · 0178)· 做T 隔离契约 2 列
            t_isolated,
            t_parent_decision_id,
            verdict_falsifier,
            observe_resolver,
            -- DEC-218 D0(2026-09-04 · 0222)· 主力周期段(闸门 20 · 买入类必 = early_markup)
            cycle_phase,
            -- DEC-289 P6(2026-10-16 · 0308)· 推翻协议
            override_of,
            override_basis
        )
        VALUES (
            NOW(),
            %(stock_code)s,
            %(action_type)s,
            %(confidence)s,
            %(reasons)s,
            %(falsification)s,
            %(source)s,
            %(domain)s,
            %(cowork_output_link)s,
            %(calibrated_by_history)s,
            %(data_freshness_layer)s,
            %(source_chain)s,
            %(task_id)s,
            %(candidate_source)s,
            %(direction_key)s,
            %(entry_stage_at_decision)s,
            %(link_role_at_decision)s,
            %(parent_decision_id)s::uuid,
            -- DEC-079 P0-09 NEW · 10 高价值核心字段 placeholder
            %(thesis_statement)s,
            %(pillars)s,
            %(risks)s,
            %(catalysts)s,
            %(scorecard)s,
            %(decision_quality_score)s,
            %(data_timeliness_snapshot)s,
            %(similar_cases_count)s,
            %(similar_win_rate)s,
            -- DEC-079 P0-09 follow-up · 26 字段 placeholder
            %(annualized_expected_return)s,
            %(target_prices)s,
            %(benchmark_snapshot)s,
            %(stop_loss_trigger)s,
            %(max_drawdown_threshold)s,
            %(brinson_allocation_pct)s,
            %(brinson_stock_pct)s,
            %(brinson_timing_pct)s,
            %(brinson_sector_pct)s,
            %(prior_confidence)s,
            %(posterior_confidence)s,
            %(bayes_factor)s,
            %(ff5_exposures)s,
            %(quality_factor)s,
            %(liquidity_factor)s,
            %(contrarian_ratio)s,
            %(consensus_score)s,
            %(bias_flags)s,
            %(actually_executed)s,
            %(execution_gap_reason)s,
            %(outcome_score)s,
            %(position_before)s,
            %(position_after)s,
            %(account_snapshot)s,
            %(analysis_hours)s,
            -- DEC-079 Phase H4 · 22 字段 placeholder
            %(sell_dimension_scores)s,
            %(decision_score)s,
            %(financing_net_return)s,
            %(t1_return)s,
            %(t5_return)s,
            %(t20_return)s,
            %(t1_alpha)s,
            %(t5_alpha)s,
            %(t20_alpha)s,
            %(update_log)s,
            %(t60_pnl_pct)s,
            %(t120_pnl_pct)s,
            %(t250_pnl_pct)s,
            %(fetched_at)s,
            %(age_seconds)s,
            %(freshness_grade)s,
            %(account_id)s,
            %(over_envelope)s,
            %(confidence_color)s,
            %(ev_computed)s,
            %(rr_computed)s,
            %(rr_detail)s,
            %(realize_window_td)s,
            %(realize_basis)s,
            %(realize_deadline)s,
            %(decision_class)s,
            %(target_position_pct)s,
            %(disconfirming_evidence)s,
            %(incremental_evidence)s,
            %(same_day_seq)s,
            %(ev_position_discount)s,
            %(idempotency_key)s,
            %(size_hint)s,
            %(sizing_basis)s,
            %(sizing_binding)s,
            %(size_deviation)s,
            %(size_deviation_reason)s,
            %(t_isolated)s,
            %(t_parent_decision_id)s,
            %(verdict_falsifier)s,
            %(observe_resolver)s,
            %(cycle_phase)s,
            %(override_of)s,
            %(override_basis)s
        )
        RETURNING decision_id
    """

    with conn.cursor() as cur:
        cur.execute(
            sql,
            {
                "stock_code": input_data.stock_code,
                "action_type": pg_action,
                "confidence": input_data.confidence,
                "reasons": input_data.reasons,
                "falsification": input_data.falsification,
                "source": input_data.source,
                "domain": input_data.domain,
                "cowork_output_link": input_data.cowork_output_link,
                "calibrated_by_history": input_data.calibrated_by_history,
                "data_freshness_layer": input_data.data_freshness_layer,
                "source_chain": Jsonb(source_chain),
                # DEC-075 NEW(2026-05-21)· lineage 三列
                "task_id": input_data.task_id,
                # ISSUE-0815P:LLM 没传就从 candidate_pool 回填(传了以它为准)·
                #   由 tool 层 `_resolve_candidate_source` 算好传入(同 entry_stage 范式:
                #   本函数保持单 INSERT cursor 契约,读逻辑一律在外面做)
                "candidate_source": candidate_source_resolved or input_data.candidate_source,
                "direction_key": input_data.direction_key,
                # DEC-122 批3-1 · 决策当刻 entry_stage 快照(tool 层代码读 candidate_pool · 非 LLM 传)
                "entry_stage_at_decision": entry_stage_snapshot,
                # B3-01 修(2026-06-16 审计)· 决策当刻 link_role 快照(读 active_directions · 非 LLM 传)
                "link_role_at_decision": link_role_snapshot,
                "parent_decision_id": input_data.parent_decision_id,
                # DEC-079 P0-09 NEW(2026-05-23)· 10 高价值核心字段
                # 全 Optional · None default · backwards compat 老调用 · pillars/risks/catalysts 用 Jsonb 包
                "thesis_statement": input_data.thesis_statement,
                "pillars": Jsonb(input_data.pillars) if input_data.pillars is not None else None,
                "risks": Jsonb(input_data.risks) if input_data.risks is not None else None,
                "catalysts": Jsonb(input_data.catalysts)
                if input_data.catalysts is not None
                else None,
                "scorecard": Jsonb(input_data.scorecard)
                if input_data.scorecard is not None
                else None,
                "decision_quality_score": input_data.decision_quality_score,
                "data_timeliness_snapshot": Jsonb(input_data.data_timeliness_snapshot)
                if input_data.data_timeliness_snapshot is not None
                else None,
                "similar_cases_count": input_data.similar_cases_count,
                "similar_win_rate": input_data.similar_win_rate,
                # DEC-079 P0-09 follow-up NEW(2026-05-23 marathon Phase B1)· 26 字段扩
                # 收益止损 5
                "annualized_expected_return": input_data.annualized_expected_return,
                "target_prices": Jsonb(input_data.target_prices)
                if input_data.target_prices is not None
                else None,
                "benchmark_snapshot": Jsonb(input_data.benchmark_snapshot)
                if input_data.benchmark_snapshot is not None
                else None,
                "stop_loss_trigger": input_data.stop_loss_trigger,
                "max_drawdown_threshold": input_data.max_drawdown_threshold,
                # Brinson 4
                "brinson_allocation_pct": input_data.brinson_allocation_pct,
                "brinson_stock_pct": input_data.brinson_stock_pct,
                "brinson_timing_pct": input_data.brinson_timing_pct,
                "brinson_sector_pct": input_data.brinson_sector_pct,
                # Bayes 3
                "prior_confidence": input_data.prior_confidence,
                "posterior_confidence": input_data.posterior_confidence,
                "bayes_factor": input_data.bayes_factor,
                # FF5 3
                "ff5_exposures": Jsonb(input_data.ff5_exposures)
                if input_data.ff5_exposures is not None
                else None,
                "quality_factor": input_data.quality_factor,
                "liquidity_factor": input_data.liquidity_factor,
                # 偏见 3
                "contrarian_ratio": input_data.contrarian_ratio,
                "consensus_score": input_data.consensus_score,
                "bias_flags": Jsonb(input_data.bias_flags)
                if input_data.bias_flags is not None
                else None,
                # 执行 outcome 3
                "actually_executed": input_data.actually_executed,
                "execution_gap_reason": input_data.execution_gap_reason,
                "outcome_score": input_data.outcome_score,
                # collateral 5
                "position_before": input_data.position_before,
                "position_after": input_data.position_after,
                "account_snapshot": input_data.account_snapshot,
                "analysis_hours": input_data.analysis_hours,
                # DEC-079 Phase H4 final marathon ship(2026-05-23 周六晚)· 22 字段扩 · 75/75 完整
                "sell_dimension_scores": Jsonb(input_data.sell_dimension_scores)
                if input_data.sell_dimension_scores is not None
                else None,
                "decision_score": input_data.decision_score,
                "financing_net_return": input_data.financing_net_return,
                "t1_return": input_data.t1_return,
                "t5_return": input_data.t5_return,
                "t20_return": input_data.t20_return,
                "t1_alpha": input_data.t1_alpha,
                "t5_alpha": input_data.t5_alpha,
                "t20_alpha": input_data.t20_alpha,
                # DEC-122 批3-6 · raw_action 审计条目 code 层 append(watch_add 折叠 hold 可审计)
                "update_log": Jsonb(update_log_entries) if update_log_entries else None,
                "t60_pnl_pct": input_data.t60_pnl_pct,
                "t120_pnl_pct": input_data.t120_pnl_pct,
                "t250_pnl_pct": input_data.t250_pnl_pct,
                "fetched_at": input_data.fetched_at,
                "age_seconds": input_data.age_seconds,
                "freshness_grade": input_data.freshness_grade,
                # DEC-132 Phase 1 · account_id(默认 main · 多账户隔离)+ over_envelope(闸门15 既成事实超信封 advisory 旗标)
                "account_id": input_data.account_id,
                "over_envelope": input_data.over_envelope,
                "confidence_color": input_data.confidence_color,
                "ev_computed": input_data.ev_computed,  # DEC-198 起恒 None(列保留历史可读)
                # DEC-198 · 系统侧 RR 复算对账锚(代码层 _compute_rr_advisory 填)
                "rr_computed": input_data.rr_computed,
                "realize_window_td": input_data.realize_window_td,
                "realize_basis": input_data.realize_basis,
                "realize_deadline": input_data.realize_deadline,
                "rr_detail": Jsonb(input_data.rr_detail)
                if input_data.rr_detail is not None
                else None,
                # DEC-163 批 1(2026-07-12)· 度量卫生 3 列(decision_class 由 tool 层
                # _derive_decision_class 映射矩阵推导后传入 · target/disconfirming LLM 直传)
                "decision_class": decision_class_resolved,
                "target_position_pct": input_data.target_position_pct,
                "disconfirming_evidence": input_data.disconfirming_evidence,
                # DEC-170 W2(2026-07-25 · 0102)· U5 闸门 17 + U3 折价(same_day_seq/
                # ev_position_discount 代码层填 · incremental_evidence LLM 传)
                "incremental_evidence": input_data.incremental_evidence,
                "same_day_seq": input_data.same_day_seq,
                "ev_position_discount": Jsonb(input_data.ev_position_discount)
                if input_data.ev_position_discount is not None
                else None,
                # DEC-171 批1⑧ · 幂等键(旧链 None · 新链 spec 必传 · 0107 partial unique)
                "idempotency_key": input_data.idempotency_key,
                # 0139 · 机械目标权重对账(前四列代码层填 · reason 由 LLM 传 · 见 _attach_size_hint)
                "size_hint": input_data.size_hint,
                "sizing_basis": input_data.sizing_basis,
                "sizing_binding": input_data.sizing_binding,
                "size_deviation": input_data.size_deviation,
                "size_deviation_reason": input_data.size_deviation_reason,
                "t_isolated": input_data.t_isolated,
                "t_parent_decision_id": input_data.t_parent_decision_id,
                # DEC-262 C1(0282)· 候选裁决 observe / reject 的结构化证伪 + 解判读数(闸门 20d' 核过 · 其余 NULL)
                "verdict_falsifier": (
                    Jsonb(input_data.verdict_falsifier)
                    if input_data.verdict_falsifier is not None
                    else None
                ),
                "observe_resolver": (input_data.observe_resolver or "").strip() or None,
                # DEC-218 D0(2026-09-04 · 0222)· 主力周期段(闸门 20 核过 · 非买入类可 NULL)
                "cycle_phase": input_data.cycle_phase,
                "override_of": input_data.override_of or None,
                "override_basis": Jsonb(input_data.override_basis)
                if input_data.override_basis
                else None,
            },
        )
        row = cur.fetchone()
        if row is None:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="insert_decision",
                root_cause="INSERT decisions RETURNING decision_id 真核空 · PG 异常",
            )
        decision_id: UUID = row[0]

    # DEC-072(2026-05-18)· INSERT decisions 成功后 · dispatch holdings/candidate_pool 共享同 conn
    # 真原子事务(decisions INSERT + holdings/candidate_pool 写入一起 commit · 防 decisions 落了
    # 但 holdings 没改的不一致状态)· 仅 stocks domain 触发(commodity_futures/lh_pig skip)
    _dispatch_to_holdings_or_candidate_pool(conn, input_data, decision_id)

    # 🔴 DEC-213 §1.1 / PLAN 4.3(2026-09-03)· **每笔买入成交自带出场结构** —— 同事务。
    #   位置必须在 `_dispatch_*` 之后(它刚把 holdings 的权重/成本更新到成交后的真值,
    #   兑现腿的终点权重与残仓保护位都读那两个数)、在 `conn.commit()` 之前
    #   (与决策行、holdings 行同生共死 —— 这正是「不许成交进了、腿没进」的落点)。
    #   ⚠️ 失败**不吞**:抛出去 ⇒ 整事务回滚 ⇒ 成交不落库(与 `_link_fill_to_plan`
    #   的「失败只 log」纪律相反,那条管的是「把已有预案标 executed」这类补记,
    #   而这一条管的是「这笔仓有没有出场载体」,漏了就是 lane-L2 那 20 个周期。)
    _attach_exit_structure_on_fill(
        conn, input_data, decision_id, pg_action, decision_class_resolved
    )

    # ⭐ DEC-204 / `#299` · fail-open 留痕落库(**同事务**,与决策行同生共死)
    # 单独一条 UPDATE 而不是塞进上面那条巨型 INSERT:本列的写入方是**闸**不是调用方,
    # 混进 INSERT 参数表会让人以为 LLM 能传它(它是 `exclude=True` 的代码层字段)。
    _w = getattr(input_data, "gate_waivers", None)
    if _w:
        conn.execute(
            "UPDATE decisions SET gate_waivers = %(w)s WHERE decision_id = %(d)s",
            {"w": Jsonb(_w), "d": decision_id},
        )
    # 🔴 拍板 #12 的账(0197)· 同事务落库 —— 与 gate_waivers 同范式同理由
    _ra = getattr(input_data, "redflag_advisory", None)
    if _ra:
        conn.execute(
            "UPDATE decisions SET redflag_advisory = %(a)s WHERE decision_id = %(d)s",
            {"a": Jsonb(_ra), "d": decision_id},
        )

    # commit 真核移到 with cursor 块外(审计 Agent 1 HIGH 2 钦定 · 防 cursor cleanup
    # 异常时 commit 顺序错位 · psycopg3 manual-commit 模式 · with conn 上下文管理器
    # 异常时自动 rollback)· DEC-072 包 dispatch 在同 conn · 共 1 次 commit
    conn.commit()
    flush_cash_alarms()  # 成交事实路的现金流水 P0 在提交之后发(评审 #9)
    if input_data.armed_triggers and input_data.domain == "stocks":
        # DEC-158 B7 · 武装落库(commit 后)顺手刷新本地台账页(lhb 19:50 / evening 07:30 武装完
        # 各渲染一次)· 渲染旁路失败不冒泡(render 内部兜底)· 必须在 commit 后(独立连接才可见)
        from src.render.trigger_dashboard import render_trigger_dashboard

        render_trigger_dashboard()
    # ── DEC-236 ①(2026-09-24)· 人侧判断 / 成交的理由进共享记忆 `holding_thesis`(作战台记得 ⇒ 全链看得见)──
    #    只对 stocks ∧ HUMAN_SOURCES ∧ 该票有 active 论点;写失败只 warning(不反噬已提交的决策行)。
    #    ⚠️ 走 pool 连接不走本函数的 raw conn:决策行已提交,共享记忆是另一张表的事;
    #       也让本函数的闸门序守卫(mock cursor 计数 · `test_record_decision_mcp`)不被钩子打扰。
    _post_commit_hooks(input_data, decision_id, candidate_source_resolved)
    return decision_id, pg_action


def _post_commit_hooks(
    input_data: DecisionInput, decision_id: Any, candidate_source_resolved: str | None
) -> None:
    """`insert_decision` 提交之后的两条旁路(DEC-236 ① / DEC-237 ①)· 任何失败只 warning."""
    try:
        from src.db.holding_divergence import append_user_note as _ayn
        from src.db.human_machine_divergence import HUMAN_SOURCES as _HS
        from src.db.pool import db_session as _dbs

        if input_data.domain == "stocks" and input_data.source in _HS and input_data.stock_code:
            with _dbs() as _pc:
                _ayn(
                    _pc,
                    code=str(input_data.stock_code),
                    account_id=str(getattr(input_data, "account_id", None) or "main"),
                    decision_id=str(decision_id),
                    decision_date=today_cn(),
                    action=str(input_data.action),
                    reasons=input_data.reasons,
                    thesis=input_data.thesis_statement,
                )
    except Exception as _e:  # noqa: BLE001
        logger.warning(
            f"insert_decision ·用户论点追加失败(不影响决策落库)· {type(_e).__name__}: {_e!s:.120}"
        )
    # ── DEC-237 ①(2026-09-24)· 主线候选 reject 理由缺板面读数 ⇒ 只标不拒(source_chain.board_reading_missing)──
    try:
        from src.db.pool import db_session as _dbs2
        from src.db.reject_reason_gate import board_reading_missing as _brm

        if _brm(
            action=str(input_data.action),
            candidate_source=candidate_source_resolved or input_data.candidate_source,
            cycle_phase=input_data.cycle_phase,
            reasons=input_data.reasons,
        ):
            with _dbs2() as _pc2, _pc2.cursor() as _cur2:
                _cur2.execute(
                    "UPDATE decisions SET source_chain = COALESCE(source_chain, '{}'::jsonb) || "
                    "'{\"board_reading_missing\": true}'::jsonb WHERE decision_id = %s",
                    (str(decision_id),),
                )
            logger.warning(
                f"insert_decision · {input_data.stock_code} 主线候选 reject 理由无板面读数 / 硬事实"
                f"(DEC-237 ① 只标不拒 · 周会念条数 · 质地不单独构成 reject)"
            )
    except Exception as _e:  # noqa: BLE001
        logger.warning(
            f"insert_decision · 板面软核失败(不影响落库)· {type(_e).__name__}: {_e!s:.120}"
        )


# ────────────────────────────────────────────────────────────
# 5a-2 · 可证伪声明落库(0130 · 阶段 0 A 项 · 2026-08-15)
# ────────────────────────────────────────────────────────────


# ────────────────────────────────────────────────────────────
# 5b · 1d 失败反思写入(reflections 表 · DEC-090)
# ────────────────────────────────────────────────────────────


class ReflectionInput(BaseModel):
    """record_reflection 真核输入(1d 失败反思 · DEC-090).

    轻量闸门(对齐 reflections 表 DB CHECK · 比 record_decision 5 闸门轻):
    failure_pattern(全集见 `src/db/reflections.FAILURE_PATTERNS` · 含 DEC-213 §1.4 出场类四值)/
    lesson_text(>=50 字 反偷懒)/ confidence_1_10(1-10)/ created_by(2 类)。
    红线 8:本 tool 由 part C decision_learning_task(用户触发 LLM)概念化失败后调 · 非后台 cron。
    """

    model_config = ConfigDict(extra="forbid")

    failure_pattern: Literal[
        "entry_stage_weight_error",
        "fundamental_signal_miss",
        "technical_overfit",
        "sentiment_trap",
        "liquidity_trap",
        "external_shock",
        "missed_opportunity",
        # ⚠️ DEC-172(2026-08-04 · 0111)· 执行断层:结论/kill 已客观命中但未落成交
        #   (预案有终态无 / 阈值命中被挂进「待裁」而非「待执行」/ 扳机 fired 未处置)。
        #   缺这一类时 08-03 的「kill 命中连续 3 天没执行」被迫归入 fundamental_signal_miss,
        #   把传导失败错记成认知失败 → 归因统计污染、真因永远查不出。
        "execution_gap",
        "exit_too_early",
        "profit_giveback",
        "capitulation_exit",
        "chase_entry",
    ] = Field(
        ...,
        description=(
            "失败模式 · 全集见 `src/db/reflections.FAILURE_PATTERNS`(单一真相):"
            + "entry_stage_weight_error / fundamental_signal_miss / technical_overfit / sentiment_trap / liquidity_trap / external_shock / missed_opportunity / execution_gap / **exit_too_early / profit_giveback / capitulation_exit / chase_entry**"
            + "。"
            "出场类四值判读指引(DEC-213 §1.4 / 0214 · 与 `exit_quality_daily` 列一一对应):`exit_too_early` 卖了以后又涨(post_exit_t5/t10/t20 显著为正)· `profit_giveback` 到过目标/峰值没兑现,回吐了(giveback_pct 高 · capture_ratio 低)· `capitulation_exit` 谷底割肉(出场点 ≈ mae 且出场后反弹)· `chase_entry` 追高进场(🔴 DEC-298 / 303 起只指没有资金意图依据的追价 · 原「栏杆外追价」那一半随买区栏杆 DEC-338 已退役;pre5 > 该板幅追高线〔主板 +13 / 20 板 +19 / 30 板 +25 · `ignition.BOARD_STRUCTURE` p90〕/ 距点火 0~3 日本身不算 —— 五行写明资金意图的强势买入失败按真实原因归类,这两个数写进 lesson_text 当读数)。🔴 **这四类禁止再塞进 `fundamental_signal_miss`(认知类)或 `execution_gap`(执行类)** —— 此前它们没有自己的格子,卖错全被迫归到那两格,归因统计因此查不出真因(lane-L7 F-06)。"
            "⚠️ execution_gap = 判断没错但没执行(kill 命中未卖 / 预案有终态无 / fired 未处置);"
            "**不要**把执行断层塞进 fundamental_signal_miss —— 那是认知类,会污染归因。"
        ),
    )
    lesson_text: str = Field(..., min_length=50, description="概念化教训 >=50 字(反偷懒)")
    confidence_1_10: int = Field(..., ge=1, le=10, description="教训置信度 1-10")
    created_by: Literal["decision_learning_llm", "user_manual", "system_auto"] = Field(
        ...,
        description=(
            "decision_learning_llm(LLM task)/ user_manual(手录)/ "
            "system_auto(DEC-128 A10 机器踏空反思)"
        ),
    )
    decision_id: str | None = Field(
        None,
        description=(
            "来源失败决策 decision_id(可选 · 无硬 FK · P3 起传了就必须真存在:完整 UUID 或唯一 ≥8 位前缀 · "
            "同 (decision_id, failure_pattern) 已有 active 反思 ⇒ 计数不新建)"
        ),
    )
    applicable_setup: dict[str, Any] = Field(
        default_factory=dict,
        description="泛化 setup {code?,stage?,theme?,domain?} · query_reflections @> 匹配",
    )


def insert_reflection(input_data: ReflectionInput, conn: psycopg.Connection[Any]) -> str:
    """写一条 reflections · 返回 reflection id(str)· 镜像 insert_decision(conn 由 tool 传 · commit 内置).

    psycopg.connect 无 row_factory → tuple row · 取 row[0](跟 insert_decision 同款)。
    psycopg.Error 不在此 catch(record_reflection tool try/except 统一 wrap MCPServerError · 跟 record_decision 同款)。
    DEC-110 C2:INSERT SQL 收敛到 src/db/reflections.py REFLECTION_INSERT_SQL(单一真相 · 连接逻辑仍走 MCP 直连 tuple-row)。
    """
    from src.db.reflections import REFLECTION_INSERT_SQL

    with conn.cursor() as cur:
        cur.execute(
            REFLECTION_INSERT_SQL,
            {
                "decision_id": input_data.decision_id,
                "failure_pattern": input_data.failure_pattern,
                "lesson_text": input_data.lesson_text,
                "applicable_setup": Jsonb(input_data.applicable_setup),
                "confidence_1_10": input_data.confidence_1_10,
                "created_by": input_data.created_by,
                # 0118:人/LLM 写的是真教训 —— 机器模板条走 intel_jobs 的 observation 口
                "status": "active",
            },
        )
        row = cur.fetchone()
        if row is None:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="insert_reflection",
                root_cause="INSERT reflections RETURNING id 真核空 · PG 异常",
            )
        reflection_id = row[0]
    conn.commit()
    return str(reflection_id)


def _resolve_reflection_decision_id(conn: Any, raw: str) -> str:
    """P3 · 反思挂的 decision_id 必须真存在:完整 UUID 或唯一 ≥8 位 hex 前缀 → 完整 id;否则抛可执行文案.

    为什么幂等必须先做这一步:30 日现查有 3 条反思挂在**不存在**的决策上(`b18fb89d-0000-0000-0000-000000000000`
    这种按前缀补 0 的伪 UUID)—— 失败队列按 `r.decision_id = d.decision_id` 去重,永远对不上 ⇒ 那条真失败一直
    留在队列里、被反复写反思;(decision_id, failure_pattern) 幂等在伪 id 上同样失效。
    """
    tok = _hist_norm(_HIST_PREFIX_RE.sub("", str(raw).strip(), count=1))  # 容 `decisions.` 前缀
    if not re.fullmatch(r"[0-9a-f]{8}[0-9a-f\-]*", tok):
        raise MCPServerError(
            component="mcp/record-decision",
            operation="reflection_decision_id",
            root_cause=(
                f"decision_id={raw!r} 不是 decisions 表的 UUID 或其 ≥8 位 hex 前缀 —— 传完整 UUID,"
                f"或只传前 8 位(写口按唯一前缀补全);不挂具体决策就整个省略 decision_id。"
            ),
        )
    n, full = _resolve_decision_id_tokens(conn, [tok]).get(tok, (0, None))
    if n == 1 and full:
        return full
    raise MCPServerError(
        component="mcp/record-decision",
        operation="reflection_decision_id",
        root_cause=(
            f"decision_id={raw!r} "
            + (
                f"前缀歧义(命中 {n} 条决策)—— 写更长的前缀或完整 UUID。"
                if n > 1
                else "在 decisions 表里不存在 —— 先 `query_decisions` 拿真 id;只知道前 8 位就**只传前 8 位**"
                "(写口按唯一前缀补全),**别用 0 补齐**(`xxxxxxxx-0000-0000-0000-000000000000` 会让反思挂在一个不存在的"
                "决策上:失败队列按 decision_id 去重永远对不上,同一条教训会被反复写)。"
            )
        ),
    )


def write_reflection(input_data: ReflectionInput, conn: Any) -> dict[str, Any]:
    """record_reflection 写入编排(P3 · 2026-09-28用户拍板):decision_id 真核 → execution_gap 分流 → 幂等 → 插入.

    - 分流:execution_gap ∧ 卖出侧决策 ∧ origin='owner' 持仓 ∧ 名下腿 fired ∧ 之后零卖出成交 ⇒ **拒收**,
      指路 `set_holding_divergence`(DEC-209「预案 = 参考 · 不追问」· 人机分歧不是执行断层);
    - 幂等:同 (decision_id, failure_pattern) 已有 active ⇒ 不新建,原条 `applicable_setup.recurrence_n` +1
      并追加 `recurrence_log`;返 `status='recurrence_counted'` + 原条 id;
    - 其余 ⇒ `insert_reflection` 照旧新建(无 decision_id 的反思不做幂等 · 没有配对键)。
    判据与 SQL 住 `src/db/reflections.py`(单一真相);本函数只编排 + 写拒收文案。
    """
    from src.db import reflections as refl

    if input_data.decision_id:
        did = _resolve_reflection_decision_id(conn, input_data.decision_id)
        if did != input_data.decision_id:
            input_data = input_data.model_copy(update={"decision_id": did})
        if input_data.failure_pattern == "execution_gap":
            probe = refl.probe_execution_gap_divergence(conn, did)
            if refl.is_human_machine_divergence(probe):
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="reflection_route_divergence",
                    root_cause=_divergence_route_message(conn, probe or {}),
                )
        refl.lock_pair(conn, did, input_data.failure_pattern)
        existing = refl.find_active_same_pair(conn, did, input_data.failure_pattern)
        if existing is not None:
            setup = refl.recurrence_setup(
                existing["applicable_setup"],
                at=now_cn().isoformat(timespec="seconds"),
                created_by=input_data.created_by,
                confidence_1_10=input_data.confidence_1_10,
                lesson_text=input_data.lesson_text,
            )
            refl.bump_recurrence(conn, existing["id"], setup)
            conn.commit()
            n = setup[refl.RECURRENCE_N_KEY]
            return {
                "reflection_id": existing["id"],
                "status": "recurrence_counted",
                "recurrence_n": n,
                "note": (
                    f"已存在 · 计数 +1(决策 {did[:8]} × {input_data.failure_pattern} 已有 active 反思 "
                    f"{existing['id'][:8]} · 本次不新建行,只在原条 applicable_setup.recurrence_n={n} / "
                    f"recurrence_log 追加一条)—— 同一件事重报 N 次是计数不是 N 条教训;"
                    f"若这次真有新机制,换对应的 failure_pattern 另写,或在周会裁把原条标 superseded 后重写。"
                ),
            }
    rid = insert_reflection(input_data, conn)
    return {"reflection_id": rid, "status": "recorded"}


def _divergence_route_message(conn: Any, probe: dict[str, Any]) -> str:
    """P3 分流拒收文案(可执行:给出 `set_holding_divergence` 的真实参数 · 已 open 就说不用再记)."""
    from src.db.holding_divergence import is_open, read_divergence

    code = str(probe.get("code") or "")
    acct = str(probe.get("account_id") or "main")
    did = str(probe.get("decision_id") or "")
    first: Any = probe.get("first_fired_at")
    first_s = first.strftime("%m-%d %H:%M") if hasattr(first, "strftime") else str(first)
    try:
        opened = is_open(read_divergence(conn, code, acct))
    except Exception:  # noqa: BLE001 · 读不到分歧态不影响分流结论,只少一句提示
        opened = False
    tail = (
        "✅ 该票分歧态**已经 open** —— 这件事已在正确的格子里,什么都不用再记。"
        if opened
        else (
            f"改走:`set_holding_divergence(code='{code}', state='open', reason='<用户论点一句 + 庭为什么要减 · ≥10 字>', "
            f"court_decision_id='{did}', account_id='{acct}')`(前提:该票有 active holding_thesis;"
            f"若裁决庭今晚要显式收掉那张减仓预案,先 `review_trade_plan(plan_id=<那张预案>, action='court_dispose', "
            f"ruling='<≥10 字 · 为什么维持>')` 再开分歧态)。"
        )
    )
    return (
        f"record_reflection 拒收(P3 · DEC-209「预案 = 参考 · 不追问」+用户2026-09-28 裁定):决策 {did[:8]}"
        f"({probe.get('action_type')} · {code})是**卖出侧**裁决,持仓来源 origin='owner',名下预案腿已 fired "
        f"{probe.get('fired_n')} 次({first_s} 起)而此后**零卖出成交** ⇒ 这是**人机分歧**,不是 execution_gap"
        f"(执行断层)。分歧谁对由周会人机分歧记分卡(`query_divergence_scorecard`)按后续走势判,不进反思库。{tail} "
        f"不受本条影响的:买入侧执行断层、system / mixed 来源持仓、腿从没响过的减仓 —— 它们照旧可以写 execution_gap。"
    )


# ────────────────────────────────────────────────────────────
# 6 · MCP server 真核构建
# ────────────────────────────────────────────────────────────


# ────────────────────────────────────────────────────────────
# DEC-158 E1 · void_execution 冲正(三账本可逆 · 2026-07-04)
# ⚠️ DEC-158 钦定 · 重大变更需用户当场拍板 · 详 docs/proposals/DEC-158-PLAN-*.md §4 Batch E
# ────────────────────────────────────────────────────────────

_VOID_SUPPORTED_BUY = ("buy", "conditional_buy")
_VOID_SUPPORTED_SELL = ("sell",)  # clear 落 PG 时已映射 sell
_VOID_SUPPORTED_REDUCE = ("reduce_30", "reduce_50")


#: 冲正存档目录覆写(测试用 · None = 仓库 `logs/void_archive` · pytest 下只有设了它才写盘)
VOID_ARCHIVE_DIR: Any = None


#: 冲正存档临时档后缀(低项 N4 · 台账 #1163:先写临时档 → 提交库事务 → 改名为正式档 · 提交失败删临时档)
VOID_ARCHIVE_TMP_SUFFIX = ".tmp"
#: 残留告警只报早于本次调用开始这么多秒的临时档(别的冲正此刻正在「写临时档 → 提交」两步之间的不误报)
VOID_ARCHIVE_LEFTOVER_MIN_AGE_S = 60


def _void_archive_dir() -> Any:
    """冲正存档目录(`VOID_ARCHIVE_DIR` 覆写 · 否则仓库 `logs/void_archive`)· pytest 下没设覆写 ⇒ None(不写盘 · 护栏同 B4 快照)."""
    import os as _os
    from pathlib import Path as _Path

    from src.db.db_safety import PYTEST_RUN_ENV

    if _os.environ.get(PYTEST_RUN_ENV) == "1" and VOID_ARCHIVE_DIR is None:
        return None
    return (
        _Path(VOID_ARCHIVE_DIR)
        if VOID_ARCHIVE_DIR is not None
        else _Path(__file__).resolve().parents[2] / "logs" / "void_archive"
    )


def void_archive_leftovers(d: Any = None, *, older_than: float | None = None) -> list[str]:
    """存档目录里残留的临时档名(上一次冲正在「写临时档 → 提交 → 改名」中间被打断 · 不自动处理 · 只读).

    `older_than`(epoch 秒)给了 ⇒ 只列修改时刻早于它的(正在两步之间的别的冲正不算残留)."""
    base = d if d is not None else _void_archive_dir()
    if base is None or not base.is_dir():
        return []
    out: list[str] = []
    for p in base.glob(f"void_*.json{VOID_ARCHIVE_TMP_SUFFIX}"):
        try:
            if older_than is not None and p.stat().st_mtime >= older_than:
                continue
        except OSError:
            continue  # 别的冲正刚好改名 / 删了 ⇒ 不是残留
        out.append(p.name)
    return sorted(out)


def _void_archive_stage(
    payload: dict[str, Any], decision_id: str, *, started_at: float | None = None
) -> Any:
    """① 冲正存档第一步(6-14 手工脚本范式转正)· 内容 = 冲正**前**的决策 / 持仓 / 现金行快照,写成临时档 · 返临时档路径.

    🔴 低项 N4(2026-11-12 · 台账 #1163):原「库事务提交之后才落盘」⇒ 提交与落盘之间进程被杀会丢快照。现在三步:
    提交**之前**写临时档(本函数)→ 提交成功改名为正式档(`_void_archive_finalize`)→ 提交失败删临时档(`_void_archive_discard`)。
    拒收 / 回滚不留孤儿存档(第四轮评审的不变量照守:临时档只在全部核对过、就要提交那一刻才写)。
    目录里见到残留临时档(上次在中间被打断 · 只认早于本次调用开始 `VOID_ARCHIVE_LEFTOVER_MIN_AGE_S` 秒的)⇒ 记一条 warning,
    不自动处理(库里那条冲正提没提交要人核)。临时档名带进程号与随机后缀:同一 `decision_id` 同一秒并发冲正不共用一个档名
    (输的那次删档不会删到赢的那次)。写失败 ⇒ error 告警 + 返 None(存档是留证非闸门 · 冲正照常提交 · 回执 `archive=None` 不静默)。
    """
    import os as _os
    import secrets as _secrets
    import time as _time

    d = _void_archive_dir()
    if d is None:
        return None
    t0 = started_at if started_at is not None else _time.time()
    try:
        d.mkdir(parents=True, exist_ok=True)
        left = void_archive_leftovers(d, older_than=t0 - VOID_ARCHIVE_LEFTOVER_MIN_AGE_S)
        if left:
            logger.warning(
                f"void_execution · 冲正存档目录里有 {len(left)} 份残留临时档(上次冲正在提交前后被打断 · 不自动处理 · "
                f"请人工核对库里那条冲正有没有提交):{' / '.join(left[:5])}"
            )
        p = d / (
            f"void_{decision_id}_{now_cn().strftime('%Y%m%d_%H%M%S')}_{_os.getpid()}_{_secrets.token_hex(3)}"
            f".json{VOID_ARCHIVE_TMP_SUFFIX}"
        )
        p.write_text(
            json.dumps(payload, ensure_ascii=False, indent=1, default=str), encoding="utf-8"
        )
        return p
    except Exception as e:  # noqa: BLE001 · 存档失败不阻断冲正(archive 是留证非闸门)· error 级(不静默)
        logger.error(
            f"void_execution · 冲正存档临时档没写成(冲正照常提交 · 冲正前快照只剩回执与日志)· {decision_id} · "
            f"{type(e).__name__}: {e}"
        )
        return None


def _void_archive_finalize(tmp: Any, decision_id: str) -> str | None:
    """提交成功 ⇒ 临时档改名为正式档(同目录 `replace` · 原子)· 返正式档路径 · 改名失败 ⇒ error + None(临时档留在原处)."""
    if tmp is None:
        return None
    try:
        final = tmp.with_name(tmp.name[: -len(VOID_ARCHIVE_TMP_SUFFIX)])
        tmp.replace(final)
        return str(final)
    except Exception as e:  # noqa: BLE001 · 冲正已提交 ⇒ error 级(不静默)
        logger.error(
            f"void_execution · 冲正已提交但存档改名失败(快照留在临时档 {tmp})· {decision_id} · "
            f"{type(e).__name__}: {e}"
        )
        return None


def _void_archive_discard(tmp: Any) -> None:
    """提交失败 ⇒ 删临时档(库里没冲正就不留「冲正存档」)· 删不掉只 warning(下次调用会报残留)."""
    if tmp is None:
        return
    try:
        tmp.unlink(missing_ok=True)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"void_execution · 提交失败后删临时档失败 {tmp} · {type(e).__name__}: {e}")


# rule:holding.protection_rolls_daily
def _undo_fill_plan_effects(
    conn: psycopg.Connection,
    *,
    decision_id: str,
    code: Any,
    acct: str,
    pg_action: str,
    reason: str,
    stops_out: dict[str, Any] | None = None,
) -> list[str]:
    """冲正的预案层(void_execution ⑤ · 同事务):① 按 update_log 的 `plan_link` 记录撤回单状态与腿;
    ② 冲正的是买入且冲正后已无持仓 ⇒ 这笔买入成交钩子建的出场单(source_decision_id = 本决策)随撤;
    ③ 止损腿(`_void_stop_leg_notes` · 派工单 CFIX 第 4 条):持仓重新出现 ⇒ 同事务补两条止损腿 · 冲正加仓 ⇒ 收紧过的不回退。"""
    from src.db import trade_plans as _tp

    with conn.cursor(row_factory=tuple_row) as cur:
        cur.execute(
            "SELECT e FROM decisions d, jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e "
            "WHERE d.decision_id = %s::uuid AND e->>'event' = 'plan_link'",
            (decision_id,),
        )
        links: list[dict[str, Any]] = []
        for (entry,) in cur.fetchall():
            links.extend(x for x in (entry or {}).get("links") or [] if isinstance(x, dict))
    notes = _tp.undo_fill_links(conn, links, reason=reason) if links else []
    if pg_action in _VOID_SUPPORTED_BUY and code:
        with conn.cursor(row_factory=tuple_row) as cur:
            cur.execute(
                "SELECT 1 FROM holdings WHERE code = %s AND account_id = %s AND closed_at IS NULL",
                (code, acct),
            )
            still_held = cur.fetchone() is not None
            cur.execute(
                "SELECT plan_id::text FROM trade_plans WHERE source_decision_id = %s::uuid "
                "AND side = ANY(%s) AND status = ANY(%s)",
                (decision_id, ["sell", "reduce"], list(_tp.LIVE_STATUS)),
            )
            exit_plans = [str(r[0]) for r in cur.fetchall()]
        for pid in exit_plans:
            if still_held:
                notes.append(f"出场单 {pid[:8]} 保留(冲正后仍有持仓 · 它在护余下的仓)")
                continue
            _tp.court_dispose_plan(
                conn,
                pid,
                ruling=f"成交冲正(decision {decision_id})⇒ 本笔买入建的出场单随撤 · 冲正后无持仓 · {reason[:200]}",
                actor="research_court",
            )
            notes.append(f"出场单 {pid[:8]} 随冲正收口(冲正后无持仓)")
    notes.extend(
        _void_stop_leg_notes(
            conn,
            decision_id=decision_id,
            code=code,
            acct=acct,
            pg_action=pg_action,
            stops_out=stops_out,
        )
    )
    return notes


#: 冲正回执里止损腿那几句的前缀(`void_execution_impl` 据它把这几句也印进确认卡的持仓一行)
VOID_STOP_NOTE_PREFIX = "止损腿 · "


# rule:holding.protection_rolls_daily
# rule:desk.stop_one_effective
def _void_stop_leg_notes(
    conn: psycopg.Connection,
    *,
    decision_id: str,
    code: Any,
    acct: str,
    pg_action: str,
    stops_out: dict[str, Any] | None,
) -> list[str]:
    """冲正对止损腿的那一半(派工单 CFIX 第 4 条 · 同事务):

    - 冲正卖出 / 减仓让持仓重新出现(股数 > 0)⇒ 调 08:50 补两条止损腿的那条路(`holding_stops.ensure_two_stops` · 只管这一只):
      清仓那一刻 `position_closed` 关掉的腿不留可逆记录,原先冲正之后持仓回来了、止损 0 条;补不上的进 `stops_out['missing']`
      (调用方提交之后推 P0);
    - 冲正的是买入(加仓)⇒ 这笔成交收紧 / 抬过的止损腿**不回退**(只收紧方向是安全的)· 回执写一句。
    """
    out: list[str] = []
    if not code:
        return out
    if pg_action in _VOID_SUPPORTED_BUY:
        with conn.cursor(row_factory=tuple_row) as cur:
            cur.execute(
                "SELECT trigger_id, leg, k, mechanical_checks -> k ->> 'from', mechanical_checks -> k ->> 'to' "
                "FROM trigger_ledger, unnest(ARRAY['tightened_by_fill', 'raised_by_fill']) AS k "
                "WHERE code = %s AND status = 'armed' AND mechanical_checks -> k ->> 'decision_id' = %s",
                (str(code), decision_id),
            )
            for tid, leg, _k, frm, to in cur.fetchall():
                out.append(
                    f"{VOID_STOP_NOTE_PREFIX}#{tid}({leg})在这笔加仓时由 {frm} 收紧到 {to} · 冲正不回退"
                    "(止损只收紧方向是安全的)"
                )
        return out
    with conn.cursor(row_factory=tuple_row) as cur:
        cur.execute(
            "SELECT 1 FROM holdings WHERE code = %s AND account_id = %s AND closed_at IS NULL "
            "AND COALESCE(quantity_shares, 0) > 0",
            (code, acct),
        )
        if cur.fetchone() is None:
            return out
    from src.db.holding_stops import ensure_two_stops

    got = ensure_two_stops(conn, today=today_cn(), push=False, codes=[str(code)])
    kind = {"structure": "结构止损", "disaster": "灾难止损"}
    done = [
        f"{kind.get(x['leg'], x['leg'])} #{x['trigger_id']} {x['price']:g}"
        for x in got["backfilled"]
    ]
    if done:
        out.append(
            f"{VOID_STOP_NOTE_PREFIX}已重挂(冲正后持仓回来了 · 同一事务补两条止损腿):"
            + " · ".join(done)
        )
    # 派工单 CFIX 第 9 条起补腿逐票保存点:抛错不冒到冲正事务里,进 `failed` ⇒ 这里按「两条都没重挂上」说破并推 P0
    missing = [
        *got["missing"],
        *(
            {"code": x["code"], "leg": lg, "why": f"补腿抛错 {x.get('error')}"}
            for x in got.get("failed") or []
            for lg in ("structure", "disaster")
        ),
    ]
    for x in missing:
        out.append(f"{VOID_STOP_NOTE_PREFIX}🚨 {kind.get(x['leg'], x['leg'])}没重挂上:{x['why']}")
    if not done and not missing:
        out.append(f"{VOID_STOP_NOTE_PREFIX}两条止损腿都在位(冲正前后不缺)")
    if stops_out is not None and missing:
        stops_out.setdefault("missing", []).extend(missing)
    return out


def void_execution_impl(decision_id: str, reason: str) -> dict[str, Any]:
    """E1 · 错误成交冲正:decisions 标 voided + holdings 重算 + cash 反向回补(单事务).

    闸门:reason ≥20 字 / 决策存在且 stocks / actually_executed=True 才可冲 / 未 voided 过。
    分支:buy 类 → phantom_purge 内核删 entry 重算 WAC;sell → 重开(closed_at 置 NULL);
    reduce → history 有该 decision entry 才可逆(E3③ 前旧 reduce 无痕 → 诚实报错走人工)。
    SERIALIZABLE 单事务 · commit 后二次验证 · 冲正后推确认卡(best-effort)。
    """
    import time as _time

    _void_t0 = _time.time()  # 残留临时档只认早于本次调用开始一段时间的(低项 N4)
    if not reason or len(reason.strip()) < 20:
        raise MCPServerError(
            component="mcp/record-decision",
            operation="void_execution",
            root_cause=f"reason 必填且 ≥20 字(冲正要可审计)· 收到 {len((reason or '').strip())} 字",
        )
    from src.db import holdings as _holdings
    from src.db.accounts import apply_cash_reversal_raw as _cash_rev

    with psycopg.connect(_build_pg_conn_str()) as conn:
        conn.isolation_level = psycopg.IsolationLevel.SERIALIZABLE
        with conn.cursor() as cur:
            cur.execute(
                "SELECT row_to_json(d) FROM decisions d WHERE decision_id = %s::uuid",
                (decision_id,),
            )
            drow = cur.fetchone()
            if drow is None:
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="void_execution",
                    root_cause=f"decision_id={decision_id} 不存在",
                )
            dec = drow[0]
            code = dec.get("stock_code")
            pg_action = str(dec.get("action_type") or "")
            acct = str(dec.get("account_id") or "main")
            if dec.get("domain") != "stocks":
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="void_execution",
                    root_cause=f"仅 stocks domain 可冲正(账本链)· 决策 domain={dec.get('domain')}",
                )
            if dec.get("voided_at") is not None:
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="void_execution",
                    root_cause=f"该决策已于 {dec.get('voided_at')} 冲正过 · 不可重复冲",
                )
            if dec.get("actually_executed") is not True:
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="void_execution",
                    root_cause=(
                        "闸门:仅 actually_executed=True(真实成交)可冲正 · "
                        "AI 建议/未执行决策无账本影响无需冲(误录建议直接忽略即可)"
                    ),
                )
            # ① 存档(决策 + 持仓 + cash 行快照)
            cur.execute(
                "SELECT row_to_json(h) FROM holdings h WHERE code = %s AND account_id = %s",
                (code, acct),
            )
            hrow = cur.fetchone()
            cur.execute(
                "SELECT row_to_json(c) FROM cash_ledger c WHERE decision_id = %s::uuid",
                (decision_id,),
            )
            crow = cur.fetchone()
        # ① 存档内容此刻(改库之前)取快照;临时档在**全部核对过、就要提交**那一刻才写,提交成功才改名为正式档
        #    (第四轮评审:拒收 / 回滚不留孤儿存档 · 低项 N4:提交与落盘之间被打断不丢快照)
        archive_payload = {
            "decision": dec,
            "holdings_before": hrow[0] if hrow else None,
            "cash_ledger_row": crow[0] if crow else None,
            "void_reason": reason,
        }
        # ② decisions 标 voided · 🔴 2026-09-16:同时给 update_log 里的执行条目打 voided_at,
        #    record_execution 的 E3② 幂等检测只认**未 voided** 的条目 ⇒ 「冲正后重报」真能走通
        #    (原来冲正不碰 update_log,同 decision 重报永远 duplicate_execution_ignored)。
        conn.execute(
            """
            UPDATE decisions SET voided_at = now(), void_reason = %(reason)s,
                update_log = COALESCE((
                    SELECT jsonb_agg(
                        CASE WHEN e->>'audit' = 'dec128_execution' AND e->>'voided_at' IS NULL
                             THEN e || jsonb_build_object('voided_at', now()::text,
                                                          'void_reason', %(reason)s::text)
                             ELSE e END
                        ORDER BY ord)
                    FROM jsonb_array_elements(COALESCE(update_log, '[]'::jsonb))
                         WITH ORDINALITY AS t(e, ord)
                ), '[]'::jsonb)
            WHERE decision_id = %(id)s::uuid
            """,
            {"reason": reason, "id": decision_id},
        )
        # ③ holdings 重算(按 action 分支 · 不支持的诚实报错回滚)
        holdings_action: str
        exact_reversal = False  # 2026-09-16 · 减仓精确逆运算成立时不标 ledger_gap
        if pg_action in _VOID_SUPPORTED_BUY:
            try:
                _holdings._phantom_purge_raw(
                    conn,
                    code=str(code),
                    phantom_decision_id=decision_id,
                    purge_decision_id=decision_id,
                    account_id=acct,
                )
            except ValueError as e:
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="void_execution",
                    root_cause=(
                        f"holdings 重算失败(该买入 entry 不可自动逆 · 如已清仓/无痕)· 人工核:{e}"
                    ),
                ) from e
            # 2026-07-05 统一修改批:void buy 后按剩余 buy entries 重算 last_buy_date
            # (原样保留今日值 → T+1 闸误拦既有持仓当日合法卖出 · 保守误拦也是错)
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE holdings h SET last_buy_date = (
                        SELECT max((e->>'date')::date)
                        FROM jsonb_array_elements(h.cost_basis_history) e
                        WHERE e->>'action' IN ('buy','add','add_50','add_100','conditional_buy')
                    )
                    WHERE h.code = %s AND h.account_id = %s AND h.closed_at IS NULL
                    """,
                    (code, acct),
                )
            holdings_action = "phantom_purge(WAC 重算 + last_buy_date 重算)"
        elif pg_action in _VOID_SUPPORTED_SELL:
            _uc = _holdings._unclose_raw(
                conn,
                code=str(code),
                account_id=acct,
                decision_id=decision_id,
                purge_decision_id=decision_id,
            )
            if _uc.get("refused"):
                # 第三轮评审:这笔清仓之后还有别的成交 ⇒ 整笔冲正拒收(上面已标的 voided_at 随事务回滚 · 不重开 · 不删归档)
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="void_execution",
                    root_cause=f"卖出冲正拒收:{code} " + " / ".join(_uc.get("notes") or []),
                )
            if not _uc.get("reopened"):
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="void_execution",
                    root_cause=(
                        f"卖出冲正失败:{code} 无 closed 持仓行可重开"
                        "(可能已重新建仓覆盖 · 人工核对账本)"
                    ),
                )
            exact_reversal = bool(_uc.get("exact"))
            # ⚠️ DEC-173 批2 · 清仓时归档的那一行 holding_cycles 必须随重开撤销,
            # 否则该周期会被**同时计两次**(holdings 里活着 + 归档里也有)⇒ lifetime 虚高。
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM holding_cycles hc USING holdings h "
                    "WHERE hc.code = h.code AND hc.account_id = h.account_id "
                    "AND hc.cycle_seq = h.cycle_seq AND h.code = %s AND h.account_id = %s "
                    "RETURNING hc.cycle_id",
                    (code, acct),
                )
                _undone = cur.fetchall()
            holdings_action = f"重开持仓(closed_at→NULL)+ 撤销周期归档 {len(_undone)} 行 · " + (
                f"清仓条目已移除、回笼与已实现已退回({float(_uc['restored_shares']):g} 股)"
                if exact_reversal
                else "清仓条目未能精确逆运算(" + " / ".join(_uc.get("notes") or []) + ")"
            )
        elif pg_action in _VOID_SUPPORTED_REDUCE:
            try:
                _un = _holdings._unreduce_raw(
                    conn,
                    code=str(code),
                    account_id=acct,
                    decision_id=decision_id,
                    purge_decision_id=decision_id,
                )
            except ValueError as e:
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="void_execution",
                    root_cause=f"减仓冲正失败(不做近似 · 请人工处理):{e}",
                ) from e
            exact_reversal = bool(_un.get("exact"))
            holdings_action = (
                f"减仓精确逆运算:股数 {float(_un['shares_before']):g} → "
                f"{float(_un['shares_after']):g}(+{float(_un['restored_shares']):g})· "
                "cost_price 不动 · realized_pnl / total_recovered "
                + ("已按 entry 回退" if exact_reversal else "未回退(记 gap)")
                + ((" · " + " / ".join(_un["notes"])) if _un.get("notes") else "")
            )
        else:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="void_execution",
                root_cause=(
                    f"action_type={pg_action} 不支持自动冲正(支持 buy/conditional_buy/sell/"
                    "reduce_30/reduce_50)· 请人工处理"
                ),
            )
        _gap_row = None
        ledger_replay: dict[str, Any] | None = None
        if not exact_reversal:  # 2026-09-16 · 减仓精确逆运算 ⇒ 三口径已回真值,不标缺口
            from src.db.holdings_ledger import replay_active_raw as _replay_active

            ledger_replay = _replay_active(conn, code=str(code), account_id=acct)
            if not ledger_replay.get("replayed"):
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE holdings SET ledger_gap_n = ledger_gap_n + 1 "
                        "WHERE code = %s AND account_id = %s RETURNING ledger_gap_n",
                        (code, acct),
                    )
                    _gap_row = cur.fetchone()
        if _gap_row is not None:
            logger.critical(
                f"void_execution · {code} 账本三口径已标不完整(ledger_gap_n={_gap_row[0]})· "
                "冲正后无在场持仓可当场重放 ⇒ pnl_pct_net 返 None(诚实缺省 · DEC-173 批2)· "
                "修复走 `scripts/repair_voided_fill_ledger.py`(先 dry-run)"
            )

        cash_reversed = False
        with conn.cursor() as cur:
            cur.execute(
                "SELECT ledger_id, delta, reason FROM cash_ledger WHERE decision_id = %s::uuid",
                (decision_id,),
            )
            cl = cur.fetchone()
        if cl is not None and cl[1] is not None:
            _orig_ledger_id, _orig_delta, _orig_reason = cl[0], cl[1], cl[2]
            cash_reversed = _cash_rev(
                conn,
                account_id=acct,
                marker=f"void:{decision_id}#{_orig_ledger_id}",
                code=str(code) if code else None,
                delta=-_orig_delta,
            )
            conn.execute(
                "UPDATE cash_ledger SET decision_id = NULL, reason = %s WHERE ledger_id = %s",
                (f"voided:{decision_id}#{_orig_ledger_id}:{_orig_reason or ''}", _orig_ledger_id),
            )
        # ⑤ 🔴 2026-10-09(「腿 × 情况」矩阵 · 撤销成交格):原冲正只回滚持仓 / 现金,预案层一个字不动 ⇒
        #    这笔成交标成 executed / partial 的单仍是「已执行」、被它消耗的腿仍是「已成交」、买入成交钩子
        #    (DEC-213 §1.1)建的出场单仍挂着保护一笔不存在的仓。按成交时记下的撤回记录逐项还原(同一事务)。
        _stops_out: dict[str, Any] = {}
        plan_undo = _undo_fill_plan_effects(
            conn,
            decision_id=decision_id,
            code=code,
            acct=acct,
            pg_action=pg_action,
            reason=reason,
            stops_out=_stops_out,
        )
        # 派工单 CFIX 第 4 条:止损腿那几句也印进确认卡的持仓一行(腿已重挂 / 没重挂上 / 收紧过的不回退)
        _stop_lines = [n for n in plan_undo if n.startswith(VOID_STOP_NOTE_PREFIX)]
        if _stop_lines:
            holdings_action = f"{holdings_action} · " + " · ".join(_stop_lines)
        # ⑥ 🔴 2026-11-11(B1 合入后评审 · 迁移 0336):冲正的是**作战台指令自身那笔成交** ⇒ 指令行 `fill_status`
        #    `filled` → `voided`(留痕:冲正时刻 / 谁冲的 / 原成交价 · 股数 · 时刻)· 不回写则指令账 / 面板 / 段 C / 自评 / 日报
        #    照显示「已成交」。`voided` 不在在途集合 ⇒ 挂单扫不会重新扫成交;同一决策重报 ⇒ `mark_directive_filled` 写回 filled。
        #    不是指令 / 不是已成交 ⇒ 0 行(普通对话成交照旧)。
        from src.db.desk_fill import mark_fill_voided

        _live_ex = [
            e
            for e in (dec.get("update_log") or [])
            if isinstance(e, dict)
            and e.get("audit") == "dec128_execution"
            and e.get("voided_at") is None
        ]
        _ex = _live_ex[-1] if _live_ex else {}
        directive_fill = mark_fill_voided(
            conn,
            decision_id,
            by="void_execution",
            reason=reason,
            fill_price=_ex.get("fill_price"),
            shares=_ex.get("quantity_shares"),
            executed_at=_ex.get("executed_at"),
        )
        # ① 存档:提交之前写临时档 · 提交成功改名为正式档 · 提交失败删临时档(低项 N4)
        archive_tmp = _void_archive_stage(archive_payload, decision_id, started_at=_void_t0)
        try:
            conn.commit()
        except Exception:
            _void_archive_discard(archive_tmp)
            raise
    archive_path = _void_archive_finalize(archive_tmp, decision_id)
    if _stops_out.get("missing"):
        # 派工单 CFIX 第 4 条:冲正后持仓回来了但止损腿没重挂上 ⇒ 提交之后推 P0(不在持锁事务里联网)
        from src.db.holding_stops import push_no_exec_stop_p0

        push_no_exec_stop_p0(_stops_out["missing"], today_cn())

    # ⑤ commit 后二次验证(独立连接 · 防"以为冲了没冲")
    with psycopg.connect(_build_pg_conn_str()) as vconn, vconn.cursor() as vcur:
        vcur.execute(
            "SELECT voided_at IS NOT NULL FROM decisions WHERE decision_id = %s::uuid",
            (decision_id,),
        )
        vrow = vcur.fetchone()
        verified_voided = bool(vrow and vrow[0])
        vcur.execute(
            "SELECT 1 FROM cash_ledger WHERE reason LIKE %s LIMIT 1", (f"void:{decision_id}%",)
        )
        verified_cash = vcur.fetchone() is not None
    result = {
        "decision_id": decision_id,
        "status": "voided",
        "holdings_action": holdings_action,
        "plan_undo": plan_undo,
        "cash_reversed": cash_reversed,
        "verified": {"decisions_voided": verified_voided, "cash_reversal_row": verified_cash},
        "archive": archive_path,
        # 0336 · 作战台指令行的成交状态回写成什么(None = 不是指令 / 本来就不是已成交)
        "directive_fill_status": directive_fill,
        # 台账 #1126 · 当场重放回执(精确逆运算成立时为 None —— 三口径已是真值,不需要重放)
        "ledger_replay": (
            {k: v for k, v in ledger_replay.items() if k != "trace"}
            | {"trace": (ledger_replay.get("trace") or [])[-12:]}
            if ledger_replay
            else None
        ),
    }
    logger.info(f"void_execution · {json.dumps(result, ensure_ascii=False, default=str)[:300]}")
    # 冲正确认卡(best-effort · 账本级操作带外凭证 · 2026-07-05 统一修改批补齐 docstring 承诺)
    try:
        from src.feishu.alerts import alert_execution_voided

        alert_execution_voided(
            decision_id=decision_id,
            code=str(code) if code else None,
            action=str(pg_action),
            holdings_action=holdings_action,
            cash_reversed=cash_reversed,
        )
    except Exception as e:  # noqa: BLE001 · 卡失败不影响已 commit 的冲正
        logger.warning(f"void_execution · 确认卡发送失败(忽略):{type(e).__name__}: {e!s:.120}")
    return result


def _execution_mirror(code: str, confidence: int, conn: psycopg.Connection) -> str | None:
    """DEC-158 E4 · 执行镜子(拍板11 · 铁律15 stress-test 实盘买入 · informational 不拦截).

    人工 conf≥9 买入返回体附一行:前 3 日涨幅 + 该档历史真实胜率 + 系统当前对该票判断。
    只呈现数据(拍板13:主观买入责任在人工层 · 镜子不追责)· 任何失败返 None 不阻断落库。
    """
    try:
        bits: list[str] = []
        with conn.cursor() as cur:
            cur.execute(
                "WITH ranked AS (SELECT close, ROW_NUMBER() OVER (ORDER BY trade_date DESC) rn "
                "FROM daily_quotes WHERE code = %s AND trade_date >= CURRENT_DATE - 15) "
                "SELECT a.close, b.close FROM ranked a LEFT JOIN ranked b ON b.rn = 4 "
                "WHERE a.rn = 1",
                (code,),
            )
            q = cur.fetchone()
            if q and q[0] and q[1]:
                pct3 = (float(q[0]) / float(q[1]) - 1) * 100
                bits.append(f"前3日涨幅 {pct3:+.1f}%(实盘14笔均买在+8.2%后 · 追高镜)")
            cur.execute(
                "SELECT action_type::text, confidence, task_id FROM decisions "
                "WHERE stock_code = %s AND source = 'scheduled_task' "
                "AND decision_date >= now() - interval '3 days' AND voided_at IS NULL "
                "ORDER BY decision_date DESC LIMIT 1",
                (code,),
            )
            sysd = cur.fetchone()
            if sysd:
                bits.append(f"系统近3日对该票:{sysd[2]} {sysd[0]}(conf{sysd[1]})")
            else:
                bits.append("系统近3日对该票:无决策记录(盘外新发现?)")
        if not bits:
            return None
        return "执行镜子(E4 · informational 不拦截):" + " · ".join(bits)
    except Exception as e:  # noqa: BLE001 · 镜子失败绝不阻断落库
        logger.warning(f"execution_mirror failed · {type(e).__name__}: {e!s:.100}")
        return None


#: DEC-283 · 盘中执行官「指令」的卖出侧 action(买入侧过快核拦;卖出侧只提示)· 其余(hold / observe …)不是指令
_DESK_SELL_ACTIONS = frozenset({"sell", "trim", "reduce_30", "reduce_50", "clear"})


def _five_filled_of(input_data: Any) -> list[str]:
    """裁定 C14 · 这条写入的五件套里机器从五行回填了哪几项(不是 DecisionInput / 没回填 ⇒ [])."""
    return list(getattr(input_data, "_five_piece_filled", None) or [])


_EXECUTOR_DIRECTIVE_CLASSES = frozenset({"playbook_clause", "reading_shift", "desk_entry"})


def _is_executor_directive(input_data: DecisionInput) -> bool:
    """DEC-287 D-4 · 这条写入是不是执行官指令(作战台两场 ∧ 指令依据类)—— 闸门 19 / 20d 的适用面排除它."""
    return (
        input_data.task_id in _INTRADAY_REVIEW_TASKS
        and input_data.reason_class in _EXECUTOR_DIRECTIVE_CLASSES
    )


def _is_desk_directive(input_data: DecisionInput, decision_class_resolved: str | None) -> bool:
    return (
        input_data.task_id in _INTRADAY_REVIEW_TASKS
        and input_data.domain == "stocks"
        and bool(input_data.stock_code)
        and not (
            (input_data.decision_class or decision_class_resolved) == "execution"
            and input_data.actually_executed
        )
        and (input_data.action in _BUY_CLASS_ACTIONS or input_data.action in _DESK_SELL_ACTIONS)
    )


# rule:gates.rejections_logged
def _log_desk_gate_rejection(args: dict[str, Any], receipt: str, operation: str | None) -> None:
    """🔴 DEC-341 · 作战台两场的指令在快核之前被写口闸拒掉 ⇒ 落一行 `desk_gate_rejections`(独立连接 · 不影响拒收).

    只施作战台两场(`_INTRADAY_REVIEW_TASKS`)的买卖指令;快核与所引读数核拒的已落 `desk_quick_check_rejections` ⇒ 不重复。"""
    if str(args.get("task_id") or "") not in _INTRADAY_REVIEW_TASKS:
        return
    action = str(args.get("action") or "")
    from src.db.action_semantics import SELL_SIDE_ACTIONS
    from src.db.desk_rejections import is_quick_check_receipt, record_gate_rejection

    if action in _BUY_CLASS_ACTIONS:
        side = "buy"
    elif action in SELL_SIDE_ACTIONS:
        side = "sell"
    else:
        return
    if is_quick_check_receipt(receipt):
        return
    record_gate_rejection(
        _build_pg_conn_str(),
        trade_date=today_cn(),
        task_id=str(args.get("task_id")),
        code=None if args.get("stock_code") is None else str(args.get("stock_code")),
        action=action,
        side=side,
        receipt=receipt,
        operation=operation,
        basis_kind=None if args.get("basis_kind") is None else str(args.get("basis_kind")),
        args=args,
    )


def _record_quick_check_rejection(
    input_data: DecisionInput, qc: Any, *, trade_date: Any, pct: float | None = None
) -> int | None:
    """W1-E E.5(迁移 0304):被快核拒的 AI 买入指令落一行 `desk_quick_check_rejections` · 返 id(落失败 ⇒ None · 只 warning).

    🔴 用**独立 autocommit 连接**:拒收走 `ValueError` ⇒ 外层 `with psycopg.connect()` 整个事务回滚,主连接上的 INSERT(含 savepoint)
    一并消失 —— 留痕必须在另一条连接上提交。此前被拒的买入指令不落任何表(`desk_directives` 只落放行的),
    `constant_registry` 里 `quick_check.SYSTEM_NEW_CAP`(该常量已随 DEC-332 ③ 退役)的探针写着「暂无」;现在探针与周会读这张表(「哪条底线拦得最多」)。
    """
    # 🔴 W1-E 评审 L1(2026-10-14):`pct` = 快核 intent 的**增量**权重(`desk_act.directive_intent`:quantity_pct 优先 · 否则
    #    target_position_pct − 已持权重)—— 与快核判的是同一个数;此前存原始 target_position_pct(加仓时是总目标不是增量)
    try:
        with psycopg.connect(_build_pg_conn_str(), autocommit=True) as rconn:
            row = rconn.execute(
                "INSERT INTO desk_quick_check_rejections (trade_date, task_id, code, action, pct, reasons, facts) "
                "VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb) RETURNING id",
                (
                    trade_date,
                    str(input_data.task_id),
                    str(input_data.stock_code),
                    str(input_data.action),
                    pct,
                    json.dumps(
                        list(getattr(qc, "fails", None) or []), ensure_ascii=False, default=str
                    ),
                    json.dumps(
                        dict(getattr(qc, "facts", None) or {}), ensure_ascii=False, default=str
                    ),
                ),
            ).fetchone()
        return int(row[0]) if row else None
    except Exception as e:  # noqa: BLE001 · 留痕失败不影响拒收(表未迁 / PG 抖动 ⇒ 少一行留痕 · 如实 warning)
        logger.warning(
            f"desk_quick_check · 拒绝留痕写入失败(不影响拒收)· {input_data.stock_code} · {type(e).__name__}: {e!s:.120}"
        )
        return None


def _attach_machine_line_state(input_data: DecisionInput, conn: psycopg.Connection) -> None:
    """🔴 DEC-292 · 推翻单(`override_of` 非空)附机器读数「主驱动板块 / 缝合主线在不在退潮」.

    DEC-289 P6 的推翻门槛「主驱动板块 / 缝合主线不在退潮」此前只有 LLM 自己写的一句 `line_state`(写口只核字数),
    机器没有任何板块态可依。现在把 `board_lifecycle.line_state_reading` 的结果存进
    `override_basis.machine_line_state`(随决策行落库 · 周会按 verdict 分组念推翻单结果),并在回执里说破冲突。
    **只留痕不拒收**:机器板块态是读数不是闸(DEC-227「证据摆全、判断归庭、闸只拦动作」· DEC-289 P6 不另造机器否决)。
    """
    if input_data.domain != "stocks" or not input_data.stock_code:
        return
    from src.core.override_protocol import normalize_override_of

    if not normalize_override_of(input_data.override_of):
        return
    try:
        from src.db.board_lifecycle import line_state_reading

        reading = line_state_reading(conn, today_cn(), str(input_data.stock_code))
    except Exception as e:  # noqa: BLE001 · 读数缺不拦推翻(如实留痕)
        input_data.advisory_notes.append(
            f"machine_line_state · 机器线状态没读成({type(e).__name__})· 推翻照收 · 没读成 ≠ 不在退潮"
        )
        return
    basis = dict(input_data.override_basis or {})
    basis["machine_line_state"] = reading
    input_data.override_basis = basis
    if reading.get("verdict") == "fading":
        input_data.advisory_notes.append(
            f"⚠️ machine_line_state · 机器读数与推翻门槛「不在退潮」冲突:{reading.get('text')} —— "
            "推翻照收(读数不是闸 · DEC-289 P6),本单进周会「推翻单 · 机器判退潮」分组"
        )
    elif reading.get("verdict") == "unknown":
        input_data.advisory_notes.append(
            f"machine_line_state · {reading.get('text')}(读不到 ≠ 不在退潮)"
        )


# rule:desk.cited_readings_checked
def _desk_quick_check(
    input_data: DecisionInput, conn: psycopg.Connection, decision_class_resolved: str | None
) -> tuple[Any, bool]:
    """DEC-283 K3 · 盘中指令落库前的写口核 + 快核(同一个纯函数 · 三处共用之一)· 返 (结果 | None, 恒 False 的旧位).

    买入核的顺序(W0-SPEC §4):形状(`validate_directive_basis` · 五行)→ 所引读数对事实(`cited_readings` · 不符 ⇒ 拒并留痕
    `cited_mismatch`)→ 归属(第 ① 行的线 = `homes_asof`)→ 写口硬闸(`desk_buy_checks`)→ 快核底线。
    买入侧不过 ⇒ ValueError(文案带「闸门」⇒ conn_layer_gate · 回执逐条列出超了哪条);卖出侧一律放行只提示(R6)。
    """
    if not _is_desk_directive(input_data, decision_class_resolved):
        if input_data.supersedes:
            raise ValueError(
                "闸门 21 · supersedes 只给执行官盘中指令用(作战台场次 + 父裁决 + 剧本条款);别的写入不能作废别人的指令"
            )
        return None, False
    if input_data.action in _BUY_CLASS_ACTIONS:
        _win = _desk_buy_window_problem(now_cn())
        if _win:
            raise ValueError(_win)
    from src.db import desk_act as _da

    code = str(input_data.stock_code)
    if input_data.arrival_id is not None:
        # 合入前复核 P1-5:到价号写错 ⇒ 别票的到价被结掉、真票 90 秒后才直推 ⇒ 落库前核同票同向未结
        from src.core import arrival_router as _ar

        _arr = _ar.get_arrival(conn, int(input_data.arrival_id))
        _side = "buy" if input_data.action in _BUY_CLASS_ACTIONS else "sell"
        if _arr is None:
            raise ValueError(f"闸门 21 · 到价 #{input_data.arrival_id} 不存在(DEC-283 R9)")
        if str(_arr.get("code")) != code or str(_arr.get("side")) != _side:
            raise ValueError(
                f"闸门 21 · 到价 #{input_data.arrival_id} 是 {_arr.get('code')} {_arr.get('side')} 腿,"
                f"与本条指令 {code} {_side} 不符(到价号写错了 · DEC-283 R9)"
            )
        if (
            str(_arr.get("status")) not in _ar.ARRIVAL_RULABLE_STATUSES
        ):  # awaiting_ai / watching / timeout_pushed(A.9 ③)
            raise ValueError(
                f"闸门 21 · 到价 #{input_data.arrival_id} 已是 {_arr.get('status')}(已裁过 · 别重复裁)"
            )
        # 🔴 2026-11-12用户拍板:卖出腿没裁 ⇒ 机器已照腿代卖 ⇒ 补判不能再挂这次到价(同一次到价只卖一次)
        _auto = (
            (_arr.get("facts") or {}).get("auto_sell")
            if isinstance(_arr.get("facts"), dict)
            else None
        )
        if isinstance(_auto, dict) and _auto.get("did"):
            raise ValueError(
                f"闸门 21 · 到价 #{input_data.arrival_id} 执行官未裁 · 机器已照腿代卖(机器指令 {str(_auto['did'])[:8]} · "
                f"{_auto.get('note') or _auto.get('status')})—— 同一次到价只卖一次;要追加卖出另发指令(不带 arrival_id),"
                "代卖单还挂着而你不想卖 ⇒ desk_act(withdraw_directive) 撤那张"
            )
    offlist = False  # 🪦 旧「清单外」位 · 恒 False · 只为返回值签名留着
    _superseded: list[str] = []
    _sup_refs = (
        [input_data.supersedes]
        if isinstance(input_data.supersedes, str)
        else list(input_data.supersedes or [])
    )
    if _sup_refs:
        # 🔴 2026-10-23 · 改挂 / 改价取代:在线额度 / 今日已买 / 快核在途**之前**作废旧那几张(评审 HIGH-1 ·
        #    否则改价买单被旧单的占用拦住);本条随后任何一道被拒 ⇒ 整笔回滚,旧单原样。落库后补新指令号。
        #    一张可取代多张(10-23 14:44 收口卖完一张取代前面 2 / 4 张反抽卖单)。
        try:
            for _ref in _sup_refs:
                _old = _da.resolve_supersedes(
                    conn,
                    str(_ref),
                    code=code,
                    side="buy" if input_data.action in _BUY_CLASS_ACTIONS else "sell",
                    trade_date=today_cn(),
                    t_isolated=bool(input_data.t_isolated),
                )
                if _old in _superseded:
                    continue
                _da.void_superseded(conn, _old)
                _superseded.append(_old)
        except _da.DeskActError as e:
            raise ValueError(f"闸门 21 · {e}") from e
    # 🔴 设计稿 §G(2026-11-09用户拍板 ⑤):指令给区间 + 方向 ⇒ 单价落限价那一端(买 = 上沿:股数 / 栏杆 / 涨跌停都按它核 ·
    #    卖 = 下沿)· 区间留痕进 `price_trace.range`(卡面印 · 段 C 照做按区间打分)· 不给区间 = 旧单价写法照旧
    try:
        _px_lim, _rng = _da.normalize_price_range(
            "buy" if input_data.action in _BUY_CLASS_ACTIONS else "sell",
            float(input_data.price) if input_data.price is not None else None,
            input_data.price_range,
            input_data.range_direction,
        )
    except _da.DeskActError as e:
        raise ValueError(f"闸门 21 · {e}") from e
    if _rng is not None:
        input_data.price = _px_lim
    # 🔴 DEC-287 D-1:指令依据类(hard_clause / discretion / reading_shift / 买入五行)写口核 —— 归一后的读数回写到 input_data
    #    🔴 A.11-9 M-7:只施执行官指令类;作战台的非指令动作(distribution / hard_red_flag …)不要 basis_kind,也不进 H-3
    #    🔴 DEC-338:形状先核(W0-SPEC §4 的顺序),所引读数与归属在下面的 desk_buy_checks 里核
    _side = "buy" if input_data.action in _BUY_CLASS_ACTIONS else "sell"
    _is_directive_class = _da.basis_required(input_data.reason_class)
    _kind: str | None = None
    _readings: Any = None
    try:
        if _is_directive_class:
            _kind, _readings = _da.validate_directive_basis(
                basis_kind=input_data.basis_kind,
                side=_side,
                reason_class=input_data.reason_class,
                playbook_ref=input_data.playbook_ref,
                playbook=((input_data.desk_context or {}).get("item") or {}).get("playbook"),
                basis_readings=input_data.basis_readings,
                hard_condition=input_data.hard_condition,
                now=now_cn(),  # A.11-3:close_* 14:57 前拒
            )
    except _da.DeskActError as e:
        raise ValueError(f"闸门 DEC-287 D-1 · {e}") from e
    input_data.basis_kind = _kind or input_data.basis_kind  # type: ignore[assignment]
    if _is_directive_class:
        input_data.basis_readings = _readings
    try:
        _desk_extra = _da.desk_buy_checks(
            conn,
            input_data=input_data,
            code=code,
            trade_date=today_cn(),
            now=now_cn(),
        )
    except _da.CitedReadingsError as e:
        # 所引读数对不上事实 ⇒ 拒单留痕(独立连接 · 主事务随 ValueError 回滚不影响它)· reasons[].key = cited_mismatch / cited_gap …
        _rej_id = _record_quick_check_rejection(input_data, e, trade_date=today_cn())
        raise ValueError(
            f"闸门 desk.cited_readings_checked · {e}"
            + (f" · 留痕 desk_quick_check_rejections#{_rej_id}" if _rej_id is not None else "")
        ) from e
    except _da.DeskActError as e:
        raise ValueError(f"闸门 21 · {e}") from e
    if _rng is not None:
        _desk_extra.setdefault("price_trace", {})["range"] = _rng
    if _five_filled_of(input_data):  # 裁定 C14 · 机器从五行回填了哪几项
        _desk_extra.setdefault("price_trace", {})["five_piece_filled"] = list(
            _five_filled_of(input_data)
        )
    if _superseded:
        _desk_extra["supersedes"] = _superseded  # list
    # 🔴 DEC-308 ①(2026-10-27):卖出引证伪 / 止损作硬条款,而那个价比本仓 DEC-291 下限更窄、又在入场价之下
    #    ⇒ 只算读数 —— 拒的是「硬条款」这个分类,不是卖出本身(R6:改 discretion 带意图读数照卖)
    if (
        _kind == "hard_clause"
        and _side == "sell"
        and str(input_data.playbook_ref or "") in _da.HARD_MACHINE_REFS
        and isinstance(input_data.hard_condition, dict)
    ):
        try:
            _hv = float(input_data.hard_condition.get("value"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            _hv = None
        _note: str | None = None
        if _hv is not None:
            try:
                _note = _da.narrow_exit_note(_hv, _da.position_floor(conn, code))
            except Exception as e:  # noqa: BLE001 · 读留痕失败不拦卖出(R6)· 如实记
                logger.warning(
                    f"DEC-308 ① · {code} 下限留痕读取失败 · {type(e).__name__}: {e!s:.100}"
                )
        if _note:
            raise ValueError(f"闸门 {_note}")
    try:
        hw = _da.held_weight(conn, code, input_data.account_id)
    except Exception:  # noqa: BLE001 · 卖出侧不许因此被拦(R6)· 买入侧下面 load_context 读不到会按未知态拒
        hw = None
    intent = _da.directive_intent(
        code=code,
        action=str(input_data.action),
        quantity_shares=input_data.quantity_shares,
        price=float(input_data.price) if input_data.price is not None else None,
        quantity_pct=input_data.quantity_pct,
        target_position_pct=input_data.target_position_pct,
        stop_loss_trigger=input_data.stop_loss_trigger,
        t_isolated=bool(input_data.t_isolated),
        held_weight=hw,
        queue_limit=bool(_desk_extra.get("queue_limit")),
        first_seal=bool(_desk_extra.get("first_seal")),
        sizing_target_pct=_desk_extra.get("sizing_target_pct"),
        rotation_funding=_desk_extra.get("rotation_funding"),
        rotation_from=_desk_extra.get("rotation_from"),
        rotation_full_exit=bool(_desk_extra.get("rotation_full_exit")),
        user_insist=input_data.basis_kind == "user_insist",  # DEC-332 §5.4
        book=_desk_extra.get("book_effective"),  # DEC-341 · 按写口核过之后的那本账过闸
        object_key=_desk_extra.get("object_key"),  # DEC-341 · 按所认对象的状态过 leader_break
        line_readings_n=_desk_extra.get("line_readings_n"),
    )
    if intent.side == "sell":
        # R6:卖出永不被底线拦 —— 上下文读失败(PG 抖动)也只记一条提示,不许把卖出拦掉(合入前复核 P1-8)
        try:
            with conn.transaction():
                qc = _da.run_quick_check(conn, intent, account_id=input_data.account_id)
        except Exception as e:  # noqa: BLE001
            from src.core.quick_check import QuickCheckResult

            qc = QuickCheckResult(ok=True, side="sell", purpose="sell")
            qc.warns.append(
                {
                    "key": "data_unknown",
                    "msg": f"卖出侧快核读取失败(只提示 · 卖出不拦 · R6):{type(e).__name__}",
                }
            )
    else:
        qc = _da.run_quick_check(conn, intent, account_id=input_data.account_id)
    # 🔴 A.11-3 H-3:stop / falsification 的 observed 对照快核 facts 的实时价 / 当日低高(自报读数不算机器核)
    if _is_directive_class and input_data.basis_kind == "hard_clause":
        try:
            input_data.basis_readings = _da.verify_hard_observed(
                input_data.basis_readings, qc.facts
            )
        except _da.DeskActError as e:
            raise ValueError(f"闸门 DEC-287 D-1 · {e}") from e
        if (
            isinstance(input_data.basis_readings, dict)
            and input_data.basis_readings.get("market_note") == "no_quote"
        ):
            # W0 合并核 · R6:盘面读不到 ⇒ 卖出照发,但这条不算机器核成立(H-3 去重照施),卡面与段 C 看得见
            input_data.advisory_notes.append(
                f"硬条款 {input_data.basis_readings.get('ref')} 的 observed={input_data.basis_readings.get('observed')} "
                "未对照盘面(实时价 / 当日低高都取不到 · R6 卖出不拦)⇒ 不算机器核成立 · 段 C 按自报读数复盘"
            )
    if _is_directive_class and not _da.dedup_exempt(
        _kind, input_data.playbook_ref, input_data.basis_readings
    ):
        _prev = _da.vetoed_same_clause_today(
            conn, code=code, playbook_ref=str(input_data.playbook_ref), trade_date=today_cn()
        )
        # A.11-2 H-2(W0 定):timing_only 不算否决;再发须 basis_readings.condition_met(带数字或时点)
        _why = _da.h3_verdict(_prev, input_data.basis_readings)
        if _why:
            raise ValueError(f"闸门 DEC-287 H-3 · {code} 条款 {input_data.playbook_ref}:{_why}")
    # 🔴 A.11-8 M-6(W0 定):用户否的是当日同仓**全部**减仓 ⇒ 同仓后续 reduce / sell 都拦(止损机器核 / 证伪 / reading_shift 除外)
    if (
        _is_directive_class
        and _side == "sell"
        and not _da.dedup_exempt(_kind, input_data.playbook_ref, input_data.basis_readings)
    ):
        _all = _da.vetoed_all_reduce_today(conn, code=code, trade_date=today_cn())
        if _all:
            raise ValueError(f"闸门 DEC-287 H-3 · {code}:{_da.h3_all_reduce_text(_all)}")
    if intent.side == "buy" and not qc.ok:
        # 🔴 W1-E E.5:落一行留痕再抛(独立连接 · 主事务随 ValueError 回滚不影响它)
        _rej_id = _record_quick_check_rejection(
            input_data, qc, trade_date=today_cn(), pct=intent.weight
        )
        raise ValueError(
            "闸门 DEC-283 快核 · 指令未过本地底线(买入侧不过 ⇒ 这条指令不落指令账、不成交,落一行拒单留痕):"
            + " · ".join(f"[{f['key']}] {f['msg']}" for f in qc.fails)
            + (f" · 留痕 desk_quick_check_rejections#{_rej_id}" if _rej_id is not None else "")
            + (
                " · 上下文:" + " / ".join(qc.facts.get("notes") or [])
                if qc.facts.get("notes")
                else ""
            )
        )
    input_data.desk_extra = _desk_extra
    return qc, offlist


# rule:exec.desk_auto_fill
def _desk_fill_now(decision_id: str) -> dict[str, Any] | None:
    """DEC-332 §5.1 · 指令提交之后即时成交(`desk_fill.fill_one` · 同一判据同一记账)· 返成交结果(给卡面与回执).

    失败只记一行、回 `{status: 'error'}` —— 指令已落库,挂单扫 `desk_auto_fill` 下一分钟照样会核它(不丢单)。
    """
    from src.db import desk_fill as _df

    try:
        with psycopg.connect(_build_pg_conn_str()) as fconn:
            res = _df.fill_one(fconn, decision_id, now=now_cn())
            fconn.commit()
        _df.finish_fills([res])
    except Exception as e:  # noqa: BLE001 · 即时成交失败不回滚已落库的指令(挂单扫兜底)
        logger.warning(
            f"desk_fill_now · {decision_id[:8]} 即时成交失败(挂单扫下一拍再核)· {type(e).__name__}: {e!s:.150}"
        )
        flush_cash_alarms()  # 事务已回滚 ⇒ 这时再发(评审 #9)
        return {"status": "error", "reason": type(e).__name__, "note": "挂单扫下一分钟再核"}
    if res.get("status") == "skipped":
        return None
    return {k: v for k, v in res.items() if k != "booked"}


def _desk_record_directive(
    input_data: DecisionInput,
    conn: psycopg.Connection,
    decision_id: str,
    qc: Any,
    offlist: bool,
) -> Any:
    """DEC-283 D7 · 指令账薄表一行(同事务)+ 返要推的指令卡(提交后推)· 不是指令 ⇒ None."""
    if qc is None:
        return None
    from src.db import desk_act as _da

    # 🪦 旧「清单外」凭据位:offlist 恒 False ⇒ 这里恒不落 user_ack · 列只剩历史行
    _ack: dict[str, str] | None = (
        {k: str(v) for k, v in input_data.user_ack.items()}
        if offlist and isinstance(input_data.user_ack, dict)
        else None
    )
    _da.record_directive(
        conn,
        decision_id=decision_id,
        task_id=str(input_data.task_id),
        code=str(input_data.stock_code),
        action=str(input_data.action),
        playbook_ref=input_data.playbook_ref,
        parent_decision_id=input_data.parent_decision_id,
        arrival_id=input_data.arrival_id,
        offlist=offlist,
        qc=qc,
        trade_date=today_cn(),
        user_ack=_ack,  # DEC-287 D-2
        basis_kind=input_data.basis_kind,  # DEC-287 D-1
        basis_readings=input_data.basis_readings,
        initiative_kind=(input_data.desk_extra or {}).get("initiative_kind"),
        price_trace=(input_data.desk_extra or {}).get("price_trace"),
        rotation_of=input_data.rotation_of,
        # DEC-341 · 三本账与结构止损口径(迁移 0345 · 只对买入有值)
        book=(input_data.desk_extra or {}).get("book"),
        book_effective=(input_data.desk_extra or {}).get("book_effective"),
        book_basis=(input_data.desk_extra or {}).get("book_basis"),
        stop_basis=(input_data.desk_extra or {}).get("stop_basis"),
    )
    for _sup in (input_data.desk_extra or {}).get("supersedes") or []:
        # 2026-10-23 · 改挂取代(作废已在快核前做 · 这里补新指令号)
        _da.tag_superseded(conn, str(_sup), decision_id)
    item = (input_data.desk_context or {}).get("item") or {}
    held = None
    if str(input_data.action) not in _da._BUY_ACTIONS and input_data.quantity_shares:
        with conn.cursor(row_factory=dict_row) as _cur:  # 铁律 26:tuple / dict 两种连接同一写法
            _cur.execute(
                "SELECT quantity_shares FROM holdings WHERE code = %s AND closed_at IS NULL "
                "AND account_id = 'main' LIMIT 1",
                (str(input_data.stock_code),),
            )
            _r = _cur.fetchone()
            held = (
                int(_r["quantity_shares"]) if _r and _r.get("quantity_shares") is not None else None
            )
    _same_way = None
    try:
        _facts = (qc.facts or {}) if qc is not None else {}
        _same_way = _da.same_way_history(
            conn,
            str(input_data.stock_code),
            str(input_data.action),
            today_cn(),
            now_px=_facts.get("price_now") or input_data.price,
        )
    except Exception as e:  # noqa: BLE001 · 只是一行读数,取不到不拦指令
        logger.warning(f"same_way_history 失败 · {type(e).__name__}: {e!s:.100}")
    return _da.directive_card(
        decision_id=decision_id,
        same_way_line=_same_way,
        task_id=str(input_data.task_id),
        code=str(input_data.stock_code),
        name=input_data.stock_name,
        action=str(input_data.action),
        quantity_shares=input_data.quantity_shares,
        price=float(input_data.price) if input_data.price is not None else None,
        stop=input_data.stop_loss_trigger,
        reasons=list(input_data.reasons or []),
        playbook_ref=input_data.playbook_ref,
        qc=qc,
        playbook=item.get("playbook"),
        offlist=offlist,
        order_style=input_data.order_style,
        full_exit=held is not None and int(input_data.quantity_shares or 0) >= held,
        user_ack=_ack,
        basis_kind=input_data.basis_kind,
        basis_readings=input_data.basis_readings,
        price_trace=(input_data.desk_extra or {}).get("price_trace"),
        initiative_kind=(input_data.desk_extra or {}).get("initiative_kind"),
        supersedes=(input_data.desk_extra or {}).get("supersedes"),
    )


#: 分歧态自动回连的回看窗(自然日):庭侧 = 该票最近一次夜庭决策 · 人侧 = 该票最近一条人侧决策
_DIVERGENCE_COURT_LOOKBACK_D = 7
_DIVERGENCE_USER_LOOKBACK_D = 3


def _resolve_divergence_links(
    conn: psycopg.Connection,
    *,
    code: str,
    account_id: str,
    court_decision_id: str | None,
    user_decision_id: str | None,
) -> tuple[str | None, str | None, list[str]]:
    """`set_holding_divergence(open)` 的两条外键:核 / 补全成完整 uuid · 返 (庭侧, 人侧, 回执说明).

    pending_work #881 ②(XXXXXX · 2026-10-08 开的分歧态两条外键均 null ⇒ 周会记分回连不上):
    写口原样透传可选参数 ⇒ 不传落 null、传 8 位前缀落短串。现在:
    - **给了** ⇒ 按完整 uuid 或 ≥8 位前缀在 `decisions` 里找同票同账户的唯一一行;庭侧须系统侧来源、人侧须人侧来源
      (`HUMAN_SOURCES`)· 找不到 / 不唯一 / 边不对 ⇒ 拒收(不落一条回连不上的外键)
    - **没给** ⇒ 机械补:庭侧 = 该票近 `_DIVERGENCE_COURT_LOOKBACK_D` 天最近一条 `daily_council` 决策;人侧 = 该票近
      `_DIVERGENCE_USER_LOOKBACK_D` 天最近一条人侧决策;找不到如实留 null 并在回执说破(人侧没有决策行时记分本来就回连不上 ——
      该先 `record_decision(source='user_dialogue', …)` 把用户的论点落成一行)。
    """
    from src.db.human_machine_divergence import HUMAN_SOURCES

    notes: list[str] = []

    def _given(raw: str, side: str) -> str:
        p = str(raw).strip().lower()
        if len(p) < 8:
            raise ValueError(f"{side}_decision_id {raw!r} 太短(要完整 uuid 或 ≥8 位前缀)")
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT decision_id::text AS decision_id, source, task_id FROM decisions "
                "WHERE decision_id::text LIKE %s AND stock_code = %s AND COALESCE(account_id, 'main') = %s LIMIT 2",
                (f"{p}%", code, account_id),
            )
            rows = cur.fetchall()
        if len(rows) != 1:
            raise ValueError(
                f"{side}_decision_id {raw!r} 在 {code}({account_id})的决策里匹配到 {len(rows)} 行(要唯一 · 同票同账户)"
            )
        human = str(rows[0]["source"] or "") in HUMAN_SOURCES
        if side == "court" and human:
            raise ValueError(
                f"court_decision_id {raw!r} 是人侧决策(source={rows[0]['source']})—— 庭侧要指回庭 / 系统那一行"
            )
        if side == "owner" and not human:
            raise ValueError(
                f"user_decision_id {raw!r} 是系统侧决策(source={rows[0]['source']} · task={rows[0]['task_id']})"
                f"—— 人侧要指回用户那一行(source ∈ {HUMAN_SOURCES})"
            )
        notes.append(f"{side} ← 调用方给的 {str(rows[0]['decision_id'])[:8]}(已核同票同账户)")
        return str(rows[0]["decision_id"])

    def _auto(side: str) -> str | None:
        with conn.cursor(row_factory=dict_row) as cur:
            if side == "court":
                cur.execute(
                    "SELECT decision_id::text AS decision_id, action_type::text AS act, created_at FROM decisions "
                    "WHERE stock_code = %s AND COALESCE(account_id, 'main') = %s AND task_id = 'daily_council' "
                    "AND voided_at IS NULL AND created_at > now() - make_interval(days => %s) "
                    "ORDER BY created_at DESC LIMIT 1",
                    (code, account_id, _DIVERGENCE_COURT_LOOKBACK_D),
                )
            else:
                cur.execute(
                    "SELECT decision_id::text AS decision_id, action_type::text AS act, created_at FROM decisions "
                    "WHERE stock_code = %s AND COALESCE(account_id, 'main') = %s AND source = ANY(%s) "
                    "AND voided_at IS NULL AND created_at > now() - make_interval(days => %s) "
                    "ORDER BY created_at DESC LIMIT 1",
                    (code, account_id, list(HUMAN_SOURCES), _DIVERGENCE_USER_LOOKBACK_D),
                )
            r = cur.fetchone()
        if r is None:
            notes.append(
                f"{side} 未给且近 "
                f"{_DIVERGENCE_COURT_LOOKBACK_D if side == 'court' else _DIVERGENCE_USER_LOOKBACK_D} 天无可回连的"
                f"{'夜庭' if side == 'court' else '人侧'}决策 ⇒ 留 null(记分回连不上"
                + (
                    "· 先 record_decision(source='user_dialogue', …) 落用户论点再开"
                    if side == "owner"
                    else ""
                )
                + ")"
            )
            return None
        notes.append(
            f"{side} 未给 ⇒ 自动连该票最近一条{'夜庭' if side == 'court' else '人侧'}决策 "
            f"{str(r['decision_id'])[:8]}({r['act']} · {r['created_at']:%m-%d %H:%M})· 不对就带参重开"
        )
        return str(r["decision_id"])

    court = _given(court_decision_id, "court") if court_decision_id else _auto("court")
    owner = _given(user_decision_id, "owner") if user_decision_id else _auto("owner")
    return court, owner, notes


# rule:desk.directive_basis
# rule:desk.two_stage_window
# rule:court.hard_fact_and_thesis
def build_record_decision_server() -> FastMCP:
    """构建 record-decision-mcp · 注册 record_decision 工具 + health_ping."""
    server = make_mcp_server(
        name="record-decision-mcp",
        instructions=(
            "DEC-065 决策档案写入 · LLM 在 Claude Code 会话(定时任务 · 作战台 · 投研对话 · DEC-258 / DEC-266)内判断后调用。 写口闸门 hard-code"
            "(全集以本文件 `_gate_*` / `_validate_*` 为准 · 不在这里写几道);规则说法按规则键查 `docs/generated/RULES.md`。 输入 schema 以本 server 各工具 description(RecordDecisionInputSchema)为准;"
            "master_plan_v2 已归档 · 非现状。 DEC-265(2026-10-03)起盘中素材包写口 record_intraday_analysis 并入本 server"
            "(写口一处 · 工具名不改)。 错误返回 ToolError 含三字段 [component] operation → "
            "root_cause(DEC-008)。"
        ),
    )
    # 🔴 DEC-265 批 9(2026-10-03):盘中素材包写口并入(唯一写口进程 · 五道闸门一处)
    from src.mcp_servers.record_intraday_analysis import register_record_intraday_analysis_tools

    register_record_intraday_analysis_tools(server)

    @server.tool(
        name="record_decision",
        description=(
            "**决策档案写口**(PG `decisions` · DEC-065):落库前过写口闸门(全集以本文件 `_gate_*` / `_validate_*` 为准)与本地快核;"
            "买卖类成交事实同事务派发 holdings / candidate_pool。**规则全文按规则键查 `docs/generated/RULES.md`**,本说明只写机制与入参。 "
            "**每条必填**:`domain`(stocks ⇒ `stock_code` 6 位;commodity_futures / lh_pig ⇒ `symbol`)· `action` · "
            "`captured_from`(这条判断从哪来)· `raw_dialogue_excerpt`(≤500 字 · 超长截断留痕不拒)· `task_id`(白名单见闸门 10)· "
            "`source` · `data_source` ∈ mcp_real / llm_generated / manual / evidence_pack。 "
            "**action**:买入类 buy / add / add_50 / add_100 / conditional_buy · 卖出类 sell / clear / trim / reduce_30"
            "(trim 按 `quantity_pct` / `target_position_pct` 映射 · 减仓必带 `evidence_tag` ∈ structure_break / thesis_falsified / "
            "valuation_excess / target_reached / distribution · 「浮亏 X%」不是理由)· short_sell / cover_short / cover_partial · "
            "phantom_purge(带 `short_notional` / `phantom_decision_id`)· 只落决策档 hold / observe / wait_catalyst / reject · "
            "watch_add / watch_remove。 "
            "**五件套内容门**(闸门 1 / 8 / 8b · `content.five_piece_gate`):`confidence` 1-10 · `reasons` ≥1 条且每条同一行带来源标签"
            "(`[MCP:…]` / `[PG:…]` / `[KB:…]` / `[HIST:decisions.<id>]` / `[WebSearch…]`)· `falsification` 一句机器可判(或 `verdict_falsifier`)· "
            "`citations` dict(键按前缀归四类 · KB 每条须是真实存在的 `knowledge-base/` 文件 · HIST 须引已存在的 `decisions.<id>` · "
            "本类无可引写「该类无可引 · <原因>」)· 唯一豁免 `decision_class='execution'` 成交事实回报。 "
            "**段位**(闸门 20 / 20b / 20c · `phase.must_answer_not_gate` · `phase.line_state`):买入类与持仓裁决必答 `cycle_phase` ∈ "
            "accumulate / early_markup / distribute / unknown + `cycle_phase_basis`(list[str] · ≥2 条读数);distribute 必同传 "
            "`distribute_signal='line_state_confirmed'`;unknown 必带 `unknown_kind`(data_gap 同传 `unknown_gap_sources` · judgment)· "
            "候选裁决另带 `unknown_resolver`。 "
            "**兑现**(闸门 15 · `bclass.ignition_distance_climax`):买入类必带 `realize_window_td`(默认 ≤ `BET_WINDOW_MAX_TD` · 超出走 "
            "`override_of=['bet_window']` + `override_basis`)与 `realize_basis` 四选一;`target_prices.realize_target` = 兑现价单键"
            "(上修传 `realize_target_supersede=True` · 记一次兑现失败)。 "
            "**盘中作战台两场(endgame_plan / endgame_plan_am)的指令**(闸门 21 · `desk.directive_basis`):"
            "① 买入(新开与加仓 · 含恐慌日的宽基)只收 `reason_class='desk_entry'`(不挂父决策)+ `basis_kind='discretion'` + `basis_readings` 五行 "
            "{book, book_basis?, entry_class, line{line_key, readings}, stock{role, cycle_phase, confirm_form, fit, readings}, "
            "risk{driver, window_td, stop_anchor{kind, atr_multiple}, stop_note?, conviction, size_note, hold_today?}, counter, distance, "
            "flag_answers?, first_seal?, gaps?}(`desk.buy_five_lines` · `desk.entry_classes` · `desk.first_seal_three_kinds`):"
            "`book` ∈ trend / contra / event 哪本账(逆向 / 事件带 `book_basis` · 机器核引用 · 核不过按顺势账过闸 · `book.three_books`);"
            "`line_key` 谁在推 ∈ `reason:<词>` / `cluster:<簇码>` / `board:<板块>` / `event:<硬事实记录 id>`,须是这只票此刻可认的对象"
            "(原因词线 = 当下归属 · 不同先 `record_line_ruling` · 板块 = 它所属且此刻在板块强度榜上 ∨ 跨日强势前列 · 事件另引所属板块强弱 `market.board_strength_top` · "
            "三类都认不上拒 · `desk.who_is_pushing`);`stock.role` ∈ leader / front / core / follower / unknown(弹性是读数 `elastic_tags`、补涨是入场类别 ⑪ · 写 elastic / catch_up 拒并指路)· "
            "`stock.fit` 一句(≥6 字 · 这一格问的是「这只票的类型与今天的打法表配不配」:市值段 · 谁在推 · 位置 · 必答读数不是闸);"
            "`risk.stop_anchor.atr_multiple` 机器按 (申报价 − 结构止损) ÷ ATR20 核(差 >0.1 拒并回真值 · < `STOP_ANCHOR_NARROW_ATR`(1.5)倍要 `stop_note` ≥8 字)· "
            "`risk.conviction` ∈ probe / confirm / full(只是说法 · 不进上限)· 09:30 ~ 11:30 的买入必答 `risk.hold_today`(≥12 字带数字或时点);"
            "硬旗缺数据带 `flag_answers`(`redflag.hard_no_bet`);带五行的买入不必另写 `reasons` / `citations` / `falsification`(写口从五行回填 · 裁定 C14 · "
            "证伪 = 结构止损那一句带 `stop_basis` 口径),`confidence` 顶层或五行里给其一;每条读数 {key, v, as_of, stance},写口按那一拍的线表 / 成员表 / "
            "板块强度榜核事实(`desk.cited_readings_checked`);`stop_loss_trigger` = 结构止损(必填且低于现价 · 口径 `stop_basis` ∈ hold_15m 缺省 / close · 不收 touch · "
            "`stop.two_kinds`),股数上限由机器按 max(止损宽度, 2 × ATR) 算(`desk.stop_one_effective` · `stop.floor_atr`);"
            "用户坚持 = `basis_kind='user_insist'`(带他的原话 · 不要五行 · 底线照拦);恐慌日的宽基 = 逆向账五行 `book='contra'` + "
            "`book_basis={kind:'panic_grid'}` + `entry_class='panic_index_etf'`(`etf.beta_rebound`);买入的 `playbook_clause` 一律拒收并指路 desk_entry(DEC-341)。"
            "② 卖出 / 做T = `playbook_clause`(+ `playbook_ref` · `parent_decision_id` = 持仓那条段 A 决策 · 五件套由写口继承)· "
            f"剧本外持仓卖减 = `reading_shift`(≥{READING_SHIFT_MIN} 条带时间戳读数 · 只许卖减);`basis_kind` ∈ hard_clause / discretion / "
            "reading_shift / user_insist。③ 买入落库前过本地快核(`floors.quick_check_buy_side` · 拒收逐条列出超了哪条);"
            "同标的当日第 2 次起的买入须带 `incremental_evidence`(闸门 17)。 "
            "**夜里场次**(非作战台两场)的买入类裁决一律拒收并指路(`plan.night_buy_only_panic_leg` · DEC-341:恐慌日的宽基也由执行官白天买),"
            "票的论点写 `record_card_judgement`。 "
            "**还会拒收的几类**(各一句 · 拒收文案自带改法):"
            "① KB 引用必含只在庭与周会(`task_id` ∈ daily_council / weekly_review · `_KB_REQUIRED_TASKS`),别的任务 `citations` 不必有 KB 类;"
            "② 段位只升不降:昨夜庭对这只票已答 `distribute`,作战台两场再传别的段拒收(闸门 20 单向面 · 要放松等今晚段 A);"
            "③ 庭写当夜机械预裁榜上的票:你答的段 ≠ 机械段 ⇒ `cycle_phase_basis` 至少 1 条页上没有的新增读数(机械默认行两条由写口前置);"
            "机械段 = early_markup 而非买入的候选裁决改判 unknown / accumulate ⇒ 另须 `disconfirming_evidence`(闸门 20g · 两条都不施于庭的观察 / 否);"
            "④ 段 A 卖出类(sell / clear / trim / reduce_*)的 `reasons` 至少一条非基率读数(硬事实 · 机械事实 · 本票读数 · DEC-316);"
            "⑤ 作战台两场的非指令动作 `reason_class` 五选一 pre_registered / hard_red_flag / distribution / carrier_conversion / "
            "upstream_fact_check,且与 `parent_decision_id` 同带(闸门 21);"
            "⑥ `basis_kind='hard_clause'`(只在卖出侧)引 stop / falsification 必带 `hard_condition` {op, value, observed, at},条件须已成立,"
            "收盘价型 op 14:57 前不收;"
            "⑦ `candidate_source` 只收取值表里的值、`task_id` 只收闸门 10 白名单(传错拒并列可选值);"
            "⑧ 做T 腿 `t_isolated=true` 与 `t_parent_decision_id` 同带(缺一拒 · 不许自带兑现窗 / 依据);换仓买腿另带 `rotation_of`(配对卖单 · 只管底线豁免);"
            "盘中买入(desk_entry ·用户坚持)必带 `next_day_plan` 次日预期表 —— 三支 `beat` / `inline` / `miss` 各 {if 能核对的读数句, do 动作} + "
            "`realize_target`(复核点 · 高于申报价)· `gap_stop_pct`(1~20)· `base_rate`(原样抄 `query_form_base_rate` 返回的 `card_line`)· "
            "不写按天数的条款 · 旧的 `sell_rule` 拒收(`holding.next_day_three_branches`);"
            "`price_range` = [下沿, 上沿](0 < 下沿 ≤ 上沿 · 买按上沿核、卖按下沿 · 给了区间 price 不填或等于限价端)。 "
            "**其它入参**:`target_position_pct`(小数 0-1 · 目标总权重)· `quantity_pct` · `disconfirming_evidence` / `buy_case`"
            "(反向证据只认硬事实与本票日尺度读数 · `court.counter_case` · `reading.base_rate_background_only`)· `verdict_falsifier` / "
            "`observe_resolver`(observe / reject 候选裁决必带 · 闸门 20d')· `game_q`(庭票级裁决答了段就必答四问 · 闸门 20e)· "
            "`stubborn_grade` / `greed_grade`(段 A hold 行 · 闸门 22)· `armed_triggers`(只产 advisory 观察腿 · executable 卖出腿只经 "
            "`record_trade_plan` · 买入类决策挂 executable 腿拒 · 闸门 15b)· `falsification_clauses`(机器可判子句 · 判不了给 "
            "`{mechanical:false}`)· `stock_name`(传了闸门 12 核名)· `candidate_source` / `entry_stage` / `early_signals`(watch_add)· "
            "`direction_key`(须 ∈ active 方向 · 闸门 13)· `parent_decision_id` · `decision_class`(不传按映射推导)· "
            "`skills_invoked`(只填本轮显式调用的技能名 · 没调就省略)。 返回 {decision_id, pg_action_type, status: 'recorded'}。"
        ),
    )
    def record_decision(
        action: str,
        data_source: str,
        source: str,
        captured_from: str,
        raw_dialogue_excerpt: str,
        domain: str,
        # ⚠️ DEC-163 Q2b(2026-07-12 · 哲学 2 修订)· 五件套改条件必填:分析判断类
        # (decision_class != 'execution')pydantic 闸门 1 强制(🔴 DEC-287 E-2 2026-10-14 起是内容门:理由 ≥1 条带源 ·
        # 证伪一句或结构化 · citations ≥1 · training_data_pct 可选);仅 execution 成交事实回报豁免。签名重排因 Python 默认参数语法。
        confidence: int | None = None,
        reasons: list[str] | None = None,
        falsification: str | None = None,
        citations: dict[str, Any] | None = None,
        training_data_pct: float | None = None,
        # ⚠️ DEC-163 批 1 NEW(2026-07-12)· 决策分类 + 目标权重 + 反向证据
        decision_class: str | None = None,
        target_position_pct: float | None = None,
        disconfirming_evidence: str | None = None,
        # ⚠️ 0130 阶段 0 A 项 NEW(2026-08-15)· 可证伪声明回路 · expand 段 optional
        falsification_clauses: list[dict[str, Any]] | None = None,
        idempotency_key: str | None = None,  # DEC-171 批1⑧ · 接力重跑防复读(新链 spec 必传)
        # 0139 · 仓位说明(选填 · 五行买入由写口用第 ④ 行 risk.size_note 填 · 下偏闸 DEC-342 已删)
        #   (size_hint/sizing_* 三列代码层查 shortlist_daily 填,不在签名里)
        size_deviation_reason: str | None = None,
        stock_code: OptCode = None,
        stock_name: str | None = None,  # DEC-085 v8 Step 25 审计修 · 接通闸门12 name verify
        symbol: str | None = None,
        price: float | None = None,
        executed_at: str | None = None,  # #787 · 真实成交时刻(ISO 北京)· 只对成交事实回报有意义
        quantity_pct: float | None = None,
        quantity_shares: int | None = None,
        user_feedback: str | None = None,
        calibrated_by_history: str | None = None,
        cowork_output_link: str | None = None,
        data_freshness_layer: str = "L1",
        candidate_source: str | None = None,
        # DEC-085 v8 Step 25 审计修 · watch_add 透传候选池早期标
        entry_stage: str | None = None,
        early_signals: dict[str, Any] | None = None,
        # DEC-075 NEW(2026-05-21)· lineage 三列(alembic 0020 加 PG decisions)
        task_id: str | None = None,
        parent_decision_id: OptRef = None,
        # DEC-161 F4 NEW(2026-07-11)· 自报本轮加载 skill 名单(可选 · 走 source_chain JSONB · postflight 软核对)
        skills_invoked: list[str] | None = None,
        # DEC-111 U3 NEW(2026-06-03)· 产业方向血缘(FK active_directions · 漏斗2 方向内推荐记来源)
        direction_key: str | None = None,
        # DEC-128 NEW(2026-06-12 · 三轨期望值机器)· 轨道/减仓证据/触发器
        realize_window_td: int | None = None,
        realize_basis: str | None = None,
        # 🔴 DEC-218 D0 NEW(2026-09-04)· 主力周期段(买入类必答且 = early_markup · 庭每票必答 · 闸门 20)
        cycle_phase: str | None = None,
        # 🔴 DEC-218 D0 步 10 NEW(2026-09-04)· 段的依据读数(≥2 条 · 落 update_log · 印卡面)
        cycle_phase_basis: list[str] | None = None,
        # 🔴 DEC-218 ⑧-2 NEW(2026-09-05)· 盘中复核两槽动作依据类(闸门 21 必填 · 落 update_log)
        reason_class: str | None = None,
        # 🔴 DEC-283 NEW(2026-10-11)· 盘中执行官指令:剧本条款 / 裁的是哪次到价(落 update_log)
        playbook_ref: str | None = None,
        arrival_id: int | None = None,
        # ⛔ DEC-287 D-2(2026-10-13):6 位拍板码退役 · 参数留着只为旧调用不报错(传了忽略)
        offlist_code: str | None = None,
        # 🪦 DEC-287 D-2 清单外凭据 · DEC-289 P8 起退役(闸门 21 拒收 offlist_approved)· 参数留着只为旧调用不报错
        user_ack: dict[str, Any] | str | None = None,
        # 🔴 DEC-287 D-1 NEW · 指令依据类 + 读数 + 硬条款机器核条件(落 desk_directives.basis_kind / basis_readings · 印卡面 · 段 C 打分)
        basis_kind: str | None = None,
        basis_readings: dict[str, Any] | list[Any] | None = None,
        hard_condition: dict[str, Any] | None = None,
        # 🔴 DEC-286 ⑤ NEW(2026-10-13)· 指令下单方式 counterparty 对手价 / limit 限价(落 update_log · 印卡面)
        order_style: str | None = None,
        # 🔴 设计稿 §G NEW(2026-11-09)· 指令区间 + 方向(落 desk_directives.price_trace.range · 印卡面 · 段 C 照做按区间)
        price_range: list[float] | None = None,
        range_direction: str | None = None,
        # 🔴 DEC-289 P6 NEW(2026-10-16)· 推翻协议(B 类默认先验 + 依据 · 落 decisions.override_of / override_basis)
        override_of: list[str] | None = None,
        override_basis: dict[str, Any] | None = None,
        # 换仓配对哪条卖出(落 desk_directives)· substitute_of 🪦 已退役(DEC-338 · 只为旧客户端留着 · 写口不读)
        substitute_of: OptCode = None,  # `#1087`:纯 6 位码被客户端转 int 拒收(同 `#885`)
        rotation_of: OptRef = None,
        # 🔴 DEC-309 ③(2026-10-27 · #1019)· DEC-341 三支 · 盘中买入的次日预期表(落 price_trace · 卡面 · 19:05 次日竞价离场腿)
        next_day_plan: dict[str, Any] | None = None,
        # 🔴 DEC-341 · 结构止损的口径(hold_15m 缺省 / close · touch 拒 · 落 desk_directives.stop_basis)
        stop_basis: str | None = None,
        supersedes: OptRefOrList = None,  # 2026-10-23 · 改挂 / 改价取代今天哪几条未成交指令
        # DEC-203 #276④ NEW(2026-08-29)· 做T 隔离契约(做T 腿盈亏单独记账 · 不改母单承诺)
        t_isolated: bool = False,
        t_parent_decision_id: OptRef = None,
        evidence_tag: str | None = None,
        # 🔴 DEC-213 §1.2 / PLAN 4.2 · 兑现价上修的显式确认位(默认禁上修)
        realize_target_supersede: bool = False,
        armed_triggers: list[dict[str, Any]] | None = None,
        # DEC-078 NEW(2026-05-23)· phantom_purge + short_sell 字段
        phantom_decision_id: str | None = None,
        short_notional: float | None = None,
        # DEC-079 P0-09 NEW(2026-05-23)· 10 高价值核心字段(全 Optional · backwards compat)
        thesis_statement: str | None = None,
        pillars: list[str] | None = None,
        risks: list[str] | None = None,
        catalysts: list[str] | None = None,
        scorecard: dict[str, Any] | None = None,
        decision_quality_score: int | None = None,
        data_timeliness_snapshot: dict[str, Any] | None = None,
        similar_cases_count: int | None = None,
        similar_win_rate: float | None = None,
        # DEC-079 P0-09 follow-up NEW(2026-05-23 marathon Phase B1)· 26 字段扩
        # 全 Optional default None · 老调用 100% backwards compat · LLM 真核可选填
        annualized_expected_return: float | None = None,
        target_prices: dict[str, Any] | None = None,
        benchmark_snapshot: dict[str, Any] | None = None,
        stop_loss_trigger: float | None = None,
        # DEC-173 批4 F3(b)· 止损口径 close/intraday · 不传=unknown(消费侧按 close 保守执行)
        stop_loss_basis: str | None = None,
        # DEC-316 · 最强加强证据(反向证据门开口的观察 / 否行必填 · 落 source_chain)
        buy_case: str | None = None,
        # DEC-243 D2.2 · unknown 两义(闸门 20b)
        unknown_kind: str | None = None,
        unknown_gap_sources: list[str] | None = None,
        unknown_resolver: str | None = None,
        # DEC-262 C1 · 候选裁决 observe / reject 必带(闸门 20d')
        verdict_falsifier: dict[str, Any] | None = None,
        observe_resolver: str | None = None,
        # DEC-262 C6 · 博弈四问(🔴 DEC-287 M-4 2026-10-14:票级答了段就必答 · 四键缺一拒 · unknown 带缺读数 · 无配额 · 闸门 20e)
        game_q: dict[str, Any] | None = None,
        # DEC-253 P1 · 派发三判据(distribute 必填 · 机器已判派发豁免)
        distribute_signal: str | None = None,
        stubborn_grade: str | None = None,
        greed_grade: str | None = None,
        stubborn_score: float | None = None,
        max_drawdown_threshold: str | None = None,
        brinson_allocation_pct: float | None = None,
        brinson_stock_pct: float | None = None,
        brinson_timing_pct: float | None = None,
        brinson_sector_pct: float | None = None,
        prior_confidence: float | None = None,
        posterior_confidence: float | None = None,
        bayes_factor: float | None = None,
        ff5_exposures: dict[str, Any] | None = None,
        quality_factor: float | None = None,
        liquidity_factor: float | None = None,
        contrarian_ratio: float | None = None,
        consensus_score: int | None = None,
        bias_flags: list[str] | None = None,
        actually_executed: bool | None = None,
        execution_gap_reason: str | None = None,
        allow_duplicate: bool = False,  # DEC-158 E2 · 当日同票同向第二笔真实成交显式放行
        outcome_score: int | None = None,
        position_before: float | None = None,
        position_after: float | None = None,
        account_snapshot: float | None = None,
        account_id: str = "main",  # DEC-132 Phase 1 · 账户标识(默认 main · 真实成交必须显式指明 account)
        analysis_hours: float | None = None,
        # DEC-079 Phase H4 final marathon ship · 剩 22 字段扩 · 75/75 完整 100% 兑现
        sell_dimension_scores: dict[str, Any] | None = None,
        decision_score: float | None = None,
        financing_net_return: float | None = None,
        t1_return: float | None = None,
        t5_return: float | None = None,
        t20_return: float | None = None,
        t1_alpha: float | None = None,
        t5_alpha: float | None = None,
        t20_alpha: float | None = None,
        update_log: list[dict[str, Any]] | None = None,
        t60_pnl_pct: float | None = None,
        t120_pnl_pct: float | None = None,
        t250_pnl_pct: float | None = None,
        fetched_at: str | None = None,
        age_seconds: int | None = None,
        freshness_grade: str | None = None,
        confidence_color: str | None = None,
        # DEC-170 U5(2026-07-25)· 闸门 17 冷却门增量证据(当日第 2+ 次买入侧必传)
        incremental_evidence: str | None = None,
    ) -> dict[str, Any]:
        """5 道闸门 hard-code 校验 + INSERT PG decisions 表 + DEC-072 dispatch 到 holdings/candidate_pool.

        2026-05-13 真核 P0 治本(cross-cutting bug 修复):
        - stock_code 改 Optional(stocks domain 必填 · 期货 domain 应 None)
        - 加 symbol Optional(commodity_futures/lh_pig domain 必填 · stocks domain 应 None)
        - 闸门 5 真核 model_validator 强制 domain ↔ identifier 二选一

        2026-05-18 DEC-072 加:
        - ActionLiteral 10→12 enum · 加 watch_add / watch_remove(候选池操作 · 不动 holdings)
        - candidate_source 可选字段 · watch_add 映射 candidate_pool.source(默认 'system')
        - insert_decision 内部加 _dispatch_to_holdings_or_candidate_pool · 真原子事务 commit
        - stocks domain 自动 dispatch · 期货 domain skip(只落决策档)
        - trim 第一版不自动 dispatch(stateful · DEC-073 再补)
        """

        def _rej_args() -> dict[str, Any]:
            """🔴 DEC-341 · 写口闸拒单留痕的入参摘要(此刻的值 · prefill 补过的照用 · `gates.rejections_logged`)."""
            return {
                "task_id": task_id,
                "action": action,
                "stock_code": stock_code,
                "reason_class": reason_class,
                "basis_kind": basis_kind,
                "basis_readings": basis_readings,
                "price": price,
                "stop_loss_trigger": stop_loss_trigger,
                "quantity_shares": quantity_shares,
                "playbook_ref": playbook_ref,
                "parent_decision_id": parent_decision_id,
                "stop_basis": stop_basis,
            }

        # 🔴 DEC-283 K6 · 盘中 playbook_clause 指令(持仓剧本的卖出 / 做T · 当日恐慌腿的买入):缺的五件套 / 兑现窗 / 依据 / 段位
        #    从夜里那条父决策继承 —— 必须在 DecisionInput 构造**之前**(pydantic 闸门 1 / 8 / 15 / 20 看的是补齐后的值);
        #    父找不到 ⇒ 拒收并指路(买入走 desk_entry 五行 · DEC-338)。
        _desk_ctx: dict[str, Any] | None = None
        if (
            task_id in _INTRADAY_REVIEW_TASKS
            and reason_class == "playbook_clause"
            and domain == "stocks"
        ):
            from src.db.desk_act import DeskActError, prefill_from_parent

            try:
                with psycopg.connect(_build_pg_conn_str()) as _pconn:
                    _filled, _desk_ctx = prefill_from_parent(
                        _pconn,
                        task_id=task_id,
                        reason_class=reason_class,
                        parent_decision_id=parent_decision_id,
                        playbook_ref=playbook_ref,
                        fields={
                            "action": action,
                            "stock_code": stock_code,
                            "confidence": confidence,
                            "reasons": reasons,
                            "falsification": falsification,
                            "citations": citations,
                            "training_data_pct": training_data_pct,
                            "realize_window_td": realize_window_td,
                            "realize_basis": realize_basis,
                            "cycle_phase": cycle_phase,
                            "cycle_phase_basis": cycle_phase_basis,
                            "direction_key": direction_key,
                            "stop_loss_trigger": stop_loss_trigger,
                            "unknown_kind": unknown_kind,
                            "unknown_gap_sources": unknown_gap_sources,
                            # 🔴 2026-10-15(`#940`):父段 distribute 时派发判据随父继承 —— 不传 ⇒ prefill 补了也带不回来
                            "distribute_signal": distribute_signal,
                            # 🔴 2026-10-14(W2-4 生产入口用例撞出):漏传 ⇒ prefill 里 DEC-288 ① 三条(做T 腿
                            #    playbook_ref 可空记 desk_t / 父可挂段 A 持仓决策 / 兑现窗不继承)全不生效 ——
                            #    spec §1.1 写法的做T 指令被拒「盘中指令必带 playbook_ref」;买腿被拒在父不是清单项
                            "t_isolated": t_isolated,
                        },
                    )
            except DeskActError as e:
                _log_desk_gate_rejection(_rej_args(), str(e), "desk_prefill")
                raise MCPServerError(
                    component="mcp/record-decision", operation="desk_prefill", root_cause=str(e)
                ) from e
            stock_code = _filled.get("stock_code")
            confidence = _filled.get("confidence")
            reasons = _filled.get("reasons")
            falsification = _filled.get("falsification")
            citations = _filled.get("citations")
            training_data_pct = _filled.get("training_data_pct")
            realize_window_td = _filled.get("realize_window_td")
            realize_basis = _filled.get("realize_basis")
            cycle_phase = _filled.get("cycle_phase")
            cycle_phase_basis = _filled.get("cycle_phase_basis")
            direction_key = _filled.get("direction_key")
            stop_loss_trigger = _filled.get("stop_loss_trigger")
            unknown_kind = _filled.get("unknown_kind")
            unknown_gap_sources = _filled.get("unknown_gap_sources")
            distribute_signal = _filled.get("distribute_signal")
            # prefill 给做T 腿补的占位条款(`desk_t`)带回决策行 —— 否则落库的仍是入参原值 None(同上 · W2-4)
            if _desk_ctx and not str(playbook_ref or "").strip() and _desk_ctx.get("playbook_ref"):
                playbook_ref = str(_desk_ctx["playbook_ref"])
        try:
            input_data = DecisionInput(
                stock_code=stock_code,
                stock_name=stock_name,  # DEC-085 v8 Step 25 审计修 · 接通闸门12(传 name 才校验 · None 仍向后兼容)
                symbol=symbol,
                action=action,  # type: ignore[arg-type]
                price=price,
                executed_at=executed_at,  # #787
                quantity_pct=quantity_pct,
                quantity_shares=quantity_shares,
                confidence=confidence,
                reasons=reasons,
                falsification=falsification,
                citations=citations,
                training_data_pct=training_data_pct,
                # DEC-163 批 1 NEW(2026-07-12)· 决策分类/目标权重/反向证据
                decision_class=decision_class,  # type: ignore[arg-type]
                target_position_pct=target_position_pct,
                disconfirming_evidence=disconfirming_evidence,
                # 0130 阶段 0 A 项(2026-08-15)· 可证伪声明回路
                falsification_clauses=falsification_clauses,
                idempotency_key=idempotency_key,  # DEC-171 批1⑧
                size_deviation_reason=size_deviation_reason,  # 0139 仓位说明(选填 · 五行买入写口代填)
                # 0139 · 其余四列初值 None · `_attach_size_hint` 代码层查 shortlist_daily 置真值
                size_hint=None,
                sizing_basis=None,
                sizing_binding=None,
                size_deviation=None,
                # DEC-170 W2(2026-07-25)· incremental_evidence LLM 传 · seq/折价明细代码层填
                incremental_evidence=incremental_evidence,
                same_day_seq=None,
                ev_position_discount=None,
                data_source=data_source,  # type: ignore[arg-type]
                source=source,  # type: ignore[arg-type]
                captured_from=captured_from,
                raw_dialogue_excerpt=raw_dialogue_excerpt,
                user_feedback=user_feedback,
                domain=domain,  # type: ignore[arg-type]
                candidate_source=candidate_source,  # type: ignore[arg-type]
                entry_stage=entry_stage,  # DEC-085 v8 Step 25 审计修
                early_signals=early_signals,
                calibrated_by_history=calibrated_by_history,
                cowork_output_link=cowork_output_link,
                data_freshness_layer=data_freshness_layer,
                # DEC-075 NEW(2026-05-21)· lineage 三列
                task_id=task_id,
                parent_decision_id=parent_decision_id,
                # DEC-161 F4 NEW(2026-07-11)· 自报加载 skill 名单
                skills_invoked=skills_invoked,
                # DEC-111 U3 NEW(2026-06-03)· 产业方向血缘
                direction_key=direction_key,
                # DEC-128 NEW(2026-06-12)· 三轨/证据门/触发器
                realize_window_td=realize_window_td,
                realize_basis=realize_basis,  # type: ignore[arg-type]
                cycle_phase=cycle_phase,  # type: ignore[arg-type]  # DEC-218 D0 闸门 20(LLM 传)
                cycle_phase_basis=cycle_phase_basis,  # DEC-218 D0 步 10 · 依据读数落 update_log
                reason_class=reason_class,  # type: ignore[arg-type]  # DEC-218 ⑧-2 闸门 21
                playbook_ref=playbook_ref,  # DEC-283 K6
                arrival_id=arrival_id,  # DEC-283 R9
                offlist_code=offlist_code,  # ⛔ DEC-287 D-2 退役 · 忽略
                user_ack=user_ack,  # DEC-287 D-2
                basis_kind=basis_kind,  # type: ignore[arg-type]  # DEC-287 D-1
                basis_readings=basis_readings,
                hard_condition=hard_condition,
                order_style=order_style,  # type: ignore[arg-type]  # DEC-286 ⑤
                price_range=price_range,  # 设计稿 §G · 指令区间
                range_direction=range_direction,  # type: ignore[arg-type]  # 设计稿 §G
                override_of=override_of,  # DEC-289 P6
                override_basis=override_basis,
                substitute_of=substitute_of,  # DEC-289 P8
                rotation_of=rotation_of,
                next_day_plan=next_day_plan,  # DEC-309 ③ · DEC-341 三支
                stop_basis=stop_basis,  # type: ignore[arg-type]  # DEC-341 · 结构止损口径
                supersedes=supersedes,  # 2026-10-23 · 改挂取代
                desk_context=_desk_ctx,  # DEC-283 K6 · 写口内部(不入库)
                desk_extra=None,  # DEC-289 W19 · 写口内部(快核前由 desk_buy_checks 填)
                t_isolated=t_isolated,
                t_parent_decision_id=t_parent_decision_id,
                evidence_tag=evidence_tag,  # type: ignore[arg-type]
                realize_target_supersede=realize_target_supersede,  # DEC-213 §1.2
                armed_triggers=armed_triggers,
                # DEC-078 NEW(2026-05-23)· phantom_purge + short_sell
                phantom_decision_id=phantom_decision_id,
                short_notional=short_notional,
                # DEC-079 P0-09 NEW(2026-05-23)· 10 高价值核心字段
                thesis_statement=thesis_statement,
                pillars=pillars,
                risks=risks,
                catalysts=catalysts,
                scorecard=scorecard,
                decision_quality_score=decision_quality_score,
                data_timeliness_snapshot=data_timeliness_snapshot,
                similar_cases_count=similar_cases_count,
                similar_win_rate=similar_win_rate,
                # DEC-079 P0-09 follow-up NEW(2026-05-23 marathon Phase B1)· 26 字段扩
                annualized_expected_return=annualized_expected_return,
                target_prices=target_prices,
                benchmark_snapshot=benchmark_snapshot,
                stop_loss_trigger=stop_loss_trigger,
                stop_loss_basis=stop_loss_basis,  # type: ignore[arg-type]
                buy_case=buy_case,
                unknown_kind=unknown_kind,  # type: ignore[arg-type]
                unknown_gap_sources=unknown_gap_sources,
                unknown_resolver=unknown_resolver,
                verdict_falsifier=verdict_falsifier,  # DEC-262 C1
                observe_resolver=observe_resolver,
                game_q=game_q,  # DEC-262 C6
                distribute_signal=distribute_signal,  # type: ignore[arg-type]
                stubborn_grade=stubborn_grade,  # type: ignore[arg-type]  # DEC-244 D6
                greed_grade=greed_grade,  # type: ignore[arg-type]
                stubborn_score=stubborn_score,
                max_drawdown_threshold=max_drawdown_threshold,
                brinson_allocation_pct=brinson_allocation_pct,
                brinson_stock_pct=brinson_stock_pct,
                brinson_timing_pct=brinson_timing_pct,
                brinson_sector_pct=brinson_sector_pct,
                prior_confidence=prior_confidence,
                posterior_confidence=posterior_confidence,
                bayes_factor=bayes_factor,
                ff5_exposures=ff5_exposures,
                quality_factor=quality_factor,
                liquidity_factor=liquidity_factor,
                contrarian_ratio=contrarian_ratio,
                consensus_score=consensus_score,
                bias_flags=bias_flags,
                actually_executed=actually_executed,
                execution_gap_reason=execution_gap_reason,
                allow_duplicate=allow_duplicate,  # DEC-158 E2 · 同日同票同向双录守卫显式放行
                outcome_score=outcome_score,
                position_before=position_before,
                position_after=position_after,
                account_snapshot=account_snapshot,
                account_id=account_id,
                over_envelope=False,  # DEC-132 · 初值 False · 闸门15(mode=after)按 actually_executed 自动置真值
                ev_computed=None,  # DEC-198 起恒 None(几何闸替代 · 列保留历史可读)
                rr_computed=None,  # DEC-198 · 初值 None · _compute_rr_advisory 代码层复算置真值
                realize_deadline=None,  # 2026-08-29 · 初值 None · _derive_realization 按交易日历派生
                rr_detail=None,  # DEC-198 · 同上
                analysis_hours=analysis_hours,
                # DEC-079 Phase H4 final marathon ship · 22 字段扩 · 75/75 完整
                sell_dimension_scores=sell_dimension_scores,
                decision_score=decision_score,
                financing_net_return=financing_net_return,
                t1_return=t1_return,
                t5_return=t5_return,
                t20_return=t20_return,
                t1_alpha=t1_alpha,
                t5_alpha=t5_alpha,
                t20_alpha=t20_alpha,
                update_log=update_log,
                t60_pnl_pct=t60_pnl_pct,
                t120_pnl_pct=t120_pnl_pct,
                t250_pnl_pct=t250_pnl_pct,
                fetched_at=fetched_at,
                age_seconds=age_seconds,
                freshness_grade=freshness_grade,
                confidence_color=confidence_color,
            )
        except ValidationError as e:
            # ⭐ A22-P3-1(2026-07-23 FIX-23)· 闸门拒收结构化留痕:拦截率此前不可观测
            # (raise 只回给 LLM · 服务端日志无按码/按闸聚合锚)· 结构化字段供 grep 统计。
            _gates_hit = sorted(
                {
                    str(err.get("msg", ""))[:60]
                    for err in e.errors()
                    if "闸门" in str(err.get("msg", ""))
                }
            ) or ["validation"]
            logger.warning(
                f"record_decision_gate_rejected · operation=validate_input · "
                f"stock_code={stock_code!r} · action={action!r} · task_id={task_id!r} · "
                f"gates={_gates_hit} · detail={e!s:.300}"
            )
            _rc = f"5 闸门校验失败 · {e}"
            # 🔴 主会话裁定(12-03 · 路 B 回执 §7 第 10 条 · B-13 #1380):剧本外 reading_shift 卖出被模型校验(闸门 1 / 14 / 21 …)
            #    先拒时,把写口那一道的形状项一并核出来 + 最小写法接在回执末尾 —— 一次看全,不再拒一道改一道
            if str(reason_class or "") == "reading_shift":
                from src.db.desk_act import (
                    READING_SHIFT_MIN_WRITE,
                    DeskActError,
                    validate_directive_basis,
                )

                try:
                    validate_directive_basis(basis_kind=basis_kind, side="sell", reason_class=reason_class, playbook_ref=playbook_ref, playbook=None, basis_readings=basis_readings, hard_condition=hard_condition)  # fmt: skip
                except DeskActError as de:
                    _rc += f" ‖ 写口那一道也不过:{de}"
                _rc += f" ‖ {READING_SHIFT_MIN_WRITE}"
            _log_desk_gate_rejection(_rej_args(), _rc, "validate_input")
            raise MCPServerError(
                component="mcp/record-decision",
                operation="validate_input",
                root_cause=_rc,
            ) from e
        # 演练修复项 14 衍生 · 定时任务一律建议侧(None ⇒ False · True ⇒ 拒)· 必须在任何持仓分发之前
        _gate_scheduled_not_executed(input_data)

        try:
            with psycopg.connect(_build_pg_conn_str()) as conn:
                # ⚠️ DEC-171 批1⑧ · 幂等键前置检查(必须在全部闸门/快照/副作用之前:
                # 纯重复调用直接返已存在 id · 若先跑闸门,重试的卖单会被 T+1 等状态型闸门误拒)
                if input_data.idempotency_key:
                    with conn.cursor() as idem_cur:
                        idem_cur.execute(
                            "SELECT decision_id, action_type FROM decisions "
                            "WHERE idempotency_key = %s",
                            (input_data.idempotency_key,),
                        )
                        idem_row = idem_cur.fetchone()
                    if idem_row is not None:
                        logger.info(
                            f"record_decision_idempotent_hit · key={input_data.idempotency_key!r} "
                            f"existing={idem_row[0]} · 闸门与副作用全跳过(DEC-171)"
                        )
                        return {
                            "decision_id": str(idem_row[0]),
                            "pg_action_type": str(idem_row[1]),
                            "status": "idempotent_hit",
                            "note": "同幂等键决策已存在 · 未重复写入(接力重跑防复读 · DEC-171 批1⑧)",
                        }
                # DEC-122 批3-1 · 决策当刻 entry_stage 快照(tool 层代码读 · 非 LLM 传 ·
                # C3 cohort 固化根修 · 读失败不阻塞决策写入)
                entry_stage_snapshot = _read_entry_stage_snapshot(input_data, conn)
                # ISSUE-0815P(2026-08-16)· 血缘回填 —— v4 切换日后空值率 10% → 84%
                candidate_source_resolved = _resolve_candidate_source(input_data, conn)
                # B3-01 修(2026-06-16 审计)· 决策当刻 link_role 快照(读 active_directions ·
                # 同 entry_stage PIT 固化 · 治 winrate_strata link_role 维 look-ahead 污染)
                link_role_snapshot = _read_link_role_snapshot(input_data, conn)
                # DEC-163 批 1(2026-07-12)· decision_class 映射矩阵推导(LLM 未传时代码补)
                decision_class_resolved = _derive_decision_class(input_data, conn)
                # DEC-257 闸门 20c 写口补位(候选裁决 unknown 必带解判读数 · validator 看不到推导出的 class)
                _gate_20c_resolver_at_write(input_data, decision_class_resolved)
                _gate_20d_verdict_falsifier(
                    input_data, decision_class_resolved, conn
                )  # DEC-262 C1(+ 活性核 · 2026-10-03 升级质量复核)
                _gate_20e_game_q(
                    input_data, decision_class_resolved
                )  # DEC-262 C6 → DEC-287 M-4:四键必答 · 无配额 · unknown 带缺读数
                _gate_counter_case(input_data, decision_class_resolved)  # DEC-316 · 取代闸门 20f
                _gate_20d_evidence_scale(
                    input_data, decision_class_resolved
                )  # DEC-262 C2(拒收在此判;买入侧减档只登记,insert_decision 里才施)
                _gate_20g_machine_markup_override(
                    input_data, decision_class_resolved, _prerank_ref_for(input_data, conn)
                )  # 2026-10-07 检查优化官 F2 · 机器拉升早段被庭改判 ⇒ 必附非慢尺度反证
                # 🔴 DEC-283 K3 · 盘中执行官指令落库前过本地 0-LLM 快核(买入侧不过 ⇒ 拒收;卖出侧只提示 · R6)
                _qc, _offlist = _desk_quick_check(input_data, conn, decision_class_resolved)
                # 🔴 DEC-292 · 推翻单附机器线状态读数(缝合主线簇相位 + 主驱动板块态 · 只留痕不拒收)
                _attach_machine_line_state(input_data, conn)
                decision_id, pg_action = insert_decision(
                    input_data,
                    conn,
                    entry_stage_snapshot=entry_stage_snapshot,
                    link_role_snapshot=link_role_snapshot,
                    decision_class_resolved=decision_class_resolved,
                    candidate_source_resolved=candidate_source_resolved,
                )
                _directive_card = _desk_record_directive(
                    input_data, conn, str(decision_id), _qc, _offlist
                )
        except MCPServerError as e:
            _log_desk_gate_rejection(
                _rej_args(), str(getattr(e, "root_cause", None) or e), getattr(e, "operation", None)
            )
            raise
        except SecretMissingError as e:
            # 审计 Agent 1 真核 MEDIUM 6 钦定 · keyring pg_password 缺失真核
            # wrap MCPServerError 防 LLM 拿 raw 异常无法 retry(2026-05-10 真核加固)
            logger.warning(f"record_decision_keyring_missing · {e}")
            raise MCPServerError(
                component="mcp/record-decision",
                operation="pg_connect",
                root_cause=f"PG keyring 凭据缺失 · {type(e).__name__}: {e}",
            ) from e
        except ValueError as e:
            # _map_action_to_pg 纯函数与 conn 层闸门(t1 阶梯等)均 raise ValueError ·
            # 在调用层 wrap MCPServerError 给 LLM 可读(审计 Agent 1 MEDIUM 3 钦定)
            # ⚠️ DEC-128 后审计 P3-18 修(2026-06-12):原固定标 'map_action' 会把 t1 阶梯
            # 拒收误标为映射错误(误导调试)→ 按消息分流 operation 标签
            op = "conn_layer_gate" if "闸门" in str(e) else "map_action"
            logger.warning(f"record_decision_action_map_failed · {e}")
            _log_desk_gate_rejection(_rej_args(), str(e), op)
            raise MCPServerError(
                component="mcp/record-decision",
                operation=op,
                root_cause=str(e),
            ) from e
        except psycopg.Error as e:
            # ⚠️ DEC-171 批1⑧ · 幂等键竞态兜底:并发双写撞 partial unique → 后写者
            # 重查返已存在 id(不当错误抛 · 事务已由 psycopg __exit__ 回滚,重连只读)
            if (
                isinstance(e, psycopg.errors.UniqueViolation)
                and "ux_decisions_idem_key" in str(e)
                and input_data.idempotency_key
            ):
                with psycopg.connect(_build_pg_conn_str()) as idem_conn, idem_conn.cursor() as cur2:
                    cur2.execute(
                        "SELECT decision_id, action_type FROM decisions WHERE idempotency_key = %s",
                        (input_data.idempotency_key,),
                    )
                    race_row = cur2.fetchone()
                if race_row is not None:
                    logger.info(
                        f"record_decision_idempotent_race · key={input_data.idempotency_key!r} "
                        f"existing={race_row[0]}(并发撞键 · 返已存在)"
                    )
                    return {
                        "decision_id": str(race_row[0]),
                        "pg_action_type": str(race_row[1]),
                        "status": "idempotent_hit",
                        "note": "并发撞幂等键 · 返已存在决策(DEC-171 批1⑧)",
                    }
            logger.warning(f"record_decision_pg_insert_failed · {type(e).__name__}: {e}")
            raise MCPServerError(
                component="mcp/record-decision",
                operation="pg_insert",
                root_cause=f"PG INSERT 失败 · {type(e).__name__}: {e}",
            ) from e
        except Exception as e:  # noqa: BLE001 · 2026-07-19 P0-1 第3层尾兜(NEW-4 · ARB-1 定案)
            logger.warning(f"record_decision_internal_error · {type(e).__name__}: {e}")
            raise MCPServerError(
                component="mcp/record-decision",
                operation="internal_error",
                root_cause=f"内部程序异常(决策未落库 · 已回滚)· {type(e).__name__}: {e}",
            ) from e

        logger.info(
            f"record_decision_recorded · decision_id={decision_id} "
            f"identifier={input_data.stock_code or input_data.symbol} "
            f"action={input_data.action}→{pg_action} "
            f"domain={input_data.domain} source={input_data.source}"
        )

        result: dict[str, Any] = {
            "decision_id": str(decision_id),
            "pg_action_type": pg_action,
            "status": "recorded",
        }
        # 🔴 DEC-283 · 指令卡(有到价 ⇒ 裁定卡带机械到价事实 · 只推一张)· 推卡失败不回滚已落库的指令(回执说破)
        if _directive_card is not None:
            from src.db.desk_act import push_directive

            # 🔴 DEC-332 §5.1:指令已落库并过快核 ⇒ 当场取实时价,可成交就记成交(同一条记账路径)· 再推卡(标题按结果)
            _fill = _desk_fill_now(str(decision_id))
            if _fill is not None:
                result["fill"] = _fill
            result["directive_card"] = push_directive(
                fill=_fill,
                decision_id=str(decision_id),
                payload=_directive_card,
                arrival_id=input_data.arrival_id,
                verdict="buy" if input_data.action in _BUY_CLASS_ACTIONS else "sell",
                by=str(input_data.task_id),
                reason=(input_data.reasons or [""])[0],
                playbook_ref=input_data.playbook_ref,
                quick_line=_qc.line() if _qc else None,
                t_leg=bool(getattr(input_data, "t_isolated", False)),  # DEC-288 ③ 做T 指令不推手机
            )
            if _qc is not None:
                result["quick_check"] = _qc.as_dict()
            # DEC-341 · 哪本账的核对结论(核不过 ⇒ why 里写「引用没核过 ⇒ 按顺势账过闸」· 指令账 book_effective 同值)
            _bk = ((input_data.desk_extra or {}).get("price_trace") or {}).get("book")
            if isinstance(_bk, dict):
                result["book"] = _bk
            if input_data.desk_context:
                result["inherited_from_battle_plan"] = input_data.desk_context.get("inherited")
        if (
            (input_data.decision_class or decision_class_resolved) == "execution"
            and input_data.actually_executed
            and input_data.domain == "stocks"
            and input_data.stock_code
            and pg_action in _FILL_SIDE_GROUP
        ):
            result.update(
                _link_fill_to_plan(
                    code=str(input_data.stock_code),
                    side_group=_FILL_SIDE_GROUP[pg_action],
                    decision_id=str(decision_id),
                    fill_price=float(input_data.price) if input_data.price else None,
                    executed_at=input_data.executed_at,
                )
            )
        # DEC-136 · 轨级信封/t1 熔断 advisory 回贴 LLM caller(治 over_envelope write-only zombie ·
        # advisory 不只写库还让调用方看见 · 不拦 · LLM 自行权衡集中度/熔断窗)
        if input_data.advisory_notes:
            result["advisories"] = list(input_data.advisory_notes)
        # ⭐ DEC-158 E4 执行镜子(拍板11 · 人工 conf≥9 买入 → 返回体附 advisory 行 · informational
        # 不拦截 · 拍板13 主观买入责任在人工层 · 镜子只呈现数据供用户stress-test 自己)
        if (
            input_data.domain == "stocks"
            and input_data.stock_code
            and input_data.source in ("user_dialogue", "live_trading")
            and input_data.actually_executed is not False
            and (input_data.confidence or 0) >= 9
            and pg_action in ("buy", "conditional_buy")
        ):
            try:
                with psycopg.connect(_build_pg_conn_str()) as mconn:
                    mirror = _execution_mirror(
                        input_data.stock_code, int(input_data.confidence or 9), mconn
                    )
                if mirror:
                    result.setdefault("advisories", []).append(mirror)
            except Exception as e:  # noqa: BLE001 · 镜子失败绝不阻断落库
                logger.warning(f"execution_mirror hook failed · {type(e).__name__}: {e!s:.80}")
        return result

    @server.tool(
        name="record_reflection",
        description=(
            "记录失败决策反思教训到 PG reflections 表(1d 学习闭环 · DEC-090)· "
            "part C decision_learning_task(用户触发 LLM)概念化失败后写入(红线 8:非后台 cron)。"
            " 轻量闸门:failure_pattern 全集 = "
            + "entry_stage_weight_error / fundamental_signal_miss / technical_overfit / sentiment_trap / liquidity_trap / external_shock / missed_opportunity / execution_gap / **exit_too_early / profit_giveback / capitulation_exit / chase_entry**"
            + " · lesson_text >=50 字(反偷懒)·"
            " 出场类四值判读指引(DEC-213 §1.4 / 0214 · 与 `exit_quality_daily` 列一一对应):`exit_too_early` 卖了以后又涨(post_exit_t5/t10/t20 显著为正)· `profit_giveback` 到过目标/峰值没兑现,回吐了(giveback_pct 高 · capture_ratio 低)· `capitulation_exit` 谷底割肉(出场点 ≈ mae 且出场后反弹)· `chase_entry` 追高进场(🔴 DEC-298 / 303 起只指没有资金意图依据的追价 · 原「栏杆外追价」那一半随买区栏杆 DEC-338 已退役;pre5 > 该板幅追高线〔主板 +13 / 20 板 +19 / 30 板 +25 · `ignition.BOARD_STRUCTURE` p90〕/ 距点火 0~3 日本身不算 —— 五行写明资金意图的强势买入失败按真实原因归类,这两个数写进 lesson_text 当读数)。🔴 **这四类禁止再塞进 `fundamental_signal_miss`(认知类)或 `execution_gap`(执行类)** —— 此前它们没有自己的格子,卖错全被迫归到那两格,归因统计因此查不出真因(lane-L7 F-06)。"
            " confidence_1_10 ∈ 1-10 · created_by ∈ {decision_learning_llm/user_manual/system_auto}。"
            " ⚠️ DEC-172 新增 **execution_gap = 执行断层**(判断没错但没落成交:kill 命中未卖 /"
            " 预案有终态无 / 扳机 fired 未处置 / 已客观命中的阈值被挂进「待裁」而非「待执行」)——"
            "这类**禁止**塞进 fundamental_signal_miss(认知类),否则归因统计查不出真因。"
            " decision_id 可选(来源失败决策 · 无硬 FK)—— 🔴 P3(2026-09-28)起**传了就必须真存在**:完整 UUID,或只传"
            "唯一的 ≥8 位 hex 前缀(写口补全);不存在 / 前缀歧义 / 用 0 补齐的伪 UUID 一律拒收(伪 id 让失败队列按 decision_id"
            "去重永远对不上,同一条教训被反复写)。applicable_setup dict "
            "{code?,stage?,theme?,domain?}(供 query_reflections @> 匹配)。"
            " 🔴 **幂等(P3 ·用户2026-09-28 拍板)**:同一 (decision_id, failure_pattern) 已有 status='active' 的反思 ⇒"
            " **不新建行**,原条 `applicable_setup.recurrence_n` +1(原条算第 1 次)并追加 `recurrence_log`(最近 20 次的"
            "时刻 / 写方 / 正文开头),返回 `{reflection_id: 原条 id, status: 'recurrence_counted', recurrence_n, note:"
            "'已存在 · 计数 +1 …'}` —— 同一件事重报是计数,不是新教训(30 日实测 execution_gap 16 条里 6 条是同一决策 b5961d93)。"
            " 🔴 **execution_gap 分流(DEC-209「预案 = 参考 · 不追问」+用户2026-09-28 裁定)**:决策是卖出侧(含 T+1 降级"
            "减仓的 hold)∧ 持仓来源 origin='owner'(`v_holding_origin`)∧ 该决策名下预案腿 fired 过 ∧ 之后零卖出成交 ⇒"
            " **拒收**:这是人机分歧,不是执行断层 —— 改调 `set_holding_divergence(code, state='open', reason=<用户论点一句 +"
            " 庭为什么要减 · ≥10 字>, court_decision_id=<该决策>, account_id='main')`(已 open 就什么都不用记)。"
            "买入侧执行断层 / system·mixed 来源持仓 / 腿从没响过的减仓照旧可写 execution_gap。"
            " 返回 {reflection_id, status ∈ recorded / recurrence_counted[, recurrence_n, note]}。错误返回 ToolError 三字段(DEC-008)。"
        ),
    )
    def record_reflection(
        failure_pattern: str,
        lesson_text: str,
        confidence_1_10: int,
        created_by: str,
        decision_id: str | None = None,
        applicable_setup: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            input_data = ReflectionInput(
                failure_pattern=failure_pattern,  # type: ignore[arg-type]
                lesson_text=lesson_text,
                confidence_1_10=confidence_1_10,
                created_by=created_by,  # type: ignore[arg-type]
                decision_id=decision_id,
                applicable_setup=applicable_setup or {},
            )
        except ValidationError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="validate_reflection_input",
                root_cause=f"ReflectionInput validation failed: {e}",
            ) from e
        try:
            with psycopg.connect(_build_pg_conn_str()) as conn:
                # P3(2026-09-28)· decision_id 真核 → execution_gap 分流 → 幂等计数 → 插入(编排见 write_reflection)
                return write_reflection(input_data, conn)
        except MCPServerError:
            raise
        except SecretMissingError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="pg_connect",
                root_cause=f"PG keyring 凭据缺失 · {type(e).__name__}: {e}",
            ) from e
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="pg_insert",
                root_cause=f"PG INSERT 失败 · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="record_active_direction",
        description=(
            "DEC-109 Phase 1b · 记录/更新一条活跃主线方向到 PG active_directions 表(industry_chain_research 周日周锚轻会 / "
            "mainline_review 每晚产出)· active 方向 = 「方向内点火榜」的研究面;庭候选面不限于 active 方向(主线页 · 方向外簇 · 回踩窗)。upsert by direction_key(同 key 周度重研究幂等更新 · "
            "不重复建)。 🔴 **2026-08-31 起是「部分更新」不是「全量覆盖」(AUDIT B-01 / ISSUE-0830A 治本)**:`weight` / "
            "`valuation_anchor` / `time_stop_date` / `consensus_gap` / `key_stocks` / "
            "`parallel_sectors` / `reasons` 七项 **不传 = 保留库里原值**(此前不传会被清成 NULL —— 2026-08-27 夜就是这样把 "
            "`precious_metals_chain` 与 `defense_military_chain` 两条生产方向洗成只剩 thesis,而 "
            "`direction_health` 因「无票可算」反而判 ok,事故被盖了绿章)。 ⇒ **你不再需要为了保住字段而回贴全行**;要**真的清空**某一项,传 "
            "`clear_fields=['weight', ...]`(显式清空会写 WARNING 留痕)· **可清白名单**(单一真相 `active_directions.PARTIAL_UPDATE_COLS`):"
            "`weight` / `valuation_anchor` / `time_stop_date` / `consensus_gap` / `key_stocks` / `parallel_sectors` / `reasons` / "
            "`cycle_phase` / `tier` / `retire_review_due` / `cycle_phase_basis` / `game_q` —— 方向段位三格 DEC-313 起停收,"
            "残留的旧值可传 `clear_fields=['cycle_phase', 'cycle_phase_basis', 'game_q']` 清掉(读方已不读它们)。"
            "⚠️ 传空值也算写入:`key_stocks=[]` "
            "会把它写成空列表(不是保留)。⚠️ 只想日更四价 → 走 `update_key_stock_prices` 窄更新(COALESCE 是**列级**的,救不了 "
            "key_stocks **JSONB 内部**的整块覆盖)。 direction_key 稳定 slug(如 'ai_compute_chain')· "
            "direction_name 显示名(如 'AI算力产业链')· thesis 逻辑(产业驱动论点 · 谁来推 · 什么时候推 · 卡点 / 供需;共识上修只作温度计读数,首家上修不是领先信号 · DEC-263 E2)· status ∈ {active, parked, retired}(🔴 **不传 = 保留库内现值;新建时 active** · 2026-09-16 `#589` 同批:此前默认 active 且恒覆写,对 parked 方向只刷 key_stocks 漏传 status 就把它静默拉回候选面)· 🔴 **`parked` 与 `retired` 语义相反,别混**(#424 · 0227 ·用户"
            "2026-09-08 拍板):`retired` = **论点死了**(逻辑证伪 / `time_stop_date` 到期 / `ebb_tail` 连续 10 个交易日)⇒ "
            "要复活须重新立论;`parked` = **这周排不进前 10**(论点没死,只是周日周锚轻会(ICR)按「这条方向现在能供出的最强票有多强 · 资金是不是正在进」排序(距点火只印读数 · 2026-10-23用户拍板)后落到第 11 名往后)⇒ "
            "**thesis / 链图 / 四价全保留,下周排得回来直接改回 active**。把只是排在后面的方向写成 `retired`,下一个人会拿一条活着的论点当死的读。⚠️ "
            "**总数 ≤10 已不是准入闸**:立项不需要「先退一条」,当场允许超编,由周日周锚轻会(ICR)排序截断结算;两者(active + parked)都不读进点火榜 / 候选面 —— "
            "读方一律 `status='active'`,parked 自动排除。weight 0-1 权重(候选面排序优先级)· valuation_anchor dict 估值锚 "
            "{expected_profit, fair_value, target_price, exit_price, basis}(预期利润→合理估值→目标价→离场价)· "
            "time_stop_date ISO 'YYYY-MM-DD' 时间止损(到期无催化退役)· consensus_gap 共识差 · key_stocks "
            "list[{code,name,link_role,**sector**,forward_sweet_price,breakout_confirm_price,target_p"
            "rice,exit_price}] 链上关键标的(方向→个股映射 · 4 价键必须数值非字符串 · ⭐ **`sector` = "
            "这只票属于本方向哪个并列环节**(2026-08-18 · #117)· **必须是本方向 `parallel_sectors[].sector` "
            "里的原字符串**,写入侧硬闸校引用、禁自由文本 · 治的是「方向已经知道自己的环节结构、也知道自己的票,**但两者之间没有边**」—— 实测 ai_compute_chain "
            "光模块与 PCB-CCL 残差相关中位 0.15/0.19 而组内 0.40~0.51,正是「两个环节被摊平成一个无差别列表」的形状 ⇒ 「这个方向的光模块暴露多少」算不出来 "
            "· ⚠️ 可省略(存量票没有不阻塞),给了就必须对得上 · 🔑 **环节不够用时按 DEC-201 拆方向**:两个板块群的 kill 信号集合完全不相交 ⇒ 拆两条"
            "(key 永不改名 · 保留方改 name + thesis 范围 · 新的一组新建 key · ICR spec §N);2026-10-07 实例:光模块拆出 "
            "`ai_optical_interconnect_chain`,`ai_compute_chain` 收窄为材料涨价链(残差相关 0.118))· target_price/exit_price 结构化自标价 = C5 方向健康 job "
            "周中机器扫[越目标价/越离场价告警]· DEC-158 C6 · ⚠️ **DEC-173 批2 裁定:`exit_price` = 上方离场价(估值透支/兑现线)"
            ",不是止损** —— 价格向上穿过它才复核;下方止损另有承载(thesis kill / trigger below 卖腿 / position_guard),禁写进本字段。"
            "四价全序写入侧硬闸:甜点 < 确认 < 目标 ≤ 离场,倒挂拒收 · 定不出用 update_key_stock_prices(clear_prices=[...]) "
            "诚实置空禁硬凑)· parallel_sectors list[{sector,concept_code,rotation_status,lead_lag_rank,peer_"
            "sectors}] D-2 Layer2 并列板块(rotation_status ∈ {已涨,正涨,待涨}[0043 词表 · C6 起 typed enforce]+ "
            "lead-lag 轮动 · concept_code 同花顺概念代码[DEC-158 C6]· **取 "
            "query_concept_flow(period='realtime') 的 concept_code 列**(ISSUE-0816M 2026-08-17 已补 · "
            "此前该列不返回 ⇒ 52 个 parallel_sector 全 None)· 证据包方向页 / 裁决庭读 · DEC-112 批5.5)· source_task "
            "写入方(如 'industry_chain_research' / 'mainline_review')· reasons list 证据包。 🔴 **v6 逐链维护 5 "
            "字段(DEC-202 · mainline_review 研判场逐链写 · DEC-204 起 `query_active_directions` "
            "与证据包方向页**都会返它们** —— 此前两处读口皆无,写进去没有任何读方看得到,填充实测 0/12)**:`lifecycle_stage` ∈ "
            "{sprout,build,main_rise,diverge,high_vol,ebb_tail,retired_pending} 七态 · "
            "`dominant_force` ∈ {logic,sentiment}(**描述标签** = 谁在推这条链:逻辑主导 / 情绪主导;拿不准维持旧值并在 reasons 写分歧 · "
            "**不是闸、不拦新买**〔买入硬闸只有 红旗 hard / 程序底线 / 派发禁新买 三道 · DEC-287 E-1 / DEC-289 P6〕;腿型跟一致看多形态走 · DEC-300 B-1)· `campaign_type` playbook 键 · `capital_evidence` dict 资金证据 · `kill_conditions` "
            "list 方向级 kill 条款。 ⚠️ `position_budget_pct` **已随 DEC-204 撤销**(幽灵闸:零数据零读方,而 DEC-203 §3.3 "
            "对同一问题裁的是「不拍 cap · 只显形」)—— **别再传它**,方向级集中度现由证据包 `_direction_exposure_lines` 机械显形,不设闸。 "
            "五者**均可省略**,省略时保留库中旧值(COALESCE 语义 · 防单链写入抹掉别链已写字段); 🔴 **`thesis` 2026-09-03 起也可省略**(`ISSUE-0903G`):省 = 保留旧值, 与其余各项对齐 ⇒ **只刷 `lifecycle_stage`/`dominant_force` "
            "这类窄更新不必回贴整篇论点**(回贴整篇正是 `ISSUE-0830A` 要治的洗空形态)。⚠️ **新建一条方向仍必填**; 传空串 `''` 会被拒 —— "
            "要保留旧值请**整个省略**,不要传空。清空仍不允许。**缺格会逐链点名上证据包方向页**(缺什么 / 停了几天),不给默认值。 🔴 **DEC-313(2026-10-29 · 0318)方向一级不判主力周期段**(段位只在票级):"
            "`cycle_phase` / `cycle_phase_basis` / `game_q` 三格**停收**(传了拒收 · 历史值留档);方向答它和市场线的关系 —— "
            "`line_relations=[{cluster_id(主线页簇 id), relation ∈ lead 先手 / resonate 共振 / follow 跟随补涨 / detached 脱节 / "
            "independent 独立行情 / no_line 无市场线, basis=[≥1 条日尺度读数 · 同一行带来源标], note?}]`,跨多条线分行写"
            "(共振 / 跟随补涨 / 脱节必给 cluster_id · 先手 / 独立可不给 · no_line 单独一行不给);不传 = 保留;写口自动记判断日期(数据日),"
            "3 个交易日没重判 ⇒ 过期(读方印「过期 · 未重判」· 不参与任何规则)。例:市场线第 9 天分歧、研究面核心件刚跟上 ⇒ relation=follow,"
            "不是方向「拉升早段」。线的状态看线(生命周期 + 线状态),环节的早晚写在环节上,票的段位写在票上。"
            "所属市场线派发确认 / 线待分流 ⇒ 不列主攻。 🔴 **DEC-218 D8 两列**:`tier` "
            "∈ {main, watch} = 研判场每晚跨链裁定的两层(main = 明日主攻 ≤3 · 从缝合主线选 · watch = 观察方向照常维护四价不上桌)· 🔴 **只有研判场写 `tier`**(DEC-289 P2 · 周锚轻会 `industry_chain_research` 写 main 拒收 · 它只出研究面排序)· `retire_review_due` "
            "ISO 日期 = 退役硬判据到期(ebb_tail 连续 10 td 或 time_stop_date 到期 · 0-LLM direction_snapshot "
            "机械落,研判场当晚必出去留判断,答完可 `clear_fields=['retire_review_due']`)。两者不传 = 保留旧值。 🔴 **DEC-218 "
            "D10:`parallel_sectors[].concept_code` 必填** —— 写口先按名对 `ths_concept_index` 机器补码(精确 / 归一化 "
            "/ 拆段 / ≥3 字包含),补不上**拒收**并印回最接近的候选;THS 真没有对应概念时显式写 `concept_code: null` + "
            "`concept_code_basis: 'no_ths_concept:<为什么>'`(「没填」与「答了没有」必须分得开)。取码:拒收回执里「最接近」"
            "候选自带码(同花顺概念全目录 · 含 iFinD 独有 `001042_*` 环节板块);885 / 886 概念也可从 "
            "`query_concept_flow(period='realtime')` 的 concept_code 列取。声明前缀**按词识别**:`no_ths_concept` / "
            "`shared_concept` 后接英文冒号是规范写法,全角冒号 / `·` / `-` 也认并规范化落库(回执 `normalizations` 列明 · "
            "2026-09-13)。 🔴 **`key_stocks[].campaign_role`(DEC-208 资金博弈角色 · 与 link_role 并存)**:规范值六个 "
            "`hot_money_vehicle / ladder_leader / second_line / fundamental_anchor / gatekeeper / beta_follower`"
            "(方向内最强票必写 `hot_money_vehicle`),其它自由文本合法(**单行** · 含换行拒);🔴 DEC-287 J-4(W1-E E.2 · 2026-10-14):超过 "
            "`active_directions.CAMPAIGN_ROLE_MAX_LEN` 字**不再拒**,全文照落、回执 `normalizations` 提示「过长 · 依据写 note」;依据 / 长说明写同一项的 "
            "`note`;写成「<规范值> · <说明>」会被自动拆成规范值 + `note`"
            "(09-11 研判场 / 09-13 ICR 各实拒 203 字一次 —— 那道「>120 字拒」已撤)。`key_stocks[].anchor_as_of='YYYY-MM-DD'` = 四价数据时点"
            "(轻核继承原样复制)。 🔴 **`key_stocks[].system_eps_forward`(DEC-144 票级 · 2026-09-18 接全)**:每只拟入 key_stock 各一份系统自测 EPS,"
            "与方向级同一 typed 子 schema(`fy` / `as_of` 必填 · `eps:{bear,base,bull}` 嵌套 · `method` ∈ dcf/earnings/chain 可省),"
            "DRIFT-01 守卫同样拒漂移键(拒收文案带 `key_stocks[i](code)` 定位);算不出写 None 不硬凑 —— 🔴 **DEC-263 E1(2026-10-03)算不出必写 "
            "`key_stocks[].system_eps_not_computable_reason` ∈ cyclical / loss / restructuring / data_gap**(与 typed 互斥 · 验收格:每方向 ≥80% key_stock 有 typed 或原因)。 "
            "🔴 **DEC-263 四价拆两层**:腿价(甜点 / 确认)**不必再由研究估值生产** —— 20:03 `research_layer_fill` 机器兜底(max(本轮点火位, 筹码 70% 下沿, MA20) 最近者 / "
            "本轮高点 ×1.005 或前高)并标 `*_price_source='mechanical'`;你给了数值写口自动标 `research`,机器不再碰;结构变了才覆盖并写依据。 "
            "研究目标层(目标 / 离场):机器每晚算三源 `target_price_sources` {system_eps_pe, sell_side_median〔叙事上限〕, geometric} 并印在方向页,"
            "你选哪个写 `target_price` 就写 `target_price_source` 四选一(含 research);**目标低于现价照写并标 `below_price: true`**(那是「已透支」读数不是缺位 · "
            "写口全序闸对它放行目标侧),不要再留 None。 机械层只在券商同财年覆盖 <3 家时"
            "把它印成「系统自测·孤证」PE(seg5 / 同环倍数 / F0),**永不进 RR**;每份都进 `eps_shadow_ledger` 影子对账。"
            " 🔴 **三个 JSONB 数组字段(`key_stocks` / `parallel_sectors` / `kill_conditions`)改一格不要走本工具** —— "
            "本工具对它们是整块覆盖,手里没有全数组就会静默丢格(09-11 席位因此显式不传 kill_conditions):"
            "**加 / 换 / 删一项走 `edit_direction_list_item`**(2026-09-16 · `#590` / `#644`),"
            "**读某一列全文走 `query_active_directions(direction_keys=[key], fields=['kill_conditions'])`**(列投影 · 不截不压 · 不带 deltas);"
            "只改一环的 `rotation_status` / `lead_lag_rank` / `radar_only` 走 `update_parallel_sector_status`,只改一票四价走 `update_key_stock_prices`。"
            "**没有叫 `get_active_direction` 的 MCP 工具**(那是 DB 层函数名)。 🔴 "
            "**`parallel_sectors[].radar_only: true`(`#519` · 2026-09-10)"
            "**:这一环映射的概念**只为让雷达看得见**、成员绝大多数与本链无关时写它(实证「禽深加工 → 预制菜 885951.TI」101 只里禽相关 0 只)⇒ 点火榜 / "
            "候选面 / 新簇线索**不把它的成员算进本方向**,雷达列照读;不写 = 成员照 D6 算进方向内。只改这一格走 "
            "`update_parallel_sector_status(radar_only=...)`。 🔴 **雷达覆盖同花顺二级 / 三级行业与现行概念**(DEC-230 D2 · "
            "资金流 = iFinD 成分净额求和):iFinD 独有概念板块 `001042_*` 没有指数、不进雷达,映射到它时方向页雷达列印「雷达不覆盖」"
            "—— 要这一环的四态 / z 读数,改映射到 881 / 884 行业或 885 / 886 概念。 返回 "
            "{direction_key, status(**写后库内现值**), effective_line_relations / relations_as_of(写后库内现值 · DEC-313), "
            "recorded, four_price_warnings, "
            "ignition_watch_legs(🔴 **对写后库内现值求,不对本次入参求** · `#589` / `#638`:只有 status=active 才有腿,与 06:30 "
            "`ignition_watch_materialize` 读方向图同一谓词;所属市场线派发确认的票由物化方按线状态剔除 · DEC-313), normalizations, "
            "**research_face_lost**(#612 · 本次被移出 key_stocks 且不在本方向链图的 code:它从研究面上消失了 · advisory 不拒收 · "
            "若只是降为链图节点先把它写进链图再移出), next_action}。"
            "错误返回 ToolError 三字段(DEC-008)。"
        ),
    )
    def record_active_direction(
        direction_key: str,
        direction_name: str,
        thesis: str | None = None,
        status: str | None = None,
        weight: float | None = None,
        valuation_anchor: dict[str, Any] | None = None,
        time_stop_date: str | None = None,
        consensus_gap: str | None = None,
        key_stocks: list[Any] | None = None,
        parallel_sectors: list[Any] | None = None,
        source_task: str | None = None,
        reasons: list[Any] | None = None,
        lifecycle_stage: str | None = None,
        dominant_force: str | None = None,
        campaign_type: str | None = None,
        capital_evidence: dict[str, Any] | None = None,
        kill_conditions: list[Any] | None = None,
        clear_fields: list[str] | None = None,
        cycle_phase: str | None = None,
        tier: str | None = None,
        retire_review_due: str | None = None,
        cycle_phase_basis: list[str] | None = None,
        game_q: dict[str, Any] | None = None,  # DEC-262 C6
        line_relations: list[dict[str, Any]] | None = None,  # DEC-313 · 方向答与市场线的关系
    ) -> dict[str, Any]:
        import datetime as _dt

        from src.db import active_directions as ad_db

        tsd: _dt.date | None = None
        if time_stop_date:
            try:
                tsd = _dt.date.fromisoformat(time_stop_date)
            except ValueError as e:
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="validate_active_direction_input",
                    root_cause=f"time_stop_date 必须 ISO date YYYY-MM-DD · 收到 {time_stop_date!r}: {e}",
                ) from e
        rrd: _dt.date | None = None
        if retire_review_due:
            try:
                rrd = _dt.date.fromisoformat(retire_review_due)
            except ValueError as e:
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="validate_active_direction_input",
                    root_cause=(
                        f"retire_review_due 必须 ISO date YYYY-MM-DD · 收到 {retire_review_due!r}: {e}"
                    ),
                ) from e
        try:
            _ad_receipt = ad_db.upsert_active_direction(
                direction_key=direction_key,
                direction_name=direction_name,
                thesis=thesis,
                status=status,
                weight=weight,
                valuation_anchor=valuation_anchor,
                time_stop_date=tsd,
                consensus_gap=consensus_gap,
                key_stocks=key_stocks,
                parallel_sectors=parallel_sectors,
                source_task=source_task,
                reasons=reasons,
                lifecycle_stage=lifecycle_stage,
                dominant_force=dominant_force,
                campaign_type=campaign_type,
                capital_evidence=capital_evidence,
                kill_conditions=kill_conditions,
                clear_fields=clear_fields,
                cycle_phase=cycle_phase,
                tier=tier,
                retire_review_due=rrd,
                cycle_phase_basis=cycle_phase_basis,
                game_q=game_q,  # DEC-262 C6(DEC-313 起方向级停收 · 传了由写口拒收并教它写关系)
                line_relations=line_relations,
            )
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="validate_active_direction_input",
                root_cause=f"active_direction 校验失败: {e}",
            ) from e
        except Exception as e:  # noqa: BLE001 · pool/psycopg 等 · L6 诚实抛错不静默
            raise MCPServerError(
                component="mcp/record-decision",
                operation="pg_upsert_active_direction",
                root_cause=f"upsert active_directions 失败 · {type(e).__name__}: {e}",
            ) from e
        # 🔴 PLAN 5.10 / 5.6(DEC-214 · 2026-09-03)· 两件事必须**回到 LLM 面前**,
        #    否则就是「算出来没人看得见」(铁律 36.2:放进容器 ≠ 有人消费)。
        #    ① 四价完整性缺口 —— **不拒收**(ISSUE-0831F 【技术】栏原文),但研判场必答;
        #    ② advisory 观察腿入参 —— C-1 后半的下注通道:T>10 的论点靠它等点火,
        #       触发后进机会法庭按 T≤10 下注(DEC-214 §1.5「没有它研究层就真的没有下注通道」)。
        _legs = _ad_receipt.get("ignition_watch_legs") or []
        _gaps = _ad_receipt.get("four_price_warnings") or []
        # 🔴 W1-19(2026-09-11 · `#560` · AUDIT-2026-09-11 §3):`next_action` 按调用方分流 ——
        #    研究 / 复盘任务(mainline_review / industry_chain_research / weekly_review)按 AGENT_IDENTITY §5
        #    **不武装**(观察腿由 06:30 `ignition_watch_materialize` 0-LLM 物化,建议进庭走 `mark_fast_track`),
        #    此前回执固定催「逐条 manage_trigger」,三晚三席各靠自觉顶住一次。
        #    (DEC-313:不再按方向级段位分流 —— 所属市场线派发确认的票由物化方按线状态剔除)
        # 🔴 `#589` / `#638` / `#642`(2026-09-16):分流键一律取 **DB 层 RETURNING 回来的库内现值**
        #    (`effective_status`),不取本次入参 —— 部分更新时入参是 None,而库里可能已是 parked;
        #    腿本身也已由 DB 层按现值算好,这里只配一句 next_action。
        _research_tasks = {"mainline_review", "industry_chain_research", "weekly_review"}
        _eff_status = str(_ad_receipt.get("effective_status") or "").strip().lower()
        if _eff_status and _eff_status != "active":
            _next = (
                f"ℹ️ 方向库内 `status={_eff_status}` ⇒ 不在 06:30 `ignition_watch_materialize` 的物化面"
                "(它只读 active)· 不进候选面 / 点火榜 · **不生成观察腿**;要回到下注面须 status='active'"
            )
        elif str(source_task or "") in _research_tasks:
            _next = (
                f"✅ 本任务(`{source_task}`)**不武装**(AGENT_IDENTITY §5 载体唯一 · 研究与复盘任务不调 "
                f"`manage_trigger`)· {len(_legs)} 条观察腿由每交易日 06:30 `ignition_watch_materialize` 按 "
                "`breakout_confirm_price` 0-LLM 物化(advisory · 昨收已在线上 / 庭已否 / 所属市场线派发确认的不挂 · DEC-228 ② · DEC-313),"
                "挂不挂由下一场裁决庭决定;建议进庭走 `mark_fast_track`"
            )
        elif _legs:
            _next = (
                f"🔴 **{len(_legs)} 条 advisory 观察腿待武装**(DEC-214 C-1 · 研究层的下注通道):"
                f"逐条 `manage_trigger(operation='arm', tier='advisory', trigger_type='above')` "
                f"挂在突破确认位;触发后它把这条论点推进机会法庭,按兑现两问重评(兑现窗 ≤10 默认先验 · DEC-289 P6)。"
                f"🔴 **必须是 advisory** —— executable 会成为第三条武装路径(DEC-211 A-1 载体唯一)。"
            )
        else:
            _next = (
                "⚠️ 本方向**没有可武装的观察腿**(key_stocks 全缺突破确认位)⇒ "
                "T>10 的论点在这里等不到点火,研究层这一条就没有下注通道 · "
                "补 `breakout_confirm_price` 或在研判场写明为什么定不出"
            )
        return {
            "direction_key": direction_key,
            "status": _ad_receipt.get("effective_status")
            or status,  # 写后库内现值(status 省略时尤其要看它)
            "effective_line_relations": _ad_receipt.get("effective_line_relations") or [],
            "relations_as_of": _ad_receipt.get("relations_as_of"),
            "recorded": True,
            "four_price_warnings": _gaps,
            "ignition_watch_legs": _legs,
            # 2026-09-13 · 写口替人改过的字(campaign_role 拆分 / concept_code_basis 前缀规范化)——
            #    机器改了研判场的字就必须让它看见;空 = 原样落库。
            "normalizations": _ad_receipt.get("normalizations") or [],
            # `#612` · 移出 key_stocks 且不在链图的 code(advisory · 不拒收 · 回执让席位看见)
            "research_face_lost": _ad_receipt.get("research_face_lost") or [],
            "next_action": _next,
        }

    @server.tool(
        name="update_parallel_sector_status",
        description=(
            "**窄写口:只改一条方向里某一个环节的 `rotation_status` / `lead_lag_rank` / `radar_only`**"
            "(`pending_work #423` · 2026-09-08 新建)。"
            " 入参:`direction_key` · `sector`(**必须是该方向 `parallel_sectors[].sector` 的原字符串**)·"
            " `rotation_status` ∈ 已涨 / 正涨 / 待涨(可省)· `lead_lag_rank` int(可省)·"
            " `radar_only` bool(可省 · `#519`:true = 这一环映射的概念只喂雷达,"
            "其成员不算进本方向的点火榜 / 候选面 / 新簇覆盖;false 撤回)。"
            " 🔴 **轻核档重标 `rotation_status` 请用本工具,不要走 `record_active_direction`** ——"
            "后者对 `parallel_sectors` 是**整块覆盖**,只改一格得先整包回读再整块回写"
            "(单条约 13K tokens · 4 条即超限),而整块回写正是 2026-08-27 洗库事故的形状。"
            " 本工具用 `jsonb_set` 定位到那一项的下标,**同数组其余项与其余格一个字不动**。"
            " ⚠️ **环节名找不到就抛错,不自动新建** —— 拼错一个名字就在数组尾部长出一条新环节,"
            "是这个字段变成垃圾场的最快路径。要**加 / 删 / 整格换**一环走 `edit_direction_list_item(field='parallel_sectors')`(2026-09-16)。"
            " 返回 `{direction_key, sector, index, updated, rotation_status, lead_lag_rank, radar_only}`。"
        ),
    )
    def update_parallel_sector_status_tool(
        direction_key: str,
        sector: str,
        rotation_status: str | None = None,
        lead_lag_rank: int | None = None,
        radar_only: bool | None = None,
    ) -> dict[str, Any]:
        from src.db.active_directions import update_parallel_sector_status

        try:
            # `@transactional` 注入 conn(与 `upsert_active_direction` 同范式)
            return update_parallel_sector_status(
                direction_key=direction_key,
                sector=sector,
                rotation_status=rotation_status,
                lead_lag_rank=lead_lag_rank,
                radar_only=radar_only,
            )
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="update_parallel_sector_status",
                root_cause=str(e),
            ) from e

    @server.tool(
        name="edit_direction_list_item",
        description=(
            "**方向图三个 JSONB 数组字段的单元级写口:加 / 换 / 删一项**"
            "(`key_stocks` / `parallel_sectors` / `kill_conditions` · `pending_work #590` / `#644` · 2026-09-16)。"
            " 入参:`direction_key` · `field` ∈ key_stocks / parallel_sectors / kill_conditions ·"
            " `operation` ∈ add / replace / **patch** / remove · `match`(定位既有项:key_stocks 给 `code`、parallel_sectors 给"
            " `sector` 原字符串、kill_conditions 给结构化条款的 key 名 / 条款逐字 / 唯一子串 / 下标 int;add 不给)·"
            " `item`(新格:dict 字段给整项 dict、kill_conditions 给一条字符串;remove 不给)· `reason` ≥10 字。"
            " 🔴 **为什么用它不用 `record_active_direction`**:后者对这三列是整块覆盖,改一格得先整包回读再整块回写,"
            "而 compact 档截条数(kill 7→5)、全文档被 provisional_deltas 撑到 7~14 万字符超工具上限"
            " ⇒ 09-11 席位显式不传 kill_conditions(传即丢后 2 条)、ICR 09-13 定好的两格三档没落库。"
            " 本工具在行锁事务里由机器读-改-写,**你永远不必握全数组**;改完的整列过与整块写口**同一条校验链**"
            "(campaign_role 拆分 / link_role 词表 / 四价数值型 + 序关 / concept_code 机器补码与在册校验 / key_stocks.sector 引用完整性)。"
            " ⚠️ add 撞已有 code / sector ⇒ 拒(用 replace);replace / remove 找不到 ⇒ 拒,**不自动新建、不静默跳过**;"
            " replace 是**整格替换**不是合并;🔴 **只改一两个键用 `patch`**(2026-10-04 · item 只列要改的键,值 null = 删该键,其余键与 note 原样保留 · 例:收敛 campaign_role 时 `operation='patch', match='603259', item={'campaign_role': null}`);四价仍走 `update_key_stock_prices`、环节状态走 `update_parallel_sector_status`;"
            " remove 一环时若仍有 key_stock 的 `sector` 指着它 ⇒ 拒(先给票改环节),其余环节 `peer_sectors` 里的引用自动剔除并在回执"
            " `peer_refs_stripped` 列明。读那一列全文走 `query_active_directions(direction_keys=[key], fields=['kill_conditions'])`。"
            " 返回 {direction_key, field, operation, index, before, after, n_before, n_after, normalizations,"
            " peer_refs_stripped, four_price_warnings, reason, updated}。错误返回 ToolError 三字段(DEC-008)。"
        ),
    )
    def edit_direction_list_item_tool(
        direction_key: str,
        field: str,
        operation: str,
        reason: str,
        match: Any = None,
        item: Any = None,
    ) -> dict[str, Any]:
        from src.db.active_directions import edit_direction_list_item

        try:
            # `@transactional` 注入 conn(与 `update_parallel_sector_status` 同范式)
            return edit_direction_list_item(
                direction_key=direction_key,
                field=field,
                operation=operation,
                reason=reason,
                match=match,
                item=item,
            )
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="edit_direction_list_item",
                root_cause=str(e),
            ) from e
        except Exception as e:  # noqa: BLE001 · pool/psycopg 等 · L6 诚实抛错不静默
            raise MCPServerError(
                component="mcp/record-decision",
                operation="pg_edit_direction_list_item",
                root_cause=f"edit_direction_list_item 失败 · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="append_direction_delta",
        description=(
            "DEC-172 · 方向增量 append(**日频 · PATCH 语义** · 治 record_active_direction 全行覆盖)。"
            "daily_council 段3 每天产 ≤3 条方向增量,过去只能落报告 —— 因为唯一的写工具是 upsert-by-key"
            "**整行覆盖**,写一条便签会冲掉整篇周研并顺手改掉方向权重(踩段3 三禁)。本工具只 append"
            " active_directions.provisional_deltas 一列,**物理上碰不到 thesis / weight / key_stocks**"
            "(三禁由 schema 保证,不靠自觉)。"
            "参数:direction_key(必须是已建方向 · 新方向立项走周日周锚轻会(ICR))/ delta_type ∈ "
            "{kill_hit 方向层 kill 命中 | sweet_touch 关键标的触甜点 | capital_shift 资金腿变化 | "
            "thesis_crack 论点出现裂缝 | new_evidence 新增证据 | note 其他}/ text(≥10 字 · 一句话说清)/"
            " source_task(血缘)/ evidence(可选 · **字符串**:一句数字与出处 · 不收对象 / 列表 —— 10-18 周会首轮 7 条传 dict 全被 schema 拒)。"
            "读侧:query_active_directions 默认只回未消化增量;周日周锚轻会(ICR)消化后转正或丢弃(都留痕)。"
        ),
    )
    def append_direction_delta(
        direction_key: str,
        delta_type: str,
        text: str,
        source_task: str,
        evidence: str | None = None,
    ) -> dict[str, Any]:
        from src.db import active_directions as ad_db

        try:
            return ad_db.append_direction_delta(
                direction_key=direction_key,
                delta_type=delta_type,
                text=text,
                source_task=source_task,
                evidence=evidence,
            )
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="append_direction_delta",
                root_cause=str(e),
            ) from e
        except Exception as e:  # noqa: BLE001 · L6 诚实抛错不静默
            raise MCPServerError(
                component="mcp/record-decision",
                operation="append_direction_delta",
                root_cause=f"append 方向增量失败 · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="record_cluster_phase_override",
        description=(
            "DEC-239 D4 4.3(2026-09-25 · DEC-242)· 研判场**市场主线席**改写机械簇相位的登记口:六格 ① 不同意机器的 "
            "`phase_reading`(launch / ferment / diverge / climax / ebb)时**必须**调本工具,不调 = 同意机器读数。"
            "参数:trade_date(数据日 · 主线页「数据日」· ISO)/ cluster_id(主线页「簇 id」列,或 "
            "`query_intraday(task_id='market_mainline_daily')` 行的 `cluster_id` · **不是 # 序号也不是概念码**)/ "
            "override_phase(五态 + unknown)/ new_readings(**≥1 条页上没有的新增读数** · 文本数组 · 与 DEC-229 ⑤ 段位软棘轮"
            "同一条纪律:举不出新读数 ⇒ 维持机器读数,不许改写)/ basis(散文 · 可选)。"
            "三道拒收:cluster_id 不在该日主线表 · override 与机器读数相同 · new_readings 空。幂等键 (trade_date, cluster_id, 席) ⇒ 重写覆盖。"
            "🔴 DEC-277 ②(2026-10-09用户拍板):改写**进当夜预裁** —— 研判场收工后 `evidence_pack_refresh` 重跑预裁,改写簇的票按改写相位排序,"
            "机械段位默认(庭写口簇级软棘轮的基准)也按改写相位给,预裁页并印机器读数;夜闸降腿 / 盘中撤腿看本线线状态〔待分流 / 派发确认 · DEC-312〕不读相位,不受影响。"
            "同时进周会「簇级段位记分」念「改写 n / 改写后成员 T+1 / T+5」(读口 `query_cluster_phase_overrides`)。"
            "返落库行(含从主线表抄的 cluster_key / cluster_name / machine_phase)。"
        ),
    )
    def record_cluster_phase_override(
        trade_date: str,
        cluster_id: int,
        override_phase: str,
        new_readings: list[str],
        basis: str | None = None,
    ) -> dict[str, Any]:
        from datetime import date as _date

        from src.db import cluster_phase_override as cpo_db

        try:
            return cpo_db.record_cluster_phase_override(
                trade_date=_date.fromisoformat(str(trade_date)[:10]),
                cluster_id=int(cluster_id),
                override_phase=str(override_phase),
                new_readings=list(new_readings or []),
                basis=basis,
                source_task="mainline_review",
            )
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_cluster_phase_override",
                root_cause=str(e),
            ) from e
        except Exception as e:  # noqa: BLE001 · L6 诚实抛错不静默
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_cluster_phase_override",
                root_cause=f"登记簇相位改写失败 · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="record_line_ruling",
        description=(
            "🔴 **DEC-341 · 模型对归属 · 状态 · 龙头与角色的最终改写写口**(柱 0:事实与初判归机器 · 判断归模型 · 规则 "
            "`judge.machine_initial_model_final` · `desk.home_line_override` · `phase.line_state`)。三种改写一个写口、同一套规矩:"
            "**① 每项引 ≥2 条本对象的当下读数** `evidence=[{key, v, as_of 'HH:MM', obj?, stance?}]`(机器逐条核是不是那一拍的事实 · "
            "`line.*` 键核对象自己 · `stock.*` 键 `obj` 写 6 位码且须是对象成员 · 只引市场级读数〔指数 · 全市场封板数 · 环境档信号〕拒并指路;"
            "核不过 ⇒ 这一项拒并回真值);**② 一次裁定管到你自己再改 / 当晚复盘 / 写明的新硬事实**(对象封板归零 · 对象龙头跌停 · 成员新硬事实公告 ⇒ "
            "机器落一行重判事实、事件流叫醒你重判)—— 除此之外机器不悄悄改回;**③ 裁定与同一时刻的机器初判原值并排存着**(次日各记一次对错 · 只作读数)。"
            "\n参数:`trade_date`(研判场 = 数据日 · 归属页标题那天;作战台 = 今天 · ISO)· `source_task` ∈ mainline_review / endgame_plan_am / endgame_plan / adhoc · "
            "`rulings` = 列表,每项三选一:"
            "\n- **归属**:`{code, target: 'reason:<词>' | 'cluster:<簇码>' | 'board:<板块>'(或旧写法 cluster_id / cluster_key)| none: true(个股行情), evidence, falsifier}` —— "
            "线只能从当天的线里选;有效期内机器当天的归属计算不覆盖它(成员表 `line_key` 取裁定值 · `home_basis='ruled'`);"
            "\n- **状态**:`{target: 对象键, state: 'normal' | 'pending_split' | 'distribution' | 'reaccumulate', evidence, falsifier}`(不带 code)—— "
            "落 `line_state_ruling`;读状态只有一个入口(`desk_floors.object_state` · 快核 / 线表 / 对象卡 / 排席同读):有效裁定 ⇒ 用它(source=model);"
            "派发确认是默认拦 ⇒ 你判断它仍可做就先改判再下单(改判后 30 分钟内同对象的买入在对账里单列);"
            "\n- **龙头与角色**:`{code, target: 对象键, role: 'leader' | 'front' | 'core' | 'follower', evidence, falsifier}`(弹性是读数 `elastic_tags`、补涨是入场类别 ⑪ · 都不是角色)—— 落 `object_role_ruling` · 成员表 `role_basis='model'`。"
            "\n`falsifier` = 一句机器可判的证伪(≥6 字)。🪦 `hard_fact_id`(交易时段把票改出待分流线必带硬事实)已退役 —— 由 ①「≥2 条本对象读数」取代,传了照收不用。"
            "逐项拒收(一项拒不影响其它项)。返 `{trade_date, source_task, ok: [落库行 + kind + 裁之前的样子], rejected: [{i, kind, code?, target?, why, truth?}]}`。"
        ),
    )
    def record_line_ruling(
        trade_date: str,
        rulings: list[dict[str, Any]],
        source_task: str = "mainline_review",
    ) -> dict[str, Any]:
        from datetime import date as _date

        from src.db import line_ruling as lr_db

        try:
            d = _date.fromisoformat(str(trade_date)[:10])
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_line_ruling",
                root_cause=f"trade_date 不是 ISO 日期:{trade_date!r}",
            ) from e
        if not isinstance(rulings, list) or not rulings:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_line_ruling",
                root_cause="rulings 必须是非空列表(每项三选一:归属 {code, target | none, evidence, falsifier} · "
                "状态 {target, state, evidence, falsifier} · 角色 {code, target, role, evidence, falsifier})",
            )
        try:
            return lr_db.record_rulings(trade_date=d, rulings=rulings, source_task=str(source_task))
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_line_ruling",
                root_cause=str(e),
            ) from e

    @server.tool(
        name="record_cluster_ruling",
        description=(
            "🔴 **DEC-341 · 题材簇认定与核心池写口**(规则 `cluster.theme_cluster` · `cluster.core_pool` · 柱 0 改写规矩)。"
            "机器每晚提议「哪几条原因词线是同一件事」(`theme_cluster_proposal_daily` · 三样依据并排:原因词共现 · 成员重合度 · 近 20 日同涨跌 · 证据包簇提议页);"
            "研判场逐个认,执行官盘中可增删核心池。认下的簇 = 一等对象 `cluster:<簇码>`(线表每拍一行 · 对象卡 `query_object_card(kind='cluster')` · "
            "两张榜 · 五行第 ① 行可认 · 同线计数簇内各成员线合并成一个对象计),**有效到认定日(服务日)起第 3 个交易日收盘**,过期没人再认 ⇒ 失效、成员线各自为对象。"
            "\n参数:`task_id` ∈ mainline_review / endgame_plan_am / endgame_plan / adhoc · `service_date`(这次认定服务的交易日 · ISO · 研判场 = 明天那个交易日 · 作战台 = 今天)· "
            "`rulings` = 列表,每项 `{op, …, why(≥6 字), evidence: [≥2 条本对象的当下读数 {key, v, as_of 'HH:MM', obj?}]}`:"
            "\n- `merge`:`member_lines`(≥2 条 `reason:` 线)· `cluster_code?`(提议码 P… = 认这条提议 · 已有簇码 C… = 再认续期并换成员线)· `name?` —— 读数引成员线的(`obj` 写哪条线);"
            "\n- `split`:`cluster_code` · `member_lines`(拆出去的)· `name?`(拆出 ≥2 条另成新簇);"
            "\n- `rename`:`cluster_code` · `name`;"
            "\n- `reject`:`cluster_code`(提议码 = 不认这条提议 · 簇码 = 提前失效);"
            "\n- `pool_add`:`cluster_code` · `codes`(6 位 · name 真核)· `role` ∈ leader 龙头 / front 前排 / core 中军(弹性是读数 `elastic_tags`、补涨是入场类别 ⑪ · 写 elastic / catch_up 拒)—— "
            "池里要有**还买得到的票**(不涨停的中军 · 20 厘米与小市值的强票 · 跟龙头同涨跌的强票);"
            "\n- `pool_remove`:`cluster_code` · `codes`(删掉的机器不再加回)。"
            "\n读数核法同 `record_line_ruling`(`line.*` 核簇或成员线 · `stock.*` 的 `obj` 须是簇的成员或池里的票 · 只引市场级读数拒)。逐项拒收。"
            "返 `{service_date, task_id, ok: [{op, cluster_code, cluster_key, name, member_lines, valid_until, pool?, evidence}], rejected: [{i, op, why, truth?}]}`。"
        ),
    )
    def record_cluster_ruling(
        task_id: str,
        service_date: str,
        rulings: list[dict[str, Any]],
    ) -> dict[str, Any]:
        from datetime import date as _date

        from src.core.time_utils import now_cn
        from src.db import theme_cluster as tc
        from src.db.pool import db_session

        try:
            sd = _date.fromisoformat(str(service_date)[:10])
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_cluster_ruling",
                root_cause=f"service_date 不是 ISO 日期:{service_date!r}",
            ) from e
        if not isinstance(rulings, list) or not rulings:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_cluster_ruling",
                root_cause="rulings 必须是非空列表(每项 {op ∈ merge / split / rename / reject / pool_add / pool_remove, …, why, evidence≥2})",
            )
        if str(task_id) not in tc.SOURCE_TASKS:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_cluster_ruling",
                root_cause=f"task_id 必须 ∈ {tc.SOURCE_TASKS}(收到 {task_id!r})",
            )
        try:
            with db_session() as conn:
                out = tc.record_cluster_ruling(
                    conn, task_id=str(task_id), service_date=sd, rulings=rulings, now=now_cn()
                )
                conn.commit()
            return out
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_cluster_ruling",
                root_cause=str(e),
            ) from e

    @server.tool(
        name="record_line_leader",
        description=(
            "**线龙头裁定 + 主导环节写口**(研判场市场主线席 · 夜里 · 08:30~15:00 拒收 · 作战台不能调)。"
            "裁「这条线的市场风向标是谁」+ 点名主导环节 —— **只作读数与环节点名,不进任何闸、不裁买卖**"
            "(派发 / 待分流看本线线状态 `phase.line_state`,龙头断板 / 换龙只是高度里的一个事实 · 龙头裁定 `line.leader_judged_branch`)。"
            "\n参数:`trade_date`(数据日 = 最新主线页那天 · ISO)· `leader_code`(6 位 · 那天归这条线的涨停票、板数在线内最高一档〔≥ 最高板 − 1〕)· "
            "`cluster_id`(主线页簇 id)| `cluster_key` · `evidence=[≥1 条 · 每条同一行带来源标]` · "
            "`falsifier`(一句机器可判的证伪 · ≥6 字)· `segments?=[{name(2~20 字), codes:[本线票 1~8 只]}]`(≤6 个 · 主导环节点名 · 只作读数)· "
            "`source_task?` · `seat_kind?`(只收 `line`)· "
            "`line_view?`(线席「明日先手位」∈ 延续 / 分化 / 转弱)+ `line_view_falsifier`(写了 line_view 必带 · "
            "{metric: n_up | rank | max_board, op: < | <= | > | >=, value, text} · 次日按主线页字面结算)。"
            "\n什么时候调:点名了主导环节就必调(风向标就是机器龙头时 `leader_code` 填机器龙头);机器龙头不是钱在跟的那只 ⇒ 裁真正的风向标。"
            "幂等键 (trade_date, cluster_key, source_task) ⇒ 重裁覆盖。"
            "停收:`seat_kind='emergent'`(冒头席 · 随作战计划冒头预案 DEC-338 已退役 · 传了拒收)。返落库行 + 机器选的龙头 + effect 一句。"
        ),
    )
    def record_line_leader(
        trade_date: str,
        leader_code: str,
        evidence: list[Any],
        falsifier: str,
        cluster_id: int | None = None,
        cluster_key: str | None = None,
        segments: list[dict[str, Any]] | None = None,
        source_task: str = "mainline_review",
        seat_kind: str = "line",
        line_view: str | None = None,
        line_view_falsifier: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        from datetime import date as _date

        from src.db import line_leader_ruling as llr

        if str(seat_kind or "line") == "emergent":
            # 🪦 DEC-338(W5n 第 9 组):冒头席随作战计划冒头预案(`emergent[]`)退场 —— 写口不再收
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_line_leader",
                root_cause=(
                    "seat_kind='emergent' 已退役(DEC-338 起退场:作战计划停收冒头预案 emergent[],冒头线不再有龙头席)—— "
                    "冒头线的判断写线卡判断栏 `record_card_judgement(kind='line')`;线席照旧传 seat_kind='line'"
                ),
            )
        try:
            d = _date.fromisoformat(str(trade_date)[:10])
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_line_leader",
                root_cause=f"trade_date 不是 ISO 日期:{trade_date!r}",
            ) from e
        try:
            return llr.record_line_leader(
                trade_date=d,
                leader_code=str(leader_code or ""),
                cluster_id=int(cluster_id) if cluster_id is not None else None,
                cluster_key=str(cluster_key) if cluster_key else None,
                segments=segments,
                evidence=list(evidence or []),
                falsifier=falsifier,
                source_task=str(source_task),
                seat_kind=str(seat_kind or "line"),
                line_view=line_view,
                line_view_falsifier=line_view_falsifier,
            )
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_line_leader",
                root_cause=str(e),
            ) from e
        except Exception as e:  # noqa: BLE001 · L6 诚实抛错不静默
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_line_leader",
                root_cause=f"登记线龙头裁定失败 · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="record_event_calendar",
        description=(
            "🔴 **整链 1.7(DEC-331 · 2026-11-09)· 事件日历写口** —— 已知的未来日程 + 当晚新增的重大消息分级(研判场每晚现查后写 · 夜里 / 对话)。"
            "参数:`events` = [{event_date(ISO · 今天 −3 天 ~ +120 天), kind ∈ meeting 重要会议 / data_release 数据发布 / policy_window 政策窗口 / "
            "industry_event 产业大会·新品发布 / earnings_season 财报季 / index_rebalance 指数调样 / overseas 海外议息·外盘事件 / news 当晚新增重大消息, "
            "title ≥4 字, scope?{keywords[], directions[], lines['reason:<词>' …]}, strength ∈ strong / mid / weak(你的判断 · 不加权), "
            "source(**必填** · 哪条快讯 / 公告 / 官网 / MCP 工具 · 数据类陈述零训练数据)}](一次 ≤30 条)· `recorded_by` ∈ mainline_review / adhoc / weekly_review / industry_chain_research。"
            "幂等键 (event_date, kind, title) ⇒ 再写 = 覆盖强度 / 范围 / 来源。"
            "**读法**:研判场线卡判断栏与市场卡 / 线卡「未来几日」格的输入(写依据时带来源)· 不加权、不进排序键(DEC-287 L-4)· 证据包「未来 1~5 日」页与 `query_event_calendar` 读它;"
            "机器拿得到的固定日程由本地作业每晚写进同一张表(`recorded_by='machine_calendar'` · 不用你写),拿不到的不臆造。返写入行。"
        ),
    )
    def record_event_calendar(
        events: list[dict[str, Any]], recorded_by: str = "mainline_review"
    ) -> dict[str, Any]:
        from src.core.time_utils import today_cn
        from src.db.event_calendar import record_events

        try:
            with psycopg.connect(_build_pg_conn_str()) as conn:
                rows = record_events(
                    conn, list(events or []), recorded_by=str(recorded_by), today=today_cn()
                )
                conn.commit()
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_event_calendar",
                root_cause=str(e),
            ) from e
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_event_calendar",
                root_cause=f"PG 写入失败 · {type(e).__name__}: {e}",
            ) from e
        return {
            "written": len(rows),
            "events": rows,
            "effect": "已进事件日历 · 证据包「未来 1~5 日」页下一次重渲可见 · 只作研判场判断输入(不加权)",
        }

    @server.tool(
        name="record_market_state_ruling",
        description=(
            "**研判场对市场状态标签的同意 / 反驳**(全景席状态句的落点 · 夜里 · 08:30~15:00 拒收 · 规则键 `state.two_layer`)。"
            "机器标签(`market_state_daily` · 收盘后 · 证据包全景席状态块)说的是**这一段(周 / 月级)谁的钱在主导**,不是明天;"
            "它是背景:不碰仓位与买不买,也不定盘中盯谁(盯盘面由当下最强的线定)。"
            "\n参数:`trade_date`(= 状态表最新一行的数据日 · ISO)· `stance` ∈ agree / disagree · "
            "`label`(disagree 必填 ∈ inst_herd / broad_bull / rotation / small_shrink / defense / ice / repair · 不能等于机器平滑标签)· "
            "`reasons` ≥1 条(每条同一行带来源标 · 反驳至少一条带数字)· `falsifier`(一句机器可判的证伪 · ≥6 字)· `note?` · "
            "`source_task` ∈ mainline_review / adhoc。"
            "\n停收的入参:`emergent_slots` · `watch_breadth`(冒头预案名额与盘中盯盘宽度 DEC-338 起退役 · 两列停算停写)—— 传了拒收。"
            "\n效力:只落你的裁定(`ruling` · 机器标签原样留 `ruling.machine`)· 回执 `label_used` = 当下生效的标签(反驳 ⇒ 你给的)。每天一行,再裁覆盖。"
        ),
    )
    def record_market_state_ruling(
        trade_date: str,
        stance: str,
        reasons: list[Any],
        falsifier: str,
        label: str | None = None,
        note: str | None = None,
        source_task: str = "mainline_review",
        # 🪦 DEC-338 停收(冒头名额 / 盯盘宽度两列停算停写)· 名字留在签名里是为了传了能拒收并指路(不收 FastMCP 会静默丢)
        emergent_slots: Any = None,
        watch_breadth: Any = None,
    ) -> dict[str, Any]:
        from datetime import date as _date

        from src.fetch.market_state import record_ruling

        _retired = [
            k
            for k, v in (("emergent_slots", emergent_slots), ("watch_breadth", watch_breadth))
            if v is not None
        ]
        if _retired:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_market_state_ruling",
                root_cause=(
                    f"{' / '.join(_retired)} 已退役(DEC-338):两层状态不再产冒头预案名额与盘中盯盘宽度(两列停算停写 · 迁移 0343),"
                    "盯盘面由当下最强的线定 —— 状态句只写 stance / label / reasons / falsifier,别再传这两个参数"
                ),
            )
        try:
            d = _date.fromisoformat(str(trade_date)[:10])
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_market_state_ruling",
                root_cause=f"trade_date 不是 ISO 日期:{trade_date!r}",
            ) from e
        try:
            return record_ruling(
                trade_date=d,
                stance=str(stance or ""),
                label=label,
                reasons=list(reasons or []),
                falsifier=falsifier,
                note=note,
                source_task=str(source_task),
            )
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_market_state_ruling",
                root_cause=str(e),
            ) from e
        except Exception as e:  # noqa: BLE001 · L6 诚实抛错不静默
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_market_state_ruling",
                root_cause=f"登记状态裁定失败 · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="consume_direction_deltas",
        description=(
            "W1-17(2026-09-11 · `#568` 真因 N16)· 方向增量**消化**写口 —— DEC-172「周日周锚轻会(ICR)消化」此前"
            "**全仓零写口**,12 条方向累计 351 条 `provisional_deltas` 全未消化、单条方向 compact 115K 字符。"
            "把 `direction_key` 下未消化增量标 `consumed_at/consumed_by`(**不删条目 · 留痕 · 幂等**);"
            "`before_ts`(ISO)给了就只消化那一刻之前的(重排后新来的留给下一周)。"
            "**谁调**:industry_chain_research 周日重排在读过全量(`query_active_directions(direction_keys=[key], compact=False)`)并回贴 thesis 后调;"
            "研判场 / 裁决庭不调(它们只读未消化)。读侧:`query_active_directions(compact=true)` 默认只回最近 20 条未消化"
            "(`provisional_deltas_omitted_n` 告诉你省了几条),全量走 `direction_keys=[key]` + compact=false(**没有 `get_active_direction` 这个工具**)。"
            "返 {direction_key, consumed_n, remaining_n}。"
        ),
    )
    def consume_direction_deltas(
        direction_key: str,
        consumed_by: str,
        before_ts: str | None = None,
    ) -> dict[str, Any]:
        from src.db import active_directions as ad_db

        try:
            return ad_db.consume_direction_deltas(
                direction_key=direction_key, consumed_by=consumed_by, before_ts=before_ts
            )
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="consume_direction_deltas",
                root_cause=str(e),
            ) from e
        except Exception as e:  # noqa: BLE001 · L6 诚实抛错不静默
            raise MCPServerError(
                component="mcp/record-decision",
                operation="consume_direction_deltas",
                root_cause=f"消化方向增量失败 · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="update_key_stock_prices",
        description=(
            "DEC-161 C2 · 锚价日更窄更新(v6:锚价维护归夜链 mainline_review 研判场 · 原 deep_memo_batch 备忘批已退役;旧宿主 "
            "anchor_daily_recalib 已随 v6 退役)· 只改一条 active 方向内**指定 code 的四价** + updated_at · **不碰 "
            "thesis/parallel_sectors/weight/链图**(治全行回贴清空 · 产业判断永远周频)。日更的只是价格结构参数。 "
            "🔴 DEC-263 E1(2026-10-03):改甜点 / 确认 ⇒ 写口标 `*_price_source='research'` 并删掉机器那句依据,20:03 机器不再碰这一价;`clear_prices` 清腿价 ⇒ 来源一并清,次日 20:03 机器重新兜底(所以「定不出」清掉即可,不必硬凑);目标在现价之下(已透支)照写 ⇒ 同传 `below_price=True`(序关闸对目标侧放行 · 不传 = 保留旧值由 20:03 机器按现价重标)。 "
            "参数:direction_key(方向 slug · 如 'ai_compute_chain')· code(必须已在该方向 key_stocks 内 · 不存在 "
            "fail-fast · 新增标的走周频 record_active_direction)· reason(必填 · ≥10 字 · 变价一行依据 · 反偷懒 · 不落库仅回执)"
            "· 四价可选(forward_sweet_price / breakout_confirm_price / target_price / exit_price · "
            "**None=保持原值不动** · 提供非 None 才逐字段合并 · 必须数值非字符串 · 缺价不派生[DEC-133]) · "
            "**clear_prices**(list[str] · **DEC-173 新增**:把已失效的价**诚实置 None**。此前 None 的语义被「保持原值」"
            "占满,没有任何入参能清空一个数 —— 面对「估值锚被股价涨穿、确认价失去意义」时只剩硬凑数(违 DEC-133)或留着带病锚价两条烂路。与传值互斥:同一价既传值又列进 "
            "clear_prices → 拒)。 ⚠️ **四价序关硬闸(DEC-173)**:两类倒挂直接拒收 —— **确认≥目标**(买入触发挂在目标之上=一进场没空间)/ "
            "**甜点≥确认**(回调买点高于突破买点=口径颠倒)。`exit_price` **不参与**(其语义在 spec 与生产数据之间自相矛盾,拦它会误伤 35/39 只)。"
            "(`ignition_watch_materialize` 06:30 机械读四价物化观察腿,机械层照单执行不会觉得不对,人工抽查会漏)。"
            "**不自动排序**——倒挂通常是估值锚被涨穿,正解是走深研重定锚,或用 clear_prices 诚实置空。 行级 FOR UPDATE 锁 · C6 "
            "数值守卫(DEC-158)。 单价改幅 >15% 进 large_change_prices(执行卡标注 · 已由 reason 必填覆盖理由要求)。 🔴 "
            "**四价时点戳(`pending_work #468` · 2026-09-08)**:只要本次真给了价,`anchor_as_of` **自动刷成数据日**(≤ 庭日的最近交易日 · 夜链凌晨写 = 前一交易日 · 周日 = 周五 · 2026-10-27 起),显式 "
            "`target_stale` 同批落回 False。此前它不刷 ⇒ 一只票真重定完四价,时点戳仍是上一轮日期,龄过 14 天就**永久 stale**,而证据包段2 会给它打 "
            "🕗、同页写着「带 🕗 的票不得单以『已越 target』判 observe」⇒ **假 stale 堵掉一条合法判读路径**(研判场 09-07 终稿实测 000725)。"
            "要显式指定数据时点就传 `anchor_as_of='YYYY-MM-DD'`(只清价时它会被**忽略**并写进回执 `ignored`,不再拒收 · 2026-09-13;此前 ICR 清 301526 目标价时带戳被拒一次)。 `ignition_watch_materialize`(06:30 "
            "机械读)/ B2 幂等链零改造自动承接。 返回 {direction_key, code, updated_prices, "
            "changed(old/new/change_pct), large_change_prices, reason, updated}。错误返回 ToolError "
            "三字段(DEC-008)。"
        ),
    )
    def update_key_stock_prices(
        direction_key: str,
        code: str,
        reason: str,
        forward_sweet_price: float | None = None,
        breakout_confirm_price: float | None = None,
        target_price: float | None = None,
        exit_price: float | None = None,
        clear_prices: list[str] | None = None,
        anchor_as_of: str | None = None,
        below_price: bool | None = None,
    ) -> dict[str, Any]:
        from src.db import active_directions as ad_db

        try:
            result = ad_db.update_key_stock_prices(
                direction_key=direction_key,
                code=code,
                reason=reason,
                forward_sweet_price=forward_sweet_price,
                breakout_confirm_price=breakout_confirm_price,
                target_price=target_price,
                exit_price=exit_price,
                clear_prices=clear_prices,
                anchor_as_of=anchor_as_of,
                below_price=below_price,
            )
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="validate_update_key_stock_prices_input",
                root_cause=f"update_key_stock_prices 校验失败: {e}",
            ) from e
        except Exception as e:  # noqa: BLE001 · pool/psycopg 等 · L6 诚实抛错不静默
            raise MCPServerError(
                component="mcp/record-decision",
                operation="pg_update_key_stock_prices",
                root_cause=f"update key_stock prices 失败 · {type(e).__name__}: {e}",
            ) from e
        return result

    @server.tool(
        name="rule_sector_taxonomy",
        description=(
            "研判场裁「三套分类对照」(DEC-287 M-2 · W1-F · 2026-10-14):把证据包主线页「裁对照」块里一条待裁的同花顺板块锚"
            "(`anchor_code` = 881 / 884 行业 · 885 / 886 概念 的同花顺码)改成 ruled —— 给的列覆盖自动值、没给的保留:"
            "`sw_l2_code`(申万二级 · 优先)/ `sw_l1_code`(申万一级)/ `display_name`(方向图人话名 · 雷达 / 主线表 / 方向图从此印同一个名)/ "
            "`tdx_board_code`(通达信板块);`note` ≥6 字 = 裁的依据一句;`ruled_by` 默认 mainline_review。锚不在表 ⇒ 拒(先跑 17:20 自动一版);"
            "申万码在 `sw_industry_member` 查不到 ⇒ 拒。ruled 行自动重算不覆盖。读口:证据包主线页「裁对照」块 · `sector_taxonomy.display_name_map`。"
            " 🔴 **裁「不对照」= 传 `no_mapping=true`**(清空该锚的申万 / 通达信对照列 · 可同给 `display_name` · 与两个申万码参数互斥 · note 写为什么不对照):"
            "待裁行常带自动低重叠候选,只写 note 不给列 ⇒ 那个候选会被当成已裁的对照留下(2026-10-15 夜首用 3 锚裁不对照落不了库即此)。"
            " **申万不对照、通达信保留 = `no_mapping=true` + `tdx_board_code`(一笔写完 · 理由前缀「申万不对照」)**;"
            "同一锚 6 小时内再裁 ⇒ note 追加不覆盖(`#945`)。"
        ),
    )
    def rule_sector_taxonomy(
        anchor_code: str,
        note: str,
        sw_l2_code: str | None = None,
        sw_l1_code: str | None = None,
        display_name: str | None = None,
        tdx_board_code: str | None = None,
        ruled_by: str = "mainline_review",
        no_mapping: bool = False,
    ) -> dict[str, Any]:
        from src.db.sector_taxonomy import rule_mapping

        try:
            with psycopg.connect(_build_pg_conn_str()) as conn:
                out = rule_mapping(
                    conn,
                    str(anchor_code).strip(),
                    ruled_by=str(ruled_by or "mainline_review"),
                    note=str(note or ""),
                    sw_l2_code=sw_l2_code or None,
                    sw_l1_code=sw_l1_code or None,
                    display_name=display_name or None,
                    tdx_board_code=tdx_board_code or None,
                    no_mapping=bool(no_mapping),
                )
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="rule_sector_taxonomy",
                root_cause=str(e),
            ) from e
        return out

    @server.tool(
        name="set_holding_divergence",
        description=(
            "DEC-236 · **人机分歧态开 / 关**(2026-09-24用户拍板 A · XXXXXX 卖腿响 14 次零成交 · 仓位闸超限 Npp 无终态)。"
            "分歧态 = 「人不认同庭裁」这个状态在系统里的席位:`state='open'` ⇒ 本仓卖出侧 `record_trade_plan(origin='position_court')` "
            "拒收(`divergence_release` 才放行),分歧在 `query_pending_rulings` 的 `hm_divergence_open`(显形不响铃)与 "
            "`list_holding_theses.divergence` 可见,周会人机分歧记分卡念谁对。"
            " 谁调:裁决庭段 A「人机分歧」必答格三选一之「不接受」(先 `review_trade_plan(action='court_dispose', ruling='人机分歧 · …')` 收掉减仓预案 —— 预案这支笔只有 `ruling`,`ruling_kind` 属 `manage_trigger(court_ruling)`;再开分歧态);"
            "作战台在用户明说(略)时也可开。关:`state='closed'` + `release` ∈ `kill_hit` / `user_agreed`。"
            " 参数:code · state('open'|'closed')· reason(≥10 字 · open 时写「用户论点一句 + 庭为什么不接受」)· "
            "release(closed 时必填)· user_decision_id / court_decision_id(可选 · 指回两边的决策行 · 完整 uuid 或 ≥8 位前缀 · 写口核同票同账户与边〔庭侧 = 系统来源 · 人侧 =用户来源〕;"
            "不传 ⇒ 写口自动连该票最近一条夜庭决策 / 最近一条人侧决策,回执 `links` 说清连到了谁 · pending_work #881)· account_id(默认 main)。"
            " 前提:该票有 active `holding_thesis`(分歧挂在论点上)。open 已 open ⇒ noop;closed 未 open ⇒ noop。"
        ),
    )
    def set_holding_divergence(
        code: str,
        state: str,
        reason: str,
        release: str | None = None,
        user_decision_id: str | None = None,
        court_decision_id: str | None = None,
        account_id: str = "main",
    ) -> dict[str, Any]:
        from src.db.holding_divergence import close_divergence, open_divergence

        if state not in ("open", "closed"):
            raise MCPServerError(
                component="mcp/record-decision",
                operation="set_holding_divergence",
                root_cause=f"state 必须 'open' | 'closed' · 收到 {state!r}",
            )
        try:
            with psycopg.connect(_build_pg_conn_str()) as conn:
                if state == "open":
                    _court, _user, _link_notes = _resolve_divergence_links(
                        conn,
                        code=code,
                        account_id=account_id,
                        court_decision_id=court_decision_id,
                        user_decision_id=user_decision_id,
                    )
                    div = open_divergence(
                        conn,
                        code=code,
                        account_id=account_id,
                        reason=reason,
                        opened_by="mcp:set_holding_divergence",
                        user_decision_id=_user,
                        court_decision_id=_court,
                    )
                    if isinstance(div, dict) and div.get("noop"):
                        _link_notes = [
                            "分歧态本来就 open ⇒ 本次 noop,已有行的两条外键未改(要补请修数)"
                        ]
                    return {
                        "code": code,
                        "account_id": account_id,
                        "divergence": div,
                        "links": _link_notes,
                    }
                else:
                    div = close_divergence(
                        conn,
                        code=code,
                        account_id=account_id,
                        release=str(release or ""),
                        reason=reason,
                        closed_by="mcp:set_holding_divergence",
                    )
            return {"code": code, "account_id": account_id, "divergence": div}
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="set_holding_divergence",
                root_cause=str(e),
            ) from e
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="set_holding_divergence",
                root_cause=f"PG 写入失败 · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="upsert_holding_thesis",
        description=(
            "DEC-163 批 2 · 持仓论点状态机写入(holding_thesis 0095 · 裁决一次成庭)。"
            " 论点(thesis 一句话 + kill 条件清单)在 daily_council 下注单一次成庭时定好 · **成为持仓后**"
            "买入成交回报(record_execution)用下注单可证伪子句 seed(已有 active 论点一个字不动)· "
            "持仓法庭(daily_council 段 A)逐仓核 kill 条件:"
            "命中 → status='killed' + 出议案(evidence_tag 闸门14);无信号 → 维持不动本表;论点缺 ⇒ 当场补建最小纪律版。"
            " **不许核 kill 时现场新编论点/改写论点核心**(论点实质变更归 daily_council 下注单)。"
            " 🔧 **只改一条条款的几格(结算 one_shot → satisfied、作废 → void、补 / 换证据 note、改一条的触发价 /"
            " evidence_tag / 标错的 kind)⇒ 用 `update_holding_kill_condition`,不要整份回贴**"
            "(ISSUE-0902C:XXXXXX 共 13 条,整份回贴首次提交即因 payload 超长被拒 —— 结算一条的成本高到会被跳过)。"
            "本工具管:建论点 / 改 thesis 正文 / 新增条款 / 改写条款原文(文本变了 = 新条款)/ 论点整体 status / 保护位豁免。"
            " 参数:code(6位)· thesis_text(≥10 字论点)· kill_conditions(非空数组 · 每条"
            " {condition: '跌破20日线且缩量'[必填], metric/threshold/note[可选]} · 持仓法庭逐条可核)·"
            " 🔴 **DEC-212 §1.2 / DEC-210 E-2(2026-09-02用户拍板)· kill 条款只认三类**:"
            "① 价格结构(收盘 / MA20 / 保护位 / 破位)② 论点·公告·一致预期证伪(业务不落地 /"
            "立案调查 / 共识下修)③ 目标位兑现(到目标位该兑现)。**资金流不再是 kill 类别**,"
            "写「主力 5 日净流出」这类条款会被**写侧硬拒**(依据:全史 187 笔,资金流出类 37 笔"
            "与其余 150 笔 t5/t10/t20 差值全在 MDE 内,而其 t20 中位 +10.6;EOD 主力净流入与次日 ρ=0.0085)"
            "—— 改写成「收盘连续 2 日跌破 MA20」或「到 X 元兑现 50%」这类。·"
            " 🔴 **ISSUE-0823C2(2026-09-18)· 动态量条款写成比值表达 `metric_ref`**:「跌破当日筹码平均成本 /"
            " WAC 的 −15% / 20 日线」这类条款**别把动态量当天的值抄成静态阈值**(三周后它漂了阈值不跟 ·"
            " 300395「cost_50pct N」双读法 / XXXXXX「WAC N」),写成"
            " {condition:'收盘 ÷ 当日筹码平均成本 < 1.00', metric_ref:'close/weight_avg', direction:'below', threshold:1.0}"
            "(threshold = 无量纲比值 · 也接受长形式 metric_ref:'close/weight_avg < 1.0',op / 数自动翻成 direction / threshold)。"
            " 分母词表 = 每日真有读数的量:weight_avg / cost_5pct / cost_15pct / cost_50pct / cost_85pct / cost_95pct /"
            " his_low / his_high(筹码 · tushare cyq_perf `chip_cost_tushare_daily` · 2026-11-06 换源)·"
            " wac(本账户持仓成本 · 加减仓后自动跟)· ma5/10/20/30/60/120/250(原价均线);分子只认 close;"
            " vwap 不收(无日频落库列 · 拒收文案指到替代品)。"
            " 20:14 `kill_precheck` 逐日按当日分母求值(预核 `kill_ratio` 行 · 分母缺 ⇒ no_data 不报 clear);"
            " `kill_materialize` 对它**不物化价格腿**(分母每天变,腿没有固定价位)。"
            " 🔴 R5(2026-11-16):价格型向下 kill 的阈值 ≤ 服务日跌停价(最近收盘 × (1 − 板幅))⇒ 回执 `limit_down_hints` 点名"
            "(明天碰不到 · 最早后天 · kill 是多日线 ⇒ 照收不拒;要它明天就能离场就放到跌停价之上)。"
            " 回执 `frozen_dynamic_ref_hints` 点名仍按静态价写的动态量条款(只提醒不拒);同类存量以 `query_pending_rulings`"
            " 的 `kill_frozen_dynamic_ref` 行进庭必办队列,改写前每晚都在。·"
            " ⭐ **DEC-173 A6 · 一次性条款必须显式标 `kind:'one_shot'`**(08-04 组 ISSUE-E 治本):"
            "兑现纪律位/减仓目标/转轨证伪时点这类**做完就该归档**的条款,不标就默认 persistent,"
            "结果是办完了还被每天当待办念(XXXXXX 某股 kill②「站上 195 减仓」07-21 已在 211 执行完毕,"
            "08-04 又被报一次)。🔴 **待办 one_shot 必带 `due_date`(ISO 日期 · ISSUE-0902D · 2026-09-18 · 缺即拒收)**"
            "—— 到了那天没办的条款在读口里和「还没到那天」长得一模一样(XXXXXX one_shot E 躺了 5 个交易日);"
            "写不出日期的条款不是 one_shot,用 persistent。另两字段自动补:`status`(pending/satisfied/void · 默认 pending)、"
            "`satisfied_by`(结案的 decision_id)。**重写 thesis 时旧条款已打的勾按 `condition` 原文自动继承**"
            "(条款文本改了 = 新条款 = 重新 pending,这是对的)。"
            " ⭐ **已 satisfied / void 的旧条款不在本次清单里也原样保留**(续在末尾 · 回执 `carried_over_terminal` 点名)"
            "—— `list_holding_theses` 默认只返 pending,照它回贴时手上本来就没有终态条款的原文;"
            "旧论点 closed 后本次写 active/killed = 新一轮持仓,上一轮的终态条款不带入。"
            "作废 / 结算单条走 `update_holding_kill_condition`(须带 note);结算错了要重开,在本工具里给该条款显式带"
            " `status:'pending'` 并在 note 写明原因。"
            " account_id 默认 'main' · status ∈ active(默认)/killed(kill 命中)/closed(持仓已平)·"
            " source_decision_id(建立论点的下注单 UUID · 血缘)。"
            " active/killed 要求 code 是该账户 active 持仓(非持仓论点留在 decisions 下注单行)。"
            " 幂等 upsert(PK account_id+code)· 返回 {account_id, code, status, upserted, kill_conditions_n,"
            " carried_over_terminal}。"
            " ⭐ **0199(2026-08-31)· `guard_waived_reason`** —— `guard_breached_no_leg` 处置**②减仓 /"
            " ③显式认定不需保护**的机械终态。hard ratchet 下 `position_guard` 层永不重挂 ⇒ 只有处置①"
            "(重挂卖出侧下行腿)会自动消行,②③ 裁完仍每天照报并把 18:20 运维日报整卡拉 urgent"
            "(= 每天一张 urgent 卡说一件已经裁过的事)。传这个参数即落一条**带时刻**的豁免,队列据此消行。"
            " ⚠️ 理由 **≥10 字必写**(写清减到多少 / 认定不需保护的依据)—— 不写理由的豁免 ="
            "把「没人注意」伪装成「已裁决」。⚠️ **豁免只对本次击穿有效**:判据是"
            "`guard_waived_at >= 击穿时刻`,日后再次击穿旧豁免自动失效、必须重裁。"
            " ⚠️ **不传本参数 = 保留既有豁免不动**(每晚重写论点不会顺手续期,也不会抹掉)。"
            " 读侧:holdings-read 的 list_holding_theses(**传 `code` 只读一只 · 全文不被回执长度截断**)。"
            " 🔧 **只在正文末尾补一句(如 `thesis_direction_stale`「现属 <新方向键>」)⇒ 传 `thesis_append`**"
            "(≥10 字 · thesis_text 与 kill_conditions 可传空 · 条款 / 状态 / 豁免一个字不动 · 同句已在正文则不重复)"
            "—— 不必为一句话整份回贴(2026-10-09:庭读到的正文被回执截断,无法无损重写)。"
            " 🔧 **只落保护位豁免(处置②③)⇒ 只传 `guard_waived_reason`**(thesis_text / kill_conditions 留空 · 正文与条款"
            "一个字不动 · 也可与 `thesis_append` 同传 · `#896` 2026-10-13:分歧态 + 正文被截断时原本没有窄口)。"
            "错误返回 ToolError 三字段(DEC-008)。"
        ),
    )
    def upsert_holding_thesis(
        code: str,
        thesis_text: str = "",
        kill_conditions: list[dict[str, Any]] | None = None,
        account_id: str = "main",
        status: str = "active",
        source_decision_id: str | None = None,
        guard_waived_reason: str | None = None,
        thesis_append: str | None = None,
    ) -> dict[str, Any]:
        from src.db import holding_thesis as ht_db

        # #896(2026-10-13):只落豁免(正文与条款都没传)⇒ 窄口,不要求整份回贴;可与 thesis_append 同传
        _waiver_only = (
            guard_waived_reason is not None
            and not (thesis_text or "").strip()
            and not kill_conditions
        )
        if thesis_append is not None and str(thesis_append).strip():
            try:
                out = ht_db.append_thesis_note(
                    code=code, note=str(thesis_append), account_id=account_id
                )
                if guard_waived_reason is not None:
                    out = {
                        **out,
                        **ht_db.set_guard_waiver(
                            code=code, reason=str(guard_waived_reason), account_id=account_id
                        ),
                    }
                return out
            except ValueError as e:
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="append_thesis_note",
                    root_cause=f"upsert_holding_thesis(thesis_append) 校验失败: {e}",
                ) from e
        if _waiver_only:
            try:
                return ht_db.set_guard_waiver(
                    code=code, reason=str(guard_waived_reason), account_id=account_id
                )
            except ValueError as e:
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="set_guard_waiver",
                    root_cause=f"upsert_holding_thesis(只落豁免) 校验失败: {e}",
                ) from e
        try:
            out = ht_db.upsert_holding_thesis(
                code=code,
                thesis_text=thesis_text,
                kill_conditions=kill_conditions or [],
                account_id=account_id,
                status=status,
                source_decision_id=source_decision_id,
                guard_waived_reason=guard_waived_reason,
            )
            # R5(2026-11-16):价格型 kill ≤ 服务日跌停价 ⇒ 回执提示(多日线 · 不拒)· rule:plan.dead_line_above_limit_down
            hints = _kill_floor_hints_for(code, kill_conditions) if status == "active" else []
            return {**out, "limit_down_hints": hints} if hints else out
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="validate_holding_thesis_input",
                root_cause=f"upsert_holding_thesis 校验失败: {e}",
            ) from e
        except Exception as e:  # noqa: BLE001 · pool/psycopg 等 · L6 诚实抛错不静默
            raise MCPServerError(
                component="mcp/record-decision",
                operation="pg_upsert_holding_thesis",
                root_cause=f"upsert holding_thesis 失败 · {type(e).__name__}: {e}",
            ) from e

    # ISSUE-0902C(2026-09-18)· 单条 kill 条款窄写口 · 判据与病灶见 `src/db/holding_thesis.py` 同名节
    from src.db.holding_thesis import KILL_EVIDENCE_TAGS as _KILL_TAGS

    @server.tool(
        name="update_holding_kill_condition",
        description=(
            "🔧 **持仓论点单条 kill 条款的窄写口**(ISSUE-0902C · 2026-09-18):只改 `holding_thesis.kill_conditions`"
            " 里**一条**条款的几格 —— `status` / `note` / `threshold` / `evidence_tag` / `kind` / `satisfied_by` / `due_date`"
            " / `metric_ref` / `direction`;"
            "论点正文与其余条款一个字不动(行锁事务内由机器读-改-写,**你不必握全清单**)。"
            " **什么时候用本工具**:结算一次性条款(one_shot → satisfied)· 作废前提已消失的条款(→ void)·"
            " 补 / 换一条的证据 note · 改一条的触发价 / 离场证据类 / 标错的 kind。"
            " **什么时候用 `upsert_holding_thesis`**:建论点 / 改 thesis 正文 / 新增条款 / 改写条款原文(文本变了 = 新条款)/"
            " 论点整体 status(killed / closed)/ 保护位豁免。"
            " **定位** `condition_match`:条款 `condition` 的逐字全文,或**只属于那一条**的原文片段(如「one_shot C」「kill⑤」)·"
            " 依次试 逐字 → 子串 → 归一子串(全角半角 / 空白 / `**` 不计)· 某层命中 >1 条或三层都 0 条 ⇒ 拒收并列出现有条款"
            "(**不猜、不新建**)· 片段 ≥4 字 · satisfied / void 条款同样可定位(`list_holding_theses` 默认只返 pending,"
            "看全量传 `include_satisfied=true`)。**不接受下标**:读口默认视图是过滤后的列表,数出来的位置对不上库里的条款。"
            " **合法迁移**(其余一律拒收并写明 root_cause):pending → satisfied(**仅 kind='one_shot'**;持续型条款没有「办完」,"
            "若当初只是漏标,同一次调用带 kind='one_shot')· pending → void(任何 kind)—— **这两步都必须同时给 note ≥10 字**"
            "(结算结论 + 依据;终态条款默认不再出现在读口,note 是库里唯一的「为什么」)。**终态不回退、不互转**"
            "(satisfied / void 之间、回 pending 都拒;结算错了走 `upsert_holding_thesis` 在该条款上显式带 status:'pending'"
            " 并在 note 写明原因)· 终态条款只许改 note(≥10 字),或给还没有血缘的 satisfied 条款补 satisfied_by。"
            " `satisfied_by` = 结案那一笔的 decision_id(UUID · 须真实存在、同一只票、未作废;不知道就别传,允许为空)· 只跟 satisfied 一起给。"
            " `threshold`:价格型 metric(close_price / price 等)须是 >0 的数值,其余 metric 数值或文字皆可;"
            "价格条款的机械腿由 `kill_materialize` 下一班按库里条款重物化(本工具不直接改腿)。"
            f" `evidence_tag` ∈ {' / '.join(_KILL_TAGS)}。"
            " 仍是 pending 的资金流类条款(DEC-212 §1.2 已退出 kill 类别)拒改,只许 void。"
            " 🔴 **`due_date`(ISSUE-0902D · 2026-09-18)**:one_shot 条款的到期日(ISO 日期)—— 补日期(`query_pending_rulings` 的"
            " `one_shot_undated` 行)或改期(在 `reason` 里写为什么延);把条款改成 kind='one_shot' 时必须同时有 due_date;"
            "终态条款不改日期;不支持清空。到了日期没办的条款会以 `one_shot_overdue` 行进庭必办队列,处置 = 办掉(satisfied / void + note)或改期。"
            " 🔴 **`metric_ref` / `direction`(ISSUE-0823C2 · 2026-09-18)**:把冻结价条款改成**比值条款** ——"
            " `metric_ref='close/wac < 0.85'`(长形式 · op / 数翻成 direction / threshold)或 `metric_ref='close/weight_avg'` +"
            " `direction='below'` + `threshold=1.0`;分母词表见 `upsert_holding_thesis` 描述(筹码八列 · 持仓成本 · 原价均线);改完必须同时有"
            " 方向与 >0 的比值阈值,缺即拒;终态条款不改这两格。此后 20:14 预核以 `kill_ratio` 行按当日分母求值,`kill_materialize`"
            " 不再为它物化价格腿。用它消 `kill_frozen_dynamic_ref` 队列行。"
            " `reason` 必填 ≥10 字(本次改动一行依据 · 进回执与日志,不落库 —— 要留在条款上的写 note)·"
            " `account_id` 默认 'main' · 论点须是 active / killed(closed = 已归档,拒)。"
            " **幂等**:重放同一调用 ⇒ `noop=true`,不写库。"
            " 返回(**写后回读**:`after` 取自 UPDATE … RETURNING 的库内版本)"
            "{account_id, code, thesis_status, index, matched_by, condition, changed, noop, before, after,"
            " kill_conditions_total_n, pending_n, updated_at, reason, updated}。错误返回 ToolError 三字段(DEC-008)。"
        ),
    )
    def update_holding_kill_condition(
        code: str,
        condition_match: str,
        reason: str,
        status: str | None = None,
        note: str | None = None,
        threshold: float | str | None = None,
        evidence_tag: str | None = None,
        kind: str | None = None,
        satisfied_by: str | None = None,
        account_id: str = "main",
        due_date: str | None = None,
        metric_ref: str | None = None,
        direction: str | None = None,
    ) -> dict[str, Any]:
        from src.db import holding_thesis as ht_db

        try:
            out = ht_db.update_holding_kill_condition(
                code=code,
                condition_match=condition_match,
                reason=reason,
                account_id=account_id,
                status=status,
                note=note,
                threshold=threshold,
                evidence_tag=evidence_tag,
                kind=kind,
                satisfied_by=satisfied_by,
                due_date=due_date,
                metric_ref=metric_ref,
                direction=direction,
            )
            # R5(2026-11-16):改的这一条若是价格型 kill 且 ≤ 服务日跌停价 ⇒ 回执提示(多日线 · 不拒)
            after = out.get("after") if isinstance(out, dict) else None
            hints = (
                _kill_floor_hints_for(code, [after])
                if threshold is not None and isinstance(after, dict)
                else []
            )
            return {**out, "limit_down_hints": hints} if hints else out
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="validate_update_holding_kill_condition",
                root_cause=f"update_holding_kill_condition 拒收: {e}",
            ) from e
        except Exception as e:  # noqa: BLE001 · pool/psycopg/写后回读不一致 · L6 诚实抛错不静默
            raise MCPServerError(
                component="mcp/record-decision",
                operation="pg_update_holding_kill_condition",
                root_cause=f"update_holding_kill_condition 失败 · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="mark_fast_track",
        description=(
            "DEC-161 C3.2 · 研判场「建议进庭」的落库口(mainline_review 调):盘后新发现强制注入下一场裁决庭段2 深研名单(仍不允许当日买入侧 · 防冲动)。"
            " migration-free · 存进 candidate_pool.early_signals JSONB 键 fast_track_date(**|| 合并** · "
            "保留既有信号键)· code 不在池先建极简行(source='system')· 在池则唤醒 active + 刷 last_catalyst_at。 参数:code · "
            "fast_track_date(ISO 'YYYY-MM-DD' · 通常填次日交易日)· reason(必填 · 注入理由)。 读侧:daily_council 段2 "
            "Phase 0.55 走 list_candidate_pool(include_signals=True)读 early_signals.fast_track_date "
            "命中今日/次日的候选。 返回 {code, fast_track_date, marked}。错误返回 ToolError 三字段(DEC-008)。"
        ),
    )
    def mark_fast_track(
        code: str,
        fast_track_date: str,
        reason: str,
    ) -> dict[str, Any]:
        import datetime as _dt

        from src.db import candidate_pool as cp_db

        try:
            ftd = _dt.date.fromisoformat(fast_track_date)
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="validate_fast_track_input",
                root_cause=(
                    f"fast_track_date 必须 ISO date YYYY-MM-DD · 收到 {fast_track_date!r}: {e}"
                ),
            ) from e
        try:
            result = cp_db.mark_fast_track(code=code, fast_track_date=ftd, reason=reason)
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="validate_fast_track_input",
                root_cause=f"mark_fast_track 校验失败: {e}",
            ) from e
        except Exception as e:  # noqa: BLE001 · pool/psycopg 等 · L6 诚实抛错不静默
            raise MCPServerError(
                component="mcp/record-decision",
                operation="pg_mark_fast_track",
                root_cause=f"mark fast_track 失败 · {type(e).__name__}: {e}",
            ) from e
        return result

    @server.tool(
        name="record_execution",
        description=(
            "DEC-128 G1-lite · 成交回报(执行闭环 · 2026-06-12)· 🔴 DEC-332(2026-11-12 起):执行官指令过快核即由机器按行情记成交"
            "(`fill_source='auto'` · 同一条记账路径 `src/db/execution_book.book_execution`)⇒ 本工具只作**应急更正**与将来券商回报"
            "(`fill_source='user_report'` · 作战台不再日常调用)· 把成交事实回流学习闭环:"
            "① decisions.update_log append 执行条目(fill_price/quantity_pct/executed_at)+ "
            "actually_executed=TRUE ② holdings 同步(buy 类→建仓/加仓 · "
            "sell/clear→平仓 · trim/reduce→减仓)。"
            " 从此可算执行滑点(推荐价 vs 成交价)与执行率(账户 α = 推荐 α × 执行率 · 周日卡 G1 指标)。"
            " 参数:decision_id(必填 · 对应推荐决策的 UUID · query_decisions 可查)· "
            "fill_price(必填 · 真实成交价)· "
            "🔴 quantity_shares(**买入侧与减仓侧都必填 >0** · 真实成交股数 = 券商成交单上的数 · "
            "买入 → 写 holdings.quantity_shares[PLAN 1.7/DEC-210];卖出/减仓 → 按它结算 cash / 账本 / 流水,"
            "股数 ≥ 持股即清仓;sell/clear 可不传 = 全部持股)· "
            "quantity_pct(可选 · **只作核对,不参与卖出侧结算** · 口径 = 占**现持仓**的比例 0-1,"
            "不是组合权重差 —— 2026-09-16 XXXXXX 按权重差填 N 被结算成 N 股,真实 N 股;"
            "减仓侧缺 quantity_shares 一律拒收并把两种口径各折成股数印出 · 买入侧仍 = 账户权益占比,"
            "**买入只报股数即可**:不传时按 股数 × 成交价 ÷ 成交前权益 由机器折算,折不出就拒收回滚,"
            "不会落「决策已执行而持仓没建」的半状态 · 2026-10-09 XXXXXX 实证)· "
            "executed_at(可选 ISO 时间 · 缺省 now)· note(可选)。"
            " 仅 stocks domain · 不做 T+1 拦截(已发生事实的记录 · 非建议)。"
            " 录错 → void_execution 冲正后**同一 decision_id 直接重报**(voided 的执行条目不算已回报)。"
            " 🔴 落库时已标 `actually_executed=true` 的决策(如用户自主成交的成交事实行"
            " `decision_class='execution'`)落库那一刻已入持仓 / 现金 / 出场腿,**不要再对它调本工具**"
            "(再调只回 `already_booked_at_record`,不改账 · 2026-10-16)。"
            " 返回 {decision_id, status, holdings_synced, slippage_pct, fill_shares, shares_before, "
            "shares_after, reduce_fraction[, advisories]} —— 卖出侧回执必核 shares_after 与券商一致。"
            "错误 ToolError 三字段(DEC-008)。"
        ),
    )
    def record_execution(
        decision_id: str,
        fill_price: float,
        quantity_pct: float | None = None,
        quantity_shares: int | None = None,  # DEC-132 C2c · 真实成交股数(可选)
        executed_at: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        # 🔴 DEC-332 §5.1(2026-11-11):记账核心抽到 `src/db/execution_book.py`(本工具 · 即时成交 · 挂单扫 `desk_auto_fill`
        #    共用一条记账路径 · 行为不变)· 本工具 = 应急更正 / 将来券商回报(`fill_source='user_report'`)
        from src.db import execution_book as _eb

        try:
            _eb.validate_fill_input(fill_price, quantity_pct)
        except _eb.ExecutionBookError as e:
            raise MCPServerError(
                component="mcp/record-decision", operation=e.operation, root_cause=e.root_cause
            ) from e
        try:
            with psycopg.connect(_build_pg_conn_str()) as conn:
                booked = _eb.book_execution(
                    conn,
                    decision_id=decision_id,
                    fill_price=fill_price,
                    quantity_pct=quantity_pct,
                    quantity_shares=quantity_shares,
                    executed_at=executed_at,
                    note=note,
                    fill_source=_eb.FILL_SOURCE_REPORT,
                )
                if not booked.get("booked"):
                    return dict(booked.get("out") or {})
                conn.commit()
        except _eb.ExecutionBookError as e:
            raise MCPServerError(
                component="mcp/record-decision", operation=e.operation, root_cause=e.root_cause
            ) from e
        except MCPServerError:
            raise
        except SecretMissingError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="pg_connect",
                root_cause=f"PG keyring 凭据缺失 · {type(e).__name__}: {e}",
            ) from e
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_execution",
                root_cause=f"PG 执行回报失败 · {type(e).__name__}: {e}",
            ) from e
        except Exception as e:  # noqa: BLE001 · 2026-07-19 NEW-4 · 程序性异常尾兜(DEC-008 三字段)
            # _upsert_raw ValueError / float(dec_qty) ValueError 等逃逸 → 框架裸串不可读 ·
            # with 上下文已净回滚无中间态 · 本层纯诊断(范本=record_active_direction 等四工具尾兜)。
            logger.warning(f"record_execution_internal_error · {type(e).__name__}: {e}")
            raise MCPServerError(
                component="mcp/record-decision",
                operation="internal_error",
                root_cause=f"内部程序异常(执行回报未落库 · 已回滚)· {type(e).__name__}: {e}",
            ) from e
        finally:
            flush_cash_alarms()  # 事务结束(提交 / 回滚)之后再发现金流水 P0(评审 #9)
        # 提交之后:预案连线(DEC-171 批2④ / 批2 A-2)+ 持仓论点 seed(DEC-218 D0 步 10)+ 回执 —— 见 `execution_book.finish_execution`
        return _eb.finish_execution(booked)

    # ────────────────────────────────────────────────────────────
    # DEC-132 Phase 2 C4 · capital-aware 本金账本写工具(Cowork LLM 在 eod_log 调)
    # ────────────────────────────────────────────────────────────

    # 🔴 `record_t_grant`(v6 做T 授权令写口 · t_grant_daily)随 DEC-218 D5 做T 换代删除(2026-09-04)。

    @server.tool(
        name="record_capital_flow",
        description=(
            "DEC-132 · 记录一笔本金存取(capital_flows 账本)+ 同步 accounts.cash。"
            "用户在 eod_log 回报『转入/转出 X 元本金』时调(本金存取 ≠ 买卖 ≠ 盈亏)。"
            " amount>0=存入本金 · amount<0=取出(元)· 同步 accounts.cash += amount(原 NULL→激活 capital-aware 派生)。"
            " ⚠️ 本金流绝不算成收益:NAV 单位净值法把本金存取剔除出收益(DEC-132 §4.1)。"
            " 参数:amount(必填 · 正负元 · 小数)· account_id(可选 · 默认 'main' 主账户 · 真实账户名)· "
            "flow_date(可选 · ISO 日期 'YYYY-MM-DD' · 缺省北京今日)· note(可选 ·用户原话摘要)· "
            "allow_duplicate(可选 · 默认 False · 同账户+同日+同额疑重复登记会拦并报已存在 flow_id · "
            "确认是另一笔独立存取才传 True · DEC-157 治 6/30 误判致重复登记 100 万)。"
            " account_id 须已在 accounts 表(FK · 未知账户报错)。返回 {flow_id, account_id, amount, new_cash}。"
        ),
    )
    def record_capital_flow(
        amount: float,
        account_id: str = "main",
        flow_date: str | None = None,
        note: str | None = None,
        allow_duplicate: bool = False,
    ) -> dict[str, Any]:
        from datetime import date as _date

        from src.core.time_utils import today_cn as _today_cn
        from src.db.accounts import _record_capital_flow_raw, _to_money

        fd = _date.fromisoformat(flow_date) if flow_date else _today_cn()
        amt = _to_money(amount)
        try:
            with psycopg.connect(_build_pg_conn_str()) as conn:
                # DEC-157(P1-5 幂等)· 同账户+同日+同额已存在 → 疑重复(治 6/30 误判致重复登记 flow_id 3)
                if not allow_duplicate:
                    with conn.cursor() as _dcur:
                        _dcur.execute(
                            "SELECT flow_id FROM capital_flows "
                            "WHERE account_id=%s AND flow_date=%s AND amount=%s LIMIT 1",
                            (account_id, fd, amt),
                        )
                        _dup = _dcur.fetchone()
                    if _dup is not None:
                        _dup_id = _dup["flow_id"] if isinstance(_dup, dict) else _dup[0]
                        raise MCPServerError(
                            component="mcp/record-decision",
                            operation="record_capital_flow_duplicate_guard",
                            root_cause=(
                                f"疑重复本金流 · 已存在 flow_id={_dup_id}(账户 {account_id} · 日期 {fd} · "
                                f"金额 {amt} 完全相同)· 若确认是另一笔独立本金存取,重调传 allow_duplicate=True · "
                                f"DEC-157 幂等守卫(治 6/30 诊断误判致重复登记 100 万 flow_id 3)"
                            ),
                        )
                flow_id = _record_capital_flow_raw(
                    conn,
                    account_id=account_id,
                    flow_date=fd,
                    amount=amt,
                    note=note,
                )
                with conn.cursor() as cur:
                    cur.execute("SELECT cash FROM accounts WHERE account_id = %s", (account_id,))
                    crow = cur.fetchone()
                conn.commit()
        except SecretMissingError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="pg_connect",
                root_cause=f"PG keyring 凭据缺失 · {type(e).__name__}: {e}",
            ) from e
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_capital_flow",
                root_cause=(
                    f"本金流记录失败(account_id={account_id} 须在 accounts 表)· "
                    f"{type(e).__name__}: {e}"
                ),
            ) from e
        new_cash = float(crow[0]) if crow and crow[0] is not None else None
        logger.info(f"record_capital_flow · {account_id} amount={amount} new_cash={new_cash}")
        return {
            "flow_id": flow_id,
            "account_id": account_id,
            "amount": float(amount),
            "new_cash": new_cash,
        }

    @server.tool(
        name="set_account_cash",
        description=(
            "DEC-132 · EOD 对账设账户可用现金(权威快照 · 绝对值覆盖)。"
            "用户在 eod_log 回报『当前券商可用资金 X 元』时调 —— 校正盘中买卖未自动扣现金的滞后"
            "(系统不在每笔下单扣现金 · 靠此对账从券商真值校准 · 同持仓 reconcile)。"
            " 占比派生分母 = 此 cash + Σ持仓市值;cash 设值后该账户进 capital-aware 派生态。"
            " 参数:cash(必填 · 元 · 当前真实可用现金)· account_id(可选 · 默认 'main')。返回 {account_id, cash}。"
        ),
    )
    def set_account_cash(cash: float, account_id: str = "main") -> dict[str, Any]:
        # DEC-158 E3④ · 走带审计路径(cash_ledger true_up 行 · 旧值→新值可审计)
        from src.db.accounts import _to_money, set_account_cash_with_audit_raw

        try:
            with psycopg.connect(_build_pg_conn_str()) as conn:
                set_account_cash_with_audit_raw(conn, account_id=account_id, cash=_to_money(cash))
                conn.commit()
        except SecretMissingError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="pg_connect",
                root_cause=f"PG keyring 凭据缺失 · {type(e).__name__}: {e}",
            ) from e
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="set_account_cash",
                root_cause=f"对账设现金失败(account_id={account_id})· {type(e).__name__}: {e}",
            ) from e
        logger.info(f"set_account_cash · {account_id} cash={cash}")
        return {"account_id": account_id, "cash": float(cash)}

    @server.tool(
        name="void_execution",
        description=(
            "DEC-158 E1 · 错误成交冲正(三账本可逆 · 写错即永久治本)。"
            " 用途:成交记录错了(机器按指令记的成交或手工回报 · 错价/错量/方向填反/重复 ·用户确认后)→ 单事务冲正:"
            " ①冲正前 JSON 存档 logs/void_archive/ ②decisions 标 voided(不删行 · 台账诚实)"
            " ③holdings 回滚(buy→purge 内核 · WAC 只取能精确的口径,判不出保持现值 / sell→重开持仓 / "
            "reduce→**精确逆运算**:股数加回 · 成本不动 · 已实现盈亏与回笼资金按 entry 回退 · 不标 gap;"
            "其后有建仓或 entry 无股数则诚实拒绝走人工)④cash_ledger 反向回补 accounts.cash"
            "(原成交行改挂 voided: 标签 · 释放 decision_id 唯一键)⑤commit 后二次验证。"
            " 闸门:仅 actually_executed=True 可冲 · reason ≥20 字 · 已 voided 拒重复。"
            " 冲正后正确数据用 record_execution **同一 decision_id 直接重报**(voided 的执行条目不算已回报 · "
            "2026-09-16 起);另开决策的用 record_decision。"
            " 何时用 true-up 而非冲正:非某笔错录而是累积费用漂移 → set_account_cash。"
            " 参数:decision_id(uuid)· reason(≥20 字冲正原因)。错误返回 ToolError 三字段。"
        ),
    )
    def void_execution(decision_id: str, reason: str) -> dict[str, Any]:
        try:
            return void_execution_impl(decision_id, reason)
        except MCPServerError:
            raise
        except SecretMissingError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="pg_connect",
                root_cause=f"PG keyring 凭据缺失 · {type(e).__name__}: {e}",
            ) from e
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="void_execution",
                root_cause=f"冲正事务失败(已回滚 · 账本未动)· {type(e).__name__}: {e}",
            ) from e

    # ────────────────────────────────────────────────────────────
    # DEC-158 B3 · 触发器台账管理工具(evening 撤防 / 周度对账改价改期 / fired 处置)
    # ────────────────────────────────────────────────────────────

    @server.tool(
        name="manage_trigger",
        description=(
            "DEC-158 · 触发器台账管理(trigger_ledger 状态机 + candidate_pool 镜像同步)。 4 操作:disarm(撤防 活腿→disarmed "
            "· 哨兵 / 庭的『撤防』从文字声明变真落库)/ update_price(活腿改触发价)/ update_expiry(活腿改到期日)/ "
            "⭐update_position_pct(v6-C 0820-①:活腿补/改 suggested_position_pct[传 new_value · 0-1 小数] · 被 "
            "B2 降级的腿字段补齐 ∧ executable cap 内 ⇒ **自动升回 executable**[降级对偶通道 · 原生 advisory 腿不升,升级走裁决庭重挂];"
            "治「卖出保护腿缺一字段永久降级 = 持仓无 executable 保护」)/ dispose(fired 行登记处置 · "
            "disposed_at+disposed_action · B4 fired 必处置硬闸的销账动作)/ ⭐ **court_ruling(DEC-173 · 人裁终态 · 写 "
            "court_ruling+court_ruling_at)**。 ⭐ 活腿 = armed **或 pending_arm**(v6-C "
            "0824E/0818F:裁决庭当晚落的腿是 pending_arm,发现参数要改必须当晚可自愈,不许等哨兵代改;终态行仍不可篡改)。 ⚠️ court_ruling 治 "
            "ISSUE-21:15:25 `eod_sweep` 会**抢先**把 fired 腿写成 `disposed_action='eod_sweep:not_executed'`"
            ",等当晚裁决庭要写「为什么不重新挂 / 改挂哪里 / 为何销账」时**没有字段可落** —— 只能覆写机械章(丢失「机器当时怎么判的」) 或干脆不写(违「决议必达终态」)。"
            "故人裁与机械章**正交并存两列**,互不覆盖: `disposed_action` 永远是机器写的那句,`court_ruling` 永远是人裁的那句。 "
            "court_ruling **对任何 status 的行都合法**(armed/fired/expired/disarmed/replaced 都可能需要人裁归档)。 "
            "参数:trigger_id(必填 · 走 list_trigger_ledger 拿)· operation(6 值之一)· reason(必填 ≥20 字 · "
            "撤防/改价/处置理由要可审计 · 太短拒收)· new_value(update_price 必填 · 数字触发价)· new_expiry(update_expiry 必填 "
            "· 'YYYY-MM-DD')· 🔴 **止损盘中只收紧**(交易日 09:15 ~ 15:00 · 持仓的卖出侧保护腿):撤腿 / 线下调 / 到期缩到今天或更早 / "
            "卖出比例调小 / 人裁撤防 一律拒;**唯一的口 = `user_insist={user_words:用户原话, desk_view: 你的建议(带读数)}`**,"
            "只给「用户明确坚持」用(三步法走完 · 校验同指令的 user_insist)—— 执行官自己的判断不许用它放松;带了 ⇒ 照办、留痕进这条腿、"
            "回执带「撤 / 放松后本仓下方还剩什么」· ⭐ **ruling_kind(court_ruling 必填 · 四选一)**:`rearm_same`(①按原腿重新武装)/ "
            "`rearm_changed`(②价格已走高改突破腿·竞价腿追入)/ `dispose`(③销账终态,不重挂)/ `hold_as_is`(④按原腿语义维持不动、不产生新腿 "
            "—— 如 advisory 信息腿)。 🔴 **`dispose` 对 armed / pending_arm 活腿会同时 disarm**(#622 · 2026-09-17):"
            "人裁章落下的同一事务里腿转 disarmed,单名下无活腿即随之终态(`settle_plan_if_legs_dead`)—— 不必再调一次 "
            "`disarm`,也不许只写 court_ruling 而让腿继续挂着。 🔴 **它不取代 reason,reason 仍必须是人话**;ruling_kind 只是让「裁完落地了没有」 变成机械可判:裁 "
            "`rearm_*` 之后若该票始终没有活腿,`court_rearm_unfilled` 会把它 拉进必办队列(AUDIT-2026-08-31 A-16 · 实证 "
            "601899 `#1586` 裁了重挂而全天无腿承接, 只有盘前卡靠人读出来)。**答不出选哪个 = 还没想清楚要不要重挂,不许硬填。** "
            "状态机:活腿(armed/pending_arm)才可 disarm/update · fired 才可 dispose · 其余迁移拒绝(报当前 status)。 "
            "fired 历史永久留存(dispose 不改 status 只记处置)。返回 {trigger_id, operation, code, status}。"
        ),
    )
    def manage_trigger(
        trigger_id: int,
        operation: str,
        reason: str,
        new_value: float | None = None,
        new_expiry: str | None = None,
        ruling_kind: str | None = None,
        user_insist: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        from psycopg.rows import dict_row

        from src.db import trigger_ledger as tl_db

        valid_ops = (
            "disarm",
            "update_price",
            "update_expiry",
            "update_position_pct",  # v6-C 0820-①:活腿补仓位字段 · 齐则自动升回 executable
            "dispose",
            "court_ruling",
        )
        if operation not in valid_ops:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="manage_trigger",
                root_cause=f"operation 必须 in {valid_ops} · got {operation!r}",
            )
        reason_clean = (reason or "").strip()
        if len(reason_clean) < 20:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="manage_trigger",
                root_cause=(
                    f"reason ≥20 字必填(当前 {len(reason_clean)} 字)· 撤防/改价/处置"
                    "是执行链动作 · 理由进台账供周度对账与学习闭环审计(DEC-158 B3)"
                ),
            )
        # ⭐ A-16(migration 0200)· court_ruling 必带 ruling_kind ——
        #   它是 `court_rearm_unfilled` 判据的唯一输入。**做成必填而不是可选**,理由:
        #   可选 = 庭不传 = 判据永远读到 NULL = 检查器结构上恒不响
        #   （= 铁律 38⑤「有守卫 ≠ 被守住」的假绿形态,比没有这道检查更坏)。
        from src.db.trigger_ledger import COURT_RULING_KINDS as _RULING_KINDS

        if operation == "court_ruling":
            if not ruling_kind:
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="manage_trigger",
                    root_cause=(
                        f"court_ruling 需 ruling_kind ∈ {_RULING_KINDS} · "
                        "rearm_same=①按原腿重新武装 / rearm_changed=②改突破腿·竞价腿追入 / "
                        "dispose=③销账终态 / hold_as_is=④维持不动不产生新腿。"
                        "它决定「裁完之后机器该不该等到一条新腿」—— 答不出选哪个 = "
                        "还没想清楚要不要重挂,不许硬填(AUDIT-2026-08-31 A-16)"
                    ),
                )
            if ruling_kind not in _RULING_KINDS:
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="manage_trigger",
                    root_cause=f"ruling_kind 必须 in {_RULING_KINDS} · got {ruling_kind!r}",
                )
        elif ruling_kind:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="manage_trigger",
                root_cause=(
                    f"ruling_kind 只对 court_ruling 合法 · 当前 operation={operation!r} · "
                    "传了它说明这次动作的意图与 operation 不一致,先确认要做哪件事"
                ),
            )
        if operation == "update_price" and new_value is None:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="manage_trigger",
                root_cause="update_price 需 new_value(数字触发价)",
            )
        if operation == "update_expiry" and not new_expiry:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="manage_trigger",
                root_cause="update_expiry 需 new_expiry('YYYY-MM-DD')",
            )
        if operation == "update_position_pct" and new_value is None:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="manage_trigger",
                root_cause="update_position_pct 需 new_value(0-1 小数 suggested_position_pct)",
            )
        try:
            with psycopg.connect(_build_pg_conn_str(), row_factory=dict_row) as conn:
                with conn.execute(
                    "SELECT code, status FROM trigger_ledger WHERE trigger_id = %s",
                    (trigger_id,),
                ) as cur:
                    row = cur.fetchone()
                if row is None:
                    raise MCPServerError(
                        component="mcp/record-decision",
                        operation="manage_trigger",
                        root_cause=(
                            f"trigger_id={trigger_id} 不存在 · 走 list_trigger_ledger 拿真实 id"
                        ),
                    )
                cur_status = str(row["status"])
                # 🔴 集成评审 I-6:交易日盘中放松持仓保护腿(撤 / 下调 / 缩到期 / 人裁撤防)⇒ 拒并指路夜里持仓法庭
                _loosen_op = (
                    "court_dispose"
                    if (operation == "court_ruling" and ruling_kind == "dispose")
                    else operation
                )
                _loosen = tl_db.intraday_loosen_problem(
                    conn,
                    trigger_id=trigger_id,
                    operation=_loosen_op,
                    now=now_cn(),
                    new_value=new_value,
                    new_expiry=new_expiry,
                )
                _user_loosen: dict[str, str] | None = None
                if _loosen:
                    if not user_insist:
                        raise MCPServerError(
                            component="mcp/record-decision",
                            operation="manage_trigger",
                            root_cause=_loosen,
                        )
                    # 🔴 回修七:用户明确坚持 ⇒ 照办(三步法走完 · 校验与指令的 user_insist 同一套)· 放松留痕进这条腿
                    from src.db.desk_act import DeskActError, user_insist_readings

                    try:
                        _user_loosen = user_insist_readings(user_insist)
                    except DeskActError as e:
                        raise MCPServerError(
                            component="mcp/record-decision",
                            operation="manage_trigger",
                            root_cause=f"user_insist 不全:{e}",
                        ) from e
                if operation == "court_ruling":
                    # ⚠️ DEC-173 ISSUE-21 · 人裁终态与机械章正交并存(不覆写 disposed_action)·
                    # 任何 status 都合法:机器已自动销账的行,人裁更要留下「为什么不重挂」。
                    # ⭐ A-16(0200):同时落 ruling_kind —— 散文归 reason,分类归本列,
                    #    `court_rearm_unfilled` 判据只读本列,零文本解析。
                    with conn.execute(
                        "UPDATE trigger_ledger SET court_ruling = %s, court_ruling_at = now(), "
                        "court_ruling_kind = %s WHERE trigger_id = %s RETURNING trigger_id",
                        (reason_clean, ruling_kind, trigger_id),
                    ) as rcur:
                        ok = rcur.fetchone() is not None
                    # 🔴 `#622`(2026-09-17)· **人裁 dispose 对活腿必须同时撤防**。
                    #   09-13 段 C 对 002636 两腿只写了 court_ruling(dispose),腿仍 armed、单仍 armed
                    #   ⇒ 次日 `dead_leg_live_plan` / 哨兵再 veto 一次才补上状态。人裁章与机械章正交并存
                    #   不等于「裁了不动状态」:dispose 的语义就是终态,活腿留着挂 = 决议停在文字上
                    #   (DEC-171「决议必达终态」)。撤防走 `tl_db.disarm`(腿→单联动随之)。
                    if ok and ruling_kind == "dispose" and cur_status in ("armed", "pending_arm"):
                        tl_db.disarm(conn, trigger_id=trigger_id, reason=reason_clean)
                elif operation == "disarm":
                    ok = tl_db.disarm(conn, trigger_id=trigger_id, reason=reason_clean)
                elif operation == "dispose":
                    ok = tl_db.mark_disposed(
                        conn, trigger_id=trigger_id, disposed_action=reason_clean
                    )
                elif operation == "update_position_pct":
                    # v6-C 0820-①:补字段 + 条件升回(降级腿字段齐 ∧ cap 内)· 详 tl_db 函数 docstring
                    # new_value 非 None 已由上方前置校验保证(mypy 窄化用断言)
                    assert new_value is not None
                    _res = tl_db.update_position_pct(
                        conn,
                        trigger_id=trigger_id,
                        new_pct=float(new_value),  # 复用 new_value 入参位(0-1 小数)
                        reason=reason_clean,
                    )
                    ok = _res.get("action") == "position_pct_updated"
                else:
                    ok = tl_db.update_armed_field(
                        conn,
                        trigger_id=trigger_id,
                        reason=reason_clean,
                        new_value=new_value if operation == "update_price" else None,
                        new_expiry=new_expiry if operation == "update_expiry" else None,
                    )
                if not ok:
                    need = (
                        "fired(且未处置)"
                        if operation == "dispose"
                        else ("存在的行" if operation == "court_ruling" else "armed")
                    )
                    raise MCPServerError(
                        component="mcp/record-decision",
                        operation="manage_trigger",
                        root_cause=(
                            f"非法状态迁移 · trigger_id={trigger_id} 当前 status="
                            f"{cur_status!r} · {operation} 仅对 {need} 行合法"
                            "(fired/expired/disarmed/replaced 历史不可篡改)"
                        ),
                    )
                _remain: str | None = None
                if _user_loosen is not None:
                    _what = (
                        "撤"
                        if _loosen_op in ("disarm", "court_dispose")
                        else (
                            f"新线 {new_value}"
                            if operation == "update_price"
                            else (
                                f"卖出比例 → {new_value}"
                                if operation == "update_position_pct"
                                else f"到期 → {new_expiry}"
                            )
                        )
                    )
                    tl_db.note_user_loosen(
                        conn,
                        trigger_id=trigger_id,
                        what=_what,
                        readings=_user_loosen,
                        now=now_cn(),
                    )
                    _remain = tl_db.remaining_protection_text(conn, str(row["code"]))
                with conn.execute(
                    "SELECT code, status FROM trigger_ledger WHERE trigger_id = %s",
                    (trigger_id,),
                ) as cur2:
                    after = cur2.fetchone()
                conn.commit()
        except SecretMissingError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="pg_connect",
                root_cause=f"PG keyring 凭据缺失 · {type(e).__name__}: {e}",
            ) from e
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="manage_trigger",
                root_cause=f"台账操作失败 · {type(e).__name__}: {e}",
            ) from e
        assert after is not None
        if operation == "dispose":
            # DEC-158 B4 · 处置后立即刷新 fired 快照(postflight 文件桥不误伤已处置)
            tl_db.export_fired_undisposed_snapshot()
        logger.info(f"manage_trigger · id={trigger_id} op={operation} status={after['status']}")
        out = {
            "trigger_id": trigger_id,
            "operation": operation,
            "code": str(after["code"]),
            "status": str(after["status"]),
        }
        if _remain is not None:
            out["user_insist"] = _user_loosen
            out["remaining_protection"] = _remain
        return out

    # 🔴 档案工具族(enqueue/claim/fail/record_dossier · `dossier_tools.py`)已随 DEC-218 D2
    #   档案家族退役整体删除(2026-09-04 · 6-C);`dossier_queue` / `coverage_dossier` 冻结(§4.6)。

    @server.tool(
        name="consume_event_inbox",
        description=(
            "DEC-172 · 盘中机械事件信箱消化标记(event_inbox 0108 · 与 holdings-read 的"
            " query_event_inbox 配对)。**endgame_plan 14:00 硬职责**:逐条裁定后调本工具标记;"
            "daily_council 段0 接 14:00 后的新事件同理。"
            "参数:event_ids(整数列表 · 来自 query_event_inbox 的 event_id)/ consumed_by"
            "(消化方任务名:endgame_plan / endgame_plan_am / daily_council / overnight_sentinel / user_adhoc)/ disposition"
            "(可选 · 一句话裁定摘要,写入 payload.disposition 供复盘追溯)。"
            "已被别人消化的行不覆盖(返 skipped 清单)· 返 {consumed_n, consumed_ids, skipped}。"
            "🔴 `consumed_by='user_adhoc'`(作战台)**只批注不消化**:disposition 写进 payload.adhoc_note,"
            "事件仍留在作战台两场 / 庭的强制消化面并随行印出批注(返 annotated_n / annotated_ids · consumed_n=0)——"
            "2026-10-04 盘点:原先作战台一留痕,事件就从下午场必看列表里消失,快核结论进不去还把原事件带走。"
            "⚠️ 跳过消化 = 22 小时盲区复发 = 失职(spec 硬纪律)。"
        ),
    )
    def consume_event_inbox(
        event_ids: list[int],
        consumed_by: str,
        disposition: str | None = None,
    ) -> dict[str, Any]:
        if not event_ids:
            return {"consumed_n": 0, "consumed_ids": [], "skipped": []}
        # pending_work #447(am 槽 2026-09-07 三次被拒):两槽各自记名,复盘才分得开「哪槽消化了什么」
        allowed = {
            "endgame_plan",
            "endgame_plan_am",
            "daily_council",
            "overnight_sentinel",
            "user_adhoc",
        }
        from src.fetch.event_sentinel import EVENT_INBOX_EXPIRE_TD, EXPIRED_CONSUMER

        if consumed_by == EXPIRED_CONSUMER:
            # 台账 #1332 · 派工单 D 组 D9:过期终态只由机器清扫写(event_sentinel 每天第一拍 · 超过 N 个交易日无人消化)
            raise MCPServerError(
                component="mcp/record-decision",
                operation="consume_event_inbox",
                root_cause=(
                    f"consumed_by='{EXPIRED_CONSUMER}' 只由机器清扫写(超过 {EVENT_INBOX_EXPIRE_TD} 个交易日无人消化的行 · "
                    "event_sentinel 每天第一拍)· 你消化写自己的任务名"
                ),
            )
        if consumed_by not in allowed:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="consume_event_inbox",
                root_cause=f"consumed_by={consumed_by!r} 不在消化方白名单 {sorted(allowed)}",
            )
        ids = [int(i) for i in event_ids]
        # ⚠️ 2026-10-04(#809 盘点 ②)· 作战台是对话面不是消化方:它若真「消化」,事件就从 pm 槽 / 庭的
        #    强制消化面(只取 consumed_at IS NULL)里消失 ⇒ 快核结论进不去还把原事件带走。
        #    ⇒ user_adhoc 只批注(payload.adhoc_note · 追加不覆盖),消化仍归两槽 / 庭。
        if consumed_by == "user_adhoc":
            if not disposition:
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="consume_event_inbox",
                    root_cause="user_adhoc 只批注不消化 ⇒ disposition(批注内容)必填",
                )
            try:
                with psycopg.connect(_build_pg_conn_str()) as conn, conn.cursor() as cur:
                    cur.execute(
                        "UPDATE event_inbox SET payload = COALESCE(payload,'{}'::jsonb) || "
                        "jsonb_build_object('adhoc_note', concat_ws(' ‖ ', "
                        "NULLIF(payload->>'adhoc_note', ''), %s::text), "
                        "'adhoc_at', to_char(now() AT TIME ZONE 'Asia/Shanghai', 'HH24:MI')) "
                        "WHERE event_id = ANY(%s) AND consumed_by IS NULL RETURNING event_id",
                        (disposition[:300], ids),
                    )
                    done = [int(r[0]) for r in cur.fetchall()]
                    conn.commit()
            except psycopg.Error as e:
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="consume_event_inbox",
                    root_cause=f"PG 批注失败 · {type(e).__name__}: {e}",
                ) from e
            return {
                "consumed_n": 0,
                "consumed_ids": [],
                "annotated_n": len(done),
                "annotated_ids": done,
                "skipped": sorted(set(ids) - set(done)),
                "note": "作战台只批注不消化:事件仍在执行官(作战台两场)/ 庭的强制消化面,批注随行印出",
            }
        try:
            with psycopg.connect(_build_pg_conn_str()) as conn, conn.cursor() as cur:
                if disposition:
                    cur.execute(
                        "UPDATE event_inbox SET consumed_by=%s, consumed_at=now(), "
                        "payload = COALESCE(payload,'{}'::jsonb) || jsonb_build_object("
                        "'disposition', %s::text, 'disposed_by', %s::text) "
                        "WHERE event_id = ANY(%s) AND consumed_by IS NULL RETURNING event_id",
                        (consumed_by, disposition[:500], consumed_by, ids),
                    )
                else:
                    cur.execute(
                        "UPDATE event_inbox SET consumed_by=%s, consumed_at=now() "
                        "WHERE event_id = ANY(%s) AND consumed_by IS NULL RETURNING event_id",
                        (consumed_by, ids),
                    )
                done = [int(r[0]) for r in cur.fetchall()]
                conn.commit()
            return {
                "consumed_n": len(done),
                "consumed_ids": done,
                "skipped": sorted(set(ids) - set(done)),
            }
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="consume_event_inbox",
                root_cause=f"PG 消化标记失败 · {type(e).__name__}: {e}",
            ) from e

    # 🔴 `record_dossier`(深备忘写口 · coverage_dossier)随 DEC-218 D2 档案家族退役删除(2026-09-04)。

    # ────────────────────────────────────────────────────────
    # DEC-171 批2④(2026-08-02)· trade_plans 双工具(预案聚合头 · P0-1 合成案)
    # 实现在 src/mcp_servers/trade_plan_tools.py(盘中腿分流 ledger · veto 前缀 enforce)
    # ────────────────────────────────────────────────────────

    @server.tool(
        name="record_trade_plan",
        description=(
            "**卖出侧预案写口**(持仓的卖出 / 减仓预案:止损 · 兑现 · 条件清仓腿 · 持仓法庭 / 成交钩子 / 作战台写)。"
            "夜里不出买单:`side` 只收 `sell` / `reduce`;`buy` / `add` 整单拒收并指路 —— 买入只有执行官白天的指令"
            "(`record_decision` · reason_class='desk_entry' · 恐慌日的宽基也是 · 当天尾盘按逆向账买 · `etf.beta_rebound`)(规则键 `plan.night_strategy_day_execute`)。"
            "预案生来 armed;盘中价格腿落台账(一腿一行 · 身份 = 触发方向 · 买卖侧 · 腿名,同一张单两条腿同身份拒收),竞价 / 尾盘腿住 `legs`;"
            "卖出下穿腿没声明 `stop_basis` = 盘中触及即算,明写 close 才等尾盘(`trigger.sell_down_basis_default`)。"
            "同日同向已 armed ⇒ 只收新腿名的盘中价格腿追加,其余拒覆盖:改价走 `manage_trigger(update_price)`,换单带 `supersedes_plan_id`(旧单同事务收口)。"
            "\n参数:`code` · `side` · `origin`(position_court / opportunity_court / endgame_plan / sentinel_fallback / user_adhoc)· "
            "`source_decision_id`(必须存在且同码)· `thesis` · `trade_date` · `expiry`(ISO)· "
            "`legs`=[{leg, trigger_price | value, trigger_type?, action_on_fire?, stop_basis?, position_split_pct?, mechanical_checks?}] · "
            "价格腿(`intraday_stop` / `conditional_exit` / `strength_exit` / `relay_exit`)的 **`trigger_price` 必填**(#625 · 缺时只从 "
            "`mechanical_checks.all` 唯一一条同向 price 条款取值,取不到整单拒收);触发方向由腿型定(`strength_exit` / `relay_exit` 恒 above · "
            "`intraday_stop` 恒 below · `conditional_exit` 按同值现价条款推)。"
            "`track?`(缺则沿血缘继承 · #788)· `target_position_pct?`(卖出侧 = 终点权重)· `applied_rules?` · `account_id?` · `pipeline?` · **pair_id**[可选 · 同生共死的两张单填同一个 id ⇒ 一张被否决,另一张同事务跟着否决] · `supersedes_plan_id?` · "
            "`falsifier?`(可选 · 唯一证伪条件三选一:`{kind:'price', op:'close_below'|'close_above', value, consecutive_days?, text}` / "
            "`{kind:'leader_break', leader_code:<本票>, text}` / `{kind:'cluster_count', cluster_key, min_n_up, text}`(只认跌破型);"
            "下单夜已成立 = 死证伪拒收;收盘跌破线低于执行日跌停价只提示 · `plan.dead_line_above_limit_down`)· "
            "`divergence_release?`(本仓人机分歧态开着时 position_court 卖出单必带 `kill_hit` | `user_agreed`,写口同事务关分歧态)。"
            "\n停收的入参:`provisional` · `floor_override_confirmed` · `strongest_pick`(只服务买入预案)—— 传了拒收。"
            "回执:plan_id · action(inserted / overwritten / legs_appended / rejected)· ledger_trigger_ids · advisory_notes。"
        ),
    )
    def record_trade_plan(
        code: str,
        side: str,
        origin: str,
        source_decision_id: str,
        thesis: str,
        trade_date: str,
        expiry: str,
        legs: list[dict[str, Any]],
        track: str | None = None,
        target_position_pct: float | None = None,
        applied_rules: list[Any] | None = None,
        provisional: bool = False,  # 🪦 DEC-338 停收 · 传了拒收(impl `RETIRED_PLAN_PARAMS`)
        account_id: str = "main",
        pipeline: str = "main",
        pair_id: str | None = None,  # 0140 不变量② · 同生共死的两张单填同一个 uuid
        # DEC-211 §1.1 / PLAN 2.4 · 换单原子化:被本单取代的旧预案 plan_id(同事务 court_dispose)
        supersedes_plan_id: str | None = None,
        # DEC-235 · 唯一证伪条件(可选 · 形状见 description)
        falsifier: dict[str, Any] | None = None,
        # DEC-236 · 分歧态放行:本仓 divergence open 时卖出侧庭单必带('kill_hit' | 'user_agreed' · 同事务关分歧态)
        divergence_release: str | None = None,
        # 🪦 DEC-338 停收(只服务买入预案)· 名字留在签名里是为了传了能拒收并指路(不收 FastMCP 会静默丢)
        floor_override_confirmed: bool = False,
        strongest_pick: bool = False,
    ) -> dict[str, Any]:
        from src.mcp_servers.trade_plan_tools import record_trade_plan_impl

        payload = {
            "code": code,
            "side": side,
            "origin": origin,
            "source_decision_id": source_decision_id,
            "thesis": thesis,
            "trade_date": trade_date,
            "expiry": expiry,
            "legs": legs,
            "track": track,
            "target_position_pct": target_position_pct,
            "applied_rules": applied_rules,
            "provisional": provisional,
            "account_id": account_id,
            "pipeline": pipeline,
            "pair_id": pair_id,
            "supersedes_plan_id": supersedes_plan_id,
            "falsifier": falsifier,
            "divergence_release": divergence_release,
            "floor_override_confirmed": floor_override_confirmed,
            "strongest_pick": strongest_pick,
        }
        try:
            with psycopg.connect(_build_pg_conn_str()) as conn:
                return record_trade_plan_impl(conn, payload)
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_trade_plan",
                root_cause=str(e),
            ) from e
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_trade_plan",
                root_cause=f"PG 写入失败 · {type(e).__name__}: {e}",
            ) from e

    # ⚠️ 批5(2026-08-10)· 悬空承诺总账的**唯一写口**。没有它,条目永远出不了 `detected`,
    # 整张表就是死的 —— 那正是「加了体检 ≠ 问题治好了,必须当场指认读方」的反面。
    # rule:meta.ledger_only_if_blocked
    @server.tool(
        name="manage_pending_work",
        description=(
            "悬空承诺总账处置(批5 · `pending_work`)· **weekly_review 批量确认 + 裁决庭销账的写口**。"
            " item_id = `query_pending_work` 返的 id。"
            " status='confirmed'(周会确认「这条确实还欠着」)"
            " 🔴 **实况订正(2026-09-08 现查 · 原文写「到期才进 daily_council 段1 必办队列」是假的)**:"
            "`daily_council` 全篇**零处调用 `query_pending_work`** —— 本表全仓唯一 LLM 读方是"
            "**`weekly_review` 到期清算**(判断型 calendar/research/conclusion 当场三选一;"
            "施工型 defect/project 只列不清、转「待 Claude Code 施工」),机器读方是 **18:20 运维日报**的到期面。"
            " ⇒ **要让裁决庭办一件事,本表不是载体**:庭的必办队列是 `pending_rulings`,"
            "或走作战台议案(`record_decision(task_id='endgame_plan[_am]', action_type='observe', parent_decision_id=…)`"
            " —— 庭开场必答 `days_back=1` 的那批)。"
            "把 `owner` 写成 `daily_council` / `position_court` 并不会让它上桌,那条会一直滚下去"
            "(实证 `#445`:靠下午场**碰巧**把它引进议案才被端上庭)。"
            " / 'resolved'(已办)/ 'dropped'(评审判定不必办)。"
            " 🔴 **resolved / dropped 必须写 resolution 说明** —— 静默放着正是这套机制存在的理由。"
            "\n🔴 **`category` 五选一 · confirmed 必填(2026-08-29用户拍板 · migration 0181)**:"
            "`defect`(系统当前行为是错的 ⇒ **必须清零**)/ `calendar`(靠一个日期或阈值结束 ⇒ "
            "**不能清零**,清了就没人在那天办 —— ⚠️ **除非它另有专职提醒 job**,那时台账条目是弱化重复,销掉更干净;**先查有没有别的承接方,没有才叫不能清零**)/ "
            "`research`(用户明确委托的一次检验 · 或等一个外部事实 ⇒ **永远清不完**;🔴 不登记(略)类 · DEC-226)/ "
            "`conclusion`(已经结束了只是没销)/ `project`(靠一次专项工时结束 ⇒ 消 = 做掉不是删掉)。"
            "\n　**判准 = 看「什么能让它结束」**;判不准就往「不许清零」那边靠。"
            "\n　⚠️ 不定类就 confirmed 会被 DB 约束 `ck_pw_confirmed_needs_category` 拒 —— "
            "五种性质混装在一个分母里,正是「45 条永远清不完」的成因。"
            " due_date:把 condition 型改判为 date 型时给(ISO)· 只有周会有上下文能定这个日期,"
            "**首灌一条也没自动定**(第一版正则抓文本 ISO 日期,6 条错 5 条)。"
            "\n🔴 **新建分支(2026-08-28 补 · ISSUE-0820C / ISSUE-0823D 治本)**:"
            "**不传 `item_id`** 即为新建 —— 此时 `item`(欠什么 · ≥10 字)与 "
            "`trigger_kind` ∈ {date,condition,manual,none} 必填;`trigger_kind='date'` 必须同时给 "
            "`due_date`(否则到期提醒永远不会响 = 又一条没人捞的欠账)。"
            "可选 `source_doc` / `source_section` / `trigger_value` / `owner` / `category`"
            "(新建入 `detected` 时可空 = 机器扫的原始堆分不了类;**入 `confirmed` 必填**)。"
            "幂等键 = (source_doc, item) ⇒ **同一条重复登记不会产生第二行**。"
            " ⚠️ **为什么非补不可**:多份 spec(ICR / weekly_review INSTRUCTIONS)都写着"
            "「凡出现『建议改 spec / 发现缺口 / 待用户拍板』类结论,必须同时调本工具落一条」,"
            "而本工具此前 `item_id` 必填、**只能处置已存在的条目** ⇒ "
            "**那个「硬出口」在工具层根本不存在,规则从写下那天起就无法执行**。"
            "这正是本表要治的病(悬空承诺没人捞)长在了它自己的写口上。"
            "\n🔴 **铁律 49(2026-09-18用户拍板)· 登记前先答(略)**:"
            "**能当场解决的禁止登记,直接办**(09-17 夜一轮清账:41 条未结里 30 余条当晚就办掉或判不存在)。"
            "**新建一律必须传 `blocked_by`**(≥15 字 · 被什么具体的东西阻塞 / 何时解除 / 由谁产生,铁律 41.2 三判据),"
            "缺了拒收;它会追加进 item 正文。🔴 2026-10-18 起**定时任务也要写**(原 Cowork 沙箱例外撤 · 载体已退役):"
            "算阻塞的 = 要等未来数据(财报披露日 / 复牌 / 事件日)· 要改代码 / 配置 / 迁移(写「交 Code 会话」)· 要用户拍板;"
            "**不算阻塞** = 「这是下周日 / 别的任务的事」「本场不跑深研」「先登记到期再看」—— 你手里的写口现在就能办的(改 key_stocks / "
            "写排除理由 / 降 radar_only / 改映射)当场办。实证:10-18 周锚轻会把 601899 进不进贵金属链 key_stocks 登成下周日必办(#951)。"
        ),
    )
    def manage_pending_work_tool(
        item_id: int | None = None,
        status: str = "detected",
        resolution: str | None = None,
        due_date: str | None = None,
        item: str | None = None,
        trigger_kind: str | None = None,
        source_doc: str | None = None,
        source_section: str | None = None,
        trigger_value: str | None = None,
        owner: str | None = None,
        category: str | None = None,
        blocked_by: str | None = None,
    ) -> dict[str, Any]:
        from datetime import date as _date

        from src.db.pending_work import (
            BLOCKED_BY_MIN_CHARS,
            CATEGORIES,
            needs_blocked_by,
            set_status,
            upsert_item,
        )

        if category is not None and category not in CATEGORIES:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="manage_pending_work",
                root_cause=(
                    f"category 必须 ∈ {CATEGORIES} · 收到 {category!r} —— 判准是"
                    "「什么能让它结束」:一次修改=defect / 一个日期或阈值=calendar / "
                    "一次专项工时=project /用户委托的检验或等外部事实=research(不登记攒样本 · DEC-226)/ 已经结束了只是没销=conclusion"
                ),
            )

        # ── 新建分支(ISSUE-0820C / 0823D):不传 item_id = 登记一条新欠账 ──
        if item_id is None:
            if not (item or "").strip() or len((item or "").strip()) < 10:
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="manage_pending_work",
                    root_cause=(
                        "新建必须给 `item`(欠的是什么 · ≥10 字)—— 一句话说不清的欠账,"
                        "三周后没人看得懂它在说什么,等于没登记。"
                    ),
                )
            if trigger_kind not in ("date", "condition", "manual", "none"):
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="manage_pending_work",
                    root_cause=(
                        f"新建必须给 trigger_kind ∈ (date,condition,manual,none)· 收到 "
                        f"{trigger_kind!r} —— 没有触发条件的欠账就是本表要治的那种欠账。"
                    ),
                )
            if trigger_kind == "date" and not due_date:
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="manage_pending_work",
                    root_cause="trigger_kind='date' 必须带 due_date —— 否则到期提醒永远不会响。",
                )
            _blocked = (blocked_by or "").strip()
            if needs_blocked_by(source_doc) and len(_blocked) < BLOCKED_BY_MIN_CHARS:
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="manage_pending_work",
                    root_cause=(
                        f"铁律 49:登记台账必须写 `blocked_by`(≥{BLOCKED_BY_MIN_CHARS} 字 · 2026-10-18 起定时任务也要写)"
                        "—— 说出被什么具体的东西阻塞、何时解除、由谁产生;**能当场解决的禁止登记,直接办**。"
                        f"收到 source_doc={source_doc!r} · blocked_by={blocked_by!r}"
                    ),
                )
            _item_text = (item or "").strip()
            if _blocked:
                _item_text += f"\n【为什么不当场办 · 铁律 49】{_blocked}"
            with psycopg.connect(_build_pg_conn_str()) as conn:
                new_id = upsert_item(
                    conn,
                    item=_item_text,
                    trigger_kind=trigger_kind,
                    source_doc=source_doc,
                    source_section=source_section,
                    trigger_value=trigger_value,
                    due_date=_date.fromisoformat(due_date) if due_date else None,
                    owner=owner,
                    status=status if status in ("detected", "confirmed") else "detected",
                    category=category,
                )
            return {"item_id": new_id, "status": status, "category": category, "created": True}

        if status in ("resolved", "dropped") and not (resolution or "").strip():
            raise MCPServerError(
                component="mcp/record-decision",
                operation="manage_pending_work",
                root_cause=(
                    f"status='{status}' 必须带 resolution —— 办掉/不办都要留一句为什么。"
                    "无说明的销账 = 下一轮审计还得从头查这条到底做没做,"
                    "而「没人捞它」正是本表存在的理由。"
                ),
            )
        from src.db.pending_work import handoff_without_landing

        if status in ("resolved", "dropped") and handoff_without_landing(resolution):
            raise MCPServerError(
                component="mcp/record-decision",
                operation="manage_pending_work",
                root_cause=(
                    "闸门 DEC-301 M2 · 这条销账理由把「另一半」交给了用户(由 / 交 / 等用户拍板 · 看读数再定)却没写落点 —— "
                    "销掉之后就没有任何出口会把它端到他面前(09-11 #335 / #336 / #456 三条这样销掉,六周没人提)。"
                    "要等他拍板的**不要销账**:改 status='confirmed' · category='project' · owner='owner',item 里写一句提案 + 读数口"
                    "(周会「待你拍板」段与 18:20 日报会列它直到他回应);不需要他拍板的在 resolution 里写落点"
                    "「【落点:已做】/【落点:不必做】/【落点:读数】<指针>」。"
                ),
            )
        with psycopg.connect(_build_pg_conn_str()) as conn:
            if due_date:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE pending_work SET trigger_kind='date', due_date=%(d)s WHERE id=%(i)s",
                        {"d": _date.fromisoformat(due_date), "i": item_id},
                    )
            try:
                ok = set_status(conn, item_id, status, resolution, category=category)
            except ValueError as e:  # 确认时未定类 —— 报能读懂的话,不吐 DB 约束名
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="manage_pending_work",
                    root_cause=str(e),
                ) from e
        if not ok:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="manage_pending_work",
                root_cause=f"pending_work id={item_id} 不存在(先调 query_pending_work 拿真 id)",
            )
        return {"item_id": item_id, "status": status, "due_date": due_date, "category": category}

    @server.tool(
        name="review_trade_plan",
        description=(
            "**预案复核写口**(卖出侧 · 夜庭 / 隔夜哨兵 / 作战台两场)。action:"
            "`veto`(白名单否决 · `veto_rule` 以哨兵四类 overnight_announcement / overnight_suspension / overnight_gap / overnight_kill_hit "
            "开头 · 名下腿同步 vetoed · 只作用于持仓的卖出侧预案 · 哨兵报隔夜事实增量、不重裁 `sentinel.execution_wrap_only`;盘中否决前缀 `hard_red_flag:` / `distribution:` 已退役 —— "
            "盘中对卖出预案只许 `tighten`,要收口走当晚 `court_dispose`)· "
            "`shift_anchor`(除权 / 隔夜锚机械平移 · `legs=[{leg, value, stop_price?}]` · 改台账腿价并留痕 · 返 legs_shifted>0 才算移成)· "
            "`tighten`(只收紧:止损 / 保护位只升、兑现腿只提前或下移、expiry 只前移 · `legs=[{leg, value?, expiry?}]` · `reason` 必填 · 只作用于卖出侧腿)· "
            "`self_correct`(当日本人纠错 · 同一交易日 ∧ `pipeline` 与单一致 ∧ 腿未响 · `reason` ≥10 字 · "
            "`legs=[{leg, value?, suggested_position_pct?, expiry?}]` 只改给出的键)· "
            "`court_dispose`(庭给悬空预案终态 · `ruling` ≥10 字 · status→expired 且写 court_ruling · 名下活腿 disarmed · 只终态化不产生新裁决)。"
            "\n🪦 DEC-338 起退场的三个买入侧动作(放行、只放弃今天、改买点)整个拒收并指路;"
            "`veto` / `shift_anchor` / `self_correct` 对买入预案(只剩历史行)拒收并指路 `court_dispose`;`override_of` / `override_basis` 停收(传了拒收)。"
            "\n参数:`plan_id` · `action` · `veto_rule?` · `legs?` · `ruling?` · `pipeline?` · `reason?` · `actor?`(场次真名)。"
        ),
    )
    def review_trade_plan(
        plan_id: str,
        action: str,
        veto_rule: str | None = None,
        legs: list[dict[str, Any]] | None = None,
        ruling: str | None = None,
        pipeline: str | None = None,
        reason: str | None = None,
        actor: str | None = None,  # 复核动作的场次真名(盘中否决前缀已退役 · W5n 回修 R2)
        # 🪦 DEC-338 停收(只服务改买点 adjust_entry)· 名字留在签名里是为了传了能拒收并指路
        override_of: list[str] | None = None,
        override_basis: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        from src.mcp_servers.trade_plan_tools import review_trade_plan_impl

        try:
            with psycopg.connect(_build_pg_conn_str()) as conn:
                return review_trade_plan_impl(
                    conn,
                    {
                        "plan_id": plan_id,
                        "action": action,
                        "veto_rule": veto_rule,
                        "legs": legs,
                        "ruling": ruling,
                        "pipeline": pipeline,
                        "reason": reason,
                        "actor": actor,
                        "override_of": override_of,
                        "override_basis": override_basis,
                    },
                )
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="review_trade_plan",
                root_cause=str(e),
            ) from e
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="review_trade_plan",
                root_cause=f"PG 更新失败 · {type(e).__name__}: {e}",
            ) from e

    # ────────────────────────────────────────────────────────
    # 🔴 DEC-283(2026-10-11用户拍板)· 作战计划写口 + 盘中执行官动作写口
    # ────────────────────────────────────────────────────────
    @server.tool(
        name="record_battle_plan",
        description=(
            "**作战计划写口**(夜庭 daily_council 收尾 · 一晚一份 · 覆盖写 = 版本 +1)。夜里不出买单:这一行只装环境档 · 每只持仓的明日剧本 · "
            "账户回撤格(规则键 `plan.night_strategy_day_execute` · 恐慌日的宽基由执行官当天尾盘买 · `etf.beta_rebound`);票的论点写 `record_card_judgement(kind='stock')`,"
            "线的强 / 坏条件写 `record_card_judgement(kind='line')`,买入由执行官白天下。"
            "参数:`plan_date`(= 庭日的下一交易日 · ISO)· `gear`(attack / normal / defensive / flat · 只能在机器锚 `env_gear_daily` 上上下调一档,"
            "调档写 `gear_reasons` ≥2 条带数字或时点的读数 · `env.gear_system_new_only`)· "
            "`holdings_scripts`(**每只持仓一段** {code, thesis_holds, basis, auction{miss, meet}, stop, gear_vs_actual「档位 X% vs 实仓 Y%:降不降、降哪只」, "
            "sell_plan[≥1 条价位 / 量价 / 线状态条款], money_hypothesis, new_confirm?, research_view?} · 缺一只拒;"
            "昨夜止损被收盘击穿 ⇒ 三选一:清 / 超上限的仓 sell_plan[0] 按现价降到上限内 / 续持写 ≥15 字带数字的 new_confirm(`holding.night_stop_ratchet`);"
            "卖出档不写按天数走的时间条款,短窗点火单兑现窗到期那晚写到期默认卖出档(`holding.no_calendar`);"
            "该仓在研究链上 ⇒ 必带 research_view {direction_key, stance, note[, follows]};"
            "stop 与 sell_plan 跌破价服务日碰不到 ⇒ 只提示(回执 `limit_down_hints` · `plan.dead_line_above_limit_down`))· "
            "`portfolio_line`(可选 · 段 A 第 0 格账户回撤格原文 · 「从高点跌 x% · 总仓 y% · 建议降不降 / 减哪只 / 为什么」)· "
            "已买的恐慌仓(尾盘先买一半的宽基)照其余持仓在 `holdings_scripts` 里写离场剧本(复核点 · 灾难止损照抄 · 买入后第 3 个交易日 14:30 复核点)。"
            "停收的入参:`items` · `lines` · `emergent` · `emergent_skips` · `pick_skips` · `not_carried` · `premise_answers` · `research_seat` · "
            "`panic_legs`(夜里不再写恐慌腿 · DEC-341)—— 传了整单拒收,回执逐条指路。拒收时整单不写。读口 `query_battle_plan`。"
            "\n🔴 **打法表 `playbook`**(研判场写 · 规则键 `playbook.table` · `playbook.path_plan`):`record_battle_plan(plan_date, source_task='mainline_review', "
            "playbook={market_line, top3_readings:[{key, v, as_of, obj?}×3], books:{trend|contra|event:{open ∈ on / half / off, why, reading}}, "
            "stock_type:{mcap_band, pusher, position, reading}, prefer_entries:[{entry_class, why, reading}≥1], avoid_entries:[…], "
            "when_to_buy:{moment ∈ auction 竞价 / open_30m 开盘半小时 / pullback 回踩 / tail 尾盘, why, reading}, "
            "paths:[{name, confirm_if:{metric, op, value, by:'HH:MM', obj?}, action? | buy_when? | holdings_do?} 1~3 · 主情形在前], "
            "pools:{trend|contra|event:[{kind ∈ stock / line / cluster / board, key, why}]}, switch_if:[{metric, op, value, by?, obj?, then?}≥1]})` —— "
            "只带这一块,不带 gear / holdings_scripts(庭写的那几块与打法表各住各的,谁也不覆盖谁);"
            "每一行必须带一条机器核得了的读数 `reading={key 读数字典的键, v, as_of 'HH:MM' 或数据日, obj? 线表 / 成员表的键要写是哪条线 / 哪只票}`,"
            "机器取那一拍 / 那一日的真值按字典容差比,不符拒并回真值;`confirm_if` / `switch_if` 的条件过判断栏同一把尺(次日能结算才收);"
            "与前一天逐字相同的行回执 `rows_same_as_prev` 标出(不拒);每写一次版本 +1、留底。庭(daily_council)不写打法表。"
            "打法表不写「持有风格」(`hold_style` 传了拒收并指路 · 拿多久跟篮子与票的状态走 · 持有不挂日历 · DEC-342 A-5)。"
        ),
    )
    def record_battle_plan(
        plan_date: str,
        gear: str | None = None,
        holdings_scripts: list[dict[str, Any]] | None = None,
        gear_reasons: list[str] | None = None,
        task_id: str = "daily_council",
        portfolio_line: str | None = None,
        panic_legs: list[dict[str, Any]] | None = None,
        items: Any = None,
        lines: Any = None,
        emergent: Any = None,
        emergent_skips: Any = None,
        pick_skips: Any = None,
        not_carried: Any = None,
        premise_answers: Any = None,
        research_seat: Any = None,
        playbook: dict[str, Any] | None = None,
        source_task: str | None = None,
    ) -> dict[str, Any]:
        # 停收的入参照留在签名里:不在签名里 FastMCP 会静默丢参(#981 同型)⇒ 庭传了也到不了写口、
        #   报不出「已退役 · 去哪写」—— 留着是为了让写口拒收并指路(DEC-338)
        from src.core.time_utils import court_day
        from src.db.battle_plan import BattlePlanError, record_battle_plan_impl

        writer = str(source_task or task_id or "")
        # rule:playbook.table · 研判场只写打法表一块(计划行归庭 · 两个写方各写各的块 · 互不覆盖)
        if writer in ("mainline_review",):
            from src.db.battle_plan import record_playbook_impl
            from src.db.playbook import PlaybookError

            try:
                with psycopg.connect(_build_pg_conn_str()) as conn:
                    return record_playbook_impl(
                        conn,
                        {
                            "plan_date": plan_date,
                            "playbook": playbook,
                            "task_id": writer,
                            "gear": gear,
                            "holdings_scripts": holdings_scripts,
                            "gear_reasons": gear_reasons,
                            "portfolio_line": portfolio_line,
                            "panic_legs": panic_legs,
                        },
                        court_day=court_day(),
                    )
            except (PlaybookError, BattlePlanError, ValueError, KeyError) as e:
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="record_battle_plan",
                    root_cause=str(e),
                ) from e
            except psycopg.Error as e:
                raise MCPServerError(
                    component="mcp/record-decision",
                    operation="record_battle_plan",
                    root_cause=f"PG 写入失败 · {type(e).__name__}: {e}",
                ) from e
        if writer != "daily_council":
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_battle_plan",
                root_cause=(
                    f"作战计划由夜庭(daily_council)写、打法表由研判场(source_task='mainline_review')写 · 收到 {writer!r}"
                    "(哨兵与执行官修打法表走 desk_act(op='revise_playbook'))"
                ),
            )
        if playbook is not None:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_battle_plan",
                root_cause="打法表由研判场写(source_task='mainline_review')、庭不改 —— 庭只写环境档 · 持仓剧本 · 账户回撤格(规则键 playbook.table)",
            )
        if not gear or holdings_scripts is None:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_battle_plan",
                root_cause="夜庭写作战计划必带 gear 与 holdings_scripts(每只持仓一段 · 空仓写 [])",
            )
        try:
            with psycopg.connect(_build_pg_conn_str()) as conn:
                return record_battle_plan_impl(
                    conn,
                    {
                        "plan_date": plan_date,
                        "gear": gear,
                        "gear_reasons": gear_reasons or [],
                        "holdings_scripts": holdings_scripts,
                        "task_id": task_id,
                        "portfolio_line": portfolio_line,
                        "panic_legs": panic_legs,
                        "items": items,
                        "lines": lines,
                        "emergent": emergent,
                        "emergent_skips": emergent_skips,
                        "pick_skips": pick_skips,
                        "not_carried": not_carried,
                        "premise_answers": premise_answers,
                        "research_seat": research_seat,
                    },
                    court_day=court_day(),
                )
        except (BattlePlanError, ValueError, KeyError) as e:
            raise MCPServerError(
                component="mcp/record-decision", operation="record_battle_plan", root_cause=str(e)
            ) from e
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_battle_plan",
                root_cause=f"PG 写入失败 · {type(e).__name__}: {e}",
            ) from e

    @server.tool(
        name="desk_act",
        description=(
            "盘中执行官(作战台上午场 endgame_plan_am / 下午场 endgame_plan)指令之外的动作写口(⑪ 是哨兵的 · ⑭ ⑮ 夜里的庭也用 task_id='daily_council')。"
            "指令本体(买 / 加 / 卖 / 减 / 做T)走 record_decision:买入 reason_class='desk_entry' + 五行(规则键 desk.buy_five_lines · "
            "所引读数机器核 desk.cited_readings_checked)· 卖出 / 做T playbook_clause 挂持仓剧本或 reading_shift。"
            "op ∈ arrival_verdict / set_gear / directive_response / pass / withdraw_directive / watch_name:"
            "① arrival_verdict(arrival_id + verdict + reason ≥10 字):卖出腿(含止损)到价 sell 走 record_decision(arrival_id=…)· "
            f"watch 看 N 分钟(watch_minutes 1~{WATCH_MAX_MIN})· hold 暂不卖(保护腿必带读数);没裁 ⇒ 机器照腿代卖"
            "(规则键 arrival.ai_first · desk.two_stage_window)· 买入腿到价不再交执行官,buy / abandon / watch 对买入腿拒收。"
            "② set_gear(target + reasons 每条含数字或时点):下调随时;上调 ≥2 条读数 · 当天一次 · 只升一档 · 周停手线未触发"
            "(规则键 env.loss_gate · env.ice_repair_fast_lane)。市场亏钱闸由机器锁 / 放(读数作业每拍判 · 锁放都推卡 loss_gate_lock / loss_gate_release 叫醒执行官),没有执行官放行口。"
            "③ directive_response(decision_id + response · 只收历史行的记账形 ·用户坚持走 basis_kind='user_insist' · 规则键 desk.user_insist)。"
            "④ pass(被叫醒而此刻不买 · 规则键 desk.pass_must_record):event_ref = 事件行尾的事件号(pulse# / tactic# / panic# / research#)"
            "或 line_key = 规范线键(reason:<词> / board:<板块> / cluster:<簇码>)+ reason 一句带数字或时点 + readings=[{key, v, as_of, stance?}] ≥1 条"
            "(key 必须是读数字典里的键 · 十档 / 委比这类现取不落库的盘口读数写进 reason,不进 readings);"
            "事件行带 buyable=true(此刻买得到、没被硬闸拦的买点)⇒ 必带 buy_if={metric, op, value, valid_until?, watch?}(哪条读数变了就买 · "
            "记在放过账;同一条里写 watch=true 才登记成条件由机器盯 · valid_until 缺省 = 本场收盘);试算被快核 / 写口闸拦了而没发指令 ⇒ 带 blocked_by=<闸的键>(放过账 kind=blocked · "
            "规则键 gates.rejections_logged);book = 哪本账 ∈ trend / contra / event(可不写 · 不写 ⇒ 写口按事件推:恐慌格 / 恐慌仓 = contra · "
            "盘中硬催化与研究观察腿 = event · 其余线 / 簇 / 板块事件 = trend · 推不出 ⇒ 空 · 回执 book / book_source);"
            "尾盘窗 event_ref='tail' 逐条:line_key(线)或 codes(持仓)(规则键 desk.tail_must_answer)。"
            "④′ pass_batch(同一拍 · 同一对象 · 同一理由的多条放过一次写完):items=[{event_ref, codes?, readings?}]"
            "+ reason 一句 + buy_if 一句(可带 watch=true)+ book? / blocked_by? / line_key?;读数不写 ⇒ 机器预填那一拍(成员表 / 线表);"
            "每条照单条 pass 的核、逐条落库(同一个 batch_ref)、回执逐条结果;跨对象 / 跨拍 ⇒ 整批拒并列出怎么分批。"
            "⑤ withdraw_directive(decision_id + reason 带读数 ·用户坚持撤回另带 user_words):撤回今天还没成交的一张指令。"
            "⑥ watch_name(codes + note):点名要盯的票 ⇒ 当日进盯盘面(desk_watch_names)。"
            "⑦ initiative_answer(主动出手时点必答 · 规则键 desk.initiative_points):point ∈ 09:35 / 10:00 / 10:30 / 13:05 / 14:00 / 14:30 · "
            "picks = 三本账各一条 [{book ∈ trend / contra / event, code(6 位)| null, why, act ∈ buy / wait, conviction ∈ probe 试错 / confirm 确认 / full 主升"
            "(带 code 必填 · 只是说法), missing_reading(code=null 必填:读数字典的键或一句 ≥8 字), condition(act=wait 且带 code 必填:"
            "{metric, op, value, valid_until?, target?, on_met?, words?} · 写口自动登记)}];少一本拒;同一场同一时点重答 = 更新并留上一版;"
            "act=buy 只记意向,买入照旧另发五行指令。"
            "⑧ register_condition(你想等的条件登记给机器盯 · 规则键 desk.registered_conditions):target={kind ∈ stock / line / cluster / board, key} · "
            "cond={metric(读数字典里盘中每拍有数的键:票引 stock.* · 线 / 簇 / 板块引 line.*), op, value} · valid_until='HH:MM' · "
            "on_met='成立后要答什么' · words='你当时那句话';成立 ⇒ 事件 WAKE condition_met 必答(带回 words)· 过点没成立 ⇒ 过期;"
            "不设条数上限,成立只是叫醒。"
            "⑨ cancel_condition(condition_id + why):撤一条还在盯的条件。"
            "⑩ revise_playbook(修打法表 · 规则键 playbook.table · 哨兵与执行官):changes=[{path 行键(如 books.contra.open · paths[0] · pools.event · "
            "top3_readings · prefer_entries), new, reading={key, v, as_of, obj?}}] —— 只改点到的行,每条必带一条读数并过机器核;"
            "复核不改:still_holds=true + changes=[] + reading(为什么还成立);缺打法表那天(夜链没跑):base='desk' + changes 写整张简版"
            "(标无夜版);每次版本 +1、留底。"
            "⑪ catalyst_dispose(哨兵 · 规则键 sentinel.catalyst_disposal):items=[{fact_ref(预核包隔夜事实清单里的键 · 清单外的照收标 extra), "
            "level ∈ macro / industry / company, freshness ∈ first / reconfirm, polarity ∈ positive / negative / neutral, "
            "disposal ∈ pool 进候选池 / watch 点名盯盘 / map 映射到板块或簇 / skip 不做, book(pool 必填), target={kind, key}(pool / map 必填), "
            "codes?, why(skip ≥8 字)}];清单里漏的照收已写的、回执 missing_refs 点名;pool 的对象并进打法表那本账的候选池;"
            "硬事实已有庭 / 执行官的正负面裁定(清单那一行印着)⇒ 沿用还是改判都记进 prior_ruling(回执 prior_rulings),改判 why ≥8 字写为什么。"
            "⑫ catalyst_polarity(盘中读正文后改一条落对象的正负面):disposal_id + polarity + why ≥8 字(留痕谁在什么时刻、从什么改成什么 · "
            "改之前是庭的裁定照记 over);今天没有落对象的硬事实走 ⑮。"
            "⑬ user_hint(用户点一个板块或一只票 · 规则键 hint.user_as_input):target={kind ∈ stock / line / cluster / board, key} + "
            "words='他的原话' + at?='HH:MM';不落买单、不是坚持。"
            "⑭ fact_dispute(你认为机器给的某个数取错了 · 不改数 · 只登记进日报):target={kind, key} + "
            "dispute={key 读数键, machine_value, model_value, source 你的出处, note?}。"
            "⑮ fact_polarity(硬事实正负面裁定 · 规则键 judge.fact_polarity):items=[{fact_ref='hf:<硬事实 id>'(票卡硬事实格 / 隔夜事实清单里那条 · "
            "硬事实表查不到 ⇒ 拒), polarity ∈ positive / negative / neutral, why(≥8 字 · 带来源标签 〔公告〕/〔MCP:…〕…)}];"
            "庭夜里核硬事实时 task_id='daily_council'(从庭日之后第一个交易日起算数 · 只裁正负面不落对象);"
            "执行官盘中改裁今天没有落对象的硬事实(今天已落对象的拒并指路 ⑫);谁最后裁谁算 · 回执 written[].from = 改之前的现行裁定;"
            "同一写方同值重写 changed=false 不另起一行;一条不合格整单拒。"
            "聊天里的口头指令不算指令 —— 指令只经写口与快核发出。"
        ),
    )
    def desk_act(
        op: str,
        task_id: str,
        arrival_id: int | None = None,
        verdict: str | None = None,
        reason: str | None = None,
        playbook_ref: str | None = None,
        decision_id: str | None = None,
        target: str | dict[str, Any] | None = None,
        reasons: list[str] | None = None,
        response: str | None = None,
        note: str | None = None,
        watch_minutes: int | None = None,
        timing_only: bool = False,
        scope: str | None = None,
        line_key: str | None = None,
        event_ref: str | None = None,
        codes: list[str] | None = None,
        readings: list[dict[str, Any]] | dict[str, Any] | None = None,
        user_words: str | None = None,
        point: str | None = None,
        picks: list[dict[str, Any]] | None = None,
        cond: dict[str, Any] | None = None,
        valid_until: str | None = None,
        on_met: str | None = None,
        words: str | None = None,
        condition_id: int | None = None,
        why: str | None = None,
        changes: list[dict[str, Any]] | None = None,
        still_holds: bool | None = None,
        reading: dict[str, Any] | None = None,
        base: str | None = None,
        items: list[dict[str, Any]] | None = None,
        buy_if: dict[str, Any] | None = None,
        blocked_by: str | None = None,
        book: str | None = None,
        at: str | None = None,
        disposal_id: int | None = None,
        polarity: str | None = None,
        dispute: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        # 🔴 派工单 D(DEC-341)新 op 的入参全部在签名里(不在签名里 FastMCP 静默丢参 · #981 同型);
        #    `target` 两种用法:set_gear 是档位名(str)· register_condition / user_hint / fact_dispute 是对象 {kind, key}
        from src.db import desk_act as _da

        # 合入前复核 P2:卡在事务提交之后再推(先推后提交 ⇒ 回滚时用户已收到一张库里没有的卡)
        outbox: list[tuple[Any, str]] = []

        def _buf(p: Any, k: str) -> str:
            outbox.append((p, k))
            return "queued_after_commit"

        def _done(res: dict[str, Any]) -> dict[str, Any]:
            if outbox:
                res = {**res, "cards": _da.flush_outbox(outbox)}
            return res

        try:
            res: dict[str, Any]
            with psycopg.connect(_build_pg_conn_str()) as conn:
                if op == "arrival_verdict":
                    if arrival_id is None or not verdict:
                        raise _da.DeskActError("arrival_verdict 必带 arrival_id 与 verdict")
                    res = _da.arrival_verdict(
                        conn,
                        task_id=task_id,
                        arrival_id=int(arrival_id),
                        verdict=verdict,
                        reason=reason or "",
                        playbook_ref=playbook_ref,
                        decision_id=decision_id,
                        watch_minutes=watch_minutes,
                        send=_buf,
                    )
                elif op == "set_gear":
                    if not target or not isinstance(target, str):
                        raise _da.DeskActError(
                            "set_gear 必带 target(档位名 attack / normal / defensive / flat)"
                        )
                    res = _da.set_gear(
                        conn, task_id=task_id, target=target, reasons=reasons or [], send=_buf
                    )
                elif op == "release_ice_lock":
                    # 🪦 2026-11-16 R1(`env.loss_gate`):执行官放行口退役 ⇒ 一律拒,回一句「已退役:机器按亏钱信号自动放行」
                    res = _da.release_ice_lock(
                        conn, task_id=task_id, reasons=reasons or [], send=_buf
                    )
                elif op == "propose_offlist":
                    raise _da.DeskActError(
                        "propose_offlist 已拆除:盘中买入一律 record_decision(reason_class='desk_entry' · 五行 · DEC-338)"
                    )
                elif op == "watch_name":
                    res = _da.watch_name(conn, task_id=task_id, codes=codes or [], note=note)
                elif op == "directive_response":
                    if not decision_id or not response:
                        raise _da.DeskActError("directive_response 必带 decision_id / response")
                    res = _da.directive_response(
                        conn,
                        decision_id=decision_id,
                        response=response,
                        note=note,
                        timing_only=bool(timing_only),
                        scope=scope or _da.RESPONSE_SCOPE_THIS,
                    )
                elif op == "pass":
                    res = _da.record_pass(
                        conn,
                        task_id=task_id,
                        line_key=line_key,
                        event_ref=event_ref,
                        codes=codes,
                        reason=reason,
                        readings=readings,
                        buy_if=buy_if,
                        blocked_by=blocked_by,
                        book=book,
                    )
                elif op == "pass_batch":  # 12-03 B-11 · 批量放过(写口函数在 desk_act · 本处只分派)
                    res = _da.record_pass_batch(
                        conn,
                        task_id=task_id,
                        items=items,
                        reason=reason,
                        buy_if=buy_if,
                        blocked_by=blocked_by,
                        book=book,
                        line_key=line_key,
                    )
                elif op == "initiative_answer":
                    res = _da.initiative_answer(conn, task_id=task_id, point=point, picks=picks)
                elif op == "register_condition":
                    res = _da.register_condition(
                        conn,
                        task_id=task_id,
                        target=target,
                        cond=cond,
                        valid_until=valid_until,
                        on_met=on_met,
                        words=words,
                    )
                elif op == "cancel_condition":
                    res = _da.cancel_condition(
                        conn, task_id=task_id, condition_id=condition_id, why=why
                    )
                elif op == "revise_playbook":
                    res = _da.revise_playbook(
                        conn,
                        task_id=task_id,
                        changes=changes,
                        still_holds=still_holds,
                        reading=reading,
                        base=base,
                        why=why,
                    )
                elif op == "catalyst_dispose":
                    res = _da.catalyst_dispose(conn, task_id=task_id, items=items)
                elif op == "catalyst_polarity":
                    res = _da.catalyst_polarity(
                        conn,
                        task_id=task_id,
                        disposal_id=disposal_id,
                        polarity=polarity,
                        why=why,
                    )
                elif op == "fact_polarity":
                    res = _da.fact_polarity(conn, task_id=task_id, items=items)
                elif op == "user_hint":
                    res = _da.user_hint(conn, task_id=task_id, target=target, words=words, at=at)
                elif op == "fact_dispute":
                    res = _da.fact_dispute(conn, task_id=task_id, target=target, dispute=dispute)
                elif op == "withdraw_directive":
                    if not decision_id:
                        raise _da.DeskActError(
                            "withdraw_directive 必带 decision_id(你今天发的那张指令 · ≥8 位前缀)与 reason"
                        )
                    res = _da.withdraw_directive(
                        conn,
                        task_id=task_id,
                        decision_id=decision_id,
                        reason=reason,
                        send=_buf,
                        user_words=user_words,  # DEC-332 §5.4 ·用户坚持撤回
                    )
                else:
                    raise _da.DeskActError(
                        f"op 非法 {op!r}(合法 {' / '.join(_da.DESK_ACT_OPS)} · propose_offlist 已拆 · 冰点放行已退役)"
                    )
            return _done(res)
        except (ValueError, KeyError) as e:
            raise MCPServerError(
                component="mcp/record-decision", operation=f"desk_act:{op}", root_cause=str(e)
            ) from e
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation=f"desk_act:{op}",
                root_cause=f"PG 写入失败 · {type(e).__name__}: {e}",
            ) from e

    # ────────────────────────────────────────────────────────
    # record_scout_eval · R6 主线侦察跨档台账写口(2026-08-30 补 · v6 遗留)
    # ────────────────────────────────────────────────────────
    # 🔴 **它为什么到现在才有**:v6 组B 2026-08-27 建了 `mainline_scout_ledger` 表
    # 与 `src/db/mainline_scout.append_scout_eval()` 写函数,写口归 C 组(`INTERFACES §6`
    # 登记「周日 ICR 前挂上即可」)—— 而 **`INTERFACES.md` 不是任何检查器的扫描面,
    # 也没有落进 `pending_work`** ⇒ 没有任何机制会捞它。结果:
    #   · 表 0 行 / 写函数零调用方 / 零测试覆盖(测试文件只在 docstring 里提了一句)
    #   · 而 `industry_chain_research`(周锚日下午 · 2026-10-29 起接在 `system_maintenance` 之后)与 `mainline_review`(每晚)两份**现役**
    #     spec 已经在教 LLM「本档逐概念裁定走 MCP 写口 append 该表」
    # ⇒ 「表建了没人能写」在 v6 切换夜出现过三次(AFTER-RESTART 最后一课),**这是第四次**,
    #    而且是唯一一个撑到上线后的。
    #
    # 🔑 **为什么把棘轮判据放在写口里(机械后置),不放在 spec 里**:
    # 0825E 病(RM2)=「要求 LLM 记得做 X」一律改机械后置步。棘轮("连续 ≥2 档不升格
    # 必须给出比上档更强的排除理由")若只写在 spec 正文里,漏做没有任何东西会红 ——
    # 这正是 md 台账时代的原病(连续档数靠 LLM 自己数)。放进写口后:**写不进去 = 棘轮生效**。
    #
    # 「更强」机器判不了,但**可机械判的两条底线**必须守住(它们正是原病的形状):
    #   ① 理由非空且 ≥20 字 —— 治「CIPS/太赫兹被一句话打发」
    #   ② 理由不得与上一档逐字相同 —— 治「每档复制粘贴同一句『缺纵深』」
    # 判不了的那一半(是不是真的更强)留给人,**但它现在至少留了痕、可被周会抽查**。
    @server.tool(
        name="record_scout_eval",
        description=(
            "R6 主线侦察跨档台账写口(`mainline_scout_ledger` · v6 组B · DEC-201)——"
            "**ICR 周锚轻会(R6 表)/ mainline_review 研判场(新簇立项位)**逐概念裁定后调用,"
            "替代已退役的 `knowledge-base/industry-supply-chain/_R6_LEDGER.md`。"
            "参数:`concept_key`(概念/主线键 · 跨档同键才连得上 streak)· "
            "`verdict` ∈ promote|exclude|watch · `source_task`(industry_chain_research / "
            "mainline_review / weekly_review)· `verdict_reason` · "
            "`eval_date`(默认今天 · YYYY-MM-DD)· `metrics`(资金净额/z_score/成分数等,自由 dict)。"
            "🔴 **`metrics` 必带概念身份**(#964):`concept_code`(概念目录里的代码 · 同花顺 6 位数字 + 后缀如 `885791.TI` 或 iFinD 环节板块如 `001042_307918` · 同一把键换代码要写 `concept_code_changed` 理由 · `#1078` ② · "
            "query_concept_flow / query_industry_flow 行上有),没有单一代码的写 `concept_code_na`(≥6 字说明为什么);"
            "同一代码已挂在别的键下 ⇒ 拒收并点名那把键(用那把键写 streak 才连得上);确要并键 ⇒ 在旧键写一档 "
            "`metrics.merged_into_key=<留下的键>`(只并同一代码 · 留下的键挂别的代码 ⇒ 拒收,确属同一概念写 `concept_code_changed` 理由 · `#1078` ①)。"
            "🔴 **伞键覆盖面 `metrics.covered_codes`**(#1139 ① · 2026-11-11):一把键一并评了同族概念(如网络游戏 885603.TI · 酒店 884167.TI)"
            "⇒ 把它们的代码写进这个列表(格式同 concept_code · ≤30 个 · 大写归一落库 · 已是别的活键主码的码不许盖 ⇒ 拒并点名);之后**新开的键**的 concept_code 落在这把伞的覆盖面里 ⇒ "
            "拒收并点名伞键(用伞键写 · 别新开键绕过已做的裁定 · 早于伞就挂着这个码的老键续写不拦);确要从伞里拆出单独立键 ⇒ `metrics.split_from_umbrella` 写 ≥6 字理由。"
            "🔴 `verdict_reason` 里点名了同族上位 / 同族概念的代码(如「黑色家电 881132」)⇒ 写进 `covered_codes`(#1242):"
            "理由里出现概念代码而 `concept_code` / `covered_codes` 都没收它 ⇒ 回执 `covered_codes_hint` 点名(只提示不拒 · 只是对照提一句的不用写)。"
            "反查某代码挂在哪把键下:`query_scout_ledger(code=…)`。"
            "🔴 **跨档棘轮是硬闸,不是提示**:同一 concept_key **连续第 2 档及以后仍不升格**"
            "(verdict ≠ promote,`watch` 同样算不升格)时,`verdict_reason` **必须 ≥20 字"
            "且不得与上一档逐字相同** —— 否则本次写入被拒。治的是 md 台账时代的原病:"
            "连续档数靠 LLM 自己数、「缺纵深」一句话打发、每档复制粘贴同一句。"
            "返回:`streak_evals`(本概念连续评估档数 · 表自算)· `prev_verdict` · "
            "`needs_stronger_reason`(本次是否触发棘轮)· `id`。"
            "⚠️ 幂等键 = (concept_key, eval_date, **source_task**)(2026-09-16 `#609` · migration 0244/0245):"
            "同键重复调用 = 刷新该档;**同一天两个任务各写一档 = 两档**(周日 ICR 与周会重叠日此前后写静默覆盖前写),"
            "streak 按 (eval_date, 写入序) 连续计,棘轮对上一档(含同日别的任务那档)求。"
        ),
    )
    def record_scout_eval(
        concept_key: str,
        verdict: str,
        source_task: str,
        verdict_reason: str | None = None,
        eval_date: str | None = None,
        metrics: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        import datetime as _dt

        from src.core.time_utils import today_cn as _today_cn
        from src.db.mainline_scout import (
            VERDICTS,
            append_scout_eval,
            check_concept_identity,
            check_cross_round_ratchet,
        )

        if verdict not in VERDICTS:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_scout_eval",
                root_cause=f"verdict 必须 ∈ {VERDICTS} · 收到 {verdict!r}",
            )
        try:
            ev_date = _dt.date.fromisoformat(eval_date) if eval_date else _today_cn()
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_scout_eval",
                root_cause=f"eval_date 需 YYYY-MM-DD · 收到 {eval_date!r}",
            ) from e

        try:
            # 🔴 `row_factory=dict_row` 不是可省的(铁律 26 对偶条款 · 4678 行同款教训):
            #   `src.db.mainline_scout` 按 **dict 行**写(它的另一个消费面 `db_session` 池默认
            #   dict_row),而 MCP 侧 `psycopg.connect` 默认 **tuple 行** ⇒ 不传就 `TypeError:
            #   tuple indices must be integers`。本轮首跑当场踩到,留此注防下一个人再踩。
            with psycopg.connect(_build_pg_conn_str(), row_factory=dict_row) as conn:
                # 棘轮在**写入之前**判(写进去再判就晚了)· 判据唯一实现在 src.db.mainline_scout
                blocked = check_cross_round_ratchet(
                    conn,
                    concept_key=concept_key,
                    eval_date=ev_date,
                    verdict=verdict,
                    verdict_reason=verdict_reason,
                    source_task=source_task,  # `#609` · 识别「刷新自己那档」,上一档定义与 append 同一函数
                )
                # #964 · 概念身份(同一代码只许挂一把活键)· 判据唯一实现在 src.db.mainline_scout
                blocked = blocked or check_concept_identity(
                    conn, concept_key=concept_key, metrics=metrics
                )
                if blocked:
                    raise MCPServerError(
                        component="mcp/record-decision",
                        operation="record_scout_eval",
                        root_cause=blocked,
                    )
                out = append_scout_eval(
                    conn,
                    concept_key=concept_key,
                    eval_date=ev_date,
                    source_task=source_task,
                    verdict=verdict,
                    verdict_reason=(verdict_reason or "").strip() or None,
                    metrics=metrics,
                )
                conn.commit()
                # #1242(R7 ③ · 2026-11-16):理由点名了概念代码而覆盖面没收 ⇒ 回执提示(只提示不拒 · 判法 mainline_scout 一处)
                from src.db.mainline_scout import covered_codes_hint

                hint = covered_codes_hint(verdict_reason, metrics)
                return {**out, "covered_codes_hint": hint} if hint else out
        except MCPServerError:
            raise
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_scout_eval",
                root_cause=str(e),
            ) from e
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_scout_eval",
                root_cause=f"PG 写入失败 · {type(e).__name__}: {e}",
            ) from e

    # ── DEC-338 · 夜里判断栏写口(W3 建表与读写函数 · 本工具只接 MCP · W0-SPEC §1.6)──
    @server.tool(
        name="record_card_judgement",
        description=(
            "夜里写给白天看的判断栏(规则键 court.hard_fact_and_thesis · W0-SPEC §1.6)。"
            "kind='line'(研判场 mainline_review 写 · object_key = 规范线键 reason:<词>):fields = {strong_if: [条件句≥1], "
            "weak_if: [条件句≥1], counter: 一条最强反方, roles?: [{code, role ∈ leader/front/core/follower}], attack?: 明日主攻(判断不是授权)}。"
            "kind='stock'(庭 daily_council 写 · object_key = 6 位票码):fields = {thesis: 一句论点, review_point: 条件句或句列 ≥1, "
            "line_key?: reason:<词>(复核点引了 line.* 必填)}。🔴 复核点 review_point = 改名前的 dead_line(论点死线):到了执行官必答重判"
            "(引当下读数 · 继续做或放弃),不是到了就弃;旧键 dead_line 照收(存成 review_point · 回执 warnings 一句)· 两个键只许带一个 · "
            "读口两个键都出(规则键 night.review_point)。线卡 weak_if 的含义同样是复核点(字段名不变)。条件句只许引读数字典里源在线表 / 成员表的键:"
            "`<键> <比较符> <值> [@HH:MM]`(例 `line.n_sealed >= 5 @10:00`)· 编不成条件的句子拒收并点名第几句;"
            "票的读数键(stock.*)最早 `@09:31`(成员表没有竞价那一拍 · 只有 stock.pct_change 收 `@09:25`);"
            "状态型条件(值是状态词 / 代码 / 角色)不写时刻 = 按收盘那一拍判(带当天第一次成立的时刻)· 数值与形态不写时刻 = 当天任一拍成立即成立。"
            "service_date = 这张卡服务的交易日(缺省 = 庭日之后第一个交易日 —— 夜链跨午夜也是同一天:北京 18:00 前按昨晚那一庭算)。同一天同一对象重写 ⇒ 覆盖并清掉旧的结算。"
            "线卡带 roles 时回执 stock_cards = {already 已有夜版票卡的, queued 还没有、已进补建队列的, built: [], failed: []}:"
            "写口不当场建票卡(台账 #1291 · 当场建会超时),缺的由本地作业 object_cards_backfill 补(北京 20:00 ~ 次日 09:20 每 2 分钟 · "
            "20:00 之后只补明天起的服务日 · 整份夜版还没建的服务日不补零散票卡),warnings 一句说哪几只、什么时候能有"
            "(整份夜版没建 ⇒ 等下一次整份建卡 · 作业窗外 ⇒ 北京 20:00 才再开 · 补建失败 ⇒ 连败拍数与原因 · 否则大约多久);"
            "补齐前读这几只的票卡得「无这张卡」(读口 missing_note 同一套说法)⇒ 硬事实先查 query_redflags 与近 7 日公告。"
            "庭写票卡时该票没有夜版卡 ⇒ 判断栏照收,它同样进补建队列(warnings 带一句)。"
            "kind='line' 时回执另有 line_card = already(这条线这个服务日已有夜版线卡)/ queued(没有 —— 不在主线页前十 / 升温线 · "
            "整份建卡的线名单与补建作业都会收它 · 线卡在前补 · warnings 同一套一句 · 第二轮 R11)。"
        ),
    )
    def record_card_judgement(
        kind: str,
        object_key: str,
        fields: dict[str, Any],
        task_id: str,
        service_date: str | None = None,
    ) -> dict[str, Any]:
        from src.db.card_judgement import JudgementError, write_judgement

        allowed = CARD_JUDGEMENT_WRITERS.get(str(kind or ""))
        if allowed is None:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_card_judgement",
                root_cause=f"kind ∈ {sorted(CARD_JUDGEMENT_WRITERS)}(收到 {kind!r})",
            )
        if str(task_id or "") not in allowed:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_card_judgement",
                root_cause=f"kind='{kind}' 只收 task_id ∈ {sorted(allowed)}(收到 {task_id!r} · 研判场写线卡、庭写票卡)",
            )
        try:
            if service_date:
                sd = _date_t.fromisoformat(str(service_date)[:10])
            else:
                # 🔴 缺省 = 庭日之后第一个交易日(夜链跨午夜:00:10 写的卡与 23:00 写的卡服务同一天 · 不用 today_cn()+1)
                from src.mcp_shared.trading_session import night_service_date

                sd = night_service_date()
            with psycopg.connect(_build_pg_conn_str()) as conn:
                out = write_judgement(
                    conn,
                    service_date=sd,
                    kind=str(kind),
                    object_key=str(object_key),
                    fields=dict(fields or {}),
                    by_task=str(task_id),
                )
                conn.commit()
            return {
                **out,
                "service_date": str(out.get("service_date")),
                "written_at": str(out.get("written_at")),
            }
        except JudgementError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_card_judgement",
                root_cause="判断栏拒收:"
                + " · ".join(str(p) for p in (getattr(e, "problems", None) or [e])),
            ) from e
        except ValueError as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_card_judgement",
                root_cause=str(e),
            ) from e
        except psycopg.Error as e:
            raise MCPServerError(
                component="mcp/record-decision",
                operation="record_card_judgement",
                root_cause=f"PG 写入失败 · {type(e).__name__}: {e}",
            ) from e

    return server


#: 判断栏写口的任务白名单(W0-SPEC §1.6:研判场写线卡 · 庭写票卡)
CARD_JUDGEMENT_WRITERS: dict[str, frozenset[str]] = {
    "line": frozenset({"mainline_review"}),
    "stock": frozenset({"daily_council"}),
}


# ────────────────────────────────────────────────────────────
# 7 · CLI entry(stdio MCP 启动)
# ────────────────────────────────────────────────────────────


# ⚠️ DEC-132 §19 防复发(2026-06-16 · 事故A 治本)· record_decision INSERT 写的列(单一清单)
#   必须与上方 `INSERT INTO decisions (...)` 列表保持同步(双向 parity 守护:
#   tests/integration/test_dec132_schema_parity.py::test_insert_sql_columns_match_constant_bidirectional
#   解析真实 INSERT SQL 列清单断言 == 本常量 · 加列忘改另一处 CI 即 fail · 审计 B1-01/G-02 补)·
#   启动自检拿它核对 DB 真有这些列 → catch「migration drop 列但运行中旧 MCP 代码仍写」错位窗
#   (2026-06-15 事故A:0078 drop override_constraint,旧代码仍 INSERT → 静默全失败 15h40m)。
_DECISIONS_INSERT_COLUMNS: tuple[str, ...] = (
    "decision_date",
    "stock_code",
    "action_type",
    "confidence",
    "reasons",
    "falsification",
    "source",
    "domain",
    "cowork_output_link",
    "calibrated_by_history",
    "data_freshness_layer",
    "source_chain",
    "task_id",
    "candidate_source",
    "direction_key",
    "entry_stage_at_decision",
    "link_role_at_decision",
    "parent_decision_id",
    "thesis_statement",
    "pillars",
    "risks",
    "catalysts",
    "scorecard",
    "decision_quality_score",
    "data_timeliness_snapshot",
    "similar_cases_count",
    "similar_win_rate",
    "annualized_expected_return",
    "target_prices",
    "benchmark_snapshot",
    "stop_loss_trigger",
    "max_drawdown_threshold",
    "brinson_allocation_pct",
    "brinson_stock_pct",
    "brinson_timing_pct",
    "brinson_sector_pct",
    "prior_confidence",
    "posterior_confidence",
    "bayes_factor",
    "ff5_exposures",
    "quality_factor",
    "liquidity_factor",
    "contrarian_ratio",
    "consensus_score",
    "bias_flags",
    "actually_executed",
    "execution_gap_reason",
    "outcome_score",
    "position_before",
    "position_after",
    "account_snapshot",
    "analysis_hours",
    "sell_dimension_scores",
    "decision_score",
    "financing_net_return",
    "t1_return",
    "t5_return",
    "t20_return",
    "t1_alpha",
    "t5_alpha",
    "t20_alpha",
    "update_log",
    "t60_pnl_pct",
    "t120_pnl_pct",
    "t250_pnl_pct",
    "fetched_at",
    "age_seconds",
    "freshness_grade",
    "account_id",
    "over_envelope",
    "confidence_color",
    "ev_computed",  # ⚠️ DEC-198 起停写恒 None(列保留历史可读)
    "rr_computed",  # DEC-198 · 系统侧 RR 复算对账锚(_compute_rr_advisory 填 · LLM 不传)
    "rr_detail",  # DEC-198 · RR 三价明细 jsonb(同上)
    "realize_window_td",  # 2026-08-29 · 兑现窗口(交易日 · 买入侧必填 · 闸门 15)
    "realize_basis",  # 2026-08-29 · 兑现依据四选一(退出纪律跟它走)
    "realize_deadline",  # 2026-08-29 · 到期日(系统按交易日历派生 · LLM 不传)
    # DEC-163 批 1(2026-07-12 · 0094)· 度量卫生 3 列(decision_class 映射矩阵 /
    #   target_position_pct 下注单目标权重 / disconfirming_evidence 反向证据门落库)
    "decision_class",
    "target_position_pct",
    "disconfirming_evidence",
    # DEC-170 W2(2026-07-25 · 0102)· U5 冷却门 2 列 + U3 折价明细 1 列
    "incremental_evidence",
    "same_day_seq",
    "ev_position_discount",
    # DEC-171 批1⑧(2026-08-01 · 0107)· 幂等键(可空 · 旧链 NULL · 新链 spec 必传)
    "idempotency_key",
    # 0139(2026-08-16 · 阶段 2 线B 首项)· 机械目标权重对账 5 列
    #   前 4 列代码层查 shortlist_daily 填 · size_deviation_reason 仓位说明(选填 · 五行买入写口用 risk.size_note 代填)
    "size_hint",
    "sizing_basis",
    "sizing_binding",
    "size_deviation",
    "size_deviation_reason",
    # 🔴 DEC-218 D5 / D7(2026-09-04):`holding_horizon` 与 `line_override_reason` 两列**停写**
    #   (历史列冻结 · 新行 NULL · contract 另开迁移 · 铁律 35);INSERT 与本常量同批去掉。
    # 🔴 DEC-340(2026-11-24):`position_role` 同款停写(历史列冻结 · 新行为空 · CHECK 与列不动);
    #   入参、INSERT 列 / 占位符 / 取值与本常量同批去掉。
    # DEC-203 #276④(2026-08-29 · 0178)· 做T 隔离契约:做T 腿盈亏单独记账、
    #   不进母单兑现命中率统计、不改母单的 realize_window_td/realize_basis
    "t_isolated",
    "t_parent_decision_id",
    # DEC-262 C1(2026-10-02 · 0282)· 候选裁决 observe / reject 的结构化证伪 + 解判读数(两库 0282 已 apply 后才加本行)
    "verdict_falsifier",
    "observe_resolver",
    # DEC-218 D0(2026-09-04 · 0222 · 步 3b)· 主力周期段四态(CHECK ck_decisions_cycle_phase ·
    #   闸门 20 核一致性 · 买入类必 = early_markup · 生产库 0222 apply 后才加本行[事故 A 顺序])
    "cycle_phase",
    # DEC-289 P6 / W12(2026-10-16 · 0308)· 推翻协议两列(生产库 0308 apply 后才加本行 · 事故 A 顺序)
    "override_of",
    "override_basis",
    # ⚠️ 审计批4(I3-03)· Hook-era 死列 routine_source/hook_source/multi_session_id 停写移除
    #   (expand/contract 步1 · DB 列暂留待独立 DROP 窗口 · 见 DecisionInput 该段注释)
)


def check_schema_code_parity_at_startup() -> list[str]:
    """启动自检:核对 record_decision INSERT 写的列在 DB `decisions` 表是否都存在。

    DEC-132 §19 防复发(2026-06-16 · 事故A 治本)· 返回缺失列清单(空=对齐)。
    drift → logger.critical(loud · 部署后重启即暴露 schema-code 错位)· 非 fatal(不 brick server ·
    避免 information_schema 瞬时失败误杀 · 真正预防是铁律35 expand/contract + 原子部署)。
    """
    from src.db.db_safety import missing_columns

    try:
        with psycopg.connect(_build_pg_conn_str()) as conn:
            missing = missing_columns(conn, "decisions", _DECISIONS_INSERT_COLUMNS)
    except Exception as e:  # noqa: BLE001 · 自检失败不阻断启动(只读探针 · 防呆不改变正常行为)
        logger.warning(f"record_decision schema 自检跳过(连库失败 · {type(e).__name__}: {e})")
        return []
    if missing:
        logger.critical(
            "[DEC-132 §19 schema-code 漂移] record_decision INSERT 写的列在 DB decisions 表缺失:"
            f"{missing} · 极可能 migration drop 了列但本 MCP 代码未同步 → 写入将 UndefinedColumn 全失败。"
            "立即对齐代码/schema + 重启本 server(铁律35 · 2026-06-15 事故A 同型)。"
        )
    else:
        logger.info(f"record_decision schema 自检通过 · {len(_DECISIONS_INSERT_COLUMNS)} 列全对齐")
    return missing


def main() -> None:
    """stdio MCP entry · 跟既有 11 server 同款.

    显式 transport='stdio'(审计 Agent 3 真核 P1-1 钦定 · 跟 china-market-mcp/server.py
    + hk-market-mcp/server.py 等既有 11 wrapper 完全一致)。
    """
    # DEC-132 §19 防复发:启动即核对 schema-code 一致性(drift loud log · 非 fatal)
    check_schema_code_parity_at_startup()
    server = build_record_decision_server()
    server.run("stdio")


if __name__ == "__main__":
    main()
