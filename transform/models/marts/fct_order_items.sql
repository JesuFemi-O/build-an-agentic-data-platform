-- One row per item line on a food order. Counts (quantity, top item) can use
-- every line. Item spend uses only orders whose lines add up (#93).
with

line_items as (
    select * from {{ ref('int_line_items__flagged') }}
),

orders as (
    select * from {{ ref('fct_orders') }}
),

final as (
    select
        line_items.order_id,
        line_items.line_number,
        orders.service,
        orders.order_date,
        orders.merchant_id,
        line_items.item_name,
        line_items.quantity,
        line_items.unit_price,
        line_items.line_total,
        orders.currency,
        line_items.line_total_ngn,
        line_items.line_items_match_subtotal,
        -- Null when the lines do not add up to the subtotal.
        case
            when line_items.line_items_match_subtotal is distinct from false
                then line_items.line_total_ngn
        end as item_spend_ngn
    from line_items
    inner join orders
        on line_items.order_id = orders.order_id
)

select * from final
