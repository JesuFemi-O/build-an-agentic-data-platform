-- The Wrapped numbers in one tall table, so the video, the Dive and the app read
-- the same rows. Orders with an email header date stay out of time-of-day metrics.
with

orders as (
    select * from {{ ref('fct_orders') }}
),

merchants as (
    select * from {{ ref('dim_merchant') }}
),

cities as (
    select * from {{ ref('dim_city') }}
),

dates as (
    select * from {{ ref('dim_date') }}
),

streaks as (
    select * from {{ ref('int_order_days__streaked') }}
),

dated_orders as (
    select
        orders.service,
        orders.order_date,
        orders.order_hour_local,
        orders.is_date_from_header,
        orders.amount_ngn,
        orders.merchant_id,
        orders.city_id,
        dates.year,
        dates.month_label
    from orders
    inner join dates
        on orders.order_date = dates.date_day
),

totals as (
    select
        year,
        'total_spent_ngn' as metric_name,
        cast(sum(amount_ngn) as double) as metric_value,
        1 as rank,
        'orders: ' || cast(count(*) as varchar) as detail
    from dated_orders
    group by year
),

service_orders as (
    select
        year,
        'orders_by_service' as metric_name,
        count(*) as metric_value,
        row_number() over (partition by year order by count(*) desc, service asc) as rank,
        service as detail
    from dated_orders
    group by year, service
),

top_merchants as (
    select
        dated_orders.year,
        'top_merchants' as metric_name,
        count(*) as metric_value,
        row_number() over (
            partition by dated_orders.year
            order by count(*) desc, sum(dated_orders.amount_ngn) desc, merchants.merchant_name asc
        ) as rank,
        merchants.merchant_name as detail
    from dated_orders
    inner join merchants
        on dated_orders.merchant_id = merchants.merchant_id
    group by dated_orders.year, merchants.merchant_id, merchants.merchant_name
    qualify rank <= 5
),

top_city as (
    select
        dated_orders.year,
        'top_city' as metric_name,
        count(*) as metric_value,
        row_number() over (
            partition by dated_orders.year order by count(*) desc, cities.city_name asc
        ) as rank,
        cities.city_name as detail
    from dated_orders
    inner join cities
        on dated_orders.city_id = cities.city_id
    group by dated_orders.year, cities.city_id, cities.city_name
    qualify rank = 1
),

longest_streak as (
    select
        year,
        'longest_streak_days' as metric_name,
        streak_days as metric_value,
        1 as rank,
        cast(first_day as varchar) || ' to ' || cast(last_day as varchar) as detail
    from streaks
    qualify row_number() over (partition by year order by streak_days desc, first_day asc) = 1
),

late_night as (
    select
        year,
        'late_night_orders' as metric_name,
        count(*) filter (
            where not is_date_from_header and (order_hour_local >= 22 or order_hour_local < 4)
        ) as metric_value,
        1 as rank,
        'orders with no order time left out: '
        || cast(count(*) filter (where is_date_from_header) as varchar) as detail
    from dated_orders
    group by year
),

busiest_month as (
    select
        year,
        'busiest_month' as metric_name,
        count(*) as metric_value,
        1 as rank,
        month_label as detail
    from dated_orders
    group by year, month_label
    qualify row_number() over (partition by year order by count(*) desc, month_label asc) = 1
),

final as (
    select * from totals
    union all
    select * from service_orders
    union all
    select * from top_merchants
    union all
    select * from top_city
    union all
    select * from longest_streak
    union all
    select * from late_night
    union all
    select * from busiest_month
)

select * from final
