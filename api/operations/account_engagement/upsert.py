from functools import partial
from api.database.upsertexecutors import upsert_record


ACCOUNT_ENGAGEMENT_DAILY_UPSERT_SQL = """
INSERT INTO account_engagement_daily (
    -- identifiers
    account_id,
    calculation_date,
    
    -- activity metrics
    emails_sent_count,
    emails_received_count,
    email_reply_rate,
    meetings_count,
    unique_contacts_touched,
    engagement_balance,
    opportunity_activity_ratio,
    total_touchpoints,
    activities_last_7d,
    activities_last_30d,
    days_since_last_activity,
    engagement_trend,
    
    -- transaction metrics
    transaction_count_7d,
    transaction_count_30d,
    transaction_count_90d,
    transaction_value_7d,
    transaction_value_30d,
    transaction_value_90d,
    avg_transaction_size,
    days_since_last_transaction,
    days_since_first_transaction,
    transaction_trend,
    payment_success_rate,
    payment_pending_rate,
    payment_failed_rate,
    
    -- scores
    engagement_score,
    account_health_score,
    composite_score,
    
    -- classification
    is_ghost_risk,
    is_health_risk,
    account_status,
    
    -- metadata
    created_date,
    updated_date

) VALUES (
    
    -- identifiers
    :account_id,
    :calculation_date,
    
    -- activity metrics
    :emails_sent_count,
    :emails_received_count,
    :email_reply_rate,
    :meetings_count,
    :unique_contacts_touched,
    :engagement_balance,
    :opportunity_activity_ratio,
    :total_touchpoints,
    :activities_last_7d,
    :activities_last_30d,
    :days_since_last_activity,
    :engagement_trend,
    
    -- transaction metrics
    :transaction_count_7d,
    :transaction_count_30d,
    :transaction_count_90d,
    :transaction_value_7d,
    :transaction_value_30d,
    :transaction_value_90d,
    :avg_transaction_size,
    :days_since_last_transaction,
    :days_since_first_transaction,
    :transaction_trend,
    :payment_success_rate,
    :payment_pending_rate,
    :payment_failed_rate,
    
    -- scores
    :engagement_score,
    :account_health_score,
    :composite_score,
    
    -- classification
    :is_ghost_risk,
    :is_health_risk,
    :account_status,
    
    -- metadata
    :created_date,
    :updated_date
)

ON CONFLICT (account_id, calculation_date)
DO UPDATE SET
    
    -- activity metrics
    emails_sent_count = EXCLUDED.emails_sent_count,
    emails_received_count = EXCLUDED.emails_received_count,
    email_reply_rate = EXCLUDED.email_reply_rate,
    meetings_count = EXCLUDED.meetings_count,
    unique_contacts_touched = EXCLUDED.unique_contacts_touched,
    engagement_balance = EXCLUDED.engagement_balance,
    opportunity_activity_ratio = EXCLUDED.opportunity_activity_ratio,
    total_touchpoints = EXCLUDED.total_touchpoints,
    activities_last_7d = EXCLUDED.activities_last_7d,
    activities_last_30d = EXCLUDED.activities_last_30d,
    days_since_last_activity = EXCLUDED.days_since_last_activity,
    engagement_trend = EXCLUDED.engagement_trend,
    
    -- transaction metrics
    transaction_count_7d = EXCLUDED.transaction_count_7d,
    transaction_count_30d = EXCLUDED.transaction_count_30d,
    transaction_count_90d = EXCLUDED.transaction_count_90d,
    transaction_value_7d = EXCLUDED.transaction_value_7d,
    transaction_value_30d = EXCLUDED.transaction_value_30d,
    transaction_value_90d = EXCLUDED.transaction_value_90d,
    avg_transaction_size = EXCLUDED.avg_transaction_size,
    days_since_last_transaction = EXCLUDED.days_since_last_transaction,
    days_since_first_transaction = EXCLUDED.days_since_first_transaction,
    transaction_trend = EXCLUDED.transaction_trend,
    payment_success_rate = EXCLUDED.payment_success_rate,
    payment_pending_rate = EXCLUDED.payment_pending_rate,
    payment_failed_rate = EXCLUDED.payment_failed_rate,
    
    -- scores
    engagement_score = EXCLUDED.engagement_score,
    account_health_score = EXCLUDED.account_health_score,
    composite_score = EXCLUDED.composite_score,
    
    -- classification
    is_ghost_risk = EXCLUDED.is_ghost_risk,
    is_health_risk = EXCLUDED.is_health_risk,
    account_status = EXCLUDED.account_status,
    
    -- metadata (preserve created_date, update updated_date)
    updated_date = EXCLUDED.updated_date;

"""


account_engagement_upsert = partial(
    upsert_record,
    sql=ACCOUNT_ENGAGEMENT_DAILY_UPSERT_SQL,
    entity_name="account_engagement_daily"
)

account_engagement_upsert.__name__ = "account_engagement_upsert"