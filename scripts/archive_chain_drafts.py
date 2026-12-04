"""chain.md 草稿 → KB 归档器(2026-06-11 · DEC-127 治本).

⚠️ 背景:industry_chain_research SKILL.md Phase 5 钦定「Cowork 写草稿到
var/cowork_outputs/chain_drafts/ · Claude 验证 chain_graph 后归档 KB」(红线8:沙箱不 git commit)。
但该归档闭环从未执行 → KB industry-supply-chain/ 永远只有 README+模板 →
2026-06-11 真跑 sub-agent 读不到往期链图 · 错误归因成"沙箱未挂 KB"。
本脚本把闭环补上:校验(src/kb/chain_graph 结构门)→ 拷贝 knowledge-base/industry-supply-chain/<key>/chain.md。

用法(0-LLM · 每日 06:00 由 `src/fetch/chain_archive_job.py` 跑 · 也可会话手跑 · 铁律10):
  uv run python scripts/archive_chain_drafts.py            # dry-run(只校验 + 打印计划)
  uv run python scripts/archive_chain_drafts.py --apply    # 真归档

策略:
- 草稿文件名 stem(**去掉尾部 `_draft`**)= direction_key(= chain.md mainline_key 锚)
- 同一 key 多份候选 → **按 mtime 取最新的那份**
- 结构校验 FAIL → 跳过该篇 + 如实打印 issue(不归档残缺链图 · L6 诚实)
- 含「待 Cowork digestion 填充」占位哨兵 → 跳过(内容未填完)
- KB 已存在且内容一致 → skip(幂等);不一致 → 草稿覆盖(周度重研究 = 最新认知)
- 🔴 **KB 文件比草稿新 → 不覆盖**(2026-09-06 · DEC-218 KB 体检第 1 批):KB 全域体检会直接改 chain.md
  正文与末尾核段,而草稿是更早的研究稿;没有这条守卫,06:00 会把人工核补整份回退成旧稿,
  而且看起来一切正常(`skipped` 里如实列出,进 18:20 日报)。新草稿(mtime 更新)照常覆盖。

════════════════════════════════════════════════════════════════
🔴 2026-08-17 · 44 天归档断链的**三层真因**(逐条治了,别再拆开看)
════════════════════════════════════════════════════════════════

① **归档是人工环节,没人跑** —— 最后一次归档 2026-07-04,44 天。
   ⇒ 治法:挂 `chain_archive_job` 每日 06:00(0-LLM 纯校验+搬运,不属红线8;
     判据见 CLAUDE.md「纯规则 0-LLM 本地 job 不属无头 LLM · DEC-171」)。

② 🔴 **2026-07-19 拍板⑫ spill-to-disk 把草稿文件名改成 `<key>_draft.md`,
   而本脚本把 `mainline_key` 锚在文件名 stem 上** ⇒ `mainline_key='ai_compute_chain'`
   与期望 `'ai_compute_chain_draft'` 不锚定 ⇒ **07-19 之后的草稿一份都归不进去**。
   实测 @2026-08-17:11 份校验失败里 **7 份纯粹挂在这一个后缀上**。
   ⇒ **只做 ① 的话,job 会每天跑、每天归档 0 份,而且看起来一切正常。**
   ⇒ 治法:`_key_of()` 去尾部 `_draft`。

③ **同一份 spec 里 spill 落盘那一行没有重复锚定头要求** —— SKILL.md line 139
   (拍板⑫)只说(略),line 190 才写「必带
   `<!-- mainline_key: -->` + 必含链结构/Citations」。sub-agent 按 139 落盘,
   **系统性缺锚定头** ⇒ 08-09 那两份 21KB/47KB 真研究因此报废。
   ⇒ 治法:139 那行补齐要求(已改),否则 ② 修好后新稿照样进不来。

🔑 **STALE 警报(本轮新增的不变量)**:同一 key 若「更新的草稿没过校验、更旧的过了」,
   归档旧版时**必须报警**。否则 KB 会出现一份看起来是现役、实际停在 5 周前的 chain.md,
   而**读到旧的不会报错**(边级五问 ④ 那条最毒的失败模式)。

🔴 **2026-09-17 两处补(台账治本轮 A6)**:
- **非链图产物不算「校验失败」**:草稿目录里还住着轻审 / 探针 / 扫描稿(`light_review_*` / `r11_probe_*` /
  `phase0a_scan_*`)—— 无 `mainline_key` 锚、全文没有「链结构」、**且**不是落盘契约名 `<key>_draft.md` 的
  一律记 `ignored`,不进 `failed`。此前 06:00 job 天天报「校验失败 10」,其中 8 份是这类稿 ⇒ 18:20 日报这一段
  **天天假红**,两条真失败被淹在里面:`ai_application_agent_chain_draft.md`(契约名 · 锚与「链结构」都缺)与
  `r11_probe_aidc_power_20260906.md`(有「链结构」没锚)。⚠️ 契约名那一条不能省 —— 只按内容判会把前者藏掉。
- **KB 索引漂移**:`INDEX.md` §1 对照表是「direction_key → 链图文件」的注册表,新建链图不登记 ⇒
  「按 direction_key 找不到 chain.md」会被读成「这条方向缺研究」。返 `index_drift`(KB 有 chain.md
  而 §1 无 `<key>/chain.md`);`--apply` 时对**本次新建归档**的 key 自动追加「同名 · chain_archive_job 自动登记」行
  (异名 / 母文档映射是判断,不自动写 —— 那类漂移只报)。
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.kb.chain_graph import (  # noqa: E402
    extract_mainline_key,
    is_pending_digestion,
    validate_chain_graph,
)

DRAFTS_DIR = ROOT / "var" / "cowork_outputs" / "chain_drafts"
KB_DIR = ROOT / "knowledge-base" / "industry-supply-chain"


def _load_pe_static_guard() -> Callable[[str], list[str]] | None:
    """复用 postflight_check.py 的 find_pe_static_misuse(单一正则源 · 不复制正则防漂移).

    2026-06-16 某股 XXXXXX 事故治本第 2 道确定性闸:postflight 只扫草稿,本归档闸是数据真落 KB
    的最后一关——草稿即便没经 postflight,误用也不许进知识库(下游 skill 读 chain.md 选股的真相源)。
    本脚本主会话跑(铁律10)· 全仓在 · importlib 按路径加载即可。
    """
    pf_path = (
        ROOT / "cowork-projects-source" / "scheduled-tasks" / "_shared" / "postflight_check.py"
    )
    spec = importlib.util.spec_from_file_location("postflight_check", pf_path)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    with contextlib.suppress(Exception):
        spec.loader.exec_module(mod)
        return mod.find_pe_static_misuse
    return None


#: 落盘接力后缀(2026-07-19 拍板⑫ spill-to-disk)· 锚 direction_key 时必须剥掉
_DRAFT_SUFFIX = "_draft"


#: KB 对照表 §1 的起止标题(`INDEX.md` · 只在这一节里找 `<key>/chain.md`)
_INDEX_SECTION_START = "## 1 ·"
_INDEX_SECTION_END = "## 2 ·"


#: 周锚轻会 R11 探查槽的落盘名前缀(spec「轻量纵深 probe(链结构 + 链主 PE + 3-why)」· 每份都写链结构)
_PROBE_PREFIX = "r11_probe_"


def is_chain_product(content: str, filename: str = "") -> bool:
    """是不是链图稿:有 `mainline_key` 锚 / 全文出现「链结构」(与 `validate_chain_graph` 同一判法)/
    文件名是深研落盘契约名 `<key>_draft.md`(拍板⑫ spill-to-disk:这个名字本身就是(略)的声明).

    三样都没有 = 轻审 / 探针 / 扫描稿,不是「没过校验的链图」(A6 · 2026-09-17)。
    🔴 契约名那一条不能省:`ai_application_agent_chain_draft.md` 锚与「链结构」都缺 —— 它是**真失败**
    (深研写了稿却归不进 KB),只按内容判会把它藏进 ignored。
    🔴 2026-10-25:`r11_probe_*` 按文件名认作探查稿 ⇒ 不是链图产物。周锚 spec 要求**每份** R11 探查稿写链结构,
    而文件名推出的键(`r11_probe_<日期>`)永远不是方向键 ⇒ 按内容判它们**结构上永久红**(`r11_probe_20261018.md`
    10-18 起日报天天 ❌ · 10-25 那份还自造了锚 `r11_probe_industrial_gases`);探查够格是「下周晋级」后按方向键另写
    `<key>_draft.md`,不从探查稿归档。
    """
    if Path(filename).name.startswith(_PROBE_PREFIX):
        return False
    return (
        extract_mainline_key(content) is not None
        or "链结构" in content
        or Path(filename).stem.endswith(_DRAFT_SUFFIX)
    )


def _index_section(index_text: str) -> tuple[int, int] | None:
    i = index_text.find(_INDEX_SECTION_START)
    if i < 0:
        return None
    j = index_text.find(_INDEX_SECTION_END, i)
    return i, (j if j >= 0 else len(index_text))


def index_drift(index_text: str, keys: list[str]) -> list[str]:
    """KB 有链图、而 `INDEX.md` §1 对照表里没有 `<key>/chain.md` 的 key(纯函数 · 找不到 §1 ⇒ 全报)."""
    span = _index_section(index_text)
    sec = index_text[span[0] : span[1]] if span else ""
    return sorted({k for k in keys if f"{k}/chain.md" not in sec})


def append_index_rows(index_text: str, keys: list[str], today: str) -> str:
    """在 §1 对照表最后一行之后追加「同名」行(纯函数 · §1 或表格不存在 ⇒ 原样返回,不猜位置)."""
    span = _index_section(index_text)
    if not span or not keys:
        return index_text
    head, sec, tail = index_text[: span[0]], index_text[span[0] : span[1]], index_text[span[1] :]
    lines = sec.split("\n")
    last = max((n for n, ln in enumerate(lines) if ln.startswith("|")), default=-1)
    if last < 0:
        return index_text
    rows = [
        f"| `{k}` | `{k}/chain.md` | 同名 · {today} chain_archive_job 自动登记(新建归档 · 异名/母文档映射请人工改写本行) |"
        for k in keys
    ]
    lines[last + 1 : last + 1] = rows
    return head + "\n".join(lines) + tail


def _key_of(draft: Path) -> str:
    """草稿文件名 → direction_key(剥掉 spill-to-disk 的 `_draft` 尾巴).

    🔴 这一行就是 44 天归档断链的第二层真因(见模块头 ②)。
    `removesuffix` 而不是 `replace` —— key 中段出现 `_draft` 是合法的,只剥尾部。
    """
    return draft.stem.removesuffix(_DRAFT_SUFFIX)


def run_archive(apply: bool = False) -> dict[str, Any]:
    """校验 + 归档 · 返结构化结果(供 `chain_archive_job` 与 18:20 日报消费).

    🔑 **返值而不是只打印** —— 原脚本只 print,所以「归档了几份 / 谁没过」这件事
    只存在于某次会话的终端里,**没有任何机器面**(边级五问 ⑤:断了会有人知道吗 = ❌)。
    """
    if not DRAFTS_DIR.is_dir():
        return {"status": "no_drafts_dir", "dir": str(DRAFTS_DIR)}

    pe_guard = _load_pe_static_guard()

    # 按 direction_key 归组 → 每组按 mtime 降序(最新的先试)
    by_key: dict[str, list[Path]] = {}
    for p in sorted(DRAFTS_DIR.glob("*.md")):
        by_key.setdefault(_key_of(p), []).append(p)
    for v in by_key.values():
        v.sort(key=lambda p: p.stat().st_mtime, reverse=True)

    archived: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    stale: list[dict[str, Any]] = []
    kb_newer: list[dict[str, Any]] = []
    ignored: list[dict[str, Any]] = []

    for key, cands in sorted(by_key.items()):
        picked: Path | None = None
        rejected: list[dict[str, Any]] = []
        for draft in list(cands):  # 最新的先试 · 过不了就退而求其次,但会报 STALE
            content = draft.read_text(encoding="utf-8")
            if not is_chain_product(content, draft.name):
                # 非链图产物(轻审 / 探针 / 扫描稿)· 不参与该 key 的新旧比较,也不算校验失败
                ignored.append(
                    {
                        "file": draft.name,
                        "why": (
                            "R11 探查稿(周锚 probe-only 槽 · 晋级后按方向键另写链图稿)"
                            if draft.name.startswith(_PROBE_PREFIX)
                            else "无 mainline_key 锚 · 无「链结构」· 非 `_draft` 契约名 ⇒ 非链图产物"
                        ),
                    }
                )
                cands.remove(draft)
                continue
            issues = validate_chain_graph(content, expected_key=key)
            if is_pending_digestion(content):
                issues.append("含占位哨兵(内容未填完)")
            pe_hits = pe_guard(content) if pe_guard else []
            if pe_hits:
                issues.append(
                    f"pe_static 误当便宜/周期底锚(铁律12 · DEC-080/117):{pe_hits[0][:80]}"
                )
            if issues:
                rejected.append({"file": draft.name, "issues": issues})
                continue
            picked = draft
            break

        failed.extend(rejected)

        if picked is None:
            continue

        # 🔴 不变量:更新的稿没过、更旧的过了 ⇒ KB 会静默停在旧版本,而读到旧的不会报错
        if rejected and cands[0] is not picked:
            newest = cands[0]
            stale.append(
                {
                    "key": key,
                    "archiving": picked.name,
                    "archiving_mtime": _mtime_str(picked),
                    "newer_rejected": newest.name,
                    "newer_mtime": _mtime_str(newest),
                    "days_stale": round(
                        (newest.stat().st_mtime - picked.stat().st_mtime) / 86400, 1
                    ),
                }
            )

        content = picked.read_text(encoding="utf-8")
        target = KB_DIR / key / "chain.md"
        if target.exists() and target.read_text(encoding="utf-8") == content:
            skipped.append({"file": picked.name, "why": "与 KB 一致(幂等)"})
            continue
        # 🔴 KB 比草稿新 = 人工核补(KB 体检)在草稿之后 ⇒ 不许拿旧稿回退它(2026-09-06)
        if target.exists() and target.stat().st_mtime > picked.stat().st_mtime:
            skipped.append(
                {
                    "file": picked.name,
                    "why": f"KB 比草稿新({_mtime_str(target)} > {_mtime_str(picked)})· 人工核补不回退",
                }
            )
            kb_newer.append(
                {"key": key, "kb_mtime": _mtime_str(target), "draft_mtime": _mtime_str(picked)}
            )
            continue
        action = "覆盖" if target.exists() else "新建"
        if apply:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(picked, target)
        archived.append(
            {
                "file": picked.name,
                "key": key,
                "target": str(target.relative_to(ROOT)),
                "action": action,
            }
        )

    # KB 索引漂移:现有链图 ∪ 本次将新建的 key,§1 对照表里没有的都报;apply 只替本次新建的补登记
    index_path = KB_DIR / "INDEX.md"
    index_text = index_path.read_text(encoding="utf-8") if index_path.exists() else ""
    kb_keys = [p.parent.name for p in KB_DIR.glob("*/chain.md")] if KB_DIR.is_dir() else []
    new_keys = sorted({a["key"] for a in archived if a["action"] == "新建"})
    drift = index_drift(index_text, sorted(set(kb_keys) | set(new_keys)))
    rows_added: list[str] = []
    if apply and index_text:
        to_add = [k for k in new_keys if k in drift]
        if to_add:
            from datetime import date as _date

            index_path.write_text(
                append_index_rows(index_text, to_add, _date.today().isoformat()), encoding="utf-8"
            )
            rows_added = to_add
            drift = [k for k in drift if k not in to_add]

    return {
        "status": "ok",
        "applied": apply,
        "archived": archived,
        "skipped": skipped,
        "failed": failed,
        "stale": stale,
        "kb_newer": kb_newer,
        "ignored": ignored,
        "index_drift": drift,
        "index_rows_added": rows_added,
    }


def _mtime_str(p: Path) -> str:
    from datetime import datetime

    return datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d")


def main() -> int:
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    ap = argparse.ArgumentParser(description="chain.md 草稿校验 + 归档 KB")
    ap.add_argument("--apply", action="store_true", help="真写 KB(默认 dry-run)")
    args = ap.parse_args()

    res = run_archive(apply=args.apply)
    if res["status"] != "ok":
        print(f"[ERR] {res['status']}:{res.get('dir')}")
        return 1

    tag = "✅" if args.apply else "[dry-run]"
    for a in res["archived"]:
        print(f"{tag} {a['file']} → {a['target']}({a['action']})")
    for s in res["skipped"]:
        print(f"⏭️ {s['file']} {s['why']}")
    for f in res["failed"]:
        print(f"❌ {f['file']} 结构校验 FAIL(不归档):")
        for issue in f["issues"]:
            print(f"   - {issue}")
    for st in res["stale"]:
        print(
            f"🔴 STALE · {st['key']}:归档的是 {st['archiving']}({st['archiving_mtime']}),"
            f"而更新的 {st['newer_rejected']}({st['newer_mtime']} · 新 {st['days_stale']} 天)没过校验"
            f" ⇒ KB 会停在旧版本,而读到旧的不会报错"
        )

    for k in res["index_rows_added"]:
        print(f"📝 INDEX §1 追加「同名」行:{k}")
    if res["index_drift"]:
        print(
            f"⚠️ INDEX §1 对照表缺行(KB 有链图 · 需人工判同名 / 异名):{', '.join(res['index_drift'])}"
        )

    mode = "APPLY" if args.apply else "DRY-RUN"
    print(
        f"\n{mode} · 归档 {len(res['archived'])} · 跳过 {len(res['skipped'])}"
        f" · 校验失败 {len(res['failed'])} · STALE {len(res['stale'])}"
        f" · 非链图产物 {len(res['ignored'])}"
    )
    return 2 if res["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
