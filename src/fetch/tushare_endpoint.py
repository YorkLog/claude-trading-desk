"""tushare HTTP 接口地址(单一出处 · 2026-10-28 夜)· 全仓建 tushare 客户端只走本模块的 `pro_api`

## 它治的病

tushare SDK 1.4.29 把接口地址写死在 `tushare.pro.client.DataApi` 的类属性里:`http://api.waditu.com/dataapi`。
2026-10-28 北京 19:40 起这个老域名 TCP 连得上、但不应答(每调 30 s 读超时 · 本机直连与走代理同样),
晚间补充数据整批 fail(业绩预告 · 质押 · 户数 · 解禁 · 回购 · 增减持 · L2 资金流 · 筹码 · 通达信板块 · 研报评级 …);
而 tushare 官方新域名 `api.tushare.pro` 同一个 token 真调 `trade_cal` 0.09 s 返回。
三处各自 `ts.pro_api()` ⇒ 地址散在 SDK 默认值里,换地址只能挨个改 —— 收成一个入口(守卫:`tests/unit/fetch/test_tushare_endpoint.py`
扫 `src/` 里不经本模块直接调 `pro_api` 的写法)。

改的是 SDK 类属性 ⇒ 同进程里已经建好的客户端(`_ensure_pro` 的缓存实例)也跟着走新地址(实例不覆盖它)。
"""

from __future__ import annotations

from typing import Any

#: tushare 官方接口地址(SDK 默认 `http://api.waditu.com/dataapi` · 10-28 夜起不应答)
TUSHARE_HTTP_URL = "http://api.tushare.pro/dataapi"


def apply_endpoint() -> None:
    """把 SDK 的接口地址指到 `TUSHARE_HTTP_URL`(类属性 · 幂等)."""
    from tushare.pro import client

    client.DataApi._DataApi__http_url = TUSHARE_HTTP_URL  # type: ignore[attr-defined]


def pro_api(token: str | None = None, timeout: int = 30) -> Any:
    """`tushare.pro_api` 的唯一入口:先指好接口地址再建客户端 · 给了 `token` 照旧 `ts.set_token` 记一份(SDK 其它函数读它)."""
    import tushare as ts

    apply_endpoint()
    if token:
        ts.set_token(token)
    return ts.pro_api(token or "", timeout=timeout)


__all__ = ["TUSHARE_HTTP_URL", "apply_endpoint", "pro_api"]
