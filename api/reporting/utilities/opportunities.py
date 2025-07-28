
from uuid import UUID
from datetime import date


from typing import  Optional
from api.database.initialize import execute_query, extract_intelligence_from_database


from api.schemas.reporting.deal import (
    OpportunityReport
)




def get_opportunity_intelligence_per_id(
    report: OpportunityReport, 
    target_opportunity_id: str, 
    scope: str
):

    scopes = ['all', 'overview', 'insights', 'recommendations', 'win_probability']


    if scope not in scopes:
        raise ValueError(f"Invalid scope: {scope}")
     


    for opportunity in report.deal_intelligence:

        if opportunity.id == target_opportunity_id:

            if scope == 'all':
                return opportunity
            
            elif scope == 'overview':
                # return only specific fields
                return {
                    'id': opportunity.id,  
                    'name': opportunity.name,
                    'amount': opportunity.amount,
                    'stage': opportunity.stage,
                    'health_score': opportunity.health_score,
                    'risk_level': opportunity.risk_level,
                    'overview': {}  
                }
            
            elif scope == 'insights':
                return opportunity.insights
            
            elif scope == 'recommendations':
                return opportunity.recommendations
            
            elif scope == 'win_probability':
                return opportunity.win_probability


    return None





def get_opportunity_intelligence_overview(
    report: OpportunityReport, 
):
    return report.portfolio_overview





def extract_opportunity_intelligence_report(
        report_date: Optional[date] = None,
):

    report, report_date_used = extract_intelligence_from_database(
        report_type='opportunity_intelligence', 
        report_date=report_date
    )

    if not report:
        raise ValueError(f"No reports found for date: {report_date_used}. Try using another date !")

    parsed_report = OpportunityReport.model_validate(report)

    return parsed_report




def get_extra_opportunity_details(
    target_opportunity_id: str, 
):
    
    # base selection
    base_query = """

    SELECT
        dhd.opportunity_id,
        dhd.calculation_date,
        dhd.days_since_created,
        dhd.engagement_momentum,

        a.account_name,
        dhd.account_id

        FROM deal_health_daily dhd
        JOIN accounts a ON dhd.account_id = a.id

        WHERE opportunity_id = :opportunity_id

        ORDER BY calculation_date DESC
        LIMIT 1;
    """

    params = {'opportunity_id': target_opportunity_id}
    rows = execute_query(base_query, params)


    return [
        {   
            'account_name': row[4],
            'age': row[2],
            'momentum': row[3]
        } 

        for row in rows
    ]



def get_opportunities_at_risk(
    calculation_date: date,
    limit: int

):
    # base selection
    base_query = """

    SELECT
        dhd.opportunity_id,
        dhd.calculation_date,
        dhd.account_id,
        dhd.health_score,
        dhd.engagement_momentum,
        dhd.risk_level,

        o.opportunity_name,
        o.stage

        FROM deal_health_daily dhd
        JOIN opportunities o ON dhd.opportunity_id = o.id

        WHERE calculation_date = :calculation_date
            AND current_stage NOT IN (0,6)

        ORDER BY 
            health_score ASC,

            CASE engagement_momentum
                WHEN 'stalled' THEN 1
                WHEN 'accelerating' THEN 2
            END ASC

        LIMIT :limit;
    """

    params = {'calculation_date': calculation_date,
              'limit': limit}
    
    rows = execute_query(base_query, params)


    return [
        {
            'id': row[0],
            'account_id': row[2],
            'name': row[6],
            'stage': row[7],   
            'health_score': row[3],
            'risk_level': row[5]
            } 

        for row in rows
    ]