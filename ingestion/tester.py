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


