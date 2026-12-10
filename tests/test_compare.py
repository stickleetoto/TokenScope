import json

import pytest

from tokenscope import cli
from tokenscope.compare import Profile, compare_path
from tokenscope.scanner import ProjectScanner


def profiles():
    def words(text):
        return len(text.split())

    def chars(text):
        return len(text)

    words.cache_key = 'words:v1'
    chars.cache_key = 'chars:v1'
    return (Profile('words', words), Profile('chars', chars))


def test_single_read_and_separate_caches(tmp_path, monkeypatch):
    folder = tmp_path / 'project'
    folder.mkdir()
    (folder / 'a.txt').write_text('one two')
    (folder / 'b.txt').write_text('three')
    (folder / '.env').write_text('ignored')
    (folder / 'binary.bin').write_bytes(b'abc')
    db = tmp_path / 'cache.sqlite3'
    original = ProjectScanner._read_candidate
    reads = []

    def read(self, path):
        reads.append(path.name)
        return original(self, path)

    monkeypatch.setattr(ProjectScanner, '_read_candidate', read)
    first = compare_path(folder, profiles(), cache_path=db)
    assert sorted(reads) == ['a.txt', 'b.txt']
    assert [p['tokens'] for p in first['profiles']] == [3, 12]
    assert first['files'][0]['tokens'] == {'words': 2, 'chars': 7}
    second = compare_path(folder, profiles(), cache_path=db)
    assert [p['cache_hits'] for p in second['profiles']] == [2, 2]
    assert ProjectScanner(profiles()[0].counter, cache_path=db).scan(folder).cache_hits == 2
    (folder / 'a.txt').write_text('onetwo!')
    third = compare_path(folder, profiles(), cache_path=db)
    assert [p['cache_hits'] for p in third['profiles']] == [1, 1]
    assert [p['tokens'] for p in third['profiles']] == [2, 12]


def test_reject_bad_profiles(tmp_path):
    a, b = profiles()
    with pytest.raises(ValueError):
        compare_path(tmp_path, (a,))
    with pytest.raises(ValueError):
        compare_path(tmp_path, (a, a))


def test_excluded_explicit_file(tmp_path):
    path = tmp_path / '.env'
    path.write_text('secret')
    with pytest.raises(ValueError, match='Excluded'):
        compare_path(path, profiles())


def test_failure_does_not_return_mismatched_totals(tmp_path):
    path = tmp_path / 'a.txt'
    path.write_text('hello')

    def fail(text):
        raise RuntimeError('bad tokenizer')

    with pytest.raises(ValueError, match='tokenization failed'):
        compare_path(path, (profiles()[0], Profile('bad', fail)), use_cache=False)


def test_cli_comparison(tmp_path, monkeypatch, capsys):
    path = tmp_path / 'a.txt'
    path.write_text('one two')
    monkeypatch.setattr(cli, 'create_tiktoken_counter', lambda name: len)
    monkeypatch.setattr(cli, 'create_huggingface_counter', lambda path: lambda s: len(s.split()))
    assert cli.run_cli(['compare', str(path), '--json', '--no-cache']) == 0
    payload = json.loads(capsys.readouterr().out)
    assert [p['tokens'] for p in payload['profiles']] == [7, 7, 7]
    assert cli.run_cli(['compare', str(path), '--encoding', 'o200k_base',
                        '--tokenizer-json', 'tokenizer.json', '--json', '--no-cache']) == 0
    assert [p['tokens'] for p in json.loads(capsys.readouterr().out)['profiles']] == [7, 2]
    assert cli.run_cli(['compare', str(path), '--encoding', 'o200k_base']) == 2
