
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




    for subscription in client.v1.subscriptions.list(
            params = params
        ).auto_paging_iter():

        subscriptions.append({
            'id': toUUID(subscription.id),
            'customer_id':  toUUID(subscription.customer) if charge.customer else None,
            'status': subscription.status,
            'current_period_start': convert_timestamp(subscription.items.data[0].current_period_start),
            'current_period_end': convert_timestamp(subscription.items.data[0].current_period_end),
            'cancel_at': convert_timestamp(subscription.cancel_at),
            'clicked_canceled_at': convert_timestamp(subscription.canceled_at),
            'ended_at': convert_timestamp(subscription.ended_at),
            'trial_start': convert_timestamp(subscription.trial_start),
            'trial_end': convert_timestamp(subscription.trial_end),
            'billing_period': subscription.items.data[0].plan.interval,
            'currency': subscription.currency.upper(),
            'plan_id': subscription.items.data[0].plan.id,
            'plan_name': subscription.items.data[0].plan.nickname,
            'plan_amount': subscription.items.data[0].plan.amount,
            'plan_amount_usd': subscription.items.data[0].plan.amount,
            'collection_method': subscription.collection_method,
            'days_until_due': subscription.days_until_due,
            'quantity': subscription.items.data[0].quantity,
            'has_scheduled_changes': False if subscription.schedule is None else True,
            'data_source': 'stripe',
            'metadata': None,
            'created_at': convert_timestamp(subscription.start_date),
            'updated_at': datetime.now(timezone.utc)
        })



    
    match category:
        case 'customers':
            return customers
        
        case 'transactions':
            return charges
        
        case 'subscriptions':
            return subscriptions





# to make anything a dict - paymentIntent._to_dict_recursive()
# paymentIntent = client.v1.payment_intents.retrieve('pi_3TKQUlCfTHZaxQTb1gdvRZeD', params={"expand": ["invoice"]} )