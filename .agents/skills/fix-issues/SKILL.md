---
name: fix-issues
description: 'Deliver Oncohawk issues one at a time through implementation, pull requests, CI, squash merge, and closure. Use for requests to fix open issues, fix the next N tickets, deliver a specific list, or resume a queue. Planning, status questions, and skill edits do not start a queue.'
---

# Fix Oncohawk issues

A request to run this queue covers the selected tickets through protected
merge, including pushes, linked PRs, and CI repairs. Honor narrower limits.
Do not start a release, generate tickets, or treat a request to review the
queue as permission to execute it.

Read [AGENTS.md](../../../AGENTS.md), [contributing](../../../CONTRIBUTING.md),
[issue tracker](../../../docs/agents/issue-tracker.md),
[triage labels](../../../docs/agents/triage-labels.md), and
[domain guidance](../../../docs/agents/domain.md). Confirm the checkout with
`gh repo view --json nameWithOwner`. Target `micknudsen/oncohawk` explicitly.

## Coordinate delivery

Resolve `ea` (fallback `chief-of-staff`) and `implement` from the session or
installed skills, including `~/.agents/skills` and `${CODEX_HOME:-$HOME/.codex}/skills`.
Read both selected skills and their required procedures before starting or
resuming. If either role is unavailable, stop and identify the missing skill.

The coordinator owns the queue. Delegate inspection and delivery to workers
with fresh context. Pass the issue, parent spec, branch or worktree, this
skill, repository guidance, and the progress record by reference. Ask for
evidence, commit IDs, and blockers. Keep one implementation in flight.
Follow the coordinator's wiki and retrospective conventions. Reuse an
existing wiki or agree on its location before creating one. Keep local
records under `.local-notes/` and separate run progress from durable notes.
Leave improvements outside the selected tickets for a later request.

## Freeze the queue

1. Inspect the worktree, fetch current `master`, and check existing branches
   and PRs. Preserve unrelated work, using a separate worktree when needed.
2. Honor an explicit list or requested set of sub-issues. Otherwise paginate
   through all open issues labeled `ready-for-agent`. Verify issue type.
   Exclude PRs and use parent specifications with children as context, even
   when labeled ready. Never silently expand a single ID to its children or
   close a parent as a side effect of delivering a child.
3. Read the full issue, comments, labels, parent, and native blockers.
   Defer conflicts with `needs-triage`, `needs-info`, `ready-for-human`, or
   `wontfix`. Report unresolved requirements. An explicit ID allows
   evaluation without changing labels or overriding a blocker.
4. Build the order one ticket at a time. For planning, a ticket qualifies
   if each blocker is closed or already earlier in the order. Prefer the
   user's order, then maintainer priority, then ascending issue number.
   Record dependency cycles and open blockers outside the snapshot. For
   "next N", freeze the first N tickets in this order, including dependents.
   Do not backfill a stalled slot. At execution time, wait for every actual
   blocker to close before starting its dependent.
5. Create a distinct ignored record at `.local-notes/fix-issues/<run>/`.
   Save the repository, request, limits, ordered IDs, exclusions, blockers,
   and next action. Announce the selection and proceed. Ignore new tickets
   unless the user expands the request.

## Deliver one ticket

1. Recheck the live issue, comments, labels, blockers, and acceptance
   criteria. Defer ambiguous behavior or a conflict with an accepted ADR.
   Inspect any matching PR for ownership and scope. Reuse verified work.
   Leave another contributor's active branch untouched.
2. Select the matching branch or start one from current `origin/master`
   before assigning implementation. Give the worker the ticket, its parent,
   and the branch's merge base with `origin/master` for review. Follow `implement`,
   including test-driven development where applicable, the full checks,
   a commit, final code review, and fixes. Apply the same process to repairs.
   Review the diff against the ticket and its parent. Keep it focused.
3. Run the [local checks](../../../CONTRIBUTING.md#checks). For package
   changes, exercise the installed artifact and the relevant part of the
   [synthetic example](../../../docs/first-prototype.md). Check how changes
   affect bundle, image, and alignment reuse. Keep downloads confined to
   preparation. Record actual results, gaps, and CI-only checks.
4. Push and open or update one PR into `master`. Use the
   [PR template](../../../.github/pull_request_template.md) and the `pr`
   skill when available. Describe user impact, reuse, and validation.
   Include a closing reference for the selected ticket only.
5. Watch every applicable check on the current PR head. Inspect failures
   and skipped jobs. Fix supported causes, retest, push, and recheck all CI.
   Retry a transient infrastructure failure once per cause. Pause that
   ticket on recurrence or after two unsuccessful corrections with no new
   evidence. Preserve the PR and checks.
6. Bring the branch up to date if `master` moves. Verify mergeability,
   required reviews, and successful GitHub Actions `gwflow-ci` and other
   applicable tests on the final head. Squash only the verified revision
   using `gh pr merge NUMBER --repo micknudsen/oncohawk --squash --match-head-commit SHA`
   or the equivalent guarded API operation. Recheck after any head change.
   Never force-push, bypass protection, or enable auto-merge.
7. Verify the merged PR, target, merge SHA, and successful push CI for
   that commit on `master`. Confirm ticket closure. If still open after
   full delivery, comment with the PR and evidence before closing it.
   A broken default branch pauses the queue. Diagnose and deliver a
   focused repair through the same protected process before continuing.

## Resume and finish

Update the record after each transition with the issue, branch, PR, head
and merge SHAs, run links, checks, retries, acceptance evidence, blockers,
and next action. Recheck pending tickets after each delivery. Continue with
independent tickets after a local blocker. Pause for shared access failures,
broken baseline CI, or a blocker affecting all remaining work.

On explicit resume, reconcile the matching record with live issues, PRs,
commits, and CI before any writes. Resolve ambiguous records with the user.
Retain the original selection, count, and delivered work. A saved record
alone cannot authorize execution or establish success.

Stop at the requested limit, user cancellation, or when every selected
ticket is delivered or specifically blocked. Report verified issue and
PR links, validation results, unfinished work, and the record path.
