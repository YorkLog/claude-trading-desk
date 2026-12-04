"""占位模块:这一路数据接口没有随公开版提供,需要按自己的数据账号实现。

函数名保持不变,系统其它部分照常 import;真正调用时抛 NotImplementedError。
"""

from __future__ import annotations

_MSG = "未接入:请实现 src.fetch.ifind_eod 里的数据接口(见 docs/DATA-ADAPTER.md)"

HQ_INDEX_RANGE_BATCH = 0

def a_share_universe(*args, **kwargs):
    raise NotImplementedError(_MSG)


def adj_factor(*args, **kwargs):
    raise NotImplementedError(_MSG)


def backfill_adj_factor(*args, **kwargs):
    raise NotImplementedError(_MSG)


def basic_pool_outage(*args, **kwargs):
    raise NotImplementedError(_MSG)


def build_rows(*args, **kwargs):
    raise NotImplementedError(_MSG)


def call_batched(*args, **kwargs):
    raise NotImplementedError(_MSG)


def ensure_stocks(*args, **kwargs):
    raise NotImplementedError(_MSG)


def factor_gap_consistent(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fetch_market(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_basic_pool_fallback(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fetch_daily_quotes_eod(*args, **kwargs):
    raise NotImplementedError(_MSG)


def local_universe(*args, **kwargs):
    raise NotImplementedError(_MSG)


def main(*args, **kwargs):
    raise NotImplementedError(_MSG)


def prev5_volume(*args, **kwargs):
    raise NotImplementedError(_MSG)


def prev_close_af(*args, **kwargs):
    raise NotImplementedError(_MSG)


def repair_adj_factor_seams(*args, **kwargs):
    raise NotImplementedError(_MSG)


def repair_codes_from_tushare(*args, **kwargs):
    raise NotImplementedError(_MSG)


def to_ths_code(*args, **kwargs):
    raise NotImplementedError(_MSG)


def trading_days_between(*args, **kwargs):
    raise NotImplementedError(_MSG)


def tushare_certified_fallback(*args, **kwargs):
    raise NotImplementedError(_MSG)


def upsert(*args, **kwargs):
    raise NotImplementedError(_MSG)


def write_eod(*args, **kwargs):
    raise NotImplementedError(_MSG)
