from typing import Dict
from datetime import datetime, timedelta

from api.database.initialize import execute_query, execute_insert, logger




# ============================================================================================
#  ensure target table exists
# ============================================================================================
def check_target_table_exists(config: Dict) -> bool:
    
    table_name = config['target_table']['name']
    table_schema = config['target_table'].get('schema', 'public')
    

    try:

        query = """
                SELECT EXISTS (
                    SELECT FROM information_schema.tables
                    WHERE table_schema = :table_schema
                    AND table_name = :table_name
                );
        """

        result = execute_query(query, {
            "table_schema": table_schema,
            "table_name": table_name
        })
        

        exists = result[0][0] if result else False
        

        if exists:
            logger.info(f"✅ Target table '{table_name}' exists")
        else:
            logger.warning(f"❌ Target table '{table_name}' does not exist")
        

        return exists
        

    except Exception as e:
        logger.error(f"Error checking target table existence: {str(e)}")
        return False






# ============================================================================================
#  create indexes defined in config
# ============================================================================================

def ensure_target_table_indexes(config: Dict):
    
    table_name = config['target_table']['name']
    indexes = config['target_table'].get('indexes', [])
    

    for index in indexes:
        index_name = index['name']
        columns = ", ".join(index['columns'])
        
        try:
            query = f"""
                    CREATE INDEX IF NOT EXISTS {index_name}
                    ON {table_name} ({columns});
            """
            execute_insert(query)
            logger.info(f"✅ Index ensured: {index_name}")
        

        except Exception as e:
            logger.warning(f"Index creation warning ({index_name}): {str(e)}")





# ============================================================================================
#  validate target table has data
# ============================================================================================

def validate_target_table_data(config: Dict) -> bool:
    
    table_name = config['target_table']['name']
    require_data = config['target_table']['require_rows']
    

    if not require_data:
        return True
    

    try:
        query = f"SELECT 1 FROM {table_name} LIMIT 1;"
        result = execute_query(query)
        

        if result:
            logger.info(f"✅ Target table '{table_name}' has data")
            return True
        else:
            logger.warning(f"⚠️ Target table '{table_name}' is empty")
            return False
        

    except Exception as e:
        logger.error(f"Error validating target table data: {str(e)}")
        return False






# ============================================================================================
#  Retention cleanup (YAML-driven, soft or hard delete)
# ============================================================================================

def apply_retention_policy(config: Dict) -> Dict:

    table_cfg = config["target_table"]
    retention = table_cfg.get("retention", {})

    schema = table_cfg.get("schema", "public")
    table_name = table_cfg["name"]


    result = {
        "schema": schema,
        "table": table_name,
        "status": "skipped",
        "mode": None,
        "rows_affected": 0,
        "cutoff_date": None,
        "error": None,
    }


    if not retention.get("enabled", False):
        logger.info("Retention disabled — skipping cleanup")
        return result


    date_column = retention["date_column"]
    days_to_keep = retention["days_to_keep"]
    delete_mode = retention.get("delete_mode", "hard")


    cutoff_date = (
        datetime.utcnow().date() - timedelta(days=days_to_keep)
    )


    result["mode"] = delete_mode
    result["cutoff_date"] = cutoff_date.isoformat()


    try:
        if delete_mode == "hard":
            sql = f"""
                DELETE FROM {schema}.{table_name}
                WHERE {date_column} < :cutoff_date
            """

        elif delete_mode == "soft":
            soft_col = retention.get("soft_delete_column")
            if not soft_col:
                raise RuntimeError(
                    "soft_delete_column must be set for soft deletes"
                )

            sql = f"""
                UPDATE {schema}.{table_name}
                SET {soft_col} = TRUE
                WHERE {date_column} < :cutoff_date
            """

        else:
            raise RuntimeError(f"Unknown delete_mode: {delete_mode}")


        rows_affected = execute_insert(
            sql,
            {"cutoff_date": cutoff_date}
        )

        result["rows_affected"] = rows_affected or 0
        result["status"] = "success"

        logger.info(
            f"✅ Retention applied on {schema}.{table_name} "
            f"(mode={delete_mode}, rows={result['rows_affected']})"
        )

        return result


    except Exception as e:
        result["status"] = "failed"
        result["error"] = str(e)

        logger.error(
            f"❌ Retention failed on {schema}.{table_name}: {str(e)}"
        )

        raise





# ============================================================================================
#  master entrypoint for target table management
# ============================================================================================
def manage_target_table(config: Dict) -> Dict[str, bool]:

    status = {}
    

    status['exists'] = check_target_table_exists(config)
    

    if status['exists']:
        ensure_target_table_indexes(config)
        status['has_data'] = validate_target_table_data(config)
        
    else:
        status['has_data'] = False
    

    return status