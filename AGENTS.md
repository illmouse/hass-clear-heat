# Agent Guide

ClearHeat is a Home Assistant custom integration for transparent room heating decisions, shared presets, and coordinated boiler control over existing TRVs. Prefer explicit, inspectable behavior over opaque operating modes.

## Documentation

- [README](README.md): motivation, architecture, behavior, installation, and current limitations.
- [Development guide](llm_wiki/development.md): source navigation, maintenance invariants, and verification.
- [Release process](llm_wiki/release.md): approved versioning, changelog, and publication rules.

## Working Rules

- Inspect the working tree and applicable instructions before editing; preserve existing changes and untracked files.
- Keep runtime behavior, HA climate semantics, persistence, diagnostics, and translations consistent.
- Use the development guide to select checks; report what was actually verified.
- Treat commits, releases, and deployment as separate actions requiring the user's request. Follow the approved release process; approval of conventions does not authorize publishing a release.
