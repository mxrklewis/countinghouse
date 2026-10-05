"""
python scripts/seed_brightdesk.py   ->   the BrightDesk sample tenant (docs/00-example-tenant-profile.md), end to end.

    python scripts/seed_brightdesk.py                       # sample day 2026-11-06, the day every example uses
    python scripts/seed_brightdesk.py --as-of today         # same story, relative to today ("24 days" stays true)
    python scripts/seed_brightdesk.py --export-json out/    # also dump the stripe objects as readable json
    python scripts/seed_brightdesk.py --no-snapshots        # ingestion + accounts only (fast)

Needs: migrations applied (python -m app.db.migrate) and the usual .env. Re-running wipes and rebuilds this one tenant.
"""

import argparse
import sys

from datetime import date, datetime, timezone

from app.core.logging import configure_logging
from app.dev import brightdesk as bd
from app.dev.brightdesk_seed import print_report, seed_brightdesk



def _day(value: str) -> date:
    return datetime.now(timezone.utc).date() if value == 'today' else date.fromisoformat(value)



if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--as-of', type=_day, default=bd.DEFAULT_AS_OF, help='the "today" of the data: YYYY-MM-DD or "today" (default 2026-11-06)')
    p.add_argument('--tenant-id', default=bd.TENANT_ID)
    p.add_argument('--snapshot-days', type=int, default=365, help='days of daily snapshots before as-of (max 400)')
    p.add_argument('--alert-days', type=int, default=14, help='days of alerts to generate, ending on as-of')
    p.add_argument('--customers', type=int, default=200, help='size of the long tail (the six cast customers are extra)')
    p.add_argument('--seed', type=int, default=2026)
    p.add_argument('--no-snapshots', action='store_true')
    p.add_argument('--no-reset', action='store_true', help='do not wipe the tenant first (fails if it already has data)')
    p.add_argument('--export-json', metavar='DIR')
    a = p.parse_args()


    configure_logging()

    res = seed_brightdesk(a.tenant_id, as_of=a.as_of, snapshot_days=a.snapshot_days, alert_days=a.alert_days,
                          reset=not a.no_reset, seed=a.seed, n_tail=a.customers, snapshots=not a.no_snapshots,
                          export_json=a.export_json)
    
    d = res['data']

    print(f"\nBrightDesk seeded  ·  sample day {res['as_of']}  ·  tenant {res['tenant_id']}")
    print(f"  stripe objects : {len(d.customers)} customers, {len(d.subscriptions)} subscriptions, {len(d.invoices)} invoices, {len(d.charges)} charges, {len(d.events)} events")
    print(f"  accounts       : {res['accounts']['accounts']} grouped by email domain, then 1 manual override on top (2 customers moved into it)")

   
    if 'snapshots' in res:
        s = res['snapshots']
        print(f"  snapshots      : {s['dates']} days ({s['first']} -> {s['last']}), {s['cohort_rows']} cohort rows")
        print(f"  alerts today   : {res['alerts']['alerts']}  {res['alerts']['by_severity']}")
        print(f"  run history    : {res['history']['runs']} pipeline runs")
        print('\nChecks against the tenant profile:')
       
        ok = print_report(res['checks'])
        
        print(f"\ntry:  curl -H \"X-API-Key: $ADMIN_API_KEY\" -H \"X-Tenant-ID: {res['tenant_id']}\" localhost:8000/reporting/portfolio")
        print('note: the stored Stripe key is fake, so use {"ingest": false} on POST /operations/run/daily')
        
        sys.exit(0 if ok else 1)
