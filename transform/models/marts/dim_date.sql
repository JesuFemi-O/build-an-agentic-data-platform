-- One row for every calendar day, from the first order to the end of this
-- year. Streaks and "days with no orders" need a row for every day, and
-- MetricFlow needs a time spine later (ADR 0015).
with

receipts as (
    select * from {{ ref('stg_receipts__parsed_receipts') }}
),

bounds as (
    select
        -- With no orders (CI), the calendar starts today.
        coalesce(min(order_date), current_date) as first_day,
        cast(date_trunc('year', current_date) + interval 1 year as date) as end_day
    from receipts
),

days as (
    select cast(unnest(range(first_day, end_day, interval 1 day)) as date) as date_day
    from bounds
),

final as (
    select
        date_day,
        year(date_day) as year,
        quarter(date_day) as quarter,
        month(date_day) as month,
        monthname(date_day) as month_name,
        strftime(date_day, '%Y-%m') as month_label,
        isodow(date_day) as day_of_week,
        dayname(date_day) as day_name,
        isodow(date_day) in (6, 7) as is_weekend
    from days
)

select * from final
