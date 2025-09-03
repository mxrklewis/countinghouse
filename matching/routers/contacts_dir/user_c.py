
import json
import httpx
import logging

import os
from dotenv import load_dotenv

load_dotenv()

from fastapi import APIRouter, Depends, BackgroundTasks, HTTPException, status, Query
from uuid import UUID


from matching.schemas.contacts.requests import (
    VerifyMatchRequest
)

from matching.schemas.contacts.responses import (
    ReviewItemResponse,
    PaginatedReviewResponse,
    VerificationResponse,
)

from api.database.session import get_db
from matching.database.client import DuckDBClient


from matching.contacts.core.activelearning import ActiveLearner


logger = logging.getLogger(__name__)

router = APIRouter()


# internal docker 
base_url = 'http://processor:8000/database'

POSTGRES_URL = os.environ.get('POSTGRES_URL')


def get_attached_databases():
    url = f'{base_url}/attached'
    
    response = httpx.get(url)
    
    data = response.json()
    dbs = data.get('attached_databases')

    aliases = [ db['alias'] for db in dbs ]
        
    return aliases



def attach_database(
    username: str
):
    DATABASES = {
        'machinelearning': {
                    'url': f'{POSTGRES_URL}/MachineLearning',
                    'alias': 'pg_machinelearning',
                    'db_type': 'postgres'
                },

        'user': {
                    'url': f'{POSTGRES_URL}/{username}',
                    'alias': f'pg_{username}',
                    'db_type': 'postgres'
                }
    }

    final_aliases = {}

    for database, json in DATABASES.items():

        alias = json['alias']

        url = f'{base_url}/attach'
    
        aliases = get_attached_databases()


        if alias in aliases:
            final_aliases[database] = alias
        
        else:
            payload = {
                'alias': json.get('alias'),
                'connection_string': json.get('url'),
                'db_type': json.get('db_type')
            }

            # attach db
            response = httpx.post(url, json=payload)

            logger.info(response)


            if response.is_success:
                final_aliases[database] = alias


    return final_aliases['user']



def set_contact_tables(alias):

    MATCHES = f'{alias}.public.matches'
    VERIFIED_MATCHES = f'{alias}.public.verified_matches'

    return MATCHES, VERIFIED_MATCHES



# =============================================================================
#  REVIEW QUEUES
# =============================================================================

@router.get(
    "/reviews/queue",
    response_model=PaginatedReviewResponse,
    summary="Get paginated review queue"
)

def get_review_queue(
    username: str,

    min_confidence: float = Query(0.4, ge=0.0, le=1.0),
    max_confidence: float = Query(0.9, ge=0.0, le=1.0),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: DuckDBClient = Depends(get_db)   
):
    """
    Returns paginated list of matches pending review.
    
    Filters:
    - Confidence range (focus on "hard" matches first)
    - Pagination support
    
    Use cases:
    - Review queue for human verification
    - Focus on edge cases (0.4-0.7 confidence)
    - High-confidence spot checks (0.85-0.9)
    """

    alias = attach_database(username=username)

    if alias:
        logger.info('alias found')

    MATCHES, VERIFIED_MATCHES = set_contact_tables(alias)

    try:
        # validate confidence range
        if max_confidence < min_confidence:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="max_confidence must be >= min_confidence"
            )
        
        # count total matching records
        count_query = f"""
            SELECT COUNT(*) as total
            FROM {MATCHES}
            WHERE status = 'pending'
              AND confidence_score >= ?
              AND confidence_score <= ?
        """
        
        total_result = db.fetchone(count_query, {
            "1": min_confidence,
            "2": max_confidence
        })
        total = total_result['total'] if total_result else 0
        
        # fetch paginated results
        query = f"""
            SELECT 
                m.*,
                c.first_name, c.last_name, c.email,
                co.name as company_name, co.domain as company_domain
            FROM {MATCHES} m
            JOIN normalized_contacts c ON m.contact_id = c.id
            JOIN normalized_companies co ON m.company_id = co.id
            WHERE m.status = 'pending'
              AND m.confidence_score >= ?
              AND m.confidence_score <= ?
            ORDER BY m.confidence_score DESC
            LIMIT {limit} OFFSET {offset}
        """
        
        result = db.execute(query, {
            "1": min_confidence,
            "2": max_confidence
        })
        
        # build response items
        items = []
        for row in result:
            contact_name = f"{row.get('first_name', '')} {row.get('last_name', '')}".strip()
            
            items.append(ReviewItemResponse(
                match_id=row['id'],
                contact_id=row['contact_id'],
                company_id=row['company_id'],
                confidence=row['confidence_score'],
                status=row['status'],
                contact_name=contact_name or "Unknown",
                contact_email=row.get('email'),
                company_name=row['company_name'],
                company_domain=row.get('company_domain'),
                signals=row.get('strategies_used', []),
                evidence=json.loads(row.get('evidence', {})), # parse json 
                created_at=row['created_at']
            ))
        
        # calculate pagination metadata
        page = (offset // limit) + 1
        has_next = (offset + limit) < total
        has_prev = offset > 0
        
        return PaginatedReviewResponse(
            items=items,
            total=total,
            page=page,
            page_size=limit,
            has_next=has_next,
            has_prev=has_prev
        )
    
    except HTTPException:
        raise
    
    except Exception as e:
        logger.error(f"Failed to fetch review queue: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch review queue: {str(e)}"
        )



# =============================================================================
#  VERIFICATION & ACTIVE LEARNING
# =============================================================================

@router.post(
    "/verify",
    response_model=VerificationResponse,
    summary="Verify a match (human feedback)"
)

def verify_match(
    username: str,

    request: VerifyMatchRequest,
    background_tasks: BackgroundTasks,
    db: DuckDBClient = Depends(get_db)
):
    """
    Records human verification of a match and schedules weight retraining.
    
    Process:
    1. Validates match exists
    2. Records verification in verified_matches table
    3. Updates match status
    4. Schedules background retraining if threshold reached (50+ verifications)
    
    Returns:
        VerificationResponse with status
    """

    alias = attach_database(username=username)

    # there should be an else here 
    if alias:
        logger.info('alias found')

    MATCHES, VERIFIED_MATCHES = set_contact_tables(alias)


    try:
        # fetch match
        match_query = f"SELECT * FROM {MATCHES} WHERE id = ?"
        match_result = db.fetchone(match_query, {"1": str(request.match_id)})
        
        if not match_result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Match {request.match_id} not found"
            )
        
        # record verification
        learner = ActiveLearner(db, alias)
        learner.record_verification(
            contact_id=match_result['contact_id'],
            company_id=match_result['company_id'],
            is_correct=request.is_correct,
            notes=request.notes
        )
        
        # check if auto-retrain threshold reached
        should_retrain = learner.should_auto_retrain()
        
        if should_retrain:
            # schedule retraining in background
            background_tasks.add_task(learner.retrain_weights)
            logger.info("Auto-retrain triggered (50+ verifications)")
        
        status_str = "verified" if request.is_correct else "rejected"
        
        logger.info(
            f"Match {request.match_id} {status_str} "
            f"(retraining: {'scheduled' if should_retrain else 'not needed'})"
        )
        
        return VerificationResponse(
            status="success",
            match_id=request.match_id,
            retraining_scheduled=should_retrain,
            message=f"Match {status_str} successfully"
        )
    
    except HTTPException:
        raise
    
    except Exception as e:
        logger.error(f"Verification failed: {e}")
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Verification failed: {str(e)}"
        )




@router.delete(
    "/verify/{match_id}/undo",
    summary="Undo a verification"
)

def undo_verification(
    username: str,

    match_id: UUID,
    db: DuckDBClient = Depends(get_db)
):
    """
    Reverts a match verification.
    
    Process:
    1. Sets match status back to 'pending'
    2. Removes verification record
    3. Clears verified_at timestamp
    
    Note: Does NOT trigger retraining (weights remain unchanged until next manual retrain)
    """

    alias = attach_database(username=username)

    MATCHES, VERIFIED_MATCHES = set_contact_tables(alias)


    try:
        # fetch match
        match_query = f"SELECT * FROM {MATCHES} WHERE id = ?"
        match_result = db.fetchone(match_query, {"1": str(match_id)})
        
        if not match_result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Match {match_id} not found"
            )
        
        # revert match status
        update_query = f"""
            UPDATE {MATCHES}
            SET status = 'pending', verified_at = NULL 
            WHERE id = ?
        """
        db.execute(update_query, {"1": str(match_id)})
        
        # delete verification record
        delete_query = f"""
            DELETE FROM {VERIFIED_MATCHES} 
            WHERE contact_id = ? AND company_id = ?
        """
        db.execute(delete_query, {
            "1": str(match_result['contact_id']),
            "2": str(match_result['company_id'])
        })
        
        db.commit()
        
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
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Undo failed: {str(e)}"
        )