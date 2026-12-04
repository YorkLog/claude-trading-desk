"""占位模块:这一路数据接口没有随公开版提供,需要按自己的数据账号实现。

函数名保持不变,系统其它部分照常 import;真正调用时抛 NotImplementedError。
"""

from __future__ import annotations

_MSG = "未接入:请实现 scripts.backup.weekly_pg_dump 里的数据接口(见 docs/DATA-ADAPTER.md)"

EXIT_NAS_UNREACHABLE = 0
NAS_DIR = None
STAGE_DIR = None

def flush_staged(*args, **kwargs):
    raise NotImplementedError(_MSG)


def main(*args, **kwargs):
    raise NotImplementedError(_MSG)


def migrate_local(*args, **kwargs):
    raise NotImplementedError(_MSG)


def prune_old(*args, **kwargs):
    raise NotImplementedError(_MSG)


def upload_verified(*args, **kwargs):
    raise NotImplementedError(_MSG)
