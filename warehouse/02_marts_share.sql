-- The share that readers get (ADR 0011, ADR 0034): the whole `marts` database.
-- `marts` holds only the marts models, so the share needs no include pattern.
-- UPDATE AUTOMATIC publishes each build to the share, typically within 5 minutes.
-- DISCOVERABLE lets a granted reader find the share URL in SHARED_WITH_ME.
-- IF NOT EXISTS keeps an existing share and its URL as they are.
-- Docs: https://motherduck.com/docs/sql-reference/motherduck-sql-reference/create-share/

create share if not exists marts_share from marts (
    access restricted,
    visibility discoverable,
    update automatic
);
