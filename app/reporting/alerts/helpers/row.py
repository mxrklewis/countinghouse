"""
Row: one snapshot row, with missing values that can never trigger a rule.
"""


class Missing(float):
    """
    The value of a column that is empty or absent. 
    It is NaN, so every comparison with it is False, and it counts as False in an `if`.
    """

    def __bool__(self) -> bool:
        return False



MISSING = Missing('nan')



class Row:
    """
    One snapshot row
    
    - Read like row.mrr_usd.
    - An empty column comes back as MISSING, so a rule can never fire because of a missing value.

    Row also remembers which columns the rule read; they are saved with the alert as its evidence.
    """

    def __init__(
        self, 
        values: dict

    ):
        
        self.values = values
        self.columns_read: dict = {}

    def __getattr__(
        self, 
        column: str

    ):
        
        value = self.values.get(column)
        self.columns_read[column] = value
        
        return MISSING if value is None else value


    def get(
        self, 
        column: str, 
        default=None

    ):
        
        """
        For text columns that may be empty, e.g. row.get('account_name') or row.account_id
        """
        value = self.values.get(column)
        
        return default if value is None else value
