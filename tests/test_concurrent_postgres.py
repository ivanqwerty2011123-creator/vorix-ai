"""Bounded concurrency checks with real sessions on isolated CI PostgreSQL."""
import json
import os
import threading
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import app as service

@unittest.skipUnless(os.getenv('VELTRIX_PG_E2E')=='1' and service.DATABASE_URL=='postgresql://veltrix:ci-only@127.0.0.1:5432/veltrix_test','requires isolated CI PostgreSQL')
class ConcurrentCRM(unittest.TestCase):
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
        for p in (patch.object(service,'db',side_effect=lambda:psycopg.connect(dsn,options='-c search_path='+schema)),
                  patch.object(service,'schema_ready',False),
                  patch.dict(os.environ,{'OWNER_EMAIL':'owner@example.invalid','OWNER_PASSWORD':'test-only-owner-password','SESSION_SECRET':'ci-only-session-secret-not-for-production','GEMINI_API_KEY':''}),
                  patch.object(service.requests,'post',side_effect=AssertionError('unexpected network request'))):
            p.start();self.addCleanup(p.stop)
        service.schema()
        self.accounts=['a'*32,'b'*32,'c'*32,'d'*32]
        self.clients={}
        with service.tx() as c:
            for i,aid in enumerate(self.accounts):
                email='test'+str(i)+'@example.invalid'
                service.sql(c,'INSERT INTO veltrix_users(id,email,password_hash,created_at) VALUES (?,?,?,?)',(aid,email,'unused-test-hash',service.now()))
                service.sql(c,'INSERT INTO veltrix_workspaces(account_id,data) VALUES (?,?)',(aid,json.dumps(service.initial())))
                # Each client gets a genuine server-side session, not a mocked identity.
                self.clients[aid]=[service.sign_in(c,aid,email) for _ in range(4)]

    def client(self,aid,index):
        c=service.app.test_client()
        with c.session_transaction() as session:
            session['sid']=self.clients[aid][index]
        return c

    def test_parallel_workspace_writes(self):
        jobs=[(aid,i) for aid in self.accounts for i in range(4)]
        barrier=threading.Barrier(8,timeout=15)
        def run(job):
            aid,index=job
            client=self.client(aid,index)
            barrier.wait()
            for n in range(3):
                r=client.post('/api/leads',json={'name':f'{aid}:{index}:{n}','value':n},headers={'X-Vorix-Request':'1','Sec-Fetch-Site':'same-origin'})
                self.assertEqual(r.status_code,200)
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(run,jobs))
        for aid in self.accounts:
            client=self.client(aid,0)
            r=client.get('/api/state')
            self.assertEqual(r.status_code,200)
            leads=r.json['leads']
            self.assertEqual(len(leads),12)
            self.assertEqual({x['name'] for x in leads},{f'{aid}:{i}:{n}' for i in range(4) for n in range(3)})
        foreign=self.client(self.accounts[1],0).get('/api/state').json['leads'][0]['id']
        r=self.client(self.accounts[0],0).delete('/api/leads/'+foreign,headers={'X-Vorix-Request':'1'})
        self.assertEqual(r.status_code,404)

    def test_parallel_rate_limit_atomic(self):
        with patch.object(service.time,'time',return_value=1800000010):
            with ThreadPoolExecutor(max_workers=8) as pool:
                results=list(pool.map(lambda _:service.budget('ci_concurrent','fixture',60,8),range(32)))
        self.assertEqual(sum(results),8)

    def test_logout_revokes_only_current_session(self):
        aid=self.accounts[0]
        a=self.client(aid,0);b=self.client(aid,1)
        self.assertEqual(a.post('/api/logout',json={},headers={'X-Vorix-Request':'1'}).status_code,200)
        # Reconstruct the original cookie state to verify database revocation.
        self.assertEqual(self.client(aid,0).get('/api/state').status_code,401)
        self.assertEqual(b.get('/api/state').status_code,200)
        self.assertEqual(self.client(self.accounts[1],0).get('/api/state').status_code,200)
