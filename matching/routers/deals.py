from fastapi import APIRouter, HTTPException, status

from pydantic import BaseModel, Field

from matching.routers.attachdb import attach_database
from matching.root import execute_query

# depreacted for List, Dict, Tuple, Set
from typing import Any, Optional
from datetime import datetime, timezone

from uuid import UUID


import logging
logger = logging.getLogger()


router = APIRouter()



class DealReviewResponse(BaseModel):
    match_id: str = Field(alias='id')
    entity_id: str = Field(alias='deal_id')
    target_id: str = Field(alias='account_id')
    confidence: float = Field(alias='raw_score')



# this will be returned as a json coz its POST
class DealVerificationRequest(BaseModel):
    match_id: UUID
    is_correct: bool
    notes: Optional[dict[str, Any]] = None  # any is still in typing
    

class DealVerificationResponse(BaseModel):
    success: bool
    match_id: UUID
    message : str




def get_target_tables(alias:str):
    
    DEAL_MATCHES = f'{alias}.public.deal_matches'
    VERIFIED_DEAL_MATCHES = f'{alias}.public.verified_deal_matches'

    return DEAL_MATCHES, VERIFIED_DEAL_MATCHES



# get request doesn't use pydantic models - maybe for response
# if you need to, use Depends()

@router.get(
    '/reviews/queue', 
    response_model= list[DealReviewResponse],
    response_model_by_alias=False) # this means Model will not use ALIAS IN FRONTEND

def get_pending_matches(
    username: str,
):
    
    # let all non auto be called pending (status_ to not conflict with HTTP STATUS CODES)
    status_ = 'pending'

    try:
        alias = attach_database(username)

        if not alias:
            logger.info('No Alias Found')


        logger.info('we are reaching this part i think')

        DEAL_MATCHES, _ = get_target_tables(alias)


        base_query = f"""
            SELECT 
                id,
                deal_id,
                account_id,
                raw_score

            FROM {DEAL_MATCHES}
            WHERE status = :status
        """

        results = execute_query(base_query, {'status': status_})


        for result in results:

            rawScore = result['raw_score']

            # assumes max is 150 - if greater, clamps to 100
            score = float(min(1, (rawScore / 150) * 1))

            # must be in f string
            score = f'{score:.4f}'

            result['raw_score'] = score


        return [ 
            DealReviewResponse.model_validate(result)
            for result in results
        ]
    
    # raise this first 
    # catches an intentional error
    except HTTPException:
        raise


    # catch random errors
    # final resort: 500 - BECAUSE THIS IS THE SERVER, HENCE IT IS A SERVER ERROR 
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail= f'Error getting review queue: {e}'
        )
    




@router.post(
    '/verify', 
    response_model=DealVerificationResponse,
    response_model_by_alias=False)

# request becomes a json bc of post 
# it MUST be wrapped - otherwise, it becomes normal parameters


def verify_match(
    username: str,
    request: DealVerificationRequest
):
    
    # get that record from matches
    # add to verified_matches
    # update the record from matches to auto_accepted/verified

    # maybe use notes to update the details of the matches 

    try:
        alias = attach_database(username)

        if not alias:
            logger.info('No Alias Found')


        DEAL_MATCHES, _ = get_target_tables(alias)

        query = f"""
            SELECT * FROM {DEAL_MATCHES} 
            WHERE id = :id
        """

        results = execute_query(query, {'id': request.match_id})

        result = results[0]

        update_query = f"""
            INSERT INTO {DEAL_MATCHES} (
                id, status, matched_at
            )
            VALUES (
                :id
                :status
                :matched_at
            )
            ON CONFLICT (id)
            DO UPDATE SET
                status = excluded.status,
                matched_at = excluded.status;
        """ 

        # you cannot set the on conflict fields
        # you can upsert only the columns you want 

        #  datetime.now() - naive - add timezone.utc

        params = {
            'id': request.match_id,
            'status': 'autoaccepted',
            'matched_at': datetime.now(timezone.utc)
        }

        results = execute_query(update_query, params)

        return DealVerificationResponse(
            success = True,
            match_id = request.match_id,
            message = f'Match {request.match_id} Verified Successfully'
        )
    
    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(
            status_code= status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f'Error verifying match: {e}'
        )
    



@router.delete(
    "/verify/{match_id}/undo",
    summary="Undo a verification"
)

def undo_verification(
    username: str,
    match_id: UUID
):
    """
    Reverts a match verification.
    
    Process:
    1. Sets match status back to 'pending'
    2. Removes verification record
    3. Clears verified_at timestamp
    
    Note: Does NOT trigger retraining (weights remain unchanged until next manual retrain)
    """

    try:
        alias = attach_database(username)

        if not alias:
            logger.info('No Alias Found')


        DEAL_MATCHES, _ = get_target_tables(alias)

        # fetch match
        match_query = f"SELECT * FROM {DEAL_MATCHES} WHERE id = ?"

        match_result = execute_query(match_query, {"1": str(match_id)})
        
        if not match_result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Match {match_id} not found"
            )
        

        # revert match status
        update_query = f"""
            UPDATE {DEAL_MATCHES}
            SET status = 'pending'
            WHERE id = ?
        """
        execute_query(update_query, {"1": str(match_id)})
        
        
        logger.info(f"Verification undone for match {match_id}")
        
        return {
            "status": "success",
            "match_id": match_id,
            "message": "Verification undone successfully"
        }
    

    except HTTPException:
        raise
    
    except Exception as e:
        logger.error(f"Undo verification failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Undo failed: {str(e)}"
        )