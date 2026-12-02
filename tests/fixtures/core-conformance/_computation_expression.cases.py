"""Conformance cases for ``_computation_expression``: inputs and the intended outcome of each.

A value case names no value; capture stores what the basis returns. A refusal case
names the class reference and message it expects and, as ``guard``, a fragment quoted
verbatim from the stem that must break for the vector to go red. Comments say why an
input was chosen where another check would otherwise refuse it as well.
"""

from decimal import Decimal

from tests._conformance_cases import Cases, new, obj

CASES = Cases("_computation_expression", module="tests/test_core_conformance_computation.py")
INVALID = "stem.ComputationInvalid"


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
ENV = {"record": RECORD, "amount": value(Decimal("3"), "source:/three"),
       "keyed": value({Decimal("1"): Decimal("5")}, "source:/keyed"), "listed": value([Decimal("1")], "source:/listed")}
LINEAGE = {"a": value(Decimal("1"), "a"), "b": value(Decimal("2"), "b"), "c": value(True, "c"),
           "t": value(True, "t"), "f": value(False, "f"), "i": value(Decimal("0"), "i"),
           "xs": value([Decimal("7")], "xs"), "s": value("1.5", "s"), "p": value(Decimal("2"), "p"),
           "lo": value(Decimal("0"), "lo"), "hi": value(Decimal("5"), "hi")}
ONE_ROW = {"t": [{"lower": "0", "upper": None, "value": "1"}]}
AND_253 = " and ".join(["True"] * 253)  # Expression + BoolOp + And + 253 constants = 256 nodes
AND_254 = " and ".join(["True"] * 254)
NOT_23 = "not " * 23 + "True"  # deepest node at depth 24
NOT_24 = "not " * 24 + "True"
ARGS_16 = "min(" + ", ".join(str(n) for n in range(16, 0, -1)) + ")"
ARGS_17 = "min(" + ", ".join(str(n) for n in range(17, 0, -1)) + ")"
STRING_1024 = "'" + "é" * 512 + "'"  # a 1,024-byte literal in a 1,026-byte expression
STRING_1025 = "'" + "é" * 512 + "a'"

FINAL_TYPE = 'require(type(value) is decimal.Decimal and value.is_finite(), "computation_decimal_required")'
ALLOWED = 'require(isinstance(node, allowed), "computation_expression_node_forbidden")'
REASON = 'reason = "computation_inexact" if self.context.flags[decimal.Inexact] else "computation_arithmetic_failed"'
TRAPS = "self.context.traps[signal] = signal not in {decimal.Rounded, decimal.Inexact}"
FIELD = 'require(type(key) is str and key in raw and not key.startswith("_"), "computation_field_missing")'
LITERAL = 'require(type(node.value) in {int, float, str, bool, type(None)}, "computation_expression_literal_invalid")'

# ----------------------------------------------------------------------------- constants
for name in ("MAX_EXPRESSION_BYTES", "MAX_AST_NODES", "MAX_AST_DEPTH", "MAX_DIGITS", "MAX_EXPONENT",
             "MAX_OPERATIONS", "FUNCTIONS", "ROUNDINGS", "NUMBER", "NAME"):
    CASES.constant(name)

CASES.exclude("ComputationInvalid", "exception-class: every refusal vector records its class reference and MRO")
CASES.exclude("Evaluator.numeric", "covered-through: Evaluator.add, Evaluator.divide, Evaluator.render and "
              "Evaluator.evaluate call it; its operation argument is a bound decimal.Context method")

# ----------------------------------------------------------------------------- require
CASES.value("require", "true-condition", args=[True, "computation_example"])
CASES.value("require", "truthy-non-boolean", args=[1, "computation_example"])
CASES.refusal("require", "false-condition", args=[False, "computation_example"], raises=INVALID,
              message="computation_example", guard="if not condition:")
CASES.refusal("require", "falsy-empty-list", args=[[], "computation_example"], raises=INVALID,
              message="computation_example", guard="if not condition:")
CASES.refusal("require", "reason-kept-verbatim", args=[0, "ré\r\n\t \ud800"], raises=INVALID,
              message="ré\r\n\t \ud800", guard="raise ComputationInvalid(reason)\n")

# ----------------------------------------------------------------------------- number
CASES.value("number", "int-zero", args=[0])
CASES.value("number", "int-negative", args=[-42])
CASES.value("number", "int-at-digit-limit", args=[10**128 - 1])
# Without the bit-length bound, str() of a 5,000-digit integer raises ValueError first.
CASES.refusal("number", "int-over-bit-length", args=[10**5000], raises=INVALID, message="computation_number_bound",
              guard="value.bit_length() <= 426")
CASES.refusal("number", "bool", args=[True], raises=INVALID, message="computation_decimal_required", guard=FINAL_TYPE)
CASES.refusal("number", "float", args=[0.1], raises=INVALID, message="computation_decimal_required", guard=FINAL_TYPE)
CASES.refusal("number", "none", args=[None], raises=INVALID, message="computation_decimal_required", guard=FINAL_TYPE)
CASES.refusal("number", "bytes", args=[b"1"], raises=INVALID, message="computation_decimal_required", guard=FINAL_TYPE)
CASES.value("number", "str-keeps-exponent", args=["1.50"])
CASES.value("number", "str-signed-fraction", args=["+.5"])
CASES.value("number", "str-trailing-dot", args=["5."])
CASES.value("number", "str-negative-zero", args=["-0.00"])
CASES.value("number", "str-exponent-at-limit", args=["1e256"])
CASES.value("number", "str-negative-exponent-at-limit", args=["1e-256"])
CASES.value("number", "str-exponent-padded-three-digits", args=["1e001"])
CASES.value("number", "str-leading-zero-digits-at-limit", args=["0" * 127 + "1"])
# Only the text exponent is out of range: the decimal 1E+255 is within every other bound.
CASES.refusal("number", "str-exponent-over-limit", args=["0.01e257"], raises=INVALID,
              message="computation_number_bound", guard="abs(int(exponent[0])) <= MAX_EXPONENT")
CASES.refusal("number", "str-exponent-four-digits", args=["1e0001"], raises=INVALID,
              message="computation_number_bound", guard='len(exponent[0].lstrip("+-")) <= 3')
CASES.value("number", "str-digits-at-limit", args=["9" * 128])
# Leading zeros count as text digits but vanish from the decimal, so only the text bound refuses.
CASES.refusal("number", "str-digits-over-limit", args=["0" * 128 + "1"], raises=INVALID,
              message="computation_number_bound", guard="sum(char.isdigit() for char in coefficient) <= MAX_DIGITS")
CASES.refusal("number", "str-length-at-limit", args=["0" * 279 + "1"], raises=INVALID,
              message="computation_number_bound", guard="sum(char.isdigit() for char in coefficient) <= MAX_DIGITS")
CASES.refusal("number", "str-length-over-limit", args=["0" * 280 + "1"], raises=INVALID,
              message="computation_decimal_required", guard="len(value) <= 280")
CASES.value("number", "str-adjusted-at-limit", args=["1.5e256"])
CASES.refusal("number", "str-adjusted-over-limit", args=["15e256"], raises=INVALID, message="computation_number_bound",
              guard="abs(value.adjusted()) <= MAX_EXPONENT")
for slug, text in (("str-hex", "0x10"), ("str-underscore", "1_000"), ("str-nan", "NaN"), ("str-leading-space", " 1"),
                   ("str-trailing-lf", "1\n"), ("str-trailing-crlf", "1\r\n"), ("str-arabic-indic-digit", "١"),
                   ("str-fullwidth-digit", "１"), ("str-lone-surrogate", "\ud800")):
    CASES.refusal("number", slug, args=[text], raises=INVALID, message="computation_decimal_required",
                  guard="NUMBER.fullmatch(value) is not None")
CASES.value("number", "decimal-passthrough", args=[Decimal("-0.000")])
CASES.refusal("number", "decimal-nan", args=[Decimal("NaN")], raises=INVALID, message="computation_decimal_required",
              guard="value.is_finite()")
CASES.refusal("number", "decimal-negative-infinity", args=[Decimal("-Infinity")], raises=INVALID,
              message="computation_decimal_required", guard="value.is_finite()")
CASES.refusal("number", "decimal-digits-over-limit", args=[Decimal("1" * 129)], raises=INVALID,
              message="computation_number_bound", guard="len(parts.digits) <= MAX_DIGITS")
CASES.refusal("number", "decimal-exponent-over-limit", args=[Decimal("1.2E-256")], raises=INVALID,
              message="computation_number_bound", guard="abs(parts.exponent) <= MAX_EXPONENT")
CASES.refusal("number", "decimal-adjusted-over-limit", args=[Decimal("12E+256")], raises=INVALID,
              message="computation_number_bound", guard="abs(value.adjusted()) <= MAX_EXPONENT")

# ----------------------------------------------------------------------------- decimal_text
for slug, raw in (("negative-zero", Decimal("-0.00")), ("trailing-zeros", Decimal("1.500")),
                  ("integer-trailing-zeros", Decimal("100")), ("positive-exponent", Decimal("1E+2")),
                  ("plain-at-digit-limit", Decimal("1E+127")), ("scientific-over-digit-limit", Decimal("1E+128")),
                  ("small-plain-at-digit-limit", Decimal("1E-127")), ("small-scientific", Decimal("1E-128")),
                  ("negative-scientific-trims-zeros", Decimal("-1.20E+200")), ("int-input", 7), ("str-input", "2.50")):
    CASES.value("decimal_text", slug, args=[raw])
CASES.refusal("decimal_text", "nan", args=[Decimal("NaN")], raises=INVALID, message="computation_decimal_required",
              guard="value = number(value)")
CASES.refusal("decimal_text", "float", args=[1.0], raises=INVALID, message="computation_decimal_required",
              guard="value = number(value)")

# ----------------------------------------------------------------------------- parse
CASES.value("parse", "simple", args=["1 + 2"])
CASES.value("parse", "crlf-inside-parentheses", args=["(1 +\r\n 2)"])
CASES.value("parse", "tab-and-form-feed", args=["1\t+\x0c2"])
CASES.value("parse", "bytes-at-limit", args=["1" + " " * 4095])
CASES.value("parse", "multibyte-at-byte-limit", args=[STRING_1024 + " " * (4096 - 1026)])
CASES.value("parse", "name-at-length-limit", args=["a" + "b" * 63])
CASES.value("parse", "call-args-at-limit", args=[ARGS_16])
CASES.value("parse", "string-literal-at-byte-limit", args=[STRING_1024])
INVALID_SYNTAX = "except (ValueError, SyntaxError, RecursionError):"
for slug, text in (("newline-outside-brackets", "1 +\n 2"), ("null-byte", "1\x00"), ("byte-order-mark", "﻿1")):
    CASES.refusal("parse", slug, args=[text], raises=INVALID, message="computation_expression_invalid",
                  guard=INVALID_SYNTAX)
for slug, text in (("empty", ""), ("whitespace-only", "\r\n\t "), ("unicode-whitespace-only", "　 ")):
    CASES.refusal("parse", slug, args=[text], raises=INVALID, message="computation_expression_bound",
                  guard="bool(expression.strip())")
CASES.refusal("parse", "not-a-string", args=[b"1"], raises=INVALID, message="computation_expression_bound",
              guard="type(expression) is str")
BYTES = 'len(expression.encode("utf-8")) <= MAX_EXPRESSION_BYTES'
CASES.refusal("parse", "bytes-over-limit", args=["1" + " " * 4096], raises=INVALID,
              message="computation_expression_bound", guard=BYTES)
CASES.refusal("parse", "multibyte-over-byte-limit", args=[STRING_1024 + " " * (4097 - 1026)], raises=INVALID,
              message="computation_expression_bound", guard=BYTES)
CASES.refusal("parse", "lone-surrogate", args=["\ud800"], raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 0: surrogates not allowed",
              guard=BYTES)
CASES.refusal("parse", "nodes-over-limit", args=[AND_254], raises=INVALID, message="computation_expression_bound",
              guard="count <= MAX_AST_NODES")
CASES.refusal("parse", "depth-over-limit", args=[NOT_24], raises=INVALID, message="computation_expression_bound",
              guard="depth <= MAX_AST_DEPTH")
for slug, text in (("list-node", "[1]"), ("walrus", "(x := 1)"), ("f-string", "f'{1}'"), ("modulo", "7 % 2"),
                   ("floor-division", "7 // 2"), ("bare-lambda", "lambda: 1"), ("membership", "'a' in 'ab'"),
                   ("identity", "None is None"), ("tuple", "(1, 2)"), ("slice", "x[1:2]"), ("starred", "min(*x)"),
                   ("bit-or", "1 | 2"), ("bit-and", "1 & 2"), ("left-shift", "1 << 2")):
    CASES.refusal("parse", slug, args=[text], raises=INVALID, message="computation_expression_node_forbidden",
                  guard=ALLOWED)
CASES.refusal("parse", "lambda-call", args=["(lambda: 1)()"], raises=INVALID,
              message="computation_expression_call_forbidden", guard="isinstance(node.func, ast.Name)")
NAME_CHECK = 'require(NAME.fullmatch(node.id) is not None, "computation_expression_name_invalid")'
for slug, text in (("name-over-length-limit", "a" + "b" * 64), ("name-leading-underscore", "_x"),
                   ("name-non-ascii", "café")):
    CASES.refusal("parse", slug, args=[text], raises=INVALID, message="computation_expression_name_invalid",
                  guard=NAME_CHECK)
CASES.refusal("parse", "dunder-attribute", args=["x.__class__"], raises=INVALID,
              message="computation_expression_field_invalid",
              guard='require(NAME.fullmatch(node.attr) is not None, "computation_expression_field_invalid")')
CASES.refusal("parse", "unregistered-function", args=["len(1)"], raises=INVALID,
              message="computation_expression_call_forbidden", guard="node.func.id in FUNCTIONS")
CASES.refusal("parse", "keyword-argument", args=["min(1, key=2)"], raises=INVALID,
              message="computation_expression_call_forbidden", guard="and not node.keywords")
for slug, text in (("call-without-arguments", "min()"), ("call-args-over-limit", ARGS_17)):
    CASES.refusal("parse", slug, args=[text], raises=INVALID, message="computation_expression_call_forbidden",
                  guard="1 <= len(node.args) <= 16")
for slug, text in (("bytes-literal", "b'1'"), ("complex-literal", "1j"), ("ellipsis-literal", "...")):
    CASES.refusal("parse", slug, args=[text], raises=INVALID, message="computation_expression_literal_invalid",
                  guard=LITERAL)
CASES.refusal("parse", "number-literal-over-bound", args=["1e257"], raises=INVALID, message="computation_number_bound",
              guard="number(ast.get_source_segment(expression, node))")
CASES.refusal("parse", "hex-literal", args=["0x10"], raises=INVALID, message="computation_decimal_required",
              guard="number(ast.get_source_segment(expression, node))")
CASES.refusal("parse", "string-literal-over-byte-limit", args=[STRING_1025], raises=INVALID,
              message="computation_string_bound", guard='len(node.value.encode("utf-8")) <= 1024')
CASES.refusal("parse", "string-literal-escaped-surrogate", args=["'\\ud800'"], raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 0: surrogates not allowed",
              guard='len(node.value.encode("utf-8")) <= 1024')

# ----------------------------------------------------------------------------- references
for slug, text in (("names-and-fields", "record.amount + other.x.y + min(a, 1)"), ("subscript-base", "record['k'].x"),
                   ("constants-only", "1 + 2"), ("crlf-inside-parentheses", "(a +\r\n b)"),
                   ("function-name-is-not-a-reference", "abs(x)"), ("nodes-at-limit", AND_253),
                   ("depth-at-limit", NOT_23)):
    CASES.value("references", slug, args=[text])
CASES.refusal("references", "parse-refusal", args=[""], raises=INVALID, message="computation_expression_bound",
              guard="tree = parse(expression)")

# ----------------------------------------------------------------------------- arithmetic_policy
CASES.value("arithmetic_policy", "exact-default", args=[policy()])
CASES.value("arithmetic_policy", "key-order-preserved",
            args=[{"rounding": "ROUND_05UP", "scale": 18, "precision": 128, "mode": "rounded"}])
CASES.value("arithmetic_policy", "precision-lower-limit", args=[policy(precision=8, scale=0)])
for slug, changes, message, guard in (
        ("precision-below-limit", {"precision": 7}, "computation_precision_invalid", '8 <= value["precision"]'),
        ("precision-over-limit", {"precision": 129}, "computation_precision_invalid",
         'value["precision"] <= MAX_DIGITS'),
        # True passes the type check's absence and still fails the range (it is 1).
        ("precision-bool", {"precision": True}, "computation_precision_invalid", '8 <= value["precision"]'),
        ("precision-float", {"precision": 64.0}, "computation_precision_invalid", 'type(value["precision"]) is int'),
        ("precision-string", {"precision": "64"}, "computation_precision_invalid", 'type(value["precision"]) is int'),
        ("scale-negative", {"scale": -1}, "computation_scale_invalid", '0 <= value["scale"] <= 18'),
        ("scale-over-limit", {"scale": 19}, "computation_scale_invalid", '0 <= value["scale"] <= 18'),
        ("scale-bool", {"scale": False}, "computation_scale_invalid", 'type(value["scale"]) is int'),
        ("extra-key", {"extra": 1}, "computation_arithmetic_invalid",
         'set(value) == {"mode", "precision", "scale", "rounding"}'),
        ("mode-unknown", {"mode": "fast"}, "computation_arithmetic_invalid", 'value["mode"] in {"exact", "rounded"}'),
        ("rounding-unknown", {"rounding": "ROUND_HALF_ODD"}, "computation_arithmetic_invalid",
         'value["rounding"] in ROUNDINGS')):
    CASES.refusal("arithmetic_policy", slug, args=[policy(**changes)], raises=INVALID, message=message, guard=guard)
CASES.refusal("arithmetic_policy", "missing-key", args=[{"mode": "exact", "precision": 64, "scale": None}],
              raises=INVALID, message="computation_arithmetic_invalid",
              guard='set(value) == {"mode", "precision", "scale", "rounding"}')
CASES.refusal("arithmetic_policy", "not-a-dict", args=[[("mode", "exact")]], raises=INVALID,
              message="computation_arithmetic_invalid", guard="type(value) is dict")

# ----------------------------------------------------------------------------- Value and Budget
CASES.value("Value", "defaults", args=[Decimal("1")])
CASES.value("Value", "all-fields", args=["text", frozenset({"b", "a"}), True])
CASES.value("Budget", "defaults")
CASES.value("Budget", "custom", kwargs={"remaining": 3, "consumed": 1})
CASES.value("Budget.tick", "one", receiver=new(remaining=1))
CASES.value("Budget.tick", "several-to-zero", args=[5], receiver=new(remaining=5))
CASES.value("Budget.tick", "zero-amount-at-zero", args=[0], receiver=new(remaining=0))
CASES.refusal("Budget.tick", "over-budget-after-charging", args=[2], receiver=new(remaining=1), raises=INVALID,
              message="computation_operation_bound", guard="self.remaining >= 0")

# ----------------------------------------------------------------------------- Evaluator construction
CASES.value("Evaluator", "default-budget", args=[policy()])
CASES.value("Evaluator", "with-tables-and-budget", args=[policy(mode="rounded", scale=2)],
            kwargs={"tables": BANDS, "budget": obj("Budget", remaining=9)})
CASES.refusal("Evaluator", "invalid-policy", args=[policy(precision=7)], raises=INVALID,
              message="computation_precision_invalid", guard="self.policy = arithmetic_policy(self.policy)")

# ----------------------------------------------------------------------------- Evaluator.add / divide
CASES.value("Evaluator.add", "joins-lineage-and-rounded",
            args=[value(Decimal("0.1"), "a"), value(Decimal("0.2"), "b", rounded=True)], receiver=evaluator())
CASES.value("Evaluator.add", "rounded-mode-discloses-rounding",
            args=[value(Decimal("1")), value(Decimal("0.000000001"))], receiver=evaluator(mode="rounded", precision=8))
CASES.refusal("Evaluator.add", "inexact-in-exact-mode", args=[value(Decimal("1")), value(Decimal("0.000000001"))],
              receiver=evaluator(precision=8), raises=INVALID, message="computation_inexact",
              guard='self.context.traps[decimal.Inexact] = self.policy["mode"] == "exact"')
CASES.refusal("Evaluator.add", "non-decimal-operand", args=[value(True), value(Decimal("1"))],
              receiver=evaluator(), raises=INVALID, message="computation_decimal_required",
              guard="number(item.value) for item in values")
CASES.refusal("Evaluator.add", "overflow", args=[value(Decimal("9E+256")), value(Decimal("9E+256"))],
              receiver=evaluator(), raises=INVALID, message="computation_inexact", guard=REASON)
CASES.refusal("Evaluator.add", "budget-exhausted", args=[value(Decimal("1")), value(Decimal("1"))],
              receiver=new(policy(), budget=obj("Budget", remaining=0)), raises=INVALID,
              message="computation_operation_bound", guard="self.budget.tick()")
CASES.value("Evaluator.divide", "exact", args=[value(Decimal("1"), "x"), value(Decimal("8"), "y")],
            receiver=evaluator())
CASES.value("Evaluator.divide", "rounded", args=[value(Decimal("1")), value(Decimal("3"))],
            receiver=evaluator(mode="rounded", precision=8))
CASES.refusal("Evaluator.divide", "inexact", args=[value(Decimal("1")), value(Decimal("3"))], receiver=evaluator(),
              raises=INVALID, message="computation_inexact", guard=REASON)
CASES.refusal("Evaluator.divide", "by-zero", args=[value(Decimal("1")), value(Decimal("0"))], receiver=evaluator(),
              raises=INVALID, message="computation_arithmetic_failed", guard=REASON)

# ----------------------------------------------------------------------------- Evaluator.render
CASES.value("Evaluator.render", "decimal-without-scale",
            args=[value(Decimal("1.50"), "z", "a", "m", "b", "y", "c", "x", "d")], receiver=evaluator())
CASES.value("Evaluator.render", "decimal-with-scale", args=[value(Decimal("1.5"))], receiver=evaluator(scale=2))
CASES.value("Evaluator.render", "decimal-scale-rounds", args=[value(Decimal("0.33333333"), rounded=True)],
            receiver=evaluator(mode="rounded", scale=2))
CASES.value("Evaluator.render", "display-rounding-is-disclosed", args=[value(Decimal("0.335"))],
            receiver=evaluator(mode="rounded", scale=2))
CASES.value("Evaluator.render", "decimal-scientific", args=[value(Decimal("1E+200"))], receiver=evaluator())
CASES.refusal("Evaluator.render", "scale-inexact-in-exact-mode", args=[value(Decimal("1.255"))],
              receiver=evaluator(scale=2), raises=INVALID, message="computation_inexact",
              guard="display = self.numeric(self.context.quantize, value, Value(quantum))")
CASES.value("Evaluator.render", "string-with-line-endings", args=[value("héllo\r\n", "s")], receiver=evaluator())
CASES.value("Evaluator.render", "boolean", args=[value(False)], receiver=evaluator())
CASES.value("Evaluator.render", "null", args=[value(None)], receiver=evaluator())
SCALAR = 'require(type(raw) in {str, bool, type(None)}, "computation_scalar_required")'
CASES.refusal("Evaluator.render", "int-raw", args=[value(5)], receiver=evaluator(), raises=INVALID,
              message="computation_scalar_required", guard=SCALAR)
CASES.refusal("Evaluator.render", "dict-raw", args=[value({})], receiver=evaluator(), raises=INVALID,
              message="computation_scalar_required", guard=SCALAR)


# ----------------------------------------------------------------------------- Evaluator.evaluate
def evaluates(slug, expression, environment=None, receiver=None):
    CASES.value("Evaluator.evaluate", slug, args=[expression, environment or {}], receiver=receiver or evaluator())


def refuses(slug, expression, message, guard, environment=None, receiver=None, raises=INVALID):
    CASES.refusal("Evaluator.evaluate", slug, args=[expression, environment or {}], receiver=receiver or evaluator(),
                  raises=raises, message=message, guard=guard)


POWER = "exponent == exponent.to_integral_value() and abs(exponent) <= 32"
BOOLEAN = 'require(type(item.value) is bool, "computation_boolean_required")'
COMPARE = "type(a) in {decimal.Decimal, str, bool, type(None)}"
ORDERED = 'require(type(a) in {decimal.Decimal, str}, "computation_ordered_value_required")'
ROUND = "-18 <= args[1].value <= 18"
LOOKUP = 'require(len(args) == 2 and type(args[0].value) is str and args[0].value in self.tables'
TABLE = "require(type(table) is list and 1 <= len(table) <= 128"
INDEX = 'require(index == index.to_integral_value() and 0 <= index < len(raw), "computation_index_invalid")'

evaluates("decimal-sum", "0.1 + 0.2")
evaluates("precedence", "1.25 * 8 - 3")
evaluates("division", "10 / 8")
evaluates("large-integer", "9007199254740993 + 1")
evaluates("crlf-inside-parentheses", "(1 +\r\n 2)")
evaluates("unary", "-(1.50) + +2")
evaluates("power-at-limit", "2 ** 32")
evaluates("negative-power-at-limit", "2 ** -32")
evaluates("integral-decimal-exponent", "2 ** 2.0")
refuses("power-over-limit", "2 ** 33", "computation_power_bound", POWER)
refuses("negative-power-over-limit", "2 ** -33", "computation_power_bound", POWER)
refuses("fractional-power", "4 ** 0.5", "computation_power_bound", POWER)
evaluates("not", "not True")
refuses("not-non-boolean", "not 1", "computation_boolean_required", BOOLEAN)
evaluates("and-false", "True and False")
evaluates("or-true", "False or True")
evaluates("and-short-circuits", "False and missing")
evaluates("or-short-circuits", "True or missing")
refuses("and-non-boolean", "1 and True", "computation_boolean_required", BOOLEAN)
evaluates("compare-chain", "1 < 2 <= 2")
evaluates("compare-decimal-scale-insensitive", "1 == 1.00")
evaluates("compare-strings", "'a' < 'b'")
evaluates("compare-none", "None == None")
evaluates("compare-booleans", "True != False")
evaluates("compare-chain-short-circuits", "3 < 2 < missing")
refuses("compare-type-mismatch", "1 == True", "computation_comparison_type_mismatch", "type(a) is type(b)")
refuses("compare-unordered-type", "listed == listed", "computation_comparison_type_mismatch", COMPARE, ENV)
refuses("compare-unordered-booleans", "True < False", "computation_ordered_value_required", ORDERED)
refuses("compare-unordered-none", "None <= None", "computation_ordered_value_required", ORDERED)
evaluates("conditional-is-lazy", "1 if True else missing")
refuses("conditional-non-boolean", "1 if 1 else 2", "computation_boolean_required", BOOLEAN)
evaluates("min-max", "min(2, 3) + max(4, 1)")
evaluates("min-args-at-limit", ARGS_16)
evaluates("abs", "abs(-4.5)")
evaluates("clamp-above", "clamp(12, 0, 10)")
evaluates("clamp-equal-bounds", "clamp(7, 3, 3)")
refuses("min-boolean", "min(True, 1)", "computation_decimal_required",
        'require(all(type(arg.value) is decimal.Decimal for arg in args), "computation_decimal_required")')
refuses("abs-arity", "abs(1, 2)", "computation_function_arity", 'require(len(args) == 1, "computation_function_arity")')
refuses("clamp-inverted-bounds", "clamp(1, 5, 0)", "computation_clamp_invalid", "args[1].value <= args[2].value")
refuses("clamp-arity", "clamp(1, 2)", "computation_clamp_invalid", "require(len(args) == 3")
evaluates("round-exact", "round(1.25, 2)")
evaluates("round-places-upper-limit", "round(1, 18)")
evaluates("round-places-lower-limit", "round(0, -18)")
refuses("round-places-over-limit", "round(1, 19)", "computation_round_invalid", ROUND)
refuses("round-places-under-limit", "round(1, -19)", "computation_round_invalid", ROUND)
refuses("round-fractional-places", "round(1, 1.5)", "computation_round_invalid",
        "args[1].value == args[1].value.to_integral_value()")
refuses("round-arity", "round(1)", "computation_round_invalid",
        "require(len(args) == 2 and args[1].value == args[1].value.to_integral_value()")
refuses("round-inexact", "round(1.255, 2)", "computation_inexact",
        "result = self.numeric(self.context.quantize, args[0], Value(quantum))")
evaluates("round-half-even", "round(1.245, 2)", receiver=evaluator(mode="rounded"))
evaluates("round-half-up", "round(1.245, 2)", receiver=evaluator(mode="rounded", rounding="ROUND_HALF_UP"))
evaluates("decimal-strings", "decimal('0.10') + decimal('0.20')")
refuses("decimal-arity", "decimal('1', '2')", "computation_function_arity",
        'require(len(args) == 1, "computation_function_arity")')
for slug, text in (("decimal-boolean", "decimal(True)"), ("decimal-grouped", "decimal('1,000.00')"),
                   ("decimal-nan", "decimal('NaN')"), ("decimal-trailing-crlf", "decimal('1\\r\\n')"),
                   ("decimal-arabic-indic-digit", "decimal('١')")):
    refuses(slug, text, "computation_decimal_required", "return combine(number(args[0].value), *args)")
evaluates("lookup-closed-lower-bound", "bracket_lookup('bands', 10)", receiver=new(policy(), tables=BANDS))
evaluates("lookup-open-upper-bound", "bracket_lookup('bands', 9.99)", receiver=new(policy(), tables=BANDS))
evaluates("lookup-table-at-row-limit", "bracket_lookup('full', 0)", receiver=new(policy(), tables=FULL_TABLE))
refuses("lookup-table-over-row-limit", "bracket_lookup('over', 0)", "computation_lookup_invalid", TABLE,
        receiver=new(policy(), tables=OVERFULL_TABLE))
refuses("lookup-empty-table", "bracket_lookup('empty', 0)", "computation_lookup_invalid", TABLE,
        receiver=new(policy(), tables={"empty": []}))
refuses("lookup-table-not-a-list", "bracket_lookup('bands', 0)", "computation_lookup_invalid", TABLE,
        receiver=new(policy(), tables={"bands": {"lower": "0"}}))
refuses("lookup-outside-bounds", "bracket_lookup('bands', -1)", "computation_lookup_outside_bounds",
        'raise ComputationInvalid("computation_lookup_outside_bounds")', receiver=new(policy(), tables=BANDS))
for slug, text in (("lookup-unknown-table", "bracket_lookup('nope', 1)"), ("lookup-arity", "bracket_lookup('bands')"),
                   ("lookup-non-string-name", "bracket_lookup(1, 1)")):
    refuses(slug, text, "computation_lookup_invalid", LOOKUP, receiver=new(policy(), tables=BANDS))
refuses("lookup-row-missing-upper", "bracket_lookup('bad', 0)", "'upper'",
        'None if row["upper"] is None else number(row["upper"])',
        receiver=new(policy(), tables={"bad": [{"lower": "0", "value": "1"}]}), raises="builtins.KeyError")
refuses("lookup-row-value-over-bound", "bracket_lookup('t', 1)", "computation_number_bound",
        'return combine(number(row["value"])',
        receiver=new(policy(), tables={"t": [{"lower": "0", "upper": None, "value": "1e999"}]}))
evaluates("field-lineage", "record.active and record.amount >= 10", ENV)
evaluates("subscript-field", "record['amount'] + amount", ENV)
evaluates("list-index", "record.items[1]", ENV)
evaluates("string-with-crlf", "record.note == 'a\\r\\nb'", ENV)
evaluates("precomposed-is-not-decomposed", "record.name == 'café'", ENV)
evaluates("string-order-is-code-point", "'é' > 'z'")
evaluates("numeric-literal-after-non-ascii", "'ééé' == 'ééé' and 10 == 10")
refuses("list-index-out-of-range", "record.items[2]", "computation_index_invalid", INDEX, ENV)
refuses("list-index-negative", "record.items[-1]", "computation_index_invalid", INDEX, ENV)
refuses("list-index-fractional", "record.items[0.5]", "computation_index_invalid", INDEX, ENV)
refuses("field-missing", "record.nope", "computation_field_missing", FIELD, ENV)
refuses("private-key-by-subscript", "record['_secret']", "computation_field_missing", 'not key.startswith("_")', ENV)
# The dict holds the key, so only the string-key check refuses (without it, startswith fails).
refuses("non-string-key", "keyed[1]", "computation_field_missing", "type(key) is str", ENV)
refuses("field-of-a-number", "amount.x", "computation_data_field_required",
        'raise ComputationInvalid("computation_data_field_required")', ENV)
refuses("variable-missing", "missing + 1", "computation_variable_missing",
        'require(node.id in environment, "computation_variable_missing")')
refuses("overflow", "9e200 * 9e200", "computation_inexact", REASON)
refuses("underflow", "1e-200 * 1e-100", "computation_arithmetic_failed", "Emin=-MAX_EXPONENT")
refuses("clamped-zero", "0e-200 * 1e-200", "computation_arithmetic_failed", TRAPS)
evaluates("large-exponent-is-not-clamped", "1e250 * 1")
refuses("flags-cleared-between-steps", "1/3 + 1/0", "computation_arithmetic_failed", "self.context.clear_flags()",
        receiver=evaluator(mode="rounded"))
refuses("division-by-zero", "1 / 0", "computation_arithmetic_failed", REASON)
refuses("result-exponent-bound", "1.5e-128 * 1e-128", "computation_number_bound",
        "result = number(operation(*[number(item.value) for item in values]))")
evaluates("rounded-division", "1 / 3", receiver=evaluator(mode="rounded", precision=8))
evaluates("string-literal", "'héllo'")
evaluates("null-literal", "None")
evaluates("nodes-at-limit", AND_253)
evaluates("depth-at-limit", NOT_23)
refuses("nodes-over-limit", AND_254, "computation_expression_bound", "tree = parse(expression)")
evaluates("budget-at-limit", "1 + 2", receiver=new(policy(), budget=obj("Budget", remaining=4)))
refuses("budget-one-short", "1 + 2", "computation_operation_bound", "self.budget.tick()",
        receiver=new(policy(), budget=obj("Budget", remaining=3)))
refuses("budget-empty", "1", "computation_operation_bound", "self.budget.tick()",
        receiver=new(policy(), budget=obj("Budget", remaining=0)))
refuses("lookup-budget", "bracket_lookup('full', 0)", "computation_operation_bound", "self.budget.tick()",
        receiver=new(policy(), tables=FULL_TABLE, budget=obj("Budget", remaining=100)))
refuses("dunder-import", "__import__('os').system('echo forbidden')", "computation_expression_call_forbidden",
        "isinstance(node.func, ast.Name)")
refuses("dunder-subscript", "record['__class__']", "computation_field_missing", 'not key.startswith("_")', ENV)
# Lineage: every input a result depends on, including conditions, indexes and places.
evaluates("lineage-through-subscript-index", "xs[i]", LINEAGE)
evaluates("lineage-through-condition", "a if c else a", LINEAGE)
evaluates("lineage-through-short-circuit", "f and t or t", LINEAGE)
evaluates("lineage-through-not", "not t", LINEAGE)
evaluates("lineage-through-decimal", "decimal(s)", LINEAGE)
evaluates("lineage-through-min", "min(a, b)", LINEAGE)
evaluates("lineage-through-clamp", "clamp(a, lo, hi)", LINEAGE)
evaluates("lineage-through-round-places", "round(a, p)", LINEAGE)
evaluates("lineage-through-lookup-target", "bracket_lookup('t', a)", LINEAGE, receiver=new(policy(), tables=ONE_ROW))
