# Oncohawk

## Development

- Read [CONTRIBUTING.md](CONTRIBUTING.md) before making changes.
- Work on a feature branch. Use a pull request into `master`, wait for
  `gwflow-ci` on the current revision, and use a squash merge.
- Write documentation in US English and use the Oxford comma.
- Keep local working notes in `.local-notes/`. Record agreed architecture
  decisions in `docs/adr/` so they can be reviewed and versioned.
- Keep file inputs, analysis parameters, and resource limits separate.
  Update examples, installation checks, and integration tests together
  when the public interface changes.
- Check the proposed version against the latest published final release
  before preparing a release. Tagging and publication need explicit
  authorization.

## Agent skills

- [`$fix-issues`](.agents/skills/fix-issues/SKILL.md) delivers selected
  tickets one at a time through protected pull requests. It uses
  `ea` (or `chief-of-staff`) and `implement`.
- [`$oncohawk-release`](.agents/skills/oncohawk-release/SKILL.md) checks
  release readiness, proposes notes for approval, and verifies authorized
  publication.

### Issue tracker

Track specifications and tickets in GitHub Issues for
`micknudsen/oncohawk`. See `docs/agents/issue-tracker.md`.

### Triage labels

Use the five standard triage labels.
See `docs/agents/triage-labels.md`.

### Domain docs

Oncohawk uses a single-context domain model with a shared
glossary and architecture decision records.
See `docs/agents/domain.md`.
