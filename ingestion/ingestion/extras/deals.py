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



def convertHubspotStages(
    stage: str 

) -> int:

    match stage:
        case 'appointmentscheduled':
            return 1
        case 'qualifiedtobuy':
            return 2
        case 'presentationscheduled':
            return 3
        case 'decisionmakerboughtin':
            return 4
        case 'contractsent':
            return 5
        case 'closedwon':
            return 6
        case 'closedlost':
            return 0




# add an external id (contact or company)

def getHubspotDeals() -> list:
    
    hubspotResults = [ _handle_response(response) for response in run_hubspot()]


    dealData = getData(hubspotResults[2])


    return [ {
            'id': toUUID(data.get('hs_object_id')),
            'deal_name': data.get('dealname', None),
            'amount': data.get('amount', None),
            'amount_usd': data.get('amount', None),
            'stage': convertHubspotStages(data.get('dealstage', None)),
            'expected_close_date': data.get('closedate', None),
            'close_date': data.get('hs_closed_deal_close_date', None) if data.get('hs_closed_deal_close_date', None) != '0' or None else None ,
            'is_closed': data.get('hs_is_closed', None),
            'is_won': data.get('hs_is_closed_won', None),
            'last_updated': data.get('createdate'),
            'date_created': data.get('hs_lastmodifieddate'),
            'data_source': 'hubspot'
            }

            for data in dealData ]



pretty_print(getHubspotDeals())