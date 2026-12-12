# Disposable Home Assistant migration staging

## Scope and isolation

`scripts/stage_migration.py` exercises the installed Home Assistant implementation, not the unit-test boundary fakes. It creates a new temporary config directory and three separate HA processes. It copies only ClearHeat and the temporary maintenance runner into that directory. It accepts no existing HA URL, credentials or production config. A loopback-only network namespace is mandatory in every phase. No production config is copied and no raw `.storage` file is written. Source fixture data uses HA ConfigEntry, entity registry and Store APIs. Synthetic legacy entries represent current independent room/manager schemas; this is not execution of an old integration binary.

The creation phase uses the native ClearHeat config flow, loads actual platforms, registers source siblings, saves synthetic source Stores, disables target entries, and stops HA. The second process calls the admin-only runner over an authenticated HA WebSocket. A one-shot fault replaces only Store.async_save at the selected target write; all successful writes, snapshot loads, rollback writes and journal persistence use real HA storage. It then verifies dry-run, apply, identical retry, source preservation and target activation. The third process checks restart state preservation. Assertions abort on failures; a subprocess failure propagates a nonzero exit code. Temporary config and synthetic credentials are discarded on exit.

The synthetic TRV is a state-only fixture, with heating control disabled and no boiler or temperature-forwarding bindings. No hardware service implementation is installed. No claim about physical heat delivery follows from this exercise. Browser rendering and the HA entity-address cutover consumer plan are outside this harness.

## Run

Use a disposable user-space environment with Home Assistant and the exact frontend package required by its manifest installed. Bootstrap also explicitly configures Recorder, since Activity depends on it. Stage runtime dependencies before disabling networking. Do not silently substitute dependencies when measuring stock compatibility.

```sh
unshare -Urn sh -c 'ip link set lo up; CLEARHEAT_ISOLATED=1 /path/to/disposable-venv/bin/python scripts/stage_migration.py'
```

No privileged host package installation is required or authorized by this procedure. The script refuses ordinary host networking. Port 18123 is reachable only inside the new namespace. Confirm filesystem and memory capacity before provisioning a runtime; allow space for HA, frontend archives/extraction and a temporary SQLite database in addition to the host's operating reserve. Remove only assets created for this disposable exercise.

## Evidence: 2026-12-12

Preparation commit: `fc689a4410a6286a54daf5d39b8bc09603d4ce3d`.

- PASS: native HA bootstrap, actual HTTP server, frontend setup and runner registration were reached in an isolated namespace with no external interfaces.
- FAILED: full lifecycle attempt stopped before ClearHeat entry creation. HA's lazy Recorder setup raised `KeyError: recorder` because the harness omitted explicit Recorder bootstrap configuration. The harness now includes `recorder: {}` in all phases; that correction has not yet been rerun. Earlier bootstrap-signature and loader-initialization errors were harness issues, not integration findings.
- NOT RUN to completion: native manager/room entry creation, disabled/unloaded transfer, authenticated migration dry-run/apply/retry, fault-injected rollback, activation and separate-process restart preservation. Assertions for those stages are executable but are not evidence of success.
- PASS: existing Python regression suite: 242 passed, 1 skipped. These are boundary-fake tests and remain separate from staging evidence.
- Exploratory runtime: Python 3.13, HA 2026.2.3, frontend 20260128.6, habluetooth 3.49.0 and bluetooth-data-tools 1.28.1. HA pins lru-dict 1.3.0; exploratory execution used wheel-compatible 1.4.1 because the pinned version required unavailable compiler/headers. This dependency mismatch disqualifies stock compatibility claims. This HA version also predates local brand support and production HA 2026.12; it establishes no minimum HA version.
- Resource blocker: original 9.7 GB filesystem ran out of extraction space. Only this exercise's superseded venv/cache/partial downloads were removed. The owner expanded the block device to 30 GB, but at the last check the partition/filesystem remained 9.9/9.7 GB with 929 MB available. No filesystem resize was attempted. Actual staging is paused until comfortable filesystem reserve exists. Disposable HA/frontend runtimes were removed; small logs and repository artifacts remain.

Production migration remains blocked on completed runtime tests against the intended HA/dependency set, the separate complete consumer audit, approved backup/recovery and cutover maps, and owner-approved production execution. Public GitHub destination/codeowner and supported minimum HA version remain unresolved publication decisions.
