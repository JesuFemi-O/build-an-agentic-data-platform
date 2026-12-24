-- Read access to the share (ADR 0011, plan section 8.2).
-- The free plan has no custom roles, so the grant goes to the user.
-- With roles, change `user svc_reader` to `role <role name>`.
-- Docs: https://motherduck.com/docs/sql-reference/motherduck-sql-reference/grant-access/

grant read on share marts_share to user svc_reader;
