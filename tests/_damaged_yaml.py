"""Ways to damage a YAML mapping file so that PyYAML cannot load it.

The first is a ``yaml.YAMLError``. For the others PyYAML or the text decoder raises
another exception, which a reader that catches only ``yaml.YAMLError`` lets through.
"""

import sys

DAMAGED_YAML_LINES = {
    "syntax error": b"broken: [unclosed\n",
    "impossible date": b"checked_on: 2026-02-31\n",
    "over-long integer": b"count: " + b"1" * ((sys.get_int_max_str_digits() or 4300) + 1) + b"\n",
    "tag on empty text": b"count: !!int ''\n",
    "tag on other text": b"checked: !!bool maybe\n",
    "deep nesting": b"note: " + b"[" * 5000 + b"]" * 5000 + b"\n",
    "not UTF-8": b"note: \xff\xfe\n",
}
