from __future__ import annotations

from pathlib import Path

import yaml

import trustgrid.tg_config as cfg


def test_save_config_yaml_skips_secret_values_by_default(tmp_path, monkeypatch):
    repo_root = tmp_path / 'repo'
    repo_root.mkdir()
    (repo_root / 'config.yaml').write_text('databricks: {}\nai: {}\njira: {}\nconfluence: {}\ntrustgrid: {}\n')
    fake_module = repo_root / 'trustgrid' / 'tg_config.py'
    fake_module.parent.mkdir()
    fake_module.write_text('# placeholder')

    monkeypatch.setattr(cfg, '__file__', str(fake_module))
    monkeypatch.setattr(cfg, 'PERSIST_SECRET_UPDATES', False)

    ok = cfg.save_config_yaml({
        'host': 'workspace.cloud.databricks.com',
        'token': 'should-not-persist',
        'openai_api_key': 'should-not-persist',
        'warehouse_id': 'abc123',
    })
    assert ok is True

    saved = yaml.safe_load((repo_root / 'config.yaml').read_text())
    assert saved['databricks']['host'] == 'workspace.cloud.databricks.com'
    assert saved['databricks']['warehouse_id'] == 'abc123'
    assert saved['databricks'].get('token') in (None, '')
    assert saved['ai'].get('openai_api_key') in (None, '')
