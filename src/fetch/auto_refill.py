"""表越线后的自动补数(设计稿 2026-11-01 A8 · 审计 E29 · 0-LLM)

补数原来只比最新日期,行数塌了要人发现、下游谁要重算靠记性。现在:21:50 基线判红 ⇒ 按 `config/auto_refill.yaml`
跑一次该表写方,再重算登记的下游(「补数后重算谁」住 `src/scheduler/job_dependencies.REFILL_RECOMPUTE` · W1a 2026-11-23 从 yaml 并过去;
yaml 只留补数命令 `refill`)。**每表每日最多一次**(补不回来就留给日报,不反复打接口)。
不改判据,只把「发现之后的第一个动作」交给机器;补没补回来下一拍基线自己会说。
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from src.core.logging import get_logger
from src.scheduler.job_dependencies import refill_downstream

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "config" / "auto_refill.yaml"
STATE_PATH = ROOT / "var" / "state" / "auto_refill.json"
REFILL_TIMEOUT_S = 900


def load_config(path: Path | None = None) -> dict[str, dict[str, Any]]:
    raw = yaml.safe_load((path or CONFIG_PATH).read_text(encoding="utf-8")) or {}
    return dict(raw.get("tables") or {})


def _load_state(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def plan(
    red_tables: set[str], d: date, cfg: dict[str, dict[str, Any]], done: dict[str, Any]
) -> list[str]:
    """这一拍要补哪些表(纯函数)· 登记了 ∧ 今天没补过."""
    today = done.get(d.isoformat()) or {}
    return sorted(t for t in red_tables if t in cfg and t not in today)


def refill_args(spec: dict[str, Any], d: date) -> list[str]:
    """写方命令行(纯函数)."""
    subs = {"d": d.isoformat(), "dc": d.strftime("%Y%m%d")}
    return [str(x).format(**subs) for x in spec.get("refill") or []]


def _run_downstream(name: str, d: date) -> str:
    if name == "market_game_state":
        from src.fetch.game_state import run_market_game_state

        return str(run_market_game_state(d).get("status"))
    if name == "sector_accumulation":
        from src.fetch.sector_accumulation import run_sector_accumulation

        return str(run_sector_accumulation(d).get("status"))
    raise ValueError(f"未登记的下游:{name}")


def run_refills(
    red_tables: set[str],
    d: date,
    *,
    cfg: dict[str, dict[str, Any]] | None = None,
    state_path: Path | None = None,
    runner: Any = None,
) -> dict[str, Any]:
    """按配置补数 · 返回 {表: {rc, downstream}} · 单表失败不拖别的表."""
    conf = cfg if cfg is not None else load_config()
    path = state_path or STATE_PATH
    state = _load_state(path)
    out: dict[str, Any] = {}
    for t in plan(red_tables, d, conf, state):
        args = refill_args(conf[t], d)
        rec: dict[str, Any] = {"cmd": " ".join(args)}
        try:
            if runner is not None:
                rc = runner(args)
            else:
                rc = subprocess.run(  # noqa: S603 · 命令来自入库配置
                    [sys.executable, "-m", *args],
                    cwd=ROOT,
                    capture_output=True,
                    timeout=REFILL_TIMEOUT_S,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                ).returncode
            rec["rc"] = rc
            if rc == 0:
                rec["downstream"] = {n: _run_downstream(n, d) for n in refill_downstream(t)}
        except Exception as e:  # noqa: BLE001 · 单表隔离
            rec["rc"] = -1
            rec["error"] = f"{type(e).__name__}: {e!s:.160}"
            logger.warning(f"auto_refill · {t} 失败 · {rec['error']}")
        state.setdefault(d.isoformat(), {})[t] = rec
        out[t] = rec
    if out:
        path.parent.mkdir(parents=True, exist_ok=True)
        keep = dict(sorted(state.items())[-14:])
        path.write_text(json.dumps(keep, ensure_ascii=False), encoding="utf-8")
    return out


def digest_line(d: date, state_path: Path | None = None) -> str | None:
    """日报一行:这一天机器自动补了哪些表."""
    rec = _load_state(state_path or STATE_PATH).get(d.isoformat())
    if not rec:
        return None
    bits = [f"{t}(rc {v.get('rc')})" for t, v in sorted(rec.items())]
    return f"自动补数 {d.isoformat()}:" + " · ".join(bits)


__all__ = ["digest_line", "load_config", "plan", "refill_args", "run_refills"]
