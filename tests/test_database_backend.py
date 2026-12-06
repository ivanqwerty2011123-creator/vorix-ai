import unittest
from database_backend import select_database
from migration_preflight import SUPABASE_CA

class DatabaseBackendTests(unittest.TestCase):
    def setUp(self):
        self.env = {
            'DATABASE_URL':'postgresql://test:fake@source/test',
            'VELTRIX_TARGET_DATABASE_URL':'postgresql://postgres:fake@db.aacluhobyrelcrnvostp.supabase.co:5432/postgres',
        }

    def test_default_and_local(self):
        self.assertEqual(select_database({}), ('', {}))
        self.assertEqual(select_database(self.env), (self.env['DATABASE_URL'], {}))

    def test_verified_target(self):
        env = dict(self.env, VELTRIX_DATABASE_BACKEND='supabase', VELTRIX_MIGRATION_CUTOVER_VERIFIED='1')
        self.assertEqual(select_database(env), (env['VELTRIX_TARGET_DATABASE_URL'], {'sslmode':'verify-full', 'sslrootcert':SUPABASE_CA}))

    def test_retired_source_optional_only_after_verified_cutover(self):
        env = dict(self.env, DATABASE_URL='', VELTRIX_DATABASE_BACKEND='supabase',
                   VELTRIX_MIGRATION_CUTOVER_VERIFIED='1', VELTRIX_LEGACY_SOURCE_RETIRED='1')
        self.assertEqual(select_database(env), (env['VELTRIX_TARGET_DATABASE_URL'], {'sslmode':'verify-full', 'sslrootcert':SUPABASE_CA}))
        for overrides in (
            {'VELTRIX_LEGACY_SOURCE_RETIRED':'0'},
            {'VELTRIX_DATABASE_BACKEND':'render'},
            {'VELTRIX_DATABASE_BACKEND':''},
            {'VELTRIX_MIGRATION_COPY':'1'},
            {'VELTRIX_MIGRATION_CUTOVER_VERIFIED':'0'},
            {'VELTRIX_TARGET_DATABASE_URL':'postgresql://postgres:fake@db.other.supabase.co:5432/postgres'},
            {'VELTRIX_TARGET_DATABASE_URL':'postgresql://postgres:fake@db.aacluhobyrelcrnvostp.supabase.co:6543/postgres'},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(RuntimeError):
                select_database(dict(env, **overrides))

    def test_gates(self):
        for overrides in (
            {'VELTRIX_DATABASE_BACKEND':'unknown'},
            {'VELTRIX_DATABASE_BACKEND':'supabase'},
            {'VELTRIX_DATABASE_BACKEND':'supabase','VELTRIX_MIGRATION_CUTOVER_VERIFIED':'1','VELTRIX_MIGRATION_COPY':'1'},
            {'VELTRIX_DATABASE_BACKEND':'supabase','VELTRIX_MIGRATION_CUTOVER_VERIFIED':'1','VELTRIX_TARGET_DATABASE_URL':''},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(RuntimeError):
                select_database(dict(self.env, **overrides))

if __name__ == '__main__':
    unittest.main()
