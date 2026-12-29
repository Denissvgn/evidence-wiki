# Searches For Missing Evidence

`scripts/propose_searches.py` says what to search for when a question or a
required coverage facet has no accepted source. It proposes searches with their
exact words. **A person approves each one, and only then it is sent, once and
unchanged.**

```bash
python3 scripts/propose_searches.py propose --agent-id AGENT
python3 scripts/propose_searches.py list --status proposed
python3 scripts/propose_searches.py approve --proposal-id ID --reviewer NAME --review-ref TICKET
python3 scripts/propose_searches.py reject --proposal-id ID --reviewer NAME --reason "wrong country"
python3 scripts/propose_searches.py run --proposal-id ID
```

Every command takes `--project-root` and `--format json|text`. Only `run` sends
anything. The words of a search come from your question, so they can say what you
work on. Read them before you approve.

## What is proposed

| Evidence missing for | Words |
| --- | --- |
| A question that is open, in progress or blocked, names no source and has no facet with an accepted one | The question. |
| A required facet that does not pass | The telling words of the question, then those of the facet's description. |

While the check for retractions is switched on
([retraction-checks.md](retraction-checks.md)), a source that is retracted or has a
notice of concern does not count: its question or facet gets a proposal, unless it
has another source.

No model takes part. Telling words are the words without those that ask, join or
instruct. There are lists of such words for English, German, French, Spanish and
Russian, and rules for Japanese. A question in another language keeps all its
words. After "how", the word for what is measured is left out: "high" in "how high
is the fee in Madrid". If more words are left than a service gets, general words
such as "people" or "recent" go first. Names, words with a digit and the last words
of the question stay longest. If the question and the facet are in different
languages, only names and words with a digit come from the question.

A proposal holds only words that you can see. Signs without a picture, such as
zero-width signs, soft hyphens and marks for the writing direction, are left out,
and so is a word of more than 100 characters, except in a script without blanks.
**Persian and Indic words lose their joiners that way**, which can change how a word
looks and what it finds. Signs that a search service reads as operators are left out
too, such as quotation marks, colons and brackets, and AND, OR and NOT in capitals
are written small. **Letters that look alike are not told apart**: "fee" with a
Cyrillic "е" looks the same and finds something else.

| Service | Proposed for | Text |
| --- | --- | --- |
| `search` | every question and facet, except a facet whose source policy is `openalex_or_arxiv` | the whole question if it has at most 32 words, then its telling words |
| `openalex` | questions, and facets for academic sources | at most 10 telling words |
| `arxiv` | facets for academic sources, if the question can be in English | at most 10 telling words |
| `github` | questions that name code, and facets for an implementation | at most 4 telling words |

A service is used only if `integrations.discovery` is enabled and lists it, and
`search` only with a configured backend. `services_not_used` says why one is left
out. Where a host manages the use of evidence (`evidence_usage` in `research.yml`),
discovery is refused, so every proposal is one for you to do yourself. Where the
coverage of a question says which kinds of source it needs, only services for those
kinds are proposed. If no allowed service fits, the proposal
has `provider: null`: it is a search for you to do yourself.

A question or facet gets at most 3 proposals, a call stores at most 10 new ones,
and each asks for at most 10 results. `left_out` counts the rest, which the next
call stores. The same service, words and limit always have the same `proposal_id`.
So a search is stored once, and one that was rejected is not proposed again.

**What the proposals do not know.** They are made from words alone. They do not
translate, know no synonyms, and do not know which service holds the answer. A
question about a price also gets a search in OpenAlex. A facet described only in
general terms gives a general search. Reject what does not fit, or approve other
words.

## Approve

`approve` records who approves, when, and with `--review-ref` where the decision
was made. The approval holds for exactly this text, service and limit.

```bash
python3 scripts/propose_searches.py approve --proposal-id ID --reviewer NAME --query "flat rate self-employed Spain 2026"
```

Other words are another proposal. `--query` stores it, approved, for the same
question and service, and leaves the first one as it was. Your words are sent as
you write them, with any operators in them. A sign that nobody sees is refused and
named by its number, for example `U+200B ZERO WIDTH SPACE`.

`reject` also takes back an approval that was not used. A rejected or sent search
can be approved again.

Approval is refused:

- while a managed orchestration session is live,
- under the name of an agent that the workspace knows: the one that proposed the
  search or its first words, claimed or answered its question, or owns a run,
- for a proposal without a service.

### What an approval protects against, and what it does not

It protects against searches that nobody read: `run` sends no search without an
unused approval, no other words than the approved ones, not to another service,
and not twice.

**It does not prove that a person approved.** As with every review in a
workspace, the name of the reviewer is recorded and not checked. An agent that can
run commands can give any name, write the file with the proposals, or call a
search service without this command. `AGENTS.md` tells agents never to approve a
search. If that is not enough, run agents where they cannot write
`sources/discovery/` or reach the network, and approve and send from outside.

## Send

`run` sends the search through `scripts/discover_sources.py`. The discovery
switch, the list of allowed providers and the budget of a run stay in force. Pass
`--run-id` to count a search of `openalex` or `arxiv` in that run.

1. The settings of the service in `research.yml` are compared with those of the
   approval. Other settings refuse with `SEARCH_SERVICE_CHANGED`. Then `run` looks
   for the open source request of the facet, or adds a request with the words of the
   search for all its questions that still exist (`docs/source-delivery.md`).
2. Right before the request goes out, the whole URL or command line is compared with
   the approved one. Any difference refuses with `SEARCH_REQUEST_DIFFERS`.
3. The approval is marked as used, on the disk. Then the request goes out.
4. What is found is stored as candidates for that source request, as with any
   discovery. Candidates are not evidence: review and select them
   (`docs/source-discovery.md`).

An approval is used up by one sending, also if the request fails or the process
ends before the answer. The search then shows `outcome: failed` or
`outcome: unknown`, and needs a new approval to be sent again. A failed request is
not repeated, and a redirect is not followed. The message of a failed search says
that its approval is used. What fails before the request goes out, such as a
used-up budget, leaves the approval.

`search` does not tell its backend the limit of results; it keeps the first ones
that the ranking of candidates leaves. With `provider: command`, the words are one
argument of your command. No shell reads them, unless your command starts one. Give
the full path of your program: a relative one depends on the folder that `run` is
called from. The approval compares the command line, not what the program does.

## The store

`sources/discovery/search-proposals.jsonl` gets a line for each event: `proposed`,
`approved`, `rejected`, `sending`, `finished`. Lines are only added, under a lock.
A line that is damaged, or an order of events that no command writes, refuses
every command with `SEARCH_STORE_INVALID`. Restore the file from a backup then, or
move it away and propose again. A line that cannot be written whole is taken back.

**A restored file does not know what was sent since.** An approval in it may have
been used already, and `run` would send that search again. Reject every approved
search in a restored file before you run one, and approve again what you still
want.

The file is no evidence. No strict review, draft or open research session rests on
it, so to propose, approve or reject a search leaves every review current and every
session open.

**What a search brings in does count.** A source request, a candidate or a new
source is part of what reviews and sessions rest on, whoever adds it. Claims need a
new review then, and an open research session finds its material changed and can end
without an answer, after it paid for a draft. So let a session end before you run a
search or add sources, and start a new one with them. Where a host manages the use
of evidence, `run` is refused, as all discovery is.

The file holds the words of your questions and the names of reviewers. Of a
configured address it holds host and path, so **a key that is part of the path is
stored**. Give a key as a parameter instead. Of a configured command, only the name
of the program is stored. `list` shows the whole command line as `research.yml` has
it now, with any key in it.

## From Python, MCP and research sessions

These calls return the searches that `propose` would store, with the status
`not_stored`, and the stored ones with their decisions, under `known`. They store,
approve and send nothing.

| Where | Call |
| --- | --- |
| Library | `ws.source_requests.search_proposals(question_slugs=None)` |
| Research session | `session.search_proposals()`, for the originals that are not accepted |
| `evidence-wiki agent` | `search-proposals` |
| MCP | `search_proposals`, or `research_search_proposals` with host-selected research tools |

Call it when a session ends without an answer because a source is missing: with
the reason `insufficient_evidence`, or with `unsupported_claim` where a required
facet has no source. Then run `propose` for these questions, and let a person
decide. The decision and the other documents of the session do not change. The
result is empty if every question has its sources, so a session that ended for
another reason gets no proposals.

There is no call to approve or send from the library or MCP.
