"""
Tiny migration runner: applies sql/*.sql in filename order, once each.

    python -m app.db.migrate

Uses DATABASE_ADMIN_URL (table owner). If APP_DB_ROLE is set the app role is granted access
afterwards. The app role must NOT be a superuser, otherwise row level security is bypassed.
"""

import re
from pathlib import Path

from sqlalchemy import create_engine

from app.core.config import settings
from app.core.logging import configure_logging, get_logger

log = get_logger('migrate')

_ROLE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')


def run_migrations() -> list[str]:
    url = settings.DATABASE_ADMIN_URL or settings.DATABASE_URL
    engine = create_engine(url, future=True)
    applied_now: list[str] = []
    
    files = sorted(Path(settings.SQL_DIR).glob('*.sql'))
    
    with engine.begin() as conn:
        cur = conn.connection.cursor()   # raw cursor: sql files contain % characters
        
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                filename   TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        cur.execute('SELECT filename FROM schema_migrations')
        done = {r[0] for r in cur.fetchall()}
        
        for f in files:
            if f.name in done:
                continue
            log.info('migration_applying', file=f.name)
            cur.execute(f.read_text(encoding='utf-8'))
            cur.execute('INSERT INTO schema_migrations(filename) VALUES (%s)', (f.name,))
            applied_now.append(f.name)
        
        role = settings.APP_DB_ROLE
        if role:
            if not _ROLE.match(role):
                raise ValueError('APP_DB_ROLE contains unsafe characters')
            cur.execute(f'GRANT USAGE ON SCHEMA public TO "{role}"')
            cur.execute(f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO "{role}"')
            cur.execute(f'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO "{role}"')
            cur.execute(f'REVOKE INSERT, UPDATE, DELETE ON schema_migrations FROM "{role}"')
        
        cur.close()
    
    engine.dispose()
    log.info('migrations_done', applied=applied_now)
    return applied_now


if __name__ == '__main__':
    configure_logging()
    run_migrations()
