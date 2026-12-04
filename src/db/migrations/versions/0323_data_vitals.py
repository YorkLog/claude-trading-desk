"""0323 · 数据完整性三张账:全表逐列基线 `column_fill_snapshot` · 基线越线发现 `data_vitals_finding` · 供应商接口失败账 `vendor_call_failure_daily`

## 为什么(AUDIT-2026-10-30 T9 · `docs/audits/AUDIT-2026-10-30-data-integrity.md`)

系统约 3,000 列,读「列」的检查器只有 `CRITICAL_COLUMN_FILL`(3 列);15 条数据缺陷 0 条被现有检查器抓到(病在分母,不在判据)。
本迁移给三条通用检查(不是一条缺陷一个检查器)建账:

* **L1 / L2 `column_fill_snapshot`**:带日期的表 × 全部列,每个交易日 18:35 与 21:50 各拍一次
  (表 · 列 · 数据日 · 拍照时刻 · 行数 · 非空率 · 零值率 · 均值 · distinct)。基线 = 自身近 20 个**同钟点**快照 ⇒ 新表新列自动覆盖;
  `slot = 'seed'` 的行是首次见到一张表 / 一列时从表自己的历史日回填的种子(只在收盘后那一拍当基线用 · 同钟点快照攒够 10 个就弃用)。
* **`data_vitals_finding`**:每次拍照越线的项(按 `run_day` + `slot` + `finding_key` 唯一)。「只报新增、连续 3 日升级、恢复即关」靠它算。
* **L3 `vendor_call_failure_daily`**:按 (日, 供应商, 接口, 来源) 记失败次数 —— 来源 `job_result`(`scheduled_job` 包装层递归扫返回值)
  与 `tushare_log`(读当日 fetch 日志 · 整日重算覆盖)。

## 部署安全(铁律 35)

纯 expand:三张新表,无既有代码引用 ⇒ 迁移先跑而代码未上 = 空表无人写(无害);代码先上而迁移未跑 = 两个 18:35 / 21:50 job 与包装层写失败账都在
`try/except` 里 fail-open(日志一行 WARNING · 不影响任何 job)。无 view 依赖(铁律 33 不涉)。
downgrade 只 DROP 这三张表(派生账 · 重跑 job 可重建基线 · 失败账不可重建但只作读数)。

⚠️ SQL 里不用裸百分号(铁律 38 ③)。

Revision ID: 0323
Revises: 0322
Create Date: 2026-10-31
"""

from __future__ import annotations

from alembic import op

revision = "0323"
down_revision = "0322"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS column_fill_snapshot (
            id            BIGSERIAL PRIMARY KEY,
            table_name    TEXT NOT NULL,
            column_name   TEXT NOT NULL,
            slot          TEXT NOT NULL,
            snap_date     DATE NOT NULL,
            data_date     DATE NOT NULL,
            snapped_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
            n_rows        INTEGER NOT NULL,
            nonnull_rate  DOUBLE PRECISION NOT NULL,
            zero_rate     DOUBLE PRECISION,
            mean_val      DOUBLE PRECISION,
            n_distinct    INTEGER,
            CONSTRAINT ck_cfs_slot CHECK (slot IN ('1835', '2150', 'seed', 'adhoc')),
            CONSTRAINT uq_cfs UNIQUE (table_name, column_name, slot, snap_date)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_cfs_table_slot_date "
        "ON column_fill_snapshot (table_name, slot, snap_date DESC)"
    )
    op.execute(
        "COMMENT ON TABLE column_fill_snapshot IS "
        "'全表逐列填充 / 值域基线快照(AUDIT-2026-10-30 T9 · L1 / L2)· 写方 src/fetch/data_vitals.py 每交易日 18:35 + 21:50 · "
        "seed = 首次见到表 / 列时从表自己的历史日回填的种子'"
    )
    op.execute(
        "COMMENT ON COLUMN column_fill_snapshot.slot IS "
        "'拍照钟点:1835 / 2150 = 定时两拍(基线按同钟点比)· seed = 表历史回填种子(snap_date = 数据日)· adhoc = 手动'"
    )
    op.execute(
        "COMMENT ON COLUMN column_fill_snapshot.data_date IS "
        "'这一拍里该表的最新数据日(date 列 max · 不晚于拍照日)· 与 snap_date 的差 = 该表此钟点的到数滞后'"
    )
    op.execute(
        "COMMENT ON COLUMN column_fill_snapshot.nonnull_rate IS "
        "'该数据日该列非空行数 ÷ 该数据日总行数(比例 0 到 1)'"
    )
    op.execute(
        "COMMENT ON COLUMN column_fill_snapshot.zero_rate IS "
        "'数值列 = 0 的行数 ÷ 非空行数(比例 0 到 1 · 非数值列为空)· 抓整日 0 值占位'"
    )
    op.execute(
        "COMMENT ON COLUMN column_fill_snapshot.mean_val IS "
        "'数值列算术均值(量级基线 · 非有限值剔除 · 非数值列为空)· 量级跳变 ×8 / ÷8 判据读它'"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS data_vitals_finding (
            id            BIGSERIAL PRIMARY KEY,
            run_day       DATE NOT NULL,
            slot          TEXT NOT NULL,
            finding_key   TEXT NOT NULL,
            layer         TEXT NOT NULL,
            table_name    TEXT NOT NULL,
            column_name   TEXT,
            kind          TEXT NOT NULL,
            severity      TEXT NOT NULL,
            data_date     DATE,
            detail        JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT ck_dvf_layer CHECK (layer IN ('L1', 'L2')),
            CONSTRAINT ck_dvf_sev CHECK (severity IN ('red', 'amber')),
            CONSTRAINT uq_dvf UNIQUE (run_day, slot, finding_key)
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_dvf_key_day ON data_vitals_finding (finding_key, run_day DESC)"
    )
    op.execute(
        "COMMENT ON TABLE data_vitals_finding IS "
        "'数据完整性基线越线项(L1 填充 / 行数 / 缺日 · L2 值域)· 连续 3 日升级、恢复即不再出现 · 写方 src/fetch/data_vitals.py'"
    )
    op.execute(
        "COMMENT ON COLUMN data_vitals_finding.finding_key IS "
        "'去重键:层 + 表 + 列 + 类型(同一项天天越线 = 同一个键 · 连续天数按它数)'"
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS vendor_call_failure_daily (
            call_date     DATE NOT NULL,
            vendor        TEXT NOT NULL,
            interface     TEXT NOT NULL,
            source        TEXT NOT NULL,
            n_fail        INTEGER NOT NULL,
            kind          TEXT NOT NULL DEFAULT 'other',
            jobs          TEXT,
            first_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_error    TEXT,
            PRIMARY KEY (call_date, vendor, interface, source),
            CONSTRAINT ck_vcf_source CHECK (source IN ('job_result', 'tushare_log')),
            CONSTRAINT ck_vcf_kind CHECK (kind IN ('rate_limit', 'no_permission', 'other'))
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_vcf_iface_day "
        "ON vendor_call_failure_daily (vendor, interface, call_date DESC)"
    )
    op.execute(
        "COMMENT ON TABLE vendor_call_failure_daily IS "
        "'供应商接口失败账(L3)· job_result = scheduled_job 包装层递归扫返回值里的 fail 明细(累加)· "
        "tushare_log = 读当日 fetch 日志里的 tushare 接口失败(整日重算覆盖)· 同一失败可能在两个来源各出现一次 ⇒ 读方按来源取最大不求和'"
    )
    op.execute(
        "COMMENT ON COLUMN vendor_call_failure_daily.kind IS "
        "'失败类型:rate_limit 频率 / 额度超限 · no_permission 无接口权限 · other 其余'"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS vendor_call_failure_daily")
    op.execute("DROP TABLE IF EXISTS data_vitals_finding")
    op.execute("DROP TABLE IF EXISTS column_fill_snapshot")
