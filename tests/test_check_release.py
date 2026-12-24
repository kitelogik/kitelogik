# SPDX-License-Identifier: Apache-2.0
"""Tests for the release gate in .github/release/check_release.py."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest
from packaging.version import Version

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / ".github" / "release" / "check_release.py"

if not SCRIPT.exists():
    # The sdist ships tests/ but not .github/ or CHANGELOG.md.
    pytest.skip("needs a repository checkout", allow_module_level=True)


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_release", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


cr = _load()

CHANGELOG = """\
# Changelog

## [Unreleased]

### Added
- Something not released yet.

## [0.5.0] — 2026-12-30

### Security
- Fixed the HITL bypass (GHSA-37wm-hjfr-22q5).

### Fixed
- A bug.

---

## [0.4.0] — 2026-06-04

### Added
- Older work.

[0.4.0]: https://github.com/kitelogik/kitelogik/releases/tag/v0.4.0
"""


def _repo(tmp_path: Path, version: str, changelog: str = CHANGELOG) -> Path:
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname = "kitelogik"\nversion = "{version}"\n', encoding="utf-8"
    )
    (tmp_path / "CHANGELOG.md").write_text(changelog, encoding="utf-8")
    return tmp_path


def _outputs(path: Path) -> dict[str, str]:
    return dict(line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines())


@pytest.mark.parametrize(
    ("tag", "expected"),
    [
        ("v0.5.0", "0.5.0"),
        ("v1.12.3", "1.12.3"),
        ("v0.5.0-rc.1", "0.5.0rc1"),
        ("v0.5.0-rc.12", "0.5.0rc12"),
    ],
)
def test_parse_tag_accepts_release_tags(tag: str, expected: str) -> None:
    assert cr.parse_tag(tag) == Version(expected)


@pytest.mark.parametrize(
    "tag",
    [
        "0.5.0",  # no "v"
        "v0.5",  # not X.Y.Z
        "v0.5.0rc1",  # PEP 440 spelling, not the documented tag form
        "v0.5.0-beta.1",
        "v0.5.0-rc1",
        "v01.5.0",  # leading zero
        "v0.5.0-rc.01",
        "v0.5.0.post1",
        "v0.5.0 ",
        "v٠.5.0",  # non-ASCII digit
    ],
)
def test_parse_tag_rejects_other_tags(tag: str) -> None:
    with pytest.raises(cr.ReleaseCheckError):
        cr.parse_tag(tag)


def test_changelog_section_stops_at_next_heading_and_drops_rule(tmp_path: Path) -> None:
    section = cr.changelog_section(_repo(tmp_path, "0.5.0") / "CHANGELOG.md", "0.5.0")
    assert section.startswith("### Security")
    assert section.endswith("- A bug.")
    assert "0.4.0" not in section and "---" not in section


def test_changelog_section_stops_at_link_references(tmp_path: Path) -> None:
    section = cr.changelog_section(_repo(tmp_path, "0.4.0") / "CHANGELOG.md", "0.4.0")
    assert section == "### Added\n- Older work."


def test_changelog_section_does_not_match_a_longer_version(tmp_path: Path) -> None:
    changelog = "## [0.5.10] — 2027-01-01\n\n- Later.\n"
    with pytest.raises(cr.ReleaseCheckError, match="no '## \\[0.5.1\\]' section"):
        cr.changelog_section(_repo(tmp_path, "0.5.1", changelog) / "CHANGELOG.md", "0.5.1")


@pytest.mark.parametrize(
    ("changelog", "message"),
    [
        ("# Changelog\n\n## [0.4.0]\n\n- Old.\n", "no '## \\[0.5.0\\]' section"),
        ("## [0.5.0]\n\n- One.\n\n## [0.5.0]\n\n- Two.\n", "more than one"),
        ("## [0.5.0] — 2026-12-30\n\n---\n\n## [0.4.0]\n\n- Old.\n", "is empty"),
    ],
)
def test_changelog_section_errors(tmp_path: Path, changelog: str, message: str) -> None:
    with pytest.raises(cr.ReleaseCheckError, match=message):
        cr.changelog_section(_repo(tmp_path, "0.5.0", changelog) / "CHANGELOG.md", "0.5.0")


def test_main_final_release(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(_repo(tmp_path, "0.5.0"))
    out = tmp_path / "github_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))

    assert cr.main(["check_release.py", "v0.5.0", "notes.md"]) == 0

    notes = (tmp_path / "notes.md").read_text(encoding="utf-8")
    assert notes.startswith("### Security")
    assert "GHSA-37wm-hjfr-22q5" in notes
    assert "Pre-release" not in notes
    assert _outputs(out) == {"version": "0.5.0", "prerelease": "false"}


def test_main_release_candidate_uses_the_final_section(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(_repo(tmp_path, "0.5.0rc1"))
    out = tmp_path / "github_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))

    assert cr.main(["check_release.py", "v0.5.0-rc.1", "notes.md"]) == 0

    notes = (tmp_path / "notes.md").read_text(encoding="utf-8")
    assert notes.startswith("> **Pre-release.**")
    assert "pip install --pre kitelogik==0.5.0rc1" in notes
    assert "### Security" in notes
    assert _outputs(out) == {"version": "0.5.0rc1", "prerelease": "true"}


@pytest.mark.parametrize(
    ("tag", "version"),
    [
        ("v0.5.0", "0.5.0rc1"),  # final tag on an RC version
        ("v0.5.0-rc.1", "0.5.0"),  # RC tag on a final version
        ("v0.5.1", "0.5.0"),
    ],
)
def test_main_fails_when_tag_and_version_differ(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tag: str,
    version: str,
) -> None:
    monkeypatch.chdir(_repo(tmp_path, version))
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)

    assert cr.main(["check_release.py", tag, "notes.md"]) == 1

    assert "::error::Release check failed" in capsys.readouterr().out
    assert not (tmp_path / "notes.md").exists()


def test_main_fails_on_dynamic_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _repo(tmp_path, "0.5.0")
    (repo / "pyproject.toml").write_text(
        '[project]\nname = "kitelogik"\ndynamic = ["version"]\n', encoding="utf-8"
    )
    monkeypatch.chdir(repo)
    assert cr.main(["check_release.py", "v0.5.0", "notes.md"]) == 1


def test_main_usage(capsys: pytest.CaptureFixture[str]) -> None:
    assert cr.main(["check_release.py"]) == 2
    assert "usage:" in capsys.readouterr().err


def test_repo_changelog_has_a_section_for_the_current_version() -> None:
    """A release PR that bumps the version must add its CHANGELOG.md section.

    Catches the mismatch on the PR, before anyone pushes a tag.
    """
    version = cr.read_project_version(REPO_ROOT / "pyproject.toml")
    assert cr.changelog_section(REPO_ROOT / "CHANGELOG.md", version.base_version)
