# evidence-wiki-core

The verification building blocks of [EvidenceWiki](https://github.com/Denissvgn/evidence-wiki)
as a library. No module opens a workspace; each function works on the values it is
given. Three of them can also read files of the installation. For a market delivery of
prices, `market.validate_closure`, `snapshots.qualify_source` and
`snapshots.verify_snapshot` read time zone data. For a source that holds a context
packet, `snapshots.qualify_source` reads the files of the installed `llm-wiki-engine`,
also when `snapshots.verify_snapshot` calls it. Requires Python 3.14 or newer on Linux
or macOS.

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
| (none) | nothing | `canonical`, `errors`, `expressions`, `quotes`, `signatures`, `structured` |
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

Offline snapshot verification refuses unless a qualifier for the captured sources
is passed:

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

## Functions

What each function decides, what it leaves undecided, and what it raises. A value
of the wrong Python type, as an argument or inside one (for example a list where
parsed JSON or YAML should hold text), can raise `TypeError`, `AttributeError` or
`KeyError` besides what is listed. Text with unpaired surrogates can raise
`UnicodeEncodeError`, a subclass of `ValueError`. When the input is untrusted,
catch these too. `ComputationInvalid`, `EvidenceInvalid`,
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

### `artifacts`

- `artifacts.closure_identity`: computes one identifier over paths and file bytes; does not check paths or bounds; raises `TypeError` for values that are not bytes and `ValueError` for a path with unpaired surrogates.
- `artifacts.file_binding`: computes the SHA-256 and size of some bytes; says nothing about their content; raises `TypeError` for values that are not bytes.
- `artifacts.json_document`: parses one JSON object, refusing duplicate keys, `NaN` and `Infinity`, nesting deeper than 64 and more than 250,000 values; does not check its fields or byte size, and reads a number too large for a float, such as `1e999`, as infinity; raises `EvidenceInvalid`.
- `artifacts.validate_file_bounds`: checks a set of files for safe paths, a file that is also a folder, paths that differ only in letter case, and count, size and depth limits; does not check contents, or notice paths that differ only in Unicode form, which macOS treats as one, or that hold unpaired surrogates; raises `EvidenceInvalid`.
- `artifacts.validate_members`: checks that the declared members and the record file are exactly the files given, with matching digests, sizes and known roles; does not read the record or judge a member's role; raises `EvidenceInvalid`.

### `canonical`

- `canonical.canonical_bytes`: encodes a value as canonical JSON bytes; does not check any schema, and encodes a number used as a key like its text; raises `ValueError` for NaN, infinity, unpaired surrogates, cycles or integers of more than 4,300 digits, `RecursionError` for very deep nesting, and `TypeError` for values JSON cannot hold.
- `canonical.content_id`: computes the identifier of a value under a domain name; does not check the value or the domain; raises as `canonical_bytes` does.

### `computation`

- `computation.configuration_id`: computes an identifier for a parsed configuration that ignores key order; does not check that the configuration is meaningful; raises `ComputationInvalid` for cycles, unsupported types, more than 65,536 values or more than 32 levels, keys that are not text, NaN or infinity, and `ValueError` for unpaired surrogates or integers of more than 4,300 digits.
- `computation.declaration`: checks a computation declaration's form, references and expression syntax, and with `config` that its input and output paths are allowed, and returns a copy; does not check that times, time zones, cron expressions or lookup table names are valid, reads no sources and computes nothing; raises `ComputationInvalid`.
- `computation.definition_id`: computes the identifier of a declaration; does not validate it; raises as `canonical_bytes` does.
- `computation.schemas`: returns the JSON schemas of declarations and results; validates nothing; raises nothing.
- `computation.validate_result`: checks that a result has the expected form and that its `result_id` matches its contents; does not recompute any value, validate the declaration inside it, or check its other identifiers or sources; raises `ComputationInvalid`.
- `computation.validate_yaml`: refuses YAML that is too large, too deep or does not parse, and duplicate or non-text keys and aliases in a `computation` block at any depth, two `computation` keys in one mapping, counting those that YAML merge keys (`<<`) bring in, a mapping or list that is a key and has the tag `!!str` or `!!value`, and an alias that repeats a mapping or list holding such a block; does not refuse other aliases, among them one that repeats only the block's own value, or check the declaration itself; raises `ComputationInvalid`, or `RecursionError` for very deep nesting.

### `expressions`

- `expressions.Budget`: counts the operations of the evaluators it is given to, 200,000 unless you set `remaining`, and is not reset between calls; does not limit time or memory; raises `ComputationInvalid` once they are used up.
- `expressions.Evaluator`: its method `evaluate` computes an expression from a mapping of names to `Value` objects under the policy's mode, precision and rounding, but not its scale, which only `render` applies when it turns a `Value` into a dict; numbers should be `Decimal`, as `number` returns them; does not check where the values come from, and returns what the mapping holds, unchecked, when the expression is only a name; raises `ComputationInvalid`, `AttributeError` when it computes with a value that is not a `Value`, and `KeyError` for a row of a lookup table without `lower`, `upper` or `value`.
- `expressions.arithmetic_policy`: checks the mode, precision, scale and rounding of an arithmetic policy and returns a copy; does not apply it; raises `ComputationInvalid`.
- `expressions.decimal_text`: writes a decimal number as text without trailing zeros after the decimal point, using an exponent only when plain form would pass the digit limit; does not round; raises `ComputationInvalid`.
- `expressions.number`: reads an integer, decimal string or `Decimal` as a finite, bounded `Decimal`; does not accept floats; raises `ComputationInvalid`.
- `expressions.parse`: parses an expression and refuses constructs, calls and literals outside the allowed set; does not evaluate it or check that names exist; raises `ComputationInvalid`, or `UnicodeEncodeError` for unpaired surrogates.
- `expressions.references`: returns the data names and dotted fields an expression reads; does not report fields read with brackets or check that names exist; raises as `parse` does.

### `market`

- `market.qualify_cutoff`: checks that a complete report's observations fit the given measurement, publication and retrieval times and, for prices, that identities and actions are not later than the cutoff; does not use the cutoff for filings or decide whether the source was available by it, so call `temporal.qualify_time` first; raises `EvidenceInvalid`, or `TypeError` or `AttributeError` when the publication or availability time is unknown.
- `market.validate_captured`: checks that normalized metadata and its structured view match a market report; does not validate the original delivery; raises `EvidenceInvalid`.
- `market.validate_closure`: checks a market delivery's files and shapes and lists missing scope as gaps with `complete` false, while `valid` stays true; does not authenticate the provider or establish availability; raises `EvidenceInvalid`.

### `packets`

- `packets.validate_delivery`: checks a packet delivery's manifest, declared provenance and file digests and returns the manifest and packet path; does not validate the packet or test the provenance claims; raises `IntakeInvalid`.

### `quotes`

- `quotes.normalize_quote_text`: folds Unicode forms, quote marks, dashes, line-break hyphens, blanks and case; compares nothing; raises `TypeError` for non-text.
- `quotes.quote_match`: counts a quote in a text exactly, and after folding only if there is no exact match; counts overlapping matches once and gives no verdict, and an empty quote matches; raises `TypeError` or `AttributeError` for non-text.
- `quotes.resolve_location_hint`: selects the title, the page, or the one section whose heading contains the hint or is contained in it, and the whole body without a hint; a heading of only blanks or soft hyphens matches no hint; returns no text when none or several match, and does not look for a quote; raises `TypeError` or `AttributeError` only for arguments of the wrong type.
- `quotes.verify_quote`: decides whether a quote is found exactly once at the location named, as `quote_match` counts; does not require whole words or numbers, refuse an empty quote, or check that the record matches its source; raises `TypeError` or `AttributeError` only for arguments of the wrong type.

### `records`

- `records.Violation`: holds one violation as code, message, field, expected and actual value and advice, and `to_dict` returns them as a dict; the advice can name files and commands of an EvidenceWiki workspace that this package does not hold; checks nothing; raises nothing.
- `records.split_record`: splits a record into frontmatter and body and reports unreadable frontmatter in its third value; does not check any field, or notice a key that occurs twice, of which the last one counts; raises `TypeError` or `AttributeError` for non-text.
- `records.validate_normalized_record`: lists the contract violations that can be decided from one record, its manifest entries and configuration; does not read sidecar files or original evidence, so records that need them are reported as violations, and does not notice a frontmatter key that occurs twice; raises `TypeError` unless `usage_configured` is a `bool`, and `TypeError`, `ValueError` or `OverflowError` for some malformed frontmatter values.

### `signatures`

- `signatures.canonical_handoff_payload`: builds the signed bytes from `task_id`, `requested_by` and `chain_run_id`, reading a missing or non-text value as empty; ignores every other field; raises `AttributeError` for a value that is not a mapping.
- `signatures.sign_handoff`: computes the HMAC-SHA256 signature of those three fields; does not cover claims or any other field, or refuse an empty secret; raises `AttributeError` for a secret that is not text and `ValueError` for one with unpaired surrogates.
- `signatures.signature_details`: assembles the three detail fields of a verification; checks nothing; raises nothing.
- `signatures.verify_handoff_signature`: returns an object whose `status` is `verified`, `invalid`, `unsigned` or `unconfigured` for a signature over those three fields; says nothing about other fields or who holds the secret, and accepts an empty secret; raises `TypeError` for a signature with non-ASCII characters and `ValueError` for a secret with unpaired surrogates.

### `snapshots`

- `snapshots.qualify_source`: validates the market delivery and the context packets that the manifest or execution record of one source names; does not compare a file with the digest or size its execution record states, report other files or authenticate producers; raises `SnapshotInvalid`.
- `snapshots.verify_snapshot`: decides whether a bundle's historical bindings hold under your trust policy and returns a report; does not authorize current use; returns `valid` false with a reason for an invalid bundle, but does not catch every exception a `qualify_source` of your own can raise, so treat any exception as invalid.

### `structured`

- `structured.anchor_value_matches`: compares a value with an expected one, numbers as decimals and text after folding; never matches objects or arrays; raises nothing for values parsed from JSON.
- `structured.resolve_pointer`: follows a JSON pointer and returns the value or the reason it was not found; does not judge the value; raises `ValueError` only for an array index of more than 4,300 digits.
- `structured.verify_anchor`: decides whether a pointer reaches a scalar equal to the expected value; does not check that the document belongs to any record; raises as `resolve_pointer` does.

### `temporal`

- `temporal.availability_receipt`: checks that a receipt names the record's source and stated times and that its proof files match their digests; does not authenticate the receipt or check the revision against the record's files; raises `EvidenceInvalid`.
- `temporal.qualify_time`: refuses a source whose stated times do not allow its use at a cutoff; does not show that those times are true, or refuse an unknown `mode`, which it treats like `current`; raises `EvidenceInvalid`.
- `temporal.request_document`: checks the form of a temporal request and the number of its entries and returns it; does not run it or limit its total size; raises `EvidenceInvalid`.
- `temporal.source_times`: parses a source's temporal claims and checks their order and referenced files; does not show that they are true; raises `EvidenceInvalid`.

## Recorded outcomes

Outcomes of the code behind these modules, values returned and errors raised for
chosen inputs, are recorded from the scripts the package is built from. A build must
reproduce them exactly in the installed package, on Linux and macOS. They cover the
chosen inputs, not every input.

They hold for the PyYAML and tzdata versions installed when the build was checked,
while the extras allow other versions; with PyYAML 6.0.2 built without LibYAML,
for example, some YAML refusals read differently.

`evidence_wiki_core.identity()`, written by hand in the package's `__init__.py`,
reports facts of the installation and has no recorded outcomes.

These private parts have no recorded outcomes of their own. What they decide is
checked only as far as the recorded outcomes of other parts happen to reach it.

| Private module | What rests on it |
| --- | --- |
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
`evidence-wiki` up to 1.1.2 do not report the digest, and the second line raises
`KeyError` there; compare with a commit instead.

The digest identifies the source a build was made from. It is recorded at build
time in `evidence_wiki_core`, so it does not prove that the installed files are
unmodified.

Only the public names above and those of the public modules are interfaces.
Modules whose names begin with an underscore are private and change without notice.
