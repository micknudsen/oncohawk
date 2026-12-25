# GitHub Issues

Specifications and tickets live in GitHub Issues in
`micknudsen/oncohawk`.

Use the connected GitHub tools where supported. Otherwise,
use the authenticated GitHub CLI.

Verify the repository with `gh repo view --json nameWithOwner`
and explicitly target `micknudsen/oncohawk` when publishing.

## Conventions

- Publish specifications and tickets as GitHub issues.
- Read the complete issue, including labels and comments.
- Use native GitHub sub-issues to represent parent-child
  relationships.
- Use native GitHub issue dependencies to represent blockers.
- An issue is unblocked when all its blockers are closed.
- Apply labels according to the triage vocabulary.
- When closing an issue with an explanation, post the comment
  before closing it.

## Pull requests as a triage surface

**PRs as a request surface: no.**

Triage issues only. Issues and pull requests share numbering,
so verify the type of a reference before acting on it.
