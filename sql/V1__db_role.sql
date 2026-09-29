-- run once as the database owner:
-- creates the limited role the app connects with (RLS applies)

CREATE ROLE ${APP_DB_ROLE} LOGIN PASSWORD '${APP_DB_ROLE_PASSWORD}' NOSUPERUSER NOBYPASSRLS;


-- allow access to the schema
GRANT USAGE ON SCHEMA public TO ${APP_DB_ROLE};

-- allow read/write on all existing tables
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO ${APP_DB_ROLE};


-- automatically apply the same permissions to any future tables we create
ALTER DEFAULT PRIVILEGES IN SCHEMA public
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO ${APP_DB_ROLE};

ALTER DEFAULT PRIVILEGES IN SCHEMA public
GRANT USAGE, SELECT ON SEQUENCES TO ${APP_DB_ROLE};