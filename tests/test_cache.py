import json
import os
import sqlite3

from tokenscope import cli, scanner
from tokenscope.cache import TokenCache
from tokenscope.scanner import ProjectScanner


def counter(key='test:v1'):
    calls = []

    def count(text):
        calls.append(text)
        return len(text.split())

    count.cache_key = key
    return count, calls


def test_persistent_reuse_and_edits(tmp_path):
    project = tmp_path / 'project'
    project.mkdir()
    a, b = project / 'a.txt', project / 'b.txt'
    a.write_text('one two')
    b.write_text('three four five')
    db = tmp_path / 'cache.sqlite3'
    count, calls = counter()
    first = ProjectScanner(count, cache_path=db).scan(project)
    assert first.cache_enabled and first.cache_hits == 0 and first.total_tokens == 5
    assert len(calls) == 2
    count, calls = counter()
    second = ProjectScanner(count, cache_path=db).scan(project)
    assert second.cache_hits == 2 and second.total_tokens == 5 and not calls
    stat = a.stat()
    a.write_text('onetwoo')  # same size, fewer tokens
    os.utime(a, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    third = ProjectScanner(count, cache_path=db).scan(project)
    assert third.cache_hits == 1 and third.total_tokens == 4 and calls == ['onetwoo']
    b.unlink()
    fourth = ProjectScanner(count, cache_path=db).scan(project)
    assert fourth.file_count == 1 and fourth.total_tokens == 1 and fourth.cache_hits == 1


def test_tokenizer_identity_and_no_cache(tmp_path):
    path = tmp_path / 'a.txt'
    path.write_text('one two')
    db = tmp_path / 'cache.sqlite3'
    count, _ = counter('a')
    ProjectScanner(count, cache_path=db).scan_file(path)
    other, calls = counter('b')
    result = ProjectScanner(other, cache_path=db).scan_file(path)
    assert result.cache_hits == 0 and len(calls) == 1
    assert ProjectScanner(other, cache_path=db).scan_file(path).cache_hits == 1
    result = ProjectScanner(other, cache_path=db, use_cache=False).scan_file(path)
    assert result.cache_hits == 0 and not result.cache_enabled and len(calls) == 2


def test_unknown_counter_not_cached(tmp_path):
    path = tmp_path / 'a.txt'
    path.write_text('hello')
    db = tmp_path / 'cache.sqlite3'
    result = ProjectScanner(len, cache_path=db).scan_file(path)
    assert not result.cache_enabled and not db.exists()


def test_broken_database_falls_back(tmp_path):
    path = tmp_path / 'a.txt'
    path.write_text('one two')
    db = tmp_path / 'cache.sqlite3'
    db.write_bytes(b'not a database')
    count, calls = counter()
    result = ProjectScanner(count, cache_path=db).scan_file(path)
    assert result.total_tokens == 2 and result.cache_error and not result.cache_enabled
    assert len(calls) == 1 and db.read_bytes() == b'not a database'


def test_duplicate_content_and_no_plaintext_or_paths(tmp_path):
    project = tmp_path / 'project'
    project.mkdir()
    for name in ('a.txt', 'b.txt'):
        (project / name).write_text('unique private sample')
    db = tmp_path / 'cache.sqlite3'
    count, calls = counter()
    result = ProjectScanner(count, cache_path=db).scan(project)
    assert result.total_tokens == 6 and result.cache_hits == 1 and len(calls) == 1
    assert b'unique private sample' not in db.read_bytes()
    assert b'a.txt' not in db.read_bytes()
    with sqlite3.connect(db) as connection:
        assert connection.execute('SELECT count(*) FROM counts').fetchone() == (1,)


def test_bounded_entries(tmp_path, monkeypatch):
    monkeypatch.setattr('tokenscope.cache.MAX_ENTRIES', 2)
    db = tmp_path / 'cache.sqlite3'
    with TokenCache(db, 'key') as cache:
        for i in range(5):
            cache.put(str(i), i)
    with sqlite3.connect(db) as connection:
        assert connection.execute('SELECT digest FROM counts ORDER BY id').fetchall() == [('3',), ('4',)]


def test_cli_cache_stats_and_bypass(tmp_path, monkeypatch, capsys):
    path = tmp_path / 'a.txt'
    path.write_text('one two')
    db = tmp_path / 'cache.sqlite3'
    count, calls = counter()
    monkeypatch.setattr(scanner, 'default_cache_path', lambda: db)
    monkeypatch.setattr(cli, 'create_tiktoken_counter', lambda name: count)
    args = ['scan', str(path), '--json']
    assert cli.run_cli(args) == 0
    assert json.loads(capsys.readouterr().out)['cache']['computed'] == 1
    assert cli.run_cli(args) == 0
    assert json.loads(capsys.readouterr().out)['cache']['hits'] == 1
    assert cli.run_cli([*args, '--no-cache']) == 0
    assert not json.loads(capsys.readouterr().out)['cache']['enabled']
    assert len(calls) == 2


def test_cache_excluded_from_scan(tmp_path):
    (tmp_path / 'a.txt').write_text('one two')
    count, _ = counter()
    db = tmp_path / 'cache.sqlite3'
    result = ProjectScanner(count, cache_path=db).scan(tmp_path)
    assert [f.path for f in result.files] == ['a.txt']
