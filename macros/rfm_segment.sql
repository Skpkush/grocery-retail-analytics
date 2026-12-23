{#
    RFM segment rules, defined once. Used by mart_rfm_segments (the year as of
    1 Jan 2018) and fct_household_rfm_monthly (each month-end), so a segment
    means the same thing in both.
#}
{% macro rfm_segment(r_score, f_score, m_score) -%}
    case
        when {{ r_score }} is null or {{ f_score }} is null or {{ m_score }} is null then null
        when {{ r_score }} >= 4 and {{ f_score }} >= 4 and {{ m_score }} >= 4 then '1. Champions'
        when {{ r_score }} >= 3 and {{ f_score }} >= 3 then '2. Loyal'
        when {{ r_score }} <= 2 and {{ f_score }} >= 3 then '3. At risk'
        when {{ r_score }} >= 4 and {{ f_score }} <= 2 then '4. New / occasional'
        when {{ r_score }} <= 2 and {{ f_score }} <= 2 then '5. Lapsed'
        else '6. Needs attention'
    end
{%- endmacro %}
