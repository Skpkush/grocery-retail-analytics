-- Power BI table Store Access (R3-03): which user may see which store, from the synthetic
-- seed rls_store_access. Hidden in the model and read only by the Store Scope role.
select user_principal_name, store_id
from {{ ref('rls_store_access') }}
