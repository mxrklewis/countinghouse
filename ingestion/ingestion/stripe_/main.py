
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







# next time, use pydantic here ! 
def getStripeData(
    category: str
): 

    customers = []
    charges = []
    subscriptions = []
    
    

    for customer in client.v1.customers.list(
        params = params
    ).auto_paging_iter():

        customers.append({
            'id': toUUID(customer.id),
            'purchaser_name': customer.name,
            'purchaser_email': customer.email,
            'purchaser_phone': customer.phone,
            'city': customer.address.city,
            'country': customer.address.country,
            'last_updated': convert_timestamp(customer.created), # let time be timezone aware
            'data_source': 'stripe'
            
            
        })




    for charge in client.v1.charges.list(
            params = params
        ).data:

        charges.append({
            'id': toUUID(charge.id),
            'customer_id': toUUID(charge.customer) if charge.customer else None,
            'purchaser_name': getTransactionDetails(charge.customer, 'name'),
            'purchaser_email': getTransactionDetails(charge.customer, 'email'),
            'purchaser_phone': getTransactionDetails(charge.customer, 'phone'),
            'transaction_amount': charge.amount,
            'currency': charge.currency.upper(),
            'transaction_amount_usd': charge.amount,
            'payment_status': charge.status,
            'failure_code': charge.failure_code,
            'failure_message': charge.failure_message,
            'transaction_type': 'subscription' if charge.customer is not None else 'one-time-payment',
            'payment_method': charge.payment_method_details.type,
            'approximate_location': getTransactionDetails(charge.customer, 'location'),
            'card_last_4': charge.payment_method_details.card.last4,
            'card_expiry': f'{charge.payment_method_details.card.exp_month}/{charge.payment_method_details.card.exp_year}',
            'transaction_date': convert_timestamp(charge.created),
            'last_updated': datetime.now(timezone.utc),
            'data_source': 'stripe'
        })




