-- One row per merchant in a city on a service. A chain in two cities is two
-- merchants. Rides have no merchant, so no ride row is here.
with

receipts as (
    select * from {{ ref('stg_receipts__parsed_receipts') }}
),

merchant_receipts as (
    select
        service,
        merchant_key,
        city_key,
        merchant_name
    from receipts
    where service != 'ride' and merchant_key is not null
),

spelling_counts as (
    select
        service,
        merchant_key,
        city_key,
        merchant_name,
        count(*) as receipt_count
    from merchant_receipts
    group by service, merchant_key, city_key, merchant_name
),

merchants as (
    select
        service,
        merchant_key,
        city_key,
        -- The most common spelling wins. A fixed tie-break keeps rebuilds stable.
        first(merchant_name order by receipt_count desc, merchant_name asc) as merchant_name
    from spelling_counts
    group by service, merchant_key, city_key
),

final as (
    select
        {{ dbt_utils.generate_surrogate_key(['service', 'merchant_key', 'city_key']) }}
            as merchant_id,
        service,
        merchant_key,
        merchant_name,
        case
            when city_key is not null
                then {{ dbt_utils.generate_surrogate_key(['city_key']) }}
        end as city_id
    from merchants
)

select * from final
