from functools import partial
from api.database.upsertexecutors import upsert_record


ALL_REVENUE_DATA_UPSERT_SQL = """

"""


all_revenue_data_upsert = partial(
    upsert_record,
    sql=ALL_REVENUE_DATA_UPSERT_SQL,
)

all_revenue_data_upsert.__name__ = "all_revenue_data_upsert"