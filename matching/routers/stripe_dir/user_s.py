import httpx
import logging
import json

from fastapi import APIRouter, Depends, BackgroundTasks, HTTPException, status, Query
from typing import List, Literal, Optional
from uuid import UUID

import os
from dotenv import load_dotenv

load_dotenv()


from matching.schemas.stripe.requests import (
    VerifyMatchRequest
)

from matching.schemas.stripe.responses import (
    EntityMatchResponse,
    PaginatedMatchesResponse,
    TargetSummaryResponse,
    VerificationResponse
)

from api.database.session import get_db
from matching.database.client import DuckDBClient
from matching.stripe.core.types import EntityType


from matching.stripe.core.activelearning import ActiveLearner
from matching.stripe.core.types import EntityType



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
        



def set_transaction_tables(alias):

    TRANSACTION_MATCHES = f'{alias}.public.transaction_matches'
    VERIFIED_TRANSACTION_MATCHES = f'{alias}.public.verified_transaction_matches'

    return TRANSACTION_MATCHES, VERIFIED_TRANSACTION_MATCHES


def set_customers_tables(alias):

    CUSTOMER_MATCHES = f'{alias}.public.customer_matches'
    VERIFIED_CUSTOMER_MATCHES = f'{alias}.public.verified_customer_matches'

    return CUSTOMER_MATCHES, VERIFIED_CUSTOMER_MATCHES






# exact function also in stripe.engine (incase you make changes, update there too)

def _get_table_names(entity_type, alias) -> tuple:
    """
    Returns appropriate table names based on entity type.

    Returns: (matches_table, verified_matches_table)
    """

    # convert string to enum if needed

    if isinstance(entity_type, str):
        try:
            entity_type = EntityType(entity_type)  # "transactions" → EntityType.TRANSACTIONS
        
        except ValueError:
            raise Exception("Invalid type") 
    else:
        entity_type = entity_type


    if entity_type == EntityType.TRANSACTIONS:
        return set_transaction_tables(alias)
    
    elif entity_type == EntityType.CUSTOMERS:
        return set_customers_tables(alias)
    
    else:
        return (None, None)





# =============================================================================
# REVIEW QUEUES
# =============================================================================

def _get_target_name(db: DuckDBClient, target_type: str, target_id: UUID) -> str:
    """
    Helper to fetch target name from appropriate table.
    """
    if target_type == "company":
        table = "finalized_companies"
    
    elif target_type == "contact":
        table = "finalized_contacts"
    
    elif target_type == "deal":
        table = "finalized_deals"
    
    else:
        return "Unknown"
    
    query = f"SELECT name FROM {table} WHERE id = ?"
    result = db.fetchone(query, {"1": str(target_id)})
    
    return result['name'] if result else "Unknown"




# =============================================================================
#  REVIEW QUEUES
# =============================================================================

@router.get(
    "/reviews/queue",
    response_model=PaginatedMatchesResponse,
    summary="Get paginated review queue"
)

def get_review_queue(
    username: str,

    entity_type: Literal["transactions", "customers"] = Query(..., description="Entity type to review"),
    target_type: Optional[str] = Query(None, description="Filter by target type (company/contact/deal)"),
    
    min_confidence: float = Query(0.4, ge=0.0, le=1.0),
    max_confidence: float = Query(0.9, ge=0.0, le=1.0),
    
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: DuckDBClient = Depends(get_db)
):
    """
    Returns paginated list of matches pending review.
    
    Supports filtering by:
    - Entity type (transactions or customers)
    - Target type (company, contact, or deal)
    - Confidence range
    """

    alias = attach_database(username=username)

    # there should be an else here 
    if alias:
        logger.info('alias found')

    try:
        # validate confidence range
        if max_confidence < min_confidence:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="max_confidence must be >= min_confidence"
            )
        
        matches_table, verified_matches_table = _get_table_names(entity_type, alias)
    
        if isinstance(entity_type, str):
            entity_id_column = f"{entity_type[:-1]}_id"
        else:     
            entity_id_column = f"{entity_type.value[:-1]}_id"


        source_table = f"normalized_{entity_type}"
        
        # build WHERE clause
        where_clauses = [
            "m.status = 'pending'",
            f"m.confidence_score >= {min_confidence}",
            f"m.confidence_score <= {max_confidence}"
        ]
        
        if target_type:
            where_clauses.append(f"m.target_type = '{target_type}'")
        
        where_clause = " AND ".join(where_clauses)
        
        # count total matching records
        count_query = f"""
            SELECT COUNT(*) as total
            FROM {matches_table} m
            WHERE {where_clause}
        """
        
        total_result = db.fetchone(count_query)
        total = total_result['total'] if total_result else 0
        
        # fetch paginated results with entity names
        query = f"""
            SELECT 
                m.*,
                e.name as entity_name
            FROM {matches_table} m
            JOIN {source_table} e ON m.{entity_id_column} = e.id
            WHERE {where_clause}
            ORDER BY m.confidence_score DESC
            LIMIT {limit} OFFSET {offset}
        """
        
        result = db.execute(query)
        
        # build response items
        items = []
        for row in result:
            # use module-level helper function (no self needed!)
            target_name = _get_target_name(db, row['target_type'], row['target_id'])
            
            items.append(EntityMatchResponse(
                match_id=row['id'],
                entity_id=row[entity_id_column],
                entity_name=row['entity_name'],
                target_type=row['target_type'],
                target_id=row['target_id'],
                target_name=target_name,
                confidence=row['confidence_score'],
                status=row['status'],
                signals=row.get('signals_used', []),
                evidence=json.loads(row.get('evidence', {})), # parse json 
                metadata=json.loads(row.get('metadata', {})), # parse json 
                created_at=row['created_at']
            ))
        
        # calculate pagination metadata
        page = (offset // limit) + 1
        has_next = (offset + limit) < total
        has_prev = offset > 0
        
        return PaginatedMatchesResponse(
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



@router.get(
    "/reviews/by-target",
    response_model=List[TargetSummaryResponse],
    summary="Get matches grouped by target (for bulk review)"
)

def get_matches_by_target(
    username: str,

    entity_type: Literal["transactions", "customers"] = Query(..., description="Entity type"),
    target_type: Literal["company", "contact", "deal"] = Query(..., description="Target type to group by"),
    
    limit: int = Query(50, ge=1, le=200),
    db: DuckDBClient = Depends(get_db)
):
    """
    Returns targets sorted by number of pending matches.
    
    Use case: Bulk review - review all matches for "Acme Corp" at once.
    """

    alias = attach_database(username=username)

    try:
        matches_table, verified_matches_table = _get_table_names(entity_type, alias)
        
        target_table = f"finalized_{target_type}s" if target_type != "company" else "finalized_companies"
        
        query = f"""
            SELECT 
                t.id,
                t.name,
                COUNT(m.id) as pending_count,
                AVG(m.confidence_score) as avg_confidence,
                MAX(m.confidence_score) as highest_confidence
            FROM {target_table} t
            JOIN {matches_table} m ON m.target_id = t.id
            WHERE m.target_type = ?
              AND m.status = 'pending'
            GROUP BY t.id, t.name
            ORDER BY pending_count DESC
            LIMIT {limit}
        """
        
        result = db.execute(query, {"1": target_type})
        
        return [
            TargetSummaryResponse(
                target_id=row['id'],
                target_type=target_type,
                target_name=row['name'],
                pending_count=row['pending_count'],
                avg_confidence=float(row['avg_confidence']),
                highest_confidence=float(row['highest_confidence'])
            )
            for row in result
        ]
    
    except Exception as e:
        logger.error(f"Failed to fetch target summaries: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch target summaries: {str(e)}"
        )



# =============================================================================
# VERIFICATION & ACTIVE LEARNING
# =============================================================================

@router.post(
    "/verify",
    response_model=VerificationResponse,
    summary="Verify a match (human feedback)"
)

def verify_match(
    username: str,

    entity_type: Literal["transactions", "customers"],
    request: VerifyMatchRequest,

    background_tasks: BackgroundTasks = None,
    db: DuckDBClient = Depends(get_db)
):
    """
    Records human verification of a match and schedules weight retraining.
    Process:
    1. Validates match exists
    2. Records verification in verified_{entity_type}_matches table
    3. Updates match status
    4. Schedules background retraining if threshold reached (50+ verifications)
    Returns:
        VerificationResponse with status
    """

    alias = attach_database(username=username)

    # there should be an else here 
    if alias:
        logger.info('alias found')

    try:
        matches_table, verified_matches_table = _get_table_names(entity_type, alias)
        
        entity_id_column = f"{entity_type[:-1]}_id"

        match_query = f"SELECT * FROM {matches_table} WHERE id = ?"
        match_result = db.fetchone(match_query, {"1": str(request.match_id)})

        if not match_result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Match {request.match_id} not found"
            )

        learner = ActiveLearner(db, entity_type, alias)
        learner.record_verification(
            entity_id=match_result[entity_id_column],
            target_type=match_result['target_type'],
            target_id=match_result['target_id'],
            is_correct=request.is_correct,
            notes=request.notes
        )
        logger.info('checkpoint 1')
        should_retrain = learner.should_auto_retrain()
        if should_retrain and background_tasks:
            background_tasks.add_task(learner.retrain_weights)
            logger.info(f"Auto-retrain triggered for {entity_type} (50+ verifications)")

        logger.info('checkpoint 2')
        status_str = "verified" if request.is_correct else "rejected"
        logger.info(
            f"Match {request.match_id} ({entity_type}) {status_str} "
            f"(retraining: {'scheduled' if should_retrain else 'not needed'})"
        )

        return VerificationResponse(
            status="success",
            match_id=request.match_id,
            entity_type=entity_type,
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
    entity_type: Literal["transactions", "customers"],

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

    matches_table, verified_matches_table = _get_table_names(entity_type, alias)

    entity_id_column = f"{entity_type[:-1]}_id"

    try:
        # fetch match
        match_query = f"SELECT * FROM {matches_table} WHERE id = ?"
        match_result = db.fetchone(match_query, {"1": str(match_id)})
        
        if not match_result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Match {match_id} not found"
            )
        

        # revert match status
        update_query = f"""
            UPDATE {matches_table}
            SET status = 'pending', verified_at = NULL 
            WHERE id = ?
        """
        db.execute(update_query, {"1": str(match_id)})
        

        # delete verification record
        delete_query = f"""
            DELETE FROM {verified_matches_table} 
            WHERE {entity_id_column} = ? AND target_id = ?
        """
        db.execute(delete_query, {
            "1": str(match_result[entity_id_column]),
            "2": str(match_result['target_id'])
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