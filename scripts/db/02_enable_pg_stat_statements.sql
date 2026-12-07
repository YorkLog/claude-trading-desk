-- A-3 工作项 2 · 启用 pg_stat_statements 扩展(PG 重启后跑)
--
-- 前置:
--   01_init_cluster.sql 已跑 · shared_preload_libraries = 'pg_stat_statements' 已写入 postgresql.auto.conf
--   用户在管理员 PowerShell 跑:Restart-Service postgresql-x64-16
--
-- 用法:
--   export PGPASSWORD=$(uv run python -c "from src.core.secrets import get_secret; print(get_secret('pg_password'))")
--   psql -U postgres -d postgres -h 127.0.0.1 -f scripts/db/02_enable_pg_stat_statements.sql
--   unset PGPASSWORD
--
-- 做什么:
--   1. 设 pg_stat_statements.track = 'top'(扩展加载后才可设)
--   2. 主库 + 测试库各 CREATE EXTENSION pg_stat_statements
--   3. 验证扩展就位 + 查 pg_stat_statements 视图可用

\set ON_ERROR_STOP on

\echo ''
\echo '=== Verify shared_preload_libraries is loaded ==='
SELECT name, setting FROM pg_settings WHERE name = 'shared_preload_libraries';
-- Expect: setting = 'pg_stat_statements'
-- If empty, 用户 has not restarted PG yet

\echo ''
\echo '=== [1/3] Set pg_stat_statements.track = top ==='
\c postgres postgres
ALTER SYSTEM SET pg_stat_statements.track = 'top';
SELECT pg_reload_conf();

\echo ''
\echo '=== [2/3] CREATE EXTENSION pg_stat_statements in china_invest ==='
\c china_invest postgres
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;
SELECT extname, extversion FROM pg_extension WHERE extname = 'pg_stat_statements';

\echo ''
\echo '=== [3/3] CREATE EXTENSION pg_stat_statements in china_invest_test ==='
\c china_invest_test postgres
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;
SELECT extname, extversion FROM pg_extension WHERE extname = 'pg_stat_statements';

\echo ''
\echo '=== Verify pg_stat_statements view works ==='
\c china_invest postgres
SELECT count(*) AS statements_count FROM pg_stat_statements;
-- Any integer = working; error = extension failed to load

\echo ''
\echo '=== DONE · pg_stat_statements enabled on both databases ==='
