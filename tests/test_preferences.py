from tokenscope.preferences import dropped_folder, recent_folders


def test_recent_deduplicates_and_promotes(tmp_path):
    a = tmp_path / 'a'
    b = tmp_path / 'b'
    a.mkdir()
    b.mkdir()
    assert recent_folders([str(a), str(b), str(a)], str(b)) == [str(b), str(a)]


def test_recent_skips_deleted_and_files(tmp_path):
    file = tmp_path / 'file.txt'
    file.touch()
    assert recent_folders([str(file), str(tmp_path / 'missing')]) == []


def test_recent_limit(tmp_path):
    paths = [tmp_path / str(i) for i in range(12)]
    for path in paths:
        path.mkdir()
    assert recent_folders([str(path) for path in paths]) == [str(path) for path in paths[:10]]


def test_drop_accepts_only_one_directory(tmp_path):
    file = tmp_path / 'file.txt'
    file.touch()
    assert dropped_folder([str(tmp_path)]) == str(tmp_path)
    assert dropped_folder([str(file)]) is None
    assert dropped_folder([str(tmp_path), str(tmp_path)]) is None
    assert dropped_folder(['']) is None
    assert dropped_folder([]) is None
