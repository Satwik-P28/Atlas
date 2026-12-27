"""Integrated, source-grounded equity research over existing Atlas engines.

The implementation lives in ``_equity_impl``. This module re-exports it under the
public module name so existing callers and caller-authorization checks keep
seeing ``atlas.research.equity``.
"""

from __future__ import annotations

from . import _equity_impl as _impl

_IMPL_MODULE_NAME = _impl.__name__
_impl.__name__ = __name__
for _value in vars(_impl).values():
    if getattr(_value, "__module__", None) == _IMPL_MODULE_NAME:
        try:
            _value.__module__ = __name__
        except (AttributeError, TypeError):
            pass
for _name, _value in vars(_impl).items():
    if not (_name.startswith("__") and _name.endswith("__")):
        globals()[_name] = _value
