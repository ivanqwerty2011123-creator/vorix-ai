"""Rehearse a full application-table logical backup on disposable CI databases.

Never accepts production credentials, never prints row contents or archives artifacts.
Same-server-major rehearsal on PostgreSQL 17 with the CI client; a real 18-to-17 migration needs separate validation.
"""
import json
import os
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
from cryptography.fernet import Fernet
import app as service
from migration_preflight import TABLES, COLUMNS, CONSTRAINTS

CI_DSN='postgresql://veltrix:ci-only@127.0.0.1:5432/veltrix_test'

@unittest.skipUnless(os.getenv('VELTRIX_PG_E2E')=='1' and service.DATABASE_URL==CI_DSN,'requires disposable loopback CI database')
class BackupRehearsal(unittest.TestCase):
    def test_dump_and_restore(self):
        import psycopg
        from psycopg import sql
        from psycopg.conninfo import make_conninfo
        prefix='rehearsal_'+uuid.uuid4().hex
        src_name,dst_name=prefix+'_src',prefix+'_dst'
        # Create separate empty databases so all application tables use public.
        with psycopg.connect(CI_DSN,autocommit=True) as admin:
            for name in (src_name,dst_name):
                admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
                self.addCleanup(self.drop_database,name)
        src=make_conninfo(CI_DSN,dbname=src_name)
        dst=make_conninfo(CI_DSN,dbname=dst_name)
        for dsn in (src,dst):
            with patch.object(service,'db',side_effect=lambda d=dsn:psycopg.connect(d)),patch.object(service,'schema_ready',False):
                service.schema()
        key=Fernet.generate_key()
        vault=Fernet(key)
        aid='a'*32
        synthetic_state=service.initial()
        synthetic_state['workspace']['name']='Synthetic company'
        synthetic_state['leads']=[{'id':'fixture','name':'Тестовый клиент','value':42}]
        payload=vault.encrypt(b'synthetic queued message').decode()
        with psycopg.connect(src) as c:
            c.execute('INSERT INTO veltrix_users VALUES (%s,%s,%s,%s)',(aid,'fixture@example.invalid','synthetic-hash','2026-01-01'))
            c.execute('INSERT INTO veltrix_workspaces VALUES (%s,%s)',(aid,json.dumps(synthetic_state,ensure_ascii=False)))
            c.execute('INSERT INTO veltrix_vk_communities VALUES (%s,%s,%s,%s,%s)',('123',aid,vault.encrypt(b'fixture-no-real-token').decode(),1,1))
            c.execute('INSERT INTO veltrix_vk_inbox VALUES (%s,%s,%s,%s,%s)',('fixture','123',aid,payload,1))
            c.execute('INSERT INTO veltrix_vk_drafts VALUES (%s,%s,%s,%s,%s,%s,%s)',('fixture','ready','',0,1,vault.encrypt(b'synthetic reply').decode(),1))
            c.execute('INSERT INTO veltrix_subscriptions VALUES (%s,%s,%s,%s)',(aid,'pro',9999999999,1))
        env=dict(os.environ,PGHOST='127.0.0.1',PGPORT='5432',PGUSER='veltrix',PGPASSWORD='ci-only',PGSSLMODE='disable')
        # Existing destination schema is intentional, so restore data only.
        # FK-related data is copied in archive dependency order.
        with tempfile.TemporaryDirectory() as tmp:
            archive=Path(tmp)/'fixture.dump'
            args=['pg_dump','--dbname',src_name,'--format=custom','--data-only','--no-owner','--no-privileges','--file',str(archive)]
            for table in TABLES:args.extend(['--table','public.'+table])
            subprocess.run(args,env=env,check=True,timeout=60,capture_output=True)
            self.assertGreater(archive.stat().st_size,0)
            subprocess.run(['pg_restore','--dbname',dst_name,'--data-only','--single-transaction','--exit-on-error','--no-owner','--no-privileges',str(archive)],env=env,check=True,timeout=60,capture_output=True)
        with psycopg.connect(src) as a,psycopg.connect(dst) as b:
            self.assertEqual(a.execute(COLUMNS).fetchall(),b.execute(COLUMNS).fetchall())
            self.assertEqual(a.execute(CONSTRAINTS).fetchall(),b.execute(CONSTRAINTS).fetchall())
            for table in TABLES:
                query=sql.SQL('SELECT * FROM public.{} ORDER BY 1,2').format(sql.Identifier(table))
                self.assertEqual(a.execute(query).fetchall(),b.execute(query).fetchall(),table)
            restored=b.execute('SELECT payload FROM veltrix_vk_inbox WHERE event_key=%s',('fixture',)).fetchone()[0]
            self.assertEqual(vault.decrypt(restored.encode()),b'synthetic queued message')
            self.assertEqual(json.loads(b.execute('SELECT data FROM veltrix_workspaces WHERE account_id=%s',(aid,)).fetchone()[0]),synthetic_state)

    def drop_database(self,name):
        import psycopg
        from psycopg import sql
        with psycopg.connect(CI_DSN,autocommit=True) as admin:
            admin.execute(sql.SQL('DROP DATABASE IF EXISTS {} WITH (FORCE)').format(sql.Identifier(name)))
