"""
Enum Models: Basic Sorting & Filtering
"""

from enum import Enum



# SORTING
class SortOption(str, Enum):
    ID = "id"
    DATE = "date"
    ALPHA = "alphabetical"
    IMPORTANCE = "importance"
    AMOUNT = "amount"


class SortDirection(str, Enum):
    ASC = "asc"
    DESC = "desc"




# FILTERING
class TimeRange(str, Enum):
    TODAY = "today"
    WEEK = "past_week"
    MONTH = "past_month"
    ALL = "all_time"