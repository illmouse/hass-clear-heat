# HACS publication report

Verified 2026-12-12. Local preparation is implemented; publication is blocked.

## Scope and identity

- Repository: local `hass-clear-heat`; branch `room-settings-form`; baseline HEAD `72014f6a35f0acbb9d35dc075729edab2216ed03`. These results apply to the uncommitted working tree, not the baseline commit alone. All initial dirty work was preserved.
- Domain: `clear_heat`; current display name: ClearHeat. Owner approved ClearHeat and technical namespace clear_heat. The canonical package and source/test namespaces are renamed; no production identity was changed. Original graphite/amber radiator-control artwork is included as icon.svg, icon.png (256x256) and icon@2x.png (512x512).
- Owner approved manifest `0.6.0-beta.1`, tag convention `v0.6.0-beta.1`, subsequent `beta.N`, then stable `0.6.0`. Manifest and local release policy now reflect that approval. No tag or Release was created.
- Owner intends public delivery through mirroring. Public GitHub destination, GitHub codeowner identity and public default branch are not confirmed. No mirror was configured. Existing manifest links/codeowner are retained pending those values, and are not represented as public-ready.
- Existing MIT LICENSE is preserved. GitHub license detection remains unverified.

## Implemented files

- `.github/workflows/validate.yml`: independent HACS and Hassfest jobs on push, PR, weekly schedule and manual dispatch, read-only contents permission, no ignore or continue-on-error.
- `.github/workflows/tests.yml`: Python fake-boundary suite, Ruff, compile, Node regressions, whitespace and manual ZIP checks.
- `scripts/package_release.py`, `tests/test_release_package.py`: deterministic manual-install ZIP, complete component tree and assets, JSON checks, tag/version agreement, cache exclusion, symlink rejection, ZIP integrity and negative tests. HACS still uses its default component-directory download; zip_release is not enabled.
- `custom_components/clear_heat/errors.py`, `manager.py`, `catalog.py`, `scheduler.py`, `websocket.py`: scoped safe error categories at outward diagnostic boundaries.
- `tests/test_safe_errors.py`, `tests/test_scheduler.py`: synthetic-secret regressions and expected safe scheduler error category.
- `hacs.json`: remove unsupported minimum claim and unnecessary optional fields; keep name only.
- `custom_components/clear_heat/manifest.json`, `llm_wiki/release.md`: approved beta version/convention.
- `README.md`, `CHANGELOG.md`, `llm_wiki/development.md`, this report and submission guide: compatibility, legacy breaking upgrade, scheduling, languages and publication status.

## Requirements and evidence

| Requirement | Status | Evidence / remaining verification |
| --- | --- | --- |
| One distributed integration and local runtime assets | PASS | Component tree and packaging tests; frontend JS/translations included. |
| Local HACS manifest | PASS | Name-only JSON; no invented minimum or country restrictions. Official HACS execution still required. |
| Manifest public links and actual GitHub codeowner | BLOCKED | Owner must confirm public mirror and identity, then update documentation/issue_tracker/codeowners. |
| Public repository, description, topics, Issues, submitter eligibility | BLOCKED | Inspect confirmed GitHub mirror settings and ownership/contribution evidence. |
| HACS workflow prepared | PASS | Official action ref resolved from main on verification date; no ignored checks. |
| Hassfest workflow prepared | PASS | Official standalone action ref resolved from master. |
| HACS and Hassfest execution | NOT RUN | No public run URLs exist; run both on mirrored reviewed code and record successful job URLs. |
| MIT license text | PASS | Existing file unchanged; recognition by GitHub NOT RUN. |
| Brand assets | PASS | Original local SVG and 256/512 PNG artwork generated from owned geometry; public HACS validation and live icon rendering remain NOT RUN. |
| Core domain conflict, including next release | NOT RUN | Official next.home-assistant.io/integrations.json returned 403. Recheck through the catalog check; no conflict-free claim made. |
| Python regression suite | PASS | pytest 9.2.0 on Python 3.13.5: 242 passed, 1 skipped. Skip remains a separate unexecuted path; see command below. |
| Ruff | PASS | Ruff 0.17.7: all checks passed for component/tests/scripts. |
| Compile | PASS | Python 3.12.16 compileall for component/scripts. |
| Node regression suite | PASS | Existing /tmp/node-v22.16.0-linux-x64/bin/node v22.16.0: 9 passed, 0 skipped. PATH and common version-manager locations were checked before finding existing binary. |
| Whitespace | PASS | git diff --check exited 0. |
| Packaging | PASS | 3 archive regressions within pytest; CLI produced and integrity-checked /tmp/hass-clear-heat.zip with 26 runtime files before final docs review. This is a local manual-install archive, not a published asset. |
| Tested HA minimum | NOT RUN | Previous 2025.1.0 claim removed; no live HA matrix was run. |
| Live install / device smoke test | NOT RUN | No production HA interaction; authorized test-instance procedure is in guide. |
| Published GitHub Release | BLOCKED | Identity, branding, successful checks and release-specific approval required. |
| Default catalog / brands PR | NOT RUN | No submission made. Local branding can satisfy current rule without a brands PR. Exact existing PR search remains identity-dependent. |

Commands actually used (local tools were outside PATH):

```sh
/home/bastion/.local/bin/pytest -q --color=no
/home/bastion/.local/bin/ruff check custom_components/clear_heat tests scripts
/tmp/node-v22.16.0-linux-x64/bin/node --test tests/test_flow_help.cjs
python -m compileall -q custom_components/clear_heat scripts
git --no-pager diff --check
python scripts/package_release.py --output /tmp/hass-clear-heat.zip --tag v0.6.0-beta.1
```

The first changed-suite run had two expected-message failures for scheduler storage errors; the expectation was updated to the safe category and the complete suite rerun successfully. Initial command/environment mistakes were corrected; they are not counted as successful validation.

## Security and diagnostic scope

Service exceptions from other integrations can contain sensitive URLs or credentials. Public room errors, command-history records, boiler Activities, multi-room results, scheduler errors and the legacy history error response now retain only explicit local validation reasons or bounded categories. Entity IDs, operation names, command IDs and decision context remain available. Existing rollback, retry and partial-success behavior is preserved. Synthetic sentinel tests cover room service and emergency-stop failures, temperature forwarding, boiler activity, multi-room errors and WebSocket responses. Known local temperature validation and cursor errors remain useful. Scheduler rollback tests still verify state consistency with the safe category.

The integration has no own HTTP client, token entry form or external authentication flow; it delegates physical operations to HA services. No disabled TLS checks or per-request sessions were found in this scoped review. Existing config-flow errors already use an explicit allowlist. Unexpected exceptions retain their existing propagation to HA; this change does not claim global redaction of third-party logs, previously stored legacy history, or arbitrary errors outside these boundaries. Mock tests do not establish device security or physical heating behavior.

## Compatibility evidence

`StaticPathConfig` / `async_register_static_paths` are officially documented in the 2024-06-18 developer announcement. That proves API availability in current guidance, not full compatibility with a chosen old release. Native flow sections and schedule.get_schedule are used; frontend code hooks internal step-flow-form/ha-form/Lit contracts. Current source existence does not establish their earliest compatible release. Official local brand support starts at HA 2026.3; that is an asset feature floor only. No HA version minimum is inferred from this evidence. Establish a minimum with real setup, native forms, schedules, reload/restart and device checks on the oldest supported candidate and current HA, then add hacs.json homeassistant. Omitting the optional key must not be read as support for all historical HA versions.

## Sources checked on verification date

- https://www.hacs.xyz/docs/publish/start/
- https://www.hacs.xyz/docs/publish/integration/
- https://www.hacs.xyz/docs/publish/include/
- https://github.com/hacs/default (default branch master, integration is a sorted JSON array)
- https://github.com/hacs/default/blob/master/.github/PULL_REQUEST_TEMPLATE.md
- https://github.com/hacs/default/blob/master/integration
- https://github.com/hacs/default/blob/master/.github/workflows/checks.yml
- https://github.com/hacs/default/blob/master/scripts/check/core_domain_conflict.py
- https://github.com/hacs/action and official action.yml
- https://www.hacs.xyz/docs/publish/action/ (HTML 403; official raw documentation fetched instead at https://raw.githubusercontent.com/hacs/documentation/main/source/docs/publish/action.md)
- https://github.com/home-assistant/actions#hassfest
- https://developers.home-assistant.io/docs/creating_integration_manifest/ and https://developers.home-assistant.io/docs/creating_integration_file_structure/ (HTML 403; official developers.home-assistant raw Markdown read instead)
- https://developers.home-assistant.io/docs/core/integration/brand_images/ (official raw Markdown read)
- https://github.com/home-assistant/brands
- https://contributors.home-assistant.io/blog/2026/02/24/brands-proxy-api/
- https://developers.home-assistant.io/blog/2024/06/18/async_register_static_paths
- https://developers.home-assistant.io/docs/data_entry_flow_index/
- https://github.com/home-assistant/frontend/blob/dev/src/dialogs/config-flow/step-flow-form.ts

Official default root CONTRIBUTING.md returned 404; repository README, current PR template and catalog workflows were read instead. Current template explicitly says not to request reviews; follow that rule rather than generic review-request advice. No fixed PR title convention was specified in the template. Use the clear title prepared in the guide and recheck template changes at submission.

Pinned action refs verified through GitHub commit APIs: hacs/action main 1ebf01c408f29afcb6406bd431bc98fd8cbb15aa; home-assistant/actions master 9e9565e68f5a70d874202871f4c4064d23814235; checkout v4 11d5960a326750d5838078e36cf38b85af677262; setup-python v5 a26af69be951a213d495a4c3e4e4022e16d87065; setup-node v4 49933ea5288caeca8642d1e84afbd3f7d6820020. Upstream Docker-based actions can still reference moving images; these local pins do not claim container digest reproducibility.

## Remaining blockers

Confirm public GitHub mirror/codeowner; replace manifest links; complete authorized identity/consumer migration staging; establish HA compatibility; mirror reviewed code only after authorization; obtain real HACS/Hassfest runs; publish specifically authorized prerelease; test that release in authorized HA; complete current default-store template with actual evidence links. No commits, pushes, tags, publication, mirror configuration, Gitea issues or production HA changes occurred. The lead renamed the existing private Gitea repository to home/hass-clear-heat; local directory is now /home/bastion/git/hass-clear-heat and origin was verified over SSH.

## ClearHeat identity preparation

The sole distributed component is now custom_components/clear_heat; old heating_manager source is not shipped. ClearHeat domain, device identifiers, unique IDs, Store keys, WebSocket history command, frontend hooks and translation namespaces are canonical. Old namespace references remain only in the explicit migration tool, its tests and migration documentation. Original procedural artwork uses no external images/fonts and remains under the existing project MIT license. scripts/render_brand.py reproduces PNGs; icon.svg is editable source.

Migration tooling and tests are outside the release component: scripts/migration_runner provides an admin-only dry-run/apply endpoint backed by HA Store/registry APIs, complete entry/sibling maps, disabled/unloaded checks, all-write preflight, conflict refusal and identical-write retry. No raw internal storage edits or source deletion occur. Production migration remains BLOCKED: consumer inventory is incomplete and intended-version/dependency validation remains pending. Disposable real HA 2026.2.3 staging now passes native-flow creation, authenticated runner rollback/dry-run/apply/retry, target activation and a separate-process restart using current-schema synthetic sources. The exploratory runtime substitutes lru-dict 1.4.1 for HA's pinned 1.3.0, so it establishes no stock-version compatibility; see STAGING.md for full evidence and limits. Initialized pristine target Stores are supported through exact schema checks, durable target snapshots, mapping fingerprint and rollback; customized/learned targets remain rejected. See IDENTITY_MIGRATION.md for the exact contract, staged runner instructions, old/new namespace mapping and remaining test-instance dependency. Live inventory supplied by a separate read-only specialist is partial, not runtime verification of this code.
