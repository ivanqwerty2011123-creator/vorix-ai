"""Offline chat context and concurrent CRM edit regression tests."""
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
import app as service

class ChatTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ctx=patch.multiple(service, DB=str(Path(tmp.name)/'test.sqlite3'),
                           DATABASE_URL='', schema_ready=False, LOCAL_TEST=True)
        ctx.start()
        self.addCleanup(ctx.stop)
        self.headers={'X-Vorix-Request':'1'}

    def test_context_is_bounded_and_excludes_vk(self):
        rows=[]
        for i in range(5):
            rows.extend([dict(dialog='Внутренний чат',direction='in',text='q'+str(i)),
                         dict(dialog='Внутренний чат',direction='out',text='a'+str(i)),
                         dict(dialog='VK — тест',direction='in',text='private vk')])
        rows.append(dict(dialog='Внутренний чат',direction='in',text='unpaired'))
        result=service.internal_chat_contents('now',{'messages':rows})
        self.assertEqual(len(result),7)
        self.assertEqual([x['role'] for x in result],['user','model']*3+['user'])
        self.assertEqual(result[0]['parts'][0]['text'],'q2')
        self.assertNotIn('private vk',str(result))
        self.assertNotIn('unpaired',str(result))

    def test_crm_edit_survives_slow_ai(self):
        done=threading.Event()
        result=[]
        threads=[]
        def edit():
            try:
                r=service.app.test_client().post('/api/leads',json={'name':'Concurrent client'},headers=self.headers)
                result.append(r.status_code)
            finally:done.set()
        def fake_ai(message,state):
            t=threading.Thread(target=edit,daemon=True)
            threads.append(t);t.start()
            self.assertTrue(done.wait(5),'CRM write blocked by AI call')
            self.assertEqual(result,[200])
            return 'AI answer'
        with patch.object(service,'account',return_value=('a'*32,'test@example.invalid')),patch.object(service,'budget',return_value=True),patch.object(service,'gemini',side_effect=fake_ai),patch.dict(os.environ,{'GEMINI_API_KEY':'unit-test-only'}):
            try:
                r=service.app.test_client().post('/api/chat',json={'message':'Hello'},headers=self.headers)
                self.assertEqual(r.status_code,200)
                self.assertEqual(r.json['reply'],'AI answer')
                with service.app.test_request_context('/api/state'):
                    state=service.load()
                    self.assertEqual(state['leads'][0]['name'],'Concurrent client')
                    self.assertEqual(state['messages'][-1]['text'],'AI answer')
            finally:
                for t in threads:t.join(6)

    def test_nontext_message_rejected(self):
        with patch.object(service,'account',return_value=('a'*32,'test@example.invalid')):
            r=service.app.test_client().post('/api/chat',json={'message':[]},headers=self.headers)
        self.assertEqual(r.status_code,400)

    def test_gemini_parses_only_complete_visible_text(self):
        response={'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':'private thought','thought':True},{'text':'  Hello'},{'text':'world  '}]}}]}
        self.assertEqual(service.gemini_answer(response),'Hello\nworld')

    def test_gemini_malformed_and_blocked_responses(self):
        for response in (None,[],{}, {'candidates':[]}, {'candidates':[None]},
                         {'candidates':[{'content':{'parts':[None]}}]},
                         {'candidates':[{'content':{'parts':[{'text':42}]}}]},
                         {'candidates':[{'content':{'parts':[{'text':'  '}]}}]},
                         {'candidates':[{'finishReason':'SAFETY','content':{'parts':[{'text':'blocked'}]}}]},
                         {'candidates':[{'finishReason':'MAX_TOKENS','content':{'parts':[{'text':'partial'}]}}]}):
            with self.subTest(response=response), self.assertRaises(ValueError):
                service.gemini_answer(response)

    def test_malformed_provider_response_falls_back_without_http_500(self):
        from unittest.mock import Mock
        mock=Mock(status_code=200)
        mock.json.return_value={'candidates':[{'content':{'parts':[None]}}]}
        with patch.object(service,'account',return_value=('a'*32,'test@example.invalid')),patch.object(service,'budget',return_value=True),patch.dict(os.environ,{'GEMINI_API_KEY':'unit-test-only'}),patch.object(service.requests,'post',return_value=mock):
            r=service.app.test_client().post('/api/chat',json={'message':'Hello'},headers=self.headers)
            self.assertEqual(r.status_code,200)
            self.assertTrue(r.json['ai_error'])
            self.assertTrue(r.json['reply'])
