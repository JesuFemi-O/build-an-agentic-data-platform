-- One row per city in the receipts, at city level only (ADR 0012). The data
-- holds no country. `country_guess` comes from the currency of the city's
-- orders, so it is a guess: a trip abroad can still show the home currency.
with

receipts as (
    select * from {{ ref('stg_receipts__parsed_receipts') }}
),

city_receipts as (
    select
        city_key,
        city_name,
        currency
    from receipts
    where city_key is not null
),

spelling_counts as (
    select
        city_key,
        city_name,
        count(*) as receipt_count
    from city_receipts
    group by city_key, city_name
),

currency_counts as (
    select
        city_key,
        currency,
        count(*) as receipt_count
    from city_receipts
    group by city_key, currency
),

-- The most common value wins. A fixed tie-break keeps rebuilds stable.
display_names as (
    select
        city_key,
        first(city_name order by receipt_count desc, city_name asc) as city_name
    from spelling_counts
    group by city_key
),

main_currencies as (
    select
        city_key,
        first(currency order by receipt_count desc, currency asc) as main_currency
    from currency_counts
    group by city_key
),

cities as (
    select
        display_names.city_key,
        display_names.city_name,
        main_currencies.main_currency
    from display_names
    inner join main_currencies
        on display_names.city_key = main_currencies.city_key
),

final as (
    select
        {{ dbt_utils.generate_surrogate_key(['city_key']) }} as city_id,
        city_key,
        city_name,
        main_currency,
        case main_currency
            when 'NGN' then 'Nigeria'
            when 'CAD' then 'Canada'
            when 'GBP' then 'United Kingdom'
            when 'MXN' then 'Mexico'
            when 'USD' then 'United States'
        end as country_guess
    from cities
)

select * from final
