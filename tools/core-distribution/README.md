# evidence-wiki-core

The verification building blocks of [EvidenceWiki](https://github.com/Denissvgn/evidence-wiki)
as a library. No module opens a workspace; each function works on the values it is
given. Three of them can also read files. For a market delivery of prices,
`market.validate_closure`, `snapshots.qualify_source` and `snapshots.verify_snapshot`
read time zone data, of the system or, if it has none, of the installed tzdata. For a
source that holds a context packet, `snapshots.qualify_source` reads the files of the
installed `llm-wiki-engine`, also when `snapshots.verify_snapshot` calls it. Requires
Python 3.14 or newer on Linux or macOS.

The package also checks what a model wrote. `claims` and `answers` check quotes, numbers
and citations against the sources given to them, and `passages` picks the parts of long
texts that fit a question. These are also offered as a [command](#command) that reads
and writes JSON.

This is an early version: while the version number starts with 0, a new minor version
may change the public names and what they do.

## Installation

```sh
pip install "evidence-wiki-core[snapshots]"
```

This installs what every module needs. The base install, without an extra, has no
dependencies. Some modules need an extra:

| Extra | Adds | Needed by |
| --- | --- | --- |
| (none) | nothing | `answers`, `canonical`, `claims`, `errors`, `expressions`, `passages`, `quotes`, `signatures`, `structured` |
| `records` | PyYAML | `artifacts`, `computation`, `packets`, `records`, `temporal` |
| `snapshots` | PyYAML, tzdata, `llm-wiki-engine` | `market`, `snapshots` |

Install the extra a module needs even if its import succeeds without it. Without time
zone data `market` refuses valid timezones, and without `llm-wiki-engine` a snapshot
that holds a context packet does not verify.

Without PyYAML, importing a module that needs an extra raises `ModuleNotFoundError`
with a message that names the extra.

Importing `evidence_wiki_core` imports none of its modules. The package ships type
information; the functions of `computation` are not annotated.

## Use

```python
from evidence_wiki_core import quotes

verdict = quotes.verify_quote({"title": "Report"}, "The value was 23.99.", "value was 23.99", None)
verdict["result"]  # "verified"
```

Offline snapshot verification reports `valid` false unless a qualifier for the captured
sources is passed:

```python
from evidence_wiki_core import snapshots

report = snapshots.verify_snapshot(
    data,
    trust_policy_bytes=trust_policy,
    qualify_source=snapshots.qualify_source,
    superseded_validators=snapshots.SUPERSEDED_VALIDATORS,
)
```

A valid report states that the historical bindings hold. It does not authorize
current use of the evidence.

An expression is computed in decimal arithmetic from the values you pass:

```python
from evidence_wiki_core import expressions

policy = {"mode": "exact", "precision": 28, "scale": None, "rounding": "ROUND_HALF_EVEN"}
price = expressions.Value(expressions.number("81.4"))
result = expressions.Evaluator(policy).evaluate("price - 79", {"price": price})
result.value  # Decimal("2.4")
```

## Checking what a model wrote

`claims`, `answers` and `passages` each take one request as plain data and return plain
data. The schemas that `schemas()` returns name every field, and describe every field of
a request.

A claim comes with the quotes it rests on. A number that the source does not have needs
a calculation:

```python
from evidence_wiki_core import claims

report = "In 2024 the plant made 120 tonnes. In 2025 it made 150 tonnes, after the second kiln opened."
result = claims.check_claims({
    "schema_version": "evidence-check-claims-request/v1",
    "sources": [{"id": "report", "complete": True, "texts": [report]}],
    "claims": [{
        "id": "growth",
        "text": "Output rose by 25% to 150 tonnes.",
        "evidence": [{"source": "report", "quote": report, "location": None, "absent_from": []}],
        "calculations": [{
            "result": "25%",
            "expression": "(new - old) / old * 100",
            "inputs": {
                "new": {"evidence_index": 0, "number": "150"},
                "old": {"evidence_index": 0, "number": "120"},
            },
        }],
    }],
})
result["outcome"]  # "note"
[finding["code"] for finding in result["claims"][0]["findings"]]  # ["number_from_calculation"]
```

`outcome` is the highest level among the findings, and in `compare_rounds` at least
`unclear` if an earlier finding has no place any more or no claim is left. No outcome
says that a claim is true:

| Outcome | Meaning | What to do |
| --- | --- | --- |
| `no_findings` | the rules found nothing | read `not_checked`, where a result has it: it names what no rule looked at |
| `note` | nothing is wrong, something is worth knowing | nothing has to change, but `next_step` may name something to look at |
| `unclear` | something may be wrong | follow `next_step`, or let a person look |
| `problem` | something is wrong by the rule that found it | follow `next_step` and check again |
| `refused` | the request was not answered | `refusal` says why and where |

The results of `number_facts` and `find_passages` have no `outcome`; `refusal` says
whether they were refused.

A doubt is no error. Numbers are read in Chinese, English, French, German, Japanese,
Russian and Spanish, and a right claim can still be `unclear`, for example because the
quote says its number in words, as "one in five" for 20%, or even a `problem`, as 5 l per
100 km for 47 miles per gallon. The units of numbers are not compared: that 500 mg are not 500 µg is
not noticed. The same amount in another unit is `unclear`, as 0.5 g for 500 mg or 25.4 cm
for 10 inches.

Take a quote from the very text that you give as the source, sign by sign. Only this may
differ: letter case, the number and kind of blanks (but not a blank for none), curly or
straight quotation marks, a hyphen or dash for another (a minus sign is neither), a soft
hyphen or a hyphen at a line end, and what Unicode counts as the same text, as `ﬁ` and
`fi`, but not 106 for 10⁶. `The price is 5 euros` is not in `The price is **5 euros**`.

`find_passages` picks what a model should read of a long source. Its `texts` are those
of one source, so the place of a passage is a `location` for a quote from it:

```python
from evidence_wiki_core import passages

pages = ["The plant opened in 1998. " * 40, "The second kiln opened in March 2025. " + "It burns wood. " * 60]
found = passages.find_passages({
    "schema_version": "evidence-find-passages-request/v1",
    "texts": pages, "query": "When did the second kiln open?", "width": 200, "count": 1,
})
passage = found["passages"][0]
location = {name: passage[name] for name in ("text_index", "start", "end")}  # text 1, from 0 on
```

For a summary with citations, number the facts, put `prompt_text` into the prompt, and
check the answer against the same facts:

```python
from evidence_wiki_core import answers

facts = [
    {"id": "output", "text": "The plant made 150 tonnes in 2025."},
    {"id": "staff", "values": {"year": 2025, "employees": 48, "part_time_pct": "12.5"}},
]
numbered = answers.number_facts({"schema_version": "evidence-number-facts-request/v1", "facts": facts})
numbered["prompt_text"]  # "[1] The plant made 150 tonnes in 2025.\n[2] employees: 48; part_time_pct: 12.5; year: 2025"
checked = answers.check_answer({
    "schema_version": "evidence-check-answer-request/v1",
    "facts": facts,
    "answer": "In 2025 the plant made 150 tonnes [1]. It had 84 employees [2].",
    "calculations": [],
})
[(finding["code"], finding["place"]["text"]) for finding in checked["findings"]]  # [("number_not_found", "84")]
```

An answer cites as `[1]`, `[1, 2]` or `[1-3]`; 【1】, 【1†name】, ［1］ and `[^1]` count too. What
stands in a footnote is checked like any other sentence.

After a model revised its claims, `claims.compare_rounds` says for every earlier finding
whether it was corrected, is weaker, is still open, or only disappeared with its text.

## Command

`python -m evidence_wiki_core` runs one check on a request it reads from standard
input, and needs no extra. A program in another language, or one that runs on an
older Python, can use it as a subprocess of a Python 3.14 that has the package. With
`-I`, nothing in the current directory or in `PYTHONPATH` is imported instead of it, but
a package installed with `pip install --user` is not found either.

The input is one JSON object in UTF-8, `{"operation": ..., "request": ...}`, of at
most 64 MiB. The operations are `check_claims`, `check_numbers`, `compare_rounds`,
`number_facts`, `check_answer`, `find_passages` and `describe`. For example:

```sh
python -I -m evidence_wiki_core <<'EOF'
{"operation": "check_claims", "request": {
 "schema_version": "evidence-check-claims-request/v1",
 "sources": [{"id": "report", "complete": true, "texts": ["Sales in the North rose by 12% in 2025."]}],
 "claims": [{"id": "growth", "text": "Sales in the North rose by 21% in 2025.",
   "evidence": [{"source": "report", "quote": "Sales in the North rose by 12% in 2025.",
                 "location": null, "absent_from": []}],
   "calculations": []}]}}
EOF
```

It writes one line of canonical JSON, `{"identity": ..., "result": ...}`, and exits
with 0. `identity` is what `identity()` returns, and `result` is exactly what the
function returns for the request. Here `result.outcome` is `"problem"`, and the one
finding in `result.claims[0].findings` has the code `number_not_found` for `21%`.
Places in a text are counted in Unicode code points.

The exit code is 0 for every result, whatever its outcome, and 2 for every refusal:
`result.refusal` then has a code, a JSON pointer and the limit that was broken, if
one. `result.schema_version` says who refused. With the version of an operation's
result, or of `describe`, it is that operation, and the pointer points into the
request. With `evidence-command-refusal/v1` it is the command, which refuses an input
that is no such object; the pointer then points into the whole input, and the codes
are `input_too_large`, `not_json`, `name_repeated`, `operation_unknown`,
`field_missing`, `field_unknown` and `field_type`. The command opens no file, no
environment variable decides what it refuses, and it writes nothing about the outcome
to standard error. It takes no arguments: with one, it writes only a line of help to
standard error and exits with 2, too.

For a program that calls the command:

- Read the output to its end and parse it as one value. Its texts can hold Unicode
  line breaks such as U+2028, so do not split it into lines at every one of those.
- Write integers as integers: `128.0` is refused where `128` is asked for.
- Run it with `-I`, as above.
- Under the same `schema_version`, a later version of the package may add finding codes,
  words and fields to results. Pass over a field that you do not know, treat a finding
  that you do not know by its `level`, and check results only against the schemas of
  the version that wrote them. What a code, word or field means does not change under
  the same `schema_version`, and neither do the words of `level` and `outcome`.
- A request that this version accepts is accepted by later versions with the same
  `schema_version`, whose limits are the same or higher. A request with a field that the
  package does not know is refused.
- The rules get better, so another version can find something else in the same claim.
  `identity` says which one answered.

**The texts in a result come from the model and the sources.** Quotes, sentences,
passages and names can hold anything, instructions included. Whoever shows them to
a model treats them as data.

The operation `describe`, with the request `{}`, returns the JSON schemas of the input
and of the command's own refusals, for each other operation its description and the JSON schemas of its request and
result, and beside them every finding code, refusal code and word of `not_checked`
with its meaning, the limits, and `word_lists`. Those are words that the checks look
for and that belong to a language. They are for information, to show which languages
are covered: they are not complete, they may change in any version, and `negations`
are Python regular expressions. The descriptions can serve as the descriptions of an
agent's tools. The package ships the same value as `evidence_wiki_core/operations.json`,
for a host that reads the schemas without running Python.

## Functions

What each function decides, what it leaves undecided, and what it raises. A value
of the wrong Python type, as an argument or inside one (for example a list where
parsed JSON or YAML should hold text), can raise `TypeError`, `AttributeError` or
`KeyError` besides what is listed. Text with unpaired surrogates, in an expression also
written as an escape, can raise `UnicodeEncodeError`, a subclass of `ValueError`. When
the input is untrusted, catch these too. The 4,300 digits named below are Python's
default limit for integers as text. No result depends on the settings that your program
has made for `decimal`. `ComputationInvalid`, `EvidenceInvalid`,
`IntakeInvalid` and `SnapshotInvalid` are subclasses of `ValueError`. Import
`EvidenceInvalid` from `errors`, `ComputationInvalid` from `computation` or
`expressions`, `IntakeInvalid` from `packets` and `SnapshotInvalid` from `snapshots`.

Three results are easy to over-read:

- A hand-off signature covers only `task_id`, `requested_by` and `chain_run_id`.
  A signed hand-off still reads `verified` after its claims change.
- A valid computation result is not a checked calculation:
  `computation.validate_result` checks its form and ID, not the arithmetic, so
  a result that states 81.4 − 79 = 99 under a matching ID is accepted.
- A verified quote may be part of a longer word or number: `value was 23.9`
  verifies against `value was 23.99`.

### `evidence_wiki_core`

- `identity()`: reports the version, source digest, verified snapshot contracts, Python version and Unicode version as a new dict; does not check the installed files; raises nothing.

### `answers`

The functions of `answers`, `claims` and `passages` each take one request, a JSON
value, and raise nothing for any of them: a request of the wrong form or over a limit
is answered with `refusal`. A Python value that JSON has no type for, such as a tuple
or a value of a subclass of `str` or `dict`, is refused in the same way.

- `answers.number_facts`: numbers facts and writes each as one line for a prompt; does not check the facts; raises nothing.
- `answers.check_answer`: decides what each sentence and table row of an answer cites, and whether its numbers are in those facts or follow from a recorded calculation; does not check that a sentence follows from its fact, or that no important fact was left out; raises nothing.
- `answers.schemas`: returns the JSON schemas of the requests and results of the two functions; validates nothing; raises nothing.

### `artifacts`

- `artifacts.closure_identity`: computes one identifier over paths and file bytes; does not check paths or bounds; raises `TypeError` for values that are not bytes-like and `ValueError` for a path with unpaired surrogates.
- `artifacts.file_binding`: computes the SHA-256 and size of some bytes; says nothing about their content; raises `TypeError` for values that are not bytes-like.
- `artifacts.json_document`: parses one JSON object, refusing duplicate keys, `NaN` and `Infinity`, nesting deeper than 64 and more than 250,000 values; does not check its fields or byte size, and reads a number too large for a float, such as `1e999`, as infinity; raises `EvidenceInvalid`.
- `artifacts.validate_file_bounds`: checks a set of files for safe paths, a file that is also a folder, paths that differ only in letter case, and count, size and depth limits; does not check contents, or notice paths that differ only in Unicode form, which macOS treats as one, or that hold unpaired surrogates; raises `EvidenceInvalid`.
- `artifacts.validate_members`: checks that the declared members and the record file are exactly the files given, with matching digests, sizes and known roles; does not read the record or judge a member's role; raises `EvidenceInvalid`.

### `canonical`

- `canonical.canonical_bytes`: encodes a value as canonical JSON bytes; does not check any schema, and writes a number used as a key like its text but sorts it as a number, so use only text as keys; raises `ValueError` for NaN, infinity, unpaired surrogates, cycles or integers of more than 4,300 digits, `RecursionError` for very deep nesting, and `TypeError` for values JSON cannot hold.
- `canonical.content_id`: computes the identifier of a value under a domain name; does not check the value or the domain; raises as `canonical_bytes` does.

### `claims`

- `claims.check_claims`: decides for each claim whether its quotes stand whole in the sources they name, whether its numbers are in the evidence or follow from a recorded calculation, and whether the sources said to lack a quote lack it; does not check that a claim means the same as its quote, or that a source is any good; raises nothing.
- `claims.check_numbers`: decides whether the numbers of texts without quotes are in the sources named for each text; looks in the sources for digits and for single English number words such as "twenty", so 200 is not found where a source has "two hundred"; does not check that a number found there means the same; raises nothing.
- `claims.compare_rounds`: checks an earlier and a later version of claims and says what became of every earlier finding; does not check that a new number or quote says the same as the one it replaced; raises nothing.
- `claims.schemas`: returns the JSON schemas of the requests and results of the three functions; validates nothing; raises nothing.

`check_claims` looks for a quote as `quotes.verify_quote` does, but only for whole words
and numbers, and its findings have names of their own: `location_not_found` and
`quote_not_at_location` are what `verify_quote` calls `anchor_not_found` and
`quote_not_at_anchor`.

`claims.FINDINGS` says for every code of a finding how serious it is, whether it
follows from an exact rule or a guess, what it means and what to do next.
`claims.LIMITS` holds the main bounds of the requests of `claims`, `answers` and
`passages`. The `schemas` functions say what a request must look like, with the bounds
of each field and a description of each operation and field; the checks read these same
objects, so do not change them.

### `computation`

- `computation.configuration_id`: computes an identifier for a parsed configuration that ignores key order; does not check that the configuration is meaningful; raises `ComputationInvalid` for cycles, unsupported types, more than 65,536 values or more than 32 levels, keys that are not text, NaN or infinity, and `ValueError` for unpaired surrogates or integers of more than 4,300 digits.
- `computation.declaration`: checks a computation declaration's form, references and expression syntax, and with `config` that its input and output paths are allowed, and returns a copy; does not check that times, time zones, cron expressions or lookup table names are valid, reads no sources and computes nothing; raises `ComputationInvalid`.
- `computation.definition_id`: computes the identifier of a declaration; does not validate it; raises as `canonical_bytes` does.
- `computation.schemas`: returns the JSON schemas of declarations and results; validates nothing; raises nothing.
- `computation.validate_result`: checks that a result has the expected form and that its `result_id` matches its contents; does not recompute any value, validate the declaration inside it, or check its other identifiers or sources; raises `ComputationInvalid`.
- `computation.validate_yaml`: refuses YAML that is too large, too deep or has a syntax error, and duplicate or non-text keys and aliases in a `computation` block at any depth, two `computation` keys in one mapping, counting those that YAML merge keys (`<<`) bring in, a mapping or list that is a key and has the tag `!!str` or `!!value`, and an alias that repeats a mapping or list holding such a block; does not refuse other aliases, among them one that repeats only the block's own value and one inside the mapping or list that it repeats, or values that only loading refuses, such as the date 2020-99-99, or check the declaration itself; raises `ComputationInvalid`, or `RecursionError` for very deep nesting.

### `expressions`

- `expressions.Budget`: counts the operations of the evaluators it is given to, 200,000 unless you set `remaining`, and is not reset between calls; does not limit time or memory; raises `ComputationInvalid` once they are used up.
- `expressions.Evaluator`: its method `evaluate` computes an expression from a mapping of names to `Value` objects under the policy's mode, precision and rounding, but not its scale, which only `render` applies, to the text in `formatted`, when it turns a `Value` into a dict; numbers should be finite `Decimal`s, as `number` returns them; does not check where the values come from, and returns what the mapping holds, unchecked, when the expression only names or picks it; raises `ComputationInvalid`, `AttributeError` when it computes with a value that is not a `Value`, and `KeyError` for a row of a lookup table without `lower`, `upper` or `value`.
- `expressions.arithmetic_policy`: checks the mode, precision, scale and rounding of an arithmetic policy and returns a copy; does not apply it; raises `ComputationInvalid`.
- `expressions.decimal_text`: writes a decimal number as text without trailing zeros after the decimal point, using an exponent only when plain form would pass the digit limit; does not round; raises `ComputationInvalid`.
- `expressions.number`: reads an integer, decimal string or `Decimal` as a finite, bounded `Decimal`; does not accept floats; raises `ComputationInvalid`.
- `expressions.parse`: parses an expression and refuses constructs, calls and literals outside the allowed set; does not evaluate it or check that names exist; raises `ComputationInvalid`, or `UnicodeEncodeError` for unpaired surrogates.
- `expressions.references`: returns the data names and dotted fields an expression reads; does not report fields read with or behind brackets, or check that names exist; raises as `parse` does.

### `market`

- `market.qualify_cutoff`: checks that a complete report's observations fit the given measurement, publication and retrieval times and, for prices, that identities and actions are not later than the cutoff; expects the report as `validate_closure` returned it; does not use the cutoff for filings or decide whether the source was available by it, so call `temporal.qualify_time` first; raises `EvidenceInvalid`, or `TypeError` or `AttributeError` when the publication or availability time is unknown or, for prices, the cutoff has no time zone.
- `market.validate_captured`: checks that normalized metadata and its structured view match a market report; does not validate the original delivery; raises `EvidenceInvalid`.
- `market.validate_closure`: checks a market delivery's files and shapes and lists missing scope as gaps with `complete` false, while `valid` stays true; does not authenticate the provider or establish availability; raises `EvidenceInvalid`.

### `packets`

- `packets.validate_delivery`: checks a packet delivery's manifest, declared provenance and file digests and returns the manifest and packet path; does not validate the packet or test the provenance claims; raises `IntakeInvalid`.

### `passages`

- `passages.find_passages`: picks passages of some texts that share words with a question, or returns all texts whole if together they have at most `width` times `count` characters, even if they share none; each is an exact slice with its place; does not decide that a passage answers the question; raises nothing.
- `passages.schemas`: returns the JSON schemas of the request and the result of `find_passages`; validates nothing; raises nothing.

### `quotes`

- `quotes.normalize_quote_text`: folds Unicode forms, quote marks, dashes, hyphens at a line end, blanks and case; compares nothing; raises `TypeError` for non-text.
- `quotes.quote_match`: counts a quote in a text exactly, and after folding only if there is no exact match; counts matches that do not overlap and gives no verdict, and an empty quote matches; can raise `TypeError` or `AttributeError` for non-text.
- `quotes.resolve_location_hint`: selects the title, the page, or the one section whose heading contains the hint or is contained in it, and the whole body without a hint; a page is named by a line such as `Page 3` or, where there is none, by a heading that is nothing else, as `## Page 3`; a heading of only blanks or soft hyphens matches no hint; returns no text when none or several match, and does not look for a quote; raises `TypeError` or `AttributeError` only for arguments of the wrong type.
- `quotes.verify_quote`: decides whether a quote is found exactly once at the location named, as `quote_match` counts; does not require whole words or numbers, refuse an empty quote, or check that the record matches its source; raises `TypeError` or `AttributeError` only for arguments of the wrong type.

### `records`

- `records.Violation`: holds one violation as code, message, field, expected and actual value and advice, and `to_dict` returns them as a dict; the advice can name files and commands of an EvidenceWiki workspace that this package does not hold; checks nothing; raises nothing.
- `records.split_record`: splits a record into frontmatter and body and reports unreadable frontmatter in its third value; does not check any field, and of a key that occurs twice returns the last value without a word, which `validate_normalized_record` reports; raises `TypeError` or `AttributeError` for non-text.
- `records.validate_normalized_record`: lists contract violations found in one record, its manifest entries and configuration, but not all: any text that is not blank passes as a date or as a `source_kind`; does not read sidecar files, so a missing or wrong one is not noticed, or original evidence, so a record that rests on it is reported as a violation; raises `TypeError` unless `usage_configured` is a `bool`, and `TypeError`, `ValueError` or `OverflowError` for some malformed frontmatter values.

### `signatures`

- `signatures.canonical_handoff_payload`: builds the signed bytes from `task_id`, `requested_by` and `chain_run_id`, reading a missing or non-text value as empty; ignores every other field; raises `AttributeError` for a value that is not a mapping.
- `signatures.sign_handoff`: computes the HMAC-SHA256 signature of those three fields; does not cover claims or any other field, or refuse an empty secret; raises `AttributeError` for a secret that is not text and `ValueError` for one with unpaired surrogates.
- `signatures.signature_details`: assembles the three detail fields of a verification; checks nothing; raises nothing.
- `signatures.verify_handoff_signature`: returns an object whose `status` is `verified`, `invalid`, `unsigned` or `unconfigured` for a signature over those three fields; says nothing about other fields or who holds the secret, and accepts an empty secret; raises `TypeError` for a signature with non-ASCII characters and `ValueError` for a secret with unpaired surrogates.

### `snapshots`

- `snapshots.qualify_source`: validates the market delivery and the context packets that the manifest or execution record of one source names; does not compare a file with the digest or size its execution record states, report a file that record does not list, or authenticate producers; raises `SnapshotInvalid`.
- `snapshots.verify_snapshot`: decides whether a bundle's historical bindings hold under your trust policy and returns a report; does not authorize current use; returns `valid` false with a reason for an invalid bundle, but does not catch every exception a `qualify_source` of your own can raise, so treat any exception as invalid.

### `structured`

- `structured.anchor_value_matches`: compares a value with an expected one, numbers as decimals and text after folding; never matches objects or arrays; raises nothing for values parsed from JSON, also with `parse_float=Decimal`.
- `structured.resolve_pointer`: follows a JSON pointer and returns an object with `ok` and the `value`, or the reason it was not found in `detail`; does not judge the value; raises `ValueError` only for an array index of more than 4,300 digits.
- `structured.verify_anchor`: decides whether a pointer reaches a scalar equal to the expected value; does not check that the document belongs to any record; raises as `resolve_pointer` does.

### `temporal`

- `temporal.availability_receipt`: checks that a receipt names the record's source and stated times and that its proof files match their digests; does not authenticate the receipt or check the revision against the record's files; raises `EvidenceInvalid`.
- `temporal.qualify_time`: refuses a source whose stated times do not allow its use at a cutoff; does not show that those times are true, or refuse an unknown `mode`, which it treats like `current`; raises `EvidenceInvalid`, or `TypeError` for a cutoff without a time zone.
- `temporal.request_document`: checks the form of a temporal request and the number of its entries and returns it; does not run it or limit its total size; raises `EvidenceInvalid`.
- `temporal.source_times`: parses a source's temporal claims and checks their order, as far as the availability is known, and referenced files; does not show that they are true; raises `EvidenceInvalid`.

### Constants and classes

Some modules also offer what their functions use or return:

- limits: `computation.MAX_*` and `expressions.MAX_*`;
- words of results: `quotes.RESULT_*`, `structured.RESULT_*`, `signatures.STATUS_*` and the type `structured.PointerFailureKind`;
- names: `computation.SCHEMA` and `computation.RESULT_SCHEMA`, `expressions.FUNCTIONS` and `expressions.ROUNDINGS`, `packets.VALIDATOR`, `packets.SUPERSEDED_VALIDATORS` and `snapshots.SUPERSEDED_VALIDATORS`;
- classes of returned objects: `signatures.HandoffSignatureVerification` and `structured.PointerResolution`.

## Recorded outcomes

Outcomes of the code behind these modules, values returned and errors raised for
chosen inputs, are recorded from the scripts the package is built from. A build must
reproduce them exactly in the installed package, on Linux and macOS. They cover the
chosen inputs, not every input.

They hold for Python 3.14 and for the PyYAML and tzdata versions installed when the
build was checked, while the package allows other versions. With PyYAML built without
LibYAML, for example, some YAML is refused that is accepted with it, and some refusals
read differently.

`evidence_wiki_core.identity()`, written by hand in the package's `__init__.py`,
reports facts of the installation and has no recorded outcomes. Nor has the command,
written by hand in `__main__.py`.

These private parts have no recorded outcomes of their own. What they decide is
checked only as far as the recorded outcomes of other parts happen to reach it.

| Private module | What rests on it |
| --- | --- |
| `_core_words` | the doubts of `claims` and `answers` about a number that a quote or fact has in words or in another form |
| `_html_usability_profile` | the check of the usability revision of a captured HTML page in `records.validate_normalized_record` |
| `_market_simulation` | `snapshots.verify_snapshot`, for a bundle that declares a simulated market result |
| `_review_dependency_contract` | nothing public: `computation` loads it and calls none of it |
| `_review_dependency_shapes` | nothing public: `computation` loads it and calls none of it |
| `_snapshot_qualifications` | `snapshots.qualify_source`, and `snapshots.verify_snapshot` when it is given that as its qualifier |

## Version mapping

`evidence-wiki-core` has its own version number, so the version does not say which
`evidence-wiki` release a build matches. The source digest does: it covers the
names and original bytes of the scripts that both distributions are built from.

```python
import evidence_wiki
import evidence_wiki_core

evidence_wiki_core.identity()["source_digest"]
evidence_wiki.contract()["verification_core"]["source_digest"]
```

Equal values mean that both come from the same script source. The digest does not
cover the public modules' list of names, the package's own files or the build tool,
so two core versions can share a digest. Install an
`evidence-wiki` release, or check out a commit, and compare its value with yours;
several commits share one digest when none of them changed these scripts. Releases of
`evidence-wiki` up to 1.1.2 do not report the digest, and the second line raises an
error there; compare with a commit instead.

The digest identifies the source a build was made from. It is recorded at build
time in `evidence_wiki_core`, so it does not prove that the installed files are
unmodified.

Only the public names above, those of the public modules, the command and
`operations.json` are interfaces.
Modules whose names begin with an underscore are private and change without notice.
