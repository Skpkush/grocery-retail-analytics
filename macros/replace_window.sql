{#
    Incremental strategy `replace_window`: replace every row from the window
    start onwards, not only the keys present in the new batch.

    dbt's delete+insert deletes only the unique_key values found in the new
    batch. A day (or week) withdrawn from a replacement delivery is in no batch,
    so its old rows stayed in the table forever (failure test F05). Here the
    window itself, not the rows in it, decides what is cleared:

      1. the model selects its source rows from window start onwards;
      2. this strategy deletes every target row from window start onwards;
      3. it inserts the new batch.

    Both steps read window start from incremental_window_start(), computed on
    the target before anything is deleted, so they always cover the same range.
    A rerun of the same delivery replaces the window with identical rows (F03).

    Model config:
      incremental_strategy = 'replace_window'
      window_column        = the column the window is on (business_date, week)
      window_lookback_days = days before the latest loaded date to reload; omit
                             for a non-date column (the latest value is reloaded)
#}

{% macro incremental_window_start(relation) -%}
    {%- set column = config.require('window_column') -%}
    {%- set lookback_days = config.get('window_lookback_days') -%}
    {%- if lookback_days %}
    (select {{ add_days('max(' ~ column ~ ')', -lookback_days) }} from {{ relation }})
    {%- else %}
    (select max({{ column }}) from {{ relation }})
    {%- endif %}
{%- endmacro %}


{% macro incremental_window_filter(relation) -%}
    {#- An empty target has no window start (NULL): reload everything (failure test F01). -#}
    ({{ incremental_window_start(relation) }} is null
     or {{ config.require('window_column') }} >= {{ incremental_window_start(relation) }})
{%- endmacro %}


{% macro get_incremental_replace_window_sql(arg_dict) -%}
    {%- set target = arg_dict['target_relation'] -%}
    {%- set batch = arg_dict['temp_relation'] -%}
    {%- set columns = get_quoted_csv(arg_dict['dest_columns'] | map(attribute='name')) -%}

    delete from {{ target }}
    where {{ config.require('window_column') }} >= {{ incremental_window_start(target) }};

    insert into {{ target }} ({{ columns }})
    select {{ columns }} from {{ batch }};
{%- endmacro %}
