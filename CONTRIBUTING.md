# Contributing to Oncohawk

## From branch to merge

1. Start a feature branch from the current `master`. Keep the change
   focused and use US English with the Oxford comma in documentation.
2. Run the local checks below. Explain the effect on users, any change
   to reuse of prior work, and the evidence you gathered in the pull request.
3. Open a pull request against `master` for every change. Bring the branch
   up to date if the base advances. Wait for the GitHub Actions check
   `gwflow-ci` to pass on the current revision.
4. Squash merge the reviewed revision. A solo maintainer can merge a
   passing PR without another approval. GitHub deletes the merged branch.
   Verify the push run on `master` before using that commit for a release.

The default branch requires linear history and blocks direct pushes, force
pushes, and deletion. The rules have no bypass actors. Merge commits,
rebase merges, and auto-merge are disabled.

## Checks

From the repository root, use Python 3, Git, and actionlint. CI pins the
actionlint version and verifies the downloaded archive.

```sh
git diff --check
git diff --cached --check
actionlint
python3 -m unittest discover -s tests -v
```

CI runs on every pull request and every push to `master`. It checks
whitespace across the tracked tree, validates the workflows, and runs
the repository policy tests offline. Keep the final job named
`gwflow-ci`. Add new qualification jobs to its dependencies. A skipped,
cancelled, or failed prerequisite must prevent a successful result.

Use read-only workflow permissions by default. Actions cannot approve
pull requests. Pin external actions to full commit SHAs, disable persisted
checkout credentials, and review weekly Dependabot updates. Keep release
credentials out of pull request jobs.

## Package changes

The required installed example job runs [the same check as contributors](docs/first-prototype.md#build-and-check-the-package).
Extend that scenario as each workflow becomes available.

- Keep file inputs, analysis parameters, and resource limits separate.
  Update the runnable example, Conda import checks, and integration
  expectations alongside public interface changes.
- Build the Conda artifact from the proposed source. Test fresh installs
  with the minimum supported gwflow version and the latest stable compatible
  version. Run the synthetic example, check retained outputs, clean work,
  and verify reuse and recomputation after a relevant input change. Preserve
  the environment, test results, and source revision as evidence.
- Pin base images by digest and lock tool environments. Look up each SIF
  by its full recipe fingerprint. Prefer a verified published image. A PR
  may also reuse its own matching cached build. Build only on a confirmed
  miss. Verify and test each image, including reused images. Never publish
  a PR cache entry.

## Release safeguards

Before preparing a release, check the proposed version against the latest
published final version and resolve any lookup errors. Review the package
version, build metadata, and user-facing release notes together in a PR.

Version tags matching `v*` cannot be changed or deleted. The
`anaconda-release` environment accepts those tags only. This protects
existing tags and restricts deployment sources. Before the first release,
establish who may create version tags or require an independent deployment
reviewer. Store upload credentials only as environment secrets.

Tag only a verified commit on `master` with explicit release authorization.
Recheck the source, version, and artifacts for the tag. Verify anonymous
pulls by digest for any public runtime images before publishing the Conda
package. Tag creation, credentials, and publication are separate from CI.

## Verify the live settings

A maintainer with repository administration access can run the read-only
audit from a trusted checkout after authenticating the GitHub CLI.

```sh
python3 scripts/check_github.py
```

Run the audit after the [push workflow](https://github.com/micknudsen/oncohawk/actions)
finishes. It checks merge settings, the `gwflow` topic, Actions permissions,
repository rulesets, the deployment restriction, and a passing `gwflow-ci`
on the current `master`. It exits unsuccessfully when a check fails or the
settings cannot be read.
