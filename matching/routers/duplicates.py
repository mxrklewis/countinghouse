import logging
import json

from fastapi import APIRouter, HTTPException, status

from pydantic import BaseModel, Field, field_validator

from matching.routers.attachdb import attach_database
from matching.root import execute_query

# depreacted for List, Dict, Tuple, Set
from typing import Any, Optional
from datetime import datetime, timezone

from uuid import UUID



logger = logging.getLogger()


router = APIRouter()


class DuplicateRecord(BaseModel):
    id: str | UUID
    name: str



class DuplicateReviewResponse(BaseModel):
    id: str = Field(alias='queue_id')
    record1: DuplicateRecord = Field(alias='record_1_json')
    record2: DuplicateRecord = Field(alias='record_2_json')
    reason: Any


    @field_validator('record1', 'record2', mode='before')

    def to_json(cls, data):
        if isinstance (data, str):
            data = json.loads(data)
        
        return data



# this will be returned as a json coz its POST
class DuplicateVerificationRequest(BaseModel):
    match_id: UUID
    is_correct: bool
    notes: Optional[dict[str, Any]] = None  # any is still in typing
    

class DuplicateVerificationResponse(BaseModel):
    success: bool
    match_id: UUID
    message : str




def get_target_table(alias:str):
    
    DEAL_MATCHES = f'{alias}.public.deal_matches'
    VERIFIED_DEAL_MATCHES = f'{alias}.public.verified_deal_matches'

    return DEAL_MATCHES, VERIFIED_DEAL_MATCHES



# get request doesn't use pydantic models - maybe for response
# if you need to, use Depends()

@router.get(
    '/reviews/queue', 
    response_model= list[DuplicateReviewResponse],
    response_model_by_alias=False) # this means Model will not use ALIAS IN FRONTEND


def get_pending_duplicates(
    username: str,
    section: str
):
    
    # let all non auto be called pending
    status_ = 'pending'

    try:
        alias = attach_database(username)

        if not alias:
            logger.info('No Alias Found')


        logger.info('we are reaching this part i think')


        UNSURE_DUPLICATES = f'{alias}.public.unsure_pairs'


        base_query = f"""
            SELECT 
                queue_id,
                source_schema,
                record_1_json,
                record_2_json,
                reason,
                status

            FROM {UNSURE_DUPLICATES}
            WHERE 
                status = :status
            AND
                source_schema = :source_schema
        """

        results = execute_query(base_query, {'status': status_, 'source_schema': section.capitalize()})


        return [ 
            DuplicateReviewResponse.model_validate(result)
            for result in results
        ]
    

    # raise this first 
    # catches an intentional error
    except HTTPException:
        raise


    # catch random errors
    # final resort: 500 - BECAUSE THIS IS THE SERVER, HENCE IT IS A SERVER ERROR 
    except Exception as e:
        # 1. FOR THE HUMANS: Save the security camera footage internally.
        # exc_info=True grabs the exact line number and saves it to your logs.
        # The frontend user NEVER sees this.
        logger.critical(f"Database failed while getting review queue: {e}", exc_info=True)

        # 2. FOR THE MACHINES (Frontend): Throw a safe, generic exception.
        # We tell the frontend it failed, but we do NOT pass {e}. 
        # never pass {e} - e might be : psycopg2.errors.SyntaxError: syntax error at or near "SELECT * FROM users WHERE password_hash=xxx"
        # you just leaked the secrets
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="We encountered an internal server error while fetching the review queue. Please try again later."
        )





@router.post(
    '/verify', 
    response_model=DuplicateVerificationResponse,
    response_model_by_alias=False)

def verify_duplicate(
    username: str,
    request: DuplicateVerificationRequest
):

    try:
        alias = attach_database(username)

        if not alias:
            logger.info('No Alias Found')


        UNSURE_DUPLICATES = f'{alias}.public.unsure_pairs'

        update_query = f"""
            UPDATE {UNSURE_DUPLICATES}
            SET status = 'accepted'
            WHERE id: id
        """ 

        params = {
            'id': request.match_id,
        }

        results = execute_query(update_query, params)

        return DuplicateVerificationResponse(
            success = True,
            match_id = request.match_id,
            message = f'Duplicate Pair {request.match_id} Verified Successfully'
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
    
    try:
        alias = attach_database(username)

        if not alias:
            logger.info('No Alias Found')


        UNSURE_DUPLICATES = f'{alias}.public.unsure_pairs'


        # fetch match
        match_query = f"SELECT * FROM {UNSURE_DUPLICATES} WHERE id = ?"

        match_result = execute_query(match_query, {"1": str(match_id)})
        
        if not match_result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Match {match_id} not found"
            )
        

        # revert match status
        update_query = f"""
            UPDATE {UNSURE_DUPLICATES}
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