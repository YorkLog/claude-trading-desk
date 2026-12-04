"""主线侦察台账(`mainline_scout_ledger` · _R6_LEDGER.md 迁 PG · v6 组B · 2026-08-27)

⚠️ v6 切换批钦定(2026-08-27 · 00-PLAN §0 / AUDIT T2-⑪)· 重大变更需用户当场拍板

## 它治什么(铁律 43.2:换载体,不是加纪律)

`knowledge-base/industry-supply-chain/_R6_LEDGER.md` 是 R6 概念侦察的跨档台账
(「连续 ≥2 档不升格必须给出更强排除理由」的判据源)——**纯 md + 零机器面**:
连续档数靠 LLM 自己读上一节数,漏读 = 判据静默失效,且没有任何东西会发现。
迁 PG 后 streak 由函数自算、跨档判据可被机器验证、scout 态成为主线的结构化前置态。

## 读写方

- 0-LLM 侧:本模块(job/脚本直调)
- LLM 侧(ICR / weekly / 研判场 append):走 MCP 写口(→ C 组,INTERFACES §6 已登);
  **过渡期写口未上线前 md 照旧,不删**(双写期以 PG 为准的切换由 D 组 spec 落)
"""

from __future__ import annotations

import datetime as _dt
import re
from typing import Any

from psycopg.types.json import Jsonb

VERDICTS = ("promote", "exclude", "watch")

#: 跨档棘轮的「理由长度」底线 —— md 台账时代的原病样本是「缺纵深」「资金没到」这类 3-6 字
#: 打发(ICR spec 原文点名 CIPS / 太赫兹两例)。20 字挡住一句话打发、放行一句真结论。
#: 它只是**下限**,不是「够 20 字就算更强」——「更强」判不了,机器只守可守的那一半。
MIN_REASON_CHARS = 20


def _prev_eval(
    conn: Any,
    *,
    concept_key: str,
    eval_date: _dt.date,
    source_task: str | None,
) -> dict[str, Any] | None:
    """「上一档」的唯一定义(棘轮与 streak 共用 · `#609` · 2026-09-16)。

    档序 = `(eval_date, id)`:同一天两个任务各写一档就是**两档**(周日 ICR 白天 + 周会 19:30 重叠日)。
    - 新写一档:上一档 = 同概念 `eval_date <= d` 里最后一档(含同日别的任务那档);
    - 刷新已有的 (concept, d, task) 那档:上一档 = 它之前那档(`eval_date < d` 或同日 `id` 更小),
      **不含它自己**(否则刷新一次 streak 就自增一次)。
    """
    own_id: int | None = None
    if source_task:
        with conn.execute(
            "SELECT id FROM mainline_scout_ledger "
            "WHERE concept_key = %s AND eval_date = %s AND source_task = %s",
            (concept_key, eval_date, source_task),
        ) as cur:
            own = cur.fetchone()
        own_id = int(own["id"]) if own else None
    if own_id is None:
        sql = (
            "SELECT id, streak_evals, verdict, verdict_reason, source_task, eval_date "
            "FROM mainline_scout_ledger WHERE concept_key = %s AND eval_date <= %s "
            "ORDER BY eval_date DESC, id DESC LIMIT 1"
        )
        params: tuple[Any, ...] = (concept_key, eval_date)
    else:
        sql = (
            "SELECT id, streak_evals, verdict, verdict_reason, source_task, eval_date "
            "FROM mainline_scout_ledger WHERE concept_key = %s "
            "AND (eval_date < %s OR (eval_date = %s AND id < %s)) "
            "ORDER BY eval_date DESC, id DESC LIMIT 1"
        )
        params = (concept_key, eval_date, eval_date, own_id)
    with conn.execute(sql, params) as cur:
        prev = cur.fetchone()
    return dict(prev) if prev else None


def check_cross_round_ratchet(
    conn: Any,
    *,
    concept_key: str,
    eval_date: _dt.date,
    verdict: str,
    verdict_reason: str | None,
    source_task: str | None = None,
) -> str | None:
    """跨档棘轮 · **判据的唯一实现**(写入前判 · 返回 None = 放行,否则返回可读拒因)。

    ## 为什么单独抽出来

    棘轮判据本来在两处各写一遍(`append_scout_eval` 的返回旗 + MCP 写口的拦截),
    两处会漂 —— 那正是本仓反复踩的「镜像对只更新一边」(铁律 40.2)。收口到本函数后
    只有一处定义「什么叫不升格」「多长算给了理由」。

    ## 判据(对应 ICR spec:「连续 ≥2 档**不升格**必须给出比上档更强的排除理由或强制 probe」)

    - **不升格 = `verdict != 'promote'`**(含 `watch`)。`watch` 是三个 verdict 里最容易被
      当默认值的那个,漏掉它 = 概念挂在 watch 上第 2/5/10 档都不触发棘轮,
      而「永远不升格也不排除」恰恰是本台账要治的病。
    - 「更强」机器判不了,只守两条**可机械判**的底线(它们正是原病的形状):
      ① 理由 ≥ `MIN_REASON_CHARS` 字 —— 治「一句话打发」
      ② 理由不得与上一档**逐字相同** —— 治「每档复制粘贴同一句」
    """
    if verdict == "promote":
        return None
    # `source_task` 给了才能识别「这是在刷新自己那档」;没给按新档算(与 append 同一函数,不会漂)
    prev = _prev_eval(conn, concept_key=concept_key, eval_date=eval_date, source_task=source_task)
    if prev is None:
        return None  # 首档不设门槛(恒响的闸和恒不响的闸一样没用)
    streak = int(prev["streak_evals"]) + 1
    if streak < 2:
        return None
    reason = (verdict_reason or "").strip()
    if len(reason) < MIN_REASON_CHARS:
        return (
            f"跨档棘轮:`{concept_key}` 已是连续第 {streak} 档不升格"
            f"(上档 verdict={prev['verdict']}),verdict_reason 必须 ≥{MIN_REASON_CHARS} 字 ·"
            f" 收到 {len(reason)} 字。「缺纵深」这类一句话打发正是本台账要治的病 ——"
            "写不出更强理由就该 promote,或真做一次 probe 再来。"
        )
    prev_reason = (prev["verdict_reason"] or "").strip()
    if prev_reason and reason == prev_reason:
        return (
            f"跨档棘轮:`{concept_key}` 连续第 {streak} 档不升格,"
            "而 verdict_reason 与上一档**逐字相同** ⇒ 不构成「更强的理由」。"
            "要么给出新证据(probe 结论 / 真调数据),要么改判 promote。"
        )
    return None


#: 🔴 #964(2026-10-18 周会)· 概念身份 = `metrics.concept_code`(同花顺概念 / 行业代码 · 如 `885791.TI`)。
#:   键是人起的名字,同一个概念会被不同任务起成两把键:知识产权保护 885791.TI 10-11 周会开成
#:   `intellectual_property_protection`、10-15 研判场又开成 `ip_protection_copyright_concept` ⇒ 「连续 2 周在榜 = 强制处置」
#:   的 streak 按键算,两边各从 1 数起,要靠 10-18 ICR 手工发现再并键。治:写口必答身份,同一代码只许挂一把活键。
CONCEPT_CODE_KEY = "concept_code"
#: 没有单一代码的(跨概念主题 / 自定义产业环)写这个键说明为什么 —— 不许空着让身份核对静默放行
CONCEPT_CODE_NA_KEY = "concept_code_na"
#: 并键:旧键最后一档写 `merged_into_key=<新键>` ⇒ 之后同一代码只认新键
MERGED_INTO_KEY = "merged_into_key"
MIN_CODE_NA_CHARS = 6
#: 🔴 `#1078` ②(2026-11-02):`leisure_snack_food` 前后挂过 `001042_307918`(iFinD 环节板块)与 `884233.TI`(同花顺概念)
#:   两个命名空间的码 —— 原判据只拦「同一代码挂两把键」,不拦「同一把键换代码」⇒ 补:同键换代码要写理由;另拦格式错的串。
#:   合法格式 = 概念目录 `ths_concept_index` 里的两种(现查 @2026-11-02:`NNNNNN.XX` 736 · `001042_NNNNNN` 412 · 别无他形;
#:   台账历史 607 条带码的全在这两形里)
CONCEPT_CODE_RE = re.compile(r"^(?:\d{6}\.[A-Z]{2}|001042_\d{6})$")
CODE_CHANGE_KEY = "concept_code_changed"
#: 🔴 台账 #1139 ①(2026-11-11 · 周会 11-08 D7):伞键覆盖的同族概念代码(如 scout 1167 / 1205 的伞键把
#:   网络游戏 885603 · 酒店 884167 一并评了、排除了)—— 它们此前只躺在 metrics 自由键与理由里,#964 按代码查重查不到
#:   ⇒ 下一个席位可能新开键写 watch 绕过研判场已做的排除。⇒ `metrics.covered_codes = [代码…]`(格式同 `concept_code`):
#:   写口校格式、新键的 `concept_code` 落在别的伞键的覆盖面里 ⇒ 拒(点名伞键);确要从伞里拆出单独立键 ⇒
#:   `metrics.split_from_umbrella` 写 ≥ MIN_CODE_NA_CHARS 字理由。读口 `read_scout_state(code=…)` 按代码反查(主码 ∪ 覆盖面)。
COVERED_CODES_KEY = "covered_codes"
SPLIT_FROM_UMBRELLA_KEY = "split_from_umbrella"
#: 一把伞键最多登记几个覆盖代码(防把整个概念目录塞进来)
MAX_COVERED_CODES = 30


def normalize_covered_codes(metrics: dict[str, Any] | None) -> tuple[list[str] | None, str | None]:
    """`metrics.covered_codes` → (大写去空白去重后的清单, 拒因)· 没写 ⇒ (None, None)(纯函数 · #1139 ①)."""
    raw = (metrics or {}).get(COVERED_CODES_KEY)
    if raw is None:
        return None, None
    if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
        return (
            None,
            f'`metrics.{COVERED_CODES_KEY}` 必须是代码字符串列表(如 ["885603.TI", "884167.TI"])',
        )
    codes = list(dict.fromkeys(s.strip().upper() for s in raw if s.strip()))
    bad = [c for c in codes if not CONCEPT_CODE_RE.match(c)]
    if bad:
        return None, (
            f"`metrics.{COVERED_CODES_KEY}` 里 {bad[:5]} 不是概念目录里的代码格式"
            "(同花顺 6 位数字 + 后缀如 885603.TI · 或 iFinD 环节板块如 001042_307918)"
        )
    if len(codes) > MAX_COVERED_CODES:
        return (
            None,
            f"`metrics.{COVERED_CODES_KEY}` 最多 {MAX_COVERED_CODES} 个 · 收到 {len(codes)}",
        )
    return codes, None


#: 理由里的概念代码(同花顺 88xxxx 段 · 可带 `.TI` · iFinD 环节板块 `001042_NNNNNN`)—— 个股码(00 / 30 / 60 / 68 / 92 段)不吃
_REASON_CODE_RE = re.compile(
    r"(?<![\d_.])(88\d{4})(?:\.([A-Z]{2}))?(?![\d])|(?<![\d])(001042_\d{6})(?![\d])"
)


def _code_base(c: str) -> str:
    """概念代码去后缀的 6 位主体(`881132.TI` → `881132` · `001042_307918` 原样)· 比对用(纯函数)."""
    s = str(c or "").strip().upper()
    return s.split(".", 1)[0] if "." in s else s


def covered_codes_hint(verdict_reason: str | None, metrics: dict[str, Any] | None) -> str | None:
    """理由里点名了概念代码,而 `concept_code` / `covered_codes` 都没收它 ⇒ 回执一句提示(纯函数 · 只提示不拒 · #1242 R7 ③).

    11-12 研判场 scout 1398 的理由点名同族上位「黑色家电 881132」、11-15 ICR scout 1411 同型,两档 `covered_codes` 都空
    ⇒ 下一个席位按代码查 881132 查空、可能新开键写 watch 绕过已做的排除。只认代码(只写名字的提不了);
    只是对照提了一句、没一并评它的,照提示也不必改。
    """
    have = {_code_base(c) for c in (normalize_covered_codes(metrics)[0] or [])}
    own = concept_code_of(metrics)
    if own:
        have.add(_code_base(own))
    seen: dict[str, str] = {}
    for m in _REASON_CODE_RE.finditer(str(verdict_reason or "")):
        full = m.group(3) or f"{m.group(1)}.{m.group(2) or 'TI'}"
        base = _code_base(full)
        if base not in have:
            seen.setdefault(base, full)
    if not seen:
        return None
    codes = list(seen.values())
    return (
        f"理由里点名了概念代码 {' / '.join(codes[:8])},`metrics.{COVERED_CODES_KEY}` 没收它们 ⇒ 若是一并评了的同族上位 / 同族概念,"
        f"把代码写进 `{COVERED_CODES_KEY}`(重交本档即刷新 · 不写下一个席位按代码查会查空、新开键写 watch 就绕过了这次裁定 · #1242);"
        "只是对照提一句、没一并评的不用写(只提示不拒)"
    )


def _covered_conflict(conn: Any, codes: list[str], concept_key: str) -> str | None:
    """伞键要覆盖的代码已是**别的活键的主码** ⇒ 拒并点名那把键(同一代码只许一把键 · #964 · 并进本键的不算)· 无冲突 ⇒ None."""
    if not codes:
        return None
    with conn.execute(
        "SELECT * FROM (SELECT DISTINCT ON (concept_key) concept_key, eval_date, metrics "
        "FROM mainline_scout_ledger WHERE concept_key <> %s ORDER BY concept_key, eval_date DESC, id DESC) t "
        "WHERE upper(btrim(t.metrics->>%s)) = ANY(%s)",
        (concept_key, CONCEPT_CODE_KEY, codes),
    ) as cur:
        rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        mm = r.get("metrics") or {}
        if str(mm.get(MERGED_INTO_KEY) or "").strip() == concept_key:
            continue
        return (
            f"覆盖面里的 {concept_code_of(mm)} 已是键 `{r['concept_key']}` 的主码(最近一档 {r['eval_date']})⇒ "
            f"别在伞里重复覆盖(同一代码只许一把键);那把键要并进来就在它那边写一档 `metrics.{MERGED_INTO_KEY}=`"
            f"`{concept_key}`(#964 · #1139 ①)。"
        )
    return None


def _umbrella_of(conn: Any, code: str, concept_key: str) -> dict[str, Any] | None:
    """别的键**最新一档**的覆盖面里有这个代码 ⇒ 那把伞键的最新一档(并进本键的不算)· 没有 ⇒ None."""
    with conn.execute(
        "SELECT * FROM (SELECT DISTINCT ON (concept_key) concept_key, eval_date, source_task, verdict, metrics "
        "FROM mainline_scout_ledger WHERE concept_key <> %s ORDER BY concept_key, eval_date DESC, id DESC) t "
        "WHERE t.metrics -> %s ? %s",
        (concept_key, COVERED_CODES_KEY, code),
    ) as cur:
        rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        if str((r.get("metrics") or {}).get(MERGED_INTO_KEY) or "").strip() == concept_key:
            continue
        return r
    return None


def concept_code_of(metrics: dict[str, Any] | None) -> str | None:
    """metrics 里的概念代码(去空白 · 大写)· 没有 ⇒ None(纯函数)."""
    v = (metrics or {}).get(CONCEPT_CODE_KEY)
    s = str(v).strip().upper() if v is not None else ""
    return s or None


def _latest_code(conn: Any, concept_key: str) -> str | None:
    """这把键最近一档挂的概念代码(大写去空白)· 没挂过 ⇒ None."""
    with conn.execute(
        "SELECT upper(btrim(metrics->>%s)) AS c FROM mainline_scout_ledger "
        "WHERE concept_key = %s AND metrics ? %s ORDER BY eval_date DESC, id DESC LIMIT 1",
        (CONCEPT_CODE_KEY, concept_key, CONCEPT_CODE_KEY),
    ) as cur:
        row = cur.fetchone()
    if not row:
        return None
    return row.get("c") if isinstance(row, dict) else row[0]


def check_concept_identity(
    conn: Any, *, concept_key: str, metrics: dict[str, Any] | None
) -> str | None:
    """概念身份核对 · **判据的唯一实现**(写入前判 · None = 放行,否则返回可读拒因 · #964).

    ① metrics 必带 `concept_code`,或带 `concept_code_na`(≥ MIN_CODE_NA_CHARS 字 · 说明为什么没有单一代码);
    ② 同一 `concept_code` 已挂在**别的活键**下 ⇒ 拒,点名那把键(并键链 `merged_into_key` 跟到底);
       本档自己在并键(`merged_into_key` 有值)⇒ 放行 —— 这一档就是在把旧键收口;
       但留下的键挂的是**另一个代码** ⇒ 拒(代码不同 = 两个概念 · 并了覆盖债就盖不到被并的那个 · `#1078` ①);
    ③ 同一把键换代码要写理由(`#1078` ②)。
    ④ `covered_codes` 格式要对;本键的代码落在别的伞键的覆盖面里 ⇒ 拒,点名伞键(要拆出来写 `split_from_umbrella` 理由 · #1139 ①)。
    """
    m = metrics or {}
    cov, cov_err = normalize_covered_codes(m)
    if cov_err:
        return cov_err
    clash = _covered_conflict(conn, cov or [], concept_key)
    if clash:
        return clash
    code = concept_code_of(m)
    if code is None:
        na = str(m.get(CONCEPT_CODE_NA_KEY) or "").strip()
        if len(na) < MIN_CODE_NA_CHARS:
            return (
                f"概念身份缺失:`{concept_key}` 的 metrics 要带 `{CONCEPT_CODE_KEY}`(同花顺概念 / 行业代码 · 如 885791.TI ·"
                f" query_concept_flow / query_industry_flow 行上有),没有单一代码的写 `{CONCEPT_CODE_NA_KEY}`"
                f"(≥{MIN_CODE_NA_CHARS} 字说明为什么)。键是人起的名字,同一概念被起成两把键时 streak 会断(#964)。"
            )
        return None
    if not CONCEPT_CODE_RE.match(code):
        return (
            f"概念代码 `{code}` 不是概念目录里的代码格式(同花顺 6 位数字 + 后缀如 884233.TI · 或 iFinD 环节板块如 001042_307918"
            f" · 照 query_concept_flow / resolve_parallel_sectors 行上抄)"
            f";没有单一代码就写 `{CONCEPT_CODE_NA_KEY}`(`#1078` ②)"
        )
    merged_into = str(m.get(MERGED_INTO_KEY) or "").strip()
    if merged_into:
        # 🔴 `#1078` ①(2026-11-02):10-19 研判场把 family_doctor_concept(885981.TI 家庭医生)并进
        #    drg_dip_medical_insurance_it(885947.TI)—— 两个概念;此后周会覆盖债查 885981 只看到并走的旧键,
        #    留下的键的结论(10-25 watch · 11-01 exclude)盖不到它,11-01 研判场又在旧键上重评一档
        #    同一概念在两个命名空间(iFinD 环节板块 `001042_*` / 同花顺 `.TI`)各起过一把键时确实要并 ⇒ 写理由放行(评审 11-02)
        t_code = _latest_code(conn, merged_into)
        if (
            t_code
            and t_code != code
            and len(str(m.get(CODE_CHANGE_KEY) or "").strip()) < MIN_CODE_NA_CHARS
        ):
            return (
                f"并键要同一个概念:`{concept_key}` 挂 {code},留下的键 `{merged_into}` 挂 {t_code} —— 代码不同多半是两个概念,"
                f"不并键,各自落档;确属同一概念(如同一环节在 iFinD 环节板块与同花顺概念下各有一个码)就在 "
                f"`metrics.{CODE_CHANGE_KEY}` 写 ≥{MIN_CODE_NA_CHARS} 字理由(`#1078` ①)"
            )
        return None
    prev_code = _latest_code(conn, concept_key)
    if (
        prev_code
        and prev_code != code
        and len(str(m.get(CODE_CHANGE_KEY) or "").strip()) < MIN_CODE_NA_CHARS
    ):
        return (
            f"键 `{concept_key}` 上一档挂的是 {prev_code},这档写 {code} —— 同一把键换代码 streak 就不是同一个概念了;"
            f"确实换(上一档代码写错 / 概念改名)就在 `metrics.{CODE_CHANGE_KEY}` 写 ≥{MIN_CODE_NA_CHARS} 字理由(`#1078` ②)"
        )
    # 伞键核只管**新键**(这把键从没挂过代码):老键早于伞登记就挂着这个码 ⇒ 它的续写不拦(评审 2026-11-11 中 1 ·
    # 否则别的键一登覆盖面,老键 streak 就被卡断);伞键登覆盖面时压到老键主码的,由 `_covered_conflict` 在伞那一档拦
    umb = _umbrella_of(conn, code, concept_key) if prev_code is None else None
    if umb and len(str(m.get(SPLIT_FROM_UMBRELLA_KEY) or "").strip()) < MIN_CODE_NA_CHARS:
        return (
            f"概念 {code} 已在伞键 `{umb['concept_key']}` 的覆盖面里(最近一档 {umb['eval_date']} · {umb['source_task']} · "
            f"{umb['verdict']})⇒ 用那把键写,别新开键绕过它已做的裁定;确要从伞里拆出来单独立键,在 "
            f"`metrics.{SPLIT_FROM_UMBRELLA_KEY}` 写 ≥{MIN_CODE_NA_CHARS} 字理由(#1139 ①)。"
        )
    with conn.execute(
        "SELECT DISTINCT ON (concept_key) concept_key, eval_date, source_task, metrics "
        "FROM mainline_scout_ledger WHERE upper(btrim(metrics->>%s)) = %s AND concept_key <> %s "
        "ORDER BY concept_key, eval_date DESC, id DESC",
        (CONCEPT_CODE_KEY, code, concept_key),
    ) as cur:
        others = [dict(r) for r in cur.fetchall()]
    for o in others:
        merged = str((o.get("metrics") or {}).get(MERGED_INTO_KEY) or "").strip()
        if merged == concept_key:
            continue  # 那把旧键已并进本键
        target = merged or str(o["concept_key"])
        return (
            f"概念 {code} 已挂在键 `{target}` 下(最近一档 {o['eval_date']} · {o['source_task']})⇒ 用那把键写,"
            f"streak 才连得上;确属两把键要并,在旧键写一档 `metrics.{MERGED_INTO_KEY}=<留下的键>`(#964)。"
        )
    return None


def append_scout_eval(
    conn: Any,
    *,
    concept_key: str,
    eval_date: _dt.date,
    source_task: str,
    verdict: str,
    verdict_reason: str | None = None,
    metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """append 一次概念评估 · streak_evals 自算(同 concept 连续评估次数)· 幂等(同键刷新)

    🔴 **幂等键 = `(concept_key, eval_date, source_task)`(`#609` · 2026-09-16 · migration 0244 expand /
    0245 contract)**:此前是 `(concept_key, eval_date)`,周日 ICR(白天)与周会(19:30)评同一概念时
    后写静默覆盖前写 ⇒ 少算一档、前一档的理由与 metrics 丢失。现在同一天两个任务各占一档,
    档序按 `(eval_date, id)`,上一档的定义只在 `_prev_eval` 一处。
    ⚠️ 写法是显式 SELECT → UPDATE / INSERT,**不用 `ON CONFLICT`** —— 0244 加新唯一键、0245 才删旧键
    (expand/contract · 铁律 35),这段代码在两种约束形态下都成立;旧键未删前同日两任务写同一概念
    会撞 `uq_scout_concept_date`(PG 原错误如实抛,错误文本里有约束名)。

    跨档判据的机器面:返回体带 streak_evals / prev_verdict / prev_reason ——
    「连续 ≥2 档不升格必须给出更强排除理由」由调用方(spec/MCP 层)据此 enforce。

    🔴 **2026-08-30 订正:`不升格` = `verdict != 'promote'`,不是 `verdict == 'exclude'`。**
    旧实现只在 `exclude` 上抬旗 ⇒ **一个概念挂在 `watch` 上第 2/5/10 档都不触发棘轮**,
    而「概念永远挂着不升格也不排除」恰恰就是本台账要治的病(spec 原文:
    「连续 ≥2 档**不升格**必须给出比上档更强的排除理由或强制 probe」)。
    `watch` 是三个 verdict 里**最容易被当成默认值**的那个 ⇒ 漏掉它等于漏掉绝大多数真实场景。
    旧键 `needs_stronger_exclusion` 同步改名 `needs_stronger_reason`(语义已变,留旧名会误导)。
    """
    if verdict not in VERDICTS:
        raise ValueError(f"verdict 必须 ∈ {VERDICTS} · 收到 {verdict!r}")
    if not concept_key or not concept_key.strip():
        raise ValueError("concept_key 不许为空")
    if not source_task or not str(source_task).strip():
        raise ValueError("source_task 不许为空(它是幂等键的一部分 · `#609`)")
    cov, cov_err = normalize_covered_codes(metrics)
    if cov_err:
        raise ValueError(cov_err)
    if cov is not None:  # 覆盖面落库前归一(大写去空白去重 · 读口反查按这一形 · #1139 ①)
        metrics = {**(metrics or {}), COVERED_CODES_KEY: cov}
    prev = _prev_eval(conn, concept_key=concept_key, eval_date=eval_date, source_task=source_task)
    streak = (int(prev["streak_evals"]) + 1) if prev else 1
    prev_verdict = str(prev["verdict"]) if prev else None
    prev_reason = (prev["verdict_reason"] if prev else None) or None
    with conn.execute(
        "SELECT id FROM mainline_scout_ledger "
        "WHERE concept_key = %s AND eval_date = %s AND source_task = %s",
        (concept_key, eval_date, source_task),
    ) as cur:
        own = cur.fetchone()
    if own:
        with conn.execute(
            "UPDATE mainline_scout_ledger SET streak_evals = %s, verdict = %s, "
            "verdict_reason = %s, metrics = %s WHERE id = %s RETURNING id",
            (streak, verdict, verdict_reason, Jsonb(metrics or {}), int(own["id"])),
        ) as cur:
            row = cur.fetchone()
    else:
        with conn.execute(
            "INSERT INTO mainline_scout_ledger "
            "(concept_key, eval_date, source_task, streak_evals, verdict, verdict_reason, metrics) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id",
            (
                concept_key,
                eval_date,
                source_task,
                streak,
                verdict,
                verdict_reason,
                Jsonb(metrics or {}),
            ),
        ) as cur:
            row = cur.fetchone()
    return {
        "id": int(row["id"]),
        "concept_key": concept_key,
        "streak_evals": streak,
        "prev_verdict": prev_verdict,
        "prev_source_task": prev.get("source_task") if prev else None,
        "prev_reason": prev_reason,
        # 不升格 = promote 之外的全部(exclude ∪ watch)· 见函数 docstring 的 08-30 订正
        "needs_stronger_reason": streak >= 2 and verdict != "promote",
    }


#: `read_scout_state(compact=True)` 的理由截断长度(判互斥够用 · 逐字看上一档理由走单概念全文)
SCOUT_REASON_COMPACT_LEN = 200


def read_scout_state(
    conn: Any,
    *,
    active_only_days: int = 45,
    limit: int = 100,
    concept_prefix: str | None = None,
    verdict: str | None = None,
    compact: bool = False,
    code: str | None = None,
) -> list[dict[str, Any]]:
    """当前 scout 态(每 concept 最新一档 · 近 N 日有评估的)· 研判场/深研读.

    - 同日多档按 `id`(写入序)取最新(`#609` 幂等键含 source_task 后同日可有两档);
    - `concept_prefix`:concept_key 前缀过滤;`verdict`:只留**最新档**为该 verdict 的概念;
    - `code`(#1139 ①):按概念代码反查 —— 最新档的主码 `concept_code` 或覆盖面 `covered_codes` 含它的键
      (每行带 `code_match` = `primary` / `covered`)· 🔴 按代码反查**不受 `active_only_days` 窗限制**
      (写口的伞键核不设窗 ⇒ 读口也不设,否则 45 天没评的伞键查不到却照样拦写 · 评审 2026-11-11);
    - `compact`(`#641`):`verdict_reason` 截前 `SCOUT_REASON_COMPACT_LEN` 字(+ `verdict_reason_truncated`),
      `metrics` 换成 `metrics_keys`(键名清单)—— 45 日全量 30 概念曾返 52K 字符超工具上限。
    """
    if verdict is not None and verdict not in VERDICTS:
        raise ValueError(f"verdict 必须 ∈ {VERDICTS} 或省略 · 收到 {verdict!r}")
    inner_where = ["TRUE" if code else "eval_date >= CURRENT_DATE - %(days)s"]
    params: dict[str, Any] = {"days": active_only_days, "lim": limit}
    if concept_prefix:
        inner_where.append("concept_key LIKE %(pfx)s")
        params["pfx"] = f"{concept_prefix}%"
    outer: list[str] = []
    if verdict:
        outer.append("t.verdict = %(v)s")
        params["v"] = verdict
    want_code = str(code).strip().upper() if code else ""
    if want_code:
        outer.append(
            "(upper(btrim(t.metrics->>%(ck)s)) = %(code)s OR coalesce(t.metrics->%(cov)s, '[]'::jsonb) ? %(code)s)"
        )
        params.update({"ck": CONCEPT_CODE_KEY, "cov": COVERED_CODES_KEY, "code": want_code})
    outer_where = f"WHERE {' AND '.join(outer)} " if outer else ""
    with conn.execute(
        f"""
        SELECT * FROM (
            SELECT DISTINCT ON (concept_key)
                   concept_key, eval_date, source_task, streak_evals,
                   verdict, verdict_reason, metrics
            FROM mainline_scout_ledger
            WHERE {" AND ".join(inner_where)}
            ORDER BY concept_key, eval_date DESC, id DESC
        ) t {outer_where}ORDER BY concept_key LIMIT %(lim)s
        """,
        params,
    ) as cur:
        rows = [dict(r) for r in cur.fetchall()]
    if want_code:
        for r in rows:
            m0 = r.get("metrics") if isinstance(r.get("metrics"), dict) else {}
            r["code_match"] = "primary" if concept_code_of(m0) == want_code else "covered"
    if not compact:
        return rows
    for r in rows:
        reason = r.get("verdict_reason") or ""
        r["verdict_reason_truncated"] = len(reason) > SCOUT_REASON_COMPACT_LEN
        r["verdict_reason"] = reason[:SCOUT_REASON_COMPACT_LEN]
        m = r.pop("metrics", None)
        r["metrics_keys"] = sorted(m) if isinstance(m, dict) else []
        # `#837`(2026-10-07):强制处置标记在 compact 档也要原样露出 —— 周会手判「连续在榜但上周未落表」
        #   的行只在这个键上(streak_evals 仍是 1),ICR 0a 读 compact 只看得到键名就会漏判
        r["forced_disposition"] = (
            bool(m.get("forced_disposition")) if isinstance(m, dict) else False
        )
        # #1139 ①:伞键覆盖面在 compact 档也原样露出(判互斥 / 查重要看「这把伞盖了哪些代码」)
        if isinstance(m, dict) and m.get(COVERED_CODES_KEY):
            r[COVERED_CODES_KEY] = list(m[COVERED_CODES_KEY])
        r["compact"] = True
    return rows


__all__ = [
    "COVERED_CODES_KEY",
    "MIN_REASON_CHARS",
    "SCOUT_REASON_COMPACT_LEN",
    "SPLIT_FROM_UMBRELLA_KEY",
    "VERDICTS",
    "append_scout_eval",
    "check_cross_round_ratchet",
    "covered_codes_hint",
    "normalize_covered_codes",
    "read_scout_state",
]
