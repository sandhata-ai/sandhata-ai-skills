# Branches, commits and PRs

Plans map one task to one branch and one PR, so the plan, the issues and the history line up.

## Branch names
`<type>/<short-kebab-description>`, optionally with the issue number: `feat/123-booking-reschedule`.

Conventional Commits itself defines only `feat` and `fix`; the other common types come from the Angular and commitlint conventions: `chore`, `docs`, `refactor`, `test`, `perf`, `ci`, `build`, `style`, `revert`. Some repos add `security`. Use the repo's own convention when it has one (for example `skill/<name>` in a skills repo).

## PR titles
A Conventional Commit: `<type>(<scope>): <imperative summary>`, under about 70 characters.
- `feat(bookings): reschedule an existing appointment`
- `fix(auth): reject expired webhook signatures`
- A breaking change adds `!`: `feat(api)!: remove v1 booking endpoints`.

## PR body
- Links the issue (`Closes #123`; `AB#<id>` when the repo uses Azure Boards).
- Says what changed and how it was tested.
- Includes the pre-push review record and, for prompt or model changes, the eval summary.
- Follows the repo's PR template when there is one.

## Size
About **400 changed lines or fewer** per PR. If a task will be bigger, split it in the plan: by layer behind a feature flag, by migration-first then code, or by read path then write path. Each PR must leave main releasable.

## Order
Merge in dependency order. Mark dependencies in each issue ("Depends on #121") and, when tasks can run in parallel, say so, so several people or agents can work at once without touching the same files.
