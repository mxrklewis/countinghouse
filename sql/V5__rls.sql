-- =====================================================================================
-- 004 row level security. every tenant table only exposes rows where
--      tenant_id = current_setting('app.tenant_id')
-- the app sets that per transaction (db/session.py: tenant_tx). FORCE applies it to the table
-- owner too; superusers still bypass, so the app must connect with a normal role.
-- =====================================================================================

DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'stripe_connections', 'sync_state', 'pipeline_runs',

        'accounts', 
        'customers', 
        'charges', 
        'invoices',
        'subscriptions', 
        'subscription_items',

        'revenue_health_daily', 'payment_health_daily', 'churn_risk_daily',
        'account_health_daily', 
        
        'mrr_movements_daily', 'portfolio_metrics_daily', 'cohort_retention',
        'alerts'
    ]
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
        EXECUTE format(
            'CREATE POLICY tenant_isolation ON %I
                 USING      (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid)
                 WITH CHECK (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid)',
            t
        );
    END LOOP;
END
$$;
