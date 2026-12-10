"""Local preference helpers independent of Qt."""

from pathlib import Path

RECENT_LIMIT = 10


def recent_folders(paths: list[str], latest: str | None = None) -> list[str]:
    """Keep existing unique directories, most recent first."""
    result: list[str] = []
    seen: set[Path] = set()
    for value in ([latest] if latest else []) + paths:
        try:
            path = Path(value).expanduser().resolve()
            if not path.is_dir() or path in seen:
                continue
        except (OSError, RuntimeError, ValueError):
            continue
        seen.add(path)
        result.append(str(path))
        if len(result) == RECENT_LIMIT:
            break
    return result


def dropped_folder(paths: list[str]) -> str | None:
    """Accept only a single existing local directory."""
    if len(paths) != 1 or not paths[0]:
        return None
    folders = recent_folders(paths)
    return folders[0] if folders else None
