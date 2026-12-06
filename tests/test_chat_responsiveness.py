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

    def test_usage_is_private_read_only_and_resets(self):
        at=1700000000
        with patch.object(service.time,'time',return_value=at):
            for _ in range(3):
                self.assertTrue(service.budget('gemini','a'*32,86400,service.AI_DAILY_ACCOUNT_LIMIT))
            self.assertTrue(service.budget('chat','a'*32,60,service.CHAT_MINUTE_LIMIT))
            self.assertTrue(service.budget('gemini','b'*32,86400,service.AI_DAILY_ACCOUNT_LIMIT))
            self.assertTrue(service.budget('gemini','global',86400,service.AI_DAILY_GLOBAL_LIMIT))
            with patch.object(service,'account',return_value=('a'*32,'a@example.invalid')):
                client=service.app.test_client()
                first=client.get('/api/usage')
                second=client.get('/api/usage?account_id='+'b'*32)
                self.assertEqual(first.status_code,200)
                self.assertEqual(first.json,second.json)
                self.assertEqual(set(first.json['usage']),{'ai_daily','chat_minute'})
                self.assertEqual(first.json['usage']['ai_daily'],dict(limit=20,used=3,remaining=17,resets_at=(at//86400+1)*86400))
                self.assertEqual(first.json['usage']['chat_minute']['used'],1)
                self.assertTrue(first.json['limits_shared_across_plans'])
            self.assertEqual(service.usage_for('b'*32,at)['ai_daily']['used'],1)
            self.assertEqual(service.usage_for('a'*32,(at//86400+1)*86400)['ai_daily']['used'],0)
        with patch.object(service,'account',return_value=None):
            self.assertEqual(service.app.test_client().get('/api/usage').status_code,401)

    def test_four_plan_catalog_and_expiration(self):
        catalog=service.plan_catalog()
        self.assertEqual([(p['id'],p['price_rub']) for p in catalog],[('free',0),('start',99),('pro',249),('business',499)])
        at=1700000000
        service.schema()
        for plan in ('start','pro','business'):
            with service.tx() as c:
                service.sql(c,'INSERT INTO veltrix_subscriptions(account_id,plan,expires_at,updated_at) VALUES (?,?,?,?) ON CONFLICT(account_id) DO UPDATE SET plan=excluded.plan,expires_at=excluded.expires_at',('a'*32,plan,at+60,at))
            active=service.subscription_for('a'*32,at)
            self.assertEqual(active['plan'],plan)
            self.assertEqual(active['branded_replies'],plan=='start')
            self.assertFalse(active['payments_enabled'])
            self.assertEqual(active['active_ai_daily_limit'],20)
            self.assertEqual(active['shared_ai_daily_limit'],100)
            self.assertEqual(service.subscription_for('a'*32,at+60)['plan'],'free')
            self.assertEqual(service.subscription_for('b'*32,at)['plan'],'free')
