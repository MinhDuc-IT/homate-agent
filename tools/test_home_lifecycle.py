"""Run the browser house lifecycle against a disposable local PostgreSQL DB.

Requires .venv dependencies, web node_modules and Playwright's msedge channel.
Does not use the production house or call cloud LLM/TTS providers.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from uuid import uuid4
import httpx
import psycopg
from psycopg import sql
from dotenv import dotenv_values
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parents[1]


def wait_ready(url, process):
    for _ in range(120):
        if process.poll() is not None: raise RuntimeError('Test service exited; see lifecycle test service log')
        try:
            if httpx.get(url, timeout=2).is_success: return
        except httpx.HTTPError: pass
        time.sleep(0.5)
    raise RuntimeError('Test service did not become ready')


def main():
    values = dotenv_values(ROOT / '.env')
    server = URL.create('postgresql+psycopg', username=values.get('POSTGRES_USER') or 'homate',
        password=values.get('POSTGRES_PASSWORD') or 'homate_local', host='127.0.0.1',
        port=int(values.get('POSTGRES_PORT') or 15432), database=values.get('POSTGRES_DB') or 'homate', query={'connect_timeout':'5'})
    name = 'homate_ui_test_' + uuid4().hex
    url = server.set(database=name).render_as_string(hide_password=False)
    admin_url = server.render_as_string(hide_password=False).replace('postgresql+psycopg://', 'postgresql://')
    env = dict(os.environ, DATABASE_URL=url, DEMO_SEED_ON_START='true', MQTT_HOST='', RAG_INTERNAL_URL='http://127.0.0.1:1',
        PLAYWRIGHT_PORT='15173', VITE_BACKEND_TARGET='http://127.0.0.1:18000', HOMATE_ISOLATED_HOME_TEST='1')
    if '--empty' in sys.argv:
        env.update(DEMO_SEED_ON_START='false',HOMATE_EMPTY_HUB_TEST='1')
    hidden = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    processes = []
    with psycopg.connect(admin_url, autocommit=True) as conn:
        conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
    try:
        subprocess.run([sys.executable, '-m', 'alembic', 'upgrade', 'head'], cwd=ROOT / 'apps/backend', env=env, check=True)
        with tempfile.TemporaryFile(mode='w+b') as log:
            backend = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'homate.bootstrap:create_app', '--factory',
                '--host', '127.0.0.1', '--port', '18000'], cwd=ROOT, env=env, stdout=log, stderr=log, creationflags=hidden)
            processes.append(backend)
            wait_ready('http://127.0.0.1:18000/health', backend)
            node = shutil.which('node')
            if not node: raise RuntimeError('Node.js is required')
            web = ROOT / 'apps/web'
            vite = subprocess.Popen([node, 'node_modules/vite/bin/vite.js', '--port', '15173', '--strictPort'],
                cwd=web, env=env, stdout=log, stderr=log, creationflags=hidden)
            processes.append(vite)
            wait_ready('http://127.0.0.1:15173', vite)
            return subprocess.call([node, 'node_modules/@playwright/test/cli.js', 'test',
                'tests/home-lifecycle.spec.ts', '--reporter=line'], cwd=web, env=env)
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
                try: process.wait(timeout=10)
                except subprocess.TimeoutExpired: process.kill(); process.wait()
        with psycopg.connect(admin_url, autocommit=True) as conn:
            conn.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))


if __name__ == '__main__': sys.exit(main())
