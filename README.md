# ClearHeat

A Home Assistant custom integration for room thermostats, shared presets, and coordinated boiler control on top of existing thermostatic radiator valves (TRVs).

The goal is understandable heating behavior: explicit settings, inspectable decisions, and a clear distinction between requested heating, commands sent, and states reported by devices. This document describes the current working tree, including unreleased native options menus. The integration version is recorded in `manifest.json`; installation state is separate from local source changes.

## Why this project exists

ClearHeat grew out of practical experience configuring Better Thermostat and Versatile Thermostat. In the author's installation, their visibility into individual decisions did not meet the need to explain heating behavior. When observed behavior appeared to contradict the settings, it was difficult to understand which condition or interaction had caused it.

After many attempts to configure those integrations using their guidelines, and after studying their source code, building a small integration from scratch became the more practical option: implement the required functions and make the reasoning behind them visible.

The aim is conscious configuration of heating behavior. A setting should have an understandable effect, rather than require choosing a black-box mode with a descriptive name. Starting a heating request, ending it early, and using heat already requested by another room are separate concepts with separate settings.

This motivation describes the author's experience and requirements, rather than claiming that other projects have no diagnostic facilities.

## Capabilities

- One standard HA `climate` entity per room, bound to one or more physical TRVs and a separate room temperature sensor.
- Optional forwarding of measured room temperature to external temperature inputs on the TRVs.
- Shared named presets with individual temperatures per room, a remembered manual target, and application to all or selected rooms.
- Optional independent room control with explicit hysteresis, early stopping, and a shared boiler relay.
- Opportunistic heating without creating an independent boiler request.
- Residual heating estimation for observation and optional adaptive stopping.
- Decision reasons, device reports, errors, diagnostic entities, and native HA activity history.
- Native configuration and options menus for rooms, boiler settings, and shared presets, with English and Russian translations.

## Architecture

Each room is an independent HA config entry and device. An optional management entry owns shared preset administration and the boiler binding. Room and management settings use native HA options menus. Only one management entry is allowed. A small frontend extension places field help below each field, aligned to its outer left edge, only in ClearHeat native configuration/options flows. It loads through HA frontend assets and depends on HA internal form components; no custom panel is registered.

```text
Native room configuration/options      Native management options
          |                                    |
          v                                    v
Room config entries                    Shared catalog/runtime
          |                            catalog.py
          v                                    |
Room runtime <---------------------------------+
manager.py                                     |
    |                                          |
    +--> control.py: room decisions <----------+ boiler coordination
    +--> thermal.py: trend and residual rise
    +--> climate / sensor / binary_sensor / number entities
    +--> HA services --> physical TRVs and number controls
                           shared runtime --> boiler switch

Decision transitions and control errors --> HA Logbook / Recorder
```

### Code responsibilities

| Module | Responsibility |
| --- | --- |
| [`__init__.py`](custom_components/clear_heat/__init__.py) | Entry lifecycle, shared runtime, and options reload coordination. |
| [`manager.py`](custom_components/clear_heat/manager.py) | Room state, presets, bindings, forwarding, and command reconciliation. |
| [`control.py`](custom_components/clear_heat/control.py) | Pure room decisions independent of physical TRV reports. |
| [`catalog.py`](custom_components/clear_heat/catalog.py) | Shared presets, revision checks, room registration, and boiler coordination. |
| [`thermal.py`](custom_components/clear_heat/thermal.py) | Temperature trend and learned residual heating estimate. |
| [`climate.py`](custom_components/clear_heat/climate.py) | Standard HA climate interface. |
| [`sensor.py`](custom_components/clear_heat/sensor.py), [`binary_sensor.py`](custom_components/clear_heat/binary_sensor.py) | Measurements and read-only diagnostics. |
| [`config_flow.py`](custom_components/clear_heat/config_flow.py) | Native entry creation, room/boiler options, and shared preset operations. |
| [`websocket.py`](custom_components/clear_heat/websocket.py) | Read-only, admin-only access to the legacy history archive. |
| [`history.py`](custom_components/clear_heat/history.py) | Native activity publishing and legacy archive access. |

### Persistence and independence

Bindings and options belong to their config entries. HA Store persists the shared catalog as `clear_heat.catalog` and each room's runtime as `clear_heat.room.<entry_id>`. Room runtime includes mode, target, manual target, preset selection, cached presets, and learned thermal data.

Identity is based on the config entry ID, not its display name. Rooms continue operating with cached presets if the management entry is unavailable. Shared catalog editing requires that entry. Catalog edits use revision checks and propagate without reloading room entries. Applying a preset to several rooms returns a result per room; physical commands are not an atomic transaction.

## How rooms work

### Standard climate contract

A room supports `heat` and `off`, target temperatures from 5 to 30 degrees Celsius, presets, and the standard `climate.set_temperature`, `climate.set_hvac_mode`, `climate.set_preset_mode`, `climate.turn_on`, and `climate.turn_off` services. Current temperature comes from the configured room sensor. Mode is distributed to the bound TRVs; targets are sent only while the room is in `heat`. Temperature forwarding can continue while the room is off.

Changing a target or preset while the room is `off` does not turn it on. An explicit mode change is required. Temperatures are represented internally in Celsius; configured sensors and external inputs can use Celsius or Fahrenheit.

Independent heating control is disabled by default. In that mode the physical TRVs regulate heating. The room reports `heating` if any available TRV reports it, `idle` if all available reported actions are idle/off, and otherwise no known action. This mode does not produce an independent request to the shared boiler.

With independent control enabled, room `hvac_action` represents ClearHeat's permission to heat. Physical TRV actions remain separately observable.

### Native preset schedules

In management options, open Presets > Schedules to link an existing native `schedule.*` entity to a shared preset, enable/disable or remove a binding, and inspect weekly overlaps. Create and edit native schedules under Settings > Devices & services > Helpers. Weekly diagnostics read both YAML and UI schedules through `schedule.get_schedule`; unavailable definitions are shown explicitly. Adjacent intervals do not conflict. Refresh the diagnostics page after editing a schedule.

One active binding applies its preset to all loaded rooms without changing heat/off mode. Before applying, each room durably saves its previous preset, target and remembered manual target. When no binding remains active, those exact settings are restored; consecutive schedules retain the original baseline. The baseline and manual overrides survive restart. A manual target or preset change cancels restoration for that room. If the previous preset was deleted, its saved target is restored in manual mode.

Simultaneously active bindings apply no scheduled preset, restore previous settings, and publish one clear conflict activity per transition. Missing/unavailable schedules or deleted linked presets suspend scheduling in the same way. State events are coalesced for one second at interval boundaries, with a minute reconciliation check and guards before each room command. Per-room persistence failures can be retried without overwriting successful rooms. Existing external preset automations must be disabled when enabling equivalent integration bindings to avoid independent writers.

Binding configuration is stored in `clear_heat.schedules`; room baselines are stored in the existing room Store. Unlinking never deletes the native helper. Removing or unloading the management entry stops scheduling; rooms retain their current settings until management is loaded again.

### Presets and manual temperature

Each preset has a stable key, a display name, and a temperature per participating room. Rooms offer only presets containing a temperature for that room. `none` is reserved for manual operation; there is no hidden manual preset.

- Entering a preset from `none` remembers the manual target.
- Switching between presets preserves that remembered target.
- Selecting `none` restores the manual target.
- Setting a temperature exactly matching a configured preset selects that preset; otherwise it selects `none` and updates the manual target.
- Editing an active preset updates the room target. Deleting it, or removing that room's temperature, returns the room to its manual target.

The manual target and preset selection survive restarts. Custom presets appear by name in the climate selector; duplicate names receive numeric suffixes. The built-in `none` and `night` values remain unchanged, and service calls also accept stable preset IDs across renames. Native scheduling is configured in management options as described above.

### Temperature forwarding and TRV bindings

`temperature_inputs` optionally lists external-temperature `number` entities. ClearHeat forwards the room reading, converts units, and respects supported range and step. These must be external temperature inputs, not calibration/offset controls.

Room **Advanced settings** groups related options together, collapsed by default:

- **Heating control**: independent control, hysteresis, fixed early-stop offset, and opportunistic heating. The offset must remain below hysteresis; these settings govern when the room requests or accepts heat.
- **Residual heating**: estimation and adaptive early stopping. Estimation can observe without controlling; adaptive stopping requires both estimation and independent heating control.
- **Valve control**: working opening and optional physical thermostat accuracy. These apply to the explicitly selected actuator entities while independent control is enabled.
- **Each physical thermostat**: select its opening `number` entity and, optionally, its accuracy `number` entity together in a named section. Headings show the thermostat name without its entity ID. Choices are restricted to number entities registered on that thermostat device, plus explicitly saved legacy bindings. Existing bindings are prefilled. Clearing the optional accuracy selection removes that binding.

Every independently controlled TRV needs an explicit opening binding. The persisted `thermostat_controls` mapping is unchanged: keys are climate entity IDs, with `opening_entity` and optional `accuracy_entity` values. Relationships are not automatically inferred from names. Initial room creation still uses its existing object field; the grouped selectors are available when configuring an existing room.

Hardware must expose compatible controls. `working_opening` sets the opening while heat is allowed; stopping uses zero. `physical_accuracy` configures the optional TRV accuracy control, not room-sensor calibration. This is discrete permission/opening control, not continuous valve modulation or PID regulation.

## Heating decisions

### Hysteresis and fixed early stopping

For independently controlled rooms, let `T` be measured temperature, `S` the target, `H` hysteresis, and `D` the early-stop delta:

```text
Start a new request:       T <= S - H
Continue an existing one:  T <  S - D
Stop it:                  T >= S - D
```

Configuration requires `0 <= D < H`. The previous request is remembered inside the gap. For example, target 21.0, hysteresis 0.4, and stop delta 0.1 start a request at or below 20.6 and end it at or above 20.9 degrees Celsius. Between those thresholds, the result depends on whether a request was already active.

### Boiler coordination and opportunistic heating

The boiler is requested on when at least one independently controlled, usable room has its own request. A room with an unavailable temperature or unusable required TRV controls cannot request the boiler.

With `opportunistic_heating` enabled, a room below its stop threshold can heat when the configured boiler switch reports `on`, even before reaching its own start threshold. Normally this uses heat requested by another room. Permission follows the observed switch state, not just the requested state. Opportunistic participation cannot sustain the boiler request: when the last independent request ends, the coordinator requests the boiler off.

### Residual heating and adaptive stop

`estimate_expected_heating` enables observation and learning of the temperature rise continuing after requested heating stops. It can run without changing the stop threshold.

`adaptive_early_stop` additionally uses a usable estimate instead of the fixed early-stop delta. It requires estimation and independent control. Without a usable estimate, `early_stop_delta` is the fallback.

The estimator separates heating and post-heating observations, uses a 90-minute sample window and at least two independent samples for a preliminary trend (robust pairwise median when more samples are available), and requires two usable completed cycles for a learned prediction. It multiplies a positive temperature trend by the median equivalent inertia time from up to five learned cycles. Trends are exposed in degrees Celsius per hour; predicted rise is a temperature difference in degrees Celsius.

The adaptive delta is capped at 95% of hysteresis. After an adaptive stop, opportunistic heating stays blocked until the room cools to the new-request threshold or its target changes. The diagnostic `learned_heating_cycles` is the retained learning-window count (at most five), not a lifetime count. Learned parameters are tied to the temperature source and persisted, but a stale prediction is not reused for control after restart. The model uses requested heating and air temperature, without independent measurement of heat delivery.

### Availability, startup, and options changes

If room temperature becomes unavailable, hysteresis memory is retained but heating is forbidden. When readings recover inside the hysteresis band, an unfinished request can resume. `off` and adaptive stop clear that request. Unusable required TRV controls also exclude a room from boiler demand.

Independent valve and boiler control wait for HA startup to finish. During a normal options save, control is suspended across entry reloads, then reconciled against the resulting rooms. This prevents intermediate unload states from being treated as an intentional end of demand. This coordination applies to the integration's options flow, not arbitrary manual entry reloads.

## Understanding decisions

The room climate entity exposes `own_demand`, `heating_allowed`, `participation`, `decision_id`, `physical_actions`, `command_status`, and `errors`, alongside bindings and thermal diagnostics.

| Decision reason | Meaning |
| --- | --- |
| `user_off` | The room was explicitly turned off. |
| `own_demand` | The room has its own temperature-based request. |
| `within_hysteresis` | No active request; the start threshold has not been reached. |
| `stop_threshold_reached` | The stop threshold or stop latch prevents further heating. |
| `opportunistic_heating` | Heating uses another room's boiler request. |
| `temperature_unavailable` | No usable room reading; heating is blocked. |

Each room also has sensors for room temperature, target, TRV count, forwarded temperature, expected residual rise, and stop temperature, plus an aggregate opening binary sensor. The forwarded-temperature sensor shows the first configured input's reported value, not confirmation from every TRV.

Use native HA Activities/Logbook for room and boiler decision transitions, control errors, and recovery. Use entity history to compare events with reported relay/TRV states and room temperature. Retention and filtering follow Recorder settings. Room and boiler activity messages are currently in English; schedule activity messages are currently in Russian. UI configuration strings are provided in English and Russian; activity messages do not automatically follow the selected UI language.

A decision is an intention. `command_status: sent` means the HA service call was sent successfully, not that a valve physically moved. A relay reported `on` is not independent confirmation of burner operation, water flow, or heat delivery. `own_demand` alone also does not establish boiler eligibility: during a temperature outage it can retain hysteresis memory while heating is blocked.

The old `clear_heat.history` Store is read-only. The admin `clear_heat/history` WebSocket endpoint reads that archive only and requires a loaded management entry. New activity is stored by Recorder; old records are not automatically imported. Only records with a message and an entity association are published to Logbook. Structured decision details, command payloads/results, and observation attributes are not saved to a new archive. A `decision_id` is a correlation identifier, not a promise of a retrievable structured audit trail.

### Physical hysteresis and different HVAC actions

Independent control retains two decision layers: ClearHeat permits heating according to room thresholds, while each physical TRV continues using its own temperature-control logic. The room can therefore report `hvac_action: heating` while a physical TRV reports `idle`. This can occur with either independent demand or opportunistic heating; it is not by itself a command failure. Both can still have `hvac_mode: heat`: mode and current action are different concepts.

For example, with a target of 20.0 degrees Celsius and a reading of 19.9, ClearHeat may permit opportunistic heating because the boiler is on and the room is below its stop threshold. A physical TRV with a nonzero hysteresis may remain idle near that target. Exact reopening and stopping thresholds depend on device firmware and previous state; the configured accuracy value alone does not establish them.

If a TRV does not support zero as a way to disable its hysteresis, its minimum supported hysteresis remains a constraint on actual heat delivery. Room hysteresis, an opening setting of 100%, or permission for opportunistic heating does not bypass that constraint. The current physical-accuracy option accepts -1 to -0.2, not zero; it does not provide a hysteresis-disable mode.

The intended behavior is to keep room decisions explicit and physical reports separate. Opportunistic heating is not additionally blocked within a band derived from physical hysteresis. Compare `participation`, `own_demand`, and `heating_allowed` with `physical_actions` when explaining a difference; do not infer actual heat delivery from the virtual action alone.

## Compatibility and publication status

This is an unreleased beta working tree. The owner-approved next version is `0.6.0-beta.1` with tag `v0.6.0-beta.1`; no tag or Release is created by this preparation. The source repository is renamed to hass-clear-heat; ClearHeat and clear_heat technical identity are approved. The public GitHub mirror destination and GitHub codeowner identity remain unconfirmed, so HACS custom-repository installation and default-store inclusion are not yet available as verified delivery paths. See [publication report](docs/HACS_PUBLICATION_REPORT.md) and [submission guide](docs/HACS_SUBMISSION_GUIDE.md).

A supported minimum HA version has not yet been established. The previous `hacs.json` minimum `2025.1.0` was unverified and is removed rather than replaced with another compatibility claim. The integration uses `StaticPathConfig` / `async_register_static_paths`, native flow sections, `schedule.get_schedule`, and an internal frontend rendering extension. Local brand delivery is supported by HA starting with 2026.3, which is an asset feature floor, not evidence that the whole integration works on that release. Local mock tests do not establish HA-version compatibility. Verify setup, forms and schedules on the intended HA release before installation or choosing a minimum.

Prerequisites: existing HA climate entities for the TRVs, a usable room-temperature sensor, and optional external temperature/opening/accuracy number entities. Independent control requires explicit compatible opening controls; boiler control requires a switch entity. Native schedules require HA schedule helpers.

### ClearHeat technical identity migration

The public component now uses domain clear_heat, new unique IDs/device identifiers and new Store namespaces. It does not silently adopt the old heating_manager installation or ship a compatibility shim. Existing room entity addresses without old branding should be preserved through a planned, consumer-audited cutover. See [migration design and guarded tooling](docs/IDENTITY_MIGRATION.md). Production migration remains blocked on backup approval, complete consumers and pristine-target staging; do not install both controllers against the same actuators.

### Breaking upgrade from legacy entries

Entries without current `kind: room` or `kind: manager` data are rejected with `Legacy entry: recreate individual room and manager entries`; there is no automatic conversion from the old combined entry. Before upgrading a legacy installation, make a full HA backup and record room bindings, targets, presets, boiler settings, entity IDs and consuming automations/dashboards. In an authorized test instance, recreate individual room entries and one optional management entry through Add integration, then recreate shared presets and schedule bindings. New config-entry identities can produce new entities; update consumers deliberately and verify them before retiring old entries. Do not edit HA internal storage. Restore the backup and previous integration code if the upgrade cannot be completed. Existing current-format room/manager entries retain their normal stores and options.

## Installation and configuration

Manual installation (available now):

1. Copy `custom_components/clear_heat` into HA's `/config/custom_components/` and restart HA.
2. In **Settings -> Devices & services -> Add integration**, select **ClearHeat**. Create a room entry with its physical TRVs and room sensor. Repeat for each room.
3. Optionally select external temperature inputs and opening sensors. Keep independent control disabled if the physical TRVs should regulate themselves.
4. For independent control, supply explicit TRV control mappings and choose hysteresis, stop delta, and optional opportunistic/adaptive behavior.
5. Create the management entry for shared preset administration and optional boiler control. Select the boiler `switch` if ClearHeat should control it. Avoid conflicting controllers issuing commands to the same relay or TRVs.
6. Open the relevant entry's **Configure** menu in **Settings -> Devices & services -> ClearHeat** to edit room settings, boiler settings, or shared presets. Use the room climate entity and its diagnostic entities for current status; Activities and entity history show decisions and reported states.

Room defaults disable independent control, opportunistic heating, estimation, and adaptive stop. Other defaults are hysteresis 0.4, early-stop delta 0, working opening 100%, and physical accuracy -0.2 degrees Celsius. These are implementation defaults, not automatic tuning for every installation.

### HACS custom repository (after the public mirror is confirmed)

In HACS, open the menu, select **Custom repositories**, enter the confirmed public GitHub mirror URL and choose **Integration**. Find ClearHeat, download the approved beta (enable prereleases if required), restart HA, then use Add integration as above. No repository URL is supplied here because the destination is unresolved. A custom repository is separate from acceptance into the default HACS store.

### Troubleshooting and support

For unavailable rooms, check the configured room sensor and physical TRVs first. For independent control errors, check each explicit opening/accuracy binding and its advertised range and step. Compare room `errors`, `command_status`, decision reason and physical reports; provider error details are reduced to safe categories at integration boundaries. For schedule conflicts, inspect Presets > Schedules and native helper availability. For stale field help, refresh the browser after restarting HA and record HA/frontend versions when reporting rendering problems.

The public issue tracker URL is blocked on the GitHub mirror decision. Once confirmed, use that repository's **Issues** tab with HA/integration versions, sanitized configuration, expected/observed behavior and reproduction steps; do not include credentials. Current manifest links still need the owner's public destination before publication.

## Native options menus

### Room settings

Room options open a single sequential wizard: **Basic settings -> Preset temperatures -> Advanced settings -> Save**. The first page contains the name and physical bindings; the second places each preset name above the temperature field for this room's temperatures; the final page contains control parameters. Intermediate pages retain a draft without saving room options or preset temperatures. Closing the window discards the draft. The preset page is skipped when no management entry or presets are available.

Clearing optional bindings removes them. The final save validates the combined configuration; basic TRV changes can be followed by repairs to advanced bindings on the last page. Existing single `temperature_input` bindings are carried forward. Catalog changes are committed before room options; a catalog conflict or storage error leaves room options unsaved. Catalog and config-entry persistence are separate HA operations, not a cross-store transaction.

Each shared preset also appears as a configuration `number` entity on every room device, from 5 to 30 C in 0.5-degree steps. These entities edit the same catalog as the wizard. Renaming a preset preserves its key and entity identity; deleting it removes its number entities. Legacy presets without a room value show an unknown number until configured. Without the management entry, cached presets remain usable by the climate entity, but preset numbers are unavailable for editing.

Editing an active preset updates the room target while an off room stays off. Selecting a preset for normal operation uses the room climate entity or standard climate services.

### Management settings and presets

The management entry offers **Boiler settings**, **Presets**, and **Apply preset**.

- **Presets -> Add preset** asks only for the display name. A stable key is generated automatically, and every configured room, including unloaded rooms, receives 18 C. Individual values can then be edited on room devices or through the room wizard.
- **Presets -> Rename or delete preset** selects a preset by display name. Renaming preserves all room temperatures and the stable key. Deletion requires explicit confirmation, removes its number entities, and returns rooms following it to their remembered manual targets.
- **Apply preset** selects a preset, then **All thermostats** or **Choose thermostats**. Selection uses room names. A confirmation page lists the target rooms before any commands are sent. The result names successful and failed rooms, including configured rooms whose runtime is unavailable; successful commands are retained. Applying a preset to an off room does not turn it on.

Shared preset operations require a loaded management entry. If it is unavailable, rooms continue operating with cached presets. Wizard/catalog administration uses captured revisions: after a conflict, close and reopen the wizard. Independent number edits merge only their own room value under the catalog lock, preserving concurrent edits to other rooms. Catalog-only operations do not save config-entry options or reload rooms.

The separate ClearHeat sidebar panel and its preset/configuration WebSocket endpoints have been removed. Use native options menus for configuration and preset administration, standard climate services for room commands, and native HA entities and Activities for status and history. The read-only legacy history endpoint remains available as described under **Understanding decisions**.

## Current boundaries

- Opening sensors provide diagnostics only; an open window does not automatically suspend heating.
- There is no boiler minimum-on/minimum-off protection or availability debounce. Brief outages can still interrupt heating.
- Boiler control is an on/off relay request, not burner feedback or a hydraulic safety controller.
- TRV-managed rooms do not contribute to ClearHeat's boiler demand aggregation.
- The thermal estimate approximates room behavior; it does not guarantee against overshoot.
- Native schedule helpers can be bound to shared presets. ClearHeat does not provide its own weekly schedule editor; create and edit the helpers in HA.

## Agent documentation

Coding agents should start with [AGENTS.md](AGENTS.md), then read the [development guide](llm_wiki/development.md) for source navigation, maintenance contracts, and verification guidance.

## Development checks

From the repository root, with `pytest`, `ruff`, and Node.js available:

```sh
pytest -q --color=no
ruff check custom_components/clear_heat tests
node --test tests/test_flow_help.cjs
git --no-pager diff --check
python -m compileall -q custom_components/clear_heat scripts
python scripts/package_release.py --output /tmp/hass-clear-heat.zip --tag v0.6.0-beta.1
```

The Python suite uses small HA boundary fakes for backend regression checks. It does not replace checking native options rendering, standard climate cards, startup behavior, and physical device responses in a running HA installation.

### Learning interval and diagnostics

`thermal_min_interval_minutes` defaults to **5 minutes**, accepts **1-30 minutes**, and has a recommended starting range of **5-15 minutes**. Only pairs separated by at least this interval contribute to the trend; the total sample span must also reach it. Lower values react sooner but amplify quantization and noise. Higher values delay prediction and can exclude short heating cycles; they do not increase the sensor reporting frequency. Avoid very short windows with coarse sensors and windows longer than normal heating phases. Other cycle validity and adaptive-stop safety limits are unchanged.

The interval takes effect after the final options Save and entry reload. In-flight heating/coasting observations reset, while learned coefficients and the cumulative counter for the same temperature source survive.

`thermal_measurements` counts accepted fresh observations, not reconciliation retries or learned cycles. It and the UTC last-measurement timestamp survive restart and reset when the temperature source changes. `thermal_learning_status` reports collection phase with the last completed/rejected/interrupted cycle result and reason in attributes. Both are diagnostic entities, automatically disabled when collection is off; user-disabled entities stay user-disabled.

Settings show short purpose/range annotations in 14px text. Additional Markdown documentation is collapsed under each field in keyboard-accessible disclosure blocks with 15px text. This native-flow extension is scoped to ClearHeat and relies on HA internal form rendering; browser compatibility should be checked when updating HA.
