"""Validate the real Compose merge using fake credentials, never the local .env."""
import json
from pathlib import Path
import shutil
import subprocess
import pytest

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


def test_cloud_only_publishes_https_edge_and_uses_tagged_images(tmp_path):
    services = render(tmp_path, 'compose.yaml', 'compose.cloud.yaml')['services']
    assert {name for name, service in services.items() if service.get('ports')} == {'edge'}
    assert {int(p['published']) for p in services['edge']['ports']} == {80, 443}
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
