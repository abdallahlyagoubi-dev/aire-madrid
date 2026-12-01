{% macro days_in_year(year_column) -%}
    case
        when {{ year_column }} % 4 = 0
            and ({{ year_column }} % 100 <> 0 or {{ year_column }} % 400 = 0)
        then 366
        else 365
    end
{%- endmacro %}
