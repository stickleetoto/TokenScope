"""Small, UI-independent helpers for filtering file results."""


def matches_file_path(path: str, query: str) -> bool:
    """Return whether query occurs in path, ignoring case and outer spaces.

    An empty or whitespace-only query matches every path. Matching against
    the relative path lets users search by either filename or parent directory.
    """

    normalized_query = query.strip().casefold()
    return not normalized_query or normalized_query in path.casefold()
