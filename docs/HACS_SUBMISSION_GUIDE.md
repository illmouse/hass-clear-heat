# ClearHeat: Remaining Publication Steps

Prepared 2026-12-12 for https://github.com/illmouse/hass-clear-heat, domain `clear_heat`, beta `0.6.0-beta.1`, tag `v0.6.0-beta.1`, future stable `0.6.0`. Public mirror/main/MIT/Issues and GitHub owner `illmouse` are confirmed. Existing mirror configuration is unchanged. The first beta tag and Release were explicitly authorized and published; no default-catalog submission is authorized. See [publication report](HACS_PUBLICATION_REPORT.md) for verified scope and [release policy](../llm_wiki/release.md).

## Completed Publication

The owner authorized publication and explicitly waived environment approval and tag protection for this single-maintainer repository. Do not create these controls as a prerequisite.

Published [ClearHeat 0.6.0-beta.1](https://github.com/illmouse/hass-clear-heat/releases/tag/v0.6.0-beta.1), prerelease=true, draft=false, never latest. Annotated tag v0.6.0-beta.1 points to `2d3e6620a96b58a411db38a5bb58f0f0d9c9dbc9` on both canonical Gitea and GitHub. All four release-workflow jobs succeeded: https://github.com/illmouse/hass-clear-heat/actions/runs/49014093611. Notes match the changelog and downloaded ZIP/checksum bytes were verified; see the report for the checksum and sizes. The tag is immutable by policy; fixes require a new version. No manual publication step remains.

## 4. Test The Published Release Through HACS

In authorized test HA 2026.11+, open **Settings > Marketplace > Add from link** and enter `https://github.com/illmouse/hass-clear-heat`. Complete GitHub device sign-in for this custom repository. Accept the community-project notice, open **Settings > Devices & services > Marketplace**, find the ClearHeat repository device, enable its disabled **Pre-release** entity and turn on that switch. On the repository page use **three dots > Install another version**, select `v0.6.0-beta.1`, then **Install**: a fresh install opens setup without restart; updates still require restart. Create room and management entries through the native setup flow / **Settings > Devices & services**. This does not imply default-catalog acceptance. Older HACS installer steps are described in README without a claim of older ClearHeat compatibility. Use test entities or explicitly authorized equipment.

Exercise native room options/cancellation, preset numbers, manual/preset changes while off (must remain off), heat/off, sensor loss/recovery, control error/retry, two-room boiler aggregation, schedule start/end/overlap/manual override, management reload, restart and HACS redownload/update. Check the icon, frontend help, translations and Activities. Record exact HA/frontend/integration versions. Current production evidence is HA 2026.12.2, not a supported-minimum claim or proof that this published Release installs via Marketplace. Do not infer physical heat delivery from a sent command.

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

Link to current release: https://github.com/illmouse/hass-clear-heat/releases/tag/v0.6.0-beta.1
Link to successful HACS action (without the ignore key): https://github.com/illmouse/hass-clear-heat/actions/runs/49014093611 (released SHA 2d3e662; replace for a newer release).
Link to successful hassfest action (if integration): https://github.com/illmouse/hass-clear-heat/actions/runs/49014093611 (released SHA 2d3e662; replace for a newer release).
```

Do not submit missing evidence. Both checks can link to one run if both actually succeeded. A prepared guide is not a catalog PR.

## 6. Review And Availability

Inspect the PR's **Checks** and **Conversation**. Follow actual maintainer feedback; do not disable checks or assign internal labels. Current template says **do not request reviews**. After a code fix, repeat checks, approve a new release/version rather than moving tags, and update evidence links.

Reply after verified fixes: `Addressed the reported issues. The updated Release and successful exact-code HACS/Hassfest run links are in the PR body. Regression, packaging and authorized runtime evidence are recorded in the publication report, including remaining limitations.`

After merge, wait for the next HACS scan, verify default-store availability in a client, then update README status. Merge does not imply immediate client availability.


GitHub concurrency keeps one running and one pending publication; additional pending jobs can replace an older pending job even with cancellation disabled. Approve tags sequentially, inspect each run, and rerun any cancelled run for an immutable approved tag. Serialization is not a durable release queue.
