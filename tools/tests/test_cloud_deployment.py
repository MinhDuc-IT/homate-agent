"""Validate the real Compose merge using fake credentials, never the local .env."""
import json
from pathlib import Path
import shutil
import subprocess
import pytest
import importlib.util

ROOT = Path(__file__).resolve().parents[2]


def render(tmp_path, *files):
    if not shutil.which('docker'): pytest.skip('Docker Compose CLI required')
    env = tmp_path / 'fake.env'
    env.write_text('''PUBLIC_DOMAIN=hub.test
ACME_EMAIL=admin@hub.test
IMAGE_REGISTRY=registry.test/homate
IMAGE_TAG=abc123
POSTGRES_PASSWORD=fake-password
JWT_SECRET=fake-jwt
SPEECH_CREDENTIAL_KEY=fake-key
RAG_DB_PASSWORD=fake-rag
''')
    command = ['docker', 'compose', '--env-file', str(env), '--profile', 'public']
    for file in files: command += ['-f', file]
    result = subprocess.run(command + ['config', '--format', 'json'], cwd=ROOT,
                            capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def test_cloud_only_publishes_nginx_and_uses_tagged_images(tmp_path):
    services = render(tmp_path, 'compose.yaml', 'compose.cloud.yaml')['services']
    assert {name for name, service in services.items() if service.get('ports')} == {'web'}
    assert {int(p['published']) for p in services['web']['ports']} == {80, 443}
    assert all(p['protocol'] == 'tcp' for p in services['web']['ports'])
    assert services['web']['profiles'] == ['public']
    # Compose escapes literal dollars when serializing a reusable config.
    assert services['web']['environment']['NGINX_ENVSUBST_FILTER'].replace('$$', '$') == '^PUBLIC_DOMAIN$'
    assert not any('caddy' in s['image'] for s in services.values())
    backend = services['backend']['environment']
    assert backend['APP_ENV'] == 'production'
    assert backend['CORS_ORIGINS'] == 'https://hub.test'
    assert backend['DEMO_SEED_ON_START'] == 'false'
    for name in ['backend','ai-service','rag-service','speech-service','web','device-simulator']:
        assert services[name]['image'] == f'registry.test/homate/{name}:abc123'
        assert services[name]['restart'] == 'unless-stopped'
        assert services[name]['logging']['options']['max-size'] == '10m'
    assert services['rag-migrate']['image'] == services['rag-service']['image']
    assert services['rag-migrate']['restart'] == 'no'


def test_certbot_shares_certificates_and_challenges_without_public_service_ports(tmp_path):
    services = render(tmp_path, 'compose.yaml', 'compose.cloud.yaml')['services']
    # Explicitly select maintenance too: Certbot never runs as a long-lived proxy.
    config = subprocess.run(['docker','compose','--env-file',str(tmp_path/'fake.env'),
        '-f','compose.yaml','-f','compose.cloud.yaml','--profile','maintenance','--profile','public',
        'config','--format','json'], cwd=ROOT, capture_output=True, text=True, check=True)
    certbot = json.loads(config.stdout)['services']['certbot']
    assert not certbot.get('ports')
    cert_volumes = {v['target']:v for v in certbot['volumes']}
    web_volumes = {v['target']:v for v in services['web']['volumes']}
    for target in ['/etc/letsencrypt','/var/www/certbot']:
        assert cert_volumes[target]['source'] == web_volumes[target]['source']
        assert web_volumes[target]['read_only'] is True
        assert not cert_volumes[target].get('read_only')


def test_local_ports_remain_loopback_and_mqtt_private(tmp_path):
    services = render(tmp_path, 'compose.yaml', 'compose.override.yaml')['services']
    assert 'edge' not in services
    assert not services['mqtt'].get('ports')
    for service in services.values():
        for port in service.get('ports', []): assert port['host_ip'] == '127.0.0.1'
    assert services['backend']['environment']['APP_ENV'] == 'development'


def test_cloud_configuration_fails_without_required_secrets(tmp_path):
    if not shutil.which('docker'): pytest.skip('Docker Compose CLI required')
    env = tmp_path / 'empty.env'
    env.write_text('')
    result = subprocess.run(['docker','compose','--env-file',str(env),'-f','compose.yaml',
                             '-f','compose.cloud.yaml','config','--quiet'], cwd=ROOT, capture_output=True)
    assert result.returncode != 0


@pytest.fixture
def cloud_tool():
    spec = importlib.util.spec_from_file_location('cloud_tool', ROOT / 'tools/cloud.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_preflight_checks_public_nginx_and_rejects_internal_ports(cloud_tool, monkeypatch, tmp_path):
    import base64
    from types import SimpleNamespace
    config = render(tmp_path, 'compose.yaml', 'compose.cloud.yaml')
    services = config['services']
    services['db']['environment']['POSTGRES_PASSWORD'] = 'a' * 64
    services['rag-migrate']['environment']['RAG_DB_PASSWORD'] = 'b' * 64
    services['backend']['environment'].update(JWT_SECRET='c' * 64,
        SPEECH_CREDENTIAL_KEY=base64.urlsafe_b64encode(b'k' * 32).decode())
    services['ai-service']['environment'].update(LLM_PROVIDER='openai', OPENAI_API_KEY='test-only')
    monkeypatch.setattr(cloud_tool, 'run', lambda *args, **kwargs: SimpleNamespace(stdout=json.dumps(config)))
    assert cloud_tool.preflight(['compose']) == config
    services['backend']['ports'] = [{'published':'8000', 'target':8000}]
    with pytest.raises(SystemExit, match='Internal service'):
        cloud_tool.preflight(['compose'])


def test_start_keeps_public_web_stopped(cloud_tool, monkeypatch):
    calls = []
    monkeypatch.setattr('sys.argv', ['cloud.py','start'])
    monkeypatch.setattr(cloud_tool, 'compose', lambda path: ['compose'])
    monkeypatch.setattr(cloud_tool, 'preflight', lambda command: {})
    monkeypatch.setattr(cloud_tool, 'run', lambda command, **kwargs: calls.append(command))
    cloud_tool.main()
    assert calls[0][-2:] == ['stop','web']
    assert 'up' in calls[1] and 'web' not in calls[1]


def test_failed_account_verification_never_opens_ports_or_requests_certificate(cloud_tool, monkeypatch):
    calls = []
    def fail(command, **kwargs):
        calls.append(command)
        raise SystemExit('No active home')
    monkeypatch.setattr(cloud_tool, 'run', fail)
    with pytest.raises(SystemExit): cloud_tool.open_public(['compose'], {})
    assert len(calls) == 1 and calls[0][1:5] == ['exec','-T','backend','python']


def test_certificate_failure_keeps_public_web_stopped(cloud_tool, monkeypatch):
    calls = []
    def run(command, **kwargs):
        calls.append(command)
        if 'certonly' in command: raise SystemExit('ACME failed')
    monkeypatch.setattr(cloud_tool, 'run', run)
    config = {'services':{'web':{'environment':{'PUBLIC_DOMAIN':'hub.test','ACME_EMAIL':'admin@hub.test'}}}}
    with pytest.raises(SystemExit): cloud_tool.open_public(['compose'], config)
    assert not any('up' in command for command in calls)


def test_renewal_uses_live_webroot_then_reloads_nginx(cloud_tool, monkeypatch):
    calls = []
    monkeypatch.setattr(cloud_tool, 'run', lambda command, **kwargs: calls.append(command))
    cloud_tool.renew_certificate(['compose'])
    assert '--webroot' in calls[1] and '--standalone' not in calls[1]
    assert calls[-1][-3:] == ['nginx','-s','reload']
    assert not any('stop' in c or 'up' in c for c in calls)
    calls.clear()
    cloud_tool.renew_certificate(['compose'], dry_run=True)
    assert '--dry-run' in calls[1]
    assert not any('reload' in c for c in calls)


def test_renewal_failure_does_not_reload_nginx(cloud_tool, monkeypatch):
    calls = []
    def run(command, **kwargs):
        calls.append(command)
        if 'renew' in command: raise SystemExit('ACME unavailable')
    monkeypatch.setattr(cloud_tool, 'run', run)
    with pytest.raises(SystemExit): cloud_tool.renew_certificate(['compose'])
    assert not any('reload' in c for c in calls)
