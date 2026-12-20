"""House profiles and persistent single-home hub selection."""
from uuid import uuid4
from homate.infrastructure.postgres.connection import connect
from homate.modules.identity.domain.security import hash_pin


class HomeRepository:
    def __init__(self, url): self.url = url

    def initialize(self):
        with connect(self.url) as conn:
            conn.execute('''INSERT INTO hub_state(singleton,active_home_id)
                SELECT true,id FROM homes ORDER BY created_at,id LIMIT 1
                ON CONFLICT DO NOTHING''')
            conn.execute('INSERT INTO hub_state(singleton,active_home_id) VALUES(true,NULL) ON CONFLICT DO NOTHING')
            # An explicit demo seed can run after an empty hub was initialized.
            conn.execute('''UPDATE hub_state SET active_home_id=(SELECT id FROM homes ORDER BY created_at,id LIMIT 1),
                version=version+1 WHERE active_home_id IS NULL AND EXISTS(SELECT 1 FROM homes)''')
        return self.active()

    def active(self):
        with connect(self.url) as conn:
            return conn.execute('SELECT active_home_id,version FROM hub_state WHERE singleton=true').fetchone()

    def list(self):
        with connect(self.url) as conn:
            return conn.execute('''SELECT h.id,h.name,h.timezone,h.simulation_scene,
                (h.id=s.active_home_id) AS active FROM homes h CROSS JOIN hub_state s
                ORDER BY h.created_at,h.id''').fetchall()

    def create(self, name, admin_name, pin, timezone):
        with connect(self.url) as conn:
            return self._create(conn, name, admin_name, pin, timezone)

    def first(self, name, admin_name, pin, timezone):
        with connect(self.url) as conn:
            state = conn.execute('SELECT * FROM hub_state WHERE singleton=true FOR UPDATE').fetchone()
            if state['active_home_id'] or conn.execute('SELECT 1 FROM homes LIMIT 1').fetchone():
                raise ValueError('Hub đã có nhà. Vui lòng đăng nhập để quản lý.')
            result = self._create(conn, name, admin_name, pin, timezone)
            conn.execute('UPDATE hub_state SET active_home_id=%s,version=version+1 WHERE singleton=true', (result['id'],))
            return result

    def _create(self, conn, name, admin_name, pin, timezone):
        home_id, user_id = 'home-' + uuid4().hex, 'user-' + uuid4().hex
        conn.execute('INSERT INTO homes(id,name,timezone,created_at) VALUES(%s,%s,%s,now())',
                         (home_id, name, timezone))
        conn.execute('''INSERT INTO users(id,home_id,display_name,initial,role,pin_hash,created_at,updated_at)
                VALUES(%s,%s,%s,%s,'admin',%s,now(),now())''',
                (user_id, home_id, admin_name, admin_name[0].upper(), hash_pin(pin)))
        return {'id': home_id, 'name': name, 'admin_id': user_id}

    def activate(self, home_id, expected_version):
        with connect(self.url) as conn:
            if not conn.execute('SELECT 1 FROM homes WHERE id=%s', (home_id,)).fetchone():
                raise LookupError('Không tìm thấy nhà')
            state = conn.execute('''UPDATE hub_state SET active_home_id=%s,version=version+1,updated_at=now()
                WHERE singleton=true AND version=%s RETURNING active_home_id,version''',
                (home_id, expected_version)).fetchone()
            if not state: raise ValueError('Nhà đang hoạt động đã thay đổi. Hãy tải lại.')
        return state

    def has_pending_work(self, home_id):
        with connect(self.url) as conn:
            return bool(conn.execute('''SELECT 1 FROM agent_sessions WHERE home_id=%s
                AND (status='executing' OR busy_until>now()) LIMIT 1''', (home_id,)).fetchone()
                or conn.execute('''SELECT 1 FROM agent_plans p JOIN agent_sessions s ON s.id=p.session_id WHERE s.home_id=%s
                    AND p.status='pending' AND p.expires_at>now() LIMIT 1''', (home_id,)).fetchone()
                or conn.execute('''SELECT 1 FROM agent_actions WHERE home_id=%s
                    AND (status='executing' OR (status='pending' AND expires_at>now())) LIMIT 1''', (home_id,)).fetchone())
