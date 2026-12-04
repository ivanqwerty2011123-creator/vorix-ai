"""End-to-end integration against disposable local PostgreSQL; external APIs mocked."""
import json
import os
import unittest
import uuid
from unittest.mock import patch
from cryptography.fernet import Fernet
import app as service

@unittest.skipUnless(os.getenv('VELTRIX_PG_E2E')=='1' and service.DATABASE_URL=='postgresql://veltrix:ci-only@127.0.0.1:5432/veltrix_test','requires isolated CI PostgreSQL')
class PostgreSQLFlow(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg import sql
        schema='test_'+uuid.uuid4().hex
        dsn=service.DATABASE_URL
        with psycopg.connect(dsn) as c:
            c.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
        def cleanup():
            with psycopg.connect(dsn) as c:
                c.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))
        self.addCleanup(cleanup)
        self.key=Fernet.generate_key()
        for p in (patch.object(service,'db',side_effect=lambda:psycopg.connect(dsn,options='-c search_path='+schema)),
                  patch.object(service,'schema_ready',False),
                  patch.dict(os.environ,{'VK_COMMUNITY_ENCRYPTION_KEY':self.key.decode(),'VK_GROUP_ID':'111',
                    'VK_PUBLIC_COMMUNITY_ENROLLMENT':'0','VK_CLOSED_BETA_ENABLED':'1','VK_CLOSED_BETA_PAIRS':'b'*32+':333','VK_MULTI_QUEUE_ENABLED':'1','VK_MULTI_DRAFTS_ENABLED':'1',
                    'VK_MULTI_DELIVERY_ENABLED':'1','VK_MULTI_PRIVATE_VAULT_READY':'1','VK_MULTI_DELIVERY_TEST_GROUP':'222',
                    'GEMINI_API_KEY':''}),
                  patch.object(service.requests,'post',side_effect=AssertionError('unexpected network request'))):
            p.start()
            self.addCleanup(p.stop)
        service.schema()
        with service.tx() as c:
            for aid,group in [('owner','222'),('b'*32,'333')]:
                service.sql(c,'INSERT INTO veltrix_vk_links(account_id,vk_uid,group_id) VALUES (?,?,?)',(aid,'15',group))
                state=service.initial()
                state['workspace']['greeting']='Hello '+aid
                service.sql(c,'INSERT INTO veltrix_workspaces(account_id,data) VALUES (?,?)',(aid,json.dumps(state)))
        self.client=service.app.test_client()

    def api(self,aid,path,data=None):
        with patch.object(service,'auth',return_value=True),patch.object(service,'account_id',return_value=aid):
            if data is None:
                return self.client.get('/api/vk/community/'+path)
            return self.client.post('/api/vk/community/'+path,json=data,headers={'X-Vorix-Request':'1'})

    def callback(self,group,secret,kind='message_new',mid=42):
        return self.client.post('/api/vk/messages/callback',json={'group_id':int(group),'secret':secret,'type':kind,
            'object':{'message':{'peer_id':15,'from_id':15,'conversation_message_id':mid,'text':'Привет'}}})

    def test_two_community_full_flow(self):
        def fake_vk(token,method,params):
            if method=='groups.getTokenPermissions':return {'permissions':[]}
            if method=='messages.getConversations':return {'items':[]}
            if method=='groups.getCallbackConfirmationCode':return {'code':'confirm-'+params['group_id']}
            raise AssertionError('unexpected VK method')
        keys={}
        with patch.object(service,'vk_method',side_effect=fake_vk):
            for aid,group in [('owner','222'),('b'*32,'333')]:
                result=self.api(aid,'connect',{'group_id':group,'token':'test_only_token_for_group_'+group})
                self.assertEqual(result.status_code,200,result.get_data(as_text=True))
                keys[group]=result.json['callback_secret']
                self.assertEqual(self.callback(group,keys[group],'confirmation').data,('confirm-'+group).encode())
        self.assertEqual(self.callback('222',keys['333']).status_code,403)
        for group in keys:
            self.assertEqual(self.callback(group,keys[group]).status_code,200)
            self.assertEqual(self.callback(group,keys[group]).status_code,200)
        with service.tx() as c:
            self.assertEqual(service.sql(c,'SELECT COUNT(*) FROM veltrix_vk_inbox').fetchone()[0],2)
        self.assertEqual(service.vk_draft_once(),'drafted')
        self.assertEqual(service.vk_draft_once(),'drafted')
        self.assertEqual(service.vk_draft_once(),'empty')
        a=self.api('owner','drafts?group_id=222').json['drafts'][0]
        b=self.api('b'*32,'drafts?group_id=333').json['drafts'][0]
        self.assertEqual(a['answer'],'VELTRIX: Hello owner')
        self.assertEqual(b['answer'],'VELTRIX: Hello '+'b'*32)
        self.assertEqual(self.api('b'*32,'drafts?group_id=222').status_code,404)
        decision={'group_id':'222','event_key':a['event_key'],'action':'approve'}
        self.assertEqual(self.api('b'*32,'drafts/decision',decision).status_code,409)
        self.assertEqual(self.api('owner','drafts/decision',decision).json['status'],'approved')
        send={'group_id':'222','event_key':a['event_key'],'confirm':True}
        with patch.object(service,'vk_method',return_value=123) as vk:
            self.assertEqual(self.api('owner','drafts/send',send).json['status'],'sent')
            self.assertEqual(self.api('owner','drafts/send',send).status_code,409)
            vk.assert_called_once()
            self.assertEqual(vk.call_args.args[0],'test_only_token_for_group_222')
            self.assertEqual(vk.call_args.args[1],'messages.send')
            self.assertEqual(vk.call_args.args[2]['message'],'VELTRIX: Hello owner')
        self.assertEqual(self.api('owner','drafts?group_id=222').json['drafts'][0]['status'],'sent')
        self.assertEqual(self.api('owner','remove',{'group_id':'222'}).status_code,200)
        with service.tx() as c:
            self.assertEqual(service.sql(c,'SELECT COUNT(*) FROM veltrix_vk_inbox').fetchone()[0],1)
            self.assertEqual(service.sql(c,'SELECT COUNT(*) FROM veltrix_vk_drafts').fetchone()[0],1)

    def test_sandbox_payment_full_flow(self):
        from unittest.mock import Mock
        order_id=str(uuid.uuid4())
        payment_id=str(uuid.uuid4())
        url='https://yoomoney.ru/api-pages/v2/payment-confirm/epl?orderId=test'
        def api(aid,path,payload=None):
            with patch.object(service,'auth',return_value=True),patch.object(service,'account_id',return_value=aid):
                if payload is None:
                    return self.client.get('/api/billing/sandbox/'+path)
                return self.client.post('/api/billing/sandbox/'+path,json=payload,headers={'X-Vorix-Request':'1'})
        def reply(data):
            return Mock(status_code=200,json=Mock(return_value=data))
        payment={'id':payment_id,'test':True,'status':'pending','paid':False,
                 'amount':{'value':'100.00','currency':'RUB'},'metadata':{'order_id':order_id},
                 'confirmation':{'type':'redirect','confirmation_url':url}}
        shop=reply({'test':True,'account_id':'123'})
        payload={'order_id':order_id,'confirm_test':True}
        with patch.dict(os.environ,{'VELTRIX_PAYMENT_SANDBOX_ENABLED':'1','VELTRIX_YOOKASSA_TEST_ENABLED':'1','YOOKASSA_TEST_SHOP_ID':'123','YOOKASSA_TEST_SECRET':'test_dummy_key_not_real'}), patch('billing_yookassa.requests.request') as http:
            http.side_effect=[shop,reply(payment),shop,reply(payment),shop,reply(dict(payment,status='succeeded',paid=True))]
            self.assertEqual(api('b'*32,'orders',payload).status_code,403)
            self.assertEqual(api('owner','orders',payload).status_code,200)
            self.assertEqual(api('owner','orders',payload).status_code,200)
            self.assertEqual(len(api('owner','orders').json['orders']),1)
            self.assertEqual(api('owner','checkout',payload).json['confirmation_url'],url)
            self.assertEqual(api('owner','checkout',payload).status_code,409)
            self.assertEqual(api('b'*32,'verify',payload).status_code,403)
            self.assertFalse(api('owner','verify',payload).json['verified'])
            self.assertTrue(api('owner','verify',payload).json['verified'])
            item=api('owner','orders').json['orders'][0]
            self.assertEqual(item['status'],'verified_test')
            self.assertIsNone(item['confirmation_url'])
            self.assertEqual(http.call_count,6)
            self.assertEqual(http.call_args_list[1].kwargs['headers']['Idempotence-Key'],order_id)
            self.assertEqual(service.subscription_for('owner')['plan'],'free')
            with service.tx() as c:
                self.assertEqual(service.sql(c,'SELECT COUNT(*) FROM veltrix_sandbox_payments').fetchone()[0],1)
                self.assertEqual(service.sql(c,'SELECT COUNT(*) FROM veltrix_sandbox_confirmation').fetchone()[0],0)

    def test_synthetic_smoke_fixture(self):
        run_id='a'*32
        with patch.dict(os.environ,{'VK_MULTI_SMOKE_ID':run_id}):
            self.assertTrue(service.vk_smoke_seed())
            self.assertTrue(service.vk_smoke_seed())
        self.assertEqual(service.vk_draft_once(),'drafted')
        self.assertEqual(service.vk_draft_once(),'empty')
        with service.tx() as c:
            rows=service.sql(c,'SELECT event_key,status,answer FROM veltrix_vk_drafts').fetchall()
            self.assertEqual(len(rows),1)
            event,status,answer=rows[0]
            self.assertEqual(event,'smoke:'+run_id)
            self.assertEqual(status,'ready')
            self.assertEqual(json.loads(service.vk_vault().decrypt(answer.encode()))['text'],'VELTRIX: Здравствуйте! Чем могу помочь?')
        with patch.dict(os.environ,{'VK_MULTI_SMOKE_ID':''}):
            self.assertFalse(service.vk_smoke_seed())
        with service.tx() as c:
            self.assertEqual(service.sql(c,'SELECT COUNT(*) FROM veltrix_vk_inbox').fetchone()[0],0)
            self.assertEqual(service.sql(c,'SELECT COUNT(*) FROM veltrix_vk_drafts').fetchone()[0],0)

    def test_real_callback_smoke_routing(self):
        run_id='c'*32
        secret='test-only-callback-secret-123456789'
        env={'VK_CALLBACK_SMOKE_ID':run_id,'VK_AUTOREPLY_MODE':'test','VK_CALLBACK_SECRET':secret,
             'VK_CONFIRMATION_CODE':'test-code','VK_TEST_USER_ID':'15','VK_MULTI_SMOKE_ID':''}
        data={'group_id':111,'secret':secret,'type':'message_new',
              'object':{'message':{'peer_id':15,'from_id':15,'text':'Тест Veltrix очередь','conversation_message_id':42}}}
        with patch.dict(os.environ,env),patch.object(service,'vk_pilot_event',return_value=('ok',200)) as pilot:
            self.assertEqual(self.client.post('/api/vk/messages/callback',json=dict(data,secret='wrong')).status_code,403)
            wrong=dict(data,object={'message':dict(data['object']['message'],peer_id=16,from_id=16)})
            self.assertEqual(self.client.post('/api/vk/messages/callback',json=wrong).status_code,200)
            ordinary=dict(data,object={'message':dict(data['object']['message'],text='Привет')})
            self.assertEqual(self.client.post('/api/vk/messages/callback',json=ordinary).status_code,200)
            self.assertEqual(pilot.call_count,2)
            with service.tx() as c:
                self.assertEqual(service.sql(c,'SELECT COUNT(*) FROM veltrix_vk_inbox').fetchone()[0],0)
            for _ in range(2):
                self.assertEqual(self.client.post('/api/vk/messages/callback',json=data).status_code,200)
            self.assertEqual(pilot.call_count,2)
            self.assertEqual(service.vk_draft_once(),'drafted')
            with service.tx() as c:
                rows=service.sql(c,'SELECT event_key,payload FROM veltrix_vk_inbox').fetchall()
                self.assertEqual(len(rows),1)
                self.assertEqual(rows[0][0],'smoke:'+run_id)
                self.assertEqual(json.loads(service.vk_vault().decrypt(rows[0][1].encode())),{'peer_id':1,'message_id':1,'text':'Привет'})
            self.assertFalse(service.vk_smoke_seed())
        self.assertIsNone(service.vk_callback_smoke(data))

    def test_gemini_smoke_requires_provider_response(self):
        from unittest.mock import Mock
        run_id='gemini:'+'d'*32
        response=Mock()
        response.json.return_value={'candidates':[{'content':{'parts':[{'text':'CRM помогает управлять отношениями с клиентами.'}]}}]}
        with patch.dict(os.environ,{'VK_MULTI_SMOKE_ID':run_id,'GEMINI_API_KEY':'test-only-not-real','GEMINI_MODEL':'gemini-2.5-flash'}):
            self.assertTrue(service.vk_smoke_seed())
            self.assertTrue(service.vk_smoke_seed())
            service.requests.post.reset_mock()
            service.requests.post.side_effect=None
            service.requests.post.return_value=response
            self.assertEqual(service.vk_draft_once(),'drafted')
            self.assertEqual(service.vk_draft_once(),'empty')
            service.requests.post.assert_called_once()
            call=service.requests.post.call_args
            self.assertTrue(call.args[0].startswith('https://generativelanguage.googleapis.com/'))
            self.assertEqual(call.kwargs['json']['contents'],[{'role':'user','parts':[{'text':service.VK_SMOKE_GEMINI_PROMPT}]}])
            self.assertNotIn('Hello owner',json.dumps(call.kwargs['json']))
            with service.tx() as c:
                row=service.sql(c,'SELECT status,answer,attempts FROM veltrix_vk_drafts WHERE event_key=?',('smoke:'+run_id,)).fetchone()
                self.assertEqual((row[0],row[2]),('ready',1))
                self.assertEqual(json.loads(service.vk_vault().decrypt(row[1].encode()))['mode'],'Gemini')
        self.assertFalse(service.vk_smoke_seed(''))

    def test_gemini_smoke_rejects_fallback_and_reclaim(self):
        run_id='gemini:'+'e'*32
        with patch.dict(os.environ,{'GEMINI_API_KEY':''}):
            self.assertTrue(service.vk_smoke_seed(run_id))
            self.assertEqual(service.vk_draft_once(),'failed')
            with service.tx() as c:
                row=service.sql(c,'SELECT status,answer,attempts FROM veltrix_vk_drafts WHERE event_key=?',('smoke:'+run_id,)).fetchone()
                self.assertEqual(tuple(row),('failed','',1))
        self.assertFalse(service.vk_smoke_seed(''))
        self.assertTrue(service.vk_smoke_seed(run_id))
        self.assertIsNotNone(service.vk_draft_claim(int(__import__('time').time())))
        with service.tx() as c:
            service.sql(c,'UPDATE veltrix_vk_drafts SET lease_until=0 WHERE event_key=?',('smoke:'+run_id,))
        with patch.object(service,'vk_fast_answer',side_effect=AssertionError('must not repeat request')):
            self.assertEqual(service.vk_draft_once(),'failed')
        self.assertFalse(service.vk_smoke_seed(''))
