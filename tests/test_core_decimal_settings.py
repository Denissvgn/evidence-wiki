"""What the core scripts answer does not depend on the decimal settings of the program that uses them.

A program can lower the precision of ``decimal`` for its own calculations. A script that
calculated with that precision would not load, or would find other numbers equal. The
recorded outcomes are run under settings with which any such calculation raises. The
harness gives every other run fresh settings, so only this test can notice.
"""

from __future__ import annotations

import decimal
import json

import pytest

from tests import _conformance as conformance

MODULE_MAP = conformance.REPO_ROOT / "tools" / "core-distribution" / "module-map.json"
SHIPPED = json.loads(MODULE_MAP.read_text(encoding="utf-8"))["scripts"]
RECORDED = [stem for stem in SHIPPED if (conformance.VECTOR_DIR / f"{stem}.json").is_file()]


def narrow_context() -> decimal.Context:
    """One digit, no exponent, and every signal raises."""
    context = decimal.Context(prec=1, rounding=decimal.ROUND_UP, Emin=0, Emax=0, clamp=1)
    for signal in context.traps:
        context.traps[signal] = True
    return context


def test_the_settings_make_a_calculation_raise() -> None:
    with decimal.localcontext(narrow_context()), pytest.raises(decimal.DecimalException):
        decimal.Decimal(12) + decimal.Decimal(1)


@pytest.mark.parametrize("stem", RECORDED)
def test_recorded_outcomes_hold_under_other_decimal_settings(stem: str, monkeypatch: pytest.MonkeyPatch) -> None:
    raw = (conformance.VECTOR_DIR / f"{stem}.json").read_bytes()
    vectors = conformance.parse_document(raw, name=f"{stem}.json")["vectors"]
    with decimal.localcontext(narrow_context()):
        module = conformance.TARGETS[0].fresh(stem)
    monkeypatch.setattr(conformance, "fresh_context", narrow_context)
    problems = [f"{vector['id']}: {found[0]}" for vector in vectors
                if conformance.runnable(vector) and (found := conformance.observed_differences(module, vector))]
    assert not problems, f"{len(problems)} of {len(vectors)} outcomes differ, the first: {problems[:3]}"


# No recorded input has a length of time with a part of a second.
@pytest.mark.parametrize("text", ["It took 7 h 25 min 32.5 s.", "It took 50 min 39.3 s."])
def test_parts_of_seconds_are_read_under_other_decimal_settings(text: str) -> None:
    numbers = conformance.TARGETS[0].fresh("_core_numbers")
    usual = numbers.read_numbers(text)
    assert any(isinstance(number.seconds, decimal.Decimal) for number in usual)
    with decimal.localcontext(narrow_context()):
        assert numbers.read_numbers(text) == usual
