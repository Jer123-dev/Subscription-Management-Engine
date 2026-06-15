"""
Retry decorator for SQLite operations.
Handles transient 'database is locked' errors in async-heavy environments.
"""

import functools
import sqlite3
import time


def with_retry(retries=3, delay=0.2):
    """Decorator to retry SQLite operations on 'database is locked' errors."""
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            for attempt in range(retries):
                try:
                    return func(*args, **kwargs)
                except sqlite3.OperationalError as e:
                    if "database is locked" in str(e) and attempt < retries - 1:
                        time.sleep(delay)
                    else:
                        raise
        return wrapper
    return decorator
