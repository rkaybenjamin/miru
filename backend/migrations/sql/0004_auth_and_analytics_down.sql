DROP SCHEMA IF EXISTS analytics CASCADE;
DROP INDEX IF EXISTS core.price_alerts_user_idx;
DROP TABLE IF EXISTS core.sessions;
ALTER TABLE core.users
    DROP COLUMN IF EXISTS last_login_at,
    DROP COLUMN IF EXISTS is_active,
    DROP COLUMN IF EXISTS password_hash;
