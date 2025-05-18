
import httpx
import logging


from base import httpx_query_db
from extras import _handle_response

from transforms.crm.contacts.setup import NORMALIZED_COMPANIES, NORMALIZED_CONTACTS



MATCHING_URL = 'http://localhost:8001'



logger = logging.getLogger('initialize-contact-matching')




def run_batch_matching_api():
    # run matching API

    payload = {
        'limit': 1000,
        'min_confidence': 0.4,
        'auto_accept_threshold': 0.9
    }

    url = f'{MATCHING_URL}/matching/contacts/batch'

    response = httpx.post(url, json=payload)


    return _handle_response(response)




