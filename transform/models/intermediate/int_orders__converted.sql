-- Converts each order to NGN once, at the rate on the local order date
-- (ADR 0014, ADR 0031). The amount converted is the money that was paid:
-- the charged amount when the receipt shows one, else the fare. The asof join
-- takes the latest rate on or before the order date. NGN gets a rate of 1.
with

orders as (
    select * from {{ ref('int_orders__deduplicated') }}
),

rates as (
    select * from {{ ref('stg_fx_rates__rates') }}
    where quote = 'NGN'
),

paid as (
    select
        *,
        coalesce(charged_amount, amount) as paid_amount,
        coalesce(charged_currency, currency) as paid_currency
    from orders
),

foreign_rates as (
    select
        paid.order_id,
        rates.rate,
        rates.rate_date,
        rates.rate_source
    from paid
    asof inner join rates
        on
            paid.paid_currency = rates.base
            and paid.order_date >= rates.rate_date
    where paid.paid_currency != 'NGN'
),

with_rates as (
    select
        paid.*,
        case
            when paid.paid_currency = 'NGN' then 1.0
            else foreign_rates.rate
        end as fx_rate,
        case
            when paid.paid_currency = 'NGN' then paid.order_date
            else foreign_rates.rate_date
        end as fx_rate_date,
        case
            when paid.paid_currency = 'NGN' then 'identity'
            else foreign_rates.rate_source
        end as fx_source
    from paid
    left join foreign_rates
        on paid.order_id = foreign_rates.order_id
),

final as (
    select
        order_id,
        inbox_id,
        message_id,
        service,
        ordered_at_utc,
        ordered_at_local,
        order_date,
        merchant_key,
        city_key,
        amount,
        currency,
        charged_amount,
        charged_currency,
        is_date_from_header,
        line_items_match_subtotal,
        duplicate_count,
        paid_amount,
        paid_currency,
        fx_rate,
        fx_rate_date,
        fx_source,
        round(paid_amount * fx_rate, 2) as amount_ngn
    from with_rates
)

select * from final
