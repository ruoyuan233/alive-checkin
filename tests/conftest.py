import importlib
from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def application(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[1]
    monkeypatch.chdir(root)
    monkeypatch.syspath_prepend(str(root))
    monkeypatch.setenv('DB_URL', 'sqlite:///' + str(tmp_path / 'checkin.db'))
    monkeypatch.setenv('API_KEY', 'test-legacy-key')
    monkeypatch.setenv('ENABLE_AUTO_SCAN', '0')
    def load():
        for name in ('main', 'accounts', 'database'):
            sys.modules.pop(name, None)
        return importlib.import_module('main')
    yield load, tmp_path
    if 'database' in sys.modules:
        sys.modules['database'].engine.dispose()


@pytest.fixture
def app(application):
    return application[0]()


@pytest.fixture
def client(app):
    with TestClient(app.app, base_url='https://testserver/alive-checkin/', root_path='/alive-checkin') as value:
        yield value


HEADERS = {'X-Requested-With': 'AliveCheckin'}


def signup(client, username, **extra):
    response = client.post('/auth/register', headers=HEADERS,
                           json={'username': username, 'password': 'a-long-test-password', **extra})
    assert response.status_code == 201, response.text
    return response
