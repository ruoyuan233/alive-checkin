from datetime import timedelta
import json
from unittest.mock import patch

from conftest import HEADERS, signup
from test_accounts import second_client


def upload(client, settings, files=(), headers=HEADERS):
    parts = [('settings', (None, json.dumps(settings)))]
    parts.extend(('attachments', (f'test-{index}.bin', data)) for index, data in enumerate(files))
    return client.put('/settings', headers=headers, files=parts)


def test_reminders_remain_private_and_existing_settings_are_preserved(app, client):
    signup(client, 'alice')
    payload = {'contact_email': 'alice@example.com', 'timeout_hours': 1}
    old = client.post('/settings', headers=HEADERS, json=payload).json()
    assert old['email_subject'] is None and old['email_body'] is None and old['attachments'] == []
    customized = {'email_subject': 'Test subject', 'email_body': 'Test body'}
    assert upload(client, customized, [b'private'], headers={}).status_code == 403
    saved = upload(client, customized, [b'private']).json()
    assert saved['contact_email'] == payload['contact_email'] and saved['timeout_hours'] == payload['timeout_hours']
    file_id = saved['attachments'][0]['id']
    with second_client(app) as bob:
        signup(bob, 'bob')
        assert bob.get('/settings').json()['attachments'] == []
        assert upload(bob, {'remove_attachment_ids': [file_id]}).status_code == 200
    assert client.get('/settings').json() == saved
    older_client = client.post('/settings', headers=HEADERS, json=payload)
    assert older_client.json() == saved
    cleared = upload(client, {**payload, 'email_subject': '', 'email_body': '', 'remove_attachment_ids': [file_id]})
    assert cleared.json() == old


def test_attachment_limits_are_cumulative_and_atomic(app, client):
    signup(client, 'alice')
    files = [b'x' * (2 * 1024 * 1024)] * 5
    assert upload(client, {}, [b'x'] * 6).status_code == 422
    assert upload(client, {}, [files[0] + b'x', *files[1:]]).status_code == 413
    accepted = upload(client, {}, files)
    assert accepted.status_code == 200
    saved = accepted.json()['attachments']
    assert len(saved) == 5 and sum(file['size_bytes'] for file in saved) == 10 * 1024 * 1024
    assert upload(client, {'email_subject': 'Discarded'}, [b'x']).status_code == 422
    assert upload(client, {'remove_attachment_ids': [saved[0]['id']]}, [files[0] + b'x']).status_code == 413
    assert client.get('/settings').json() == accepted.json()


def test_custom_reminder_message_uses_only_owners_attachments(app, client, monkeypatch):
    monkeypatch.setenv('QQ_SMTP_USER', 'test@example.com')
    monkeypatch.setenv('QQ_SMTP_PASS', 'mock-only')
    signup(client, 'alice')
    settings = {'contact_email': 'alice@example.com', 'timeout_hours': 1,
                'email_subject': 'Test subject', 'email_body': 'Test body'}
    assert upload(client, settings, [b'alice']).status_code == 200
    with second_client(app) as bob:
        signup(bob, 'bob')
        assert upload(bob, {'contact_email': 'bob@example.com'}, [b'bob']).status_code == 200
    assert client.post('/checkin', headers=HEADERS).status_code == 200
    with app.SessionLocal() as db:
        db.query(app.Checkin).one().time = app.now_utc() - timedelta(hours=2)
        db.commit()
    with patch('smtplib.SMTP_SSL') as tls, patch('smtplib.SMTP') as smtp:
        assert client.post('/scan_and_notify', headers=HEADERS).json()['notified'] is True
        send = tls.return_value.__enter__.return_value.send_message
        send.assert_called_once()
        smtp.assert_not_called()
    mail = send.call_args.args[0]
    assert str(mail['To']) == settings['contact_email']
    assert mail['Subject'] == settings['email_subject']
    assert mail.get_body().get_content().rstrip('\n') == settings['email_body']
    assert [part.get_payload(decode=True) for part in mail.iter_attachments()] == [b'alice']
