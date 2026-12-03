import os
import unittest
from unittest.mock import patch, Mock

import app as server


class MailProviderTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            'MAIL_PROVIDER': 'brevo',
            'BREVO_API_KEY': 'mock-key',
            'BREVO_SENDER_EMAIL': 'sender@example.com',
            'BREVO_SENDER_NAME': 'VELTRIX',
            'OWNER_EMAIL': 'owner@example.com',
            'OWNER_PASSWORD': 'test-only-password',
            'SESSION_SECRET': 'x' * 40,
            'PUBLIC_REGISTRATION': '1',
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.local = patch.object(server, 'LOCAL_TEST', True)
        self.local.start()
        self.addCleanup(self.local.stop)

    def test_brevo_configuration(self):
        self.assertTrue(server.email_enabled())
        self.assertTrue(server.registration_open())
        with patch.dict(os.environ, {'BREVO_API_KEY': ''}):
            self.assertFalse(server.email_enabled())
        with patch.dict(os.environ, {'BREVO_SENDER_EMAIL': 'invalid'}):
            self.assertFalse(server.registration_open())

    @patch('app.requests.post')
    def test_brevo_all_purposes(self, post):
        post.return_value = Mock(status_code=201)
        post.return_value.json.return_value = {'messageId': 'mock'}
        for purpose in ('register', 'reset', 'verify'):
            with self.subTest(purpose=purpose):
                server.send_code('user@example.com', purpose, '12345678')
                args, kwargs = post.call_args
                self.assertEqual(args[0], 'https://api.brevo.com/v3/smtp/email')
                self.assertEqual(kwargs['headers']['api-key'], 'mock-key')
                self.assertEqual(kwargs['json']['to'], [{'email': 'user@example.com'}])
                self.assertEqual(kwargs['json']['sender']['email'], 'sender@example.com')
                self.assertIn('12345678', kwargs['json']['textContent'])
                self.assertFalse(kwargs['allow_redirects'])

    @patch('app.requests.post')
    def test_brevo_missing_message_id(self, post):
        post.return_value = Mock(status_code=201)
        post.return_value.json.return_value = {}
        with self.assertRaises(ValueError):
            server.send_code('user@example.com', 'register', '12345678')

    @patch('app.requests.post')
    def test_brevo_provider_error(self, post):
        post.return_value.raise_for_status.side_effect = server.requests.HTTPError('mock error')
        with self.assertRaises(server.requests.HTTPError):
            server.send_code('user@example.com', 'register', '12345678')

    @patch('app.requests.post')
    def test_resend_compatibility(self, post):
        with patch.dict(os.environ, {'MAIL_PROVIDER': 'resend', 'RESEND_API_KEY': 'mock', 'IDENTITY_FROM': 'sender@example.com'}):
            self.assertTrue(server.email_enabled())
            post.return_value = Mock(status_code=200)
            server.send_code('user@example.com', 'reset', '12345678')
            self.assertEqual(post.call_args.args[0], 'https://api.resend.com/emails')

    def test_unknown_provider_disabled(self):
        with patch.dict(os.environ, {'MAIL_PROVIDER': 'unknown'}):
            self.assertFalse(server.email_enabled())


if __name__ == '__main__':
    unittest.main()
