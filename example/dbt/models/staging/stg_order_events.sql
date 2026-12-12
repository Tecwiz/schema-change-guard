{{ config(materialized='incremental', unique_key='order_id') }}

select
    payload:order_id::string            as order_id,
    payload:event_type::string          as event_type,
    payload:event_time::timestamp_ntz   as event_time,
    payload:customer.id::string         as customer_id,
    payload:customer.segment::string    as customer_segment,
    payload:amount::number(12, 2)       as amount,
    coalesce(payload:currency::string, 'GBP') as currency
from {{ source('kafka', 'order_events') }}
{% if is_incremental() %}
where event_time > (select max(event_time) from {{ this }})
{% endif %}
