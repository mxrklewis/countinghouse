from uuid import UUID
from datetime import date, datetime, timedelta

from typing import  Optional, Any, Dict, List

from fastapi import APIRouter, HTTPException


from api.database.initialize import (
    execute_query
)

from api.schemas.reporting.deal import (
    Insight,
    Recommendation
)

from api.schemas.reporting.sorting import (
    SortOption,
    SortDirection,
    TimeRange
)

from api.reporting.utilities.opportunities import (
    extract_opportunity_intelligence_report,
    get_opportunity_intelligence_per_id,
    get_extra_opportunity_details,
    get_opportunities_at_risk
)



router = APIRouter()




# ================= SPECIFIC ROUTES FIRST =======================

@router.get("/opportunities")

def get_opportunities(
    limit: Optional[int] = None,
    sort_by: SortOption = SortOption.DATE,
    direction: SortDirection = SortDirection.DESC,
    account_id: Optional[str] = None,
    time_range: TimeRange = TimeRange.ALL

):

    try:
        #===========================================================================
        # base selection
        #===========================================================================
        base_query = """

        SELECT 
            o.id,
            o.opportunity_name,
            o.stage,
            o.amount,
            o.created_date,

            o.account_id
        FROM opportunities o

        """
        

        #===========================================================================
        # Dynamic Sorting Map (Allowlist Pattern)
        # this maps the safe Enum to the raw unsafe SQL fragments
        #===========================================================================
        sort_logic = {

            SortOption.ID: {
                "join": "",
                "order": "ORDER BY o.id ASC" 
            },

            SortOption.ALPHA: {
                "join": "",
                "order": "ORDER BY o.opportunity_name ASC"  # A-Z
            },

            SortOption.DATE: {
                "join": "",
                "order": "ORDER BY o.created_date DESC" # Newest first
            },

            SortOption.AMOUNT: {
                "join": "",
                "order": "ORDER BY o.amount DESC" # biggest first
            }
        
        }

        # select configuration based on user input
        config = sort_logic[sort_by]



        #===========================================================================
        # TIME RANGE
        #===========================================================================
        date_cutoff = None
        now = datetime.now()
    
        if time_range == TimeRange.TODAY:
            date_cutoff = now.replace(hour=0, minute=0, second=0, microsecond=0) # start of today (00:00:00)

        elif time_range == TimeRange.WEEK:
            date_cutoff = now - timedelta(days=7)

        elif time_range == TimeRange.MONTH:
            date_cutoff = now - timedelta(days=30)

        # TimeRange.ALL stays None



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
            where_conditions.append("o.account_id = :account_id")
            params["account_id"] = account_id

         # condition 2: Date Filter
        if date_cutoff:
            where_conditions.append("o.created_date >= :cutoff")
            params["cutoff"] = date_cutoff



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
             'name': row[1],
             'stage': row[2],
             'amount': row[3],
             'date_created': row[4]
            } 

            for row in rows
        ]


    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Internal Server Error processing query: {e}")




# should come before all the other {opportunity_id} functiona

@router.get("/opportunities/risk")

def get_top_opportunities_at_risk(
    limit: int = 5,
    calculation_date: Optional[date] = None

):  
    """
    Get Top at Risk Opportunities

    Defaults to today
    """

    working_date = calculation_date or date.today()

    try:
        risky_opportunities = get_opportunities_at_risk(
            calculation_date=working_date,
            limit=limit
        )

        return risky_opportunities


    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Internal Server Error processing query: {e}")
    




@router.get("/opportunities/{opportunity_id}")

def get_opportunity_intelligence(
    opportunity_id: str, 
    scope: str = 'all',

    report_date: Optional[date] = None
):
    """
    Get Opportunity Intelligence For a given Opportunity

    Returns a Comprehensive Report per Opportunity ID
    """

    try:
        if report_date:
            returned_report = extract_opportunity_intelligence_report(report_date=report_date)
        
        else:
            returned_report = extract_opportunity_intelligence_report()


        response = get_opportunity_intelligence_per_id(
            report=returned_report,
            target_opportunity_id=opportunity_id,
            scope=scope
        )


        return response 


    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Internal Server Error processing query: {e}")
    





@router.get("/opportunities/{opportunity_id}/overview")

def get_opportunity_intelligence_overview(
    opportunity_id: str, 
    report_date: Optional[date] = None
):
    """
    Get Intelligence Overview For a given Opportunity

    Adds more metrics from Deal Health Daily 

    Returns overview per opportunity ID
    """

    data = get_opportunity_intelligence(
        opportunity_id=opportunity_id,
        scope='overview',
        report_date=report_date
    )


    extra_details_list = get_extra_opportunity_details(target_opportunity_id=opportunity_id)

    extra_details = extra_details_list[0]


    data.setdefault("overview", {}).update(extra_details)

    return data 





@router.get(
    "/opportunities/{opportunity_id}/insights",
    
    response_model=List[Insight],
    response_model_by_alias=False
)

def get_opportunity_intelligence_insights(
    opportunity_id: str, 
    report_date: Optional[date] = None
):
    """
    Get Insights For a given Opportunity

    Returns insights per opportunity ID
    """

    return get_opportunity_intelligence(
        opportunity_id=opportunity_id,
        scope='insights',
        report_date=report_date
    )





@router.get(
    "/opportunities/{opportunity_id}/recommendations",

    response_model=List[Recommendation],
    response_model_by_alias=False
)

def get_opportunity_intelligence_recommendations(
    opportunity_id: str, 
    report_date: Optional[date] = None
):
    """
    Get Recommendations For a given Opportunity

    Returns recommendations per opportunity ID
    """

    return get_opportunity_intelligence(
        opportunity_id=opportunity_id,
        scope='recommendations',
        report_date=report_date
    )