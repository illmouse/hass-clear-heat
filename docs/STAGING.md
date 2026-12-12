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

## Evidence: 2026-12-12

Preparation commit: `fc689a4410a6286a54daf5d39b8bc09603d4ce3d`.

- PASS: native HA bootstrap, actual HTTP server, frontend setup and runner registration were reached in an isolated namespace with no external interfaces.
- PASS: native manager/room config-flow creation, loaded real platforms, climate current/target temperature attributes, source registry sibling creation and target entry disabling. Native climate setup exposed a real integration defect: the entity provided only native-temperature properties although HA requires temperature_unit/current_temperature/target_temperature. Compatibility properties now satisfy that contract while retaining existing callers. Harness corrections include explicit Recorder setup, config_entry= in registry fixture creation, an administrator group and client_id when generating the synthetic refresh token. Earlier bootstrap/loader and authentication failures were harness issues.
- PASS: complete three-process run exited 0. Authenticated WebSocket transfer injected a schedules Store write failure after an earlier target write; real Store snapshots were restored and journal status was rolled_back. Subsequent dry-run/apply/identical retry passed with pending-write counts 4/4/0, and all source Stores remained unchanged. Activation restored manual temperature 20, inertia samples [3, 5] and measurement count 42. A third HA process preserved these values and restored the schedule baseline target 19, consuming schedule_restore normally. Evidence log: /tmp/clearheat-full-lifecycle.log; completed command 20261212-184149-f7eccc.
- PASS: fresh confirmation against committed implementation 77be9ed repeated all five lifecycle PASS milestones; log /tmp/clearheat-confirmation-lifecycle.log, command 20261212-192033-6e7b2a. A second regression run again passed 242 Python tests with 1 skipped. Concrete source identity/consumer map and recovery checkpoints are in IDENTITY_MIGRATION.md; address handover remains unrehearsed.
- Observed log limitation: creating a disabled synthetic legacy ConfigEntry emits an expected heating_manager integration-not-found error because the old binary is deliberately absent. The successful run had no Recorder shutdown timeout or traceback. It validates current-schema synthetic source data, not an installed old integration.
- PASS: existing Python regression suite: 242 passed, 1 skipped. These are boundary-fake tests and remain separate from staging evidence.
- Exploratory runtime: Python 3.13, HA 2026.2.3, frontend 20260128.6, habluetooth 3.49.0 and bluetooth-data-tools 1.28.1. HA pins lru-dict 1.3.0; exploratory execution used wheel-compatible 1.4.1 because the pinned version required unavailable compiler/headers. This dependency mismatch disqualifies stock compatibility claims. This HA version also predates local brand support and production HA 2026.12; it establishes no minimum HA version.
- Resource recovery: the original 9.7 GB filesystem ran out of extraction space. Following owner authorization, the lead expanded the partition/filesystem to 30 GB. The rebuilt disposable runtime leaves about 19 GB free; available RAM remains above 3 GB. The dependency/runtime rebuild completed without privileged host package installation. The local documentation-range address and multicast flag in the command apply only to the isolated namespace's loopback interface and allow HA network discovery initialization without external networking.

Production migration remains blocked on completed runtime tests against the intended HA/dependency set, the separate complete consumer audit, approved backup/recovery and cutover maps, and owner-approved production execution. Public GitHub destination/codeowner and supported minimum HA version remain unresolved publication decisions.
