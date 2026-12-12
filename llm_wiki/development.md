# Development Guide For Agents

Read the [README](../README.md) first for purpose, architecture, user-visible behavior, and limitations. This guide focuses on changing the implementation without losing those contracts. Source code is authoritative when documentation disagrees; resolve discrepancies rather than copying stale descriptions.

## Source Navigation

All integration code is under `custom_components/clear_heat/`:

| Change | Start here |
| --- | --- |
| Room command, target, preset, forwarding, or reconciliation | `manager.py`, `climate.py` |
| Temperature thresholds and hysteresis memory | `control.py` |
| Boiler aggregation, shared catalog, multi-room operations | `catalog.py` |
| Learned residual rise and adaptive stopping | `thermal.py`, then its callers in `manager.py` and `catalog.py` |
| Entry lifecycle, startup, options reload | `__init__.py`, `config_flow.py` |
| Native options or validation | `config_flow.py`, `models.py`, `strings.json`, `translations/en.json`, `translations/ru.json` |
| Entity diagnostics | `climate.py`, `sensor.py`, `binary_sensor.py`, `number.py` |
| Activities and legacy history queries | `history.py` and publishers in `manager.py`/`catalog.py` |
| Shared preset options | `config_flow.py`, then coordinator catalog APIs in `catalog.py` |
| Legacy archive WebSocket access | `websocket.py`, `history.py` |

Use `rg` to locate current callers before changing a shared method. Read the normal HA entry point as well as a pure helper: correctness in `control.py` alone does not establish correct boiler behavior.

## Contracts To Preserve

### Room identity and state

- Each room has an independent config entry, device, and Store. Identity follows entry ID, not display name.
- The management entry and room runtime have distinct lifecycles. Rooms can use cached presets without a loaded management entry.
- Persist mode, target, remembered manual target, preset selection, and cached catalog consistently. Do not substitute current preset temperature for remembered manual temperature.
- Use HA configuration flows and Store APIs; do not make direct `.storage` edits part of normal operation.

### Native options and shared presets

- Room options run a single draft wizard: basic bindings/name, human-labeled preset temperatures, then advanced controls and final save. Merge edits with existing data/options, preserve nonedited fields and legacy `temperature_input`, and validate the combined configuration. Missing optional fields on the edited page clear those bindings.
- Room preset editing changes only that room's catalog temperature and can add its value to an existing shared preset. Management options provide boiler settings, a shared preset list with create/rename/delete, and apply-to-all or named selection.
- Use coordinator catalog APIs; retain the captured revision for wizard/administration writes. Number entities use atomic single-room mutations against the latest catalog under its lock. New presets receive 18 C in every configured room. Creation must not persist a draft before the final form is saved.
- Catalog-only operations complete without saving an options entry or triggering its reload listener. A missing management entry prevents catalog edits without changing room caches.
- Keep preset keys stable across renames, require deletion confirmation, and report per-room application failures without rolling back successful commands.
- Configuration uses native HA flows. The custom sidebar panel and its administrative mutation endpoints are removed; `websocket.py` registers only read-only legacy history access.

### Climate and physical devices

- Preserve the standard `heat`/`off` climate contract and string `none` for manual mode. Changing target/preset must not implicitly turn an off room on.
- Targets are not sent to physical TRVs while off; some devices implicitly turn on when receiving a target. Temperature forwarding is independent and can continue while off.
- Internal room temperatures are Celsius. Sensor/input units and outgoing HA climate service units require deliberate conversion.
- Temperature input, valve opening, and accuracy are different bindings. Do not infer mappings or use calibration as external temperature input.
- Distinguish climate availability from control usability and temperature validity. An available climate entity does not guarantee a usable reading or every required actuator.

### Heating and observation

- Keep hysteresis demand memory distinct from permission to heat. Missing temperature preserves the former and forbids the latter. Boiler eligibility must use permission and control usability, not demand alone.
- `off` clears demand. Opportunistic participation never creates an independent boiler request and follows the configured relay's observed `on` state.
- Preserve startup and normal options-reload coordination; a temporary unload is not a deliberate request to end heating.
- Estimation and adaptive stopping are separate options. Observation alone must not alter the threshold. Adaptive stopping needs its latch and fixed-delta fallback.
- Report requested permission, service-call success, reported device action, and physical heat delivery as distinct concepts. Do not claim physical confirmation from `command_status: sent`.
- New native activity messages are not a complete structured audit archive. The history endpoint reads legacy records only; decision UUIDs do not imply retrievable command payloads.

## Persistence And Concurrency

- The coordinator alone writes the catalog Store. Keep revision comparison, durable save, publication, and ordered propagation serialized. Failed catalog storage must not publish a new revision. A room-cache failure after a successful catalog commit must preserve that commit, expose the room error, and permit retry.
- Desired room changes flush before physical commands. On save failure, restore the previous persisted state; advance `_persisted` only after successful storage. Include cached revisions, demand, thermal state, and adaptive latch in rollback reasoning.
- Control evaluation can run with a room lock held. `async_evaluate_control()` must not acquire room locks: reconciliation and catalog propagation can otherwise deadlock.
- Options-reload gating is a counter released through `finally`. Overlapping reloads remain gated until the last completes, including failures.
- Restore learned completed-cycle statistics, not live samples, coast phases, or predictions. Source changes invalidate source-specific learning. Retries and attribute-only changes must not fabricate fresh temperature samples.

## Verification

From the repository root, with `pytest` and `ruff` available:

```sh
pytest -q --color=no
ruff check custom_components/clear_heat tests
git --no-pager diff --check
python -m compileall -q custom_components/clear_heat
```

Check the output and exit status. Use focused tests during edits, then run the full suite for changes crossing room, catalog, or lifecycle boundaries. Python tests use small HA boundary fakes; passing them does not establish live HA or hardware correctness. Do not describe native form rendering or device behavior as verified unless that path was exercised.

For user-visible options, keep `strings.json` and both translation files aligned. Update README when behavior changes. Prefer focused regression coverage for bugs involving recovery, restart, or partial failure.

### Test Map

| Test | Main responsibility |
| --- | --- |
| `tests/test_backend.py` | Shared HA fake; presets/manual targets, cached state, revisions, separate stores, validation, units, partial failures, persistence retry. |
| `tests/test_control.py` | Reconciliation, thresholds, opportunistic behavior, controls/boiler commands, errors/retries, context, and deadlock regression. Provides shared runtime helpers. |
| `tests/test_demand_recovery.py` | Missing-temperature memory, heating inhibition, recovery, explicit-stop precedence. |
| `tests/test_boiler_lifecycle.py` | Startup, overlapping options reloads and failure paths, genuine room removal. |
| `tests/test_thermal.py` | Trend/learning, phase separation, sparse/fresh samples, persistence, source changes, adaptive latch/fallback, observation only. |
| `tests/test_adaptive_options.py` | Prerequisites, normalization, observation-only settings, offset validation. |
| `tests/test_history.py` | Native activities, UUID/context, validation, concurrent legacy loading, detached pagination, read-only archive. |
| `tests/test_translations.py` | Explicit field/help expectations and source/English parity. Update expected field lists when changing forms. |
| `tests/test_native_options.py` | Actual OptionsFlow methods with HA/selector boundary fakes; menu separation, partial option preservation, legacy input handling, room preset edits, revision conflicts, final-save creation, delete confirmation, and unavailable management entry. |
| `tests/test_panel_removal.py` | Panel assets/hooks removed; only the legacy history WebSocket endpoint remains registered. |

Python tests do not establish full module setup, real HA selector/schema compatibility, WebSocket authentication, Recorder persistence, filesystem durability, or device behavior. Some options/lifecycle functions are extracted using AST and tested separately. The concurrency test covers a specific interleaving, not exhaustive races or cancellation.

The native-flow help extension is registered in `frontend.py`; `frontend/flow-help.js` scopes render hooks to the owning `step-flow-form` config handler or options entry domain. Run `node --test tests/test_flow_help.cjs` for dependency-free scope regressions and `tests/test_frontend.py` for asset registration. The extension relies on HA internal form rendering and the Lit TemplateResult contract; verify compatibility when HA changes. There are no custom-panel tests or JSDOM requirements. Verify native room and management forms in a running HA instance separately when authorized: menu labels, field help, defaults, cancellation, validation errors, preset operations, and per-room application results.

## Version And Delivery Facts

The integration version is in [`manifest.json`](../custom_components/clear_heat/manifest.json); [`hacs.json`](../hacs.json) contains HACS metadata. This is a custom integration installed by copying its component directory and restarting HA, not a container application.

Follow the owner-approved [release process](release.md): SemVer, `vX.Y.Z` tags, manual manifest updates, and [Keep a Changelog](../CHANGELOG.md). Release publication requires approval of the specific release. GitHub HACS/Hassfest and regression workflows plus local packaging tooling are prepared; the tag-triggered publication workflow reuses these checks; do not infer remote release state from local tags alone.

Do not introduce container build/publishing workflows from generic templates. Do not add a version bump just for agent documentation. Live installation and heating tests require an explicit deployment request; keep installation-specific hosts, credentials, backups, and device IDs out of generic agent guidance.
