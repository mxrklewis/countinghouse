# tables are already created 

import httpx

from ingestion.hubspot.start import run_hubspot
from ingestion.utilities import toUUID

from extras import _handle_response, pretty_print



def getData(
    hubspotData: dict

) -> list:
    
    results = hubspotData.get('data', {}).get('results', [])

    if not results:
        return []
    
    else:
        return [ result.get('properties', {}) for result in results ]




def getHubspotContacts() -> list:
    
    hubspotResults = [ _handle_response(response) for response in run_hubspot()]


    contactData = getData(hubspotResults[1])


    return [ {
            'id': toUUID(data.get('hs_object_id')),
            'first_name': data.get('firstname', None),
            'last_name': data.get('lastname', None),
            'company': data.get('company', None),
            'phone': data.get('phone', None),
            'email': data.get('email', None),
            'title': data.get('jobtitle', None),
            'city': data.get('city', None),
            'country': data.get('country', None),
            'last_updated': data.get('createdate'),
            'date_created': data.get('lastmodifieddate'),
            'data_source': 'hubspot'
            }

            for data in contactData ]




def contactsToDb(
        contacts: list
):

    response = httpx.post(
        url = 'http://localhost:8002/database/insert/json',
        json={
            'table': 'raw_contacts',
            'data': contacts
        }
    )


    return _handle_response(response)




pretty_print(getHubspotContacts())