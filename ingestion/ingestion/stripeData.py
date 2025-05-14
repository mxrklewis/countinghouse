
from ingestion.stripe_.main import getStripeData
from ingestion.utilities import saveEntityToDb

from extras import pretty_print



CONFIGS = [
    {'category': 'transactions', 'tablename': 'raw_transactions'},
    {'category': 'customers', 'tablename': 'raw_customers'},
    {'category': 'subscriptions', 'tablename': 'subscriptions'},
]



for config in CONFIGS:

    # get data
    data = getStripeData(config['category'])

    # save to database
    response = saveEntityToDb(
        entityData = data,
        tablename = config['tablename']
    )

    pretty_print(response)