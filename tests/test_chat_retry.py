"""Offline retry deduplication for internal chat and CRM lead creation."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import app as service

class ChatRetryTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ctx=patch.multiple(service, DB=str(Path(tmp.name)/'test.sqlite3'),
                           DATABASE_URL='', schema_ready=False, LOCAL_TEST=True)
        ctx.start()
        self.addCleanup(ctx.stop)
        self.client=service.app.test_client()
        self.headers={'X-Vorix-Request':'1'}
        self.a='a'*32
        self.b='b'*32
        self.key='c'*32
        self.configure(self.a)
        self.configure(self.b)

    def configure(self,aid):
        with service.app.test_request_context('/api/state'):
            with patch.object(service,'account',return_value=(aid,'test@example.invalid')):
                state=service.load()
                for flow in state['flows']:
                    flow['enabled']=flow['key']=='lead'
                service.store(state)

    def send(self,message,key,aid=None):
        with patch.object(service,'account',return_value=(aid or self.a,'test@example.invalid')):
            return self.client.post('/api/chat',json={'message':message,'request_id':key},headers=self.headers)

    def state(self,aid=None):
        with service.app.test_request_context('/api/state'):
            with patch.object(service,'account',return_value=(aid or self.a,'test@example.invalid')):
                return service.load()

    def test_replay_does_not_duplicate_lead_or_messages(self):
        with patch.object(service,'budget',return_value=True) as budget:
            first=self.send('Hello',self.key)
            second=self.send('Hello',self.key)
            self.assertEqual(first.status_code,200)
            self.assertEqual(second.status_code,200)
            self.assertTrue(second.json['replayed'])
            self.assertEqual(first.json['reply'],second.json['reply'])
            self.assertEqual(budget.call_count,1)
        self.assertEqual(len(self.state()['leads']),1)
        self.assertEqual(len(self.state()['messages']),2)

    def test_same_key_different_text_conflicts(self):
        self.assertEqual(self.send('One',self.key).status_code,200)
        self.assertEqual(self.send('Two',self.key).status_code,409)
        self.assertEqual(len(self.state()['leads']),1)

    def test_key_is_scoped_to_workspace(self):
        self.assertEqual(self.send('One',self.key).status_code,200)
        result=self.send('Two',self.key,self.b)
        self.assertEqual(result.status_code,200)
        self.assertFalse(result.json.get('replayed',False))
        self.assertEqual(self.state(self.b)['leads'][0]['note'],'Two')
        self.assertEqual(self.state()['leads'][0]['note'],'One')

    def test_new_key_is_new_request(self):
        self.assertEqual(self.send('Same',self.key).status_code,200)
        self.assertEqual(self.send('Same','d'*32).status_code,200)
        self.assertEqual(len(self.state()['leads']),2)

    def test_invalid_key_rejected(self):
        self.assertEqual(self.send('One','invalid').status_code,400)
        self.assertEqual(self.state()['messages'],[])
