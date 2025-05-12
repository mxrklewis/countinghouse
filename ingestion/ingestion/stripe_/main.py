
import stripe
import os

from dotenv import load_dotenv

from datetime import datetime, timezone
from extras import pretty_print
from ingestion.utilities import toUUID


load_dotenv()


restrictedAPIKey = os.environ.get('RESTRICTED_API_KEY')

client = stripe.StripeClient(restrictedAPIKey) # StripeClient keeps each user's key isolated




params = {'limit': 100}




def convert_timestamp(
    timestamp: int | None
): 
    
    return datetime.fromtimestamp(timestamp, tz=timezone.utc) if timestamp is not None else None 



def getTransactionDetails(
    customerId: str | None,
    category: str | None = None
): 
    
    if customerId:
        customer = client.v1.customers.retrieve(customerId)
    
    else:
        customer = None

    
    match category:
        case 'name':
           return customer.name if customer else None
        
        case 'email':
           return customer.email if customer else None
        
        case 'phone':
           return customer.phone if customer else None
        
        case 'location':
            if customer:
                if customer.address.city:
                    return f'{customer.address.city},{customer.address.country}'
                else:
                    return customer.address.country
                
            else:
                return None
            
        case _ :
            return customer





