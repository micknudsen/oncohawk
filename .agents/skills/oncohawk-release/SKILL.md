---
name: oncohawk-release
description: 'Prepare and deliver a requested Oncohawk version, from proposed notes and approval through protected PRs, tagging, Conda distribution, and GitHub publication. Use for requests such as "Make release v0.1.0" or resuming a release. Treat readiness questions, notes-only requests, and process edits as read-only with respect to publication.'
---

# Release Oncohawk

Read [AGENTS.md](../../../AGENTS.md), [contributing](../../../CONTRIBUTING.md),
the [CI workflow](../../../.github/workflows/ci.yml), and any release guide
and publication workflows present at the candidate revision. Verify
`micknudsen/oncohawk` with `gh repo view --json nameWithOwner` and target
it explicitly. Respect the user's scope throughout. A readiness check
does not start release preparation.

## Establish the candidate

1. For a release request, resolve the exact version. Ask if it is missing or
   a placeholder. Inspect the worktree and preserve unrelated edits. Fetch
   remote `master` and tags. Record the full candidate SHA. Compare merged
   content only.
2. Check GitHub's latest published final release and inspect the release
   list, including drafts and prereleases, existing tags, package versions,
   and preparation PRs. If a final release cannot be found, confirm through
   successful, paginated queries that none exists before treating this as
   the first final release. Resolve lookup errors before proceeding.
3. Compare versions using package version ordering. A new final version must
   advance the latest final version. Handle prereleases only on explicit
   request with compatible tag and package versions. For an existing
   publication, report its URL and verify completion before claiming success.
   Treat a partial publication as a possible resume. Preserve conflicting
   tags and artifacts and report the discrepancy.
4. Check what the repository can actually build, test, and publish. Confirm
   the package metadata and recipe, trusted tag qualification and publication
   path, environment protections, and destinations. Ordinary PR and push CI
   alone cannot qualify a release. Identify missing prerequisites explicitly.
   Never improvise a manual upload or create release infrastructure to get
   around a missing safeguard. Report blockers before seeking authorization.

## Agree on notes before making changes

Draft notes against the previous final tag, or from the initial history for
a first release. Cover user-visible changes, supported presets, compatibility,
bundle reuse or required preparation, tool changes, and limitations. Separate
[analysis scope and detection capability](../../../docs/adr/0005-separate-scope-and-assessability.md).
Distinguish observed test results from planned checks. Keep proposed features
and unsupported clinical claims out of shipped behavior.

Keep the draft and progress in `.local-notes/releases/<version>/`. Record
the repository, version, comparison base, candidate SHA, readiness gaps,
and approval status. Show the proposed text and pause before editing version
files, opening a PR, tagging, or publishing. For a notes-only request, stop
with the draft. For a blocked release, report the concrete prerequisite.

When ready, ask one question covering the proposed notes and the requested
delivery steps, explicitly naming the tag and publication destinations.
Record the user's answer and scope. Notes approval alone never grants
permission to tag or publish. Honor existing explicit authorization without
asking twice. A saved draft or an edit request is insufficient. Reconfirm
substantive changes to the notes or release contents.

## Prepare and tag the approved source

1. Reconcile approval with current `master`. Reuse a verified preparation PR
   or create a focused branch. Review the package version, build metadata,
   Conda recipe, release notes, and relevant preset documentation together.
   Skip the PR only if the approved merged source already contains them.
2. Follow the [package checks](../../../CONTRIBUTING.md#package-changes)
   and [protected merge process](../../../CONTRIBUTING.md#from-branch-to-merge).
   Require successful checks including `gwflow-ci` on the up-to-date PR
   head. Squash with that exact head SHA and record the merge SHA. Apply
   the same controls to any subsequent documentation PR. If new work
   reached `master`, review the diff from the approved candidate again
   before tagging.
3. Verify push CI for the exact release commit on `master`. Recheck the
   latest final version, tag, package metadata, and effective repository
   protections. Before the first release, verify restricted tag creation
   or independent deployment review. Protect upload credentials in the
   `anaconda-release` environment restricted to `v*` tags. The
   [settings audit](../../../scripts/check_github.py) checks general
   protections. Verify the creation or review safeguard separately.
4. Confirm explicit authorization for the tag and every publication it
   triggers. With the release path ready, push only the annotated version
   tag at the approved commit. If the tag exists, compare its peeled SHA
   and resume only on an exact match. Never move or delete a version tag.

## Verify qualification and publication

- Follow trusted runs for the exact tag and commit. Verify source,
  versions, artifact IDs, and checksums. Test the actual Conda artifact
  in fresh environments with the minimum supported engine version and the
  latest stable compatible version. Exercise the
  [synthetic example](../../../docs/first-prototype.md), including offline
  analysis, retained outputs, cleanup, reuse, and recomputation after a
  relevant input change. Preserve environment and test evidence.
- Apply the [image policy](../../../docs/adr/0004-distribute-native-apptainer-images.md)
  per recipe. Prefer a verified registry match. Build only on a confirmed
  miss. Retest every image. Never use PR cache entries for a release.
  Publish only newly qualified SIFs through the authorized registry
  workflow. Verify anonymous pulls of every public image by immutable
  registry digest and compare file checksums with the package pins before
  publishing Conda.
- Publish only the authorized, qualified package. Verify the channel,
  version, build, and bytes, then test a clean installation from the
  channel. Confirm the installed workflows and release-supplied presets.
- Reuse the matching GitHub draft or create one for the verified tag.
  Check the source and agreed notes. Download attached assets and compare
  them with the qualified artifacts. Add observed results and evidence
  links. Verify the URL, notes, tag, and assets after publishing with the
  approved final or prerelease status. Keep
  [versioned documentation](../../../docs/adr/0006-preserve-documentation-for-each-release.md)
  consistent with the release. Use a protected PR for any necessary
  synchronization and verify it after merge.

## Resume or report

Record PRs, source and merge SHAs, approvals, run URLs, artifact identifiers,
hashes, and publication URLs as each step completes. On resume, reconcile
these with live state before acting. Reuse verified artifacts. Check for
partial success before retrying a failed operation. Retry a transient cause
at most once. Stop on repeated failures, missing authorization, or conflicting
provenance. Changed tagged code requires a new agreed version.

Report the exact source, verified distributions, checks, release URL, and
any remaining gaps. Claim completion only after all requested destinations
and the corresponding documentation have been verified.
