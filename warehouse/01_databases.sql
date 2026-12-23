-- The three prod databases (ADR 0010, ADR 0034). svc_pipeline runs this, so it
-- owns them. dlt writes `raw`. dbt writes `analytics` and `marts`.
-- Neither tool creates its database.
-- Docs: https://motherduck.com/docs/sql-reference/motherduck-sql-reference/create-database/

create database if not exists raw;

create database if not exists analytics;

create database if not exists marts;
