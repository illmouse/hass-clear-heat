# ClearHeat identity migration design and owner-run tooling

## Status

Local canonical package is `custom_components/clear_heat`, display name ClearHeat, version 0.6.0-beta.1. No legacy runtime shim ships. The Gitea repository was renamed by the lead to `home/hass-clear-heat`; public GitHub mirror remains unconfirmed. Production migration is **BLOCKED** pending resolution of inaccessible consumer/configuration scopes, owner-approved backup/recovery and cutover maps, and intended-version/dependency validation. Accessible consumer auditing and exploratory isolated native-HA lifecycle staging are complete; see the concrete map and recovery checklist below. No live entries, stores, registries, devices or consumers were changed.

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

HA entity IDs are user-facing addresses, separate from integration domain/unique_id. The read-only live inventory reports 96 entities in eight room devices, 12 siblings per room: one climate, eight sensors, one binary sensor and two preset numbers. None of the entity IDs contains the old integration branding. Preserve those IDs in the final consumer plan, including historical climate room names. New temporary entity IDs may exist during staging; do not gratuitously rename rooms. Manager has no observed device. Inventory reports nine loaded config entries (one manager plus eight rooms). The accessible consumer audit found 39 references to existing climates; all config-entry data and 42 entries' options remain inaccessible. See the exact scope limitations below.

## Supported path and limits

Changing a config entry's domain in raw storage is not supported. This preparation does not pretend ordinary config-entry migration hooks offer transparent cross-domain reassignment. Recreate new-domain entries through the official ClearHeat config flow, preserving physical bindings/options and mapping old to new entry IDs. Coordinate controllers so both never operate the same actuators. Disable source and target entries through HA integration controls and restart HA before Store transfer: this flushes/discards cached runtime coordinators. The transfer rejects loaded/enabled entries or either runtime coordinator still present.

Initialized target handling is implemented as **pristine-only import**. Exact catalog/schedule/history initial payloads are explicit; room initial payloads are derived from the installed canonical RoomController/ThermalEstimator schema, including the empty-catalog revision variants. Any customized or learned target is rejected. Before writes the runner persists all target snapshots, expected payloads and a mapping fingerprint in clear_heat.migration via Store APIs. On write failure it rolls attempted targets back to the snapshots (removing only newly created target Stores through Store.async_remove), reports rollback failures, and leaves source data untouched. Interrupted sessions can retry identical expected payloads; a changed mapping or changed source after journal preparation is rejected. The admin endpoint serializes calls. Exploratory disposable HA validation now passes native creation, pristine-target transfer, authenticated rollback/dry-run/apply/retry, activation and separate-process restart; intended-version/dependency and production address cutover validation remain separate.

## Temporary runner (prepared, never installed here)

`scripts/migration_runner/` is an explicit temporary integration outside the distributed component tree. It is not included in the release ZIP. Its transfer module uses `homeassistant.helpers.storage.Store` load/save APIs and entity-registry APIs only; no raw .storage editing, source deletion, entry mutation or registry mutation occurs. It validates complete one-to-one entry and entity-sibling mappings, matching room/manager kinds and all merged config-entry data/options; rejects unknown preset-room references, mapping key collisions and customized target stores; preflights every write before applying. A partial write failure attempts rollback of every target write; source data remains untouched. Persistent snapshots and mapping fingerprint support retry; rollback failure is a blocking result requiring owner review. Do not enable either integration until all writes complete and are verified.

For authorized test-instance use only after backup/consumer prerequisites: copy the complete runner directory to the test HA config's `custom_components/clear_heat_migration`, enable that temporary YAML-only integration with `clear_heat_migration:`, and restart. This is a deliberately supplied local maintenance integration, not instructions to configure a normal UI integration through YAML. Open an authenticated admin WebSocket session and send command type `clear_heat_migration/transfer`, an `entries` dictionary mapping every old entry ID to every new entry ID, an `entities` dictionary mapping every source entity to an existing target entity, and `apply: false`. The default is read-only dry-run. Inspect returned map/write count. Apply uses the same payload plus `apply: true` and `confirm_backup_and_consumers: true`; no sample with invented live IDs is supplied. After verification remove the temporary YAML entry and runner directory through the normal owner-approved maintenance process and restart. Its manifest/codeowner is local maintenance metadata, not public catalog metadata.

## Consumer and cutover checklist (not executed)

1. Offer a full HA backup; obtain owner decision and explicit migration approval after presenting exact maps and recovery. Export old integration settings through supported APIs/UI; retain old source code and stores.
2. Inventory every old entry, room device and sibling entity; map actual unique IDs, entry IDs and device identifiers. Search automations, scripts, scenes, every dashboard including badges/header/footer/templates, groups, Min/Max and other config-entry options, templates, Node-RED/AppDaemon/Pyscript and external clients. API omissions are blockers, not zero matches.
3. Test native recreation, unloaded exact schema-derived pristine-target recognition, transfer dry-run/apply/rollback/retry and restored learned state in a disposable instance. Block on any unknown room/preset/entity reference or target-store conflict.
4. Disable controllers and competing automations; restart and verify unloaded/disabled state. Run the exact reviewed mapping through the temporary runner, then verify every copied Store and target entry without enabling control.
5. In an owner-approved cutover, use supported HA entity/device registry APIs or UI to free old entity addresses and assign the original user-selected addresses to the correct new-domain entities. Deleting old entries/devices is a separate destructive operation requiring explicit approval/backup. Record reversible renames and do not assume arbitrary registry platform reassignment is supported. Preserve user overrides/area/labels where possible.
6. Update all actual consumers for changed entry/device identities and any unavoidable entity address changes using their native APIs/flows. Some config-entry data consumers cannot be edited in place; identify before cutover. Re-read all consumers and require zero unintended old references.
7. Enable management/rooms in a controlled test sequence, verify heat/off, schedules, presets, thermal learned counters, availability, reload/restart and HA history. Retain the old disabled installation until the owner accepts recovery coverage and migration results. No physical heat delivery claim follows from a service-call success.

## Disposable runtime staging

See [STAGING.md](STAGING.md) and `scripts/stage_migration.py` for the isolated real-HA harness, actual attempted setup results, resource/dependency limitations and exact remaining validation. The harness passed native creation, disabled entries, authenticated runner operations, injected partial-write rollback and separate-process restart checks in an exploratory HA 2026.2.3 runtime with lru-dict 1.4.1 substituted for pinned 1.3.0. Do not equate executable coverage with runtime migration approval.

## Concrete cutover map (draft, no live execution)

Read-only inventory/audit source: specialist chat 33e071c4-3499-445e-a013-75736bff8aef, 2026-12-12. New entry/device IDs do not exist yet; record their actual values from native flow/registry results before submitting a transfer map. The supported recreation path creates new entry and device identities; preserving old entry/device IDs is not established by this tooling. Do not invent replacements or mutate raw storage.

Manager source entry: `01M9GRKZJ15AEGXN8CXYANR79Y`; target: actual newly created ClearHeat manager entry. Manager has no observed device.

| Room stem | Source entry | Source device | Preserve climate address |
| --- | --- | --- | --- |
| kabinet | 01M9GRKZNRF56B0K0C8A9TJ2G5 | 21e708c3f16389979ee828f9f964c466 | climate.kabinet |
| spalnia | 01M9GRKZXZMW1AZW3M0NFRNTN5 | 07a4c96dce417aa4619a9d74821133a6 | climate.spalnia |
| gostinaia | 01M9GRM05KZCJ0JSZ4P1VD6GTP | 61b6a2c978556df5981e2b95ea437c9a | climate.gostinaia_trv |
| vannaia | 01M9GRM0DAS4YE8MSP7ZXCV00V | 82bacc5968f7e73b261ac3bbb790680f | climate.vannaia |
| tualet | 01M9GRM0MP9S40K0YT433WAMT2 | 2dd455373b18496daa5464118da1ddb2 | climate.tualet |
| prikhozhaia | 01M9GRM0W6M938XHRXZ3Z219NK | 4057c5f616b1b36c0d14d6f649919f55 | climate.prikhozhaia |
| gostevaia | 01M9GRM13ZK0S6Z1H3BYCXF29C | 819f049e6f91f5dfcc41478bb1f4751e | climate.gostevaia |
| synarnik | 01M9GRM1BGBS2W7QQ060DFBN1T | 90a2739329ad733b595dee298649bf55 | climate.synarnik |

For each stem `S`, preserve these other 11 addresses, giving all 96 entities together with the eight climates. Match by actual source entry and unique-ID suffix rather than localized display names.

| Entity address | Unique-ID suffix |
| --- | --- |
| sensor.S_S_temperatura_komnaty | room_temperature |
| sensor.S_S_zadannaia_temperatura | target_temperature |
| sensor.S_S_priviazannye_termostaty | thermostats |
| sensor.S_S_peredannaia_temperatura | forwarded_temperature |
| sensor.S_S_expected_residual_warming | expected_heating_rise |
| sensor.S_S_heating_stop_temperature | stop_temperature |
| sensor.S_S_thermal_measurements | thermal_measurements |
| sensor.S_S_thermal_learning_status | thermal_learning_status |
| binary_sensor.S_S_okno_otkryto | window_open |
| number.S_S_noch | preset_night |
| number.S_S_den | preset_bdf302fd4550450bbe33167a16c5dbb5 |

Exact exception: kabinet target temperature is `sensor.kabinet_kabinet_ustavka`. Source climate unique IDs are `heating_manager_ENTRY`; siblings append the listed suffix. Target equivalents are `clear_heat_NEWENTRY` with the same suffix. Device identifiers map `(heating_manager, ENTRY)` to `(clear_heat, NEWENTRY)`; registry device IDs must be separately recorded. Preserve the shared day-preset key `bdf302fd4550450bbe33167a16c5dbb5`. Transfer every actual entity label, area override, name/icon override, disabled/hidden setting and relevant device area/labels through supported registry operations and verify by re-read.

### Exact readable consumer locations

All 39 literal matches reference preserved climates, so they require no address replacement if the map succeeds. In full dashboard `dashboard-lug` (7 views, 39779 bytes), each of the following eight card paths has two matches: `.entity` and `.visibility[0].conditions[1].value_template`, whose template reads the climate's hvac_action.

| Card path | Climate |
| --- | --- |
| views[1].sections[0].cards[1] | climate.gostinaia_trv |
| views[1].sections[0].cards[2] | climate.prikhozhaia |
| views[1].sections[0].cards[3] | climate.vannaia |
| views[1].sections[0].cards[4] | climate.gostevaia |
| views[1].sections[1].cards[1] | climate.synarnik |
| views[1].sections[1].cards[2] | climate.kabinet |
| views[1].sections[1].cards[3] | climate.spalnia |
| views[1].sections[1].cards[4] | climate.tualet |

One additional dashboard match: `views[1].sections[0].cards[1].rmn_conditional_climate_coloring.conditional_colors_1.conditions[0].target.entity_id` is climate.gostinaia_trv. Debug paths `views[6].sections[0].cards[N].entity` for N=0,2,4,8,10,12 reference synarnik, vannaia, gostinaia_trv, kabinet, prikhozhaia, tualet respectively. Dashboard total: 23.

Disabled automation `automation.climate_night_mode_off` contributes 16 matches: `actions[0].choose[B].sequence[0].target.entity_id[I]`, B=0 and 1, I=0..7. Both arrays list kabinet, spalnia, gostinaia_trv, vannaia, tualet, prikhozhaia, gostevaia, synarnik, with the climate domain. Preserve its disabled state.

Dynamic consumers require metadata preservation: disabled climate_heating_management targets label `climate`; climate_heating_living_room_thermostat_sync discovers thermostat entities by living_room area; climate_room_temperature_sync discovers external-temperature inputs and room sensors using areas and label `climate_room_temperature`. Preserve their existing enabled/disabled states and record membership before/after.

Audit coverage: all 19 enumerated automations, the sole scene, 39 storage helpers, seven dashboard resources and documented config/Pyscript/template/MQTT/theme files were read/searched without further literal matches. The default dashboard is generated with no stored config. No Node-RED/AppDaemon appeared among seven installed HA apps. Unknown scopes remain all 70 config entries' data, 42 omitted options (including all nine heating entries), unavailable script.reload_hitepro config, and services outside HA. UI-group membership is inaccessible for `01KWAA86XJP948E9SY2WJ1ZF4Q` and `01M31H2DMZ495T9JJ651YMGFJD`. These omissions must be resolved or explicitly accepted by the owner after assessing identity dependencies; they are not zero matches.

### Recovery and execution record required before live writes

1. Record owner backup decision, backup identifier/time/location and restore access; retain the exact old code version and HA version. A backup offer or untested archive is not a verified recovery point. Record whether whole-HA restore is acceptable if new controller activity changes physical state.
2. Export actual old bindings/options, Stores and registry metadata through supported interfaces. Resolve inaccessible fields before native target recreation; bind targets to the exact same physical entities. Keep old controllers disabled throughout target creation and transfer. Record the nine actual old/new entry pairs, eight device pairs and all 96 source/temporary-target/final address triples.
3. Run intended-version/dependency validation and separately rehearse address handover using supported entity-registry APIs/UI. Current exploratory staging validates Store transfer/activation/restart and one room's 12-sibling address parking, labels/areas/name/icon copying, collision preflight and interrupted-journal rollback. It does not validate recorder-history continuity, device metadata, eight-room scale, OS-crash recovery or hardware control. Stop on any unknown binding, preset, sibling, or consumer identity reference.
4. Disable old and new entries and competing control paths, restart, verify both runtimes absent and all entries unloaded. Save dry-run results and mapping fingerprint. Apply only after map/backup approval; require complete journal status and exact expected Store contents. Retain all source Stores and old disabled entries/devices.
5. For each of 96 addresses, first record an unused reversible legacy parking address; rename the disabled old row there, then assign its original address to the matching disabled new row. Record each successful operation immediately. If any rename fails, keep both integrations disabled and reverse completed rows in reverse order after checking address ownership. Do not delete old rows, entries or devices to free addresses.
6. Copy/verify registry metadata and inspect all 39 literal locations plus dynamic label/area memberships. Re-read mappings and counts; require each original address to belong to exactly the intended new entry/unique ID. Device/entry references in consumers must use reviewed actual replacements. Enable one controller sequence only after consistency checks, then verify presets/schedules/learned state and restart preservation.
7. On pre-activation failure, keep targets disabled, reverse completed address moves, verify original source bindings/Stores, and restore old enabled states only after confirming no new controller is active. Journal rollback covers target Store writes only; it does not reverse registry/UI changes. On post-activation failure, stop both controllers, capture changed physical state and obtain the recorded recovery decision before re-enabling old control or restoring backup. Retain evidence and old installation until owner acceptance; removal is separately authorized destruction.

## Regression evidence

`tests/test_identity_migration.py` tests dry-run with no writes, complete remapping including archive and learned thermal data, repeat apply, source preservation, loaded runtime/entry rejection, target conflict, missing room state, unmapped preset room, missing sibling mapping and key collisions. These tests use small boundary fakes and do not establish HA runner rendering/authentication or production cutover correctness.

## Maintenance execution and retirement

The temporary runner defaults to administrator-only read-only snapshots. Explicit `allow_writes: true` enables preparation, transfer and maintenance endpoints. Native preparation journals new entry identities, preserves complete legacy data/options and inhibits control during creation. `clear_heat.identity_handover` journals stable entity row IDs, all reversible addresses, entity options and device metadata before registry changes; its inverse rollback restores parked source addresses without deleting either installation. Keep the map, journal, old code and source Stores together in private protected backup storage.

After activation, compare desired state against the snapshot taken immediately before disabling the source; an earlier audit may precede a legitimate schedule transition. Verify real source-sensor recovery after restart, original entity ownership and metadata, preset values, schedule selection, learned inertia/counters, native options read/cancel, consumer references and physical boiler/valve reports. Do not generate arbitrary heat demand to test a relay.

Retire the temporary writer by removing its YAML stanza and moving its component outside `custom_components`, retaining a protected recovery copy. Validate configuration and restart through normal HA operations. Confirm the temporary WebSocket API is unknown, all new entries loaded, all old entries disabled/unloaded, and real sensor recovery resumes climates automatically. Preserve the old installation until separately authorized removal.
