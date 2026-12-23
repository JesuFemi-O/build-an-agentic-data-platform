-- Types and cleans the parsed receipts. Rebuilds local time (DuckDB keeps the
-- instant of a timestamptz, not its offset), so dates and hours are local.
with

receipts as (
    select * from {{ source('receipts', 'parsed_receipts') }}
),

time_zones as (
    select * from {{ ref('currency_time_zones') }}
),

renamed as (
    select
        inbox_id,
        message_id,
        service,
        parser_version,
        ordered_at as ordered_at_utc,
        amount,
        upper(currency) as currency,
        charged_amount,
        upper(charged_currency) as charged_currency,
        nullif(trim(merchant), '') as merchant_name,
        nullif(trim(city), '') as city_name,
        ordered_at_source,
        coalesce(ordered_at_source = 'email_header', false) as is_date_from_header,
        line_items_match
    from receipts
),

localised as (
    select
        renamed.*,
        time_zones.time_zone,
        timezone(time_zones.time_zone, renamed.ordered_at_utc) as ordered_at_local
    from renamed
    left join time_zones
        on renamed.currency = time_zones.currency
),

final as (
    select
        *,
        -- Keys for grouping: one spelling per merchant and city.
        regexp_replace(lower(merchant_name), '\s+', ' ', 'g') as merchant_key,
        regexp_replace(lower(city_name), '\s+', ' ', 'g') as city_key,
        cast(ordered_at_local as date) as order_date,
        hour(ordered_at_local) as order_hour_local
    from localised
)

select * from final
