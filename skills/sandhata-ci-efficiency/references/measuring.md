# Measuring CI minutes

## How GitHub bills (checked December 2026; confirm before quoting a cost)
- Public repositories: standard runners are free. Larger runners are charged.
- Private repositories: a monthly allowance, then a rate per minute. The rate depends on the runner.
- Each **job** is rounded up to a whole minute. Re-runs count again, and so do failed and cancelled runs, up to the point they stopped.
- Self-hosted runners have no per-minute charge from GitHub, but you pay for and secure the machines.

| Runner | USD per minute | Notes |
|---|---|---|
| Linux, 1 core (`ubuntu-slim`) | 0.002 | 15-minute limit, no Docker-in-Docker. Good for labelling, linting text or notifications |
| Linux arm64, 2 cores | 0.005 | |
| Linux x64, 2 cores | 0.006 | The default |
| Windows, 2 cores | 0.010 | |
| macOS | 0.062 | |

Rates: https://docs.github.com/en/billing/reference/actions-runner-pricing

## Which workflows run most
```bash
gh run list --limit 200 --json workflowName,event --jq 'group_by([.workflowName, .event]) | map({workflow: .[0].workflowName, event: .[0].event, runs: length}) | sort_by(-.runs)'
```
The same workflow listed under both `push` and `pull_request` with similar counts usually means duplicate runs.

## Billed minutes of one run, by job
Each job rounded up, as GitHub does:
```bash
gh api --paginate 'repos/{owner}/{repo}/actions/runs/<run-id>/jobs' --jq '.jobs[] | select(.completed_at != null and .conclusion != "skipped") | [.name, (((.completed_at | fromdate) - (.started_at | fromdate)) / 60 | ceil)] | @tsv'
```
Take three typical runs of each workflow and use the median. Multiply by the runs per month for a rough total. An organisation owner can see the exact figures under Billing and usage.

## Slowest steps of a job
```bash
gh api --paginate 'repos/{owner}/{repo}/actions/runs/<run-id>/jobs' --jq '.jobs[] | .name as $job | .steps[]? | select(.completed_at != null and .started_at != null) | [((.completed_at | fromdate) - (.started_at | fromdate)), $job, .name] | @tsv' | sort -rn | head -15
```

## Reporting
Compare the same kind of change before and after: a documentation PR, a one-area PR and a merge. Say how many runs you measured. A first run after a change has a cold cache, so leave it out.

Suggest that the billing owner sets a budget with alerts, so a runaway workflow is noticed before the invoice.
