"""Whether the search puts a text that answers a question first, and whether what is shown of it holds the evidence.

``scores.json`` records how many of the questions of ``_search_questions`` it does that for.
``python -m tests.test_search_questions`` writes it again after a change of the search; the difference shows what
the change does.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from tests import _search_questions as asked
from tests._script_loader import load_isolated_module_uncached

SCRIPTS = Path(__file__).resolve().parents[1] / "workspace-template" / "scripts"
INDEX, PASSAGES = (load_isolated_module_uncached(f"{name}_on_search_questions", SCRIPTS / f"{name}.py")
                   for name in ("query_index", "_core_passages"))
SCORES = asked.FIXTURE / "scores.json"
# The passages of ``find_passages``, as (how many, how many characters each).
SELECTIONS = ((1, 1200), (3, 600), (8, 600))
EXCERPT_WIDTH = 1200


@cache
def documents() -> list[Any]:
    """Every text as one document that holds nothing but its body; the path only tells them apart."""
    return [INDEX.prepare_document(INDEX.Document(
        path=name, scope="wiki", kind="source", title="", headings=[], source_ids=[], body=asked.document(name).text))
        for name in asked.names()]


@cache
def ranked(question: str) -> tuple[str, ...]:
    return tuple(result["path"] for result in INDEX.rank_documents(documents(), question, len(documents())))


def groups(question: asked.Question) -> Iterator[str]:
    yield "all"
    yield f"language {question.language}"
    if question.language not in {asked.language_of(name) for name in question.evidence}:
        yield "another language than the source"


def table(counts: Counter, columns: tuple[str, ...]) -> dict[str, dict[str, int]]:
    return {row: {column: counts[row, column] for column in columns} for row in sorted({row for row, _ in counts})}


def answered() -> list[asked.Question]:
    return [question for question in asked.questions() if question.evidence]


def of_search() -> dict[str, Any]:
    first, several = Counter(), Counter()
    for question in answered():
        found = ranked(question.question)
        place = min((found.index(name) for name in question.evidence if name in found), default=None)
        for group in groups(question):
            first[group, "questions"] += 1
            first[group, "first"] += place == 0
            first[group, "among the first three"] += place is not None and place < 3
            first[group, "found"] += place is not None
            first[group, "not found"] += place is None
            if len(question.evidence) > 1:
                several[group, "questions"] += 1
                several[group, "all among the first three"] += set(question.evidence) <= set(found[:3])
    return {"a text with evidence": table(first, ("questions", "first", "among the first three", "found", "not found")),
            "several texts needed": table(several, ("questions", "all among the first three"))}


def shown(name: str, question: str) -> dict[str, list[tuple[int, int]]]:
    """The parts of one text that are shown for a question, by the way they are picked."""
    text = asked.document(name).text
    part = PASSAGES.excerpt(text, question, width=EXCERPT_WIDTH)
    parts = {f"excerpt {EXCERPT_WIDTH}": [(part["start_char"], part["end_char"])]}
    for count, width in SELECTIONS:
        result = PASSAGES.find_passages({"schema_version": "evidence-find-passages-request/v1", "texts": [text],
                                         "query": question, "width": width, "count": count})
        assert result["refusal"] is None, result["refusal"]
        parts[f"passages {count} x {width}"] = [(passage["start"], passage["end"]) for passage in result["passages"]]
    return parts


def of_shown_parts() -> dict[str, dict[str, int]]:
    """For each question and each text it needs: whether a shown part of that text holds one of its places whole."""
    counts, ways = Counter(), ["texts"]
    for question in answered():
        for name, places in question.evidence.items():
            spans = [asked.document(name).span(place) for place in places]
            parts = shown(name, question.question)
            ways[1:] = parts
            for group in groups(question):
                counts[group, "texts"] += 1
                for way, held in parts.items():
                    counts[group, way] += any(low <= start and end <= high for start, end in spans for low, high in held)
    return table(counts, tuple(ways))


def of_unanswerable() -> dict[str, int]:
    """A result says nothing about whether an answer is there: any shared word is enough for one.

    The count only records that the search cannot tell.
    """
    none = [question for question in asked.questions() if not question.evidence]
    return {"questions": len(none), "with a result": sum(bool(ranked(question.question)) for question in none)}


PARTS = {"search": of_search, "shown": of_shown_parts, "unanswerable": of_unanswerable}


def test_the_questions_are_well_formed():
    questions = asked.questions()
    assert [question.id for question in questions] == sorted({question.id for question in questions})
    assert Counter(question.kind for question in questions) == {
        "one_source": 20, "other_language": 6, "several_sources": 6, "sources_disagree": 4, "unanswerable": 8}
    for question in questions:
        assert question.question.strip() and question.answer.strip(), question.id
        texts = {"unanswerable": 0, "one_source": 1, "other_language": 1}.get(question.kind, 2)
        assert len(question.evidence) == texts, question.id
        assert set(question.evidence) <= set(asked.names()), question.id
        if question.kind in ("one_source", "other_language"):
            same = question.language == asked.language_of(next(iter(question.evidence)))
            assert same == (question.kind == "one_source"), question.id
        for name, places in question.evidence.items():
            for place in places:
                assert 0 <= place.start < place.end <= len(asked.labelled.passages(name)[place.passage]), question.id
                assert place.quote == place.quote.strip(), question.id
                start, end = asked.document(name).span(place)
                assert asked.document(name).text[start:end] == place.quote, question.id


@pytest.mark.parametrize("part", PARTS)
def test_the_search_does_as_well_as_recorded(part):
    assert PARTS[part]() == json.loads(SCORES.read_text(encoding="utf-8"))[part]


if __name__ == "__main__":
    SCORES.write_text(json.dumps({name: measure() for name, measure in PARTS.items()}, ensure_ascii=False, indent=1) + "\n",
                      encoding="utf-8", newline="\n")
