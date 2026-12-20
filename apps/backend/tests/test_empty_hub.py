import os
from uuid import uuid4
import psycopg
import pytest
from psycopg import sql
from sqlalchemy.engine import make_url
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from homate.software_bootstrap import create_app
from homate.config import get_settings

def test_fresh_hub_creates_first_house_without_demo_and_persists(monkeypatch):
    url=os.environ.get('TEST_DATABASE_URL')
    if not url: pytest.skip('Requires disposable PostgreSQL')
    name='homate_empty_'+uuid4().hex
    scoped=make_url(url).set(database=name).render_as_string(hide_password=False)
    dsn=url.replace('postgresql+psycopg://','postgresql://')
    with psycopg.connect(dsn,autocommit=True) as conn: conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
    monkeypatch.setenv('DATABASE_URL',scoped)
    monkeypatch.setattr(get_settings(),'demo_seed_on_start',False)
    try:
        command.upgrade(Config('alembic.ini'),'head')
        with TestClient(create_app(scoped,start_workers=False)) as client:
            assert client.get('/health').status_code==200
            assert client.get('/api/dashboard/homes').json()==[]
            assert client.get('/api/dashboard/home').json()['members']==[]
            assert client.get('/api/dashboard/devices').status_code==401
            created=client.post('/api/dashboard/homes/first',json={'name':'First','admin_name':'Owner','pin':'4567'})
            assert created.status_code==201,created.text
            home=created.json()
            assert client.post('/api/dashboard/homes/first',json={'name':'Second','admin_name':'Owner','pin':'1234'}).status_code==400
            login=client.post('/api/dashboard/auth/login',json={'home_id':home['id'],'user_id':home['admin_id'],'pin':'4567'})
            headers={'Authorization':'Bearer '+login.json()['access_token']}
            assert client.get('/api/dashboard/devices',headers=headers).json()==[]
            assert client.get('/api/dashboard/home').json()['rooms']==[]
            room=client.post('/api/dashboard/inventory/rooms',headers=headers,json={'label':'Living'}).json()
            model=next(m for m in client.get('/api/dashboard/inventory/models',headers=headers).json() if m['kind']=='bulb')
            device=client.post('/api/dashboard/inventory/devices',headers=headers,json={'name':'Lamp','room_id':room['id'],'model_id':model['id']})
            assert device.status_code==201
            assert client.post(f"/api/dashboard/devices/{device.json()['id']}/actions",headers=headers,json={'key':'power','value':True}).status_code==200
            assert client.get('/api/dashboard/activity',headers=headers).json()[0]['subject']=='Lamp'
            client.post('/api/dashboard/auth/logout')
            assert client.app.state.hub_runtime.home_id==home['id']
        with TestClient(create_app(scoped,start_workers=False)) as restarted:
            assert restarted.get('/api/dashboard/home').json()['id']==home['id']
            assert len(restarted.get('/api/dashboard/homes').json())==1
    finally:
        with psycopg.connect(dsn,autocommit=True) as conn: conn.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))
