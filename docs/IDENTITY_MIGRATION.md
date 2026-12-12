# ClearHeat identity migration design and owner-run tooling

## Status

Local canonical package is `custom_components/clear_heat`, display name ClearHeat, version 0.6.0-beta.1. No legacy runtime shim ships. The Gitea repository was renamed by the lead to `home/hass-clear-heat`; public GitHub mirror is https://github.com/illmouse/hass-clear-heat. Owner-authorized production migration on HA 2026.12.2 completed on 2026-12-12: nine new entries loaded, nine old entries disabled/unloaded, 96 entity addresses and metadata preserved, eight room devices preserved area/label assignments, and 16 preset values unchanged. Real sensors recovered after restart. The temporary runner was removed and its API was absent after a validated restart. Private recovery journals remain with the owner. This is installation-specific evidence, not an automatic migration guarantee.


## Exact identity contract

| Surface | Old | New |
| --- | --- | --- |
| Integration/config-entry domain | heating_manager | clear_heat |
| Climate unique_id | heating_manager_ENTRY | clear_heat_NEWENTRY |
| Diagnostic sensor unique_id | heating_manager_ENTRY_KEY | clear_heat_NEWENTRY_KEY |
| Opening binary unique_id | heating_manager_ENTRY_window_open | clear_heat_NEWENTRY_window_open |
| Preset number unique_id | heating_manager_ENTRY_preset_KEY | clear_heat_NEWENTRY_preset_KEY |
| Device identifier | (heating_manager, ENTRY) | (clear_heat, NEWENTRY) |
| Store v1 catalog | heating_manager.catalog | clear_heat.catalog |
| Store v1 schedules | heating_manager.schedules | clear_heat.schedules |
| Store v1 room runtime | heating_manager.room.ENTRY | clear_heat.room.NEWENTRY |
| Store v1 history archive | heating_manager.history | clear_heat.history |
| JS path / symbol / help marker | heating_manager namespace | clear_heat namespace |
| Read-only history command | heating_manager/history | clear_heat/history |

`ENTRY` and `NEWENTRY` are explicit old/new config-entry IDs, never inferred from room names. Config flow remains VERSION 2. Manager config unique_id remains `manager` within its new domain; room creation currently has no config-entry unique_id. Preset keys remain stable, including `night` and existing generated IDs. Catalog and room-cache preset temperature maps reference entry IDs and must be remapped. Schedule binding IDs, helper entity IDs, preset keys, physical TRV/sensor/number/boiler bindings and temperature-source identities are preserved. Room Store desired state, cached catalog/revision, thermal learned cycles/measurement counts and schedule baseline must all be copied with exact reference mapping. Legacy archive references are remapped only on exact IDs; source archive remains intact.

HA entity IDs are user-facing addresses, separate from integration domain/unique_id. The read-only live inventory reports 96 entities in eight room devices, 12 siblings per room: one climate, eight sensors, one binary sensor and two preset numbers. None of the entity IDs contains the old integration branding. Preserve those IDs in the final consumer plan, including historical climate room names. New temporary entity IDs may exist during staging; do not gratuitously rename rooms. Manager has no observed device. Inventory reports nine loaded config entries (one manager plus eight rooms). The initial consumer audit found 39 climate references. Subsequent authorized maintenance read source settings needed for native preparation and verified the known dashboard/heating consumers. External clients and historical UI continuity remain outside that evidence.

## Supported path and limits

Changing a config entry's domain in raw storage is not supported. This preparation does not pretend ordinary config-entry migration hooks offer transparent cross-domain reassignment. Recreate new-domain entries through the official ClearHeat config flow, preserving physical bindings/options and mapping old to new entry IDs. Coordinate controllers so both never operate the same actuators. Disable source and target entries through HA integration controls and restart HA before Store transfer: this flushes/discards cached runtime coordinators. The transfer rejects loaded/enabled entries or either runtime coordinator still present.

Initialized target handling is implemented as **pristine-only import**. Exact catalog/schedule/history initial payloads are explicit; room initial payloads are derived from the installed canonical RoomController/ThermalEstimator schema, including the empty-catalog revision variants. Any customized or learned target is rejected. Before writes the runner persists all target snapshots, expected payloads and a mapping fingerprint in clear_heat.migration via Store APIs. On write failure it rolls attempted targets back to the snapshots (removing only newly created target Stores through Store.async_remove), reports rollback failures, and leaves source data untouched. Interrupted sessions can retry identical expected payloads; a changed mapping or changed source after journal preparation is rejected. The admin endpoint serializes calls. Exploratory disposable HA validation now passes native creation, pristine-target transfer, authenticated rollback/dry-run/apply/retry, activation and separate-process restart; See STAGING.md for intended-version and completed production evidence.

## Temporary maintenance runner

`scripts/migration_runner/` is an explicit temporary integration outside the distributed component tree. It is not included in the release ZIP. Its transfer module uses `homeassistant.helpers.storage.Store` load/save APIs and entity-registry APIs only; no raw .storage editing or source deletion occurs. Transfer and handover use supported HA APIs with journals. It validates complete one-to-one entry and entity-sibling mappings, matching room/manager kinds and all merged config-entry data/options; rejects unknown preset-room references, mapping key collisions and customized target stores; preflights every write before applying. A partial write failure attempts rollback of every target write; source data remains untouched. Persistent snapshots and mapping fingerprint support retry; rollback failure is a blocking result requiring owner review. Do not enable either integration until all writes complete and are verified.

For authorized test-instance use only after backup/consumer prerequisites: copy the complete runner directory to the test HA config's `custom_components/clear_heat_migration`, enable that temporary YAML-only integration with `clear_heat_migration:`, and restart. This is a deliberately supplied local maintenance integration, not instructions to configure a normal UI integration through YAML. Open an authenticated admin WebSocket session and send command type `clear_heat_migration/transfer`, an `entries` dictionary mapping every old entry ID to every new entry ID, an `entities` dictionary mapping every source entity to an existing target entity, and `apply: false`. The default is read-only dry-run. Inspect returned map/write count. Apply uses the same payload plus `apply: true` and `confirm_backup_and_consumers: true`; no sample with invented live IDs is supplied. After verification remove the temporary YAML entry and runner directory through the normal owner-approved maintenance process and restart. Its manifest/codeowner is local maintenance metadata, not public catalog metadata.

## Consumer and cutover checklist

1. Offer a full HA backup; obtain owner decision and explicit migration approval after presenting exact maps and recovery. Export old integration settings through supported APIs/UI; retain old source code and stores.
2. Inventory every old entry, room device and sibling entity; map actual unique IDs, entry IDs and device identifiers. Search automations, scripts, scenes, every dashboard including badges/header/footer/templates, groups, Min/Max and other config-entry options, templates, Node-RED/AppDaemon/Pyscript and external clients. API omissions are blockers, not zero matches.
3. Test native recreation, unloaded exact schema-derived pristine-target recognition, transfer dry-run/apply/rollback/retry and restored learned state in a disposable instance. Block on any unknown room/preset/entity reference or target-store conflict.
4. Disable controllers and competing automations; restart and verify unloaded/disabled state. Run the exact reviewed mapping through the temporary runner, then verify every copied Store and target entry without enabling control.
5. In an owner-approved cutover, use supported HA entity/device registry APIs or UI to free old entity addresses and assign the original user-selected addresses to the correct new-domain entities. Deleting old entries/devices is a separate destructive operation requiring explicit approval/backup. Record reversible renames and do not assume arbitrary registry platform reassignment is supported. Preserve user overrides/area/labels where possible.
6. Update all actual consumers for changed entry/device identities and any unavoidable entity address changes using their native APIs/flows. Some config-entry data consumers cannot be edited in place; identify before cutover. Re-read all consumers and require zero unintended old references.
7. Enable management/rooms in a controlled test sequence, verify heat/off, schedules, presets, thermal learned counters, availability, reload/restart and HA history. Retain the old disabled installation until the owner accepts recovery coverage and migration results. No physical heat delivery claim follows from a service-call success.

## Disposable runtime staging

See [STAGING.md](STAGING.md) and `scripts/stage_migration.py` for the isolated real-HA harness, actual attempted setup results, resource/dependency limitations and exact remaining validation. The harness passed native creation, disabled entries, authenticated runner operations, injected partial-write rollback and separate-process restart checks in an exploratory HA 2026.2.3 runtime with lru-dict 1.4.1 substituted for pinned 1.3.0. Do not equate executable coverage with runtime migration approval.

## Installation-specific maps

Actual entry/device identifiers, household entity names, consumer paths, snapshots and inverse journals belong in protected owner backup storage, outside this public repository. Create a complete installation-specific mapping before attempting maintenance; never reuse identifiers from another installation.

## Regression evidence

`tests/test_identity_migration.py` tests dry-run with no writes, complete remapping including archive and learned thermal data, repeat apply, source preservation, loaded runtime/entry rejection, target conflict, missing room state, unmapped preset room, missing sibling mapping and key collisions. These tests use small boundary fakes and do not establish HA runner rendering/authentication or production cutover correctness.

## Maintenance execution and retirement

The temporary runner defaults to administrator-only read-only snapshots. Explicit `allow_writes: true` enables preparation, transfer and maintenance endpoints. Native preparation journals new entry identities, preserves complete legacy data/options and inhibits control during creation. `clear_heat.identity_handover` journals stable entity row IDs, all reversible addresses, entity options and device metadata before registry changes; its inverse rollback restores parked source addresses without deleting either installation. Keep the map, journal, old code and source Stores together in private protected backup storage.

After activation, compare desired state against the snapshot taken immediately before disabling the source; an earlier audit may precede a legitimate schedule transition. Verify real source-sensor recovery after restart, original entity ownership and metadata, preset values, schedule selection, learned inertia/counters, native options read/cancel, consumer references and physical boiler/valve reports. Do not generate arbitrary heat demand to test a relay.

Retire the temporary writer by removing its YAML stanza and moving its component outside `custom_components`, retaining a protected recovery copy. Validate configuration and restart through normal HA operations. Confirm the temporary WebSocket API is unknown, all new entries loaded, all old entries disabled/unloaded, and real sensor recovery resumes climates automatically. Preserve the old installation until separately authorized removal.
