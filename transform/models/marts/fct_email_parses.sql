-- One row per loaded email with its parse outcome, for data quality. It holds
-- keys, groups and reason codes only. `message_id` stays out: it can hold host names.
with

emails as (
    select * from {{ ref('stg_inbox__emails') }}
),

receipts as (
    select * from {{ ref('stg_receipts__parsed_receipts') }}
),

failures as (
    select * from {{ ref('stg_receipts__parse_failures') }}
),

joined as (
    select
        emails.inbox_id,
        emails.message_id,
        emails.sender_group,
        emails.sent_at,
        receipts.parser_version,
        failures.reason,
        receipts.message_id is not null as is_parsed,
        failures.is_skipped
    from emails
    left join receipts
        on
            emails.inbox_id = receipts.inbox_id
            and emails.message_id = receipts.message_id
    left join failures
        on
            emails.inbox_id = failures.inbox_id
            and emails.message_id = failures.message_id
),

final as (
    select
        {{ dbt_utils.generate_surrogate_key(['inbox_id', 'message_id']) }} as email_id,
        inbox_id,
        sender_group,
        -- `pending` means the `receipts` source has not run on this email yet.
        case
            when is_parsed then 'parsed'
            when is_skipped then 'skipped'
            when reason is not null then 'failed'
            else 'pending'
        end as outcome,
        reason,
        parser_version,
        cast(sent_at as date) as sent_date
    from joined
)

select * from final
