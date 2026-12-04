"""Verify server error localization without external services."""
import ast
import pathlib
import unittest
from unittest.mock import patch
import app as service
from localization import EN, localize_notice

class ServerLocalizationTests(unittest.TestCase):
    def test_literal_error_coverage(self):
        tree=ast.parse(pathlib.Path(service.__file__).read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='err' and node.args and isinstance(node.args[0],ast.Constant):
                self.assertIn(node.args[0].value,EN)

    def test_unauthorized_both_languages(self):
        client=service.app.test_client()
        with patch.object(service,'account',return_value=None):
            for lang,expected in [('ru','Войдите в кабинет'),('en','Sign in to your workspace')]:
                response=client.get('/api/state',headers={'X-Veltrix-Language':lang})
                self.assertEqual(response.status_code,401)
                self.assertEqual(response.json['error'],expected)
                self.assertEqual(response.headers['Cache-Control'],'no-store')

    def test_invalid_request_english(self):
        response=service.app.test_client().post('/api/leads',json={},headers={'X-Veltrix-Language':'en'})
        self.assertEqual(response.status_code,403)
        self.assertEqual(response.json['error'],'Invalid request')

    def test_notice_translation(self):
        msg='Дневной лимит AI исчерпан. Используется база знаний.'
        self.assertEqual(localize_notice(msg,'ru'),msg)
        self.assertEqual(localize_notice(msg,'en'),'Daily AI limit reached. Using the knowledge base.')
        self.assertIsNone(localize_notice(None,'en'))
        self.assertEqual(localize_notice('Gemini: HTTP 503. Временная ошибка Google.','en'),'Gemini: HTTP 503. Google API request failed. Using the knowledge base.')
        self.assertEqual(localize_notice('unknown','en'),'unknown')
