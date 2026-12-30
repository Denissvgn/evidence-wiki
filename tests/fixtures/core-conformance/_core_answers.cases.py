"""Conformance cases for ``_core_answers``: inputs and the intended outcome of each.

``number_facts`` writes each fact as one numbered line, ``check_answer`` reads the sentences,
table rows and headings of an answer with what each cites and says where each number was found,
and ``schemas`` gives the shapes of both. Neither operation raises: a refused request is a
result with a ``refusal``, so every case is a value case and none names a guard. The inputs are
made-up sentences. Comments say why an input was chosen.
"""

from tests._conformance_cases import Cases

CASES = Cases("_core_answers")

FACTS = ["North scored 81.4 in May.", "South scored 79 in May.", "Both took 3 runs."]
MOST = (1 << 53) - 1


def facts(*given):
    """Facts ``f1``, ``f2`` and so on: a string is a fact's text, a dict its values."""
    return [{"id": f"f{number}", "text" if isinstance(item, str) else "values": item}
            for number, item in enumerate(given, 1)]


def request(operation, given, **fields):
    return {"schema_version": f"evidence-{operation.replace('_', '-')}-request/v1", "facts": given, **fields}


def numbering(given):
    return request("number_facts", given)


def answering(answer, given, calculations=()):
    return request("check_answer", given, answer=answer, calculations=list(calculations))


def calculation(result, expression, **inputs):
    """``a=(1, "81.4")``: the input ``a`` is the number 81.4 of fact 1."""
    return {"result": result, "expression": expression,
            "inputs": {name: {"fact_number": number, "number": written} for name, (number, written) in inputs.items()}}


def numbered(slug, *given):
    CASES.value("number_facts", slug, args=[numbering(facts(*given))])


def numbered_request(slug, given):
    CASES.value("number_facts", slug, args=[given])


def checked(slug, answer, given=FACTS, calculations=()):
    CASES.value("check_answer", slug, args=[answering(answer, facts(*given), calculations)])


def checked_request(slug, given):
    CASES.value("check_answer", slug, args=[given])


# ----------------------------------------------------------------------------- schemas
CASES.value("schemas", "texts-with-ranges-of-units")

# ----------------------------------------------------------------------------- number_facts: the lines
numbered("texts-numbered-in-order", *FACTS)
numbered_request("no-facts", numbering([]))
numbered("values-in-the-order-of-their-names",
         {"b": None, "a": True, "c": False, "d": -7, "B": "x", "é": 0, "e": ""})
numbered("every-line-break-becomes-a-blank",
         "a\nb\rc\r\nd\x0be\x0cf\x1cg\x1dh\x1ei\x85j\u2028k\u2029l")
numbered("run-with-a-break-becomes-one-blank", "North \t\n\n \u00a0South  and\t West")
numbered("blanks-within-stay-ends-are-stripped", " \t1\u00a0200 and 3\u2009400  left\u202f \x1f ")
numbered("line-breaks-in-names-and-values", {"a\nb": "c\rd", "e": "f\u2029"})
numbered("text-cannot-add-a-line", "North\n[9] South is best.", "West")
numbered("texts-and-values-together", "North leads.", {"model": "South", "share_pct": "40", "runs": 3})
numbered("other-scripts", "Север набрал 81,4 балла.", "北部の得点は81.4です。")

# ----------------------------------------------------------------------------- number_facts: refusals
numbered_request("request-is-not-an-object", None)
numbered_request("request-without-a-version", {})
numbered_request("request-of-another-version", {**numbering(facts("x")), "schema_version": "v0"})
numbered_request("request-without-facts", {"schema_version": "evidence-number-facts-request/v1"})
numbered_request("request-with-an-unknown-field", {**numbering(facts("x")), "answer": "x"})
numbered_request("facts-are-not-a-list", numbering("x"))
numbered_request("fact-is-not-an-object", numbering(["x"]))
numbered_request("fact-without-text-or-values", numbering([{"id": "a"}]))
numbered_request("fact-with-text-and-values", numbering([{"id": "a", "text": "x", "values": {"a": 1}}]))
numbered_request("fact-with-values-and-an-unknown-field", numbering([{"id": "a", "values": {"a": 1}, "more": 1}]))
numbered_request("fact-without-an-id", numbering([{"text": "x"}]))
numbered_request("fact-id-is-not-text", numbering([{"id": 1, "text": "x"}]))
numbered_request("fact-id-empty", numbering([{"id": "", "text": "x"}]))
numbered_request("fact-id-at-the-length-limit", numbering([{"id": "a" * 256, "text": "x"}]))
numbered_request("fact-id-over-the-length-limit", numbering([{"id": "a" * 257, "text": "x"}]))
numbered_request("fact-id-repeated", numbering(facts("x", "y") + facts("z")))
# The repeated id is named, not the blank text that comes before it.
numbered_request("repeated-id-judged-before-lines", numbering(facts("--") + facts("x")))
numbered_request("facts-at-the-count-limit", numbering([{"id": str(n), "text": "x"} for n in range(512)]))
numbered_request("facts-over-the-count-limit", numbering([{"id": str(n), "text": "x"} for n in range(513)]))
numbered("value-is-a-decimal-number", {"a": 1.5})
numbered("value-is-a-list", {"a": [1]})
numbered("whole-number-at-the-greatest", {"a": MOST})
numbered("whole-number-over-the-greatest", {"a": MOST + 1})
numbered("whole-number-at-the-least", {"a": -MOST})
numbered("whole-number-under-the-least", {"a": -MOST - 1})
numbered("values-empty", {})
numbered("values-at-the-count-limit", {f"n{n:02d}": n for n in range(64)})
numbered("values-over-the-count-limit", {f"n{n:02d}": n for n in range(65)})
numbered("value-name-empty", {"": 1})
numbered("value-name-at-the-length-limit", {"a" * 256: 1})
numbered("value-name-over-the-length-limit", {"a" * 257: 1})
numbered("value-name-with-half-a-surrogate-pair", {"\ud800": 1})
numbered("value-name-is-not-text", {1: "a"})
numbered("value-refused-by-the-first-name-in-order", {"b": [], "a/~": 1.5})
numbered("text-at-the-length-limit", "x" * 8192)
numbered("text-over-the-length-limit", "x" * 8193)
numbered("text-with-half-a-surrogate-pair", "North \ud800")
numbered("value-text-over-the-length-limit", {"a": "x" * 8193})
# The limit is one of the finished line, "a: " and the value.
numbered("value-line-at-the-length-limit", {"a": "x" * 8189})
numbered("value-line-over-the-length-limit", {"a": "x" * 8190})
numbered("line-breaks-shorten-a-line-under-the-limit", {"a": "x" + "\n" * 8190 + "y"})
numbered("text-empty", "x", "")
numbered("text-blank", "x", " \n ")
numbered("text-of-signs-only", "--- | ***")
numbered("values-without-a-letter-or-digit", {"_": "-"})
numbered("blank-line-judged-before-its-length", {"_": "-" * 8190})
numbered("first-failing-fact-is-named", "x", "--", "y", {"a": "x" * 8190})

# ----------------------------------------------------------------------------- check_answer: requests
checked_request("request-of-number-facts", numbering(facts("x")))
checked_request("request-without-an-answer",
                request("check_answer", facts("x"), calculations=[]))
checked_request("request-without-calculations", request("check_answer", facts("x"), answer="x"))
checked_request("answer-is-not-text", answering(5, facts("x")))
checked_request("calculations-are-not-a-list", request("check_answer", facts("x"), answer="x", calculations=None))
checked_request("answer-with-half-a-surrogate-pair", answering("x \udfff", facts("x")))
checked_request("facts-judged-before-the-answer", answering("1 2 " * 257, facts("x", "--")))
checked_request("repeated-fact-id", answering("x", facts("x") + facts("y")))
checked("no-facts-at-all", "North has 5 runs [1].", [])
checked("answer-at-the-length-limit", "x" * 65532 + " [1]", ["x"])
checked("answer-over-the-length-limit", "x" * 65537, ["x"])
checked("calculations-at-the-count-limit", "1 [1].", ["1"], [calculation("1", "a", a=(1, "1"))] * 64)
checked("calculations-over-the-count-limit", "1 [1].", ["1"], [calculation("1", "a", a=(1, "1"))] * 65)
checked("input-fact-number-zero", "x [1]", ["x"], [calculation("1", "a", a=(0, "1"))])
checked("input-fact-number-at-the-greatest", "x [1]", ["x"], [calculation("1", "a", a=(512, "1"))])
checked("input-fact-number-over-the-greatest", "x [1]", ["x"], [calculation("1", "a", a=(513, "1"))])
checked("calculation-without-inputs-field", "x [1]", ["x"], [{"result": "1", "expression": "a"}])
checked("calculation-input-from-a-quote", "x [1]", ["x"],
        [{"result": "1", "expression": "a", "inputs": {"a": {"evidence_index": 0, "number": "1"}}}])
checked("result-text-at-the-length-limit", "1 [1].", ["1"], [calculation("1" + " " * 127, "a", a=(1, "1"))])
checked("result-text-over-the-length-limit", "1 [1].", ["1"], [calculation("1" + " " * 128, "a", a=(1, "1"))])
checked("expression-at-the-length-limit", "1 [1].", ["1"], [calculation("1", "a" + " " * 1023, a=(1, "1"))])
checked("expression-over-the-length-limit", "1 [1].", ["1"], [calculation("1", "a" + " " * 1024, a=(1, "1"))])
checked("input-number-at-the-length-limit", "1 [1].", ["1"], [calculation("1", "a", a=(1, "1" + " " * 127))])
checked("input-number-over-the-length-limit", "1 [1].", ["1"], [calculation("1", "a", a=(1, "1" + " " * 128))])
checked("input-name-at-the-length-limit", "1 [1].", ["1"],
        [calculation("1", "a" * 64, **{"a" * 64: (1, "1")})])
checked("input-name-over-the-length-limit", "1 [1].", ["1"],
        [calculation("1", "a" * 65, **{"a" * 65: (1, "1")})])
checked("inputs-at-the-count-limit", "16 [1].", ["1"],
        [calculation("16", "+".join(f"a{n:02d}" for n in range(16)), **{f"a{n:02d}": (1, "1") for n in range(16)})])
checked("inputs-over-the-count-limit", "17 [1].", ["1"],
        [calculation("17", "+".join(f"a{n:02d}" for n in range(17)), **{f"a{n:02d}": (1, "1") for n in range(17)})])
checked("operations-at-the-count-limit", "85 [1].", ["5"], [calculation("85", "a" + "+a" * 16, a=(1, "5"))])
checked("operations-over-the-count-limit", "90 [1].", ["5"], [calculation("90", "a" + "+a" * 17, a=(1, "5"))])
# Headings need no citation, so that the result at the limit stays small.
checked("units-at-the-limit", "# a\n" * 2048, ["x"])
checked("units-over-the-limit", "# a\n" * 2049, ["x"])
# The numbers that citations name are counted, also repeated ones.
checked("cited-numbers-at-the-limit", "a [" + "1," * 16383 + "1].", ["x"])
checked("cited-numbers-over-the-limit", "a [" + "1," * 16384 + "1].", ["x"])
# A range counts with every fact between its ends.
CASES.value("check_answer", "ranges-over-the-limit-of-cited-numbers",
            args=[answering("a [1-512]\n" * 33, [{"id": str(n), "text": "x"} for n in range(512)])])
CASES.value("check_answer", "ranges-at-the-limit-of-cited-numbers",
            args=[answering("a [1-512]\n" * 32, [{"id": str(n), "text": "x"} for n in range(512)])])
checked("numbers-at-the-limit", "1 2 " * 256 + "[1].", ["1 and 2"])
checked("numbers-over-the-limit", "1 2 " * 256 + "3 [1].", ["1 and 2"])
checked("units-judged-before-numbers", "# 1\n" * 2049, ["x"])
checked("citations-judged-before-units", "a [" + "1," * 16384 + "1]\n" + "# a\n" * 2049, ["x"])

# The lines of 128 facts hold exactly 1 MiB of bytes; "é" is one character and two bytes.
FULL = ["é" + "x" * 8190] + ["x" * 8192] * 127
checked("fact-lines-at-the-byte-limit", "", FULL)
# As many characters as the limit has bytes, and one byte more.
checked("fact-lines-over-the-byte-limit", "", ["é" + "x" * 8191] + ["x" * 8192] * 127)

# ----------------------------------------------------------------------------- check_answer: the whole result
checked("every-sentence-cites-a-fact", "North scored 81.4 [1]. South scored 79 [2]. Both took three runs [3].")
checked("comparison-with-problems",
        "## Comparison\n\nNorth is 2.4 points ahead [3]. It scores 81.4, against 79 for South [1, 2]. "
        "South costs 0.50 USD per run [2]. North is the better choice.\n",
        [{"model": "North", "accuracy": "81.4", "cost_usd": "0.12"},
         {"model": "South", "accuracy": "79", "cost_usd": "0.05"},
         "North minus South, accuracy: 2.4 points"])
checked("findings-in-the-order-of-calculations-and-units",
        "Gone 980 [9]. More 970.\n\nAnd [8] 960.", FACTS,
        [calculation("2.4", "a - b", a=(1, "81.4"), b=(2, "79")), calculation("5", "a", a=(3, "3"))])
checked("german-answer", "Der Norden erreichte 81,4 Punkte [1]. Der Süden lag bei 79 [2].",
        ["Der Norden erreichte im Mai 81,4 Punkte.", "Der Süden erreichte im Mai 79 Punkte."])
checked("russian-answer", "Север набрал 81,4 балла [1]. Юг отстал на 2,4 балла [2].",
        ["Север набрал 81,4 балла.", "Юг набрал 79 баллов."])
checked("chinese-sentences", "他来了[1]。她走了！\n两组都跑了3次[3]？")

# ----------------------------------------------------------------------------- check_answer: no text
checked("answer-empty", "")
checked("answer-of-blank-lines", "  \n\n\t")
# Without a unit a citation has nowhere to go, so an unknown one is not named.
checked("answer-of-a-citation-only", "[9]")
checked("answer-of-marks-only", "---\n> \n- \n```\n```\n**\n1) \n")
checked("answer-blank-with-a-calculation", "", FACTS, [calculation("2.4", "a - b", a=(1, "81.4"), b=(2, "79"))])

# ----------------------------------------------------------------------------- check_answer: headings
checked("hash-headings-need-a-blank", "# One\n###### Six [1]\n####### Seven\n#no")
checked("heading-ends-a-paragraph", "A\n# One\nB")
checked("bold-line-is-a-heading", "**Bold**\n__Also bold__\n**Key:**\n**Key**:\n***All***\n**Done** ✅")
checked("bold-line-that-ends-a-sentence", '**It ends.**\n**It ends**!\n**He said "no."**\n**到了。**')
checked("sentence-end-behind-a-picture-sign", "**Done.** ✅\n**All.**✅")
checked("bold-line-with-a-citation-is-a-sentence", "**Cited** [1]\n**Cited [1]**")
checked("bold-words-with-text-between", "**Some** and **more**\n\n**Key**: value")
checked("underlined-heading", "Title\n===\nMore\n---")
checked("underline-after-a-sentence-end", "Title.\n===\nWhy?\n---\nDone**.**\n---")
checked("underline-after-a-citation", "Title [1]\n---\nOther [2]**\n---")
checked("underline-after-brackets-that-cite-nothing", "Title [x]\n---")
checked("underline-after-empty-brackets", "Title [ ]\n---")
checked("underline-under-two-lines", "Two\nlines\n---")
checked("underline-after-a-blank-line-or-item", "Title\n\n---\n- Item\n---\nShort\n==")

# ----------------------------------------------------------------------------- check_answer: tables
checked("table-head-and-rows", "| h | i |\n|---|:-:|\n| a | b [1] |\n| c | d |")
checked("bars-without-a-rule-are-rows", "| a |\n| b [1] |\nText.")
checked("table-without-outer-bars", "h | i\n--- | :---:\na | b\nc | d [2]\n\ne | f")
checked("table-between-lines-of-text", "Lead.\nh | i\n--|--\na | b\nAfter.")
checked("rule-lines-under-rows", "| h |\n|---|\n| a |\n| - |\n| - |")
checked("bar-in-text-makes-no-table", "Use a|b here.\n\nP(A|B) leads  \nB trails [2]\n\nA | leads<br>C [3]")
checked("trailing-blanks-in-a-table", "| h |  \n|--|  \n| a |  ")
checked("row-takes-the-citations-of-its-head", "| h [1] | [2] |\n|--|--|\n| a | b |\n| c | d [3] |\n| e |")
checked("row-judged-with-the-facts-of-its-head",
        "| Score | North [1] | South [2] |\n|---|---|---|\n| May | 81.4 | 79 |\n| June | 81.4 | 3 |\n| May | 81.4 [2] |")
checked("head-of-citations-only", "A.\n|  | [1] |\n|--|--|\n| a | b |")
checked("head-citations-stay-in-their-table", "| h [1] |\n|--|\n| a |\n\n| b |\n\n|  |\n|--|\n| c |")
checked("rows-under-an-empty-head", "|  |  |\n|--|--|\n| a | b [1] |")
checked("row-of-citations-only", "| h |\n|--|\n| a |\n| [1] |")
checked("citation-line-after-a-table", "| a |\n[1]")
checked("unknown-citation-in-a-head", "| North [7] |\n|---|\n| 81.4 |\n| 79 |")
checked("heading-above-a-table", "# T [1]\n| a |")
checked("head-and-rule-without-rows", "| h [1] |\n|---|")
checked("lines-that-are-no-rule", "a | b\n---\nc | d\n\n| e |\n|   |\n| f |")
checked("words-with-a-dash-are-no-rule", "| h [1] |\n| x-1 |\n| b |")
checked("rule-of-every-sign", "| h [1] |\n|\t:- |\n| a |")
checked("line-without-a-bar-is-no-head", "Alpha\n|---|\n| b |")
checked("two-rule-lines-under-a-head", "h [1] | i\n--|--\n--|--\na | b")
checked("tags-in-the-head-of-a-table", "h<br>x | i\n--|--\na | b\nText.\nj<br>k | l\n--|--")

# ----------------------------------------------------------------------------- check_answer: lead-ins
checked("lead-ins", "The results are:\n\n结果：\n\nThe results are [1]:\n\nThe results are: [1]")
checked("lead-ins-with-emphasis", "**Results**: [1]\n\n*Results:* [1]\n\n***Result*** [1]:\n\n*Note:*")
checked("sentence-before-a-lead-in", "A [1]. Then:")
checked("colon-within-a-sentence", "Ratio 1: 2 [1].")

# ----------------------------------------------------------------------------- check_answer: where citations go
checked("citation-behind-the-full-stop", "A leads. [1] B trails [2].\nC leads.[3] D.")
checked("full-stop-behind-a-citation", "A leads. [1].")
checked("two-citations-behind-a-sentence", "A leads [1]. [2] B trails.")
checked("citation-before-the-first-word", "[1] A leads. B trails.")
checked("citation-line-before-the-text", "[2]\n\nA leads.")
checked("citation-line-between-paragraphs", "A leads.\n\n[1]\n\nB trails.")
checked("citation-line-inside-a-paragraph", "A leads\n[1]\nby far.")
checked("citation-starts-a-paragraph", "A leads.\n\n[1] B trails.")
checked("citation-line-before-two-sentences", "[2]\n\nAlpha leads. Beta trails.")
checked("citation-line-behind-two-sentences", "Alpha. Beta.\n\n[1]")
# The line of the fence is no block, so its citation stands in front of the first one.
checked("citation-in-front-of-the-first-block", "``` [1]\nAlpha.\n\nBeta.")
checked("citation-on-a-fence-line-behind-two-sentences", "Alpha. Beta.\n\n``` [1]")
checked("number-right-before-its-citation", "It is 81.4[1].")
checked("citation-under-a-heading", "# T\n\n[1]")
checked("list-item-of-a-citation-only", "- A\n- [1]\n- B")
checked("unknown-citations-and-no-other", "North scored 81.4 [7]. South scored 79 [1, 8].")

# ----------------------------------------------------------------------------- check_answer: ends of sentences
checked("end-inside-quotation-marks",
        "„A ist gut.“ ‚B ist gut.‘ »C ist gut.« « D gagne. » “E leads.” Then F [2].")
checked("end-inside-emphasis-or-code", "~~A leads.~~ `B leads.` **“C leads.”** _He said \"no.\"_ Then left.")
checked("abbreviations-and-german-dates",
        "Dr. North saw 2.4 m, e.g. in May.\n\nVom 14. März 2025 bis zum 30. Juni [1]. Gut.")
checked("line-breaks-end-no-sentence", "One line\nof one sentence\nthat wraps [1].\nWe use\n**North** as base.")
# A short label in bold or italics is one part with the sentence behind it, whose citations count for both.
checked("label-in-front-of-its-sentence", "**Speed.** North leads [1]. **Cost**. South trails [2].\n*Runs!* __Why?__ Both [3].")
checked("label-of-three-words-and-of-four", "**Cost and speed.** North [1].\n\n**North leads the South.** Both [3].")
checked("label-with-a-digit-is-a-sentence", "**In 2020.** North leads [1].")
checked("label-in-a-script-without-blanks",
        "**速度。**北が勝った[1]。\n\n**北が勝った。** 南は [2]。\n\n**三人死亡。** 南は [2]。")
checked("label-with-a-citation-of-its-own", "**Speed.** [1] North leads.")
checked("label-without-a-sentence-behind-it", "**Speed.**\n\nNorth leads [1].")
checked("label-in-front-of-a-lead-in", "**Speed.** North leads:\n- by far [1]")
checked("label-ends-a-wrapped-sentence", "The best team is\n**North.** [1]")
checked("signs-without-words-before-a-sentence", "Alpha [1].\n\n?! Beta [2].")
checked("picture-signs-and-daggers", "Alpha leads.🎉 Beta trails [2].† Gamma leads.‡")
checked("crlf-and-line-separators", "Alpha\r\nbeta\rgamma\u2028\u2028Delta")

# ----------------------------------------------------------------------------- check_answer: lists and markers
checked("list-markers", "Alpha\n- Beta\n* Gamma\n+ Delta\n• Epsilon\n•Zeta")
checked("numbered-items", "Intro\n1. One\n2) Two\n2.1. Three\n   3. Four\n  - Five\ncontinued")
checked("dashes-and-signs-as-markers", "– A\n— B\n-\u00a0C\n\\- D\n◦ E\n‣ F\n・G\n· H\n→ I\n✅ J\n★K\n- ✅ L\n&bull; M")
checked("letters-and-brackets-as-markers", "a) N\n(b) O\nA. P\n(1) Q\nii) R\n①S\n1、T\n（1）U\n一、V\n1️⃣ W")
checked("dash-without-a-blank", "-Alpha leads\n–Beta trails [2]")
checked("japanese-numbered-lines", "1.北は\n2.南は [2]")
checked("half-width-katakana-behind-a-list-number", "1.ｱﾙﾌｧは3件 [1]\n2.ﾍﾞｰﾀは4件 [2]")
checked("bold-labels", "**1. A** leads\n**2. B** trails [2]\n### **2. C**\n## 3 D")
checked("labels-hold-no-numbers",
        "> 1. A [1]\n> 2) B [1]\n2.1. C [1]\n**3.** D [1]\n**4. E** [1]\n## 5 Parts [1]\n### 5.1 F [1]")
checked("counts-that-start-high", "7) A [1]\n\n8) B [1]")
checked("counts-that-go-deeper", "1. A [1]\n   1.1. B [1]\n\n0. C [1]")
checked("labels-behind-picture-signs", "✅ **1.** Alpha [1]\n✅ **2.** Beta [1]")
checked("line-of-a-picture-sign-only", "Alpha [1].\n✅")
checked("second-number-alone-is-no-marker", "2. Alpha [1]")
# 3.1 has no 3 above it, and 1.5 has no 1.4 beside it.
checked("deeper-numbers-that-count-nothing", "3.1. Alpha [1]\n\n1. Beta [1]\n1.5. Gamma [1]")
# A number that is part of no count is what the line is about.
checked("number-that-counts-nothing", "99. That is it [1].\n\n## 90 errors [1]\n\n**80.** That is it [1].")
checked("number-behind-a-marker-or-citation", "- 99. South follows [1].\n1. 98. North leads [1].\n[1] 97. North leads.")
checked("number-before-a-citation-only", "99. [1]\n\n> 98. [1]")
checked("markers-before-citations-only", "1. [1]\n2. [2]\nB. [3]\n- [1]")
checked("numbers-that-are-no-markers", "Alpha\n1.5 litres\n-5 degrees\n2024. A year")
checked("named-line-starts-a-new-one", "**A:** leads\n**B**: trails [2]\n__C__： rests")
checked("line-ends-a-reader-sees", "A leads  \nB trails\\\nC leads<br>D<br />E<hr>F</p>G [1]")
checked("one-blank-ends-no-line", "Alpha leads \nby far [1]")
checked("quoted-lines", "> A leads\n> by far.\n>\n> B.\n> - C\n> > D\n> ## Head")
checked("separator-lines", "Alpha\n* * *\nBeta\n>\nGamma\n___\nDelta")

# ----------------------------------------------------------------------------- check_answer: code fences
checked("fence-word-is-no-text", "Alpha\n```python\nx = 1\n```\nBeta\n~~~\ny\n~~~")
checked("fence-with-two-words-is-text", "``` two words\nnext")
checked("fence-signs-on-one-line", "```x = 1``` holds.")
checked("fence-word-behind-a-blank", "``` python\nx\n```")
checked("fence-word-with-a-citation", "A.\n```py [1]\nx = y\n```[2]```")

# ----------------------------------------------------------------------------- check_answer: HTML and escapes
checked("comments-are-blanked", "A <!-- [1] 5\n\nB --> C <!---->D <!-- E")
checked("comment-at-the-start", "<!-- 5 --> Alpha [1].")
checked("empty-comment-ends-where-it-starts", "<!----> Alpha [1] --> Beta [2].")
checked("comment-that-ends-in-its-own-start", "<!---> Alpha 5 --> Beta [1].")
checked("block-tags-end-lines", "<p>A</p><P>B</P><ul class='x'><li>C</li><li>D [1]</li></ul>")
checked("inline-and-unknown-tags", "<b>Alpha leads.</b> Beta <custom> trails.<br>C [1].")
checked("angle-brackets-that-are-no-tags", "a <b c> d < e > f <North> <p 0.05> [1].")
checked("block-tags-in-a-row-stay-on-it", "| a<br>b | <p>c 81.4</p> [1] |\n|---|---|\n| x<br/>y 79 [2] | z |")
checked("entities", "A&nbsp;81.4 &middot; 79 &ndash; 3 &mdash; x &amp; y [1, 2, 3].")
checked("zero-width-signs", "North\u200bscored\u2060 81.4\ufeff [1].")
checked("escaped-markers", "1\\. North 81.4 [1]\n2\\) South 79 [2]")
checked("escaped-brackets-and-percent", "Alpha \\[1\\] rose 50\\% and fell \\-3 [2].")

# ----------------------------------------------------------------------------- check_answer: citations
checked("lists-of-numbers", "A [1, 2]. B [2;3]. C [ 1 ,\u00a03\t]. D [1][2]. E [2] [1] [2].")
checked("ranges-of-numbers", "A [1-3]. B [1–3]. C [3-1]. D [1-1].")
# A range lists its ends and the facts between them.
checked("ranges-reaching-past-the-facts", "A [2-9999]. B [0-2]. C [7-9]. D [9999]. E [0].")
checked("forms-that-are-no-citations",
        "A [1.5] [12345] [^x] [^^1] [x] [1,] [] (1) [1 2] 【1 [1,\n2] 【1] 【†1】 [1†source] B.")
checked("digits-of-other-scripts", "Alpha [１] beta [٢] gamma ［3］.")
checked("citations-in-other-brackets", "A 【1】. B 【2†name】. C ［3］. D 【1, 3】【2】. E 【9】.")
checked("citations-written-as-footnote-marks", "A [^1]. B [^1, ^2]. C [^2][^3]. D [^9].")
checked("underline-after-a-citation-in-other-brackets", "Alpha 【1】\n---\nBeta ［2］\n===")
checked("linked-citations",
        "Alpha. Beta is best. [1](https://e.org/a) Gamma trails.[[2]](#f2) Delta.[1](https://e.org/b_(c)) "
        "Eta.[3](https://e.org \"c d\") Theta.")
checked("addresses-a-link-may-have",
        "a [1](mailto:a@e.org).[2](www.e.org).[3](/p).[1](./a).[2](../a).[3](<a).[1](HTTPS://E.ORG/x).")
checked("parentheses-that-are-no-link", "Alpha leads [1](79).")
checked("pictures-are-no-citations", "See the chart ![1](x.png). Done.![2](y)")
checked("exclamation-before-a-citation", "North wins![1] \"Yes\")![2](x) B wins![3](https://e.org) C![1] (d)")
checked("exclamation-at-the-second-place", "A![1](b) leads.")
checked("exclamation-before-a-linked-citation-in-brackets", "Alpha ![[1](#a)](x) leads.")
checked("citation-right-behind-code", "Use `x`[1].")
# One number without a fact makes the whole citation unknown, wherever it stands in it.
checked("unknown-number-before-a-known-one", "Alpha [9, 1].")
checked("brackets-in-code", "Use `scores[1]` and `x [2] y` here, `[3]` there.")
checked("citations-joined-by-words-and-signs",
        "A leads. [1] and [3] B leads. [1] und [3] C leads. [1] et [3] D leads. [1] и [3] E leads. [1]と[3]")
checked("citations-joined-by-marks",
        "A leads. [1], [3] B leads. [1];[3] C leads. [1] & [3] D leads. [1] – [3] E leads. [1] + [3] F. [1]、[3]")
# Up to 16 characters between two citations can join them.
checked("join-of-16-characters", "Alpha leads. [1]        and     [2]")
checked("join-of-17-characters", "Alpha leads. [1]        and      [2]")
checked("brackets-around-citations",
        "Alpha leads. ([1]) Beta trails.^[2]^ Cup.（[3]） Delta.【[1]】 Eta.([1], [2]) Iota.<sup>[1](#a)</sup>")
checked("brackets-around-words-and-citations", "Alpha leads. (see [1]) Beta () [ ] rests ([ ]).")
# Words that only introduce a citation belong to the sentence before them; without a citation they do not.
checked("words-that-introduce-a-citation",
        "Alpha. See [1]. Beta. *(cf. [2])* Gamma. **Source:** [3]\n\nDelta. See also [1] for details. Eta. (vgl. auch [2])")
checked("words-that-introduce-a-citation-in-other-languages",
        "Alpha. (voir [1]) Beta. Ver [1] y [2]. Gamma. (см. также [3]) 北。（出典：[1]）南。（[2]を参照）")
checked("words-that-introduce-no-citation", "Alpha leads. Facts:\n- Beta [1].\n\nGamma leads. (see below) Delta [2].")
checked("words-that-introduce-a-citation-on-their-own", "See [1].\n\nAlpha leads.\n\nSource: [2]")

# ----------------------------------------------------------------------------- check_answer: kinds of numbers
checked("dates-and-times", "It began 3 May 2026 at 14:30 [1]. It ended 4 May 2026 at 15:30 [1].",
        ["Began 03.05.2026 at 14:30."])
checked("date-across-the-lines-of-a-paragraph", "It was signed on 5\nMay [1].", ["5 May"])
checked("no-date-across-blocks", "# Sales in May\n5 new deals [1].\n| May |\n5 [1]", ["5 deals"])
checked("number-behind-an-address", "See\nhttps://e.org/a 99) Alpha [1].")
checked("numbers-at-the-ends-of-blocks", "North scored 81.4\n- South scored 79\n| 3 |")
checked("thousands-or-decimals-by-the-facts", "It is 1,234 [1].", ["1234"])
checked("thousands-or-decimals-by-the-answer", "It is 1,234 [1].\n\nThen 0,5 [1].", ["1234 and 0,5"])
checked("numbers-written-as-in-the-facts", "Es sind 1.234 Nutzer [1] und 3,5 % [2]. Es sind 12.345 Euro [2].",
        ["1.234 Nutzer", "3,5 % und 12.345 Euro"])
checked("ways-to-write-a-percentage", "A 81.4％ [1]. B 81.4\\% [1]. C 81,4 Prozent [1]. D 81,4 pour cent [1].",
        ["Rate: 81.4%"])
checked("number-written-as-a-word-in-the-fact", "It is 3 [1].", ["three runs"])
checked("numbers-in-words-and-names", "Twenty runs of GPT-4 [1].")
# Places count code points, also behind characters outside the first plane.
checked("places-behind-astral-characters", "\U0001d538\U0001f600 scored 81.4 [1]. \U0001d539 scored 80 [2].")

# ----------------------------------------------------------------------------- check_answer: where a number is found
checked("without-a-citation-all-facts-count", "It is 81.4 and 79.\n\nIt is 81.4 and 79 [9].\n\n# Both: 81.4 and 79")
checked("heading-lead-in-and-row-use-their-citations", "# Only 79 [1]\n79 against [1]:\n| 79 [1] |")
# The first fact in the order of their numbers that rounds to it.
checked("rounded-in-a-cited-fact", "It is 2.4 [3, 2].", ["x", "2.41", "2.44"])
checked("unclear-in-a-cited-fact", "It is 2.4 [1].", ["2.4 %", "2.40 %"])
checked("rounded-before-unclear", "It is 2.4 [1, 2].", ["2.4 %", "2.41"])
checked("cited-fact-before-another", "It is 2.4 [1].", ["2.41", "2.4"])
checked("first-other-fact-with-the-number", "It is 79 [1].", ["x", "79", "79"])
checked("digits-in-a-name-of-a-cited-fact", "It is 4 [1].", ["GPT-4 ran", "x"])
checked("other-fact-before-digits-in-a-name", "It is 4 [1].", ["GPT-4 ran", "4 users"])
checked("could-follow-from-two-numbers", "It is 2.4 [1, 2]. It rose 50% [3].",
        ["North scored 81.4.", "South scored 79.", "from 10 to 15"])
checked("small-number-may-be-a-word", "It is 7 [1]. It is 12 [1]. It is 0 [1]. It is 13 [1]. It is 2.5 [1]. It is -3 [1].",
        ["300 and 400"])
checked("dates-are-not-added-to", "It is 2023 [1]. It was 4 May 2020 [1].", ["On 3 May 2020 at 10:15."])
# Two numbers are tried among the first 16 different ones of the cited facts.
SIXTEEN = ("1000003; 2000029; 3000073; 4000117; 5000153; 6000191; 7000231; 8000279; 9000341; 10000379; "
           "11000447; 12000491; 13000537; 14000603")
checked("second-number-is-the-16th", "Sum is 731 [1, 2].", [f"{SIXTEEN}; 300", "431"])
checked("second-number-is-the-17th", "Sum is 731 [1, 2].", [f"{SIXTEEN}; 14500; 300", "431"])

# ----------------------------------------------------------------------------- check_answer: percentages by name
PERCENTAGES = [{"accuracy_%": "88,2", "change pct": -4, "Percent done": "12 of 50", "percentile": "95",
                "share": "17", "n": "3"}]
checked("plain-value-named-as-percentage", "A 88,2 % [1]. B 88,2 [1]. C −4 % and -4 [1]. D 88 % [1].", PERCENTAGES)
checked("values-that-hold-no-percentage",
        "A 4 % [1]. B 12 % [1]. C 95 % [1]. D 17 % [1]. E 88 percentage points [1].", PERCENTAGES)
checked("values-that-are-no-plain-number", "A 3 % [1]. B 7 pp [1]. C 1 % [1].",
        [{"a_pct": "3 %", "b_pct": True, "c_pct": None, "d_pct": "5 and 6", "e_pp": 7}])
for slug, name in (("percentage-points-in-the-name", "gain_percentage_points"), ("pct-points", "change_pct_points"),
                   ("russian-points", "рост, процентных пунктов"), ("pp-in-brackets", "gain (pp)"),
                   ("german-points", "Prozentpunkte"), ("ppt-is-points", "change ppt"),
                   ("french-words-for-points-in-a-name", "points de pourcentage"),
                   ("spanish-words-for-points-in-a-name", "puntos porcentuales"),
                   ("russian-short-words-for-points-in-a-name", "рост, п.п."),
                   ("spanish-words-for-percent-in-a-name", "cambio por ciento"),
                   ("points-words-joined-by-underscores", "gain_puntos_porcentuales"),
                   ("russian-short-words-with-a-blank", "рост, п. п."),
                   ("per-cent-joined-by-underscores", "share_per_cent"),
                   # "per" and "cent" stand in it, but not as words of their own.
                   ("per-center-is-no-percentage", "cost_per_center")):
    checked(slug, "Up 2.4 pp and 2.4 [1]. Up 2.4 % [1].", [{name: "2.4"}])
checked("other-points-are-percentages", "Up 2.4 % [1].", [{"share of data points, %": "2.4"}])
checked("points-alone-is-no-unit", "Up 2.4 % [1]. Up 2.4 pp [1].", [{"basis_points": "2.4"}])

# ----------------------------------------------------------------------------- check_answer: calculations
GAP = calculation("2.4", "a - b", a=(1, "81.4"), b=(2, "79"))
checked("calculation-accounts-for-a-number", "North is 2.4 points ahead [1, 2].", FACTS, [GAP])
checked("calculation-before-a-rounded-fact", "It is 2.4 [1, 2].", ["81.4 and 2.41", "79"], [GAP])
checked("fact-before-a-calculation", "It is 2.4 [1].", ["x 2.4", "y"], [calculation("2.4", "a", a=(1, "2.4"))])
checked("calculation-without-a-citation", "North is 2.4 points ahead.", FACTS, [GAP])
checked("calculation-with-an-uncited-input", "It is 2.4 [1].", FACTS, [GAP])
checked("calculation-of-two-uncited-facts", "It is 2.4 [3].", FACTS, [GAP])
checked("uncited-fact-before-uncited-calculation", "It is 2.4 [3].", [*FACTS, "2.4"], [GAP])
checked("calculation-wrong", "Gap 2.6 [1, 2].", FACTS, [calculation("2.6", "a - b", a=(1, "81.4"), b=(2, "79"))])
checked("calculation-made-up-to-fit", "North is 99 points ahead [1, 2].", FACTS,
        [calculation("99", "a*0 + b*0 + 99", a=(1, "81.4"), b=(2, "79"))])
# A result that the answer lacks is only unclear where the evidence shows every number that the answer has in digits.
checked("calculation-not-needed-without-numbers", "Gap [1, 2].", FACTS, [GAP])
checked("calculation-not-needed-where-facts-show-the-numbers", "From 81.4 to 79 [1, 2].", FACTS, [GAP])
checked("calculation-not-needed-beside-a-calculated-number", "Gap 2.4 [1, 2].", FACTS,
        [GAP, calculation("160.4", "a + b", a=(1, "81.4"), b=(2, "79"))])
checked("calculation-unused", "Gap 98 [1, 2].", FACTS, [GAP])
checked("calculation-not-needed-beside-a-rounded-number", "North scored about 81 [1].", FACTS, [GAP])
checked("input-not-in-the-fact-it-names", "Gap 2.4 [1, 2].", FACTS,
        [calculation("2.4", "a - b", a=(2, "81.4"), b=(1, "79"))])
checked("input-names-no-fact", "Gap 2.4 [1, 2].", FACTS, [calculation("2.4", "a - b", a=(1, "81.4"), b=(4, "79"))])
# By name "a" comes first, however the inputs are written.
checked("first-fault-by-input-name", "x [1]", FACTS,
        [{"result": "1", "expression": "a + b", "inputs": {"b": {"fact_number": 1, "number": "about"},
                                                           "a": {"fact_number": 9, "number": "1"}}}])
checked("result-is-no-number", "It is 3 [3].", FACTS, [calculation("about", "a", a=(3, "3"))])
checked("input-is-no-number", "It is 3 [3].", FACTS, [calculation("3", "a", a=(3, "three"))])
checked("input-name-is-no-name", "It is 3 [3].", FACTS,
        [{"result": "3", "expression": "a", "inputs": {"a b": {"fact_number": 3, "number": "3"}}}])
checked("expression-is-no-arithmetic", "It is 9 [3].", FACTS, [calculation("9", "a ** 2", a=(3, "3"))])
checked("expression-leaves-an-input-out", "It is 3 [3].", FACTS, [calculation("3", "a", a=(3, "3"), b=(3, "3"))])
checked("division-by-zero", "It is 1 [1].", ["5 and 5"],
        [calculation("1", "a / (b - c)", a=(1, "5"), b=(1, "5"), c=(1, "5"))])
checked("calculation-result-rounded", "The share is 66.7 % [1].", ["2 of 3 runs passed."],
        [calculation("66.7 %", "a / b * 100", a=(1, "2"), b=(1, "3"))])
ARMS = ["Arm A got 1.250 mg.", "Arm B got 1.500 mg."]
SUM = calculation("2750", "a + b", a=(1, "1.250"), b=(2, "1.500"))
checked("calculation-by-an-open-reading", "Together 2750 mg [1, 2].", ARMS, [SUM])
checked("open-reading-settled-by-another-fact", "Together 2750 mg [1, 2].", [*ARMS, "Placebo: 0,5 mg."], [SUM])
checked("uncertain-calculation-of-uncited-facts", "Together 2750 mg [3].", [*ARMS, "Placebo: 0.5 mg."], [SUM])
checked("certain-calculation-of-uncited-facts", "Together 2750 mg [3].", [*ARMS, "Placebo: 0,5 mg."], [SUM])
checked("rounded-fact-before-uncertain-calculation", "Together 2750 mg [1, 2, 3].",
        [*ARMS, "Total 2750.4 mg."], [SUM])
checked("open-reading-where-the-facts-show-both-signs", "Together 2750 mg [1, 2].",
        [*ARMS, "Placebo: 0,5 mg.", "Placebo: 0.5 mg."], [SUM])
checked("input-without-its-percent-sign", "Up by 0.1 percentage points [1, 2].",
        ["It rose to 3.6%.", {"before_pct": "3.5"}], [calculation("0.1", "a - b", a=(1, "3.6"), b=(2, "3.5"))])
checked("input-from-values-named-as-percentages", "Up by 0.1 percentage points [1, 2].",
        [{"now_pct": "3.6", "count": 7}, {"before_pct": "3.5"}],
        [calculation("0.1", "a - b", a=(1, "3.6"), b=(2, "3.5"))])
checked("input-from-values-not-named-as-percentages", "Up by 0.1 percentage points [1, 2].",
        [{"count": "3.6"}, {"before": "3.5"}], [calculation("0.1", "a - b", a=(1, "3.6"), b=(2, "3.5"))])
checked("percentage-from-counts-without-100", "Share 25 % [1, 2].", ["50", "2"],
        [calculation("25", "a / b", a=(1, "50"), b=(2, "2"))])
checked("percentage-from-counts-times-100", "Share 25 % [1, 2].", ["5", "20"],
        [calculation("25 %", "a / b * 100", a=(1, "5"), b=(2, "20"))])
checked("sum-of-amounts-with-letters-as-scales", "Total $1.5B [1, 2].", ["$1.2B", "$300M"],
        [calculation("$1.5B", "a + b", a=(1, "$1.2B"), b=(2, "$300M"))])

# A result of another kind than the number of the answer is unclear, also where the fact has that number.
RATES = ["The rate rose from 29.8% to 33.2%. Exports grew by 3.4%."]
POINTS = calculation("3.4 percentage points", "a - b", a=(1, "33.2%"), b=(1, "29.8%"))
checked("result-of-another-kind-than-the-number", "The rate rose by 3.4% [1].", RATES, [POINTS])
checked("result-of-the-kind-of-the-number", "The rate rose by 3.4 percentage points [1].", RATES, [POINTS])
checked("percentage-result-for-points", "The rate rose by 3.4 percentage points [1].", RATES,
        [calculation("3.4%", "a - b", a=(1, "33.2%"), b=(1, "29.8%"))])
checked("result-of-another-kind-from-an-uncited-fact", "The rate rose by 3.4% [2].",
        ["It was 33.2%, up from 29.8%.", "Nothing changed."],
        [calculation("3.4 pp", "a - b", a=(1, "33.2%"), b=(1, "29.8%"))])
LOSS = ["The result went from -$3 million to -$5 million."]
checked("inputs-given-without-their-sign", "The loss grew by $2 million [1].", LOSS,
        [calculation("$2 million", "b - a", a=(1, "$3 million"), b=(1, "$5 million"))])
checked("inputs-given-with-their-sign", "The loss grew by $2 million [1].", LOSS,
        [calculation("$2 million", "a - b", a=(1, "-$3 million"), b=(1, "-$5 million"))])
checked("value-given-with-the-other-sign", "The fall was 4 [1].", [{"change_pct": -4, "n": 1}],
        [calculation("4", "a * b / b", a=(1, "4%"), b=(1, "1"))])
checked("percentage-given-for-a-plain-number", "It rose by 0.1 percentage points [1].", ["CPI 3.6 3.5"],
        [calculation("0.1", "a - b", a=(1, "3.6%"), b=(1, "3.5%"))])
SHARES = ["Es waren 1.250 % und 1.500 %. Exporte wuchsen um 250 %."]
OPEN = calculation("250 %", "(b - a) / 100 * 100", a=(1, "1.250 %"), b=(1, "1.500 %"))
checked("open-calculation-beside-a-number-of-the-fact", "Es stieg um 250 % [1].", SHARES, [OPEN])
checked("doubt-before-an-open-calculation", "Es stieg um 250 % [1].", SHARES,
        [OPEN, calculation("250 pp", "b - a", a=(1, "1.250 %"), b=(1, "1.500 %"))])
checked("certain-calculation-beside-a-doubtful-one", "It rose by 20% [1].", ["It rose from 25% to 30%."],
        [calculation("20 pp", "(a - b) / b * 100", a=(1, "30%"), b=(1, "25%")),
         calculation("20%", "(a - b) / b * 100", a=(1, "30%"), b=(1, "25%"))])

# A result with the other sign, or in the scale of a table, is a doubt also where a cited fact has the number.
CHANGES = ["Output was 120 in 2024 and 90 in 2025.", {"north_musd": "4.91", "south_musd": "2.31"}, "Output fell by 25% in 2025."]
FELL, ROSE = (calculation("25%", expression, a=(1, "120"), b=(1, "90")) for expression in ("(a - b) / a * 100", "(b - a) / a * 100"))
SOLD = calculation("$7.2 million", "a + b", a=(2, "4.91"), b=(2, "2.31"))
for slug, text, calculations in (
    ("result-with-the-other-sign", "Output fell by 25% [1].", [ROSE]),
    ("result-with-the-other-sign-of-an-uncited-fact", "Output fell by 25% [3].", [ROSE]),
    ("result-with-its-sign-of-an-uncited-fact", "Output fell by 25% [3].", [{**ROSE, "result": "-25%"}]),
    ("right-result-of-an-uncited-fact", "Output fell by 25% [3].", [FELL]),
    ("result-with-the-other-sign-that-no-cited-fact-has", "Output fell by 25% [2].", [ROSE]),
    ("result-with-the-other-sign-beside-a-right-one", "Output fell by 25% [1].", [ROSE, FELL]),
    ("result-in-the-scale-of-a-table", "Together they sold $7.2 million [2].", [SOLD]),
):
    checked(slug, text, CHANGES, calculations)
checked("losses-of-an-uncited-fact-without-their-signs", "It fell by 3 [1].", ["It fell by 3.", {"a": "-1", "b": "-2"}],
        [calculation("3", "a + b", a=(2, "1"), b=(2, "2"))])
checked("answer-with-windows-line-ends", "It took 5\r\nmillion [1].\r\n\r\nIn 3 March\r\n2020 it was 12.4 [1].\r\n", ["5 million, 3 March 2020"])

# ----------------------------------------------------------------------------- check_answer: words and signs of numbers
checked("sign-before-a-currency", "A −US$7 million loss, -€5 and $-2 [1]. Net was -$3 million [1].",
        ["Losses: -US$7 million, −€5, -$2 and -$3 million."])
checked("amount-without-the-sign-of-the-fact", "Net income was $3 million [1].", ["Net income was -$3 million."])
checked("sign-before-a-currency-code-or-a-blank", "Losses of -€ 5, -USD 6, －$7 and －￥8 [1].",
        ["Losses: -€ 5, -USD 6, －$7, －￥8."])
checked("input-with-a-plus-sign-for-a-negative-number", "The loss grew by 2 [1].", ["It went from -3 to -5."],
        [calculation("2", "b - a", a=(1, "+3"), b=(1, "+5"))])
checked("month-abbreviation-with-a-capital", "Closed Окт. 2021 [1].", ["October 2021."])
checked("french-month-abbreviation-with-a-capital", "Opened Janv. 2020 [1].", ["January 2020."])
checked("month-abbreviations-of-two-languages", "Opened in dic. 2020 and closed in avr. 2021 [1].", ["December 2020, April 2021."])
checked("words-for-percent-and-points",
        "A 2,4 п.п. [1]. B 2,4 Prozentpunkte [1]. C 2,4 puntos porcentuales [1]. D 2,4 points de pourcentage [1]. "
        "E 2,4 por ciento [1].",
        ["Разница составила 2,4 п.п., also 2,4 por ciento."])
checked("month-names-with-a-point", "Sales fell in January. 2020 was better [1]. Jan. 2021 was worse [1].",
        ["2020 and January 2021."])

# ----------------------------------------------------------------------------- check_answer: words, years and scales
checked("scale-words-of-other-languages", "A 3 million [1]. B 3 billion [2]. C 5 billion [3].",
        ["Es waren 3 Millionen.", "Ce sont 3 milliards.", "Son 5 mil millones."])
checked("mil-alone-leaves-the-scale-open", "It was 3 million [1].", ["Son 3 mil."])
# Number words are not read. A number that they could stand for is doubted, not reported as missing.
checked("whole-number-that-the-fact-has-in-words", "There were 200 [1].", ["There were two hundred left."])
checked("percentage-that-the-fact-has-in-words", "It was 50 % [1].", ["About half agreed."])
checked("words-for-a-whole-number-do-not-cover-a-percentage", "It was 50 % [1].", ["There were two hundred left."])
checked("number-words-of-an-uncited-fact", "There were 200 [2].", ["There were two hundred left.", "There were 24."])
checked("number-words-of-other-languages", "A 300 [1]. B 400 [2]. C 500 [3]. D 600 [4]. E 700 [5].",
        ["Es waren dreihundert.", "Il y en a quatre cents.", "Son quinientos.", "Их было шестьсот.", "共有七百人。"])
checked("phrases-that-are-no-number-words", "There were 24 [1]. It was 50 % [1].",
        ["A two-year study in the first half of 2023."])
checked("sum-of-two-numbers-before-number-words", "Together 300 [1].", ["100 and 200, or three hundred."])
checked("year-that-the-fact-has-as-two-digits", "It grew in 2021 [1].", ["It grew in 2020/21."])
checked("year-that-the-fact-has-in-chinese-digits", "It grew in 2020 [1].", ["它在二〇二〇年增长。"])
checked("two-digits-behind-a-year-stand-for-a-year", "It grew in 2020-24 [1]. It fell in 2020-25 [1].",
        ["It changed in 2020–2024."])
checked("two-years-in-full-for-the-short-form", "It grew in 2019-2020 [1].", ["It grew in 2019/20."])
checked("year-is-not-rounded", "It was 2020 [1].", ["It was 2019."])
checked("number-in-thousands-is-rounded", "It was 2,000 [1].", ["It was 1,998."])
checked("number-without-its-scale-as-in-a-table", "It earned $1.2 million [1].", ["Revenue: 1,234"])
checked("number-with-a-counted-thing-has-no-scale-left-out", "It has 1.2 million [1].",
        ["The book has 1,234 pages."])
checked("number-without-its-scale-in-an-uncited-fact", "It earned $1.2 million [2].", ["Revenue: 1,234", "Nothing."])

# ----------------------------------------------------------------------------- check_answer: times
# Each answer states a number that fits and one that does not, or one that may fit.
checked("clock-time-with-a-word-in-german", "Er kam um 8.30 Uhr [1]. Er ging um 9.30 Uhr [1].",
        ["He arrived at 8:30."])
checked("clock-time-with-a-letter-in-french", "Le train part à 14h05 [1]. Il arrive à 14h50 [1].", ["Departure 14:05."])
checked("time-of-the-afternoon-in-english", "It opens at 7 p.m. [1]. It closes at 8 p.m. [1].", ["Open 19:00."])
checked("clock-time-in-japanese", "開始は14時30分です[1]。終了は15時30分です[1]。", ["Start 14:30."])
checked("half-an-hour-in-chinese", "会议下午2点半开始[1]。下午3点半结束[1]。", ["Start 14:30."])
checked("half-of-the-day-in-german-words", "Er kam um 7 Uhr abends [1]. Er ging um 7 Uhr morgens [1].",
        ["He came at 19 Uhr."])
checked("half-of-the-day-in-spanish-words", "Llega a las 5 de la tarde [1]. Sale a las 5 de la mañana [1].", ["17:00"])
checked("time-that-may-be-in-the-other-half-of-the-day", "It opens at 14:30 [1]. It closes at 15:30 [1].",
        ["It opens at 2:30."])
checked("digits-that-may-be-a-time", "It left at 14:05 [1]. It left at 14:50 [1].", ["The train at 14.05."])
checked("time-that-the-fact-has-in-words", "It began at 12:00 [1]. It ended at 8:00 [2].",
        ["It began at noon.", "Um acht Uhr ging es weiter."])
checked("length-of-time-in-hours-and-minutes", "It took 90 minutes [1]. It took 80 minutes [1].",
        ["It took 1 hour 30 minutes."])
checked("length-of-time-in-russian", "Это заняло 90 минут [1]. Потом 80 минут [1].", ["1 ч. 30 мин."])
checked("length-of-time-written-with-a-colon", "Her time was 225 seconds [1]. His was 235 seconds [1].",
        ["She finished in 3:45."])
checked("score-written-with-a-dash", "They won 24:22 [1]. They lost 24:23 [1].", ["The match ended 24-22."])
# A calculation takes no times, so how far two of them are apart is doubted and not reported as missing.
checked("difference-of-two-times", "Lind won by 0.55 seconds [1]. Roth lost by 0.75 seconds [1].",
        ["Lind won in 1:58.42, ahead of Roth (1:58.97)."])
checked("difference-of-two-times-named-by-a-word", "Lind was 0.55 faster [1]. Lind was 0.75 faster [1].",
        ["Lind won in 1:58.42, ahead of Roth (1:58.97)."])
checked("difference-of-two-clock-times", "The shop was open 14 hours [1]. It was closed 15 hours [1].",
        ["Open from 8:00 to 22:00."])

# ----------------------------------------------------------------------------- check_answer: units and notations
checked("same-amount-in-another-unit", "It took 900 ms [1]. It took 800 ms [1].", ["It took 0.9 seconds."])
checked("unit-written-out-for-its-sign", "Er sprang 6,87 Metern [1]. Sie sprang 6,78 Metern [1].", ["Weite: 6,87 m."])
checked("data-units-counted-by-1024", "It holds 2,048 MB [1]. It holds 2,480 MB [1].", ["It holds 2 GB."])
checked("basis-points-for-percentage-points", "The rate rose by 25 basis points [1]. Then by 52 basis points [1].",
        ["It rose by 0.25 percentage points."])
checked("unit-in-japanese", "全長は1.5キロメートルです[1]。幅は5.1キロメートルです[1]。", ["長さは1500メートル。"])
checked("fraction-sign-for-a-decimal", "Add ½ cup [1]. Then ¾ cup [1].", ["Add 0.5 cups."])
checked("whole-number-and-fraction", "It took 90 minutes [1]. It took 80 minutes [2].",
        ["It took 1½ hours.", "It took 1 1/2 hours."])
checked("japanese-number-with-scale-signs", "売上は1兆2,300億円です[1]。利益は1兆3,200億円です[1]。", ["Sales: 1.23兆."])
checked("japanese-number-with-ten-thousands", "参加者は35,000人[1]。前回は53,000人[1]。", ["参加者は3万5000人。"])
checked("short-scale-word-in-german", "Umsatz: 1,29 Milliarden Euro [1]. Gewinn: 1,29 Millionen Euro [1].",
        ["1,29 Mrd. Euro"])
checked("short-scale-words-in-english", "It cost $1.2bn [1]. It sold 340 mln [2]. It sold 340 bln [2].",
        ["It cost $1,200 million.", "It sold 340 million."])
# A point in front of three digits is a decimal sign or a mark between thousands, unless a text shows which.
checked("point-in-front-of-three-digits-in-the-fact", "It weighs 1,5 kg [1]. It weighs 2,5 kg [1].",
        ["It weighs 1.500 kg."])
checked("point-in-front-of-three-digits-in-the-answer", "It weighs 1.500 kg [1].", ["It weighs 1,5 kg."])
checked("point-in-front-of-three-digits-in-both", "It weighs 1.500 kg [1].", ["It weighs 1.500 kg."])
checked("decimal-comma-is-no-list", "It rose 8,6 % [1].", ["6 of 8 agreed."])
checked("list-without-blanks-that-goes-on-with-a-word",
        "Groups 1,2 and 3 passed [1]. Groups 8,9 and 7 failed [1].", ["Groups 1, 2 and 3; groups 4 and 6."])
checked("list-in-a-fact-is-no-certain-decimal", "Trial 12 passed [1]. The rate was 12.2 [1].", ["trials [12,15]"])
checked("list-in-a-fact-beside-a-decimal-comma", "Er lag bei 12,2 [1]. Er lag bei 12,3 [1].",
        ["Versuche [12,15], 3,5 davon"])
checked("list-with-a-part-that-no-fact-has", "Groups 4,5 and 7 failed [1].", ["groups 4 and 6"])
checked("list-whose-parts-stand-in-two-facts", "Groups 4,6 and 9 failed [1, 2].", ["group 4", "groups 6 and 9"])
checked("amount-of-money-with-a-sign-is-no-time", "The balance was -€5.50 [1]. It left at 5:50 [1].",
        ["Balance: -€5.50."])
checked("difference-of-two-hours-over-midnight", "They slept 13 hours [1]. They slept 14 hours [1].",
        ["Open de 20 h à 9 h."])
checked("lengths-of-time-are-not-taken-over-midnight", "It took 22 hours [1].",
        ["One part took 1 h, the other 3 h."])
checked("pair-in-square-brackets-is-no-certain-decimal", "The effect was -12.2 [1]. It ran from -12 to 15 [1].",
        ["95% CI [-12,15]"])
checked("pair-in-round-brackets-behind-ci", "It was 120.25 [1]. It lay between 100 and 250 [1].", ["95% CI (100,250)"])
checked("pair-in-round-brackets-beside-a-decimal-comma", "Der Anteil war 74,3 [1].", ["Anteil (74,3); 1,5 davon"])
checked("pair-in-round-brackets-alone", "Der Anteil war 74,3 [1].", ["Anteil (74,3)"])
checked("two-decimals-behind-between-are-no-list", "Er stieg um 1,3 [1].", ["Er lag zwischen 1,25 und 30 Euro."])
checked("decimal-with-and-beside-another-decimal-comma", "Der Wert war 1,2 [1].", ["Werte 1,2 und 5; im Mittel 3,1"])
checked("lengths-of-time-behind-commas", "It took 2:03 [1]. It took 3:00 [1].", ["walks of 2 h, 3 h and 4 h"])
checked("parts-of-a-list-keep-the-minus", "Changes were -5,10 and 12 [1, 2].", ["It moved -5.", "Then 10 and 12."])
checked("digits-grouped-by-two", "There were 1,250,000 cars [1]. There were 1,520,000 trucks [1].", ["12,50,000 cars"])
checked("number-words-beside-a-number-that-was-read", "Twelve beams cost 5 million and two more [1].", ["5 million"])

# A fact may have the number in another form, and another fact another year.
checked("a-share-in-words-in-the-fact", "25% of them left [1].", ["One in four of them left."])
checked("another-unit-in-the-fact", "It is 25.4 cm long [1].", ["It is 10 inches long."])
checked("a-year-in-a-century", "It was built in the 19th century [1].", ["It was built in 1876 by hand."])
checked("a-year-in-a-century-and-another-fact-with-another-year", "It was built in the 19th century [1][2].", ["The church was restored in 1876.", "The church was built in 1750."])

# ----------------------------------------------------------------------------- check_answer: numbers in calculations
checked("factor-that-multiplies", "The year had 36 reports [1].", ["3 a month"],
        [calculation("36", "a * 12", a=(1, "3"))])
checked("factor-that-is-added", "The year had 15 reports [1].", ["3 a month"],
        [calculation("15", "a + 12", a=(1, "3"))])
checked("factor-that-is-not-allowed", "The year had 33 reports [1].", ["3 a month"],
        [calculation("33", "a * 11", a=(1, "3"))])
checked("average-divides-by-the-number-of-inputs", "The mean was 4 [1].", ["2, 3, 5, 5 and 5"],
        [calculation("4", "(a + b + c + d + e) / 5", a=(1, "2"), b=(1, "3"), c=(1, "5"), d=(1, "5"), e=(1, "5"))])

# ----------------------------------------------------------------------------- lines no vector runs
for name in ("_request_schemas", "_result_schemas"):
    CASES.unreached(f"def {name}(", "unreachable: the stem calls it only while it is loaded, before any vector runs; "
                                    "the vector of schemas holds all it builds")

# ----------------------------------------------------------------------------- ledger
TEXTS = "withdrawn: the texts in its value were corrected, so the frozen ones no longer hold"
CASES.retire("schemas:both-operations", TEXTS)
CASES.retire("schemas:corrected-texts", TEXTS)
