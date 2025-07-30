
from fastapi import APIRouter, HTTPException
from datetime import date

from typing import Optional

from api.reporting.accounts.orchestration import (
    generate_account_intelligence
)

from api.reporting.opportunities.orchestration import (
    generate_opportunity_intelligence
)

from api.reporting.revenue.orchestration import (
    generate_revenue_intelligence
)



router = APIRouter()




# ================= SPECIFIC ROUTES FIRST =======================

@router.get("/run/accounts")

def run_account_intelligence(
    calculation_date: Optional[date] = None
):
    """
    Runs Account Intelligence for any given date

    Defaults to today : [Change in API Settings not Orchestration Flow]
    """
    working_date = calculation_date or date.today()

    try:
        report = generate_account_intelligence(calculation_date=working_date)
        
        if report.get('error'):
            return {
                'status': 'failed',
                'message': f'Account intelligence for {working_date} unsuccessful'
            }
        
        else:
            return {
                'status': 'success',
                'message': f'Account intelligence for {working_date} completed '
            }
            
        
    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Internal Server Error processing query: {e}")
    




@router.get("/run/opportunities")

def run_opportunity_intelligence(
    calculation_date: Optional[date] = None
):
    """
    Runs Opportunity Intelligence for any given date

    Defaults to today : [Change in API Settings not Orchestration Flow]
    """

    working_date = calculation_date or date.today()

    try:
        report = generate_opportunity_intelligence(calculation_date=working_date)
        
        if report.get('error'):
            return {
                'status': 'failed',
                'message': f'Opportunity intelligence for {working_date} unsuccessful'
            }
        
        else:
            return {
                'status': 'success',
                'message': f'Opportunity intelligence for {working_date} completed'
            }
        
    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Internal Server Error processing query: {e}")




@router.get("/run/revenue")

def run_revenue_intelligence(
    calculation_date: Optional[date] = None
):
    """
    Runs Revenue Intelligence for any given date

    Defaults to today : [Change in API Settings not Orchestration Flow]
    """
    working_date = calculation_date or date.today()

    try:
        report = generate_revenue_intelligence(calculation_date=working_date)
        
        if report.get('error'):
            return {
                'status': 'failed',
                'message': f'Revenue intelligence for {working_date} unsuccessful'
            }
        
        else:
            return {
                'status': 'success',
                'message': f'Revenue intelligence for {working_date} completed'
            }
            
        
    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Internal Server Error processing query: {e}")





@router.get("/run/all")

def run_all_intelligence(
    calculation_date: Optional[date] = None
):
    """
    Runs Account, Opportunity & Revenue Intelligence at once for any given date

    Defaults to today : [Change in API Settings not Orchestration Flow]
    """

    working_date = calculation_date or date.today()

    try:
        account_response = run_account_intelligence(calculation_date=working_date)
        opportunity_response = run_opportunity_intelligence(calculation_date=working_date)
        revenue_response = run_revenue_intelligence(calculation_date=working_date)

        return {
            'account_intelligence_status': account_response.get('status', 'system error'),
            'opportunity_intelligence_status': opportunity_response.get('status', 'system error'),
            'revenue_intelligence_status': revenue_response.get('status', 'system error'),
            'message': f'Intelligence for {working_date} completed'
        }
        
    except Exception as e:
        raise HTTPException(
            status_code=500, 
            detail=f"Internal Server Error processing query: {e}")