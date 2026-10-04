import json

from fastapi import APIRouter, Request, HTTPException, status
from fastapi.responses import JSONResponse

from svix.webhooks import Webhook, WebhookVerificationError

from app.auth.database_sync import (
    create_user_sync,
    update_user_sync,
    delete_user_sync
)

from app.core.config import settings
from app.core.logging import get_logger



WEBHOOK_SECRET = settings.CLERK_WEBHOOK_SECRET


log = get_logger('webhook')

router = APIRouter()




@router.post('/clerk', status_code=status.HTTP_201_CREATED)


async def handle_clerk_webhook(
    request: Request
):

    # create a Webhook instance
    webhook = Webhook(WEBHOOK_SECRET)

    body = await request.body()

    try:
        # verify the webhook signature 
        webhook.verify(body, dict(request.headers))

        # verify() does not return the event in new versions
        event = json.loads(body)


    except (WebhookVerificationError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail='Invalid webhook signature'
        )


    # extract user data from the event payload
    event_data = event.get('data', {})

    first_name = event_data.get('first_name') or ''
    last_name = event_data.get('last_name') or ''

    user_data = {
        'clerk_id': event_data.get('id'),
        'name': f'{first_name} {last_name}' or event_data.get('id')
    }


    event_type = event.get('type')


    # handle the event types
    if event_type == 'user.created':
        data = create_user_sync(user_data)
        log.info(
            'user_created',
            id=data.get('id'),
            timestamp=data.get('created_at')
        )

    elif event_type == 'user.updated':
        data = update_user_sync(user_data)
        log.info(
            'user_updated',
            id=data.get('id'),
            timestamp=data.get('updated_at')
        )


    elif event_type == 'user.deleted':  
        data = delete_user_sync(user_data)
        log.info(
            'user_deleted',
            id=data.get('id'),
            timestamp=data.get('deleted_at')
        )


    else:
        # an event we do not handle: answer 2xx so clerk stops retrying
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={'status': 'ignored'}
        )


    return {
        'status': 'success',
        'data': data
    }
