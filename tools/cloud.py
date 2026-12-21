"""Prepare a single-host cloud hub. Uses Docker Compose; no AWS SDK required.

Never prints rendered Compose config (it contains credentials). Run from any
directory with Python 3.11+ and Docker Compose v2 installed.
"""
import argparse
import getpass
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
BUILT = ['device-simulator', 'backend', 'ai-service', 'rag-service', 'speech-service', 'web']

# Sent as code without secrets; the PIN is passed exclusively over stdin.
SEED = '''
import json, sys
from homate.config import get_settings
from homate.infrastructure.postgres import household
from homate.infrastructure.postgres.connection import connect
from homate.infrastructure.postgres.homes import HomeRepository
from homate.modules.identity.domain.security import hash_pin
pin = json.load(sys.stdin)['pin']
url = get_settings().database_url
with connect(url) as conn:
    if conn.execute('SELECT 1 FROM homes LIMIT 1').fetchone():
        raise SystemExit('Refusing to seed a non-empty hub.')
household.init_and_seed(url, seed_demo=True)
with connect(url) as conn:
    conn.execute("UPDATE users SET pin_hash=%s WHERE id='minh-duc'", (hash_pin(pin),))
    conn.execute("UPDATE users SET is_active=0 WHERE id IN ('vinh','thanh','truong')")
HomeRepository(url).initialize()
print('Michelin Bois created. Admin: minh-duc. Other demo accounts disabled.')
'''

VERIFY = '''
from homate.config import get_settings
from homate.infrastructure.postgres.connection import connect
from homate.modules.identity.domain.security import verify_pin
with connect(get_settings().database_url) as conn:
    active = conn.execute('SELECT active_home_id FROM hub_state WHERE singleton=true').fetchone()
    if not active or not active['active_home_id']:
        raise SystemExit('No active home: seed or configure the hub before opening HTTPS.')
    users = conn.execute('SELECT role,pin_hash FROM users WHERE is_active=1').fetchall()
    if not any(u['role']=='admin' for u in users):
        raise SystemExit('No active admin.')
    if any(verify_pin(u['pin_hash'], '1234') for u in users):
        raise SystemExit('An active account still uses the demo PIN. Change it before opening HTTPS.')
print('Active home and account checks passed.')
'''


def run(command, **kwargs):
    result = subprocess.run(command, cwd=ROOT, **kwargs)
    if result.returncode:
        raise SystemExit('Command failed. Check service logs; credentials were not printed by this tool.')
    return result


def compose(env_file):
    if not Path(env_file).is_file():
        raise SystemExit('Create .env.production from .env.production.example first.')
    return ['docker', 'compose', '--project-name', 'homate-cloud', '--env-file', str(env_file),
            '-f', 'compose.yaml', '-f', 'compose.cloud.yaml']


def preflight(command):
    result = run(command + ['config', '--format', 'json'], capture_output=True, text=True)
    config = json.loads(result.stdout)
    services = config['services']
    backend = services['backend']['environment']
    for field, env in [('POSTGRES_PASSWORD', services['db']['environment']),
                       ('RAG_DB_PASSWORD', services['rag-migrate']['environment']),
                       ('JWT_SECRET', backend)]:
        if not re.fullmatch(r'[a-fA-F0-9]{64,}', str(env[field])):
            raise SystemExit(f'{field} must be a random hex string of at least 64 characters.')
    import base64
    try:
        if len(base64.urlsafe_b64decode(backend['SPEECH_CREDENTIAL_KEY'])) != 32:
            raise ValueError()
    except (ValueError, TypeError):
        raise SystemExit('SPEECH_CREDENTIAL_KEY must be a valid Fernet key.') from None
    if backend['APP_ENV'] != 'production' or backend['DEMO_SEED_ON_START'] != 'false':
        raise SystemExit('Unexpected production configuration.')
    origin = backend['CORS_ORIGINS']
    if 'example.com' in origin or not re.fullmatch(r'https://[a-zA-Z0-9.-]+', origin):
        raise SystemExit('Set PUBLIC_DOMAIN to your real DNS hostname.')
    for name, service in services.items():
        if name != 'edge' and service.get('ports'):
            raise SystemExit('Internal service unexpectedly exposes a host port: ' + name)
    for name in BUILT:
        image = services[name]['image']
        if image.endswith(':latest') or 'REPLACE_' in image or 'YOUR_' in image:
            raise SystemExit('Set IMAGE_REGISTRY and an immutable IMAGE_TAG (Git SHA recommended).')
    llm = services['ai-service']['environment']
    key = 'OPENAI_API_KEY' if llm['LLM_PROVIDER'] == 'openai' else 'OPENROUTER_API_KEY'
    if llm['LLM_PROVIDER'] not in ('openai', 'openrouter') or not llm.get(key):
        raise SystemExit('Configure the selected LLM provider API key.')
    print('Production configuration passed; no internal ports are public.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check', 'build', 'push', 'pull', 'start', 'seed-demo', 'open', 'status'])
    parser.add_argument('--env-file', type=Path, default=ROOT / '.env.production')
    args = parser.parse_args()
    command = compose(args.env_file.resolve())
    preflight(command)
    if args.action == 'build':
        status = ROOT / 'apps/web/public/unity/build-status.json'
        build = ROOT / 'apps/web/public/unity/Build'
        if not status.is_file() or not build.is_dir() or not json.loads(status.read_text())['ready']:
            raise SystemExit('Build Unity WebGL locally first: tools/build_unity.ps1 (see deployment docs).')
        for file in ['Build/unity.loader.js', 'Build/unity.framework.js', 'Build/unity.wasm',
                     'Build/unity.data', 'homate-bridge.js', 'speaker-audio.js']:
            if not (status.parent / file).is_file():
                raise SystemExit('Incomplete Unity WebGL build: ' + file)
        run(command + ['build', '--pull', *BUILT])
    elif args.action in ('push', 'pull'):
        run(command + [args.action, *BUILT])
    elif args.action == 'start':
        run(command + ['--profile', 'public', 'stop', 'edge'])
        run(command + ['up', '-d', '--no-build', '--wait', '--wait-timeout', '600', *BUILT])
    elif args.action == 'seed-demo':
        pin = getpass.getpass('New admin PIN (4 digits, different from 1234): ')
        if not re.fullmatch(r'[0-9]{4}', pin) or pin == '1234':
            raise SystemExit('Use a 4-digit PIN different from 1234.')
        if getpass.getpass('Confirm PIN: ') != pin:
            raise SystemExit('PIN confirmation does not match.')
        run(command + ['--profile', 'public', 'stop', 'edge', 'web', 'ai-service', 'rag-service', 'backend'])
        run(command + ['run', '--rm', '--no-deps', '-T', 'backend', 'python', '-c', SEED],
            input=json.dumps({'pin': pin}), text=True)
        run(command + ['up', '-d', '--no-build', '--wait', '--wait-timeout', '600', *BUILT])
    elif args.action == 'open':
        run(command + ['exec', '-T', 'backend', 'python', '-c', VERIFY])
        run(command + ['--profile', 'public', 'up', '-d', '--no-build', 'edge'])
        print('HTTPS proxy started. Check certificate issuance and test voice in your browser.')
    elif args.action == 'status':
        run(command + ['--profile', 'public', 'ps', '-a'])


if __name__ == '__main__':
    main()
