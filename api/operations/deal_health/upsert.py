from functools import partial
from api.database.upsertexecutors import upsert_record


DEAL_HEALTH_DAILY_UPSERT_SQL = """
INSERT INTO deal_health_daily (
    opportunity_id,
    calculation_date,
    account_id,
    current_stage,
    deal_amount_usd,
    expected_close_date,
    days_since_created,
    days_to_expected_close,
    stage_duration_days,
    stage_duration_percentile,
    has_regressed,
    activities_last_7_days,
    activities_last_30_days,
    opp_specific_activity_count,
    days_since_last_activity,
    activity_attribution_confidence,
    total_transacted_amount_usd,
    transaction_fulfillment_rate,
    transactions_last_30_days,
    forecast_stability_score,
    close_date_slip_days,
    health_score,
    risk_level,
    stage_velocity_score,
    engagement_momentum,
    data_completeness_score,
    is_stalled,
    is_at_risk,
    needs_attention,
    created_at,
    updated_at

) VALUES (
    :opportunity_id,
    :calculation_date,
    :account_id,
    :current_stage,
    :deal_amount_usd,
    :expected_close_date,
    :days_since_created,
    :days_to_expected_close,
    :stage_duration_days,
    :stage_duration_percentile,
    :has_regressed,
    :activities_last_7_days,
    :activities_last_30_days,
    :opp_specific_activity_count,
    :days_since_last_activity,
    :activity_attribution_confidence,
    :total_transacted_amount_usd,
    :transaction_fulfillment_rate,
    :transactions_last_30_days,
    :forecast_stability_score,
    :close_date_slip_days,
    :health_score,
    :risk_level,
    :stage_velocity_score,
    :engagement_momentum,
    :data_completeness_score,
    :is_stalled,
    :is_at_risk,
    :needs_attention,
    :created_at,
    :updated_at
)

ON CONFLICT (opportunity_id, calculation_date)
DO UPDATE SET
    account_id = EXCLUDED.account_id,
    current_stage = EXCLUDED.current_stage,
    deal_amount_usd = EXCLUDED.deal_amount_usd,
    expected_close_date = EXCLUDED.expected_close_date,
    days_since_created = EXCLUDED.days_since_created,
    days_to_expected_close = EXCLUDED.days_to_expected_close,
    stage_duration_days = EXCLUDED.stage_duration_days,
    stage_duration_percentile = EXCLUDED.stage_duration_percentile,
    has_regressed = EXCLUDED.has_regressed,
    activities_last_7_days = EXCLUDED.activities_last_7_days,
    activities_last_30_days = EXCLUDED.activities_last_30_days,
    opp_specific_activity_count = EXCLUDED.opp_specific_activity_count,
    days_since_last_activity = EXCLUDED.days_since_last_activity,
    activity_attribution_confidence = EXCLUDED.activity_attribution_confidence,
    total_transacted_amount_usd = EXCLUDED.total_transacted_amount_usd,
    transaction_fulfillment_rate = EXCLUDED.transaction_fulfillment_rate,
    transactions_last_30_days = EXCLUDED.transactions_last_30_days,
    forecast_stability_score = EXCLUDED.forecast_stability_score,
    close_date_slip_days = EXCLUDED.close_date_slip_days,
    health_score = EXCLUDED.health_score,
    risk_level = EXCLUDED.risk_level,
    stage_velocity_score = EXCLUDED.stage_velocity_score,
    engagement_momentum = EXCLUDED.engagement_momentum,
    data_completeness_score = EXCLUDED.data_completeness_score,
    is_stalled = EXCLUDED.is_stalled,
    is_at_risk = EXCLUDED.is_at_risk,
    needs_attention = EXCLUDED.needs_attention,
    updated_at = EXCLUDED.updated_at;
"""


# easier calling of this function / wrapper
deal_health_upsert = partial(
    upsert_record,
    sql=DEAL_HEALTH_DAILY_UPSERT_SQL,
    entity_name="deal_health_daily"
)

deal_health_upsert.__name__ = "deal_health_upsert"