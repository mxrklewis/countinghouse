import time
from utilities import http_database_caller, pretty_print
from base import httpx_query_db

from ingestion.raw_sql import (
    RAW_CONTACTS, RAW_COMPANIES, RAW_DEALS, RAW_EMAILS, RAW_TRANSACTIONS,
    RAW_CUSTOMERS, SUBSCRIPTIONS, INVOICES

)

from transforms.crm.contacts.matching import contacts_matching

from transforms.payment.matching import stripe_entity_matching

from transforms.attach import attach_relevant_databases

from transforms.crm.deal_history.run import deal_stage_history_scan


from finals.report import CREATE_REPORTS_TABLE



RAW_TABLES = [RAW_CONTACTS, RAW_COMPANIES, RAW_DEALS, RAW_EMAILS, RAW_TRANSACTIONS,
              RAW_CUSTOMERS, SUBSCRIPTIONS, INVOICES
              ]


for table in RAW_TABLES:
    
    # create raw companies table
    response = http_database_caller(data=table, post=True)

    pretty_print(response)


response = http_database_caller(endpoint='/tables')

pretty_print(response)


# sleeping is necessary before long operations like matching  
time.sleep(5)



attach_relevant_databases()

time.sleep(5)


entity = 'Transactions'
response = stripe_entity_matching(entity=entity)

pretty_print(response)






returned = deal_stage_history_scan() 

pretty_print(returned)



response = httpx_query_db(CREATE_REPORTS_TABLE)

pretty_print(response)