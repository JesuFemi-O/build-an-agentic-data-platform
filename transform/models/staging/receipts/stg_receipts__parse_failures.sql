-- Types the emails that did not parse. `skipped` emails are not receipts
-- (promotions, account mail). The M2 parse rate leaves them out.
with

failures as (
    select * from {{ source('receipts', 'parse_failures') }}
),

final as (
    select
        inbox_id,
        message_id,
        sender_group,
        reason,
        reason = 'skipped' as is_skipped,
        parsed_at
    from failures
)

select * from final
