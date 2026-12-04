"""Offline security regression tests for community enrollment and callbacks."""
import json
import os
import unittest
from contextlib import contextmanager
from unittest.mock import patch, Mock
from cryptography.fernet import Fernet
import app as service

class CommunityTests(unittest.TestCase):
    def setUp(self):
        self.client = service.app.test_client()
        self.key = Fernet.generate_key()
        self.env = patch.dict(os.environ, {
            'VK_COMMUNITY_ENCRYPTION_KEY': self.key.decode(),
            'VK_GROUP_ID': '111',
            'VK_CALLBACK_SECRET': 'pilot-secret',
            'VK_CONFIRMATION_CODE': 'pilot-code',
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.encrypted = Fernet(self.key).encrypt(json.dumps({
            'token': 'dummy-test-only-token', 'secret': 'second-secret',
            'confirmation': 'second-code'
        }).encode()).decode()

    def post(self, **payload):
        return self.client.post('/api/vk/messages/callback', json=payload)

    def test_existing_pilot_confirmation(self):
        r = self.post(group_id=111, type='confirmation', secret='pilot-secret')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, b'pilot-code')

    def test_wrong_pilot_secret(self):
        self.assertEqual(self.post(group_id=111, type='confirmation', secret='bad').status_code, 403)

    def test_invalid_body(self):
        self.assertEqual(self.client.post('/api/vk/messages/callback', json=[]).status_code, 400)

    def test_connect_requires_session(self):
        r = self.client.post('/api/vk/community/connect', json={}, headers={'X-Vorix-Request': '1'})
        self.assertEqual(r.status_code, 401)

    def test_external_enrollment_closed_by_default(self):
        with patch.object(service, 'account_id', return_value='external'), patch.object(service, 'auth', return_value=True), patch.dict(os.environ, {'VK_PUBLIC_COMMUNITY_ENROLLMENT': '0'}):
            r = self.client.post('/api/vk/community/connect', json={}, headers={'X-Vorix-Request': '1'})
        self.assertEqual(r.status_code, 403)

    def test_vault_round_trip(self):
        vault = service.vk_vault()
        self.assertEqual(json.loads(vault.decrypt(self.encrypted.encode()))['secret'], 'second-secret')

    def test_community_secret_isolated(self):
        @contextmanager
        def tx():
            yield object()
        row = Mock()
        row.fetchone.return_value = (self.encrypted,)
        with patch.object(service, 'DATABASE_URL', 'test-only'), patch.object(service, 'schema'), patch.object(service, 'tx', tx), patch.object(service, 'sql', return_value=row) as sql:
            self.assertEqual(self.post(group_id=222, type='confirmation', secret='pilot-secret').status_code, 403)
            r = self.post(group_id=222, type='confirmation', secret='second-secret')
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.data, b'second-code')
            self.assertEqual(sql.call_args.args[2][0], '222')

    def test_unregistered_group_rejected(self):
        @contextmanager
        def tx():
            yield object()
        row = Mock()
        row.fetchone.return_value = None
        with patch.object(service, 'DATABASE_URL', 'test-only'), patch.object(service, 'schema'), patch.object(service, 'tx', tx), patch.object(service, 'sql', return_value=row):
            self.assertEqual(self.post(group_id=333, type='confirmation', secret='second-secret').status_code, 403)

if __name__ == '__main__':
    unittest.main()
