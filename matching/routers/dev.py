def get_review_queue(
    request: ReviewQueueRequest,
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
        matches_table, verified_matches_table = _get_table_names(request.entity_type)

        entity_id_column = f"{request.entity_type[:-1]}_id"
        source_table = f"normalized_{request.entity_type}"

        where_clauses = [
            "m.status = 'pending'",
            f"m.confidence_score >= {request.min_confidence}",
            f"m.confidence_score <= {request.max_confidence}"
        ]
        if request.target_type:
            where_clauses.append(f"m.target_type = '{request.target_type}'")
        where_clause = " AND ".join(where_clauses)

        count_query = f"""
            SELECT COUNT(*) as total
            FROM {matches_table} m
            WHERE {where_clause}
        """
        total_result = db.fetchone(count_query)
        total = total_result['total'] if total_result else 0

        query = f"""
            SELECT 
                m.*,
                e.name as entity_name
            FROM {matches_table} m
            JOIN {source_table} e ON m.{entity_id_column} = e.id
            WHERE {where_clause}
            ORDER BY m.confidence_score DESC
            LIMIT {request.limit} OFFSET {request.offset}
        """
        result = db.execute(query)

        items = []
        for row in result:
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
                evidence=row.get('evidence', {}),
                metadata=row.get('metadata', {}),
                created_at=row['created_at']
            ))

        page = (request.offset // request.limit) + 1
        has_next = (request.offset + request.limit) < total
        has_prev = request.offset > 0

        return PaginatedMatchesResponse(
            items=items,
            total=total,
            page=page,
            page_size=request.limit,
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