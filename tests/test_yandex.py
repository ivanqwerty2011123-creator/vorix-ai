import os
import tempfile
import unittest
from unittest.mock import patch, Mock
from urllib.parse import urlparse, parse_qs

import app as server


class YandexTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        for key, value in {
            'DB': os.path.join(self.temp.name, 'test.sqlite3'),
            'DATABASE_URL': '',
            'LOCAL_TEST': True,
            'schema_ready': False,
        }.items():
            p = patch.object(server, key, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.dict(os.environ, {
            'OWNER_EMAIL': 'owner@example.com',
            'OWNER_PASSWORD': 'test-only-password',
            'SESSION_SECRET': 'x' * 40,
            'YANDEX_CLIENT_ID': 'mock-client',
            'YANDEX_CLIENT_SECRET': 'mock-secret',
            'YANDEX_REDIRECT_URI': 'https://vorix-ai.onrender.com/api/yandex/callback',
            'YANDEX_PUBLIC_REGISTRATION': '1',
            'YANDEX_TEST_EMAILS': '',
        })
        p.start()
        self.addCleanup(p.stop)
        self.client = server.app.test_client()
        self.headers = {'X-Vorix-Request': '1'}

    def start(self, client=None):
        client = client or self.client
        response = client.post('/api/yandex/start', json={'beta_consent': True}, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        parsed = urlparse(response.json['url'])
        self.assertEqual(parsed.netloc, 'oauth.yandex.ru')
        query = parse_qs(parsed.query)
        self.assertEqual(query['code_challenge_method'], ['S256'])
        return query['state'][0]

    def callback(self, state, client=None):
        return (client or self.client).get('/api/yandex/callback', query_string={'state': state, 'code': 'mock-code'})

    def test_requires_consent_and_header(self):
        self.assertEqual(self.client.post('/api/yandex/start', json={'beta_consent': True}).status_code, 403)
        self.assertEqual(self.client.post('/api/yandex/start', json={}, headers=self.headers).status_code, 400)

    @patch('app.yandex_profile', return_value=('mock-client:1', 'user@example.com'))
    def test_login_and_replay(self, profile):
        state = self.start()
        self.assertEqual(self.callback(state).location, '/')
        self.assertTrue(self.client.get('/api/me').json['authenticated'])
        self.assertEqual(self.callback(state).location, '/?yandex_status=error')
        self.assertEqual(profile.call_count, 1)
        self.assertEqual(self.client.get('/api/state').json['email'], 'user@example.com')

    @patch('app.yandex_profile', return_value=('mock-client:1', 'owner@example.com'))
    def test_never_grants_owner(self, profile):
        self.assertEqual(self.callback(self.start()).location, '/?yandex_status=error')
        self.assertFalse(self.client.get('/api/me').json['authenticated'])

    @patch('app.yandex_profile', return_value=('mock-client:1', 'user@example.com'))
    def test_wrong_state(self, profile):
        self.start()
        self.assertEqual(self.callback('wrong').location, '/?yandex_status=error')
        profile.assert_not_called()

    @patch('app.yandex_profile', return_value=('mock-client:1', 'user@example.com'))
    def test_closed_registration(self, profile):
        with patch.dict(os.environ, {'YANDEX_PUBLIC_REGISTRATION': '0'}):
            self.assertEqual(self.callback(self.start()).location, '/?yandex_status=error')
            self.assertFalse(self.client.get('/api/me').json['authenticated'])

    @patch('app.yandex_profile', return_value=('mock-client:1', 'user@example.com'))
    def test_allowlisted_registration_while_closed(self, profile):
        with patch.dict(os.environ, {'YANDEX_PUBLIC_REGISTRATION': '0', 'YANDEX_TEST_EMAILS': 'user@example.com'}):
            self.assertEqual(self.callback(self.start()).location, '/')
            self.assertTrue(self.client.get('/api/me').json['authenticated'])

    @patch('app.yandex_profile', return_value=('mock-client:1', 'other@example.com'))
    def test_allowlist_rejects_other_accounts(self, profile):
        with patch.dict(os.environ, {'YANDEX_PUBLIC_REGISTRATION': '0', 'YANDEX_TEST_EMAILS': 'user@example.com'}):
            self.assertEqual(self.callback(self.start()).location, '/?yandex_status=error')
            self.assertFalse(self.client.get('/api/me').json['authenticated'])

    @patch('app.yandex_profile')
    def test_same_email_cannot_link_existing_account(self, profile):
        profile.return_value = ('mock-client:1', 'user@example.com')
        self.assertEqual(self.callback(self.start()).location, '/')
        other = server.app.test_client()
        profile.return_value = ('mock-client:2', 'user@example.com')
        self.assertEqual(self.callback(self.start(other), other).location, '/?yandex_status=error')
        self.assertFalse(other.get('/api/me').json['authenticated'])

    @patch('app.yandex_profile')
    def test_two_accounts_get_separate_data(self, profile):
        profile.return_value = ('mock-client:1', 'a@example.com')
        self.assertEqual(self.callback(self.start()).location, '/')
        self.client.patch('/api/settings', json={'name':'First workspace'}, headers=self.headers)
        other = server.app.test_client()
        profile.return_value = ('mock-client:2', 'b@example.com')
        self.assertEqual(self.callback(self.start(other), other).location, '/')
        self.assertEqual(other.get('/api/state').json['email'], 'b@example.com')
        self.assertNotEqual(self.client.get('/api/state').json['workspace']['name'], other.get('/api/state').json['workspace']['name'])

    @patch('app.requests.get')
    @patch('app.requests.post')
    def test_provider_client_mismatch(self, post, get):
        post.return_value = Mock(status_code=200)
        post.return_value.json.return_value = {'access_token': 'mock'}
        get.return_value = Mock(status_code=200)
        get.return_value.json.return_value = {'id': '1', 'client_id': 'other-client', 'default_email': 'a@example.com'}
        with self.assertRaises(ValueError):
            server.yandex_profile('code', 'verifier')


if __name__ == '__main__':
    unittest.main()
