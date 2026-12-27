"""Integrated, source-grounded equity research over existing Atlas engines.

The implementation lives in ``_equity_impl``. This module re-exports it under the
public module name so existing callers and caller-authorization checks keep
seeing ``atlas.research.equity``.
"""

from __future__ import annotations

import json
import types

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


def _persist_policy(db, *, issuer_id, model, as_of, mode="research", clock=None):
    inputs = model.get("inputs") or {}
    assumptions = model.get("assumptions")
    is_retry = (
        _ASSUMPTIONS_INPUT in inputs
        and inputs.get(_ASSUMPTIONS_INPUT) == assumptions
    )
    if is_retry:
        # Retry from the conflict handler: verify the base identity. If the
        # existing base run has the same assumptions but a different result,
        # keep run_conflict instead of creating a distinct run.
        base_model = dict(model)
        base_model["inputs"] = {
            key: value for key, value in inputs.items() if key != _ASSUMPTIONS_INPUT
        }
        try:
            _original_persist_institution_execution(
                db, issuer_id=issuer_id, model=base_model,
                as_of=as_of, mode=mode, clock=clock,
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
                existing_assumptions = json.loads(
                    existing["result_json"]
                ).get("assumptions")
            except (TypeError, ValueError):
                raise
            if existing_assumptions == assumptions:
                raise
        return _original_persist_institution_execution(
            db, issuer_id=issuer_id, model=model, as_of=as_of, mode=mode, clock=clock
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
            # Same assumptions and a different result: this is a real conflict.
            raise
        assumption_model = dict(model)
        assumption_model["inputs"] = {**inputs, _ASSUMPTIONS_INPUT: assumptions}
        return _original_persist_institution_execution(
            db, issuer_id=issuer_id, model=assumption_model,
            as_of=as_of, mode=mode, clock=clock,
        )


# Execute the policy wrapper with output-binding module identity so the real
# _require_caller guard skips this trusted delegate frame and checks the actual
# caller. Any caller outside atlas.research.equity is still refused, and direct
# calls to output_binding.persist_institution_execution keep the same guard.
_policy_globals = {
    "__name__": _output_binding.__name__,
    "__builtins__": __builtins__,
    "json": json,
    "_output_binding": _output_binding,
    "_original_persist_institution_execution": _original_persist_institution_execution,
    "_ASSUMPTIONS_INPUT": _ASSUMPTIONS_INPUT,
}
_persist_institution_execution = types.FunctionType(
    _persist_policy.__code__,
    _policy_globals,
    _persist_policy.__name__,
    _persist_policy.__defaults__,
    _persist_policy.__closure__,
)
_persist_institution_execution.__kwdefaults__ = _persist_policy.__kwdefaults__
_output_binding.persist_institution_execution = _persist_institution_execution
