#!/usr/bin/env python3
"""Find possible contradictions between the claims of a workspace.

The claims are the grounded claims of the answered questions and the structured claims of the wiki pages.
``pairs`` lists the pairs of them that may contradict each other. ``request`` prints the question about a pair to a
model, of any two claims of the workspace. ``check`` checks the model's answer: its shape, its quotes and its values.

Nothing is written, nothing goes to a network or a model, and no result says that a contradiction is confirmed: for
one that a person accepts, ``check`` returns the text of a page to file under ``wiki/claims/``. No text of a source
with usage restrictions, or of a claim that rests on one, is shown.
"""

from __future__ import annotations

import os

# Refuse before importing any sibling module, which would write its bytecode into the workspace.
if os.name == "nt":
    raise SystemExit(
        "refused (PLATFORM_UNSUPPORTED): EvidenceWiki runs on Linux and macOS; native Windows is not supported."
    )

import argparse
import json
import sys
import unicodedata
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

try:
    import yaml
except ImportError as exc:  # pragma: no cover - environment guard
    raise SystemExit("PyYAML is required to read workspace pages") from exc

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import _claim_findings
import _contradictions
import _core_passages
from _script_errors import ScriptRefusal, emit_refusal, is_refusal, json_mode_requested
from _workspace_module_loader import load_workspace_module

EXIT_OK = 0
EXIT_REFUSED_RESULT = 1
EXIT_INVALID = 2
MOST_SHOWN = 200
# The most bytes of a file of answers or results, and the size of a passage for a claim without quotes.
_MOST_BYTES = 16 * 1024 * 1024
_PASSAGE_WIDTH, _MOST_PASSAGES = 800, 4
NOTICE = (
    "These are possible contradictions, picked by words and values. No contradiction is confirmed, nothing was "
    "written and no verdict changed. A pair that is not listed can still conflict."
)

_SIBLING_CACHE: dict[str, ModuleType] = {}


def load_sibling_module(stem: str) -> ModuleType:
    if stem not in _SIBLING_CACHE:
        _SIBLING_CACHE[stem] = load_workspace_module(_SCRIPT_DIR, stem)
    return _SIBLING_CACHE[stem]


def _invalid(message: str, remediation: str | None = None) -> ScriptRefusal:
    return ScriptRefusal("VALUE_INVALID", message, exit_code=EXIT_INVALID, remediation=remediation)


class Workspace:
    """The claims of a workspace and the records of their sources. Everything is read, nothing is written."""

    def __init__(self, root: Path) -> None:
        verifier = load_sibling_module("verify_quotes")
        self.root = root
        try:
            self.config = verifier.load_config(root)
        except (OSError, UnicodeError, yaml.YAMLError) as exc:
            raise ScriptRefusal(
                "CONFIG_INVALID", f"research.yml cannot be read: {type(exc).__name__}", exit_code=EXIT_INVALID
            ) from exc
        self._verifier = verifier
        self._cache = verifier.EvidenceCache()
        self._records: dict[str, tuple[dict[str, Any], str] | None] = {}
        self._unreadable: set[str] = set()
        self._restricted: dict[str, bool] = {}
        self._restriction = _claim_findings.usage_restriction(
            root, self.config, lambda: load_sibling_module("_usage_gate")
        )
        # Claims that cannot be compared, by why.
        self.left_out: dict[str, Any] = {"pages_unreadable": [], "grounding_invalid": [], "claims_without_quote": 0}
        self._claim_restricted: dict[int, bool] = {}
        self._manifest: dict[str, dict[str, Any]] | None = None
        wiki = self.config.get("wiki") if isinstance(self.config.get("wiki"), dict) else {}
        self.wiki_root = load_sibling_module("question_status").validate_workspace_relative_path(
            wiki.get("root", "wiki"), "wiki.root"
        )
        self.claims = [*self._grounded(), *self._structured()]

    def _grounded(self) -> list[dict[str, Any]]:
        """The grounded claims of the answered questions. Entries with the same claim text are one claim."""
        lint = load_sibling_module("lint")
        questions = load_sibling_module("question_status").questions_directory(self.root, self.config)
        claims = []
        for page in sorted(questions.glob("*.md")):
            where = lint.project_relative(self.root, page)
            frontmatter, error = lint.load_frontmatter(page)
            if frontmatter is None or error:
                self.left_out["pages_unreadable"].append(where)
                continue
            if frontmatter.get("status") != "answered":
                continue
            try:
                entries = self._verifier.grounding_entries(frontmatter, page.stem)
            except Exception:  # its message can repeat a text of the page
                self.left_out["grounding_invalid"].append(where)
                continue
            grouped: dict[str, list[tuple[int, dict[str, Any]]]] = {}
            for index, entry in enumerate(entries):
                grouped.setdefault(" ".join(entry["claim"].split()), []).append((index, entry))
            for text, rows in grouped.items():
                quotes = [
                    {"source": entry["source_id"], "quote": entry["quote"]} for _, entry in rows if "quote" in entry
                ]
                if not quotes:  # an answer about it could quote nothing
                    self.left_out["claims_without_quote"] += 1
                    continue
                claims.append({
                    "id": f"{where} grounding[{rows[0][0]}]",
                    "kind": "grounded",
                    "text": text,
                    "question": page.stem,
                    "sources": list(dict.fromkeys(entry["source_id"] for _, entry in rows)),
                    "quotes": quotes,
                    "key": None,
                })
        return claims

    def _structured(self) -> list[dict[str, Any]]:
        """The valid structured claims of the wiki pages, as ``lint`` collects them.

        Those that ``lint`` reports as a conflict, with one key and another value or object, are marked: they are
        compared with nothing.
        """
        lint = load_sibling_module("lint")
        wiki = self.root / self.wiki_root
        records = lint.collect_claims(self.root, wiki, lint.markdown_files(wiki), {"issues": [], "stats": {}})
        said: dict[tuple[str, ...], set[tuple[str, str]]] = {}
        for record in records:
            said.setdefault(lint.claim_group_key(record), set()).add(lint.claim_comparable(record))
        claims = []
        for record in records:
            value = record.value
            if value is not None and not isinstance(value, str):
                value = lint.normalize_claim_scalar(value)
            parts = [record.subject, record.predicate, record.object, value, record.unit]
            parts.append(f"({record.scope})" if record.scope else "")
            key = lint.claim_group_key(record)
            claims.append({
                "id": record.location,
                "kind": "structured",
                "text": " ".join(" ".join(part.split()) for part in parts if part),
                "question": None,
                "sources": list(record.source_ids),
                "quotes": [],
                "key": key,
                "in_conflict": len(said[key]) > 1,
            })
        return claims

    def question(self, slug: str) -> str:
        """The slug of a question page that exists."""
        directory = load_sibling_module("question_status").questions_directory(self.root, self.config)
        slug = self._verifier.validate_slug(slug)
        if not (directory / f"{slug}.md").is_file():
            raise ScriptRefusal("QUESTION_UNKNOWN", f"Unknown question slug: {slug}", exit_code=EXIT_INVALID)
        return slug

    def record(self, source_id: str) -> tuple[dict[str, Any], str] | None:
        """The frontmatter and body of a source's normalized record, or ``None``."""
        if source_id not in self._records:
            try:
                path = self._verifier.normalized_record_path(self.root, self.config, source_id)[0]
                self._records[source_id] = self._cache.record(path) if path.is_file() else None
            except (Exception, SystemExit):
                self._records[source_id] = None
                self._unreadable.add(source_id)
        return self._records[source_id]

    def restricted(self, pair: dict[str, Any]) -> bool:
        """Whether a source of a claim of a pair has usage restrictions."""
        return any([self.claim_restricted(claim) for claim in pair["claims"]])

    def claim_restricted(self, claim: dict[str, Any]) -> bool:
        """Whether a source of a claim has usage restrictions. What cannot be read counts so."""
        if id(claim) not in self._claim_restricted:
            found = False
            for source_id in claim["sources"]:
                if source_id not in self._restricted:
                    record = self.record(source_id)
                    self._restricted[source_id] = source_id in self._unreadable or self._restriction(
                        source_id, record[0] if record else {}
                    )
                found = found or self._restricted[source_id]
            self._claim_restricted[id(claim)] = found
        return self._claim_restricted[id(claim)]

    def texts(self, source_id: str) -> list[str]:
        """The body and the title of a source, in which a quote is looked for."""
        record = self.record(source_id)
        if record is None:
            return []
        title = record[0].get("title")
        return [text for text in (record[1], title) if isinstance(text, str) and text.strip()]

    def manifest_entry(self, source_id: str) -> dict[str, Any]:
        """The manifest entry of a source, or an empty one. The manifest is read once, when first asked for."""
        if self._manifest is None:
            self._manifest = {}
            sources = self.config.get("sources") if isinstance(self.config.get("sources"), dict) else {}
            relative = load_sibling_module("question_status").validate_workspace_relative_path(
                sources.get("manifest_path", "sources/manifest.jsonl"), "sources.manifest_path"
            )
            try:
                lines = (self.root / relative).read_text(encoding="utf-8").splitlines()
            except (OSError, UnicodeError):
                lines = []
            for line in lines:
                try:
                    entry = json.loads(line)
                except (ValueError, RecursionError):
                    continue
                if isinstance(entry, dict) and isinstance(entry.get("id"), str):
                    self._manifest[entry["id"]] = entry
        return self._manifest.get(source_id, {})

    def about(self, source_id: str) -> dict[str, Any]:
        """The title and dates of a source, as far as its record and its manifest entry have them.

        The dates a delivery recorded are in the ``provenance`` of both.
        """
        record = self.record(source_id)
        frontmatter = record[0] if record else {}
        entry = self.manifest_entry(source_id)
        places = [
            place for place in (frontmatter, frontmatter.get("provenance"), entry.get("provenance"), entry)
            if isinstance(place, dict)
        ]
        # A delivery can give its dates together, as ``date_metadata``.
        places += [place["date_metadata"] for place in places if isinstance(place.get("date_metadata"), dict)]

        def first(*found: tuple[str, ...]) -> str | None:
            for name in found:
                for place in places:
                    value = place.get(name)
                    if value and not isinstance(value, (dict, list)):
                        return str(value)
            return None

        title = frontmatter.get("title")
        academic = frontmatter.get("academic")
        year = academic.get("publication_year") if isinstance(academic, dict) else None
        return {
            "source": source_id,
            "title": title if isinstance(title, str) and title.strip() else None,
            "date": first("date", "publication_date") or (str(year) if year else None),
            "effective_date": first("effective_date"),
        }

    def prepared(self, pair: dict[str, Any]) -> dict[str, Any]:
        """The pair with what its request shows of the sources, and a passage of each for a claim without quotes."""
        claims = []
        for claim in pair["claims"]:
            passages = []
            if not claim["quotes"]:
                for source_id in sorted(claim["sources"])[:_MOST_PASSAGES]:
                    record = self.record(source_id)
                    if record is not None and record[1].strip() and claim["text"]:
                        found = _core_passages.excerpt(record[1], claim["text"][:4096], width=_PASSAGE_WIDTH)
                        passages.append({"source": source_id, "text": found["text"]})
            claims.append({**claim, "passages": passages})
        return self.dated({**pair, "claims": claims})

    def dated(self, pair: dict[str, Any]) -> dict[str, Any]:
        """The pair with the title and dates of each source of its claims."""
        claims = [
            {**claim, "about": [self.about(source_id) for source_id in claim["sources"]]} for claim in pair["claims"]
        ]
        return {**pair, "claims": claims}


def _read(path: str, what: str) -> str:
    try:
        with open(Path(path).expanduser(), "rb") as handle:
            data = handle.read(_MOST_BYTES + 1)
        if len(data) > _MOST_BYTES:
            raise _invalid(f"The {what} file is over {_MOST_BYTES} bytes: {path}")
        return data.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise _invalid(f"The {what} file cannot be read: {path} ({type(exc).__name__})") from exc


def known_pairs(paths: Sequence[str]) -> set[str]:
    """The pairs that results of ``check`` hold as proposed."""
    known: set[str] = set()
    for path in paths:
        try:
            results = json.loads(_read(path, "results"))["results"]
            if type(results) is not list:
                raise ValueError
            for result in results:
                if type(result["pair"]) is not str or type(result["status"]) is not str:
                    raise ValueError
                if result["status"] == "proposed":
                    known.add(result["pair"])
        except (ValueError, KeyError, TypeError, RecursionError) as exc:
            raise _invalid(f"Not the JSON result of find_contradictions.py check: {path}") from exc
    return known


def answers(path: str) -> list[dict[str, Any]]:
    """The lines of a file of answers, each with ``pair``, ``answer`` and, if it says so, ``model``."""
    found = []
    for number, line in enumerate(_read(path, "answers").split("\n"), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            if type(row) is not dict or type(row["pair"]) is not str or "answer" not in row:
                raise ValueError
        except (ValueError, KeyError, RecursionError) as exc:
            raise _invalid(
                f"Line {number} of the answers file is not an object with pair and answer: {path}",
                'Write one JSON object per line: {"pair": ..., "model": ..., "answer": {...}}.',
            ) from exc
        found.append(row)
    if not found:
        raise _invalid(f"The answers file has no answer: {path}")
    return found


def _claim_shown(claim: dict[str, Any], hidden: bool) -> dict[str, Any]:
    shown = {key: claim[key] for key in ("id", "kind", "question", "sources")}
    return {**shown, "text": None if hidden else claim["text"]}


def _shown(workspace: Workspace, pairs: list[dict[str, Any]], known: set[str]) -> tuple[list, int]:
    """The pairs to show and how many of all are restricted: those come last, in the places that are left."""
    free, restricted = [], []
    for pair in pairs:
        if pair["id"] not in known:
            (restricted if workspace.restricted(pair) else free).append(pair)
    return [*free, *restricted][:MOST_SHOWN], len(restricted)


def _likely(workspace: Workspace, question: str | None) -> dict[str, Any]:
    """The likely pairs of the workspace, or of one of its questions."""
    slug = None if question is None else workspace.question(question)
    return _contradictions.likely_pairs(workspace.claims, slug)


def pairs_document(workspace: Workspace, known: set[str], question: str | None = None) -> dict[str, Any]:
    found = _likely(workspace, question)
    pairs = found["pairs"]
    shown, restricted = _shown(workspace, pairs, known)
    rows = []
    for pair in shown:
        hidden = [workspace.claim_restricted(claim) for claim in pair["claims"]]
        rows.append({
            "pair": pair["id"],
            "reasons": pair["reasons"],
            "restricted": any(hidden),
            "claims": [_claim_shown(claim, hide) for claim, hide in zip(pair["claims"], hidden, strict=True)],
        })
    kinds = [claim["kind"] for claim in workspace.claims]
    looked_at = sum(pair["id"] in known for pair in pairs)
    return {
        "schema_version": "find-contradictions-pairs/v1",
        "counts": {
            "claims": len(kinds),
            "grounded": kinds.count("grounded"),
            "structured": kinds.count("structured"),
            "claims_in_conflict": sum(claim.get("in_conflict", False) for claim in workspace.claims),
            "claims_not_compared": found["claims_left_out"],
            "pairs": len(pairs),
            "known": looked_at,
            "shown": len(rows),
            "not_shown": len(pairs) - looked_at - len(rows),
            "restricted": restricted,
        },
        "left_out": workspace.left_out,
        "pairs": rows,
        "notice": NOTICE,
    }


def requests_document(
    workspace: Workspace, wanted: Sequence[str], known: set[str], question: str | None = None
) -> dict[str, Any]:
    """The requests for the pairs named, or else for those that ``pairs`` shows, of one question if given."""
    if wanted:
        finder = _contradictions.pair_finder(workspace.claims)
        pairs = [(name, finder(name)) for name in dict.fromkeys(wanted)]
    else:
        found = _likely(workspace, question)["pairs"]
        pairs = [(pair["id"], pair) for pair in _shown(workspace, found, known)[0]]
    requests, not_sent = [], []
    for name, pair in pairs:
        if pair is None or workspace.restricted(pair):
            not_sent.append({"pair": name, "reason": "pair_unknown" if pair is None else "restricted"})
        else:
            requests.append(_contradictions.label_request(workspace.prepared(pair)))
    return {"schema_version": "find-contradictions-requests/v1", "requests": requests, "not_sent": not_sent}


def check_document(workspace: Workspace, rows: list[dict[str, Any]]) -> dict[str, Any]:
    finder = _contradictions.pair_finder(workspace.claims)
    results = []
    for row in rows:
        pair = finder(row["pair"])
        model = row.get("model") if isinstance(row.get("model"), str) else None
        if pair is None:
            result = _contradictions.refused(row["pair"], "pair_unknown")
            claims = []
        else:
            restricted = workspace.restricted(pair)
            sources = {} if restricted else {
                source_id: workspace.texts(source_id) for claim in pair["claims"] for source_id in claim["sources"]
            }
            if not restricted:
                pair = workspace.dated(pair)
            result = _contradictions.check_label({**pair, "restricted": restricted}, row["answer"], sources)
            claims = [{"id": claim["id"], "sources": claim["sources"]} for claim in pair["claims"]]
        page_path = f"{workspace.wiki_root}/claims/contradiction-{row['pair']}.md" if result["page"] else None
        results.append({**result, "model": model, "claims": claims, "page_path": page_path})
    statuses = [result["status"] for result in results]
    return {
        "schema_version": "find-contradictions-check/v1",
        "results": results,
        "counts": {status: statuses.count(status) for status in ("proposed", "refused")},
        "notice": NOTICE,
    }


def _printable(line: str) -> str:
    """A line with its control characters, breaks and changes of writing direction written out, as ``\\x1b``."""
    return "".join(
        sign.encode("unicode_escape").decode("ascii")
        if unicodedata.category(sign) in ("Cc", "Cs", "Zl", "Zp") or "\u202a" <= sign <= "\u202e"
        or "\u2066" <= sign <= "\u2069"
        else sign
        for sign in line
    )


def _claim_line(claim: dict[str, Any]) -> str:
    text = "(text not shown: usage restrictions)" if claim["text"] is None else " ".join(claim["text"].split())
    return f"  {claim['id']}: {text}"


def render_text(document: dict[str, Any]) -> str:
    version, lines = document["schema_version"], []
    if version == "find-contradictions-pairs/v1":
        lines.append(", ".join(f"{name}={count}" for name, count in document["counts"].items()))
        for name, value in document["left_out"].items():
            if value:
                lines.append(f"left out, {name}: {value if isinstance(value, int) else ', '.join(value)}")
        for pair in document["pairs"]:
            restricted = " [restricted]" if pair["restricted"] else ""
            lines.append(f"{pair['pair']} {', '.join(pair['reasons'])}{restricted}")
            lines += [_claim_line(claim) for claim in pair["claims"]]
        lines.append(document["notice"])
    elif version == "find-contradictions-requests/v1":
        for request in document["requests"]:
            lines.append(request["pair"])
            for side in "ab":
                lines.append(f"  {side}: {' '.join(request[side]['claim'].split())}")
                for part in [*request[side]["quotes"], *request[side]["passages"]]:
                    said = part.get("quote", part.get("text", ""))
                    lines.append(f"    {part['source']}: {' '.join(said.split())}")
        lines += [f"{row['pair']}: not sent ({row['reason']})" for row in document["not_sent"]]
    else:
        lines.append(", ".join(f"{name}={count}" for name, count in document["counts"].items()))
        for result in document["results"]:
            lines.append(f"{result['pair']}: {result['status']}" + (f", {result['label']}" if result["label"] else ""))
            lines += [f"  refused ({reason['code']}): {reason['message']}" for reason in result["reasons"]]
            lines += [f"  note ({note['code']}): {note['message']}" for note in result["notes"]]
            if result["page"]:
                lines += [f"  page to file as {result['page_path']}:", *result["page"].split("\n")]
        lines.append(document["notice"])
    # The texts come from documents and from a model: none of them may move the cursor or forge a line.
    return "\n".join(map(_printable, lines)).rstrip() + "\n"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--project-root", default=argparse.SUPPRESS, help="Research workspace root. Defaults to '.'.")
    common.add_argument("--format", choices=("json", "text"), default="json", help="Output format. Defaults to json.")
    parser = argparse.ArgumentParser(description="Find possible contradictions between claims. Writes nothing.")
    parser.add_argument("--project-root", default=".", help="Research workspace root containing research.yml.")
    commands = parser.add_subparsers(dest="command", required=True)
    pairs = commands.add_parser("pairs", parents=[common], help="List pairs of claims that may contradict.")
    request = commands.add_parser("request", parents=[common], help="Print the question to a model about pairs.")
    which = request.add_mutually_exclusive_group()
    which.add_argument("--pair", action="append", default=[], help="Pair id. Repeatable. Defaults to all shown.")
    for command in (pairs, which):
        command.add_argument("--question", help="Only the pairs with a claim of this question (its slug).")
    check = commands.add_parser("check", parents=[common], help="Check the answers of a model.")
    check.add_argument("--answers", required=True, help="JSON Lines file with pair, model and answer.")
    for command in (pairs, request):
        command.add_argument(
            "--known", action="append", default=[], help="JSON result of check: leave out its proposed pairs."
        )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    json_mode = json_mode_requested(argv, default_json=args.format == "json")
    try:
        workspace = Workspace(Path(args.project_root).expanduser().resolve())
        if args.command == "pairs":
            document = pairs_document(workspace, known_pairs(args.known), args.question)
        elif args.command == "request":
            document = requests_document(workspace, args.pair, known_pairs(args.known), args.question)
        else:
            document = check_document(workspace, answers(args.answers))
    except SystemExit as exc:  # a missing config or an unsafe configured path
        return emit_refusal(ScriptRefusal.from_system_exit(exc, exit_code=EXIT_INVALID), json_mode=json_mode)
    except Exception as exc:
        # Recognized by shape: a sibling script has a refusal class of its own.
        refusal = exc if is_refusal(exc) else ScriptRefusal(
            "WORKSPACE_UNREADABLE",
            f"The workspace could not be read: {type(exc).__name__}",  # a message could repeat a source
            exit_code=EXIT_INVALID,
        )
        return emit_refusal(refusal, json_mode=json_mode)
    if args.format == "json":
        sys.stdout.write(json.dumps(document, indent=2, sort_keys=False) + "\n")
    else:
        sys.stdout.write(render_text(document))
    if args.command == "check":
        return EXIT_REFUSED_RESULT if document["counts"]["refused"] else EXIT_OK
    if args.command == "request" and args.pair and document["not_sent"]:
        return EXIT_REFUSED_RESULT
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
