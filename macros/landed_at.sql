{#
    landed_at_query: when the current copy of a source table was delivered (R2-02).

    Source freshness here measures delivery, not business time. The Complete
    Journey is a fixed 2017 snapshot, so max(transaction_timestamp) would always
    be years old and the check would say nothing. What can go stale is the
    delivery: the loader is expected to land every table at least weekly
    (R2-04 schedules it on Fabric), and this query reads the time each table
    was last landed from the delivery manifest the loader writes.

      duckdb  data/landing/manifest.json (or $RETAIL_LANDING_DIR/manifest.json),
              written by `python -m retail.ingest`: {"<table>": {"landed_at": ...}}
      fabric  <lakehouse>.dbo.delivery_manifest, one row per delivery, written by
              src/retail/fabric_load.py (R2-04): table_name, landed_at (UTC)

    Used by `loaded_at_query` in models/staging/_sources.yml; rendered when
    `dbt source freshness` runs, with the source table in `source_node`.
#}
{% macro landed_at_query(table_name) %}
  {{ return(adapter.dispatch('landed_at_query', 'grocery_retail')(table_name)) }}
{% endmacro %}

{% macro duckdb__landed_at_query(table_name) %}
  {%- set manifest = env_var('RETAIL_LANDING_DIR', 'data/landing') ~ '/manifest.json' -%}
  select cast(json_extract_string(content, '$.{{ table_name }}.landed_at') as timestamptz)
  from read_text('{{ manifest }}')
{% endmacro %}

{% macro fabric__landed_at_query(table_name) %}
  {#- T-SQL needs the column named: dbt wraps this query in a CTE. -#}
  select max(landed_at) as landed_at
  from {{ env_var('FABRIC_LAKEHOUSE', 'retail_lakehouse') }}.dbo.delivery_manifest
  where table_name = '{{ table_name }}'
{% endmacro %}
