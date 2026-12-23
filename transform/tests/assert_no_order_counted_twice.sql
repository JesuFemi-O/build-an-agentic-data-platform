-- No order is counted twice (#86). Returns the orders that a dedupe rule
-- should have merged. Uber: one inbox, service and exact order time. Glovo:
-- one inbox, merchant, amount and currency within 3 hours.
with

orders as (
    select * from {{ ref('int_orders__deduplicated') }}
),

uber_repeats as (
    select
        inbox_id,
        service,
        ordered_at_utc
    from orders
    where service in ('ride', 'eats')
    group by inbox_id, service, ordered_at_utc
    having count(*) > 1
),

glovo_repeats as (
    select
        earlier.inbox_id,
        earlier.service,
        earlier.ordered_at_utc
    from orders as earlier
    inner join orders as later
        on
            earlier.inbox_id = later.inbox_id
            and earlier.merchant_key = later.merchant_key
            and earlier.amount = later.amount
            and earlier.currency = later.currency
            and earlier.order_id != later.order_id
            and earlier.ordered_at_utc <= later.ordered_at_utc
            and epoch(later.ordered_at_utc) - epoch(earlier.ordered_at_utc)
            <= 3 * 60 * 60
    where earlier.service = 'glovo' and later.service = 'glovo'
),

final as (
    select * from uber_repeats
    union all
    select * from glovo_repeats
)

select * from final
