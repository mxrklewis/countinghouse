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




