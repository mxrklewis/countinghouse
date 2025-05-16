# tables are already created 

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



def getHubspotCompanies() -> list:
    
    hubspotResults = [ _handle_response(response) for response in run_hubspot()]


    companiesData = getData(hubspotResults[0])


    return [ {
            'id': toUUID(data.get('hs_object_id')),
            'name': data.get('name', None),
            'domain': data.get('domain', None),
            'phone': data.get('phone', None),
            'city': data.get('city', None),
            'country': data.get('country', None),
            'last_updated': data.get('createdate'),
            'date_created': data.get('hs_lastmodifieddate'),
            'data_source': 'hubspot'
            }

            for data in companiesData ]



pretty_print(getHubspotCompanies())