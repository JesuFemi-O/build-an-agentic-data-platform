"""Stand-ins for the dbt_utils macros that our models call, for sqlfluff only.

sqlfluff renders models with plain Jinja, without dbt packages. Each function
returns SQL of the same shape, so sqlfluff can parse the model.
"""


def generate_surrogate_key(columns: list[str]) -> str:
    """Return an md5 call over the columns, like the real macro."""
    return "md5(concat_ws('-', " + ", ".join(columns) + "))"
