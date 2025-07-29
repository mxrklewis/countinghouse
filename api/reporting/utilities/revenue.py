from pydantic import Field
from typing import  Optional, Any, Dict
from database.initialize import execute_query
from datetime import datetime, timedelta


from api.schemas.reporting.sorting  import (
    SortOption,
    SortDirection,
    TimeRange
)

from api.schemas.reporting.revenue import (
    RevenueReport
)




def get_revenue_intelligence_per_customer(
    report: RevenueReport, 
    target_customer_id: str, 
    scope: str
):

    scopes = ['all', 'metadata', 'insights', 'recommendations', 'win_probability']


    if scope not in scopes:
        raise ValueError(f"Invalid scope: {scope}")
     


    for opportunity in report.deal_intelligence:

        if opportunity.id == target_customer_id:

            if scope == 'all':
                return opportunity
            
            elif scope == 'metadata':
                # return only specific fields
                return {
                    'id': opportunity.id,  
                    'name': opportunity.name,
                    'amount': opportunity.amount,
                    'stage': opportunity.stage,
                    'health_score': opportunity.health_score,
                    'risk_level': opportunity.risk_level    
                }
            
            elif scope == 'insights':
                return opportunity.insights
            
            elif scope == 'recommendations':
                return opportunity.recommendations
            
            elif scope == 'win_probability':
                return opportunity.win_probability


    return None











def get_transactions(
    limit: Optional[int] = Field(None, gt=0, description="Max number of items to return"),
    sort_by: SortOption = Field(SortOption.DATE, description="Criteria to sort the items"),
    direction: SortDirection = Field(SortDirection.DESC),
    account_id: Optional[str] = Field(None, description="Filter by specific Account ID"),
    customer_id: Optional[str] = Field(None, description="Filter by specific Customer ID"),
    time_range: TimeRange = Field(TimeRange.TODAY)

):

    try:
        #===========================================================================
        # base selection
        #===========================================================================
        base_query = """

        SELECT 
            t.id,
            t.purchaser_name,
            t.currency,
            t.transaction_amount,
            t.payment_status,
            t.transaction_date,

            t.account_id,
            t.customer_id
        FROM revenue_transactions t

        """
        

        #===========================================================================
        # Dynamic Sorting Map (Allowlist Pattern)
        # this maps the safe Enum to the raw unsafe SQL fragments
        #===========================================================================
        sort_logic = {
            SortOption.ID: {
                "join": "",
                "order": "ORDER BY t.id ASC" 
            },

            SortOption.DATE: {
                "join": "",
                "order": "ORDER BY t.transaction_date DESC" # Newest first
            },

            SortOption.AMOUNT: {
                "join": "",
                "order": "ORDER BY a.transaction_amount DESC" # biggest first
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

         # condition 1A: Category Filter: Account ID
        if account_id:
            where_conditions.append("t.account_id = :account_id")
            params["account_id"] = account_id

         # condition 1B: Category Filter: Customer ID
        if customer_id:
            where_conditions.append("t.customer_id = :customer_id")
            params["customer_id"] = customer_id

         # condition 2: Date Filter
        if date_cutoff:
            where_conditions.append("t.transaction_date >= :cutoff")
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
             'currency': row[2],
             'amount': row[3],
             'status': row[4],
             'date': row[5]
            } 

            for row in rows
        ]


    except Exception as e:
        print (f"Internal Server Error processing query: {e}")