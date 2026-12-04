"""Maintenance must block all app API traffic before auth and suppress startup writes."""
import os
import importlib.util
import pathlib
import unittest
from unittest.mock import patch, Mock
import app as service
import vk_worker

spec=importlib.util.spec_from_file_location('veltrix_gunicorn_test',pathlib.Path(service.__file__).with_name('gunicorn.conf.py'))
gunicorn=importlib.util.module_from_spec(spec)
spec.loader.exec_module(gunicorn)

class MaintenanceTests(unittest.TestCase):
    def test_api_routes_are_unavailable_before_auth(self):
        client=service.app.test_client()
        with patch.dict(os.environ,{'VELTRIX_MAINTENANCE_MODE':'1'}),patch.object(service,'account') as account,patch.object(service,'db') as db:
            for rule in service.app.url_map.iter_rules():
                if not rule.rule.startswith('/api/') or rule.rule=='/api/health':
                    continue
                path=rule.rule
                for arg in rule.arguments:
                    import re
                    path=re.sub(r'<(?:[^:>]+:)?'+arg+r'>','123',path)
                for method in rule.methods-{'HEAD','OPTIONS'}:
                    r=client.open(path,method=method,headers={'X-Veltrix-Language':'en'})
                    self.assertEqual(r.status_code,503,(method,path))
                    self.assertEqual(r.headers['Retry-After'],'300')
                    self.assertEqual(r.headers['Cache-Control'],'no-store')
                    self.assertEqual(r.json['error'],'The service is temporarily under maintenance. Please try again later.')
            self.assertEqual(client.get('/api/health').json,{'ok':True,'maintenance':True})
            self.assertEqual(client.get('/').status_code,200)
            account.assert_not_called()
            db.assert_not_called()

    def test_normal_health_unchanged(self):
        with patch.dict(os.environ,{'VELTRIX_MAINTENANCE_MODE':'0'}):
            self.assertEqual(service.app.test_client().get('/api/health').json,{'ok':True})

    def test_startup_skips_schema_smoke_and_worker(self):
        with patch.dict(os.environ,{'VELTRIX_MAINTENANCE_MODE':'1','VELTRIX_TARGET_DATABASE_URL':'','VK_MULTI_SMOKE_ID':'fixture'}),patch.object(service,'schema') as schema,patch.object(service,'vk_smoke_seed') as seed,patch.object(gunicorn,'start_embedded_worker') as start:
            gunicorn.post_worker_init(Mock())
            schema.assert_not_called()
            seed.assert_not_called()
            start.assert_not_called()
            self.assertFalse(vk_worker.enabled())

    def test_maintenance_allows_only_read_only_preflight_on_startup(self):
        with patch.dict(os.environ,{'VELTRIX_MAINTENANCE_MODE':'1','VELTRIX_TARGET_DATABASE_URL':'fixture'}),patch('migration_preflight.configured_check',return_value='ready') as probe,patch.object(service,'schema') as schema,patch.object(gunicorn,'start_embedded_worker') as start:
            gunicorn.post_worker_init(Mock())
            probe.assert_called_once_with()
            schema.assert_not_called()
            start.assert_not_called()
