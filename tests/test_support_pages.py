"""Public help pages must not depend on sign-in or send private question data."""
import pathlib
import unittest
import app as service

class SupportPagesTests(unittest.TestCase):
    def test_public_pages_and_security_headers(self):
        client=service.app.test_client()
        for path,marker in (('/support','VELTRIX / SUPPORT'),('/legal/preview','Preview service and data notice')):
            response=client.get(path)
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.headers['Cache-Control'],'no-store')
            self.assertIn("default-src 'none'",response.headers['Content-Security-Policy'])
            self.assertIn("frame-ancestors 'none'",response.headers['Content-Security-Policy'])
            self.assertIn(marker,response.get_data(as_text=True))

    def test_support_uses_local_answers_only(self):
        html=(pathlib.Path(service.__file__).parent/'support.html').read_text(encoding='utf-8')
        for forbidden in ('fetch(', 'XMLHttpRequest','localStorage','sessionStorage','sendBeacon','innerHTML'):
            self.assertNotIn(forbidden,html)
        self.assertIn('textContent',html)
        self.assertIn('not generative AI',html)
        self.assertIn('Human support is not configured yet',html)

    def test_legal_notice_does_not_claim_approval(self):
        response=service.app.test_client().get('/legal/preview').get_data(as_text=True)
        self.assertIn('not an approved privacy policy or agreement',response)
        self.assertIn('Frankfurt',response)
        self.assertIn('Do not upload real customer data',response)
