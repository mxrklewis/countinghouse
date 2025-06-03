import logging

from base import httpx_query_db

from finals.accounts import CREATE_ACCOUNTS, INSERT_ACCOUNTS
from finals.contacts import CREATE_CONTACTS, INSERT_CONTACTS

from finals.opportunities import CREATE_OPPORTUNITIES, INSERT_OPPORTUNITIES
from finals.activities import CREATE_ACTIVITIES, INSERT_ACTIVITIES_FROM_TRANSACTIONS

from finals.transactions import CREATE_TRANSACTIONS, INSERT_TRANSACTIONS

from finals.customers import CREATE_CUSTOMERS, INSERT_CUSTOMERS



SECTIONS = {
    'Accounts': {
                    
                 'final': [CREATE_ACCOUNTS, INSERT_ACCOUNTS]
                },

    'Contacts': {
                 'final': [CREATE_CONTACTS, INSERT_CONTACTS]
                },

    'Opportunities': {
                       'final': [CREATE_OPPORTUNITIES, INSERT_OPPORTUNITIES]
                     },

    'Activities': {
                    'final': [CREATE_ACTIVITIES, INSERT_ACTIVITIES_FROM_TRANSACTIONS] # changed for now
                  },

    'Transactions': {
                     'final': [CREATE_TRANSACTIONS, INSERT_TRANSACTIONS]
                    },
    
    'Customers': {
                     'final': [CREATE_CUSTOMERS, INSERT_CUSTOMERS]
                 },
}


logger = logging.getLogger('initializer.coalescing')



def coalesce(
    section: str 
):
    """
    Creates the Final Tables and upserts data into them

    Handles auto capitalization
    """
    
    # capitalize the first letter for proper formatting
    section = section.capitalize()


    # get items: Format = [CREATE, UPSERT]
    FINAL_ITEMS = SECTIONS.get(section).get('final', None)  # import SECTIONS


    # checks whether final tables exists 
    if FINAL_ITEMS is None:
        logger.warning(f'no final table definition exists for the {section} section')
        
        return {
            'status': 'exit',
            'section': f'{section}'
        }


    # create final table 
    response = httpx_query_db(
        FINAL_ITEMS[0]
    )


    if response.get('success'):
        logger.info(f'✅ {section} Database Recreated')

    else:
        logger.info(f'❌ {section} Database Could NOT be Recreated')



    # upsert into table
    response = httpx_query_db(
        FINAL_ITEMS[1]
    )


    if response.get('success'):
        logger.info(f'✅ New {section} added successfully to the database')

    else:
        logger.info(f'❌ New {section} were NOT added to the database') 



    return {
            'status': 'success',
            'section': f'{section}'
        }