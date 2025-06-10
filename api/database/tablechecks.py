"""
FILE : TABLE CHECKS
==========================================================================================
"""

from typing import Dict

from api.database.initialize import execute_query, logger



# ============================================================================================
#  Check if a table exists in the database 
# ============================================================================================

def check_table_exists(config: Dict, table_name: str) -> bool:

    table_schema = config['database']['schema']


    try:
        query = """
                SELECT EXISTS (
                    SELECT FROM information_schema.tables
                    WHERE table_schema = :table_schema
                    AND table_name = :table_name
                );
        """

        result = execute_query(query, {"table_schema": table_schema, "table_name": table_name})
        exists = result[0][0] if result else False


        if exists:
            logger.info(f"✅ Table '{table_name}' exists")
        else:
            logger.warning(f"❌ Table '{table_name}' does not exist")


        return exists


    except Exception as e:
        logger.error(f"Error checking table '{table_name}': {str(e)}")
        return False






# ============================================================================================
#  Validate table columns | returns: bool
# ============================================================================================

def validate_table_columns(config: Dict, table_name: str) -> bool:

    table_schema = config['database']['schema']


    try:
        query = """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_name = :table_name
                AND table_schema = :table_schema
        """

        result = execute_query(query, {"table_schema": table_schema, "table_name": table_name})
        columns = [row[0] for row in result]


        required_columns = config['database']['required_tables'][table_name]['columns']
        missing_columns = [col for col in required_columns if col not in columns]


        if missing_columns:
            logger.error(f"Missing columns in {table_name.upper()} table: {missing_columns}")
            return False

        logger.info(f"✅ {table_name.upper()} table has all required columns")
        return True


    except Exception as e:
        logger.error(f"Error validating columns for '{table_name}': {str(e)}")
        return False



0


# ============================================================================================
#  Validate table has at least one row | returns: bool
# ============================================================================================

def validate_table_data(config: Dict, table_name: str) -> bool:

    try:
        query = f"SELECT 1 FROM {table_name} LIMIT 1;"
        result = execute_query(query)

        if result:
            logger.info(f"✅ Table '{table_name}' has at least one row")
            return True
        else:
            logger.warning(f"⚠️ Table '{table_name}' is empty")
            return False


    except Exception as e:
        logger.error(f"Error validating data for table '{table_name}': {str(e)}")
        return False








# ============================================================================================
#  Validate all tables | returns: dict w status per table and per check
# ============================================================================================

def validate_all_tables(config: Dict) -> Dict[str, Dict[str, bool]]:

    table_status = {}


    for table_name in config['database']['required_tables'].keys():
        
        exists = check_table_exists(config, table_name)
        columns = validate_table_columns(config, table_name) if exists else False
        has_data = validate_table_data(config, table_name) if exists else False

        table_status[table_name] = {
            "exists": exists,
            "columns": columns,
            "has_data": has_data
        }


    return table_status