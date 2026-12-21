-- Runs as the owner before grants.sql, through psql.
\getenv api_password DB_API_PASSWORD
\getenv worker_password DB_WORKER_PASSWORD
\getenv seed_password DB_SEED_PASSWORD
SELECT 'CREATE ROLE ' || name || ' LOGIN'
  FROM (VALUES ('demo_api'), ('demo_worker'), ('demo_seed')) AS wanted(name)
  WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = name) \gexec
ALTER ROLE demo_api LOGIN PASSWORD :'api_password';
ALTER ROLE demo_worker LOGIN PASSWORD :'worker_password';
ALTER ROLE demo_seed LOGIN PASSWORD :'seed_password';
ALTER ROLE demo_api SET default_transaction_read_only = on;
