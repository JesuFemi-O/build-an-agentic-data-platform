-- One rate table from two raw tables. A manual row wins over an API row on
-- the same day and pair (ADR 0031).
with

api_rates as (
    select * from {{ source('fx_rates', 'rates') }}
),

manual_rates as (
    select * from {{ source('fx_rates', 'manual_rates') }}
),

unioned as (
    select
        rate_date,
        upper(base) as base,
        upper(quote) as quote,
        rate,
        source as rate_source,
        1 as priority
    from manual_rates
    union all
    select
        rate_date,
        upper(base) as base,
        upper(quote) as quote,
        rate,
        source as rate_source,
        2 as priority
    from api_rates
),

final as (
    select
        rate_date,
        base,
        quote,
        rate,
        rate_source
    from unioned
    qualify row_number() over (
        partition by rate_date, base, quote
        order by priority
    ) = 1
)

select * from final
