
import httpx
import logging


from base import httpx_attach_db, httpx_query_db
from extras import _handle_response

from transforms.payment.setup import (
    NORMALIZED_TRANSACTIONS, 
    FINALIZED_COMPANIES,
    FINALIZED_CONTACTS,
    FINALIZED_DEALS
)



MATCHING_URL = 'http://localhost:8001'



logger = logging.getLogger('initialize-transaction-matching')




# ENTITIES = transactions | customers

def run_stripe_entity_batch_matching_api(entity): 
    # run matching API

    payload = {
        'entity_type': entity,
        'limit': 1000,
        'min_confidence': 0.4,
        'auto_accept_threshold': 0.9
    }

    url = f'{MATCHING_URL}/matching/stripe/batch'

    response = httpx.post(url, json=payload)


    return _handle_response(response)



