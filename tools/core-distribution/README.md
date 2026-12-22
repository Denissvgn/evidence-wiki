# evidence-wiki-core

The verification building blocks of [EvidenceWiki](https://github.com/Denissvgn/evidence-wiki)
as a library. No module opens a workspace; each function works on the values it is
given. Requires Python 3.14 or newer on Linux or macOS.

## Installation

The base install has no dependencies. Some modules need an extra:

| Extra | Adds | Needed by |
| --- | --- | --- |
| (none) | nothing | `canonical`, `errors`, `expressions`, `quotes`, `signatures`, `structured` |
| `records` | PyYAML | `artifacts`, `computation`, `packets`, `records`, `temporal` |
| `snapshots` | PyYAML, tzdata, `llm-wiki-engine` | `market`, `snapshots` |

Install the extra a module needs even if its import succeeds without it. Without time
zone data `market` refuses valid timezones, and without `llm-wiki-engine` a snapshot
that holds a context packet does not verify.

Importing `evidence_wiki_core` imports none of its modules.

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

Only the public modules above are interfaces. Modules whose names begin with an
underscore are private and change without notice.
