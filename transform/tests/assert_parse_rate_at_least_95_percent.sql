-- Fails when fewer than 95% of receipt emails parse (the M2 target).
-- `skipped` emails are not receipts and `pending` emails have no outcome yet,
-- so both stay out of the rate. With no receipt emails, the test passes.
with

parses as (
    select * from {{ ref('fct_email_parses') }}
),

counted as (
    select
        count(*) filter (where outcome = 'parsed') as parsed_count,
        count(*) filter (where outcome in ('parsed', 'failed')) as receipt_count
    from parses
),

final as (
    select
        parsed_count,
        receipt_count,
        parsed_count / receipt_count as parse_rate
    from counted
    where receipt_count > 0 and parsed_count / receipt_count < 0.95
)

select * from final
