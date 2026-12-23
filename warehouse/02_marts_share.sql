-- The share that readers get (ADR 0011): only the `marts` schema of `analytics`.
-- The pattern must match a schema that exists, so run this after `dbt build`.
-- UPDATE AUTOMATIC publishes each build to the share, typically within 5 minutes.
-- DISCOVERABLE lets a granted reader find the share URL in SHARED_WITH_ME.
-- Docs: https://motherduck.com/docs/sql-reference/motherduck-sql-reference/create-share/

create share if not exists marts_share from analytics (
    access restricted,
    visibility discoverable,
    update automatic,
    include_pattern 'marts.*'
);

-- IF NOT EXISTS keeps an old share as it is. This sets the pattern again,
-- so a changed pattern here reaches the live share. The share URL stays.
-- Docs: https://motherduck.com/docs/sql-reference/motherduck-sql-reference/alter-share/

alter share marts_share set include_pattern 'marts.*';
