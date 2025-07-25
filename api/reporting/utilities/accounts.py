from uuid import UUID
from datetime import date

from typing import  Optional, Any, Dict
from api.database.initialize import execute_query, extract_intelligence_from_database


from api.schemas.reporting.account import (
    AccountReport
)

from api.schemas.reporting.sorting import (
    SortOption,
    SortDirection
)




def get_account_intelligence_per_id(
    report: AccountReport, 
    target_account_id: str, 
    scope: str = 'all'
):
    
    scopes = ['all', 'overview', 'insights', 'recommendations', 'predictions']

    if scope not in scopes:
        raise ValueError(f"Invalid scope: {scope}")
     

    for account in report.entity_intelligence:

        if account.id == target_account_id:

            if scope == 'all':
                    return account
                
            elif scope == 'overview':
                # return only specific fields
                return {
                    'id': account.id,  
                    'name': account.name,
                    'status': account.status,
                    'engagement_score': account.engagement_score,
                    'transaction_score': account.health_score,
                    'health_score': account.composite_score,
                    'overview': {} 
                }
            
            
            elif scope == 'insights':
                return account.insights
            
            elif scope == 'recommendations':
                return account.recommendations
            
            elif scope == 'predictions':
                return account.predictions


    return None





def get_account_intelligence_overview(
    report: AccountReport, 
):
    return report.portfolio_overview





def extract_account_intelligence_report(
        report_date: Optional[date] = None,
):

    report, report_date_used = extract_intelligence_from_database(
        report_type='account_intelligence', 
        report_date=report_date
    )

    if not report:
        raise ValueError(f"No reports found for date: {report_date_used}. Try using another date !")

    parsed_report = AccountReport.model_validate(report)

    return parsed_report






def get_extra_account_details(
    target_account_id: str, 
):
    
    # base selection
    base_query = """

    SELECT
        aed.account_id,
        aed.calculation_date,
        aed.emails_received_count,
        aed.days_since_last_activity,
        aed.days_since_last_transaction

        FROM account_engagement_daily aed
        WHERE account_id = :account_id

        ORDER BY calculation_date DESC
        LIMIT 1;
    """

    params = {'account_id': target_account_id}
    rows = execute_query(base_query, params)


    return [
        {
            'emails_received_today': row[2],
            'last_email': row[3], 
            'last_transaction': row[4]
        } 

        for row in rows
    ]






def get_accounts_at_risk(
    calculation_date: date,
    limit: int

):
    # base selection
    base_query = """

    SELECT
        aed.account_id,
        aed.calculation_date,
        aed.composite_score,
        aed.account_status,
        aed.is_ghost_risk,
        aed.is_health_risk,

        a.account_name

        FROM account_engagement_daily aed
        JOIN accounts a ON aed.account_id = a.id

        WHERE calculation_date = :calculation_date

            AND composite_score > 0
            AND (is_ghost_risk OR is_health_risk) -- keep in brackets

        ORDER BY composite_score ASC

        LIMIT :limit
    """

    params = {'calculation_date': calculation_date,
              'limit': limit}
    
    rows = execute_query(base_query, params)


    records = []

    for row in rows:

        low_transaction = row[4]
        low_engagement = row[5]

        if low_transaction and low_engagement:
            domain = 'Emails & Transaction Activity'
        elif low_transaction:
            domain = 'Transaction Activity'
        elif low_engagement :
            domain = 'Email Activity'

        
        record = {
            'id': row[0],
            'name': row[6],
            'health_score': row[2],
            'risk_area': domain,
            'status': row[3], 
        } 

        records.append(record)

    return records






def get_contacts(
    account_id: str,
    limit: Optional[int] = None,
    sort_by: SortOption = SortOption.DATE,
    direction: SortDirection = SortDirection.DESC,
):

    """
    Get All Accounts in the Database

    Returns a List of accounts sorted by the criteria of choice 
    """

    try:
        # base selection
        base_query = """

        SELECT
            c.id,
            c.account_id,
            c.first_name,
            c.last_name,
            c.email,
            c.phone,
            c.created_date

        FROM contacts c

        """
  
        # Dynamic Sorting Map (Allowlist Pattern)
        # this maps the safe Enum to the raw unsafe SQL fragments
        sort_logic = {
            SortOption.ID: {
                "join": "",
                "order": "ORDER BY c.id ASC" 
            },
            SortOption.DATE: {
                "join": "",
                "order": "ORDER BY c.created_date DESC" # Newest first
            },
            SortOption.ALPHA: {
                "join": "",
                "order": "ORDER BY c.first_name ASC"  # A-Z
            }
        }


        # select configuration based on user input
        config = sort_logic[sort_by]



        #===========================================================================
        # BUILD THE FINAL SQL STRING
        # whitespace handling is critical here to avoid syntax errors
        #===========================================================================
        parts = [base_query]

        params: Dict[str, Any] = {}
        

        # A. append join
        if config["join"]:
            parts.append(config["join"])
        

        # B. add where clause using conditions
        where_conditions = []

         # condition 1: Category Filter
        if account_id:
            where_conditions.append("c.account_id = :account_id")
            params["account_id"] = account_id


        # C. inject WHERE/AND
        if where_conditions:
            full_where = " AND ".join(where_conditions)
            parts.append(f"WHERE {full_where}")


        parts.append(config["order"])


        if limit:
            parts.append("LIMIT :limit")
            params["limit"] = limit

        final_query = " ".join(parts)

       

        # execution
        rows = execute_query(query=final_query, params=params)
        

        # return simple list of strings
        return [
            {'id': row[0], 
             'first_name': row[2],
             'last_name': row[3],
             'email':row[4],
             'phone':row[5] if row[5] is not None else 'N/A'
            }

            for row in rows
        ]


    except Exception as e:
        raise ValueError('ERROR')