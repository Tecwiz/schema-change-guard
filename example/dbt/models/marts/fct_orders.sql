select
    order_id,
    customer_id,
    max(case when event_type = 'paid' then event_time end)    as paid_at,
    max(case when event_type = 'shipped' then event_time end) as shipped_at,
    max(amount)                                               as amount
from {{ ref('stg_order_events') }}
group by order_id, customer_id
