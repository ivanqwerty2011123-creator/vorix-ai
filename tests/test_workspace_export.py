"""Test account-scoped export on disposable SQLite; never export production data."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import app as service

class WorkspaceExportTests(unittest.TestCase):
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
        for aid in (self.a,self.b):
            with service.app.test_request_context('/api/state'):
                with patch.object(service,'account',return_value=(aid,'test@example.invalid')):
                    snapshot=service.initial()
                    snapshot['workspace']['name']='Company '+aid
                    snapshot['workspace']['token']='test-only-excluded'
                    snapshot['leads']=[{'id':aid,'name':'Lead '+aid,'private_token':'test-only-excluded'}]
                    snapshot['messages']=[{'id':aid,'text':'Message '+aid,'request_id':'excluded-id','ai_error':'excluded-error'}]
                    snapshot['email']='excluded@example.invalid'
                    snapshot['subscription']={'plan':'pro'}
                    service.store(snapshot)

    def export(self,aid,payload=None):
        with patch.object(service,'account',return_value=(aid,'test@example.invalid') if aid else None):
            return self.client.post('/api/workspace/export',json=payload,headers=self.headers)

    def test_scoped_export_and_allowlist(self):
        r=self.export(self.a,{'confirmed':True,'account_id':self.b})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json['format'],'VELTRIX_WORKSPACE_EXPORT_V1')
        self.assertEqual(set(r.json['data']),{'workspace','leads','knowledge','messages','flows'})
        self.assertEqual(r.json['data']['leads'][0]['name'],'Lead '+self.a)
        self.assertNotIn(self.b,r.get_data(as_text=True))
        self.assertNotIn('test-only-excluded',r.get_data(as_text=True))
        self.assertNotIn('excluded-id',r.get_data(as_text=True))
        self.assertNotIn('excluded-error',r.get_data(as_text=True))
        self.assertNotIn('excluded@example.invalid',r.get_data(as_text=True))
        self.assertEqual(r.headers['Cache-Control'],'no-store')
        self.assertIn('attachment',r.headers['Content-Disposition'])
        self.assertEqual(self.export(self.b,{'confirmed':True}).json['data']['leads'][0]['name'],'Lead '+self.b)

    def test_confirmation_and_auth_required(self):
        self.assertEqual(self.export(None,{'confirmed':True}).status_code,401)
        for payload in ({},{'confirmed':'true'},{'confirmed':False},[]):
            self.assertEqual(self.export(self.a,payload).status_code,400)

    def test_export_rate_limit(self):
        with patch.object(service.time,'time',return_value=1800000010):
            for _ in range(10):
                self.assertEqual(self.export(self.a,{'confirmed':True}).status_code,200)
            self.assertEqual(self.export(self.a,{'confirmed':True}).status_code,429)
            self.assertEqual(self.export(self.b,{'confirmed':True}).status_code,200)
