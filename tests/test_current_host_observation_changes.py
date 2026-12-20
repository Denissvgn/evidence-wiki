"""Owned source custody refuses every live or captured change, before and after its read.

Each case builds its own native session, so this module forms a suite group of its own.
"""

import copy
from types import SimpleNamespace

import pytest

from evidence_wiki import execution_session as native
from evidence_wiki.errors import ConfigError, UsageError
from tests.test_current_host_observation import owned_sources as owned_sources


@pytest.mark.parametrize('change', ['source', 'config', 'requirements', 'root', 'journal', 'effect', 'callback',
    'capture', 'observed', 'requirements_object', 'context', 'thread', 'task', 'execution', 'usage'])
@pytest.mark.parametrize('boundary', ['before', 'after'])
def test_owned_source_context_refuses_live_and_captured_changes(owned_sources, monkeypatch, change, boundary):
    from evidence_wiki import _review_dependency_inputs as inputs
    from evidence_wiki import research_execution
    from evidence_wiki.pack_discovery import owner

    case = owned_sources
    session = case.session
    restored = []

    def alter(facts):
        if change in {'source', 'config', 'requirements'}:
            relative = ('research.yml' if change == 'config' else 'docs/research-requirements.json'
                if change == 'requirements' else next(name for name in facts.observed.capture.files
                    if name.startswith('sources/normalized/') and name.endswith('.md')))
            path = session.root / relative
            raw = path.read_bytes()
            restored.append(lambda: path.write_bytes(raw))
            path.write_bytes(raw + b'\n ')
        elif change == 'root':
            original = session._root
            session._root = session.root.parent
            restored.append(lambda: setattr(session, '_root', original))
        elif change == 'journal':
            original = session.execution.records
            monkeypatch.setattr(session.execution, 'records', lambda _session: [*original(_session), {'changed': True}])
        elif change == 'effect':
            native.invalidate_current_facts()
        elif change == 'callback':
            assert research_execution.bounded_host_call(lambda: None, (), 1) == (None, None)
        elif change == 'capture':
            facts.observed.capture = SimpleNamespace(files=dict(facts.observed.capture.files))
        elif change == 'observed':
            facts.observed = copy.copy(facts.observed)
        elif change == 'requirements_object':
            facts.observed.requirements['decisions']['changed'] = True
        elif change == 'context':
            original = session._context
            session._context = copy.copy(original)
            restored.append(lambda: setattr(session, '_context', original))
        elif change == 'thread':
            monkeypatch.setattr(inputs.threading, 'get_ident', lambda: -1)
        elif change == 'task':
            monkeypatch.setattr(inputs, '_task', object)
        elif change == 'execution':
            original = session._execution
            session._execution = copy.copy(original)
            restored.append(lambda: setattr(session, '_execution', original))
        else:
            usage = owner('_evidence_usage')
            def withdrawn(*args):
                raise UsageError('USAGE_CHANGED', 'Controlled usage permission withdrawn.')
            monkeypatch.setattr(usage.UsageView, 'revalidate', withdrawn)

    changes = monkeypatch.context()
    monkeypatch = changes.__enter__()
    try:
        with pytest.raises((UsageError, ConfigError, ValueError)):
            with case.bind(session), native._current_facts(session, operation='current') as facts:
                if boundary == 'before':
                    alter(facts)
                else:
                    original = case.execution_evidence.sources
                    def changed(*args):
                        result = original(*args)
                        alter(facts)
                        return result
                    monkeypatch.setattr(case.execution_evidence, 'sources', changed)
                native._host_sources(session)
        assert facts.invalidated
    finally:
        changes.__exit__(None, None, None)
        for restore in reversed(restored):
            restore()
