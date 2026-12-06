#!/usr/bin/env python3
from __future__ import annotations

import compileall
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def main() -> int:
    ok = compileall.compile_dir(str(ROOT / 'trustgrid'), quiet=1)
    assert_true(ok, 'compileall failed for trustgrid package')
    ok = compileall.compile_file(str(ROOT / 'app.py'), quiet=1)
    assert_true(ok, 'compileall failed for app.py')

    app_text = (ROOT / 'app.py').read_text()
    assert_true('GLOBAL_CSS' not in app_text, 'inline GLOBAL_CSS block still present in app.py')
    assert_true((ROOT / 'assets' / 'app-theme.css').exists(), 'theme asset missing')

    core = (ROOT / 'trustgrid' / 'callbacks' / 'core.py').read_text()
    assert_true(('from trustgrid.routes import requirements_for_path, resolve_page' in core) or ('from trustgrid.routes import PAGE_REQUIREMENTS, resolve_page' in core), 'core routing not using shared registry')

    cross_table = (ROOT / 'trustgrid' / 'pages' / 'cross_table_rules.py').read_text()
    assert_true('cross_table_rules_tab as layout' in cross_table, 'cross-table page is not aliasing unified owner')

    joined = '\n'.join(p.read_text(errors='ignore') for p in (ROOT / 'trustgrid').rglob('*.py'))
    assert_true('{BASE_RULES_TABLE}_versions' not in joined, 'legacy versions table reference still present')

    print('[OK] repository structural checks passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
