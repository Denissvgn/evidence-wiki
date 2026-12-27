"""Questions about openly licensed texts, with the places that answer them.

``tests/fixtures/search-questions/questions.jsonl`` holds the questions. The texts are those of
``tests/fixtures/labelled-pairs``, and a place is a slice of one of their passages: the number of the passage, its
start and its end. Each text that ``evidence`` names is needed for the answer, and any one of its places is enough.
A question without evidence looks as if one of the texts would answer it, but none does.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import NamedTuple

from tests import _labelled_pairs as labelled

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "search-questions"
BETWEEN_PASSAGES = "\n\n"


class Place(NamedTuple):
    passage: int
    start: int
    end: int
    quote: str


class Question(NamedTuple):
    id: str
    language: str
    kind: str
    question: str
    answer: str
    note: str
    evidence: dict[str, tuple[Place, ...]]


class Document(NamedTuple):
    text: str
    passages: tuple[tuple[int, int], ...]

    def span(self, place: Place) -> tuple[int, int]:
        """Where a place stands in the whole text."""
        start = self.passages[place.passage][0]
        return start + place.start, start + place.end


def names() -> tuple[str, ...]:
    return tuple(sorted(path.stem for path in (labelled.FIXTURE / "passages").glob("*.json")))


@cache
def document(name: str) -> Document:
    spans, at = [], 0
    for passage in labelled.passages(name):
        spans.append((at, at + len(passage)))
        at += len(passage) + len(BETWEEN_PASSAGES)
    return Document(BETWEEN_PASSAGES.join(labelled.passages(name)), tuple(spans))


@cache
def questions() -> tuple[Question, ...]:
    found = []
    for line in (FIXTURE / "questions.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        evidence = {name: tuple(Place(number, start, end, labelled.passages(name)[number][start:end])
                                for number, start, end in places)
                    for name, places in row["evidence"].items()}
        found.append(Question(row["id"], row["language"], row["kind"], row["question"], row["answer"], row["note"], evidence))
    return tuple(found)


def language_of(name: str) -> str:
    return name.rsplit(".", 1)[1]
