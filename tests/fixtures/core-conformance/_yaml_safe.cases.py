"""Conformance cases for ``_yaml_safe``: inputs and the intended outcome of each.

The stem reads YAML with PyYAML and picks its parser at import: the LibYAML-backed
``CSafeLoader`` when PyYAML was built with it, the pure-Python ``SafeLoader`` otherwise.
``safe_load`` uses whichever was picked. ``safe_load_current`` and ``compose_current`` send
inputs that hold a tab or the text ``%YAML`` to the pure-Python loader and, when the picked
parser refuses anything else, read the same text again with the pure-Python loader. Every
YAML refusal they give is therefore worded by the pure-Python parser, and so are the
values they return, whichever parser was picked.

The two parsers differ in three ways that show in vectors, and those vectors are named
``accelerated-...`` because their outcome is the one LibYAML gives:

* ``safe_load`` words each YAML error without the snippet the pure-Python parser adds
  (``found undefined alias`` against ``found undefined alias 'u'``), and gives other
  Reader, Scanner and Parser messages, and a ``TypeError`` or ``UnicodeEncodeError``
  where the pure-Python parser gives an ``AttributeError`` or a ``ReaderError``.
* ``safe_load`` accepts a tab after a colon, at the end of a line and in a flow
  collection, which the pure-Python parser refuses.
* ``safe_load_current`` returns what LibYAML accepts for a byte-order mark at the start
  of a line after a document end or inside a block scalar, which the pure-Python parser
  refuses or reads differently; and a lone surrogate escapes it as a
  ``UnicodeEncodeError``, which is not a YAML error and so is not retried.

Every other vector gives the same outcome under both parsers. The marks, wording, node
styles and nodes of a vector named ``accelerated-...`` are LibYAML's; the harness records a
LibYAML mark as another class than a mark of the pure-Python parser. ``compose_current``
returns the nodes ``yaml.compose`` builds; a plain scalar's style is ``""`` from LibYAML
and ``None`` from the pure-Python parser, so the nodes of the vectors that LibYAML composes
are named ``accelerated-...`` and those that the pure-Python parser composes (a tab or a
version directive in the text, or a text LibYAML refuses and the pure-Python parser reads)
are not. A node that contains itself (``&x [*x]``) has no record and has no vector.
Messages are PyYAML's wording and frozen as such.
"""

from tests._conformance_cases import Cases

CASES = Cases("_yaml_safe")

LOAD = "yaml.load(stream, Loader=SafeLoader)"
PURE_LOAD = "yaml.load(stream, Loader=yaml.SafeLoader)"
PURE_COMPOSE = "yaml.compose(stream, Loader=yaml.SafeLoader)"
COMPOSE = "yaml.compose(stream, Loader=SafeLoader)"
ACCELERATED_THEN_PORTABLE = "safe_load(stream)"
MARKER_TEST = "any(marker in stream for marker in markers)"


# ----------------------------------------------------------------------------- safe_load
# Input that both parsers read the same: a value for each kind of node, and the text/bytes forms.
CASES.value('safe_load', 'empty-text', args=[''])
CASES.value('safe_load', 'empty-bytes', args=[b''])
CASES.value('safe_load', 'comment-only', args=['# only a comment\n'])
CASES.value('safe_load', 'document-marker-only', args=['---\n'])
CASES.value('safe_load', 'plain-scalar', args=['text'])
CASES.value('safe_load', 'mapping', args=['a: 1'])
CASES.value('safe_load', 'mapping-as-bytes', args=[b'a: 1'])
CASES.value('safe_load', 'sequence', args=['- 1\n- 2'])
CASES.value('safe_load', 'flow-collections', args=['a: [1, 2, {b: c}]'])
CASES.value('safe_load', 'block-scalars', args=['a: |\n x\n y\nb: >-\n p\n q\n'])
CASES.value('safe_load', 'anchor-and-alias', args=['a: &x [1]\nb: *x'])
CASES.value('safe_load', 'merge-key', args=['a: 1\n<<: {b: 2}'])
CASES.value('safe_load', 'merge-key-list', args=['<<: [{a: 1}, {a: 2}]'])
CASES.value('safe_load', 'duplicate-key-last-wins', args=['a: 1\na: 2'])
CASES.value('safe_load', 'two-documents-marker-and-end', args=['a: 1\n...\n'])
CASES.value('safe_load', 'integers-and-floats', args=['a: 007\nb: 0x1F\nc: 0b101\nd: 12:30:45\ne: 1_000\nf: +1\ng: 1.5\nh: 1.0e+3\ni: 1_0.5'])
CASES.value('safe_load', 'special-floats', args=['a: .inf\nb: -.inf\nc: .nan'])
CASES.value('safe_load', 'not-a-number-forms', args=['a: 0o7\nb: 1e3\nc: 1_000_'])
CASES.value('safe_load', 'booleans-and-null', args=['a: yes\nb: No\nc: ~\nd: null\ne: ON'])
CASES.value('safe_load', 'explicit-tags', args=["a: !!str 1\nb: !!float 1\nc: !!int '7'"])
CASES.value('safe_load', 'binary-tag', args=['a: !!binary aGk='])
CASES.value('safe_load', 'set-tag', args=['a: !!set {x, y}'])
CASES.value('safe_load', 'omap-tag', args=['a: !!omap [a: 1, b: 2]'])
CASES.value('safe_load', 'pairs-tag', args=['a: !!pairs [a: 1, a: 2]'])
CASES.value('safe_load', 'date', args=['a: 2026-08-09'])
CASES.value('safe_load', 'naive-datetime', args=['a: 2026-08-09 01:02:03'])
CASES.value('safe_load', 'utc-datetime-with-fraction', args=['a: 2026-08-09T01:02:03.5Z'])
CASES.value('safe_load', 'offset-datetime', args=['a: 2026-08-09T01:02:03+02:00'])
CASES.value('safe_load', 'quoted-escapes', args=['a: "\\x41\\u00e9\\U0001F600\\t"\nb: \'it\'\'s\''])
CASES.value('safe_load', 'tab-inside-a-quoted-scalar', args=['a: "x\ty"'])
CASES.value('safe_load', 'tab-inside-a-comment', args=['a: 1 # c\td'])
CASES.value('safe_load', 'cr-lf-and-cr-line-ends', args=['a: 1\r\nb: 2\rc: 3'])
CASES.value('safe_load', 'non-ascii', args=['a: é\nb: 😀'])
CASES.value('safe_load', 'line-separator-in-a-plain-scalar', args=['a: 1 \u2028 b'])
CASES.value('safe_load', 'byte-order-mark-first', args=['\ufeffa: 1'])
CASES.value('safe_load', 'utf-8-bytes', args=[b'a: \xc3\xa9'])
CASES.value('safe_load', 'utf-16-little-endian-bytes', args=[b'\xff\xfea\x00:\x001\x00'])
CASES.value('safe_load', 'utf-16-big-endian-bytes', args=[b'\xfe\xff\x00a\x00:\x001'])
CASES.value('safe_load', 'utf-8-bom-bytes', args=[b'\xef\xbb\xbfa: 1'])
CASES.value('safe_load', 'key-order-is-kept', args=['z: 1\na: 2\nm: 3'])
CASES.value('safe_load', 'complex-key', args=['? a\n? b'])
CASES.value('safe_load', 'integer-key', args=['1: a\n2: b'])
CASES.value('safe_load', 'explicit-null-tag-with-text', args=['a: !!null x'])
CASES.value('safe_load', 'bool-tag', args=['a: !!bool yes'])
CASES.value('safe_load', 'tag-uri-form', args=['a: !<tag:yaml.org,2002:str> x'])
CASES.value('safe_load', 'next-line-character-after-a-value', args=['a: 1\x85'])
# What the picked parser refuses through the shared constructor: not YAML errors, so both parsers word them alike.
CASES.refusal('safe_load', 'int-tag-with-text', args=['a: !!int abc'], raises='builtins.ValueError',
              message="invalid literal for int() with base 10: 'abc'",
              guard=LOAD)
CASES.refusal('safe_load', 'float-tag-with-text', args=['a: !!float x'], raises='builtins.ValueError',
              message="could not convert string to float: 'x'",
              guard=LOAD)
CASES.refusal('safe_load', 'bool-tag-with-unknown-word', args=['a: !!bool maybe'], raises='builtins.KeyError',
              message="'maybe'",
              guard=LOAD)
CASES.refusal('safe_load', 'timestamp-tag-with-text', args=['a: !!timestamp zz'], raises='builtins.AttributeError',
              message="'NoneType' object has no attribute 'groupdict'",
              guard=LOAD)
CASES.refusal('safe_load', 'int-tag-with-nothing', args=["a: !!int ''"], raises='builtins.IndexError',
              message='string index out of range',
              guard=LOAD)
CASES.refusal('safe_load', 'date-with-month-thirteen', args=['a: 2026-13-45'], raises='builtins.ValueError',
              message='month must be in 1..12, not 13',
              guard=LOAD)
CASES.refusal('safe_load', 'date-with-day-thirty-in-february', args=['a: 2026-02-30'], raises='builtins.ValueError',
              message='day 30 must be in range 1..28 for month 2 in year 2026',
              guard=LOAD)
CASES.refusal('safe_load', 'datetime-with-hour-twenty-five', args=['a: 2026-08-09T25:00:00Z'], raises='builtins.ValueError',
              message='hour must be in 0..23, not 25',
              guard=LOAD)
# Accepted by LibYAML and refused by the pure-Python parser: a tab in the text outside a quoted scalar.
CASES.value('safe_load', 'accelerated-tab-after-colon', args=['a:\t1'])
CASES.value('safe_load', 'accelerated-tab-at-line-end', args=['a: 1\t'])
CASES.value('safe_load', 'accelerated-tab-in-a-flow-sequence', args=['[\t1]'])
CASES.value('safe_load', 'accelerated-tab-after-colon-in-bytes', args=[b'a:\t1'])
# A version directive: 1.1 is read by both parsers, and above it LibYAML refuses.
CASES.value('safe_load', 'version-directive-one-one', args=['%YAML 1.1\n---\na: 1'])
CASES.refusal('safe_load', 'accelerated-version-directive-one-three', args=['%YAML 1.3\n---\na: 1'], raises='yaml.parser.ParserError',
              message='found incompatible YAML document\n  in "<unicode string>", line 1, column 1',
              guard=LOAD)
CASES.refusal('safe_load', 'accelerated-version-directive-two', args=['%YAML 2.0\n---\na: 1'], raises='yaml.parser.ParserError',
              message='found incompatible YAML document\n  in "<unicode string>", line 1, column 1',
              guard=LOAD)
# YAML errors as LibYAML words them: one for each kind of error.
CASES.refusal('safe_load', 'accelerated-reader-error-control-character', args=['a: \x01'], raises='yaml.reader.ReaderError',
              message='unacceptable character #x0001: control characters are not allowed\n  in "<unicode string>", position 3',
              guard=LOAD)
CASES.refusal('safe_load', 'accelerated-reader-error-invalid-byte', args=[b'a: \xff'], raises='yaml.reader.ReaderError',
              message='unacceptable character #x00ff: invalid leading UTF-8 octet\n  in "<byte string>", position 3',
              guard=LOAD)
CASES.refusal('safe_load', 'accelerated-scanner-error-mapping-value', args=['a: b: c'], raises='yaml.scanner.ScannerError',
              message='mapping values are not allowed in this context\n  in "<unicode string>", line 1, column 5',
              guard=LOAD)
CASES.refusal('safe_load', 'accelerated-scanner-error-tab-at-line-start', args=['\ta: 1'], raises='yaml.scanner.ScannerError',
              message='while scanning for the next token\nfound character that cannot start any token\n  in "<unicode string>", line 1, column 1',
              guard=LOAD)
CASES.refusal('safe_load', 'accelerated-scanner-error-unknown-escape', args=['a: "\\q"'], raises='yaml.scanner.ScannerError',
              message='while parsing a quoted scalar\n  in "<unicode string>", line 1, column 4\nfound unknown escape character\n  in "<unicode string>", line 1, column 5',
              guard=LOAD)
CASES.refusal('safe_load', 'accelerated-scanner-error-unterminated-quote', args=["a: 'x"], raises='yaml.scanner.ScannerError',
              message='while scanning a quoted scalar\n  in "<unicode string>", line 1, column 4\nfound unexpected end of stream\n  in "<unicode string>", line 1, column 6',
              guard=LOAD)
CASES.refusal('safe_load', 'accelerated-parser-error-open-flow-sequence', args=['a: [1'], raises='yaml.parser.ParserError',
              message='while parsing a flow sequence\n  in "<unicode string>", line 1, column 4\ndid not find expected \',\' or \']\'\n  in "<unicode string>", line 2, column 1',
              guard=LOAD)
CASES.refusal('safe_load', 'accelerated-parser-error-block-mapping', args=['a:\n  - b\n -c'], raises='yaml.parser.ParserError',
              message='while parsing a block mapping\n  in "<unicode string>", line 1, column 1\ndid not find expected key\n  in "<unicode string>", line 3, column 2',
              guard=LOAD)
CASES.refusal('safe_load', 'accelerated-composer-error-undefined-alias', args=['a: *u'], raises='yaml.composer.ComposerError',
              message='found undefined alias\n  in "<unicode string>", line 1, column 4',
              guard=LOAD)
CASES.refusal('safe_load', 'accelerated-composer-error-two-documents', args=['a: 1\n---\nb: 2'], raises='yaml.composer.ComposerError',
              message='expected a single document in the stream\n  in "<unicode string>", line 1, column 1\nbut found another document\n  in "<unicode string>", line 2, column 1',
              guard=LOAD)
CASES.refusal('safe_load', 'accelerated-composer-error-duplicate-anchor', args=['&a a: &a b'], raises='yaml.composer.ComposerError',
              message='found duplicate anchor; first occurrence\n  in "<unicode string>", line 1, column 1\nsecond occurrence\n  in "<unicode string>", line 1, column 7',
              guard=LOAD)
CASES.refusal('safe_load', 'accelerated-constructor-error-unknown-tag', args=['a: !unknown 1'], raises='yaml.constructor.ConstructorError',
              message='could not determine a constructor for the tag \'!unknown\'\n  in "<unicode string>", line 1, column 4',
              guard=LOAD)
CASES.refusal('safe_load', 'accelerated-constructor-error-python-tag', args=['a: !!python/object:os.system x'], raises='yaml.constructor.ConstructorError',
              message='could not determine a constructor for the tag \'tag:yaml.org,2002:python/object:os.system\'\n  in "<unicode string>", line 1, column 4',
              guard=LOAD)
CASES.refusal('safe_load', 'accelerated-constructor-error-unhashable-key', args=['{[k]: v}'], raises='yaml.constructor.ConstructorError',
              message='while constructing a mapping\n  in "<unicode string>", line 1, column 1\nfound unhashable key\n  in "<unicode string>", line 1, column 2',
              guard=LOAD)
CASES.refusal('safe_load', 'accelerated-constructor-error-merge-of-a-scalar', args=['<<: 1'], raises='yaml.constructor.ConstructorError',
              message='while constructing a mapping\n  in "<unicode string>", line 1, column 1\nexpected a mapping or list of mappings for merging, but found scalar\n  in "<unicode string>", line 1, column 5',
              guard=LOAD)
CASES.refusal('safe_load', 'accelerated-surrogate-is-not-encodable', args=['a: \ud800'], raises='builtins.UnicodeEncodeError',
              message="'utf-8' codec can't encode character '\\ud800' in position 3: surrogates not allowed",
              guard=LOAD)
CASES.refusal('safe_load', 'accelerated-none-is-not-a-stream', args=[None], raises='builtins.TypeError',
              message='a string or stream input is required',
              guard=LOAD)
CASES.refusal('safe_load', 'accelerated-bytearray-is-not-a-stream', args=[bytearray(b'a: 1')], raises='builtins.TypeError',
              message='a string or stream input is required',
              guard=LOAD)

# ----------------------------------------------------------------------------- safe_load_current
# Plain input: the same value as safe_load gives, from either parser.
CASES.value('safe_load_current', 'empty-text', args=[''])
CASES.value('safe_load_current', 'empty-bytes', args=[b''])
CASES.value('safe_load_current', 'comment-only', args=['# only a comment\n'])
CASES.value('safe_load_current', 'document-marker-only', args=['---\n'])
CASES.value('safe_load_current', 'mapping', args=['a: 1'])
CASES.value('safe_load_current', 'mapping-as-bytes', args=[b'a: 1'])
CASES.value('safe_load_current', 'sequence-with-anchor', args=['- &a [1]\n- *a'])
CASES.value('safe_load_current', 'mixed-types', args=['a: 007\nb: 2026-08-09\nc: yes\nd: !!binary aGk=\ne: .inf'])
CASES.value('safe_load_current', 'merge-key', args=['a: 1\n<<: {b: 2}'])
CASES.value('safe_load_current', 'cr-lf-and-cr-line-ends', args=['a: 1\r\nb: 2\rc: 3'])
CASES.value('safe_load_current', 'non-ascii-and-utf-16-bytes', args=['a: é😀'])
CASES.value('safe_load_current', 'utf-16-bytes', args=[b'\xff\xfea\x00:\x001\x00'])
CASES.value('safe_load_current', 'tab-inside-a-quoted-scalar', args=['a: "x\ty"'])
CASES.value('safe_load_current', 'tab-inside-a-comment', args=['# \t'])
CASES.value('safe_load_current', 'tab-in-a-quoted-scalar-as-bytes', args=[b'a: "x\ty"'])
# A version directive or a tab sends the text to the pure-Python loader, and its answer is the result.
CASES.value('safe_load_current', 'version-directive-one-one', args=['%YAML 1.1\n---\na: 1'])
CASES.value('safe_load_current', 'version-directive-one-one-as-bytes', args=[b'%YAML 1.1\n---\na: 1'])
CASES.value('safe_load_current', 'version-directive-above-what-libyaml-reads', args=['%YAML 1.3\n---\na: 1'])
CASES.value('safe_load_current', 'version-directive-one-zero', args=['%YAML 1.0\n---\n!!str x'])
CASES.value('safe_load_current', 'version-directive-text-inside-a-scalar', args=["a: '%YAML'"])
CASES.value('safe_load_current', 'version-directive-text-inside-a-comment-as-bytes', args=[b'# %YAML'])
CASES.value('safe_load_current', 'tab-and-version-directive-together', args=['%YAML 1.1\n---\na:\n  - "\t"'])
# What the first parser refuses is read again by the pure-Python loader, which accepts it.
CASES.value('safe_load_current', 'pure-loader-accepts-what-libyaml-refuses', args=['---\n\ufeff]'])
# What LibYAML accepts and the pure-Python parser does not is returned as LibYAML read it.
CASES.value('safe_load_current', 'accelerated-byte-order-mark-after-document-end', args=['a: 1\n...\n\ufeff'])
CASES.value('safe_load_current', 'accelerated-byte-order-mark-in-a-block-scalar', args=['|\n\ufeff'])
CASES.value('safe_load_current', 'accelerated-two-byte-order-marks', args=['\ufeff\ufeff'])
# A tab or a version directive: the pure-Python loader refuses what LibYAML would accept or word differently.
CASES.refusal('safe_load_current', 'tab-after-colon', args=['a:\t1'], raises='yaml.scanner.ScannerError',
              message='while scanning for the next token\nfound character \'\\t\' that cannot start any token\n  in "<unicode string>", line 1, column 3:\n    a:\t1\n      ^',
              guard=(PURE_LOAD, 1))
CASES.refusal('safe_load_current', 'tab-at-line-end', args=['a: 1\t'], raises='yaml.scanner.ScannerError',
              message='while scanning for the next token\nfound character \'\\t\' that cannot start any token\n  in "<unicode string>", line 1, column 5:\n    a: 1\t\n        ^',
              guard=(PURE_LOAD, 1))
CASES.refusal('safe_load_current', 'tab-at-line-start', args=['\ta: 1'], raises='yaml.scanner.ScannerError',
              message='while scanning for the next token\nfound character \'\\t\' that cannot start any token\n  in "<unicode string>", line 1, column 1:\n    \ta: 1\n    ^',
              guard=(PURE_LOAD, 1))
CASES.refusal('safe_load_current', 'tab-in-a-flow-sequence', args=['[\t1]'], raises='yaml.scanner.ScannerError',
              message='while scanning for the next token\nfound character \'\\t\' that cannot start any token\n  in "<unicode string>", line 1, column 2:\n    [\t1]\n     ^',
              guard=(PURE_LOAD, 1))
CASES.refusal('safe_load_current', 'tab-after-dash', args=['- \t1'], raises='yaml.scanner.ScannerError',
              message='while scanning for the next token\nfound character \'\\t\' that cannot start any token\n  in "<unicode string>", line 1, column 3:\n    - \t1\n      ^',
              guard=(PURE_LOAD, 1))
CASES.refusal('safe_load_current', 'tab-in-a-block-scalar-indent', args=['a: |\n\tx'], raises='yaml.scanner.ScannerError',
              message='while scanning for the next token\nfound character \'\\t\' that cannot start any token\n  in "<unicode string>", line 2, column 1:\n    \tx\n    ^',
              guard=(PURE_LOAD, 1))
CASES.refusal('safe_load_current', 'tab-after-colon-in-bytes', args=[b'a:\t1'], raises='yaml.scanner.ScannerError',
              message='while scanning for the next token\nfound character \'\\t\' that cannot start any token\n  in "<byte string>", line 1, column 3:\n    a:\t1\n      ^',
              guard=(PURE_LOAD, 1))
CASES.refusal('safe_load_current', 'tab-at-line-start-in-bytes', args=[b'\ta: 1'], raises='yaml.scanner.ScannerError',
              message='while scanning for the next token\nfound character \'\\t\' that cannot start any token\n  in "<byte string>", line 1, column 1:\n    \ta: 1\n    ^',
              guard=(PURE_LOAD, 1))
CASES.refusal('safe_load_current', 'tab-and-version-directive-two-together', args=['%YAML 2.0\n---\na:\t1'], raises='yaml.parser.ParserError',
              message='found incompatible YAML document (version 1.* is required)\n  in "<unicode string>", line 1, column 1:\n    %YAML 2.0\n    ^',
              guard=(PURE_LOAD, 1))
CASES.refusal('safe_load_current', 'version-directive-two', args=['%YAML 2.0\n---\na: 1'], raises='yaml.parser.ParserError',
              message='found incompatible YAML document (version 1.* is required)\n  in "<unicode string>", line 1, column 1:\n    %YAML 2.0\n    ^',
              guard=(PURE_LOAD, 1))
CASES.refusal('safe_load_current', 'version-directive-two-as-bytes', args=[b'%YAML 2.0\n---\na: 1'], raises='yaml.parser.ParserError',
              message='found incompatible YAML document (version 1.* is required)\n  in "<byte string>", line 1, column 1:\n    %YAML 2.0\n    ^',
              guard=(PURE_LOAD, 1))
CASES.refusal('safe_load_current', 'version-directive-without-a-document', args=['%YAML 1.1\n'], raises='yaml.parser.ParserError',
              message='expected \'<document start>\', but found \'<stream end>\'\n  in "<unicode string>", line 2, column 1:\n    \n    ^',
              guard=(PURE_LOAD, 1))
CASES.refusal('safe_load_current', 'repeated-version-directive', args=['%YAML 1.1\n%YAML 1.1\n---\na: 1'], raises='yaml.parser.ParserError',
              message='found duplicate YAML directive\n  in "<unicode string>", line 2, column 1:\n    %YAML 1.1\n    ^',
              guard=(PURE_LOAD, 1))
CASES.refusal('safe_load_current', 'version-directive-text-after-a-document', args=['a: 1\n%YAML 1.1\n---\nb: 2'], raises='yaml.composer.ComposerError',
              message='expected a single document in the stream\n  in "<unicode string>", line 1, column 1:\n    a: 1\n    ^\nbut found another document\n  in "<unicode string>", line 2, column 1:\n    %YAML 1.1\n    ^',
              guard=(PURE_LOAD, 1))
# Refused by LibYAML too: the error is the pure-Python parser's, one for each kind of error.
CASES.refusal('safe_load_current', 'reader-error-control-character', args=['a: \x01'], raises='yaml.reader.ReaderError',
              message='unacceptable character #x0001: special characters are not allowed\n  in "<unicode string>", position 3',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'reader-error-invalid-byte', args=[b'a: \xff'], raises='yaml.reader.ReaderError',
              message='unacceptable character #x00ff: invalid start byte\n  in "<byte string>", position 3',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'reader-error-delete-character', args=['a: \x7f'], raises='yaml.reader.ReaderError',
              message='unacceptable character #x007f: special characters are not allowed\n  in "<unicode string>", position 3',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'scanner-error-mapping-value', args=['a: b: c'], raises='yaml.scanner.ScannerError',
              message='mapping values are not allowed here\n  in "<unicode string>", line 1, column 5:\n    a: b: c\n        ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'scanner-error-unknown-escape', args=['a: "\\q"'], raises='yaml.scanner.ScannerError',
              message='while scanning a double-quoted scalar\n  in "<unicode string>", line 1, column 4:\n    a: "\\q"\n       ^\nfound unknown escape character \'q\'\n  in "<unicode string>", line 1, column 6:\n    a: "\\q"\n         ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'scanner-error-bad-hex-escape', args=['a: "\\xZZ"'], raises='yaml.scanner.ScannerError',
              message='while scanning a double-quoted scalar\n  in "<unicode string>", line 1, column 4:\n    a: "\\xZZ"\n       ^\nexpected escape sequence of 2 hexadecimal numbers, but found \'Z\'\n  in "<unicode string>", line 1, column 7:\n    a: "\\xZZ"\n          ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'scanner-error-unterminated-quote', args=["a: 'x"], raises='yaml.scanner.ScannerError',
              message='while scanning a quoted scalar\n  in "<unicode string>", line 1, column 4:\n    a: \'x\n       ^\nfound unexpected end of stream\n  in "<unicode string>", line 1, column 6:\n    a: \'x\n         ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'scanner-error-unterminated-double-quote', args=['a: "x'], raises='yaml.scanner.ScannerError',
              message='while scanning a quoted scalar\n  in "<unicode string>", line 1, column 4:\n    a: "x\n       ^\nfound unexpected end of stream\n  in "<unicode string>", line 1, column 6:\n    a: "x\n         ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'scanner-error-sequence-after-colon', args=['a: - b'], raises='yaml.scanner.ScannerError',
              message='sequence entries are not allowed here\n  in "<unicode string>", line 1, column 4:\n    a: - b\n       ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'scanner-error-character-at', args=['a: @x'], raises='yaml.scanner.ScannerError',
              message='while scanning for the next token\nfound character \'@\' that cannot start any token\n  in "<unicode string>", line 1, column 4:\n    a: @x\n       ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'parser-error-open-flow-sequence', args=['a: [1'], raises='yaml.parser.ParserError',
              message='while parsing a flow sequence\n  in "<unicode string>", line 1, column 4:\n    a: [1\n       ^\nexpected \',\' or \']\', but got \'<stream end>\'\n  in "<unicode string>", line 1, column 6:\n    a: [1\n         ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'parser-error-open-flow-mapping', args=['{a: 1'], raises='yaml.parser.ParserError',
              message='while parsing a flow mapping\n  in "<unicode string>", line 1, column 1:\n    {a: 1\n    ^\nexpected \',\' or \'}\', but got \'<stream end>\'\n  in "<unicode string>", line 1, column 6:\n    {a: 1\n         ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'parser-error-stray-bracket', args=['a: ]'], raises='yaml.parser.ParserError',
              message='while parsing a block node\nexpected the node content, but found \']\'\n  in "<unicode string>", line 1, column 4:\n    a: ]\n       ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'parser-error-block-mapping', args=['a:\n  - b\n -c'], raises='yaml.parser.ParserError',
              message='while parsing a block mapping\n  in "<unicode string>", line 1, column 1:\n    a:\n    ^\nexpected <block end>, but found \'<scalar>\'\n  in "<unicode string>", line 3, column 2:\n     -c\n     ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'parser-error-document-end-only', args=['...'], raises='yaml.parser.ParserError',
              message='while parsing a block node\nexpected the node content, but found \'<document end>\'\n  in "<unicode string>", line 1, column 1:\n    ...\n    ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'parser-error-undefined-tag-handle', args=['a: !e!foo x'], raises='yaml.parser.ParserError',
              message='while parsing a node\nfound undefined tag handle \'!e!\'\n  in "<unicode string>", line 1, column 4:\n    a: !e!foo x\n       ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'composer-error-undefined-alias', args=['a: *u'], raises='yaml.composer.ComposerError',
              message='found undefined alias \'u\'\n  in "<unicode string>", line 1, column 4:\n    a: *u\n       ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'composer-error-two-documents', args=['a: 1\n---\nb: 2'], raises='yaml.composer.ComposerError',
              message='expected a single document in the stream\n  in "<unicode string>", line 1, column 1:\n    a: 1\n    ^\nbut found another document\n  in "<unicode string>", line 2, column 1:\n    ---\n    ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'composer-error-two-empty-documents', args=['---\n---\n'], raises='yaml.composer.ComposerError',
              message='expected a single document in the stream\nbut found another document\n  in "<unicode string>", line 2, column 1:\n    ---\n    ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'composer-error-duplicate-anchor', args=['&a a: &a b'], raises='yaml.composer.ComposerError',
              message='found duplicate anchor \'a\'; first occurrence\n  in "<unicode string>", line 1, column 1:\n    &a a: &a b\n    ^\nsecond occurrence\n  in "<unicode string>", line 1, column 7:\n    &a a: &a b\n          ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'constructor-error-unknown-tag', args=['a: !unknown 1'], raises='yaml.constructor.ConstructorError',
              message='could not determine a constructor for the tag \'!unknown\'\n  in "<unicode string>", line 1, column 4:\n    a: !unknown 1\n       ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'constructor-error-python-tag', args=['a: !!python/object:os.system x'], raises='yaml.constructor.ConstructorError',
              message='could not determine a constructor for the tag \'tag:yaml.org,2002:python/object:os.system\'\n  in "<unicode string>", line 1, column 4:\n    a: !!python/object:os.system x\n       ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'constructor-error-python-name-tag', args=["a: !!python/name:builtins.len ''"], raises='yaml.constructor.ConstructorError',
              message='could not determine a constructor for the tag \'tag:yaml.org,2002:python/name:builtins.len\'\n  in "<unicode string>", line 1, column 4:\n    a: !!python/name:builtins.len \'\'\n       ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'constructor-error-unhashable-key', args=['{[k]: v}'], raises='yaml.constructor.ConstructorError',
              message='while constructing a mapping\n  in "<unicode string>", line 1, column 1:\n    {[k]: v}\n    ^\nfound unhashable key\n  in "<unicode string>", line 1, column 2:\n    {[k]: v}\n     ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'constructor-error-unhashable-complex-key', args=['? [a]\n: b'], raises='yaml.constructor.ConstructorError',
              message='while constructing a mapping\n  in "<unicode string>", line 1, column 1:\n    ? [a]\n    ^\nfound unhashable key\n  in "<unicode string>", line 1, column 3:\n    ? [a]\n      ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'constructor-error-merge-of-a-scalar', args=['<<: 1'], raises='yaml.constructor.ConstructorError',
              message='while constructing a mapping\n  in "<unicode string>", line 1, column 1:\n    <<: 1\n    ^\nexpected a mapping or list of mappings for merging, but found scalar\n  in "<unicode string>", line 1, column 5:\n    <<: 1\n        ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'constructor-error-merge-in-a-flow-mapping', args=['a: {<<: 1}'], raises='yaml.constructor.ConstructorError',
              message='while constructing a mapping\n  in "<unicode string>", line 1, column 4:\n    a: {<<: 1}\n       ^\nexpected a mapping or list of mappings for merging, but found scalar\n  in "<unicode string>", line 1, column 9:\n    a: {<<: 1}\n            ^',
              guard=(PURE_LOAD, 2))
CASES.refusal('safe_load_current', 'constructor-error-pairs-of-a-sequence', args=['a: !!pairs [[x, 1]]'], raises='yaml.constructor.ConstructorError',
              message='while constructing pairs\n  in "<unicode string>", line 1, column 4:\n    a: !!pairs [[x, 1]]\n       ^\nexpected a mapping of length 1, but found sequence\n  in "<unicode string>", line 1, column 13:\n    a: !!pairs [[x, 1]]\n                ^',
              guard=(PURE_LOAD, 2))
# An error that is not a YAML error leaves the first parser's try block and is not read again.
CASES.refusal('safe_load_current', 'int-tag-with-text', args=['a: !!int abc'], raises='builtins.ValueError',
              message="invalid literal for int() with base 10: 'abc'",
              guard=ACCELERATED_THEN_PORTABLE)
CASES.refusal('safe_load_current', 'float-tag-with-text', args=['a: !!float x'], raises='builtins.ValueError',
              message="could not convert string to float: 'x'",
              guard=ACCELERATED_THEN_PORTABLE)
CASES.refusal('safe_load_current', 'bool-tag-with-unknown-word', args=['a: !!bool maybe'], raises='builtins.KeyError',
              message="'maybe'",
              guard=ACCELERATED_THEN_PORTABLE)
CASES.refusal('safe_load_current', 'timestamp-tag-with-text', args=['a: !!timestamp zz'], raises='builtins.AttributeError',
              message="'NoneType' object has no attribute 'groupdict'",
              guard=ACCELERATED_THEN_PORTABLE)
CASES.refusal('safe_load_current', 'int-tag-with-nothing', args=["a: !!int ''"], raises='builtins.IndexError',
              message='string index out of range',
              guard=ACCELERATED_THEN_PORTABLE)
CASES.refusal('safe_load_current', 'date-with-month-thirteen', args=['a: 2026-13-45'], raises='builtins.ValueError',
              message='month must be in 1..12, not 13',
              guard=ACCELERATED_THEN_PORTABLE)
CASES.refusal('safe_load_current', 'accelerated-surrogate-is-not-encodable', args=['a: \ud800'], raises='builtins.UnicodeEncodeError',
              message="'utf-8' codec can't encode character '\\ud800' in position 3: surrogates not allowed",
              guard=ACCELERATED_THEN_PORTABLE)
# The marker test comes first: a value that cannot be searched is refused before any parser runs.
CASES.refusal('safe_load_current', 'none-is-not-searchable', args=[None], raises='builtins.TypeError',
              message="argument of type 'NoneType' is not a container or iterable",
              guard=(MARKER_TEST, 1))
CASES.refusal('safe_load_current', 'int-is-not-searchable', args=[5], raises='builtins.TypeError',
              message="argument of type 'int' is not a container or iterable",
              guard=(MARKER_TEST, 1))
CASES.refusal('safe_load_current', 'bytearray-is-searched-for-text-markers', args=[bytearray(b'a: 1')], raises='builtins.TypeError',
              message="a bytes-like object is required, not 'str'",
              guard=(MARKER_TEST, 1))
CASES.refusal('safe_load_current', 'bytearray-with-a-tab', args=[bytearray(b'a:\t1')], raises='builtins.TypeError',
              message="a bytes-like object is required, not 'str'",
              guard=(MARKER_TEST, 1))

# ----------------------------------------------------------------------------- _failure_text
# No public name of this stem calls the two private functions below; its sibling scripts do.
CASES.constant("_FAILURE_TEXT_LIMIT")
CASES.constant("_ALIAS_GROWTH_LIMIT")
CASES.constant("_LOADER_FAILURES")
for slug, error in (("short", ValueError("bad value")), ("empty", ValueError()), ("two-arguments", ValueError("a", 1)),
                    ("key-error-is-quoted", KeyError("maybe")), ("line-ends-and-tab", ValueError("a\nb\r\nc\rd\te")),
                    ("non-ascii", ValueError("é日本語 😀")), ("lone-surrogate", ValueError("\ud800")),
                    ("one-below-the-limit", ValueError("x" * 499)), ("at-the-limit", ValueError("é" + "x" * 499)),
                    ("one-past-the-limit", ValueError("x" * 500 + "y")), ("far-past-the-limit", ValueError("xy" * 1_000))):
    CASES.value("_failure_text", slug, args=[error])

# ----------------------------------------------------------------------------- _safe_load_bounded
BOUNDED = "_safe_load_bounded"
NODE = "loader.get_single_node()"
CONSTRUCT = "loader.construct_document(node)"
GROWTH = "spent > limit"
MERGE_IN_CYCLE = 'any(node.tag == "tag:yaml.org,2002:merge" for node in _reachable([root]))'
GROWN = "aliases add more than {} values and characters"


def merged(count, key="k" * 96):
    """One small mapping merged ``count`` times: written out, each alias adds ``len(key) + 4``, and the value stays small."""
    return "a: &a {" + key + ": 1}\nb: {<<: [" + ", ".join(["*a"] * count) + "]}\n"


def padded(text, length):
    """``text`` made ``length`` characters long by a comment, which adds no values."""
    return text + "#" + "." * (length - len(text) - 2) + "\n"


def cyclic(count, more=0):
    """A list that contains itself ``count + 1`` times, and an alias that adds ``more``. The key is repeated, so the value drops the list."""
    text = "a: &x [*x" + ", [*x]" * count + "]\na: 1\n"
    return text + "s: &s '" + "s" * (more - 1) + "'\nt: *s\n" if more else text


for slug, text in (
        ("empty-text", ""), ("comment-only", "# only a comment\n"), ("document-marker-only", "---\n"), ("mapping", "a: 1"),
        ("mixed-types", "a: 007\nb: 2026-08-09\nc: yes\nd: !!binary aGk=\ne: .inf"), ("line-ends", "a: 1\r\nb: 2\rc: 3"),
        ("non-ascii", "a: é😀"), ("duplicate-key-last-wins", "a: 1\na: 2"), ("asterisk-that-is-not-an-alias", "a: 'x * y'"),
        ("anchor-and-alias", "a: &x [1, {b: 2}]\nb: *x"), ("alias-of-a-scalar", "a: &x text\nb: [*x, *x]"),
        ("alias-as-a-key", "a: &x k\n*x : 1"), ("aliases-of-aliases", "a: &a [1]\nb: &b [*a, *a]\nc: [*b, *b]"),
        ("merge-key", "a: &a {p: 1}\nb:\n  <<: *a\n  q: 2"), ("merge-key-list", "a: &a {p: 1}\nb: {<<: [*a, *a, {p: 2}]}"),
        ("alias-of-an-empty-list", "a: &a []\nb: *a"),
        # A tab or a version directive sends the text to the pure-Python loader.
        ("tab-inside-a-quoted-scalar", 'a: "x\ty"'), ("tab-in-a-comment-and-an-alias", "# \t\na: &x [1]\nb: *x"),
        ("version-directive", "%YAML 1.1\n---\na: &x [1]\nb: *x"),
        ("pure-loader-accepts-what-libyaml-refuses", "---\n\ufeff]"),
        # What aliases may add: 100,000 values and characters, or ten times the text where that is more.
        ("aliases-at-the-limit", merged(1_000)), ("aliases-at-ten-times-the-text", padded(merged(1_010), 10_100)),
        # A list that contains itself, dropped from the value by the second key of its name.
        ("list-inside-itself", cyclic(0)), ("mapping-inside-itself", "a: &x {b: *x}\na: 1\n"),
        ("list-inside-itself-below-the-limit", cyclic(20)), ("list-inside-itself-at-the-limit", cyclic(222, more=319)),
        # Printing starts from each list or mapping that has parts, not from a scalar or an empty list.
        ("list-inside-itself-with-a-scalar-at-the-limit", "a: &x [*x, y, []" + ", [*x]" * 221 + "]\na: 1\ns: &s '" + "s" * 543 + "'\nt: *s\n")):
    CASES.value(BOUNDED, slug, args=[text])
CASES.value(BOUNDED, "accelerated-byte-order-mark-in-a-block-scalar", args=["|\n\ufeff"])
CASES.value(BOUNDED, "keyword-argument", kwargs={"text": "a: 1"})
for slug, text, limit in (
        ("aliases-one-past-the-limit", merged(1_000) + "c: &c ''\nd: *c\n", 100_000),
        ("aliases-past-ten-times-a-text-one-character-shorter", padded(merged(1_010) + "# é\n", 10_099), 100_990),
        ("aliases-past-the-limit-in-the-pure-loader", "# \t\n" + merged(1_001), 100_000),
        ("alias-of-a-long-scalar", "a: &x " + "x" * 5_000 + "\nb: [" + ", ".join(["*x"] * 20) + "]\n", 100_000),
        ("nested-aliases", "a: &a [x, x, x, x, x, x, x, x, x, x]\n" + "".join(
            f"{name}: &{name} [" + ", ".join([f"*{before}"] * 10) + "]\n" for before, name in zip("abcd", "bcde", strict=True)), 100_000),
        ("nested-merge-keys", "a: &a {x: 1}\n" + "".join(
            f"{name}: &{name} {{<<: [" + ", ".join([f"*{before}"] * 10) + "]}\n" for before, name in zip("abcde", "bcdef", strict=True)), 100_000),
        ("list-inside-itself-past-the-limit", cyclic(222, more=320), 100_000),
        ("list-inside-itself-printed-past-the-limit", cyclic(223), 100_000),
        ("two-lists-inside-themselves-past-the-limit-together", "".join(f"{name}: &{name} [*{name}" + f", [*{name}]" * 157 + f"]\n{name}: 1\n" for name in "ab"), 100_000)):
    CASES.refusal(BOUNDED, slug, args=[text], raises="stem._AliasGrowthError", message=GROWN.format(limit), guard=GROWTH)
for slug, text in (("merge-of-the-mapping-itself", "a: &x {<<: *x}\na: 1\n"),
                   ("merge-beside-a-list-inside-itself", "a: &x [*x]\na: 1\nb: {<<: {c: 1}}\n")):
    CASES.refusal(BOUNDED, slug, args=[text], raises="stem._AliasGrowthError",
                  message="merge keys in a document where a node contains itself", guard=MERGE_IN_CYCLE)
CASES.refusal(BOUNDED, "scanner-error-mapping-value", args=["a: b: c"], raises="yaml.scanner.ScannerError",
              message='mapping values are not allowed here\n  in "<unicode string>", line 1, column 5:\n    a: b: c\n        ^', guard=NODE)
CASES.refusal(BOUNDED, "tab-after-colon", args=["a:\t1"], raises="yaml.scanner.ScannerError",
              message="while scanning for the next token\nfound character '\\t' that cannot start any token\n"
                      '  in "<unicode string>", line 1, column 3:\n    a:\t1\n      ^', guard=NODE)
# LibYAML reads this text as an empty string; the version directive's text, even in a comment, keeps it away.
CASES.refusal(BOUNDED, "version-directive-text-in-a-comment", args=["# %YAML\n--- |\n\n\ufeff"], raises="yaml.parser.ParserError",
              message="expected '<document start>', but found '<scalar>'\n  in \"<unicode string>\", line 4, column 1:\n    \ufeff\n    ^", guard=NODE)
CASES.refusal(BOUNDED, "composer-error-undefined-alias", args=["a: *u"], raises="yaml.composer.ComposerError",
              message="found undefined alias 'u'\n  in \"<unicode string>\", line 1, column 4:\n    a: *u\n       ^", guard=NODE)
CASES.refusal(BOUNDED, "constructor-error-unknown-tag", args=["a: !unknown 1"], raises="yaml.constructor.ConstructorError",
              message="could not determine a constructor for the tag '!unknown'\n"
                      '  in "<unicode string>", line 1, column 4:\n    a: !unknown 1\n       ^', guard=CONSTRUCT)
CASES.refusal(BOUNDED, "impossible-date", args=["a: 2026-13-45"], raises="builtins.ValueError",
              message="month must be in 1..12, not 13", guard=CONSTRUCT)
CASES.refusal(BOUNDED, "base-60-float-too-large", args=["a: " + "1:" * 200 + "1.5"], raises="builtins.OverflowError",
              message="int too large to convert to float", guard=CONSTRUCT)
CASES.refusal(BOUNDED, "none-is-not-searchable", args=[None], raises="builtins.TypeError",
              message="argument of type 'NoneType' is not a container or iterable", guard='"\\t" in text')
for name in ("_repeated_keys", "_key_path"):
    CASES.unreached(f"def {name}(", "unreachable: no public name of the stem asks for repeated keys, only the checks of records do")
CASES.unreached('raise AssertionError("the portable parser returns or raises")',
                "unreachable: the last loader tried is the pure-Python one, which returns a value or raises")

# ----------------------------------------------------------------------------- compose_current
# A stream with no document composes to nothing; any other stream composes to a node, which has no encoding.
CASES.value('compose_current', 'empty-text', args=[''])
CASES.value('compose_current', 'empty-bytes', args=[b''])
CASES.value('compose_current', 'comment-only', args=['# only a comment\n'])
CASES.value('compose_current', 'blank-line', args=['\n'])
CASES.value('compose_current', 'tab-inside-a-comment', args=['# \t'])
CASES.value('compose_current', 'tab-inside-a-comment-as-bytes', args=[b'# \t'])
CASES.value('compose_current', 'version-directive-text-inside-a-comment', args=['# %YAML'])
CASES.value('compose_current', 'version-directive-text-inside-a-comment-as-bytes', args=[b'# %YAML'])
# Nodes LibYAML composes: its marks, and the style "" for a plain scalar.
CASES.value('compose_current', 'accelerated-plain-scalar', args=['x'])
CASES.value('compose_current', 'accelerated-single-quoted-scalar', args=["'x'"])
CASES.value('compose_current', 'accelerated-double-quoted-scalar', args=['"x"'])
CASES.value('compose_current', 'accelerated-literal-scalar', args=['|\n x\n y\n'])
CASES.value('compose_current', 'accelerated-folded-scalar', args=['>-\n x\n y\n'])
CASES.value('compose_current', 'accelerated-empty-document', args=['---\n'])
CASES.value('compose_current', 'accelerated-block-sequence', args=['- 1\n- 2'])
CASES.value('compose_current', 'accelerated-flow-sequence', args=['[1, 2]'])
CASES.value('compose_current', 'accelerated-empty-flow-sequence', args=['[]'])
CASES.value('compose_current', 'accelerated-block-mapping', args=['a: 1\nb: 2'])
CASES.value('compose_current', 'accelerated-flow-mapping', args=['{a: 1}'])
CASES.value('compose_current', 'accelerated-empty-flow-mapping', args=['{}'])
CASES.value('compose_current', 'accelerated-nested-collections', args=['a:\n  - b: [1, {c: d}]\n  - e'])
CASES.value('compose_current', 'accelerated-explicit-tags', args=['a: !!str 1\nb: !!binary aGk=\nc: !local x'])
CASES.value('compose_current', 'accelerated-alias-reached-twice', args=['a: &x [1]\nb: *x'])
CASES.value('compose_current', 'accelerated-anchored-scalar', args=['- &x y\n- *x'])
CASES.value('compose_current', 'accelerated-merge-key', args=['a: 1\n<<: {b: 2}'])
CASES.value('compose_current', 'accelerated-complex-key', args=['? [a]\n: b'])
CASES.value('compose_current', 'accelerated-document-markers', args=['---\na: 1\n...\n'])
CASES.value('compose_current', 'accelerated-comment-and-blank-lines', args=['# c\n\na: 1 # d\n'])
CASES.value('compose_current', 'accelerated-text-as-bytes', args=[b'a: 1'])
CASES.value('compose_current', 'accelerated-non-ascii', args=['a: é😀'])
CASES.value('compose_current', 'accelerated-line-ends', args=['a: 1\r\nb: 2\rc: 3'])
CASES.value('compose_current', 'accelerated-utf-16-bytes', args=[b'\xff\xfea\x00:\x001\x00'])
CASES.value('compose_current', 'accelerated-byte-order-mark-after-document-end', args=['a: 1\n...\n\ufeff'])
# Nodes the pure-Python parser composes: a tab or a version directive routes there, or LibYAML refused the text first. Plain scalars have the style None.
CASES.value('compose_current', 'plain-scalar-with-a-tab-in-a-comment', args=['x # \t'])
CASES.value('compose_current', 'tab-inside-a-quoted-scalar', args=['a: "x\ty"'])
CASES.value('compose_current', 'tab-inside-a-quoted-scalar-as-bytes', args=[b'a: "x\ty"'])
CASES.value('compose_current', 'tab-in-a-comment-after-a-sequence', args=['- 1\n- 2 # \t'])
CASES.value('compose_current', 'tab-in-a-single-quoted-scalar', args=["'x\ty'"])
CASES.value('compose_current', 'tab-in-a-literal-scalar-text', args=['a: |\n x\ty\n'])
CASES.value('compose_current', 'version-directive-one-one', args=['%YAML 1.1\n---\na: 1'])
CASES.value('compose_current', 'version-directive-one-one-as-bytes', args=[b'%YAML 1.1\n---\na: 1'])
CASES.value('compose_current', 'version-directive-above-what-libyaml-reads', args=['%YAML 1.3\n---\na: 1'])
CASES.value('compose_current', 'version-directive-one-zero', args=['%YAML 1.0\n---\n!!str x'])
CASES.value('compose_current', 'version-directive-text-inside-a-scalar', args=["a: '%YAML'"])
CASES.value('compose_current', 'version-directive-and-a-sequence', args=['%YAML 1.1\n---\n- &x a\n- *x'])
CASES.value('compose_current', 'version-directive-and-an-empty-document', args=['%YAML 1.1\n---\n'])
CASES.value('compose_current', 'pure-loader-reads-what-libyaml-refuses', args=['---\n\ufeff]'])
CASES.refusal('compose_current', 'tab-after-colon', args=['a:\t1'], raises='yaml.scanner.ScannerError',
              message='while scanning for the next token\nfound character \'\\t\' that cannot start any token\n  in "<unicode string>", line 1, column 3:\n    a:\t1\n      ^',
              guard=(PURE_COMPOSE, 1))
CASES.refusal('compose_current', 'tab-at-line-end', args=['a: 1\t'], raises='yaml.scanner.ScannerError',
              message='while scanning for the next token\nfound character \'\\t\' that cannot start any token\n  in "<unicode string>", line 1, column 5:\n    a: 1\t\n        ^',
              guard=(PURE_COMPOSE, 1))
CASES.refusal('compose_current', 'tab-at-line-start', args=['\ta: 1'], raises='yaml.scanner.ScannerError',
              message='while scanning for the next token\nfound character \'\\t\' that cannot start any token\n  in "<unicode string>", line 1, column 1:\n    \ta: 1\n    ^',
              guard=(PURE_COMPOSE, 1))
CASES.refusal('compose_current', 'tab-in-a-flow-sequence', args=['[\t1]'], raises='yaml.scanner.ScannerError',
              message='while scanning for the next token\nfound character \'\\t\' that cannot start any token\n  in "<unicode string>", line 1, column 2:\n    [\t1]\n     ^',
              guard=(PURE_COMPOSE, 1))
CASES.refusal('compose_current', 'tab-after-dash', args=['- \t1'], raises='yaml.scanner.ScannerError',
              message='while scanning for the next token\nfound character \'\\t\' that cannot start any token\n  in "<unicode string>", line 1, column 3:\n    - \t1\n      ^',
              guard=(PURE_COMPOSE, 1))
CASES.refusal('compose_current', 'tab-in-a-block-scalar-indent', args=['a: |\n\tx'], raises='yaml.scanner.ScannerError',
              message='while scanning for the next token\nfound character \'\\t\' that cannot start any token\n  in "<unicode string>", line 2, column 1:\n    \tx\n    ^',
              guard=(PURE_COMPOSE, 1))
CASES.refusal('compose_current', 'tab-after-colon-in-bytes', args=[b'a:\t1'], raises='yaml.scanner.ScannerError',
              message='while scanning for the next token\nfound character \'\\t\' that cannot start any token\n  in "<byte string>", line 1, column 3:\n    a:\t1\n      ^',
              guard=(PURE_COMPOSE, 1))
CASES.refusal('compose_current', 'tab-at-line-start-in-bytes', args=[b'\ta: 1'], raises='yaml.scanner.ScannerError',
              message='while scanning for the next token\nfound character \'\\t\' that cannot start any token\n  in "<byte string>", line 1, column 1:\n    \ta: 1\n    ^',
              guard=(PURE_COMPOSE, 1))
CASES.refusal('compose_current', 'tab-and-version-directive-two-together', args=['%YAML 2.0\n---\na:\t1'], raises='yaml.parser.ParserError',
              message='found incompatible YAML document (version 1.* is required)\n  in "<unicode string>", line 1, column 1:\n    %YAML 2.0\n    ^',
              guard=(PURE_COMPOSE, 1))
CASES.refusal('compose_current', 'version-directive-two', args=['%YAML 2.0\n---\na: 1'], raises='yaml.parser.ParserError',
              message='found incompatible YAML document (version 1.* is required)\n  in "<unicode string>", line 1, column 1:\n    %YAML 2.0\n    ^',
              guard=(PURE_COMPOSE, 1))
CASES.refusal('compose_current', 'version-directive-two-as-bytes', args=[b'%YAML 2.0\n---\na: 1'], raises='yaml.parser.ParserError',
              message='found incompatible YAML document (version 1.* is required)\n  in "<byte string>", line 1, column 1:\n    %YAML 2.0\n    ^',
              guard=(PURE_COMPOSE, 1))
CASES.refusal('compose_current', 'version-directive-without-a-document', args=['%YAML 1.1\n'], raises='yaml.parser.ParserError',
              message='expected \'<document start>\', but found \'<stream end>\'\n  in "<unicode string>", line 2, column 1:\n    \n    ^',
              guard=(PURE_COMPOSE, 1))
CASES.refusal('compose_current', 'repeated-version-directive', args=['%YAML 1.1\n%YAML 1.1\n---\na: 1'], raises='yaml.parser.ParserError',
              message='found duplicate YAML directive\n  in "<unicode string>", line 2, column 1:\n    %YAML 1.1\n    ^',
              guard=(PURE_COMPOSE, 1))
CASES.refusal('compose_current', 'reader-error-control-character', args=['a: \x01'], raises='yaml.reader.ReaderError',
              message='unacceptable character #x0001: special characters are not allowed\n  in "<unicode string>", position 3',
              guard=(PURE_COMPOSE, 2))
CASES.refusal('compose_current', 'reader-error-invalid-byte', args=[b'a: \xff'], raises='yaml.reader.ReaderError',
              message='unacceptable character #x00ff: invalid start byte\n  in "<byte string>", position 3',
              guard=(PURE_COMPOSE, 2))
CASES.refusal('compose_current', 'scanner-error-mapping-value', args=['a: b: c'], raises='yaml.scanner.ScannerError',
              message='mapping values are not allowed here\n  in "<unicode string>", line 1, column 5:\n    a: b: c\n        ^',
              guard=(PURE_COMPOSE, 2))
CASES.refusal('compose_current', 'scanner-error-unknown-escape', args=['a: "\\q"'], raises='yaml.scanner.ScannerError',
              message='while scanning a double-quoted scalar\n  in "<unicode string>", line 1, column 4:\n    a: "\\q"\n       ^\nfound unknown escape character \'q\'\n  in "<unicode string>", line 1, column 6:\n    a: "\\q"\n         ^',
              guard=(PURE_COMPOSE, 2))
CASES.refusal('compose_current', 'parser-error-open-flow-sequence', args=['a: [1'], raises='yaml.parser.ParserError',
              message='while parsing a flow sequence\n  in "<unicode string>", line 1, column 4:\n    a: [1\n       ^\nexpected \',\' or \']\', but got \'<stream end>\'\n  in "<unicode string>", line 1, column 6:\n    a: [1\n         ^',
              guard=(PURE_COMPOSE, 2))
CASES.refusal('compose_current', 'parser-error-open-flow-mapping', args=['{a: 1'], raises='yaml.parser.ParserError',
              message='while parsing a flow mapping\n  in "<unicode string>", line 1, column 1:\n    {a: 1\n    ^\nexpected \',\' or \'}\', but got \'<stream end>\'\n  in "<unicode string>", line 1, column 6:\n    {a: 1\n         ^',
              guard=(PURE_COMPOSE, 2))
CASES.refusal('compose_current', 'parser-error-stray-bracket', args=['a: ]'], raises='yaml.parser.ParserError',
              message='while parsing a block node\nexpected the node content, but found \']\'\n  in "<unicode string>", line 1, column 4:\n    a: ]\n       ^',
              guard=(PURE_COMPOSE, 2))
CASES.refusal('compose_current', 'parser-error-document-end-only', args=['...'], raises='yaml.parser.ParserError',
              message='while parsing a block node\nexpected the node content, but found \'<document end>\'\n  in "<unicode string>", line 1, column 1:\n    ...\n    ^',
              guard=(PURE_COMPOSE, 2))
CASES.refusal('compose_current', 'composer-error-undefined-alias', args=['a: *u'], raises='yaml.composer.ComposerError',
              message='found undefined alias \'u\'\n  in "<unicode string>", line 1, column 4:\n    a: *u\n       ^',
              guard=(PURE_COMPOSE, 2))
CASES.refusal('compose_current', 'composer-error-two-documents', args=['a: 1\n---\nb: 2'], raises='yaml.composer.ComposerError',
              message='expected a single document in the stream\n  in "<unicode string>", line 1, column 1:\n    a: 1\n    ^\nbut found another document\n  in "<unicode string>", line 2, column 1:\n    ---\n    ^',
              guard=(PURE_COMPOSE, 2))
CASES.refusal('compose_current', 'composer-error-duplicate-anchor', args=['&a a: &a b'], raises='yaml.composer.ComposerError',
              message='found duplicate anchor \'a\'; first occurrence\n  in "<unicode string>", line 1, column 1:\n    &a a: &a b\n    ^\nsecond occurrence\n  in "<unicode string>", line 1, column 7:\n    &a a: &a b\n          ^',
              guard=(PURE_COMPOSE, 2))
CASES.refusal('compose_current', 'accelerated-surrogate-is-not-encodable', args=['a: \ud800'], raises='builtins.UnicodeEncodeError',
              message="'utf-8' codec can't encode character '\\ud800' in position 3: surrogates not allowed",
              guard=COMPOSE)
CASES.refusal('compose_current', 'none-is-not-searchable', args=[None], raises='builtins.TypeError',
              message="argument of type 'NoneType' is not a container or iterable",
              guard=(MARKER_TEST, 2))
CASES.refusal('compose_current', 'int-is-not-searchable', args=[5], raises='builtins.TypeError',
              message="argument of type 'int' is not a container or iterable",
              guard=(MARKER_TEST, 2))
CASES.refusal('compose_current', 'bytearray-is-searched-for-text-markers', args=[bytearray(b'a: 1')], raises='builtins.TypeError',
              message="a bytes-like object is required, not 'str'",
              guard=(MARKER_TEST, 2))

# ----------------------------------------------------------------------------- split_frontmatter_block
CASES.value('split_frontmatter_block', 'no-delimiter', args=['a: 1'])
CASES.value('split_frontmatter_block', 'empty-text', args=[''])
CASES.value('split_frontmatter_block', 'opening-delimiter-alone', args=['---'])
CASES.value('split_frontmatter_block', 'empty-block', args=['---\n---'])
CASES.value('split_frontmatter_block', 'empty-block-and-body', args=['---\n---\nbody'])
CASES.value('split_frontmatter_block', 'block-and-body', args=['---\na: 1\n---\nbody'])
CASES.value('split_frontmatter_block', 'body-keeps-its-final-newline', args=['---\na: 1\n---\nbody\n'])
CASES.value('split_frontmatter_block', 'closing-delimiter-ends-the-text', args=['---\na: 1\n---'])
CASES.value('split_frontmatter_block', 'closing-delimiter-then-newline', args=['---\na: 1\n---\n'])
CASES.value('split_frontmatter_block', 'body-starts-with-a-blank-line', args=['---\na: 1\n---\n\nbody'])
CASES.value('split_frontmatter_block', 'several-block-lines', args=['---\na: 1\nb: 2\n---\nbody'])
CASES.value('split_frontmatter_block', 'first-closing-delimiter-wins', args=['---\na\n---\nb\n---\nc'])
CASES.value('split_frontmatter_block', 'opening-delimiter-with-spaces', args=['  ---  \na\n---\nb'])
CASES.value('split_frontmatter_block', 'opening-delimiter-with-a-tab', args=['\t---\t\na\n---\nb'])
CASES.value('split_frontmatter_block', 'opening-delimiter-with-a-no-break-space', args=['\xa0---\na\n---\nb'])
CASES.value('split_frontmatter_block', 'opening-delimiter-with-a-next-line-character', args=['\x85---\na\n---\nb'])
CASES.value('split_frontmatter_block', 'opening-delimiter-with-a-line-separator', args=['---\u2028\na\n---\nb'])
CASES.value('split_frontmatter_block', 'opening-delimiter-with-a-byte-order-mark', args=['\ufeff---\na\n---\nb'])
CASES.value('split_frontmatter_block', 'opening-delimiter-with-text-after-it', args=['--- x\na\n---\nb'])
CASES.value('split_frontmatter_block', 'opening-delimiter-with-a-comment', args=['--- #c\na\n---\nb'])
CASES.value('split_frontmatter_block', 'four-dashes-do-not-open', args=['----\na\n---\nb'])
CASES.value('split_frontmatter_block', 'two-dashes-do-not-open', args=['--\na\n---\nb'])
CASES.value('split_frontmatter_block', 'blank-first-line', args=['\n---\na\n---\nb'])
CASES.value('split_frontmatter_block', 'text-before-the-delimiter', args=['x\n---\na\n---\nb'])
CASES.value('split_frontmatter_block', 'closing-delimiter-with-trailing-spaces', args=['---\na\n---  \nb'])
CASES.value('split_frontmatter_block', 'closing-delimiter-with-a-trailing-tab', args=['---\na\n---\t\nb'])
CASES.value('split_frontmatter_block', 'closing-delimiter-with-mixed-trailing-blanks', args=['---\na\n--- \t \nb'])
CASES.value('split_frontmatter_block', 'closing-delimiter-with-leading-space-is-not-one', args=['---\na\n ---\nb'])
CASES.value('split_frontmatter_block', 'closing-delimiter-with-a-leading-tab-is-not-one', args=['---\na\n\t---\nb'])
CASES.value('split_frontmatter_block', 'closing-delimiter-with-trailing-text-is-not-one', args=['---\na\n--- x\nb'])
CASES.value('split_frontmatter_block', 'closing-delimiter-of-four-dashes-is-not-one', args=['---\na\n----\nb'])
CASES.value('split_frontmatter_block', 'closing-delimiter-with-a-no-break-space-is-not-one', args=['---\na\n---\xa0\nb'])
CASES.value('split_frontmatter_block', 'closing-delimiter-with-a-form-feed-is-not-one', args=['---\na\n---\x0c\nb'])
CASES.value('split_frontmatter_block', 'closing-delimiter-with-a-line-separator-is-not-one', args=['---\na\n---\u2028\nb'])
CASES.value('split_frontmatter_block', 'closing-delimiter-with-a-carriage-return-inside-is-a-line-end', args=['---\na\n---\rb'])
CASES.value('split_frontmatter_block', 'no-closing-delimiter', args=['---\na: 1\nb: 2'])
CASES.value('split_frontmatter_block', 'no-closing-delimiter-keeps-the-text', args=['---\na: 1\n'])
CASES.value('split_frontmatter_block', 'opening-only-with-trailing-newline', args=['---\n'])
CASES.value('split_frontmatter_block', 'crlf-line-ends', args=['---\r\na: 1\r\n---\r\nbody\r\n'])
CASES.value('split_frontmatter_block', 'cr-line-ends', args=['---\ra: 1\r---\rbody\r'])
CASES.value('split_frontmatter_block', 'mixed-line-ends', args=['---\r\na\r---\nb\r\nc\r'])
CASES.value('split_frontmatter_block', 'crlf-without-a-closing-delimiter', args=['---\r\na\r\nb'])
CASES.value('split_frontmatter_block', 'crlf-without-an-opening-delimiter', args=['a\r\nb\rc'])
CASES.value('split_frontmatter_block', 'cr-then-lf-then-cr', args=['\r\n\r'])
CASES.value('split_frontmatter_block', 'two-cr-lf-pairs-are-two-line-ends', args=['a\r\n\r\nb'])
CASES.value('split_frontmatter_block', 'line-separators-are-not-line-ends', args=['---\na\u2028b\x0b\x0c\x85c\n---\nd\u2029e'])
CASES.value('split_frontmatter_block', 'non-ascii-text', args=['---\né: 😀\n---\n日本'])
CASES.value('split_frontmatter_block', 'lone-surrogate', args=['---\n\ud800\n---\n\udc00'])
CASES.value('split_frontmatter_block', 'tab-lines-in-the-block', args=['---\n\ta\n\t\n---\n\tb'])
CASES.value('split_frontmatter_block', 'closing-delimiter-on-the-first-line-after-the-opening', args=['---\n---\n---'])
CASES.value('split_frontmatter_block', 'only-blank-lines-in-the-block', args=['---\n\n\n---\nb'])
CASES.value('split_frontmatter_block', 'opening-delimiter-with-both-blanks-and-no-newline-after', args=['  ---\t'])
CASES.refusal('split_frontmatter_block', 'not-text-none', args=[None], raises='builtins.AttributeError',
              message="'NoneType' object has no attribute 'replace'",
              guard='text.replace("\\r\\n", "\\n")')
CASES.refusal('split_frontmatter_block', 'not-text-bytes', args=[b'---\n---'], raises='builtins.TypeError',
              message="a bytes-like object is required, not 'str'",
              guard='text.replace("\\r\\n", "\\n")')
CASES.refusal('split_frontmatter_block', 'not-text-int', args=[5], raises='builtins.AttributeError',
              message="'int' object has no attribute 'replace'",
              guard='text.replace("\\r\\n", "\\n")')
CASES.refusal('split_frontmatter_block', 'not-text-list', args=[['---']], raises='builtins.AttributeError',
              message="'list' object has no attribute 'replace'",
              guard='text.replace("\\r\\n", "\\n")')
CASES.refusal('split_frontmatter_block', 'not-text-bytearray', args=[bytearray(b'---')], raises='builtins.TypeError',
              message="a bytes-like object is required, not 'str'",
              guard='text.replace("\\r\\n", "\\n")')
