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

    def test_connection_errors_are_redacted(self):
        for message,category in [('certificate verify failed secret','tls'),
                                 ('password authentication failed secret','auth'),
                                 ('could not translate host secret','dns'),
                                 ('connection timed out secret','network'),
                                 ('unknown private details','other')]:
            connector=Mock(side_effect=RuntimeError(message))
            with self.assertRaises(m.ProbeFailure) as error:
                m.open_probe(connector,'target','private-dsn')
            self.assertEqual(str(error.exception),'target_connect_'+category)

    def test_arbitrary_probe_failure_not_logged(self):
        with patch.dict('os.environ',{'VELTRIX_TARGET_DATABASE_URL':'private-dsn'}),patch.object(m,'check',side_effect=m.ProbeFailure('secret')):
            self.assertEqual(m.configured_check(),'connection_or_validation_failed')

    def test_compare_requires_maintenance(self):
        with patch.dict('os.environ',{'VELTRIX_TARGET_DATABASE_URL':'fixture','VELTRIX_MIGRATION_COMPARE':'1','VELTRIX_MAINTENANCE_MODE':'0'}),patch.object(m,'check') as check:
            self.assertEqual(m.configured_check(),'maintenance_required')
            check.assert_not_called()

    def test_compare_passes_explicit_flag(self):
        with patch.dict('os.environ',{'VELTRIX_TARGET_DATABASE_URL':'fixture','DATABASE_URL':'source','VELTRIX_MIGRATION_COMPARE':'1','VELTRIX_MAINTENANCE_MODE':'1'}),patch.object(m,'check',return_value='rows_match') as check:
            self.assertEqual(m.configured_check(),'rows_match')
            check.assert_called_once_with('source','fixture',compare=True)

    def test_dashboard_ca_matches_uploaded_certificate(self):
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes
        cert=x509.load_pem_x509_certificate(m.SUPABASE_CA_FILE.read_bytes())
        self.assertEqual(cert.fingerprint(hashes.SHA256()).hex(),'807025ad50d4ed219d2c9c7d299c004f824eb00cf7f65afef607d07b72e6cafa')
        self.assertTrue(cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca)
        self.assertEqual(m.target_tls_options()['sslmode'],'verify-full')
        self.assertEqual(m.target_tls_options()['sslrootcert'],str(m.SUPABASE_CA_FILE))

    def test_missing_ca_fails_closed(self):
        with patch.object(m,'SUPABASE_CA_FILE') as ca:
            ca.is_file.return_value=False
            with self.assertRaises(m.ProbeFailure) as error:
                m.target_tls_options()
            self.assertEqual(str(error.exception),'target_connect_tls')
