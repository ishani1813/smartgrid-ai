"""Thin psycopg2 connection helper.

Kept deliberately simple (no ORM) so the query layer stays transparent and
easy to reason about for a portfolio-sized service. Swap for SQLAlchemy +
Alembic migrations if this grows into a larger production codebase.
"""
import psycopg2
import psycopg2.extras

from app.config import settings


def get_connection():
    conn = psycopg2.connect(settings.database_url)
    conn.autocommit = True
    return conn


def fetch_all(query: str, params: tuple = ()) -> list[dict]:
    with get_connection() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(query, params)
            return [dict(row) for row in cur.fetchall()]
