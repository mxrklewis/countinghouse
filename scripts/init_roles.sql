-- run once as the database owner: creates the limited role the app connects with (row level security applies to it)
CREATE ROLE stripe_intel_app LOGIN PASSWORD 'app_password' NOSUPERUSER NOBYPASSRLS;
