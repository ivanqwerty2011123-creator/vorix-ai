"""CRM validation and tenant isolation against disposable SQLite."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import app as service

class CrmTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ctx=patch.multiple(service, DB=str(Path(tmp.name)/'test.sqlite3'),
                           DATABASE_URL='', schema_ready=False, LOCAL_TEST=True)
        ctx.start()
        self.addCleanup(ctx.stop)
        self.client=service.app.test_client()
        self.a='a'*32
        self.b='b'*32
        self.headers={'X-Vorix-Request':'1'}

    def req(self, method, path, body=None, aid=None):
        with patch.object(service,'account',return_value=(aid or self.a,'test@example.invalid')):
            return self.client.open(path,method=method,json=body,headers=self.headers)

    def state(self, aid=None):
        with service.app.test_request_context('/api/state'):
            with patch.object(service,'account',return_value=(aid or self.a,'test@example.invalid')):
                return service.load()

    def test_create_and_isolate(self):
        self.assertEqual(self.req('POST','/api/leads',{'name':' Client ','value':12.345}).status_code,200)
        row=self.state()['leads'][0]
        self.assertEqual(row['name'],'Client')
        self.assertEqual(row['value'],12.35)
        self.assertEqual(self.state(self.b)['leads'],[])
        self.assertEqual(self.req('PATCH','/api/leads/'+row['id'],{'name':'Other'},self.b).status_code,404)
        self.assertEqual(self.req('DELETE','/api/leads/'+row['id'],aid=self.b).status_code,404)
        self.assertEqual(self.state()['leads'][0],row)

    def test_invalid_lead_does_not_change_data(self):
        self.assertEqual(self.req('POST','/api/leads',{'name':'Client','value':20}).status_code,200)
        row=self.state()['leads'][0]
        for invalid in ({'name':'  '},{'name':[]},{'status':'bogus'},{'value':'NaN'},
                        {'value':'Infinity'},{'value':-1},{'value':100000001},{'value':True}):
            self.assertEqual(self.req('PATCH','/api/leads/'+row['id'],invalid).status_code,400,invalid)
            self.assertEqual(self.state()['leads'][0],row)
        self.assertEqual(self.req('POST','/api/leads',[]).status_code,400)

    def test_knowledge_requires_content(self):
        self.assertEqual(self.req('POST','/api/knowledge',{'question':'Q','answer':' '}).status_code,400)
        self.assertEqual(self.state()['knowledge'],[])
        self.assertEqual(self.req('POST','/api/knowledge',{'question':'Q','answer':'A'}).status_code,200)
        self.assertEqual(self.state()['knowledge'][0]['answer'],'A')
        self.assertEqual(self.state(self.b)['knowledge'],[])

    def test_unauthenticated_write_denied(self):
        with patch.object(service,'account',return_value=None):
            r=self.client.post('/api/leads',json={'name':'x'},headers=self.headers)
        self.assertEqual(r.status_code,401)
