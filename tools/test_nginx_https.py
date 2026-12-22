"""Smoke-test cloud Nginx locally using an isolated proxy and temporary test CA.

Requires the local Compose stack and its rebuilt web image. No ACME/LLM calls;
uses only read APIs and invalid-schema login requests (no account PIN checks).
"""
import argparse
from datetime import datetime, timedelta, timezone
import http.client
import json
from pathlib import Path
import socket
import ssl
import subprocess
import tempfile
import time
from uuid import uuid4

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parents[1]


def docker(*args, include_stderr=False):
    result = subprocess.run(['docker', *args], cwd=ROOT, check=True, capture_output=True, text=True)
    return result.stdout + (result.stderr if include_stderr else '')


def certificate(subject, issuer, public_key, signing_key, *, ca=False):
    now = datetime.now(timezone.utc)
    builder = (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer)
        .public_key(public_key).serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=2))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=0 if ca else None), critical=True))
    if not ca:
        builder = builder.add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost')]), critical=False)
    return builder.sign(signing_key, hashes.SHA256())


def request(port, path, *, context=None, method='GET', body=None, headers=None):
    connection = (http.client.HTTPSConnection('localhost', port, context=context, timeout=10)
                  if context else http.client.HTTPConnection('localhost', port, timeout=10))
    try:
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', default='homate-web:latest')
    parser.add_argument('--network', default='homate_default')
    args = parser.parse_args()
    work = ROOT / '.work'
    work.mkdir(exist_ok=True)
    name = 'homate-nginx-check-' + uuid4().hex[:10]
    with tempfile.TemporaryDirectory(prefix='nginx-https-', dir=work) as directory:
        temporary = Path(directory).resolve()
        assert temporary.is_relative_to(work.resolve())
        certs = temporary / 'letsencrypt/live/localhost'
        certs.mkdir(parents=True)
        challenges = temporary / 'challenges/.well-known/acme-challenge'
        challenges.mkdir(parents=True)
        (challenges / 'smoke').write_text('homate-acme-smoke')
        ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'HomeMate temporary test CA')])
        ca = certificate(ca_name, ca_name, ca_key.public_key(), ca_key, ca=True)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'localhost')])
        def write_leaf():
            leaf = certificate(subject, ca_name, key.public_key(), ca_key)
            pending = certs / 'fullchain.new'
            pending.write_bytes(leaf.public_bytes(serialization.Encoding.PEM) + ca.public_bytes(serialization.Encoding.PEM))
            pending.replace(certs / 'fullchain.pem')
            return leaf.serial_number
        first_serial = write_leaf()
        (certs / 'privkey.pem').write_bytes(key.private_bytes(serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        ca_path = temporary / 'ca.pem'
        ca_path.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
        context = ssl.create_default_context(cafile=str(ca_path))
        mounts = []
        for source, target in [(ROOT/'infra/nginx/https.conf.template', '/etc/nginx/templates/default.conf.template'),
            (temporary/'letsencrypt', '/etc/letsencrypt'), (temporary/'challenges', '/var/www/certbot')]:
            mounts += ['--mount', f'type=bind,source={source},target={target},readonly']
        docker('run', '--rm', '-d', '--name', name, '--network', args.network,
            '-p', '127.0.0.1::80', '-p', '127.0.0.1::443', '-e', 'PUBLIC_DOMAIN=localhost',
            '-e', 'NGINX_ENVSUBST_FILTER=^PUBLIC_DOMAIN$', *mounts, args.image)
        try:
            ports = json.loads(docker('inspect', '--format', '{{json .NetworkSettings.Ports}}', name))
            http_port = int(ports['80/tcp'][0]['HostPort'])
            tls_port = int(ports['443/tcp'][0]['HostPort'])
            ready = False
            for _ in range(50):
                try:
                    if request(http_port, '/healthz')[0] == 200:
                        ready = True
                        break
                except OSError: pass
                time.sleep(0.2)
            assert ready, 'Nginx did not start; rebuild the web image and inspect its configuration.'
            docker('exec', name, 'nginx', '-t')
            status, headers, _ = request(http_port, '/sample?value=1')
            assert status == 308 and headers['Location'] == 'https://localhost/sample?value=1'
            assert request(http_port, '/.well-known/acme-challenge/smoke')[2] == b'homate-acme-smoke'
            assert request(http_port, '/.well-known/acme-challenge/missing')[0] == 404
            status, headers, _ = request(tls_port, '/', context=context)
            assert status == 200 and 'max-age=' in headers['Strict-Transport-Security']
            assert json.loads(request(tls_port, '/unity/build-status.json', context=context)[2])['ready']
            assert isinstance(json.loads(request(tls_port, '/api/dashboard/homes', context=context)[2]), list)
            status, _, _ = request(tls_port, '/ws/devices?token=NGINX_TOKEN_SENTINEL', context=context,
                headers={'Connection':'Upgrade','Upgrade':'websocket','Sec-WebSocket-Version':'13',
                         'Sec-WebSocket-Key':'dGhlIHNhbXBsZSBub25jZQ=='})
            assert status == 403, 'WebSocket upgrade/auth rejection was not forwarded.'
            statuses = []
            connection = http.client.HTTPSConnection('localhost', tls_port, context=context, timeout=10)
            try:
                for index in range(15):
                    connection.request('POST', '/api/dashboard/auth/login',
                        body=json.dumps({'user_id':'nginx-smoke-test','pin':'invalid'}),
                        headers={'Content-Type':'application/json','X-Homate-Client-IP':f'192.0.2.{index}',
                                 'X-Forwarded-For':f'192.0.2.{index}'})
                    response = connection.getresponse()
                    response.read()
                    assert response.status in (422, 429)
                    statuses.append(response.status)
            finally:
                connection.close()
            assert 429 in statuses, 'Forwarding header spoof bypassed the client-IP limiter.'
            assert 'NGINX_TOKEN_SENTINEL' not in docker('logs', name, include_stderr=True)
            def serial():
                with socket.create_connection(('127.0.0.1', tls_port), timeout=10) as tcp:
                    with context.wrap_socket(tcp, server_hostname='localhost') as tls:
                        return x509.load_der_x509_certificate(tls.getpeercert(binary_form=True)).serial_number
            assert serial() == first_serial
            renewed_serial = write_leaf()
            docker('exec', name, 'nginx', '-t')
            docker('exec', name, 'nginx', '-s', 'reload')
            for _ in range(30):
                if serial() == renewed_serial: break
                time.sleep(0.1)
            else: raise AssertionError('Nginx did not load the renewed certificate.')
            print('Passed: HTTPS, HTTP redirect, ACME webroot, API/Unity, WebSocket auth, token logs, IP rate limit and certificate reload.')
        finally:
            docker('rm', '-f', name)


if __name__ == '__main__':
    main()
