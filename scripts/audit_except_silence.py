"""决策路径上的**静默 except** 分级(只读 · AST · 符号锚不是行号锚)

## 它治什么

审计 L10 的读数是「决策路径 **109 处** except」,而**那份逐条清单在仓里不存在** ——
只有一个聚合数字,和一份 `l10_except_focus.md`(**行号 70.7% 已废**)。
⇒ 「109 处逐条问」这件事在物理上做不了:**没有清单就无法逐条**
(与 `DEC-153` 那句「53 条未深核,第二轮补跑」同型 —— 只写数量的欠账是一张兑不了的欠条)。

🔴 **为什么做成脚本而不是一份 `docs/audits/` 附件**(PLAN 原文写的是附件):
**附件按行号写,而行号会烂**。同一批材料里的 `l10_except_focus.md` 上线两天后
**70.7% 的行号就已经指不到原处**。一份烂了行号的分级表,读的人无法核对,只能重扫一次
—— 那还不如一开始就把「扫」这件事做成可重跑的。
⇒ 本脚本按 **`模块::函数`** 锚定,行号只作参考;分级规则写在代码里,随时可复算。
载体档位从 4(散文)升到 **3(检查器 + 反向自测)**。

## 四级(判据 = 「吞掉之后有没有人会知道」)

| 级 | 判据 | 处置 |
|:-:|---|---|
| **S0 值转换** | 捕获类型**全部**是窄值异常(`TypeError`/`ValueError`/…)∧ try 体里没有 DB/文件/网络调用 | ✅ **静默是它的契约**:`float(v)` 转不了就返 None,调用方拿到的 None 就是答案 |
| **S1 全静默** | 体内**只有** `pass` / `continue` / `return <常量>` —— 没有 log、没有计数、没有 raise | 🔴 **逐条过**:该改的补一行 `logger.warning`,或让「没查成」与「查了没有」返回值可分辨 |
| **S2 只写 debug** | 体内只有 `logger.debug/info(...)` | ⚠️ 逐条判:告警面看不到 debug ⇒ 与 S1 的差别取决于有没有别的出口 |
| **S3 有声** | 体内有 `logger.warning/error/critical`、计数、告警或 re-raise | ✅ 不是静默面 |

🔴 **S0 是首跑之后补的第四档,理由值得记**:首跑 244 条 S1 里一大批是
`_is_nan` / `_safe_float_or_none` / `_parse_yi_string` 这种纯值转换 —— **没有任何东西被吞掉**。
把它们混进来,读的人面对一张 244 行、大半不用改的名单;**而那张名单不会有人逐条过**,
「逐条过」恰恰是这一步的全部内容。分档后 **S1 从 244 降到 66**,这才是一张能用的名单。
🔑 与 `DEC-153` 那 53 条同型:**名单不可用 = 等于没有名单。**

## 「决策路径」的口径(**写死在这里,别再各扫各的**)

= `src/mcp_servers/**`(写口与闸)+ `src/db/**`(账本)+ `src/analytics/**`(仓位与几何)
+ `src/fetch/**` 里**被 job 注册表点名的模块**(每日真跑的那些)。
⚠️ **不含** `src/feishu/**`(推送失败不改变判断)与 `scripts/**`(人跑的一次性件)。
⚠️ 这个口径**不是唯一正确的**,它只是**写下来了** —— 上一轮那个 109 没写口径,
于是没有任何人能复现它。

## 自检

`--selftest` 双半:合成一段**八段四级**样本,每一级都钉正反两侧 ——
S1 必须判成 S1 ∧ S3/S0 一条都不许被判成 S1(只测前者的话,判据宽到「全部算 S1」也能 PASS)。
🔴 其中一段是 `s1_narrow_but_io`:**同样窄的异常包住一次 `cur.execute` 就不是值转换** ——
那一段钉的是 S0 那条豁免**没有被写宽**。
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import json
import re
import sys
from pathlib import Path
from typing import Any

with contextlib.suppress(Exception):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]

ROOT = Path(__file__).resolve().parents[1]

#: 决策路径口径(见 docstring)· 前三个整目录 + `src/fetch` 走 job 注册表筛
_DECISION_DIRS = ("src/mcp_servers", "src/db", "src/analytics")
_FETCH_DIR = "src/fetch"
#: 明确排除:推送失败不改变判断;一次性脚本不在每日路径上
_EXCLUDE_PARTS = ("__pycache__", "migrations")

_RE_LOG_LOUD = re.compile(r"logger\.(warning|error|critical|exception)")
_RE_LOG_DEBUG = re.compile(r"logger\.(debug|info)")


def _job_modules() -> set[str]:
    """`docs/generated/JOBS.md` 里点名的 `fetch.*` 模块 → 相对路径集合"""
    p = ROOT / "docs" / "generated" / "JOBS.md"
    try:
        txt = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return set()
    out = set()
    for m in re.finditer(r"`(fetch\.[a-z0-9_.]+)`", txt):
        out.add(m.group(1).replace(".", "/") + ".py")
    return {f"src/{x}" for x in out}


def decision_path_files() -> list[Path]:
    jobs = _job_modules()
    files: list[Path] = []
    for d in _DECISION_DIRS:
        base = ROOT / d
        if base.is_dir():
            files += [
                p
                for p in sorted(base.rglob("*.py"))
                if not any(x in p.parts for x in _EXCLUDE_PARTS)
            ]
    fetch = ROOT / _FETCH_DIR
    if fetch.is_dir():
        for p in sorted(fetch.rglob("*.py")):
            rel = str(p.relative_to(ROOT)).replace("\\", "/")
            if rel in jobs and not any(x in p.parts for x in _EXCLUDE_PARTS):
                files.append(p)
    return files


def _enclosing_func(tree: ast.AST, lineno: int) -> str:
    """包住这一行的最内层函数名(锚 = 符号,不是行号)"""
    best, best_line = "<module>", -1
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            end = getattr(node, "end_lineno", node.lineno)
            if node.lineno <= lineno <= (end or node.lineno) and node.lineno > best_line:
                best, best_line = node.name, node.lineno
    return best


#: 🔴 **纯值转换的窄异常** —— 静默是它的**契约**,不是病(首跑实测后补的第四档)
#  首跑 244 条 S1 里有一大批是 `_is_nan` / `_safe_float_or_none` / `_parse_yi_string` 这种:
#  `except (TypeError, ValueError): return None` —— 那句话的意思就是「这个值转不了,返 None」,
#  **没有任何东西被吞掉**(调用方拿到 None 就是答案本身)。
#  ⇒ 把它们混在 S1 里,读的人面对一张 244 行、大半不用改的名单 —— 那张名单不会有人逐条过,
#     而「逐条过」正是这一步的全部内容(与 `DEC-153` 那 53 条同型:名单不可用 = 等于没有名单)。
#  ⚠️ 判据两条 ∧:① 捕获类型**全部**落在下面这个集合里(`except Exception` 一律不算)
#     ② try 体里没有 DB / 文件 / 网络调用(有就说明它在吞真失败,不是在转值)
_VALUE_ERRORS = {
    "TypeError",
    "ValueError",
    "KeyError",
    "IndexError",
    "AttributeError",
    "ZeroDivisionError",
    "StopIteration",
    "ArithmeticError",
    "OverflowError",
    "decimal.InvalidOperation",
    "InvalidOperation",
    "json.JSONDecodeError",
    "JSONDecodeError",
}
_RE_IO_CALL = re.compile(
    r"\b(execute|executemany|fetchone|fetchall|fetchmany|commit|cursor|connect|"
    r"read_text|write_text|open|requests\.|httpx\.|urlopen|get_json|db_session|session)\b"
)


def _handler_types(node: ast.ExceptHandler) -> list[str]:
    def _name(n: ast.expr) -> str:
        if isinstance(n, ast.Name):
            return n.id
        if isinstance(n, ast.Attribute):
            return n.attr
        return "?"

    if node.type is None:
        return ["<bare>"]
    if isinstance(node.type, ast.Tuple):
        return [_name(x) for x in node.type.elts]
    return [_name(node.type)]


def _is_value_coercion(node: ast.ExceptHandler, try_src: str) -> bool:
    types = _handler_types(node)
    if not types or not all(t in _VALUE_ERRORS for t in types):
        return False
    return not _RE_IO_CALL.search(try_src)


def grade_handler(node: ast.ExceptHandler, src_lines: list[str], try_src: str = "") -> str:
    """S0 / S1 / S2 / S3 —— 判据只问「吞掉之后有没有人会知道」"""
    body_src = "\n".join(
        src_lines[node.body[0].lineno - 1 : (getattr(node.body[-1], "end_lineno", None) or 0)]
    )
    # re-raise / 抛新异常 ⇒ 一定有人知道
    for sub in ast.walk(node):
        if isinstance(sub, ast.Raise):
            return "S3"
    if _RE_LOG_LOUD.search(body_src):
        return "S3"
    # 计数 / 累加 / 收集 —— 「有出口」的另一种形态
    for sub in ast.walk(node):
        if isinstance(sub, ast.AugAssign):
            return "S3"
        if (
            isinstance(sub, ast.Call)
            and isinstance(sub.func, ast.Attribute)
            and (sub.func.attr in {"append", "add", "setdefault", "update", "incr", "inc"})
        ):
            return "S3"
    if _RE_LOG_DEBUG.search(body_src):
        return "S2"
    if _is_value_coercion(node, try_src):
        return "S0"
    return "S1"


def scan_file(path: Path) -> list[dict[str, Any]]:
    try:
        src = path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(src)
    except (OSError, SyntaxError):
        return []
    lines = src.split("\n")
    rel = str(path.relative_to(ROOT)).replace("\\", "/") if path.is_relative_to(ROOT) else str(path)
    out: list[dict[str, Any]] = []
    # try 体文本(判「这段在转值还是在吞真失败」用)· 按 Try 节点收集,handler → 其 try 体
    try_src_of: dict[int, str] = {}
    for tnode in ast.walk(tree):
        if isinstance(tnode, ast.Try) and tnode.body:
            lo = tnode.body[0].lineno - 1
            hi = getattr(tnode.body[-1], "end_lineno", tnode.body[-1].lineno) or lo + 1
            body = chr(10).join(lines[lo:hi])
            for h in tnode.handlers:
                try_src_of[h.lineno] = body
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler) or not node.body:
            continue
        out.append(
            {
                "file": rel,
                "func": _enclosing_func(tree, node.lineno),
                "line": node.lineno,
                "grade": grade_handler(node, lines, try_src_of.get(node.lineno, "")),
                "text": lines[node.lineno - 1].strip()[:110],
            }
        )
    return out


# ─────────────────────────────────────────────────────────────────────────────
# S1 逐条裁定册(2026-09-03 · `pending_work#356` 的落点)
#
# 🔴 **为什么要有这个册子,而不是一张 66 行的散文名单**:
#    「逐条过」如果只落在台账里,它的载体是**记性**(铁律 43.2 三件套:高频 + 低注意力 +
#    零机器面 ⇒ 漏是必然的)。而**一张只增不减的免死名单同样没用** ——
#    它会带着早已消失的条目一路绿下去(`DEC-196` 死法之二)。
#    ⇒ 本册子是**工作清单**:裁定过的不再报;**册子里出现「已经不存在的位点」也报红**,
#    逼着清掉过期条目。与 `audit_meta_files._DUP_ISSUE_BASELINE` 同一形状,
#    那一份 2026-09-03 当天从 13 条清到 0 条,验证过这个形状能收敛。
#
# 🔴 **裁定的判据只有一句**:**吞掉之后有没有人会知道?**
#    ⛔ 「它是外部接口,失败很正常」**不是**裁定理由 —— 那说的是**会不会失败**,
#       而本册子问的是**失败了会不会有人知道**。
#    ✅ 合法理由只有三类:① 调用方拿返回值判得出(返 None/{} 且调用方有分支);
#       ② 同一函数别处已经把这次失败记了账;③ 它根本不在决策路径上(纯展示/纯归档)。
#
# ⚠️ **两处本轮改掉的,不进册子**(它们现在会说话了,自然不再是 S1):
#    `night_chain_jobs::run_night_readiness`(`::run_memo_batch_trigger` 已随备忘批退役 · DEC-218)——
#    坏标记静默重写,而**写坏标记正是 `ISSUE-0903B` 那个病**,还长在夜链上。
_S1_ADJUDICATED: dict[str, str] = {
    "announcement_job::query_window": "日历没载入 ⇒ 窗口至少 +1 天;周五盘后记周一的那批注释已写明由次日班补,最坏少一天窗,不产生错判",
    "battle_plan::battle_plan_snapshot": "换仓试算失败写进该行 `rotation_trial={ok:None, why:'换仓试算失败 · 异常类型'}`,随快照返回(快照行可见);外层试算失败同样进 `trial[]` 的 error 键",
    "broad_pulse::day_context": "自愈失败进 `_DAY_CACHE['heal_log']`(code / rows=0 / error),后续按 rows 判是否重试",
    "chain_archive_job::_commit_archived": "同上 · 「commit 失败绝不阻塞研究链」",
    "china_market::_next": "先现载日历 yaml 重试;仍失败落到外层 except,外层已 `logger.warning` 并改读 PG 日历",
    "china_market::_sector_name_hint": "诊断串自带「读取失败 + 异常类型」,随主错误一起抛给调用方 · 诊断不许盖掉主错误",
    "china_market_dec056::_normalize_code_with_prefix": "码前缀归一 · 失败返原码,下游按原码查",
    "code_facts::check_fact": "返 (None, 说明) · 「读不了就是核不了,如实报」",
    "consensus_job::render_consensus_lines": "校准徽章是装饰(读不到只少徽章),一致看多读数本体不受影响",
    "constants_job::parse_probes": "返空 ⇒ 该边判 unknown,不判 ok",
    "constants_job::read_live_value": "契约:返 (False, None) =「渲染不出就不比」,铁律 50 §4 明写「不冤枉」;改参靠人工登记兜底",
    "constants_job::verify_symbol": "读失败返 '🔴 读不到 <path>:异常类型' 字符串,调用方入检出清单",
    "council_watchdog::read_sentinel_guard_receipt": "返 status=unreadable + urgent=True + ⚠️ digest_line ⇒ 18:20 日报即时段印出",
    "court_prerank::load_face": "七处单源读失败都写 `why[源]='读取失败 异常类型…(读不到 ≠ 没有)'` + `sources[源]=None`,随 run 返回值 `source_why` 落账(未逐条核预裁页是否把 why 印给庭,见报告「没看完」)",
    "data_vitals::_is_td": "日历读不到按周历(宁多算一天滞后),探测器自身不停摆;误差方向保守",
    "data_vitals::load_scale_suppressed": "契约:没有记录 / 写失败 ⇒ None(docstring 已写明),日报按「未知」印",
    "data_vitals::run_data_vitals": "三处错因进 `res['errors'][表名]`(含 seed / class 子段),随返回值落账",
    "data_vitals::save_scale_suppressed": "抑制记录文件读坏就重建;丢的只是日报里「被撤几条」这一条读数",
    "dead_object_scan::_git_line_date": "git 不可用 ⇒ None ⇒ `disabled_since` 返「取不到」,`expired_disabled_jobs` 对 due=None 仍列入清单(不放过)",
    "dead_object_scan::dead_test_objects": "单个测试文件读失败只少扫一个文件;运维扫描件,非交易路径",
    "dead_object_scan::disabled_since": "源文件读不到 ⇒ lines=[] ⇒ 停用日取不到 ⇒ 上层 `expired_disabled_jobs` 仍把它列入清单(due=None 入清单)",
    "dead_object_scan::expired_disabled_jobs": "`getsourcefile` 失败 ⇒ src=Path() ⇒ since=None ⇒ 仍入清单,不静默放过",
    "mainline_degree::compute_degree": "簇读不到 ⇒ 空集 ⇒ 原因词线全算(最坏重复计一条线的宽度);主线度只作读数、不进闸 / 不进榜排序 / 不改上限(规则 `market.mainline_degree`),卡面照印读数 · 不在决策路径上",
    "object_price::up_share_history": "返 {} ⇒ 调用方走起步值,依据句印「起步值」(读数里看得见是历史读不到的退路 · 调用方判得出)",
    "object_price::attach_line_prices": "价类读数读不到 ⇒ 价类记「缺」(`classes_missing` · 依据句写缺 · 不当不成立),其余四类照判 · 缺位随读数返回、调用方判得出",
    "desk_act::_live_structure": "只用于 `price_trace.live` 留痕那一格,None 只少一格留痕;不参与放行 / 股数 / 价位判断",
    "desk_act::_etf_hm": "纯展示:时刻格式化失败原样印 `str(t)`,不参与任何判断",
    "desk_face_cards::_wait_opportunity_ledger": "返一句「机会账作业回执读不到(异常类型)」,`run_close_page` 记进 `opportunity_wait` 并照推(卡上第一屏照实写)",
    "cited_readings::check_one": "两处都返 (row, {key: 缺位 / 容差未登, msg}) —— 写口把这条 msg 印进拒收或 gaps 文案,调用方看得见",
    "card_judgement::writable_keys": "容差读不出的键当作不可写 ⇒ 不进拒收话末尾那份「可写键」清单(只影响提示清单 · 写口对这个键的收拒由 `compile_condition` 另判并照常回拒收话)",
    "cited_readings::ignition_td_truth": "返 (None, 'unreadable') 原因码 —— 与 no_bars / no_ignition 可分辨,调用方按缺位处理并标未核",
    "close_trigger::_sweep_with_conn": "两处逐单隔离都调 `_note_rearm_failed`:CRITICAL 一行 + 计进清扫回执 `rearm_failed` / `rearm_failed_plans`",
    "db_safety::_safe_test_db_name": "只给报错文案用的库名 · 覆盖变量坏了返基名提示串;主错误照抛(诊断不许盖掉主错误)",
    "dead_object_scan::object_registry_items": "子进程失败 ⇒ rc=-1 + err 带异常 ⇒ 下面按「跑不成 / 读不懂」出一条 `object_registry:_error` 红项(读不到按红算)",
    "night_settlement::put_market_readings": "三处都把那一格落成值 None + `missing='unknown'` + `note='读失败 异常类型'` ⇒ 读数表上是判不出,不当 0",
    "object_cards::put": "`CellError` ⇒ 落一格值 None 的缺位格(`unknown` + note「值不合法 ⇒ 判不出(原因)」),卡上印缺位",
    "object_cards::base_rate_for": "cache 记 (None, 'not_collected · 异常类型') ⇒ 那一格印 not_collected 与原因",
    "object_cards::stock_extra_readings": "那一栏每格记 (None, not_collected, '读失败 异常类型: …') ⇒ 卡上印缺位与原因",
    "record_decision::void_archive_leftovers": "stat 失败 = 文件刚被别的冲正改名 / 删掉 ⇒ 本就不是残留;只少列一个已不存在的文件(纯清单)",
    "desk_face_cards::overnight_line": "方向标签映射是装饰;少一格「方向预期跳空」,主体读数在前面已印",
    "desk_face_cards::_night_snap": "夜卡(研判场首屏 / 庭结论)的市场三行与打法表候选池读挂 ⇒ 外层记 warning、返空,卡照推、那几格印「—」(卡面缺位看得见);候选池那一段读挂只少候选池几行,市场三行照印 · 展示面 · 不在决策路径上(路 D 并入的新位点 · 规则收口一路 12-04 裁)",
    "desk_quick_review::_trial": "换仓试算失败写 `rt={'ok':None,'why':'换仓试算失败 · 异常类型'}` 并随试算结果返回,原试算行照留",
    "em_hot_rank::fetch_list_raw": "重试循环内吞,循环外用 `raise RuntimeError(…) from last` 带真因抛出(扫描器只看 handler 体)",
    "em_hot_rank::table_exists": "探针失败 ⇒ False ⇒ 调用方返 status=fail + `logger.error`(原因归因成「表不存在」略粗,但有声)",
    "emergent_candidates::load_emergent_fronts": "终稿读不到 ⇒ 只认冒头席;`why` 句里印「终稿 EMERGENT 有 / 缺」,与表无行可分辨(但「文件不存在」与「读异常」同印「缺」)",
    "env_gear_store::machine_cap_pct": "返 (None, '环境档机器锚读取失败(异常类型)⇒ 只按现金线算'),证据包 F0 与总仓上限行都把说明句印出来(`_gear_note` / `gnote`)",
    "evidence_pack::run_evidence_pack_retry": "转软失败标记走 registry 告警链(注释已写明)",
    "evidence_pack_render::_render_direction_page": "龄算不出 → 那一格空,方向页其余照渲染",
    "evidence_pack_render::_render_line_premise": "失败返一行「读取失败(异常类型)· 不等于没跑」印进证据包页",
    "evidence_pack_render::_render_sellside_abandon": "同上",
    "evidence_pack_render::_render_taxonomy_ruling_block": "返「读取失败(异常类型)· 不等于没有对照」行,本块失败不阻断主线页",
    "evidence_pack_render::render_pack_file": "该 handler 写「🔴 渲染失败(异常类型)—— 不是「今晚没有回踩窗的研究票」」到页上;内层博弈两格失败另有 logger.warning",
    "holdings_read::_apply_t1_share_quota": "判不出 ⇒ `t1_basis='position_fallback'` + `t1_sellable_shares=None`(口径字段明示,读方可分辨);卖出侧 T+1 拒收闸在 record_decision 自己核当日买入份额,不依赖这个读数",
    "holdings_read::_current_names": "只是换名失败 ⇒ 照返池里存的那份名字;纯展示,不进任何判断(股名真核仍走 get_realtime_quote_extended)",
    "holdings_read::query_exit_quality_pg": "新尺读失败写 `batch_block={'error': …}`,周期尺照返,调用方看得到 error 键",
    "ifind_block_trade::run_day": "未就绪是契约态:16:30 非终拉返 skipped_reason=not-ready(正常);终拉返 error 键 ⇒ registry 软失败告警",
    "ifind_boards::job_ifind_concept_blocks": "两处 · 错因进返回 dict 的 error 键 ⇒ registry 软失败告警",
    "ifind_boards::refresh_concept_blocks": "单板块失败进 failed 字典 ⇒ 返回值带 failed 计数与样本;过半 ⇒ error 键告警且不删旧行",
    "ifind_capflow::fill_flow_dc": "补取失败写 `out['dc_fetch_error']`,随后按 `dc_absent` 走并进返回值 / 软失败告警",
    "ifind_capflow::main": "CLI 人跑 · 单日错因逐行打印 + 退出码 1",
    "ifind_earnings_forecast::fill_periods": "核对失败写 `out['near_dup_check_error']`",
    "ifind_eod::basic_pool_outage": "返 (bool, 原因串);读不到配额接口≠断供,晚场才按持续故障算,原因串随返回",
    "ifind_eod::main": "错因写 `res['adj_factor_seam']={'error':…}` 并随 JSON 打印",
    "ifind_eod::tushare_certified_fallback": "单表失败写 `out[表]={status:'fail', reason}`",
    "ifind_etf_fund::_already_ready": "状态文件读坏 ⇒ False(会再记一次首次写成时刻);状态仅供日报「首次写成」一行",
    "ifind_etf_fund::_record_first_ready": "同上",
    "ifind_etf_fund::first_ready_line": "读不到 ⇒ None ⇒ 日报少这一行;装饰性读数",
    "index_membership::refresh_index_membership": "单指数失败写 `out['fail'][key]` 并回执点名",
    "index_option_iv::_safe": "日历缺年份 ⇒ 只跳周末,与 index_futures_basis 同口径;外层降级已 `logger.warning`",
    "instructions_drift::_check_code_stubs": "脚本不可导入 ⇒ 返 (True, ['[warn] sync_layer1_stubs 不可用 · 异常类型']) —— 不冤枉成漂移,warn 行入检出清单",
    "intel_jobs::_news_last_ok": "状态文件读不到 ⇒ 改查表;表也读不到 ⇒ None ⇒ 不判断档(照常拉最新),误差方向是多拉不少拉",
    "intel_jobs::_nth_prev_trading_day": "日历未加载 / 越界 ⇒ 退工作日;只影响「第 N 个前一交易日」的回看窗,误差方向多看一天",
    "intel_jobs::_prev_trading_day": "日历未加载或越界 · 继续回退,回退步数有上限",
    "intraday_bars_archive::_recent_trading_days": "手动入口进程日历没加载 ⇒ 加载一次再试;再失败落外层 except,外层已 `logger.warning`",
    "intraday_bars_archive::archive_one": "单股取数失败 → rows=0 + error 进返回值,汇总层列 failed_codes",
    "intraday_fact_card::_seg_anomaly": "走 `_failed(key,e)`:`logger.error` + 卡面该段印「⚠️ 段没跑成(异常类型)· 不是「没有」」(扫描器看不到 helper)",
    "intraday_fact_card::_seg_event_sentinel": "同上",
    "intraday_fact_card::_seg_limit_pool": "同上",
    "intraday_fact_card::_seg_volume_surge": "同上",
    "intraday_readings_job::run_intraday_readings": "错因写进该行 sources.bars = missing:<异常类型> 落表 · 读数面按「缺 = 未取」印",
    "issue_verify::_run_absent": "正则/文件错 → 返 None ⇒ 报表显示「判据坏了」而不是「已修」",
    "issue_verify::_run_present": "同上",
    "issue_verify::_run_pytest": "同上 · 三态(True/False/None)是它的返回契约",
    "issue_verify::_run_sql": "返 (None, 说明) · 上游把 None 渲染成「判不出」,不折叠成通过",
    "issue_verify::load_today_result": "契约:今日结果文件不在 / 读坏 ⇒ None,报表按「今日未跑」印",
    "issue_verify::sql_hit_rows": "取不成返「(命中行没取成 · 异常类型)」行,只是诊断",
    "json_dumps::install_json_dumps": "psycopg 缺位返 False(返回值即答案,psycopg 是核心依赖)",
    "large_orders_job::row_vendor": "只是来源标签:读不到烧穿状态按 'ifind' 标;不改行内数值",
    "large_orders_job::run_large_orders": "槽聚合失败写 `flow_skipped[code]=异常类型` 进汇总,不碰日汇总",
    "line_leader_ruling::load_leader_rulings": "handler 内已有 `get_logger('db').warning(…)`(写法不是 `logger.warning`,扫描器正则 `logger\\.(warning…)` 看不到 ⇒ 假 S1);返 {} = 按机器龙头,不比现在更松",
    "line_ruling::_prev_home": "返 {'error': '异常类型: …'} 随裁定上下文落账,不阻断裁定",
    "main_driver::_names": "只补名字,缺名 ⇒ 只印代码;不进任何判断",
    "margin_first_ready::_read_seen": "状态文件读坏 ⇒ {};仅「首次就绪」探针状态,重复探一次无副作用",
    "market_break_jobs::_ann_nontrading_span": "单表单日失败写 `out['<表>@<日>']='fail: …'`,汇总层数 fail",
    "market_break_jobs::_load_state": "补跑状态文件读坏 ⇒ {} ⇒ 休市段补跑重做一遍(补跑幂等);只在休市段触发",
    "news_entities::job_refresh_company_english_names": "错因进返回 dict 的 error 键 ⇒ registry 软失败告警 · 名录不写(旧名录照用)",
    "night_chain_jobs::_check_f0_render": "返 False ⇒ 就绪闸判 blocked,阻塞是可见的",
    "night_chain_jobs::_delta_window_start": "返 None ⇒ 调用方退回全窗,窗口本身进产物",
    "night_chain_jobs::_pack_newer_than": "只在 `out.exists()` 刚核过之后读 mtime;OSError 仅是竞态窗,下一个 5 分钟拍重判",
    "night_chain_jobs::run_evidence_pack_refresh": "读不到旧包 ⇒ 走重建路径,重建结果进日志",
    "night_chain_jobs::summary_ts_fresh": "返 False ⇒ 开庭守卫按「不新鲜」拦,拦截会推卡",
    "night_chain_status::check_expected_set": "基线读不到 / 整段查不成 ⇒ 返 status=unavailable,卡面印「本轮没查成」(不是全绿)",
    "night_chain_status::check_selfchecks": "同上",
    "night_chain_status::heartbeat_last_on": "ckpt 读不了 / ts 解析不出 ⇒ 返 None ⇒ 调用方退回会话 lastActivity 判活,心跳缺位不伪装成活",
    "night_chain_status::retreat_files": "首行读不了 ⇒ 用文件名当理由,槽仍判 bailed(文件存在本身就是退)",
    "ops_digest::_accumulation_expected_day": "判不了就不判,段里如实说(注释已写明);内层先现载日历再试",
    "ops_digest::read_ifind_usage_lines": "两处:读取失败返「【iFinD 逐调用】读取失败(异常类型)」行;池标签字典缺则用原 key",
    "ops_digest::read_large_order_flow_parity": "分钟线那半读不到写 `f['bars']={'error':…}`",
    "ops_digest::read_nightchain_clock_drift": "同上",
    "ops_digest::read_nightchain_date_semantics": "返 None ⇒ 日报印「本格判不出」",
    "ops_digest::read_sentinel_guard_digest": "返 status=unreadable + urgent=True + ⚠️ 行 ⇒ 日报即时段",
    "ops_digest::read_silent_swallow_counters": "两处都返「读不到」字面量,日报原样印出来",
    "ops_pause::parse_quota_reset": "tzdata 缺 → 退回死亡时刻时区(仍可用),注释已写明",
    "osint_supplement::_is_conn_error": "requests 缺位只少一类连接异常识别(`pragma: no cover`),requests 是已装依赖",
    "osint_supplement::_non_trading_day": "日历读不出 ⇒ 按交易日对待「宁多报」(docstring 已写明)",
    "osint_supplement::_page": "网络抖动记进 `last={'message':…}` 后退避重试,用尽后由上层返错因",
    "osint_supplement::fetch_institution_survey_day": "`JgdyTooDeepError` 是控制流信号:转分桶重取,不是吞异常",
    "query_decisions::_unreflected_clusters": "psycopg 错 → 返空簇,主清单照出",
    "query_decisions::query_aggregates_pg": "三个读数格失败都写进该格的 `error` 键,随聚合结果返回",
    "query_decisions::query_unreflected_failures_pg": "计数失败不带崩主清单(注释已写明「如实不报总量」)",
    "query_intraday::query_financial_statements_pg": "UndefinedColumn ⇒ 回退基础列并写 `capex_note`「capex 列未迁」,随结果返回",
    "query_intraday::query_individual_capital_flow_tool": "失败写 `large_order_5m=None` + `large_order_5m_missing='read_failed:异常类型'`",
    "readiness_packs_job::_anomaly_lines": "包内印「异动槽读取失败(异常类型)」· 与「当日无异动槽」可分辨",
    "readiness_packs_job::_capacity_section": "包内印「⚠️ 本段没查成(异常类型)」+ 不许自算的口径 · savepoint 不毒化外层事务",
    "readiness_packs_job::_flow_temp_lines": "返「⚪ 读取失败(异常类型)—— 不是「方向没资金」」",
    "readiness_packs_job::_game_price_lines": "返「⚪ 博弈表读取失败 —— 不是「没有价位」」",
    "readiness_packs_job::_input_coverage_lines": "返「⚪ 输入覆盖表读取失败 · 不等于「输入齐全」」",
    "readiness_packs_job::_limit_watch_lines": "仅 JSON 文本解析失败分支(data_layer 是 jsonb,正常不走 str 分支);DB 读失败另有「⚪ 快照读取失败」行",
    "readiness_packs_job::_limit_watch_up_codes": "DB 读失败有 `logger.warning`;只有 JSON 文本损坏分支静默返 {}(jsonb 正常不走)",
    "readiness_packs_job::_mainline_surge_lines": "仅 surge_codes 文本解析失败分支(jsonb 正常不走);主读失败另有「读取失败 · 不等于无强候选」行",
    "readiness_packs_job::_pack_pointer_lines": "返「⚪ 读取失败(异常类型)」行",
    "readiness_packs_job::_panorama_line": "返「🧭 市场全景:读取失败(异常类型)」",
    "readiness_packs_job::_phase_line": "同上",
    "readiness_packs_job::_redflag_lines": "包内印「⚠️ 本段没查成 —— 不是今天没有红旗」",
    "readiness_packs_job::_regime_header_line": "返「🏷 资金主导方:读取失败(异常类型)」",
    "readiness_packs_job::run_endgame_readiness": "am 终稿首行读不出 ⇒ 包内印「(读取失败)」· 与「am 槽未产终稿」可分辨",
    "readiness_packs_job::wait_readings_slot": "返「读数表槽读取失败 · 异常类型」字符串,上层印进包 / 日志(读不到不挡出包)",
    "readiness_sentinel_job::_fetch_suspensions": "同上",
    "readiness_sentinel_job::_fetch_us_futures": "「任何失败 = no_data 如实报」· no_data 进卡面",
    "readiness_sentinel_job::_fetch_us_spot": "单指数缺 ⇒ continue,随后标普 / 纳指缺会退东财全球指数实时;全缺返 {'ok':False,'why':…}(no_data 进卡面)",
    "readiness_sentinel_job::_rerun_morning_materializers": "错因写 `out[名]={'error':…}`,汇总后 `logger.error`",
    "record_decision::_arm_watch_legs": "`_register_arm_failure`(CRITICAL 日志 + advisory_notes 回贴 + `decisions.update_log` 审计条目 `p01_arm_failure_demoted`),扫描器看不到 helper",
    "record_decision::_desk_quick_check": "held_weight 读失败 ⇒ hw=None ⇒ 买入侧 `weight` 按「目标仓位 − 0」即多算增量(偏保守),且紧随的 `run_quick_check` 同库同连接,读不到会按未知态拒;卖出侧 R6 永不拦",
    "record_decision::_dispatch_to_holdings_or_candidate_pool": "三处 · 拍板⑤ 意外异常降级保决策本体,降级本身写 gate_waivers 留痕",
    "record_decision::_divergence_route_message": "只影响「分歧态是否已 open」这一句提示,不影响分流结论(注释已写明)",
    "record_decision::_gate22_machine_reading": "返 dict `state='read_failed' + error`,随调用方落 update_log;契约「只有 state=ok 才可能 hit」,读坏当未命中、绝不拦 hold(docstring 明写)",
    "record_decision::_kb_listdir": "fail-closed:目录读不到 ⇒ 空集 ⇒ 该 KB 引用判 'missing' ⇒ 闸拒收并点名文件(消息略误导但不放行)",
    "research_view::latest_seat_file": "`exists()` 抛 OSError ⇒ 跳到更早一天,但返回值带 (日期, 路径),调用方看得到取的是哪天",
    "rule_budget::shared_on_demand_refs": "读不到就跳过,只影响预算报表的一行",
    "sector_accumulation::accumulation_card_lines": "返「💰 板块吸筹:读取失败(异常类型)」",
    "sector_accumulation::render_accumulation_lines": "返「⚪ 板块吸筹 no_data(异常类型)」",
    "sector_state::render_radar_lines": "印「雷达 no_data(异常类型)」· 与无昨日行时的 no_data 说明可分辨",
    "shareholder::_to_insider_date": "解析失败当作无日期(不阻塞其它记录)",
    "shareholder::get_actual_controller": "四处 · 两源 fallback,两源都失败时最外层 raise",
    "system_map_nightly::_commit_generated": "git commit 失败不阻塞 nightly 本务 · 生成文件已落盘",
    "system_map_nightly::_commit_weekly_outputs": "错因写 `weekly_note`,随 job 返回值落账;git commit 失败不阻塞 nightly 本务(文件已落盘)",
    "tactic_events::run_tactic_events": "六处错因都写进 `errs[...]`,随返回值 `errors` 落账(mainline / line_members / quotes / rearm / reseal_flow;tactic_events.py:2015 / :2035 已核);单票取数失败标 `missing:异常类型`",
    "ths_desk_sync_job::_host_up": "主机探活返 False ⇒ `_miss('GPU 主机连不上')` 记账",
    "ths_desk_sync_job::_read_state": "状态文件读坏 ⇒ {};仅同步作业自己的幂等状态",
    "ths_desk_sync_job::_run": "两处工具自身异常都转成退出码 1 + 错因进 buf / `_miss` 原因串",
    "ths_desk_sync_job::_ths_running": "返 None =「没问出来」,交给 sync 与远端闸判(docstring 契约)",
    "tushare_backup::derive_adj_factor": "日历没加载 ⇒ 现加载一次再判(CLI / 测试进程)",
    "tushare_backup::run_item": "基础池烧穿等 ⇒ 写 `note='iFinD 宇宙取不到 · 异常类型'`,行里带原因",
    "tushare_supplement::_forward_ann_days": "日历不可用 ⇒ 下一个周一至周五(注释已写明)",
    "tushare_supplement::_is_conn_error": "requests 缺位只少一类识别(`pragma: no cover`),随后按字符串匹配仍能判连接级失败",
    "tushare_supplement::_span_back_to_prev_trading_day": "日历不可用 ⇒ 用配置的 N 天(注释已写明);误差方向少拉",
    "tushare_supplement::backfill_main": "两处单期 / 单日失败都写 `r={table,status:'fail',reason}` 并进结果行",
    "tushare_supplement::job_tushare_supplement_ann_nontrading": "两处:日历失败按周历判并有 `logger.warning`;单表失败写 `status:'fail'` 并汇总进 `fail`",
    "wiring::run_probe": "两处 · 探针自身异常,探针结果三态且进日报",
    "workaround_counter::scan_transcripts": "单个转录文件打不开只跳过一份;运维计数件",
    "workaround_counter::transcript_files": "单个文件 stat 失败只跳过一份;运维计数件",
    # ── 2026-12-03 · 台账 M102 · 路 E E-13:DEC-341 那批决策路径 S1 逐处裁(19 处可见降级进册 · 另 6 处真吞已改成有声:
    #    issue_verify::check_test_db ×2 · line_ruling::_home_now / _blocked_state · line_state_ruling::object_members ·
    #    theme_cluster::valid_clusters / pool_of / refresh_machine_pool —— 各加一行 logger.warning,不进册)
    "desk_act::_branch_compiled": "契约:`if` 句编不成条件 ⇒ None = 照收这句文字(次日结算那一支判不了 · 结算侧印判不了),不拦写口",
    "desk_floors::_machine_of": "读不到 ⇒ `ls={ok: False, error}` ⇒ 返 `unknown` + 「夜里那一半线状态读不到」说明进 notes,执行官看得见",
    "desk_jobs::_calendar": "内存日历没加载 ⇒ 加载后重取一次,第二次照抛(调用方自己接)· 只吞第一次的「没加载」",
    "expect_settlement::compile_branch": "整句编不成 ⇒ 退到逐段编(下一段的 `errs` 收每一段编不成的原因并返回),不是吞",
    "holdings_read::query_event_inbox_tool": "积压读失败 ⇒ 返 `backlog={n: None, missing: 'unknown', note: '积压读失败 · 异常类型'}` 随工具结果给调用方(与「积压 0」可分辨)",
    "line_ruling::record_rulings": "日子不对 ⇒ 每一项进 `rejected`(带 ValueError 原文)返给写口调用方,回执形状同逐项拒收",
    "line_state_ruling::rejudged_recently": "只决定对账单里「近 N 分钟改判过」那一列(纯展示 · 不进任何闸 · 不拦写口)⇒ 读失败当没改判过,最坏少印一个标记",
    "market_dims::collect_series": "事件日历那一格读不到 ⇒ 落 (None, 'unknown', 异常原因) ⇒ 十维表那一行 missing=unknown + note,卡面印缺(不当 0)",
    "object_cards::panic_half_cell": "读不到 ⇒ 落一格值 None 的缺位格(unknown + 原因)· 卡上印缺位,不当成「没有恐慌仓」",
    "opportunity_audit_job::load_lines_by_day": "返 ({}, 错因串)· 调用方把错因记进对账结果(只认点票的放过行 · 如实记)",
    "panic_grid_intraday::intraday_iv_reading": "取不到 / 超时 ⇒ 返 `why='新浪期权链取不到(异常类型)'` ⇒ 恐慌格这一格判读不到并印原因(不成立 ≠ 没恐慌)",
    "path_base_rate::compute_stock": "单条隔离 ⇒ 那一行 `stats={missing: 'unknown', note: 异常原因}` 落表,证据包页印判不了",
    "playbook::check_reading": "两处 · 缺位 / 容差没登 ⇒ 返 (行, 拒收话)· 写口把拒收话原样回给执行官(「缺位写 v: null」「先补字典」),不是吞",
    "playbook::snapshot_block": "记分读不到 ⇒ `scorecard={missing: 'unknown', note: '读失败 异常类型'}` 随作战计划读口返回(与「没有记分」可分辨)",
    "readiness_sentinel_job::_ruled_cell": "读不到 ⇒ 包内印「🔴 正负面裁定读不到 ⇒ 不是没人裁过」",
    "scorecards_job::books_health": "读不到 ⇒ 那一本 `n=None + error=异常原因`,日报第一行标红点名",
    "scorecards_job::passes_by_book": "读不到 ⇒ 返 `_missing` 一句(迁移前没有这一列)· 记分卡印缺",
    "scorecards_job::rejections_line": "读不到 ⇒ 返「🔴 被拦留痕读不到(异常类型)—— 不是 0」进日报",
    "tactic_events::buyable_of": "状态读不到 ⇒ 返 (False, '所认对象状态读不到(异常类型)')· 叫醒行印不标买得到的原因(不当没被拦)",
    # 2026-12-04 批 2 登记回填(路 B / C 带进 15 个未裁位点 · 逐条读代码 · 都有出口:拒收点名 / 判不了 / 回执写明)
    "desk_act::validate_buy_five_lines": "BookShapeError ⇒ 进 `add(...)` 缺项列表,写口一次把全部缺项拒回(B-13)· 不是吞",
    "desk_act::_board_distribution_part": "读不到 ⇒ `trace['board_distribution'].read_error` 留痕并不要求这一条;快核那边按「读不到必答」兜(状态读不到是必答读数)",
    "desk_act::_collect": "DeskShapeError / DeskActError ⇒ 并进 `fact_items` 一次拒回(每项字段 · 为什么 · 正确写法)· 引用读数不是事实的 CitedReadingsError 原样抛出",
    "desk_act::record_pass": "DeskActError ⇒ `bad(...)` 收进缺项列表,放过 / 批量放过拒收时一次返回全部缺项并落 `desk_gate_rejections`(B-13)· 不是吞",
    "expect_settlement::cond_from_item": "ConditionError ⇒ 返 (None, 错误文本前 200 字),调用方拒收次日预期表并点名哪一支哪一条编不出",
    "expect_settlement::compile_if_strict": "整句编不出 ⇒ 落到下面的按「且」拆分逐条编译;仍编不出 ⇒ errs 带原句拒收(写口 `validate_expect`)· 这一处只是第一种写法试不通",
    "expect_settlement::settle": "篮子读坏 ⇒ `bv = {outcome: unknown, why: 篮子读数缺(读失败 类型)}`,只按写下的条件结算并把「篮子口径:…」写进结算说明(`detail.basket`)· 不当篮子不弱",
    "holding_readings::_prev_td": "日历读不到 ⇒ None = 判不了,调用方当缺(昨收篮子行读不到 ⇒ 不叫 · 不猜上一日)· 先试加载前后三年日历再放弃",
    "holding_readings::_locked_today": "t1_sell_quota 读不到 ⇒ None(判不了)⇒ 照叫「走或留」,不当锁定而悄悄不叫(买入当天只印读数那条要读得到才生效)",
    "holding_readings::_event_book_for": "催化正负面裁定读不到 ⇒ polarity=None ⇒ 只按有效期判,不当「没裁 = 正面」(book_basis 同一读口 · 读不到不认推力)",
    "holding_readings::run_holding_readings": "篮子读数读坏 ⇒ `bc.why = 篮子读数缺(读失败 类型)`,只少这一组格(篮子相关读数写缺 · 确认判不了为空),不拖垮别的读数;回执 miss 里看得见",
    "exit_quality::_ruler_basket": "第一把尺表读不到(没建 / 读失败)⇒ 篮子版那一格空(`capture_vs_basket` NULL · 不当 0),已了结周期次日重发近 `CLOSED_BACKFILL_DAYS` 自愈",
    "exit_quality::_fill_moments": "指令账读不到 ⇒ 成交时刻不知道 ⇒ 退原口径(MFE / MAE 窗取不到成交时刻 ⇒ `mfe_mae_basis` 不标「成交之后」· 看得见)",
    "opportunity_audit_job::load_desk_window": "座位读不到 ⇒ `presence = {day: unknown, why: 异常类型}`,判不了不当缺席(不记无人值守 · 也不拿窗里前几天的放过填)",
    "opportunity_ledger::desk_presence": "某张账表读不到 ⇒ `extra = {}` ⇒ 那一场记 unknown(判不了),不当缺席(不记无人值守)",
}


def adjudication_gap(rows: list[dict[str, Any]]) -> dict[str, list[str]]:
    """→ {"unjudged": [...], "stale": [...]} · 册子必须**两个方向**都对得上.

    `unjudged` = 现查是 S1 但册子里没有 ⇒ 还没人看过它,必须裁。
    `stale`    = 册子里有而现查已经不是 S1 ⇒ **过期条目也报红**,
                 否则册子会退化成一张只增不减的免死名单(`DEC-196` 死法之二)。
    """
    live = {f"{Path(str(r['file'])).stem}::{r['func']}" for r in rows if r["grade"] == "S1"}
    return {
        "unjudged": sorted(live - set(_S1_ADJUDICATED)),
        "stale": sorted(set(_S1_ADJUDICATED) - live),
    }


def run() -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    files = decision_path_files()
    for f in files:
        rows.extend(scan_file(f))
    by_grade: dict[str, int] = {}
    for r in rows:
        by_grade[r["grade"]] = by_grade.get(r["grade"], 0) + 1
    return {
        "scanned_files": len(files),
        "handlers": len(rows),
        "by_grade": dict(sorted(by_grade.items())),
        "rows": rows,
    }


_PROBE = """
import logging
logger = logging.getLogger(__name__)

def s1_all_silent():
    try:
        x = 1
    except Exception:
        pass

def s1_bare_return():
    try:
        x = 1
    except Exception:
        return None

def s2_debug_only():
    try:
        x = 1
    except Exception:
        logger.debug("quiet")

def s3_warns():
    try:
        x = 1
    except Exception as e:
        logger.warning(f"loud {e}")

def s3_counts():
    _C = {}
    try:
        x = 1
    except Exception:
        _C.setdefault("k", 0)

def s3_reraises():
    try:
        x = 1
    except Exception:
        raise

def s0_value_coercion(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None

def s1_narrow_but_io(cur):
    try:
        cur.execute("SELECT 1")
    except (TypeError, ValueError):
        return None
"""


def selftest() -> bool:
    """双半:S1 必须判出来 ∧ S3 一条都不许被判成 S1(只测前者 = 全判 S1 也能过)"""
    import tempfile

    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "probe.py"
        p.write_text(_PROBE, encoding="utf-8")
        got = {r["func"]: r["grade"] for r in scan_file(p)}
    want = {
        "s1_all_silent": "S1",
        "s1_bare_return": "S1",
        "s2_debug_only": "S2",
        "s3_warns": "S3",
        "s3_counts": "S3",
        "s3_reraises": "S3",
        # S0 = 纯值转换,静默是它的契约;而**同样窄的异常包住一次 DB 调用就不是** ⇒ 仍判 S1
        "s0_value_coercion": "S0",
        "s1_narrow_but_io": "S1",
    }
    bad = {k: (got.get(k), v) for k, v in want.items() if got.get(k) != v}
    print(
        f"[selftest] 合成样本 {len(want)} 段 · 判错 {len(bad)} 段 ⇒ {'PASS' if not bad else 'FAIL'}"
    )
    for k, (g, w) in bad.items():
        print(f"           {k}: 实得 {g} · 应为 {w}")
    ok = not bad

    # ── 裁定册的**双向**自测(2026-09-03 · `pending_work#356`)──
    # 🔴 只查「未裁」不查「过期」⇒ 册子会慢慢烂成只增不减的免死名单(`DEC-196` 死法之二)。
    #    本轮实测这一半**当场抓到了我自己抄错模块名**:14 未裁 + 15 过期,
    #    全是同一批函数配错了模块 —— 只写单向的话,那 15 条会一直躺在册子里假装裁过。
    probe_live = [
        {"file": "src/fetch/zzz_probe.py", "func": "never_exists", "grade": "S1"},
    ]
    g_pos = adjudication_gap(probe_live)
    if "zzz_probe::never_exists" not in g_pos["unjudged"]:
        print("[selftest] 🔴 未裁那一格抓不住新位点 ⇒ 它是恒绿的")
        ok = False
    if not g_pos["stale"]:
        print("[selftest] 🔴 过期那一格对「册子里有而现查没有」返空 ⇒ 免死名单化不会被发现")
        ok = False
    # 现查必须两边都是 0(册子是本轮清干净的,回归立刻红)
    g_now = adjudication_gap(run()["rows"])
    if g_now["unjudged"] or g_now["stale"]:
        print(f"[selftest] 🔴 现查对不上 —— 未裁 {g_now['unjudged']} · 过期 {g_now['stale']}")
        ok = False
    return ok


def main() -> int:
    ap = argparse.ArgumentParser(description="决策路径静默 except 分级(只读 · AST)")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--grade", default="S1", help="文本模式只列这一级(默认 S1)")
    a = ap.parse_args()
    if a.selftest:
        return 0 if selftest() else 3
    if not selftest():
        print("🔴 分级器自检未过 ⇒ 本次读数作废")
        return 3
    r = run()
    gap = adjudication_gap(r["rows"])
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return 0
    print(
        f"\n决策路径 {r['scanned_files']} 份 · except 处理器 {r['handlers']} 个 · 分级 {r['by_grade']}"
    )
    print(
        "  S1 = 全静默(pass / continue / return 常量,零日志零计数零 raise)⇒ **吞掉没人知道**\n"
        "  S2 = 只写 debug/info · S3 = 有声(warning+ / 计数 / raise)\n"
        "\n— S1 逐条(按文件)· 口径 = 决策路径(见本脚本 docstring,**别再各扫各的**)—"
    )
    sel = [x for x in r["rows"] if x["grade"] == a.grade]
    by_file: dict[str, list[dict[str, Any]]] = {}
    for x in sel:
        by_file.setdefault(x["file"], []).append(x)
    for f, xs in sorted(by_file.items(), key=lambda kv: -len(kv[1])):
        print(f"\n── {f}  ({len(xs)} 处)")
        for x in xs:
            print(f"   {x['func']}  · L{x['line']}  {x['text']}")
    print(
        f"\n共 {len(sel)} 处 {a.grade}。⚠️ **这不是一张「全要改」的名单** —— "
        "很多 S1 是有意的(推送失败不该拖垮主链)。判据是**吞掉之后有没有人会知道**,"
        "逐条过铁律 39.1 三问再动手。"
    )
    # ── 裁定册对账(2026-09-03 · `pending_work#356` 的落点)──
    print()
    print(
        f"— S1 裁定册 —  已裁 {len(_S1_ADJUDICATED)} 个位点 · "
        f"🔴 未裁 {len(gap['unjudged'])} · 🔴 册子过期 {len(gap['stale'])}"
    )
    for k in gap["unjudged"]:
        print(f"   🔴 未裁 {k} —— 问一句「吞掉之后有没有人会知道」,答完往册子加一行")
    for k in gap["stale"]:
        print(f"   🔴 过期 {k} —— 已不再是 S1,从 `_S1_ADJUDICATED` 删掉这一行")
    if not gap["unjudged"] and not gap["stale"]:
        print("   ⚪ 册子与现查完全对齐 ⇒ 上面每一处都有人看过并写下了理由")
    return 1 if (gap["unjudged"] or gap["stale"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
