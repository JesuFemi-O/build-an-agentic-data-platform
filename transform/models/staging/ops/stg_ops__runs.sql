-- Run history for a later health page. The error text can quote a server
-- reply, so only a flag leaves `raw`.
with

runs as (
    select * from {{ source('ops', 'runs') }}
),

final as (
    select
        load_id,
        pipeline_name,
        source as source_name,
        profile,
        destination,
        status,
        started_at,
        duration_s,
        error is not null as has_error,
        rows_by_table
    from runs
)

select * from final
