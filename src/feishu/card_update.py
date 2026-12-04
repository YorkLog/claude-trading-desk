"""执行官指令卡原地更新(全盘复盘 12-03 · 路 D · 行为表 D-2「执行官指令卡 · 原地更新」· 设计稿第 7 部分 4.1).

## 它做什么

指令卡发出去之后,成交 / 撤回 / 当日未成交时**把那张卡标题条的状态标签原地改掉**(已开通「更新已发消息」权限 · 卡片 2.0
`update_multi=true`)—— 同时照旧推成交卡 / 撤回卡(不少推一条 · 不静默),一张卡能看到一条指令的来龙去脉。

- 记:`dispatch.send_card` 推出 `desk_directive:<决策号>` 那张卡时,把载荷与每个接收方的 message_id 记进本机队列库
  (`config.undelivered_db_path` 同一个 sqlite 文件 · 表 `sent_cards` · 只记指令卡);
- 改:`desk_resting_fill:<决策号>`(挂单后来成交)· `desk_directive:<决策号>:withdraw`(撤回)两族卡推出那一刻 ⇒ 改那一张;
  `close_page:<日>`(15:10 收盘一页 · 15:01 当日未成交已落库)推出那一刻 ⇒ 当天记过的指令卡逐张核一遍;
  新状态一律**现查** `desk_directives.fill_status`(不信卡上的字)· 标题前缀与指令卡同一个写法(`desk_fill.fill_title_prefix`)。
- 全程 best-effort:记不进 / 改不成只记日志,绝不挡住推卡(卡是业务 · 原地更新是便利)· 单测永不真改(与 `push_card` 同一道双保险)。
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.feishu.card_kit import WITHDRAWN_TITLE, status_of_title

logger = get_logger("feishu")

#: 指令卡键前缀(`desk_act.DIRECTIVE_KEY_PREFIX` 同值 · 不 import 写口模块)
DIRECTIVE_PREFIX = "desk_directive:"
#: 触发原地更新的卡键族
RESTING_FILL_PREFIX = "desk_resting_fill:"
WITHDRAW_SUFFIX = ":withdraw"
CLOSE_PAGE_PREFIX = "close_page:"

#: 买入类动作(`desk_act._BUY_ACTIONS` 同一组 + 盘中买入两种 · 不 import 写口模块)
_BUY_ACTIONS = frozenset(
    {"buy", "add", "add_50", "add_100", "conditional_buy", "desk_entry", "add_intraday"}
)
#: 标题前缀(`desk_fill.fill_title_prefix` 写的那几种 + 撤回)· 更新时先剥旧的
WITHDRAWN_PREFIX = f"{WITHDRAWN_TITLE} · "
_PREFIX_RE = re.compile(
    r"^(?:✅ 已成交[^·]*· |⏳ 挂单中[^·]*· |⌛ 当日未成交 · |⊘ 成交已冲正 · |"
    + re.escape(WITHDRAWN_PREFIX)
    + r")+"
)

_DDL = """
CREATE TABLE IF NOT EXISTS sent_cards (
    card_key TEXT PRIMARY KEY,
    trade_date TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    message_ids TEXT NOT NULL,
    last_status TEXT,
    sent_at TEXT NOT NULL DEFAULT (datetime('now'))
)
"""


def _guard() -> bool:
    from src.db.db_safety import pytest_running

    return (
        os.environ.get("CHINA_INVEST_PYTEST_RUN") == "1" or pytest_running()
    ) and os.environ.get("CHINA_INVEST_REAL_FEISHU_OK") != "1"


def _db(path: Path | None = None) -> sqlite3.Connection:
    if path is None:
        from src.feishu.client import load_feishu_config

        path = Path(load_feishu_config().undelivered_db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path), timeout=10)
    con.execute(_DDL)
    return con


@contextmanager
def _open(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """开 → 事务(成功提交 · 异常回滚)→ **关**(评审 12-04 S-5:`with sqlite3.connect() as con` 只提交不关连接 ·
    Windows 上会占着与送达队列守护进程同一个库文件)."""
    con = _db(path)
    try:
        with con:
            yield con
    finally:
        con.close()


def is_directive_key(card_key: str | None) -> bool:
    k = str(card_key or "")
    return k.startswith(DIRECTIVE_PREFIX) and not k.endswith(WITHDRAW_SUFFIX)


def did_of(card_key: str) -> str | None:
    """`desk_directive:<did>` / `desk_resting_fill:<did>` / `desk_directive:<did>:withdraw` ⇒ <did>."""
    k = str(card_key or "")
    for p in (DIRECTIVE_PREFIX, RESTING_FILL_PREFIX):
        if k.startswith(p):
            rest = k[len(p) :]
            return rest.split(":", 1)[0] or None
    return None


def remember(
    card_key: str,
    payload: Any,
    ids: list[tuple[str, str]],
    *,
    path: Path | None = None,
    today: date | None = None,
) -> bool:
    """记下一张指令卡(载荷 + 每个接收方的 message_id + 卡上此刻的状态词)· 同键再推 ⇒ 覆盖(最后一次推出的那张为准)."""
    if not ids or not is_directive_key(card_key):
        return False
    from src.core.time_utils import today_cn

    try:
        with _open(path) as con:
            con.execute(
                "INSERT INTO sent_cards (card_key, trade_date, payload_json, message_ids, last_status) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(card_key) DO UPDATE SET payload_json = excluded.payload_json, message_ids = excluded.message_ids, "
                "trade_date = excluded.trade_date, last_status = excluded.last_status",
                (
                    card_key,
                    (today or today_cn()).isoformat(),
                    payload.model_dump_json(),
                    json.dumps(ids),
                    # 评审 12-04 S-4:记下发出那一刻卡上已经印着的状态(立即成交的卡本来就是「已成交」⇒ 收盘一页不再多改一次)
                    status_of_title(str(payload.title)),
                ),
            )
        return True
    except Exception as e:  # noqa: BLE001 · 记不进只少原地更新
        logger.warning(f"card_update · 记指令卡失败 {card_key} · {type(e).__name__}: {e!s:.120}")
        return False


def _read_status_pg(did: str) -> dict[str, Any] | None:
    from psycopg.rows import dict_row

    from src.db.pool import db_session

    with db_session() as conn, conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT fill_status, fill_price, action, fill_detail FROM desk_directives WHERE decision_id = %s::uuid",
            (did,),
        )
        r = cur.fetchone()
    return dict(r) if r else None


def title_prefix_for(row: Mapping[str, Any] | None) -> str:
    """指令账一行 ⇒ 标题前缀(与指令卡同一个写法 · 撤回另写)· 读不到 ⇒ 空串(不改)."""
    if not row or not row.get("fill_status"):
        return ""
    st = str(row["fill_status"])
    if st == "withdrawn":
        return WITHDRAWN_PREFIX
    from src.db.desk_fill import fill_title_prefix

    det = row.get("fill_detail") if isinstance(row.get("fill_detail"), Mapping) else {}
    side = "buy" if str(row.get("action") or "") in _BUY_ACTIONS else "sell"
    return fill_title_prefix(
        {
            "status": st,
            "price": row.get("fill_price"),
            "shares": (det or {}).get("shares"),
            "side": side,
        }
    )


def retitle(payload: Any, prefix: str, *, note: str | None = None) -> Any:
    """剥掉旧的状态前缀 ⇒ 加新的(状态标签随标题前缀走 · `card_kit.status_of_title`)· `note` 插在原文行首."""
    base = _PREFIX_RE.sub("", str(payload.title))
    upd: dict[str, Any] = {"title": (prefix + base)[:200]}
    if note:
        upd["info_lines"] = [note, *payload.info_lines]
    return payload.model_copy(update=upd)


def _patch(client: Any, message_id: str, content: str) -> bool:
    from lark_oapi.api.im.v1 import PatchMessageRequest, PatchMessageRequestBody

    resp = client.im.v1.message.patch(
        PatchMessageRequest.builder()
        .message_id(message_id)
        .request_body(PatchMessageRequestBody.builder().content(content).build())
        .build()
    )
    ok = bool(resp.success())
    if not ok:
        logger.warning(
            f"card_update · 改卡失败 {message_id} · code={getattr(resp, 'code', None)} msg={getattr(resp, 'msg', None)!s:.80}"
        )
    return ok


def _default_client() -> Any:
    from src.feishu.attach import _client

    return _client()


def refresh(
    did: str,
    *,
    path: Path | None = None,
    client: Any | None = None,
    read_status: Callable[[str], Mapping[str, Any] | None] | None = None,
) -> str:
    """把那张指令卡的状态标签改成指令账此刻的状态 ⇒ 结局词(`patched` / `same` / `not_remembered` / `no_status` / `guarded` / `failed:…`)."""
    if client is None and _guard():
        return "guarded"
    key = f"{DIRECTIVE_PREFIX}{did}"
    try:
        with _open(path) as con:
            row = con.execute(
                "SELECT payload_json, message_ids, last_status FROM sent_cards WHERE card_key = ?",
                (key,),
            ).fetchone()
        if row is None:
            return "not_remembered"
        st = (read_status or _read_status_pg)(did)
        prefix = title_prefix_for(st)
        if not prefix:
            return "no_status"
        # 比的是卡上印的状态词(与 `remember` 记的同一个口径 · `card_kit.status_of_title`)
        word = status_of_title(prefix) or prefix
        if row[2] == word:
            return "same"
        from src.core.time_utils import now_cn
        from src.feishu.cards import CardPayload, render_card_content

        p0 = CardPayload.model_validate_json(row[0])
        p1 = retitle(
            p0,
            prefix,
            note=f"↻ {now_cn():%H:%M} 状态更新:{prefix.strip(' ·')}(指令账现查 · 原卡原地改)",
        )
        content = render_card_content(p1)
        cl = client or _default_client()
        ok = all(_patch(cl, mid, content) for _rid, mid in json.loads(row[1]))
        if ok:
            with _open(path) as con:
                con.execute("UPDATE sent_cards SET last_status = ? WHERE card_key = ?", (word, key))
        return "patched" if ok else "failed:patch"
    except Exception as e:  # noqa: BLE001 · 原地更新是便利 · 绝不挡推卡
        logger.warning(f"card_update · 原地更新异常 {did} · {type(e).__name__}: {e!s:.160}")
        return f"failed:{type(e).__name__}"


def refresh_day(d: date, **kw: Any) -> dict[str, str]:
    """收盘一页推出时:当天记过的指令卡逐张核一遍(15:01 之后当日未成交已落库)."""
    try:
        with _open(kw.get("path")) as con:
            keys = [
                r[0]
                for r in con.execute(
                    "SELECT card_key FROM sent_cards WHERE trade_date = ?", (d.isoformat(),)
                )
            ]
    except Exception as e:  # noqa: BLE001
        logger.warning(f"card_update · 读当天指令卡失败 · {type(e).__name__}: {e!s:.120}")
        return {}
    return {k: refresh(k[len(DIRECTIVE_PREFIX) :], **kw) for k in keys}


def on_sent(card_key: str | None, payload: Any, ids: list[tuple[str, str]] | None) -> None:
    """`dispatch.send_card` 每推出一张卡调一次:指令卡 ⇒ 记;成交 / 撤回 / 收盘一页 ⇒ 改(best-effort · 不抛)."""
    k = str(card_key or "")
    if _guard():
        return  # 单测里不记不改(用例直调 remember / refresh 并注入 path 与 client)
    try:
        if is_directive_key(k) and ids:
            remember(k, payload, ids)
        elif k.startswith(RESTING_FILL_PREFIX) or (
            k.startswith(DIRECTIVE_PREFIX) and k.endswith(WITHDRAW_SUFFIX)
        ):
            did = did_of(k)
            if did:
                logger.info(f"card_update · {k} ⇒ 原地更新指令卡 {did[:8]} · {refresh(did)}")
        elif k.startswith(CLOSE_PAGE_PREFIX):
            from src.core.time_utils import today_cn

            logger.info(f"card_update · 收盘一页 ⇒ 当天指令卡核一遍 · {refresh_day(today_cn())}")
    except Exception as e:  # noqa: BLE001
        logger.warning(f"card_update · on_sent 异常(已吞)· {type(e).__name__}: {e!s:.120}")


__all__ = [
    "did_of",
    "is_directive_key",
    "on_sent",
    "refresh",
    "refresh_day",
    "remember",
    "retitle",
    "title_prefix_for",
]
