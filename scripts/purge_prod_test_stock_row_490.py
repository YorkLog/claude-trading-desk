"""一次性:清掉生产 `stocks` 里的测试行 `999901 / TEST_V4`(`pending_work #490`)。

## 它污染的是什么

`999901` 是在市口径(`delist_date IS NULL`)下**唯一**一条 `list_date IS NULL` 的行,
任何按「全市场在市票数」算覆盖率 / 分母的读数都多算一只(5,577 ⇒ 真值 5,576)。
它还每天被 `redflag_daily._universe()` 扫进去,当天产 14 条旗行(现存 146 行)。

## 删之前查过的三件(台账点名「删前必须先 grep」)

1. **grep 全仓**:两处引用 —— `tests/integration/test_p01_arm_isomorphic_e2e.py`
   (`_CODE_OBS = "999901"`)与 `tests/integration/test_outcome_review_f12_pg.py`
   (`name='TEST_V4'`,但它的码是 `999932`)。**两处都自己 `INSERT ... ON CONFLICT DO NOTHING`**,
   没有任何一处依赖生产已存在这一行;而 pytest 被 `conftest.pytest_configure` 强制钉在
   `china_invest_test`,根本碰不到生产库。⇒ **不是夹具,是历史误写**。
2. **外键**:`stocks` 的子表只有 `daily_quotes` / `actions` / `decisions`,
   三张对 `999901` 各 **0 行** ⇒ 删除不会级联失败,也不会造孤儿。
3. **非外键引用**:`redflag_daily` **146 行**(无 FK)⇒ 同批删,否则留下孤儿旗行。

## 复发防线

预防那半边已经有了(`conftest` 钉测试库 + `db_safety.guard_not_prod_during_pytest`);
**缺的是检测** ⇒ 同批建 `ops_digest.read_universe_hygiene()`
(A 股真实代码永远不以 `99` 开头 ⇒ 「生产 `stocks` 有 `99%` 行」是个可判的机器面)。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.db.pool import db_session  # noqa: E402

TEST_CODE = "999901"


def main() -> int:
    with db_session() as conn:
        _r = conn.execute("SELECT count(*) n FROM stocks WHERE delist_date IS NULL").fetchone()
        before = int(_r["n"]) if _r else 0
        rf = conn.execute("DELETE FROM redflag_daily WHERE code = %s", (TEST_CODE,)).rowcount
        st = conn.execute("DELETE FROM stocks WHERE code = %s", (TEST_CODE,)).rowcount
        _r2 = conn.execute("SELECT count(*) n FROM stocks WHERE delist_date IS NULL").fetchone()
        after = int(_r2["n"]) if _r2 else 0
        _r3 = conn.execute("SELECT count(*) n FROM stocks WHERE code LIKE '99%%'").fetchone()
        left = int(_r3["n"]) if _r3 else 0
    print(f"redflag_daily 删 {rf} 行 · stocks 删 {st} 行")
    print(f"在市票数 {before} → {after}(应 -1)")
    print(f"stocks 里剩余 99* 形状行:{left}(应为 0)")
    return 0 if (after == before - 1 and left == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
