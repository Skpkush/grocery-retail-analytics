{#
    count_within_limit: a known source limitation, tolerated up to a ceiling (R2-02).

    Returns the rows that show the limitation (all rows of the model, or those
    matching `condition`). dbt counts them, or applies the test's fail_calc, and
    the test warns when the count is above max_count. It never fails the build:
    the ceiling makes growth visible, and the data quality report
    (src/retail/quality.py) shows the count and the ceiling for each check.

    Usage, in a model's data_tests:
      - count_within_limit:
          name: orphan_lines_within_limit
          arguments:
            max_count: 10000
            condition: "is_merch = 1 and units = 0"    # optional, portable SQL
          config:
            fail_calc: "coalesce(sum(source_rows - 1), 0)"   # optional
            meta: {dq_check: ..., description: ...}
#}
{% test count_within_limit(model, max_count, condition=none) %}
{{ config(severity='warn', warn_if='>' ~ max_count) }}

select *
from {{ model }}
{%- if condition %}
where {{ condition }}
{%- endif %}

{% endtest %}
