# Release Process

Releases are automated by `.github/workflows/release.yml`. A maintainer
merges a release PR and pushes a signed tag; the workflow checks, builds,
publishes and creates the GitHub release.

## Before you tag

1. CI is green on `main`.
2. `pyproject.toml` has the version you are about to tag.
3. `CHANGELOG.md` has a `## [X.Y.Z] — YYYY-MM-DD` section for it. This
   section becomes the GitHub release notes, so write it for users.
4. `pip-audit` reports no known vulnerabilities (CI runs it on every PR).

Items 2 and 3 go in one release PR. `tests/test_check_release.py` fails that
PR if the version in `pyproject.toml` has no `CHANGELOG.md` section.
`make changelog` lists the commits since the last release, as a starting
point for the entries.

## Release a version

1. Open a release PR that sets `version = "X.Y.Z"` in `pyproject.toml` and
   moves the `## [Unreleased]` entries into a new `## [X.Y.Z] — YYYY-MM-DD`
   section. Merge it once CI is green.
2. Tag the merge commit on `main` and push the tag:

   ```bash
   git switch main
   git pull --ff-only
   git tag -s vX.Y.Z -m "Release X.Y.Z — <one-line summary>"
   git push origin vX.Y.Z
   ```

Tags are annotated and signed, never lightweight. Never delete or move a tag
once it is pushed. If a release is broken, yank it on PyPI and release a
patch version.

## Release candidates

For risky releases, publish a release candidate first.

1. The release PR sets `version = "X.Y.ZrcN"` (the PEP 440 spelling) and adds
   the `## [X.Y.Z]` section. Release candidates have no section of their own.
2. Tag `vX.Y.Z-rc.N` and push it. PyPI gets `X.Y.ZrcN`, which
   `pip install kitelogik` ignores and `pip install --pre kitelogik==X.Y.ZrcN`
   installs. The GitHub release is marked as a pre-release, never as Latest,
   and carries the `X.Y.Z` notes under a pre-release note.
3. Test it. To fix something, merge the fix, set `X.Y.Zrc(N+1)` and tag
   `vX.Y.Z-rc.(N+1)`.
4. To release, a PR sets `version = "X.Y.Z"` (and updates the section date if
   it changed). Then tag `vX.Y.Z` as above.

## What the workflow does

1. **Checks** that the tag is `vX.Y.Z` or `vX.Y.Z-rc.N`, that it names the
   version in `pyproject.toml`, and that `CHANGELOG.md` has a section for it
   (`.github/release/check_release.py`). If any check fails, nothing is built
   or published.
2. **Builds** the sdist and wheel.
3. **SBOM:** installs the built wheel into a clean environment and records
   what got installed as CycloneDX JSON (`kitelogik-sbom.cdx.json`).
4. **Provenance:** signs SLSA provenance for the sdist and wheel
   (`kitelogik-<version>.intoto.jsonl`).
5. **Publishes to PyPI** with trusted publishing, so no API token is stored.
   PyPI also receives a signed PEP 740 attestation for each file.
6. **Creates the GitHub release** once PyPI has the package. Its notes are the
   `CHANGELOG.md` section; its assets are the wheel, sdist, SBOM and
   provenance.

## Verify a release

- In a clean virtual environment, `pip install kitelogik==X.Y.Z` (add `--pre`
  for a release candidate) and run `kitelogik --help`.
- The GitHub release has four assets and the right notes.
- Check the provenance with
  [slsa-verifier](https://github.com/slsa-framework/slsa-verifier):

  ```bash
  slsa-verifier verify-artifact kitelogik-X.Y.Z-py3-none-any.whl \
    --provenance-path kitelogik-X.Y.Z.intoto.jsonl \
    --source-uri github.com/kitelogik/kitelogik \
    --source-tag vX.Y.Z
  ```

## PyPI Trusted Publishing

The project uses [PyPI trusted publishing](https://docs.pypi.org/trusted-publishers/)
via OpenID Connect. No API tokens are stored in GitHub secrets. The trusted
publisher is tied to the workflow file name (`release.yml`) and the `pypi`
environment: renaming either stops publishing until the PyPI settings are
updated. Configure at:

https://pypi.org/manage/project/kitelogik/settings/publishing/
