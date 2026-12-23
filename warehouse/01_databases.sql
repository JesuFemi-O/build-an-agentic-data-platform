-- The two prod databases (ADR 0010). svc_pipeline runs this, so it owns both.
-- dlt writes `raw`. dbt writes `analytics`. Neither tool creates its database.
-- Docs: https://motherduck.com/docs/sql-reference/motherduck-sql-reference/create-database/

create database if not exists raw;

create database if not exists analytics;
