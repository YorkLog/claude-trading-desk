"""decision_winrate_strata 表 PG 访问层(DEC-109 Phase 5 · 2026-06-02)

模块定位:
- 学习闭环证伪仪器的持久层 · EOD job(src/fetch/winrate_strata.py)写多行 · MCP query_winrate_strata 读
- 跟 src/db/early_footprint_scores.py(独立表 · 无 view · bulk upsert + 多行读)范式一致

设计取舍:
- 独立表 decision_winrate_strata(无 view · 铁律33 N/A)· 红线 2(不提前抽象)
- (score_date, stratum_dim, stratum_value, tn_field) PK · upsert 幂等(同日重跑安全)
- 纯持久化 · 分层计算逻辑在 winrate_strata.py(rule_engine 0 LLM · 铁律30)· verdict 派生在 analytics

红线落实:
- 读 helper:空表 → []/None(自然)· **DB 错传播让 MCP wrap ToolError**(L6 不裸返 [])
- 红线 7:无 anthropic/openai · 纯 SQL

⚠️ DEC-109 Phase 5 钦定(2026-06-02)· 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-109-*.md
"""

from __future__ import annotations

import datetime as _dt
import decimal as _decimal
from typing import Any, cast

from src.core.time_utils import _CN_TZ, court_day
from src.db.pool import db_session

# 双层对齐:本元组 ↔ migration 0038 CHECK(+0042 扩 3 维 DEC-111 U3 · +0076 扩 2 维 DEC-128)
# 守护 test_check_constraints_match_python_tuples(2026-06-12 修双向集合相等 · 治单向 ⊆ 盲区:
# 0076 扩 CHECK 到 10 值而本镜像漏扩 → 16:15 首跑 ValueError 'regime' · 断网补跑时抓获)
# 🔴 人群面(0229 · `pending_work #369` ·用户2026-09-08 拍板)——**与 `stratum_dim` 正交**。
# 本表是单维分层(PK 里只有一个 dim),`action_type` 虽然自己是一维,却答不了
# 「**买入类里**的 pre5 桶长什么样」——那要 `pre5_bucket × action_type` 的交叉。
# ⇒ 加一个正交的人群维,让同一套 dim × value 在两个人群上各存一行。
#   `all`      = 全部决策类型(历史语义 · 存量行全在这里 · 读旧数据行为不变)
#   `buy_side` = `action_type ∈ (buy, conditional_buy, add)`
# ⚠️ **三份镜像**:本元组 ↔ migration 0229 CHECK `ck_winrate_strata_population` ↔ 写侧两轮 compute。
# 🔴 DEC-243 D1.3(2026-09-25 · 0267)· 第三个人群 `mechanical_prerank` = 庭前机械预裁行(`decisions.source='mechanical'`)。
#   它们**不进** `decision_observations` 视图 ⇒ `all` / `buy_side` 结构上看不见;写侧对原表按 source 单独取行
#   (`winrate_strata._FETCH_MECHANICAL_SQL` · 不聚合)只算这一个人群。要念的是「预裁 rank 桶 × t5」—— 只念趋势不裁(DEC-239 D9 附注)。
POPULATIONS: tuple[str, ...] = ("all", "buy_side", "mechanical_prerank")
#: 机械预裁人群的 source 值(与 `decision_observations.MECHANICAL_SOURCE` 同值 · 守卫钉)
MECHANICAL_POPULATION = "mechanical_prerank"
#: `buy_side` 的口径 —— 与 `winrate_strata._SQL` 里既有的「系统买入」同源,**不发明第二个口径**
#: (那条 SQL 已在用 `action_type IN ('buy','conditional_buy')`;本维多收 `add`,
#:  因为加仓也是买入侧下注,立闸那 97 笔的口径含它)。
BUY_SIDE_ACTIONS: frozenset[str] = frozenset({"buy", "conditional_buy", "add"})

STRATUM_DIMS: tuple[str, ...] = (
    "entry_stage",  # 早期 vs 主流(candidate_pool.entry_stage)
    "link_role",  # 龙头早期 vs 跟随(active_directions.key_stocks lead-lag)
    "position_role",  # 确信梯队(decisions.position_role)· 🪦 DEC-340 写方退役 · 历史维(只历史行落层 · 维名与 CHECK 不动)
    "confidence_bucket",  # 信心校准(decisions.confidence 分桶)
    "action_type",  # 动作分布(decisions.action_type)
    "direction_key",  # DEC-111 U3 · 产业方向血缘(decisions.direction_key → active_directions · lead-lag edge)
    "candidate_source",  # DEC-111 U3 · 推荐来源(漏斗 vs ad-hoc 归因)
    "task_id",  # DEC-111 U3 · 产出任务(漏斗集 vs 持仓集 · 验证漏斗推荐 alpha vs ad-hoc)
    "holding_horizon",  # ⚠️ DEC-128 第 9 维(2026-06-12 · 0076)· 分轨胜率(原 EV 闸赔率真值与 t1 阶梯判据两个读方已双双退役[DEC-198/DEC-183]· 现 report-only 证伪仪器)
    "regime",  # ⚠️ DEC-128 第 10 维(2026-06-12 · 0076)· composite_stance point-in-time(防牛市校准熊市误导)
    # 🔴 DEC-203 第 11 维(2026-08-29 · 0178)· 兑现依据 —— 退出纪律与信封归属都跟它走,
    #    分层也跟着它走。**三轨旧分层(holding_horizon)不作废**(§3.5),两套并行积累。
    "realize_basis",
    # 🔴 DEC-208 第 12 维(2026-08-31 · PLAN 1.2 补登记 · 拍板 2026-09-02 DEC-210)·
    #    资金博弈角色 `campaign_role`(与 link_role 的产业链位置正交)= `hot_money_vehicle`
    #    那一轮改动的**验收仪器**,读 `tn='t1'` 那一档(打板吃 T+1~T+3,拿 t20 评价是
    #    指标与玩法错配)。写侧 `winrate_strata._stratum_values_for_row` 早已产它,
    #    **这份镜像漏登记** ⇒ 2026-09-01 起 16:15 整 job 抛 ValueError 死、无快照。
    #    ⚠️ 三份镜像:本元组 ↔ migration CHECK `ck_winrate_strata_dim` ↔ 写侧产出维。
    #       加维必须三处同批改,少一处的形态实测过两次(0076 'regime' / 本次)。
    "campaign_role",
    # 🔴 DEC-212 §1.4 第 13~15 维(2026-09-03 · 0212 · B 轮总控登记 · W3-A 3.14 产出)·
    #    追高闸 / 点火资格的**常驻量尺**:买前 5 日涨幅桶 / 买前 20 日涨幅桶 / 距点火交易日桶。
    #    审计读数(lane-L11 M11):pre5 >+15% 桶 t20 −16.5 / win 10%,<−5% 桶 +10.1 / win 76%;
    #    距点火 0~3 日负、4~10 日 +5.3(win 75%)、21~60 日 −16 ⇒ 周会按这三维念趋势(只提案 · 改阈值人拍板 ·
    #    DEC-226 起无到期复核)。写侧只迭代 `_stratum_values_for_row`
    #    产出的维 ⇒ 登记而未产出 = 不落行(不是空行);三份镜像:本元组 ↔ 0212 CHECK ↔ 写侧产出。
    "pre5_bucket",
    "pre20_bucket",
    "dist_ignition_bucket",
    # 🔴 2026-09-23 周会 §5.6 ②(用户拍板)· 第 16~17 维 · migration 0257 CHECK 同批(四份镜像:本元组 · CHECK · 写侧产出 · MCP 读口 Literal)
    "ignition_source",  # F0 来源串切词(点火席 / 主线直通 / 市场主线 / 涨停结构 / LHB聚焦 / user_self …)· 一票多值各计一次
    "ignition_kind",  # t1_qualifier_daily.ignition_kind(ladder / limit_wave / catalyst_direct / theme_news / mainline_member_surge)
    # 🔴 DEC-243(2026-09-25 · 0267)第 18 维 · 三份镜像:本元组 ↔ 0267 CHECK ↔ 写侧 `_stratum_values_for_row`(+ MCP Literal)
    #    🪦 原第 19 维(挑战前后信心差桶 · D9.2)随 DEC-316 挑战子代理退役撤 · 迁移 0321 同批收窄 CHECK 并删该维快照行
    "prerank_rank_bucket",  # D1.3 · 庭前机械预裁名次桶(`1~N` / `N+1~30` / `>30` · N=COURT_RULE_TOP_N)· 机械行与庭行都点亮
    # 🔴 DEC-261(2026-10-02 · 0280)第 20~21 维 · 博弈状态表派生量「上线即配一张可为假的分层」(方案 §9.3 原则 ③)
    #    买前(≤ 决策日最近一行 `stock_game_state_daily`)有效换手桶 / 20 日边际买方身份 · 写侧 `winrate_strata._attach_game_state`
    "eff_turnover_bucket",
    "buyer_20d",
    # 🔴 #860(2026-10-12 · 周会 10-11 拍板清单第 2 题)第 22 维 · 点火驱动源(relay / first_board / volume_breakout /
    #    anchor_reached / mainline_member_surge · `ignition.IGNITION_DRIVING_SOURCES`)· 与 F0 来源串 `ignition_source` 并列。
    #    四份镜像:本元组 ↔ CHECK `ck_winrate_strata_dim`(迁移随本批交付)↔ 写侧 `_stratum_values_for_row` ↔ MCP 读口 Literal。
    #    库 CHECK 未升级前写侧 `filter_strata_by_db_check` 只挡这一维、其余照写(不会整 job 死)。
    "ignition_driver",
)
#: ⚠️ `promise` **不是 tN 窗** —— 它问「你承诺的窗口内价格到没到目标」,窗长逐笔不同
#: (T=3 与 T=60 各按各的算)。固定 t20 窗**测不了**这件事,那正是 DEC-119 §100
#: 承诺 82 天没接上的原因:**没有自报窗口,就没有可被证伪的承诺**。
TN_FIELDS: tuple[str, ...] = ("t1", "t5", "t20", "promise")

# 🔴 数据纪元(DEC-259 · 0279 · 批 2 B1 · 2026-10-02)—— 与 `population` 一样是**正交**的切面,不是 dim。
#   DEC-230 2026-09-17 晚切 iFinD 单一主源;此前是「缺陷期」(很多数据 09-08 才第一次接通)。
#   拿缺陷期样本当判据依据被 DEC-226 / DEC-233 Q4 否过 ⇒ 记分**默认只读 post 段**,pre 段单独看、不混算。
#   `all` = 历史语义(存量 21k 行全在这里 · 读旧序列行为不变)· `pre_0917` = 庭日 < 09-17 · `post_0917` = 庭日 ≥ 09-17。
#   ⚠️ 三份镜像:本元组 ↔ 0279 CHECK `ck_winrate_strata_data_era` ↔ MCP `WinrateStrataInput.data_era` Literal
#      (守卫 `tests/unit/test_dec259_criteria_five_pieces.py`)。写侧每个人群算三段(`winrate_strata.run_winrate_strata`)。
#: 🔴 DEC-332 ⑤(2026-11-11 · 总控定「两条轴 · 段可重叠」):第四段 `auto_fill` = 庭日 ≥ 2026-11-11(11-11 夜庭 → 11-12 第一个
#:   执行官直接成交的交易日 · `src/core/exec_era.py`)量的是**执行轴**;`post_0917` 量的是**数据源轴**(庭日 ≥ 09-17 一直往后 · 语义
#:   与默认都不变)⇒ 庭日 ≥ 11-11 的行**两段都进**(与 `all` 和其余各段重叠是同一种关系)· 各段不相加 · 记分默认 post_0917 ·
#:   看直接成交期单独传 auto_fill(四份镜像:本元组 ↔ 0279 / 0331 CHECK ↔ MCP Literal ↔ 写侧)
# rule:score.data_era
DATA_ERAS: tuple[str, ...] = ("all", "pre_0917", "post_0917", "auto_fill")
#: 记分默认读的纪元(B1:所有记分默认 post_0917)
DEFAULT_DATA_ERA = "post_0917"
#: 纪元边界 = **庭日**(18:00 北京翻转 · `time_utils.court_day` 同一口径)。09-17 夜链是第一场读 iFinD 的庭。
ERA_BOUNDARY_COURT_DAY = _dt.date(2026, 9, 17)


def data_era_of(decision_at: _dt.datetime | _dt.date | None) -> str | None:
    """一笔决策落哪个纪元 · 按**庭日**切(aware datetime → 北京 → 18:00 翻转)· 给不出返 None(不猜).

    naive datetime 按北京读;只给 date 的按当日庭日读(白天两槽 / 盘中决策的 decision_date 自己就是北京日)。
    """
    if decision_at is None:
        return None
    if isinstance(decision_at, _dt.datetime):
        dt = decision_at if decision_at.tzinfo else decision_at.replace(tzinfo=_CN_TZ)
        cd = court_day(dt.astimezone(_CN_TZ))
    else:
        cd = decision_at
    return "post_0917" if cd >= ERA_BOUNDARY_COURT_DAY else "pre_0917"


def court_day_of(decision_at: _dt.datetime | _dt.date | None) -> _dt.date | None:
    """决策时刻 → 庭日(与 `data_era_of` 同一口径 · 给不出返 None)."""
    if decision_at is None:
        return None
    if isinstance(decision_at, _dt.datetime):
        dt = decision_at if decision_at.tzinfo else decision_at.replace(tzinfo=_CN_TZ)
        return court_day(dt.astimezone(_CN_TZ))
    return decision_at


# rule:score.data_era
def in_auto_fill_era(decision_at: _dt.datetime | _dt.date | None) -> bool:
    """执行轴(DEC-332 ⑤):庭日 ≥ 2026-11-11 ⇒ 进 `auto_fill` 段(与数据源轴的 `post_0917` 重叠 · 一个函数只答一条轴)."""
    from src.core.exec_era import AUTO_FILL_FIRST_COURT_DAY

    cd = court_day_of(decision_at)
    return cd is not None and cd >= AUTO_FILL_FIRST_COURT_DAY


#: 🔴 DEC-272(2026-10-07 · 0288 · 量尺体检 #2)· **新尺读数并排落在同一格**(读数主口径):
#:   旧列 `win_rate_pct / avg_alpha / …` = `decisions.t{N}_alpha`(决策日收盘基 · 减沪深300)—— 语义一字不改;
#:   `*_x` 列 = `decisions.t{N}_alpha_x`(决策时刻之后第一个可成交开盘入场 · 减按总市值分档的指数 · `src.core.open_entry`)。
#:   为什么并排而不是新 tn_field:修前 / 修后同一行可比(铁律 50 ③「修前 / 修后读数并排」),主键 / CHECK / 读口 Literal 不动。
#:   `sample_n` 两尺共用(同一批决策行);`promise` 行与 0288 之前的快照 `*_x` 全为 NULL(`insufficient_x` NULL = 本格不算新尺)。
X_METRIC_COLS: tuple[str, ...] = (
    "matured_n_x",
    "win_n_x",
    "win_rate_pct_x",
    "avg_alpha_x",
    "best_alpha_x",
    "worst_alpha_x",
    "n_eff_x",
    "insufficient_x",
)

_SELECT_COLS = (
    "score_date, stratum_dim, stratum_value, tn_field, sample_n, matured_n, "
    "win_n, win_rate_pct, avg_alpha, best_alpha, worst_alpha, insufficient, n_eff, "
    # 🔴 `population` 必须在投影里(0229 · #369):读的人要能一眼看出这一行是哪个人群的 ——
    #    否则 'all' 与 'buy_side' 两行在返回体里长得一模一样,而它们的结论可能相反。
    # DEC-259 · `data_era` 同理:不投影出来,pre / post / all 三段在返回体里长得一样
    "population, data_era, computed_at, " + ", ".join(X_METRIC_COLS)
    # DEC-272 · 新尺(开盘入场 + 市值匹配)并排列
)


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    """date/datetime → ISO · Decimal → float."""
    out: dict[str, Any] = {}
    for k, v in row.items():
        if isinstance(v, (_dt.datetime, _dt.date)) or hasattr(v, "isoformat"):
            out[k] = v.isoformat()
        elif isinstance(v, _decimal.Decimal):
            out[k] = _to_float(v)
        else:
            out[k] = v
    return out


# ---------- 写入(winrate_strata job bulk upsert · 单事务 · 同日幂等)----------


def upsert_strata(rows: list[dict[str, Any]]) -> int:
    """bulk upsert 一批分层胜率 · ON CONFLICT (PK) DO UPDATE(同日重跑幂等)

    每行 dict 必含:score_date / stratum_dim / stratum_value / tn_field / sample_n / matured_n / insufficient
    可选:win_n / win_rate_pct / avg_alpha / best_alpha / worst_alpha / **n_eff** / population(缺省 all)/ data_era(缺省 all)
    ⚠️ `n_eff`(有效独立样本数)是 `insufficient` 的**判据来源**(pending_work#143)——
    `matured_n` 数的是行数,同日同批产的多行在它眼里是多个样本,实际只是一个判断。
    两个数并列存:「名义 17 / 有效 1.0」比只留一句「样本不足」信息多。

    Python 层 fail-fast(镜像 0038 DB CHECK · 早抛清晰 ValueError):
    - stratum_dim ∈ STRATUM_DIMS · tn_field ∈ TN_FIELDS · sample_n/matured_n ≥ 0

    空 list → 返 0(不开连接)。返回写入行数。
    """
    if not rows:
        return 0

    sql = """
        INSERT INTO decision_winrate_strata
            (score_date, stratum_dim, stratum_value, tn_field, sample_n, matured_n,
             win_n, win_rate_pct, avg_alpha, best_alpha, worst_alpha, insufficient,
             n_eff, population, data_era, computed_at,
             matured_n_x, win_n_x, win_rate_pct_x, avg_alpha_x, best_alpha_x,
             worst_alpha_x, n_eff_x, insufficient_x)
        VALUES (%(score_date)s, %(stratum_dim)s, %(stratum_value)s, %(tn_field)s,
                %(sample_n)s, %(matured_n)s, %(win_n)s, %(win_rate_pct)s,
                %(avg_alpha)s, %(best_alpha)s, %(worst_alpha)s, %(insufficient)s,
                %(n_eff)s, %(population)s, %(data_era)s, NOW(),
                %(matured_n_x)s, %(win_n_x)s, %(win_rate_pct_x)s, %(avg_alpha_x)s,
                %(best_alpha_x)s, %(worst_alpha_x)s, %(n_eff_x)s, %(insufficient_x)s)
        ON CONFLICT (score_date, stratum_dim, stratum_value, tn_field, population, data_era) DO UPDATE SET
            sample_n = EXCLUDED.sample_n,
            matured_n = EXCLUDED.matured_n,
            win_n = EXCLUDED.win_n,
            win_rate_pct = EXCLUDED.win_rate_pct,
            avg_alpha = EXCLUDED.avg_alpha,
            best_alpha = EXCLUDED.best_alpha,
            worst_alpha = EXCLUDED.worst_alpha,
            insufficient = EXCLUDED.insufficient,
            n_eff = EXCLUDED.n_eff,
            matured_n_x = EXCLUDED.matured_n_x,
            win_n_x = EXCLUDED.win_n_x,
            win_rate_pct_x = EXCLUDED.win_rate_pct_x,
            avg_alpha_x = EXCLUDED.avg_alpha_x,
            best_alpha_x = EXCLUDED.best_alpha_x,
            worst_alpha_x = EXCLUDED.worst_alpha_x,
            n_eff_x = EXCLUDED.n_eff_x,
            insufficient_x = EXCLUDED.insufficient_x,
            computed_at = NOW()
    """
    written = 0
    with db_session() as conn:
        for r in rows:
            dim = str(r.get("stratum_dim") or "")
            if dim not in STRATUM_DIMS:
                raise ValueError(f"stratum_dim 必须 ∈ {STRATUM_DIMS} · 收到 {dim!r}")
            tn = str(r.get("tn_field") or "")
            if tn not in TN_FIELDS:
                raise ValueError(f"tn_field 必须 ∈ {TN_FIELDS} · 收到 {tn!r}")
            # 🔴 `population`(0229 · #369)· 不传 = 'all'(历史语义)—— **刻意给缺省而不是必填**:
            #    本函数有多个调用方,必填会让漏改的那个当场炸;而缺省成 'all' 与它们的原语义完全一致。
            #    ⚠️ 但追高 / 点火资格的校准读的是 'buy_side'(周会 · DEC-226 起只念趋势),**写方漏产那一半 = 周会无数可读**
            #    ⇒ 由 `winrate_strata` 的两轮 compute + `tests/unit/test_strata_population.py` 钉住。
            pop = str(r.get("population") or "all")
            if pop not in POPULATIONS:
                raise ValueError(f"population 必须 ∈ {POPULATIONS} · 收到 {pop!r}")
            # DEC-259 · 纪元缺省 'all'(历史语义)—— 与 population 同理:缺省让漏改的调用方语义不变
            era = str(r.get("data_era") or "all")
            if era not in DATA_ERAS:
                raise ValueError(f"data_era 必须 ∈ {DATA_ERAS} · 收到 {era!r}")
            sample_n = int(r.get("sample_n") or 0)
            matured_n = int(r.get("matured_n") or 0)
            if sample_n < 0 or matured_n < 0:
                raise ValueError(f"sample_n/matured_n 必须 ≥ 0 · 收到 {sample_n}/{matured_n}")
            value = str(r.get("stratum_value") or "")
            if not value:
                raise ValueError("stratum_value 必须非空")
            conn.execute(
                sql,
                {
                    "score_date": r["score_date"],
                    "stratum_dim": dim,
                    "stratum_value": value,
                    "tn_field": tn,
                    "population": pop,
                    "data_era": era,
                    "sample_n": sample_n,
                    "matured_n": matured_n,
                    "win_n": r.get("win_n"),
                    "win_rate_pct": r.get("win_rate_pct"),
                    "avg_alpha": r.get("avg_alpha"),
                    "best_alpha": r.get("best_alpha"),
                    "worst_alpha": r.get("worst_alpha"),
                    "insufficient": bool(r.get("insufficient", True)),
                    # None = 拿不到交易日历/日期 ⇒ 判据已退回行数(诚实缺省,不编造)
                    "n_eff": r.get("n_eff"),
                    # DEC-272 · 新尺并排列 · 不传 = NULL(promise 行 / 只算旧尺的调用方 —— 「本格不算新尺」)
                    **{c: r.get(c) for c in X_METRIC_COLS},
                },
            )
            written += 1
    return written


# ---------- 只读查询(空表 → [] · DB 错传播 · MCP wrap ToolError L6)----------


def query_strata(
    stratum_dim: str | None = None,
    tn_field: str = "t1",
    score_date: _dt.date | None = None,
    population: str = "all",
    data_era: str = DEFAULT_DATA_ERA,
) -> list[dict[str, Any]]:
    """查某计算日的分层胜率 · score_date=None → 最新一批(MAX(score_date))。

    - 🔴 **`data_era` 默认 `post_0917`(DEC-259 · B1)**:记分默认只读 iFinD 单一主源之后的庭日;
      要看缺陷期传 `pre_0917`,要看老序列传 `all`。三段**不相加**(同一笔只落 all + 它自己那一段)。

    - stratum_dim=None → 全维度 · tn_field 默认 t1
    - 🔴 **`population` 默认 `'all'`(0229 · `#369`)** —— 与本函数的历史行为一致
      (此前表里只有一个人群,加维后不传就还是那一个)。
      **但读追高 / 点火资格的校准必须显式传 `'buy_side'`**(周会念 · DEC-226 起无到期复核):立闸依据是
      **97 笔系统买入**,而 `'all'` 面把 observe / hold / sell 全算进去 ⇒ 拿它读等于比两个总体
      (现查 pre5 两桶差仅 1.6pp ≪ MDE 17.1)。不传就默认 `'all'` 是刻意的**向后兼容**,
      不是「默认就对」—— 读的人要自己答「我这次问的是哪一批决策」。
    空表自然返 [] · DB 错**传播**(MCP wrap MCPServerError · L6 不裸返 []伪造)。
    """
    if population not in POPULATIONS:
        raise ValueError(f"population 必须 ∈ {POPULATIONS} · 收到 {population!r}")
    if data_era not in DATA_ERAS:
        raise ValueError(f"data_era 必须 ∈ {DATA_ERAS} · 收到 {data_era!r}")
    where = [
        "score_date = COALESCE("
        "%(score_date)s, (SELECT MAX(score_date) FROM decision_winrate_strata))",
        "tn_field = %(tn_field)s",
        "population = %(population)s",
        "data_era = %(data_era)s",
    ]
    params: dict[str, Any] = {
        "score_date": score_date,
        "tn_field": tn_field,
        "population": population,
        "data_era": data_era,
    }
    if stratum_dim:
        where.append("stratum_dim = %(stratum_dim)s")
        params["stratum_dim"] = stratum_dim
    sql = (
        f"SELECT {_SELECT_COLS} FROM decision_winrate_strata "
        f"WHERE {' AND '.join(where)} "
        "ORDER BY stratum_dim, stratum_value"
    )
    with db_session() as conn, conn.execute(sql, params) as cur:
        return [_serialize_row(cast(dict, r)) for r in cur.fetchall()]


def query_strata_series(
    stratum_dim: str,
    stratum_value: str,
    tn_field: str = "t1",
    days_back: int = 90,
    population: str = "all",
    data_era: str = DEFAULT_DATA_ERA,
) -> list[dict[str, Any]]:
    """单层胜率时序(看 edge 漂移)· 近 days_back 天每个 score_date 一行 · 升序。

    DEC-259 · 时序也要钉人群与纪元,否则同一 (dim, value, tn) 每个 score_date 有 3×3 行,时序会抖成锯齿。
    空表自然返 [] · DB 错传播(L6)。
    """
    if data_era not in DATA_ERAS:
        raise ValueError(f"data_era 必须 ∈ {DATA_ERAS} · 收到 {data_era!r}")
    sql = (
        f"SELECT {_SELECT_COLS} FROM decision_winrate_strata "
        "WHERE stratum_dim = %(dim)s AND stratum_value = %(val)s AND tn_field = %(tn)s "
        "AND population = %(pop)s AND data_era = %(era)s "
        "AND score_date >= (CURRENT_DATE - %(days)s::int) "
        "ORDER BY score_date"
    )
    params = {
        "dim": stratum_dim,
        "val": stratum_value,
        "tn": tn_field,
        "pop": population,
        "era": data_era,
        "days": days_back,
    }
    with db_session() as conn, conn.execute(sql, params) as cur:
        return [_serialize_row(cast(dict, r)) for r in cur.fetchall()]


def count_total() -> int:
    """decision_winrate_strata 总行数(真测 verify 用)· DB 错传播."""
    with (
        db_session() as conn,
        conn.execute("SELECT COUNT(*) AS n FROM decision_winrate_strata") as cur,
    ):
        row = cur.fetchone()
        return int(cast(dict, row).get("n") or 0) if row else 0


__all__ = [
    "BUY_SIDE_ACTIONS",
    "DATA_ERAS",
    "DEFAULT_DATA_ERA",
    "ERA_BOUNDARY_COURT_DAY",
    "POPULATIONS",
    "STRATUM_DIMS",
    "TN_FIELDS",
    "X_METRIC_COLS",
    "count_total",
    "data_era_of",
    "query_strata",
    "query_strata_series",
    "upsert_strata",
]
