"""Real PostgreSQL tests for durable, shared and concurrent PIN limits."""
from concurrent.futures import ThreadPoolExecutor
import pytest
from test_software import client, admin
from homate.application.authentication import PinRateLimited
from homate.infrastructure.postgres.connection import connect
from homate.infrastructure.postgres.pin_attempts import PinAttempts


@pytest.fixture(autouse=True)
def clear_attempts(client):
    with connect(client.app.state.database_url) as conn:
        conn.execute('TRUNCATE pin_attempts')
    yield
    with connect(client.app.state.database_url) as conn:
        conn.execute('TRUNCATE pin_attempts')


def login(client, pin):
    return client.post('/api/dashboard/auth/login', json={'user_id': 'minh-duc', 'pin': pin})


def test_limit_persists_across_instances_and_expires(client):
    for _ in range(5): assert login(client, '0000').status_code == 401
    limited = login(client, '1234')
    assert limited.status_code == 429 and int(limited.headers['retry-after']) > 0
    other_process = PinAttempts(client.app.state.database_url)
    with pytest.raises(PinRateLimited):
        with other_process.check('minh-duc'): pass
    with connect(client.app.state.database_url) as conn:
        conn.execute("UPDATE pin_attempts SET window_start=now()-interval '16 minutes'")
    assert login(client, '1234').status_code == 200


def test_success_does_not_erase_prior_failures(client):
    for _ in range(4): assert login(client, '0000').status_code == 401
    for _ in range(7): assert login(client, '1234').status_code == 200
    assert login(client, '0000').status_code == 401
    assert login(client, '1234').status_code == 429


def test_change_pin_and_activation_share_login_budget(client, admin):
    for _ in range(3): assert login(client, '0000').status_code == 401
    assert client.post('/api/dashboard/users/me/pin', headers=admin,
        json={'current_pin':'0000','new_pin':'5678','confirm_pin':'5678'}).status_code == 400
    assert client.post('/api/dashboard/homes/home-michelin-bois/activate', headers=admin,
        json={'user_id':'minh-duc','pin':'0000'}).status_code == 403
    assert login(client, '1234').status_code == 429


def test_concurrent_checks_cannot_exceed_budget(client):
    def attempt(_):
        try:
            with PinAttempts(client.app.state.database_url).check('parallel-user'):
                raise ValueError('Wrong PIN')
        except PinRateLimited: return 'limited'
        except ValueError: return 'checked'
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(16)))
    assert results.count('checked') == 5 and results.count('limited') == 11


def test_pin_validation_does_not_echo_private_input(client):
    response = client.post('/api/dashboard/auth/login', json={'user_id':'minh-duc','pin':'private-value'})
    assert response.status_code == 422 and 'private-value' not in response.text
