import unittest
from unittest.mock import patch
import migration_copy as copy

class MigrationGates(unittest.TestCase):
    def test_disabled_default(self):
        with patch.dict(copy.os.environ, {}, clear=True):
            self.assertEqual(copy.configured_copy(), 'disabled')

    def test_maintenance_required(self):
        with patch.dict(copy.os.environ, {'VELTRIX_MIGRATION_COPY':'1'}, clear=True):
            self.assertEqual(copy.configured_copy(), 'maintenance_required')

    def test_backup_required(self):
        with patch.dict(copy.os.environ, {'VELTRIX_MIGRATION_COPY':'1','VELTRIX_MAINTENANCE_MODE':'1'}, clear=True):
            self.assertEqual(copy.configured_copy(), 'verified_backup_required')

    def test_drained_required(self):
        with patch.dict(copy.os.environ, {'VELTRIX_MIGRATION_COPY':'1','VELTRIX_MAINTENANCE_MODE':'1','VELTRIX_MIGRATION_BACKUP_VERIFIED':'1'}, clear=True):
            self.assertEqual(copy.configured_copy(), 'drained_writers_required')

    def test_wrong_project(self):
        with self.assertRaisesRegex(copy.MigrationBlocked,'unexpected_project'):
            copy.validate_project('source','postgresql://postgres:fake@db.wrong.supabase.co:5432/postgres')

if __name__ == '__main__':
    unittest.main()
