# Release Process

Owner-approved conventions: Semantic Versioning, tags `vX.Y.Z`, manual version updates in `custom_components/clear_heat/manifest.json`, and Keep a Changelog. Approval of these conventions is not approval to publish a particular release.

## Versioning

- Breaking changes: major (`X.0.0`), including incompatible configuration or public behavior changes.
- Backward-compatible features: minor (`X.Y.0`).
- Backward-compatible fixes: patch (`X.Y.Z`).
- Manifest version has no `v` prefix; its release tag is the same version with `v`.
- Documentation-only edits do not automatically require a release or version bump.

The project is currently pre-1.0; document compatibility changes explicitly even during initial development. Owner-approved prerelease convention: manifest `0.6.0-beta.1`, tag `v0.6.0-beta.1`; subsequent betas increment `beta.N`, followed by stable `0.6.0`. A GitHub beta Release must be marked prerelease. This convention does not authorize publication.

## Changelog

Maintain [CHANGELOG.md](../CHANGELOG.md) using Keep a Changelog:

- Record pending user-visible changes under `## [Unreleased]`.
- Use applicable `Added`, `Changed`, `Deprecated`, `Removed`, `Fixed`, and `Security` sections; omit empty sections.
- When preparing a release, move its entries into `## [X.Y.Z] - YYYY-MM-DD`, using the actual release date, and keep `Unreleased` for subsequent work.
- Describe effects on users and include upgrade/migration notes for incompatible changes. Update README for changed behavior.
- Do not invent historical release dates or infer published releases from a deployed manifest version. The changelog was introduced after development had already begun; earlier history is not reconstructed.

## Prepare

1. Read `AGENTS.md`, inspect branch, upstream, status, and existing changes. Identify exactly which changes belong to this release; do not stage unrelated work.
2. Fetch the intended remote and inspect divergence before integrating changes. Preserve user work; resolve any necessary integration deliberately rather than blindly stashing or rebasing a dirty tree.
3. Review changes since the previous published release, checking remote tags/releases rather than local tags alone. Select the version using the rules above.
4. Manually update the manifest version and prepare the matching dated changelog section. Ensure README and upgrade instructions reflect the release.
5. Run the [development checks](development.md#verification). For native options changes, include the options, translation, and panel-removal regression tests; report any live HA form checks separately.
6. Review the diff and ensure the intended release contents are committed before tagging. A tag must refer to the reviewed commit, not uncommitted deployed files.

## Confirm And Publish

Before pushing a release tag, present the exact version, tag, commit, release notes, verification results, and any planned publication actions to the user. Obtain explicit approval for that release.

Create an annotated tag and push only that tag to the intended remote, after checking that it does not already exist. For example, replacing placeholders with the approved version and commit:

```sh
git tag -a vX.Y.Z <commit> -m "Release vX.Y.Z"
git push origin vX.Y.Z
```

Do not overwrite published tags or releases; correct a published release with a new version. If a Gitea release is requested, use the matching tag and changelog notes through the available Gitea tools. Do not assume a tag creates a release automatically.

## Mirrored GitHub publication

Public mirror: https://github.com/illmouse/hass-clear-heat, default main. Canonical source remains Gitea home/hass-clear-heat; owner-managed mirror configuration is unchanged. Source/tag mirroring does not create GitHub Release objects.

Release workflow runs shared regression and HACS/Hassfest workflows on mirrored tags, then publishes using only the scoped GITHUB_TOKEN (contents:write) in the release-environment job. PR/validation jobs are read-only and inherit no secrets. For the first beta, the sole maintainer explicitly waived environment approval and v* tag protection. Do not add these controls without a new owner request. Exact-SHA CI, release metadata checks and the remote tag guard remain required. A peeled remote tag SHA guard refuses code movement. Without tag protection, the non-atomic API race remains an accepted limitation; never move published tags. Publishing is serialized across workflow tags; coordinate external/manual publishers separately.

Manifest/tag and one dated changelog section must agree. Prepared beta date 2026-12-12 must reflect the actual publication date. scripts/release_metadata.py accepts stable X.Y.Z and beta.N and extracts exact notes. scripts/package_release.py creates deterministic manual ZIP plus SHA-256, with custom_components/clear_heat root; HACS retains normal component-directory download (zip_release unset). Runtime assets only are shipped; no maintenance runner, tests or snapshots. Packaging scope checks are not a universal secret scanner.

Existing matching published releases/assets are byte-verified no-ops; draft, incomplete or different releases fail without overwrite. Investigate partial publication explicitly; fix published code through a new version. Betas are prereleases/never latest; stable backfills cannot demote newer stable releases. See docs/HACS_SUBMISSION_GUIDE.md for approval/mirroring/run verification and authorized HACS testing. Preparation does not push, tag, dispatch or publish.


GitHub concurrency keeps one running and one pending publication; additional pending jobs can replace an older pending job even with cancellation disabled. Approve tags sequentially, inspect each run, and rerun any cancelled run for an immutable approved tag. Serialization is not a durable release queue.
