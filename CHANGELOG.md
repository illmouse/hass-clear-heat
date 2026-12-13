# Changelog

Notable changes are documented using [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

This changelog starts with the documentation work below. Earlier development and deployment history has not been reconstructed. See the [release process](llm_wiki/release.md) for version and publication rules.

## [Unreleased]

## [1.0.1] - 2026-12-13

### Fixed

- Keep room decision indicators stable during normal recalculation while publishing complete updated decisions.

## [1.0.0] - 2026-12-13

### Added

- Room binary sensors show the latest completed boiler request and opportunistic heating decisions.

### Fixed

- Preserve manual temperature changes across midnight and interruptions in a continuous schedule window.
- Wait up to 60 seconds for startup control bindings before normal safety handling, avoiding premature thermostat shutdown while devices restore.

### Upgrade notes

- Legacy combined entries have no automatic migration; review the migration and safety guidance in the README.

## [0.6.0-beta.1] - 2026-12-12

### Added

- Gated tag-triggered GitHub Release creation, shared validation jobs, exact changelog notes and archive SHA-256 checksums.
- GitHub HACS and Hassfest validation, local Python/JavaScript regression CI, deterministic manual-install release ZIP tooling, packaging checks and synthetic-secret regression coverage.
- Native schedule-helper bindings to shared presets, baseline restoration, conflict diagnostics and English/Russian configuration translations (existing unreleased implementation).
- Publication report and submission guide with draft beta release notes and verified public identity and pending publication checks.

- Agent entry point and development guide covering source navigation, maintenance contracts, persistence/concurrency invariants, and verification.
- Native room options split into basic settings, advanced control settings, and per-room shared preset temperatures; management options provide boiler settings and preset create/edit/rename/delete/apply.
- Documented release conventions: SemVer, `vX.Y.Z` tags, manual manifest version updates, and Keep a Changelog.

### Changed

- Align field help with the outer left edge of native ClearHeat configuration/options fields using a scoped HA frontend extension.
- Reworked README to explain project motivation, current architecture, heating decisions, capabilities, diagnostics, installation, and limitations.
- Clarified room versus physical TRV HVAC actions and the remaining minimum hardware hysteresis in README and English/Russian parameter help; control behavior is unchanged.
- Updated configuration instructions, architecture, source/test maps, and verification guidance for native HA menus.

### Security

- Limit provider exception messages at room control, temperature forwarding, boiler, multi-room preset, scheduler and legacy history API boundaries to known local reasons or bounded categories; retain entity and operation context without exposing sensitive URLs or credentials.

### Removed

- Unverified HA minimum `2025.1.0` from HACS metadata; a tested minimum remains to be established.

- Separate ClearHeat sidebar panel and its configuration/preset WebSocket endpoints. Use native options for configuration and presets, climate services for room commands, and HA entities/Activities for status and history. The read-only legacy history endpoint remains.

### Upgrade notes

- **Breaking:** old combined config entries without current room/manager kinds cannot load and have no automatic migration. Back up HA and record bindings, presets and consumers before recreating individual room entries and a management entry; see README for recovery and test-first instructions.
- Schedule bindings use existing native schedule helpers; disable equivalent external preset automations to avoid competing writers. Room/boiler activities are English and schedule activities are Russian, independent of UI language.
- Owner approved the next beta identifier `0.6.0-beta.1`, subsequent `beta.N`, then stable `0.6.0`. The dated section is prepared release notes, not evidence of publication.

- Owner selected ClearHeat and clear_heat technical identity before public release; canonical package, entity unique IDs/device namespace, Store keys, frontend and tests are renamed. Original local graphite/amber radiator-control SVG/PNG assets are included. A separate guarded migration runner and design are prepared; owner-authorized production migration on HA 2026.12.2 completed; the runner was removed and its API verified absent after restart. No automatic cross-domain compatibility is claimed.
