"""Cases for the harness self-test stem; vectors are built in memory by the self-tests."""

from tests._conformance_cases import Cases, new

CASES = Cases("_sample_stem", module="tests/test_conformance_harness.py")
ERROR = "stem.SampleError"

CASES.exclude("SampleError", "exception-class: every refusal vector records its class reference")
CASES.exclude("Plain", "stateful: holds no dataclass state the harness can record")
CASES.exclude("Plain.run", "covered-through: double shows the same call path with a recordable result")
CASES.refusal_only("hidden", "it exists only to raise a class the stem does not expose")
CASES.constant("LIMIT")
CASES.value("double", "two", args=[2])
CASES.refusal("double", "text", args=["2"], raises=ERROR, message="sample_int_required",
              guard='raise SampleError("sample_int_required")')
CASES.value("append_one", "mutates-its-argument", args=[[]])
CASES.value("explain", "known", args=["a"])
CASES.refusal("explain", "unknown", args=["b"], raises=ERROR, message="sample_missing",
              guard='raise SampleError("sample_missing") from None')
CASES.refusal("hidden", "private-class", raises="stem-private.hidden.<locals>.Hidden", message="sample_hidden",
              guard='raise Hidden("sample_hidden")')
CASES.value("Counter", "defaults")
CASES.value("Counter.bump", "one", receiver=new(count=1))
CASES.refusal("Counter.bump", "over-limit", receiver=new(count=3), raises=ERROR, message="sample_limit",
              guard='raise SampleError("sample_limit")')
CASES.value("Counter.peek", "unchanged-receiver", receiver=new(count=2))
