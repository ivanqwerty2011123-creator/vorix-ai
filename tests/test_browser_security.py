"""Security regression checks for browser request boundaries."""
import unittest
from unittest.mock import patch
import app as service

class BrowserSecurityTests(unittest.TestCase):
    def setUp(self):
        self.client=service.app.test_client()

    def test_cross_origin_mutations_are_rejected(self):
        for site in ('cross-site','same-site'):
            with patch.object(service,'account') as account:
                r=self.client.post('/api/leads',json={'name':'x'},headers={'X-Vorix-Request':'1','Sec-Fetch-Site':site})
                self.assertEqual(r.status_code,403)
                account.assert_not_called()

    def test_same_origin_and_legacy_requests_still_require_auth(self):
        for extra in ({},{'Sec-Fetch-Site':'same-origin'}):
            with patch.object(service,'account',return_value=None):
                r=self.client.post('/api/leads',json={'name':'x'},headers={'X-Vorix-Request':'1',**extra})
                self.assertEqual(r.status_code,401)

    def test_vk_callback_keeps_existing_authentication(self):
        with patch.dict('os.environ',{'VK_GROUP_ID':'111','VK_CALLBACK_SECRET':'pilot-secret','VK_CONFIRMATION_CODE':'pilot-code'}):
            r=self.client.post('/api/vk/messages/callback',json={'group_id':111,'type':'confirmation','secret':'wrong'},headers={'Sec-Fetch-Site':'cross-site'})
            self.assertEqual(r.status_code,403)
            r=self.client.post('/api/vk/messages/callback',json={'group_id':111,'type':'confirmation','secret':'pilot-secret'})
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.data,b'pilot-code')

    def test_security_headers(self):
        for path in ('/','/api/health'):
            with patch.dict('os.environ',{'RENDER':'true'}):
                r=self.client.get(path)
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.headers['Cache-Control'],'no-store')
            self.assertEqual(r.headers['Strict-Transport-Security'],'max-age=31536000')
            self.assertEqual(r.headers['X-Frame-Options'],'DENY')
            self.assertIn('camera=()',r.headers['Permissions-Policy'])
