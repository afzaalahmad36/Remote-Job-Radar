-- Who may do what in the application's database. Run as the superuser, on the `jobradar` database
-- when the volume is created (init/10-roles.sh) and again on a database restored from a backup
-- (deploy/restore.sh), because grants and default privileges belong to ONE database, not to the
-- server. It can be run any number of times.
--
--   postgres         superuser; used only inside the db container (backup, restore, admin)
--   jobradar_owner   owns the database and everything in it; runs the migrations
--   jobradar_app     the running application: read and write rows, nothing else
--
-- The roles must exist (roles.sql creates them).
-- Plain SQL, no psql commands, so a test can run it through a driver as well as psql does.
DO $$
BEGIN
  EXECUTE format('ALTER DATABASE %I OWNER TO jobradar_owner', current_database());
  EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
  EXECUTE format('GRANT CONNECT ON DATABASE %I TO jobradar_owner, jobradar_app', current_database());
END
$$;

ALTER SCHEMA public OWNER TO jobradar_owner;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO jobradar_app;

-- A restore runs as the superuser (`--no-owner`), so the restored objects belong to `postgres`.
-- Hand them to the owner, or the next migration could not change them. Objects that belong to an
-- extension (pgvector's) are left alone, and so are sequences that follow their table.
DO $$
DECLARE
  item record;
BEGIN
  FOR item IN
    SELECT format(
             'ALTER %s %I.%I OWNER TO jobradar_owner',
             CASE c.relkind WHEN 'v' THEN 'VIEW' WHEN 'm' THEN 'MATERIALIZED VIEW'
                            WHEN 'S' THEN 'SEQUENCE' ELSE 'TABLE' END,
             n.nspname, c.relname) AS command
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public'
      AND c.relkind IN ('r', 'p', 'v', 'm', 'S')
      AND pg_get_userbyid(c.relowner) <> 'jobradar_owner'
      AND NOT EXISTS (
        SELECT 1 FROM pg_depend d
        WHERE d.classid = 'pg_class'::regclass AND d.objid = c.oid AND d.deptype IN ('e', 'a', 'i')
      )
  LOOP
    EXECUTE item.command;
  END LOOP;

  FOR item IN
    SELECT format('ALTER TYPE %I.%I OWNER TO jobradar_owner', n.nspname, t.typname) AS command
    FROM pg_type t
    JOIN pg_namespace n ON n.oid = t.typnamespace
    WHERE n.nspname = 'public'
      AND t.typtype = 'e'  -- the enums; their array types follow
      AND pg_get_userbyid(t.typowner) <> 'jobradar_owner'
      AND NOT EXISTS (
        SELECT 1 FROM pg_depend d
        WHERE d.classid = 'pg_type'::regclass AND d.objid = t.oid AND d.deptype = 'e'
      )
  LOOP
    EXECUTE item.command;
  END LOOP;

  FOR item IN
    SELECT format('ALTER FUNCTION %s OWNER TO jobradar_owner', p.oid::regprocedure) AS command
    FROM pg_proc p
    JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = 'public'
      AND p.prokind = 'f'
      AND pg_get_userbyid(p.proowner) <> 'jobradar_owner'
      AND NOT EXISTS (
        SELECT 1 FROM pg_depend d
        WHERE d.classid = 'pg_proc'::regclass AND d.objid = p.oid AND d.deptype = 'e'
      )
  LOOP
    EXECUTE item.command;
  END LOOP;
END
$$;

-- What the application may do: rows, and nothing else (no CREATE, no DROP, no TRUNCATE).
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO jobradar_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO jobradar_app;
-- Tables the owner creates later (the next migration) get the same, without another run of this.
ALTER DEFAULT PRIVILEGES FOR ROLE jobradar_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO jobradar_app;
ALTER DEFAULT PRIVILEGES FOR ROLE jobradar_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO jobradar_app;

-- The migration history is not the application's to edit (migrations/env.py repeats this after
-- every migration, because the default privileges above would grant it again).
DO $$
BEGIN
  IF to_regclass('public.alembic_version') IS NOT NULL THEN
    REVOKE ALL ON public.alembic_version FROM jobradar_app;
  END IF;
END
$$;
