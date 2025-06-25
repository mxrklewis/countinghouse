from functools import partial
from api.database.upsertexecutors import upsert_record


REVENUE_HEALTH_DAILY_UPSERT_SQL="""
INSERT INTO revenue_health_daily (
        customer_id,
        calculation_date,
        account_id,
        current_mrr_usd,
        current_arr_usd,
        total_revenue_30d_usd,
        total_revenue_90d_usd,
        total_revenue_lifetime_usd,
        avg_transaction_value_usd,
        transaction_count_30d,
        transaction_count_lifetime,
        active_subscription_count,
        primary_subscription_status,
        subscription_tenure_days,
        primary_billing_period,
        next_billing_date,
        days_until_next_billing,
        next_billing_amount_usd,
        revenue_health_score,
        revenue_health_classification,
        has_active_subscription,
        has_multiple_subscriptions,
        sufficient_transaction_history,
        created_at,
        updated_at
    ) VALUES (
        :customer_id,
        :calculation_date,
        :account_id,
        :current_mrr_usd,
        :current_arr_usd,
        :total_revenue_30d_usd,
        :total_revenue_90d_usd,
        :total_revenue_lifetime_usd,
        :avg_transaction_value_usd,
        :transaction_count_30d,
        :transaction_count_lifetime,
        :active_subscription_count,
        :primary_subscription_status,
        :subscription_tenure_days,
        :primary_billing_period,
        :next_billing_date,
        :days_until_next_billing,
        :next_billing_amount_usd,
        :revenue_health_score,
        :revenue_health_classification,
        :has_active_subscription,
        :has_multiple_subscriptions,
        :sufficient_transaction_history,
        :created_at,
        :updated_at
    )
    ON CONFLICT (customer_id, calculation_date)
    DO UPDATE SET
        account_id = EXCLUDED.account_id,
        current_mrr_usd = EXCLUDED.current_mrr_usd,
        current_arr_usd = EXCLUDED.current_arr_usd,
        total_revenue_30d_usd = EXCLUDED.total_revenue_30d_usd,
        total_revenue_90d_usd = EXCLUDED.total_revenue_90d_usd,
        total_revenue_lifetime_usd = EXCLUDED.total_revenue_lifetime_usd,
        avg_transaction_value_usd = EXCLUDED.avg_transaction_value_usd,
        transaction_count_30d = EXCLUDED.transaction_count_30d,
        transaction_count_lifetime = EXCLUDED.transaction_count_lifetime,
        active_subscription_count = EXCLUDED.active_subscription_count,
        primary_subscription_status = EXCLUDED.primary_subscription_status,
        subscription_tenure_days = EXCLUDED.subscription_tenure_days,
        primary_billing_period = EXCLUDED.primary_billing_period,
        next_billing_date = EXCLUDED.next_billing_date,
        days_until_next_billing = EXCLUDED.days_until_next_billing,
        next_billing_amount_usd = EXCLUDED.next_billing_amount_usd,
        revenue_health_score = EXCLUDED.revenue_health_score,
        revenue_health_classification = EXCLUDED.revenue_health_classification,
        has_active_subscription = EXCLUDED.has_active_subscription,
        has_multiple_subscriptions = EXCLUDED.has_multiple_subscriptions,
        sufficient_transaction_history = EXCLUDED.sufficient_transaction_history,
        updated_at = CURRENT_TIMESTAMP;

"""



# easier calling of this function / wrapper
revenue_health_upsert = partial(
    upsert_record,
    sql=REVENUE_HEALTH_DAILY_UPSERT_SQL,
    entity_name="revenue_health_daily"
)