"""Cases for the harness self-test stem; vectors are built in memory by the self-tests."""

from tests._conformance_cases import Cases, new

CASES = Cases("_sample_stem")
ERROR = "stem.SampleError"

CASES.exclude("SampleError", "exception-class: every refusal vector records its class, attributes and notes")
CASES.exclude("Plain", "stateful: holds no dataclass state the harness can record")
CASES.exclude("Plain.run", "covered-through: double shows the same call path with a recordable result")
CASES.refusal_only("hidden", "it exists only to raise a class the stem does not expose")
CASES.unreached("return None", "unreachable: every number is above, below or equal to zero")
CASES.constant("LIMIT")
CASES.value("double", "two", args=[2])
CASES.refusal("double", "text", args=["2"], raises=ERROR, message="sample_int_required",
              guard=("type(value) is not int", 1))
CASES.value("small", "at-limit", args=[3])
CASES.refusal("small", "over-limit", args=[4], raises=ERROR, message="sample_small_required",
              guard="value > LIMIT")
# Both conditions of the first check refuse -1.5 on their own, with the same reason.
CASES.refusal("small", "negative-fraction", args=[-1.5], raises=ERROR, message="sample_small_required",
              guard=[("type(value) is not int", 2), ("value < 0", 1)])
CASES.value("append_one", "mutates-its-argument", args=[[]])
CASES.value("explain", "known", args=["a"])
CASES.refusal("explain", "unknown", args=["b"], raises=ERROR, message="sample_missing",
              guard='raise SampleError("sample_missing") from None')
CASES.value("sign", "positive", args=[5])
CASES.value("sign", "negative", args=[-5])
CASES.value("sign", "zero", args=[0])
CASES.refusal("hidden", "private-class", raises="stem-private.hidden.<locals>.Hidden", message="sample_hidden",
              guard='raise Hidden("sample_hidden")')
CASES.value("Counter", "defaults")
CASES.value("Counter.bump", "one", receiver=new(count=1))
CASES.refusal("Counter.bump", "over-limit", receiver=new(count=3), raises=ERROR, message="sample_limit",
              guard="self.count > LIMIT", setup=("self.count += amount", "the limit is checked after the amount is added"))
CASES.value("Counter.peek", "unchanged-receiver", receiver=new(count=2))
# The sibling is loaded by the first call of a process and kept; the second call finds it.
CASES.value("shout", "first-call-loads-the-sibling", args=["a"])
CASES.value("shout", "later-call-finds-it-loaded", args=["b"])
