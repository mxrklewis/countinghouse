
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




def contacts_matching():
    # attach databases [standalone]


    # created normalized views
    contacts_response = httpx_query_db(NORMALIZED_CONTACTS)
    companies_response = httpx_query_db(NORMALIZED_COMPANIES)


    if contacts_response.get('success'):
        logger.info('✅ Normalized Contacts View Created')
    else:
        logger.info('❌ Normalized Contacts View NOT Created')

    if companies_response.get('success'):
        logger.info('✅ Normalized Companies View Created')
    else:
        logger.info('❌ Normalized Companies View NOT Created')

    
    # run batch matching || SOMETHING IS FAULTY HERE !!!!!!!!!!!!!!!
    response = run_batch_matching_api()

    if not response.get('success'):
        return {
            'status': 'failed',
            'message': '❌ Failed: Contacts could not be linked to Companies',
            'details': response
        } 

    else:
        return {
            'status': 'success',
            'message': '✅ Success: Contacts linked to Companies',
            'details': response

        }
    

# upsert contacts from matches ?