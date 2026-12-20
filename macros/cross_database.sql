{#
    Cross-database macros (R2-01). The same models build DuckDB (local reference)
    and a Fabric Warehouse (T-SQL). Each macro dispatches on the adapter:

        adapter.dispatch('to_bool')(...)  ->  duckdb__to_bool  or  fabric__to_bool

    dbt looks for <adapter>__<name> first, then default__<name>. There is no
    default__ here on purpose: a third engine fails to compile with a clear
    "no macro" error instead of silently getting DuckDB SQL. The duckdb__
    versions reproduce the Release 1 SQL, and every DuckDB table is checked
    row for row against the Release 1 baseline (evidence/02_parity/).

    Booleans. DuckDB has a BOOLEAN type and accepts a condition anywhere a value
    goes. Fabric stores booleans as BIT (0/1) and only accepts a condition in
    WHERE, ON, HAVING and CASE WHEN, never as a value. So:
      to_bool(condition)   a condition as a column value (NULL stays NULL)
      is_true(column)      a BIT/BOOLEAN column used as a condition
      is_false(column)     its negation
      bool_literal(value)  TRUE / FALSE as a value
      any_true(condition)  aggregate: true if the condition holds on any row
#}

{# ---------- Booleans ---------- #}

{% macro to_bool(condition) -%}
    {{ return(adapter.dispatch('to_bool')(condition)) }}
{%- endmacro %}

{% macro duckdb__to_bool(condition) -%}
    ({{ condition }})
{%- endmacro %}

{% macro fabric__to_bool(condition) -%}
    {#- Three branches, so an unknown condition (NULL input) stays NULL, as in DuckDB. -#}
    cast(case when {{ condition }} then 1 when not ({{ condition }}) then 0 end as bit)
{%- endmacro %}


{% macro is_true(column) -%}
    {{ return(adapter.dispatch('is_true')(column)) }}
{%- endmacro %}

{% macro duckdb__is_true(column) -%}
    {{ column }}
{%- endmacro %}

{% macro fabric__is_true(column) -%}
    ({{ column }} = 1)
{%- endmacro %}


{% macro is_false(column) -%}
    {{ return(adapter.dispatch('is_false')(column)) }}
{%- endmacro %}

{% macro duckdb__is_false(column) -%}
    not {{ column }}
{%- endmacro %}

{% macro fabric__is_false(column) -%}
    ({{ column }} = 0)
{%- endmacro %}


{% macro bool_literal(value) -%}
    {{ return(adapter.dispatch('bool_literal')(value)) }}
{%- endmacro %}

{% macro duckdb__bool_literal(value) -%}
    {{ 'true' if value else 'false' }}
{%- endmacro %}

{% macro fabric__bool_literal(value) -%}
    cast({{ 1 if value else 0 }} as bit)
{%- endmacro %}


{% macro any_true(condition) -%}
    {{ return(adapter.dispatch('any_true')(condition)) }}
{%- endmacro %}

{% macro duckdb__any_true(condition) -%}
    bool_or({{ condition }})
{%- endmacro %}

{% macro fabric__any_true(condition) -%}
    {#- MAX over 1/0/NULL: NULL rows are ignored, as bool_or ignores them. -#}
    cast(max(case when {{ condition }} then 1 when not ({{ condition }}) then 0 end) as bit)
{%- endmacro %}


{# ---------- Types ---------- #}

{% macro string_type() -%}
    {{ return(adapter.dispatch('string_type')()) }}
{%- endmacro %}

{% macro duckdb__string_type() -%}
    varchar
{%- endmacro %}

{% macro fabric__string_type() -%}
    {#- A bare VARCHAR in a T-SQL CAST means VARCHAR(30) and truncates. 8000 is
        what the Lakehouse SQL endpoint gives string columns. -#}
    varchar(8000)
{%- endmacro %}


{% macro double_type() -%}
    {{ return(adapter.dispatch('double_type')()) }}
{%- endmacro %}

{% macro duckdb__double_type() -%}
    double
{%- endmacro %}

{% macro fabric__double_type() -%}
    float
{%- endmacro %}


{% macro timestamp_type() -%}
    {{ return(adapter.dispatch('timestamp_type')()) }}
{%- endmacro %}

{% macro duckdb__timestamp_type() -%}
    timestamp
{%- endmacro %}

{% macro fabric__timestamp_type() -%}
    datetime2(6)
{%- endmacro %}


{# ---------- Time zones ---------- #}

{% macro utc_to_local(timestamp_utc, time_zone) -%}
    {{ return(adapter.dispatch('utc_to_local')(timestamp_utc, time_zone)) }}
{%- endmacro %}

{% macro duckdb__utc_to_local(timestamp_utc, time_zone) -%}
    timezone('{{ time_zone }}', timezone('UTC', {{ timestamp_utc }}))
{%- endmacro %}

{% macro fabric__utc_to_local(timestamp_utc, time_zone) -%}
    {#- T-SQL takes Windows time zone names. Daylight saving is applied by AT TIME ZONE. -#}
    {%- set windows_names = {'America/New_York': 'Eastern Standard Time', 'UTC': 'UTC'} -%}
    {%- if time_zone not in windows_names -%}
        {{ exceptions.raise_compiler_error("utc_to_local: no Windows time zone name for " ~ time_zone) }}
    {%- endif -%}
    cast(cast({{ timestamp_utc }} as datetime2(6)) at time zone 'UTC'
         at time zone '{{ windows_names[time_zone] }}' as datetime2(6))
{%- endmacro %}


{# ---------- Dates ---------- #}

{% macro add_days(date_expression, days) -%}
    {{ return(adapter.dispatch('add_days')(date_expression, days)) }}
{%- endmacro %}

{% macro duckdb__add_days(date_expression, days) -%}
    ({{ date_expression }} + to_days(cast({{ days }} as integer)))
{%- endmacro %}

{% macro fabric__add_days(date_expression, days) -%}
    dateadd(day, {{ days }}, {{ date_expression }})
{%- endmacro %}


{% macro add_months(date_expression, months) -%}
    {{ return(adapter.dispatch('add_months')(date_expression, months)) }}
{%- endmacro %}

{% macro duckdb__add_months(date_expression, months) -%}
    ({{ date_expression }} + to_months(cast({{ months }} as integer)))
{%- endmacro %}

{% macro fabric__add_months(date_expression, months) -%}
    dateadd(month, {{ months }}, {{ date_expression }})
{%- endmacro %}


{% macro days_between(start_date, end_date) -%}
    {{ return(adapter.dispatch('days_between')(start_date, end_date)) }}
{%- endmacro %}

{% macro duckdb__days_between(start_date, end_date) -%}
    datediff('day', {{ start_date }}, {{ end_date }})
{%- endmacro %}

{% macro fabric__days_between(start_date, end_date) -%}
    datediff(day, {{ start_date }}, {{ end_date }})
{%- endmacro %}


{# A numbered part of a date: year, quarter, month or day. #}
{% macro date_part_of(part, date_expression) -%}
    {%- if part not in ['year', 'quarter', 'month', 'day'] -%}
        {{ exceptions.raise_compiler_error("date_part_of: unsupported part " ~ part) }}
    {%- endif -%}
    {{ return(adapter.dispatch('date_part_of')(part, date_expression)) }}
{%- endmacro %}

{% macro duckdb__date_part_of(part, date_expression) -%}
    extract({{ part }} from {{ date_expression }})
{%- endmacro %}

{% macro fabric__date_part_of(part, date_expression) -%}
    datepart({{ part }}, {{ date_expression }})
{%- endmacro %}


{# Monday = 1 ... Sunday = 7. 1 Jan 1900 was a Monday, so the T-SQL version does
   not depend on the session's DATEFIRST setting. #}
{% macro iso_day_of_week(date_expression) -%}
    {{ return(adapter.dispatch('iso_day_of_week')(date_expression)) }}
{%- endmacro %}

{% macro duckdb__iso_day_of_week(date_expression) -%}
    isodow({{ date_expression }})
{%- endmacro %}

{% macro fabric__iso_day_of_week(date_expression) -%}
    (datediff(day, cast('1900-01-01' as date), {{ date_expression }}) % 7 + 1)
{%- endmacro %}


{# The Monday on or before the date. #}
{% macro week_start_monday(date_expression) -%}
    {{ return(adapter.dispatch('week_start_monday')(date_expression)) }}
{%- endmacro %}

{% macro duckdb__week_start_monday(date_expression) -%}
    date_trunc('week', {{ date_expression }})
{%- endmacro %}

{% macro fabric__week_start_monday(date_expression) -%}
    dateadd(day, -(datediff(day, cast('1900-01-01' as date), {{ date_expression }}) % 7), {{ date_expression }})
{%- endmacro %}


{# 'Jan 2017'. English names on both engines (T-SQL DATENAME follows the
   session language, which is us_english on Fabric). #}
{% macro month_label(date_expression) -%}
    {{ return(adapter.dispatch('month_label')(date_expression)) }}
{%- endmacro %}

{% macro duckdb__month_label(date_expression) -%}
    strftime({{ date_expression }}, '%b %Y')
{%- endmacro %}

{% macro fabric__month_label(date_expression) -%}
    {#- DATENAME returns NVARCHAR; cast so the column type matches the contract. -#}
    cast(concat(left(datename(month, {{ date_expression }}), 3), ' ', datename(year, {{ date_expression }})) as varchar(8000))
{%- endmacro %}


{# 'Mon' ... 'Sun'. #}
{% macro day_label(date_expression) -%}
    {{ return(adapter.dispatch('day_label')(date_expression)) }}
{%- endmacro %}

{% macro duckdb__day_label(date_expression) -%}
    strftime({{ date_expression }}, '%a')
{%- endmacro %}

{% macro fabric__day_label(date_expression) -%}
    cast(left(datename(weekday, {{ date_expression }}), 3) as varchar(8000))
{%- endmacro %}


{# ---------- Number series ---------- #}

{#
    integer_series(start, stop): a derived table with one column, n, holding the
    integers start, start + 1, ..., stop - 1 (stop excluded, like Python's
    range). start and stop must be known when the model compiles. Use it as
        cross join {{ integer_series(2, 53) }} as w
#}
{% macro integer_series(start, stop) -%}
    {%- if stop <= start -%}
        {{ exceptions.raise_compiler_error("integer_series: stop (" ~ stop ~ ") must be greater than start (" ~ start ~ ")") }}
    {%- endif -%}
    {{ return(adapter.dispatch('integer_series')(start, stop)) }}
{%- endmacro %}

{% macro duckdb__integer_series(start, stop) -%}
    (select range as n from range({{ start }}, {{ stop }}))
{%- endmacro %}

{% macro fabric__integer_series(start, stop) -%}
    {#- Cross join enough 0-9 digit tables to count to stop - start. -#}
    {%- set size = stop - start -%}
    {%- set places = [] -%}
    {%- for p in range(7) -%}
        {%- if places | length == 0 and 10 ** (p + 1) >= size -%}{%- do places.append(p + 1) -%}{%- endif -%}
    {%- endfor -%}
    {%- if places | length == 0 -%}
        {{ exceptions.raise_compiler_error("integer_series: more than 10,000,000 values") }}
    {%- endif -%}
    {%- set digits = "(select 0 as d union all select 1 union all select 2 union all select 3 union all select 4 "
                     ~ "union all select 5 union all select 6 union all select 7 union all select 8 union all select 9)" -%}
    {%- set terms = [] -%}
    {%- for p in range(places[0]) -%}{%- do terms.append((10 ** p) ~ " * d" ~ p ~ ".d") -%}{%- endfor -%}
    (select {{ terms | join(' + ') }} + ({{ start }}) as n
     from {{ digits }} as d0
     {%- for p in range(1, places[0]) %}
     cross join {{ digits }} as d{{ p }}
     {%- endfor %}
     where {{ terms | join(' + ') }} < {{ size }})
{%- endmacro %}
