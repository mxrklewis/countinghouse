import time
import json
import logging

from fastapi import APIRouter, Depends, BackgroundTasks, HTTPException, status, Query
from datetime import datetime
from typing import List
from uuid import UUID


from matching.contacts.ml.trainer import XGBoostTrainer
from matching.contacts.dependencies import get_matching_engine

from matching.schemas.contacts.requests import (
    VerifyMatchRequest,
    BatchMatchRequest
)

from matching.schemas.contacts.responses import (
    ReviewItemResponse,
    PaginatedReviewResponse,
    CompanyReviewSummaryResponse,
    BatchMatchResponse,
    VerificationResponse,
    StatsResponse,
    HealthCheckResponse
)

from api.database.session import get_db
from matching.database.client import DuckDBClient

from matching.contacts.database.models import (
    dict_to_contact,
    MATCHES, VERIFIED_MATCHES
)


from matching.contacts.core.engine import BayesianEngine

from matching.contacts.core.activelearning import ActiveLearner
from matching.contacts.core.statistics import MatchingStats



logger = logging.getLogger(__name__)

router = APIRouter()




# =============================================================================
#  HEALTH & STATUS
# =============================================================================

@router.get(
    "/health",
    response_model=HealthCheckResponse,
    summary="Health check endpoint"
)

def health_check(
    db: DuckDBClient = Depends(get_db),
    engine: BayesianEngine = Depends(get_matching_engine)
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
    
    return HealthCheckResponse(
        status="healthy" if db_connected else "degraded",
        engine_initialized=engine.blocker is not None,
        database_connected=db_connected,
        timestamp=datetime.now()
    )




# =============================================================================
#  BATCH MATCHING
# =============================================================================

@router.post(
    "/batch",
    response_model=BatchMatchResponse,
    summary="Run batch matching on contacts"
)

def run_batch_matching(
    request: BatchMatchRequest,
    db: DuckDBClient = Depends(get_db),
    engine: BayesianEngine = Depends(get_matching_engine)
):
    """
    Runs batch matching on unprocessed contacts.
    
    Process:
    1. Fetches contacts without existing matches
    2. Runs matching engine with blocking
    3. Saves matches above min_confidence threshold
    4. Auto-accepts matches above auto_accept_threshold
    
    Returns:
        BatchMatchResponse with processing statistics
    """
    start_time = time.time()
    
    try:
        # fetch contacts that haven't been matched yet
        query = f"""
            SELECT c.* 
            FROM normalized_contacts c
            WHERE c.id NOT IN (SELECT DISTINCT contact_id FROM {MATCHES})
            LIMIT {request.limit}
        """
        
        results = db.execute(query)

        contact_rows = results
        contacts = [dict_to_contact(row) for row in contact_rows]

        
        if not contacts:
            return BatchMatchResponse(
                processed=0,
                matches_found=0,
                auto_accepted=0,
                pending_review=0,
                skipped_existing=0,
                processing_time_seconds=time.time() - start_time
            )
        
        # run matching engine
        logger.info(f"Processing {len(contacts)} contacts...")
        match_candidates = engine.compute_batch_matches(contacts, db)
        
        # save matches
        saved = 0
        auto_accepted = 0
        skipped = 0
        
        for candidate in match_candidates:
            # skip if below confidence threshold
            if candidate.final_confidence < request.min_confidence:
                continue

            
            # check for existing match (idempotency)
            existing_query = f"""
                SELECT id FROM {MATCHES}
                WHERE contact_id = ? AND company_id = ?
            """

            existing = db.execute(existing_query, {
                "1": str(candidate.contact_id),
                "2": str(candidate.company_id)
            })
            
            if existing:
                skipped += 1
                continue
            


            # determine status based on confidence
            if candidate.final_confidence >= request.auto_accept_threshold:
                match_status = "auto_accepted"
                auto_accepted += 1
            else:
                match_status = "pending"
            
            # prepare evidence JSON
            evidence = {s.strategy.value: s.evidence for s in candidate.signals}
            strategies = [s.strategy.value for s in candidate.signals]
            
            # create match record
            insert_query = f"""
                INSERT INTO {MATCHES} (
                    contact_id, company_id, confidence_score, status,
                    strategies_used, evidence
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """
            
            db.execute(insert_query, {
                "1": str(candidate.contact_id),
                "2": str(candidate.company_id),
                "3": candidate.final_confidence,
                "4": match_status,
                "5": strategies,
                "6": json.dumps(evidence)
            })
            
            saved += 1
        
        db.commit()
        
        processing_time = time.time() - start_time
        
        logger.info(
            f"Batch complete: {saved} matches found, "
            f"{auto_accepted} auto-accepted in {processing_time:.2f}s"
        )
        
        return BatchMatchResponse(
            processed=len(contacts),
            matches_found=saved,
            auto_accepted=auto_accepted,
            pending_review=saved - auto_accepted,
            skipped_existing=skipped,
            processing_time_seconds=processing_time
        )
    
    except Exception as e:
        logger.error(f"Batch matching failed: {e}")
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Batch matching failed: {str(e)}"
        )




# =============================================================================
#  REVIEW QUEUES
# =============================================================================

@router.get(
    "/reviews/queue",
    response_model=PaginatedReviewResponse,
    summary="Get paginated review queue"
)

def get_review_queue(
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




@router.get(
    "/reviews/companies",
    response_model=List[CompanyReviewSummaryResponse],
    summary="Get companies with pending matches (grouped review)"
)

def get_company_review_queue(
    limit: int = Query(50, ge=1, le=200),
    db: DuckDBClient = Depends(get_db)
):
    """
    Returns companies sorted by number of pending matches.
    
    Use case: "Block review" - review all matches for Microsoft at once.
    Efficient for companies with many contacts (100+ employees).
    """
    try:
        query = f"""
            SELECT 
                co.id,
                co.name,
                co.domain,
                COUNT(m.id) as pending_count,
                AVG(m.confidence_score) as avg_confidence,
                MAX(m.confidence_score) as highest_confidence
            FROM normalized_companies co
            JOIN {MATCHES} m ON m.company_id = co.id
            WHERE m.status = 'pending'
            GROUP BY co.id, co.name, co.domain
            ORDER BY pending_count DESC
            LIMIT {limit}
        """
        
        result = db.execute(query)
        
        return [
            CompanyReviewSummaryResponse(
                company_id=row['id'],
                company_name=row['name'],
                company_domain=row.get('domain'),
                pending_count=row['pending_count'],
                avg_confidence=float(row['avg_confidence']),
                highest_confidence=float(row['highest_confidence'])
            )
            for row in result
        ]
    
    except Exception as e:
        logger.error(f"Failed to fetch company review queue: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch company queue: {str(e)}"
        )




@router.get(
    "/reviews/companies/{company_id}",
    response_model=List[ReviewItemResponse],
    summary="Get all pending matches for a specific company"
)

def get_company_matches(
    company_id: UUID,
    db: DuckDBClient = Depends(get_db)
):
    """
    Returns all pending matches for a specific company.
    Used for block review workflow.
    """
    try:
        query = f"""
            SELECT 
                m.*,
                c.first_name, c.last_name, c.email,
                co.name as company_name, co.domain as company_domain
            FROM {MATCHES} m
            JOIN normalized_contacts c ON m.contact_id = c.id
            JOIN normalized_companies co ON m.company_id = co.id
            WHERE m.company_id = ?
              AND m.status = 'pending'
            ORDER BY m.confidence_score DESC
        """
        
        result = db.execute(query, {"1": str(company_id)})
        
        if not result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No pending matches found for company {company_id}"
            )
        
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
                evidence=row.get('evidence', {}),
                created_at=row['created_at']
            ))
        
        return items
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to fetch company matches: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch company matches: {str(e)}"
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
        learner = ActiveLearner(db)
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




@router.post(
    "/retrain",
    summary="Manually trigger weight retraining"
)

def trigger_retraining(
    background_tasks: BackgroundTasks,
    db: DuckDBClient = Depends(get_db)
):
    """
    Manually triggers signal weight retraining.
    
    Use case: Force retraining after bulk verification imports.
    Normally retraining happens automatically after 50 verifications.
    """
    try:
        learner = ActiveLearner(db)
        background_tasks.add_task(learner.retrain_weights)
        
        return {
            "status": "scheduled",
            "message": "Weight retraining scheduled in background"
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
    background_tasks: BackgroundTasks,
    db: DuckDBClient = Depends(get_db)
):
    """
    Manually triggers XGBoost model retraining.
    
    Requires at least 100 verified matches for meaningful training.
    """
    try:
        # check if enough data
        count_query = f"SELECT COUNT(*) as count FROM {VERIFIED_MATCHES}"
        count_result = db.fetchone(count_query)
        count = count_result['count'] if count_result else 0
        
        if count < 100:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Insufficient training data. Need 100+ verified matches, have {count}"
            )
        
        # schedule training in background
        
        def train_xgboost():
            trainer = XGBoostTrainer(db)
            metrics = trainer.train()
            trainer.save_model()
            logger.info(f"XGBoost retraining complete. AUC: {metrics['auc']:.4f}")
        
        background_tasks.add_task(train_xgboost)
        
        return {
            "status": "scheduled",
            "message": f"XGBoost retraining scheduled ({count} verified matches available)"
        }
    
    except HTTPException:
        raise
    
    except Exception as e:
        logger.error(f"Failed to schedule XGBoost retraining: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to schedule XGBoost retraining: {str(e)}"
        )




# =============================================================================
#  STATISTICS & REPORTING
# =============================================================================

@router.get(
    "/stats",
    response_model=StatsResponse,
    summary="Get system statistics"
)

def get_statistics(db: DuckDBClient = Depends(get_db)):
    """
    Returns comprehensive system statistics report.
    
    Includes:
    - Match counts by status
    - Average confidence scores
    - Strategy performance (F1, precision, recall)
    - Verification accuracy
    """
    try:
        stats = MatchingStats(db)
        report = stats.generate_summary()
        
        return StatsResponse(
            report=report,
            timestamp=datetime.now()
        )
    

    except Exception as e:
        logger.error(f"Failed to generate statistics: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to generate statistics: {str(e)}"
        )