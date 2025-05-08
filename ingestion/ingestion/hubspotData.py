# tables are already created 

from ingestion.hubspot.start import run_hubspot
from ingestion.utilities import toUUID, saveEntityToDb

from extras import _handle_response, pretty_print


def getData(
    hubspotData: dict

) -> list:
    
    results = hubspotData.get('data', {}).get('results', [])

    if not results:
        return []
    
    else:
        return [ result.get('properties', {}) for result in results ]
    




