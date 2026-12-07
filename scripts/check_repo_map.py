"""Fail when architecture-relevant files change without updating the repo map.

Runs as the `commit-msg` pre-commit hook (staged files + the commit message)
and in CI (diff against BASE_REF + the commit messages in that range).

Opt out of the update requirement with a commit trailer that gives a reason:
`Map-Impact: none - <why the map is unaffected>`.
"""

import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT_DIR))

from app.core.logging import get_logger, log_event  # noqa: E402

# --- Config ---
MAP_PATH: str = ".github/REPO_MAP.md"
BASE_REF: str = "origin/main"  # CI diff base
COMMIT_MSG_PATH: str = ".git/COMMIT_EDITMSG"  # local commit-msg stage
MAX_MAP_LINES: int = 250
STALE_AFTER_COMMITS: int = (
    15  # warn when this many contract-path commits landed since verified_commit
)
# Added/deleted/renamed files under these globs always require a map update.
STRUCTURAL_PATTERNS: tuple[str, ...] = (
    r"^app/",
    r"^utils/",
    r"^alembic/",
    r"^scripts/",
    r"^main\.py$",
    r"^\.github/workflows/",
)
# Any change (including edits) to these requires a map update.
CONTRACT_PATTERNS: tuple[str, ...] = (
    r"^pyproject\.toml$",
    r"^Dockerfile$",
    r"^docker-compose\.ya?ml$",
    r"^main\.py$",
    r"^app/api/",
    r"^app/db/",
    r"^app/core/config\.py$",
    r"^alembic/versions/",
    r"^\.github/workflows/",
)
STALE_PATHS: tuple[str, ...] = (
    "app/",
    "utils/",
    "alembic/",
    "main.py",
    "pyproject.toml",
)
OPT_OUT_PATTERN: str = r"^Map-Impact:\s*none\s*[-:—]\s*\S+"

logger = get_logger(__name__)


def _git(*args: str) -> str:
    result = subprocess.run(  # noqa: S603 - fixed argv, no shell, trusted git binary
        ["git", *args],  # noqa: S607
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout


def _is_ci() -> bool:
    return bool(os.environ.get("GITHUB_ACTIONS"))


def _changes() -> list[tuple[str, str]]:
    """Return (status, path) pairs for staged (local) or branch (CI) changes."""

    if _is_ci():
        base = _git("merge-base", BASE_REF, "HEAD").strip()
        raw = _git("diff", "--name-status", "-M", f"{base}...HEAD") if base else ""
    else:
        raw = _git("diff", "--cached", "--name-status", "-M")
    changes: list[tuple[str, str]] = []
    for line in raw.splitlines():
        parts = line.split("\t")
        changes.append((parts[0][0], parts[-1]))
    return changes


def _messages() -> str:
    if _is_ci():
        base = _git("merge-base", BASE_REF, "HEAD").strip()
        return _git("log", "--format=%B", f"{base}..HEAD") if base else ""
    path = ROOT_DIR / COMMIT_MSG_PATH
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _matches(path: str, patterns: tuple[str, ...]) -> bool:
    return any(re.search(pattern, path) for pattern in patterns)


def _triggering(changes: list[tuple[str, str]]) -> list[str]:
    """Paths whose change obliges a map update."""

    hits: list[str] = []
    for status, path in changes:
        if path == MAP_PATH:
            continue
        structural = status in {"A", "D", "R"} and _matches(path, STRUCTURAL_PATTERNS)
        if structural or _matches(path, CONTRACT_PATTERNS):
            hits.append(f"{status} {path}")
    return hits


def _front_matter(text: str) -> dict[str, str]:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if not match:
        return {}
    pairs = (line.split(":", 1) for line in match.group(1).splitlines() if ":" in line)
    return {key.strip(): value.strip() for key, value in pairs}


def _referenced_paths(text: str) -> list[str]:
    """Backticked repo paths in the map, skipping lines marked `planned`."""

    paths: list[str] = []
    for line in text.splitlines():
        if "planned" in line.lower():
            continue
        for token in re.findall(r"`([^`\s]+)`", line):
            looks_like_path = "/" in token or re.search(
                r"\.(py|md|toml|ya?ml|ini)$", token
            )
            if (
                looks_like_path
                and re.fullmatch(r"[\w./-]+", token)
                and not token.startswith(".")
            ) or (token.startswith(".github/") and re.fullmatch(r"[\w./-]+", token)):
                paths.append(token)
    return paths


def _validate_map(text: str) -> list[str]:
    problems: list[str] = []
    lines = text.count("\n") + 1
    if lines > MAX_MAP_LINES:
        problems.append(f"map_too_long lines={lines} max={MAX_MAP_LINES}")
    meta = _front_matter(text)
    sha = meta.get("verified_commit", "")
    if not sha or not meta.get("verified_date"):
        problems.append("front_matter_missing keys=verified_commit,verified_date")
    elif not _git("cat-file", "-t", sha).strip():
        problems.append(f"verified_commit_unknown sha={sha}")
    for ref in sorted(set(_referenced_paths(text))):
        if not (ROOT_DIR / ref.rstrip("/")).exists():
            problems.append(f"path_missing path={ref}")
    return problems


def _commits_since_verified(text: str) -> int:
    """Commits touching architecture paths since the map's `verified_commit`."""

    sha = _front_matter(text).get("verified_commit", "")
    if not sha:
        return 0
    return len(_git("rev-list", f"{sha}..HEAD", "--", *STALE_PATHS).split())


def main() -> int:
    start = time.perf_counter()
    action = "repo_map.check"
    map_file = ROOT_DIR / MAP_PATH
    changes = _changes()
    changed_paths = {path for _, path in changes}
    triggers = _triggering(changes)

    if not map_file.exists():
        log_event(
            logger,
            action,
            "ok",
            reason="map_absent",
            triggers=len(triggers),
            note="create it with /repo-map on the first feature",
        )
        return 0

    text = map_file.read_text(encoding="utf-8")
    problems = _validate_map(text)
    opted_out = bool(
        re.search(OPT_OUT_PATTERN, _messages(), re.MULTILINE | re.IGNORECASE)
    )
    map_changed = MAP_PATH in changed_paths

    if triggers and not map_changed and not opted_out:
        problems.append("map_not_updated triggers=" + ",".join(triggers))

    commits = _commits_since_verified(text)
    if commits >= STALE_AFTER_COMMITS:
        log_event(
            logger, action, "rejected", reason="map_possibly_stale", commits=commits
        )

    elapsed = int((time.perf_counter() - start) * 1000)
    if problems:
        for problem in problems:
            log_event(
                logger,
                action,
                "denied",
                reason=problem.split()[0],
                detail=problem,
                dur_ms=elapsed,
            )
        log_event(
            logger,
            action,
            "denied",
            reason="fix_or_opt_out",
            hint="update .github/REPO_MAP.md or add trailer 'Map-Impact: none - <reason>'",
        )
        return 1
    log_event(
        logger,
        action,
        "ok",
        triggers=len(triggers),
        map_changed=map_changed,
        opted_out=opted_out,
        dur_ms=elapsed,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
