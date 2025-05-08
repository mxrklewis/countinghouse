"""
UUID 5 - uses SHA 1
"""

import uuid

namespace = uuid.NAMESPACE_DNS

def toUUID(
    id: str
):
    return uuid.uuid5(namespace, id)





"""
Storage - Save Raw Json to db
"""

import httpx

from extras import _handle_response,serialize_for_json



def saveEntityToDb(
    entityData: list,
    tablename: str
):

    response = httpx.post(
        url = 'http://localhost:8002/database/insert/json',
        json={
            'table': tablename,
            'data': serialize_for_json(entityData)
        }
    )


    return _handle_response(response)
