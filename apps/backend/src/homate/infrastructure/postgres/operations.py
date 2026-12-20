import json
from uuid import uuid4
from homate.infrastructure.postgres.connection import connect
from homate.infrastructure.audit import execution_identity

def append_event(conn, home_id, subject, kind, status, *, details=None, notify=False):
    identity = execution_identity.get()
    conn.execute('''INSERT INTO activity_events(id,home_id,actor_id,source,subject,kind,status,details,notify)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)''', (str(uuid4()), home_id, identity['actor_id'],
        identity['source'], subject, kind, status, json.dumps(details or {}, ensure_ascii=False), notify))

class OperationsRepository:
    def __init__(self, url): self.url = url

    def list(self, home_id, user_id, *, notifications=False, limit=50, before=None):
        with connect(self.url) as conn:
            rows = conn.execute('''SELECT e.*,u.display_name AS actor_name,(r.event_id IS NOT NULL) AS is_read
                FROM activity_events e LEFT JOIN users u ON u.id=e.actor_id
                LEFT JOIN notification_reads r ON r.event_id=e.id AND r.user_id=%s
                WHERE e.home_id=%s AND (%s=false OR e.notify)
                AND (%s::timestamptz IS NULL OR e.created_at<%s::timestamptz)
                ORDER BY e.created_at DESC,e.id DESC LIMIT %s''',
                (user_id, home_id, notifications, before, before, limit)).fetchall()
        return [{**row, 'details': json.loads(row['details'])} for row in rows]

    def unread(self, home_id, user_id):
        with connect(self.url) as conn:
            return conn.execute('''SELECT count(*) AS n FROM activity_events e WHERE e.home_id=%s AND e.notify
                AND NOT EXISTS(SELECT 1 FROM notification_reads r WHERE r.event_id=e.id AND r.user_id=%s)''',
                (home_id, user_id)).fetchone()['n']

    def read(self, home_id, user_id, identifier=None):
        with connect(self.url) as conn:
            conn.execute('''INSERT INTO notification_reads(event_id,user_id)
                SELECT id,%s FROM activity_events WHERE home_id=%s AND notify
                AND (%s::uuid IS NULL OR id=%s::uuid) ON CONFLICT DO NOTHING''',
                (user_id, home_id, identifier, identifier))

    def presence(self, home_id, device_id, name, status):
        if status not in ('online', 'offline'): return False
        with connect(self.url) as conn:
            previous = conn.execute('SELECT status FROM device_presence WHERE device_id=%s FOR UPDATE', (device_id,)).fetchone()
            conn.execute('''INSERT INTO device_presence(device_id,status) VALUES(%s,%s)
                ON CONFLICT(device_id) DO UPDATE SET status=excluded.status''', (device_id,status))
            if status == 'offline' and (not previous or previous['status'] != status):
                append_event(conn, home_id, name, 'device.offline', 'failed', details={'device_id':device_id}, notify=True)
                return True
        return False
