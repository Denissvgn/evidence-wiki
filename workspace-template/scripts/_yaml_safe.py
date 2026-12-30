#!/usr/bin/env python3
"""Safe YAML construction with optional LibYAML parsing for repeated reads."""

from __future__ import annotations

from typing import Any

import yaml

try:
    from yaml import CSafeLoader as SafeLoader
except ImportError:  # PyYAML also supports installations without LibYAML.
    from yaml import SafeLoader


# What loading YAML text can raise besides a YAMLError: a ValueError (an impossible date or
# timestamp, a decimal integer past the interpreter's digit limit), a RecursionError (deep
# nesting), an OverflowError (a base-60 float too large to hold), and, for an explicit tag the value does not fit, a KeyError, an AttributeError, an
# IndexError or a TypeError. A reader of frontmatter or record text that treats a YAMLError as an
# invalid record catches this tuple instead, and words the error with ``_failure_text``. Names
# start with an underscore so that they are not public names of this stem.
_LOADER_FAILURES = (yaml.YAMLError, ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError,
                    OverflowError)
_FAILURE_TEXT_LIMIT = 500
# How many values and characters of text aliases may add to what the document spells out: this many,
# or ten times the document's length where that is more. Without a limit a few hundred bytes of
# nested aliases or merge keys grow tenfold per line.
_ALIAS_GROWTH_LIMIT = 100_000
# So many repeated keys are named, and so many characters of the names in front of one.
_MOST_REPEATED, _LONGEST_PATH = 20, 120


class _AliasGrowthError(yaml.YAMLError):
    """The document's aliases, written out in full, add more than the limit."""



def _failure_text(error: BaseException) -> str:
    """The loader's own wording for ``error``, cut to a fixed length so a huge value is not echoed back."""
    text = str(error)
    return text if len(text) <= _FAILURE_TEXT_LIMIT else text[:_FAILURE_TEXT_LIMIT] + "..."


def _children(node: yaml.Node) -> list[yaml.Node]:
    if isinstance(node, yaml.MappingNode):
        return [part for pair in node.value for part in pair]
    return node.value if isinstance(node, yaml.SequenceNode) else []


def _reachable(pending: list[yaml.Node]) -> list[yaml.Node]:
    found: dict[int, yaml.Node] = {}
    while pending:
        node = pending.pop()
        if id(node) not in found:
            found[id(node)] = node
            pending.extend(_children(node))
    return list(found.values())


def _written_out(root: yaml.Node, spent: int, limit: int, *, every_value: bool) -> tuple[int, dict[int, yaml.Node]]:
    """``spent`` plus the size of ``root`` written out in full, and the nodes that contain themselves.

    Counts what an alias repeats, or with ``every_value`` everything. An alias inside the node its
    anchor names counts once, as printing such a value does.
    """
    seen: set[int] = set()
    ancestors: set[int] = set()
    cyclic: dict[int, yaml.Node] = {}
    pending: list[tuple[yaml.Node, bool, bool]] = [(root, every_value, False)]
    while pending:
        node, counted, leaving = pending.pop()
        if leaving:
            ancestors.discard(id(node))
            continue
        counted = counted or id(node) in seen
        if counted:
            spent += 1 + (len(node.value) if isinstance(node, yaml.ScalarNode) else 0)
            if spent > limit:
                raise _AliasGrowthError(f"aliases add more than {limit} values and characters")
        seen.add(id(node))
        if id(node) in ancestors:
            cyclic[id(node)] = node
            continue
        children = _children(node)
        if children:
            ancestors.add(id(node))
            pending.append((node, False, True))
            pending.extend((child, counted, False) for child in children)
    return spent, cyclic


def _check_alias_growth(root: yaml.Node, length: int) -> None:
    """Refuse a document that a reader could not print, copy or merge in proportion to its length."""
    limit = max(_ALIAS_GROWTH_LIMIT, 10 * length)
    spent, cyclic = _written_out(root, 0, limit, every_value=False)
    if not cyclic:
        return
    # Merging copies mappings out of their place, so what it adds around a cycle has no simple measure.
    if any(node.tag == "tag:yaml.org,2002:merge" for node in _reachable([root])):
        raise _AliasGrowthError("merge keys in a document where a node contains itself")
    # Printing a value from inside a cycle writes out the nodes around it again.
    for node in _reachable(list(cyclic.values())):
        if _children(node):
            spent, _ = _written_out(node, spent, limit, every_value=True)


def safe_load(stream: str | bytes) -> Any:
    """Parse fresh input using only standard YAML constructors, without caching."""
    return yaml.load(stream, Loader=SafeLoader)


def safe_load_current(stream: str | bytes) -> Any:
    """Parse fresh configuration with the portable reader's acceptance boundary.

    LibYAML differs on literal tabs and YAML version directives. Select the
    portable parser for those inputs and let it classify accelerated refusals.
    No parsed configuration or current eligibility is retained.
    """
    markers = (b"\t", b"%YAML") if isinstance(stream, bytes) else ("\t", "%YAML")
    if any(marker in stream for marker in markers):
        return yaml.load(stream, Loader=yaml.SafeLoader)
    try:
        return safe_load(stream)
    except yaml.YAMLError:
        return yaml.load(stream, Loader=yaml.SafeLoader)


def _safe_load_bounded(text: str) -> Any:
    """``safe_load_current`` for text from a stranger: aliases that grow past the limit are refused.

    Raises ``_AliasGrowthError`` before the value is built. Only for a reader that reports a
    refusal; one that takes unreadable YAML for an empty document would lose what the text says.
    """
    portable = "\t" in text or "%YAML" in text
    for loader_type in (yaml.SafeLoader,) if portable else (SafeLoader, yaml.SafeLoader):
        loader = loader_type(text)
        try:
            node = loader.get_single_node()
            if node is None:
                return None
            if "*" in text:  # every alias is written with one
                _check_alias_growth(node, len(text))
            return loader.construct_document(node)
        except yaml.YAMLError as error:
            if loader_type is yaml.SafeLoader or isinstance(error, _AliasGrowthError):
                raise
        finally:
            loader.dispose()
    raise AssertionError("the portable parser returns or raises")


def compose_current(stream: str | bytes) -> Any:
    """Compose fresh nodes for lossless duplicate-key and alias inspection."""
    markers = (b"\t", b"%YAML") if isinstance(stream, bytes) else ("\t", "%YAML")
    if any(marker in stream for marker in markers):
        return yaml.compose(stream, Loader=yaml.SafeLoader)
    try:
        return yaml.compose(stream, Loader=SafeLoader)
    except yaml.YAMLError:
        return yaml.compose(stream, Loader=yaml.SafeLoader)


def _repeated_keys(text: str) -> list[str]:
    """The first keys that a mapping in some YAML has written more than once, each behind the keys above it: ``host.name``.

    Loading keeps the last value of such a key. ``text`` has to be YAML that loads. Two ways to write one key, as 1 and 0x1,
    are not compared.
    """
    # Each node comes with the key in front of it and what that key came with, so that no path is built before it is needed.
    pending: list[tuple[Any, Any]] = [(compose_current(text), None)]
    met: set[int] = set()  # an alias shows a node again, which repeats no key
    repeated: dict[str, None] = {}
    while pending and len(repeated) < _MOST_REPEATED:
        node, above = pending.pop()
        if id(node) in met:
            continue
        met.add(id(node))
        below: list[tuple[Any, Any]] = []
        if isinstance(node, yaml.SequenceNode):
            below = [(child, above) for child in node.value]
        elif isinstance(node, yaml.MappingNode):
            seen: dict[tuple[str, str], int] = {}
            for key, child in node.value:
                if not isinstance(key, yaml.ScalarNode):
                    continue
                name = key.tag, key.value
                seen[name] = seen.get(name, 0) + 1
                if seen[name] == 2 and key.tag != "tag:yaml.org,2002:merge":
                    repeated.setdefault(_key_path((key.value, above)))
                if not isinstance(child, yaml.ScalarNode):
                    below.append((child, (key.value, above)))
        pending += reversed(below)
    return list(repeated)[:_MOST_REPEATED]


def _key_path(key: Any) -> str:
    """A key behind those above it, with the last characters of a path that is long."""
    names: list[str] = []
    length = 0
    while key is not None and length <= _LONGEST_PATH:
        name, key = key
        names.append(name[-_LONGEST_PATH - 1 :])
        length += len(names[-1]) + 1
    path = ".".join(reversed(names))
    return path if key is None and len(path) <= _LONGEST_PATH else "…" + path[-_LONGEST_PATH:]


def split_frontmatter_block(text: str) -> tuple[str | None, str]:
    """Separate frontmatter at standalone delimiter lines, leaving YAML parsing to the caller."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    if lines[0].strip() != "---":
        return None, text
    closing = next((index for index in range(1, len(lines)) if lines[index].rstrip(" \t") == "---"), None)
    if closing is None:
        return None, text
    return "\n".join(lines[1:closing]), "\n".join(lines[closing + 1:])
