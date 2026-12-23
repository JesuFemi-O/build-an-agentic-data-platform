-- A list of every email with no personal data: the key, the sender group and
-- the send time. Bodies, sender and subject stay in `raw`.
with

emails as (
    select * from {{ source('inbox', 'emails') }}
),

-- The RFC 2822 `Date` header, without a trailing comment such as "(UTC)".
-- `GMT`, `UT` and `UTC` become `+0000`, so one `%z` format reads them all.
headers as (
    select
        inbox_id,
        message_id,
        sender_group,
        regexp_replace(
            regexp_replace(date, '\s*\([^)]*\)\s*$', ''),
            '\s+(GMT|UTC|UT)$',
            ' +0000'
        ) as date_header
    from emails
),

final as (
    select
        inbox_id,
        message_id,
        sender_group,
        -- The same shapes that `email.utils.parsedate_to_datetime` reads in
        -- the parser router: with or without a weekday and seconds.
        try_strptime(
            date_header,
            [
                '%a, %d %b %Y %H:%M:%S %z',
                '%d %b %Y %H:%M:%S %z',
                '%a, %d %b %Y %H:%M %z',
                '%d %b %Y %H:%M %z'
            ]
        ) as sent_at
    from headers
)

select * from final
