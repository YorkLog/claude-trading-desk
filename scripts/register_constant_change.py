#!/usr/bin/env python
"""改一个判据的参数 ⇒ 在 `constant_registry` 落变更日志(判据五件 ⑤ · DEC-259 · 2026-10-02)

## 用法(改完代码里的常量之后,同一个提交里跑)

    uv run python scripts/register_constant_change.py --key ignition.D2_PRE5_MAX --trigger "09-23 全市场首板结构分位 p90=+13 · 旧值 +15 把 18% 的合规票判出窗"
    uv run python scripts/register_constant_change.py --key ... --trigger ... --prev "15" --on 2026-10-02   # 机器还没扫到时手动给旧值与日期
    uv run python scripts/register_constant_change.py --list-missing                                        # 列「改了参没写触发读数」的行(18:20 日报同一把尺)

## 分工

- `constants_job`(17:50)对比**代码真值**与 `current_value`,发现变化 ⇒ 自动写 `prev_value` / `last_changed_on` 并把 `current_value` 更新成真值;
  **它写不了 `change_trigger`**(为什么改只有人知道)。
- 本脚本写 `change_trigger`(≥10 字 · 带数字);`--prev` / `--on` 只在机器还没扫到时补;不改 `current_value`(那是代码的事)。
- 两边都没写 ⇒ 日报 🔴「改参无变更日志」—— 这是设计:改参不留痕的代价要立刻看见(铁律 43.2 换载体不加纪律)。

只写 `constant_registry`;不碰代码,不碰其他表。
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.db.pool import db_session  # noqa: E402 · 仓库根引导之后才能 import

MIN_TRIGGER_CHARS = 10


def list_missing() -> list[dict]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT const_key, current_value, prev_value, last_changed_on FROM constant_registry "
            "WHERE last_changed_on IS NOT NULL AND (change_trigger IS NULL OR change_trigger = '') "
            "ORDER BY last_changed_on DESC, const_key"
        ).fetchall()
    return [dict(r) for r in rows]


def _default_change_day(row: dict) -> date:
    """没给 `--on` 时的改参日 · 纯函数(只读源码).

    机器已经扫到这次改动(上次渲染的真值 = 现在源码真值 ∧ 它记过改参日)⇒ 用机器记的那天;
    否则(机器还没跑 / 渲染不出)= **北京今天**。🔴 2026-10-11(全量复审 R10)前是「行上已有的改参日 or 本机日期」:
    已有的那个日期是**上一次**改参的,本机日期是本地(北京 21:00 后已是次日)——两样都会让 17:50
    机器面把这次登记当成别的事件、清掉触发读数。
    """
    from src.core.time_utils import today_cn
    from src.fetch.constants_job import detect_change, live_value_text, read_live_value

    ok, v = read_live_value(str(row.get("module") or ""))
    if ok and row.get("last_changed_on") is not None:
        live = live_value_text(v)
        if row.get("code_value") is not None and not detect_change(row["code_value"], live):
            return row["last_changed_on"]
    return today_cn()


def register(key: str, trigger: str, prev: str | None, on: date | None) -> int:
    if len(trigger.strip()) < MIN_TRIGGER_CHARS:
        print(
            f"[FAIL] --trigger 至少 {MIN_TRIGGER_CHARS} 字,要写出触发改参的读数(带数字),不是「调一下」"
        )
        return 2
    with db_session() as conn:
        row = conn.execute(
            "SELECT const_key, module, code_value, current_value, prev_value, last_changed_on, change_trigger "
            "FROM constant_registry WHERE const_key = %s",
            (key,),
        ).fetchone()
        if row is None:
            print(f"[FAIL] 注册表没有 {key!r}(先在迁移里登记这条常量 · 判据五件 ①~④)")
            return 1
        prev_v = prev if prev is not None else row["prev_value"]
        on_v = on if on is not None else _default_change_day(row)
        cur = conn.execute(
            "UPDATE constant_registry SET change_trigger = %s, prev_value = COALESCE(%s, prev_value), "
            "last_changed_on = %s, updated_at = now() WHERE const_key = %s",
            (trigger.strip(), prev_v, on_v, key),
        )
        conn.commit()
        print(
            f"[ok] {key} · 现值 {row['current_value']} · 旧值 {prev_v} · 改参日 {on_v} · 触发:{trigger.strip()[:80]}"
            f"(rows={cur.rowcount})"
        )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="判据参数变更日志登记(constant_registry 三列)")
    ap.add_argument("--key", help="const_key(与注册表逐字一致)")
    ap.add_argument("--trigger", help="触发这次改参的读数 / 依据(≥10 字 · 带数字)")
    ap.add_argument("--prev", default=None, help="改参前的值(机器还没扫到时给)")
    ap.add_argument("--on", default=None, help="改参日 YYYY-MM-DD(缺省 = 机器记的日期或今天)")
    ap.add_argument("--list-missing", action="store_true", help="列「改了参没写触发读数」的行")
    a = ap.parse_args()
    if a.list_missing:
        rows = list_missing()
        if not rows:
            print("[ok] 没有「改参无变更日志」的行")
            return 0
        for r in rows:
            print(
                f"🔴 {r['const_key']} · {r['prev_value']} → {r['current_value']} · {r['last_changed_on']} · change_trigger 空"
            )
        return 1
    if not a.key or not a.trigger:
        ap.error("--key 与 --trigger 必填(或用 --list-missing)")
    on = date.fromisoformat(a.on) if a.on else None
    return register(a.key, a.trigger, a.prev, on)


if __name__ == "__main__":
    sys.exit(main())
