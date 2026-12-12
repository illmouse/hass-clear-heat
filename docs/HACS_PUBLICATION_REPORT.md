# HACS Publication Report

Verified 2026-12-12. The owner explicitly authorized and published the first beta; environment approval and tag protection were waived for the single-maintainer repository. The historical preparation evidence below predates publication.


## Published Beta Evidence

- Release: https://github.com/illmouse/hass-clear-heat/releases/tag/v0.6.0-beta.1; public, draft=false, prerelease=true; not latest (the latest URL redirects to the release list).
- Approved/released commit: `2d3e6620a96b58a411db38a5bb58f0f0d9c9dbc9`; annotated tag object: `4e561342ccbaeb722d19dbe10c1246ffa105ee42`. Gitea and GitHub peeled tag refs match.
- Release workflow PASS: https://github.com/illmouse/hass-clear-heat/actions/runs/49014093611; HACS, Hassfest, regression and publish jobs all succeeded on the exact released commit. Pre-tag validation/regression also passed at runs 49013482356 and 49013482484.
- Release body exactly matches the dated changelog section; manifest version is `0.6.0-beta.1`.
- Downloaded manual assets: `hass-clear-heat-0.6.0-beta.1.zip` (91,493 bytes), `hass-clear-heat-0.6.0-beta.1.zip.sha256` (99 bytes). ZIP SHA-256: `0ce0abcd5d6ce443ecab6f2a078e2cc96b2002446f13aeaa905c378ad1be0dc8`; uploaded checksum matches. All 25 archive files match the immutable tag byte-for-byte, rooted at `custom_components/clear_heat/`.
- Public tagged hacs.json, manifest and component source are accessible. Normal Marketplace component-directory download is configured; zip_release is unset. No actual Marketplace install/update of this release was performed.
- No environment or protections were configured by the agent. Workflow references environment `release` and completed without approval. GitHub may create that environment automatically; its actual configuration could not be inspected because the public API rate limit was reached.
- Official Marketplace documentation verified: beta updates require enabling the disabled Pre-release entity and turning on its switch on the repository device; another version is selected through the repository menu's Install another version.

## Identity And Scope

Public mirror: https://github.com/illmouse/hass-clear-heat, owner `illmouse`, default branch `main`, public, Issues enabled, MIT recognized. Canonical source is Gitea `home/hass-clear-heat`; mirror configuration is owner-managed and unchanged. Description and topics are present, independently verified through the public GitHub API. Component/domain: `custom_components/clear_heat` / `clear_heat`; prepared manifest/version/tag: `0.6.0-beta.1` / `v0.6.0-beta.1`. Manifest links and codeowner now use GitHub / `@illmouse`.

Validated implementation SHA: `463e6c1a368169a4c6dd2b2e82935a8b712b0e5d`, integrated fast-forward through canonical PR #2. Canonical and GitHub main plus room-settings-form were verified at this identical SHA. This evidence document may be followed by documentation-only commits; each such commit still triggers normal CI. No local tag proves public availability.

## Requirements And Evidence

| Requirement | Status | Evidence / remaining verification |
| --- | --- | --- |
| Public GitHub, MIT, enabled Issues, actual codeowner | PASS | Confirmed mirror/owner/default branch; manifest links updated. |
| Description/topics | PASS | Public API confirms meaningful description and topics hacs, hacs-integration, home-assistant, thermostat-controller. |
| One distributed integration and local branding | PASS locally | 25 component files; original PNG icons (SVG source in docs/assets/clearheat-icon.svg), translations and frontend assets packaged. Official HACS succeeded on the validated implementation SHA. |
| HACS metadata | PASS locally | Name-only hacs.json; no unsupported minimum claim, country restriction or zip_release. |
| Public README | PASS locally | Native flows, prerequisites, custom HACS URL, manual layout, limitations and support. |
| Regression/package checks | PASS locally | 280 Python tests passed and 1 pre-existing skipped, including mocked publisher normal entrypoint tests. Archive scope, deterministic bytes/checksum, negative versions/notes/tags and secret sentinel covered. |
| Node | PASS locally | Node 22.16.0: 9 tests passed. |
| Ruff/compile/whitespace | PASS locally | Full checks rerun before commit; delivery summary contains final results. |
| Workflow syntax | PASS locally | actionlint 1.7.12 downloaded from official release with verified SHA-256; no workflow findings. |
| HACS/Hassfest on validated implementation | PASS | Both jobs succeeded on 463e6c1: https://github.com/illmouse/hass-clear-heat/actions/runs/49013337291. Public main regression succeeded: https://github.com/illmouse/hass-clear-heat/actions/runs/49013357141. Previous validation on 63a7271 failed both jobs: https://github.com/illmouse/hass-clear-heat/actions/runs/49012609929. |
| Gated GitHub Release pipeline | PASS remotely | Public release run succeeded with tag-triggered, shared regression+validation jobs, exact metadata, manual ZIP/checksum, read-only PR permissions; publishing alone uses scoped contents:write GITHUB_TOKEN. |
| Runtime evidence | PASS for exercised paths | Prior owner verified authorized HA 2026.12.2 production migration/restart/sensor recovery, 9 loaded / 9 old disabled entries, 96 addresses/metadata and 16 preset values preserved. Runner removed/API absent after restart. See STAGING.md. No HA edits in release preparation. |
| Minimum HA version | NOT ESTABLISHED | No supported minimum or historical compatibility matrix inferred from current-version evidence. |
| Published-release HACS install/update | NOT RUN | Install the exact published beta release in authorized test HA through Marketplace; fresh install opens setup without restart, updates require restart. Exercise native flows and update/redownload. |
| Core domain conflict incl. upcoming release | NOT VERIFIED | Official next.home-assistant.io/integrations.json check must pass at catalog submission. |
| Published GitHub Release / default inclusion | PASS / NOT SUBMITTED | Beta Release published; no default-catalog submission. |

## Release Contract

The pipeline reuses normal CI instead of duplicating tests. HACS and Hassfest must both succeed; no ignores, skipped-gate bypasses or continue-on-error. The official actions internally execute container images; this task adds no container packaging or local container runs. Action commit pins do not make those upstream moving images reproducible.

Source/tag mirroring does not create GitHub Release objects. The GitHub workflow publishes with its repository-scoped GITHUB_TOKEN; no mirror credentials, PAT or mirror reconfiguration are introduced. The owner waived environment approval and immutable tag rules for the first beta. A remote peeled-tag SHA guard refuses a tag that moved after validation; the non-atomic API race remains without tag protection. Existing matching published assets are byte-checked and left unchanged; drafts/incomplete/different releases fail without overwriting. Stable backfills do not replace newer stable latest; betas are prereleases, never latest. Publication is serialized across workflow tags. External manual/API publishers require the same owner coordination.

The ZIP is for manual extraction into the HA config directory (`custom_components/clear_heat/...`). HACS keeps ordinary component-directory download. Packaging rejects symlinks/dotfiles/unexpected types and excludes caches/top-level private artifacts; this is not a universal secret scanner. Synthetic sentinels verify scope and outward diagnostic redaction, not absence of every possible secret in arbitrary source.

## Security And Runtime Limits

Prior scoped code review introduced safe provider-error categories at control/boiler/schedule/preset/history boundaries with sentinel regression coverage. The integration has no own external authentication or HTTP client; HA services perform physical operations. No production snapshots, tokens or backup payloads belong in public docs/assets. Current migration docs replace household identifiers/maps with generic guidance; historical commits/source archives still retain the earlier household identifiers. Current-file sanitization does not remove that history; no history rewrite was performed.

Current HA evidence includes real sensor recovery and reported valve/boiler states, not measured physical heat delivery. See STAGING.md for bootstrap/dependency limits and IDENTITY_MIGRATION.md for guarded maintenance semantics. A successful service call is not a hardware safety guarantee.

## Official Sources Checked

Checked 2026-12-12. HACS website pages returned HTTP 403; the current official raw Markdown was read instead.

- https://www.hacs.xyz/docs/publish/start/ — https://raw.githubusercontent.com/hacs/documentation/main/source/docs/publish/start.md
- https://www.hacs.xyz/docs/publish/integration/ — https://raw.githubusercontent.com/hacs/documentation/main/source/docs/publish/integration.md
- https://www.hacs.xyz/docs/publish/include/ — https://raw.githubusercontent.com/hacs/documentation/main/source/docs/publish/include.md
- https://github.com/hacs/default and current `master` README, JSON integration catalog, .github/PULL_REQUEST_TEMPLATE.md and .github/workflows/checks.yml
- https://github.com/hacs/action and official action.yml; https://raw.githubusercontent.com/hacs/integration/main/action/action.py for exact-ref override
- https://developers.home-assistant.io/docs/creating_integration_manifest/ — official developers.home-assistant raw manifest Markdown
- https://github.com/home-assistant/brands and current README
- https://github.com/home-assistant/actions/tree/master/hassfest

Current official refs independently resolved by GitHub commit APIs: hacs/action main `1ebf01c408f29afcb6406bd431bc98fd8cbb15aa`; home-assistant/actions master `9e9565e68f5a70d874202871f4c4064d23814235`; checkout v4 `11d5960a326750d5838078e36cf38b85af677262`; setup-python v5 `a26af69be951a213d495a4c3e4e4022e16d87065`; setup-node v4 `49933ea5288caeca8642d1e84afbd3f7d6820020`. Current default PR template says not to request reviews.

## Remaining Activation

See [submission guide](HACS_SUBMISSION_GUIDE.md): publication is complete; exact-release Marketplace testing remains NOT RUN. Default-catalog submission requires separate authorization. Source push/mirroring, metadata and implementation CI are complete. No acceptance or compatibility claims are inferred from prepared files.

## Public CI Correction

Baseline 63a7271 was mirrored publicly before this correction. Hassfest found the missing http dependency, missing config-entry-only CONFIG_SCHEMA, and unsupported brand/icon.svg. The fixes declare the dependency and native HA validator, retain PNG runtime branding, and move original SVG art to docs/assets. Three focused regressions protect these contracts; package count decreases from 26 to 25.

Read-only diagnosis found git subprocesses waiting in an interactive pager before subsequent edits could run. No active hooks or worktree divergence explained the apparent disappearance. Commands now disable paging and verify persisted diffs. No reset/revert was performed.

Marketplace terminology and fresh-install flow were independently checked against the official HA 2026.11 release source: https://www.home-assistant.io/blog/2026/11/04/release-202611/#welcome-to-the-marketplace and https://www.home-assistant.io/integrations/marketplace/. HA 2026.11+ includes Marketplace, Settings > Marketplace > Add from link for custom repositories, GitHub device sign-in for custom repositories, fresh Install to setup without restart, updates with restart. Older HACS UI is documented only as a historical path, without claiming older ClearHeat compatibility. HACS Action and Hassfest remain their actual CI names.

Local verification on corrected implementation: pytest 9.2.0 (280 passed, 1 pre-existing skip), Ruff 0.17.7, Python 3.12 compileall, Node 22.16.0 (9 passed), actionlint 1.7.12, deterministic 25-file ZIP and SHA-256 verification all passed. No new checks were skipped. The owner subsequently waived environment approval and v* protection for this beta. The agent did not configure those settings; see published-beta evidence above for the actual verification limit.
