#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Release gate for the tag-triggered release workflow.

Checks that the pushed tag is a release tag (``vX.Y.Z`` or ``vX.Y.Z-rc.N``),
that it names the same version as ``pyproject.toml``, and that
``CHANGELOG.md`` has a section for it. Then writes the GitHub release notes
from that section. The workflow runs this before anything is built, so a
mismatch stops the release before it reaches PyPI.

A release candidate uses the section of the version it leads up to:
``v0.5.0-rc.1`` (package version ``0.5.0rc1``) takes its notes from
``## [0.5.0]``, with a pre-release note on top.

Usage (from the repository root):

    python .github/release/check_release.py <tag> <notes-file>
"""

from __future__ import annotations

import os
import re
import sys
import tomllib
from pathlib import Path

from packaging.version import InvalidVersion, Version

# No leading zeros, ASCII digits only. "v0.5.0-rc.1" is the documented
# release-candidate form; PEP 440 normalizes it to "0.5.0rc1".
_NUM = r"(?:0|[1-9][0-9]*)"
TAG_RE = re.compile(rf"v{_NUM}\.{_NUM}\.{_NUM}(?:-rc\.{_NUM})?")

# A Markdown link reference definition, e.g. "[0.4.0]: https://...".
_LINK_REF_RE = re.compile(r"\[[^\]]+\]:\s")


USAGE = "usage: python .github/release/check_release.py <tag> <notes-file>"


class ReleaseCheckError(Exception):
    """The tag, package version or changelog is not ready for release."""


def parse_tag(tag: str) -> Version:
    """Return the version a release tag names, or raise if it isn't one."""
    if not TAG_RE.fullmatch(tag):
        raise ReleaseCheckError(f"tag {tag!r} is not a release tag: expected vX.Y.Z or vX.Y.Z-rc.N")
    return Version(tag[1:])


def read_project_version(pyproject: Path) -> Version:
    """Return the static ``[project] version`` from ``pyproject.toml``."""
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    try:
        raw = data["project"]["version"]
    except KeyError:
        raise ReleaseCheckError(f"{pyproject} has no static [project] version") from None
    return Version(raw)


def changelog_section(changelog: Path, version: str) -> str:
    """Return the body of the ``## [version]`` section of the changelog."""
    lines = changelog.read_text(encoding="utf-8").splitlines()
    heading = re.compile(rf"## \[{re.escape(version)}\](?:\s.*)?")
    starts = [i for i, line in enumerate(lines) if heading.fullmatch(line.rstrip())]
    if not starts:
        raise ReleaseCheckError(f"{changelog} has no '## [{version}]' section")
    if len(starts) > 1:
        raise ReleaseCheckError(f"{changelog} has more than one '## [{version}]' section")

    body: list[str] = []
    for line in lines[starts[0] + 1 :]:
        if line.startswith("## ") or _LINK_REF_RE.match(line):
            break
        body.append(line)
    # Older sections end with a "---" rule before the next heading.
    while body and body[-1].strip() in ("", "---"):
        body.pop()
    text = "\n".join(body).strip("\n")
    if not text.strip():
        raise ReleaseCheckError(f"the '## [{version}]' section of {changelog} is empty")
    return text


def release_notes(tag_version: Version, section: str) -> str:
    """Build the release body: the changelog section, flagged if pre-release."""
    if not tag_version.is_prerelease:
        return section + "\n"
    note = (
        f"> **Pre-release.** This is a release candidate for {tag_version.base_version}. "
        f"Install it with `pip install --pre kitelogik=={tag_version}`. A plain "
        f"`pip install kitelogik` keeps installing the latest stable release.\n"
        f"> The notes below describe the planned {tag_version.base_version} release.\n\n"
    )
    return note + section + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(USAGE, file=sys.stderr)
        return 2
    tag, notes_path = argv[1], Path(argv[2])

    try:
        tag_version = parse_tag(tag)
        project_version = read_project_version(Path("pyproject.toml"))
        if tag_version != project_version:
            raise ReleaseCheckError(
                f"tag {tag} is version {tag_version}, but pyproject.toml says {project_version}"
            )
        section = changelog_section(Path("CHANGELOG.md"), tag_version.base_version)
    except (ReleaseCheckError, InvalidVersion, OSError, tomllib.TOMLDecodeError) as exc:
        # "::error::" makes GitHub Actions show the reason on the run summary.
        print(f"::error::Release check failed: {exc}")
        return 1

    notes_path.write_text(release_notes(tag_version, section), encoding="utf-8")

    outputs = {
        "version": str(tag_version),
        "prerelease": "true" if tag_version.is_prerelease else "false",
    }
    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with open(github_output, "a", encoding="utf-8") as fh:
            for key, value in outputs.items():
                fh.write(f"{key}={value}\n")

    kind = "pre-release" if tag_version.is_prerelease else "release"
    print(f"Release check passed: {tag} is {kind} {tag_version}; notes written to {notes_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
