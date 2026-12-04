"""台账机器面 · 逐条跑 ISSUE 的 `verify:` 判据,自动标「疑似已修」(2026-08-16).

## 它治什么(DESIGN-2026-08-17 问题二)

`SYSTEM_ISSUES_BACKLOG.md` 与 `pending_work` 的差别不在纪律,在**载体的机器面**:

|  | `pending_work` | `SYSTEM_ISSUES_BACKLOG` |
|---|---|---|
| 载体 | PG 表 | 纯 markdown |
| 到期触发 | `due_date` → 进裁决庭必办队列 | **无** |
| **有没有机器会主动碰它** | **有** | **零** |

⇒ ISSUE 状态**只在「发现的那一刻」被写一次,此后没有任何东西会再看它**,
而回写发生在「完成的那一刻」—— 注意力最弱、已经在想下一件事的那一刻。
把一个高频、低注意力的动作交给一个零机器面的载体,**漏是必然的,不是偶然的**。

铁律 40.1 早有硬条款「修完一条 ISSUE 当场改前缀」,而且台账**自己在顶部警告过会复发**,
它仍然复发 ⇒ **加一条纪律解决不了它**。2026-08-16 一天抓到 7 个状态滞后实例。

🔑 元结论:那次「审计」本质上是**在人肉执行一个不存在的 job**。
每次审计都能查出真实情况,恰恰证明**判据是机器可判的** —— 只是没有机器在判。

## 判据语法(写在 ISSUE 正文里的一行)

    - **【verify】**:`sql: SELECT count(*)=0 FROM xxx WHERE ...`
    - **【verify】**:`pytest: tests/unit/test_x.py::test_y`
    - **【verify】**:`absent: <正则> @ <glob>`
    - **【verify】**:`manual`  ← 判据写不出来的判断题,**如实标,不硬凑**

约定:**判据为真 = 问题已消失**。
- `sql` 必须返回单行单列的布尔/数值(真 / 非零 = 已修)
- `pytest` 通过 = 已修
- `absent` 该正则在 glob 命中的文件里**都找不到** = 已修

## 🔴 部分修的 ISSUE 一律写 `manual`

机制上线当天就演示了一次自己的失败模式:`ISSUE-0813F` 的四项修法只做了 ①②,
而判据写成了「跑 ①② 的那个 pytest」⇒ **当场把它报成「疑似已修」**。
**判据只覆盖了已修的那一半 = 判据写窄 = 系统自己把没修好的标成已修。**
⇒ 判据要么覆盖**整条 ISSUE 的结案条件**,要么写 `manual`。宁可判不出,不可判错。

## 🔴 它只报「疑似」,不自动改标题

自动改前缀会制造一种更坏的错误:**判据写窄了 ⇒ 系统自己把没修好的问题标成已修**,
而那之后再也没有人会看它。⇒ 本 job 只产清单,回写仍是人的动作 ——
但人现在看的是「3 条疑似已修」,不是「逐条人肉扫 34 条」。

⚠️ 0-LLM 纯规则(红线 7/8 安全)· DEC-178 台账配套 · 重大变更需用户当场拍板
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import time
from decimal import Decimal
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
BACKLOG = ROOT / "docs" / "SYSTEM_ISSUES_BACKLOG.md"
#: 🗄️ **已结条目存档**(2026-09-07 切档 · DEC-218 §4.5)——
#  活台账只留未结面与约定,220 条已结移到这里(切档当刻 409,157 字符 = 切档前全表的 75.6%)。
#  🔴 **runner 必须两份都读**,否则:
#    ① 「全表 N」的分母一夜之间掉 3/4,而没有任何东西说明为什么;
#    ② **已结回归检测**(`regression` 那一格)会对已结条目**结构上失明** —— 而那一格问的正是
#       「以前修好的东西是不是又坏了」,分母丢了它就恒 0,**读起来像「没有回归」**。
#  ⇒ 切档只改「人打开哪一份」,**不改机器面的分母**。
BACKLOG_CLOSED = ROOT / "docs" / "archive" / "SYSTEM_ISSUES_BACKLOG-closed-2026-09.md"

#: 未结 ISSUE 的标题行(带删除线的是已结,排除)
# 🔴 **2026-08-31 批9 放宽**:首版只认 `^## ISSUE-xxx`,而台账里真实存在另外两种标题形态 ——
#   ① `### ISSUE-xxx`(补充/订正/定案类子条目,常常带着「仍开放」的结论)
#   ② `### 0827B` / `### 0825A` 这种**不带 `ISSUE-` 前缀**的日期键(夜链事故那一批全是它)
#   两类加起来约 50 条,而 runner **一条都看不见** ⇒ 它们的状态**只活在中文标题里**,
#   18:10 体检永远数不到、`manual` 出口规则也管不到它们。
#   🔑 这正是批9 验收判据那句话的最纯形态,而**首版判据自己就是漏掉它们的原因**
#     ——「判据能跑、出数、看起来在工作」不等于它在测你以为的那件事(铁律 38⑤)。
# ⚠️ 放宽只加**可见性**,不改任何判定逻辑:结没结仍然只看 `~~` 前缀。
# 🔴 **2026-10-11 第二次放宽**(全量复审 R6 · 同一个 D6 形状第二批):已结归档里还有两种形态一直看不见 ——
#   ③ 编号外套反引号:「### `ISSUE-0825E` · …」(0825A~G 七条)
#   ④ 不带编号:「## ISSUE · …」/「### ~~ISSUE(复现 …)· …~~」(约 10 条)
#   其中 4 条带 SQL 判据,**从没被跑过一次**;而看不见的标题正文会并进上一条认得的条目(下一条的判据被
#   上一条借用 · 实测 ISSUE-35 借到过一条 `manual`)。不带编号的用标题生成稳定键(`ISSUE·<8 位哈希>`)。
_TITLE_RE = re.compile(
    r"^#{2,3} (?P<struck>~~)?(?:🔴 )?`?"
    r"(?P<key>ISSUE-[0-9A-Za-z]+|0[0-9]{3}[A-Z][0-9A-Za-z-]*|ISSUE(?=\s*[·((]))"
    r"`?(?P<rest>.*)$",
    re.M,
)
#: 判据行 —— 反引号里的内容。
#  ⚠️ `[*\s::]*` 那一段是必须的:台账里写的是 `- **【verify】**:` ——
#  markdown 的**加粗闭合符落在标记词后面**,第一版正则只允许冒号和空格,于是 5 条判据
#  全部播进去了却一条都没被认出来(`with_verify=0`),而 job 照样返「成功」。
#  这类「解析器静默失配」正是本项目最难发现的一族:**没有报错,只有零结果**。
_VERIFY_RE = re.compile(r"【verify】[*\s:\uff1a]*`(?P<expr>[^`]+)`")
#: 🔴 **manual 出口行**(AUDIT-2026-08-31 批8/批9 立的新约定)——
#  `verify: manual` 的条目 18:10 跑不到,再叠上「攒够一起修」这个没有触发条件的约定,
#  凑成一类**永不到期的欠账**:`ISSUE-0823X` / `ISSUE-0823A` 2026-08-23 登记、8 个交易日未修,
#  而 08-31 又把同一件事**重新发现了一遍**。而恰恰是这类(写不出判据的 = 设计缺陷类)影响最大。
#  ⇒ 约定改成:标 `manual` 就**必须**同时写一行「谁在什么时候把它端上桌」。
#  本正则就是那条约定的机器面 —— 没有它,新约定和旧约定一样只是一句话。
_MANUAL_EXIT_RE = re.compile(r"【manual 出口】")

#: 单条判据的执行上限(秒)· 超时按「判不出」处理,不当已修
_TIMEOUT_SEC = 25


def parse_backlog(text: str) -> list[dict[str, Any]]:
    """→ [{key, resolved, verify}] · 逐条 ISSUE(含已结的,便于统计).

    只按标题前缀判结没结 —— 台账顶部四条元教训的第 1 条:
    「判断某条结没结,只看标题前缀 `~~删除线~~`,不要通读正文自行判断」。
    """
    hits = list(_TITLE_RE.finditer(text))
    out: list[dict[str, Any]] = []
    for i, m in enumerate(hits):
        body = text[m.end() : (hits[i + 1].start() if i + 1 < len(hits) else len(text))]
        v = _VERIFY_RE.search(body)
        key = m.group("key")
        if key == "ISSUE":  # 不带编号的标题(形态 ④)⇒ 按标题文字生成稳定键
            key = "ISSUE·" + hashlib.sha1(m.group("rest").strip().encode("utf-8")).hexdigest()[:8]
        out.append(
            {
                "key": key,
                "resolved": bool(m.group("struck")),
                "verify": v.group("expr").strip() if v else None,
                "manual_exit": bool(_MANUAL_EXIT_RE.search(body)),
                "title": m.group("rest").strip()[:90],
            }
        )
    return out


#: 恒真判据的字面形态 —— 它们会让系统把没修的问题标成「已修」,**比没有判据更坏**
_TRIVIAL_SQL = re.compile(r"^\s*select\s+(true|1)\s*;?\s*$", re.I)


def _run_sql(sql: str) -> tuple[bool | None, str]:
    # 🔴 拒绝恒真判据(2026-08-16 播种时当场犯的错):`SELECT true` 被当占位符写进台账,
    #   系统立刻把一条没修的 ISSUE 报成「疑似已修」。判据写窄 ⇒ 假已修 ⇒ 从此再没人看它,
    #   **这是本机制唯一能造成净损害的失败模式**,所以在入口拦掉而不是靠写的人自觉。
    if _TRIVIAL_SQL.match(sql):
        return None, "拒绝恒真判据(SELECT true/1)—— 占位符不是判据,请写 manual"
    try:
        with db_session() as conn, conn.execute(sql) as cur:  # noqa: S608 · 判据由本仓文档提供
            row = cur.fetchone()
    except Exception as e:  # noqa: BLE001 · 一条判据写错不该毁掉整轮
        return None, f"SQL 失败 {type(e).__name__}: {e!s:.100}"
    if not row:
        return None, "SQL 无返回行"
    # 🔴 2026-08-19 补:`_TRIVIAL_SQL` 只认最朴素的 `SELECT true/1`,而实盘上真正在骗人的
    #   是**另外三种形态** —— 同一天在 `0818E/F/G` 三条上同时发作,三条全被报成「疑似已修」:
    #   ① **方向写反**:`SELECT count(*) FROM … WHERE <问题正在发生>`(缺 `=0`)
    #      ⇒ 问题越严重、count 越大、越判「已修」;
    #   ② **多列返回**:`SELECT a,b,count(*) … GROUP BY … HAVING count(*)>1`
    #      ⇒ 只有首列被读,而首列是 uuid ⇒ 有重复行就 True;
    #   ③ **裸 SELECT 占位**:`SELECT trigger_id,… WHERE trigger_id=1388`
    #      ⇒ `bool(1388)` 恒 True,那一行永远都在。
    #   ①②③ 的共同点:**它们都不是「判据」,是「查询」** —— 写的人心里想的是「我去看一眼」,
    #   而机制要的是「一个能为假的命题」。②③ 可在此处机械拦掉(类型与列数),
    #   ① 拦不住(`count(*)` 与 `count(*)=0` 类型相同)⇒ 只能靠写判据时问一句
    #   **「这条式子在问题存在时会不会返真?」**,该问句已写进本模块顶部的判据语法节。
    d = dict(row)
    if len(d) != 1:
        return None, (
            f"判据必须返回**单行单列**,实收 {len(d)} 列 {list(d)[:4]} —— "
            "多列时只有首列被读,极易把「问题正在发生」读成「已修」"
        )
    val = next(iter(d.values()))
    if val is None:
        return None, "SQL 返回 NULL"
    if not isinstance(val, bool | int | float | Decimal):
        return None, (
            f"判据首列必须是布尔/数值,实收 {type(val).__name__}({val!s:.40}) —— "
            "非数值一律 bool() 为真 = 恒「已修」"
        )
    return bool(val), f"={val}"


#: 测试库与迁移头不一致 ⇒ `pytest:` 判据的说明以它开头(`run_issue_verify` 按它分格 · 日报按它点名补迁命令)
TEST_DB_STALE_NOTE = "测试库落后 · 不可判"
#: 一轮体检内只核一次测试库版本(`run_issue_verify` 开头清空)
_TEST_DB_STATE: dict[str, Any] | None = None


def remigrate_command(root: Path, db_name: str) -> str:
    """主检出测试库的补迁命令(与 `scripts/test_db_admin.py::run_alembic_upgrade` 同一组环境变量 · 人或开发会话手跑).

    主检出的 `china_invest_test` 照旧**不自动迁**(DEC-335 G)—— 这里只把命令印出来交日报。
    """
    env = (
        f"CHINA_INVEST_DB_NAME={db_name} PG_DB={db_name} "
        f"CHINA_INVEST_TEST_DB_NAME={db_name} CHINA_INVEST_PYTEST_RUN=1"
    )
    return f"cd {root.as_posix()} && {env} uv run python -m alembic upgrade head"


def check_test_db(
    root: Path | None = None,
    *,
    connect: Any = None,
    head_of: Any = None,
) -> dict[str, Any]:
    """`pytest:` 判据要连的测试库 vs 本检出的迁移头(只读 · 台账 M101 · 2026-12-03).

    🔴 为什么:主检出测试库按 DEC-335 G 不自动迁,而 18:10 的 `pytest:` 判据就跑在它上面 ——
      测试库停在 0338(头 0354)时缺 0346 之后的列 ⇒ 用例 `UndefinedColumn` ⇒ 判据为假 ⇒ 日报天天报
      「疑似回归 ISSUE-0817K」,其实不是代码回归(台账 #1389 / #1423 / #1437 / #1440 同源)。
    返回 `stale`:True = 库版本 ≠ 迁移头(该检出的 `pytest:` 判据一律判「不可判」);False = 一致或是工作树库
    (conftest 开场自动补迁);None = 核不了(连不上 / 读不到头)⇒ 照常跑,由用例自己说话。
    """
    from src.db import db_safety as dbs

    root = root or ROOT
    name = dbs.derive_test_db_name(root)
    out: dict[str, Any] = {"db": name, "at": None, "head": None, "stale": None, "command": None}
    if name != dbs.TEST_DB_BASE_NAME:
        out["stale"] = False
        out["note"] = "工作树测试库 · conftest 开场自动补迁"
        return out
    try:
        from scripts import test_db_admin as tda
    except Exception as e:  # noqa: BLE001 · 工具缺位 ⇒ 核不了,照常跑(用例自己会说话)
        out["note"] = f"核不了:test_db_admin 读不到 {type(e).__name__}"
        logger.warning(f"issue_verify · 测试库版本{out['note']}(pytest 判据照常跑)")
        return out
    head = (head_of or tda.local_head)(root)
    connect = connect or tda.default_connect
    try:
        conn = connect(name)
        try:
            at = tda.db_revision(conn)
        finally:
            conn.close()
    except Exception as e:  # noqa: BLE001 · 连不上 ⇒ 核不了,照常跑
        out["note"] = f"核不了:连 {name} 失败 {type(e).__name__}: {e!s:.80}"
        logger.warning(f"issue_verify · 测试库版本{out['note']}(pytest 判据照常跑)")
        return out
    out["at"], out["head"] = at, head
    if head is None:
        out["note"] = "核不了:本检出迁移头读不出(图上不止一个头?)"
        return out
    out["stale"] = at != head
    if out["stale"]:
        out["command"] = remigrate_command(root, name)
    return out


def _test_db_state() -> dict[str, Any]:
    global _TEST_DB_STATE
    if _TEST_DB_STATE is None:
        _TEST_DB_STATE = check_test_db()
    return _TEST_DB_STATE


def _last_test_db_state() -> dict[str, Any] | None:
    """本轮核过的测试库状态(没跑过任何 `pytest:` 判据 ⇒ None)."""
    return dict(_TEST_DB_STATE) if _TEST_DB_STATE is not None else None


def _run_pytest(nodeid: str) -> tuple[bool | None, str]:
    # 🔴 台账 M101(2026-12-03):测试库版本 ≠ 迁移头 ⇒ 用例跑出来的红是「库旧」不是「代码回归」⇒ 判「不可判」,不跑
    st = _test_db_state()
    if st.get("stale"):
        return None, (
            f"{TEST_DB_STALE_NOTE}:{st['db']} 在 {st.get('at') or '无版本'} · 迁移头 {st.get('head')}"
        )
    try:
        r = subprocess.run(  # noqa: S603
            # 2026-10-29(AUDIT A1 · W-A):全局覆盖率门槛已撤出 pytest 默认参数 ⇒ 不再需要 `--no-cov` 绕开
            ["uv", "run", "pytest", nodeid, "-q", "-p", "no:cacheprovider"],
            cwd=ROOT,
            capture_output=True,
            timeout=_TIMEOUT_SEC * 6,
            text=True,
            # 🔴 2026-08-18 · **显式 UTF-8 解码,不吃系统 locale**。
            # `text=True` 默认按 locale 解码,本机是 **GBK** ——
            # 一旦子进程按 UTF-8 输出(例如父进程设了 `PYTHONIOENCODING=utf-8`,
            # 而本项目输出大量中文),解码就会炸或乱码 ⇒ **下面那段互斥锁标记匹配失效**
            # ⇒ 并发假失败被误判成 `False` ⇒ 报出一批**假的「疑似回归」**。
            # 而「疑似回归」是这套机制里最高优先级的告警,假的会烧掉一整轮。
            # ⚠️ `errors="replace"`:宁可个别字符变 �,也不能让整条判据因解码异常而判假。
            encoding="utf-8",
            errors="replace",
        )
    except Exception as e:  # noqa: BLE001
        return None, f"pytest 起不来 {type(e).__name__}: {e!s:.80}"
    if r.returncode == 0:
        return True, "passed"
    blob = f"{r.stdout or ''}\n{r.stderr or ''}"
    for marker in ("正持有测试库互斥锁", "pytest 会话", "_pytest.outcomes.Exit"):
        if marker in blob:
            return None, "判不出:另一个 pytest 会话持锁(并发假失败 · ISSUE-0816D)"
    return False, "failed"


def _run_absent(expr: str) -> tuple[bool | None, str]:
    r"""`<正则> @ <glob>` —— 该正则在命中的文件里都找不到 = 已修.

    🔴 **`re.M` 是必须的(2026-09-07 补 · 本函数自己的恒真盲区)**:
    本函数对**整份文本**做一次 `search`。不开 MULTILINE 时,`^` 只匹配文件第一个字符前、
    `$` 只匹配文件末尾 ⇒ **任何写成 `^…` / `…$` 的 absent 判据结构上永远不匹配 ⇒ 恒真 ⇒ 恒「已修」**。
    而 `_BROKEN_CRITERION` 那套字面量黑名单**抓不到它**(判据字符串本身长得完全正常)。
    实证:`ISSUE-0904A` 的判据 `^\s+"…\.py",$ @ tests/unit/test_frozen_date_convention.py`
    在那个文件里明明有 14 处命中,却返「1 个文件均未命中」⇒ 条目被报成疑似已修。
    🔑 **这是「恒真判据」的第四种形态** —— 前三种(方向写反 / 多列返回 / 裸 SELECT 占位)
    都在 `_run_sql` 那一侧,而这一种住在**正则的行锚**上。
    """
    if "@" not in expr:
        return None, "absent 判据缺 `@ <glob>`"
    pat_s, glob_s = expr.rsplit("@", 1)
    try:
        pat = re.compile(pat_s.strip(), re.M)
    except re.error as e:
        return None, f"正则不合法:{e}"
    files = list(ROOT.glob(glob_s.strip()))
    if not files:
        return None, f"glob 没命中任何文件:{glob_s.strip()}"
    for f in files:
        try:
            if pat.search(f.read_text(encoding="utf-8", errors="replace")):
                return False, f"仍命中 {f.relative_to(ROOT)}"
        except OSError:
            continue
    return True, f"{len(files)} 个文件均未命中"


def _run_present(expr: str) -> tuple[bool | None, str]:
    """`<正则> @ <glob>` —— 该正则**至少在一个**命中文件里找得到 = 真(`absent:` 的对偶).

    🔴 **补它的理由是一个被迫写 `manual` 的真实边**(2026-08-18):
    `weekly_review月末档→competence_circle` 的 verify 只能写 `manual`,原注释写着
    「`fresh:` 只看 mtime,而 **mtime 会被 git checkout 重置**」—— 这个反对意见是对的,
    但结论下早了:**内容判据不受 mtime 影响**。
    `evolution.md` 这类「文件一直在、断的是有没有新增内容」的边,
    存在性答不了(恒真)、新鲜度不可信(mtime 会漂),**只有内容能答**。

    ⚠️ 与 `absent:` 的语义严格对偶,好让两者可以互相验:
    `absent:` = 所有命中文件都找不到 → 真;`present:` = 任一命中文件找得到 → 真。
    ⚠️ glob 空 → 返 `None`(判不出)**而不是 False** —— 「没有文件可查」与「查了没有」
    是两件事,混起来会把一次采集缺口报成内容缺失(缺失语义不许混)。
    """
    if "@" not in expr:
        return None, "present 判据缺 `@ <glob>`"
    pat_s, glob_s = expr.rsplit("@", 1)
    try:
        pat = re.compile(pat_s.strip())
    except re.error as e:
        return None, f"正则不合法:{e}"
    files = [p for p in ROOT.glob(glob_s.strip()) if p.is_file()]
    if not files:
        return None, f"glob 没命中任何文件:{glob_s.strip()}"
    for f in files:
        try:
            if pat.search(f.read_text(encoding="utf-8", errors="replace")):
                return True, f"命中 {f.relative_to(ROOT)}"
        except OSError:
            continue
    return False, f"{len(files)} 个文件均未命中 {pat_s.strip()!r}"


def _run_exists(glob_s: str) -> tuple[bool | None, str]:
    """`<glob>` —— 至少有一个文件命中 = 真(2026-08-17 R13 加 · 文件/KB 载体的边要用)."""
    files = [p for p in ROOT.glob(glob_s.strip()) if p.is_file()]
    return (bool(files), f"{len(files)} 个文件命中 {glob_s.strip()}")


def _run_fresh(expr: str) -> tuple[bool | None, str]:
    """`<glob> @ <天数>` —— 命中文件里**最新的那个**在 N 天内 = 真(R13 加).

    🔴 这是「读到旧的不会报错」那族边唯一能机器判的东西:
    存在性答不了新鲜度,而 `chain.md` 那条边**存在性一直是真的**,断的是新鲜度。
    """
    if "@" not in expr:
        return None, "fresh 判据缺 `@ <天数>`"
    glob_s, _, days_s = expr.rpartition("@")
    try:
        days = float(days_s.strip())
    except ValueError:
        return None, f"fresh 天数不合法:{days_s.strip()!r}"
    files = [p for p in ROOT.glob(glob_s.strip()) if p.is_file()]
    if not files:
        return False, f"glob 没命中任何文件:{glob_s.strip()}"
    newest = max(files, key=lambda p: p.stat().st_mtime)
    age = (time.time() - newest.stat().st_mtime) / 86400
    return (age <= days, f"最新 {newest.name} 距今 {age:.1f} 天(门 {days:g})")


def run_one(expr: str) -> tuple[bool | None, str]:
    """跑一条判据 → (已修?, 说明)· None = 判不出(**不当已修**)."""
    kind, _, payload = expr.partition(":")
    kind, payload = kind.strip().lower(), payload.strip()
    if kind == "manual":
        return None, "判断题 · 无机器判据(如实标,不硬凑)"
    if not payload:
        return None, f"判据 {kind!r} 缺内容"
    if kind == "sql":
        return _run_sql(payload)
    if kind == "pytest":
        return _run_pytest(payload)
    if kind == "absent":
        return _run_absent(payload)
    if kind == "present":
        return _run_present(payload)
    if kind == "exists":
        return _run_exists(payload)
    if kind == "fresh":
        return _run_fresh(payload)
    return None, (f"未知判据类型 {kind!r}(支持 sql/pytest/absent/present/exists/fresh/manual)")


#: 「`SELECT count(*)=0 FROM …`」形判据 —— 判假时能机械改写成「取命中行」(台账 #1123 · 2026-11-11)
_COUNT_ZERO_RE = re.compile(
    r"^\s*select\s+count\(\s*\*\s*\)\s*=\s*0\s+from\s+(?P<rest>.+?)\s*;?\s*$", re.I | re.S
)
#: 判假时最多印几行命中
HIT_ROWS_MAX = 5


def _row_text(row: dict[str, Any], width: int = 220) -> str:
    """一行命中 → 一串 `列=值`(空值不印 · 截到 width 字)."""
    parts = [f"{k}={v}" for k, v in row.items() if v is not None and v != ""]
    return " · ".join(parts)[:width]


def sql_hit_rows(sql: str, limit: int = HIT_ROWS_MAX) -> list[str] | None:
    """`SELECT count(*)=0 FROM <其余>` 判据为假时把命中行取出来(只读 · 最多 limit 行)· 不是这个形 ⇒ None.

    🔴 为什么(台账 #1123):ISSUE-0819E2 11-05 判假 ⇒ 日报报疑似回归,11-06 转绿;`trigger_ledger` 没有状态历史、
    日志只印 ISSUE 号 ⇒ 「11-05 是哪条腿」事后查不清。判假当时把命中行印出来,下一次就不用猜。
    取不成(带 GROUP BY 等改写不了的形 / SQL 报错)⇒ 一行说明,不抛。
    """
    m = _COUNT_ZERO_RE.match(sql or "")
    if not m:
        return None
    q = f"SELECT * FROM {m['rest']} LIMIT {int(limit)}"
    try:
        with db_session() as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            rows = conn.execute(q).fetchall()  # noqa: S608 · 判据由本仓文档提供(与 `_run_sql` 同源)
    except Exception as e:  # noqa: BLE001 · 只是诊断,取不成不毁整轮
        return [f"(命中行没取成 · {type(e).__name__}: {e!s:.80})"]
    return [_row_text(dict(r)) for r in rows]


def check_resolved_regressions(
    items: list[dict[str, Any]], stale_out: list[str] | None = None
) -> list[dict[str, Any]]:
    """🔴 已结条目的判据也要跑 —— 判据为假 = **疑似回归**(2026-08-17 补).

    ## 为什么这是本机制原来最大的洞

    首版只扫未结条目。而「判据为真 = 问题已消失」这个约定是**双向**的:
    判据一旦转假,要么问题回来了,要么判据本身写错了 —— **两种都必须有人知道**。
    只扫未结 ⇒ **一条已修的 ISSUE 回归了,机制永远不会发现**,
    而它恰恰是最危险的那种:标题上划着线,谁也不会再去看它。

    ## 实证(就是本次补做时抓到的)

    `ISSUE-42` 已结,判据却是假 —— 真因不是回归,是**判据窗口写错**:
    修复 2026-08-16 落地,而判据写 `now() - interval '30 days'`,
    30 天回看窗**必然包含修复前的行**(真核 10 行、最新 08-12,全是 pre-fix)
    ⇒ 它会一直假到 ≈09-11,**而没有任何东西在看**。已同批订正为锚在修复日。
    ⇒ 无论是回归还是判据写错,**都该报出来**,所以本函数不区分二者,只说「疑似回归,去看一眼」。

    ⚠️ 只报 `False`,不报 `None` —— 已结条目判不出(SQL 坏了/glob 空)是另一回事,
    那由未结侧的 `broken_criterion` 格覆盖;在这里报会把已结区变成噪声源。
    测试库落后判「不可判」的那几条另由 `stale_out` 收(台账 M101 · 日报点名补迁命令)。
    """
    out: list[dict[str, Any]] = []
    for it in items:
        if not it["resolved"] or not it["verify"]:
            continue
        expr = str(it["verify"])
        if expr.strip().lower() == "manual":
            continue
        ok, note = run_one(expr)
        if ok is None and stale_out is not None and str(note).startswith(TEST_DB_STALE_NOTE):
            stale_out.append(str(it["key"]))
            continue
        if ok is False:
            reg: dict[str, Any] = {"key": it["key"], "title": it["title"], "note": note}
            kind, _, payload = expr.partition(":")
            hits = sql_hit_rows(payload.strip()) if kind.strip().lower() == "sql" else None
            if hits is not None:
                reg["hits"] = hits
                logger.warning(
                    f"issue_verify · {it['key']} 判据为假 ⇒ 疑似回归 · 命中 {len(hits)} 行(最多 {HIT_ROWS_MAX}):"
                    + " | ".join(hits)
                )
            out.append(reg)
    return out


def run_issue_verify() -> dict[str, Any]:
    """扫台账 → 跑未结条目的判据 → 返「疑似已修」清单 + 覆盖率 + **已结回归**清单."""
    if not BACKLOG.exists():
        return {"error": "backlog_missing", "path": str(BACKLOG)}
    # 🗄️ 两份都读(2026-09-07 切档 · 见 `BACKLOG_CLOSED` 上方注释):活台账 = 未结面,归档件 = 已结面。
    items = parse_backlog(BACKLOG.read_text(encoding="utf-8"))
    if BACKLOG_CLOSED.exists():
        # 🔴 2026-10-11(复审 R6):两份**分开解析**,归档条目一律按已结 —— 归档件头部写明「这里的条目全部已结」,
        #   而 0825A~G 等少数条目外迁时没划线;拼成一份解析还会让活台账最后一条吞掉归档件的前言。
        closed = parse_backlog(BACKLOG_CLOSED.read_text(encoding="utf-8"))
        for it in closed:
            it["resolved"] = True
        items += closed
    open_items = [i for i in items if not i["resolved"]]
    # 台账 M101:每轮重核一次测试库版本(上一轮的缓存不沿用 · 补迁后当轮就恢复照常跑)
    global _TEST_DB_STATE
    _TEST_DB_STATE = None
    stale_keys: list[str] = []

    suspected: list[dict[str, str]] = []
    still_open = 0
    # 🔴 「判不出」必须拆成两个数(2026-08-17 审计)——
    #   `no_criterion`:根本没人写判据 ⇒ 该去补一行 `【verify】`(可做,而且很便宜)
    #   `manual`      :写了、如实标为判断题 ⇒ 只能人判(不可做)
    #   首版合并成一个 `undecidable=21`,于是「21 条判不出」看起来像能力边界,
    #   实际是 20 条没人写 + 1 条真判断题。**两者该干的事完全相反,合成一个数就都不会干。**
    #   分母比比例重要(铁律 39.2):22 条未结里能机器判的还有 20 条空间,而卡上看不出来。
    no_criterion = 0
    manual_n = 0
    undecidable_other = 0
    # 🔴 2026-08-31(三大元文件全审 · 批3):`broken_criterion` 此前**只报数不报是哪一条** ——
    #    「判据本身坏了 1」这个读数**行动不了**:你不知道去修哪一条,于是它每天报一次、
    #    每天没人动,两周后变成背景噪声(DEC-196 抓到的「常态红」死法)。
    #    `manual_no_exit` 早就报 key 了,这一格漏了同样的东西 = 同一个检查器内部的分母不齐。
    broken_keys: list[dict[str, str]] = []
    for it in open_items:
        if not it["verify"]:
            no_criterion += 1
            continue
        expr = str(it["verify"])
        if expr.strip().lower() == "manual":
            manual_n += 1
            continue
        ok, note = run_one(expr)
        if ok is True:
            suspected.append({"key": it["key"], "title": it["title"], "note": note})
        elif ok is False:
            still_open += 1
        elif str(note).startswith(TEST_DB_STALE_NOTE):
            # 台账 M101:测试库落后 ⇒ 不可判 · 不算「判据坏了」(判据没错 · 是库旧)· 日报点名补迁命令
            stale_keys.append(str(it["key"]))
        else:
            # 判据写了、类型也对,但跑不出布尔(SQL 报错 / 超时 / 未知类型)——
            # 这既不是「没人写」也不是「真判断题」,是**判据本身坏了**,单独一格。
            undecidable_other += 1
            broken_keys.append(
                {
                    "key": str(it["key"]),
                    "title": str(it["title"])[:80],
                    "expr": expr[:160],
                    "note": str(note)[:160],
                }
            )

    regressions = check_resolved_regressions(items, stale_keys)
    manual_no_exit: list[str] = sorted(
        str(i["key"])
        for i in open_items
        if str(i["verify"] or "").strip().lower() == "manual" and not i.get("manual_exit")
    )
    res: dict[str, Any] = {
        "total": len(items),
        "resolved": sum(1 for i in items if i["resolved"]),
        "open": len(open_items),
        "with_verify": sum(1 for i in open_items if i["verify"]),
        "suspected_fixed": suspected,
        "still_open": still_open,
        # 兼容旧读方:总数口径不变,只是同时给出拆分
        "undecidable": no_criterion + manual_n + undecidable_other + len(stale_keys),
        "no_criterion": no_criterion,
        "manual": manual_n,
        "broken_criterion": undecidable_other,
        # 🔴 报出**是哪一条**,否则这个数行动不了(见上方注释)
        "broken_criterion_items": broken_keys,
        # 🔴 批9 · manual 但**没写出口**的条目 = 新约定下的欠账形态(旧约定下它们不可见)
        "manual_no_exit": manual_no_exit,
        # 🔴 已结条目判据转假 = 疑似回归(或判据写错)· 两种都要人看
        "regressions": regressions,
        "resolved_with_verify": sum(1 for i in items if i["resolved"] and i["verify"]),
        # 🔴 台账 M101:测试库版本 ≠ 迁移头 ⇒ 这几条 `pytest:` 判据(未结 + 已结)判「不可判」· 日报印补迁命令
        "test_db": _last_test_db_state(),
        "test_db_stale_items": stale_keys,
    }
    if stale_keys:
        logger.warning(
            f"issue_verify · {len(stale_keys)} 条 pytest 判据{TEST_DB_STALE_NOTE}"
            f"(测试库版本 ≠ 迁移头 · 补迁:{(res['test_db'] or {}).get('command')})"
        )
    if suspected:
        logger.warning(
            f"issue_verify · **{len(suspected)} 条判据已满足 ⇒ 疑似已修**(需人回写前缀):"
            + "、".join(s["key"] for s in suspected)
        )
    if manual_no_exit:
        logger.warning(
            f"issue_verify · **{len(manual_no_exit)} 条 `verify: manual` 没写"
            "【manual 出口】**(谁在什么时候把它端上桌)⇒ 它们**没有任何机制推动上桌**,"
            "正是 `ISSUE-0823X`/`0823A` 躺 8 个交易日的那条路:"
            + "、".join(manual_no_exit[:12])
            + ("…" if len(manual_no_exit) > 12 else "")
        )
    if regressions:
        logger.error(
            f"issue_verify · 🔴 **{len(regressions)} 条已结 ISSUE 的判据现在为假 ⇒ 疑似回归**"
            f"(或判据写错 —— 两种都要看):" + "、".join(r["key"] for r in regressions)
        )
    logger.info(
        f"issue_verify · 全表 {res['total']} · 未结 {res['open']} · "
        f"带判据 {res['with_verify']} · 疑似已修 {len(suspected)} · "
        f"仍未修 {still_open} · **没写判据 {no_criterion}**(可补)· "
        f"如实标 manual {manual_n}(其中**无出口 {len(manual_no_exit)}**)· "
        f"判据本身坏了 {undecidable_other} · "
        f"已结回带判据 {res['resolved_with_verify']} · **疑似回归 {len(regressions)}**"
    )
    return res


@scheduled_job(
    trigger="cron",
    operation="issue_verify",
    trading_day_only=False,  # 欠账不挑交易日(与 ops_digest 同精神)
    hour=18,
    minute=10,
)
def job_issue_verify() -> dict[str, Any]:
    """每日 18:10 · 台账判据体检 —— 刻意排在 18:20 运维日报**之前**,让它当天就能被日报读到。"""
    res = run_issue_verify()
    save_result(res)
    return res


#: 🔴 2026-11-02:18:20 日报原来原地重跑一遍(当天 203 s · 占日报 618 s 的三分之一)⇒ 18:10 这班跑完落一份,日报读当天那份
RESULT_FILE = "issue_verify_result.json"


def _result_path() -> Path:
    from src.feishu.alerts import _state_dir

    return _state_dir() / RESULT_FILE


def save_result(res: dict[str, Any]) -> None:
    """18:10 结果落盘(先写临时文件再替换 · 失败只 warning,日报会退回重跑)."""
    import json

    from src.core.time_utils import now_cn

    try:
        p = _result_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {"at": now_cn().isoformat(), "result": res}, ensure_ascii=False, default=str
            ),
            encoding="utf-8",
        )
        tmp.replace(p)
    except OSError as e:
        logger.warning(f"issue_verify · 结果落盘失败(日报会重跑)· {e}")


def load_today_result(today: Any) -> dict[str, Any] | None:
    """当天 18:10 那份结果 · 不是今天的 / 读不到 ⇒ None(调用方重跑)."""
    import json
    from datetime import datetime

    try:
        raw = json.loads(_result_path().read_text(encoding="utf-8"))
        at = datetime.fromisoformat(str(raw.get("at")))
        res = raw.get("result")
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    return res if isinstance(res, dict) and at.date() == today else None


__all__ = [
    "BACKLOG",
    "BACKLOG_CLOSED",
    "job_issue_verify",
    "load_today_result",
    "save_result",
    "parse_backlog",
    "run_issue_verify",
    "run_one",
]
