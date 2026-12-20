"""Immutable model profiles and editable installations, scoped by home."""
import json
from pathlib import Path
from uuid import uuid4
from homate.infrastructure.postgres.connection import connect


class InventoryRepository:
    def __init__(self, url): self.url = url

    def initialize(self):
        profiles = json.loads((Path(__file__).parents[2] / 'resources/device_models.json').read_text(encoding='utf-8'))
        with connect(self.url) as conn:
            for model in profiles:
                conn.execute('''INSERT INTO device_models(id,name,brand,model,kind,controls,initial_state,document,document_version)
                    VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(id) DO UPDATE SET
                    document=excluded.document,document_version=excluded.document_version,
                    initial_state=excluded.initial_state''',
                    tuple(json.dumps(model[k], ensure_ascii=False) if k in ('controls','initial_state') else model[k]
                          for k in ('id','name','brand','model','kind','controls','initial_state','document','document_version')))
                for identifier in model['template_ids']:
                    conn.execute('UPDATE devices SET model_id=%s WHERE id=%s AND model_id IS NULL', (model['id'], identifier))
            conn.execute("UPDATE device_knowledge_jobs SET status='pending' WHERE status='processing'")
            conn.execute('''UPDATE device_knowledge_jobs j SET status='pending',error=NULL,updated_at=now()
                FROM devices d JOIN device_models m ON m.id=d.model_id
                WHERE j.device_id=d.id AND d.removed_at IS NULL AND j.status='ready'
                AND j.document_version IS DISTINCT FROM m.document_version''')
            for model in profiles:
                for rule in model.get('conflicts', []):
                    conn.execute('''INSERT INTO model_conflicts(model_id,conflicts_with,scope,on_conflict)
                        VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING''',
                        (model['id'], rule['model_id'], rule['scope'], rule['on_conflict']))

    def models(self):
        with connect(self.url) as conn:
            rows = conn.execute('SELECT id,name,brand,model,kind,controls FROM device_models ORDER BY name,id').fetchall()
        return [{**row, 'controls': json.loads(row['controls']), 'assignment_type': 'simulation_reference'} for row in rows]

    def create_room(self, home_id, label):
        identifier = 'room-' + uuid4().hex
        with connect(self.url) as conn:
            conn.execute('INSERT INTO rooms(id,home_id,label,sort_order) VALUES(%s,%s,%s,0)', (identifier, home_id, label))
        return {'id': identifier, 'label': label}

    def create_device(self, home_id, user_id, model_id, name, room_id, adapter):
        identifier = 'device-' + uuid4().hex
        with connect(self.url) as conn:
            model = conn.execute('SELECT * FROM device_models WHERE id=%s', (model_id,)).fetchone()
            if not model: raise LookupError('Không tìm thấy model')
            if not conn.execute('SELECT 1 FROM rooms WHERE id=%s AND home_id=%s', (room_id, home_id)).fetchone():
                raise ValueError('Phòng không thuộc nhà này')
            conn.execute('''INSERT INTO devices(id,home_id,room_id,hardware_uid,protocol,name,kind,device_type,
                capabilities,state,online,created_at,updated_at,model_id)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now(),now(),%s)''',
                (identifier, home_id, room_id, identifier, adapter, name, model['kind'], model['kind'],
                 model['controls'], model['initial_state'], int(adapter == 'simulator'), model_id))
            conn.execute('INSERT INTO device_connections(device_id,adapter) VALUES(%s,%s)', (identifier, adapter))
            # Reuse the declared simulation energy profile, never manufacturer
            # specifications as measured consumption. Readings remain estimated.
            conn.execute('''INSERT INTO device_energy_profiles(device_id,model_type,rated_power_w,standby_power_w,parameters,enabled,created_at,updated_at)
                SELECT %s,p.model_type,p.rated_power_w,p.standby_power_w,p.parameters,p.enabled,now(),now()
                FROM device_energy_profiles p JOIN devices d ON d.id=p.device_id
                WHERE d.model_id=%s ORDER BY d.created_at,d.id LIMIT 1''', (identifier, model_id))
            conn.execute('''INSERT INTO device_knowledge_jobs(device_id,home_id,requested_by)
                VALUES(%s,%s,%s)''', (identifier, home_id, user_id))
            from homate.infrastructure.postgres.household import _ensure_energy_defaults
            _ensure_energy_defaults(conn, seed_demo=False)
            conn.execute('''INSERT INTO device_conflicts(device_id,conflicts_with,scope,on_conflict)
                SELECT %s,d.id,r.scope,r.on_conflict FROM model_conflicts r JOIN devices d ON d.model_id=r.conflicts_with
                WHERE r.model_id=%s AND d.home_id=%s AND d.id!=%s AND d.removed_at IS NULL
                ON CONFLICT DO NOTHING''', (identifier, model_id, home_id, identifier))
            conn.execute('''INSERT INTO device_conflicts(device_id,conflicts_with,scope,on_conflict)
                SELECT d.id,%s,r.scope,r.on_conflict FROM model_conflicts r JOIN devices d ON d.model_id=r.model_id
                WHERE r.conflicts_with=%s AND d.home_id=%s AND d.id!=%s AND d.removed_at IS NULL
                ON CONFLICT DO NOTHING''', (identifier, model_id, home_id, identifier))
        return {'id': identifier, 'knowledge_status': 'pending'}

    def installed(self, home_id):
        with connect(self.url) as conn:
            return conn.execute('''SELECT d.id,d.name,d.room_id,d.model_id,m.name AS model_name,c.adapter,
                j.status AS knowledge_status,j.error AS knowledge_error,
                ARRAY(SELECT alias FROM device_aliases a WHERE a.device_id=d.id ORDER BY alias) AS aliases
                FROM devices d LEFT JOIN device_models m ON m.id=d.model_id
                LEFT JOIN device_connections c ON c.device_id=d.id
                LEFT JOIN device_knowledge_jobs j ON j.device_id=d.id
                WHERE d.home_id=%s AND d.removed_at IS NULL ORDER BY d.name,d.id''', (home_id,)).fetchall()

    def update(self, home_id, identifier, data):
        with connect(self.url) as conn:
            if not conn.execute('SELECT 1 FROM devices WHERE id=%s AND home_id=%s AND removed_at IS NULL FOR UPDATE', (identifier, home_id)).fetchone():
                raise LookupError('Không tìm thấy thiết bị')
            if data.get('room_id') and not conn.execute('SELECT 1 FROM rooms WHERE id=%s AND home_id=%s', (data['room_id'], home_id)).fetchone():
                raise ValueError('Phòng không thuộc nhà này')
            if 'name' in data: conn.execute('UPDATE devices SET name=%s,updated_at=now() WHERE id=%s', (data['name'], identifier))
            if 'room_id' in data: conn.execute('UPDATE devices SET room_id=%s,updated_at=now() WHERE id=%s', (data['room_id'], identifier))
            if 'aliases' in data:
                conn.execute('DELETE FROM device_aliases WHERE device_id=%s', (identifier,))
                for alias in set(data['aliases']):
                    conn.execute('INSERT INTO device_aliases(id,device_id,alias) VALUES(%s,%s,%s)', (str(uuid4()), identifier, alias))

    def remove(self, home_id, identifier):
        with connect(self.url) as conn:
            if conn.execute('''SELECT 1 FROM scene_steps s JOIN scenes c ON c.id=s.scene_id
                WHERE s.device_id=%s AND c.home_id=%s LIMIT 1''', (identifier, home_id)).fetchone() or conn.execute('''SELECT 1 FROM schedules WHERE home_id=%s AND device_id=%s AND status!='deleted' LIMIT 1''', (home_id, identifier)).fetchone():
                raise ValueError('Thiết bị đang được kịch bản hoặc lịch sử dụng. Hãy sửa hoặc xóa tham chiếu trước.')
            if not conn.execute('''UPDATE devices SET removed_at=now(),online=0,updated_at=now()
                WHERE id=%s AND home_id=%s AND removed_at IS NULL RETURNING id''', (identifier, home_id)).fetchone():
                raise LookupError('Không tìm thấy thiết bị')
            conn.execute('DELETE FROM device_knowledge_jobs WHERE device_id=%s', (identifier,))

    def knowledge(self, home_id, identifier):
        with connect(self.url) as conn:
            row = conn.execute('''SELECT m.id AS model_id,m.name,m.document,m.document_version
                FROM device_models m JOIN devices d ON d.model_id=m.id
                WHERE d.id=%s AND d.home_id=%s AND d.removed_at IS NULL''', (identifier, home_id)).fetchone()
        if not row: raise LookupError('Không tìm thấy tài liệu model của thiết bị')
        return row

    def retry(self, home_id, user_id, identifier):
        self.knowledge(home_id, identifier)
        with connect(self.url) as conn:
            conn.execute('''INSERT INTO device_knowledge_jobs(device_id,home_id,requested_by)
                VALUES(%s,%s,%s) ON CONFLICT(device_id) DO UPDATE SET status='pending',
                requested_by=excluded.requested_by,error=NULL,updated_at=now()
                WHERE device_knowledge_jobs.status!='processing' ''', (identifier, home_id, user_id))

    def claim(self, home_id):
        with connect(self.url) as conn:
            return conn.execute('''UPDATE device_knowledge_jobs SET status='processing',error=NULL,updated_at=now()
                WHERE device_id=(SELECT j.device_id FROM device_knowledge_jobs j JOIN devices d ON d.id=j.device_id
                    WHERE j.home_id=%s AND j.status='pending' AND d.removed_at IS NULL
                    ORDER BY j.updated_at,j.device_id FOR UPDATE OF j SKIP LOCKED LIMIT 1)
                RETURNING *''', (home_id,)).fetchone()

    def finish(self, identifier, document_id=None, document_version=None):
        with connect(self.url) as conn:
            conn.execute('''UPDATE device_knowledge_jobs SET status=%s,document_id=%s,error=%s,document_version=%s,updated_at=now()
                WHERE device_id=%s''', ('ready' if document_id else 'error', document_id,
                None if document_id else 'Chưa nạp được tài liệu. Admin có thể thử lại.', document_version, identifier))
