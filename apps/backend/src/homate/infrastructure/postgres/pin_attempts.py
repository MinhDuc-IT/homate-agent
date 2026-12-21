"""Atomic reservations count failed and in-flight PIN checks, never store PINs.

All PIN verification endpoints share the target account's budget. A successful
check releases only its own reservation, not failures from other requests.
"""
from contextlib import contextmanager
from homate.application.authentication import PinRateLimited
from homate.infrastructure.postgres.connection import connect


class PinAttempts:
    def __init__(self, database_url, limit=5, window_seconds=900):
        self.database_url = database_url
        self.limit = limit
        self.window_seconds = window_seconds

    @contextmanager
    def check(self, subject):
        with connect(self.database_url) as conn:
            conn.execute('DELETE FROM pin_attempts WHERE window_start < now() - make_interval(secs => %s)',
                         (self.window_seconds * 2,))
            reservation = conn.execute('''INSERT INTO pin_attempts AS p (subject, attempts)
                VALUES (%s, 1) ON CONFLICT(subject) DO UPDATE SET
                attempts = CASE WHEN p.window_start <= now() - make_interval(secs => %s)
                    THEN 1 ELSE p.attempts + 1 END,
                window_start = CASE WHEN p.window_start <= now() - make_interval(secs => %s)
                    THEN now() ELSE p.window_start END
                WHERE p.attempts < %s OR p.window_start <= now() - make_interval(secs => %s)
                RETURNING window_start''', (subject, self.window_seconds, self.window_seconds,
                                           self.limit, self.window_seconds)).fetchone()
            if reservation is None:
                raise PinRateLimited(self.window_seconds)
        # The transaction commits before checking the PIN, limiting concurrent checks.
        yield
        with connect(self.database_url) as conn:
            conn.execute('''UPDATE pin_attempts SET attempts=GREATEST(attempts-1,0)
                WHERE subject=%s AND window_start=%s''', (subject, reservation['window_start']))
