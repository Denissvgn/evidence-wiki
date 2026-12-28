# Retraction Checks

A workspace can look up in Crossref whether the papers it cites were retracted. A retracted source is then named by
lint and stops a publication. The check is off unless a person switches it on.

A source without a recorded notice is not shown to be sound. Crossref lists what publishers and Retraction Watch
told it. It says nothing about errors that nobody reported.

## Switch It On

```yaml
integrations:
  retractions:
    enabled: true        # reports, lint findings and the publication gate
    allow_network: true  # allows check_retractions.py --live
    max_age_days: 30     # how long "nothing recorded" holds
```

No other switch turns this on, and this one turns nothing else on. Misspelled or wrongly typed keys do not count as
off: lint reports HIGH `retraction_config_invalid`.

## Look Up

```bash
python3 scripts/check_retractions.py --live --format json
python3 scripts/check_retractions.py --format json
```

With `--live` the command asks `api.crossref.org` about every source that has a DOI, or about each `--source-id`,
with at most one request a second. Without it, the command only reports what is stored. Run it again after new
sources arrive, and before a publication: the workspace asks nothing by itself.

**Only the DOI leaves the machine**, with a user agent that names the tool. No title, question, project name or
address of a person is sent. Crossref, and the network in between, do see which DOIs one machine asks about.

The exit code is 1 when a source is retracted or has a concern, or when the stored file cannot be read whole; 2 when
the command is refused; and 0 otherwise. 0 includes sources whose state is unknown.

## Status

| Status | Meaning |
| --- | --- |
| `retracted` | Crossref lists a retraction, withdrawal or removal |
| `concern` | An expression of concern, a partial retraction, or a reinstatement after a retraction |
| `none_recorded` | No such notice was listed when Crossref was asked. It does not mean the source is sound |
| `unknown` | Not known; `reason` says why |

Corrections, errata and new versions are listed in `notices` and change no status.

Some publishers mark a retraction only in the title. These forms count as such a notice (`asserted_by: title`, no
DOI, no date), in capitals or not:

- a title that begins with `RETRACTED`, `WITHDRAWN` or `REMOVED` and a colon, also with `ARTICLE`, `CHAPTER`,
  `PAPER` or `BOOK` between them;
- a title that is only one of the three words.

A mark does not count for a work that is itself a notice. Marks in any other wording or place are not seen.

| Reason for `unknown` | Meaning |
| --- | --- |
| `no_doi` | The source has no DOI field. Preprints often have none |
| `unusable_doi` | The DOI field holds something that is not a DOI, or has a `?` or `#`. Nothing is sent |
| `not_looked_up` | Nothing is stored yet |
| `doi_changed` | The stored answer is for another DOI, or the DOI was removed |
| `stale` | "Nothing recorded" is older than `max_age_days` |
| `record_invalid` | The stored line cannot be read |
| `not_found` | Crossref has no such DOI; DOIs of other registries, such as arXiv's, end here |
| `network` | The request failed |
| `answer_invalid` | The answer was not as expected |

Answers are kept in `sources/retractions.jsonl`, the latest for each source and DOI.

- A DOI counts for every source that names it. A paper fetched again under another id stays flagged.
- Of two answers the later one counts. A flagged one wins a tie. An answer dated more than a day ahead of now, as
  from a clock that ran ahead, counts below every other.
- A recorded retraction or concern does not age, and a failed look-up does not replace it.
- It also stands when the DOI of the source is changed or removed, until Crossref has answered for the DOI that the
  source has then. A person can end it by accepting it.
- Where the file cannot be read whole (no access, too large, a damaged line), lint reports HIGH
  `retraction_store_invalid` and `--live` writes nothing. Repair the file or restore it from a copy.

A look-up does not make strict reviews stale: the file is not part of what they rest on. Each publication still reads
it.

## What Changes While the Switch Is On

Only sources that an **answered** question cites are judged.

| Source | Lint | Publication |
| --- | --- | --- |
| Retracted | HIGH `source_retracted` | `no_ship`, under `source_quality` |
| Concern | MEDIUM `source_retraction_concern` | `attention_required`, under `source_quality` |
| Unknown, with a DOI | LOW `source_retraction_unknown` | no change; counted |
| Unknown, without a DOI | none | no change; counted |

The finding names the notice and its date. The plain `publication_readiness.py` report also has `retraction_checks`,
with the counts and the unknown sources. Reports that other commands keep or sign hold no counts, only the findings.

In strict mode a flagged source also keeps the question out of the strict release. `publication_readiness.py` then
names it under `reasons.source_quality`, beside `strict_evidence`, and gives `no_ship` for a retraction.

## Research Sessions

A managed research session reads the same records at each step, while the switch is on.

- It pays for no review and no examination of a claim on a retracted source or on one with a concern. A claim that
  rests on such a premise counts too. The claim gets a repair from another source where the policy permits one.
  Otherwise the session ends as `abstained`, or gives a partial result where the policy allows that.
- Where disagreement between reviewers is resolved, such a claim without a repair ends the session as `rejected`,
  `mechanical_failure`, and there is no partial result.
- A claim that a calculation takes as its premise is not repaired: a repair has to keep it.
- Where the switch is on but the setting or the stored file cannot be read, the session pays for nothing and ends as
  `abstained`, `mechanical_failure`.
- A worker that drafts or repairs is not shown a marked source. Where every permitted source is marked, the session
  ends as `abstained`, `insufficient_evidence`, without a paid call. A worker that repairs one claim of the claims file
  still sees the quote that this claim holds now.
- Where a draft was refused for its quotes and one of its sources is marked before the repair, the claims on that source
  are left out of the repair. If no other quote failed, the session ends.
- A look-up during a session does not end it. The next step reads the new answer.
- An accepted review on an answered question counts, as at publication.

A mark that is recorded after a review was paid for still stops the release.

## Answers About a Retraction

An answer may have to cite a retracted paper, for example to say that it was retracted. A person who did not write
the answer reads the notices and accepts them. The lint finding, and `check_retractions.py`, print a **notices id**
for each flagged source. The review needs it, once for each source:

```bash
python3 scripts/question_resolve.py review --slug SLUG --policy retracted_source --notices ID --verdict accepted --reviewed-by NAME
```

An id that is not the current one is refused, and the refusal shows what is recorded now. So nothing is accepted that
was recorded after the person read it. The library and the MCP server cannot accept a retraction.

The entry lists what was accepted under `accepted_notices`: each notice by type, DOI and date, and that the source is
retracted. A later look-up that finds the same leaves the review valid. A new notice, a retraction after a concern,
or another flagged source needs a new review. A new answer drops the review. The finding stays as LOW, and the report
counts it under `accepted_by_review`. The answer export carries `accepted_notices`.

`--verdict rejected` needs no id and returns the question to `open`. Agents do not accept these reviews.

## Limits

- The check covers works with a DOI that Crossref knows.
- A research session asks Crossref nothing. It reads what is stored, so look up before a session. A look-up that writes
  in the very moment in which a session compares the workspace can still end it.
- A notice that reaches Crossref after the last look-up is not seen until the next one.
- A retraction that neither Crossref's notices nor the start of the title state is not seen.
- Whoever can write to the workspace can delete or edit `sources/retractions.jsonl`, the sources and
  `research.yml`. A deleted record leaves the source `unknown`, which stops no publication.
