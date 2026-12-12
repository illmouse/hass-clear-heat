# ClearHeat: Remaining Publication Steps

Prepared 2026-12-12 for https://github.com/illmouse/hass-clear-heat, domain `clear_heat`, beta `0.6.0-beta.1`, tag `v0.6.0-beta.1`, future stable `0.6.0`. Public mirror/main/MIT/Issues and GitHub owner `illmouse` are confirmed. Existing mirror configuration is unchanged. Source push/mirroring and CI activation are authorized; no tag, Release or catalog submission is authorized here. See [publication report](HACS_PUBLICATION_REPORT.md) for verified scope and [release policy](../llm_wiki/release.md).

## 1. Activate Repository Controls

GitHub About description/topics, MIT and enabled Issues are already verified through the public API.

At https://github.com/illmouse/hass-clear-heat/settings/environments, create/configure environment **release** with required owner review and allowed release tags. In **Settings > Rules > Rulesets**, protect `v*` tags from movement/deletion, including mirror actors. Do not change mirror direction or credentials. The workflow uses the GitHub repository-scoped GITHUB_TOKEN only in the publishing job; it requires `contents: write` for that job, no PAT. Expected result: untrusted PRs have no publication privileges and only approved immutable tags may publish.

## 2. Verify Mirrored CI

Implementation `463e6c1a368169a4c6dd2b2e82935a8b712b0e5d` is integrated into canonical main through PR #2 and mirrored at the same SHA. Both **HACS** and **Hassfest** passed: https://github.com/illmouse/hass-clear-heat/actions/runs/49013337291. **Local Regression Checks** on main passed: https://github.com/illmouse/hass-clear-heat/actions/runs/49013357141. Prior validation failed at https://github.com/illmouse/hass-clear-heat/actions/runs/49012609929; fixes and regressions are in the report. Documentation-only follow-ups trigger CI as usual. Before any future release, require all checks on its exact SHA; no ignores or bypasses.

## 3. Approve The Exact Beta Tag And Release

Review manifest `0.6.0-beta.1`, tag `v0.6.0-beta.1`, exact commit and the matching dated CHANGELOG section. Prepared date is 2026-12-12; update it if publication occurs later. Preview the actual notes locally with:

```sh
python scripts/release_metadata.py --tag v0.6.0-beta.1 --notes /tmp/clearheat-release-notes.md
python scripts/package_release.py --tag v0.6.0-beta.1 --output /tmp/hass-clear-heat-0.6.0-beta.1.zip
```

The extracted changelog body is the ready-to-use release text; title **ClearHeat 0.6.0-beta.1**. It covers native presets/schedules/options, explainable heating, guarded identity migration and breaking legacy combined-entry limitations. Recheck notes rather than copying an obsolete draft.

After explicit release approval, verify the tag is unused, create the annotated tag for the approved commit and push only that tag to the canonical remote through the normal owner process. Mirroring source/tags does not mirror Release objects. The GitHub **Release** workflow runs shared tests/HACS/Hassfest again against that tag, waits on environment review, validates tag/manifest/changelog, builds the manual ZIP/checksum, rechecks peeled remote SHA, then creates the GitHub Release. Approve the environment only for the reviewed SHA. Betas are prereleases and never latest. Stable releases become latest only if no newer stable exists.

Inspect https://github.com/illmouse/hass-clear-heat/actions/workflows/release.yml and then https://github.com/illmouse/hass-clear-heat/releases. Expected assets: `hass-clear-heat-0.6.0-beta.1.zip` and `.zip.sha256`. The ZIP contains `custom_components/clear_heat/...`, for manual extraction into config; HACS uses normal component-directory download, with `zip_release` unset. Verify checksum and Release tag/source. A matching existing published release is a byte-verified no-op; an incomplete/draft/different one fails rather than overwriting. Investigate partial publication explicitly; never move a published tag to a fix.

Manual fallback, only after successful checks and separate approval: https://github.com/illmouse/hass-clear-heat/releases/new, choose the already verified tag and exact commit, title above, paste the extracted notes, attach verified ZIP/checksum, mark **pre-release**, then publish. Avoid running manual and automated publishers concurrently. A draft/tag alone does not satisfy default listing.

## 4. Test The Published Release Through HACS

In authorized test HA 2026.11+, open **Settings > Marketplace > Add from link** and enter `https://github.com/illmouse/hass-clear-heat`. Complete GitHub device sign-in for this custom repository. Accept the community-project notice, select ClearHeat and the intended beta when available, then **Install**: a fresh install opens setup without restart; updates still require restart. Create room and management entries through the native setup flow / **Settings > Devices & services**. This does not imply default-catalog acceptance. Older HACS installer steps are described in README without a claim of older ClearHeat compatibility. Use test entities or explicitly authorized equipment.

Exercise native room options/cancellation, preset numbers, manual/preset changes while off (must remain off), heat/off, sensor loss/recovery, control error/retry, two-room boiler aggregation, schedule start/end/overlap/manual override, management reload, restart and HACS redownload/update. Check the icon, frontend help, translations and Activities. Record exact HA/frontend/integration versions. Current production evidence is HA 2026.12.2, not a supported-minimum claim or proof that this future Release installs via HACS. Do not infer physical heat delivery from a sent command.

## 5. Prepare Default Catalog Submission

Only after the actual published Release, successful exact-code HACS/Hassfest runs and HACS installation evidence exist, recheck current upstream requirements and search existing PRs to avoid duplicates. Local brand/icon.png is present; current rules allow it without a separate brands PR. The catalog check must also confirm no core domain conflict, including the upcoming release.

As owner `illmouse`, visit https://github.com/hacs/default/fork and use a personal fork. Create branch `add-hass-clear-heat` from current upstream `master` (recheck branch/template). Add exactly `illmouse/hass-clear-heat` alphabetically to the `integration` JSON array, validate sorting/JSON, commit just that addition and push only with authorization. Expected result: a one-line catalog change, no duplicate repository entry.

After the fork branch exists publicly, open https://github.com/hacs/default/compare/master...illmouse:default:add-hass-clear-heat. Base `hacs/default:master`, head `illmouse/default:add-hass-clear-heat`; enable **Allow edits by maintainers**. Title: **Add ClearHeat integration**. Current template has no stricter title convention. Use the template below, supply actual evidence URLs and check items only when true:

```markdown
## Checklist

- [ ] I've read the [publishing documentation](https://hacs.xyz/docs/publish/start).
- [ ] I've added the [HACS action](https://hacs.xyz/docs/publish/action) to my repository.
- [ ] (For integrations only) I've added the [hassfest action](https://developers.home-assistant.io/blog/2020/04/16/hassfest/) to my repository.
- [ ] The actions are passing without any disabled checks in my repository.
- [ ] I've added a link to the action run on my repository below in the links section.
- [ ] I've created a new release of the repository after the validation actions were run successfully.

## Links

Link to current release: unavailable until authorized publication; copy its actual URL.
Link to successful HACS action (without the ignore key): https://github.com/illmouse/hass-clear-heat/actions/runs/49013337291 (463e6c1; replace if release code changes).
Link to successful hassfest action (if integration): https://github.com/illmouse/hass-clear-heat/actions/runs/49013337291 (463e6c1; replace if release code changes).
```

Do not submit missing evidence. Both checks can link to one run if both actually succeeded. A prepared guide is not a catalog PR.

## 6. Review And Availability

Inspect the PR's **Checks** and **Conversation**. Follow actual maintainer feedback; do not disable checks or assign internal labels. Current template says **do not request reviews**. After a code fix, repeat checks, approve a new release/version rather than moving tags, and update evidence links.

Reply after verified fixes: `Addressed the reported issues. The updated Release and successful exact-code HACS/Hassfest run links are in the PR body. Regression, packaging and authorized runtime evidence are recorded in the publication report, including remaining limitations.`

After merge, wait for the next HACS scan, verify default-store availability in a client, then update README status. Merge does not imply immediate client availability.


GitHub concurrency keeps one running and one pending publication; additional pending jobs can replace an older pending job even with cancellation disabled. Approve tags sequentially, inspect each run, and rerun any cancelled run for an immutable approved tag. Serialization is not a durable release queue.
