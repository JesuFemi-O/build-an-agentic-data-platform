-- An empty `raw` database with the tables and columns that dlt writes.
-- `make dbt-check` loads it, so dbt builds and runs unit tests with no data.
-- Keep it in step with the dlt schemas. It holds no rows.

create schema inbox;
create table inbox.emails (
    inbox_id varchar,
    message_id varchar,
    uid bigint,
    uidvalidity bigint,
    raw blob,
    sender varchar,
    subject varchar,
    date varchar,
    text_html varchar,
    sender_group varchar,
    _dlt_load_id varchar,
    _dlt_id varchar,
    text_plain varchar
);
create table inbox._dlt_loads (
    load_id varchar,
    schema_name varchar,
    status bigint,
    inserted_at timestamp with time zone,
    schema_version_hash varchar
);

create schema receipts;
create table receipts.parsed_receipts (
    inbox_id varchar,
    message_id varchar,
    service varchar,
    ordered_at timestamp with time zone,
    amount decimal(38, 9),
    currency varchar,
    merchant varchar,
    city varchar,
    parser_version varchar,
    charged_amount decimal(38, 9),
    charged_currency varchar,
    _dlt_load_id varchar,
    _dlt_id varchar,
    ordered_at_source varchar,
    line_items_match boolean
);
create table receipts.parsed_receipts__line_items (
    name varchar,
    quantity bigint,
    total decimal(38, 9),
    _dlt_parent_id varchar,
    _dlt_list_idx bigint,
    _dlt_id varchar
);
create table receipts.parse_failures (
    inbox_id varchar,
    message_id varchar,
    sender_group varchar,
    reason varchar,
    parsed_at timestamp with time zone,
    _dlt_load_id varchar,
    _dlt_id varchar
);

create schema fx_rates;
create table fx_rates.rates (
    rate_date date,
    base varchar,
    quote varchar,
    rate double,
    source varchar,
    _dlt_load_id varchar,
    _dlt_id varchar
);
create table fx_rates.manual_rates (
    rate_date date,
    base varchar,
    quote varchar,
    rate double,
    source varchar,
    _dlt_load_id varchar,
    _dlt_id varchar
);

create schema _ops;
create table _ops.runs (
    started_at timestamp with time zone,
    duration_s double,
    error varchar,
    rows_by_table json,
    load_id varchar,
    pipeline_name varchar,
    source varchar,
    profile varchar,
    destination varchar,
    status varchar,
    _dlt_load_id varchar,
    _dlt_id varchar
);
