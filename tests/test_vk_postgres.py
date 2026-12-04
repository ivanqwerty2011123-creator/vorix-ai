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
                    'VK_PUBLIC_COMMUNITY_ENROLLMENT':'1','VK_MULTI_QUEUE_ENABLED':'1','VK_MULTI_DRAFTS_ENABLED':'1',
                    'VK_MULTI_DELIVERY_ENABLED':'1','VK_MULTI_PRIVATE_VAULT_READY':'1','VK_MULTI_DELIVERY_TEST_GROUP':'222',
                    'GEMINI_API_KEY':''}),
                  patch.object(service.requests,'post',side_effect=AssertionError('unexpected network request'))):
            p.start()
            self.addCleanup(p.stop)
        service.schema()
        with service.tx() as c:
            for aid,group in [('owner','222'),('beta','333')]:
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
            for aid,group in [('owner','222'),('beta','333')]:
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
        b=self.api('beta','drafts?group_id=333').json['drafts'][0]
        self.assertEqual(a['answer'],'VELTRIX: Hello owner')
        self.assertEqual(b['answer'],'VELTRIX: Hello beta')
        self.assertEqual(self.api('beta','drafts?group_id=222').status_code,404)
        decision={'group_id':'222','event_key':a['event_key'],'action':'approve'}
        self.assertEqual(self.api('beta','drafts/decision',decision).status_code,409)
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
