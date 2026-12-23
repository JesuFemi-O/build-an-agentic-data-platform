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

cities as (
    select
        city_key,
        -- The most common spelling is the display name.
        mode(city_name) as city_name,
        mode(currency) as main_currency
    from city_receipts
    group by city_key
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
