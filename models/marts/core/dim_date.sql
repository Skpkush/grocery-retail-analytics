-- One row per calendar day of 2017.

{%- set first_day = modules.datetime.date.fromisoformat(var('data_start_date')) %}
{%- set day_count = (modules.datetime.date.fromisoformat(var('data_end_date')) - first_day).days + 1 %}

with days as (
    select cast({{ add_days("cast('" ~ var('data_start_date') ~ "' as date)", 'g.n') }} as date) as date_day
    from {{ integer_series(0, day_count) }} as g
)

select
    cast(date_day as date)                                                  as date_key,
    -- Retail week 1 is the partial week ending Sunday 1 Jan; weeks start Monday.
    cast(floor({{ days_between("cast('2016-12-26' as date)", 'date_day') }} / 7.0) + 1 as int)
                                                                            as retail_week,
    cast({{ week_start_monday('date_day') }} as date)                       as week_start,
    cast({{ date_part_of('month', 'date_day') }} as int)                   as month_number,
    {{ month_label('date_day') }}                                           as month_name,
    cast({{ date_part_of('quarter', 'date_day') }} as int)                 as quarter_number,
    concat('Q', {{ date_part_of('quarter', 'date_day') }}, ' ', {{ date_part_of('year', 'date_day') }})
                                                                            as quarter_name,
    {{ iso_day_of_week('date_day') }}                                       as day_of_week,
    {{ day_label('date_day') }}                                             as day_name,
    case date_day
        when cast('2017-02-05' as date) then 'Super Bowl'
        when cast('2017-04-16' as date) then 'Easter'
        when cast('2017-05-29' as date) then 'Memorial Day'
        when cast('2017-07-04' as date) then 'Independence Day'
        when cast('2017-09-04' as date) then 'Labor Day'
        when cast('2017-11-23' as date) then 'Thanksgiving'
        when cast('2017-12-25' as date) then 'Christmas'
    end                                                                     as holiday_name
from days
