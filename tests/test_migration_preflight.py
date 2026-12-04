"""Offline preflight validation; no network calls."""
import unittest
from unittest.mock import Mock,patch
import migration_preflight as m

class MigrationPreflightTests(unittest.TestCase):
    def test_allowed_target(self):
        m.validate_target('postgresql://test:fake@aws-0-eu-central-1.pooler.supabase.com:5432/postgres','source')

    def test_refuse_unsafe_target(self):
        for dsn in ('','source','postgresql://test:fake@evil.example:5432/postgres',
                    'postgresql://test:fake@aws-0-eu-central-1.pooler.supabase.com:6543/postgres',
                    'postgresql://test:fake@db.example.supabase.co:5432/postgres?sslmode=disable',
                    'postgresql://test:fake@db.example.supabase.co:5432/postgres?host=evil.example'):
            with self.assertRaises(ValueError):
                m.validate_target(dsn,'source')

    def test_disabled_default(self):
        with patch.dict('os.environ',{'VELTRIX_TARGET_DATABASE_URL':''}):
            self.assertEqual(m.configured_check(),'not_configured')

    def test_failure_does_not_expose_secret(self):
        with patch.dict('os.environ',{'VELTRIX_TARGET_DATABASE_URL':'private-dsn'}),patch.object(m,'check',side_effect=RuntimeError('sensitive')):
            self.assertEqual(m.configured_check(),'connection_or_validation_failed')
