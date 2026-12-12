# ClearHeat: remaining HACS submission steps

Prepared 2026-12-12 for domain `clear_heat`, branch `room-settings-form`, approved next version `0.6.0-beta.1`. Local implementation and check results are in [the publication report](HACS_PUBLICATION_REPORT.md). This guide does not authorize publishing. No public GitHub destination or codeowner is established; exact repository-specific release/compare URLs cannot be supplied until those values are confirmed. Owner approved ClearHeat, technical namespace clear_heat and the included graphite/amber radiator-control artwork. The lead renamed the private source repository to home/hass-clear-heat; public GitHub mirror identity remains unresolved.

## 1. Confirm identity, branding and mirror

The owner intends mirroring. Confirm the intended public GitHub repository URL, actual GitHub maintainer username and default branch. The selected display name is ClearHeat. Do not infer identity from another integration's README or a missing candidate repository. In the confirmed public mirror's **Settings > General**, set description to `Transparent room heating, shared presets and coordinated boiler control for Home Assistant`, enable **Issues**, and leave the repository active. From the repository main page, edit **About** and add topics `home-assistant`, `hacs`, `custom-integration`, `heating`, `thermostat`. Confirm GitHub recognizes the existing MIT license. No license replacement is needed.

Update manifest `documentation`, `issue_tracker` and `codeowners` with those confirmed public values. Check URLs while logged out. Review public-facing files for installation-specific addresses before mirroring. Keep domain/entity/preset/storage identifiers stable unless an explicitly planned migration is separately approved. Mirror configuration/direction and push permissions require owner action or explicit authorization; none was configured here.

Original artwork is prepared at custom_components/clear_heat/brand/icon.svg, icon.png (256x256) and icon@2x.png (512x512). Inspect it at small size and in light/dark HA. scripts/render_brand.py reproduces the owned raster geometry with Pillow; no fonts or external artwork are used. Local branding satisfies the current HACS route without a brands PR. HA local brand delivery begins at 2026.3, independently of runtime compatibility. Gitea avatar upload is a separate owner action; no avatar API operation was performed.

Read [identity migration](IDENTITY_MIGRATION.md) before installation on the existing installation. The public package intentionally has no heating_manager shim. Complete consumer inventory, backup decision, exact maps, pristine-target import and cutover staging and live migration authorization before using the temporary runner. Existing unbranded room entity IDs should be preserved at final cutover; production migration is not complete.

Expected result: a real public repository with accurate manifest identity, approved visual identity and complete runtime assets. Exact public URLs and eligible owner/major-contributor status are now verifiable. Search existing hacs/default and brands PRs for the confirmed repository/domain before preparing a duplicate submission.

## 2. Establish compatibility and run checks

In an authorized disposable HA instance, test the oldest intended supported version and current HA. Verify integration import/setup, room creation, management singleton, all three room options steps, grouped sections, field help disclosures, English/Russian strings, preset numbers, schedule helper bindings and schedule.get_schedule diagnostics. Test cancellation, bad bindings, manual/heat/off semantics, management unload/reload and restart. Record exact HA and frontend versions and observations. Fix incompatibilities before asserting a minimum; then set optional hacs.json homeassistant to the tested supported minimum. The removed 2025.1.0 claim must not be restored without evidence.

Run the README checks, including Node, and build the optional manual archive:

```sh
python scripts/package_release.py --output /tmp/hass-clear-heat.zip --tag v0.6.0-beta.1
```

The ZIP contains `custom_components/clear_heat/...` for extraction into an HA config directory; it is not an integration-root zip_release asset. HACS uses the normal repository component directory, so no release attachment is required. Do not enable zip_release without intentionally changing and testing that contract. The packaging tool checks required brand assets but does not establish public identity or live compatibility; use the publication matrix as well.

Once commits/mirroring are separately authorized, ensure reviewed source, tests, workflows, brand and manifest are included in the exact commit to release. On the confirmed GitHub repository, open **Actions > Publication Validation**, run it on that branch if needed and wait for both **HACS** and **Hassfest** jobs to succeed with no ignored checks. Inspect **Local Regression Checks** too. Copy actual run URLs and record the commit SHA. Fix failures and repeat after code changes. A local pytest result is not a HACS or Hassfest result.

Expected result: successful public checks for the exact release code. No successful public runs are available in this preparation.

## 3. Prepare the approved beta Release

Version convention is approved: manifest `0.6.0-beta.1`, tag `v0.6.0-beta.1`, subsequent `beta.N`, stable `0.6.0`. Publication of this particular release still needs approval of commit, notes and intended remote actions. Verify the approved tag is unused; do not move existing published tags. In the confirmed GitHub repository, open **Releases > Draft a new release** (its `/releases/new` page). Select/create tag `v0.6.0-beta.1` targeting the reviewed commit with successful checks. Title: `ClearHeat 0.6.0-beta.1`. Mark **Set as a pre-release**. Leave it a draft until specifically authorized to publish. A draft or tag alone does not satisfy default listing.

### Ready-to-use draft release notes

```markdown
## First 0.6 beta

ClearHeat provides room climate entities over existing TRVs, shared room-specific presets and optional coordinated boiler control. This prerelease is intended for supervised testing.

### Included in the unreleased beta tree
- Native room/management options, shared preset administration and per-room preset number entities.
- Native schedule-helper bindings, baseline restoration, conflict diagnostics and restart-aware scheduling.
- Explicit hysteresis, opportunistic heating, residual-rise observation and optional adaptive stopping.
- English/Russian configuration UI and scoped native-form field help.
- Safer exception diagnostics at control, boiler, scheduling, preset and legacy history API boundaries.
- HACS/Hassfest workflows, regression CI and verified manual-install ZIP tooling.

### Breaking upgrade
Old combined config entries without current room/manager kinds cannot load and have no automatic migration. Back up HA and record room bindings, targets, presets, boiler settings, entity IDs and consumers. Recreate individual room entries plus an optional management entry in an authorized test instance first. New entries can create new entity identities; update automations/dashboards deliberately. Restore the backup and previous code if the upgrade cannot be completed. See README.

### Scheduling and languages
Bind existing native schedule helpers in management Presets > Schedules; disable equivalent external preset automations. UI strings are English/Russian; room/boiler Activities are English and schedule Activities are Russian.

### Limitations and verification
Permission to heat and a successful service call do not prove physical heat delivery. There is no boiler minimum-on/off safety controller or automatic window-open suspension. The frontend extension depends on HA internal rendering contracts. A tested minimum HA version is not yet established.

Local checks during preparation: 242 Python tests passed, 1 skipped; 9 Node tests passed; Ruff, compile, whitespace and manual ZIP checks passed. These fake-boundary checks do not replace live HA/hardware testing. Before publishing, update this paragraph with actual authorized HA test versions/results and links to successful HACS/Hassfest runs for the release commit.
```

The notes are a draft, not proof that all current working-tree features were newly introduced in this beta compared with a verified previous public release. Keep unresolved compatibility statements accurate at publication. After authorized publication, open the Release while logged out, confirm tag/manifest/source assets agree, and copy its URL.

## 4. Install that specific Release in authorized test HA

Open HACS > menu > **Custom repositories**; paste the confirmed public mirror URL, choose **Integration**, and add it. Find ClearHeat, enable prerelease visibility if necessary, select `0.6.0-beta.1`, download and restart HA. Add a room from Settings > Devices & services > Add integration, then management. Use test entities or explicitly authorized equipment.

Exercise manual target/preset changes while off (must stay off), heat/off commands, sensor unavailability/recovery, control error/retry, boiler switching with two rooms, preset apply partial failure, schedule start/end and overlapping/unavailable helper restoration, manual schedule override, options reload and HA restart. Check Activities and entity diagnostics without recording credentials. Verify native room/management forms and the selected local icon. Attempt a normal HACS redownload/update to confirm packaged JS/translations/brand survive. Record version and results; do not report physical movement or heat delivery from command_status alone. Expected result: install and operational behavior match README for this exact Release.

## 5. Prepare the default catalog change after prerequisites pass

Visit https://github.com/hacs/default/fork and create a **personal** fork with maintainer edits allowed. In that fork, create branch `add-hass-clear-heat` from current upstream `master` (verify the upstream default branch has not changed). Open `integration`, a JSON array, and add exactly the confirmed GitHub `owner/repository` string in alphabetical order; do not insert the domain or a URL. Check it is not already present and preserve all other entries. Validate JSON and sorting, commit only that one-file addition, and push only after authorized. No patch containing an invented repository identity has been created here.

The current upstream branch/template/catalog were verified on 2026-12-12; recheck them before submission. The root CONTRIBUTING.md URL returned 404; use the current README, inclusion docs and PR template. Open https://github.com/hacs/default/compare only after the branch exists publicly. Select base `hacs/default:master` and head your personal fork's `add-hass-clear-heat`; the personal username is not known here, so no fictional personalized compare URL is provided.

Title draft: `Add ClearHeat integration`. The current template does not specify a stricter title convention. Paste the following body and supply the actual three evidence links before opening. These unchecked items deliberately reflect work not yet verified; check each only after the statement is true.

```markdown
## Checklist

- [ ] I've read the [publishing documentation](https://hacs.xyz/docs/publish/start).
- [ ] I've added the [HACS action](https://hacs.xyz/docs/publish/action) to my repository.
- [ ] (For integrations only) I've added the [hassfest action](https://developers.home-assistant.io/blog/2020/04/16/hassfest/) to my repository.
- [ ] The actions are passing without any disabled checks in my repository.
- [ ] I've added a link to the action run on my repository below in the links section.
- [ ] I've created a new release of the repository after the validation actions were run successfully.

## Links

Link to current release: not available until the authorized public Release is published.
Link to successful HACS action (without the ignore key): not available until the public job succeeds.
Link to successful hassfest action (if integration): not available until the public job succeeds.
```

Do not submit with these missing links or unchecked prerequisites. Both job links can point to the same run if both actually succeeded there. Verify the submitter is the repository owner or major contributor, leave **Allow edits by maintainers** enabled, and create the PR. A public release, successful checks and a submitted PR are separate milestones.

## 6. Review and availability

Open the submitted PR's **Checks** and **Conversation** tabs. Follow actual maintainer feedback; do not assign internal labels or disable checks to bypass failures. The current upstream template explicitly says **do not request reviews**; follow that instruction. After a requested code fix, repeat local/public validation, obtain release approval, publish a new version instead of moving a tag, and update all three links.

Review reply draft (use only after each claim is true):

```text
Addressed the reported validation/diagnostic/documentation issues. Known local error reasons and operation/entity context remain available; provider exception text is excluded from outward diagnostics. Synthetic-secret and packaging regression checks pass. The updated public Release and successful HACS/Hassfest run links are in the PR body. Runtime verification and remaining limitations are documented in the publication report.
```

After merge, wait for the next HACS scan, verify the integration appears in the default store in an authorized client, then update README's pending-publication statements. Merge alone does not prove immediate client availability.
