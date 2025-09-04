import time
import logging
import json

from fastapi import APIRouter, Depends, BackgroundTasks, HTTPException, status, Query
from typing import List, Literal, Optional
from datetime import datetime
from uuid import UUID

from matching.stripe.dependencies  import get_matching_engine
from matching.schemas.stripe.requests import (
    BatchMatchRequest,
    ReviewQueueRequest,
    VerifyMatchRequest
)

from matching.schemas.stripe.responses import (
    EntityMatchResponse,
    PaginatedMatchesResponse,
    TargetSummaryResponse,
    BatchMatchResponse,
    VerificationResponse,
    HealthCheckResponse
)

from api.database.session import get_db
from matching.database.client import DuckDBClient
from matching.stripe.ml.trainer import XGBoostTrainer
from matching.stripe.core.types import EntityType

from matching.stripe.database.models import (
    dict_to_input_entity,
    TRANSACTION_MATCHES,
    VERIFIED_TRANSACTION_MATCHES,
    CUSTOMER_MATCHES, 
    VERIFIED_CUSTOMER_MATCHES
)

from matching.stripe.core.engine import IntelligentHierarchicalMatcher

from matching.stripe.core.activelearning import ActiveLearner
from matching.stripe.core.types import EntityType



logger = logging.getLogger(__name__)

router = APIRouter()




# =============================================================================
# HEALTH & STATUS
# =============================================================================

@router.get(
    "/health",
    response_model=HealthCheckResponse,
    summary="Health check endpoint"
)

def health_check(
    db: DuckDBClient = Depends(get_db),
    engine: IntelligentHierarchicalMatcher = Depends(get_matching_engine)
):
    """
    Returns API health status and engine initialization state.
    """
    try:
        # test database connection
        db.execute("SELECT 1")
        db_connected = True
    
    except Exception as e:
        logger.error(f"Database connection failed: {e}")
        db_connected = False
    

    # get target counts
    targets_loaded = {
        "companies": len(engine.companies),
        "contacts": len(engine.contacts),
        "deals": len(engine.deals)
    }
    
    return HealthCheckResponse(
        status="healthy" if db_connected else "degraded",
        engine_initialized=len(engine.companies) > 0,
        database_connected=db_connected,
        targets_loaded=targets_loaded,
        timestamp=datetime.now()
    )



# exact function also in stripe.engine (incase you make changes, update there too)

def _get_table_names(entity_type) -> tuple:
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
        return (TRANSACTION_MATCHES, VERIFIED_TRANSACTION_MATCHES)
    
    elif entity_type == EntityType.CUSTOMERS:
        return (CUSTOMER_MATCHES, VERIFIED_CUSTOMER_MATCHES)
    
    else:
        return (None, None)



# =============================================================================
# BATCH MATCHING
# =============================================================================

@router.post(
    "/batch",
    response_model=BatchMatchResponse,
    summary="Run batch matching on transactions or customers"
)

def run_batch_matching(
    request: BatchMatchRequest,
    db: DuckDBClient = Depends(get_db),
    engine: IntelligentHierarchicalMatcher = Depends(get_matching_engine)
):
    """
    Runs hierarchical batch matching on transactions or customers.
    
    Process:
    1. Loads entities from normalized_transactions or normalized_customers (based on entity_type)
    2. Runs hierarchical matching (name → email → domain → phone → location)
    3. Saves matches to transaction_matches or customer_matches (based on entity_type)
    4. Auto-accepts high-confidence matches (>= 0.9 with trust signals)
    
    Returns:
        BatchMatchResponse with statistics
    """

    start_time = time.time()
    
    try:
        source_table = f"normalized_{request.entity_type}"
        matches_table, verified_matches_table = _get_table_names(request.entity_type)

        if isinstance(request.entity_type, str):
            entity_id_column = f"{request.entity_type[:-1]}_id"
        else:     
            entity_id_column = f"{request.entity_type.value[:-1]}_id"
        
        
        subquery = f"SELECT DISTINCT {entity_id_column} FROM {matches_table}"

        query = f"""
            SELECT e.* 
            FROM {source_table} e
            WHERE e.id NOT IN ({subquery})
            LIMIT {request.limit}
        """
        
        entity_rows = db.execute(query)
        entities = [dict_to_input_entity(row) for row in entity_rows]
        
        if not entities:
            return BatchMatchResponse(
                entity_type=request.entity_type,
                processed=0,
                matches_found=0,
                auto_accepted=0,
                pending_review=0,
                skipped_existing=0,
                processing_time_seconds=time.time() - start_time,
                matches_by_target={"company": 0, "contact": 0, "deal": 0}
            )
        
        logger.info(f"Processing {len(entities)} {request.entity_type}...")

        match_candidates = engine.match_batch(entities, request.entity_type, db)
        
        saved = 0
        auto_accepted = 0
        skipped = 0
        matches_by_target = {"company": 0, "contact": 0, "deal": 0}
        
        for candidate in match_candidates:
            if candidate.final_confidence < request.min_confidence:
                continue
            
            existing_query = f"""
                SELECT id FROM {matches_table} 
                WHERE {entity_id_column} = ? 
                  AND target_type = ? 
                  AND target_id = ?
            """
            existing = db.fetchone(existing_query, {
                "1": str(candidate.entity_id),
                "2": candidate.target_type.value,
                "3": str(candidate.target_id)
            })
            
            if existing:
                skipped += 1
                continue
            
            if candidate.final_confidence >= request.auto_accept_threshold and candidate.has_trust_signal():
                match_status = "auto_accepted"
                auto_accepted += 1
            else:
                match_status = "pending"
            
            evidence = {s.strategy.value: s.evidence for s in candidate.signals}
            signals_used = [s.strategy.value for s in candidate.signals]
            metadata = candidate.metadata
            
            insert_query = f"""
                INSERT INTO {matches_table} (
                    {entity_id_column}, target_type, target_id, 
                    confidence_score, status, signals_used, evidence, metadata
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """
            
            db.execute(insert_query, {
                "1": str(candidate.entity_id),
                "2": candidate.target_type.value,
                "3": str(candidate.target_id),
                "4": candidate.final_confidence,
                "5": match_status,
                "6": signals_used,
                "7": json.dumps(evidence),
                "8": json.dumps(metadata)
            })
            
            saved += 1
            matches_by_target[candidate.target_type.value] += 1
        
        db.commit()
        processing_time = time.time() - start_time
        
        logger.info(
            f"Batch complete: {saved} matches found, "
            f"{auto_accepted} auto-accepted in {processing_time:.2f}s"
        )
        
        return BatchMatchResponse(
            entity_type=request.entity_type,
            processed=len(entities),
            matches_found=saved,
            auto_accepted=auto_accepted,
            pending_review=saved - auto_accepted,
            skipped_existing=skipped,
            processing_time_seconds=processing_time,
            matches_by_target=matches_by_target
        )
    
    except Exception as e:
        logger.error(f"Batch matching failed: {e}")
        db.rollback()
        
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Batch matching failed: {str(e)}"
        )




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

    try:
        # validate confidence range
        if max_confidence < min_confidence:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="max_confidence must be >= min_confidence"
            )
        
        matches_table, verified_matches_table = _get_table_names(entity_type)
    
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
    entity_type: Literal["transactions", "customers"] = Query(..., description="Entity type"),
    target_type: Literal["company", "contact", "deal"] = Query(..., description="Target type to group by"),
    limit: int = Query(50, ge=1, le=200),
    db: DuckDBClient = Depends(get_db)
):
    """
    Returns targets sorted by number of pending matches.
    
    Use case: Bulk review - review all matches for "Acme Corp" at once.
    """

    try:
        matches_table, verified_matches_table = _get_table_names(entity_type)
        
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




@router.get(
    "/reviews/target/{target_id}",
    response_model=List[EntityMatchResponse],
    summary="Get all pending matches for a specific target"
)

def get_target_matches(
    target_id: UUID,
    entity_type: Literal["transactions", "customers"] = Query(..., description="Entity type"),
    target_type: Literal["company", "contact", "deal"] = Query(..., description="Target type"),
    db: DuckDBClient = Depends(get_db)
):
    """
    Returns all pending matches for a specific target.
    Used for bulk review workflow.
    """

    try:
        matches_table, verified_matches_table = _get_table_names(entity_type)
    
        entity_id_column = f"{entity_type[:-1]}_id"
        source_table = f"normalized_{entity_type}"
        
        query = f"""
            SELECT 
                m.*,
                e.name as entity_name
            FROM {matches_table} m
            JOIN {source_table} e ON m.{entity_id_column} = e.id
            WHERE m.target_id = ?
              AND m.target_type = ?
              AND m.status = 'pending'
            ORDER BY m.confidence_score DESC
        """
        
        result = db.execute(query, {"1": str(target_id), "2": target_type})
        
        if not result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No pending matches found for {target_type} {target_id}"
            )
        
        # get target name once
        target_name = _get_target_name(db, target_type, target_id)
        
        items = []
        for row in result:
            items.append(EntityMatchResponse(
                match_id=row['id'],
                entity_id=row[entity_id_column],
                target_type=row['target_type'],
                target_id=row['target_id'],
                target_name=target_name,
                confidence=row['confidence_score'],
                status=row['status'],
                signals=row.get('signals_used', []),
                evidence=row.get('evidence', {}),
                metadata=row.get('metadata', {}),
                created_at=row['created_at']
            ))
        
        return items
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to fetch target matches: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch target matches: {str(e)}"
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

    try:
        matches_table, verified_matches_table = _get_table_names(entity_type)
        
        entity_id_column = f"{entity_type[:-1]}_id"

        match_query = f"SELECT * FROM {matches_table} WHERE id = ?"
        match_result = db.fetchone(match_query, {"1": str(request.match_id)})

        if not match_result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Match {request.match_id} not found"
            )

        learner = ActiveLearner(db, entity_type)
        learner.record_verification(
            entity_id=match_result[entity_id_column],
            target_type=match_result['target_type'],
            target_id=match_result['target_id'],
            is_correct=request.is_correct,
            notes=request.notes
        )

        should_retrain = learner.should_auto_retrain()
        if should_retrain and background_tasks:
            background_tasks.add_task(learner.retrain_weights)
            logger.info(f"Auto-retrain triggered for {entity_type} (50+ verifications)")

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




@router.post(
    "/retrain",
    summary="Manually trigger weight retraining"
)
def trigger_retraining(
    entity_type: Literal["transactions", "customers"] = Query(..., description="Entity type to retrain for"),
    background_tasks: BackgroundTasks = None,
    db: DuckDBClient = Depends(get_db)
):
    """
    Manually triggers signal weight retraining for transactions or customers.
    
    Use case: Force retraining after bulk verification imports.
    """
    try:
        learner = ActiveLearner(db, entity_type)
        
        if background_tasks:
            background_tasks.add_task(learner.retrain_weights)
        else:
            learner.retrain_weights()
        
        return {
            "status": "scheduled" if background_tasks else "completed",
            "entity_type": entity_type,
            "message": f"Weight retraining {'scheduled' if background_tasks else 'completed'} for {entity_type}"
        }
    
    except Exception as e:
        logger.error(f"Failed to schedule retraining: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to schedule retraining: {str(e)}"
        )




@router.post(
    "/retrain/xgboost",
    summary="Manually trigger XGBoost model retraining"
)
def trigger_xgboost_retraining(
    entity_type: str = Query("transactions", regex="^(transactions|customers)$", description="Entity type to train on"),
    background_tasks: BackgroundTasks = BackgroundTasks(),
    db: DuckDBClient = Depends(get_db)
):
    """
    Manually triggers XGBoost model retraining for specified entity type.
    
    Requires at least 100 verified matches for meaningful training.
    
    Args:
        entity_type: "transactions" or "customers" - which entity type to train on
        background_tasks: FastAPI background tasks
        db: Database client
    
    Returns:
        Status message with verification count
    
    Process:
    1. Checks if sufficient verified matches exist (100+ recommended)
    2. Schedules training in background (doesn't block response)
    3. Trains on signal patterns only (no PII)
    4. Saves model to entity_matching_xgb.model
    5. Model is automatically loaded on next API restart
    
    Privacy: Trains on aggregate signal patterns without using entity/target IDs.
    """
    try:
        
        # determine which verified matches table to check
        table_name = f"verified_{entity_type[:-1]}_matches"  # transactions → transaction_matches
        
        # check if enough data exists
        count_query = f"SELECT COUNT(*) as count FROM {table_name}"
        count_result = db.fetchone(count_query)
        count = count_result['count'] if count_result else 0
        
        if count < 100:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Insufficient training data for {entity_type}. Need 100+ verified matches, have {count}"
            )
        
        # schedule training in background
        entity_enum = EntityType.TRANSACTIONS if entity_type == "transactions" else EntityType.CUSTOMERS
        
        def train_xgboost():
            """Background task for training XGBoost model"""
            try:
                trainer = XGBoostTrainer(db, entity_enum)
                metrics = trainer.train()
                trainer.save_model()
                logger.info(
                    f"✓ XGBoost retraining complete for {entity_type}. "
                    f"AUC: {metrics['auc']:.4f}, Samples: {metrics['n_train'] + metrics['n_test']}"
                )
            except Exception as e:
                logger.error(f"✗ XGBoost training failed for {entity_type}: {e}")
        
        background_tasks.add_task(train_xgboost)
        
        return {
            "status": "scheduled",
            "entity_type": entity_type,
            "message": f"XGBoost retraining scheduled for {entity_type} ({count} verified matches available)",
            "note": "Training runs in background. Model will be saved to entity_matching_xgb.model"
        }
    
    except HTTPException:
        raise
    
    except Exception as e:
        logger.error(f"Failed to schedule XGBoost retraining: {e}")
        
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to schedule XGBoost retraining: {str(e)}"
        )