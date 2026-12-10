"""UI-independent helpers for filtering file results."""

from pathlib import PurePosixPath

from .models import FileResult


def matches_file_path(path: str, query: str) -> bool:
    """Match a case-insensitive substring of a relative file path."""
    normalized_query = query.strip().replace("\\", "/").casefold()
    return not normalized_query or normalized_query in path.casefold()


def file_extension(path: str) -> str:
    """Return the final suffix, or an empty string for extensionless files."""
    return PurePosixPath(path).suffix.casefold()


def available_extensions(files: tuple[FileResult, ...]) -> tuple[str, ...]:
    """Return distinct extensions, with extensionless files listed last."""
    return tuple(sorted({file_extension(item.path) for item in files}, key=lambda ext: (not ext, ext)))


def filter_files(
    files: tuple[FileResult, ...], query: str = "", extension: str | None = None
) -> tuple[FileResult, ...]:
    """Combine path and extension filters; None means all extensions."""
    return tuple(
        item
        for item in files
        if matches_file_path(item.path, query)
        and (extension is None or file_extension(item.path) == extension.casefold())
    )
