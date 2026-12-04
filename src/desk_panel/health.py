"""作战面板存活探针(DEC-283 D6-1 · S3 · 0-LLM · 只读 HTTP GET 本机回环).

面板进程 = Streamlit server(`scripts/desk/panel.py`)· 它自带健康端点 `/_stcore/health`(进程活 ⇒ 返 `ok`)。
本探针只回答「进程活不活」;**取数挂了而进程活着**由面板页内每块的「读取失败 · 不等于没有计划」与页头刷新时刻回答。

脚本入口 `scripts/desk/panel_health.py`(exit 0 = 活 · 1 = 死)· 反向自测 `tests/unit/test_desk_panel.py`(没在听的端口必返死)。
"""

from __future__ import annotations

import urllib.error
import urllib.request

PANEL_HOST = "127.0.0.1"
PANEL_BIND_HOST = "0.0.0.0"  # noqa: S104 · 门在防火墙规则(只放行 GPU 电脑 IP)· 见上
PANEL_PORT = 8765
#: pm2 app 名(`scripts/desk/panel.ecosystem.config.js`)
PANEL_PM2_NAME = "china-invest-desk-panel"


def health_url(host: str = PANEL_HOST, port: int = PANEL_PORT) -> str:
    return f"http://{host}:{port}/_stcore/health"


def probe(url: str | None = None, timeout: float = 3.0) -> tuple[bool, str]:
    """GET 健康端点 ⇒ (活?, 一句说明)· 连不上 / 超时 / 非 200 / 正文不是 ok 一律判死(不猜)."""
    u = url or health_url()
    try:
        with urllib.request.urlopen(u, timeout=timeout) as resp:  # noqa: S310 · 只连本机回环固定端点
            body = resp.read(64).decode("utf-8", "replace").strip()
            if resp.status == 200 and body == "ok":
                return True, f"ok · {u}"
            return False, f"异常应答 status={resp.status} body={body!r} · {u}"
    except (urllib.error.URLError, OSError, ValueError) as e:
        return False, f"连不上 · {type(e).__name__}: {e!s:.120} · {u}"


__all__ = ["PANEL_BIND_HOST", "PANEL_HOST", "PANEL_PM2_NAME", "PANEL_PORT", "health_url", "probe"]
