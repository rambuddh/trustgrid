# trustgrid/__init__.py
import os as _os

# Backward compatibility with the legacy BGA_ env var prefix:
# a legacy BGA_* variable fills in its TG_* equivalent when that is unset.
for _k, _v in list(_os.environ.items()):
    if _k.startswith("BGA_"):
        _os.environ.setdefault("TG_" + _k[4:], _v)

__all__ = []
