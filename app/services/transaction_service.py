"""Transaction boundaries for API commands and consistent read snapshots."""
from functools import wraps
import sqlite3
from flask import jsonify
from app.db import get_db

def transactional_write(fn):
    """Serialize SQLite writers before reads used to validate state."""
    @wraps(fn)
    def wrapped(*args, **kwargs):
        db = get_db()
        try:
            db.execute('BEGIN IMMEDIATE')
            return fn(*args, **kwargs)
        except sqlite3.OperationalError as exc:
            if 'locked' in str(exc).lower() or 'busy' in str(exc).lower():
                return jsonify(error='Banco ocupado. Tente novamente.'), 503
            raise
        finally:
            if db.in_transaction:
                db.rollback()
    return wrapped

def consistent_read(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        db = get_db()
        db.execute('BEGIN')
        try:
            return fn(*args, **kwargs)
        finally:
            if db.in_transaction:
                db.rollback()
    return wrapped
