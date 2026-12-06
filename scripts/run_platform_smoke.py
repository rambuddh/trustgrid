from pathlib import Path
import sys
import importlib

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MODULES = [
    'trustgrid.ai.tasks',
    'trustgrid.domain.incidents.service',
    'trustgrid.domain.autonomy.service',
    'trustgrid.domain.learning.jobs',
    'trustgrid.services.platform_summary_service',
    'trustgrid.services.state_machine_service',
    'trustgrid.services.observability_service',
    'trustgrid.qa_full_platform_validation_notebook',
]
OPTIONAL_MODULES = [
    'trustgrid.routes',
    'trustgrid.pages.control_tower',
    'trustgrid.pages.explorer',
    'trustgrid.pages.investigation_workspace',
    'trustgrid.pages.rule_studio',
    'trustgrid.pages.automation_center',
]


def _import_many(modules, optional=False):
    failed = []
    for mod in modules:
        try:
            importlib.import_module(mod)
            print(f'[OK] {mod}')
        except Exception as exc:
            if optional:
                print(f'[SKIP] {mod}: {exc}')
            else:
                failed.append((mod, str(exc)))
                print(f'[FAIL] {mod}: {exc}')
    return failed


def main() -> int:
    failed = _import_many(MODULES, optional=False)
    _import_many(OPTIONAL_MODULES, optional=True)
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
