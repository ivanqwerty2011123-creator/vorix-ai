import os
import tempfile
import time
import unittest
from unittest.mock import patch

import app as server


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for key, value in {
            'DB': os.path.join(temp.name, 'test.sqlite3'),
            'DATABASE_URL': '',
            'LOCAL_TEST': True,
            'schema_ready': False,
        }.items():
            p = patch.object(server, key, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.dict(os.environ, {
            'OWNER_EMAIL': 'owner@example.com',
            'OWNER_PASSWORD': 'owner-test-password',
            'SESSION_SECRET': 'x' * 40,
        })
        p.start()
        self.addCleanup(p.stop)
        self.headers = {'X-Vorix-Request': '1'}
        self.uid = 'a' * 32
        self.other_uid = 'b' * 32
        self.email = 'user@example.com'
        self.other_email = 'other@example.com'
        self.password = 'initial-test-password'
        self.new_password = 'new-test-password'
        server.schema()
        with server.tx() as c:
            for uid, email in ((self.uid, self.email), (self.other_uid, self.other_email)):
                server.sql(c, 'INSERT INTO veltrix_users(id,email,password_hash,created_at) VALUES (?,?,?,?)',
                           (uid, email, server.generate_password_hash(self.password), server.now()))
        self.client = server.app.test_client()
        self.anonymous = server.app.test_client()
        self.login(self.client, self.email, self.password)

    def login(self, client, email, password):
        return client.post('/api/login', json={'email': email, 'password': password}, headers=self.headers)

    def generate(self, client=None):
        return (client or self.client).post('/api/identity/recovery/generate', json={'confirmed': True}, headers=self.headers)

    def recover(self, code, email=None, client=None):
        return (client or self.anonymous).post('/api/identity/recovery/reset',
            json={'email': email or self.email, 'password': self.new_password, 'recovery_code': code}, headers=self.headers)

    def test_hashes_only_and_count(self):
        response = self.generate()
        self.assertEqual(response.status_code, 200)
        codes = response.json['codes']
        self.assertEqual(len(set(codes)), 10)
        with server.tx() as c:
            stored = {r[0] for r in server.sql(c, 'SELECT digest FROM veltrix_recovery_codes WHERE account_id=?', (self.uid,)).fetchall()}
        self.assertEqual(stored, {server.recovery_digest(self.uid, server.recovery_normalize(code)) for code in codes})
        self.assertTrue(all(code not in stored for code in codes))
        state = self.client.get('/api/state').json
        self.assertEqual(state['recovery_count'], 10)
        self.assertNotIn(codes[0], str(state))

    def test_reset_consumes_code_and_revokes_sessions(self):
        second = server.app.test_client()
        self.assertEqual(self.login(second, self.email, self.password).status_code, 200)
        codes = self.generate().json['codes']
        self.assertEqual(self.recover(codes[0]).status_code, 200)
        self.assertFalse(self.client.get('/api/me').json['authenticated'])
        self.assertFalse(second.get('/api/me').json['authenticated'])
        self.assertEqual(self.recover(codes[0]).status_code, 400)
        self.assertEqual(self.login(self.anonymous, self.email, self.password).status_code, 401)
        self.assertEqual(self.login(self.anonymous, self.email, self.new_password).status_code, 200)
        self.assertEqual(self.anonymous.get('/api/state').json['recovery_count'], 9)

    def test_regeneration_invalidates_old_codes(self):
        old = self.generate().json['codes']
        new = self.generate().json['codes']
        self.assertEqual(self.recover(old[0]).status_code, 400)
        self.assertEqual(self.recover(new[0]).status_code, 200)

    def test_other_account_and_owner_are_not_recoverable(self):
        code = self.generate().json['codes'][0]
        self.assertEqual(self.recover(code, self.other_email).status_code, 400)
        self.assertEqual(self.recover(code, 'owner@example.com').status_code, 400)
        self.assertEqual(self.recover(code).status_code, 200)

    def test_requires_fresh_login(self):
        with server.tx() as c:
            server.sql(c, 'UPDATE veltrix_sessions SET expires=? WHERE account_id=?',
                       (int(time.time()) + server.SESSION_SECONDS - 301, self.uid))
        self.assertEqual(self.generate().status_code, 403)

    def test_owner_generation_forbidden(self):
        self.assertEqual(self.login(self.anonymous, 'owner@example.com', 'owner-test-password').status_code, 200)
        self.assertEqual(self.generate(self.anonymous).status_code, 403)

    def test_generation_requires_auth_and_confirmation(self):
        self.assertEqual(self.generate(self.anonymous).status_code, 401)
        self.assertEqual(self.client.post('/api/identity/recovery/generate', json={}, headers=self.headers).status_code, 400)
        self.assertEqual(self.client.post('/api/identity/recovery/generate', json={'confirmed': True}).status_code, 403)

    def test_rate_limit(self):
        code = 'a' * 32
        for _ in range(10):
            self.assertEqual(self.recover(code).status_code, 400)
        self.assertEqual(self.recover(code).status_code, 429)


if __name__ == '__main__':
    unittest.main()
