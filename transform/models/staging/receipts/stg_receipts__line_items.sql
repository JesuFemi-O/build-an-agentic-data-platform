-- Gives each receipt line the business key of its receipt. The join on
-- `_dlt_parent_id` happens here once, because `_dlt_id` changes on every run.
with

line_items as (
    select * from {{ source('receipts', 'parsed_receipts__line_items') }}
),

receipts as (
    select * from {{ source('receipts', 'parsed_receipts') }}
),

joined as (
    select
        receipts.inbox_id,
        receipts.message_id,
        line_items._dlt_list_idx + 1 as line_number,
        nullif(trim(line_items.name), '') as item_name,
        line_items.quantity,
        line_items.total as line_total
    from line_items
    inner join receipts
        on line_items._dlt_parent_id = receipts._dlt_id
),

final as (
    select
        *,
        line_total / nullif(quantity, 0) as unit_price
    from joined
)

select * from final
