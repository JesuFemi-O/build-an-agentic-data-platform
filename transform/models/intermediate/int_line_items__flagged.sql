-- Lines of the orders that survive dedupe, with the #93 flag. Lines of a
-- dropped duplicate email go. `line_total_ngn` uses the NGN per unit of the
-- receipt currency that the order paid (`amount_ngn / amount`). This equals
-- `fx_rate` when the order has no separate charged amount.
with

line_items as (
    select * from {{ ref('stg_receipts__line_items') }}
),

orders as (
    select * from {{ ref('int_orders__converted') }}
),

final as (
    select
        orders.order_id,
        line_items.line_number,
        line_items.item_name,
        line_items.quantity,
        line_items.line_total,
        line_items.unit_price,
        orders.line_items_match_subtotal,
        round(
            line_items.line_total * orders.amount_ngn / nullif(orders.amount, 0),
            2
        ) as line_total_ngn
    from line_items
    inner join orders
        on
            line_items.inbox_id = orders.inbox_id
            and line_items.message_id = orders.message_id
)

select * from final
