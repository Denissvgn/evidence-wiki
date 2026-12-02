"""Conformance cases for ``_computation_expression``: inputs and intended outcome kind only.

Expected values are never written here. ``tests/_conformance_capture.py`` runs these
cases against a basis commit and stores what it observed in
``_computation_expression.json``. Each refusal names the guard in the stem that must
break for the vector to go red.
"""

from decimal import Decimal

from tests._conformance_capture import Cases, new, obj

CASES = Cases("_computation_expression", module="tests/test_core_conformance_computation.py")
INVALID = "ComputationInvalid"


def policy(**changes):
    return {"mode": "exact", "precision": 64, "scale": None, "rounding": "ROUND_HALF_EVEN", **changes}


def evaluator(**changes):
    return new(policy(**changes))


def value(raw, *lineage, rounded=False):
    return obj("Value", value=raw, lineage=frozenset(lineage), rounded=rounded)


BANDS = {"bands": [{"lower": "0", "upper": "10", "value": "0.1"}, {"lower": "10", "upper": None, "value": "0.2"}]}
FULL_TABLE = {"full": [{"lower": "1", "upper": "2", "value": "9"}] * 127 + [{"lower": "0", "upper": None, "value": "5"}]}
OVERFULL_TABLE = {"over": FULL_TABLE["full"] + [{"lower": "0", "upper": None, "value": "6"}]}
RECORD = value({
    "amount": value(Decimal("12"), "source:/amount"),
    "active": value(True, "source:/active"),
    "items": value([Decimal("1"), Decimal("2")], "source:/items"),
    "note": value("a\r\nb", "source:/note"),
    "name": value("café", "source:/name"),
    "_secret": value("hidden"),
})
ENV = {"record": RECORD, "amount": value(Decimal("3"), "source:/three")}
AND_253 = " and ".join(["True"] * 253)  # Expression + BoolOp + And + 253 constants = 256 nodes
AND_254 = " and ".join(["True"] * 254)
NOT_23 = "not " * 23 + "True"  # deepest node at depth 24
NOT_24 = "not " * 24 + "True"
ARGS_16 = "min(" + ", ".join(str(n) for n in range(16, 0, -1)) + ")"
ARGS_17 = "min(" + ", ".join(str(n) for n in range(17, 0, -1)) + ")"
STRING_1024 = "'" + "é" * 512 + "'"  # a 1,024-byte literal in a 1,026-byte expression
STRING_1025 = "'" + "é" * 512 + "a'"

# ----------------------------------------------------------------------------- constants
for name in ("MAX_EXPRESSION_BYTES", "MAX_AST_NODES", "MAX_AST_DEPTH", "MAX_DIGITS", "MAX_EXPONENT",
             "MAX_OPERATIONS", "FUNCTIONS", "ROUNDINGS", "NUMBER", "NAME"):
    CASES.constant(name)

CASES.exclude("ComputationInvalid", "exception class; every refusal vector checks its name, origin, MRO and args")
CASES.exclude("Evaluator.numeric", "takes a bound decimal.Context operation, which has no value encoding; "
              "add, divide, render and evaluate reach it on every arithmetic path")

# ----------------------------------------------------------------------------- require
CASES.value("require", "true-condition", args=[True, "computation_example"])
CASES.value("require", "truthy-non-boolean", args=[1, "computation_example"])
CASES.refusal("require", "false-condition", args=[False, "computation_example"], raises=INVALID,
              message="computation_example", guard="require: if not condition: raise ComputationInvalid(reason)")
CASES.refusal("require", "falsy-empty-list", args=[[], "computation_example"], raises=INVALID,
              message="computation_example", guard="require: if not condition (truthiness, not identity with False)")
CASES.refusal("require", "reason-kept-verbatim", args=[0, "ré\r\n\t \ud800"], raises=INVALID,
              message="ré\r\n\t \ud800", guard="require: ComputationInvalid(reason) carries reason unchanged")

# ----------------------------------------------------------------------------- number
CASES.value("number", "int-zero", args=[0])
CASES.value("number", "int-negative", args=[-42])
CASES.value("number", "int-at-digit-limit", args=[10**128 - 1])
CASES.refusal("number", "int-over-digit-limit", args=[10**128], raises=INVALID, message="computation_number_bound",
              guard="number: sum(char.isdigit() for char in coefficient) <= MAX_DIGITS")
CASES.refusal("number", "int-over-bit-length", args=[10**5000], raises=INVALID, message="computation_number_bound",
              guard="number: require(value.bit_length() <= 426); without it str(value) raises ValueError")
CASES.refusal("number", "bool", args=[True], raises=INVALID, message="computation_decimal_required",
              guard="number: type(value) is int excludes bool; final require(type(value) is decimal.Decimal)")
CASES.refusal("number", "float", args=[0.1], raises=INVALID, message="computation_decimal_required",
              guard="number: final require(type(value) is decimal.Decimal and value.is_finite())")
CASES.refusal("number", "none", args=[None], raises=INVALID, message="computation_decimal_required",
              guard="number: final require(type(value) is decimal.Decimal and value.is_finite())")
CASES.refusal("number", "bytes", args=[b"1"], raises=INVALID, message="computation_decimal_required",
              guard="number: type(value) is str excludes bytes; final require(type(value) is decimal.Decimal)")
CASES.value("number", "str-keeps-exponent", args=["1.50"])
CASES.value("number", "str-signed-fraction", args=["+.5"])
CASES.value("number", "str-trailing-dot", args=["5."])
CASES.value("number", "str-negative-zero", args=["-0.00"])
CASES.value("number", "str-exponent-at-limit", args=["1e256"])
CASES.value("number", "str-negative-exponent-at-limit", args=["1e-256"])
CASES.value("number", "str-exponent-padded-three-digits", args=["1e001"])
CASES.refusal("number", "str-exponent-over-limit", args=["1e257"], raises=INVALID, message="computation_number_bound",
              guard="number: abs(int(exponent[0])) <= MAX_EXPONENT")
CASES.refusal("number", "str-exponent-four-digits", args=["1e0001"], raises=INVALID,
              message="computation_number_bound", guard="number: len(exponent[0].lstrip('+-')) <= 3")
CASES.value("number", "str-digits-at-limit", args=["9" * 128])
CASES.refusal("number", "str-digits-over-limit", args=["9" * 129], raises=INVALID, message="computation_number_bound",
              guard="number: sum(char.isdigit() for char in coefficient) <= MAX_DIGITS")
CASES.refusal("number", "str-length-at-limit", args=["9" * 280], raises=INVALID, message="computation_number_bound",
              guard="number: len(value) <= 280 admits it; the digit bound refuses it")
CASES.refusal("number", "str-length-over-limit", args=["9" * 281], raises=INVALID,
              message="computation_decimal_required", guard="number: require(len(value) <= 280 and NUMBER.fullmatch)")
CASES.value("number", "str-adjusted-at-limit", args=["1.5e256"])
CASES.refusal("number", "str-adjusted-over-limit", args=["15e256"], raises=INVALID, message="computation_number_bound",
              guard="number: abs(value.adjusted()) <= MAX_EXPONENT")
CASES.refusal("number", "str-hex", args=["0x10"], raises=INVALID, message="computation_decimal_required",
              guard="number: NUMBER.fullmatch(value)")
CASES.refusal("number", "str-underscore", args=["1_000"], raises=INVALID, message="computation_decimal_required",
              guard="number: NUMBER.fullmatch(value)")
CASES.refusal("number", "str-nan", args=["NaN"], raises=INVALID, message="computation_decimal_required",
              guard="number: NUMBER.fullmatch(value)")
CASES.refusal("number", "str-leading-space", args=[" 1"], raises=INVALID, message="computation_decimal_required",
              guard="number: NUMBER.fullmatch(value)")
CASES.refusal("number", "str-trailing-lf", args=["1\n"], raises=INVALID, message="computation_decimal_required",
              guard="number: NUMBER ends in \\Z and is applied with fullmatch")
CASES.refusal("number", "str-trailing-crlf", args=["1\r\n"], raises=INVALID, message="computation_decimal_required",
              guard="number: NUMBER ends in \\Z and is applied with fullmatch")
CASES.refusal("number", "str-arabic-indic-digit", args=["١"], raises=INVALID,
              message="computation_decimal_required", guard="number: NUMBER uses [0-9], not \\d")
CASES.refusal("number", "str-fullwidth-digit", args=["１"], raises=INVALID,
              message="computation_decimal_required", guard="number: NUMBER uses [0-9], not \\d")
CASES.refusal("number", "str-lone-surrogate", args=["\ud800"], raises=INVALID,
              message="computation_decimal_required", guard="number: NUMBER.fullmatch(value)")
CASES.value("number", "decimal-passthrough", args=[Decimal("-0.000")])
CASES.refusal("number", "decimal-nan", args=[Decimal("NaN")], raises=INVALID, message="computation_decimal_required",
              guard="number: value.is_finite()")
CASES.refusal("number", "decimal-negative-infinity", args=[Decimal("-Infinity")], raises=INVALID,
              message="computation_decimal_required", guard="number: value.is_finite()")
CASES.refusal("number", "decimal-digits-over-limit", args=[Decimal("1" * 129)], raises=INVALID,
              message="computation_number_bound", guard="number: len(parts.digits) <= MAX_DIGITS")
CASES.refusal("number", "decimal-exponent-over-limit", args=[Decimal("1.2E-256")], raises=INVALID,
              message="computation_number_bound", guard="number: abs(parts.exponent) <= MAX_EXPONENT")
CASES.refusal("number", "decimal-adjusted-over-limit", args=[Decimal("12E+256")], raises=INVALID,
              message="computation_number_bound", guard="number: abs(value.adjusted()) <= MAX_EXPONENT")

# ----------------------------------------------------------------------------- decimal_text
CASES.value("decimal_text", "negative-zero", args=[Decimal("-0.00")])
CASES.value("decimal_text", "trailing-zeros", args=[Decimal("1.500")])
CASES.value("decimal_text", "integer-trailing-zeros", args=[Decimal("100")])
CASES.value("decimal_text", "positive-exponent", args=[Decimal("1E+2")])
CASES.value("decimal_text", "plain-at-digit-limit", args=[Decimal("1E+127")])
CASES.value("decimal_text", "scientific-over-digit-limit", args=[Decimal("1E+128")])
CASES.value("decimal_text", "small-plain-at-digit-limit", args=[Decimal("1E-127")])
CASES.value("decimal_text", "small-scientific", args=[Decimal("1E-128")])
CASES.value("decimal_text", "negative-scientific-trims-zeros", args=[Decimal("-1.20E+200")])
CASES.value("decimal_text", "int-input", args=[7])
CASES.value("decimal_text", "str-input", args=["2.50"])
CASES.refusal("decimal_text", "nan", args=[Decimal("NaN")], raises=INVALID, message="computation_decimal_required",
              guard="decimal_text: value = number(value)")
CASES.refusal("decimal_text", "float", args=[1.0], raises=INVALID, message="computation_decimal_required",
              guard="decimal_text: value = number(value)")

# ----------------------------------------------------------------------------- parse
CASES.value("parse", "simple", args=["1 + 2"])
CASES.value("parse", "crlf-inside-parentheses", args=["(1 +\r\n 2)"])
CASES.value("parse", "tab-separated", args=["1\t+\t2"])
CASES.value("parse", "bytes-at-limit", args=["1" + " " * 4095])
CASES.value("parse", "multibyte-at-byte-limit", args=[STRING_1024 + " " * (4096 - 1026)])
CASES.value("parse", "name-at-length-limit", args=["a" + "b" * 63])
CASES.value("parse", "call-args-at-limit", args=[ARGS_16])
CASES.value("parse", "string-literal-at-byte-limit", args=[STRING_1024])
CASES.refusal("parse", "newline-outside-brackets", args=["1 +\n 2"], raises=INVALID,
              message="computation_expression_invalid", guard="parse: except SyntaxError -> expression_invalid")
CASES.refusal("parse", "null-byte", args=["1\x00"], raises=INVALID, message="computation_expression_invalid",
              guard="parse: except (ValueError, SyntaxError) -> expression_invalid")
CASES.refusal("parse", "empty", args=[""], raises=INVALID, message="computation_expression_bound",
              guard="parse: bool(expression.strip())")
CASES.refusal("parse", "whitespace-only", args=["\r\n\t "], raises=INVALID, message="computation_expression_bound",
              guard="parse: bool(expression.strip())")
CASES.refusal("parse", "unicode-whitespace-only", args=["　 "], raises=INVALID,
              message="computation_expression_bound", guard="parse: bool(expression.strip()) strips Unicode space")
CASES.refusal("parse", "not-a-string", args=[b"1"], raises=INVALID, message="computation_expression_bound",
              guard="parse: type(expression) is str")
CASES.refusal("parse", "bytes-over-limit", args=["1" + " " * 4096], raises=INVALID,
              message="computation_expression_bound",
              guard="parse: len(expression.encode('utf-8')) <= MAX_EXPRESSION_BYTES")
CASES.refusal("parse", "multibyte-over-byte-limit", args=[STRING_1024 + " " * (4097 - 1026)], raises=INVALID,
              message="computation_expression_bound",
              guard="parse: the bound counts UTF-8 bytes, not characters")
CASES.refusal("parse", "lone-surrogate", args=["\ud800"], raises="UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 0: surrogates not allowed",
              guard="parse: expression.encode('utf-8') runs before ast.parse and is not caught")
CASES.refusal("parse", "nodes-over-limit", args=[AND_254], raises=INVALID, message="computation_expression_bound",
              guard="parse: count <= MAX_AST_NODES")
CASES.refusal("parse", "depth-over-limit", args=[NOT_24], raises=INVALID, message="computation_expression_bound",
              guard="parse: depth <= MAX_AST_DEPTH")
CASES.refusal("parse", "list-node", args=["[1]"], raises=INVALID, message="computation_expression_node_forbidden",
              guard="parse: isinstance(node, allowed)")
CASES.refusal("parse", "walrus", args=["(x := 1)"], raises=INVALID, message="computation_expression_node_forbidden",
              guard="parse: isinstance(node, allowed)")
CASES.refusal("parse", "f-string", args=["f'{1}'"], raises=INVALID, message="computation_expression_node_forbidden",
              guard="parse: isinstance(node, allowed)")
CASES.refusal("parse", "lambda-call", args=["(lambda: 1)()"], raises=INVALID,
              message="computation_expression_call_forbidden", guard="parse: isinstance(node.func, ast.Name)")
CASES.refusal("parse", "name-over-length-limit", args=["a" + "b" * 64], raises=INVALID,
              message="computation_expression_name_invalid", guard="parse: NAME.fullmatch(node.id); NAME allows 64")
CASES.refusal("parse", "name-leading-underscore", args=["_x"], raises=INVALID,
              message="computation_expression_name_invalid", guard="parse: NAME.fullmatch(node.id)")
CASES.refusal("parse", "name-non-ascii", args=["café"], raises=INVALID,
              message="computation_expression_name_invalid", guard="parse: NAME uses [A-Za-z]")
CASES.refusal("parse", "dunder-attribute", args=["x.__class__"], raises=INVALID,
              message="computation_expression_field_invalid", guard="parse: NAME.fullmatch(node.attr)")
CASES.refusal("parse", "unregistered-function", args=["len(1)"], raises=INVALID,
              message="computation_expression_call_forbidden", guard="parse: node.func.id in FUNCTIONS")
CASES.refusal("parse", "keyword-argument", args=["min(1, key=2)"], raises=INVALID,
              message="computation_expression_call_forbidden", guard="parse: not node.keywords")
CASES.refusal("parse", "call-without-arguments", args=["min()"], raises=INVALID,
              message="computation_expression_call_forbidden", guard="parse: 1 <= len(node.args)")
CASES.refusal("parse", "call-args-over-limit", args=[ARGS_17], raises=INVALID,
              message="computation_expression_call_forbidden", guard="parse: len(node.args) <= 16")
CASES.refusal("parse", "bytes-literal", args=["b'1'"], raises=INVALID, message="computation_expression_literal_invalid",
              guard="parse: type(node.value) in {int, float, str, bool, NoneType}")
CASES.refusal("parse", "complex-literal", args=["1j"], raises=INVALID, message="computation_expression_literal_invalid",
              guard="parse: type(node.value) in {int, float, str, bool, NoneType}")
CASES.refusal("parse", "ellipsis-literal", args=["..."], raises=INVALID,
              message="computation_expression_literal_invalid",
              guard="parse: type(node.value) in {int, float, str, bool, NoneType}")
CASES.refusal("parse", "number-literal-over-bound", args=["1e257"], raises=INVALID, message="computation_number_bound",
              guard="parse: number(ast.get_source_segment(expression, node)) for numeric literals")
CASES.refusal("parse", "hex-literal", args=["0x10"], raises=INVALID, message="computation_decimal_required",
              guard="parse: number() reads the literal's source text, not its value")
CASES.refusal("parse", "string-literal-over-byte-limit", args=[STRING_1025], raises=INVALID,
              message="computation_string_bound", guard="parse: len(node.value.encode('utf-8')) <= 1024")
CASES.refusal("parse", "string-literal-escaped-surrogate", args=["'\\ud800'"], raises="UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 0: surrogates not allowed",
              guard="parse: node.value.encode('utf-8') for string literals is not caught")

# ----------------------------------------------------------------------------- references
CASES.value("references", "names-and-fields", args=["record.amount + other.x.y + min(a, 1)"])
CASES.value("references", "subscript-base", args=["record['k'].x"])
CASES.value("references", "constants-only", args=["1 + 2"])
CASES.value("references", "crlf-inside-parentheses", args=["(a +\r\n b)"])
CASES.value("references", "function-name-is-not-a-reference", args=["abs(x)"])
CASES.value("references", "nodes-at-limit", args=[AND_253])
CASES.value("references", "depth-at-limit", args=[NOT_23])
CASES.refusal("references", "parse-refusal", args=[""], raises=INVALID, message="computation_expression_bound",
              guard="references: tree = parse(expression)")

# ----------------------------------------------------------------------------- arithmetic_policy
CASES.value("arithmetic_policy", "exact-default", args=[policy()])
CASES.value("arithmetic_policy", "key-order-preserved",
            args=[{"rounding": "ROUND_05UP", "scale": 18, "precision": 128, "mode": "rounded"}])
CASES.value("arithmetic_policy", "precision-lower-limit", args=[policy(precision=8, scale=0)])
CASES.refusal("arithmetic_policy", "precision-below-limit", args=[policy(precision=7)], raises=INVALID,
              message="computation_precision_invalid", guard="arithmetic_policy: 8 <= value['precision']")
CASES.refusal("arithmetic_policy", "precision-over-limit", args=[policy(precision=129)], raises=INVALID,
              message="computation_precision_invalid", guard="arithmetic_policy: value['precision'] <= MAX_DIGITS")
CASES.refusal("arithmetic_policy", "precision-bool", args=[policy(precision=True)], raises=INVALID,
              message="computation_precision_invalid",
              guard="arithmetic_policy: type(value['precision']) is int, and 8 <= value['precision'] (True is 1)")
CASES.refusal("arithmetic_policy", "precision-float", args=[policy(precision=64.0)], raises=INVALID,
              message="computation_precision_invalid", guard="arithmetic_policy: type(value['precision']) is int")
CASES.refusal("arithmetic_policy", "precision-string", args=[policy(precision="64")], raises=INVALID,
              message="computation_precision_invalid",
              guard="arithmetic_policy: type(value['precision']) is int runs before the range comparison")
CASES.refusal("arithmetic_policy", "scale-negative", args=[policy(scale=-1)], raises=INVALID,
              message="computation_scale_invalid", guard="arithmetic_policy: 0 <= value['scale']")
CASES.refusal("arithmetic_policy", "scale-over-limit", args=[policy(scale=19)], raises=INVALID,
              message="computation_scale_invalid", guard="arithmetic_policy: value['scale'] <= 18")
CASES.refusal("arithmetic_policy", "scale-bool", args=[policy(scale=False)], raises=INVALID,
              message="computation_scale_invalid", guard="arithmetic_policy: type(value['scale']) is int")
CASES.refusal("arithmetic_policy", "missing-key", args=[{"mode": "exact", "precision": 64, "scale": None}],
              raises=INVALID, message="computation_arithmetic_invalid",
              guard="arithmetic_policy: set(value) == {mode, precision, scale, rounding}")
CASES.refusal("arithmetic_policy", "extra-key", args=[policy(extra=1)], raises=INVALID,
              message="computation_arithmetic_invalid",
              guard="arithmetic_policy: set(value) == {mode, precision, scale, rounding}")
CASES.refusal("arithmetic_policy", "not-a-dict", args=[[("mode", "exact")]], raises=INVALID,
              message="computation_arithmetic_invalid", guard="arithmetic_policy: type(value) is dict")
CASES.refusal("arithmetic_policy", "mode-unknown", args=[policy(mode="fast")], raises=INVALID,
              message="computation_arithmetic_invalid", guard="arithmetic_policy: value['mode'] in {exact, rounded}")
CASES.refusal("arithmetic_policy", "rounding-unknown", args=[policy(rounding="ROUND_HALF_ODD")], raises=INVALID,
              message="computation_arithmetic_invalid", guard="arithmetic_policy: value['rounding'] in ROUNDINGS")

# ----------------------------------------------------------------------------- Value and Budget
CASES.value("Value", "defaults", args=[Decimal("1")])
CASES.value("Value", "all-fields", args=["text", frozenset({"b", "a"}), True])
CASES.value("Budget", "defaults")
CASES.value("Budget", "custom", kwargs={"remaining": 3, "consumed": 1})
CASES.value("Budget.tick", "one", receiver=new(remaining=1))
CASES.value("Budget.tick", "several-to-zero", args=[5], receiver=new(remaining=5))
CASES.value("Budget.tick", "zero-amount-at-zero", args=[0], receiver=new(remaining=0))
CASES.refusal("Budget.tick", "over-budget-after-charging", args=[2], receiver=new(remaining=1), raises=INVALID,
              message="computation_operation_bound", guard="Budget.tick: require(self.remaining >= 0)")

# ----------------------------------------------------------------------------- Evaluator construction
CASES.value("Evaluator", "default-budget", args=[policy()])
CASES.value("Evaluator", "with-tables-and-budget", args=[policy(mode="rounded", scale=2)],
            kwargs={"tables": BANDS, "budget": obj("Budget", remaining=9)})
CASES.refusal("Evaluator", "invalid-policy", args=[policy(precision=7)], raises=INVALID,
              message="computation_precision_invalid", guard="Evaluator.__post_init__: arithmetic_policy(self.policy)")

# ----------------------------------------------------------------------------- Evaluator.add / divide
CASES.value("Evaluator.add", "joins-lineage-and-rounded",
            args=[value(Decimal("0.1"), "a"), value(Decimal("0.2"), "b", rounded=True)], receiver=evaluator())
CASES.value("Evaluator.add", "rounded-mode-discloses-rounding",
            args=[value(Decimal("1")), value(Decimal("0.000000001"))], receiver=evaluator(mode="rounded", precision=8))
CASES.refusal("Evaluator.add", "inexact-in-exact-mode", args=[value(Decimal("1")), value(Decimal("0.000000001"))],
              receiver=evaluator(precision=8), raises=INVALID, message="computation_inexact",
              guard="Evaluator.__post_init__: traps[Inexact] = mode == 'exact'")
CASES.refusal("Evaluator.add", "non-decimal-operand", args=[value(True), value(Decimal("1"))],
              receiver=evaluator(), raises=INVALID, message="computation_decimal_required",
              guard="Evaluator.numeric: number(item.value) for each operand")
CASES.refusal("Evaluator.add", "overflow", args=[value(Decimal("9E+256")), value(Decimal("9E+256"))],
              receiver=evaluator(), raises=INVALID, message="computation_inexact",
              guard="Evaluator.numeric: reason is computation_inexact when the Inexact flag is set")
CASES.refusal("Evaluator.add", "budget-exhausted", args=[value(Decimal("1")), value(Decimal("1"))],
              receiver=new(policy(), budget=obj("Budget", remaining=0)), raises=INVALID,
              message="computation_operation_bound", guard="Evaluator.numeric: self.budget.tick()")
CASES.value("Evaluator.divide", "exact", args=[value(Decimal("1"), "x"), value(Decimal("8"), "y")],
            receiver=evaluator())
CASES.value("Evaluator.divide", "rounded", args=[value(Decimal("1")), value(Decimal("3"))],
            receiver=evaluator(mode="rounded", precision=8))
CASES.refusal("Evaluator.divide", "inexact", args=[value(Decimal("1")), value(Decimal("3"))], receiver=evaluator(),
              raises=INVALID, message="computation_inexact",
              guard="Evaluator.numeric: reason is computation_inexact when the Inexact flag is set")
CASES.refusal("Evaluator.divide", "by-zero", args=[value(Decimal("1")), value(Decimal("0"))], receiver=evaluator(),
              raises=INVALID, message="computation_arithmetic_failed",
              guard="Evaluator.numeric: except decimal.DecimalException -> computation_arithmetic_failed")

# ----------------------------------------------------------------------------- Evaluator.render
CASES.value("Evaluator.render", "decimal-without-scale", args=[value(Decimal("1.50"), "z", "a")], receiver=evaluator())
CASES.value("Evaluator.render", "decimal-with-scale", args=[value(Decimal("1.5"))], receiver=evaluator(scale=2))
CASES.value("Evaluator.render", "decimal-scale-rounds", args=[value(Decimal("0.33333333"), rounded=True)],
            receiver=evaluator(mode="rounded", scale=2))
CASES.value("Evaluator.render", "decimal-scientific", args=[value(Decimal("1E+200"))], receiver=evaluator())
CASES.refusal("Evaluator.render", "scale-inexact-in-exact-mode", args=[value(Decimal("1.255"))],
              receiver=evaluator(scale=2), raises=INVALID, message="computation_inexact",
              guard="Evaluator.render: numeric(context.quantize) under the exact-mode Inexact trap")
CASES.value("Evaluator.render", "string-with-line-endings", args=[value("héllo\r\n", "s")], receiver=evaluator())
CASES.value("Evaluator.render", "boolean", args=[value(False)], receiver=evaluator())
CASES.value("Evaluator.render", "null", args=[value(None)], receiver=evaluator())
CASES.refusal("Evaluator.render", "int-raw", args=[value(5)], receiver=evaluator(), raises=INVALID,
              message="computation_scalar_required", guard="Evaluator.render: type(raw) in {str, bool, NoneType}")
CASES.refusal("Evaluator.render", "dict-raw", args=[value({})], receiver=evaluator(), raises=INVALID,
              message="computation_scalar_required", guard="Evaluator.render: type(raw) in {str, bool, NoneType}")


# ----------------------------------------------------------------------------- Evaluator.evaluate
def evaluates(slug, expression, environment=None, receiver=None):
    CASES.value("Evaluator.evaluate", slug, args=[expression, environment or {}], receiver=receiver or evaluator())


def refuses(slug, expression, message, guard, environment=None, receiver=None, raises=INVALID):
    CASES.refusal("Evaluator.evaluate", slug, args=[expression, environment or {}], receiver=receiver or evaluator(),
                  raises=raises, message=message, guard=guard)


evaluates("decimal-sum", "0.1 + 0.2")
evaluates("precedence", "1.25 * 8 - 3")
evaluates("division", "10 / 8")
evaluates("large-integer", "9007199254740993 + 1")
evaluates("crlf-inside-parentheses", "(1 +\r\n 2)")
evaluates("unary", "-(1.50) + +2")
evaluates("power-at-limit", "2 ** 32")
evaluates("negative-power-at-limit", "2 ** -32")
evaluates("integral-decimal-exponent", "2 ** 2.0")
refuses("power-over-limit", "2 ** 33", "computation_power_bound", "Evaluator.evaluate: abs(exponent) <= 32")
refuses("negative-power-over-limit", "2 ** -33", "computation_power_bound", "Evaluator.evaluate: abs(exponent) <= 32")
refuses("fractional-power", "4 ** 0.5", "computation_power_bound",
        "Evaluator.evaluate: exponent == exponent.to_integral_value()")
evaluates("not", "not True")
refuses("not-non-boolean", "not 1", "computation_boolean_required",
        "Evaluator.evaluate: boolean() requires type(item.value) is bool")
evaluates("and-false", "True and False")
evaluates("or-true", "False or True")
evaluates("and-short-circuits", "False and missing")
evaluates("or-short-circuits", "True or missing")
refuses("and-non-boolean", "1 and True", "computation_boolean_required",
        "Evaluator.evaluate: BoolOp applies boolean() to each operand")
evaluates("compare-chain", "1 < 2 <= 2")
evaluates("compare-decimal-scale-insensitive", "1 == 1.00")
evaluates("compare-strings", "'a' < 'b'")
evaluates("compare-none", "None == None")
evaluates("compare-booleans", "True != False")
evaluates("compare-chain-short-circuits", "3 < 2 < missing")
refuses("compare-type-mismatch", "1 == True", "computation_comparison_type_mismatch",
        "Evaluator.evaluate: type(a) is type(b)")
refuses("compare-unordered-booleans", "True < False", "computation_ordered_value_required",
        "Evaluator.evaluate: ordering requires Decimal or str")
refuses("compare-unordered-none", "None <= None", "computation_ordered_value_required",
        "Evaluator.evaluate: ordering requires Decimal or str")
evaluates("conditional-is-lazy", "1 if True else missing")
refuses("conditional-non-boolean", "1 if 1 else 2", "computation_boolean_required",
        "Evaluator.evaluate: IfExp applies boolean() to the test")
evaluates("min-max", "min(2, 3) + max(4, 1)")
evaluates("min-args-at-limit", ARGS_16)
evaluates("abs", "abs(-4.5)")
evaluates("clamp-above", "clamp(12, 0, 10)")
evaluates("clamp-equal-bounds", "clamp(7, 3, 3)")
refuses("min-boolean", "min(True, 1)", "computation_decimal_required",
        "Evaluator.evaluate: registered numeric functions require Decimal arguments")
refuses("abs-arity", "abs(1, 2)", "computation_function_arity", "Evaluator.evaluate: abs requires len(args) == 1")
refuses("clamp-inverted-bounds", "clamp(1, 5, 0)", "computation_clamp_invalid",
        "Evaluator.evaluate: clamp requires args[1] <= args[2]")
refuses("clamp-arity", "clamp(1, 2)", "computation_clamp_invalid", "Evaluator.evaluate: clamp requires len(args) == 3")
evaluates("round-exact", "round(1.25, 2)")
evaluates("round-places-upper-limit", "round(1, 18)")
evaluates("round-places-lower-limit", "round(0, -18)")
refuses("round-places-over-limit", "round(1, 19)", "computation_round_invalid",
        "Evaluator.evaluate: round places <= 18")
refuses("round-places-under-limit", "round(1, -19)", "computation_round_invalid",
        "Evaluator.evaluate: round places >= -18")
refuses("round-fractional-places", "round(1, 1.5)", "computation_round_invalid",
        "Evaluator.evaluate: round places must be integral")
refuses("round-arity", "round(1)", "computation_round_invalid", "Evaluator.evaluate: round requires len(args) == 2")
refuses("round-inexact", "round(1.255, 2)", "computation_inexact",
        "Evaluator.evaluate: round quantizes under the exact-mode Inexact trap")
evaluates("round-half-even", "round(1.245, 2)", receiver=evaluator(mode="rounded"))
evaluates("round-half-up", "round(1.245, 2)", receiver=evaluator(mode="rounded", rounding="ROUND_HALF_UP"))
evaluates("decimal-strings", "decimal('0.10') + decimal('0.20')")
refuses("decimal-arity", "decimal('1', '2')", "computation_function_arity",
        "Evaluator.evaluate: decimal requires len(args) == 1")
refuses("decimal-boolean", "decimal(True)", "computation_decimal_required", "Evaluator.evaluate: decimal -> number()")
refuses("decimal-grouped", "decimal('1,000.00')", "computation_decimal_required",
        "Evaluator.evaluate: decimal -> number()")
refuses("decimal-nan", "decimal('NaN')", "computation_decimal_required", "Evaluator.evaluate: decimal -> number()")
refuses("decimal-trailing-crlf", "decimal('1\\r\\n')", "computation_decimal_required",
        "Evaluator.evaluate: decimal -> number() with NUMBER anchored by \\Z")
refuses("decimal-arabic-indic-digit", "decimal('١')", "computation_decimal_required",
        "Evaluator.evaluate: decimal -> number() with ASCII-only NUMBER")
evaluates("lookup-closed-lower-bound", "bracket_lookup('bands', 10)", receiver=new(policy(), tables=BANDS))
evaluates("lookup-open-upper-bound", "bracket_lookup('bands', 9.99)", receiver=new(policy(), tables=BANDS))
evaluates("lookup-table-at-row-limit", "bracket_lookup('full', 0)", receiver=new(policy(), tables=FULL_TABLE))
refuses("lookup-table-over-row-limit", "bracket_lookup('over', 0)", "computation_lookup_invalid",
        "Evaluator.evaluate: bracket_lookup requires len(table) <= 128", receiver=new(policy(), tables=OVERFULL_TABLE))
refuses("lookup-empty-table", "bracket_lookup('empty', 0)", "computation_lookup_invalid",
        "Evaluator.evaluate: bracket_lookup requires 1 <= len(table)", receiver=new(policy(), tables={"empty": []}))
refuses("lookup-table-not-a-list", "bracket_lookup('bands', 0)", "computation_lookup_invalid",
        "Evaluator.evaluate: bracket_lookup requires type(table) is list",
        receiver=new(policy(), tables={"bands": {"lower": "0"}}))
refuses("lookup-outside-bounds", "bracket_lookup('bands', -1)", "computation_lookup_outside_bounds",
        "Evaluator.evaluate: raise ComputationInvalid('computation_lookup_outside_bounds')",
        receiver=new(policy(), tables=BANDS))
refuses("lookup-unknown-table", "bracket_lookup('nope', 1)", "computation_lookup_invalid",
        "Evaluator.evaluate: bracket_lookup requires args[0].value in self.tables",
        receiver=new(policy(), tables=BANDS))
refuses("lookup-arity", "bracket_lookup('bands')", "computation_lookup_invalid",
        "Evaluator.evaluate: bracket_lookup requires len(args) == 2", receiver=new(policy(), tables=BANDS))
refuses("lookup-non-string-name", "bracket_lookup(1, 1)", "computation_lookup_invalid",
        "Evaluator.evaluate: bracket_lookup requires type(args[0].value) is str", receiver=new(policy(), tables=BANDS))
refuses("lookup-row-missing-upper", "bracket_lookup('bad', 0)", "'upper'",
        "Evaluator.evaluate: bracket_lookup reads row['upper'] unguarded (KeyError is the frozen refusal)",
        receiver=new(policy(), tables={"bad": [{"lower": "0", "value": "1"}]}), raises="KeyError")
evaluates("field-lineage", "record.active and record.amount >= 10", ENV)
evaluates("subscript-field", "record['amount'] + amount", ENV)
evaluates("list-index", "record.items[1]", ENV)
evaluates("string-with-crlf", "record.note == 'a\\r\\nb'", ENV)
evaluates("string-order-is-code-point", "record.name < 'café'", ENV)
refuses("list-index-out-of-range", "record.items[2]", "computation_index_invalid",
        "Evaluator.evaluate: data_field requires 0 <= index < len(raw)", ENV)
refuses("list-index-negative", "record.items[-1]", "computation_index_invalid",
        "Evaluator.evaluate: data_field requires 0 <= index", ENV)
refuses("list-index-fractional", "record.items[0.5]", "computation_index_invalid",
        "Evaluator.evaluate: data_field requires an integral index", ENV)
refuses("field-missing", "record.nope", "computation_field_missing",
        "Evaluator.evaluate: data_field requires key in raw", ENV)
refuses("private-key-by-subscript", "record['_secret']", "computation_field_missing",
        "Evaluator.evaluate: data_field requires not key.startswith('_')", ENV)
refuses("non-string-key", "record[1]", "computation_field_missing",
        "Evaluator.evaluate: data_field requires type(key) is str for a dict", ENV)
refuses("field-of-a-number", "amount.x", "computation_data_field_required",
        "Evaluator.evaluate: data_field raises for anything but dict or list", ENV)
refuses("variable-missing", "missing + 1", "computation_variable_missing",
        "Evaluator.evaluate: require(node.id in environment)")
refuses("overflow", "9e200 * 9e200", "computation_inexact",
        "Evaluator.numeric: reason is computation_inexact when the Inexact flag is set")
refuses("underflow", "1e-200 * 1e-100", "computation_arithmetic_failed",
        "Evaluator.__post_init__: Emin=-MAX_EXPONENT with Subnormal trapped")
refuses("division-by-zero", "1 / 0", "computation_arithmetic_failed",
        "Evaluator.numeric: except decimal.DecimalException -> computation_arithmetic_failed")
refuses("result-exponent-bound", "1.5e-128 * 1e-128", "computation_number_bound",
        "Evaluator.numeric: number(operation(...)) bounds the result's exponent")
evaluates("rounded-division", "1 / 3", receiver=evaluator(mode="rounded", precision=8))
evaluates("string-literal", "'héllo'")
evaluates("null-literal", "None")
evaluates("nodes-at-limit", AND_253)
evaluates("depth-at-limit", NOT_23)
refuses("nodes-over-limit", AND_254, "computation_expression_bound", "Evaluator.evaluate: tree = parse(expression)")
evaluates("budget-at-limit", "1 + 2", receiver=new(policy(), budget=obj("Budget", remaining=4)))
refuses("budget-one-short", "1 + 2", "computation_operation_bound",
        "Evaluator.numeric: self.budget.tick() charges the arithmetic step",
        receiver=new(policy(), budget=obj("Budget", remaining=3)))
refuses("budget-empty", "1", "computation_operation_bound", "Evaluator.evaluate: walk() calls self.budget.tick()",
        receiver=new(policy(), budget=obj("Budget", remaining=0)))
refuses("lookup-budget", "bracket_lookup('full', 0)", "computation_operation_bound",
        "Evaluator.evaluate: bracket_lookup ticks once per row", receiver=new(policy(), tables=FULL_TABLE,
                                                                            budget=obj("Budget", remaining=100)))
refuses("dunder-import", "__import__('os').system('echo forbidden')", "computation_expression_call_forbidden",
        "parse: a Call is checked before its children, and its func is an Attribute, not a Name")
refuses("dunder-subscript", "record['__class__']", "computation_field_missing",
        "Evaluator.evaluate: data_field requires not key.startswith('_')", ENV)
