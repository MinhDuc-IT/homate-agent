"""Production settings and logging behavior, independent of real credentials."""
import importlib.util
import logging
from pathlib import Path
import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError
from homate.config import Settings

ROOT = Path(__file__).resolve().parents[3]


def test_production_requires_explicit_origins_and_persistent_key():
    args = dict(_env_file=None, app_env='production', jwt_secret='a'*64,
                speech_credential_key=Fernet.generate_key().decode(), cors_origins='https://hub.test')
    assert Settings(**args).app_env == 'production'
    with pytest.raises(ValidationError): Settings(**{**args, 'speech_credential_key':''})
    with pytest.raises(ValidationError) as error:
        Settings(**{**args, 'speech_credential_key':'invalid-key'})
    assert args['jwt_secret'] not in str(error.value) and 'invalid-key' not in str(error.value)
    with pytest.raises(ValidationError): Settings(**{**args, 'cors_origins':'http://localhost:5173'})
    with pytest.raises(ValidationError): Settings(**{**args, 'cors_origins':'https://*'})


@pytest.mark.parametrize('message', [
    '127.0.0.1 - "WebSocket /api/ai/voice/session?token=secret-token" [accepted]',
    'GET /ws/devices?token=secret-token&other=value HTTP/1.1',
    'Request failed for https://hub.test/api?token=secret-token',
])
def test_access_and_websocket_logs_hide_url_queries(message):
    spec = importlib.util.spec_from_file_location('safe_logging', ROOT / 'infra/python/safe_logging.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    record = logging.LogRecord('uvicorn', logging.INFO, '', 0, '%s', (message,), None)
    assert module.QueryFilter().filter(record)
    assert 'secret-token' not in record.getMessage()
    assert '[redacted]' in record.getMessage()


def test_exception_tracebacks_hide_url_queries():
    spec = importlib.util.spec_from_file_location('safe_logging', ROOT / 'infra/python/safe_logging.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        raise ValueError('Upstream ws://host/ws?token=private-token')
    except ValueError:
        import sys
        record = logging.LogRecord('uvicorn', logging.ERROR, '', 0, 'Failed', (), sys.exc_info())
    module.QueryFilter().filter(record)
    assert 'private-token' not in logging.Formatter().format(record)
