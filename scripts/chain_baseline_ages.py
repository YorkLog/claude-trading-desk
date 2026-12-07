#!/usr/bin/env python
"""研判场排席用 · 每条 active 方向的深研底稿(KB chain.md)多旧 · 0-LLM 只读(DEC-279 ⑧ · 2026-10-11 用户拍板方案 1)

为什么要它:研判场「重研位」原按 `active_directions.updated_at` 最旧优先轮转,而普通位每晚写库都会刷新它
⇒ 轮转条件永远不触发(10-04 之后 5 个庭夜重研位 0 席 · 最后一次 09-23)。改按**底稿日期**轮转:
底稿缺失 / 超过 `STALE_TD` 个交易日 ⇒ 当晚重研位按 ICR 完整配方深研并重写底稿。

底稿日期 = 链图头注释 `last_digested: YYYY-MM-DD`(ICR / 重研位写的),没有就用文件修改日期(归档日)。
链图路径先按同名目录找,再按 KB 索引 §1 对照表(direction_key ≠ mainline_key 的历史异名)找。

🔴 **DEC-330 B7(2026-11-06 · 用户(略))起再多一列「今晚全项」**:研究方向普通位每晚只核增量 + kill + 四价,
底稿另五项(卡点 · 四问 · 共识差 · EPS 弹性 · lead-lag)按事件触发;**底稿龄轮转**保证每条链一轮底稿里至少做一次全项 ——
底稿龄 ≥ `FULL_CHECK_TD` 个交易日、本轮还没做过全项(分链文件行首 `BASELINE_CHECK: full`)⇒ 当晚普通位做全项;超 `STALE_TD` 照旧走重研位。
为什么:11-05 夜 13 个研究方向席每晚逐项核卡点 / 四问 / EPS,而研究方向席最强票对同链同伴 5 日 −0.82pp(n 163 · 48% 跑赢)·
PREDICT 跑赢 49%(n 120)—— 慢变量每晚逐项重核,快变量(市场线)只有一个席(AUDIT-2026-11-06 发现 8)。

用法(研判场 §1 排席时跑 · 输出表直接贴进 ckpt):
    uv run python scripts/chain_baseline_ages.py              # 对今天
    uv run python scripts/chain_baseline_ages.py --asof 2026-10-11
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

KB = _ROOT / "knowledge-base" / "industry-supply-chain"
INDEX = KB / "INDEX.md"
STALE_TD = 7
#: 底稿龄到这么多个交易日起,本轮还没做过全项的链当晚普通位做一次全项核对(DEC-330 B7 · 一轮底稿约 8 个交易日 ⇒ 轮中一次)
FULL_CHECK_TD = 4
#: 分链文件(庭日命名)· 全项核对的机器行(行首 · 行中引用不算)
WORK_DIR = _ROOT / "var" / "cowork_outputs" / "_work"
_FULL_CHECK_RE = re.compile(
    r"^\s*(?:[-*]\s*)?\**\s*BASELINE_CHECK\s*\**\s*[:：]\s*\**\s*full\b",
    re.IGNORECASE | re.MULTILINE,
)
_SEAT_FILE_RE = re.compile(r"^mainline_review-(\d{8})-(.+)\.md$")
_DIGESTED_RE = re.compile(r"last_digested:\s*(\d{4}-\d{2}-\d{2})")
_INDEX_ROW_RE = re.compile(r"^\|\s*`([a-z0-9_]+)`\s*\|\s*`([a-z0-9_]+)/chain\.md`")


def index_map(text: str) -> dict[str, str]:
    """KB 索引 §1:direction_key → 链图目录名(异名映射)· 纯函数."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        m = _INDEX_ROW_RE.match(line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def baseline_date(path: Path) -> tuple[date | None, str]:
    """底稿日期与来源 · 纯读文件."""
    if not path.is_file():
        return None, "无底稿"
    head = path.read_text(encoding="utf-8", errors="replace")[:4000]
    m = _DIGESTED_RE.search(head)
    if m:
        return date.fromisoformat(m.group(1)), "last_digested"
    return datetime.fromtimestamp(path.stat().st_mtime).date(), "文件日期"


def trading_days_between(a: date, b: date, cal: frozenset[date] | set[date]) -> int:
    """a 之后到 b(含)之间的交易日数 · 纯函数."""
    return sum(1 for d in cal if a < d <= b)


def full_check_days(key: str, work_dir: Path = WORK_DIR) -> list[date]:
    """本链分链文件里行首写了 `BASELINE_CHECK: full` 的庭日(升序 · 文件读不到就跳过 —— 缺记录只会让当晚多做一次全项)."""
    out: list[date] = []
    if not work_dir.is_dir():
        return out
    for p in work_dir.glob(f"mainline_review-*-{key}.md"):
        m = _SEAT_FILE_RE.match(p.name)
        if not m or m.group(2) != key:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if _FULL_CHECK_RE.search(text):
            out.append(datetime.strptime(m.group(1), "%Y%m%d").date())
    return sorted(out)


# rule:mainline.baseline_check_by_trigger
def full_check_due(
    td: int | None,
    baseline: date | None,
    checked_days: list[date],
    cal: frozenset[date] | set[date],
) -> bool:
    """今晚普通位该不该做底稿全项核对(纯函数 · DEC-330 B7).

    无底稿 / 超 `STALE_TD`(走重研位)/ 龄 < `FULL_CHECK_TD` ⇒ 否;否则本轮(底稿日之后)还没做过全项 ⇒ 是。
    「本轮做过」= 某份写了全项的分链文件那晚底稿龄 ≥ `FULL_CHECK_TD` − 1:分链文件按庭日命名,本表按跑表当天
    (庭日次日凌晨)算龄,两者差一个交易日 —— 同一晚做过的那份不能下一晚再被要求一次。
    """
    if td is None or baseline is None or td < FULL_CHECK_TD or td > STALE_TD:
        return False
    return not any(
        trading_days_between(baseline, d, cal) >= FULL_CHECK_TD - 1 for d in checked_days
    )


def compute_ages(conn: Any, asof: date) -> list[dict[str, Any]]:
    """每条 active 方向的底稿龄 · `[{key, path, date, source, td, stale}]`(无底稿 ⇒ date / td 为 None · stale True).

    研判场排席(本脚本 main)与 18:20 运维日报「底稿龄」行共用(DEC-279 ⑧ · 2026-10-11 复审给「重研位名存实亡」一个机器面)。
    """
    from src.calendar.trade_calendar import _CALENDAR_IN_MEMORY, load_calendar_into_memory

    load_calendar_into_memory([asof.year - 1, asof.year])
    cal = set().union(
        *(_CALENDAR_IN_MEMORY.get(y, frozenset()) for y in (asof.year - 1, asof.year))
    )
    imap = index_map(INDEX.read_text(encoding="utf-8")) if INDEX.exists() else {}
    rows = conn.execute(
        "SELECT direction_key, tier, weight FROM active_directions WHERE status = 'active' "
        "ORDER BY weight DESC NULLS LAST"
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        key = str(r["direction_key"])
        folder = key if (KB / key / "chain.md").is_file() else imap.get(key, key)
        path = KB / folder / "chain.md"
        d, src = baseline_date(path)
        td = trading_days_between(d, asof, cal) if d is not None else None
        out.append(
            {
                "key": key,
                "path": path,
                "date": d,
                "source": src,
                "td": td,
                "stale": td is None or td > STALE_TD,
                "full_check": full_check_due(td, d, full_check_days(key), cal),
            }
        )
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--asof", default=None, help="YYYY-MM-DD(默认今天 · 北京)")
    a = ap.parse_args()

    from src.core.time_utils import today_cn
    from src.db.pool import db_session

    asof = date.fromisoformat(a.asof) if a.asof else today_cn()
    with db_session() as conn:
        rows = compute_ages(conn, asof)
    print(
        f"底稿龄 @{asof} · 重研线 > {STALE_TD} 个交易日 · 全项轮转线 ≥ {FULL_CHECK_TD} · active {len(rows)} 条"
    )
    print("| direction_key | 底稿 | 底稿日期(来源) | 距今交易日 | 当晚重研? | 今晚全项?(普通位) |")
    print("|---|---|---|---:|---|---|")
    for r in rows:
        if r["date"] is None:
            print(f"| `{r['key']}` | — | 无底稿 | — | 🔴 是(无底稿)| —(走重研位)|")
            continue
        flag = f"🔴 是(>{STALE_TD} 交易日)" if r["stale"] else "否"
        full = (
            "—(走重研位)"
            if r["stale"]
            else ("是(底稿龄轮转)" if r.get("full_check") else "否(按触发)")
        )
        rel = r["path"].relative_to(_ROOT).as_posix()
        print(
            f"| `{r['key']}` | `{rel}` | {r['date']}({r['source']}) | {r['td']} | {flag} | {full} |"
        )
    print(
        "另三类重研触发(本表看不到 · 由你判):结构事件(新集采 / 毛利率拐点 / 技术代际 / 雷达翻转)· 普通位报「底稿结构结论被动摇」· 被 ICR / 前夜终稿点名「次夜重研位优先」"
    )
    print(
        "普通位「今晚全项 = 否」的链:每晚只核 kill + 四价,底稿另五项按触发做(研判场 spec §2 普通位第三步的触发表 · DEC-330 B7)"
    )
    return 0


def digest_lines(conn: Any, asof: date) -> tuple[list[str], bool]:
    """18:20 运维日报「底稿龄」行 · 返 (行, 是否升紧急).

    重研位按底稿龄**不封顶**轮转 ⇒ 任何方向的底稿超过 2×STALE_TD 个交易日 = 至少一周的开庭夜都没排上 =
    「重研位名存实亡」复发(10-04 后 0 席那次就是没有任何东西会说)⇒ 🔴。无底稿只 ⚠️(当晚应排,首夜看不出没排)。
    """
    rows = compute_ages(conn, asof)
    if not rows:
        return [], False
    over = [r for r in rows if r["td"] is not None and r["td"] > 2 * STALE_TD]
    stale = [r for r in rows if r["td"] is not None and STALE_TD < r["td"] <= 2 * STALE_TD]
    none_ = [r for r in rows if r["date"] is None]
    head = (
        f"📚 **深研底稿龄** @{asof} · active {len(rows)} 条 · 超 {STALE_TD} 交易日 {len(stale) + len(over)}"
        f" · 无底稿 {len(none_)}"
    )
    lines = [head]
    if over:
        lines.append(
            f"　· 🔴 **超 {2 * STALE_TD} 个交易日仍没重研**:"
            + " / ".join(f"{r['key']}({r['td']})" for r in over)
            + " —— 重研位按底稿龄不封顶,超两倍线 = 一周开庭夜都没排上(DEC-279 ⑧ · 查研判场 ckpt 的底稿龄表)"
        )
    if none_:
        lines.append("　· ⚠️ 无底稿:" + " / ".join(r["key"] for r in none_) + "(当晚应排重研位)")
    return lines, bool(over)


if __name__ == "__main__":
    sys.exit(main())
