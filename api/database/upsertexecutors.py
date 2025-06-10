from typing import Callable, Dict, List

from api.database.initialize import execute_insert, logger




# ============================================================================================
#  generic UPSERT executor
# ============================================================================================
def upsert_record(
    params: Dict,
    sql: str,
    entity_name: str | None = None
) -> bool:

    try:
        execute_insert(sql, params)
        return True

    except Exception as e:
        label = entity_name or "record"
        logger.error(f"❌ UPSERT failed for {label}: {str(e)}")
        logger.error(f"Params: {params}")
        return False




# ============================================================================================
#  Generic batch upsert executor
# ============================================================================================

def batch_upsert(
    records: List[Dict],
    upsert_fn: Callable[[Dict], bool],
    entity_name: str
) -> Dict[str, int]:

    success_count = 0
    error_count = 0

    # NOTE: For max performance, this loop can be replaced with a single bulk insert operation 
    # using psycopg2.execute_values.
    for record in records:
        if upsert_fn(record):
            success_count += 1
        else:
            error_count += 1


    logger.info(
        f"{entity_name} batch upsert completed: "
        f"{success_count} success, {error_count} errors"
    )

    return {
        "success_count": success_count,
        "error_count": error_count,
        "total_records": len(records)
    }