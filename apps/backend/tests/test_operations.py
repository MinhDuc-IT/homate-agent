"""Real execution receipts, house isolation and personal read receipts."""
from uuid import uuid4
from test_software import client, admin
from homate.infrastructure.postgres.connection import connect
from homate.infrastructure.postgres.operations import OperationsRepository, append_event
from homate.infrastructure.audit import execution_identity

def test_profile_is_personal_and_pin_is_verified(client,admin):
    logged = client.post('/api/dashboard/auth/login',json={'user_id':'vinh','pin':'1234'})
    member = {'Authorization':'Bearer '+logged.json()['access_token']}
    response = client.patch('/api/dashboard/users/me',headers=member,json={'name':'Vinh mới','email':None,'phone':None})
    assert response.status_code == 200 and response.json()['name']=='Vinh mới'
    assert client.patch('/api/dashboard/users/me',headers=member,json={'name':'Vinh','role':'admin'}).status_code == 422
    path='/api/dashboard/users/me/pin'
    assert client.post(path,headers=member,json={'current_pin':'9999','new_pin':'4567','confirm_pin':'4567'}).status_code == 400
    assert client.post(path,headers=member,json={'current_pin':'1234','new_pin':'4567','confirm_pin':'4568'}).status_code == 400
    invalid=client.post(path,headers=member,json={'current_pin':'private-test-input','new_pin':'4567','confirm_pin':'4567'})
    assert invalid.status_code==422 and 'private-test-input' not in invalid.text
    assert client.post(path,headers=member,json={'current_pin':'1234','new_pin':'4567','confirm_pin':'4567'}).status_code == 200
    assert client.post('/api/dashboard/auth/login',json={'user_id':'vinh','pin':'1234'}).status_code==401
    assert client.post('/api/dashboard/auth/login',json={'user_id':'vinh','pin':'4567'}).status_code==200
    assert client.post(path,headers=member,json={'current_pin':'4567','new_pin':'1234','confirm_pin':'1234'}).status_code==200

def test_command_activity_has_verified_actor_and_source(client,admin):
    response=client.post('/api/dashboard/devices/light-living/actions',headers=admin,json={'key':'power','value':True})
    assert response.status_code==200
    rows=client.get('/api/dashboard/activity',headers=admin).json()
    item=next(row for row in rows if row['details'].get('device_id')=='light-living')
    assert item['actor_id']=='minh-duc' and item['source']=='interface' and item['status']=='succeeded'
    assert item['details']['reported_state']['power'] is True
    assert client.get('/api/dashboard/activity').status_code==401
    assert client.get('/api/dashboard/activity?limit=1000',headers=admin).status_code==422

def test_notifications_deduplicate_offline_and_reads_are_personal(client,admin):
    home=client.get('/api/dashboard/home').json()['id']
    repo=OperationsRepository(client.app.state.database_url)
    token=execution_identity.set({'actor_id':None,'source':'system'})
    try:
        assert repo.presence(home,'light-living','Đèn phòng khách','offline') is True
        assert repo.presence(home,'light-living','Đèn phòng khách','offline') is False
        repo.presence(home,'light-living','Đèn phòng khách','online')
        assert repo.presence(home,'light-living','Đèn phòng khách','offline') is True
    finally: execution_identity.reset(token)
    feed=client.get('/api/dashboard/notifications',headers=admin).json()
    assert feed['unread']==2
    identifier=feed['items'][0]['id']
    assert client.post(f'/api/dashboard/notifications/{identifier}/read',headers=admin).status_code==200
    assert client.get('/api/dashboard/notifications',headers=admin).json()['unread']==1
    logged=client.post('/api/dashboard/auth/login',json={'user_id':'vinh','pin':'1234'})
    member={'Authorization':'Bearer '+logged.json()['access_token']}
    assert client.get('/api/dashboard/notifications',headers=member).json()['unread']==2
    other=client.app.state.home_repository.create('Other','Owner','1234','Asia/Ho_Chi_Minh')
    with connect(client.app.state.database_url) as conn:
        append_event(conn,other['id'],'Private','device.command','failed',notify=True)
    assert all(row['home_id']==home for row in client.get('/api/dashboard/activity',headers=admin).json())
    assert client.post('/api/dashboard/notifications/read',headers=admin).status_code==200
    assert client.get('/api/dashboard/notifications',headers=admin).json()['unread']==0

def test_activation_requires_admin_of_target(client,admin):
    other=client.app.state.home_repository.create('Protected','Owner','5678','Asia/Ho_Chi_Minh')
    path=f"/api/dashboard/homes/{other['id']}/activate"
    assert client.post(path,headers=admin,json={'user_id':'minh-duc','pin':'1234'}).status_code==403
    assert client.post(path,headers=admin,json={'user_id':other['admin_id'],'pin':'9999'}).status_code==403
    assert client.get('/api/dashboard/home').json()['id']=='home-michelin-bois'

def test_first_home_cannot_replace_existing_hub(client):
    assert client.post('/api/dashboard/homes/first',json={'name':'Takeover','admin_name':'Owner','pin':'1234'}).status_code==400

def test_proposal_is_not_activity_and_execution_is_idempotent(client,admin):
    from test_software import propose
    before=client.get('/api/dashboard/activity',headers=admin).json()
    pending=propose(client,admin).json()
    assert pending['status']=='pending'
    assert client.get('/api/dashboard/activity',headers=admin).json()==before
    path=f"/api/dashboard/agent/actions/{pending['id']}/decision"
    assert client.post(path,headers=admin,json={'approved':True}).json()['status']=='executed'
    rows=client.get('/api/dashboard/activity',headers=admin).json()
    assert rows[0]['source']=='agent' and rows[0]['actor_id']=='minh-duc'
    assert client.post(path,headers=admin,json={'approved':True}).json()['status']=='executed'
    assert client.get('/api/dashboard/activity',headers=admin).json()==rows

def test_failed_command_creates_notification_with_reason(client,admin):
    with connect(client.app.state.database_url) as conn:
        conn.execute("UPDATE device_connections SET adapter='unsupported' WHERE device_id='light-living'")
    try:
        assert client.post('/api/dashboard/devices/light-living/actions',headers=admin,json={'key':'power','value':True}).status_code==503
        event=client.get('/api/dashboard/notifications',headers=admin).json()['items'][0]
        assert event['kind']=='device.command' and event['status']=='failed'
        assert event['details']['error']=='unsupported_transport'
        assert event['details']['reported_state'] is None
    finally:
        with connect(client.app.state.database_url) as conn: conn.execute("UPDATE device_connections SET adapter='simulator' WHERE device_id='light-living'")

def test_system_uses_health_only_and_discloses_no_credentials(client,admin,monkeypatch):
    import httpx
    from homate.presentation import operations
    calls=[]
    def health(request):
        calls.append(request)
        return httpx.Response(200,json={'status':'ok','llm_configured':False})
    original=httpx.AsyncClient
    monkeypatch.setattr(operations.httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(health),**kw))
    response=client.get('/api/dashboard/system',headers=admin)
    assert response.status_code==200,response.text
    body=response.json()
    assert next(s for s in body['services'] if s['name']=='AI')['details']=='Chưa cấu hình LLM'
    assert len(calls)==3 and all(r.method=='GET' and r.url.path=='/health' for r in calls)
    assert 'encrypted_key' not in response.text and 'api_key' not in response.text

def test_explicit_seed_can_activate_after_empty_hub_was_initialized(client):
    from test_software import stopped_runtime
    from homate.infrastructure.postgres.homes import HomeRepository
    with stopped_runtime(client):
        with connect(client.app.state.database_url) as conn:
            conn.execute('UPDATE hub_state SET active_home_id=NULL')
        state=HomeRepository(client.app.state.database_url).initialize()
        assert state['active_home_id']=='home-michelin-bois'
    assert client.get('/api/dashboard/home').json()['id']=='home-michelin-bois'
