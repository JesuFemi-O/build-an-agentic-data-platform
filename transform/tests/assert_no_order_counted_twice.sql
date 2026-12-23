-- No Uber trip is counted twice (#86). Returns the trips that the dedupe rule
-- should have merged: one inbox, service and exact order time. The Glovo
-- rule has its own warning test, `warn_glovo_confirmation_left_with_receipt`.
with

orders as (
    select * from {{ ref('int_orders__deduplicated') }}
),

final as (
    select
        inbox_id,
        service,
        ordered_at_utc,
        count(*) as order_count
    from orders
    where service in ('ride', 'eats')
    group by inbox_id, service, ordered_at_utc
    having count(*) > 1
)

select * from final
