"""Gunicorn startup migration hook regression tests."""
import runpy
import unittest
from unittest.mock import Mock,patch
from contextlib import contextmanager
import app as service

class StartupMigrationTests(unittest.TestCase):
    def setUp(self):
        self.hook=runpy.run_path('gunicorn.conf.py')['post_worker_init']
        self.worker=Mock()

    def test_initializes_and_checks_schema(self):
        @contextmanager
        def tx():
            yield object()
        with patch.object(service,'DATABASE_URL','test-only'),patch.object(service,'schema') as schema,patch.object(service,'tx',tx),patch.object(service,'sql') as sql:
            self.hook(self.worker)
            schema.assert_called_once()
            self.assertEqual(sql.call_count,5)
            self.worker.log.info.assert_called_once()

    def test_migration_failure_blocks_worker(self):
        with patch.object(service,'DATABASE_URL','test-only'),patch.object(service,'schema',side_effect=RuntimeError('sensitive database detail')):
            with self.assertRaisesRegex(RuntimeError,'Veltrix database not ready'):
                self.hook(self.worker)
            self.worker.log.error.assert_called_once_with('Veltrix: PostgreSQL schema initialization failed')

    def test_local_mode_unchanged(self):
        with patch.object(service,'DATABASE_URL',''),patch.object(service,'schema') as schema:
            self.hook(self.worker)
            schema.assert_not_called()

    def test_embedded_worker_is_opt_in(self):
        module=runpy.run_path('gunicorn.conf.py')
        with patch.dict('os.environ',{'VK_MULTI_EMBEDDED_WORKER_ENABLED':'0'}),patch('threading.Thread') as thread:
            module['start_embedded_worker'](self.worker)
            thread.assert_not_called()

    def test_embedded_worker_requires_safety_gates(self):
        module=runpy.run_path('gunicorn.conf.py')
        with patch.dict('os.environ',{'VK_MULTI_EMBEDDED_WORKER_ENABLED':'1'}),patch('vk_worker.enabled',return_value=False),patch('threading.Thread') as thread:
            module['start_embedded_worker'](self.worker)
            thread.assert_not_called()

    def test_embedded_worker_starts_and_stops_when_enabled(self):
        module=runpy.run_path('gunicorn.conf.py')
        with patch.dict('os.environ',{'VK_MULTI_EMBEDDED_WORKER_ENABLED':'1'}),patch('vk_worker.enabled',return_value=True),patch('threading.Thread') as thread:
            module['start_embedded_worker'](self.worker)
            thread.return_value.start.assert_called_once()
            self.assertFalse(self.worker.veltrix_draft_stop.is_set())
            module['worker_exit'](Mock(),self.worker)
            self.assertTrue(self.worker.veltrix_draft_stop.is_set())
            thread.return_value.join.assert_called_once_with(timeout=3)
