select
    c.customer_id,
    c.segment,
    c.loyalty_points,
    count(o.order_id) as orders
from {{ ref('stg_customers') }} c
left join {{ ref('fct_orders') }} o using (customer_id)
group by 1, 2, 3
