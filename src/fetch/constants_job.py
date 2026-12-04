"""常量双轨遥测 job(0-LLM · 0133 · 阶段 0 D 项 · 机器② · 2026-08-15).

## 两条**独立构造**,互核

| 轨 | 怎么得到 | 回答的问题 |
|---|---|---|
| **轨1 · 注册表重算** | 跑每条常量登记的 `distribution_sql` | 按当前数据分布,这个常量**理论上**该不该触顶/命中 |
| **轨2 · 生产路径探针** | 解析日志里的 `CONSTPROBE` 行 | 生产**实际上**触顶/命中了多少 |

🔴 **两轨对不上本身就是发现**(DESIGN-C 纪律 8:不用自己的数验证自己的设计):
注册表说「不该触顶」而生产天天触顶 ⇒ 要么分布 SQL 写错(注册表脱离现实),
要么生产读的不是注册表以为的那批数据。**任一单轨都发现不了这个。**

## 三向验收(PLAN 对 D 写死的判据)

- `触顶率 > 0` ⇒ 报 —— `LIMIT 60` 型(数据涨上来了,常量没跟)
- `命中率 恒 0` ⇒ 报 —— `footprint>=70` 型(阈值在值域外,这闸从没起过作用)
- 🔴 `命中率 恒 100%` ⇒ **也要报** —— 阈值形同虚设(反向失效)。
  **单向判据只能抓住一半的错**(DESIGN-C 纪律 3 的原话)。

## 为什么解析日志而不是让探针写表

阶段 0 硬约束:遥测不得插进任何现有读路径的 SQL。探针只打一行结构化日志(见
`src/core/const_probe.py`),日志本来就在滚、在留、在被 pm2 收 —— **不为遥测新建基础设施**。

## 判据五件 ⑤ · 变更日志(DEC-259 · 0279 · 2026-10-02 批 2)

本 job 还做一件事:**对比源码真值与上一次自己渲染的真值**(`code_value` 列 · AST 字面量解析不 import),
真变了 ⇒ 写 `prev_value` / `last_changed_on`、刷 `current_value`;`change_trigger`(为什么改)只有人能写
(`scripts/register_constant_change.py`)。机器发现改参而人没写 ⇒ 18:20 日报 🔴「改参无变更日志」—— 改参不留痕的代价当天看见。
🔴 比的是**机器 ↔ 机器**(上次渲染 vs 本次渲染),不是机器 ↔ 人写的 `current_value`(人写的格式五花八门 ·
`'core=1.5 / swing=1.0'` vs `'0.15 / 0.50'`),否则第一天就是一片假「改参」。渲染不出(表达式 / 函数)就不比,不冤枉。

⚠️ 0133 配套 · 重大变更需用户当场拍板 · 不允许凭感觉删除
"""

from __future__ import annotations

import ast
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.core.const_probe import PROBE_PREFIX
from src.core.logging import get_logger
from src.core.time_utils import now_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

_CN = timezone(timedelta(hours=8))

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
LOG_DIR = ROOT / "logs"

#: 轨2 观测窗(天)· 探针刚上线时样本少,7 天够覆盖一个完整交易周
PROBE_WINDOW_DAYS = 7

#: 判「恒 0 / 恒 100%」所需最小样本 —— 少于此只说明探针刚上线,不是常量失效
MIN_PROBE_SAMPLES = 20

PROBE_RETAIN_DAYS = 8


# ════════════════════════════════════════════════════════════════
# 轨2 · 解析生产日志(零 SQL · 不碰生产路径)
# ════════════════════════════════════════════════════════════════


#: 日志行前缀里的秒级时刻(应用日志 `2026-10-14 14:42:03.214` / pm2 日志 `2026-10-14 14:42:03 +1100` 两种前缀都认)
_TS_RE = re.compile(r"(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2})")


def parse_probes(since: datetime, log_dir: Path | None = None) -> dict[str, dict[str, Any]]:
    """扫日志里的 `CONSTPROBE` 行 → {const_key: 聚合}.

    只按**文件 mtime** 粗筛(日志按天滚),行内不再解析时间戳 ——
    多算进来几行旧数据对「触顶率/命中率」这种比率型指标影响可忽略,
    而按行解析时间会把这个 job 变成一个易碎的日志格式解析器。**这个取舍是有意的。**
    """
    d = log_dir or LOG_DIR
    agg: dict[str, dict[str, Any]] = {}
    if not d.exists():
        return agg
    cutoff = since.timestamp()
    occ: dict[tuple[str, str], int] = {}
    rec_of: dict[tuple[str, str], dict[str, Any]] = {}
    for f in d.glob("*.log"):
        try:
            if f.stat().st_mtime < cutoff:
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        local: dict[tuple[str, str], int] = {}
        for line in text.splitlines():
            i = line.find(PROBE_PREFIX)
            if i < 0:
                continue
            payload = line[i + len(PROBE_PREFIX) :].strip()
            try:
                rec = json.loads(payload)
            except (ValueError, TypeError):
                continue
            if not str(rec.get("k") or ""):
                continue
            m_ts = _TS_RE.search(line[:i])
            key = (m_ts.group(1).replace("T", " ") if m_ts else line[:i], payload)
            local[key] = local.get(key, 0) + 1
            rec_of.setdefault(key, rec)
        for key, c in local.items():
            if c > occ.get(key, 0):
                occ[key] = c
    for key, w in occ.items():
        rec = rec_of[key]
        k = str(rec.get("k"))
        a = agg.setdefault(
            k,
            {"n": 0, "capped": 0, "hit": 0, "gate_n": 0, "kind": rec.get("t"), "values": []},
        )
        a["n"] += w
        if rec.get("capped"):
            a["capped"] += w
        # 按记录里的 `limit` 分组(改参前后的样本分开 · `align_probe_to_live` 只用现值那组判)
        lim = rec.get("limit")
        if isinstance(lim, int | float) and not isinstance(lim, bool):
            g = a.setdefault("by_limit", {}).setdefault(str(lim), {"n": 0, "capped": 0})
            g["n"] += w
            if rec.get("capped"):
                g["capped"] += w
        # 🔴 命中率的分母只能是**带判定的记录**(`probe_gate` 才有 `hit` 键)。`probe_value` 只记裸观测,
        #   没有「命中」这回事 —— 2026-09-22 前把它也算进分母,`event_sentinel.MAX_AGE_MIN`(value 探针 288 条)
        #   被算成「命中率恒 0」天天拉红,而它压根没有判定可以命中(年龄窗是 WHERE 条件不是分支)。
        if "hit" in rec:
            a["gate_n"] += w
            if rec.get("hit"):
                a["hit"] += w
        v = rec.get("v")
        if isinstance(v, int | float):
            a["values"].extend([float(v)] * min(w, max(500 - len(a["values"]), 0)))
    for a in agg.values():
        n = a["n"]
        a["capped_rate"] = round(a["capped"] / n, 4) if n else None
        a["hit_rate"] = round(a["hit"] / a["gate_n"], 4) if a.get("gate_n") else None
        vals = a.pop("values")
        if vals:
            vals.sort()
            a["v_min"], a["v_max"] = vals[0], vals[-1]
            a["v_p50"] = vals[len(vals) // 2]
    return agg


def align_probe_to_live(
    probe: dict[str, Any] | None, live: Any
) -> tuple[dict[str, Any] | None, str | None]:
    """limit 型探针只用「记录里 `limit` = 源码现值」的样本判(纯函数)→ (probe, 备注).

    🔴 2026-10-15:`event_sentinel.PER_SOURCE_QUOTA` 10-14 19:24 改参 60 → 150 后,窗里 10-14 盘中两次 `limit: 60` 的
    真触顶仍被拿来判现值 150「触顶 4 次 · 常量该抬」—— 改参前的读数顶替了改参后的(铁律 50 第 3 条修前 / 修后要并排、不许混)。
    现值读不到 / 记录没带 limit / 窗里只有现值一组 ⇒ 原样返回;现值那组为空(改参后还没新样本)⇒ None + 备注(不拿旧值判)。
    """
    if not probe or not isinstance(live, int | float) or isinstance(live, bool):
        return probe, None
    groups = probe.get("by_limit") or {}
    if not groups:
        return probe, None
    cur = next((g for lim, g in groups.items() if float(lim) == float(live)), None)
    others = {lim: g for lim, g in groups.items() if float(lim) != float(live)}
    if not others:
        return probe, None
    old_txt = " · ".join(
        f"旧值 {lim} 下 n={g['n']} 触顶 {g['capped']}" for lim, g in sorted(others.items())
    )
    if cur is None or not cur.get("n"):
        return None, f"改参后现值 {live} 尚无样本 · {old_txt}(不计入现值判定)"
    n = int(cur["n"])
    out = {
        **probe,
        "n": n,
        "capped": int(cur["capped"]),
        "capped_rate": round(cur["capped"] / n, 4),
    }
    return out, f"{old_txt}(改参前样本 · 不计入现值判定)"


# ════════════════════════════════════════════════════════════════
# 轨1 · 注册表重算
# ════════════════════════════════════════════════════════════════


#: 多行分布 SQL 落进 `observed_json.rows` 的最多行数(超出取首尾各半 · `rows_truncated` 标出)
OBSERVED_ROWS_CAP = 60
#: 多行结果额外挂的键 —— 轨1 取「可比的数」时一律跳过(它们是结构信息,不是观测值)
_MULTI_ROW_KEYS: frozenset[str] = frozenset(
    {"rows_n", "rows", "last_row", "rows_truncated", "first_row"}
)
#: 判「纯时间序列」认的日期列名(按序取第一个每行都有的)
_DATE_KEYS: tuple[str, ...] = ("trade_date", "as_of", "date", "day", "d")


def fold_rows(rows: list[dict[str, Any]], *, cap: int = OBSERVED_ROWS_CAP) -> dict[str, Any]:
    """分布 SQL 的结果行 → `observed_json`(纯函数 · 单测钉)。

    - 0 行 ⇒ `{}`;1 行 ⇒ 那一行(与修前逐字相同);
    - **多行** ⇒ 首行键照旧平铺(轨1 判据 / `_observed_ref_key` 行为不变)+ `rows_n` / `rows`(全部行 · 超 `cap` 取首尾各半)/
      `last_row`(末行)。

    🔴 #868(2026-10-12 · 周会 10-11 登记):此前只 `fetchone()` ⇒ 144 条分布 SQL 里 **66 条返多行**却只落首行 ——
    时间序列(`ORDER BY trade_date` 升序)停在窗内最老那天(`readiness_sentinel_job._US_AUCTION_DEGRADE` 的观测停在 08-27
    worst 0.39,PG 最新是 10-09 worst +0.14),直方图(每桶一行)只剩第一个桶。读的人把首行当「现在」念。
    """
    if not rows:
        return {}
    first = dict(rows[0])
    if len(rows) == 1:
        return first
    n = len(rows)
    # 🔴 2026-10-18(周会 #961):**纯时间序列**(每行一个日期 · 严格升序 · 不重复)平铺**末行**(= 现在),首行另存 `first_row`。
    #    #868(10-12)为「轨1 判据零漂移」保留首行平铺 ⇒ `_observed_ref_key` 与读的人一直拿窗内最老那天比
    #    (`readiness_sentinel_job._US_AUCTION_DEGRADE` 顶层停在 08-27 worst 0.39,last_row 已是 10-16)。
    #    直方图 / 一天多桶(没有日期列或日期重复)照旧平铺首行。
    head = first
    dk = next((k for k in _DATE_KEYS if all(k in r for r in rows)), None)
    if dk is not None:
        ds = [str(r[dk]) for r in rows]
        if len(set(ds)) == n and ds == sorted(ds):
            head = dict(rows[-1])
    if n > cap:
        half = max(cap // 2, 1)
        kept = [dict(r) for r in rows[:half]] + [dict(r) for r in rows[-half:]]
    else:
        kept = [dict(r) for r in rows]
    out: dict[str, Any] = {**head, "rows_n": n, "rows": kept, "last_row": dict(rows[-1])}
    if head is not first:
        out["first_row"] = first
    if n > cap:
        out["rows_truncated"] = True
    return out


def recompute_distribution(sql: str | None) -> dict[str, Any] | None:
    """跑一条常量登记的分布 SQL · 返 `observed_json`(多行折叠见 `fold_rows`)· 失败返 None(不抛 —— 单条隔离)。"""
    if not sql or not sql.strip():
        return None
    try:
        with db_session() as conn, conn.cursor() as cur:
            cur.execute(sql)
            # 流式取:首 cap/2 行 + 末 cap/2 行 + 计数(个别 SQL 返两万多行 · 不全量进内存)
            half = max(OBSERVED_ROWS_CAP // 2, 1)
            head: list[dict[str, Any]] = []
            tail: list[dict[str, Any]] = []
            n = 0
            for row in cur:
                n += 1
                if len(head) < half:
                    head.append(dict(row))
                else:
                    tail.append(dict(row))
                    if len(tail) > half:
                        tail.pop(0)
            if n <= OBSERVED_ROWS_CAP:
                return fold_rows(head + tail)
            out = fold_rows(head + tail)  # 首尾各半已是截断后的样子
            out["rows_n"] = n
            out["rows_truncated"] = True
            return out
    except Exception as e:  # noqa: BLE001 · 一条 SQL 写错不该毁掉整轮遥测
        logger.warning(f"constants · distribution_sql 失败 · {type(e).__name__}: {str(e)[:150]}")
        return None


# ════════════════════════════════════════════════════════════════
# 三向验收 + 互核(纯函数 · 单测锁)
# ════════════════════════════════════════════════════════════════


def effective_probe(
    fresh: dict[str, Any] | None, prev: Any, today: date
) -> tuple[dict[str, Any] | None, str | None]:
    """→ (本轮用的 probe, 备注)· 纯函数.

    fresh 有 ⇒ 用 fresh 并打 `as_of`;没有 ⇒ 沿用 prev(上次落库的 probe_json)但只在 `PROBE_RETAIN_DAYS` 内,
    且只认带 `as_of` 的(旧格式不知道多久前的,不敢沿用);超期 ⇒ None + 备注「探针停了」(这才是该报的信号)。
    """
    if fresh:
        return {**fresh, "as_of": today.isoformat()}, None
    if not isinstance(prev, dict) or not prev.get("n"):
        return None, None
    as_of = prev.get("as_of")
    try:
        d = date.fromisoformat(str(as_of)) if as_of else None
    except ValueError:
        d = None
    if d is None:
        return None, None
    age = (today - d).days
    if age > PROBE_RETAIN_DAYS:
        return None, f"上次观测 {as_of} 已过 {age} 天 > {PROBE_RETAIN_DAYS} —— 探针停了,不沿用"
    return dict(prev), f"沿用 {as_of} 观测(本窗无新样本 · 日志轮转只留 2~3 天 · 周探针)"


def judge(row: dict[str, Any], probe: dict[str, Any] | None) -> tuple[str, str, str | None]:
    """→ (status, status_detail, cross_check).

    🔴 三向,不是两向:恒 0 与恒 100% **都**要报。单向判据只能抓住一半的错。
    """
    if probe is None or not probe.get("n"):
        # 🔴 2026-08-16:此前这里直接返 `no_probe` 就结束了 —— **轨1 的结果一次都没被读**。
        #   真核:27 条里 **20 条轨1 已经算出观测**(`observed_json` 非空),却因为轨2 没埋点
        #   一律显示 `no_probe`。而 `no_probe` 的语义是「**没测**」⇒ 读的人得到的结论是
        #   「这个常量没人管」,真相是「测了,但状态机不认」。
        #   —— 这正是本项目最高频那族病(如实记下了,而没有任何环节因此改变行为),
        #   而且这一次是**观测机制自己**得了这个病。
        return _judge_track1_only(row)
    n = int(probe["n"])
    kind = str(row.get("kind") or "")
    cap_rate, hit_rate = probe.get("capped_rate"), probe.get("hit_rate")

    if kind in ("limit", "quota", "window") and cap_rate is not None and cap_rate > 0:
        return (
            "saturated",
            f"🔴 触顶 {probe.get('capped')} 次 / n={n}(触顶率 {cap_rate:.2%})"
            f"—— 有数据被静默截断,常量该跟着分布抬",
            _cross(row, probe, expect_capped=True),
        )
    # ⚠️ `kind == "factor"` 分支已于 2026-08-29 夜删除,连同它唯一的对象
    #    `quote_quota_guard._AMPLIFY`(真调实测:ths_rq 单码单指标服务器只扣 1 个单元格,
    #    **220 倍放大不存在**)。判据与它问的那个对象一起走,不留空判据 ——
    #    留下来就成了「判据活着而它问的对象死了」那一形态本身。
    #    将来若真出现新的 `factor` 常量,应当**为它自己**写不变量,而不是复活这一条
    #    (旧判据的分母是已删的 `DEFAULT_QUOTA_THRESHOLD`)。
    if kind == "floor" and hit_rate is not None and n >= MIN_PROBE_SAMPLES:
        if hit_rate == 1.0:
            return (
                "always_hit",
                f"🔴 护栏恒命中(n={n})—— 大面积报不可信,查数据供给,不是调低这个数",
                _cross(row, probe, expect_hit=True),
            )
        return (
            "ok",
            f"护栏未触发 · 命中率={hit_rate}(n={n})· floor 类未命中 = 样本充足 = 健康",
            _cross(row, probe),
        )
    # 🔴 2026-10-18(审计 D-1):judgment 类的 **gate 探针**(带命中键 · `gate_n`)同样吃恒 0 / 恒 100% ——
    #    `direction_health._HIGH_WEIGHT` n=42 hit=0 照报 ok 40 天,因为三向判据原只对 threshold 判(权重置零读数无命中键,下面照走只摆读数分支)
    if (
        (kind == "threshold" or (kind == "judgment" and probe.get("gate_n")))
        and hit_rate is not None
        and n >= MIN_PROBE_SAMPLES
    ):
        if hit_rate == 0.0 and probe.get("source") == "db_trail":
            # 🔴 独立评审 2026-10-29 #3:库内留痕只含**放行**的决策(越过两条容差又没写理由的那几笔被拒、不落库)⇒
            #   闸正常工作时库内命中趋近 0 是常态,拿它判「恒 0 = 闸从没起过作用」会把好闸报成死闸。这一路只判恒 100% 那一向。
            return (
                "ok",
                f"库内留痕命中 0(n={n})—— 留痕只含放行的决策,命中 0 不说明闸没起作用(只判恒 100%)",
                _cross(row, probe),
            )
        if hit_rate == 0.0:
            return (
                "never_hit",
                f"🔴 命中率恒 0(n={n})—— 阈值可能在值域外,这个闸从没起过作用",
                _cross(row, probe, expect_hit=False),
            )
        if hit_rate == 1.0:
            return (
                "always_hit",
                f"🔴 命中率恒 100%(n={n})—— 阈值形同虚设(反向失效 · 单向判据抓不到这个)",
                _cross(row, probe, expect_hit=True),
            )
    if kind == "judgment" and not probe.get("gate_n"):
        return (
            "ok",
            f"judgment 类只摆读数 · 维数 n={n} · 均变 p50={probe.get('v_p50')} · min/max={probe.get('v_min')}/{probe.get('v_max')}",
            None,
        )
    if n < MIN_PROBE_SAMPLES:
        return "unknown", f"样本不足(n={n} < {MIN_PROBE_SAMPLES})· 只是刚上线,不是失效", None
    return "ok", f"n={n} · 触顶率={cap_rate} · 命中率={hit_rate}", _cross(row, probe)


def _observed_ref(row: dict[str, Any]) -> float | None:
    """轨1 观测里那个可比的数 · 取不到返 None.

    🔴 **字段名 `p95` 是个陷阱,别照字面读**:各条常量的 `distribution_sql` 按 kind 算的是
    **不同的量**,却全部起别名叫 `p95` ——
        kind=threshold → `percentile_cont(0.05)` = **p5**(尾部最差 5%)
        kind=limit     → `MAX(...)`             = **最大值**
    2026-08-16 实测:照字面把 `daily_basic.PCTILE_MIN_N=60 / p95=1.0` 读成「阈值恒不满足」
    是错的 —— 1.0 是 p5,意思是「最差 5% 的票只有 ≤1 个观测」,新股常态,设计如此。
    ⇒ **任何拿这个数下结论的地方,必须同时知道该行的 kind。** 本函数只负责取数,
    判据由调用方按 kind 分开写(见 `_judge_track1_only`)。
    """
    return _observed_ref_key(row)[0]


#: 轨1 观测里「可比的那个数」按这个顺序找(ISSUE-0817C · 2026-09-18):此前只认 `p95` / `observed`,
#: 而权重 / 窗口类常量的分布 SQL 起的是 `fill` / `k` / `count` / `sum` / `r` / `tdays` 这些别名
#: ⇒ 15 条算出了东西却被报成「两轨都无观测」。**别名不是口径**(与 `p95` 那段同理),
#: 所以这里只解决「读得到」,判据仍按 kind 分开写、且把用了哪个键印进 status_detail。
_OBSERVED_KEY_ORDER: tuple[str, ...] = (
    "p95",
    "observed",
    "p50",
    "med",
    "fill",
    "retail_fill",
    "k",
    "count",
    "sum",
    "r",
    "pledge_ratio",
    "tdays",
    "avg_score",
    "max_holdings_same_industry",
)
_OBSERVED_KEY_SKIP: frozenset[str] = frozenset({"n", "as_of", "mn", "mx"}) | _MULTI_ROW_KEYS
#: 轨1 单独定论「实测最大 > 上限 ⇒ 被截断」只认这两个键(分布 SQL 把被截量的 MAX / 分位 alias 成它们)
_CAP_MEASURE_KEYS: frozenset[str] = frozenset({"p95", "observed"})


def _observed_ref_key(row: dict[str, Any]) -> tuple[float | None, str | None]:
    """→ (可比的数, 它在 observed_json 里的键)· 取不到 (None, None)."""
    obs = row.get("observed_json")
    if not isinstance(obs, dict) or not obs:
        return None, None

    def _f(v: Any) -> float | None:
        if isinstance(v, bool):
            return None
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    for key in _OBSERVED_KEY_ORDER:
        if key in obs and _f(obs[key]) is not None:
            return _f(obs[key]), key
    for key, v in obs.items():
        if key in _OBSERVED_KEY_SKIP:
            continue
        fv = _f(v)
        if fv is not None:
            return fv, str(key)
    return None, None


_SYMBOL_DEF_RE = r"^\s*(?:def\s+)?{sym}\s*(?::|=|\()"


def verify_symbol(module: str, root: Path | None = None) -> str | None:
    """登记的 `module`(`path` 或 `path::SYMBOL`)在代码里还在不在 · 在 ⇒ None,不在 ⇒ 一句原因.

    🔴 为什么要在遥测里核(ISSUE-0817C · 2026-09-18 盘点):43 条里 9 条的对象早随 DEC 退役、代码 0 引用,
    却一直以 `no_probe`(语义「没测」)挂着;另十来条登记名与代码真名对不上(带 `REDFLAG_` / `RADAR_` / 下划线前缀)。
    注册表说的是「这个数存在」,而没有任何东西核过它**真的存在**。
    """
    base = root or Path(".")
    path, _, sym = str(module or "").partition("::")
    f = base / path
    if not path or not f.exists():
        return f"🔴 登记的模块文件不存在:{path or '(空)'}"
    if not sym:
        return None
    try:
        text = f.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        return f"🔴 读不到 {path}:{type(e).__name__}"
    if re.search(_SYMBOL_DEF_RE.format(sym=re.escape(sym)), text, re.M):
        return None
    return f"🔴 登记的符号 `{sym}` 在 {path} 里没有定义(对象已退役?登记名与真名对不上?)"


# ════════════════════════════════════════════════════════════════
# 判据五件 ⑤ · 变更日志(DEC-259)· 真值渲染 + 改参检测(纯函数 · 单测锁)
# ════════════════════════════════════════════════════════════════


def read_live_value(module: str, root: Path | None = None) -> tuple[bool, Any]:
    """登记的 `path::SYMBOL` 在源码里的**字面量真值** · AST 解析不 import.

    不 import 的理由:① 不触发模块副作用(MCP server 模块 / 带 scheduler 注册的模块);② 不依赖 scheduler
    进程里已加载的旧值 —— 读的是**磁盘上的源码** = git 工作树 = 提交那一刻的真相,没有「重启才生效」的时差。
    返 (resolved, value):模块级 `X = <字面量>` / `X: T = <字面量>` ⇒ (True, 值);文件 / 符号不在、右边不是字面量
    (表达式 / 调用 / 函数)⇒ (False, None) —— **渲染不出就不比**,不冤枉成「改参」。
    """
    base = root or ROOT
    path, _, sym = str(module or "").partition("::")
    if not path or not sym:
        return False, None
    try:
        tree = ast.parse((base / path).read_text(encoding="utf-8", errors="replace"))
    except (OSError, SyntaxError, ValueError):
        return False, None
    for node in tree.body:
        targets: list[ast.expr]
        value: ast.expr | None
        if isinstance(node, ast.Assign):
            targets, value = list(node.targets), node.value
        elif isinstance(node, ast.AnnAssign):
            targets, value = [node.target], node.value
        else:
            continue
        if value is None or not any(isinstance(t, ast.Name) and t.id == sym for t in targets):
            continue
        try:
            return True, ast.literal_eval(value)
        except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
            return False, None
    return False, None


def live_value_text(v: Any) -> str:
    """真值 → 与登记同口径的文本:dict `k=v` 空格分隔 · list/tuple 逗号分隔 · 其余 str(v)."""
    if isinstance(v, dict):
        return " ".join(f"{k}={live_value_text(x)}" for k, x in v.items())
    if isinstance(v, (list, tuple)):
        return ", ".join(live_value_text(x) for x in v)
    if isinstance(v, (set, frozenset)):
        return ", ".join(sorted(live_value_text(x) for x in v))
    return str(v)


_TOKEN_SPLIT_RE = re.compile(r"[\s/,;]+")


def _norm_num(t: str) -> str:
    try:
        return repr(float(t))  # "15" / "15.0" → "15.0" · "0.50" → "0.5"
    except ValueError:
        return t


def _norm_tokens(text: str) -> list[str]:
    out: list[str] = []
    for tok in _TOKEN_SPLIT_RE.split(text.strip()):
        if not tok:
            continue
        if "=" in tok:
            k, _, v = tok.partition("=")
            out.append(f"{k}={_norm_num(v)}")
        else:
            out.append(_norm_num(tok))
    return sorted(out)


def detect_change(prev_text: str | None, new_text: str | None) -> bool:
    """两次渲染之间**值**变了没 · 数值等价(15 ≡ 15.0)· 顺序 / 分隔符不算变 · 任一侧渲染不出 ⇒ False(不冤枉)."""
    if prev_text is None or new_text is None:
        return False
    return _norm_tokens(prev_text) != _norm_tokens(new_text)


def _human_logged_since_last_check(row: dict[str, Any]) -> bool:
    """人在**上一轮机器检查之后**登记过这次改参吗 · 纯函数.

    🔴 2026-10-11(全量复审 R10):原判据只认「改参日 == 今天」,而本 job 每天 17:50 才跑 ——
    夜里(17:50 之后)改参并当场登记的,第二天 17:50 被当成「新事件」⇒ 触发读数被清空、日报报红
    (施工会话多在夜里,这是常态而非边角)。改认:触发读数非空 ∧ 人写入时刻晚于上一轮检查
    (`updated_at > last_checked_at` · 本 job 每轮把两列同时写成 now())∧ 改参日不早于上一轮检查日。
    后一条防「旧改参的旧触发读数」被当成本次的登记。
    """
    if not row.get("change_trigger"):
        return False
    lc, chk, upd_at = row.get("last_changed_on"), row.get("last_checked_at"), row.get("updated_at")
    if lc is None or not isinstance(chk, datetime) or not isinstance(upd_at, datetime):
        return False
    chk_d = chk.astimezone(_CN).date() if chk.tzinfo else chk.date()
    return upd_at > chk and lc >= chk_d


def change_log_updates(
    row: dict[str, Any], live_txt: str | None, today: date
) -> tuple[dict[str, Any], bool]:
    """→ (本轮要写的变更日志列, 是否检出改参)· 纯函数.

    `code_value` = 机器上一次渲染的真值(基线)。第一次见到(基线 NULL)只建基线、不报改参。
    真变了:
      · 人已当天登记(`last_changed_on == today` · 先跑了 `register_constant_change.py`)⇒ 补 `prev_value`(若空)、
        刷 `current_value`,**保留 `change_trigger`**;
      · 否则 = 新事件 ⇒ `prev_value` = 旧 `current_value` · `last_changed_on` = today · `change_trigger` 清空(等人写)。
    """
    upd: dict[str, Any] = {}
    if live_txt is None:
        return upd, False
    upd["code_value"] = live_txt
    if not detect_change(row.get("code_value"), live_txt):
        return upd, False
    upd["current_value"] = live_txt
    if row.get("last_changed_on") == today or _human_logged_since_last_check(row):
        upd["prev_value"] = row.get("prev_value") or row.get("current_value")
    else:
        upd["prev_value"] = row.get("current_value")
        upd["last_changed_on"] = today
        upd["change_trigger"] = None
    return upd, True


def _judge_track1_only(row: dict[str, Any]) -> tuple[str, str, str | None]:
    """轨2 无观测时,**看轨1 能不能单独定论**(2026-08-16 · 此前这一步完全不存在).

    ## 什么情况下轨1 单独就够

    `kind=limit/quota/window` 且轨1 算的是**窗口内实测最大值**:
    `MAX(观测) > 上限` 是**算术**不是统计 —— 数据里确实存在超过上限的个体,那就一定被截过。
    再多探针也不会改变这个结论。真核 @2026-08-16 两条:
      · `daily_basic.SERIES_MAX_ROWS=180` vs MAX **240** ⇒ 结构性触顶
      · `event_sentinel.PER_SOURCE_QUOTA=60` vs MAX **109** ⇒ 7 天 1,431 个窗中 19 个超配额

    ## 什么情况下不够 —— 且必须诚实说不够

    `kind=threshold/factor/judgment`:轨1 算的是分布的某个分位,而**闸的方向没有被登记**
    (「≥阈值算命中」还是「≤阈值算命中」),拿分位跟阈值比会得出方向相反的结论。
    ⇒ 这些返 `track1_only`,把观测摆出来,**不下命中/未命中的判断**。

    🔴 **刻意不用 `unknown`**:那一档的语义是「探针跑了但样本不足」,与「轨1 有数、轨2 没埋点」
    是两回事;混成一档就再也分不清「该去补样本」还是「该去埋探针」。
    """
    ref, ref_key = _observed_ref_key(row)
    if ref is None:
        return "no_probe", "两轨都无观测(既没埋探针,分布 SQL 也没算出东西)", None
    kind = str(row.get("kind") or "")
    try:
        val = float(str(row.get("current_value")))
    except (TypeError, ValueError):
        return (
            "track1_only",
            f"轨1 观测 {ref_key}={ref:g} · 常量非数值,无法比对(轨2 未埋探针)",
            None,
        )
    # 🔴 2026-10-03 升级质量复核:算术定论只对「被截的那个量」的实测最大 / 分位成立 —— 观测键必须是
    #    `p95` / `observed`(登记约定:分布 SQL 把那个量的 MAX / 分位 alias 成它们)。直方图首行的 `count`、
    #    填充率 `fill`、桶号 `b` 不是被窗截的量:`QUANT_LAST_MIN=15` 对 `{b:1,count:10}`、`LOOKBACK_DAYS=14` 对
    #    `{count:N}`、`IGNITION_RUN_GAP_TD=10` 对 `{run_n,count}` —— 行数一过窗口值就会被判「确有个体被截断」(假红,
    #    与 10-03 收尾改 judgment 的三条同型)。
    if kind in ("limit", "quota", "window") and ref_key in _CAP_MEASURE_KEYS and ref > val:
        return (
            "saturated",
            f"🔴 轨1 单独定论:窗口内实测最大 {ref:g} > 上限 {val:g} ⇒ **确有个体被截断**"
            f"(算术,不是统计 —— 不需要轨2 佐证)。轨2 未埋探针,无法给出触顶**频率**",
            "track1_only:轨2 未埋探针 ⇒ 无互核",
        )
    return (
        "track1_only",
        f"轨1 有观测({ref_key}={ref:g} vs 常量 {val:g})但不足以单独定论"
        f"(kind={kind or '未标'} · 闸的方向未登记)· 轨2 未埋探针 ⇒ 待互核",
        None,
    )


def _cross(
    row: dict[str, Any],
    probe: dict[str, Any],
    *,
    expect_capped: bool | None = None,
    expect_hit: bool | None = None,
) -> str | None:
    """两轨互核 · 注册表重算出的分布 vs 生产实际观测.

    只在**注册表侧真的算出了东西**时才下结论 —— 没有轨1 就没有互核,
    这时返 None 而不是 'agree'(把「没核」说成「核过了一致」是这套机制最容易犯的谎)。
    """
    obs = row.get("observed_json")
    if not isinstance(obs, dict) or not obs:
        return None
    try:
        val = float(str(row.get("current_value")))
    except (TypeError, ValueError):
        return None
    # 约定:分布 SQL 返一列 `p95`(或 `observed`)= 该常量所度量分布的高分位
    ref = obs.get("p95", obs.get("observed"))
    if ref is None:
        return None
    ref = float(ref)
    if expect_capped is not None:
        predicted = ref >= val
        if predicted != expect_capped:
            return (
                f"disagree:轨1 按分布 p95={ref:g} vs 常量 {val:g} 预测"
                f"{'会' if predicted else '不会'}触顶,轨2 实测{'触顶' if expect_capped else '未触顶'}"
                " ⇒ 分布 SQL 或生产读取面有一个不对"
            )
        return "agree"
    if expect_hit is not None:
        predicted = ref >= val
        if predicted != expect_hit:
            return (
                f"disagree:轨1 按分布 p95={ref:g} vs 阈值 {val:g} 预测"
                f"{'有' if predicted else '无'}命中,轨2 实测{'恒命中' if expect_hit else '恒不命中'}"
            )
        return "agree"
    return "agree"


# ════════════════════════════════════════════════════════════════
# job
# ════════════════════════════════════════════════════════════════


# 🪦 轨2 第二来源「库内留痕重放」(AUDIT-2026-10-29 A13 · `db_trail_probes` / `size_dev_trail_probes` / `DB_TRAIL_WINDOW_DAYS`)
#    只服务过已删的下偏闸那两条容差(闸随 DEC-342 死件确认删 · 12-03)⇒ 这一路没有用户,一并删。`judge` 里 `source == 'db_trail'`
#    那一支留着(通用判读 · 读探针自己带的来源字段 · 以后有判定逐笔落库的闸要接第二来源照这个形状接)。


def run_constants_check(now: datetime | None = None) -> dict[str, Any]:
    n = now or now_cn()
    probes = parse_probes(n - timedelta(days=PROBE_WINDOW_DAYS))
    with db_session() as conn, conn.cursor() as cur:
        cur.execute("SELECT * FROM constant_registry ORDER BY const_key")
        rows = [dict(r) for r in cur.fetchall()]

    flagged: list[str] = []
    counts: dict[str, int] = {}
    changes: list[str] = []
    change_log_missing: list[str] = []
    for row in rows:
        obs = recompute_distribution(row.get("distribution_sql"))
        if obs is not None:
            row["observed_json"] = obs
        resolved, live = read_live_value(str(row.get("module") or ""))
        fresh, align_note = align_probe_to_live(
            probes.get(str(row.get("probe_key") or row["const_key"])), live if resolved else None
        )
        probe, retain_note = effective_probe(fresh, row.get("probe_json"), n.date())
        if align_note and fresh is None:
            probe, retain_note = None, None  # 改参后还没新样本:不沿用改参前的落库观测
        status, detail, cross = judge(row, probe)
        for note in (retain_note, align_note):
            if note:
                detail = f"{detail} · {note}"
        # ISSUE-0817C · 登记面自核:对象不在代码里 = 注册表在讲一个不存在的数(与 no_probe「没测」是两回事)
        missing = verify_symbol(str(row.get("module") or ""))
        if missing:
            detail = f"{missing} · {detail}"
        counts[status] = counts.get(status, 0) + 1
        if (
            missing
            or status in ("saturated", "never_hit", "always_hit", "drifted")
            or (cross and cross.startswith("disagree"))
        ):
            flagged.append(f"{row['const_key']}={row['current_value']} · {detail} · {cross or ''}")
        # 判据五件 ⑤ · 变更日志(DEC-259):源码真值 vs 上次渲染(机器 ↔ 机器)· `live` 上面已读
        live_txt = live_value_text(live) if resolved else None
        log_upd, changed = change_log_updates(row, live_txt, n.date())
        trigger_after = (
            log_upd.get("change_trigger", row.get("change_trigger"))
            if changed
            else row.get("change_trigger")
        )
        if changed:
            changes.append(
                f"{row['const_key']} · {log_upd.get('prev_value')} → {live_txt} · {log_upd.get('last_changed_on') or row.get('last_changed_on')}"
            )
        last_changed = log_upd.get("last_changed_on", row.get("last_changed_on"))
        if last_changed is not None and not trigger_after:
            change_log_missing.append(f"{row['const_key']}({last_changed})")
            flagged.append(
                f"{row['const_key']} 🔴 改参无变更日志 · {log_upd.get('prev_value', row.get('prev_value'))} → "
                f"{log_upd.get('current_value', row.get('current_value'))} · {last_changed} · "
                "补:scripts/register_constant_change.py --key … --trigger …"
            )
        set_sql = (
            "observed_json=%s, probe_json=%s, status=%s, status_detail=%s, cross_check=%s, "
            "last_checked_at=now(), updated_at=now()"
        )
        params: list[Any] = [
            json.dumps(obs, ensure_ascii=False, default=str) if obs is not None else None,
            json.dumps(probe, ensure_ascii=False, default=str) if probe else None,
            status,
            detail,
            cross,
        ]
        for col in (
            "code_value",
            "current_value",
            "prev_value",
            "last_changed_on",
            "change_trigger",
        ):
            if col in log_upd:
                set_sql += f", {col}=%s"
                params.append(log_upd[col])
        params.append(row["const_key"])
        with db_session() as c2, c2.cursor() as cur2:
            cur2.execute(f"UPDATE constant_registry SET {set_sql} WHERE const_key=%s", params)
            c2.commit()

    res: dict[str, Any] = {
        "date": n.date().isoformat(),
        "n_constants": len(rows),
        "n_probe_keys": len(probes),
        "counts": counts,
        "flagged": flagged[:20],
        # DEC-259 · 变更日志:本轮检出的改参 · 仍无触发读数的改参(人没补)
        "changes": changes,
        "change_log_missing": change_log_missing,
    }
    if flagged:
        # 接既有告警链(同 ISSUE-0815AA 手法 · 不新造机制)· 明细由 18:20 运维日报摆出来
        res["error"] = f"{len(flagged)} 个常量失效:" + " / ".join(flagged[:3])[:180]
    logger.info(f"constants_check · {res}")
    return res


@scheduled_job(trigger="cron", operation="constants_check", hour=17, minute=50)
def job_constants_check() -> dict[str, Any]:
    """北京 17:50 · 常量双轨遥测(含周末)· 排在运维日报 18:20 前。"""
    return run_constants_check()


__all__ = [
    "change_log_updates",
    "detect_change",
    "judge",
    "live_value_text",
    "parse_probes",
    "read_live_value",
    "recompute_distribution",
    "run_constants_check",
    "verify_symbol",
]
