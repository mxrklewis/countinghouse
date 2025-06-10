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

