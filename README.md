# ClearHeat

**Explainable room heating for Home Assistant.**

ClearHeat brings existing thermostatic radiator valves (TRVs), room sensors and an optional boiler relay together through native Home Assistant climate entities. You choose explicit heating thresholds; diagnostic entities and Activities show why a room requests heat, when it can use heat requested elsewhere, and what the devices report.

The project grew from a practical need to explain heating decisions while configuring existing thermostat integrations. Its focus is conscious configuration: starting demand, stopping early and sharing available heat are separate settings with inspectable effects.

## What It Does

- One standard `climate` entity per room, with one or more TRVs and a separate room-temperature sensor.
- Shared named presets with individual room temperatures, a remembered manual target, and apply-to-all or selected-room controls.
- Optional independent room control: hysteresis, fixed early stopping, coordinated boiler switching and opportunistic use of available heat.
- Residual-rise observation and optional learned adaptive stopping, with a fixed-offset fallback.
- Native schedule-helper bindings, previous-setting restoration, manual overrides and overlap diagnostics.
- Optional external-temperature forwarding, explicit valve-opening controls, native configuration/options, English/Russian UI and HA Activities.

Each room device also has **Boiler request** and **Opportunistic heating** binary sensors. They show the coordinator's latest completed decision: an eligible independent request or permission to join a running boiler. They do not confirm physical heat delivery; an unresolved decision is unknown.

Permission to heat, a successful service call, a TRV's reported action and physical heat delivery are distinct. ClearHeat exposes those distinctions rather than treating a sent command as proof of heating.

## Compatibility And Requirements

Stable release: [**1.0.0**](https://github.com/illmouse/hass-clear-heat/releases/tag/v1.0.0). ClearHeat is a **HACS custom repository**, not an accepted default-store integration.

Production migration and restart recovery were verified on **Home Assistant 2026.12.2**: eight room climates recovered their real temperature sensors, nine ClearHeat entries loaded, and the original 96 entity addresses/metadata and 16 preset values were preserved. Native options opened/cancelled successfully. Isolated real-HA lifecycle checks also exercised creation, transfer, rollback and restart. This is evidence for exercised paths, not a compatibility matrix or an established minimum HA version. The native-form help extension depends on HA frontend internals. See [staging evidence and limits](docs/STAGING.md).

You need:

- Existing HA `climate` entities for your TRVs and a usable room-temperature `sensor`.
- For independent control, explicit compatible valve-opening `number` entities for every TRV; optional accuracy controls are separate from sensor calibration.
- For boiler control, a `switch` entity. For schedules, existing HA `schedule` helpers.
- Optional external-temperature `number` inputs and opening sensors. External-temperature inputs must not be calibration/offset controls.

Independent control, opportunistic heating, residual estimation and adaptive stopping are disabled by default. In the default mode, the physical TRVs regulate themselves and do not contribute independent boiler demand.

Original [ClearHeat artwork](docs/assets/clearheat-icon.svg) is maintained outside the runtime component. Home Assistant receives PNG brand icons; `scripts/render_brand.py` reproduces them with Pillow.

## Install

### Marketplace (Home Assistant 2026.11 and later)

Since [Home Assistant 2026.11](https://www.home-assistant.io/blog/2026/11/04/release-202611/#welcome-to-the-marketplace), HACS is built into Home Assistant as the [Marketplace](https://www.home-assistant.io/integrations/marketplace/), under **Settings > Marketplace** on every installation type. Do not install HACS separately on these versions. ClearHeat is a **custom repository**, not an accepted default-catalog entry.

1. Open **Settings > Marketplace** as an administrator and accept the community-project notice before installing.
2. Select **Add from link** and enter `https://github.com/illmouse/hass-clear-heat`. Custom repositories require the GitHub device sign-in offered by Marketplace; it reads public information only.
3. Open **ClearHeat** and verify that the selected stable version is `v1.0.0`. Marketplace offers stable releases by default; **three dots > Install another version** opens the version selector. Updates require a restart. See the [official Marketplace instructions](https://www.home-assistant.io/integrations/marketplace/#keeping-installations-up-to-date).
4. Select **Install** after checking the version. A fresh integration install opens its setup flow directly, without restarting Home Assistant. Follow setup below.

Existing HACS installations and custom repositories migrate automatically when upgrading to HA 2026.11. On older HA versions with an existing HACS installation, the legacy path is **HACS > menu > Custom repositories**, add the same URL with category **Integration**, download ClearHeat, restart, then add it under **Settings > Devices & services**. This describes the older installer UI; ClearHeat compatibility on older HA versions has not been established.

The repository uses normal component-directory download (`custom_components/clear_heat`). The optional manual-install ZIP has a different layout; `zip_release` is not enabled.

### Manual

Download the desired source revision from [GitHub](https://github.com/illmouse/hass-clear-heat), then copy only `custom_components/clear_heat` into your HA configuration directory. If a release provides `hass-clear-heat-<version>.zip`, extract that manual-install archive into the configuration directory. The final layout must be:

```text
<HA config>/
  custom_components/
    clear_heat/
      __init__.py
      manifest.json
      frontend/
      translations/
      brand/
```

Restart HA. The integration is not configured in `configuration.yaml`.

## Set Up And Use

1. Open **Settings > Devices & services > Add integration > ClearHeat**. Create a room, choose its physical TRVs and room sensor, and repeat for each room. Leave independent control off when TRVs should regulate themselves.
2. Create the optional **management** entry to administer shared presets, native schedule bindings and the boiler switch. Only one management entry is allowed.
3. Open an entry's **Configure** menu. Room options use **Basic settings > Preset temperatures > Advanced settings > Save**; intermediate pages keep a draft. Closing the flow discards it. Advanced controls include explicit per-TRV opening/accuracy bindings.
4. In management options, use **Presets** to create, rename or delete presets; use **Apply preset** for all or selected rooms. Preset temperatures also appear as configuration `number` entities on each room device.
5. Use standard HA climate cards or services to select `heat`/`off`, target temperature or a preset. Changing a target/preset while off keeps the room off. Selecting `none` returns to the remembered manual target.
6. For weekly operation, create helpers in **Settings > Devices & services > Helpers**, then bind them under management **Presets > Schedules**. Disable equivalent external preset automations to avoid competing writers.

For example, target 21.0 C, hysteresis 0.4 C and early-stop delta 0.1 C start independent demand at or below 20.6 C and stop it at or above 20.9 C. Between thresholds, previous demand is remembered. The boiler is requested only by usable independently controlled rooms with their own demand. Opportunistic rooms follow the observed boiler-on state and cannot sustain its request.

Schedules restore the previous preset/target when they end; manual changes cancel restoration for that room. Overlapping bindings suspend scheduled application and restore prior settings. Missing/unavailable helpers or unreadable definitions suspend application without changing room settings. Manual changes persist throughout a connected active window, including midnight, temporary helper unavailability and restart; the next real window applies the preset again. Touching blocks of one helper form a single window; touching different helpers select their respective presets. Rooms retain cached presets without a loaded management entry; shared editing requires that entry.

## Diagnose And Troubleshoot

- **Unavailable temperature:** inspect the bound sensor and TRVs. Missing temperature prevents permission to heat even if earlier demand is remembered.
- **Independent-control errors:** check every opening/accuracy binding, range and step. Compare decision reason, `own_demand`, `heating_allowed`, `command_status`, errors and physical actions.
- **Room heating / TRV idle:** the physical TRV still has its own firmware/hysteresis. Virtual permission does not override its minimum supported hysteresis or confirm heat delivery.
- **Schedule conflict:** inspect **Presets > Schedules**, helper availability and overlap diagnostics; refresh after editing a helper.
- **Form-help rendering:** restart HA and refresh the browser after upgrading. Include HA and frontend versions in a report.

Use HA Activities and entity history for transitions and reported states. New Activities are not a complete structured audit archive; the read-only legacy archive endpoint does not contain new decisions. Room/boiler Activities are English; schedule Activities are currently Russian regardless of UI language.

[Report an issue](https://github.com/illmouse/hass-clear-heat/issues) with integration/HA versions, sanitized bindings, reproduction steps and expected/observed behavior. Keep credentials, private URLs and backup contents out of reports.

## Limits And Upgrades

- Window-opening sensors are diagnostic only; they do not automatically suspend heating.
- At HA startup, a room with an active independent demand and valid temperature waits up to 60 seconds from its first reconciliation for configured climate, opening and accuracy states to become available. During this wait the room is excluded from boiler demand and reports a pending command; binding changes trigger reconciliation, and the deadline triggers a retry. Once controls have been reconciled, later availability losses and service failures use normal safety handling. Explicit off, a stop threshold and missing temperature take precedence.
- At HA startup, opportunistic rooms inside hysteresis preserve physical valve opening while the initial relay snapshot is unresolved, for at most 60 seconds from the first control evaluation (one normal retry period). A fresh post-start `on`/`off` report ends this phase immediately. Explicit room off, stop thresholds and invalid temperatures still close valves. This bounds uncertainty; integrations exposing a stale `off` as a fresh report cannot be distinguished from a genuine off. Recovery later than the bound can still produce a close/open cycle. There is no boiler minimum-on/off safety controller or availability debounce. Relay requests are not burner feedback or hydraulic protection.
- Valve control is discrete permission/opening control, not continuous PID modulation. Thermal predictions do not guarantee against overshoot.
- ClearHeat uses HA's schedule editor rather than providing its own. Multi-room application can partly succeed; successful room changes are retained.
- The former sidebar panel is removed. Use native options, entities and Activities.

**Legacy installations:** old combined entries without room/manager kinds have no automatic conversion. The old `heating_manager` domain is not silently adopted and no runtime shim ships. Back up, inventory consumers and test the planned migration before changing an existing installation. The owner's completed migration used guarded maintenance tooling; it is not part of normal HACS installation. Never run two controllers against the same actuators. See [identity migration](docs/IDENTITY_MIGRATION.md).

## Further Reading

- [Behavior, heating decisions, native options and diagnostics](docs/BEHAVIOR.md)
- [Development guide and checks](llm_wiki/development.md) / [agent entry point](AGENTS.md)
- [Changelog](CHANGELOG.md) / [release process](llm_wiki/release.md)
- [Publication evidence](docs/HACS_PUBLICATION_REPORT.md) / [remaining HACS submission steps](docs/HACS_SUBMISSION_GUIDE.md)

Public GitHub delivery is mirrored from the canonical Gitea project `home/hass-clear-heat`. Source/tag mirroring does not create GitHub Release objects; the gated GitHub release workflow handles that separately. Licensed under [MIT](LICENSE).
