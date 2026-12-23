-- A list of every email with no personal data: the key, the sender group and
-- the send time. Bodies, sender and subject stay in `raw`.
with

emails as (
    select * from {{ source('inbox', 'emails') }}
),

-- The RFC 2822 `Date` header, without a trailing comment such as "(UTC)".
headers as (
    select
        inbox_id,
        message_id,
        sender_group,
        regexp_replace(date, '\s*\([^)]*\)\s*$', '') as date_header
    from emails
),

-- A zone name at the end (`GMT`, `Z`, `EST`, ...) becomes its offset, as in
-- `email.utils.parsedate_to_datetime`. Then one `%z` format reads them all.
zones as (
    select
        inbox_id,
        message_id,
        sender_group,
        coalesce(
            regexp_replace(date_header, '\s+[A-Z]{1,3}$', '') || ' ' || map {
                'GMT': '+0000', 'UT': '+0000', 'UTC': '+0000', 'Z': '+0000',
                'EST': '-0500', 'EDT': '-0400', 'CST': '-0600', 'CDT': '-0500',
                'MST': '-0700', 'MDT': '-0600', 'PST': '-0800', 'PDT': '-0700'
            }[regexp_extract(date_header, '\s([A-Z]{1,3})$', 1)],
            date_header
        ) as date_header
    from headers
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
    from zones
)

select * from final
