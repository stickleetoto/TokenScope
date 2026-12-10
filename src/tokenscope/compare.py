"""Compare tokenizers against the same bytes for each eligible file."""
from __future__ import annotations

import hashlib
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path

from .cache import TokenCache
from .scanner import ProjectScanner
from .tokenizers import TokenCounter


@dataclass(frozen=True, slots=True)
class Profile:
    label: str
    counter: TokenCounter


def compare_path(
    path: Path, profiles: tuple[Profile, ...], *, use_cache: bool = True,
    cache_path: Path | None = None,
) -> dict:
    if len(profiles) < 2 or len({p.label for p in profiles}) != len(profiles):
        raise ValueError("At least two uniquely named tokenizer profiles are required")
    candidate = path.expanduser()
    if candidate.is_symlink() or not (candidate.is_file() or candidate.is_dir()):
        raise ValueError(f"Not a regular file or directory: {candidate}")
    target = candidate.resolve()
    single = target.is_file()
    root = target.parent if single else target
    scanners = [ProjectScanner(p.counter, use_cache=use_cache, cache_path=cache_path)
                for p in profiles]
    policy = next((s for s in scanners if s.cache_path), scanners[0])
    files = []
    warnings = []
    skipped = 0
    totals = dict.fromkeys((p.label for p in profiles), 0)
    if single and policy._is_ignored(target):
        raise ValueError(f"Excluded by default scan policy: {target.name}")
    paths = (target,) if single else policy._iter_files(root)
    with ExitStack() as stack:
        caches = [stack.enter_context(TokenCache(s.cache_path, s.cache_key)) for s in scanners]
        for file in paths:
            relative = file.relative_to(root).as_posix()
            try:
                raw = policy._read_candidate(file)
            except OSError as exc:
                skipped += 1
                warnings.append(f"{relative}: {exc}")
                continue
            if raw is None:
                skipped += 1
                continue
            content = policy._decode_text(raw)
            digest = hashlib.sha256(raw).hexdigest() if any(c.enabled for c in caches) else ""
            counts = {}
            for profile, cache in zip(profiles, caches):
                count = cache.get(digest)
                if count is None:
                    try:
                        count = max(0, int(profile.counter(content)))
                    except Exception as exc:
                        raise ValueError(f"{relative}: {profile.label}: tokenization failed") from exc
                    cache.put(digest, count)
                counts[profile.label] = count
                totals[profile.label] += count
            files.append({"path": relative, "bytes": len(raw), "tokens": counts})
    if single and not files:
        raise ValueError(f"File could not be inspected: {target.name}")
    files.sort(key=lambda item: (item["path"].casefold(), item["path"]))
    return {
        "tool": "TokenScope", "schema_version": 1, "kind": "comparison",
        "root": str(root), "file_count": len(files), "skipped_files": skipped,
        "scope_note": "File text only; excludes prompt wrappers and prefiltered paths.",
        "profiles": [
            {"label": p.label, "tokens": totals[p.label], "cache_hits": c.hits,
             "computed": len(files) - c.hits, "cache_error": c.error,
             "cache_enabled": bool(c.path and c.key and not c.error)}
            for p, c in zip(profiles, caches)
        ],
        "files": files, "warnings": warnings,
    }
