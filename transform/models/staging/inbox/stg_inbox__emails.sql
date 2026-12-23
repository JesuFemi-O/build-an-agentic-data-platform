-- A list of every email with no personal data: the key, the sender group and
-- the send time. Bodies, sender and subject stay in `raw`.
with

emails as (
    select * from {{ source('inbox', 'emails') }}
),

final as (
    select
        inbox_id,
        message_id,
        sender_group,
        -- The RFC 2822 `Date` header, without a trailing comment such as "(UTC)".
        try_strptime(
            regexp_replace(date, '\s*\([^)]*\)\s*$', ''),
            ['%a, %d %b %Y %H:%M:%S %z', '%d %b %Y %H:%M:%S %z']
        ) as sent_at
    from emails
)

select * from final
