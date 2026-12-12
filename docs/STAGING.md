# Disposable Home Assistant migration staging

## Scope and isolation

`scripts/stage_migration.py` exercises the installed Home Assistant implementation, not the unit-test boundary fakes. It creates a new temporary config directory and three separate HA processes. It copies only ClearHeat and the temporary maintenance runner into that directory. It accepts no existing HA URL, credentials or production config. A loopback-only network namespace is mandatory in every phase. No production config is copied and no raw `.storage` file is written. Source fixture data uses HA ConfigEntry, entity registry and Store APIs. Synthetic legacy entries represent current independent room/manager schemas; this is not execution of an old integration binary.

The creation phase uses the native ClearHeat config flow, loads actual platforms, registers source siblings, saves synthetic source Stores, disables target entries, and stops HA. The second process calls the admin-only runner over an authenticated HA WebSocket. A one-shot fault replaces only Store.async_save at the selected target write; all successful writes, snapshot loads, rollback writes and journal persistence use real HA storage. It then verifies dry-run, apply, identical retry, source preservation and target activation. The third process checks restart state preservation. Assertions abort on failures; a subprocess failure propagates a nonzero exit code. Temporary config and synthetic credentials are discarded on exit.

The synthetic TRV is a state-only fixture, with heating control disabled and no boiler or temperature-forwarding bindings. No hardware service implementation is installed. No claim about physical heat delivery follows from this exercise. Browser rendering and the HA entity-address cutover consumer plan are outside this harness.

## Run

Use a disposable user-space environment with Home Assistant and the exact frontend package required by its manifest installed. Bootstrap also explicitly configures Recorder, since Activity depends on it. Stage runtime dependencies before disabling networking. Do not silently substitute dependencies when measuring stock compatibility.

```sh
unshare -Urn sh -c 'ip link set lo up; ip address add 192.0.2.1/32 dev lo; ip link set lo multicast on; CLEARHEAT_ISOLATED=1 /path/to/disposable-venv/bin/python scripts/stage_migration.py'
```

No privileged host package installation is required or authorized by this procedure. The script refuses ordinary host networking. Port 18123 is reachable only inside the new namespace. Confirm filesystem and memory capacity before provisioning a runtime; allow space for HA, frontend archives/extraction and a temporary SQLite database in addition to the host's operating reserve. Remove only assets created for this disposable exercise.

## Intended-version assessment: HA 2026.12.2

PyPI provides HA 2026.12.2 (Python >=3.14.2). User-space CPython 3.14.2, the unmodified HA package and all 104 core dependency packages installed successfully. The exact frontend manifest requirement home-assistant-frontend==20261125.5 installed too; uv pip check reports all 105 installed packages compatible. Unlike the exploratory 2026.2.3 environment, lru-dict 1.4.1 is the actual required core pin here, not a substitution. Package freeze is retained at /tmp/clearheat-stock-freeze.txt.

PASS WITH BOOTSTRAP LIMITATIONS: command 20261212-195547-b6bc10 ran the same three-process harness under /tmp/clearheat-ha-stock-venv/bin/python; all nine migration/address/restart milestones passed in /tmp/clearheat-stock-lifecycle.log. There were no ClearHeat platform errors. However, HA automatically loads additional components whose optional requirements were absent because runtime pip is disabled inside the namespace: ffmpeg, voice_support, analytics, radio_frequency, infrared, conversation and camera reported imports such as haffmpeg, aiohasupervisor, rf_protocols, infrared_protocols, hassil and numpy missing; downstream assist/tts/image processing components consequently failed. Marketplace network feeds were unreachable as expected in the namespace. Thus this is evidence for the exercised ClearHeat entry points on unmodified intended-version core dependencies, not clean whole-HA compatibility.

Attempt to provision exact optional manifest requirements under the installed HA package_constraints.txt failed at pyspeex-noise==1.0.2: setuptools attempted a CPython 3.14 native build and raised `error: [Errno 2] No such file or directory: 'c++'`. Command 20261212-195830-151be6 and full log /tmp/clearheat-stock-bootstrap-deps.log retain the failure. No compiler/host packages were installed and no optional dependency version was substituted. Full optional-bootstrap validation requires a user-space compiler/toolchain or a compatible exact-version wheel. The failed batch installed no additional packages; installed-package compatibility still passes.

Exact retry once a toolchain or exact wheels are available (ordinary provisioning network, outside the isolated runtime):

```sh
/tmp/clearheat-ha-staging-venv/bin/uv pip install --python /tmp/clearheat-ha-stock-venv/bin/python -c /tmp/clearheat-ha-stock-venv/lib/python3.14/site-packages/homeassistant/package_constraints.txt ha-ffmpeg==3.2.2 infrared-protocols==10.9.0 rf-protocols==4.3.0 gazetteer-matcher==1.1.0 hassil==3.13.1 home-assistant-intents==2026.12.1 PyTurboJPEG==1.8.3 av==19.0.2 numpy==2.3.2 pymicro-vad==1.0.1 pyspeex-noise==1.0.2 mutagen==1.48.1 aiohasupervisor==0.11.0
```

Then rerun the documented namespace command with /tmp/clearheat-ha-stock-venv/bin/python, inspect every bootstrap error and rerun dependency checking. Additional optional dependency/native-library requirements may appear; they have not been assumed resolved.

## Native address handover rehearsal: 2026-12-12

`scripts/staging_cutover.py` is a disposable harness helper, not a production runner. The native lifecycle now creates both preset-number siblings through catalog operations and native room reload, giving exactly 12 entity types for one synthetic room. It resets only disposable target Stores to schema-derived pristine data after creating the fixture. The cached source preset map is explicitly reverse-remapped to source entry IDs.

Real entity/area/label registry APIs assign a source area, label, name and icon override, preflight every source/target row and parking address, then park source rows and hand their original addresses to target rows while controllers remain disabled. A Store journal records stable registry row IDs and before/after addresses/metadata before mutations. Collision injection is rejected with all registry rows unchanged. Interruptions after operations 1, 2, 3 and 24 are recovered from freshly loaded journal data; rollback is repeated to check idempotence. A final successful handover and the third HA process verify address ownership, labels, areas, names/icons and all 12 siblings. No entity is deleted to free its address.

PASS: command 20261212-195408-f33a99 completed all lifecycle and address-handling assertions; log /tmp/clearheat-address-cutover.log. Recovery is an injected interruption within the process followed by journal reload, not an OS crash/power-loss test. Cross-Store/registry atomicity, eight-room scale, device metadata, disabled/hidden override variants, recorder-history continuity and physical control are not established. This helper has no production execution entry point.

Native climate defect impact: before commit 77be9ed, actual HA climate registration failed because only native temperature properties were supplied. Sensor/binary platforms could still register while the climate was absent. The compatibility unit/current/target properties fix registration and publish real temperature attributes; the boundary-fake unit suite had not detected this defect.

## Evidence: 2026-12-12

Preparation commit: `fc689a4410a6286a54daf5d39b8bc09603d4ce3d`.

- PASS: native HA bootstrap, actual HTTP server, frontend setup and runner registration were reached in an isolated namespace with no external interfaces.
- PASS: native manager/room config-flow creation, loaded real platforms, climate current/target temperature attributes, source registry sibling creation and target entry disabling. Native climate setup exposed a real integration defect: the entity provided only native-temperature properties although HA requires temperature_unit/current_temperature/target_temperature. Compatibility properties now satisfy that contract while retaining existing callers. Harness corrections include explicit Recorder setup, config_entry= in registry fixture creation, an administrator group and client_id when generating the synthetic refresh token. Earlier bootstrap/loader and authentication failures were harness issues.
- PASS: complete three-process run exited 0. Authenticated WebSocket transfer injected a schedules Store write failure after an earlier target write; real Store snapshots were restored and journal status was rolled_back. Subsequent dry-run/apply/identical retry passed with pending-write counts 4/4/0, and all source Stores remained unchanged. Activation restored manual temperature 20, inertia samples [3, 5] and measurement count 42. A third HA process preserved these values and restored the schedule baseline target 19, consuming schedule_restore normally. Evidence log: /tmp/clearheat-full-lifecycle.log; completed command 20261212-184149-f7eccc.
- PASS: fresh confirmation against committed implementation 77be9ed repeated all five lifecycle PASS milestones; log /tmp/clearheat-confirmation-lifecycle.log, command 20261212-192033-6e7b2a. A second regression run again passed 242 Python tests with 1 skipped. At that checkpoint address handover had not been rehearsed; subsequent sections record completed rehearsal and maintenance. Installation-specific maps remain private.
- Observed log limitation: creating a disabled synthetic legacy ConfigEntry emits an expected heating_manager integration-not-found error because the old binary is deliberately absent. The successful run had no Recorder shutdown timeout or traceback. It validates current-schema synthetic source data, not an installed old integration.
- PASS: existing Python regression suite: 242 passed, 1 skipped. These are boundary-fake tests and remain separate from staging evidence.
- Exploratory runtime: Python 3.13, HA 2026.2.3, frontend 20260128.6, habluetooth 3.49.0 and bluetooth-data-tools 1.28.1. HA pins lru-dict 1.3.0; exploratory execution used wheel-compatible 1.4.1 because the pinned version required unavailable compiler/headers. This dependency mismatch disqualifies stock compatibility claims. This HA version also predates local brand support and production HA 2026.12; it establishes no minimum HA version.
- Resource recovery: the original 9.7 GB filesystem ran out of extraction space. Following owner authorization, the lead expanded the partition/filesystem to 30 GB. The rebuilt disposable runtime leaves about 19 GB free; available RAM remains above 3 GB. The dependency/runtime rebuild completed without privileged host package installation. The local documentation-range address and multicast flag in the command apply only to the isolated namespace's loopback interface and allow HA network discovery initialization without external networking.

## Validated maintenance lifecycle

The temporary `scripts/migration_runner` now includes administrator-only read-only snapshots and opt-in native preparation, Store transfer, journaled entity/device handover and inverse rollback. Writes require `allow_writes: true`; normal ClearHeat installation does not include this runner. Preparation preserves complete entry data/options while excluding obsolete manager creation fields from the native creation form. A reloading guard inhibits actuator commands during target preparation.

Isolated HA 2026.12.2 validation passes eleven lifecycle checkpoints, including collision rejection, interrupted handover recovery, entity options and device metadata, separate-process restart, and native preparation/retry without actuator service calls. The sensor precision fixture uses matching source/target platform options so HA's automatic precision normalization is exercised consistently. Existing tests pass: 242 passed, one skipped.

Production cutover and a subsequent clean restart were verified: nine new entries loaded, nine old entries disabled/unloaded, all 96 addresses and metadata preserved, eight devices' areas/labels preserved, and all 16 preset values unchanged. Room desired state and learned inertia survived; measurement counts continued increasing. Real upstream temperature sensors recovered naturally after startup and room climates resumed automatically. Native options flows opened/cancelled without changing settings. The existing dashboard and four heating consumers retained operational configuration and enabled states. Boiler and physical valve reports agreed with the no-demand decision.

The temporary runner and YAML stanza were removed, configuration validation passed, and another restart confirmed real sensor recovery and that the temporary API was absent. Private snapshots, mapping and inverse rollback journals are retained in protected owner backup storage; old integration code, disabled entries and source Stores remain intact. Recorder archive inclusion was verified in the full backup; historical UI continuity, power-loss atomicity and external consumer scopes are not established by these checks. No full restore, push, tag or release occurred.

Public delivery is through https://github.com/illmouse/hass-clear-heat, maintained by @illmouse. A supported minimum HA version remains unestablished.
