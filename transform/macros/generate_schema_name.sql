{#
    Use the custom schema name as it is: `staging`, `intermediate`, `seeds`.
    The marts have no custom schema, so they land in `marts.main` (ADR 0034).
    The dbt default adds the target schema as a prefix (`main_staging`).
    Dev and prod use different databases, so the prefix adds nothing (ADR 0010).
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
