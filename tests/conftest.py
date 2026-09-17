"""
shared fixtures. db tests need postgres: set TEST_DATABASE_ADMIN_URL + TEST_DATABASE_URL
(owner + a NON superuser app role), otherwise they are skipped.
"""

import os
import uuid

import pytest

os.environ.setdefault('ADMIN_API_KEY', 'test-admin-key-0123456789')
os.environ.setdefault('MASTER_KEY', '0123456789abcdef0123456789abcdef0123')
os.environ.setdefault('DATABASE_URL', os.environ.get('TEST_DATABASE_URL', 'postgresql+psycopg2://x:x@localhost/x'))
os.environ.setdefault('LOG_LEVEL', 'WARNING')
os.environ.setdefault('LOG_FORMAT', 'console')

TEST_ADMIN = os.environ.get('TEST_DATABASE_ADMIN_URL')
TEST_APP = os.environ.get('TEST_DATABASE_URL')

if TEST_ADMIN and TEST_APP:      # app.core.config.settings is created on import, so these must be set before anything imports app
    os.environ['DATABASE_URL'] = TEST_APP
    os.environ['DATABASE_ADMIN_URL'] = TEST_ADMIN
    os.environ.setdefault('APP_DB_ROLE', TEST_APP.split('//')[1].split(':')[0])


@pytest.fixture(scope='session')

def db_ready():
    if not (TEST_ADMIN and TEST_APP):
        pytest.skip('TEST_DATABASE_ADMIN_URL / TEST_DATABASE_URL not set')
    
    
    from sqlalchemy import create_engine, text
    
    if 'test' not in TEST_ADMIN.rsplit('/', 1)[-1].lower():
        pytest.exit("refusing to wipe a database whose name does not contain 'test'")
    
    eng = create_engine(TEST_ADMIN, future=True)
    with eng.begin() as c:
        c.execute(text('DROP SCHEMA public CASCADE; CREATE SCHEMA public;'))
    eng.dispose()
    
    from app.db.migrate import run_migrations
    
    run_migrations()
    return True


@pytest.fixture()

def tenant(db_ready):
    from sqlalchemy import text
    
    from app.db.session import admin_tx
    
    tid = uuid.uuid4()
    with admin_tx() as conn:
        conn.execute(text("INSERT INTO tenants (id, name) VALUES (:i, 'test tenant')"), {'i': tid})
    return tid
