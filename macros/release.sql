{#
    Release gating (R2-05, failure scenario F09).

    A release builds and tests the whole project in a staging schema, and only a
    clean build is promoted to the live schema that Power BI and the app read:

      1. dbt build --vars '{release_stage: true}'
         every model, seed and snapshot goes to <schema>_staging (generate_schema_name
         below), and every test runs there. The live schema is not touched.
      2. dbt run-operation promote_release --args '{release_id: ...}'
         only after step 1 passed: in ONE transaction, each table in the live
         schema is replaced by its staged copy and the release is logged. A failure
         part-way rolls the whole promotion back, so the live schema always holds
         one complete release: the last good one.

    src/retail/release.py runs the steps; docs/recovery.md describes recovery.

    Rehearsal only (tests and R2-08): --vars '{release_fault_after: N}' makes the
    promotion fail on purpose after N tables have been replaced, inside the
    transaction, to show that the live schema rolls back to the last good release.
    Views (the staging-layer stg_* models) are build-time objects: they read the
    sources directly and are not promoted.
#}

{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if var('release_stage', false) -%}
        {{ target.schema }}_staging
    {%- else -%}
        {{ custom_schema_name | trim if custom_schema_name else target.schema }}
    {%- endif -%}
{%- endmacro %}


{% macro release_relations() %}
    {#- Every table a release publishes: the table, incremental, seed and snapshot
        nodes, in name order (so the promotion order is the same on every run). -#}
    {% set names = [] %}
    {% for node in graph.nodes.values() %}
        {% if node.resource_type in ('model', 'seed', 'snapshot') and node.config.enabled
              and node.config.materialized in ('table', 'incremental', 'seed', 'snapshot') %}
            {% do names.append(node.alias or node.name) %}
        {% endif %}
    {% endfor %}
    {{ return(names | sort) }}
{% endmacro %}


{% macro drop_staged_views() %}
    {#- Fabric, staged build only (on-run-start in dbt_project.yml): drop the build
        views the last release left in <schema>_staging, one at a time, before any
        thread starts. dbt-fabric replaces an existing view by renaming it, and several
        renames at once deadlock on Fabric's catalog (first Fabric run, R2-07). Only
        this project's own views are dropped, and nothing published reads them.
        adapter.drop_relation, not plain SQL: it also updates dbt's relation cache. -#}
    {% if execute and target.type == 'fabric' and var('release_stage', false) %}
        {% for node in graph.nodes.values() %}
            {% if node.resource_type == 'model' and node.config.enabled
                  and node.config.materialized == 'view' %}
                {% set view = adapter.get_relation(database=target.database, schema=target.schema ~ '_staging',
                                                   identifier=node.alias or node.name) %}
                {% if view is not none and view.type == 'view' %}
                    {% do adapter.drop_relation(view) %}  {#- commits by itself: no transaction is open -#}
                {% endif %}
            {% endif %}
        {% endfor %}
    {% endif %}
{% endmacro %}


{% macro ensure_release_log() %}
    {% call statement('ensure_release_schema', auto_begin=False) %}
        {{ adapter.dispatch('create_schema_if_missing', 'grocery_retail')(target.schema) }}
    {% endcall %}
    {% call statement('ensure_release_log', auto_begin=False) %}
        {{ adapter.dispatch('create_release_log_if_missing', 'grocery_retail')(target.schema) }}
    {% endcall %}
{% endmacro %}


{% macro log_release(release_id, status, detail='') %}
    {#- A release that was not promoted (blocked by a test, or failed): recorded
        outside any promotion, so the attempt is visible next to the good ones. -#}
    {% do ensure_release_log() %}
    {% call statement('log_release', auto_begin=True) %}
        {{ release_log_insert(release_id, status, 0, detail) }}
    {% endcall %}
    {% do adapter.commit() %}
    {{ log('release ' ~ release_id ~ ': ' ~ status, info=true) }}
{% endmacro %}


{% macro release_log_insert(release_id, status, tables, detail) %}
    insert into {{ target.schema }}.release_log
        (release_id, status, tables_promoted, detail, logged_at)
    values ('{{ release_id }}', '{{ status }}', {{ tables }},
            '{{ (detail or '') | replace("'", "''") | truncate(3900, true, '') }}',
            {{ adapter.dispatch('utc_now', 'grocery_retail')() }})  {#- logged_at is UTC on both engines -#}
{% endmacro %}


{% macro duckdb__utc_now() %}cast(timezone('UTC', now()) as timestamp){% endmacro %}

{% macro fabric__utc_now() %}cast(sysutcdatetime() as datetime2(6)){% endmacro %}


{% macro promote_release(release_id) %}
    {% set live = target.schema %}
    {% set staged = target.schema ~ '_staging' %}
    {% set tables = release_relations() %}
    {% for name in tables %}
        {% if adapter.get_relation(database=target.database, schema=staged, identifier=name) is none %}
            {{ exceptions.raise_compiler_error('Not promoted: ' ~ staged ~ '.' ~ name ~ ' is missing. Run the staged build first.') }}
        {% endif %}
    {% endfor %}
    {% do ensure_release_log() %}
    {% set sql = adapter.dispatch('release_promotion_sql', 'grocery_retail')(
        release_id, tables, staged, live, var('release_fault_after', none)) %}
    {% if target.type == 'fabric' %}
        {#- The batch opens and commits its own transaction. -#}
        {% call statement('promote_release', auto_begin=False) %}{{ sql }}{% endcall %}
    {% else %}
        {% call statement('promote_release', auto_begin=True) %}{{ sql }}{% endcall %}
        {% do adapter.commit() %}
    {% endif %}
    {{ log('release ' ~ release_id ~ ': promoted ' ~ tables | length ~ ' tables from ' ~ staged ~ ' to ' ~ live, info=true) }}
{% endmacro %}


{% macro release_sql_preview(fault_after=none) %}
    {#- Every statement a release runs, as text, for the offline Fabric compile
        and lint (scripts/fabric_compile_offline.py). Runs nothing. -#}
    {{ adapter.dispatch('create_schema_if_missing', 'grocery_retail')(target.schema) }};
    {{ adapter.dispatch('create_release_log_if_missing', 'grocery_retail')(target.schema) }};
    {{ release_log_insert('preview', 'blocked', 0, "1 failed: it's a preview") }};
    {{ adapter.dispatch('release_promotion_sql', 'grocery_retail')(
        'preview', release_relations(), target.schema ~ '_staging', target.schema, fault_after) }}
{% endmacro %}


{# ---- DuckDB: dbt's own transaction; DDL is transactional ---- #}

{% macro duckdb__create_schema_if_missing(schema) %}
    create schema if not exists {{ schema }}
{% endmacro %}

{% macro duckdb__create_release_log_if_missing(schema) %}
    create table if not exists {{ schema }}.release_log (
        release_id varchar, status varchar, tables_promoted integer,
        detail varchar, logged_at timestamp)
{% endmacro %}

{% macro duckdb__release_promotion_sql(release_id, tables, staged, live, fault_after) %}
    {% for name in tables %}
    drop table if exists {{ live }}.{{ name }};
    create table {{ live }}.{{ name }} as select * from {{ staged }}.{{ name }};
    {% if loop.index == fault_after %}
    select error('release_fault_after: promotion stopped on purpose after {{ loop.index }} tables');
    {% endif %}
    {% endfor %}
    {{ release_log_insert(release_id, 'promoted', tables | length, staged ~ ' -> ' ~ live) }};
{% endmacro %}


{# ---- Fabric Warehouse: one T-SQL batch, its own transaction (DDL is allowed
     inside an explicit transaction). Fabric has no SET XACT_ABORT (found by the first
     Fabric run, R2-07), so CATCH rolls everything back and raises the error again ---- #}

{% macro fabric__create_schema_if_missing(schema) %}
    if not exists (select 1 from sys.schemas where name = '{{ schema }}')
        exec('create schema {{ schema }}')
{% endmacro %}

{% macro fabric__create_release_log_if_missing(schema) %}
    if object_id('{{ schema }}.release_log', 'U') is null
        create table {{ schema }}.release_log (
            release_id varchar(100), status varchar(20), tables_promoted int,
            detail varchar(4000), logged_at datetime2(6))
{% endmacro %}

{% macro fabric__release_promotion_sql(release_id, tables, staged, live, fault_after) %}
    begin try
    begin transaction;
    {% for name in tables %}
    drop table if exists {{ live }}.{{ name }};
    create table {{ live }}.{{ name }} as select * from {{ staged }}.{{ name }};
    {% if loop.index == fault_after %}
    throw 50000, 'release_fault_after: promotion stopped on purpose after {{ loop.index }} tables', 1;
    {% endif %}
    {% endfor %}
    {{ release_log_insert(release_id, 'promoted', tables | length, staged ~ ' -> ' ~ live) }};
    commit transaction;
    end try
    begin catch
    if @@trancount > 0 rollback transaction;
    throw;
    end catch
{% endmacro %}
