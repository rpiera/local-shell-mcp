#!/usr/bin/env python3
"""Resolve the source version and pin an unpublished release to its commit."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import tomllib
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen


def require_unpublished(tag: str) -> None:
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    repo = os.environ["GITHUB_REPOSITORY"]
    request = Request(
        f"{api}/repos/{repo}/releases/tags/{quote(tag, safe='')}",
        headers={
            "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "release-workflow",
        },
    )
    try:
        with urlopen(request, timeout=30):
            pass
    except HTTPError as exc:
        if exc.code == 404:
            return
        raise
    raise ValueError(
        f"A GitHub Release already exists for {tag}. "
        "For a partial publication, re-run failed jobs in the original workflow run."
    )


def canonical_version(root: Path) -> str:
    """pyproject.toml is the source of truth for the Python/DSH release."""
    with (root / "pyproject.toml").open("rb") as source:
        version = tomllib.load(source)["project"]["version"]
    if not re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+([-+][0-9A-Za-z.-]+)?", version):
        raise ValueError(f"Invalid release version: {version!r}")
    return version


def version_files(root: Path, version: str) -> dict[Path, str]:
    """Return synchronized source text without unrelated formatting changes."""
    patterns = {
        "src/local_shell_mcp/__init__.py": r'(?m)^(__version__ = ")[^"\n]+(")$',
        "package.json": r'(?m)^(  "version": ")[^"\n]+(",?)$',
        "dsh/index.js": r"(version: ')[^'\n]+(' },)",
    }
    result = {}
    for relative, pattern in patterns.items():
        path = root / relative
        original = path.read_text(encoding="utf-8")
        generated, count = re.subn(
            pattern, lambda match: match.group(1) + version + match.group(2), original
        )
        if count != 1:
            raise ValueError(f"Expected exactly one version declaration in {relative}; got {count}")
        if relative == "package.json" and json.loads(generated)["version"] != version:
            raise ValueError("package.json version declaration is not the package version")
        result[path] = generated
    return result


def sync_source_versions(root: Path) -> str:
    version = canonical_version(root)
    for path, expected in version_files(root, version).items():
        if path.read_text(encoding="utf-8") != expected:
            path.write_text(expected, encoding="utf-8")
    return source_version(root)


def source_version(root: Path) -> str:
    version = canonical_version(root)
    for path, expected in version_files(root, version).items():
        if path.read_text(encoding="utf-8") != expected:
            raise ValueError(
                f"{path.relative_to(root)} version differs from pyproject.toml; "
                "run python scripts/check-release-version.py --sync-source"
            )
    return version


def docker_tag(version: str) -> str:
    """Docker tag syntax does not allow the Python/SemVer local separator +."""
    tag = version.replace("+", "-")
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", tag):
        raise ValueError(f"Invalid Docker release tag: {tag!r}")
    return tag


def verify_tag(tag: str, sha: str) -> bool:
    # ls-remote returns the peeled commit for annotated tags, and the direct
    # object for lightweight tags. A transport failure must not mean absence.
    ref = f"refs/tags/{tag}"
    output = subprocess.check_output(
        ["git", "ls-remote", "origin", ref, f"{ref}^{{}}"], text=True
    )
    refs = dict(line.split("\t", 1)[::-1] for line in output.splitlines())
    existing = refs.get(f"{ref}^{{}}", refs.get(ref))
    if existing is not None and existing != sha:
        raise ValueError(f"Existing {tag} tag points to another commit: {existing}")
    return existing is not None


def pin_tag(tag: str, sha: str) -> None:
    if not verify_tag(tag, sha):
        # Push the exact commit, never HEAD or a moving branch. Do not force
        # the ref: a concurrent tag creation must not overwrite another tag.
        subprocess.run(
            ["git", "push", "--no-follow-tags", "origin", f"{sha}:refs/tags/{tag}"],
            check=True,
        )
    require_pinned_tag(tag, sha)


def require_pinned_tag(tag: str, sha: str) -> None:
    if not verify_tag(tag, sha):
        raise ValueError(f"Release tag {tag} is missing; refusing to publish")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--verify-pinned-tag", action="store_true")
    modes.add_argument("--check-source", action="store_true", help="Check all version declarations locally")
    modes.add_argument("--sync-source", action="store_true", help="Sync generated declarations from pyproject.toml")
    modes.add_argument("--docker-tag", action="store_true", help="Print Docker-safe release tag locally")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if args.sync_source:
        print(sync_source_versions(root))
        return
    version = source_version(root)
    if args.check_source:
        print(version)
        return
    if args.docker_tag:
        print(docker_tag(version))
        return
    tag = f"v{version}"
    sha = os.environ["GITHUB_SHA"]
    if args.verify_pinned_tag:
        require_pinned_tag(tag, sha)
        return
    require_unpublished(tag)
    # Previous versions of the workflow also accepted tags without a v prefix.
    require_unpublished(version)
    verify_tag(version, sha)
    pin_tag(tag, sha)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"version={version}\ntag={tag}\ndocker_tag={docker_tag(version)}\n")
    print(f"Releasing {tag} from {os.environ['GITHUB_SHA']}")


if __name__ == "__main__":
    main()
