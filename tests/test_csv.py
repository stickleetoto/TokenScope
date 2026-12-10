import csv

import pytest

from tokenscope.exporter import export_csv
from tokenscope.models import FileResult, ScanSummary


def test_csv_roundtrip(tmp_path):
    summary = ScanSummary(str(tmp_path), (FileResult('폴더/a,"b".py', 12, 40, 50),))
    path = export_csv(summary, tmp_path / 'report.csv', 'o200k_base')
    assert path.read_bytes().startswith(b'\xef\xbb\xbf')
    with path.open(encoding='utf-8-sig', newline='') as stream:
        assert list(csv.reader(stream)) == [
            ['path', 'tokens', 'characters', 'bytes', 'tokenizer'],
            ['폴더/a,"b".py', '12', '40', '50', 'o200k_base'],
        ]


@pytest.mark.parametrize('name', ['=1+1', '+abc', '-abc', '@abc', '  =abc', '\tname'])
def test_csv_formula_protection(tmp_path, name):
    summary = ScanSummary(str(tmp_path), (FileResult(name, 1, 2, 3),))
    path = export_csv(summary, tmp_path / 'report.csv', '=tokenizer')
    with path.open(encoding='utf-8-sig', newline='') as stream:
        row = list(csv.reader(stream))[1]
    assert row == ["'" + name, '1', '2', '3', "'=tokenizer"]


def test_empty_csv(tmp_path):
    path = export_csv(ScanSummary(str(tmp_path), ()), tmp_path / 'empty.csv', 'test')
    with path.open(encoding='utf-8-sig', newline='') as stream:
        assert list(csv.reader(stream)) == [['path', 'tokens', 'characters', 'bytes', 'tokenizer']]
