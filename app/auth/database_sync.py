from sqlalchemy import text

from app.db.session import admin_tx
from datetime import datetime, timezone


def create_user_sync (
    user_data: dict,
):

    with admin_tx() as conn:              
        new_tenant = conn.execute(
            text("""
                INSERT INTO tenants (name, clerk_id) 
                VALUES (:name, :clerk_id)
                ON CONFLICT (clerk_id) 
                DO NOTHING
                RETURNING id, created_at
            """), 
            
            {'name': user_data.get('name'), 
             'clerk_id': user_data.get('clerk_id')}

        ).mappings().one()  # gives us a "dict of columns we asked for"
    
        
    return {
        'id': new_tenant['id'], 
        'name': user_data.get('name'), 
        'clerk_id': user_data.get('clerk_id'),
        'status': 'created',
        'created_at': new_tenant['created_at']
    }




def update_user_sync (
    user_data: dict,
):

    updated_at = datetime.now(timezone.utc).isoformat()

    with admin_tx() as conn:
        updated_tenant = conn.execute(
            text("""
                UPDATE tenants 
                SET name = :name, updated_at = :updated_at
                WHERE clerk_id = :clerk_id
                RETURNING id, name, updated_at
            """), 
            
            {'name': user_data.get('name'), 
             'clerk_id': user_data.get('clerk_id'),
             'updated_at': updated_at}

        ).mappings().first()


    return {
        'id': updated_tenant['id'], 
        'name': updated_tenant['name'], 
        'clerk_id': user_data.get('clerk_id'),
        'status': 'updated',
        'updated_at': updated_tenant['updated_at']
    }




def delete_user_sync (
    user_data: dict,
):

    deleted_at = datetime.now(timezone.utc).isoformat()

    # soft delete: 
    # a real DELETE would leave the tenant's data behind with nothing pointing to them. 

    with admin_tx() as conn:
        tenant = conn.execute(
            text("""
                UPDATE tenants
                SET status = 'deleted', deleted_at = :deleted_at
                    WHERE clerk_id = :clerk_id
                RETURNING id, name
            """), 
            
            {'clerk_id': user_data.get('clerk_id'),
             'deleted_at': deleted_at}

        ).mappings().first()

    
    return {
        'id': tenant['id'] if tenant else None,
        'name': tenant['name'] if tenant else None,
        'clerk_id': user_data.get('clerk_id') if tenant else None,
        'status': 'deleted' if tenant else 'not_found',
        'deleted_at': deleted_at if tenant else None
    }