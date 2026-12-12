select
    customer_id,
    signup_date,
    lower(segment) as segment,
    loyalty_points,
    email_opt_in
from {{ source('kafka', 'customers') }}
