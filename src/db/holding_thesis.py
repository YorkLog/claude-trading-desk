"""holding_thesis 持仓论点状态机写层(DEC-163 批 2 · 0095 · 裁决一次成庭)

⚠️ DEC-163 钦定(2026-07-12 ·用户Q1 拍板)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-163-bet-pipeline-reform-2026-07-12.md §5 批 2

设计:
- 论点(thesis + kill 条件)在 r4_final 下注单一次成庭时定好 · 成为持仓后由
  morning/eod_log 通过 upsert_holding_thesis 落状态机;morning 每日只核 kill 条件,
  **不重评不重定价**(裁决权在 r4_final · 治「每天重新开庭」病根)。
- PK (account_id, code) 对齐 holdings 复合主键 · 一持仓一活论点(upsert 幂等)。
- 软校验:code 必须是该账户 active 持仓(状态机只管持仓 · 非持仓论点在 decisions
  下注单行 thesis_statement)· status='closed' 豁免此校验(平仓收尾可晚于 holdings.close)。
"""

from __future__ import annotations

import datetime as _dt
import json
import math
import re
import unicodedata
from collections.abc import Mapping
from typing import Any
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

from src.analytics.kill_dynamic_refs import frozen_dynamic_ref, parse_metric_ref
from src.core.logging import get_logger
from src.db.pool import db_session

logger = get_logger("db")

_VALID_STATUS = ("active", "killed", "closed")

_VALID_KIND = ("persistent", "one_shot")
_VALID_KC_STATUS = ("pending", "satisfied", "void")
_DUE_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_due_date(v: Any) -> str | None:
    """`due_date` → ISO 串;空 ⇒ None;非 ISO 日期 ⇒ ValueError(不猜、不转换)."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, _dt.date):
        return v.isoformat()
    txt = str(v).strip()
    if not _DUE_DATE_RE.match(txt):
        raise ValueError(f"due_date 必须是 ISO 日期 YYYY-MM-DD · 收到 {v!r}")
    try:
        _dt.date.fromisoformat(txt)
    except ValueError as e:
        raise ValueError(f"due_date 不是合法日期 · 收到 {v!r}: {e}") from e
    return txt


def due_state(kc: Mapping[str, Any], today: _dt.date) -> dict[str, Any]:
    """一条条款的到期读数(纯函数):待办 one_shot 且 `due_date` < today ⇒ `{overdue_days}`;
    待办 one_shot 没日期 ⇒ `{undated_one_shot: True}`;其余 ⇒ `{}`(不造 0,不造 False)."""
    if str(kc.get("kind") or "persistent") != "one_shot":
        return {}
    if str(kc.get("status") or "pending") != "pending":
        return {}
    dd = kc.get("due_date")
    if not dd:
        return {"undated_one_shot": True}
    try:
        due = _dt.date.fromisoformat(str(dd))
    except ValueError:
        return {"undated_one_shot": True}
    days = (today - due).days
    return {"overdue_days": days} if days > 0 else {}


def annotate_due_state(kcs: list[Any], today: _dt.date) -> list[Any]:
    """给每条条款并上 `due_state` 的键(返回新列表 · 原条款不动)."""
    out: list[Any] = []
    for kc in kcs:
        if isinstance(kc, dict):
            out.append({**kc, **due_state(kc, today)})
        else:
            out.append(kc)
    return out


#: 终态(办完 / 作废)· 读口默认不返它们,两个写口都不许把它们弄丢或拨回去(ISSUE-0902C)
_TERMINAL_KC_STATUS = ("satisfied", "void")
#: kill 条款可选 `evidence_tag`(命中时议案的离场证据类)· **镜像 `record_decision.EvidenceTagLiteral`**
#: (五值 · DEC-218 D0 第五值 `distribution` = 派发段离场 · 测试钉住两处相等)
KILL_EVIDENCE_TAGS: tuple[str, ...] = (
    "structure_break",
    "thesis_falsified",
    "valuation_excess",
    "target_reached",
    "distribution",
    # #786(2026-10-02)·用户自主操作的真实理由(做T 高抛 / 主观 / 调仓)· 镜像 record_decision.EvidenceTagLiteral
    "t_trade",
    "discretionary",
    "rebalance",
)

_RETIRED_CAPITAL_KILL_RE = re.compile(
    r"(主力|超大单|大单|北向|游资|机构).{0,12}(净流出|净流入|流出|流入)"
    r"|(净流出|净流入).{0,12}(亿|万)"
)


# ── ISSUE-0823C2(2026-09-18 · 求值口已接)· 比值表达 `metric_ref` 的写侧规范化 ──────────────
#
# 病:kill 条款把「每日变动的量」(筹码成本 / WAC / 均线)冻成一个静态价,三周后它漂了阈值不跟,
# 同一条 kill 出现两种读法。治法 = 让条款自己说「相对于哪个动态量、比例多少」:
#   `{"metric_ref": "close/weight_avg", "direction": "below", "threshold": 1.0}`
# 语法 / 分母词表 / 求值住在 `src/analytics/kill_dynamic_refs`(cost_50pct 明确拒:iFinD 不给);
# 求值在 `kill_precheck` 20:14;`kill_materialize` 对它不物化价格腿(分母每天变,腿没有固定价位)。
#
# 🔴 顺序纪律(模块头钦定):求值口 → 写口 → spec。本函数是写口那一步 —— 求值口(`kill_precheck`
#    `_evaluate_ratio_item`)已在同批接上,所以这里才敢收比值条款;倒过来接会造出「永远 clear」的静默失效。
_RATIO_DIRECTIONS = ("above", "below")


def _apply_metric_ref(item: dict[str, Any], old: Mapping[str, Any]) -> None:
    """一条条款的 `metric_ref` 规范化(原地改 · 纯函数无 IO):显式优先、否则按原文继承旧条款的.

    - 语法 / 分母词表交 `parse_metric_ref`(拒收文案指到替代品);落库一律规范形 `close/weight_avg`
    - 长形式 `close/weight_avg < 1.0` 的 op / 数翻成 `direction` / `threshold`;与显式给的冲突 ⇒ 拒
    - 比值条款**必须**有 `direction ∈ above/below`(机器不从原文猜比值方向)与 >0 的数值 `threshold`
    - `metric` 空则补 `close_price`(分子就是收盘价;`kill_precheck._classify` 先看 metric_ref,metric 只是标签)
    """
    raw = item.get("metric_ref")
    if raw in (None, ""):
        raw = old.get("metric_ref")
    if raw in (None, ""):
        return
    ref = parse_metric_ref(raw)
    explicit_dir = item.get("direction")
    if explicit_dir not in (None, "") and explicit_dir not in _RATIO_DIRECTIONS:
        raise ValueError(f"比值条款的 direction 必须 ∈ {_RATIO_DIRECTIONS} · 收到 {explicit_dir!r}")
    if (
        ref.direction is not None
        and explicit_dir not in (None, "")
        and explicit_dir != ref.direction
    ):
        raise ValueError(
            f"metric_ref 长形式 `{raw}` 的方向({ref.direction})与 direction={explicit_dir!r} 冲突 · 二选一"
        )
    direction = explicit_dir or ref.direction
    if direction in (None, "") and str(old.get("metric_ref") or "") == ref.canonical:
        direction = old.get("direction")
    if direction not in _RATIO_DIRECTIONS:
        raise ValueError(
            f"比值条款 `{ref.canonical}` 必须带 direction ∈ {_RATIO_DIRECTIONS}"
            f"(或写长形式 `{ref.canonical} < 1.0`)—— 机器不从原文猜比值的方向"
        )
    thr_raw = item.get("threshold")
    explicit_thr = thr_raw not in (None, "")
    if not explicit_thr and str(old.get("metric_ref") or "") == ref.canonical:
        thr_raw = old.get("threshold")
    if thr_raw in (None, "") and ref.value is not None:
        thr_raw = ref.value
    try:
        thr = float(str(thr_raw).strip()) if not isinstance(thr_raw, bool) else float("nan")
    except (TypeError, ValueError):
        thr = float("nan")
    if not math.isfinite(thr) or thr <= 0:
        raise ValueError(
            f"比值条款 `{ref.canonical}` 的 threshold 必须是 >0 的无量纲比值(如 1.0 / 0.95)· 收到 {thr_raw!r}"
        )
    if ref.value is not None and explicit_thr and abs(thr - ref.value) > 1e-9:
        raise ValueError(
            f"metric_ref 长形式 `{raw}` 的阈值({ref.value})与 threshold={thr_raw!r} 冲突 · 二选一"
        )
    item["metric_ref"] = ref.canonical
    item["direction"] = direction
    item["threshold"] = thr
    if not str(item.get("metric") or "").strip():
        item["metric"] = "close_price"


def frozen_dynamic_ref_hints(kill_conditions: list[Any]) -> list[dict[str, Any]]:
    """写入闸**软提示**(ISSUE-0823C2 修法 ③ · 只提醒不拒):待办价格型条款原文里有动态参照量而阈值是静态价.

    返 `[{index, term, threshold, condition}]`;调用方进回执 `frozen_dynamic_ref_hints`,
    让写条款的人当场看到「这条会漂」,而不是等三周后同一条 kill 出现两种读法。
    """
    hints: list[dict[str, Any]] = []
    for i, kc in enumerate(kill_conditions):
        if not isinstance(kc, dict) or str(kc.get("status") or "pending") != "pending":
            continue
        if str(kc.get("metric") or "") not in _PRICE_METRICS:
            continue
        term = frozen_dynamic_ref("kill_price", kc)
        if term is None:
            continue
        hints.append(
            {
                "index": i,
                "term": term,
                "threshold": kc.get("threshold"),
                "condition": str(kc.get("condition") or "")[:60],
            }
        )
    return hints


def normalize_kill_conditions(
    kill_conditions: list[dict[str, Any]],
    previous: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """给每条 kill 条款补齐 kind/status/satisfied_by 三字段 · 纯函数.

    ⚠️ **`previous` 是防回归的关键**:重写 thesis(每晚持仓法庭都可能 upsert)时,
    若不带上一版就会把已打的勾**全部抹掉** —— 那等于本条修的病每晚复发一次。
    按 `condition` 文本逐字匹配继承旧状态;文本改了 = 视为新条款(重新 pending,
    这是对的:条款内容变了,旧的「办完了」不再适用)。
    显式传了新状态(如人工置 void)优先于继承。
    """
    prev_by_text: dict[str, dict[str, Any]] = {}
    for old in previous or []:
        if isinstance(old, dict):
            key = str(old.get("condition", "")).strip()
            if key:
                prev_by_text[key] = old
    out: list[dict[str, Any]] = []
    for kc in kill_conditions:
        item = dict(kc)
        old = prev_by_text.get(str(item.get("condition", "")).strip(), {})
        kind = str(item.get("kind") or old.get("kind") or "persistent")
        status = str(item.get("status") or old.get("status") or "pending")
        item["kind"] = kind if kind in _VALID_KIND else "persistent"
        item["status"] = status if status in _VALID_KC_STATUS else "pending"
        sb = item.get("satisfied_by") or old.get("satisfied_by")
        item["satisfied_by"] = str(sb) if sb else None
        # DEC-218 D0 · 离场证据类随条款走(没写就不猜 · 老条款不补)
        et = item.get("evidence_tag") or old.get("evidence_tag")
        item["evidence_tag"] = str(et) if et in KILL_EVIDENCE_TAGS else None
        # ISSUE-0902D · `due_date` 显式优先、否则按原文继承;非法格式当场拒(缺不在这里拒 ——
        #   结算钩子 `mark_one_shot_satisfied` 也走本函数,存量无日期的条款不能让成交入账炸掉;
        #   「待办 one_shot 必带日期」在 `upsert_holding_thesis` 写口拒)
        raw_dd = item.get("due_date")
        item["due_date"] = parse_due_date(
            raw_dd if raw_dd not in (None, "") else old.get("due_date")
        )
        # ISSUE-0823C2 · 比值表达:显式优先、否则按原文继承;语法 / 分母词表 / 长形式翻译见 `_apply_metric_ref`
        _apply_metric_ref(item, old)
        out.append(item)
    return out


def undated_pending_one_shots(kcs: list[Any]) -> list[int]:
    """待办 one_shot 里没有 `due_date` 的下标(写口拒收文案用 · 纯函数)."""
    return [
        i
        for i, kc in enumerate(kcs)
        if isinstance(kc, dict)
        and str(kc.get("kind") or "persistent") == "one_shot"
        and str(kc.get("status") or "pending") == "pending"
        and not kc.get("due_date")
    ]


def carry_over_terminal_conditions(
    new_conditions: list[dict[str, Any]],
    previous: list[Any] | None,
    *,
    prev_status: str | None,
    new_status: str,
) -> list[dict[str, Any]]:
    """上一版里本次没回贴(按 `condition` 原文比)的终态条款 · 原样返回,由调用方续在末尾 · 纯函数."""
    if prev_status == "closed" and new_status != "closed":
        return []
    present = {str(k.get("condition", "")).strip() for k in new_conditions if isinstance(k, dict)}
    out: list[dict[str, Any]] = []
    for old in previous or []:
        if not isinstance(old, dict):
            continue
        text = str(old.get("condition", "")).strip()
        if not text or text in present:
            continue
        if str(old.get("status") or "pending") not in _TERMINAL_KC_STATUS:
            continue
        present.add(text)  # 上一版自身若有重文,只续第一条(与继承按原文逐字匹配同一口径)
        out.append(dict(old))
    return out


def kill_conditions_from_clauses(
    clauses: list[dict[str, Any]] | None,
    *,
    default_tag: str = "thesis_falsified",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """下注单 `falsification_clauses` → `holding_thesis.kill_conditions`(纯函数 · DEC-218 §4.1).

    每条子句 `{clause_no, text, due_days, condition:{metric, op, value, ...}, mechanical?, evidence_tag?}`:
    - `condition` = 子句原文(morning 逐条可核的最小结构)
    - 价格型 `condition.metric`(close / price 别名)且 `value` 是数 ⇒ 带 `metric='close_price'` + `threshold`
      + `direction`(由 `op` 翻译 · `kill_materialize` 显式方向优先于原文推断)
      (`kill_materialize` 能物化成 advisory 腿);其余只留原文(机器核不了就不假装能核)
    - `kind`:子句带 `due_days` 的仍是 persistent(证伪条款不是「办完就归档」的兑现纪律位)
    - `evidence_tag`:子句自带且合法就用,否则 `default_tag`
    - 🔴 资金流类子句按 DEC-212 §1.2 **剔除**并返在第二个列表里(调用方回执点名 · 不静默)
    """
    kills: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    price_metrics = {
        "close",
        "price",
        "close_price",
        "closing_price",
        "last_price",
        "current_price",
    }
    for c in clauses or []:
        if not isinstance(c, dict):
            continue
        text = str(c.get("text") or "").strip()
        if not text:
            continue
        _raw_cond = c.get("condition")
        cond: dict[str, Any] = _raw_cond if isinstance(_raw_cond, dict) else {}
        probe = f"{cond.get('metric') or ''} {text}"
        if _RETIRED_CAPITAL_KILL_RE.search(probe):
            skipped.append(
                {
                    "clause_no": c.get("clause_no"),
                    "text": text[:80],
                    "why": "资金流类(DEC-212 §1.2)",
                }
            )
            continue
        item: dict[str, Any] = {
            "condition": text,
            "kind": "persistent",
            "source": "falsification_clause",
            "clause_no": c.get("clause_no"),
        }
        metric = str(cond.get("metric") or "").strip()
        value = cond.get("value")
        if (
            metric in price_metrics
            and isinstance(value, (int, float))
            and not isinstance(value, bool)
        ):
            # ⚠️ 子句词表写 `close`,而腿物化的词表(`plan_triggers.METRIC_ALIASES` /
            #    `kill_materialize._PRICE_METRICS`)不认 `close`(prod 存量条款全写 `close_price` / `price`)
            #    ⇒ 这里落 `close_price`,否则 seed 出的条款进「非价格型」桶,永远物化不成腿
            #    (2026-09-04 步 10 单测当场抓到 · 反向用例钉在 test_dec218_step10)
            item["metric"] = "close_price"
            item["threshold"] = float(value)
            # 子句的 `op` 就是方向(机器可判的最小结构)· 翻成腿的方向,免得原文没方向词时被拒挂
            _op = str(cond.get("op") or "").strip()
            if _op in ("<", "<="):
                item["direction"] = "below"
            elif _op in (">", ">="):
                item["direction"] = "above"
        if c.get("due_days") is not None:
            item["due_days"] = c.get("due_days")
        tag = c.get("evidence_tag")
        item["evidence_tag"] = tag if tag in KILL_EVIDENCE_TAGS else default_tag
        kills.append(item)
    return kills, skipped


def seed_thesis_from_clauses(
    *,
    code: str,
    account_id: str,
    decision_id: str,
    thesis_text: str,
    clauses: list[dict[str, Any]],
) -> dict[str, Any]:
    """买入成交后:**没有**论点行时,用下注单子句建一份(DEC-218 §4.1 · 成交时 kill 条款)· 返回执.

    已有 active 论点 ⇒ 一个字不动(庭写的论点优先 · `seeded=False, why='exists'`);
    子句全被剔除 / 论点句太短 ⇒ 不建(`seeded=False`),回执里写清为什么。
    """
    with (
        db_session() as conn,
        conn.execute(
            "SELECT 1 FROM holding_thesis WHERE account_id = %s AND code = %s AND status = 'active'",
            (account_id, code),
        ) as cur,
    ):
        if cur.fetchone() is not None:
            return {"seeded": False, "why": "exists"}
    kills, skipped = kill_conditions_from_clauses(clauses)
    if not kills:
        return {"seeded": False, "why": "no_usable_clause", "skipped": skipped}
    thesis = (thesis_text or "").strip()
    if len(thesis) < 10:
        thesis = f"下注单 {decision_id[:8]} 的论点(成交时由可证伪子句 seed · 庭补写正文)"
    receipt = upsert_holding_thesis(
        code=code,
        thesis_text=thesis,
        kill_conditions=kills,
        account_id=account_id,
        status="active",
        source_decision_id=decision_id,
    )
    return {"seeded": True, "kills_n": len(kills), "skipped": skipped, **receipt}


def close_theses_of_closed_holdings(conn: Any) -> list[dict[str, Any]]:
    """持仓已平而论点仍 active / killed ⇒ 收成 closed(机械 · 幂等 · 返收掉的行).

    🔴 2026-10-14 监控会话(`pending_work #929`):DEC-163 的状态机里「平仓 ⇒ 论点 closed」原由 `eod_log`
    落(本模块头「morning / eod_log 通过 upsert 落状态机」);`eod_log` 随 DEC-218 §4.1 退役,记账迁到
    作战台 `record_execution`,**收论点这一步没跟着迁** ⇒ XXXXXX(10-09 平)/ XXXXXX(10-12 平)论点一直
    active,`list_holding_theses` 默认视图把它们当在持仓返回,哨兵 / 庭 kill 核对面每晚多两只幽灵仓。
    判据只认事实:同账户同码 holdings 有行 ∧ 没有一行未平(PK = account_id + code · 重开仓 closed_at 回 NULL
    就不碰)。不改正文与条款,只动 status;重开仓时 upsert 照常把它写回 active(`carry_over` 已处理 closed → active)。
    """
    real = getattr(conn, "connection", conn)
    cur = real.cursor(row_factory=dict_row)
    rows = cur.execute(
        """
        UPDATE holding_thesis t SET status = 'closed', updated_at = NOW()
        WHERE t.status IN ('active', 'killed')
          AND EXISTS (SELECT 1 FROM holdings h
                      WHERE h.account_id = t.account_id AND h.code = t.code)
          AND NOT EXISTS (SELECT 1 FROM holdings h
                          WHERE h.account_id = t.account_id AND h.code = t.code AND h.closed_at IS NULL)
        RETURNING t.account_id, t.code
        """
    ).fetchall()
    out = [dict(r) for r in rows]
    if out:
        logger.info(
            "holding_thesis · 持仓已平论点收 closed "
            + " / ".join(f"{r['account_id']}/{r['code']}" for r in out)
        )
    return out


def upsert_holding_thesis(
    *,
    code: str,
    thesis_text: str,
    kill_conditions: list[dict[str, Any]],
    account_id: str = "main",
    status: str = "active",
    source_decision_id: str | None = None,
    guard_waived_reason: str | None = None,
) -> dict[str, Any]:
    """建立/更新持仓论点(幂等 upsert)· 返回 {account_id, code, status, upserted,
    kill_conditions_n, carried_over_terminal}.

    校验(轻闸 · 反偷懒最低线):
    - thesis_text ≥10 字(论点一句话 · 不许空壳)
    - kill_conditions ≥1 条且每条含非空 'condition' 键(持仓法庭逐条核对的最小可核结构)
    - 🔴 **每条不得是资金流类**(DEC-212 §1.2 · 见 `_RETIRED_CAPITAL_KILL_RE` 上方裁定)
    - status ∈ active/killed/closed
    - active/killed 时 code 必须是该账户 active 持仓(closed 豁免 · 平仓收尾)

    整列写:本次清单即新的条款全集,**但**上一版里没回贴的终态条款原样续在末尾
    (ISSUE-0902C · 见 `carry_over_terminal_conditions`)。只改一条条款的几格走
    `update_holding_kill_condition`,不必回贴全清单。
    """
    if len((thesis_text or "").strip()) < 10:
        raise ValueError(f"thesis_text 须 ≥10 字(论点一句话 · 不许空壳)· 收到 {thesis_text!r}")
    if not kill_conditions or not isinstance(kill_conditions, list):
        raise ValueError("kill_conditions 须为非空数组(≥1 条 kill 条件 · morning 逐条核对)")
    for i, kc in enumerate(kill_conditions):
        if not isinstance(kc, dict) or not str(kc.get("condition", "")).strip():
            raise ValueError(
                f"kill_conditions[{i}] 须为含非空 'condition' 键的 dict"
                f"(如 {{'condition': '跌破 20 日线且缩量', 'metric': 'close', 'threshold': 12.5}})"
                f" · 收到 {kc!r}"
            )
        # DEC-218 D0 · 离场证据类只认五值(镜像 EvidenceTagLiteral · 不认的直接拒,别静默吞成 None)
        _et = kc.get("evidence_tag")
        if _et is not None and _et not in KILL_EVIDENCE_TAGS:
            raise ValueError(
                f"kill_conditions[{i}].evidence_tag 必须 ∈ {KILL_EVIDENCE_TAGS} 或省略 · 收到 {_et!r}"
            )
        # 🔴 DEC-212 §1.2 / E-2 · 资金流不再是 kill 类别(写侧硬拒 · 见上方裁定与依据)
        _probe = f"{kc.get('metric') or ''} {kc.get('condition') or ''}"
        if _RETIRED_CAPITAL_KILL_RE.search(_probe):
            raise ValueError(
                f"kill_conditions[{i}] 是**资金流类**条款,已随 DEC-212 §1.2 / DEC-210 E-2"
                f"(2026-09-02用户拍板)退出 kill 类别 · 收到 {_probe.strip()!r}。"
                " 卖出侧只认三类:① 价格结构(收盘 / MA20 / 保护位 / 破位)"
                " ② 论点·公告·一致预期证伪(业务不落地 / 立案调查 / 共识下修)"
                " ③ 目标位兑现(到目标位该兑现)。"
                " 依据:全史 187 笔现查,资金流出类 37 笔与其余 150 笔 t5/t10/t20 差值全在 MDE 内,"
                "而这 37 笔 t20 中位 +10.6(多数一个月后跑赢);EOD 主力净流入与次日涨跌 ρ=0.0085。"
                " ⇒ 请把它改写成上面三类之一(例:「主力 5 日净流出」→「收盘连续 2 日跌破 MA20」"
                "或「到 X 元兑现 50%」)。资金流保留的角色只剩否决(扳机「非大幅流出」)与事实(证据包资金列)。"
            )
    if status not in _VALID_STATUS:
        raise ValueError(f"status 须 ∈ {_VALID_STATUS} · 收到 {status!r}")
    # 🔴 保护位豁免(migration 0199 · 2026-08-31)· `guard_breached_no_leg` 处置②③ 的机械终态。
    #
    # 病:那一行原先只有处置①(重挂保护腿)有机械出口 —— hard ratchet 下
    # `position_guard` 层**永远**不再武装,所以「②减仓」(非清仓)与「③显式认定不需保护」
    # 裁完之后判据仍全中 ⇒ 每天一张 urgent 卡说一件已经裁过的事,
    # 而那正是 `read_pool_composition` 里那句「假故障是训练人忽略告警最快的方式」。
    # ⇒ 庭裁②③ 时在这里落一个**带时刻的**豁免,队列判据据此消行。
    # ⚠️ 理由强制非空:「显式认定不需保护」如果不写明理由,它在账上与「没人注意」没有区别
    #    (哲学层反偷懒 · 而这一行存在的全部意义就是把后者变成前者)。
    waive = (guard_waived_reason or "").strip()
    if guard_waived_reason is not None and len(waive) < 10:
        raise ValueError(
            "guard_waived_reason 须 ≥10 字写明理由(处置②减仓请写减到多少、"
            "③认定不需保护请写依据)· 不写理由的豁免 = 把「无人注意」伪装成「已裁决」"
        )
    src_uuid: UUID | None = None
    if source_decision_id:
        try:
            src_uuid = UUID(str(source_decision_id))
        except ValueError as e:
            raise ValueError(f"source_decision_id 须为 UUID · 收到 {source_decision_id!r}") from e

    with db_session() as conn:
        if status in ("active", "killed"):
            with conn.execute(
                "SELECT 1 FROM holdings WHERE account_id = %s AND code = %s "
                "AND closed_at IS NULL LIMIT 1",
                (account_id, code),
            ) as cur:
                if cur.fetchone() is None:
                    raise ValueError(
                        f"code={code} 不是账户 {account_id} 的 active 持仓 · 状态机只管持仓"
                        "(非持仓论点在 decisions 下注单行 thesis_statement · 不建 thesis 行)"
                    )
        # DEC-173 A6 · 读上一版继承已打的勾(不继承 = 每晚重写把状态位抹平 = 本条病复发)
        # ISSUE-0902C · `FOR UPDATE`:与 `update_holding_kill_condition` 同一把行锁 —— 两个写口
        #   撞在一起时,后到的读到先到的提交结果,不会拿旧清单把刚改的那一格覆盖回去
        with conn.execute(
            "SELECT kill_conditions, status FROM holding_thesis "
            "WHERE account_id = %s AND code = %s FOR UPDATE",
            (account_id, code),
        ) as cur:
            prev_row = cur.fetchone()
        prev_kcs = (prev_row["kill_conditions"] if prev_row else None) or []
        kill_conditions = normalize_kill_conditions(kill_conditions, prev_kcs)
        # ISSUE-0902D · 待办 one_shot 必带 due_date(到期未办与未到期在读侧才分得开;日期是庭的判断,不猜)
        _undated = undated_pending_one_shots(kill_conditions)
        if _undated:
            raise ValueError(
                "待办 one_shot 条款必须带 `due_date`(ISO 日期)· 缺的下标 "
                + str(_undated)
                + ":"
                + " | ".join(
                    f"[{i}] {str(kill_conditions[i].get('condition') or '')[:40]}" for i in _undated
                )
                + " —— 到了那天没办,读口里它和「还没到那天」长得一模一样(300137 one_shot E 躺了 5 个交易日);"
                "写不出日期的条款不是 one_shot,改 kind:'persistent'"
            )
        # ISSUE-0902C · 没回贴的终态条款续在末尾(读口默认把它们藏起来 ⇒ 回贴清单里本来就没有)
        carried = carry_over_terminal_conditions(
            kill_conditions,
            prev_kcs,
            prev_status=(prev_row["status"] if prev_row else None),
            new_status=status,
        )
        kill_conditions = [*kill_conditions, *carried]
        # ISSUE-0823C2 修法 ③ · 写入闸软提示(只提醒不拒):价格型条款原文里有动态参照量而阈值是静态价
        _frozen_hints = frozen_dynamic_ref_hints(kill_conditions)
        conn.execute(
            """
            INSERT INTO holding_thesis
                (account_id, code, thesis_text, kill_conditions, status,
                 source_decision_id, guard_waived_at, guard_waived_reason, updated_at)
            -- ⚠️ `%(waive)s` 必须显式 `::text`:它只出现在 `CASE WHEN … IS NULL` 与 COALESCE 里,
            --    PG 推不出类型会抛 `AmbiguousParameter: could not determine data type of parameter`。
            --    (2026-08-31 测试库往返当场抓到 —— 源文本守卫看不见这一类,只有真跑能。)
            VALUES (%(acct)s, %(code)s, %(thesis)s, %(kills)s, %(status)s, %(src)s,
                    CASE WHEN %(waive)s::text IS NULL THEN NULL ELSE NOW() END,
                    %(waive)s::text, NOW())
            ON CONFLICT (account_id, code) DO UPDATE SET
                thesis_text = EXCLUDED.thesis_text,
                kill_conditions = EXCLUDED.kill_conditions,
                status = EXCLUDED.status,
                source_decision_id = COALESCE(EXCLUDED.source_decision_id,
                                              holding_thesis.source_decision_id),
                -- 🔴 只在**本次显式传了理由**时才盖时间戳(NOW() 必须是「裁这一下」的时刻,
                --    因为队列判据比的是 `guard_waived_at >= 击穿时刻`)。
                --    不传 ⇒ 保留既有豁免不动:每晚重写论点不该顺手续期一个旧豁免,
                --    也不该把它抹掉(前者会让新击穿被旧豁免消音,后者会让庭白裁一次)。
                guard_waived_at = CASE WHEN %(waive)s::text IS NULL
                                       THEN holding_thesis.guard_waived_at ELSE NOW() END,
                guard_waived_reason = COALESCE(%(waive)s::text,
                                               holding_thesis.guard_waived_reason),
                updated_at = NOW()
            """,
            {
                "acct": account_id,
                "code": code,
                "thesis": thesis_text.strip(),
                "kills": json.dumps(kill_conditions, ensure_ascii=False),
                "status": status,
                "src": src_uuid,
                "waive": waive or None,
            },
        )
    logger.info(
        f"holding_thesis upsert · {account_id}/{code} status={status} "
        f"kills={len(kill_conditions)} carried_terminal={len(carried)} "
        f"src={source_decision_id or '-'}"
    )
    return {
        "account_id": account_id,
        "code": code,
        "status": status,
        "upserted": True,
        "kill_conditions_n": len(kill_conditions),
        # ISSUE-0902C · 回贴里没有、按终态原样续上的条款(点名 · 不静默)
        "carried_over_terminal": [
            {"condition": str(k.get("condition", ""))[:60], "status": k.get("status")}
            for k in carried
        ],
        # ISSUE-0823C2 · 会漂的条款点名(不拒收 · 改写与否是庭的判断)
        "frozen_dynamic_ref_hints": _frozen_hints,
        **(
            {
                "hint": (
                    f"{len(_frozen_hints)} 条价格型条款的阈值由动态量(筹码成本 / WAC / 均线)冻出,"
                    "动态量漂走后该条会静默失效 —— 建议改写成比值条款:该条带 "
                    "`metric_ref`(如 close/weight_avg)+ `direction` + 比值 `threshold`(文本变了 = 新条款)"
                )
            }
            if _frozen_hints
            else {}
        ),
    }


# 价格型 metric 白名单(阈值可与成交价直接比)· 非价格型(event_*/position_size/
# pledge_ratio/date/direction_weight)**一律不自动打勾** —— 机器核不了就不假装核了。
_PRICE_METRICS = frozenset({"price", "close_price", "close", "last_price", "current_price"})


def append_thesis_note(*, code: str, note: str, account_id: str = "main") -> dict[str, Any]:
    """论点正文末尾追加一句(条款 / 状态 / 豁免一个字不动)· 返 {account_id, code, appended, thesis_len}.

    🔴 2026-10-09(10-08 夜庭段 A 实证):`thesis_direction_stale` 的处置只是「正文补一句现属 <新方向键>」,而
    `upsert_holding_thesis` 要求整份回贴 thesis_text + kill_conditions —— 庭读到的正文被工具回执长度截断,
    无法无损重写,只好登 pending_work(XXXXXX)。窄写口:只在 active / killed 论点后追加;同一句已在正文里 ⇒ 不重复追加。
    """
    text = (note or "").strip()
    if len(text) < 10:
        raise ValueError(f"thesis_append 须 ≥10 字(写清现属方向 / 依据)· 收到 {note!r}")
    with db_session() as conn:
        with conn.execute(
            "SELECT thesis_text, status FROM holding_thesis WHERE account_id = %s AND code = %s FOR UPDATE",
            (account_id, code),
        ) as cur:
            row = cur.fetchone()
        if row is None:
            raise ValueError(f"{code} 无论点行(账户 {account_id})· 先 upsert_holding_thesis 建论点")
        cur_text = str((row["thesis_text"] if isinstance(row, dict) else row[0]) or "")
        st = str((row["status"] if isinstance(row, dict) else row[1]) or "")
        if st not in ("active", "killed"):
            raise ValueError(f"{code} 论点状态 {st} · 只在 active / killed 论点上追加")
        if text in cur_text:
            return {
                "account_id": account_id,
                "code": code,
                "appended": False,
                "thesis_len": len(cur_text),
            }
        new_text = f"{cur_text.rstrip()}\n{text}"
        conn.execute(
            "UPDATE holding_thesis SET thesis_text = %s, updated_at = NOW() "
            "WHERE account_id = %s AND code = %s",
            (new_text, account_id, code),
        )
    return {"account_id": account_id, "code": code, "appended": True, "thesis_len": len(new_text)}


def set_guard_waiver(*, code: str, reason: str, account_id: str = "main") -> dict[str, Any]:
    """只落保护位豁免(`guard_waived_at = NOW()` + 理由)· 论点正文 / 条款 / 状态一个字不动 · 返 {account_id, code, guard_waived_at}.

    🔴 2026-10-13(pending_work #896 · 10-12 夜庭段 A 实证):`guard_downgraded_no_ruling` / `guard_breached_no_leg` 的处置③
    「显式认 B 层更低位」要落豁免,而豁免原只能随 `upsert_holding_thesis` 整份回贴 thesis_text + kill_conditions ——
    庭读到的正文被回执截断、持仓又有分歧态时无法无损重写;`append_thesis_note` 明文「豁免一个字不动」⇒ 没有窄口,
    XXXXXX / XXXXXX 两行只能文字留痕、每夜照报。理由与时间戳语义与整份写口**同一条**(≥10 字 · NOW() = 裁这一下的时刻 ·
    队列判据比 `guard_waived_at >= 击穿时刻`)。
    """
    waive = (reason or "").strip()
    if len(waive) < 10:
        raise ValueError(
            "guard_waived_reason 须 ≥10 字写明理由(处置②减仓请写减到多少、"
            "③认定不需保护请写依据)· 不写理由的豁免 = 把「无人注意」伪装成「已裁决」"
        )
    with db_session() as conn:
        with conn.execute(
            "SELECT status FROM holding_thesis WHERE account_id = %s AND code = %s FOR UPDATE",
            (account_id, code),
        ) as cur:
            row = cur.fetchone()
        if row is None:
            raise ValueError(f"{code} 无论点行(账户 {account_id})· 先 upsert_holding_thesis 建论点")
        st = str((row["status"] if isinstance(row, dict) else row[0]) or "")
        if st not in ("active", "killed"):
            raise ValueError(f"{code} 论点状态 {st} · 只在 active / killed 论点上落豁免")
        with conn.execute(
            "UPDATE holding_thesis SET guard_waived_at = NOW(), guard_waived_reason = %s, "
            "updated_at = NOW() WHERE account_id = %s AND code = %s RETURNING guard_waived_at",
            (waive, account_id, code),
        ) as cur:
            got = cur.fetchone()
    at = got["guard_waived_at"] if isinstance(got, dict) else (got[0] if got else None)
    return {"account_id": account_id, "code": code, "guard_waived_at": str(at) if at else None}


def mark_one_shot_satisfied(
    conn: psycopg.Connection[Any],
    *,
    code: str,
    account_id: str,
    decision_id: str,
    fill_price: float,
) -> list[str]:
    """卖出成交落库后:把**阈值已被本次成交越过**的 one_shot 条款置 satisfied · 返被结案的条款文本.

    ⚠️ DEC-173 批3 A6(08-04 组 ISSUE-E · 2026-08-08)· 重大变更需用户当场拍板。

    某股 kill②「反弹纪律位:站上 195 → 逐步减仓」—— 07-21 在 211 执行 reduce_50(卖 N 股,
    持仓恰好减半),纪律**已经办完**;但没有状态位,08-04 又被当待办报出来。本函数就是那个勾。

    保守到什么程度(故意的):
    - **只碰 `kind='one_shot'` 且 `status='pending'`** 的条款(持续型止损永不打勾)
    - **只认价格型 metric + 数值 threshold**:`fill_price >= threshold` 才算越过
      (纪律位是「站上 X 才减」这一形态 · 卖出侧越过 = 向上突破)
    - 非价格型(公告/仓位/质押/日期/方向权重)一律**不自动打勾**,留人裁 ——
      机器核不了的事就别替它宣布办完了(那是 ISSUE-D「用推导值冒充真值」的同型错误)
    """
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute(
            "SELECT kill_conditions FROM holding_thesis "
            "WHERE account_id = %s AND code = %s AND status = 'active'",
            (account_id, code),
        )
        row = cur.fetchone()
    if not row or not row.get("kill_conditions"):
        return []
    kcs = normalize_kill_conditions(list(row["kill_conditions"]))
    closed: list[str] = []
    for kc in kcs:
        if kc.get("kind") != "one_shot" or kc.get("status") != "pending":
            continue
        if str(kc.get("metric") or "") not in _PRICE_METRICS:
            continue
        try:
            thr = float(kc["threshold"])  # None / 非数 → 跳过
        except (TypeError, ValueError, KeyError):
            continue
        if fill_price >= thr:
            kc["status"] = "satisfied"
            kc["satisfied_by"] = str(decision_id)
            closed.append(str(kc.get("condition", ""))[:60])
    if not closed:
        return []
    conn.execute(
        "UPDATE holding_thesis SET kill_conditions = %s, updated_at = NOW() "
        "WHERE account_id = %s AND code = %s",
        (json.dumps(kcs, ensure_ascii=False), account_id, code),
    )
    logger.info(
        f"holding_thesis · {account_id}/{code} 一次性条款结案 {len(closed)} 条 "
        f"@成交价 {fill_price} · decision={decision_id} · {'; '.join(closed)}"
    )
    return closed


_MATCH_MIN_LEN = 4
#: `reason` 与终态迁移 `note` 的最短字数 —— 与 `guard_waived_reason` 同一条线:
#: 不写理由的终态 = 把「没人注意」伪装成「已裁决」
_WHY_MIN_LEN = 10
_PATCH_FIELDS = (
    "status",
    "note",
    "threshold",
    "evidence_tag",
    "kind",
    "satisfied_by",
    "due_date",
    # ISSUE-0823C2 · 比值表达两格(把一条冻结价条款改成比值条款,不必回贴全清单)
    "metric_ref",
    "direction",
)
_TIER_LABEL = {"exact": "逐字全文", "substring": "子串", "normalized": "归一子串"}


def _match_key(text: Any) -> str:
    """定位归一:NFKC(全角括号 / 冒号 / 圈号数字 → 半角)+ 去全部空白 + 去 markdown 强调符 `*` 与反引号."""
    return re.sub(r"[\s*`]+", "", unicodedata.normalize("NFKC", str(text or "")))


def _catalog(kill_conditions: list[Any], only: list[int] | None = None) -> str:
    """条款目录(拒收文案用):`[下标] status/kind 原文前 40 字`."""
    rows = []
    for i, kc in enumerate(kill_conditions):
        if (only is not None and i not in only) or not isinstance(kc, dict):
            continue
        rows.append(
            f"[{i}] {kc.get('status') or 'pending'}/{kc.get('kind') or 'persistent'} "
            f"{str(kc.get('condition') or '')[:40]}"
        )
    return " | ".join(rows) or "(无条款)"


def locate_kill_condition(kill_conditions: list[Any], match: Any) -> tuple[int, str]:
    """按条款原文定位**一条** kill 条款 · 返 (库内下标, 命中层) · 纯函数.

    三层依次试,**某层恰好命中一条才算数**:逐字全文 → 子串 → 归一子串(`_match_key`)。
    某层命中 >1 条 ⇒ 拒(不猜,也不退到更宽的下一层);三层都 0 条 ⇒ 拒并列出现有条款。
    终态条款同样可定位(读口默认视图看不到它们,但它们在库里)。
    """
    if isinstance(match, bool) or not isinstance(match, str):
        raise ValueError(
            f"condition_match 必须是条款原文或只属于那一条的片段(字符串)· 收到 {match!r} —— "
            "**不接受下标**:读口默认只返 pending 条款,照它数出来的位置与库里下标对不上"
        )
    m = match.strip()
    key = _match_key(m)
    if len(key) < _MATCH_MIN_LEN:
        raise ValueError(
            f"condition_match={m!r} 太短(去空白与 `*` 后 {len(key)} 字 < {_MATCH_MIN_LEN})· "
            "太短的片段唯一命中也多半是巧合 —— 给条款里一段只属于它的原文(如「one_shot C」「kill⑤」)"
        )
    texts = [
        (i, str(kc.get("condition") or "").strip())
        for i, kc in enumerate(kill_conditions)
        if isinstance(kc, dict)
    ]
    tiers: tuple[tuple[str, list[int]], ...] = (
        ("exact", [i for i, t in texts if t and t == m]),
        ("substring", [i for i, t in texts if t and m in t]),
        ("normalized", [i for i, t in texts if t and key in _match_key(t)]),
    )
    for tier, hits in tiers:
        if len(hits) == 1:
            return hits[0], tier
        if len(hits) > 1:
            raise ValueError(
                f"condition_match={m!r} 在「{_TIER_LABEL[tier]}」层命中 {len(hits)} 条 · 不猜 —— "
                f"给一段只属于目标条款的更长原文 · 命中的是:{_catalog(kill_conditions, hits)}"
            )
    raise ValueError(
        f"condition_match={m!r} 逐字 / 子串 / 归一子串三层都没命中 · **不新建、不静默跳过** · "
        f"现有条款:{_catalog(kill_conditions)}(新增条款或改写条款原文走 upsert_holding_thesis)"
    )


def _coerce_threshold(value: Any, metric: str, *, ratio: bool = False) -> float | int | str:
    """新阈值归一:价格型 metric(或比值条款 · `ratio=True`)必须是 >0 的有限数;其余数值或非空文字."""
    if isinstance(value, (bool, dict, list, tuple)):
        raise ValueError(f"threshold 必须是数值或文字 · 收到 {value!r}")
    if ratio:
        try:
            num = float(str(value).strip())
        except ValueError as e:
            raise ValueError(f"比值条款的 threshold 必须是 >0 的无量纲比值 · 收到 {value!r}") from e
        if not math.isfinite(num) or num <= 0:
            raise ValueError(f"比值条款的 threshold 必须是 >0 的有限数 · 收到 {value!r}")
        return num
    if metric in _PRICE_METRICS:
        try:
            num = float(str(value).strip())
        except ValueError as e:
            raise ValueError(
                f"本条 metric={metric!r} 是价格型,threshold 必须是 >0 的数值 · 收到 {value!r}"
                "(文字阈值物化不成机械腿,卖出成交也没法自动比价打勾)"
            ) from e
        if not math.isfinite(num) or num <= 0:
            raise ValueError(f"价格型 threshold 必须是 >0 的有限数 · 收到 {value!r}")
        return num
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            raise ValueError(f"threshold 必须是有限数 · 收到 {value!r}")
        return value
    text = str(value).strip()
    if not text:
        raise ValueError("threshold 给了就不能是空文字")
    return text


def _canon_uuid(value: Any) -> str | None:
    """能解析成 UUID 就返规范写法,否则 None(比对旧值用 · 不抛)."""
    try:
        return str(UUID(str(value).strip()))
    except (ValueError, AttributeError, TypeError):
        return None


def _same(a: Any, b: Any) -> bool:
    """值相等(数值按大小比:178 与 178.0 算同一个阈值 —— 重放不应被当成改动)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return float(a) == float(b)
    return bool(a == b)


def patch_kill_condition(
    current: dict[str, Any],
    *,
    status: str | None = None,
    note: str | None = None,
    threshold: Any = None,
    evidence_tag: str | None = None,
    kind: str | None = None,
    satisfied_by: str | None = None,
    due_date: Any = None,
    metric_ref: Any = None,
    direction: str | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """一条条款 + 要改的几格 → (改后条款, 真变了的字段) · 非法迁移抛 ValueError · 纯函数.

    ISSUE-0902D:`due_date`(ISO 日期)可改 —— 改期要在 `reason` 里说为什么延;终态条款不改日期;
    本次把 kind 改成 one_shot 时必须同时有 due_date(已有或本次给)。
    ISSUE-0823C2:`metric_ref` / `direction` 可改 —— 把冻结价条款改成比值条款(`close/weight_avg` +
    direction + 比值 threshold);长形式 `close/weight_avg < 1.0` 的 op / 数翻成 direction / threshold,
    与显式给的冲突即拒;比值条款改完后必须同时有方向与 >0 的比值阈值;终态条款不改这两格。

    合法迁移:pending → satisfied(**仅 kind='one_shot'**)/ pending → void(任何 kind),
    两者都必须在本次调用里给 note ≥ `_WHY_MIN_LEN` 字。
    终态(satisfied / void)不回退、不互转;终态条款只许改 note(同样 ≥ `_WHY_MIN_LEN` 字),
    或给还没有血缘的 satisfied 条款补 `satisfied_by`。
    给的值与现值相同 ⇒ 不算变化(同一调用重放 = 幂等 no-op);没点名的格(condition / metric /
    clause_no / source …)一个不动。仍是 pending 的资金流类条款(DEC-212 §1.2)不许改了格继续挂着。
    """
    given = (
        status,
        note,
        threshold,
        evidence_tag,
        kind,
        satisfied_by,
        due_date,
        metric_ref,
        direction,
    )
    if all(v is None for v in given):
        raise ValueError(
            "至少给 status / note / threshold / evidence_tag / kind / satisfied_by / due_date / "
            "metric_ref / direction 之一 —— 否则这次调用什么也没做"
        )
    # ISSUE-0823C2 · 比值表达:先解析(语法 / 分母词表 · 词表外 / vwap 拒),长形式翻成 direction / threshold
    _ref = parse_metric_ref(metric_ref) if metric_ref is not None else None
    if direction is not None and direction not in _RATIO_DIRECTIONS:
        raise ValueError(f"direction 必须 ∈ {_RATIO_DIRECTIONS} · 收到 {direction!r}")
    if _ref is not None:
        metric_ref = _ref.canonical
        if _ref.direction is not None:
            if direction is not None and direction != _ref.direction:
                raise ValueError(
                    f"metric_ref 长形式的方向({_ref.direction})与 direction={direction!r} 冲突 · 二选一"
                )
            direction = _ref.direction
        if _ref.value is not None:
            if threshold is not None and float(str(threshold).strip()) != _ref.value:
                raise ValueError(
                    f"metric_ref 长形式的阈值({_ref.value})与 threshold={threshold!r} 冲突 · 二选一"
                )
            threshold = _ref.value
    _is_ratio = bool(metric_ref or current.get("metric_ref"))
    new_due = parse_due_date(due_date) if due_date is not None else None
    if due_date is not None and new_due is None:
        raise ValueError("due_date 给了就必须是 ISO 日期(条款到期日只改写,不支持清空)")
    if status is not None and status not in _VALID_KC_STATUS:
        raise ValueError(f"status 必须 ∈ {_VALID_KC_STATUS} · 收到 {status!r}")
    if kind is not None and kind not in _VALID_KIND:
        raise ValueError(f"kind 必须 ∈ {_VALID_KIND} · 收到 {kind!r}")
    if evidence_tag is not None and evidence_tag not in KILL_EVIDENCE_TAGS:
        raise ValueError(f"evidence_tag 必须 ∈ {KILL_EVIDENCE_TAGS} · 收到 {evidence_tag!r}")
    if note is not None and (not isinstance(note, str) or not note.strip()):
        raise ValueError("note 给了就必须是非空文字(条款证据只改写,不支持清空)")
    new_note = note.strip() if isinstance(note, str) else None
    metric = str(current.get("metric") or "").strip()
    new_threshold = (
        None if threshold is None else _coerce_threshold(threshold, metric, ratio=_is_ratio)
    )
    new_sb: str | None = None
    if satisfied_by is not None:
        new_sb = _canon_uuid(satisfied_by)
        if new_sb is None:
            raise ValueError(
                f"satisfied_by 必须是结案那一笔决策的 decision_id(UUID)· 收到 {satisfied_by!r}"
            )

    cur_status = str(current.get("status") or "pending")
    cur_status = cur_status if cur_status in _VALID_KC_STATUS else "pending"
    cur_kind = str(current.get("kind") or "persistent")
    cur_kind = cur_kind if cur_kind in _VALID_KIND else "persistent"
    cur_sb_raw = current.get("satisfied_by") or None
    cur_sb = _canon_uuid(cur_sb_raw) or cur_sb_raw
    wanted: dict[str, Any] = {
        "status": status,
        "note": new_note,
        "threshold": new_threshold,
        "evidence_tag": evidence_tag,
        "kind": kind,
        "satisfied_by": new_sb,
        "due_date": new_due,
        "metric_ref": metric_ref,
        "direction": direction,
    }
    now: dict[str, Any] = {
        "status": cur_status,
        "note": current.get("note"),
        "threshold": current.get("threshold"),
        "evidence_tag": current.get("evidence_tag"),
        "kind": cur_kind,
        "satisfied_by": cur_sb,
        "due_date": current.get("due_date") or None,
        "metric_ref": current.get("metric_ref") or None,
        "direction": current.get("direction") or None,
    }
    changed = [f for f in _PATCH_FIELDS if wanted[f] is not None and not _same(wanted[f], now[f])]
    new_status = status or cur_status
    new_kind = kind or cur_kind

    if cur_status in _TERMINAL_KC_STATUS:
        if "status" in changed:
            raise ValueError(
                f"条款已是终态 {cur_status!r} · **终态不回退、不互转**(DEC-171 决议必达终态 · 条款层)· "
                f"收到 status={status!r}。结算错了要重开:走 upsert_holding_thesis 在该条款上显式带 "
                "status:'pending',并在 note 写明为什么重开"
            )
        frozen = [
            f
            for f in ("threshold", "evidence_tag", "kind", "due_date", "metric_ref", "direction")
            if f in changed
        ]
        if frozen:
            raise ValueError(
                f"条款已是终态 {cur_status!r} · 不再改 {frozen}(终态条款是「办过什么」的账,"
                "改阈值 / 证据类 / 类型 / 到期日 / 比值表达等于改写历史)· 终态条款只许改 note,"
                "或给还没有血缘的 satisfied 条款补 satisfied_by"
            )
        if "note" in changed and len(new_note or "") < _WHY_MIN_LEN:
            raise ValueError(
                f"终态条款的 note 是结算记录,改写须 ≥{_WHY_MIN_LEN} 字 · 收到 {new_note!r}"
            )
        if "satisfied_by" in changed:
            if cur_status != "satisfied":
                raise ValueError(
                    "void 条款没有「结案那一笔」—— satisfied_by 只挂在 satisfied 条款上"
                )
            if cur_sb is not None:
                raise ValueError(
                    f"条款已有结案血缘 satisfied_by={cur_sb_raw!r} · 不改写(改血缘 = 改写是谁办完了它)"
                )
    else:
        # ISSUE-0902D · 本次把条款改成 one_shot(且仍待办)⇒ 必须有 due_date(已有或本次给)
        if (
            "kind" in changed
            and new_kind == "one_shot"
            and new_status == "pending"
            and not (new_due or now["due_date"])
        ):
            raise ValueError(
                "把条款改成 kind='one_shot' 时必须同时有 due_date(ISO 日期 · 已有或本次给)—— "
                "没有到期日的一次性条款在读侧分不出「到期未办」与「未到期」(ISSUE-0902D)"
            )
        if new_status == "satisfied" and new_kind != "one_shot":
            raise ValueError(
                "只有 kind='one_shot' 的条款能置 satisfied —— 持续型条款(止损 / 证伪线)没有「办完」这回事。"
                "它本来就是一次性条款、只是当初没标 ⇒ 同一次调用里带 kind='one_shot';"
                "它的前提已经消失 ⇒ 用 status='void'"
            )
        if new_status in _TERMINAL_KC_STATUS and len(new_note or "") < _WHY_MIN_LEN:
            raise ValueError(
                f"置 {new_status!r} 必须在本次调用里同时给 note ≥{_WHY_MIN_LEN} 字(结算结论 + 依据)—— "
                "终态条款默认不再出现在读口,note 是库里唯一的「为什么」;"
                "不写 = 把「没人注意」伪装成「已裁决」"
            )
        if satisfied_by is not None and new_status != "satisfied":
            raise ValueError(
                "satisfied_by 只跟 status='satisfied' 一起给(它是结案那一笔的 decision_id)"
            )
        if (
            changed
            and new_status == "pending"
            and _RETIRED_CAPITAL_KILL_RE.search(f"{metric} {current.get('condition') or ''}")
        ):
            raise ValueError(
                "本条是**资金流类**条款(DEC-212 §1.2 / DEC-210 E-2 已退出 kill 类别)· "
                "不许改了格继续挂着 —— 用 status='void'(带 note)作废;需要替代条款时走 "
                "upsert_holding_thesis 写成三类合法条款之一(价格结构 / 论点·公告·一致预期证伪 / 目标位兑现)"
            )
    new = dict(current)
    for f in changed:
        new[f] = wanted[f]
    # ISSUE-0823C2 · 比值条款改完必须自洽:有方向、有 >0 的比值阈值(缺一样机械就核不了,等于没改)
    if new.get("metric_ref") and str(new.get("status") or "pending") == "pending":
        if new.get("direction") not in _RATIO_DIRECTIONS:
            raise ValueError(
                f"比值条款 `{new['metric_ref']}` 必须有 direction ∈ {_RATIO_DIRECTIONS}"
                "(本次同时给 direction,或 metric_ref 写长形式 `close/weight_avg < 1.0`)"
            )
        try:
            _thr = float(str(new.get("threshold")).strip())
        except (TypeError, ValueError):
            _thr = float("nan")
        if not math.isfinite(_thr) or _thr <= 0:
            raise ValueError(
                f"比值条款 `{new['metric_ref']}` 的 threshold 必须是 >0 的无量纲比值 · "
                f"现值 {new.get('threshold')!r}(本次同时给 threshold)"
            )
        if not str(new.get("metric") or "").strip():
            new["metric"] = "close_price"
    return new, changed


def _assert_settling_decision(conn: psycopg.Connection[Any], decision_id: str, code: str) -> None:
    """`satisfied_by` 血缘三查:决策真实存在 ∧ 是同一只票 ∧ 未作废(不知道是哪一笔就别传)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT stock_code, voided_at FROM decisions WHERE decision_id = %s",
            (UUID(decision_id),),
        )
        row = cur.fetchone()
    if row is None:
        raise ValueError(
            f"satisfied_by={decision_id} 在 decisions 里不存在 —— 结案血缘必须指向真实决策;"
            "不知道是哪一笔就别传(允许为空)"
        )
    if str(row.get("stock_code") or "") != code:
        raise ValueError(
            f"satisfied_by={decision_id} 是 {row.get('stock_code')!r} 的决策,不是 {code} 的"
        )
    if row.get("voided_at") is not None:
        raise ValueError(f"satisfied_by={decision_id} 那笔决策已作废(voided)· 不能拿它结案")


def update_holding_kill_condition(
    *,
    code: str,
    condition_match: str,
    reason: str,
    account_id: str = "main",
    status: str | None = None,
    note: str | None = None,
    threshold: Any = None,
    evidence_tag: str | None = None,
    kind: str | None = None,
    satisfied_by: str | None = None,
    due_date: Any = None,
    metric_ref: Any = None,
    direction: str | None = None,
) -> dict[str, Any]:
    """持仓论点里**一条** kill 条款的窄更新(行锁读-改-写 · 写后回读核对)· 返回执.

    只改被点名那一条的被点名几格(`patch_kill_condition` 定合法性),论点正文与其余条款一个字不动。
    论点须是 active / killed(closed = 已归档)。重放同一调用 ⇒ `noop=True`,不写库、不碰 updated_at。
    返回 `{account_id, code, thesis_status, index, matched_by, condition, changed, noop, before,
    after, kill_conditions_total_n, pending_n, updated_at, reason, updated}`;
    `after` 取自 UPDATE … RETURNING(真写进库的那一版),与预期不一致即抛错回滚。
    """
    code = str(code or "").strip()
    account_id = str(account_id or "").strip()
    if not code or not account_id:
        raise ValueError("code / account_id 必须非空")
    why = str(reason or "").strip()
    if len(why) < _WHY_MIN_LEN:
        raise ValueError(
            f"reason 必填且 ≥{_WHY_MIN_LEN} 字(本次改动的一行依据 · 进回执与日志,不落库 —— "
            f"要留在条款上的证据写 note)· 收到 {reason!r}"
        )
    with db_session() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT status, kill_conditions FROM holding_thesis "
                "WHERE account_id = %s AND code = %s FOR UPDATE",
                (account_id, code),
            )
            row = cur.fetchone()
        if row is None:
            raise ValueError(
                f"{account_id}/{code} 没有 holding_thesis 行 —— 本工具只改已有论点里的已有条款;"
                "建论点 / 新增条款走 upsert_holding_thesis"
            )
        thesis_status = str(row["status"])
        if thesis_status not in ("active", "killed"):
            raise ValueError(
                f"{account_id}/{code} 的论点 status={thesis_status!r}(持仓已平 · 论点已归档)· "
                "本工具只改 active / killed 论点的条款"
            )
        raw = row["kill_conditions"]
        kcs: list[Any] = list((json.loads(raw) if isinstance(raw, str) else raw) or [])
        idx, matched_by = locate_kill_condition(kcs, condition_match)
        before = dict(kcs[idx])
        after, changed = patch_kill_condition(
            before,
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
        if "satisfied_by" in changed:
            _assert_settling_decision(conn, str(after["satisfied_by"]), code)
        stored: list[Any] = kcs
        updated_at: Any = None
        if changed:
            with conn.cursor(row_factory=dict_row) as cur:
                # `jsonb_set(col, '{i}', item)` —— 只换被点名那一项,其余下标原样
                cur.execute(
                    "UPDATE holding_thesis "
                    "SET kill_conditions = jsonb_set(kill_conditions, %(path)s, %(item)s::jsonb), "
                    "    updated_at = NOW() "
                    "WHERE account_id = %(acct)s AND code = %(code)s "
                    "RETURNING kill_conditions, updated_at",
                    {
                        "path": "{" + str(idx) + "}",
                        "item": json.dumps(after, ensure_ascii=False),
                        "acct": account_id,
                        "code": code,
                    },
                )
                back = cur.fetchone()
            stored = list((back or {}).get("kill_conditions") or [])
            updated_at = (back or {}).get("updated_at")
            expected = [*kcs[:idx], after, *kcs[idx + 1 :]]
            if stored != expected:  # 写后回读:改到别处 / 其余条款被动过 ⇒ 抛错 = 整笔回滚
                raise RuntimeError(
                    f"写后回读不一致 · {account_id}/{code} [{idx}] · 预期只改 {changed} · "
                    f"库内 {len(stored)} 条 vs 预期 {len(expected)} 条 —— 已回滚,未写入"
                )
    logger.info(
        f"holding_thesis 窄更新 · {account_id}/{code} [{idx}] {changed or 'noop'} · "
        f"matched_by={matched_by} · reason={why[:80]}"
    )
    return {
        "account_id": account_id,
        "code": code,
        "thesis_status": thesis_status,
        "index": idx,
        "matched_by": matched_by,
        "condition": str(after.get("condition") or ""),
        "changed": changed,
        "noop": not changed,
        "before": before,
        "after": stored[idx],
        "kill_conditions_total_n": len(stored),
        "pending_n": sum(
            1
            for k in stored
            if isinstance(k, dict) and str(k.get("status") or "pending") == "pending"
        ),
        "updated_at": updated_at.isoformat() if hasattr(updated_at, "isoformat") else updated_at,
        "reason": why,
        "updated": bool(changed),
    }


__all__ = [
    "carry_over_terminal_conditions",
    "close_theses_of_closed_holdings",
    "locate_kill_condition",
    "mark_one_shot_satisfied",
    "annotate_due_state",
    "due_state",
    "normalize_kill_conditions",
    "parse_due_date",
    "undated_pending_one_shots",
    "patch_kill_condition",
    "update_holding_kill_condition",
    "upsert_holding_thesis",
]
