"""占位模块:这一路数据接口没有随公开版提供,需要按自己的数据账号实现。

函数名保持不变,系统其它部分照常 import;真正调用时抛 NotImplementedError。
"""

from __future__ import annotations

_MSG = "未接入:请实现 src.fetch.ifind_http 里的数据接口(见 docs/DATA-ADAPTER.md)"


class IfindAPIError(RuntimeError):
    pass


class IfindBudgetStopError(RuntimeError):
    pass


class IfindError(RuntimeError):
    pass


class IfindHTTPError(RuntimeError):
    pass


class IfindTokenError(RuntimeError):
    pass


class IfindTokenExpiredError(RuntimeError):
    pass


def disable_history_budget(*args, **kwargs):
    raise NotImplementedError(_MSG)


def enable_history_budget(*args, **kwargs):
    raise NotImplementedError(_MSG)


def get_refresh_token_expires_at(*args, **kwargs):
    raise NotImplementedError(_MSG)


def parse_table_response(*args, **kwargs):
    raise NotImplementedError(_MSG)


def reset_token_cache(*args, **kwargs):
    raise NotImplementedError(_MSG)


def ths_bd(*args, **kwargs):
    raise NotImplementedError(_MSG)


def ths_dp(*args, **kwargs):
    raise NotImplementedError(_MSG)


def ths_dr(*args, **kwargs):
    raise NotImplementedError(_MSG)


def ths_ds(*args, **kwargs):
    raise NotImplementedError(_MSG)


def ths_edb(*args, **kwargs):
    raise NotImplementedError(_MSG)


def ths_get_data_volume(*args, **kwargs):
    raise NotImplementedError(_MSG)


def ths_get_trade_dates(*args, **kwargs):
    raise NotImplementedError(_MSG)


def ths_hq(*args, **kwargs):
    raise NotImplementedError(_MSG)


def ths_report_query(*args, **kwargs):
    raise NotImplementedError(_MSG)


def ths_rq(*args, **kwargs):
    raise NotImplementedError(_MSG)


def ths_snap_shot(*args, **kwargs):
    raise NotImplementedError(_MSG)


def ths_wc(*args, **kwargs):
    raise NotImplementedError(_MSG)


def wc_charge(*args, **kwargs):
    raise NotImplementedError(_MSG)
