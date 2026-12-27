"""Integrated, source-grounded equity research over existing Atlas engines.

The implementation lives in ``_equity_impl`` so this public module can enforce the
institutional run-conflict policy without changing unrelated equity behavior.
"""

from __future__ import annotations

import json

from . import _equity_impl as _impl
from . import output_binding as _output_binding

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

_original_persist_institution_execution = _output_binding.persist_institution_execution
_ASSUMPTIONS_INPUT = "assumptions"


def _persist_institution_execution(db, *, issuer_id, model, as_of, mode="research", clock=None):
    inputs = model.get("inputs") or {}
    assumptions = model.get("assumptions")
    if _ASSUMPTIONS_INPUT in inputs and inputs.get(_ASSUMPTIONS_INPUT) == assumptions:
        # Retry from the conflict handler: reconstruct the original identity. If the
        # existing run has the same assumptions but a different result, re-raise.
        base_model = dict(model)
        base_model["inputs"] = {
            key: value for key, value in inputs.items() if key != _ASSUMPTIONS_INPUT
        }
        _original_persist_institution_execution(
            db, issuer_id=issuer_id, model=base_model, as_of=as_of, mode=mode, clock=clock
        )
        raise _output_binding.BindingAuthorityError(
            "existing run differs", reason="run_conflict"
        )
    try:
        return _original_persist_institution_execution(
            db, issuer_id=issuer_id, model=model, as_of=as_of, mode=mode, clock=clock
        )
    except _output_binding.BindingAuthorityError as exc:
        if exc.reason != "run_conflict":
            raise
        run_id = exc.context.get("run_id")
        existing = db.query_one(
            "SELECT result_json FROM model_run WHERE run_id = ?", (run_id,)
        )
        if existing is None:
            raise
        try:
            existing_assumptions = json.loads(existing["result_json"]).get("assumptions")
        except (TypeError, ValueError):
            raise
        if existing_assumptions == assumptions:
            raise
        assumption_model = dict(model)
        assumption_model["inputs"] = {**inputs, _ASSUMPTIONS_INPUT: assumptions}
        return _original_persist_institution_execution(
            db, issuer_id=issuer_id, model=assumption_model,
            as_of=as_of, mode=mode, clock=clock,
        )


_output_binding.persist_institution_execution = _persist_institution_execution
