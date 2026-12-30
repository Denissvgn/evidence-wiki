"""Conformance cases for ``_core_passages``: inputs and the intended outcome of each.

``split_words`` gives the words of a text in the form in which they are compared, ``excerpt``
one window of one body, ``find_passages`` the passages of several texts that share the most
telling words with a question, and ``schemas`` the shapes of its request and result.
``find_passages`` returns its refusals in the result, so those are value cases. ``excerpt``
raises ``ValueError``, so its refusals name a guard. Long fillers put a match further into a
text than one passage reaches. Comments say why an input was chosen.
"""

from tests._conformance_cases import Cases

CASES = Cases("_core_passages")

MIB = 1_048_576
BOUND = "excerpt_input_bound"
BODY_TYPE = "type(body) is not str"
QUERY_TYPE = "type(query) is not str"
QUERY_SIZE = "not 1 <= len(query) <= 4096"
WIDTH_TYPE = "type(width) is not int"
WIDTH_RANGE = "not 128 <= width <= 4096"


def filler(length, word="filler"):
    """Whole words with a space behind each, of at most ``length`` characters."""
    return f"{word} " * (length // (len(word) + 1))


def placed(length, *places):
    """A text of ``length`` characters that is blank but for the words at their places."""
    signs = [" "] * length
    for at, word in places:
        signs[at:at + len(word)] = word
    return "".join(signs)


def words(slug, text):
    CASES.value("split_words", slug, args=[text])


def excerpt(slug, body, query, width=128):
    CASES.value("excerpt", slug, args=[body, query], kwargs={"width": width})


def refused(slug, body, query, width, guard, **more):
    CASES.refusal("excerpt", slug, args=[body, query], kwargs={"width": width}, raises="builtins.ValueError",
                  message=BOUND, guard=guard, **more)


def request(texts, query, width=128, count=3):
    return {"schema_version": "evidence-find-passages-request/v1", "texts": texts, "query": query,
            "width": width, "count": count}


def found(slug, texts, query, width=128, count=3):
    CASES.value("find_passages", slug, args=[request(texts, query, width, count)])


def given(slug, value):
    CASES.value("find_passages", slug, args=[value])


def changed(slug, **fields):
    given(slug, {**request(["a text"], "a question"), **fields})


# ----------------------------------------------------------------------------- schemas
CASES.value("schemas", "corrected-texts")

# ----------------------------------------------------------------------------- split_words
words("empty", "")
words("punctuation-only", " .,; -- ?!")
words("in-order-with-repeats", "The roof, the ROOF!")
words("underscores-digits-and-signs", "a_b 3.5 x-ray don't 10% 1,200")
words("compatibility-forms-and-case-folding", "Straße STRAẞE ﬁle ２０２６ ½ ＡＢＣ x² İstanbul")
words("composed-and-decomposed-accents", "cafe\u0301 café")
words("marks-at-the-start", "\u0301 \u0301a")
words("very-many-marks", "A" + "\u0301\u0316" * 20 + " b")
words("cyrillic", "Отражательная СПОСОБНОСТЬ, ёж и Ёж.")
words("greek", "Η ΣΤΈΓΗΣ ανακλαστικότητα ς σοφός")
words("arabic-with-vowel-marks", "مَدْرَسَةٌ العربية 0.61")
words("hindi-with-combining-marks", "हिन्दी भाषा")
words("korean-has-blanks", "지붕의 반사율")
words("chinese-overlapping-pairs", "屋顶的反射率")
words("japanese-kana-and-kanji", "屋根の反射率はroofだ")
words("japanese-decomposed-voicing", "か\u3099き")
words("thai-pairs-of-characters-with-marks", "หลังคาที่สะท้อน")
words("single-character-of-a-run", "第。三Q3度")
words("digits-beside-chinese", "2026年第三季度")
words("variation-selectors-removed", "葛\U000e0100城市 a\ufe0f")
words("half-width-katakana-run", "ﾃﾞｰﾀ分析")
words("half-width-katakana-with-voicing-signs", "ﾊﾟﾝﾄﾞﾗ")
words("full-width-katakana-run", "データ分析")
words("ideograph-of-the-second-plane", "\U00020bb7野家")
words("half-a-surrogate-pair", "a\ud800b")

# ----------------------------------------------------------------------------- excerpt
LONG = filler(600)

excerpt("empty-body", "", "ratio")
excerpt("short-body-whole", "One short body about the roof ratio.", "ratio")
excerpt("body-of-exactly-the-width", "a" * 128, "b")
excerpt("one-character-more-than-the-width", "a" * 129, "b")
excerpt("query-without-words", LONG + "?! " + LONG, "?!")
excerpt("no-match-shows-the-start", LONG + "ratio " + LONG, "zzz")
excerpt("opens-a-third-before-the-match", LONG + "ratio " + LONG, "ratio")
excerpt("match-at-the-start", "ratio " + LONG, "ratio")
excerpt("match-at-the-end", LONG + "ratio", "ratio")
excerpt("words-match-without-letter-case", LONG + "RaTiO " + LONG, "rAtIo")
excerpt("part-of-a-word", LONG + "ratio " + LONG, "atio")
excerpt("parts-take-the-earliest-place", LONG + "xbetax " + LONG + "xalphax " + LONG, "alpha beta")
excerpt("part-without-letter-case", LONG + "XRATIOX " + LONG, "ratio")
excerpt("part-of-chinese-text", "前言部分介绍研究背景。" * 40 + "屋顶的反射率为零点六一。" + "后面列出仪器清单。" * 40, "反射率")
# A word that stands whole anywhere switches the search for parts off.
excerpt("whole-word-before-parts", LONG + "xratiox " + LONG + "roof " + LONG, "ratio roof")
# "ratio" stands in every part of 512 characters, "storm" in one.
excerpt("rare-word-before-frequent", ("ratio " + filler(505)) * 4 + "storm " + LONG, "ratio storm")
# Counted in full, the three "alpha" would beat "alpha beta".
excerpt("repeated-word-counts-half", LONG + "alpha alpha alpha " + LONG + "alpha beta " + LONG + "beta " + LONG,
        "alpha beta")
# The window that "ratio" would open holds both words. Only the telling word opens one.
COMMON = ("ratio " + filler(505)) * 3 + "ratio" + " " * 60 + "storm " + LONG
excerpt("a-common-word-opens-no-window", COMMON, "ratio storm")
# A word is as rare as the parts of 512 characters that hold it are few, however often it stands in one.
excerpt("rarity-is-counted-by-parts-not-by-places",
        "alpha".ljust(600) + "alpha".ljust(500) + ("beta".ljust(130)) * 3 + "beta " + LONG, "alpha beta")
for slug, gap in (("a-place-at-character-511-is-in-the-first-part", 501),
                  ("a-place-at-character-512-is-in-the-second-part", 502)):
    excerpt(slug, "alpha".ljust(10) + "-" * gap + "alpha".ljust(189) + "beta".ljust(200) + "beta " + LONG, "alpha beta")
for slug, blanks in (("a-word-that-ends-with-the-window-counts", 77),
                     ("a-word-one-past-the-window-does-not-count", 78)):
    excerpt(slug, LONG + "alpha" + " " * blanks + "beta " + LONG + "alpha beta " + LONG, "alpha beta")
# A word of the question counts at its place while the window holds it whole, and opens a window if it counts half
# as much as the rarest or more.
EDGES = (
    ("word-at-the-start-of-a-window-counts", [(600, "beta"), (642, "alpha"), (700, "gamma")], "alpha beta gamma"),
    ("word-that-starts-before-a-window-is-taken-out",
     [(600, "alpha"), (610, "beta"), (653, "alpha"), (700, "gamma")], "alpha beta gamma"),
)
for slug, places, query in EDGES:
    excerpt(slug, placed(1200, *places), query)
LONG_WORD = "alpha" * 9
# "beta" stands in 6 of 10 parts and opens no window. It reaches into the window that the first long word opens.
excerpt("word-that-starts-before-a-window-is-not-counted",
        placed(4700, (555, "beta"), (600, LONG_WORD), (800, LONG_WORD), (850, "beta"),
               *((at, "beta") for at in (1600, 2100, 2600, 3100, 3600))), f"{LONG_WORD} beta")
# In 19 parts, a word of 14 weighs exactly half as much as a word of 10, and so opens a window.
excerpt("word-of-exactly-half-the-weight-opens-a-window",
        placed(9300, (542, "beta"), *((512 * part + 100, "alpha") for part in range(10)),
               *((512 * part + 350, "beta") for part in range(14))), "alpha beta")
# "alpha" and "beta" stand in 3 parts, "gamma" in one. In 7 parts "gamma" wins, in 8 the two together.
SPREAD = ((100, "alpha"), (110, "beta"), (1100, "alpha"), (1600, "beta"), (2100, "alpha"), (2600, "beta"),
          (3100, "gamma"))
excerpt("weights-in-7-parts", placed(3500, *SPREAD), "alpha beta gamma")
excerpt("weights-in-8-parts", placed(4000, *SPREAD), "alpha beta gamma")
excerpt("long-rare-word-before-a-common-one", ("the " + filler(505)) * 4 + "x" * 200 + " " + LONG, "the " + "x" * 200)
excerpt("earlier-of-two-equal-windows", LONG + "ratio " + LONG + "ratio " + LONG, "ratio")
excerpt("later-window-with-more-words", LONG + "roof " + LONG + "roof ratio " + LONG, "roof ratio")
excerpt("only-the-first-128-words", LONG + "needle " + LONG,
        " ".join(f"q{number}" for number in range(128)) + " needle")
excerpt("the-128th-word-counts", LONG + "needle " + LONG,
        " ".join(f"q{number}" for number in range(127)) + " needle")
excerpt("word-longer-than-the-width", LONG + "x" * 200 + " " + LONG, "x" * 200)
excerpt("word-longer-than-the-width-at-the-start", "x" * 200 + " " + LONG, "x" * 200)
excerpt("long-word-beside-a-short-one", LONG + "x" * 200 + " roof " + LONG, "x" * 200 + " roof")
excerpt("lines-are-counted-from-one", "".join(f"line {number}\r\n" for number in range(60)) + "ratio\n" + "tail\n" * 60,
        "ratio")
# The excerpt ends in a line feed, which belongs to the line it ends.
excerpt("ends-with-a-line-feed", "a" * 126 + "\n\n" + "b" * 40, "zzz")
excerpt("starts-behind-a-line-feed", "\n" + LONG + "ratio " + LONG, "ratio")
excerpt("short-body-with-a-part-of-a-word", "x" * 60 + "ratio", "atio")
excerpt("one-character-behind-the-start", "a " * 61 + "ratio " + "b", "ratio")
excerpt("lines-ended-by-carriage-returns", "one\r" * 40 + "ratio", "ratio")
excerpt("places-count-code-points", "\U0001d538" * 200 + " ratio " + "\U0001d539" * 200, "ratio")
excerpt("russian-words", "Крыша нагревается летом. " * 20 + "Отражательная способность крыши. " + "Список приборов. " * 20,
        "способность крыши")
excerpt("width-at-the-greatest", "a " * 2100 + "ratio " + "b " * 40, "ratio", 4096)
CASES.value("excerpt", "default-width", args=["a " * 700 + "ratio " + "b " * 700, "ratio"])
excerpt("query-at-the-length-limit", "ratio", "a " * 2045 + " ratio")
excerpt("query-with-half-a-surrogate-pair", LONG + "ratio " + LONG, "\ud800 ratio")

# The limit of 16 MiB on a body has no vector: one at it and one past it would hold 32 MiB, far more than the rest
# of the file. tests/test_core_passages.py refuses one character over it.
refused("body-is-nothing", None, "a", 128, BODY_TYPE)
refused("body-is-bytes", b"a", "a", 128, BODY_TYPE)
refused("query-is-a-number", "a", 5, 128, QUERY_TYPE)
refused("query-empty", "a", "", 128, QUERY_SIZE)
refused("query-over-the-length-limit", "a", "a" * 4097, 128, QUERY_SIZE)
refused("width-under-the-least", "a", "a", 127, WIDTH_RANGE)
refused("width-over-the-greatest", "a", "a", 4097, WIDTH_RANGE)
refused("width-is-a-float", "a", "a", 1200.0, WIDTH_TYPE)
refused("width-is-true", "a", "a", True, WIDTH_TYPE, backstop=WIDTH_RANGE)
CASES.refusal("excerpt", "body-with-half-a-surrogate-pair", args=["a\ud800", "a"],
              raises="builtins.UnicodeEncodeError",
              message="'utf-8' codec can't encode character '\\ud800' in position 1: surrogates not allowed",
              guard='body.encode("utf-8")')

# ----------------------------------------------------------------------------- find_passages: whole texts
found("whole-texts-come-back", ["The roof ratio was 0.61.", "", "  ", "Nothing else."], "roof ratio")
found("whole-texts-that-fit-exactly", ["a" * 200, "b" * 56], "c", count=2)
found("one-character-too-many-to-come-back-whole", ["a" * 200, "b" * 57], "c", count=2)
found("whole-texts-beyond-the-count", ["ratio", "beta", "ratio beta", "d", "e"], "ratio beta", count=1)
found("whole-texts-all-empty", ["", ""], "ratio")
found("whole-texts-with-scripts-without-blanks", ["屋顶的反射率。"], "屋顶", count=1)

# ----------------------------------------------------------------------------- find_passages: the choice
CLUSTERS = "".join(filler(600) + cluster for cluster in
                   ("alpha one.", "alpha beta gamma two.", "alpha beta three.")) + filler(600)
found("passages-in-the-order-of-their-score", [CLUSTERS], "gamma beta alpha")
found("count-ends-the-choice", [CLUSTERS], "gamma beta alpha", count=2)
found("no-match-no-passage", [filler(600), filler(600)], "absent", count=4)
found("fewer-passages-than-the-count", [filler(900) + "alpha " + filler(900) + "alpha " + filler(900)], "alpha",
      count=16)
TWICE = filler(600) + "alpha " + filler(600) + "alpha " + filler(600)
found("tie-goes-to-the-earlier-text-and-place", [TWICE, TWICE], "alpha", count=4)
found("rarer-word-across-texts", [filler(600) + "alpha " + filler(600), filler(600) + "alpha " + filler(600),
                                  filler(600) + "beta " + filler(600)], "alpha beta", count=2)
found("word-that-recurs-everywhere", [("the " + filler(500)) * 6 + "storm the " + filler(600)], "the storm", count=3)
found("a-common-word-opens-no-passage",
      [("ratio " + filler(505)) * 3 + "ratio" + " " * 60 + "storm " + filler(600)], "ratio storm", count=1)
found("weights-in-7-parts", [placed(3500, *SPREAD)], "alpha beta gamma", count=1)
found("weights-in-8-parts", [placed(4000, *SPREAD)], "alpha beta gamma", count=1)
found("best-passage-at-the-start-of-a-text", ["alpha beta " + filler(600) + "alpha " + filler(600)], "alpha beta",
      count=1)
found("best-passage-at-the-end-of-a-text", [filler(600) + "alpha " + filler(600) + "alpha beta"], "alpha beta",
      count=1)
found("best-passage-before-a-weaker-end", [filler(600) + "alpha beta " + filler(600) + "alpha"], "alpha beta",
      count=1)
found("match-near-the-end-of-a-text-keeps-its-lead", [filler(600) + "alpha " + "y" * 100], "alpha", count=1)
found("long-rare-word-before-a-common-one", [("the " + filler(505)) * 4 + "x" * 200 + " " + filler(600)],
      "the " + "x" * 200, count=1)
# Between the first two passages are 20 characters that hold "alpha". They are not searched.
found("short-rest-between-two-passages-is-left",
      [placed(3500, (300, "beta"), (390, "alpha"), (448, "gamma"),
              *((at, "alpha") for at in (1100, 1600, 2100, 2600, 3100)))], "alpha beta gamma")
found("two-parts-in-one-word-both-count", [filler(600) + "qabc " + filler(200) + "qabcqxyz " + filler(600)],
      "abc xyz", count=1)
# Neither part has a place of its own in the word with two ligatures, so only the one asked first counts there.
found("two-parts-without-a-place-count-once", [filler(600) + "zﬁt " + filler(200) + "ﬁxﬁt " + filler(600)],
      "fit fix", count=1)
found("repeated-word-counts-half-in-passages",
      [filler(600) + "alpha alpha alpha " + filler(600) + "alpha beta " + filler(600) + "beta " + filler(600)],
      "alpha beta", count=1)
# The first window would end inside the second "alpha", which is left to the next passage.
found("word-an-earlier-passage-would-cut-goes-to-the-next", [filler(595) + " alpha" + " " * 80 + "alpha " + filler(600)], "alpha", count=2)
# The first passage opens a third of its width before "beta": at character 31, or 32.
for slug, opening in (("rest-of-31-characters-is-left", 31), ("rest-of-32-characters-is-searched", 32)):
    front = "alpha" + " " * (opening + 128 // 3 - 5) + "beta "
    found(slug, [front + filler(600) + ("alpha " + filler(600)) * 8], "beta alpha", count=2)
found("match-at-both-ends-of-a-text", ["alpha " + filler(600) + "beta"], "beta alpha", count=2)
found("lines-and-code-points", ["\U0001d538 line\r\n" * 40 + "the ratio stands here\n" + "tail \U0001f600\n" * 40],
      "ratio", count=1)
found("width-at-the-greatest", [filler(4000) + "ratio " + filler(200)], "ratio", width=4096, count=1)
found("count-at-the-greatest", [("alpha " + filler(160)) * 18], "alpha", count=16)
found("word-of-the-question-longer-than-the-width", [filler(300) + "x" * 200 + " " + filler(300)], "x" * 200, count=1)
# No match is as short as the window that opens at the start of the text.
found("long-word-at-the-start-of-a-text", ["x" * 200 + " " + filler(600)], "x" * 200, count=1)
found("word-longer-than-the-width-beside-another",
      [filler(600) + "x" * 200 + " roof " + filler(600)], "x" * 200 + " roof", count=2)

# ----------------------------------------------------------------------------- find_passages: whole words and numbers
# In the next two loops the window runs from character 553 to 681: "alpha" at 595 opens it.
for slug, at, number in (("number-that-fits-stays-in-the-passage", 676, "1 200"),
                         ("end-moves-in-front-of-a-grouped-number", 678, "1 200"),
                         ("end-moves-in-front-of-a-decimal", 678, "1,234.5"),
                         ("end-moves-in-front-of-a-scale-word", 677, "5 million"),
                         ("end-moves-in-front-of-a-sum-of-money", 678, "$5.2 million"),
                         ("end-moves-in-front-of-a-number-with-a-sign", 680, "-30"),
                         ("end-moves-in-front-of-a-percentage", 680, "5.5%"),
                         ("end-moves-in-front-of-a-russian-scale-word", 677, "5 млн")):
    found(slug, [placed(1200, (595, "alpha"), (at, number))], "alpha", count=1)
for slug, at, number in (("start-moves-behind-a-grouped-number", 550, "12 000 kiln"),
                         ("start-moves-behind-a-scale-word", 550, "5 million"),
                         ("start-moves-behind-a-decimal", 551, "1,234.5")):
    found(slug, [placed(1200, (at, number), (595, "alpha"))], "alpha", count=1)
# The window would end on the blank between a number and what belongs to it, or start on it.
for slug, at, number in (("end-does-not-stay-on-the-blank-before-a-scale-word", 679, "5 million"),
                         ("end-does-not-stay-on-the-blank-before-a-percent-sign", 679, "5 %"),
                         ("end-does-not-stay-on-a-blank-within-a-grouped-number", 679, "1 200 000")):
    found(slug, [placed(1200, (595, "alpha"), (at, number))], "alpha", count=1)
for slug, at, number in (("start-does-not-stay-on-the-blank-before-a-scale-word", 552, "5 million"),
                         ("start-does-not-stay-on-a-percent-sign", 551, "5 %"),
                         ("start-does-not-stay-within-a-grouped-number", 548, "1 200 000")):
    found(slug, [placed(1200, (at, number), (595, "alpha"))], "alpha", count=1)
for slug, between, number in (("end-moves-in-front-of-a-japanese-number-of-two-scales", 78, "1兆2,300億円"),
                              ("end-moves-in-front-of-a-japanese-number-of-ten-thousands", 80, "3万5000人")):
    found(slug, ["窓" * 300 + "電力" + "の" * between + number + "です。" + "窓" * 300], "電力", count=1)
# The window would start at the sign that follows the first digit of the number in front of the match.
for slug, number, between in (("start-is-not-at-the-larger-sign-of-a-japanese-number", "1兆2,300億円", 34),
                              ("start-is-not-at-the-smaller-sign-of-a-japanese-number", "3万5000人", 36)):
    found(slug, ["窓" * 300 + number + "の" * between + "電力" + "窓" * 300], "電力", count=1)
# "million" is a word of the question and part of "3.75 million". It stands in many parts of the text, so only
# "alpha" opens a window, which would start inside the number.
MILLIONS = [(at, "million") for at in (1100, 1600, 2100, 2600, 3100)]
found("start-moves-out-to-take-in-the-number-of-the-match",
      [placed(3500, (550, "3.75 million"), (595, "alpha"), *MILLIONS)], "alpha million", count=1)
# A second "million" near the end of the window leaves no room in front, so the one with its number is left out.
found("match-whose-number-does-not-fit-is-left-out",
      [placed(3500, (550, "3.75 million"), (595, "alpha"), (673, "million"), *MILLIONS)], "alpha million", count=1)
# The start gives up a run of letters, which makes room at the end.
found("end-moves-out-to-take-in-the-scale-word-of-the-match",
      [placed(1200, (545, "z" * 20), (595, "alpha"), (676, "3.75 million"))], "alpha 3", count=1)
for slug, between in (("japanese-number-that-fits-stays", 76), ("end-moves-in-front-of-a-japanese-number", 80)):
    found(slug, ["窓" * 300 + "電力" + "の" * between + "2,300億円です。" + "窓" * 300], "電力", count=1)
found("match-inside-a-row-without-blanks", ["a" * 300 + ",alpha," + "b" * 300], "alpha", count=1)
# A passage gives up 128 characters at most at an end: here the run that its window ends in starts 128 before, or 129.
for slug, start in (("end-moves-back-over-128-characters", 384), ("end-is-left-inside-a-longer-run", 383)):
    found(slug, ["alpha".ljust(start) + "z" * 600], "alpha", width=512, count=1)
# The same at a start: the window begins at character 530, and the run in front of the match ends 128 behind, or 129.
for slug, blank in (("start-moves-over-128-characters", 658), ("start-is-left-inside-a-longer-run", 659)):
    found(slug, [("z" * blank).ljust(700) + "alpha " + filler(600)], "alpha", width=512, count=1)
found("window-at-the-start-of-a-text-keeps-its-first-word", ["one two three alpha " + filler(600) + "end"], "alpha",
      count=1)
found("window-at-the-end-of-a-text-keeps-its-last-word", [filler(600) + "alpha one two"], "alpha", count=1)
# No word is cut between the two parts of "well-known", and the passage still ends at a blank in front of it.
found("end-moves-to-a-blank-from-a-hyphenated-word", [placed(1200, (595, "alpha"), (676, "well-known"))], "alpha",
      count=1)
found("end-stays-behind-the-last-match", [placed(595) + "alpha," + "z" * 200], "alpha", count=1)

# ----------------------------------------------------------------------------- find_passages: parts of words
found("parts-of-words-where-no-word-stands-whole",
      [filler(600) + "The narrations ran long. " + filler(600), filler(600)], "narration ON", count=2)
found("part-of-two-characters-is-not-looked-for", [filler(600) + "The narrations ran long. " + filler(600)], "ar",
      count=2)
found("whole-word-switches-parts-off", [filler(600) + "The narrations ran long. " + filler(600)], "narr ran",
      count=2)
# Else "xatioxnarratiox" would score for both parts and win over the earlier word.
found("part-inside-a-longer-one-does-not-count",
      [filler(600) + "xnarratiox " + filler(600) + "xatioxnarratiox " + filler(600)], "atio narratio", count=1)
found("parts-that-overlap", [filler(600) + "xabcdex " + filler(600)], "abc cde bcd", count=2)
found("part-that-stands-twice-in-a-word", [filler(600) + "xabcabcx " + filler(600)], "abc", count=2)
found("part-behind-eszett", ["ß" * 100 + " " + filler(600) + "Die Hauptstraßenbahn fährt. " + filler(600)],
      "strasse", count=2)
found("part-written-as-capital-eszett", [filler(600) + "Die Hauptstraßenbahn fährt. " + filler(600)], "STRAẞE",
      count=2)
found("part-behind-a-ligature", [filler(600) + "The ﬁlesystem failed. " + filler(600)], "file", count=2)
found("part-of-full-width-letters", [filler(600) + "Code ＡＢＣＤＥ stands here. " + filler(600)], "bcd", count=2)
# The written "ﬁ" is one character, so where "il" starts in the word cannot be told.
found("part-without-a-place-in-a-word-of-128", [filler(600) + "b" * 125 + "ﬁle " + filler(600)], "bfile", count=1)
found("part-without-a-place-in-a-word-of-129", [filler(600) + "b" * 126 + "ﬁle " + filler(600)], "bfile", count=1)
found("part-far-inside-a-very-long-word", ["b" * 300 + "needle" + "c" * 300], "NEEDLE", count=2)
# "arratio" and "rrat" stand inside "narration". The first window would start inside that word at character 595.
found("word-with-a-part-of-the-question-is-not-cut", [filler(595) + "narration" + " " * 39 + "narration " * 8 + filler(600)],
      "arratio rrat", count=2)
MANY = [f"q{number}q" for number in range(100, 228)]
found("the-128th-part-is-looked-for", [filler(600) + "xneedlex " + filler(600)], " ".join([*MANY[:127], "needle"]),
      count=1)
found("only-the-first-128-parts", [filler(600) + "xneedlex " + filler(600)], " ".join([*MANY, "needle"]), count=1)
# More different words than are remembered with their parts.
found("more-words-than-are-remembered", [" ".join(f"w{number:04d}" for number in range(4097)) + " needless"], "eedl",
      count=1)

# ----------------------------------------------------------------------------- find_passages: other scripts and forms
for slug, introduction, answer, question in (
        ("russian", "Во введении описан выбор участка. ",
         "Отражательная способность крыши после бури составила 0,61. ", "отражательная способность крыши"),
        ("greek", "Η εισαγωγή περιγράφει τον χώρο. ", "Η ανακλαστικότητα της ΣΤΈΓΗΣ έπεσε στο 0,61. ",
         "ανακλαστικότητα στέγης"),
        ("arabic", "تصف المقدمة اختيار الموقع. ", "بلغت انعكاسية السقف بعد العاصفة 0.61. ", "انعكاسية السقف"),
        ("chinese", "前言部分介绍研究背景。", "风暴之后屋顶的反射率为零点六一。", "屋顶反射率"),
        ("japanese", "はじめに調査地点を説明する。", "嵐のあと屋根の反射率は零点六一だった。", "屋根の反射率"),
        ("thai", "บทนำอธิบายสถานที่ศึกษา ", "หลังพายุค่าการสะท้อนของหลังคาคือ 0.61 ", "การสะท้อนของหลังคา")):
    around = introduction * (600 // len(introduction))
    found(f"{slug}-question", [around + answer + around], question, width=200, count=1)
found("one-chinese-character-inside-a-run",
      [filler(600) + "地下水位下降。" + filler(600) + "城市公园。" + filler(600)], "水 公园", count=2)
found("one-chinese-character-alone", [filler(600) + "水。" + filler(600)], "水", count=1)
found("decomposed-voicing-mark-as-one-character", [filler(600) + "雨か\u3099降る。" + filler(600)], "が", count=1)
found("chinese-question-without-a-match", [filler(600) + "屋顶的反射率。" + filler(600)], "顶棚", count=1)
found("question-without-blanks-and-latin-text", [filler(600)], "屋顶", count=1)
found("decomposed-text", [filler(600) + "Die Ho\u0308he u\u0308ber Grund. " + filler(600)], "höhe über", count=1)
found("decomposed-question", [filler(600) + "Die Höhe über Grund. " + filler(600)], "ho\u0308he u\u0308ber", count=1)
found("full-width-digits", [filler(600) + "Es waren ２０２６ Stück. " + filler(600)], "2026", count=1)
found("chosen-picture-of-a-character", [filler(600) + "Die Stadt 葛\U000e0100城市 liegt hier. " + filler(600)], "葛城",
      count=1)
found("repeated-words-of-the-question", [filler(600) + "alpha beta. " + filler(600)], "beta BETA alpha beta", count=1)
found("half-width-katakana-text", [filler(600) + "ﾃﾞｰﾀ分析を行う。" + filler(600)], "データ", count=1)
found("half-width-katakana-question", [filler(600) + "データ分析を行う。" + filler(600)], "ﾃﾞｰﾀ", count=1)

# ----------------------------------------------------------------------------- find_passages: refusals
given("request-is-nothing", None)
given("request-is-a-list", [])
given("request-without-a-version", {})
changed("request-with-an-unknown-field", more=1)
changed("request-of-another-version", schema_version="evidence-find-passages-request/v2")
given("request-without-a-query", {"schema_version": "evidence-find-passages-request/v1", "texts": ["a"],
                                  "width": 128, "count": 1})
changed("texts-empty", texts=[])
found("texts-at-the-count-limit", ["a"] * 64, "a", count=1)
changed("texts-over-the-count-limit", texts=["a"] * 65)
changed("texts-are-not-a-list", texts="a")
changed("text-is-not-text", texts=["a", 1])
changed("text-with-half-a-surrogate-pair", texts=["\ud800"])
found("text-at-the-length-and-byte-limit", ["x" * (4 * MIB)], "absent", count=1)
# One text over the limit of one text has no vector, which would add 4 MB; the schemas vector holds that limit.
# As many characters as the limit has bytes, and one byte more.
changed("texts-over-the-byte-limit", texts=["é" + "x" * (4 * MIB - 1)])
changed("query-empty", query="")
changed("query-without-words", query=" ?! \u0301")
found("query-of-the-greatest-length", ["a"], "a" * 4096, count=1)
changed("query-over-the-length-limit", query="a" * 4097)
changed("query-is-not-text", query=None)
changed("query-with-half-a-surrogate-pair", query="\udfff")
changed("width-under-the-least", width=127)
changed("width-over-the-greatest", width=4097)
changed("width-is-true", width=True)
changed("count-zero", count=0)
changed("count-over-the-greatest", count=17)
changed("count-is-a-float", count=1.0)
# The first field of the request that is wrong is named, whatever the order of the object.
given("first-wrong-field-is-named", {"count": 0, "width": 1, "query": "", "texts": [],
                                     "schema_version": "evidence-find-passages-request/v1"})

# A match that is a part of "COVID-19" is shown with all of it, or else left to another passage.
# The window opens 42 characters before "spring", and COVID would end two characters before its end.
AROUND = "spring" + (" it is said that" * 5)[:72]
for slug, text in (
    ("match-of-a-longer-name-in-the-middle", LONG + "In spring COVID-19 spread. " + LONG),
    ("match-of-a-longer-name-near-the-end-of-the-window", LONG + AROUND + " COVID-19 spread. " + LONG),
    ("match-of-a-longer-name-that-does-not-fit", "spring " + "x" * 114 + " COVID-19 spread in it. " + LONG),
):
    found(slug, [text], "spring COVID", count=2)
found("match-at-the-end-of-a-longer-run", ["Report. " * 5 + "part-" * 50 + "ferry and then " + LONG], "ferry", count=1)
found("only-match-inside-a-run-wider-than-a-passage", [LONG + "part-" * 60 + "ferry" + "-part" * 60 + " " + LONG], "ferry", count=1)
# A line end parts no number, no range and no product, and neither do Windows line ends.
for slug, end in (("", "\n"), ("-with-windows-line-ends", "\r\n")):
    for name, before, behind in (("number", "5", "million"), ("range", "5 mg-", "10 mg"), ("product", "3 ×", "4 cm"), ("days", "28 Dec.–", "5 Jan.")):
        text = LONG + "steel " + "it is " * 13 + f"{before}{end}{behind} in all of it. " + LONG
        found(f"{name}-in-two-lines{slug}", [text], "steel", count=1)

# ----------------------------------------------------------------------------- lines no vector runs
CASES.unreached("return False", "unreachable: the part that is asked about holds a match or reaches one, and no blank "
                                "is a part of a match, so more than blanks stands between the two places")
for name in ("_request_shape", "_result_shape"):
    CASES.unreached(f"def {name}(", "unreachable: the stem calls it only while it is loaded, before any vector runs; "
                                    "the vector of schemas holds all it builds")

# ----------------------------------------------------------------------------- ledger
TEXTS = "withdrawn: the texts in its value were corrected, so the frozen ones no longer hold"
CASES.retire("schemas:request-and-result", TEXTS)
CASES.retire("find_passages:number-of-the-match-is-left-out-where-there-is-no-room",
             "withdrawn: a match whose number does not fit beside it is left to another passage now")
