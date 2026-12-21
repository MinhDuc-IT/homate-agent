"""Exercise deployment seeding on a fresh, disposable PostgreSQL database."""
import importlib.util
import io
import json
import os
from pathlib import Path
from uuid import uuid4
import psycopg
from psycopg import sql
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url
from homate.config import Settings
from homate.infrastructure.postgres.connection import connect
from homate.modules.identity.domain.security import verify_pin


def test_demo_seed_changes_admin_pin_disables_default_accounts_and_refuses_repeat(monkeypatch, capsys):
    url = os.environ.get('TEST_DATABASE_URL')
    if not url: pytest.skip('TEST_DATABASE_URL required')
    name = 'homate_cloud_test_' + uuid4().hex
    scoped = make_url(url).set(database=name).render_as_string(hide_password=False)
    with psycopg.connect(url.replace('postgresql+psycopg://','postgresql://'), autocommit=True) as conn:
        conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
    try:
        monkeypatch.setenv('DATABASE_URL', scoped)
        command.upgrade(Config('alembic.ini'), 'head')
        import homate.config
        monkeypatch.setattr(homate.config, 'get_settings', lambda: Settings(_env_file=None, database_url=scoped))
        script = Path(__file__).resolve().parents[3] / 'tools/cloud.py'
        spec = importlib.util.spec_from_file_location('cloud_tool', script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with pytest.raises(SystemExit, match='No active home'):
            exec(module.VERIFY, {})
        monkeypatch.setattr('sys.stdin', io.StringIO(json.dumps({'pin':'6284'})))
        exec(module.SEED, {})
        with connect(scoped) as conn:
            assert conn.execute('SELECT count(*) AS n FROM homes').fetchone()['n'] == 1
            admin = conn.execute("SELECT pin_hash FROM users WHERE id='minh-duc'").fetchone()
            assert verify_pin(admin['pin_hash'], '6284')
            assert conn.execute('SELECT count(*) AS n FROM users WHERE is_active=1').fetchone()['n'] == 1
            assert conn.execute('SELECT count(*) AS n FROM devices').fetchone()['n'] == 37
        exec(module.VERIFY, {})
        monkeypatch.setattr('sys.stdin', io.StringIO(json.dumps({'pin':'9876'})))
        with pytest.raises(SystemExit, match='non-empty'):
            exec(module.SEED, {})
        assert '6284' not in capsys.readouterr().out
    finally:
        with psycopg.connect(url.replace('postgresql+psycopg://','postgresql://'), autocommit=True) as conn:
            conn.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))
