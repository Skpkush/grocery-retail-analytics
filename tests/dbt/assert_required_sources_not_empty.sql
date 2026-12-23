-- Blocking: every source the warehouse needs must contain rows.
--
-- An empty source used to build empty tables while `dbt build` still passed
-- (failure test F01). The only source allowed to be empty is one the run
-- declared as skipped in RETAIL_SKIP_TABLES (promotions on the CI data
-- pipeline), where ingest lands a placeholder and records it as one in
-- data/landing/manifest.json. Returns one row per empty required source.

{% set skipped = [] %}
{% for name in env_var('RETAIL_SKIP_TABLES', '').split(',') %}
    {% if name.strip() %}{% do skipped.append(name.strip()) %}{% endif %}
{% endfor %}
{% set sources = ['transactions', 'products', 'demographics', 'campaigns',
                  'campaign_descriptions', 'coupons', 'coupon_redemptions', 'promotions'] %}
{% set required = sources | reject('in', skipped) | list %}

{% for name in required %}
select '{{ name }}' as empty_source
from {{ source('completejourney', name) }}
having count(*) = 0
{% if not loop.last %}union all{% endif %}
{% endfor %}
