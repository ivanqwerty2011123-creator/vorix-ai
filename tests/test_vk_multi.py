"""Offline security regression tests for community enrollment and callbacks."""
import json
import os
import unittest
import tempfile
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

class InboxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.key = Fernet.generate_key()
        for p in (patch.object(service, 'DATABASE_URL', ''), patch.object(service, 'DB', self.temp.name+'/test.sqlite3'), patch.object(service, 'schema_ready', False), patch.dict(os.environ, {'VK_COMMUNITY_ENCRYPTION_KEY':self.key.decode(),'VK_MULTI_QUEUE_ENABLED':'0'})):
            p.start()
            self.addCleanup(p.stop)
        service.schema()
        with service.tx() as c:
            for group, aid, creds, confirmed in [('222','alpha','cred-a',1),('333','beta','cred-b',1),('444','gamma','cred-c',0)]:
                service.sql(c,'INSERT INTO veltrix_vk_communities(group_id,account_id,credentials,confirmed,created_at) VALUES (?,?,?,?,?)',(group,aid,creds,confirmed,1))

    def event(self, group, creds, text='private message', mid=42, **fields):
        msg = dict(peer_id=15, from_id=15, conversation_message_id=mid, text=text)
        msg.update(fields)
        return service.vk_queue_message({'type':'message_new','object':{'message':msg}},group,creds)

    def rows(self):
        with service.tx() as c:
            return service.sql(c,'SELECT group_id,account_id,payload FROM veltrix_vk_inbox ORDER BY group_id').fetchall()

    def test_collection_disabled_default(self):
        self.assertFalse(service.vk_multi_queue_enabled())

    def test_duplicate_and_tenant_isolation(self):
        self.assertEqual(self.event('222','cred-a','alpha confidential'),('ok',200))
        self.assertEqual(self.event('222','cred-a','duplicate'),('ok',200))
        self.assertEqual(self.event('333','cred-b','beta confidential'),('ok',200))
        rows = self.rows()
        self.assertEqual([(r[0],r[1]) for r in rows],[('222','alpha'),('333','beta')])
        self.assertNotIn('confidential',rows[0][2])
        self.assertEqual(json.loads(Fernet(self.key).decrypt(rows[0][2].encode()))['text'],'alpha confidential')
        self.assertEqual(json.loads(Fernet(self.key).decrypt(rows[1][2].encode()))['text'],'beta confidential')

    def test_stale_credentials_and_unconfirmed_and_outgoing(self):
        self.event('222','cred-b')
        self.event('444','cred-c')
        self.event('222','cred-a',out=1)
        self.event('222','cred-a',from_id=99)
        self.assertEqual(self.rows(),[])

    def test_database_failure_not_acknowledged(self):
        with patch.object(service,'tx',side_effect=RuntimeError('test failure')):
            self.assertEqual(self.event('222','cred-a'),('Busy',503))

class DraftTests(InboxTests):
    def enable(self):
        p=patch.dict(os.environ, {'VK_MULTI_DRAFTS_ENABLED':'1','VK_MULTI_QUEUE_ENABLED':'1','VK_MULTI_PRIVATE_VAULT_READY':'1'})
        p.start()
        self.addCleanup(p.stop)

    def test_worker_disabled(self):
        self.event('222','cred-a')
        self.assertEqual(service.vk_draft_once(),'disabled')

    def test_draft_isolation(self):
        self.enable()
        with service.tx() as c:
            for aid in ['alpha','beta']:
                state=service.initial()
                state['knowledge']=[{'question':'business','answer':aid}]
                state['messages']=[{'text':'secret transcript'}]
                service.sql(c,'INSERT INTO veltrix_workspaces(account_id,data) VALUES (?,?)',(aid,json.dumps(state)))
        self.event('222','cred-a','first')
        self.event('333','cred-b','second')
        seen=[]
        def generate(message,state,aid,dialog):
            self.assertEqual(state['knowledge'][0]['answer'],aid)
            self.assertEqual(state['messages'],[])
            seen.append((aid,dialog,message))
            return aid,'test'
        self.assertEqual(service.vk_draft_once(generate),'drafted')
        self.assertEqual(service.vk_draft_once(generate),'drafted')
        self.assertEqual(service.vk_draft_once(generate),'empty')
        self.assertEqual(seen,[('alpha','VK:222:15','first'),('beta','VK:333:15','second')])
        with service.tx() as c:
            rows=service.sql(c,'SELECT answer FROM veltrix_vk_drafts ORDER BY event_key').fetchall()
        self.assertEqual([json.loads(Fernet(self.key).decrypt(r[0].encode()))['text'] for r in rows],['VELTRIX: alpha','VELTRIX: beta'])

    def test_lease_recovery_and_stale_finish(self):
        self.event('222','cred-a')
        at=int(__import__('time').time())
        first=service.vk_draft_claim(at)
        self.assertIsNone(service.vk_draft_claim(at+1))
        second=service.vk_draft_claim(at+121)
        self.assertNotEqual(first[-1],second[-1])
        self.assertFalse(service.vk_draft_finish(first[0],first[-1],'ready','old'))
        self.assertTrue(service.vk_draft_finish(second[0],second[-1],'ready','new'))

    def test_expiry_removes_draft(self):
        self.event('222','cred-a')
        at=int(__import__('time').time())
        first=service.vk_draft_claim(at)
        service.vk_draft_finish(first[0],first[-1],'ready','test')
        self.assertIsNone(service.vk_draft_claim(at+8*86400))
        with service.tx() as c:
            self.assertEqual(service.sql(c,'SELECT COUNT(*) FROM veltrix_vk_drafts').fetchone()[0],0)

class RunnerTests(unittest.TestCase):
    def test_runner_disabled(self):
        import vk_worker
        with patch.object(vk_worker,'enabled',return_value=False):
            process=Mock()
            self.assertEqual(vk_worker.run(Mock(),process=process),'disabled')
            process.assert_not_called()

    def test_runner_once(self):
        import vk_worker
        import threading
        with patch.object(vk_worker,'enabled',return_value=True), patch.object(service,'vk_vault'):
            process=Mock(return_value='drafted')
            self.assertEqual(vk_worker.run(threading.Event(),once=True,process=process,heartbeat=Mock()),'drafted')
            process.assert_called_once()

    def test_runner_failure_no_secret_logging(self):
        import vk_worker
        import threading
        with patch.object(vk_worker,'enabled',return_value=True), patch.object(service,'vk_vault'):
            process=Mock(side_effect=ValueError('private test string'))
            with self.assertLogs(level='WARNING') as logs:
                self.assertEqual(vk_worker.run(threading.Event(),once=True,process=process,heartbeat=Mock()),'error')
            self.assertNotIn('private test string',str(logs.output))

class DraftReviewTests(InboxTests):
    def make_drafts(self):
        for group, creds, message in [('222','cred-a','alpha message'),('333','cred-b','beta message')]:
            self.event(group,creds,message)
        at=int(__import__('time').time())
        for _ in range(2):
            row=service.vk_draft_claim(at)
            answer=Fernet(self.key).encrypt(json.dumps({'text':'reply '+row[2],'mode':'test'}).encode()).decode()
            self.assertTrue(service.vk_draft_finish(row[0],row[-1],'ready',answer))

    def test_review_own_drafts_only(self):
        self.make_drafts()
        client=service.app.test_client()
        with patch.object(service,'auth',return_value=True),patch.object(service,'account_id',return_value='alpha'):
            r=client.get('/api/vk/community/drafts?group_id=222')
            self.assertEqual(r.status_code,200)
            self.assertEqual(r.json['drafts'][0]['message'],'alpha message')
            self.assertEqual(r.json['drafts'][0]['answer'],'reply alpha')
            self.assertNotIn('beta',r.get_data(as_text=True))
            self.assertEqual(r.headers.get('Cache-Control'),'no-store')
            self.assertEqual(client.get('/api/vk/community/drafts?group_id=333').status_code,404)

    def test_review_requires_authentication(self):
        self.assertEqual(service.app.test_client().get('/api/vk/community/drafts?group_id=222').status_code,401)

    def test_review_excludes_expired(self):
        self.make_drafts()
        with service.tx() as c:
            service.sql(c,'UPDATE veltrix_vk_inbox SET created_at=1')
        with patch.object(service,'auth',return_value=True),patch.object(service,'account_id',return_value='alpha'):
            r=service.app.test_client().get('/api/vk/community/drafts?group_id=222')
            self.assertEqual(r.json,{'drafts':[]})

class DraftDecisionTests(DraftReviewTests):
    def decision(self, aid, group, event, action):
        with patch.object(service,'auth',return_value=True),patch.object(service,'account_id',return_value=aid):
            return service.app.test_client().post('/api/vk/community/drafts/decision',json={'group_id':group,'event_key':event,'action':action},headers={'X-Vorix-Request':'1'})

    def test_decision_isolated_and_not_sent(self):
        self.make_drafts()
        with patch.object(service,'vk_method') as vk:
            self.assertEqual(self.decision('alpha','333','vk:333:15:42','approve').status_code,409)
            result=self.decision('alpha','222','vk:222:15:42','approve')
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json,{'ok':True,'status':'approved','sent':False})
            self.assertEqual(self.decision('alpha','222','vk:222:15:42','approve').status_code,409)
            self.assertEqual(self.decision('beta','333','vk:333:15:42','reject').json['status'],'rejected')
            vk.assert_not_called()

    def test_decision_expired(self):
        self.make_drafts()
        with service.tx() as c:
            service.sql(c,'UPDATE veltrix_vk_inbox SET created_at=1')
        self.assertEqual(self.decision('alpha','222','vk:222:15:42','approve').status_code,409)

class DeliveryTests(DraftDecisionTests):
    def send(self, aid='owner', confirm=True):
        with patch.object(service,'auth',return_value=True),patch.object(service,'account_id',return_value=aid):
            return service.app.test_client().post('/api/vk/community/drafts/send',json={'group_id':'222','event_key':'vk:222:15:42','confirm':confirm},headers={'X-Vorix-Request':'1'})

    def test_delivery_off_by_default(self):
        with patch.dict(os.environ,{'VK_MULTI_DELIVERY_ENABLED':'0'}),patch.object(service,'vk_method') as vk:
            self.assertEqual(self.send().status_code,403)
            vk.assert_not_called()

    def prepare_delivery(self):
        self.make_drafts()
        credentials=Fernet(self.key).encrypt(json.dumps({'token':'test-only-token'}).encode()).decode()
        with service.tx() as c:
            service.sql(c,"UPDATE veltrix_vk_inbox SET account_id='owner' WHERE group_id='222'")
            service.sql(c,"UPDATE veltrix_vk_communities SET account_id='owner',credentials=? WHERE group_id='222'",(credentials,))
        self.assertEqual(self.decision('owner','222','vk:222:15:42','approve').status_code,200)
        p=patch.dict(os.environ,{'VK_MULTI_DELIVERY_ENABLED':'1','VK_MULTI_PRIVATE_VAULT_READY':'1','VK_MULTI_DELIVERY_TEST_GROUP':'222','VK_MULTI_QUEUE_ENABLED':'1'})
        p.start()
        self.addCleanup(p.stop)

    def test_explicit_delivery_once(self):
        self.prepare_delivery()
        with patch.object(service,'vk_method',return_value=123) as vk:
            self.assertEqual(self.send(aid='beta').status_code,403)
            self.assertEqual(self.send(confirm=False).status_code,403)
            self.assertEqual(self.send().json['status'],'sent')
            self.assertEqual(self.send().status_code,409)
            vk.assert_called_once()
            self.assertEqual(vk.call_args.args[1],'messages.send')
            self.assertEqual(vk.call_args.args[2]['peer_id'],15)

    def test_uncertain_delivery_no_retry(self):
        self.prepare_delivery()
        with patch.object(service,'vk_method',side_effect=TimeoutError('test timeout')) as vk:
            self.assertEqual(self.send().json['status'],'uncertain')
            self.assertEqual(self.send().status_code,409)
            vk.assert_called_once()

class DeliveryAvailabilityTests(DeliveryTests):
    def test_delivery_availability_server_owned(self):
        self.prepare_delivery()
        with patch.object(service,'auth',return_value=True),patch.object(service,'account_id',return_value='owner'):
            response=service.app.test_client().get('/api/vk/community/drafts?group_id=222')
            self.assertEqual(response.status_code,200)
            self.assertTrue(response.json['drafts'][0]['can_send'])
            with patch.dict(os.environ,{'VK_MULTI_DELIVERY_ENABLED':'0'}):
                response=service.app.test_client().get('/api/vk/community/drafts?group_id=222')
                self.assertFalse(response.json['drafts'][0]['can_send'])

class LaunchSafetyTests(unittest.TestCase):
    def test_vault_opt_in_required(self):
        with patch.dict(os.environ,{'VK_COMMUNITY_ENCRYPTION_KEY':Fernet.generate_key().decode(),'VK_MULTI_PRIVATE_VAULT_READY':'0','VK_MULTI_QUEUE_ENABLED':'1'}):
            self.assertFalse(service.vk_private_vault_ready())
            self.assertFalse(service.vk_multi_queue_enabled())

    def test_invalid_key_rejected(self):
        with patch.dict(os.environ,{'VK_COMMUNITY_ENCRYPTION_KEY':'invalid','VK_MULTI_PRIVATE_VAULT_READY':'1','VK_MULTI_QUEUE_ENABLED':'1'}):
            self.assertFalse(service.vk_private_vault_ready())
            self.assertFalse(service.vk_multi_queue_enabled())

    def test_disclosed_key_fingerprint_rejected(self):
        with patch.dict(os.environ,{'VK_COMMUNITY_ENCRYPTION_KEY':Fernet.generate_key().decode(),'VK_MULTI_PRIVATE_VAULT_READY':'1'}), patch.object(service.hashlib,'sha256') as sha:
            sha.return_value.hexdigest.return_value='6c348bdb1a236bdbc3d0652516233fd894642ed4eeb33dd9b2a2d74983959d8b'
            self.assertFalse(service.vk_private_vault_ready())

    def test_valid_private_key_enables_queue(self):
        with patch.dict(os.environ,{'VK_COMMUNITY_ENCRYPTION_KEY':Fernet.generate_key().decode(),'VK_MULTI_PRIVATE_VAULT_READY':'1','VK_MULTI_QUEUE_ENABLED':'1'}):
            self.assertTrue(service.vk_private_vault_ready())
            self.assertTrue(service.vk_multi_queue_enabled())

class SubscriptionTests(InboxTests):
    def test_isolated_paid_entitlement(self):
        at=int(__import__('time').time())
        with service.tx() as c:
            service.sql(c,'INSERT INTO veltrix_subscriptions(account_id,plan,expires_at,updated_at) VALUES (?,?,?,?)',('alpha','pro',at+3600,at))
        self.assertEqual(service.subscription_for('alpha',at)['plan'],'pro')
        self.assertFalse(service.subscription_for('alpha',at)['branded_replies'])
        self.assertTrue(service.subscription_for('beta',at)['branded_replies'])
        self.assertTrue(service.subscription_for('alpha',at+3600)['branded_replies'])
        self.assertEqual(service.subscription_prefix('alpha'),'')
        self.assertEqual(service.subscription_prefix('beta'),'VELTRIX: ')

    def test_subscription_read_only_and_authenticated(self):
        client=service.app.test_client()
        self.assertEqual(client.get('/api/subscription').status_code,401)
        with patch.object(service,'auth',return_value=True),patch.object(service,'account_id',return_value='alpha'):
            self.assertEqual(client.get('/api/subscription').json['plan'],'free')
            self.assertEqual(client.post('/api/subscription',json={'plan':'pro'},headers={'X-Vorix-Request':'1'}).status_code,404)
            self.assertEqual(client.get('/api/subscription').json['plan'],'free')

class VKReadinessTests(InboxTests):
    def status(self,aid):
        with patch.object(service,'auth',return_value=True),patch.object(service,'account_id',return_value=aid):
            r=service.app.test_client().get('/api/vk/status')
            self.assertEqual(r.status_code,200)
            return r.json

    def test_setup_scoped_and_closed_by_default(self):
        with patch.dict(os.environ,{'VK_CLOSED_BETA_ENABLED':'0','VK_MULTI_PRIVATE_VAULT_READY':'0','VK_MULTI_QUEUE_ENABLED':'0'}):
            a=self.status('alpha')
            self.assertEqual([x['group_id'] for x in a['communities']],['222'])
            self.assertFalse(a['setup']['enrollment_allowed'])
            self.assertFalse(a['setup']['storage_ready'])
            self.assertFalse(a['setup']['queue_enabled'])
            self.assertFalse(a['communities'][0]['receiving'])
            self.assertFalse(a['communities'][0]['delivery_available'])
            self.assertTrue(self.status('owner')['setup']['enrollment_allowed'])
            self.assertNotIn('credentials',str(a))

    def test_setup_reports_only_own_allowlist_membership(self):
        aid='a'*32
        with patch.dict(os.environ,{'VK_CLOSED_BETA_ENABLED':'1','VK_CLOSED_BETA_PAIRS':aid+':222'}):
            self.assertTrue(self.status(aid)['setup']['enrollment_allowed'])
            self.assertFalse(self.status('b'*32)['setup']['enrollment_allowed'])
            self.assertNotIn(aid,str(self.status('b'*32)))

class VKLoginTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        for p in (patch.multiple(service,DATABASE_URL='',DB=self.temp.name+'/test.sqlite3',schema_ready=False,LOCAL_TEST=True),
                  patch.dict(os.environ,{'OWNER_EMAIL':'owner@example.invalid','OWNER_PASSWORD':'test-only-password','SESSION_SECRET':'test-secret-not-production-0123456789','VK_CLIENT_ID':'12345','VK_REDIRECT_URI':'https://vorix-ai.onrender.com/api/vk/callback','VK_LOGIN_ENABLED':'1','VK_LOGIN_PUBLIC_REGISTRATION':'0','VK_LOGIN_TEST_EMAILS':'fixture@example.invalid'})):
            p.start()
            self.addCleanup(p.stop)
        self.client=service.app.test_client()
        self.headers={'X-Vorix-Request':'1'}

    def start(self,client=None):
        from urllib.parse import urlsplit,parse_qs
        client=client or self.client
        r=client.post('/api/vk/login/start',json={'beta_consent':True},headers=self.headers)
        self.assertEqual(r.status_code,200)
        url=urlsplit(r.json['authorize_url'])
        self.assertEqual((url.scheme,url.netloc,url.path),('https','id.vk.ru','/authorize'))
        q=parse_qs(url.query)
        self.assertEqual(q['code_challenge_method'],['s256'])
        self.assertIn('email',q['scope'][0].split())
        return q['state'][0]

    def callback(self,state,client=None):
        return (client or self.client).get('/api/vk/callback',query_string={'state':state,'code':'fixture-code','device_id':'fixture-device'})

    def test_feature_flag_and_consent(self):
        self.assertEqual(self.client.post('/api/vk/login/start',json={'beta_consent':True}).status_code,403)
        self.assertEqual(self.client.post('/api/vk/login/start',json={},headers=self.headers).status_code,400)
        with patch.dict(os.environ,{'VK_LOGIN_ENABLED':'0'}):
            self.assertFalse(self.client.get('/api/me').json['vk_login'])
            self.assertEqual(self.client.post('/api/vk/login/start',json={'beta_consent':True},headers=self.headers).status_code,503)

    def test_login_registration_repeat_and_browser_binding(self):
        state=self.start()
        self.assertTrue(state.startswith('l_'))
        with patch.object(service,'vk_login_profile',return_value=('12345:99','fixture@example.invalid')) as profile:
            self.assertIn('vk_login_status=error',self.callback(state,service.app.test_client()).location)
            profile.assert_not_called()
            self.assertEqual(self.callback(state).location,'/')
            self.assertTrue(self.client.get('/api/me').json['authenticated'])
            self.assertEqual(self.client.get('/api/state').json['email'],'fixture@example.invalid')
            self.client.post('/api/logout',json={},headers=self.headers)
            with self.client.session_transaction() as sess:sess['vk_login_state']=state
            self.assertIn('vk_login_status=error',self.callback(state).location)
            profile.assert_called_once()
            state2=self.start()
            self.assertEqual(self.callback(state2).location,'/')
        with service.tx() as c:
            self.assertEqual(service.sql(c,'SELECT COUNT(*) FROM veltrix_users').fetchone()[0],1)
            self.assertEqual(service.sql(c,'SELECT COUNT(*) FROM veltrix_oauth_identities WHERE provider=?',('vk',)).fetchone()[0],1)
            self.assertEqual(service.sql(c,'SELECT COUNT(*) FROM veltrix_verified_emails').fetchone()[0],0)

    def test_closed_registration_and_existing_email_not_linked(self):
        state=self.start()
        with patch.object(service,'vk_login_profile',return_value=('12345:99','not-allowed@example.invalid')):
            self.assertIn('vk_login_status=error',self.callback(state).location)
        with service.tx() as c:
            service.sql(c,'INSERT INTO veltrix_users(id,email,password_hash,created_at) VALUES (?,?,?,?)',('a'*32,'fixture@example.invalid','not-a-password','test'))
            service.vk_write_link(c,'a'*32,'99','222')
        state=self.start()
        with patch.object(service,'vk_login_profile',return_value=('12345:99','fixture@example.invalid')):
            self.assertIn('vk_login_status=error',self.callback(state).location)
        self.assertFalse(self.client.get('/api/me').json['authenticated'])
        with service.tx() as c:
            self.assertEqual(service.sql(c,'SELECT COUNT(*) FROM veltrix_oauth_identities').fetchone()[0],0)

    def test_public_registration_cap_does_not_block_existing_identity(self):
        at=int(__import__('time').time())
        bucket=f'86400:{at//86400}:vk_registration:global'
        with patch.dict(os.environ,{'VK_LOGIN_PUBLIC_REGISTRATION':'1'}):
            state=self.start()
            with patch.object(service,'vk_login_profile',return_value=('12345:99','new@example.invalid')):
                self.assertEqual(self.callback(state).location,'/')
            self.client.post('/api/logout',json={},headers=self.headers)
            with service.tx() as c:
                service.sql(c,'UPDATE veltrix_limits SET n=? WHERE bucket=?',(30,bucket))
            state=self.start()
            with patch.object(service,'vk_login_profile',return_value=('12345:100','other@example.invalid')):
                self.assertIn('vk_login_status=error',self.callback(state).location)
            self.assertFalse(self.client.get('/api/me').json['authenticated'])
            state=self.start()
            with patch.object(service,'vk_login_profile',return_value=('12345:99','new@example.invalid')):
                self.assertEqual(self.callback(state).location,'/')
            with service.tx() as c:
                self.assertEqual(service.sql(c,'SELECT COUNT(*) FROM veltrix_users').fetchone()[0],1)

    def test_provider_identity_mismatch_rejected(self):
        token=Mock(status_code=200)
        token.json.return_value={'access_token':'fixture-token','state':'fixture-state','user_id':99}
        info=Mock(status_code=200)
        info.json.return_value={'user':{'user_id':100,'email':'fixture@example.invalid'}}
        with patch.object(service.requests,'post',side_effect=[token,info]):
            with self.assertRaises(ValueError):
                service.vk_login_profile('fixture-code','fixture-device','fixture-state','fixture-verifier')

class TrialAdminTests(InboxTests):
    def setUp(self):
        super().setUp()
        self.aid='a'*32
        self.other='b'*32
        with service.tx() as c:
            for uid in (self.aid,self.other):
                service.sql(c,'INSERT INTO veltrix_users(id,email,password_hash,created_at) VALUES (?,?,?,?)',(uid,uid+'@example.invalid','not-a-password','test'))
        p=patch.dict(os.environ,{'VELTRIX_TRIAL_ADMIN_ENABLED':'1','VELTRIX_TRIAL_TEST_ACCOUNT':self.aid})
        p.start()
        self.addCleanup(p.stop)

    def trial(self,actor='owner',target=None,action='grant',days=7,confirm=True):
        with patch.object(service,'auth',return_value=True),patch.object(service,'account_id',return_value=actor),patch.object(service,'budget',return_value=True):
            return service.app.test_client().post('/api/admin/subscriptions/trial',json={'account_id':target or self.aid,'action':action,'days':days,'confirm':confirm},headers={'X-Vorix-Request':'1'})

    def test_trial_permissions_and_validation(self):
        self.assertEqual(self.trial(actor=self.other).status_code,403)
        self.assertEqual(self.trial(target=self.other).status_code,403)
        self.assertEqual(self.trial(days=31).status_code,400)
        self.assertEqual(self.trial(confirm=False).status_code,400)
        with patch.dict(os.environ,{'VELTRIX_TRIAL_ADMIN_ENABLED':'0'}):
            self.assertEqual(self.trial().status_code,403)
        self.assertEqual(service.subscription_for(self.aid)['plan'],'free')

    def test_trial_grant_and_revoke_audited(self):
        r=self.trial()
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json['subscription']['plan'],'pro')
        self.assertFalse(r.json['payment_charged'])
        self.assertEqual(service.subscription_for(self.other)['plan'],'free')
        self.assertEqual(self.trial(action='revoke').json['subscription']['plan'],'free')
        with service.tx() as c:
            self.assertEqual(service.sql(c,'SELECT COUNT(*) FROM veltrix_subscription_audit WHERE account_id=?',(self.aid,)).fetchone()[0],2)

    def test_existing_non_trial_pro_protected(self):
        at=int(__import__('time').time())
        with service.tx() as c:
            service.sql(c,'INSERT INTO veltrix_subscriptions(account_id,plan,expires_at,updated_at) VALUES (?,?,?,?)',(self.aid,'pro',at+3600,at))
        self.assertEqual(self.trial(action='revoke').status_code,409)
        self.assertEqual(service.subscription_for(self.aid)['plan'],'pro')

    def test_free_launch_disables_commercial_operations_and_preserves_entitlements(self):
        at=int(__import__('time').time())
        with service.tx() as c:
            service.sql(c,'INSERT INTO veltrix_subscriptions(account_id,plan,expires_at,updated_at) VALUES (?,?,?,?)',(self.aid,'pro',at+3600,at))
        with patch.dict(os.environ,{'VELTRIX_FREE_LAUNCH':'1','VELTRIX_PAYMENT_SANDBOX_ENABLED':'1'}):
            for aid in (self.aid,self.other,'owner'):
                status=service.subscription_for(aid,at)
                self.assertEqual(status['plan'],'free')
                self.assertTrue(status['free_launch'])
                self.assertEqual(status['catalog'],[])
                self.assertEqual(status['price_rub'],0)
                self.assertFalse(status['payments_enabled'])
                self.assertFalse(status['branded_replies'])
                self.assertEqual(status['active_ai_daily_limit'],20)
                self.assertEqual(status['shared_ai_daily_limit'],100)
            self.assertFalse(service.sandbox_order_access('owner'))
            self.assertEqual(service.vk_brand_prefix(),'')
            self.assertEqual(self.trial(action='revoke').status_code,403)
            with patch.object(service,'auth',return_value=True),patch.object(service,'account_id',return_value='owner'):
                client=service.app.test_client()
                self.assertEqual(client.get('/api/billing/sandbox/orders').status_code,403)
                self.assertEqual(client.post('/api/billing/sandbox/checkout',json={},headers={'X-Vorix-Request':'1'}).status_code,403)
        self.assertEqual(service.subscription_for(self.aid,at)['plan'],'pro')
        self.assertEqual(len(service.plan_catalog()),4)

class SandboxOrderTests(InboxTests):
    def setUp(self):
        super().setUp()
        p=patch.dict(os.environ,{'VELTRIX_PAYMENT_SANDBOX_ENABLED':'1'})
        p.start()
        self.addCleanup(p.stop)
        self.order_id='12345678-1234-4234-8234-123456789abc'

    def api(self,aid='owner',payload=None):
        with patch.object(service,'auth',return_value=True),patch.object(service,'account_id',return_value=aid):
            client=service.app.test_client()
            path='/api/billing/sandbox/orders'
            return client.get(path) if payload is None else client.post(path,json=payload,headers={'X-Vorix-Request':'1'})

    def test_create_idempotent_no_entitlement(self):
        payload={'order_id':self.order_id,'confirm_test':True}
        with patch.object(service.requests,'post',side_effect=AssertionError('unexpected network')):
            first=self.api(payload=payload)
            second=self.api(payload=payload)
        self.assertEqual(first.status_code,200)
        self.assertEqual(first.json,second.json)
        self.assertFalse(first.json['payment_charged'])
        self.assertFalse(first.json['subscription_activated'])
        self.assertEqual(len(self.api().json['orders']),1)
        self.assertEqual(service.subscription_for('owner')['plan'],'free')

    def test_order_permissions_and_validation(self):
        payload={'order_id':self.order_id,'confirm_test':True}
        self.assertEqual(self.api('alpha',payload).status_code,403)
        self.assertEqual(self.api('alpha').status_code,403)
        self.assertEqual(self.api(payload=dict(payload,amount='0.01')).status_code,400)
        self.assertEqual(self.api(payload=dict(payload,confirm_test=False)).status_code,400)
        self.assertEqual(self.api(payload=dict(payload,order_id='bad')).status_code,400)
        with patch.dict(os.environ,{'VELTRIX_PAYMENT_SANDBOX_ENABLED':'0'}):
            self.assertEqual(self.api(payload=payload).status_code,403)
        self.assertEqual(self.api().json['orders'],[])

class SandboxCheckoutTests(SandboxOrderTests):
    def checkout(self,path='checkout',aid='owner'):
        with patch.object(service,'auth',return_value=True),patch.object(service,'account_id',return_value=aid):
            return service.app.test_client().post('/api/billing/sandbox/'+path,json={'order_id':self.order_id,'confirm_test':True},headers={'X-Vorix-Request':'1'})

    def test_create_and_verify_without_entitlement(self):
        self.api(payload={'order_id':self.order_id,'confirm_test':True})
        provider=Mock()
        provider.create.return_value={'id':'12345678-1234-4234-8234-123456789abc'}
        provider.verify.return_value=True
        with patch.object(service,'sandbox_provider',return_value=provider):
            self.assertEqual(self.checkout(aid='alpha').status_code,403)
            self.assertEqual(self.checkout().status_code,200)
            self.assertEqual(self.checkout().status_code,409)
            provider.create.assert_called_once()
            self.assertTrue(self.checkout('verify').json['verified'])
            self.assertTrue(self.checkout('verify').json['verified'])
        self.assertEqual(service.subscription_for('owner')['plan'],'free')

    def test_uncertain_never_retried(self):
        self.api(payload={'order_id':self.order_id,'confirm_test':True})
        provider=Mock()
        provider.create.side_effect=TimeoutError('test')
        with patch.object(service,'sandbox_provider',return_value=provider):
            self.assertEqual(self.checkout().status_code,502)
            self.assertEqual(self.checkout().status_code,409)
            provider.create.assert_called_once()

class SandboxUITests(SandboxCheckoutTests):
    def test_confirmation_link_and_status(self):
        self.api(payload={'order_id':self.order_id,'confirm_test':True})
        provider=Mock()
        url='https://yoomoney.ru/api-pages/v2/payment-confirm/epl?orderId=test'
        provider.create.return_value={'id':'12345678-1234-4234-8234-123456789abc','confirmation':{'type':'redirect','confirmation_url':url}}
        provider.verify.return_value=True
        with patch.object(service,'sandbox_provider',return_value=provider),patch.dict(os.environ,{'VELTRIX_YOOKASSA_TEST_ENABLED':'1'}):
            self.assertTrue(self.api().json['orders'][0]['can_checkout'])
            self.assertEqual(self.checkout().json['confirmation_url'],url)
            order=self.api().json['orders'][0]
            self.assertEqual(order['status'],'created')
            self.assertEqual(order['confirmation_url'],url)
            self.assertFalse(order['can_checkout'])
            self.assertTrue(order['can_verify'])
            self.assertTrue(self.checkout('verify').json['verified'])
            self.assertIsNone(self.api().json['orders'][0]['confirmation_url'])
            self.assertEqual(self.api().json['orders'][0]['status'],'verified_test')

    def test_untrusted_confirmation_rejected(self):
        for url in ('https://yoomoney.ru.example.com/api-pages/v2/payment-confirm/epl','https://yoomoney.ru@evil.invalid/api-pages/v2/payment-confirm/epl','http://yoomoney.ru/api-pages/v2/payment-confirm/epl','https://yoomoney.ru/other','javascript:alert(1)'):
            self.assertIsNone(service.sandbox_confirmation_url(url))

class WorkerHealthTests(InboxTests):
    def test_worker_health_freshness(self):
        self.assertEqual(service.vk_worker_health(100)['worker_state'],'not_started')
        service.vk_worker_heartbeat('running',100)
        self.assertTrue(service.vk_worker_health(190)['worker_recent'])
        self.assertFalse(service.vk_worker_health(191)['worker_recent'])
        service.vk_worker_heartbeat('stopped',192)
        service.vk_worker_heartbeat('running',191)
        self.assertFalse(service.vk_worker_health(193)['worker_recent'])
        self.assertEqual(service.vk_worker_health(193)['worker_state'],'stopped')

    def test_health_owner_only(self):
        client=service.app.test_client()
        self.assertEqual(client.get('/api/admin/vk/worker-health').status_code,401)
        with patch.object(service,'auth',return_value=True),patch.object(service,'account_id',return_value='alpha'):
            self.assertEqual(client.get('/api/admin/vk/worker-health').status_code,403)
        with patch.object(service,'auth',return_value=True),patch.object(service,'account_id',return_value='owner'):
            result=client.get('/api/admin/vk/worker-health')
            self.assertEqual(result.status_code,200)
            self.assertFalse(result.json['worker_recent'])
            self.assertFalse(result.json['queue_enabled'])

    def test_runner_reports_heartbeat(self):
        import vk_worker
        import threading
        heartbeat=Mock()
        with patch.object(vk_worker,'enabled',return_value=True),patch.object(service,'vk_vault'):
            self.assertEqual(vk_worker.run(threading.Event(),once=True,process=Mock(return_value='drafted'),heartbeat=heartbeat),'drafted')
        self.assertEqual([x.args[0] for x in heartbeat.call_args_list],['running','running','stopped'])

class ClosedBetaTests(unittest.TestCase):
    def test_exact_pairs_and_no_public_bypass(self):
        aid='a'*32
        with patch.dict(os.environ,{'VK_PUBLIC_COMMUNITY_ENROLLMENT':'1','VK_CLOSED_BETA_ENABLED':'0','VK_CLOSED_BETA_PAIRS':aid+':222'}):
            self.assertFalse(service.vk_enrollment_allowed(aid,'222'))
            self.assertTrue(service.vk_enrollment_allowed('owner','222'))
        with patch.dict(os.environ,{'VK_CLOSED_BETA_ENABLED':'1','VK_CLOSED_BETA_PAIRS':aid+':222'}):
            self.assertTrue(service.vk_enrollment_allowed(aid,'222'))
            self.assertFalse(service.vk_enrollment_allowed(aid,'333'))
            self.assertFalse(service.vk_enrollment_allowed('b'*32,'222'))

    def test_invalid_or_excess_pairs_fail_closed(self):
        aid='a'*32
        for raw in (aid+':222,invalid',','.join(aid+':'+str(i) for i in range(1,7)),''):
            with patch.dict(os.environ,{'VK_CLOSED_BETA_ENABLED':'1','VK_CLOSED_BETA_PAIRS':raw}):
                self.assertFalse(service.vk_enrollment_allowed(aid,'222'))

    def test_external_account_rejected_before_provider_request(self):
        aid='a'*32
        with patch.object(service,'auth',return_value=True),patch.object(service,'account_id',return_value=aid),patch.dict(os.environ,{'VK_PUBLIC_COMMUNITY_ENROLLMENT':'1','VK_CLOSED_BETA_ENABLED':'1','VK_CLOSED_BETA_PAIRS':aid+':222'}),patch.object(service,'vk_method') as vk:
            r=service.app.test_client().post('/api/vk/community/connect',json={'group_id':'333'},headers={'X-Vorix-Request':'1'})
            self.assertEqual(r.status_code,403)
            vk.assert_not_called()

if __name__ == '__main__':
    unittest.main()
