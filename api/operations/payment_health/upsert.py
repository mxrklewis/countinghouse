from functools import partial
from api.database.upsertexecutors import upsert_record


PAYMENT_HEALTH_DAILY_UPSERT_SQL="""
INSERT INTO payment_health_daily (
        customer_id,
        calculation_date,
        payment_health_score,
        payment_health_classification,
        payment_success_rate_30d,
        payment_success_rate_90d,
        payment_success_rate_lifetime,
        avg_days_to_payment,
        median_days_to_payment,
        longest_payment_delay_days,
        primary_payment_method,
        payment_method_diversity_count,
        total_failures_30d,
        total_failures_lifetime,
        most_common_failure_code,
        last_failure_date,
        dunning_recovery_rate,
        avg_dunning_recovery_days,
        total_dunning_attempts,
        on_time_payment_rate,
        avg_invoice_age_days,
        created_at,
        updated_at
    ) VALUES (
        :customer_id,
        :calculation_date,
        :payment_health_score,
        :payment_health_classification,
        :payment_success_rate_30d,
        :payment_success_rate_90d,
        :payment_success_rate_lifetime,
        :avg_days_to_payment,
        :median_days_to_payment,
        :longest_payment_delay_days,
        :primary_payment_method,
        :payment_method_diversity_count,
        :total_failures_30d,
        :total_failures_lifetime,
        :most_common_failure_code,
        :last_failure_date,
        :dunning_recovery_rate,
        :avg_dunning_recovery_days,
        :total_dunning_attempts,
        :on_time_payment_rate,
        :avg_invoice_age_days,
        :created_at,
        :updated_at
    )
    ON CONFLICT (customer_id, calculation_date)
    DO UPDATE SET
        payment_health_score = EXCLUDED.payment_health_score,
        payment_health_classification = EXCLUDED.payment_health_classification,
        payment_success_rate_30d = EXCLUDED.payment_success_rate_30d,
        payment_success_rate_90d = EXCLUDED.payment_success_rate_90d,
        payment_success_rate_lifetime = EXCLUDED.payment_success_rate_lifetime,
        avg_days_to_payment = EXCLUDED.avg_days_to_payment,
        median_days_to_payment = EXCLUDED.median_days_to_payment,
        longest_payment_delay_days = EXCLUDED.longest_payment_delay_days,
        primary_payment_method = EXCLUDED.primary_payment_method,
        payment_method_diversity_count = EXCLUDED.payment_method_diversity_count,
        total_failures_30d = EXCLUDED.total_failures_30d,
        total_failures_lifetime = EXCLUDED.total_failures_lifetime,
        most_common_failure_code = EXCLUDED.most_common_failure_code,
        last_failure_date = EXCLUDED.last_failure_date,
        dunning_recovery_rate = EXCLUDED.dunning_recovery_rate,
        avg_dunning_recovery_days = EXCLUDED.avg_dunning_recovery_days,
        total_dunning_attempts = EXCLUDED.total_dunning_attempts,
        on_time_payment_rate = EXCLUDED.on_time_payment_rate,
        avg_invoice_age_days = EXCLUDED.avg_invoice_age_days,
        updated_at = CURRENT_TIMESTAMP;

"""




# easier calling of this function / wrapper
payment_health_upsert = partial(
    upsert_record,
    sql=PAYMENT_HEALTH_DAILY_UPSERT_SQL,
    entity_name="payment_health_daily"
)