from uuid import UUID
from datetime import date


from typing import  Optional, Any, Dict, List

from fastapi import APIRouter, HTTPException, Query


from api.database.initialize import (
    execute_query
)


from api.schemas.reporting.sorting import (
    SortOption,
    SortDirection,
    TimeRange
)

from api.schemas.reporting.account import (
    Insight,
    Recommendation
)

from api.reporting.utilities.accounts import (
    extract_account_intelligence_report,
    get_account_intelligence_per_id,
    get_extra_account_details,
    get_contacts,
    get_accounts_at_risk
)


from api.routers.reporting.opportunities import get_opportunities
from api.routers.reporting.revenue import get_transactions



router = APIRouter()



# ================= SPECIFIC ROUTES FIRST =======================

@router.get("/accounts")

def get_accounts(
    limit: Optional[int] = Query(None, gt=0, description="Max number of items to return"),
    sort_by: SortOption = Query(SortOption.DATE, description="Criteria to sort the items"),
    direction: SortDirection = Query(SortDirection.DESC),
):

    """
    Get All Accounts in the Database

    Returns a List of accounts sorted by the criteria of choice 
    """

    try:
        # base selection
        base_query = """

        SELECT 
            a.id,
            a.account_name,
            aed.account_status
        FROM accounts a

        JOIN (
            SELECT DISTINCT (account_id)
                account_id,
                calculation_date,
                account_status,

                -- Rank rows by date, restarting the count for each account_id
                ROW_NUMBER() OVER (PARTITION BY account_id ORDER BY calculation_date DESC) as rn

            FROM account_engagement_daily
            ORDER BY account_id, calculation_date DESC

        ) aed ON a.id = aed.account_id

        WHERE aed.rn = 1 -- Only keep 

        """
  
        # Dynamic Sorting Map (Allowlist Pattern)
        # this maps the safe Enum to the raw unsafe SQL fragments
        sort_logic = {
            SortOption.ID: {
                "join": "",
                "order": "ORDER BY a.id ASC" 
            },
            SortOption.DATE: {
                "join": "",
                "order": "ORDER BY a.updated_date DESC" # Newest first
            },
            SortOption.ALPHA: {
                "join": "",
                "order": "ORDER BY a.account_name ASC"  # A-Z
            },
            SortOption.IMPORTANCE: {
                # CHECKS COMPOSITE SCORE
                # LEFT JOIN ensures we keep items even if they don't have a score yet
                "join": "",
                
                # NULLS LAST puts unscored items at the bottom, not the top
                "order": "ORDER BY aed.composite_score DESC NULLS LAST"
            }
        }


        # select configuration based on user input
        config = sort_logic[sort_by]


        # BUILD THE FINAL SQL STRING
        # whitespace handling is critical here to avoid syntax errors
        parts = [base_query]
        
        if config["join"]:
            parts.append(config["join"])
            
        parts.append(config["order"])
        
        # handle Limit Parameter safely
        params: Dict[str, Any] = {}

        if limit:
            parts.append("LIMIT :limit")
            params["limit"] = limit

        final_query = " ".join(parts)

       
        # execution
        rows = execute_query(query=final_query, params=params)
        

        # return simple list of strings
        return [
            {'id': row[0], 
             'name': row[1],
             'status': row[2]
            }

            for row in rows
        ]


    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Internal Server Error processing query: {e}")
    




# should come before all the other {account_id} functiona

@router.get("/accounts/risk")

def get_top_accounts_at_risk(
    limit: int = 5,
    calculation_date: Optional[date] = None

):  
    """
    Get Top at Risk Accounts

    Defaults to today
    """

    working_date = calculation_date or date.today()

    try:
        risky_accounts = get_accounts_at_risk(
            calculation_date=working_date,
            limit=limit
        )

        return risky_accounts


    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Internal Server Error processing query: {e}")

    



@router.get("/accounts/{account_id}")

def get_account_intelligence(
    account_id: str, 
    scope: str = 'all',

    report_date: Optional[date] = None
):
    """
    Get Account Intelligence For a given Account

    Returns a Comprehensive Report per account ID
    """

    try:
        if report_date:
            returned_report = extract_account_intelligence_report(report_date=report_date)
        
        else:
            returned_report = extract_account_intelligence_report()


        response = get_account_intelligence_per_id(
            report=returned_report,
            target_account_id=account_id,
            scope=scope
        )


        return response 


    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Internal Server Error processing query: {e}")
    




@router.get("/accounts/{account_id}/overview")

def get_account_intelligence_overview(
    account_id: str, 
    report_date: Optional[date] = None
):
    """
    Get Intelligence Overview For a given Account

    Adds more metrics from Account Engagement Daily 

    Returns overview per account ID
    """

    data = get_account_intelligence(
        account_id=account_id,
        scope='overview',
        report_date=report_date
    )


    extra_details_list = get_extra_account_details(target_account_id=account_id)

    extra_details = extra_details_list[0]


    data.setdefault("overview", {}).update(extra_details)

    return data 


    





@router.get(
    "/accounts/{account_id}/insights", 
    
    response_model=List[Insight],
    response_model_by_alias=False
)


def get_account_intelligence_insights(
    account_id: str, 
    report_date: Optional[date] = None
):
    """
    Get Insights For a given Account

    Returns insights per account ID
    """

    return get_account_intelligence(
        account_id=account_id,
        scope='insights',
        report_date=report_date
    )





@router.get(
    "/accounts/{account_id}/recommendations",
            
    response_model=List[Recommendation],
    response_model_by_alias=False  
)

def get_account_intelligence_recommendations(
    account_id: str, 
    report_date: Optional[date] = None
):
    """
    Get Recommendations For a given Account

    Returns recommendations per account ID
    """
    
    return get_account_intelligence(
        account_id=account_id,
        scope='recommendations',
        report_date=report_date
    )





@router.get("/accounts/{account_id}/contacts")

def get_contacts_for_account(
    account_id: str,
    limit: Optional[int] = None,
    sort_by: SortOption = SortOption.ALPHA,
    direction: SortDirection = SortDirection.DESC,

):
    """
    Get Contacts For a given Account

    Returns contacts per account ID
    """
    
    contacts = get_contacts(
        account_id=account_id,
        limit=limit,
        sort_by=sort_by
    )

    return contacts
            



@router.get("/accounts/{account_id}/opportunities")

def get_opportunities_for_account(
    account_id: str,
    sort_by: SortOption = SortOption.DATE,
    time_range: TimeRange = TimeRange.ALL

):
    """
    Get Opportunities For a given Account

    Returns opportunities per account ID
    """
    
    opportunities = get_opportunities(
        sort_by=sort_by,
        account_id=account_id,
        time_range=time_range
    )

    return opportunities





@router.get("/accounts/{account_id}/transactions")

def get_transactions_for_account(
    account_id: str,
    limit: Optional[int] = None,
    sort_by: SortOption = SortOption.DATE,
    time_range: TimeRange = TimeRange.ALL

):
    """
    Get Transactions For a given Account

    Returns transactions per account ID
    """
    
    transactions = get_transactions(
        sort_by=sort_by,
        limit=limit,
        account_id=account_id,
        time_range=time_range
    )

    return transactions
