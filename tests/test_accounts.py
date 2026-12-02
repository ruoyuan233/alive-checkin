from datetime import timedelta

from fastapi.testclient import TestClient

from conftest import HEADERS, signup


def second_client(app):
    return TestClient(app.app, base_url='https://testserver/alive-checkin/', root_path='/alive-checkin')


def test_independent_checkins_settings_and_timers(app, client):
    signup(client, 'alice')
    with second_client(app) as bob:
        signup(bob, 'bob')
        assert client.post('/settings', headers=HEADERS, json={'contact_email': 'alice@example.com', 'timeout_hours': 1}).status_code == 200
        assert bob.post('/settings', headers=HEADERS, json={'contact_email': 'bob@example.com', 'timeout_hours': 72}).status_code == 200
        a = client.post('/checkin', headers=HEADERS).json()
        assert bob.get('/status').json()['last_checkin'] is None
        b = bob.post('/checkin', headers=HEADERS).json()
        assert a['id'] != b['id']
        with app.SessionLocal() as db:
            for row in db.query(app.Checkin).all():
                row.time = app.now_utc() - timedelta(hours=2)
            db.commit()
        assert client.get('/status').json()['timeout'] is True
        assert bob.get('/status').json()['timeout'] is False
        assert client.get('/settings?user_id=3').json()['contact_email'] == 'alice@example.com'
        assert bob.get('/settings').json()['contact_email'] == 'bob@example.com'
        assert client.get('/status').json()['last_checkin_id'] == a['id']
        assert bob.get('/status').json()['last_checkin_id'] == b['id']
        assert bob.post('/settings', headers=HEADERS, json={'timeout_hours': 0}).status_code == 422


def test_sessions_password_storage_logout_and_csrf(app, client):
    assert client.get('/status').status_code == 401
    signup_response = signup(client, 'Alice')
    cookie = signup_response.headers['set-cookie']
    assert 'HttpOnly' in cookie and 'Secure' in cookie and 'Path=/alive-checkin' in cookie and 'SameSite=lax' in cookie
    raw_token = client.cookies.get('alive_session')
    assert client.get('/auth/me').json()['username'] == 'alice'
    assert client.post('/checkin').status_code == 403
    assert client.post('/checkin', headers={**HEADERS, 'Origin': 'https://attacker.example'}).status_code == 403
    with app.SessionLocal() as db:
        owner = db.query(app.User).filter_by(username='alice').one()
        assert owner.password_hash.startswith('pbkdf2_sha256$600000$')
        assert 'a-long-test-password' not in owner.password_hash
        from accounts import LoginSession, token_hash
        assert db.get(LoginSession, raw_token) is None
        assert db.get(LoginSession, token_hash(raw_token)) is not None
    assert client.get('/settings').headers['cache-control'] == 'no-store'
    assert client.post('/auth/logout', headers=HEADERS).status_code == 200
    with second_client(app) as stolen:
        stolen.cookies.set('alive_session', raw_token, path='/alive-checkin')
        assert stolen.get('/status').status_code == 401
    assert client.post('/auth/login', headers=HEADERS, json={'username': 'alice', 'password': 'incorrect-password'}).status_code == 401
    assert client.post('/auth/login', headers=HEADERS, json={'username': 'ALICE', 'password': 'a-long-test-password'}).status_code == 200
    assert client.get('/auth/me').json()['username'] == 'alice'
    assert client.post('/auth/register', headers=HEADERS, json={'username': 'alice', 'password': 'another-password'}).status_code == 409


def test_expired_sessions_and_cross_site_registration(app, client):
    assert client.post('/auth/register', headers={**HEADERS, 'Origin': 'https://evil.example'}, json={'username': 'alice', 'password': 'a-long-test-password'}).status_code == 403
    signup(client, 'alice')
    from accounts import LoginSession
    with app.SessionLocal() as db:
        for row in db.query(LoginSession).all():
            row.expires_at = app.now_utc() - timedelta(seconds=1)
        db.commit()
    assert client.get('/auth/me').status_code == 401
    assert client.post('/checkin', headers=HEADERS).status_code == 401


def test_only_account_sessions_can_authenticate(app, client):
    with app.SessionLocal() as db:
        assert db.query(app.User).count() == 0
    for route in ('/status', '/settings', '/auth/me'):
        assert client.get(route, headers={'X-API-Key': 'test-legacy-key'}).status_code == 401
    assert client.post('/checkin', headers={'X-API-Key': 'test-legacy-key'}).status_code == 401
    assert client.post('/auth/register', headers=HEADERS, json={
        'username': 'owner', 'password': 'a-long-test-password',
        'legacy_api_key': 'test-legacy-key',
    }).status_code == 422
    signup(client, 'alice')
    assert client.get('/auth/me').json() == {'username': 'alice'}
    assert client.post('/checkin', headers={'X-API-Key': 'test-legacy-key'}).status_code == 403
    from accounts import initialize_database
    initialize_database()
    assert client.get('/auth/me').json() == {'username': 'alice'}
    with app.SessionLocal() as db:
        assert db.query(app.User).count() == 1


def test_notifications_are_scoped_and_failure_does_not_stop_other_users(app, client, monkeypatch):
    sent = []
    def fake_mail(to, *args, **kwargs):
        if to == 'alice@example.com':
            raise RuntimeError('simulated SMTP failure')
        sent.append(to)
    monkeypatch.setattr(app, 'send_email_qq', fake_mail)
    signup(client, 'alice')
    with second_client(app) as bob:
        signup(bob, 'bob')
        for account, email in ((client, 'alice@example.com'), (bob, 'bob@example.com')):
            account.post('/settings', headers=HEADERS, json={'contact_email': email, 'timeout_hours': 1})
            account.post('/checkin', headers=HEADERS)
        with app.SessionLocal() as db:
            for row in db.query(app.Checkin).all():
                row.time = app.now_utc() - timedelta(hours=2)
            db.commit()
        app.scan_all_users()
        assert sent == ['bob@example.com']
        with app.SessionLocal() as db:
            assert db.query(app.Notification).count() == 1
            notification = db.query(app.Notification).one()
            assert db.get(app.User, notification.user_id).username == 'bob'
        monkeypatch.setattr(app, 'send_email_qq', lambda to, *a, **kw: sent.append(to))
        app.scan_all_users()
        assert sent == ['bob@example.com', 'alice@example.com']
        app.scan_all_users()
        assert len(sent) == 2


def test_pages_share_auth_ui_and_subpath_links(client):
    for path in ('/', '/checkin_page'):
        response = client.get(path)
        assert response.status_code == 200
        assert 'id="authDialog"' in response.text
        assert 'static/app.js' in response.text
        assert 'href="checkin_page"' in response.text
    for path in ('/', '/checkin_page'):
        embedded = client.get(path, params={'scene': 'desk'})
        assert '<html lang="zh-CN" data-desk-embed>' in embedded.text
        assert 'data-desk-embed' not in client.get(path).text


def test_authentication_is_rate_limited(client):
    for _ in range(20):
        assert client.post('/auth/login', headers=HEADERS, json={'username': 'nobody', 'password': 'not-a-password'}).status_code == 401
    assert client.post('/auth/login', headers=HEADERS, json={'username': 'nobody', 'password': 'not-a-password'}).status_code == 429
