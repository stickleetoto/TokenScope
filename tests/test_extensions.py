from tokenscope.filtering import available_extensions, file_extension, filter_files
from tokenscope.models import FileResult


FILES = (
    FileResult("src/main.PY", 12, 45, 45),
    FileResult("src/readme.md", 5, 20, 20),
    FileResult("README.md", 9, 30, 30),
    FileResult("Dockerfile", 3, 10, 10),
    FileResult(".gitignore", 1, 4, 4),
)


def test_extension_normalization() -> None:
    assert file_extension("src/main.PY") == ".py"
    assert file_extension("package.tar.gz") == ".gz"
    assert file_extension(".gitignore") == ""
    assert file_extension("folder.name/Dockerfile") == ""


def test_unique_extensions() -> None:
    assert available_extensions(FILES) == (".md", ".py", "")
    assert available_extensions(()) == ()


def test_combined_filters() -> None:
    assert filter_files(FILES, "SRC", ".MD") == (FILES[1],)
    assert filter_files(FILES, "", ".py") == (FILES[0],)
    assert filter_files(FILES, "missing", ".py") == ()


def test_extensionless_and_all_are_distinct() -> None:
    assert filter_files(FILES, extension="") == FILES[3:]
    assert filter_files(FILES) == FILES
    assert filter_files(()) == ()
