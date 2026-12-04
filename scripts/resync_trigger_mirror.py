"""全量 sync_mirror 重建(DEC-164 shape 单代化契约 · DEC-171 批2 三键扩展当晚执行)

用法:uv run python scripts/resync_trigger_mirror.py
对 candidate_pool 有镜像的 code ∪ 台账 armed/fired 未处置的 code 逐一 sync_mirror。
幂等可重跑。
"""

from __future__ import annotations

import sys
from pathlib import Path

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.core.secrets import get_secret  # noqa: E402
from src.db.trigger_ledger import sync_mirror  # noqa: E402


def main() -> None:
    conn = psycopg.connect(
        host="127.0.0.1",
        port=5432,
        user="china_invest",
        password=get_secret("pg_password"),
        dbname="china_invest",
        autocommit=True,
    )
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT DISTINCT code FROM candidate_pool WHERE armed_triggers IS NOT NULL
            UNION
            SELECT DISTINCT code FROM trigger_ledger
            WHERE status='armed' OR (status='fired' AND disposed_at IS NULL)
            """
        )
        codes = [r[0] for r in cur.fetchall()]
    total_items = 0
    for code in codes:
        total_items += sync_mirror(conn, code)
    print(f"resync 完成:{len(codes)} codes · 镜像项合计 {total_items}")
    conn.close()


if __name__ == "__main__":
    main()
