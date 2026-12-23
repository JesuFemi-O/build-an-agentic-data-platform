{{ config(severity='warn') }}
-- Glovo 2023 confirmations that still sit next to a matching receipt (#86).
-- The one-to-one rule keeps a confirmation when a receipt is nearer to
-- another confirmation. That can be a real second order, or a match that the
-- rule could not decide. A warning, so a human checks it and the build goes on.
with

orders as (
    select * from {{ ref('int_orders__deduplicated') }}
),

receipts as (
    select * from {{ ref('stg_receipts__parsed_receipts') }}
),

glovo_orders as (
    select
        orders.order_id,
        orders.inbox_id,
        orders.merchant_key,
        orders.amount,
        orders.currency,
        orders.ordered_at_utc,
        receipts.parser_version
    from orders
    inner join receipts
        on
            orders.inbox_id = receipts.inbox_id
            and orders.message_id = receipts.message_id
    where orders.service = 'glovo'
),

final as (
    select
        confirmations.order_id as confirmation_order_id,
        receipts_2023.order_id as receipt_order_id
    from glovo_orders as confirmations
    inner join glovo_orders as receipts_2023
        on
            confirmations.inbox_id = receipts_2023.inbox_id
            and confirmations.merchant_key = receipts_2023.merchant_key
            and confirmations.amount = receipts_2023.amount
            and confirmations.currency = receipts_2023.currency
            and abs(
                epoch(confirmations.ordered_at_utc)
                - epoch(receipts_2023.ordered_at_utc)
            ) <= 3 * 60 * 60
    where
        confirmations.parser_version = 'glovo-confirmed-2023'
        and receipts_2023.parser_version = 'glovo-receipt-2023'
)

select * from final
