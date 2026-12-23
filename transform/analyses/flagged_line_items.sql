-- Orders whose line totals do not add up to the receipt subtotal (#93).
-- Item spend from these orders is not to be trusted. Run it with
-- `dbt compile --select flagged_line_items` and read the compiled SQL.
with

lines as (
    select * from {{ ref('int_line_items__flagged') }}
),

final as (
    select
        order_id,
        count(*) as line_count,
        sum(line_total) as line_total_sum
    from lines
    where line_items_match_subtotal = false
    group by order_id
)

select * from final
