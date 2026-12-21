{#
    type2_demo_reset: drop the demo's Type 2 snapshot so scripts/type2_demo.py can
    replay the deliveries from the start. Touches nothing else.
      dbt run-operation type2_demo_reset

    run-operation does not commit for you: the statement opens a transaction
    (auto_begin) and the macro commits it, or the drop is rolled back on DuckDB.
#}
{% macro type2_demo_reset() %}
  {% set relation = adapter.get_relation(database=target.database, schema=target.schema,
                                         identifier='snap_household_history_demo') %}
  {% if relation %}
    {% call statement('type2_demo_reset', auto_begin=True) %}
      drop table {{ relation }}
    {% endcall %}
    {% do adapter.commit() %}
    {{ log('Dropped ' ~ relation, info=true) }}
  {% else %}
    {{ log('No snap_household_history_demo to drop', info=true) }}
  {% endif %}
{% endmacro %}
