# db/

App data now lives in Supabase (see the README, "Database"). The old local `trading.sqlite3`
in this folder is kept only as a backup. It was copied once with `python -m scripts.migrate_sqlite`
and is no longer read or written by the app (gitignored).
