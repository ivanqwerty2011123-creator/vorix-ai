"""Rehearse a full application-table logical backup on disposable CI databases.

Never accepts production credentials, never prints row contents or archives artifacts.
Same-version and cross-version rehearsals on disposable PostgreSQL 17 and 18.
A real managed-service transfer still requires a verified connection and maintenance window.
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
from migration_preflight import TABLES, COLUMNS, CONSTRAINTS, compare_rows
from migration_copy import copy_locked, MigrationBlocked

CI_DSN='postgresql://veltrix:ci-only@127.0.0.1:5432/veltrix_test'
CI_SOURCE_18='postgresql://veltrix:ci-only@127.0.0.1:5433/veltrix_test'

@unittest.skipUnless(os.getenv('VELTRIX_PG_E2E')=='1' and service.DATABASE_URL==CI_DSN,'requires disposable loopback CI database')
class BackupRehearsal(unittest.TestCase):
    def test_dump_and_restore(self):
        self.rehearse(CI_DSN,17,5432)

    @unittest.skipUnless(os.getenv('VELTRIX_PG_CROSS_VERSION')=='1','requires disposable PostgreSQL 18 service')
    def test_18_to_17(self):
        self.rehearse(CI_SOURCE_18,18,5433)

    def rehearse(self,source_admin,source_major,source_port):
        import psycopg
        from psycopg import sql
        from psycopg.conninfo import make_conninfo
        prefix='rehearsal_'+uuid.uuid4().hex
        src_name,dst_name=prefix+'_src',prefix+'_dst'
        # Create separate empty databases so all application tables use public.
        for admin_dsn,name,major in ((source_admin,src_name,source_major),(CI_DSN,dst_name,17)):
            with psycopg.connect(admin_dsn,autocommit=True) as admin:
                self.assertEqual(admin.info.server_version//10000,major)
                admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
                self.addCleanup(self.drop_database,admin_dsn,name)
        src=make_conninfo(source_admin,dbname=src_name)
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
            c.execute('INSERT INTO veltrix_limits VALUES (%s,%s)',('60:1:fixture:account',2))
            c.execute('INSERT INTO veltrix_sandbox_orders VALUES (%s,%s,%s,%s,%s,%s,%s)',('fixture-order',aid,'100.00','RUB','verified_test',1,2))
            c.execute('INSERT INTO veltrix_sandbox_payments VALUES (%s,%s,%s,%s)',('fixture-order','fixture-payment','verified_test',2))
            c.execute('INSERT INTO veltrix_sandbox_confirmation VALUES (%s,%s)',('fixture-order','https://example.invalid/fixture'))
            c.execute('INSERT INTO veltrix_subscription_audit VALUES (%s,%s,%s,%s,%s,%s,%s)',('fixture-audit',aid,'grant','free',0,9999999999,1))
            c.execute('INSERT INTO veltrix_vk_pilot_events VALUES (%s,%s)',('fixture-event',1))
            c.execute('INSERT INTO veltrix_vk_links VALUES (%s,%s,%s)',(aid,'456','123'))
            c.execute('INSERT INTO veltrix_worker_health VALUES (%s,%s,%s)',('fixture-worker',1,'running'))
            c.execute('INSERT INTO veltrix_vk_flows VALUES (%s,%s,%s,%s,%s,%s,%s)',('fixture-flow',aid,'fixture-verifier','123',2,'verified','456'))
            c.execute('INSERT INTO veltrix_sessions VALUES (%s,%s,%s,%s)',('fixture-sid-hash',aid,9999999999,''))
            c.execute('INSERT INTO veltrix_verified_emails VALUES (%s,%s,%s)',(aid,'fixture@example.invalid','2026-01-01'))
            c.execute('INSERT INTO veltrix_email_codes VALUES (%s,%s,%s,%s,%s,%s,%s)',('verify','fixture@example.invalid',aid,'fixture-nonce','fixture-digest',2,0))
            c.execute('INSERT INTO veltrix_oauth_identities VALUES (%s,%s,%s)',('fixture-provider','fixture-subject',aid))
            c.execute('INSERT INTO veltrix_yandex_flows VALUES (%s,%s)',('fixture-state',2))
            c.execute('INSERT INTO veltrix_recovery_codes VALUES (%s,%s)',(aid,'fixture-digest'))
        # Rehearse the alternative server-side copy with all 21 populated tables.
        stage_name=prefix+'_stage'
        with psycopg.connect(CI_DSN,autocommit=True) as admin:
            admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(stage_name)))
            self.addCleanup(self.drop_database,CI_DSN,stage_name)
            for role in ('anon','authenticated','service_role'):
                if not admin.execute('SELECT 1 FROM pg_roles WHERE rolname=%s',(role,)).fetchone():
                    admin.execute(sql.SQL('CREATE ROLE {} NOLOGIN').format(sql.Identifier(role)))
        stage=make_conninfo(CI_DSN,dbname=stage_name)
        with patch.object(service,'db',side_effect=lambda:psycopg.connect(stage)),patch.object(service,'schema_ready',False):
            service.schema()
        with psycopg.connect(stage) as b:
            for table in TABLES:
                name=sql.Identifier('public',table)
                b.execute(sql.SQL('ALTER TABLE {} ENABLE ROW LEVEL SECURITY').format(name))
                b.execute(sql.SQL('REVOKE ALL ON TABLE {} FROM PUBLIC, anon, authenticated, service_role').format(name))
        with psycopg.connect(src) as a, psycopg.connect(stage) as b:
            self.assertEqual(copy_locked(a,b),'copied_and_verified')
            self.assertEqual(copy_locked(a,b),'already_matches')
        with psycopg.connect(stage) as b:
            b.execute('UPDATE veltrix_limits SET n=n+1')
        with psycopg.connect(src) as a, psycopg.connect(stage) as b:
            with self.assertRaisesRegex(MigrationBlocked,'target_not_empty_or_changed'):
                copy_locked(a,b)
            self.assertEqual(compare_rows(a,b),'row_mismatch')
        with psycopg.connect(src) as a:
            a.execute('SELECT pg_advisory_lock(748123089)')
            try:
                with psycopg.connect(src) as other, psycopg.connect(stage) as b:
                    with self.assertRaisesRegex(MigrationBlocked,'source_worker_active'):
                        copy_locked(other,b)
            finally:
                a.execute('SELECT pg_advisory_unlock(748123089)')
        env=dict(os.environ,PGHOST='127.0.0.1',PGPORT='5432',PGUSER='veltrix',PGPASSWORD='ci-only',PGSSLMODE='disable')
        dump_env=dict(env,PGPORT=str(source_port))
        # Existing destination schema is intentional, so restore data only.
        # FK-related data is copied in archive dependency order.
        with tempfile.TemporaryDirectory() as tmp:
            archive=Path(tmp)/'fixture.dump'
            args=['pg_dump','--dbname',src_name,'--format=custom','--data-only','--no-owner','--no-privileges','--file',str(archive)]
            for table in TABLES:args.extend(['--table','public.'+table])
            subprocess.run(args,env=dump_env,check=True,timeout=60,capture_output=True)
            self.assertGreater(archive.stat().st_size,0)
            subprocess.run(['pg_restore','--dbname',dst_name,'--data-only','--single-transaction','--exit-on-error','--no-owner','--no-privileges',str(archive)],env=env,check=True,timeout=60,capture_output=True)
        with psycopg.connect(src) as a,psycopg.connect(dst) as b:
            self.assertEqual(compare_rows(a,b),'rows_match')
            self.assertEqual(a.execute(COLUMNS).fetchall(),b.execute(COLUMNS).fetchall())
            self.assertEqual(a.execute(CONSTRAINTS).fetchall(),b.execute(CONSTRAINTS).fetchall())
            for table in TABLES:
                query=sql.SQL('SELECT * FROM public.{} ORDER BY 1,2').format(sql.Identifier(table))
                expected=a.execute(query).fetchall()
                self.assertGreater(len(expected),0,table)
                self.assertEqual(expected,b.execute(query).fetchall(),table)
            restored=b.execute('SELECT payload FROM veltrix_vk_inbox WHERE event_key=%s',('fixture',)).fetchone()[0]
            self.assertEqual(vault.decrypt(restored.encode()),b'synthetic queued message')
            self.assertEqual(json.loads(b.execute('SELECT data FROM veltrix_workspaces WHERE account_id=%s',(aid,)).fetchone()[0]),synthetic_state)

        # Prove one changed value is detected even if all row counts match.
        with psycopg.connect(dst) as b:
            b.execute('UPDATE veltrix_limits SET n=n+1')
        with psycopg.connect(src) as a,psycopg.connect(dst) as b:
            self.assertEqual(compare_rows(a,b),'row_mismatch')

    def drop_database(self,admin_dsn,name):
        import psycopg
        from psycopg import sql
        with psycopg.connect(admin_dsn,autocommit=True) as admin:
            admin.execute(sql.SQL('DROP DATABASE IF EXISTS {} WITH (FORCE)').format(sql.Identifier(name)))
