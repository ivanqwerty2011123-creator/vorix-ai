"""Offline contract tests for the single-community webhook; no live VK requests."""
import time
import unittest
from unittest.mock import patch, Mock
import app as service

class VkWebhookTest(unittest.TestCase):
    def setUp(self):
        self.client=service.app.test_client()
        self.conf=patch.object(service,'vk_reply_config',return_value=('123','fake-test-token','test-secret-for-webhook-only','confirm'))
        self.ready=patch.object(service,'vk_reply_configured',return_value=True)
        self.enabled=patch.object(service,'vk_reply_enabled',return_value=True)
        self.budget=patch.object(service,'budget',return_value=True)
        self.send=patch.object(service.requests,'post')
        for p in (self.conf,self.ready,self.enabled,self.budget,self.send):
            p.start(); self.addCleanup(p.stop)
        self.post=self.send.target.post
        self.post.return_value=Mock()
        self.post.return_value.json.return_value={'response':42}

    def event(self,**changes):
        e={'group_id':123,'secret':'test-secret-for-webhook-only','type':'message_new',
           'object':{'message':{'peer_id':99,'from_id':99,'out':0,
                                'conversation_message_id':1,'date':int(time.time()),'text':'Привет'}}}
        e.update(changes)
        return self.client.post('/webhooks/vk',json=e)

    def test_confirmation(self):
        self.assertEqual(self.event(type='confirmation').data,b'confirm')
        self.post.assert_not_called()

    def test_wrong_secret(self):
        self.assertEqual(self.event(secret='wrong').status_code,403)
        self.post.assert_not_called()

    def test_wrong_group(self):
        self.assertEqual(self.event(group_id=456).status_code,403)
        self.post.assert_not_called()

    def test_incoming_reply(self):
        self.assertEqual(self.event().data,b'ok')
        self.post.assert_called_once()
        self.assertEqual(self.post.call_args.kwargs['data']['peer_id'],99)
        self.assertGreater(self.post.call_args.kwargs['data']['random_id'],0)

    def test_disabled(self):
        with patch.object(service,'vk_reply_enabled',return_value=False):
            self.assertEqual(self.event().data,b'ok')
        self.post.assert_not_called()

    def test_quota(self):
        with patch.object(service,'budget',return_value=False):
            self.assertEqual(self.event().data,b'ok')
        self.post.assert_not_called()

    def test_ignore_other_event(self):
        self.assertEqual(self.event(type='message_reply').data,b'ok')
        self.post.assert_not_called()

if __name__=='__main__':
    unittest.main()
