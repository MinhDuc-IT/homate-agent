"""Hub selection, empty homes and cross-home authorization on disposable PostgreSQL."""
from test_software import client, admin
from homate.infrastructure.postgres import household
from homate.infrastructure.postgres.connection import connect


def login(client, user_id, home_id=None):
    response = client.post('/api/dashboard/auth/login', json={'user_id': user_id, 'pin': '1234', 'home_id': home_id})
    assert response.status_code == 200, response.text
    return {'Authorization': 'Bearer ' + response.json()['access_token']}


def test_create_switch_and_return_keeps_homes_isolated(client, admin):
    original = client.get('/api/dashboard/home').json()
    before = client.get('/api/dashboard/devices', headers=admin).json()
    member = login(client, 'vinh')
    payload = {'name': 'Nhà mới', 'admin_name': 'Chủ nhà', 'pin': '1234'}
    assert client.post('/api/dashboard/homes', json=payload).status_code == 401
    assert client.post('/api/dashboard/homes', json=payload, headers=member).status_code == 403
    created = client.post('/api/dashboard/homes', json=payload, headers=admin)
    assert created.status_code == 201, created.text
    new = created.json()
    profile = client.get('/api/dashboard/home', params={'home_id': new['id']}).json()
    assert profile['rooms'] == [] and profile['simulation_scene'] is None
    assert [u['id'] for u in profile['members']] == [new['admin_id']]
    household.init_and_seed(client.app.state.database_url)
    assert household.load_devices(client.app.state.database_url, new['id']) == []
    assert client.post('/api/dashboard/auth/login', json={'user_id': 'minh-duc', 'home_id': new['id'], 'pin': '1234'}).status_code == 401
    assert client.post(f"/api/dashboard/homes/{new['id']}/activate", headers=member).status_code == 403
    token = admin['Authorization'].split(' ', 1)[1]
    with client.websocket_connect('/ws/devices?token=' + token) as socket:
        assert socket.receive_json()['type'] == 'snapshot'
        activated = client.post(f"/api/dashboard/homes/{new['id']}/activate", headers=admin, json={'user_id':new['admin_id'],'pin':'1234'})
        assert socket.receive_json()['type'] == 'home.changed'
    assert activated.status_code == 200, activated.text
    assert client.app.state.home_repository.active()['active_home_id'] == new['id']
    assert client.get('/api/dashboard/devices', headers=admin).status_code == 401
    # A refresh cookie from the old activation cannot restore a session.
    assert client.post('/api/dashboard/auth/refresh').status_code == 401
    new_admin = login(client, new['admin_id'], new['id'])
    from fastapi.testclient import TestClient
    from homate.software_bootstrap import create_app
    from test_software import stopped_runtime
    with stopped_runtime(client), TestClient(create_app(client.app.state.database_url, start_workers=False)) as restarted:
        assert restarted.get('/api/dashboard/home').json()['id'] == new['id']
        assert restarted.get('/api/dashboard/devices', headers=new_admin).json() == []
    assert client.get('/api/dashboard/devices', headers=new_admin).json() == []
    assert client.get('/api/dashboard/devices/light-living', headers=new_admin).status_code == 404
    assert client.get('/api/dashboard/simulation', headers=new_admin).json()['scene_id'] is None
    assert client.get('/api/dashboard/speech/preferences', headers=new_admin).json()['provider'] == 'local'
    # Room IDs are not limited to the original scene's room names.
    room = client.post('/api/dashboard/inventory/rooms', headers=new_admin, json={'label': 'Phòng đọc sách'}).json()
    catalog = client.get('/api/dashboard/inventory/models', headers=new_admin).json()
    model = next(m for m in catalog if m['kind'] == 'bulb' and any(c['key'] == 'power' for c in m['controls']))
    payload = {'model_id': model['id'], 'room_id': room['id'], 'name': 'Đèn đọc sách'}
    added = client.post('/api/dashboard/inventory/devices', headers=new_admin, json=payload)
    assert added.status_code == 201, added.text
    device_id = added.json()['id']
    assert added.json()['knowledge_status'] == 'pending'
    control = client.post(f'/api/dashboard/devices/{device_id}/actions', headers=new_admin, json={'key': 'power', 'value': True})
    assert control.status_code == 200 and control.json()['device']['state']['power'] is True
    assert client.patch(f'/api/dashboard/inventory/devices/{device_id}', headers=new_admin, json={'controls': []}).status_code == 422
    assert client.patch(f'/api/dashboard/inventory/devices/{device_id}', headers=new_admin, json={'name': 'Đèn mới', 'aliases': ['đèn bàn']}).status_code == 200
    from uuid import uuid4
    snapshot = client.post('/api/dashboard/agent/tools', headers=new_admin,
        json={'request_id': str(uuid4()), 'tool': 'get_home_snapshot', 'arguments': {}}).json()
    assert snapshot['devices'][0]['aliases'] == ['đèn bàn']
    assert client.post('/api/dashboard/inventory/devices', headers=new_admin, json={**payload, 'room_id': original['rooms'][0]['id']}).status_code == 400
    removed = client.delete(f'/api/dashboard/inventory/devices/{device_id}', headers=new_admin)
    assert removed.status_code == 200, removed.text
    assert client.get('/api/dashboard/devices', headers=new_admin).json() == []
    response = client.post(f"/api/dashboard/homes/{original['id']}/activate", headers=new_admin, json={'user_id':'minh-duc','pin':'1234'})
    assert response.status_code == 200, response.text
    # Old tokens stay invalid even after switching back to the same house.
    assert client.get('/api/dashboard/devices', headers=admin).status_code == 401
    current = login(client, 'minh-duc', original['id'])
    assert client.get('/api/dashboard/devices', headers=current).json() == before


def test_switch_rejects_running_worker_and_pending_commands(client, admin):
    runtime = client.app.state.hub_runtime
    created = client.post('/api/dashboard/homes', headers=admin,
        json={'name': 'Another home', 'admin_name': 'Owner', 'pin': '1234'}).json()
    path = f"/api/dashboard/homes/{created['id']}/activate"
    runtime.jobs += 1
    try: assert client.post(path, headers=admin,json={'user_id':created['admin_id'],'pin':'1234'}).status_code == 409
    finally: runtime.jobs -= 1
    from uuid import uuid4
    identifier = str(uuid4())
    with connect(client.app.state.database_url) as conn:
        conn.execute('''INSERT INTO agent_actions(id,home_id,user_id,request_id,tool,arguments,summary,expires_at)
            VALUES(%s,%s,'minh-duc',%s,'control_device','{}','Pending',now()+interval '5 minutes')''',
            (identifier, runtime.home_id, str(uuid4())))
    try:
        assert client.post(path, headers=admin,json={'user_id':created['admin_id'],'pin':'1234'}).status_code == 409
        assert client.app.state.home_repository.active()['active_home_id'] != created['id']
    finally:
        with connect(client.app.state.database_url) as conn:
            conn.execute('DELETE FROM agent_actions WHERE id=%s', (identifier,))


def test_catalog_rules_and_mqtt_offline_apply_to_new_installations(client, admin):
    room = client.post('/api/dashboard/inventory/rooms', headers=admin, json={'label': 'Test climate room'}).json()
    models = client.get('/api/dashboard/inventory/models', headers=admin).json()
    def add(kind, adapter='simulator'):
        model = next(m for m in models if m['kind'] == kind)
        response = client.post('/api/dashboard/inventory/devices', headers=admin,
            json={'model_id': model['id'], 'room_id': room['id'], 'name': kind, 'adapter': adapter})
        assert response.status_code == 201, response.text
        return response.json()['id']
    ac, heater = add('snowflake'), add('flame')
    assert client.post(f'/api/dashboard/devices/{ac}/actions', headers=admin, json={'key': 'power', 'value': True}).status_code == 200
    assert client.post(f'/api/dashboard/devices/{heater}/actions', headers=admin, json={'key': 'power', 'value': True}).status_code == 400
    assert client.get(f'/api/dashboard/devices/{heater}', headers=admin).json()['state']['power'] is False
    light = add('bulb', 'mqtt')
    assert client.get('/api/dashboard/device-connectivity', headers=admin).json()[light]['status'] == 'offline'
    assert client.post(f'/api/dashboard/devices/{light}/actions', headers=admin, json={'key': 'power', 'value': True}).status_code == 503
    assert client.get(f'/api/dashboard/devices/{light}', headers=admin).json()['state']['power'] is False


def test_second_runtime_owner_is_rejected(client):
    import pytest
    from fastapi.testclient import TestClient
    from homate.software_bootstrap import create_app
    with pytest.raises(RuntimeError, match='already owns'):
        with TestClient(create_app(client.app.state.database_url, start_workers=False)): pass
    assert client.get('/health').status_code == 200
