"""清理「双存」日志:同一天既有 `.log` 又有 `.log.gz` 时,校验 gz 完好后删 `.log`(2026-08-10 · 批7)

⚠️ 批7 钦定(2026-08-10)· 重大变更需用户当场拍板 · 幂等可反复跑

## 治什么(真核 @2026-08-10 · 与方案的说法不同)
方案写「logs retention 三件全失效」—— **不成立**:配置 90 天、真实最老正好 90 天,retention 一直在工作。
真病灶是**双存**:loguru 午夜轮转时 gz 已写成,但 `os.remove` 原 `.log` 撞
`PermissionError [WinError 32]`(跨进程句柄 · DEC-162 记载过)⇒ **两份都留着**。

    db     双存 61 天 · 562.5 MB      mcp    双存 55 天 · 178.2 MB
    fetch  双存 47 天 · 120.5 MB      feishu 双存 19 天 ·  11.3 MB
                                      ───────────────────────────
                                      合计 **872.5 MB**

🔴 DEC-162 只把 **mcp** 的 `compression` 设成 None(躲开压缩冲突),**没治双存残留本身**,
而且 **db / fetch / feishu 是同一个病的另外三个患者** —— 方案只点了 db 一个。
「一个 bug 修了一个面,另一个面是敞的」的又一例。

## 安全性
- **只删有对应 `.gz` 的 `.log`**,且删前**真解压校验**(gzip magic + 能读出非空内容)
- 校验不过 → **跳过并告警**,绝不删
- 默认 `--dry-run`,要真删须显式 `--apply`

## 2026-10-20 · 压缩也归本脚本(轮转不再压缩)
`src/core/logging.py` 起全部 sink 轮转 `compression=None`:多进程共写不止 mcp(MCP 进程也写 fetch / db / feishu),
轮转里压缩撞 WinError 32 ⇒ 触发轮转的那条日志丢失 + 双存 / 三存。配置 `compression: gz` 的 logger 改由本脚本
压 ≥ `--min-age-days` 天的旧 `.log`:
- **先改名试锁**(`x.log` → `x.log.compressing`)· Windows 上别的进程还开着它 ⇒ 改名失败 ⇒ 跳过,明晚再试
- 压成 `.log.gz.part` → **全量解压比对字节数** = 原件 → 换名成 `.log.gz`(mtime 沿用原件 · retention 按龄照算)→ 删原件
- 任一步失败 ⇒ 改回原名、删半成品,原件一字不动
- 上次中途断掉留下的 `.log.compressing` ⇒ 开跑先改回 `.log`(没有 .gz 才改 · 有就按双存处理)
- `audit`(`compression: null` · 永久不归档)不压
"""

from __future__ import annotations

import argparse
import gzip
import os
import shutil
import sys
from pathlib import Path

# 🔴 stdout 强制 UTF-8(DEC-204)· 本脚本不 import src ⇒ 拿不到包根那道 ——
# Windows 控制台默认 GBK,下面任何一句带 emoji 的 print 都会崩在**第一句**,
# 一个字结果都看不到。**它只在有输出的时候炸** ⇒ 越是在报真问题时越会哑掉。
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]


ROOT = Path(__file__).resolve().parents[2]
LOGS = ROOT / "logs"


def gz_is_sound(gz: Path, min_bytes: int = 1) -> bool:
    """真解压前 64KB · 能读出 ≥min_bytes 才算完好(只看文件大小会被 0 字节 gz 骗过)"""
    try:
        with gzip.open(gz, "rb") as fh:
            return len(fh.read(65536)) >= min_bytes
    except Exception:  # noqa: BLE001 · 任何解压异常都当「不完好」
        return False


def gz_logger_names(cfg_path: Path | None = None) -> set[str]:
    """`config/logging.yaml` 里 `compression: gz` 的 logger 名(audit 等 null 的不压)· 读不到 ⇒ 空集(什么都不压)."""
    import yaml

    try:
        cfg = yaml.safe_load(
            (cfg_path or ROOT / "config" / "logging.yaml").read_text(encoding="utf-8")
        )
    except Exception:  # noqa: BLE001 · 读不到配置 ⇒ 不压(保守)
        return set()
    return {
        str(lg.get("name"))
        for lg in (cfg or {}).get("loggers") or []
        if str(lg.get("compression") or "").lower() == "gz"
    }


def recover_interrupted(logs: Path, apply: bool) -> int:
    """上次中途断掉留下的 `x.log.compressing` ⇒ 改回 `x.log`(已有完好 `x.log.gz` 则留给双存那一步)."""
    n = 0
    for tmp in sorted(logs.glob("*.log.compressing")):
        orig = tmp.with_name(tmp.name[: -len(".compressing")])
        if orig.exists():
            continue
        if apply:
            os.replace(tmp, orig)
        n += 1
    return n


def compress_one(log: Path) -> str:
    """改名试锁 → gzip → 全量解压比对 → 换名 → 删原件 · 返 'ok' / 'busy' / 'bad'(bad / busy 原件不动)."""
    tmp = log.with_name(log.name + ".compressing")
    part = log.with_name(log.name + ".gz.part")
    gz = log.with_name(log.name + ".gz")
    st = log.stat()
    try:
        os.rename(log, tmp)  # Windows:别的进程还开着 ⇒ PermissionError(这就是锁测试)
    except OSError:
        return "busy"
    try:
        with open(tmp, "rb") as fi, gzip.open(part, "wb") as fo:
            shutil.copyfileobj(fi, fo)
        n = 0
        with gzip.open(part, "rb") as fh:
            while chunk := fh.read(1 << 20):
                n += len(chunk)
        if n != tmp.stat().st_size:
            raise ValueError(f"解压 {n} 字节 ≠ 原件 {tmp.stat().st_size}")
        os.replace(part, gz)
        os.utime(gz, (st.st_atime, st.st_mtime))  # retention 按 mtime 算龄 ⇒ 沿用原件
        tmp.unlink()
        return "ok"
    except Exception as e:  # noqa: BLE001 · 任何一步失败 ⇒ 原件改回、半成品删掉
        print(f"  ⚠️ 压缩失败 · 原件保留 · {log.name} · {type(e).__name__}: {e}")
        part.unlink(missing_ok=True)
        # 已换名成 .gz 之后才失败 ⇒ 原件改回后成「双存」,下面双存那一步按完好 gz 处理
        if tmp.exists() and not log.exists():
            os.replace(tmp, log)
        return "bad"


def compress_aged(logs: Path, names: set[str], cutoff: float, apply: bool) -> dict[str, int]:
    """配置 gz 的 logger · 没有 .gz 的旧 `.log`(mtime ≤ cutoff)逐个压缩."""
    out = {"ok": 0, "busy": 0, "bad": 0, "young": 0, "bytes": 0}
    for name in sorted(names):
        for log in sorted(logs.glob(f"{name}-*.log")):
            if log.with_name(log.name + ".gz").exists():
                continue  # 双存 ⇒ 归下面那一步
            if log.stat().st_mtime > cutoff:
                out["young"] += 1
                continue
            size = log.stat().st_size
            r = compress_one(log) if apply else "ok"
            out[r] += 1
            if r == "ok":
                out["bytes"] += size
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="真删 / 真压(默认 dry-run)")
    ap.add_argument("--min-age-days", type=int, default=2, help="只处理 N 天前的(防碰今天在写的)")
    args = ap.parse_args()

    import time

    cutoff = time.time() - args.min_age_days * 86400
    recovered = recover_interrupted(LOGS, args.apply)
    comp = compress_aged(LOGS, gz_logger_names(), cutoff, args.apply)
    freed = 0
    removed = skipped_young = skipped_bad = 0
    for log in sorted(LOGS.glob("*.log")):
        gz = log.with_suffix(".log.gz")
        if not gz.exists():
            continue  # 没压过 —— 不归本脚本管(retention 到期自会清)
        if log.stat().st_mtime > cutoff:
            skipped_young += 1
            continue
        if not gz_is_sound(gz):
            print(f"  ⚠️ gz 校验不过 · 保留 .log · {log.name}")
            skipped_bad += 1
            continue
        size = log.stat().st_size
        if args.apply:
            log.unlink()
        freed += size
        removed += 1

    mode = "已" if args.apply else "将(dry-run)"
    print()
    print(
        f"{mode}压缩 {comp['ok']} 个旧 .log({comp['bytes'] / 1024 / 1024:,.1f} MB 原件)"
        f" · 占用中跳过={comp['busy']} · 压缩失败保留={comp['bad']} · 断点恢复={recovered}"
        f" | {mode}删 {removed} 个双存 .log · 回收 {freed / 1024 / 1024:,.1f} MB"
        f" · 跳过(太新)={skipped_young} · 跳过(gz 不完好)={skipped_bad}"
    )
    if not args.apply:
        print("   真做请加 --apply")
    return 0


if __name__ == "__main__":
    sys.exit(main())
