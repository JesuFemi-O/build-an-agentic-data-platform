-- One row per order after dedupe, with the NGN amount at the order-date
-- rate (ADR 0014). `message_id` stops in intermediate: it can hold host names.
with

orders as (
    select * from {{ ref('int_orders__converted') }}
),

final as (
    select
        order_id,
        service,
        inbox_id,
        ordered_at_utc,
        ordered_at_local,
        order_date,
        hour(ordered_at_local) as order_hour_local,
        -- Rides have no merchant. A fake "Uber" merchant would top every list.
        case
            when service != 'ride' and merchant_key is not null
                then {{ dbt_utils.generate_surrogate_key(['service', 'merchant_key', 'city_key']) }}
        end as merchant_id,
        case
            when city_key is not null
                then {{ dbt_utils.generate_surrogate_key(['city_key']) }}
        end as city_id,
        amount,
        currency,
        charged_amount,
        charged_currency,
        paid_amount,
        paid_currency,
        fx_rate,
        fx_rate_date,
        fx_source,
        amount_ngn,
        is_date_from_header,
        line_items_match_subtotal,
        duplicate_count
    from orders
)

select * from final
