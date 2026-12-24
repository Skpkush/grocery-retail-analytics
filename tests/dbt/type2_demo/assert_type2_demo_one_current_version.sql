-- R2-03 demo: every household in the Type 2 history has exactly one current
-- version (valid_to = 9999-12-31): none means its history was closed, two mean
-- it has two records at once. Enabled with the demo only.
{{ config(enabled=var('type2_demo', false), tags=['type2_demo']) }}

select
    household_id,
    sum(case when valid_to = cast('9999-12-31' as {{ timestamp_type() }}) then 1 else 0 end) as current_versions
from {{ ref('snap_household_history_demo') }}
group by household_id
having sum(case when valid_to = cast('9999-12-31' as {{ timestamp_type() }}) then 1 else 0 end) <> 1
