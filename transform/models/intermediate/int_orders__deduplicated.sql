-- One row per order. Some orders send two receipt emails (#86), so this model
-- drops the extra email and keeps one row per order:
--   * Glovo 2023: a `glovo-confirmed-2023` row goes when a `glovo-receipt-2023`
--     row has the same inbox, merchant, amount and currency, and an order time
--     within 3 hours. The match is one to one, and a null merchant never
--     matches. A confirmation with no receipt stays.
--   * Uber: rows with the same inbox, service and exact order time are one
--     trip. The latest email by `sent_at` stays, then the lowest `message_id`.
-- No rule joins orders across inboxes.
with

receipts as (
    select * from {{ ref('stg_receipts__parsed_receipts') }}
),

emails as (
    select * from {{ ref('stg_inbox__emails') }}
),

glovo_pairs as (
    select
        confirmations.inbox_id,
        confirmations.message_id as dropped_message_id,
        receipts_2023.message_id as kept_message_id,
        abs(
            epoch(confirmations.ordered_at_utc)
            - epoch(receipts_2023.ordered_at_utc)
        ) as gap_seconds
    from receipts as confirmations
    inner join receipts as receipts_2023
        on
            confirmations.inbox_id = receipts_2023.inbox_id
            and confirmations.merchant_key = receipts_2023.merchant_key
            and confirmations.amount = receipts_2023.amount
            and confirmations.currency = receipts_2023.currency
    where
        confirmations.parser_version = 'glovo-confirmed-2023'
        and receipts_2023.parser_version = 'glovo-receipt-2023'
),

-- One to one: a pair stays only when each side is the nearest match of the
-- other. So two confirmations never drop against one receipt.
glovo_duplicates as (
    select
        inbox_id,
        dropped_message_id,
        kept_message_id
    from glovo_pairs
    where gap_seconds <= 3 * 60 * 60
    qualify
        row_number() over (
            partition by inbox_id, dropped_message_id
            order by gap_seconds asc, kept_message_id asc
        ) = 1
        and row_number() over (
            partition by inbox_id, kept_message_id
            order by gap_seconds asc, dropped_message_id asc
        ) = 1
),

uber_receipts as (
    select
        receipts.inbox_id,
        receipts.message_id,
        receipts.service,
        receipts.ordered_at_utc,
        emails.sent_at
    from receipts
    left join emails
        on
            receipts.inbox_id = emails.inbox_id
            and receipts.message_id = emails.message_id
    where receipts.service in ('ride', 'eats')
),

uber_ranked as (
    select
        inbox_id,
        message_id,
        row_number() over trip_order as trip_rank,
        first_value(message_id) over trip_order as kept_message_id
    from uber_receipts
    window trip_order as (
        partition by inbox_id, service, ordered_at_utc
        order by sent_at desc nulls last, message_id asc
    )
),

uber_duplicates as (
    select
        inbox_id,
        message_id as dropped_message_id,
        kept_message_id
    from uber_ranked
    where trip_rank > 1
),

duplicates as (
    select * from glovo_duplicates
    union all
    select * from uber_duplicates
),

duplicate_counts as (
    select
        inbox_id,
        kept_message_id as message_id,
        count(*) as duplicate_count
    from duplicates
    group by inbox_id, kept_message_id
),

final as (
    select
        {{ dbt_utils.generate_surrogate_key(
            ['receipts.inbox_id', 'receipts.message_id']
        ) }} as order_id,
        receipts.inbox_id,
        receipts.message_id,
        receipts.service,
        receipts.ordered_at_utc,
        receipts.ordered_at_local,
        receipts.order_date,
        receipts.merchant_key,
        receipts.city_key,
        receipts.amount,
        receipts.currency,
        receipts.charged_amount,
        receipts.charged_currency,
        receipts.is_date_from_header,
        receipts.line_items_match as line_items_match_subtotal,
        coalesce(duplicate_counts.duplicate_count, 0) as duplicate_count
    from receipts
    left join duplicates
        on
            receipts.inbox_id = duplicates.inbox_id
            and receipts.message_id = duplicates.dropped_message_id
    left join duplicate_counts
        on
            receipts.inbox_id = duplicate_counts.inbox_id
            and receipts.message_id = duplicate_counts.message_id
    where duplicates.dropped_message_id is null
)

select * from final
