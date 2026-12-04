"""次日预期表三支:校验 · 旧键折算 · 成交钩子存第一版 · 次日结算(派工单 C 组 C5 · 规则 `holding.next_day_three_branches` · DEC-341).

## 是什么

每只持仓在下一个交易日的「预期表」三支(`beat` 超预期 · `inline` 符合 · `miss` 不及),每支 `{if: 能核对的读数句, do: 动作}`:
- **第一版**:买入成交那一刻,成交钩子把指令的 `next_day_plan` 三支(包 A 的入参 · 宽容读 `next_day_plan.{beat, inline, miss}`
  或 `next_day_plan.expect.{…}`)存进 `holding_next_day_expect`(`for_date` = 次一交易日 · `source='fill'`);
- **以剧本为准**:当晚庭写了持仓剧本 `holdings_scripts[i].expect`(`record_battle_plan` 写口校验 · 旧键 `auction{miss, meet}`
  照收并折算成 `miss` / `inline`)⇒ 那个交易日以剧本那一份为准(剧本住 `battle_plan_daily` · 不抄进本模块的表)。

## 结算(`settle`)

交易日 09:25 竞价后(`auction` · 09:26 竞价扳机那一班调)· 10:00(`10:00` · 分钟盯盘那一班调)· 夜里定格(`night` · 19:05 守护作业调)
各算一次:每一支的 `if` 编得成条件的(`card_judgement.compile_condition` 同一个编译器 · 只收 `stock.*` / `line.*` 键 · 一句里可以有
几段条件,全部成立才算这一支成立)按当天读数判 成立 / 不成立 / 判不出(`night_settlement.evaluate` 同一个判法);编不成的一律
「判不出」并写原因(只能人读)。结果落 `holding_expect_settlement`(供包 E 记分)。10:00 那一次:`miss` 成立 ⇒ 发**必答**
`holding_expect_miss`;`beat` 成立 ⇒ 发**必答** `holding_positive`(kind=`expect_beat`)。

读数从哪来:`stock.*` 键读 `line_member_tick` 这只票的行;竞价那一拍(`@09:25`)读 `market_snapshot_5min` 的 `tick_kind='auction'`
那一行(同名列 `pct_change` 等 · 成员表没有竞价拍);`line.*` 键读这只票当时所属线的 `line_tick_5min` 行。
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger

logger = get_logger("db")

BRANCHES: tuple[str, ...] = ("beat", "inline", "miss")
BRANCH_CN = {"beat": "超预期", "inline": "符合", "miss": "不及"}
# 🪦 旧写法 `{if, do}` 的形状门槛 `IF_MIN_CHARS`(8)/ `DO_MIN_CHARS`(4)—— 夜里剧本只收 `conds` 后不再被任何判据用 ⇒
#    DEC-342 死件确认删(12-03 · 普查第 14 项 · 种子行同批退)
CHECK_POINTS: tuple[str, ...] = ("auction", "10:00", "night")
#: 10:00 那一次结算从这一刻起做(分钟盯盘每分钟一拍 · 当天做过就不再做)
TEN_OCLOCK = time(10, 0)
#: 🔴 派工单 CFIX 第 11 条:10:00 那一次里判成 unknown(编得成条件、那一刻行情 / 读数没到)的行,分钟盯盘每拍重判到这个时点
#:   (行情到了就改判 · 改判留痕 `detail.rejudged`)· 过了照 unknown 定格(A 类 · 主会话定的截止)
UNKNOWN_REJUDGE_UNTIL = time(10, 30)
#: 两支同时成立时事件行写的那一句(结果互斥 · 保守的那支先认)
BOTH_MET_NOTE = "超预期与不及的条件同时成立 · 按不及"
#: 一句话里能编成条件的片段(`<字典键> <比较符> <值> [@HH:MM]` · 键前缀只认 stock / line)
#:   🔴 全盘复盘 12-03 B-9(M029「+」那半):值认带正负号的数(修前 `-?` 只认负号 ⇒ 执行官写 `stock.pct_change ≥ +1` 那一段编不成)
_COND_FRAG_RE = re.compile(
    r"(?P<c>(?:stock|line)\.[a-z0-9_]+\s*(?:>=|<=|==|!=|>|<|≥|≤|≠|=)\s*[+-]?[0-9A-Za-z_.:一-鿿]+?"
    r"(?:\s*@\s*\d{1,2}:\d{2})?)(?=$|[\s,,;;。、)】」]|且|并且|和)"
)
_ARROW_RE = re.compile(r"⇒|=>|→|->")

# ── 全盘复盘 12-03 B-9 · 写口只收机器编译得了的条件(M029 必修)─────────────────────────────────────
#: 「或」不收:一支里几条条件是「全部成立才算」;修前编译器把「A 或 B」两段都编出来当「且」判(12-01 27 行 0 行编成的一半原因)
_OR_RE = re.compile(r"或者?|\bor\b|\|\|", re.IGNORECASE)
#: 事后条件不收:次日预期表只对次一交易日的读数结算 ⇒ 「今天收盘封板」这类写今天的事第二天判不了
_POSTHOC_RE = re.compile(r"今天|今日|当天|本日")
#: 编得成的片段之间许出现的连接(空白 · 标点 · 且 / 并且 / 和)· 其余字 = 自然语言 ⇒ 要写进 note
_JOINER_RE = re.compile(r"^(?:[\s,\uff0c;\uff1b、。()\uff08\uff09]|且|并且|和|&)*$")
#: 写口拒收时给的正确格式一句(写口 · 夜里剧本写口同一句)
EXPECT_FORMAT_HINT = (
    "正确写法:每支 {conds: [{key: 读数字典的键(stock.* / line.*), op: '<' / '<=' / '>' / '>=' / '==' / '!=', "
    "value: 数(可带正负号 · +1 / -2), at: 'HH:MM'(可选 · 竞价写 09:25)}], note: 自然语言(可选)} · "
    "例 miss = {conds: [{key: 'stock.pct_change', op: '<', value: -2, at: '09:25'}], note: '低开超 2 个点且篮子续弱'} · "
    "一支里几条条件全部成立才算这一支成立 · 要表达「或」就拆:只留更早判得出的那一条,另一条写进 note"
)


def _value_text(v: Any) -> str:
    """条件值 ⇒ 编译器认的字面(数不写科学计数 · 真假写 true / false · 其余原样去空白)."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        s = f"{v:.6f}".rstrip("0").rstrip(".")
        return s if s not in ("", "-") else "0"
    return str(v).strip()


def cond_from_item(item: Any) -> tuple[dict[str, Any] | None, str | None]:
    """`{key, op, value, at?}` ⇒ (编好的条件 | None, 编不成的原因 | None)(纯函数 · 编译器 = `card_judgement.compile_condition`)."""
    from src.db.card_judgement import ConditionError, compile_condition

    if not isinstance(item, Mapping):
        return None, f"一条条件不是 {{key, op, value, at?}}(收到 {item!r})"
    key, op, val = (
        str(item.get("key") or "").strip(),
        str(item.get("op") or "").strip(),
        item.get("value"),
    )
    if not key or not op or val is None or (isinstance(val, str) and not val.strip()):
        return None, f"条件缺 key / op / value(收到 {dict(item)!r})"
    at = str(item.get("at") or "").strip()
    text = f"{key} {op} {_value_text(val)}" + (f" @{at}" if at else "")
    try:
        return compile_condition(text, allowed_prefixes=("stock", "line")), None
    except ConditionError as e:
        return None, str(e)[:200]


def compile_if_strict(text: Any) -> tuple[list[dict[str, Any]] | None, list[str]]:
    """旧写法 `if` 一句 ⇒ (条件列表 | None, 拒收原因)(纯函数 · 写口用):整句只许由编得成的片段与连接词组成;
    带「或」/ 写今天的事 / 夹自然语言 ⇒ 拒(自然语言写进 note)。"""
    from src.db.card_judgement import ConditionError, compile_condition

    t = str(text or "").strip()
    if not t:
        return None, ["条件是空句"]
    errs: list[str] = []
    if _OR_RE.search(t):
        errs.append(f"「{t[:60]}」带「或」—— 一支里几条条件是全部成立才算,写口不收「或」")
    if _POSTHOC_RE.search(t):
        errs.append(
            f"「{t[:60]}」写的是今天的事(事后条件)—— 次日预期表只对次一交易日的读数结算,今天收盘封没封第二天判不了"
        )
    if errs:
        return None, errs
    try:
        return [compile_condition(t, allowed_prefixes=("stock", "line"))], []
    except ConditionError:
        pass
    out: list[dict[str, Any]] = []
    rest = t
    for m in _COND_FRAG_RE.finditer(t):
        frag = m.group("c").strip()
        try:
            out.append(compile_condition(frag, allowed_prefixes=("stock", "line")))
        except ConditionError as e:
            errs.append(str(e)[:200])
        rest = rest.replace(m.group("c"), " ", 1)
    if not out and not errs:
        errs.append(
            f"「{t[:60]}」编不成条件(句子里没有 `<读数字典键> <比较符> <值> [@HH:MM]` 的片段)"
        )
    elif not _JOINER_RE.match(rest):
        errs.append(
            f"「{t[:60]}」里有编不成的话「{rest.strip()[:40]}」—— 自然语言写进 note,条件只留编得成的那几段"
        )
    return (out if not errs else None), errs


def normalize_branch(who: str, b: str, raw: Any) -> tuple[dict[str, Any] | None, list[str]]:
    """一支(新写法 `{conds, note?, do?}` · 旧写法 `{if, do?}` 只在整句编得成时收)⇒ (归一后的一支, 拒收原因)(纯函数).

    归一后:`{conds: [编好的条件…], if: 条件原句用「且」连起来, note, do}`;`do` 可写可不写(不及那一支必答走或留 · 不设默认走)。"""
    if not isinstance(raw, Mapping):
        return None, [f"{who}.{b}({BRANCH_CN[b]})缺"]
    errs: list[str] = []
    conds: list[dict[str, Any]] = []
    items = raw.get("conds")
    if items is not None:
        if not isinstance(items, list) or not items:
            errs.append(f"{who}.{b}.conds 必须是非空列表")
        else:
            for i, it in enumerate(items):
                c, why = cond_from_item(it)
                if c is None:
                    errs.append(f"{who}.{b}.conds[{i}]:{why}")
                else:
                    conds.append(c)
    elif str(raw.get("if") or "").strip():
        got, e2 = compile_if_strict(raw.get("if"))
        errs += [f"{who}.{b}.if:{x}" for x in e2]
        conds = got or []
    else:
        errs.append(f"{who}.{b}({BRANCH_CN[b]})没有条件 conds")
    note = str(raw.get("note") or "").strip() or None
    do = str(raw.get("do") or "").strip() or None
    if errs:
        return None, errs
    return {
        "conds": conds,
        "if": " 且 ".join(str(c.get("text") or "") for c in conds),
        "note": note,
        "do": do,
    }, []


def compile_branch(text: Any) -> tuple[list[dict[str, Any]] | None, str | None]:
    """一支的 `if` ⇒ (编好的条件列表 | None, 编不成的原因 | None)(纯函数).

    整句先试一次;不行再从句子里找 `<键> <比较符> <值> [@HH:MM]` 的片段逐段编;一段都编不成 ⇒ (None, 原因)。
    """
    from src.db.card_judgement import ConditionError, compile_condition

    t = str(text or "").strip()
    if not t:
        return None, "空句"
    try:
        return [compile_condition(t, allowed_prefixes=("stock", "line"))], None
    except ConditionError:
        pass
    out: list[dict[str, Any]] = []
    errs: list[str] = []
    for m in _COND_FRAG_RE.finditer(t):
        frag = m.group("c").strip()
        try:
            out.append(compile_condition(frag, allowed_prefixes=("stock", "line")))
        except ConditionError as e:
            errs.append(str(e)[:120])
    if out and not errs:
        return out, None
    if out and errs:
        return None, "有几段编不成:" + ";".join(errs)
    return None, "编不成条件(句子里没有 `<读数字典键> <比较符> <值> [@HH:MM]` 的片段)· 只能人读"


def validate_expect(who: str, expect: Any) -> list[str]:
    """夜里剧本 `expect` 三支形状(纯函数):对象 · 三支都在 · 每支只收新写法 `{conds: [{key, op, value, at?}], note?, do?}`
    (每条必须编得成 · `normalize_branch`)。

    🔴 主会话裁定(12-03 · 路 B 回执 §7 第 9 条):夜里剧本写口与盘中买入写口同一把尺 —— **只收机器编译得了的条件**;
    修前夜里这一道照收人话 `{if, do}`(编不成 ⇒ 次日判不出 · 12-01 那 27 行 0 行编成)。人话一支 ⇒ 拒并点名是哪一支、该怎么写
    (庭的规格由路 F 同批改成新写法 · 一次合入)。"""
    if not isinstance(expect, dict):
        return [
            f"{who} · expect 必须是对象 {{beat:{{conds, note?}}, inline:{{conds, note?}}, miss:{{conds, note?}}}}"
        ]
    errs: list[str] = []
    for b in BRANCHES:
        br = expect.get(b)
        if not isinstance(br, dict):
            errs.append(f"{who} · expect.{b}({BRANCH_CN[b]})缺 · {CONDS_HINT}")
            continue
        if br.get("conds") is not None:
            _nb, e = normalize_branch(f"{who} · expect", b, br)
            errs += e
            continue
        said = str(br.get("if") or "").strip()
        errs.append(
            f"{who} · expect.{b}({BRANCH_CN[b]})写的是人话"
            + (f"(if={said[:60]!r})" if said else "(没有 conds)")
            + f" —— 夜里剧本只收机器编译得了的条件:{CONDS_HINT}"
        )
    return errs


#: 三支新写法的一句提示(夜里剧本写口拒收时给 · 盘中写口同一句口径)
CONDS_HINT = (
    "每支写 conds=[{key: 读数字典的键, op: '<' | '<=' | '>' | '>=' | '==' | '!=', value: 数(可带正负号), at?: 'HH:MM'}](几条全部成立才算这一支)"
    ",自然语言写进 note,动作写进 do(可不写 · 不及那一支必答走或留 · 不设默认走);"
    "例 miss={conds:[{key:'stock.pct_change', op:'<', value:-2, at:'09:25'}], note:'竞价弱于篮子 2 个点'}"
)


def normalize_expect(expect: Mapping[str, Any]) -> dict[str, Any]:
    """三支归一(纯函数 · 调用方先过 `validate_expect`):新写法 `conds` 的那一支归一成 `{conds, if, note, do}` · 旧写法原样."""
    out: dict[str, Any] = {}
    for b in BRANCHES:
        br = expect.get(b)
        if not isinstance(br, Mapping):
            continue
        if br.get("conds") is not None:
            nb, e = normalize_branch("expect", b, br)
            if nb is not None and not e:
                out[b] = nb
            continue
        out[b] = dict(br)
    return out


def _split_if_do(text: str) -> dict[str, str]:
    t = str(text or "").strip()
    parts = _ARROW_RE.split(t, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        return {"if": parts[0].strip(), "do": parts[1].strip()}
    return {"if": t, "do": t}


def fold_auction(auction: Any) -> dict[str, Any]:
    """旧键 `auction{miss, meet}` ⇒ `{miss, inline}`(纯函数 · 每支按「⇒」拆成 if / do · 没有箭头 ⇒ 整句既是条件也是动作)."""
    if not isinstance(auction, dict):
        return {}
    out: dict[str, Any] = {}
    if str(auction.get("miss") or "").strip():
        out["miss"] = _split_if_do(str(auction["miss"]))
    if str(auction.get("meet") or "").strip():
        out["inline"] = _split_if_do(str(auction["meet"]))
    return out


def compile_expect(expect: Mapping[str, Any]) -> dict[str, Any]:
    """三支各编一次 ⇒ `{beat: {conds | None, why | None}, …}`(纯函数 · 缺的支不出键).

    🔴 B-9:写了 `conds`(新写法 · 写口已编过)⇒ 逐条按原句重编(读数字典改过也照现行的编)· 没写 ⇒ 旧写法编 `if`。"""
    out: dict[str, Any] = {}
    for b in BRANCHES:
        br = expect.get(b)
        if not isinstance(br, Mapping):
            continue
        items = br.get("conds")
        if isinstance(items, list) and items:
            got: list[dict[str, Any]] = []
            errs: list[str] = []
            for it in items:
                src = (
                    {
                        "key": it.get("key"),
                        "op": it.get("op"),
                        "value": it.get("value"),
                        "at": it.get("at"),
                    }
                    if isinstance(it, Mapping)
                    else it
                )
                c, why = cond_from_item(src)
                if c is None:
                    errs.append(str(why))
                else:
                    got.append(c)
            out[b] = (
                {"conds": got, "why": None}
                if got and not errs
                else {"conds": None, "why": "有几条编不成:" + ";".join(errs)}
            )
            continue
        conds, why = compile_branch(br.get("if"))
        out[b] = {"conds": conds, "why": why}
    return out


# rule:holding.next_day_three_branches
def normalize_script_expect(script: dict[str, Any]) -> tuple[list[str], list[str]]:
    """持仓剧本一段的次日预期表(写口用 · **原地**补 `expect` / `expect_compiled` / `expect_source`)→ (拒收原因, 回执提示).

    - 写了 `expect` ⇒ 按 `validate_expect` 核三支(🔴 主会话裁定 12-03 · §7 第 9 条:每支只收 `conds` · 人话拒并点名哪一支);
    - 只写了旧键 `auction{miss, meet}`(人话)⇒ 拒并给新写法(修前照收并折算 · 编不成 ⇒ 次日判不出);
    - 两样都没有 ⇒ 拒(每只持仓都要写次日预期表)。
    可选 `stop_basis` ∈ hold_15m / close / touch · `disaster_stop` > 0(写了就核)。
    """
    from src.db.trigger_ledger import STOP_BASIS_INPUTS

    c = str(script.get("code") or "")
    who = f"持仓 {c}"
    errs: list[str] = []
    hints: list[str] = []
    exp = script.get("expect")
    if exp not in (None, {}, ""):
        errs += validate_expect(who, exp)
        if not errs and isinstance(exp, dict):
            script["expect"] = normalize_expect(exp)
            script["expect_source"] = "expect"
    elif isinstance(script.get("auction"), dict) and fold_auction(script.get("auction")):
        errs.append(
            f"{who} · 只给了旧键 auction{{miss, meet}}(人话)—— 夜里剧本只收机器编译得了的次日预期表 expect{{beat, inline, miss}}:"
            f"{CONDS_HINT}"
        )
    else:
        errs.append(f"{who} · 明日剧本缺次日预期表 expect{{beat, inline, miss}}:{CONDS_HINT}")
    if isinstance(script.get("expect"), dict) and not errs:
        script["expect_compiled"] = compile_expect(script["expect"])
    sb = script.get("stop_basis")
    if sb not in (None, "") and str(sb).strip().lower() not in STOP_BASIS_INPUTS:
        errs.append(f"{who} · stop_basis 只收 {list(STOP_BASIS_INPUTS)} · 收到 {sb!r}")
    ds: Any = script.get("disaster_stop")
    if ds not in (None, ""):
        try:
            ok = float(ds) > 0
        except (TypeError, ValueError):
            ok = False
        if not ok:
            errs.append(f"{who} · disaster_stop 必须是正的价格(照抄账户卡的灾难止损)· 收到 {ds!r}")
    return errs, hints


def branches_from_next_day_plan(ndp: Any) -> dict[str, Any]:
    """买入指令的 `next_day_plan` ⇒ 三支(宽容读:`{beat, inline, miss}` 直接在里面 · 或在 `expect` 子键里)· 读不到 ⇒ {}."""
    if isinstance(ndp, str):
        try:
            ndp = json.loads(ndp)
        except ValueError:
            return {}
    if not isinstance(ndp, dict):
        return {}
    _inner = ndp.get("expect")
    src: dict[str, Any] = _inner if isinstance(_inner, dict) else ndp
    return {b: dict(src[b]) for b in BRANCHES if isinstance(src.get(b), dict)}


# rule:holding.next_day_three_branches
def store_fill_expect(
    conn: Any,
    *,
    code: str,
    for_date: date,
    decision_id: str,
    next_day_plan: Any,
    account_id: str = "main",
) -> dict[str, Any] | None:
    """成交钩子:把买入指令的次日预期表三支存成这只仓的第一版(同事务 · 不提交)· 没有三支 ⇒ None(不硬凑)."""
    br = branches_from_next_day_plan(next_day_plan)
    if not br:
        return None
    notes = [f"{b} 缺" for b in BRANCHES if b not in br]
    # 🔴 派工单 CFIX 第 11 条:放进保存点 —— 编译 / 落库出错只回滚这一段,不拖垮同事务的买入记账(修前整笔买入不记账);
    #    失败推 P0「这笔买入没有落下次日预期表」(当晚庭照常写剧本 · 次日以剧本为准)
    try:
        with conn.transaction():
            compiled = compile_expect(br)
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO holding_next_day_expect (for_date, account_id, code, source, source_ref, expect, "
                    "compiled, notes) VALUES (%(d)s, %(a)s, %(c)s, 'fill', %(ref)s, %(e)s, %(cp)s, %(n)s) "
                    "ON CONFLICT (for_date, account_id, code, source) DO UPDATE SET source_ref = EXCLUDED.source_ref, "
                    "expect = EXCLUDED.expect, compiled = EXCLUDED.compiled, notes = EXCLUDED.notes, updated_at = now()",
                    {
                        "d": for_date,
                        "a": account_id,
                        "c": code,
                        "ref": decision_id,
                        "e": Jsonb(br),
                        "cp": Jsonb(compiled),
                        "n": Jsonb(notes),
                    },
                )
    except Exception as e:  # noqa: BLE001 · 预期表落不下不拖垮记账(如实推 P0)
        err = f"{type(e).__name__}: {e!s:.160}"
        logger.critical(
            f"expect_settlement · {code} 买入 {decision_id[:8]} 的次日预期表没落下(记账照常)· {err}"
        )
        _push_fill_expect_p0(code=code, decision_id=decision_id, for_date=for_date, err=err)
        return {"for_date": for_date.isoformat(), "branches": [], "notes": notes, "error": err}
    return {"for_date": for_date.isoformat(), "branches": sorted(br), "notes": notes}


# rule:holding.next_day_three_branches
def _push_fill_expect_p0(*, code: str, decision_id: str, for_date: date, err: str) -> None:
    """「这笔买入没有落下次日预期表」P0 卡(派工单 CFIX 第 11 条 · 失败只日志)."""
    try:
        from src.feishu.alerts import _safe_send, _should_send
        from src.feishu.cards import CardPayload

        key = f"fill_expect_missing:{decision_id}"
        if not _should_send(key):
            return
        _safe_send(
            CardPayload(
                template="D",
                urgency="urgent",
                priority="urgent",
                title=f"🚨 P0 · {code} 这笔买入没有落下次日预期表 · {for_date.isoformat()}"[:200],
                info_lines=[
                    f"买入指令 {decision_id[:8]} 成交照常记账(持仓 · 止损腿都在)· 次日预期表第一版没存上:{err}",
                    f"{for_date.isoformat()} 10:00 那一次结算没有这只仓的三支(除非当晚庭在持仓剧本里写 expect)",
                ],
                guidance=["要做:今晚庭在这只仓的持仓剧本里写 expect 三支;开发会话查错因"],
                project_action_block="🚨 次日预期表没落下(派工单 CFIX 第 11 条 · P0)",
            ),
            key,
        )
    except Exception as e:  # noqa: BLE001 · 卡推不出只日志
        logger.warning(f"expect_settlement · P0 卡推送失败 {code} · {type(e).__name__}: {e!s:.100}")


def _fnum(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _rows(conn: Any, sql: str, params: Mapping[str, Any]) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, dict(params))
        return [dict(r) for r in cur.fetchall()]


def expects_for(conn: Any, d: date, codes: list[str]) -> dict[str, dict[str, Any]]:
    """这一天每只持仓用哪一份预期表:当天计划行里庭写的剧本(`expect`)优先 · 没有 ⇒ 成交钩子存的第一版 · 都没有 ⇒ 不出键."""
    out: dict[str, dict[str, Any]] = {}
    if not codes:
        return out
    plan = _rows(
        conn, "SELECT holdings_scripts FROM battle_plan_daily WHERE plan_date = %(d)s", {"d": d}
    )
    for s in (plan[0].get("holdings_scripts") or []) if plan else []:
        if not isinstance(s, dict):
            continue
        c = str(s.get("code") or "")
        exp = s.get("expect")
        if c in codes and isinstance(exp, dict) and exp:
            out[c] = {
                "source": "battle_plan",
                "source_ref": d.isoformat(),
                "expect": exp,
                "compiled": s.get("expect_compiled") or compile_expect(exp),
            }
    for r in _rows(
        conn,
        "SELECT code, source_ref, expect, compiled FROM holding_next_day_expect "
        "WHERE for_date = %(d)s AND source = 'fill' AND code = ANY(%(c)s)",
        {"d": d, "c": codes},
    ):
        c = str(r["code"])
        if c not in out:
            out[c] = {
                "source": "fill",
                "source_ref": r.get("source_ref"),
                "expect": r.get("expect") or {},
                "compiled": r.get("compiled") or compile_expect(r.get("expect") or {}),
            }
    return out


_SQL_MEMBER_ROWS = """
SELECT * FROM line_member_tick WHERE trade_date = %(d)s AND code = %(c)s AND tick_ts <= %(t)s ORDER BY tick_ts
"""
_SQL_AUCTION_SNAP = """
SELECT tick_ts, 'auction' AS tick_kind, price, pre_close, open, high, low, pct_change, amount
FROM market_snapshot_5min WHERE trade_date = %(d)s AND code = %(c)s AND tick_kind = 'auction'
ORDER BY tick_ts DESC LIMIT 1
"""
_SQL_LINE_ROWS = """
SELECT * FROM line_tick_5min WHERE trade_date = %(d)s AND line_key = %(k)s AND tick_ts <= %(t)s ORDER BY tick_ts
"""


def judge_branch(
    conds: list[dict[str, Any]] | None,
    rows_by_prefix: Mapping[str, list[dict[str, Any]]],
    grid: list[datetime],
    d: date,
) -> tuple[str, list[dict[str, Any]]]:
    """一支的条件(全部成立才算成立)⇒ (verdict ∈ met / not_met / unknown, 每段的判读)(纯函数 · `night_settlement.evaluate` 判)."""
    from src.fetch.night_settlement import MET, NOT_MET, evaluate

    if not conds:
        return "unknown", []
    detail: list[dict[str, Any]] = []
    results: list[str] = []
    for cond in conds:
        prefix = str(cond.get("key") or "").split(".", 1)[0]
        r = evaluate(cond, rows_by_prefix.get(prefix) or [], grid, d)
        detail.append(r)
        results.append(str(r.get("result")))
    if any(x == NOT_MET for x in results):
        return "not_met", detail
    if results and all(x == MET for x in results):
        return "met", detail
    return "unknown", detail


# rule:holding.next_day_three_branches
def expect_outcome(verdicts: Mapping[str, str]) -> tuple[str, str | None]:
    """三支的判读 ⇒ 这只仓 10:00 的**结果**(互斥且穷尽 · 纯函数 · 派工单 CFIX 第 11 条)→ (结果, 说明 | None).

    `miss` 成立 ⇒ `miss`(保守的那支先认 · `beat` 也成立 ⇒ 说明「超预期与不及的条件同时成立 · 按不及」);否则 `miss` 判不出 ⇒ `unknown`
    (还不能排除不及 · 10:30 前每拍重判);否则 `beat` 成立 ⇒ `beat`;否则 `beat` 判不出 ⇒ `unknown`;否则 ⇒ `inline`(另两支都不成立 ·
    `inline` 那一支自己的条件成不成立只印不改结果)。没写的那一支按不成立。
    """
    m, b = verdicts.get("miss"), verdicts.get("beat")
    if m == "met":
        return "miss", (BOTH_MET_NOTE if b == "met" else None)
    if m == "unknown":
        return "unknown", "不及那一支判不出(行情 / 读数没到)⇒ 结果暂判不出"
    if b == "met":
        return "beat", None
    if b == "unknown":
        return "unknown", "超预期那一支判不出(行情 / 读数没到)⇒ 结果暂判不出"
    return "inline", None


# ── 全盘复盘 12-03 B-9 · 三支对着篮子(机器口径 · 与执行官写的条件合起来定结果)─────────────────────
#: 「不及」的幅度起步值:票此刻弱于篮子成员中位超过这么多个百分点(滚动口径键 `EXPECT_MISS_GAP_KEY` · 读不到用起步值)
EXPECT_MISS_GAP_PP = 2.0
EXPECT_MISS_GAP_KEY = "holding.expect_miss_gap_pp"
#: 「篮子不弱」认的篮子昨收状态(与 `holding_readings.CONFIRM_STATES` 同一份)
BASKET_NOT_WEAK_STATES: frozenset[str] = frozenset({"normal", "reaccumulate"})


def new_weak_classes(close_rows: Sequence[Mapping[str, Any]]) -> list[str] | None:
    """篮子昨收比前收多出来的转弱类(纯函数 · 新 → 旧两行 · `classes = {类: {hit: true/false/null}}`)· 读不到前收 ⇒ None(判不了)."""
    if len(close_rows) < 2:
        return None

    def _hits(row: Mapping[str, Any]) -> set[str] | None:
        cl = row.get("classes")
        if isinstance(cl, str):
            try:
                cl = json.loads(cl)
            except ValueError:
                return None
        if not isinstance(cl, Mapping):
            return None
        return {str(k) for k, v in cl.items() if isinstance(v, Mapping) and v.get("hit") is True}

    y, p = _hits(close_rows[0]), _hits(close_rows[1])
    if y is None or p is None:
        return None
    return sorted(y - p)


def basket_expect_outcome(
    *,
    stock_minus_basket: float | None,
    basket_median: float | None,
    basket_state: str | None,
    new_weak: list[str] | None,
    gap_pp: float = EXPECT_MISS_GAP_PP,
) -> tuple[str, str]:
    """三支对着篮子的机器口径(纯函数)⇒ (beat / inline / miss / unknown, 依据一句).

    不及 = 篮子出现新一类转弱读数 ∨ 票弱于篮子中位 ≥ `gap_pp` 个点;超预期 = 票强于篮子中位 ∧ 篮子不弱(昨收正常 / 再吸筹 ∧ 此刻中位 ≥ 0);
    符合 = 其余(跟着篮子走)。读不到的格不当不成立:票对篮子读不到 ⇒ 判不了;票强于篮子而篮子弱不弱判不了 ⇒ 判不了。"""
    if new_weak:
        return "miss", f"篮子出现新一类转弱读数 {'/'.join(new_weak)}"
    if stock_minus_basket is None:
        return "unknown", "票对篮子中位此刻读不到"
    smb = float(stock_minus_basket)
    if smb <= -abs(float(gap_pp)) + 1e-9:
        return "miss", f"票弱于篮子中位 {smb:+.2f} 个点(≤ −{abs(float(gap_pp)):.2f})"
    if smb > 0:
        st = str(basket_state or "") or None
        if basket_median is None or st in (None, "unknown"):
            return "unknown", f"票强于篮子中位 {smb:+.2f} 个点 · 篮子弱不弱判不了"
        if float(basket_median) >= 0 and st in BASKET_NOT_WEAK_STATES:
            return (
                "beat",
                f"票强于篮子中位 {smb:+.2f} 个点 · 篮子不弱(昨收 {st} · 此刻中位 {float(basket_median):+.2f}%)",
            )
        return (
            "inline",
            f"票强于篮子中位 {smb:+.2f} 个点但篮子弱(昨收 {st} · 此刻中位 {float(basket_median):+.2f}%)⇒ 按符合",
        )
    return "inline", f"跟着篮子走(票对篮子中位 {smb:+.2f} 个点 · 在 −{abs(float(gap_pp)):.2f} 之内)"


def merge_expect_outcomes(written: str | None, basket: str) -> tuple[str, str | None]:
    """执行官写的条件判出来的结果 × 篮子口径 ⇒ 这只仓的结果(纯函数 · 互斥穷尽 · 保守的那支先认).

    任一边不及 ⇒ 不及;没写预期表(`written=None`)⇒ 按篮子;写了的判不出 ⇒ 判不出(10:30 前重判 · 不拿篮子顶掉还没排除的不及);
    其余:任一边超预期 ⇒ 超预期 · 否则符合。"""
    if "miss" in (written, basket):
        side = (
            "执行官写的条件与篮子口径都判不及"
            if written == basket == "miss"
            else ("执行官写的条件判不及" if written == "miss" else "篮子口径判不及")
        )
        return "miss", side
    if written is None:
        return basket, "没有写下的预期表 ⇒ 按篮子口径"
    if written == "unknown":
        return "unknown", None
    if "beat" in (written, basket):
        return "beat", None if written == "beat" else "篮子口径判超预期"
    return "inline", None


def auction_gap_reading(open_gap_pct: float | None, basket_weak: bool | None) -> tuple[str, str]:
    """竞价低开对着篮子读(纯函数 · 只作读数 · 不叫醒 · 持仓卡那一行由路 D 印)⇒ (一词, 一句).

    低开 + 篮子续弱 ⇒「倾向走」· 低开 + 篮子不弱 ⇒「看」· 不是低开 ⇒「不是低开」· 读不到 ⇒「判不了」。"""
    if open_gap_pct is None:
        return "判不了", "竞价涨幅读不到"
    g = float(open_gap_pct)
    if g >= 0:
        return "不是低开", f"竞价 {g:+.2f}%"
    if basket_weak is True:
        return "倾向走", f"竞价低开 {g:+.2f}% · 篮子续弱"
    if basket_weak is False:
        return "看", f"竞价低开 {g:+.2f}% · 篮子不弱(开盘后看篮子 15 ~ 30 分钟)"
    return "判不了", f"竞价低开 {g:+.2f}% · 篮子弱不弱读不到"


# rule:holding.basket
def _basket_verdict(
    conn: Any, code: str, d: date, now: datetime, check_point: str, auction_pct: float | None
) -> dict[str, Any]:
    """这只仓这一结算点的篮子口径(读路 A 的桩)⇒ {outcome, why, readings, auction_read?} · 没有篮子 ⇒ unknown."""
    from src.analytics.holding_readings import basket_close_rows
    from src.analytics.rolling_thresholds import current_with_basis
    from src.fetch.holding_basket import basket_daily_latest, basket_tick, latest_basket

    b = latest_basket(conn, code)
    if not b or b.get("basket_id") is None:
        return {"outcome": "unknown", "why": "篮子读数缺(这一持仓周期没有冻结篮子)", "readings": {}}
    bid = int(b["basket_id"])
    rows = basket_close_rows(conn, bid, d, 2)
    st = str((rows[0] if rows else {}).get("state") or "") or None
    gap, gap_basis = current_with_basis(EXPECT_MISS_GAP_KEY, EXPECT_MISS_GAP_PP, conn=conn, as_of=d)
    out: dict[str, Any] = {"basket_id": bid, "gap_pp": gap, "gap_basis": gap_basis}
    if check_point == "auction":
        y = rows[0] if rows else {}
        eq = y.get("eq_pct")
        weak: bool | None = None
        if st in ("pending_split", "distribution"):
            weak = True
        elif eq is not None and st not in (None, "unknown"):
            weak = float(eq) < 0
        out["auction_read"] = dict(
            zip(("word", "why"), auction_gap_reading(auction_pct, weak), strict=True)
        )
        return {
            **out,
            "outcome": "unknown",
            "why": "竞价那一拍不对篮子判(只作读数)",
            "readings": {"state": st},
        }
    if check_point == "night":
        today = basket_daily_latest(conn, bid, d) or {}
        smb = today.get("stock_minus_eq")
        med = today.get("member_median_pct")
        st_now = str(today.get("state") or "") or st
        nw = new_weak_classes([today, *rows[:1]]) if today else None
    else:
        tick = basket_tick(conn, bid, now) or {}
        smb, med, st_now = tick.get("stock_minus_median"), tick.get("median_pct"), st
        nw = new_weak_classes(rows)
    oc, why = basket_expect_outcome(
        stock_minus_basket=None if smb is None else float(smb),
        basket_median=None if med is None else float(med),
        basket_state=st_now,
        new_weak=nw,
        gap_pp=gap,
    )
    return {
        **out,
        "outcome": oc,
        "why": why,
        "readings": {
            "stock_minus_basket": smb,
            "basket_median": med,
            "state": st_now,
            "new_weak": nw,
        },
    }


# rule:holding.next_day_three_branches
def settle(
    conn: Any,
    d: date,
    *,
    check_point: str,
    now: datetime,
    codes: list[str] | None = None,
) -> dict[str, Any]:
    """结算这一天全部持仓的次日预期表(不提交)· 落 `holding_expect_settlement` · 10:00 那一次发事件 · 返摘要.

    🔴 派工单 CFIX 第 11 条:三支先全判完,再按 `expect_outcome` 定**一个**结果(互斥 · 穷尽)写进每一行的 `detail.outcome` 与摘要;
    10:00 那一次只按结果发事件(不及 / 超预期各至多一次 · 已发过的不重发 · `detail.events` 记着);`codes` 给了 ⇒ 只结算这几只
    (10:30 前重判 unknown 那几只);同一行判读变了 ⇒ `detail.rejudged` 追加 {at, from, to}(留痕)。
    """
    if check_point not in CHECK_POINTS:
        raise ValueError(f"check_point 只收 {CHECK_POINTS} · 收到 {check_point!r}")
    holds = [
        str(r["code"])
        for r in _rows(
            conn,
            "SELECT code FROM holdings WHERE account_id = 'main' AND closed_at IS NULL "
            "AND COALESCE(quantity_shares, 0) > 0",
            {},
        )
    ]
    if codes is not None:
        only = set(codes)
        holds = [c for c in holds if c in only]
    exps = expects_for(conn, d, holds)
    t_end = now if check_point != "night" else datetime.combine(d, time(15, 30), tzinfo=now.tzinfo)
    out: dict[str, Any] = {"check_point": check_point, "settled": [], "events": []}
    for code in sorted(exps):
        e = exps[code]
        members = _rows(conn, _SQL_MEMBER_ROWS, {"d": d, "c": code, "t": t_end})
        stock_rows = [*_rows(conn, _SQL_AUCTION_SNAP, {"d": d, "c": code}), *members]
        lk = next((str(m["line_key"]) for m in reversed(members) if m.get("line_key")), None)
        line_rows = _rows(conn, _SQL_LINE_ROWS, {"d": d, "k": lk, "t": t_end}) if lk else []
        grid = sorted({m["tick_ts"] for m in members} | {x["tick_ts"] for x in line_rows})
        judged: dict[str, tuple[Mapping[str, Any], Any, str, list[dict[str, Any]], Any]] = {}
        for b in BRANCHES:
            br = (e.get("expect") or {}).get(b)
            if not isinstance(br, Mapping):
                continue
            cp = (e.get("compiled") or {}).get(b) or {}
            conds = cp.get("conds")
            v, detail = judge_branch(conds, {"stock": stock_rows, "line": line_rows}, grid, d)
            judged[b] = (br, conds, v, detail, cp.get("why") if not conds else None)
        verdicts = {b: j[2] for b, j in judged.items()}
        written_outcome, outcome_note = expect_outcome(verdicts)
        # 🔴 全盘复盘 12-03 B-9:三支对着篮子 —— 机器口径与执行官写的条件合起来定一个结果(保守的那支先认 · 不设默认走)
        auc = next((r for r in stock_rows if r.get("tick_kind") == "auction"), None)
        try:
            with conn.transaction():
                bv = _basket_verdict(
                    conn, code, d, now, check_point, _fnum((auc or {}).get("pct_change"))
                )
        except Exception as ex:  # noqa: BLE001 · 篮子读坏 ⇒ 只按写下的条件(写明)
            bv = {
                "outcome": "unknown",
                "why": f"篮子读数缺(读失败 {type(ex).__name__}: {ex!s:.80})",
            }
        outcome, merge_note = merge_expect_outcomes(written_outcome, str(bv.get("outcome")))
        notes = [x for x in (outcome_note, merge_note, f"篮子口径:{bv.get('why')}") if x]
        outcome_note = " · ".join(notes) if notes else None
        prev_events = sorted(
            {
                str(ev)
                for r in _rows(
                    conn,
                    "SELECT detail FROM holding_expect_settlement WHERE for_date = %(d)s AND account_id = 'main' "
                    "AND code = %(c)s AND check_point = %(cp)s",
                    {"d": d, "c": code, "cp": check_point},
                )
                for ev in ((r.get("detail") or {}).get("events") or [])
            }
        )
        new_events: list[dict[str, Any]] = []
        if check_point == "10:00":
            new_events = _emit_expect_events(
                conn, d, now, code, e, outcome, outcome_note, lk, already=prev_events
            )
            out["events"] += new_events
        ev_names = sorted({*prev_events, *(str(x["event"]) for x in new_events)})
        for b, (br, conds, v, detail, why) in judged.items():
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO holding_expect_settlement (for_date, account_id, code, check_point, branch, source, "
                    "source_ref, if_text, compiled, verdict, detail, settled_at) VALUES (%(d)s, 'main', %(c)s, %(cp)s, %(b)s, "
                    "%(src)s, %(ref)s, %(if)s, %(comp)s, %(v)s, %(det)s, %(at)s) "
                    "ON CONFLICT (for_date, account_id, code, check_point, branch) DO UPDATE SET source = EXCLUDED.source, "
                    "source_ref = EXCLUDED.source_ref, if_text = EXCLUDED.if_text, compiled = EXCLUDED.compiled, "
                    "verdict = EXCLUDED.verdict, settled_at = EXCLUDED.settled_at, "
                    # 改判留痕(派工单 CFIX 第 11 条):判读变了 ⇒ rejudged 追加一条 {at, from, to} · 没变 ⇒ 原样带着
                    "detail = EXCLUDED.detail || jsonb_build_object('rejudged', "
                    "COALESCE(holding_expect_settlement.detail -> 'rejudged', '[]'::jsonb) || CASE "
                    "WHEN holding_expect_settlement.verdict IS DISTINCT FROM EXCLUDED.verdict THEN jsonb_build_array("
                    "jsonb_build_object('at', EXCLUDED.settled_at, 'from', holding_expect_settlement.verdict, "
                    "'to', EXCLUDED.verdict)) ELSE '[]'::jsonb END)",
                    {
                        "d": d,
                        "c": code,
                        "cp": check_point,
                        "b": b,
                        "src": e["source"],
                        "ref": e.get("source_ref"),
                        "if": str(br.get("if") or "")[:500],
                        "comp": Jsonb(conds) if conds else None,
                        "v": v,
                        "det": Jsonb(
                            json.loads(
                                json.dumps(
                                    {
                                        "conds": detail,
                                        "why_uncompiled": why,
                                        "line_key": lk,
                                        "outcome": outcome,
                                        "outcome_note": outcome_note,
                                        "written_outcome": written_outcome,
                                        "basket": bv,
                                        "events": ev_names,
                                    },
                                    ensure_ascii=False,
                                    default=str,
                                )
                            )
                        ),
                        "at": now,
                    },
                )
        out["settled"].append(
            {
                "code": code,
                "source": e["source"],
                **verdicts,
                "written_outcome": written_outcome,
                "basket_outcome": bv.get("outcome"),
                **({"auction_read": bv["auction_read"]} if bv.get("auction_read") else {}),
                "outcome": outcome,
                **({"outcome_note": outcome_note} if outcome_note else {}),
            }
        )
    return out


# rule:holding.positive_events
def _emit_expect_events(
    conn: Any,
    d: date,
    now: datetime,
    code: str,
    e: Mapping[str, Any],
    outcome: str,
    outcome_note: str | None,
    line_key: str | None,
    *,
    already: list[str] | None = None,
) -> list[dict[str, Any]]:
    """10:00 那一次按**结果**发事件(派工单 CFIX 第 11 条 · 互斥):`miss` ⇒ 必答 `holding_expect_miss`(两支同时成立时写明「按不及」);
    `beat` ⇒ 必答 `holding_positive`(kind=`expect_beat`);`inline` / `unknown` ⇒ 不发(只落库);`already` 里已有的不重发."""
    from src.fetch.minute_watch import EXPECT_MISS_EVENT, POSITIVE_EVENT, emit_holding_event

    if outcome not in ("miss", "beat"):
        return []
    ev_name = EXPECT_MISS_EVENT if outcome == "miss" else POSITIVE_EVENT
    if ev_name in set(already or []):
        return []
    name = (_rows(conn, "SELECT name FROM stocks WHERE code = %(c)s", {"c": code}) or [{}])[0].get(
        "name"
    )
    exp = e.get("expect") or {}
    if outcome == "miss":
        br = exp.get("miss") or {}
        note = f" · {outcome_note}" if outcome_note else ""
        rid = emit_holding_event(
            conn,
            d=d,
            now=now,
            code=code,
            name=name,
            event=EXPECT_MISS_EVENT,
            state="miss@10:00",
            summary=(
                f"次日预期表「不及」成立(10:00 · {e.get('source')}{note}):{br.get('if') or '(按篮子口径)'}"
                + (f" · 当时写的动作「{br.get('do')}」" if br.get("do") else "")
                + " ⇒ 必答走或留(带读数 · 不设默认走)"
            ),
            extra={
                "branch": "miss",
                "if": br.get("if"),
                "do": br.get("do"),
                "expect_source": e.get("source"),
                **({"outcome_note": outcome_note} if outcome_note else {}),
            },
            line_key=line_key,
        )
        return [{"code": code, "event": EXPECT_MISS_EVENT, "id": rid}]
    br = exp.get("beat") or {}
    rid = emit_holding_event(
        conn,
        d=d,
        now=now,
        code=code,
        name=name,
        event=POSITIVE_EVENT,
        state="expect_beat",
        summary=(
            f"次日预期表「超预期」成立(10:00 · {e.get('source')}):{br.get('if')} ⇒ 写好的动作「{br.get('do')}」· "
            "必答升不升档(加到确认档 / 满档 · 不加写读数)"
        ),
        extra={"kind": "expect_beat", "branch": "beat", "if": br.get("if"), "do": br.get("do")},
        line_key=line_key,
    )
    return [{"code": code, "event": POSITIVE_EVENT, "id": rid}]


# rule:holding.next_day_three_branches
def settle_if_due(conn: Any, now: datetime, *, check_point: str) -> dict[str, Any] | None:
    """分钟盯盘每拍调:到了 10:00 且今天这一点还没结算过 ⇒ 结算一次(不提交)· 没到 / 已做过 ⇒ None."""
    d = now.date()
    if check_point == "10:00" and now.time() < TEN_OCLOCK:
        return None
    done = _rows(
        conn,
        "SELECT 1 AS x FROM holding_expect_settlement WHERE for_date = %(d)s AND check_point = %(cp)s LIMIT 1",
        {"d": d, "cp": check_point},
    )
    if not done:
        return settle(conn, d, check_point=check_point, now=now)
    # 🔴 派工单 CFIX 第 11 条:10:00 那一次判成 unknown(编得成条件 · 行情 / 读数没到)的那几只,10:30 前每拍重判
    #    (修前只要结算表里已有任一行就算做过 ⇒ 行情迟到判成 unknown 后永远不再重判)
    if check_point != "10:00" or now.time() >= UNKNOWN_REJUDGE_UNTIL:
        return None
    pend = [
        str(r["code"])
        for r in _rows(
            conn,
            "SELECT DISTINCT code FROM holding_expect_settlement WHERE for_date = %(d)s AND check_point = %(cp)s "
            "AND verdict = 'unknown' AND compiled IS NOT NULL",
            {"d": d, "cp": check_point},
        )
    ]
    if not pend:
        return None
    return settle(conn, d, check_point=check_point, now=now, codes=pend)


__all__ = [
    "BRANCHES",
    "CHECK_POINTS",
    "BOTH_MET_NOTE",
    "branches_from_next_day_plan",
    "compile_branch",
    "compile_expect",
    "expect_outcome",
    "expects_for",
    "fold_auction",
    "judge_branch",
    "normalize_script_expect",
    "settle",
    "settle_if_due",
    "store_fill_expect",
    "UNKNOWN_REJUDGE_UNTIL",
    "validate_expect",
]
