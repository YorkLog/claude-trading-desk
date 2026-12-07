-- A-3 工作项 2 · 初始化 PG cluster(幂等 · 可重复跑)
--
-- 用法(Claude Code 或用户都可跑):
--   export PGPASSWORD=$(uv run python -c "from src.core.secrets import get_secret; print(get_secret('pg_password'))")
--   psql -U postgres -d postgres -h 127.0.0.1 -v biz_pw="$PGPASSWORD" -f scripts/db/01_init_cluster.sql
--   unset PGPASSWORD
--
-- 做什么:
--   1. 建业务用户 china_invest(密码 = psql -v biz_pw 传入 · 本版本复用 pg_password · 见 known_limitations)
--   2. 建主库 china_invest(OWNER=china_invest · UTF8 · template0)
--   3. 建测试库 china_invest_test(OWNER=china_invest · UTF8 · template0)
--   4. 两库各启用扩展 uuid-ossp
--   5. ALTER SYSTEM 设 shared_preload_libraries = 'pg_stat_statements'
--   6. 提示用户管理员重启 PG 服务后跑 02_enable_pg_stat_statements.sql

\set ON_ERROR_STOP on

\echo ''
\echo '=== [1/6] Create business user china_invest (idempotent) ==='
-- psql variable interpolation happens in SQL statements but NOT in $$...$$ bodies,
-- so we use client-side \gset + \if to branch CREATE vs ALTER.
SELECT CASE WHEN EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'china_invest')
    THEN 't' ELSE 'f' END AS user_exists \gset

\if :user_exists
    \echo '  user already exists, updating password'
    ALTER ROLE china_invest WITH LOGIN PASSWORD :'biz_pw';
\else
    \echo '  user does not exist, creating'
    CREATE ROLE china_invest WITH LOGIN PASSWORD :'biz_pw';
\endif

\echo ''
\echo '=== [2/6] Create main database china_invest (idempotent) ==='
SELECT 'CREATE DATABASE china_invest OWNER china_invest ENCODING ''UTF8'' TEMPLATE template0'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'china_invest')
\gexec

\echo ''
\echo '=== [3/6] Create test database china_invest_test (idempotent) ==='
SELECT 'CREATE DATABASE china_invest_test OWNER china_invest ENCODING ''UTF8'' TEMPLATE template0'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'china_invest_test')
\gexec

\echo ''
\echo '=== [4/6] Enable uuid-ossp in china_invest ==='
\c china_invest postgres
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
SELECT extname, extversion FROM pg_extension WHERE extname = 'uuid-ossp';

\echo ''
\echo '=== [5/6] Enable uuid-ossp in china_invest_test ==='
\c china_invest_test postgres
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
SELECT extname, extversion FROM pg_extension WHERE extname = 'uuid-ossp';

\echo ''
\echo '=== [6/6] ALTER SYSTEM shared_preload_libraries = pg_stat_statements ==='
-- Note: pg_stat_statements.track can only be set AFTER the extension is loaded
-- via shared_preload_libraries. We set .track in 02_enable_pg_stat_statements.sql.
\c postgres postgres
ALTER SYSTEM SET shared_preload_libraries = 'pg_stat_statements';
SELECT name, setting, pending_restart FROM pg_settings WHERE name = 'shared_preload_libraries';

\echo ''
\echo '=== DONE · shared_preload_libraries pending PG restart ==='
\echo 'Next: 用户 runs in ADMIN PowerShell:'
\echo '  Restart-Service postgresql-x64-16'
\echo 'Then Claude Code runs:'
\echo '  psql ... -f scripts/db/02_enable_pg_stat_statements.sql'
