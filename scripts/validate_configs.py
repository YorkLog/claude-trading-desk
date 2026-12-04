#!/usr/bin/env python
"""启动前 yaml schema 校验(Round 2 E4 · pre-commit 调用)

仅校验已存在的配置文件;不存在的(如 secrets setup 前的 secrets_config.yaml)跳过,不算失败。
任一文件 pydantic 校验失败 → exit 1 阻断 commit。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.core.exceptions import ConfigSchemaError  # noqa: E402
from src.core.logging import load_config as load_logging  # noqa: E402
from src.core.secrets import load_secrets_config  # noqa: E402

CONFIGS: list[tuple[str, str, object]] = [
    ("logging", "config/logging.yaml", load_logging),
    ("secrets", "config/secrets_config.yaml", load_secrets_config),
]


def main() -> int:
    failed = 0
    for name, rel_path, loader in CONFIGS:
        p = ROOT / rel_path
        if not p.exists():
            print(f"[skip] {name}:{p} 不存在(setup 前正常)")
            continue
        try:
            loader(p)  # type: ignore[operator]
            print(f"[ok]   {name}:{p}")
        except ConfigSchemaError as e:
            print(f"[FAIL] {name}:{p}")
            print(f"       → {e}")
            failed += 1
        except Exception as e:
            print(f"[FAIL] {name}:{p}(unexpected)")
            print(f"       → {type(e).__name__}: {e}")
            failed += 1
    if failed:
        print(f"\n[FAIL] 校验失败 {failed} 个配置,commit 阻断")
        return 1
    print("\n[OK] 所有配置校验通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
