import httpx
from extras import _handle_response, serialize_for_json
import os
from dotenv import load_dotenv

load_dotenv()

# /proxy/account_id/path
# hubspot: dab7f300-dedb-4d28-8c98-9c1a0613e9b4
# accountid: f73c8ffd-6c43-49a9-ae06-1047fc8a97f6


OAUTH_VAULT_API_KEY = os.environ.get('OAUTH_VAULT_API_KEY')


oauthUrl = 'http://localhost:8000/proxy/f73c8ffd-6c43-49a9-ae06-1047fc8a97f6'

headers = {
    'X-API-Key': OAUTH_VAULT_API_KEY
}

# uses APP API Key not Admin ! 
# or httpx.get(url, headers=headers)


baseUrl = f'{oauthUrl}/crm/objects/2026-03/'


# no spaces (extra params)

companyParams = {
    'properties': 'name,domain,phone,city,country'
}

contactParams = {
    'properties': 'company,phone,city,email,country,jobtitle,jobfunction'
}

dealParams = {
    'properties': '''
                    dealname,amount,dealstage,closedate,deal_currency_code,hs_closed_deal_close_date,
                    hs_is_closed,hs_is_closed_won
                '''
}




def run_hubspot():
    with httpx.Client(headers=headers) as client:

        companyResults = client.get(baseUrl + '/companies', params=companyParams)
        
        contactResults = client.get(baseUrl + '/contacts', params=contactParams)

        dealResults = client.get(baseUrl + '/deals', params=dealParams)

    return companyResults, contactResults, dealResults









"""
MORE UTILITIES
"""

def getHubspotProperties():

    propertiesUrl =f'{oauthUrl}/crm/v3/properties/deals'

    return httpx.get(
        url=propertiesUrl, 
        headers=headers
    )



def getDealAssociationsPerSector(
        dealId: str,
        sector: str
):

    propertiesUrl =f'{oauthUrl}/crm/v3/objects/deals/{dealId}/associations/{sector}'

    response = httpx.get(
            url=propertiesUrl, 
            headers=headers
        )
    
    associationData = _handle_response(response)

    associations = associationData.get('data', {}).get('results', [])

    if not associations:
        return None
    
    else:
        return [ 
            {'id': association['id'], 
             'type': 'contact' if association['type'] == 'deal_to_contact' else 'company'}
                
            for association in associations]
    



def getDealAssociations(
    dealId: str
):
    
    responses = []
    
    for sector in ['contacts', 'companies']:
        responses.append(getDealAssociationsPerSector(dealId, sector))

    return responses