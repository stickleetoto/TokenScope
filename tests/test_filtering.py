from tokenscope.filtering import matches_file_path


def test_empty_query_matches_every_path() -> None:
    assert matches_file_path("src/tokenscope/ui.py", "")
    assert matches_file_path("src/tokenscope/ui.py", "   ")


def test_matches_filename_case_insensitively() -> None:
    assert matches_file_path("src/tokenscope/Scanner.py", "scanner")


def test_matches_parent_directory() -> None:
    assert matches_file_path("src/tokenscope/ui.py", "tokenscope")


def test_non_matching_query_is_false() -> None:
    assert not matches_file_path("src/tokenscope/ui.py", "README")


def test_windows_style_search_path() -> None:
    assert matches_file_path("src/tokenscope/ui.py", r"src\tokenscope")
