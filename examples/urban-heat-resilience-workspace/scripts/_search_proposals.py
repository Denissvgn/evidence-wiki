#!/usr/bin/env python3
"""Which searches to propose for missing evidence, and what became of each one.

``words_of`` and ``telling_words`` take the words of a question or a facet for a query. ``proposals_for`` makes the
proposals of one target, a question or a required coverage facet. ``fold`` reads the events of the store in order.

Nothing here reads a file, a clock or a network. The words of a question or a facet are data: a query is made of
words only, without the signs that search services read as operators.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Iterable, Sequence
from typing import Any, NamedTuple

import _core_claims
from _core_numbers import SPACELESS

SCHEMA_VERSION = "1.0"
MOST_PER_TARGET, MOST_PER_CALL, MOST_RESULTS = 3, 10, 10
# A longer question is not sent whole: search services read a long text badly.
MOST_WHOLE_WORDS = 32
# A service that wants all words of a query in one record finds nothing for many words.
MOST_WORDS, MOST_ADDED_WORDS, MOST_CODE_WORDS = 10, 8, 4
MOST_QUERY_CHARACTERS = 1000
# A longer run of letters is a key or a picture in letters and no word. More marks on one letter are no spelling.
_LONGEST_WORD, _MOST_MARKS = 100, 4
# Only so much of a question or a description is read.
_MOST_READ = 4096

SEARCH_FIELDS = ("proposal_id", "provider", "service", "service_digest", "query", "max_results")
EVENTS = ("proposed", "approved", "rejected", "sending", "finished")
STATUSES = ("proposed", "approved", "rejected", "sent")

# Words that ask or join and say nothing about the subject. A language that is not here keeps all its words.
_LITTLE_WORDS = {
    "en": (
        "a about above across actually after again against ago all along already also although always am among an and "
        "another any anyone are around as asked at away back be became because been before behind being below best "
        "between big both but by called came can cannot come comes compared could counted counting did different do does doing done down "
        "during each either else enough even ever every everyone exactly explain explained explains far few find first for found from full gave "
        "get gets getting give given gives go goes going gone got had half has have having he hence her here him his how "
        "however i if in instead into is it its itself just keep keeping kinds know known large largest last least "
        "less let like likely long made make makes making many may me might more most much must my near nearly need "
        "needed needs never no none nor not now of off often on once one ones only onto onwards or other others our "
        "out over overall own part per perhaps please possible put quite rather really regarding same say says second "
        "see seem seems seen set several shall she should show since so some someone something soon still such take "
        "taken takes tell than that the their them then there these they thing things this those though through thus "
        "to together told too total toward towards under until up upon us use used uses using very was way we well "
        "went were what whatever when where whether which while who whole whom whose why will with within without "
        "would yet you your"
    ),
    "de": (
        "aber alle allem allen aller alles als also am an ander andere anderem anderen anderer anderes auch auf aus "
        "bei beim bereits bis bringen da dabei dadurch dafür damit dann das dass dazu dem den denen denn der deren "
        "des dessen die dies diese diesem diesen dieser dieses doch dort durch ein eine einem einen einer eines "
        "einige er ergab erklären es etwa etwas für gab ganz gegen geworden gibt gilt habe haben hat hatte hatten "
        "hier ihr ihre ihrem ihren ihrer im in ins ist ja je jede jedem jeden jeder jedes jetzt kann kein keine "
        "keinem keinen keiner könnte könnten können man mehr mit muss müssen nach nicht nichts noch nun nur ob oder "
        "ohne schon sehr sei sein seine seinem seinen seiner seit sich sie sind so solche soll sollte sowie um und "
        "uns unser unter viel viele vielen vieler vom von vor war waren warum was weil welche welchem welchen welcher welches wenn wer werden "
        "wie wieviel wir wird wo wohl wurde wurden während zu zum zur zwischen über"
    ),
    "es": (
        "a al algo algunas algunos ante antes aquel aquella así aun aunque bajo cada comparó como con contra cual "
        "cuando cuanta cuantas cuanto cuantos cuál cuáles cuándo cuánta cuántas cuánto cuántos cómo de del desde "
        "donde durante dónde e el ella ellas ellos en encima entre era es esa ese eso esta estaba estado estas este "
        "esto estos está están fue fueron ha haber había hace hacer hacía han hasta hay la las le les lo los manera "
        "mayor me medir menos menor mi muy más ni no nos o otra otras otro otros para pero poco por porque pues que "
        "quien quienes quién quiénes qué se sea según ser si sido sin sobre son su sus sí también tan tanto te tenía "
        "tiene tienen todas todavía todo todos total tras tu un una unas uno unos y ya él"
    ),
    "fr": (
        "a afin ai ainsi alors après assez au aucun aucune aura aussi autre autres aux avait avant avec avoir ayant "
        "c car ce ceci cela celle celles celui cependant certains ces cet cette ceux chaque chez combien comme "
        "comment contre d dans de depuis des donc dont du durant elle elles en encore entre es est et eux expliquer "
        "fait font gens il ils j jusqu l la laquelle le lequel les leur leurs lors lorsque lui là m ma mais me moins "
        "mon même n ne ni non nos notre nous on ont ou où par parce pas pendant peu peut peuvent plein pleine plus "
        "plusieurs pour pourquoi puis qu quand que quel quelle quelles quels qui quoi s sa sans se selon ses si son "
        "sont sous sur t ta tombent tous tout toute toutes très tu un une voit vos votre vous y à ça étaient était "
        "été être"
    ),
    "ru": (
        "а без более больше будет бы был была были было быть в вам вас весь во вот все всего всех вы где даже для до "
        "его ее если есть ещё еще её же за здесь и из или им их к как каков какова каково каковы какой какая какое "
        "какие каком каких какую когда который которая которое которые кто ли лишь можно мы на над надо не него нет "
        "ни них но ну о об однако около он она они оно от очень по под после потому почему при про с сколько со "
        "считать так также такой там то того тоже только том тот тут ты у уже хотя чего чей чем что чтобы эта эти "
        "это этого этой этом этот я"
    ),
}
_LITTLE = {language: frozenset(words.split()) for language, words in _LITTLE_WORDS.items()}
# Words that say little of what a question is about. They go first when a query gets too long.
_GENERAL = frozenset(
    "amount average bad better common deep early estimate fast general good great heavy high higher highest importance "
    "important late later level linked long low lower lowest number old people person persons possibly proportion "
    "quickly recent related short slice slow small smaller strong studied tall thick thin trouble wide young "
    "aktuell alte groß große großen hoch hohe höher klein kleine lang lange neue neuen "
    "altas alto bajo gran grande grandes nueva nuevas nuevo nuevos pequeño personas reciente recientes "
    "grand grands haut haute nouveau nouvelle petit petite récent récente récents "
    "высокий большой новый новая новые".split()
).union(*_LITTLE.values())
# After one of these stands how much of something is asked for: "how high", "wie dick".
_HOW = frozenset({"how", "wie"})
# What a facet tells the researcher to do, or says about any source. It is no subject of a search.
_INSTRUCTIONS = frozenset(
    "accepted answer artifact arxiv canonical captured cited claim claims complete confirm confirmed ensure establish established "
    "evidence exact exist existence exists facet ground identified identify including index indexed intentionally link linkage "
    "linked linking listing metadata method must named openalex optional owning page paper preserves provide "
    "qualification qualifications real record records ref relevant research resolvable resolve resolves review "
    "scholarly source sources state supplement supplemental support supports surface tied treating used verify".split()
)
# A question that says one of these may be answered by a repository.
_CODE_WORDS = frozenset(
    "code codebase framework github gitlab implementation implementations implemented library open-source repo repos "
    "repositories repository sdk software toolkit".split()
)
# Which services can hold a source, by the rule for the sources of a facet or else by its evidence path. Anything else
# is for a general search.
_ACADEMIC, _CODE = ("openalex", "arxiv", "search"), ("github", "search")
_FITTING = {
    "openalex_or_arxiv": ("openalex", "arxiv"),
    "academic_indexed": _ACADEMIC,
    "canonical_repository": _CODE,
    "academic_method_existence": _ACADEMIC,
    "github_implementation": _CODE,
}
PROVIDERS = ("search", "openalex", "arxiv", "github")
REQUEST_KINDS = {"openalex": "paper", "arxiv": "paper", "github": "code"}
_PATH_KINDS = {"academic_method_existence": "paper", "github_implementation": "code"}

_SPACELESS_RUN = re.compile(f"[{SPACELESS}]")
# Between the words of a Japanese run stand its endings and particles, which are written in hiragana.
_JAPANESE_PIECE = re.compile("([^\u3041-\u309f]+)([\u3041-\u309f]*)")
# After a noun of one sign stands a particle. After the stem of a verb or an adjective stands its ending.
_PARTICLES = frozenset("が で と も や か から まで より".split())
_PARTICLE_STARTS = ("は", "を", "の", "に", "へ")
_LITTLE_SIGNS = frozenset("日数目件年間中時人方事物長")
# An English ending or a French elision, cut off at its apostrophe, and the French words for who does it, after a verb.
_AFTER_VERB = re.compile("-(?:t-)?(?:je|tu|il|elle|on|nous|vous|ils|elles|ce)$", re.IGNORECASE)
# ``metadata.issuer_id`` or ``source_ids`` in a description
_FIELD_NAME = re.compile(r"[a-z]\w*(?:\.[a-z]\w*)+|\w*_\w*")
# Search services read these in capitals as operators.
_OPERATORS = frozenset("AND OR NOT ANDNOT NEAR TO XOR ADJ AROUND WITHIN".split())
_LATIN = re.compile("[a-z\u00c0-\u024f]", re.IGNORECASE)


def _word_pattern() -> re.Pattern[str]:
    """A word, with the signs that belong inside it: ``1.5``, ``cross-border``, ``Britain's``, ``C++``, ``35℃``."""
    letter = rf"[\w{_core_claims._marks()}℃℉]"
    return re.compile(rf"°?\w{letter}*(?:(?:[-'’‐‑]|(?<=\d)[.,](?=\d)|(?<=\w)\.(?=\w)){letter}+)*(?:\+\+|\#)?")


_WORD = _word_pattern()


# Signs without a picture that Unicode does not count as format characters: fillers, variation selectors and blanks.
_NO_PICTURE = frozenset(
    "\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0\ufffc\U00013441\U00013442\U00016fe4\U0001d159"
) | {
    chr(place)
    for places in ((0x180B, 0x1810), (0xFE00, 0xFE10), (0xE0100, 0xE01F0))
    for place in range(*places)
}


def _seen(text: str) -> list[bool]:
    """For every sign of a text, whether a reader sees it: a letter with a few marks, a digit, a sign or a space."""
    seen, marks = [], None
    for sign in text:
        kind = unicodedata.category(sign)[0]
        if sign in _NO_PICTURE or kind in "CZ" and sign != " ":
            seen.append(False)  # and what follows still belongs to the letter before it
            continue
        if kind == "M":
            marks = None if marks is None else marks + 1
            seen.append(marks is not None and marks <= _MOST_MARKS)
            continue
        marks = 0 if kind == "L" else None
        seen.append(True)
    return seen


def hidden_sign(text: str) -> str | None:
    """The first sign of a text that a reader does not see, by its number and name, or ``None``."""
    for sign, seen in zip(text, _seen(text), strict=True):
        if not seen:
            return f"U+{ord(sign):04X} {unicodedata.name(sign, '')}".strip()
    return None


def shown(text: str) -> str:
    """A text in which every sign that a reader does not see is written out, as ``\\x1b``."""
    return "".join(
        sign if seen else sign.encode("unicode_escape").decode("ascii")
        for sign, seen in zip(text, _seen(text), strict=True)
    )


def _visible(text: str) -> str:
    """A text without the signs that a reader does not see. A blank or control character becomes a space."""
    return "".join(
        sign if seen else " " if unicodedata.category(sign) in ("Cc", "Zs", "Zl", "Zp") or sign == "\u2800" else ""
        for sign, seen in zip(text, _seen(text), strict=True)
    )


def _no_operator(word: str) -> str:
    return word.lower() if word in _OPERATORS else word


def words_of(text: str) -> list[str]:
    """The words of a text, in order and with repeats, as they are written. Only an operator is written small.

    A word that is far too long is none, except in a script without blanks, where it is a whole sentence.
    """
    found = (match.group() for match in _WORD.finditer(_visible(text[:_MOST_READ])))
    return [_no_operator(word) for word in found if len(word) <= _LONGEST_WORD or _SPACELESS_RUN.search(word)]


def languages_of(words: Iterable[str]) -> list[str]:
    """The languages whose little words a text has most of. Empty for a text with none of them."""
    said = [word.casefold() for word in words]
    hits = {language: sum(word in little for word in said) for language, little in _LITTLE.items()}
    most = max(hits.values())
    return [language for language, count in hits.items() if count == most] if most else []


def _pieces(word: str, languages: Sequence[str]) -> list[str]:
    """The parts of a word that can tell something, without the endings, particles and elisions at them."""
    if _SPACELESS_RUN.search(word):
        found = []
        for piece, after in _JAPANESE_PIECE.findall(word):
            alone = len(piece) == 1 and (
                piece in _LITTLE_SIGNS or bool(after) and after not in _PARTICLES and not after.startswith(_PARTICLE_STARTS)
            )
            if not alone and not piece.startswith("何"):
                found.append(piece)
        return found
    if "fr" in languages:
        word = _AFTER_VERB.sub("", word)
    parts = re.split("['’]", word)
    return parts if len(parts) == 1 else [part for part in parts if len(part) > 2 or part.isupper()]


class Told(NamedTuple):
    """A telling word. ``rank`` says when it goes if a query gets too long: 2 first, 0 last."""

    word: str
    rank: int
    named: bool


def telling(text: str, *, facet: bool = False) -> list[Told]:
    """The words of a text that say what it is about, as they are written, in order and each once.

    Names, words with a digit and the last noun phrase stay longest, general words go first. The word that says after
    "how" what is measured is left out if two others are left: a record about a fee seldom says "high". Of a facet's description, words that
    instruct the researcher and names of fields are left out too.
    """
    words = words_of(text)
    languages = languages_of(words)
    little = frozenset().union(*(_LITTLE[language] for language in languages))
    if facet:
        little |= _INSTRUCTIONS
    found: dict[str, Told] = {}
    asked_for: list[str] = []
    phrase: list[str] = []  # the telling words since the last word that is none
    last_phrase: list[str] = []
    for place, word in enumerate(words):
        told = []
        # Every noun has a capital in German, so there only other signs tell a name.
        capital = any(map(str.isupper, word[1:])) or place > 0 and languages != ["de"] and word[:1].isupper()
        for piece in [] if facet and _FIELD_NAME.fullmatch(word) else _pieces(word, languages):
            piece = _no_operator(piece)
            # One letter or digit alone tells nothing, but one sign of a script without blanks can be a word.
            if piece.casefold() not in little and (len(piece) > 1 or _SPACELESS_RUN.search(piece)):
                told.append(piece)
        named = capital or any(map(str.isdigit, word))
        if told and place and words[place - 1].casefold() in _HOW and not named:
            asked_for += [piece.casefold() for piece in told]
        for piece in told:
            folded = piece.casefold()
            found.setdefault(folded, Told(piece, 0 if named else 2 if folded in _GENERAL else 1, named))
        phrase = [*phrase, *(piece.casefold() for piece in told)] if told else []
        last_phrase = phrase or last_phrase
    left = {folded: told for folded, told in found.items() if folded not in asked_for}
    if len(left) < 2:
        left = found
    return [told._replace(rank=0) if folded in last_phrase[-3:] else told for folded, told in left.items()]


def telling_words(text: str, *, facet: bool = False) -> list[str]:
    return [told.word for told in telling(text, facet=facet)]


def _cut(words: Sequence[Told], count: int) -> list[str]:
    """So many of some words, in their order. Of words of one rank, the first stay."""
    kept = sorted(range(len(words)), key=lambda place: (words[place].rank, place))[:count]
    return [words[place].word for place in sorted(kept)]


def _query(words: Sequence[str]) -> list[str]:
    """The query of some words, or none."""
    text = " ".join(words)
    return [text] if text and len(text) <= MOST_QUERY_CHARACTERS else []


def _in_two_languages(one: str, other: str) -> bool:
    """Whether two texts are in different languages, as far as their little words or their letters show it."""

    def language(text: str) -> list[str]:
        found = languages_of(words_of(text))
        if found or not text:
            return found
        return ["without blanks"] if _SPACELESS_RUN.search(text) else [] if _LATIN.search(text) else ["other letters"]

    first, second = language(one), language(other)
    return bool(first and second) and not set(first) & set(second)


def _fitting_facet(facet: dict[str, Any]) -> tuple[str, ...]:
    return _FITTING.get(facet["source_policy"]) or _FITTING.get(facet["evidence_path"], ("search",))


def _fitting(target: dict[str, Any]) -> tuple[str, ...]:
    """The services that can hold a source for a target, the best first.

    arXiv holds only some fields, so it is asked for a facet that needs a paper, and not for every question.
    """
    if target["facet"] is not None:
        return _fitting_facet(target)
    if target["facets"]:  # they say which kinds of source the question needs
        needed = {name for facet in target["facets"] for name in _fitting_facet(facet)}
        return tuple(name for name in ("search", "openalex", "github") if name in needed)
    says_code = _CODE_WORDS & {word.casefold() for word in words_of(target["question_text"])}
    return ("github", "search", "openalex") if says_code else ("search", "openalex")


def _is_for_arxiv(text: str) -> bool:
    """Whether a text can be in English, the language of the abstracts in arXiv."""
    languages = languages_of(words_of(text))
    return "en" in languages or not languages and _LATIN.search(text) is not None and not _SPACELESS_RUN.search(text)


def _queries(target: dict[str, Any], provider: str | None) -> list[str]:
    """The texts to send to a service for a target, the best first."""
    question = target["question_text"]
    asked = telling(question)
    if provider == "github":
        asked = [told for told in asked if told.word.casefold() not in _CODE_WORDS]
    if target["facet"] is None:
        if provider not in ("search", None):
            return _query(_cut(asked, MOST_CODE_WORDS if provider == "github" else MOST_WORDS))
        # A general search reads a question. The others look for a record that holds all the words.
        words = words_of(question)
        whole = _query(words) if len(question) <= _MOST_READ and len(words) <= MOST_WHOLE_WORDS else []
        return [*whole, *_query(_cut(asked, MOST_WORDS))]
    added = telling(target["description"], facet=True)
    if added and _in_two_languages(question, target["description"]):
        asked = [told for told in asked if told.named]  # no record holds the words of both
    known = {part.casefold() for told in asked for part in (told.word, *told.word.split("-"))}
    added = [
        told for told in added
        if told.word.casefold() not in known and not {part.casefold() for part in told.word.split("-")} <= known
    ]
    if provider == "github":
        added = [told for told in added if told.word.casefold() not in _CODE_WORDS]
        return _query(_cut([*asked, *added], MOST_CODE_WORDS))
    if provider in ("search", None):
        return _query([*_cut(asked, MOST_WORDS), *_cut(added, MOST_ADDED_WORDS)])
    return _query(_cut([*asked, *added], MOST_WORDS))


def content_id(prefix: str, value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return prefix + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def proposal(service: dict[str, Any] | None, query: str, max_results: int = MOST_RESULTS) -> dict[str, Any]:
    """One search. The same service, text and limit always have the same id."""
    search = {
        "provider": service["provider"] if service else None,
        "service": service["service"] if service else None,
        "service_digest": service["service_digest"] if service else None,
        "query": query,
        "max_results": max_results,
    }
    return {"proposal_id": content_id("search-", search), **search}


def proposals_for(target: dict[str, Any], services: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """The searches to propose for a question or facet, the best first.

    Each fitting service gets its best text before one gets a second. Without a fitting service that is allowed, it is
    one search that a person does.
    """
    allowed = {service["provider"]: service for service in services}
    fitting = [name for name in _fitting(target) if name in allowed]
    if not _is_for_arxiv(target["question_text"]):
        fitting = [name for name in fitting if name != "arxiv"]
    if not fitting:
        return [proposal(None, query) for query in _queries(target, None)[:1]]
    texts = {name: _queries(target, name) for name in fitting}
    found = [
        proposal(allowed[name], texts[name][turn])
        for turn in range(2) for name in fitting if len(texts[name]) > turn
    ]
    return list({row["proposal_id"]: row for row in found}.values())[:MOST_PER_TARGET]


def request_kind(target: dict[str, Any], provider: str) -> str:
    """The kind of the source request that a search answers."""
    return REQUEST_KINDS.get(provider) or _PATH_KINDS.get(target["evidence_path"], "web")


def _checked_event(event: Any) -> dict[str, Any]:
    if type(event) is not dict or event.get("event") not in EVENTS or type(event.get("proposal_id")) is not str:
        raise ValueError("an event of an unknown kind")
    if type(event.get("recorded_at")) is not str:
        raise ValueError("an event without a time")
    if event["event"] in ("proposed", "approved"):
        named = event.get("provider") is not None
        service = {key: event.get(key) for key in ("provider", "service", "service_digest")} if named else None
        limit, query = event.get("max_results"), event.get("query")
        if type(query) is not str or type(limit) is not int or not 0 < limit <= MOST_RESULTS or (
            proposal(service, query, limit)["proposal_id"] != event["proposal_id"]
        ):
            raise ValueError("a search that is not the one its id was made for")
        if hidden_sign(query):
            raise ValueError("a search with a sign that nobody sees")
    return event


def fold(events: Iterable[Any]) -> dict[str, dict[str, Any]]:
    """Every proposal with what became of it, from the events of the store in their order.

    An approval counts for one sending. ``ValueError`` for events that no sequence of commands can write, so that an
    approval cannot come from a line that is damaged or out of place.
    """
    rows: dict[str, dict[str, Any]] = {}
    for given in events:
        event = _checked_event(given)
        kind, row = event["event"], rows.get(event["proposal_id"])
        if kind == "proposed":
            if row is None:
                row = rows[event["proposal_id"]] = {
                    **{key: event.get(key) for key in SEARCH_FIELDS},
                    "status": "proposed", "proposed_at": event["recorded_at"], "proposed_by": [], "targets": [],
                    "approval": None, "rejection": None, "sendings": [],
                }
            target = event.get("target")
            if type(target) is not dict or type(target.get("question_slug")) is not str or "facet_id" not in target:
                raise ValueError("a proposal without a question")
            if target not in row["targets"]:
                row["targets"].append(target)
            if event.get("proposed_by") and event["proposed_by"] not in row["proposed_by"]:
                row["proposed_by"].append(event["proposed_by"])
        elif row is None:
            raise ValueError("a decision on a search that was not proposed")
        elif kind == "approved":
            if row["status"] == "approved" or not event.get("reviewer") or not event.get("approval_id"):
                raise ValueError("an approval that is incomplete or not needed")
            if any(event["approval_id"] == sent["approval_id"] for sent in row["sendings"]):
                raise ValueError("an approval that was used before")
            row.update(status="approved", rejection=None, approval={
                **{key: event.get(key) for key in ("approval_id", "reviewer", "review_ref")},
                "approved_at": event["recorded_at"],
            })
        elif kind == "rejected":
            if row["status"] == "sent":
                raise ValueError("a rejection of a search that was sent")
            row.update(status="rejected", approval=None, rejection={
                **{key: event.get(key) for key in ("reviewer", "review_ref", "reason")},
                "rejected_at": event["recorded_at"],
            })
        elif kind == "sending":
            if row["status"] != "approved" or event.get("approval_id") != row["approval"]["approval_id"]:
                raise ValueError("a sending without an approval")
            row["status"] = "sent"
            row["sendings"].append({
                "approval_id": event["approval_id"], "sent_at": event["recorded_at"],
                "request_id": event.get("request_id"), "outcome": "unknown", "candidates": None, "error_code": None,
            })
        else:
            sending = next((sent for sent in row["sendings"] if sent["approval_id"] == event.get("approval_id")), None)
            if sending is None or sending["outcome"] != "unknown" or event.get("outcome") not in ("received", "failed"):
                raise ValueError("a result of nothing that was sent")
            sending.update({key: event.get(key) for key in ("outcome", "candidates", "error_code")})
    return rows
