"""占位模块:这一路数据接口没有随公开版提供,需要按自己的数据账号实现。

函数名保持不变,系统其它部分照常 import;真正调用时抛 NotImplementedError。
"""

from __future__ import annotations

_MSG = "未接入:请实现 src.fetch.ifind_boards 里的数据接口(见 docs/DATA-ADAPTER.md)"


class Board:
    def __init__(self, *args, **kwargs):
        raise NotImplementedError(_MSG)


class BoardsNotReadyError(RuntimeError):
    pass

TI_SEGMENTS = {}

def build_ti_boards(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fetch_concept_tree(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fetch_daily(*args, **kwargs):
    raise NotImplementedError(_MSG)


def fetch_ti_boards(*args, **kwargs):
    raise NotImplementedError(_MSG)


def hq_row(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_fetch_ifind_boards(*args, **kwargs):
    raise NotImplementedError(_MSG)


def job_ifind_concept_blocks(*args, **kwargs):
    raise NotImplementedError(_MSG)


def main(*args, **kwargs):
    raise NotImplementedError(_MSG)


def map_names(*args, **kwargs):
    raise NotImplementedError(_MSG)


def parse_concepts(*args, **kwargs):
    raise NotImplementedError(_MSG)


def parse_industries(*args, **kwargs):
    raise NotImplementedError(_MSG)


def prune_daily(*args, **kwargs):
    raise NotImplementedError(_MSG)


def refresh_concept_blocks(*args, **kwargs):
    raise NotImplementedError(_MSG)


def run_daily(*args, **kwargs):
    raise NotImplementedError(_MSG)


def scan_ti_catalog(*args, **kwargs):
    raise NotImplementedError(_MSG)


def select_blocks(*args, **kwargs):
    raise NotImplementedError(_MSG)


def upsert_daily(*args, **kwargs):
    raise NotImplementedError(_MSG)


def write_daily(*args, **kwargs):
    raise NotImplementedError(_MSG)


def write_ti_boards(*args, **kwargs):
    raise NotImplementedError(_MSG)
