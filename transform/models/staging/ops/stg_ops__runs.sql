-- Run history for a later health page. The error text can quote a server
-- reply, so only a flag leaves `raw`. A run that fails before a load has no
-- `load_id`, so the key is a hash of the pipeline name and the start time.
with

runs as (
    select * from {{ source('ops', 'runs') }}
),

final as (
    select
        {{ dbt_utils.generate_surrogate_key(['pipeline_name', 'started_at']) }} as run_id,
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
