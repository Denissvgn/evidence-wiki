"""Exact whitespace, Unicode offsets, placement and bounded incomplete context cases."""

import json
import re
import tracemalloc
from pathlib import Path

import pytest

from evidence_wiki import retrieval_excerpts as module

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('body,query', [
    ('Heading\n\nSpacing   is\tmeaningful.\r\nObserved ratio 3.', 'ratio'),
    ('A' * 2000 + '\n否定\nNot supported.', 'Not'),
    ('İstanbul\nStraße\nRatio 3.', 'ratio'),
    ('No matching passage here.', 'missing'),
], ids=['whitespace', 'long-body', 'unicode', 'no-match'])
def test_excerpt_is_exact_body_slice_not_collapsed_snippet(body, query):
    value = module.excerpt(body, query, width=128)
    assert value['text'] == body[value['start_char']:value['end_char']]
    assert len(value['text']) <= 128
    assert value['location_basis'] == 'exact_normalized_body'
    assert value['original_location'] == 'not_inferred'
    assert value['semantic_adequacy'] == 'not_evaluated'


def test_truncated_context_is_explicit_and_negation_is_retained():
    body = 'Start.\n' + 'x' * 3000 + '\nThis does not establish causation.\n' + 'y' * 3000
    value = module.excerpt(body, 'causation', width=128)
    assert 'does not establish causation' in value['text']
    assert value['prefix_omitted'] and value['suffix_omitted']
    assert value['start_line'] >= 2 and value['end_line'] >= value['start_line']


@pytest.mark.parametrize('width', [True, 0, 127, 4097])
def test_excerpt_refuses_unbounded_or_ambiguous_limits(width):
    with pytest.raises(ValueError, match='excerpt_input_bound'):
        module.excerpt('Exact context', 'context', width=width)


def test_excerpt_answers_a_whole_question_beyond_an_introduction():
    introduction = 'What the study was about and how the roof was chosen is described first. ' * 80
    answer = 'After the storm the measured reflectance of the roof fell to 0.61.'
    body = introduction + '\n\n' + answer + '\n\n' + 'Later sections list the instruments. ' * 200
    value = module.excerpt(body, 'What was the measured reflectance of the roof after the storm?', width=1200)
    assert answer in value['text']
    assert value['prefix_omitted'] and value['suffix_omitted']


@pytest.mark.parametrize('query', ['ratio', 'atio'], ids=['whole-word', 'part-of-a-word'])
def test_body_that_fits_is_shown_whole_wherever_it_matches(query):
    body = 'Opening remarks. ' * 60 + 'The ratio was 3.'
    value = module.excerpt(body, query, width=1200)
    assert value['text'] == body
    assert not value['prefix_omitted'] and not value['suffix_omitted']


def test_match_near_the_end_still_uses_the_whole_width():
    body = 'Opening remarks. ' * 200 + 'The ratio was 3.'
    value = module.excerpt(body, 'ratio', width=1200)
    assert value['end_char'] == len(body) and len(value['text']) == 1200


def test_text_that_follows_a_result_is_kept():
    introduction = 'What earlier work reported is repeated in this paragraph. ' * 160
    passage = ('Measured reflectance was 0.74. The instrument had drifted since its last calibration, '
        'so this value is provisional and needs a second reading.')
    body = introduction + passage + ' Later sections list the instruments.' * 200
    assert passage in module.excerpt(body, 'What reflectance was measured?', width=1200)['text']


def test_equal_passages_keep_the_earliest():
    body = ('filler ' * 100 + 'Ratio measured. ') * 3
    value = module.excerpt(body, 'measured ratio', width=128)
    assert value['start_char'] == body.index('Ratio') - 128 // 3


def test_memory_stays_small_when_a_source_repeats_one_word():
    body = 'ratio ' * 50_000
    module.excerpt(body, 'ratio', width=4096)  # loads the script, which takes memory of its own
    tracemalloc.start()
    try:
        module.excerpt(body, 'ratio', width=4096)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 4 * len(body)


def test_text_without_spaces_still_matches_inside_a_word():
    body = '前書き。' * 100 + '都市の熱波は増えている。' + '後書き。' * 100
    assert '熱波' in module.excerpt(body, '熱波', width=128)['text']


def test_full_questions_usually_show_the_passage_that_answers_them():
    """A drafting job sees one excerpt of 4,096 characters per source, so it has to hold the answer.

    A question is skipped once its answer has left the documentation; replace such questions when few remain.
    """
    rows = json.loads((ROOT / 'tests/fixtures/excerpt-placement/questions.json').read_text('utf-8'))['questions']
    usable = shown = 0
    for row in rows:
        path = ROOT / row['document']
        body = path.read_text('utf-8') if path.is_file() else ''
        answer = re.search(r'\s+'.join(map(re.escape, row['answer'].split())), body)
        if answer is None:
            continue
        value = module.excerpt(body, row['question'], width=4096)
        usable += 1
        shown += value['start_char'] <= answer.start() and answer.end() <= value['end_char']
    assert usable >= 40, f'only {usable} answers are still in the documentation'
    assert shown * 2 >= usable, f'{shown} of {usable} answers are in their excerpt'
