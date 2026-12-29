"""What the core scripts answer does not depend on the decimal settings of the program that uses them.

A program can lower the precision of ``decimal`` for its own calculations, or decide which
errors raise. A script that calculated with such settings would not load, would find other
numbers equal, or would take what is no number for one. The harness gives every other run
of the recorded outcomes fresh settings, so only these tests can notice.
"""

from __future__ import annotations

import decimal
import json
from collections.abc import Callable

import pytest

from tests import _conformance as conformance

MODULE_MAP = conformance.REPO_ROOT / "tools" / "core-distribution" / "module-map.json"
SHIPPED = json.loads(MODULE_MAP.read_text(encoding="utf-8"))["scripts"]
RECORDED = [stem for stem in SHIPPED if (conformance.VECTOR_DIR / f"{stem}.json").is_file()]


def narrow() -> decimal.Context:
    """One digit, no exponent, and every signal raises: a calculation with these settings fails."""
    context = decimal.Context(prec=1, rounding=decimal.ROUND_UP, Emin=0, Emax=0, clamp=1)
    for signal in context.traps:
        context.traps[signal] = True
    return context


def silent() -> decimal.Context:
    """No signal raises: what is no number becomes a NaN."""
    return decimal.ExtendedContext.copy()


def test_the_settings_do_what_they_are_for() -> None:
    with decimal.localcontext(narrow()), pytest.raises(decimal.DecimalException):
        decimal.Decimal(12) + decimal.Decimal(1)
    with decimal.localcontext(silent()):
        assert decimal.Decimal("no number").is_nan()


@pytest.mark.parametrize("settings", [narrow, silent])
@pytest.mark.parametrize("stem", RECORDED)
def test_recorded_outcomes_hold_under_other_decimal_settings(
    stem: str, settings: Callable[[], decimal.Context], monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = (conformance.VECTOR_DIR / f"{stem}.json").read_bytes()
    vectors = conformance.parse_document(raw, name=f"{stem}.json")["vectors"]
    with decimal.localcontext(settings()):
        module = conformance.TARGETS[0].fresh(stem)
    monkeypatch.setattr(conformance, "fresh_context", settings)
    problems = [f"{vector['id']}: {found[0]}" for vector in vectors
                if conformance.runnable(vector) and (found := conformance.observed_differences(module, vector))]
    assert not problems, f"{len(problems)} of {len(vectors)} outcomes differ, the first: {problems[:3]}"


# No recorded input has a length of time with a part of a second.
@pytest.mark.parametrize("text", ["It took 7 h 25 min 32.5 s.", "It took 50 min 39.3 s."])
def test_parts_of_seconds_are_read_under_other_decimal_settings(text: str) -> None:
    numbers = conformance.TARGETS[0].fresh("_core_numbers")
    usual = numbers.read_numbers(text)
    assert any(isinstance(number.seconds, decimal.Decimal) for number in usual)
    with decimal.localcontext(narrow()):
        assert numbers.read_numbers(text) == usual


# Python itself decides by the settings whether comparing a NaN raises or is false.
@pytest.mark.parametrize("settings", [decimal.Context, narrow, silent])
@pytest.mark.parametrize("expression", ["a < 1", "a == 1", "1 >= a", "min(a, 1)", "max(1, a)", "clamp(a, 0, 1)", "a + 1"])
def test_an_expression_refuses_what_is_no_finite_number(
    expression: str, settings: Callable[[], decimal.Context]
) -> None:
    script = conformance.TARGETS[0].fresh("_computation_expression")
    policy = {"mode": "rounded", "precision": 28, "scale": None, "rounding": "ROUND_HALF_EVEN"}
    for value in ("NaN", "sNaN", "Infinity"):
        with decimal.localcontext(settings()), pytest.raises(script.ComputationInvalid, match="computation_decimal_required"):
            script.Evaluator(policy).evaluate(expression, {"a": script.Value(decimal.Decimal(value))})
