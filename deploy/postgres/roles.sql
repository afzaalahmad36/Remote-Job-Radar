-- The two application roles and the extension. Run once, as the superuser, by init/10-roles.sh,
-- with psql variables `owner_pw` and `app_pw` (psql quotes them: any character is safe).
-- Neither role can create databases or roles, bypass row security or replicate.
CREATE ROLE jobradar_owner LOGIN PASSWORD :'owner_pw'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE ROLE jobradar_app LOGIN PASSWORD :'app_pw'
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
-- pgvector is not a "trusted" extension: only a superuser may create it. The first migration's
-- `CREATE EXTENSION IF NOT EXISTS vector` then finds it and does nothing.
CREATE EXTENSION IF NOT EXISTS vector;
