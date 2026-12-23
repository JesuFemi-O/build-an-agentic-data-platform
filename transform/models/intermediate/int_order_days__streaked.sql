-- Groups the days with an order into streaks of consecutive days, per year.
-- A streak that crosses New Year counts as two, one in each year.
with

orders as (
    select * from {{ ref('int_orders__converted') }}
),

order_days as (
    select distinct
        year(order_date) as year,
        order_date
    from orders
),

-- Days in one streak share the same date minus their position in the year.
grouped as (
    select
        year,
        order_date,
        order_date
        - cast(row_number() over (partition by year order by order_date asc) as integer)
            as streak_group
    from order_days
),

final as (
    select
        year,
        min(order_date) as first_day,
        max(order_date) as last_day,
        count(*) as streak_days
    from grouped
    group by year, streak_group
)

select * from final
